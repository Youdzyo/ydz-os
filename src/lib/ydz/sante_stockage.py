"""Santé du stockage (1.0.66) : usure, erreurs, remontage en lecture seule, température, essai de vitesse d'écriture.

Relevé au plus une fois par heure (fil de fond de sante.py). Sources, dans l'ordre, sans rien installer :
  - lecture seule : /proc/mounts, seulement « / » et les disques de données de YDZ, et l'alerte seulement pour un passage
    d'écriture à lecture seule VU par ydzd ;
  - usure : carte SD / eMMC -> /sys/block/mmcblkN/device/{life_time,pre_eol_info} (beaucoup de cartes SD ne les donnent
    pas) ; NVMe et SSD -> `smartctl` s'il est installé (storage.Storage.smart, déjà utilisé par la page Stockage), sinon
    `nvme` pour un NVMe ; sinon « non disponible sur ce disque ». Un disque qui n'a rien lu ni écrit depuis le dernier
    relevé n'est pas interrogé : on ne réveille pas un disque en veille pour lui demander comment il va ;
  - erreurs d'entrée-sortie : le journal du noyau des dernières 24 h (journalctl -k, 2000 lignes au plus) : on COMPTE les
    lignes reconnues par disque, on ne garde ni ne publie jamais leur texte.
Essai d'écriture : seulement à la demande, 16 Mo, au plus un par heure, refusé si la place manque ; le fichier n'a plus de
nom dès son ouverture (sysapi.essai_ecriture) : rien ne peut rester sur le disque.
"""
import json
import re
import threading

from .core import ApiError
from .masque import propre

PERIODE_S = 3600
USURE_ALERTE = 80
ERREURS_MAX = 999
ESSAI_OCTETS = 16 * 1024 * 1024
ESSAI_PAUSE_S = 3600
ESSAI_PLACE = 200 * 1000 * 1000          # il doit rester au moins 200 Mo APRÈS l'essai
DOSSIER_ETAT = "/var/lib/ydz"
CMD_NOYAU = ["journalctl", "-k", "-b", "--since=-24h", "-p", "err", "-n", "2000", "--no-pager", "-q", "-o", "cat"]
RE_DISQUE = re.compile(r"(?:sd[a-z]{1,2}|nvme\d{1,2}n\d{1,2}|mmcblk\d{1,2}|md\d{1,3})")        # à employer avec fullmatch
RACINE_DONNEES = "/srv/ydz/"
FS_LECTURE_SEULE = ("iso9660", "udf", "squashfs")
RE_ERREURS = (re.compile(r"I/O error, dev (\w{3,16})\b"), re.compile(r"Buffer I/O error on dev(?:ice)? (\w{3,16})\b"),
              re.compile(r"EXT4-fs error \(device (\w{3,16})\)"), re.compile(r"\b(mmcblk\d+): (?:.*\b)?error\b"),
              re.compile(r"\b(nvme\d+n\d+): (?:.*\b)?(?:error|timeout)\b"))
GENRES = {"sd": "Carte SD", "nvme": "SSD NVMe", "usb": "Disque USB", "ssd": "SSD", "hdd": "Disque dur"}
SANS_USURE = "non disponible sur ce disque"


def disque_de(peripherique):
    """« sda2 », « /dev/mmcblk0p2 », « nvme0n1p1 » -> le disque entier (« sda »…), ou None."""
    p = str(peripherique or "").rsplit("/", 1)[-1]
    m = re.fullmatch(r"(nvme\d+n\d+|mmcblk\d+|md\d+)(?:p\d+)?", p) or re.fullmatch(r"(sd[a-z]{1,2})\d*", p)
    return m.group(1) if m else None


def compter_erreurs(texte):
    """Texte du journal du noyau -> {disque: nombre de lignes d'erreur}. Le texte n'est pas gardé."""
    out = {}
    for ligne in (texte or "").splitlines():
        for rx in RE_ERREURS:
            m = rx.search(ligne[:400])
            d = disque_de(m.group(1)) if m else None
            if d:
                out[d] = min(ERREURS_MAX, out.get(d, 0) + 1)
                break
    return out


def montages_suivis(mounts):
    """/proc/mounts -> {disque: monté en lecture seule ?} pour « / » et les disques de données montés par YDZ (/srv/ydz/…)
    seulement. Une clé protégée, un CD, une image ISO sous /media ou /mnt ne regardent pas ce contrôle (A66-02)."""
    out = {}
    for ligne in (mounts or "").splitlines():
        p = ligne.split()
        if len(p) < 4 or not (p[1] == "/" or p[1].startswith(RACINE_DONNEES)) or p[2] in FS_LECTURE_SEULE:
            continue
        d = disque_de(p[0]) if p[0].startswith("/dev/") else None       # écarte loop, sr et le reste
        if d:
            out[d] = out.get(d, False) or "ro" in p[3].split(",")
    return out


def voulu_ro(fstab, mounts, disque):
    """Ce disque est-il en lecture seule PARCE QU'ON L'A DEMANDÉ ? Vrai si /etc/fstab dit « ro » pour ses montages suivis, ou
    ne les connaît pas."""
    points = [p[1] for p in (l.split() for l in (mounts or "").splitlines()) if len(p) > 3 and disque_de(p[0]) == disque
              and (p[1] == "/" or p[1].startswith(RACINE_DONNEES)) and "ro" in p[3].split(",")]
    options = {p[1]: p[3].split(",") for p in (l.split() for l in (fstab or "").splitlines())
               if len(p) > 3 and not p[0].startswith("#")}
    return not any(x in options and "ro" not in options[x] for x in points)


def usure_mmc(life_time, pre_eol):
    """eMMC/SD : « 0x01 0x02 » (tranches de 10 %) et « 0x01 » -> pourcentage d'usure (borne haute de la tranche) ou None."""
    v = []
    for x in (life_time or "").split()[:2]:
        try:
            n = int(x, 16)
        except ValueError:
            continue
        if 1 <= n <= 11:
            v.append(min(100, n * 10))
    try:
        e = int((pre_eol or "").strip() or "0", 16)
    except ValueError:
        e = 0
    if e == 2:                       # « attention » : 80 % des blocs de réserve utilisés
        v.append(80)
    elif e == 3:                     # « urgent »
        v.append(95)
    return max(v) if v else None


def lire_nvme(texte):
    """`nvme smart-log -o json` -> {"usure_pct", "temp"}."""
    try:
        d = json.loads(texte or "")
    except (ValueError, RecursionError):
        return None
    if not isinstance(d, dict):
        return None
    u = d.get("percent_used", d.get("percentage_used"))
    t = d.get("temperature")
    return {"usure_pct": u if type(u) is int and 0 <= u <= 255 else None,
            "temp": t - 273 if type(t) is int and 200 < t < 450 else None}


def verdict(mo_s, genre):
    """Phrase claire pour une vitesse d'écriture (Mo/s)."""
    # seuils à étalonner sur la tour : 16 Mo avec synchronisation donne des chiffres plutôt pessimistes (A66-12)
    nom = {"sd": "une carte SD", "nvme": "un SSD NVMe", "usb": "un SSD USB", "ssd": "un SSD", "hdd": "un disque dur"}.get(genre, "ce disque")
    bon, bas = {"sd": (10, 4), "nvme": (150, 40), "hdd": (40, 15)}.get(genre, (60, 20))
    if mo_s >= bon:
        return "ok", "correct pour %s" % nom
    piste = {"usb": "essaie un port USB 3 (bleu) ou un autre câble", "sd": "une carte SD ralentit en vieillissant"}.get(
        genre, "la tour est peut-être occupée")
    return ("warn", "plus lent que prévu pour %s : %s" % (nom, piste)) if mo_s >= bas else \
        ("err", "bien plus lent que prévu pour %s : %s" % (nom, piste))


class SanteStockage:
    def __init__(self, sys, state, storage, tasks):
        self.sys, self.state, self.storage, self.tasks = sys, state, storage, tasks
        self.disques = []
        self.t = None                       # date du dernier relevé
        self._mono = None
        self._compte = None                 # le journal du noyau a-t-il pu être lu ?
        self._en_ecriture = set()           # disques suivis vus montés en écriture depuis le démarrage du démon
        self._activite = {}                 # disque -> (compteurs de /sys/block/<d>/stat, dernière réponse du disque)
        self._essai = None                  # monotonic du dernier essai d'écriture
        self.verrou = threading.Lock()

    def du(self):
        return self._mono is None or self.sys.monotonic() - self._mono >= PERIODE_S

    def prochain(self):
        """Date (epoch) du prochain relevé automatique, ou None s'il n'y en a pas encore eu."""
        return int(self.t + PERIODE_S) if self.t else None

    # --- relevé ----------------------------------------------------------------------------------------------
    def _temperature(self, d):
        for f in self.sys.glob("/sys/block/%s/device/hwmon*/temp1_input" % d) \
                + self.sys.glob("/sys/block/%s/device/hwmon/hwmon*/temp1_input" % d):
            try:
                t = int((self.sys.read(f, "") or "").strip()) // 1000
            except ValueError:
                continue
            if 0 < t < 120:
                return t
        return None

    def _compteurs(self, d):
        return (self.sys.read("/sys/block/%s/stat" % d, "") or "").split() or None

    def _rien_fait(self, d):
        """Aucune lecture ni écriture depuis le dernier relevé (A66-12) : la dernière réponse du disque vaut encore."""
        a = self._activite.get(d)
        return bool(a and a[0] and a[0] == self._compteurs(d))

    def _un(self, d, erreurs, seule):
        ident, genre = d["id"], d["type"]
        o = {"id": ident, "genre": genre, "genre_nom": GENRES.get(genre, "Disque"), "systeme": bool(d["systeme"]),
             "nom": "Système" if d["systeme"] else propre(d.get("nom") or d.get("modele") or "Disque", 40),
             "modele": propre(d.get("modele") or "", 40), "taille": d.get("taille"), "usure_pct": None, "usure_note": None, "usure_estimee": False,
             "sain": None, "secteurs": None, "temp": None,
             "erreurs": None if erreurs is None else erreurs.get(ident, 0), "lecture_seule": bool(seule.get(ident))}
        if genre == "sd":
            b = "/sys/block/%s/device/" % ident
            o["usure_pct"] = usure_mmc(self.sys.read(b + "life_time", ""), self.sys.read(b + "pre_eol_info", ""))
        elif self._rien_fait(ident):
            o.update(self._activite[ident][1])
        else:
            s = self.storage.smart(d["chemin"]) if self.sys.which("smartctl") else None
            if s:
                u = s.get("usure_pct")
                o.update(usure_pct=min(100, u) if type(u) is int and u >= 0 else None,
                         usure_estimee=s.get("usure_estimee") is True,
                         sain=s["sain"] if isinstance(s.get("sain"), bool) else None,
                         secteurs=s["secteurs_realloues"] if type(s.get("secteurs_realloues")) is int else None,
                         temp=s["temp"] if type(s.get("temp")) is int and 0 < s["temp"] < 120 else None)
            elif genre == "nvme" and self.sys.which("nvme"):
                r = self.sys.run(["nvme", "smart-log", "-o", "json", "/dev/" + ident], timeout=15)
                v = lire_nvme(r.out) if r.ok else None
                if v:
                    o.update(usure_pct=None if v["usure_pct"] is None else min(100, v["usure_pct"]), temp=v["temp"])
            self._activite[ident] = (self._compteurs(ident), {k: o[k] for k in ("usure_pct", "usure_estimee", "sain", "secteurs", "temp")})
        if o["temp"] is None:
            o["temp"] = self._temperature(ident)
        if o["usure_pct"] is None:
            o["usure_note"] = SANS_USURE
        return o

    def relever(self, force=False):
        """Relevé complet ; rend le dernier s'il a moins d'une heure (sauf `force`, réservé aux essais)."""
        with self.verrou:
            if not force and not self.du():
                return self.disques
            self._mono = self.sys.monotonic()
            r = self.sys.run(CMD_NOYAU, timeout=20)
            erreurs = compter_erreurs(r.out) if r.ok else None
            seule = self.seule_maintenant()
            out = []
            for d in self.storage.disks():
                if not RE_DISQUE.fullmatch(str(d.get("id"))) or len(out) >= 12:
                    continue
                # un lecteur de cartes vide ou une clé jamais montée n'intéresse personne ici
                if not (d["systeme"] or d["montage"] or d["miroir"] or any(p["montage"] for p in d["partitions"])):
                    continue
                out.append(self._un(d, erreurs, seule))
            self.disques, self._compte, self.t = out, erreurs is not None, int(self.sys.now())
            return out

    def passes_en_ro(self):
        """Disques suivis en lecture seule que ce démon avait VUS en écriture (une lecture de /proc/mounts) : eux seuls
        donnent une alerte."""
        m = montages_suivis(self.sys.read("/proc/mounts", ""))
        self._en_ecriture |= {d for d, ro in m.items() if not ro}
        return {d: True for d, ro in m.items() if ro and d in self._en_ecriture}

    def seule_maintenant(self):
        """Pour l'affichage et le diagnostic : aussi un disque déjà en lecture seule au démarrage du démon, si /etc/fstab le
        voulait en écriture (système de fichiers abîmé). Un montage « ro » voulu n'y est jamais."""
        mounts = self.sys.read("/proc/mounts", "")
        out = self.passes_en_ro()
        ro = [d for d, v in montages_suivis(mounts).items() if v and d not in out]
        if ro:
            fstab = self.sys.read("/etc/fstab", "")
            out.update({d: True for d in ro if not voulu_ro(fstab, mounts, d)})
        return out

    def resume(self):
        """Ce qui part dans l'état du nœud : le strict nécessaire aux alertes du hub."""
        seule = self.passes_en_ro()
        out = [{"id": d["id"], "nom": d["nom"], "usure_pct": d["usure_pct"], "usure_estimee": d["usure_estimee"], "erreurs": d["erreurs"], "sain": d["sain"],
                "lecture_seule": bool(seule.get(d["id"]))} for d in self.disques]
        vus = {d["id"] for d in out}
        out += [{"id": k, "nom": "Système" if k == self._racine() else k, "usure_pct": None, "usure_estimee": False,
                 "erreurs": None, "sain": None, "lecture_seule": True} for k in seule if k not in vus]
        return out

    def _racine(self):
        for ligne in (self.sys.read("/proc/mounts", "") or "").splitlines():
            p = ligne.split()
            if len(p) > 1 and p[1] == "/" and p[0].startswith("/dev/"):
                return disque_de(p[0])
        return None

    # --- essai d'écriture ----------------------------------------------------------------------------------------
    def dernier_essai(self):
        e = self.state.get("essai_ecriture")
        if not isinstance(e, dict) or type(e.get("t")) is not int or not isinstance(e.get("mo_s"), (int, float)):
            return None
        niveau, texte = verdict(e["mo_s"], e.get("genre"))
        return {"t": e["t"], "mo_s": round(float(e["mo_s"]), 1), "niveau": niveau, "texte": texte}

    def attente_essai(self):
        """Secondes avant de pouvoir relancer un essai (0 = maintenant). Tient aussi après un redémarrage du démon."""
        reste = 0
        if self._essai is not None:
            reste = ESSAI_PAUSE_S - (self.sys.monotonic() - self._essai)
        e = self.dernier_essai()
        if e and 0 <= self.sys.now() - e["t"] < ESSAI_PAUSE_S:
            reste = max(reste, ESSAI_PAUSE_S - (self.sys.now() - e["t"]))
        return int(max(0, reste))

    def essayer(self):
        """Lance l'essai (tâche de fond). Les refus viennent avant tout octet écrit."""
        a = self.attente_essai()
        if a:
            raise ApiError(429, "Un essai d'écriture par heure au plus (il use un peu le disque) : réessaie dans %d min."
                           % max(1, a // 60), "trop_vite", attente_s=a)
        v = self.sys.statvfs(DOSSIER_ETAT) or self.sys.statvfs("/")
        if not v or v[1] < ESSAI_OCTETS + ESSAI_PLACE:
            raise ApiError(409, "Pas assez de place libre sur le disque du système pour l'essai : libère d'abord de "
                                "l'espace (page Stockage).", "place")
        if self._racine() in self.seule_maintenant():
            raise ApiError(409, "Le disque du système est en lecture seule : rien ne peut y être écrit.", "lecture_seule")
        racine = self._racine()
        genre = next((d["genre"] for d in self.disques if d["id"] == racine), "sd" if (racine or "").startswith("mmc") else
                     "nvme" if (racine or "").startswith("nvme") else "usb")

        def job(task):
            self._essai = self.sys.monotonic()
            r = self.sys.essai_ecriture(DOSSIER_ETAT, ESSAI_OCTETS)
            if not r:
                raise ApiError(500, "Le disque a refusé l'écriture : regarde sa santé ci-dessus.", "ecriture")
            mo_s = round(r[0] / 1e6 / r[1], 1)
            self.state.set("essai_ecriture", {"t": int(self.sys.now()), "mo_s": mo_s, "genre": genre})
            return "%s Mo/s : %s." % (str(mo_s).replace(".", ","), verdict(mo_s, genre)[1])
        return self.tasks.start("essai_ecriture", "Essai de vitesse d'écriture", job, None, "essai_ecriture")

    def status(self):
        seule = self.seule_maintenant()
        return {"t": self.t, "disques": [dict(d, lecture_seule=bool(seule.get(d["id"]))) for d in self.disques],
                "erreurs_lues": self._compte, "essai": self.dernier_essai(), "essai_attente_s": self.attente_essai(),
                "prochain": self.prochain()}

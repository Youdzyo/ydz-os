"""Services du nœud et du hub : mises à jour, Wake-on-LAN, écran."""
import re

from . import config
from .core import ApiError, effacable

MAJ_LOG = "/var/log/ydz/maj.log"
MAJ_UNIT = "ydz-maj"


# --- mises à jour (chaque nœud) ----------------------------------------------
def parse_upgradable(text):
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"^([a-z0-9][a-z0-9.+-]*)/\S+\s+(\S+)\s", line)
        if m:
            out.append({"paquet": m.group(1), "version": m.group(2)})
    return out


class Updates:
    def __init__(self, sys, conf, state, tasks, base):
        self.sys, self.conf, self.state, self.tasks, self.base = sys, conf, state, tasks, base

    def running(self):
        r = self.sys.run(["systemctl", "is-active", MAJ_UNIT + ".service"], timeout=5)
        return r.out.strip() in ("active", "activating")

    def status(self):
        st = self.state.get("maj", {})
        log = (self.sys.read(MAJ_LOG, "") or "").splitlines()[-25:]
        return {"version": config.version(), "paquets": st.get("paquets"), "liste": st.get("liste", []),
                "derniere_verif": st.get("verif"), "derniere_maj": st.get("fait"),
                "redemarrage_requis": self.sys.exists("/run/reboot-required"),
                "auto_securite": self.conf.flag("maj_auto"), "en_cours": self.running(), "journal": log}

    def check(self):
        def job(task):
            r = self.sys.run(["apt-get", "update", "-q"], timeout=600)
            task.log(r.out[-800:] + r.err[-400:])
            if not r.ok:
                raise ApiError(500, "Impossible de joindre les dépôts (pas d'Internet ?).", "apt")
            lst = parse_upgradable(self.sys.run(["apt", "list", "--upgradable"], timeout=120).out)
            st = dict(self.state.get("maj", {}), paquets=len(lst), liste=lst[:40], verif=int(self.sys.now()))
            self.state.set("maj", st)
            return "%d mise(s) à jour disponible(s)." % len(lst) if lst else "Tout est à jour."
        return self.tasks.start("maj", "Recherche de mises à jour", job, None, "maj")

    def apply(self):
        """Lance la mise à jour dans une unité systemd à part : elle survit au
        redémarrage du démon et n'est pas soumise à son bac à sable."""
        if self.running():
            raise ApiError(409, "Une mise à jour est déjà en cours sur ce nœud.", "occupe")
        r = self.sys.run(["systemd-run", "--unit=" + MAJ_UNIT, "--collect", "--quiet",
                          "--description=Mise à jour YDZ OS", "--property=TimeoutStartSec=3h",
                          self.base + "/bin/ydz", "maj", "--appliquer", "--oui"], timeout=20)
        if not r.ok:
            raise ApiError(500, "La mise à jour n'a pas pu démarrer (%s)." % r.err.strip()[:120], "systemd")
        return True


# --- Wake-on-LAN (hub) ---------------------------------------------------------
def magic_packet(mac):
    h = re.sub(r"[^0-9A-Fa-f]", "", mac or "")
    if len(h) != 12:
        raise ValueError("adresse MAC invalide")
    return b"\xff" * 6 + bytes.fromhex(h) * 16


class Wol:
    def __init__(self, sys, conf, state):
        self.sys, self.conf, self.state = sys, conf, state
        self._ping = {}
        # 1.0.71 : adresse MAC -> (instant monotone, origine, epoch) du dernier allumage ou de la dernière extinction que QUELQU'UN a demandés
        # (jamais ceux de la sauvegarde de la nuit)
        self.demandes, self.extinctions = {}, {}
        self.traces = []                   # allumages causés par une allée ou venue : « allumé depuis » les daterait (oublier)

        self.maison_pc = None              # 1.0.71 : fonction -> le bloc « pc » de maison.py

    CLE = "/var/lib/ydz/cle-pc"            # clé SSH de forge pour éteindre les PC (Windows OpenSSH)
    HOTES = "/var/lib/ydz/hotes-pc"

    def targets(self):
        t = [{"id": "pc", "nom": self.conf.get("wol_nom"), "mac": self.conf.get("wol_mac").upper(),
              "diffusion": self.conf.get("wol_diffusion"), "ip": self.conf.get("wol_ip"), "fixe": True,
              "utilisateur": self.conf.get("wol_utilisateur")}]
        return t + [dict(x, fixe=False) for x in self.state.get("wol", [])]

    def _online(self, ip):
        if not ip:
            return None
        now = self.sys.monotonic()
        c = self._ping.get(ip)
        if c and now - c[0] < 10:
            return c[1]
        ok = self.sys.run(["ping", "-c", "1", "-W", "1", ip], timeout=3).ok
        if not ok and hasattr(self.sys, "tcp_ouvert"):
            # Windows bloque souvent le ping : on essaie SSH, partage de fichiers, bureau à distance
            ok = any(self.sys.tcp_ouvert(ip, port, 0.4) for port in (22, 445, 3389))
        self._ping[ip] = (now, ok)
        return ok

    def status(self):
        return {"cibles": [dict(t, en_ligne=self._online(t.get("ip"))) for t in self.targets()]}

    def wake(self, tid, nuit=False, origine=()):
        """`nuit` (1.0.71) : c'est la sauvegarde de la nuit qui réveille le PC, pour elle seule. Tout le reste (bouton, routine, raccourci,
        réveil programmé) veut dire « quelqu'un veut cette machine allumée », même si le paquet ne part pas."""
        t = next((x for x in self.targets() if x["id"] == tid), None)
        if not t:
            raise ApiError(404, "Machine inconnue.", "cible")
        if not nuit:
            self.demandes[self._cle(t)] = (self.sys.monotonic(), tuple(origine), int(self.sys.now()))
            if effacable():
                self.traces = self.traces[-19:] + [int(self.sys.now())]
        pkt = magic_packet(t["mac"])
        ok = False
        for _ in range(3):
            ok = self.sys.udp_broadcast(t["diffusion"], 9, pkt) or ok
        if not ok:
            raise ApiError(500, "Le paquet de réveil n'a pas pu être envoyé (réseau coupé ?).", "reseau")
        self._ping.pop(t.get("ip"), None)
        return t

    @staticmethod
    def _cle(t):
        return re.sub(r"[^0-9A-F]", "", t["mac"].upper())

    def voulu_depuis(self, tid, mono):
        """1.0.71 : quelqu'un a-t-il demandé cette machine allumée depuis l'instant (monotone) `mono` ?"""
        t = next((x for x in self.targets() if x["id"] == tid), None)
        d = self.demandes.get(self._cle(t)) if t else None
        return d is not None and d[0] >= mono

    def cause(self, tid, allume, delai):
        """1.0.71 (B71-07) : l'origine de qui a demandé cet allumage (ou cette extinction) depuis moins de `delai` secondes ; None : on ne sait pas."""
        t = next((x for x in self.targets() if x["id"] == tid), None)
        d = (self.demandes if allume else self.extinctions).get(self._cle(t)) if t else None
        return d[1] if d is not None and self.sys.monotonic() - d[0] < delai else None

    def oublier(self, avant=None):
        """1.0.71 (B71-01) : « PC allumé depuis », quand c'est une allée ou venue du téléphone qui l'a fait allumer."""
        pc = self.maison_pc() if self.maison_pc else None
        if avant is None and pc and pc.get("depuis") and any(0 <= pc["depuis"] - x < 1200 for x in self.traces):
            pc["depuis"] = None
        self.traces = [x for x in self.traces if avant is not None and x >= avant]

    def _ssh(self, t, commande):
        """Une commande FIXE sur un PC Windows, par la clé de la tour ; réponse bornée (sysapi.run_borne)."""
        return self.sys.run_borne(["ssh", "-i", self.CLE, "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                                   "-o", "StrictHostKeyChecking=accept-new", "-o", "UserKnownHostsFile=" + self.HOTES,
                                   "%s@%s" % (t.get("utilisateur") or self.conf.get("wol_utilisateur"), t["ip"]), commande], timeout=20)

    # --- extinction à distance (SSH vers Windows) ---------------------------------------
    def cle_publique(self):
        """Crée la clé de forge au besoin et renvoie sa partie publique."""
        if not self.sys.exists(self.CLE + ".pub"):
            r = self.sys.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "ydz-%s" % self.sys.hostname(), "-f", self.CLE], timeout=20)
            if not r.ok:
                raise ApiError(500, "Impossible de créer la clé SSH : %s" % (r.err or r.out).strip()[:200], "cle")
        return (self.sys.read(self.CLE + ".pub", "") or "").strip()

    def eteindre(self, tid, origine=()):
        t = next((x for x in self.targets() if x["id"] == tid), None)
        if not t:
            raise ApiError(404, "Machine inconnue.", "cible")
        if not t.get("ip"):
            raise ApiError(400, "Il faut l'adresse IP de la machine pour l'éteindre.", "ip")
        if not self.sys.exists(self.CLE):
            raise ApiError(409, "L'extinction n'est pas encore configurée sur ce PC : ouvre « Configurer l'extinction ».", "non_configure")
        self.extinctions[self._cle(t)] = (self.sys.monotonic(), tuple(origine), int(self.sys.now()))
        r = self._ssh(t, self.ETEINDRE)
        if not r.ok:
            detail = (r.err or r.out).strip().splitlines()
            raise ApiError(502, "Le PC n'a pas accepté l'ordre d'extinction%s." %
                           (" (%s)" % detail[-1][:160] if detail else ""), "ssh")
        self._ping.pop(t.get("ip"), None)
        return t

    # 1.0.71 : programmes dont la seule présence veut dire « ne pas éteindre » : une session Windows est ouverte (même verrouillée, même
    # sans personne devant), ou une mise à jour ou une installation est en cours.
    PAS_LIBRE = {"explorer.exe": "une session Windows est ouverte", "userinit.exe": "quelqu'un ouvre une session",
                 "tiworker.exe": "Windows installe une mise à jour", "trustedinstaller.exe": "Windows installe une mise à jour",
                 "msiexec.exe": "une installation est en cours", "wusa.exe": "Windows installe une mise à jour",
                 "setuphost.exe": "Windows se met à niveau"}

    # Ce que la session 1 montre quand personne n'a ouvert de session : l'écran d'ouverture. Tout autre programme hors de la session 0 (celle
    # des services) appartient à quelqu'un.
    ECRAN_OUVERTURE = {"csrss.exe", "winlogon.exe", "logonui.exe", "dwm.exe", "fontdrvhost.exe"}
    PORTS_SERVIS = (22, 445, 3389)          # SSH, partage de fichiers, bureau à distance
    # Les commandes envoyées au PC : des constantes. YDZ-FIN, en dernière ligne, prouve que la réponse est entière.
    ETEINDRE = "shutdown /s /f /t 5"
    FIN = "YDZ-FIN"
    PROGRAMMES = 'cmd /c "tasklist /NH /FO CSV && echo YDZ-FIN"'
    CONNEXIONS = ('cmd /c "netstat -n -p TCP && echo YDZ-FIN"', 'cmd /c "netstat -n -p TCPv6 && echo YDZ-FIN"')
    RE_PROGRAMME = re.compile(r'"([^"]{1,100})","\d{1,10}","[^"]{0,60}","(\d{1,10})","[^"]{0,40}"')
    RE_CONNEXION = re.compile(r"TCP\s+(\d{1,3}(?:\.\d{1,3}){3}|\[[0-9A-Fa-f:.%]{2,60}\]):(\d{1,5})\s+(\d{1,3}(?:\.\d{1,3}){3}|\[[0-9A-Fa-f:.%]{2,60}\]):(\d{1,5})\s+([A-Z_0-9]{4,20})")
    ETATS_FINIS = {"TIME_WAIT", "CLOSE_WAIT", "FIN_WAIT_1", "FIN_WAIT_2", "LAST_ACK", "CLOSING", "CLOSED", "SYN_SENT", "LISTENING"}

    def _lignes(self, t, commande):
        """Les lignes de la réponse, ou None si elle n'est pas entière (code, borne, ligne YDZ-FIN en dernier)."""
        r = self._ssh(t, commande)
        l = (r.out or "").replace("\r", "").split("\n")
        while l and not l[-1].strip():
            l.pop()
        return l[:-1] if r.ok and l and l[-1].strip() == self.FIN else None

    def occupation(self, tid):
        """1.0.71 : le PC est-il libre ? (« libre », « occupe » ou « inconnu », raison). L'extinction à la main ne vérifie rien : Justin
        décide. Celle que la tour décide seule passe par ici, et seul « libre » l'autorise. Trois commandes FIXES, par la même clé SSH :
        la liste des programmes (une session Windows, une mise à jour), puis celles des connexions (un autre appareil s'en sert). Une
        réponse absente, coupée, trop longue ou qu'on ne comprend pas EN ENTIER donne « inconnu »."""
        t = next((x for x in self.targets() if x["id"] == tid), None)
        if not t or not t.get("ip") or not self.sys.exists(self.CLE):
            return "inconnu", "l'extinction à distance n'est pas configurée"
        muet = ("inconnu", "le PC n'a pas dit ce qui tourne")
        l = self._lignes(t, self.PROGRAMMES)
        l = [self.RE_PROGRAMME.fullmatch(x) for x in l if x] if l is not None else [None]
        if not all(l):                                       # une ligne de travers : peut-être justement celle qui compte
            return muet
        noms = {m.group(1).lower() for m in l}
        for n, raison in self.PAS_LIBRE.items():
            if n in noms:
                return "occupe", raison
        if any(int(m.group(2)) and m.group(1).lower() not in self.ECRAN_OUVERTURE for m in l):
            return "occupe", "une session Windows est ouverte"
        if len(noms) < 10 or not {"lsass.exe", "svchost.exe", "services.exe", "tasklist.exe"} <= noms:
            return muet
        return self._connexions(t)

    def _connexions(self, t):
        """Un autre appareil que la tour se sert-il du PC (partage de fichiers, SSH, bureau à distance), en IPv4 ou en IPv6 ?"""
        muet = ("inconnu", "le PC n'a pas dit qui s'en sert")
        moi, vue, autre = self.sys.ip_vers(t["ip"]), False, False
        for commande in self.CONNEXIONS:
            lignes = self._lignes(t, commande)
            if lignes is None:
                return muet
            for l in (x.strip() for x in lignes if x.strip()):
                if not l.startswith("TCP"):
                    if re.search(r"\d:\d|\]:\d", l):       # une connexion écrite autrement que prévu
                        return muet
                    continue                                 # titres (« Connexions actives », « Proto Adresse locale… »)
                m = self.RE_CONNEXION.fullmatch(l)
                if not m:
                    return muet
                ici, port, la, etat = m.group(1), int(m.group(2)), m.group(3), m.group(5)
                if port not in self.PORTS_SERVIS or la == ici or la.startswith(("127.", "[::1]")) or etat in self.ETATS_FINIS:
                    continue
                if etat != "ESTABLISHED":
                    return muet
                if la == moi:
                    vue = vue or port == 22                  # notre propre connexion SSH : la preuve que la liste se lit bien
                else:
                    autre = True
        if autre:
            return "occupe", "un autre appareil s'en sert (fichiers partagés, SSH ou bureau à distance)"
        return ("libre", None) if vue else muet

    def add(self, nom, mac, diffusion, ip=""):
        if not isinstance(nom, str) or not 0 < len(nom.strip()) <= 40:
            raise ApiError(400, "Donne un nom à la machine (40 caractères au plus).", "nom")
        if not isinstance(mac, str) or not config._RE_MAC.match(mac):
            raise ApiError(400, "Adresse MAC invalide (forme attendue : 20:0B:74:6A:0B:6C).", "mac")
        for k, v in (("diffusion", diffusion), ("ip", ip)):
            if (v or k == "diffusion") and not (isinstance(v, str) and config._RE_IP.match(v)):
                raise ApiError(400, "Adresse « %s » invalide." % k, k)
        cur = list(self.state.get("wol", []))
        if len(cur) >= 12:
            raise ApiError(409, "Trop de machines enregistrées.", "limite")
        n = self._dernier_num(cur) + 1       # 1.0.71 (A71-21) : jamais celui d'une machine supprimée, qu'une routine viserait encore
        t = {"id": "m%d" % n, "nom": nom.strip(), "mac": mac.upper().replace("-", ":"),
             "diffusion": diffusion, "ip": ip or ""}
        self.state.set_plusieurs({"wol": cur + [t], "wol_num": n})
        return t

    def _dernier_num(self, cur):
        g = self.state.get("wol_num")
        nums = [int(x["id"][1:]) for x in cur if re.fullmatch(r"m\d{1,9}", str(x.get("id")))]
        return max([g if type(g) is int and 0 <= g < 10 ** 9 else 0] + nums)

    def remove(self, tid):
        cur = list(self.state.get("wol", []))
        left = [x for x in cur if x["id"] != tid]
        if len(left) == len(cur):
            raise ApiError(404 if tid != "pc" else 403,
                           "Machine inconnue." if tid != "pc" else
                           "Le PC par défaut se modifie dans /etc/ydz/ydz.conf (clés wol_*).", "cible")
        self.state.set_plusieurs({"wol": left, "wol_num": self._dernier_num(cur)})


# --- écran du CROWN (hub) --------------------------------------------------------
class Screen:
    CONF = "/etc/ydz/ydz.conf"

    def __init__(self, sys, conf, state):
        self.sys, self.conf, self.state = sys, conf, state
        self.last = sys.monotonic()
        self.asleep = False
        self.path = None
        self._lum = None                  # 1.0.68 : luminosité de la télécommande (en mémoire, jamais écrite)
        self.soleil = None                # 1.0.69 : luminosité baissée après le coucher du soleil (ciel.py), en mémoire
        self.sur_manuel = None            # 1.0.69 : fonction(durable), appelée quand Justin règle la luminosité lui-même
        self._find()
        self._apply()

    def _find(self):
        c = self.sys.glob("/sys/class/backlight/*")
        self.path = c[0] if c else None
        try:
            self.max = int((self.sys.read(self.path + "/max_brightness", "") or "").strip()) if self.path else 0
        except ValueError:
            self.max = 0

    def _apply(self):
        if not self.path or not self.max:
            return
        if self.asleep:
            self.sys.write_sys(self.path + "/brightness", 0)
            self.sys.write_sys(self.path + "/bl_power", 4)
        else:
            pct = max(5, min(100, self.luminosite()))
            self.sys.write_sys(self.path + "/bl_power", 0)
            self.sys.write_sys(self.path + "/brightness", max(1, self.max * pct // 100))

    def reglee(self):
        """Le réglage de Justin (Réglages › Général), sans la télécommande ni le soleil."""
        return int(self.state.get("ecran_lum", 80))

    def voulue(self):
        """La luminosité choisie par Justin (télécommande, sinon Réglages) : ce que montrent les curseurs."""
        return self._lum if self._lum is not None else self.reglee()

    def luminosite(self):
        """Celle de l'écran : le soleil ne peut que la baisser (A69-07)."""
        return self.voulue() if self.soleil is None else min(self.soleil, self.voulue())

    def _a_la_main(self, durable):
        self.soleil = None
        if self.sur_manuel is not None:
            self.sur_manuel(durable)

    def eclairer(self, pct):
        """1.0.68 : télécommande de l'écran : jusqu'au prochain réglage ou redémarrage du démon, sans rien écrire."""
        self._lum = pct
        self._a_la_main(False)
        self.activity()
        self._apply()

    def dormir(self):
        """1.0.68 : mise en veille tout de suite ; un toucher (ou une sonnerie) la termine, comme la veille ordinaire. Un écran
        sans rétroéclairage pilotable reste allumé : sa page devient noire (voir ecran_vivant.py, qui borne cette veille)."""
        self.asleep = True
        self._apply()

    def activity(self):
        self.last = self.sys.monotonic()
        if self.asleep:
            self.asleep = False
            self._apply()
            return True
        return False

    def tick(self):
        if not self.path:
            if self.sys.monotonic() - self.last > 60:
                self.last = self.sys.monotonic()
                self._find()
            return
        mins = int(self.state.get("ecran_veille", 10))
        if mins and not self.asleep and self.sys.monotonic() - self.last > mins * 60:
            self.asleep = True
            self._apply()

    def set(self, luminosite=None, veille_min=None, rotation=None):
        restart = False
        if luminosite is not None:
            if not isinstance(luminosite, int) or isinstance(luminosite, bool) or not 5 <= luminosite <= 100:
                raise ApiError(400, "La luminosité va de 5 à 100.", "luminosite")
            self._lum = None
            self.state.set("ecran_lum", luminosite)
            self._a_la_main(True)
        if veille_min is not None:
            if not isinstance(veille_min, int) or isinstance(veille_min, bool) or not 0 <= veille_min <= 240:
                raise ApiError(400, "La veille va de 0 (jamais) à 240 minutes.", "veille")
            self.state.set("ecran_veille", veille_min)
        if rotation is not None:
            if isinstance(rotation, bool) or not isinstance(rotation, int) or rotation not in (0, 90, 180, 270):
                raise ApiError(400, "Rotation possible : 0, 90, 180 ou 270.", "rotation")
            if str(rotation) != self.conf.get("rotation"):
                self.sys.write(self.CONF, config.update_conf_text(self.sys.read(self.CONF, ""),
                                                                  {"rotation": str(rotation)}), mode=0o644)
                self.conf.vals["rotation"] = str(rotation)
                restart = True
        self.activity()
        self._apply()
        if restart:   # le kiosque relit la rotation à son démarrage
            self.sys.spawn(["systemctl", "--no-block", "restart", "ydz-kiosk.service"])
        return restart

    def set_curseur(self, visible):
        """1.0.12 : curseur de la souris sur l'écran HDMI (curseur=oui|non dans ydz.conf). labwc ne lit le
        thème de curseurs qu'à son démarrage : le kiosque redémarre. Retourne True si quelque chose a changé."""
        if not isinstance(visible, bool):
            raise ApiError(400, "Champ « curseur » invalide (vrai ou faux).", "curseur")
        v = "oui" if visible else "non"
        if v == self.conf.get("curseur"):
            return False
        self.sys.write(self.CONF, config.update_conf_text(self.sys.read(self.CONF, ""), {"curseur": v}), mode=0o644)
        self.conf.vals["curseur"] = v
        self.sys.spawn(["systemctl", "--no-block", "restart", "ydz-kiosk.service"])
        return True

    def status(self):
        return {"present": bool(self.path and self.max), "luminosite": self.voulue(),
                **({"soleil": self.luminosite()} if self.luminosite() != self.voulue() else {}),      # 1.0.69 : baissée par le soleil
                "veille_min": int(self.state.get("ecran_veille", 10)), "en_veille": self.asleep,
                "rotation": self.conf.int("rotation"), "rotations": [0, 90, 180, 270],
                "kiosk": self.conf.get("kiosk"), "largeur": 1280, "hauteur": 720}

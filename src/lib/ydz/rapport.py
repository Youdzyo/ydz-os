"""Rapport du mois (1.0.60) : le bilan d'un mois de la tour, le 1er du mois suivant.

Tout vient de ce que le démon voit DÉJÀ ; seulement des nombres et des libellés fixes, aucun texte venu d'ailleurs :
  - données 4G : le compteur de 1.0.59 (donnees.py) garde déjà 12 mois (octets reçus et envoyés par mois) : lu tel quel,
    rapporté au forfait réglé (si la période du forfait ne commence pas le 1er, la part est une approximation : dit) ;
  - le reste n'est pas gardé assez longtemps ailleurs (historique : 7 jours ; journal d'activité : 2000 lignes ; état de
    la sauvegarde : la dernière seulement) : un PETIT CUMUL MENSUEL est tenu ici, sous la clé « rapport » de l'état :
      fonctionnement      secondes où le démon tournait (relevé chaque minute, écart borné à 2 minutes) ;
      redémarrages        changement de /proc/sys/kernel/random/boot_id au démarrage du démon (Pi redémarré) ;
      température         somme, nombre et maximum de la température du Pi le plus chaud, une fois par minute ;
      sauvegardes         réussies, ratées, vérifiées (sauvegarde.py appelle compter) ;
      mises à jour        de YDZ OS installées : version plus récente au démarrage du démon que celle notée ;
      alertes             par niveau (critique, attention, information), comptées au passage dans Hub.alerte ;
      apps                installées ou retirées : la liste des apps de chaque Pi EN LIGNE comparée minute après
                          minute (un Pi hors ligne ne « retire » rien) ;
      agents              missions d'équipe et tâches d'agents terminées (agents.py appelle compter) ;
      appareils inconnus  vus pour la première fois sur le réseau (voisins.py appelle compter).
    12 mois gardés, quelques nombres par mois. Écriture de l'état AU PLUS une fois par jour (le premier relevé d'un
    nouveau jour, donc aussi au changement de mois ; jamais dans l'heure qui suit le démarrage du démon), plus à
    l'arrêt du démon. Un démon tué perd au plus la journée en
    cours des compteurs (pas le mois).

Alerte : le 1er du mois, à partir de 09:00, « Le rapport de novembre est prêt » (type « rapport », niveau info, une
fois : le mois annoncé est noté ; budget de notifications à part, voir notifs.Limiteur). Le même jour, /api/etat porte
un aperçu (bloc du rapport du matin).

État persisté abîmé (fichier modifié à la main) : chaque nombre est revérifié (entier ou décimal fini, borné) ; ce qui
ne passe pas retombe à zéro, un mois illisible est oublié. Rien n'est jamais exécuté.
"""
import re
import threading
import time

from . import config

CLE = "rapport"
MOIS_GARDES = 12
RELEVE_S = 60                     # un relevé par minute
ECART_MAX_S = 120                 # écart compté au plus entre deux relevés (démon suspendu, horloge qui saute)
HEURE_ANNONCE = 9
BOOT = "/proc/sys/kernel/random/boot_id"
COMPTEURS = ("redemarrages", "sauvegardes_ok", "sauvegardes_ratees", "sauvegardes_verifiees", "maj_ydz",
             "alertes_crit", "alertes_warn", "alertes_info", "apps_installees", "apps_retirees", "missions",
             "taches_agents", "inconnus")
MAX_COMPTEUR = 10 ** 9
MOIS_MIN = "2024-01"              # A60-08 : avant, l'horloge n'est pas réglée (Pi sans pile) : jamais archivé
NOMS_MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre")
RE_MOIS = re.compile(r"(19|20)\d\d-(0[1-9]|1[0-2])")
RE_JOUR = re.compile(r"(19|20)\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])")
RE_BOOT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
RE_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")
RE_APP = re.compile(r"[a-z0-9-]{1,40}")
RE_NOEUD = re.compile(r"[a-z0-9-]{1,32}")


def mois_de(t):
    return time.strftime("%Y-%m", time.localtime(t))


def nom_mois(cle, annee=False):
    a, m = cle.split("-")
    return "%s %s" % (NOMS_MOIS[int(m) - 1], a) if annee else NOMS_MOIS[int(m) - 1]


def mois_precedent(cle):
    a, m = int(cle[:4]), int(cle[5:7])
    return "%04d-%02d" % ((a, m - 1) if m > 1 else (a - 1, 12))


def debut_mois(cle):
    """Epoch du 1er du mois à 00:00, heure locale de la tour."""
    return int(time.mktime((int(cle[:4]), int(cle[5:7]), 1, 0, 0, 0, 0, 0, -1)))


def fin_mois(cle):
    a, m = int(cle[:4]), int(cle[5:7])
    return debut_mois("%04d-%02d" % ((a, m + 1) if m < 12 else (a + 1, 1)))


def _entier(v, lo=0, hi=MAX_COMPTEUR):
    return type(v) is int and lo <= v <= hi


def _decimal(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and lo <= v <= hi


def _version(v):
    try:
        return tuple(int(x) for x in v.split("."))
    except (AttributeError, ValueError):
        return None


def nouveau_mois(cle, debut):
    r = {"mois": cle, "debut": int(debut), "vu_s": 0, "temp_s": 0.0, "temp_n": 0, "temp_max": None}
    r.update({k: 0 for k in COMPTEURS})
    return r


def fusionner(rec, autre):
    """B60-08 : ajoute les compteurs de `autre` (un mois tenu par erreur) à `rec`, bornés."""
    for k in COMPTEURS:
        rec[k] = min(MAX_COMPTEUR, rec[k] + autre.get(k, 0))
    rec["vu_s"] = min(32 * 86400, rec["vu_s"] + autre.get("vu_s", 0))
    rec["temp_s"] += autre.get("temp_s", 0.0)
    rec["temp_n"] = min(32 * 1440, rec["temp_n"] + autre.get("temp_n", 0))
    if autre.get("temp_max") is not None:
        rec["temp_max"] = autre["temp_max"] if rec["temp_max"] is None else max(rec["temp_max"], autre["temp_max"])
    return rec


def propre_mois(cle, v, fini=False):
    """Un mois relu de l'état : chaque champ revérifié, None s'il est illisible."""
    if not isinstance(cle, str) or not RE_MOIS.fullmatch(cle) or not isinstance(v, dict):
        return None
    d0 = debut_mois(cle)
    r = nouveau_mois(cle, v["debut"] if _entier(v.get("debut"), d0, fin_mois(cle)) else d0)
    r["vu_s"] = v["vu_s"] if _entier(v.get("vu_s"), 0, 32 * 86400) else 0
    r["temp_n"] = v["temp_n"] if _entier(v.get("temp_n"), 0, 32 * 1440) else 0
    r["temp_s"] = float(v["temp_s"]) if _decimal(v.get("temp_s"), 0, 150.0 * 32 * 1440) and r["temp_n"] else 0.0
    r["temp_max"] = float(v["temp_max"]) if _decimal(v.get("temp_max"), -50, 150) else None
    for k in COMPTEURS:
        r[k] = v[k] if _entier(v.get(k)) else 0
    if fini:
        r["donnees_o"] = v["donnees_o"] if _entier(v.get("donnees_o"), 0, 10 ** 15) else None
        r["forfait_go"] = v["forfait_go"] if _entier(v.get("forfait_go"), 1, 1000) else None
    return r


class Rapport:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.lock = threading.RLock()
        self.ecritures = 0                 # écritures de l'état (essais)
        self._releve = None                # horloge monotone du dernier relevé
        self._sale = False
        self._demarre = self.sys.monotonic()   # première écriture au plus tôt une heure après le démarrage (sauf l'arrêt)
        self.d = self._charger()
        now = self.sys.now()
        with self.lock:
            self._changer_de_mois(now)
            self._demarrage()

    # --- état -------------------------------------------------------------------------------------
    def _charger(self):
        brut = self.state.get(CLE)
        brut = brut if isinstance(brut, dict) else {}
        now = self.sys.now()
        cle = mois_de(now)
        c = propre_mois((brut.get("courant") or {}).get("mois") if isinstance(brut.get("courant"), dict) else None,
                        brut.get("courant"))
        mois = {}
        vus = brut.get("mois") if isinstance(brut.get("mois"), dict) else {}
        for k, v in list(vus.items())[:100]:
            r = propre_mois(k, v, fini=True)
            if r is not None and k >= MOIS_MIN:
                mois[k] = r
        mois = dict(sorted(mois.items())[-MOIS_GARDES:])
        apps = {}
        va = brut.get("apps") if isinstance(brut.get("apps"), dict) else {}
        for n, l in list(va.items())[:16]:
            if isinstance(n, str) and RE_NOEUD.fullmatch(n) and isinstance(l, list):
                apps[n] = sorted({x for x in l[:64] if isinstance(x, str) and RE_APP.fullmatch(x)})
        b, v = brut.get("boot"), brut.get("version")
        a, j = brut.get("annonce"), brut.get("jour_ecrit")
        return {"courant": c or nouveau_mois(cle, now), "mois": mois, "apps": apps,
                "boot": b if isinstance(b, str) and RE_BOOT.fullmatch(b) else None,
                "version": v if isinstance(v, str) and RE_VERSION.fullmatch(v) else None,
                "annonce": a if isinstance(a, str) and RE_MOIS.fullmatch(a) else None,
                "jour_ecrit": j if isinstance(j, str) and RE_JOUR.fullmatch(j) else None}

    def _demarrage(self):
        """(sous self.lock) Pi redémarré (boot_id changé) ; YDZ OS mis à jour (version plus récente que la notée)."""
        b = (self.sys.read(BOOT, "") or "").strip()
        if RE_BOOT.fullmatch(b):
            if self.d["boot"] and self.d["boot"] != b:
                self._ajouter("redemarrages", 1)
            if self.d["boot"] != b:
                self.d["boot"] = b             # noté avec la prochaine écriture (une première fois : rien de pressé)
        v = config.version()
        if RE_VERSION.fullmatch(v or ""):
            avant = _version(self.d["version"]) if self.d["version"] else None
            if avant is not None and _version(v) > avant:
                self._ajouter("maj_ydz", 1)
            if self.d["version"] != v:
                self.d["version"] = v

    def _changer_de_mois(self, now):
        """(sous self.lock) Le mois a changé : le mois courant est rangé (avec ses données 4G), un nouveau commence.
        A60-08 / B60-08 : l'horloge peut mentir un moment (Pi sans pile avant NTP, réglage faux, horloge qui recule).
          - heure d'avant 2024 : rien ne change (l'horloge n'est pas réglée) ;
          - mois courant enregistré d'avant 2024, ou PLUS RÉCENT que le mois réel (saut dans le futur, retour en
            arrière) : ses compteurs sont reportés sur le mois réel ; si le mois réel avait été archivé entre-temps (à
            tort, pendant le saut), cette archive est rouverte et fusionnée (rien n'est perdu ni compté deux fois).
            Un saut bref ne laisse donc aucun mois fantôme ;
          - un mois déjà archivé n'est jamais écrasé."""
        cle = mois_de(now)
        c = self.d["courant"]
        if c["mois"] == cle or cle < MOIS_MIN:
            return False
        if c["mois"] < MOIS_MIN or c["mois"] > cle:
            base = self.d["mois"].pop(cle, None)
            rec = nouveau_mois(cle, max(debut_mois(cle), min(int(now), fin_mois(cle))))
            if base:
                rec.update({k: v for k, v in base.items() if k in rec})
                rec["mois"] = cle
            fusionner(rec, c)
            self.d["courant"] = rec
            self._sale = True
            return True
        if c["mois"] not in self.d["mois"]:
            fini = dict(c)
            fini.update(self._donnees(c["mois"]))
            self.d["mois"][c["mois"]] = fini
            self.d["mois"] = dict(sorted(self.d["mois"].items())[-MOIS_GARDES:])
        self.d["courant"] = nouveau_mois(cle, max(debut_mois(cle), min(int(now), fin_mois(cle))))
        self._sale = True
        return True

    def _donnees(self, cle):
        """Octets du mois (compteur de données 4G, reçus + envoyés) et forfait réglé à ce moment."""
        out = {"donnees_o": None, "forfait_go": None}
        d = getattr(self.hub, "donnees", None)
        if d is None:
            return out
        try:
            with d.lock:
                v = d.c["mois"].get(cle)
            if v:
                out["donnees_o"] = int(v[0]) + int(v[1])
            f = d.reglages().get("forfait_go")
            out["forfait_go"] = f if _entier(f, 1, 1000) else None
        except Exception:
            pass
        return out

    def _ajouter(self, cle, n):
        c = self.d["courant"]
        c[cle] = min(MAX_COMPTEUR, c[cle] + n)
        self._sale = True

    def sauver(self, force=False):
        """Au plus une écriture par jour (le premier relevé d'un nouveau jour), plus l'arrêt du démon (force)."""
        with self.lock:
            if not self._sale:
                return False
            jour = time.strftime("%Y-%m-%d", time.localtime(self.sys.now()))
            if not force and (self.d["jour_ecrit"] == jour or self.sys.monotonic() - self._demarre < 3600):
                return False
            self.d["jour_ecrit"] = jour
            out = {"v": 1, "courant": dict(self.d["courant"]), "mois": {k: dict(v) for k, v in self.d["mois"].items()},
                   "apps": {k: list(v) for k, v in self.d["apps"].items()}, "boot": self.d["boot"],
                   "version": self.d["version"], "annonce": self.d["annonce"], "jour_ecrit": jour}
            try:
                self.state.set(CLE, out)
            except Exception:
                return False
            self._sale = False
            self.ecritures += 1
            return True

    # --- ce qui arrive ----------------------------------------------------------------------------
    def compter(self, cle, n=1):
        """Un événement du mois (sauvegarde, mission, appareil inconnu…). Rien n'est écrit tout de suite."""
        if cle not in COMPTEURS or not _entier(n, 1, 100000):
            return
        with self.lock:
            self._changer_de_mois(self.sys.now())
            self._ajouter(cle, n)

    def relayer(self, a):
        """Relais de Hub.alerte : chaque alerte compte, par niveau (pas le test, pas l'annonce du rapport lui-même)."""
        if a.get("type") in ("test", "rapport"):
            return None
        niveau = a.get("niveau")
        self.compter("alertes_crit" if niveau == "crit" else "alertes_warn" if niveau == "warn" else "alertes_info")
        return None

    def tick(self, nodes=None):
        """Boucle du hub (toutes les 2 s) : changement de mois, un relevé par minute, écriture du jour, annonce du 1er."""
        now = self.sys.now()
        mono = self.sys.monotonic()
        annonce = None
        with self.lock:
            self._changer_de_mois(now)
            if self._releve is None or mono - self._releve >= RELEVE_S:
                if self._releve is not None:
                    c = self.d["courant"]
                    c["vu_s"] = min(32 * 86400, c["vu_s"] + int(min(ECART_MAX_S, max(0, mono - self._releve))))
                    self._sale = True
                self._releve = mono
                self._relever(nodes or [])
            lt = time.localtime(now)
            prec = mois_precedent(self.d["courant"]["mois"])
            if lt.tm_mday == 1 and lt.tm_hour >= HEURE_ANNONCE and prec in self.d["mois"] \
                    and self.d["annonce"] != prec:
                self.d["annonce"], self._sale = prec, True
                annonce = prec
        if annonce:
            try:
                self.hub.alerte("rapport", "info", "Le rapport de %s est prêt" % nom_mois(annonce),
                                cle_limite=("rapport", annonce))
            except Exception:
                pass
        self.sauver()

    def _relever(self, nodes):
        """(sous self.lock) Température du Pi le plus chaud ; apps installées ou retirées sur les Pi en ligne."""
        c = self.d["courant"]
        temps = [n.get("temp") for n in nodes if isinstance(n, dict) and n.get("en_ligne")]
        temps = [float(t) for t in temps if _decimal(t, -50, 150)]
        if temps:
            t = max(temps)
            c["temp_s"] += t
            c["temp_n"] += 1
            c["temp_max"] = t if c["temp_max"] is None else max(c["temp_max"], t)
            self._sale = True
        for n in nodes[:16]:
            if not isinstance(n, dict) or not n.get("en_ligne") or not n.get("connu", True) \
                    or not n.get("verifie", True) or not isinstance(n.get("nom"), str) or not RE_NOEUD.fullmatch(n["nom"]):
                continue
            ids = sorted({a.get("id") for a in (n.get("apps") or [])[:64] if isinstance(a, dict)
                          and isinstance(a.get("id"), str) and RE_APP.fullmatch(a["id"])})
            avant = self.d["apps"].get(n["nom"])
            if avant is None:
                if len(self.d["apps"]) < 16:
                    self.d["apps"][n["nom"]], self._sale = ids, True
                continue
            plus, moins = len(set(ids) - set(avant)), len(set(avant) - set(ids))
            if plus:
                self._ajouter("apps_installees", plus)
            if moins:
                self._ajouter("apps_retirees", moins)
            if plus or moins:
                self.d["apps"][n["nom"]] = ids

    # --- lecture ----------------------------------------------------------------------------------
    def _sortie(self, r, jusqu_ici, now):
        cle = r["mois"]
        debut = max(debut_mois(cle), r["debut"])
        fin = min(int(now), fin_mois(cle)) if jusqu_ici else fin_mois(cle)
        duree = max(0, fin - debut)
        if jusqu_ici:
            don = self._donnees(cle)
        else:
            don = {"donnees_o": r.get("donnees_o"), "forfait_go": r.get("forfait_go")}
        part = None
        if don["donnees_o"] is not None and don["forfait_go"]:
            part = round(100.0 * don["donnees_o"] / (don["forfait_go"] * 1e9), 1)
        return {
            "mois": cle, "nom": nom_mois(cle, annee=True), "jusqu_ici": jusqu_ici,
            "debut": debut, "secondes": duree, "fonctionnement_s": r["vu_s"],
            "fonctionnement_pct": round(min(100.0, 100.0 * r["vu_s"] / duree), 1) if duree >= 3600 else None,
            "redemarrages": r["redemarrages"],
            "temp_moy": round(r["temp_s"] / r["temp_n"], 1) if r["temp_n"] else None,
            "temp_max": round(r["temp_max"], 1) if r["temp_max"] is not None else None,
            "donnees": {"octets": don["donnees_o"], "forfait_go": don["forfait_go"], "part_pct": part},
            "sauvegardes": {"reussies": r["sauvegardes_ok"], "ratees": r["sauvegardes_ratees"],
                            "verifiees": r["sauvegardes_verifiees"]},
            "maj_ydz": r["maj_ydz"],
            "alertes": {"crit": r["alertes_crit"], "warn": r["alertes_warn"], "info": r["alertes_info"]},
            "apps": {"installees": r["apps_installees"], "retirees": r["apps_retirees"]},
            "missions": r["missions"], "taches_agents": r["taches_agents"], "inconnus": r["inconnus"],
        }

    def status(self):
        """GET /api/rapport : le mois en cours (jusqu'ici) et les 12 derniers mois finis, du plus récent au plus ancien."""
        now = self.sys.now()
        with self.lock:
            self._changer_de_mois(now)
            c = dict(self.d["courant"])
            mois = [dict(v) for _, v in sorted(self.d["mois"].items(), reverse=True)][:MOIS_GARDES]
        return {"courant": self._sortie(c, True, now), "mois": [self._sortie(m, False, now) for m in mois],
                "genere": int(now), "garde_mois": MOIS_GARDES}

    def resume(self):
        """Pour /api/etat : le 1er du mois (le rapport du mois d'avant est prêt), un aperçu ; sinon presque rien."""
        now = self.sys.now()
        with self.lock:
            prec = mois_precedent(mois_de(now))
            r = self.d["mois"].get(prec)
            r = dict(r) if r else None
        pret = time.localtime(now).tm_mday == 1 and r is not None
        out = {"pret": pret, "mois": prec if r else None, "nom": nom_mois(prec) if r else None}
        if pret:
            out["apercu"] = self._sortie(r, False, now)
        return out

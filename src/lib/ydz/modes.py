"""Modes en un bouton (1.0.59) : Nuit, Absent, Cinéma, Normal ; 1.0.63 : Vacances, Travail.

Un mode change plusieurs réglages d'un coup et se défait proprement. Chaque mode est une liste FERMÉE d'actions sur des
réglages qui existent déjà ; aucune commande système, aucune requête Internet, aucun réglage libre venu du client (le
client ne choisit qu'un nom de mode et une durée dans une liste fermée).

  Nuit     écran en nuit tout de suite (éteint ou horloge, selon le réglage « la nuit, l'écran… »), musique de la tour
           coupée. Les sonneries de minuteur et de réveil gardent la main (elles rallument l'écran, comme la nuit).
  Absent   écran éteint, musique coupée, mode économie de données allumé, alerte « appareil inconnu » à CHAQUE arrivée.
  Cinéma   écran éteint, musique coupée, notifications non critiques mises en attente pendant 3 h (les critiques
           passent ; les autres partent à la fin), ventilateur en « Silence » tant que la tour reste sous 70 °C.
  Vacances (1.0.63) écran éteint (ni cadre photo ni scène), musique coupée, économie de données allumée, réveils et
           sonneries de rappel muets sur la tour (les notifications téléphone des rappels partent si elles sont cochées),
           alerte « appareil inconnu » à chaque arrivée et ALERTES RENFORCÉES : appareil inconnu, code PIN verrouillé,
           sauvegarde ratée et température haute passent en priorité haute (« crit ») et ne sont jamais retenues.
           Durée OBLIGATOIRE : une date de retour (de demain à 30 jours). A63-03 : à la fin AUTOMATIQUE (ce jour-là à
           midi, maison peut-être encore vide), la tour passe en mode ABSENT sans durée, sans rien rallumer : écran
           éteint, musique coupée, économie gardée, réveils toujours muets (« apres_vacances »), alertes renforcées
           terminées ; une notification le dit (jamais retenue). Une sortie MANUELLE de Vacances remet tout.
           Jamais depuis un raccourci Siri (raccourcis.py) : il éteint l'écran et change les alertes pour des jours.
  Travail  (1.0.63) notifications silencieuses sauf les critiques et les alertes de sécurité : retenues, puis envoyées
           avec un résumé à la fin (comme Cinéma) ; écran et musique inchangés. Durée OBLIGATOIRE : 1 h, 2 h, 4 h ou
           « jusqu'à » une heure (HH:MM, dans les 24 h).
  Normal   tout revient comme avant.

Deux sortes d'actions :
  - RÉGLAGES (persistés ailleurs) : musique (allumée), ventilateur (mode), économie de données. En activant un mode, le
    démon note la valeur d'avant et celle qu'il a posée ; en revenant à Normal, il remet la valeur d'avant SEULEMENT si
    le réglage a gardé la valeur posée (Justin l'a changé à la main entre-temps : on n'y touche plus). Pour l'économie
    de données, il faut en plus qu'elle ait été allumée par le mode (pas à la main, ni toute seule à 80 % du forfait).
  - SURCOUCHES (rien n'est réécrit, tout se déduit du mode actif) : écran en nuit, notifications en attente, alerte
    « inconnu » à chaque arrivée. Elles disparaissent avec le mode.

Ce qu'un mode ne touche JAMAIS : les réglages qui demandent aujourd'hui la preuve forte (code PIN), dont le réglage
« alerte pour un appareil inconnu » (Absent ajoute des alertes par une surcouche, sans le modifier), les réglages des
notifications (Cinéma retient des envois, sans les modifier), l'accès à distance, la sauvegarde.

Un seul mode à la fois. Durée facultative (1 h, 3 h, jusqu'à 7 h), retour automatique à Normal ; l'état (clé « mode »)
survit à un redémarrage du démon. Une écriture par changement de mode : les réglages touchés et le mode partent ensemble
(State.set_plusieurs). Débit par client sur la route (20 changements par minute). État abîmé : repli sur Normal.
"""
import datetime as _dt
import re
import threading
import time

from .core import ApiError
from .fan import MODES as MODES_VENTILO

CLE = "mode"
MODES = ("normal", "nuit", "absent", "cinema", "vacances", "travail")
NOMS = {"normal": "Normal", "nuit": "Nuit", "absent": "Absent", "cinema": "Cinéma", "vacances": "Vacances",
        "travail": "Travail"}
ICONES = {"normal": "sun", "nuit": "moon", "absent": "door-open", "cinema": "clapperboard", "vacances": "umbrella",
          "travail": "laptop"}
DUREES = ("1h", "3h", "7h")              # 7h = « jusqu'à 7 h » (la prochaine fois qu'il est 7 h)
# 1.0.63 : durées permises par mode (liste FERMÉE). Travail et Vacances n'existent qu'avec une fin explicite.
DUREES_MODE = {"nuit": DUREES, "absent": DUREES, "cinema": DUREES, "travail": ("1h", "2h", "4h", "heure"),
               "vacances": ("retour",)}
DUREES_TOUTES = ("1h", "2h", "3h", "4h", "7h", "heure", "retour")
OBLIGATOIRE = ("travail", "vacances")
VACANCES_MAX_J = 30
TRAVAIL_MAX_S = 24 * 3600
RE_HHMM = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
RE_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
# 1.0.63 : mode Vacances : alertes renforcées (liste FERMÉE) -> priorité haute
RENFORCEES = ("nouvel_appareil", "pin", "sauvegarde", "temperature", "raccourci", "disque", "noeud")   # A63-14 (1.0.66 : la santé du Pi décide elle-même, voir sante.AlertesSante)
# A63-05 : mode Travail : passent toujours, même en avertissement (matériel de la tour)
PASSENT_TRAVAIL = ("noeud", "temperature", "disque", "alimentation", "stockage", "integrite")   # 1.0.66 : santé du Pi
FIN_VACANCES = "Le mode Vacances est terminé : la tour reste en mode Absent jusqu'à ton retour."
NOTIFS_S = 3 * 3600                      # Cinéma : notifications en attente 3 h au plus
TEMP_SURE = 70.0                         # Cinéma : au-delà, le ventilateur reprend son mode habituel
RETENUES_MAX = 20
CLE_RETENUES = "mode_retenues"           # A59-02 : la file retenue survit à un redémarrage du démon
ECRITURE_RETENUES_S = 60                 # au plus une écriture de la file par minute (plus l'entrée et la sortie)
# A59-02 : liste FERMÉE des types jamais retenus par le mode Cinéma (en plus de tout ce qui est critique) : alertes de
# sécurité. « sauvegarde » seulement pour un échec (warn ou crit), pas pour « sauvegarde réussie ».
JAMAIS_RETENUS = ("nouvel_appareil", "cle_tailscale", "donnees", "maj_ydz", "pin", "raccourci", "integrite")   # 1.0.61
RE_TYPE = re.compile(r"[a-z_]{1,24}")
# 1.0.71 (A71-15) : d'où vient un mode, quand ce n'est pas une session avec code (routines.py : ORIGINES) ; gardé dans l'état, « par »
RE_ORIGINE = re.compile(r"ecran|tiers|depart|arrivee|securite|horaire|jeton:[0-9a-f]{8}:[a-z_,]{0,200}")
ORIGINES_MAX = 8
DEBIT_FENETRE, DEBIT_MAX = 60, 20

# mode -> réglages touchés (nom -> valeur posée). Liste FERMÉE ; « ecran », « notifs », « inconnus » sont des surcouches.
REGLAGES = {
    "normal": {},
    "nuit": {"musique": False},
    "absent": {"musique": False, "eco": True},
    "cinema": {"musique": False, "ventilo": "silence"},
    "vacances": {"musique": False, "eco": True},
    "travail": {},
}
SURCOUCHES = {
    "normal": (),
    "nuit": ("ecran",),
    "absent": ("ecran", "inconnus"),
    "cinema": ("ecran", "notifs"),
    "vacances": ("ecran", "inconnus", "alertes", "sonneries"),
    "travail": ("notifs",),
}
# Ce que chaque mode change, mot pour mot (affiché par l'interface).
TEXTES = {
    "normal": ["Remet ce que le dernier mode avait changé (sauf ce que tu as modifié à la main entre-temps)."],
    "nuit": ["Écran en nuit tout de suite (éteint ou horloge, comme ton réglage de nuit).",
             "Musique de la tour coupée.", "Minuteurs et réveils sonnent quand même."],
    "absent": ["Écran éteint.", "Musique de la tour coupée.", "Économie de données allumée.",
               "Alerte à chaque arrivée d'un appareil inconnu."],
    "cinema": ["Écran éteint.", "Musique de la tour coupée.",
               "Notifications non critiques en attente 3 h au plus (les critiques passent).",
               "Ventilateur en « Silence » tant que la tour reste sous 70 °C."],
    "vacances": ["Écran éteint : ni cadre photo, ni scène.", "Musique de la tour coupée.",
                 "Économie de données allumée.",
                 "Réveils et rappels muets sur la tour (la notification d'un rappel part si tu l'as cochée).",
                 "Alertes renforcées : appareil inconnu, code PIN verrouillé, jetons Siri faux, sauvegarde ratée, "
                 "chaleur, disque plein et Pi qui ne répond plus passent en priorité haute, jamais retenues.",
                 "Le jour du retour à midi, la tour passe d'elle-même en mode Absent (écran éteint, musique coupée, "
                 "réveils muets) jusqu'à ce que tu reviennes au mode Normal."],
    "travail": ["Notifications silencieuses : les critiques, la chaleur, les disques et les Pi qui ne répondent plus "
                "passent ; les autres partent en résumé à la fin.",
                "Écran et musique inchangés.", "Rappels sans sonnerie (la carte s'affiche quand même)."],
}


def entier(v, lo, hi):
    return type(v) is int and lo <= v <= hi


class Modes:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.lock = threading.RLock()
        self._debits = {}
        self.precedent = None            # 1.0.71 : le mode que le mode actif a remplacé (en mémoire ; presence.py)
        self.par = self.etat()["par"]     # 1.0.71 : l'origine du dernier changement de mode (vide : une session avec code, ou un horaire)
        self.version = 0                 # 1.0.69 : +1 à chaque changement de mode (pomodoro.py : « quelqu'un l'a-t-il changé ? »)
        self.retenues = []               # Cinéma : alertes non critiques en attente (persistées : CLE_RETENUES)
        self.retenues_perdues = {"warn": 0, "info": 0}
        self.retenues_mode = "cinema"    # 1.0.63 : mode qui a retenu la file (Cinéma ou Travail), pour le résumé
        self._retenues_sale = False
        self._retenues_ecrit = None      # horloge monotone de la dernière écriture de la file
        self._touches = set()            # A59-07 : réglages touchés à la main pendant le mode (pas encore écrits)
        self._charger_retenues()
        if not hasattr(self.state, "observateurs"):
            self.state.observateurs = []
        self.state.observateurs.append(self._sur_ecriture)

    # =========================================================================================== état persisté
    def etat(self):
        """L'état persisté, vérifié champ par champ ; abîmé -> Normal."""
        e = self.state.get(CLE)
        e = e if isinstance(e, dict) else {}
        mid = e.get("id") if e.get("id") in MODES else "normal"
        if mid == "normal":
            return {"id": "normal", "debut": None, "fin": None, "duree": None, "avant": {}, "pose": {}, "chaleur": False,
                    "touches": [], "debut_futur": False, "apres_vacances": False, "par": ()}
        avant, pose = {}, {}
        a = e.get("avant") if isinstance(e.get("avant"), dict) else {}
        p = e.get("pose") if isinstance(e.get("pose"), dict) else {}
        for k in REGLAGES[mid]:
            if k in a and k in p and self._valeur_ok(k, a[k]) and self._valeur_ok(k, p[k]):
                avant[k], pose[k] = a[k], p[k]
        debut = e.get("debut") if entier(e.get("debut"), 0, 2 ** 40) else None
        now = int(self.sys.now())
        if debut is not None and debut > now:
            debut = now                     # A59-05 : un début dans le futur (état trafiqué, horloge) compte pour maintenant
        fin = e.get("fin") if entier(e.get("fin"), 0, 2 ** 40) else None
        t = e.get("touches") if isinstance(e.get("touches"), list) else []
        return {"id": mid, "debut": debut, "fin": fin,
                "duree": e.get("duree") if e.get("duree") in DUREES_TOUTES else None,
                "avant": avant, "pose": pose, "chaleur": e.get("chaleur") is True,
                "touches": sorted({k for k in t if k in pose}),
                "debut_futur": entier(e.get("debut"), 0, 2 ** 40) and e["debut"] > now,
                "apres_vacances": mid == "absent" and e.get("apres_vacances") is True, "par": self.origine_propre(e.get("par"))}

    @staticmethod
    def origine_propre(l):
        """1.0.71 : une origine relue ou reçue ; abîmée : la plus stricte."""
        if l is None:
            return ()
        if not isinstance(l, (list, tuple)) or len(l) > ORIGINES_MAX or not all(isinstance(x, str) and RE_ORIGINE.fullmatch(x) for x in l):
            return ("securite",)
        return tuple(dict.fromkeys(l))

    @staticmethod
    def _valeur_ok(k, v):
        if k in ("musique", "eco"):
            return isinstance(v, bool)
        if k == "ventilo":
            return isinstance(v, str) and v in MODES_VENTILO
        return False

    def actif(self):
        return self.etat()["id"]

    # =========================================================================================== réglages touchés
    def _lire(self, k, en_cours):
        """Valeur actuelle d'un réglage (en tenant compte de ce qui va être écrit dans ce même changement)."""
        if k == "musique":
            v = en_cours.get("musique_tour")
            return v["allumee"] if isinstance(v, dict) else self.hub.musique.reglages()["allumee"]
        if k == "ventilo":
            v = en_cours.get("ventilo_mode")
            return v if isinstance(v, str) else self.hub.fan.curve.mode
        if k == "eco":
            from .donnees import CLE_REGLAGES
            v = en_cours.get(CLE_REGLAGES)
            return v["eco"] if isinstance(v, dict) else self.hub.donnees.eco_actif()
        raise KeyError(k)

    def _eco_par(self, en_cours):
        from .donnees import CLE_REGLAGES
        v = en_cours.get(CLE_REGLAGES)
        return v.get("eco_par") if isinstance(v, dict) else self.hub.donnees.reglages()["eco_par"]

    def _poser(self, k, v, en_cours, apres, par="mode"):
        """Ajoute à `en_cours` (clé d'état -> valeur) l'écriture qui pose le réglage `k` à `v`."""
        if k == "musique":
            r = en_cours.get("musique_tour") or self.hub.musique.reglages()
            en_cours["musique_tour"] = {"allumee": v, "volume": r["volume"]}
        elif k == "ventilo":
            en_cours["ventilo_mode"] = v
            apres.append(lambda: self.hub.fan.curve.set_mode(v))
        elif k == "eco":
            from .donnees import CLE_REGLAGES
            r = en_cours.get(CLE_REGLAGES) or self.hub.donnees.reglages()
            if r["eco"] == v:
                return                                # déjà ainsi : rien à écrire (et « par » reste celui d'avant)
            en_cours[CLE_REGLAGES] = self.hub.donnees.avec_eco(r, v, par)
            apres.append(self.hub.donnees.apres_eco)

    def _restaurer(self, e, en_cours, apres):
        """Remet chaque réglage que le mode `e` a posé, s'il a gardé la valeur posée. Renvoie les réglages remis."""
        remis = []
        touches = set(e["touches"]) | self._touches
        for k, posee in e["pose"].items():
            cur = self._lire(k, en_cours)
            if cur != posee or k in touches:
                continue                              # A59-07 : touché à la main entre-temps (même revenu) : on n'y touche plus
            if k == "eco" and self._eco_par(en_cours) != "mode":
                continue                              # rallumée à la main, ou toute seule à 80 % : on la laisse
            self._poser(k, e["avant"][k], en_cours, apres, par="main")
            remis.append(k)
        return remis

    def _trop_chaud(self):
        t = self.hub.fan.hottest
        return t is None or t >= TEMP_SURE

    # =========================================================================================== changement de mode
    def _debit(self, client):
        if client is None:
            return
        t = self.sys.monotonic()
        for k in [k for k, v in self._debits.items() if not v or t - v[-1] >= DEBIT_FENETRE]:
            del self._debits[k]
        l = self._debits.setdefault(str(client)[:64], [])
        l[:] = [x for x in l if t - x < DEBIT_FENETRE]
        if len(l) >= DEBIT_MAX:
            raise ApiError(429, "Trop de changements de mode d'un coup : attends une minute.", "trop_vite")
        if len(self._debits) > 64:
            del self._debits[min(self._debits, key=lambda k: self._debits[k][-1] if self._debits[k] else 0)]
        l.append(t)

    def fin_pour(self, duree, now, jusqua=None, retour=None):
        if duree is None:
            return None
        if duree in ("1h", "2h", "3h", "4h"):
            return int(now) + int(duree[0]) * 3600
        if duree == "heure":                         # 1.0.63 : « jusqu'à HH:MM » (la prochaine fois qu'il est HH:MM)
            lt = time.localtime(now)
            h, m = int(jusqua[:2]), int(jusqua[3:])
            t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1))
            if t <= now:
                t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, h, m, 0, 0, 0, -1))
            return int(min(t, now + TRAVAIL_MAX_S))
        if duree == "retour":                        # 1.0.63 : le jour du retour, à midi (heure locale)
            return int(time.mktime((int(retour[:4]), int(retour[5:7]), int(retour[8:10]), 12, 0, 0, 0, 0, -1)))
        lt = time.localtime(now)                     # « jusqu'à 7 h » : la prochaine fois qu'il est 7 h (heure locale)
        t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 7, 0, 0, 0, 0, -1))
        if t <= now:
            t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 7, 0, 0, 0, 0, -1))
        return int(t)

    def agir(self, b, client=None, par=()):
        """POST /api/mode : {mode, duree?}. Validation stricte, puis changement (une écriture).
        1.0.71 : `par` : qui le demande, si ce n'est pas une session avec code (routines.py : ORIGINES)."""
        if not isinstance(b, dict):
            raise ApiError(400, "Corps invalide.", "champ")
        en_trop = set(b) - {"mode", "duree", "jusqua", "retour"}
        if en_trop:
            raise ApiError(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
        mode = b.get("mode")
        if not isinstance(mode, str) or mode not in MODES:
            raise ApiError(400, "Mode inconnu (normal, nuit, absent, cinema, vacances, travail).", "mode")
        duree, jusqua, retour = b.get("duree"), b.get("jusqua"), b.get("retour")
        if mode == "normal" and (duree, jusqua, retour) != (None, None, None):
            raise ApiError(400, "Le mode Normal n'a pas de durée.", "duree")
        if mode == "vacances":
            # 1.0.63 : une date de retour, de demain à 30 jours (jamais « sans limite »)
            if duree not in (None, "retour") or jusqua is not None:
                raise ApiError(400, "Mode Vacances : indique seulement la date de retour (« retour »).", "duree")
            if not isinstance(retour, str) or not RE_DATE.fullmatch(retour):
                raise ApiError(400, "Mode Vacances : la date de retour (« retour », de la forme 2027-01-31) est "
                                    "obligatoire.", "retour")
            try:
                j = _dt.date(int(retour[:4]), int(retour[5:7]), int(retour[8:10]))
            except ValueError:
                raise ApiError(400, "Date de retour impossible.", "retour")
            auj = _dt.date(*time.localtime(self.sys.now())[:3])
            if not auj < j <= auj + _dt.timedelta(days=VACANCES_MAX_J):
                raise ApiError(400, "Date de retour : de demain à dans %d jours." % VACANCES_MAX_J, "retour")
            duree = "retour"
        elif retour is not None:
            raise ApiError(400, "Seul le mode Vacances a une date de retour.", "retour")
        elif mode != "normal":
            permises = DUREES_MODE[mode]
            if duree is not None and (not isinstance(duree, str) or duree not in permises):
                raise ApiError(400, "Durée pour le mode %s : %s." % (NOMS[mode], ", ".join(
                    "« %s »" % x for x in permises)) + ("" if mode in OBLIGATOIRE else " ou rien"), "duree")
            if duree is None and mode in OBLIGATOIRE:
                raise ApiError(400, "Le mode %s a toujours une fin : choisis une durée." % NOMS[mode], "duree")
            if duree == "heure":
                if not isinstance(jusqua, str) or not RE_HHMM.fullmatch(jusqua):
                    raise ApiError(400, "« jusqua » : l'heure de fin, de la forme 17:30.", "jusqua")
            elif jusqua is not None:
                raise ApiError(400, "« jusqua » va seulement avec la durée « heure ».", "jusqua")
        with self.lock:
            self._debit(client)
            return self.changer(mode, duree, jusqua=jusqua, retour=retour, par=par)

    def imposer(self, mode, fin=None, duree=None, plus=None, debut=None, par=()):
        """1.0.69 (pomodoro.py, appel interne) : un mode avec une fin exacte (1.0.71, presence.py :
        et, pour revenir au mode d'avant, son début).
        `plus` : clés d'état à écrire dans la même écriture."""
        return self.changer(mode, duree, fin_exacte=fin, plus=plus, debut=debut, par=par)

    def adopter(self, origine):
        """1.0.71 (presence.py) : le mode actif reçoit une origine de plus ; ce n'est pas un changement de mode."""
        with self.lock:
            self.par = self.origine_propre(tuple(self.etat()["par"])[-6:] + (origine,))
            self.state.set(CLE, dict(self.state.get(CLE), par=list(self.par)))

    def deplacer_fin(self, fin, plus):
        """1.0.69 (pomodoro.py) : la fin du mode actif, après un saut d'horloge ; ce n'est pas un changement de mode."""
        with self.lock:
            self.state.set_plusieurs(dict(plus, **{CLE: dict(self.state.get(CLE), debut=int(self.sys.now()), fin=fin)}))

    def changer(self, mode, duree=None, origine="manuel", jusqua=None, retour=None, fin_exacte=None, plus=None, debut=None, par=()):
        """Passe au mode `mode` (le mode actif est d'abord défait). Une écriture ; aucune si rien ne change.
        A59-11 : le verrou de Donnees entoure la lecture et l'écriture de ses réglages (ordre : Modes, puis Donnees,
        puis State ; Donnees ne prend jamais celui de Modes)."""
        with self.lock, self.hub.donnees.lock:
            now = int(self.sys.now())
            cur = self.etat()
            if mode == "normal" and cur["id"] == "normal":
                if plus:
                    self.state.set_plusieurs(plus)
                return self.status()
            en_cours, apres = {}, []
            remis = self._restaurer(cur, en_cours, apres) if cur["id"] != "normal" else []
            nouveau = {"id": mode}
            if mode != "normal":
                avant, pose = {}, {}
                for k, v in REGLAGES[mode].items():
                    if k == "ventilo" and self._trop_chaud():
                        continue                      # la tour chauffe déjà : le ventilateur garde son mode
                    avant[k] = self._lire(k, en_cours)
                    pose[k] = v
                    self._poser(k, v, en_cours, apres)
                fin = self.fin_pour(duree, now, jusqua, retour) if fin_exacte is None else fin_exacte
                nouveau.update(debut=now if debut is None else debut, fin=fin, duree=duree, avant=avant, pose=pose, chaleur=False)
            if origine != "auto":                     # 1.0.71 : une fin prévue garde l'origine du mode qui finit
                self.par = self.origine_propre(par)
                if self.par and mode != "normal":
                    nouveau["par"] = list(self.par)
            en_cours[CLE] = nouveau
            en_cours.update(plus or {})
            sortie_cinema = cur["id"] in ("cinema", "travail")
            self.state.set_plusieurs(en_cours)
            if cur["id"] != mode:
                self.precedent = {k: cur[k] for k in ("id", "debut", "fin", "duree", "par")}
            self.version += 1
            self._touches = set()
            for f in apres:
                try:
                    f()
                except Exception:
                    pass
        if sortie_cinema:
            self.liberer()
        self._appliquer_ecran()
        try:
            if origine == "auto":
                self.hub.activite.auto("Mode %s terminé : retour au mode normal" % NOMS[cur["id"]], categorie="mode")
        except Exception:
            pass
        out = self.status()
        out["remis"] = remis
        return out

    def _appliquer_ecran(self):
        """L'écran suit tout de suite (fichier de nuit lu par le kiosque), et les appareils reçoivent l'état."""
        try:
            self.hub.maison._ecrire_nuit()
        except Exception:
            pass

    # =========================================================================================== boucle
    def tick(self):
        """Boucle du hub : fin de durée, chaleur pendant Cinéma, fin des 3 h de notifications en attente."""
        pomodoro = getattr(self.hub, "pomodoro", None)
        if pomodoro is not None:
            pomodoro.recaler()                # 1.0.69 (A69-04) : l'heure a sauté : la fin du mode suit celle de la séance
        e = self.etat()
        now = self.sys.now()
        if e["id"] != "normal" and (e["debut_futur"] or not self._touches <= set(e["touches"])):
            with self.lock:                   # A59-05 / A59-07 : début ramené à maintenant, réglages touchés notés
                n = dict(self.state.get(CLE) or {})
                if e["debut_futur"]:
                    n["debut"] = e["debut"]
                n["touches"] = sorted((set(e["touches"]) | self._touches) & set(e["pose"]))
                self.state.set(CLE, n)
            e = self.etat()
        self.sauver_retenues()
        if e["id"] == "vacances" and e["fin"] is not None and now >= e["fin"]:
            self._fin_vacances(e)
            return "fin"
        if e["id"] != "normal" and e["fin"] is not None and now >= e["fin"]:
            self.changer("normal", origine="auto")
            return "fin"
        if e["id"] == "cinema" and "ventilo" in e["pose"]:
            t = self.hub.fan.hottest
            if t is not None and t >= TEMP_SURE:
                self._rendre_ventilo(e)
                return "chaleur"
        if self.retenues and not self._retient(e, now):
            self.liberer()
            return "liberees"
        return None

    def _fin_vacances(self, e):
        """A63-03 : fin AUTOMATIQUE de Vacances : mode Absent sans durée, rien n'est rallumé ni restauré (les réglages
        d'avant les vacances restent notés : « Normal » les remettra). Une écriture, puis une notification."""
        with self.lock:
            n = {"id": "absent", "debut": int(self.sys.now()), "fin": None, "duree": None,
                 "avant": {k: v for k, v in e["avant"].items() if k in REGLAGES["absent"]},
                 "pose": {k: v for k, v in e["pose"].items() if k in REGLAGES["absent"]},
                 "touches": [k for k in e["touches"] if k in REGLAGES["absent"]], "chaleur": False,
                 "apres_vacances": True}
            if e["par"]:
                n["par"] = list(e["par"])
            self.state.set(CLE, n)
            self.version += 1
        self._appliquer_ecran()
        try:
            self.hub.alerte("mode", "warn", FIN_VACANCES)          # journal, interface
        except Exception:
            pass
        try:                                                       # le téléphone : jamais retenu (le mode est Absent)
            self.hub.notifs.pousser({"type": "mode", "niveau": "warn", "texte": FIN_VACANCES,
                                     "heure": int(self.sys.now()), "cle_limite": ("fin_vacances", e["fin"])})
        except Exception:
            pass

    def reveils_muets(self):
        """horloge.py : réveils muets en Vacances, et dans l'Absent qui suit une fin automatique de Vacances."""
        e = self.etat()
        return e["id"] == "vacances" or e["apres_vacances"]

    def _rendre_ventilo(self, e):
        """La tour chauffe : le ventilateur reprend son mode d'avant (s'il a gardé « Silence »), une écriture."""
        with self.lock:
            en_cours, apres = {}, []
            if self._lire("ventilo", en_cours) == e["pose"]["ventilo"]:
                self._poser("ventilo", e["avant"]["ventilo"], en_cours, apres)
            n = dict(self.state.get(CLE) or {})
            n["avant"] = {k: v for k, v in e["avant"].items() if k != "ventilo"}
            n["pose"] = {k: v for k, v in e["pose"].items() if k != "ventilo"}
            n["chaleur"] = True
            en_cours[CLE] = n
            self.state.set_plusieurs(en_cours)
            for f in apres:
                f()
        try:
            self.hub.activite.auto("Mode Cinéma : la tour chauffe, le ventilateur reprend son mode habituel",
                                   categorie="mode")
        except Exception:
            pass

    # =========================================================================================== touchés à la main
    def _sur_ecriture(self, k, v):
        """State.set (jamais set_plusieurs) : un réglage posé par le mode actif, écrit avec une autre valeur, est noté
        « touché ». Appelé sous le verrou de State : ne prend aucun autre verrou, n'écrit rien (la boucle le fera)."""
        if k == CLE:
            return
        try:
            from .donnees import CLE_REGLAGES
            nom = {"musique_tour": "musique", "ventilo_mode": "ventilo", CLE_REGLAGES: "eco"}.get(k)
            if nom is None:
                return
            val = v.get("allumee") if nom == "musique" and isinstance(v, dict) else \
                v.get("eco") if nom == "eco" and isinstance(v, dict) else v
            e = self.state.d.get(CLE) if isinstance(self.state.d.get(CLE), dict) else {}
            pose = e.get("pose") if isinstance(e.get("pose"), dict) else {}
            if e.get("id") in MODES and e.get("id") != "normal" and nom in pose and val != pose[nom]:
                self._touches.add(nom)
        except Exception:
            pass

    # =========================================================================================== file retenue (A59-02)
    @staticmethod
    def _propre_alerte(a):
        """Ce qu'on garde (et écrit) d'une alerte retenue : champs connus, bornés ; None si elle est abîmée."""
        if not isinstance(a, dict) or not isinstance(a.get("type"), str) or not RE_TYPE.fullmatch(a["type"]):
            return None
        if a.get("niveau") not in ("info", "ok", "warn") or not isinstance(a.get("texte"), str):
            return None
        out = {"type": a["type"], "niveau": a["niveau"], "texte": a["texte"][:500],
               "heure": a["heure"] if entier(a.get("heure"), 0, 2 ** 40) else 0}
        if isinstance(a.get("texte_envoi"), str):
            out["texte_envoi"] = a["texte_envoi"][:2000]
        if entier(a.get("expire"), 0, 2 ** 40):          # 1.0.69 (A69-06) : après cet instant, elle ne veut plus rien dire
            out["expire"] = a["expire"]
        for k in ("m", "reserve"):                       # 1.0.71 : partira avec « Effacer » ; réserve des routines à l'heure
            if a.get(k):
                out[k] = 1
        c = a.get("cle_limite")
        if isinstance(c, (list, tuple)) and len(c) <= 10 and all(isinstance(x, (str, int)) and not isinstance(x, bool)
                                                                  for x in c):
            out["cle_limite"] = [x[:80] if isinstance(x, str) else x for x in c]
        return out

    def _charger_retenues(self):
        d = self.state.get(CLE_RETENUES)
        d = d if isinstance(d, dict) else {}
        l = d.get("liste") if isinstance(d.get("liste"), list) else []
        self.retenues = [x for x in (self._propre_alerte(a) for a in l[:RETENUES_MAX]) if x]
        p = d.get("perdues") if isinstance(d.get("perdues"), dict) else {}
        self.retenues_perdues = {k: p[k] if entier(p.get(k), 0, 10 ** 6) else 0 for k in ("warn", "info")}
        self.retenues_mode = d.get("mode") if d.get("mode") in ("cinema", "travail") else "cinema"

    def oublier(self, avant=None):
        """1.0.71 (B71-01) : les alertes retenues marquées (core.avec_marque) ; un mode Absent qui vient d'un départ perd son heure de début."""
        with self.lock:
            l = [a for a in self.retenues if not a.get("m") or avant is not None and a["heure"] >= avant]
            if len(l) != len(self.retenues):
                self.retenues, self._retenues_sale = l, True
            e = self.etat()
            if avant is None and e["id"] == "absent" and "depart" in e["par"]:
                from .donnees import CLE_REGLAGES
                now, r = int(self.sys.now()), self.state.get(CLE_REGLAGES)
                d = {CLE: dict(self.state.get(CLE), debut=now)}
                if isinstance(r, dict) and r.get("eco") is True and r.get("eco_par") == "mode":      # l'économie de données allumée par ce mode
                    d[CLE_REGLAGES] = dict(r, eco_depuis=now)
                self.state.set_plusieurs(d)
        self.sauver_retenues(force=True)

    def sauver_retenues(self, force=False):
        """Au plus une écriture par minute (et tout de suite à la sortie du mode, ou à l'arrêt : force)."""
        with self.lock:
            if not self._retenues_sale:
                return False
            mono = self.sys.monotonic()
            if not force and self._retenues_ecrit is not None and mono - self._retenues_ecrit < ECRITURE_RETENUES_S:
                return False
            v = {"liste": [dict(a) for a in self.retenues], "perdues": dict(self.retenues_perdues),
                 "mode": self.retenues_mode}
            try:
                if not v["liste"] and not any(v["perdues"].values()):
                    self.state.delete(CLE_RETENUES)
                else:
                    self.state.set(CLE_RETENUES, v)
            except Exception:
                return False
            self._retenues_ecrit = mono
            self._retenues_sale = False
            return True

    # =========================================================================================== surcouches
    def ecran_force(self):
        """« eteint » / « horloge » si le mode actif met l'écran en nuit, sinon None."""
        m = self.actif()
        if m == "nuit":
            return self.hub.maison.reglages()["nuit_mode"]
        if m in ("absent", "cinema", "vacances"):
            return "eteint"
        return None

    def absent(self):
        """Alerte « appareil inconnu » à chaque arrivée : Absent et (1.0.63) Vacances."""
        return self.actif() in ("absent", "vacances")

    def _retient(self, e, now):
        if e["id"] == "cinema":
            return e["debut"] is not None and now < e["debut"] + NOTIFS_S
        if e["id"] == "travail":                     # 1.0.63 : jusqu'à la fin du mode (24 h au plus)
            return e["debut"] is not None and e["fin"] is not None and now < min(e["fin"], e["debut"] + TRAVAIL_MAX_S)
        return False

    def renforcer(self, type_, niveau):
        """1.0.63 : Hub.alerte : pendant le mode Vacances, les avertissements de la liste FERMÉE RENFORCEES (A63-14 :
        raccourci, disque et nœud compris) passent en « crit » : priorité haute, et
        jamais retenues (jamais_retenue). Rien ne baisse jamais."""
        if type_ not in RENFORCEES or niveau != "warn":     # seulement un avertissement (jamais « ok », « info »)
            return niveau
        try:
            return "crit" if self.actif() == "vacances" else niveau
        except Exception:
            return niveau

    @staticmethod
    def jamais_retenue(a):
        """A59-02 : critiques et alertes de sécurité (liste FERMÉE) passent toujours, même pendant Cinéma."""
        t, n = a.get("type"), a.get("niveau")
        return n == "crit" or t in JAMAIS_RETENUS or (t == "sauvegarde" and n in ("warn", "crit"))

    def retiendrait(self, a):
        """1.0.64 : sans rien changer, le mode actif retiendrait-il l'alerte `a` ? L'état du mode si oui, sinon None
        (lu aussi par le journal des alertes, qui note « mise en attente par le mode Cinéma »)."""
        if self.jamais_retenue(a):
            return None
        e = self.etat()
        if e["id"] == "travail" and a.get("type") in PASSENT_TRAVAIL:
            return None                               # A63-05 : le matériel de la tour passe toujours pendant Travail
        if not self._retient(e, self.sys.now()):
            return None
        return e

    def retenir(self, a):
        """Notifs.relayer : vrai si l'alerte `a` doit attendre (Cinéma, ni critique ni de sécurité, dans les 3 h).
        File pleine : une « info » laisse sa place à un avertissement ; le résumé compte ce qui est perdu, par niveau."""
        e = self.retiendrait(a)
        if e is None:
            return False
        x = self._propre_alerte(a)
        if x is None:
            return False
        niveau = "warn" if x["niveau"] == "warn" else "info"
        with self.lock:
            self.retenues_mode = e["id"]
            if len(self.retenues) >= RETENUES_MAX:
                infos = [i for i, r in enumerate(self.retenues) if r["niveau"] != "warn"]
                if niveau == "warn" and infos:
                    del self.retenues[infos[0]]           # la plus ancienne info laisse sa place
                    self.retenues_perdues["info"] += 1
                    self.retenues.append(x)
                else:
                    self.retenues_perdues[niveau] += 1
            else:
                self.retenues.append(x)
            self._retenues_sale = True
        return True

    def liberer(self):
        """Fin du mode Cinéma (ou des 3 h) ou Travail : les alertes retenues partent (limiteur compris), plus un résumé
        si des alertes n'ont pas pu être gardées."""
        with self.lock:
            nom_mode = NOMS.get(self.retenues_mode, "Cinéma")
            l, self.retenues = self.retenues, []
            perdues, self.retenues_perdues = self.retenues_perdues, {"warn": 0, "info": 0}
            if l or any(perdues.values()):
                self._retenues_sale = True
        self.sauver_retenues(force=True)              # file vidée sur le disque AVANT les envois
        notifs = getattr(self.hub, "notifs", None)
        for a in l:
            if a.get("expire") is not None and self.sys.now() >= a["expire"]:
                continue                              # A69-06 : « dans l'heure », retenue plus d'une heure : abandonnée
            a = dict(a)
            if isinstance(a.get("cle_limite"), list):
                a["cle_limite"] = tuple(a["cle_limite"])
            try:
                notifs.pousser(a)
            except Exception:
                pass
        n = perdues["warn"] + perdues["info"]
        if n and notifs is not None:
            detail = ", ".join(x for x in ("%d avertissement%s" % (perdues["warn"], "s" * (perdues["warn"] > 1))
                                           if perdues["warn"] else "",
                                           "%d information%s" % (perdues["info"], "s" * (perdues["info"] > 1))
                                           if perdues["info"] else "") if x)
            try:
                notifs.pousser({"type": "mode", "niveau": "warn" if perdues["warn"] else "info", "heure": int(self.sys.now()),
                                "texte": "Pendant le mode %s, %d autre%s notification%s n'%s pas été gardée%s : %s "
                                         "(voir l'interface)." % (nom_mode, n, "s" * (n > 1), "s" * (n > 1),
                                                                  "ont" if n > 1 else "a", "s" * (n > 1), detail)})
            except Exception:
                pass
        return len(l)

    # =========================================================================================== état publié
    def status(self, complet=False):
        """/api/etat : l'état du mode. A59-09 : listes fixes (modes, textes, durées) seulement si `complet`
        (GET /api/mode)."""
        e = self.etat()
        now = self.sys.now()
        reste = max(0, int(e["fin"] - now)) if e["fin"] is not None else None
        retient = self._retient(e, now)
        out = {"actif": e["id"], "nom": NOMS[e["id"]], "icone": ICONES[e["id"]], "debut": e["debut"], "fin": e["fin"],
                "duree": e["duree"], "reste_s": reste, "change": list(TEXTES[e["id"]]) if e["id"] != "normal" else [],
                "touche": sorted(e["pose"]) + list(SURCOUCHES[e["id"]]),
                "notifs_en_attente": len(self.retenues) if retient else 0,
                "notifs_jusqua": (e["debut"] + NOTIFS_S if e["id"] == "cinema" else e["fin"]) if retient else None,
                "ventilo_rendu": e["chaleur"], "touches": list(e["touches"]), "apres_vacances": e["apres_vacances"]}
        if complet:
            out.update(modes=[{"id": m, "nom": NOMS[m], "icone": ICONES[m], "change": list(TEXTES[m]),
                               "durees": list(DUREES_MODE.get(m, ())), "obligatoire": m in OBLIGATOIRE} for m in MODES],
                       durees=list(DUREES), vacances_max_jours=VACANCES_MAX_J)
        return out

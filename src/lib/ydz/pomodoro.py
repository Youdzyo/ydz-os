"""Pomodoro (1.0.69) : des phases de travail et de pause, avec le mode Travail de la tour pendant toute la séance.

Une séance = 1 à 8 phases de travail (4 par défaut), une pause entre deux, une pause longue toutes les 4. Durées dans des
listes FERMÉES. Le démon garde l'heure (horloge monotone) ; les pages dessinent.

Le mode (modes.py)
  - au départ, si la tour est en mode Normal ou Cinéma, elle passe en mode Travail jusqu'à la fin de la séance, pauses
    comprises. En mode Nuit, Absent ou Vacances, elle y reste ; déjà en mode Travail, rien ne change non plus ;
  - à la fin ou à l'arrêt, elle revient au mode d'avant (avec la fin qu'il avait), SEULEMENT si personne n'a changé de mode entre
    temps : modes.version compte les changements. Si quelqu'un l'a changé, le Pomodoro continue sans plus jamais y toucher.

Volatile : la séance et le compteur du jour. Un redémarrage du démon les oublie ; le mode posé, lui, est noté (clé
« pomodoro_mode », écrite avec le mode) et défait au premier tour de boucle. Persistant : les réglages (clé « pomodoro »).
Une séance : deux écritures sur la carte SD (le départ, la fin). La sonnerie de changement de phase est éteinte par défaut ;
aucune notification n'est envoyée.
"""
import threading

from .core import ApiError
from .ecran_vivant import Debit, champs
from .quotidien import jour_local

CLE, CLE_MODE = "pomodoro", "pomodoro_mode"
TRAVAIL = (15, 20, 25, 30, 45, 50)
PAUSE = (3, 5, 10, 15)
LONGUE = (10, 15, 20, 30)
CYCLES = (1, 2, 3, 4, 6, 8)
TOUS_LES = 4
DEFAUT = {"travail": 25, "pause": 5, "longue": 15, "cycles": 4, "son": False}
CHOIX = {"travail": TRAVAIL, "pause": PAUSE, "longue": LONGUE, "cycles": CYCLES}
MARGE_S = 180                              # le mode Travail finit de lui-même peu après la séance, si le démon n'est plus là
REPRENABLES = ("normal", "cinema")         # les seuls modes que le Pomodoro remplace
ACTIONS = {"demarrer": set(), "passer": set(), "arreter": set(), "regler": {"travail", "pause", "longue", "cycles", "son"}}


def phases(r):
    """Le déroulé d'une séance : [(phase, numéro du travail, secondes)]."""
    out = []
    for n in range(1, r["cycles"] + 1):
        out.append(("travail", n, r["travail"] * 60))
        if n < r["cycles"]:
            p = "longue" if n % TOUS_LES == 0 else "pause"
            out.append((p, n, r[p] * 60))
    return out


class Pomodoro:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()                        # pris AVANT celui de Modes, jamais après
        self.debit = Debit(self.sys.monotonic)
        self.seance = None                                   # {"phases", "i", "debut", "fin" (monotones), "reglages"}
        self.pose = None                                     # {"version": modes.version, "avant": …} : mode posé par la séance
        self.num = 0                                         # change à chaque phase (la page sonne une fois)
        self.jour = {"date": None, "n": 0, "minutes": 0}
        self._relu = False

    def reglages(self):
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        r = {k: d[k] if type(d.get(k)) is int and d[k] in v else DEFAUT[k] for k, v in CHOIX.items()}
        r["son"] = d.get("son") is True
        return r

    # ------------------------------------------------------------------------------------- le mode de la tour
    def _poser_mode(self, duree_s):
        m = self.hub.modes
        with m.lock:
            e = m.etat()
            if e["id"] not in REPRENABLES:
                return
            fin = int(self.sys.now()) + duree_s + MARGE_S
            avant = {k: e[k] for k in ("id", "debut", "fin", "duree")}
            # 1.0.71 : l'écran sans code peut lancer une séance ; un mode Cinéma repris garde aussi l'origine qu'il avait
            par = (("ecran",) + tuple(e["par"])) if e["id"] != "normal" else ("ecran",)
            m.imposer("travail", debut=None, fin=fin, duree="heure", plus={CLE_MODE: {"fin": fin, "avant": avant}}, par=par)
            self.pose = {"version": m.version, "avant": avant}

    def _rendre_mode(self):
        """Fin de séance : le mode d'avant, si le mode Travail posé au départ est encore celui de la tour."""
        pose, self.pose = self.pose, None
        m = self.hub.modes
        with m.lock:
            if pose is None:
                return
            if m.version == pose["version"] and m.etat()["id"] == "travail":
                self._revenir(pose["avant"])
            else:
                self.state.set(CLE_MODE, None)

    def _revenir(self, avant):
        now = int(self.sys.now())
        encore = avant["id"] == "cinema" and (avant["fin"] is None or avant["fin"] > now)
        if encore:
            self.hub.modes.imposer("cinema", debut=avant["debut"], fin=avant["fin"], duree=avant["duree"], plus={CLE_MODE: None}, par=self.hub.modes.par)
        else:
            self.hub.modes.imposer("normal", plus={CLE_MODE: None}, par=self.hub.modes.par)

    def _apres_redemarrage(self):
        """Le démon a redémarré pendant une séance : elle est perdue, mais pas le mode d'avant."""
        self._relu = True
        d = self.state.get(CLE_MODE)
        if not isinstance(d, dict) or self.seance is not None:
            return
        a, m = d.get("avant"), self.hub.modes
        with m.lock:
            e = m.etat()
            ok = isinstance(a, dict) and a.get("id") in REPRENABLES and all(
                a.get(k) is None or type(a.get(k)) is int for k in ("debut", "fin")) and a.get("duree") in (None, "1h", "3h", "7h")
            if ok and e["id"] == "travail" and e["fin"] is not None and e["fin"] == d.get("fin"):
                self._revenir({k: a.get(k) for k in ("id", "debut", "fin", "duree")})
            else:
                self.state.set(CLE_MODE, None)

    # ------------------------------------------------------------------------------------- le temps passe
    def _avancer(self, t):
        """(sous self.lock) Passe à la phase suivante ; faux si la séance est finie."""
        s = self.seance
        s["i"] += 1
        self.num += 1
        if s["i"] >= len(s["phases"]):
            self.seance = None
            self._rendre_mode()
            return False
        s["debut"], s["fin"] = t, t + s["phases"][s["i"]][2]
        return True

    def _compter(self, minutes):
        auj = jour_local(self.sys.now()).isoformat()
        if self.jour["date"] != auj:
            self.jour = {"date": auj, "n": 0, "minutes": 0}
        self.jour["n"] += 1
        self.jour["minutes"] += minutes

    def _maj(self):
        """(sous self.lock) Les phases échues ; vrai si quelque chose a changé."""
        change = False
        while self.seance is not None and self.sys.monotonic() >= self.seance["fin"]:
            p, _, s = self.seance["phases"][self.seance["i"]]
            if p == "travail":
                self._compter(s // 60)
            change = True
            if not self._avancer(self.seance["fin"]):
                try:
                    self.hub.activite.auto("Pomodoro : séance terminée", categorie="mode")
                except Exception:                            # noqa: BLE001
                    pass
        return change

    def tick(self):
        """Boucle du hub (toutes les 2 s). Ne lève jamais."""
        try:
            with self.lock:
                if not self._relu:
                    self._apres_redemarrage()
                change = self._maj()
            if change:
                self.hub.publier()
        except Exception:                                    # noqa: BLE001
            pass

    # ------------------------------------------------------------------------------------- état et actions
    def status(self):
        with self.lock:
            now, t, r = self.sys.now(), self.sys.monotonic(), self.reglages()
            jour = self.jour if self.jour["date"] == jour_local(now).isoformat() else {"n": 0, "minutes": 0}
            out = {"actif": self.seance is not None, "phase": None, "cycle": None, "cycles": r["cycles"], "fin": None,
                   "duree_s": None, "suivante": None, "num": self.num, "mode_pose": False, "reglages": r,
                   "jour": {"n": jour["n"], "minutes": jour["minutes"]}}
            s = self.seance
            if s is not None:
                p, n, d = s["phases"][s["i"]]
                suite = s["phases"][s["i"] + 1] if s["i"] + 1 < len(s["phases"]) else None
                out.update(phase=p, cycle=n, cycles=s["cycles"], fin=int(now + max(0, s["fin"] - t)), duree_s=d,
                           suivante={"phase": suite[0], "minutes": suite[2] // 60} if suite else None,
                           mode_pose=self.pose is not None and self.hub.modes.version == self.pose["version"])
            return out

    def agir(self, b, client=None):
        """POST /api/pomodoro."""
        a = champs(b, ACTIONS)
        with self.lock:
            if a != "arreter":                               # arrêter n'est jamais refusé
                self.debit.compter(client)
            self._maj()
            if a == "regler":
                self._regler(b)
            elif a == "demarrer":
                if self.seance is not None:
                    raise ApiError(409, "Une séance est déjà en cours.", "en_cours")
                r = self.reglages()
                l, t = phases(r), self.sys.monotonic()
                self._poser_mode(sum(x[2] for x in l))
                self.seance = {"phases": l, "i": 0, "debut": t, "fin": t + l[0][2], "cycles": r["cycles"]}
                self.num += 1
            else:
                if self.seance is None:
                    raise ApiError(409, "Aucune séance en cours.", "pas_de_seance")
                if a == "passer":                            # une phase de travail passée ne compte pas
                    self._avancer(self.sys.monotonic())
                else:
                    self.seance = None
                    self.num += 1
                    self._rendre_mode()
        return self.status()

    def _regler(self, b):
        r = self.reglages()
        if not set(b) - {"action"}:
            raise ApiError(400, "Rien à régler.", "champ")
        for k, permis in CHOIX.items():
            if k in b:
                if type(b[k]) is not int or b[k] not in permis:
                    raise ApiError(400, "« %s » : %s." % (k, ", ".join(map(str, permis))), k)
                r[k] = b[k]
        if "son" in b:
            if not isinstance(b["son"], bool):
                raise ApiError(400, "« son » doit valoir vrai ou faux.", "son")
            r["son"] = b["son"]
        self.state.set(CLE, r)                               # vaut pour la prochaine séance

"""Pomodoro (1.0.69) : des phases de travail et de pause, avec le mode Travail de la tour pendant toute la séance.

Une séance = 1 à 8 phases de travail (4 par défaut), une pause entre deux, une pause longue toutes les 4. Durées dans des
listes FERMÉES. Le démon garde l'heure (horloge monotone) ; les pages dessinent.

Le mode (modes.py)
  - au départ, si la tour est en mode Normal, elle passe en mode Travail jusqu'à la fin de la séance, pauses comprises. Dans TOUT autre
    mode (Cinéma compris : A69-03), la séance ne fait que compter : le mode, l'écran et les notifications retenues ne bougent pas ;
  - à la fin ou à l'arrêt, elle revient au mode Normal, SEULEMENT si personne n'a changé de mode entre temps : modes.version compte
    les changements. Si quelqu'un l'a changé, le Pomodoro continue sans plus jamais y toucher ;
  - l'heure de la tour saute : la fin du mode est recalée sur celle de la séance (`recaler`, appelé avant modes.tick).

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
        self.pose = None                                     # modes.version du mode Travail posé par la séance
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
            if m.etat()["id"] != "normal":
                return
            fin = int(self.sys.now()) + duree_s + MARGE_S
            # 1.0.71 : l'écran sans code peut lancer une séance : une automatisation saura d'où vient ce mode
            m.imposer("travail", fin=fin, duree="heure", plus={CLE_MODE: {"fin": fin}}, par=("ecran",))
            self.pose = m.version

    def _rendre_mode(self):
        """Fin de séance : le mode Normal, si le mode Travail posé au départ est encore celui de la tour."""
        pose, self.pose = self.pose, None
        m = self.hub.modes
        with m.lock:
            if pose is None:
                return
            if m.version == pose and m.etat()["id"] == "travail":
                m.imposer("normal", plus={CLE_MODE: None}, par=("ecran",))
            else:
                self.state.set(CLE_MODE, None)

    def recaler(self):
        """A69-04 : l'heure murale a sauté pendant la séance (qui suit l'horloge monotone) : le mode finit avec elle."""
        with self.lock:
            s, m = self.seance, self.hub.modes
            if s is None or self.pose is None:
                return
            reste = s["fin"] - self.sys.monotonic() + sum(x[2] for x in s["phases"][s["i"] + 1:])
            with m.lock:
                e = m.etat()
                fin = int(self.sys.now() + max(0, reste)) + MARGE_S
                if m.version == self.pose and e["id"] == "travail" and abs((e["fin"] or 0) - fin) > MARGE_S - 60:
                    m.deplacer_fin(fin, {CLE_MODE: {"fin": fin}})

    def _apres_redemarrage(self):
        """Le démon a redémarré pendant une séance : elle est perdue, mais pas le mode d'avant (Normal)."""
        self._relu = True
        d = self.state.get(CLE_MODE)
        if d is None:
            return
        m = self.hub.modes
        with m.lock:
            e = m.etat()
            if isinstance(d, dict) and e["id"] == "travail" and e["fin"] is not None and e["fin"] == d.get("fin"):
                m.imposer("normal", plus={CLE_MODE: None}, par=("ecran",))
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
                           mode_pose=self.pose is not None and self.hub.modes.version == self.pose)
            return out

    def agir(self, b, client=None):
        """POST /api/pomodoro."""
        a = champs(b, ACTIONS)
        with self.lock:
            if not self._relu:
                self._apres_redemarrage()                    # A69-04 : une demande avant le premier tour de boucle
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

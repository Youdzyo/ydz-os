"""Musique de la tour (1.0.45) : le téléphone choisit, l'écran de la tour joue.

La musique « chill » est composée et jouée par l'INTERFACE (ui/js/musique.js, Web Audio) : le démon ne joue aucun
son. Il garde seulement un petit état partagé, pour qu'un téléphone ou un PC pilote la musique qui sort de l'écran
de la tour (dont l'écran n'est pas forcément tactile) :

  allumee, volume       réglages PERSISTÉS (état de la tour), écrits sur le disque seulement s'ils changent ;
  id, seq, commande     commande ponctuelle (« suivant », ou « choisir » + numéro de morceau), volatile. `seq` monte
                        d'un à chaque commande ; `id` est tiré au démarrage du démon (et quand `seq` atteindrait sa
                        borne) : l'écran exécute chaque (id, seq) une seule fois, y compris après un rechargement ;
  joue, numero          ce que l'ÉCRAN DE LA TOUR rapporte (lui seul : route `rapport`), volatile.
  voix_ecran            1.0.49 : l'écran a-t-il une voix française (flash info) ? Rapporté par l'écran (booléen
                        facultatif du `rapport`), volatile ; publié par /api/infos, pas par /api/musique.

1.0.49 : commande « flash » (flash info tout de suite sur l'écran de la tour : « Écouter un flash maintenant »
depuis le téléphone). Comme « suivant », elle rallume la musique : le flash se joue entre deux morceaux.

Aucune chaîne libre venue d'un client n'est gardée : le titre d'un morceau se déduit de son numéro côté interface.
Chaque champ est vérifié strictement (type exact, bornes ; un booléen n'est jamais pris pour un entier).
"""
import secrets
import threading

from .core import ApiError

NB_MORCEAUX = 30                 # ui/js/musique-partitions.js : 30 morceaux, numérotés 0 à 29
VOLUME_DEFAUT = 30
SEQ_MAX = 2 ** 31 - 1            # au-delà : nouvel `id`, `seq` repart à 1 (jamais de débordement côté interface)
CLE = "musique_tour"
ACTIONS = {                      # action -> champs permis (en plus de « action »)
    "regler": {"allumee", "volume"},
    "suivant": set(),
    "choisir": {"morceau"},
    "rapport": {"joue", "numero", "voix"},
    "flash": set(),                  # 1.0.49 : flash info tout de suite (exécuté par l'écran de la tour)
}


def entier(v, lo, hi):
    """Entier Python exact (ni booléen, ni décimal, ni NaN/Infinity, ni texte) dans [lo, hi]."""
    return type(v) is int and lo <= v <= hi


class MusiqueTour:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.lock = threading.Lock()
        self.id = secrets.token_hex(4)
        self.seq = 0
        self.commande = None             # {"type": "suivant"} | {"type": "choisir", "morceau": n}
        self.joue = False
        self.numero = None
        self.rapport_t = None            # horloge monotone du dernier rapport de l'écran
        self.voix_ecran = None           # 1.0.49 : l'écran a une voix française (True/False), None = jamais dit

    # --- réglages persistés ---------------------------------------------------------------------------
    def reglages(self):
        r = self.state.get(CLE)
        r = r if isinstance(r, dict) else {}
        allumee = r.get("allumee") if isinstance(r.get("allumee"), bool) else False
        volume = r.get("volume") if entier(r.get("volume"), 0, 100) else VOLUME_DEFAUT
        return {"allumee": allumee, "volume": volume}

    def _sauver(self, r):
        # State.set n'écrit que si la valeur change (carte SD) ; on lui donne toujours la même forme.
        self.state.set(CLE, {"allumee": r["allumee"], "volume": r["volume"]})

    def _commande(self, cmd):
        if self.seq >= SEQ_MAX:
            self.id, self.seq = secrets.token_hex(4), 0
        self.seq += 1
        self.commande = cmd

    # --- état publié -------------------------------------------------------------------------------------
    def status(self):
        r = self.reglages()
        with self.lock:
            age = None if self.rapport_t is None else max(0, int(self.sys.monotonic() - self.rapport_t))
            return {"allumee": r["allumee"], "volume": r["volume"], "id": self.id, "seq": self.seq,
                    "commande": dict(self.commande) if self.commande else None,
                    "joue": self.joue, "numero": self.numero, "rapport_il_y_a_s": age, "morceaux": NB_MORCEAUX}

    # --- la route ----------------------------------------------------------------------------------------
    def agir(self, b, ecran=False):
        """Corps déjà décodé (dict). Lève ApiError(400/403). Renvoie (état, changé_pour_l_ecran)."""
        action = b.get("action")
        if not isinstance(action, str) or action not in ACTIONS:
            raise ApiError(400, "Action inconnue (regler, suivant, choisir, flash, rapport).", "action")
        en_trop = set(b) - {"action"} - ACTIONS[action]
        if en_trop:
            raise ApiError(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
        with self.lock:
            r = self.reglages()
            if action == "regler":
                if "allumee" not in b and "volume" not in b:
                    raise ApiError(400, "Indique « allumee » ou « volume ».", "champ")
                if "allumee" in b and not isinstance(b["allumee"], bool):
                    raise ApiError(400, "« allumee » doit valoir vrai ou faux.", "allumee")
                if "volume" in b and not entier(b["volume"], 0, 100):
                    raise ApiError(400, "« volume » : un entier de 0 à 100.", "volume")
                r.update({k: b[k] for k in ("allumee", "volume") if k in b})
                self._sauver(r)
            elif action == "suivant":
                r["allumee"] = True                  # comme sur l'appareil : « suivant » relance la lecture
                self._sauver(r)
                self._commande({"type": "suivant"})
            elif action == "flash":                  # 1.0.49 : flash info tout de suite, sur l'écran
                r["allumee"] = True
                self._sauver(r)
                self._commande({"type": "flash"})
            elif action == "choisir":
                if not entier(b.get("morceau"), 0, NB_MORCEAUX - 1):
                    raise ApiError(400, "« morceau » : un entier de 0 à %d." % (NB_MORCEAUX - 1), "morceau")
                r["allumee"] = True
                self._sauver(r)
                self._commande({"type": "choisir", "morceau": b["morceau"]})
            else:                                    # rapport : l'écran de la tour seulement
                if not ecran:
                    raise ApiError(403, "Seul l'écran de la tour rapporte ce qu'il joue.", "ecran")
                if not isinstance(b.get("joue"), bool):
                    raise ApiError(400, "« joue » doit valoir vrai ou faux.", "joue")
                if b.get("numero") is not None and not entier(b.get("numero"), 0, NB_MORCEAUX - 1):
                    raise ApiError(400, "« numero » : un entier de 0 à %d, ou null." % (NB_MORCEAUX - 1), "numero")
                if "voix" in b and not isinstance(b["voix"], bool):
                    raise ApiError(400, "« voix » doit valoir vrai ou faux.", "voix")
                self.joue, self.numero = b["joue"], b.get("numero")
                if "voix" in b:
                    self.voix_ecran = b["voix"]
                self.rapport_t = self.sys.monotonic()
        return self.status(), action != "rapport"

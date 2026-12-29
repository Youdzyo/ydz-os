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

1.0.63 : réglages automatiques (clé « musique_auto », à part de « musique_tour » que les modes réécrivent) :
  nuit_actif, nuit_volume   la nuit (plage de nuit de l'écran, ou mode Nuit), le volume descend tout seul à `nuit_volume`
                            (30 %) s'il était plus fort ; au matin, il revient au niveau d'avant, SAUF si on l'a changé à
                            la main entre-temps (« touche », persisté : un redémarrage du démon la nuit ne rabaisse pas un
                            volume monté à la main ; re-régler la même valeur ne compte pas). Couper le réglage en pleine
                            nuit ne remonte rien avant le matin. A63-14 : DÉSACTIVÉ par défaut (une mise à jour ne change
                            pas le volume de quelqu'un sans le lui dire). Deux écritures par nuit au plus ;
  pause_critique            une alerte CRITIQUE matérielle de la tour (A63-09 : temperature, tour, disque, noeud ; jamais
                            pin ni raccourci, qu'un tiers sans session peut provoquer), cochée dans les notifications et
                            acceptée par leur limiteur, met la musique en pause (activé par défaut). Reprise manuelle.
  A63-12 : « regler » et « regler_auto » : 60 par minute et par client (comme le minuteur), 429 au-delà.

1.0.74 : commande « playlist » (+ id, ou null pour tous les morceaux) : comme « choisir », elle lance la musique. Les listes, et celles
du matin et du soir, sont dans playlists.py ; le statut porte « liste » (les numéros de la playlist en cours, sans son nom) et « pl »
(révision, 0 sans playlist). « flash_seul » : la voix seule, sans lancer la musique (flash à heure fixe, infos.py ; jamais par la route).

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
CLE_AUTO = "musique_auto"        # 1.0.63
NUIT_VOLUME_DEFAUT = 30
NUIT_VERIF_S = 10                # la boucle regarde la nuit au plus toutes les 10 s
PAUSE_TYPES = ("temperature", "tour", "disque", "noeud")   # A63-09 : seules ces alertes critiques mettent en pause
DEBIT_MAX, DEBIT_FENETRE = 60, 60                         # A63-12 (60 : un curseur de volume qu'on promène ne doit pas être refusé)
ACTIONS = {                      # action -> champs permis (en plus de « action »)
    "regler": {"allumee", "volume"},
    "suivant": set(),
    "choisir": {"morceau"},
    "rapport": {"joue", "numero", "voix"},
    "flash": set(),                  # 1.0.49 : flash info tout de suite (exécuté par l'écran de la tour)
    "regler_auto": {"nuit_actif", "nuit_volume", "pause_critique"},   # 1.0.63
    "playlist": {"id"},              # 1.0.74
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
        self.pause_alerte = None         # 1.0.63 : heure (epoch) de la dernière pause sur alerte critique (volatil)
        self._nuit_vue = None            # horloge monotone du dernier coup d'œil à la nuit
        self._nuit_sans_baisse = False   # cette nuit, le volume était déjà assez bas (rien d'écrit)
        self._nuit_courante = False      # dernière nuit vue par la boucle
        self._debits = {}                # A63-12 : client -> instants (monotones) de ses réglages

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

    # --- 1.0.63 : réglages automatiques ---------------------------------------------------------------------
    def auto(self):
        a = self.state.get(CLE_AUTO)
        a = a if isinstance(a, dict) else {}
        b = a.get("baisse")
        if not (isinstance(b, dict) and entier(b.get("avant"), 0, 100)
                and (b.get("pose") is None or entier(b.get("pose"), 0, 100)) and isinstance(b.get("touche"), bool)):
            b = None
        return {"nuit_actif": a.get("nuit_actif") if isinstance(a.get("nuit_actif"), bool) else False,   # A63-14
                "nuit_volume": a.get("nuit_volume") if entier(a.get("nuit_volume"), 0, 100) else NUIT_VOLUME_DEFAUT,
                "pause_critique": a.get("pause_critique") if isinstance(a.get("pause_critique"), bool) else True,
                "baisse": dict(b) if b else None}

    @staticmethod
    def _forme_auto(a):
        return {"nuit_actif": a["nuit_actif"], "nuit_volume": a["nuit_volume"], "pause_critique": a["pause_critique"],
                "baisse": dict(a["baisse"]) if a["baisse"] else None}

    def _en_nuit(self):
        """La nuit de l'écran (heures ou soleil) ou le mode Nuit. Une nuit « posée » par un autre mode (Absent, Cinéma,
        Vacances : musique coupée de toute façon) ne compte pas."""
        try:
            if self.hub.modes.actif() == "nuit":
                return True
            n = self.hub.maison.nuit()
            return bool(n["en_cours"]) and not n.get("force_par_mode")
        except Exception:
            return False

    def tick(self):
        """Boucle du hub : entrée et sortie de la nuit (volume). Ne lève jamais."""
        try:
            t = self.sys.monotonic()
            if self._nuit_vue is not None and t - self._nuit_vue < NUIT_VERIF_S:
                return
            self._nuit_vue = t
            self._tick_nuit(self._en_nuit())
        except Exception:                                    # noqa: BLE001
            pass

    def _tick_nuit(self, nuit):
        with self.lock:
            self._nuit_courante = nuit
            a, r = self.auto(), self.reglages()
            b = a["baisse"]
            if not nuit:
                self._nuit_sans_baisse = False
            if nuit and a["nuit_actif"] and b is None and not self._nuit_sans_baisse:
                # entrée de la nuit : une écriture (le volume baissé, et ce qu'il faudra remettre). Volume déjà assez
                # bas : rien n'est écrit, on s'en souvient en mémoire pour cette nuit (un volume monté à la main ensuite
                # n'est pas rabaissé ; seul un redémarrage du démon pendant la nuit le ferait).
                if r["volume"] <= a["nuit_volume"]:
                    self._nuit_sans_baisse = True
                    return
                pose = a["nuit_volume"]
                a["baisse"] = {"avant": r["volume"], "pose": pose, "touche": False}
                r["volume"] = pose
                self.state.set_plusieurs({CLE: {"allumee": r["allumee"], "volume": r["volume"]},
                                          CLE_AUTO: self._forme_auto(a)})
            elif b is not None and not nuit:         # A63-08 : seulement au matin (couper le réglage ne remonte rien)
                # sortie : le volume d'avant revient, seulement s'il n'a pas été changé à la main pendant la nuit
                if b["pose"] is not None and not b["touche"] and r["volume"] == b["pose"]:
                    r["volume"] = b["avant"]
                a["baisse"] = None
                self.state.set_plusieurs({CLE: {"allumee": r["allumee"], "volume": r["volume"]},
                                          CLE_AUTO: self._forme_auto(a)})

    def sur_alerte(self, type_, niveau, acceptee=True):
        """Hub.alerte : une alerte CRITIQUE matérielle (PAUSE_TYPES), cochée et acceptée par le limiteur des notifications
        (`acceptee`), met la musique en pause (si le réglage le veut). Reprise manuelle."""
        if niveau != "crit" or type_ not in PAUSE_TYPES or not acceptee:
            return False
        try:
            if not self.hub.notifs.reglages()["types"].get(type_):
                return False                         # type décoché par Justin : la musique n'est pas touchée
        except Exception:
            return False
        with self.lock:
            if not self.auto()["pause_critique"]:
                return False
            r = self.reglages()
            if not r["allumee"]:
                return False
            r["allumee"] = False
            self._sauver(r)
            self.pause_alerte = int(self.sys.now())
            return True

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
                    "joue": self.joue, "numero": self.numero, "rapport_il_y_a_s": age, "morceaux": NB_MORCEAUX,
                    "liste": self.hub.playlists.courante(), "pl": self.hub.playlists.rev(),      # 1.0.74
                    "auto": self._auto_public(), "pause_alerte": self.pause_alerte}

    def _auto_public(self):
        a = self.auto()
        b = a["baisse"]
        return {"nuit_actif": a["nuit_actif"], "nuit_volume": a["nuit_volume"], "pause_critique": a["pause_critique"],
                "nuit_baisse": bool(b and b["pose"] is not None),
                "volume_avant": b["avant"] if b and b["pose"] is not None and not b["touche"] else None}

    def flash_seul(self):
        """1.0.74 : flash à heure fixe : l'écran lit les titres. La musique n'est ni lancée, ni coupée, ni réglée."""
        with self.lock:
            self._commande({"type": "flash", "seul": True})

    # --- la route ----------------------------------------------------------------------------------------
    def _debit(self, client):
        """(sous self.lock) A63-12 : 60 réglages par minute et par client ; au-delà, 429."""
        if client is None:
            return
        t = self.sys.monotonic()
        for k in [k for k, v in self._debits.items() if not v or t - v[-1] >= DEBIT_FENETRE]:
            del self._debits[k]
        l = self._debits.setdefault(str(client)[:64], [])
        l[:] = [x for x in l if t - x < DEBIT_FENETRE]
        if len(l) >= DEBIT_MAX:
            raise ApiError(429, "Trop de réglages d'un coup sur la musique : attends une minute.", "trop_vite")
        if len(self._debits) > 64:
            del self._debits[min(self._debits, key=lambda k: self._debits[k][-1] if self._debits[k] else 0)]
        l.append(t)

    def agir(self, b, ecran=False, client=None):
        """Corps déjà décodé (dict). Lève ApiError(400/403). Renvoie (état, changé_pour_l_ecran)."""
        action = b.get("action")
        if not isinstance(action, str) or action not in ACTIONS:
            raise ApiError(400, "Action inconnue (regler, suivant, choisir, playlist, flash, rapport, regler_auto).", "action")
        en_trop = set(b) - {"action"} - ACTIONS[action]
        if en_trop:
            raise ApiError(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
        with self.lock:
            if action in ("regler", "regler_auto"):
                self._debit(client)
            r = self.reglages()
            if action == "regler":
                if "allumee" not in b and "volume" not in b:
                    raise ApiError(400, "Indique « allumee » ou « volume ».", "champ")
                if "allumee" in b and not isinstance(b["allumee"], bool):
                    raise ApiError(400, "« allumee » doit valoir vrai ou faux.", "allumee")
                if "volume" in b and not entier(b["volume"], 0, 100):
                    raise ApiError(400, "« volume » : un entier de 0 à 100.", "volume")
                change_volume = "volume" in b and b["volume"] != r["volume"]   # la même valeur ne compte pas
                r.update({k: b[k] for k in ("allumee", "volume") if k in b})
                a = self.auto()
                if change_volume and a["baisse"] is not None and not a["baisse"]["touche"]:
                    # 1.0.63 : volume changé à la main pendant la nuit : il ne sera pas « remis » le matin
                    a["baisse"]["touche"] = True
                    self.state.set_plusieurs({CLE: {"allumee": r["allumee"], "volume": r["volume"]},
                                              CLE_AUTO: self._forme_auto(a)})
                elif change_volume and a["baisse"] is None and self._nuit_courante:
                    # A63-08 : la nuit, sans baisse (volume déjà bas, ou réglage coupé) : un marqueur persisté dit
                    # « nuit traitée, volume touché à la main » ; un redémarrage du démon ne le rabaissera pas
                    a["baisse"] = {"avant": r["volume"], "pose": None, "touche": True}
                    self.state.set_plusieurs({CLE: {"allumee": r["allumee"], "volume": r["volume"]},
                                              CLE_AUTO: self._forme_auto(a)})
                else:
                    self._sauver(r)
                if b.get("allumee") is True:
                    self.pause_alerte = None
            elif action == "regler_auto":            # 1.0.63
                if not b.keys() - {"action"}:
                    raise ApiError(400, "Indique « nuit_actif », « nuit_volume » ou « pause_critique ».", "champ")
                for k in ("nuit_actif", "pause_critique"):
                    if k in b and not isinstance(b[k], bool):
                        raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
                if "nuit_volume" in b and not entier(b["nuit_volume"], 5, 100):
                    raise ApiError(400, "« nuit_volume » : un entier de 5 à 100.", "nuit_volume")
                a = self.auto()
                a.update({k: b[k] for k in ("nuit_actif", "nuit_volume", "pause_critique") if k in b})
                self.state.set(CLE_AUTO, self._forme_auto(a))
                self._nuit_vue = None                # la boucle revoit la nuit tout de suite
            elif action == "suivant":
                r["allumee"] = True                  # comme sur l'appareil : « suivant » relance la lecture
                self._sauver(r)
                self._commande({"type": "suivant"})
            elif action == "flash":                  # 1.0.49 : flash info tout de suite, sur l'écran
                r["allumee"] = True
                self._sauver(r)
                self._commande({"type": "flash"})
            elif action == "playlist":               # 1.0.74 : une playlist (ou tous les morceaux), tout de suite
                if "id" not in b:
                    raise ApiError(400, "Indique la playlist (« id »), ou null pour tous les morceaux.", "id")
                self.hub.playlists.choisir(b["id"])
                r["allumee"] = True
                self._sauver(r)
                self._commande({"type": "playlist"})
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

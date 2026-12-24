"""Playlists de la musique de fond (1.0.74) : des listes nommées de morceaux, et celles du matin et du soir.

Le démon ne joue rien (voir musique.py) : il garde les listes et dit laquelle vaut en ce moment.

  Playlists  huit au plus (clé « playlists ») : {id, nom (30 caractères, nettoyé), morceaux (numéros 0 à 29, sans doublon, 1 à 30),
             aleatoire}. Un morceau n'est jamais qu'un numéro : aucun fichier, aucune adresse, aucun titre venu d'un client.
  Plages     « matin » et « soir » : {actif (faux au départ), de, a, playlist}. De telle heure à telle heure, la musique de fond, SI ELLE
             JOUE, prend cette playlist au morceau suivant. Une plage ne lance jamais la musique, ne la coupe pas et ne touche pas au volume.
  Choix      la playlist lancée sur la tour (None : les 30 morceaux). Lancée pendant une plage, elle passe devant jusqu'à la fin de
             cette plage (en mémoire : après un redémarrage du démon, la plage reprend sa place).

L'état périodique porte seulement les numéros de la liste en cours, jamais son nom (l'écran sans code et le mode Invités le lisent),
et une révision des playlists. Une écriture par changement, aucune au passage d'une plage.
"""
import secrets
import threading
import time
import zlib

from .core import ApiError
from .ecran_vivant import Debit, champs, nettoyer_texte
from .horloge import RE_HEURE, RE_ID

CLE = "playlists"
MAX, NOM_MAX = 8, 30
NB_MORCEAUX = 30                              # musique.py importe ce module : la constante est redite (essai : elles sont égales)
PLAGES = ("matin", "soir")
PLAGES_DEFAUT = {"matin": {"actif": False, "de": "07:00", "a": "10:00", "playlist": None},
                 "soir": {"actif": False, "de": "19:00", "a": "23:00", "playlist": None}}
ACTIONS = {"playlist": {"id", "nom", "morceaux", "aleatoire"}, "supprimer": {"id"}, "plage": {"quand", "actif", "de", "a", "playlist"}}


def dans_plage(hm, de, a):
    """« HH:MM » dans [de, a[ ; une plage peut passer minuit ; bornes égales : jamais."""
    return de <= hm < a if de < a else (hm >= de or hm < a) if de > a else False


class Playlists:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.debit = Debit(self.sys.monotonic)
        self._outre = None                    # la plage pendant laquelle Justin a choisi autre chose

    # ------------------------------------------------------------------------------------- état gardé
    @staticmethod
    def _morceaux(v):
        if not isinstance(v, list) or not 1 <= len(v) <= NB_MORCEAUX or any(type(n) is not int or not 0 <= n < NB_MORCEAUX for n in v) \
                or len(set(v)) != len(v):
            raise ApiError(400, "Choisis de 1 à %d morceaux, chacun une seule fois." % NB_MORCEAUX, "morceaux")
        return list(v)

    def _lire(self):
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        listes = []
        for x in d.get("listes") if isinstance(d.get("listes"), list) else []:
            try:
                if len(listes) < MAX and RE_ID.fullmatch(x["id"]) and all(y["id"] != x["id"] for y in listes):
                    listes.append({"id": x["id"], "nom": nettoyer_texte(x["nom"], NOM_MAX, "nom"), "morceaux": self._morceaux(x["morceaux"]),
                                   "aleatoire": x.get("aleatoire") is True})
            except (KeyError, TypeError, ApiError):
                continue
        ids = {x["id"] for x in listes}
        plages = {}
        for q in PLAGES:
            p = d.get("plages") if isinstance(d.get("plages"), dict) else {}
            p, z = p.get(q) if isinstance(p.get(q), dict) else {}, dict(PLAGES_DEFAUT[q])
            for k in ("de", "a"):
                if isinstance(p.get(k), str) and RE_HEURE.fullmatch(p[k]):
                    z[k] = p[k]
            z["playlist"] = p.get("playlist") if isinstance(p.get("playlist"), str) and p["playlist"] in ids else None
            z["actif"] = p.get("actif") is True and z["playlist"] is not None
            plages[q] = z
        c = d.get("choix")
        return {"listes": listes, "plages": plages, "choix": c if isinstance(c, str) and c in ids else None}

    def trouver(self, ident):
        return next((x for x in self._lire()["listes"] if x["id"] == ident), None)

    # ------------------------------------------------------------------------------------- ce qui vaut maintenant
    def _plage(self, d):
        hm = time.strftime("%H:%M", time.localtime(self.sys.now()))
        return next((q for q in PLAGES if d["plages"][q]["actif"] and dans_plage(hm, d["plages"][q]["de"], d["plages"][q]["a"])), None)

    def courante(self):
        """Bloc « liste » de l'état de la musique : la playlist que l'écran de la tour doit suivre, None pour les 30 morceaux."""
        with self.lock:
            d = self._lire()
            q = self._plage(d)
            if q != self._outre:
                self._outre = None
            i = d["plages"][q]["playlist"] if q and self._outre is None else d["choix"]
            x = next((x for x in d["listes"] if x["id"] == i), None)
            return {"id": x["id"], "morceaux": x["morceaux"], "aleatoire": x["aleatoire"],
                    "plage": q if q and self._outre is None else None} if x else None

    def rev(self):
        """0 sans playlist, sinon une révision : un appareil ne relit GET /api/playlists que si elle a changé."""
        d = self._lire()
        return (zlib.crc32(repr((d["listes"], d["plages"])).encode()) & 0x7fffffff) or 1 if d["listes"] else 0

    def choisir(self, ident):
        """La playlist lancée sur la tour (None : tous les morceaux)."""
        with self.lock:
            if ident is not None and (not isinstance(ident, str) or self.trouver(ident) is None):
                raise ApiError(404, "Cette playlist n'existe plus.", "inconnu_id")
            d = self._lire()
            self._outre = self._plage(d)
            if d["choix"] != ident:
                self._sauver(dict(d, choix=ident))

    def _sauver(self, d):
        self.state.set(CLE, d)

    def status(self):
        d, c = self._lire(), self.courante()
        return {"playlists": d["listes"], "plages": d["plages"], "choix": d["choix"], "en_cours": c["id"] if c else None,
                "plage": c["plage"] if c else None, "rev": self.rev(), "bornes": {"playlists": MAX, "nom": NOM_MAX, "morceaux": NB_MORCEAUX}}

    # ------------------------------------------------------------------------------------- la route
    def agir(self, b, client=None):
        """POST /api/playlists. Une écriture par changement."""
        a = champs(b, ACTIONS)
        with self.lock:
            self.debit.compter(client)
            d = self._lire()
            getattr(self, "_a_" + a)(d, b)
            self._sauver(d)
        return self.status()

    @staticmethod
    def _une(d, i):
        x = next((x for x in d["listes"] if x["id"] == i), None) if isinstance(i, str) else None
        if x is None:
            raise ApiError(404, "Cette playlist n'existe plus.", "inconnu_id")
        return x

    def _a_playlist(self, d, b):
        """Sans « id » : ajoute ; avec : change les seuls champs donnés."""
        x = self._une(d, b["id"]) if "id" in b else {"nom": None, "morceaux": None, "aleatoire": False}
        if "id" not in b and len(d["listes"]) >= MAX:
            raise ApiError(409, "Déjà %d playlists : supprimes-en une d'abord." % MAX, "plein")
        nom = nettoyer_texte(b.get("nom", x["nom"]), NOM_MAX, "nom")
        if any(y is not x and y["nom"].casefold() == nom.casefold() for y in d["listes"]):
            raise ApiError(409, "Une playlist porte déjà ce nom.", "nom")
        morceaux = self._morceaux(b.get("morceaux", x["morceaux"]))
        al = b.get("aleatoire", x["aleatoire"])
        if not isinstance(al, bool):
            raise ApiError(400, "« aleatoire » doit valoir vrai ou faux.", "aleatoire")
        x.update(nom=nom, morceaux=morceaux, aleatoire=al)
        if "id" not in b:
            x["id"] = secrets.token_hex(4)
            while any(y["id"] == x["id"] for y in d["listes"]):
                x["id"] = secrets.token_hex(4)
            d["listes"].append(x)

    def _a_supprimer(self, d, b):
        x = self._une(d, b.get("id"))
        d["listes"].remove(x)
        for p in d["plages"].values():
            if p["playlist"] == x["id"]:
                p.update(playlist=None, actif=False)
        if d["choix"] == x["id"]:
            d["choix"] = None

    def _a_plage(self, d, b):
        q = b.get("quand")
        if not isinstance(q, str) or q not in PLAGES:
            raise ApiError(400, "« quand » : matin ou soir.", "quand")
        p = d["plages"][q]
        for k in ("de", "a"):
            if k in b:
                if not isinstance(b[k], str) or not RE_HEURE.fullmatch(b[k]):
                    raise ApiError(400, "Une heure de la forme 07:30.", k)
                p[k] = b[k]
        if p["de"] == p["a"]:
            raise ApiError(400, "Le début et la fin doivent être différents.", "a")
        if "playlist" in b:
            p["playlist"] = self._une(d, b["playlist"])["id"]
        if "actif" in b:
            if not isinstance(b["actif"], bool):
                raise ApiError(400, "« actif » doit valoir vrai ou faux.", "actif")
            if b["actif"] and p["playlist"] is None:
                raise ApiError(400, "Choisis d'abord la playlist de cette plage.", "playlist")
            p["actif"] = b["actif"]

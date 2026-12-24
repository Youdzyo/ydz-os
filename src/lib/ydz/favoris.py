"""Favoris épinglés et défaut d'apparence de la tour (1.0.74).

FAVORIS. Douze au plus, partagés entre les appareils (clé « favoris » de l'état : écrite seulement quand on épingle, retire ou range).
Un favori n'est qu'un TYPE et une RÉFÉRENCE, pris dans des listes fermées ou parmi ce qui existe sur la tour. Aucun texte, aucune
adresse, aucune commande ne vient du client :
  page       une page de l'interface (PAGES) ;
  app        une app du catalogue ;
  routine    une routine ;
  minuteur   un minuteur favori du tableau ;
  playlist   une playlist ;
  action     ACTIONS (musique, flash info, modes, veilleuse).

IL NE DONNE AUCUN DROIT. Rien n'est lancé ici : l'interface rejoue l'action par sa route ordinaire, avec le niveau de celui qui appuie.
La lecture dit seulement à l'avance ce qui sera refusé (« permis », « raison »), pour que le bouton le montre. À l'écran sans code, une
routine non marquée pour lui n'est PAS nommée (cet écran ne connaît que les routines marquées, voir node.h_routines).

Ce qui n'existe plus (routine supprimée, app retirée du catalogue) reste épinglé, marqué « absent » : lire n'écrit jamais.

APPARENCE. Le thème et la teinte des appareils qui n'ont rien choisi, écran de la tour compris (clé « apparence »). Deux listes
fermées ; le défaut est celui de toujours : sombre, orange.
"""
import re
import secrets
import threading

from .core import ApiError
from .ecran_vivant import Debit, champs
from .horloge import RE_ID

CLE = "favoris"
MAX = 12
TYPES = ("page", "app", "routine", "minuteur", "playlist", "action")
# Liste fermée ; la même que favoris.js (PAGES). « vue » ou « vue/onglet ».
PAGES = ("accueil", "apps", "apps/sante", "stockage", "reseau", "historique", "labo/pi", "labo/maison", "labo/sondes", "labo/securite",
         "agents", "iphone", "terminal", "routines", "ecran", "quotidien/courses", "quotidien/pomodoro", "quotidien/dates",
         "quotidien/meteo", "jeux/serveur", "scene/chat", "scene/missions", "scene/jeux", "rapport", "alertes", "sante", "sante/agenda",
         "reglages", "reglages/musique", "reglages/apparence", "reglages/sauvegarde", "reglages/donnees")
ACTIONS = ("musique-lecture", "musique-pause", "musique-suivant", "flash", "veilleuse", "veilleuse-eteindre", "mode-normal", "mode-nuit",
           "mode-absent", "mode-cinema", "mode-travail")
RE_APP = re.compile(r"[a-z0-9-]{1,40}")
ACTIONS_ROUTE = {"epingler": {"type", "ref"}, "retirer": {"id"}, "ordonner": {"ids"}}

CLE_APPARENCE = "apparence"
THEMES = ("sombre", "clair", "appareil", "soleil")
ACCENTS = ("terracotta", "ambre", "sauge", "lagon", "azur", "lilas", "rose", "ardoise")


class Favoris:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.debit = Debit(self.sys.monotonic)

    # ------------------------------------------------------------------------------------- état gardé
    @staticmethod
    def _forme(t, ref):
        """La référence a-t-elle la bonne forme pour ce type ? (listes fermées, identifiants)"""
        if not isinstance(ref, str) or t not in TYPES:
            return False
        return {"page": ref in PAGES, "action": ref in ACTIONS, "app": bool(RE_APP.fullmatch(ref))}.get(t, bool(RE_ID.fullmatch(ref)))

    def _lire(self):
        """La liste gardée, revérifiée entrée par entrée : une entrée abîmée saute."""
        l, out = self.state.get(CLE), []
        for x in l if isinstance(l, list) else []:
            if len(out) < MAX and isinstance(x, dict) and isinstance(x.get("id"), str) and RE_ID.fullmatch(x["id"]) \
                    and isinstance(x.get("type"), str) and self._forme(x["type"], x.get("ref")) and all(
                        y["id"] != x["id"] and (y["type"], y["ref"]) != (x["type"], x["ref"]) for y in out):
                out.append({"id": x["id"], "type": x["type"], "ref": x["ref"]})
        return out

    def _nom(self, t, ref):
        """(nom, icône, permis à l'écran sans code) d'une chose qui existe, ou None. Pages et actions : nommées par l'interface."""
        if t == "app":
            a = self.hub.node.apps.catalog.get(ref)
            return (str(a.get("nom", ref))[:60], str(a.get("icone") or "layout-grid")[:40], True) if a else None
        if t == "routine":
            r = next((r for r in self.hub.routines.liste() if r["id"] == ref), None)
            return (r["nom"], r["icone"], r["ecran"]) if r else None
        if t == "minuteur":
            f = next((f for f in self.hub.tableau.status()["favoris"] if f["id"] == ref), None)
            return (f["nom"], "timer", True) if f else None
        if t == "playlist":
            p = self.hub.playlists.trouver(ref)
            return (p["nom"], "list-music", True) if p else None
        return "", "", True

    # ------------------------------------------------------------------------------------- lire
    def resume(self):
        """/api/etat : une révision courte, None sans favori. La liste se lit par GET /api/favoris quand elle change. Les noms y entrent :
        une routine renommée ou supprimée change aussi la révision."""
        l = self._lire()
        if not l:
            return None
        import zlib
        return "%08x" % (zlib.crc32(repr([(x["id"], self._nom(x["type"], x["ref"])) for x in l]).encode()) & 0xffffffff)

    def status(self, ecran=False):
        """`ecran` : l'appelant est l'écran de la tour, sans code."""
        out = []
        for x in self._lire():
            n = self._nom(x["type"], x["ref"])
            f = dict(x, nom=n[0] if n else "", icone=n[1] if n else "", absent=n is None, permis=n is not None, raison="")
            if n is None:
                f["raison"] = "N'existe plus : retire-le de tes favoris."
            elif ecran and not n[2]:
                f.update(nom="Routine", icone="lock", permis=False,
                         raison="Pas depuis cet écran : allume « Sur l'écran de la tour, sans code » dans la routine.")
            out.append(f)
        return {"favoris": out, "max": MAX, "rev": self.resume()}

    # ------------------------------------------------------------------------------------- la route
    def agir(self, b, client=None):
        """POST /api/favoris. Une écriture par changement, aucune si rien ne change."""
        a = champs(b, ACTIONS_ROUTE)
        with self.lock:
            self.debit.compter(client)
            l = self._lire()
            if a == "epingler":
                t, ref = b.get("type"), b.get("ref")
                if not isinstance(t, str) or t not in TYPES:
                    raise ApiError(400, "Type de favori inconnu (%s)." % ", ".join(TYPES), "type")
                if not self._forme(t, ref) or self._nom(t, ref) is None:
                    raise ApiError(400, "Ce favori n'existe pas.", "ref")
                if any((x["type"], x["ref"]) == (t, ref) for x in l):
                    return
                if len(l) >= MAX:
                    raise ApiError(409, "Déjà %d favoris : retires-en un d'abord." % MAX, "plein")
                i = secrets.token_hex(4)
                while any(x["id"] == i for x in l):
                    i = secrets.token_hex(4)
                l.append({"id": i, "type": t, "ref": ref})
            elif a == "retirer":
                i = b.get("id")
                if not isinstance(i, str) or not any(x["id"] == i for x in l):
                    raise ApiError(404, "Il n'est plus là.", "inconnu_id")
                l = [x for x in l if x["id"] != i]
            else:
                ids = b.get("ids")
                if not isinstance(ids, list) or len(ids) != len(l) or any(not isinstance(i, str) for i in ids) \
                        or set(ids) != {x["id"] for x in l}:
                    raise ApiError(409, "La liste a changé entre-temps : recommence.", "ordre")
                l.sort(key=lambda x: ids.index(x["id"]))
            self.state.set(CLE, l)


class Apparence:
    def __init__(self, hub):
        self.state = hub.node.state
        self.debit = Debit(hub.sys.monotonic)
        self.lock = threading.Lock()

    def status(self):
        d = self.state.get(CLE_APPARENCE)
        d = d if isinstance(d, dict) else {}
        t, a = d.get("theme"), d.get("accent")
        return {"theme": t if isinstance(t, str) and t in THEMES else THEMES[0],
                "accent": a if isinstance(a, str) and a in ACCENTS else ACCENTS[0]}

    def agir(self, b, client=None):
        """POST /api/apparence : {"theme"} et/ou {"accent"}, listes fermées."""
        if not isinstance(b, dict) or not b or set(b) - {"theme", "accent"}:
            raise ApiError(400, "Indique « theme » ou « accent ».", "champ")
        for cle, permis in (("theme", THEMES), ("accent", ACCENTS)):
            if cle in b and (not isinstance(b[cle], str) or b[cle] not in permis):
                raise ApiError(400, "« %s » : %s." % (cle, ", ".join(permis)), cle)
        with self.lock:
            self.debit.compter(client)
            self.state.set(CLE_APPARENCE, dict(self.status(), **b))
        return self.status()

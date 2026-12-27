"""Disposition de l'accueil (1.0.75) : quelles tuiles, dans quel ordre, à quelle taille. Une par genre d'appareil.

Rien que des mots de listes fermées : un appareil (APPAREILS), des tuiles (TUILES), une taille (TAILLES ; « non » : masquée). Aucun texte,
aucune adresse ne vient du client. Clé « accueil » de l'état, écrite seulement au changement ; absente tant que rien n'est arrangé.

LA DISPOSITION D'ORIGINE N'EST PAS ICI : c'est l'interface qui la dessine (ui/js/disposition.js). Une tuile que la liste gardée ne nomme pas
(une version plus récente en ajoute une) prend sa place d'origine. « Remettre d'origine » efface la liste.

CE QU'UNE DISPOSITION NE PEUT PAS FAIRE : cacher ce qui presse. Alertes, « À regarder », cartes de rappel, sonneries et messages ne sont pas
des tuiles de cette liste ; l'interface les pose devant.

QUI. L'écran de la tour sans code n'arrange que l'écran (node.h_accueil_set) et ne lit que sa disposition.
"""
import threading

from .core import ApiError
from .ecran_vivant import Debit

CLE = "accueil"
APPAREILS = {"tel": "Téléphone", "pc": "PC", "ecran": "Écran de la tour"}
# Les mêmes que disposition.js (TUILES)
TUILES = {"maintenant": "Maintenant", "tour": "La tour", "aujourdhui": "Aujourd'hui", "raccourcis": "Raccourcis", "niveau": "Niveau", "donnees": "Données 4G",
          "postit": "Post-it", "minuteurs": "Minuteurs", "modes": "Modes", "routines": "Routines", "outils": "Outils", "stockage": "Stockage", "reseau": "Réseau",
          "apps": "Apps", "ventilo": "Ventilateur", "pi": "Les Pi", "astuce": "À savoir"}
TAILLES = {"p": "petite", "g": "large", "non": "masquée"}


class Accueil:
    def __init__(self, hub):
        self.state = hub.node.state
        self.lock = threading.Lock()
        self.debit = Debit(hub.sys.monotonic)

    @staticmethod
    def valider(l):
        """La liste [[tuile, taille], …] telle qu'elle sera gardée ; lève ApiError si elle sort des listes fermées."""
        if not isinstance(l, list) or not 1 <= len(l) <= len(TUILES):
            raise ApiError(400, "« tuiles » : de 1 à %d tuiles." % len(TUILES), "tuiles")
        vues = set()
        for x in l:
            if not isinstance(x, list) or len(x) != 2 or not all(isinstance(y, str) for y in x) or x[0] not in TUILES or x[1] not in TAILLES or x[0] in vues:
                raise ApiError(400, "Une tuile inconnue, en double, ou d'une taille inconnue.", "tuiles")
            vues.add(x[0])
        return [list(x) for x in l]

    def _lire(self):
        """{appareil: liste} : une disposition abîmée est ignorée en entier (celle d'origine revient)."""
        d, out = self.state.get(CLE), {}
        for a in APPAREILS:
            if isinstance(d, dict) and a in d:
                try:
                    out[a] = self.valider(d[a])
                except ApiError:
                    pass
        return out

    def resume(self, ecran=False):
        """/api/etat : {appareil: « tuile:taille … »}, ou None tant que rien n'est arrangé. `ecran` : l'écran sans code, sa disposition seule."""
        d = {a: " ".join(":".join(x) for x in l) for a, l in self._lire().items() if a == "ecran" or not ecran}
        return d or None

    def status(self, ecran=False):
        return {"accueil": self.resume(ecran)}

    def agir(self, b, client=None):
        """POST /api/accueil : {"appareil", "tuiles"} ou {"appareil", "origine": true}."""
        if not isinstance(b, dict) or set(b) not in ({"appareil", "tuiles"}, {"appareil", "origine"}):
            raise ApiError(400, "Indique « appareil », puis « tuiles » ou « origine ».", "champ")
        a = b["appareil"]
        if not isinstance(a, str) or a not in APPAREILS:
            raise ApiError(400, "« appareil » : %s." % ", ".join(APPAREILS), "appareil")
        if "origine" in b and b["origine"] is not True:
            raise ApiError(400, "« origine » doit valoir vrai.", "origine")
        l = self.valider(b["tuiles"]) if "tuiles" in b else None
        with self.lock:
            self.debit.compter(client)
            d = self._lire()
            if l is None:
                d.pop(a, None)
            else:
                d[a] = l
            if d or self.state.get(CLE) is not None:
                self.state.set(CLE, d)


def a_voir(hub, noeuds):
    """/api/etat, pour « À regarder » : les sondes en panne et les Pi qui décrochent, tirés de ce que la tour sait déjà ; None s'il n'y a rien.
    Jamais l'adresse d'une cible. « alertes » : les types que l'on a demandé à recevoir ; sans eux, l'interface en fait un simple rappel."""
    ko = [c["nom"] for c in hub.sondes.cibles() if c["actif"] and (hub.sondes.vus.get(c["id"]) or {}).get("ok") is False] if hub.sondes.vus else []
    from .lab import PERTES
    pis = [n["nom"] for n in noeuds if n.get("en_ligne") and hub.decroche.pertes(n["nom"]) >= PERTES]
    if not ko and not pis:
        return None
    types = hub.notifs.reglages()["types"]
    return {"sondes": len(ko), "sonde": ko[0] if ko else "", "pis": pis, "alertes": [t for t in ("sonde", "wifi_noeud") if types.get(t) is True]}

"""Le flux d'événements d'un téléphone, sans répéter ce qu'il sait déjà (1.0.73).

L'état complet de la tour fait une douzaine de Ko, et presque rien n'y change d'une seconde à l'autre. À une page qui sait les lire (en-tête
« X-YDZ-Flux: ecarts », ui/js/api.js), le flux envoie l'état UNE fois, puis seulement des écarts :

    écart d'un objet ou d'une liste de même longueur : {clé: [1, valeur]} remplace ; {clé: [2, écart]} descend ; {clé: [0]} enlève

`Suivi` garde ce que CE client a reçu, après la réduction qui le concerne (écran sans code, mode Invités) : une réduction qui commence enlève
donc vraiment ce qu'il ne doit plus voir, et rien de ce qu'on lui cache n'entre dans un écart.

RYTHME. Au plus un envoi toutes les 2 secondes (3 de loin) ; ce qui arrive entre deux est regroupé, jamais perdu. Si seules des MESURES ont bougé
(heure, processeur, température…), un envoi toutes les 6 secondes (12 de loin). Si rien n'a bougé : rien, sauf un battement toutes les 15 secondes.
"""
import json

MESURES = frozenset(("heure", "uptime", "charge", "rx_bps", "tx_bps", "cpu", "temp", "utilise", "pct", "watts", "euros_mois", "kwh_mois", "vu_il_y_a", "rpm", "vitesse", "signal_dbm"))
PAS_S, PAS_LOIN_S, MESURES_S, MESURES_LOIN_S = 2.0, 3.0, 6.0, 12.0
BATTEMENT_S = 15.0


def ecart(a, b):
    """Ce qui mène de `a` à `b` (deux objets, ou deux listes de même longueur) ; {} s'ils sont pareils."""
    out = {}
    paires = [(k, a.get(k, ecart), b.get(k, ecart)) for k in list(b) + [k for k in a if k not in b]] if isinstance(a, dict) else [(str(i), x, y) for i, (x, y) in enumerate(zip(a, b))]
    for k, x, y in paires:
        if y is ecart:
            out[k] = [0]
        elif x is ecart:
            out[k] = [1, y]
        elif isinstance(x, dict) and isinstance(y, dict) or isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
            d = ecart(x, y)
            if d:
                out[k] = [2, d]
        elif x != y or type(x) is not type(y):
            out[k] = [1, y]
    return out


def mesures_seules(d, dans=False):
    """Vrai si cet écart ne touche que des mesures."""
    return all(dans or k in MESURES or v[0] == 2 and mesures_seules(v[1]) for k, v in d.items())


def appliquer(a, d):
    """L'inverse, comme le fait la page (pour les essais)."""
    out = dict(a) if isinstance(a, dict) else list(a)
    for k, v in d.items():
        c = k if isinstance(out, dict) else int(k)
        if v[0] == 0:
            del out[c]
        else:
            out[c] = v[1] if v[0] == 1 else appliquer(out[c], v[1])
    return out


class Suivi:
    """Ce qu'un client a reçu, et ce qui attend de partir."""

    def __init__(self, etat, mono, loin=False, heure=None):
        self.heure = heure                                   # fonction : l'heure de la tour au moment d'envoyer (l'état, lui, a pu attendre 2 secondes)
        self.connu, self.attend = self.copie(etat), None
        self.dit = self.signe = mono
        self.pas, self.lent = (PAS_LOIN_S, MESURES_LOIN_S) if loin else (PAS_S, MESURES_S)

    @staticmethod
    def copie(etat):
        return json.loads(json.dumps(etat, ensure_ascii=False))

    def nouveau(self, etat):
        self.attend = etat

    def delai(self, mono):
        """Secondes à attendre au plus avant de rappeler `a_dire`."""
        return max(0.05, min(BATTEMENT_S - (mono - self.signe), self.pas - (mono - self.dit) if self.attend is not None else BATTEMENT_S))

    def a_dire(self, mono):
        """L'écart à envoyer maintenant, ou None."""
        if self.attend is None or mono - self.dit < self.pas:
            return None
        etat = self.copie(self.attend)
        if self.heure and "heure" in etat:
            etat["heure"] = int(self.heure())
        d = ecart(self.connu, etat)
        if not d:
            self.attend = None
            return None
        if mesures_seules(d) and mono - self.dit < self.lent:
            self.attend = None                               # le tour suivant en apporte de plus fraîches
            return None
        self.connu, self.attend, self.dit, self.signe = etat, None, mono, mono
        return d

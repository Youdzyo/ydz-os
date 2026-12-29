"""Journal du service (1.0.66) : les dernières lignes des journaux de YDZ, à la demande, sous code PIN.

Sources, en liste FERMÉE (rien de ce que le client envoie n'entre dans une commande : il choisit un mot de SERVICES et un
mot de GRAVITES, tout autre mot est refusé) :
  - ydzd, écran, terminal : `journalctl -u <unité fixe>` ;
  - mises à jour : la fin de /var/log/ydz/paquets.log (la chaîne d'installation y écrit), pas de journalctl.

Bornes : 300 lignes et 60 000 caractères au plus, 400 caractères par ligne, 6 lectures par minute en tout, aucun suivi en continu. Tout passe par masque.masquer (jetons, clés, mots de passe, adresses publiques, MAC).
Route : GET /api/sante/journal, preuve forte STRICTE (un journal peut contenir des choses privées malgré le masquage).
"""
import json
import re
import threading

from . import paquet
from .core import ApiError
from .masque import masquer

SERVICES = {                       # mot du client -> (nom affiché, unité fixe ou None)
    "ydzd": ("Service principal", "ydzd.service"),
    "ecran": ("Écran", "ydz-kiosk.service"),
    "terminal": ("Terminal", "ydz-terminal.service"),
    "maj": ("Mises à jour", None),
}
GRAVITES = {"tout": ("Tout", None), "attention": ("Attention et erreurs", "warning"), "erreurs": ("Erreurs", "err")}
LIGNES = 300
LIGNE_MAX = 400
DEMARRAGES_S = 600                 # la liste des démarrages est gardée 10 min (longue à calculer sur un gros journal)
CARACTERES = 60_000
FICHIER_OCTETS = 96 * 1024
DEBIT, FENETRE = 6, 60.0
MAX_DEMARRAGES = 10
CMD_DEMARRAGES = ["journalctl", "--list-boots", "--no-pager", "-q", "-o", "json"]
RE_LIGNE_FICHIER = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) (.*)$")
RE_ERREUR = re.compile(r"(?i)\b(échec|echec|erreur|error|impossible|traceback|failed)\b")


def commande(service, gravite):
    """La commande journalctl d'un service : arguments fixes seulement (les deux mots sont des clés des tables)."""
    unite = SERVICES[service][1]
    cmd = ["journalctl", "-u", unite, "-n", str(LIGNES), "--no-pager", "-q", "-o", "json",
           "--output-fields=MESSAGE,PRIORITY"]
    p = GRAVITES[gravite][1]
    return cmd + ["-p", p] if p else cmd


def niveau(priorite):
    try:
        p = int(priorite)
    except (TypeError, ValueError):
        return "info"
    return "erreur" if p <= 3 else "attention" if p == 4 else "info"


def _message(v):
    """MESSAGE de journalctl -o json : texte, ou liste d'octets s'il n'est pas en UTF-8, ou null s'il est trop long."""
    if isinstance(v, str):
        return v
    if isinstance(v, list) and all(type(x) is int and 0 <= x < 256 for x in v[:8192]):
        return bytes(v[:8192]).decode("utf-8", "replace")
    return "(ligne trop longue pour être affichée)" if v is None else ""


def lire_json(texte):
    """Sortie de `journalctl -o json` -> [{"t", "niveau", "texte"}], la plus ancienne d'abord."""
    out = []
    for l in (texte or "").splitlines():
        try:
            d = json.loads(l)
            t = int(d.get("__REALTIME_TIMESTAMP")) // 1_000_000
        except (ValueError, TypeError, AttributeError, RecursionError):
            continue
        n = niveau(d.get("PRIORITY"))
        for ligne in _message(d.get("MESSAGE"))[:8192].splitlines()[:40]:
            ligne = masquer(ligne).rstrip()[:LIGNE_MAX]
            if ligne.strip():
                out.append({"t": t if 0 < t < 2 ** 40 else None, "niveau": n, "texte": ligne})
    return out


def lire_fichier(octets, gravite):
    """Fin de paquets.log (« AAAA-MM-JJ HH:MM:SS texte », et la sortie brute d'apres.sh)."""
    import time
    out, t = [], None
    lignes = (octets or b"").decode("utf-8", "replace").splitlines()
    if octets and len(octets) >= FICHIER_OCTETS:
        lignes = lignes[1:]                     # première ligne coupée au milieu
    for l in lignes[-2000:]:
        m = RE_LIGNE_FICHIER.match(l)
        if m:
            try:
                t = int(time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")))
                l = m.group(2)
            except (ValueError, OverflowError):
                pass
        n = "erreur" if RE_ERREUR.search(l) else "info"
        if gravite != "tout" and n != "erreur":
            continue
        l = masquer(l).rstrip()[:LIGNE_MAX]
        if l.strip():
            out.append({"t": t, "niveau": n, "texte": l})
    return out


def borner(lignes):
    """Les plus récentes d'abord gardées : LIGNES lignes et CARACTERES caractères au plus (l'ordre ne change pas)."""
    garde, total = [], 0
    for l in reversed(lignes[-LIGNES:]):
        total += len(l["texte"]) + 1
        if total > CARACTERES:
            break
        garde.append(l)
    return garde[::-1], len(garde) < len(lignes)


def lire_demarrages(texte):
    """`journalctl --list-boots -o json` -> [{"debut", "fin", "actuel"}], le plus récent d'abord. [] si illisible."""
    try:
        d = json.loads(texte or "")
    except (ValueError, RecursionError):
        return []
    out = []
    for b in d if isinstance(d, list) else []:
        try:
            a, z = int(b["first_entry"]) // 1_000_000, int(b["last_entry"]) // 1_000_000
            out.append({"debut": a, "fin": z, "actuel": int(b.get("index", 1)) == 0})
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return sorted(out, key=lambda x: -x["debut"])[:MAX_DEMARRAGES]


class JournalService:
    def __init__(self, sys):
        self.sys = sys
        self.verrou = threading.Lock()
        self._lectures = []
        self._demarrages = None              # (monotonic, liste)

    def _debit(self):
        t = self.sys.monotonic()
        with self.verrou:
            self._lectures = [x for x in self._lectures if 0 <= t - x < FENETRE]
            if len(self._lectures) >= DEBIT:
                raise ApiError(429, "Trop de lectures du journal : attends une minute (6 par minute au plus).", "trop_vite")
            self._lectures.append(t)

    def lire(self, service, gravite):
        """Après contrôle de l'accès par la route. Mots hors liste refusés avant toute commande."""
        if not isinstance(service, str) or service not in SERVICES:
            raise ApiError(400, "Service inconnu (ydzd, ecran, terminal ou maj).", "service")
        if not isinstance(gravite, str) or gravite not in GRAVITES:
            raise ApiError(400, "Gravité inconnue (tout, attention ou erreurs).", "gravite")
        self._debit()
        note = None
        if service == "maj":
            brut = self.sys.lire_octets(paquet.JOURNAL, FICHIER_OCTETS, fin=True)
            lignes = lire_fichier(brut, gravite)
            if brut is None:
                note = "Aucune mise à jour de YDZ OS n'a encore été installée depuis l'interface."
        else:
            r = self.sys.run(commande(service, gravite), timeout=12)
            lignes = lire_json(r.out) if r.ok else []
            if r.rc == 124:
                note = "Le journal met trop de temps à répondre : réessaie dans un moment."
            elif not r.ok:
                note = "Le journal du système n'a pas pu être lu."
        lignes, coupe = borner(lignes)
        mono = self.sys.monotonic()
        if self._demarrages is None or mono - self._demarrages[0] >= DEMARRAGES_S:
            d = self.sys.run(CMD_DEMARRAGES, timeout=12)
            self._demarrages = (mono, lire_demarrages(d.out) if d.ok else [])
        return {"service": service, "gravite": gravite, "lignes": lignes, "coupe": coupe, "note": note,
                "demarrages": self._demarrages[1],
                "services": [{"id": k, "nom": v[0]} for k, v in SERVICES.items()],
                "gravites": [{"id": k, "nom": v[0]} for k, v in GRAVITES.items()], "lu": int(self.sys.now())}

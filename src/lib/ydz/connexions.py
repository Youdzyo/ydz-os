"""Journal des connexions (1.0.73) : qui a ouvert une session, d'où, avec quel genre d'appareil, et comment elle s'est finie.

Le journal d'activité (activite.py) dit ce qui a été FAIT ; celui-ci dit qui est ENTRÉ : ouvertures de session, codes refusés, fins de
session, créations, usages et retraits des jetons Siri, codes et sessions d'invité.

CE QUI N'Y EST JAMAIS : un code tapé (même faux), un jeton, une empreinte, l'en-tête complet du navigateur. Le genre d'appareil est pris
dans une liste fermée (appareil_de) : c'est une indication, un programme peut mentir sur son nom.

LIRE demande une session ouverte par le code (ou root), même sur l'écran de la tour ; EFFACER aussi, avec une confirmation (bons.py).

BORNES. 30 jours et 500 lignes. Les codes refusés, les essais bloqués et les usages d'un jeton sont comptés par tranche (« 12 fois »),
et écrits quand leur tranche est finie : un appareil qui insiste n'use pas la carte SD. Au repos, aucune écriture ; le ménage des lignes
trop vieilles réécrit le fichier une fois par jour au plus, et seulement s'il y a de quoi.
"""
import json
import threading
from collections import deque

from .auth import est_tailscale

FICHIER = "/var/lib/ydz/connexions.jsonl"
GARDER, AGE_MAX_S = 500, 30 * 86400
MARGE = 200
TRANCHE_S = {"echec": 600, "bloque": 600, "jeton_usage": 3600, "invite_echec": 600}      # comptés par tranche
CLES_MAX = 40                              # tranches ouvertes en même temps ; au-delà, « plusieurs adresses »
MENAGE_S = 86400
QUOI = ("ouverture", "echec", "bloque", "fin", "invite_cree", "invite_ouverture", "invite_echec", "invite_fin", "invite_revoque",
        "jeton_cree", "jeton_usage", "jeton_revoque", "efface")
RAISONS = ("inactivite", "cachee", "duree", "deconnexion", "partout", "code", "fermee", "place", "revoque", "expire")
APPAREILS = ("iPhone", "iPad", "Android", "Mac", "Windows", "Linux", "Raccourci Siri", "Écran de la tour", "Commande de la tour", "Autre")
OU = ("ecran", "local", "tailscale", "distance")


def appareil_de(ua):
    """Un genre d'appareil, d'après le nom que le navigateur se donne. Grossier, et dans une liste fermée."""
    ua = str(ua or "")[:300]
    for motif, nom in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Shortcuts", "Raccourci Siri"), ("BackgroundShortcutRunner", "Raccourci Siri"),
                       ("Macintosh", "Mac"), ("Windows", "Windows"), ("Linux", "Linux")):
        if motif in ua:
            return nom
    return "Autre"


def infos(ctx):
    """Appareil et provenance d'une requête (server._ctx), pour le journal."""
    ctx = ctx or {}
    if ctx.get("racine"):
        return {"appareil": "Commande de la tour", "ou": "ecran", "ip": None}
    if ctx.get("local"):
        return {"appareil": "Écran de la tour", "ou": "ecran", "ip": None}
    a = ctx.get("appareil")
    ip = str(ctx.get("client") or "")[:45]
    ou = "tailscale" if ctx.get("tailscale") or est_tailscale(ip) else "distance" if ctx.get("relais") else "local"
    return {"appareil": a if a in APPAREILS else "Autre", "ou": ou, "ip": ip if ip and ou != "distance" else None}


def entier(v, lo, hi):
    return type(v) is int and lo <= v <= hi


def ligne_propre(e):
    """Une ligne relue du disque, refaite champ par champ ; None si elle est abîmée."""
    if not isinstance(e, dict) or not entier(e.get("t"), 0, 2 ** 40) or e.get("quoi") not in QUOI:
        return None
    ip, nom = e.get("ip"), e.get("nom")
    return {"t": e["t"], "quoi": e["quoi"], "appareil": e.get("appareil") if e.get("appareil") in APPAREILS else "Autre",
            "ou": e.get("ou") if e.get("ou") in OU else "local",
            "ip": ip[:45] if isinstance(ip, str) and all(c in "0123456789abcdefABCDEF.: " for c in ip) else None,
            "nom": nom[:40] if isinstance(nom, str) else None, "n": e["n"] if entier(e.get("n"), 1, 10 ** 6) else 1,
            "raison": e.get("raison") if e.get("raison") in RAISONS else None}


class Connexions:
    def __init__(self, hub):
        self.hub, self.sys = hub, hub.sys
        self.lock = threading.RLock()
        self.lignes = deque(maxlen=GARDER)
        self.tranches = {}                 # clé -> {"e": ligne, "fin": monotone}
        self.n_fichier = 0
        self._menage = self.sys.monotonic()
        try:
            brut = self.sys.read(FICHIER, "", maxi=1024 * 1024) or ""
        except OSError:
            brut = ""
        for l in brut.splitlines()[-2 * GARDER:]:
            try:
                e = ligne_propre(json.loads(l))
            except (ValueError, RecursionError):
                e = None
            if e:
                self.lignes.append(e)
            self.n_fichier += 1

    # ------------------------------------------------------------------------------------- écrire
    def noter(self, quoi, i=None, raison=None, nom=None):
        """Une ligne. `i` : voir infos(). Comptée par tranche pour les genres de TRANCHE_S."""
        i = i or {}
        e = ligne_propre({"t": int(self.sys.now()), "quoi": quoi, "appareil": i.get("appareil"), "ou": i.get("ou"), "ip": i.get("ip"), "nom": nom, "n": 1, "raison": raison})
        if e is None:
            return
        with self.lock:
            if quoi not in TRANCHE_S:
                self.lignes.append(e)
                return self._ajouter([e])
            cle = (quoi, e["ou"], e["ip"], nom)
            if cle not in self.tranches and len(self.tranches) >= CLES_MAX:
                e.update(ip=None, appareil="Autre")
                cle = (quoi, e["ou"], "plusieurs", None)
            a = self.tranches.get(cle)
            if a is None:
                self.tranches[cle] = {"e": e, "fin": self.sys.monotonic() + TRANCHE_S[quoi]}
            else:
                a["e"]["n"] = min(10 ** 6, a["e"]["n"] + 1)

    def sur_session(self, quoi, i, raison=None):
        """Auth.sur_session."""
        self.noter(quoi, i, raison)

    def _ajouter(self, l):
        """(sous self.lock) Un ajout en fin de fichier, ou le fichier refait s'il est devenu trop long."""
        try:
            if self.n_fichier + len(l) > GARDER + MARGE:
                return self._refaire()
            self.sys.append(FICHIER, "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in l), mode=0o600)
            self.n_fichier += len(l)
        except Exception:                                    # noqa: BLE001 — un journal en panne ne ferme la porte à personne
            pass

    def _refaire(self):
        self.sys.write(FICHIER, "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in self.lignes), mode=0o600)
        self.n_fichier = len(self.lignes)

    def tick(self, force=False):
        """Boucle du hub, et arrêt du démon (force) : les tranches finies partent sur le disque. Ne lève jamais."""
        try:
            with self.lock:
                mono = self.sys.monotonic()
                finies = [k for k, a in self.tranches.items() if force or a["fin"] <= mono]
                if finies:
                    l = [self.tranches.pop(k)["e"] for k in finies]
                    self.lignes.extend(l)
                    self._ajouter(l)
                if mono - self._menage >= MENAGE_S:
                    self._menage = mono
                    self._vieilles()
        except Exception:                                    # noqa: BLE001
            pass

    def _vieilles(self):
        limite = self.sys.now() - AGE_MAX_S
        l = [e for e in self.lignes if e["t"] >= limite]
        if len(l) != len(self.lignes):
            self.lignes.clear()
            self.lignes.extend(l)
            self._refaire()

    # ------------------------------------------------------------------------------------- lire, effacer
    def journal(self):
        """Du plus récent au plus ancien ; 30 jours au plus, même si le ménage n'est pas encore passé."""
        limite = self.sys.now() - AGE_MAX_S
        with self.lock:
            l = list(self.lignes) + [dict(a["e"]) for a in self.tranches.values()]
        return [dict(e) for e in sorted(reversed(l), key=lambda e: -e["t"]) if e["t"] >= limite][:GARDER]

    def effacer(self, i=None):
        """Tout, sur le disque aussi ; il reste une ligne, qui dit quand il a été vidé et depuis quel appareil."""
        with self.lock:
            self.lignes.clear()
            self.tranches.clear()
            self._refaire()
        self.noter("efface", i)

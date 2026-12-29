"""Journal des connexions (1.0.73) : qui a ouvert une session, d'où, avec quel genre d'appareil, et comment elle s'est finie.

Le journal d'activité (activite.py) dit ce qui a été FAIT ; celui-ci dit qui est ENTRÉ : ouvertures de session, codes refusés, fins de
session, créations, usages et retraits des jetons Siri, codes et sessions d'invité.

CE QUI N'Y EST JAMAIS : un code tapé (même faux), un jeton, une empreinte, l'en-tête complet du navigateur. Le genre d'appareil est pris
dans une liste fermée (appareil_de) : c'est une indication, un programme peut mentir sur son nom.

LIRE demande une session ouverte par le code (ou root), même sur l'écran de la tour ; EFFACER aussi, avec une confirmation (bons.py).

REGROUPÉ PAR JOUR (A73-01). Même genre, même provenance, même jour : UNE ligne, avec un compteur et « de… à… ». Un invité qui entre 500 fois, un
appareil qui tape des codes toute la nuit : une ligne.

QUATRE CATÉGORIES, CHACUNE SES PLACES (CATEGORIES). Ce qu'un anonyme ou un invité peut provoquer ne chasse donc jamais une session ouverte sur la
tour, ni l'inverse. Dans une catégorie, au-delà de N lignes différentes par jour, la suite est comptée sur une ligne « plusieurs adresses » ; et
chaque catégorie a la place de 8 jours pleins : une ligne n'est jamais chassée avant 7 jours, quoi que fasse qui que ce soit. Seul « Effacer »,
sous code, vide le journal. Au-delà de 30 jours, une ligne disparaît.

ÉCRITURES. Une ligne nouvelle est écrite tout de suite ; ses compteurs, 10 minutes après, en une fois. Au repos, aucune écriture ; le ménage
des lignes trop vieilles réécrit le fichier une fois par jour au plus, et seulement s'il y a de quoi.
"""
import json
import threading
import time

from .auth import est_tailscale

FICHIER = "/var/lib/ydz/connexions.jsonl"
AGE_MAX_S, GARDE_J = 30 * 86400, 8
# catégorie -> (genres de lignes, lignes différentes par jour avant « plusieurs adresses »)
CATEGORIES = {"tour": (("ouverture", "fin", "invite_cree", "invite_revoque", "jeton_cree", "jeton_revoque", "efface"), 21), "echecs": (("echec", "bloque"), 15),
              "invites": (("invite_ouverture", "invite_fin", "invite_echec"), 14), "jetons": (("jeton_usage",), 7)}
PLACES = {c: GARDE_J * (n + len(q)) for c, (q, n) in CATEGORIES.items()}
CATEGORIE = {q: c for c, (l, _) in CATEGORIES.items() for q in l}
GARDER = sum(PLACES.values())              # 560
MARGE = 300                                # lignes du fichier en plus (compteurs mis à jour) avant de le refaire
COMPTE_S = 600                             # un compteur part sur le disque 10 minutes au plus tard après avoir bougé
MENAGE_S = 86400
QUOI = tuple(CATEGORIE)
RAISONS = ("inactivite", "cachee", "duree", "deconnexion", "partout", "code", "fermee", "place", "revoque", "expire")
APPAREILS = ("iPhone", "iPad", "Android", "Mac", "Windows", "Linux", "Raccourci Siri", "Écran de la tour", "Commande de la tour", "Autre")
PLUSIEURS = "::"                           # à la place de l'adresse : « plusieurs adresses »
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
    return {"t": e["t"], "depuis": e["depuis"] if entier(e.get("depuis"), 0, e["t"]) else e["t"], "quoi": e["quoi"], "appareil": e.get("appareil") if e.get("appareil") in APPAREILS else "Autre",
            "ou": e.get("ou") if e.get("ou") in OU else "local",
            "ip": ip[:45] if isinstance(ip, str) and all(c in "0123456789abcdefABCDEF.: " for c in ip) else None,
            "nom": nom[:40] if isinstance(nom, str) else None, "n": e["n"] if entier(e.get("n"), 1, 10 ** 6) else 1,
            "raison": e.get("raison") if e.get("raison") in RAISONS else None}


def cle_ligne(e):
    """Ce qui fait que deux lignes sont la même : le jour, le genre, d'où, qui."""
    return (time.strftime("%Y-%m-%d", time.localtime(e["depuis"])), e["quoi"], e["ou"], e["ip"], e["appareil"], e["nom"], e["raison"])


class Connexions:
    def __init__(self, hub):
        self.hub, self.sys = hub, hub.sys
        self.lock = threading.RLock()
        self.lignes = {}                   # clé -> ligne ; la plus ancienne d'abord
        self.sales = {}                    # clés dont le compteur a bougé -> instant (monotone) où l'écrire
        self.n_fichier = 0
        self._menage = self.sys.monotonic()
        try:
            brut = self.sys.read(FICHIER, "", maxi=1024 * 1024) or ""
        except OSError:
            brut = ""
        for l in brut.splitlines()[-2 * (GARDER + MARGE):]:
            try:
                e = ligne_propre(json.loads(l))
            except (ValueError, RecursionError):
                e = None
            if e:
                self.lignes[cle_ligne(e)] = e                # une ligne réécrite (compteur) remplace la précédente
            self.n_fichier += 1
        self._places()

    def _places(self):
        """(sous self.lock) Chaque catégorie garde ses lignes les plus récentes, dans ses places à elle."""
        for c, maxi in PLACES.items():
            l = [k for k, e in self.lignes.items() if CATEGORIE[e["quoi"]] == c]
            for k in sorted(l, key=lambda k: self.lignes[k]["t"])[:max(0, len(l) - maxi)]:
                del self.lignes[k]
                self.sales.pop(k, None)

    # ------------------------------------------------------------------------------------- écrire
    def noter(self, quoi, i=None, raison=None, nom=None):
        """Une ligne, ou un de plus au compteur de celle du jour. `i` : voir infos()."""
        i, now = i or {}, int(self.sys.now())
        e = ligne_propre({"t": now, "quoi": quoi, "appareil": i.get("appareil"), "ou": i.get("ou"), "ip": i.get("ip"), "nom": nom, "n": 1, "raison": raison})
        if e is None:
            return
        with self.lock:
            k = cle_ligne(e)
            if k not in self.lignes:
                c = CATEGORIE[quoi]
                if sum(x[0] == k[0] and CATEGORIE[x[1]] == c and x[3] != PLUSIEURS for x in self.lignes) >= CATEGORIES[c][1]:
                    e.update(ip=PLUSIEURS, appareil="Autre", ou="local", nom=None, raison=None)
                    k = cle_ligne(e)
            a = self.lignes.get(k)
            if a is None:
                self.lignes[k] = e
                self._places()
                return self._ajouter([e])
            a["n"], a["t"] = min(10 ** 6, a["n"] + 1), max(a["t"], now)
            self.sales.setdefault(k, self.sys.monotonic() + COMPTE_S)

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
        self.sys.write(FICHIER, "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in self.lignes.values()), mode=0o600)
        self.n_fichier = len(self.lignes)
        self.sales.clear()

    def tick(self, force=False):
        """Boucle du hub, et arrêt du démon (force) : les compteurs qui ont bougé partent sur le disque, ensemble. Ne lève jamais."""
        try:
            with self.lock:
                mono = self.sys.monotonic()
                if self.sales and (force or min(self.sales.values()) <= mono):
                    l = [self.lignes[k] for k in self.sales if k in self.lignes]
                    self.sales.clear()
                    self._ajouter(l)
                if mono - self._menage >= MENAGE_S:
                    self._menage = mono
                    self._vieilles()
        except Exception:                                    # noqa: BLE001
            pass

    def _vieilles(self):
        limite = self.sys.now() - AGE_MAX_S
        vieilles = [k for k, e in self.lignes.items() if e["t"] < limite]
        for k in vieilles:
            del self.lignes[k]
            self.sales.pop(k, None)
        if vieilles:
            self._refaire()

    # ------------------------------------------------------------------------------------- lire, effacer
    def journal(self):
        """Du plus récent au plus ancien ; 30 jours au plus, même si le ménage n'est pas encore passé."""
        limite = self.sys.now() - AGE_MAX_S
        with self.lock:
            l = [dict(e, ip=None if e["ip"] == PLUSIEURS else e["ip"], plusieurs=e["ip"] == PLUSIEURS) for e in reversed(self.lignes.values())]
        return [e for e in sorted(l, key=lambda e: -e["t"]) if e["t"] >= limite]

    def effacer(self, i=None):
        """Tout, sur le disque aussi ; il reste une ligne, qui dit quand il a été vidé et depuis quel appareil."""
        with self.lock:
            self.lignes.clear()
            self._refaire()
        self.noter("efface", i)

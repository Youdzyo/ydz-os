"""Journal des alertes (1.0.64) : les alertes passées, filtrables (type, gravité, période, texte), page par page.

Ce qui existait déjà ne suffisait pas : la liste « récentes » des notifications n'en garde que 15 (en mémoire), et le
journal d'activité (2000 lignes, mêlées aux actions) montre des adresses IP : sa route est de niveau « action ». Ici,
seulement les alertes, sans IP (des libellés fixes ou déjà nettoyés), donc une route de niveau « lecture ».

Une entrée : {"t": epoch (vraie heure de l'alerte), "type": id de notifs.TYPES (ou « autre »), "niveau": crit | warn |
info | ok, "texte": libellé nettoyé, "mode": « cinema » | « travail » si l'alerte a été mise en attente par ce mode}.
Le texte passe par activite.nettoyer (adresses web et jetons retirés, une ligne, 200 caractères) puis perd tout
caractère de contrôle ou invisible (horloge.RE_SALE : retours à la ligne, direction du texte…). Le « texte_envoi » (un
nom de rappel, par exemple) n'y entre JAMAIS. L'interface échappe encore le texte à l'affichage.

Bornes et carte SD :
  - 500 entrées et 90 jours au plus (la plus vieille part la première) ;
  - fichier à part (FICHIER, une ligne JSON par alerte) : jamais l'état entier réécrit pour une alerte ;
  - écritures GROUPÉES : les nouvelles lignes attendent en mémoire et sont ajoutées en fin de fichier au plus une fois
    par minute (et à l'arrêt propre du démon) ; un démon tué perd au plus la dernière minute ;
  - rotation ATOMIQUE (fichier temporaire + renommage, sys.write) quand le fichier dépasse 600 lignes, quand une entrée
    a plus de 90 jours (vérifié une fois par jour au plus), ou quand le fichier relu au démarrage était abîmé ;
  - fichier illisible, énorme ou hostile au démarrage : chaque ligne est revérifiée champ par champ, ce qui ne passe pas
    est oublié ; s'il ne reste rien, le journal repart vide ; le démon ne tombe jamais pour ça.

Lecture (GET /api/alertes, niveau « lecture ») : filtrage côté serveur, borné (limite 1 à 100, décalage 0 à 500),
listes fermées pour le type, la gravité et la période ; la recherche est une simple sous-chaîne (sans accents ni
majuscules, 60 caractères au plus), jamais une expression régulière venue du client.
"""
import json
import threading
import time
import unicodedata
from collections import deque

from .activite import nettoyer
from .horloge import RE_SALE

FICHIER = "/var/log/ydz/alertes.jsonl"
GARDER = 500
MARGE = 100                       # rotation quand le fichier dépasse GARDER + MARGE lignes
AGE_MAX_S = 90 * 86400
ECRITURE_S = 60                   # au plus un ajout au fichier par minute
MENAGE_S = 86400                  # vérification de l'âge des entrées : une fois par jour au plus
LU_MAX = 2 * 1024 * 1024          # au-delà, le fichier relu est jugé hostile : journal repris vide
TEXTE_MAX = 200
RECHERCHE_MAX = 60
LIMITE = (1, 100, 25)             # (min, max, défaut)
DECALAGE_MAX = GARDER
NIVEAUX = ("crit", "warn", "info", "ok")
GRAVITES = ("tout", "crit", "warn", "info")          # « info » regroupe info et ok (retour à la normale)
PERIODES = {"tout": None, "jour": "jour", "7j": 7 * 86400, "30j": 30 * 86400}
MODES = ("cinema", "travail")


def _types():
    from .notifs import IDS_TYPES
    return IDS_TYPES


def nettoyer_texte(t):
    """Le libellé d'une alerte, rendu sûr à garder : nettoyage existant des alertes, puis ni contrôle ni invisible."""
    t = nettoyer(t, TEXTE_MAX * 2)
    t = RE_SALE.sub("", t)
    return " ".join(t.split())[:TEXTE_MAX]


def _plier(t):
    """Pour chercher : sans accents ni majuscules (« temperature » trouve « Température »)."""
    t = unicodedata.normalize("NFKD", str(t or "")).casefold()
    return "".join(c for c in t if not unicodedata.combining(c))


def entree_propre(e, now, types):
    """Une entrée relue (fichier) ou reçue : chaque champ revérifié ; None si elle ne passe pas."""
    if not isinstance(e, dict):
        return None
    t, ty, niv, tx, mode = e.get("t"), e.get("type"), e.get("niveau"), e.get("texte"), e.get("mode")
    if type(t) is not int or not (now - AGE_MAX_S <= t <= now + 86400):
        return None
    if not isinstance(ty, str) or niv not in NIVEAUX or not isinstance(tx, str):
        return None
    if ty not in types:
        ty = "autre"
    tx = nettoyer_texte(tx)
    if not tx:
        return None
    out = {"t": t, "type": ty, "niveau": niv, "texte": tx}
    if mode in MODES:
        out["mode"] = mode
    return out


class JournalAlertes:
    def __init__(self, sys, chemin=FICHIER, modes=None, notifs=None):
        self.sys, self.chemin = sys, chemin
        self.modes = modes                 # fonction -> Modes (ou None)
        self.notifs = notifs               # fonction -> Notifications (ou None)
        self.lock = threading.Lock()
        self.lignes = deque(maxlen=GARDER)
        self.attente = deque(maxlen=GARDER)   # lignes pas encore ajoutées au fichier
        self.n_fichier = 0
        self.refaire = False               # le fichier doit être réécrit (abîmé, trop vieux)
        self.ecrit_a = self.sys.monotonic()   # premier ajout au plus tôt une minute après le démarrage
        self.menage_a = None
        self.ecritures = 0                 # (essais) ajouts + réécritures
        self._charger()

    # --- relecture --------------------------------------------------------------------------------
    def _charger(self):
        try:
            brut = self.sys.read(self.chemin, "") or ""
        except Exception:
            brut = ""
        if not isinstance(brut, str):
            brut, self.refaire = "", True
        if len(brut) > LU_MAX:
            brut, self.refaire = "", True          # énorme : jamais relu, repris vide
        now = int(self.sys.now())
        types = set(_types())
        vues = []
        lignes = brut.splitlines()
        for l in lignes:
            try:
                e = json.loads(l)
            except (ValueError, RecursionError):
                self.refaire = True
                continue
            p = entree_propre(e, now, types)
            if p is None or p != e:
                self.refaire = True                # abîmée, trop vieille ou pas exactement propre : on réécrira
            if p is not None:
                vues.append(p)
        vues.sort(key=lambda x: x["t"])
        self.lignes.extend(vues[-GARDER:])
        self.n_fichier = len(lignes)

    # --- écriture ---------------------------------------------------------------------------------
    def relayer(self, a):
        """Relais de Hub.alerte (après celui des notifications). Jamais le test, jamais le « texte_envoi »."""
        if not isinstance(a, dict) or a.get("type") == "test":
            return None
        now = int(self.sys.now())
        t = a.get("heure") if type(a.get("heure")) is int else now
        e = {"t": t, "type": a.get("type"), "niveau": a.get("niveau") if a.get("niveau") in NIVEAUX else "info",
             "texte": a.get("texte") if isinstance(a.get("texte"), str) else ""}
        mode = self._retenue(a)
        if mode:
            e["mode"] = mode
        p = entree_propre(e, now, set(_types()))
        if p is None:
            return None
        with self.lock:
            self.lignes.append(p)
            self.attente.append(p)
        return None

    def _retenue(self, a):
        """Le mode (Cinéma, Travail) qui met cette alerte en attente, s'il y en a un et si elle partait vraiment
        (un canal réglé, son type coché). Lecture seule : rien n'est changé."""
        try:
            m = self.modes() if self.modes else None
            n = self.notifs() if self.notifs else None
            if m is None or n is None:
                return None
            r = n.reglages()
            if not n._canaux(r) or not r["types"].get(a.get("type")):
                return None
            e = m.retiendrait(a)
            return e["id"] if e and e.get("id") in MODES else None
        except Exception:
            return None

    def tick(self, force=False):
        """Boucle du hub : au plus un ajout au fichier par minute ; ménage de l'âge une fois par jour."""
        mono = self.sys.monotonic()
        with self.lock:
            if self.menage_a is None or mono - self.menage_a >= MENAGE_S:
                self.menage_a = mono
                limite = int(self.sys.now()) - AGE_MAX_S
                if self.lignes and min(e["t"] for e in self.lignes) < limite:
                    garde = [e for e in self.lignes if e["t"] >= limite]
                    self.lignes.clear()
                    self.lignes.extend(garde)
                    self.refaire = True
            if not self.attente and not self.refaire:
                return False
            if not force and mono - self.ecrit_a < ECRITURE_S:
                return False
            self.ecrit_a = mono
            nouvelles, self.attente = list(self.attente), deque(maxlen=GARDER)
            try:
                if self.refaire or self.n_fichier + len(nouvelles) > GARDER + MARGE:
                    self._reecrire()
                else:
                    self.sys.append(self.chemin, "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":"))
                                                         + "\n" for e in nouvelles), mode=0o640)
                    self.n_fichier += len(nouvelles)
                self.ecritures += 1
            except Exception:
                self.refaire = True                # les lignes restent en mémoire : la prochaine fois, tout est réécrit
                return False                       # un journal en panne ne bloque jamais le démon
            return True

    def _reecrire(self):
        """(sous self.lock) Rotation atomique : le fichier ne garde que les entrées en mémoire (500, 90 jours)."""
        corps = "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in self.lignes)
        self.sys.write(self.chemin, corps, mode=0o640)
        self.n_fichier = len(self.lignes)
        self.refaire = False

    def sauver(self):
        """Arrêt propre du démon : ce qui attend part sur le disque."""
        return self.tick(force=True)

    # --- lecture ----------------------------------------------------------------------------------
    def liste(self, q=None):
        """GET /api/alertes. `q` : paramètres de la requête (chaînes). Tout est borné, tout est en liste fermée."""
        q = q if isinstance(q, dict) else {}
        types = _types()
        ty = q.get("type") if q.get("type") in types or q.get("type") == "autre" else "tout"
        grav = q.get("gravite") if q.get("gravite") in GRAVITES else "tout"
        per = q.get("periode") if q.get("periode") in PERIODES else "30j"
        cherche = q.get("q") if isinstance(q.get("q"), str) else ""
        cherche = _plier(RE_SALE.sub("", cherche)).strip()[:RECHERCHE_MAX]
        limite = _borne(q.get("limite"), *LIMITE)
        decalage = _borne(q.get("decalage"), 0, DECALAGE_MAX, 0)
        now = self.sys.now()
        depuis = now - AGE_MAX_S
        if per == "jour":
            lt = time.localtime(now)
            depuis = max(depuis, time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)))
        elif PERIODES[per]:
            depuis = max(depuis, now - PERIODES[per])
        with self.lock:
            l = sorted(self.lignes, key=lambda e: e["t"])      # stable : l'ordre d'arrivée départage (horloge qui recule)
        out = []
        for e in reversed(l):
            if e["t"] < depuis:
                continue
            if ty != "tout" and e["type"] != ty:
                continue
            if grav != "tout" and not (e["niveau"] == grav or (grav == "info" and e["niveau"] == "ok")):
                continue
            if cherche and cherche not in _plier(e["texte"]):
                continue
            out.append(e)
        from .notifs import TYPES
        return {"entrees": [dict(e) for e in out[decalage:decalage + limite]], "total": len(out),
                "limite": limite, "decalage": decalage,
                "filtres": {"type": ty, "gravite": grav, "periode": per, "q": cherche},
                "types": [{"id": t[0], "nom": t[1]} for t in TYPES],
                "garde": {"entrees": GARDER, "jours": AGE_MAX_S // 86400}}


def _borne(v, lo, hi, defaut):
    if isinstance(v, str) and v.isdigit() and len(v) <= 6:
        return max(lo, min(hi, int(v)))
    return defaut

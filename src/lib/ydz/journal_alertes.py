"""Journal des alertes (1.0.64) : les alertes passées, filtrables (type, gravité, période, texte), page par page.

Ce qui existait déjà ne suffisait pas : la liste « récentes » des notifications n'en garde que 15 (en mémoire), et le
journal d'activité (2000 lignes, mêlées aux actions) montre des adresses IP : sa route est de niveau « action ». Ici,
seulement les alertes, dans une route de niveau « lecture ».

Une entrée : {"t": epoch (vraie heure de l'alerte), "type": id de notifs.TYPES (ou « autre »), "niveau": crit | warn |
info | ok, "texte": libellé nettoyé, "mode": « cinema » | « travail » si l'alerte a été mise en attente par ce mode}.

Ce qui est gardé, exactement (A64-09) : le texte de l'alerte tel qu'il s'affiche dans l'interface, 90 jours au plus. Il
peut donc contenir un nom d'app, le nom d'un Pi (ou son ancien nom d'hôte), le nom d'un disque (une clé USB, par exemple),
le pseudo d'un joueur Minecraft, un message d'erreur d'une mise à jour ou d'une app.
Ce qui n'y est PAS :
  - le « texte_envoi » (nom d'un rappel, d'un minuteur, nom et adresse d'un appareil, réponse des agents) ;
  - le titre d'un rendez-vous de l'agenda : libellé fixe « Rendez-vous bientôt » ;
  - la ligne brute de smbclient ou d'openssl : « Sauvegarde ratée » suivi d'une phrase fixe de sauvegarde.py ou du code
    NT_STATUS s'il est reconnu, sinon rien. La ligne brute reste dans le journal d'activité ;
  - les adresses web et les jetons (activite.nettoyer), les adresses IPv4 et MAC (masquées), tout caractère de contrôle
    ou invisible (horloge.RE_SALE : retours à la ligne, direction du texte…), les demi-codes UTF-16 isolés (A64-03).
Le texte est coupé à 200 caractères. L'interface l'échappe encore à l'affichage.

Bornes et carte SD :
  - 500 entrées et 90 jours au plus (la plus vieille part la première) ;
  - fichier à part (FICHIER, une ligne JSON par alerte) : jamais l'état entier réécrit pour une alerte ;
  - écritures GROUPÉES : les nouvelles lignes attendent en mémoire et sont ajoutées en fin de fichier au plus une fois
    par minute (et à l'arrêt propre du démon) ; un démon tué perd au plus la dernière minute. Après un échec (disque
    plein…), l'attente double à chaque fois, jusqu'à une heure ;
  - l'accès au disque se fait HORS du verrou des alertes (A64-10) : Hub.alerte n'attend jamais la carte SD ;
  - rotation ATOMIQUE (fichier temporaire + renommage, sys.write) quand le fichier dépasse 1000 lignes, quand une entrée
    a plus de 90 jours (vérifié une fois par jour), ou quand le fichier relu au démarrage était abîmé ;
  - relecture bornée (2 Mo, fichier ordinaire seulement, jamais à travers un lien : A64-11). Fichier illisible, énorme ou
    hostile : chaque ligne est revérifiée champ par champ, ce qui ne passe pas est oublié ; s'il ne reste rien, le
    journal repart vide ; le démon ne tombe jamais pour ça.

Horloge fausse (A64-02 : un Pi sans pile démarre avant que l'heure soit réglée) :
  - à la relecture, une entrée n'est JAMAIS rejetée sur sa date : seule sa forme compte ;
  - heure d'avant 2024 : rien n'est jeté, rien n'est réécrit (les nouvelles alertes sont seulement ajoutées), sauf si le
    fichier atteint 2000 lignes ;
  - ménage de l'âge : une heure après le démarrage au plus tôt, et seulement si l'horloge n'est pas en retard de plus d'un
    jour sur l'alerte la plus récente ; jamais s'il ne devait rien rester (les vieilles entrées ne sont plus montrées ;
    elles partent quand une alerte récente arrive).

Lecture (GET /api/alertes, niveau « lecture ») : filtrage côté serveur, borné (limite 1 à 100, décalage 0 à 500),
listes fermées pour le type, la gravité et la période ; la recherche est une simple sous-chaîne (sans accents ni
majuscules, 60 caractères au plus), jamais une expression régulière venue du client.
"""
import errno
import json
import re
import threading
import time
import unicodedata
from collections import deque

from .activite import nettoyer
from .horloge import RE_SALE

FICHIER = "/var/log/ydz/alertes.jsonl"
GARDER = 500
MARGE = 500                       # rotation quand le fichier dépasse GARDER + MARGE lignes (A64-10 : 1000)
LIGNES_MAX = 2 * (GARDER + MARGE)  # plafond quand l'horloge n'est pas réglée ; au plus relues au démarrage
LIGNE_MAX = 4096                  # une ligne valide tient largement dedans (texte de 200 caractères)
AGE_MAX_S = 90 * 86400
ECRITURE_S = 60                   # au plus un ajout au fichier par minute
ECHEC_MAX_S = 3600                # attente au plus après des échecs d'écriture répétés
MENAGE_S = 86400                  # vérification de l'âge des entrées : une fois par jour au plus
MENAGE_DEBUT_S = 3600             # la première, une heure après le démarrage (l'heure a eu le temps d'être réglée)
HORLOGE_MIN = 1704067200          # 1er janvier 2024 : avant, l'horloge n'est pas réglée
T_MAX = 253402300799              # 31 décembre 9999 : au-delà, ce n'est pas une date
LU_MAX = 2 * 1024 * 1024          # au-delà, le fichier relu est jugé hostile : journal repris vide
TEXTE_MAX = 200
RECHERCHE_MAX = 60
LIMITE = (1, 100, 25)             # (min, max, défaut)
DECALAGE_MAX = GARDER
NIVEAUX = ("crit", "warn", "info", "ok")
GRAVITES = ("tout", "crit", "warn", "info")          # « info » regroupe info et ok (retour à la normale)
PERIODES = {"tout": None, "jour": "jour", "7j": 7 * 86400, "30j": 30 * 86400}
MODES = ("cinema", "travail")
RE_IPV4 = re.compile(r"(?<![0-9])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9])")
RE_MAC = re.compile(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f])")
RE_NT = re.compile(r"(?<![A-Za-z0-9_-])NT_STATUS_[A-Z_]{1,60}(?![A-Za-z0-9_-])")
MARQUE = "\ue000"                 # tient la place d'un code NT_STATUS pendant le nettoyage (caractère d'usage privé)
# les réponses du PC que sauvegarde.erreur_smb traduit par une phrase FIXE (sans rien recopier)
MOTIFS_SMB = ("NT_STATUS_LOGON_FAILURE", "NT_STATUS_ACCOUNT_DISABLED", "NT_STATUS_PASSWORD_EXPIRED",
              "NT_STATUS_BAD_NETWORK_NAME", "NT_STATUS_ACCESS_DENIED", "NT_STATUS_DISK_FULL", "NT_STATUS_QUOTA_EXCEEDED",
              "NT_STATUS_ALLOTTED_SPACE_EXCEEDED", "NT_STATUS_IO_TIMEOUT", "NT_STATUS_CONNECTION_REFUSED",
              "NT_STATUS_HOST_UNREACHABLE", "NT_STATUS_UNSUCCESSFUL")


# …et ses autres phrases fixes (si l'une change là-bas, il ne reste ici que « Sauvegarde ratée »)
PHRASES_SAUVEGARDE = (
    "L'adresse du PC répond avec une autre carte réseau que prévu : sauvegarde annulée (usurpation d'adresse ?).",
    "openssl n'est pas installé : impossible de chiffrer la sauvegarde (sudo apt install openssl).")


def _types():
    from .notifs import IDS_TYPES
    return IDS_TYPES


def nettoyer_texte(t):
    """Le libellé d'une alerte, rendu sûr à garder : nettoyage existant des alertes, ni contrôle ni invisible, ni
    demi-code UTF-16 isolé (il ferait échouer l'écriture en UTF-8), ni adresse IPv4 ou MAC. Un code NT_STATUS (réponse
    du PC, liste publique de Microsoft) est long comme un jeton : il est mis de côté pendant le nettoyage."""
    codes = []
    t = RE_NT.sub(lambda m: (codes.append(m.group(0)), MARQUE)[1], str(t or "").replace(MARQUE, ""))
    t = nettoyer(t, TEXTE_MAX * 2)
    if codes:
        suite = iter(codes)
        t = re.sub(MARQUE, lambda m: next(suite, ""), t)
    t = t.encode("utf-8", "ignore").decode("utf-8")
    t = RE_SALE.sub("", t)
    t = RE_IPV4.sub("[adresse IP]", RE_MAC.sub("[adresse MAC]", t))
    return " ".join(t.split())[:TEXTE_MAX].rstrip()


def libelle(type_, texte):
    """A64-09 : le texte à garder. Rendez-vous de l'agenda et erreurs brutes de sauvegarde : libellé fixe."""
    if type_ == "agenda":
        return "Rendez-vous bientôt"
    if type_ == "sauvegarde":
        for debut in ("Vérification de la sauvegarde ratée", "Sauvegarde ratée"):
            if texte.startswith(debut):
                raison = texte[len(debut):].lstrip(" :")
                if raison in _raisons_fixes():
                    return "%s : %s" % (debut, raison)
                code = RE_NT.search(raison)
                return "%s (%s)" % (debut, code.group(0)) if code else debut
    return texte


def _raisons_fixes():
    """Les phrases fixes de sauvegarde.py (jamais un texte venu du PC, de smbclient ou d'openssl)."""
    from . import sauvegarde
    return {sauvegarde.erreur_smb(m) for m in MOTIFS_SMB} | set(sauvegarde.RAISONS.values()) | set(PHRASES_SAUVEGARDE)


def _plier(t):
    """Pour chercher : sans accents ni majuscules (« temperature » trouve « Température »)."""
    t = unicodedata.normalize("NFKD", str(t or "")).casefold()
    return "".join(c for c in t if not unicodedata.combining(c))


def entree_propre(e, types):
    """Une entrée relue (fichier) ou reçue : chaque champ revérifié ; None si elle ne passe pas. A64-02 : la date n'est
    jugée que sur sa forme (l'horloge du moment peut être fausse) ; l'âge est l'affaire du ménage et de la lecture."""
    if not isinstance(e, dict):
        return None
    t, ty, niv, tx, mode = e.get("t"), e.get("type"), e.get("niveau"), e.get("texte"), e.get("mode")
    if type(t) is not int or not 0 <= t <= T_MAX:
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
    if e.get("m") == 1:                    # 1.0.71 : partira avec « Effacer » (core.avec_marque)
        out["m"] = 1
    return out


def _corps(entrees):
    """Les lignes JSON à écrire, une par une : une entrée qui ne passe pas est écartée, jamais les autres (A64-03).
    Rend (texte, nombre de lignes)."""
    lignes = []
    for e in entrees:
        try:
            l = json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n"
            l.encode("utf-8")
        except (ValueError, TypeError, RecursionError):   # UnicodeEncodeError est une ValueError
            continue
        lignes.append(l)
    return "".join(lignes), len(lignes)


class JournalAlertes:
    def __init__(self, sys, chemin=FICHIER, modes=None, notifs=None):
        self.sys, self.chemin = sys, chemin
        self.modes = modes                 # fonction -> Modes (ou None)
        self.notifs = notifs               # fonction -> Notifications (ou None)
        self.lock = threading.Lock()       # la mémoire seulement : jamais tenu pendant un accès au disque
        self.disque = threading.Lock()     # une seule écriture à la fois (pris AVANT self.lock, jamais après)
        self.lignes = deque(maxlen=GARDER)
        self.attente = deque(maxlen=GARDER)   # lignes pas encore ajoutées au fichier
        self.n_fichier = 0
        self.refaire = False               # le fichier doit être réécrit (abîmé, trop vieux)
        self.coupee = False                # le dernier ajout a échoué : la fin du fichier est peut-être une ligne coupée
        self.delai = ECRITURE_S            # attente avant la prochaine écriture (doublée après un échec)
        mono = self.sys.monotonic()
        self.ecrit_a = mono                # premier ajout au plus tôt une minute après le démarrage
        self.menage_a = mono - MENAGE_S + MENAGE_DEBUT_S
        self.ecritures = 0                 # (essais) ajouts + réécritures
        self._charger()

    # --- relecture --------------------------------------------------------------------------------
    def _charger(self):
        try:
            brut = self.sys.read(self.chemin, "", maxi=LU_MAX) or ""
        except OSError as ex:
            # lien, tube, dossier ou fichier énorme à la place du journal : il sera remplacé. Autre panne de lecture
            # (carte SD) : on n'y touche pas, les nouvelles alertes seront seulement ajoutées
            brut, self.refaire = "", ex.errno in (errno.ELOOP, errno.EINVAL, errno.EFBIG)
        except Exception:
            brut = ""
        if not isinstance(brut, str) or len(brut) > LU_MAX:
            brut, self.refaire = "", True          # énorme : jamais relu, repris vide
        types = set(_types())
        vues = []
        lignes = brut.split("\n")
        if lignes and not lignes[-1]:
            lignes.pop()
        elif lignes:
            self.refaire = self.coupee = True      # dernière ligne coupée (courant perdu pendant un ajout)
        self.n_fichier = len(lignes)
        if len(lignes) > LIGNES_MAX + GARDER:
            lignes, self.refaire = lignes[-LIGNES_MAX:], True     # jamais écrit par le démon : temps de démarrage borné
        for l in lignes:
            if len(l) > LIGNE_MAX:
                self.refaire = True
                continue
            try:
                e = json.loads(l)
            except (ValueError, RecursionError):
                self.refaire = True
                continue
            p = entree_propre(e, types)
            if p is None or p != e:
                self.refaire = True                # abîmée ou pas exactement propre : on réécrira
            if p is not None:
                vues.append(p)
        vues.sort(key=lambda x: x["t"])
        self.lignes.extend(vues[-GARDER:])

    def oublier(self, avant=None):
        """1.0.71 (B71-01) : les alertes marquées, toutes ou celles d'avant l'instant `avant` ; le fichier est réécrit tout de suite."""
        with self.lock:
            garde = [e for e in self.lignes if not e.get("m") or avant is not None and e["t"] >= avant]
            if len(garde) == len(self.lignes):
                return
            self.lignes.clear()
            self.lignes.extend(garde)
            self.attente = deque((e for e in self.attente if not e.get("m") or avant is not None and e["t"] >= avant), maxlen=GARDER)
            self.refaire = True
        self.tick(force=True)

    # --- écriture ---------------------------------------------------------------------------------
    def relayer(self, a):
        """Relais de Hub.alerte (après celui des notifications). Jamais le test, jamais le « texte_envoi ». Mémoire
        seulement : n'attend jamais le disque."""
        if not isinstance(a, dict) or a.get("type") == "test":
            return None
        t = a.get("heure") if type(a.get("heure")) is int else int(self.sys.now())
        texte = a.get("texte") if isinstance(a.get("texte"), str) else ""
        e = {"t": t, "type": a.get("type"), "niveau": a.get("niveau") if a.get("niveau") in NIVEAUX else "info",
             "texte": libelle(a.get("type"), texte)}
        mode = self._retenue(a)
        if mode:
            e["mode"] = mode
        if a.get("m"):
            e["m"] = 1
        p = entree_propre(e, set(_types()))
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

    def _menage(self, mono, now):
        """(sous self.lock) Les entrées de plus de 90 jours, une fois par jour, si l'horloge est plausible (A64-02)."""
        if mono - self.menage_a < MENAGE_S:
            return
        if now < HORLOGE_MIN or (self.lignes and now < max(e["t"] for e in self.lignes) - 86400):
            self.menage_a = mono - MENAGE_S + MENAGE_DEBUT_S      # horloge en retard : on revoit ça dans une heure
            return
        self.menage_a = mono
        garde = [e for e in self.lignes if e["t"] >= now - AGE_MAX_S]
        if garde and len(garde) < len(self.lignes):               # jamais tout vider : l'horloge est peut-être en avance
            self.lignes.clear()
            self.lignes.extend(garde)
            self.refaire = True

    def tick(self, force=False):
        """Boucle du hub : au plus une écriture par minute ; ménage de l'âge une fois par jour. A64-10 : ce qu'il faut
        écrire est copié sous le verrou, puis écrit hors du verrou."""
        if not self.disque.acquire(blocking=force):
            return False                           # une écriture est déjà en cours (carte SD lente)
        try:
            return self._ecrire(force)
        finally:
            self.disque.release()

    def _ecrire(self, force):
        """(sous self.disque)"""
        mono, now = self.sys.monotonic(), int(self.sys.now())
        with self.lock:
            self._menage(mono, now)
            if not self.attente and not self.refaire:
                return False
            if not force and mono - self.ecrit_a < self.delai:
                return False
            nouvelles = list(self.attente)
            total = self.n_fichier + len(nouvelles)
            if now < HORLOGE_MIN:                  # horloge pas réglée : ajouter, ne pas réécrire
                reecrire = total > LIGNES_MAX
                if not reecrire and not nouvelles:
                    return False
            else:
                reecrire = self.refaire or total > GARDER + MARGE
            self.ecrit_a = mono
            entrees = list(self.lignes) if reecrire else nouvelles
            self.attente.clear()                   # ce qui arrive pendant l'écriture attendra la suivante
        try:
            corps, n = _corps(entrees)
            if reecrire:
                if n or not entrees:               # jamais un fichier vide si des entrées étaient là
                    self.sys.write(self.chemin, corps, mode=0o640)
            elif n:
                self.sys.append(self.chemin, ("\n" if self.coupee else "") + corps, mode=0o640)
        except Exception:                          # un journal en panne ne bloque jamais le démon
            with self.lock:
                self.refaire = True                # les lignes restent en mémoire : la prochaine fois, tout est réécrit
                self.coupee = self.coupee or not reecrire
                self.attente = deque(nouvelles + list(self.attente), maxlen=GARDER)
                self.delai = min(ECHEC_MAX_S, self.delai * 2)
            return False
        with self.lock:
            self.n_fichier = n if reecrire else self.n_fichier + n + (1 if self.coupee else 0)
            if reecrire:
                self.refaire = False
            self.coupee = False
            self.delai = ECRITURE_S
            self.ecritures += 1
        return True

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
        # une alerte datée du futur vient d'une horloge fausse, corrigée depuis : gardée, pas montrée en tête de liste
        jusqua = now + 86400 if now >= HORLOGE_MIN else T_MAX
        if per == "jour":
            lt = time.localtime(now)
            depuis = max(depuis, time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)))
        elif PERIODES[per]:
            depuis = max(depuis, now - PERIODES[per])
        with self.lock:
            l = sorted(self.lignes, key=lambda e: e["t"])      # stable : l'ordre d'arrivée départage (horloge qui recule)
        out = []
        for e in reversed(l):
            if not depuis <= e["t"] <= jusqua:
                continue
            if ty != "tout" and e["type"] != ty:
                continue
            if grav != "tout" and not (e["niveau"] == grav or (grav == "info" and e["niveau"] == "ok")):
                continue
            if cherche and cherche not in _plier(e["texte"]):
                continue
            out.append(e)
        from .notifs import TYPES
        return {"entrees": [{k: v for k, v in e.items() if k != "m"} for e in out[decalage:decalage + limite]], "total": len(out),
                "limite": limite, "decalage": decalage,
                "filtres": {"type": ty, "gravite": grav, "periode": per, "q": cherche},
                "types": [{"id": t[0], "nom": t[1]} for t in TYPES],
                "garde": {"entrees": GARDER, "jours": AGE_MAX_S // 86400}}


def _borne(v, lo, hi, defaut):
    if isinstance(v, str) and v.isascii() and v.isdigit() and len(v) <= 6:   # A64-07 : « ² » est un isdigit
        return max(lo, min(hi, int(v)))
    return defaut

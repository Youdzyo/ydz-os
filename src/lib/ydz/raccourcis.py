"""Raccourcis Siri et « Parler à la tour » (1.0.61).

À ne pas confondre avec ui/js/raccourcis.js (raccourcis CLAVIER de l'interface).

L'app Raccourcis de l'iPhone (action « Obtenir le contenu de l'URL ») et Siri déclenchent quelques actions de la tour SANS
le code PIN, chacune avec un JETON propre au raccourci :

    POST /api/raccourci/<action>        Authorization: Bearer <jeton>        corps JSON (2 Ko au plus)
    -> {"ok": true, "texte": "Mode Cinéma activé pour 3 heures."}           (text/plain si Accept: text/plain)

Jetons
  - créés sous PREUVE FORTE stricte (session ouverte par le code PIN, ou CLI root : node.exiger_preuve_forte), 8 au plus,
    chacun avec un nom (nettoyé, 30 caractères) et la liste des PERMISSIONS cochées à la création ;
  - 256 bits d'aléa (secrets.token_urlsafe(32)), préfixe « ydzr_ ». Montré UNE fois, à la création ; l'état de la tour
    ne garde que son SHA-256 (comparaison en temps constant, avec TOUS les jetons connus, sans sortie anticipée) ;
  - révoqués (preuve forte dès qu'un code existe) : l'entrée disparaît. « Jeton inconnu » et « jeton révoqué » donnent
    exactement la même réponse ;
  - un jeton n'ouvre AUCUNE session, ne passe sur aucune autre route (Node.check_access ne le connaît pas : ce n'est pas
    une session) et n'est jamais lu dans un cookie : seulement dans l'en-tête Authorization des routes /api/raccourci/… ;
  - dernière utilisation et nombre d'usages : tenus en mémoire, écrits au plus une fois par heure (carte SD) et à l'arrêt.

Défenses (server.py fait les premières AVANT de lire le corps)
  - en-tête Origin présent (navigateur) : refusé ; aucune chaîne de requête (le jeton n'a rien à faire dans l'adresse) ;
  - corps de 2 Ko au plus, lu seulement après le contrôle du jeton ;
  - débit : 30 appels par minute par jeton, et 30 par client ;
  - jetons faux : un limiteur À PART (auth.RateLimiter, instance distincte de celle du code PIN : rien n'est partagé ni
    consommé de l'un à l'autre), compté par client et par canal (écran, relais HTTPS, réseau) : 5 ratés verrouillent le
    client (30 s, puis le double à chaque série, 15 min au plus) ; 20 ratés en 15 min sur un canal y font répondre
    « trop d'essais » à tout jeton faux (un vrai jeton passe toujours : Justin ne perd pas Siri parce qu'un autre appareil
    tape n'importe quoi). Alerte de notification « raccourci » (type et budget à part, comme « pin ») ;
  - journal d'activité : libellés FIXES (nom du raccourci nettoyé, action, résultat), jamais le jeton, jamais le texte dicté.

Actions : une LISTE FERMÉE, toutes peu sensibles (aucune ne demande aujourd'hui la preuve forte). Rien d'autre n'est
possible : pas de « route générique ». Jamais : éteindre, redémarrer, apps, stockage, Wi-Fi, terminal, réglages,
sauvegarde, photos.

Parler à la tour
  Un PETIT ensemble de phrases en français, reconnues par règles simples (minuscules, sans accents, mots-clés, nombres
  en chiffres ou en lettres). Une phrase reconnue exécute l'action SEULEMENT si le jeton a la permission correspondante ;
  sinon, ou si la phrase n'est pas comprise, ou si elle demande deux choses à la fois, RIEN n'est exécuté. Le texte dicté
  est une donnée hostile : 200 caractères au plus, jamais exécuté, jamais recopié dans un journal, une notification ou
  une réponse (seul un nom de minuteur, nettoyé et borné, est gardé, comme s'il était tapé dans l'interface).
  « Demande à l'équipe … » (permission « agents », décochée par défaut) confie la question aux agents par
  Agents.lancer_mission (mêmes garde-fous que les missions de l'interface, plus 4 questions par heure au plus).
"""
import collections
import hashlib
import hmac
import re
import secrets
import threading
import time
import unicodedata

from . import auth as authmod
from .core import ApiError

CLE = "raccourcis"
MAX_JETONS = 8
NOM_MAX = 30
NOM_BRUT_MAX = 200
PREFIXE = "ydzr_"
RE_JETON = re.compile(r"ydzr_[A-Za-z0-9_-]{43}")      # secrets.token_urlsafe(32) : 43 caractères, 256 bits
RE_ID = re.compile(r"[0-9a-f]{8}")
RE_EMPREINTE = re.compile(r"[0-9a-f]{64}")
CORPS_MAX = 2048                                       # octets du corps d'un appel de raccourci
TEXTE_MAX = 200                                        # caractères d'une phrase dictée
DEBIT_MAX, DEBIT_FENETRE = 30, 60                      # appels par minute, par jeton et par client
ECRITURE_USAGES_S = 3600                               # dernière utilisation : au plus une écriture par heure
QUESTIONS_MAX, QUESTIONS_FENETRE = 4, 3600             # « demande à l'équipe » : 4 questions par heure au plus
QUESTION_MAX = 300
ALERTE_S = 900                                         # au plus une alerte par canal et par quart d'heure…
REPETE_N, REPETE_S = 3, 3600                           # … critique au 3e verrou du même canal en une heure

# Permissions, dans l'ordre de l'interface : (id, nom, aide, cochée par défaut).
PERMISSIONS = (
    ("etat", "État de la tour", "Une phrase : température, Pi en ligne, alertes, mode, données 4G du mois.", True),
    ("mode", "Modes", "Nuit, Absent, Cinéma, Normal (avec une durée).", False),
    ("minuteur", "Minuteur", "Lancer un minuteur, l'arrêter (ou arrêter la sonnerie).", True),
    ("musique", "Musique de la tour", "Lecture, pause, morceau suivant.", False),
    ("reveiller_pc", "Réveiller le PC", "Le réveil à distance du PC (Wake-on-LAN).", False),
    ("parler", "Parler à la tour", "Une phrase dictée à Siri ; chaque phrase n'agit que si sa case est cochée ici.", True),
    ("agents", "Demander à l'équipe", "« Demande à l'équipe … » : une question aux agents, réponse en notification.", False),
)
IDS_PERMISSIONS = tuple(p[0] for p in PERMISSIONS)
NOMS_PERMISSIONS = {p[0]: p[1] for p in PERMISSIONS}
# Route -> permission requise. LISTE FERMÉE (la même expression est dans node.py).
ACTIONS = {"etat": "etat", "mode": "mode", "minuteur": "minuteur", "minuteur_arreter": "minuteur",
           "musique": "musique", "reveiller_pc": "reveiller_pc", "parler": "parler"}
CHAMPS = {"etat": set(), "mode": {"mode", "duree"}, "minuteur": {"minutes", "nom"}, "minuteur_arreter": set(),
          "musique": {"commande"}, "reveiller_pc": set(), "parler": {"texte"}}
# Exemple de corps JSON pour le mode d'emploi (l'interface les affiche tels quels).
EXEMPLES = {"etat": {}, "mode": {"mode": "cinema", "duree": "3h"}, "minuteur": {"minutes": 10, "nom": "Pâtes"},
            "minuteur_arreter": {}, "musique": {"commande": "pause"}, "reveiller_pc": {},
            "parler": {"texte": "mode cinéma pendant 3 heures"}}
LIBELLES_ACTIONS = {"etat": "État de la tour", "mode": "Changer de mode", "minuteur": "Lancer un minuteur",
                    "minuteur_arreter": "Arrêter le minuteur", "musique": "Musique de la tour",
                    "reveiller_pc": "Réveiller le PC", "parler": "Parler à la tour"}
COMMANDES_MUSIQUE = ("lecture", "pause", "suivant")
LIBELLES_CANAL = {"ecran": "depuis l'écran de la tour", "reseau": "depuis le réseau", "relais": "par l'accès à distance"}

RE_SALE = re.compile(r"[\x00-\x1f\x7f-\x9f­؜᠎​-‏ -‮⁠-⁯﻿￹-￻]")
REMPLACE = str.maketrans({"<": "‹", ">": "›", '"': "”", "'": "’", "`": "ˋ", "\\": "/"})
EXEMPLES_PHRASES = ("« mode cinéma pendant 3 heures »", "« minuteur de 10 minutes pour les pâtes »")


def nettoyer_nom(v, n=NOM_MAX):
    """Nom affichable : sans caractère de contrôle, invisible ni de balisage, espaces resserrés, borné."""
    t = RE_SALE.sub("", v).translate(REMPLACE)
    return " ".join(t.split())[:n].strip()


def empreinte(jeton):
    return hashlib.sha256(jeton.encode("ascii")).hexdigest()


def entier(v, lo, hi):
    return type(v) is int and lo <= v <= hi


def erreur(status, message, code, **extra):
    """ApiError dont le corps porte aussi « texte » (ce que Siri lira) et ok: false."""
    return ApiError(status, message, code, ok=False, texte=message, **extra)


class Autorisation:
    """Résultat d'un contrôle de jeton réussi (server.py -> ctx["raccourci"]). Jamais fabriqué à partir d'une requête :
    une route de raccourci appelée sans lui (dispatch_local, essai) refuse tout."""
    __slots__ = ("id", "nom", "permissions")

    def __init__(self, ident, nom, permissions):
        self.id, self.nom, self.permissions = ident, nom, frozenset(permissions)


class AlertesRaccourci:
    """De chaque verrou (canal entier ou client) à l'alerte « Raccourcis Siri » : au plus une par canal et par quart
    d'heure, critique au 3e verrou du même canal en une heure. Le texte ne dit que le canal : jamais un jeton, jamais une
    adresse."""

    def __init__(self, monotonic):
        self.mono = monotonic
        self.derniere, self.crit = {}, {}
        self.verrous = {c: [] for c in authmod.CANAUX}
        self.lock = threading.Lock()

    def evenement(self, canal, nature):
        canal = canal if canal in authmod.CANAUX else "reseau"
        t = self.mono()
        with self.lock:
            l = [x for x in self.verrous[canal] if t - x < REPETE_S] + [t]
            self.verrous[canal] = l[-REPETE_N * 4:]
            repete = len(l) >= REPETE_N
            c = self.crit.get(canal)
            premier_crit = repete and (c is None or t - c >= REPETE_S)
            d = self.derniere.get(canal)
            if nature != "canal" and not premier_crit and d is not None and t - d < ALERTE_S:
                return None
            self.derniere[canal] = t
            if premier_crit:
                self.crit[canal] = t
        ou = LIBELLES_CANAL[canal]
        if repete:
            return "crit", ("Jetons de raccourci faux, %d verrous en une heure %s : quelqu'un essaie peut-être de deviner "
                            "un jeton. Tes raccourcis continuent de marcher." % (len(l), ou))
        if nature == "canal":
            return "warn", ("Beaucoup de jetons de raccourci faux %s : ces essais sont refusés 15 minutes. Tes raccourcis "
                            "continuent de marcher." % ou)
        return "warn", "Jeton de raccourci faux plusieurs fois %s : cet appareil est bloqué un moment." % ou


# =============================================================================================== langue
UNITES = {"zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
          "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16}
DIZAINES = {"vingt": 20, "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60}
MOTS_SECONDES = {"seconde", "secondes", "sec", "s"}
MOTS_MINUTES = {"minute", "minutes", "min", "mn", "mins"}
MOTS_HEURES = {"heure", "heures", "h"}
NEGATIONS = {"ne", "n", "pas", "jamais", "aucun", "aucune"}


def normaliser(t):
    """Minuscules, sans accents, seulement lettres et chiffres séparés par des espaces. « 1h30 » -> « 1 h 30 »,
    « 10min » -> « 10 min ». Un nombre à virgule (« 10,5 ») devient un mot qui n'est pas un nombre."""
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c)).replace("œ", "oe").replace("æ", "ae")
    t = re.sub(r"(\d)[.,](\d)", r"\1virgule\2", t)
    t = re.sub(r"(^|[\s(:=])[-−–]\s*(?=\d)", r"\1moins ", t)              # « -5 minutes » : nombre négatif
    t = re.sub(r"(\d+)\s*h\s*(\d{1,2})\b", r"\1 h \2", t)
    t = re.sub(r"(\d+)(h|min|mn|s|sec)\b", r"\1 \2", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return t.split()


def lire_nombre(mots, i):
    """(valeur, indice suivant) du nombre qui commence à mots[i] (chiffres ou lettres simples), ou None."""
    if i >= len(mots):
        return None
    w = mots[i]
    if w.isdigit():
        return (int(w) if len(w) <= 6 else -1), i + 1          # -1 : nombre absurde (refusé plus loin)
    cur, j, prec, vu = 0, i, None, False
    while j < len(mots):
        w = mots[j]
        if w in UNITES:
            cur += UNITES[w]
        elif w in ("vingt", "vingts") and prec == "quatre":
            cur += 76                                          # quatre-vingt(s) : 4 déjà compté
        elif w in DIZAINES:
            cur += DIZAINES[w]
        elif w in ("cent", "cents"):
            cur = max(cur, 1) * 100
        elif w == "mille":
            cur = max(cur, 1) * 1000
        elif w == "et" and vu and j + 1 < len(mots) and mots[j + 1] in ("un", "une", "onze"):
            j += 1
            continue
        else:
            break
        vu, prec, j = True, w, j + 1
    return (cur, j) if vu else None


def lire_duree(mots):
    """Durée en secondes d'une phrase de minuteur (« 10 minutes », « une heure et demie », « 1 h 30 », « dix »), None si
    aucune durée n'est dite, -1 si elle est absurde (négative, énorme, nulle, à virgule)."""
    total, trouve, i, absurde = 0, False, 0, False
    while i < len(mots):
        w = mots[i]
        if w == "demi" and i + 1 < len(mots) and mots[i + 1] in MOTS_HEURES:
            total, trouve, i = total + 1800, True, i + 2
            continue
        if w == "moins" and i + 1 < len(mots) and lire_nombre(mots, i + 1) is not None:
            absurde, i = True, i + 1
            continue
        if "virgule" in w and i + 1 < len(mots) and mots[i + 1] in MOTS_SECONDES | MOTS_MINUTES | MOTS_HEURES:
            absurde, i = True, i + 2
            continue
        n = lire_nombre(mots, i)
        if n is None:
            i += 1
            continue
        v, j = n
        unite = mots[j] if j < len(mots) else None
        if unite in MOTS_HEURES | MOTS_MINUTES | MOTS_SECONDES:
            if v < 0:
                absurde = True
            mult = 3600 if unite in MOTS_HEURES else 60 if unite in MOTS_MINUTES else 1
            total, trouve = total + v * mult, True
            j += 1
            if unite in MOTS_HEURES:
                if j + 1 < len(mots) and mots[j] == "et" and mots[j + 1] in ("demie", "demi"):
                    total, j = total + 1800, j + 2
                else:                                          # « 1 h 30 » : les minutes suivent, sans unité
                    m = lire_nombre(mots, j)
                    if m is not None and 0 <= m[0] < 60 and (m[1] >= len(mots) or mots[m[1]] not in
                                                             MOTS_HEURES | MOTS_MINUTES | MOTS_SECONDES):
                        total, j = total + m[0] * 60, m[1]
            i = j
            continue
        i = j
    if absurde:
        return -1
    if trouve:
        return total
    # « minuteur 10 », « minuteur de dix » : un nombre seul, compté en minutes
    for k, w in enumerate(mots):
        if w in ("minuteur", "minuterie", "timer"):
            for d in (1, 2):
                n = lire_nombre(mots, k + d)
                if n is not None and (k + d == k + 1 or mots[k + 1] in ("de", "d")):
                    return n[0] * 60 if n[0] >= 0 else -1
    return None


def dire_duree(s):
    h, reste = divmod(s, 3600)
    m, sec = divmod(reste, 60)
    morceaux = []
    if h:
        morceaux.append("%d heure%s" % (h, "s" * (h > 1)))
    if m:
        morceaux.append("%d minute%s" % (m, "s" * (m > 1)))
    if sec:
        morceaux.append("%d seconde%s" % (sec, "s" * (sec > 1)))
    return " et ".join(morceaux) or "0 seconde"


def nombre_fr(v, d=1):
    t = ("%%.%df" % d) % v
    t = t.rstrip("0").rstrip(".") if "." in t else t
    return t.replace(".", ",")


def contient(mots, *suites):
    """Vrai si l'une des suites de mots (« comment va ») apparaît telle quelle dans la phrase."""
    for s in suites:
        p = s.split()
        for i in range(len(mots) - len(p) + 1):
            if mots[i:i + len(p)] == p:
                return True
    return False


RE_EQUIPE = re.compile(r"^\s*(?:siri\s*,?\s*)?demande\s+(?:à|a)\s+(?:l\s*['’]?\s*[ée]quipe|mon\s+[ée]quipe|"
                       r"l['’]?\s*[ée]quipe|mes\s+agents|aux\s+agents|les\s+agents)\s*[:,]?\s*(.*)$", re.I | re.S)
RE_NOM_MINUTEUR = re.compile(r"pour\s+(?:les\s+|la\s+|le\s+|l['’]\s*|des\s+|du\s+|mes\s+|mon\s+|ma\s+)?(.+)$", re.I | re.S)


def intentions(texte):
    """Les intentions reconnues dans `texte` (déjà borné) : liste de (id, détails). Rien n'est exécuté ici."""
    m = RE_EQUIPE.match(texte)
    if m:
        return [("agents", {"question": m.group(1)})]
    mots = normaliser(texte)
    if not mots:
        return []
    if NEGATIONS & set(mots):
        return [("negation", {})]
    s = set(mots)
    out = []
    musique = bool(s & {"musique", "chanson", "morceau", "playlist"}) or mots in (["pause"], ["suivant"], ["suivante"],
                                                                                   ["play"], ["lecture"])
    minuteur = bool(s & {"minuteur", "minuterie", "timer", "sonnerie", "alarme"}) or contient(mots, "compte a rebours")
    arret = bool(s & {"arrete", "arreter", "arretes", "stop", "stoppe", "annule", "annuler", "coupe", "eteins",
                      "supprime", "silence", "tais"})
    # aide
    if contient(mots, "aide", "que sais tu faire", "tu sais faire quoi", "que peux tu faire", "quoi dire"):
        out.append(("aide", {}))
    # musique
    if musique:
        if s & {"suivant", "suivante", "prochain", "prochaine", "change", "passe", "zappe", "autre"}:
            out.append(("musique", {"commande": "suivant"}))
        elif arret or s & {"pause"}:
            out.append(("musique", {"commande": "pause"}))
        else:
            out.append(("musique", {"commande": "lecture"}))
    # minuteur : arrêter, ou lancer (il faut une durée)
    elif minuteur and arret:
        out.append(("minuteur_arreter", {}))
    elif minuteur and "reveil" not in s:
        out.append(("minuteur", {"duree_s": lire_duree(mots), "nom": nom_minuteur(texte)}))
    # mode
    mode = None
    if "mode" in s and (arret or s & {"desactive", "desactiver", "quitte", "quitter", "sors", "fin", "termine"}):
        mode = "normal"                                    # « arrête le mode cinéma » : retour au mode normal
    else:
        for i, w in enumerate(mots[:-1]):
            if w == "mode" and mots[i + 1] in ("cinema", "cine", "nuit", "absent", "absence", "normal", "normale"):
                mode = {"cine": "cinema", "absence": "absent", "normale": "normal"}.get(mots[i + 1], mots[i + 1])
        if mode is None and contient(mots, "bonne nuit"):
            mode = "nuit"
    if mode:
        out.append(("mode", {"mode": mode, "duree": duree_mode(mots)}))
    # PC
    if s & {"pc", "ordi", "ordinateur"} and s & {"reveille", "reveiller", "allume", "allumer", "demarre", "demarrer",
                                                  "lance", "reveil"}:
        out.append(("reveiller_pc", {}))
    # données, état
    if s & {"donnees", "forfait", "4g", "data", "giga", "gigas", "go"} and not mode:
        out.append(("donnees", {}))
    elif contient(mots, "comment va", "ca va la tour", "tout va bien", "etat de la tour", "etat", "statut",
                  "temperature", "comment ca va", "quoi de neuf") and not out:
        out.append(("etat", {}))
    # heure, météo
    if contient(mots, "quelle heure", "l heure", "heure est il"):
        out.append(("heure", {}))
    if contient(mots, "quel temps", "meteo", "fait il froid", "fait il chaud", "il pleut", "va t il pleuvoir",
                "temps fait il"):
        out.append(("meteo", {}))
    vus, uniques = set(), []
    for i in out:
        if i[0] not in vus:
            vus.add(i[0])
            uniques.append(i)
    return uniques


def duree_mode(mots):
    """« pendant une heure » -> 1h ; « pendant 3 heures » -> 3h ; « jusqu'à 7 h », « jusqu'à demain matin » -> 7h ;
    une autre durée -> « autre » (refusée) ; rien -> None."""
    if contient(mots, "jusqu a 7", "jusqu a sept", "jusqu a demain", "jusqu au matin", "jusqu a demain matin",
                "toute la nuit", "jusqu a 7 h"):
        return "7h"
    for i, w in enumerate(mots):
        if w in ("pendant", "pour", "durant"):
            n = lire_nombre(mots, i + 1)
            if n is not None and n[1] < len(mots) and mots[n[1]] in MOTS_HEURES:
                return {1: "1h", 3: "3h"}.get(n[0], "autre")
            if n is not None and n[1] < len(mots) and mots[n[1]] in MOTS_MINUTES | MOTS_SECONDES:
                return "autre"
    return None


def nom_minuteur(texte):
    """« … pour les pâtes » -> « pâtes » : lettres, chiffres, espaces, apostrophes et tirets, 30 caractères au plus.
    Pas de nom si la suite de « pour » est une durée."""
    tous = [m.start() for m in re.finditer(r"\bpour\s", texte, re.I)]
    m = RE_NOM_MINUTEUR.match(texte, tous[-1]) if tous else None
    if not m:
        return ""
    brut = m.group(1)
    mots = normaliser(brut)
    if not mots or any(w.isdigit() for w in mots) or set(mots) & (MOTS_MINUTES | MOTS_HEURES | MOTS_SECONDES):
        return ""
    t = "".join(c if (c.isalnum() or c in " '’-") else " " for c in brut)
    return nettoyer_nom(t)


# =============================================================================================== le module
class Raccourcis:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.lock = threading.RLock()
        # 1.0.61 : un limiteur À PART pour les jetons faux (jamais celui du code PIN : Auth.limiter)
        self.limiteur = authmod.RateLimiter(hub.sys)
        self.alertes = AlertesRaccourci(hub.sys.monotonic)
        self._debits = {}                    # "j:<id>" ou "c:<client>" -> instants (monotone) des appels de la minute
        self._usages = {}                    # id -> {"n": usages pas encore écrits, "dernier": epoch}
        self._ecrit = None                   # horloge monotone de la dernière écriture des usages
        self._questions = collections.deque(maxlen=QUESTIONS_MAX)

    # ------------------------------------------------------------------------------------- état persisté
    def _lire(self):
        """Les raccourcis enregistrés, vérifiés champ par champ (une entrée abîmée est ignorée)."""
        brut = self.state.get(CLE)
        l = brut.get("liste") if isinstance(brut, dict) and isinstance(brut.get("liste"), list) else []
        out, vus = [], set()
        for e in l[:MAX_JETONS]:
            if not isinstance(e, dict) or not isinstance(e.get("id"), str) or not RE_ID.fullmatch(e["id"]) \
                    or e["id"] in vus or not isinstance(e.get("empreinte"), str) \
                    or not RE_EMPREINTE.fullmatch(e["empreinte"]) or not isinstance(e.get("nom"), str):
                continue
            perms = [p for p in IDS_PERMISSIONS if isinstance(e.get("permissions"), list) and p in e["permissions"]]
            if not perms:
                continue
            vus.add(e["id"])
            out.append({"id": e["id"], "nom": nettoyer_nom(e["nom"]) or "Raccourci", "permissions": perms,
                        "empreinte": e["empreinte"],
                        "cree": e["cree"] if entier(e.get("cree"), 0, 2 ** 40) else 0,
                        "dernier": e["dernier"] if entier(e.get("dernier"), 0, 2 ** 40) else None,
                        "usages": e["usages"] if entier(e.get("usages"), 0, 10 ** 9) else 0})
        return out

    def _ecrire(self, liste):
        self.state.set(CLE, {"liste": [dict(e) for e in liste]})

    def _public(self, e):
        u = self._usages.get(e["id"]) or {}
        dernier = max([x for x in (e["dernier"], u.get("dernier")) if x is not None], default=None)
        return {"id": e["id"], "nom": e["nom"], "permissions": list(e["permissions"]), "cree": e["cree"],
                "dernier": dernier, "usages": e["usages"] + u.get("n", 0)}

    def sauver(self, force=False):
        """Usages et dernière utilisation : au plus une écriture par heure (et à l'arrêt du démon : force)."""
        with self.lock:
            if not self._usages:
                return False
            mono = self.sys.monotonic()
            if not force and self._ecrit is not None and mono - self._ecrit < ECRITURE_USAGES_S:
                return False
            liste = self._lire()
            for e in liste:
                u = self._usages.get(e["id"])
                if u:
                    e["usages"] = min(10 ** 9, e["usages"] + u["n"])
                    e["dernier"] = max(e["dernier"] or 0, u["dernier"])
            try:
                self._ecrire(liste)
            except Exception:
                return False
            self._usages = {}
            self._ecrit = mono
            return True

    def tick(self):
        self.sauver()

    # ------------------------------------------------------------------------------------- disponibilités
    def _agents_prets(self):
        """Les agents ont-ils un cerveau ? (local : app Ollama posée sur un nœud ; en ligne : API activée, clé posée)."""
        try:
            ag = self.hub.agents
            r = ag.cerveau_reglages()
            if r.get("mode") == "online":
                return bool(r.get("online_actif") and r.get("online_cle") and r.get("online_base"))
            return bool(ag.ollama_installe())
        except Exception:
            return False

    def _nom_pc(self):
        try:
            t = self.hub.wol.targets()[0]
            return nettoyer_nom(str(t.get("nom") or ""), 40) or "le PC"
        except Exception:
            return "le PC"

    def adresses(self):
        """Adresse locale (http, en clair) et adresse HTTPS de l'accès à distance si elle est en place."""
        locale = "http://%s.local" % self.hub.node.name
        https = None
        try:
            a = self.hub.acces
            st = a.st or {}
            if a.actif and st.get("nom_dns"):
                for l in a.liens(a._dernier_voulus or []):
                    if l.get("app") == "ydz" and isinstance(l.get("url"), str) and l["url"].startswith("https://"):
                        https = l["url"].rstrip("/")
                        break
                if https is None:
                    https = "https://%s" % str(st["nom_dns"]).rstrip(".")
        except Exception:
            https = None
        return {"locale": locale, "https": https}

    def status(self):
        """GET /api/raccourcis (lecture) : jamais un jeton ni une empreinte."""
        with self.lock:
            liste = [self._public(e) for e in self._lire()]
        prets = self._agents_prets()
        return {"raccourcis": liste, "max": MAX_JETONS,
                "permissions": [{"id": i, "nom": n, "aide": a, "defaut": d,
                                 "disponible": prets if i == "agents" else True,
                                 "raison": None if (i != "agents" or prets) else
                                 "Les agents n'ont pas de cerveau : Réglages › Agents."} for i, n, a, d in PERMISSIONS],
                "actions": [{"id": k, "permission": v, "nom": LIBELLES_ACTIONS[k], "exemple": EXEMPLES[k]}
                            for k, v in ACTIONS.items()],
                "adresses": self.adresses(), "pin_defini": bool(self.hub.auth.pin_set),
                "exemples_phrases": ["mode cinéma pendant 3 heures", "minuteur de 10 minutes pour les pâtes",
                                     "arrête le minuteur", "comment va la tour", "combien de données",
                                     "mets la musique", "réveille mon PC", "quelle heure est-il"]}

    # ------------------------------------------------------------------------------------- création, révocation
    def creer(self, b):
        """POST /api/raccourcis {action: "creer", nom, permissions} (preuve forte vérifiée par la route)."""
        en_trop = set(b) - {"action", "nom", "permissions"}
        if en_trop:
            raise ApiError(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
        nom = b.get("nom")
        if not isinstance(nom, str) or len(nom) > NOM_BRUT_MAX:
            raise ApiError(400, "Donne un nom au raccourci (%d caractères au plus)." % NOM_MAX, "nom")
        nom = nettoyer_nom(nom)
        if not nom:
            raise ApiError(400, "Donne un nom au raccourci (%d caractères au plus)." % NOM_MAX, "nom")
        p = b.get("permissions")
        if not isinstance(p, list) or not p or len(p) > len(IDS_PERMISSIONS) \
                or any(not isinstance(x, str) or x not in IDS_PERMISSIONS for x in p) or len(set(p)) != len(p):
            raise ApiError(400, "Coche au moins une action permise (%s)." % ", ".join(IDS_PERMISSIONS), "permissions")
        if "agents" in p and "parler" not in p:
            raise ApiError(400, "« Demander à l'équipe » passe par « Parler à la tour » : coche-la aussi.", "permissions")
        if "agents" in p and not self._agents_prets():
            raise ApiError(409, "Les agents n'ont pas encore de cerveau (Réglages › Agents) : décoche « Demander à "
                                "l'équipe ».", "agents")
        perms = [x for x in IDS_PERMISSIONS if x in p]
        with self.lock:
            liste = self._lire()
            if len(liste) >= MAX_JETONS:
                raise ApiError(409, "Déjà %d raccourcis : révoques-en un d'abord." % MAX_JETONS, "plein")
            if any(e["nom"].lower() == nom.lower() for e in liste):
                raise ApiError(409, "Un raccourci porte déjà ce nom.", "nom_pris")
            ids = {e["id"] for e in liste}
            ident = secrets.token_hex(4)
            while ident in ids:
                ident = secrets.token_hex(4)
            jeton = PREFIXE + secrets.token_urlsafe(32)
            e = {"id": ident, "nom": nom, "permissions": perms, "empreinte": empreinte(jeton),
                 "cree": int(self.sys.now()), "dernier": None, "usages": 0}
            self._ecrire(liste + [e])
            pub = self._public(e)
        # le jeton n'est montré qu'ici, une fois ; il n'est gardé nulle part en clair
        return {"jeton": jeton, "raccourci": pub}

    def revoquer(self, b):
        """POST /api/raccourcis {action: "revoquer", id} : effet immédiat (l'empreinte disparaît de l'état)."""
        en_trop = set(b) - {"action", "id"}
        if en_trop:
            raise ApiError(400, "Champ non permis.", "champ")
        ident = b.get("id")
        if not isinstance(ident, str) or not RE_ID.fullmatch(ident):
            raise ApiError(400, "« id » invalide.", "id")
        with self.lock:
            liste = self._lire()
            e = next((x for x in liste if x["id"] == ident), None)
            if e is None:
                raise ApiError(404, "Ce raccourci n'existe plus.", "inconnu_id")
            self._ecrire([x for x in liste if x["id"] != ident])
            self._usages.pop(ident, None)
            self._debits.pop("j:" + ident, None)
        return {"revoque": {"id": ident, "nom": e["nom"]}}

    # ------------------------------------------------------------------------------------- contrôle d'un appel
    def _debit(self, cle):
        """(sous self.lock) 30 appels par minute pour `cle` ; au-delà, 429."""
        t = self.sys.monotonic()
        for k in [k for k, v in self._debits.items() if not v or t - v[-1] >= DEBIT_FENETRE]:
            del self._debits[k]
        l = self._debits.setdefault(cle, [])
        l[:] = [x for x in l if t - x < DEBIT_FENETRE]
        if len(l) >= DEBIT_MAX:
            raise erreur(429, "Trop de demandes d'un coup : attends une minute.", "trop_vite")
        if len(self._debits) > 256:
            del self._debits[min(self._debits, key=lambda k: self._debits[k][-1] if self._debits[k] else 0)]
        l.append(t)

    def _journal_refus(self, sorte, texte, action, ctx, err):
        try:
            from .activite import origine
            o, qui = origine(ctx)
            self.hub.activite.refus(sorte, texte, "/api/raccourci/%s" % action, o, qui, err)
        except Exception:
            pass

    def _alerter(self):
        ev = self.limiteur.prendre_alerte()
        while ev:
            canal, nature = ev
            r = self.alertes.evenement(canal, nature)
            if r:
                try:
                    self.hub.alerte("raccourci", r[0], r[1], canal=canal if canal in authmod.CANAUX else "reseau",
                                    cle_limite=("raccourci", canal, int(self.sys.monotonic())))
                except Exception:
                    pass
            ev = self.limiteur.prendre_alerte()

    def controler(self, entete, action, ctx):
        """Appelé par server.py AVANT de lire le corps. Renvoie une Autorisation, ou lève ApiError (401, 429).
        Les deux refus de jeton (inconnu, révoqué, mal formé, absent) ont le même texte et le même code."""
        client = str(ctx.get("client") or "?")[:64]
        canal = authmod.canal_de(ctx)
        canal = canal if canal in authmod.CANAUX else "reseau"
        cle = "%s:%s" % (canal, client)
        attente = self.limiteur.wait(cle, canal)
        if attente:
            self._journal_refus("429", "Raccourci : trop d'essais, demande refusée", action, ctx, "verrou")
            raise erreur(429, "Trop d'essais ratés depuis cet appareil : réessaie dans %d s." % attente, "trop_essais",
                         attente_s=attente)
        jeton = None
        if isinstance(entete, str) and entete.startswith("Bearer ") and len(entete) <= 256:
            jeton = entete[7:].strip()
        valide = isinstance(jeton, str) and bool(RE_JETON.fullmatch(jeton))
        h = empreinte(jeton) if valide else "0" * 64
        trouve = None
        with self.lock:
            for e in self._lire():                             # toutes les comparaisons sont faites (pas de sortie)
                if hmac.compare_digest(h, e["empreinte"]) and valide:
                    trouve = e
        if trouve is None:
            self.limiteur.fail(cle, canal)
            self._alerter()
            self._journal_refus("raccourci", "Jeton de raccourci refusé", action, ctx, "jeton")
            if self.limiteur.wait("*", canal):
                raise erreur(429, "Trop de jetons faux : demande refusée.", "trop_essais")
            raise erreur(401, "Jeton de raccourci refusé. Crée un raccourci dans Réglages › Raccourcis Siri.", "jeton")
        self.limiteur.success(cle)
        with self.lock:
            try:
                self._debit("j:" + trouve["id"])
                self._debit("c:" + client)
            except ApiError:
                self._journal_refus("429", "Raccourci : trop de demandes", action, ctx, "debit")
                raise
            u = self._usages.setdefault(trouve["id"], {"n": 0, "dernier": 0})
            u["n"] += 1
            u["dernier"] = int(self.sys.now())
        self.sauver()
        return Autorisation(trouve["id"], trouve["nom"], trouve["permissions"])

    # ------------------------------------------------------------------------------------- routes
    def route(self, action, b, ctx):
        """POST /api/raccourci/<action> : ctx["raccourci"] est posé par server.py après le contrôle du jeton."""
        az = ctx.get("raccourci")
        if not isinstance(az, Autorisation):
            raise erreur(401, "Jeton de raccourci refusé. Crée un raccourci dans Réglages › Raccourcis Siri.", "jeton")
        ctx["raccourci_nom"] = az.nom
        if action not in ACTIONS:
            raise erreur(404, "Action inconnue.", "inconnu")
        if ACTIONS[action] not in az.permissions:
            ctx["journal_libelle"] = "Raccourci « %s » : %s non permis" % (az.nom, LIBELLES_ACTIONS[action].lower())
            raise erreur(403, "Ce raccourci n'a pas le droit de faire ça (%s). Coche-le dans Réglages › Raccourcis "
                              "Siri, ou crée un autre raccourci." % NOMS_PERMISSIONS[ACTIONS[action]], "non_permis")
        en_trop = set(b) - CHAMPS[action]
        if en_trop:
            raise erreur(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
        client = "raccourci:" + az.id
        if action == "parler":
            out = self.parler(b.get("texte"), az.permissions, client)
        else:
            out = self.executer(action, b, client)
        ctx["journal_libelle"] = "Raccourci « %s » : %s" % (az.nom, out.pop("_journal"))
        return out

    def parler_session(self, b, ctx):
        """POST /api/parler (niveau « action », session ou écran de la tour) : mêmes règles, toutes les permissions."""
        en_trop = set(b) - {"texte"}
        if en_trop:
            raise erreur(400, "Champ non permis.", "champ")
        client = str(ctx.get("client") or ("local" if ctx.get("local") else "?"))[:64]
        with self.lock:
            self._debit("c:" + client)
        out = self.parler(b.get("texte"), IDS_PERMISSIONS, "parler:" + client)
        ctx["journal_libelle"] = "Parler à la tour : %s" % out.pop("_journal")
        return out

    # ------------------------------------------------------------------------------------- exécution
    def _publier(self):
        n = self.hub.node
        if n.events.listeners:
            try:
                n.events.publish("etat", self.hub.snapshot(n.status()))
            except Exception:
                pass

    @staticmethod
    def _rep(texte, journal, ok=True, **plus):
        return dict(plus, ok=ok, texte=texte, _journal=journal)

    def executer(self, action, b, client):
        """Une action de la liste fermée, avec un corps JSON déjà vérifié champ par champ. Renvoie {ok, texte, _journal}."""
        hub = self.hub
        if action == "etat":
            return self._rep(self.phrase_etat(), "état de la tour")
        if action == "mode":
            mode, duree = b.get("mode"), b.get("duree")
            try:
                r = hub.modes.agir({"mode": mode, "duree": duree} if duree is not None else {"mode": mode}, client=client)
            except ApiError as ex:
                raise erreur(ex.status, ex.message, ex.code)
            self._publier()
            from .modes import NOMS
            if r["actif"] == "normal":
                return self._rep("Retour au mode normal.", "mode normal", mode="normal")
            quand = {"1h": " pour 1 heure", "3h": " pour 3 heures", "7h": " jusqu'à 7 heures"}.get(r.get("duree"), "")
            return self._rep("Mode %s activé%s." % (NOMS[r["actif"]], quand), "mode %s" % NOMS[r["actif"]],
                             mode=r["actif"])
        if action == "minuteur":
            m = b.get("minutes")
            if not entier(m, 1, 1440):
                raise erreur(400, "« minutes » : un nombre entier de 1 à 1440 (24 heures).", "minutes")
            return self._minuteur(m * 60, b.get("nom"), client)
        if action == "minuteur_arreter":
            return self._minuteur_arreter(client)
        if action == "musique":
            c = b.get("commande")
            if not isinstance(c, str) or c not in COMMANDES_MUSIQUE:
                raise erreur(400, "« commande » : lecture, pause ou suivant.", "commande")
            return self._musique(c)
        if action == "reveiller_pc":
            return self._reveiller_pc()
        raise erreur(404, "Action inconnue.", "inconnu")

    def _minuteur(self, duree_s, nom, client):
        if nom is not None and not isinstance(nom, str):
            raise erreur(400, "« nom » : un texte de %d caractères au plus." % NOM_MAX, "nom")
        corps = {"action": "minuteur", "duree_s": duree_s}
        if nom:
            corps["nom"] = nom[:NOM_BRUT_MAX]
        try:
            etat, _ = self.hub.horloge.agir(corps, client=client)
        except ApiError as ex:
            raise erreur(ex.status, ex.message, ex.code)
        self._publier()
        nom_garde = next((m["nom"] for m in reversed(etat["minuteurs"])), "")
        return self._rep("Minuteur%s de %s lancé." % (" « %s »" % nom_garde if nom_garde else "", dire_duree(duree_s)),
                         "minuteur de %s" % dire_duree(duree_s))

    def _minuteur_arreter(self, client):
        h = self.hub.horloge
        st = h.status()
        try:
            if st.get("sonnerie"):
                h.agir({"action": "arreter"}, client=client)
                self._publier()
                return self._rep("Sonnerie arrêtée.", "sonnerie arrêtée")
            mins = st.get("minuteurs") or []
            if not mins:
                return self._rep("Aucun minuteur en cours.", "aucun minuteur", ok=False)
            dernier = mins[-1]
            h.agir({"action": "minuteur_annuler", "id": dernier["id"]}, client=client)
        except ApiError as ex:
            raise erreur(ex.status, ex.message, ex.code)
        self._publier()
        reste = len(mins) - 1
        return self._rep("Minuteur arrêté.%s" % (" Il en reste %d." % reste if reste else ""), "minuteur arrêté")

    def _musique(self, c):
        corps = {"action": "suivant"} if c == "suivant" else {"action": "regler", "allumee": c == "lecture"}
        try:
            self.hub.musique.agir(corps)
        except ApiError as ex:
            raise erreur(ex.status, ex.message, ex.code)
        self._publier()
        texte = {"lecture": "Musique lancée sur la tour.", "pause": "Musique en pause.",
                 "suivant": "Morceau suivant."}[c]
        return self._rep(texte, {"lecture": "musique lancée", "pause": "musique en pause", "suivant": "morceau suivant"}[c])

    def _reveiller_pc(self):
        try:
            self.hub.wol.wake("pc")
        except ApiError as ex:
            raise erreur(502 if ex.status >= 500 else ex.status, "Le réveil du PC n'a pas pu partir (réseau coupé ?).",
                         ex.code)
        return self._rep("Signal de réveil envoyé à %s." % self._nom_pc(), "réveil du PC")

    # ------------------------------------------------------------------------------------- phrases
    def phrase_donnees(self, seule=True):
        """Données 4G du mois. `seule` : phrase complète même sans forfait (question directe)."""
        try:
            d = self.hub.donnees
            r = d.reglages()
            p = d.periode(r)
        except Exception:
            return "Je n'ai pas le compteur de données." if seule else ""
        from .donnees import GO
        go = p["octets"] / GO
        quantite = "%s Go" % nombre_fr(go, 1) if go >= 0.1 else "%d Mo" % round(p["octets"] / 1e6)
        if r.get("forfait_go"):
            return "Données 4G : %s sur %d Go ce mois-ci, soit %s %%." % (quantite, r["forfait_go"],
                                                                         nombre_fr(p["pourcent"] or 0, 0))
        return "Ce mois-ci, la tour a utilisé %s de données (aucun forfait réglé)." % quantite if seule else ""

    def phrase_etat(self):
        hub = self.hub
        try:
            snap = hub.snapshot(hub.node.status())
        except Exception:
            return "La tour répond, mais je n'ai pas pu lire son état."
        tour = snap.get("tour") or {}
        noeuds = snap.get("noeuds") or []
        en_ligne = sum(1 for n in noeuds if n.get("en_ligne"))
        debut = {"ok": "La tour va bien", "warn": "La tour demande un coup d'œil",
                 "crit": "Attention, la tour est en alerte"}.get(tour.get("etat"), "La tour répond")
        details = []
        t = hub.fan.hottest
        if isinstance(t, (int, float)) and t == t:
            details.append("%d degrés" % round(t))
        if len(noeuds) > 1:
            details.append("%d Pi sur %d en ligne" % (en_ligne, len(noeuds)))
        n_al = len(tour.get("alertes") or [])
        details.append("aucune alerte" if not n_al else "%d alerte%s en cours" % (n_al, "s" * (n_al > 1)))
        phrase = "%s : %s." % (debut, ", ".join(details))
        try:
            m = hub.modes.status()
            if m["actif"] != "normal":
                reste = m.get("reste_s")
                phrase += " Mode %s%s." % (m["nom"], " encore %s" % dire_duree(max(60, reste // 60 * 60))
                                           if isinstance(reste, int) and reste > 0 else "")
        except Exception:
            pass
        d = self.phrase_donnees(seule=False)
        return phrase + (" " + d if d else "")

    def phrase_meteo(self):
        m = getattr(self.hub.maison, "meteo", None)
        if not isinstance(m, dict) or m.get("temp") is None:
            return "Je ne connais pas encore la météo : la tour ne l'a pas reçue."
        ville = nettoyer_nom(str(m.get("ville") or ""), 40)
        texte = nettoyer_nom(str(m.get("texte") or ""), 40).lower()
        return "%s%d degrés%s." % ("À %s : " % ville if ville else "", round(m["temp"]), ", %s" % texte if texte else "")

    def phrase_heure(self):
        lt = time.localtime(self.sys.now())
        return "Il est %d h %02d." % (lt.tm_hour, lt.tm_min)

    @staticmethod
    def pas_compris():
        return "Je n'ai pas compris. Essaie par exemple %s ou %s." % EXEMPLES_PHRASES

    def parler(self, texte, permissions, client):
        """Comprend une phrase et, si elle est reconnue ET permise, exécute UNE action. Renvoie {ok, texte, compris,
        intention, _journal} ; jamais le texte reçu."""
        if not isinstance(texte, str) or not texte.strip():
            return self._rep("Dis-moi quelque chose, par exemple %s." % EXEMPLES_PHRASES[0], "phrase vide", ok=False,
                             compris=False, intention=None)
        if len(texte) > TEXTE_MAX:
            return self._rep("C'est trop long : %d caractères au plus. Rien n'a été fait." % TEXTE_MAX, "phrase trop longue",
                             ok=False, compris=False, intention=None)
        texte = RE_SALE.sub(" ", texte)
        li = intentions(texte)
        if not li or li[0][0] == "negation":
            return self._rep(self.pas_compris(), "phrase non comprise", ok=False, compris=False, intention=None)
        if len(li) > 1:
            return self._rep("Une seule chose à la fois, s'il te plaît : rien n'a été fait.", "plusieurs demandes",
                             ok=False, compris=False, intention=None)
        ident, det = li[0]
        besoin = {"aide": "parler", "heure": "parler", "meteo": "parler", "etat": "etat", "donnees": "etat",
                  "mode": "mode", "minuteur": "minuteur", "minuteur_arreter": "minuteur", "musique": "musique",
                  "reveiller_pc": "reveiller_pc", "agents": "agents"}[ident]
        if besoin not in permissions:
            return self._rep("Ce raccourci n'a pas le droit de faire ça (%s) : rien n'a été fait." % NOMS_PERMISSIONS[besoin],
                             "%s non permis" % ident.replace("_", " "), ok=False, compris=True, intention=ident)
        try:
            out = self._agir_phrase(ident, det, client)
        except ApiError as ex:
            msg = ex.extra.get("texte") if isinstance(ex.extra.get("texte"), str) else ex.message
            return self._rep(msg, "%s refusé" % ident.replace("_", " "), ok=False, compris=True, intention=ident)
        out.setdefault("compris", True)
        out.setdefault("intention", ident)
        return out

    def _agir_phrase(self, ident, det, client):
        if ident == "aide":
            return self._rep("Je comprends : un mode (cinéma, nuit, absent, normal), un minuteur, « arrête le minuteur », "
                             "« comment va la tour », « combien de données », la musique, « réveille mon PC », l'heure "
                             "et la météo.", "aide")
        if ident == "heure":
            return self._rep(self.phrase_heure(), "heure")
        if ident == "meteo":
            return self._rep(self.phrase_meteo(), "météo")
        if ident == "etat":
            return self._rep(self.phrase_etat(), "état de la tour")
        if ident == "donnees":
            return self._rep(self.phrase_donnees(), "données 4G")
        if ident == "mode":
            if det["duree"] == "autre":
                return self._rep("Pour un mode, je sais : 1 heure, 3 heures, ou jusqu'à 7 heures. Rien n'a été fait.",
                                 "durée de mode impossible", ok=False)
            if det["mode"] == "normal":
                det = {"mode": "normal", "duree": None}
            return self.executer("mode", {k: v for k, v in det.items() if v is not None}, client)
        if ident == "minuteur":
            d = det["duree_s"]
            if d is None:
                return self._rep("Combien de temps ? Dis par exemple « minuteur de 10 minutes ». Rien n'a été fait.",
                                 "minuteur sans durée", ok=False)
            if d < 1 or d > 24 * 3600:
                return self._rep("Durée impossible : de 1 seconde à 24 heures. Rien n'a été fait.",
                                 "durée de minuteur impossible", ok=False)
            return self._minuteur(d, det["nom"] or None, client)
        if ident == "minuteur_arreter":
            return self._minuteur_arreter(client)
        if ident == "musique":
            return self._musique(det["commande"])
        if ident == "reveiller_pc":
            return self._reveiller_pc()
        if ident == "agents":
            return self._demander_equipe(det["question"])
        return self._rep(self.pas_compris(), "phrase non comprise", ok=False, compris=False)

    def _demander_equipe(self, question):
        """« Demande à l'équipe … » : une mission d'équipe (agents en lecture seule), réponse en notification."""
        if not self._agents_prets():
            return self._rep("Les agents ne sont pas prêts : donne-leur un cerveau dans Réglages › Agents.",
                             "agents pas prêts", ok=False)
        from .agents import nettoyer, neutraliser
        q = " ".join(neutraliser(nettoyer(question or "", QUESTION_MAX)).split())
        if len(q) < 3:
            return self._rep("Dis ta question juste après « demande à l'équipe ».", "question vide", ok=False)
        mono = self.sys.monotonic()
        with self.lock:
            while self._questions and mono - self._questions[0] >= QUESTIONS_FENETRE:
                self._questions.popleft()
            if len(self._questions) >= QUESTIONS_MAX:
                return self._rep("Déjà %d questions à l'équipe cette heure-ci : réessaie plus tard." % QUESTIONS_MAX,
                                 "trop de questions", ok=False)
            self._questions.append(mono)
        try:
            self.hub.agents.lancer_mission("Question de Justin, dictée à Siri : %s" % q, notifier=True)
        except ApiError as ex:
            with self.lock:
                if self._questions:
                    self._questions.pop()
            return self._rep(ex.message, "question à l'équipe refusée", ok=False)
        return self._rep("C'est lancé, la réponse arrivera en notification.", "question à l'équipe")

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
  - dernière utilisation et nombre d'usages : tenus en mémoire, écrits au plus une fois par heure (carte SD) et à l'arrêt ;
  - A61-05 : l'état ne dit le mode actif (Absent = maison vide) qu'à un jeton qui a aussi la permission « mode » ;
  - A61-06 : un jeton ne lance pas de minuteur de moins d'une minute (6 par minute au plus), n'annule que les minuteurs
    lancés par un raccourci et ne coupe jamais la sonnerie d'un réveil.

Défenses (server.py fait les premières AVANT de lire le corps)
  - en-tête Origin présent (navigateur) : refusé ; aucune chaîne de requête (le jeton n'a rien à faire dans l'adresse) ;
  - corps de 2 Ko au plus, lu seulement après le contrôle du jeton ;
  - débit : 30 appels par minute par jeton, et 30 par client ;
  - A61-04 : le jeton est comparé d'abord ; un jeton valide passe quel que soit le verrou, les verrous ne visent que les
    jetons faux ; A61-08 : en-tête exactement « Bearer ydzr_<43 caractères> » ;
  - jetons faux : un limiteur À PART (auth.RateLimiter, instance distincte de celle du code PIN : rien n'est partagé ni
    consommé de l'un à l'autre), compté par client et par canal (écran, relais HTTPS, réseau) : 5 ratés verrouillent le
    client (30 s, puis le double à chaque série, 15 min au plus) ; 20 ratés en 15 min sur un canal y font répondre
    « trop d'essais » à tout jeton faux (un vrai jeton passe toujours : Justin ne perd pas Siri parce qu'un autre appareil
    tape n'importe quoi). Alerte de notification « raccourci » (type et budget à part, comme « pin ») ;
  - journal d'activité : libellés FIXES (nom du raccourci nettoyé, action, résultat), jamais le jeton, jamais le texte dicté.

1.0.68 : « message » (un texte sur l'écran de la tour, décochée par défaut : un message par minute et par jeton, jamais de
réveil de l'écran ; 2 en attente par jeton, 4 pour tous) et « ecran » (la veilleuse seulement, décochée par défaut ; la nuit, 4
allumages et 2 heures de lumière au plus, tous jetons confondus).
1.0.69 : « courses » (ajouter à la liste de courses et l'écouter, décochée par défaut) ; les calculs et conversions (calculs.py) vont
avec « parler » : ils ne touchent à rien.
1.0.70 : « jeux » (démarrer le serveur Minecraft, décochée par défaut) : ne sait QUE démarrer ; jamais arrêter, commander ni régler ; un
essai par minute et par jeton. Tout le reste de l'écran (télécommande, mode
Invités, carte Wi-Fi) reste hors de portée d'un jeton.

Actions : une LISTE FERMÉE, toutes peu sensibles (aucune ne demande aujourd'hui la preuve forte). Rien d'autre n'est
possible : pas de « route générique ». Jamais : éteindre, redémarrer, apps, stockage, Wi-Fi, terminal, réglages,
sauvegarde, photos.

Parler à la tour
  Un PETIT ensemble de phrases en français, reconnues par règles simples (minuscules, sans accents, nombres en chiffres
  ou en lettres). Règle : en cas de doute, NE RIEN FAIRE (A61-01). Une action n'est comprise que sous une forme complète
  et courte (verbe d'action en tête, ou forme courte seule : « mode cinéma pendant 3 heures ») ; une question ou une
  phrase de refus (non, sans, évite, ne… pas, garde, rappelle…) n'exécute jamais rien qui change la tour (seulement des
  lectures). Une phrase reconnue n'agit que si le jeton a la permission correspondante. Le texte dicté est une donnée
  hostile : 200 caractères au plus, jamais exécuté, jamais recopié dans un journal, une notification ou une réponse
  (seul un nom de minuteur, nettoyé et borné, est gardé, comme s'il était tapé dans l'interface).
  « Demande à l'équipe … » (permission « agents », décochée par défaut) confie la question aux agents par
  Agents.lancer_mission(question=…) : la question n'est JAMAIS publiée (la mission s'affiche « Question dictée à Siri »,
  ou « Question posée à la tour » depuis l'interface) et n'arrive au modèle qu'entre les marqueurs de données, comme une
  question non vérifiée. Budgets : 2 par heure et par jeton, 12 par jour pour tous les jetons (persistant), 4 par heure
  pour la session ; rien n'est lancé si l'équipe travaille ou si une mission programmée part dans les 15 minutes.
  La réponse part en notification (une clé de limiteur par mission, budget « info » commun).
"""
import hashlib
import hmac
import re
import secrets
import threading
import time
import unicodedata

from . import auth as authmod
from . import calculs
from .core import ApiError
from .courses import LECTURES as LECTURES_COURSES, phrase_ajout
from .ecran_vivant import VEILLEUSE_DEFAUT

CLE = "raccourcis"
MAX_JETONS = 8
NOM_MAX = 30
NOM_BRUT_MAX = 200
PREFIXE = "ydzr_"
RE_JETON = re.compile(r"ydzr_[A-Za-z0-9_-]{43}")      # secrets.token_urlsafe(32) : 43 caractères, 256 bits
RE_ENTETE = re.compile(r"Bearer ydzr_[A-Za-z0-9_-]{43}")   # A61-08 : valeur brute EXACTE de l'en-tête (fullmatch, sans strip)
RE_ID = re.compile(r"[0-9a-f]{8}")
RE_EMPREINTE = re.compile(r"[0-9a-f]{64}")
CORPS_MAX = 2048                                       # octets du corps d'un appel de raccourci
TEXTE_MAX = 200                                        # caractères d'une phrase dictée
DEBIT_MAX, DEBIT_FENETRE = 30, 60                      # appels par minute, par jeton et par client
ECRITURE_USAGES_S = 3600                               # dernière utilisation : au plus une écriture par heure
QUESTIONS_MAX, QUESTIONS_FENETRE = 4, 3600             # « demande à l'équipe » en session (/api/parler) : 4 par heure
QUESTIONS_JETON = 2                                    # A61-03 : par jeton, 2 questions par heure
QUESTIONS_JOUR = 12                                    # A61-03 : toutes questions dictées par jeton, 12 par jour (persistant)
CLE_QUESTIONS = "raccourcis_questions"                 # {"jour": "AAAA-MM-JJ", "n": entier}
OCCUPEE_AVANT_S = 900                                  # A61-03 : une mission programmée dans les 15 min : équipe « occupée »
MINUTEUR_MIN_JETON = 60                                # A61-06 : un jeton ne lance pas de minuteur de moins d'une minute
MINUTEURS_PAR_MIN = 6                                  # A61-06 : créations de minuteur par minute et par jeton
MINUTEURS_RACCOURCI = 10                               # A61-06 : minuteurs actifs créés par raccourci, au plus
MESSAGE_JETON_S = 60                                   # 1.0.68 : un message sur l'écran par minute et par jeton
VEILLEUSE_JETON = (15, 30, 60)                         # A68-05 : durées permises à un jeton (minutes)
VEILLEUSES_MAX, VEILLEUSES_S = 4, 3600                 # A68-05 : allumages par heure et par jeton
VEILLEUSES_NUIT, LUMIERE_NUIT_S = 4, 2 * 3600          # B68-02 : par nuit de l'écran, TOUS jetons confondus : allumages, lumière
NUIT_MODE_S = 12 * 3600                                # B68-02 : nuit imposée par un mode, hors plage réglée : 12 h glissantes
MOIS_RENOUVELER = 6                                    # A61-07 : au-delà, le panneau suggère de renouveler le jeton
QUESTION_MAX = 300
ALERTE_S = 900                                         # au plus une alerte par canal et par quart d'heure…
REPETE_N, REPETE_S = 3, 3600                           # … critique au 3e verrou du même canal en une heure

# Permissions, dans l'ordre de l'interface : (id, nom, aide, cochée par défaut).
PERMISSIONS = (
    ("etat", "État de la tour", "Une phrase : température, Pi en ligne, alertes, mode, données 4G du mois.", True),
    ("mode", "Modes", "Nuit, Absent, Cinéma, Travail, Normal (avec une durée). Jamais Vacances.", False),
    ("minuteur", "Minuteur", "Lancer un minuteur, l'arrêter (ou arrêter la sonnerie).", True),
    ("musique", "Musique de la tour", "Lecture, pause, morceau suivant.", False),
    ("reveiller_pc", "Réveiller le PC", "Le réveil à distance du PC (Wake-on-LAN).", False),
    ("message", "Message sur l'écran", "« Affiche le message : à table » : un texte en grand sur l'écran de la tour, sans jamais le rallumer. "
     "2 en attente par raccourci, 4 pour tous.",
     False),
    ("ecran", "Veilleuse de l'écran", "Allumer ou éteindre la veilleuse, même la nuit (4 fois et 2 heures par nuit au plus, pour tous "
     "les raccourcis). Rien d'autre sur l'écran.", False),
    ("courses", "Liste de courses", "« Ajoute du lait à la liste de courses » : ajouter des articles, écouter la liste. Jamais cocher, changer ni retirer.",
     False),
    ("jeux", "Serveur Minecraft", "« Démarre le serveur Minecraft » : le démarrer, rien d'autre. Jamais l'arrêter ni lui donner une commande.",
     False),
    ("routines", "Routines", "Lancer une de tes routines, si elle est marquée « par un raccourci ». Jamais en créer ni en changer.", False),
    ("parler", "Parler à la tour", "Une phrase dictée à Siri ; chaque phrase n'agit que si sa case est cochée ici.", True),
    ("agents", "Demander à l'équipe", "« Demande à l'équipe … » : une question aux agents, réponse en notification.", False),
)
IDS_PERMISSIONS = tuple(p[0] for p in PERMISSIONS)
NOMS_PERMISSIONS = {p[0]: p[1] for p in PERMISSIONS}
# Route -> permission requise. LISTE FERMÉE (la même expression est dans node.py).
ACTIONS = {"etat": "etat", "mode": "mode", "minuteur": "minuteur", "minuteur_arreter": "minuteur",
           "musique": "musique", "reveiller_pc": "reveiller_pc", "message": "message", "veilleuse": "ecran",
           "courses": "courses", "jeu_demarrer": "jeux", "routine": "routines", "parler": "parler"}
CHAMPS = {"etat": set(), "mode": {"mode", "duree"}, "minuteur": {"minutes", "nom"}, "minuteur_arreter": set(),
          "musique": {"commande"}, "reveiller_pc": set(), "message": {"texte", "minutes"},
          "veilleuse": {"minutes", "eteindre"}, "courses": {"article", "quantite"}, "jeu_demarrer": set(), "routine": {"nom"}, "parler": {"texte"}}
# Exemple de corps JSON pour le mode d'emploi (l'interface les affiche tels quels).
EXEMPLES = {"etat": {}, "mode": {"mode": "cinema", "duree": "3h"}, "minuteur": {"minutes": 10, "nom": "Pâtes"},
            "minuteur_arreter": {}, "musique": {"commande": "pause"}, "reveiller_pc": {},
            "message": {"texte": "À table !", "minutes": 5}, "veilleuse": {"minutes": 30},
            "courses": {"article": "Lait", "quantite": "2 litres"}, "jeu_demarrer": {}, "routine": {"nom": "Bonne nuit"},
            "parler": {"texte": "mode cinéma pendant 3 heures"}}
LIBELLES_ACTIONS = {"etat": "État de la tour", "mode": "Changer de mode", "minuteur": "Lancer un minuteur",
                    "minuteur_arreter": "Arrêter le minuteur", "musique": "Musique de la tour",
                    "reveiller_pc": "Réveiller le PC", "message": "Message sur l'écran",
                    "veilleuse": "Veilleuse de l'écran", "courses": "Ajouter à la liste de courses",
                    "jeu_demarrer": "Démarrer le serveur Minecraft", "routine": "Lancer une routine", "parler": "Parler à la tour"}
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


def origine_jeton(az):
    """1.0.71 : l'origine que gardent les effets d'un jeton (routines.py) : lequel, et ce qu'il a le droit de faire."""
    return ("jeton:%s:%s" % (az.id, ",".join(sorted(az.permissions))),)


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


RE_EQUIPE = re.compile(r"^\s*(?:(?:dis\s+)?siri\s*,?\s*)?demande\s+(?:à|a)\s+(?:l\s*['’]?\s*[ée]quipe|mon\s+[ée]quipe|"
                       r"l['’]?\s*[ée]quipe|mes\s+agents|aux\s+agents|les\s+agents)\s*[:,]?\s*(.*)$", re.I | re.S)
RE_NOM_MINUTEUR = re.compile(r"pour\s+(?:les\s+|la\s+|le\s+|l['’]\s*|des\s+|du\s+|mes\s+|mon\s+|ma\s+)?(.+)$", re.I | re.S)

# A61-01 : « en cas de doute, ne rien faire ».
#  - une QUESTION (« ? », est-ce que, c'est quoi, qu'est-ce, quel(le)(s), combien, pourquoi, comment — sauf « comment va
#    la tour ») n'exécute jamais une action qui change quelque chose : seulement les lectures (état, données, heure,
#    météo, aide, mode actuel) ;
#  - un REFUS (non, sans, évite, inutile, rien, plus, surtout pas, « arrête de », garde, laisse, rappelle, oublie, annule,
#    et les négations) : aucune action ;
#  - une ACTION n'est comprise que sous une forme COMPLÈTE et courte : un verbe à l'impératif ou à l'infinitif en tête
#    (« mets », « passe en », « active », « lance », « réveille », « allume », « démarre »…) ou la forme courte seule
#    (« mode cinéma pendant 3 heures », « minuteur 10 minutes », « bonne nuit », « musique », « pause », « suivant »).
#    Tout mot en trop autour (« il m'a dit de mettre le mode absent ») : pas compris, rien n'est fait.
REFUS = {"non", "sans", "evite", "eviter", "evitez", "evites", "inutile", "rien", "plus", "garde", "garder", "gardes",
         "laisse", "laisser", "laisses", "rappelle", "rappeler", "rappelles", "oublie", "oublier", "oublies", "annule",
         "annuler", "annules", "surtout", "ne", "n", "pas", "jamais", "aucun", "aucune", "personne", "interdit"}
MOTS_QUESTION = {"quel", "quelle", "quels", "quelles", "combien", "pourquoi", "comment", "quoi", "qui", "ou", "quand"}
POLITESSE_DEBUT = (("dis", "siri"), ("hey", "siri"), ("ok", "siri"), ("siri",), ("s", "il", "te", "plait"),
                   ("s", "il", "vous", "plait"), ("stp",), ("svp",), ("la", "tour"), ("tour",))
POLITESSE_FIN = (("s", "il", "te", "plait"), ("s", "il", "vous", "plait"), ("stp",), ("svp",), ("merci",),
                 ("la", "tour"))
# Ce qui ressemble à une action : sans forme complète reconnue, la phrase n'est pas comprise (rien n'est fait).
MOTS_ACTION = {"mode", "minuteur", "minuterie", "timer", "musique", "chanson", "morceau", "pause", "suivant", "suivante",
               "pc", "ordi", "ordinateur", "sonnerie", "alarme", "veilleuse", "affiche", "afficher", "affichez", "ecris",
               "ecrire", "ecrivez", "cinema", "absent", "nuit", "travail", "vacances"}
V_MODE = {"mets", "met", "mettre", "passe", "passer", "active", "activer", "lance", "lancer", "enclenche", "repasse",
          "reviens", "remets", "declenche"}
V_STOP_MODE = {"arrete", "arreter", "stoppe", "stopper", "coupe", "couper", "desactive", "desactiver", "quitte",
               "quitter", "termine", "terminer"}
NOMS_MODE = {"cinema": "cinema", "cine": "cinema", "nuit": "nuit", "absent": "absent", "absence": "absent",
             "normal": "normal", "normale": "normal", "travail": "travail"}   # 1.0.63 : Travail (jamais Vacances)
DUREES_PHRASE = {"travail": ("1h", "2h", "4h")}                                # 1.0.63 ; les autres : 1h, 3h, 7h
V_MINUTEUR = {"mets", "met", "mettre", "lance", "lancer", "demarre", "demarrer", "programme", "programmer", "regle",
              "regler", "ajoute", "ajouter", "cree", "creer"}
V_STOP_MIN = {"arrete", "arreter", "stoppe", "stopper", "stop", "coupe", "couper", "eteins", "eteindre", "annule",
              "annuler"}
NOMS_MINUTEUR = {"minuteur", "minuterie", "timer"}
V_MUSIQUE = {"mets", "met", "mettre", "lance", "lancer", "joue", "jouer", "allume", "allumer", "reprends", "reprendre",
             "remets", "demarre", "demarrer"}
V_PC = {"reveille", "reveiller", "allume", "allumer", "demarre", "demarrer", "lance", "lancer"}
VOCAB_DUREE = set(UNITES) | set(DIZAINES) | MOTS_SECONDES | MOTS_MINUTES | MOTS_HEURES | {
    "et", "demie", "demi", "cent", "cents", "mille", "moins"}


def _sans_politesse(mots):
    """Retire « dis Siri », « s'il te plaît », « merci »… au début et à la fin (seulement là)."""
    change = True
    while change and mots:
        change = False
        for p in POLITESSE_DEBUT:
            if tuple(mots[:len(p)]) == p and len(mots) > len(p):
                mots, change = mots[len(p):], True
                break
        for p in POLITESSE_FIN:
            if tuple(mots[-len(p):]) == p and len(mots) > len(p):
                mots, change = mots[:-len(p)], True
                break
    return mots


def est_question(texte, mots):
    if "?" in texte or "¿" in texte or "？" in texte:
        return True
    if contient(mots, "est ce que", "est ce qu", "c est quoi", "qu est ce", "est il", "est elle", "sont ils",
                "sont elles", "y a t il", "a t il", "a t elle"):
        return True
    for i, w in enumerate(mots):
        if w in MOTS_QUESTION:
            if w == "comment" and mots[i + 1:i + 2] in (["va"], ["ca"]):
                continue                                   # « comment va la tour », « comment ça va »
            return True
    return False


def est_refus(mots):
    s = set(mots)
    if s & REFUS:
        return True
    for i, w in enumerate(mots[:-1]):                      # « arrête de réveiller le PC », « arrête d'allumer… »
        if w in ("arrete", "arreter", "arretes", "stop", "cesse", "cesser") and mots[i + 1] in ("de", "d"):
            return True
    return False


def lectures(mots, question):
    """Intentions de LECTURE (ne changent rien), permises même dans une question."""
    out = []
    if contient(mots, "aide", "que sais tu faire", "tu sais faire quoi", "que peux tu faire", "quoi dire"):
        out.append(("aide", {}))
    if set(mots) & {"donnees", "forfait", "4g", "giga", "gigas"}:
        out.append(("donnees", {}))
    elif contient(mots, "comment va", "ca va la tour", "tout va bien", "etat de la tour", "etat", "statut",
                  "temperature", "comment ca va", "quoi de neuf"):
        out.append(("etat", {}))
    if contient(mots, "quelle heure", "l heure", "heure est il"):
        out.append(("heure", {}))
    if contient(mots, "quel temps", "meteo", "fait il froid", "fait il chaud", "il pleut", "va t il pleuvoir",
                "temps fait il"):
        out.append(("meteo", {}))
    if question and "mode" in mots and not out:
        out.append(("mode_question", {}))
    return out


def _duree_mode(rest):
    """Suite d'une phrase de mode : [] -> (True, None) ; durée reconnue -> (True, "1h"/"3h"/"7h"/"autre") ;
    autre chose -> (False, None) : la phrase n'est pas comprise."""
    if not rest:
        return True, None
    if rest in (["jusqu", "a", "7", "h"], ["jusqu", "a", "7", "heures"], ["jusqu", "a", "sept", "heures"],
                ["jusqu", "a", "7"], ["jusqu", "a", "demain"], ["jusqu", "a", "demain", "matin"],
                ["jusqu", "au", "matin"], ["toute", "la", "nuit"], ["jusqu", "a", "sept", "h"]):
        return True, "7h"
    if rest[0] in ("pendant", "pour", "durant"):
        n = lire_nombre(rest, 1)
        if n is not None and n[1] < len(rest) and n[1] + 1 == len(rest):
            u = rest[n[1]]
            if u in MOTS_HEURES:
                return True, {1: "1h", 2: "2h", 3: "3h", 4: "4h"}.get(n[0], "autre")
            if u in MOTS_MINUTES | MOTS_SECONDES:
                return True, "autre"
    return False, None


def _action_mode(m):
    if m == ["bonne", "nuit"]:
        return ("mode", {"mode": "nuit", "duree": None})
    # arrêt : « arrête le mode (cinéma) », « sors du mode nuit », « fin du mode »
    i = 1 if m and m[0] in V_STOP_MODE else 2 if m[:2] in (["sors", "du"], ["fin", "du"]) else 0
    if i:
        rest = m[i:]
        if rest[:1] in (["le"], ["du"]):
            rest = rest[1:]
        if rest[:1] == ["mode"] and (len(rest) == 1 or (len(rest) == 2 and rest[1] in NOMS_MODE)):
            return ("mode", {"mode": "normal", "duree": None})
        return None
    j = 0
    if m and m[0] in V_MODE:
        j = 1
        while j < len(m) and m[j] in ("le", "en", "la"):
            j += 1
    if m[j:j + 1] != ["mode"] or j + 1 >= len(m) or m[j + 1] not in NOMS_MODE:
        return None
    ok, duree = _duree_mode(m[j + 2:])
    if not ok:
        return None
    mode = NOMS_MODE[m[j + 1]]
    if mode == "normal" and duree is not None:
        return None
    return ("mode", {"mode": mode, "duree": duree})


def _action_minuteur_arret(m):
    if not m or m[0] not in V_STOP_MIN:
        return None
    rest = m[1:]
    if rest[:1] and rest[0] in ("le", "la", "mon", "ma", "ce", "cette", "les"):
        rest = rest[1:]
    if len(rest) == 1 and rest[0] in NOMS_MINUTEUR | {"sonnerie", "alarme"}:
        return ("minuteur_arreter", {})
    return None


def _action_minuteur(m, texte):
    j = 0
    if m and m[0] in V_MINUTEUR:
        j = 1
    if m[j:j + 1] and m[j] in ("un", "une", "le", "mon"):
        j += 1
    if not m[j:j + 1] or m[j] not in NOMS_MINUTEUR:
        return None
    j += 1
    if m[j:j + 1] and m[j] in ("de", "d", "pour", "dans"):
        j += 1
    reste = m[j:]
    k = next((i for i, w in enumerate(reste) if w == "pour" and i > 0), None)
    dur = reste if k is None else reste[:k]
    if not dur or any(w not in VOCAB_DUREE and not w.isdigit() and "virgule" not in w for w in dur):
        return None
    duree = lire_duree(dur)
    if duree is None:
        n = lire_nombre(dur, 0)
        duree = (n[0] * 60 if n[0] >= 0 else -1) if n is not None and n[1] == len(dur) else None
    if duree is None:
        return None
    return ("minuteur", {"duree_s": duree, "nom": nom_minuteur(texte) if k is not None else ""})


def _action_musique(m):
    if m in (["musique"], ["play"], ["lecture"]) or (m and m[0] in V_MUSIQUE and m[1:] in (
            ["la", "musique"], ["musique"], ["de", "la", "musique"])):
        return ("musique", {"commande": "lecture"})
    if m in (["pause"], ["musique", "en", "pause"], ["pause", "musique"], ["pause", "la", "musique"]) or (
            m and m[0] in ("mets", "met", "fais", "mettre") and m[1:] in (["pause"], ["en", "pause"],
                                                                          ["la", "musique", "en", "pause"])) or (
            m and m[0] in ("arrete", "coupe", "stoppe", "eteins") and m[1:] in (["la", "musique"], ["musique"])):
        return ("musique", {"commande": "pause"})
    if m in (["suivant"], ["suivante"], ["morceau", "suivant"], ["musique", "suivante"], ["chanson", "suivante"]) or (
            m and m[0] in ("passe", "change", "mets", "joue", "zappe") and m[1:] in (
                ["au", "morceau", "suivant"], ["le", "morceau", "suivant"], ["de", "morceau"], ["de", "musique"],
                ["de", "chanson"], ["la", "suivante"], ["a", "la", "suivante"], ["au", "suivant"], ["le", "suivant"],
                ["la", "chanson", "suivante"], ["la", "musique", "suivante"], ["la", "musique"], ["le", "morceau"])):
        return ("musique", {"commande": "suivant"})
    return None


def _action_pc(m):
    pc = ("pc", "ordi", "ordinateur")
    if m and m[0] in V_PC and ((len(m) == 2 and m[1] in pc) or (len(m) == 3 and m[1] in ("le", "mon", "l") and m[2] in pc)):
        return ("reveiller_pc", {})
    return None


# 1.0.68, A68-04 puis B68-01 : un message pour l'écran n'est compris que sous une forme EXPLICITE, en tête de phrase :
#     « affiche le message … »   ·   « affiche / écris / mets sur l'écran (de la tour) … »
# Les questions et tout refus sont écartés plus haut (est_question, est_refus), même dans le message. Ensuite :
#   1. DICTÉ TEL QUEL — la suite commence par deux-points, ou elle est tout entière entre guillemets : c'est du texte. Une heure,
#      un délai, une virgule ou un mot de la tour y sont permis (« écris sur l'écran : je reviens à 18 h »).
#   2. LIBRE — sans deux-points ni guillemets, seulement un texte court d'un seul tenant : ni « et », ni ponctuation suivie d'autre
#      chose, ni heure, délai ou jour, ni « que », ni chose de la tour, ni simple chose désignée (« mets sur l'écran les papiers »).
#   Dans les deux cas (sauf entre guillemets) : ni phrase rapportée (« murmure Léa », « dit-il »), ni reprise (« je plaisante »),
#   ni seconde demande (« et mets la musique »). Au premier doute, rien.
RE_POLI_DEBUT = re.compile(r"^\s*(?:(?:(?:dis|hey|ok)\s+)?siri\b|s['’ ]\s*il\s+(?:te|vous)\s+pla[iî]t\b|stp\b|svp\b|(?:la\s+)?tour\b)"
                           r"\s*,?\s*", re.I)
RE_POLI_FIN = re.compile(r"[\s,]*(?:\bs['’ ]\s*il\s+(?:te|vous)\s+pla[iî]t|\bstp|\bsvp|\bmerci)\s*[.!]*\s*$", re.I)
SUR_ECRAN = r"sur\s+l\s*['’ ]\s*[ée]cran(?:\s+de\s+la\s+tour)?"
RE_MESSAGE = re.compile(r"^\s*(?:affichez?\s+(?P<m>le\s+message)|(?:affichez?|[ée]cri(?:s|vez)|met(?:s|tez))\s+%s)"
                        r"(?:\s*(?P<deux>:)\s*|\s*,\s+|\s+)(?P<t>[^\s:].*)$" % SUR_ECRAN, re.I | re.S)
RE_AFFICHE = re.compile(r"^\s*(?:affiche|affichez|afficher)\b", re.I)
GUILLEMETS = {"«": "»", "“": "”", '"': '"'}
# Les verbes pour rapporter une parole, à toute personne (« murmure », « murmurait », « murmuré ») ; « t elle », « ai je » : inversions
RE_PAROLE = re.compile(r"(?:murmur|chuchot|souffl|susurr|cri|hurl|gueul|beugl|exig|suppli|ajout|gliss|exclam|repliqu|retorqu|soupir|"
                       r"grogn|grommel|ronchonn|bougonn|marmonn|balbuti|bafouill|annonc|affirm|declar|expliqu|precis|suggere?|reclam|"
                       r"souhait|jur|insist|ordonn|racont|repet|dict|declam|implor|demand|lanc|rigol|plaisant|blagu|protest)"
                       r"(?:e|es|ent|ee|ais|ait|aient|a|ant|er)?|voul(?:ait|aient|ais|u)|promet|promis|pretend(?:ait|u)?|"
                       r"repond(?:s|ait|u|it)?|disai(?:s|t|ent)|dis(?:ent|ant)|crier|dit|dis|dire|ecrit|entendu|parait|selon")
MOTS_RAPPORTES = {"si", "lorsque", "sinon", "puis", "ensuite", "attends", "attendez", "stop", "faux", "voila",       # conditions, suites
                  "euh", "heu", "enfin", "bref", "mais", "blague", "efface", "effacer", "finalement", "plutot", "hein",     # reprises
                  "oups", "zut", "nan", "pardon", "rire", "dixit",
                  "accord", "possible", "possibles", "ok", "okay"}                                                    # fausses questions
SUITES_RAPPORTEES = ("d apres", "ai je", "t il", "t elle", "t on", "en fait", "tant pis", "et bonne nuit", "tu peux", "tu pourrais",
                     "tu pourras", "tu sais", "tu saurais", "tu crois", "tu penses", "tu veux", "tu voudrais", "ca marche", "vous pouvez", "vous pourriez", "c est bon", "es capable", "te va",
                     "a fait", "ont fait")
MOTS_TEMPS = {"demain", "lendemain", "soir", "matin", "midi", "minuit", "tard", "tot", "tantot", "bientot", "pendant", "durant", "avant",
              "apres", "jusqu", "jusque", "week", "weekend", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi",
              "dimanche", "semaine", "semaines", "jour", "jours", "mois", "que", "qu",
              "moment", "instant", "quart", "toute", "coucher", "lever", "aussitot", "temps", "janvier", "fevrier", "mars",
              "avril", "juin", "juillet", "aout", "septembre", "octobre", "novembre", "decembre"} | MOTS_HEURES | MOTS_MINUTES | MOTS_SECONDES
MOTS_TOUR = {"meteo", "agenda", "agendas", "photo", "photos", "galerie", "cadre", "cadres", "heure", "accueil", "scene", "scenes",
             "bureau", "bureaux", "ecran", "ecrans", "page", "pages", "rappel", "rappels", "reveil", "reveils", "temperature", "etat",
             "donnees", "forfait", "alerte", "alertes", "wifi", "wi", "code", "codes", "qr", "pin", "reglage", "reglages", "calendrier",
             "horloge", "carrousel", "rapport", "rapports", "message", "messages", "note", "notes", "post", "postit", "journal",
             "sauvegarde", "sauvegardes", "app", "apps", "appli", "applis", "application", "applications", "appareil", "appareils",
             "adresse", "adresses", "invites", "ca", "cela", "ceci", "rendez", "rdv", "minuteurs", "compte", "comptes",
             "mail", "mails", "courriel", "courriels", "sms", "notification", "notifications", "liste", "listes", "courses",
             "diaporama", "luminosite", "volume", "attente", "carte", "cartes", "camera", "cameras", "economiseur", "tableau",
             "taches", "tache", "evenement", "evenements", "image", "images", "video", "videos", "film", "films", "batterie", "reseau",
             "stockage", "serveur", "serveurs", "minecraft", "ventilateur", "telecommande", "veilleuses", "modes",
             "netflix", "youtube", "jellyfin", "plex", "spotify", "tele", "chaine", "chaines", "site", "internet",
             "pomodoro", "pomodoros"}                                                                           # 1.0.69
SUITES_TOUR = ("mot de passe", "mots de passe", "mon mot", "mes mots")
DEBUTS_REFUSES = {"de", "du", "des", "d", "que", "qu", "a", "suivant", "suivante", "precedent", "precedente", "dernier", "derniere",
                  "recu", "sur", "en", "envoye", "enregistre", "garde", "affiche", "actuel", "vide", "encore", "prefere", "automatique", "vocal", "prive", "numero", "plein"}
# « mets sur l'écran le dîner est prêt » dit quelque chose ; « mets sur l'écran les papiers » désigne une chose : il faut un verbe
ARTICLES = {"un", "une", "le", "la", "les", "l", "mon", "ma", "mes", "ton", "ta", "tes", "son", "sa", "ses", "notre", "nos", "votre", "vos",
            "leur", "leurs", "ce", "cet", "cette", "ces"}
VERBES_COURANTS = {"est", "sont", "a", "ont", "arrive", "arrivent", "commence", "commencent", "attend", "attendent", "va", "vont",
                   "vient", "viennent", "part", "partent", "chauffe", "refroidit", "brule", "dort", "dorment", "mange", "mangent"}
# « je reviens » est un message, pas un ordre
VERBES_ACTION = (V_MODE | V_STOP_MODE | V_MINUTEUR | V_STOP_MIN | V_MUSIQUE | V_PC) - {"passe", "passer", "reviens"}


def _dit_une_heure(dit, mots):
    """Une heure, un délai, un jour : « dans dix minutes », « à 20 heures », « à huit », « 18:30 », « demain », « tout à l'heure »."""
    if set(mots) & MOTS_TEMPS or re.search(r"\d\s*:\s*\d|\bd[èÈ]s\b", dit):
        return True
    if contient(mots, "une fois", "a noel"):
        return True
    return any(w in ("a", "dans", "vers", "pour") and lire_nombre(mots, i + 1) is not None
               and mots[i + 1] not in ("un", "une") for i, w in enumerate(mots))


def sans_debut_poli(t):
    """La phrase telle quelle, sans « dis Siri », « s'il te plaît »… au début."""
    while True:
        m = RE_POLI_DEBUT.match(t)
        if not m or not t[m.end():].strip():
            return t
        t = t[m.end():]


# 1.0.69 : des mots qui, dans un article dicté, annoncent une autre demande, une condition, un délai, une reprise, une phrase rapportée,
# un calcul ou un fourre-tout : rien n'est ajouté (B69-02). « mais » est à part : sans accents, c'est aussi le maïs.
INTERDITS_COURSES = ((MOTS_ACTION | VERBES_ACTION | MOTS_RAPPORTES | MOTS_TEMPS | (VERBES_COURANTS - {"a"})) - {"nuit", "travail", "vacances", "mais"}) | {
    "liste", "courses", "ecran", "message",
    "active", "eteins", "allume", "supprime", "retire", "enleve", "vide", "appelle", "rappelle", "achete", "prends", "fais", "envoie",
    "lis", "montre", "ouvre", "ferme", "monte", "baisse", "augmente", "cherche", "trouve", "donne", "raconte", "joue", "commande",
    "prepare", "reveille", "ignore", "oublie", "annule", "ajoute", "ajouter", "rajoute", "note", "inscris", "calcule", "convertis",
    "je", "tu", "il", "elle", "on", "nous", "vous", "ils", "elles", "moi", "toi", "lui", "eux", "me", "te", "se", "m", "n", "j", "qui",
    "quoi", "ou", "comme", "comment", "quand", "pourquoi", "faut", "veux", "veut", "voudrais", "peux", "peut", "crois", "pense", "besoin",
    "tout", "tous", "toutes", "rien", "chose", "choses", "quelque", "ca", "cela", "ceci", "ce", "cet", "cette", "ces", "meme", "memes",
    "autre", "autres", "reste", "habitude", "necessaire", "hier", "maintenant",
    "fois", "plus", "moins", "divise", "divises", "divisee", "multiplie", "multiplies", "multipliee", "x", "pourcent", "egal", "egale"}


def _douteux(dit):
    """B69-02 : ce qui est dicté avant « à la liste de courses » porte-t-il autre chose que des articles ?"""
    mots = normaliser(re.sub(r"\bessuie[- ]tout\b", "essuie", dit, flags=re.I))
    if set(mots) & INTERDITS_COURSES or re.search(r"\bmais\b", unicodedata.normalize("NFC", dit), re.I):
        return True
    if any(RE_PAROLE.fullmatch(w) and not w.startswith("souffle") for w in mots) or contient(mots, "pour cent", *SUITES_RAPPORTEES):
        return True
    return any(w == "en" and calculs.est_unite(mots[i + 1:]) for i, w in enumerate(mots))      # « 2 kilos en livres »


def _action_message(texte):
    """« affiche le message : à table » -> le texte à montrer, ou None. `texte` : la phrase brute, ni question ni refus."""
    m = RE_MESSAGE.match(sans_debut_poli(texte))
    if not m:
        return None
    dit = RE_POLI_FIN.sub("", m.group("t")).strip(" ,:")
    cite = dit[:1] in GUILLEMETS
    if cite:                                               # entre guillemets : jusqu'au bout, et une seule citation
        ferme = GUILLEMETS[dit[0]]
        dit = re.sub(r"[\s.]+$", "", dit)
        if len(dit) < 3 or dit[-1] != ferme or set(dit[1:-1]) & set("«»“”\""):
            return None
        dit = dit[1:-1].strip()
    mots = normaliser(dit)
    if not mots or len(dit) > 120:
        return None
    if not cite:
        tous = set(mots)
        if tous & (MOTS_RAPPORTES | VERBES_ACTION | (MOTS_ACTION - {"vacances", "travail", "nuit", "absent"})) \
                or any(RE_PAROLE.fullmatch(w) for w in mots) or contient(mots, *SUITES_RAPPORTEES):
            return None
        if not m.group("deux"):
            if "et" in tous or re.search(r"[,;:.!…()–—]\s*\w", dit) or re.search(r"[«»“”\"]", dit) or _dit_une_heure(dit, mots):
                return None
            if mots[0] in DEBUTS_REFUSES and not dit.lower().startswith("à "):
                return None                                # « le message de Léa », « le message suivant », « en attente »
            if not m.group("m") and (tous & MOTS_TOUR or contient(mots, *SUITES_TOUR) or mots[0] == "tout"
                                     or (mots[0] in ARTICLES and not tous & VERBES_COURANTS)):
                return None
    return ("message", {"texte": dit[0].upper() + dit[1:]})


def _action_jeu(m):
    """1.0.70 : « démarre le serveur Minecraft » (ou « lance Minecraft »), et rien d'autre : ni arrêt, ni commande."""
    if not m or m[0] not in ("demarre", "demarrer", "lance", "lancer", "allume", "allumer", "reveille", "reveiller"):
        return None
    reste = m[2:] if m[1:2] == ["le"] else m[1:]
    return ("jeu_demarrer", {}) if reste in (["serveur", "minecraft"], ["serveur", "de", "minecraft"], ["minecraft"], ["serveur", "de", "jeu"]) else None


def _action_veilleuse(m):
    """« veilleuse », « allume la veilleuse pendant 1 heure », « éteins la veilleuse »."""
    j, arret = 0, False
    if m and m[0] in ("allume", "allumer", "mets", "met", "mettre", "lance", "lancer", "active", "activer"):
        j = 1
    elif m and m[0] in ("eteins", "eteindre", "arrete", "arreter", "coupe", "couper", "stoppe", "desactive"):
        j, arret = 1, True
    if j and m[j:j + 1] and m[j] in ("la", "une"):
        j += 1
    if m[j:j + 1] != ["veilleuse"]:
        return None
    reste = m[j + 1:]
    if not reste:
        return ("veilleuse", {"eteindre": True} if arret else {"minutes": None})
    if arret or reste[0] not in ("pendant", "pour", "durant") or any(w not in VOCAB_DUREE and not w.isdigit() for w in reste[1:]):
        return None
    s = lire_duree(reste[1:])
    return None if s is None else ("veilleuse", {"minutes": s // 60 if s > 0 and s % 60 == 0 else -1})


def intentions(texte):
    """Les intentions reconnues dans `texte` (déjà borné) : liste de (id, détails). Rien n'est exécuté ici.
    Identifiants spéciaux : « negation » (refus ou forme non reconnue d'une action : rien n'est fait), « question »
    (une question qui ne demande aucune lecture connue : rien n'est fait)."""
    m = RE_EQUIPE.match(texte)
    if m:
        return [("agents", {"question": m.group(1)})]
    # 1.0.69 : un calcul ou une conversion, si TOUTE la phrase en est un (« combien » est une question, « plus » un refus : il
    # faut donc regarder avant). Ne change rien à la tour.
    calcul = calculs.repondre(texte)
    if calcul:
        return [("calcul", calcul)]
    mots = _sans_politesse(normaliser(texte))
    if not mots:
        return []
    if tuple(mots) in LECTURES_COURSES:                    # 1.0.69 : « lis la liste de courses »
        return [("courses_lire", {})]
    question = est_question(texte, mots)
    refus = est_refus(mots)
    lu = lectures(mots, question)
    if question or refus:
        return lu or [("question" if question else "negation", {})]
    # 1.0.69 : « mets sur l'écran … » reste une demande de message, même si la phrase finit par « sur la liste de courses »
    articles = None if RE_MESSAGE.match(sans_debut_poli(texte)) else phrase_ajout(RE_POLI_FIN.sub("", sans_debut_poli(texte)), _douteux)
    if articles:
        return [("courses", {"articles": articles})]
    action = _action_message(texte)                        # 1.0.68
    if action:
        return [action]
    for f in (_action_veilleuse, _action_jeu, _action_mode, _action_minuteur_arret, _action_musique, _action_pc):
        action = f(mots)
        if action:
            break
    if action is None:
        action = _action_minuteur(mots, texte)
    if action:
        return [action]
    if set(mots) & MOTS_ACTION:
        if lu and RE_AFFICHE.match(texte):
            return lu                                      # « affiche la météo » : une lecture, comme avant
        return [("negation", {})]                          # ressemble à une action, sans forme reconnue : rien
    return lu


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
        self._questions = {}                 # "j:<id>" ou "session" -> instants (monotone) des questions de l'heure
        self._messages = {}                  # 1.0.68 : id du jeton -> instant (monotone) de son dernier message affiché
        self._veilleuses = {}                # A68-05 : id du jeton -> instants de ses allumages de la veilleuse
        self._lumiere = []                   # B68-02 : allumages par jeton comptés pour la nuit (voir _compter_nuit)
        self._jeux = {}                      # 1.0.70 : id du jeton -> instant (monotone) de sa dernière demande de démarrage
        self._creations = {}                 # A61-06 : id du jeton -> instants des minuteurs créés dans la minute
        self._mes_minuteurs = set()          # A61-06 : minuteurs créés par un raccourci (en mémoire : prudent au redémarrage)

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
        with self.lock:
            self._compter_nuit()

    def _compter_nuit(self):
        """(sous self.lock) B68-02 : ce que les jetons ont pris de la nuit : (allumages, secondes de lumière). Une entrée :
        {"id" de la veilleuse, "nuit" (allumée de nuit), "debut" de sa lumière de nuit ou None, "fin", "vive", "reglee"}. Elle est
        oubliée quand la nuit RÉGLÉE où elle a compté est finie ; si seule la nuit d'un mode était en cours, après 12 heures : un
        jeton qui quitte et remet le mode Nuit ne remet donc rien à zéro."""
        if not self._lumiere:
            return 0, 0
        t, maison = self.sys.monotonic(), self.hub.maison
        nuit, reglee = maison.nuit()["en_cours"], maison.nuit(modes=False)["en_cours"]
        v = self.hub.ecran_vivant.veilleuse
        for e in self._lumiere:
            if e["vive"] and (v is None or v["id"] != e["id"] or t >= e["fin"]):
                e["vive"], e["fin"] = False, min(t, e["fin"])       # éteinte ou remplacée avant l'heure : le reste est rendu
            if nuit and e["vive"] and e["debut"] is None:
                e["debut"], e["reglee"] = t, reglee                 # allumée avant la nuit : sa lumière compte à partir de là
        self._lumiere = [e for e in self._lumiere if e["vive"] or (e["debut"] is not None and (
            reglee and t - e["debut"] < 86400 if e["reglee"] else t - e["debut"] < NUIT_MODE_S))]
        return (sum(e["nuit"] for e in self._lumiere),
                sum(max(0, min(t, e["fin"]) - e["debut"]) for e in self._lumiere if e["debut"] is not None))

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
                                     "mets la musique", "réveille mon PC", "affiche le message : à table", "veilleuse",
                                     "ajoute du lait à la liste de courses", "combien font 12 fois 7",
                                     "quelle heure est-il"]}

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
        A61-04 : le jeton est comparé D'ABORD. Un jeton valide passe quel que soit le verrou (client ou canal) : les
        verrous ne s'appliquent qu'aux jetons faux (un appareil hostile ne coupe pas Siri à Justin). Le débit par jeton
        et par client reste. Inconnu, révoqué, mal formé ou absent : même texte, même code, même chemin de calcul.
        A61-08 : l'en-tête doit valoir EXACTEMENT « Bearer ydzr_<43 caractères> » (aucun espace en trop)."""
        client = str(ctx.get("client") or "?")[:64]
        canal = authmod.canal_de(ctx)
        canal = canal if canal in authmod.CANAUX else "reseau"
        cle = "%s:%s" % (canal, client)
        valide = isinstance(entete, str) and len(entete) <= 256 and bool(RE_ENTETE.fullmatch(entete))
        h = empreinte(entete[7:] if valide else PREFIXE + "_" * 43)     # toujours un calcul d'empreinte
        trouve = None
        with self.lock:
            for e in self._lire():                             # toutes les comparaisons sont faites (pas de sortie)
                if hmac.compare_digest(h, e["empreinte"]) and valide:
                    trouve = e
        if trouve is None:
            attente = self.limiteur.wait(cle, canal)
            if attente:
                self._journal_refus("429", "Raccourci : trop d'essais, demande refusée", action, ctx, "verrou")
                raise erreur(429, "Trop d'essais ratés depuis cet appareil : réessaie dans %d s." % attente,
                             "trop_essais", attente_s=attente)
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
        if action == "parler":
            out = self.parler(b.get("texte"), az.permissions, "raccourci:" + az.id, az)
        else:
            out = self.executer(action, b, "raccourci:" + az.id, az)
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
        out = self.parler(b.get("texte"), IDS_PERMISSIONS, "parler:" + client, None)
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

    def executer(self, action, b, client, az=None):
        """Une action de la liste fermée, avec un corps JSON déjà vérifié champ par champ. Renvoie {ok, texte, _journal}.
        `az` : l'Autorisation du jeton (None : session ou écran, tous les droits)."""
        hub = self.hub
        perms = az.permissions if az is not None else IDS_PERMISSIONS
        if action == "etat":
            return self._rep(self.phrase_etat(perms), "état de la tour")
        if action == "mode":
            mode, duree = b.get("mode"), b.get("duree")
            if mode == "vacances" and az is not None:
                # 1.0.63 : Vacances éteint l'écran et change les alertes pour des jours : seulement depuis l'interface
                raise erreur(403, "Le mode Vacances se lance seulement depuis l'interface de la tour : rien n'a été fait.",
                             "vacances_interface")
            if az is not None and hub.modes.actif() == "vacances":
                # A63-01 : un jeton ne défait jamais le mode Vacances (« bonne nuit », « mode normal »…)
                raise erreur(403, "Le mode Vacances se quitte depuis l'interface de la tour : rien n'a été fait.",
                             "vacances_interface")
            try:
                r = hub.modes.agir({"mode": mode, "duree": duree} if duree is not None else {"mode": mode}, client=client,
                                   par=("ecran",) if az is None else origine_jeton(az))      # 1.0.71 (A71-15)
            except ApiError as ex:
                raise erreur(ex.status, ex.message, ex.code)
            self._publier()
            from .modes import NOMS
            if r["actif"] == "normal":
                return self._rep("Retour au mode normal.", "mode normal", mode="normal")
            quand = {"1h": " pour 1 heure", "2h": " pour 2 heures", "3h": " pour 3 heures", "4h": " pour 4 heures",
                     "7h": " jusqu'à 7 heures"}.get(r.get("duree"), "")
            return self._rep("Mode %s activé%s." % (NOMS[r["actif"]], quand), "mode %s" % NOMS[r["actif"]],
                             mode=r["actif"])
        if action == "minuteur":
            m = b.get("minutes")
            if not entier(m, 1, 1440):
                raise erreur(400, "« minutes » : un nombre entier de 1 à 1440 (24 heures).", "minutes")
            return self._minuteur(m * 60, b.get("nom"), client, az)
        if action == "minuteur_arreter":
            return self._minuteur_arreter(client, az)
        if action == "musique":
            c = b.get("commande")
            if not isinstance(c, str) or c not in COMMANDES_MUSIQUE:
                raise erreur(400, "« commande » : lecture, pause ou suivant.", "commande")
            return self._musique(c)
        if action == "reveiller_pc":
            return self._reveiller_pc(az)
        if action == "message":
            return self._message(b.get("texte"), b.get("minutes"), client, az)
        if action == "veilleuse":
            if "eteindre" in b and (b["eteindre"] is not True or "minutes" in b):
                raise erreur(400, "« eteindre » vaut vrai, sans « minutes ».", "eteindre")
            return self._veilleuse(b.get("minutes"), b.get("eteindre") is True, client, az)
        if action == "courses":
            return self._courses([{"nom": b.get("article"), "quantite": b.get("quantite")}], client)
        if action == "jeu_demarrer":
            return self._jeu_demarrer(az)
        if action == "routine":                                # 1.0.71 : seulement une routine marquée ; jamais par « Parler à la tour »
            try:
                texte = hub.routines.par_jeton(b.get("nom"), az.id if az is not None else "?", ("ecran",) if az is None else origine_jeton(az))
            except ApiError as ex:
                raise erreur(ex.status, ex.message, ex.code)
            self._publier()
            return self._rep(texte, "routine lancée")
        raise erreur(404, "Action inconnue.", "inconnu")

    def _jeu_demarrer(self, az=None):
        """1.0.70 : la seule chose que permet « jeux »."""
        if az is not None:
            with self.lock:
                t, d = self.sys.monotonic(), self._jeux.get(az.id)
                if d is not None and t - d < MESSAGE_JETON_S:
                    raise erreur(429, "Une demande par minute : le serveur met un moment à démarrer.", "trop_vite")
                self._jeux = {k: v for k, v in self._jeux.items() if t - v < MESSAGE_JETON_S}
                self._jeux[az.id] = t
        try:
            lance = self.hub.jeux.demarrer("par Siri" if az is not None else "depuis « Parler à la tour »")
        except ApiError as ex:
            raise erreur(ex.status, ex.message, ex.code)
        self._publier()
        return self._rep("Le serveur Minecraft démarre : il sera prêt dans une minute." if lance else "Le serveur Minecraft tourne déjà.",
                         "démarrage du serveur Minecraft" if lance else "serveur Minecraft déjà démarré")

    def _minuteurs_raccourci(self):
        """(sous self.lock) identifiants des minuteurs créés par un raccourci et toujours en cours."""
        en_cours = {m["id"] for m in self.hub.horloge.status()["minuteurs"]}
        self._mes_minuteurs &= en_cours
        return self._mes_minuteurs

    def _minuteur(self, duree_s, nom, client, az=None):
        """A61-06 : un jeton : une minute au moins, 6 créations par minute, 10 minuteurs actifs créés par raccourci au
        plus (horloge.py en borne déjà 3 en tout). Les minuteurs créés par un raccourci sont notés : un jeton n'annule
        qu'eux. La session (ou l'écran) garde tous les droits."""
        if nom is not None and not isinstance(nom, str):
            raise erreur(400, "« nom » : un texte de %d caractères au plus." % NOM_MAX, "nom")
        if az is not None:
            if duree_s < MINUTEUR_MIN_JETON:
                raise erreur(400, "Un minuteur dure au moins une minute.", "duree")
            with self.lock:
                t = self.sys.monotonic()
                l = self._creations.setdefault(az.id, [])
                l[:] = [x for x in l if t - x < 60]
                if len(l) >= MINUTEURS_PAR_MIN:
                    raise erreur(429, "Trop de minuteurs d'un coup : attends une minute.", "trop_vite")
                if len(self._minuteurs_raccourci()) >= MINUTEURS_RACCOURCI:
                    raise erreur(409, "Déjà %d minuteurs lancés par des raccourcis." % MINUTEURS_RACCOURCI, "plein")
                l.append(t)
        corps = {"action": "minuteur", "duree_s": duree_s}
        if nom:
            corps["nom"] = nom[:NOM_BRUT_MAX]
        avant = {m["id"] for m in self.hub.horloge.status()["minuteurs"]}
        try:
            etat, _ = self.hub.horloge.agir(corps, client=client)
        except ApiError as ex:
            raise erreur(ex.status, ex.message, ex.code)
        if az is not None:
            with self.lock:
                self._mes_minuteurs |= {m["id"] for m in etat["minuteurs"]} - avant
        self._publier()
        nom_garde = next((m["nom"] for m in reversed(etat["minuteurs"])), "")
        return self._rep("Minuteur%s de %s lancé." % (" « %s »" % nom_garde if nom_garde else "", dire_duree(duree_s)),
                         "minuteur de %s" % dire_duree(duree_s))

    def _minuteur_arreter(self, client, az=None):
        """Sonnerie d'un MINUTEUR en cours : arrêtée. Jamais celle d'un réveil par un jeton (A61-06). Sinon, le dernier
        minuteur : pour un jeton, seulement parmi ceux qu'un raccourci a lancés."""
        h = self.hub.horloge
        st = h.status()
        son = st.get("sonnerie")
        try:
            if son and (az is None or son.get("type") == "minuteur"):
                h.agir({"action": "arreter", "id": son["id"]}, client=client)
                self._publier()
                return self._rep("Sonnerie arrêtée.", "sonnerie arrêtée")
            mins = st.get("minuteurs") or []
            if az is not None:
                with self.lock:
                    miens = self._minuteurs_raccourci()
                mins = [m for m in mins if m["id"] in miens]
            if not mins:
                if son:
                    return self._rep("C'est un réveil qui sonne : arrête-le sur la tour ou dans l'app.", "réveil non arrêté",
                                     ok=False)
                return self._rep("Aucun minuteur lancé par un raccourci." if az is not None else "Aucun minuteur en cours.",
                                 "aucun minuteur", ok=False)
            dernier = mins[-1]
            h.agir({"action": "minuteur_annuler", "id": dernier["id"]}, client=client)
        except ApiError as ex:
            raise erreur(ex.status, ex.message, ex.code)
        with self.lock:
            self._mes_minuteurs.discard(dernier["id"])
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

    def _message(self, texte, minutes, client, az=None):
        """1.0.68 : un texte sur l'écran de la tour. Un jeton : un message par minute, et jamais de réveil de l'écran (l'option
        n'existe pas ici : `reveil_permis` reste faux). La réponse et le journal ne reprennent pas le texte."""
        if az is not None:
            with self.lock:
                t, d = self.sys.monotonic(), self._messages.get(az.id)
                if d is not None and t - d < MESSAGE_JETON_S:
                    raise erreur(429, "Un message par minute : réessaie dans un instant.", "trop_vite")
                self._messages = {k: v for k, v in self._messages.items() if t - v < MESSAGE_JETON_S}
                self._messages[az.id] = t                  # pris avant d'essayer : deux appels en même temps ne passent pas
        corps = {"action": "message", "texte": texte}
        if minutes is not None:
            corps["minutes"] = minutes
        try:
            _, plus = self.hub.ecran_vivant.agir(corps, client=client, par="siri" if az is not None else "interface",
                                                   jeton=az.id if az is not None else None)
        except ApiError as ex:
            if az is not None:                             # refusé : rien n'est affiché, la minute est rendue
                with self.lock:
                    self._messages.pop(az.id, None)
            raise erreur(ex.status, ex.message, ex.code)
        self._publier()
        if plus["ecran_absent"]:
            return self._rep("Message gardé : l'écran de la tour ne répond pas pour l'instant.", "message sur l'écran")
        return self._rep("C'est affiché sur l'écran de la tour." if plus["affiche"] else
                         "Message gardé : l'écran le montrera quand il sera allumé et libre.", "message sur l'écran")

    def veilleuse_par(self, a, qui):
        """1.0.71 (B71-08, routines.py) : la veilleuse d'une routine que Justin n'a pas lancée lui-même : mêmes budgets qu'un jeton, 60 minutes
        au plus, à la teinte et à la force que Justin a choisies. `qui` : un jeton, ou une sorte de cause."""
        self._veilleuse(max(m for m in VEILLEUSE_JETON if m <= max(a["minutes"], min(VEILLEUSE_JETON))), False, None, Autorisation(qui, "", ()),
                        {"teinte": a["teinte"], "intensite": a["intensite"]})

    def _veilleuse(self, minutes, eteindre, client, az=None, plus=None):
        """1.0.68 : la seule chose que la permission « ecran » permet. Elle allume l'écran, même la nuit. A68-05 : par un jeton,
        15, 30 ou 60 minutes, quatre allumages par heure. B68-02 : la nuit, un budget PROPRE aux jetons (4 allumages et 2 heures de
        lumière par nuit, tous jetons confondus) ; jamais celui des minuteurs et de « Réveiller l'écran » (horloge.py)."""
        corps = {"action": "veilleuse_arreter"} if eteindre else dict({"action": "veilleuse"}, **(plus or {}))
        if minutes is not None:
            corps["minutes"] = minutes
        with self.lock:                                    # compter puis allumer d'un seul tenant : deux appels ne se croisent pas
            compte = az is not None and not eteindre
            if compte:
                if minutes is not None and (type(minutes) is not int or minutes not in VEILLEUSE_JETON):
                    raise erreur(400, "Par un raccourci, la veilleuse dure 15, 30 ou 60 minutes.", "minutes")
                t, duree = self.sys.monotonic(), (minutes or VEILLEUSE_DEFAUT) * 60
                l = [x for x in self._veilleuses.get(az.id, []) if t - x < VEILLEUSES_S]
                if len(l) >= VEILLEUSES_MAX:
                    raise erreur(429, "Déjà %d fois cette heure-ci : allume la veilleuse depuis l'appli." % VEILLEUSES_MAX, "trop_vite")
                nuit = bool(self.hub.maison.nuit()["en_cours"])
                fois, lumiere = self._compter_nuit()
                if nuit and (fois >= VEILLEUSES_NUIT or lumiere + duree > LUMIERE_NUIT_S):
                    raise erreur(429, "La veilleuse a assez servi par raccourci cette nuit : allume-la depuis l'appli.", "nuit")
            try:
                etat, _ = self.hub.ecran_vivant.agir(corps, client=client)
            except ApiError as ex:
                raise erreur(ex.status, ex.message, ex.code)
            if compte:
                self._veilleuses[az.id] = l + [t]
                self._lumiere.append({"id": etat["veilleuse"]["id"], "nuit": nuit, "debut": t if nuit else None, "fin": t + duree,
                                      "vive": True, "reglee": nuit and bool(self.hub.maison.nuit(modes=False)["en_cours"])})
                self._compter_nuit()                       # celle qu'elle remplace s'arrête ici
        self._publier()
        if eteindre:
            return self._rep("Veilleuse éteinte.", "veilleuse éteinte")
        return self._rep("Veilleuse allumée pour %s." % dire_duree((minutes or 30) * 60), "veilleuse allumée")

    def _courses(self, articles, client):
        """1.0.69 : la réponse nomme les articles gardés (nettoyés et bornés), le journal non."""
        try:
            neufs, deja, coches = self.hub.courses.ajouter_plusieurs(articles, client=client)
        except ApiError as ex:
            raise erreur(ex.status, ex.message, ex.code)
        self._publier()
        n = neufs + deja
        # B69-05 : un article déjà là n'est pas touché ; s'il est coché, il faut le dire
        suite = "" if not coches else " Il est coché : décoche-le sur la page Courses pour le racheter." if coches == 1 and n == 1 else \
            " %d coché%s : décoche sur la page Courses ce qu'il faut racheter." % (coches, "s" * (coches > 1))
        if deja == n:
            t = "C'est déjà sur la liste de courses." if n == 1 else "Ils sont déjà sur la liste de courses."
        elif deja:
            t = "C'est noté : %d article%s de plus sur la liste de courses, %d y étai%s déjà." % (neufs, "s" * (neufs > 1), deja, "ent" if deja > 1 else "t")
        else:
            t = "C'est noté sur la liste de courses." if n == 1 else "C'est noté : %d articles sur la liste de courses." % n
        return self._rep(t + suite, "liste de courses")

    def phrase_courses(self):
        l = [x for x in self.hub.courses.status()["articles"] if not x["coche"]]
        if not l:
            return "La liste de courses est vide."
        noms = ["%s%s" % (nettoyer_nom(x["nom"], 60), " (%s)" % x["quantite"] if x["quantite"] else "") for x in l]
        reste = len(l) - 12
        return "%d article%s à acheter : %s%s." % (len(l), "s" * (len(l) > 1), ", ".join(noms[:12]),
                                                   " et %d autre%s" % (reste, "s" * (reste > 1)) if reste > 0 else "")

    def _reveiller_pc(self, az=None):
        try:
            self.hub.wol.wake("pc", origine=("ecran",) if az is None else origine_jeton(az))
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

    def phrase_mode(self):
        m = self.hub.modes.status()
        if m["actif"] == "normal":
            return "Mode normal."
        reste = m.get("reste_s")
        return "Mode %s%s." % (m["nom"], " encore %s" % dire_duree(max(60, reste // 60 * 60))
                               if isinstance(reste, int) and reste > 0 else "")

    def phrase_etat(self, permissions=IDS_PERMISSIONS):
        """A61-05 : le mode actif (Absent = maison vide) n'est dit qu'à un appelant qui a AUSSI la permission « mode »."""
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
        if "mode" in permissions:
            try:
                if hub.modes.actif() != "normal":
                    phrase += " " + self.phrase_mode()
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

    def parler(self, texte, permissions, client, az=None):
        """Comprend une phrase et, si elle est reconnue ET permise, exécute UNE action. Renvoie {ok, texte, compris,
        intention, _journal} ; jamais le texte reçu. En cas de doute, rien n'est fait (A61-01)."""
        if not isinstance(texte, str) or not texte.strip():
            return self._rep("Dis-moi quelque chose, par exemple %s." % EXEMPLES_PHRASES[0], "phrase vide", ok=False,
                             compris=False, intention=None)
        if len(texte) > TEXTE_MAX:
            return self._rep("C'est trop long : %d caractères au plus. Rien n'a été fait." % TEXTE_MAX, "phrase trop longue",
                             ok=False, compris=False, intention=None)
        texte = RE_SALE.sub(" ", texte)
        li = intentions(texte)
        if not li or li[0][0] == "negation":
            return self._rep(self.pas_compris() + " Rien n'a été fait.", "phrase non comprise", ok=False, compris=False,
                             intention=None)
        if li[0][0] == "question":
            return self._rep("C'est une question : je n'agis pas sur une question. Pour agir, dis par exemple %s."
                             % EXEMPLES_PHRASES[0], "question sans réponse", ok=False, compris=False, intention=None)
        if len(li) > 1:
            return self._rep("Une seule chose à la fois, s'il te plaît : rien n'a été fait.", "plusieurs demandes",
                             ok=False, compris=False, intention=None)
        ident, det = li[0]
        besoin = {"aide": "parler", "heure": "parler", "meteo": "parler", "etat": "etat", "donnees": "etat",
                  "mode": "mode", "mode_question": "mode", "minuteur": "minuteur", "minuteur_arreter": "minuteur",
                  "musique": "musique", "reveiller_pc": "reveiller_pc", "agents": "agents", "message": "message",
                  "veilleuse": "ecran", "calcul": "parler", "courses": "courses", "courses_lire": "courses",
                  "jeu_demarrer": "jeux"}[ident]
        if besoin not in permissions:
            return self._rep("Ce raccourci n'a pas le droit de faire ça (%s) : rien n'a été fait." % NOMS_PERMISSIONS[besoin],
                             "%s non permis" % ident.replace("_", " "), ok=False, compris=True, intention=ident)
        try:
            out = self._agir_phrase(ident, det, client, az, permissions)
        except ApiError as ex:
            msg = ex.extra.get("texte") if isinstance(ex.extra.get("texte"), str) else ex.message
            return self._rep(msg, "%s refusé" % ident.replace("_", " "), ok=False, compris=True, intention=ident)
        out.setdefault("compris", True)
        out.setdefault("intention", ident)
        return out

    def _agir_phrase(self, ident, det, client, az, permissions):
        if ident == "aide":
            return self._rep("Je comprends : un mode (cinéma, nuit, absent, travail, normal), un minuteur, « arrête le minuteur », "
                             "« comment va la tour », « combien de données », la musique, « réveille mon PC », "
                             "« affiche le message : à table », « veilleuse », « ajoute du lait à la liste de courses », "
                             "un calcul ou une conversion, l'heure et la météo.", "aide")
        if ident == "calcul":                                  # 1.0.69 : recomposé par calculs.py, jamais le texte dicté
            return self._rep(det["texte"], "calcul", ok=det["ok"])
        if ident == "courses":
            return self._courses(det["articles"], client)
        if ident == "courses_lire":
            return self._rep(self.phrase_courses(), "liste de courses lue")
        if ident == "heure":
            return self._rep(self.phrase_heure(), "heure")
        if ident == "meteo":
            return self._rep(self.phrase_meteo(), "météo")
        if ident == "etat":
            return self._rep(self.phrase_etat(permissions), "état de la tour")
        if ident == "donnees":
            return self._rep(self.phrase_donnees(), "données 4G")
        if ident == "mode_question":
            return self._rep(self.phrase_mode(), "mode actuel")
        if ident == "mode":
            permises = DUREES_PHRASE.get(det["mode"], ("1h", "3h", "7h"))
            if det["mode"] == "travail" and det["duree"] is None:
                det = dict(det, duree="2h")          # 1.0.63 : « mode travail » seul : 2 heures (la réponse le dit)
            if det["duree"] == "autre" or (det["duree"] is not None and det["duree"] not in permises):
                if det["mode"] == "travail":
                    return self._rep("Pour le mode Travail, je sais : 1, 2 ou 4 heures. Rien n'a été fait.",
                                     "durée de mode impossible", ok=False)
                return self._rep("Pour un mode, je sais : 1 heure, 3 heures, ou jusqu'à 7 heures. Rien n'a été fait.",
                                 "durée de mode impossible", ok=False)
            return self.executer("mode", {k: v for k, v in det.items() if v is not None}, client, az)
        if ident == "minuteur":
            d = det["duree_s"]
            mini = MINUTEUR_MIN_JETON if az is not None else 1
            if d is None or d < mini or d > 24 * 3600:
                return self._rep("Durée impossible : de %s à 24 heures. Rien n'a été fait."
                                 % ("1 minute" if az is not None else "1 seconde"), "durée de minuteur impossible", ok=False)
            return self._minuteur(d, det["nom"] or None, client, az)
        if ident == "minuteur_arreter":
            return self._minuteur_arreter(client, az)
        if ident == "jeu_demarrer":
            return self._jeu_demarrer(az)
        if ident == "musique":
            return self._musique(det["commande"])
        if ident == "reveiller_pc":
            return self._reveiller_pc(az)
        if ident == "message":
            return self._message(det["texte"], None, client, az)
        if ident == "veilleuse":
            m = det.get("minutes")
            if az is not None and m is not None and m not in VEILLEUSE_JETON:
                return self._rep("Par Siri, la veilleuse dure 15 minutes, 30 minutes ou 1 heure. Rien n'a été fait.",
                                 "durée de veilleuse impossible", ok=False)
            if m is not None and not 15 <= m <= 480:
                return self._rep("La veilleuse dure de 15 minutes à 8 heures. Rien n'a été fait.", "durée de veilleuse impossible",
                                 ok=False)
            return self._veilleuse(m, det.get("eteindre") is True, client, az)
        if ident == "agents":
            return self._demander_equipe(det["question"], az)
        return self._rep(self.pas_compris(), "phrase non comprise", ok=False, compris=False)

    def _equipe_occupee(self):
        """A61-03 : une question dictée ne doit jamais faire sauter une mission programmée : équipe au travail, ou mission
        programmée dans les 15 minutes -> occupée."""
        ag = self.hub.agents
        try:
            with ag.lock:
                if ag.mission and ag.mission.get("etat") == "travaille":
                    return True
                if any(r.get("etat") == "travaille" for r in ag.runs.values()):
                    return True
            now = self.sys.now()
            for p in ag.programmes_publics():
                if isinstance(p.get("prochain"), int) and 0 <= p["prochain"] - now <= OCCUPEE_AVANT_S:
                    return True
        except Exception:
            return True
        return False

    def _budget_jour(self, prendre):
        """A61-03 : plafond PERSISTANT des questions dictées par jeton (12 par jour, tous jetons confondus)."""
        jour = time.strftime("%Y-%m-%d", time.localtime(self.sys.now()))
        d = self.state.get(CLE_QUESTIONS)
        n = d.get("n") if isinstance(d, dict) and d.get("jour") == jour and entier(d.get("n"), 0, 10 ** 6) else 0
        if n >= QUESTIONS_JOUR:
            return False
        if prendre:
            self.state.set(CLE_QUESTIONS, {"jour": jour, "n": n + 1})
        return True

    def _demander_equipe(self, question, az=None):
        """« Demande à l'équipe … » : une mission d'équipe (agents en lecture seule), réponse en notification.
        A61-03 : la question n'est jamais publiée (libellé fixe) et n'arrive au modèle qu'entre les marqueurs de données.
        Budgets : par jeton (2 par heure) et 12 par jour pour tous les jetons (persistant) ; la session a le sien
        (4 par heure) : un jeton volé ne prive pas Justin."""
        if not self._agents_prets():
            return self._rep("Les agents ne sont pas prêts : donne-leur un cerveau dans Réglages › Agents.",
                             "agents pas prêts", ok=False)
        from .agents import nettoyer
        q = " ".join(nettoyer(question or "", QUESTION_MAX).split())
        if len(q) < 3:
            return self._rep("Dis ta question juste après « demande à l'équipe ».", "question vide", ok=False)
        mono = self.sys.monotonic()
        with self.lock:
            cle = ("j:" + az.id) if az is not None else "session"
            plafond = QUESTIONS_JETON if az is not None else QUESTIONS_MAX
            l = self._questions.setdefault(cle, [])
            l[:] = [x for x in l if mono - x < QUESTIONS_FENETRE]
            if len(l) >= plafond:
                return self._rep("Déjà %d questions à l'équipe cette heure-ci : réessaie plus tard." % plafond,
                                 "trop de questions", ok=False)
            if az is not None and not self._budget_jour(False):
                return self._rep("Assez de questions dictées pour aujourd'hui (%d) : réessaie demain." % QUESTIONS_JOUR,
                                 "trop de questions aujourd'hui", ok=False)
            if self._equipe_occupee():
                return self._rep("L'équipe est occupée, réessaie plus tard.", "équipe occupée", ok=False)
            try:
                self.hub.agents.lancer_mission("Question dictée à Siri" if az is not None else "Question posée à la tour",
                                               notifier=True, question=q)
            except ApiError as ex:
                return self._rep("L'équipe est occupée, réessaie plus tard." if ex.status == 409 else ex.message,
                                 "question à l'équipe refusée", ok=False)
            l.append(mono)
            if az is not None:
                self._budget_jour(True)
        return self._rep("C'est lancé, la réponse arrivera en notification.", "question à l'équipe")

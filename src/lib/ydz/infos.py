"""Flash info (1.0.49) : les titres du jour, lus par une voix entre deux morceaux de la musique de fond.

Le démon ne parle pas et ne joue aucun son : il va seulement chercher les TITRES d'un flux d'actualités, les garde
en mémoire et les donne à l'interface (ui/js/musique.js), qui fait le flash là où la musique joue (l'appareil, ou
l'écran de la tour).

  Réglages PERSISTÉS (état de la tour, écrits seulement s'ils changent) : actif (éteint par défaut), source (clé
  d'une liste FERMÉE), tous_les (un flash tous les N morceaux), nombre (titres par flash).
  Titres : en MÉMOIRE seulement (aucune écriture disque par récupération).

1.0.74 : « entre » (entre deux morceaux ; vrai au départ, comme avant) et « fixe » : un flash à heure fixe, matin et soir, éteints au
départ. À l'heure dite, l'écran de la tour lit les titres (commande « flash_seul » de musique.py) : la musique n'est ni lancée ni coupée.
Jamais pendant la nuit de l'écran, le mode Invités, une sonnerie, ni les modes Nuit, Absent, Cinéma et Vacances. L'heure passée se rattrape
5 minutes, jamais plus ; rien n'est écrit au passage de l'heure. Les titres suivent la MÊME cadence qu'avant (une récupération par demi-heure
au plus, toutes causes confondues) : les deux flashs du jour ajoutent au plus deux récupérations quand personne n'écoute de musique, et le
total ne dépasse jamais ce que la 1.0.49 fait en jouant de la musique. En économie de données, ils lisent les titres déjà là, ou se taisent.

Sécurité — c'est la tour (root) qui contacte un site :
  - les adresses sont écrites ICI, en dur, en HTTPS ; le client ne choisit qu'une clé de la liste (jamais une
    adresse, un hôte ou un chemin) ;
  - requête par Systeme.http_brut (comme majydz.py : certificat vérifié, IPv4, réponse plafonnée, aucune
    redirection suivie d'office) ; chaque redirection est vérifiée ici : HTTPS, même domaine que la source (ou son
    « www. »), port 443, trois au plus ;
  - au plus une récupération à la fois, dans un fil à part : /api/etat et /api/infos ne l'attendent jamais ;
  - cadence bornée : 30 min entre deux réussites, 5 min après un échec, 60 s au moins entre deux tentatives
    quelles qu'elles soient (« actualiser » compris) ;
  - rien n'est demandé tant que la fonction est éteinte ou que personne n'écoute de musique ;
  - le XML est une donnée hostile : refus de toute déclaration de type ou d'entité (avant analyse), profondeur et
    nombre d'éléments bornés, 20 titres au plus, chaque titre réduit à du texte nettoyé de 200 caractères au plus ;
  - rien de ce qui vient du flux ne va dans un journal, un fichier ou une commande ; les messages d'erreur sont des
    phrases fixes, choisies par catégorie.
"""
import html
import re
import threading
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlsplit

from .core import ApiError
from .horloge import JOURS, RE_HEURE
from .majydz import hote_autorise
from .routines import Garde, echeance

CLE = "infos_flash"
# Liste FERMÉE des sources : clé -> (nom affiché, adresse du flux). Rien d'autre n'est jamais contacté.
SOURCES = {
    "franceinfo": ("franceinfo", "https://www.francetvinfo.fr/titres.rss"),
    "lemonde": ("Le Monde", "https://www.lemonde.fr/rss/une.xml"),
    "france24": ("France 24", "https://www.france24.com/fr/rss"),
}
ORDRE = ("franceinfo", "lemonde", "france24")
SOURCE_DEFAUT = "franceinfo"
TOUS_LES = (2, 10, 3)            # bornes et valeur par défaut : un flash tous les N morceaux
NOMBRE = (1, 5, 3)               # titres lus par flash

FIXES = {"matin": "08:00", "soir": "19:30"}      # 1.0.74 : heures proposées, éteintes
FIXE_VERIF_S, FIXE_PATIENCE_S = 5, 45            # coup d'œil à l'heure ; attente des titres avant de lire ceux qu'on a
SILENCE = ("nuit", "absent", "cinema", "vacances")

TAILLE_MAX = 512 * 1024          # octets d'un flux, au plus
DELAI = 8                        # secondes (connexion, puis chaque lecture)
ECHEANCE = 30                    # secondes au total pour lire un flux (A52-03)
MAX_REDIRECTIONS = 3
APRES_REUSSITE = 30 * 60         # une récupération toutes les 30 min au plus
APRES_ECHEC = 5 * 60             # une tentative toutes les 5 min au plus après un échec
ENTRE_DEUX = 60                  # jamais deux tentatives à moins de 60 s (« actualiser » compris)
ECOUTE_S = 10 * 60               # « quelqu'un écoute » : un appareil qui joue l'a dit il y a moins de 10 min
TITRES_MAX = 20
TITRE_MAX = 200
PROFONDEUR_MAX = 24
ELEMENTS_MAX = 40000
ENTETES = {"User-Agent": "YDZ-OS",
           "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8"}

# Messages FIXES par catégorie (jamais un texte venu du réseau)
ERREURS = {
    "injoignable": "Site injoignable.",
    "redirection": "Redirection refusée (autre site).",
    "http": "Réponse inattendue du site.",
    "taille": "Flux trop volumineux.",
    "interdit": "Flux refusé (déclaration interdite).",
    "format": "Flux illisible (format inattendu).",
    "vide": "Aucun titre dans le flux.",
}

# Nettoyage d'un titre (même esprit que agents.nettoyer) : contrôles, marques de direction, invisibles retirés,
# chevrons et caractères de balisage neutralisés.
INTERDITS = ((0x00, 0x1F), (0x7F, 0x9F), (0xAD, 0xAD), (0x061C, 0x061C), (0x115F, 0x1160), (0x200B, 0x200F),
             (0x2028, 0x202E), (0x2060, 0x2069), (0x3164, 0x3164), (0xD800, 0xDFFF), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0),
             (0xE0000, 0xE007F))
RE_CTRL = re.compile("[" + "".join("%s-%s" % (re.escape(chr(de)), re.escape(chr(a))) for de, a in INTERDITS) + "]")
REMPLACE = str.maketrans({"<": "‹", ">": "›", '"': "”", "`": "ˋ", "\\": "/"})
RE_SCRIPT = re.compile(r"<(script|style)\b[^>]*>.*?(?:</\1\s*>|$)", re.I | re.S)
RE_BALISE = re.compile(r"<[^>]{0,400}>")
RE_BLANCS = re.compile(r"\s+")
RE_DECL = re.compile(rb"<!\s*(doctype|entity|element|attlist|notation)", re.I)


def entier(v, lo, hi):
    """Entier Python exact (ni booléen, ni décimal, ni texte) dans [lo, hi]."""
    return type(v) is int and lo <= v <= hi


def hotes_source(cle):
    """Hôtes permis pour une source : son hôte et son jumeau avec ou sans « www. »."""
    h = urlsplit(SOURCES[cle][1]).hostname
    nu = h[4:] if h.startswith("www.") else h
    return (nu, "www." + nu)


def nettoyer_titre(brut):
    """Texte d'un titre -> texte simple sûr (200 caractères au plus), ou « » s'il ne reste rien."""
    if not isinstance(brut, str):
        return ""
    t = brut[:4000]                                   # borne AVANT toute expression régulière
    t = RE_BALISE.sub(" ", RE_SCRIPT.sub(" ", t))     # titre en HTML (Atom type="html", CDATA)
    t = html.unescape(t)                              # &amp; &eacute; &#8217; … (une seule fois)
    t = RE_BALISE.sub(" ", RE_SCRIPT.sub(" ", t))     # balises qui n'apparaissent qu'une fois décodées
    t = RE_BLANCS.sub(" ", t)                         # retours à la ligne, tabulations -> une espace
    t = RE_CTRL.sub("", t).translate(REMPLACE)
    t = RE_BLANCS.sub(" ", t).strip()
    if len(t) > TITRE_MAX:
        t = t[:TITRE_MAX - 1].rstrip() + "…"
    return t


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


class FluxRefuse(Exception):
    def __init__(self, categorie):
        Exception.__init__(self, categorie)
        self.categorie = categorie


def analyser(octets):
    """Octets d'un flux RSS 2.0 / RSS 1.0 / Atom -> liste de titres nettoyés (20 au plus, sans doublon).
    Lève FluxRefuse(catégorie). Aucune entité, aucune déclaration de type ; profondeur et éléments bornés."""
    if not isinstance(octets, (bytes, bytearray)) or not octets.strip():
        raise FluxRefuse("vide")
    if len(octets) > TAILLE_MAX:
        raise FluxRefuse("taille")
    octets = bytes(octets)
    # Seuls les codages compatibles ASCII sont acceptés (UTF-8, ISO-8859-1, Windows-1252…) : la recherche des
    # déclarations ci-dessous ne peut pas être contournée par un codage à deux ou quatre octets.
    if b"\x00" in octets or octets[:2] in (b"\xff\xfe", b"\xfe\xff"):
        raise FluxRefuse("format")
    if RE_DECL.search(octets):
        raise FluxRefuse("interdit")
    p = ET.XMLPullParser(events=("start", "end"))
    pile, n, titres, vus, racine = [], 0, [], set(), None
    try:
        for i in range(0, len(octets), 65536):
            p.feed(octets[i:i + 65536])
            for ev, el in p.read_events():
                if ev == "start":
                    n += 1
                    pile.append(_local(el.tag))
                    if racine is None:
                        racine = pile[0]
                        if racine not in ("rss", "rdf", "feed"):
                            raise FluxRefuse("format")
                    if n > ELEMENTS_MAX or len(pile) > PROFONDEUR_MAX:
                        raise FluxRefuse("format")
                    continue
                nom = pile.pop() if pile else ""
                parent = pile[-1] if pile else ""
                if nom == "title" and parent in ("item", "entry") and len(titres) < TITRES_MAX:
                    t = nettoyer_titre("".join(el.itertext()))
                    cle = t.casefold()
                    if t and cle not in vus:
                        vus.add(cle)
                        titres.append(t)
                if nom in ("item", "entry") or parent in ("item", "entry", "channel", "feed", "rdf", "rss"):
                    el.clear()                        # mémoire bornée : on ne garde pas l'arbre
        p.close()
    except FluxRefuse:
        raise
    except (ET.ParseError, ValueError, LookupError, RecursionError, MemoryError):
        raise FluxRefuse("format")
    if racine is None:
        raise FluxRefuse("format")
    if not titres:
        raise FluxRefuse("vide")
    return titres


def flux_simule(numero):
    """Flux factice de la simulation (aucun réseau) : titres clairement fictifs et déterministes. La k-ième
    récupération donne les titres 3k-2 à 3k+3 : chaque récupération apporte trois titres nouveaux."""
    debut = 3 * (numero - 1) + 1
    items = "".join("<item><title>Titre d'essai n° %d (fictif) : ceci n'est pas une vraie information</title>"
                    "<link>https://exemple.invalid/%d</link></item>" % (k, k) for k in range(debut, debut + 6))
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Simulation</title>%s'
            "</channel></rss>" % items).encode()


class Infos:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.lock = threading.Lock()
        self.titres = []
        self.titres_source = None
        self.maj = None                  # horodatage (mur) de la dernière RÉUSSITE
        self.etat = "jamais"             # jamais | ok | echec
        self.erreur = None               # catégorie de la dernière erreur
        self.tentative_t = None          # horloge monotone de la dernière tentative
        self.tentative_ok = False
        self.tentatives = {}             # 1.0.52 (A52-01, A52-02) : source -> (horloge monotone, réussie ?)
        self.ecoute_t = None             # horloge monotone : un appareil qui joue a demandé les titres
        self.en_cours = False
        self.fils = 0                    # nombre de fils de récupération lancés (essais)
        self.requetes = 0                # nombre de requêtes HTTP émises (essais)
        self.n_simule = 0
        self.garde = Garde(self.sys)     # 1.0.74 : flash à heure fixe
        self._faits = {q: int(self.sys.now()) for q in FIXES}      # en mémoire : une heure d'avant le démarrage ne se rattrape pas
        self._fixe_vu = self._fixe = self._quand = None
        self._pas_lu = {}                # A74-02 : matin / soir -> {"t", "raison"} : la dernière heure passée sans lecture (en mémoire)
        # Couche « récupérer des octets » : Systeme.http_brut sur la tour ; flux factice en simulation. Les essais
        # la remplacent (faux serveur local) : même signature (méthode, url, en-têtes, timeout=, max_octets=).
        self.brut = self._brut_simule if getattr(self.sys, "sim", False) else self._brut_reel

    # --- réglages persistés -------------------------------------------------------------------------------
    def reglages(self):
        r = self.state.get(CLE)
        r = r if isinstance(r, dict) else {}
        return {"actif": r.get("actif") if isinstance(r.get("actif"), bool) else False,
                "source": r.get("source") if r.get("source") in SOURCES else SOURCE_DEFAUT,
                "tous_les": r.get("tous_les") if entier(r.get("tous_les"), TOUS_LES[0], TOUS_LES[1]) else TOUS_LES[2],
                "nombre": r.get("nombre") if entier(r.get("nombre"), NOMBRE[0], NOMBRE[1]) else NOMBRE[2],
                "entre": r.get("entre") is not False, "fixe": self._fixes(r.get("fixe"))}

    @staticmethod
    def _fixes(d):
        d, out = d if isinstance(d, dict) else {}, {}
        for q, heure in FIXES.items():
            x = d.get(q) if isinstance(d.get(q), dict) else {}
            h = x.get("heure")
            out[q] = {"actif": x.get("actif") is True, "heure": h if isinstance(h, str) and RE_HEURE.fullmatch(h) else heure}
        return out

    def _sauver(self, r):
        self.state.set(CLE, {k: r[k] for k in ("actif", "source", "tous_les", "nombre", "entre", "fixe")})

    # --- qui écoute ? ------------------------------------------------------------------------------------
    def quelqu_un_ecoute(self):
        now = self.sys.monotonic()
        if self.ecoute_t is not None and now - self.ecoute_t <= ECOUTE_S:
            return True
        try:                              # l'écran de la tour joue (il le rapporte au démon)
            m = self.hub.musique
            return bool(m.reglages()["allumee"] and m.joue and m.rapport_t is not None and now - m.rapport_t <= 90)
        except Exception:
            return False

    def _eco(self):
        try:
            return bool(self.hub.economie())
        except Exception:
            return False

    # --- état publié -------------------------------------------------------------------------------------
    def status(self):
        r = self.reglages()
        with self.lock:
            titres = list(self.titres) if r["actif"] and self.titres_source == r["source"] else []
            d = {"actif": r["actif"], "source": r["source"],
                 "sources": [{"cle": k, "nom": SOURCES[k][0]} for k in ORDRE],
                 "tous_les": r["tous_les"], "nombre": r["nombre"], "entre": r["entre"], "fixe": r["fixe"], "titres": titres,
                 "maj": self.maj if self.titres_source == r["source"] else None,
                 "etat": self.etat, "erreur": ERREURS.get(self.erreur) if self.etat == "echec" else None,
                 "en_cours": self.en_cours, "bornes": {"tous_les": list(TOUS_LES[:2]), "nombre": list(NOMBRE[:2])}}
        d["fixe_nuit"] = {q: self._nuit_prevue(x["heure"]) for q, x in r["fixe"].items()}      # A74-02
        d["pas_lu"] = dict(self._pas_lu)
        try:
            m = self.hub.musique
            d["voix_ecran"] = m.voix_ecran if m.rapport_t is not None else None
        except Exception:
            d["voix_ecran"] = None
        return d

    # --- cadence -----------------------------------------------------------------------------------------
    def _attente(self, cle, force=False):
        """Secondes avant la prochaine tentative permise pour CETTE source (0 : permise maintenant). Sous le verrou.
        Deux bornes : jamais deux tentatives à moins de 60 s, toutes sources confondues ; et, sans « actualiser »,
        30 min après une réussite ou 5 min après un échec de la MÊME source (changer de source n'y échappe pas)."""
        now = self.sys.monotonic()
        attente = 0
        if self.tentative_t is not None:
            attente = max(attente, ENTRE_DEUX - (now - self.tentative_t))
        vu = self.tentatives.get(cle)
        if vu is not None and not force:
            attente = max(attente, (APRES_REUSSITE if vu[1] else APRES_ECHEC) - (now - vu[0]))
        return max(0, int(attente + 0.999))

    def lire(self, ecoute=False):
        """GET /api/infos. `ecoute` : l'appareil qui demande joue la musique ; si c'est l'heure, une récupération
        part en arrière-plan (la réponse ne l'attend jamais)."""
        if ecoute:
            self.ecoute_t = self.sys.monotonic()
        self.peut_etre_recuperer()
        return self.status()

    def peut_etre_recuperer(self, force=False, fixe=False):
        """Lance un fil de récupération si tout le permet. Renvoie (lancé ?, secondes d'attente). `fixe` (1.0.74) : pour un flash à heure
        fixe : personne n'écoute peut-être, mais la cadence et l'économie de données valent toujours."""
        r = self.reglages()
        if not r["actif"]:
            return False, 0
        if not force and self._eco():                 # 1.0.59 : mode économie de données : rien tout seul
            return False, 0
        if not force and not fixe and not (r["entre"] and self.quelqu_un_ecoute()):
            return False, 0
        with self.lock:
            if self.en_cours:
                return False, 0
            attente = self._attente(r["source"], force=force)
            if attente > 0:
                return False, attente
            self.en_cours = True
            self.tentative_t = self.sys.monotonic()
            self.tentatives[r["source"]] = (self.tentative_t, False)
            self.fils += 1
        try:
            threading.Thread(target=self._recuperer, args=(r["source"],), name="ydz-infos", daemon=True).start()
        except Exception:                             # plus de fil disponible : la place est rendue (A52-05)
            with self.lock:
                self.en_cours = False
            return False, APRES_ECHEC
        return True, 0

    # --- heure fixe (1.0.74) --------------------------------------------------------------------------------
    def _nuit_prevue(self, heure):
        """La prochaine fois qu'il sera cette heure, l'écran sera-t-il dans sa nuit ? (réglages de nuit du jour : le soleil bouge avec la saison)"""
        try:
            return self.hub.maison.nuit_a(echeance(heure, JOURS, self.sys.now(), avenir=True))
        except Exception:                             # noqa: BLE001
            return None

    def _silence(self):
        """Pourquoi un flash à heure fixe se tait (« » : il peut parler) : pas la nuit, ni devant des invités, ni par-dessus une sonnerie, ni
        dans une maison vide."""
        h = self.hub
        mode = h.modes.actif()
        if mode in SILENCE:
            return "mode %s" % {"nuit": "Nuit", "absent": "Absent", "cinema": "Cinéma", "vacances": "Vacances"}[mode]
        return "nuit de l'écran" if h.maison.nuit()["en_cours"] else "mode Invités" if h.invites.actif() else "une sonnerie" if h.horloge.sonnerie is not None else ""

    def _noter_fixe(self, q, raison):
        """A74-02 : un flash manqué laisse une trace, en mémoire ; un flash lu l'efface."""
        if raison:
            self._pas_lu[q] = {"t": int(self.sys.now()), "raison": raison}
        else:
            self._pas_lu.pop(q, None)

    def tick(self):
        """Boucle du hub. Ne lève jamais, n'écrit rien."""
        try:
            self.garde.tick()
            t = self.sys.monotonic()
            if self._fixe is None and self._fixe_vu is not None and t - self._fixe_vu < FIXE_VERIF_S:
                return
            self._fixe_vu = t
            r = self.reglages()
            if self._fixe is None:
                for q, x in r["fixe"].items():
                    c = echeance(x["heure"], JOURS, self.sys.now()) if r["actif"] and x["actif"] else None
                    if self.garde.due(c, self._faits[q]):
                        self._faits[q] = c
                        raison = self._silence()
                        if raison:
                            self._noter_fixe(q, raison)
                        else:
                            self._fixe, self._quand = t, q
                            self.peut_etre_recuperer(fixe=True)
                return
            if self.en_cours and t - self._fixe < FIXE_PATIENCE_S:
                return
            self._fixe = None
            raison = self._silence() or ("" if self.status()["titres"] else "aucun titre, économie de données" if self._eco() else "aucun titre")
            if r["actif"]:
                self._noter_fixe(self._quand, raison)
                if not raison:
                    self.hub.musique.flash_seul()
                    self.hub.publier()
        except Exception as ex:                       # noqa: BLE001
            self._fixe = None
            print("ydzd : flash info à heure fixe : %r" % ex, flush=True)

    # --- récupération (fil à part) -------------------------------------------------------------------------
    def _brut_simule(self, methode, url, entetes=None, timeout=DELAI, max_octets=None):
        self.n_simule += 1
        return 200, {"content-type": "application/rss+xml"}, flux_simule(self.n_simule)

    def _brut_reel(self, methode, url, entetes=None, timeout=DELAI, max_octets=None):
        return self.sys.http_brut(methode, url, entetes, timeout=timeout, max_octets=max_octets, echeance=ECHEANCE)

    def _telecharger(self, cle):
        url = SOURCES[cle][1]
        hotes = hotes_source(cle)
        for _ in range(MAX_REDIRECTIONS + 1):
            if not hote_autorise(url, hotes):
                raise FluxRefuse("redirection")
            self.requetes += 1
            code, ent, corps = self.brut("GET", url, dict(ENTETES), timeout=DELAI, max_octets=TAILLE_MAX)
            ent = ent if isinstance(ent, dict) else {}
            if code in (301, 302, 303, 307, 308):
                loc = ent.get("location")
                if not isinstance(loc, str) or not loc or len(loc) > 2000:
                    raise FluxRefuse("redirection")
                try:
                    url = urljoin(url, loc.strip())
                except ValueError:
                    raise FluxRefuse("redirection")
                continue
            if code == -1:
                raise FluxRefuse("taille")
            if code == 0 or code is None:
                raise FluxRefuse("injoignable")
            if code != 200 or corps is None:
                raise FluxRefuse("http")
            return corps
        raise FluxRefuse("redirection")

    def _recuperer(self, cle):
        titres, categorie = None, None
        try:
            titres = analyser(self._telecharger(cle))
        except FluxRefuse as ex:
            categorie = ex.categorie if ex.categorie in ERREURS else "format"
        except Exception:                             # jamais d'exception qui tue le fil sans libérer la place
            categorie = "injoignable"
        with self.lock:
            self.en_cours = False
            self.tentatives[cle] = (self.tentatives.get(cle, (self.sys.monotonic(), False))[0], bool(titres))
            reg = self.reglages()
            if reg["source"] != cle or not reg["actif"]:   # source changée ou flash éteint entre-temps : on jette
                self.tentative_ok = False
                return
            if titres:
                self.titres, self.titres_source = titres, cle
                self.maj, self.etat, self.erreur, self.tentative_ok = int(self.sys.now()), "ok", None, True
            else:
                self.etat, self.erreur, self.tentative_ok = "echec", categorie, False

    # --- la route ----------------------------------------------------------------------------------------
    def agir(self, b):
        """Corps déjà décodé (dict). Lève ApiError(400). Clés inconnues ignorées, mais aucune adresse acceptée."""
        action = b.get("action")
        if not isinstance(action, str) or action not in ("regler", "actualiser"):
            raise ApiError(400, "Action inconnue (regler, actualiser).", "action")
        for k, v in b.items():
            if str(k).lower() in ("url", "adresse", "hote", "host", "chemin", "lien", "flux") or (
                    isinstance(v, str) and ("://" in v or "/" in v)):
                raise ApiError(400, "Aucune adresse n'est acceptée : choisis une source de la liste.", "source")
        if action == "actualiser":
            if "lecture" in b and not isinstance(b["lecture"], bool):
                raise ApiError(400, "« lecture » doit valoir vrai ou faux.", "lecture")
            eco = b.get("lecture") is True and self._eco()      # A74-07 : « Lire les titres » respecte l'économie de données ; « Actualiser » passe outre
            lance, attente = (False, 0) if eco else self.peut_etre_recuperer(force=True)
            d = self.status()
            d.update({"lance": lance, "attente_s": attente, "eco": eco})
            return d
        champs = [k for k in ("actif", "source", "tous_les", "nombre", "entre", "fixe") if k in b]
        if not champs:
            raise ApiError(400, "Indique « actif », « source », « tous_les », « nombre », « entre » ou « fixe ».", "champ")
        if "actif" in b and not isinstance(b["actif"], bool):
            raise ApiError(400, "« actif » doit valoir vrai ou faux.", "actif")
        if "source" in b and (not isinstance(b["source"], str) or b["source"] not in SOURCES):
            raise ApiError(400, "Source inconnue : choisis-en une de la liste.", "source")
        if "tous_les" in b and not entier(b["tous_les"], TOUS_LES[0], TOUS_LES[1]):
            raise ApiError(400, "« tous_les » : un entier de %d à %d." % TOUS_LES[:2], "tous_les")
        if "nombre" in b and not entier(b["nombre"], NOMBRE[0], NOMBRE[1]):
            raise ApiError(400, "« nombre » : un entier de %d à %d." % NOMBRE[:2], "nombre")
        if "entre" in b and not isinstance(b["entre"], bool):
            raise ApiError(400, "« entre » doit valoir vrai ou faux.", "entre")
        f = b.get("fixe")
        if "fixe" in b and (not isinstance(f, dict) or not f or any(
                q not in FIXES or not isinstance(x, dict) or not x or set(x) - {"actif", "heure"} or not isinstance(x.get("actif", False), bool)
                or not isinstance(x.get("heure", "08:00"), str) or not RE_HEURE.fullmatch(x.get("heure", "08:00")) for q, x in f.items())):
            raise ApiError(400, "« fixe » : matin et soir, chacun « actif » (vrai ou faux) et « heure » (07:30).", "fixe")
        with self.lock:
            r = self.reglages()
            if "fixe" in b:                            # une heure déjà passée aujourd'hui attend demain
                for q in f:
                    r["fixe"][q].update(f[q])
                    self._faits[q] = int(self.sys.now())
                    self._pas_lu.pop(q, None)
            r.update({k: b[k] for k in champs if k != "fixe"})
            self._sauver(r)
            if not r["actif"]:                         # éteint : on oublie les titres (rien ne reste en mémoire)
                self.titres, self.titres_source, self.maj = [], None, None
                self.etat, self.erreur = "jamais", None
            elif self.titres_source is not None and self.titres_source != r["source"]:
                self.titres, self.titres_source, self.maj = [], None, None
                self.etat, self.erreur = "jamais", None
        self.peut_etre_recuperer()
        return self.status()

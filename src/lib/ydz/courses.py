"""Liste de courses partagée (1.0.69) : une seule liste, la même sur le téléphone, le PC et l'écran de la tour.

État (clé « courses »), écrit seulement quand quelqu'un change quelque chose :
  articles   60 au plus, dans l'ordre d'ajout : {id, nom (60 caractères), quantite (20, facultative), coche}.
Un article déjà là n'est pas ajouté deux fois : il est décoché (il faut le racheter) et sa quantité remplacée si on en donne une ;
par un raccourci Siri, il reste tel quel (B69-05) : un jeton ajoute et lit, il ne coche, ne décoche et ne change rien.
Un texte n'est jamais qu'affiché (la page l'échappe encore) ; le journal d'activité ne le reprend pas. Rien de cette liste ne va
à l'espace visiteurs, ni à l'écran de la tour en mode Invités.

Par la voix (« ajoute du lait à la liste de courses ») : permission Siri « courses », décochée par défaut. Une phrase n'ajoute
que si elle COMMENCE par le verbe et FINIT par « … liste de courses » : règle A61-01, au moindre doute rien n'est fait.
"""
import re
import secrets
import threading
import unicodedata

from .core import ApiError
from .ecran_vivant import Debit, champs, nettoyer_texte
from .horloge import RE_ID

CLE = "courses"
ARTICLES_MAX, NOM_MAX, QUANTITE_MAX = 60, 60, 20
DICTES_MAX = 8                            # articles dans une seule phrase
ACTIONS = {
    "ajouter": {"nom", "quantite"},
    "modifier": {"id", "nom", "quantite"},
    "cocher": {"id", "coche"},
    "supprimer": {"id"},
    "vider_coches": set(),
}


def cle_nom(t):
    """« Œufs » et « oeufs » : le même article."""
    t = unicodedata.normalize("NFKD", t.casefold().replace("œ", "oe"))
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


class Courses:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.debit = Debit(self.sys.monotonic, maxi=60)          # cocher va vite, dans le magasin

    def _lire(self):
        d = self.state.get(CLE)
        l = d.get("articles") if isinstance(d, dict) and isinstance(d.get("articles"), list) else []
        out, vus = [], set()
        for x in l:
            try:
                if len(out) < ARTICLES_MAX and isinstance(x["id"], str) and RE_ID.fullmatch(x["id"]) and x["id"] not in vus:
                    q = x.get("quantite")
                    out.append({"id": x["id"], "nom": nettoyer_texte(x["nom"], NOM_MAX, "nom"),
                                "quantite": nettoyer_texte(q, QUANTITE_MAX, "quantite") if q else "", "coche": x.get("coche") is True})
                    vus.add(x["id"])
            except (KeyError, TypeError, ApiError):
                continue                                        # une entrée abîmée saute, rien ne casse
        return out

    def _ecrire(self, l):
        self.state.set(CLE, {"articles": [dict(x) for x in l]})

    def status(self):
        with self.lock:
            l = self._lire()
        return {"articles": l, "restants": sum(not x["coche"] for x in l),
                "bornes": {"articles": ARTICLES_MAX, "nom": NOM_MAX, "quantite": QUANTITE_MAX}}

    # ------------------------------------------------------------------------------------- la route
    def agir(self, b, client=None):
        """POST /api/courses. Renvoie (état, {"deja": bool}). Une écriture par changement, aucune si rien ne change."""
        a = champs(b, ACTIONS)
        deja = False
        with self.lock:
            self.debit.compter(client)
            l = self._lire()
            if a == "ajouter":
                deja = self._ajouter(l, b.get("nom"), b.get("quantite"))
            elif a == "vider_coches":
                l = [x for x in l if not x["coche"]]
            else:
                i = b.get("id")
                if not isinstance(i, str) or not RE_ID.fullmatch(i):
                    raise ApiError(400, "« id » invalide.", "id")
                x = next((x for x in l if x["id"] == i), None)
                if x is None:
                    raise ApiError(404, "Cet article n'est plus dans la liste.", "inconnu_id")
                if a == "supprimer":
                    l = [y for y in l if y["id"] != i]
                elif a == "cocher":
                    if not isinstance(b.get("coche"), bool):
                        raise ApiError(400, "« coche » doit valoir vrai ou faux.", "coche")
                    x["coche"] = b["coche"]
                else:
                    if "nom" in b:
                        nom = nettoyer_texte(b["nom"], NOM_MAX, "nom")
                        if any(y is not x and cle_nom(y["nom"]) == cle_nom(nom) for y in l):
                            raise ApiError(409, "Cet article est déjà dans la liste.", "deja")
                        x["nom"] = nom
                    if "quantite" in b:
                        x["quantite"] = self._quantite(b["quantite"])
            self._ecrire(l)
            return self.status(), {"deja": deja}

    @staticmethod
    def _quantite(q):
        return "" if q is None or q == "" else nettoyer_texte(q, QUANTITE_MAX, "quantite")

    def _ajouter(self, l, nom, quantite):
        """(sous self.lock) Vrai si l'article était déjà là et pas encore coché."""
        nom, q = nettoyer_texte(nom, NOM_MAX, "nom"), self._quantite(quantite)
        x = next((x for x in l if cle_nom(x["nom"]) == cle_nom(nom)), None)
        if x is not None:
            deja = not x["coche"]
            x["coche"] = False
            x["quantite"] = q or ("" if not deja else x["quantite"])
            return deja
        if len(l) >= ARTICLES_MAX:
            raise ApiError(409, "La liste est pleine (%d articles)%s." % (
                ARTICLES_MAX, " : vide d'abord les articles cochés" if any(y["coche"] for y in l) else ""), "plein")
        pris = {y["id"] for y in l}
        i = secrets.token_hex(4)
        while i in pris:
            i = secrets.token_hex(4)
        l.append({"id": i, "nom": nom, "quantite": q, "coche": False})
        return False

    def ajouter_plusieurs(self, articles, client=None):
        """raccourcis.py : tous les articles nouveaux d'une phrase, ou aucun. Un article déjà là n'est pas touché (B69-05).
        Renvoie (ajoutés, déjà là, dont cochés) ; un article dit deux fois compte une fois."""
        with self.lock:
            self.debit.compter(client)
            l = self._lire()
            avant = {cle_nom(x["nom"]): x["coche"] for x in l}
            neufs, deja = set(), set()
            for a in articles:
                k = cle_nom(nettoyer_texte(a["nom"], NOM_MAX, "nom"))
                if k in avant:
                    self._quantite(a["quantite"])                # une quantité invalide reste refusée
                    deja.add(k)
                elif k not in neufs:
                    self._ajouter(l, a["nom"], a["quantite"])
                    neufs.add(k)
            if neufs:
                self._ecrire(l)
            return len(neufs), len(deja), sum(avant[k] for k in deja)


# =============================================================================================== phrases
VERBES = r"ajoute|ajouter|ajoutez|rajoute|rajouter|mets|met|mettre|inscris|note"
RE_AJOUT = re.compile(r"^\s*(?:%s)(?:[- ]moi)?\s+(\S.*?)\s+(?:à|a|sur|dans)\s+(?:la|ma|notre)\s+liste\s+(?:de|des)\s+courses?\s*[.!]*\s*$"
                      % VERBES, re.I | re.S)
ARTICLE = r"(?:de\s+la\s+|de\s+l\s*['’]\s*|du\s+|des\s+|de\s+|d\s*['’]\s*|la\s+|le\s+|les\s+|l\s*['’]\s*|un\s+peu\s+de\s+|quelques\s+)"
RE_ARTICLE = re.compile(r"^" + ARTICLE, re.I)
NOMBRES = {"un": "1", "une": "1", "deux": "2", "trois": "3", "quatre": "4", "cinq": "5", "six": "6", "sept": "7", "huit": "8",
           "neuf": "9", "dix": "10", "douze": "12"}
RE_COMPTE = re.compile(r"^(\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d{1,4}(?:[.,]\d{1,2})?|%s)\s+(\S.*)$" % "|".join(NOMBRES), re.I | re.S)
RE_MESURE = re.compile(r"^(litres?|l|cl|ml|kilos?|kg|grammes?|g|paquets?|bo[iî]tes?|bouteilles?|packs?|sachets?|pots?|tranches?|"
                       r"barquettes?|briques?|tubes?|rouleaux?)\s+(?:de\s+|d\s*['’]\s*)(\S.*)$", re.I | re.S)
# « lait, pain et œufs » : trois articles. Une virgule entre deux chiffres (« 1,5 kg ») n'est pas une séparation.
RE_SEPARATEUR = re.compile(r"\s*(?:(?:,(?=\s)|(?<!\d),|,(?!\d))\s*(?:et\s+)?|\s+et\s+)", re.I)
LECTURES = {tuple(x.split()) for x in (
    "liste de courses", "lis la liste de courses", "lis ma liste de courses", "lis moi la liste de courses",
    "lis moi ma liste de courses", "quelle est la liste de courses", "quelle est ma liste de courses",
    "qu est ce qu il y a sur la liste de courses", "qu est ce qu il y a sur ma liste de courses",
    "qu est ce qu il y a dans la liste de courses", "qu y a t il sur la liste de courses", "qu y a t il sur ma liste de courses",
    "que contient la liste de courses")}


# B69-02 : un nom d'article est court et simple ; au moindre doute, rien
RE_NOM = re.compile(r"(?:[^\W_]|[ '’&.-])+")
LIAISONS = {"de", "d", "du", "des", "a", "au", "aux", "l", "la", "le", "les", "en", "et", "pour", "sans"}
DEBUTS_REFUSES = {"a", "au", "aux", "en", "et", "ou", "par", "avec", "sans", "sur", "sous", "dans", "pour", "chez"}


def _nom_simple(t):
    """Des mots, pas de signe ni de nombre isolé ; quatre mots pleins au plus (trois s'ils se suivent sans « de », « à »…)."""
    mots = re.findall(r"[^\W_]+", cle_nom(t))
    pleins = [w for w in mots if w not in LIAISONS]
    return bool(RE_NOM.fullmatch(t) and pleins and mots[0] not in DEBUTS_REFUSES and not any(w.isdigit() for w in mots)
                and len(pleins) <= (3 if len(pleins) == len(mots) else 4))


def _article(t):
    """« 2 bouteilles de lait » -> {"nom": "Lait", "quantite": "2 bouteilles"} ; None si ce n'est pas un article."""
    t, q = re.sub(r"^un\s+peu\s+d(?:e\s+|\s*['’]\s*)", "", t.strip(" ,;:.!"), flags=re.I), ""
    m = RE_COMPTE.match(t)
    if m:
        n, reste = NOMBRES.get(m.group(1).lower(), m.group(1)), m.group(2)
        k = RE_MESURE.match(reste)
        if k:
            q, t = "%s %s" % (n, k.group(1).lower()), k.group(2)
        else:
            q, t = "" if m.group(1).lower() in ("un", "une") else n, reste
    t = RE_ARTICLE.sub("", t, count=1).strip()
    if not t or len(t) > NOM_MAX or len(q) > QUANTITE_MAX or not _nom_simple(t):
        return None
    return {"nom": t[0].upper() + t[1:], "quantite": q}


def phrase_ajout(texte, douteux):
    """Les articles à ajouter d'après une phrase complète, ou None. `douteux(articles)` : vrai si ce qui est dicté porte autre chose
    que des articles (une condition, un délai, une autre demande…) : tout est refusé."""
    m = RE_AJOUT.match(texte)
    if not m or len(m.group(1)) > DICTES_MAX * NOM_MAX:
        return None
    if douteux(m.group(1)):
        return None
    l = [_article(x) for x in RE_SEPARATEUR.split(m.group(1))]
    return l if l and len(l) <= DICTES_MAX and all(l) else None

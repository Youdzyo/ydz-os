"""Calculs et conversions de « Parler à la tour » (1.0.69) : « combien font 12 fois 7 », « 20 % de 85 », « 250 g en onces ».

Analyseur écrit à la main : la phrase est découpée en mots connus, puis lue de gauche à droite. Rien n'est jamais évalué ni
exécuté ; un mot, un signe ou une unité hors des listes d'ici, et la phrase entière n'est pas un calcul (None : raccourcis.py
continue comme avant, et répond « je n'ai pas compris » s'il ne la connaît pas non plus).

  Opérateurs  plus, moins, fois, divisé par ; « N % de M », « N plus (ou moins) P % ». Ni puissance, ni racine, ni parenthèse.
  Unités      longueur, masse, volume (cuisine comprise), température : UNITES, liste fermée.
  Bornes      120 caractères, 40 mots, 8 nombres de 12 chiffres au plus, résultat de moins d'un million de milliards. Les
              nombres sont des fractions exactes : le travail est borné par ces tailles.
  Doutes      une date (« 12/05/2026 », « 12/05 »), une heure, une écriture ambiguë (« 0x10 », « 10g », « 007 », « 1.000 »), un nombre à deux virgules, des unités qui ne vont pas ensemble : None.
La réponse est recomposée à partir des nombres lus : le texte dicté n'y est jamais recopié.
"""
import re
import unicodedata
from fractions import Fraction

TEXTE_MAX = 120
JETONS_MAX = 40
CHIFFRES_MAX = 12
NOMBRES_MAX = 8
RESULTAT_MAX = 10 ** 15
ESPACE = "\u00a0"

RE_JETON = re.compile(r"\s*(?:(\d{1,3}(?: \d{3})+(?!\d)(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?![.,]?\d)|([a-z]+)|([-+*/%°\u00d7\u00f7\u2212\u2013]))", re.A)
# Écritures ambiguës (A69-02) : une lettre collée à un chiffre (« 0x10 », « 5e3 »), un zéro en tête (« 12/05 », « 007 »), un point ou
# des zéros qui peuvent séparer des milliers (« 1.000 », « 1,000 »)
RE_AMBIGU = re.compile(r"\d[a-z]|[a-z]\d|(?<![\d.,])(?<!\d )0\d|(?<![\d.,])[1-9]\d{0,2}(?:\.\d{3}(?!\d)|,000(?!\d))"
                       r"|\d \d{3}(?:\.\d{3}(?!\d)|,000(?!\d))|(?<![\d.,])(?<!\d )0 \d{3}(?!\d)", re.A)      # B69-04 : « 1 000.000 », « 0 000 »
RE_JOUR_MOIS = re.compile(r"(?<![\d.,/])(?<!\d )(\d{1,2})/(\d{1,2})(?![\d/])(?![.,]\d)", re.A)
JOURS_DU_MOIS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
# Seule exception : un nombre suivi d'une unité de la liste fermée (« 250g », « 5km ») ; elle est détachée avant de regarder
# (RE_COLLE, sous la liste). Ni « 0x10g », ni « 1m80 ».
RE_DATE = re.compile(r"\d\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d", re.A)
OPERATEURS = ((("multiplie", "par"), "*"), (("divise", "par"), "/"), (("plus",), "+"), (("moins",), "-"), (("fois",), "*"),
              (("x",), "*"), (("+",), "+"), (("-",), "-"), (("\u2212",), "-"), (("\u2013",), "-"), (("*",), "*"),
              (("\u00d7",), "*"), (("/",), "/"), (("\u00f7",), "/"))
SIGNES = {"+": "+", "-": "−", "*": "×", "/": "÷"}
DEBUTS = tuple(tuple(x.split()) for x in (
    "quel est le resultat de", "combien est ce que font", "combien est ce que ca fait", "combien ca fait", "ca fait combien",
    "c est combien", "combien font", "combien fait", "combien", "calcule moi", "calcule", "calculer", "convertis moi",
    "convertis", "convertir"))
POLIS_DEBUT = (("dis", "siri"), ("hey", "siri"), ("ok", "siri"), ("siri",), ("la", "tour"))
POLIS_FIN = (("s", "il", "te", "plait"), ("s", "il", "vous", "plait"), ("stp",), ("svp",), ("merci",))

# Unité -> (grandeur, facteur vers l'unité de base, singulier, pluriel, écritures). Facteurs exacts (définitions légales).
_U = {
    "mm": ("longueur", "1/1000", "millimètre", "millimètres", "mm|millimetre|millimetres"),
    "cm": ("longueur", "1/100", "centimètre", "centimètres", "cm|centimetre|centimetres"),
    "dm": ("longueur", "1/10", "décimètre", "décimètres", "dm|decimetre|decimetres"),
    "m": ("longueur", "1", "mètre", "mètres", "m|metre|metres"),
    "km": ("longueur", "1000", "kilomètre", "kilomètres", "km|kilometre|kilometres"),
    "pouce": ("longueur", "0.0254", "pouce", "pouces", "pouce|pouces"),
    "pied": ("longueur", "0.3048", "pied", "pieds", "pied|pieds"),
    "yard": ("longueur", "0.9144", "yard", "yards", "yard|yards"),
    "mile": ("longueur", "1609.344", "mile", "miles", "mile|miles"),
    "mg": ("masse", "1/1000", "milligramme", "milligrammes", "mg|milligramme|milligrammes"),
    "g": ("masse", "1", "gramme", "grammes", "g|gr|gramme|grammes"),
    "kg": ("masse", "1000", "kilo", "kilos", "kg|kilo|kilos|kilogramme|kilogrammes"),
    "t": ("masse", "1000000", "tonne", "tonnes", "tonne|tonnes"),
    "oz": ("masse", "28.349523125", "once", "onces", "oz|once|onces"),
    "lb": ("masse", "453.59237", "livre anglaise (453,6 g)", "livres anglaises (453,6 g)",
           "lb|livre|livres|livre anglaise|livres anglaises"),
    "ml": ("volume", "1", "millilitre", "millilitres", "ml|millilitre|millilitres"),
    "cl": ("volume", "10", "centilitre", "centilitres", "cl|centilitre|centilitres"),
    "dl": ("volume", "100", "décilitre", "décilitres", "dl|decilitre|decilitres"),
    "l": ("volume", "1000", "litre", "litres", "l|litre|litres"),
    "cac": ("volume", "5", "cuillère à café", "cuillères à café", "cuillere a cafe|cuilleres a cafe"),
    "cas": ("volume", "15", "cuillère à soupe", "cuillères à soupe", "cuillere a soupe|cuilleres a soupe"),
    "tasse": ("volume", "250", "tasse (250 ml)", "tasses (250 ml)", "tasse|tasses"),
    "cup": ("volume", "236.5882365", "cup américaine", "cups américaines", "cup|cups"),
    "floz": ("volume", "29.5735295625", "once liquide", "onces liquides", "once liquide|onces liquides"),
    "gal": ("volume", "3785.411784", "gallon américain", "gallons américains", "gallon|gallons"),
    "c": ("temperature", None, "degré Celsius", "degrés Celsius", "° c|celsius|degre celsius|degres celsius"),
    "f": ("temperature", None, "degré Fahrenheit", "degrés Fahrenheit",
          "° f|fahrenheit|degre fahrenheit|degres fahrenheit"),
    "k": ("temperature", None, "kelvin", "kelvins", "kelvin|kelvins"),
    "deg": ("temperature", None, "degré", "degrés", "°|degre|degres"),            # « 180 degrés » : Celsius, si l'autre ne l'est pas
}
UNITES = {k: {"grandeur": v[0], "facteur": Fraction(v[1]) if v[1] else None, "noms": (v[2], v[3])} for k, v in _U.items()}
ECRITURES = sorted(((tuple(e.split()), k) for k, v in _U.items() for e in v[4].split("|")), key=lambda x: -len(x[0]))
RE_COLLE = re.compile(r"(?<![a-z\d.,])(\d+(?:[.,]\d+)?)(%s)(?![a-z\d])" % "|".join(
    sorted((e[0] for e, _ in ECRITURES if len(e) == 1 and e[0].isalpha()), key=len, reverse=True)), re.A)


def _nombres_en_lettres():
    """« quatre vingt dix sept » -> 97 : toutes les écritures de 0 à 99, une fois pour toutes."""
    u = ["zero", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize",
         "quatorze", "quinze", "seize", "dix sept", "dix huit", "dix neuf"]
    d = {}
    for n in range(20):
        d[u[n]] = n
    d["une"] = 1
    for base, nom in ((20, "vingt"), (30, "trente"), (40, "quarante"), (50, "cinquante"), (60, "soixante")):
        d[nom] = base
        d[nom + " et un"] = d[nom + " et une"] = base + 1
        for n in range(2, 20 if base == 60 else 10):
            d[nom + " " + u[n]] = base + n
    d["soixante et onze"] = 71
    d["quatre vingts"] = d["quatre vingt"] = 80
    for n in range(1, 20):
        d["quatre vingt " + u[n]] = 80 + n
    return {tuple(k.split()): v for k, v in d.items()}


LETTRES = _nombres_en_lettres()
LETTRES_MAX = max(len(k) for k in LETTRES)


def _moins_de_cent(j, i):
    for n in range(min(LETTRES_MAX, len(j) - i), 0, -1):
        v = LETTRES.get(tuple(j[i:i + n]))
        if v is not None:
            return v, i + n
    return None


def _moins_de_mille(j, i):
    r = _moins_de_cent(j, i)
    v, k = r if r else (1, i)
    if k < len(j) and j[k] in ("cent", "cents") and (r is None or 2 <= v <= 9):
        suite = _moins_de_cent(j, k + 1)
        return (v * 100 + suite[0], suite[1]) if suite and suite[0] else (v * 100, k + 1)
    return r


def _nombre(j, i):
    """(valeur, indice suivant) du nombre qui commence à j[i], en chiffres ou en lettres ; None sinon."""
    if i >= len(j):
        return None
    if j[i][0].isdigit():
        t = j[i].replace(" ", "").replace(",", ".")
        return (Fraction(t), i + 1) if len(t.replace(".", "")) <= CHIFFRES_MAX else None
    r = _moins_de_mille(j, i)
    v, k = r if r else (1, i)
    if k < len(j) and j[k] == "mille" and v != 0:
        suite = _moins_de_mille(j, k + 1)
        return (Fraction(v * 1000 + suite[0]), suite[1]) if suite and suite[0] else (Fraction(v * 1000), k + 1)
    return (Fraction(r[0]), r[1]) if r else None


def _jour_mois(m):
    """B69-04 : « 25/12 » collé se lit aussi comme un jour et un mois ; « 25 / 5 » ou « 25 divisé par 5 », non."""
    j, mo = int(m.group(1)), int(m.group(2))
    return 1 <= mo <= 12 and 1 <= j <= JOURS_DU_MOIS[mo - 1]


def _jetons(texte):
    """Les mots et les signes de la phrase, en minuscules et sans accents ; None si un caractère n'a rien à faire là."""
    if not isinstance(texte, str) or len(texte) > TEXTE_MAX:
        return None
    t = texte.lower().replace("œ", "oe").replace("\u00a0", " ").replace("\u202f", " ")
    t = "".join(c for c in unicodedata.normalize("NFD", t) if not unicodedata.combining(c))
    t = re.sub(r"['\u2019\u2018]", " ", t)
    t = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", t)                    # « vingt-cinq »
    t = re.sub(r"(?<=[a-z]),(?=\s)", " ", t)                       # « dis Siri, combien… »
    t = re.sub(r"[\s=?!.]+$", "", re.sub(r"\s+", " ", t)).strip()
    t = RE_COLLE.sub(r"\1 \2", t)
    if RE_DATE.search(t) or RE_AMBIGU.search(t) or any(_jour_mois(m) for m in RE_JOUR_MOIS.finditer(t)):
        return None
    out, i = [], 0
    while i < len(t):
        m = RE_JETON.match(t, i)
        if not m or len(out) >= JETONS_MAX:
            return None
        out.append(m.group(1) or m.group(2) or m.group(3))
        i = m.end()
    return out


def _couper(j, debuts, fin=False):
    for p in debuts:
        n = len(p)
        if len(j) > n and tuple(j[-n:] if fin else j[:n]) == p:
            return j[:-n] if fin else j[n:]
    return j


def _operateur(j, i):
    for mots, op in OPERATEURS:
        if tuple(j[i:i + len(mots)]) == mots:
            return op, i + len(mots)
    return None


def _pourcent(j, i):
    if j[i:i + 1] in (["%"], ["pourcent"], ["pourcents"]):
        return i + 1
    return i + 2 if j[i:i + 2] == ["pour", "cent"] else None


def _unite(j, i):
    for mots, k in ECRITURES:
        if tuple(j[i:i + len(mots)]) == mots:
            return k, i + len(mots)
    return None


def est_unite(j):
    """La suite de mots commence-t-elle par une unité connue ? (raccourcis.py : « ajoute 2 kilos en livres »)"""
    return _unite(j, 0) is not None


def dire(v, decimales=4):
    """(texte, exact) : « 1 234,5 », arrondi à `decimales` chiffres après la virgule (ou à 4 chiffres utiles sous 1)."""
    v = Fraction(v)
    n = decimales
    if v and abs(v) < 1:
        while n < 12 and abs(v) * 10 ** n < 1000:
            n += 1
    r = Fraction(int(abs(v) * 10 ** n + Fraction(1, 2)), 10 ** n) * (-1 if v < 0 else 1)      # le demi s'arrondit vers le haut
    entiere, reste = divmod(abs(r), 1)
    t = "{:,}".format(int(entiere)).replace(",", ESPACE)
    if reste:
        t += "," + str(int(reste * 10 ** n)).zfill(n).rstrip("0")
    return ("−" if r < 0 else "") + t, r == v


def _fini(v):
    return abs(v) < RESULTAT_MAX and (v == 0 or abs(v) >= Fraction(1, 10 ** 9))


def _calcul(j):
    """Un calcul complet, du premier au dernier mot, ou None."""
    # « 20 % de 85 »
    a = _nombre(j, 0)
    k = _pourcent(j, a[1]) if a else None
    if k is not None:
        if j[k:k + 1] not in (["de"], ["d"], ["du"]):
            return None
        b = _nombre(j, k + 1)
        if b is None or b[1] != len(j):
            return None
        v = a[0] * b[0] / 100
        return _reponse("%s%s%% de %s" % (dire(a[0])[0], ESPACE, dire(b[0])[0]), v)
    termes, i, texte = [], 0, ""
    while True:
        signe = 1
        if j[i:i + 1] in (["-"], ["moins"], ["\u2212"], ["\u2013"]):    # « -5 plus 3 », « 3 fois -2 »
            signe, i = -1, i + 1
        a = _nombre(j, i)
        if a is None or len(termes) >= NOMBRES_MAX:
            return None
        i = a[1]
        k = _pourcent(j, i)
        if k is not None:                                          # « 85 moins 20 % » : tout à la fin, sur un seul nombre
            if k != len(j) or len(termes) != 1 or termes[0][0] not in "+-" or signe < 0:
                return None
            op, base = termes[0]
            v = base * (1 + (a[0] if op == "+" else -a[0]) / 100)
            return _reponse("%s%s%s%%" % (texte, dire(a[0])[0], ESPACE), v)
        n = dire(a[0])[0]
        texte += ("(−%s)" % n if termes else "−" + n) if signe < 0 else n
        v = a[0] * signe
        o = _operateur(j, i) if i < len(j) else None
        if o is None:
            if i != len(j) or not termes:
                return None                                       # un mot en trop, ou un nombre tout seul
            termes.append((None, v))
            break
        termes.append((o[0], v))
        texte += " %s " % SIGNES[o[0]]
        i = o[1]
    # les multiplications et divisions d'abord, puis le reste, de gauche à droite
    somme, courant, signe = Fraction(0), termes[0][1], 1
    for (op, _), (_, v) in zip(termes, termes[1:]):
        if op == "*":
            courant *= v
        elif op == "/":
            if v == 0:
                return {"ok": False, "texte": "On ne peut pas diviser par zéro."}
            courant /= v
        else:
            somme, courant, signe = somme + signe * courant, v, 1 if op == "+" else -1
    return _reponse(texte, somme + signe * courant)


def _reponse(texte, v):
    if not _fini(v):
        return None
    t, exact = dire(v)
    return {"ok": True, "texte": "%s %s %s." % (texte, "=" if exact else "≈", t)}


def _kelvin(v, u):
    return v + Fraction("273.15") if u == "c" else (v + Fraction("459.67")) * Fraction(5, 9) if u == "f" else v


def _convertir(v, de, vers):
    if "deg" in (de, vers):                                        # « degrés » tout court : Celsius
        autre = vers if de == "deg" else de
        if autre in ("deg", "c"):
            return None
        de, vers = ("c" if de == "deg" else de), ("c" if vers == "deg" else vers)
    a, b = UNITES[de], UNITES[vers]
    if de == vers or a["grandeur"] != b["grandeur"]:
        return None
    if a["grandeur"] == "temperature":
        k = _kelvin(v, de)
        if k < 0:
            return None
        r = k - Fraction("273.15") if vers == "c" else k * Fraction(9, 5) - Fraction("459.67") if vers == "f" else k
    else:
        if v < 0:
            return None
        r = v * a["facteur"] / b["facteur"]
    if not _fini(r):
        return None
    t, exact = dire(r, 2)
    return {"ok": True, "texte": "%s %s %s %s%s %s." % (
        dire(v)[0], a["noms"][abs(v) >= 2], "font" if abs(v) >= 2 else "fait", "" if exact else "environ ", t,
        b["noms"][abs(r) >= 2])}


def _quantite(j, i):
    """Nombre puis unité : (valeur, unité, indice suivant)."""
    signe = 1
    if j[i:i + 1] in (["-"], ["moins"], ["\u2212"]):
        signe, i = -1, i + 1
    n = _nombre(j, i)
    u = _unite(j, n[1]) if n else None
    return (n[0] * signe, u[0], u[1]) if u else None


def _conversion(j, combien):
    # « combien de grammes dans 3 onces », « combien d'onces font 250 grammes »
    if combien and j[:1] in (["de"], ["d"]):
        u = _unite(j, 1)
        if u is None:
            return None
        for lien in (("dans",), ("font",), ("fait",), ("pour",), ("y", "a", "t", "il", "dans"), ("il", "y", "a", "dans")):
            if tuple(j[u[1]:u[1] + len(lien)]) == lien:
                q = _quantite(j, u[1] + len(lien))
                return _convertir(q[0], q[1], u[0]) if q and q[2] == len(j) else None
        return None
    # « 250 grammes en onces », « 250 grammes ça fait combien en onces »
    q = _quantite(j, 0)
    if q is None:
        return None
    for lien in (("en",), ("ca", "fait", "combien", "en"), ("ca", "fait", "combien", "d"), ("ca", "fait", "combien", "de"),
                 ("font", "combien", "d"), ("font", "combien", "de")):
        if tuple(j[q[2]:q[2] + len(lien)]) == lien:
            u = _unite(j, q[2] + len(lien))
            return _convertir(q[0], q[1], u[0]) if u and u[1] == len(j) else None
    return None


def repondre(texte):
    """{"ok", "texte"} si TOUTE la phrase est un calcul ou une conversion ; None au moindre doute. Ne lève jamais."""
    try:
        j = _jetons(texte)
        if not j:
            return None
        j = _couper(_couper(j, POLIS_DEBUT), POLIS_FIN, fin=True)
        reste = _couper(j, DEBUTS)
        return _calcul(reste) or _conversion(reste, combien=reste != j)
    except Exception:                                              # noqa: BLE001 (une phrase ne casse jamais la route)
        return None

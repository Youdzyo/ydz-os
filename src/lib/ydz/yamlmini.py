"""Lecteur YAML minimal (1.0.67), pour les fichiers compose du catalogue seulement. Bibliothèque standard, aucune
dépendance, aucune exécution.

Il lit le SOUS-ENSEMBLE de YAML que ces fichiers emploient : dictionnaires et listes en blocs, textes nus ou entre
guillemets, blocs « | » et « > », listes et dictionnaires en ligne ([a, b], {a: b}) sur une seule ligne, commentaires.
Toute valeur scalaire est rendue en TEXTE (« 0.5 », « true »), une valeur absente en texte vide : comme le chargeur
« BaseLoader » de PyYAML, avec lequel l'essai 1.0.67-apps.py le compare sur tout le catalogue.

Tout ce qu'il ne connaît pas (ancres, alias, étiquettes, fusion « << », tabulations, plusieurs documents, clé en double,
texte sur plusieurs lignes) lève ErreurYaml : jamais une lecture approximative. L'appelant traite alors le fichier comme
« illisible », donc comme le cas le plus sensible.
"""
import re

PROFONDEUR = 40
TAILLE_MAX = 200_000
LIGNE_MAX = 2000               # A67-10 : une ligne plus longue n'est pas lue (coût de l'analyse, borné)
RE_CLE = re.compile(r"""^(?:"((?:[^"\\]|\\.)*)"|'((?:[^']|'')*)'|([^\s"'\[\]{}#&*!|>%@`,?:-][^#]*?|-[^\s#][^#]*?))\s*:(?:\s+(.*)|)$""")
RE_AMBIGU = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029\ufeff]")
RE_BLOC = re.compile(r"^([|>])([+-]?)$")
ECHAPPEMENTS = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "/": "/", "0": "\0", "e": "\x1b", " ": " "}


class ErreurYaml(ValueError):
    pass


def _double(t):
    """Texte entre guillemets doubles (sans eux) : échappements usuels."""
    out, i = [], 0
    while i < len(t):
        c = t[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        s = t[i + 1:i + 2]
        n = {"x": 2, "u": 4, "U": 8}.get(s)
        if n:
            h = t[i + 2:i + 2 + n]
            if not re.fullmatch(r"[0-9A-Fa-f]{%d}" % n, h) or int(h, 16) > 0x10FFFF:
                raise ErreurYaml("échappement invalide")
            out.append(chr(int(h, 16)))
            i += 2 + n
        elif s in ECHAPPEMENTS and s:
            out.append(ECHAPPEMENTS[s])
            i += 2
        else:
            raise ErreurYaml("échappement inconnu")
    return "".join(out)


def _sans_commentaire(t):
    """Retire « # … » (précédé d'une espace, hors guillemets) et les espaces de fin."""
    guillemet, i = None, 0
    while i < len(t):
        c = t[i]
        if guillemet == '"' and c == "\\":
            i += 2
            continue
        if guillemet:
            if c == guillemet:
                guillemet = None
        elif c in "\"'" and (i == 0 or t[i - 1] in " [{,:"):
            guillemet = c
        elif c == "#" and (i == 0 or t[i - 1] == " "):
            return t[:i].rstrip()
        i += 1
    return t.rstrip()


def _texte_nu(t, en_ligne=False):
    if t[:1] in "&*!%@`|>?" and t[:1] or t.startswith("- ") or t in ("-", "<<"):
        raise ErreurYaml("forme YAML non prise en charge")
    if ": " in t or t.endswith(":") or (en_ligne and re.search(r"[\[\]{}]", t)):
        raise ErreurYaml("texte ambigu")
    return t


class _Ligne:
    """Lecture d'une valeur en ligne : [a, b], {a: b}, "…", '…' ou texte nu."""

    def __init__(self, t):
        self.t, self.i = t, 0

    def _espaces(self):
        while self.t[self.i:self.i + 1] == " ":
            self.i += 1

    def _guillemets(self):
        q = self.t[self.i]
        debut = self.i = self.i + 1
        while self.i < len(self.t):
            c = self.t[self.i]
            if q == '"' and c == "\\":
                self.i += 2
                continue
            if c == q:
                if q == "'" and self.t[self.i + 1:self.i + 2] == "'":
                    self.i += 2
                    continue
                brut = self.t[debut:self.i]
                self.i += 1
                return _double(brut) if q == '"' else brut.replace("''", "'")
            self.i += 1
        raise ErreurYaml("guillemet non fermé")

    def _nu(self, fins):
        d = self.i
        while self.i < len(self.t) and self.t[self.i] not in fins:
            self.i += 1
        return self.t[d:self.i].strip()

    def valeur(self, prof=0):
        if prof > PROFONDEUR:
            raise ErreurYaml("trop imbriqué")
        self._espaces()
        c = self.t[self.i:self.i + 1]
        if c == "[":
            return self._suite("]", prof)
        if c == "{":
            return self._suite("}", prof)
        if c and c in "\"'":
            return self._guillemets()
        return _texte_nu(self._nu(",]}"), True)

    def _suite(self, fin, prof):
        self.i += 1
        out = [] if fin == "]" else {}
        while True:
            self._espaces()
            c = self.t[self.i:self.i + 1]
            if not c:
                raise ErreurYaml("liste en ligne non fermée (ou sur plusieurs lignes)")
            if c == fin:
                self.i += 1
                return out
            if fin == "]":
                if c == ",":
                    raise ErreurYaml("élément vide")
                out.append(self.valeur(prof + 1))
            else:
                # A67-02 : une clé en ligne passe par le même contrôle qu'une valeur : étiquetée (!!str), ancrée (&a), « ? »,
                # alias… elle n'est jamais prise pour une clé ordinaire. Clé nue : « : » doit être suivi d'une espace.
                nue = c not in "\"'"
                k = _texte_nu(self._nu(":,}"), True) if nue else self._guillemets()
                self._espaces()
                if nue and self.t[self.i + 1:self.i + 2] not in (" ", "[", "{"):
                    raise ErreurYaml("clé en ligne ambiguë")
                if self.t[self.i:self.i + 1] != ":" or not k or k in out or k == "<<":
                    raise ErreurYaml("dictionnaire en ligne invalide")
                self.i += 1
                out[k] = self.valeur(prof + 1)
            self._espaces()
            c = self.t[self.i:self.i + 1]
            if c == ",":
                self.i += 1
            elif c != fin:
                raise ErreurYaml("séparateur attendu")

    def tout(self):
        v = self.valeur()
        self._espaces()
        if self.i != len(self.t):
            raise ErreurYaml("texte en trop après une valeur")
        return v


class _Blocs:
    def __init__(self, texte):
        self.brutes = texte.splitlines()
        self.i = 0                       # prochaine ligne brute
        self.tete = None                 # (indentation, contenu) déjà lue

    def voir(self):
        """Prochaine ligne utile (indentation, contenu sans commentaire), sans la consommer."""
        while self.tete is None and self.i < len(self.brutes):
            l = self.brutes[self.i]
            self.i += 1
            nu = l.lstrip(" ")
            if nu.startswith("\t") or "\t" in l[:len(l) - len(nu) + 1]:
                raise ErreurYaml("tabulation")
            c = _sans_commentaire(nu)
            if not c:
                continue
            if len(nu) == len(l) and (c in ("---", "...") or c.startswith(("--- ", "%"))):
                raise ErreurYaml("plusieurs documents ou directive")
            self.tete = (len(l) - len(nu), c)
        return self.tete

    def scalaire_bloc(self, indent, genre, reste):
        """Bloc « | » ou « > » : lignes plus indentées que `indent`, prises telles quelles."""
        lignes, marge = [], None
        while self.i < len(self.brutes):
            l = self.brutes[self.i]
            if l.strip():
                n = len(l) - len(l.lstrip(" "))
                if n <= indent:
                    break
                marge = n if marge is None else marge
                if n < marge:
                    raise ErreurYaml("bloc mal indenté")
                lignes.append(l[marge:])
            else:
                lignes.append("")
            self.i += 1
        vides = 0
        while lignes and lignes[-1] == "":
            lignes.pop()
            vides += 1
        if genre == ">":
            if any(x == "" or x.startswith(" ") for x in lignes):
                raise ErreurYaml("bloc « > » trop complexe")
            t = " ".join(lignes)
        else:
            t = "\n".join(lignes)
        return t if reste == "-" or not lignes else t + "\n" * (1 + (vides if reste == "+" else 0))

    def valeur(self, texte, indent, prof):
        """Valeur écrite après « clé: » (ou « - »)."""
        m = RE_BLOC.match(texte)
        if m:
            return self.scalaire_bloc(indent, m.group(1), m.group(2))
        if texte[:1] in "[{\"'":
            return _Ligne(texte).tout()
        v = _texte_nu(texte)
        s = self.voir()
        if s and s[0] > indent:
            raise ErreurYaml("texte sur plusieurs lignes")
        return v

    def bloc(self, indent, prof=0):
        if prof > PROFONDEUR:
            raise ErreurYaml("trop imbriqué")
        t = self.voir()[1]
        return self.liste(indent, prof) if t == "-" or t.startswith("- ") else self.dico(indent, prof)

    def liste(self, indent, prof):
        out = []
        while True:
            s = self.voir()
            if not s or s[0] < indent or (s[0] == indent and not (s[1] == "-" or s[1].startswith("- "))):
                return out
            if s[0] != indent:
                raise ErreurYaml("indentation inattendue")
            reste = s[1][1:]
            nu = reste.lstrip(" ")
            self.tete = None
            if not nu:
                n = self.voir()
                out.append(self.bloc(n[0], prof + 1) if n and n[0] > indent else "")
            elif nu == "-" or nu.startswith("- ") or RE_CLE.match(nu) and nu[:1] not in "[{":
                colonne = indent + 1 + len(reste) - len(nu)
                self.tete = (colonne, nu)            # « - clé: valeur » : un bloc qui commence sur cette ligne
                out.append(self.bloc(colonne, prof + 1))
            else:
                out.append(self.valeur(nu, indent, prof))

    def dico(self, indent, prof):
        out = {}
        while True:
            s = self.voir()
            if not s or s[0] < indent:
                return out
            if s[0] != indent or s[1] == "-" or s[1].startswith("- "):
                raise ErreurYaml("indentation inattendue")
            m = RE_CLE.match(s[1])
            if not m:
                raise ErreurYaml("« clé: valeur » attendu")
            k = _double(m.group(1)) if m.group(1) is not None else m.group(2).replace("''", "'") \
                if m.group(2) is not None else m.group(3)
            if k in out or k == "<<":
                raise ErreurYaml("clé en double ou fusion")
            v = m.group(4) or ""
            self.tete = None
            if v:
                out[k] = self.valeur(v, indent, prof)
                continue
            n = self.voir()
            if n and (n[0] > indent or (n[0] == indent and (n[1] == "-" or n[1].startswith("- ")))):
                out[k] = self.bloc(n[0], prof + 1)
            else:
                out[k] = ""


def lire(texte):
    """Le document (dict, liste ou texte). Lève ErreurYaml si la moindre chose sort du sous-ensemble connu."""
    if not isinstance(texte, str) or len(texte) > TAILLE_MAX:
        raise ErreurYaml("fichier absent ou trop gros")
    # tabulations, retours chariot et séparateurs de ligne exotiques : les lecteurs YAML ne les comprennent pas tous pareil
    if RE_AMBIGU.search(texte, 1 if texte.startswith("\ufeff") else 0):
        raise ErreurYaml("caractère de contrôle")
    if any(len(l) > LIGNE_MAX for l in texte.splitlines()):
        raise ErreurYaml("ligne trop longue")
    b = _Blocs(texte.lstrip("\ufeff"))
    s = b.voir()
    if s is None:
        return {}
    v = b.bloc(s[0])
    if b.voir() is not None:
        raise ErreurYaml("texte en trop")
    return v

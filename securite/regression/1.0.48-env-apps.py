#!/usr/bin/env python3
"""Régression 1.0.48 — le fichier .env d'une app ne peut plus être détourné par un réglage (constat G2-01).

    python3 securite/regression/1.0.48-env-apps.py [dossier src]

Chaque réglage d'une app est écrit sur une ligne CLE='valeur'. Docker Compose laisse une barre oblique inverse
protéger l'apostrophe qui suit : avant la 1.0.48, une valeur finissant par une barre oblique inverse avalait
l'apostrophe fermante, et la ligne suivante était relue comme une autre variable. L'essai relit le fichier produit
avec la même règle que Compose et exige que chaque variable garde exactement la valeur voulue.
"""
import json
import os
import random
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True

from ydz import apps as AP               # noqa: E402
from ydz.core import ApiError            # noqa: E402

echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""))
    if not ok:
        echecs.append(ident)


def relire(texte):
    """Relit un .env comme Docker Compose : CLE=, puis une valeur entre apostrophes qui va jusqu'à la première
    apostrophe NON précédée d'une barre oblique inverse (elle peut donc enjamber des lignes), ou une valeur nue
    jusqu'à la fin de la ligne."""
    env, i, n = {}, 0, len(texte)
    while i < n:
        while i < n and texte[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        if texte[i] == "#":
            while i < n and texte[i] != "\n":
                i += 1
            continue
        j = texte.find("=", i)
        fin_ligne = texte.find("\n", i)
        if j < 0 or (0 <= fin_ligne < j):
            i = n if fin_ligne < 0 else fin_ligne + 1
            continue
        cle = texte[i:j].strip()
        i = j + 1
        if i < n and texte[i] == "'":
            k = i + 1
            while k < n and not (texte[k] == "'" and texte[k - 1] != "\\"):
                k += 1
            env[cle] = texte[i + 1:k]
            i = k + 1                                   # ce qui suit sur la même ligne est relu comme une affectation
        else:
            k = n if fin_ligne < 0 else fin_ligne
            env[cle] = texte[i:k].split(" #")[0].strip()
            i = k
    return env


def app(nom):
    return json.load(open(os.path.join(SRC, "apps", nom, "app.json"), encoding="utf-8"))


def refuse(fiche, reglages, precedent=None):
    try:
        AP.check_settings(fiche, reglages, precedent)
        return False
    except ApiError as e:
        return e.status == 400


# ------------------------------------------------------------------------------------------ 1. le cas trouvé par l'audit
kopia = app("kopia")
cles = {s["cle"]: s for s in kopia["reglages"]}
verifier("E0", {"DESTINATION", "MDP_DEPOT", "MDP_WEB"} <= set(cles) and "${DESTINATION}" in open(
    os.path.join(SRC, "apps", "kopia", "compose.yml"), encoding="utf-8").read(),
    "l'app de l'exemple monte bien un dossier choisi par réglage")
piege = {"MDP_DEPOT": "aaaaaaaa\\", "MDP_WEB": "DESTINATION=/ #"}
verifier("E1", refuse(kopia, piege), "une valeur qui finit par une barre oblique inverse est refusée")
# la preuve que le relecteur de l'essai voit bien le défaut : l'ancienne écriture, sans contrôle, se laissait détourner
ancien = "".join("%s='%s'\n" % (k, v) for k, v in sorted({"DESTINATION": "/srv/ydz", **piege}.items()))
verifier("E2", relire(ancien).get("DESTINATION") == "/", "le relecteur de l'essai reproduit le détournement sur l'ancienne écriture",
         relire(ancien))
for ident, valeur in (("E3", "a\\b"), ("E4", "\\"), ("E5", "fin\\\\"), ("E6", "a'b"), ("E7", "a\nB=1"), ("E8", "a\rb"),
                      ("E9", "a\tb"), ("E10", "a\x00b"), ("E11", "a B=1"), ("E12", "a\u0085b"), ("E13", "a\x1bb"),
                      ("E14", "x" * 257)):
    verifier(ident, refuse(kopia, {"MDP_WEB": valeur}), "refusé : %r" % valeur[:14])
verifier("E15", refuse(kopia, {}, {"MDP_DEPOT": "ancienne\\", "MDP_WEB": "motdepasse-web"}),
         "une ancienne valeur déjà enregistrée avec une barre oblique inverse n'est pas réécrite telle quelle")
bon = AP.check_settings(kopia, {"MDP_DEPOT": 'Très "bon" mot de passe #1 = $HOME é', "MDP_WEB": "autre-mot-de-passe"})
verifier("E16", relire(AP.env_text(bon)) == bon, "guillemets doubles, dièse, égal, dollar, accents : acceptés et relus à l'identique")

# ------------------------------------------------------------------------------------------ 2. le dernier rempart
for ident, env in (("R1", {"A": "x\\"}), ("R2", {"A": "x'y"}), ("R3", {"A": "x\ny"}), ("R4", {"A B": "x"}),
                   ("R5", {"A=B": "x"}), ("R6", {"A\nB": "x"}), ("R7", {"A": 12}), ("R8", {"A": "x" * 2000}),
                   ("R9", {"": "x"}), ("R10", {"A": None})):
    try:
        AP.env_text(env)
        ok = False
    except ApiError as e:
        ok = e.status == 400
    verifier(ident, ok, "env_text refuse d'écrire %r" % (list(env.items())[0],) if len(str(env)) < 60 else "env_text refuse une valeur trop longue")

# ------------------------------------------------------------------------------------------ 3. au hasard, tirages fixés
alea = random.Random(1048)
ALPHABET = list("abcXYZ019 _-./:=#$\"'\\\n\r\t{}()*é€") + [" ", "\x00", "DESTINATION=/", "\\'", "' #", "\\\n"]
fiche = {"reglages": [{"cle": k, "nom": k, "type": "texte"} for k in ("A_AVANT", "B_PIEGE", "C_APRES", "D_DOSSIER")]}
acceptes = refuses = detournes = 0
for _ in range(20000):
    valeurs = {k: "".join(alea.choice(ALPHABET) for _ in range(alea.randint(0, 9))) for k in ("A_AVANT", "B_PIEGE", "C_APRES")}
    try:
        env = AP.check_settings(fiche, valeurs)
        env["D_DOSSIER"] = "/srv/ydz/donnees"
        env["YDZ_DATA"] = "/var/lib/ydz/donnees/x"
        acceptes += 1
        if relire(AP.env_text(env)) != env:
            detournes += 1
    except ApiError:
        refuses += 1
verifier("H1", detournes == 0 and acceptes > 300 and refuses > 300,
         "20 000 jeux de réglages au hasard : aucun ne change une autre variable (%d acceptés, %d refusés)" % (acceptes, refuses),
         detournes)

# ------------------------------------------------------------------------------------------ 4. tout le catalogue
casse = []
for nom in sorted(os.listdir(os.path.join(SRC, "apps"))):
    fiche = app(nom)
    donne = {}
    for s in fiche.get("reglages", []):
        if s.get("requis") and not s.get("defaut") and not s.get("genere"):
            donne[s["cle"]] = None                      # valeur à fournir par Justin : hors sujet ici
    try:
        env = AP.check_settings(dict(fiche, reglages=[s for s in fiche.get("reglages", []) if s["cle"] not in donne]), {})
        env.update({"YDZ_DATA": "/var/lib/ydz/donnees/" + nom, "YDZ_HOTE": "forge", "YDZ_IP": "192.168.1.2", "YDZ_TZ": "Europe/Paris"})
        if relire(AP.env_text(env)) != env:
            casse.append(nom)
    except ApiError as e:
        casse.append("%s : %s" % (nom, e.message[:60]))
verifier("C1", not casse, "les valeurs par défaut des %d apps du catalogue restent acceptées et relues à l'identique"
         % len(os.listdir(os.path.join(SRC, "apps"))), casse[:5])

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

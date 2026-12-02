#!/usr/bin/env python3
"""Régression 1.0.40 — service de la tour : personnage de chaque agent, verrou de l'équipe, textes nettoyés,
enregistrement de l'état et réponses de l'API qui ne peuvent plus se bloquer sur un caractère inencodable.

    python3 securite/regression/1.0.40-demon.py [dossier lib]        (par défaut : src/lib)

Aucun réseau, aucun fichier écrit : le système est factice (ydz.sysapi.FakeSystem, fichiers en mémoire).
Les caractères spéciaux sont fabriqués à partir de leur numéro : aucun caractère invisible n'est écrit ici.
"""
import io
import json
import os
import sys
import threading
import time

LIB = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src", "lib")
sys.path.insert(0, os.path.abspath(LIB))

from ydz import agents as A            # noqa: E402
from ydz import config                 # noqa: E402
from ydz import server                 # noqa: E402
from ydz.core import ApiError          # noqa: E402
from ydz.sysapi import FakeSystem      # noqa: E402

ETAT = "/var/lib/ydz/etat.json"
DEMI = chr(0xD800)                      # un demi-codet UTF-16 isolé : accepté par json.loads, refusé par UTF-8
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail else ""))
    if not ok:
        echecs.append(ident)


class Compteur(FakeSystem):
    """FakeSystem qui compte les écritures et refuse, comme le vrai, ce qui ne s'encode pas en UTF-8."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.ecritures = 0

    def write(self, path, data, mode=None):
        data.encode("utf-8")            # le vrai System.write ouvre le fichier en UTF-8 strict
        self.ecritures += 1
        super().write(path, data, mode)


class FauxNoeud:
    def __init__(self, sysf):
        self.state = config.State(sysf, ETAT)


class FauxHub:
    def __init__(self, fichiers=None):
        self.sys = Compteur(files=fichiers or {})
        self.node = FauxNoeud(self.sys)

    def nodes(self, *_):
        return []


def equipe(fichiers=None):
    h = FauxHub(fichiers)
    return h, A.Agents(h)


def sur_disque(h):
    return json.loads(h.sys.files[ETAT])["agents"]


def sprites(liste):
    return [a["perso"].get("sprite") for a in liste]


# ---------------------------------------------------------------------------------------------- textes
propre = A.nettoyer("Doc" + DEMI + "teur")
verifier("N1", propre == "Docteur", "nettoyer() retire un demi-codet UTF-16 isolé", repr(propre))
tous = "".join(chr(c) for c in (0x00, 0x07, 0x1F, 0x7F, 0x85, 0x9F, 0x200B, 0x200F, 0x2028, 0x2029, 0x202A, 0x202E, 0x2060, 0x2066, 0x2069,
                                0xFEFF, 0xD800, 0xDBFF, 0xDC00, 0xDFFF))
verifier("N2", A.nettoyer("a" + tous + "b") == "ab", "contrôles, marques invisibles, marques de sens d'écriture : retirés",
         repr(A.nettoyer("a" + tous + "b")))
verifier("N3", A.nettoyer("Zoé " + chr(0x1F600) + " " + chr(0x4E2D)) == "Zoé " + chr(0x1F600) + " " + chr(0x4E2D),
         "accents, émoji et idéogrammes sont gardés")
verifier("N4", A.nettoyer("x" * 500, 24) == "x" * 24 and A.nettoyer(None) == "" and A.nettoyer(12) == "" and A.nettoyer(["a"]) == "",
         "longueur bornée ; tout ce qui n'est pas une chaîne donne une chaîne vide")
verifier("N5", "<" not in A.nettoyer("<b onclick=\"x\">`") and ">" not in A.nettoyer("<b>") and '"' not in A.nettoyer('"'),
         "le balisage reste neutralisé (chevrons, guillemets, accent grave)")
A.nettoyer(tous * 50).encode("utf-8")
verifier("N6", True, "le texte nettoyé s'encode toujours en UTF-8")

# ------------------------------------------------------------------------------------------ personnages
ok_valides = all(A.personnage_valide(n) for n in range(24) if n != 20)
refuses = [20, -1, 24, 99, True, False, 5.0, "5", None, [5], {"n": 5}, 2 ** 70, float("nan")]
verifier("P1", ok_valides and not any(A.personnage_valide(n) for n in refuses),
         "un personnage valide : entier de 0 à 23, sauf 20 (le patron) ; ni booléen, ni décimal, ni texte",
         [n for n in refuses if A.personnage_valide(n)])
pris, tires = set(), []
for rang in range(23):
    n = A.personnage_libre(pris, rang)
    tires.append(n)
    pris.add(n)
verifier("P2", len(set(tires)) == 23 and 20 not in tires and tires[:6] == [11, 0, 15, 6, 17, 21],
         "personnage_libre : les 23 personnages, tous différents, jamais celui du patron, ceux des bureaux d'abord", tires[:8])
verifier("P3", A.personnage_libre(set(range(24)), 3) == 6 and A.personnage_libre(set(), "x") == 11 and A.personnage_libre(set(), True) == 11,
         "tous pris, ou rang farfelu : un personnage valide quand même")
verifier("P4", A.couleur_valide("#A1b2C3") and not any(A.couleur_valide(v) for v in ("#A1b2C3\n", " #A1b2C3", "#A1b2C", "#A1b2C3;x", "A1b2C3", None, 0xA1B2C3, ["#A1b2C3"])),
         "une couleur : « # » et six chiffres hexadécimaux, la chaîne entière (un retour à la ligne derrière est refusé)")

# ------------------------------------------------------------------------------------- équipe neuve
h, ag = equipe()
ag.start()
r = ag.roster()
verifier("E1", [a["nom"] for a in r] == ["Docteur", "Scout", "Pixel"] and sprites(r) == [11, 0, 15] and sprites(sur_disque(h)) == [11, 0, 15],
         "tour neuve : trois agents, chacun son personnage, enregistrés", sprites(r))

# ------------------------------------------------------------------------------- équipe d'avant la 1.0.40
ancienne = [{"id": "a%d" % i, "nom": n, "couleur": "#5AA9E6", "perso": {"peau": "#E8B98A", "accessoire": "aucun"}, "bureau": {"decor": "ecran"},
             "personnalite": "", "phrases": []} for i, n in enumerate(["Agent", "Agent", "Agent", "Agent"])]
h, ag = equipe({ETAT: json.dumps({"agents": ancienne, "autre": {"gardé": 1}})})
avant = h.sys.ecritures
ag.start()
r1 = ag.roster()
apres_1 = h.sys.ecritures
ag.status()                                   # la première lecture des réglages crée le sujet et la clé du Canal Claude (une écriture, sans rapport)
apres_2 = h.sys.ecritures
for _ in range(50):
    ag.roster(); ag.snapshot(); ag.status()
verifier("M1", sprites(r1) == [11, 0, 15, 6] and sprites(sur_disque(h)) == [11, 0, 15, 6],
         "équipe d'avant : chacun reçoit le personnage que l'écran lui donnait déjà (selon son rang)", sprites(r1))
verifier("M2", apres_1 - avant == 1 and h.sys.ecritures == apres_2,
         "migration écrite une seule fois ; ensuite, lire l'équipe cent cinquante fois n'écrit plus rien", (apres_1 - avant, h.sys.ecritures - apres_2))
verifier("M3", json.loads(h.sys.files[ETAT])["autre"] == {"gardé": 1} and all(a["perso"].get("peau") == "#E8B98A" for a in sur_disque(h)),
         "la migration ne touche à rien d'autre (autres réglages, reste de la fiche)")
verifier("M4", "sprite" not in ancienne[0]["perso"], "la migration travaille sur des copies (la liste d'origine n'est pas modifiée)")

bizarre = [dict(ancienne[0], id="b0", perso={"sprite": 20}), dict(ancienne[0], id="b1", perso={"sprite": "3"}),
           dict(ancienne[0], id="b2", perso={"sprite": True}), dict(ancienne[0], id="b3", perso={"sprite": 99}),
           dict(ancienne[0], id="b4", perso="pas un objet"), dict(ancienne[0], id="b5", perso={"sprite": 7})]
h, ag = equipe({ETAT: json.dumps({"agents": bizarre})})
r = ag.roster()
verifier("M5", all(A.personnage_valide(n) for n in sprites(r)) and len(set(sprites(r))) == 6 and sprites(r)[5] == 7,
         "fiches trafiquées (personnage du patron, texte, booléen, hors bornes, perso absent) : corrigées, le choix valide est gardé", sprites(r))

# ------------------------------------------------------------ audit A40-01 : le service démarre toujours
class DisquePlein(Compteur):
    def write(self, path, data, mode=None):
        raise OSError(28, "No space left on device")


demarre = []
for abime in (5, True, 2.5, "equipe", {"a": 1}, None, [], [5, "x", None, {"sans": "id"}, {"id": ""}, {"id": 7}]):
    h, ag = equipe({ETAT: json.dumps({"agents": abime})})
    try:
        ag.start()
        r = ag.roster()
        ag.snapshot(); ag.status()
        demarre.append([a["nom"] for a in r] == ["Docteur", "Scout", "Pixel"] and sprites(sur_disque(h)) == [11, 0, 15])
    except Exception as ex:                      # noqa: BLE001
        demarre.append(repr(ex))
verifier("D1", all(x is True for x in demarre), "état abîmé (« agents » = nombre, booléen, texte, objet, entrées qui ne sont pas des fiches) : le service démarre, équipe par défaut", [x for x in demarre if x is not True][:2])
melange = [5, dict(ancienne[0], id="ok1"), "x", {"id": ""}, dict(ancienne[1], id="ok2")]
h, ag = equipe({ETAT: json.dumps({"agents": melange})})
ag.start()
verifier("D2", [a["id"] for a in ag.roster()] == ["ok1", "ok2"] and sprites(ag.roster()) == [11, 0] and [a["id"] for a in sur_disque(h)] == ["ok1", "ok2"],
         "des entrées illisibles au milieu de vraies fiches : écartées, les vraies fiches sont gardées et mises à niveau", [a.get("id") for a in ag.roster()])
hd = FauxHub()
hd.sys = DisquePlein(files={ETAT: json.dumps({"agents": ancienne})})
hd.node = FauxNoeud(hd.sys)
agd = A.Agents(hd)
try:
    agd.start()
    plein = True
except Exception as ex:                          # noqa: BLE001
    plein = repr(ex)
verifier("D3", plein is True, "disque plein au démarrage (la mise à niveau de l'équipe ne peut pas s'écrire) : le service démarre quand même", plein)
try:
    ag.annuler("inconnu-%d" % 1)
    inc = False
except ApiError as ex:
    inc = ex.status == 404
verifier("D4", inc and "inconnu-1" not in ag.runs, "annuler la tâche d'un agent inconnu : 404, rien n'est créé en mémoire (audit P-04)")
canal = ag.canal
poisons = [{"sig": "0" * 64, "ts": float("nan")}, {"sig": "0" * 64, "ts": float("inf")}, {"sig": "0" * 64, "ts": "x"}, {"sig": "0" * 64, "ts": 10 ** 400},
           {"sig": "0" * 64, "ts": 0, "agent": DEMI, "progression": float("nan"), "nonce": DEMI}, {"sig": "0" * 64, "ts": 0, "progression": "abc", "nonce": "n"}, [], None, 5]
try:
    res = [canal.verifier(p, "cle", 0) for p in poisons]
    poison = all(x is None for x in res)
except Exception as ex:                          # noqa: BLE001
    poison = repr(ex)
verifier("D5", poison is True, "Canal Claude : un événement empoisonné (NaN, infini, demi-codet) est ignoré sans erreur (audit P-03)", poison)
autres = "".join(chr(c) for c in (0xAD, 0x061C, 0x115F, 0x3164, 0xFFA0, 0xE0001, 0xE0041, 0xE007F))
verifier("D6", A.nettoyer("a" + autres + "b") == "ab", "autres caractères invisibles (trait d'union conditionnel, remplissages, caractères « tag ») : retirés", repr(A.nettoyer("a" + autres + "b")))

# ---------------------------------------------------------------------------------------------- créer
h, ag = equipe()
ag.start()
for i in range(3):
    ag.creer("Recrue %d" % i)
r = ag.roster()
try:
    ag.creer("De trop")
    refus = False
except ApiError as ex:
    refus = ex.status == 409
verifier("C1", len(r) == 6 and len(set(sprites(r))) == 6 and 20 not in sprites(r) and sprites(sur_disque(h)) == sprites(r),
         "six agents : six personnages différents, jamais celui du patron, enregistrés", sprites(r))
verifier("C2", refus and len(ag.roster()) == 6, "un septième agent est refusé (409)")
nom = ag.configurer(r[3]["id"], {"nom": "Lu" + DEMI + "na" + chr(0x202E)})["nom"]
h2, ag2 = equipe()
ag2.start()
cree = ag2.creer("Ré" + DEMI + "mi" + chr(0x200B))
verifier("C3", nom == "Luna" and cree["nom"] == "Rémi" and sur_disque(h2)[3]["nom"] == "Rémi",
         "un nom avec demi-codet ou marque invisible est nettoyé, à la création comme à la modification", (nom, cree["nom"]))

# ------------------------------------------------------------------------------------------ configurer
h, ag = equipe()
ag.start()
ident = ag.roster()[1]["id"]
avant = h.sys.ecritures
ag.configurer(ident, {"action": "configurer", "id": ident, "nom": "Éclair", "couleur": "#112233", "personnalite": "vif",
                      "phrases": ["Go !", "", 12, chr(0x0007), "x" * 200], "perso": {"sprite": 5, "peau": "#010203", "accessoire": "lunettes"},
                      "bureau": {"decor": "plante"}})
d = sur_disque(h)[1]
verifier("F1", h.sys.ecritures == avant + 1 and d["nom"] == "Éclair" and d["couleur"] == "#112233" and d["perso"]["sprite"] == 5
         and d["perso"]["peau"] == "#010203" and d["perso"]["accessoire"] == "lunettes" and d["bureau"]["decor"] == "plante"
         and d["phrases"] == ["Go !", "x" * 80] and d["personnalite"] == "vif",
         "personnaliser un agent s'enregistre vraiment (avant : rien n'était écrit, réglages perdus au redémarrage)", d["perso"])
relu = A.Agents(type("H", (), {"sys": h.sys, "node": FauxNoeud(h.sys), "nodes": lambda self, *_: []})())
verifier("F2", relu.roster()[1]["perso"]["sprite"] == 5 and relu.roster()[1]["nom"] == "Éclair",
         "après un redémarrage du service (état relu du disque), le personnage choisi est toujours là")
for mauvais in (20, True, False, 5.0, "7", None, -1, 24, [3], {"n": 3}, 2 ** 70):
    ag.configurer(ident, {"perso": {"sprite": mauvais}})
verifier("F3", ag.roster()[1]["perso"]["sprite"] == 5 and sur_disque(h)[1]["perso"]["sprite"] == 5,
         "le personnage du patron, un booléen, un décimal, un texte, un nombre hors bornes : ignorés, le choix reste")
ag.configurer(ident, {"couleur": "#AABBCC\n", "perso": {"peau": "#AABBCC\n", "cheveux": "rouge", "vetements": 12, "accessoire": ["lunettes"], "inconnu": "x"}})
d = sur_disque(h)[1]
verifier("F4", d["couleur"] == "#112233" and d["perso"]["peau"] == "#010203" and "inconnu" not in d["perso"] and d["perso"]["accessoire"] == "lunettes",
         "couleurs mal formées et champs inconnus : ignorés, rien d'autre que la liste connue n'entre dans la fiche", d["perso"])
try:
    ag.configurer("inconnu", {"nom": "x"})
    inconnu = False
except ApiError as ex:
    inconnu = ex.status == 404
verifier("F5", inconnu, "agent inconnu : 404, rien n'est modifié")
for corps in ({"perso": "x"}, {"perso": None}, {"perso": []}, {"bureau": 3}, {"phrases": "abc"}, {"nom": None}, {"nom": ["a"]}, {"personnalite": {"a": 1}}, {}):
    ag.configurer(ident, corps)
verifier("F6", sur_disque(h)[1]["nom"] == "Éclair" and sur_disque(h)[1]["perso"]["sprite"] == 5, "corps farfelus : aucune erreur, la fiche ne bouge pas")
avant = h.sys.ecritures
ag.supprimer(ident)
verifier("F7", len(sur_disque(h)) == 2 and h.sys.ecritures == avant + 1 and all(a["id"] != ident for a in ag.roster()), "retirer un agent s'enregistre")
json.dumps(ag.snapshot(), ensure_ascii=False).encode("utf-8")
json.dumps(ag.status(), ensure_ascii=False).encode("utf-8")
verifier("F8", True, "l'instantané de /api/etat et /api/agents s'encode en UTF-8")


# ------------------------------------------------------------------------------------------- verrou
class VerrouAbsent:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def course(avec_verrou, tours=60):
    """Deux requêtes « personnaliser » en même temps, sur deux agents différents. Sans verrou, chacune lit l'équipe,
    puis enregistre sa copie : la seconde efface le travail de la première. Renvoie le nombre de modifications perdues."""
    h, ag = equipe()
    ag.start()
    if not avec_verrou:
        ag.verrou_equipe = VerrouAbsent()
    lire = ag.state.get

    def lent(k, default=None):                   # laisse à l'autre fil le temps de lire la même liste
        v = lire(k, default)
        if k == "agents":
            time.sleep(0.002)
        return v
    ag.state.get = lent
    a, b = ag.roster()[0]["id"], ag.roster()[1]["id"]
    perdus = 0
    for i in range(tours):
        n1, n2 = "A%d" % i, "B%d" % i
        fils = [threading.Thread(target=ag.configurer, args=(a, {"nom": n1})), threading.Thread(target=ag.configurer, args=(b, {"nom": n2}))]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        r = {x["id"]: x["nom"] for x in sur_disque(h)}
        perdus += (r[a] != n1) + (r[b] != n2)
    return perdus


sans, avec = course(False), course(True)
verifier("V1", avec == 0, "deux personnalisations simultanées : aucune n'est perdue", "perdues : %d" % avec)
verifier("V2", sans > 0, "témoin : sans le verrou, le même essai perd des modifications (le test voit bien le défaut)", "perdues sans verrou : %d" % sans)

h, ag = equipe()
ag.start()
erreurs = []


def melange(k):
    try:
        for i in range(40):
            try:
                x = ag.creer("T%d-%d" % (k, i))
                ag.configurer(x["id"], {"nom": "U%d-%d" % (k, i), "perso": {"sprite": (k * 7 + i) % 24}})
                if i % 2:
                    ag.supprimer(x["id"])
            except ApiError as ex:
                if ex.status not in (404, 409):
                    raise
            r = ag.roster()
            if len(r) > A.MAX_AGENTS:
                erreurs.append("trop d'agents : %d" % len(r))
            ag.snapshot()
    except Exception as ex:                      # noqa: BLE001
        erreurs.append(repr(ex))


fils = [threading.Thread(target=melange, args=(k,)) for k in range(8)]
for f in fils:
    f.start()
for f in fils:
    f.join(60)
r = ag.roster()
verifier("V3", not erreurs and not any(f.is_alive() for f in fils) and len(r) <= A.MAX_AGENTS and len({a["id"] for a in r}) == len(r)
         and all(A.personnage_valide(n) for n in sprites(r)) and sprites(sur_disque(h)) == sprites(r),
         "huit fils qui créent, personnalisent et retirent en même temps : pas d'erreur, pas de blocage, jamais plus de six agents, disque = mémoire",
         erreurs[:2] or len(r))

# ------------------------------------------------------------------------------- état : jamais bloqué
sysf = Compteur()
st = config.State(sysf, ETAT)
st.set("nom_libre", "Sal" + DEMI + "on")
st.set("apres", "encore enregistrable")
relu = json.loads(sysf.files[ETAT])
sysf.files[ETAT].encode("utf-8")
verifier("S1", relu == {"nom_libre": "Sal" + DEMI + "on", "apres": "encore enregistrable"} and sysf.ecritures == 2,
         "une valeur avec demi-codet ne bloque plus l'enregistrement de l'état (écrit en ASCII échappé, relu à l'identique)")
st2 = config.State(sysf, ETAT)
st2.set("accent", "Zoé")
verifier("S2", json.loads(sysf.files[ETAT])["accent"] == "Zoé" and st2.get("nom_libre") == "Sal" + DEMI + "on", "au redémarrage, l'état est relu et reste enregistrable")
sysf = Compteur()
st = config.State(sysf, ETAT)
st.set("accent", "Zoé " + chr(0x1F600))
verifier("S3", "Zoé " + chr(0x1F600) in sysf.files[ETAT], "sans caractère fautif, l'état reste écrit en UTF-8 lisible (accents et émoji tels quels)")


# --------------------------------------------------------------------------- réponses : jamais en échec
class FauxClient(server.Handler):
    def __init__(self):                           # pas de connexion : on ne teste que la mise en forme de la réponse
        self.wfile = io.BytesIO()
        self.command = "GET"
        self.entetes = []

    def send_response(self, code, message=None):
        self.code = code

    def send_header(self, k, v):
        self.entetes.append((k, v))

    def end_headers(self):
        pass


c = FauxClient()
c._send(200, {"nom": "Sal" + DEMI + "on", "ok": True, "accent": "Zoé"})
corps = c.wfile.getvalue()
lu = json.loads(corps.decode("utf-8"))
longueur = dict(c.entetes).get("Content-Length")
verifier("R1", c.code == 200 and lu == {"nom": "Sal?on", "ok": True, "accent": "Zoé"} and longueur == str(len(corps)),
         "une réponse qui contient un demi-codet part quand même (remplacé par « ? »), JSON valide, longueur exacte", lu)
c = FauxClient()
c._event("etat", {"agents": [{"nom": "Sal" + DEMI + "on"}]})
ligne = c.wfile.getvalue().decode("utf-8")
verifier("R2", ligne.startswith("event: etat\ndata: ") and json.loads(ligne.split("data: ", 1)[1])["agents"][0]["nom"] == "Sal?on",
         "le flux d'événements ne s'interrompt plus sur un demi-codet")

print()
if echecs:
    print("ÉCHECS : " + ", ".join(echecs))
    sys.exit(1)
print("Tout passe")

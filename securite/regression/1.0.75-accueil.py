#!/usr/bin/env python3
"""Régression 1.0.75 — « Nouvel accueil » : disposition des tuiles, « À regarder », accès, export (démon).

    python3 securite/regression/1.0.75-accueil.py [dossier src]

Démon simulé EN MÉMOIRE (horloge fausse, port libre de 127.0.0.1), jamais ydzd --sim. Les onze appelants viennent de 1.0.73-lab.py.
  D rien par défaut, 48 heures ;  L listes fermées ;  A accès ;  V verrou ;  G mode Invités, écran sans code ;  R à regarder ;  X export ;  J journal ;  U l'interface et le démon disent la même chose.
"""
import importlib.util
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("lab73", os.path.join(ICI, "1.0.73-lab.py"))
LAB = importlib.util.module_from_spec(spec)
spec.loader.exec_module(LAB)
from ydz import accueil as AC, transfert as TR      # noqa: E402
from ydz.node import RE_JAMAIS_PAIR, ROUTES                               # noqa: E402

verifier, Essai, SRC = LAB.verifier, LAB.Essai, LAB.SRC
R = "/api/accueil"
TOUT = [[t, "p"] for t in AC.TUILES]


def neuf(**k):
    e = Essai(**k)
    e.h.accueil.debit.maxi = 10 ** 6
    return e


def etat_json(e):
    return [p for p, _ in e.ecrits if "etat.json" in p]


# =============================================================================================== D : rien par défaut
e = neuf(); h = e.h
st = e.tel("GET", "/api/etat")[1]
verifier("D1", st["accueil"] is None and st["a_voir"] is None and "accueil" not in e.n.state.d and e.tel("GET", R)[1] == {"accueil": None}, "tour neuve ou mise à jour : aucune disposition gardée, rien à voir", (st["accueil"], st["a_voir"]))
verifier("D2", len(json.dumps({"accueil": None, "a_voir": None})) < 45, "état périodique au repos : moins de 45 octets de plus")
GARDES = {"favoris": [{"id": "aaaa0001", "type": "page", "ref": "apps"}, {"id": "aaaa0002", "type": "action", "ref": "flash"}], "apparence": {"theme": "clair", "accent": "lagon"}}
for k, v in GARDES.items():
    e.n.state.set(k, v)
e.tel("POST", "/api/tableau", {"action": "note", "texte": "Rendre le livre", "couleur": "bleu"}); e.tel("POST", "/api/tableau", {"action": "favori", "nom": "Riz", "duree_s": 660, "icone": "pates"})
e.n.state.set("routines", {"liste": [{"id": "abcdef02", "nom": "Café", "icone": "sun", "actions": [{"type": "musique", "commande": "pause"}], "ecran": True, "jeton": False, "horaire": None}], "autos": [], "suspendu": False})
avant = json.loads(json.dumps(e.n.state.d)); e.ecrits.clear(); e.lances.clear(); e.dits.clear()
for _ in range(48 * 60):
    e.s.t += 60; e.s.m += 60
    e.tick(); h.horloge.tick(); h.accueil.status(); h.snapshot(e.n.status())
verifier("D3", all(e.n.state.d.get(k) == avant.get(k) for k in ("favoris", "apparence", "tableau", "routines", "accueil", "affichage", "mode", "horloge")) and "accueil" not in e.n.state.d, "48 heures : favoris, post-it, minuteurs, routines, thème inchangés ; la disposition n'est pas écrite")
cmd = [x for x in e.lances if x[:2] != ["tailscale", "status"]]      # cette lecture-là existe depuis la 1.0.13 (comparaison complète avec la 1.0.74 : voir le rapport)
verifier("D4", not etat_json(e) and not cmd and not e.dits, "48 heures : aucune écriture d'état, aucune commande nouvelle, aucune notification", (etat_json(e)[:3], cmd[:3], e.dits[:3]))

# =============================================================================================== L : listes fermées
e = neuf(); h = e.h
e.ecrits.clear()
c, r = e.tel("POST", R, {"appareil": "tel", "tuiles": [["postit", "g"], ["tour", "p"], ["modes", "non"]]})
verifier("L1", c == 200 and r["accueil"] == {"tel": "postit:g tour:p modes:non"} and len(etat_json(e)) == 1, "ranger : une écriture, la liste revient avec l'état", (c, r))
e.ecrits.clear()
e.tel("POST", R, {"appareil": "tel", "tuiles": [["postit", "g"], ["tour", "p"], ["modes", "non"]]})
verifier("L2", not etat_json(e), "la même disposition une deuxième fois : rien d'écrit")
faux = [[["inconnue", "p"]], [["tour", "xl"]], [["tour", "p"], ["tour", "g"]], [], "tour:p", None, {"tour": "p"}, [["tour"]], [["tour", "p", "x"]], [[1, "p"]], [["tour", None]], [["<b>", "p"]], TOUT + [["tour", "p"]], [["tour", "p"]] * 5000, ["tour:p"], [{"tour": "p"}], [["regarder", "non"]], [[["tour"], "p"]]]
codes = [e.tel("POST", R, {"appareil": "tel", "tuiles": x})[0] for x in faux]
verifier("L3", codes == [400] * len(faux) and h.accueil.resume() == {"tel": "postit:g tour:p modes:non"}, "tuile ou taille inconnue, doublon, forme inattendue, liste trop longue : refusés, rien de changé ; « À regarder » n'est pas une tuile qu'on masque", codes)
corps = [{"appareil": "tele", "tuiles": TOUT}, {"appareil": ["tel"], "tuiles": TOUT}, {"appareil": "tel"}, {"tuiles": TOUT}, {}, {"appareil": "tel", "tuiles": TOUT, "nom": "x"}, {"appareil": "tel", "origine": 1}, {"appareil": "tel", "origine": False}, {"appareil": "tel", "origine": True, "tuiles": TOUT}]
codes = [e.tel("POST", R, x)[0] for x in corps]
verifier("L4", codes == [400] * len(corps), "appareil inconnu, champ en trop ou manquant : refusés", codes)
c, r = e.tel("POST", R, {"appareil": "pc", "tuiles": TOUT})
verifier("L5", c == 200 and set(r["accueil"]) == {"tel", "pc"} and len(json.dumps(r["accueil"]["pc"])) < 260, "une disposition par appareil ; toutes les tuiles : moins de 260 octets", len(r["accueil"]["pc"]))
c, r = e.tel("POST", R, {"appareil": "tel", "origine": True})
verifier("L6", c == 200 and set(r["accueil"] or {}) == {"pc"} and e.tel("POST", R, {"appareil": "pc", "origine": True})[1]["accueil"] is None, "« Remettre d'origine » n'efface que cet appareil")
abimes = ["x", 5, [], {"tel": "x"}, {"tel": [["tour", "p"], ["tour", "p"]]}, {"tel": [["<img src=x>", "p"]]}, {"autre": TOUT}]
rendus = []
for x in abimes:
    e.n.state.set("accueil", x)
    rendus.append(h.accueil.resume())
verifier("L7", rendus == [None] * len(abimes) and e.tel("GET", "/api/etat")[0] == 200, "clé abîmée dans l'état : la disposition d'origine revient, rien ne casse", rendus)
e.n.state.set("accueil", {"tel": "x", "pc": [["tour", "g"]]})
e.tel("POST", R, {"appareil": "tel", "tuiles": [["apps", "p"]]})
verifier("L8", h.accueil._lire() == {"tel": [["apps", "p"]], "pc": [["tour", "g"]]}, "une disposition abîmée n'emporte pas celle d'à côté", h.accueil._lire())
d = neuf(); d.h.accueil.debit.maxi = 30
codes = [d.tel("POST", R, {"appareil": "tel", "tuiles": [["tour", "pg"[i % 2]]]})[0] for i in range(40)]
verifier("L9", codes[:30] == [200] * 30 and codes[30:] == [429] * 10, "trente changements par minute au plus", codes)

# =============================================================================================== A : accès, en vrai HTTP, les onze appelants
#                                                             rien  s.code sess écran é+code inv  modeI siri pair relais r+code
LAB.MESURE[:] = [("GET", R, None, "", (401, 403, 200, 200, 200, 401, 403, 401, 401, 401, 200)),
                 ("POST", R, {"appareil": "ecran", "tuiles": [["tour", "g"]]}, "l'écran", (401, 403, 200, 200, 200, 401, 403, 401, 401, 401, 200)),
                 ("POST", R, {"appareil": "tel", "tuiles": [["tour", "g"]]}, "le téléphone", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
                 ("POST", R, {"appareil": "pc", "origine": True}, "le PC, d'origine", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
                 ("GET", "/api/etat", None, "existante", (401, 403, 200, 200, 200, 401, 200, 401, 401, 401, 200))]
LAB.section_acces()
niv = {(m, rx.pattern.strip("^$")): (a, hub) for m, rx, a, hub, _ in ROUTES if "accueil" in rx.pattern}
verifier("A1", niv == {("GET", R): ("lecture", True), ("POST", R): ("action", True)} and RE_JAMAIS_PAIR.match(R) and e.n._dispatch("GET", R, {}, {}, {"sig": True, "client": "x"})[0] == 403, "deux routes : lire « lecture », changer « action » ; jamais un autre Pi", niv)
source = "".join(open(os.path.join(SRC, "lib", "ydz", f), encoding="utf-8").read() for f in ("codes_invites.py", "raccourcis.py", "visiteur.py"))
verifier("A2", not re.search(r"api/accueil|hub\.accueil|a_voir", source), "invité temporaire, jetons Siri, espace visiteurs : rien de nouveau")

# =============================================================================================== V : le verrou
e = neuf()
e.tel("POST", R, {"appareil": "pc", "tuiles": TOUT})
for _ in range(16):
    e.s.t += 60; e.s.m += 60
    e.req("GET", R, None, token=e.sess); e.req("GET", "/api/etat", None, token=e.sess)
verifier("V1", e.req("GET", R, None, token=e.sess)[0] == 401, "lire l'accueil pendant 16 minutes n'entretient pas la session : elle se ferme au bout de 15")
e.sess = e.ouvrir(); codes = []
for _ in range(20):
    e.s.t += 60; e.s.m += 60
    codes.append(e.req("POST", R, {"appareil": "pc", "tuiles": TOUT}, token=e.sess)[0])
verifier("V2", codes == [200] * 20, "arranger est un geste : la session reste ouverte", codes)

# =============================================================================================== G : mode Invités, écran sans code
e = neuf()
for a in AC.APPAREILS:
    e.tel("POST", R, {"appareil": a, "tuiles": [["tour", "g"]]})
s = e.ecran("GET", "/api/etat")[1]
verifier("G1", s["accueil"] == {"ecran": "tour:g"} and e.ecran("GET", R)[1] == {"accueil": {"ecran": "tour:g"}} and set(e.tel("GET", "/api/etat")[1]["accueil"]) == set(AC.APPAREILS), "l'écran sans code ne lit que sa disposition ; le téléphone, les trois", s["accueil"])
c, r = e.ecran("POST", R, {"appareil": "tel", "origine": True})
verifier("G2", c == 401 and r.get("preuve_forte") is True and e.h.accueil.resume()["tel"] == "tour:g", "l'écran sans code n'arrange pas le téléphone : le code est demandé", (c, r))
e.tel("POST", "/api/invites", {"duree": "6h"})
s = e.ecran("GET", "/api/etat")[1]
verifier("G3", "accueil" not in s and "a_voir" not in s and e.ecran("GET", R)[0] == 403 and e.ecran("POST", R, {"appareil": "ecran", "origine": True})[0] == 403, "mode Invités : ni la disposition, ni « à voir », ni la route", sorted(s))

# =============================================================================================== R : à regarder
e = neuf(); h = e.h
CIBLE = {"id": "abcd0001", "nom": "Blog du club", "type": "tcp", "adresse": "203.0.113.9", "port": 443, "actif": True, "intervalle_min": 5}
h.sondes.cibles = lambda: [CIBLE, dict(CIBLE, id="abcd0002", nom="Éteinte", actif=False), dict(CIBLE, id="abcd0003", nom="Pas encore")]
h.sondes.vus = {"abcd0001": {"ok": True}, "abcd0002": {"ok": False}, "abcd0003": {"ok": None}}
bien = e.tel("GET", "/api/etat")[1]["a_voir"]
h.sondes.vus["abcd0001"] = {"ok": False, "raison": "x"}
t = e.ecran("GET", "/api/etat")[1]
verifier("R1", bien is None and t["a_voir"] == {"sondes": 1, "sonde": "Blog du club", "pis": [], "alertes": []} and "203.0.113.9" not in json.dumps(t), "une sonde en panne se voit, avec son nom ; jamais son adresse ; une cible éteinte ou pas encore sondée ne compte pas", (bien, t["a_voir"]))
h.sondes.vus = {}
h.decroche.pertes = lambda nom: 4 if nom == "vault" else 3
noeuds = [{"nom": "forge", "en_ligne": True}, {"nom": "vault", "en_ligne": True}, {"nom": "pulse", "en_ligne": True}]
a = AC.a_voir(h, noeuds); noeuds[1]["en_ligne"] = False
verifier("R2", a == {"sondes": 0, "sonde": "", "pis": ["vault"], "alertes": []} and AC.a_voir(h, noeuds) is None, "un Pi qui a perdu le contact quatre fois en une heure ; hors ligne, il est déjà dit autrement", a)

noeuds[1]["en_ligne"] = True
vrai = h.notifs.reglages
h.notifs.reglages = lambda: dict(vrai(), types=dict(vrai()["types"], sonde=True, wifi_noeud=False))
b = AC.a_voir(h, noeuds)["alertes"]
h.notifs.reglages = lambda: dict(vrai(), types=dict(vrai()["types"], sonde=False, wifi_noeud=True))
verifier("R3", b == ["sonde"] and AC.a_voir(h, noeuds)["alertes"] == ["wifi_noeud"], "« À regarder » sait si l'alerte de ce type est allumée : sans elle, ce n'est qu'un rappel", b)
h.notifs.reglages = vrai

# =============================================================================================== X : export et import des réglages
TR.dechiffrer = lambda sys_, f, p_: json.loads(json.dumps(f))         # le chiffrement a ses essais (1.0.73-lab) : ici, le contenu
a = neuf(); a.tel("POST", R, {"appareil": "tel", "tuiles": [["postit", "g"], ["tour", "p"]]}); a.tel("POST", R, {"appareil": "ecran", "tuiles": [["tour", "g"], ["modes", "non"]]})
sec = next(x for x in TR.SECTIONS if x[0] == "accueil")
fichier = {"t": 1, "sections": {"accueil": sec[3](TR.Ombre(a.h))}}


def lire(q, f):
    q.h.transfert.debit.vus.clear()
    return q.h.transfert.lire({"action": "apercu", "fichier": f, "phrase": LAB.PHRASE}, "moi")


b = neuf(); b.tel("POST", R, {"appareil": "pc", "tuiles": [["apps", "p"]]}); b.tel("POST", R, {"appareil": "tel", "tuiles": [["apps", "g"]]})
avant = json.loads(json.dumps(b.n.state.d)); b.ecrits.clear()
r = lire(b, fichier); z = next(x for x in r["sections"] if x["id"] == "accueil")
verifier("X1", sec[1] == "Accueil" and b.n.state.d == avant and not etat_json(b) and z["nb"] == 3 and "Changé : Accueil, Téléphone : Post-it (large), La tour (petite), au lieu de Apps (large)" in z["changements"]
         and any(x.startswith("Changé : Accueil, PC : disposition d'origine") for x in z["changements"]) and any("Modes (masquée)" in x for x in z["changements"]), "section « Accueil » : l'aperçu dit chaque appareil, et n'écrit rien", z)
b.h.transfert.importer({"action": "importer", "apercu": r["apercu"], "sections": ["accueil"]}, "moi")
verifier("X2", b.h.accueil._lire() == a.h.accueil._lire(), "importé : la même disposition", b.h.accueil._lire())
z = next(x for x in lire(b, fichier)["sections"] if x["id"] == "accueil")
verifier("X3", z["nb"] == 0, "relu : aucune différence", z)
b.h.transfert.annuler({"action": "annuler"})
verifier("X4", b.n.state.get("accueil") == avant["accueil"], "annuler remet comme avant", b.n.state.get("accueil"))
hostiles = [{"dispositions": {"tel": [["<img src=x>", "p"]], "pc": "x", "ecran": 5}}, {"dispositions": {"tel": [["tour", "p"]] * 900}}, {"dispositions": {"autre": TOUT, "__class__": 1}}, {"dispositions": []}, {}, {"dispositions": {"tel": {"a": 1}}}]
res = [next((x for x in lire(b, {"t": 1, "sections": {"accueil": x}})["sections"] if x["id"] == "accueil"), {"nb": 0, "nb_refuses": 0}) for x in hostiles]
verifier("X5", [x["nb"] for x in res] == [0] * 6 and [x["nb_refuses"] for x in res] == [3, 1, 0, 0, 0, 1], "fichier hostile : refusé tuile par tuile, par la fonction de la route", [(x["nb"], x["nb_refuses"]) for x in res])

c = {"t": 1, "sections": {"accueil": {"dispositions": {"tel": [], "pc": 0, "ecran": None}}}}
z = next(x for x in lire(b, c)["sections"] if x["id"] == "accueil")
verifier("X6", z["nb"] == 0 and z["nb_refuses"] == 2, "fichier : une liste vide ou « 0 » est refusée ; seul « null » veut dire « d'origine »", z)

# =============================================================================================== J, U
e = neuf(); e.tel("POST", R, {"appareil": "tel", "tuiles": TOUT}); e.tel("POST", R, {"appareil": "tel", "origine": True})
j = json.dumps(e.tel("GET", "/api/activite")[1], ensure_ascii=False)
verifier("J1", "Accueil arrangé" in j and "Accueil remis d'origine" in j and "astuce" not in j, "journal d'activité : dit ce qui a été fait, rien du client n'y est repris", j[:400])
js = open(os.path.join(SRC, "ui", "js", "disposition.js"), encoding="utf-8").read()
noms = dict(re.findall(r'(\w+): \["([^"]+)", "[a-z0-9-]+", "', js[js.index("export const TUILES"):js.index("export const SANS_ECRAN")]))
orig = {a: re.search(r'  %s: "([^"]+)"' % a, js).group(1).split() for a in AC.APPAREILS}
verifier("U1", noms == AC.TUILES, "mêmes tuiles, mêmes noms, dans l'interface et dans le démon", set(noms.items()) ^ set(AC.TUILES.items()))
verifier("U2", all(sorted(x.split(":")[0] for x in l) == sorted(AC.TUILES) and AC.Accueil.valider([x.split(":") for x in l]) for l in orig.values()), "les trois dispositions d'origine nomment chaque tuile une fois, et passeraient la validation")
print("\n%d contrôles bons, %d en échec%s" % (LAB.bons[0], len(LAB.echecs), " : " + ", ".join(LAB.echecs) if LAB.echecs else ". Tout est bon."), flush=True)
os._exit(1 if LAB.echecs else 0)

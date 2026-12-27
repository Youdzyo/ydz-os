#!/usr/bin/env python3
"""Régression 1.0.74 — favoris, thème par défaut, playlists, flash info à heure fixe, install.log masqué (démon).

    python3 securite/regression/1.0.74-themes.py [dossier src]

Démon simulé EN MÉMOIRE (horloge fausse, port libre de 127.0.0.1), jamais ydzd --sim, aucune requête Internet (flux d'actualités factice).
  D rien par défaut ;  F favoris ;  T thème ;  P playlists ;  I flash info ;  R routines ;  G install.log et sujets ntfy ;  N niveaux d'accès ;  X export et import des
  réglages ;  E flux par écarts.
"""
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

os.environ["TZ"] = "Europe/Paris"
time.tzset()
ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="ydz-1074-")

from ydz import auth as authmod          # noqa: E402
from ydz import config, diag, ecarts as EC, favoris as FA, infos as IN, majydz, mondes, musique as MU, photos, playlists as PL, sauvegarde, transfert as TR, visiteur   # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.masque import masquer          # noqa: E402
from ydz.node import ROUTES, Node        # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

majydz.DOSSIER, sauvegarde.DOSSIER_TMP, photos.DOSSIER, mondes.DOSSIER = (TMP + x for x in ("/maj", "/sv", "/photos", "/mondes"))
visiteur.DOSSIER_PUBLIC = TMP + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = TMP + "/public/etat.json", TMP + "/public/config.json"
PIN, PHRASE, LOCAL = "482915", "cheval orange fenêtre 12", {"local": True, "client": "essai"}
echecs, bons = [], [0]


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, "" if ok or detail == "" else " — " + str(detail)[:1200]), flush=True)
    if ok:
        bons[0] += 1
    else:
        echecs.append(ident)


def heure(j, h, mi=0):
    return float(time.mktime((2026, 12, j, h, mi, 0, 0, 0, -1)))


def nouveau(t=None):
    s = SimSystem("forge", SRC)
    s.t, s.m = t or heure(9, 12), 5000.0
    s.now, s.monotonic = (lambda: s.t), (lambda: s.m)
    n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), SRC, sync_tasks=True)
    n.s, n.local.open = s, False
    n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
    s.ecrits = []
    vraie = s.write
    s.write = lambda p, d, mode=None: (s.ecrits.append(p), vraie(p, d, mode))[1]
    for d in (n.hub.favoris.debit, n.hub.apparence.debit, n.hub.playlists.debit):
        d.maxi = 10 ** 6
    return n


def appel(n, m, chemin, b=None, **ctx):
    return n.dispatch(m, chemin, {}, b, dict(LOCAL, **ctx))


def post(n, chemin, **b):
    return appel(n, "POST", chemin, b)


def session(n):
    n.hub.auth.set_pin(PIN) if not n.hub.auth.pin_set else None
    c, r = n.dispatch("POST", "/api/auth/connexion", {}, {"pin": PIN}, {"client": "tel"})
    return r["jeton"]


# =============================================================================================== D : rien par défaut
n = nouveau()
h, etat = n.hub, n.hub.snapshot(n.status())
verifier("D1", etat["favoris"] is None and etat["apparence"] == {"theme": "sombre", "accent": "terracotta"} and etat["musique"]["liste"] is None and etat["musique"]["pl"] == 0
         and etat["musique"]["allumee"] is False, "sur une tour neuve : aucun favori, aucune playlist, thème sombre, teinte orange, musique éteinte")
plus = len(json.dumps({"favoris": etat["favoris"], "apparence": etat["apparence"], "liste": etat["musique"]["liste"], "pl": 0}))
verifier("D2", plus < 130, "état périodique au repos : %d octets de plus" % plus, plus)
i = h.infos.status()
verifier("D3", i["actif"] is False and i["fixe"] == {"matin": {"actif": False, "heure": "08:00"}, "soir": {"actif": False, "heure": "19:30"}}, "flash info éteint, à heure fixe aussi", i)
verifier("D4", not any(p["actif"] for p in h.playlists.status()["plages"].values()), "playlists du matin et du soir éteintes")
n.s.ecrits.clear()
for _ in range(300):
    n.s.t += 300; n.s.m += 300
    h.infos.tick(); h.musique.tick()
    h.favoris.status(); h.playlists.status(); h.snapshot(n.status())
verifier("D5", not n.s.ecrits and h.infos.requetes == 0 and h.infos.fils == 0 and h.musique.seq == 0, "25 heures au repos : rien d'écrit, aucune requête, aucune commande", (n.s.ecrits[:3], h.infos.fils))

# =============================================================================================== F : favoris
n = nouveau(); h = n.hub
L = lambda ecran=False: h.favoris.status(ecran)["favoris"]          # noqa: E731
n.s.ecrits.clear()
c, r = post(n, "/api/favoris", action="epingler", type="page", ref="quotidien/courses")
verifier("F1", c == 200 and [(f["type"], f["ref"], f["permis"]) for f in r["favoris"]] == [("page", "quotidien/courses", True)] and len([p for p in n.s.ecrits if "etat.json" in p]) == 1, "épingler une page : une écriture", r)
n.s.ecrits.clear()
c, r = post(n, "/api/favoris", action="epingler", type="page", ref="quotidien/courses")
verifier("F2", c == 200 and len(r["favoris"]) == 1 and not [p for p in n.s.ecrits if "etat.json" in p], "épingler deux fois : un seul favori, rien d'écrit")
faux = [("page", "http://exemple.fr"), ("page", "../etc"), ("page", "reglages/code-pin"), ("action", "eteindre"), ("action", "rm -rf /"), ("app", "pas-une-app"), ("app", "../x"), ("routine", "abcdef01"), ("routine", "abc"),
        ("minuteur", "00000000"), ("playlist", "abcdef01"), ("commande", "ls"), (3, "x"), ("page", None), ("page", ["accueil"]), (["page"], "accueil")]
verifier("F3", all(post(n, "/api/favoris", action="epingler", type=t, ref=x)[0] == 400 for t, x in faux) and len(L()) == 1, "types et références hors des listes fermées : refusés")
verifier("F4", [post(n, "/api/favoris", **b)[0] for b in ({"action": "epingler", "type": "page", "ref": "accueil", "nom": "x"}, {"action": "lancer", "id": "a"}, {}, {"action": ["epingler"]})] == [400] * 4, "champ en trop, action inconnue : refusés")
for ref in FA.PAGES[:12]:
    c, r = post(n, "/api/favoris", action="epingler", type="page", ref=ref)
verifier("F5", c == 409 and r["code"] == "plein" and len(L()) == 12, "douze au plus")
ids = [f["id"] for f in L()][::-1]
c, r = post(n, "/api/favoris", action="ordonner", ids=ids)
mauvais = [post(n, "/api/favoris", action="ordonner", ids=x)[0] for x in (ids[1:], ids[:-1] + [ids[0]], "abc", [1] * 12, ids + ["zz"], None)]
verifier("F6", c == 200 and [f["id"] for f in r["favoris"]] == ids and mauvais == [409] * 6 and [f["id"] for f in L()] == ids, "ordre : une permutation exacte, sinon refusé sans rien perdre", mauvais)
rev = h.favoris.resume()
c, r = post(n, "/api/favoris", action="retirer", id=ids[0])
verifier("F7", c == 200 and len(r["favoris"]) == 11 and h.favoris.resume() != rev and post(n, "/api/favoris", action="retirer", id=ids[0])[0] == 404, "retirer ; la révision change")
RT = {"id": "abcdef01", "nom": "Soirée secrète", "icone": "moon", "actions": [{"type": "musique", "commande": "pause"}], "ecran": False, "jeton": False, "horaire": None}
n.state.set("routines", {"liste": [RT], "autos": [], "suspendu": False}); n.state.set("favoris", [])
refus = [post(n, "/api/favoris", action="epingler", type="routine", ref=i) for i in ("abcdef01", "abcdef77")]
verifier("F14", refus[0] == refus[1] and refus[0][0] == 400, "A74-01 : l'écran sans code n'apprend pas qu'une routine non marquée existe : même refus que pour une inventée", refus)
h.favoris.agir({"action": "epingler", "type": "routine", "ref": "abcdef01"}); post(n, "/api/favoris", action="epingler", type="minuteur", ref="fa000001"); post(n, "/api/favoris", action="epingler", type="app", ref="minecraft")
v, e = L()[0], L(True)[0]
verifier("F8", v["nom"] == "Soirée secrète" and v["permis"] and e["nom"] == "Routine" and e["permis"] is False and "écran" in e["raison"] and "secrète" not in json.dumps(L(True)), "écran sans code : la routine non marquée n'est ni permise, ni nommée", e)
verifier("F15", e["ref"] == "" and v["ref"] == "abcdef01" and "abcdef01" not in json.dumps([L(True), h.pour_ecran(h.snapshot(n.status()), dict(LOCAL))]), "A74-01 : son identifiant n'est donné à l'écran ni par la route ni par l'état", e)
jumeau = FA.Favoris(h)
verifier("F16", re.fullmatch("[0-9a-f]{12}", h.favoris.resume()) and h.favoris.resume() == h.favoris.resume() != jumeau.resume() and not any(h.favoris._cle.hex() in str(z) for z in (n.state.d, L(), h.snapshot(n.status()))),
         "A74-01 : la révision est une empreinte à clé tirée au démarrage : même liste, autre démarrage, autre révision ; rien à deviner hors ligne")
c, r = appel(n, "GET", "/api/favoris")
verifier("F9", c == 200 and "secrète" not in json.dumps(r, ensure_ascii=False) and [f["nom"] for f in r["favoris"][1:]] == ["Pâtes", h.node.apps.catalog["minecraft"]["nom"]], "la route, vue de l'écran sans code")
h.auth.set_pin(PIN)
verifier("F10", post(n, "/api/routines", action="lancer", id="abcdef01")[0] == 401, "épinglée, la routine reste refusée à l'écran sans code")
n.state.set("routines", {"liste": [dict(RT, ecran=True)], "autos": [], "suspendu": False})
verifier("F11", L(True)[0]["permis"] and L(True)[0]["nom"] == "Soirée secrète" and post(n, "/api/routines", action="lancer", id="abcdef01")[0] == 200, "marquée « écran » : permise et nommée")
n.s.ecrits.clear(); rev = h.favoris.resume(); n.state.d["routines"] = {"liste": [], "autos": []}
verifier("F12", L()[0]["absent"] and not L()[0]["permis"] and len(L()) == 3 and h.favoris.resume() != rev and not n.s.ecrits, "routine supprimée : le favori le dit, rien n'est écrit par une lecture")
n.state.d["favoris"] = [None, 3, {"id": "abcdef01"}, {"id": "abcdef02", "type": "page", "ref": "<img>"}, {"id": "abcdef03", "type": "page", "ref": "apps"}, {"id": "abcdef03", "type": "page", "ref": "agents"}, {"id": ["x"], "type": "page", "ref": "apps"}, {"id": "abcdef04", "type": ["page"], "ref": "apps"}] + [{"id": "%08x" % k, "type": "page", "ref": FA.PAGES[k]} for k in range(20)]
verifier("F13", len(L()) == 12 and all(f["ref"] in FA.PAGES for f in L()), "état abîmé : les entrées saines seulement, douze au plus", len(L()))
n.state.d["favoris"] = "x"
verifier("F14", L() == [] and h.snapshot(n.status())["favoris"] is None, "état illisible : aucun favori, l'état périodique tient")
js = open(os.path.join(SRC, "ui/js/favoris.js"), encoding="utf-8").read()
bloc = lambda nom: set(re.findall(r'(?:^|[{,])\s*(?:"([a-z0-9/-]+)"|([a-z]+)): \["', js[js.index("export const %s = {" % nom):js.index("\n};", js.index("export const %s = {" % nom))]))       # noqa: E731
plat = lambda x: {a or b for a, b in x}                            # noqa: E731
verifier("F15", plat(bloc("PAGES")) == set(FA.PAGES) and plat(bloc("ACTIONS")) == set(FA.ACTIONS), "listes fermées : les mêmes dans l'interface", (plat(bloc("PAGES")) ^ set(FA.PAGES), plat(bloc("ACTIONS")) ^ set(FA.ACTIONS)))
h.favoris.debit.maxi = 30
verifier("F16", 429 in [post(n, "/api/favoris", action="epingler", type="page", ref="apps")[0] for _ in range(40)], "débit borné par client")

# =============================================================================================== T : thème de la tour
n = nouveau(); h = n.hub
c, r = post(n, "/api/apparence", theme="soleil")
c2, r2 = post(n, "/api/apparence", accent="azur")
verifier("T1", c == c2 == 200 and {k: r2[k] for k in ("theme", "accent")} == {"theme": "soleil", "accent": "azur"} == h.snapshot(n.status())["apparence"], "le défaut se règle, champ par champ, et part dans l'état")
verifier("T2", [post(n, "/api/apparence", **b)[0] for b in ({"theme": "noir"}, {"accent": "#ff0000"}, {"accent": "url(x)"}, {}, {"theme": "clair", "css": "x"}, {"theme": ["clair"]}, {"theme": None})] == [400] * 7 and h.apparence.status()["theme"] == "soleil", "hors des listes fermées : refusé")
n.state.d["apparence"] = {"theme": ["x"], "accent": 3}
verifier("T3", h.apparence.status() == {"theme": "sombre", "accent": "terracotta"}, "état abîmé : le défaut")
css, tot = open(os.path.join(SRC, "ui/css/themes.css"), encoding="utf-8").read(), open(os.path.join(SRC, "ui/js/theme-tot.js"), encoding="utf-8").read()
verifier("T4", all('[data-accent="%s"]' % a in css and '"%s"' % a in tot for a in FA.ACCENTS) and all('"%s"' % t in tot for t in FA.THEMES), "les huit teintes et les quatre thèmes existent des deux côtés")

# =============================================================================================== P : playlists
n = nouveau(); h = n.hub
P = lambda **b: post(n, "/api/playlists", **b)                     # noqa: E731
verifier("P0", PL.NB_MORCEAUX == MU.NB_MORCEAUX == 30, "même nombre de morceaux partout")
c, r = P(action="playlist", nom="  Matin \u202e calme<script> ", morceaux=[3, 1, 29], aleatoire=False)
a = r["playlists"][0]
verifier("P1", c == 200 and a["morceaux"] == [3, 1, 29] and "<" not in a["nom"] and "\u202e" not in a["nom"], "créée : ordre gardé, nom nettoyé", a)
mauvais = [{"nom": "x", "morceaux": m} for m in ([], [30], [-1], [True], [1.0], ["1"], [1, 1], list(range(31)), "123", None, {"0": 1})] + [{"nom": m, "morceaux": [1]} for m in ("", " ", "x" * 31, None, 3, "\u200b")] + [
    {"nom": "x", "morceaux": [1], "aleatoire": 1}, {"nom": "x", "morceaux": [1], "url": "http://x"}, {"id": "abcdef01", "nom": "x"}, {"id": 3, "nom": "x"}]
codes = [P(action="playlist", **b)[0] for b in mauvais]
verifier("P2", all(c in (400, 404) for c in codes) and len(h.playlists.status()["playlists"]) == 1, "numéros hors de 0 à 29, doublons, noms vides ou trop longs, champs en trop : refusés", codes)
verifier("P3", P(action="playlist", nom=a["nom"].upper(), morceaux=[1])[0] == 409, "deux playlists du même nom : refusé")
for k in range(9):
    c, r = P(action="playlist", nom="Liste %d" % k, morceaux=[k], aleatoire=True)
verifier("P4", c == 409 and r["code"] == "plein" and len(h.playlists.status()["playlists"]) == 8, "huit au plus")
b2 = h.playlists.status()["playlists"][1]
c, r = post(n, "/api/musique", action="playlist", id=a["id"])
verifier("P5", c == 200 and r["allumee"] and r["commande"] == {"type": "playlist"} and r["liste"] == {"id": a["id"], "morceaux": [3, 1, 29], "aleatoire": False, "plage": None} and r["volume"] == 30, "lancée sur la tour : la musique joue, le volume n'a pas bougé", r)
verifier("P6", a["nom"] not in json.dumps(r, ensure_ascii=False) and len(json.dumps({"liste": {"id": a["id"], "morceaux": list(range(30)), "aleatoire": True, "plage": "matin"}, "pl": 2 ** 31})) < 230, "l'état porte les numéros, jamais le nom ; moins de 230 octets avec 30 morceaux")
verifier("P7", [post(n, "/api/musique", action="playlist", **x)[0] for x in ({"id": "abcdef01"}, {"id": 3}, {}, {"id": a["id"], "volume": 3}, {"id": ["x"]})] == [404, 404, 400, 400, 404], "playlist inconnue ou corps abîmé : refusé")
post(n, "/api/musique", action="playlist", id=None)
verifier("P8", h.musique.status()["liste"] is None and h.musique.reglages()["allumee"], "null : tous les morceaux")
# --- les plages
post(n, "/api/musique", action="regler", allumee=False)
verifier("P9", P(action="plage", quand="matin", actif=True)[0] == 400 and [P(action="plage", **x)[0] for x in ({"quand": "midi"}, {"quand": "soir", "de": "25:00"}, {"quand": "soir", "de": "19:00", "a": "19:00"}, {"quand": "soir", "actif": 1, "playlist": a["id"]}, {"quand": "soir", "playlist": "abcdef01"})] == [400, 400, 400, 400, 404], "plage sans playlist, heures fausses : refusées")
P(action="plage", quand="matin", playlist=a["id"], de="07:00", a="10:00", actif=True); P(action="plage", quand="soir", playlist=b2["id"], de="22:00", a="01:00", actif=True)
seq, avant = h.musique.seq, h.musique.reglages()
n.s.ecrits.clear()
vu = {}
for hm in ("06:59", "07:00", "09:59", "10:00", "21:59", "22:00", "23:59", "00:30", "01:00"):
    n.s.t = heure(10, int(hm[:2]), int(hm[3:]))
    h.musique.tick(); vu[hm] = (h.musique.status()["liste"] or {}).get("plage")
verifier("P10", vu == {"06:59": None, "07:00": "matin", "09:59": "matin", "10:00": None, "21:59": None, "22:00": "soir", "23:59": "soir", "00:30": "soir", "01:00": None}, "la plage vaut de telle heure à telle heure, minuit compris", vu)
verifier("P11", h.musique.seq == seq and h.musique.reglages() == avant and avant["allumee"] is False and not n.s.ecrits, "une plage n'allume pas la musique, n'envoie aucune commande, ne touche pas au volume, n'écrit rien")
n.s.t = heure(10, 8)
post(n, "/api/musique", action="playlist", id=b2["id"])
x1 = h.musique.status()["liste"]; n.s.t = heure(10, 12); x2 = h.musique.status()["liste"]; n.s.t = heure(11, 8); x3 = h.musique.status()["liste"]
verifier("P12", (x1["id"], x1["plage"]) == (b2["id"], None) and x2["id"] == b2["id"] and x3["plage"] == "matin", "un choix fait pendant la plage passe devant, jusqu'à sa fin seulement", (x1, x2, x3))
rev = h.playlists.rev(); c, r = P(action="supprimer", id=a["id"])
verifier("P13", c == 200 and r["plages"]["matin"] == {"actif": False, "de": "07:00", "a": "10:00", "playlist": None} and h.musique.status()["liste"]["id"] == b2["id"] and h.playlists.rev() != rev, "supprimer éteint la plage qui s'en servait")
n.state.d["playlists"] = {"listes": [3, {"id": "abcdef01", "nom": "ok", "morceaux": [1]}, {"id": "abcdef02", "nom": "ko", "morceaux": [99]}, {"id": "abcdef01", "nom": "double", "morceaux": [2]}], "plages": {"matin": {"actif": True, "playlist": "abcdef02", "de": "9h"}, "soir": 3}, "choix": "abcdef02"}
s_ = h.playlists.status()
verifier("P14", [p["nom"] for p in s_["playlists"]] == ["ok"] and not s_["plages"]["matin"]["actif"] and s_["plages"]["matin"]["de"] == "07:00" and s_["choix"] is None, "état abîmé : ce qui est sain reste", s_)

# =============================================================================================== I : flash info
def flash(t, **fixe):
    n = nouveau(t)
    n.hub.infos.garde.depart -= 10 ** 6                             # l'horloge est réputée sûre (la tour tourne depuis longtemps)
    n.hub.infos.agir({"action": "regler", "actif": True, "fixe": fixe or {"matin": {"actif": True, "heure": "08:00"}}})
    return n


def passer(n, sec, pas=2):
    """`sec` secondes de boucle ; rend les commandes « flash » envoyées à l'écran."""
    out, seq = [], n.hub.musique.seq
    for _ in range(int(sec / pas)):
        n.s.t += pas; n.s.m += pas
        n.hub.infos.tick()
        for _k in range(200):
            if not n.hub.infos.en_cours:
                break
            time.sleep(0.005)
        if n.hub.musique.seq != seq:
            out.append((time.strftime("%H:%M", time.localtime(n.s.t)), n.hub.musique.commande)); seq = n.hub.musique.seq
    return out


n = flash(heure(9, 7, 55)); h = n.hub
n.s.ecrits.clear()
r = passer(n, 1200)
verifier("I1", [x[1] for x in r] == [{"type": "flash", "seul": True}] and r[0][0] in ("08:00", "08:01") and h.musique.reglages() == {"allumee": False, "volume": 30} and not n.s.ecrits, "à l'heure dite : une seule lecture, la musique n'est ni lancée ni réglée, rien d'écrit", (r, n.s.ecrits[:2]))
verifier("I2", h.infos.requetes <= 1 and h.infos.fils == 1, "une récupération des titres, pas plus", (h.infos.requetes, h.infos.fils))
n.s.t = heure(10, 7, 59); n.s.m += 23 * 3600 + 44 * 60
h.infos.garde.tick(); r = passer(n, 300)
verifier("I3", len(r) == 1 and h.infos.fils == 2, "le lendemain aussi", r)
n = flash(heure(9, 8, 1))
verifier("I4", passer(n, 600) == [], "réglé à 8 h 01 pour 8 h : attend demain")
n = flash(heure(9, 7, 59)); n.s.t += 1200
verifier("I5", passer(n, 300) == [], "saut d'horloge par-dessus l'heure : perdu, pas rattrapé")
for ident, poser, quoi in (("I6", lambda n: n.hub.invites.regler({"duree": "6h"}, False, None), "mode Invités"), ("I7", lambda n: n.hub.modes.agir({"mode": "cinema"}), "mode Cinéma"), ("I8", lambda n: n.hub.modes.agir({"mode": "nuit"}), "mode Nuit"),
                           ("I9", lambda n: n.hub.infos.agir({"action": "regler", "actif": False}), "flash éteint")):
    n = flash(heure(9, 7, 58)); poser(n)
    verifier(ident, passer(n, 400) == [], "%s : l'écran se tait" % quoi)
n = flash(heure(9, 7, 58)); n.hub.economie = lambda: True
verifier("I10", passer(n, 400) == [] and n.hub.infos.requetes == 0 and n.hub.infos.fils == 0, "économie de données : aucune requête (sans titres déjà là, rien à lire)")
# A74-02 : la nuit de l'écran est dite d'avance, avec les vrais réglages, et un flash manqué laisse une trace
def nuits(j, m, **aff):
    q = nouveau(float(time.mktime((2026, m, j, 12, 0, 0, 0, 0, -1))))
    q.state.set("affichage", dict({"nuit_actif": True, "nuit_plage": "soleil"}, **aff))
    q.hub.infos.agir({"action": "regler", "actif": True, "fixe": {"matin": {"actif": True, "heure": "08:00"}, "soir": {"actif": True, "heure": "19:30"}}})
    d = q.hub.infos.status()
    vrai = {}
    for k, hm in (("matin", 8 * 60), ("soir", 19 * 60 + 30)):          # contrôle indépendant : on met la tour à cette heure-là et on lit SA nuit
        q.s.t = float(time.mktime((2026, m, j + (k == "matin"), hm // 60, hm % 60, 0, 0, 0, -1))); vrai[k] = bool(q.hub.maison.nuit()["en_cours"])
    return d["fixe_nuit"], vrai
r = {"hiver": nuits(20, 12), "été": nuits(20, 6), "heures": nuits(20, 6, nuit_plage="heures", nuit_debut="19:00", nuit_fin="06:30"), "sans nuit": nuits(20, 12, nuit_actif=False)}
verifier("I15", all({k: bool(v) for k, v in a.items()} == b for a, b in r.values()) and [[bool(a[k]) for k in ("matin", "soir")] for a, _ in r.values()] == [[True, True], [False, False], [False, True], [False, False]]
         and r["hiver"][0]["matin"]["soleil"] is True and r["heures"][0]["soir"] == {"de": "19:00", "a": "06:30", "soleil": False}, "A74-02 : la page sait si l'écran sera en nuit à cette heure : hiver, été, heures fixes, nuit éteinte", r)
n = flash(heure(9, 7, 58)); n.state.set("affichage", {"nuit_actif": True, "nuit_plage": "heures", "nuit_debut": "22:00", "nuit_fin": "09:00"}); n.s.ecrits.clear()
rien = passer(n, 400); p1 = n.hub.infos.status()["pas_lu"]
n.state.set("affichage", {"nuit_actif": False}); n.s.t = heure(10, 7, 59); n.s.m += 23 * 3600 + 50 * 60; n.s.ecrits.clear()
n.hub.infos.garde.tick(); lu = passer(n, 300)
verifier("I16", rien == [] and p1["matin"]["raison"] == "nuit de l'écran" and abs(p1["matin"]["t"] - heure(9, 8)) < 60 and len(lu) == 1 and n.hub.infos.status()["pas_lu"] == {} and not n.s.ecrits, "A74-02 : flash manqué : la nuit ne parle pas, la trace dit pourquoi ; lu le lendemain, elle part ; rien d'écrit", (p1, lu))
r = {}
for quoi, poser in (("mode Cinéma", lambda q: q.hub.modes.agir({"mode": "cinema"})), ("mode Invités", lambda q: q.hub.invites.regler({"duree": "6h"}, False, None)), ("aucun titre, économie de données", lambda q: setattr(q.hub, "economie", lambda: True))):
    n = flash(heure(9, 7, 58)); poser(n); passer(n, 400); r[quoi] = n.hub.infos.status()["pas_lu"].get("matin", {}).get("raison")
verifier("I17", all(a == b for a, b in r.items()), "la trace dit aussi les autres raisons", r)
# A74-07 : « Lire les titres » en économie de données
n = nouveau(); h = n.hub; h.infos.agir({"action": "regler", "actif": True, "entre": False}); h.economie = lambda: True
r1 = post(n, "/api/infos", action="actualiser", lecture=True)[1]; f1 = h.infos.fils
r2 = post(n, "/api/infos", action="actualiser")[1]; f2 = h.infos.fils
h.economie = lambda: False; h.infos.tentative_t = None
r3 = post(n, "/api/infos", action="actualiser", lecture=True)[1]
verifier("I18", (r1["eco"], r1["lance"], f1, r2["lance"], f2, r3["eco"], r3["lance"]) == (True, False, 0, True, 1, False, True) and post(n, "/api/infos", action="actualiser", lecture=1)[0] == 400, "A74-07 : économie de données : lire ne va rien chercher ; « Actualiser », demandé exprès, le peut encore", (r1["lance"], f1, f2))
# la cadence : jamais plus qu'une récupération par demi-heure, musique et heures fixes confondues
n = flash(heure(9, 6), matin={"actif": True, "heure": "08:00"}, soir={"actif": True, "heure": "19:30"}); h = n.hub
for _ in range(2880):
    n.s.t += 30; n.s.m += 30
    h.infos.lire(ecoute=True); h.infos.tick()
    while h.infos.en_cours:
        time.sleep(0.001)
verifier("I11", h.infos.fils <= 48, "24 h de musique ET deux heures fixes : %d récupérations, 48 au plus (comme la 1.0.49)" % h.infos.fils)
n = nouveau(); h = n.hub; h.infos.agir({"action": "regler", "actif": True, "entre": False}); h.infos.lire(ecoute=True)
verifier("I12", h.infos.fils == 0 and h.infos.agir({"action": "actualiser"})["lance"], "« entre deux morceaux » éteint : écouter ne demande plus rien ; « lire maintenant » le peut")
mauvais = [{"fixe": x} for x in ({}, None, {"midi": {"actif": True}}, {"matin": {"heure": "8:00"}}, {"matin": {"actif": 1}}, {"matin": {"url": "x"}}, {"matin": {}}, [], {"matin": "08:00"})] + [{"entre": 1}]
verifier("I13", all(post(n, "/api/infos", action="regler", **b)[0] == 400 for b in mauvais), "réglages abîmés : refusés")
verifier("I14", post(n, "/api/musique", action="flash", seul=True)[0] == 400, "« flash seul » ne s'envoie pas par la route")

# =============================================================================================== R : routines
n = nouveau(); h = n.hub; h.auth.set_pin(PIN)
p = post(n, "/api/playlists", action="playlist", nom="Soir", morceaux=[4, 5])[1]["playlists"][0]
S = {"local": False, "token": session(n), "client": "tel"}
c, r = appel(n, "POST", "/api/routines", {"action": "routine", "nom": "Ambiance", "icone": "music", "actions": [{"type": "musique", "commande": "playlist", "valeur": p["id"]}], "ecran": False, "jeton": False}, **S)
rid = r["routines"][0]["id"] if c == 200 else None
verifier("R1", c == 200 and r["options"]["playlists"] == [{"id": p["id"], "nom": "Soir"}], "une routine peut lancer une playlist", r)
c, _ = appel(n, "POST", "/api/routines", {"action": "lancer", "id": rid}, **S)
verifier("R2", c == 200 and h.musique.status()["liste"]["id"] == p["id"] and h.musique.reglages()["allumee"], "lancée : la playlist joue sur la tour")
verifier("R3", post(n, "/api/routines", action="lancer", id=rid)[0] == 401 and post(n, "/api/routines", action="routine", nom="X", icone="moon", actions=[{"type": "attendre", "minutes": 1}])[0] == 401, "ses gardes n'ont pas bougé : l'écran sans code ne la lance ni n'en crée")
verifier("R4", all(appel(n, "POST", "/api/routines", {"action": "routine", "nom": "Y%d" % k, "icone": "moon", "actions": [a]}, **S)[0] == 400 for k, a in enumerate(({"type": "musique", "commande": "playlist", "valeur": "abcdef01"}, {"type": "musique", "commande": "playlist", "valeur": 3}, {"type": "musique", "commande": "playlist"}, {"type": "musique", "commande": "playlist", "valeur": p["id"], "url": "x"}))), "playlist inconnue ou champ en trop : refusés")
post(n, "/api/playlists", action="supprimer", id=p["id"]); post(n, "/api/musique", action="regler", allumee=False)
appel(n, "POST", "/api/routines", {"action": "lancer", "id": rid}, **S)
verifier("R5", h.musique.reglages()["allumee"] is False and h.routines.status()["routines"][0]["actions"][0]["ok"] is False, "playlist supprimée depuis : la routine s'arrête et le dit")

# =============================================================================================== G : install.log
n = nouveau()
LOG = "\n".join(["[ok] étape 1", "ÉCHEC : curl -u alex:Motdepasse99 https://exemple.fr", "ÉCHEC tskey-auth-kAbC123456CNTRL-zzzzzzzzzzz", "ÉCHEC : mot de passe = tresor 42", "ÉCHEC : token=abcd1234efgh5678 depuis 8.8.8.8 (02:00:5e:10:00:01)", "x" * 900 + " ÉCHEC : clé=SECRETSECRET123 fin"])
n.s.files["/var/log/ydz/install.log"] = LOG
x = next(y for y in diag.run(n) if y["id"] == "install")
verifier("G1", x["etat"] == "warn" and x["nb"] == 5 and not re.search(r"Motdepasse99|kAbC1234|tresor|abcd1234|8\.8\.8\.8|02:00:5e|SECRET", x["detail"]) and "••••" in x["detail"], "/api/diagnostic : les lignes d'install.log sont masquées, leur nombre reste", x)
session(n)
c, r = appel(n, "GET", "/api/diagnostic", local=False, token=session(n))
verifier("G2", c == 200 and "Motdepasse99" not in json.dumps(r) and any(y["id"] == "install" for y in r["controles"]), "par la route")
n.sante.diagnostic.lancer(attendre=True)
verifier("G3", not re.search(r"Motdepasse99|kAbC1234|tresor|SECRET", json.dumps(n.sante.diagnostic.status(), ensure_ascii=False)) and len(n.sante.diagnostic.status()["resultats"]) > 5, "la page Santé tourne toujours, sans aucune de ces valeurs")

# A74-08 : sujets ntfy et chemins d'adresses de notification
sujets = {"https://ntfy.sh/SECRET-un": 1, "ntfy http://pulse.local:8125/SECRETtrois": 1, "https://hooks.exemple.com/services/T0/SECRETquatre": 1, "https://exemple.fr/api/webhooks/12/SECRETcinq": 1,
          "https://gotify.maison.fr/message/SECRETsix": 1, "Notification refusée par https://push.exemple.fr/SECRETsept?x=1": 1, "https%3A%2F%2Fntfy.sh%2FSECREThuit": 1, "NTFY.SH/SECRETneuf/json": 1}
rates = [z for z in sujets if "SECRET" in masquer(z)]
verifier("G4", not rates and masquer("https://github.com/docker/compose/releases introuvable") == "https://github.com/docker/compose/releases introuvable", "A74-08 : le chemin d'une adresse de notification est masqué, où qu'il soit ; une adresse ordinaire reste lisible", [masquer(z) for z in rates])
n = nouveau(); h = n.hub; h.auth.set_pin(PIN)
n.state.set("notifications", {"ntfy_sujet": "maison-alex", "ntfy_serveur": "http://192.168.1.20:8125", "ntfy_actif": True, "discord": ""}); h.agents.canal_reglages()
n.s.files["/var/log/ydz/install.log"] = "ÉCHEC : http://192.168.1.20:8125/maison-alex : 403\nÉCHEC : essai vers maison-alex\nÉCHEC : sujet du canal %s" % n.state.get("agents_canal")["sujet"]
lus = {}
for m_, rx, acc, _, _ in ROUTES:                                  # TOUTES les lectures sans paramètre, vues de l'écran sans code
    chemin = rx.pattern.strip("^$")
    if m_ == "GET" and acc in ("libre", "lecture", "action") and "(" not in chemin and "\\" not in chemin:
        try:
            lus[chemin] = json.dumps(appel(n, "GET", chemin)[1], ensure_ascii=False, default=str)
        except Exception as ex:                                     # noqa: BLE001
            lus[chemin] = repr(ex)
montre = [k for k, v in lus.items() if "maison-alex" in v]
S = {"local": False, "token": session(n)}
verifier("G5", len(lus) > 40 and not montre and appel(n, "GET", "/api/notifications")[1]["ntfy"]["sujet_cache"] is True and appel(n, "GET", "/api/notifications", **S)[1]["ntfy"]["sujet"] == "maison-alex"
         and "maison-alex" not in json.dumps(post(n, "/api/notifications", ntfy_actif=False)[1]), "A74-08 : le sujet ntfy n'est lisible sur aucune des %d lectures de l'écran sans code ; avec le code, si" % len(lus), montre)

# =============================================================================================== N : niveaux d'accès
n = nouveau(); h = n.hub; h.auth.set_pin(PIN)
MES = {"/api/favoris": {"action": "epingler", "type": "page", "ref": "apps"}, "/api/apparence": {"theme": "clair"}, "/api/playlists": {"action": "playlist", "nom": "A", "morceaux": [1]}}
niv = {(m, rx.pattern.strip("^$")): acc for m, rx, acc, hub, fn in ROUTES}
verifier("N1", all(niv.get(("GET", c)) == "lecture" and niv.get(("POST", c)) == "action" for c in MES), "lire : « lecture » ; changer : « action »", {k: v for k, v in niv.items() if k[1] in MES})
sans = [n.dispatch(m, c, {}, b if m == "POST" else None, {"client": "x"})[0] for c, b in MES.items() for m in ("GET", "POST")]
pair = [n.dispatch(m, c, {}, b if m == "POST" else None, {"sig": True, "client": "x"})[0] for c, b in MES.items() for m in ("GET", "POST")]
verifier("N2", sans == [401] * 6 and pair == [403] * 6, "sans session : 401 ; un autre Pi du labo : 403", (sans, pair))
S = {"local": False, "token": session(n)}
verifier("N3", all(appel(n, "GET", c, **S)[0] == 200 and appel(n, "POST", c, b, **S)[0] == 200 for c, b in MES.items()), "avec une session : tout marche")
vu_ = lambda: h.auth.sessions[S["token"]]["vu"]                    # le dernier GESTE de cette session (auth.py)
v0 = vu_(); n.s.m += 60
lectures = [appel(n, "GET", c, **S)[0] for c in ("/api/favoris", "/api/playlists", "/api/apparence", "/api/infos", "/api/routines", "/api/quotidien", "/api/courses", "/api/scene", "/api/appareils", "/api/sondes")]
v1 = vu_(); post_ = appel(n, "POST", "/api/apparence", {"theme": "sombre"}, **S)[0]
verifier("N10", lectures == [200] * 10 and v1 == v0 and post_ == 200 and vu_() == v0 + 60, "ce que lisent la recherche et les favoris n'entretient pas une session ; un geste, si", (lectures, v0, v1, vu_()))
h.invites.regler({"duree": "6h"}, False, None)
inv = [appel(n, m, c, b if m == "POST" else None)[0] for c, b in MES.items() for m in ("GET", "POST")]
e = h.pour_ecran(h.snapshot(n.status()), dict(LOCAL))
verifier("N4", inv == [403] * 6 and appel(n, "POST", "/api/musique", {"action": "playlist", "id": None})[0] == 403 and "favoris" not in e and "apparence" not in e, "mode Invités : aucune de ces routes, rien de neuf dans l'état réduit", inv)
verifier("N5", "\"A\"" not in json.dumps(e.get("musique")), "l'état des invités ne porte aucun nom de playlist")
h.playlists.choisir(h.playlists._lire()["listes"][0]["id"]); h.musique._commande({"type": "playlist", "id": "abcdef09"})
e = h.pour_ecran(h.snapshot(n.status()), dict(LOCAL)); t_ = h.pour_ecran(h.snapshot(n.status()), S)
verifier("N9", "liste" not in e["musique"] and "pl" not in e["musique"] and e["musique"]["commande"] == {"type": "playlist"} and t_["musique"]["liste"]["morceaux"] == [1] and {"allumee", "volume", "id", "seq", "numero"} <= set(e["musique"]),
         "A74-05 : l'état des invités ne porte plus ni l'identifiant, ni les numéros, ni la révision des playlists ; le téléphone de Justin, si", e["musique"])
kv = "".join(open(os.path.join(SRC, "lib/ydz", f), encoding="utf-8").read() for f in ("codes_invites.py", "visiteur.py", "raccourcis.py"))
verifier("N6", not re.search(r"playlists?\b|\bfavoris\.(agir|status)|api/apparence", kv.replace("minuteurs favoris", "")), "invité temporaire, espace visiteurs, jetons Siri : rien de nouveau")
# par le vrai serveur HTTP : l'interface et ses en-têtes
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
srv = serve(n, port, os.path.join(SRC, "ui"), host="127.0.0.1", tries=1)
def url(c, corps=None, **ent):
    q = urllib.request.Request("http://127.0.0.1:%d%s" % (port, c), None if corps is None else json.dumps(corps).encode(), dict({"Content-Type": "application/json"}, **ent))
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(q, timeout=10) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as ex:
        return ex.code, ex.read(), ex.headers
c, page, ent = url("/")
page = re.sub(r"<!--.*?-->", "", page.decode(), flags=re.S)
verifier("N7", c == 200 and "script-src 'self'" in ent["Content-Security-Policy"] and "unsafe-inline" not in ent["Content-Security-Policy"].split("script-src")[1].split(";")[0]
         and not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", page) and page.index("theme-tot.js") < page.index("themes.css") < page.index("ydz.css"), "CSP stricte : aucun script en ligne ; le thème est posé avant les feuilles de style")
verifier("N8", all(url("/" + f)[0] == 200 for f in ("js/theme-tot.js", "css/themes.css", "css/briques.css", "css/tableau-de-bord.css", "js/favoris.js", "js/playlists.js", "js/briques.js")) and url("/api/favoris")[0] == 401 and url("/api/favoris", MES["/api/favoris"])[0] in (401, 403), "fichiers servis ; routes fermées sans session")

# =============================================================================================== E : le flux par écarts porte favoris, playlists et thème
h.invites.regler({"quitter": True}, False, None)
n.state.set("routines", {"liste": [RT], "autos": [], "suspendu": False}); n.state.set("favoris", [])
def flux(jeton=None, **ent):
    """Ouvre /api/events ; rend une fonction : ce que ce client sait après `s` secondes, et le texte reçu."""
    k = socket.create_connection(("127.0.0.1", port), timeout=5); k.settimeout(0.2)
    lignes = ["GET /api/events HTTP/1.1", "Host: 127.0.0.1:%d" % port] + ["%s: %s" % z for z in dict({"Authorization": "Bearer " + jeton, "X-YDZ-Flux": "ecarts"} if jeton else {}, **ent).items()]
    k.sendall(("\r\n".join(lignes) + "\r\n\r\n").encode())
    tout = [b""]
    def lire(s):
        fin = time.monotonic() + s
        while time.monotonic() < fin:
            try:
                tout[0] += k.recv(262144)
            except OSError:
                pass
        etat = None
        for bloc in tout[0].decode("utf-8", "replace").split("\r\n\r\n", 1)[-1].split("\n\n"):
            if "data: " in bloc and bloc.startswith(("event: etat", "event: ecart")):
                try:
                    d = json.loads(bloc.split("data: ", 1)[1])
                except ValueError:
                    continue
                etat = d if bloc.startswith("event: etat") else EC.appliquer(etat, d)
        return etat, tout[0].decode("utf-8", "replace")
    return lire
sj = S["token"]; n.s.monotonic = time.monotonic
h.auth.limiter = authmod.RateLimiter(n.s)
sj = session(n); S = {"local": False, "token": sj}
cle_ecran = n.s.files.get(authmod.LocalToken.KIOSK_FILE, "").strip()
tel, ecran = flux(sj), flux(None, **{"X-YDZ-Local": cle_ecran})
a0, b0 = tel(1.0)[0], ecran(1.0)[0]
appel(n, "POST", "/api/favoris", {"action": "epingler", "type": "routine", "ref": "abcdef01"}, **S)
appel(n, "POST", "/api/playlists", {"action": "playlist", "nom": "Repas entre amis", "morceaux": [7, 8]}, **S)
appel(n, "POST", "/api/apparence", {"theme": "soleil", "accent": "lagon"}, **S)
(a1, ta), (b1, tb) = tel(3.0), ecran(1.0)
verifier("E1", a0 and b0 and all(x1["favoris"] not in (None, x0["favoris"]) and x1["apparence"] == {"theme": "soleil", "accent": "lagon"} and x1["musique"]["pl"] not in (0, x0["musique"]["pl"]) for x0, x1 in ((a0, a1), (b0, b1))) and ta.count("event: etat") == 1 and "event: ecart" in ta,
         "favori, playlist et thème changés sur un appareil arrivent sur les autres : par un écart au téléphone, par l'état à l'écran", (a1 and a1["favoris"], b1 and b1["favoris"], ta.count("event: ")))
verifier("E2", not any(z in ta + tb for z in ("Soirée secrète", "Repas entre amis", "abcdef01")), "le flux ne porte que des révisions : ni nom, ni identifiant", [(z, q[max(0, q.find(z) - 150):q.find(z) + 40]) for q in (ta, tb) for z in ("Soirée secrète", "Repas entre amis", "abcdef01") if z in q])
h.invites.regler({"duree": "6h"}, False, None); h.publier()
avant = len(ecran(0.1)[1]); b2, tb = ecran(2.0); a2 = tel(2.5)[0]
appel(n, "POST", "/api/apparence", {"accent": "rose"}, **S); b3, tb3 = ecran(1.0)
verifier("E3", all("favoris" not in z and "apparence" not in z and not {"liste", "pl"} & set(z["musique"]) for z in (b2, b3)) and not re.findall('"(?:apparence|pl)":', tb3[avant:]) and a2["favoris"] == a1["favoris"],
         "mode Invités : l'écran ne reçoit plus rien de tout cela, même après un changement ; le téléphone de Justin, si", sorted(b3))
appel(n, "POST", "/api/auth/deconnexion", {}, **S)
long = len(tel(1.0)[1]); h.publier(); fin = tel(2.5)[1]
verifier("E4", "event: ecart" not in fin[long:], "session fermée : le flux s'arrête, plus aucun écart")
srv.shutdown()

# =============================================================================================== X : export et import des réglages
def tour(nom="forge"):
    q = nouveau(); q.hub.auth.set_pin(PIN)
    return q, q.hub.transfert
a, ta = tour(); h = a.hub
h.playlists.agir({"action": "playlist", "nom": "Matin doux", "morceaux": [3, 1, 2]}); h.playlists.agir({"action": "playlist", "nom": "Soir", "morceaux": [9], "aleatoire": True})
pid = [z["id"] for z in h.playlists._lire()["listes"]]
h.playlists.agir({"action": "plage", "quand": "soir", "de": "20:00", "a": "22:30", "playlist": pid[1], "actif": True}); h.playlists.choisir(pid[0])
a.state.set("routines", {"liste": [dict(RT, nom="Ciné maison")], "autos": [], "suspendu": False})
for ty, ref in (("page", "labo/sondes"), ("routine", "abcdef01"), ("playlist", pid[1]), ("action", "flash"), ("app", "minecraft")):
    h.favoris.agir({"action": "epingler", "type": ty, "ref": ref})
h.apparence.agir({"theme": "clair", "accent": "azur"})
NEUVES = ["playlists", "favoris", "apparence"]
ombre = TR.Ombre(h)
fichier = {"t": 1, "sections": {i: s_(ombre) for i, _, _, s_, _, _, _ in TR.SECTIONS if i in NEUVES + ["routines"]}}
verifier("X1", NEUVES == [i for i in TR.IDS if i in NEUVES] and TR.IDS.index("playlists") < TR.IDS.index("routines") < TR.IDS.index("favoris") and "choix" not in fichier["sections"]["playlists"] and len(fichier["sections"]["favoris"]["favoris"]) == 5, "trois sections de plus ; la playlist en cours n'est pas emportée", list(TR.IDS))
TR.dechiffrer = lambda sys_, f, p_: json.loads(json.dumps(f))         # le chiffrement a ses essais (1.0.73-lab) : ici, le contenu
def lire(t, f): t.debit.vus.clear(); return t.lire({"action": "apercu", "fichier": f, "phrase": PHRASE}, "moi")
def sec(r_): return {z["id"]: z for z in r_["sections"]}
b, tb_ = tour(); hb = b.hub
hb.favoris.agir({"action": "epingler", "type": "page", "ref": "labo/sondes"}); hb.favoris.agir({"action": "epingler", "type": "page", "ref": "apps"}); garde = hb.favoris._lire()[0]["id"]
avant = json.loads(json.dumps(b.state.d)); b.s.ecrits.clear()
r = lire(tb_, fichier); z = sec(r)
verifier("X2", json.loads(json.dumps(b.state.d)) == avant and not b.s.ecrits and any("Playlist « Matin doux »" in y and "3 (n° 4, n° 2, n° 3)" in y for y in z["playlists"]["changements"]) and any("Playlist du soir" in y and "Soir, de 20:00 à 22:30, allumée" in y for y in z["playlists"]["changements"])
         and any("Ajouté : Favori « Ciné maison »" in y for y in z["favoris"]["changements"]) and any("Retiré : Favori « apps »" in y for y in z["favoris"]["changements"]) and [y for y in z["apparence"]["changements"]] == ["Changé : Thème par défaut : toujours clair, au lieu de toujours sombre", "Changé : Teinte par défaut : Océan, au lieu de Braise"]
         and not any(z[i]["nb_refuses"] for i in NEUVES), "l'aperçu dit tout, champ par champ, et n'écrit rien", {i: (z[i]["changements"], z[i]["refuses"]) for i in NEUVES})
tb_.importer({"action": "importer", "apercu": r["apercu"], "sections": NEUVES + ["routines"]}, "moi")
verifier("X3", [(y["type"], y["ref"]) for y in hb.favoris._lire()] == [(y["type"], y["ref"]) for y in h.favoris._lire()] and hb.favoris._lire()[0]["id"] == garde and hb.playlists._lire()["listes"] == h.playlists._lire()["listes"] and hb.playlists._lire()["plages"] == h.playlists._lire()["plages"]
         and hb.playlists._lire()["choix"] is None and hb.apparence.status() == {"theme": "clair", "accent": "azur"} and hb.musique.reglages()["allumee"] is False, "importé : la même chose, dans le même ordre ; aucune musique ne part", hb.favoris._lire())
r = sec(lire(tb_, fichier))
verifier("X4", not any(r[i]["nb"] for i in r), "relu une deuxième fois : aucune différence", {i: r[i]["changements"] for i in r})
apres_annuler = tb_.annuler({"action": "annuler"})
verifier("X5", all(b.state.get(k) == avant.get(k) for k in ("favoris", "playlists", "apparence", "routines")) and set(apres_annuler["remises"]) == set(NEUVES + ["routines"]), "annuler remet tout comme avant", {k: b.state.get(k) for k in ("playlists", "apparence")})
c, tc = tour()
r = lire(tc, {"t": 1, "sections": {k: fichier["sections"][k] for k in ("favoris", "apparence")}}); z = sec(r)
verifier("X6", sorted(z["favoris"]["refuses"]) == ["Ciné maison : N'existe pas sur cette tour.", "Soir : N'existe pas sur cette tour."] and z["favoris"]["nb"] == 3, "un favori vers une routine ou une playlist que la tour n'a pas : écarté, et l'aperçu le dit", z["favoris"])
c2, tc2 = tour(); r = lire(tc2, fichier)
try:
    tc2.importer({"action": "importer", "apercu": r["apercu"], "sections": ["favoris"]}, "moi"); quoi = "importé"
except ApiError as ex:
    quoi = ex.code
verifier("X7", quoi == "apercu_change" and not c2.hub.favoris._lire(), "favoris cochés SANS les routines dont ils dépendent : rien n'est écrit, un nouvel aperçu le montre", quoi)
hostile = {"t": 1, "sections": {"favoris": {"favoris": [{"type": "page", "ref": "javascript:alert(1)"}, {"type": "app", "ref": "../../etc"}, {"type": "x", "ref": "y"}, {"type": ["page"], "ref": {"a": 1}}, 5, {"type": "page", "ref": "apps", "nom": "<img src=x>", "url": "http://x", "id": "../x"}] + [{"type": "page", "ref": p_} for p_ in FA.PAGES]},
           "playlists": {"playlists": [{"nom": "x" * 500, "morceaux": [1]}, {"nom": "A", "morceaux": [99]}, {"nom": "B", "morceaux": "tout"}, {"nom": "C\u202e", "morceaux": [1, 2], "id": "../../x", "url": "http://x"}] + [{"nom": "p%d" % k, "morceaux": [k % 30]} for k in range(300)], "plages": {"matin": {"de": "99:99"}, "soir": {"playlist": "abcdef01", "actif": True}, "midi": {}}},
           "apparence": {"theme": "url(x)", "accent": ["rose"], "css": "x"}}}
d, td = tour(); r = lire(td, hostile); z = sec(r)
td.importer({"action": "importer", "apercu": r["apercu"], "sections": NEUVES}, "moi")
fl, pl = d.hub.favoris._lire(), d.hub.playlists._lire()
verifier("X8", len(fl) == FA.MAX and all(set(y) == {"id", "type", "ref"} and y["ref"] in FA.PAGES and re.fullmatch("[0-9a-f]{8}", y["id"]) for y in fl) and len(pl["listes"]) == PL.MAX and all(set(y) == {"id", "nom", "morceaux", "aleatoire"} and re.fullmatch("[0-9a-f]{8}", y["id"]) and len(y["nom"]) <= 30 for y in pl["listes"])
         and not pl["plages"]["soir"]["actif"] and d.hub.apparence.status() == {"theme": "sombre", "accent": "terracotta"} and all(z[i]["nb_refuses"] for i in NEUVES) and "url" not in json.dumps([d.state.get(k) for k in ("favoris", "playlists", "apparence")]), "fichier hostile : les mêmes refus que les routes, et chacun est dit", {i: (z[i]["nb"], z[i]["nb_refuses"]) for i in z})

print("\n%d contrôles bons, %d en échec%s" % (bons[0], len(echecs), " : " + ", ".join(echecs) if echecs else ". Tout est bon."))
import shutil                                                       # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if echecs else 0)

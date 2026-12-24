#!/usr/bin/env python3
"""Régression 1.0.74 — favoris, thème par défaut, playlists, flash info à heure fixe, install.log masqué (démon).

    python3 securite/regression/1.0.74-themes.py [dossier src]

Démon simulé EN MÉMOIRE (horloge fausse, port libre de 127.0.0.1), jamais ydzd --sim, aucune requête Internet (flux d'actualités factice).
  D rien par défaut ;  F favoris ;  T thème ;  P playlists ;  I flash info ;  R routines ;  G install.log ;  N niveaux d'accès.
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
from ydz import config, diag, favoris as FA, infos as IN, majydz, mondes, musique as MU, photos, playlists as PL, sauvegarde, visiteur   # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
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
post(n, "/api/favoris", action="epingler", type="routine", ref="abcdef01"); post(n, "/api/favoris", action="epingler", type="minuteur", ref="fa000001"); post(n, "/api/favoris", action="epingler", type="app", ref="minecraft")
v, e = L()[0], L(True)[0]
verifier("F8", v["nom"] == "Soirée secrète" and v["permis"] and e["nom"] == "Routine" and e["permis"] is False and "écran" in e["raison"] and "secrète" not in json.dumps(L(True)), "écran sans code : la routine non marquée n'est ni permise, ni nommée", e)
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
h.invites.regler({"duree": "6h"}, False, None)
inv = [appel(n, m, c, b if m == "POST" else None)[0] for c, b in MES.items() for m in ("GET", "POST")]
e = h.pour_ecran(h.snapshot(n.status()), dict(LOCAL))
verifier("N4", inv == [403] * 6 and appel(n, "POST", "/api/musique", {"action": "playlist", "id": None})[0] == 403 and "favoris" not in e and "apparence" not in e, "mode Invités : aucune de ces routes, rien de neuf dans l'état réduit", inv)
verifier("N5", "\"A\"" not in json.dumps(e.get("musique")), "l'état des invités ne porte aucun nom de playlist")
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
srv.shutdown()

print("\n%d contrôles bons, %d en échec%s" % (bons[0], len(echecs), " : " + ", ".join(echecs) if echecs else ". Tout est bon."))
import shutil                                                       # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if echecs else 0)

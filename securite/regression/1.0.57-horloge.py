#!/usr/bin/env python3
"""Régression 1.0.57 — minuteur et réveil de l'écran de la tour, rapport du matin (réglages).

    python3 securite/regression/1.0.57-horloge.py [dossier src]

Le démon simulé EN MÉMOIRE (horloge fausse : s.now = lambda: s.t, horloge monotone fausse aussi ; le serveur HTTP sur un
port libre de 127.0.0.1, jamais ydzd --sim). Vérifie :
  * minuteur : contrat, sonnerie à l'heure, une écriture à la création et une au déclenchement (aucune entre les deux),
    redémarrage du démon (le minuteur survit), retard < 10 min au retour (sonne), retard > 10 min (ne sonne pas, journal) ;
  * réveil : à l'heure, une seule fois (et éteint ensuite), jours de la semaine, pas de rattrapage au-delà de 2 min,
    redémarrage dans la minute (pas de deuxième sonnerie), changements d'heure (été, hiver), 23:59 vu à 00:00:30,
    réveil réglé dans sa propre minute (ne sonne pas pour l'heure déjà passée) ;
  * sonnerie : répéter dans 9 min, arrêt automatique après 3 min (sans écriture), arrêt, id d'une autre sonnerie refusé,
    l'écran se rallume (rétroéclairage, « jour » dans /run/ydz/ecran-nuit malgré la nuit), notification seulement si
    « prévenir aussi » est coché ;
  * bornes et validation hostile ; accès anonyme 401, écran local permis ; journal à libellés fixes (le nom n'y entre pas) ;
    rien dans l'espace visiteurs ; réglages du rapport du matin (défauts, plage, refus).
"""
import json
import os
import shutil
import socket
import sys
import tempfile
import time
import urllib.error
import urllib.request

os.environ["TZ"] = "Europe/Paris"                 # heure locale de la tour (changements d'heure réels)
time.tzset()

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1057-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import horloge as HZ            # noqa: E402
from ydz import maison as MA             # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""),
          flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h, mi, s=0):
    """Epoch d'une heure locale (Europe/Paris)."""
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


CONF = "noeuds=forge\nrole=forge\n"


def nouveau(s=None, t=None):
    """Un démon simulé. Avec `s` : le MÊME système (fichiers gardés) — c'est un redémarrage du démon."""
    if s is None:
        s = SimSystem("forge", BASE)
        s.t = heure(2027, 3, 1, 7, 0) if t is None else t        # un lundi
        s.m = 1000.0
        s.now = lambda: s.t
        s.monotonic = lambda: s.m
    node = Node(s, config.Config(*config.parse_conf(CONF)), BASE)
    return s, node, node.hub.horloge


def avancer(s, sec):
    s.t += sec
    s.m += sec


def compter_ecritures(s, node):
    ecrits = []
    vraie = s.write
    s.write = lambda path, *a, **k: (ecrits.append(path), vraie(path, *a, **k))[1] if path == node.state.path \
        else vraie(path, *a, **k)
    return ecrits


def refus(h, corps):
    try:
        h.agir(corps)
        return None
    except ApiError as e:
        return (e.status, e.code)


# ======================================================================================= 1. minuteur
s, node, h = nouveau()
ecrits = compter_ecritures(s, node)
st, ecran = h.agir({"action": "minuteur", "duree_s": 720, "nom": "Pâtes"})
m = st["minuteurs"][0]
verifier("M1", set(m) == {"id", "nom", "fin", "duree_s", "reste_s"} and m["nom"] == "Pâtes" and m["duree_s"] == 720
         and m["fin"] == int(s.t) + 720 and m["reste_s"] == 720 and len(m["id"]) == 8 and ecran is True
         and len(ecrits) == 1 and st["sonnerie"] is None,
         "création : contrat exact (id tiré par le démon), une seule écriture", (sorted(m), len(ecrits)))
del ecrits[:]
for _ in range(300):                       # 10 minutes de boucle du hub (toutes les 2 s)
    avancer(s, 2)
    h.tick()
verifier("M2", ecrits == [] and h.status()["sonnerie"] is None and h.status()["minuteurs"][0]["reste_s"] == 120,
         "pendant le décompte : aucune écriture (300 tours de boucle), rien ne sonne", len(ecrits))
avancer(s, 119)
h.tick()
verifier("M3", h.status()["sonnerie"] is None, "une seconde avant la fin : silence")
avancer(s, 1)
node.hub.tick(node.status())
son = h.status()["sonnerie"]
verifier("M4", son is not None and son["type"] == "minuteur" and son["nom"] == "Pâtes" and son["id"] == m["id"]
         and son["depuis"] == int(s.t) and h.status()["minuteurs"] == [] and len(ecrits) == 1,
         "à zéro : la sonnerie part (type, nom, depuis), le minuteur est retiré, une écriture", (son, len(ecrits)))
e = node.dispatch("GET", "/api/etat", {}, {}, {"local": True})[1]
verifier("M5", e.get("horloge", {}).get("sonnerie", {}).get("id") == m["id"],
         "/api/etat : bloc « horloge » avec la sonnerie en cours")
del ecrits[:]
avancer(s, 179)
h.tick()
verifier("M6", h.status()["sonnerie"] is not None, "après 2 min 59 : sonne encore")
avancer(s, 1)
h.tick()
verifier("M7", h.status()["sonnerie"] is None and ecrits == [], "après 3 min : arrêt automatique, sans écriture", ecrits)

# --- redémarrage du démon
s, node, h = nouveau()
h.agir({"action": "minuteur", "duree_s": 600, "nom": "Lessive"})
h.agir({"action": "minuteur", "duree_s": 3600, "nom": "Four"})
s, node, h = nouveau(s)                    # même système : le démon redémarre
verifier("M8", [x["nom"] for x in h.status()["minuteurs"]] == ["Lessive", "Four"],
         "redémarrage : les minuteurs sont toujours là")
avancer(s, 600 + 300)                      # démon arrêté pendant la fin du premier (5 min de retard au retour)
s, node, h = nouveau(s)
h.tick()
son = h.status()["sonnerie"]
verifier("M9", son is not None and son["nom"] == "Lessive" and [x["nom"] for x in h.status()["minuteurs"]] == ["Four"],
         "échu démon arrêté, 5 min de retard : il sonne au retour", son)
h.agir({"action": "arreter"})
avancer(s, 3000 + 660)                     # le second : 11 min de retard au retour
s, node, h = nouveau(s)
h.tick()
journal = [x.get("texte") for x in node.hub.activite.liste(20, "auto")]
verifier("M10", h.status()["sonnerie"] is None and h.status()["minuteurs"] == []
         and any("échu pendant l'arrêt" in (t or "") for t in journal),
         "11 min de retard : retiré sans sonner, une ligne au journal", journal[:3])

# ======================================================================================= 2. réveils
s, node, h = nouveau(t=heure(2027, 3, 1, 7, 0))          # lundi 07:00
ecrits = compter_ecritures(s, node)
st, _ = h.agir({"action": "reveil_regler", "heure": "07:30", "nom": "Debout"})
r = st["reveils"][0]
verifier("R1", set(r) - {"aube"} == {"id", "heure", "jours", "nom", "actif", "prochain"}   # 1.0.63 : + « aube » and r["jours"] == [] and r["actif"] is True
         and r["prochain"] == int(heure(2027, 3, 1, 7, 30)) and len(ecrits) == 1,
         "création : contrat exact, une seule fois, prochain = aujourd'hui 07:30, une écriture", (sorted(r), len(ecrits)))
del ecrits[:]
s.t = heure(2027, 3, 1, 7, 29, 59)
h.tick()
verifier("R2", h.status()["sonnerie"] is None and ecrits == [], "07:29:59 : silence, aucune écriture")
s.t = heure(2027, 3, 1, 7, 30, 1)
h.tick()
st = h.status()
verifier("R3", st["sonnerie"] and st["sonnerie"]["type"] == "reveil" and st["sonnerie"]["nom"] == "Debout"
         and st["reveils"][0]["actif"] is False and st["reveils"][0]["prochain"] is None and len(ecrits) == 1,
         "07:30 : il sonne, puis s'éteint (une seule fois) ; une écriture", (st["sonnerie"], len(ecrits)))
h.agir({"action": "arreter", "id": st["sonnerie"]["id"]})
s.t = heure(2027, 3, 1, 7, 30, 40)
s, node, h = nouveau(s)                    # redémarrage dans la minute
h.tick()
verifier("R4", h.status()["sonnerie"] is None, "redémarrage du démon dans la minute : pas de deuxième sonnerie")

# jours de la semaine (mardi seulement) et réveil réutilisé
s, node, h = nouveau(t=heure(2027, 3, 1, 6, 0))
rid = h.agir({"action": "reveil_regler", "heure": "07:30", "jours": ["mar"]})[0]["reveils"][0]["id"]
sonne = []
for jour in range(1, 5):                   # lundi 1er mars -> jeudi 4 mars, toutes les 30 s autour de 07:30
    s.t = heure(2027, 3, jour, 7, 28)
    for _ in range(10):
        avancer(s, 30)
        h.tick()
        if h.status()["sonnerie"]:
            sonne.append(time.strftime("%a %H:%M", time.localtime(s.t)))
            h.agir({"action": "arreter"})
verifier("R5", sonne == ["Tue 07:30"] and h.status()["reveils"][0]["actif"] is True,
         "jours : mardi seulement, une fois ; le réveil reste allumé", sonne)
p = h.status()["reveils"][0]["prochain"]
verifier("R6", p == int(heure(2027, 3, 9, 7, 30)), "prochain : le mardi suivant", time.ctime(p or 0))

# pas de rattrapage au-delà de 2 minutes
s, node, h = nouveau(t=heure(2027, 3, 1, 7, 0))
h.agir({"action": "reveil_regler", "heure": "08:00", "jours": ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]})
s.t = heure(2027, 3, 1, 8, 2, 1)           # tour arrêtée de 07:59 à 08:02:01
h.tick()
c1 = h.status()["sonnerie"]
s.t = heure(2027, 3, 2, 8, 1, 50)          # le lendemain : 1 min 50 de retard
h.tick()
c2 = h.status()["sonnerie"]
verifier("R7", c1 is None and c2 is not None, "2 min 01 de retard : rien ; 1 min 50 : il sonne", (c1, c2))
verifier("R8", h.status()["reveils"][0]["jours"] == ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"],
         "tous les jours : liste rangée dans l'ordre de la semaine")

# réveil réglé dans sa propre minute : ne sonne pas pour l'heure déjà passée
s, node, h = nouveau(t=heure(2027, 3, 1, 7, 30, 20))
h.agir({"action": "reveil_regler", "heure": "07:30", "jours": ["lun", "mar"]})
h.tick()
verifier("R9", h.status()["sonnerie"] is None and h.status()["reveils"][0]["prochain"] == int(heure(2027, 3, 2, 7, 30)),
         "réglé à 07:30:20 pour 07:30 : pas de sonnerie tout de suite, prochain demain")

# 23:59 vu à 00:00:30
s, node, h = nouveau(t=heure(2027, 3, 1, 22, 0))
h.agir({"action": "reveil_regler", "heure": "23:59"})
s.t = heure(2027, 3, 2, 0, 0, 30)
h.tick()
verifier("R10", h.status()["sonnerie"] is not None, "réveil de 23:59 vu à 00:00:30 (boucle en retard) : il sonne")


def balayage(h, s, debut, fin, pas=30):
    vus = []
    s.t = debut
    while s.t < fin:
        h.tick()
        if h.status()["sonnerie"]:
            vus.append(time.strftime("%H:%M %Z", time.localtime(s.t)))
            h.agir({"action": "arreter"})
        avancer(s, pas)
    return vus


# changements d'heure (28 mars 2027 : 02:00 -> 03:00 ; 31 octobre 2027 : 03:00 -> 02:00)
s, node, h = nouveau(t=heure(2027, 3, 27, 12, 0))
h.agir({"action": "reveil_regler", "heure": "02:30", "jours": ["dim"]})
h.agir({"action": "reveil_regler", "heure": "07:00", "jours": ["dim"]})
vus = balayage(h, s, heure(2027, 3, 28, 0, 0), heure(2027, 3, 28, 9, 0))
verifier("R11", vus == ["03:30 CEST", "07:00 CEST"],
         "passage à l'heure d'été : 02:30 (qui n'existe pas) sonne une fois à 03:30 ; 07:00 sonne à 07:00", vus)
s, node, h = nouveau(t=heure(2027, 10, 30, 12, 0))
h.agir({"action": "reveil_regler", "heure": "02:30", "jours": ["dim"]})
h.agir({"action": "reveil_regler", "heure": "07:00", "jours": ["dim"]})
vus = balayage(h, s, heure(2027, 10, 31, 0, 0), heure(2027, 10, 31, 9, 0))
verifier("R12", len(vus) == 2 and vus[0].startswith("02:3") and vus[1] == "07:00 CET",
         "retour à l'heure d'hiver : 02:30 (qui existe deux fois) sonne UNE fois ; 07:00 à 07:00", vus)

# ======================================================================================= 3. sonnerie
s, node, h = nouveau(t=heure(2027, 3, 1, 6, 59))
ecrits = compter_ecritures(s, node)
rid = h.agir({"action": "reveil_regler", "heure": "07:00", "nom": "Boulot"})[0]["reveils"][0]["id"]
s.t = heure(2027, 3, 1, 7, 0, 1)
h.tick()
del ecrits[:]
verifier("S1", refus(h, {"action": "repeter", "id": "0123abcd"}) == (409, "autre_sonnerie"),
         "répéter avec l'id d'une autre sonnerie : 409")
st, _ = h.agir({"action": "repeter", "id": rid})
verifier("S2", st["sonnerie"] is None and st["repetition"] == {"nom": "Boulot", "fin": int(s.t) + 540} and len(ecrits) == 1,
         "répéter : silence, répétition dans 9 min (publiée), une écriture", (st["repetition"], len(ecrits)))
avancer(s, 539)
h.tick()
c1 = h.status()["sonnerie"]
avancer(s, 1)
h.tick()
c2 = h.status()["sonnerie"]
verifier("S3", c1 is None and c2 and c2["type"] == "reveil" and c2["nom"] == "Boulot" and h.status()["repetition"] is None,
         "9 min plus tard : le réveil resonne (et peut encore se répéter)", c2)
h.agir({"action": "arreter"})
verifier("S4", refus(h, {"action": "arreter"}) == (409, "silence") and refus(h, {"action": "repeter"}) == (409, "silence"),
         "arrêter ou répéter quand rien ne sonne : 409")
h.agir({"action": "minuteur", "duree_s": 1})
avancer(s, 1)
h.tick()
verifier("S5", refus(h, {"action": "repeter"}) == (409, "pas_reveil"), "un minuteur ne se répète pas : 409")
h.agir({"action": "arreter"})

# l'écran se rallume : rétroéclairage et sortie HDMI (nuit « écran éteint » en cours)
s, node, h = nouveau(t=heure(2027, 3, 1, 3, 0))
mai = node.hub.maison
node.state.set("affichage", dict(node.state.get("affichage", {}) or {}, nuit_actif=True, nuit_plage="heures",
                                 nuit_debut="00:00", nuit_fin="07:00", nuit_mode="eteint"))
mai.reel = True                            # écrit /run/ydz/ecran-nuit (en mémoire, système simulé)
mai._ecrire_nuit()
avant = s.files.get(MA.FICHIER_NUIT)
node.hub.screen.asleep = True
h.agir({"action": "minuteur", "duree_s": 60, "nom": "Nuit"})
avancer(s, 60)
node.hub.tick(node.status())
pendant = s.files.get(MA.FICHIER_NUIT)
reveille = node.hub.screen.asleep is False
node.dispatch("POST", "/api/horloge", {}, {"action": "arreter"}, {"local": True})
apres = s.files.get(MA.FICHIER_NUIT)
verifier("S6", avant == "eteint\n" and pendant == "jour\n" and reveille and apres == "eteint\n",
         "nuit « écran éteint » : la sonnerie rallume le rétroéclairage et la sortie HDMI, l'arrêt rend la nuit",
         (avant, pendant, reveille, apres))
mai.reel = False

# notification : seulement si « prévenir aussi » est coché ; jamais une bulle d'interface en plus
s, node, h = nouveau()
publies = []
node.events.publish = lambda t, d: publies.append(t)
h.agir({"action": "minuteur", "duree_s": 5, "nom": "Thé"})
avancer(s, 5)
h.tick()
r1 = [x for x in node.hub.notifs.recentes if x.get("type") == "horloge"]
h.agir({"action": "arreter"})
st, _ = h.agir({"action": "regler", "notifier": True})
h.agir({"action": "minuteur", "duree_s": 5, "nom": "Thé"})
avancer(s, 5)
h.tick()
r2 = [x for x in node.hub.notifs.recentes if x.get("type") == "horloge"]
verifier("S7", r1 == [] and st["notifier"] is True and len(r2) == 1 and r2[0]["texte"] == "Minuteur terminé"
         and "notification" not in publies,
         "notification : rien par défaut ; cochée, une alerte « horloge » par le canal habituel, sans bulle", r2)
verifier("S8", any(t[0] == "horloge" for t in __import__("ydz.notifs", fromlist=["TYPES"]).TYPES),
         "le type « horloge » existe dans Réglages › Notifications")

# ======================================================================================= 4. bornes et validation
s, node, h = nouveau()
for _ in range(3):
    h.agir({"action": "minuteur", "duree_s": 60})
for k in range(5):
    h.agir({"action": "reveil_regler", "heure": "0%d:00" % k})
codes = {
    "4e minuteur": refus(h, {"action": "minuteur", "duree_s": 60}),
    "6e réveil": refus(h, {"action": "reveil_regler", "heure": "09:00"}),
}
s, node, h = nouveau()
long_nom = h.agir({"action": "minuteur", "duree_s": 60, "nom": "x" * 45})[0]["minuteurs"][0]["nom"]
sale = h.agir({"action": "minuteur", "duree_s": 60,
               "nom": "a‮b​c<img src=x onerror=1>\n\t\"d'\\`"})[0]["minuteurs"][1]["nom"]
h.agir({"action": "minuteur_annuler", "id": h.status()["minuteurs"][0]["id"]})
h.agir({"action": "minuteur_annuler", "id": h.status()["minuteurs"][0]["id"]})
verifier("B1", len(long_nom) == 30, "nom de 45 caractères : coupé à 30", len(long_nom))
verifier("B2", not any(c in sale for c in "<>\"'`\\‮​\n\t") and "img src" in sale,
         "nom hostile : ni balisage, ni contrôle, ni caractère invisible (le texte reste lisible)", repr(sale))
rid = h.agir({"action": "reveil_regler", "heure": "06:00"})[0]["reveils"][0]["id"]
codes.update({
    "action inconnue": refus(h, {"action": "rm -rf"}), "action absente": refus(h, {}),
    "action nombre": refus(h, {"action": 1}), "champ en trop": refus(h, {"action": "minuteur", "duree_s": 60, "fin": 1}),
    "durée 0": refus(h, {"action": "minuteur", "duree_s": 0}), "durée 24 h + 1 s": refus(h, {"action": "minuteur", "duree_s": 86401}),
    "durée booléen": refus(h, {"action": "minuteur", "duree_s": True}),
    "durée décimale": refus(h, {"action": "minuteur", "duree_s": 60.0}),
    "durée texte": refus(h, {"action": "minuteur", "duree_s": "60"}),
    "durée absente": refus(h, {"action": "minuteur"}),
    "nom 201": refus(h, {"action": "minuteur", "duree_s": 60, "nom": "x" * 201}),
    "nom liste": refus(h, {"action": "minuteur", "duree_s": 60, "nom": ["x"]}),
    "id ../": refus(h, {"action": "minuteur_annuler", "id": "../etc/x"}),
    # (un id tout en chiffres est égal à sa version en majuscules : on en prend alors un autre, sinon cet appel
    # supprimait VRAIMENT le réveil — c'était la cause de l'échec intermittent de B4, environ 2 passages sur 100)
    "id majuscules": refus(h, {"action": "reveil_supprimer", "id": rid.upper() if rid.upper() != rid else "ABCDEF12"}),
    "id nombre": refus(h, {"action": "reveil_supprimer", "id": 12345678}),
    "id inconnu": refus(h, {"action": "reveil_supprimer", "id": "deadbeef"}),
    "heure 7:30": refus(h, {"action": "reveil_regler", "heure": "7:30"}),
    "heure saut de ligne": refus(h, {"action": "reveil_regler", "heure": "07:30\n"}),
    "heure 24:00": refus(h, {"action": "reveil_regler", "heure": "24:00"}),
    "heure nombre": refus(h, {"action": "reveil_regler", "heure": 730}),
    "sans heure": refus(h, {"action": "reveil_regler", "nom": "x"}),
    "jours lundi": refus(h, {"action": "reveil_regler", "heure": "07:30", "jours": ["lundi"]}),
    "jours doublon": refus(h, {"action": "reveil_regler", "heure": "07:30", "jours": ["lun", "lun"]}),
    "jours texte": refus(h, {"action": "reveil_regler", "heure": "07:30", "jours": "lun"}),
    "jours 8": refus(h, {"action": "reveil_regler", "heure": "07:30", "jours": ["lun"] * 8}),
    "actif oui": refus(h, {"action": "reveil_regler", "id": rid, "actif": "oui"}),
    "actif 1": refus(h, {"action": "reveil_regler", "id": rid, "actif": 1}),
    "notifier 1": refus(h, {"action": "regler", "notifier": 1}),
    "notifier absent": refus(h, {"action": "regler"}),
})
attendus = {"4e minuteur": 409, "6e réveil": 409, "id inconnu": 404}
mauvais = {k: v for k, v in codes.items() if v is None or v[0] != attendus.get(k, 400)}
verifier("B3", not mauvais and len(h.status()["reveils"]) == 1 and h.status()["minuteurs"] == [],
         "%d corps hostiles ou hors bornes : tous refusés (400, 404 ou 409), rien n'a changé" % len(codes), mauvais)
st, _ = h.agir({"action": "reveil_regler", "id": rid, "heure": "06:00"})
verifier("B4", st["reveils"][0]["heure"] == "06:00", "réglage identique : accepté")
ecrits = compter_ecritures(s, node)
h.agir({"action": "reveil_regler", "id": rid, "heure": "06:00", "actif": True})
verifier("B5", ecrits == [], "réglage inchangé : aucune écriture", ecrits)
# état abîmé (fichier modifié à la main) : rien ne casse, les entrées fautives sautent
node.state.set("horloge", {"minuteurs": [{"id": "zz", "fin": "x"}, {"id": "0123abcd", "nom": "ok", "fin": int(s.t) + 60,
                                                                     "duree_s": 60}] * 3,
                           "reveils": "pas une liste", "faits": [1], "notifier": "oui", "repetition": {"id": 5}})
st = h.status()
verifier("B6", len(st["minuteurs"]) == 1 and st["reveils"] == [] and st["notifier"] is False and st["repetition"] is None,
         "état abîmé : relu sans erreur, entrées fautives et doublons écartés", st["minuteurs"][:1])
h.tick()

# ======================================================================================= 5. réglages du rapport du matin
s, node, h = nouveau(t=heure(2027, 3, 1, 7, 0))
mai = node.hub.maison
m1 = mai.status()["matin"]
s.t = heure(2027, 3, 1, 11, 0)
m2 = mai.status()["matin"]
verifier("A1", m1 == {"actif": True, "debut": "06:30", "fin": "10:00", "en_cours": True, "detail": False} and m2["en_cours"] is False,
         "rapport du matin : allumé par défaut, 06:30 à 10:00 ; « en_cours » à l'heure locale", (m1, m2))
r = []
for corps in ({"matin_debut": "07:30\n"}, {"matin_fin": "25:00"}, {"matin_actif": "oui"}, {"matin_actif": 1},
              {"nuit_debut": "00:00\n"}):
    try:
        mai.regler(corps)
        r.append(None)
    except ApiError as e:
        r.append(e.status)
mai.regler({"matin_actif": False, "matin_debut": "05:00", "matin_fin": "12:00"})
s.t = heure(2027, 3, 1, 7, 0)
verifier("A2", r == [400] * 5 and mai.status()["matin"] == {"actif": False, "debut": "05:00", "fin": "12:00", "en_cours": False, "detail": False}
         and node.state.get("affichage")["matin_debut"] == "05:00",
         "refus (heure avec saut de ligne, 25:00, booléens faux) ; réglage persisté comme les autres réglages de l'écran", r)

# ======================================================================================= 7. constats de l'audit 1.0.57
from ydz import notifs as NT                                                         # noqa: E402

# A57-01 / A57-02 / A57-08 : budget à part, texte envoyé neutralisé, libellé fixe au journal
s, node, h = nouveau()
node.state.set("notifications", {"ntfy_sujet": "ydz-essai", "ntfy_actif": True})
vus = []
vrai_relais = node.hub.notifs.relayer
node.hub.relais[node.hub.relais.index(vrai_relais)] = lambda a: (vus.append((dict(a), vrai_relais(a))), vus[-1][1])[1]
h.agir({"action": "regler", "notifier": True})
for i in range(10):
    h.agir({"action": "minuteur", "duree_s": 1, "nom": "[Voir](https://e.io/%d) @everyone" % i})
    avancer(s, 2)
    h.tick()
    h.agir({"action": "arreter"})
parties = [a for a, ok in vus if a.get("type") == "horloge" and ok]
for i in range(25):
    node.hub.alerte("maj_apps", "info", "Mise à jour disponible n° %d" % i)
node.hub.alerte("temperature", "crit", "Pi One : 86 °C")
crit = vus[-1][1]
verifier("A57-01", len(parties) == 6 and crit is True and NT.Limiteur.budget({"type": "agents", "niveau": "warn"}) == "info",
         "budgets séparés : 6 sonneries par heure au plus, puis 25 « info » ; l'alerte critique part quand même ; agents = info",
         (len(parties), crit))
envoi = parties[0].get("texte_envoi", "")
verifier("A57-02", envoi.startswith("Minuteur terminé : ") and "Voir" in envoi and not any(x in envoi for x in ("](", "://", "e.io", "@", "["))
         and parties[0]["texte"] == "Minuteur terminé", "texte envoyé : nom neutralisé (ni lien, ni balisage, ni mention)", envoi)
journal = [x.get("texte") for x in node.hub.activite.liste(80, "tout")]
verifier("A57-08", "Minuteur terminé" in journal and not any("Voir" in (t or "") or "e.io" in (t or "") for t in journal)
         and all(x.get("texte") == "Minuteur terminé" for x in node.hub.notifs.recentes if x.get("type") == "horloge"),
         "« notifier » coché : libellé fixe au journal et dans la liste des alertes, le nom seulement dans l'envoi")

# A57-03 : réglage « montrer le détail sur l'écran de la tour »
s, node, h = nouveau()
mai = node.hub.maison
d1 = mai.status()["matin"]["detail"]
try:
    mai.regler({"matin_detail": "oui"})
    c = 200
except ApiError as ex:
    c = ex.status
mai.regler({"matin_detail": True})
verifier("A57-03", d1 is False and c == 400 and mai.status()["matin"]["detail"] is True
         and node.state.get("affichage")["matin_detail"] is True,
         "matin_detail : éteint par défaut, booléen strict, persisté avec les réglages de l'écran")

# A57-04 : la nuit, 4 rallumages par heure ; un arrêt par l'API rend l'écran à sa veille
s, node, h = nouveau(t=heure(2027, 3, 1, 23, 0))
node.state.set("affichage", dict(node.state.get("affichage", {}) or {}, nuit_actif=True, nuit_plage="heures",
                                 nuit_debut="22:00", nuit_fin="07:00", nuit_mode="eteint"))
mai = node.hub.maison
mai.reel = True
sc = node.hub.screen
sc.path = sc.path or "/sys/class/backlight/essai"
rallumes, nuit_jour = 0, 0
for i in range(6):
    sc.asleep = True
    sc.last = s.m - 3600
    h.agir({"action": "minuteur", "duree_s": 1})
    avancer(s, 2)
    node.hub.tick(node.status())
    rallumes += sc.asleep is False
    nuit_jour += s.files.get(MA.FICHIER_NUIT) == "jour\n"
    h.agir({"action": "arreter"})
    sc.tick()
    avancer(s, 300)
verifier("A57-04a", rallumes == 4 and nuit_jour == 4 and h.status()["sonnerie"] is None,
         "nuit : 6 sonneries dans l'heure, l'écran éteint n'est rallumé que 4 fois", (rallumes, nuit_jour))
s.t, s.m = s.t + 3600, s.m + 3600
sc.asleep = True
sc.last = s.m - 3600
h.agir({"action": "minuteur", "duree_s": 1})
avancer(s, 2)
node.hub.tick(node.status())
eveille = sc.asleep is False
h.agir({"action": "arreter"}, client="192.168.1.30")          # depuis un téléphone
avancer(s, 2)
sc.tick()
verifier("A57-04b", eveille and sc.asleep is True and s.files.get(MA.FICHIER_NUIT) == "eteint\n",
         "sonnerie arrêtée depuis un autre appareil : l'écran retourne à sa veille aussitôt (pas compté comme activité)")
mai.reel = False

# A57-05 : débit par client sur les actions qui écrivent
s, node, h = nouveau()
codes = []
for i in range(31):
    try:
        h.agir({"action": "regler", "notifier": i % 2 == 0}, client="192.168.1.50")
        codes.append(200)
    except ApiError as ex:
        codes.append((ex.status, ex.code))
autre = h.agir({"action": "regler", "notifier": True}, client="192.168.1.51")[0]["notifier"]
arret = refus(h, {"action": "arreter"})
avancer(s, 61)
apres = h.agir({"action": "regler", "notifier": False}, client="192.168.1.50")[0]["notifier"]
verifier("A57-05", codes[:30] == [200] * 30 and codes[30] == (429, "trop_vite") and autre is True and arret == (409, "silence")
         and apres is False, "30 écritures par minute et par client, 429 au-delà ; un autre client, « arrêter » et la minute suivante passent",
         codes[28:])

# A57-06 : échéance monotone, « modifie » au présent, réveil manqué journalisé
s, node, h = nouveau()
h.agir({"action": "minuteur", "duree_s": 300})
avancer(s, 10)
s.t += 3600                                  # l'heure murale saute d'une heure
h.tick()
a1 = h.status()["sonnerie"] is None and h.status()["minuteurs"][0]["reste_s"] == 290
avancer(s, 290)
h.tick()
verifier("A57-06a", a1 and h.status()["sonnerie"] is not None, "minuteur de 5 min : sonne au bout de 5 min malgré un saut d'heure d'1 h")
s, node, h = nouveau(t=heure(2027, 3, 1, 9, 0))           # horloge en avance au réglage, puis corrigée
h.agir({"action": "reveil_regler", "heure": "07:30", "jours": ["lun", "mar"]})
s.t = heure(2027, 3, 1, 7, 29)
vus = balayage(h, s, s.t, heure(2027, 3, 1, 7, 33))
verifier("A57-06b", vus == ["07:30 CET"], "réveil réglé quand l'horloge avançait, horloge corrigée : il sonne à l'heure", vus)
s, node, h = nouveau(t=heure(2027, 3, 1, 6, 59, 50))
h.agir({"action": "reveil_regler", "heure": "07:00", "nom": "Train"})
avancer(s, 135)
h.tick()
journal = [x.get("texte") for x in node.hub.activite.liste(10, "auto")]
verifier("A57-06c", h.status()["sonnerie"] is None and h.status()["reveils"][0]["actif"] is False
         and any(t and t.startswith("Réveil manqué") and "Train" not in t for t in journal),
         "réveil unique manqué (boucle en retard de 2 min 15) : désactivé, une ligne fixe au journal", journal[:2])

# A57-07 : état persisté abîmé
s, node, h = nouveau()
node.state.set("horloge", {"minuteurs": [{"id": "0123abcd", "nom": "x" * 300, "fin": int(s.t) + 60, "duree_s": 60},
                                         {"id": "0123abce", "nom": "ok", "fin": 2 ** 40, "duree_s": 60}],
                           "reveils": [{"id": "0123abcf", "heure": "07:00", "jours": [], "nom": "y", "actif": True,
                                        "modifie": 2 ** 40}]})
st = h.status()
node.state.set("affichage", {"matin_debut": None, "matin_fin": ["a"], "nuit_debut": "99:99", "nuit_actif": "x",
                             "nuit_decalage_lever": "z", "meteo_lat": "nord"})
c, e = node.dispatch("GET", "/api/etat", {}, {}, {"local": True})
verifier("A57-07", [m["nom"] for m in st["minuteurs"]] == ["ok"] and st["minuteurs"][0]["reste_s"] <= 86400
         and st["reveils"][0]["prochain"] is not None and c == 200
         and e["affichage"]["matin"]["debut"] == "06:30" and e["affichage"]["nuit"]["debut"] == "00:00",
         "état abîmé : nom de 300 caractères écarté, fin bornée à 24 h, « modifie » au présent, réglages de l'écran par défaut",
         (st["minuteurs"], c))

# ======================================================================================= 6. HTTP, journal, visiteurs


def port_libre():
    so = socket.socket()
    so.bind(("127.0.0.1", 0))
    p = so.getsockname()[1]
    so.close()
    return p


PORT = port_libre()
B = "http://127.0.0.1:%d" % PORT
s6 = SimSystem("forge", BASE)
node6 = Node(s6, config.Config(*config.parse_conf(CONF)), BASE)
node6.local.open = False
srv = serve(node6, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
ECRAN = {"X-YDZ-Local": s6.files[authmod.LocalToken.KIOSK_FILE].strip()}


def http(methode, chemin, corps=None, entetes=None):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(B + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as rep:
            return rep.status, json.loads(rep.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


try:
    http("POST", "/api/auth/pin", {"pin": "482915"}, ECRAN)
    c1, r1 = http("GET", "/api/horloge")
    c2, r2 = http("POST", "/api/horloge", {"action": "minuteur", "duree_s": 60, "nom": "Intrus"})
    c3, r3 = http("GET", "/api/etat")
    verifier("H1", c1 == 401 and c2 == 401 and c3 == 401 and "minuteurs" not in r1 and "horloge" not in r3
             and node6.hub.horloge.status()["minuteurs"] == [],
             "anonyme (code PIN choisi) : lecture et action refusées (401), rien de lisible", (c1, c2, c3))
    c4, r4 = http("POST", "/api/horloge", {"action": "minuteur", "duree_s": 720, "nom": "Secret de Justin"}, ECRAN)
    c5, r5 = http("POST", "/api/horloge", {"action": "reveil_regler", "heure": "07:15", "nom": "Mot caché"}, ECRAN)
    c6, r6 = http("GET", "/api/horloge", entetes=ECRAN)
    verifier("H2", c4 == 200 and c5 == 200 and c6 == 200 and r6["minuteurs"][0]["nom"] == "Secret de Justin"
             and r6["reveils"][0]["heure"] == "07:15",
             "écran de la tour : tout est permis sans code (niveau « action »)", (c4, c5, c6))
    c7, _ = http("POST", "/api/horloge", {"action": "minuteur", "duree_s": 60}, dict(ECRAN, Origin="http://piege.example"))
    verifier("H3", c7 == 403, "autre origine : 403", c7)
    journal = [x.get("texte") for x in node6.hub.activite.liste(40, "tout")]
    verifier("H4", "Minuteur lancé (12 min)" in journal and "Réveil réglé à 07:15" in journal
             and not any("Secret" in (t or "") or "caché" in (t or "") for t in journal),
             "journal : libellés fixes, le nom choisi n'y entre pas", journal[:3])
    pub = json.dumps(visiteur.etat_public(node6.hub), ensure_ascii=False)
    verifier("H5", "Secret" not in pub and "caché" not in pub and "horloge" not in pub and "minuteur" not in pub
             and "07:15" not in pub, "espace visiteurs : rien de l'horloge")
    c8, r8 = http("POST", "/api/horloge", {"action": "minuteur", "duree_s": 60, "nom": "y" * 5000}, ECRAN)
    verifier("H6", c8 == 400 and len(node6.hub.horloge.status()["minuteurs"]) == 1, "nom de 5000 caractères : 400", c8)
finally:
    srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

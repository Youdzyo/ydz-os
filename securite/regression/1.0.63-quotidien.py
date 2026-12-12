#!/usr/bin/env python3
"""Régression 1.0.63 — vie quotidienne : rappels, lever de soleil, modes Vacances et Travail, musique automatique.

    python3 securite/regression/1.0.63-quotidien.py [dossier src]

Le démon simulé EN MÉMOIRE (horloge fausse : s.now = lambda: s.t, horloge monotone fausse aussi ; le serveur HTTP sur un
port libre de 127.0.0.1, jamais ydzd --sim). Vérifie :
  * récurrences : chaque jour, jours choisis, une semaine sur deux (parité), mensuel (le 31 d'un mois court -> son dernier
    jour, février compris), rendez-vous daté (une fois, puis dans l'agenda du jour) ;
  * horloge qui saute en avant (plusieurs jours) ou recule : jamais de rafale, au plus la dernière échéance manquée si
    elle a moins de 12 h, rien ne se répète ; redémarrage du démon ;
  * écritures : aucune pendant 10 minutes sans échéance ; une au déclenchement ; une à « Fait » ;
  * bornes : 20 rappels, noms hostiles, champs et valeurs hors liste ;
  * mode Nuit (pas de son, la carte attend), modes Vacances et Travail (ce qui est retenu, ce qui passe, fin automatique,
    alertes renforcées, réveils muets, lever de soleil) ; jeton de raccourci refusé pour Vacances, Travail permis ;
  * musique : volume de nuit et retour (sans écraser un réglage fait à la main), pause sur alerte critique ;
  * niveaux d'accès des nouvelles routes (rien sans session, rien pour les visiteurs), journal à libellés fixes.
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

os.environ["TZ"] = "Europe/Paris"
time.tzset()

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1063-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

import datetime as dt                    # noqa: E402
from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import quotidien as QT          # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.raccourcis import Autorisation  # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""),
          flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h, mi, s=0):
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


CONF = "noeuds=forge\nrole=forge\n"


def nouveau(s=None, t=None, nuit=False):
    if s is None:
        s = SimSystem("forge", BASE)
        s.t = heure(2027, 3, 1, 12, 0) if t is None else t           # lundi 1er mars 2027, midi
        s.m = 1000.0
        s.now = lambda: s.t
        s.monotonic = lambda: s.m
    node = Node(s, config.Config(*config.parse_conf(CONF)), BASE)
    node.state.set("affichage", dict(node.state.get("affichage", {}) or {}, nuit_actif=nuit, matin_actif=False))
    return s, node, node.hub.quotidien


def avancer(s, sec):
    s.t += sec
    s.m += sec


def aller(s, t):
    s.m += max(0, t - s.t)
    s.t = t


def compter(s, node):
    ecrits = []
    vraie = s.write
    s.write = lambda path, *a, **k: (ecrits.append(path), vraie(path, *a, **k))[1] if path == node.state.path \
        else vraie(path, *a, **k)
    return ecrits


def refus(f, *a, **k):
    try:
        f(*a, **k)
        return None
    except ApiError as e:
        return (e.status, e.code)


def cartes(q):
    return [c["nom"] for c in q.status()["cartes"]]


def tic(q, node=None):
    q._minute = None
    q.tick()


# ======================================================================================= 1. récurrences (calcul)
R = lambda **k: dict({"frequence": "jour", "jours": [], "jour_mois": None, "date": None, "depart": None}, **k)  # noqa: E731
D = dt.date
verifier("C1", all(QT.tombe_le(R(), D(2027, 3, j)) for j in range(1, 32)), "chaque jour : tous les jours")
sem = R(frequence="semaine", jours=["mar", "ven"])
verifier("C2", [d.day for d in (D(2027, 3, j) for j in range(1, 15)) if QT.tombe_le(sem, d)] == [2, 5, 9, 12],
         "jours choisis (mardi, vendredi)")
deux = R(frequence="2semaines", jours=["mar"], depart="2027-03-01")
mardis = [d.day for d in (D(2027, 3, j) for j in range(1, 32)) if QT.tombe_le(deux, d)]
verifier("C3", mardis == [2, 16, 30], "une semaine sur deux : la semaine de « depart », puis une sur deux", mardis)
deux_b = R(frequence="2semaines", jours=["mar"], depart="2027-03-12")      # vendredi de la même semaine : même parité
verifier("C4", [d.day for d in (D(2027, 3, j) for j in range(1, 32)) if QT.tombe_le(deux_b, d)] == [9, 23],
         "une semaine sur deux : seule la semaine de « depart » compte, pas son jour")
m31 = R(frequence="mois", jour_mois=31)
jours31 = [(m, d.day) for m in range(1, 13) for d in (D(2027, m, j) for j in range(1, 32) if j <= QT.dernier_du_mois(2027, m))
           if QT.tombe_le(m31, d)]
verifier("C5", jours31[:4] == [(1, 31), (2, 28), (3, 31), (4, 30)] and len(jours31) == 12
         and QT.tombe_le(m31, D(2028, 2, 29)) and not QT.tombe_le(m31, D(2028, 2, 28)),
         "mensuel le 31 : le dernier jour des mois courts (30 avril, 28 février, 29 en année bissextile)", jours31[:4])

# ======================================================================================= 2. déclenchement, écritures
s, node, q = nouveau()
node.hub.notifs.reglages()                   # (le sujet ntfy est tiré et écrit à la première lecture : hors compte)
ecrits = compter(s, node)
st = q.agir({"action": "regler", "nom": "Poubelle jaune", "heure": "19:30", "icone": "poubelle", "frequence": "2semaines",
             "jours": ["mar"], "annonce": "son", "notifier": True})
r = st["rappels"][0]
verifier("D1", set(r) == {"id", "nom", "heure", "icone", "frequence", "jours", "jour_mois", "date", "depart", "annonce",
                          "notifier", "actif", "prochain", "passe"} and r["depart"] == "2027-03-01"
         and r["prochain"] == int(heure(2027, 3, 2, 19, 30)) and len(ecrits) == 1,
         "création : contrat exact, « depart » par défaut aujourd'hui, prochain = mardi 2 mars 19:30, une écriture",
         (r["prochain"], len(ecrits)))
del ecrits[:]
for _ in range(300):
    avancer(s, 2)
    node.hub.tick(node.status())
verifier("D2", ecrits == [] and cartes(q) == [], "10 minutes de boucle sans échéance : aucune écriture", len(ecrits))
aller(s, heure(2027, 3, 2, 19, 29, 58))
tic(q)
verifier("D3", cartes(q) == [], "deux secondes avant : rien")
aller(s, heure(2027, 3, 2, 19, 30, 1))
envoyes = []
vraie_alerte = node.hub.alerte
node.hub.alerte = lambda *a, **k: (envoyes.append((a, k)), vraie_alerte(*a, **k))[1]
tic(q)
c = q.status()["cartes"]
verifier("D4", [x["nom"] for x in c] == ["Poubelle jaune"] and c[0]["son"] is True and len(ecrits) == 1,
         "à l'heure : une carte, avec la sonnerie courte (mode Normal, jour), une écriture", (c, len(ecrits)))
verifier("D5", len(envoyes) == 1 and envoyes[0][0][:3] == ("rappel", "info", "Rappel") and envoyes[0][1]["ui"] is False
         and envoyes[0][1]["texte_envoi"] == "Rappel : Poubelle jaune",
         "notification « rappel » : libellé fixe, le nom seulement dans le texte envoyé", envoyes[:1])
journal = [x.get("texte") for x in node.hub.activite.liste(40, "tout")]
verifier("D6", not any("Poubelle" in (t or "") for t in journal), "journal : le nom du rappel n'y entre pas")
avancer(s, 30)
tic(q)
verifier("D7", q.status()["cartes"][0]["son"] is False and len(ecrits) == 1, "20 s plus tard : plus de son, aucune écriture")
del ecrits[:]
q.agir({"action": "fait", "id": r["id"]})
verifier("D8", cartes(q) == [] and len(ecrits) == 1, "« Fait » : la carte disparaît, une écriture", len(ecrits))
verifier("D9", refus(q.agir, {"action": "fait", "id": r["id"]}) == (404, "inconnu_id"), "« Fait » deux fois : 404")
aller(s, heure(2027, 3, 9, 19, 30, 5))
tic(q)
verifier("D10", cartes(q) == [], "mardi suivant (semaine « non ») : rien")
aller(s, heure(2027, 3, 16, 19, 30, 5))
tic(q)
verifier("D11", cartes(q) == ["Poubelle jaune"], "mardi d'après (semaine « oui ») : la carte")

# ======================================================================================= 3. horloge qui saute ou recule
s, node, q = nouveau(t=heure(2027, 3, 1, 6, 0))
q.agir({"action": "regler", "nom": "Plantes", "heure": "08:00", "icone": "plante", "frequence": "jour"})
q.agir({"action": "regler", "nom": "Matin", "heure": "07:00", "icone": "autre", "frequence": "jour"})
envoyes = []
node.hub.activite.auto = lambda texte, **k: envoyes.append(texte)
aller(s, heure(2027, 3, 4, 9, 0))           # l'horloge saute de trois jours
tic(q)
st = q.status()
verifier("H1", sorted(cartes(q)) == ["Matin", "Plantes"] and len(st["cartes"]) == 2,
         "saut de 3 jours : une seule carte par rappel (la dernière échéance), aucune rafale", cartes(q))
for x in st["cartes"]:
    q.agir({"action": "fait", "id": x["id"]})
aller(s, heure(2027, 3, 2, 9, 0))           # l'horloge recule de deux jours
for _ in range(5):
    avancer(s, 61)
    tic(q)
verifier("H2", cartes(q) == [], "horloge qui recule : rien ne se répète")
s2, node2, q2 = nouveau(t=heure(2027, 3, 1, 6, 0))
q2.agir({"action": "regler", "nom": "Soir", "heure": "21:00", "icone": "autre", "frequence": "jour"})
q2.agir({"action": "regler", "nom": "Matin", "heure": "07:00", "icone": "autre", "frequence": "jour"})
aller(s2, heure(2027, 3, 2, 10, 0))         # tour arrêtée de 6 h à 10 h le lendemain : 07:00 (3 h), 21:00 (13 h)
_, node3, q3 = nouveau(s2)                  # redémarrage du démon
journal3 = []
node3.hub.activite.auto = lambda texte, **k: journal3.append(texte)
tic(q3)
verifier("H3", cartes(q3) == ["Matin"] and any("plus de 12 h" in t for t in journal3),
         "redémarrage : la dernière échéance manquée de moins de 12 h s'affiche, l'autre (13 h) non, une ligne au journal",
         (cartes(q3), journal3))
s4, node4, q4 = nouveau(t=heure(2027, 3, 1, 7, 0, 30))
q4.agir({"action": "regler", "nom": "Tout de suite", "heure": "07:00", "icone": "autre", "frequence": "jour"})
tic(q4)
verifier("H4", cartes(q4) == [], "rappel réglé dans sa propre minute : pas d'échéance pour l'heure déjà passée")
s4.t = heure(2027, 3, 1, 6, 0)                # l'horloge recule SOUS l'heure de modification
st4 = q4.status()
verifier("H5", st4["rappels"][0]["prochain"] == int(heure(2027, 3, 1, 7, 0)) or st4["rappels"][0]["prochain"] is not None,
         "« modifie » est borné au présent : le rappel reste utilisable après un recul d'horloge")

# ======================================================================================= 4. bornes et validation hostile
s, node, q = nouveau()
hostile = "<script>alert(1)</script>‮​ Poubelle\x00 `jaune` \"x\" " + "y" * 60
st = q.agir({"action": "regler", "nom": hostile, "heure": "08:00", "icone": "poubelle", "frequence": "jour"})
nom = st["rappels"][0]["nom"]
verifier("B1", len(nom) <= 40 and "<" not in nom and ">" not in nom and "‮" not in nom and "\x00" not in nom
         and "`" not in nom and '"' not in nom and nom.startswith("‹script›"), "nom hostile : nettoyé, 40 caractères", nom)
for i in range(19):
    q.agir({"action": "regler", "nom": "R%d" % i, "heure": "08:00", "icone": "autre", "frequence": "jour"})
verifier("B2", refus(q.agir, {"action": "regler", "nom": "21e", "heure": "08:00", "icone": "autre", "frequence": "jour"})
         == (409, "plein") and len(q.status()["rappels"]) == 20, "20 rappels au plus : le 21e est refusé (409)")
cas = [
    ({"action": "regler", "nom": "x" * 201, "heure": "08:00", "frequence": "jour"}, "nom"),
    ({"action": "regler", "nom": "   ​ ", "heure": "08:00", "frequence": "jour"}, "nom"),
    ({"action": "regler", "nom": "a", "heure": "8:00", "frequence": "jour"}, "heure"),
    ({"action": "regler", "nom": "a", "heure": "08:00\n", "frequence": "jour"}, "heure"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "annuel"}, "frequence"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "jour", "icone": "medicament"}, "icone"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "semaine", "jours": []}, "jours"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "semaine", "jours": ["lun", "lun"]}, "jours"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "mois", "jour_mois": 32}, "jour_mois"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "mois", "jour_mois": True}, "jour_mois"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "date", "date": "2027-02-30"}, "date"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "date", "date": "2026-01-01"}, "date"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "date", "date": "2029-01-01"}, "date"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "jour", "annonce": "fort"}, "annonce"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "jour", "notifier": 1}, "notifier"),
    ({"action": "regler", "nom": "a", "heure": "08:00", "frequence": "jour", "commande": "rm"}, "champ"),
    ({"action": "executer"}, "action"),
    ({"action": "fait", "id": "../../x"}, "id"),
]
s5, node5, q5 = nouveau()
mauvais = [(b, attendu, refus(q5.agir, b)) for b, attendu in cas]
verifier("B3", all(rr is not None and rr[0] == 400 and rr[1] == attendu for _, attendu, rr in mauvais)
         and q5.status()["rappels"] == [], "valeurs hostiles ou hors liste : 400, rien n'est créé",
         [(a, rr) for _, a, rr in mauvais if rr is None or rr[1] != a][:3])
node5.state.set("quotidien", {"rappels": [{"id": "zz"}, "texte", {"id": "abcdef01", "nom": "ok", "heure": "08:00",
                                                                   "icone": "autre", "frequence": "jour", "jours": [],
                                                                   "annonce": "visuel", "notifier": False, "actif": True,
                                                                   "modifie": 2 ** 50}], "cartes": 5})
verifier("B4", [x["nom"] for x in q5.status()["rappels"]] == ["ok"], "état abîmé à la main : les entrées fautives sautent")
s6, node6, q6 = nouveau()
for i in range(30):
    if i % 2 == 0:
        q6.agir({"action": "regler", "nom": "n", "heure": "08:00", "icone": "autre", "frequence": "jour"}, client="1.2.3.4")
    else:
        q6.agir({"action": "supprimer", "id": q6.status()["rappels"][0]["id"]}, client="1.2.3.4")
verifier("B5", refus(q6.agir, {"action": "regler", "nom": "n", "heure": "08:00", "frequence": "jour"}, client="1.2.3.4")
         == (429, "trop_vite"), "débit : 30 réglages par minute et par client")

# ======================================================================================= 5. agenda du jour (rendez-vous)
s, node, q = nouveau(t=heure(2027, 3, 1, 8, 0))
q.agir({"action": "regler", "nom": "Dentiste", "heure": "16:30", "icone": "rendez-vous", "frequence": "date",
        "date": "2027-03-01", "annonce": "son"})
q.agir({"action": "regler", "nom": "Garage", "heure": "10:00", "icone": "rendez-vous", "frequence": "date",
        "date": "2027-03-05"})
v = node.hub.agenda.status()
verifier("A1", v["actif"] and [(e["heure"], e["titre"], e["local"]) for e in v["aujourdhui"]] == [("16:30", "Dentiste", True)]
         and v["prochain"]["titre"] == "Dentiste", "rendez-vous du jour dans l'agenda (écran « Aujourd'hui », rapport du "
                                                    "matin) ; celui du 5 n'y est pas aujourd'hui", v["aujourdhui"])
aller(s, heure(2027, 3, 1, 16, 30, 3))
tic(q)
aller(s, heure(2027, 3, 2, 16, 30, 3))
tic(q)
st = q.status()
d1 = [x for x in st["rappels"] if x["nom"] == "Dentiste"][0]
verifier("A2", cartes(q) == ["Dentiste"] and d1["passe"] and d1["prochain"] is None,
         "rendez-vous : une seule fois, puis « passé »", d1)
aller(s, heure(2027, 3, 10, 12, 0))
q.agir({"action": "fait", "id": d1["id"]})
tic(q)
verifier("A3", [x["nom"] for x in q.status()["rappels"]] == ["Garage"],
         "un rendez-vous passé depuis plus de 7 jours (sans carte) disparaît ; celui d'il y a 5 jours reste",
         [x["nom"] for x in q.status()["rappels"]])

# ======================================================================================= 6. mode Nuit
s, node, q = nouveau(t=heure(2027, 3, 1, 20, 0))
q.agir({"action": "regler", "nom": "Fermer les volets", "heure": "21:00", "icone": "autre", "frequence": "jour",
        "annonce": "son"})
node.hub.modes.changer("nuit")
aller(s, heure(2027, 3, 1, 21, 0, 2))
tic(q)
st = q.status()
verifier("N1", cartes(q) == ["Fermer les volets"] and st["cartes"][0]["son"] is False and st["attente_matin"] is True
         and st["muet"] == "mode Nuit", "mode Nuit : la carte est créée sans son, elle attend le matin", st["muet"])
node.hub.modes.changer("normal")
s, node, q = nouveau(t=heure(2027, 3, 1, 20, 0), nuit=True)
node.state.set("affichage", dict(node.state.get("affichage"), nuit_plage="heures", nuit_debut="22:00", nuit_fin="07:00"))
q.agir({"action": "regler", "nom": "Tard", "heure": "23:00", "icone": "autre", "frequence": "jour", "annonce": "son"})
aller(s, heure(2027, 3, 1, 23, 0, 2))
tic(q)
verifier("N2", q.status()["cartes"][0]["son"] is False and q.status()["muet"] == "nuit",
         "nuit de l'écran (heures) : pas de son non plus")

# ======================================================================================= 7. mode Travail
s, node, q = nouveau(t=heure(2027, 3, 1, 9, 0))
M = node.hub.modes
verifier("W1", refus(M.agir, {"mode": "travail"}) == (400, "duree") and refus(M.agir, {"mode": "travail", "duree": "3h"})
         == (400, "duree") and refus(M.agir, {"mode": "travail", "duree": "heure"}) == (400, "jusqua")
         and refus(M.agir, {"mode": "travail", "duree": "heure", "jusqua": "25:00"}) == (400, "jusqua")
         and refus(M.agir, {"mode": "cinema", "duree": "2h"}) == (400, "duree"),
         "Travail : durée obligatoire (1h, 2h, 4h, ou « heure » + jusqua) ; 2h n'existe pas pour Cinéma")
st = M.agir({"mode": "travail", "duree": "heure", "jusqua": "17:30"})
verifier("W2", st["actif"] == "travail" and st["fin"] == int(heure(2027, 3, 1, 17, 30)) and st["notifs_jusqua"] == st["fin"],
         "Travail jusqu'à 17:30 : fin explicite, notifications retenues jusque-là", st["fin"])
node.hub.notifs.reglages()
node.state.set("notifications", dict(node.state.get("notifications"), ntfy_actif=True))
pousses = []
vraie_pousser = node.hub.notifs.pousser
node.hub.notifs.pousser = lambda a, canaux=None: (pousses.append(a), vraie_pousser(a, canaux))[1]
node.hub.alerte("app", "warn", "Jellyfin s'est arrêtée")
node.hub.alerte("maj_apps", "info", "Mise à jour disponible")
node.hub.alerte("temperature", "crit", "Pi One chauffe : 82 °C")
node.hub.alerte("nouvel_appareil", "warn", "Appareil inconnu")
verifier("W3", [a["type"] for a in pousses] == ["temperature", "nouvel_appareil"] and len(M.retenues) == 2,
         "Travail : l'alerte critique et l'alerte de sécurité passent, les autres sont retenues",
         ([a["type"] for a in pousses], len(M.retenues)))
s.t = heure(2027, 3, 1, 17, 30, 1)
s.m += 9 * 3600
del pousses[:]
M.tick()
verifier("W5", M.actif() == "normal" and [a["type"] for a in pousses] == ["app", "maj_apps"] and not M.retenues,
         "fin automatique à 17:30 : retour au mode normal, les alertes retenues partent",
         ([a["type"] for a in pousses], M.actif()))
M.agir({"mode": "travail", "duree": "1h"})
for i in range(24):
    node.hub.alerte("app", "info", "Info %d" % i)
del pousses[:]
M.changer("normal")
verifier("W6", any(a["type"] == "mode" and "Pendant le mode Travail" in a["texte"] for a in pousses),
         "file pleine : le résumé dit « Pendant le mode Travail »", [a.get("texte") for a in pousses if a["type"] == "mode"])
q.agir({"action": "regler", "nom": "Pause", "heure": "18:00", "icone": "sport", "frequence": "jour", "annonce": "son"})
M.agir({"mode": "travail", "duree": "4h"})
aller(s, heure(2027, 3, 1, 18, 0, 2))
tic(q)
verifier("W7", q.status()["cartes"][0]["son"] is False and node.hub.musique.reglages() is not None
         and M.ecran_force() is None, "Travail : écran inchangé, carte de rappel sans sonnerie")
M.changer("normal")

# ======================================================================================= 8. mode Vacances
s, node, q = nouveau(t=heure(2027, 3, 1, 9, 0))
M = node.hub.modes
verifier("V1", refus(M.agir, {"mode": "vacances"}) == (400, "retour")
         and refus(M.agir, {"mode": "vacances", "retour": "2027-03-01"}) == (400, "retour")
         and refus(M.agir, {"mode": "vacances", "retour": "2027-04-01"}) == (400, "retour")
         and refus(M.agir, {"mode": "vacances", "retour": "2027-02-30"}) == (400, "retour")
         and refus(M.agir, {"mode": "vacances", "retour": "2027-03-10", "duree": "3h"}) == (400, "duree")
         and refus(M.agir, {"mode": "nuit", "retour": "2027-03-10"}) == (400, "retour"),
         "Vacances : date de retour obligatoire, de demain à 30 jours ; rien d'autre")
node.hub.musique.agir({"action": "regler", "allumee": True})
node.state.set("notifications", dict(node.hub.notifs.reglages(), ntfy_actif=True))
q.agir({"action": "regler", "nom": "Plantes (voisine)", "heure": "10:00", "icone": "plante", "frequence": "jour",
        "annonce": "son", "notifier": True})
node.hub.horloge.agir({"action": "reveil_regler", "heure": "09:30", "jours": [], "aube": 20})
st = M.agir({"mode": "vacances", "retour": "2027-03-15"})
verifier("V2", st["actif"] == "vacances" and st["fin"] == int(heure(2027, 3, 15, 12, 0)) and M.ecran_force() == "eteint"
         and node.hub.maison.nuit()["en_cours"] and not node.hub.musique.reglages()["allumee"]
         and node.hub.donnees.eco_actif() and M.absent(),
         "Vacances : fin le 15 à midi, écran éteint, musique coupée, économie de données, alerte à chaque inconnu")
pousses = []
vraie_pousser = node.hub.notifs.pousser
node.hub.notifs.pousser = lambda a, canaux=None: (pousses.append(a), vraie_pousser(a, canaux))[1]
recus = []
node.hub.relais.append(lambda a: recus.append((a["type"], a["niveau"])))
for t_, n_ in (("nouvel_appareil", "warn"), ("pin", "warn"), ("sauvegarde", "warn"), ("temperature", "warn"),
               ("sauvegarde", "ok"), ("app", "warn")):
    node.hub.alerte(t_, n_, "x")
verifier("V3", recus == [("nouvel_appareil", "crit"), ("pin", "crit"), ("sauvegarde", "crit"), ("temperature", "crit"),
                         ("sauvegarde", "ok"), ("app", "warn")] and not M.retenues and len(pousses) >= 4,
         "alertes renforcées : appareil inconnu, PIN verrouillé, sauvegarde ratée, température -> priorité haute ; "
         "« sauvegarde réussie » et le reste inchangés ; rien n'est retenu", recus)
aller(s, heure(2027, 3, 1, 9, 15))
node.hub.horloge.tick()
hz = node.hub.horloge.status()
verifier("V4", hz["aube"] is None, "Vacances : pas de lever de soleil")
aller(s, heure(2027, 3, 1, 9, 30, 5))
journal = []
vraie_auto = node.hub.activite.auto
node.hub.activite.auto = lambda texte, **k: (journal.append(texte), vraie_auto(texte, **k))[1]
node.hub.horloge.tick()
verifier("V5", node.hub.horloge.status()["sonnerie"] is None and "Réveil muet : mode Vacances" in journal,
         "Vacances : le réveil ne sonne pas sur la tour (une ligne au journal)", journal)
node.hub.horloge.agir({"action": "minuteur", "duree_s": 60})
avancer(s, 61)
node.hub.horloge.tick()
verifier("V6", (node.hub.horloge.status()["sonnerie"] or {}).get("type") == "minuteur",
         "Vacances : un minuteur lancé par quelqu'un sur place sonne toujours")
node.hub.horloge.agir({"action": "arreter"})
del pousses[:]
aller(s, heure(2027, 3, 1, 10, 0, 2))
tic(q)
verifier("V7", q.status()["cartes"][0]["son"] is False and any(a["type"] == "rappel" for a in pousses),
         "Vacances : rappel muet sur la tour, sa notification téléphone part (cochée)", [a["type"] for a in pousses])
aller(s, heure(2027, 3, 15, 12, 0, 5))
del pousses[:]
M.tick()
verifier("V8", M.actif() == "absent" and node.hub.donnees.eco_actif() and M.ecran_force() == "eteint"
         and node.hub.musique.reglages()["allumee"] is False and M.status()["fin"] is None,
         "A63-03 : fin AUTOMATIQUE : mode Absent sans durée, rien ne se rallume (écran, musique), économie gardée")
verifier("A63-03", any(a["type"] == "mode" and "reste en mode Absent" in a["texte"] for a in pousses)
         and M.reveils_muets() and M.renforcer("pin", "warn") == "warn",
         "A63-03 : notification « Le mode Vacances est terminé… », réveils toujours muets, alertes renforcées terminées",
         [a.get("texte") for a in pousses])
node.hub.horloge.agir({"action": "reveil_regler", "heure": "13:00", "jours": []})
aller(s, heure(2027, 3, 15, 13, 0, 2))
node.hub.horloge.tick()
verifier("A63-03b", node.hub.horloge.status()["sonnerie"] is None, "Absent après les vacances : un réveil reste muet")
M.changer("normal")
verifier("A63-03c", M.actif() == "normal" and not node.hub.donnees.eco_actif() and node.hub.musique.reglages()["allumee"]
         and not M.reveils_muets(), "retour manuel au mode Normal : tout revient (musique, économie)")
node.hub.alerte("pin", "warn", "x")
verifier("V9", recus[-1] == ("pin", "warn"), "hors Vacances : l'alerte garde son niveau")
s10, node10, _ = nouveau(t=heure(2027, 3, 1, 9, 0))
node10.hub.musique.agir({"action": "regler", "allumee": True})
node10.hub.modes.agir({"mode": "vacances", "retour": "2027-03-05"})
node10.hub.modes.changer("normal")
verifier("A63-03d", node10.hub.modes.actif() == "normal" and node10.hub.musique.reglages()["allumee"]
         and not node10.hub.donnees.eco_actif(), "sortie MANUELLE de Vacances : tout est remis comme avant")

# ======================================================================================= 9. raccourcis Siri
s, node, q = nouveau(t=heure(2027, 3, 1, 9, 0))
RC = node.hub.raccourcis
az = Autorisation("a1b2c3d4", "iPhone", ["mode", "parler"])
r1 = refus(RC.route, "mode", {"mode": "vacances"}, {"raccourci": az})
verifier("J1", r1 == (403, "vacances_interface") and node.hub.modes.actif() == "normal",
         "jeton (permission « mode ») : Vacances refusé (403), rien ne change", r1)
out = RC.route("mode", {"mode": "travail", "duree": "2h"}, {"raccourci": az})
verifier("J2", out["ok"] and node.hub.modes.actif() == "travail" and "2 heures" in out["texte"],
         "jeton : Travail pour 2 h permis", out["texte"])
node.hub.modes.changer("normal")
out = RC.route("parler", {"texte": "mode travail pendant 2 heures"}, {"raccourci": az})
verifier("J3", out["ok"] and node.hub.modes.status()["duree"] == "2h" and node.hub.modes.actif() == "travail",
         "« mode travail pendant 2 heures » compris", out["texte"])
node.hub.modes.changer("normal")
out = RC.route("parler", {"texte": "mode travail"}, {"raccourci": az})
verifier("J4", out["ok"] and node.hub.modes.status()["duree"] == "2h" and "2 heures" in out["texte"],
         "« mode travail » seul : 2 heures (la réponse le dit)", out["texte"])
node.hub.modes.changer("normal")
o1 = RC.route("parler", {"texte": "mode travail pendant 3 heures"}, {"raccourci": az})
o2 = RC.route("parler", {"texte": "mode vacances"}, {"raccourci": az})
o3 = RC.parler_session({"texte": "mets le mode vacances"}, {"local": True})
o4 = RC.route("parler", {"texte": "mode cinéma pendant 2 heures"}, {"raccourci": az})
verifier("J5", not o1["ok"] and not o2["ok"] and not o2["compris"] and not o3["ok"] and not o4["ok"]
         and node.hub.modes.actif() == "normal",
         "Travail 3 h, « mode vacances » (jeton ou interface), Cinéma 2 h : rien n'est fait",
         (o1["texte"], o2["texte"], o4["texte"]))
r6 = refus(RC.route, "mode", {"mode": "vacances", "retour": "2027-03-10"}, {"raccourci": az})
verifier("J6", r6 == (400, "champ") and node.hub.modes.actif() == "normal",
         "jeton : aucun champ « retour » possible (liste fermée de champs)", r6)

# ======================================================================================= 10. musique : nuit et alerte critique
s, node, q = nouveau(t=heure(2027, 3, 1, 20, 0), nuit=True)
node.state.set("affichage", dict(node.state.get("affichage"), nuit_plage="heures", nuit_debut="22:00", nuit_fin="07:00"))
MU = node.hub.musique
MU.agir({"action": "regler", "allumee": True, "volume": 70})
verifier("U1", MU.status()["auto"] == {"nuit_actif": False, "nuit_volume": 30, "pause_critique": True, "nuit_baisse": False,
                                       "volume_avant": None},
         "A63-14 : défauts : volume de nuit DÉSACTIVÉ (30 % une fois activé), pause sur alerte critique activée")
MU.agir({"action": "regler_auto", "nuit_actif": True})
ecrits = compter(s, node)
for _ in range(30):
    avancer(s, 2)
    MU.tick()
verifier("U2", ecrits == [] and MU.reglages()["volume"] == 70, "le jour : rien ne change, aucune écriture")
aller(s, heure(2027, 3, 1, 22, 0, 30))
MU._nuit_vue = None
MU.tick()
verifier("U3", MU.reglages()["volume"] == 30 and len(ecrits) == 1 and MU.status()["auto"]["volume_avant"] == 70,
         "la nuit venue : volume à 30 %, une écriture", (MU.reglages(), len(ecrits)))
for _ in range(60):
    avancer(s, 10)
    MU.tick()
verifier("U4", len(ecrits) == 1, "pendant la nuit : aucune autre écriture")
aller(s, heure(2027, 3, 2, 7, 0, 30))
MU._nuit_vue = None
MU.tick()
verifier("U5", MU.reglages()["volume"] == 70 and len(ecrits) == 2 and MU.status()["auto"]["nuit_baisse"] is False,
         "au matin : le volume d'avant revient (une écriture)")
aller(s, heure(2027, 3, 2, 22, 0, 30))
MU._nuit_vue = None
MU.tick()
MU.agir({"action": "regler", "volume": 45})
aller(s, heure(2027, 3, 3, 7, 0, 30))
MU._nuit_vue = None
MU.tick()
verifier("U6", MU.reglages()["volume"] == 45, "volume changé à la main pendant la nuit : gardé au matin", MU.reglages())
MU.agir({"action": "regler", "volume": 20})
aller(s, heure(2027, 3, 3, 22, 0, 30))
MU._nuit_vue = None
MU.tick()
aller(s, heure(2027, 3, 4, 7, 0, 30))
MU._nuit_vue = None
MU.tick()
verifier("U7", MU.reglages()["volume"] == 20, "volume déjà plus bas que le niveau de nuit : jamais monté")
s8, node8, q8 = nouveau(t=heure(2027, 3, 1, 20, 0))
MU8 = node8.hub.musique
MU8.agir({"action": "regler_auto", "nuit_actif": True})
MU8.agir({"action": "regler", "allumee": True, "volume": 70})
node8.hub.modes.changer("nuit")
MU8.agir({"action": "regler", "allumee": True})        # musique relancée à la main pendant le mode Nuit
MU8._nuit_vue = None
MU8.tick()
v_nuit = MU8.reglages()["volume"]
node8.hub.modes.changer("normal")
MU8._nuit_vue = None
MU8.tick()
verifier("U8", v_nuit == 30 and MU8.reglages()["volume"] == 70, "mode Nuit : même baisse, et retour à la sortie du mode",
         (v_nuit, MU8.reglages()))
verifier("U9", refus(MU.agir, {"action": "regler_auto", "nuit_volume": 3}) == (400, "nuit_volume")
         and refus(MU.agir, {"action": "regler_auto", "nuit_actif": "oui"}) == (400, "nuit_actif")
         and refus(MU.agir, {"action": "regler_auto"}) == (400, "champ")
         and refus(MU.agir, {"action": "regler_auto", "volume": 10}) == (400, "champ"), "réglages automatiques : validation")
MU.agir({"action": "regler_auto", "nuit_actif": False, "nuit_volume": 25})
verifier("U10", MU.status()["auto"]["nuit_actif"] is False and MU.status()["auto"]["nuit_volume"] == 25,
         "réglages automatiques : modifiables, désactivables")
s9, node9, q9 = nouveau()
MU9 = node9.hub.musique
MU9.agir({"action": "regler", "allumee": True})
node9.hub.alerte("app", "warn", "x")
a1 = MU9.reglages()["allumee"]
node9.hub.alerte("temperature", "crit", "Pi One chauffe : 82 °C")
verifier("P1", a1 is True and MU9.reglages()["allumee"] is False and MU9.status()["pause_alerte"] is not None,
         "alerte critique : la musique se met en pause (un avertissement, non)")
for _ in range(10):
    avancer(s9, 60)
    node9.hub.tick(node9.status())
verifier("P2", MU9.reglages()["allumee"] is False, "reprise manuelle seulement")
MU9.agir({"action": "regler", "allumee": True})
MU9.agir({"action": "regler_auto", "pause_critique": False})
node9.hub.alerte("temperature", "crit", "Pi One chauffe : 83 °C")
verifier("P3", MU9.reglages()["allumee"] is True and MU9.status()["pause_alerte"] is None,
         "réglage coupé : une alerte critique ne touche plus la musique")

# ======================================================================================= 11. lever de soleil
s, node, q = nouveau(t=heure(2027, 3, 1, 5, 0), nuit=True)
H = node.hub.horloge
verifier("L1", refus(H.agir, {"action": "reveil_regler", "heure": "07:00", "aube": 15}) == (400, "aube")
         and refus(H.agir, {"action": "reveil_regler", "heure": "07:00", "aube": True}) == (400, "aube"),
         "« aube » : 0, 10, 20 ou 30 seulement")
H.agir({"action": "reveil_regler", "heure": "07:00", "jours": [], "aube": 20})
node.hub.modes.changer("nuit")
ecrits = compter(s, node)
aller(s, heure(2027, 3, 1, 6, 39, 0))
H.tick()
verifier("L2", H.status()["aube"] is None, "21 minutes avant : pas encore")
aller(s, heure(2027, 3, 1, 6, 40, 1))
H.tick()
a = H.status()["aube"]
verifier("L3", a and a["fin"] == int(heure(2027, 3, 1, 7, 0)) and a["debut"] == a["fin"] - 1200 and H.aube_ecran()
         and ecrits == [], "20 minutes avant (mode Nuit) : lever de soleil, l'écran se rallume, aucune écriture", a)
for _ in range(10):
    avancer(s, 60)
    H.tick()
verifier("L4", H.status()["aube"] is not None and ecrits == [], "pendant : toujours en cours, aucune écriture")
H.agir({"action": "aube_arreter", "id": a["id"]})
H.tick()
verifier("L5", H.status()["aube"] is None and not H.aube_ecran(), "un appui l'arrête (et il ne reprend pas)")
aller(s, heure(2027, 3, 1, 7, 0, 2))
H.tick()
verifier("L6", (H.status()["sonnerie"] or {}).get("type") == "reveil", "puis la sonnerie habituelle, à l'heure")
H.agir({"action": "arreter"})
verifier("L7", refus(H.agir, {"action": "aube_arreter"}) == (409, "pas_d_aube"), "rien à arrêter : 409")
node.hub.modes.changer("normal")
H.agir({"action": "reveil_regler", "heure": "08:00", "jours": [], "aube": 10})
node.hub.modes.agir({"mode": "absent"})
aller(s, heure(2027, 3, 1, 7, 55))
H.tick()
verifier("L8", H.status()["aube"] is None, "mode Absent : pas de lever de soleil")

# ======================================================================================= 13. constats d'audit A63
# A63-01 : en Vacances, un jeton ne change AUCUN mode (route et « parler »), l'interface oui
s, node, q = nouveau(t=heure(2027, 3, 1, 9, 0))
RC = node.hub.raccourcis
az = Autorisation("a1b2c3d4", "iPhone", ["mode", "parler"])
node.hub.modes.agir({"mode": "vacances", "retour": "2027-03-05"})
essais = [refus(RC.route, "mode", {"mode": m}, {"raccourci": az}) for m in ("normal", "nuit", "travail", "cinema")]
o = [RC.route("parler", {"texte": t}, {"raccourci": az}) for t in ("bonne nuit", "fin du mode", "mode normal",
                                                                    "mode travail pendant 1 heure")]
verifier("A63-01", all(x == (403, "vacances_interface") for x in essais) and not any(x["ok"] for x in o)
         and all("se quitte depuis l'interface" in x["texte"] for x in o) and node.hub.modes.actif() == "vacances",
         "Vacances : un jeton ne change aucun mode (route : 403 ; « bonne nuit », « fin du mode »… : refusés)",
         (essais, [x["texte"] for x in o][:1]))
node.hub.modes.agir({"mode": "normal"})
verifier("A63-01b", node.hub.modes.actif() == "normal", "depuis l'interface, Vacances se quitte")

# A63-02 : le lever de soleil ne prive plus un réveil de son écran ; un réveil rallume toujours
s, node, q = nouveau(t=heure(2027, 3, 1, 5, 0))
node.state.set("affichage", dict(node.state.get("affichage"), nuit_actif=True, nuit_plage="heures",
                                 nuit_debut="22:00", nuit_fin="07:30"))
H = node.hub.horloge
for hh in ("06:30", "06:40", "06:50"):
    H.agir({"action": "reveil_regler", "heure": hh, "jours": [], "aube": 10})
res = []
aller(s, heure(2027, 3, 1, 6, 19, 0))
while s.t < heure(2027, 3, 1, 6, 55):
    avancer(s, 2)
    H.tick()
    if H.sonnerie is not None and (not res or res[-1][0] != H.sonnerie["id"]):
        res.append((H.sonnerie["id"], H.sonne()))
        H.agir({"action": "arreter"})
verifier("A63-02", len(res) == 3 and all(x[1] for x in res), "trois réveils avec lever de soleil, la nuit : "
         "chacun rallume l'écran (les aubes ne consomment plus les rallumages des réveils)", res)
s, node, q = nouveau(t=heure(2027, 3, 1, 5, 0))
node.state.set("affichage", dict(node.state.get("affichage"), nuit_actif=True, nuit_plage="heures",
                                 nuit_debut="22:00", nuit_fin="07:30"))
H = node.hub.horloge
for i in range(5):
    H.agir({"action": "minuteur", "duree_s": 60})
    avancer(s, 61)
    H.tick()
    H.agir({"action": "arreter"})
H.agir({"action": "reveil_regler", "heure": "05:10", "jours": []})
aller(s, heure(2027, 3, 1, 5, 10, 1))
H.tick()
verifier("A63-02b", H.sonne() and len(H._rallumages) == 4, "5 minuteurs la nuit (limite 4) puis un réveil : le réveil "
         "rallume quand même l'écran", len(H._rallumages))

# A63-04 : horloge un instant en avance : ni réveils ni rappels muets jusqu'à la fausse date
s, node, q = nouveau(t=heure(2027, 3, 1, 8, 0))
H = node.hub.horloge
H.agir({"action": "reveil_regler", "heure": "08:30", "jours": ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]})
q.agir({"action": "regler", "nom": "Plantes", "heure": "08:30", "icone": "plante", "frequence": "jour"})
aller(s, heure(2027, 9, 1, 8, 30, 5))          # horloge en avance de six mois…
H.tick()
tic(q)
H.agir({"action": "arreter"})
for c_ in q.status()["cartes"]:
    q.agir({"action": "fait", "id": c_["id"]})
s.t = heure(2027, 3, 1, 9, 0)                  # … puis corrigée
H.tick()
tic(q)
faits_h = node.state.get("horloge")["faits"]
faits_q = node.state.get("quotidien")["faits"]
aller(s, heure(2027, 3, 2, 8, 30, 3))
H.tick()
tic(q)
verifier("A63-04", (H.status()["sonnerie"] or {}).get("type") == "reveil" and cartes(q) == ["Plantes"]
         and all(v <= "2027-03-01 09:00" for v in list(faits_h.values()) + list(faits_q.values())),
         "« faits » dans le futur ramenés au présent : le lendemain, réveil et rappel repartent", (faits_h, faits_q))

# A63-05 : Travail laisse passer noeud, temperature, disque (warn)
s, node, q = nouveau(t=heure(2027, 3, 1, 9, 0))
node.state.set("notifications", dict(node.hub.notifs.reglages(), ntfy_actif=True))
pousses = []
vraie_pousser = node.hub.notifs.pousser
node.hub.notifs.pousser = lambda a, canaux=None: (pousses.append(a["type"]), vraie_pousser(a, canaux))[1]
node.hub.modes.agir({"mode": "travail", "duree": "2h"})
for t_ in ("noeud", "temperature", "disque", "app", "debit"):
    node.hub.alerte(t_, "warn", "x %s" % t_)
verifier("A63-05", pousses == ["noeud", "temperature", "disque"] and len(node.hub.modes.retenues) == 2,
         "Travail : « Pi ne répond plus », chaleur et disque passent en avertissement ; le reste attend", pousses)

# A63-07 : un rendez-vous saisi sur la tour ne part jamais vers un modèle
from ydz import agents as AG                                                      # noqa: E402
s, node, q = nouveau(t=heure(2027, 3, 1, 9, 0))
q.agir({"action": "regler", "nom": "Banque : prêt immobilier", "heure": "15:00", "icone": "rendez-vous",
        "frequence": "date", "date": "2027-03-01"})
txt = AG._cap_agenda(node.hub)
verifier("A63-07", "Banque" not in txt and txt == "Aucun calendrier relié.", "capacité « agenda » des agents : les "
         "rendez-vous locaux sont écartés", txt)

# A63-08 : volume de nuit : marqueur persisté, même valeur, couper en pleine nuit
s, node, q = nouveau(t=heure(2027, 3, 1, 20, 0), nuit=True)
node.state.set("affichage", dict(node.state.get("affichage"), nuit_plage="heures", nuit_debut="22:00", nuit_fin="07:00"))
MU = node.hub.musique
MU.agir({"action": "regler_auto", "nuit_actif": True})
MU.agir({"action": "regler", "allumee": True, "volume": 20})
aller(s, heure(2027, 3, 1, 22, 30))
MU._nuit_vue = None
MU.tick()
MU.agir({"action": "regler", "volume": 55})       # monté à la main la nuit (volume d'abord déjà bas)
_, node_b, _ = nouveau(s, nuit=True)              # redémarrage du démon (mise à jour de nuit)
node_b.state.set("affichage", dict(node_b.state.get("affichage"), nuit_plage="heures", nuit_debut="22:00",
                                   nuit_fin="07:00"))
MUb = node_b.hub.musique
MUb.tick()
v_redem = MUb.reglages()["volume"]
aller(s, heure(2027, 3, 2, 7, 0, 30))
MUb._nuit_vue = None
MUb.tick()
verifier("A63-08", v_redem == 55 and MUb.reglages()["volume"] == 55 and MUb.auto()["baisse"] is None,
         "redémarrage de nuit : un volume monté à la main n'est pas rabaissé", v_redem)
MUb.agir({"action": "regler", "volume": 70})
aller(s, heure(2027, 3, 2, 22, 30))
MUb._nuit_vue = None
MUb.tick()
MUb.agir({"action": "regler", "volume": 30})       # la même valeur que la baisse
MUb.agir({"action": "regler_auto", "nuit_actif": False})   # coupé en pleine nuit
MUb._nuit_vue = None
MUb.tick()
v_coupe = MUb.reglages()["volume"]
aller(s, heure(2027, 3, 3, 7, 0, 30))
MUb._nuit_vue = None
MUb.tick()
verifier("A63-08b", v_coupe == 30 and MUb.reglages()["volume"] == 70, "re-régler la même valeur ne compte pas ; couper le "
         "réglage en pleine nuit ne remonte rien avant le matin, puis le volume revient", (v_coupe, MUb.reglages()))

# A63-09 : pause sur alerte critique : seulement le matériel de la tour, coché
s, node, q = nouveau()
MU = node.hub.musique
MU.agir({"action": "regler", "allumee": True})
node.hub.alerte("pin", "crit", "x")
node.hub.alerte("raccourci", "crit", "x")
a_ = MU.reglages()["allumee"]
node.state.set("notifications", dict(node.hub.notifs.reglages(), types=dict(node.hub.notifs.reglages()["types"],
                                                                              temperature=False)))
node.hub.alerte("temperature", "crit", "x")
b_ = MU.reglages()["allumee"]
node.hub.alerte("tour", "crit", "x")
verifier("A63-09", a_ and b_ and MU.reglages()["allumee"] is False, "pin et raccourci critiques : pas de pause ; "
         "température décochée : pas de pause ; tour en alerte : pause", (a_, b_))

# A63-11 : rappels de la même minute : une notification groupée ; refus du budget : journal, une ligne par heure
s, node, q = nouveau(t=heure(2027, 3, 1, 7, 0))
node.state.set("notifications", dict(node.hub.notifs.reglages(), ntfy_actif=True))
envois = []
vraie_pousser = node.hub.notifs.pousser
node.hub.notifs.pousser = lambda a, canaux=None: (envois.append(a.get("texte_envoi")), vraie_pousser(a, canaux))[1]
for n_ in ("Poubelle jaune", "Arroser <b>", "Courses"):
    q.agir({"action": "regler", "nom": n_, "heure": "08:00", "icone": "autre", "frequence": "jour", "notifier": True})
aller(s, heure(2027, 3, 1, 8, 0, 3))
tic(q)
verifier("A63-11", len(envois) == 1 and envois[0].startswith("3 rappels : ") and "Poubelle jaune" in envois[0]
         and "<" not in envois[0], "trois rappels à la même minute : une seule notification groupée", envois)
journal = []
vraie_auto = node.hub.activite.auto
node.hub.activite.auto = lambda texte, **k: (journal.append(texte), vraie_auto(texte, **k))[1]
vrai_autoriser = node.hub.notifs.limiteur.autoriser
node.hub.notifs.limiteur.autoriser = lambda cle, t, budget="warn": False if budget == "rappel" \
    else vrai_autoriser(cle, t, budget)              # budget « rappel » épuisé
for k_ in range(3):
    avancer(s, 600)                                  # trois échéances dans la même heure (rappels toutes les 10 min ?)
    q.agir({"action": "regler", "nom": "R%d" % k_, "heure": time.strftime("%H:%M", time.localtime(s.t + 60)),
            "icone": "autre", "frequence": "jour", "notifier": True})
    avancer(s, 61)
    tic(q)
refus_l = [t for t in journal if "refusées" in t]
verifier("A63-11b", len(refus_l) == 1 and refus_l[0].endswith(": 1") and q._refus == 2,
         "budget épuisé : une ligne au journal par heure au plus (le compte des suivants attend la ligne suivante)",
         (refus_l, q._refus))
avancer(s, 3600)
q.agir({"action": "regler", "nom": "R9", "heure": time.strftime("%H:%M", time.localtime(s.t + 60)), "icone": "autre",
        "frequence": "jour", "notifier": True})
avancer(s, 61)
tic(q)
refus_l = [t for t in journal if "refusées" in t]
verifier("A63-11c", len(refus_l) == 2 and refus_l[1].endswith(": 3"), "une heure après : la ligne suivante dit 3", refus_l)

# A63-12 : débit sur regler et regler_auto
s, node, q = nouveau()
MU = node.hub.musique
for i in range(60):
    MU.agir({"action": "regler_auto", "nuit_volume": 30 + (i % 2) * 5}, client="1.2.3.4")
verifier("A63-12", refus(MU.agir, {"action": "regler_auto", "nuit_volume": 40}, client="1.2.3.4") == (429, "trop_vite")
         and refus(MU.agir, {"action": "regler", "volume": 40}, client="1.2.3.4") == (429, "trop_vite")
         and refus(MU.agir, {"action": "regler", "volume": 40}, client="5.6.7.8") is None,
         "musique : 60 réglages par minute et par client, 429 au-delà")

# A63-14 : Vacances renforce aussi raccourci, disque, noeud
s, node, q = nouveau()
node.hub.modes.agir({"mode": "vacances", "retour": "2027-03-05"})
M = node.hub.modes
verifier("A63-14", [M.renforcer(t_, "warn") for t_ in ("raccourci", "disque", "noeud")] == ["crit"] * 3
         and M.renforcer("noeud", "ok") == "ok", "Vacances : raccourci, disque et nœud renforcés (« ok » jamais)")

# ======================================================================================= 12. HTTP : niveaux d'accès, visiteurs
def port_libre():
    so = socket.socket()
    so.bind(("127.0.0.1", 0))
    p = so.getsockname()[1]
    so.close()
    return p


PORT = port_libre()
B = "http://127.0.0.1:%d" % PORT
s7 = SimSystem("forge", BASE)
node7 = Node(s7, config.Config(*config.parse_conf(CONF)), BASE)
node7.local.open = False
srv = serve(node7, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
ECRAN = {"X-YDZ-Local": s7.files[authmod.LocalToken.KIOSK_FILE].strip()}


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
    c0, _ = http("GET", "/api/quotidien")
    c0b, _ = http("POST", "/api/quotidien", {"action": "regler", "nom": "Avant code", "heure": "08:00", "frequence": "jour"})
    http("POST", "/api/auth/pin", {"pin": "482915"}, ECRAN)
    c1, r1 = http("GET", "/api/quotidien")
    c2, _ = http("POST", "/api/quotidien", {"action": "regler", "nom": "Intrus", "heure": "08:00", "frequence": "jour"})
    c3, _ = http("POST", "/api/mode", {"mode": "travail", "duree": "1h"})
    c4, _ = http("POST", "/api/musique", {"action": "regler_auto", "nuit_actif": False})
    c5, _ = http("POST", "/api/horloge", {"action": "aube_arreter"})
    verifier("X1", c1 == 401 and c2 == 401 and c3 == 401 and c4 == 401 and c5 == 401 and "rappels" not in r1
             and not any(x["nom"] == "Intrus" for x in node7.hub.quotidien.status()["rappels"]),
             "code PIN choisi, sans session : lecture et actions refusées (401)", (c0, c0b, c1, c2, c3, c4, c5))
    c6, r6 = http("POST", "/api/quotidien", {"action": "regler", "nom": "Secret de Justin", "heure": "07:15",
                                              "icone": "poubelle", "frequence": "jour"}, ECRAN)
    c7, r7 = http("GET", "/api/quotidien", entetes=ECRAN)
    c8, r8 = http("POST", "/api/mode", {"mode": "vacances", "retour": "2099-01-01"}, ECRAN)
    verifier("X2", c6 == 200 and c7 == 200 and any(x["nom"] == "Secret de Justin" for x in r7["rappels"]) and c8 == 400,
             "écran de la tour : rappels permis sans code (niveau « action ») ; Vacances validé", (c6, c7, c8))
    c9, _ = http("POST", "/api/quotidien", {"action": "regler", "nom": "x", "heure": "08:00", "frequence": "jour"},
                 dict(ECRAN, Origin="http://piege.example"))
    verifier("X3", c9 == 403, "autre origine : 403", c9)
    journal = [x.get("texte") for x in node7.hub.activite.liste(40, "tout")]
    verifier("X4", "Rappel ajouté" in journal and not any("Secret" in (t or "") for t in journal),
             "journal : « Rappel ajouté », jamais le nom", journal[:3])
    pub = json.dumps(visiteur.etat_public(node7.hub), ensure_ascii=False)
    verifier("X5", "Secret" not in pub and "quotidien" not in pub and "rappel" not in pub.lower()
             and "07:15" not in pub, "espace visiteurs : rien des rappels")
    snap = node7.hub.snapshot(node7.status())
    verifier("X6", isinstance(snap.get("quotidien"), dict) and "rappel_son" in snap["horloge"]
             and "auto" in snap["musique"], "/api/etat : blocs « quotidien », horloge.rappel_son, musique.auto")
finally:
    srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

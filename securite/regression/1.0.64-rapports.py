#!/usr/bin/env python3
"""Régression 1.0.64 — rapports et historique : rapport de la semaine, 13 mois, journal des alertes.

    python3 securite/regression/1.0.64-rapports.py [dossier src]

Le démon simulé EN MÉMOIRE (horloge fausse : s.now = lambda: s.t, horloge monotone fausse aussi ; serveur HTTP sur un port
libre de 127.0.0.1, jamais ydzd --sim). Vérifie :
  * rapport de la semaine : bascule du lundi (archive, données 4G de la semaine), annonce le lundi à 08:00 (une fois, pas
    à 07:59, pas après un redémarrage), aperçu du lundi, semaine ISO au changement d'année (W53 -> W01), horloge qui
    recule (archive rouverte, rien de perdu) ou saute (2031, 2000 : pas de semaine fantôme, jamais d'écrasement),
    8 semaines gardées, écritures (au plus une par jour), rappels affichés / faits / manqués, état abîmé ;
  * 13 mois : migration depuis un état 1.0.63 à 12 mois (rien de perdu, le 13e s'ajoute), /api/rapport montre toujours
    12 mois, « an_dernier » présent seulement si le mois est gardé (jamais de zéro inventé) ;
  * journal des alertes : bornes (500, 90 jours), rotation atomique, écritures groupées (au plus une par minute),
    filtres (type, gravité, période, texte), pagination bornée, recherche sans expression régulière, texte hostile
    nettoyé, « texte_envoi » jamais gardé, alertes retenues par le mode Cinéma à leur vraie heure, fichier illisible
    ou hostile au démarrage (reconstruit, le démon ne tombe pas), écriture à l'arrêt ;
  * corrections de l'audit, un cas par constat (A64-01 à A64-12 ; A64-08 est dans 1.0.64-rapports.cjs) ; A64-02, A64-03,
    A64-10 et A64-11 sur de VRAIS fichiers (TMPDIR) : le faux système garde tout en mémoire et ne voit pas ces pannes ;
  * niveaux d'accès : rien sans session, rien pour les visiteurs, jeton de raccourci refusé, écran de la tour permis.
"""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import tracemalloc
import urllib.error
import urllib.request

os.environ["TZ"] = "Europe/Paris"
time.tzset()

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1064-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import journal_alertes as JA    # noqa: E402
from ydz import rapport as RA            # noqa: E402
from ydz import sauvegarde as SV         # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.notifs import Limiteur, TYPES   # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import System            # noqa: E402

visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
echecs = []
CONF = "noeuds=forge\nrole=forge\n"
BOOT = "/proc/sys/kernel/random/boot_id"
BOOT1 = "11111111-2222-4333-8444-555555555555"
FJ = JA.FICHIER


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""),
          flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h, mi, s=0):
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


def nouveau(s=None, t=None):
    """Un démon simulé. Avec `s` : le MÊME système (fichiers gardés) — c'est un redémarrage du démon."""
    if s is None:
        s = SimSystem("forge", BASE)
        s.t = heure(2027, 3, 10, 12, 0) if t is None else t          # mercredi 10 mars 2027
        s.m = 1000.0
        s.now = lambda: s.t
        s.monotonic = lambda: s.m
    s.files[BOOT] = BOOT1 + "\n"
    node = Node(s, config.Config(*config.parse_conf(CONF)), BASE)
    node.local.open = False
    node.hub.notifs.reglages()
    alertes = []
    node.hub.relais.append(alertes.append)
    return s, node, alertes


def avancer(s, sec):
    s.t += sec
    s.m += sec


def aller(s, t):
    s.m += max(0, t - s.t) + 1
    s.t = t


def ecritures_etat(s, node):
    ecrits = []
    vraie = s.write
    s.write = lambda path, *a, **k: (ecrits.append(path), vraie(path, *a, **k))[1] if path == node.state.path \
        else vraie(path, *a, **k)
    return ecrits


def espion_journal(s):
    """Compte les accès disque au fichier du journal des alertes (ajouts et réécritures)."""
    acces = []
    va, vw = s.append, s.write
    s.append = lambda path, *a, **k: (acces.append(("append", path)) if path == FJ else None, va(path, *a, **k))[1]
    s.write = lambda path, *a, **k: (acces.append(("write", path)) if path == FJ else None, vw(path, *a, **k))[1]
    return acces


try:
    # =========================================================================================== 1. semaine
    s, node, al = nouveau()
    rp = node.hub.rapport
    verifier("W0", rp.d["semaine"]["semaine"] == "2027-W10" and RA.semaine_de(heure(2027, 3, 15, 0, 0, 1)) == "2027-W11",
             "semaine ISO de la tour (mercredi 10 mars 2027 : W10 ; lundi 15 : W11)", rp.d["semaine"]["semaine"])
    node.hub.alerte("app", "warn", "x")
    node.hub.alerte("temperature", "crit", "y")
    rp.compter("sauvegardes_ok", 3)
    d = node.hub.donnees
    for j, v in (("2027-03-08", [10 ** 9, 0]), ("2027-03-10", [2 * 10 ** 9, 5 * 10 ** 8]), ("2027-03-15", [7 * 10 ** 9, 0]),
                 ("2027-03-07", [9 * 10 ** 9, 0])):
        d.c["jours"][j] = v
    aller(s, heure(2027, 3, 15, 0, 0, 30))
    rp.tick([])
    st = rp.status_semaine()
    w = st["semaines"][0] if st["semaines"] else {}
    verifier("W1", w.get("semaine") == "2027-W10" and w["lundi"] == "2027-03-08" and w["dimanche"] == "2027-03-14"
             and w["alertes"] == {"crit": 1, "warn": 1, "info": 0} and w["sauvegardes"]["reussies"] == 3
             and w["donnees"] == {"octets": 35 * 10 ** 8} and w["jusqu_ici"] is False
             and st["courante"]["semaine"] == "2027-W11" and st["courante"]["alertes"]["crit"] == 0,
             "lundi 00:00 : la semaine W10 est rangée (alertes, sauvegardes, données 4G du lundi au dimanche seulement), W11 repart de zéro",
             json.dumps({k: w.get(k) for k in ("semaine", "donnees", "alertes")}))
    aller(s, heure(2027, 3, 15, 7, 59))
    rp.tick([])
    avant = [a for a in al if a["type"] == "rapport_semaine"]
    pret_avant = rp.resume_semaine()["pret"]
    aller(s, heure(2027, 3, 15, 8, 0))
    rp.tick([])
    for _ in range(30):
        avancer(s, 60)
        rp.tick([])
    apres = [a for a in al if a["type"] == "rapport_semaine"]
    res = rp.resume_semaine()
    node.hub.arreter()
    s, node, al = nouveau(s)
    for _ in range(60):
        avancer(s, 60)
        node.hub.rapport.tick([])
    encore = [a for a in al if a["type"] == "rapport_semaine"]
    verifier("W2", avant == [] and not pret_avant and len(apres) == 1 and apres[0]["niveau"] == "info"
             and apres[0]["texte"] == "Le rapport de la semaine est prêt" and encore == []
             and res["pret"] is True and res["apercu"]["semaine"] == "2027-W10" and res["avant"] is None,
             "lundi 08:00 : « Le rapport de la semaine est prêt » une fois (pas à 07:59, pas après un redémarrage) ; aperçu sans semaine d'avant inventée",
             [a["texte"] for a in apres])
    aller(s, heure(2027, 3, 16, 9, 0))
    r16 = node.hub.rapport.resume_semaine()
    snap = node.hub.snapshot(node.status())
    verifier("W3", r16 == {"pret": False, "semaine": "2027-W10"} and isinstance(snap.get("rapport_semaine"), dict)
             and ("rapport_semaine", "Rapport de la semaine") == next((t[0], t[1]) for t in TYPES if t[0] == "rapport_semaine")
             and next(t[3] for t in TYPES if t[0] == "rapport_semaine") is next(t[3] for t in TYPES if t[0] == "rapport") is True
             and Limiteur.budget({"type": "rapport_semaine", "niveau": "info"}) == "rapport",
             "le mardi : plus d'aperçu ; bloc « rapport_semaine » dans /api/etat ; type réglable, coché comme celui du mois, budget du mois",
             r16)

    # changement d'année : 2026-W53 -> 2027-W01
    s, node, al = nouveau(t=heure(2026, 12, 31, 12, 0))
    rp = node.hub.rapport
    rp.compter("missions", 2)
    aller(s, heure(2027, 1, 2, 12, 0))
    rp.tick([])
    meme = rp.d["semaine"]["semaine"]
    aller(s, heure(2027, 1, 4, 0, 1))
    rp.tick([])
    st = rp.status_semaine()
    verifier("W4", RA.semaine_de(heure(2027, 1, 1, 12, 0)) == "2026-W53" and meme == "2026-W53"
             and [x["semaine"] for x in st["semaines"]] == ["2026-W53"] and st["semaines"][0]["lundi"] == "2026-12-28"
             and st["semaines"][0]["dimanche"] == "2027-01-03" and st["semaines"][0]["missions"] == 2
             and st["courante"]["semaine"] == "2027-W01" and not RA.semaine_valide("2027-W53") and RA.semaine_valide("2026-W53"),
             "changement d'année : le 2 janvier 2027 est encore en 2026-W53 (du 28 décembre au 3 janvier), puis 2027-W01 ; W53 refusée en 2027",
             [x["semaine"] for x in st["semaines"]])

    # horloge qui recule : la semaine archivée est rouverte, rien n'est perdu ni compté deux fois
    s, node, al = nouveau(t=heure(2027, 3, 10, 12, 0))
    rp = node.hub.rapport
    rp.compter("sauvegardes_ok", 7)
    aller(s, heure(2027, 3, 16, 8, 0))
    rp.tick([])
    rp.compter("sauvegardes_ok", 3)
    s.t = heure(2027, 3, 12, 23, 0)                       # recule dans W10 (archivée)
    rp.tick([])
    rp.compter("sauvegardes_ok", 1)
    s.t = heure(2027, 3, 16, 9, 0)
    rp.tick([])
    w10 = rp.d["semaines"].get("2027-W10", {}).get("sauvegardes_ok")
    s.t = heure(2031, 5, 5, 12, 0)                        # saut dans le futur
    rp.tick([])
    rp.compter("missions", 1)
    s.t = heure(2027, 3, 16, 10, 0)
    rp.tick([])
    s.t = heure(2000, 1, 3, 0, 5)                         # horloge pas réglée
    rp.tick([])
    rp.compter("missions", 1)
    s.t = heure(2027, 3, 17, 10, 0)
    rp.tick([])
    archives = sorted(rp.d["semaines"])
    verifier("W5", w10 == 11 and archives == ["2027-W10"] and rp.d["semaine"]["semaine"] == "2027-W11"
             and rp.d["semaine"]["missions"] == 2 and rp.d["semaine"]["sauvegardes_ok"] == 0,
             "horloge qui recule (W10 rouverte : 7+3+1) puis saute en 2031 et en 2000 : pas de semaine fantôme, rien d'écrasé, compteurs reportés",
             (w10, archives, rp.d["semaine"]["semaine"], rp.d["semaine"]["missions"]))
    # saut de plusieurs semaines en avant : seule la semaine courante est rangée (pas de semaines vides inventées)
    aller(s, heure(2027, 4, 7, 10, 0))
    rp.tick([])
    verifier("W6", sorted(rp.d["semaines"]) == ["2027-W10", "2027-W11"] and rp.d["semaine"]["semaine"] == "2027-W14",
             "saut de 3 semaines : W12 et W13 n'existent pas (aucun zéro inventé)", sorted(rp.d["semaines"]))
    for _ in range(12):
        avancer(s, 7 * 86400)
        rp.tick([])
    st = rp.status_semaine()
    verifier("W7", len(st["semaines"]) == 8 and len(rp.d["semaines"]) == 8 and st["semaines"][0]["semaine"] > st["semaines"][-1]["semaine"]
             and st["garde_semaines"] == 8,
             "8 semaines gardées, de la plus récente à la plus ancienne", [x["semaine"] for x in st["semaines"]][:3])

    # écritures : au plus une par jour, même avec la bascule du lundi
    s, node, al = nouveau(t=heure(2027, 3, 13, 12, 0))   # samedi
    rp = node.hub.rapport
    ecrits = ecritures_etat(s, node)
    for _ in range(4 * 1440):                             # 4 jours, un relevé par minute (bascule du lundi comprise)
        avancer(s, 60)
        rp.tick([{"nom": "forge", "en_ligne": True, "temp": 50.0, "apps": []}])
    jours = rp.ecritures
    verifier("W8", jours == 6 and len(ecrits) == 6 and "2027-W10" in rp.d["semaines"]
             and rp.d["semaines"]["2027-W10"]["temp_max"] == 50.0,
             "4 × 24 h (samedi midi -> mercredi midi, bascule du lundi) : 5 jours calendaires, 5 écritures de l'état, une par jour, "
             "plus une pour l'annonce du lundi (A64-01)", (jours, len(ecrits)))

    # rappels : affichés, faits, manqués
    s, node, al = nouveau(t=heure(2027, 3, 10, 6, 0))
    q = node.hub.quotidien
    r = q.agir({"action": "regler", "nom": "Plantes", "heure": "08:00", "icone": "plante", "frequence": "jour"})["rappels"][0]
    aller(s, heure(2027, 3, 10, 8, 0, 5))
    q._minute = None
    q.tick()
    q.agir({"action": "fait", "id": r["id"]})
    aller(s, heure(2027, 3, 11, 8, 0, 5))                 # jeudi : carte non faite...
    q._minute = None
    q.tick()
    aller(s, heure(2027, 3, 12, 8, 0, 5))                 # ...remplacée le vendredi : manquée
    q._minute = None
    q.tick()
    aller(s, heure(2027, 3, 14, 9, 0))                    # dimanche 09:00 : la carte de vendredi est remplacée : manquée
    q._minute = None
    q.tick()
    c = node.hub.rapport.status_semaine()["courante"]["rappels"]
    verifier("W9", c == {"affiches": 4, "faits": 1, "manques": 2},
             "rappels : 4 cartes affichées, 1 « Fait », 2 manqués (cartes remplacées sans « Fait »)", c)

    # état abîmé (semaines)
    node.state.set("rapport", {"semaine": {"semaine": "2027-W53", "vu_s": "x"}, "semaines": {
        "2027-W09": {"vu_s": -1, "rappels_faits": True, "temp_max": 1e9, "donnees_o": "9"}, "2027-W54": {}, "<b>": {},
        "2026-W53": {"rappels_manques": 2, "debut": 1}, "2027-W08": "x"}, "annonce_semaine": "2027-W99"})
    s, node, al = nouveau(s)
    st = node.hub.rapport.status_semaine()
    ws = {x["semaine"]: x for x in st["semaines"]}
    verifier("W10", sorted(ws) == ["2026-W53", "2027-W09"] and ws["2027-W09"]["rappels"]["faits"] == 0
             and ws["2027-W09"]["temp_max"] is None and ws["2027-W09"]["donnees"]["octets"] is None
             and ws["2026-W53"]["rappels"]["manques"] == 2 and node.hub.rapport.d["annonce_semaine"] is None,
             "état abîmé : clés de semaine impossibles oubliées, chaque nombre revérifié, rien ne casse", sorted(ws))

    # =========================================================================================== 2. 13 mois
    s, node, al = nouveau(t=heure(2027, 3, 20, 12, 0))
    ancien = {"v": 1, "courant": dict(RA.nouveau_mois("2027-03", int(RA.debut_mois("2027-03"))), missions=5), "mois": {},
              "apps": {}, "boot": BOOT1, "version": config.version(), "annonce": "2027-03", "jour_ecrit": "2027-03-19"}
    for i in range(12):                                   # 2026-03 .. 2027-02 : l'état d'un 1.0.63 (12 mois)
        a_, m_ = (2026, 3 + i) if 3 + i <= 12 else (2027, i - 9)
        cle = "%04d-%02d" % (a_, m_)
        ancien["mois"][cle] = dict(RA.nouveau_mois(cle, int(RA.debut_mois(cle))), missions=100 + i, donnees_o=10 ** 9,
                                   forfait_go=50)
    node.state.set("rapport", ancien)
    s, node, al = nouveau(s)
    rp = node.hub.rapport
    st = rp.status()
    m1 = (len(rp.d["mois"]), len(st["mois"]), st["courant"]["an_dernier"]["mois"] if st["courant"]["an_dernier"] else None,
          st["courant"]["an_dernier"]["missions"] if st["courant"]["an_dernier"] else None)
    aller(s, heure(2027, 4, 2, 12, 0))
    rp.tick([])
    st = rp.status()
    gardes = sorted(rp.d["mois"])
    m2 = (len(gardes), gardes[0], gardes[-1], len(st["mois"]), st["mois"][0]["mois"], (st["mois"][0]["an_dernier"] or {}).get("mois"),
          (st["courant"]["an_dernier"] or {}).get("mois"), st["mois"][-1]["an_dernier"], st["mois"][0]["missions"])
    verifier("M1", m1 == (12, 12, "2026-03", 100) and m2 == (13, "2026-03", "2027-03", 12, "2027-03", "2026-03", "2026-04", None, 5),
             "migration depuis 1.0.63 (12 mois) : rien de perdu ; au mois suivant 13 mois gardés, 12 montrés ; "
             "mars 2027 comparé à mars 2026 (le 13e), avril à avril 2026 ; le plus vieux affiché n'a pas de comparaison",
             (m1, m2))
    aller(s, heure(2027, 5, 2, 12, 0))
    rp.tick([])
    rp.sauver(force=True)
    etat = node.state.get("rapport")
    verifier("M2", sorted(rp.d["mois"])[0] == "2026-04" and len(rp.d["mois"]) == 13 and etat["v"] == 2 and len(etat["mois"]) == 13,
             "un mois de plus : toujours 13 gardés (le plus vieux part), état v2 écrit", sorted(rp.d["mois"])[0])
    s, node, al = nouveau(t=heure(2027, 3, 20, 12, 0))
    rp = node.hub.rapport
    aller(s, heure(2027, 4, 2, 12, 0))
    rp.tick([])
    st = rp.status()
    tous = [st["courant"]] + st["mois"]
    verifier("M3", all(x["an_dernier"] is None for x in tous) and len(st["mois"]) == 1,
             "démon neuf : aucun mois de l'an dernier gardé -> « an_dernier » vide (jamais un zéro trompeur)",
             [x["an_dernier"] for x in tous])

    # =========================================================================================== 3. journal des alertes
    s, node, al = nouveau()
    ja = node.hub.journal_alertes
    acces = espion_journal(s)
    for i in range(10):
        node.hub.alerte("temperature", "warn", "Pi One chauffe : %d °C" % (75 + i))
    n0 = len(acces)
    for _ in range(25):                                   # 50 s de boucle : rien sur le disque
        avancer(s, 2)
        node.hub.tick(node.status())
    n1 = len(acces)
    for _ in range(10):
        avancer(s, 2)
        node.hub.tick(node.status())
    n2 = len(acces)
    lignes = (s.files.get(FJ) or "").splitlines()
    verifier("J1", n0 == 0 and n1 == 0 and n2 == 1 and acces[0][0] == "append" and len(lignes) == 10,
             "écritures groupées : 10 alertes, rien sur le disque pendant une minute, puis UN ajout de 10 lignes", (n0, n1, n2, len(lignes)))
    node.hub.alerte("rappel", "info", "Rappel", ui=False, texte_envoi="Rappel : Secret médical de Justin")
    node.hub.alerte("app", "warn", "Bidon\x1b[31m‮​https://piege.example/x?jeton=abcdefghijklmnopqrstuvwxyz123456\nligne 2 <script>alert(1)</script>")
    node.hub.alerte("test", "ok", "test")
    l = ja.liste({"periode": "jour"})["entrees"]
    t_ = [e["texte"] for e in l]
    verifier("J2", "Rappel" in t_ and not any("Secret" in x for x in t_) and not any(x == "test" for x in t_)
             and any(x.startswith("Bidon") for x in t_)
             and all(not any(ord(c) < 32 or c in "‮​\x1b" for c in x) for x in t_)
             and not any("piege.example" in x or "abcdefghijklmnop" in x for x in t_),
             "texte hostile nettoyé (contrôles, invisibles, adresse, jeton, retour à la ligne), « texte_envoi » jamais gardé, test ignoré",
             [x for x in t_ if x.startswith("Bidon")])
    # bornes et rotation
    for i in range(1300):
        avancer(s, 1)
        node.hub.alerte("nouvel_appareil" if i % 2 else "disque", "warn" if i % 3 else "crit", "Alerte %d" % i)
        if i % 100 == 0:
            avancer(s, 61)
            ja.tick()
    avancer(s, 61)
    ja.tick()
    lignes = (s.files.get(FJ) or "").splitlines()
    ecr = [a for a in acces if a[0] == "write"]
    verifier("J3", len(ja.lignes) == 500 and len(lignes) <= JA.GARDER + JA.MARGE and len(ecr) >= 1
             and json.loads(lignes[-1])["texte"] == "Alerte 1299" and not any(k.startswith(FJ + ".") for k in s.files),
             "bornes : 500 entrées en mémoire, fichier tourné (réécriture atomique) sous 1000 lignes, dernière alerte gardée",
             (len(ja.lignes), len(lignes), len(ecr)))
    # filtres, pagination, recherche
    li = ja.liste
    tot = li({"periode": "tout"})["total"]
    crit = li({"gravite": "crit", "periode": "tout"})
    typ = li({"type": "disque", "periode": "tout", "limite": "1000"})
    pg = li({"periode": "tout", "limite": "20", "decalage": "40"})
    bornes = li({"limite": "-3", "decalage": "999999", "type": "<script>", "gravite": "x", "periode": "1y"})
    rx = li({"q": "Alerte 12.*", "periode": "tout"})["total"]
    rech = li({"q": "ALERTE 1299", "periode": "tout"})["entrees"]
    acc = li({"q": "chauffe", "periode": "tout"})["total"]
    verifier("J4", tot == 500 and crit["total"] > 0 and all(e["niveau"] == "crit" for e in crit["entrees"])
             and all(e["type"] == "disque" for e in typ["entrees"]) and typ["limite"] == 100
             and len(pg["entrees"]) == 20 and pg["decalage"] == 40
             and bornes["limite"] == 25 and bornes["decalage"] == 500 and bornes["filtres"] == {"type": "tout", "gravite": "tout", "periode": "30j", "q": ""}
             and rx == 0 and [e["texte"] for e in rech] == ["Alerte 1299"],
             "filtres (gravité, type, pagination), bornes (limite 100, décalage, valeurs hors liste -> défaut), "
             "recherche en sous-chaîne (pas d'expression régulière), sans majuscules",
             (tot, crit["total"], typ["total"], typ["limite"], len(pg["entrees"]), bornes["limite"], bornes["decalage"], bornes["filtres"], rx, [e["texte"] for e in rech]))
    plus = li({"decalage": "500", "periode": "tout", "limite": "100"})
    verifier("J5", plus["decalage"] == 500 and plus["entrees"] == [] and len(li({"q": "x" * 5000, "periode": "tout"})["filtres"]["q"]) == 60,
             "décalage au plus 500, recherche coupée à 60 caractères")
    # période, info regroupe ok, 90 jours
    s, node, al = nouveau(t=heure(2027, 3, 10, 12, 0))
    ja = node.hub.journal_alertes
    for jours_, niv, tx in ((0, "ok", "Retour"), (3, "info", "Il y a 3 jours"), (20, "warn", "Il y a 20 jours"),
                            (60, "warn", "Il y a 60 jours"), (95, "crit", "Il y a 95 jours")):
        ja.relayer({"type": "noeud", "niveau": niv, "texte": tx, "heure": int(s.t) - jours_ * 86400 - 60})
    p_ = {k: ja.liste({"periode": k})["total"] for k in ("jour", "7j", "30j", "tout")}
    inf = [e["texte"] for e in ja.liste({"gravite": "info", "periode": "tout"})["entrees"]]
    verifier("J6", p_ == {"jour": 1, "7j": 2, "30j": 3, "tout": 4} and inf == ["Retour", "Il y a 3 jours"],
             "périodes (aujourd'hui, 7 jours, 30 jours, tout = 90 jours) ; « info » regroupe info et retour à la normale", (p_, inf))
    # 90 jours : relecture et ménage quotidien
    avancer(s, 61)
    ja.tick()
    s.t += 40 * 86400
    s.m += 86401
    ja.tick()
    avancer(s, 61)
    ja.tick()
    reste = [json.loads(x)["texte"] for x in (s.files.get(FJ) or "").splitlines()]
    verifier("J7", "Il y a 60 jours" not in reste and "Il y a 95 jours" not in reste and "Retour" in reste,
             "90 jours : le ménage quotidien réécrit le fichier sans les vieilles alertes", reste)
    # mode Cinéma : vraie heure, marquée
    s, node, al = nouveau(t=heure(2027, 3, 10, 21, 0))
    node.hub.notifs.regler({"ntfy_actif": True})
    node.hub.modes.changer("cinema", duree="2h")
    t0 = int(s.t)
    node.hub.alerte("app", "warn", "Jellyfin s'est arrêtée")
    node.hub.alerte("temperature", "crit", "Pi One chauffe : 82 °C")
    avancer(s, 3 * 3600)
    node.hub.modes.tick()
    e_ = {e["texte"]: e for e in node.hub.journal_alertes.liste({"periode": "7j"})["entrees"]}
    a1, a2 = e_.get("Jellyfin s'est arrêtée", {}), e_.get("Pi One chauffe : 82 °C", {})
    verifier("J8", a1.get("mode") == "cinema" and a1.get("t") == t0 and "mode" not in a2 and a2.get("t") == t0
             and node.hub.journal_alertes.liste({"periode": "7j", "q": "jellyfin"})["total"] == 1,
             "mode Cinéma : l'alerte retenue figure à sa vraie heure, marquée « mise en attente » ; la critique passe, sans marque ; pas de doublon à la libération",
             (a1, a2.get("mode")))
    # écriture à l'arrêt
    s, node, al = nouveau()
    node.hub.alerte("disque", "warn", "Avant l'arrêt")
    vide_avant = not (s.files.get(FJ) or "")
    node.hub.arreter()
    verifier("J9", vide_avant and "Avant l'arrêt" in (s.files.get(FJ) or ""), "arrêt propre du démon : l'alerte en attente est écrite")
    s2, node2, _ = nouveau(s)
    verifier("J10", [e["texte"] for e in node2.hub.journal_alertes.liste({})["entrees"]] == ["Avant l'arrêt"],
             "relu au démarrage suivant")
    # fichier hostile au démarrage
    t_now = int(s.t)
    hostiles = [
        b"\x00\xff\xfe binaire \x89PNG".decode("latin1"),
        "{" * 50000,
        "\n".join([json.dumps({"t": t_now, "type": "noeud", "niveau": "warn", "texte": "Valide"}),
                   json.dumps({"t": "x", "type": "noeud", "niveau": "warn", "texte": "t faux"}),
                   json.dumps({"t": t_now, "type": ["a"], "niveau": "warn", "texte": "type faux"}),
                   json.dumps({"t": t_now, "type": "noeud", "niveau": "<b>", "texte": "niveau faux"}),
                   json.dumps({"t": t_now, "type": "noeud", "niveau": "warn", "texte": {"a": 1}}),
                   json.dumps({"t": t_now, "type": "inconnu_xyz", "niveau": "crit", "texte": "Ligne‮retournée", "mode": "<x>"}),
                   json.dumps([1, 2]), "null", "nan"]),
        "x" * (3 * 1024 * 1024),
    ]
    res = []
    for h in hostiles:
        s3 = SimSystem("forge", BASE)
        s3.t, s3.m = s.t, 1000.0
        s3.now = lambda: s3.t
        s3.monotonic = lambda: s3.m
        s3.files[FJ] = h
        try:
            s3_, n3, _ = nouveau(s3)
            l3 = n3.hub.journal_alertes.liste({"periode": "tout"})["entrees"]
            avancer(s3, 61)
            n3.hub.journal_alertes.tick()
            relu = [json.loads(x) for x in (s3.files.get(FJ) or "").splitlines()]
            res.append((len(l3), [e["texte"] for e in l3], len(relu)))
        except Exception as ex:                           # noqa: BLE001
            res.append(("exception", repr(ex)[:80]))
    verifier("J11", res[0] == (0, [], 0) and res[1] == (0, [], 0) and res[3] == (0, [], 0)
             and res[2][0] == 2 and set(res[2][1]) == {"Valide", "Ligneretournée"} and res[2][2] == 2,
             "fichier illisible (binaire, JSON profond, énorme) ou aux lignes hostiles : le démon démarre, le journal est "
             "reconstruit (lignes valides gardées, type inconnu -> « autre », invisibles retirés) et réécrit propre", res)

    # =========================================================================================== 3 bis. audit A64
    N1 = [{"nom": "forge", "en_ligne": True, "temp": 50.0, "apps": []}]

    def marcher(s_, node_, jusqua, pas=60):
        while s_.t < jusqua:
            avancer(s_, min(pas, jusqua - s_.t))
            node_.hub.rapport.tick(N1)

    def annonces(l_, ty="rapport_semaine"):
        return [time.strftime("%d/%m %H:%M", time.localtime(a["heure"])) for a in l_ if a["type"] == ty]

    # A64-01 : annonce notée sur le disque AVANT l'envoi ; démon tué (aucun arrêt propre) : elle n'est pas rejouée
    res = {}
    for ty, champ, t0_, t1_ in (("rapport_semaine", "annonce_semaine", heure(2027, 3, 10, 12, 0), heure(2027, 3, 15, 8, 1)),
                                ("rapport", "annonce", heure(2027, 3, 31, 12, 0), heure(2027, 4, 1, 9, 1))):
        s, node, al = nouveau(t=t0_)
        note = []
        node.hub.relais.append(lambda a, n=node, c=champ, y=ty: note.append((n.state.get("rapport") or {}).get(c)) if a["type"] == y else None)
        marcher(s, node, t1_)
        n = len(annonces(al, ty))
        for _ in range(5):
            avancer(s, 30)
            s, node, al = nouveau(s)
            marcher(s, node, s.t + 120)
            n += len(annonces(al, ty))
        res[ty] = (n, note)
    verifier("A64-01", res == {"rapport_semaine": (1, ["2027-W10"]), "rapport": (1, ["2027-03"])},
             "5 coupures de courant après l'annonce (semaine, puis mois) : une seule annonce, déjà sur le disque quand elle part", res)

    class Vrai:
        """Les vraies fonctions de sysapi.System (vrais fichiers sous TMPDIR), horloge réglable."""
        read, write, append = System.read, System.write, System.append
        _read_borne = staticmethod(System._read_borne)

        def __init__(self, t):
            self.t, self.m = t, 1000.0

        def now(self):
            return self.t

        def monotonic(self):
            return self.m

        def passer(self, sec):
            self.t += sec
            self.m += sec

    def fichier_neuf(nom, corps=None):
        d_ = os.path.join(TMP, "journal", nom)
        os.makedirs(d_)
        f_ = os.path.join(d_, "alertes.jsonl")
        if corps is not None:
            with open(f_, "w", encoding="utf-8") as h_:
                h_.write(corps)
        return f_

    def contenu(f_):
        with open(f_, encoding="utf-8") as h_:
            return h_.read()

    def ligne(t, texte, **k):
        return json.dumps(dict({"t": int(t), "type": "app", "niveau": "warn", "texte": texte}, **k), ensure_ascii=False,
                          separators=(",", ":")) + "\n"

    # A64-02 : horloge fausse au démarrage (vrais fichiers) : rien n'est perdu ; ménage à l'heure juste seulement
    T0 = heure(2027, 3, 10, 12, 0)
    corps = "".join(ligne(T0 - k * 7200, "alerte %d" % k) for k in range(399, -1, -1))
    res = {}
    for nom, t_ in (("1970", 120.0), ("retard", T0 - 3 * 86400), ("2031", heure(2031, 1, 1, 12, 0)), ("juste", T0 + 60)):
        f_ = fichier_neuf("horloge-" + nom, corps)
        v = Vrai(t_)
        j = JA.JournalAlertes(v, chemin=f_)
        for _ in range(200):                              # 3 h 20 à l'heure fausse, ménage compris
            v.passer(61)
            j.tick()
        meme = contenu(f_) == corps
        v.t = T0 + 600                                    # l'heure est enfin réglée
        v.m += 3700
        j.tick()
        res[nom] = (meme, len(contenu(f_).splitlines()), j.liste({"periode": "tout"})["total"])
    f_ = fichier_neuf("horloge-1970-abime", "pas du JSON\n" + corps)
    v = Vrai(120.0)
    j = JA.JournalAlertes(v, chemin=f_)
    j.relayer({"type": "app", "niveau": "warn", "texte": "avant NTP", "heure": 120})
    v.passer(61)
    j.tick()
    ajoute = contenu(f_)
    f2 = fichier_neuf("menage", ligne(T0 - 100 * 86400, "vieille") + ligne(T0 - 86400, "récente"))
    v2 = Vrai(T0)
    j2 = JA.JournalAlertes(v2, chemin=f2)
    v2.passer(3700)
    j2.tick()
    f3 = fichier_neuf("tout-vieux", ligne(T0 - 100 * 86400, "vieille"))
    v3 = Vrai(T0)
    j3 = JA.JournalAlertes(v3, chemin=f3)
    v3.passer(3700)
    j3.tick()
    verifier("A64-02", all(r == (True, 400, 400) for r in res.values()) and ajoute.startswith("pas du JSON\n" + corps)
             and "avant NTP" in ajoute and [json.loads(x)["texte"] for x in contenu(f2).splitlines()] == ["récente"]
             and "vieille" in contenu(f3) and j3.liste({"periode": "tout"})["total"] == 0,
             "démarrage en 1970, en retard de 3 jours ou en 2031 : 400 alertes sur 400 gardées et visibles à l'heure juste ; en 1970, "
             "ajout seulement ; à l'heure juste, le ménage enlève la vieille ; jamais un fichier vidé (vieilles seulement cachées)", res)

    # A64-03 : un demi-code UTF-16 isolé, dans une alerte, dans le fichier, ou resté en mémoire
    f_ = fichier_neuf("demi-code", '{"t":%d,"type":"app","niveau":"warn","texte":"a\\ud800b"}\n' % int(T0 - 60))
    v = Vrai(T0)
    j = JA.JournalAlertes(v, chemin=f_)
    j.relayer({"type": "app", "niveau": "warn", "texte": "dossier illisible (photo\udcff.jpg)", "heure": int(T0)})
    j.relayer({"type": "temperature", "niveau": "crit", "texte": "Pi One chauffe : 81 °C", "heure": int(T0)})
    v.passer(61)
    r1 = j.tick()
    l1 = [json.loads(x)["texte"] for x in contenu(f_).splitlines()]
    poison = {"t": int(T0), "type": "app", "niveau": "warn", "texte": "x\ud800"}
    j.lignes.append(poison)
    j.attente.append(poison)
    j.relayer({"type": "app", "niveau": "warn", "texte": "après le poison", "heure": int(T0)})
    v.passer(61)
    r2 = j.tick()
    j.refaire = True
    v.passer(61)
    r3 = j.tick()
    l3 = [json.loads(x)["texte"] for x in contenu(f_).splitlines()]
    verifier("A64-03", (r1, r2, r3) == (True, True, True) and l1 == ["ab", "dossier illisible (photo.jpg)", "Pi One chauffe : 81 °C"]
             and l3 == l1 + ["après le poison"],
             "demi-code UTF-16 isolé : retiré du texte ; une entrée empoisonnée est écartée seule, l'ajout et la rotation passent", (l1, l3))

    # A64-04 : plafond de relevés atteint : la moyenne ne dépasse plus le maximum
    s, node, al = nouveau(t=heure(2027, 3, 1, 0, 30))
    marcher(s, node, heure(2027, 3, 18, 12, 0))
    vrai_t = s.t
    s.t = heure(2027, 3, 13, 12, 0)
    marcher(s, node, s.t + 120)
    s.t = vrai_t + 120
    marcher(s, node, s.t + 120)
    w = next(x for x in node.hub.rapport.status_semaine()["semaines"] if x["semaine"] == "2027-W10")
    rec = RA.nouvelle_periode(RA.SEMAINE, "2027-W10", 0)
    rec.update(temp_n=8 * 1440, temp_s=50.0 * 8 * 1440, temp_max=50.0)
    node.hub.rapport.d["semaine"].update(rec, semaine=node.hub.rapport.d["semaine"]["semaine"])
    node.hub.rapport._relever(N1)
    c_ = node.hub.rapport.d["semaine"]
    verifier("A64-04", w["temp_moy"] == 50.0 and w["temp_max"] == 50.0 and c_["temp_s"] == 50.0 * 8 * 1440 and c_["temp_n"] == 8 * 1440,
             "température constante de 50 °C, horloge qui recule 2 minutes : moyenne 50,0 (plus 65,6) ; plafond atteint, la somme ne bouge plus",
             (w["temp_moy"], w["temp_max"]))

    # A64-05 : (b) saut bref en avant : 8 semaines et 13 mois toujours là ; (c) annonce trop tôt refaite au vrai lundi
    s, node, al = nouveau(t=heure(2026, 1, 5, 12, 0))
    marcher(s, node, heure(2027, 3, 10, 12, 0), pas=6 * 3600)
    rp = node.hub.rapport
    av = (sorted(rp.d["semaines"]), sorted(rp.d["mois"]))
    vrai_t = s.t
    s.t = heure(2027, 4, 20, 12, 0)
    marcher(s, node, s.t + 120)
    pendant = (len(rp.d["semaines"]), len(rp.d["mois"]))
    s.t = vrai_t + 120
    marcher(s, node, s.t + 120)
    ap = (sorted(rp.d["semaines"]), sorted(rp.d["mois"]))
    s2, n2, al2 = nouveau(t=heure(2027, 3, 8, 12, 0))
    marcher(s2, n2, heure(2027, 3, 10, 12, 0))
    vrai_t = s2.t
    s2.t = heure(2027, 3, 15, 9, 0)
    marcher(s2, n2, s2.t + 180)
    s2.t = vrai_t + 180
    marcher(s2, n2, heure(2027, 3, 15, 12, 0))
    verifier("A64-05", (len(av[0]), len(av[1])) == (8, 13) and pendant == (8, 13) and ap == av
             and annonces(al2) == ["15/03 09:01", "15/03 08:00"],
             "saut bref en avant : la 8e semaine et le 13e mois reviennent ; annonce faite pendant le saut : refaite le vrai lundi à 08:00",
             (len(ap[0]), len(ap[1]), annonces(al2)))

    # A64-06 : tour éteinte le lundi (ou le 1er) : annonce au rallumage, jusqu'au mercredi (jusqu'au 3), jamais deux fois
    res = {}
    for nom, ty, debut_, eteinte, rallumee, fin_ in (
            ("mardi", "rapport_semaine", heure(2027, 3, 10, 12, 0), heure(2027, 3, 14, 22, 0), heure(2027, 3, 16, 7, 30), heure(2027, 3, 21, 23, 0)),
            ("mercredi", "rapport_semaine", heure(2027, 3, 10, 12, 0), heure(2027, 3, 14, 22, 0), heure(2027, 3, 17, 20, 0), heure(2027, 3, 21, 23, 0)),
            ("jeudi", "rapport_semaine", heure(2027, 3, 10, 12, 0), heure(2027, 3, 14, 22, 0), heure(2027, 3, 18, 0, 5), heure(2027, 3, 21, 23, 0)),
            ("le 3", "rapport", heure(2027, 3, 30, 12, 0), heure(2027, 3, 31, 22, 0), heure(2027, 4, 3, 20, 0), heure(2027, 4, 9, 0, 0)),
            ("le 4", "rapport", heure(2027, 3, 30, 12, 0), heure(2027, 3, 31, 22, 0), heure(2027, 4, 4, 0, 5), heure(2027, 4, 9, 0, 0))):
        s, node, al = nouveau(t=debut_)
        marcher(s, node, eteinte)
        node.hub.arreter()
        aller(s, rallumee)
        s, node, al = nouveau(s)
        marcher(s, node, s.t + 600)
        s, node, al_ = nouveau(s)                         # tué puis relancé : jamais deux fois
        marcher(s, node, fin_)
        res[nom] = len(annonces(al, ty)), len(annonces(al_, ty))
    verifier("A64-06", res == {"mardi": (1, 0), "mercredi": (1, 0), "jeudi": (0, 0), "le 3": (1, 0), "le 4": (0, 0)},
             "tour rallumée le mardi, le mercredi ou le 3 : annonce une fois ; le jeudi ou le 4 : trop tard", res)

    # A64-07 : chiffres qui n'en sont pas
    ja = nouveau()[1].hub.journal_alertes
    r7 = [ja.liste({"limite": x, "decalage": x}) for x in ("²", "¹²", "٣", "७", "10")]
    verifier("A64-07", [(x["limite"], x["decalage"]) for x in r7] == [(25, 0)] * 4 + [(10, 10)],
             "limite et décalage : « ² », chiffres arabes ou hindis -> valeur par défaut, jamais d'exception")

    # A64-09 : ce que le journal garde
    s, node, al = nouveau()
    h_ = node.hub
    h_.agenda.vue = lambda: {"prochain": {"titre": "Entretien RH bowling", "debut": int(s.t) + 600, "bientot_min": 10,
                                          "journee_entiere": False, "local": False}}
    node.state.set("agenda_alerte_min", 15)
    h_.agenda._verifier_alertes()
    brut_smb = "session setup failed for user PC-X\\\\ydz-sauvegarde on //192.168.1.50/Sauvegardes"
    for sortie in (brut_smb, "tree connect failed: NT_STATUS_OBJECT_NAME_NOT_FOUND", "NT_STATUS_LOGON_FAILURE"):
        h_.alerte("sauvegarde", "warn", "Sauvegarde ratée : %s" % SV.erreur_smb(sortie))
    h_.alerte("sauvegarde", "warn", "Sauvegarde ratée : chiffrement impossible (openssl) : Can't open /var/lib/ydz/secret.tar")
    h_.alerte("sauvegarde", "warn", "Vérification de la sauvegarde ratée : %s" % SV.RAISONS["empreinte"])
    h_.alerte("app", "warn", "Pi Two : 192.168.1.77 (aa:bb:cc:dd:ee:ff, AA-BB-CC-DD-EE-01) ne répond plus")
    t9 = [e["texte"] for e in reversed(h_.journal_alertes.liste({"periode": "tout"})["entrees"])]
    act = json.dumps(list(h_.activite.lignes), ensure_ascii=False)
    h_.journal_alertes.sauver()
    relu = nouveau(s)[1].hub.journal_alertes
    verifier("A64-09", t9 == ["Rendez-vous bientôt", "Sauvegarde ratée", "Sauvegarde ratée (NT_STATUS_OBJECT_NAME_NOT_FOUND)",
                              "Sauvegarde ratée : Le PC refuse le mot de passe : relance « Préparer le PC ».", "Sauvegarde ratée",
                              "Vérification de la sauvegarde ratée : " + SV.RAISONS["empreinte"],
                              "Pi Two : [adresse IP] ([adresse MAC], [adresse MAC]) ne répond plus"]
             and "session setup failed" in act and not relu.refaire
             and [e["texte"] for e in reversed(relu.liste({"periode": "tout"})["entrees"])] == t9,
             "journal : ni titre de rendez-vous, ni ligne brute de smbclient ou d'openssl (elle reste au journal d'activité), "
             "code NT_STATUS gardé, IPv4 et MAC masquées ; relu à l'identique", t9)

    # A64-10 : rotation vers 1000 lignes, attente doublée après un échec, aucune alerte n'attend le disque
    f_ = fichier_neuf("flot")
    v = Vrai(T0)
    acces = []
    v.append = lambda *a, **k: (acces.append("a"), System.append(v, *a, **k))[1]
    v.write = lambda *a, **k: (acces.append("r"), System.write(v, *a, **k))[1]
    j = JA.JournalAlertes(v, chemin=f_)
    plus_long = 0
    for k in range(3000):
        j.relayer({"type": "app", "niveau": "warn", "texte": "flot %d" % k, "heure": int(v.t)})
        v.passer(6)
        if j.tick():
            plus_long = max(plus_long, len(contenu(f_).splitlines()))
    flot = (acces.count("r"), plus_long)
    essais = []

    def plein(*a, **k):
        essais.append(v.m)
        raise OSError(28, "No space left on device")

    v.append = v.write = plein
    for k in range(1440):
        j.relayer({"type": "app", "niveau": "warn", "texte": "plein %d" % k, "heure": int(v.t)})
        v.passer(60)
        j.tick()
    ecarts = [int(b - a) for a, b in zip(essais, essais[1:])]
    v.append, v.write = (lambda *a, **k: System.append(v, *a, **k)), (lambda *a, **k: System.write(v, *a, **k))
    v.passer(3601)
    repris = j.tick()
    apres_panne = contenu(f_).splitlines()
    entre, sortie_ = threading.Event(), threading.Event()

    def lent(*a, **k):
        entre.set()
        sortie_.wait(20)
        return System.append(v, *a, **k)

    v.append = lent
    j.relayer({"type": "app", "niveau": "warn", "texte": "avant l'écriture lente", "heure": int(v.t)})
    v.passer(61)
    fil = threading.Thread(target=j.tick)
    fil.start()
    commence = entre.wait(20)
    t_ = time.monotonic()
    j.relayer({"type": "app", "niveau": "crit", "texte": "pendant l'écriture lente", "heure": int(v.t)})
    vu = j.liste({"q": "pendant"})["total"]
    autre = j.tick()                                      # une écriture à la fois : celle-ci n'attend pas
    attendu = time.monotonic() - t_
    sortie_.set()
    fil.join(20)
    v.append = lambda *a, **k: System.append(v, *a, **k)
    j.sauver()
    fin_l = [json.loads(x)["texte"] for x in contenu(f_).splitlines()][-2:]
    verifier("A64-10", flot[0] <= 6 and 900 < flot[1] <= 1000 and len(essais) < 40 and ecarts[:4] == [120, 240, 480, 960]
             and max(ecarts) == 3600 and repris and len(apres_panne) == 500 and commence and vu == 1 and autre is False
             and attendu < 5 and fin_l == ["avant l'écriture lente", "pendant l'écriture lente"],
             "3000 alertes : rotation vers 1000 lignes ; disque plein 24 h : essais espacés jusqu'à 1 h, rien de perdu ensuite ; "
             "écriture bloquée : l'alerte n'attend pas, elle est écrite après", (flot, len(essais), ecarts[:4], round(attendu, 3)))

    # A64-11 : fichier énorme, lien, tube (vrais fichiers)
    f_ = fichier_neuf("enorme", "")
    os.truncate(f_, 256 * 1024 * 1024)                    # fichier creux : aucun bloc sur le disque
    tracemalloc.start()
    j = JA.JournalAlertes(Vrai(T0), chemin=f_)
    pointe = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    enorme = (len(j.lignes), j.refaire, pointe < 16 * 1024 * 1024)
    f_ = fichier_neuf("lien")
    cible = os.path.join(os.path.dirname(f_), "ailleurs.txt")
    secret = ligne(T0, "contenu d'ailleurs")
    with open(cible, "w", encoding="utf-8") as h_:
        h_.write(secret)
    os.symlink(cible, f_)
    v = Vrai(T0)
    j = JA.JournalAlertes(v, chemin=f_)
    lu_lien = len(j.lignes)
    j.refaire = False                                     # force le chemin « ajout »
    j.relayer({"type": "app", "niveau": "warn", "texte": "suivi ?", "heure": int(T0)})
    v.passer(61)
    a1 = j.tick()
    v.passer(121)
    a2 = j.tick()
    lien = (lu_lien, a1, a2, contenu(cible) == secret, os.path.islink(f_), "suivi ?" in contenu(f_))
    f_ = fichier_neuf("tube")
    os.mkfifo(f_)
    v = Vrai(T0)
    j = JA.JournalAlertes(v, chemin=f_)                   # sans O_NONBLOCK, l'essai resterait bloqué ici
    j.relayer({"type": "app", "niveau": "warn", "texte": "tube", "heure": int(T0)})
    v.passer(61)
    j.tick()
    tube = "tube" in contenu(f_)
    verifier("A64-11", enorme == (0, True, True) and lien == (0, False, True, True, False, True) and tube,
             "fichier de 256 Mo : au plus 2 Mo lus ; lien symbolique ni lu ni suivi par l'ajout, puis remplacé (la cible est intacte) ; "
             "un tube ne bloque pas le démarrage", (enorme, pointe // 1024, lien, tube))

    # A64-12 : rappel jamais affiché (tour éteinte plus de 12 h) : dans aucun des trois nombres
    s, node, al = nouveau(t=heure(2027, 3, 10, 6, 0))
    q = node.hub.quotidien
    r = q.agir({"action": "regler", "nom": "Plantes", "heure": "08:00", "icone": "plante", "frequence": "jour"})["rappels"][0]
    aller(s, heure(2027, 3, 10, 8, 0, 5))
    q._minute = None
    q.tick()
    q.agir({"action": "fait", "id": r["id"]})
    aller(s, heure(2027, 3, 11, 21, 0))                   # jeudi 21:00 : 08:00 a plus de 12 h, jamais affiché
    q._minute = None
    q.tick()
    c = node.hub.rapport.status_semaine()["courante"]["rappels"]
    verifier("A64-12", c == {"affiches": 1, "faits": 1, "manques": 0}
             and "Rappel manqué depuis plus de 12 h" in json.dumps(list(node.hub.activite.lignes), ensure_ascii=False),
             "« manqués » ne compte que des cartes affichées ; le rappel jamais affiché reste au journal d'activité", c)

    # =========================================================================================== 4. HTTP, niveaux d'accès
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
    node7.hub.alerte("app", "warn", "Alerte privée de la tour")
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
        routes = ("/api/alertes", "/api/rapport/semaine", "/api/rapport")
        c0 = [http("GET", r)[0] for r in routes]
        http("POST", "/api/auth/pin", {"pin": "482915"}, ECRAN)
        c1 = [http("GET", r) for r in routes]
        rc = node7.hub.raccourcis.creer({"action": "creer", "nom": "Siri", "permissions": ["etat"]})
        jeton = rc.get("jeton") or (rc.get("raccourci") or {}).get("jeton")
        c2 = [http("GET", r, entetes={"Authorization": "Bearer " + str(jeton)})[0] for r in routes]
        c3 = [http("GET", r, entetes=ECRAN) for r in routes]
        c4 = http("GET", "/api/alertes?type=%3Cscript%3E&limite=abc&decalage=-1&q=" + "%28" * 300 + "&gravite[]=x", entetes=ECRAN)
        c5 = http("POST", "/api/alertes", {}, ECRAN)[0]
        verifier("X1", c0 == [403, 403, 403] and [c for c, _ in c1] == [401, 401, 401]
                 and not any("Alerte privée" in json.dumps(b) for _, b in c1),
                 "sans session : 403 tant qu'aucun code n'est choisi, puis 401 ; rien du contenu", (c0, [c for c, _ in c1]))
        verifier("X2", bool(jeton) and c2 == [401, 401, 401], "jeton de raccourci Siri : refusé sur ces routes (401)", c2)
        verifier("X3", [c for c, _ in c3] == [200, 200, 200] and any(e["texte"] == "Alerte privée de la tour" for e in c3[0][1]["entrees"])
                 and c4[0] == 200 and c4[1]["filtres"]["type"] == "tout" and c5 in (404, 405),
                 "écran de la tour (lecture) : permis ; paramètres hostiles bornés sans erreur ; pas de POST", ([c for c, _ in c3], c4[0], c5))
        pub = json.dumps(visiteur.etat_public(node7.hub), ensure_ascii=False)
        c7 = [http("GET", "/api/alertes?%s=%%C2%%B2" % x, entetes=ECRAN)[0] for x in ("limite", "decalage")]
        verifier("X5", c7 == [200, 200], "A64-07 par HTTP : limite=² et decalage=² -> 200 (plus de 500)", c7)
        verifier("X4", "Alerte privée" not in pub and "rapport_semaine" not in pub and "alertes" not in pub.lower().replace("alertes_visiteur", ""),
                 "espace visiteurs : ni journal des alertes ni rapport de la semaine")
    finally:
        srv.shutdown()
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

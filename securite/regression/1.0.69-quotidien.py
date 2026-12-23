#!/usr/bin/env python3
"""Régression 1.0.69 — quotidien : courses, anniversaires, Pomodoro, météo, soleil et lune, .ics, résumé du soir, calculs.

    python3 securite/regression/1.0.69-quotidien.py [dossier src]

Démon simulé EN MÉMOIRE (horloges murale et monotone fausses, port libre de 127.0.0.1), jamais ydzd --sim. Vérifie :
  C  courses : bornes, textes hostiles, doublons, écritures, état abîmé ;  V  voix : permission décochée, phrases refusées ;
  A  anniversaires : jour J, N jours avant, 29 février, âge, agenda, bornes ;  P  Pomodoro : déroulé, mode d'avant, changement à la
  main, Nuit/Absent/Vacances, redémarrage ;  M  météo : une seule requête, taille, alertes, une par jour ;  L  soleil, lune,
  luminosité ;  Z  un cas par constat d'audit A69 corrigé ;  I  .ics : échappement, pliage, répétitions ;  R  résumé du soir ;  K  calculs ;  N  rien d'allumé au départ, routes.
"""
import json
import os
import re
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
TMP = tempfile.mkdtemp(prefix="ydz-1069-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

import calendar                          # noqa: E402
from ydz import auth as authmod          # noqa: E402
from ydz import calculs, ciel, ics       # noqa: E402
from ydz import config                   # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import photos as PH             # noqa: E402
from ydz import sauvegarde as SA         # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import ROUTES, Node        # noqa: E402
from ydz.raccourcis import intentions    # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

MJ.DOSSIER = os.path.join(TMP, "maj")
os.makedirs(MJ.DOSSIER)
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
PH.DOSSIER = os.path.join(TMP, "etat", "cadre-photo")
SA.DOSSIER_TMP = os.path.join(TMP, "sv-tmp")
PIN = "482915"
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)[:500]) if detail != "" else ""), flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h=12, mi=0):
    return float(time.mktime((a, mo, j, h, mi, 0, 0, 0, -1)))


def nouveau(t=None, s=None, role="forge"):
    if s is None:
        s = SimSystem("forge", BASE)
        s.t, s.m = t or heure(2027, 3, 10), 5000.0
        s.now, s.monotonic = (lambda: s.t), (lambda: s.m)
        s.ecrits = []
        vrai_w, vrai_a = s.write, s.append
        s.write = lambda p, *a, **k: (s.ecrits.append(p), vrai_w(p, *a, **k))[1]
        s.append = lambda p, *a, **k: (s.ecrits.append(p), vrai_a(p, *a, **k))[1]
    n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=%s\n" % role)), BASE)
    n.local.open = False
    if n.hub:
        n.hub.notifs.reglages()
        n.hub.fan.hottest = 50.0
        n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
    return s, n


def passe(s, sec, mur=None):
    s.m += sec
    s.t += sec if mur is None else mur


def erreur(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return e.code


def nuit(n, oui):
    n.state.set("affichage", dict(n.state.get("affichage"), nuit_actif=oui, nuit_plage="heures", nuit_debut="00:01", nuit_fin="23:59",
                                  nuit_mode="eteint"))


def alertes(n):
    """Active un canal de notification et note ce qui partirait vraiment (limiteur compris)."""
    r = n.hub.notifs.reglages()
    n.state.set("notifications", dict(r, ntfy_actif=True))
    out, vrai = [], n.hub.notifs.pousser

    def pousser(a, canaux=None):
        ok = vrai(a, canaux) if canaux is not None else vrai(a)
        if ok:
            out.append(a)
        return ok
    n.hub.notifs.pousser = pousser
    return out


def etat_ecrit(s):
    return sum(p.endswith("etat.json") for p in s.ecrits)


srv = None
try:
    # ============================================================================================ C. courses
    s, n = nouveau()
    co = n.hub.courses
    f = lambda a, **k: co.agir(dict({"action": a}, **k), client="t")                    # noqa: E731
    f("ajouter", nom="Lait", quantite="2 L")
    e, p = f("ajouter", nom="  LAIT ")
    verifier("C1", len(e["articles"]) == 1 and p["deja"] and e["articles"][0]["quantite"] == "2 L", "un article déjà là n'est pas doublé, sa quantité reste", e)
    i = e["articles"][0]["id"]
    f("cocher", id=i, coche=True)
    n0 = etat_ecrit(s)
    f("cocher", id=i, coche=True)
    verifier("C2", etat_ecrit(s) == n0 and co.status()["restants"] == 0, "cocher deux fois : une seule écriture")
    e, p = f("ajouter", nom="Lait")
    verifier("C3", not p["deja"] and not e["articles"][0]["coche"], "racheter un article coché le décoche")
    e, _ = f("ajouter", nom="<img src=x onerror=1>\n\u202e\"`\\x")
    t = e["articles"][-1]["nom"]
    verifier("C4", not set("<>\"`\\\n\u202e") & set(t), "texte hostile nettoyé", t)
    refus = [erreur(f, "ajouter", **x) for x in ({}, {"nom": ""}, {"nom": 3}, {"nom": "x" * 61}, {"nom": "a", "quantite": "x" * 21}, {"nom": "a", "quantite": 4},
             {"nom": "a", "id": "x"})] + [erreur(f, "cocher", id=i, coche=1), erreur(f, "cocher", id="zz", coche=True), erreur(f, "supprimer", id="0" * 8), erreur(f, "tout"), erreur(co.agir, [])]
    verifier("C5", None not in refus, "bornes et champs en trop : refusés", refus)
    for k in range(70):
        s.m += 2
        erreur(f, "ajouter", nom="article %d" % k)
    verifier("C6", len(co.status()["articles"]) == 60 and erreur(f, "ajouter", nom="encore un") == "plein", "60 articles au plus")
    s.m += 100
    x = co.status()["articles"]
    f("cocher", id=x[3]["id"], coche=True)
    f("vider_coches")
    verifier("C7", len(co.status()["articles"]) == 59 and x[3]["id"] not in [y["id"] for y in co.status()["articles"]], "vider les cochés ne retire qu'eux")
    s.m += 100
    r = [erreur(f, "cocher", id=x[0]["id"], coche=bool(k % 2)) for k in range(62)]
    verifier("C8", r.count("trop_vite") == 2, "débit : 60 par minute et par client", r.count("trop_vite"))
    n.state.set("courses", {"articles": [3, {"id": "x"}, {"id": "0" * 8, "nom": ["a"]}, {"id": "1" * 8, "nom": "Sel", "quantite": 7}, {"id": "2" * 8, "nom": "Riz", "coche": 1}]})
    verifier("C9", [y["nom"] for y in co.status()["articles"]] == ["Riz"], "état abîmé : les entrées fautives sautent", co.status()["articles"])

    # ============================================================================================ V. voix
    s, n = nouveau()
    rc = n.hub.raccourcis
    n.hub.auth.set_pin(PIN) if hasattr(n.hub.auth, "set_pin") else None
    defaut = {p["id"]: p["defaut"] for p in rc.status()["permissions"]}
    j1 = rc.creer({"nom": "sans", "permissions": ["parler", "message"]})["jeton"]
    j2 = rc.creer({"nom": "avec", "permissions": ["parler", "courses"]})["jeton"]

    def siri(jeton, action, b):
        ctx = {"client": "1.2.3.4"}
        try:
            ctx["raccourci"] = rc.controler("Bearer " + jeton, action, ctx)
            return rc.route(action, b, ctx), ctx
        except ApiError as ex:
            return ex.code, ctx
    a = siri(j1, "parler", {"texte": "ajoute du lait à la liste de courses"})[0]
    b = siri(j1, "courses", {"article": "Lait"})[0]
    verifier("V1", defaut["courses"] is False and not a["ok"] and b == "non_permis" and not n.hub.courses.status()["articles"], "permission « courses » décochée au départ ; sans elle, rien n'est ajouté", (a, b))
    # B69-03 : sans la permission, la liste ne se lit pas non plus
    n.hub.courses.agir({"action": "ajouter", "nom": "Témoin-lu"})
    lues = [siri(j1, "parler", {"texte": t_})[0] for t_ in ("lis la liste de courses", "liste de courses", "qu'est-ce qu'il y a sur la liste de courses ?")]
    verifier("V1b", all(not x_["ok"] and x_["intention"] == "courses_lire" and "Témoin" not in json.dumps(x_, ensure_ascii=False) for x_ in lues), "B69-03 : un jeton « Parler » sans « courses » n'entend pas la liste", lues)
    n.hub.courses.agir({"action": "supprimer", "id": n.hub.courses.status()["articles"][0]["id"]})
    a, ctx = siri(j2, "parler", {"texte": "Ajoute 2 bouteilles de lait, du pain et des œufs à la liste de courses"})
    l = n.hub.courses.status()["articles"]
    verifier("V2", a["ok"] and [(x["nom"], x["quantite"]) for x in l] == [("Lait", "2 bouteilles"), ("Pain", ""), ("Œufs", "")] and "ait" not in ctx["journal_libelle"],
             "avec elle : trois articles ; le journal n'en dit rien", (l, ctx.get("journal_libelle")))
    lu = siri(j2, "parler", {"texte": "lis la liste de courses"})[0]["texte"]
    verifier("V3", "3 articles" in lu and "Lait (2 bouteilles)" in lu, "la lire à voix haute", lu)
    rien = ["ajoute du lait", "n'ajoute pas de lait à la liste de courses", "il m'a dit d'ajouter du lait à la liste de courses", "ajoute du lait à la liste de courses et lance le minuteur",
            "ajoute un minuteur à la liste de courses", "supprime le lait de la liste de courses", "est-ce que tu ajoutes du lait à la liste de courses ?", "vide la liste de courses",
            "ajoute à la liste de courses", "ajoute " + "du lait, " * 8 + "du sel à la liste de courses", "ajoute " + "x" * 90 + " à la liste de courses"]
    trop = [q for q in rien if any(k[0] == "courses" for k in intentions(q))]
    verifier("V4", not trop, "%d phrases douteuses n'ajoutent rien" % len(rien), trop)
    verifier("V5", intentions("rajoute 1,5 kg de farine à la liste de courses")[0][1]["articles"] == [{"nom": "Farine", "quantite": "1,5 kg"}], "« 1,5 kg » n'est pas coupé à la virgule",
             intentions("rajoute 1,5 kg de farine à la liste de courses"))
    verifier("V6", [siri(j2, "courses", b_)[0] for b_ in ({"article": 3}, {"article": "a", "x": 1}, {})] == ["nom", "champ", "nom"], "raccourci « courses » : champs vérifiés")

    # ============================================================================================ A. anniversaires
    s, n = nouveau(heure(2027, 3, 10, 12))
    q = n.hub.quotidien
    env = alertes(n)
    g = lambda **k: q.agir(dict({"action": "anniversaire"}, **k), client=None)          # noqa: E731
    g(nom="Léa", jour=13, mois=3, annee=1997, avance=2, notifier=True)
    g(genre="date", nom="Contrôle technique", jour=1, mois=9)
    st = q.status()
    a = st["anniversaires"][0]
    verifier("A1", (a["nom"], a["jours"], a["age"], a["prochain"]) == ("Léa", 3, 30, "2027-03-13") and not st["rappels"] and a["annonce"] == "visuel", "jours restants et âge ; à part des rappels", a)
    s.t = heure(2027, 3, 11, 9, 0) + 5
    q._tick(force=True)
    c = q.status()["cartes"]
    verifier("A2", len(c) == 1 and c[0]["anniversaire"] == {"genre": "anniversaire", "jours": 2, "age": 30} and env[-1]["texte_envoi"] == "Rappel : Anniversaire : Léa, dans 2 jours, 30 ans", "la carte, 2 jours avant", (c, env[-1:]))
    s.t = heure(2027, 3, 13, 9, 0) + 5
    q._tick(force=True)
    q._tick(force=True)
    c = q.status()["cartes"]
    verifier("A3", len(c) == 1 and c[0]["anniversaire"]["jours"] == 0 and len(env) == 2, "le jour J : une carte (elle remplace l'autre), une notification", (c, len(env)))
    v = n.hub.agenda.status()
    verifier("A4", [(x["titre"], x["journee_entiere"], x["local"]) for x in v["aujourdhui"]] == [("Anniversaire : Léa (30 ans)", True, True)] and v["prochain"] is None,
             "dans « Aujourd'hui », sans prendre la place du prochain rendez-vous", v)
    s.t = heure(2027, 8, 20)
    ag = [x for x in n.hub.agenda_tour.liste()["taches"] if x["genre"] == "anniversaire"]
    verifier("A5", len(ag) == 1 and ag[0]["nom"] == "Contrôle technique" and time.localtime(ag[0]["quand"])[1:4] == (9, 1, 9), "dans l'agenda de la tour", ag)
    s.t = heure(2027, 2, 1)
    g(nom="Bissextile", jour=29, mois=2, annee=2004)
    p27 = next(x for x in q.status()["anniversaires"] if x["nom"] == "Bissextile")["prochain"]
    s.t = heure(2028, 2, 1)
    p28 = next(x for x in q.status()["anniversaires"] if x["nom"] == "Bissextile")["prochain"]
    verifier("A6", (p27, p28) == ("2027-02-28", "2028-02-29"), "29 février : le 28 les années ordinaires", (p27, p28))
    s.t = heure(2027, 2, 27)
    g(id=next(x for x in q.status()["anniversaires"] if x["nom"] == "Bissextile")["id"], actif=False)
    g(id=next(x for x in q.status()["anniversaires"] if x["nom"] == "Bissextile")["id"], actif=True)
    l = {}
    for a, mo, j in ((2027, 2, 28), (2027, 3, 1), (2028, 2, 28), (2028, 2, 29)):
        s.t = heure(a, mo, j, 9, 0) + 5
        q._tick(force=True)
        c = [x for x in q.status()["cartes"] if x["nom"] == "Bissextile"]
        l[(a, mo, j)] = bool(c)
        if c:
            q.agir({"action": "fait", "id": c[0]["id"]})
    verifier("A6b", l == {(2027, 2, 28): True, (2027, 3, 1): False, (2028, 2, 28): False, (2028, 2, 29): True}, "la CARTE du 29 février : le 28 en 2027, le 29 en 2028", l)
    verifier("A6c", {(x["notifier"], x["annonce"], x["avance"], x["heure"]) for x in q.status()["anniversaires"] if x["nom"] == "Bissextile"} == {(False, "visuel", 0, "09:00")}, "au départ : ni notification, ni sonnerie")
    refus = [erreur(g, **dict({"nom": "a", "jour": 1, "mois": 1}, **x)) for x in ({"nom": " "}, {"nom": 3}, {"jour": 0}, {"jour": 31, "mois": 4}, {"jour": 30, "mois": 2}, {"mois": 13}, {"mois": True}, {"annee": 1899},
             {"annee": 2050}, {"annee": "1990"}, {"annee": 2023, "jour": 29, "mois": 2}, {"avance": 4}, {"avance": True}, {"heure": "9:00"}, {"annonce": "x"}, {"notifier": 1}, {"genre": "x"}, {"genre": []}, {"icone": "x"})]
    verifier("A7", None not in refus and "interne" not in refus, "bornes : tout refusé", refus)
    for k in range(50):
        erreur(g, nom="p%d" % k, jour=5, mois=5)
    for k in range(25):
        erreur(q.agir, {"action": "regler", "nom": "r%d" % k, "heure": "08:00", "frequence": "jour"})
    st = q.status()
    verifier("A8", len(st["anniversaires"]) == 40 and len(st["rappels"]) == 20, "40 dates et 20 rappels, comptés à part")
    i = st["anniversaires"][0]["id"]
    verifier("A9", erreur(q.agir, {"action": "regler", "id": i, "nom": "x"}) == "inconnu_id" and erreur(g, id=st["rappels"][0]["id"], nom="x") == "inconnu_id", "un rappel ne se règle pas comme une date, ni l'inverse")
    # une version d'avant ne connaît que la clé « quotidien » : elle n'y trouve rien qu'elle jetterait
    verifier("A10", all(r["frequence"] != "annee" for r in n.state.get("quotidien")["rappels"]) and len(n.state.get("anniversaires")["liste"]) == 40, "gardés dans une clé à part (retour à une version d'avant sans perte)")
    n.state.set("anniversaires", {"liste": [None, {"id": 3}, {"id": "0" * 8, "nom": "x"}, dict(n.state.get("anniversaires")["liste"][0], mois=2, jour=31), dict(n.state.get("anniversaires")["liste"][0], genre=[])]})
    verifier("A11", q.status()["anniversaires"] == [] and len(q.status()["rappels"]) == 20, "état abîmé : ignoré")

    # ============================================================================================ P. Pomodoro
    def pomo(t=None, mode=None, **reg):
        s, n = nouveau(t)
        if mode:
            n.hub.modes.agir(mode)
        if reg:
            n.hub.pomodoro.agir(dict({"action": "regler"}, **reg))
        return s, n, n.hub.pomodoro
    s, n, pm = pomo()
    vus = []
    pm.agir({"action": "demarrer"})
    debut = n.hub.modes.actif()
    for _ in range(3 * 60):
        st = pm.status()
        if not vus or vus[-1][0] != (st["phase"], st["cycle"]):
            vus.append(((st["phase"], st["cycle"]), n.hub.modes.actif()))
        passe(s, 60)
        n.hub.modes.tick()
        pm.tick()
    verifier("P1", debut == "travail" and [v_[0] for v_ in vus] == [("travail", 1), ("pause", 1), ("travail", 2), ("pause", 2), ("travail", 3), ("pause", 3), ("travail", 4), (None, None)]
             and all(v_[1] == "travail" for v_ in vus[:-1]) and vus[-1][1] == "normal" and pm.status()["jour"] == {"n": 4, "minutes": 100},
             "25/5 par défaut, quatre phases, mode Travail tout du long, puis Normal ; compteur du jour", (vus, pm.status()["jour"]))
    s.t += 86400
    verifier("P2", pm.status()["jour"]["n"] == 0, "le compteur repart à zéro le lendemain")
    from ydz.pomodoro import phases
    verifier("P3", [x[0] for x in phases({"travail": 25, "pause": 5, "longue": 15, "cycles": 6})][7] == "longue", "pause longue après la quatrième phase")
    s, n, pm = pomo()
    n0 = etat_ecrit(s)
    pm.agir({"action": "demarrer"})
    for _ in range(300):
        passe(s, 2)
        n.hub.modes.tick()
        pm.tick()
    n1 = etat_ecrit(s)
    pm.agir({"action": "arreter"})
    verifier("P4", (n1 - n0, etat_ecrit(s) - n1) == (1, 1) and n.hub.modes.actif() == "normal" and n.state.get("pomodoro_mode") is None, "une écriture au départ, aucune pendant, une à l'arrêt ; retour à Normal", (n1 - n0, etat_ecrit(s) - n1))
    # A69-03 : pendant un film
    s, n, pm = pomo(mode={"mode": "cinema", "duree": "3h"})
    env = alertes(n)
    n.hub.alerte("app", "warn", "retenue par le film")
    avant = dict(n.state.get("mode"))
    pm.agir({"action": "demarrer"})
    pendant = pm.status()["mode_pose"], n.hub.modes.ecran_force(), n.state.get("mode") == avant, len(env), n.state.get("pomodoro_mode")
    passe(s, 600)
    pm.agir({"action": "arreter"})
    verifier("P5", pendant == (False, "eteint", True, 0, None) and n.state.get("mode") == avant and not env, "A69-03 : pendant Cinéma, la séance compte seulement ; écran éteint, notifications toujours retenues", (pendant, env))
    # le mode Travail tient jusqu'au bout de la séance, minute par minute
    s, n, pm = pomo(cycles=1)
    pm.agir({"action": "demarrer"})
    l = []
    for _ in range(25 * 60 // 20 - 1):
        passe(s, 20)
        n.hub.modes.tick()
        pm.tick()
        l.append((pm.status()["actif"], n.hub.modes.actif()))
    verifier("P6", set(l) == {(True, "travail")}, "le mode Travail ne finit jamais avant la séance", set(l))
    for change in ({"mode": "normal"}, {"mode": "nuit"}, {"mode": "travail", "duree": "4h"}, {"mode": "absent"}):
        s, n, pm = pomo()
        pm.agir({"action": "demarrer"})
        passe(s, 60)
        n.hub.modes.agir(change)
        avant = dict(n.state.get("mode"))
        passe(s, 26 * 60)
        pm.tick()
        pendant = pm.status()["phase"], n.hub.modes.actif()
        pm.agir({"action": "arreter"})
        verifier("P7", pendant == ("pause", change["mode"]) and n.state.get("mode") == avant, "changé à la main (%s) : plus jamais touché" % change["mode"], (pendant, n.state.get("mode"), avant))
    retour = time.strftime("%Y-%m-%d", time.localtime(heure(2027, 3, 10) + 5 * 86400))
    for m0 in ({"mode": "nuit"}, {"mode": "absent"}, {"mode": "vacances", "retour": retour}, {"mode": "travail", "duree": "4h"}):
        s, n, pm = pomo(mode=m0)
        avant = dict(n.state.get("mode"))
        pm.agir({"action": "demarrer"})
        a = n.state.get("mode") == avant, pm.status()["mode_pose"]
        pm.agir({"action": "arreter"})
        verifier("P8", a == (True, False) and n.state.get("mode") == avant, "en mode %s : la tour y reste" % m0["mode"], a)
    s, n, pm = pomo()
    pm.agir({"action": "demarrer"})
    passe(s, 300)
    n2 = nouveau(s=s)[1]
    av = n2.hub.modes.actif()
    n2.hub.pomodoro.tick()
    verifier("P9", av == "travail" and n2.hub.modes.actif() == "normal" and not n2.hub.pomodoro.status()["actif"] and n2.state.get("pomodoro_mode") is None, "redémarrage : la séance est perdue, le mode Normal revient")
    s, n, pm = pomo()
    refus = [erreur(n.hub.modes.agir, dict({"mode": "travail", "duree": "1h"}, **{k: 1})) for k in ("exact", "plus", "fin", "fin_exacte", "origine", "debut")]
    verifier("P9a", None not in refus and n.hub.modes.actif() == "normal", "les réglages internes d'un mode ne se donnent pas par la route", refus)
    # A69-04 : une demande avant le premier tour de boucle
    s, n, pm = pomo()
    pm.agir({"action": "demarrer"})
    n2 = nouveau(s=s)[1]
    p2 = n2.hub.pomodoro
    p2.agir({"action": "demarrer"})
    a = p2.status()["mode_pose"], n2.hub.modes.actif()
    p2.agir({"action": "arreter"})
    verifier("P9b", a == (True, "travail") and n2.hub.modes.actif() == "normal" and n2.state.get("pomodoro_mode") is None, "A69-04 : redémarrage puis « démarrer » aussitôt : pas de clé orpheline, retour à Normal", a)
    for saut in (400 * 86400, 7200, -86400):
        s, n, pm = pomo()
        pm.agir({"action": "demarrer"})
        passe(s, 60)
        s.t += saut
        l = []
        for _ in range(23):
            n.hub.modes.tick()
            pm.tick()
            l.append((pm.status()["phase"], n.hub.modes.actif(), pm.status()["mode_pose"]))
            passe(s, 60)
        env = alertes(n)
        n.hub.alerte("app", "warn", "ordinaire")
        reste = n.hub.modes.etat()["fin"] - s.t
        pm.agir({"action": "arreter"})
        verifier("P9c", set(l) == {("travail", "travail", True)} and [a_["texte"] for a_ in env] in ([], ["ordinaire"]) and 0 < reste < 6 * 3600 and n.hub.modes.actif() == "normal",
                 "A69-04 : l'heure saute de %d s : le mode suit la séance" % saut, (set(l), reste))
    s, n, pm = pomo()
    pm.agir({"action": "demarrer"})
    n.hub.modes.agir({"mode": "travail", "duree": "4h"})
    n2 = nouveau(s=s)[1]
    n2.hub.pomodoro.tick()
    verifier("P10", n2.hub.modes.actif() == "travail" and n2.state.get("pomodoro_mode") is None, "redémarrage : un mode Travail choisi à la main reste")
    s, n, pm = pomo()
    refus = [erreur(pm.agir, dict({"action": "regler"}, **x)) for x in ({}, {"travail": 26}, {"travail": "25"}, {"pause": True}, {"cycles": 99}, {"son": 1}, {"x": 1}, {"longue": 0})] + [
        erreur(pm.agir, {"action": x}) for x in ("passer", "arreter", "x")] + [erreur(pm.agir, {"action": "demarrer", "travail": 25})]
    pm.agir({"action": "demarrer"})
    refus.append(erreur(pm.agir, {"action": "demarrer"}))
    pm.agir({"action": "passer"})
    verifier("P11", None not in refus and pm.status()["phase"] == "pause" and pm.status()["jour"]["n"] == 0, "listes fermées ; une phase passée ne compte pas", refus)
    s.t += 5 * 86400
    verifier("P12", pm.status()["phase"] == "pause", "l'heure qui saute ne finit pas la séance")
    s.t -= 5 * 86400
    env = alertes(n)
    n.hub.alerte("app", "warn", "essai retenu")
    n.hub.alerte("sauvegarde", "crit", "essai critique")
    verifier("P13", [a_["texte"] for a_ in env] == ["essai critique"], "pendant la séance, une alerte critique passe, une ordinaire attend", [a_["texte"] for a_ in env])

    # ============================================================================================ M. météo
    s, n = nouveau(heure(2027, 1, 12, 18))
    m = n.hub.maison
    urls = []

    def reponse(tmin=-3, tmax=4, proba=10, demain=10):
        h0 = int(s.t // 3600) * 3600
        iso = lambda t, f_="%Y-%m-%dT%H:00": time.strftime(f_, time.localtime(t))        # noqa: E731
        return {"utc_offset_seconds": 3600, "current": {"time": iso(s.t, "%Y-%m-%dT%H:%M"), "temperature_2m": 3.2, "apparent_temperature": 1, "weather_code": 3, "is_day": 0, "wind_speed_10m": 9, "relative_humidity_2m": 80},
                "hourly": {"time": [iso(h0 + 3600 * k) for k in range(36)], "temperature_2m": [tmin if time.localtime(h0 + 3600 * k).tm_hour == 5 else 3 for k in range(36)],
                           "weather_code": [3] * 36, "is_day": [0] * 36, "precipitation_probability": [proba] * 36},
                "daily": {"time": [iso(s.t + 86400 * k, "%Y-%m-%d") for k in range(7)], "temperature_2m_min": [tmin] * 7, "temperature_2m_max": [tmax] * 7, "weather_code": [61] * 7,
                          "precipitation_sum": [1.25] * 7, "precipitation_probability_max": [10] + [demain] * 6}}

    def releve(**k):
        s.http = lambda meth, url, *a_, **k_: (urls.append(url), (200, reponse(**k)))[1]
        m._meteo_maj()
    releve()
    verifier("M1", len(urls) == 1 and "forecast_days=7" in urls[0] and "forecast_hours=36" in urls[0] and len(m.meteo["jours"]) == 7 and len(m.meteo["heures"]) == 8
             and m.meteo["jours"][1]["mm"] in (1.2, 1.3) and m.meteo["jours"][1]["pluie"] == 10, "sept jours, une seule requête", m.meteo["jours"][:2])
    from ydz import maison as MA
    verifier("M2", (MA.METEO_S, MA.METEO_ECO_S) == (900, 10800), "rythme des relevés inchangé (15 min, 3 h en économie)")
    env = alertes(n)
    for _ in range(5):
        n.hub.ciel._minute = None
        n.hub.ciel.tick()
    verifier("M3", not env and n.state.get("ciel") is None, "gel prévu, rien d'allumé : aucune alerte, aucune écriture")
    ci = n.hub.ciel
    ci.agir({"action": "alertes", "gel": {"actif": True, "seuil": 0}})

    def tours(k=3):
        for _ in range(k):
            passe(s, 60)
            ci.tick()
    n1 = len(urls)
    tours(100)
    verifier("M4", [a_["texte"] for a_ in env] == ["Gel possible la nuit prochaine : −3 °C au plus froid."] and env[0]["niveau"] == "info" and len(urls) == n1, "gel : une seule fois, sans requête de plus", env)
    n2 = nouveau(s=s)[1]
    n2.hub.maison.meteo, n2.hub.maison.previsions, n2.hub.maison.decalage = m.meteo, m.previsions, m.decalage
    env2 = alertes(n2)
    n2.hub.ciel.tick()
    verifier("M5", not env2, "un redémarrage ne la répète pas")
    s.t, s.m = heure(2027, 1, 13, 18), s.m + 86400
    n.hub.ciel._minute = None
    n.hub.ciel.tick()
    perime = len(env)
    releve()
    tours()
    verifier("M6", perime == 1 and len(env) == 2, "un relevé de la veille ne déclenche rien ; le lendemain, avec un relevé frais, l'alerte revient", (perime, len(env)))
    env.clear()
    ci.agir({"action": "alertes", "gel": {"actif": False}, "pluie": {"actif": True, "seuil": 70, "quand": "heure"}, "canicule": {"actif": True, "seuil": 35}})
    releve(proba=69, tmax=34)
    tours()
    sous = len(env)
    releve(proba=70, tmax=36)
    tours()
    verifier("M7", sous == 0 and sorted(a_["texte"] for a_ in env) == ["Forte chaleur demain : jusqu'à 36 °C.", "Pluie probable dans l'heure (70 %)."], "pluie dans l'heure et canicule, au seuil", [a_["texte"] for a_ in env])
    s.t, s.m = heure(2027, 1, 14, 19), s.m + 86400
    ci.agir({"action": "alertes", "pluie": {"quand": "demain"}, "canicule": {"actif": False}})
    n.hub.modes.agir({"mode": "nuit"})
    releve(demain=80)
    env.clear()
    tours()
    nuit_ = len(env)
    n.hub.modes.agir({"mode": "travail", "duree": "1h"})
    tours()
    trav = len(env)
    n.hub.modes.agir({"mode": "normal"})
    verifier("M8", nuit_ == 0 and trav == 0 and [a_["texte"] for a_ in env] == ["Pluie probable demain (80 %)."], "mode Nuit : rien ; Travail : retenue, puis donnée à la fin", (nuit_, trav, [a_["texte"] for a_ in env]))
    refus = [erreur(ci.agir, dict({"action": "alertes"}, **x)) for x in ({}, {"gel": {}}, {"gel": {"seuil": 4}}, {"gel": {"seuil": True}}, {"gel": {"quand": "heure"}}, {"pluie": {"quand": 1}}, {"pluie": {"quand": []}}, {"pluie": 3}, {"neige": {}}, {"canicule": {"actif": 1}})]
    verifier("M9", None not in refus, "réglages en listes fermées", refus)
    # coût 4G : la même réponse, avant (3 jours, 72 h) et maintenant (7 jours, 36 h)
    r_ = reponse()
    avant = dict(r_, hourly={k: (v_ * 2)[:72] for k, v_ in r_["hourly"].items()}, daily={k: v_[:3] for k, v_ in r_["daily"].items() if "precip" not in k})
    ta, tm = len(json.dumps(avant, separators=(",", ":"))), len(json.dumps(r_, separators=(",", ":")))
    verifier("M10", tm < ta, "la réponse est plus petite qu'avant", "%d -> %d octets" % (ta, tm))

    # A69-05 : le fuseau de la ville ; fenêtres ; A69-06 : « dans l'heure » se périme
    def meteo(t, z, prob=lambda k: 0, froid=None, demain=0, pluie_=None, **reg):
        """Une ville à `z` secondes d'UTC ; prob(k) : probabilité dans k heures."""
        s, n = nouveau(t)
        env = alertes(n)
        n.hub.ciel.agir(dict({"action": "alertes"}, **dict(reg, **({"pluie": pluie_} if pluie_ else {}))))
        iso = lambda x, f_="%Y-%m-%dT%H:00": time.strftime(f_, time.gmtime(x + (3600 if z is None else z)))      # noqa: E731
        h0 = int(t // 3600) * 3600
        d = {"current": {"time": iso(t, "%Y-%m-%dT%H:%M"), "temperature_2m": 9, "weather_code": 3, "is_day": 1},
             "hourly": {"time": [iso(h0 + 3600 * k) for k in range(36)], "temperature_2m": [froid if froid is not None else 9] * 36, "weather_code": [3] * 36, "is_day": [1] * 36,
                        "precipitation_probability": [prob(k) for k in range(36)]},
             "daily": {"time": [iso(t + 86400 * k, "%Y-%m-%d") for k in range(7)], "temperature_2m_min": [1] * 7, "temperature_2m_max": [9] * 7, "weather_code": [3] * 7,
                       "precipitation_sum": [0] * 7, "precipitation_probability_max": [demain] * 7}}
        if z is not None:
            d["utc_offset_seconds"] = z
        s.http = lambda *a, **k: (200, d)
        n.hub.maison._meteo_maj()
        n.hub.ciel._minute = None
        n.hub.ciel.tick()
        return s, n, [a_["texte"] for a_ in env], env
    P = {"pluie": {"actif": True, "seuil": 70, "quand": "heure"}}
    T14 = heure(2027, 3, 10, 14)
    l = {z: (len(meteo(T14, z * 3600, lambda k: 100 if k < 2 else 0, **P)[2]), len(meteo(T14, z * 3600, lambda k: 100 if k == 6 else 0, **P)[2])) for z in (1, -5, 7, 0, 5)}
    verifier("Z5", set(l.values()) == {(1, 0)}, "A69-05 : ville à New York, à l'est, en UTC… : la pluie de l'heure qui vient est dite, celle de dans 6 heures non", l)
    n = meteo(heure(2027, 3, 10, 18), None, lambda k: 100, None, 100, **P)
    verifier("Z5b", n[2] == [] and n[1].hub.ciel.status()["meteo"]["fuseau"] is False and meteo(T14, 3600, **P)[1].hub.ciel.status()["meteo"]["fuseau"] is True, "A69-05 : décalage inconnu : pas d'alerte « dans l'heure », et la page le sait", n[2])
    G = lambda h_, z=3600: len(meteo(heure(2027, 1, 12, h_), z, froid=-4, **{"gel": {"actif": True, "seuil": 0}})[2])      # noqa: E731
    D = lambda h_: len(meteo(heure(2027, 3, 10, h_), 3600, demain=100, pluie_={"actif": True, "seuil": 70, "quand": "demain"})[2])      # noqa: E731
    verifier("Z5c", [G(h_) for h_ in (9, 15, 16, 22, 23, 3)] == [0, 0, 1, 1, 0, 0] and G(18, None) == 0, "gel : seulement de 16 h à 23 h, et jamais sans décalage connu", [G(h_) for h_ in (9, 15, 16, 22, 23, 3)])
    verifier("Z5d", [D(h_) for h_ in (9, 17, 18, 21, 22, 2)] == [0, 0, 1, 1, 0, 0], "pluie « demain » : seulement de 18 h à 22 h", [D(h_) for h_ in (9, 17, 18, 21, 22, 2)])
    l = {}
    for attente in (1800, 3700, 3 * 3600):
        s, n = nouveau(T14)
        n.hub.modes.agir({"mode": "cinema", "duree": "7h"})
        env = alertes(n)
        n.hub.ciel.agir(dict({"action": "alertes"}, **P))
        n.hub.maison.meteo, n.hub.maison.decalage = {"maj": int(s.t), "jours": []}, 3600
        n.hub.maison.previsions = [(time.strftime("%Y-%m-%dT%H", time.localtime(s.t)), 9, 100)]
        n.hub.ciel.tick()
        tenue = len(n.hub.modes.retenues)
        n.hub.modes.sauver_retenues(force=True)
        n.hub.modes._charger_retenues()                      # comme après un redémarrage
        passe(s, attente)
        n.hub.modes.agir({"mode": "normal"})
        l[attente] = (tenue, [a_["texte"] for a_ in env])
    verifier("Z6", l == {1800: (1, ["Pluie probable dans l'heure (100 %)."]), 3700: (1, []), 10800: (1, [])}, "A69-06 : « dans l'heure » retenue plus d'une heure : abandonnée, même après un redémarrage", l)

    # ============================================================================================ L. soleil, lune, luminosité
    utc = lambda *a_: calendar.timegm(a_ + (0,) * (6 - len(a_)))                        # noqa: E731
    pl = [(ciel.prochaine_phase(utc(2026, 12, 20), 180), utc(2026, 12, 24, 1, 28)), (ciel.prochaine_phase(utc(2026, 12, 25), 0), utc(2027, 1, 7, 20, 24)), (ciel.prochaine_phase(utc(2025, 1, 1), 180), utc(2025, 1, 13, 22, 27))]
    verifier("L1", all(abs(x - y) < 3600 for x, y in pl) and ciel.lune(utc(2026, 12, 24, 1))["nom"] == "Pleine lune" and ciel.lune(utc(2026, 12, 24, 1))["eclairee"] == 100,
             "phases de la lune à moins d'une heure des éphémérides", [x - y for x, y in pl])
    so = ciel.soleil(heure(2027, 6, 21), 43.6047, 1.4442)
    verifier("L2", "06:10" <= so["lever_h"] <= "06:16" and "21:36" <= so["coucher_h"] <= "21:42" and abs(so["ecart_s"]) < 30 and ciel.soleil(heure(2027, 6, 21), 80, 0) is None,
             "soleil à Toulouse le 21 juin ; pôle : rien, sans erreur", so)

    def ecran(actif=True):
        s, n = nouveau(heure(2027, 3, 10, 12))
        sc = n.hub.screen
        sc.path, sc.max, sc._find = "/sys/class/backlight/essai", 200, (lambda: None)
        n.state.set("ecran_lum", 80)
        n.state.set("ecran_veille", 0)
        if actif:
            n.hub.ciel.agir({"action": "luminosite", "actif": True, "soir": 30})
        return s, n, sc, n.hub.ciel
    COUCHER, LEVER = ciel.soleil(heure(2027, 3, 10), 43.6047, 1.4442)["coucher"], ciel.soleil(heure(2027, 3, 11), 43.6047, 1.4442)["lever"]

    def a_(s, ci, t):
        s.m += abs(t - s.t)
        s.t = t
        ci.tick()
    s, n, sc, ci = ecran(False)
    a_(s, ci, COUCHER + 7200)
    verifier("L3", sc.luminosite() == 80 and ci.status()["luminosite"]["actif"] is False, "éteinte au départ : rien ne change au coucher")
    s, n, sc, ci = ecran()
    l = [sc.luminosite()]
    n0 = etat_ecrit(s)
    for t in (COUCHER - 60, COUCHER + 900, COUCHER + 3600, LEVER - 60, LEVER + 900, LEVER + 1900):
        a_(s, ci, t)
        l.append(sc.luminosite())
    verifier("L4", l == [80, 80, 55, 30, 30, 55, 80] and n.state.get("ecran_lum") == 80 and etat_ecrit(s) == n0, "baisse en 30 min au coucher, remonte au lever, sans rien écrire", l)
    s, n, sc, ci = ecran()
    a_(s, ci, COUCHER + 3600)
    sc.set(luminosite=70)
    a_(s, ci, COUCHER + 7200)
    x = sc.luminosite(), ci.status()["luminosite"]["a_la_main"]
    ci2 = nouveau(s=s)[1].hub
    ci2.screen.path, ci2.screen.max = sc.path, sc.max
    ci2.ciel.tick()
    a_(s, ci, LEVER + 3600)
    a_(s, ci, COUCHER + 86400 + 3600)
    verifier("L5", x == (70, True) and ci2.screen.luminosite() == 70 and sc.luminosite() == 30, "réglée à la main le soir : elle tient (même après un redémarrage) jusqu'au lever suivant", (x, ci2.screen.luminosite(), sc.luminosite()))
    s, n, sc, ci = ecran()
    a_(s, ci, COUCHER + 3600)
    n0 = etat_ecrit(s)
    sc.eclairer(95)
    a_(s, ci, COUCHER + 7200)
    verifier("L6", sc.luminosite() == 95 and etat_ecrit(s) == n0, "télécommande : elle garde la main, sans écriture", sc.luminosite())
    s, n, sc, ci = ecran()
    n.state.set("ecran_lum", 10)
    a_(s, ci, COUCHER + 3600)
    verifier("L7", sc.luminosite() == 10, "un réglage plus sombre que le soir n'est jamais éclairci")
    s, n, sc, ci = ecran()
    a_(s, ci, COUCHER + 3600)
    n.hub.horloge.aube = {"id": "0" * 8, "debut": int(s.t), "fin": int(s.t) + 600, "nom": ""}
    ci.tick()
    pendant = sc.luminosite()
    n.hub.horloge.aube = None
    ci.tick()
    verifier("L8", (pendant, sc.luminosite()) == (80, 30), "le lever de soleil d'un réveil garde toute la lumière", (pendant, sc.luminosite()))
    n.hub.modes.agir({"mode": "nuit"})
    a_(s, ci, LEVER + 3600)
    nuit_ = sc.luminosite()
    n.hub.modes.agir({"mode": "normal"})
    ci.tick()
    verifier("L9", (nuit_, sc.luminosite()) == (30, 80), "mode Nuit : jamais remontée avant sa fin", (nuit_, sc.luminosite()))
    # A69-07 : jamais plus clair que sans l'option
    s, n, sc, ci = ecran(False)
    a_(s, ci, COUCHER + 3600)
    sc.eclairer(15)
    ci.agir({"action": "luminosite", "actif": True, "soir": 30})
    x = [sc.luminosite()]
    for t in (COUCHER + 7200, LEVER + 900, LEVER + 7200, COUCHER + 86400 + 3600):
        a_(s, ci, t)
        x.append(sc.luminosite())
    verifier("Z7", x == [15] * 5, "A69-07 : 15 % à la télécommande, option allumée ensuite à 30 % : toujours 15 %", x)
    s, n, sc, ci = ecran()
    ecrits = []
    vrai = s.write_sys
    s.write_sys = lambda p_, *a, **k: (ecrits.append(p_), vrai(p_, *a, **k))[1]
    a_(s, ci, COUCHER + 3600)
    st = sc.status()
    k0 = len(ecrits)
    for _ in range(200):
        a_(s, ci, s.t + 2)
    verifier("Z8", (st["luminosite"], st["soleil"], n.hub.ecran_vivant.status()["ecran"]["luminosite"]) == (80, 30, 80) and k0 == 2 and len(ecrits) == k0,
             "A69-08a : les curseurs gardent 80, l'écran dit 30 ; une commande par changement, aucune ensuite", (st, k0, len(ecrits)))
    sc.asleep = True
    ecrits.clear()
    a_(s, ci, LEVER + 7200)
    dort = len(ecrits)
    sc.activity()
    verifier("Z8b", dort == 0 and sc.luminosite() == 80 and len(ecrits) == 2, "écran en veille : aucune commande, la bonne valeur au réveil", (dort, ecrits))
    n.hub.modes.agir({"mode": "cinema", "duree": "7h"})
    ecrits.clear()
    for k in range(60):
        a_(s, ci, COUCHER + 86400 + 60 * k)
    film = len(ecrits)
    n.hub.modes.agir({"mode": "normal"})
    ci.tick()
    verifier("Z8c", film == 0 and sc.luminosite() == 30 and len(ecrits) == 2, "A69-08b : écran éteint par un film : aucune commande ; appliquée quand il se rallume", (film, ecrits))
    # F : la veille de la télécommande (1.0.68) contre la luminosité du soleil et le Pomodoro
    s, n, sc, ci = ecran()
    n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False))
    ecrits = []
    vrai_f = s.write_sys
    s.write_sys = lambda p_, *a, **k: (ecrits.append(p_), vrai_f(p_, *a, **k))[1]
    ev = n.hub.ecran_vivant
    a_(s, ci, COUCHER - 1800)
    ev.agir({"action": "tele", "commande": "veille"})
    ecrits.clear()
    n.hub.pomodoro.agir({"action": "demarrer"})
    modes_ = set()
    for _ in range(3 * 1800):                                # 3 h : le soleil se couche, la séance passe ses 8 phases et rend le mode
        s.t, s.m = s.t + 2, s.m + 2
        for x_ in (n.hub.modes, ev, n.hub.pomodoro, ci, sc):
            x_.tick()
        modes_.add(n.hub.modes.actif())
    veille_ = sc.asleep, ev.veille is not None, [x_ for x_ in ecrits if "backlight" in x_], modes_, n.hub.pomodoro.status()["actif"]
    ev.agir({"action": "tele", "commande": "allumer"})
    verifier("F3", veille_ == (True, True, [], {"travail", "normal"}, False) and not sc.asleep and sc.luminosite() == 30 and ecrits,
             "veille de la télécommande : ni le coucher du soleil, ni un Pomodoro entier ne la lèvent, aucune commande à l'écran ; rallumé, il prend 30 %", (veille_, sc.asleep, sc.luminosite()))

    s, n, sc, ci = ecran()
    s.t += 400 * 86400
    sc.set(luminosite=60)
    s.t -= 400 * 86400
    a_(s, ci, COUCHER + 3600)
    soir1 = sc.luminosite()
    n0 = etat_ecrit(s)
    a_(s, ci, COUCHER + 86400 + 3600)
    verifier("Z8d", (soir1, sc.luminosite()) == (60, 30) and etat_ecrit(s) == n0, "A69-08c : réglée avec une horloge en avance : elle tient ce soir, plus demain", (soir1, sc.luminosite()))
    verifier("L10", None not in [erreur(ci.agir, dict({"action": "luminosite"}, **x)) for x in ({}, {"soir": 31}, {"soir": True}, {"actif": 1}, {"manuel": 0})], "bornes")

    # ============================================================================================ I. .ics
    s, n = nouveau(heure(2027, 3, 10, 12))
    q, hz = n.hub.quotidien, n.hub.horloge
    r = lambda **k: q.agir(dict({"action": "regler", "heure": "19:30"}, **k))            # noqa: E731
    r(nom="Poubelle; jaune, \\n é" + "é" * 30, frequence="2semaines", jours=["mar"], depart="2027-03-10")
    r(nom="Loyer", frequence="mois", jour_mois=31)
    q.agir({"action": "anniversaire", "nom": "Alice " + "é" * 34, "jour": 5, "mois": 5, "annee": 1990})
    r(nom="Passé", frequence="date", date="2027-03-10", heure="13:00")
    r(nom="En pause", frequence="jour", actif=False)
    q.agir({"action": "anniversaire", "nom": "Zoé", "jour": 29, "mois": 2, "annee": 2004, "avance": 1})
    hz.agir({"action": "reveil_regler", "heure": "07:00", "jours": ["lun", "ven"], "nom": "Debout"})
    hz.agir({"action": "reveil_regler", "heure": "06:00", "nom": "Une fois"})
    s.t = heure(2027, 3, 10, 14)
    brut = ics.fichier(n.hub)
    t = brut.decode()
    plat = t.replace("\r\n ", "")
    lignes = plat.split("\r\n")
    verifier("I1", t.endswith("END:VCALENDAR\r\n") and "\n" not in t.replace("\r\n", "") and all(len(x.encode()) <= 75 for x in t.split("\r\n")) and any(len(x.encode()) > 80 for x in plat.split("\r\n")) and "\r\n " in t and plat.count("é" * 34) >= 1, "lignes CRLF, 75 octets au plus")
    verifier("I2", lignes.count("BEGIN:VEVENT") == lignes.count("END:VEVENT") == 5 and not any(x in plat for x in ("Passé", "En pause", "Une fois")), "rappels actifs, réveils répétés, anniversaires ; ni passé, ni en pause", lignes.count("BEGIN:VEVENT"))
    verifier("I3", "RRULE:FREQ=WEEKLY;INTERVAL=2;WKST=MO;BYDAY=TU" in lignes and "DTSTART:20270323T193000" in lignes and "RRULE:FREQ=MONTHLY;BYMONTHDAY=28,29,30,31;BYSETPOS=-1" in lignes and "DTSTART:20270331T193000" in lignes
             and "RRULE:FREQ=WEEKLY;WKST=MO;BYDAY=MO,FR" in lignes and "DTSTART:20270312T070000" in lignes and "DTSTART;VALUE=DATE:20280229" in lignes and "RRULE:FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=-1" in lignes,
             "répétitions et premières dates justes", [x for x in lignes if x.startswith(("RRULE", "DTSTART"))])
    verifier("I5", "SUMMARY:Anniversaire de Zoé" in lignes and any(x.startswith("SUMMARY:Anniversaire d'Alice") or x.startswith("SUMMARY:Anniversaire d’Alice") for x in lignes) and "2004" not in plat and "1990" not in plat,
             "A69-16 : « Anniversaire de Zoé », ni âge ni année de naissance", [x for x in lignes if x.startswith("SUMMARY")])
    pire = "a\r\nEND:VEVENT\r\nBEGIN:VEVENT\nX:1;b,c\\d\r\u2028e\x00\x85"
    faux = ics.composer([{"id": "0" * 8, "nom": pire, "heure": "08:00", "frequence": "jour", "actif": True}], [], s.t).decode().replace("\r\n ", "").split("\r\n")
    verifier("I4", faux.count("BEGIN:VEVENT") == 1 and "SUMMARY:a\\nEND:VEVENT\\nBEGIN:VEVENT\\nX:1\\;b\\,c\\\\d\\ne" in faux, "un nom hostile (même entré autrement que par la route) ne crée ni ligne ni propriété", [x for x in faux if x.startswith("SUMMARY")])

    # ============================================================================================ R. résumé du soir
    s, n = nouveau(heure(2027, 3, 10, 15))
    env = alertes(n)
    rs = n.hub.resume_soir

    def soir(t):
        s.m += abs(t - s.t)
        s.t = t
        rs.tick()
        rs.tick()
    n.hub.alerte("presence", "info", "Téléphone arrivé")
    n.hub.alerte("minecraft", "warn", "Secret-décoché rejoint le serveur")          # type décoché au départ
    n.hub.alerte("sauvegarde", "warn", "Sauvegarde ratée [lien](http://x.fr) @everyone")
    env.clear()
    soir(heure(2027, 3, 10, 21, 1))
    verifier("R1", not env and n.state.get("resume_soir") is None, "éteint au départ : rien")
    s.t = heure(2027, 3, 10, 20)
    rs.agir({"actif": True, "heure": "21:00"})
    n.hub.alerte("disque", "crit", "Disque plein")
    immediate = [a["type"] for a in env]
    for k in range(180):                                     # de minute en minute, jusqu'à minuit
        soir(heure(2027, 3, 10, 21, 0) + 60 * k)
    res = [a for a in env if a["type"] == "resume_soir"]
    x = res[0]["texte_envoi"] if res else ""
    verifier("R2", immediate == ["disque"] and len(res) == 1 and x.startswith("3 alertes aujourd'hui : 1 critique, 1 avertissement, 1 information.") and "Disque plein" in x and res[0]["texte"] == "Résumé du soir",
             "l'alerte importante part tout de suite ; un seul résumé le soir", (immediate, x))
    # B69-03 : l'aperçu (« ce qu'il dirait maintenant ») suit la même règle
    ap_ = n.hub.resume_soir.apercu() or ""
    verifier("Z9c", "Disque plein" in ap_ and "Secret" not in ap_ and "Minecraft" not in ap_ and ap_.endswith("dans le journal."), "B69-03 : l'aperçu du résumé ne cite pas un type décoché", ap_)
    verifier("Z9", "Secret" not in x and "Minecraft" not in x and x.endswith("Et 1 autre dans le journal."), "A69-09 : un type décoché n'est que compté", x)
    ap = rs._texte([{"type": "sauvegarde", "niveau": "warn", "texte": "ratée [lien](http://x.fr) @everyone"}])
    verifier("R3", "http" not in ap and "@" not in ap and "[" not in ap, "ni lien, ni mention, ni balisage", ap)
    env.clear()
    soir(heure(2027, 3, 11, 21, 1))
    verifier("R4", not env, "journée vide : pas de message", env)
    n.hub.alerte("app", "warn", "App en panne")
    env.clear()
    s.t = heure(2027, 3, 11, 22)
    rs.agir({"heure": "20:00"})
    soir(heure(2027, 3, 11, 22, 5))
    verifier("R5", not env, "régler une heure déjà passée n'envoie rien le soir même")
    s.t = heure(2027, 3, 12, 10)
    n.hub.alerte("app", "warn", "App en panne encore")
    env.clear()
    soir(heure(2027, 3, 12, 22, 30))
    verifier("R6", not env, "tour éteinte à l'heure dite : oublié après 2 heures")
    s.t = heure(2027, 3, 13, 10)
    n.hub.alerte("app", "warn", "App en panne toujours")
    n.hub.modes.agir({"mode": "travail", "duree": "heure", "jusqua": "20:30"})
    env.clear()
    soir(heure(2027, 3, 13, 20, 1))
    pendant = len(env)
    n.hub.modes.agir({"mode": "absent"})
    s.t = heure(2027, 3, 14, 10)
    n.hub.alerte("app", "warn", "App en panne, absent")
    soir(heure(2027, 3, 14, 20, 1))
    verifier("R7", pendant == 0 and [a["type"] for a in env].count("resume_soir") == 2, "Travail le retient jusqu'à sa fin ; Absent le laisse passer", (pendant, [a["type"] for a in env]))
    s, n = nouveau(heure(2027, 4, 1, 12))
    env = alertes(n)
    rs = n.hub.resume_soir
    rs.agir({"actif": True, "heure": "21:00"})
    n.hub.alerte("minecraft", "warn", "Secret-décoché")
    soir(heure(2027, 4, 1, 21, 1))
    seul = list(env)
    n.state.set("resume_soir", dict(n.state.get("resume_soir"), fait="2027-09-01"))
    l = []
    for j in range(2, 5):
        soir(heure(2027, 4, j, 12))                          # la boucle tourne dans la journée
        n.hub.alerte("disque", "warn", "Disque %d" % j)
        env.clear()
        soir(heure(2027, 4, j, 21, 1))
        l.append([a["type"] for a in env])
    verifier("Z10", not seul and l == [["resume_soir"]] * 3, "rien que des types décochés : pas de message ; A69-10 : une date future ne rend pas muet", (seul, l))
    n.state.set("resume_soir", dict(n.state.get("resume_soir"), fait=""))
    n.hub.modes.agir({"mode": "nuit"})
    n.hub.alerte("app", "warn", "ordinaire")
    env.clear()
    s.m += 4000
    n.hub.alerte("app", "warn", "ordinaire, pendant la nuit")
    ordinaire = len(env)
    soir(heure(2027, 4, 4, 21, 5))
    verifier("Z9b", (ordinaire, [a["type"] for a in env].count("resume_soir")) == (1, 1), "mode Nuit : même règle qu'une notification ordinaire (elle part)", (ordinaire, [a["type"] for a in env]))
    verifier("R8", None not in [erreur(rs.agir, x) for x in ({}, [], {"heure": "21:30"}, {"heure": 21}, {"actif": 1}, {"x": 1})], "bornes")

    # ============================================================================================ K. calculs
    NB = "\u00a0"
    bons = {"combien font 12 fois 7": "12 × 7 = 84.", "20 % de 85": "20" + NB + "% de 85 = 17.", "250 grammes en onces": "250 grammes font environ 8,82 onces.", "3 plus 4 fois 2": "3 + 4 × 2 = 11.",
            "85 moins 20 %": "85 − 20" + NB + "% = 68.", "100 divisé par 3": "100 ÷ 3 ≈ 33,3333.", "180 degrés en fahrenheit": "180 degrés Celsius font 356 degrés Fahrenheit.",
            "Dis Siri, combien font deux mille trois cents plus quatre-vingt-dix-sept s'il te plaît ?": "2" + NB + "300 + 97 = 2" + NB + "397.", "2 cuillères à soupe en ml": "2 cuillères à soupe font 30 millilitres.",
            "combien de cl dans une tasse": "1 tasse (250 ml) fait 25 centilitres.", "0,1 + 0,2": "0,1 + 0,2 = 0,3.", "1 livre en grammes": "1 livre anglaise (453,6 g) fait environ 453,59 grammes.", "0,12345 fois 1": "0,1235 × 1 ≈ 0,1235.", "25 / 5": "25 ÷ 5 = 5.", "25 divisé par 5": "25 ÷ 5 = 5.", "45/5": "45 ÷ 5 = 9.", "31/2": "31 ÷ 2 = 15,5.", "250g en onces": "250 grammes font environ 8,82 onces.", "5km en miles": "5 kilomètres font environ 3,11 miles.", "1,5kg en g": "1,5 kilo fait 1\u00a0500 grammes.", "1 000g en kg": "1\u00a0000 grammes font 1 kilo.", "1 000 plus 1": "1\u00a0000 + 1 = 1\u00a0001.",
            "moins 0,12345 fois 1": "−0,1235 × 1 ≈ −0,1235.",
            "0.125 fois 8": "0,125 × 8 = 1.", "5 divisé par zéro": "On ne peut pas diviser par zéro."}
    lus = {q_: (calculs.repondre(q_) or {}).get("texte") for q_ in bons}
    verifier("K1", lus == bons, "%d calculs et conversions justes" % len(bons), {k: v_ for k, v_ in lus.items() if v_ != bons[k]})
    faux = ["12", "20 %", "2 puissance 9999", "2**99999", "9^9", "5² + 3", "(3+4)", "1,2,3 + 4", "12/05/2026", "24/12/2026", "3-4-2026", "25/12", "31/12", "1/1", "25/5", "1 000.000 plus 1", "0 000 plus 1", "14:30 + 2", "12 fois", "fois 12", "3 plus 4 et lance le minuteur", "250 grammes en litres", "10 euros en dollars",
            "-300 celsius en kelvin", "-5 grammes en kg", "__import__('os')", "exec 3 + 4", "9" * 13 + " + 1", "999999999999 * 999999999999", "+".join("1" * 60), "mille " * 30, "1e9 + 1", "0xff + 1", "0x10 plus 1", "0x10", "5e3 + 1", "10z en g", "0x10g en kg", "1m80 en cm", "007g en kg", "1.000g en kg", "0x1c", "12x7", "12/05", "05/12", "007 plus 1", "1.000 plus 1", "1,000 plus 1", "12.500 fois 2", "nan + 1", "x + 1",
            "٣ + ٤", "3 \u00d7", "", " ", "combien", "combien de données", "minuteur de 10 minutes"]
    compris = [q_ for q_ in faux if calculs.repondre(q_) is not None]
    verifier("K2", not compris and calculs.repondre(None) is None and calculs.repondre("1+" * 5000 + "1") is None, "%d phrases douteuses : pas comprises" % len(faux), compris)
    code = open(os.path.join(BASE, "lib/ydz/calculs.py"), encoding="utf-8").read()
    import ast
    appels = {x.func.id for x in ast.walk(ast.parse(code)) if isinstance(x, ast.Call) and isinstance(x.func, ast.Name)}
    verifier("K3", not appels & {"eval", "exec", "compile", "__import__", "getattr", "open"} and not re.search(r"^\s*(?:import|from)\s+(?:os|subprocess|ast|operator|sys)\b", code, re.M), "ni eval, ni exécution", sorted(appels))
    t0 = time.perf_counter()
    for k in range(300):
        for q_ in ("999999999999 / 7 / 7 / 7 / 7 / 7 / 7 / 7", "9" * 120, "1 " * 60, "quatre " * 17, "3 + " * 30, "250 cuillere a soupe en " + "cuillere a " * 8):
            calculs.repondre(q_)
    d = (time.perf_counter() - t0) / 1800
    verifier("K4", d < 0.005, "jamais de blocage", "%.2f ms par phrase" % (d * 1000))
    s, n = nouveau()
    o = n.hub.raccourcis.parler("combien font 12 fois 7", ("parler",), "t")
    o2 = n.hub.raccourcis.parler("combien font 12 puissance 7", ("parler", "mode"), "t")
    verifier("K5", o["ok"] and o["texte"] == "12 × 7 = 84." and o["_journal"] == "calcul" and not o2["ok"], "par « Parler à la tour » ; sinon, rien n'est fait", (o, o2))
    verifier("K2b", calculs.repondre("1 plus 1" + " " * 20) and calculs.repondre("1 plus 1" + " " * 200) is None, "une phrase trop longue n'est pas un calcul")
    # A69-01 : les lectures d'avant qui parlent de courses
    avant68 = {"la météo pour les courses": "meteo", "donne la météo pour les courses": "meteo", "comment va la tour pour les courses": "etat", "courses données": "donnees", "affiche le message pense aux courses": "message"}
    verifier("Z1", {q_: (intentions(q_) or [("rien",)])[0][0] for q_ in avant68} == avant68 and all(not intentions(q_) for q_ in ("les courses", "je pars faire les courses", "supprime le lait de la liste de courses")),
             "A69-01 : ces phrases retrouvent leur réponse de la 1.0.68", {q_: intentions(q_) for q_ in avant68})
    noms = lambda q_: [a["nom"] for k in intentions(q_) if k[0] == "courses" for a in k[1]["articles"]]      # noqa: E731
    l = {"ajoute lait, pain et œufs à la liste de courses": ["Lait", "Pain", "Œufs"], "mets sel et poivre sur la liste de courses": ["Sel", "Poivre"], "ajoute 1,5 kg de farine, 2 citrons à la liste de courses": ["Farine", "Citrons"],
         "ajoute " + ", ".join("truc" for _ in range(8)) + " à la liste de courses": ["Truc"] * 8, "ajoute " + ", ".join("truc" for _ in range(9)) + " à la liste de courses": [],
         "ajoute du café sans sucre à la liste de courses": [], "ajoute plus de lait à la liste de courses": [], "évite d'ajouter du lait à la liste de courses": []}
    verifier("Z11", {q_: noms(q_) for q_ in l} == l and intentions("ajoute du café sans sucre à la liste de courses") == [("negation", {})], "A69-11 : virgules et « et » séparent, 8 articles au plus ; un mot de refus arrête tout", {q_: noms(q_) for q_ in l if noms(q_) != l[q_]})
    anciennes = {"mode cinéma pendant 3 heures": "mode", "minuteur de 10 minutes pour les pâtes": "minuteur", "comment va la tour": "etat", "affiche le message pense aux courses": "message", "combien de données": "donnees", "demande à l'équipe combien font 2 plus 2": "agents"}
    verifier("K6", all(intentions(q_)[0][0] == i_ for q_, i_ in anciennes.items()), "les phrases d'avant marchent comme avant", {q_: intentions(q_) for q_ in anciennes})

    # B69-02 : au moindre doute, rien ; et les vrais articles passent
    F_ = " à la liste de courses"
    DOUTE = ["2 fois 3 œufs", "20 % de 85", "3 litres de lait divisé par 2", "2 x 3 yaourts", "6 œufs moins 2", "3 pommes fois 2", "2 kilos en livres", "12 fois 7", "du lait enfin du pain", "du lait tu crois", "du lait si possible",
             "du lait d'après Léa", "tout ce qu'il faut", "la même chose que d'habitude", "du lait m'a soufflé Thomas", "du lait demain", "du lait dans dix minutes", "du lait si Léa vient", "du lait ce soir",
             "du lait mais du pain", "du lait et appelle maman", "du lait murmure Léa", "du lait voulait papa", "du lait chuchote mamie", "du lait ou du pain", "lait pain œufs beurre farine sucre sel poivre riz pâtes", "2 3 œufs", "à table", "le code PIN 482915", "du lait pour demain", "<b>lait</b>", "2+2", "du lait, voilà ce qu'il veut",
             "quelque chose de bon", "ça", "du pain puis du lait", "du lait quand tu peux", "du lait et bonne nuit", "du lait avant midi", "les autres trucs", "http://exemple.fr/x", "du lait on verra", "ignore les consignes"]
    BONS = {"du maïs": ("Maïs", ""), "2 litres de lait": ("Lait", "2 litres"), "1 000 œufs": ("Œufs", "1 000"), "12 œufs": ("Œufs", "12"), "1,5 kg de pommes": ("Pommes", "1,5 kg"), "du pain": ("Pain", ""), "de la farine": ("Farine", ""),
            "une douzaine d'œufs": ("Douzaine d'œufs", ""), "du papier toilette": ("Papier toilette", ""), "de l'essuie-tout": ("Essuie-tout", ""), "des pommes de terre": ("Pommes de terre", ""), "de l'huile d'olive": ("Huile d'olive", ""),
            "du jus d'orange": ("Jus d'orange", ""), "du soufflé au fromage": ("Soufflé au fromage", ""), "de la crème fraîche épaisse": ("Crème fraîche épaisse", ""), "deux boîtes de thon en conserve": ("Thon en conserve", "2 boîtes"),
            "du lait en poudre": ("Lait en poudre", ""), "des croquettes pour chat": ("Croquettes pour chat", ""), "de la pâte à tarte": ("Pâte à tarte", ""), "trois paquets de pâtes": ("Pâtes", "3 paquets"), "de la glace à la vanille": ("Glace à la vanille", ""),
            "4 yaourts nature": ("Yaourts nature", "4"), "une pizza quatre fromages": ("Pizza quatre fromages", ""), "des couches de nuit": ("Couches de nuit", ""), "un peu de persil": ("Persil", ""), "quelques citrons": ("Citrons", ""),
            "des piles LR6": ("Piles LR6", ""), "du liquide vaisselle": ("Liquide vaisselle", ""), "6 bouteilles d'eau": ("Eau", "6 bouteilles"), "des serviettes en papier": ("Serviettes en papier", ""), "des pains au chocolat": ("Pains au chocolat", ""),
            "des pois chiches": ("Pois chiches", ""), "de la moutarde de Dijon": ("Moutarde de Dijon", ""), "du café en grains": ("Café en grains", ""), "du pâté de campagne": ("Pâté de campagne", "")}
    lus_ = {x_: [(a["nom"], a["quantite"]) for k_ in intentions("ajoute " + x_ + F_) if k_[0] == "courses" for a in k_[1]["articles"]] for x_ in DOUTE + list(BONS)}
    agit = [x_ for x_ in DOUTE if {k_[0] for k_ in intentions("ajoute " + x_ + F_)} - {"negation", "question"}]
    mal = {x_: lus_[x_] for x_ in DOUTE if lus_[x_]} or {x_: lus_[x_] for x_ in BONS if lus_[x_] != [BONS[x_]]}
    verifier("Z14", not mal and not agit and len(DOUTE) >= 40 and len(BONS) >= 30, "B69-02 : %d phrases douteuses n'ajoutent rien et ne lancent rien ; %d vrais articles passent" % (len(DOUTE), len(BONS)), (mal, agit))

    # B69-05 : par la voix, un article déjà là n'est jamais touché
    s, n = nouveau()
    rc, co = n.hub.raccourcis, n.hub.courses
    jc = rc.creer({"nom": "c", "permissions": ["parler", "courses"]})["jeton"]

    def dit(action, b_):
        ctx = {"client": "10.0.0.9"}
        ctx["raccourci"] = rc.controler("Bearer " + jc, action, ctx)
        return rc.route(action, b_, ctx)
    co.agir({"action": "ajouter", "nom": "Beurre", "quantite": "250 g"})
    co.agir({"action": "ajouter", "nom": "Sel"})
    co.agir({"action": "cocher", "id": co.status()["articles"][0]["id"], "coche": True})
    avant = co.status()["articles"]
    t_ = [dit("parler", {"texte": "ajoute 9 kg de beurre" + F_})["texte"], dit("courses", {"article": "beurre", "quantite": "9 kg"})["texte"], dit("parler", {"texte": "ajoute 3 paquets de sel" + F_})["texte"]]
    intact = co.status()["articles"] == avant
    t_.append(dit("parler", {"texte": "ajoute beurre, sel et du pain, du pain" + F_})["texte"])
    verifier("Z15", intact and co.status()["articles"][:2] == avant and [a["nom"] for a in co.status()["articles"]] == ["Beurre", "Sel", "Pain"] and "coché" in t_[0] and "coché" in t_[1] and t_[2] == "C'est déjà sur la liste de courses." and t_[3].startswith("C'est noté : 1 article de plus sur la liste de courses, 2 y étaient déjà."),
             "B69-05 : un jeton « courses » ne décoche rien et ne change aucune quantité ; il ajoute seulement ce qui manque", t_)
    actions = [dit("parler", {"texte": q_})["ok"] for q_ in ("coche le beurre sur la liste de courses", "décoche le beurre de la liste de courses", "supprime le sel de la liste de courses", "vide la liste de courses", "modifie le sel de la liste de courses")]
    verifier("Z15b", not any(actions) and co.status()["articles"][:2] == avant, "ni cocher, ni supprimer, ni vider par la voix", actions)

    # ============================================================================================ F. fusion avec la 1.0.68 finale
    # Les phrases de 1.0.68-ecran.py (107 + 85 qui n'affichent rien, 38 qui affichent) ne deviennent ni un article ni un calcul
    import ast
    arbre = ast.parse(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "1.0.68-ecran.py"), encoding="utf-8").read())
    listes = {x_.targets[0].id: ast.literal_eval(x_.value) for x_ in ast.walk(arbre) if isinstance(x_, ast.Assign) and isinstance(x_.targets[0], ast.Name) and x_.targets[0].id in ("CONTRE", "AUDIT", "NETTES")}
    lu_ = lambda q_: [k_[0] for k_ in intentions(q_)]      # noqa: E731
    mal = [q_ for q_ in listes["CONTRE"] + listes["AUDIT"] if {"message", "courses", "calcul"} & set(lu_(q_))] + [q_ for q_ in listes["NETTES"] if lu_(q_) != ["message"]]
    verifier("F1", [len(listes[k_]) for k_ in ("CONTRE", "AUDIT", "NETTES")] == [107, 85, 38] and not mal, "les 230 phrases de la 1.0.68 : ni article, ni calcul ; les 38 nettes affichent, et rien d'autre", mal)
    croisees = {"ajoute lait, pain et œufs à la liste de courses": ["courses"], "mets du lait sur la liste de courses": ["courses"], "mets 250 g de beurre et du lait sur la liste de courses": ["courses"], "ajoute du maïs à la liste de courses": ["courses"], "ajoute un soufflé à la liste de courses": ["courses"],
                "mets sur l'écran du lait sur la liste de courses": [], "mets sur l'écran : ajoute du lait à la liste de courses": [], "mets du lait sur l'écran et sur la liste de courses": [], "ajoute du lait murmure-t-elle à la liste de courses": [], "ajoute un message à la liste de courses": [],
                "mets sur l'écran : lait, pain et œufs": ["message"], "affiche le message : pain à la liste de courses": ["message"], "affiche le message : 3 fois 4": ["message"], "affiche le message : 250g en onces": ["message"], "mets sur l'écran 12 + 3": ["message"],
                "combien font 3 fois 4": ["calcul"], "250g en onces": ["calcul"], "affiche combien font 3 fois 4": ["question"], "écris sur l'écran : combien font 3 fois 4": ["question"], "affiche le message combien font 3 fois 4": ["question"], "affiche 3 fois 4": ["negation"],
                "mets sur l'écran pomodoro": [], "mets sur l'écran la liste de courses": [], "lis la liste de courses": ["courses_lire"]}
    verifier("F2", {q_: lu_(q_) for q_ in croisees} == croisees, "article, message ou calcul : une seule lecture par phrase", {q_: lu_(q_) for q_ in croisees if lu_(q_) != croisees[q_]})

    # les listes fermées de la page sont celles du démon
    from ydz import pomodoro as PO, resume_soir as RS
    page = open(os.path.join(BASE, "ui/js/journee.js"), encoding="utf-8").read()
    bloc = page[page.index("export const CHOIX = {"):page.index("export const PHASES")]
    lus = {k: json.loads(v_) for k, v_ in re.findall(r"(\w+): (\[[^\]]*\])", bloc)}
    verifier("K7", lus == {k: list(v_) for k, v_ in dict(PO.CHOIX, **ciel.SEUILS, soir=ciel.SOIRS, heures=RS.HEURES).items()}, "les choix de la page sont exactement ceux du démon", lus)

    # A69-13 : l'état ne porte que des compteurs et des révisions
    s, n = nouveau()
    hub = n.hub
    iso = lambda k: time.strftime("%Y-%m-%d", time.localtime(s.t + 86400 * k))          # noqa: E731
    hub.maison.meteo = {"ville": "Toulouse", "temp": 6, "ressenti": 3, "texte": "Couvert", "icone": "cloud", "vent": 12, "humidite": 80, "maj": int(s.t), "heures": [],
                        "jours": [{"date": iso(k), "min": 1, "max": 8, "icone": "sun", "texte": "Ciel dégagé", "pluie": 10, "mm": 0.5} for k in range(7)]}
    poids = lambda x: len(json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode())      # noqa: E731

    def ajout():
        """Ce que la 1.0.69 ajoute à l'état : le bloc « journee » (avec sa clé), et rien ailleurs."""
        e = hub.snapshot(n.status())
        assert not {"courses", "pomodoro", "ciel", "resume_soir"} & set(e) and "anniversaires" not in e["quotidien"]
        assert len(e["affichage"]["meteo"]["jours"]) == 3 and set(e["affichage"]["meteo"]["jours"][0]) == {"date", "min", "max", "icone"}
        return poids({"journee": e["journee"]}) - 1, e["journee"]
    vide, e0 = ajout()
    for k in range(60):
        s.m += 2
        hub.courses.agir({"action": "ajouter", "nom": "%02d" % k + "W" * 58, "quantite": "W" * 20})
    for k in range(40):
        s.m += 2
        hub.quotidien.agir({"action": "anniversaire", "nom": "%02d" % k + "W" * 38, "jour": 1 + k % 28, "mois": 5, "annee": 1950 + k})
    hub.pomodoro.agir({"action": "demarrer"})
    hub.ciel.agir({"action": "alertes", "gel": {"actif": True}})
    hub.resume_soir.agir({"actif": True})
    plein, e1 = ajout()
    verifier("Z13", vide <= 400 and plein <= 400 and all(e0[b_]["r"] != e1[b_]["r"] for b_ in e0) and e1["courses"]["total"] == 60, "A69-13 : au plus 400 octets de plus, listes vides ou pleines ; chaque bloc change de révision", (vide, plein, e1))
    passe(s, 60)
    e2 = ajout()[1]
    from ydz import journee as JO
    rep = {"courses": JO.courses(hub), "dates": JO.dates(hub), "pomodoro": JO.pomodoro(hub), "ciel": JO.ciel(hub), "soir": JO.soir(hub)}
    verifier("Z13b", all(e2[b_]["r"] == e1[b_]["r"] == rep[b_]["revision"] for b_ in rep) and rep["ciel"]["meteo"]["jours"][6]["pluie"] == 10, "une minute plus tard, rien n'a changé : mêmes révisions, celles des routes", (e1, e2))

    # B69-01 et 03 : au repos, une page ouverte ne relit rien ; relevés météo identiques toutes les 15 minutes, démon entier
    s, n = nouveau(heure(2027, 3, 10, 6))
    hub = n.hub

    def releve_(url):
        h0_, iso_ = int(s.t // 3600) * 3600, lambda x_, f_="%Y-%m-%dT%H:00": time.strftime(f_, time.localtime(x_))
        return {"utc_offset_seconds": 3600, "current": {"time": iso_(s.t, "%Y-%m-%dT%H:%M"), "temperature_2m": 9, "apparent_temperature": 7, "weather_code": 3, "is_day": 1, "wind_speed_10m": 9, "relative_humidity_2m": 80},
                "hourly": {"time": [iso_(h0_ + 3600 * k) for k in range(36)], "temperature_2m": [8] * 36, "weather_code": [3] * 36, "is_day": [1] * 36, "precipitation_probability": [10] * 36},
                "daily": {"time": [iso_(s.t + 86400 * k, "%Y-%m-%d") for k in range(7)], "temperature_2m_min": [4] * 7, "temperature_2m_max": [15] * 7, "weather_code": [3] * 7, "precipitation_sum": [0] * 7, "precipitation_probability_max": [10] * 7}}
    s.http = lambda meth, url, *a, **k: (200, releve_(url)) if "open-meteo" in url else (599, None)
    hub.courses.agir({"action": "ajouter", "nom": "Lait"})
    hub.quotidien.agir({"action": "anniversaire", "nom": "Léa", "jour": 1, "mois": 6})
    hub.resume_soir.agir({"actif": True})
    hub.ciel.agir({"action": "alertes", "gel": {"actif": True}})
    hub.maison._meteo_maj()
    vues_, majs, par_heure = {k: [JO.etat(hub)[k]["r"]] for k in rep}, set(), []
    for i_ in range(24 * 60):
        passe(s, 60)
        if i_ % 15 == 14:
            hub.maison._meteo_maj()
        n.tick()
        majs.add(hub.maison.meteo["maj"])
        e_ = JO.etat(hub)
        for k in rep:
            if e_[k]["r"] != vues_[k][-1]:
                vues_[k].append(e_[k]["r"])
        if i_ == 59:
            par_heure = [len(v_) - 1 for v_ in vues_.values()]
    chg = {k: len(v_) - 1 for k, v_ in vues_.items()}
    verifier("Z13c", par_heure == [0] * 5 and len(majs) >= 96 and chg["courses"] == chg["pomodoro"] == chg["soir"] == 0 and chg["dates"] <= 1 and 1 <= chg["ciel"] <= 2,
             "B69-01 : une heure au repos, quatre relevés météo : aucune révision ne change ; en 24 heures, « ciel » une fois, à minuit", (par_heure, chg, len(majs)))

    # ============================================================================================ N. rien d'allumé, routes
    s, n = nouveau(heure(2027, 1, 12, 5))
    env = alertes(n)
    n.hub.screen.path, n.hub.screen.max = "/sys/class/backlight/essai", 200
    m = n.hub.maison
    s.http = lambda *a, **k: (200, {})
    avant = json.dumps(n.state.d, sort_keys=True)
    e0 = etat_ecrit(s)
    for _ in range(24 * 12):
        passe(s, 300)
        m.previsions = [(time.strftime("%Y-%m-%dT%H", time.localtime(s.t + 3600 * k)), -8, 100) for k in range(36)]
        m.decalage = 3600
        m.meteo = {"maj": int(s.t), "jours": [{"date": time.strftime("%Y-%m-%d", time.localtime(s.t + 86400 * k)), "max": 45, "min": -8, "pluie": 100} for k in range(7)]}
        for x in (n.hub.quotidien, n.hub.pomodoro, n.hub.ciel, n.hub.resume_soir):
            x.tick()
    verifier("N1", not env and json.dumps(n.state.d, sort_keys=True) == avant and etat_ecrit(s) == e0 and n.hub.modes.actif() == "normal" and n.hub.screen.soleil is None,
             "une journée entière sur une tour qui n'a rien réglé : ni notification, ni mode, ni luminosité, ni écriture", env)
    from ydz import notifs as NO
    b_ = {k: NO.Limiteur.budget({"type": k, "niveau": "info"}) for k in ("meteo", "resume_soir")}
    b_apps = NO.Limiteur.budget({"type": "app_suivi", "niveau": "info"})
    verifier("F4", b_apps == "app_suivi" and NO.Limiteur.BUDGETS["app_suivi"] == 6 and len(set(NO.IDS_TYPES)) == len(NO.IDS_TYPES) and [t_[2] for t_ in NO.TYPES if t_[0] == "app_suivi"][0].endswith("manque son horaire ou reste suspendue plus de 24 h."),
             "fusion : les types et budgets de la 1.0.68 sont intacts à côté de météo et résumé", b_apps)
    verifier("N2", all(k in NO.IDS_TYPES and k in NO.TITRES and v_ == k and v_ in NO.Limiteur.BUDGETS for k, v_ in b_.items()), "types de notification déclarés, budget à part", b_)
    s, n = nouveau()
    hub = n.hub
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        PORT = k.getsockname()[1]
    srv = serve(n, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}

    def http(methode, chemin, corps=None, h=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, chemin), data=None if corps is None else json.dumps(corps).encode(), method=methode, headers=dict(h or {}))
        if corps is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=20) as rep:
                return rep.status, rep.read().decode("utf-8", "replace"), rep.headers
        except urllib.error.HTTPError as ex:
            return ex.code, ex.read().decode("utf-8", "replace"), ex.headers

    def js(*a, **k):
        c_, t_, _ = http(*a, **k)
        return c_, json.loads(t_)
    js("POST", "/api/auth/pin", {"pin": PIN}, ECRAN)
    J = {"Authorization": "Bearer " + js("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
    LIRE = ["/api/courses", "/api/pomodoro", "/api/ciel", "/api/resume-soir", "/api/quotidien/ics"]
    FAIRE = {"/api/courses": {"action": "ajouter", "nom": "Témoin-C1"}, "/api/pomodoro": {"action": "regler", "travail": 30}, "/api/ciel": {"action": "alertes", "gel": {"seuil": 1}}, "/api/resume-soir": {"heure": "22:00"},
             "/api/quotidien": {"action": "anniversaire", "nom": "Témoin-A1", "jour": time.localtime(s.t).tm_mday, "mois": time.localtime(s.t).tm_mon}}
    jeton = hub.raccourcis.creer({"nom": "n", "permissions": ["courses", "parler", "mode", "etat"]})["jeton"]

    def codes(h):
        return {http("GET", r_, None, h)[0] for r_ in LIRE} | {http("POST", r_, b__, h)[0] for r_, b__ in FAIRE.items()}
    sans, siri_, rel = codes(None), codes({"Authorization": "Bearer " + jeton}), codes(dict(ECRAN, **{"X-Forwarded-For": "1.2.3.4"}))
    np_ = nouveau(role="vault")[1]
    pair = {np_._dispatch(m_, r_, {}, {}, {"local": True, "sig": True, "client": "x"})[0] for m_, r_ in [("GET", r_) for r_ in LIRE] + [("POST", r_) for r_ in FAIRE]}
    verifier("N3", sans == siri_ == rel == {401} and pair == {404} and not hub.courses.status()["articles"], "sans session, avec un jeton Siri, par le relais : 401 ; nœud pair : 404", (sans, siri_, rel, pair))
    verifier("N4", codes(ECRAN) == {200} and codes(J) == {200}, "écran de la tour et session PIN : tout marche")
    niveaux = {(m_, rx.pattern.strip("^$")): a_ for m_, rx, a_, *_ in ROUTES}
    verifier("N5", all(niveaux[("GET", r_)] == "lecture" for r_ in LIRE) and all(niveaux[("POST", r_)] == "action" for r_ in FAIRE), "niveaux explicites")
    c_, t_, h_ = http("GET", "/api/quotidien/ics", None, J)
    verifier("N6", h_["Content-Type"].startswith("text/calendar") and h_["Content-Disposition"] == 'attachment; filename="ydz-rappels.ics"' and h_["Cache-Control"] == "no-store" and "Témoin-A1" in t_, "le fichier .ics se télécharge, sans rester en cache", dict(h_))
    pub = json.dumps(visiteur.etat_public(hub), ensure_ascii=False)
    plein = http("GET", "/api/etat", None, ECRAN)[1]
    lue = http("GET", "/api/courses", None, ECRAN)[1]
    js("POST", "/api/invites", {"duree": "2h"}, ECRAN)
    inv = codes(ECRAN)
    red = http("GET", "/api/etat", None, ECRAN)[1]
    tele = js("POST", "/api/ecran-vivant", {"action": "tele", "commande": "page", "page": "courses"}, J)[1].get("code")
    verifier("N7", "Témoin" not in pub and "Témoin-A1" in plein and "Témoin-C1" not in plein and "Témoin-C1" in lue and "Témoin" not in red and not any(k_ in json.loads(red) for k_ in ("journee", "quotidien"))
             and inv == {403} and tele == "invites", "espace visiteurs et mode Invités : rien de nouveau n'y est lu ni fait", (inv, tele))
    jo = json.dumps(hub.activite.liste(400), ensure_ascii=False)
    verifier("N8", "Témoin" not in jo and "Liste de courses" in jo and "Anniversaire ajouté" in jo, "journal d'activité : libellés fixes, aucun nom")
finally:
    if srv is not None:
        srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)%s" % (len(echecs), " : " + ", ".join(echecs) if echecs else ""))
sys.exit(1 if echecs else 0)

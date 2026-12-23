#!/usr/bin/env python3
"""Régression 1.0.68 — écran vivant : messages, télécommande, carrousel, veilleuse, tableau, mode Invités, carte Wi-Fi.

    python3 securite/regression/1.0.68-ecran.py [dossier src]

Démon simulé EN MÉMOIRE (horloges murale et monotone fausses, port libre de 127.0.0.1), jamais ydzd --sim. Vérifie :
  M  messages : bornes, textes hostiles, file, durées, nuit, veille, réveil sous session PIN et limité, alerte critique, journal ;
  T  télécommande : liste fermée, présence de l'écran, veille et réveil, luminosité volatile, AUCUNE écriture ;
  V  veilleuse : bornes, nuit, hors des rallumages, horloge qui saute, AUCUNE écriture ;
  R  réglages (carrousel, économiseur) ;  B  tableau (post-it, comptes à rebours, favoris), horloge qui saute, état abîmé ;
  S  Siri : permissions décochées par défaut, un message par minute, jamais de réveil, phrases qui n'affichent rien ;
  W  carte Wi-Fi : le mot de passe cherché dans toutes les réponses GET, le flux, le diagnostic, le journal ; fenêtre ;
  I  mode Invités : ce que l'écran seul reçoit, ce qu'il peut faire, sortie sous code ;  N  niveaux des routes.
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
TMP = tempfile.mkdtemp(prefix="ydz-1068-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import invites as INV           # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import photos as PH             # noqa: E402
from ydz import qr                       # noqa: E402
from ydz import sauvegarde as SA         # noqa: E402
from ydz import tableau as TB            # noqa: E402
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


srv = None
try:
    # ============================================================================================ M. messages
    s, n = nouveau()
    ev = n.hub.ecran_vivant
    m = lambda **k: ev.agir(dict({"action": "message"}, **k), client="t")                # noqa: E731
    e, p = m(texte="À table !")
    verifier("M1", p["affiche"] and e["message"]["texte"] == "À table !" and e["message"]["fin"] - int(s.t) in (299, 300, 301),
             "un message s'affiche tout de suite, 5 minutes par défaut")
    passe(s, 301)
    verifier("M2", ev.status()["message"] is None, "il s'en va à la fin de sa durée")
    mauvais = [{"texte": x} for x in (None, 3, "", "   ", "\u200b\u200d\u202e", "\u3164\u2800", "x" * 121, "x" * 5000, ["a"])] + [
        {"texte": "a", "minutes": x} for x in (0, 61, -1, 5.0, True, "5")] + [{"texte": "a", "reveiller": "oui"}, {"texte": "a", "html": 1}, {}]
    refus = [erreur(m, **x) for x in mauvais]
    verifier("M3", None not in refus, "textes et durées hors bornes, champs en trop : refusés", refus)
    e, _ = m(texte="<img src=x onerror=alert(1)>\n\u202e`rm -rf`\\ \"x\" Z" + "\u0301" * 30, minutes=None)
    t = e["message"]["texte"]
    verifier("M4", not set("<>\"'`\\\n\u202e") & set(t) and t.count("\u0301") <= 2 and e["message"]["fin"] is None,
             "texte hostile nettoyé (balises, inversion, accents empilés) ; sans durée : jusqu'au toucher", t)
    for i in range(4):
        m(texte="n%d" % i, minutes=1)
    st = ev.status()
    verifier("M5", erreur(m, texte="un de trop") == "plein" and st["attente"] == 4 and len(st["file"]) == 4, "cinq messages en tout, pas un de plus")
    ev.agir({"action": "message_fermer", "id": st["message"]["id"]})
    a = ev.status()["message"]["texte"]
    passe(s, 61)
    b = ev.status()["message"]
    verifier("M6", a == "n0" and b["texte"] == "n1" and b["fin"] - int(s.t) >= 59, "chacun son tour, et chacun a toute sa durée", (a, b))
    verifier("M7", erreur(ev.agir, {"action": "message_fermer", "id": "zz"}) == "id" and erreur(ev.agir, {"action": "message_fermer", "id": "0" * 8}) == "inconnu_id",
             "fermer : identifiant vérifié")
    # nuit : jamais de réveil sans l'option, et l'option demande la session
    s, n = nouveau()
    ev = n.hub.ecran_vivant
    nuit(n, True)
    e, p = m(texte="Coucou", minutes=2)
    s.m += 600
    ev.tick()
    fige = ev.status()
    verifier("M8", not p["affiche"] and p["attente_raison"] == "nuit" and fige["message"] is None and fige["attente"] == 1 and ev.sortie("eteint") == "eteint",
             "la nuit, le message attend sans rallumer l'écran, et sa durée ne court pas")
    verifier("M9", erreur(m, texte="réveil", reveiller=True) == "reveil_refuse", "réveiller l'écran : refusé sans la preuve de la route")
    n.hub.ecran_vivant.file.clear()
    r = []
    for i in range(6):
        e, p = ev.agir({"action": "message", "texte": "réveil", "minutes": 1, "reveiller": True}, reveil_permis=True)
        r.append((p["affiche"], p["attente_raison"], ev.sortie("eteint")))
        ev.agir({"action": "message_fermer", "id": p["message_id"]})
        s.m += 5
    verifier("M10", [x[0] for x in r] == [True] * 4 + [False] * 2 and r[0][2] == "jour" and r[5][1:] == ("rallumages", "eteint") and ev.sortie("eteint") == "eteint",
             "réveil sous session : quatre par heure la nuit, puis le message attend ; l'écran se rendort après", r)
    s.m += 3601
    son = [n.hub.horloge._rallumer() or n.hub.horloge._rallume for _ in range(4)]
    e, p = ev.agir({"action": "message", "texte": "réveil", "reveiller": True}, reveil_permis=True)
    verifier("M11", all(son) and p["attente_raison"] == "rallumages", "la limite est la même que celle des minuteurs (partagée)")
    s.m += 12 * 3600 + 1
    verifier("M12", ev.status()["attente"] == 0, "un message jamais montré est oublié après 12 heures")
    nuit(n, False)
    ev.critique = True
    e, p = m(texte="pendant l'alerte")
    x = (p["affiche"], p["attente_raison"])
    ev.critique = False
    verifier("M13", x == (False, "alerte") and ev.status()["message"]["texte"] == "pendant l’alerte", "alerte critique : le message attend, puis s'affiche", x)

    # ============================================================================================ T. télécommande, V. veilleuse
    s, n = nouveau()
    ev = n.hub.ecran_vivant
    tele = lambda **k: ev.agir(dict({"action": "tele"}, **k))[0]                       # noqa: E731
    avant = list(s.ecrits)
    r = [tele(commande="page", page=x)["tele"]["page"] for x in ("accueil", "scene", "agenda", "musique")]
    d = [tele(commande=c)["tele"] for c in ("suivante", "suivante", "precedente", "auto")]
    veille = (tele(commande="veille")["ecran"]["en_veille"], ev.sortie("jour"))
    reveil = tele(commande="allumer")["ecran"]["en_veille"]
    v1 = tele(commande="page", page="veilleuse")["veilleuse"]
    tele(commande="page", page="accueil")
    verifier("T1", r == ["accueil", "scene", "agenda", "musique"] and [x["decal"] for x in d] == [1, 2, 1, 0] and d[0]["page"] is None and d[3]["n"] == 8,
             "pages, page suivante et précédente, retour à la normale : un numéro par ordre", d)
    verifier("T2", veille == (True, "jour") and reveil is False and v1 and ev.status()["veilleuse"] is None, "veille, réveil, veilleuse ; choisir une page éteint la veilleuse", (veille, reveil))
    faux = [{}, {"commande": "rm"}, {"commande": "page"}, {"commande": "page", "page": "reglages"}, {"commande": "page", "page": ["accueil"]}, {"commande": "auto", "page": "accueil"},
            {"commande": "luminosite", "valeur": 4}, {"commande": "luminosite", "valeur": True}, {"commande": "luminosite"}, {"commande": "page", "page": "accueil", "url": "x"}]
    rf = [erreur(tele, **x) for x in faux]
    verifier("T3", None not in rf and erreur(tele, commande="page", page="cadre") == "sans_photo", "liste fermée de pages et de commandes ; cadre sans photo refusé", rf)
    sc = n.hub.screen
    chemin, maxi, lum0 = sc.path, sc.max, n.state.get("ecran_lum")
    sc.path, sc.max = "/sys/class/backlight/essai", 200
    tele(commande="luminosite", valeur=35)
    vu = (sc.luminosite(), n.state.get("ecran_lum"))
    sc.set(luminosite=60)
    verifier("T4", vu == (35, lum0) and sc.luminosite() == 60, "luminosité de la télécommande : en mémoire ; un réglage ordinaire la remplace", vu)
    sc.path, sc.max = chemin, maxi
    avant = [x for x in s.ecrits if "/sys/" not in x]
    present = [ev.present()]
    ev.signe_de_vie()
    present.append(ev.present())
    s.m += 21
    present.append(ev.present())
    verifier("T5", present == [False, True, False], "l'écran absent depuis 20 s est dit absent", present)
    for c in ({"commande": "suivante"}, {"commande": "veille"}, {"commande": "allumer"}, {"commande": "page", "page": "scene"}):
        tele(**c)
    nuit(n, True)
    avant = [x for x in s.ecrits if "/sys/" not in x]
    ral = list(n.hub.horloge._rallumages)
    e = ev.agir({"action": "veilleuse", "teinte": "rose", "intensite": "faible", "minutes": 15})[0]
    allume = ev.sortie("eteint")
    passe(s, 600, mur=10 * 86400)                               # l'heure murale saute de dix jours
    ev.tick()
    encore = ev.status()["veilleuse"] is not None
    passe(s, 301, mur=-20 * 86400)
    ev.tick()
    apres = (ev.status()["veilleuse"], ev.sortie("eteint"))
    ev.agir({"action": "veilleuse"})
    ev.agir({"action": "veilleuse_arreter"})
    verifier("V1", e["veilleuse"]["teinte"] == "rose" and allume == "jour" and n.hub.horloge._rallumages == ral, "veilleuse la nuit : l'écran s'allume, sans compter dans les rallumages")
    verifier("V2", encore and apres == (None, "eteint"), "extinction à la bonne durée même si l'heure saute en avant puis en arrière", (encore, apres))
    verifier("V3", [x for x in s.ecrits if "/sys/" not in x] == avant, "télécommande et veilleuse : aucune écriture sur le disque")
    rf = [erreur(ev.agir, dict({"action": "veilleuse"}, **x)) for x in ({"teinte": "bleu"}, {"teinte": []}, {"intensite": 3}, {"minutes": 14}, {"minutes": 481}, {"minutes": True}, {"css": "x"})]
    verifier("V4", None not in rf, "teinte, intensité, durée : listes fermées et bornes", rf)
    deb = [erreur(ev.agir, {"action": "tele", "commande": "auto"}, client="z") for _ in range(31)]
    verifier("T6", deb[:30] == [None] * 30 and deb[30] == "trop_vite" and erreur(ev.agir, {"action": "veilleuse_arreter"}, client="z") is None,
             "débit : 30 demandes par minute et par client ; éteindre ou fermer n'est jamais refusé")

    # ============================================================================================ R. réglages
    s, n = nouveau()
    ev = n.hub.ecran_vivant
    d0 = ev.status()
    rf = [erreur(ev.agir, dict({"action": "regler"}, **x)) for x in ({}, {"carrousel": {}}, {"carrousel": {"actif": 1}}, {"carrousel": {"pages": ["accueil", "accueil"]}},
          {"carrousel": {"pages": ["terminal"]}}, {"carrousel": {"pages": [["accueil"]]}}, {"carrousel": {"actif": True, "pages": ["scene"]}}, {"carrousel": {"duree_s": 29}}, {"carrousel": {"duree_s": 601}},
          {"economiseur": {"type": "canvas"}}, {"economiseur": {"minutes": 0}}, {"economiseur": {"x": 1}}, {"carrousel": []})]
    avant = len(s.ecrits)
    e = ev.agir({"action": "regler", "carrousel": {"actif": True, "pages": ["meteo", "accueil"], "duree_s": 30}, "economiseur": {"type": "volets", "minutes": 3}})[0]
    une = len(s.ecrits) - avant
    ev.agir({"action": "regler", "economiseur": {"type": "volets"}})
    verifier("R1", not d0["carrousel"]["actif"] and d0["economiseur"]["type"] == "aucun" and None not in rf, "éteints par défaut ; réglages hors bornes refusés", rf)
    verifier("R2", e["carrousel"] == {"actif": True, "pages": ["accueil", "meteo"], "duree_s": 30} and une == 1 and len(s.ecrits) - avant == 1, "une écriture au changement, aucune sans changement", une)
    n.state.d["ecran_vivant"] = {"carrousel": {"actif": 1, "pages": "x", "duree_s": "a"}, "economiseur": [1]}
    verifier("R3", ev.status()["carrousel"] == {"actif": False, "pages": ["accueil", "scene"], "duree_s": 60}, "état abîmé : réglages d'origine")

    # ============================================================================================ B. tableau
    s, n = nouveau(heure(2027, 3, 10, 23, 30))
    tb = n.hub.tableau
    f0 = [(f["nom"], f["duree_s"]) for f in tb.status()["favoris"]]
    verifier("B1", f0 == [("Pâtes", 600), ("Thé", 240), ("Lessive", 5400), ("Pause", 900)] and n.state.get("tableau") is None, "favoris d'origine proposés, rien d'écrit", f0)
    for i in range(10):
        r = tb.agir({"action": "note", "texte": "note %d" % i, "couleur": "bleu"})
    rf = [erreur(tb.agir, x) for x in ({"action": "note", "texte": "onze"}, {"action": "note", "id": r["notes"][0]["id"], "texte": "x" * 141}, {"action": "note", "id": r["notes"][0]["id"], "couleur": "noir"},
          {"action": "note_faite", "id": "0" * 8}, {"action": "note_faite", "id": 5}, {"action": "vider"}, {"action": "note", "texte": "a", "lien": "x"})]
    tb.agir({"action": "note_faite", "id": r["notes"][0]["id"]})
    e = tb.agir({"action": "note", "id": r["notes"][1]["id"], "texte": "<b>gras</b>"})
    verifier("B2", rf[0] == "plein" and None not in rf and len(e["notes"]) == 9 and e["notes"][0]["texte"] == "‹b›gras‹/b›" and e["notes"][0]["couleur"] == "bleu",
             "post-it : 10 au plus, 140 caractères, cinq couleurs, « Fait » retire", rf)
    c = lambda **k: tb.agir(dict({"action": "compte"}, **k))                            # noqa: E731
    c(nom="Vacances", date="2027-03-22", icone="vacances")
    c(nom="Demain", date="2027-03-11")
    c(nom="Bissextile", date="2024-02-29", annuel=True, icone="anniversaire")
    e = c(nom="Léa", date="1999-03-10", annuel=True)
    jours = {x["nom"]: x["jours"] for x in e["comptes"]}
    verifier("B3", jours == {"Vacances": 12, "Demain": 1, "Bissextile": 356, "Léa": 0} and e["comptes"][0]["nom"] == "Léa"
             and TB.prochaine(TB._dt.date(2024, 2, 29), True, TB._dt.date(2025, 1, 5)) == TB._dt.date(2025, 2, 28),
             "J-12 au jour près, à l'heure de la tour (23 h 30) ; « chaque année » ; 29 février -> 28", jours)
    avant = len(s.ecrits)
    s.t = heure(2027, 3, 11, 0, 5)
    j1 = {x["nom"]: x["jours"] for x in tb.status()["comptes"]}
    s.t = heure(2027, 3, 12, 0, 5)
    j2 = {x["nom"]: x["jours"] for x in tb.status()["comptes"]}
    s.t = heure(2060, 1, 1)
    loin = [x["nom"] for x in tb.status()["comptes"]]
    s.t = heure(2027, 3, 10, 12)
    retour = {x["nom"]: x["jours"] for x in tb.status()["comptes"]}
    verifier("B4", j1["Demain"] == 0 and j1["Léa"] == 365 and "Demain" not in j2 and loin == ["Bissextile", "Léa"] and retour == jours and len(s.ecrits) == avant,
             "le lendemain il s'en va (ou repart pour un an) ; l'heure qui saute et revient ne perd rien ; aucune écriture au passage d'un jour", (j1, j2, loin))
    rf = [erreur(c, **x) for x in ({"nom": "x", "date": "2027-03-09"}, {"nom": "x", "date": "2027-02-30"}, {"nom": "x", "date": "2040-01-01"}, {"nom": "x", "date": 5}, {"nom": "x"}, {"nom": "", "date": "2027-04-01"},
          {"nom": "x", "date": "2027-04-01", "icone": "../x"}, {"nom": "x", "date": "2027-04-01", "annuel": 1}, {"nom": "y" * 41, "date": "2027-04-01"}, {"nom": "x", "date": "1800-01-01", "annuel": True})]
    for i in range(6):
        c(nom="e%d" % i, date="2027-05-0%d" % (i + 1))
    verifier("B5", None not in rf and erreur(c, nom="onze", date="2027-06-01") == "plein", "comptes à rebours : dates, icônes, bornes, 10 au plus", rf)
    fa = lambda **k: tb.agir(dict({"action": "favori"}, **k))                           # noqa: E731
    e = fa(id="fa000001", duree_s=660)
    for i in range(4):
        e = fa(nom="f%d" % i, duree_s=60, icone="four")
    rf = [erreur(fa, **x) for x in ({"nom": "neuf", "duree_s": 60}, {"id": "fa000001", "duree_s": 9}, {"id": "fa000001", "duree_s": 86401}, {"id": "fa000001", "duree_s": 60.5}, {"id": "fa000001", "icone": "x"})]
    verifier("B6", e["favoris"][0]["duree_s"] == 660 and len(e["favoris"]) == 8 and rf[0] == "plein" and None not in rf, "favoris : modifiables, 8 au plus", rf)
    n.state.d["tableau"] = {"notes": [5, {"id": "x"}, {"id": "a" * 8, "texte": ["x"], "couleur": "bleu"}, {"id": "b" * 8, "texte": "bon", "couleur": {}}], "comptes": [{"id": "c" * 8, "nom": "x", "date": "hier", "icone": 1, "annuel": 0}],
                            "favoris": "x"}
    try:
        e = tb.status()
        verifier("B7", e["notes"] == [] or [x["texte"] for x in e["notes"]] == ["bon"], "état abîmé : les entrées fautives sautent, rien ne casse", e["notes"])
    except Exception as ex:                                     # noqa: BLE001
        verifier("B7", False, "état abîmé", repr(ex))

    # ============================================================================================ S. Siri
    s, n = nouveau()
    rc, ev = n.hub.raccourcis, n.hub.ecran_vivant
    defauts = {x["id"]: x["defaut"] for x in rc.status()["permissions"]}
    verifier("S1", defauts["message"] is False and defauts["ecran"] is False, "permissions « message » et « ecran » décochées par défaut")
    ent = lambda perms, nom: "Bearer " + rc.creer({"nom": nom, "permissions": perms})["jeton"]       # noqa: E731
    J_etat, J_msg, J_vl = ent(["etat", "mode", "parler"], "a"), ent(["message", "parler"], "b"), ent(["ecran", "parler"], "c")

    def siri(j, action, b):
        ctx = {"client": "10.0.0.9"}
        try:
            ctx["raccourci"] = rc.controler(j, action, ctx)
            return rc.route(action, b, ctx), ctx
        except ApiError as ex:
            return ex.code, ctx
    a = siri(J_etat, "message", {"texte": "x"})[0], siri(J_etat, "veilleuse", {})[0], siri(J_msg, "veilleuse", {})[0], siri(J_vl, "message", {"texte": "x"})[0]
    b = siri(J_etat, "parler", {"texte": "affiche le message à table"})[0]["ok"], siri(J_etat, "parler", {"texte": "veilleuse"})[0]["ok"]
    verifier("S2", a == ("non_permis",) * 4 and b == (False, False) and ev.status()["message"] is None and ev.status()["veilleuse"] is None,
             "sans la case cochée : refusé, par la route comme par la phrase ; une permission n'ouvre pas l'autre", (a, b))
    r, ctx = siri(J_msg, "message", {"texte": "Secret du soir"})
    r2 = siri(J_msg, "message", {"texte": "encore"})[0]
    s.m += 61
    r3 = siri(J_msg, "parler", {"texte": "affiche le message : à table"})[0]
    verifier("S3", r["ok"] and "Secret" not in json.dumps(r) + ctx["journal_libelle"] and r2 == "trop_vite" and r3["ok"] and ev.status()["file"][-1]["texte"] == "À table",
             "un message par minute et par jeton ; ni la réponse ni le journal ne reprennent le texte", (r, r2, r3))
    nuit(n, True)
    ev.file.clear()
    s.m += 61
    x = siri(J_msg, "message", {"texte": "a", "reveiller": True})[0]
    s.m += 61
    y = siri(J_msg, "message", {"texte": "a"})[0]
    n.hub.screen.asleep = True
    s.m += 61
    siri(J_msg, "parler", {"texte": "affiche le message debout tout le monde"})
    verifier("S4", x == "champ" and y["ok"] and "gardé" in y["texte"] and ev.sortie("eteint") == "eteint" and ev.eveil is None and n.hub.screen.asleep and n.hub.horloge._rallumages == [],
             "un jeton ne réveille jamais l'écran avec un message (ni la nuit, ni en veille)", (x, y))
    v = siri(J_vl, "veilleuse", {"minutes": 60})[0]
    on = ev.sortie("eteint"), ev.status()["veilleuse"]["fin"] - int(s.t)
    o = siri(J_vl, "parler", {"texte": "éteins la veilleuse"})[0]
    verifier("S5", v["ok"] and on[0] == "jour" and 3598 <= on[1] <= 3601 and o["ok"] and ev.status()["veilleuse"] is None
             and [siri(J_vl, "veilleuse", q)[0] for q in ({"minutes": 5}, {"eteindre": False}, {"teinte": "rose"}, {"eteindre": True, "minutes": 30})] == ["minutes", "eteindre", "champ", "eteindre"],
             "veilleuse par Siri : durée, extinction, rien d'autre", (v, on, o))
    rien = ["affiche-t-il à table ?", "est-ce que tu affiches à table", "tu peux afficher à table ?", "affiche quoi", "affiche à table ?", "pourquoi l'écran affiche à table",
            "n'affiche pas à table", "n'affiche rien", "affiche rien", "surtout n'affiche pas ça", "arrête d'afficher à table", "évite d'afficher à table", "ne rien écrire sur l'écran",
            "maman a dit affiche à table", "il m'a dit d'afficher à table", "affiche à table, qu'elle a dit", "« affiche à table »", "j'affiche à table", "elle affiche à table",
            "écris à table", "écris une lettre à mamie", "affiche-le", "affiche ça", "affiche", "affiche sur l'écran", "affiche-moi l'agenda", "affiche les photos", "affiche le code du wifi",
            "affiche à table et mets la musique", "affiche à table", "affiche le message", "affiche le message de Léa", "affiche le message suivant", "affiche le message sur l'écran", "mets sur l'écran la météo",
            "mets sur l'écran", "écris à table sur l'écran", "affiche le message à table et mets la musique", "affiche le message à table a dit papa", "n'affiche pas le message à table", "affiche le message à table ?", "affiche " + "très " * 30, "on m'a demandé si l'écran affiche à table"]
    trop = [q for q in rien if any(i[0] == "message" for i in intentions(q))]
    oui = {"affiche le message à table": "À table", "Dis Siri, affiche le message : À table !": "À table !", "écris sur l'écran le dîner est prêt": "Le dîner est prêt",
           "mets sur l'écran de la tour bon anniversaire Léa": "Bon anniversaire Léa", "affiche le message : on part dans dix minutes s'il te plaît": "On part dans dix minutes"}
    lus = {q: intentions(q) for q in oui}
    verifier("S6", not trop and all(lus[q] == [("message", {"texte": t})] for q, t in oui.items()), "%d phrases (questions, refus, phrases rapportées, choses de la tour) n'affichent rien ; %d formes nettes sont comprises" % (len(rien), len(oui)), trop or lus)
    anciennes = {"mode cinéma pendant 3 heures": "mode", "minuteur de 10 minutes pour les pâtes": "minuteur", "comment va la tour": "etat", "pause": "musique", "affiche la météo": "meteo"}
    verifier("S7", all(intentions(q)[0][0] == i for q, i in anciennes.items()), "les phrases d'avant marchent comme avant")

    # ============================================================================================ W, I, N : par HTTP
    s, n = nouveau()
    hub = n.hub
    hub.modes.agir({"mode": "travail", "duree": "4h"})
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
                return rep.status, rep.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as ex:
            return ex.code, ex.read().decode("utf-8", "replace")

    def js(*a, **k):
        c_, t_ = http(*a, **k)
        return c_, json.loads(t_)

    def flux(h, n_ev=1):
        with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/api/events" % PORT, headers=h), timeout=20) as f:
            f.readline()
            return f.readline().decode()[5:]
    WIFI = {"ssid": "Maison;Invités", "securite": "WPA", "mdp": "Pa55e;Tres,Secret"}
    x = js("POST", "/api/wifi-invite", WIFI, ECRAN)
    js("POST", "/api/auth/pin", {"pin": PIN}, ECRAN)
    y = js("POST", "/api/wifi-invite", WIFI, ECRAN)

    def session():
        return {"Authorization": "Bearer " + js("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
    J = session()
    z = js("POST", "/api/wifi-invite", WIFI, J)
    verifier("W1", (x[0], x[1]["code"]) == (403, "pin_non_defini") and (y[0], y[1]["code"]) == (401, "pin_requis") and z[0] == 200, "enregistrer le Wi-Fi invités : preuve forte stricte", (x, y))
    m0 = js("POST", "/api/wifi-invite", {"action": "montrer"}, ECRAN)[0]
    ferme = js("GET", "/api/wifi-invite/qr", None, ECRAN)
    SECRETS = ("Pa55e", "Tres,Secret", "Tres\\\\,Secret")
    GETS = ["/api/etat", "/api/noeuds", "/api/noeuds/forge", "/api/systeme", "/api/appairage", "/api/auth", "/api/ecran", "/api/affichage", "/api/appareils", "/api/agenda", "/api/rappels", "/api/wifi-invite",
            "/api/agents", "/api/musique", "/api/horloge", "/api/quotidien", "/api/ecran-vivant", "/api/tableau", "/api/invites", "/api/donnees", "/api/mode", "/api/photos", "/api/rapport", "/api/rapport/semaine", "/api/alertes",
            "/api/raccourcis", "/api/infos", "/api/historique", "/api/activite", "/api/taches", "/api/diagnostic", "/api/general", "/api/wifi", "/api/bluetooth", "/api/iphone", "/api/sante", "/api/sante/fichier", "/api/sante/fichier?format=json",
            "/api/sante/diagnostic", "/api/sante/journal", "/api/sante/agenda", "/api/sauvegarde", "/api/notifications", "/api/minecraft", "/api/acces", "/api/visiteur", "/api/terminal", "/api/apps", "/api/stockage", "/api/wol",
            "/api/maj", "/api/ventilo", "/api/reseau", "/api/processus", "/api/status", "/api/ping"]
    motifs = {rx.pattern for m_, rx, *_ in ROUTES if m_ == "GET"}
    simples = {q.strip("^$") for q in motifs if "(" not in q and not q.startswith("^/api/agent")}
    GETS += sorted(simples - {g.split("?")[0] for g in GETS})

    def fuites(h, sauf=()):
        out = []
        for g in GETS:
            if g in sauf:
                continue
            c_, t_ = http("GET", g, None, h)
            out += [(g, c_)] if any(q in t_ for q in SECRETS) else []
        return out
    f1, f2 = fuites(J), fuites(ECRAN)
    fl = [flux(ECRAN), flux(dict(ECRAN, **J))]
    dg = json.dumps(n.dispatch("GET", "/api/agent/diagnostic", {}, {}, {"local": True, "interne": True})[1], ensure_ascii=False)
    jo = "".join(v_ if isinstance(v_, str) else "" for k_, v_ in s.files.items() if "etat.json" not in k_)
    verifier("W2", not f1 and not f2 and not any(q in t_ for t_ in fl + [dg, jo] for q in SECRETS), "mot de passe : absent des %d routes GET (session et écran), du flux, du diagnostic, du journal et de tout fichier sauf etat.json" % len(GETS), (f1, f2))
    J = session()
    m1 = js("POST", "/api/wifi-invite", {"action": "montrer"}, J)
    q1, q2 = js("GET", "/api/wifi-invite/qr", None, ECRAN), js("GET", "/api/wifi-invite/qr", None, J)
    attendu = ["".join("1" if v_ else "0" for v_ in l_) for l_ in qr.matrice(qr.charge_wifi(WIFI["ssid"], WIFI["mdp"], "WPA"))]
    pendant = fuites(J) + fuites(ECRAN)
    etat = http("GET", "/api/etat", None, ECRAN)[1]
    verifier("W3", m0 == 401 and ferme[0] == 404 and m1[1]["carte"] and q1[1]["matrice"] == attendu and "mdp" not in q1[1] and q2[0] == 403 and not pendant and attendu[0] not in etat and "matrice" not in etat,
             "carte montrée sous code : le QR au seul écran, sans le mot de passe en clair ; rien ailleurs, même pendant", (m0, ferme, q2, pendant))
    J = session()
    js("POST", "/api/wifi-invite", {"action": "montrer", "clair": True}, J)
    q3 = js("GET", "/api/wifi-invite/qr", None, ECRAN)[1].get("mdp")
    passe(s, 301)
    q4 = js("GET", "/api/wifi-invite/qr", None, ECRAN)
    J = session()
    js("POST", "/api/wifi-invite", {"action": "montrer", "clair": True}, J)
    js("GET", "/api/wifi-invite/qr", None, ECRAN)                # l'écran la montre : la fenêtre part
    s.t -= 86400                                                # l'heure recule : la fenêtre se ferme quand même
    s.m += 301
    q5 = js("GET", "/api/wifi-invite/qr", None, ECRAN)[0]
    s.t += 86400
    verifier("W4", q3 == WIFI["mdp"] and q4[0] == 404 and q5 == 404, "en clair seulement si coché ; la fenêtre se ferme après 5 minutes, même si l'heure recule", (q3, q4, q5))
    J = session()
    js("POST", "/api/wifi-invite", {"action": "montrer"}, J)
    c1 = js("POST", "/api/wifi-invite", {"action": "cacher"}, ECRAN)[0], js("GET", "/api/wifi-invite/qr", None, ECRAN)[0]
    c2 = js("POST", "/api/wifi-invite", {"ssid": "Autre", "securite": "WPA"}, J)[1]["mdp_defini"]
    js("POST", "/api/wifi-invite", WIFI, J)
    bad = [js("POST", "/api/wifi-invite", b_, J)[0] for b_ in ({"ssid": "x" * 33}, {"ssid": "a\nb"}, {"ssid": "a", "mdp": "court"}, {"ssid": "a", "mdp": "x" * 64}, {"ecran": True}, {"action": "x"}, {"action": "montrer", "clair": 1}, {})]
    verifier("W5", c1 == (200, 404) and c2 is False and set(bad) == {400} and js("POST", "/api/wifi-invite", {"ssid": ""}, ECRAN)[0] == 401, "cacher d'un toucher ; un autre réseau oublie l'ancien mot de passe ; bornes ; effacer sous code", (c1, c2, bad))

    # --- mode Invités : des secrets partout, puis on cherche
    TEMOINS = ["Dentiste-T1", "Rappel-T2", "Postit-T3", "Compte-T4", "Telephone-T5", "Reveil-T6", "Mission-T7", "192.168.", "Agenda-T8", "Labo-T9", "aa:bb:cc"]
    J = session()
    js("POST", "/api/quotidien", {"action": "regler", "nom": "Dentiste-T1", "heure": "23:00", "frequence": "date", "date": time.strftime("%Y-%m-%d", time.localtime(s.t))}, J)
    js("POST", "/api/rappels", {"action": "ajouter", "texte": "Rappel-T2"}, J)
    js("POST", "/api/tableau", {"action": "note", "texte": "Postit-T3"}, J)
    js("POST", "/api/tableau", {"action": "compte", "nom": "Compte-T4", "date": time.strftime("%Y-%m-%d", time.localtime(s.t + 5 * 86400))}, J)
    js("POST", "/api/horloge", {"action": "reveil_regler", "heure": "07:00", "jours": ["lun"], "nom": "Reveil-T6"}, J)
    js("POST", "/api/general/nom", {"labo": "Labo-T9"}, J)
    vieux = hub.reseau_maison
    hub.reseau_maison = lambda: dict(vieux(), recents=[{"nom": "Telephone-T5", "ip": "192.168.1.55", "mac": "aa:bb:cc:dd:ee:ff"}], appareils=4)
    ag0 = hub.agenda.status
    hub.agenda.status = lambda: {"actif": True, "prochain": {"titre": "Agenda-T8", "debut": int(s.t) + 60}, "aujourdhui": [{"titre": "Agenda-T8", "heure": "12:01"}]}
    ex0 = hub.agents.snapshot
    hub.agents.snapshot = lambda: dict(ex0(), mission={"texte": "Mission-T7"}, equipe=[{"id": "a", "nom": "Docteur", "couleur": "#fff", "perso": 1, "run": {"resultat": "Mission-T7"}}])
    ouvert = http("GET", "/api/etat", None, ECRAN)[1]
    vus = [q for q in TEMOINS if q in ouvert]
    a1 = js("POST", "/api/invites", {"duree": "2h"}, ECRAN)
    lect = {g: http("GET", g, None, ECRAN) for g in GETS}
    fl = flux(ECRAN)
    fuite = [(g, q) for g, (c_, t_) in lect.items() if c_ == 200 for q in TEMOINS if q in t_] + [("flux", q) for q in TEMOINS if q in fl]
    passees = sorted(g.split("?")[0] for g, (c_, t_) in lect.items() if c_ == 200)
    verifier("I1", len(vus) >= 9 and a1[0] == 200 and a1[1]["actif"] and not fuite, "écran seul : aucun des %d témoins privés dans l'état, le flux ni les %d routes GET (tous là juste avant)" % (len(TEMOINS), len(GETS)), fuite or [q for q in TEMOINS if q not in vus])
    permis = {"/api/etat", "/api/ping", "/api/status", "/api/auth", "/api/horloge", "/api/musique", "/api/infos", "/api/ecran-vivant", "/api/tableau", "/api/invites", "/api/photos"}
    verifier("I2", set(passees) <= permis and lect["/api/agenda"][0] == lect["/api/quotidien"][0] == lect["/api/appareils"][0] == 403, "liste blanche des lectures", sorted(set(passees) ^ permis))
    J = session()
    pleine = http("GET", "/api/etat", None, J)[1]
    verifier("I3", all(q in pleine for q in vus) and json.loads(pleine)["invites"]["actif"] and "restreint" not in json.loads(pleine)["invites"] and json.loads(fl)["invites"]["restreint"],
             "une session PIN voit tout, avec le mode signalé")
    agir = lambda ch, b_, h=ECRAN: js("POST", ch, b_, h)                                # noqa: E731
    ok_ = [agir("/api/horloge", {"action": "minuteur", "duree_s": 60, "nom": "Thé"}), agir("/api/ecran-vivant", {"action": "veilleuse"}), agir("/api/ecran-vivant", {"action": "veilleuse_arreter"}),
           agir("/api/musique", {"action": "regler", "allumee": False}), agir("/api/ecran/activite", {}), agir("/api/wifi-invite", {"action": "cacher"})]
    non = [(ch, b_) for ch, b_ in [("/api/musique", {"action": "regler", "allumee": True}), ("/api/musique", {"action": "suivant"}), ("/api/horloge", {"action": "reveil_regler", "heure": "08:00"}), ("/api/horloge", {"action": "regler", "notifier": True}),
           ("/api/ecran-vivant", {"action": "message", "texte": "x"}), ("/api/ecran-vivant", {"action": "tele", "commande": "auto"}), ("/api/ecran-vivant", {"action": "regler", "economiseur": {"type": "volets"}}), ("/api/tableau", {"action": "note", "texte": "x"}),
           ("/api/mode", {"mode": "normal"}), ("/api/parler", {"texte": "mode normal"}), ("/api/affichage", {"galerie_ecran": "tout"}), ("/api/ecran", {"veille_min": 0}), ("/api/tour/eteindre", {}), ("/api/noeuds/forge/redemarrer", {}),
           ("/api/rappels", {"action": "vider"}), ("/api/quotidien", {"action": "fait", "id": "0" * 8}), ("/api/auth/deconnexion-partout", {}), ("/api/auth/pin", {"pin": "135790"}), ("/api/general/heure", {"fuseau": "UTC"}), ("/api/wifi-invite", {"action": "montrer"}),
           ("/api/wifi/oublier", {}), ("/api/agents", {"action": "mission", "tache": "x"}), ("/api/horloge", {"action": ["minuteur"]}), ("/api/ventilo", {"mode": "silence"})] if (lambda r_: r_[0] != 403 or r_[1]["code"] != "invites")(agir(ch, b_))]
    verifier("I4", all(r_[0] == 200 for r_ in ok_) and not any(q in json.dumps(r_[1], ensure_ascii=False) for r_ in ok_ for q in TEMOINS) and not non,
             "actions : minuteur, veilleuse, pause, cacher la carte ; tout le reste refusé (24 essais)", non or [r_[0] for r_ in ok_])
    tout = [(ch.strip("^$")) for ch in sorted({rx.pattern for m_, rx, *_ in ROUTES if m_ == "POST"}) if "(" not in ch and "/api/agent" not in ch]
    ouvertes = [ch for ch in tout if INV.Invites.permise("POST", ch, {})]
    verifier("I5", sorted(ouvertes) == sorted(INV.LIBRES), "sur les %d routes d'action, seules celles de la liste passent sans regarder l'action" % len(tout), ouvertes)
    s1 = agir("/api/invites", {"quitter": True}), agir("/api/invites", {"duree": "2h"}), agir("/api/invites", {"duree": "code"})
    s.t += 5 * 86400                                            # avancer l'heure ne fait pas sortir
    saut = hub.invites.actif()
    s.t -= 5 * 86400
    n2 = nouveau(s=s)[1]
    verifier("I6", all(x_[0] == 401 and x_[1]["code"] == "pin_requis" and x_[1]["preuve_forte"] for x_ in s1) and saut and n2.hub.invites.actif(),
             "quitter ou changer la durée depuis l'écran : le code ; avancer l'heure ou redémarrer ne fait pas sortir", [x_[1].get("code") for x_ in s1])
    # photos : galerie « tout » ramenée au filtre du cadre, photo du jour cachée
    hub.maison.regler({"galerie_ecran": "tout"})
    ph1 = hub.photos._reglages(ecran=True)[1]
    passe(s, 7201)
    hub.invites.tick()
    fini = (hub.invites.actif(), n.state.get("invites"), hub.photos._reglages(ecran=True)[1])
    verifier("I7", ph1 == "eteinte" and fini == (False, {"actif": False}, "tout"), "photos : diaporama seul pendant le mode, sans galerie ; fin à l'heure, tout revient", (ph1, fini))
    J = session()
    b1 = agir("/api/invites", {"duree": "code"}, J)[1]
    s.m += 40 * 86400
    long = hub.invites.actif()
    J = session()
    b2 = agir("/api/invites", {"quitter": True}, J)
    rf = [agir("/api/invites", b_, J)[0] for b_ in ({}, {"duree": "3h"}, {"duree": ["2h"]}, {"duree": "2h", "x": 1}, {"quitter": 1}, {"quitter": True})]
    verifier("I8", b1["fin"] is None and long and b2[0] == 200 and not hub.invites.actif() and rf == [400] * 5 + [409], "« jusqu'à mon code » n'a pas de fin ; la session quitte ; bornes", rf)
    agir("/api/invites", {"duree": "demain"}, ECRAN)
    fin = time.localtime(hub.invites.status()["fin"])
    agir("/api/invites", {"quitter": True}, J)
    verifier("I9", (fin.tm_hour, fin.tm_min) == (7, 0), "« jusqu'à demain » : 7 h, heure de la tour")
    J = session()
    agir("/api/ecran-vivant", {"action": "tele", "commande": "page", "page": "agenda"}, J)
    agir("/api/invites", {"duree": "2h"}, J)
    t1 = hub.ecran_vivant.status()["tele"]["page"], agir("/api/ecran-vivant", {"action": "tele", "commande": "page", "page": "agenda"}, J)[1].get("code")
    agir("/api/invites", {"quitter": True}, J)
    verifier("I10", t1 == (None, "invites"), "la télécommande ne met pas l'agenda devant les invités", t1)

    # ============================================================================================ N. niveaux
    NOUV = [("GET", r_) for r_ in ("/api/ecran-vivant", "/api/tableau", "/api/invites", "/api/wifi-invite", "/api/wifi-invite/qr")] + [("POST", r_) for r_ in ("/api/ecran-vivant", "/api/tableau", "/api/invites", "/api/wifi-invite")]
    s.m += 61
    jeton = rc = hub.raccourcis.creer({"nom": "n", "permissions": ["message", "ecran", "etat", "mode"]})["jeton"]
    sans = [js(m_, r_, {} if m_ == "POST" else None)[0] for m_, r_ in NOUV]
    avecj = [js(m_, r_, {} if m_ == "POST" else None, {"Authorization": "Bearer " + jeton})[0] for m_, r_ in NOUV]
    rel = [js(m_, r_, {} if m_ == "POST" else None, dict(ECRAN, **{"X-Forwarded-For": "1.2.3.4"}))[0] for m_, r_ in NOUV]
    # un nœud qui n'est pas le hub ne connaît aucune de ces routes
    sp, np_ = nouveau(role="vault")
    pair = [np_._dispatch(m_, r_, {}, {}, {"local": True, "sig": True, "client": "x"})[0] for m_, r_ in NOUV]
    pub = json.dumps(visiteur.etat_public(hub), ensure_ascii=False)
    verifier("N1", set(sans) == set(avecj) == set(rel) == {401} and set(pair) == {404} and not any(k_ in pub for k_ in ("ecran_vivant", "tableau", "invites", "wifi")),
             "sans session, avec un jeton Siri ou relayé : 401 partout ; nœud pair : 404 ; rien pour les visiteurs", (sans, avecj, rel, pair))
    r1 = agir("/api/ecran-vivant", {"action": "message", "texte": "Texte-témoin", "reveiller": True}, ECRAN)
    J = session()
    r2 = agir("/api/ecran-vivant", {"action": "message", "texte": "Texte-témoin", "reveiller": True}, J)
    agir("/api/ecran-vivant", {"action": "message", "texte": "Deuxième-témoin"}, J)
    e1, e2 = json.loads(http("GET", "/api/etat", None, ECRAN)[1])["ecran_vivant"], json.loads(http("GET", "/api/etat", None, J)[1])["ecran_vivant"]
    journal = json.dumps(hub.activite.liste(400), ensure_ascii=False)
    verifier("N2", r1[0] == 401 and r1[1]["code"] == "pin_requis" and r2[0] == 200 and e1["file"] == [] and e1["attente"] == 1 and len(e2["file"]) == 1,
             "« réveiller l'écran » : session PIN exigée même sur l'écran ; l'écran seul ne lit pas les messages en attente")
    verifier("N3", "témoin" not in journal and "Message envoyé" in journal and not any(q in journal for q in TEMOINS[:4] + ["Maison;"]) and "élécommande" not in journal,
             "journal : libellés fixes, ni texte de message, ni note, ni réseau")

    # ============================================================================================ C. audit A68, un cas par constat
    def sans_retro(**k):
        s_, _ = nouveau()
        for c_ in [c_ for c_ in s_.files if c_.startswith("/sys/class/backlight")]:
            del s_.files[c_]
        return nouveau(s=s_)
    res = {}
    for nom, fab in (("HDMI", sans_retro), ("rétroéclairage", nouveau)):
        for cas in ("alerte", "message", "jeton", "sonnerie", "matin", "12 h", "toucher"):
            s_, n_ = fab()
            e_ = n_.hub.ecran_vivant
            nuit(n_, cas == "matin")
            e_.tick()
            e_.agir({"action": "tele", "commande": "veille"})
            dort, sortie = n_.hub.screen.asleep, e_.sortie("jour")
            if cas == "alerte":                       # par la boucle du hub : l'écran en veille n'a plus de flux, donc pas d'instantané
                st_ = dict(n_.status(), etat="crit", alertes=["surchauffe"])
                n_.hub.tick(st_)
            elif cas == "message":
                e_.agir({"action": "message", "texte": "À table"})
            elif cas == "jeton":
                e_.agir({"action": "message", "texte": "À table"}, par="siri")
            elif cas == "sonnerie":
                n_.hub.horloge.agir({"action": "minuteur", "duree_s": 5})
                passe(s_, 6)
                n_.hub.horloge.tick()
            elif cas == "matin":
                passe(s_, 3600)
                e_.tick()
                dort = dort and n_.hub.screen.asleep
                nuit(n_, False)
                e_.tick()
            elif cas == "12 h":
                for _ in range(13):
                    passe(s_, 3600)
                    e_.tick()
            else:
                n_.hub.screen.activity()
            e_.tick()
            res[nom, cas] = (dort, sortie, n_.hub.screen.asleep, e_.veille is None)
    mal = {k_: v_ for k_, v_ in res.items() if v_ != ((True, "jour", True, False) if k_[1] == "jeton" else (True, "jour", False, True))}
    verifier("A01a", not mal, "veille de la télécommande, deux sortes d'écran : jamais la sortie vidéo ; levée par alerte critique, message, sonnerie, matin, 12 h, toucher ; pas par un jeton", mal)
    # B68-03 : la fin d'un mode (jeton, Justin, fin naturelle) ne lève pas la veille ; la fin de la nuit réglée, si
    def tours(s_, n_, sec, pas=30):
        for _ in range(int(sec / pas)):
            passe(s_, pas)
            n_.hub.tick(n_.status())
    res = {}
    for nom, fab in (("HDMI", sans_retro), ("rétroéclairage", nouveau)):
        for cas in ("jeton", "Justin", "cinéma", "travail", "réglée", "mode puis réglée", "message la nuit"):
            s_, n_ = fab()
            s_.t = heure(2027, 3, 10, 23, 0)
            e_, rc_ = n_.hub.ecran_vivant, n_.hub.raccourcis
            if cas in ("réglée", "mode puis réglée", "message la nuit"):
                n_.state.set("affichage", dict(n_.state.get("affichage"), nuit_actif=True, nuit_plage="heures", nuit_debut="22:00", nuit_fin="02:00", nuit_mode="eteint"))
            if cas in ("cinéma", "mode puis réglée"):
                n_.hub.modes.agir({"mode": "cinema", "duree": "1h"})
            elif cas == "travail":
                n_.hub.modes.agir({"mode": "travail", "duree": "1h"})
            elif cas == "Justin":
                n_.hub.modes.agir({"mode": "nuit"})
            j_ = "Bearer " + rc_.creer({"nom": "m", "permissions": ["mode", "parler"]})["jeton"]

            def dire_(t_):
                c_ = {"client": "10.0.0.9"}
                c_["raccourci"] = rc_.controler(j_, "parler", c_)
                return rc_.route("parler", {"texte": t_}, c_)["ok"]
            if cas == "jeton":
                dire_("bonne nuit")
            tours(s_, n_, 60)
            force = e_._nuit()
            e_.agir({"action": "tele", "commande": "veille"})
            if cas == "message la nuit":
                e_.agir({"action": "message", "texte": "Bonjour"})
            tours(s_, n_, 60)
            if cas == "jeton":
                force = force and dire_("mode normal")
            elif cas == "Justin":
                n_.hub.modes.agir({"mode": "normal"})
            tours(s_, n_, 2 * 3600)                          # la fin naturelle du mode (1 h) est passée ; celle de la nuit réglée, pas encore
            un = n_.hub.screen.asleep and e_.veille is not None, n_.hub.modes.actif()
            tours(s_, n_, 3600)                              # après 2 h du matin
            res[nom, cas] = (force, un, n_.hub.screen.asleep and e_.veille is not None)
    mal = {k_: v_ for k_, v_ in res.items() if v_ != (k_[1] != "travail", (True, "normal"), k_[1] in ("jeton", "Justin", "cinéma", "travail"))}
    verifier("B03", not mal, "veille : ni un jeton, ni Justin, ni la fin naturelle de Cinéma ou de Travail ne la lèvent en changeant de mode ; la fin de la nuit réglée, oui ; un message de nuit attend", mal)

    # B68-04 : un pair qui se dit critique
    res = {}
    for nom, (verifie, faux_) in {"prouvé": (True, False), "clé invalide": (False, True), "jamais appairé": (False, False)}.items():
        s_, n_ = sans_retro()
        e_ = n_.hub.ecran_vivant
        n_.hub.peers.add("pulse", "10.0.0.7", autorise=True)
        p_ = n_.hub.peers.get("pulse")
        p_.status = {"nom": "pulse", "role": "pulse", "etat": "crit", "alertes": ["surchauffe"], "version": "1.0.68", "taches": []}
        p_.verifie, p_.bad_key = verifie, faux_
        tenu = []
        for _ in range(5):
            e_.agir({"action": "tele", "commande": "veille"})
            passe(s_, 2)
            p_.seen = s_.m
            n_.hub.tick(n_.status())
            tenu.append(n_.hub.screen.asleep)
        etat_ = n_.hub.snapshot(n_.status())["tour"]
        res[nom] = (tenu, e_.critique, etat_["etat"], [x_["niveau"] for x_ in etat_["alertes"] if x_["texte"] == "surchauffe"])
    verifier("B04", res == {"prouvé": ([False] * 5, True, "crit", ["crit"]), "clé invalide": ([True] * 5, False, "warn", ["warn"]), "jamais appairé": ([True] * 5, False, "warn", ["warn"])},
             "alerte critique d'un pair : seulement s'il a prouvé sa clé ; sinon un avertissement, et la veille tient", res)

    s_, n_ = sans_retro()
    e_ = n_.hub.ecran_vivant
    nuit(n_, True)
    e_.agir({"action": "message", "texte": "Perdu"})
    passe(s_, 12 * 3600 + 1)
    e_.tick()
    np1 = e_.status()["non_montres"]
    jl = json.dumps(n_.hub.activite.liste(50), ensure_ascii=False)
    np2 = e_.agir({"action": "message_vu", "id": np1[0]["id"]})[0]["non_montres"]
    verifier("A01b", [x_["texte"] for x_ in np1] == ["Perdu"] and "jamais montré" in jl and "Perdu" not in jl and np2 == [], "un message jamais montré est dit à l'expéditeur (page et journal, sans son texte au journal)", np1)

    # A68-03 : photos en mode Invités
    import struct
    import zlib
    bloc = lambda t_, d_: struct.pack(">I", len(d_)) + t_ + d_ + struct.pack(">I", zlib.crc32(t_ + d_) & 0xFFFFFFFF)       # noqa: E731
    png = lambda g: PH.PNG_SIG + bloc(b"IHDR", struct.pack(">IIBBBBB", 24, 16, 8, 2, 0, 0, 0)) + bloc(b"IDAT", zlib.compress(b"".join(b"\x00" + bytes((x_ * 9 + g) % 256 for x_ in range(72)) for _ in range(16)))) + bloc(b"IEND", b"")      # noqa: E731
    ids = [hub.photos.ajouter(png(g))["id"] for g in (1, 2, 3)]
    alb = hub.photos.regler_album({"creer": "Album-privé", "photos": ids[:2]}, client="t")["album"]
    s.m += 61
    J = session()

    def vue():
        l_ = js("GET", "/api/photos", None, ECRAN)[1]
        return l_, [http("GET", "/api/photos/" + i_, None, ECRAN)[0] for i_ in ids], json.loads(http("GET", "/api/etat", None, ECRAN)[1])["photos"]["nombre"]
    for g_ in ("cadre", "tout", "eteinte"):
        hub.maison.regler({"cadre_actif": False, "cadre_source": "tout", "galerie_ecran": g_})
        agir("/api/invites", {"duree": "2h"}, J)
        v0 = vue()
        hub.maison.regler({"cadre_actif": True, "cadre_source": "album:" + alb})
        v1 = vue()
        res[g_] = (not v0[0]["photos"] and not v0[0]["albums"] and not v0[0]["cadre"] and v0[1] == [404] * 3 and v0[2] == 0
                   and not v1[0]["photos"] and not v1[0]["albums"] and sorted(v1[0]["cadre"]) == sorted(ids[:2]) and v1[1] == [200, 200, 404] and v1[2] == 2
                   and "Album-privé" not in json.dumps(v1[0], ensure_ascii=False) and "date" not in json.dumps(v1[0]))
        agir("/api/invites", {"quitter": True}, J)
    verifier("A03", all(res[g_] for g_ in ("cadre", "tout", "eteinte")), "mode Invités : cadre éteint, rien ; allumé, les identifiants qu'il joue, sans date ni album ; les autres photos introuvables", v1[0])
    # B68 : vignettes, identifiants forgés, sources par date ; la session garde tout
    mini = lambda g: (b"\xff\xd8" + b"".join(b"\xff" + bytes([m_]) + struct.pack(">H", len(d_) + 2) + d_ for m_, d_ in (                     # noqa: E731
        (0xDB, b"\x00" + bytes(range(1, 65))), (0xC0, struct.pack(">BHHB", 8, 16, 24, 1) + b"\x01\x11\x00"),
        (0xC4, b"\x00" + bytes([1] + [0] * 15) + b"\x00"), (0xC4, b"\x10" + bytes([1] + [0] * 15) + b"\x00"), (0xDA, b"\x01\x01\x00\x00\x3f\x00"))) + bytes([g]) * 40 + b"\xff\xd9")
    for k_, i_ in enumerate(ids):
        hub.photos.ajouter_vignette(i_, mini(k_ + 1))
    forges = ["0" * 32, "f" * 32, ids[2].upper(), ids[2] + "0", ids[2][:-1], ids[2] + "%00", "../" + ids[2], "%2e%2e/" + ids[2]]
    mal, joues = {}, set()
    for source in ("tout", "album:" + alb, "ce-mois", "annee:1999"):
        for actif in (True, False):
            hub.maison.regler({"cadre_actif": actif, "cadre_source": source})
            s.m += 61
            J = session()
            agir("/api/invites", {"duree": "2h"}, J)
            joue = {x_[0] for x_ in hub.photos._jouees(source, s.t)[0]} if actif else set()
            joues.add(len(joue))
            veut = [200 if i_ in joue else 404 for i_ in ids]
            l_, ph_, nb = vue()
            vg = [http("GET", "/api/photos/%s/vignette" % i_, None, ECRAN)[0] for i_ in ids]
            vj = [http("GET", "/api/photos/%s/vignette" % i_, None, J)[0] for i_ in ids]
            fg = {http("GET", "/api/photos/" + f_ + q_, None, ECRAN)[0] for f_ in forges for q_ in ("", "/vignette")}
            if ph_ != veut or vg != veut or vj != [200] * 3 or 200 in fg or set(l_["cadre"]) != joue or l_["photos"] or l_["albums"] or nb != len(joue):
                mal[source, actif] = (ph_, vg, vj, sorted(fg), l_["cadre"], len(joue))
            agir("/api/invites", {"quitter": True}, J)
    verifier("A03b", not mal and joues >= {0, 2, 3}, "mode Invités, sources tout, album, ce mois, année vide : photo et vignette seulement si le cadre les joue ; 8 identifiants forgés introuvables ; la session voit tout", mal or joues)
    hub.maison.regler({"cadre_actif": False, "cadre_source": "tout", "galerie_ecran": "cadre"})

    # B68-05 : « Compris » de la note : une session, une seule ligne au journal
    n.state.set("wifi_invite_note", "a_lire")
    notes_ = lambda: sum("Note sur le Wi-Fi" in (x_.get("texte") or "") for x_ in hub.activite.liste(400))                                # noqa: E731
    B_ = {"Authorization": "Bearer " + hub.raccourcis.creer({"nom": "tout", "permissions": ["etat", "mode", "message", "ecran", "parler"]})["jeton"]}
    NV = {"action": "note_vue"}
    s.m += 61
    J = session()
    sans = [js("POST", "/api/wifi-invite", NV, h_)[0] for h_ in (ECRAN, B_, {})]
    reste = js("GET", "/api/wifi-invite", None, J)[1]["note"], notes_()
    avec = [js("POST", "/api/wifi-invite", NV, J) for _ in range(12)]
    verifier("B05", all(c_ in (401, 403) for c_ in sans) and reste == (True, 0) and [c_ for c_, _ in avec] == [200] * 12 and avec[0][1]["note"] is False and notes_() == 1,
             "« Compris » : refusé à l'écran seul, à un jeton, à un inconnu ; douze appels sous session, une seule ligne au journal", (sans, reste, notes_()))

    DOUTEUSES = ["afficher à table c'est possible",
                 "affiche à table tu crois",
                 "affiche à table d'accord",
                 "affiche à table c'est faux",
                 "affiche à table attends",
                 "affiche à table, elle a hurlé",
                 "affiche à table hurle maman depuis la cuisine",
                 "affiche à table voilà ce qu'il voulait",
                 "afficher à table serait bien",
                 "affiche à table écrit Léa dans son SMS",
                 "affiche à table, d'après Léa",
                 "affiche à table raconte Tibo",
                 "affiche à table insiste mamie",
                 "affiche à table ordonne le chef",
                 "affiche à table me souffle Thomas",
                 "affiche du concert de samedi",
                 "affiche complet depuis hier",
                 "affiche publicitaire géante",
                 "affiche électorale devant la mairie",
                 "afficher les prix est obligatoire",
                 "affiche un sourire radieux",
                 "affiche trois victoires cette saison",
                 "affiche 12 degrés ce matin",
                 "affiche à table dans dix minutes",
                 "affiche à table à 20 heures",
                 "affiche à table demain",
                 "affiche à table si Léa arrive",
                 "affiche à table pour 5 minutes",
                 "affiche à table et bonne nuit",
                 "affiche les rendez-vous",
                 "affiche mes rendez-vous de demain",
                 "affiche les appareils",
                 "affiche l'adresse de la tour",
                 "affiche les réveils",
                 "affiche le journal",
                 "affiche la sauvegarde",
                 "affiche les apps",
                 "affiche la galerie",
                 "affiche les invités arrivent"]
    a_ = [q for q in DOUTEUSES if any(i_[0] == "message" for i_ in intentions(q))]
    verifier("A04", len(DOUTEUSES) == 39 and not a_, "les 39 phrases douteuses de l'audit n'affichent rien", a_)

    # B68-01 : 107 phrases douteuses de la contre-vérification, sous une forme explicite, et les 85 du premier audit
    CONTRE = [
        "affiche le message à table, a dit maman", "affiche le message à table a crié papa", "affiche le message à table, a-t-elle lancé",
        "affiche le message à table a hurlé maman", "affiche le message à table voilà ce qu'il m'a demandé",
        "affiche le message à table, c'est ce qu'il voulait", "affiche le message à table murmure Léa", "affiche le message à table a-t-il soufflé",
        "affiche le message à table, chuchote-t-elle", "affiche le message à table, a-t-elle ajouté", "affiche sur l'écran à table, a lancé Tibo",
        "écris sur l'écran à table, me glisse Thomas", "mets sur l'écran à table, a-t-il exigé", "affiche le message à table, d'après Léa",
        "affiche le message à table qu'elle m'a fait", "il m'a dit affiche le message à table", "maman a dit : affiche le message à table",
        "elle veut que tu affiches le message à table", "affiche le message à table, voulait papa", "affiche le message à table s'exclame mamie",
        "affiche le message à table, a-t-elle supplié", "écris sur l'écran à table, voilà ce que voulait Léa",
        "mets sur l'écran à table me souffle Thomas", "affiche le message à table lui ai-je répondu", "n'affiche pas le message à table",
        "affiche pas le message à table", "affiche le message à table, non", "affiche le message à table, enfin non",
        "affiche le message à table, laisse tomber", "affiche le message à table, oublie", "affiche le message à table, annule",
        "affiche le message à table mais pas maintenant", "surtout n'affiche pas sur l'écran à table", "ne mets pas sur l'écran à table",
        "affiche le message à table, en fait non merci", "affiche le message à table euh non rien", "n'écris rien sur l'écran",
        "mets sur l'écran à table, je plaisante", "affiche le message à table, c'était une blague", "affiche le message à table, je rigole",
        "écris sur l'écran à table, euh, efface", "affiche le message à table ?", "peux-tu afficher le message à table",
        "est-ce que tu affiches le message à table", "tu peux mettre sur l'écran à table", "affiche le message à table, tu peux",
        "affiche le message à table tu crois que c'est possible", "affiche le message à table c'est possible",
        "comment on affiche le message à table", "affiche le message à table d'accord", "affiche sur l'écran à table ou pas",
        "pourquoi tu affiches sur l'écran à table", "qui a mis sur l'écran à table", "affiche le message à table, ça marche comment",
        "mets sur l'écran à table, tu sais faire", "affiche le message à table dans dix minutes", "affiche le message à table à 20 heures",
        "affiche le message à table demain matin", "affiche le message à table quand les pâtes sont prêtes",
        "affiche le message à table si Léa arrive", "affiche le message à table pendant une heure", "affiche le message à table pour 5 minutes",
        "affiche le message à table tout à l'heure", "mets sur l'écran à table dès que possible", "affiche le message à table et réveille l'écran",
        "affiche le message à table puis éteins tout", "affiche le message à table et bonne nuit", "affiche sur l'écran à table plus tard",
        "écris sur l'écran à table après le film", "affiche le message à table ce soir à 19 h 30", "mets sur l'écran à table dans une heure",
        "affiche sur l'écran le mot de passe du wifi", "affiche sur l'écran mon agenda", "mets sur l'écran les rendez-vous",
        "affiche sur l'écran mes rendez-vous de demain", "mets sur l'écran la musique", "affiche sur l'écran le minuteur",
        "mets sur l'écran les post-it", "affiche sur l'écran la veilleuse", "mets sur l'écran le cadre photo", "affiche sur l'écran le code PIN",
        "affiche le message du wifi", "affiche le message de Léa", "affiche le message suivant", "affiche le message précédent",
        "affiche le message d'hier", "affiche le message en attente", "affiche le message que j'ai reçu", "affiche le message reçu ce matin",
        "affiche le message d'erreur", "mets sur l'écran le bureau", "mets sur l'écran les minuteurs", "affiche sur l'écran la température",
        "affiche sur l'écran le rappel", "affiche sur l'écran la note", "mets sur l'écran le diaporama", "mets sur l'écran la luminosité à fond",
        "mets sur l'écran le mode invités", "affiche sur l'écran mes mots de passe", "mets sur l'écran mon mot de passe",
        "affiche sur l'écran les comptes à rebours", "mets sur l'écran le post-it des courses", "affiche le message précédent encore une fois",
        "mets sur l'écran la liste des courses", "affiche sur l'écran le rendez-vous de demain", "mets sur l'écran la carte wifi",
        "affiche sur l'écran mes mails"]
    AUDIT = [
        "affiche à table ?", "tu affiches à table", "peux-tu afficher à table", "est-ce que tu peux afficher à table", "tu peux afficher à table",
        "affiche-t-on à table", "tu veux bien afficher à table", "et si tu affichais à table", "afficher à table c'est possible",
        "affiche à table tu crois", "affiche à table non", "affiche à table d'accord", "n'affiche pas à table", "affiche pas à table",
        "affiche surtout pas à table", "affiche jamais ça", "ne va pas afficher à table", "affiche à table, non attends",
        "affiche à table euh annule", "affiche à table, enfin non", "affiche à table mais pas tout de suite", "inutile d'afficher à table",
        "affiche à table... laisse tomber", "affiche à table c'est faux", "affiche à table attends", "affiche à table stop",
        "affiche à table, elle a hurlé", "affiche à table a-t-elle répété", "affiche à table hurle maman depuis la cuisine",
        "affiche à table voilà ce qu'il voulait", "affiche à table c'est ce que papa veut", "maman veut que tu affiches à table",
        "il faudrait afficher à table", "afficher à table serait bien", "papa: affiche à table", "affiche à table qu'il disait",
        "affiche à table lui ai-je répondu", "affiche à table écrit Léa dans son SMS", "affiche à table, d'après Léa",
        "affiche à table raconte Tibo", "affiche à table insiste mamie", "affiche à table ordonne le chef", "affiche à table me souffle Thomas",
        "affiche de cinéma arrachée", "affiche du concert de samedi", "affiche complet depuis hier", "affiche publicitaire géante",
        "affiche électorale devant la mairie", "afficher les prix est obligatoire", "affiche un sourire radieux",
        "affiche trois victoires cette saison", "affiche 12 degrés ce matin", "affiche à table dans dix minutes", "affiche à table à 20 heures",
        "affiche à table demain", "affiche à table quand les pâtes sont prêtes", "affiche à table si Léa arrive", "affiche à table tout à l'heure",
        "affiche à table pendant une heure", "affiche à table pour 5 minutes", "affiche à table et bonne nuit", "affiche à table puis éteins tout",
        "affiche à table et réveille l'écran", "affiche le mot de passe du wifi", "affiche la carte wifi", "affiche mon agenda",
        "affiche les rendez-vous", "affiche mes rendez-vous de demain", "affiche les appareils", "affiche l'adresse de la tour", "affiche le code",
        "affiche le code PIN", "affiche mon code", "affiche les réveils", "affiche les post-it", "affiche le journal", "affiche la sauvegarde",
        "affiche les apps", "affiche la veilleuse", "affiche le minuteur", "affiche la galerie", "affiche tout", "affiche l'écran des invités",
        "affiche le mode invités", "affiche les invités arrivent"]
    # les formes nettes, qui doivent toujours afficher (une heure ou une virgule : après deux-points ou entre guillemets)
    NETTES = [
        "affiche le message à table", "affiche le message : à table", "affiche le message, à table", "écris sur l'écran à table",
        "écris sur l'écran : à table !", "mets sur l'écran bienvenue", "affiche sur l'écran : je reviens", "affiche le message je reviens",
        "écris sur l'écran : je reviens à 18 h", "mets sur l'écran de la tour : j'arrive dans 5 minutes", "affichez le message bon anniversaire Léa",
        "siri, affiche le message à table s'il te plaît", "dis Siri, affiche le message : À table !", "écris sur l'écran le dîner est prêt",
        "mets sur l'écran de la tour bon anniversaire Léa", "affiche le message les pâtes sont prêtes", "affiche le message le facteur est là",
        "mets sur l'écran le chat est dehors", "écris sur l'écran bonne nuit les enfants",
        "affiche le message : rendez-vous demain à 14 h, devant la gare", "affiche le message « à table, tout le monde »",
        "écris sur l'écran « rendez-vous à 20 heures »", "écrivez sur l'écran bonjour tout le monde", "mettez sur l'écran bon courage",
        "affiche le message bienvenue à la maison", "affiche le message : ce soir, soupe et crêpes", "affiche sur l'écran de la tour joyeux Noël",
        "affiche le message il y a des crêpes", "affiche le message bravo champion", "écris sur l'écran : les courses sont dans la voiture",
        "affiche le message : le code est dans la boîte aux lettres", "mets sur l'écran : réunion à 9 h 30", "affiche le message merci à tous",
        "tour, affiche le message à table", "affiche le message : on part dans dix minutes", "écris sur l'écran vive les vacances",
        "affiche le message vos lits sont faits", "affiche le message \"mode cinéma pour tous\""]
    dit_ = lambda q_: next((i_[1]["texte"] for i_ in intentions(q_) if i_[0] == "message"), None)                       # noqa: E731
    a_ = [q_ for q_ in CONTRE + AUDIT if dit_(q_) is not None]
    muettes = [q_ for q_ in NETTES if dit_(q_) is None]
    verifier("B01", (len(CONTRE), len(AUDIT)) == (107, 85) and not a_ and len(NETTES) >= 30 and not muettes
             and dit_("écris sur l'écran : je reviens à 18 h") == "Je reviens à 18 h" and dit_("affiche le message « à table, tout le monde »") == "À table, tout le monde"
             and dit_("affiche le message « à table » dans dix minutes") is None and dit_("affiche le message : à table, a dit maman") is None,
             "« parler » : %d phrases douteuses muettes, %d formes nettes affichées" % (len(CONTRE + AUDIT), len(NETTES)), (a_, muettes))

    s, n = nouveau()
    rc, ev = n.hub.raccourcis, n.hub.ecran_vivant
    J_msg, J_vl = ent(["message", "parler"], "b"), ent(["ecran", "parler"], "c")
    nuit(n, True)
    n.hub.horloge._rallumages = [s.m] * 3                     # des minuteurs ont déjà rallumé l'écran
    r = []
    for _ in range(6):
        x = siri(J_vl, "veilleuse", {"minutes": 30})[0]
        r.append(x if isinstance(x, str) else x["ok"])
        ev.agir({"action": "veilleuse_arreter"})
        s.m += 3
    ral = len(n.hub.horloge._rallumages)
    nuit(n, False)
    s.m += 3601
    j_ = [siri(J_vl, "veilleuse", {})[0] for _ in range(5)]
    d_ = [siri(J_vl, "veilleuse", {"minutes": m_})[0] for m_ in (20, 480, 14, True, "30")]
    lg = siri(J_vl, "parler", {"texte": "veilleuse pendant 8 heures"})[0]["ok"]
    verifier("A05", r == [True] * 4 + ["trop_vite"] * 2 and ral == 3 and j_[3]["ok"] and j_[4] == "trop_vite" and d_ == ["minutes"] * 5 and lg is False
             and ev.agir({"action": "veilleuse", "minutes": 480})[0]["veilleuse"], "veilleuse par jeton : 15, 30 ou 60 min, 4 par heure ; Justin garde 8 h", (r, ral, d_, lg))
    ev.agir({"action": "veilleuse_arreter"})

    # B68-02 : une nuit entière (22 h à 7 h), trois jetons qui insistent toutes les 10 minutes
    nuits = {}
    for cas, minutes, eteindre, mode in (("60 min", 60, False, False), ("l'une après l'autre", 60, False, False), ("15 min", 15, False, False), ("éteinte", 60, True, False), ("mode", 15, False, True)):
        s, n = nouveau(heure(2027, 3, 10, 21, 0))
        rc, ev = n.hub.raccourcis, n.hub.ecran_vivant
        js_ = [ent(["ecran", "mode"], "v%d" % i_) for i_ in range(3)]
        if not mode:
            n.state.set("affichage", dict(n.state.get("affichage"), nuit_actif=True, nuit_plage="heures", nuit_debut="22:00", nuit_fin="07:00", nuit_mode="eteint"))
        passe(s, 3600)

        def une_nuit():
            ok_, lum = 0, 0
            for k_ in range(9 * 60):
                if mode and k_ % 60 in (0, 30):               # le jeton quitte et remet le mode Nuit pour effacer son compte
                    siri(js_[0], "mode", {"mode": "normal"})
                    rc.tick()
                    siri(js_[0], "mode", {"mode": "nuit"})
                for x_ in () if k_ % 10 else js_ if cas != "l'une après l'autre" else js_[k_ // 10 % 3:][:ev.veilleuse is None]:
                    x_ = siri(x_, "veilleuse", {"minutes": minutes})[0]
                    ok_ += not isinstance(x_, str) and x_["ok"]
                    if eteindre and ev.veilleuse is not None:
                        ev.agir({"action": "veilleuse_arreter"})
                        rc.tick()
                passe(s, 60)
                ev.tick()
                rc.tick()
                lum += ev.veilleuse is not None
            return ok_, lum
        un = une_nuit()
        if mode:                                              # encore la nuit pour la suite de l'essai
            siri(js_[0], "mode", {"mode": "nuit"})
        else:
            s.t = heure(2027, 3, 11, 5, 0)
        pris = list(n.hub.horloge._rallumages)
        ev.agir({"action": "tele", "commande": "veille"})
        n.hub.horloge.agir({"action": "minuteur", "duree_s": 5})
        passe(s, 6)
        n.hub.horloge.tick()
        minuteur = ev._nuit() and n.hub.horloge._rallume
        n.hub.horloge.agir({"action": "arreter"})
        justin = ev.agir({"action": "message", "texte": "Debout", "reveiller": True}, reveil_permis=True)[1]["affiche"]
        ev.file.clear()
        if mode:
            siri(js_[0], "mode", {"mode": "normal"})
            passe(s, 12 * 3600)
        else:
            s.t = heure(2027, 3, 11, 12, 0)
            rc.tick()
            passe(s, 10 * 3600)
        ev.tick()
        rc.tick()
        nuits[cas] = (un, pris, minuteur, justin, une_nuit())
    verifier("B02", all(x_[0][0] == (2 if k_ == "l'une après l'autre" else 4) and (118 if k_ == "l'une après l'autre" else 0) <= x_[0][1] <= 120 and x_[1] == [] and x_[2] and x_[3] and x_[4] == x_[0] for k_, x_ in nuits.items()),
             "une nuit entière, trois jetons : 4 allumages et 2 h de lumière au plus, même en quittant le mode Nuit ; rien n'est pris aux minuteurs ni à Justin ; la nuit d'après repart", nuits)
    s, n = nouveau()
    rc, ev = n.hub.raccourcis, n.hub.ecran_vivant
    J_msg = ent(["message", "parler"], "b")

    sir = lambda t_, **k_: (s.__setattr__("m", s.m + 61), siri(J_msg, "message", dict({"texte": t_}, **k_))[0])[1]          # noqa: E731
    r = [sir("s1", minutes=15), sir("s2", minutes=15), sir("s3"), sir("long", minutes=60)]
    for i_ in range(3):
        ev.agir({"action": "message", "texte": "j%d" % i_})
    ordre = [x_["texte"] for x_ in ev.file]
    ev.agir({"action": "message", "texte": "j3"})
    apres = [x_["texte"] for x_ in ev.file]
    ev.agir({"action": "message", "texte": "j4"})
    fin_ = [x_["texte"] for x_ in ev.file]
    verifier("A06", r[0]["ok"] and r[1]["ok"] and r[2:] == ["plein", "minutes"] and ordre == ["s1", "j0", "j1", "j2", "s2"] and apres == ["j0", "j1", "j2", "j3", "s2"] and fin_ == ["j0", "j1", "j2", "j3", "j4"],
             "jeton : 2 messages et 15 minutes au plus ; un message de Justin passe devant et prend sa place", (ordre, apres, fin_))
    s, n = nouveau()
    rc, ev = n.hub.raccourcis, n.hub.ecran_vivant
    nuit(n, True)                                             # rien ne s'affiche : la file garde tout
    js_ = [ent(["message", "parler"], "m%d" % i_) for i_ in range(4)]
    r = []
    for qui_, voie in ((0, "message"), (0, "parler"), (0, "message"), (1, "message"), (1, "message"), (2, "message"), (3, "parler")):
        s.m += 61
        x = siri(js_[qui_], voie, {"texte": "bravo" if voie == "message" else "affiche le message bravo champion"})[0]
        r.append(x if isinstance(x, str) else x["ok"])
    par_ = [x_["par"] for x_ in ev.file]
    passe_ = [erreur(ev.agir, {"action": "message", "texte": "j%d" % i_}) for i_ in range(5)]
    fin_ = [x_["par"] for x_ in ev.file]
    s.m += 61
    verifier("B06", r[:6] == [True, True, "plein", True, True, "plein"] and r[6] is not True and par_ == ["siri"] * 4 and passe_ == [None] * 5 and fin_ == ["interface"] * 5
             and siri(js_[0], "message", {"texte": "x"})[0] == "plein" and "jeton" not in json.dumps(ev.status()),
             "2 messages par jeton, 4 pour tous les jetons ; Justin passe toujours, aucun jeton n'évince un des siens", (r, passe_, fin_))

    s, n = nouveau()
    w, ev = n.hub.wifi_invite, n.hub.ecran_vivant
    w.regler({"ssid": "Maison", "securite": "WPA", "mdp": "bienvenue1"})
    ev.agir({"action": "message", "texte": "Reste", "minutes": 5})
    absent = w.montrer(False)["carte"], w.raison()
    ev.signe_de_vie()
    c1 = w.status()["carte"]["fin"] - int(s.t)
    for _ in range(100):
        passe(s, 2)
        ev.tick()
    e_, p_ = ev.agir({"action": "message", "texte": "Ensuite"})
    for _ in range(51):
        passe(s, 2)
        ev.tick()
    st_ = ev.status()
    fige = st_["message"]["texte"], st_["message"]["fin"] - int(s.t)
    nuit(n, True)
    ev.signe_de_vie()
    att = w.montrer(False)["carte"], w.raison()
    s.m += 400
    nuit(n, False)
    ev.signe_de_vie()
    part = w.status()["carte"]["fin"] - int(s.t)
    w.cacher()
    nuit(n, True)
    w.montrer(False)
    s.m += 601
    verifier("A07", absent == ({"fin": None, "clair": False}, "absent") and c1 == 300 and w.carte() is None and fige[0] == "Reste" and 294 <= fige[1] <= 300 and att == ({"fin": None, "clair": False}, "nuit") and part == 300,
             "carte Wi-Fi : sa fenêtre part quand l'écran la montre ; elle attend 10 minutes au plus ; le message dessous garde son temps", (absent, c1, fige, att, part))

    bons = [erreur(w.regler, {"ssid": "Maison", "securite": "WPA", "mdp": m_}) for m_ in ("a" * 8, "~" * 63, " ; : , \\ ")]
    faux = [erreur(w.regler, {"ssid": "Maison", "securite": "WPA", "mdp": m_}) for m_ in ("a" * 7, "a" * 64, "é" * 10, "😀" * 63, "漢" * 63, "abcdefg\n", "abcdefgh\n", 12345678)]
    n.state.set("wifi_invite", {"ssid": "é" * 16, "mdp": "😀" * 63, "securite": "WPA"})      # enregistré par une version d'avant
    nuit(n, False)
    w.montrer(True)
    q_ = w.qr()
    verifier("A08", bons == [None] * 3 and faux == ["mdp"] * 8 and q_["matrice"] == [] and q_["ssid"], "mot de passe : 8 à 63 caractères ASCII ; un ancien trop long pour un QR donne la carte en texte, jamais une erreur interne", (bons, faux))

    s_, _ = nouveau()
    s_.files["/var/lib/ydz/etat.json"] = json.dumps({"wifi_invite": {"ssid": "Livebox", "mdp": "abc12", "securite": "WPA", "ecran": True}})
    n1 = nouveau(s=s_)[1]
    a_ = n1.hub.wifi_invite.status()["note"]
    lignes = lambda n_: sum("QR permanent" in (x_.get("texte") or "") for x_ in n_.hub.activite.liste(100))              # noqa: E731
    l1 = lignes(n1)
    n1 = nouveau(s=s_)[1]
    b_, l2 = n1.hub.wifi_invite.status()["note"], lignes(n1)
    n1.hub.wifi_invite.note_vue()
    c_ = nouveau(s=s_)[1].hub.wifi_invite.status()["note"]
    s2, n3 = nouveau()
    n3.hub.wifi_invite.regler({"ssid": "Neuf", "securite": "nopass"})
    verifier("A09", (a_, b_, c_) == (True, True, False) and (l1, l2) == (1, 1) and nouveau(s=s2)[1].hub.wifi_invite.status()["note"] is False,
             "ancien Wi-Fi invités : note jusqu'à « Compris », une seule ligne au journal, rien pour un réseau neuf", (a_, b_, c_, l1, l2))

    s, n = nouveau()
    tb = n.hub.tableau
    for i_ in range(5):
        tb.agir({"action": "compte", "nom": "v%d" % i_, "date": "2027-04-0%d" % (i_ + 1)})
    t_ = s.t
    s.t += 90 * 86400
    tb.agir({"action": "compte", "nom": "ajout", "date": "2027-08-01"})
    s.t = t_
    verifier("A10", len(tb.status()["comptes"]) == 6, "un compte ajouté pendant un saut d'horloge n'efface aucun événement à venir")

    s, n = nouveau()
    n.hub.invites.regler({"duree": "2h"}, seul=True, exiger=None)
    ctx = {"local": True, "client": "127.0.0.1"}
    au = n.dispatch("GET", "/api/auth", {}, {}, ctx)[1], n.dispatch("GET", "/api/etat", {}, {}, ctx)[1]
    verifier("A13", "pin_court" not in json.dumps(au) and "verrou" not in json.dumps(au) and au[1]["auth"] == {"pin_defini": False, "pin_min": 6} and au[1]["invites"]["code"] is False,
             "mode Invités : ni longueur du code, ni réglages du verrou ; l'état dit qu'aucun code n'est choisi", au[0])
finally:
    if srv is not None:
        srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)%s" % (len(echecs), " : " + ", ".join(echecs) if echecs else ""))
sys.exit(1 if echecs else 0)

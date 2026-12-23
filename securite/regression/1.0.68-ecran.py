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
    veille = (tele(commande="veille")["ecran"]["en_veille"], ev.sortie("jour") if not n.hub.screen.path else "eteint")
    reveil = tele(commande="allumer")["ecran"]["en_veille"]
    v1 = tele(commande="page", page="veilleuse")["veilleuse"]
    tele(commande="page", page="accueil")
    verifier("T1", r == ["accueil", "scene", "agenda", "musique"] and [x["decal"] for x in d] == [1, 2, 1, 0] and d[0]["page"] is None and d[3]["n"] == 8,
             "pages, page suivante et précédente, retour à la normale : un numéro par ordre", d)
    verifier("T2", veille == (True, "eteint") and reveil is False and v1 and ev.status()["veilleuse"] is None, "veille, réveil, veilleuse ; choisir une page éteint la veilleuse", (veille, reveil))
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
    b = siri(J_etat, "parler", {"texte": "affiche à table"})[0]["ok"], siri(J_etat, "parler", {"texte": "veilleuse"})[0]["ok"]
    verifier("S2", a == ("non_permis",) * 4 and b == (False, False) and ev.status()["message"] is None and ev.status()["veilleuse"] is None,
             "sans la case cochée : refusé, par la route comme par la phrase ; une permission n'ouvre pas l'autre", (a, b))
    r, ctx = siri(J_msg, "message", {"texte": "Secret du soir"})
    r2 = siri(J_msg, "message", {"texte": "encore"})[0]
    s.m += 61
    r3 = siri(J_msg, "parler", {"texte": "affiche à table"})[0]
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
    siri(J_msg, "parler", {"texte": "affiche réveille-toi vite"})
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
            "affiche à table et mets la musique", "affiche " + "très " * 30, "on m'a demandé si l'écran affiche à table"]
    trop = [q for q in rien if any(i[0] == "message" for i in intentions(q))]
    oui = {"affiche à table": "À table", "Dis Siri, affiche : à table !": "À table !", "écris le dîner est prêt sur l'écran": "Le dîner est prêt", "affiche sur l'écran de la tour bon anniversaire Léa": "Bon anniversaire Léa",
           "affiche on part dans dix minutes s'il te plaît": "On part dans dix minutes"}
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
    ph1 = hub.photos._reglages()[1]
    passe(s, 7201)
    hub.invites.tick()
    fini = (hub.invites.actif(), n.state.get("invites"), hub.photos._reglages()[1])
    verifier("I7", ph1 == "cadre" and fini == (False, {"actif": False}, "tout"), "photos : « tout » devient « cadre » pendant le mode ; fin à l'heure, tout revient", (ph1, fini))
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
finally:
    if srv is not None:
        srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)%s" % (len(echecs), " : " + ", ".join(echecs) if echecs else ""))
sys.exit(1 if echecs else 0)

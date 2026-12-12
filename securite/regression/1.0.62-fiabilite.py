#!/usr/bin/env python3
"""Régression 1.0.62 — « Fiabilité ».

    python3 securite/regression/1.0.62-fiabilite.py [dossier src]

Démon simulé EN MÉMOIRE (horloge fausse ; serveur HTTP sur un port libre de 127.0.0.1, jamais ydzd --sim). Les dossiers
des apps sont de VRAIS dossiers temporaires (liens symboliques réels) : /srv/ydz est relu sous le dossier d'essai.
Vérifie, point par point :
  1. dossiers d'apps revérifiés à chaque démarrage : lien posé APRÈS l'installation (vers l'état du démon, vers /etc,
     sous-dossier de données remplacé par un lien) -> démarrage, redémarrage, mise à jour refusés (rien de lancé),
     message clair, ligne au journal, alerte unique ; app saine -> démarre, y compris si /srv/ydz est lui-même un lien
     vers un disque ; contrôle au démarrage du démon : app au montage devenu interdit arrêtée, une alerte ;
  2. alerte « aucune sauvegarde réussie depuis N jours » : seulement si la sauvegarde est configurée, au passage du seuil
     puis au plus une tous les 3 jours, même après un redémarrage du démon ; seuil réglable (3, 7, 14, 30, jamais) ;
     message utile (PC éteint) ; bandeau d'accueil (état) ;
  3. place avant une mise à jour : YDZ OS (installation, téléchargement, nuit) et apps (une, toutes) refusées AVANT de
     commencer, sans rien toucher, message avec ce qui manque ; assez de place -> ça part ;
  4. disque du PC plein : reconnu, morceau de l'envoi retiré, pas de boucle (aucun envoi tant que la place manque, une
     sonde « du » toutes les 6 h au plus), une alerte, état « dégradé » ; la dernière sauvegarde vérifiée n'est jamais
     effacée avant qu'une plus récente soit vérifiée ; reprise quand la place revient ;
  5. compte rendu de chaque contrôle (10 gardés) : date, durée, taille, fichiers, étapes relues, résultat, raison ;
  6. mesure du débit au calme : repoussée (sauvegarde, processeur, réseau, mise à jour), faite au plus tard 24 h après,
     raison publiée, réglage coupé -> à l'heure, économie « jamais » jamais forcée ;
  7. « Qui utilise le processeur » : 8 processus, nom court seulement (ligne de commande jamais lue), app d'après le
     groupe de contrôle, part des conteneurs, phrase ; calculé à la demande seulement ; route refusée aux anonymes, rien
     dans l'espace visiteurs.
"""
import hashlib
import io
import json
import os
import posixpath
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
TMP = tempfile.mkdtemp(prefix="ydz-1062-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import apps as AP               # noqa: E402
from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import paquet as PQ             # noqa: E402
from ydz import photos as PH             # noqa: E402
from ydz import processus as PR          # noqa: E402
from ydz import reseau as RS             # noqa: E402
from ydz import sauvegarde as SV         # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import Res               # noqa: E402

MJ.DOSSIER = os.path.join(TMP, "maj")
os.makedirs(MJ.DOSSIER)
PQ.JOURNAL = os.path.join(TMP, "paquets.log")
PQ.SAUVEGARDES = os.path.join(TMP, "sauvegardes-paquets")
SV.DOSSIER_TMP = os.path.join(TMP, "travail")
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
# état du démon et dossier des données des apps : de vrais dossiers (comme /var/lib/ydz et /var/lib/ydz/donnees)
ETAT = os.path.join(TMP, "etat")
AP.ETAT_DEMON = ETAT
AP.DATA_DIR = os.path.join(ETAT, "donnees")
PH.DOSSIER = os.path.join(ETAT, "cadre-photo")
for d in (AP.DATA_DIR, PH.DOSSIER, os.path.join(TMP, "srv", "ydz", "films")):
    os.makedirs(d)
echecs = []
CONF = "noeuds=forge\nrole=forge\n"
PIN = "482915"

# /srv/ydz est relu sous TMP : realpath résout les VRAIS liens du dossier d'essai ; ce qui reste sous TMP/srv est
# rendu sous /srv (comme sur la tour), le reste garde son chemin réel (TMP/etat = l'état du démon, /etc…)
REEL = posixpath.realpath


def faux_realpath(p, **k):
    if p == "/srv/ydz" or p.startswith("/srv/ydz/"):
        r = REEL(TMP + p, **k)
        return r[len(TMP):] if r.startswith(TMP + "/srv/") or r == TMP + "/srv" else r
    return REEL(p, **k)


posixpath.realpath = faux_realpath


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-5s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""),
          flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h, mi, s=0):
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


DOCKER = []
IMAGE = {"taille": 500_000_000}


def faux_docker(argv, input=None):
    DOCKER.append(list(argv))
    if argv[1:3] == ["compose", "version"]:
        return "2.26.1\n"
    if argv[1:3] == ["image", "inspect"]:
        return "%d\n" % IMAGE["taille"] if "{{.Size}}" in argv else ""
    if argv[1] == "compose" and "config" in argv:
        return "jellyfin/jellyfin:latest\n"
    return ""


def nouveau(s=None, t=None):
    """Un démon simulé (tâches synchrones). Avec `s` : le MÊME système (fichiers gardés) : redémarrage du démon."""
    if s is None:
        s = SimSystem("forge", BASE)
        s.t = heure(2027, 3, 10, 12, 0) if t is None else t
        s.m = 1000.0
        s.now = lambda: s.t
        s.monotonic = lambda: s.m
        s._cmd_docker = faux_docker
    node = Node(s, config.Config(*config.parse_conf(CONF)), BASE, sync_tasks=True)
    node.local.open = False
    node.hub.notifs.reglages()
    node.hub.fan.hottest = 50.0
    alertes = []
    node.hub.relais.append(alertes.append)
    return s, node, alertes


def avancer(s, sec):
    s.t += sec
    s.m += sec


def code(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return e


def cmds(motif):
    return [c for c in DOCKER if motif in " ".join(c)]


try:
    # =============================================================================== 1. dossiers d'apps à chaque démarrage
    s, node, al = nouveau()
    ap = node.apps
    films = os.path.join(TMP, "srv", "ydz", "films")
    t = ap.install("jellyfin", {"MEDIAS": "/srv/ydz/films"})
    inst = node.state.get("apps").get("jellyfin") or {}
    verifier("D1", t.state == "ok" and inst.get("reglages", {}).get("MEDIAS") == "/srv/ydz/films" and len(cmds(" up ")) == 1,
             "app saine (dossier /srv/ydz/films, données sous l'emplacement des apps) : installée et démarrée", t.message)
    # un lien posé APRÈS l'installation, à la place du dossier, vers l'état du démon
    os.rename(films, films + ".vrai")
    os.symlink(ETAT, films)
    del DOCKER[:]
    del al[:]
    e1 = code(ap.start, "jellyfin")
    e2 = code(ap.restart, "jellyfin")
    e3 = code(ap.update, "jellyfin")
    verifier("D2", all(e is not None and e.status == 409 and e.code == "dossier_interdit" for e in (e1, e2, e3))
             and not cmds(" up ") and not cmds(" restart") and not cmds(" pull")
             and "Dossier des médias" in e1.message and "ne démarre pas" in e1.message and ETAT not in e1.message,
             "lien vers l'état du démon posé après l'installation : démarrer, redémarrer, mettre à jour refusés, rien de lancé",
             e1 and e1.message)
    crit = [a for a in al if a["type"] == "app" and a["niveau"] == "crit"]
    verifier("D3", len(crit) == 1 and "Jellyfin" in crit[0]["texte"],
             "une seule alerte (critique) pour ce refus, même répété trois fois", [a["texte"] for a in crit])
    # réglages : le même dossier est refusé dès la validation ; monter /srv/ydz entier reste permis (un lien DANS un dossier
    # monté se résout dans le conteneur, pas sur la tour)
    e4 = code(ap.configure, "jellyfin", {"MEDIAS": "/srv/ydz/films"})
    t = ap.configure("jellyfin", {"MEDIAS": "/srv/ydz"})
    os.unlink(films)
    os.rename(films + ".vrai", films)
    verifier("D4", e4 is not None and e4.status == 400 and "mène à YDZ" in e4.message and t.state == "ok",
             "réglages : le dossier qui mène à l'état est refusé dès la validation ; /srv/ydz entier reste permis",
             (e4 and e4.message, t.message))
    ap.configure("jellyfin", {"MEDIAS": "/srv/ydz/films"})
    # lien vers le système (/etc) : hors des disques de données
    os.rename(films, films + ".vrai")
    os.symlink("/etc", films)
    del DOCKER[:]
    e = code(ap.start, "jellyfin")
    e_reg = code(AP.check_settings, ap.catalog["jellyfin"], {"MEDIAS": "/srv/ydz/films"})
    os.unlink(films)
    os.rename(films + ".vrai", films)
    verifier("D5", e is not None and e.code == "dossier_interdit" and not cmds(" up ") and e_reg is not None
             and e_reg.status == 400 and "hors des disques" in e_reg.message,
             "lien vers /etc : démarrage refusé, et refusé dès les réglages", (e and e.message, e_reg and e_reg.message))
    # sous-dossier de données remplacé par un lien (un conteneur qui écrit dans ses données ne peut pas viser l'état)
    config_dir = os.path.join(AP.DATA_DIR, "jellyfin", "config")
    os.makedirs(os.path.dirname(config_dir), exist_ok=True)
    if os.path.isdir(config_dir):
        os.rmdir(config_dir)
    os.symlink(ETAT, config_dir)
    del DOCKER[:]
    e = code(ap.restart, "jellyfin")
    os.unlink(config_dir)
    os.makedirs(config_dir)
    verifier("D6", e is not None and "« config »" in e.message and "ses données" in e.message and not cmds(" restart"),
             "sous-dossier de données « config » remplacé par un lien vers l'état : redémarrage refusé", e and e.message)
    # app saine : démarre
    del DOCKER[:]
    t = ap.start("jellyfin")
    verifier("D7", t.state == "ok" and len(cmds(" up ")) == 1 and "jellyfin" not in ap.refusees,
             "dossiers redevenus sains : l'app démarre (et le refus est oublié)", t.message)
    # /srv/ydz lui-même lien vers un disque : toujours sain
    disque = os.path.join(TMP, "disque")
    os.rename(os.path.join(TMP, "srv", "ydz"), disque)
    os.symlink(disque, os.path.join(TMP, "srv", "ydz"))
    del DOCKER[:]
    t = ap.restart("jellyfin")
    e_reg = code(AP.check_settings, ap.catalog["jellyfin"], {"MEDIAS": "/srv/ydz/films"})
    verifier("D8", t.state == "ok" and cmds(" restart") and e_reg is None and AP.racines_reelles().count(disque) == 1,
             "/srv/ydz est un lien vers un disque : l'app redémarre, ses réglages restent valides", (t.message, e_reg))
    os.unlink(os.path.join(TMP, "srv", "ydz"))
    os.rename(disque, os.path.join(TMP, "srv", "ydz"))
    # contrôle au démarrage du démon (conteneurs relancés par Docker lui-même) : l'app est arrêtée, une alerte
    os.rename(films, films + ".vrai")
    os.symlink(ETAT, films)
    s2, node2, al2 = nouveau(s=s)                       # redémarrage du démon (même système, même état)
    node2.collector._slow["docker"] = {"dispo": True, "conteneurs": [
        {"nom": "ydz-jellyfin-jellyfin-1", "image": "jellyfin/jellyfin:latest", "etat": "running", "statut": "Up", "app": "jellyfin"}]}
    del DOCKER[:]
    fait1 = node2.apps.tick_controle(True)
    stop1 = len(cmds(" stop"))
    fait2 = node2.apps.tick_controle(True)              # moins de 15 min après : rien
    avancer(s2, AP.CONTROLE_FOND_S + 1)
    fait3 = node2.apps.tick_controle(True)              # 15 min après : revérifié (toujours interdit : pas de 2e alerte)
    crit2 = [a for a in al2 if a["type"] == "app" and a["niveau"] == "crit"]
    verifier("D9", fait1 and not fait2 and fait3 and stop1 == 1 and len(crit2) == 1 and "arrêtée" in crit2[0]["texte"],
             "démarrage du démon : app au montage devenu interdit arrêtée (docker compose stop), une seule alerte, revérifiée "
             "toutes les 15 min", (stop1, [a["texte"] for a in crit2]))
    os.unlink(films)
    os.rename(films + ".vrai", films)
    avancer(s2, AP.CONTROLE_FOND_S + 1)
    del DOCKER[:]
    node2.apps.tick_controle(True)
    verifier("D10", not cmds(" stop") and "jellyfin" not in node2.apps.refusees and node2.apps.tick_controle(False) is False,
             "dossier corrigé : plus rien d'arrêté ; Docker absent : aucun contrôle de fond")
    src = open(os.path.join(BASE, "lib", "ydz", "apps.py"), encoding="utf-8").read()
    verifier("D11", src.count("self._controler(task, app_id") >= 3 and "self._controler(None, app_id, app)" in src,
             "contrôle placé juste avant chaque « up » / « restart » lancé par le démon (installation, réglages, démarrage, "
             "redémarrage, mise à jour)")

    # =============================================================================== 2. aucune sauvegarde depuis N jours
    s, node, al = nouveau(t=heure(2027, 3, 1, 12, 0))
    sv = node.hub.sauvegarde
    sv.pc_allume = lambda r: False                     # le PC est éteint : le cas normal
    sv.lancer = lambda manuel=True: None
    t0 = s.t
    node.state.set("sauvegarde_etat", {"dernier_ok": int(t0)})
    node.state.set("sauvegarde", dict(SV.DEFAUTS, actif=False, hote="192.168.1.23"))
    for _ in range(10 * 24 * 60 // 10):
        avancer(s, 600)
        sv.planifier()
    r1 = [a for a in al if "Aucune sauvegarde réussie" in a["texte"]]
    node.state.set("sauvegarde", dict(SV.DEFAUTS, actif=True, hote=None))
    sv.conf.vals["wol_ip"] = ""
    for _ in range(24 * 6):
        avancer(s, 600)
        sv.surveiller_retard()
    r2 = [a for a in al if "Aucune sauvegarde réussie" in a["texte"]]
    verifier("R1", not r1 and not r2 and sv.status()["retard"] is None,
             "sauvegarde coupée, ou sans adresse de PC : aucune alerte de retard, aucun bandeau")
    s, node, al = nouveau(t=heure(2027, 3, 1, 12, 0))
    sv = node.hub.sauvegarde
    sv.pc_allume = lambda r: False
    sv.lancer = lambda manuel=True: None
    node.state.set("sauvegarde", dict(SV.DEFAUTS, actif=True, hote="192.168.1.23"))
    node.state.set("sauvegarde_etat", {"dernier_ok": int(s.t)})
    vus = []
    for i in range(30 * 24 * 6):
        avancer(s, 600)
        sv.planifier()
        if i == 6 * 24 * 6 + 20:                       # au 7e jour moins un peu : rien encore
            vus.append(len([a for a in al if "Aucune sauvegarde" in a["texte"]]))
        if i == 15 * 24 * 6:                           # le démon redémarre au milieu (même état)
            s, node, al_b = nouveau(s=s)
            node.hub.relais.append(al.append)
            sv = node.hub.sauvegarde
            sv.pc_allume = lambda r: False
            sv.lancer = lambda manuel=True: None
    r = [a for a in al if "Aucune sauvegarde réussie" in a["texte"]]
    ecarts = [round((b["heure"] - a["heure"]) / 86400, 2) for a, b in zip(r, r[1:])]
    verifier("R2", vus == [0] and len(r) == 8 and r[0]["niveau"] == "warn" and "depuis 7 jours" in r[0]["texte"]
             and "allume ton PC" in r[0]["texte"] and all(x >= 3 for x in ecarts) and max(ecarts) <= 3.01,
             "seuil de 7 jours (défaut) : alerte au passage, puis une tous les 3 jours (30 jours : 8), même après un "
             "redémarrage du démon ; message « allume ton PC »", (len(r), ecarts, r[0]["texte"] if r else ""))
    st = node.hub.snapshot(node.status())["sauvegarde"]
    verifier("R3", st["retard"] and st["retard"]["jours"] == 30 and st["retard"]["seuil"] == 7 and not st["retard"]["pc_plein"]
             and st["alerte_jours"] == 7 and "controles" not in st,
             "bandeau de l'accueil : /api/etat porte le retard (jours, seuil) ; les comptes rendus n'y sont pas", st["retard"])
    codes = [code(sv.regler, {"alerte_jours": v}) for v in (5, "7", True, -1, 365)]
    ok = [sv.regler({"alerte_jours": v})["alerte_jours"] for v in (3, 14, 30, 0, 7)]
    verifier("R4", all(c is not None and c.status == 400 for c in codes) and ok == [3, 14, 30, 0, 7],
             "seuil réglable : 3, 7, 14, 30 jours ou 0 (jamais) ; toute autre valeur refusée")
    sv.regler({"alerte_jours": 0})
    del al[:]
    for _ in range(10 * 24 * 6):
        avancer(s, 600)
        sv.planifier()
    verifier("R5", not [a for a in al if "Aucune sauvegarde" in a["texte"]] and sv.status()["retard"] is None,
             "« jamais » : plus aucune alerte ni bandeau")

    # =============================================================================== 3. place avant une mise à jour
    s, node, al = nouveau()
    ap = node.apps
    ap.install("jellyfin", {"MEDIAS": "/srv/ydz/films"})
    s.vfs["/"] = (32 * 10**9, 600 * 10**6)
    IMAGE["taille"] = 500_000_000
    del DOCKER[:]
    e = code(ap.update, "jellyfin")
    verifier("M1", e is not None and e.status == 507 and e.code == "place" and not cmds(" pull") and not cmds(" up ")
             and e.extra.get("manque") == 1_300_000_000 - 600_000_000 and "Libère au moins 700 Mo" in e.message
             and "Rien n'a été touché" in e.message,
             "mise à jour d'app sans la place (image 500 Mo -> 1,3 Go demandés, 600 Mo libres) : refusée avant tout, "
             "ce qui manque est dit", e and e.message)
    node.state.set("apps_maj", {"jellyfin": {"maj_disponible": True, "verifie_le": int(s.t), "empreinte": "x"}})
    e = code(ap.update_all)
    verifier("M2", e is not None and e.code == "place" and not cmds(" pull"), "« Tout mettre à jour » : même refus, aucune "
             "app commencée", e and e.message)
    s.vfs["/"] = (32 * 10**9, 5 * 10**9)
    t = ap.update("jellyfin")
    verifier("M3", t.state == "ok" and cmds(" pull") and cmds(" up "), "assez de place : la mise à jour part", t.message)
    # YDZ OS : une version prête (zip de 4 Mo vérifié)
    mj = node.hub.majydz
    brut = b"PK" + b"\0" * (4 * 10**6 - 2)
    with open(os.path.join(MJ.DOSSIER, "ydz-9.9.1.zip"), "wb") as f:
        f.write(brut)
    with open(os.path.join(MJ.DOSSIER, "ydz-9.9.1.json"), "w") as f:
        json.dump({"version": "9.9.1", "taille": len(brut), "sha256": hashlib.sha256(brut).hexdigest(), "notes": ""}, f)
    mj._regler(releases=[{"version": "9.9.1", "nom": "Fiabilité", "fichier": "paquets/ydz-9.9.1.zip", "taille": len(brut),
                          "sha256": hashlib.sha256(brut).hexdigest(), "notes": ""}])
    s.vfs["/"] = (32 * 10**9, 100 * 10**6)
    s.spawned = []
    e = code(mj.installer)
    besoin = len(brut) * MJ.MARGE_INSTALLATION + MJ.PLANCHER_MAJ
    verifier("M4", e is not None and e.status == 507 and e.code == "place" and e.extra.get("besoin") == besoin
             and not os.path.exists(os.path.join(MJ.DOSSIER, MJ.CHAINE)) and not s.spawned and "9.9.1" in e.message,
             "YDZ OS 9.9.1 (4 Mo) : 170 Mo demandés, 100 Mo libres : installation refusée avant la chaîne, rien de lancé",
             e and e.message)
    mj._regler(auto_nuit=True)
    s.t = heure(2027, 3, 11, 4, 5)
    del al[:]
    n1 = mj.planifier_nuit()
    avancer(s, 600)
    n2 = mj.planifier_nuit()
    nuit = [a for a in al if a["type"] == "maj_ydz"]
    journal = open(PQ.JOURNAL, encoding="utf-8").read() if os.path.exists(PQ.JOURNAL) else ""
    verifier("M5", n1 is False and n2 is False and len(nuit) == 1 and nuit[0]["niveau"] == "warn" and "pas installée" in nuit[0]["texte"]
             and "Libère au moins" in nuit[0]["texte"] and "installation de nuit refusée" in journal
             and not os.path.exists(os.path.join(MJ.DOSSIER, MJ.CHAINE)),
             "installation automatique de 04:00 : même règle, une alerte (une fois par nuit) et une ligne au journal",
             [a["texte"] for a in nuit])
    telecharge = []
    mj._telecharger = lambda url, maxi, timeout=300: telecharge.append(url) or b""
    e = None
    try:
        mj.telecharger_une({"version": "9.9.2", "fichier": "paquets/ydz-9.9.2.zip", "taille": 30 * 10**6, "sha256": "0" * 64})
    except MJ.ErreurMaj as ex:
        e = ex
    verifier("M6", e is not None and "pas assez de place pour télécharger" in str(e) and not telecharge,
             "téléchargement d'un paquet : refusé AVANT de télécharger quand la place manque", e)
    s.vfs["/"] = (32 * 10**9, 5 * 10**9)
    ch = mj.installer()
    verifier("M7", ch and ch.get("versions") == ["9.9.1"] and os.path.exists(os.path.join(MJ.DOSSIER, MJ.CHAINE)),
             "assez de place : la chaîne d'installation part")
    os.remove(os.path.join(MJ.DOSSIER, MJ.CHAINE))

    # =============================================================================== 4 et 5. disque du PC plein, comptes rendus
    DONNEES = os.path.join(TMP, "donnees-sv")
    os.makedirs(os.path.join(DONNEES, "etc"))
    for i in range(5):
        with open(os.path.join(DONNEES, "etc", "f%d.conf" % i), "w") as f:
            f.write("valeur=%d\n" % i * 40)
    PC = {"allume": True, "fichiers": {}, "plein": False, "libre": 10 * 10**6, "rallonge": b""}
    SMB = []

    def chiffre(data, phrase):
        cle = hashlib.sha256(phrase.encode()).digest()
        return b"Salted__" + hashlib.sha256(cle).digest()[:8] + bytes(b ^ cle[i % 32] for i, b in enumerate(data))

    def dechiffre(data, phrase):
        cle = hashlib.sha256(phrase.encode()).digest()
        ok = data[:8] == b"Salted__" and data[8:16] == hashlib.sha256(cle).digest()[:8]
        return ok, bytes(b ^ cle[i % 32] for i, b in enumerate(data[16:]))

    class Proc:
        def __init__(self, out, rc):
            self.stdout = self
            self._b, self.returncode = io.BytesIO(out), rc

        def read(self, n=-1):
            return self._b.read(n)

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            return self.returncode

        def kill(self):
            pass

        def close(self):
            pass

    def run_sv(argv, input=None, timeout=30, env=None):
        if argv[:2] == ["openssl", "enc"] and "-d" not in argv:
            src, dest = argv[argv.index("-in") + 1], argv[argv.index("-out") + 1]
            with open(src, "rb") as f:
                data = f.read()
            with open(dest, "wb") as f:
                f.write(chiffre(data, env["YDZ_PHRASE"]))
            return Res(0, "", "")
        if argv == ["smbclient", "--help"]:
            return Res(0, "  --client-protection=sign|encrypt|off\n", "")
        if argv[0] == "smbclient":
            c = argv[argv.index("-c") + 1]
            SMB.append(c.split(" ")[0])
            if c.startswith("put "):
                local, distant = [x.strip('"') for x in c[4:].split('" "')]
                if PC["plein"]:
                    PC["fichiers"][distant] = b"morceau"
                    return Res(1, "", "putting file %s\nNT_STATUS_DISK_FULL closing remote file\n" % distant)
                with open(local, "rb") as f:
                    PC["fichiers"][distant] = f.read()
                return Res(0, "putting file\n", "")
            if c.startswith("ls "):
                return Res(0, "".join("  %s   A   %d  Mon Mar  1 09:00:00 2027\n" % (k, len(v)) for k, v in PC["fichiers"].items()), "")
            if c.startswith("del "):
                for n_ in c.split('"')[1::2]:
                    PC["fichiers"].pop(n_, None)
                return Res(0, "", "")
            if c == "du":
                return Res(0, "\n\t\t2000000 blocks of size 1024. %d blocks available\nTotal number of bytes: 1\n" % (PC["libre"] // 1024), "")
        return Res(0, "", "")

    def processus_sv(argv, env=None, erreurs=False):
        fsize = None
        if argv[0] == "prlimit":
            fsize, argv = int(argv[1].split("=")[1]), argv[argv.index("--") + 1:]
        if argv[0] == "smbclient":
            c = argv[argv.index("-c") + 1]
            distant, local = c[5:-1].split('" "')
            if distant not in PC["fichiers"]:
                return Proc(b"NT_STATUS_OBJECT_NAME_NOT_FOUND\n", 1)
            data = PC["fichiers"][distant] + PC["rallonge"]
            with open(local, "wb") as f:
                f.write(data[:fsize] if fsize is not None else data)
            if fsize is not None and len(data) > fsize:
                return Proc(b"getting file\n", -25)
            return Proc(b"getting file\n", 0)
        if argv[:3] == ["openssl", "enc", "-d"]:
            with open(argv[argv.index("-in") + 1], "rb") as f:
                ok_, clair = dechiffre(f.read(), env["YDZ_PHRASE"])
            return Proc(clair if ok_ else b"\0" * 32, 0 if ok_ else 1)
        return Proc(b"", 127)

    s, node, al = nouveau(t=heure(2027, 3, 1, 9, 0))
    s.run, s.processus = run_sv, processus_sv
    sv = node.hub.sauvegarde
    sv.sources = (os.path.join(DONNEES, "etc"),)
    sv.pc_allume = lambda r: PC["allume"]
    node.state.set("sauvegarde", dict(SV.DEFAUTS, actif=True, hote="192.168.1.23", garder=1))
    sv.reglages()
    sv.lancer(manuel=True)                                   # A : envoyée et vérifiée
    A = sv.derniere()["fichier"]
    avancer(s, 3600)
    PC["rallonge"] = b"x"                                    # B : envoyée, mais la relecture ne correspond pas
    sv.lancer(manuel=True)
    B = sv.derniere()["fichier"]
    PC["rallonge"] = b""
    apres_b = sorted(PC["fichiers"])
    verifier("P1", sv.derniere()["verifiee"] == "non" and A in PC["fichiers"] and B in PC["fichiers"],
             "garder 1 : la nouvelle (B) n'est pas vérifiée : l'ancienne vérifiée (A) reste sur le PC", apres_b)
    avancer(s, 3600)
    sv.lancer(manuel=True)                                   # C : vérifiée ; B (jamais vérifiée) part, A reste encore
    C = sv.derniere()["fichier"]
    apres_c = sorted(PC["fichiers"])
    avancer(s, 3600)
    sv.lancer(manuel=True)                                   # D : A part enfin (C est la dernière vérifiée)
    D = sv.derniere()["fichier"]
    verifier("P2", apres_c == sorted([A, C]) and sorted(PC["fichiers"]) == sorted([C, D])
             and node.state.get("sauvegarde_etat")["derniere_verifiee"]["fichier"] == D,
             "le ménage n'efface la dernière vérifiée qu'une fois une plus récente vérifiée à son tour", (apres_c, sorted(PC["fichiers"])))
    # disque plein
    PC["plein"] = True
    avant = {k: v for k, v in PC["fichiers"].items()}
    del al[:]
    del SMB[:]
    avancer(s, 3600)
    sv.lancer(manuel=True)
    E = nom_e = sv.derniere()
    plein_alertes = [a for a in al if a["type"] == "sauvegarde"]
    st = sv.status()
    verifier("P3", E["ok"] is False and "plein" in E["erreur"] and PC["fichiers"] == avant and "del" in SMB
             and st["degrade"] and st["degrade"]["raison"] == "pc_plein" and st["degrade"]["quoi_faire"]
             and len(plein_alertes) == 1 and "disque du PC est plein" in plein_alertes[0]["texte"]
             and "anciennes sont gardées" in plein_alertes[0]["texte"],
             "disque du PC plein : reconnu, morceau de l'envoi retiré, anciennes sauvegardes intactes, une alerte claire, "
             "état « dégradé » avec quoi faire", (E["erreur"], [a["texte"] for a in plein_alertes]))
    del SMB[:]
    del al[:]
    node.state.set("sauvegarde", dict(sv.reglages(), intervalle_h=6))
    for _ in range(3 * 24 * 60):                             # 3 jours, PC allumé, planification chaque minute
        avancer(s, 60)
        sv.planifier()
    verifier("P4", SMB.count("put") == 0 and 10 <= SMB.count("du") <= 13 and not [a for a in al if "plein" in a["texte"]]
             and PC["fichiers"] == avant,
             "pas de boucle : 3 jours PC allumé, aucun envoi, au plus une sonde de place (« du ») toutes les 6 h, aucune "
             "nouvelle alerte", (SMB.count("put"), SMB.count("du")))
    PC["plein"], PC["libre"] = False, 900 * 10**6
    del SMB[:]
    for _ in range(7 * 60):
        avancer(s, 60)
        sv.planifier()
    verifier("P5", SMB.count("put") == 1 and sv.derniere()["ok"] and sv.status()["degrade"] is None,
             "la place revient (vue par la sonde) : une sauvegarde repart toute seule, le mode dégradé s'efface", SMB)
    # comptes rendus
    cr = sv.controles()
    c0 = cr[0]
    cB = [c for c in cr if c["resultat"] == "non"]
    verifier("P6", c0["resultat"] == "oui" and c0["relu"] == list(SV.ETAPES_CONTROLE) and isinstance(c0["fichiers"], int)
             and c0["fichiers"] >= 6 and c0["taille"] and isinstance(c0["duree_s"], int) and c0["t"] == sv.derniere()["t"]
             and cB and cB[0]["raison"] == SV.RAISONS["taille"] and cB[0]["relu"] == ["Fichier relu sur le PC"],
             "compte rendu : date, durée, taille, fichiers, étapes relues ; en cas d'échec, la raison en clair",
             json.dumps(cr[:2], ensure_ascii=False)[:300])
    for _ in range(9):
        avancer(s, 3600)
        sv.lancer(manuel=True)
    cr = sv.controles()
    verifier("P7", len(cr) == 10 and cr[0]["t"] > cr[-1]["t"] and len(node.state.get("sauvegarde_etat")["controles"]) == 10,
             "10 comptes rendus gardés, du plus récent au plus ancien")

    # =============================================================================== 6. mesure du débit au calme
    s, node, al = nouveau(t=heure(2027, 3, 1, 12, 0))
    rs = node.hub.reseau
    MESURES = []
    RS.mesurer_controle = lambda sys_, n_sondes=8: MESURES.append(sys_.now()) or {
        "t": int(sys_.now()), "down_mbps": 120.0, "up_mbps": 20.0, "ping_ms": 20.0, "gigue_ms": 1.0, "perte_pct": 0.0,
        "passerelle": True, "dns": True, "internet": True}
    node._raw = dict(node._raw, cpu=5.0, charge=[0.2, 0.2, 0.2], reseau={"rx_bps": 10_000, "tx_bps": 5_000})
    rs.regler_controle({"intervalle_min": 60})
    calme_defaut = rs.controle_reglages()["calme"]
    rs._controle_horaire()
    avancer(s, 60)
    rs._controle_horaire()
    verifier("C1", calme_defaut is True and len(MESURES) == 1, "activé par défaut ; tour au calme : la mesure part à l'heure")
    node.hub.sauvegarde.en_cours = True                      # une sauvegarde occupe la tour (et le réseau)
    debut = s.t
    for _ in range(23 * 60):
        avancer(s, 60)
        rs._controle_horaire()
    rep = rs.status_controle()["repousse"]
    n23 = len(MESURES)
    for _ in range(2 * 60):
        avancer(s, 60)
        rs._controle_horaire()
    dr = rs.status_controle()["derniere_repousse"]
    verifier("C2", n23 == 1 and rep and rep["raison"] == "une sauvegarde est en cours" and len(MESURES) == 2
             and dr["forcee"] is True and 23.9 * 3600 <= MESURES[1] - (debut + 3600) <= 24.2 * 3600,
             "sauvegarde en cours : mesure repoussée (raison publiée), faite au plus tard 24 h après l'heure prévue",
             (rep, round((MESURES[1] - debut) / 3600, 2)))
    node.hub.sauvegarde.en_cours = False
    node._raw["cpu"] = 96.0
    n0 = len(MESURES)
    for _ in range(70):
        avancer(s, 60)
        rs._controle_horaire()
    rep_cpu = (rs.status_controle()["repousse"] or {}).get("raison", "")
    node._raw["cpu"] = 5.0
    node._raw["reseau"] = {"rx_bps": 6_000_000, "tx_bps": 300_000}
    avancer(s, 400)
    rs._controle_horaire()
    rep_net = (rs.status_controle()["repousse"] or {}).get("raison", "")
    node._raw["reseau"] = {"rx_bps": 10_000, "tx_bps": 5_000}
    avancer(s, 400)
    rs._controle_horaire()
    dr = rs.status_controle()["derniere_repousse"]
    verifier("C3", len(MESURES) == n0 + 1 and "processeur est occupé (96 %)" in rep_cpu and "réseau est déjà chargé" in rep_net
             and dr["forcee"] is False and rs.status_controle()["repousse"] is None,
             "processeur chargé puis réseau chargé : repoussée (raisons dites), puis faite dès que la tour est au calme",
             (rep_cpu, rep_net))
    node.tasks.sync = False
    t_tache = node.tasks.start("app", "Mise à jour de Jellyfin", lambda task: time.sleep(0.3) or "ok", "jellyfin", "app:essai")
    raison_tache = rs.raison_occupee()
    time.sleep(0.5)
    node.tasks.sync = True
    verifier("C4", raison_tache and "app" in raison_tache, "téléchargement ou mise à jour d'app en cours : la tour n'est pas au calme",
             raison_tache)
    rs.regler_controle({"calme": False})
    node._raw["cpu"] = 99.0
    n0 = len(MESURES)
    avancer(s, 3700)
    rs._controle_horaire()
    verifier("C5", len(MESURES) == n0 + 1 and rs.status_controle()["calme"] is False,
             "réglage coupé : la mesure part à l'heure même si la tour est occupée")
    rs.regler_controle({"calme": True})
    c = code(rs.regler_controle, {"calme": "oui"})
    node.hub.donnees.regler({"eco": True, "eco_debit": "jamais"})
    n0 = len(MESURES)
    for _ in range(50 * 6):
        avancer(s, 600)
        rs._controle_horaire()
    verifier("C6", len(MESURES) == n0 and c is not None and c.status == 400,
             "économie de données « jamais » : aucune mesure en 50 h, même tour occupée (jamais forcée)")
    node.hub.donnees.regler({"eco": False})
    d = node.hub.donnees.status()["controle"]
    verifier("C7", "calme" in d and "repousse" in d and "derniere_repousse" in d,
             "le panneau des données reçoit le réglage et la raison de la dernière mesure repoussée", sorted(d)[:6])

    # test complet de la nuit (03:30-04:30) : occupé toute l'heure -> sauté, la nuit suivante il part quoi qu'il arrive
    NUITS = []
    rs.lancer_debit = lambda auto=False: NUITS.append(s.t)
    rs.regler_controle({"intervalle_min": 60})
    node.hub.sauvegarde.en_cours = True
    s.t = heure(2027, 3, 20, 3, 0)
    rs._nuit_faite = None
    for _ in range(26 * 60):
        avancer(s, 60)
        rs._nuit()
    dr = rs.derniere_repousse or {}
    node.hub.sauvegarde.en_cours = False
    verifier("C8", len(NUITS) == 1 and time.localtime(NUITS[0]).tm_mday == 21 and dr.get("forcee") is True,
             "test complet de la nuit : tour occupée toute l'heure -> sauté, parti la nuit suivante (jamais plus de 24 h)",
             [time.strftime("%d %H:%M", time.localtime(x)) for x in NUITS])

    # =============================================================================== 7. qui utilise le processeur
    s, node, al = nouveau()
    ID_MC = "a" * 64
    node.collector.ids = {ID_MC: {"nom": "ydz-minecraft-minecraft-1", "app": "minecraft"}}
    PHASE = [0]
    LUS = []
    vraie_lecture = s.read

    def lire(path, default=None):
        LUS.append(path)
        return vraie_lecture(path, default)
    s.read = lire
    PROCS = {"100": ("java", 1000, 200, "0::/system.slice/docker-%s.scope\n" % ID_MC),
             "200": ("chromium", 500, 60, "0::/system.slice/ydz-kiosk.service\n"),
             "300": ("python3", 300, 20, "0::/system.slice/ydzd.service\n"),
             "400": ("kworker/u8:2", 50, 4, "0::/\n"),
             "500": ("secretprog", 70, 0, "0::/user.slice\n"),
             "600": ("<img src=x>)", 10, 2, "0::/user.slice\n")}
    for pid, (nom, t0_, d_, cg) in PROCS.items():
        s.files["/proc/%s/stat" % pid] = (lambda nom=nom, t0_=t0_, d_=d_, pid=pid: "%s (%s) S 1 1 1 0 -1 4194304 1 0 0 0 %d %d 0 0 20 0 1 0 100 1 1\n"
                                          % (pid, nom, t0_ + d_ * PHASE[0], 7))
        s.files["/proc/%s/cgroup" % pid] = cg
        s.files["/proc/%s/cmdline" % pid] = "%s\0--password=hunter2\0" % nom
        s.files["/proc/%s/environ" % pid] = "SECRET=hunter2\0"
    s.files["/proc/stat"] = lambda: "cpu  %d 0 %d %d 0 0 0 0 0 0\n" % (4000 + 300 * PHASE[0], 2000, 8000 + 100 * PHASE[0])
    pr = node.processeur
    pr.attendre = lambda sec: PHASE.__setitem__(0, 1)
    rel0 = pr.releves
    for _ in range(5):
        node.tick()
        node.hub.snapshot(node.status())
    verifier("U1", pr.releves == rel0, "jamais calculé en continu : la boucle du démon et /api/etat ne relèvent rien")
    r = pr.mesurer()
    noms = [p["nom"] for p in r["processus"]]
    p0 = r["processus"][0]
    verifier("U2", noms[:4] == ["java", "chromium", "python3", "kworker/u8:2"] and p0["pct"] == 50.0 and p0["genre"] == "app"
             and p0["app"] == "minecraft" and p0["app_nom"] == "Minecraft" and r["total_pct"] == 75.0
             and r["conteneurs"] == [{"conteneur": "ydz-minecraft-minecraft-1", "app": "minecraft", "app_nom": "Minecraft", "pct": 50.0}]
             and "Minecraft" in r["phrase"] and len(r["processus"]) <= 8,
             "liste : nom court, part de toute la machine (50 % pour Minecraft), app d'après le groupe de contrôle, "
             "part du conteneur, phrase", json.dumps(r, ensure_ascii=False)[:260])
    genres = {p["nom"]: p["genre"] for p in r["processus"]}
    texte = json.dumps(r, ensure_ascii=False)
    verifier("U3", genres.get("chromium") == "ecran" and genres.get("python3") == "ydz" and genres.get("kworker/u8:2") == "systeme"
             and "hunter2" not in texte and "<" not in texte and not [p for p in LUS if p.endswith(("/cmdline", "/environ"))],
             "écran de la tour, service YDZ, système reconnus ; ligne de commande et environnement jamais lus ; nom hostile "
             "nettoyé", [p for p in LUS if "cmdline" in p][:2])
    n_rel = pr.releves
    r2 = pr.mesurer()
    avancer(s, 3)
    pr.attendre = lambda sec: (_ for _ in ()).throw(AssertionError("attente inutile"))
    PHASE[0] = 2
    r3 = pr.mesurer()
    verifier("U4", r2 is r and pr.releves == n_rel + 1 and r3["processus"][0]["nom"] == "java",
             "deux demandes à moins d'1 s : même réponse ; panneau ouvert (3 s après) : un seul relevé, sans nouvelle attente")
    # par HTTP : refusé aux anonymes, permis à l'écran de la tour
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        PORT = k.getsockname()[1]
    srv = serve(node, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}

    def http(chemin, entetes=None, methode="GET", corps=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, chemin), method=methode, headers=dict(entetes or {}),
                                     data=json.dumps(corps).encode() if corps is not None else None)
        if corps is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=20) as rep:
                return rep.status, json.loads(rep.read() or b"{}")
        except urllib.error.HTTPError as e_:
            return e_.code, json.loads(e_.read() or b"{}")
    try:
        http("/api/auth/pin", ECRAN, "POST", {"pin": PIN})
        c_anon, _ = http("/api/processus")
        c_anon2, _ = http("/api/agent/processus")
        avancer(s, 5)
        PHASE[0] = 3
        c_ecran, r_ecran = http("/api/processus", ECRAN)
        c_mauvais, _ = http("/api/processus?noeud=../etc", ECRAN)
        c_sv, r_sv = http("/api/sauvegarde", ECRAN)
        pub = json.dumps(visiteur.etat_public(node.hub), ensure_ascii=False)
        verifier("U5", c_anon == 401 and c_anon2 == 401 and c_ecran == 200 and r_ecran.get("noeud") == "forge"
                 and r_ecran.get("processus") and c_mauvais == 400 and "java" not in pub and "processus" not in pub,
                 "route « lecture » : 401 sans session, 200 pour l'écran de la tour ; nœud invalide refusé ; rien dans "
                 "l'espace visiteurs", (c_anon, c_anon2, c_ecran, c_mauvais))
        verifier("U6", c_sv == 200 and isinstance(r_sv.get("controles"), list) and "mot_de_passe" not in r_sv
                 and r_sv.get("alerte_jours") == 7,
                 "GET /api/sauvegarde : comptes rendus et seuil, jamais le mot de passe")
    finally:
        srv.shutdown()
finally:
    posixpath.realpath = REEL
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

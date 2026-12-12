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
RACINE = [None]       # section 1 : TOUS les chemins absolus de la tour relus sous ce dossier (liens absolus compris)


def realpath_racine(p, **k):
    """realpath d'un chemin de la tour, résolu sous RACINE[0] : un lien absolu y vise aussi un chemin de la tour."""
    R = RACINE[0]
    reste, fait, n = [c for c in posixpath.normpath(p).split("/") if c], [], 0
    while reste:
        c = reste.pop(0)
        if c == "..":
            if fait:
                fait.pop()
            continue
        if c == ".":
            continue
        cand = R + "/" + "/".join(fait + [c])
        if os.path.islink(cand) and n < 40:
            n += 1
            cible = os.readlink(cand)
            if cible.startswith("/"):
                fait = []
            reste = [x for x in cible.split("/") if x] + reste
            continue
        fait.append(c)
    return "/" + "/".join(fait)


def tour(nom):
    """Une tour fraîche (dossier racine factice) : /var/lib/ydz, /var/lib/ydz/donnees, /srv/ydz."""
    R = os.path.join(TMP, "tour-" + nom)
    for d in ("/var/lib/ydz/donnees", "/var/lib/ydz/cadre-photo", "/srv/ydz"):
        os.makedirs(R + d)
    RACINE[0] = R
    posixpath.realpath = realpath_racine
    return R


def mk(R, *chemins):
    for c in chemins:
        os.makedirs(R + realpath_racine(c), exist_ok=True)


def lien(R, chemin, cible):
    os.makedirs(os.path.dirname(R + chemin), exist_ok=True)
    if os.path.islink(R + chemin):
        os.unlink(R + chemin)
    elif os.path.isdir(R + chemin):
        shutil.rmtree(R + chemin)
    os.symlink(cible, R + chemin)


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
    # Ici, les VRAIS chemins de la tour (/var/lib/ydz, /srv/ydz, /mnt…) sont relus sous un dossier racine d'essai.
    ETAT_ESSAI = (AP.ETAT_DEMON, AP.DATA_DIR, PH.DOSSIER)
    AP.ETAT_DEMON, AP.DATA_DIR, PH.DOSSIER = "/var/lib/ydz", "/var/lib/ydz/donnees", "/var/lib/ydz/cadre-photo"

    def installer_tel_quel(node, R, regl, data=None):
        """Apps installées AVANT la 1.0.62 (état posé tel quel, sans référence) et qui tournent."""
        inst = {}
        for i, st in regl.items():
            d = (data or {}).get(i) or AP.DATA_DIR + "/" + i
            mk(R, d, *[d + "/" + x for x in node.apps.catalog[i].get("donnees", [])])
            inst[i] = {"reglages": st, "donnees": d, "installe_le": 1}
        node.state.set("apps", inst)
        node.collector._slow["docker"] = {"dispo": True, "conteneurs": [
            {"nom": "ydz-%s-1" % i, "image": "x", "etat": "running", "statut": "Up", "app": i} for i in inst]}

    def fond(node, s, n=1):
        for _ in range(n):
            avancer(s, AP.CONTROLE_FOND_S + 1)
            node.apps.tick_controle(True)

    def arretees():
        return sorted({c[c.index("-p") + 1][4:] for c in cmds(" stop")})

    R = tour("saine")
    mk(R, "/srv/ydz/films")
    s, node, al = nouveau()
    ap = node.apps
    t = ap.install("jellyfin", {"MEDIAS": "/srv/ydz/films"})
    acc = (node.state.get("apps_dossiers") or {}).get("acceptes", {}).get("jellyfin", {})
    verifier("D1", t.state == "ok" and len(cmds(" up ")) == 1 and acc.get("reglage:MEDIAS") == "/srv/ydz/films",
             "nouvelle installation saine : démarrée, chemins réels mémorisés comme référence", t.message)
    # lien vers l'état du démon posé après l'installation (motif B60-09)
    lien(R, "/srv/ydz/films", "/var/lib/ydz")
    del DOCKER[:]
    del al[:]
    e1, e2, e3 = code(ap.start, "jellyfin"), code(ap.restart, "jellyfin"), code(ap.update, "jellyfin")
    crit = [a for a in al if a["type"] == "app" and a["niveau"] == "crit"]
    verifier("D2", all(e is not None and e.status == 409 and e.code == "dossier_interdit" for e in (e1, e2, e3))
             and not cmds(" up ") and not cmds(" restart") and not cmds(" pull") and "espace réservé au système" in e1.message
             and len(crit) == 1,
             "lien vers l'état du démon : démarrer, redémarrer, mettre à jour refusés, rien de lancé, une alerte critique",
             e1 and e1.message)
    node.collector._slow["docker"] = {"dispo": True, "conteneurs": [
        {"nom": "ydz-jellyfin-1", "image": "x", "etat": "running", "statut": "Up", "app": "jellyfin"}]}
    del DOCKER[:]
    del al[:]
    ap._controle_a = None
    fond(node, s)
    stop1 = arretees()
    node.collector._slow["docker"]["conteneurs"][0]["etat"] = "exited"
    fond(node, s, 10)
    s2, node2, al2 = nouveau(s=s)                       # redémarrage du démon (même état)
    node2.collector._slow["docker"] = {"dispo": True, "conteneurs": []}
    node2.apps.tick_controle(True)
    verifier("D3", stop1 == ["jellyfin"] and len([a for a in al if a["niveau"] == "crit"]) == 1 and not al2
             and node2.apps.refusees.get("jellyfin"),
             "contrôle de fond : app au montage DANS l'état arrêtée, une seule alerte (ni à chaque contrôle, ni après un "
             "redémarrage du démon : gardée dans l'état)", (stop1, len(al), len(al2)))
    e4 = code(ap.configure, "jellyfin", {"MEDIAS": "/srv/ydz/films"})
    t4 = ap.configure("jellyfin", {})
    lien(R, "/srv/ydz/films2", "/etc")
    e4b = code(ap.configure, "jellyfin", {"MEDIAS": "/srv/ydz/films2"})
    verifier("D4", e4 is None and t4.state == "erreur" and "espace réservé" in t4.message and e4b is not None
             and e4b.status == 400 and "lien symbolique vers /etc" in e4b.message,
             "« Enregistrer » sans changement : accepté à la validation, mais le motif B60-09 refuse toujours avant le "
             "montage ; une NOUVELLE valeur qui est un lien vers /etc est refusée (message vrai)", (t4.message, e4b and e4b.message))
    # lien vers /etc (pas l'état) : jamais d'arrêt ni de refus ; une alerte douce, une fois
    lien(R, "/srv/ydz/films", "/etc")
    del DOCKER[:]
    del al[:]
    t5 = ap.start("jellyfin")
    node.collector._slow["docker"]["conteneurs"][0]["etat"] = "running"
    fond(node, s, 5)
    s3, node3, al3 = nouveau(s=s)
    node3.collector._slow["docker"] = node.collector._slow["docker"]
    node3.apps.tick_controle(True)
    doux = [a for a in al if a["type"] == "app"]
    verifier("D5", t5.state == "ok" and cmds(" up ") and not arretees() and len(doux) == 1 and doux[0]["niveau"] == "warn"
             and "lien symbolique vers /etc" in doux[0]["texte"] and not al3 and "jellyfin" not in ap.refusees,
             "A62-03a : lien vers /etc (pas l'état du démon) : l'app démarre et n'est jamais arrêtée ; une alerte douce qui "
             "nomme le lien, une seule fois (même après un redémarrage du démon)", [a["texte"] for a in doux])
    e5 = code(AP.check_settings, ap.catalog["jellyfin"], {"MEDIAS": "/srv/ydz/films"})
    verifier("D5b", e5 is not None and "lien symbolique vers /etc" in e5.message,
             "la même valeur, donnée comme NOUVELLE (installation) : refusée, message vrai", e5 and e5.message)
    # sous-dossier de données remplacé par un lien : vers l'état -> refus ; vers /etc -> alerte seule
    shutil.rmtree(R + "/srv/ydz/films", ignore_errors=True)
    os.unlink(R + "/srv/ydz/films") if os.path.islink(R + "/srv/ydz/films") else None
    mk(R, "/srv/ydz/films")
    lien(R, "/var/lib/ydz/donnees/jellyfin/config", "/var/lib/ydz")
    del DOCKER[:]
    e6 = code(ap.restart, "jellyfin")
    lien(R, "/var/lib/ydz/donnees/jellyfin/config", "/etc")
    del DOCKER[:]
    t6 = ap.restart("jellyfin")
    os.unlink(R + "/var/lib/ydz/donnees/jellyfin/config")
    mk(R, "/var/lib/ydz/donnees/jellyfin/config")
    verifier("D6", e6 is not None and "« config »" in e6.message and "espace réservé" in e6.message and t6.state == "ok",
             "sous-dossier « config » lié vers l'état : redémarrage refusé ; lié vers /etc : redémarre (alerte seule)",
             e6 and e6.message)
    t7 = ap.start("jellyfin")
    verifier("D7", t7.state == "ok" and "jellyfin" not in ap.refusees, "dossiers redevenus sains : l'app démarre, le refus "
             "est oublié", t7.message)

    # A62-01 : réglages HÉRITÉS d'avant la règle « sous /srv/ydz » (aucun lien) : rien ne s'arrête jamais
    R = tour("herite")
    mk(R, "/mnt/nas/films", "/media/justin/USB/films", "/home/justin/films")
    s, node, al = nouveau()
    installer_tel_quel(node, R, {"jellyfin": {"MEDIAS": "/mnt/nas/films"}, "plex": {"MEDIAS": "/media/justin/USB/films"},
                                 "filebrowser": {"DOSSIER": "/home/justin/films"}, "navidrome": {"MUSIQUE": "/srv/ydz/musique/"}})
    del DOCKER[:]
    node.tick()
    fond(node, s, 10)
    e_start = code(node.apps.start, "jellyfin")
    t_reg = code(node.apps.configure, "jellyfin", {})
    t_reg2 = node.apps.configure("jellyfin", {"MEDIAS": "/mnt/nas/films"}) if t_reg is None else None
    e_new = code(node.apps.configure, "jellyfin", {"MEDIAS": "/mnt/nas/series"})
    verifier("A62-01", not arretees() and not [a for a in al if a["type"] == "app"] and e_start is None and t_reg is None
             and t_reg2 and t_reg2.state == "ok" and e_new is not None and e_new.status == 400,
             "jellyfin MEDIAS=/mnt/nas/films (et /media, /home) installées avant : 10 contrôles de fond, toujours en marche, "
             "aucune alerte ; « Démarrer » et « Enregistrer » sans changement passent ; une NOUVELLE valeur hors de /srv/ydz "
             "est refusée", (arretees(), e_start, e_new and e_new.message))
    # chemin réel d'un réglage hérité qui CHANGE après coup : une alerte douce, une fois
    del al[:]
    os.rename(R + "/mnt/nas/films", R + "/mnt/nas/films.vrai")
    mk(R, "/mnt/autre")
    lien(R, "/mnt/nas/films", "/mnt/autre")
    fond(node, s, 3)
    chg = [a for a in al if a["type"] == "app"]
    verifier("A62-01b", len(chg) == 1 and chg[0]["niveau"] == "warn" and "/mnt/autre" in chg[0]["texte"] and not arretees(),
             "le chemin réel d'un montage change depuis la valeur acceptée : une alerte douce, une seule, aucun arrêt",
             [a["texte"] for a in chg])
    # /var/lib/ydz lui-même lié sous /srv/ydz : 30 apps montent /srv/ydz -> aucune arrêtée, une alerte groupée
    R = tour("etat-lie")
    shutil.rmtree(R + "/var/lib/ydz")
    mk(R, "/srv/ydz/ssd/etat/donnees", "/srv/ydz/ssd/etat/cadre-photo")
    lien(R, "/var/lib/ydz", "/srv/ydz/ssd/etat")
    s, node, al = nouveau()
    regl = {}
    for i, app in sorted(node.apps.catalog.items()):
        cles = [x for x in app.get("reglages", []) if AP.est_chemin(x, x.get("defaut") or "")]
        if cles:
            posixpath.realpath = REEL
            try:
                regl[i] = AP.check_settings(app, {})
            except ApiError:
                pass
            posixpath.realpath = realpath_racine
            if i in regl and not any(v == "/srv/ydz" for v in regl[i].values()):
                regl[i] = dict(regl[i], **{cles[0]["cle"]: "/srv/ydz"})
    installer_tel_quel(node, R, regl)
    del DOCKER[:]
    node.tick()
    fond(node, s, 3)
    app_al = [a for a in al if a["type"] == "app"]
    statut = (node.state.get("apps_dossiers") or {}).get("statut", {})
    verifier("A62-01c", len(regl) >= 30 and not arretees() and not node.apps.refusees and len(app_al) == 1
             and "apps concernées" in app_al[0]["texte"] and app_al[0]["niveau"] == "warn"
             and all("ouvert aux apps" in v["texte"] for v in statut.values()) and len(statut) >= 30,
             "/var/lib/ydz lié sous /srv/ydz, %d apps montent /srv/ydz : aucune arrêtée, UNE alerte groupée, la fiche de "
             "chaque app dit que l'état est rangé dans un dossier ouvert aux apps" % len(regl), (len(app_al), arretees()[:3]))
    # ... et un vrai lien vers l'état du démon parmi elles : celle-là, et seulement elle, est arrêtée
    mk(R, "/srv/ydz/medias")
    lien(R, "/srv/ydz/films", "/srv/ydz/ssd/etat")
    st_j = dict(node.state.get("apps")["jellyfin"], reglages={"MEDIAS": "/srv/ydz/films"})
    apps_ = node.state.get("apps")
    apps_["jellyfin"] = st_j
    node.state.set("apps", apps_)
    del DOCKER[:]
    del al[:]
    fond(node, s)
    verifier("A62-01d", arretees() == ["jellyfin"] and [a["niveau"] for a in al if a["type"] == "app"] == ["crit"],
             "un lien vers l'état du démon (même quand il est rangé sous /srv/ydz) : cette app arrêtée, alerte critique",
             (arretees(), [a["texte"][:80] for a in al]))
    # /srv/ydz lui-même lien vers un disque : sain
    R = tour("srv-lien")
    shutil.rmtree(R + "/srv/ydz")
    mk(R, "/mnt/disque/films")
    lien(R, "/srv/ydz", "/mnt/disque")
    s, node, al = nouveau()
    t = node.apps.install("jellyfin", {"MEDIAS": "/srv/ydz/films"})
    del DOCKER[:]
    t2 = node.apps.restart("jellyfin")
    fond(node, s, 2)
    verifier("D8", t.state == "ok" and t2.state == "ok" and not arretees() and not al,
             "/srv/ydz est un lien vers un disque : installation, redémarrage, contrôles de fond sans rien dire")

    # A62-04 : nœud qui n'est pas le hub : raison publiée, alerte relayée par le hub
    R = tour("vault")
    mk(R, "/srv/ydz/films")
    lien(R, "/srv/ydz/films", "/var/lib/ydz")
    s, nv, alv = nouveau(s=None)
    sv_ = SimSystem("vault", BASE)
    sv_.t, sv_.m = s.t, 1000.0
    sv_.now, sv_.monotonic, sv_._cmd_docker = (lambda: sv_.t), (lambda: sv_.m), faux_docker
    nv = Node(sv_, config.Config(*config.parse_conf("noeuds=forge,vault\nrole=vault\n")), BASE, sync_tasks=True)
    installer_tel_quel(nv, R, {"jellyfin": {"MEDIAS": "/srv/ydz/films"}})
    del DOCKER[:]
    nv.tick()
    liste = nv.apps.list(nv.collector._slow["docker"]["conteneurs"])
    raison = liste[0].get("raison_dossiers") or {}
    s, hub, alh = nouveau()
    noeuds = [{"nom": "vault", "en_ligne": True, "apps": liste}]
    r1 = hub.hub.relayer_dossiers(noeuds)
    r2 = hub.hub.relayer_dossiers(noeuds)
    relai = [a for a in alh if a["type"] == "app"]
    verifier("A62-04", nv.hub is None and arretees() == ["jellyfin"] and raison.get("niveau") == "crit"
             and "espace réservé" in raison.get("texte", "") and len(r1) == 1 and not r2 and len(relai) == 1
             and relai[0]["niveau"] == "crit" and "Jellyfin" in relai[0]["texte"],
             "nœud non-hub : app arrêtée, raison publiée dans son état (fiche de l'app), alerte relayée UNE fois par le hub",
             (raison, [a["texte"][:60] for a in relai]))

    # A62-08 : un seul contrôle de fond à la fois ; « Redémarrer » ne reste pas bloqué si realpath fige
    import threading

    class System(SimSystem):            # même nom de classe que le vrai système : contrôles dans des fils, avec délai
        pass
    R = tour("fige")
    mk(R, "/srv/ydz/nas/films")
    sf = System("forge", BASE)
    sf.t, sf.m = heure(2027, 3, 10, 12, 0), 1000.0
    sf.now, sf.monotonic, sf._cmd_docker = (lambda: sf.t), (lambda: sf.m), faux_docker
    nf = Node(sf, config.Config(*config.parse_conf(CONF)), BASE, sync_tasks=True)
    installer_tel_quel(nf, R, {"jellyfin": {"MEDIAS": "/srv/ydz/nas/films"}})
    verrou = threading.Event()

    def fige(p, **k):
        if "/nas" in p:
            verrou.wait(20)
        return realpath_racine(p, **k)
    posixpath.realpath = fige
    t0 = time.time()
    nf.apps.tick_controle(True)
    for _ in range(3):
        avancer(sf, AP.CONTROLE_FOND_S + 1)
        nf.apps.tick_controle(True)
    fils = [x for x in threading.enumerate() if x.name == "ydz-apps-dossiers" and x.is_alive()]
    t0 = time.time()
    e = code(nf.apps.restart, "jellyfin")
    duree = time.time() - t0
    t0 = time.time()
    e_b = code(nf.apps.restart, "jellyfin")
    duree2 = time.time() - t0
    verrou.set()
    time.sleep(0.3)
    posixpath.realpath = realpath_racine
    verifier("A62-08", len(fils) == 1 and e is not None and e.code == "controle_lent" and e.status == 504
             and duree < AP.DELAI_CONTROLE_S + 1 and e_b is not None and e_b.code == "controle_lent"
             and duree2 < AP.DELAI_CONTROLE_S + 1,
             "realpath figé : un seul contrôle de fond en vol (pas d'accumulation de fils) ; « Redémarrer » répond en "
             "%.1f s par une erreur claire, de même tant que le contrôle précédent n'a pas fini" % duree,
             (len(fils), e and e.message, round(duree2, 2)))
    lignes = []
    import builtins
    vrai_print = builtins.print
    builtins.print = lambda *a, **k: lignes.append(" ".join(str(x) for x in a)) if a and str(a[0]).startswith("ydzd") else vrai_print(*a, **k)
    try:
        R = tour("journal")
        mk(R, "/srv/ydz/films")
        lien(R, "/srv/ydz/films", "/var/lib/ydz")
        s, node, al = nouveau()
        installer_tel_quel(node, R, {"jellyfin": {"MEDIAS": "/srv/ydz/films"}})
        fond(node, s, 12)
    finally:
        builtins.print = vrai_print
    verifier("A62-08b", len([x for x in lignes if "jellyfin" in x]) == 1,
             "une ligne au journal par changement d'état, pas une toutes les 15 min", lignes)
    # B62-01 : dossier de données d'une app (sur un disque) remplacé par un lien vers l'état, /var ou / : arrêtée, refusée
    res_b1 = {}
    for cible in ("/var/lib/ydz", "/var", "/", "/mnt/autre"):
        R = tour("b1" + cible.replace("/", "_"))
        mk(R, "/srv/ydz/ssd/apps", "/mnt/autre")
        s, node, al = nouveau()
        installer_tel_quel(node, R, {"vaultwarden": {}}, data={"vaultwarden": "/srv/ydz/ssd/apps/vaultwarden"})
        node.tick()                                   # référence prise : dossier sain
        lien(R, "/srv/ydz/ssd/apps/vaultwarden", cible)
        del DOCKER[:]
        del al[:]
        fond(node, s)
        e = code(node.apps.restart, "vaultwarden")
        res_b1[cible] = (arretees(), e.code if e else None, [a["niveau"] for a in al if a["type"] == "app"])
    verifier("B62-01", all(res_b1[c] == (["vaultwarden"], "dossier_interdit", ["crit"]) for c in ("/var/lib/ydz", "/var", "/"))
             and res_b1["/mnt/autre"] == ([], None, ["warn"]),
             "dossier de données remplacé par un lien vers l'état, /var ou / : arrêtée, redémarrage refusé, alerte critique ; "
             "lié à la main vers un autre disque : alerte douce seule", res_b1)
    # B62-02 : dans une tâche, le contrôle attend un disque qui se réveille (puis une seconde chance) ; HTTP : 1,5 s
    R = tour("b2")
    mk(R, "/srv/ydz/nas/films")
    sf = System("forge", BASE)
    sf.t, sf.m = heure(2027, 3, 10, 12, 0), 1000.0
    sf.now, sf.monotonic, sf._cmd_docker = (lambda: sf.t), (lambda: sf.m), faux_docker
    nf = Node(sf, config.Config(*config.parse_conf(CONF)), BASE, sync_tasks=True)
    installer_tel_quel(nf, R, {"jellyfin": {"MEDIAS": "/srv/ydz/nas/films"}})
    reveil = {"fin": 0}

    def lent(p, **k):
        if "/nas" in p and time.time() < reveil["fin"]:
            time.sleep(max(0, reveil["fin"] - time.time()))
        return realpath_racine(p, **k)
    posixpath.realpath = lent
    vrai_delai = AP.DELAI_TACHE_S
    AP.DELAI_TACHE_S = 1.2                            # 45 s en vrai : réduit pour l'essai
    reveil["fin"] = time.time() + 2.0                 # le disque met 2 s à se réveiller : > 1 attente, < 2
    del DOCKER[:]
    tache = nf.apps.configure("jellyfin", {})
    reveil["fin"] = time.time() + 3.0
    time.sleep(0.05)
    e_http = code(nf.apps.restart, "jellyfin")
    time.sleep(3.2)
    AP.DELAI_TACHE_S = vrai_delai
    posixpath.realpath = realpath_racine
    verifier("B62-02", tache.state == "ok" and cmds(" up ") and e_http is not None and e_http.code == "controle_lent",
             "tâche (réglages, mise à jour) : le contrôle attend le disque qui se réveille (seconde chance) puis passe ; "
             "requête HTTP : réponse claire au bout de 1,5 s", (tache.message, e_http and e_http.code))
    # B62-03 : clé USB qui va et vient (deux chemins réels) : chacun signalé une fois pour toutes, pas d'écriture sinon
    R = tour("b3")
    mk(R, "/media/justin/USB/Documents")
    lien(R, "/srv/ydz/cle", "/media/justin/USB")
    os.symlink("Documents", R + "/media/justin/USB/partage")
    s, node, al = nouveau()
    installer_tel_quel(node, R, {"syncthing": {"DOSSIER": "/srv/ydz/cle/partage"}})
    node.tick()
    ecrits = []
    vrai_set = node.state.set
    node.state.set = lambda k_, v_: (ecrits.append(k_) if k_ == "apps_dossiers" else None, vrai_set(k_, v_))[1]
    del al[:]
    for k in range(10):
        if k % 2 == 0:
            os.rename(R + "/media/justin/USB", R + "/media/justin/USB.absent")
            mk(R, "/media/justin/USB")
        else:
            shutil.rmtree(R + "/media/justin/USB")
            os.rename(R + "/media/justin/USB.absent", R + "/media/justin/USB")
        fond(node, s)
    n_al = len([a for a in al if a["type"] == "app"])
    n_ecr = len(ecrits)
    for k in range(4):
        fond(node, s)
    verifier("B62-03", n_al == 1 and len(ecrits) == n_ecr and not arretees(),
             "clé USB qui va et vient pendant 10 contrôles : le chemin réel nouveau n'est signalé qu'une fois ; aucune "
             "écriture d'état quand rien de nouveau", (n_al, n_ecr, len(ecrits)))
    posixpath.realpath = faux_realpath
    RACINE[0] = None
    AP.ETAT_DEMON, AP.DATA_DIR, PH.DOSSIER = ETAT_ESSAI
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
             and e.extra.get("manque") == 1_050_000_000 - 600_000_000 and "Libère au moins 450 Mo" in e.message
             and "Rien n'a été touché" in e.message,
             "mise à jour d'app sans la place (image 500 Mo -> 1,5 × + 300 Mo = 1,05 Go demandés, 600 Mo libres) : refusée "
             "avant tout, "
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
            if c == "du" and PC.get("du_ko"):
                return Res(1, "", "NT_STATUS_ACCESS_DENIED listing \\*\n")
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

    # =============================================================================== constats de l'audit (A62)
    # A62-02 : « Tout mettre à jour » : la place de la plus grosse, pas la somme ; racine de Docker lue par docker info
    s, node, al = nouveau()
    ap = node.apps
    ids = ["jellyfin", "pihole", "vaultwarden", "adguard-home", "ntfy", "dozzle", "mosquitto", "uptime-kuma", "homeassistant"]
    node.state.set("apps", {i: {"reglages": {}, "donnees": AP.DATA_DIR + "/" + i, "installe_le": 1} for i in ids})
    node.state.set("apps_maj", {i: {"maj_disponible": True, "verifie_le": int(s.t), "empreinte": "x"} for i in ids})
    IMAGE["taille"] = 100_000_000
    s.vfs["/"] = (32 * 10**9, 5 * 10**9)
    s.vfs["/mnt/ssd/docker"] = (400 * 10**9, 400 * 10**9)
    vrai_docker = s._cmd_docker
    s._cmd_docker = lambda argv, input=None: "/mnt/ssd/docker\n" if argv[1:2] == ["info"] else vrai_docker(argv, input)
    besoin, libre = ap.place_mise_a_jour(ids)
    n_info = len([1 for _ in range(3) if ap._racine_docker() == "/mnt/ssd/docker"])
    s.vfs["/mnt/ssd/docker"] = (400 * 10**9, 600 * 10**6)
    e = code(ap.place_mise_a_jour, ids)
    verifier("A62-02", besoin == 600_000_000 and libre == 400 * 10**9 and n_info == 3 and e is None,
             "9 apps de 100 Mo : besoin = la plus grosse (max(300 Mo, 1,5 × 100 Mo) + 300 Mo = 600 Mo), pas la somme ; "
             "place lue sur la racine de Docker donnée par « docker info »", (besoin, libre))
    s._cmd_docker = vrai_docker
    # A62-06 : YDZ OS : la place de LA version à installer ; alertes espacées (nuit, téléchargement)
    mj = node.hub.majydz
    for f in os.listdir(MJ.DOSSIER):
        os.remove(os.path.join(MJ.DOSSIER, f))
    rels = []
    for k in range(1, 9):
        b = b"PK" + bytes([k]) * (4 * 10**6 - 2)
        v = "9.9.%d" % k
        open(os.path.join(MJ.DOSSIER, "ydz-%s.zip" % v), "wb").write(b)
        json.dump({"version": v, "taille": len(b), "sha256": hashlib.sha256(b).hexdigest(), "notes": ""},
                  open(os.path.join(MJ.DOSSIER, "ydz-%s.json" % v), "w"))
        rels.append({"version": v, "fichier": "paquets/ydz-%s.zip" % v, "taille": len(b), "sha256": hashlib.sha256(b).hexdigest()})
    mj._regler(releases=rels, auto_nuit=True)
    s.vfs["/"] = (32 * 10**9, 300 * 10**6)
    besoin, _ = mj.place(mj.pretes())
    s.vfs["/"] = (32 * 10**9, 100 * 10**6)
    del al[:]
    for nuit in range(10):
        s.t = heure(2027, 4, 1 + nuit, 4, 5)
        mj.planifier_nuit()
    nuits = [time.localtime(a["heure"]).tm_mday for a in al if a["type"] == "maj_ydz"]
    del al[:]
    mj._telecharger = lambda url, maxi, timeout=300: b""
    for jour_ in range(7):
        s.t = heure(2027, 5, 1 + jour_, 12, 0)
        mj.telecharger_tout([{"version": "9.9.9", "fichier": "paquets/ydz-9.9.9.zip", "taille": 30 * 10**6, "sha256": "0" * 64}])
    tele = [time.localtime(a["heure"]).tm_mday for a in al if a["type"] == "maj_ydz"]
    verifier("A62-06", besoin == 4 * 10**6 * MJ.MARGE_INSTALLATION + MJ.PLANCHER_MAJ and nuits == [1, 2, 3, 10]
             and tele == [1, 4, 7],
             "8 versions de 4 Mo : la place d'UNE (170 Mo) ; nuit sans place : 3 alertes puis une par semaine ; "
             "téléchargement refusé faute de place : une alerte, puis au plus une tous les 3 jours", (besoin, nuits, tele))
    for f in os.listdir(MJ.DOSSIER):
        os.remove(os.path.join(MJ.DOSSIER, f))
    mj._regler(releases=[])

    # A62-05 / A62-11 : sauvegarde (PC plein : ménage avant l'envoi, sonde illisible ; noms à la seconde ; del protégé)
    PC.update(allume=True, fichiers={}, plein=False, libre=10 * 10**6, rallonge=b"", du_ko=False)
    s, node, al = nouveau(t=heure(2027, 6, 1, 9, 0, 5))
    s.run, s.processus = run_sv, processus_sv
    sv = node.hub.sauvegarde
    sv.sources = (os.path.join(DONNEES, "etc"),)
    sv.pc_allume = lambda r: PC["allume"]
    node.state.set("sauvegarde", dict(SV.DEFAUTS, actif=True, hote="192.168.1.23", garder=3))
    sv.reglages()
    sv.lancer(manuel=True)
    A = sv.derniere()["fichier"]
    avancer(s, 30)                                            # même minute
    PC["plein"] = True
    del SMB[:]
    sv.lancer(manuel=True)
    verifier("A62-11", A.endswith("-090005.tar.gz.enc") and SV.RE_FICHIER.match(A) and SV.RE_FICHIER.match("ydz-forge-20270301-0900.tar.gz.enc")
             and A in PC["fichiers"] and SV.lire_ls("  ydz-forge-20270301-0900.tar.gz.enc   A   5  x\n  %s   A  5  x\n" % A, "ydz-forge")
             == ["ydz-forge-20270301-0900.tar.gz.enc", A],
             "noms à la seconde (deux sauvegardes la même minute ne se confondent plus) ; l'ancien format reste relu et trié ; "
             "la sauvegarde vérifiée n'est jamais effacée par le « del » du morceau", (A, sorted(PC["fichiers"])))
    # B62-04 : PC plein, dernière vérifiée INCONNUE (ou plus sur le PC) : rien n'est effacé avant un envoi réussi et vérifié
    e_ = dict(node.state.get("sauvegarde_etat"))
    garde_dv = e_.pop("derniere_verifiee", None)
    node.state.set("sauvegarde_etat", e_)
    for k in range(4):
        PC["fichiers"]["ydz-forge-2027050%d-0400.tar.gz.enc" % k] = b"x"
    avant_b4 = sorted(PC["fichiers"])
    del SMB[:]
    avancer(s, 600)
    sv.lancer(manuel=True)
    verifier("B62-04", "put" in SMB and "del" not in SMB[:SMB.index("put")] and all(f in PC["fichiers"] for f in avant_b4),
             "PC plein, dernière vérifiée inconnue : aucun effacement avant l'envoi (seul le morceau de l'envoi raté est retiré)", SMB)
    for k in range(4):
        PC["fichiers"].pop("ydz-forge-2027050%d-0400.tar.gz.enc" % k, None)
    e_ = dict(node.state.get("sauvegarde_etat"))
    e_["derniere_verifiee"] = garde_dv
    node.state.set("sauvegarde_etat", e_)
    # PC plein : 4 vieilles archives et garder=3 : le ménage passe AVANT l'envoi (la dernière vérifiée gardée)
    for k in range(4):
        PC["fichiers"]["ydz-forge-2027052%d-0400.tar.gz.enc" % k] = b"x"
    del SMB[:]
    avancer(s, 3600)
    sv.lancer(manuel=True)
    ordre = [c for c in SMB if c in ("ls", "del", "put")]
    verifier("A62-05", ordre[:3] == ["ls", "del", "put"] and A in PC["fichiers"] and len([f for f in PC["fichiers"] if f.startswith("ydz-forge-2027052")]) <= 2,
             "disque du PC plein : ménage AVANT l'envoi, sans toucher la dernière vérifiée", (ordre, sorted(PC["fichiers"])))
    # sonde illisible : après 3 sondes, un vrai envoi au plus une fois par 24 h
    PC["du_ko"] = True
    del SMB[:]
    node.state.set("sauvegarde", dict(sv.reglages(), intervalle_h=6))
    for _ in range(4 * 24 * 60):
        avancer(s, 60)
        sv.planifier()
    puts = SMB.count("put")
    verifier("A62-05b", 3 <= puts <= 4 and sv.status()["degrade"],
             "sonde « du » illisible (droits) : le mode dégradé ne reste pas bloqué : un vrai envoi tenté au plus une fois "
             "par 24 h (4 jours : %d)" % puts, puts)
    PC["du_ko"] = False
    # « garder » baisse : ménage dès que le PC répond
    PC["plein"] = False
    for k in range(6):
        PC["fichiers"]["ydz-forge-2027051%d-0400.tar.gz.enc" % k] = b"x"
    sv.regler({"garder": 2})
    del SMB[:]
    avancer(s, 60)
    sv.planifier()
    verifier("A62-05c", "del" in SMB and A in PC["fichiers"] or ("del" in SMB and node.state.get("sauvegarde_etat").get("derniere_verifiee", {}).get("fichier") in PC["fichiers"]),
             "« garder » baisse : ménage fait dès que le PC répond, la dernière vérifiée toujours gardée", sorted(PC["fichiers"])[:4])
    # suivi_depuis : l'adresse du PC saisie après coup -> le compte repart
    s, node, al = nouveau(t=heure(2027, 3, 1, 12, 0))
    sv = node.hub.sauvegarde
    sv.pc_allume = lambda r: False
    sv.conf.vals["wol_ip"] = ""
    node.state.set("sauvegarde", dict(SV.DEFAUTS, actif=True, hote=None))
    sv.reglages()
    for _ in range(40 * 24):
        avancer(s, 3600)
        sv.planifier()
    sv.regler({"hote": "192.168.1.23"})
    avancer(s, 60)
    sv.planifier()
    verifier("A62-11b", not [a for a in al if "Aucune sauvegarde" in a["texte"]] and sv.status()["retard"] is None,
             "sauvegarde activée 40 jours sans adresse de PC, puis adresse saisie : le compte des jours repart de là")

    # A62-09 : mesure forcée au bout de 24 h : « en charge », pas comptée pour « Débit faible » ; nuit « sautée » à 61 s
    s, node, al = nouveau(t=heure(2027, 3, 1, 12, 0))
    rs = node.hub.reseau
    MESURES2 = []
    RS.mesurer_controle = lambda sys_, n_sondes=8: MESURES2.append(sys_.now()) or {
        "t": int(sys_.now()), "down_mbps": 8.0, "up_mbps": 2.0, "ping_ms": 20.0, "gigue_ms": 1.0, "perte_pct": 0.0,
        "passerelle": True, "dns": True, "internet": True}
    node._raw = dict(node._raw, cpu=5.0, charge=[0.2, 0.2, 0.2], reseau={"rx_bps": 9_000_000, "tx_bps": 0})
    rs.regler_controle({"intervalle_min": 60, "seuil_mbps": 20})
    for _ in range(8 * 24 * 60 // 5):
        avancer(s, 300)
        rs._controle_horaire()
    charge = [c.get("en_charge") for c in rs.controles()]
    lent = [a for a in al if "Débit faible" in a["texte"]]
    NUITS = []
    rs.lancer_debit = lambda auto=False: NUITS.append(s.t)
    node.hub.sauvegarde.en_cours = True
    s.t = heure(2027, 3, 20, 3, 0)
    rs._nuit_faite = None
    for _ in range(int(26 * 3600 / 61)):
        avancer(s, 61)
        rs._nuit()
    node.hub.sauvegarde.en_cours = False
    verifier("A62-09", len(charge) >= 7 and all(charge) and not lent and len(NUITS) == 1
             and time.localtime(NUITS[0]).tm_mday == 21,
             "réseau chargé sans fin : mesures faites au bout de 24 h, marquées « en charge », aucune alerte « Débit faible » ; "
             "pas de 61 s : la nuit occupée est bien notée « sautée », le test part la nuit suivante",
             (len(charge), len(lent), [time.strftime("%d %H:%M", time.localtime(x)) for x in NUITS]))

    # A62-10 : réponse d'un nœud pair filtrée par le hub
    hostile = {"processus": [{"nom": "<img src=x>", "pct": 1e12, "genre": "__proto__", "app": "../x", "conteneur": 5}] * 20,
               "conteneurs": "x", "parts": [{"nom": "a", "pct": float("nan"), "genre": "constructor"}], "total_pct": -5,
               "coeurs": True, "phrase": "<script>", "noeud": "x"}
    f = PR.filtrer(hostile)
    verifier("A62-10", len(f["processus"]) == 8 and all(p["genre"] == "systeme" and p["pct"] == 100.0 and "<" not in p["nom"]
                                                      and p["app"] is None for p in f["processus"])
             and f["parts"] == [] and f["conteneurs"] == [] and f["coeurs"] is None and "<" not in f["phrase"],
             "réponse d'un autre Pi relayée par le hub : genres de la liste, nombres bornés, textes nettoyés, 8 lignes au plus")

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

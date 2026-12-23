#!/usr/bin/env python3
"""Régression 1.0.71 — routines, automatisations, présence, sauvegarde nocturne, PC programmé, archive des photos.

    python3 securite/regression/1.0.71-routines.py [dossier src]

Démon simulé EN MÉMOIRE (horloges fausses, faux Docker, faux PC avec un vrai dossier temporaire pour partage, vrai openssl, port libre de
127.0.0.1), jamais ydzd --sim. Sections :
  D rien par défaut ;  R routines ;  E escalade et niveaux ;  J jeton Siri ;  A automatisations ;  B boucles, débit, échecs ;  H heures,
  démarrage, saut d'horloge ;  P présence et mode Absent ;  N sauvegarde nocturne ;  X réveil et extinction ;  F archive des photos ;
  C constats de l'audit indépendant (un cas au moins par constat corrigé) ;  V constats de la contre-vérification.
"""
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zlib

os.environ["TZ"] = "Europe/Paris"
time.tzset()
ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1071-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import archive_photos as AP     # noqa: E402
from ydz import auth as authmod          # noqa: E402
from ydz import automatismes as AU       # noqa: E402
from ydz import config                   # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import mondes as MO             # noqa: E402
from ydz import notifs as NO             # noqa: E402
from ydz import photos as PH             # noqa: E402
from ydz import presence as PR           # noqa: E402
from ydz import routines as RO           # noqa: E402
from ydz import sauvegarde as SA         # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import ROUTES, Node        # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import Res               # noqa: E402

MJ.DOSSIER = os.path.join(TMP, "maj")
os.makedirs(MJ.DOSSIER)
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
MO.DOSSIER = os.path.join(TMP, "mondes")
PIN = "482915"
TEL, AUTRE, BOX = "02:00:00:00:00:11", "02:00:00:00:00:12", "02:00:00:00:00:01"
IP_PC = "192.168.1.35"
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, "" if ok or detail == "" else " — " + str(detail)[:1500]), flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h=12, mi=0, s=0):
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


def port_libre():
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


LIBRE = ["System Idle Process", "System", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe", "dwm.exe", "LogonUI.exe", "sshd.exe", "tasklist.exe"]
SESSION_1 = {"winlogon.exe", "dwm.exe", "LogonUI.exe", "explorer.exe", "jeu.exe"}


class PC:
    """Faux PC : allumé ou non, se réveille `delai` secondes après un paquet, partage un vrai dossier."""

    def __init__(self, s, dossier):
        self.s, self.dossier = s, dossier
        os.makedirs(dossier)
        self.on, self.delai, self.leve = False, 40, None
        self.programmes, self.muet, self.connexions, self.connexions6 = list(LIBRE), False, [], []
        self.paquets, self.ssh, self.smb, self.libre = 0, [], [], 500 * 10 ** 9
        self.refuse = None                # motif dans une commande smbclient -> erreur
        self.pendant = None

    def allume(self):
        if self.leve is not None and self.s.m >= self.leve:
            self.on, self.leve = True, None
        return self.on

    def paquet(self):
        self.paquets += 1
        if self.delai is not None and not self.on and self.leve is None:
            self.leve = self.s.m + self.delai

    def commande_ssh(self, argv):
        self.ssh.append(argv[-1])
        if not self.allume():
            return Res(255, "", "ssh: connect timed out")
        if argv[-1].startswith("shutdown"):
            self.on = False
            return Res(0)
        if self.muet:
            return Res(1, "", "refusé")
        if "netstat" in argv[-1]:
            if "TCPv6" in argv[-1]:
                return Res(0, "\r\nConnexions actives\r\n\r\n  Proto  Adresse locale         Adresse distante       État\r\n%sYDZ-FIN\r\n" % "".join(
                    "  TCP    [fe80::1%%4]:%d       %s:%d     %s\r\n" % (p, a, 50000 + p, e) for p, a, e in self.connexions6))
            return Res(0, "\r\nConnexions actives\r\n\r\n  Proto  Adresse locale         Adresse distante       État\r\n" + "".join(
                "  TCP    %s:%d       %s:%d     %s\r\n" % (IP_PC, p, a, 50000 + p, e) for p, a, e in [(22, self.s.primary_ip(), "ESTABLISHED")] + self.connexions) + "YDZ-FIN\r\n")
        return Res(0, "".join('"%s","%d","%s","%d","1 234 K"\r\n' % (p, 100 + i, *(("Console", 1) if p in SESSION_1 else ("Services", 0))) for i, p in enumerate(self.programmes)) + "YDZ-FIN\r\n")

    def commande_smb(self, argv):
        if "--help" in argv:
            return Res(0, "--client-protection=x")
        c = argv[-1]
        self.smb.append(c)
        if self.pendant:
            self.pendant(c)
        if not self.allume():
            return Res(1, "", "NT_STATUS_HOST_UNREACHABLE")
        if self.refuse and re.search(self.refuse, c):
            return Res(1, "", "NT_STATUS_DISK_FULL")
        out = ""
        for x in c.split("; "):
            m = re.match(r'(put|get|del) "([^"]+)"(?: "([^"]+)")?$', x)
            if x == "du":
                out += "  1000000 blocks of size 1024. %d blocks available\n" % (self.libre // 1024)
            elif x.startswith("ls "):
                for f in sorted(glob.glob(os.path.join(self.dossier, x[3:]))):
                    out += "  %s      A  %d  Wed Dec 23 03:00:00 2026\n" % (os.path.basename(f), os.path.getsize(f))
            elif m and m.group(1) == "put":
                shutil.copy(m.group(2), os.path.join(self.dossier, m.group(3)))
            elif m and m.group(1) == "get":
                shutil.copy(os.path.join(self.dossier, m.group(2)), m.group(3))
            elif m:
                try:
                    os.remove(os.path.join(self.dossier, m.group(2)))
                except OSError:
                    pass
        return Res(0, out)


num = [0]


def nouveau(t=None, s=None, role="forge"):
    if s is None:
        num[0] += 1
        d = os.path.join(TMP, "t%d" % num[0])
        os.makedirs(d + "/conf")
        with open(d + "/conf/ydz.conf", "w") as f:
            f.write("x=1\n")
        s = SimSystem("forge", BASE)
        s.dossier = d
        s.t, s.m = t or heure(2026, 12, 23, 12), 5000.0
        s.now, s.monotonic = (lambda: s.t), (lambda: s.m)
        s.pc = PC(s, d + "/partage")
        s.ecrits, s.commandes, s.requetes, s.pendant_sommeil = [], [], [], None

        def dormir(x):
            s.t += x
            s.m += x
            if s.pendant_sommeil:
                s.pendant_sommeil()
        s.sleep = dormir
        ecrire = s.write
        s.write = lambda p, data, mode=None: (s.ecrits.append(p), ecrire(p, data, mode), vrai_fichier(d, p, data))[1]
        oter = s.remove
        s.remove = lambda p: (os.path.isfile(p) and p.startswith(d) and os.remove(p), oter(p))[1]
        s.http = lambda *a, **k: (s.requetes.append(a), (0, None))[1]
        s.containers.clear()
        for a, e in (("pihole", "running"), ("jellyfin", "exited")):
            s.containers["ydz-%s-%s-1" % (a, a)] = {"image": "x", "state": e, "project": "ydz-" + a}
        s.docker_rate = False

        def run(argv, input=None, timeout=30, env=None):
            argv = list(argv)
            s.commandes.append(argv)
            if argv[0] == "ping":
                return Res(0 if argv[-1] == IP_PC and s.pc.allume() else 1)
            if argv[0] == "ssh":
                return s.pc.commande_ssh(argv)
            if argv[0] == "smbclient":
                return s.pc.commande_smb(argv)
            if argv[0] == "openssl":
                r = subprocess.run(argv, env=dict(os.environ, **(env or {})), capture_output=True)
                return Res(r.returncode, "", r.stderr.decode())
            if argv[0] == "docker" and argv[1] == "compose" and "-p" in argv:
                if s.docker_rate:
                    return Res(1, "", "panne simulée")
                app = argv[argv.index("-p") + 1]
                for c in s.containers.values():
                    if c["project"] == app and ("up" in argv or "stop" in argv or "unpause" in argv):
                        c["state"] = "exited" if "stop" in argv else "running"
                return Res(0)
            return SimSystem.run(s, argv, input, timeout, env)
        s.run = run

        def processus(argv, env=None, erreurs=False, entree=False):
            argv = list(argv)
            s.commandes.append(argv)
            if argv[0] == "prlimit":
                r = s.pc.commande_smb(argv[argv.index("--") + 1:])
                return subprocess.Popen(["sh", "-c", "exit %d" % r.rc], stdout=subprocess.PIPE)
            return subprocess.Popen(argv, stdin=subprocess.PIPE if entree else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    env=dict(os.environ, **(env or {})))
        s.processus = processus
        s.udp_broadcast = lambda *a: (s.pc.paquet(), True)[1]
        s.tcp_ouvert = lambda ip, port, delai=0.5: ip == IP_PC and s.pc.allume()
        st = json.loads(s.files["/var/lib/ydz/etat.json"])
        st["apps"] = {a: {"reglages": {}, "donnees": "/var/lib/ydz/donnees/" + a, "installe_le": 1} for a in ("pihole", "jellyfin")}
        for a in st["apps"]:
            s.files["/var/lib/ydz/apps/%s/compose.yml" % a] = open("%s/apps/%s/compose.yml" % (BASE, a)).read()
            s.files["/var/lib/ydz/apps/%s/.env" % a] = "YDZ_DATA='x'\n"
        s.files["/var/lib/ydz/etat.json"] = json.dumps(st)
    SA.DOSSIER_TMP, PH.DOSSIER = s.dossier + "/tmp", s.dossier + "/cadre"
    n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=%s\nwol_ip=%s\n" % (role, IP_PC))), BASE, sync_tasks=True)
    n.local.open = False
    n.alertes = []
    n.s = s
    if n.hub:
        h = n.hub
        h.notifs.reglages()
        h.fan.hottest = 50.0
        h.relais.append(n.alertes.append)
        n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
        h.sauvegarde.sources = (s.dossier + "/conf",)
        n.r, n.a, n.p = h.routines, h.automatismes, h.presence
        h.voisins.reel = False
    tour(n, 0)
    return n


def vrai_fichier(d, p, data):
    """Les fichiers du dossier de travail existent aussi pour de vrai (smbclient et openssl les lisent)."""
    if p.startswith(d):
        with open(p, "w") as f:
            f.write(data)


def tour(n, sec=2, fois=1, temp=None):
    for _ in range(fois):
        n.s.t += sec
        n.s.m += sec
        n.collector.refresh_docker()
        if n.hub:
            pc = n.s.pc.allume()
            if n.hub.maison.pc is None or n.hub.maison.pc["en_ligne"] != pc:
                n.hub.maison.pc = {"nom": "PC", "en_ligne": pc, "depuis": int(n.s.t)}
        n.tick() if temp is None else (n.hub.presence.tick(), n.hub.routines.tick(), n.hub.automatismes.tick(temp))


def balayer(n, macs=(BOX,), sec=300, tours=1):
    """Un balayage de voisins.py, 5 minutes plus tard (macs=None : réseau introuvable)."""
    for _ in range(tours):
        n.s.t += sec
        n.s.m += sec
        v = n.hub.voisins
        if macs is None:
            v.res = None
        else:
            v.moi = "02:00:00:00:00:99"
            with v.lock:
                v.en_ligne = set(macs) | {v.moi}
                for m in macs:
                    v.connus.setdefault(m, {"nom_perso": {TEL: "Téléphone d'Alex", AUTRE: "Tablette de Sam"}.get(m, "Box"), "connu": True, "prevenir": False, "ip": "192.168.1.9",
                                                    "nom_auto": "", "premiere_vue": 1})["derniere_vue"] = int(n.s.t)
            v.res = {"appareils": len(macs), "tailscale": None, "maj": int(n.s.t)}
        n.tick()


def oui(quoi):
    pass


def non(quoi):
    raise ApiError(401, quoi, "pin_requis")


def agir(n, action, exiger=oui, fort=True, **k):
    return n.r.agir(dict(k, action=action), None, exiger, fort, n.a)


def err(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return e.code


def routine(n, nom="Essai", actions=({"type": "musique", "commande": "pause"},), **k):
    agir(n, "routine", nom=nom, actions=list(actions), **k)
    return n.r.liste()[-1]["id"]


def auto(n, declencheur, quoi, nom="Auto", **k):
    agir(n, "auto", nom=nom, declencheur=declencheur, quoi=quoi, **k)
    return n.a.liste()[-1]["id"]


def mode(n, m, duree=None):
    n.hub.modes.agir({"mode": m} if duree is None else {"mode": m, "duree": duree})


def dits(n):
    return [x["texte"] for x in n.r.journal]


def photo(n, k):
    """Un petit PNG différent pour chaque `k`."""
    import struct

    def bloc(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    n.hub.photos.ajouter(b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)) + bloc(b"IDAT", zlib.compress(bytes([0, k, k, k, k, k, k] * 2))) + bloc(b"IEND", b""))


MSG = {"type": "message", "texte": "Coucou", "minutes": 1}
MUS = {"type": "musique", "commande": "lecture"}
JOURS = list(RO.JOURS)


def tout():
    # ================================================================================================ D. rien par défaut
    n = nouveau()
    s = n.s
    temoins = []
    for avec in (True, False):                   # la même tour, avec et sans les cinq modules : mêmes commandes, écritures, requêtes
        n = nouveau()
        if not avec:
            for m in (n.r, n.a, n.p, n.hub.archive_photos, n.hub.pc_auto):
                m.tick = lambda *a, **k: None
        s = n.s
        for l in (s.commandes, s.ecrits, s.requetes, n.alertes):
            l.clear()
        for k in range(48 * 30):
            tour(n, 120)
            if k % 3 == 0:
                balayer(n, (BOX, TEL) if k % 60 < 30 else (BOX,), sec=0)
            if k == 300:
                n.s.pc.on = True
            if k == 700:
                n.s.pc.on = False
            if k == 400:
                n.hub.alerte("disque", "warn", "Disque presque plein")
        temoins.append((sorted(" ".join(c)[:80] for c in s.commandes), sorted(s.ecrits), len(s.requetes), [a["type"] for a in n.alertes]))
    verifier("D1", temoins[0] == temoins[1], "48 h sans rien régler (téléphone qui va et vient, PC, alerte) : aucune commande, écriture, requête ni notification de plus",
             [(len(a), len(b), c, d) for a, b, c, d in temoins])
    verifier("D2", not any(k in n.state.d for k in ("routines", "routines_etat", "presence", "presence_etat", "presence_mode", "pc_auto", "pc_auto_etat", "photos_archive"))
             and not any(RO.FICHIER_JOURNAL == p or PR.FICHIER == p for p in s.files), "aucune clé d'état, aucun fichier")
    pc = n.hub.pc_auto.status()
    verifier("D3", n.r.liste() == [] and n.r.boutons() is None and not any(pc[q]["actif"] for q in ("sauvegarde", "reveil", "extinction")) and not pc["photos"]["actif"]
             and not any(n.p.reglages()[k] for k in ("actif", "absent_auto", "historique")) and pc["sauvegarde"]["reeteindre"] is pc["sauvegarde"]["vacances"] is False, "tout est vide ou éteint")
    verifier("D4", dict((t[0], t[3]) for t in NO.TYPES)["routine"] is True and [NO.Limiteur.budget({"type": "routine", "niveau": x}) for x in ("info", "warn")] == ["routine", "routine_alerte"], "type de notification à part, avec son budget")

    # ================================================================================================ R. routines
    n = nouveau()
    s, h = n.s, n.hub
    for i, m in enumerate(RO.MODELES):
        agir(n, "routine", nom=m["nom"], icone=m["icone"], actions=m["actions"])
    verifier("R1", [r["nom"] for r in n.r.liste()] == ["Bonne nuit", "Je pars", "Soirée film", "Réveil en douceur"] and all(a["ok"] for r in n.r.status()["routines"] for a in r["actions"]),
             "les quatre modèles s'enregistrent tels quels")
    HORS = [{"type": "eteindre"}, {"type": "tour", "commande": "eteindre"}, {"type": "app", "app": "pihole", "sens": "desinstaller"}, {"type": "app", "app": "minecraft", "sens": "demarrer"},
            {"type": "app", "app": "../x", "sens": "demarrer"}, {"type": "mode", "mode": "vacances", "duree": None}, {"type": "mode", "mode": "travail", "duree": None},
            {"type": "mode", "mode": "cinema", "duree": "99h"}, {"type": "pc", "cible": "x; reboot"}, {"type": "pc", "cible": "pc", "sens": "eteindre"}, {"type": "message", "texte": "a", "minutes": 1, "reveiller": True},
            {"type": "message", "texte": "x" * 121, "minutes": 1}, {"type": "notification", "texte": ""}, {"type": "attendre", "minutes": 61}, {"type": "attendre", "minutes": True},
            {"type": "attendre", "minutes": 0}, {"type": "musique", "commande": "volume", "valeur": 101}, {"type": "musique", "commande": "morceau", "valeur": 30},
            {"type": "ecran", "commande": "page", "page": "reglages"}, {"type": "minuteur", "favori": "00000000"}, {"type": ["mode"]}, {"type": "__class__"}, "mode", None, 3, {}]
    codes = [err(agir, n, "routine", nom="X", actions=[a]) for a in HORS]
    verifier("R2", all(codes) and len(n.r.liste()) == 4, "action hors liste, champ en trop ou valeur hors bornes : refusé", list(zip(HORS, codes)))
    bornes = [err(agir, n, "routine", nom="X", actions=l) for l in ([], [MSG] * 13, [{"type": "attendre", "minutes": 60}] * 3, "x")]
    noms = [err(agir, n, "routine", nom=x, actions=[MSG]) for x in ("", "x" * 31, None, "bonne NUIT", "\u202e")]
    champs = err(agir, n, "routine", nom="X", actions=[MSG], pouvoir=True), err(agir, n, "eval", code="1")
    verifier("R3", all(bornes) and all(noms) and champs == ("champ", "action"), "bornes : 12 actions, 120 minutes d'attente, nom unique et propre", (bornes, noms, champs))
    for i in range(16):
        routine(n, "R%d" % i)
    verifier("R4", err(routine, n, "Trop") == "plein", "20 routines au plus")

    n = nouveau()
    s, h = n.s, n.hub
    fav = h.tableau.status()["favoris"][0]["id"]
    i = routine(n, "Tout", [{"type": "minuteur", "favori": fav}, {"type": "musique", "commande": "volume", "valeur": 12}, MUS, {"type": "veilleuse", "teinte": "ambre", "intensite": "faible", "minutes": 15},
                            MSG, {"type": "pc", "cible": "pc"}, {"type": "notification", "texte": "<b>Sam</b>"}, {"type": "app", "app": "jellyfin", "sens": "demarrer"},
                            {"type": "attendre", "minutes": 2}, {"type": "app", "app": "pihole", "sens": "arreter"}, {"type": "mode", "mode": "cinema", "duree": "3h"}])
    texte = agir(n, "lancer", id=i)
    envoi = [a for a in n.alertes if a["type"] == "routine"]
    avant = (h.horloge.status()["minuteurs"][0]["nom"], h.musique.reglages(), h.ecran_vivant.status()["veilleuse"]["teinte"], len(h.ecran_vivant.file), s.pc.paquets, s.containers["ydz-jellyfin-jellyfin-1"]["state"])
    ec = n.r.status()["routines"][0]["en_cours"]
    verifier("R5", texte == "Routine lancée." and avant == ("Pâtes", {"allumee": True, "volume": 12}, "ambre", 1, 3, "running") and ec["etape"] == 9 and h.modes.actif() == "normal",
             "les actions se font dans l'ordre, par les modules existants ; l'attente retient la suite", (texte, avant, ec))
    verifier("R6", len(envoi) == 1 and envoi[0]["texte"] == "Notification d'une routine" and envoi[0]["texte_envoi"] == "‹b›Sam‹/b›" and "Sam" not in json.dumps(h.activite.liste(99), ensure_ascii=False),
             "notification : libellé fixe au journal, texte nettoyé envoyé", envoi)
    e2 = err(agir, n, "lancer", id=i)
    tour(n, 60)
    a = h.modes.actif()
    tour(n, 61)
    verifier("R7", e2 == "en_cours" and a == "normal" and h.modes.actif() == "cinema" and s.containers["ydz-pihole-pihole-1"]["state"] == "exited" and not n.r.courantes and len(dits(n)) == 1 and dits(n)[0].startswith("Terminée"),
             "une seule exécution à la fois ; la suite part après l'attente ; journal", (e2, a, h.modes.actif(), dits(n)))
    i = routine(n, "Longue", [{"type": "attendre", "minutes": 30}, {"type": "mode", "mode": "nuit", "duree": None}])
    agir(n, "lancer", id=i)
    agir(n, "arreter", non, False, id=i)
    tour(n, 1900)
    verifier("R8", h.modes.actif() == "cinema" and "Arrêtée à l'étape 1 sur 2." in dits(n) and err(agir, n, "arreter", id=i) == "pas_en_cours", "arrêt en cours de route, même depuis l'écran : la suite ne part pas", dits(n))
    s.docker_rate = True
    i = routine(n, "Rate", [{"type": "app", "app": "pihole", "sens": "demarrer"}, {"type": "mode", "mode": "nuit", "duree": None}])
    c = err(agir, n, "lancer", id=i)
    verifier("R9", c == "etape" and h.modes.actif() == "cinema" and dits(n)[-1].startswith("Arrêtée à l'étape 1 (démarrer ou arrêter une app) :"), "une étape qui échoue arrête la routine, avec un message clair", (c, dits(n)[-1]))
    s.docker_rate = False
    apps = dict(n.state.get("apps"))
    apps.pop("pihole")
    n.state.set("apps", apps)
    c = err(agir, n, "lancer", id=i)
    st = n.r.status()["routines"]
    verifier("R10", c == "etape" and "n'est pas installée" in dits(n)[-1] and [r for r in st if r["id"] == i][0]["actions"][0]["ok"] is False, "app retirée depuis : étape signalée, rien d'autre", dits(n)[-1])
    l = [routine(n, "L%d" % k, [{"type": "attendre", "minutes": 5}]) for k in range(5)]
    c = [err(agir, n, "lancer", id=x) for x in l]
    verifier("R11", c == [None] * 4 + ["trop"], "quatre exécutions en même temps au plus", c)
    n.r.journal = []
    for k in range(130):
        n.r.noter("x", "y", True, "%d" % k)
    n.r.sauver(force=True)
    relu = nouveau(s=s)
    verifier("R12", len(n.r.journal) == 100 and len(relu.r.journal) == 100 and relu.r.courantes == [], "journal borné à 100, relu ; une exécution ne survit pas à un redémarrage")
    k0 = s.ecrits.count(RO.FICHIER_JOURNAL)
    tour(relu, 60, 60)
    verifier("R13", s.ecrits.count(RO.FICHIER_JOURNAL) == k0, "journal : aucune écriture quand rien ne change")
    n.state.set("routines", {"liste": [{"id": "zz"}, 3, {"id": "0123abcd", "nom": "ok", "actions": [{"type": "rm"}]}, {"id": "0123abce", "nom": "bon", "actions": [MSG], "ecran": "oui"}], "autos": "x", "suspendu": 1})
    verifier("R14", [(r["nom"], r["ecran"]) for r in n.r.liste()] == [("bon", False)] and n.a.liste() == [] and n.r.suspendu() is False and n.r.status(), "état abîmé : les entrées fautives sautent, une marque douteuse vaut non")

    # ================================================================================================ E. escalade et niveaux (vraies requêtes)
    n = nouveau()
    s, h = n.s, n.hub
    port = port_libre()
    srv = serve(n, port, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    B = "http://127.0.0.1:%d" % port

    def http(m, route_, corps=None, en=None):
        n.r.debit.vus.clear(), n.p.debit.vus.clear(), h.pc_auto.debit.vus.clear()
        rq = urllib.request.Request(B + route_, method=m, data=None if corps is None else json.dumps(corps).encode(), headers=dict(en or {}, **{"Content-Type": "application/json"}))
        try:
            with urllib.request.urlopen(rq, timeout=20) as r_:
                return r_.status, json.loads(r_.read().decode() or "{}")
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read().decode() or "{}")
    ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
    a0 = http("POST", "/api/routines", {"action": "routine", "nom": "a", "actions": [MSG]}, ECRAN)
    http("POST", "/api/auth/pin", {"pin": PIN}, ECRAN)
    S = {"Authorization": "Bearer " + http("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
    niveaux = {(m_, rx.pattern.strip("^$")): (a_, hb) for m_, rx, a_, hb, _ in ROUTES}
    verifier("E1", all(niveaux[(m_, "/api/" + x)] == (a_, True) for x in ("routines", "presence", "pc-auto") for m_, a_ in (("GET", "lecture"), ("POST", "action"))) and a0[1]["code"] == "pin_non_defini",
             "niveaux explicites ; avant le premier code, rien ne se crée", a0)
    oui_ = routine(n, "Permise", [MUS], ecran=True)
    non_ = routine(n, "Privée", [MSG])
    FORTES = [("routines", x) for x in ({"action": "routine", "nom": "b", "actions": [MSG]}, {"action": "routine", "id": oui_, "actions": [{"type": "app", "app": "pihole", "sens": "arreter"}]},
              {"action": "routine", "id": non_, "ecran": True}, {"action": "routine", "id": non_, "jeton": True}, {"action": "routine_supprimer", "id": oui_}, {"action": "lancer", "id": non_},
              {"action": "suspendre", "actif": False}, {"action": "journal_effacer"}, {"action": "auto", "nom": "a", "declencheur": {"type": "joueur"}, "quoi": {"action": MSG}},
              {"action": "auto_supprimer", "id": oui_}, {"action": "auto_reprendre", "id": oui_})]
    FORTES += [("presence", {"action": "regler", "actif": False}), ("presence", {"action": "effacer"}), ("pc-auto", {"action": "regler", "reveil": {"actif": True}}), ("pc-auto", {"action": "photos_lancer"})]
    avant = json.dumps(n.state.get("routines"))
    jeton = {"Authorization": "Bearer " + h.raccourcis.creer({"nom": "n", "permissions": list(p[0] for p in __import__("ydz.raccourcis", fromlist=["x"]).PERMISSIONS if p[0] != "agents")})["jeton"]}
    e = [http("POST", "/api/" + r_, c_, ECRAN) for r_, c_ in FORTES]
    verifier("E2", all(c_ == 401 and x["code"] == "pin_requis" and x["preuve_forte"] for c_, x in e) and json.dumps(n.state.get("routines")) == avant, "écran sans code : créer, modifier, marquer, relancer, régler… demandent tous le code", [(x[0], x[1].get("code")) for x in e])
    for nom, en in (("E3", None), ("E4", jeton), ("E5", dict(ECRAN, **{"X-Forwarded-For": "192.168.1.77"}))):
        r_ = {http("POST", "/api/" + x, c_, en)[0] for x, c_ in FORTES + [("routines", {"action": "lancer", "id": oui_}), ("routines", {"action": "suspendre", "actif": True})]}
        g = [http("GET", "/api/" + x, None, en)[0] for x in ("routines", "presence", "pc-auto")]
        verifier(nom, r_ == {401} and g == [401] * 3, {"E3": "réseau sans session", "E4": "jeton Siri (toutes permissions) sur ces routes", "E5": "par un relais"}[nom] + " : tout est refusé", (r_, g))
    x = http("POST", "/api/routines", {"action": "lancer", "id": oui_}, ECRAN)
    verifier("E6", x[0] == 200 and h.musique.reglages()["allumee"] and set(x[1]) == {"ecran", "reduit", "suspendu", "revision", "ok", "texte"}, "écran sans code : lance la routine marquée, et ne reçoit que ses boutons", x)
    g = http("GET", "/api/routines", None, ECRAN)[1]
    et = http("GET", "/api/etat", None, ECRAN)[1]
    verifier("E7", "Privée" not in json.dumps([g, et], ensure_ascii=False) and set(et["routines"]) == {"r"} and et["routines"]["r"] == g["revision"] and [r["nom"] for r in g["ecran"]] == ["Permise"] and "journal" not in g and http("GET", "/api/presence", None, ECRAN)[0] == 401,
             "écran sans code : ni routine privée, ni journal, ni présence", g)
    d = http("GET", "/api/routines", None, S)[1]
    verifier("E8", [r["nom"] for r in d["routines"]] == ["Permise", "Privée"] and d["options"]["apps"] and http("POST", "/api/routines", {"action": "lancer", "id": non_}, S)[0] == 200 and http("GET", "/api/presence", None, S)[0] == 200,
             "session avec code : tout")
    c = http("POST", "/api/routines", {"action": "suspendre", "actif": True}, ECRAN)[0], http("POST", "/api/routines", {"action": "suspendre", "actif": False}, S)[0]
    verifier("E9", c == (200, 200), "suspendre se fait aussi de l'écran, reprendre demande une session", c)
    http("POST", "/api/invites", {"duree": "2h"}, ECRAN)
    inv = [http("GET", "/api/" + x, None, ECRAN)[0] for x in ("routines", "presence", "pc-auto")] + [http("POST", "/api/routines", {"action": "lancer", "id": oui_}, ECRAN)[0]]
    red = http("GET", "/api/etat", None, ECRAN)[1]
    http("POST", "/api/invites", {"quitter": True}, S)
    verifier("E10", inv == [403] * 4 and "routines" not in red and "routine" not in json.dumps(visiteur.etat_public(h)).lower(), "mode Invités et visiteurs : rien de nouveau", inv)
    p = nouveau(role="vault")
    verifier("E11", {p._dispatch(m_, "/api/" + x, {}, {}, {"local": True, "sig": True, "client": "x"})[0] for m_ in ("GET", "POST") for x in ("routines", "presence", "pc-auto")} == {404}, "nœud pair : ces routes n'existent pas")
    jo = json.dumps(h.activite.liste(400), ensure_ascii=False)
    verifier("E12", "Permise" not in jo and "Privée" not in jo and "Routine lancée" in jo, "journal d'activité : jamais le nom d'une routine")
    src = "".join(open(os.path.join(SRC, "lib/ydz", f)).read() for f in ("routines.py", "automatismes.py", "presence.py", "pc_auto.py", "archive_photos.py"))
    verifier("E13", not re.search(r"\b(eval|exec|os\.system|popen)\s*\(|shell\s*=\s*True", src), "ni expression évaluée, ni shell")
    verifier("E14", set(RO.VERIFIER) == {"mode", "minuteur", "musique", "ecran", "veilleuse", "message", "pc", "app", "notification", "attendre"}, "la liste des actions est celle du rapport")

    # ================================================================================================ J. jeton Siri
    rc = h.raccourcis
    perms = {x["id"]: x["defaut"] for x in rc.status()["permissions"]}
    sans = {"Authorization": "Bearer " + rc.creer({"nom": "s", "permissions": ["etat", "mode", "musique", "parler"]})["jeton"]}
    marque = routine(n, "Bonne nuit", [{"type": "mode", "mode": "nuit", "duree": None}], jeton=True)
    r_ = [http("POST", "/api/raccourci/routine", c_, t_) for c_, t_ in (({"nom": "Bonne nuit"}, sans), ({"nom": "Privée"}, jeton))]
    s.m += 11
    absente = http("POST", "/api/raccourci/routine", {"nom": "Nexiste"}, jeton)
    trop = http("POST", "/api/raccourci/routine", {"nom": "bonne nuit"}, jeton)
    s.m += 11
    ok = http("POST", "/api/raccourci/routine", {"nom": "bonne  NUIT"}, jeton)
    verifier("J1", perms["routines"] is False and r_[0][0] == 403 and r_[1][0] == 404 and r_[1][1]["erreur"] == absente[1]["erreur"] and trop[0] == 429 and ok[0] == 200 and h.modes.actif() == "nuit",
             "permission décochée ; seulement une routine marquée ; inconnue et non marquée : même réponse ; une par 10 s", (r_, absente, trop, ok))
    s.m += 11
    champs = [http("POST", "/api/raccourci/routine", c_, jeton)[0] for c_ in ({"nom": "Bonne nuit", "actions": [MSG]}, {"id": marque})]
    auj = time.strftime("%Y-%m-%d", time.localtime(s.t + 3 * 86400))
    h.modes.agir({"mode": "vacances", "retour": auj})
    v = http("POST", "/api/raccourci/routine", {"nom": "Bonne nuit"}, jeton)
    p_ = http("POST", "/api/raccourci/parler", {"texte": "lance la routine bonne nuit"}, jeton)
    verifier("J2", champs == [400, 400] and v[0] == 409 and h.modes.actif() == "vacances" and p_[1]["ok"] is False, "rien d'autre qu'un nom ; un jeton ne sort jamais du mode Vacances ; « Parler » ne connaît pas les routines", (champs, v, p_))
    srv = getattr(srv, "serveur", srv)
    getattr(srv, "shutdown", lambda: None)()

    # ================================================================================================ A. automatisations
    n = nouveau()
    s, h = n.s, n.hub
    MAUVAIS = [{"type": "si", "si": "temp > 3"}, {"type": "heure", "heure": "25:00", "jours": JOURS}, {"type": "heure", "heure": "07:00", "jours": []}, {"type": "heure", "heure": "07:00"},
               {"type": "soleil", "quand": "lever", "decalage": 7, "jours": JOURS}, {"type": "mode", "mode": "x"}, {"type": "alerte", "alerte": "routine"}, {"type": "alerte", "alerte": "pin; x"},
               {"type": "temperature", "seuil": 66}, {"type": "joueur", "nom": "Sam"}, {"type": "pc", "sens": True}, None, "heure", {"type": {}}]
    c = [err(auto, n, d_, {"action": MSG}) for d_ in MAUVAIS]
    q = [err(auto, n, {"type": "joueur"}, x) for x in ({"action": {"type": "eteindre"}}, {"action": {"type": "attendre", "minutes": 3}}, {"routine": "00000000"}, {"commande": "ls"}, {}, None)]
    verifier("A1", all(c) and all(q) and not n.a.liste(), "déclencheur ou action hors liste, champ en trop : refusé", (c, q))
    verifier("A2", err(auto, n, {"type": "pc", "sens": "eteint"}, {"action": {"type": "pc", "cible": "pc"}}) == "boucle" and err(auto, n, {"type": "mode", "mode": "vacances"}, {"action": MSG}) == "vacances",
             "une boucle visible d'avance ou une automatisation qui ne partirait jamais : refusées")
    ids = {}
    for nom, d_ in (("mode", {"type": "mode", "mode": "cinema"}), ("allume", {"type": "pc", "sens": "allume"}), ("eteint", {"type": "pc", "sens": "eteint"}), ("alerte", {"type": "alerte", "alerte": "disque"}),
                    ("joueur", {"type": "joueur"}), ("temp", {"type": "temperature", "seuil": 70}), ("coucher", {"type": "soleil", "quand": "coucher", "decalage": -30, "jours": JOURS})):
        ids[nom] = auto(n, d_, {"action": {"type": "musique", "commande": "volume", "valeur": 10}}, nom, delai_min=1)
    tour(n, 30, 8)
    r0 = [x["nom"] for x in n.r.journal]

    def partis():
        l = [x["nom"] for x in n.r.journal]
        n.r.journal = []
        return l
    partis()
    mode(n, "cinema")
    tour(n)
    a1 = partis()
    s.pc.on = True
    tour(n)
    a2 = partis()
    h.alerte("temperature", "warn", "Un Pi chauffe")
    h.alerte("disque", "warn", "Disque presque plein")
    tour(n)
    a3 = partis()
    h.alerte("minecraft", "info", "Sam a rejoint le serveur Minecraft (1/10)", joueur="Sam")
    tour(n)
    a4 = partis()
    tour(n, 2, 4, temp=71.0)
    a5 = partis()
    tour(n, 2, 3, temp=71.0)
    tour(n, 60, 3, temp=67.0)
    tour(n, 60, 9, temp=72.0)
    a6 = partis()
    tour(n, 2, 1, temp=60.0)
    tour(n, 30, 6, temp=72.0)
    a7 = partis()
    s.pc.on = False
    tour(n, 60, 2)
    a8 = partis()
    tour(n, 60, 2)
    a9 = partis()
    verifier("A3", r0 == [] and (a1, a2, a3, a4) == (["mode"], ["allume"], ["alerte"], ["joueur"]), "mode, PC allumé, alerte de ce type seulement, joueur : chacun déclenche la sienne", (r0, a1, a2, a3, a4))
    verifier("A4", a5 == [] and a6 == ["temp"] and a7 == ["temp"], "température : plusieurs relevés de suite, puis il faut redescendre de 5 °C", (a5, a6, a7))
    verifier("A5", a8 == [] and a9 == ["eteint"], "PC éteint : seulement après plusieurs relevés sans réponse", (a8, a9))
    cou = n.a.echeance({"type": "soleil", "quand": "coucher", "decalage": -30, "jours": JOURS}, True)
    ete = time.strftime("%H:%M", time.localtime(cou))
    tour(n, 60, int((cou - s.t) // 60) + 3)
    x = partis()
    tour(n, 60, 600)
    verifier("A6", "16:30" < ete < "17:00" and x.count("coucher") == 1 and "coucher" not in partis(), "coucher du soleil moins 30 minutes : une fois par jour", (ete, x))
    h.modes.agir({"mode": "vacances", "retour": time.strftime("%Y-%m-%d", time.localtime(s.t + 5 * 86400))})
    h.alerte("disque", "warn", "Disque presque plein encore")
    tour(n)
    b1 = partis()
    agir(n, "auto", id=ids["alerte"], vacances=True)
    h.alerte("disque", "warn", "Disque presque plein encore une fois")
    tour(n)
    b2 = partis()
    mode(n, "absent")
    agir(n, "auto", id=ids["alerte"], absent=False)
    s.m += 600
    h.alerte("disque", "warn", "Disque presque plein toujours")
    tour(n)
    b3 = partis()
    verifier("A7", (b1, b2, b3) == ([], ["alerte"], []), "Vacances et Absent : seulement si sa case le dit", (b1, b2, b3))
    i = routine(n, "Longue", [{"type": "attendre", "minutes": 30}, {"type": "mode", "mode": "nuit", "duree": None}])
    auto(n, {"type": "alerte", "alerte": "debit"}, {"routine": i}, "suite")
    e = err(agir, n, "routine_supprimer", id=i)
    h.alerte("debit", "warn", "x")
    tour(n)
    en = len(n.r.courantes)
    agir(n, "suspendre", non, False, actif=True)
    h.alerte("debit", "warn", "y")
    tour(n, 600, 5)
    verifier("A8", e == "utilisee" and en == 1 and not n.r.courantes and h.modes.actif() == "absent" and not n.a.actives(), "tout suspendre : l'exécution automatique en cours s'arrête, plus rien ne part", (e, en, dits(n)))

    # ================================================================================================ B. boucles, débit, échecs
    n = nouveau()
    s, h = n.s, n.hub
    a1 = auto(n, {"type": "mode", "mode": "nuit"}, {"action": {"type": "mode", "mode": "cinema", "duree": None}}, "A", delai_min=1)
    a2 = auto(n, {"type": "mode", "mode": "cinema"}, {"action": {"type": "mode", "mode": "nuit", "duree": None}}, "B", delai_min=1)
    mode(n, "nuit")
    tour(n, 2, 20)
    p_ = n.r.etat()["pauses"]
    verifier("B1", list(p_) == [a1] and p_[a1]["raison"] == "boucle" and len([x for x in n.r.journal if x["texte"] == "Terminée."]) == 2 and any("Boucle coupée" in x for x in dits(n)) and [x["type"] for x in n.alertes].count("routine") == 1,
             "A lance B qui relancerait A : coupé, A en pause, un message", (p_, dits(n)))
    tour(n, 60, 100)
    verifier("B2", len(n.r.journal) == 3, "et rien ne repart ensuite", dits(n))
    n = nouveau()
    s, h = n.s, n.hub
    ch = {"nuit": "cinema", "cinema": "travail", "travail": "absent"}
    for x, y in ch.items():
        auto(n, {"type": "mode", "mode": x}, {"action": {"type": "mode", "mode": y, "duree": "1h"}}, x, delai_min=1)
    mode(n, "nuit")
    tour(n, 2, 20)
    verifier("B3", h.modes.actif() == "travail" and any("déjà 2 automatisations à la suite" in x for x in dits(n)) and not n.r.etat()["pauses"], "deux niveaux au plus : la troisième ne part pas", (h.modes.actif(), dits(n)))
    n = nouveau()
    s, h = n.s, n.hub
    b = auto(n, {"type": "mode", "mode": "normal"}, {"action": {"type": "mode", "mode": "cinema", "duree": "1h"}}, "N", delai_min=1)
    mode(n, "nuit")
    tour(n)
    mode(n, "normal")
    tour(n, 60, 400)
    verifier("B4", h.modes.actif() == "normal" and n.r.etat()["pauses"][b]["raison"] == "boucle", "boucle lente (la fin du mode qu'elle a posé la relancerait) : coupée aussi", (h.modes.actif(), dits(n)))
    n = nouveau()
    s, h = n.s, n.hub
    b = auto(n, {"type": "alerte", "alerte": "app"}, {"action": {"type": "app", "app": "jellyfin", "sens": "demarrer"}}, "App", delai_min=1, tiers=True)
    tour(n, 60, 2)
    h.alerte("app", "warn", "une")
    tour(n)
    s.m, s.t = s.m + 120, s.t + 120
    h.alerte("app", "warn", "deux")
    tour(n)
    verifier("B5", not n.r.etat()["pauses"] and any("peut-être la cause" in x for x in dits(n)) and [x["texte"] for x in n.r.journal].count("Terminée.") == 1, "effet probable de sa propre action : pas relancée, sans pause", dits(n))
    n = nouveau()
    s, h = n.s, n.hub
    b = auto(n, {"type": "alerte", "alerte": "disque"}, {"action": MUS}, "D", delai_min=5)
    tour(n, 60, 2)
    for k in range(30):
        h.alerte("disque", "warn", "n%d" % k)
        tour(n, 60)
    c1 = dits(n).count("Terminée.")
    for k in range(30):
        h.alerte("disque", "warn", "m%d" % k)
        tour(n, 60)
    c2 = dits(n).count("Terminée.")
    for k in range(400):
        h.alerte("disque", "warn", "p%d" % k)
        tour(n, 200)
    c3 = len([x for x in n.r.journal if x["texte"] == "Terminée."])
    verifier("B6", c1 == 6 and c2 == 6 and any("trop souvent" in x for x in dits(n)) and max(map(len, n.a.departs.values())) <= AU.PAR_JOUR, "délai minimal respecté, 6 par heure et 24 par jour au plus, dit une fois", (c1, c2, c3, {k: len(v) for k, v in n.a.departs.items()}))
    n = nouveau()
    s, h = n.s, n.hub
    b = auto(n, {"type": "alerte", "alerte": "disque"}, {"action": {"type": "app", "app": "jellyfin", "sens": "demarrer"}}, "E", delai_min=1, tiers=True)
    tour(n, 60, 2)
    s.docker_rate = True
    for k in range(5):
        h.alerte("disque", "warn", "n%d" % k)
        tour(n, 1000)
        if k == 1:
            n2 = nouveau(s=s)                    # le compte des échecs survit à un redémarrage
            n, h = n2, n2.hub
            tour(n, 61)
    verifier("B7", n.r.etat()["pauses"][b]["raison"] == "echecs" and len([x for x in dits(n) if x.startswith("Arrêtée")]) >= 2 and n.a.status()["autos"][0]["pause"], "trois échecs de suite : en pause", dits(n))
    s.docker_rate = False
    agir(n, "auto_reprendre", id=b)
    tour(n, 70)
    h.alerte("disque", "warn", "z")
    tour(n)
    verifier("B8", not n.r.etat()["pauses"] and not n.r.etat()["echecs"] and dits(n)[-1] == "Terminée.", "relancée à la main, elle repart", dits(n)[-2:])

    # ================================================================================================ H. heures, démarrage, saut d'horloge
    def prete(t, h_="07:30"):
        n = nouveau(t)
        routine(n, "Matin", [MUS], horaire={"actif": True, "heure": h_, "jours": JOURS})
        auto(n, {"type": "heure", "heure": h_, "jours": JOURS}, {"action": MSG}, "Auto matin")
        n.s.files[RO.HORLOGE_SURE] = ""
        n.r.journal = []
        return n
    n = prete(heure(2026, 12, 23, 7, 0))
    tour(n, 2, 15 * 60 + 60)
    n1 = [x["nom"] for x in n.r.journal]
    tour(n, 60, 24 * 60)
    verifier("H1", sorted(n1) == ["Auto matin", "Matin"] and len(n.r.journal) == 4, "à l'heure dite, une fois par jour", (n1, len(n.r.journal)))
    n = prete(heure(2026, 12, 23, 7, 0))
    n.s.t, n.s.m = heure(2026, 12, 23, 7, 33), n.s.m + 33 * 60
    n = nouveau(s=n.s)
    tour(n, 2, 5)
    r1 = len(n.r.journal)
    n = nouveau(s=n.s)
    tour(n, 2, 5)
    verifier("H2", r1 == 2 and [len(x) for x in n.a.departs.values()] == [1] and len([x for x in n.r.journal]) in (0, 2), "tour coupée à l'heure dite, revenue 3 minutes après : rattrapée une fois, pas deux", (r1, n.a.departs))
    n = prete(heure(2026, 12, 23, 7, 0))
    n.s.t, n.s.m = heure(2026, 12, 26, 7, 36), n.s.m + 60
    n = nouveau(s=n.s)
    tour(n, 2, 5)
    verifier("H3", not n.r.journal, "revenue plus de 5 minutes après (et trois jours plus tard) : perdu, aucune rafale", dits(n))
    n = prete(heure(2026, 12, 23, 3, 0))
    tour(n, 2, 3)
    n.s.t = heure(2026, 12, 23, 7, 32)
    tour(n, 2, 30)
    r1 = len(n.r.journal)
    n.s.t = heure(2026, 12, 23, 7, 25)
    tour(n, 2, 200)
    r2 = len(n.r.journal)
    n.s.t = heure(2026, 12, 23, 7, 20)
    tour(n, 2, 400)
    verifier("H4", r1 == 0 and r2 == 2 and len(n.r.journal) == 2, "saut en avant par-dessus l'heure : perdu ; l'horloge recule : une seule fois quand même", (r1, r2, len(n.r.journal)))
    n = prete(heure(2026, 12, 23, 7, 29))
    del n.s.files[RO.HORLOGE_SURE]
    n = nouveau(s=n.s)
    n.s.files.pop(RO.HORLOGE_SURE, None)
    tour(n, 2, 60)
    verifier("H5", not n.r.journal, "horloge ni synchronisée ni éprouvée : rien ne part")
    n = prete(heure(2026, 12, 23, 7, 0))
    agir(n, "suspendre", actif=True)
    tour(n, 60, 31)
    agir(n, "suspendre", actif=False)
    tour(n, 2, 5)
    verifier("H6", not n.r.journal, "heure passée pendant la suspension : pas de rattrapage à la reprise", dits(n))
    n = prete(heure(2026, 12, 23, 7, 0))
    n.hub.modes.agir({"mode": "vacances", "retour": "2026-12-28"})
    tour(n, 60, 32)
    verifier("H7", dits(n) == ["Pas lancée : mode Vacances."], "routine programmée : jamais en Vacances", dits(n))
    n = nouveau()
    s = n.s
    for d_ in ({"type": "mode", "mode": "nuit"}, {"type": "pc", "sens": "allume"}, {"type": "alerte", "alerte": "disque"}, {"type": "temperature", "seuil": 60}):
        auto(n, d_, {"action": MUS}, d_["type"])
    mode(n, "nuit")
    n.r.journal, s.pc.on = [], True
    n.r.sauver(force=True)
    n = nouveau(s=s)
    n.a._chaud = {}                              # premier regard sur la température : 80 °C
    n.hub.alerte("disque", "warn", "au démarrage")
    tour(n, 2, 20, temp=80.0)
    verifier("H8", not n.r.journal, "redémarrage du démon (mode Nuit, PC allumé, Pi chaud, alerte) : point de départ, rien ne part", dits(n))
    os.environ["TZ"] = "Europe/Paris"
    c = [time.strftime("%d %H:%M", time.localtime(RO.echeance("02:30", JOURS, heure(2027, 3, 28, 0), True))), time.strftime("%d %H:%M", time.localtime(RO.echeance("02:30", JOURS, heure(2027, 10, 31, 0), True)))]
    verifier("H9", c[0] in ("28 03:30", "28 01:30") and c[1] == "31 02:30", "changements d'heure : une échéance, jamais zéro ni deux", c)

    # ================================================================================================ P. présence
    def suivi(t=None, **k):
        n = nouveau(t or heure(2026, 12, 23, 10))
        balayer(n, (BOX, TEL, AUTRE))
        n.p.agir(dict({"action": "regler", "actif": True, "mac": TEL, "absent_auto": True, "historique": True}, **k))
        balayer(n, (BOX, TEL))
        return n
    n = nouveau()
    balayer(n, (BOX, TEL))
    e = [err(n.p.agir, dict(b_, action="regler")) for b_ in ({"actif": True}, {"mac": "02:00:00:00:00:77"}, {"mac": "x"}, {"mac": n.hub.voisins.moi}, {"minutes": 7}, {"minutes": True}, {"nuit_debut": "08:00"}, {"nuit_fin": "8h"}, {"actif": 1}, {"x": 1}, {})]
    verifier("P1", all(e) and not n.p.suit(), "réglages : un appareil reconnu, des choix fermés, une nuit qui dure", e)
    for _ in range(12):
        balayer(n, (BOX, TEL))
        balayer(n, (BOX,), tours=5)
    verifier("P2", n.hub.modes.actif() == "normal" and "presence_etat" not in n.state.d and PR.FICHIER not in n.s.files, "option éteinte : aucun mode, aucune trace")
    n = suivi()
    balayer(n, (BOX,), tours=3)
    m1 = n.hub.modes.actif()
    balayer(n, (BOX,))
    m2 = n.hub.modes.actif()
    hist = [x["present"] for x in n.p.status()["historique"]]
    balayer(n, (BOX,), tours=20)
    balayer(n, (BOX, TEL))
    verifier("P3", (m1, m2, n.hub.modes.actif()) == ("normal", "absent", "normal") and hist == [False] and [x["present"] for x in n.p.status()["historique"]] == [True, False], "parti depuis 15 minutes : Absent ; revenu : le mode d'avant ; historique", (m1, m2, n.hub.modes.actif(), hist))
    n = suivi()
    balayer(n, (BOX,), tours=2)
    balayer(n, (BOX, TEL))
    balayer(n, (BOX,), tours=3)
    a = n.hub.modes.actif()
    balayer(n, None, tours=2)
    balayer(n, (BOX,), tours=2)
    b = n.hub.modes.actif()
    balayer(n, (), tours=8)
    c = n.hub.modes.actif()
    balayer(n, (BOX,), sec=1500, tours=3)
    verifier("P4", (a, b, c, n.hub.modes.actif()) == ("normal",) * 4 and n.p.etat()["present"], "incertain (veille, balayage raté, réseau vide, trou) : le compte repart, rien ne change", (a, b, c, n.hub.modes.actif()))
    res = {}
    for m in ("nuit", "cinema", "travail", "absent", "vacances"):
        n = suivi()
        n.hub.modes.agir({"mode": m, **({"duree": "4h"} if m == "travail" else {"retour": "2026-12-28"} if m == "vacances" else {})})
        balayer(n, (BOX,), tours=5)
        d1 = n.hub.modes.actif()
        balayer(n, (BOX, TEL))
        res[m] = (d1, n.hub.modes.actif())
    verifier("P5", all(v == (m, m) for m, v in res.items() if m != "absent") and res["absent"] == ("absent", "normal"), "Nuit, Cinéma, Travail et Vacances ne sont jamais touchés ; un Absent mis juste avant de partir finit au retour (V10)", res)
    res = {}
    for m in ("nuit", "normal", "absent"):
        n = suivi()
        balayer(n, (BOX,), tours=5)
        mode(n, "nuit") if m == "absent" else None
        mode(n, m)
        balayer(n, (BOX,), tours=8)
        d1 = n.hub.modes.actif()
        balayer(n, (BOX, TEL))
        res[m] = (d1, n.hub.modes.actif())
    verifier("P6", all(v == (m, m) for m, v in res.items()), "un mode choisi à la main pendant l'absence n'est jamais écrasé, ni défait au retour", res)
    n = suivi(heure(2026, 12, 23, 21, 40))
    balayer(n, (BOX,), tours=110)
    a = n.hub.modes.actif(), time.strftime("%H:%M", time.localtime(n.s.t))
    balayer(n, (BOX,), tours=20)
    verifier("P7", a[0] == "normal" and n.hub.modes.actif() == "absent", "la nuit, un téléphone qui dort n'est pas parti ; après la plage, le compte repart", a)
    n = suivi()
    balayer(n, (BOX,), tours=5)
    n = nouveau(s=n.s)
    balayer(n, (BOX,), tours=2)
    a = n.hub.modes.actif()
    balayer(n, (BOX, TEL))
    b = n.hub.modes.actif()
    n = suivi()
    balayer(n, (BOX,), tours=5)
    s = n.s
    s.t += 60
    mode(n, "normal"), mode(n, "absent")
    n = nouveau(s=s)
    balayer(n, (BOX, TEL))
    verifier("P8", (a, b, n.hub.modes.actif()) == ("absent", "normal", "absent"), "redémarrage pendant l'absence : le retour marche encore, et l'Absent remis à la main reste", (a, b, n.hub.modes.actif()))
    n = suivi(historique=False)
    balayer(n, (BOX,), tours=5)
    a = PR.FICHIER in n.s.files
    n = suivi()
    for k in range(40):
        n.s.t += 86400 - 3000
        n.s.m += 86400 - 3000
        balayer(n, (BOX,), tours=5)
        balayer(n, (BOX, TEL))
    h_ = n.p.status()["historique"]
    n.p.agir({"action": "regler", "actif": False})
    n.s.t += 31 * 86400
    n.s.m += 31 * 86400
    tour(n)
    reste = PR.FICHIER in n.s.files
    n2 = suivi()
    balayer(n2, (BOX,), tours=5)
    n2.p.agir({"action": "effacer"})
    verifier("P9", not a and h_ and min(x["t"] for x in h_) >= n.s.t - 62 * 86400 and len(h_) <= 62 and not reste and PR.FICHIER not in n2.s.files, "historique : rien sans sa case, 30 jours au plus même une fois éteint, effacé d'un appui", (a, len(h_), reste))
    n = suivi()
    n.s.ecrits.clear()
    balayer(n, (BOX, TEL), tours=30)
    w = [p for p in n.s.ecrits if p == PR.FICHIER]
    balayer(n, (BOX,), tours=5)
    fuite = json.dumps([n.hub.snapshot(n.status()), n.hub.activite.liste(500), n.hub.agenda_tour.liste(), visiteur.etat_public(n.hub), n.hub.rapport.resume(), n.alertes], ensure_ascii=False, default=str)
    from ydz import diag
    fuite += json.dumps(diag.run(n), ensure_ascii=False) + json.dumps(n.sante.diagnostic.lancer(), ensure_ascii=False, default=str)
    verifier("P10", not w and "Téléphone d'Alex" not in fuite.replace(json.dumps(n.hub.voisins.status(), ensure_ascii=False)[1:-1], "").replace('"nom": "Téléphone d\'Alex"', "") and "presence_etat" not in fuite and "parti du réseau" not in fuite,
             "présence : pas d'écriture au repos ; ni l'état, ni le journal, ni l'agenda, ni le diagnostic n'en parlent")
    verifier("P11", SA.exclu(PR.FICHIER) and SA.exclu(RO.FICHIER_JOURNAL), "historique et journal hors de la sauvegarde : « effacer » est vrai partout")
    n = suivi()
    auto(n, {"type": "telephone", "sens": "depart"}, {"action": {"type": "musique", "commande": "volume", "valeur": 7}}, "part")
    auto(n, {"type": "telephone", "sens": "arrivee"}, {"action": {"type": "musique", "commande": "volume", "valeur": 44}}, "vient")
    balayer(n, (BOX,), tours=5)
    v1 = n.hub.musique.reglages()["volume"]
    balayer(n, (BOX, TEL))
    verifier("P12", (v1, n.hub.musique.reglages()["volume"]) == (7, 44) and "part" not in json.dumps(n.hub.activite.liste(99)), "départ et arrivée déclenchent ; rien au journal d'activité, que l'écran lit", v1)
    n = suivi()
    agir(n, "suspendre", actif=True)
    balayer(n, (BOX,), tours=6)
    verifier("P13", n.hub.modes.actif() == "normal", "tout suspendre vaut aussi pour le mode Absent automatique")

    # ================================================================================================ N. sauvegarde nocturne
    def nuit(t=None, photos=0, reeteindre=True, **k):
        n = nouveau(t or heure(2026, 12, 23, 1))
        n.s.files[RO.HORLOGE_SURE] = ""
        n.hub.sauvegarde.regler({"actif": True, "mode": "heure", "heure": "12:00"})
        n.s.files[n.hub.wol.CLE] = "clé"
        for x in range(photos):
            photo(n, x)
        n.hub.pc_auto.agir({"action": "regler", "sauvegarde": dict({"actif": True, "heure": "03:00", "reeteindre": reeteindre}, **k), **({"photos": {"actif": True}} if photos else {})})
        n.jusqua = lambda h_, pas=60: tour(n, pas, max(0, int((heure(2026, 12, 23, h_) - n.s.t) // pas)))
        n.dernier = lambda q="sauvegarde": n.hub.pc_auto.status()[q]["dernier"]
        return n

    def eteint(n):
        return [c_ for c_ in n.s.pc.ssh if c_.startswith("shutdown")]
    n = nouveau()
    e = [err(n.hub.pc_auto.agir, dict(b_, action="regler")) for b_ in ({"sauvegarde": {"actif": True}}, {"extinction": {"actif": True}}, {"sauvegarde": {"reeteindre": True}}, {"photos": {"actif": True}}, {"reveil": {"heure": "7h"}},
                                                                    {"reveil": {"jours": []}}, {"reveil": {"cible": "x"}}, {"autre": {}}, {"reveil": {"actif": 1}}, {"photos": {"garder": 60}}, {})]
    verifier("N1", e[:4] == ["sauvegarde", "non_configure", "non_configure", "sauvegarde"] and all(e), "rien ne s'allume sans la sauvegarde ou l'extinction existantes ; choix fermés", e)
    n = nuit()
    n.jusqua(4)
    f = os.listdir(n.s.pc.dossier)
    verifier("N2", n.s.pc.paquets == 3 and len(f) == 1 and f[0].endswith(".tar.gz.enc") and n.hub.sauvegarde.derniere()["verifiee"] == "oui" and len(eteint(n)) == 1 and not n.s.pc.on and n.dernier()["texte"] == "Sauvegarde faite, PC rééteint.",
             "PC éteint : réveillé, sauvegardé par le mécanisme existant, vérifié, rééteint", (n.s.pc.paquets, f, n.hub.sauvegarde.derniere(), n.dernier()))
    n = nuit()
    n.s.pc.on = True
    n.jusqua(4)
    verifier("N3", n.s.pc.paquets == 0 and not eteint(n) and n.s.pc.on and len(os.listdir(n.s.pc.dossier)) == 1 and "déjà allumé" in n.dernier()["texte"], "PC déjà allumé : sauvegardé, JAMAIS éteint", n.dernier())
    res = {}
    for nom in ("session", "maj", "muet", "sans case", "autre réveil", "session ouverte pendant la minute", "liste courte"):
        n = nuit(reeteindre=nom != "sans case")
        pc = n.s.pc
        if nom == "session":
            pc.programmes.append("explorer.exe")
        elif nom == "maj":
            pc.programmes.append("TiWorker.exe")
        elif nom == "muet":
            pc.muet = True
        elif nom == "liste courte":
            pc.programmes = pc.programmes[:4]
        elif nom == "autre réveil":
            pc.pendant = lambda c_, n=n: n.hub.wol.wake("pc") if c_.startswith("put") else None
        elif nom.startswith("session ouverte"):
            n.s.pendant_sommeil = lambda pc=pc: pc.programmes.append("explorer.exe") if pc.ssh else None
        n.jusqua(4)
        res[nom] = (len(eteint(n)), pc.on, n.dernier()["ok"], n.dernier()["texte"])
    verifier("N4", all(v[:3] == (0, True, True) for v in res.values()), "dans le doute, le PC reste allumé (session, mise à jour, muet, autre réveil, case décochée…)", res)
    n = nuit()
    n.s.pc.delai = None
    n.jusqua(10)
    al = [a for a in n.alertes if a["type"] == "sauvegarde" and "nuit" in a["texte"]]
    verifier("N5", n.s.pc.paquets == 9 and len(al) == 1 and al[0]["niveau"] == "info" and not os.listdir(n.s.pc.dossier) and not n.dernier()["ok"], "PC qui ne se réveille pas : 5 minutes, une alerte douce, aucun nouvel essai", (n.s.pc.paquets, al))
    n = nuit()
    n.s.pc.refuse = "^put"
    n.jusqua(6)
    verifier("N6", sum(c_.startswith("put") for c_ in n.s.pc.smb) == 1 and not [a for a in n.alertes if "nuit" in a["texte"]] and not n.dernier()["ok"] and not n.s.pc.on, "envoi refusé : un seul essai, l'alerte existante suffit, le PC réveillé pour rien est rééteint", n.dernier())
    n = nuit()
    n.hub.modes.agir({"mode": "vacances", "retour": "2026-12-28"})
    n.jusqua(4)
    a = n.s.pc.paquets, n.dernier()["texte"]
    n = nuit(vacances=True)
    n.hub.modes.agir({"mode": "vacances", "retour": "2026-12-28"})
    n.jusqua(4)
    verifier("N7", a == (0, "Pas faite : mode Vacances.") and n.s.pc.paquets == 3, "Vacances : aucun réveil, sauf si la case le dit", a)
    n = nuit(heure(2026, 12, 23, 1))
    n.s.t, n.s.m = heure(2026, 12, 23, 3, 40), n.s.m + 9600
    n = nouveau(s=n.s)
    tour(n, 60, 30)
    verifier("N8", n.s.pc.paquets == 0, "tour revenue 40 minutes après l'heure : perdu")
    n = nuit()
    agir(n, "suspendre", actif=True)
    n.jusqua(4)
    verifier("N9", n.s.pc.paquets == 0, "tout suspendre vaut aussi pour la sauvegarde nocturne")

    # ================================================================================================ X. réveil et extinction programmés
    def prog(q, h_, t, **k):
        n = nouveau(t)
        n.s.files[RO.HORLOGE_SURE] = ""
        n.s.files[n.hub.wol.CLE] = "clé"
        n.hub.pc_auto.agir({"action": "regler", q: dict({"actif": True, "heure": h_, "jours": ["mer"]}, **k)})
        return n
    n = prog("reveil", "07:30", heure(2026, 12, 23, 7, 20))
    tour(n, 60, 12)
    a = n.s.pc.paquets
    tour(n, 600, 6 * 24 * 6)
    verifier("X1", a == 3 and n.s.pc.paquets == 3 and n.hub.pc_auto.status()["reveil"]["dernier"]["ok"], "réveil à l'heure dite, les jours choisis", (a, n.s.pc.paquets))
    res = {}
    for nom, prgs in (("libre", LIBRE), ("session", LIBRE + ["explorer.exe"])):
        n = prog("extinction", "23:30", heure(2026, 12, 23, 23, 20))
        n.s.pc.on, n.s.pc.programmes = True, prgs
        tour(n, 60, 14)
        res[nom] = (n.s.pc.on, len(eteint(n)), n.hub.pc_auto.status()["extinction"]["dernier"]["texte"])
    verifier("X2", res["libre"][:2] == (False, 1) and res["session"][:2] == (True, 0) and "session Windows" in res["session"][2] and not [a for a in n.alertes if a["type"] == "sauvegarde"], "extinction seulement si le PC est libre deux fois de suite ; sinon la page dit pourquoi", res)
    n = prog("extinction", "23:30", heure(2026, 12, 23, 23, 20))
    n.s.pc.on, n.hub.sauvegarde.en_cours = True, True
    tour(n, 60, 14)
    verifier("X3", n.s.pc.on and not eteint(n), "jamais pendant une sauvegarde")
    n = nouveau()
    n.s.pc.on, n.s.files[n.hub.wol.CLE], n.s.pc.programmes = True, "clé", LIBRE + ["explorer.exe"]
    n.hub.wol.eteindre("pc")
    verifier("X4", not n.s.pc.on, "l'extinction à la main n'a pas changé")
    n = nouveau()
    n.s.pc.on, n.s.files[n.hub.wol.CLE] = True, "clé"
    n.hub.wol.occupation("pc")
    n.hub.wol.occupation("x; y")
    verifier("X5", n.s.pc.ssh == ['cmd /c "tasklist /NH /FO CSV && echo YDZ-FIN"', 'cmd /c "netstat -n -p TCP && echo YDZ-FIN"', 'cmd /c "netstat -n -p TCPv6 && echo YDZ-FIN"'], "trois commandes fixes pour savoir s'il est libre", n.s.pc.ssh)

    # ================================================================================================ F. archive des photos
    n = nuit(photos=3)
    s, ph = n.s, n.hub.archive_photos
    clair = []
    s.pc.pendant = lambda c_: clair.extend(f_ for f_ in os.listdir(s.dossier + "/tmp") if not f_.endswith(".enc") and not f_.startswith("smb-auth"))
    n.jusqua(4)
    f = sorted(os.listdir(s.pc.dossier))
    puts = [c_ for c_ in s.pc.smb if c_.startswith("put")]
    phrase = n.hub.sauvegarde.reglages()["phrase"]
    arc = [x for x in f if "photos" in x]
    ok = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-in", os.path.join(s.pc.dossier, arc[0]), "-out", s.dossier + "/p.tar", "-pass", "env:P"],
                        env=dict(os.environ, P=phrase)).returncode if arc else 1
    noms = tarfile.open(s.dossier + "/p.tar").getnames() if ok == 0 else []
    verifier("F1", len(f) == 2 and "photos" in puts[1] and "photos" not in puts[0] and ok == 0 and len(noms) == 4 and "photos/albums.json" in noms and not s.pc.on, "photos à part, APRÈS la configuration, même chiffrement ; le PC attend la fin pour s'éteindre", (f, puts, noms, n.dernier(), ph.etat()))
    verifier("F2", not clair and not [x for x in os.listdir(s.dossier + "/tmp")] and not any(phrase in " ".join(c_) for c_ in s.commandes), "aucun fichier en clair, rien ne reste sur la tour, la phrase jamais dans une commande", (clair, os.listdir(s.dossier + "/tmp")))
    s.pc.pendant = None

    def encore(n):
        n.s.t += 86400
        n.s.m += 86400
        n.s.pc.on = True
        n.hub.sauvegarde.lancer(manuel=False)
        tour(n, 2, 3)
    ecr = s.ecrits.count("/var/lib/ydz/etat.json")
    encore(n)
    c1 = len([x for x in os.listdir(s.pc.dossier) if "photos" in x])
    photo(n, 9)
    encore(n)
    c2 = len([x for x in os.listdir(s.pc.dossier) if "photos" in x])
    photo(n, 10)
    encore(n)
    c3 = len([x for x in os.listdir(s.pc.dossier) if "photos" in x])
    n.hub.photos._reglages = lambda: ("ce-mois", "cadre", False)
    encore(n)
    verifier("F3", (c1, c2, c3) == (1, 2, 2) and sum("put" in c_ and "photos" in c_ for c_ in s.pc.smb) == 3 and len([x for x in os.listdir(s.pc.dossier) if "photos" not in x]) == 5, "seulement si les photos ont changé ; son propre « garder 2 », sans toucher aux sauvegardes", (c1, c2, c3))
    res = {}
    for nom in ("refus", "place", "du illisible", "openssl"):
        n = nuit(photos=2)
        pc = n.s.pc
        pc.on = True
        if nom == "refus":
            pc.refuse = "put .*photos"
        elif nom == "place":
            pc.libre = 10 ** 9
        elif nom == "du illisible":
            pc.refuse = "^du$"
        else:
            vrai = n.s.processus
            n.s.processus = lambda argv, vrai=vrai, **k: subprocess.Popen(["false"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) if argv[0] == "openssl" and k.get("entree") else vrai(argv, **k)
        n.jusqua(5)
        d = n.hub.sauvegarde
        fs = os.listdir(pc.dossier)
        pub = d.status()
        res[nom] = (d.derniere()["ok"], d.derniere()["verifiee"], pub["degrade"], [x for x in fs if "photos" in x], len(fs), bool(n.hub.archive_photos.status()["erreur"]), sum("put" in c_ and "photos" in c_ for c_ in pc.smb) <= 1,
                    [a["niveau"] for a in n.alertes if a["type"] == "sauvegarde"], n.dernier()["ok"], os.listdir(n.s.dossier + "/tmp"))
    verifier("F4", all(v == (True, "oui", None, [], 1, True, True, ["info"], True, []) for v in res.values()), "l'archive des photos échoue : la sauvegarde de la configuration est intacte, une information, aucun nouvel essai en boucle", res)
    n = nuit(photos=2)
    n.s.pc.refuse = r"^put .*tar\.gz"
    n.jusqua(5)
    verifier("F5", not [c_ for c_ in n.s.pc.smb if "photos" in c_], "configuration non envoyée : les photos ne partent pas", n.s.pc.smb)
    n = nuit(photos=2)
    n.hub.sauvegarde.en_cours = True
    a = err(n.hub.archive_photos.lancer)
    n.hub.sauvegarde.en_cours = False
    n.hub.archive_photos.lancer()
    b = n.hub.archive_photos.status()["erreur"]["texte"]
    verifier("F6", a == "sauvegarde_en_cours" and b == "Le PC est éteint.", "à la main : la configuration passe d'abord ; un PC éteint est dit", (a, b))
    st = json.dumps(n.hub.pc_auto.status(), ensure_ascii=False)
    verifier("F7", n.hub.sauvegarde.reglages()["phrase"] not in st and "openssl enc -d" in st and "C:\\\\YDZ-Sauvegardes" in st, "la page dit où et comment ouvrir, jamais la phrase")


    # ================================================================================================ C. constats de l'audit indépendant (A71)
    PCW, STOP = {"type": "pc", "cible": "pc"}, {"type": "app", "app": "pihole", "sens": "arreter"}
    ABSENT = {"type": "mode", "mode": "absent", "duree": None}
    DEPART, ARRIVEE = {"type": "telephone", "sens": "depart"}, {"type": "telephone", "sens": "arrivee"}

    def etat_app(n, a="pihole"):
        return n.s.containers["ydz-%s-%s-1" % (a, a)]["state"]

    def discord(n):
        n.hub.notifs.regler({"discord": "https://discord.com/api/webhooks/123456/" + "a" * 60})

    # ---- A71-18 : le mode Absent est rendu au retour, quelle que soit l'étape du départ qui l'a posé
    res = {}
    for nom, k in (("les deux", {}), ("et une routine à l'heure", {}), ("automatisation seule", {"absent_auto": False}), ("redémarrage", {}), ("nuit avant", {"absent_auto": False}), ("nuit finie", {"absent_auto": False}),
                   ("à la main", {}), ("absent à la main avant", {})):
        n = suivi(**k)
        je = routine(n, "Je pars", RO.MODELES[1]["actions"])
        auto(n, DEPART, {"routine": je}, "Quand je pars")
        if nom.startswith("nuit"):
            mode(n, "nuit", "3h" if nom == "nuit avant" else "1h")
        if nom == "absent à la main avant":
            mode(n, "absent")
        balayer(n, (BOX,), tours=5)
        m1 = n.hub.modes.actif()
        if nom == "et une routine à l'heure":                # par-dessus l'Absent du départ
            n.s.files[RO.HORLOGE_SURE] = ""
            for k, d_ in ((60, "3h"), (120, None)):
                routine(n, "H%d" % k, [{"type": "mode", "mode": "absent", "duree": d_}], horaire={"actif": True, "heure": time.strftime("%H:%M", time.localtime(n.s.t + 60 + k)), "jours": JOURS})
            tour(n, 30, 9)
        if nom == "redémarrage":
            n = nouveau(s=n.s)
        if nom == "à la main":
            mode(n, "absent")
        balayer(n, (BOX,), tours=12 if nom == "nuit finie" else 1)
        balayer(n, (BOX, TEL))
        tour(n, 60, 3)
        res[nom] = (m1, n.hub.modes.actif())
    verifier("C1", res == {"les deux": ("absent", "normal"), "et une routine à l'heure": ("absent", "normal"), "automatisation seule": ("absent", "normal"), "redémarrage": ("absent", "normal"), "nuit avant": ("absent", "nuit"), "nuit finie": ("absent", "normal"),
                           "à la main": ("absent", "absent"), "absent à la main avant": ("absent", "normal")}, "retour du téléphone : le mode d'avant le départ, sauf Absent choisi à la main pendant l'absence", res)
    n = suivi(absent_auto=False)
    je = routine(n, "Plus tard", [{"type": "attendre", "minutes": 30}, ABSENT])
    auto(n, DEPART, {"routine": je}, "Quand je pars")
    balayer(n, (BOX,), tours=4)
    balayer(n, (BOX, TEL))
    tour(n, 60, 40)
    verifier("C2", n.hub.modes.actif() == "normal" and "déjà revenu" in dits(n)[-1], "routine de départ encore en attente au retour : elle ne pose plus Absent", (n.hub.modes.actif(), dits(n)))

    # ---- A71-01 : seulement ce que la sauvegarde a réveillé elle-même, et que personne n'attend
    res = {}
    for nom in ("réveil programmé", "bouton avant", "routine avant", "routine pendant", "machine ajoutée", "témoin"):
        n = nuit()
        if nom == "réveil programmé":
            n.hub.pc_auto.agir({"action": "regler", "reveil": {"actif": True, "heure": "03:00", "jours": JOURS}})
        i = routine(n, "PC", [PCW])
        if nom == "machine ajoutée":
            n.hub.wol.add("Le même", n.hub.wol.targets()[0]["mac"].replace(":", "-"), "192.168.1.255")
        tour(n, 20, 3 * 119 + 2)                             # 02:59:40
        if nom == "bouton avant":
            n.hub.wol.wake("pc")
        elif nom == "routine avant":
            agir(n, "lancer", id=i)
        elif nom == "machine ajoutée":
            n.hub.wol.wake("m1")
        elif nom == "routine pendant":
            n.s.pc.pendant = lambda c_, n=n, i=i: agir(n, "lancer", id=i) if c_.startswith("put") else None
        n.jusqua(4, 10)
        res[nom] = (len(eteint(n)), n.s.pc.on, n.dernier()["texte"])
    verifier("C3", all(v[:2] == (0, True) and "l'a demandé allumé" in v[2] for k, v in res.items() if k != "témoin") and res["témoin"][:2] == (1, False),
             "un allumage demandé juste avant ou pendant la sauvegarde : le PC reste allumé", res)

    # ---- A71-02 : le réveil et l'extinction de la sauvegarde ne sont pas des événements
    res = {}
    for nom in ("nuit", "voulu", "réveil programmé"):
        n = nuit() if nom != "réveil programmé" else nouveau(heure(2026, 12, 23, 2, 50))
        n.s.files[RO.HORLOGE_SURE] = ""
        if nom == "réveil programmé":
            n.hub.pc_auto.agir({"action": "regler", "reveil": {"actif": True, "heure": "03:00", "jours": JOURS}})
        auto(n, {"type": "pc", "sens": "allume"}, {"action": MUS}, "Allumé")
        auto(n, {"type": "pc", "sens": "eteint"}, {"action": MSG}, "Éteint")

        def pendant(n=n):
            on = n.s.pc.allume()
            if n.hub.maison.pc["en_ligne"] != on:
                n.hub.maison.pc = {"nom": "PC", "en_ligne": on, "depuis": int(n.s.t)}
            n.r.tick()
            n.a.tick()
        n.s.pendant_sommeil = pendant
        if nom == "voulu":
            n.s.pc.pendant = lambda c_, n=n: n.hub.wol.wake("pc") if c_.startswith("put") else None
        tour(n, 10, 13 * 60 + 30)                            # jusqu'après 03:10
        n.s.pendant_sommeil = None
        l = [x["nom"] for x in n.r.journal]
        if nom == "nuit":                                    # et le lendemain matin, un vrai allumage compte
            n.s.pc.on = True
            tour(n, 10, 3)
            l += [x["nom"] for x in n.r.journal]
        res[nom] = l
    verifier("C4", res["nuit"] == ["Allumé"] and "Éteint" not in res["voulu"] and res["réveil programmé"] == ["Allumé"], "PC allumé puis éteint par la sauvegarde de la nuit : aucune automatisation ; un vrai allumage, si", res)

    # ---- A71-03 : pas deux sauvegardes en moins de 12 heures
    def avec_horaire(n, jusqu_a, pas=60):
        while n.s.t < jusqu_a:
            tour(n, pas)
            n.hub.sauvegarde.planifier()
    n = nuit(heure(2026, 12, 22, 19, 50))
    n.hub.sauvegarde.regler({"actif": True, "mode": "heure", "heure": "20:00"})
    n.s.pc.on = True
    avec_horaire(n, heure(2026, 12, 22, 21))
    n.s.pc.on = False
    avec_horaire(n, heure(2026, 12, 23, 4))
    a = len(os.listdir(n.s.pc.dossier)), n.s.pc.paquets, n.dernier()["texte"]
    n = nuit()
    n.hub.sauvegarde.regler({"actif": True, "mode": "heure", "heure": "08:00"})
    avec_horaire(n, heure(2026, 12, 23, 4))
    n.s.pc.on = True
    avec_horaire(n, heure(2026, 12, 23, 10))
    b = len(os.listdir(n.s.pc.dossier)), [x["texte"] for x in n.hub.activite.liste(50)["entrees"] if "sautée" in x["texte"]] if isinstance(n.hub.activite.liste(50), dict) else [x["texte"] for x in n.hub.activite.liste(50) if "sautée" in x["texte"]]
    n.hub.pc_auto.agir({"action": "regler", "sauvegarde": {"actif": False}})
    c = n.hub.pc_auto.deja_faite()
    verifier("C5", a[:2] == (1, 0) and "moins de 12 heures" in a[2] and b[0] == 1 and len(b[1]) == 1 and c is None, "une sauvegarde réussie depuis moins de 12 heures suffit : l'autre saute son tour, et le dit ; sans la case, rien ne change", (a, b, c))

    # ---- A71-19 : après un échec aussi, le PC est rendu ; une alerte par nuit ; « pas éteint » n'est pas « pas sauvegardé »
    n = nuit()
    n.s.pc.refuse = "^put"
    l = []
    for j in (23, 24, 25):
        while n.s.t < heure(2026, 12, j, 5):
            tour(n, 60)
        l.append((n.s.pc.on, len([a_ for a_ in n.alertes if a_["type"] == "sauvegarde"]), n.dernier()["ok"]))
    n = nuit()
    vrai = n.s.pc.commande_ssh
    n.s.pc.commande_ssh = lambda argv: Res(255, "", "Permission denied (publickey).") if argv[-1].startswith("shutdown") else vrai(argv)
    n.jusqua(4)
    d = n.dernier()
    verifier("C6", l == [(False, 1, False), (False, 2, False), (False, 3, False)] and d["ok"] and d["texte"] == "Sauvegarde faite. Le PC n'a pas accepté de s'éteindre." and not [a_ for a_ in n.alertes if a_["type"] == "sauvegarde"],
             "sauvegarde ratée : PC rééteint, une alerte par nuit ; extinction refusée : la sauvegarde reste réussie", (l, d))
    n = nuit(photos=1)
    n.hub.archive_photos.tick = lambda: None
    n.hub.archive_photos.a_faire = lambda: True              # quelque chose n'en finit pas
    n.jusqua(9)
    verifier("C7", not eteint(n) and "encore en cours" in n.dernier()["texte"], "quelque chose encore en cours : pas d'extinction", n.dernier())

    # ---- A71-04, 05, 06 : seul un « libre » entier et compris
    n = nouveau()
    n.s.pc.on, n.s.files[n.hub.wol.CLE] = True, "clé"
    w, pc = n.hub.wol, n.s.pc

    def ligne(p, i=1):
        return '"%s","%d","Services","0","1 234 K"\r\n' % (p, i)
    bon = "".join(ligne(p, i) for i, p in enumerate(LIBRE))
    TETE = "\r\nConnexions actives\r\n\r\n  Proto  Adresse locale         Adresse distante       État\r\n"
    NOUS = "  TCP    %s:22       %s:50022     ESTABLISHED\r\n" % (IP_PC, n.s.primary_ip())

    FIN = "YDZ-FIN\r\n"

    def demander(t_=bon, c_=TETE + NOUS, rc=0, rcn=0):
        vrai = n.s.run_borne
        n.s.run_borne = lambda argv, timeout=20, maxi=1: Res(rc, t_ + FIN) if "tasklist" in argv[-1] else Res(0, TETE + FIN) if "TCPv6" in argv[-1] else Res(rcn, c_ + (FIN if c_.endswith("\n") else ""))
        try:
            return w.occupation("pc")[0]
        finally:
            n.s.run_borne = vrai
    prog_ = {"coupée avant la fin": bon.rsplit('"tasklist.exe"', 1)[0], "coupée au milieu": bon[:-9], "guillemet en trop": bon + '""explorer.exe"","1","Console","1","9 K"\r\n', "espace en tête": bon + ' "explorer.exe","1","Console","1","9 K"\r\n',
             "UTF-16": bon + "".join(x + "\x00" for x in ligne("explorer.exe")), "courte": "".join(ligne(p) for p in LIBRE[-7:]), "vide": "", "erreur": "Accès refusé.\r\n"}
    r1 = {k: demander(v) for k, v in prog_.items()}
    r1["code 1"] = demander(rc=1)
    verifier("C8", demander() == "libre" and set(r1.values()) == {"inconnu"} and demander(bon + ligne("Explorer.EXE")) == "occupe", "liste des programmes coupée, courte, illisible ou en erreur : « inconnu », jamais « libre »", r1)

    def cx(port=445, la="192.168.1.50", etat="ESTABLISHED", ici=IP_PC):
        return "  TCP    %s:%d       %s:50999     %s\r\n" % (ici, port, la, etat)
    r2 = {p: demander(c_=TETE + NOUS + cx(p)) for p in (22, 445, 3389)}
    r3 = {"vide": demander(c_=""), "sans nous": demander(c_=TETE + cx(8080)), "coupée": demander(c_=(TETE + NOUS + cx())[:-6]), "code 1": demander(rcn=1), "état inconnu": demander(c_=TETE + NOUS + cx(etat="HERGESTELLT")),
          "ligne de travers": demander(c_=TETE + NOUS + "  TCP 192.168.1.35:445 ESTABLISHED\r\n"), "autre écriture": demander(c_=TETE + NOUS + "  tcp 192.168.1.35:445 192.168.1.50:5 ESTABLISHED\r\n")}
    r4 = [demander(c_=TETE + NOUS + x) for x in (cx(8080), cx(etat="TIME_WAIT"), cx(la="127.0.0.1", ici="127.0.0.1"), cx(la=n.s.primary_ip()))]
    verifier("C9", set(r2.values()) == {"occupe"} and set(r3.values()) == {"inconnu"} and r4 == ["libre"] * 4, "un autre appareil sur le partage, SSH ou le bureau à distance : occupé ; réponse douteuse : « inconnu »", (r2, r3, r4))
    from ydz.sysapi import System
    reel = System.__new__(System)
    t0 = time.time()
    g = reel.run_borne(["sh", "-c", "yes"], timeout=20), reel.run_borne(["sh", "-c", "echo a; exec sleep 30"], timeout=1), reel.run_borne(["sh", "-c", "echo oui; echo non >&2; exit 3"]), reel.run_borne(["/nexiste/pas"])
    verifier("C10", [x.rc for x in g] == [125, 124, 3, 127] and g[2].out == "oui\n" and g[2].err == "non\n" and time.time() - t0 < 10, "réponse d'une autre machine : 256 Ko au plus en mémoire, puis coupée", ([x.rc for x in g], time.time() - t0))
    n = nuit()
    n.s.pc.connexions = [(445, "192.168.1.50", "ESTABLISHED")]
    n.jusqua(4)
    verifier("C11", not eteint(n) and "un autre appareil s'en sert" in n.dernier()["texte"], "copie de fichiers en cours depuis un autre appareil : le PC reste allumé", n.dernier())

    # ---- A71-07 : seulement ce que l'action peut avoir causé ; faute 7 : le réveil d'un PC est bien rattaché
    n = nouveau()
    h = n.hub
    auto(n, {"type": "heure", "heure": "12:10", "jours": JOURS}, {"action": STOP}, "A")
    auto(n, {"type": "alerte", "alerte": "disque"}, {"action": MUS}, "B", delai_min=1)
    auto(n, {"type": "alerte", "alerte": "app"}, {"action": MUS}, "C", delai_min=1)
    tour(n, 30, 24)
    ch = {t: n.a._suite(t) for t in ("disque", "temperature", "app", "jeux_serveur", "minecraft", "pc")}
    auto(n, {"type": "alerte", "alerte": "meteo"}, {"action": PCW}, "PC", delai_min=1, tiers=True)
    x = auto(n, {"type": "pc", "sens": "allume"}, {"action": PCW}, "Encore", delai_min=1, tiers=True)
    h.alerte("meteo", "info", "x")
    tour(n, 30, 4)
    h.alerte("meteo", "info", "y")
    verifier("C12", ch["app"] and ch["jeux_serveur"] and not any(ch[k] for k in ("disque", "temperature", "minecraft", "pc")) and n.a._suite("pc") and not n.a._suite("meteo") and n.r.etat()["departs"].get(x),
             "cause probable : une action sur une app ne marque que les alertes d'apps, un réveil que l'état du PC", (ch, n.a._suites))

    # ---- A71-08 : rallumer le PC qui s'éteint, en deux temps
    n = nouveau()
    c = auto(n, {"type": "pc", "sens": "eteint"}, {"action": {"type": "mode", "mode": "cinema", "duree": None}}, "un")
    e1 = err(auto, n, {"type": "mode", "mode": "cinema"}, {"action": PCW}, "deux")
    i = routine(n, "R", [MSG])
    auto(n, {"type": "mode", "mode": "cinema"}, {"routine": i}, "trois", delai_min=1)
    agir(n, "routine", id=i, actions=[PCW])                  # la routine change après coup : coupé au moment d'agir
    n.s.pc.on = True
    tour(n, 60, 3)
    n.s.pc.on = False
    tour(n, 60, 6)
    p_ = n.r.etat()["pauses"]
    n2 = nouveau()
    auto(n2, {"type": "mode", "mode": "normal"}, {"action": PCW}, "un")
    e2 = err(auto, n2, {"type": "pc", "sens": "eteint"}, {"action": {"type": "mode", "mode": "nuit", "duree": "1h"}}, "deux")
    verifier("C13", (e1, e2) == ("boucle", "boucle") and n.s.pc.paquets == 0 and [v["raison"] for v in p_.values()] == ["boucle"], "« PC éteint → mode → réveiller le PC » : refusé à l'enregistrement, coupé au moment d'agir", (e1, e2, p_, dits(n)))

    # ---- A71-09 : budgets gardés après un redémarrage ; l'heure et le soleil ont leur propre réserve ; fautes 4, 5, 6
    n = nouveau()
    n.s.files[RO.HORLOGE_SURE] = ""
    ids = [auto(n, {"type": "alerte", "alerte": "disque"}, {"action": MUS}, "D%d" % k, delai_min=1) for k in range(4)]
    tour(n, 61)
    for k in range(40):
        n.hub.alerte("disque", "warn", "n%d" % k)
        tour(n, 720)
    par = {k: len(v) for k, v in n.a.departs.items()}
    total = [x for x in dits(n) if "toutes ensemble" in x]
    demain = time.strftime("%H:%M", time.localtime(n.s.t + 600))
    auto(n, {"type": "heure", "heure": demain, "jours": JOURS}, {"action": MSG}, "Heure")
    tour(n, 60, 12)
    fixe = "Heure" in [x["nom"] for x in n.r.journal if x["texte"] == "Terminée."]
    n = nouveau(s=n.s)
    n.s.files[RO.HORLOGE_SURE] = ""
    tour(n, 61)
    n.r.journal = []
    for k in range(5):
        n.hub.alerte("disque", "warn", "r%d" % k)
        tour(n, 120)
    encore = [x for x in dits(n) if x == "Terminée."]
    verifier("C14", sum(par.values()) == 60 and total and fixe and not encore, "60 départs par jour en tout, même après un redémarrage ; une heure fixe part quand même", (par, total[:1], fixe, encore))
    n = nouveau()
    i = auto(n, {"type": "alerte", "alerte": "disque"}, {"action": MUS}, "D", delai_min=15)
    tour(n, 61)
    for k in range(100):
        n.hub.alerte("disque", "warn", "n%d" % k)
        tour(n, 300)
    l = n.a.departs[i]
    verifier("C15", len(l) == 24 and min(b_ - a_ for a_, b_ in zip(l, l[1:])) >= 900, "24 par jour au plus pour une automatisation, jamais plus vite que son délai", (len(l), min(b_ - a_ for a_, b_ in zip(l, l[1:]))))

    # ---- A71-10 : interrompue par un redémarrage
    n = nouveau()
    i = routine(n, "Bonne nuit", RO.MODELES[0]["actions"])
    agir(n, "lancer", id=i)
    tour(n, 60, 3)
    n = nouveau(s=n.s)
    tour(n, 60, 2)
    l = [(x["nom"], x["par"], x["ok"], x["texte"]) for x in n.r.journal]
    n = nouveau(s=n.s)
    tour(n, 60, 2)
    verifier("C16", len(l) == 1 and l[0][:3] == ("Bonne nuit", "à la main", False) and "Interrompue par un redémarrage" in l[0][3] and len(n.r.journal) == 1 and not n.r.etat()["encours"], "routine coupée par un redémarrage : dite au journal, une fois", l)

    # ---- A71-12 : aucune allée ni venue datée hors de l'historique
    def bouge(n, fois=2):
        auto(n, DEPART, {"action": {"type": "musique", "commande": "pause"}}, "Je pars")
        auto(n, ARRIVEE, {"action": MUS}, "Je rentre")
        auto(n, {"type": "mode", "mode": "absent"}, {"action": {"type": "musique", "commande": "volume", "valeur": 9}}, "Absent")
        for _ in range(fois):
            tour(n, 600)
            balayer(n, (BOX,), tours=4)
            balayer(n, (BOX, TEL))
        n.r.sauver(force=True)

    def traces(n):
        return ([x["nom"] for x in n.r.journal], json.loads(n.s.files.get(RO.FICHIER_JOURNAL) or "[]"), PR.FICHIER in n.s.files, n.state.get("presence_etat"), n.r.etat()["departs"], n.state.get("presence_mode"))
    n = suivi(historique=False)
    bouge(n)
    a = traces(n)
    n = suivi()
    bouge(n)
    b1 = traces(n)
    n.p.agir({"action": "effacer"})
    b2 = traces(n)
    balayer(n, (BOX, TEL))
    n = suivi()
    bouge(n)
    n.p.agir({"action": "regler", "historique": False})
    c = traces(n)
    vides = ([], [], False)
    verifier("C17", a == vides + ({"present": True, "depuis": 0}, {}, None) and len(b1[0]) == 6 and b1[2] and json.dumps(b1[3]) == '{"present": true, "depuis": 0}' and b2 == vides + (None, {}, None) and c == vides + (None, {}, None),
             "historique éteint, effacé ou éteint après coup : ni ligne au journal des routines, ni date dans l'état", (a, b1, b2, c))
    n = suivi()
    bouge(n)
    n.s.t += 31 * 86400
    n.s.m += 31 * 86400
    tour(n)
    a = [x["nom"] for x in n.r.journal]
    n = suivi()
    balayer(n, (BOX,), tours=5)
    n.p.agir({"action": "effacer"})
    m1, e1 = n.hub.modes.actif(), n.state.get("presence_etat")
    balayer(n, (BOX, TEL))
    verifier("C18", a == [] and (m1, e1) == ("absent", {"present": False, "depuis": 0}) and n.hub.modes.actif() == "normal", "30 jours au plus ; effacé pendant l'absence, le retour rend quand même le mode", (a, m1, e1, n.hub.modes.actif()))
    verifier("C19", SA.exclu("/var/lib/ydz/.presence.json.k3j2h1.ydz-tmp") and not SA.exclu("/var/lib/ydz/etat.json"), "un reste d'écriture interrompue ne part pas dans la sauvegarde")
    n = suivi(historique=False)
    n.s.docker_rate = True
    auto(n, DEPART, {"action": {"type": "app", "app": "jellyfin", "sens": "demarrer"}}, "Rate", tiers=True, delai_min=1)
    for _ in range(3):
        balayer(n, (BOX,), tours=4)
        balayer(n, (BOX, TEL))
    p_ = list(n.r.etat()["pauses"].values())
    verifier("C20", p_ == [{"raison": "echecs", "t": 0}] and not n.r.journal, "historique éteint : une automatisation en pause l'est sans date", (p_, dits(n)))
    n = suivi(minutes=10)
    balayer(n, (BOX,), sec=660, tours=2)
    a = n.p.etat()["present"]
    balayer(n, (BOX,), sec=660)
    n2 = suivi(historique=False)
    balayer(n2, (BOX,), tours=5)
    balayer(n2, (BOX, TEL))
    verifier("C21", a and not n.p.etat()["present"] and PR.FICHIER not in n2.s.files, "départ : trois balayages au moins ; historique éteint : l'arrivée n'est pas écrite non plus", a)

    # ---- A71-14 : photos illisibles
    n = nuit(photos=5)
    n.s.pc.on = True
    n.jusqua(4)
    for k in range(2):                                       # deux archives complètes sur le PC, « garder 2 »
        n.s.t, n.s.m = n.s.t + 86400, n.s.m + 86400
        photo(n, 20 + k)
        n.s.pc.on = True
        n.hub.sauvegarde.lancer(manuel=False)
        tour(n, 2, 3)
    a = len([x for x in os.listdir(n.s.pc.dossier) if "photos" in x])
    abimees = sorted(n.hub.photos.index)[:3]
    vrai = n.hub.photos._lire_fichier

    def lire_fichier(fd, nom, **k):
        if nom.split(".")[0] in abimees:
            raise OSError(5, "Erreur d'entrée/sortie")
        return vrai(fd, nom, **k)
    n.hub.photos._lire_fichier = lire_fichier
    n.s.t, n.s.m = n.s.t + 86400, n.s.m + 86400
    photo(n, 30)
    n.alertes.clear()
    n.hub.sauvegarde.lancer(manuel=False)
    tour(n, 2, 3)
    d = n.hub.archive_photos.status()["derniere"]
    arc = [x for x in sorted(os.listdir(n.s.pc.dossier)) if "photos" in x]
    subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-in", os.path.join(n.s.pc.dossier, d["fichier"]), "-out", n.s.dossier + "/q.tar", "-pass", "env:P"],
                   env=dict(os.environ, P=n.hub.sauvegarde.reglages()["phrase"]))
    tailles = [m.size for m in tarfile.open(n.s.dossier + "/q.tar").getmembers()]
    verifier("C22", a == 2 and len(arc) == 3 and (d["nombre"], d["illisibles"], len(d["noms"])) == (5, 3, 3) and len(tailles) == 6 and min(tailles) > 0 and any("sauf 3 photos illisibles" in x["texte"] for x in n.alertes),
             "photos illisibles : comptées, nommées, dites ; jamais archivées vides ; aucune archive plus complète retirée ce jour-là", (a, arc, d, tailles, [x["texte"] for x in n.alertes]))
    n = nuit()
    for k in range(2):
        photo(n, k)
    n.s.pc.on = True
    n.hub.sauvegarde.lancer(manuel=False)                    # une sauvegarde d'AVANT l'allumage de l'archive ne la fait pas partir
    tour(n, 60)
    n.hub.pc_auto.agir({"action": "regler", "photos": {"actif": True}})
    tour(n, 60, 30)
    a = [x for x in n.s.pc.smb if "photos" in x]
    vrai = n.s.pc.commande_smb
    n.s.pc.commande_smb = lambda argv: (lambda r_: Res(r_.rc, r_.out.replace(".tar.enc      A  ", ".tar.enc      A  1"), r_.err))(vrai(argv))
    n.s.t, n.s.m = n.s.t + 86400, n.s.m + 86400
    n.hub.sauvegarde.lancer(manuel=False)
    tour(n, 2, 3)
    e = n.hub.archive_photos.status()
    verifier("C23", not a and "bonne taille" in (e["erreur"] or {}).get("texte", "") and e["derniere"] is None, "pas d'archive avant une sauvegarde de la configuration ; une taille fausse sur le PC est un échec", (a, e["erreur"]))

    # ---- A71-15 : ce qu'un déclencheur permet dépend de qui peut le provoquer
    n = nouveau()
    s, h = n.s, n.hub
    port = port_libre()
    srv = serve(n, port, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    B = "http://127.0.0.1:%d" % port
    ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
    http2 = lambda *a_, **k_: http(*a_, **k_)                # noqa: E731 : `http` lit B, n et h au moment de l'appel
    http2("POST", "/api/auth/pin", {"pin": PIN}, ECRAN)
    S = {"Authorization": "Bearer " + http2("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
    J = {"Authorization": "Bearer " + h.raccourcis.creer({"nom": "modes", "permissions": ["mode"]})["jeton"]}
    J2 = {"Authorization": "Bearer " + h.raccourcis.creer({"nom": "deux", "permissions": ["mode", "musique"]})["jeton"]}
    i = routine(n, "Film", [MUS, STOP, {"type": "notification", "texte": "Bon film"}])
    auto(n, {"type": "mode", "mode": "cinema"}, {"routine": i}, "Cinéma", delai_min=1)
    tour(n, 61)
    res = {}
    for nom, en, route_, corps in (("jeton mode", J, "/api/raccourci/mode", {"mode": "cinema"}), ("jeton mode et musique", J2, "/api/raccourci/mode", {"mode": "cinema"}),
                                   ("écran sans code", ECRAN, "/api/mode", {"mode": "cinema"}), ("session", S, "/api/mode", {"mode": "cinema"})):
        mode(n, "normal")
        s.containers["ydz-pihole-pihole-1"]["state"] = "running"
        h.musique.agir({"action": "regler", "allumee": False})
        tour(n, 120, 2)
        if en is S:                                          # la session s'est verrouillée pendant ces minutes sans rien faire
            en = {"Authorization": "Bearer " + http2("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
        c_ = http2("POST", route_, corps, en)[0]
        tour(n, 2, 3)
        res[nom] = (c_, h.musique.reglages()["allumee"], etat_app(n), dits(n)[-1])
    verifier("C24", res["jeton mode"][:3] == (200, False, "running") and res["jeton mode et musique"][:3] == (200, True, "running") and res["écran sans code"][:3] == (200, True, "exited") and res["session"][:3] == (200, True, "exited")
             and "démarrer ou arrêter une app (pas permis" in res["jeton mode"][3] and "musique" in res["jeton mode"][3], "un mode posé par un jeton ne fait faire que ce que ce jeton peut faire ; le journal dit ce qui est sauté", res)
    mode(n, "normal")
    tour(n, 2, 2)
    n.state.set("routines", None)
    auto(n, {"type": "mode", "mode": "normal"}, {"action": STOP}, "Fin", delai_min=1)
    s.containers["ydz-pihole-pihole-1"]["state"] = "running"
    tour(n, 120)
    http2("POST", "/api/raccourci/mode", {"mode": "cinema", "duree": "1h"}, J)
    n = nouveau(s=s)
    tour(n, 60, 70)
    verifier("C25", n.hub.modes.actif() == "normal" and etat_app(n) == "running" and "pas permis" in dits(n)[-1], "la fin du mode posé par un jeton garde son origine, même après un redémarrage", (n.hub.modes.actif(), etat_app(n), dits(n)))
    n.state.set("mode", {"id": "nuit", "debut": 1, "fin": None, "avant": {}, "pose": {}, "par": ["x; y"]})
    verifier("C26", n.hub.modes.etat()["par"] == ("securite",) and not RO.permise(STOP, ("securite",), True) and not RO.permise(MUS, ("securite",), True) and RO.permise({"type": "notification"}, ("securite",)),
             "origine abîmée : la plus stricte")
    n = nouveau()
    h = n.hub
    refus = {}
    for d_ in (DEPART, {"type": "pc", "sens": "allume"}, {"type": "joueur"}, {"type": "temperature", "seuil": 70}, {"type": "alerte", "alerte": "disque"}):
        try:
            auto(n, d_, {"action": STOP})
        except ApiError as ex:
            refus[d_["type"]] = ex.code, ex.message
    auto(n, {"type": "joueur"}, {"action": MUS}, "douce")
    a = auto(n, {"type": "joueur"}, {"action": STOP}, "forte", tiers=True)
    agir(n, "auto", id=a, quoi={"action": MUS})
    b = n.a.liste()[-1]["tiers"], err(agir, n, "auto", id=a, quoi={"action": PCW})
    i = routine(n, "R", [MSG])
    auto(n, {"type": "alerte", "alerte": "disque"}, {"routine": i}, "par routine", delai_min=1)
    agir(n, "routine", id=i, actions=[STOP, MUS])
    tour(n, 61)
    h.alerte("disque", "warn", "x")
    tour(n)
    st = n.a.status()["autos"][-1]
    verifier("C27", set(refus) == set(AU.EXTERNES) and all(c_ == "tiers" and AU.QUI[t] in m_ and "sans ton code" in m_ for t, (c_, m_) in refus.items()) and b == (False, "tiers") and etat_app(n) == "running" and h.musique.reglages()["allumee"]
             and st["sautees"] == ["app"] and "sauf : démarrer ou arrêter une app" in dits(n)[-1], "déclencheur extérieur : une app ou un PC demandent une marque, avec un avertissement qui dit qui peut le provoquer", (refus, b, st, dits(n)))
    secu = {t: (err(auto, n, {"type": "alerte", "alerte": t}, {"action": x}, tiers=True) for x in (STOP, PCW, MUS, MSG, {"type": "mode", "mode": "nuit", "duree": None})) for t in AU.SECURITE}
    secu = {t: list(l) for t, l in secu.items()}
    i = routine(n, "S", [{"type": "notification", "texte": "Alerte"}])
    a = auto(n, {"type": "alerte", "alerte": "pin"}, {"routine": i}, "Code faux", delai_min=1)
    agir(n, "routine", id=i, actions=[{"type": "notification", "texte": "Alerte"}, PCW, MSG])
    k0 = len(h.ecran_vivant.file)
    h.alerte("pin", "warn", "x")
    tour(n)
    verifier("C28", all(l == ["securite"] * 5 for l in secu.values()) and n.s.pc.paquets == 0 and len(h.ecran_vivant.file) == k0 and any(x["type"] == "routine" and x.get("texte_envoi") == "Alerte" for x in n.alertes)
             and n.a.status()["autos"][-1]["sautees"] == ["message", "pc"], "alerte de sécurité (code, jeton, intégrité, appareil inconnu, clé) : une notification, jamais autre chose, même marquée", (secu, dits(n)))
    srv = getattr(srv, "serveur", srv)
    getattr(srv, "shutdown", lambda: None)()

    # ---- fautes 1, 2, 3 ; A71-16 ; A71-21
    n = nouveau()
    s, h = n.s, n.hub
    auto(n, {"type": "alerte", "alerte": "disque"}, {"action": {"type": "mode", "mode": "normal", "duree": None}}, "Sort", vacances=True, delai_min=1)
    tour(n, 61)
    h.modes.agir({"mode": "vacances", "retour": "2026-12-28"})
    h.alerte("disque", "warn", "x")
    tour(n)
    a = h.modes.actif(), dits(n)[-1]
    agir(n, "lancer", id=routine(n, "M", [MSG]))
    verifier("C29", a[0] == "vacances" and "se quitte à la main" in a[1] and h.ecran_vivant.file[-1]["reveiller"] is False, "aucune automatisation ne sort du mode Vacances ; un message ne réveille jamais l'écran", a)
    port = port_libre()
    srv = serve(n, port, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    B = "http://127.0.0.1:%d" % port
    ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
    http2("POST", "/api/auth/pin", {"pin": PIN}, ECRAN)
    s.docker_rate = True
    i = routine(n, "Rate", [{"type": "app", "app": "jellyfin", "sens": "demarrer"}], ecran=True)
    r_ = http2("POST", "/api/routines", {"action": "lancer", "id": i}, ECRAN)
    n.state.set("pc_auto_etat", {"extinction": {"fait": 1, "t": int(s.t), "ok": True, "texte": "Le PC reste allumé : une session Windows est ouverte."}})
    g = http2("GET", "/api/pc-auto", None, ECRAN)[1]
    verifier("C30", r_[0] == 409 and "jellyfin" not in json.dumps(r_[1]).lower() and "échoué" not in r_[1]["erreur"] and set(g) == {"sauvegarde", "reveil", "extinction", "reduit"} and all(set(g[q]) == {"actif", "heure", "jours"} for q in ("sauvegarde", "reveil", "extinction")),
             "écran sans code : ni le détail d'un échec, ni ce qu'on sait du PC", (r_, g))
    n.alertes.clear()
    c_ = [http2("POST", "/api/routines", {"action": "suspendre", "actif": True}, ECRAN)[0] for _ in range(3)]
    al = [x for x in n.alertes if x["type"] == "routine"]
    verifier("C31", c_ == [200] * 3 and len(al) == 1 and al[0]["niveau"] == "warn" and "depuis l'écran" in al[0]["texte"], "tout suspendre depuis l'écran : une notification, une seule", (c_, al))
    srv = getattr(srv, "serveur", srv)
    getattr(srv, "shutdown", lambda: None)()
    n = nouveau()
    s, h = n.s, n.hub
    i = routine(n, "N", [{"type": "notification", "texte": "Coucou"}])
    agir(n, "lancer", id=i)
    a = [dits(n)[-1]]
    discord(n)
    for _ in range(8):
        s.m, s.t = s.m + 20, s.t + 20
        agir(n, "lancer", id=i)
        a.append(dits(n)[-1])
    b = h.alerte("routine", "warn", "Une automatisation est en pause : regarde la page Routines.")
    s.m += 3700
    mode(n, "cinema")
    agir(n, "lancer", id=i)
    verifier("C32", "ni Discord ni ntfy" in a[0] and a[1:7] == ["Terminée."] * 6 and all("non envoyée : déjà 6" in x for x in a[7:]) and b is True and "gardée jusqu'à la fin du mode Cinéma" in dits(n)[-1],
             "« non envoyée » n'est pas « Terminée » ; 6 notifications par heure ; une routine bavarde ne fait pas taire « en pause »", (a, b, dits(n)[-1]))
    w = h.wol
    x1 = w.add("Un", "02:00:00:00:00:21", "192.168.1.255")["id"]
    i = routine(n, "P", [{"type": "pc", "cible": x1}])
    w.remove(x1)
    x2 = w.add("Deux", "02:00:00:00:00:22", "192.168.1.255")["id"]
    s.containers["ydz-pihole-pihole-1"]["state"] = "paused"
    tour(n)
    k0 = len(s.commandes)
    agir(n, "lancer", id=routine(n, "Gelée", [{"type": "app", "app": "pihole", "sens": "demarrer"}]))
    verifier("C33", x1 != x2 and err(agir, n, "lancer", id=i) == "etape" and any("unpause" in c_ for c_ in s.commandes[k0:]), "une machine supprimée n'est pas remplacée par la suivante dans une routine ; démarrer une app suspendue la reprend", (x1, x2, [c_[-2:] for c_ in s.commandes[k0:]]))


    # ---- serveur Minecraft : les gardes de la 1.0.70 valent aussi pour les routines
    def jeu(version="1.21.4", etat="exited", **monde):
        n = nouveau()
        s = n.s
        s.containers["ydz-minecraft-minecraft-1"] = {"image": "x", "state": etat, "project": "ydz-minecraft"}
        n.state.set("apps", dict(n.state.get("apps"), minecraft={"reglages": {"VERSION": version, "TYPE": "PAPER"}, "donnees": s.dossier + "/mc", "installe_le": 1}))
        s.files["/var/lib/ydz/apps/minecraft/compose.yml"] = open("%s/apps/minecraft/compose.yml" % BASE).read()
        s.files["/var/lib/ydz/apps/minecraft/.env"] = "YDZ_DATA='x'\n"
        if monde:
            n.hub.jeux.regler({"action": "regler", "mondes": monde})
        tour(n, 2, 2)
        n.lance = auto(n, {"type": "alerte", "alerte": "disque"}, {"action": {"type": "app", "app": "minecraft", "sens": "demarrer"}}, "Démarre", delai_min=1, tiers=True)
        n.arret = auto(n, {"type": "alerte", "alerte": "meteo"}, {"action": {"type": "app", "app": "minecraft", "sens": "arreter"}}, "Arrête", delai_min=1, tiers=True)
        tour(n, 61)
        return n

    def feu(n, t, k=[0]):
        k[0] += 1
        n.hub.alerte(t, "warn", "x%d" % k[0])
        tour(n, 61, 2)
        return etat_app(n, "minecraft"), dits(n)[-1]
    n = jeu()
    a = feu(n, "disque")                                     # arrêté on ne sait comment (à la main, donc) : reste arrêté
    i = routine(n, "Je joue", [{"type": "app", "app": "minecraft", "sens": "demarrer"}])
    agir(n, "lancer", id=i)
    b = etat_app(n, "minecraft")
    tour(n)
    c = feu(n, "meteo")                                      # personne ne peut dire si quelqu'un joue
    n.hub.jeux._joueurs = lambda: 2
    d = feu(n, "meteo")
    n.hub.jeux._joueurs = lambda: 0
    e = feu(n, "meteo")
    m1 = n.r.etat()["jeu"]
    n = nouveau(s=n.s)
    tour(n, 61, 2)
    f = feu(n, "disque")                                     # arrêté par une routine : une routine peut le redémarrer, même après un redémarrage
    m2 = n.r.etat()["jeu"]
    n.apps.stop("minecraft")
    tour(n)
    g = feu(n, "disque")
    verifier("C34", a[0] == "exited" and "arrêté à la main" in a[1] and b == "running" and c[0] == d[0] == "running" and "quelqu'un joue peut-être" in c[1] and e == ("exited", "Terminée.") and m1 and f == ("running", "Terminée.")
             and not m2 and g[0] == "exited" and "arrêté à la main" in g[1], "Minecraft arrêté à la main : jamais rallumé tout seul ; arrêté tout seul seulement si personne ne joue, à coup sûr", (a, b, c, d, e, m1, f, m2, g))
    res = {}
    for nom, v, monde in (("LATEST", "LATEST", {}), ("archive avant", "LATEST", {"avant_demarrage": True}), ("figée", "1.21.4", {})):
        n = jeu(v, **monde)
        archives = []
        n.hub.jeux.archiver = lambda task, raison, archives=archives: archives.append(raison)
        n.state.set("routines_etat", dict(n.r.etat(), jeu=True))
        res[nom] = feu(n, "disque") + (archives,)
    n = jeu()
    n.state.set("routines_etat", dict(n.r.etat(), jeu=True))
    n.apps.maitrise.regler_horaire("minecraft", {"actif": True, "arret": "11:00", "demarrage": "18:00", "jours": JOURS})
    h1 = feu(n, "disque")
    i = routine(n, "Je joue", [{"type": "app", "app": "minecraft", "sens": "demarrer"}])
    h2 = err(agir, n, "lancer", id=i), etat_app(n, "minecraft")
    verifier("C35", res["LATEST"][0] == "exited" and "convertir le monde" in res["LATEST"][1] and res["archive avant"] == ("running", "Terminée.", ["demar"]) and res["figée"] == ("running", "Terminée.", [])
             and h1[0] == "exited" and "fermé par son horaire" in h1[1] and h2 == ("etape", "exited"), "LATEST : pas de démarrage automatique sans archive du monde ; l'horaire de fermeture tient", (res, h1, h2))

    # ================================================================================================ V. constats de la contre-vérification (B71)
    # ---- B71-01 : après « Effacer », ou la case éteinte, aucune trace datée d'un départ ou d'un retour, dans aucun fichier ni aucune route de l'écran
    def traces_datees(n, instants, http_, en):
        """Où trouve-t-on un instant qui tombe dans les 4 minutes après une allée ou venue ? (mesures de température : historique.json, exclues)"""
        n.r.sauver(force=True)
        ou = set()

        def fouiller(nom, texte):
            for m in re.finditer(r"(?<![\d.])(1[6-9]\d{8})(\d{3})?(?!\d)", texte):
                if any(t - 2 <= int(m.group(1)) <= t + 240 for t in instants):
                    ou.add(nom)
        for p, c in n.s.files.items():
            if isinstance(c, str) and p.startswith(("/var/lib/ydz", "/var/log", "/etc/ydz", "/run")) and not p.endswith("/historique.json"):
                fouiller(p, c)
        for m_, rx, acces, _, _ in ROUTES:
            chemin = rx.pattern[1:-1]
            if m_ == "GET" and not re.search(r"[(\[\\?]", chemin):
                if chemin == "/api/events":                  # flux sans fin ; il répète /api/etat
                    continue
                try:
                    c_, d = http_("GET", chemin, None, en)
                except ValueError:                           # pas du JSON (fichier ICS, CSV) : aucun journal
                    continue
                if c_ == 200:
                    fouiller("GET " + chemin, json.dumps(d))
                    if '"m": 1' in json.dumps(d) or '"eph"' in json.dumps(d):
                        ou.add("marque visible : " + chemin)
        return ou
    res, avant = {}, {}
    for cas in ("effacer", "case éteinte", "pendant l'absence"):
        n = suivi(heure(2026, 12, 23, 10))
        s, h = n.s, n.hub
        port = port_libre()
        srv = serve(n, port, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
        B = "http://127.0.0.1:%d" % port
        ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
        discord(n)
        i = routine(n, "Je pars", [{"type": "notification", "texte": "Parti"}, STOP, MSG, {"type": "minuteur", "favori": h.tableau.status()["favoris"][1]["id"]}, PCW])
        auto(n, DEPART, {"routine": i}, "Pars", tiers=True)
        auto(n, ARRIVEE, {"action": {"type": "app", "app": "pihole", "sens": "demarrer"}}, "Rentre", tiers=True)
        auto(n, {"type": "mode", "mode": "normal"}, {"action": {"type": "notification", "texte": "Rentré"}}, "Normal")
        auto(n, {"type": "pc", "sens": "allume"}, {"action": {"type": "notification", "texte": "PC"}}, "PC allumé")
        tour(n, 61)
        balayer(n, (BOX,), tours=4)
        td = int(s.t) if not n.p.etat()["present"] else 0
        tour(n, 30, 10)
        instants = [td]
        if cas != "pendant l'absence":
            balayer(n, (BOX, TEL))
            instants.append(int(s.t))
            tour(n, 30, 10)
            balayer(n, (BOX, TEL), tours=12)
        else:
            balayer(n, (BOX,), tours=12)
        avant[cas] = traces_datees(n, instants, http, ECRAN)
        n.p.agir({"action": "effacer"} if cas != "case éteinte" else {"action": "regler", "historique": False})
        tour(n)
        res[cas] = traces_datees(n, instants, http, ECRAN) if td else {"pas parti"}
        srv = getattr(srv, "serveur", srv)
        getattr(srv, "shutdown", lambda: None)()
    verifier("V1", all(len(v) >= 8 for v in avant.values()) and not any(res.values()), "« Effacer » ou case éteinte : plus un instant de départ ou de retour, dans aucun fichier d'état ni journal, ni dans une route lue par l'écran sans code",
             (res, {k: sorted(v) for k, v in avant.items()}))
    n = suivi(historique=False)
    discord(n)
    auto(n, DEPART, {"action": {"type": "notification", "texte": "x"}}, "Pars")
    n.hub.alerte("disque", "warn", "Autre chose")
    balayer(n, (BOX,), tours=4)
    tour(n, 61, 2)
    l = [x["texte"] for x in n.hub.activite.liste(50)]
    brut = [json.loads(x) for x in n.s.files["/var/log/ydz/activite.jsonl"].splitlines() if "routine" in x]
    n.s.t, n.s.m = n.s.t + 31 * 86400, n.s.m + 31 * 86400
    tour(n, 61, 2)
    l2 = [x["texte"] for x in n.hub.activite.liste(50)]
    verifier("V2", "Notification d'une routine" in l and "Autre chose" in l and set(brut[0]) == {"t", "type", "texte", "origine", "qui", "ok", "categorie", "niveau", "m"} and brut[0]["m"] == 1 and "Notification d'une routine" not in l2 and "Autre chose" in l2,
             "case éteinte : la ligne existe jusqu'à « Effacer », sans dire sa cause, 30 jours au plus ; les autres lignes restent", (l, brut, l2))
    n = nouveau()
    n.hub.voisins.state = n.state
    balayer(n, (BOX, TEL))
    n.p.agir({"action": "regler", "actif": True, "mac": TEL})
    n.hub.voisins._sauver()
    a = n.state.get("appareils")
    verifier("V3", a[TEL]["derniere_vue"] % 86400 == 0 and a[BOX]["derniere_vue"] % 86400 and [x["derniere_vue"] for x in n.hub.voisins.liste(seul=True) if x["mac"] == TEL] == [None]
             and [x["derniere_vue"] for x in n.hub.voisins.liste() if x["mac"] == TEL] != [None], "le téléphone suivi : l'état ne garde que le jour, l'écran sans code ne sait pas quand il a été vu", a)

    # ---- B71-02, 03, 04 : ce que « libre » exige
    n = nouveau()
    n.s.pc.on, n.s.files[n.hub.wol.CLE] = True, "clé"
    res = {}
    for nom, prgs in (("ouverture", LIBRE), ("jeu sans explorer", LIBRE + ["jeu.exe"])):
        n.s.pc.programmes = prgs
        res[nom] = n.hub.wol.occupation("pc")
    n.s.pc.programmes = list(LIBRE)
    n.s.pc.connexions6 = [(445, "[fe80::2%4]", "ESTABLISHED")]
    res["IPv6"] = n.hub.wol.occupation("pc")
    n.s.pc.connexions6 = [(445, "[::1]", "ESTABLISHED"), (8080, "[fe80::2%4]", "ESTABLISHED"), (445, "[fe80::2%4]", "TIME_WAIT")]
    res["IPv6 sans rapport"] = n.hub.wol.occupation("pc")
    n.s.pc.connexions6 = []
    vrai = n.s.run_borne
    for k, motif in enumerate(("tasklist", "TCP &&", "TCPv6")):
        n.s.run_borne = lambda argv, motif=motif, **k_: (lambda r_: Res(r_.rc, r_.out.replace("YDZ-FIN\r\n", "") if motif in argv[-1] else r_.out, r_.err))(vrai(argv, **k_))
        res["sans fin %d" % k] = n.hub.wol.occupation("pc")
    n.s.run_borne = vrai
    envoyees = {c_ for c_ in n.s.pc.ssh}
    verifier("V4", res["ouverture"][0] == res["IPv6 sans rapport"][0] == "libre" and res["jeu sans explorer"][0] == res["IPv6"][0] == "occupe" and "session Windows" in res["jeu sans explorer"][1]
             and [res["sans fin %d" % k][0] for k in range(3)] == ["inconnu"] * 3 and envoyees == {n.hub.wol.PROGRAMMES, *n.hub.wol.CONNEXIONS},
             "un programme hors de la session 0, un appareil en IPv6 : occupé ; sans la ligne de fin : inconnu ; trois commandes fixes", (res, envoyees))

    # ---- B71-05 : une demande d'allumage juste avant, ou pendant l'ordre d'extinction
    res = {}
    for nom in ("avant", "longtemps avant", "pendant l'ordre", "témoin"):
        n = nouveau(heure(2026, 12, 23, 23, 0))
        n.s.files[RO.HORLOGE_SURE] = ""
        n.s.files[n.hub.wol.CLE] = "clé"
        n.hub.pc_auto.agir({"action": "regler", "extinction": {"actif": True, "heure": "23:30", "jours": JOURS}})
        n.s.pc.on = True
        if nom == "pendant l'ordre":
            vrai = n.s.pc.commande_ssh
            n.s.pc.commande_ssh = lambda argv, n=n, vrai=vrai: (n.hub.wol.wake("pc") if argv[-1].startswith("shutdown") else None, vrai(argv))[1]
        for k in range(45):
            if (nom, k) in (("avant", 25), ("longtemps avant", 10)):
                n.hub.wol.wake("pc")
            tour(n, 60)
        res[nom] = (len(eteint(n)), n.s.pc.on, n.s.pc.paquets, n.dernier("extinction")["texte"] if hasattr(n, "dernier") else n.hub.pc_auto.status()["extinction"]["dernier"]["texte"])
    verifier("V5", res["avant"][:2] == (0, True) and "l'a demandé allumé" in res["avant"][3] and res["longtemps avant"][:2] == res["témoin"][:2] == (1, False)
             and res["pendant l'ordre"][:3] == (1, True, 6) and "puis rallumé" in res["pendant l'ordre"][3], "extinction à heure fixe : une demande de moins de 10 minutes la fait sauter ; pendant l'ordre, le PC est rallumé une fois", res)

    # ---- B71-06 : trois nuits de suite réveillé et laissé allumé
    def nuits(n, jours_, chaque=None):
        l = []
        for j in range(23, 23 + jours_):
            if chaque:
                chaque(j)
            while n.s.t < heure(2026, 12, j, 5):
                tour(n, 60)
            l.append(len([a_ for a_ in n.alertes if "Trois nuits" in a_["texte"]]))
            n.s.pc.on, n.s.pc.leve = False, None
        return l
    n = nuit()
    n.s.pc.connexions = [(445, "192.168.1.50", "ESTABLISHED")]
    l1 = nuits(n, 6)
    n = nuit()
    l2 = nuits(n, 6, lambda j: setattr(n.s.pc, "connexions", [] if j == 25 else [(445, "192.168.1.50", "ESTABLISHED")]))
    verifier("V6", l1 == [0, 0, 1, 1, 1, 1] and l2 == [0, 0, 0, 0, 0, 1], "PC réveillé et laissé allumé trois nuits de suite : une information, une seule", (l1, l2))

    # ---- B71-07 : « le PC s'allume » porte le niveau de celui qui l'a demandé
    J7 = ("jeton:0badcafe:reveiller_pc",)
    res = {}
    for nom, origine in (("jeton", J7), ("Justin", ()), ("personne", None), ("écran", ("ecran",))):
        n = nouveau()
        auto(n, {"type": "pc", "sens": "allume"}, {"action": MUS}, "Musique", delai_min=1)
        i = routine(n, "R", [MSG])
        auto(n, {"type": "pc", "sens": "allume"}, {"routine": i}, "App", delai_min=1)
        agir(n, "routine", id=i, actions=[STOP])
        n.s.containers["ydz-pihole-pihole-1"]["state"] = "running"
        tour(n, 60, 4)
        if origine is None:
            n.s.pc.on = True
        else:
            n.hub.wol.wake("pc", origine=origine)
        tour(n, 30, 6)
        res[nom] = (n.hub.musique.reglages()["allumee"], etat_app(n))
    verifier("V7", res == {"jeton": (False, "running"), "Justin": (True, "exited"), "personne": (True, "running"), "écran": (True, "exited")}, "PC allumé par un jeton : seulement ce que ce jeton peut faire ; par Justin : tout ; on ne sait pas : un tiers", res)

    # ---- B71-08 : veilleuse et messages de ce que Justin n'a pas lancé : les budgets des jetons
    n = nouveau(heure(2026, 12, 23, 14))
    h = n.hub
    auto(n, {"type": "joueur"}, {"action": {"type": "message", "texte": "Un joueur", "minutes": 60}}, "Message", delai_min=1)
    auto(n, {"type": "alerte", "alerte": "disque"}, {"action": {"type": "veilleuse", "teinte": "miel", "intensite": "forte", "minutes": 480}}, "Veilleuse", delai_min=1)
    tour(n, 61)
    h.ecran_vivant._nuit = lambda: True                      # rien ne s'affiche : tout reste dans la file
    for k in range(4):
        h.alerte("minecraft", "info", "x%d" % k)
        tour(n, 61)
    f = [(m["par"], m["minutes"]) for m in h.ecran_vivant.file]
    agir(n, "lancer", id=routine(n, "De Justin", [MSG]))
    premier = h.ecran_vivant.file[0]["par"]
    vs = []
    for k in range(6):
        h.alerte("disque", "warn", "y%d" % k)
        h.ecran_vivant.eteindre_veilleuse()
        tour(n, 61)
        v = h.ecran_vivant.status()["veilleuse"]
        vs.append(bool(v))
    duree = [x["fin"] - x["debut"] for x in h.raccourcis._lumiere if x["debut"]] or [t_[1] - t_[0] for t_ in []]
    agir(n, "lancer", id=routine(n, "Longue", [{"type": "veilleuse", "teinte": "miel", "intensite": "forte", "minutes": 480}]))
    verifier("V8", f == [("siri", 15)] * 2 and premier == "interface" and vs == [True] * 4 + [False] * 2 and h.ecran_vivant.status()["veilleuse"]["teinte"] == "miel" and any("sauf : veilleuse" in x for x in dits(n)) and any("sauf : message" in x for x in dits(n)),
             "message d'un tiers : compté comme celui d'un jeton (2, 15 minutes, derrière ceux de Justin) ; veilleuse : 4 par heure ; Justin garde les siens", (f, premier, vs, duree, dits(n)[-8:]))

    # ---- B71-09 : la marque ne couvre que ce que Justin a vu
    n = nouveau()
    i = routine(n, "Soirée", [PCW, MSG])
    a = auto(n, {"type": "joueur"}, {"routine": i}, "Partie", tiers=True, delai_min=1)
    t1 = agir(n, "routine", id=i, actions=[PCW, MUS])
    m1 = bool(n.a.liste()[0]["tiers"])
    t2 = agir(n, "routine", id=i, actions=[PCW, STOP])
    m2 = bool(n.a.liste()[0]["tiers"]), n.a.status()["autos"][0]["sautees"]
    agir(n, "routine", id=i, actions=[PCW])
    m3 = bool(n.a.liste()[0]["tiers"])
    c_ = err(agir, n, "auto", id=a, actif=True), err(agir, n, "auto", id=a, tiers=True)
    n.state.set("routines", dict(n.state.get("routines"), autos=[dict(n.state.get("routines")["autos"][0], tiers=True)]))
    verifier("V9", t1 == "Routine enregistrée." and m1 and "Partie" in t2 and "Ouvre-la" in t2 and m2 == (False, ["app", "pc"]) and not m3 and c_ == ("tiers", None) and not n.a.liste()[0]["tiers"],
             "la routine gagne une action forte : la marque tombe, l'avertissement est redemandé", (t1, m1, t2, m2, m3, c_))

    # ---- B71-10 : « Je pars » dit à la main juste avant de partir
    res = {}
    for nom, k, attente in (("bouton de l'écran", {}, 1), ("raccourci", {}, 1), ("routine lancée", {}, 1), ("depuis Nuit", {}, 1), ("plus tôt", {}, 8), ("sans l'option", {"absent_auto": False}, 1), ("routine à l'heure", {}, 1)):
        n = suivi(**k)
        n.s.files[RO.HORLOGE_SURE] = ""
        if nom == "depuis Nuit":
            mode(n, "nuit")
        if nom == "routine lancée":
            agir(n, "lancer", id=routine(n, "Je pars", RO.MODELES[1]["actions"]))
        elif nom == "routine à l'heure":
            routine(n, "H", RO.MODELES[1]["actions"], horaire={"actif": True, "heure": time.strftime("%H:%M", time.localtime(n.s.t + 61)), "jours": JOURS})
            tour(n, 30, 4)
        else:
            n.hub.modes.agir({"mode": "absent"}, par=("ecran",) if nom == "bouton de l'écran" else J7 if nom == "raccourci" else ())
        balayer(n, (BOX, TEL), tours=attente)
        balayer(n, (BOX,), tours=5)
        m1 = n.hub.modes.actif()
        balayer(n, (BOX, TEL))
        res[nom] = (m1, n.hub.modes.actif(), any("moins de 30 minutes avant" in x for x in dits(n)))
    verifier("V10", res == {"bouton de l'écran": ("absent", "normal", True), "raccourci": ("absent", "normal", True), "routine lancée": ("absent", "normal", True), "depuis Nuit": ("absent", "nuit", True),
                            "plus tôt": ("absent", "absent", False), "sans l'option": ("absent", "absent", False), "routine à l'heure": ("absent", "absent", False)},
             "Absent mis par Justin moins de 30 minutes avant de partir : fini au retour, et le journal le dit ; plus tôt, ou sans l'option : gardé", res)

    # ---- B71-11 : ce que des tiers consomment n'empêche jamais une heure fixe
    n = nouveau(heure(2026, 12, 23, 6, 30))
    n.s.files[RO.HORLOGE_SURE] = ""
    discord(n)
    fav = n.hub.tableau.status()["favoris"][2]["id"]
    longue = [{"type": "attendre", "minutes": 60}]
    for k in range(4):
        auto(n, {"type": "joueur"}, {"routine": routine(n, "L%d" % k, longue)}, "J%d" % k, delai_min=1)
    auto(n, {"type": "alerte", "alerte": "disque"}, {"action": {"type": "notification", "texte": "x"}}, "Bavarde", delai_min=1)
    auto(n, {"type": "alerte", "alerte": "meteo"}, {"action": {"type": "minuteur", "favori": fav}}, "Minuteurs", delai_min=1)
    matin = {"actif": True, "heure": "07:00", "jours": JOURS}
    routine(n, "Matin", [{"type": "notification", "texte": "Debout"}, {"type": "minuteur", "favori": fav}, MUS], horaire=matin)
    commune = n.r.liste()[0]["id"]
    agir(n, "routine", id=commune, horaire=matin)            # la même routine, déjà tenue par un joueur
    auto(n, {"type": "heure", "heure": "07:00", "jours": JOURS}, {"action": MSG}, "Auto 7 h")
    tour(n, 61)
    for k in range(8):
        n.hub.alerte("disque", "warn", "d%d" % k)
        n.hub.alerte("meteo", "info", "m%d" % k)
        tour(n, 61)
    n.hub.alerte("minecraft", "info", "x")
    tour(n)
    en, mins = len(n.r.courantes), len(n.hub.horloge.status()["minuteurs"])
    n.r.journal = []
    while n.s.t < heure(2026, 12, 23, 7, 2):
        tour(n, 30)
    l = [(x["nom"], x["texte"]) for x in n.r.journal if x["nom"] in ("Matin", "Auto 7 h", "L0")]
    verifier("V11", en == 4 and mins == 1 and ("Matin", "Terminée.") in l and ("Auto 7 h", "Terminée.") in l and any(c["id"] == commune and c["par"] == "horaire" for c in n.r.courantes) and not any("Déjà" in t_ or "non envoyée" in t_ for _, t_ in l),
             "quatre exécutions, six notifications et des minuteurs pris par des tiers : l'heure fixe part quand même, avec ses propres places", (en, mins, l))

    # ---- B71-14 : Minecraft démarré par une cause extérieure compte dans les 6 réveils par jour
    n = jeu()
    r0 = []
    for k in range(8):
        n.state.set("routines_etat", dict(n.r.etat(), jeu=True))
        n.s.containers["ydz-minecraft-minecraft-1"]["state"] = "exited"
        tour(n, 900)
        r0.append(feu(n, "disque")[0])
    fin = dits(n)[-1]
    n.s.containers["ydz-minecraft-minecraft-1"]["state"] = "exited"
    tour(n)
    i = routine(n, "Je joue", [{"type": "app", "app": "minecraft", "sens": "demarrer"}])
    agir(n, "lancer", id=i)
    verifier("V12", r0 == ["running"] * 6 + ["exited"] * 2 and "6 fois en 24 heures" in fin and etat_app(n, "minecraft") == "running" and n.hub.jeux.status()["reveils"]["n"] == 6, "6 démarrages par jour pour une cause extérieure, avec les réveils par connexion ; Justin, lui, peut toujours",
             (r0, fin, n.hub.jeux.status()["reveils"]))


try:
    tout()
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print("\n%s" % ("Tout est bon." if not echecs else "%d échec(s) : %s" % (len(echecs), ", ".join(echecs))))
sys.exit(1 if echecs else 0)

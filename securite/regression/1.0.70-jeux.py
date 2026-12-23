#!/usr/bin/env python3
"""Régression 1.0.70 — serveurs de jeu et Minecraft.

    python3 securite/regression/1.0.70-jeux.py [dossier src]

Démon simulé EN MÉMOIRE (horloges fausses, faux Docker, ports libres de 127.0.0.1), jamais ydzd --sim. Les mondes sont de vrais dossiers
temporaires, l'écoute du port du jeu de vraies prises sur un port libre. Sections :
  D rien par défaut ;  C commandes ;  B liste blanche ;  A arrêt quand c'est vide ;  E écoute et réveil ;  P protocole hostile ;
  R redémarrage programmé ;  M archives des mondes ;  U avant une mise à jour ;  T temps de jeu ;  L lenteur ;  X plantage ;
  S Siri ;  N routes, niveaux, visiteurs, Invités, pairs ;  O autre Pi ;  V version figée ou LATEST.
Les écoutes ne s'ouvrent que sur 127.0.0.1. Les cas ajoutés après l'audit A70 : A7-A10, C13-C14, E13-E20, V, P5b, P8, R7-R14, M10b, M13-M15,
U6-U9, O4-O5 ; après la contre-vérification B70 : A11-A13, E17-E17c, R12-R13b, V6.
"""
import gzip
import json
import os
import re
import shutil
import socket
import struct
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request

os.environ["TZ"] = "Europe/Paris"
time.tzset()
ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1070-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import jeux as JX               # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import minecraft as MC          # noqa: E402
from ydz import mondes as MO             # noqa: E402
from ydz import notifs as NO             # noqa: E402
from ydz import reveil_jeu as RJ         # noqa: E402
from ydz import sauvegarde as SA         # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import ROUTES, Node        # noqa: E402
from ydz.raccourcis import intentions    # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import Res               # noqa: E402

MJ.DOSSIER = os.path.join(TMP, "maj")
os.makedirs(MJ.DOSSIER)
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
SA.DOSSIER_TMP = os.path.join(TMP, "sv-tmp")
MO.DOSSIER = os.path.join(TMP, "mondes")
PIN = "482915"
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, "" if ok or detail == "" else " — " + str(detail)[:1200]), flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h=12, mi=0, s=0):
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


def port_libre():
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


class Docker:
    """Faux Docker, avec un faux serveur Minecraft derrière `docker exec … rcon-cli`."""

    def __init__(self, s):
        self.s, self.c, self.cmds, self.rcon = s, {}, [], []
        self.joueurs, self.muet, self.logs, self.echec, self.vues, self.reponses = [], False, "", set(), [], {}
        self.pendant = {}                # verbe ou commande RCON -> fonction appelée à ce moment

    def cree(self, app, service, etat="running"):
        i = "%064x" % (0xabc000 + len(self.c) + 1)
        self.c["ydz-%s-%s-1" % (app, service)] = {"id": i, "app": app, "etat": etat, "redem": 0}

    def __call__(self, argv, entree=None):
        argv = list(argv)
        self.cmds.append(argv)
        if argv[1:3] == ["compose", "version"]:
            return "2.26.1\n"
        if argv[1:3] == ["image", "inspect"]:
            return "100000000\n" if "{{.Size}}" in argv else ""
        if argv[1] == "ps":
            return "".join(json.dumps({"ID": c["id"], "Names": n, "Image": "x", "State": c["etat"], "Status": "Up 3 hours" if c["etat"] == "running" else "Exited (0)",
                                       "Labels": "com.docker.compose.project=ydz-" + c["app"]}) + "\n" for n, c in self.c.items())
        if argv[1] == "inspect":
            return "".join(json.dumps({"id": c["id"], "pid": 0, "debut": "2026-12-01T00:00:00Z", "redem": c["redem"], "oom": False, "etat": c["etat"], "code": 0,
                                       "reseau": "x"}) + "\n" for c in self.c.values() if c["id"] in argv)
        if argv[1] == "exec":
            cmd = argv[-1]
            self.rcon.append(cmd)
            if cmd in self.pendant:
                self.pendant[cmd]()
            if self.muet or len(argv) != 5 or argv[3] != "rcon-cli" or not any(c["id"] == argv[2] and c["etat"] == "running" for c in self.c.values()):
                return Res(1, "", "2026/12/23 12:00:00 Failed to connect to RCON server dial tcp: connection refused")
            for k, v in self.reponses.items():
                if cmd.startswith(k):
                    return v
            if cmd == "list":
                return "There are %d of a max of 10 players online: %s\n" % (len(self.joueurs), ", ".join(self.joueurs))
            if cmd.startswith("tellraw"):
                return "" if self.joueurs else "No player was found\n"
            if cmd == "save-on":
                return "Automatic saving is now enabled\n"
            return "Fait\n"
        if argv[1] != "compose" or "-p" not in argv:
            return ""
        app = argv[argv.index("-p") + 1][4:]
        verbe = argv[argv.index("--env-file") + 2]
        if verbe in self.pendant:
            self.pendant[verbe]()
        if verbe in self.echec:
            return Res(1, "", "Error response from daemon: panne simulée")
        if verbe == "config":
            return "x/%s:latest\n" % app
        if verbe == "logs":
            return self.logs
        for c in self.c.values():
            if c["app"] == app:
                c["etat"] = {"up": "running", "restart": "running", "stop": "exited", "pause": "paused", "unpause": "running"}.get(verbe, c["etat"])
        return ""

    def verbes(self):
        return [" ".join(a[a.index("--env-file") + 2:]) for a in self.cmds if a[1] == "compose" and "--env-file" in a and a[a.index("--env-file") + 2] not in ("ps", "config")]


num = [0]


def nouveau(t=None, s=None, apps=("minecraft",), role="forge", monde=True, version="1.21.1"):
    if s is None:
        num[0] += 1
        s = SimSystem("forge", BASE)
        s.t, s.m = t or heure(2026, 12, 23, 12), 5000.0
        s.now, s.monotonic = (lambda: s.t), (lambda: s.m)

        def dormir(x):
            s.t += x
            s.m += x
        s.sleep = dormir
        s.ecrits = []
        vrai = s.write
        s.write = lambda p, *a, **k: (s.ecrits.append(p), vrai(p, *a, **k))[1]
        s.d = Docker(s)
        s._cmd_docker = s.d
        s.containers.clear()
        s.donnees = "%s/essai%d" % (BASE, num[0])
        st = json.loads(s.files["/var/lib/ydz/etat.json"])
        st["apps"] = {}
        for a in apps:
            st["apps"][a] = {"reglages": {"TYPE": "PAPER", "VERSION": version} if a == "minecraft" else {}, "donnees": s.donnees + "/" + a, "installe_le": int(s.t) - 86400}
            s.files["/var/lib/ydz/apps/%s/compose.yml" % a] = open("%s/apps/%s/compose.yml" % (BASE, a)).read()
            s.files["/var/lib/ydz/apps/%s/.env" % a] = "YDZ_DATA='x'\n"
            s.d.cree(a, a)
        s.files["/var/lib/ydz/etat.json"] = json.dumps(st)
        if monde and "minecraft" in apps:
            faire_monde(s)
    n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=%s\n" % role)), BASE, sync_tasks=True)
    n.local.open = False
    n.alertes = []
    if n.hub:
        n.hub.notifs.reglages()
        n.hub.fan.hottest = 50.0
        n.hub.relais.append(n.alertes.append)
        n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
        n.j = n.hub.jeux
        n.j.pinger = lambda *a, **k: statut(s)
        n.j.hotes = ("127.0.0.1",)       # jamais d'écoute hors de la machine
    tour(n, 0)
    s.d.cmds.clear()
    s.ecrits.clear()
    return s, n


def faire_monde(s, nom="world", gros=300_000):
    d = s.donnees + "/minecraft/data"
    for x in ("region", "playerdata"):
        os.makedirs("%s/%s/%s" % (d, nom, x), exist_ok=True)
    os.makedirs("%s/%s_nether/DIM-1" % (d, nom), exist_ok=True)
    for p, c in (("level.dat", b"niveau"), ("session.lock", b"x"), ("region/r.0.0.mca", os.urandom(gros)), ("playerdata/a.dat", b"joueur")):
        with open("%s/%s/%s" % (d, nom, p), "wb") as f:
            f.write(c)
    with open("%s/%s_nether/DIM-1/r.mca" % (d, nom), "wb") as f:
        f.write(b"nether")
    with open(d + "/server.properties", "w") as f:
        f.write("rcon.password=Témoin-RCON\nlevel-name=%s\nwhite-list=false\n" % nom)
    with open(d + "/whitelist.json", "w") as f:
        json.dump([{"uuid": "u-1", "name": "Tibo"}, {"uuid": "u-2", "name": "<img src=x>"}, "x", {"name": 3}], f)
    return d


def statut(s):
    c = next((c for c in s.d.c.values() if c["app"] == "minecraft"), None)
    if not c or c["etat"] != "running" or s.d.muet:
        raise OSError("refusé")
    return {"players": {"online": len(s.d.joueurs), "max": 10, "sample": [{"name": x} for x in s.d.joueurs[:12]]}, "version": {"name": "Paper 1.21.1"}, "description": "Bienvenue"}


def tour(n, sec=60, fois=1, releve=True):
    """`fois` tours : horloges avancées, docker ps frais, relevé de joueurs, boucle du démon."""
    for _ in range(fois):
        n.sys.t += sec
        n.sys.m += sec
        n.collector.refresh_docker()
        if n.hub and releve:
            n.hub.minecraft.mesurer(lambda ip, port: statut(n.sys))
        n.tick()


def oui(quoi):
    pass


def non(quoi):
    raise ApiError(401, quoi, "pin_requis")


def agir(n, action, exiger=oui, client=None, **k):
    if client is None:                   # le débit a son propre cas (C11)
        n.j.debit_total.vus.clear()
        n.j.debit_sauver.vus.clear()
    return n.j.agir(dict(k, action=action), client, exiger)


def err(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return e.code


def etat_app(n, app="minecraft"):
    n.collector.refresh_docker()
    return next(a["etat"] for a in n.apps.list(n.collector._slow["docker"]["conteneurs"]) if a["id"] == app)


def auto(n):
    return [e["texte"] for e in n.hub.activite.liste(200, "auto")][::-1]


def types(n):
    return [a["type"] for a in n.alertes]


# ------------------------------------------------------------------------------------------------------------ client du jeu
def vi(v):
    return MC.varint(v)


def poignee(suite, hote="ma.tour", port=25565, version=767):
    return MC.paquet(0, vi(version) + MC.chaine(hote) + struct.pack(">H", port) + vi(suite))


def login(nom, plus=b"\0" * 16):
    return MC.paquet(0, MC.chaine(nom) + plus)


def parler(port, octets, delai=3.0, garder=False):
    """Envoie, puis lit jusqu'à la fermeture. Rend les octets reçus (None : connexion refusée)."""
    try:
        c = socket.create_connection(("127.0.0.1", port), timeout=delai)
    except OSError:
        return None
    try:
        for o in octets if isinstance(octets, list) else [octets]:
            c.sendall(o)
            if isinstance(octets, list):
                time.sleep(0.02)
        out = b""
        while True:
            b = c.recv(4096)
            if not b:
                return out
            out += b
            if garder:
                return out
    except OSError:
        return b"coupe" if not garder else b""
    finally:
        c.close()


def phrase(brut):
    """Le texte d'un paquet « déconnexion » du login."""
    if not brut or brut == b"coupe":
        return None
    pos = [0]

    def lire(n):
        b = brut[pos[0]:pos[0] + n]
        pos[0] += n
        return b
    MC.lire_varint(lire)
    if MC.lire_varint(lire) != 0:
        return None
    return json.loads(lire(MC.lire_varint(lire)).decode("utf-8"))


# « internet » : les essais frappent depuis 127.0.0.1, qui compte comme un tunnel local (voir E17)
TOUT = {"arret_vide": {"actif": True, "minutes": 10}, "reveil": {"actif": True, "liste_blanche": False, "internet": True}}
srv = None
try:
    # ================================================================================================ D. rien par défaut
    s, n = nouveau(apps=("minecraft", "crafty"))
    j = n.j
    tour(n, 60, 26 * 60)                 # 26 heures, serveur vide : une nuit entière et deux heures creuses
    verifier("D1", not s.d.verbes() and not s.d.rcon and etat_app(n) == "actif" and all(c[1] in ("ps", "inspect") for c in s.d.cmds),
             "26 h de boucle sans réglage, serveur vide : aucune commande sur le serveur, il tourne toujours", (s.d.verbes(), s.d.rcon))
    verifier("D2", not [t for t in types(n) if t.startswith("jeux") or t in ("app", "app_suivi")] and j.ecoute is None and n.state.get("jeux") is None
             and not [p for p in s.ecrits if "jeux" in p or "mondes" in p], "ni alerte, ni port tenu, ni fichier écrit", (types(n), [p for p in s.ecrits if "jeux" in p]))
    r = j.reglages()
    verifier("D3", not any(r[b]["actif"] for b in ("arret_vide", "reveil", "redemarrage", "mondes")) and not any(r["alertes"].values()), "tous les réglages éteints", r)
    n.state.d["jeux"] = {"arret_vide": {"actif": 1, "minutes": 11}, "redemarrage": {"actif": "oui", "heure": "25:00", "jours": ["x"]}, "mondes": [1], "alertes": {"lenteur": "x"}, "z": 1}
    verifier("D4", j.reglages() == JX.DEFAUTS, "réglages abîmés : valeurs d'origine, donc éteints", j.reglages())
    n.state.d["jeux_etat"] = {"arret_auto": "hier", "save_off": 1, "derniere": "x"}
    verifier("D5", j._etat()["arret_auto"] is None and not j._etat()["save_off"] and j.status()["mondes"]["derniere"] is None, "état abîmé : ignoré")
    s2, n2 = nouveau(apps=("pihole",))
    verifier("D6", n2.hub.snapshot(n2.status())["jeux"] is None and err(agir, n2, "sauver") == "pas_local" and n2.j.status()["serveurs"] == [], "sans serveur de jeu : bloc absent, actions refusées")

    # ================================================================================================ C. commandes
    s, n = nouveau()
    j = n.j
    s.d.joueurs = ["Tibo", "Pixel_31"]
    tour(n)
    s.d.cmds.clear()
    agir(n, "dire", texte="On mange à 20 h !")
    idc = next(iter(s.d.c.values()))["id"]
    verifier("C1", s.d.cmds == [["docker", "exec", idc, "rcon-cli", 'tellraw @a [{"text":"[Tour] ","color":"gold"},{"text":"On mange à 20 h !"}]']],
             "message : docker exec en liste d'arguments, un seul argument pour la commande, texte littéral", s.d.cmds)
    HOSTILES = ["/op Tibo", "a\nop Tibo", 'x"},{"selector":"@e"}', "\\\"}]", "§4rouge", "\x1b[31m\x00zut", "@a @e[type=item] $(id) `id` ; rm -rf ~", "\u202eelcaf", "-h --password=x"]
    s.d.rcon.clear()
    for h in HOSTILES:
        j.debit_total.vus.clear()
        agir(n, "dire", texte=h)
    corps = [json.loads(c[len("tellraw @a "):]) for c in s.d.rcon]
    verifier("C2", len(corps) == len(HOSTILES) and all(len(x) == 2 and set(x[1]) == {"text"} and not re.search(r'["\\/§\x00-\x1f]', x[1]["text"]) for x in corps)
             and all("\n" not in c and c.count('"selector"') == 0 for c in s.d.rcon), "textes hostiles : toujours un seul texte littéral, sans « / », guillemet, barre inverse ni contrôle", s.d.rcon)
    refus = [err(agir, n, "dire", texte=x) for x in ("", "   ", "\n", "x" * 121, "x" * 9999, None, 3, ["a"], "§a", "///")]
    verifier("C3", set(refus) == {"texte"}, "message vide, trop long ou d'un autre type : refusé", refus)
    s.d.rcon.clear()
    for a, k in (("heure", {"valeur": "nuit"}), ("meteo", {"valeur": "clair"}), ("expulser", {"joueur": "Pixel_31"}), ("sauver", {}), ("joueurs", {})):
        agir(n, a, **k)
    verifier("C4", s.d.rcon == ["time set night", "weather clear", "kick Pixel_31", "save-all", "list"], "boutons : exactement les commandes prévues", s.d.rcon)
    s.d.rcon.clear()
    MAUVAIS = ["@a", "@e[type=!player]", "ab", "a" * 17, "Tibo\n", "Tibo;op", "Tibo Tibo", "../x", "Tïbo", "", None, 5, ["Tibo"], {"a": 1}, "Tibo\u200b", "-h"]
    refus = [err(agir, n, a, joueur=x) for a in ("expulser", "liste_ajouter", "liste_retirer") for x in MAUVAIS]
    refus2 = [err(agir, n, a, valeur=x) for a in ("heure", "meteo") for x in ("day", "night; op Tibo", "", None, 0, ["jour"], "clair ")]
    verifier("C5", set(refus) == {"joueur"} and set(refus2) == {"valeur"} and not s.d.rcon, "pseudos et valeurs hors liste : refusés, rien n'est envoyé", (refus, refus2, s.d.rcon))
    refus = [err(n.j.agir, b, None, oui) for b in ({"action": "op", "joueur": "Tibo"}, {"action": "console", "commande": "stop"}, {"action": "dire", "texte": "a", "commande": "stop"}, {"action": ["dire"]}, {}, {"action": "_a_dire"}, [])]
    verifier("C6", all(x in ("action", "champ") for x in refus) and not s.d.rcon, "action inconnue ou champ en trop : refusé", refus)
    refus = [err(j.console, c) for c in ("stop", "op Tibo", "list\nstop", "say @a", "kick @a", "whitelist add Tibo Tibo", "tellraw @a {\"text\":\"x\"}", "time set day ", "save-all flush\n")]
    verifier("C7", set(refus) == {"commande"} and not s.d.rcon, "dernier rempart : la console refuse tout ce qui n'est pas dans la liste fermée", refus)
    s.d.reponses["list"] = "\x1b[32mThere are 3 of a max of 20 players online: Tibo, <script>x</script>, §cPixel_31\x1b[0m\n"
    t = agir(n, "joueurs")
    verifier("C8", t == "3 joueurs sur 20 : Pixel_31, Tibo.", "réponse hostile de la console : seuls de vrais pseudos sont repris", t)
    s.d.reponses["list"] = "A" * 10 ** 6
    verifier("C9", err(agir, n, "joueurs") == "reponse", "réponse énorme ou inattendue : lue en partie, dite clairement")
    s.d.reponses.clear()
    s.d.muet = True
    e1 = err(agir, n, "sauver")
    s.d.muet = False
    n.apps.stop("minecraft")
    tour(n)
    s.d.rcon.clear()
    e2 = err(agir, n, "sauver")
    n.apps.start("minecraft")
    tour(n)
    n.apps.maitrise.suspendre("minecraft")
    tour(n)
    e3 = err(agir, n, "sauver")
    verifier("C10", (e1, e2, e3) == ("console", "arretee", "suspendue") and not s.d.rcon, "console muette, serveur arrêté, serveur suspendu : trois phrases claires", (e1, e2, e3))
    n.apps.maitrise.reprendre("minecraft")
    tour(n)
    j.debit.vus.clear()
    j.debit_total.vus.clear()
    r1 = [err(agir, n, "dire", client="a", texte="x") for _ in range(12)]
    r2 = [err(agir, n, "dire", client="c%d" % k, texte="x") for k in range(30)]
    verifier("C11", r1.count(None) == 10 and r1[10:] == ["trop_vite"] * 2 and r2.count(None) == 20, "débit : 10 commandes par minute et par client, 30 en tout", (r1.count(None), r2.count(None)))
    s.d.rcon.clear()
    refus = {a: err(agir, n, a, non, **k) for a, k in (("heure", {"valeur": "jour"}), ("meteo", {"valeur": "clair"}), ("expulser", {"joueur": "Tibo"}), ("liste_ajouter", {"joueur": "Tibo"}),
             ("liste_retirer", {"joueur": "Tibo"}), ("liste_activer", {"actif": True}), ("monde_archiver", {}), ("figer", {"version": "1.21.1"}), ("regler", {"alertes": {"lenteur": True}}))}
    verifier("C12", set(refus.values()) == {"pin_requis"} and set(refus) == set(JX.FORTES) and not s.d.rcon and n.state.get("jeux") is None, "tout ce qui change le serveur demande la preuve forte", refus)

    s, n = nouveau()
    d0 = s.d.c.pop("ydz-minecraft-minecraft-1")
    s.d.c["ydz-minecraft-autre-1"] = {"id": "%064x" % 0xbad, "app": "minecraft", "etat": "running", "redem": 0}
    s.d.c["ydz-minecraft-minecraft-1"] = d0
    s.d.c["ydz-crafty-crafty-1"] = {"id": "%064x" % 0xbad2, "app": "crafty", "etat": "running", "redem": 0}
    tour(n)
    s.d.cmds.clear()
    agir(n, "joueurs")
    v = [c[2] for c in s.d.cmds if c[1] == "exec"]
    d0["etat"] = "exited"
    tour(n)
    s.d.cmds.clear()
    e1 = err(agir, n, "joueurs")
    verifier("C13", v == [d0["id"]] and e1 == "conteneur" and not [c for c in s.d.cmds if c[1] == "exec"], "la commande va au conteneur du service « minecraft », jamais à un autre", (v, e1))
    s, n = nouveau()
    r = [err(n.j.agir, {"action": "sauver"}, "c%d" % k, oui) for k in range(3)]
    verifier("C14", r == [None, "trop_vite", "trop_vite"], "« Enregistrer le monde » : une fois par minute", r)

    # ================================================================================================ B. liste blanche
    s, n = nouveau()
    d = s.donnees + "/minecraft/data"
    lb = n.j.liste_blanche()
    verifier("B1", lb == {"active": False, "noms": ["Tibo"]} and "Témoin-RCON" not in json.dumps(n.j.status(), ensure_ascii=False), "liste lue dans le fichier du serveur, entrées hostiles écartées ; mot de passe RCON jamais rendu", lb)
    agir(n, "liste_ajouter", joueur="Pixel_31")
    agir(n, "liste_retirer", joueur="Tibo")
    agir(n, "liste_activer", actif=True)
    agir(n, "liste_activer", actif=False)
    verifier("B2", s.d.rcon == ["whitelist add Pixel_31", "whitelist remove Tibo", "whitelist on", "whitelist off"], "ajouter, retirer, allumer, éteindre", s.d.rcon)
    s.d.reponses["whitelist add"] = "That player does not exist\n"
    e1 = err(agir, n, "liste_ajouter", joueur="Personne99")
    s.d.reponses["whitelist remove"] = "Player is not whitelisted\n"
    e2 = err(agir, n, "liste_retirer", joueur="Pixel_31")
    open(d + "/whitelist.json", "w").write("[]")
    s.d.rcon.clear()
    e3 = err(agir, n, "liste_activer", actif=True)
    e4 = err(agir, n, "liste_activer", actif="oui")
    verifier("B3", (e1, e2, e3, e4) == ("joueur_inconnu", "joueur_inconnu", "liste_vide", "actif") and not s.d.rcon, "compte inconnu, joueur absent, liste vide jamais allumée (personne n'entrerait)", (e1, e2, e3, e4))
    os.remove(d + "/whitelist.json")
    secret = os.path.join(TMP, "secret.json")
    open(secret, "w").write('[{"name":"Secret1"}]')
    os.symlink(secret, d + "/whitelist.json")
    v1 = n.j.liste_blanche()["noms"]
    os.remove(d + "/whitelist.json")
    open(d + "/whitelist.json", "w").write("[" * 100000)
    v2 = n.j.liste_blanche()["noms"]
    open(d + "/whitelist.json", "w").write(" " * 600_000 + "[]")
    v3 = n.j.liste_blanche()["noms"]
    os.remove(d + "/whitelist.json")
    os.mkfifo(d + "/whitelist.json")
    v4 = n.j.liste_blanche()["noms"]
    verifier("B4", v1 == v2 == v3 == v4 == [], "lien symbolique, JSON piégé, fichier énorme ou tube à la place de la liste : ignoré, rien ne bloque", (v1, v2, v3, v4))

    # ================================================================================================ A. arrêt quand c'est vide
    s, n = nouveau()
    refus = [err(agir, n, "regler", **{"arret_vide": x}) for x in ({"minutes": 11}, {"minutes": "30"}, {"minutes": True}, {"minutes": 0}, {"actif": 1}, {}, [], None, {"x": 1}, {"minutes": 30.0})]
    refus += [err(agir, n, "regler", **{"redemarrage": x}) for x in ({"heure": "24:00"}, {"heure": "5:00"}, {"heure": "05:00\n"}, {"jours": []}, {"jours": ["lun", "lun"]}, {"jours": "lun"}, {"jours": [["lun"]]})]
    refus += [err(agir, n, "regler", **{"mondes": x}) for x in ({"garder": 4}, {"garder": 0}, {"frequence": "heure"}, {"jour": "monday"}, {"dossier": "/etc"})] + [err(agir, n, "regler")]
    verifier("A1", None not in refus and n.state.get("jeux") is None, "réglages : listes fermées, types stricts", refus)
    s.d.joueurs = ["Tibo"]
    agir(n, "regler", arret_vide={"actif": True, "minutes": 10})
    tour(n, 60, 40)
    v = s.d.verbes()
    s.d.joueurs = []
    tour(n, 60, 9)
    v2 = s.d.verbes()
    s.d.joueurs = ["Tibo"]
    tour(n)
    s.d.joueurs = []
    tour(n, 60, 10)
    v3 = s.d.verbes()
    tour(n, 60, 2)
    verifier("A2", not v and not v2 and not v3 and s.d.verbes() == ["stop"] and etat_app(n) == "arrete" and n.j.status()["arret_auto"],
             "10 minutes vides de suite, pas une de moins ; un joueur remet le compte à zéro ; arrêt propre (compose stop)", (v, v2, v3, s.d.verbes()))
    tour(n, 60, 30)
    verifier("A3", not [t for t in types(n) if t in ("app", "app_suivi", "tour")] and any("personne n'y jouait" in x for x in auto(n)) and s.d.verbes() == ["stop"], "arrêt voulu : aucune alerte de panne, une ligne d'activité", (types(n), auto(n)))
    for cas in ("panne", "arrivee", "tard"):
        s, n = nouveau()
        agir(n, "regler", arret_vide={"actif": True, "minutes": 10})
        if cas == "panne":                 # le serveur ne répond plus aux relevés : on ne sait pas s'il est vide
            tour(n, 60, 8)
            s.d.muet = True
            tour(n, 60, 30)
        if cas == "arrivee":               # quelqu'un arrive entre le dernier relevé et l'arrêt
            n.j.pinger = lambda *a, **k: {"players": {"online": 1, "max": 10}}
            tour(n, 60, 14)
        if cas == "tard":                  # le relevé de joueurs s'est arrêté
            tour(n, 60, 5)
            tour(n, 60, 30, releve=False)
        verifier("A4" + cas[0], not s.d.verbes() and etat_app(n) == "actif", "dans le doute, le serveur reste allumé (%s)" % cas, s.d.verbes())
    def reponse(s, brut):
        s.d.joueurs = ["Tibo"]
        return lambda *a, **k: brut
    BRUTS = {"sans bloc": {"version": {"name": "Paper 1.21.1"}}, "sans compte": {"players": {"max": 10}}, "texte": {"players": {"online": "3", "max": 10}}, "négatif": {"players": {"online": -1, "max": 10}},
             "vrai": {"players": {"online": True}}, "virgule": {"players": {"online": 0.0}}, "liste": [], "noms": {"players": {"online": 0, "max": 10, "sample": [{"name": "Tibo"}]}}}
    v = {}
    for nom, brut in BRUTS.items():
        s, n = nouveau()
        agir(n, "regler", arret_vide={"actif": True, "minutes": 10})
        n.j.pinger = reponse(s, brut)
        for _ in range(16):
            s.t, s.m = s.t + 60, s.m + 60
            n.collector.refresh_docker()
            n.hub.minecraft.mesurer(n.j.pinger)
            n.tick()
        v[nom] = (s.d.verbes(), n.j._vide)
    verifier("A7", all(x == ([], None) for x in v.values()), "compte de joueurs illisible ou absent : ce n'est pas « zéro », le serveur reste allumé", v)
    v = {}
    for nom, prep in (("ping raté", lambda s, n: setattr(n.j, "pinger", lambda *a, **k: (_ for _ in ()).throw(OSError("refusé")))),
                      ("ping sans compte", lambda s, n: setattr(n.j, "pinger", lambda *a, **k: {"players": {}})),
                      ("console : un joueur", lambda s, n: s.d.reponses.update({"list": "There are 1 of a max of 10 players online: Tibo\n"})),
                      ("console muette", lambda s, n: s.d.reponses.update({"list": Res(1, "", "Failed to connect to RCON server")})),
                      ("console étrange", lambda s, n: s.d.reponses.update({"list": "Bonjour\n"}))):
        s, n = nouveau()
        agir(n, "regler", arret_vide={"actif": True, "minutes": 10})
        prep(s, n)
        tour(n, 60, 16)
        v[nom] = (s.d.verbes(), bool(n.j.status()["arret_refus"]))
    verifier("A8", all(x == ([], True) for x in v.values()), "dernier contrôle par deux sources (statut et console) : au moindre doute, pas d'arrêt, et la page dit pourquoi", v)
    s, n = nouveau()
    agir(n, "regler", arret_vide={"actif": True, "minutes": 10})
    vrai_mesurer = n.hub.minecraft.mesurer
    n.hub.minecraft.installation = lambda: ("vault", "192.168.1.21", "actif")      # le serveur relevé, vide, est celui d'un autre Pi
    tour(n, 60, 30)
    # B70-02 : allumé mais empêché : dit sur la page, une seule alerte douce après 24 h, et la console n'est pas harcelée
    def empeche(prep, heures=27, version="1.21.1", regl=None):
        s, n = nouveau(version=version)
        n.state.set("jeux", regl or {"arret_vide": {"actif": True, "minutes": 10}})
        f = prep(s, n) or (lambda: statut(s))
        n.j.pinger = lambda *a, **k: f()
        tot, page = 0, []
        for k in range(heures * 60):
            s.t, s.m = s.t + 60, s.m + 60
            n.collector.refresh_docker()
            n.hub.minecraft.mesurer(lambda ip, port: f())
            n.tick()
            if k in (40, 23 * 60):
                page.append((n.j.status()["arret_refus"] or {}).get("texte", ""))
                tot = len([a for a in n.alertes if a["type"] == "jeux_serveur"])
        al = [a for a in n.alertes if a["type"] == "jeux_serveur"]
        return s, n, page, tot, al

    def panne():
        raise OSError("refusé")
    v = {}
    for nom, prep, mot, kw in (("LATEST", lambda s, n: None, "LATEST", {"version": "LATEST", "regl": dict(TOUT)}), ("sans compte", lambda s, n: lambda: {"players": {}}, "ne dit pas combien", {}), ("statut coupé", lambda s, n: panne, "ne répond pas", {}),
                               ("console muette", lambda s, n: s.d.reponses.update({"list": Res(1, "", "Failed to connect to RCON server")}), "console", {}), ("console illisible", lambda s, n: s.d.reponses.update({"list": "Online (0/10)\n"}), "console", {}),
                               ("nom fantôme", lambda s, n: s.d.reponses.update({"list": "There are 0 of a max of 10 players online: Bot_AFK\n"}), "console", {})):
        s, n, page, tot, al = empeche(prep, **kw)
        v[nom] = (not s.d.verbes(), [mot in x for x in page], tot, [a["niveau"] for a in al], "24 heures" in "".join(a["texte"] for a in al), s.d.rcon.count("list") <= 3 + 27)
    verifier("A11", all(x == (True, [True, True], 0, ["info"], True, True) for x in v.values()), "arrêt automatique empêché : la page le dit dans l'heure, une seule alerte douce après 24 h ; contrôle par la console : 3 essais puis un par heure", v)
    s, n, page, tot, al = empeche(lambda s, n: s.d.reponses.update({"list": Res(1, "", "Failed to connect to RCON server")}), heures=20)
    t0 = n.j._etat()["refus_t"]
    s, n = nouveau(s=s)                   # le démon redémarre : les 24 heures ne repartent pas de zéro
    tour(n, 60, 5 * 60)
    al2 = [a for a in n.alertes if a["type"] == "jeux_serveur"]
    s.d.reponses.clear()
    tour(n, 60, 61)
    st = n.j._etat()
    verifier("A12", t0 and len(al2) == 1 and s.d.verbes() == ["stop"] and st["refus_t"] is None and not st["refus_dit"] and n.j.status()["arret_refus"] is None, "durée gardée après un redémarrage du démon ; la console revient : arrêté, plus rien à dire", (t0, len(al2), s.d.verbes(), st["refus_t"]))
    s, n = nouveau()
    agir(n, "regler", arret_vide={"actif": True, "minutes": 10})
    s.d.joueurs = ["Tibo"]
    tour(n, 60, 30 * 60)
    s2, n2 = nouveau()
    s2.d.muet = True
    tour(n2, 60, 30 * 60)
    verifier("A13", n.j.status()["arret_refus"] is None and n2.j.status()["arret_refus"] is None and not [t_ for t_ in types(n) + types(n2) if t_ == "jeux_serveur"], "quelqu'un joue, ou l'option est éteinte : ce n'est pas un empêchement")
    s, n = nouveau()
    agir(n, "regler", arret_vide={"actif": True, "minutes": 10})
    n.hub.minecraft.installation = lambda: ("vault", "192.168.1.21", "actif")
    tour(n, 60, 30)
    verifier("A9", not s.d.verbes() and n.j._vide is None and n.j._joueurs() is None, "le serveur vide est celui d'un autre Pi : celui de la tour n'est pas arrêté", s.d.verbes())
    s, n = nouveau()
    agir(n, "regler", arret_vide={"actif": True, "minutes": 10})
    tour(n, 60, 2)
    tour(n, 60, 9, releve=False)
    tour(n, 60, 1)
    verifier("A10", not s.d.verbes(), "un trou dans les relevés remet le compte à zéro", s.d.verbes())

    s, n = nouveau()
    tour(n, 60, 60)
    agir(n, "regler", arret_vide={"actif": True, "minutes": 10})
    tour(n, 60, 5)
    verifier("A5", not s.d.verbes(), "allumer l'option sur un serveur vide depuis une heure ne l'arrête pas tout de suite")
    tour(n, 60, 10)
    n.apps.start("minecraft")
    v = n.j.status()["arret_auto"]
    tour(n, 60, 3)
    n.apps.stop("minecraft")
    tour(n, 60, 3)
    verifier("A6", v is None and n.j.status()["arret_auto"] is None and etat_app(n) == "arrete", "démarré puis arrêté à la main : la marque « arrêté par moi » est effacée et ne revient pas")

    # ================================================================================================ E. écoute et réveil
    def endormi(**k):
        s, n = nouveau(**k)
        n.j.ecouter, n.j.port_jeu = True, port_libre()
        agir(n, "regler", **TOUT)
        tour(n, 60, 13)
        return s, n
    s, n = endormi()
    p = n.j.port_jeu
    verifier("E1", etat_app(n) == "arrete" and n.j.ecoute is not None and n.j.status()["ecoute"] == {"active": True, "erreur": None}, "après l'arrêt automatique, la tour tient le port du jeu", n.j.status()["ecoute"])
    r = parler(p, [poignee(1), MC.paquet(0)], garder=True)
    m = MC.ping("127.0.0.1", p)
    tour(n, 5, 2)
    verifier("E2", b"En veille" in r and m["players"]["online"] == 0 and "up -d" not in s.d.verbes(), "simple ping de la liste des serveurs : répond « en veille », ne réveille pas", (r, s.d.verbes()))
    pris = []

    def libre_au_demarrage():
        k = socket.socket()
        try:
            k.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            k.bind(("127.0.0.1", p))
            k.listen(1)
            pris.append(True)
        except OSError as ex:
            pris.append(repr(ex))
        finally:
            k.close()
    s.d.pendant["up"] = libre_au_demarrage
    ph = phrase(parler(p, poignee(2) + login("Tibo")))
    tour(n, 5, 2)
    verifier("E3", ph == {"text": JX.PHRASE_VEILLE} and s.d.verbes()[-1] == "up -d" and etat_app(n) == "actif", "vraie connexion : phrase propre, puis démarrage", (ph, s.d.verbes()))
    verifier("E4", pris == [True] and n.j.ecoute is None and parler(p, b"") is None, "le port est rendu AVANT que Docker démarre l'app", pris)
    tour(n, 60, 3)
    verifier("E5", s.d.verbes().count("up -d") == 1 and n.j.ecoute is None and any("connexion de Tibo (pseudo non vérifié)" in x for x in auto(n)), "un seul démarrage, l'écoute ne revient pas tant que le serveur tourne, noté au journal", auto(n))
    tour(n, 60, 12)
    verifier("E6", etat_app(n) == "arrete" and n.j.ecoute is not None, "de nouveau vide : arrêté, puis écoute reprise")
    s, n = nouveau()
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    agir(n, "regler", **TOUT)
    while "stop" not in s.d.verbes():
        tour(n)
    n.j._tour = None
    s.m += 1
    n.j.tick()                            # la boucle repasse avant le « docker ps » suivant : l'état dit encore « en marche »
    perime, m1, f1 = n.apps.maitrise.tourne("minecraft"), n.j._etat()["arret_auto"], n.j.ecoute
    tour(n, 5)
    verifier("E6b", perime and m1 and f1 is None and n.j.ecoute is not None, "état de Docker périmé juste après l'arrêt : la marque reste, l'écoute attend un relevé neuf", (perime, m1, f1))
    # une autre commande rend le port et efface la marque
    for nom, f in (("demarrer", lambda n: n.apps.start("minecraft")), ("arreter", lambda n: n.apps.stop("minecraft")), ("redemarrer", lambda n: n.apps.restart("minecraft")),
                   ("mettre à jour", lambda n: n.apps.update("minecraft")), ("desinstaller", lambda n: n.apps.uninstall("minecraft"))):
        s, n = endormi()
        avant, pris[:], p = n.j.ecoute is not None, [], n.j.port_jeu
        for v in ("up", "stop", "restart", "down"):
            s.d.pendant[v] = libre_au_demarrage
        f(n)
        tour(n, 5, 3)
        verifier("E7" + nom[0] + nom[-1], avant and pris and set(pris) == {True} and n.j.ecoute is None and n.state.get("jeux_etat")["arret_auto"] is None,
                 "« %s » à la main : port rendu avant la commande, plus d'écoute ensuite" % nom, (avant, pris))
    s, n = nouveau()
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    agir(n, "regler", **TOUT)
    n.apps.stop("minecraft")
    tour(n, 60, 30)
    verifier("E8", n.j.ecoute is None and s.d.verbes() == ["stop"], "serveur arrêté à la main : jamais d'écoute, jamais de réveil")
    s, n = endormi()
    n.apps.maitrise.regler_horaire("minecraft", {"actif": True, "arret": "12:00", "demarrage": "18:00", "jours": list(JX.MA.JOURS)})
    tour(n, 5, 2)
    e = err(n.j.demarrer, "x")
    f1 = n.j.ecoute
    while s.t < heure(2026, 12, 23, 18, 2):
        tour(n, 300)
    verifier("E9", f1 is None and e == "fermee" and n.j.ecoute is not None and "up -d" not in s.d.verbes(), "heures de fermeture : ni écoute ni démarrage par Siri ; l'écoute revient après", (f1, e, s.d.verbes()))
    n.j.ecouter = True
    k = socket.socket()
    n.j._fermer_ecoute()
    k.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    k.bind(("127.0.0.1", n.j.port_jeu))
    k.listen(1)
    tour(n, 5, 2)
    st = n.j.status()["ecoute"]
    k.close()
    tour(n, 31)
    verifier("E10", not st["active"] and "pris par un autre programme" in st["erreur"] and n.j.ecoute is not None, "port occupé : dit clairement, réessayé 30 s plus tard", st)
    agir(n, "regler", reveil={"liste_blanche": True})
    r1 = phrase(parler(n.j.port_jeu, poignee(2) + login("Inconnu1")))
    tour(n, 5, 2)
    v = s.d.verbes().count("up -d")
    r2 = phrase(parler(n.j.port_jeu, poignee(2) + login("tibo")))
    tour(n, 5, 2)
    verifier("E11", r1 == r2 and v == 0 and s.d.verbes().count("up -d") == 1, "« liste blanche seulement » : un inconnu ne réveille pas, un ami oui, et la réponse est la même (rien à deviner)", (r1, r2))
    s, n = endormi()
    s.d.echec.add("up")
    n.apps.controler_montages = lambda *a, **k: (_ for _ in ()).throw(ApiError(409, "Dossier refusé.", "dossier_interdit"))
    parler(n.j.port_jeu, poignee(2) + login("Tibo"))
    tour(n, 5, 2)
    verifier("E12", types(n).count("jeux_serveur") == 1, "réveil impossible : une alerte le dit", n.alertes)
    s, n = endormi()
    s.d.echec.add("up")
    parler(n.j.port_jeu, poignee(2) + login("Tibo"))
    tour(n, 5, 40)
    verifier("E12b", types(n).count("jeux_serveur") == 1 and etat_app(n) == "arrete" and s.d.verbes().count("up -d") == 1, "Docker refuse le démarrage : une alerte aussi, pas d'essais en boucle", (types(n), s.d.verbes()))
    # ---------------------------------------------------------------- réveils comptés sur disque, plafond, pauses
    def frapper(n, nom="Robot_1"):
        """Un inconnu frappe ; vrai si le serveur a démarré."""
        v_ = n.sys.d.verbes().count("up -d")
        if n.j.ecoute is not None:
            n.j.ecoute.debits = RJ.Debits()                    # son horloge est la vraie : ici, une minute dure un instant
        r_ = phrase(parler(n.j.port_jeu, poignee(2) + login(nom))) if n.j.ecoute is not None else None
        tour(n, 5, 2)
        assert r_ in (None, {"text": JX.PHRASE_VEILLE}), r_
        return n.sys.d.verbes().count("up -d") > v_

    def journee(n, heures, pas=60):
        """Un robot frappe à chaque minute où le port est tenu. Rend les instants de réveil."""
        out, fin = [], n.sys.t + heures * 3600
        while n.sys.t < fin:
            if n.j.ecoute is not None and frapper(n):
                out.append(n.sys.t)
            tour(n, pas)
        return out
    s, n = endormi()
    t0 = s.t
    l = journee(n, 24)
    ecarts = [round((b - a) / 60) for a, b in zip([t0] + l, l)]
    al = [a for a in n.alertes if a["type"] == "jeux_serveur"]
    verifier("E13", len(l) <= JX.REVEILS_JOUR and all(b > a + 5 for a, b in zip(ecarts[1:], ecarts[2:4])) and n.j.status()["reveils"]["rien"] == len(l) and len([a for a in al if "sans que personne n'entre" in a["texte"]]) == 1
             and all(a["niveau"] == "info" for a in al), "un robot frappe sans arrêt pendant 24 h : 6 réveils au plus, des pauses de plus en plus longues, une alerte douce au 3e pour rien", (ecarts, [a["texte"] for a in al]))
    s, n = endormi()
    now = int(s.t)
    n.state.set("jeux_etat", dict(n.state.get("jeux_etat"), reveils=[now - 3000 - k for k in range(JX.REVEILS_JOUR - 1)]))
    v1 = frapper(n)
    al = [a["texte"] for a in n.alertes if a["type"] == "jeux_serveur"]
    n.j.arreter()
    s, n = nouveau(s=s)
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    s.d.joueurs = ["Tibo"]
    tour(n, 60, 2)
    s.d.joueurs = []
    tour(n, 60, 14)
    v2, ec_ = frapper(n), n.j.ecoute is not None
    st = n.j.status()["reveils"]
    s.t += 86400
    s.m += 86400
    tour(n, 5, 2)
    v3 = frapper(n)
    verifier("E13b", v1 and len(al) == 1 and "c'est le maximum" in al[0] and ec_ and not v2 and st["n"] == st["max"] == JX.REVEILS_JOUR == 6 and v3, "plafond : une alerte douce, compte gardé après un redémarrage du démon, remis à zéro 24 h plus tard", (v1, al, v2, st, v3))
    s, n = endormi()
    frapper(n)
    s.d.joueurs = ["Tibo"]
    tour(n, 60, 12)
    r1 = n.j.status()["reveils"]
    s.d.joueurs = []
    tour(n, 60, 13)
    v1 = n.j._pause_fin(n.j._etat())
    frapper(n)
    n.j.arreter()
    s, n = nouveau(s=s)                   # le démon redémarre avant que les 10 minutes soient passées
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    tour(n, 60, 14)
    r2 = n.j.status()["reveils"]
    v2 = frapper(n)
    n.state.set("jeux_etat", dict(n.state.get("jeux_etat"), pause_fin=int(s.t) + 400 * 86400))
    v3 = frapper(n)
    verifier("E13c", r1["rien"] == 0 and v1 is None and r2["rien"] == 1 and r2["pause_fin"] and not v2 and v3, "quelqu'un est venu : pas de pause ; personne : une pause, même si le démon a redémarré ; une date absurde ne bloque pas pour toujours", (r1, v1, r2, v2, v3))
    # ---------------------------------------------------------------- d'où peut-on réveiller ?
    # la tour : câble 192.168.1.20/24, Wi-Fi 10.0.5.7/16, clé 4G wwan0 en 10.44.0.0/16, Docker, VPN, Tailscale ; box en 192.168.1.1
    ROUTE = "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n" + "".join("%s\t%s\t%s\t0001\t0\t0\t0\t%s\t0\t0\t0\n" % (i_, h_(d_), h_(g_), h_(m_)) for h_ in [lambda x: "%08X" % struct.unpack("<I", socket.inet_aton(x))]
             for i_, d_, g_, m_ in (("eth0", "0.0.0.0", "192.168.1.1", "0.0.0.0"), ("eth0", "192.168.1.0", "0.0.0.0", "255.255.255.0"), ("wlan0", "10.0.0.0", "0.0.0.0", "255.255.0.0"), ("wwan0", "10.44.0.0", "0.0.0.0", "255.255.0.0"),
                                    ("eth1", "100.72.0.0", "0.0.0.0", "255.255.0.0"), ("docker0", "172.17.0.0", "0.0.0.0", "255.255.0.0"), ("br-1a2b3c", "172.18.0.0", "0.0.0.0", "255.255.0.0"), ("wg0", "10.8.0.0", "0.0.0.0", "255.255.255.0"),
                                    ("usb0", "192.168.42.0", "0.0.0.0", "255.255.255.0")))
    INET6 = ("fe800000000000000000000000000020 02 40 20 80 eth0\nfd000000000000010000000000000020 02 40 00 80 eth0\n2a010e0a000100000000000000000020 02 40 00 80 eth0\n"
             "fe800000000000000000000000000044 05 40 20 80 wwan0\nfd7a115ca1e000000000000000000001 07 80 00 80 tailscale0\n00000000000000000000000000000001 01 80 10 80 lo\n")
    TS = "100.101.1.1"
    OUI = [("192.168.1.5", "192.168.1.20", 0), ("::ffff:192.168.1.5", "::ffff:192.168.1.20", 0), ("10.0.9.9", "10.0.5.7", 0), ("100.72.3.4", TS, 0), ("::ffff:100.72.3.4", "::ffff:" + TS, 0),
           ("fe80::5", "fe80::20", 2), ("fe80::5%eth0", "fe80::20%eth0", 2), ("fd00:0:0:1::5", "fd00:0:0:1::20", 0)]
    NON = [("100.72.3.4", "192.168.1.20", 0), ("100.72.3.4", "10.44.0.9", 0), ("100.72.3.4", "100.72.0.9", 0), ("::ffff:100.72.3.4", "::ffff:10.44.0.9", 0), ("10.44.3.2", "10.44.0.9", 0), ("10.44.3.2", "192.168.1.20", 0),
           ("10.0.9.9", "192.168.1.20", 0), ("192.168.2.5", "192.168.1.20", 0), ("192.168.1.5", TS, 0), ("8.8.8.8", "192.168.1.20", 0), ("8.8.8.8", TS, 0), ("::ffff:8.8.8.8", "::ffff:192.168.1.20", 0),
           # relais et tunnels installés sur la tour, box qui parle au nom d'Internet, partage USB
           ("127.0.0.1", "127.0.0.1", 0), ("::1", "::1", 0), ("::ffff:127.0.0.1", "::ffff:127.0.0.1", 0), ("192.168.1.20", "192.168.1.20", 0), (TS, TS, 0), ("172.17.0.3", "172.17.0.1", 0), ("172.18.0.3", "192.168.1.20", 0),
           ("10.8.0.2", "10.8.0.1", 0), ("192.168.1.1", "192.168.1.20", 0), ("192.168.42.9", "192.168.42.1", 0),
           ("fe80::5", "fe80::44", 5), ("fe80::5", "fe80::20", 5), ("fe80::5", "fe80::20", 0), ("fd00:0:0:2::5", "fd00:0:0:1::20", 0), ("fd7a:115c:a1e0::9", "fd7a:115c:a1e0::1", 0), ("2a01:e0a:1::5", "2a01:e0a:1::20", 0),
           ("192.168.1.5", None, 0), ("", "192.168.1.20", 0), ("x", "192.168.1.20", 0), (None, None, 0), ("192.168.1.5", "fe80::20", 2)]

    def portes(n, l):
        n.j._reseau = None
        return [x for x in l if n.j._accepter(*x)]
    s, n = endormi()
    agir(n, "regler", reveil={"internet": False})
    n.hub.acces.st = {"etat": "Running", "ip": TS}
    s.files["/proc/net/route"], s.files["/proc/net/if_inet6"] = ROUTE, INET6
    v1, v2 = portes(n, OUI), portes(n, NON)
    verifier("E17", v1 == OUI and v2 == [], "« maison » : même réseau que l'adresse de la tour qui a reçu la connexion ; Tailscale : reçue sur l'adresse Tailscale ; opérateur 4G, tunnel, Docker, boucle, box : Internet", ([x for x in OUI if x not in v1], v2))
    doute = []
    for st_ in (None, {"etat": "Stopped", "ip": TS}, {"etat": "Running", "ip": None}, "x"):
        n.hub.acces.st = st_
        doute += portes(n, [("100.72.3.4", TS, 0)])
    n.hub.acces.st = None
    for route in ("", "n'importe quoi\nx y\neth0 zz 0 0 0 0 0 zz\n", ROUTE.split("\n")[0], None):
        s.files["/proc/net/route"] = route or ""
        s.files["/proc/net/if_inet6"] = "abîmé\nx\n" if route else ""
        doute += portes(n, OUI)
    vrai_read = s.read
    s.read = lambda p, *a, **k: (_ for _ in ()).throw(OSError("illisible")) if p.startswith("/proc/net") else vrai_read(p, *a, **k)
    n.j._reseau = None
    r0 = parler(n.j.port_jeu, poignee(2) + login("Tibo"))
    s.read = vrai_read
    s.files["/proc/net/route"], s.files["/proc/net/if_inet6"] = ROUTE, INET6
    n.j._reseau = None
    r1 = parler(n.j.port_jeu, poignee(2) + login("Tibo"))          # une vraie connexion en 127.0.0.1 : c'est ainsi qu'arrive un tunnel local
    r1b = parler(n.j.port_jeu, [poignee(1), MC.paquet(0)], garder=True)
    tour(n, 5, 2)
    verifier("E17b", doute == [] and r0 in (b"", b"coupe") and r1 in (b"", b"coupe") and r1b == b"" and "up -d" not in s.d.verbes(), "Tailscale inconnu ou arrêté, interfaces illisibles, tunnel local : fermé sans un mot, rien ne démarre", (doute, r0, r1, r1b))
    e1 = err(agir, n, "regler", non, reveil={"internet": True})
    d0 = JX.DEFAUTS["reveil"]["internet"]
    agir(n, "regler", reveil={"internet": True})
    v3 = portes(n, NON) == NON
    r2 = phrase(parler(n.j.port_jeu, poignee(2) + login("Tibo")))
    ec = RJ.Ecoute(port_libre(), lambda nom: "ok", hotes=("127.0.0.1",))
    r3 = parler(ec.port, poignee(2) + login("Tibo"))
    ec.fermer()
    verifier("E17c", e1 == "pin_requis" and d0 is False and v3 and r2 == {"text": JX.PHRASE_VEILLE} and r3 in (b"", b"coupe"), "« Aussi depuis Internet » : une case à part, sous code ; une écoute sans réglage n'accepte personne", (e1, v3, r2, r3))
    # ---------------------------------------------------------------- l'écoute suit l'arrêt automatique
    s, n = endormi()
    p = n.j.port_jeu
    v1 = n.j.ecoute is not None
    n.j._demande = "Tibo"                 # une demande arrivée juste avant
    agir(n, "regler", arret_vide={"actif": False})
    v2 = n.j.ecoute is None and parler(p, b"") is None
    tour(n, 60, 30)
    verifier("E18", v1 and v2 and n.j.ecoute is None and "up -d" not in s.d.verbes(), "arrêt automatique éteint : le port est rendu tout de suite, plus de réveil", (v1, v2, s.d.verbes()))
    # ---------------------------------------------------------------- marque écrite avant l'arrêt
    s, n = nouveau()
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    agir(n, "regler", **TOUT)
    vu = []

    def tue():                            # le démon meurt pendant « compose stop » : l'arrêt, lui, va au bout
        vu.append(json.loads(s.files["/var/lib/ydz/etat.json"])["jeux_etat"]["arret_prevu"])
        next(iter(s.d.c.values()))["etat"] = "exited"
        raise SystemExit
    s.d.pendant["stop"] = tue
    try:
        tour(n, 60, 13)
    except SystemExit:
        vu.append("tué")
    s.d.pendant.clear()
    s, n = nouveau(s=s)
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    tour(n, 5, 3)
    v1 = n.j.ecoute is not None and n.j.status()["arret_auto"]
    v2 = frapper(n, "Tibo")
    verifier("E19", len(vu) == 2 and vu[0] and v1 and v2, "démon tué pendant l'arrêt : la marque était déjà écrite, le serveur garde son réveil", (vu, v1, v2))
    s, n = nouveau()
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    agir(n, "regler", **TOUT)
    n.state.set("jeux_etat", {"arret_prevu": int(s.t)})
    s.d.joueurs = ["Tibo"]
    tour(n, 60, 12)
    v1 = n.j._etat()["arret_prevu"]
    n.state.set("jeux_etat", {"arret_prevu": int(s.t)})
    n.apps.stop("minecraft")
    tour(n, 5, 3)
    verifier("E19b", v1 is None and n.j.ecoute is None and n.j._etat()["arret_prevu"] is None and not n.j._etat()["arret_auto"], "arrêt prévu qui n'a pas eu lieu, ou arrêt à la main ensuite : la marque ne sert pas", v1)
    LUES = {"Paper 1.21.1": "1.21.1", "1.21.4": "1.21.4", "26.1": "26.1", "v1.21": "1.21", "Paper 1.21.1 build 131": "1.21.1", "1.8.x-1.21.4": None, "Velocity 1.7.2-1.21.4": None, "1.21.1 (MC: 1.20.4)": None, "1.21.1 1.21.1": None,
            "99.999.999": None, "0.0": None, "1.0": None, "1.21.1.5": None, "26.1 Snapshot 3": None, "1.21.5-rc1": None, "\u0661.\u0662\u0661.\u0661": None, "1.\u0662\u0661": None, "LATEST": None, "": None}
    s, n = nouveau(version="LATEST")
    v = {}
    for x in LUES:
        n.hub.minecraft.mesurer(lambda ip, port, x=x: {"players": {"online": 0, "max": 10}, "version": {"name": x}})
        v[x] = n.j._version_actuelle()
        if v[x] is None and err(agir, n, "figer", version=x) != "version":
            v[x] = "figée !"
    verifier("V6", v == LUES and not JX.RE_FIGEE.fullmatch("\u0661.\u0662\u0661"), "version à figer : un seul numéro, plausible, en chiffres ordinaires ; sinon c'est à Justin de la choisir", {k: x for k, x in v.items() if x != LUES[k]})
    s, n = endormi()
    n.apps.start("minecraft")
    tour(n, 5, 2)
    n.apps.stop("minecraft")
    s.d.cmds.clear()
    n.j._demande = "Tibo"                 # une demande restée en l'air, alors que l'arrêt est venu de Justin
    tour(n, 5, 4)
    verifier("E19c", not s.d.verbes() and etat_app(n) == "arrete" and not n.j._etat()["reveils"], "sans la marque « arrêté par moi », une demande ne démarre rien", s.d.verbes())
    s, n = endormi()
    v1 = n.j.ecoute is not None
    next(iter(s.d.c.values()))["etat"] = "created"
    tour(n, 5, 1)
    verifier("E20", v1 and n.j.ecoute is None, "conteneur recréé par un autre outil : le port est rendu")
    # ---------------------------------------------------------------- VERSION=LATEST
    s, n = nouveau(version="LATEST")
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    e = [err(agir, n, "regler", **x) for x in (TOUT, {"redemarrage": {"actif": True}}, {"arret_vide": {"actif": True, "minutes": 10}}, {"reveil": {"actif": True}}, {"arret_vide": {"actif": False}})]
    verifier("V1", e == ["version", "version", None, "version", None] and not n.j.reglages()["reveil"]["actif"], "LATEST : ni réveil ni redémarrage programmé ; l'arrêt seul reste permis, éteindre aussi", e)
    agir(n, "regler", mondes={"avant_demarrage": True}, **TOUT)
    e1 = err(agir, n, "regler", mondes={"avant_demarrage": False})
    tour(n, 60, 13)
    shutil.rmtree(MO.DOSSIER, ignore_errors=True)
    ordre = []
    s.d.pendant["up"] = lambda: ordre.append([a["raison"] for a in MO.lister(n.j.dossier_mondes)])
    v1 = frapper(n, "Tibo")
    verifier("V2", e1 == "version" and v1 and ordre == [["demar"]], "archive avant chaque démarrage automatique : permis, et le monde est archivé AVANT le démarrage ; on ne peut pas l'éteindre seule", (e1, v1, ordre))
    tour(n, 60, 40)
    n.alertes.clear()
    s.vfs["/"] = (32 * 10 ** 9, 10 ** 8)
    v1 = frapper(n, "Tibo")
    verifier("V3", not v1 and n.j.ecoute is not None and [x for x in types(n) if x.startswith("jeux")] == ["jeux_monde", "jeux_serveur"], "archive impossible : pas de démarrage, une alerte, l'écoute continue", (v1, types(n)))
    s, n = nouveau()
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    agir(n, "regler", redemarrage={"actif": True}, **TOUT)
    ap = n.state.get("apps")
    ap["minecraft"]["reglages"]["VERSION"] = "LATEST"
    n.state.set("apps", ap)
    tour(n, 60, 30)
    v1, st = s.d.verbes(), n.j.status()["version"]
    e1 = err(agir, n, "regler", redemarrage={"actif": False})
    verifier("V4", not v1 and st["risques"] == ["redemarrage", "reveil"] and not st["figee"] and e1 is None, "version remise sur LATEST après coup : plus d'arrêt ni de réveil, dit sur la page, et on peut éteindre", (v1, st, e1))
    s, n = nouveau(version="LATEST")
    s.d.joueurs = ["Tibo"]
    tour(n)
    st = n.j.status()["version"]
    e = [err(agir, n, "figer", version=x) for x in ("1.20.4", "LATEST", None, 3, "1.21.1; x")]
    agir(n, "figer", version="1.21.1")
    ap = n.state.get("apps")["minecraft"]["reglages"]
    s2, n2 = nouveau(version="LATEST")
    s2.d.muet = True
    tour(n2)
    e2 = err(agir, n2, "figer", version="1.21.1")
    verifier("V5", st == {"reglee": "LATEST", "figee": False, "actuelle": "1.21.1", "risques": []} and set(e) == {"version"} and ap["VERSION"] == "1.21.1" and ap["TYPE"] == "PAPER" and e2 == "version" and n.j.status()["version"]["figee"],
             "figer à la version actuelle : celle que le serveur annonce, rien d'autre", (st, e, ap, e2))
    s, n = endormi()
    p = n.j.port_jeu
    n.j.arreter()
    libre = parler(p, b"") is None
    s, n = nouveau(s=s)
    n.j.ecouter, n.j.port_jeu = True, p
    tour(n, 5, 2)
    verifier("E14", libre and n.j.ecoute is not None and s.d.verbes().count("up -d") == 0, "démon redémarré : port rendu à l'arrêt, écoute reprise, serveur toujours endormi", (libre, n.j.ecoute))
    agir(n, "regler", reveil={"actif": False})
    verifier("E15", n.j.ecoute is None and parler(p, b"") is None, "option éteinte : port rendu tout de suite")
    s, n = nouveau()
    agir(n, "regler", **TOUT)
    tour(n, 60, 13)
    verifier("E16", n.j.ecoute is None and etat_app(n) == "arrete", "simulation : jamais de vrai port ouvert")

    # ================================================================================================ P. protocole hostile
    demandes = []
    ec = RJ.Ecoute(port_libre(), lambda nom: demandes.append(nom) or "ok", hotes=("127.0.0.1",))
    ec.accepter = lambda *a: True
    PIEGES = [b"GET / HTTP/1.1\r\nHost: x\r\n\r\n", b"\xfe\x01", b"\x16\x03\x01\x02\x00" + b"\x01" * 80, b"\xff\xff\xff\xff\xff\xff", vi(2 ** 21) + b"\0" * 50, vi(0), b"\0" * 64,
              poignee(3) + login("Tibo"), poignee(2, "h" * 256) + login("Tibo"), MC.paquet(0, vi(767) + vi(-1) + b"\0\0" + vi(2)), MC.paquet(5) + login("Tibo"), login("Tibo"),
              poignee(2) + login("Ti bo"), poignee(2) + login("@a"), poignee(2) + login("Tibo\n"), poignee(2) + login("x" * 17), poignee(2) + MC.paquet(0, vi(4) + b"\xff\xfe\xfd\xfc"),
              poignee(2) + MC.paquet(1, MC.chaine("Tibo")), poignee(1) + login("Tibo"), poignee(1) + MC.paquet(0) + MC.paquet(9), poignee(2) + b"\x01" * 3000, poignee(2) + login("Tibo", b"\0" * 2030)]
    recu = []
    for x in PIEGES:
        ec.debits = RJ.Debits()
        recu.append(parler(ec.port, x))
    verifier("P1", not demandes and all(b'"ok"' not in (r or b"") for r in recu) and ec.vivante(), "HTTP, TLS, vieux ping, longueurs folles, pseudos invalides, paquets en trop : rien ne réveille, l'écoute tient", (demandes, recu))
    ec.debits = RJ.Debits()
    o = poignee(2) + login("Tibo")
    r = parler(ec.port, [o[i:i + 1] for i in range(len(o))])
    verifier("P2", demandes == ["Tibo"] and phrase(r) == {"text": "ok"}, "paquets reçus octet par octet : compris quand même", (demandes, r))
    r = [parler(ec.port, poignee(1) + MC.paquet(0), garder=True) for _ in range(20)]
    r2 = [phrase(parler(ec.port, poignee(2) + login("Tibo"))) for _ in range(14)]
    verifier("P3", all(b"veille" in x for x in r) and [bool(x) for x in r2] == [True] * (RJ.PAR_ADRESSE - 1) + [False] * 3, "20 simples pings d'une adresse partagée ne bloquent pas un vrai joueur ; 12 connexions par minute et par adresse", (len(r), r2))
    ec.debits, demandes[:] = RJ.Debits(), ["Tibo"]
    ouverts = [socket.create_connection(("127.0.0.1", ec.port), timeout=9) for _ in range(RJ.SIMULTANEES_ADRESSE)]
    time.sleep(0.2)
    passe = phrase(parler(ec.port, poignee(2) + login("Tibo")))
    t0 = time.monotonic()
    fins = [c.recv(10) for c in ouverts]
    duree = time.monotonic() - t0
    [c.close() for c in ouverts]
    ec.debits = RJ.Debits()
    ouverts = [socket.create_connection(("127.0.0.1", ec.port), timeout=9) for _ in range(RJ.SIMULTANEES_ADRESSE)]
    [c.sendall(b"\x10") for c in ouverts]
    time.sleep(0.2)
    en_trop = parler(ec.port, poignee(2) + login("Tibo"))
    t0 = time.monotonic()
    fins2 = [c.recv(10) for c in ouverts]
    duree2 = time.monotonic() - t0
    [c.close() for c in ouverts]
    verifier("P4", passe == {"text": "ok"} and fins == [b""] * 5 and duree < 3.5 and en_trop in (b"", b"coupe") and fins2 == [b""] * 5 and 3 < duree2 < 7,
             "connexions muettes : elles cèdent leur place et tombent au bout de 2 s ; commencées : 5 par adresse, 5 s au plus", (passe, fins, duree, en_trop, fins2, duree2))
    # « accept » qui échoue : une pause, pas une boucle folle ; puis tout repart
    class Prise:
        def __init__(self, vraie):
            self.vraie, self.essais, self.panne = vraie, 0, True

        def accept(self):
            self.essais += 1
            if self.panne:
                raise OSError(24, "Too many open files")
            return self.vraie.accept()

        def __getattr__(self, k):
            return getattr(self.vraie, k)
    vraie_ouvrir = RJ.Ecoute._ouvrir
    RJ.Ecoute._ouvrir = lambda self, h: (vraie_ouvrir(self, h), self.prises.append(Prise(self.prises.pop())))[0]
    ec2 = RJ.Ecoute(port_libre(), lambda nom: "ok", hotes=("127.0.0.1",))
    ec2.accepter = lambda *a: True
    RJ.Ecoute._ouvrir = vraie_ouvrir
    faux = ec2.prises[0]
    c = socket.create_connection(("127.0.0.1", ec2.port), timeout=5)
    c.sendall(poignee(2) + login("Tibo"))
    time.sleep(2.3)
    essais, faux.panne = faux.essais, False
    r = c.recv(4096)
    c.close()
    t0 = time.monotonic()
    ec2.fermer()
    verifier("P8", 2 <= essais <= 4 and b"ok" in r and time.monotonic() - t0 < 1, "« accept » en échec : une pause d'une seconde entre deux essais, puis le joueur est servi", (essais, r))
    db = RJ.Debits(lambda: 0.0)
    ok = [db.permis("10.0.%d.%d" % (k // 250, k % 250)) for k in range(300)]
    db2 = RJ.Debits(lambda: 0.0)
    six = [db2.permis("2001:db8:1:2::%x" % k) for k in range(20)]
    verifier("P5", sum(map(bool, ok)) == RJ.EN_TOUT and len(db.vus) <= RJ.ADRESSES_MAX and sum(map(bool, six)) == RJ.PAR_ADRESSE and RJ.cle_adresse("::ffff:1.2.3.4") == "1.2.3.4", "débit total et table d'adresses bornés ; un préfixe IPv6 compte pour un", (sum(map(bool, ok)), sum(map(bool, six))))
    db3 = RJ.Debits(lambda: 0.0)
    brut = [db3.permis("10.0.0.1") for _ in range(80)]
    for x in brut:
        if x:
            x[1] = False
    brut = []
    db3 = RJ.Debits(lambda: 0.0)
    for k in range(500):
        x = db3.permis("10.0.%d.1" % (k // 100))
        if x:
            x[1] = False
        brut.append(bool(x))
    verifier("P5b", sum(brut[:100]) == RJ.BRUT_ADRESSE and sum(brut) == RJ.BRUT_TOUT, "simples pings : bornés aussi, plus haut", (sum(brut[:100]), sum(brut)))
    t0 = time.monotonic()
    ec.fermer()
    verifier("P6", time.monotonic() - t0 < 2 and not ec.fil.is_alive() and parler(ec.port, b"") is None, "fermeture immédiate, port libre au retour")
    ec = RJ.Ecoute(port_libre(), lambda nom: "ok", hotes=("127.0.0.1",))
    ec.accepter = lambda *a: True
    alea = __import__("random").Random(70)
    for _ in range(250):
        ec.debits = RJ.Debits()
        base = bytearray(alea.choice([poignee(1) + MC.paquet(0), poignee(2) + login("Tibo"), bytes(alea.randrange(256) for _ in range(40))]))
        for _ in range(alea.randrange(1, 5)):
            base[alea.randrange(len(base))] = alea.randrange(256)
        with socket.create_connection(("127.0.0.1", ec.port), timeout=5) as c:
            c.sendall(bytes(base))
    vivante = ec.vivante()
    ec.fermer()
    verifier("P7", vivante, "250 connexions abîmées au hasard : l'écoute tient")

    # ================================================================================================ R. redémarrage programmé
    s, n = nouveau(heure(2026, 12, 23, 4, 30))
    s.d.joueurs = ["Tibo"]
    agir(n, "regler", redemarrage={"actif": True, "heure": "05:00", "jours": ["mer"]})
    verifier("R1", n.j.status()["redemarrage_prochain"] == int(heure(2026, 12, 23, 5)), "prochain redémarrage affiché")
    while s.t < heure(2026, 12, 23, 5, 10):
        tour(n, 20)
    annonces = [json.loads(c[11:])[1]["text"] for c in s.d.rcon if c.startswith("tellraw")]
    verifier("R2", annonces == ["Le serveur redémarre dans 5 minutes. Le monde sera enregistré.", "Le serveur redémarre dans 1 minute. Le monde sera enregistré."]
             and s.d.verbes() == ["restart"] and s.d.rcon[-2:] == ["list", "save-all flush"], "annoncé 5 min puis 1 min avant, monde enregistré, un seul redémarrage", (annonces, s.d.verbes(), s.d.rcon))
    while s.t < heure(2026, 12, 24, 5, 10):
        tour(n, 120)
    verifier("R3", s.d.verbes() == ["restart"] and n.j.status()["redemarrage_prochain"] == int(heure(2026, 12, 30, 5)), "seulement les jours choisis")
    s, n = nouveau(heure(2026, 12, 23, 5, 3))
    s.d.joueurs = ["Tibo"]
    n.state.set("jeux", {"redemarrage": {"actif": True, "heure": "05:00", "jours": list(JX.MA.JOURS)}})
    tour(n, 20, 5)
    v1 = s.d.verbes()
    s2, n2 = nouveau(heure(2026, 12, 23, 4, 30))
    agir(n2, "regler", redemarrage={"actif": True})
    n2.apps.stop("minecraft")
    while s2.t < heure(2026, 12, 23, 5, 15):
        tour(n2, 30)
    s3, n3 = nouveau(heure(2026, 12, 23, 5, 3))
    agir(n3, "regler", redemarrage={"actif": True})
    tour(n3, 20, 9)
    verifier("R4", not v1 and s2.d.verbes() == ["stop"] and not s3.d.verbes(), "tour qui démarre après l'heure avec un joueur : sauté ; serveur arrêté : pas démarré ; allumé à 5 h 03 : pas de rattrapage", (v1, s2.d.verbes(), s3.d.verbes()))
    s, n = nouveau(heure(2026, 12, 23, 4, 30))
    agir(n, "regler", redemarrage={"actif": True})
    while s.t < heure(2026, 12, 23, 5, 4):
        tour(n, 20)
    verifier("R5", s.d.verbes() == ["restart"] and n.j.status()["redem_saute"] is None, "serveur vide : redémarré à l'heure", s.d.rcon)

    def jusqua(n, h_, m_, s_=0, pas=20):
        while n.sys.t < heure(2026, 12, 23, h_, m_, s_):
            tour(n, pas)

    def saute(n):
        x = n.j.status()["redem_saute"]
        return x["texte"] if x and "restart" not in n.sys.d.verbes() and any("sauté" in y for y in auto(n)) else ""
    # endormi, réveillé à 5 h 03 : ni rattrapage, ni redémarrage d'un serveur tout juste démarré
    s, n = nouveau(heure(2026, 12, 23, 3, 0))
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    agir(n, "regler", redemarrage={"actif": True}, **TOUT)
    jusqua(n, 5, 3)
    v1 = frapper(n, "Tibo")
    s.d.joueurs = ["Tibo"]
    tour(n, 20, 40)
    verifier("R7", v1 and "vient de démarrer" in saute(n), "réveillé par un joueur juste après l'heure : pas de redémarrage rattrapé, et c'est dit", (v1, s.d.verbes(), n.j.status()["redem_saute"]))
    s, n = nouveau(heure(2026, 12, 23, 4, 0))
    agir(n, "regler", redemarrage={"actif": True})
    jusqua(n, 4, 50)
    n.apps.restart("minecraft")
    s.d.cmds.clear()
    s.d.joueurs = ["Tibo"]
    jusqua(n, 5, 12)
    verifier("R7b", "vient de démarrer" in saute(n) and not [c for c in s.d.rcon if c.startswith("tellraw")], "démarré 10 minutes avant l'heure : sauté dès le début, sans annonce trompeuse", (s.d.verbes(), s.d.rcon))
    # la tour revient à 5 h 03, avec un joueur : aucune annonce n'a été faite
    s, n = nouveau(heure(2026, 12, 23, 4, 30))
    agir(n, "regler", redemarrage={"actif": True})
    jusqua(n, 4, 54)
    s.d.joueurs = ["Tibo"]
    s.t, s.m = heure(2026, 12, 23, 5, 3), s.m + 540
    tour(n, 20, 6)
    verifier("R8", "annonces" in saute(n), "boucle arrêtée pendant les annonces : jamais rattrapé sans elles", (s.d.verbes(), n.j.status()["redem_saute"]))
    # la console refuse les annonces
    for cas in ("deux", "derniere", "liste"):
        s, n = nouveau(heure(2026, 12, 23, 4, 30))
        s.d.joueurs = ["Tibo"]
        agir(n, "regler", redemarrage={"actif": True})
        jusqua(n, 4, 58 if cas != "deux" else 40)
        s.d.reponses["list" if cas == "liste" else "tellraw"] = Res(1, "", "Failed to connect to RCON server")
        jusqua(n, 5, 12)
        verifier("R9" + cas[0], "annonces" in saute(n), "annonce impossible (%s) : pas de redémarrage, dit au journal et sur la page" % cas, (s.d.verbes(), s.d.rcon, n.j.status()["redem_saute"]))
    s, n = nouveau(heure(2026, 12, 23, 4, 30))
    s.d.joueurs = ["Tibo"]
    agir(n, "regler", redemarrage={"actif": True})
    jusqua(n, 4, 59, 20)
    s.d.joueurs = ["Tibo", "Sam_7"]
    jusqua(n, 5, 12)
    v1 = saute(n)
    s2, n2 = nouveau(heure(2026, 12, 23, 4, 30))
    agir(n2, "regler", redemarrage={"actif": True})
    jusqua(n2, 4, 56)
    s2.d.joueurs = ["Tibo"]
    jusqua(n2, 5, 12)
    verifier("R10", "quelqu'un est arrivé" in v1 and s2.d.verbes() == ["restart"], "arrivé après la dernière annonce : sauté ; arrivé avant : prévenu, donc redémarré", (v1, s2.d.verbes()))
    # l'annonce réussit au second essai
    s, n = nouveau(heure(2026, 12, 23, 4, 30))
    s.d.joueurs = ["Tibo"]
    agir(n, "regler", redemarrage={"actif": True})
    jusqua(n, 4, 55)
    s.d.muet = True
    tour(n, 20, 2, releve=False)
    s.d.muet = False
    jusqua(n, 5, 3)
    verifier("R11", s.d.verbes() == ["restart"], "annonce ratée puis réussie dans la même minute : elle compte", (s.d.verbes(), s.d.rcon))
    # horloge pas encore sûre
    s, n = nouveau(heure(2026, 12, 23, 4, 30))
    agir(n, "regler", redemarrage={"actif": True}, mondes={"actif": True, "heure": "04:40"})
    n.apps.maitrise.heure_sure = lambda: False
    s.d.joueurs = ["Tibo"]
    shutil.rmtree(MO.DOSSIER, ignore_errors=True)
    jusqua(n, 5, 12)
    v1 = n.j.temps.tableau()
    verifier("R12", not s.d.verbes() and not s.d.rcon and not MO.lister(n.j.dossier_mondes) and v1 == [] and "n'était pas sûre" in saute(n), "horloge pas encore sûre : ni redémarrage, ni archive, ni temps de jeu à une fausse date ; le redémarrage manqué est dit", (s.d.verbes(), s.d.rcon, v1))
    # tour occupée longtemps : le retard est borné
    s, n = nouveau(heure(2026, 12, 23, 4, 30))
    agir(n, "regler", redemarrage={"actif": True})
    jusqua(n, 4, 59, 40)
    n.apps.tasks.locks.add("apps:maj")
    jusqua(n, 5, 11)
    n.apps.tasks.locks.clear()
    v1 = n.j.status()["redem_saute"]
    tour(n, 20, 6)
    nb = len([x for x in auto(n) if "sauté" in x])
    verifier("R13", not s.d.verbes() and v1 and "une autre opération" in saute(n) and nb == 1, "app occupée pendant toute la fenêtre : jamais rattrapé, et dit une fois au journal et sur la page", (s.d.verbes(), v1, saute(n), nb))
    s, n = nouveau(heure(2026, 12, 23, 4, 30))
    agir(n, "regler", redemarrage={"actif": True})
    jusqua(n, 4, 58)
    n.apps.tasks.locks.add("apps:maj")
    jusqua(n, 5, 2)
    n.apps.stop("minecraft")
    n.apps.tasks.locks.clear()
    jusqua(n, 5, 20)
    verifier("R13b", n.j.status()["redem_saute"] is None and n.j._manque is None, "serveur arrêté entre-temps : rien à dire", n.j.status()["redem_saute"])
    s, n = nouveau(heure(2026, 12, 23, 4, 30), version="LATEST")
    shutil.rmtree(MO.DOSSIER, ignore_errors=True)
    agir(n, "regler", redemarrage={"actif": True}, mondes={"avant_demarrage": True})
    jusqua(n, 5, 3)
    v1, v2 = s.d.verbes(), [a["raison"] for a in MO.lister(n.j.dossier_mondes)]
    s, n = nouveau(heure(2026, 12, 23, 4, 30), version="LATEST")
    agir(n, "regler", redemarrage={"actif": True}, mondes={"avant_demarrage": True})
    s.vfs["/"] = (32 * 10 ** 9, 10 ** 8)
    jusqua(n, 5, 3)
    verifier("R14", v1 == ["restart"] and v2 == ["demar"] and "archivé" in saute(n), "LATEST avec archive : monde archivé puis redémarré ; archive impossible : sauté", (v1, v2, n.j.status()["redem_saute"]))

    s, n = nouveau(heure(2026, 12, 23, 4, 30))
    agir(n, "regler", redemarrage={"actif": True})
    jusqua(n, 4, 59, 20)
    n.apps.stop("minecraft")              # pas encore vu par le relevé
    s.t, s.m, n.j._tour = heure(2026, 12, 23, 5, 0, 1), s.m + 61, None
    perime = n.apps.maitrise.tourne("minecraft")
    n.j.tick()
    verifier("R6", perime and s.d.verbes() == ["stop"], "arrêté à la main juste avant l'heure : l'état périmé ne le fait pas rallumer", (perime, s.d.verbes()))

    # ================================================================================================ M. archives des mondes
    shutil.rmtree(MO.DOSSIER, ignore_errors=True)
    s, n = nouveau()
    data = s.donnees + "/minecraft/data"
    os.symlink("/etc", data + "/world/lien-etc")
    os.symlink(secret, data + "/world/region/secret.mca")
    os.mkfifo(data + "/world/tube")
    os.symlink("/etc", data + "/world_the_end")
    open(TMP + "/dur", "w").write("x")
    agir(n, "monde_archiver")
    d = n.j.dossier_mondes
    l = MO.lister(d)
    with tarfile.open(d + "/" + l[0]["nom"]) as t:
        noms = t.getnames()
        genres = {m.type for m in t.getmembers()}
        ident = t.extractfile("world/region/r.0.0.mca").read() == open(data + "/world/region/r.0.0.mca", "rb").read()
        proprietaire = t.getmember("world/level.dat").uid == os.stat(data + "/world/level.dat").st_uid
    verifier("M1", len(l) == 1 and l[0]["raison"] == "main" and ident and proprietaire and "world_nether/DIM-1/r.mca" in noms and "world/playerdata/a.dat" in noms and "world/session.lock" not in noms,
             "archive complète, contenu identique, propriétaire gardé", noms)
    verifier("M2", not [x for x in noms if "etc" in x or "secret" in x or "tube" in x or "end" in x or x.startswith(("/", ".."))] and genres == {tarfile.REGTYPE, tarfile.DIRTYPE}, "liens symboliques (fichier, dossier, monde entier) et tube : jamais suivis, jamais archivés", noms)
    verifier("M3", s.d.rcon == ["save-off", "save-all flush", "save-on"] and n.state.get("jeux_etat")["save_off"] is False, "serveur en marche : enregistrement figé, vidé, puis rallumé", s.d.rcon)
    st = os.stat(d + "/" + l[0]["nom"])
    verifier("M4", st.st_mode & 0o777 == 0o600 and os.stat(d).st_mode & 0o777 == 0o700 and not [x for x in os.listdir(d) if x.endswith(".partiel")] and SA.exclu("/var/lib/ydz/mondes/minecraft/x.tar.gz", True),
             "archive en 0600, dossier en 0700, hors de la sauvegarde vers le PC", oct(st.st_mode))
    n.apps.stop("minecraft")
    s.d.rcon.clear()
    tour(n)
    agir(n, "monde_archiver")
    verifier("M5", not s.d.rcon and len(MO.lister(d)) == 2, "serveur arrêté : copie directe, sans console")
    n.apps.start("minecraft")
    tour(n)
    n.apps.stop("minecraft")
    tour(n)
    n.apps.start("minecraft")            # pas encore vu par le relevé
    s.d.rcon.clear()
    s.t += 5
    perime = n.apps.maitrise.tourne("minecraft")
    agir(n, "monde_archiver")
    verifier("M5b", not perime and s.d.rcon == ["save-off", "save-all flush", "save-on"], "serveur démarré à l'instant : l'archive redemande l'état à Docker et fige l'enregistrement", (perime, s.d.rcon))
    os.remove(d + "/" + MO.lister(d)[0]["nom"])
    tour(n)
    s.vfs["/"] = (32 * 10 ** 9, 10 ** 8)
    s.d.rcon.clear()
    t = n.j.lancer_archive("main")
    verifier("M6", t.state == "erreur" and "Pas assez de place" in t.message and not s.d.rcon and len(MO.lister(d)) == 2, "disque presque plein : refus clair AVANT de toucher au serveur", t.message)
    s.vfs["/"] = (32 * 10 ** 9, 20 * 10 ** 9)
    # le disque se remplit pendant l'archive
    vrai, MO.CONTROLE_PLACE = MO.CONTROLE_PLACE, 100_000
    s.d.pendant["save-all flush"] = lambda: s.vfs.update({"/": (32 * 10 ** 9, 1)})
    s.d.rcon.clear()
    t = n.j.lancer_archive("main")
    MO.CONTROLE_PLACE = vrai
    s.d.pendant.clear()
    s.vfs["/"] = (32 * 10 ** 9, 20 * 10 ** 9)
    verifier("M7", t.state == "erreur" and "se remplit" in t.message and s.d.rcon[-1] == "save-on" and len(os.listdir(d)) == 2, "disque qui se remplit en route : abandon, rien ne reste, enregistrement rallumé", (t.message, s.d.rcon, os.listdir(d)))
    s.d.reponses["save-off"] = Res(1, "", "Failed to connect to RCON server")
    s.d.rcon.clear()
    t = n.j.lancer_archive("main")
    s.d.reponses.clear()
    verifier("M8", t.state == "erreur" and "console" in t.message and s.d.rcon[-1] == "save-on" and len(MO.lister(d)) == 2, "console muette pendant que le serveur tourne : pas d'archive bancale", (t.message, s.d.rcon))
    s.d.reponses["save-on"] = Res(1, "", "Failed to connect to RCON server")
    t = n.j.lancer_archive("main")
    m1 = n.state.get("jeux_etat")["save_off"]
    s2, n2 = nouveau(s=s)
    s.d.reponses.clear()
    s.d.rcon.clear()
    tour(n2, 61, 2)
    verifier("M9", t.state == "ok" and m1 is True and s.d.rcon == ["save-on"] and n2.state.get("jeux_etat")["save_off"] is False, "« save-on » raté (ou démon tué) : retenu, renvoyé dès le retour", (m1, s.d.rcon))
    # save-on jamais confirmé : la tâche le dit, essais espacés et bornés, une alerte importante, puis tout redevient normal
    v = {}
    for nom, rep in (("muet", Res(1, "", "Failed to connect to RCON server")), ("autre", "Unknown command\n")):
        s3, n3 = nouveau(heure(2026, 12, 19 + len(v), 12))
        s3.d.joueurs = ["Tibo"]
        tour(n3)
        s3.d.reponses["save-on"] = rep
        t = n3.j.lancer_archive("main")
        s3.d.rcon.clear()
        tour(n3, 60, 180)
        al = [(a["type"], a["niveau"]) for a in n3.alertes if a["type"].startswith("jeux")]
        st = n3.j.status()["mondes"]
        essais = s3.d.rcon.count("save-on")
        s3.d.reponses.clear()
        tour(n3, 60, 61)
        v[nom] = (t.state, "Monde archivé" in t.message and "n'a pas pu être remis" in t.message, al, st["save_off"], st["derniere"]["ok"], essais <= 30, n3.j.status()["mondes"]["save_off"])
    verifier("M13", all(x == ("ok", True, [("jeux_monde", "crit")], True, False, True, False) for x in v.values()), "« save-on » non confirmé : dit dans la tâche et sur la page, essais espacés, une seule alerte importante, réparé dès que possible", v)
    s3, n3 = nouveau(heure(2026, 12, 21, 12))
    s3.d.reponses["save-on"] = "Saving is already turned on\n"
    t = n3.j.lancer_archive("main")
    verifier("M14", t.message.endswith(").") and not n3.j._etat()["save_off"], "« déjà allumé » est une confirmation", t.message)
    # dossier géant : arrêté à la borne, sans liste en mémoire
    import tracemalloc
    s3, n3 = nouveau()
    data3 = s3.donnees + "/minecraft/data"
    os.mkdir(data3 + "/world/plein")
    for k in range(60_000):
        os.mkdir("%s/world/plein/%05d" % (data3, k)) if k % 2 else os.symlink("x", "%s/world/plein/%05d" % (data3, k))
    vrai, MO.FICHIERS_MAX = MO.FICHIERS_MAX, 2000
    vrai_scan, lues = os.scandir, []

    class Scan:
        def __init__(self, fd):
            self.s = vrai_scan(fd)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.s.close()

        def __iter__(self):
            return self

        def __next__(self):
            lues.append(1)
            return next(self.s)
    os.scandir = Scan
    tracemalloc.start()
    e1 = err(MO.estimer, data3, "world")
    pic = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    os.scandir, MO.FICHIERS_MAX = vrai_scan, vrai
    shutil.rmtree(data3 + "/world/plein")
    verifier("M15", e1 == "monde_gros" and len(lues) <= 2 * 2000 + 20 and pic < 2_000_000, "dossier géant (dossiers et liens) : compté au fil de l'eau, arrêté à la borne, sans liste en mémoire", (e1, len(lues), pic))
    for a in os.listdir(d):
        if a.startswith(("monde-20261219", "monde-20261220", "monde-20261221")):
            os.remove(d + "/" + a)
    n = n2
    agir(n, "regler", mondes={"garder": 3})
    for k in range(5):
        s.t += 10
        n.j.lancer_archive("main")
    open(d + "/photo-de-vacances.tar.gz", "w").write("x")
    open(d + "/monde-20200101-000000-auto.tar.gz.bak", "w").write("x")
    l = MO.lister(d)
    s.t -= 86400 * 400
    n.j.lancer_archive("main")
    l2 = MO.lister(d)
    s.t += 86400 * 400
    verifier("M10", len(l) == 3 and len(l2) == 3 and any(a["t"] == int(s.t - 86400 * 400) for a in l2) and "photo-de-vacances.tar.gz" in os.listdir(d) and "monde-20200101-000000-auto.tar.gz.bak" in os.listdir(d),
             "rotation : N gardées ; celle qui vient d'être faite reste, même si l'horloge a reculé ; un fichier inconnu n'est pas touché", (l, l2))
    avant = {a["nom"] for a in MO.lister(d)}
    for k in range(5):
        s.t += 10
        n.j.lancer_archive("demar")
    l = MO.lister(d)
    verifier("M10b", avant <= {a["nom"] for a in l} and [a["raison"] for a in l].count("demar") == 3, "archives des réveils : elles tournent à part et n'effacent jamais les autres", [a["raison"] for a in l])
    # noms de monde hostiles
    cas = {"../../etc": "world", "/etc": "world", "world/../..": "world", ".": "world", "..": "world", "Mon monde": "Mon monde", "x" * 65: "world", "a\\u002fb": "world", "": "world", "monde.": "world"}
    vu = {k: MO.nom_monde("level-name=%s\n" % k) for k in cas}
    verifier("M11", vu == cas and MO.nom_monde(None) == "world", "« level-name » hostile : jamais un chemin", vu)
    s, n = nouveau()
    data = s.donnees + "/minecraft/data"
    shutil.move(data + "/world", TMP + "/ailleurs")
    os.symlink(TMP + "/ailleurs", data + "/world")
    t1 = n.j.lancer_archive("main")
    os.remove(data + "/world")
    t2 = n.j.lancer_archive("main")
    verifier("M12", t1.state == t2.state == "erreur" and "Aucun monde" in t1.message and not MO.lister(n.j.dossier_mondes + "/x"), "monde remplacé par un lien, ou absent : refusé", (t1.message, t2.message))
    shutil.move(TMP + "/ailleurs", data + "/world")
    vrai, MO.OCTETS_MAX = MO.OCTETS_MAX, 1000
    t1 = n.j.lancer_archive("main")
    MO.OCTETS_MAX = vrai
    vrai, MO.FICHIERS_MAX = MO.FICHIERS_MAX, 2
    t2 = n.j.lancer_archive("main")
    MO.FICHIERS_MAX = vrai
    prof = data + "/world"
    for k in range(30):
        prof += "/p"
        os.mkdir(prof)
    t3 = n.j.lancer_archive("main")
    shutil.rmtree(data + "/world/p")
    vrai, MO.ESTIMATION_MAX_S = MO.ESTIMATION_MAX_S, -1
    t4 = n.j.lancer_archive("main")
    MO.ESTIMATION_MAX_S = vrai
    verifier("M13", [t.state for t in (t1, t2, t3, t4)] == ["erreur"] * 4 and "trop gros" in t1.message and "trop gros" in t2.message and "imbriqués" in t3.message and "trop de temps" in t4.message and not s.d.rcon,
             "monde énorme, trop de fichiers, trop profond, trop lent : refusé avant de toucher au serveur", [t.message for t in (t1, t2, t3, t4)])
    # un fichier qui rétrécit ou grandit pendant la lecture
    f = data + "/world/region/r.0.0.mca"
    vrai_addfile = tarfile.TarFile.addfile

    def pendant(self, ti, fo=None):
        if ti.name.endswith("r.0.0.mca"):
            with open(f, "r+b") as g:
                g.truncate(1000)
        if ti.name.endswith("a.dat"):
            with open(data + "/world/playerdata/a.dat", "ab") as g:
                g.write(b"z" * 5000)
        return vrai_addfile(self, ti, fo)
    tarfile.TarFile.addfile = pendant
    s.t += 60
    t = n.j.lancer_archive("main")
    tarfile.TarFile.addfile = vrai_addfile
    with tarfile.open(n.j.dossier_mondes + "/" + MO.lister(n.j.dossier_mondes)[0]["nom"]) as a:
        tailles = {m.name: m.size for m in a.getmembers()}
    verifier("M14", t.state == "ok" and tailles["world/region/r.0.0.mca"] == 300_000 and tailles["world/playerdata/a.dat"] == 6 and "world_nether/DIM-1/r.mca" in tailles, "fichier qui change de taille pendant la lecture : l'archive reste lisible", (t.message, tailles))
    n.j._archive.acquire()
    t = n.j.lancer_archive("main")
    n.j._archive.release()
    n.apps.tasks.locks.add("app:minecraft")
    e = err(agir, n, "monde_archiver")
    n.apps.tasks.locks.discard("app:minecraft")
    verifier("M15", "déjà en cours" in t.message and e == "occupe", "une seule archive à la fois, jamais pendant une autre opération sur le serveur", (t.message, e))
    # programmation
    shutil.rmtree(MO.DOSSIER)
    s, n = nouveau(heure(2026, 12, 23, 4, 0))
    agir(n, "regler", mondes={"actif": True, "heure": "04:30", "garder": 7})
    vus = []
    while s.t < heure(2026, 12, 26, 4, 0):
        tour(n, 600)
    vus = [time.strftime("%d %H:%M", time.localtime(a["t"])) for a in MO.lister(n.j.dossier_mondes)]
    verifier("M16", vus == ["25 04:30", "24 04:30", "23 04:30"] and {a["raison"] for a in MO.lister(n.j.dossier_mondes)} == {"auto"}, "chaque jour à l'heure dite, une fois", vus)
    agir(n, "regler", mondes={"frequence": "semaine", "jour": "dim"})
    while s.t < heure(2027, 1, 4, 4, 0):
        tour(n, 1800)
    vus = [time.strftime("%d %H:%M", time.localtime(a["t"])) for a in MO.lister(n.j.dossier_mondes)][:3]
    verifier("M17", vus == ["03 04:30", "27 04:30", "25 04:30"], "chaque semaine : le jour choisi", vus)
    s.t = heure(2027, 1, 10, 15)
    nb = len(MO.lister(n.j.dossier_mondes))
    tour(n, 60, 12)
    s.t = heure(2027, 1, 17, 8)
    s.d.muet = True
    tour(n, 60, 12)
    verifier("M18", len(MO.lister(n.j.dossier_mondes)) == nb and types(n).count("jeux_monde") == 1 and not n.j.status()["mondes"]["derniere"]["ok"], "tour éteinte trop longtemps : échéance sautée ; échec programmé : une alerte, un seul essai", (nb, types(n)))
    os.makedirs(TMP + "/reste")
    open(TMP + "/reste/monde-20260101-000000-auto.tar.gz.partiel", "w").write("x")
    open(TMP + "/reste/autre.partiel", "w").write("x")
    MO.nettoyer(TMP + "/reste")
    verifier("M19", os.listdir(TMP + "/reste") == ["autre.partiel"], "archive restée en plan après une coupure : retirée au démarrage du démon, elle seule")

    # ================================================================================================ U. avant une mise à jour
    shutil.rmtree(MO.DOSSIER)
    s, n = nouveau()
    n.apps.update("minecraft")
    verifier("U1", s.d.verbes() == ["pull", "up -d --remove-orphans"] and not s.d.rcon and not MO.lister(n.j.dossier_mondes), "archives éteintes : mise à jour exactement comme avant", s.d.verbes())
    s, n = nouveau()
    agir(n, "regler", mondes={"actif": True})
    ordre = []
    s.d.pendant.update({"save-on": lambda: ordre.append("archive"), "pull": lambda: ordre.append("pull")})
    t = n.apps.update("minecraft")
    verifier("U2", t.state == "ok" and ordre == ["archive", "pull"] and [a["raison"] for a in MO.lister(n.j.dossier_mondes)] == ["maj"], "archives allumées : le monde d'abord, le téléchargement ensuite", (t.message, ordre))
    s.d.cmds.clear()
    s.d.muet = True
    t = n.apps.update("minecraft")
    st = n.j.status()["mondes"]["maj_refusee"]
    n.state.set("apps_maj", {"minecraft": {"maj_disponible": True}})
    t2 = n.apps.update_all()
    verifier("U3", t.state == t2.state == "erreur" and "refusée" in t.message and "pull" not in s.d.verbes() and st and "refusée" in st["texte"] and etat_app(n) == "actif",
             "archive impossible : mise à jour refusée, rien de téléchargé, le serveur tourne toujours (« tout mettre à jour » aussi)", (t.message, t2.message, s.d.verbes()))
    t = n.apps.update("minecraft", sans_archive=True)
    s.d.muet = False
    verifier("U4", t.state == "ok" and "up -d --remove-orphans" in s.d.verbes() and n.j.status()["mondes"]["maj_refusee"] is None, "passer outre, explicitement : la mise à jour a lieu", t.message)
    agir(n, "regler", mondes={"avant_maj": False})
    s.d.rcon.clear()
    n.apps.update("minecraft")
    s2, n2 = nouveau(apps=("minecraft", "freshrss"))
    agir(n2, "regler", mondes={"actif": True})
    s2.d.rcon.clear()
    n2.apps.update("freshrss")
    verifier("U5", not s.d.rcon and not s2.d.rcon, "option éteinte, ou autre app : aucune archive")

    # pendant « tout mettre à jour », l'archive tient le verrou de l'app
    v = {}
    for nom, f in (("tout", lambda n: n.apps.update_all(["minecraft"])), ("une", lambda n: n.apps.update("minecraft"))):
        shutil.rmtree(MO.DOSSIER, ignore_errors=True)
        s, n = nouveau()
        agir(n, "regler", mondes={"actif": True})
        essai_ = []
        s.d.pendant["save-all flush"] = lambda n=n, essai_=essai_: essai_.append(err(n.apps.stop, "minecraft"))
        t = f(n)
        v[nom] = (t.state, essai_, n.apps.tasks.locks == set(), "stop" in s.d.verbes())
    s, n = nouveau()
    agir(n, "regler", mondes={"actif": True})
    n.apps.tasks.locks.add("app:minecraft")
    t = n.apps.update_all(["minecraft"])
    verifier("U6", all(x == ("ok", ["occupe"], True, False) for x in v.values()) and t.state == "erreur" and "pull" not in s.d.verbes(), "pendant l'archive, « Arrêter » attend, dans « tout mettre à jour » aussi ; app déjà occupée : refusé", (v, t.message))
    # changer VERSION ou TYPE archive d'abord
    shutil.rmtree(MO.DOSSIER, ignore_errors=True)
    s, n = nouveau()
    ordre = []
    s.d.pendant["up"] = lambda: ordre.append([a["raison"] for a in MO.lister(n.j.dossier_mondes)])
    n.apps.configure("minecraft", {"MEMORY": "3G"} if any(x["cle"] == "MEMORY" for x in n.apps.catalog["minecraft"]["reglages"]) else {})
    n.apps.configure("minecraft", {"VERSION": "1.21.4"})
    s.t += 5
    n.apps.configure("minecraft", {"TYPE": "FABRIC"})
    verifier("U7", ordre == [[], ["version"], ["version", "version"]], "changer la version ou le type archive d'abord le monde, même archives éteintes ; un autre réglage, non", ordre)
    s.vfs["/"] = (32 * 10 ** 9, 10 ** 8)
    s.d.cmds.clear()
    env = s.files["/var/lib/ydz/apps/minecraft/.env"]
    t = n.apps.configure("minecraft", {"VERSION": "1.21.8"})
    st = n.j.status()["mondes"]["maj_refusee"]
    v1 = (n.state.get("apps")["minecraft"]["reglages"]["VERSION"], s.files["/var/lib/ydz/apps/minecraft/.env"] == env, s.d.verbes())
    t2 = n.apps.configure("minecraft", {"VERSION": "1.21.8"}, sans_archive=True)
    verifier("U8", t.state == "erreur" and "rien n'a changé" in t.message and v1 == ("1.21.4", True, []) and st["reglages"] == {"VERSION": "1.21.8"} and t2.state == "ok" and n.state.get("apps")["minecraft"]["reglages"]["VERSION"] == "1.21.8"
             and n.j.status()["mondes"]["maj_refusee"] is None, "archive impossible : aucun réglage changé, dit clairement ; passer outre est explicite", (t.message, v1, st, t2.message))
    s, n = nouveau(monde=False)
    os.makedirs(s.donnees + "/minecraft/data")
    t = n.apps.configure("minecraft", {"VERSION": "1.21.4"})
    verifier("U9", t.state == "ok", "serveur neuf, sans monde : rien à archiver, réglage appliqué", t.message)

    # ================================================================================================ T. temps de jeu
    s, n = nouveau(heure(2026, 12, 23, 22, 0))
    j = n.j
    s.d.joueurs = ["Tibo", "Pixel_31"]
    tour(n, 60, 31)
    s.d.joueurs = ["Tibo"]
    tour(n, 60, 30)
    s.d.joueurs = []
    s.ecrits.clear()
    tour(n, 60, 3 * 60)
    t = {x["nom"]: x for x in j.temps.tableau()}
    verifier("T1", abs(t["Tibo"]["j7"] - 3660) <= 60 and abs(t["Pixel_31"]["j7"] - 1860) <= 60 and [x["nom"] for x in j.temps.tableau()] == ["Tibo", "Pixel_31"] and t["Tibo"]["aujourdhui"] == 0,
             "temps par joueur à la minute près, classement, « aujourd'hui » repart à minuit", t)
    nb = s.ecrits.count(JX.FICHIER_TEMPS)
    verifier("T2", nb <= 1, "personne ne joue : le SSD n'est plus écrit", nb)
    s.d.joueurs = ["Tibo"]
    s.ecrits.clear()
    tour(n, 60, 120)
    verifier("T3", s.ecrits.count(JX.FICHIER_TEMPS) <= 13, "quelqu'un joue 2 h : une écriture toutes les 10 minutes au plus", s.ecrits.count(JX.FICHIER_TEMPS))
    n.hub.arreter()
    s2, n2 = nouveau(s=s)
    verifier("T4", {x["nom"]: x["total"] for x in n2.j.temps.tableau()} == {x["nom"]: x["total"] for x in j.temps.tableau()}, "gardé à l'arrêt du démon et relu")
    T = n2.j.temps
    for k in range(200):
        s.m += 60
        T.noter(["Robot%03d" % k])
    noms = {x["nom"] for x in T.tableau()}
    s.m += 60
    T.noter(["<b>x</b>", "ab", "Tibo\n", "a" * 17])
    verifier("T5", len(T.tableau()) == JX.JOUEURS_MAX and {"Tibo", "Pixel_31"} <= noms and all(JX.RE_PSEUDO.fullmatch(x["nom"]) for x in T.tableau()), "200 pseudos de passage : 64 gardés, les habitués restent ; noms invalides ignorés", len(noms))
    avant = T.joueurs["Tibo"]["total"]
    T.noter(["Tibo"])
    s.m += 9 * 3600
    T.noter(["Tibo"])
    verifier("T6", T.joueurs["Tibo"]["total"] - avant <= 120, "trou de 9 h entre deux relevés : jamais compté comme du jeu", T.joueurs["Tibo"]["total"] - avant)
    for k in range(60):
        s.t += 86400
        s.m += 60
        T.noter(["Tibo"])
    verifier("T7", len(T.joueurs["Tibo"]["jours"]) == JX.JOURS_GARDES and len(json.dumps(T.joueurs)) < 100_000, "35 jours gardés, fichier borné", len(T.joueurs["Tibo"]["jours"]))
    s.files[JX.FICHIER_TEMPS] = json.dumps({"joueurs": {"Tibo": {"total": -5}, "Pixel_31": {"total": 60, "jours": {"x": 1, "2026-12-01": "9", "2026-12-02": 60}, "vu": "a"}, "<b>": {"total": 1}, "Ok_1": 3}})
    T2 = JX.Temps(s)
    s.files[JX.FICHIER_TEMPS] = "[[["
    verifier("T8", T2.joueurs == {"Pixel_31": {"total": 60, "vu": 0, "jours": {"2026-12-02": 60}}} and JX.Temps(s).joueurs == {}, "fichier abîmé : ce qui est bon est gardé, le reste ignoré", T2.joueurs)
    s, n = nouveau(heure(2026, 12, 23, 12))
    s.d.joueurs = ["Tibo"]
    tour(n, 60, 30)
    w = n.hub.rapport.status_semaine()
    verifier("T9", w["courante"]["jeux"][0]["nom"] == "Tibo" and w["courante"]["jeux"][0]["s"] >= 1700 and all(x["jeux"] == [] for x in w["semaines"]), "rapport de la semaine : qui a joué", w["courante"]["jeux"])

    # ================================================================================================ L. lenteur
    def lignes(l):
        return "".join("minecraft-1  | 2026-12-23T11:0%d:00.123456789Z %s\n" % (k % 10, x) for k, x in enumerate(l))
    LENT = "[12:00:00] [Server thread/WARN]: Can't keep up! Is the server overloaded? Running %dms or 60 ticks behind"
    s, n = nouveau()
    s.d.joueurs = ["Tibo"]
    s.d.logs = lignes([LENT % 3000] * 4)
    tour(n, 60, 20)
    v = [c for c in s.d.verbes() if c.startswith("logs")]
    agir(n, "regler", alertes={"lenteur": True})
    tour(n, 60, 50)
    al = [a for a in n.alertes if a["type"] == "jeux_lenteur"]
    lus = [c for c in s.d.verbes() if c.startswith("logs")]
    verifier("L1", not v and len(al) == 1 and al[0]["niveau"] == "info" and "4 retards" in al[0]["texte"] and lus == ["logs --no-color --timestamps --since 5m --tail 400"], "éteinte : journal jamais lu ; allumée : une alerte douce par heure", (al, lus))
    tour(n, 60, 30)
    verifier("L2", len([a for a in n.alertes if a["type"] == "jeux_lenteur"]) == 2, "toujours lent une heure plus tard : une seconde alerte")
    s, n = nouveau()
    agir(n, "regler", alertes={"lenteur": True})
    s.d.logs = lignes([LENT % 3000] * 4)
    tour(n, 60, 60)
    v = [c for c in s.d.verbes() if c.startswith("logs")]
    s.d.joueurs = ["Tibo"]
    s.d.logs = lignes(["[12:00:00] [Server thread/INFO]: <Tibo> " + LENT % 99999, "[12:00:00] [Server thread/INFO]: [Not Secure] <Tibo> Can't keep up! Running 99999ms or", LENT % 2100, LENT % 2100])
    tour(n, 60, 60)
    n1 = len([c for c in s.d.verbes() if c.startswith("logs")])
    verifier("L3", not v and "jeux_lenteur" not in types(n) and n1 <= 13, "personne ne joue : journal jamais lu ; phrase tapée par un joueur : pas comptée ; lu toutes les 5 minutes", (v, types(n), n1))
    verifier("L4", JX.retards(lignes(["[12:00:00 WARN]: Can't keep up! Is the server overloaded? Running 12034ms or 240 ticks behind", "\x1b[33m[12:00:00] [Server thread/WARN] [minecraft/MinecraftServer]: Can't keep up! Is the server overloaded? Running 2500ms or 50 ticks behind"])) == [12034, 2500],
             "formats de Paper et de NeoForge reconnus")

    # ================================================================================================ X. plantage
    def planter(n, etat="exited"):
        for c in n.sys.d.c.values():
            c["etat"] = etat
    s, n = nouveau()
    tour(n)
    planter(n)
    tour(n, 10, 3)
    verifier("X1", types(n) == ["app"], "option éteinte : l'alerte d'avant, inchangée", types(n))
    s, n = nouveau()
    agir(n, "regler", alertes={"plantage": True})
    tour(n)
    planter(n)
    tour(n, 10, 3)
    x1 = types(n)
    planter(n, "running")
    tour(n)
    planter(n, "restarting")
    tour(n, 10, 3)
    verifier("X2", x1 == ["jeux_serveur"] and types(n) == ["jeux_serveur"] and "s'est arrêté tout seul" in n.alertes[0]["texte"], "allumée : l'alerte dédiée remplace l'autre, une par demi-heure", n.alertes)
    s, n = nouveau()
    agir(n, "regler", alertes={"plantage": True})
    tour(n, 60, 6)
    c = next(iter(s.d.c.values()))
    c["redem"] = 1
    tour(n, 60, 12)
    x1 = [a["texte"] for a in n.alertes]
    c["redem"] = 5
    tour(n, 60, 12)
    verifier("X3", len(x1) == 1 and "a planté, puis a redémarré" in x1[0] and types(n).count("app_suivi") == 0 and len(n.alertes) == 2 and "en boucle" in n.alertes[1]["texte"], "redémarré tout seul, puis en boucle : deux alertes dédiées, aucune en double", n.alertes)
    n.alertes.clear()
    n.hub.apps_avis.dire("forge", "boucle", "minecraft", None)
    n.hub.apps_avis.dire("forge", "boucle", "pihole", None)
    verifier("X4", types(n) == ["app_suivi"], "une autre app qui boucle garde son alerte ordinaire", types(n))
    b_ = {k: NO.Limiteur.budget({"type": k, "niveau": "warn"}) for k in ("jeux_serveur", "jeux_lenteur", "jeux_monde")}
    verifier("X5", all(k in NO.IDS_TYPES and k in NO.TITRES and v == k and v in NO.Limiteur.BUDGETS for k, v in b_.items()), "types de notification déclarés, chacun son budget", b_)

    # ================================================================================================ S. Siri
    oui_ = ["démarre le serveur Minecraft", "dis Siri, lance Minecraft s'il te plaît", "allume le serveur de jeu"]
    non_ = ["ne démarre pas le serveur Minecraft", "arrête le serveur Minecraft", "est-ce que tu peux démarrer le serveur Minecraft ?", "il a dit de démarrer le serveur Minecraft", "démarre le serveur Minecraft et la musique",
            "démarre le serveur", "redémarre le serveur Minecraft", "démarre le serveur Minecraft dans dix minutes", "surtout ne lance pas Minecraft", "expulse Tibo du serveur Minecraft"]
    verifier("S1", all(intentions(x) == [("jeu_demarrer", {})] for x in oui_) and not any(("jeu_demarrer", {}) in intentions(x) for x in non_), "phrases : forme complète seulement, le doute ne fait rien", [intentions(x) for x in non_])
    s, n = nouveau()
    rc = n.hub.raccourcis
    defaut = {p["id"]: p["defaut"] for p in rc.status()["permissions"]}
    sans, avec = rc.creer({"nom": "a", "permissions": ["parler", "etat"]})["jeton"], rc.creer({"nom": "b", "permissions": ["parler", "jeux"]})["jeton"]
    az = lambda jeton: rc.controler("Bearer " + jeton, "x", {"client": "t"})       # noqa: E731
    n.apps.stop("minecraft")
    tour(n)
    s.d.cmds.clear()
    e1 = err(rc.route, "jeu_demarrer", {}, {"raccourci": az(sans)})
    p1 = rc.route("parler", {"texte": oui_[0]}, {"raccourci": az(sans)})
    v = s.d.verbes()
    p2 = rc.route("parler", {"texte": oui_[0]}, {"raccourci": az(avec)})
    v2 = s.d.verbes()
    e2 = err(rc.route, "jeu_demarrer", {}, {"raccourci": az(avec)})
    s.m += 61
    tour(n)
    p3 = rc.route("jeu_demarrer", {}, {"raccourci": az(avec)})
    e3 = err(rc.route, "jeu_demarrer", {"app": "pihole"}, {"raccourci": az(avec)})
    verifier("S2", defaut["jeux"] is False and e1 == "non_permis" and not p1["ok"] and not v and p2["ok"] and v2 == ["up -d"] and e2 == "trop_vite" and "tourne déjà" in p3["texte"] and e3 == "champ" and s.d.verbes() == ["up -d"],
             "permission dédiée décochée ; ne sait que démarrer Minecraft ; une demande par minute", (defaut["jeux"], e1, p1, v, p2, v2, e2, p3, e3))

    # ================================================================================================ N. routes et niveaux
    s, n = nouveau()
    hub = n.hub
    s.d.joueurs = ["Tibo"]
    tour(n, 60, 3)
    port = port_libre()
    srv = serve(n, port, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    srv = getattr(srv, "serveur", srv)
    B = "http://127.0.0.1:%d" % port

    def http(m, route, corps=None, h=None):
        rq = urllib.request.Request(B + route, method=m, data=None if corps is None else json.dumps(corps).encode(), headers=dict(h or {}, **{"Content-Type": "application/json"}))
        try:
            with urllib.request.urlopen(rq, timeout=20) as r_:
                return r_.status, json.loads(r_.read().decode() or "{}")
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read().decode() or "{}")
    ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
    a0 = http("POST", "/api/jeux", {"action": "expulser", "joueur": "Tibo"}, ECRAN)
    http("POST", "/api/auth/pin", {"pin": PIN}, ECRAN)
    J = {"Authorization": "Bearer " + http("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
    niveaux = {(m_, rx.pattern.strip("^$")): (a_, h_) for m_, rx, a_, h_, _ in ROUTES}
    verifier("N1", niveaux[("GET", "/api/jeux")] == ("lecture", True) and niveaux[("POST", "/api/jeux")] == ("action", True), "niveaux explicites")
    DOUX = {"dire": {"texte": "coucou"}, "joueurs": {}, "sauver": {}}
    DUR = {"heure": {"valeur": "jour"}, "meteo": {"valeur": "clair"}, "expulser": {"joueur": "Tibo"}, "liste_ajouter": {"joueur": "Tibo"}, "liste_retirer": {"joueur": "Tibo"},
           "liste_activer": {"actif": False}, "monde_archiver": {}, "figer": {"version": "1.21.1"}, "regler": {"alertes": {"lenteur": False}}}
    verifier("N2", set(DOUX) | set(DUR) == set(JX.ACTIONS), "toutes les actions sont essayées ici")

    def codes(l, h):
        out = {}
        for a, k in l.items():
            for d_ in (hub.jeux.debit, hub.jeux.debit_console, hub.jeux.debit_total, hub.jeux.debit_sauver):
                d_.vus.clear()
            out[a] = http("POST", "/api/jeux", dict(k, action=a), h)[0]
        return out
    jeton = {"Authorization": "Bearer " + hub.raccourcis.creer({"nom": "n", "permissions": ["jeux", "parler", "etat"]})["jeton"]}
    s.d.rcon.clear()
    r = [codes(dict(DOUX, **DUR), h) for h in (None, jeton, dict(ECRAN, **{"X-Forwarded-For": "1.2.3.4"}))]
    g = [http("GET", "/api/jeux", None, h)[0] for h in (None, jeton)]
    verifier("N3", all(set(x.values()) == {401} for x in r) and g == [401, 401] and not s.d.rcon, "sans session, avec un jeton Siri, par un relais : tout est refusé", (r, g))
    e_doux, e_dur = codes(DOUX, ECRAN), {a: http("POST", "/api/jeux", dict(k, action=a), ECRAN) for a, k in DUR.items()}
    verifier("N4", a0[0] == 403 and a0[1]["code"] == "pin_non_defini" and set(e_doux.values()) == {200} and all(c == 401 and x["code"] == "pin_requis" and x["preuve_forte"] for c, x in e_dur.values()),
             "écran de la tour : message, joueurs, enregistrer ; le reste demande le code, même avant qu'il soit choisi", (a0, e_doux, {a: x[0] for a, x in e_dur.items()}))
    verifier("N5", set(codes(DOUX, J).values()) == {200} and set(codes(DUR, J).values()) == {200}, "session PIN : tout marche")
    x1 = http("POST", "/api/apps/minecraft/mettre-a-jour", {"noeud": "forge", "sans_archive": True}, ECRAN)
    x2 = http("POST", "/api/agent/apps/minecraft/mettre-a-jour", {"sans_archive": True}, ECRAN)
    x3 = http("POST", "/api/apps/minecraft/mettre-a-jour", {"noeud": "forge", "sans_archive": True}, J)
    x4 = [http("POST", u, dict(c_, reglages={"VERSION": "1.21.1"}, sans_archive=True), ECRAN)[0] for u, c_ in (("/api/apps/minecraft/reglages", {"noeud": "forge"}), ("/api/agent/apps/minecraft/reglages", {}))]
    verifier("N6", x4 == [401, 401] and x1[0] == x2[0] == 401 and x3[0] == 200, "passer outre l'archive avant mise à jour : preuve forte, sur les deux routes", (x1, x2, x3[0]))
    st = http("GET", "/api/jeux", None, J)[1]
    ad = {a["genre"]: a["adresse"] for a in st["serveurs"][0]["adresses"]}
    hub.acces.st = {"etat": "Running", "ip": "100.64.1.2", "nom_dns": "forge.x.ts.net"}
    n.state.set("visiteur_adresses", {"minecraft": "mc.exemple.fr"})
    ad2 = {a["genre"]: a["adresse"] for a in hub.jeux.serveurs()[0]["adresses"]}
    n.state.set("visiteur_adresses", {"minecraft": "<b>x"})
    ad3 = {a["genre"]: a["adresse"] for a in hub.jeux.serveurs()[0]["adresses"]}
    verifier("N7", ad == {"maison": "192.168.1.20", "nom": "forge.local"} and ad2 == dict(ad, tailscale="100.64.1.2", internet="mc.exemple.fr") and "internet" not in ad3 and st["serveurs"][0]["type"] == "Paper"
             and st["serveurs"][0]["version"] == "Paper 1.21.1", "adresses à donner : maison, .local, Tailscale si elle existe, Internet si Justin l'a écrite", (ad, ad2, ad3))
    pub = json.dumps(visiteur.etat_public(hub), ensure_ascii=False)
    CLES = {"nom", "jeu", "en_ligne", "adresse", "joueurs", "max", "motd"}
    plein = http("GET", "/api/etat", None, ECRAN)[1]
    http("POST", "/api/invites", {"duree": "2h"}, ECRAN)
    s.d.rcon.clear()
    inv = codes(dict(DOUX, **DUR), ECRAN)
    inv_g = http("GET", "/api/jeux", None, ECRAN)[0]
    inv_d = http("POST", "/api/apps/minecraft/demarrer", {}, ECRAN)[0]
    red = http("GET", "/api/etat", None, ECRAN)[1]
    tele = http("POST", "/api/ecran-vivant", {"action": "tele", "commande": "page", "page": "jeux"}, J)[1].get("code")
    verifier("N8", "Tibo" not in pub and "192.168" not in pub and all(set(x) == CLES for x in visiteur.etat_public(hub)["jeux"]), "espace visiteurs : exactement les mêmes champs qu'avant", pub)
    verifier("N9", set(plein["jeux"]) == {"r", "ids"} and "Tibo" not in json.dumps(plein["jeux"]) and "jeux" not in red and "Tibo" not in json.dumps(red) and set(inv.values()) == {403} and inv_g == inv_d == 403 and tele == "invites" and not s.d.rcon,
             "mode Invités : ni lecture, ni action, ni page des serveurs de jeu", (inv, inv_g, inv_d, tele))
    http("POST", "/api/invites", {"quitter": True}, J)
    np_ = nouveau(role="vault")[1]
    pair = {np_._dispatch(m_, "/api/jeux", {}, {"action": "sauver"}, {"local": True, "sig": True, "client": "x"})[0] for m_ in ("GET", "POST")}
    verifier("N10", pair == {404} and np_.apps.avant_commande is None, "nœud pair : ces routes n'existent pas, aucun crochet posé", pair)
    jo = json.dumps(hub.activite.liste(400), ensure_ascii=False)
    verifier("N11", "coucou" not in jo and "Message envoyé dans le jeu" in jo and "Joueur expulsé" in jo and "Témoin-RCON" not in jo, "journal d'activité : libellés fixes, ni message ni pseudo choisi")
    g1 = http("GET", "/api/jeux", None, ECRAN)[1]
    r1 = hub.snapshot(n.status())["jeux"]["r"]
    s.d.joueurs = ["Tibo", "Alex"]
    hub.minecraft.mesurer(lambda ip, port: statut(s))
    r2 = hub.snapshot(n.status())["jeux"]["r"]
    verifier("N12", len(json.dumps(plein["jeux"])) < 60 and g1["revision"] == r1 != r2, "bloc de l'état : une révision et les identifiants (il part toutes les 2 s) ; elle change quand un joueur arrive", (plein["jeux"], g1["revision"], r1, r2))
    ag = hub.agenda_tour.liste()
    hub.jeux.regler({"action": "regler", "redemarrage": {"actif": True}, "mondes": {"actif": True}})
    ag2 = [t_["nom"] for t_ in hub.agenda_tour.liste()["taches"]]
    verifier("N13", not ag["illisibles"] and "Archive du monde Minecraft" in ag2 and "Redémarrage du serveur Minecraft" in ag2, "« Ce que la tour va faire » : les tâches programmées y sont", (ag["illisibles"], ag2))
    compose = open(BASE + "/apps/minecraft/compose.yml").read()
    verifier("N14", "25575" not in compose and "RCON" not in compose.upper().replace("RCON-CLI", ""), "fichier d'installation inchangé : le port RCON n'est jamais publié")

    # ================================================================================================ O. serveur sur un autre Pi
    s, n = nouveau(apps=("crafty",))
    pair_ = {"nom": "vault", "en_ligne": True, "connu": True, "verifie": True, "cle_invalide": False, "vu_il_y_a": 0, "etat": "ok", "alertes": [], "taches": [], "role": "vault", "nom_affiche": "VAULT", "numero": 2, "ip": "192.168.1.21", "disques": [], "docker": {"dispo": True, "conteneurs": []},
             "apps": [{"id": "minecraft", "etat": "arrete", "reglages": {"TYPE": "<b>"}, "maitrise": None}, {"id": "romm", "etat": "actif"}]}
    vrais = n.hub.nodes
    n.hub.nodes = lambda own: vrais(own)[:1] + [pair_]
    ordres = []
    n.hub.agent = lambda *a, **k: ordres.append(a[:3]) or {"ok": True}
    agir(n, "regler", **dict(TOUT, mondes={"actif": True}, redemarrage={"actif": True}))
    n.j.ecouter, n.j.port_jeu = True, port_libre()
    tour(n, 60, 40)
    l = {x["id"]: x for x in n.j.serveurs()}
    e = [err(agir, n, a, **k) for a, k in dict(DOUX, **DUR).items() if a != "regler"]
    verifier("O1", set(l) == {"minecraft", "crafty"} and l["minecraft"]["local"] is False and l["minecraft"]["adresses"][0]["adresse"] == "192.168.1.21" and l["crafty"]["adresses"][0]["adresse"] == "192.168.1.20:25500"
             and l["minecraft"]["type"] is None, "liste : serveurs de tous les Pi, adresse avec le port quand il le faut, « romm » n'est pas un serveur de jeu", l)
    verifier("O2", set(e) == {"pas_local"} and not s.d.rcon and not s.d.verbes() and n.j.ecoute is None and not ordres, "commandes, liste blanche, archives, arrêt et écoute : jamais sur un autre Pi, et c'est dit", (e, ordres))
    n.j.demarrer("x")
    verifier("O3", ordres == [("vault", "POST", "/api/agent/apps/minecraft/demarrer")], "démarrer passe par l'ordre signé qui existe déjà", ordres)
    # un pair hostile ne fait tomber ni la page, ni Siri, ni le réveil du serveur local, et ne remplit pas le classement
    NOMS = {"players": {"online": 3, "max": 20, "sample": [{"name": x} for x in ("Alex", "admin_x", "Notch")]}, "version": {"name": "1.21"}}
    s, n = nouveau(apps=("pihole",))
    vrais1 = n.hub.nodes
    n.hub.nodes = lambda own: vrais1(own)[:1] + [dict(pair_, apps=[{"id": "minecraft", "etat": "actif"}])]
    for _ in range(20):
        s.t, s.m = s.t + 60, s.m + 60
        n.hub.minecraft.mesurer(lambda ip, port: NOMS)
        n.tick()
    v = n.j.temps.tableau()
    verifier("O4", v == [] and n.j.serveurs()[0]["joueurs"] == 3, "joueurs d'un autre Pi : affichés, jamais comptés dans le classement de la tour", v)
    TORDUS = [[{"id": "minecraft", "etat": "arrete", "reglages": {"TYPE": {"a": 1}}}], [{"id": "minecraft", "maitrise": {"horaire": "x"}}], [{"id": "minecraft", "maitrise": "x", "reglages": [1]}], [{"id": ["minecraft"]}, 3, None, "x"], {"a": 1}, "x", 7, None,
              [{"id": "minecraft", "etat": {"x": 1}}] * 5000, [{"id": "crafty", "reglages": {"TYPE": ["x"]}, "maitrise": {"horaire": {"fermee": "oui"}}}]]
    s, n = endormi()
    vrais2 = n.hub.nodes
    v = []
    for apps_ in TORDUS:
        n.hub.nodes = lambda own, apps_=apps_: vrais2(own)[:1] + [dict(pair_, nom="aaa", apps=apps_)]
        try:
            l = n.j.serveurs()
            n.j.status()
            n.hub.minecraft.mesurer(lambda ip, port: statut(s))
            v.append((len(l) <= 2, l[0]["local"], n.j.resume(n.hub.nodes(n.status())) is not None, n.hub.minecraft.etat["noeud"]))
        except Exception as ex:           # noqa: BLE001
            v.append(repr(ex))
    ordres.clear()
    n.hub.agent = lambda *a, **k: ordres.append(a[:3]) or {"ok": True}
    n.hub.nodes = lambda own: [dict(pair_, nom="aaa", apps=TORDUS[0])] + vrais2(own)[:1]
    n.j.demarrer("x")
    v2 = frapper(n, "Tibo")
    verifier("O5", all(x == (True, True, True, "forge") for x in v) and ordres == [("forge", "POST", "/api/agent/apps/minecraft/demarrer")] and v2 and etat_app(n) == "actif",
             "état mal formé d'un autre Pi : page, bloc de l'état, Siri et réveil du serveur de la tour tiennent", (v, ordres, v2))
finally:
    if srv is not None:
        srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)%s" % (len(echecs), " : " + ", ".join(echecs) if echecs else ""))
sys.exit(1 if echecs else 0)

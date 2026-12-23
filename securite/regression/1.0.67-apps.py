#!/usr/bin/env python3
"""Régression 1.0.67 — « Apps maîtrisées ».

    python3 securite/regression/1.0.67-apps.py [dossier src]

Démon simulé EN MÉMOIRE (horloge fausse, serveur HTTP sur un port libre, jamais ydzd --sim), avec un faux Docker qui tient
de vrais conteneurs (identifiant, processus, groupe de contrôle, compteurs, redémarrages). Sections :
  Z. rien ne change par défaut : les 135 apps, mêmes commandes Docker qu'en 1.0.66 ;
  L. limites ; H. horaires ; D. données par app ; J. journal ; S. suspension ; T. santé, boucle ; G. sélection ;
  P. permissions ; Y. lecteur YAML ; A67-NN. un cas par constat de l'audit ; R. niveaux d'accès des nouvelles routes.
"""
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

os.environ["TZ"] = "Europe/Paris"
time.tzset()
ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1067-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import apps as AP               # noqa: E402
from ydz import appsmesures as AM        # noqa: E402
from ydz import config                   # noqa: E402
from ydz import maitrise as MA           # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import montages as MT           # noqa: E402
from ydz import paquet as PQ             # noqa: E402
from ydz import permissions as PM        # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz import yamlmini as Y            # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import ROUTES, Node        # noqa: E402
from ydz.notifs import Limiteur          # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import Res, System       # noqa: E402

MJ.DOSSIER = os.path.join(TMP, "maj")
os.makedirs(MJ.DOSSIER)
PQ.JOURNAL, PQ.SAUVEGARDES = os.path.join(TMP, "paquets.log"), os.path.join(TMP, "sv")
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
PIN = "482915"
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-5s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, "" if ok or detail == "" else " — " + str(detail)[:1500]), flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h, mi=0, s=0):
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


class Docker:
    """Faux Docker : une app = un conteneur par service. `panne(app)` décide du comportement au démarrage."""

    def __init__(self, s):
        self.s, self.c, self.cmds, self.n = s, {}, [], 0
        self.casse = {}              # app -> "oom" | "boucle" | "refus" : tant qu'elle a une limite
        self.toujours = set()        # apps cassées même sans limite
        self.logs = ""
        self.echec = set()           # (app, verbe) qui échoue
        self.sans_effet = False      # Docker « oublie » les limites (surcharge ignorée)
        self.reseau = {}

    def cree(self, app, service="x", etat="running", redem=0):
        self.n += 1
        c = {"id": "%064x" % (0xabc000 + self.n), "app": app, "nom": "ydz-%s-%s-1" % (app, service), "etat": etat, "redem": redem, "oom": False,
             "code": 0, "debut": self.s.t, "pid": 5000 + self.n, "rx": 0, "tx": 0, "us": 0, "mem": 100 * 2 ** 20, "limites": None}
        self.c[c["nom"]] = c
        f = self.s.files
        g = "/system.slice/docker-%s.scope" % c["id"]
        # le numéro de processus suit le conteneur : lu au moment de la lecture
        c["g"] = g
        f["/sys/fs/cgroup%s/cpu.stat" % g] = lambda: "usage_usec %d\nuser_usec 1\n" % c["us"]
        f["/sys/fs/cgroup%s/memory.current" % g] = lambda: "%d\n" % (c["mem"] + 5 * 2 ** 20)
        f["/sys/fs/cgroup%s/memory.stat" % g] = "anon 1\ninactive_file %d\n" % (5 * 2 ** 20)
        self._proc(c)
        return c

    def _proc(self, c):
        f = self.s.files
        f["/proc/%d/cgroup" % c["pid"]] = "0::%s\n" % c["g"]
        f["/proc/%d/net/dev" % c["pid"]] = lambda: ("Inter-|\n face |\n    lo: 999999 1 0 0 0 0 0 0 999999 1 0 0 0 0 0 0\n  eth0: %d 1 0 0 0 0 0 0 %d 1 0 0 0 0 0 0\n"
                                                    "  tun0: 777 1 0 0 0 0 0 0 777 1 0 0 0 0 0 0\n" % (c["rx"], c["tx"]))

    def redemarre(self, c, tout_seul=True):
        """Le conteneur redémarre : nouveau processus, compteurs à zéro."""
        for x in ("cgroup", "net/dev"):
            self.s.files.pop("/proc/%d/%s" % (c["pid"], x), None)
        self.n += 1
        c.update(pid=5000 + self.n, rx=0, tx=0, us=0, debut=self.s.t, etat="running", redem=c["redem"] + 1 if tout_seul else 0)
        self._proc(c)

    def app(self, app):
        return [c for c in self.c.values() if c["app"] == app]

    def __call__(self, argv, entree=None):
        argv = list(argv)
        self.cmds.append(argv)
        s = self.s
        if argv[1:3] == ["compose", "version"]:
            return "2.26.1\n"
        if argv[1:3] == ["image", "inspect"]:
            return "100000000\n" if "{{.Size}}" in argv else ""
        if argv[1] == "ps":
            def statut(c):
                d = s.t - c["debut"]
                return {"running": "Up %d seconds" % d if d < 60 else "Up 3 hours", "paused": "Up 3 hours (Paused)", "restarting": "Restarting (1) 3 seconds ago"}.get(c["etat"], "Exited (0) 2 hours ago")
            return "".join(json.dumps({"ID": c["id"], "Names": c["nom"], "Image": "x", "State": c["etat"], "Status": statut(c),
                                       "Labels": "com.docker.compose.project=ydz-" + c["app"]}) + "\n" for c in self.c.values())
        if argv[1] == "inspect":
            out = []
            for c in self.c.values():
                if c["id"] in argv:
                    nano = re.search(r'cpus: "?([\d.]+)', c["limites"] or "")
                    mem = re.search(r'(?:mem_limit: |memory: ")(\d+)', c["limites"] or "")
                    out.append(json.dumps({"id": c["id"], "pid": c["pid"] if c["etat"] in ("running", "paused") else 0,
                                           "debut": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(c["debut"])) + ".123456789Z", "redem": c["redem"], "oom": c["oom"],
                                           "etat": c["etat"], "code": c["code"], "reseau": self.reseau.get(c["app"], "ydz-%s_default" % c["app"]),
                                           "politique": "no" if "init-droits" in c["nom"] else "unless-stopped", "nano": int(float(nano.group(1)) * 1e9) if nano and not self.sans_effet else 0,
                                           "memoire": int(mem.group(1)) if mem and not self.sans_effet else 0}))
            return "\n".join(out) + "\n"
        if argv[1] != "compose" or "-p" not in argv:
            return ""
        app = argv[argv.index("-p") + 1][4:]
        verbe = next((a for a in argv[argv.index("--env-file") + 2:]), "")
        if (app, verbe) in self.echec:
            return Res(1, "", "Error response from daemon: panne simulée")
        cs = self.app(app)
        fichiers = [argv[i + 1] for i, a in enumerate(argv) if a == "-f"]
        limites = s.read(fichiers[1]) if len(fichiers) > 1 else None
        if verbe == "config":
            return "x/%s:latest\n" % app
        if verbe == "ps":
            return "".join(c["id"] + "\n" for c in cs)
        if verbe == "logs":
            return self.logs
        if verbe == "up":
            services = PM.services(s.read(fichiers[0]) or "") or {"x": {}}
            if not cs:
                cs = [self.cree(app, k, "created") for k in services]
            for c in cs:
                if c["limites"] != limites or "--no-start" in argv:
                    c.update(limites=limites, etat="created", redem=0, oom=False)
                if "--no-start" not in argv:
                    if c["etat"] == "paused":
                        return Res(1, "", "cannot start a paused container, try unpause instead")
                    if c["etat"] != "running":
                        self.redemarre(c, False)
                    if "init-droits" in c["nom"]:                    # service « une fois » : fini, code 0
                        c.update(etat="exited", code=0)
                        continue
                    mal = self.casse.get(app) if limites or app in self.toujours else None
                    if mal == "refus":
                        c["etat"] = "created"
                        return Res(1, "", "Error response from daemon: Range of CPUs is from 0.01 to 4.00")
                    if mal == "oom":
                        c.update(oom=True, code=137, etat="restarting", redem=1)
                    if mal == "boucle":
                        c.update(code=1, etat="restarting", redem=5)
        if verbe in ("stop", "restart") and any(c["etat"] == "paused" for c in cs):
            return Res(1, "", "Container is paused. Unpause the container before stopping")
        for c in cs:
            if verbe == "stop":
                c["etat"] = "exited"
            if verbe == "restart":
                self.redemarre(c, False)
            if verbe == "pause":
                c["etat"] = "paused"
            if verbe == "unpause":
                if c["etat"] != "paused":
                    return Res(1, "", "is not paused")
                c["etat"] = "running"
        if verbe == "down":
            for c in cs:
                del self.c[c["nom"]]
        return ""

    def verbes(self, app=None):
        """Verbes Compose lancés (sans les lectures)."""
        return [" ".join(a[a.index("--env-file") + 2:]) for a in self.cmds if a[1] == "compose" and "--env-file" in a
                and (app is None or a[a.index("-p") + 1] == "ydz-" + app) and a[a.index("--env-file") + 2] not in ("ps", "config")]


def nouveau(apps=("minecraft",), t=None, s=None, nom="forge", conf="noeuds=forge\nrole=forge\n", vide=False):
    """Un démon simulé, tâches synchrones. Avec `s` : le même système (redémarrage du démon)."""
    if s is None:
        s = SimSystem(nom, BASE)
        s.t, s.m = t or heure(2026, 12, 23, 12), 5000.0
        s.now, s.monotonic = (lambda: s.t), (lambda: s.m)

        def dormir(x):
            s.t += x
            s.m += x
        s.sleep = dormir
        s.files["/etc/ydz/ydz.conf"] = conf
        s.d = Docker(s)
        s._cmd_docker = s.d
        s.containers.clear()
        st = json.loads(s.files["/var/lib/ydz/etat.json"])
        st["apps"] = {}
        s.files["/var/lib/ydz/etat.json"] = json.dumps(st)
        for a in apps:
            st["apps"][a] = {"reglages": {}, "donnees": "/var/lib/ydz/donnees/" + a, "installe_le": int(s.t) - 9 * 86400}
            texte = open("%s/apps/%s/compose.yml" % (BASE, a)).read()
            s.files["/var/lib/ydz/apps/%s/compose.yml" % a], s.files["/var/lib/ydz/apps/%s/.env" % a] = texte, "YDZ_DATA='/var/lib/ydz/donnees/%s'\n" % a
            for k in PM.services(texte):
                c = s.d.cree(a, k)
                c["debut"] -= 7200
        s.files["/var/lib/ydz/etat.json"] = json.dumps(st)
    n = Node(s, config.Config(*config.parse_conf(conf)), BASE, sync_tasks=True)
    n.local.open = False
    n.alertes = []
    if n.hub:
        n.hub.fan.hottest = 50.0
        n.hub.notifs.reglages()
        n.hub.relais.append(n.alertes.append)
    n.maj = n.apps.maitrise
    tour(n, 0)
    s.d.cmds.clear()
    return s, n


def tour(n, sec=2, fois=1, pas=None):
    """`fois` tours de boucle, `sec` secondes chacun, avec un docker ps frais."""
    for _ in range(fois):
        n.sys.t += sec
        n.sys.m += sec
        n.collector.refresh_docker()
        n.tick()


def code(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return e


def etat(n, app="minecraft"):
    return next(a for a in n.apps.list(n._raw["docker"]["conteneurs"]) if a["id"] == app)


def auto(n):
    return [e["texte"] for e in n.hub.activite.liste(200, "auto")][::-1]


LIM = "/var/lib/ydz/apps/minecraft/limites.yml"
try:
    # ================================================================================================ Z. rien ne change par défaut
    CAT = sorted(x for x in os.listdir(BASE + "/apps") if os.path.isfile("%s/apps/%s/app.json" % (BASE, x)))
    s, n = nouveau(())
    ecarts, vrai_check = [], AP.check_settings
    for a in CAT:
        d = "/var/lib/ydz/apps/" + a
        pre = ["docker", "compose", "-p", "ydz-" + a, "--project-directory", d, "-f", d + "/compose.yml", "--env-file", d + "/.env"]
        regl = {r["cle"]: str(r.get("defaut") or "") for r in n.apps.catalog[a]["reglages"]}
        AP.check_settings = lambda app, given, previous=None: dict(regl)
        # suite exacte de la 1.0.66 : installer, régler, arrêter, démarrer, redémarrer, mettre à jour, tout mettre à jour, désinstaller
        maj = ["config --images", "@taille", "config --images", "pull", "up -d --remove-orphans"]
        attendu = [["pull", "up -d --remove-orphans"], ["up -d --remove-orphans"], ["stop"], ["up -d"], ["restart"], maj, maj[:2] + maj, ["down --remove-orphans --volumes"]]
        for i, f in enumerate((lambda: n.apps.install(a), lambda: n.apps.configure(a, {}), lambda: n.apps.stop(a), lambda: n.apps.start(a), lambda: n.apps.restart(a),
                               lambda: n.apps.update(a), lambda: n.apps.update_all(), lambda: n.apps.uninstall(a))):
            if i == 6:
                n.state.set("apps_maj", {a: {"maj_disponible": True}})
            s.d.cmds.clear()
            t = f()
            vu = [c for c in s.d.cmds if c[1] not in ("info",) and c[1:3] != ["compose", "version"] and not (c[1:3] == ["image", "inspect"] and "{{.Size}}" not in c)]
            veut = [["docker", "image", "inspect", "--format", "{{.Size}}", "x/%s:latest" % a] if x == "@taille" else pre + x.split() for x in attendu[i]]
            if t.state != "ok" or vu != veut:
                ecarts.append((a, i, t.message, vu, veut))
            tour(n, 2)
    AP.check_settings = vrai_check
    verifier("Z1", len(CAT) == 135 and not ecarts, "135 apps du catalogue, 8 opérations chacune : exactement les commandes Docker de la 1.0.66", ecarts[:1])
    verifier("Z2", n.state.get("apps_maitrise") in (None, {}) and not [k for k in s.files if k.endswith("limites.yml")] and not [a for a in n.alertes if a["type"] in ("app", "app_suivi")],
             "aucun réglage, aucun fichier de limite, aucune alerte")
    s, n = nouveau(("minecraft", "jellyfin", "pihole", "immich"))
    tour(n, 30, 240)
    verifier("Z3", not s.d.verbes() and all(a["etat"] == "actif" and a["maitrise"] is None for a in n.apps.list(n._raw["docker"]["conteneurs"]))
             and all(c[1] in ("ps", "inspect") for c in s.d.cmds), "2 heures de boucle avec 4 apps : aucune commande sur les apps (docker ps et inspect seulement)", s.d.verbes())
    nb = sum(1 for c in s.d.cmds if c[1] == "inspect")
    verifier("Z4", nb <= 26, "docker inspect : une commande pour tous les conteneurs, au plus toutes les 5 minutes", nb)

    # ================================================================================================ L. limites
    s, n = nouveau(("minecraft", "mealie", "freshrss"))
    m = n.maj
    e = [code(m.regler_limites, "minecraft", c, r) for c, r in ((4, None), (0.7, None), ("1", None), (True, None), (None, 300), (None, "512"), (None, 512.0), (-1, None), ([1], None), ({}, None), (float("nan"), None))]
    verifier("L1", all(x is not None and x.status == 400 for x in e) and not s.d.verbes() and LIM not in s.files, "liste fermée : toute autre valeur refusée, rien de lancé", [x and x.status for x in e])
    t = m.regler_limites("freshrss", 1, 512)
    lf = "/var/lib/ydz/apps/freshrss/limites.yml"
    verifier("L2", t.state == "ok" and s.files[lf] == "# Écrit par YDZ OS (limites choisies dans la fiche de l'app). Ne pas modifier : refait avant chaque commande.\nservices:\n"
             '  "freshrss":\n    cpus: 1.0\n    mem_limit: 536870912\n' and s.d.verbes() == ["up -d --remove-orphans"], "surcharge exacte, une seule recréation", (t.message, s.files.get(lf), s.d.verbes()))
    up = next(c for c in s.d.cmds if "up" in c)
    verifier("L3", up[up.index("-f"):up.index("up")] == ["-f", "/var/lib/ydz/apps/freshrss/compose.yml", "-f", lf, "--env-file", "/var/lib/ydz/apps/freshrss/.env"]
             and s.files["/var/lib/ydz/apps/freshrss/compose.yml"] == open(BASE + "/apps/freshrss/compose.yml").read(), "second « -f » ; le compose du catalogue n'est pas touché", up)
    tour(n)
    r = etat(n, "freshrss")["maitrise"]
    verifier("L4", r["cpu"] == 1.0 and r["memoire"] == 512 and etat(n, "freshrss")["etat"] == "actif", "publiée dans l'état du nœud", r)
    e1 = code(m.regler_limites, "minecraft", None, 1024)
    n.state.set("apps", dict(n.state.get("apps"), minecraft=dict(n.state.get("apps")["minecraft"], reglages={"MEMOIRE": "4G"})))
    e2, o = code(m.regler_limites, "minecraft", None, 4096), m.options("minecraft")
    verifier("L5", e1.status == 409 and "environ 3 Go" in e1.message and e2.status == 409 and "4 Go" in e2.message and o["memoire"] == [8192] and o["plancher"] == 5120,
             "mémoire sous le besoin de l'app refusée (catalogue, puis mémoire réglée du serveur Java + 1 Go)", (e1.message, e2 and e2.message, o))
    s.files["/sys/fs/cgroup/cgroup.controllers"] = "cpuset cpu io pids\n"
    e3 = code(m.regler_limites, "minecraft", None, 8192)
    verifier("L6", e3.status == 409 and "cgroup_enable=memory" in e3.message and m.options("minecraft")["noyau_memoire"] is False and code(m.regler_limites, "minecraft", 2, None) is None,
             "noyau sans limite de mémoire (Raspberry Pi OS d'origine) : dit clairement ; le processeur, lui, se limite", e3 and e3.message)
    s.files["/sys/fs/cgroup/cgroup.controllers"] = "cpuset cpu io memory pids\n"
    # mealie : le catalogue limite déjà à 1000 Mo par « deploy »
    m.regler_limites("mealie", 0.5, 2048)
    x = Y.lire(s.files["/var/lib/ydz/apps/mealie/limites.yml"])["services"]["mealie"]
    verifier("L7", x == {"deploy": {"resources": {"limits": {"cpus": "0.5", "memory": str(1000 * 2 ** 20)}}}}, "app déjà limitée par le catalogue : même forme, et jamais une limite plus haute", x)
    # conservée à la mise à jour, aux réglages, au redémarrage ; refaite si le fichier a été modifié
    s.files[lf] = "services: {freshrss: {privileged: true}}\n"
    s.d.cmds.clear()
    res = [n.apps.update("freshrss").state, n.apps.configure("freshrss", {}).state, n.apps.restart("freshrss").state]
    verifier("L8", res == ["ok"] * 3 and all("-f" in c and lf in c for c in s.d.cmds if c[1] == "compose" and "--env-file" in c) and "privileged" not in s.files[lf]
             and m.fiche("freshrss")["cpu"] == 1, "mise à jour, réglages, redémarrage : limite gardée ; fichier modifié à la main : refait avant la commande", res)
    # l'app ne tient pas
    for cas, mot in (("oom", "pas assez de mémoire"), ("boucle", "ne tenait pas avec sa limite (elle redémarrait sans cesse)"), ("refus", "par précaution (Docker a échoué deux fois")):
        s, n = nouveau(("freshrss",))
        s.d.casse["freshrss"] = cas
        t0 = s.m
        t = n.maj.regler_limites("freshrss", 0.5, 512)
        tour(n)
        al = [a for a in n.alertes if a["type"] == "app_suivi"]
        verifier("L9" + cas[0], t.state == "erreur" and "relancée sans elle" in t.message and lf not in s.files and n.maj.fiche("freshrss")["cpu"] is None
                 and etat(n, "freshrss")["etat"] == "actif" and s.d.verbes()[-1].startswith("up -d") and len(al) == 1 and mot in al[0]["texte"] and al[0]["niveau"] == "warn"
                 and not [a for a in n.alertes if a["type"] == "app"] and s.m - t0 <= 100,
                 "l'app ne tient pas (%s) : limite retirée, app relancée sans elle, une alerte qui l'explique" % cas, (t.message, s.d.verbes(), n.alertes, etat(n, "freshrss")["etat"]))
    # plus tard : manque de mémoire en marche
    s, n = nouveau(("freshrss",))
    n.maj.regler_limites("freshrss", None, 512)
    tour(n, 61, 5)
    avant = n.maj.fiche("freshrss")["memoire"]
    s.d.app("freshrss")[0]["oom"] = True
    tour(n, 61, 6)
    verifier("L10", avant == 512 and n.maj.fiche("freshrss")["memoire"] is None and etat(n, "freshrss")["etat"] == "actif" and len([a for a in n.alertes if a["type"] == "app_suivi"]) == 1,
             "des heures plus tard, l'app limitée manque de mémoire : même remède", (avant, n.maj.fiche("freshrss"), n.alertes))
    # app arrêtée : enregistrée, rien de lancé ; éprouvée au démarrage
    s, n = nouveau(("freshrss",))
    n.apps.stop("freshrss")
    tour(n)
    s.d.cmds.clear()
    t = n.maj.regler_limites("freshrss", 2, None)
    v1 = s.d.verbes()
    n.apps.start("freshrss")
    verifier("L11", t.state == "ok" and not v1 and s.d.verbes() == ["up -d"] and "cpus: 2.0" in s.files[lf], "app arrêtée : la limite attend son prochain démarrage, elle n'est pas rallumée", (v1, s.d.verbes()))
    # retrait à la main, désinstallation
    n.maj.regler_limites("freshrss", None, None)
    v = (lf in s.files, n.state.get("apps_maitrise"))
    n.maj.regler_limites("freshrss", 1, None)
    n.apps.uninstall("freshrss")
    verifier("L12", v == (False, {}) and n.state.get("apps_maitrise") == {} and lf not in s.files, "retirer la limite efface le fichier ; désinstaller aussi", v)
    # emplacement : hors de portée des conteneurs
    m = nouveau()[1].maj
    d = "/var/lib/ydz/apps/minecraft"
    res, permis = MT.zones(AP.ETAT_DEMON, "/var/lib/ydz/cadre-photo", AP.DATA_DIR)
    vrai = MT.reel
    MT.reel = lambda p: p.replace("/var/lib/ydz", "/srv/ydz/disque/etat") if p.startswith("/var/lib/ydz") else p
    ouvert = m.dossier_sur(d)
    e = code(m.regler_limites, "minecraft", 1, None)
    MT.reel = vrai
    verifier("L13", m.dossier_sur(d) and MT.gravite(d, res, permis) == "etat" and not m.dossier_sur(AP.DATA_DIR + "/minecraft") and not ouvert and e.status == 409,
             "la surcharge est rangée là où montages.py interdit tout montage ; état rangé sous /srv/ydz (ouvert aux apps) : pas de limite", (ouvert, e and e.message))
    e = code(m.surcharge_texte, {'x"\n  privileged: true': {}}, 1, None)
    verifier("L14", e is not None and e.status == 409, "nom de service inattendu : jamais écrit dans le fichier")
    noms = [m.surcharge_texte(PM.services(open("%s/apps/%s/compose.yml" % (BASE, a)).read()), 0.5, 8192) for a in CAT]
    ok = all(set(Y.lire(x)["services"]) == set(PM.services(open("%s/apps/%s/compose.yml" % (BASE, a)).read())) for a, x in zip(CAT, noms))
    verifier("L15", ok and not [x for x in noms if re.search(r"[^\x20-\x7e\né’'É]", x)], "surcharge relisible pour les 135 apps, tous leurs services compris")

    # ================================================================================================ H. heures d'ouverture
    TOUS = list(MA.JOURS)
    H = {"actif": True, "arret": "23:00", "demarrage": "07:00", "jours": TOUS}
    s, n = nouveau(("minecraft",), heure(2026, 12, 23, 22, 50))          # un mercredi
    m = n.maj
    mauvais = [dict(H, arret="24:00"), dict(H, arret="7:00"), dict(H, demarrage="23:00"), dict(H, jours=[]), dict(H, jours=["lun", "lun"]), dict(H, jours=["xxx"]), dict(H, jours="lun"),
               dict(H, actif=1), dict(H, plus=1), {"actif": True}, dict(H, arret=None), dict(H, jours=[["lun"]]), dict(H, arret="23:00\n")]
    e = [code(m.regler_horaire, "minecraft", x) for x in mauvais]
    verifier("H1", all(x is not None and x.status == 400 for x in e) and n.state.get("apps_maitrise") is None, "horaire vérifié champ par champ", [x and x.status for x in e])
    m.regler_horaire("minecraft", H)
    tour(n, 60, 9)
    v0 = s.d.verbes()
    tour(n, 60, 3)
    f = etat(n)
    verifier("H2", not v0 and s.d.verbes() == ["stop"] and f["etat"] == "arrete" and f["maitrise"]["horaire"]["fermee"] and "Arrêt de Minecraft par son horaire" in auto(n),
             "23:00 : l'app est arrêtée une fois, notée au journal d'activité (libellé fixe)", (v0, s.d.verbes(), f["maitrise"]))
    tour(n, 60, 30)
    verifier("H3", not [a for a in n.alertes if a["type"] in ("app", "app_suivi", "tour")], "arrêt voulu : aucune alerte « app en panne »", n.alertes)
    r = n.apps.update("minecraft")
    v = s.d.verbes()[-2:]
    n.state.set("apps_maj", {"minecraft": {"maj_disponible": True}})
    r2 = n.apps.update_all()
    r3 = n.apps.configure("minecraft", {})
    tour(n)
    verifier("H4", r.state == r2.state == r3.state == "ok" and v == ["pull", "up --no-start --remove-orphans"] and "up -d --remove-orphans" not in s.d.verbes() and etat(n)["etat"] == "arrete",
             "mise à jour, « tout mettre à jour » et réglages pendant la fermeture : à jour sans être rallumée", (s.d.verbes(), r.message, r2.message))
    m.regler_limites("minecraft", 2, None)
    n.hub.modes.agir({"mode": "vacances", "retour": "2026-12-30"}, client="x")
    s.d.cmds.clear()
    while s.t < heure(2026, 12, 24, 6, 58):
        tour(n, 60)
    v = s.d.verbes()
    tour(n, 60, 3)
    verifier("H5", not v and s.d.verbes() == ["up -d"] and etat(n)["etat"] == "actif" and "Démarrage de Minecraft par son horaire" in auto(n), "07:00 : rallumée, une fois ; le mode Vacances n'y change rien", (v, s.d.verbes()))
    # démarrage à la main pendant la fermeture
    while s.t < heure(2026, 12, 24, 23, 5):
        tour(n, 300)
    s.d.cmds.clear()
    n.apps.start("minecraft")
    while s.t < heure(2026, 12, 25, 22, 50):
        tour(n, 300)
    v = s.d.verbes()
    while s.t < heure(2026, 12, 25, 23, 6):
        tour(n, 60)
    verifier("H6", v == ["up -d"] and s.d.verbes() == ["up -d", "stop"], "démarrée à la main à 23:05 : respectée jusqu'à la fermeture suivante", (v, s.d.verbes()))
    # redémarrage du démon pendant la fermeture
    s.d.cmds.clear()
    s, n = nouveau(s=s)
    tour(n, 60, 30)
    v = s.d.verbes()
    while s.t < heure(2026, 12, 26, 7, 5):
        tour(n, 300)
    verifier("H7", not v and s.d.verbes() == ["up -d"], "démon redémarré pendant la fermeture : elle rouvre à l'heure", (v, s.d.verbes()))
    # arrêtée à la main dans la journée : l'horaire ne la rallume pas
    n.apps.stop("minecraft")
    s.d.cmds.clear()
    while s.t < heure(2026, 12, 27, 12):
        tour(n, 300)
    verifier("H8", not s.d.verbes(), "arrêtée à la main avant la fermeture : l'horaire ne la rallume pas", s.d.verbes())
    # sauts d'horloge
    s, n = nouveau(("minecraft",), heure(2026, 12, 23, 15))
    n.maj.regler_horaire("minecraft", H)
    tour(n, 10, 5)
    for k in range(40):                                                  # l'horloge saute d'un côté puis de l'autre toutes les 20 s
        s.t = heure(2026, 12, 23, 23, 30) if k % 2 else heure(2026, 12, 23, 15)
        tour(n, 20)
    v1 = s.d.verbes()
    s.t = heure(2026, 12, 23, 15)
    tour(n, 30, 60)
    verifier("H9", not v1 and not s.d.verbes(), "horloge qui saute sans arrêt : aucune bascule, et aucune non plus une fois revenue à l'heure", (v1, s.d.verbes()))
    s.t = heure(2026, 12, 24, 1)
    tour(n, 30, 10)
    v1 = s.d.verbes()
    tour(n, 30, 30)
    v2 = s.d.verbes()
    s.t = heure(2026, 12, 23, 22, 30)                                    # recule d'une demi-heure avant la fermeture
    tour(n, 30, 50)
    verifier("H10", not v1 and v2 == ["stop"] and s.d.verbes() == ["stop"], "saut dans la fermeture : une seule bascule, après 10 min ; petit recul juste avant 23:00 : rien ne rouvre", (v1, v2, s.d.verbes()))
    s.t = heure(2026, 12, 23, 9)
    tour(n, 30, 60)
    v3 = s.d.verbes()
    while s.t < heure(2026, 12, 23, 23, 5):
        tour(n, 120)
    verifier("H11", v3 == ["stop", "up -d"] and s.d.verbes() == ["stop", "up -d", "stop"], "grand recul en pleine journée : rouverte, et la fermeture du soir compte de nouveau", s.d.verbes())
    # horloge non synchronisée au démarrage
    s, n = nouveau(("minecraft",), heure(2026, 12, 23, 15))
    n.maj.regler_horaire("minecraft", H)
    s.files.pop(MA.HORLOGE_SURE)
    s.t = heure(2026, 12, 23, 23, 30)
    s, n = nouveau(s=s)
    tour(n, 30, 15)
    v = s.d.verbes()
    tour(n, 30, 10)
    verifier("H12", not v and s.d.verbes() == ["stop"], "heure pas encore synchronisée : les horaires attendent 10 minutes", (v, s.d.verbes()))
    # activer en pleine fermeture ; désactiver pendant la fermeture
    s, n = nouveau(("minecraft",), heure(2026, 12, 23, 23, 30))
    n.maj.regler_horaire("minecraft", H)
    tour(n, 60, 30)
    v = s.d.verbes()
    while s.t < heure(2026, 12, 24, 23, 10):
        tour(n, 300)
    v2 = s.d.verbes()
    n.maj.regler_horaire("minecraft", dict(H, actif=False))
    tour(n, 60, 12)
    verifier("H13", not v and v2 == ["stop"] and s.d.verbes() == ["stop", "up -d"] and etat(n)["etat"] == "actif", "activé en pleine fermeture : rien tout de suite ; désactivé pendant une fermeture : l'app est rallumée", (v, v2, s.d.verbes()))
    # jours : arrêt le vendredi seulement, réouverture le samedi ; plage dans la journée ; changement d'heure
    p = MA.plages(dict(H, jours=["ven"]), heure(2026, 12, 23, 12))
    j = MA.plages({"actif": True, "arret": "09:00", "demarrage": "17:00", "jours": ["lun"]}, heure(2026, 12, 23, 12))
    dst = MA.plages(dict(H, arret="02:30", jours=TOUS), heure(2027, 3, 28, 12), 0, 0) + MA.plages(dict(H, arret="02:30", jours=TOUS), heure(2026, 10, 25, 12), 0, 0)
    verifier("H14", [(x[1], x[2]) for x in p] == [(heure(2026, 12, 25, 23), heure(2026, 12, 26, 7))] and [(x[1], x[2]) for x in j] == [(heure(2026, 12, 28, 9), heure(2026, 12, 28, 17))]
             and all(x[1] < x[2] for x in dst), "jours de la semaine (jour de l'ARRÊT), plage de jour, changements d'heure", (p, j, dst))
    # échecs
    s, n = nouveau(("minecraft",), heure(2026, 12, 23, 22, 55))
    n.maj.regler_horaire("minecraft", H)
    s.d.echec.add(("minecraft", "stop"))
    tour(n, 30, 200)
    nb = s.d.verbes().count("stop")
    al = [a for a in n.alertes if a["type"] == "app_suivi"]
    verifier("H15", nb == 3 and len(al) == 1 and "s'arrêter à l'heure prévue" in al[0]["texte"], "arrêt impossible : 3 essais, 10 min d'écart, puis une alerte", (nb, al))
    s, n = nouveau(("minecraft",), heure(2026, 12, 23, 22, 55))
    n.maj.regler_horaire("minecraft", H)
    tour(n, 60, 8)
    n.apps.update("minecraft")                                          # recréée fermée, puis Docker la lance au démarrage du Pi
    for c in s.d.app("minecraft"):
        s.d.redemarre(c, False)
    s.files["/proc/sys/kernel/random/boot_id"] = "11111111-2222-4333-8444-555555555555\n"
    s, n = nouveau(s=s)                                                  # refermée dès le premier tour de boucle
    tour(n, 60, 14)
    verifier("H16", etat(n)["etat"] == "arrete" and s.d.verbes() == [] and n.maj.fiche("minecraft")["etat_horaire"]["arretee"], "mise à jour pendant la fermeture puis Pi redémarré : l'app est refermée", s.d.verbes())
    n.state.set("apps_maitrise", {"minecraft": {"horaire": {"actif": True, "arret": "xx"}, "cpu": 99, "memoire": "a", "etat_horaire": 5, "suspendue": "hier"}, "zz": 5, "jellyfin": []})
    f = n.maj.fiche("minecraft")
    tour(n, 5, 3)
    verifier("H17", f["horaire"] is None and f["cpu"] is None and f["suspendue"] is None and etat(n)["id"] == "minecraft", "état abîmé : repli sur « rien », sans erreur", f)

    # ================================================================================================ D. données par app
    s, n = nouveau(("minecraft", "homeassistant", "freshrss"))
    s.d.reseau["homeassistant"] = "host"
    mc, fr, ha = s.d.app("minecraft")[0], s.d.app("freshrss")[0], s.d.app("homeassistant")[0]
    n.maj.mesures.__init__(s, n.maj._conteneurs, lambda: n.collector.ids, n.apps._installed, lambda: n.apps.catalog)
    mc.update(rx=9_000_000_000, tx=100)                                  # trafic d'avant la 1.0.67 : point de départ
    ha.update(rx=5 * 10 ** 9)
    tour(n, 61)
    dn = lambda: {a["id"]: a for a in n.maj.donnees()["apps"]}           # noqa: E731
    v0 = dn()
    mc.update(rx=mc["rx"] + 5_000_000, tx=mc["tx"] + 1_000_000)
    tour(n, 61)
    v1 = dn()["minecraft"]["aujourdhui"]
    verifier("D1", v0 == {} and v1 == [5_000_000, 1_000_000] and n.maj.donnees()["reseau_hote"] == ["Home Assistant"] and "homeassistant" not in dn(),
             "premier passage : point de départ, pas de saut ; puis l'écart (eth0 seul, ni lo ni tunnel) ; app en réseau « hôte » non mesurée, nommée", (v0, v1))
    mc["rx"] += 300
    tour(n, 61)
    s.d.redemarre(mc)
    mc.update(rx=2000, tx=50)
    tour(n, 61)
    v2 = dn()["minecraft"]["aujourdhui"]
    verifier("D2", v2 == [5_002_300, 1_000_050], "conteneur redémarré : ses compteurs repartent de zéro, la valeur entière compte, jamais de négatif", v2)
    vieux = mc["pid"]
    s.files["/proc/%d/cgroup" % vieux] = "0::/system.slice/ssh.service\n"      # numéro de processus repris par un autre programme
    mc["rx"] += 10 ** 6
    tour(n, 61)
    v3 = dn()["minecraft"]["aujourdhui"]
    s.d._proc(mc)
    tour(n, 61)
    v4 = dn()["minecraft"]["aujourdhui"]
    verifier("D3", v3 == v2 and v4[0] == v2[0] + 10 ** 6, "processus qui n'est plus celui du conteneur : rien n'est lu chez un autre", (v3, v4))
    mc["rx"] += 10 ** 14
    tour(n, 61)
    verifier("D4", dn()["minecraft"]["aujourdhui"] == v4, "écart impossible (100 To en une minute) : jeté")
    tour(n, 61, 180)
    verifier("D5", n.maj.mesures.ecritures <= 4 and "apps-mesures" not in json.dumps(list(n.state.d)), "3 heures de relevés : une écriture par heure au plus, dans son propre fichier", n.maj.mesures.ecritures)
    mc["rx"] += 700
    n.shutdown()
    avant = dn()["minecraft"]["aujourdhui"]
    s, n = nouveau(s=s)
    mc["rx"] += 400
    tour(n, 61)
    verifier("D6", dn()["minecraft"]["aujourdhui"][0] == avant[0] + 1100, "arrêt et redémarrage du démon : rien de perdu ni de compté deux fois", (avant, dn()["minecraft"]))
    for k in range(50):
        s.t += 86400
        mc["rx"] += 1_000_000
        tour(n, 61)
    d = n.maj.donnees()
    x = dn()["minecraft"]
    n.maj.mesures.sauver(force=True)
    g = json.loads(s.files[AM.FICHIER])
    verifier("D7", len(g["jours"]) == 35 and x["aujourdhui"][0] == 1_000_000 and x["j7"][0] == 7_000_000 and x["mois"][0] == 1_000_000 * int(time.strftime("%d", time.localtime(s.t))) and len(s.files[AM.FICHIER]) < 20000,
             "35 jours gardés ; aujourd'hui, 7 jours, mois", (len(g["jours"]), x))
    s.files[AM.FICHIER] = json.dumps({"jours": {"2026-12-01": {"minecraft": [-5, 1], "<b>": [1, 1], "jellyfin": ["a", 2]}, "x": 1}, "conteneurs": {"a": 1}, "t": "hier"})
    s, n = nouveau(s=s)
    s.files[AM.FICHIER] = "[" * 5000
    s2, n2 = nouveau(s=s)
    verifier("D8", n.maj.donnees()["apps"] == [] and n2.maj.donnees()["apps"] == [], "fichier abîmé : repart de zéro, sans erreur")

    # ================================================================================================ J. journal
    s, n = nouveau(("immich",))
    sv = [c["nom"][len("ydz-immich-"):] for c in s.d.app("immich")]
    s.d.logs = "".join("%s  | 2026-12-23T11:00:%02d.%09dZ ligne %d\n" % (sv[i % 2], i // 10 % 60, i, i) for i in range(600))
    s.d.logs += "db-1  | 2026-12-23T11:59:00.1Z mot de passe: Soleil42 et password=MonSecret1\ndb-1  | 2026-12-23T11:59:01.1Z \x1b[31m<script>alert(1)</script>\x1b[0m depuis 82.64.12.99\n"
    r = n.apps.logs("immich")
    cmd = s.d.cmds[-1]
    verifier("J1", len(r["lignes"]) == 200 and r["ok"] and cmd[-5:] == ["logs", "--no-color", "--timestamps", "--tail", "200"] and "ligne 599" in r["lignes"][-3], "200 dernières lignes dans l'ordre du temps, arguments fixes", (len(r["lignes"]), cmd, r["lignes"][-3:]))
    fin = "\n".join(r["lignes"][-2:])
    verifier("J2", "Soleil42" not in fin and "MonSecret1" not in fin and "82.64" not in fin and "\x1b" not in fin and "23/12 12:59:00  [db]" in fin, "masqué (mots de passe, adresses), sans caractère de contrôle, à l'heure d'ici, service nommé", fin)
    for _ in range(5):
        n.apps.logs("immich")
    e = code(n.apps.logs, "immich")
    s.m += 61
    verifier("J3", e.status == 429 and code(n.apps.logs, "immich") is None, "6 lectures par minute au plus")
    e = [code(n.apps.logs, x) for x in ("../x", "minecraft", "", "zz; ls")]
    verifier("J4", [x.status for x in e] == [404, 409, 404, 404], "seulement une app installée du catalogue", e)
    s.d.logs = "db-1  | 2026-12-23T11:00:00Z " + "x y " * 600_000 + "\n" + "".join("db-1  | 2026-12-23T11:00:01Z %s\n" % ("mot " * 90) for _ in range(300))
    s.m += 61
    t0 = time.time()
    r = n.apps.logs("immich")
    verifier("J5", r["coupe"] and sum(map(len, r["lignes"])) <= MA.JOURNAL_CARACTERES and max(map(len, r["lignes"])) < 500 and time.time() - t0 < 5, "lignes énormes : taille bornée", (len(r["lignes"]), time.time() - t0))
    vs = System()
    t0 = time.time()
    a = MA.sortie_bornee(vs, [sys.executable, "-c", "import sys\nwhile True: sys.stdout.write('x'*65536)"], 10, 300_000)
    b = MA.sortie_bornee(vs, [sys.executable, "-c", "import time; print('a', flush=True); time.sleep(60)"], 1, 1000)
    verifier("J6", len(a[0]) == 300_000 and a[2] and not b[1] and b[0] == "a\n" and time.time() - t0 < 8, "vraie commande bavarde ou figée : arrêtée", (len(a[0]), a[1:], b))

    # ================================================================================================ S. suspension
    s, n = nouveau(("minecraft", "freshrss"))
    t = n.maj.suspendre("minecraft")
    tour(n)
    e, e2 = code(n.maj.suspendre, "minecraft"), code(n.maj.reprendre, "freshrss")
    verifier("S1", t.state == "ok" and s.d.verbes() == ["pause"] and etat(n)["etat"] == "suspendue" and etat(n)["maitrise"]["suspendue"] and e.status == 409 and e2.status == 409, "suspendre : gelée, montrée comme telle", (t.message, etat(n)["etat"]))
    tour(n, 60, 60 * 23)
    v = [a for a in n.alertes if a["type"] in ("app", "app_suivi")]
    tour(n, 60, 120)
    v2 = [a for a in n.alertes if a["type"] in ("app", "app_suivi")]
    tour(n, 600, 300)
    v3 = [a for a in n.alertes if a["type"] in ("app", "app_suivi")]
    verifier("S2", not v and len(v2) == len(v3) == 1 and v2[0]["niveau"] == "info" and "suspendue depuis plus de 24 h" in v2[0]["texte"], "jamais « en panne » ; un rappel doux après 24 h, un seul", (v, v2, len(v3)))
    s.d.cmds.clear()
    n.maj.reprendre("minecraft")
    tour(n)
    suite = {}
    for nom, f in (("stop", lambda: n.apps.stop("minecraft")), ("restart", lambda: n.apps.restart("minecraft")), ("start", lambda: n.apps.start("minecraft")), ("update", lambda: n.apps.update("minecraft")),
                   ("configure", lambda: n.apps.configure("minecraft", {})), ("limites", lambda: n.maj.regler_limites("minecraft", 2, None))):
        if nom == "restart":
            n.apps.start("minecraft")
            tour(n)
        n.maj.suspendre("minecraft")
        tour(n)
        s.d.cmds.clear()
        t = f()
        tour(n)
        suite[nom] = (t.state, s.d.verbes()[:3], n.maj.fiche("minecraft")["suspendue"])
    ok = all(x[0] == "ok" and "unpause" in x[1] and x[2] is None for x in suite.values()) and suite["stop"][1] == ["unpause", "stop"] and suite["update"][1] == ["pull", "unpause", "up -d --remove-orphans"]
    verifier("S3", ok, "reprise avant un arrêt, un redémarrage, une mise à jour, un réglage, une limite", suite)
    n.maj.suspendre("minecraft")
    for c in s.d.app("minecraft"):
        s.d.redemarre(c, False)                                          # Pi redémarré : Docker relance le conteneur
    tour(n, 20, 6)
    verifier("S4", n.maj.fiche("minecraft")["suspendue"] is None and etat(n)["etat"] == "actif", "plus gelée après un redémarrage du Pi : la marque s'efface")

    # ================================================================================================ T. santé, boucle
    s, n = nouveau(("minecraft", "freshrss", "homeassistant"))
    s.d.reseau["homeassistant"] = "host"
    appels = []
    s.chrono_http = lambda port, https=False, chemin="/", delai=3: appels.append((port, https, chemin, delai)) or (200, 42)
    mc = s.d.app("minecraft")[0]
    tour(n, 61, 6)
    appels.clear()
    s.m += 3600
    s.t += 3600
    r = {a["id"]: a for a in n.maj.sante()["apps"]}
    nb1 = len(appels)
    for _ in range(20):
        s.m += 10
        mc["us"] += 5_000_000
        r = {a["id"]: a for a in n.maj.sante()["apps"]}
    nb2 = len(appels)
    port = n.apps.catalog["freshrss"]["web"]["port"]
    verifier("T1", nb1 == 2 and nb2 == 2 and appels[0][0] == port or appels[1][0] == port, "temps de réponse : seulement les apps qui ont une page, au plus une mesure par app toutes les 5 minutes", (nb1, nb2, appels))
    m_ = r["minecraft"]
    verifier("T2", r["freshrss"]["reponse"]["ms"] == 42 and m_["web"] is False and m_["reponse"] is None and m_["cpu"] == 0.5 and m_["memoire"] == 100 * 2 ** 20 and m_["depuis"] and r["homeassistant"]["donnees"] is None
             and r["homeassistant"]["reseau_hote"], "processeur (0,5 cœur), mémoire, depuis quand, page web, réseau hôte", m_)
    appels.clear()
    tour(n, 60, 180)
    verifier("T3", not appels, "sans personne devant la page : aucune requête (A67-05)", len(appels))
    # redémarre en boucle
    n.alertes.clear()
    for k in range(3):
        mc["etat"] = "restarting"
        tour(n, 16)
        s.d.redemarre(mc)
        tour(n, 120)
    al = [a for a in n.alertes if a["type"] == "app_suivi"]
    ex = [a for a in n.alertes if a["type"] == "app"]
    tour(n, 61, 60)
    r = next(a for a in n.maj.sante()["apps"] if a["id"] == "minecraft")
    verifier("T4", len(al) == 1 and "3 redémarrages en 10 minutes" in al[0]["texte"] and len([a for a in n.alertes if a["type"] == "app_suivi"]) == 1 and ex and r["redemarrages_7j"] == 3 and r["redemarrages"] == 3,
             "3 redémarrages en 10 minutes : une alerte douce ; l'alerte « app en panne » existante part toujours ; comptés sur 7 jours", (al, ex, r["redemarrages_7j"]))
    s, n = nouveau(("minecraft",))
    mc = s.d.app("minecraft")[0]
    for k in range(6):
        s.d.redemarre(mc)
        tour(n, 400)
    verifier("T5", not [a for a in n.alertes if a["type"] == "app_suivi"], "un redémarrage toutes les 7 minutes : pas une boucle")
    verifier("T6", Limiteur.budget({"type": "app_suivi", "niveau": "warn"}) == "app_suivi" and Limiteur.BUDGETS["app_suivi"] == 6, "budget de notifications à part")
    # vraie mesure sur 127.0.0.1
    srv_ = socket.create_server(("127.0.0.1", 0))

    def repondre():
        for rep in (b"HTTP/1.1 302 Found\r\nLocation: http://exemple.invalid/\r\n\r\n", b"SSH-2.0-x\r\n", None):
            c, _ = srv_.accept()
            c.recv(1000)
            if rep:
                c.sendall(rep)
                c.close()
            else:
                time.sleep(2)
                c.close()
    threading.Thread(target=repondre, daemon=True).start()
    p_ = srv_.getsockname()[1]
    t0 = time.time()
    res = [vs.chrono_http(p_, delai=0.6) for _ in range(3)]
    srv_.close()
    verifier("T7", res[0][0] == 302 and res[1] is None and res[2] is None and time.time() - t0 < 2 and vs.chrono_http(1) is None, "vraie mesure : code sans suivre la redirection ; réponse étrange, lente ou port fermé : « ne répond pas »", res)

    # ================================================================================================ G. mise à jour groupée
    s, n = nouveau(("minecraft", "freshrss", "jellyfin", "immich"))
    s.d.echec.add(("freshrss", "pull"))
    t = n.apps.update_all(["minecraft", "freshrss", "immich"])
    ordre = [c[c.index("-p") + 1][4:] for c in s.d.cmds if "pull" in c]
    verifier("G1", t.state == "erreur" and "Échec pour FreshRSS" in t.message and "Minecraft, Immich à jour" in t.message and ordre == ["minecraft", "freshrss", "immich"],
             "sélection : une par une ; une app ratée n'arrête pas les suivantes et elle est nommée", (t.message, ordre))
    e = [code(n.apps.update_all, x) for x in ([], ["zz"], ["minecraft", "minecraft"], ["portainer"], [1], "minecraft", {"a": 1})]
    verifier("G2", all(x is not None and x.status in (400, 404, 409) for x in e), "sélection vide, inconnue, en double ou pas installée : refusée", [x and x.status for x in e])
    s.vfs["/"] = (235 * 10 ** 9, 10 ** 8)
    s.d.cmds.clear()
    e = code(n.apps.update_all, ["minecraft"])
    verifier("G3", e.status == 507 and not [c for c in s.d.cmds if "pull" in c], "place vérifiée avant de commencer")

    # ================================================================================================ Y. lecteur YAML
    try:
        import yaml
        diff = [a for a in CAT if Y.lire(open("%s/apps/%s/compose.yml" % (BASE, a)).read()) != yaml.load(open("%s/apps/%s/compose.yml" % (BASE, a)), Loader=yaml.BaseLoader)]
        verifier("Y1", not diff, "lecteur YAML maison : même lecture que PyYAML sur les 135 fichiers", diff)
    except ImportError:
        print("       (PyYAML absent : comparaison sautée)")
    refus = ["a: &x 1", "a: *x", "<<: {a: b}", "a:\n\t- b", "a: b\n  c", "a: 1\na: 2", "a: !!str x", "a: [b,\n c]", "---\na: b", "a: b: c", "a: 'x' y", 'a: "x', "a: {b: c, b: d}", "? a\n: b", "a: {<<: x}", "a:\n    b: 1\n  c: 2", "x" * 300_000, "[" * 5000, "a: b\t# c", "a: b\r\nc: d", "a: b\u2028c: d", "a: b\x85c: d"]
    acceptes = []
    for r_ in refus:
        try:
            Y.lire(r_)
            acceptes.append(r_[:40])
        except (Y.ErreurYaml, RecursionError):
            pass
    verifier("Y2", not acceptes, "tout ce qu'il ne connaît pas est refusé, jamais deviné", acceptes)

    # ================================================================================================ P. permissions
    perms = {a: PM.lire(open("%s/apps/%s/compose.yml" % (BASE, a)).read()) for a in CAT}
    genre = lambda g, cle=None: sorted(a for a in CAT if any(p["genre"] == g and (cle is None or p["cle"] == cle) for p in perms[a]))      # noqa: E731
    brut = {a: open("%s/apps/%s/compose.yml" % (BASE, a)).read() for a in CAT}
    verifier("P1", genre("docker") == ["dockge", "dozzle", "portainer"] == sorted(a for a in CAT if "docker.sock" in brut[a]) and genre("privilegie") == [] and genre("hote", "hote:network_mode") == ["homeassistant", "music-assistant"]
             and genre("hote", "hote:pid") == ["netdata", "node-exporter"] and genre("illisible") == [] and genre("option") == [] and genre("peripherique") == ["zigbee2mqtt", "zwave-js-ui"]
             and genre("capacite") == ["netdata", "wg-easy"] and genre("securite") == ["netdata", "photoprism"] and genre("noyau") == ["wg-easy"]
             and genre("dossier") == ["homeassistant", "netdata", "node-exporter", "wg-easy"], "lecture juste sur les 135 apps",
             {g: genre(g) for g in ("docker", "privilegie", "hote", "illisible", "option", "peripherique", "capacite", "securite", "noyau", "dossier")})
    print("       | prise Docker : %s ; privilégié : %s ; réseau de l'hôte : %s" % (genre("docker"), genre("privilegie"), genre("hote", "hote:network_mode")))
    # recoupement avec les anciens drapeaux : tout ce qu'ils signalaient est vu
    manque = [a for a in CAT if AP.touche_hote(json.load(open("%s/apps/%s/app.json" % (BASE, a))), brut[a]) and not PM.sensibles(perms[a])]
    ports = [a for a in CAT if {(p["port"], p["proto"]) for p in json.load(open("%s/apps/%s/app.json" % (BASE, a)))["ports"]} - {(int(x["cle"][5:].split("/")[0]), x["cle"].split("/")[1]) for x in perms[a] if x["genre"] == "port" and x["cle"][5:].split("/")[0].isdigit()}
             and "hote:network_mode" not in [x["cle"] for x in perms[a]]]
    verifier("P2", not manque and not ports, "rien de ce que l'ancien contrôle voyait n'est perdu ; les ports sont ceux des fiches", (manque, ports))
    B = "services:\n  a:\n    image: x\n"
    cas = {"    privileged: true\n": "privilegie", "    privileged: 'yes'\n": "privilegie", "    volumes:\n      - /var/run/docker.sock:/s:ro\n": "docker", "    volumes: ['/run//docker.sock:/s']\n": "docker",
           "    volumes:\n      - type: bind\n        source: /var/run/docker.sock\n        target: /s\n": "docker", "    volumes:\n      - /:/h:ro\n": "dossier", "    volumes:\n      - ${YDZ_DATA}/../..:/x\n": "dossier", "    volumes:\n      - ./x:/x\n": "dossier",
           "    volumes:\n      - ${X:-/etc}:/x\n": "dossier", "    network_mode: \"host\"\n": "hote", "    pid: host\n": "hote", "    cap_add: [CAP_SYS_ADMIN]\n": "capacite", "    devices: [/dev/mem]\n": "peripherique", "    volumes:\n      - /dev:/dev\n": "dossier",
           "    security_opt: ['seccomp=unconfined']\n": "securite", "    volumes_from: [b]\n": "option", "    cgroup_parent: /\n": "option", "    env_file: /etc/shadow\n": "option", "    volumes:\n      - v:/x\nvolumes:\n  v:\n    driver_opts:\n      type: none\n      o: bind\n      device: /etc\n": "dossier",
           "include: [x.yml]\n": "option", "    <<: *x\n": "illisible", "    volumes: /x:/y\n": "illisible", "    configs:\n      - c\nconfigs:\n  c:\n    file: /etc/shadow\n": "dossier", "    network_mode: container:autre\n": "hote", "    userns_mode: host\n": "hote", "    gpus: all\n": "peripherique"}
    rates = {k: [p["genre"] for p in PM.lire(B + k)] for k, g in cas.items() if g not in [p["genre"] for p in PM.sensibles(PM.lire(B + k))]}
    verifier("P3", not rates and PM.sensibles(PM.lire(B + "    volumes:\n      - ${YDZ_DATA}/a:/a\n      - v:/v\n      - /etc/localtime:/etc/localtime:ro\n    security_opt: ['no-new-privileges:true']\nvolumes:\n  v:\n")) == [],
             "formes variées (guillemets, forme longue, en ligne, volume nommé, chemins détournés) reconnues ; les anodines pas signalées", rates)
    # une nouvelle version ajoute une permission
    s, n = nouveau(("freshrss", "minecraft"))
    cat = "%s/apps/freshrss/compose.yml" % BASE
    vrai_compose = open(cat).read()
    open(cat, "w").write(vrai_compose.replace("    restart: unless-stopped\n", "    restart: unless-stopped\n    cap_add:\n      - NET_ADMIN\n", 1))
    e, e2 = code(n.apps.update, "freshrss"), code(n.apps.configure, "freshrss", {})
    ici = s.files["/var/lib/ydz/apps/freshrss/compose.yml"]
    verifier("P4", e.status == e2.status == 409 and e.code == "permissions" and [p["cle"] for p in e.extra["ajoutees"]] == ["capacite:NET_ADMIN"] and not s.d.verbes() and ici == vrai_compose
             and etat(n, "freshrss")["maitrise"]["permissions_ajoutees"], "permission ajoutée : mise à jour et réglages refusés tant qu'elle n'est pas acceptée, rien n'a changé", (e, e2))
    va = [n.apps.stop("freshrss").state, n.apps.start("freshrss").state, n.apps.restart("freshrss").state]
    s.d.cmds.clear()
    t = n.apps.update_all(["freshrss", "minecraft"])
    v5 = s.d.verbes("freshrss")
    s.d.cmds.clear()
    t2 = n.apps.update("freshrss", sans_nouvel_acces=True)
    tour(n)
    verifier("P5", va == ["ok"] * 3 and t.state == t2.state == "ok" and "Sans leur nouvel accès" in t.message and "FreshRSS" in t.message.split("Sans leur")[1] and "Minecraft" not in t.message.split("Sans leur")[1]
             and v5 == s.d.verbes("freshrss") == ["pull", "up -d --remove-orphans"] and "sans le nouvel accès" in t2.message and s.files["/var/lib/ydz/apps/freshrss/compose.yml"] == ici and etat(n, "freshrss")["maitrise"]["permissions_ajoutees"]
             and not [a for a in n.alertes if a["type"] == "app_suivi"], "A67-03 : « sans ce nouvel accès » (seule, « tout », sélection) : image à jour avec le compose installé, app nommée à la fin", (va, t.message, t2.message, v5))
    faux = code(n.apps.update, "freshrss", "000000000000")
    t = n.apps.update("freshrss", e.extra["sig"])
    verifier("P6", faux.code == "permissions" and t.state == "ok" and "NET_ADMIN" in s.files["/var/lib/ydz/apps/freshrss/compose.yml"] and n.maj.permissions_ajoutees("freshrss") == [], "acceptée (la liste affichée, pas une autre) : le nouveau compose est repris", t.message)
    s.files["/var/lib/ydz/apps/freshrss/compose.yml"] = ici
    open(cat, "w").write("services:\n  freshrss: &x\n    image: a\n")
    e7 = code(n.apps.update, "freshrss", PM.signature(n.maj.permissions_ajoutees("freshrss")))
    verifier("P7", e7.status == 409 and e7.extra["illisible"] and "impossible de l'accepter" in e7.message and n.apps.update("freshrss", sans_nouvel_acces=True).state == "ok" and [p["cle"] for p in n.maj.permissions_ajoutees("freshrss")] == ["illisible"], "nouvelle version illisible : traitée comme la plus sensible, jamais acceptable ; l'image seule, si")
    open(cat, "w").write(vrai_compose)
    a, b = PM.lire(B + "    volumes:\n      - /opt/x:/x\n"), PM.lire(B + "    volumes:\n      - /opt/x:/x:ro\n    ports: ['80:80']\n")
    verifier("P8", PM.ajoutees(a, b) == [] and [p["cle"] for p in PM.ajoutees(b, a)] == ["dossier:/opt/x:rw"], "passer en lecture seule ou ouvrir un port : pas une permission sensible de plus ; l'inverse, si")

    # ================================================================================================ A67. un cas par constat
    LIB = "/var/lib/ydz/apps/%s/limites.yml"
    r1 = {}
    for a in ("2fauth", "firefly-iii", "privatebin"):
        s, n = nouveau((a,))
        for c in s.d.app(a):
            if "init-droits" in c["nom"]:
                c.update(etat="exited", code=0)
        t = n.maj.regler_limites(a, 1, None)
        tour(n)
        r1[a] = (t.state, n.maj.fiche(a)["cpu"], LIB % a in s.files, s.d.verbes(), [x for x in n.alertes if x["type"] == "app_suivi"], etat(n, a)["maitrise"]["sans_effet"])
    verifier("A67-01a", all(x == ("ok", 1.0, True, ["up -d --remove-orphans"], [], None) for x in r1.values()), "limite de 1 cœur gardée sur 2FAuth, Firefly III et PrivateBin (service « une fois » fini avec le code 0)", r1)
    s, n = nouveau(("freshrss",))
    n.maj.regler_limites("freshrss", 1, 512)
    c = s.d.app("freshrss")[0]
    for k in (1, 2, 3):
        c["redem"] = k
        tour(n, 60, 60)
    t = n.apps.update("freshrss")
    verifier("A67-01b", t.state == "ok" and n.maj.fiche("freshrss")["cpu"] == 1 and not [x for x in n.alertes if x["type"] == "app_suivi"], "anciens redémarrages : seuls ceux survenus pendant l'épreuve comptent", (t.message, n.maj.fiche("freshrss")))
    s, n = nouveau(("freshrss",))
    vrai_d = s.d
    s._cmd_docker = lambda argv, e=None: Res(124, "", "délai") if "--env-file" in argv and argv[-3:] == ["ps", "-a", "-q"] else vrai_d(argv, e)
    t = n.maj.regler_limites("freshrss", 2, None)
    verifier("A67-01c", t.state == "ok" and "n'a pas pu vérifier" in t.message and n.maj.fiche("freshrss")["cpu"] == 2 and s.d.verbes() == ["up -d --remove-orphans"], "« je n'ai pas pu regarder » : limite gardée, et c'est dit", t.message)
    s, n = nouveau(("freshrss",))
    n.maj.regler_limites("freshrss", 1, None)
    s.d.cmds.clear()
    vrai_d, une = s.d, [0]

    def rate_une_fois(argv, e=None):
        if "--env-file" in argv and argv[-1] == "restart" and not une[0]:
            une[0] = 1
            s.d.cmds.append(list(argv))
            return Res(124, "", "délai dépassé")
        return vrai_d(argv, e)
    s._cmd_docker = rate_une_fois
    t = n.apps.restart("freshrss")
    v = s.d.verbes()
    s._cmd_docker = vrai_d
    s.d.echec |= {("freshrss", "up"), ("freshrss", "restart")}
    s.d.cmds.clear()
    t2 = n.apps.restart("freshrss")
    verifier("A67-01d", t.state == "ok" and v == ["restart", "restart"] and n.maj.fiche("freshrss")["cpu"] == 1 and t2.state == "erreur" and s.d.verbes() == ["restart", "restart", "up -d"] and LIB % "freshrss" in s.files
             and not [x for x in n.alertes if x["type"] == "app_suivi"], "échec passager : nouvel essai avec la limite ; échec même sans elle : elle n'y est pour rien, elle est gardée", (v, t.message, t2.message, s.d.verbes()))
    # A67-02 : clés étiquetées ou ancrées, montages en forme longue
    T_ = "services:\n  app:\n    image: x\n"
    V_ = T_ + "    volumes:\n      - "
    ill = [V_ + "{type: bind, !!str source: /var/run/docker.sock, target: /s}\n", V_ + "{type: bind, &a source: /, target: /h}\n", V_ + "{type: bind, ! source: /var/lib/ydz, target: /e}\n", V_ + "{type: bind, ? source: /, target: /e}\n",
           T_ + "    volumes: [v:/h]\nvolumes:\n  v: {!!str driver_opts: {type: none, o: bind, device: /etc}}\n", "services:\n  app: {image: x, !!str privileged: true}\n", V_ + "{type: bind, target: /h}\n", V_ + "{type: bind, source: '', target: /h}\n",
           V_ + "{type: bind, source: /x, target: /h, piege: 1}\n", V_ + "{type: npipe, source: /x, target: /h}\n", V_ + "{source: /x, target: /h}\n", V_ + "{type: bind, source: [/x], target: /h}\n", V_ + "{type: bind, source: /x, target: /h, bind: {piege: 1}}\n", V_ + "'x/..:/h'\n", T_ + "    environment: {privileged:true}\n"]
    rel = [V_ + "{type: bind, source: x/.., target: /h}\n", V_ + "{type: bind, source: x/../.., target: /h}\n", V_ + "type: bind\n        source: x/../../..\n        target: /h\n", V_ + "{type: bind, source: null, target: /h}\n", V_ + "{type: bind, source: v, target: /h}\n",
           T_ + "    secrets: [s]\nsecrets:\n  s:\n    file: x\n"]
    m1 = [x for x in ill if not PM.illisible(PM.lire(x))]
    m2 = [x for x in rel if not any(p["genre"] == "dossier" and p["niveau"] == "crit" for p in PM.lire(x))]
    s, n = nouveau(())
    n.apps.catalog["freshrss"] = dict(n.apps.catalog["freshrss"], permissions=PM.lire(ill[0]))
    e = code(n.apps.install, "freshrss")
    verifier("A67-02", not m1 and not m2 and e.status == 409 and e.code == "illisible" and not s.d.verbes(), "clés étiquetées, ancrées, montages longs douteux : « illisible » ; source relative : dans l'état de YDZ ; installation illisible refusée", (m1, m2, e))
    # A67-04
    vus = {"${SOCK}:/var/run/docker.sock": "docker", "${YDZ_DATA}/x:/run/docker.sock:ro": "docker", "${YDZ_DATA}${X}:/h": "dossier", "${YDZ_DATA}/${X}:/h": "dossier", "/srv/x:/h:rshared": "option"}
    m1 = {k: [p["genre"] for p in PM.lire(V_ + "'" + k + "'\n")] for k, g in vus.items() if g not in [p["genre"] for p in PM.sensibles(PM.lire(V_ + "'" + k + "'\n"))]}
    dev = PM.sensibles(PM.lire(T_ + "    volumes: [v:/h]\nvolumes:\n  v:\n    driver_opts: {type: none, o: bind, device: '${R}'}\n"))
    esp = [PM.sensibles(PM.lire(T_ + "    %s: '%s'\n" % (k, v_))) for k in ("pid", "ipc", "network_mode") for v_ in ("container:ydz-portainer-portainer-1", "service:ailleurs")]
    mien = PM.sensibles(PM.lire("services:\n  a:\n    image: x\n    network_mode: service:b\n  b:\n    image: y\n"))
    dur = T_ + "    user: '1000:1000'\n    read_only: true\n    cap_drop: [ALL]\n    security_opt: ['no-new-privileges:true']\n"
    ret = [p["cle"] for p in PM.ajoutees(PM.lire(dur), PM.lire(T_))]
    e = code(AP.check_settings, {"reglages": [{"cle": "X", "nom": "x", "type": "texte", "monte": True}]}, {"X": "../../.."})
    ok_h = code(AP.check_settings, {"reglages": [{"cle": "X", "nom": "x", "type": "texte", "monte": True}]}, {}, {"X": "../a"})
    verifier("A67-04", not m1 and dev and dev[0]["niveau"] == "crit" and all(esp) and not mien and ret == ["retrait:app:cap_drop:ALL", "retrait:app:read_only", "retrait:app:user", "retrait:app:no-new-privileges"] and PM.ajoutees(PM.lire(T_), PM.lire(dur)) == []
             and e.status == 400 and ok_h is None, "cible sensible, deux variables, périphérique de volume variable, espace d'une autre app, protections abandonnées : vus ; « .. » refusé dans un réglage monté (une valeur héritée passe)", (m1, dev, esp, mien, ret))
    # A67-03 : faux positifs
    neutres = ["pids_limit: 200", "memswap_limit: 1g", "cpu_shares: 512", "oom_score_adj: 500", "profiles: [x]", "stop_grace_period: 1m", "annotations: {a: b}", "deploy: {restart_policy: {condition: any}}", "labels: {a: b}", "logging: {driver: local}", "healthcheck: {test: [CMD, x]}"]
    faux = [x for x in neutres if PM.ajoutees(PM.lire(T_), PM.lire(T_ + "    " + x + "\n"))]
    D_ = T_ + "    devices: ['%s:/dev/x']\n"
    per = [PM.ajoutees(PM.lire(D_ % "${Z}"), PM.lire(D_ % x)) for x in ("${Z:-/dev/ttyUSB0}", "${Z:-/dev/mem}")]
    s, n = nouveau(("freshrss",))
    cat = "%s/apps/freshrss/compose.yml" % BASE
    vrai_compose = open(cat).read()
    open(cat, "w").write(vrai_compose.rstrip("\n") + "\n    cap_add: [NET_RAW]\n")
    vrai_regl = n.apps.catalog["freshrss"]["reglages"]
    n.apps.catalog["freshrss"]["reglages"] = vrai_regl + [{"cle": "NOUVEAU", "nom": "Nouveau réglage", "type": "texte", "requis": True}]
    e = code(n.apps.update, "freshrss", PM.signature(n.maj.permissions_ajoutees("freshrss")))
    open(cat, "w").write(vrai_compose)
    verifier("A67-03", not faux and per[0] == [] and len(per[1]) == 1 and e.status == 400 and "réglage à remplir d'abord" in e.message and "Nouveau réglage" in e.message and not s.d.verbes(), "clés qui restreignent et clé USB par défaut : pas un ajout ; réglage obligatoire manquant : dit avant de lancer", (faux, per, e and e.message))
    # A67-05
    s, n = nouveau(("freshrss", "minecraft", "2fauth"))
    for c in s.d.c.values():
        if c["app"] == "freshrss" or "init-droits" in c["nom"]:
            c.update(etat="exited", code=0)
    lus = []
    vrai_lire = s.read
    s.read = lambda p, d=None, maxi=None: lus.append(p) or vrai_lire(p, d, maxi)
    tour(n, 60, 5)
    lus.clear()
    s.d.cmds.clear()
    ec = n.maj.mesures.ecritures
    tour(n, 60, 360)
    nb, relus = sum(1 for c in s.d.cmds if c[1] == "inspect"), sum(1 for p in lus if p.startswith(BASE) and p.endswith("compose.yml"))
    ec = n.maj.mesures.ecritures - ec
    s.read = vrai_lire
    verifier("A67-05a", nb <= 75 and relus <= 3 and ec <= 1, "6 h avec une app arrêtée et un service « une fois » : inspect toutes les 5 min, compose gardés en cache, rien d'écrit si rien ne change", (nb, relus, ec))
    s, n = nouveau(("freshrss",))
    for c in s.d.c.values():
        s.files["/proc/%d/cgroup" % c["pid"]] = "3:memory:/docker/%s\n1:name=systemd:/docker/%s\n" % (c["id"], c["id"])
    tour(n, 60, 6)
    s.d.cmds.clear()
    for _ in range(60):
        s.m += 10
        n.maj.sante()
    nb = sum(1 for c in s.d.cmds if c[1] == "inspect")
    verifier("A67-05b", nb <= 1 and n.maj.sante()["apps"][0]["mesure"] is False, "groupes de contrôle v1 : pas d'inspect en boucle, « mesure indisponible »", nb)
    # A67-06
    s, n = nouveau(("jellyfin",), heure(2026, 12, 23, 22, 55))
    n.maj.regler_horaire("jellyfin", H)
    tour(n, 60, 10)
    n.apps.start("jellyfin")
    tour(n, 60, 30)
    n.apps.stop("jellyfin")
    s.d.cmds.clear()
    while s.t < heure(2026, 12, 24, 8):
        tour(n, 120)
    v = s.d.verbes()
    n.state.set("apps_maitrise", {"jellyfin": {"etat_horaire": {"cle": "x", "debut": 1, "fin": 2, "arretee": True}, "cpu": 1.0}})
    tour(n, 60, 20)
    verifier("A67-06a", not v and not s.d.verbes() and etat(n, "jellyfin")["etat"] == "arrete", "arrêtée à la main pendant la fermeture : la tour ne la rallume pas ; marque sans horaire : rien ne démarre", (v, s.d.verbes()))
    douze = ("jellyfin", "freshrss", "vaultwarden", "pihole", "mealie", "gitea", "uptime-kuma", "navidrome", "homepage", "ntfy", "audiobookshelf", "mosquitto")
    s, n = nouveau(douze, heure(2026, 12, 23, 22, 59))
    for a in douze:
        n.maj.regler_horaire(a, H)
    quand_stop = []
    vrai_d = s.d
    s._cmd_docker = lambda argv, e=None: (quand_stop.append(s.m) if argv[-1] == "stop" else None, vrai_d(argv, e))[1]
    tour(n, 2, 120)
    s._cmd_docker = vrai_d
    n.apps.catalog = {k: v_ for k, v_ in n.apps.catalog.items() if k != "jellyfin"}
    while s.t < heure(2026, 12, 24, 7, 20):
        tour(n, 60)
    marche = [c["etat"] for c in s.d.app("jellyfin")]
    verifier("A67-06b", len(quand_stop) == 12 and min(b - a for a, b in zip(quand_stop, quand_stop[1:])) >= 5 and marche == ["running"] and all(etat(n, a)["etat"] == "actif" for a in douze if a != "jellyfin"),
             "12 apps à la même heure : une à la fois, 5 s d'écart ; une app sortie du catalogue rouvre normalement", (quand_stop, marche))
    # A67-07
    s, n = nouveau(("freshrss",))
    s.d.sans_effet = True
    n.maj.regler_limites("freshrss", 1, 512)
    tour(n, 31, 3)
    r1 = etat(n, "freshrss")["maitrise"]["sans_effet"]
    s.d.sans_effet = False
    tour(n, 310)
    r2 = etat(n, "freshrss")["maitrise"]["sans_effet"]
    s.files["/sys/fs/cgroup/cgroup.controllers"] = "cpu io pids\n"
    r3, r4 = etat(n, "freshrss")["maitrise"]["sans_effet"], n.maj.sante()["apps"][0]["sans_effet"]
    r5 = code(n.maj.regler_limites, "freshrss", 1, None)
    s, n = nouveau(("freshrss",))
    vrai_w = s.write

    def plein(p, d, mode=None):
        if p.endswith("limites.yml"):
            raise OSError(28, "No space left on device")
        return vrai_w(p, d, mode)
    s.write = plein
    t = n.maj.regler_limites("freshrss", 1, 512)
    verifier("A67-07", (r1, r2, r3, r4) == ("ecart", None, "noyau", "noyau") and r5 is None and t.state == "erreur" and "n'a pas pu être écrite" in t.message and not s.d.verbes() and n.maj.fiche("freshrss")["cpu"] is None,
             "limite réelle lue sur le conteneur : « sans effet » dit avec sa raison ; surcharge impossible à écrire : échec clair, rien n'a changé", (r1, r2, r3, r4, r5, t.message))
    # A67-08
    s, n = nouveau(("minecraft",))
    ecrit = [0]
    vrai_w = s.write
    s.write = lambda p, d, mode=None: (ecrit.__setitem__(0, ecrit[0] + p.endswith("etat.json")), vrai_w(p, d, mode))[1]
    k = 0
    avant = len(auto(n))
    for _ in range(1800):
        l = []
        for c_ in ("horaire_arret", "boucle", "limite_retiree", "horaire_demarrage"):
            k += 1
            l.append({"id": "%08x" % k, "code": c_, "app": "jellyfin", "detail": "memoire"})
        n.hub.apps_avis.observer([{"nom": "vault", "en_ligne": True, "apps": [], "apps_avis": l}])
        s.t += 2
        s.m += 2
    nb = len([a for a in n.alertes if a["type"] == "app_suivi"]) + len([x for x in auto(n)[avant:] if "horaire" in x])
    verifier("A67-08", nb <= 7 and ecrit[0] <= 7, "un autre Pi qui publie des avis neufs sans arrêt, 1 h : 6 pris en compte, une poignée d'écritures", (nb, ecrit[0]))
    # A67-09
    s, n = nouveau(("freshrss",))
    s.d.logs = "".join("freshrss-1  | 2026-12-23T09:%02d:%02d.0Z ligne %03d %s\n" % (i // 60, i % 60, i + 1, "x " * 3000) for i in range(200))
    r = n.apps.logs("freshrss")
    from ydz.masque import masquer
    CAS = ["Initial admin user: admin / Zebre-42", "the password is Zebre-42", "Generated admin password: Zebre-42", "admin:$apr1$Zebre$42xyzabc", "admin:$2y$05$Zebreabcdefghijk", "user:{SHA}Zebreabc=", "POST https://ntfy.sh/Zebre-42", "password: Zebre 42 !", "Mot de passe est Zebre-42"]
    fuites = [x for x in CAS if "Zebre" in masquer(x)]
    t0 = time.time()
    a = MA.sortie_bornee(System(), ["sh", "-c", "sleep 30 & exec sleep 60"], 1, 1000)
    b = MA.sortie_bornee(System(), [sys.executable, "-c", "import os,sys\nif os.fork()==0:\n os.setsid()\n import time; time.sleep(6)\nelse:\n print('a',flush=True)"], 1, 1000)
    dt = time.time() - t0
    verifier("A67-09", "ligne 200" in r["lignes"][-1] and r["coupe"] and not fuites and not a[1] and dt < 7 and max(map(len, r["lignes"])) < 500, "journal de plus d'1 Mo : la FIN est gardée ; nouveaux masquages ; délai ferme même si un enfant garde la sortie", (r["lignes"][-1][:40], fuites, a, b, round(dt, 1)))
    t0 = time.time()
    pr = PM.lire("services:\n  a:\n    image: x\n" + "a" + " " * 190_000 + "\n")
    verifier("A67-10", PM.illisible(pr) and time.time() - t0 < 1, "ligne de plus de 2 000 caractères : « illisible », tout de suite")
    s, n = nouveau(("minecraft",))
    n.maj.suspendre("minecraft")
    tour(n)
    t = n.apps.update("minecraft")
    e = n.dispatch("POST", "/api/apps/maj/selection", {}, {"apps": [{"id": {"a": 1}, "noeud": "forge"}]}, {"local": True})[0]
    verifier("A67-12", "Elle était suspendue : elle a repris" in t.message and e == 400, "la tâche dit qu'elle a repris une app suspendue ; identifiant qui n'est pas un texte : 400", (t.message, e))

    # ================================================================================================ autres Pi
    s, n = nouveau(("minecraft",))
    MECHANT = {"nom": "vault", "en_ligne": True, "connu": True, "apps": [], "apps_avis": [{"id": "0a0b0c0d", "code": "boucle", "app": "jellyfin", "detail": "<b>x</b>"}, {"id": "zz", "code": "boucle", "app": "jellyfin"}, {"id": "0a0b0c0e", "code": "rm", "app": "x"},
                                                                                       {"id": "0a0b0c0f", "code": "horaire_arret", "app": "<img>"}, 5]}
    for _ in range(3):
        n.hub.apps_avis.observer([MECHANT])
    s, n2 = nouveau(s=s)
    n2.hub.apps_avis.observer([MECHANT])
    al = [a for a in n.alertes if a["type"] == "app_suivi"]
    verifier("N1", len(al) == 1 and al[0]["texte"].startswith("Jellyfin (") and "<b>" not in al[0]["texte"] and not n2.alertes, "avis d'un autre Pi : codes d'une liste fermée, phrase écrite par le hub, une seule fois (même après redémarrage)", (al, n2.alertes))
    f = MA.filtrer_sante({"coeurs": "x", "apps": [{"id": "minecraft", "nom": "<script>", "etat": "zz", "cpu": 1e9, "horaire": {"actif": True}, "options": {"cpu": [1, 9], "memoire": 5}, "piege": 1, "donnees": {"rx": -1}, "reponse": {"ms": "a"}}, {"id": "zz"}, 5]}, n.apps.catalog)
    g = MA.filtrer_donnees({"apps": [{"id": "minecraft", "aujourdhui": [1, "a"], "j7": [5, 6]}, {"id": "zz"}], "reseau_hote": ["<b>", "Home Assistant"], "depuis": "x"}, n.apps.catalog)
    verifier("N2", len(f["apps"]) == 1 and f["apps"][0]["nom"] == "Minecraft" and f["apps"][0]["etat"] == "erreur" and f["apps"][0]["cpu"] is None and f["apps"][0]["options"]["cpu"] == [1] and "piege" not in f["apps"][0]
             and g["apps"][0]["aujourdhui"] == [0, 0] and g["apps"][0]["j7"] == [5, 6] and g["reseau_hote"] == ["Home Assistant"] and g["depuis"] is None, "santé et données d'un autre Pi refaites champ par champ", (f, g))

    # ================================================================================================ R. accès
    s, n = nouveau(("minecraft", "freshrss"))
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        PORT = k.getsockname()[1]
    n.net_only = False
    srv = serve(n, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    ECRAN = {"Cookie": "%s=%s" % (n.local.COOKIE, n.local.cookie_valeur)}

    def http(m, chemin, entetes=None, corps=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, chemin), headers=dict(entetes or {}), method=m, data=json.dumps(corps or {}).encode() if m == "POST" else None)
        try:
            with urllib.request.urlopen(req, timeout=60) as rep:
                return rep.status, json.loads(rep.read())
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}")
    LIMITE, HOR = {"noeud": "forge", "cpu": 1, "memoire": None}, dict(H, noeud="forge")
    NOUV = [("GET", "/api/apps-suivi", {}), ("GET", "/api/apps-donnees", {}), ("POST", "/api/apps/freshrss/limites", LIMITE), ("POST", "/api/apps/freshrss/horaire", HOR),
            ("POST", "/api/apps/freshrss/suspendre", {"noeud": "forge"}), ("POST", "/api/apps/freshrss/reprendre", {"noeud": "forge"}), ("POST", "/api/apps/maj/selection", {"apps": [{"id": "freshrss", "noeud": "forge"}]}),
            ("GET", "/api/apps/freshrss/journal?noeud=forge", {}), ("GET", "/api/agent/apps-suivi", {}), ("GET", "/api/agent/apps-donnees", {}), ("POST", "/api/agent/apps/freshrss/limites", {"cpu": 1, "memoire": None}),
            ("POST", "/api/agent/apps/freshrss/horaire", H), ("POST", "/api/agent/apps/freshrss/suspendre", {}), ("POST", "/api/agent/apps/freshrss/reprendre", {}), ("POST", "/api/agent/apps/maj/selection", {"apps": ["freshrss"]}),
            ("GET", "/api/agent/apps/freshrss/journal", {})]
    motifs = {rx.pattern for m, rx, *_ in ROUTES if re.search(r"limites|horaire\b|suspendre|selection|apps-", rx.pattern)}
    verifier("R1", all(any(re.match(p, c.split("?")[0]) for _, c, _ in NOUV) for p in motifs) and len(motifs) == 9, "l'essai connaît toutes les nouvelles routes", (len(motifs), motifs))
    FORTES = [x for x in NOUV if re.search("limites|horaire|journal", x[1])]
    c0 = {x[1]: http(x[0], x[1], ECRAN, x[2])[0] for x in FORTES}
    verifier("R2", set(c0.values()) == {403}, "avant le premier code PIN : limites, horaire et journal fermés, même sur l'écran", c0)
    http("POST", "/api/auth/pin", ECRAN, {"pin": PIN})
    SESSION = {"Authorization": "Bearer " + http("POST", "/api/auth/connexion", None, {"pin": PIN})[1]["jeton"]}
    jr = re.search(r"ydzr_[A-Za-z0-9_-]+", json.dumps(n.hub.raccourcis.creer({"nom": "Siri", "permissions": ["etat"]}))).group(0)
    s.d.cmds.clear()
    bilan = {nom: {http(m, c, ent, b)[0] for m, c, b in NOUV} for nom, ent in (("rien", {}), ("raccourci", {"Authorization": "Bearer " + jr}), ("faux", {"Authorization": "Bearer xx"}), ("relayé", {"X-Forwarded-For": "1.2.3.4", **ECRAN}))}
    verifier("R3", all(v == {401} for v in bilan.values()) and not s.d.verbes(), "rien sans session, jeton de raccourci refusé partout, écran relayé refusé", bilan)
    cf = {x[1]: http(x[0], x[1], ECRAN, x[2]) for x in FORTES}
    verifier("R4", all(v[0] == 401 and v[1]["code"] == "pin_requis" and v[1]["preuve_forte"] for v in cf.values()), "écran de la tour sans code : limites, horaire, journal demandent le code", {k: v[0] for k, v in cf.items()})
    lib = [http(m, c, ECRAN, b)[0] for m, c, b in NOUV[:2]] + [http("POST", "/api/apps/freshrss/suspendre", ECRAN, {"noeud": "forge"})[0]]
    n.collector.refresh_docker()
    n.tick()
    lib.append(http("POST", "/api/apps/freshrss/reprendre", ECRAN, {"noeud": "forge"})[0])
    lib.append(http("POST", "/api/apps/freshrss/arreter", ECRAN, {"noeud": "forge"})[0])
    n.apps.start("freshrss")
    verifier("R5", lib == [200] * 5, "écran de la tour sans code : lire la santé et les données, suspendre et reprendre (comme arrêter)", lib)
    e = http("POST", "/api/apps/freshrss/mettre-a-jour", ECRAN, {"noeud": "forge", "permissions": "x" * 12})
    e2 = http("POST", "/api/agent/apps/freshrss/mettre-a-jour", ECRAN, {"permissions": "x" * 12})
    verifier("R6", e[0] == e2[0] == 401 and http("POST", "/api/apps/freshrss/mettre-a-jour", ECRAN, {"noeud": "forge"})[0] == 200, "accepter des permissions demande le code ; mettre à jour, non", (e, e2))
    n.maj._lectures.clear()
    co = {}
    for m_, c, b in NOUV[:8]:
        tour(n)
        co[c] = http(m_, c, SESSION, b)[0]
        for _ in range(40):                                              # tâches synchrones ici, mais dans le fil de la requête
            if not n.tasks.busy():
                break
            time.sleep(0.05)
    verifier("R7", set(co.values()) == {200}, "session PIN : tout répond", co)
    j = [e["texte"] for e in n.hub.activite.liste(20, "actions")]
    verifier("R8", "Limites de FreshRSS modifiées sur " in " ".join(j) and any(x.startswith("Horaire de FreshRSS modifié") for x in j) and any(x.startswith("Suspension de FreshRSS") for x in j) and "Mise à jour d'une sélection d'apps" in j, "chaque action est notée, à libellé fixe", j)
    mal = [http("POST", "/api/apps/freshrss/limites", SESSION, b)[0] for b in ({"cpu": 1}, {"cpu": "1; rm", "memoire": None}, {"cpu": 1, "memoire": None, "x": 1}, {"cpu": 1e999, "memoire": None}, {"noeud": "../x", "cpu": 1, "memoire": None})]
    mal += [http("POST", "/api/apps/maj/selection", SESSION, {"apps": x})[0] for x in (None, [], [{"id": "zz", "noeud": "forge"}], [{"id": "minecraft"}], [{"id": "minecraft", "noeud": "../x"}], ["minecraft"])]
    verifier("R9", all(x in (400, 404) for x in mal), "corps invalides refusés", mal)
    pub = json.dumps(visiteur.etat_public(n.hub), ensure_ascii=False)
    verifier("R10", not re.search("maitrise|horaire|suspendue|apps_avis|limite", pub) and not re.search("maitrise|apps_avis", json.dumps(http("GET", "/api/status")[1])), "rien pour les visiteurs, ni dans l'état public d'un Pi")
    srv.shutdown()
    sv, nv = nouveau(("freshrss",), nom="vault", conf="noeuds=forge,vault\nrole=vault\n")
    AG = [x for x in NOUV if x[1].startswith("/api/agent")]
    sans = {nv.dispatch(m, c, {}, b, {"client": "192.168.1.50"})[0] for m, c, b in AG}
    avec = [(c, nv.dispatch(m, c, {}, b, {"client": "192.168.1.20", "sig": True})[0]) for m, c, b in AG if "reprendre" not in c]
    ecr = {nv.dispatch(m, c, {}, b, {"local": True})[0] for m, c, b in AG if re.search("limites|horaire|journal", c)}
    hub = {nv.dispatch(m, c.split("?")[0], {}, b, {"local": True})[0] for m, c, b in NOUV if not c.startswith("/api/agent")}
    verifier("R11", sans == {401} and all(x[1] == 200 for x in avec) and ecr == {401} and hub == {404}, "autre Pi : ordre signé du hub seulement ; ses routes de hub n'existent pas", (sans, avec, ecr, hub))
    visiteur_src = "".join(open(os.path.join(r_, f_), errors="ignore").read() for r_, _, fs in os.walk(BASE + "/ui-visiteur") for f_ in fs)
    verifier("R12", "limites" not in visiteur_src and "apps-suivi" not in visiteur_src, "l'espace visiteurs ne connaît aucune de ces routes")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)%s" % (len(echecs), " : " + ", ".join(echecs) if echecs else " — Tout passe"))
sys.exit(1 if echecs else 0)

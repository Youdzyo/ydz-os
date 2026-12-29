#!/usr/bin/env python3
"""Régression 1.0.66 — « Diagnostic et santé du Pi ».

    python3 securite/regression/1.0.66-sante.py [dossier src]

Démon simulé EN MÉMOIRE (horloge fausse ; serveur HTTP sur un port libre de 127.0.0.1, jamais ydzd --sim). Vérifie :
  D. chaque contrôle (ok, à surveiller, problème, non vérifié par délai ou par panne), un seul diagnostic à la fois, un par
     minute ; F. fichier de diagnostic : aucun secret posé exprès, liste blanche ; A. alimentation (bits, outil absent,
     épisodes, rythme des alertes) ; S. stockage (usure, erreurs, lecture seule, essai d'écriture) ; P. paquets en attente
     sans réseau ; G. agenda (échéances justes, aucune écriture) ; J. journal (preuve forte, masquage, bornes, arguments
     fermés) ; I. intégrité ; R. niveaux d'accès de toutes les routes.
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
TMP = tempfile.mkdtemp(prefix="ydz-1066-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import integrite as IN          # noqa: E402
from ydz import journal_service as JS    # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import materiel as MT           # noqa: E402
from ydz import paquet as PQ             # noqa: E402
from ydz import photos as PH             # noqa: E402
from ydz import sante as SA              # noqa: E402
from ydz import sante_stockage as SS     # noqa: E402
from ydz import sauvegarde as SV         # noqa: E402
from ydz import config, visiteur         # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.masque import masquer           # noqa: E402
from ydz.node import Node, ROUTES        # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import Res, System       # noqa: E402

MJ.DOSSIER = os.path.join(TMP, "maj")
os.makedirs(MJ.DOSSIER)
PQ.JOURNAL = "/var/log/ydz/paquets.log"            # lu à travers le système simulé
PQ.SAUVEGARDES = os.path.join(TMP, "sauvegardes-paquets")
SV.DOSSIER_TMP = os.path.join(TMP, "travail")
PH.DOSSIER = os.path.join(TMP, "cadre-photo")
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
IN.UNITES = os.path.join(TMP, "unites")
os.makedirs(IN.UNITES)
CONF = "noeuds=forge\nrole=forge\n"
PIN = "482915"
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-5s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)[:600]) if detail != "" and not ok else ""),
          flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h, mi, s=0):
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


def code(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return e


class Sys66(SimSystem):
    """Le système simulé, avec des commandes réglables et la liste de tout ce qui est lancé."""

    def __init__(self, nom="forge"):
        SimSystem.__init__(self, nom, BASE)
        self.t, self.m = heure(2027, 3, 10, 12, 0), 1000.0
        self.lancees, self.rep, self.tcp, self.dns, self.absents = [], {}, True, "140.82.121.3", set()
        self.files["/etc/os-release"] = 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nID=debian\n'
        self.files["/proc/sys/kernel/osrelease"] = "6.12.47+rpt-rpi-2712\n"
        self.files["/etc/debian_version"] = "13.1\n"
        self.files["/proc/cpuinfo"] = "".join("processor\t: %d\n" % i for i in range(4)) + "Revision\t: d04171\nSerial\t\t: 10000000deadbeef\n"
        self.files["/proc/stat"] = "cpu  100 0 100 9000 0 0 0 0 0 0\n"

    def now(self):
        return self.t

    def monotonic(self):
        return self.m

    def sleep(self, s):
        self.t += s
        self.m += s

    def which(self, name):
        return None if name in self.absents else SimSystem.which(self, name)

    def run(self, argv, input=None, timeout=30, env=None):
        argv = list(argv)
        self.lancees.append(argv)
        if argv[0] in self.absents:
            return Res(127, "", "commande introuvable")
        for n in range(len(argv), 0, -1):
            if tuple(argv[:n]) in self.rep:
                r = self.rep[tuple(argv[:n])]
                r = r(argv) if callable(r) else r
                return r if isinstance(r, Res) else Res(0, r, "")
        if argv[0] in ("apt-get", "journalctl"):
            return Res(0, "", "")
        return SimSystem.run(self, argv, input, timeout, env)

    def tcp_ouvert(self, ip, port, delai=0.5):
        return self.tcp

    def resolve(self, host):
        return self.dns

    def passerelle(self):
        return "192.168.1.1"


def nouveau(s=None, nom="forge", conf=CONF):
    s = s or Sys66(nom)
    n = Node(s, config.Config(*config.parse_conf(conf)), BASE, sync_tasks=True)
    n.local.open = False
    n.processeur.attendre = lambda x: None
    n.sante.integrite.unites = IN.UNITES
    if n.hub:
        n.hub.notifs.reglages()
        n.hub.fan.hottest = 50.0
        n.alertes = []
        n.hub.relais.append(n.alertes.append)
    return s, n


def avancer(s, sec):
    s.t += sec
    s.m += sec


def ecritures(s):
    """Compte les écritures du système simulé."""
    l, vrai = [], s.write
    s.write = lambda p, d, mode=None: (l.append(p), vrai(p, d, mode))[1]
    return l


def controle(n, ident):
    return next(c[4] for c in SA.CONTROLES if c[0] == ident)(n)


def app_simulee(s, n, conteneurs):
    n._raw = dict(n._raw, docker={"dispo": True, "conteneurs": conteneurs})


try:
    # ================================================================================================ D. diagnostic
    s, n = nouveau()
    n.tick()
    d = n.sante.diagnostic.lancer(attendre=True)
    ids = [r["id"] for r in d["resultats"]]
    verifier("D1", ids == [c[0] for c in SA.CONTROLES] and not d["en_cours"] and all(r["etat"] in SA.ETATS and r["phrase"] for r in d["resultats"]),
             "les %d contrôles se font, chacun avec un état et une phrase" % len(SA.CONTROLES), ids)
    print("      ", {r["id"]: r["etat"] for r in d["resultats"]})
    e = code(n.sante.diagnostic.lancer, True)
    avancer(s, 61)
    ok = code(n.sante.diagnostic.lancer, True)
    verifier("D2", e and e.status == 429 and e.extra.get("attente_s") == 60 and ok is None, "un diagnostic par minute au plus", e and e.message)

    porte = threading.Event()
    n.sante.diagnostic.controles = [("processeur", "Processeur", 5, False, lambda _: (porte.wait(5), SA.C("ok", "x"))[1])]
    avancer(s, 61)
    n.sante.diagnostic.lancer()
    e = code(n.sante.diagnostic.lancer)
    porte.set()
    for _ in range(100):
        if not n.sante.diagnostic.en_cours:
            break
        time.sleep(0.02)
    verifier("D3", e and e.status == 409 and not n.sante.diagnostic.en_cours, "un seul à la fois (409 pendant le premier)")

    bloque = threading.Event()

    def explose(_):
        raise RuntimeError("secret-dans-l-exception")
    n.sante.diagnostic.controles = [("dns", "DNS", 0.2, False, lambda _: bloque.wait(20)), ("heure", "Heure", 2, False, explose),
                                    ("memoire", "Mémoire", 4, False, SA.c_memoire)]
    avancer(s, 61)
    t0 = time.time()
    d = n.sante.diagnostic.lancer(attendre=True)
    r = {x["id"]: x for x in d["resultats"]}
    avancer(s, 61)
    d2 = n.sante.diagnostic.lancer(attendre=True)
    bloque.set()
    verifier("D4", time.time() - t0 < 5 and r["dns"]["etat"] == r["heure"]["etat"] == "non_verifie" and r["memoire"]["etat"] == "ok"
             and "secret" not in json.dumps(d) and "encore bloqué" in d2["resultats"][0]["phrase"],
             "un contrôle bloqué ou en panne est « non vérifié », les autres continuent ; pas de second fil sur un contrôle bloqué", r)
    vieux = SA.DUREE_MAX
    SA.DUREE_MAX = 0.1
    n.sante.diagnostic.controles = [("memoire", "Mémoire", 4, False, lambda _: (time.sleep(0.2), SA.C("ok", "x"))[1])] * 2
    avancer(s, 61)
    d = n.sante.diagnostic.lancer(attendre=True)
    SA.DUREE_MAX = vieux
    n.sante.diagnostic.controles = SA.CONTROLES
    verifier("D5", [x["etat"] for x in d["resultats"]] == ["non_verifie"] * 2, "durée totale bornée")

    # chaque contrôle : les trois états
    attendus = []

    def cas(ident, etat, titre, prepare):
        s_, n_ = nouveau()
        prepare(s_, n_)
        r_ = controle(n_, ident)
        attendus.append(ident)
        verifier("D6", r_["etat"] == etat and (r_["conseil"] or etat not in ("probleme", "surveiller")), "%s : %s" % (ident, titre), r_)
        return r_
    SYNC = "/run/systemd/timesync/synchronized"
    cas("heure", "ok", "synchronisée", lambda s, n: None)
    cas("heure", "surveiller", "pas synchronisée", lambda s, n: (s.files.pop(SYNC), s.files.update({"/run/systemd/timesync/x": ""})))
    cas("heure", "non_verifie", "outil absent", lambda s, n: s.files.pop(SYNC))
    cas("passerelle", "ok", "répond", lambda s, n: None)
    cas("passerelle", "info", "muette", lambda s, n: s.rep.update({("ping",): Res(1)}))
    cas("passerelle", "probleme", "aucune", lambda s, n: setattr(s, "passerelle", lambda: None))
    cas("passerelle", "ok", "modem 4G en direct", lambda s, n: (setattr(s, "passerelle", lambda: None), s.rep.update({("ip", "route"): "default dev wwan0 scope link\n"})))
    cas("dns", "ok", "trouvé", lambda s, n: None)
    cas("dns", "probleme", "muet", lambda s, n: setattr(s, "dns", None))
    cas("internet", "ok", "joignable", lambda s, n: None)
    cas("internet", "probleme", "coupé", lambda s, n: setattr(s, "tcp", False))
    GB = 10 ** 9
    cas("disque", "ok", "de la place", lambda s, n: None)
    cas("disque", "surveiller", "87 %", lambda s, n: s.vfs.update({"/": (100 * GB, 13 * GB)}))
    cas("disque", "probleme", "97 %", lambda s, n: s.vfs.update({"/": (100 * GB, 3 * GB)}))
    cas("disque", "probleme", "lecture seule", lambda s, n: s.files.update({"/proc/mounts": "/dev/sda2 / ext4 ro,noatime 0 0\n"}))
    MEM = "MemTotal: 8000000 kB\nMemAvailable: %d kB\nSwapTotal: 2000000 kB\nSwapFree: %d kB\n"
    cas("memoire", "ok", "libre", lambda s, n: s.files.update({"/proc/meminfo": MEM % (5000000, 2000000)}))
    cas("memoire", "surveiller", "échange plein", lambda s, n: s.files.update({"/proc/meminfo": MEM % (1500000, 100000)}))
    cas("memoire", "probleme", "pleine", lambda s, n: s.files.update({"/proc/meminfo": MEM % (300000, 2000000)}))
    T = "/sys/class/thermal/thermal_zone0/temp"
    cas("temperature", "ok", "50 °C", lambda s, n: s.files.update({T: "50000\n"}))
    cas("temperature", "surveiller", "76 °C", lambda s, n: s.files.update({T: "76000\n"}))
    cas("temperature", "probleme", "84 °C", lambda s, n: s.files.update({T: "84000\n"}))
    cas("temperature", "non_verifie", "illisible", lambda s, n: s.files.update({T: ""}))
    alim = lambda v: lambda s, n: n.sante.alimentation.observer(MT.lire_bits(v))      # noqa: E731
    cas("alimentation", "ok", "suffisante", alim("0x0"))
    cas("alimentation", "surveiller", "a manqué", alim("0x50000"))
    cas("alimentation", "probleme", "manque maintenant", alim("0x50005"))
    cas("alimentation", "surveiller", "chaleur", alim("0x80008"))
    cas("alimentation", "non_verifie", "inconnue", lambda s, n: n.sante.alimentation.observer(None))
    cas("docker", "ok", "répond", lambda s, n: None)
    cas("docker", "probleme", "arrêté", lambda s, n: s.rep.update({("docker", "info"): Res(1)}))
    cas("docker", "probleme", "absent", lambda s, n: s.absents.add("docker"))
    cas("services", "ok", "tournent", lambda s, n: None)
    cas("services", "probleme", "écran en panne", lambda s, n: s.rep.update({("systemctl", "is-active", "ydz-kiosk.service"): Res(3, "failed\n")}))
    cas("services", "surveiller", "écran en route", lambda s, n: s.rep.update({("systemctl", "is-active", "ydz-kiosk.service"): Res(3, "activating\n")}))
    cas("apps", "ok", "tout tourne", lambda s, n: n.tick())
    cas("apps", "probleme", "boucle", lambda s, n: app_simulee(s, n, [{"nom": "x", "etat": "restarting", "app": "minecraft"}]))
    cas("apps", "info", "arrêtée", lambda s, n: app_simulee(s, n, []))
    cas("apps", "non_verifie", "Docker muet", lambda s, n: setattr(n, "_raw", dict(n._raw, docker={"dispo": False})))
    TS = lambda e: {"etat": e, "nom_dns": "t.x.ts.net", "ip": None, "magicdns": True, "certificats": ["t.x.ts.net"]}      # noqa: E731
    cas("acces", "non_verifie", "pas encore lu", lambda s, n: None)
    cas("acces", "surveiller", "coupé", lambda s, n: (setattr(n.hub.acces, "installe", True), setattr(n.hub.acces, "st", TS("Stopped"))))
    cas("acces", "ok", "connecté", lambda s, n: (setattr(n.hub.acces, "installe", True), setattr(n.hub.acces, "st", TS("Running"))))
    cas("sauvegarde", "surveiller", "éteinte", lambda s, n: None)

    def sauv(etat):
        def f(s, n):
            n.state.set("sauvegarde", dict(SV.DEFAUTS, actif=True, hote="192.168.1.23"))
            n.state.set("sauvegarde_etat", etat(int(s.t)))
        return f
    cas("sauvegarde", "ok", "réussie", sauv(lambda t: {"dernier_ok": t - 3600, "suivi_depuis": t - 3600, "derniere": {"t": t - 3600, "ok": True, "verifiee": "oui"}}))
    cas("sauvegarde", "surveiller", "ratée", sauv(lambda t: {"dernier_ok": t - 90000, "suivi_depuis": t - 90000, "derniere": {"t": t - 3600, "ok": False, "erreur": "x"}}))
    cas("sauvegarde", "probleme", "8 jours", sauv(lambda t: {"dernier_ok": t - 8 * 86400 - 60, "suivi_depuis": t - 8 * 86400 - 60, "derniere": {"t": t - 8 * 86400 - 60, "ok": True}}))
    cas("maj_ydz", "ok", "à jour", lambda s, n: None)
    cas("maj_ydz", "surveiller", "en attente", lambda s, n: n.hub.majydz._regler(releases=[{"version": "9.9.1", "nom": "x", "fichier": "paquets/ydz-9.9.1.zip", "taille": 5, "sha256": "0" * 64}]))
    INST = "Inst curl [8.14-1] (8.14-2 Debian:13.1/stable [arm64])\nInst openssl [3.5-1] (3.5-2 Debian-Security:13/stable-security [arm64])\nConf curl (8.14-2)\n"
    cas("paquets", "ok", "à jour", lambda s, n: None)
    cas("paquets", "surveiller", "sécurité", lambda s, n: s.rep.update({("apt-get",): INST}))
    cas("paquets", "info", "ordinaires", lambda s, n: s.rep.update({("apt-get",): INST.splitlines()[0] + "\n"}))
    cas("paquets", "surveiller", "redémarrage", lambda s, n: s.files.update({"/run/reboot-required": ""}))
    cas("paquets", "non_verifie", "apt occupé", lambda s, n: s.rep.update({("apt-get",): Res(100)}))
    cas("demarrage", "info", "cause inconnue", lambda s, n: None)
    cas("demarrage", "info", "arrêt brutal", lambda s, n: setattr(n.sante.demarrage, "cause", "coupure"))
    cas("demarrage", "ok", "normal", lambda s, n: setattr(n.sante.demarrage, "cause", "propre"))

    def cpu(charge, l15, java):
        def f(s, n):
            k = [0]

            def stat():
                k[0] += 1
                return "cpu  %d 0 0 %d 0 0 0 0 0 0\n" % (1000 * k[0] * charge // 100, 1000 * k[0] * (100 - charge) // 100)
            s.files["/proc/stat"] = stat
            s.files["/proc/77/stat"] = lambda: "77 (java) S 1 1 1 0 -1 4 1 0 0 0 %d 0 0 0 20 0 1 0 1 1 1\n" % (1000 * k[0] * java // 100)
            s.files["/proc/77/cgroup"] = "0::/system.slice/docker-%s.scope\n" % ("3f" * 32)
            n.collector.ids = {"3f" * 32: {"nom": "ydz-minecraft-minecraft-1", "app": "minecraft"}}
            n._raw = dict(n._raw, charge=[l15] * 3)
        return f
    cas("processeur", "ok", "calme", cpu(20, 0.5, 10))
    cas("processeur", "surveiller", "pic", cpu(97, 1.0, 90))
    r = cas("processeur", "probleme", "à fond depuis longtemps", cpu(99, 4.2, 95))
    verifier("D7", "Minecraft" in r["phrase"] and r["faits"]["programmes"][0]["nom"] == "java", "le coupable est nommé (processus.py)", r)
    cas("materiel", "surveiller", "un réglage manque", lambda s, n: s.files.update({"/boot/firmware/config.txt": "dtoverlay=pwm,pin=18,func=2\n"}))
    s, n = nouveau()
    n.sante.diagnostic.controles = SA.CONTROLES
    s.lancees.clear()
    n.sante.diagnostic.lancer(attendre=True)
    outils = sorted({a[0] for a in s.lancees})
    verifier("D8", not {"curl", "wget", "ssh", "nmap"} & set(outils) and not any("update" in a or "install" in a for a in s.lancees if a[0].startswith("apt")),
             "aucune commande de réseau ni d'installation", outils)
    s, n = nouveau()
    n.state.set("cle_tour", "x" * 40) if not n.hub else None
    sv, nv = nouveau(Sys66("vault"), conf="noeuds=forge,vault\nrole=vault\n")
    dv = nv.sante.diagnostic.lancer(attendre=True)
    verifier("D9", nv.hub is None and dv["sur"] == len(dv["resultats"]) == len([c for c in SA.CONTROLES if not c[3]])
             and "sauvegarde" not in {r["id"] for r in dv["resultats"]}, "sur un autre Pi : les contrôles du hub ne sont pas faits")

    # ================================================================================================ F. fichier
    s, n = nouveau()
    SECRETS = {"jeton de raccourci": "ydzr_SeCrEtRaCcOuRcI123456", "empreinte du code": "scrypt$abcdef0123456789abcdef",
               "mot de passe": "MotDePasseDuPC-42", "phrase": "phrase-de-chiffrement-secrete", "env": "RCON_PASSWORD_TRES_SECRET",
               "ligne de commande": "--motdepasse=dansLaLigne", "mac": "a4:83:e7:12:34:56", "appareil": "iPhone-de-Justin",
               "hote": "salon-tv", "ip publique": "82.64.12.99", "ip pair": "192.168.1.77", "cle tour": "CLE-DE-LA-TOUR-0123456789",
               "ntfy": "ydz-abcdefghijklmnop", "conteneur": "conteneur-prive-xyz", "journal": "ligne-de-journal-privee", "image": "registre.prive/app",
               "conf": "valeur-de-conf-privee", "disque": "disque-perso-famille", "serie": "10000000deadbeef", "app inconnue": "app-inconnue-zz"}
    n.state.set("raccourcis", [{"id": "a", "nom": SECRETS["appareil"], "empreinte": SECRETS["jeton de raccourci"]}])
    n.state.set("pin", {"empreinte": SECRETS["empreinte du code"]})
    n.state.set("sauvegarde", dict(SV.DEFAUTS, actif=True, hote=SECRETS["hote"], mot_de_passe=SECRETS["mot de passe"], phrase=SECRETS["phrase"]))
    n.state.set("sauvegarde_etat", {"dernier_ok": 5, "derniere": {"t": int(s.t), "ok": False, "erreur": SECRETS["mot de passe"] + SECRETS["hote"]}})
    n.state.set("cle_tour", SECRETS["cle tour"])
    n.state.set("notifications", {"ntfy_sujet": SECRETS["ntfy"], "types": {}})
    n.state.set("apps", {"minecraft": {"reglages": {"RCON": SECRETS["env"]}, "donnees": "/x", "installe_le": 1},
                         SECRETS["app inconnue"]: {"reglages": {}, "donnees": "/x", "installe_le": 1}})
    n.state.set("appareils", {SECRETS["mac"]: {"nom": SECRETS["appareil"]}})
    n.conf.errors = [SECRETS["conf"] + " " + SECRETS["mac"]]
    s.files["/var/log/ydz/install.log"] = "ÉCHEC " + SECRETS["journal"] + "\n"
    s.files["/proc/77/stat"] = "77 (java) S 1 1 1 0 -1 4 1 0 0 0 500 0 0 0 20 0 1 0 1 1 1\n"
    s.files["/proc/77/cmdline"] = "java\0" + SECRETS["ligne de commande"]
    s.files["/proc/77/environ"] = "RCON=" + SECRETS["env"]
    s.rep[("journalctl", "-k")] = "I/O error, dev nvme0n1, sector 1 " + SECRETS["journal"] + "\n"
    s.rep[("rpi-eeprom-config",)] = "WIFI=" + SECRETS["mot de passe"] + "\n"
    s.rep[("docker", "info")] = "28.1.1 " + SECRETS["mot de passe"] + "\n"
    s.files["/etc/os-release"] = 'PRETTY_NAME="Debian %s"\n' % SECRETS["mac"]
    s.disks[0]["label"] = s.disks[0]["model"] = SECRETS["disque"]
    app_simulee(s, n, [{"nom": SECRETS["conteneur"], "image": SECRETS["image"], "etat": "restarting", "app": None},
                       {"nom": "y", "etat": "restarting", "app": SECRETS["app inconnue"]}, {"nom": "z", "etat": "restarting", "app": "minecraft"}])
    n.hub.peers.add("salon-tv", "192.168.1.77", autorise=True)
    n.sante.diagnostic.lancer(attendre=True)
    donnees = n.sante.pour_fichier()
    txt, ctype, nomf = SA.fichier(donnees, n.apps.catalog, s.t, "texte")
    js, ctypej, nomj = SA.fichier(donnees, n.apps.catalog, s.t, "json")
    tout = txt.decode() + js.decode()
    fuites = [k for k, v in SECRETS.items() if v.lower() in tout.lower()]
    verifier("F1", not fuites and "Minecraft" in tout, "aucun des %d secrets posés exprès dans le fichier (texte et JSON)" % len(SECRETS), fuites)
    autres = re.findall(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}|\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b|[0-9a-f]{20,}", tout)
    verifier("F2", not autres and "deadbeef" not in tout and "•" not in tout, "ni MAC, ni adresse, ni longue empreinte ; rien d'ordinaire masqué à tort", autres or re.findall(".*•.*", tout))
    # un fait inconnu, un type faux, un texte hostile : rien n'entre
    faux = {"en_cours": False, "fin": int(s.t), "resultats": [
        {"id": "memoire", "etat": "ok", "phrase": SECRETS["env"], "faits": {"pct": SECRETS["env"], "total_mo": 8000, "secret": SECRETS["env"]}},
        {"id": "apps", "etat": "probleme", "faits": {"boucle": [SECRETS["app inconnue"], "minecraft", {"a": 1}], "installees": True}},
        {"id": "services", "etat": "ok", "faits": {"ydzd": SECRETS["env"]}},
        {"id": "processeur", "etat": "ok", "faits": {"programmes": [{"nom": "java\n" + "z" * 40, "pct": 5, "genre": "app"}, {"nom": "x", "pct": 5, "genre": SECRETS["env"]}]}},
        {"id": SECRETS["env"], "etat": "ok", "faits": {}}, {"id": "heure", "etat": SECRETS["env"], "faits": {"synchronisee": "oui" + SECRETS["env"]}}]}
    t2, _, _ = SA.fichier({"diagnostic": faux, "fiche": {"modele": SECRETS["env"], "role": SECRETS["env"], "version": "1.0.66"}}, n.apps.catalog, s.t, "texte")
    t2 = t2.decode()
    verifier("F3", SECRETS["env"] not in t2 and "8000 Mo" in t2 and "Minecraft" in t2 and SECRETS["app inconnue"] not in t2 and "z" * 20 not in t2,
             "réponse d'un autre Pi : fait inconnu, type faux, app hors catalogue écartés", t2)
    verifier("F4", nomf.endswith(".txt") and nomj.endswith(".json") and "text/plain" in ctype and json.loads(js)["format"] == 1
             and code(SA.fichier, {}, {}, s.t, "texte").status == 409, "texte lisible et JSON ; refusé sans diagnostic")
    LIBRE = [SECRETS["env"], "Texte libre <b>", [SECRETS["env"]], {"nom": "x"}, -500, float("nan")]
    laxistes = [(c, k, v) for c, l in list(SA.BLANCHE.items()) + [("fiche", SA.FICHE)] for k, _, f in l for v in LIBRE if f(v)]
    verifier("F5", not laxistes and set(SA.BLANCHE) == {c[0] for c in SA.CONTROLES}, "la liste blanche couvre chaque contrôle ; aucun champ n'accepte un texte libre", laxistes)

    # ================================================================================================ A. alimentation
    b = MT.lire_bits("throttled=0x50005")
    verifier("A1", b["sous_tension"] and b["bride"] and b["deja_sous_tension"] and b["deja_bride"] and not b["temp_limite"] and not b["limite_freq"]
             and MT.lire_bits("throttled=0x80008")["temp_limite"] and MT.lire_bits("50000")["deja_sous_tension"]
             and MT.lire_bits("n'importe quoi") is None and MT.lire_bits("") is None and MT.lire_bits("throttled=0x0")["brut"] == "0x0", "bits de get_throttled")
    s = Sys66()
    s.absents.add("vcgencmd")
    sans = MT.lire_throttled(s)
    s.files["/sys/class/hwmon/hwmon2/name"] = "rpi_volt\n"
    s.files["/sys/class/hwmon/hwmon2/in0_lcrit_alarm"] = "1\n"
    capteur = MT.lire_throttled(s)
    s.files["/sys/devices/platform/soc/soc:firmware/get_throttled"] = "50000\n"
    noyau = MT.lire_throttled(s)
    verifier("A2", sans is None and capteur["sous_tension"] and capteur["source"] == "capteur" and noyau["source"] == "noyau" and noyau["deja_sous_tension"]
             and MT.tension_entree(s) is None, "vcgencmd absent : fichiers du noyau, sinon « inconnu » sans erreur", (sans, capteur, noyau))
    s = Sys66()
    s.rep[("vcgencmd", "pmic_read_adc")] = "     EXT5V_V volt(24)=5.12345678V\n"
    verifier("A3", MT.tension_entree(s) == 5.12, "tension d'entrée du Pi 5")
    s, n = nouveau()
    s.lancees.clear()
    for _ in range(90):                        # 3 minutes de boucle
        avancer(s, 2)
        n.tick()
    nb = sum(1 for a in s.lancees if a[:2] == ["vcgencmd", "get_throttled"])
    verifier("A4", 2 <= nb <= 4, "lecture une fois par minute au plus", nb)

    n.alertes.clear()
    val = ["0x0"]
    s.rep[("vcgencmd", "get_throttled")] = lambda a: "throttled=%s\n" % val[0]

    def minutes(k):
        for _ in range(k):
            avancer(s, 61)
            n.tick()
    alims = lambda: [a for a in n.alertes if a["type"] == "alimentation"]      # noqa: E731
    minutes(2)
    avant = len(alims())
    w = ecritures(s)
    val[0] = "0x50005"
    minutes(1)
    premier = alims()
    val[0] = "0x50000"
    minutes(1)
    for _ in range(5):                         # cinq autres épisodes en une demi-heure
        val[0] = "0x50005"
        minutes(1)
        val[0] = "0x50000"
        minutes(4)
    r6 = n.sante.alimentation.resume()
    verifier("A5", avant == 0 and len(premier) == 1 and premier[0]["niveau"] == "warn" and "5 V 5 A" in premier[0]["texte"] and len(alims()) == 1
             and r6["episodes"] == 6 and any(a["type"] == "tour" and a["niveau"] == "crit" for a in n.alertes), "première sous-tension : un avertissement ; cinq autres dans la "
             "demi-heure : aucun de plus, compteur à 6 ; « Tour en alerte » jamais supprimée", (len(alims()), r6, n.alertes))
    ecr = [p for p in w if p.endswith("etat.json")]
    avancer(s, 6 * 3600)
    n.tick()
    n.tick()
    deux = len(alims())
    avancer(s, 7 * 3600)
    minutes(3)
    verifier("A6", deux == 2 and len(alims()) == 2 and len(ecr) <= 8, "6 h plus tard, un rappel (épisodes nouveaux), puis plus rien sans nouvel épisode",
             (deux, len(alims()), len(ecr)))
    s2, n2 = nouveau(s)
    n2.tick()
    verifier("A7", not [a for a in n2.alertes if a["type"] == "alimentation"] and n2.sante.alimentation.episodes == 6,
             "redémarrage du démon : compteur gardé, pas de nouvelle alerte")
    s.files[MT.BOOT_ID] = "11111111-2222\n"
    val[0] = "0x0"
    s3, n3 = nouveau(s)
    n3.tick()
    verifier("A8", n3.sante.alimentation.episodes == 0 and not n3.sante.alimentation.resume()["deja_sous_tension"], "redémarrage du Pi : compteur remis à zéro")
    from ydz.notifs import IDS_TYPES, Limiteur
    verifier("A9", {"alimentation", "stockage", "integrite"} <= set(IDS_TYPES) and Limiteur.budget({"type": "alimentation", "niveau": "warn"}) == "alimentation"
             and Limiteur.budget({"type": "integrite", "niveau": "crit"}) == "integrite", "types d'alerte cochables, budgets à part")
    # un autre Pi
    n.alertes.clear()
    pair = {"nom": "vault", "en_ligne": True, "sante": {"alimentation": {"connu": True, "sous_tension": False, "deja_sous_tension": True, "episodes": 2, "boot": "abc"},
                                                       "stockage": [{"id": "sda", "nom": "<b>films</b>", "erreurs": 3, "usure_pct": 91, "sain": False, "lecture_seule": True}, "x", None],
                                                       "integrite": {"etat": "modifie", "nb": 2, "unites": 0, "sig": "0123456789ab"}}}
    n.hub.alertes_sante.observer([pair])
    n.hub.alertes_sante.observer([pair, {"nom": "vault", "en_ligne": True, "sante": {"alimentation": 5, "stockage": {"a": 1}, "integrite": []}}])
    ty = [(a["type"], a["niveau"]) for a in n.alertes]
    verifier("A10", sorted(ty) == sorted([("stockage", "crit"), ("integrite", "crit")]) and "films" not in str(n.alertes),
             "alertes d'un autre Pi : une par type (stockage groupé), épisodes d'avant ignorés, réponses malformées ignorées", ty)

    # --- cause du démarrage
    s, n = nouveau()
    c1 = n.sante.demarrage.noter()
    s.files[MT.BOOT_ID] = "b2\n"
    c2 = nouveau(s)[1].sante.demarrage.noter()
    n = nouveau(s)[1]
    n.sante.demarrage.noter()
    n.shutdown(system_halting=True)
    s.files[MT.BOOT_ID] = "b3\n"
    c3 = nouveau(s)[1].sante.demarrage.noter()
    s.files[MT.BOOT_ID] = "b4\n"
    s.files[MT.DT + "/chosen/power/power_reset"] = b"\0\0\0\2"
    c4 = nouveau(s)[1].sante.demarrage.noter()
    c5 = nouveau(s)[1].sante.demarrage.noter()
    verifier("A11", (c1, c2, c3, c4, c5) == ("inconnue", "coupure", "propre", "coupure", "coupure") and nouveau(s)[1].sante.demarrage.puce() == 2, "cause du dernier démarrage", (c1, c2, c3, c4, c5))

    # --- fiche matériel
    s.files[MT.DT + "/serial-number"] = "10000000deadbeef\0"
    s.files[MT.DT + "/chosen/bootloader/version"] = "a1b2c3d4e5f60718\0"
    s.files[MT.DT + "/chosen/bootloader/build-timestamp"] = (1757000000).to_bytes(4, "big")
    s.files[MT.DT + "/chosen/power/max_current"] = (5000).to_bytes(4, "big")
    n = nouveau(s)[1]
    f = n.sante.materiel.fiche()
    verifier("A12", f["serie"] == "••••beef" and "10000000" not in json.dumps(n.sante.status()) and f["revision"] == "d04171" and f["firmware_version"] == "a1b2c3d4"
             and f["firmware_date"] == 1757000000 and f["alim_annoncee_ma"] == 5000 and f["noyau"].startswith("6.12") and f["memoire"], "fiche matériel, numéro de série masqué", f)

    # ================================================================================================ S. stockage
    verifier("S1", SS.usure_mmc("0x01 0x02", "0x01") == 20 and SS.usure_mmc("0x0b 0x01", "") == 100 and SS.usure_mmc("0x01 0x01", "0x03") == 95
             and SS.usure_mmc("", "") is None and SS.usure_mmc("zz", "zz") is None and SS.usure_mmc("0x00 0x00", "0x00") is None, "usure d'une carte SD / eMMC")
    LOG = ("I/O error, dev sda, sector 5 op 0x1\nBuffer I/O error on dev sda2, logical block 3\nEXT4-fs error (device nvme0n1p2): x\nusb 1-1: reset\n"
           "I/O error, dev loop0, sector 1\n")
    verifier("S2", SS.compter_erreurs(LOG) == {"sda": 2, "nvme0n1": 1} and SS.compter_erreurs("I/O error, dev sda, x\n" * 5000)["sda"] == 999,
             "erreurs du noyau comptées par disque, compte borné", SS.compter_erreurs(LOG))
    verifier("S3", SS.montages_suivis("/dev/sda2 / ext4 ro,noatime 0 0\n/dev/sdb1 /srv/ydz/films ext4 rw,errors=remount-ro 0 0\n/dev/sda1 /boot/firmware vfat ro 0 0\n/dev/sdc1 /media/cle vfat ro 0 0\n/dev/loop3 /srv/ydz/iso ext4 ro 0 0\n/dev/sr0 /srv/ydz/cd iso9660 ro 0 0\n") == {"sda": True, "sdb": False},
             "lecture seule : le système, pas « errors=remount-ro » ni /boot")
    from ydz.storage import parse_smart
    sm = parse_smart(json.dumps({"smart_status": {"passed": True}, "ata_smart_attributes": {"table": [{"id": 231, "name": "SSD_Life_Left", "value": 12, "raw": {"value": 1}}]}}))
    verifier("S4", sm["usure_pct"] == 88 and SS.lire_nvme('{"percent_used": 7, "temperature": 310}') == {"usure_pct": 7, "temp": 37} and SS.lire_nvme("[]") is None,
             "usure d'un SSD SATA/USB (smartctl) et d'un NVMe (nvme)")
    s, n = nouveau()
    st = n.sante.stockage
    s.lancees.clear()
    l1 = st.relever()
    k = len(s.lancees)
    st.relever()
    avancer(s, 1800)
    st.relever()
    verifier("S5", l1 and l1[0]["systeme"] and len(s.lancees) == k and l1[0]["temp"], "relevé au plus une fois par heure", l1)
    s, n = nouveau()
    s.absents |= {"smartctl", "nvme"}
    l = n.sante.stockage.relever()
    r = controle(n, "stockage")
    verifier("S6", all(d["usure_pct"] is None and d["usure_note"] == SS.SANS_USURE for d in l) and r["etat"] == "ok" and "n'est pas disponible" in r["phrase"]
             and not any(a[0] in ("smartctl", "nvme", "apt-get") for a in s.lancees), "outils absents : « non disponible », rien d'installé ni de lancé", r)

    def disque(**k):
        s, n = nouveau()
        n.tick()
        n.sante.stockage.relever()
        n.sante.stockage.disques[0].update(k)
        return s, n
    etats = {}
    for nom, k in (("sain", {}), ("use", {"usure_pct": 84}), ("fini", {"usure_pct": 99}), ("erreurs", {"erreurs": 2}), ("panne", {"sain": False})):
        s, n = disque(**k)
        etats[nom] = controle(n, "stockage")["etat"]
        for _ in range(3):
            n.tick()
        etats[nom] += "/" + ",".join(a["niveau"] for a in n.alertes if a["type"] == "stockage")
    verifier("S7", etats == {"sain": "ok/", "use": "surveiller/warn", "fini": "probleme/warn", "erreurs": "surveiller/warn", "panne": "probleme/crit"},
             "états et alertes : une seule par cause", etats)
    s, n = nouveau()
    n.tick()
    n.sante.stockage.relever()
    s.files["/proc/mounts"] = "/dev/nvme0n1p2 / ext4 ro,noatime 0 0\n"

    def refuse(*a, **k):
        raise OSError("lecture seule")
    n.state._save = refuse
    for _ in range(5):
        avancer(s, 2)
        n.tick()
    ro = [a for a in n.alertes if a["type"] == "stockage"]
    verifier("S8", len(ro) == 1 and ro[0]["niveau"] == "crit" and "lecture seule" in ro[0]["texte"] and "I/O" not in ro[0]["texte"],
             "lecture seule vue tout de suite, une seule alerte même si l'état ne peut plus s'écrire", ro)
    # essai d'écriture : le VRAI code, dans un dossier d'essai
    vrai = System()
    dos = os.path.join(TMP, "essai")
    os.makedirs(dos)
    vus = []
    w0 = os.write
    os.write = lambda fd, b: (vus.append(os.listdir(dos)), w0(fd, b))[1]
    try:
        res = vrai.essai_ecriture(dos, 3 * 1024 * 1024 + 17)
        reste1 = os.listdir(dos)

        def plein(fd, b):
            raise OSError(28, "plein")
        os.write = plein
        res2 = vrai.essai_ecriture(dos, 1024 * 1024)
    finally:
        os.write = w0
    verifier("S9", res and res[0] == 3 * 1024 * 1024 + 17 and res[1] > 0 and res2 is None and not reste1 and not os.listdir(dos) and vus and not any(vus)
             and vrai.essai_ecriture(os.path.join(TMP, "absent"), 5) is None, "fichier d'essai sans nom dès l'ouverture : rien ne reste, même disque plein ou démon tué")
    s, n = nouveau()
    n.sante.stockage.relever()
    t = n.sante.stockage.essayer()
    e1 = code(n.sante.stockage.essayer)
    n = nouveau(s)[1]
    e2 = code(n.sante.stockage.essayer)
    avancer(s, 3601)
    ok = code(n.sante.stockage.essayer)
    avancer(s, 3601)
    s.vfs["/"] = (100 * GB, 150 * 10 ** 6)
    appels = []
    s.essai_ecriture = lambda *a, **k: appels.append(a)
    e3 = code(n.sante.stockage.essayer)
    verifier("S10", t.state == "ok" and "Mo/s" in t.message and e1.status == e2.status == 429 and ok is None and e3.code == "place" and not appels,
             "un par heure (même après un redémarrage du démon), refusé sans place avant d'écrire", (t.message, e1, e2, ok, e3))
    verifier("S11", SS.verdict(95, "usb") == ("ok", "correct pour un SSD USB") and SS.verdict(3, "sd")[1].startswith("bien plus lent que prévu pour une carte SD") and "USB" not in SS.verdict(60, "nvme")[1], "verdicts en clair")

    # ================================================================================================ P. paquets
    s, n = nouveau()
    s.rep[("apt-get",)] = INST
    s.files["@date:" + MT.LISTES_APT] = 1700000000
    s.lancees.clear()
    p = n.sante.paquets
    e = p.compter()
    cmds = [a for a in s.lancees if a[0].startswith("apt")]
    verifier("P1", e["nb"] == 2 and e["securite"] == 1 and e["listes"] == 1700000000 and cmds == [MT.CMD_PAQUETS] and "-s" in cmds[0] and "update" not in cmds[0] and "-y" not in cmds[0],
             "compte par simulation locale : jamais d'update ni d'installation", (e, cmds))
    d1 = p.du()
    avancer(s, 86401)
    verifier("P2", d1 is False and p.du() and p.lancer() is not None and p.lancer() is None and p.status()["commande"] == "sudo apt update && sudo apt full-upgrade",
             "une fois par jour, et à la demande (une fois par heure au plus) ; la commande est montrée, pas lancée")

    # ================================================================================================ G. agenda
    s, n = nouveau()
    h = n.hub
    s.t = heure(2027, 3, 10, 21, 0)                 # mercredi
    n.state.set("sauvegarde", dict(SV.DEFAUTS, actif=True, hote="192.168.1.23", heure="03:00", mode="heure"))
    h.quotidien.agir({"action": "regler", "nom": "Poubelles <b>", "heure": "07:15", "frequence": "semaine", "jours": ["jeu"]})
    h.horloge.agir({"action": "reveil_regler", "heure": "06:45", "jours": [], "nom": "Lycée", "actif": True})
    h.horloge.agir({"action": "minuteur", "duree_s": 600, "nom": "Pâtes"})
    h.modes.agir({"mode": "cinema", "duree": "1h"})
    h.majydz.prochaine = s.m + 7200
    h.reseau._prochain_controle = s.m + 1800
    n.sante.integrite.resultat = {"etat": "ok", "nb": 0, "sig": None, "t": int(s.t) - 80000}
    h.sauvegarde.reglages()                          # tire le mot de passe du compte la toute première fois (comme /api/etat)
    w = ecritures(s)
    s.lancees.clear()
    avant = json.dumps(n.state.d, sort_keys=True, default=str)
    a = h.agenda_tour.liste()
    T0 = lambda j, hh, mm=0: int(heure(2027, 3, j, hh, mm))      # noqa: E731
    par = {x["nom"]: x for x in a["taches"]}
    att = {"Sauvegarde vers le PC": T0(11, 3), "Poubelles ‹b›": T0(11, 7, 15), "Réveil « Lycée »": T0(11, 6, 45), "Minuteur « Pâtes »": T0(10, 21, 10),
           "Fin du mode Cinéma": T0(10, 22), "Recherche d'une mise à jour de YDZ OS": T0(10, 23), "Mesure du débit Internet": T0(10, 21, 30),
           "Rapport de la semaine": T0(15, 8), "Rapport du mois": int(heure(2027, 4, 1, 9, 0)), "Vérification des fichiers de YDZ OS": int(s.t) - 80000 + 86400,
           "Recherche de nouvelles versions des apps": T0(11, 5)}
    ecarts = {k: (par.get(k) or {}).get("quand") for k, v in att.items() if (par.get(k) or {}).get("quand") != v}
    verifier("G1", not ecarts and not a["illisibles"], "échéances justes (sauvegarde, rappel, réveil, minuteur, mode, mise à jour, débit, rapports, intégrité, apps)", (ecarts, a["illisibles"], sorted(par)))
    verifier("G2", [x["quand"] for x in a["taches"]] == sorted(x["quand"] for x in a["taches"]) and par["Sauvegarde vers le PC"]["nuit"] and par["Poubelles ‹b›"]["nuit"]
             and not par["Minuteur « Pâtes »"]["nuit"] and not par["Rapport du mois"]["nuit"], "triées, « cette nuit » de 22 h à 8 h")
    verifier("G3", not w and not s.lancees and json.dumps(n.state.d, sort_keys=True, default=str) == avant, "aucune écriture, aucune commande", (w, s.lancees))
    verifier("G4", "Contrôle de la santé du stockage" not in par and "Compte des mises à jour du système" not in par and not any(x["genre"] == "installation" for x in a["taches"]),
             "une échéance inconnue n'est pas inventée")
    n.state.set("sauvegarde", dict(n.state.get("sauvegarde"), mode="pc_allume"))
    h.agents.programmes_publics = lambda: 1 / 0
    a = h.agenda_tour.liste()
    verifier("G5", any("PC sera allumé" in x["detail"] for x in a["sans_heure"]) and a["illisibles"] == ["missions"] and a["taches"], "« dès que le PC sera allumé » sans heure ; un module en panne ne cache pas les autres", a["sans_heure"])
    h.majydz._regler(auto_nuit=True)
    h.majydz.pretes = lambda: ["9.9.1"]
    p1 = h.majydz.prochaine_installation()
    s.t = heure(2027, 3, 11, 4, 20)
    p2 = h.majydz.prochaine_installation()
    h.majydz._regler(nuit_jour="2027-03-11")
    p3 = h.majydz.prochaine_installation()
    verifier("G6", p1 == (T0(11, 4), ["9.9.1"]) and p2[0] == int(s.t) and p3[0] == T0(12, 4), "installation de nuit : ce soir, maintenant, demain si déjà faite", (p1, p2, p3))

    # ================================================================================================ J. journal
    s, n = nouveau()
    j = n.hub.journal_service
    HOSTILE = '<img src=x onerror=alert(1)>\x1b[31m\u202e'

    def ligne(msg, p=6, t=1800000000):
        return json.dumps({"MESSAGE": msg, "PRIORITY": str(p), "__REALTIME_TIMESTAMP": str(t * 1000000), "_CMDLINE": "secret-cmdline"})
    s.rep[("journalctl", "-u")] = "\n".join([
        ligne("appel avec ydzr_AbCdEf0123456789xyz"), ligne("Authorization: Bearer aaa.bbb.ccc"), ligne("mot de passe : soleil couchant 42"), ligne("password=hunter2 ok"),
        ligne("client 82.64.12.99 et 192.168.1.4 et 2a01:e0a:1:2::9"), ligne("voisin a4:83:e7:12:34:56"), ligne("cle_tour=Zm9vYmFy"), ligne(HOSTILE, 3),
        ligne(list(b"octets \xff bruts"), 4), ligne(None), "pas du json", ligne("empreinte 3fa85f6457174562b3fc2c963f66afa6"), ligne("x" * 3000)]) + "\n"
    s.rep[("journalctl", "--list-boots")] = json.dumps([{"index": -1, "boot_id": "a", "first_entry": 1799000000000000, "last_entry": 1799900000000000},
                                                        {"index": 0, "boot_id": "b", "first_entry": 1799900100000000, "last_entry": 1800000000000000}])
    s.lancees.clear()
    r = j.lire("ydzd", "tout")
    t = "\n".join(x["texte"] for x in r["lignes"])
    fuites = [x for x in ("AbCdEf", "aaa.bbb", "soleil", "couchant", "hunter2", "82.64", "2a01", "a4:83", "Zm9v", "3fa85f", "secret-cmdline", "\x1b", "\u202e") if x in t]
    verifier("J1", not fuites and "192.168.1.4" in t and "<img src=x" in t and "octets" in t, "jetons, clés, mots de passe, adresses publiques et MAC masqués ; caractères de contrôle retirés", (fuites, t))
    verifier("J2", [x["niveau"] for x in r["lignes"] if "<img" in x["texte"]] == ["erreur"] and max(len(x["texte"]) for x in r["lignes"]) <= 400
             and [b["actuel"] for b in r["demarrages"]] == [True, False], "gravité, longueur bornée, derniers démarrages", r["demarrages"])
    permis = {tuple(JS.commande(a_, g)) for a_ in ("ydzd", "ecran", "terminal") for g in JS.GRAVITES} | {tuple(JS.CMD_DEMARRAGES)}
    verifier("J3", {tuple(a_) for a_ in s.lancees} <= permis and not any(x in ("-f", "--follow") for c in permis for x in c), "arguments en liste fermée, jamais de suivi", s.lancees)
    s.lancees.clear()
    refus = [code(j.lire, *x) for x in (("ydzd.service", "tout"), ("ssh", "tout"), ("--file=/etc/shadow", "tout"), ("ydzd", "7"), ("ydzd", "-p debug"), (None, "tout"), ({"a": 1}, "tout"), ("ydzd", ["tout"]))]
    verifier("J4", all(x and x.status == 400 for x in refus) and not s.lancees, "service ou gravité hors liste : refusés avant toute commande")
    avancer(s, 61)
    s.rep[("journalctl", "-u")] = "\n".join(ligne("ligne %d %s" % (i, "mot " * 90)) for i in range(5000))
    r = j.lire("ecran", "erreurs")
    verifier("J5", len(r["lignes"]) <= 300 and sum(len(x["texte"]) for x in r["lignes"]) <= 60000 and r["coupe"] and "ligne 4999" in r["lignes"][-1]["texte"]
             and any(a_[-2:] == ["-p", "err"] for a_ in s.lancees), "300 lignes et 60 000 caractères au plus, les plus récentes", len(r["lignes"]))
    e = [code(j.lire, "ydzd", "tout") for _ in range(6)]
    verifier("J6", e[:5] == [None] * 5 and e[5] and e[5].status == 429, "6 lectures par minute", e)
    avancer(s, 61)
    s.files[PQ.JOURNAL] = "2027-03-10 04:00:01 chaîne de mises à jour (nuit) : 1.0.66\n2027-03-10 04:01:02 apres.sh : ÉCHEC token=abcd\n"
    r, r2 = j.lire("maj", "tout"), j.lire("maj", "erreurs")
    verifier("J7", [x["niveau"] for x in r["lignes"]] == ["info", "erreur"] and r["lignes"][0]["t"] == int(heure(2027, 3, 10, 4, 0, 1)) and "abcd" not in str(r) and len(r2["lignes"]) == 1,
             "mises à jour : fin de paquets.log, masquée", r["lignes"])
    s.rep[("journalctl", "-u")] = Res(124, "", "délai")
    s.rep[("journalctl", "--list-boots")] = "pas du json"
    j._demarrages = None
    r = j.lire("ydzd", "tout")
    verifier("J8", r["lignes"] == [] and r["note"] and r["demarrages"] == [], "journal muet : dit, sans erreur")
    t0 = time.time()
    for x in ("a" * 8000, "pin" * 2700, "a-" * 4000, ":" * 8000, "1." * 4000, "--key " * 1300, "password" * 1000, "https://" * 1000, "a1" * 4000, "aa:" * 2700):
        masquer(x)
    verifier("J9", time.time() - t0 < 3, "masquage : pas d'emballement sur une ligne hostile", round(time.time() - t0, 2))

    # ================================================================================================ I. intégrité
    s, n = nouveau()
    i = n.sante.integrite
    r0 = i.verifier()
    ref = s.files[IN.FICHIER]
    r1 = i.verifier()
    verifier("I1", r0["etat"] == "reference" and r1["etat"] == "ok" and s.files[IN.FICHIER] == ref and r1["fichiers"] > 300, "première fois : référence ; ensuite : intact, sans réécriture", (r0["etat"], r1["etat"], r1["fichiers"]))
    cible = os.path.join(BASE, "ui", "js", "outils.js")
    orig = open(cible, "rb").read()
    open(cible, "ab").write(b"//")
    open(os.path.join(BASE, "lib", "ydz", "nou\nveau.py"), "w").write("x")
    os.rename(os.path.join(BASE, "bin", "ydz-visiteur"), os.path.join(TMP, "retire"))
    os.makedirs(os.path.join(BASE, "lib", "ydz", "__pycache__"), exist_ok=True)
    open(os.path.join(BASE, "lib", "ydz", "__pycache__", "a.pyc"), "w").write("x")
    open(os.path.join(IN.UNITES, "ydz-intrus.service"), "w").write("[Service]\n")
    shutil.copy(os.path.join(BASE, "systemd", "ydz-terminal.service"), IN.UNITES)
    r = i.verifier()
    verifier("I2", r["etat"] == "modifie" and r["modifies"] == ["ui/js/outils.js"] and len(r["ajoutes"]) == 2 and "systemd:ydz-intrus.service" in r["ajoutes"]
             and r["disparus"] == ["bin/ydz-visiteur"] and r["nb"] == 3 and r["unites"] == 1 and "\n" not in str(i.detail()["ajoutes"][0]), "modifié, ajouté, disparu ; __pycache__ et l'unité du terminal (identique au modèle) ignorés", r)
    n.tick()
    n.tick()
    al = [a for a in n.alertes if a["type"] == "integrite"]
    snap = json.dumps(n.hub.snapshot(n.status()), ensure_ascii=False, default=str)
    verifier("I3", len(al) == 1 and al[0]["niveau"] == "crit" and "3 fichiers" in al[0]["texte"] and "outils" not in al[0]["texte"] and "ydz-intrus" not in snap,
             "une alerte critique avec le nombre, jamais la liste (ni dans la notification, ni dans /api/etat)", al)
    verifier("I4", controle(n, "integrite")["etat"] == "probleme", "le diagnostic le dit")
    n2 = nouveau(s)[1]
    n2.sante.integrite.verifier()
    n2.tick()
    verifier("I5", not [a for a in n2.alertes if a["type"] == "integrite"], "même modification après un redémarrage : pas de deuxième alerte")
    v = open(os.path.join(BASE, "VERSION")).read()
    open(os.path.join(BASE, "VERSION"), "w").write("9.9.9\n")
    r = i.verifier()
    verifier("I6", r["etat"] == "reference" and i.verifier()["etat"] == "ok", "nouvelle version : nouvelle référence, pas d'alerte")
    os.makedirs(os.path.join(PQ.SAUVEGARDES, "20270310-120000"))
    man = os.path.join(PQ.SAUVEGARDES, "20270310-120000", PQ.MANIFESTE)
    json.dump({"en_cours": True}, open(man, "w"))
    open(cible, "wb").write(orig)
    try:
        i.verifier()
        ab = False
    except IN.Abandon:
        ab = True
    json.dump({"en_cours": False}, open(man, "w"))
    r = i.verifier()
    verifier("I7", ab and r["etat"] == "reference", "paquet en cours de copie : rien n'est conclu ; paquet installé sans changement de version : nouvelle référence", r)
    s.files[IN.FICHIER] = s.files[IN.FICHIER].replace('"ui/js/outils.js"', '"ui/js/outils2.js"')
    n.state.set("integrite_modifie", False)
    r = i.verifier()
    n.alertes.clear()
    avancer(s, 6 * 3600 + 1)
    n.tick()
    s.files[IN.FICHIER] = "{abîmé"
    r2 = i.verifier()
    verifier("I8", r["etat"] == r2["etat"] == "refaite" and [a["niveau"] for a in n.alertes if a["type"] == "integrite"] == ["warn"] and i.verifier()["etat"] == "ok",
             "référence abîmée : reconnue, refaite, et dite", (r["etat"], r2["etat"]))
    os.symlink("/etc/passwd", os.path.join(BASE, "ui", "lien"))
    os.mkfifo(os.path.join(BASE, "ui", "tube"))
    r = i.verifier()
    verifier("I9", sorted(r["ajoutes"]) == ["ui/lien", "ui/tube"], "lien symbolique et tube : signalés, jamais suivis ni ouverts", r)
    try:
        i.verifier(delai=0.0)
        ab = False
    except IN.Abandon:
        ab = True
    dodo = []
    i.dormir = dodo.append
    i.verifier(pause=True)
    verifier("I10", ab and len(dodo) >= 5, "délai respecté ; lecture étalée en tâche de fond (%d pauses)" % len(dodo))
    os.unlink(os.path.join(BASE, "ui", "lien"))
    os.unlink(os.path.join(BASE, "ui", "tube"))
    os.unlink(os.path.join(BASE, "lib", "ydz", "nou\nveau.py"))
    shutil.move(os.path.join(TMP, "retire"), os.path.join(BASE, "bin", "ydz-visiteur"))
    open(os.path.join(BASE, "VERSION"), "w").write(v)
    # fil de fond : ce qui est dû, une fois
    s, n = nouveau()
    n.sante.fond()
    s.lancees.clear()
    w = ecritures(s)
    for _ in range(20):
        avancer(s, 60)
        n.sante.fond()
    verifier("I11", not w and not s.lancees and n.sante.integrite.resultat and n.sante.stockage.t, "fil de fond : rien de refait dans l'heure, aucune écriture", (w, s.lancees))

    # ================================================================================================ A66. corrections de l'audit
    def tours(s, n, nb, sec=2):
        for _ in range(nb):
            avancer(s, sec)
            n.tick()

    def sante(n):
        return [a for a in n.alertes if a["type"] in ("alimentation", "stockage", "integrite", "tour")]
    # cas central : la mise à jour s'installe sur une tour saine qui a déjà : le bit 16, un montage « ro » voulu, une unité
    # modifiée à la main et un fichier d'éditeur
    for f in os.listdir(IN.UNITES):
        os.unlink(os.path.join(IN.UNITES, f))
    open(os.path.join(IN.UNITES, "ydz-kiosk.service"), "w").write("[Service]\n# retouchée à la main\n")
    val = ["0x50000"]
    s = Sys66()
    s.rep[("vcgencmd", "get_throttled")] = lambda a: "throttled=%s\n" % val[0]
    s, n = nouveau(s)
    MONTS = "/dev/nvme0n1p2 / ext4 rw,noatime 0 0\n/dev/sdb1 /media/justin/CLE vfat ro 0 0\n/dev/sr0 /media/cd iso9660 ro 0 0\n/dev/loop7 /mnt/iso udf ro 0 0\n/dev/sdc1 /srv/ydz/archives ext4 ro 0 0\n"
    s.files["/proc/mounts"] = MONTS
    s.files["/etc/fstab"] = "PARTUUID=a / ext4 defaults 0 1\nUUID=b /srv/ydz/archives ext4 ro,nofail 0 2\n"
    n.hub.modes.agir({"mode": "vacances", "retour": "2027-03-20"})
    n.alertes.clear()
    n.sante.fond()
    tours(s, n, 60)
    n.sante.fond()
    tours(s, n, 60, 600)
    n.sante.fond()
    s2, n2 = nouveau(s)                       # redémarrage du démon, puis du Pi
    s.files[MT.BOOT_ID] = "f00d\n"
    s3, n3 = nouveau(s)
    for m in (n2, n3):
        m.sante.demarrage.noter()
        m.sante.fond()
        tours(s, m, 60)
    r = [controle(n, "disque")["etat"], controle(n, "stockage")["etat"]]
    verifier("A66", not sante(n) and not sante(n2) and not sante(n3) and r == ["ok", "ok"], "installation et redémarrages sur une tour saine (bit 16 déjà là, disque « ro » voulu, "
             "unité retouchée, mode Vacances) : AUCUNE alerte", (sante(n), sante(n2), sante(n3), r))
    # A66-01
    a = n.sante.alimentation.resume()
    ph = controle(n, "alimentation")["phrase"]
    n.hub.modes.agir({"mode": "normal"})
    n.alertes.clear()
    val[0] = "0x50005"
    tours(s, n, 121, 120)                     # 4 h de sous-tension continue
    al = [x for x in n.alertes if x["type"] == "alimentation"]
    verifier("A66-01", a["deja_sous_tension"] and a["episodes"] == 0 and a["dernier"] is None and "moment inconnu" in ph and 4 <= len(al) <= 5 and {x["niveau"] for x in al} == {"warn"}
             and "en ce moment" in al[0]["texte"] and any(x["type"] == "tour" for x in n.alertes), "bit 16 déjà là : montré sans date ; sous-tension en cours : une alerte par heure, « Tour en alerte » gardée", (a, ph, len(al)))
    val[0] = "0x0"
    s, n = nouveau()
    s.rep[("vcgencmd", "get_throttled")] = lambda a: "throttled=%s\n" % val[0]
    tours(s, n, 40)
    val[0] = "0x10000"
    tours(s, n, 40)
    b1 = [x["niveau"] for x in n.alertes if x["type"] == "alimentation"]
    n.hub.modes.agir({"mode": "vacances", "retour": "2027-03-20"})
    n.alertes.clear()
    val[0] = "0x10001"
    tours(s, n, 40)
    b2 = [x["niveau"] for x in n.alertes if x["type"] == "alimentation"]
    verifier("A66-01b", b1 == ["warn"] and b2 == ["crit"], "bit 16 qui APPARAÎT : un avertissement ; en cours, malgré la fenêtre de 6 h et en Vacances : critique", (b1, b2))
    n.hub.modes.agir({"mode": "normal"})
    s6 = Sys66()
    s6.files["/proc/uptime"] = "40.0 0\n"
    s6, n6 = nouveau(s6)
    tours(s6, n6, 40)
    s6.rep[("vcgencmd", "get_throttled")] = "throttled=0x10000\n"
    tours(s6, n6, 60)
    verifier("A66-01c", not sante(n6) and n6.sante.alimentation.resume()["deja_sous_tension"], "creux bref dans les 10 premières minutes d'allumage (disques qui se lancent) : montré, pas annoncé", sante(n6))
    # A66-02
    s, n = nouveau()
    s.files["/proc/mounts"] = MONTS
    tours(s, n, 3)
    s.files["/proc/mounts"] = MONTS.replace("/ ext4 rw", "/ ext4 ro")
    tours(s, n, 100)
    x1 = [x for x in n.alertes if x["type"] == "stockage"]
    s4, n4 = nouveau()
    s4.files["/proc/mounts"] = MONTS.replace("/ ext4 rw", "/ ext4 ro")
    tours(s4, n4, 5)
    verifier("A66-02", len(x1) == 1 and x1[0]["niveau"] == "crit" and "Système" in x1[0]["texte"] and not [x for x in n4.alertes if x["type"] == "stockage"]
             and controle(n4, "disque")["etat"] == "probleme", "seul un passage d'écriture à lecture seule VU alerte ; « / » déjà « ro » malgré fstab : dit par le diagnostic", x1)
    # A66-03 / 05 / 13 : intégrité
    s, n = nouveau()
    i = n.sante.integrite
    i.verifier()
    for f in ("bin/ydz~", ".DS_Store", "lib/ydz/auth.py.swp", "ui/a.orig", "ui/b.rej"):
        open(os.path.join(BASE, f), "w").write("x")
    e0 = i.verifier()["etat"]
    os.makedirs(os.path.join(IN.UNITES, "ydz-kiosk.service.d"))
    open(os.path.join(IN.UNITES, "ydz-kiosk.service.d", "override.conf"), "w").write("[Service]\n")
    r = i.verifier()
    n.tick()
    u = [x for x in n.alertes if x["type"] == "integrite"]
    cu = controle(n, "integrite")
    verifier("A66-03", e0 == "ok" and r["etat"] == "unites" and [x["niveau"] for x in u] == ["warn"] and "PIN" not in u[0]["texte"] and cu["etat"] == "surveiller" and "code" not in cu["conseil"],
             "fichiers d'éditeur ignorés ; « systemctl edit » : simple avertissement", (e0, r, u))
    cible = os.path.join(BASE, "lib", "ydz", "auth.py")
    orig = open(cible).read()
    open(cible, "a").write("\n# changé\n")
    r = i.verifier()
    n.tick()
    c = [x for x in n.alertes if x["type"] == "integrite"][-1]
    ref0 = s.files[IN.FICHIER]
    e1, e2 = code(i.accepter, "0" * 12), code(i.accepter, None)
    garde = s.files[IN.FICHIER] == ref0
    acc = i.accepter(r["sig"])
    verifier("A66-03b", c["niveau"] == "crit" and c["texte"] == "Pi One : 1 fichier du système a changé depuis l'installation. Détail dans la page Santé." and e1.status == 409 and e2.status == 400 and garde
             and acc["etat"] == "reference" and i.verifier()["etat"] == "ok", "« J'ai fait ce changement » : seulement pour la liste affichée ; texte factuel", (c["texte"], e1, e2, acc["etat"]))
    for h_ in ("20270401-040000", "20270402-040000", "20270403-040000"):
        os.makedirs(os.path.join(PQ.SAUVEGARDES, h_))
        json.dump({"en_cours": False, "annulee": None}, open(os.path.join(PQ.SAUVEGARDES, h_, PQ.MANIFESTE), "w"))
    e3 = i.verifier()["etat"]
    open(cible, "a").write("\n# encore\n")
    e4 = i.verifier()["etat"]
    shutil.rmtree(PQ.SAUVEGARDES)
    e5 = i.verifier()["etat"]
    s.files[IN.FICHIER] = "{abîmé"
    r6 = i.verifier()
    i2 = nouveau(s)[1].sante.integrite
    del s.files[IN.FICHIER]
    e7 = i2.verifier()["etat"]
    e8 = i2.accepter(i2.resultat["sig"])["etat"]
    verifier("A66-05", (e3, e4, e5, r6["etat"], e7, e8) == ("reference", "modifie", "modifie", "modifie", "modifie", "reference") and i2.verifier()["etat"] == "ok",
             "purge des sauvegardes, référence abîmée ou effacée : l'état « modifié » reste, seul le bouton le lève", (e3, e4, e5, r6, e7, e8))
    open(cible, "w").write(orig)
    i2.accepter(i2.verifier()["sig"])
    s.rep[("systemctl", "list-units")] = "ydz-paquet-20270404-040000.service loaded active running x\n"
    try:
        i2.verifier()
        ab = False
    except IN.Abandon:
        ab = True
    del s.rep[("systemctl", "list-units")]
    s5, n5 = nouveau()
    calculs, vrai_w = [], s5.write
    vraies = n5.sante.integrite.empreintes
    n5.sante.integrite.empreintes = lambda *a, **k: (calculs.append(1), vraies(*a, **k))[1]

    def ecrit(p, d, mode=None):
        if p == IN.FICHIER:
            raise OSError(30, "ro")
        return vrai_w(p, d, mode)
    s5.write = ecrit
    import contextlib
    import io
    tampon = io.StringIO()
    with contextlib.redirect_stdout(tampon):
        for _ in range(12 * 60):
            avancer(s5, 60)
            n5.sante.fond()
    verifier("A66-13", ab and 11 <= len(calculs) <= 13 and tampon.getvalue().count("\n") == 1, "pas de contrôle pendant une installation ; référence impossible à écrire : un essai par heure, une ligne au journal", (ab, len(calculs), tampon.getvalue()[:200]))
    # A66-04
    s, n = nouveau()
    n.tick()
    w = ecritures(s)
    n.alertes.clear()
    for k_ in range(1800):
        n.hub.alertes_sante.observer([{"nom": "vault", "en_ligne": True, "sante": {
            "alimentation": {"connu": True, "sous_tension": k_ % 2 == 0, "episodes": k_, "boot": str(k_)},
            "integrite": {"etat": "modifie", "nb": 1, "unites": 0, "sig": "%012x" % k_, "t": k_},
            "stockage": [{"id": "sd%s%s" % (chr(97 + k_ % 26), chr(97 + k_ // 26 % 26)), "nom": "URGENT appelle le 0899", "lecture_seule": True, "sain": False, "erreurs": 3, "usure_pct": 99},
                         {"id": "sda\nPIEGE", "sain": False}, {"id": ["x"], "sain": False}]}}])
        avancer(s, 2)
    nbe, ty = len([p_ for p_ in w if p_.endswith("etat.json")]), [x["type"] for x in n.alertes]
    fd = [SA.filtrer_diagnostic({"resultats": [{"id": x}]})["resultats"] for x in (["x"], {"a": 1}, None, 5)]
    verifier("A66-04", nbe <= 7 and ty.count("integrite") == 1 and ty.count("stockage") <= 2 and ty.count("alimentation") <= 2 and "0899" not in str(n.alertes) and "PIEGE" not in str(n.alertes) and fd == [[]] * 4,
             "Pi appairé hostile, 1 h : au plus une écriture par 10 min, alertes plafonnées, son texte n'entre nulle part, pas d'erreur 500", (nbe, ty))
    # A66-06
    s, n = nouveau()
    n.tick()
    dq = [{"id": "sd" + x, "nom": "Disque " + x, "lecture_seule": True, "sain": False, "erreurs": 4, "usure_pct": 92, "usure_estimee": False} for x in "abc"]
    pair = {"nom": "vault", "en_ligne": True, "sante": {"stockage": dq}}
    n.alertes.clear()
    vraie = n.hub.alerte
    refus = [True]
    n.hub.alerte = lambda *a, **k: (vraie(*a, **k), False)[1] if refus[0] else (vraie(*a, **k), True)[1]
    n.hub.alertes_sante.observer([pair])
    avancer(s, 600)
    n.hub.alertes_sante.observer([pair])
    un = len(n.alertes)
    refus[0] = False
    avancer(s, 3001)
    n.hub.alertes_sante.observer([pair])
    avancer(s, 3700)
    n.hub.alertes_sante.observer([pair])
    verifier("A66-06", un == 1 and len(n.alertes) == 2 and "3 disques à surveiller (sda, sdb, sdc)" in n.alertes[0]["texte"], "refusée : elle revient une heure plus tard ; trois disques : UNE alerte", [x["texte"] for x in n.alertes])
    # A66-07
    s, n = nouveau()
    s.rep[("apt-get",)] = INST
    n.sante.paquets.compter()
    w = ecritures(s)
    for _ in range(24 * 12):
        avancer(s, 300)
        n.sante.paquets.lancer()
    verifier("A66-07", not w and sum(1 for a_ in s.lancees if a_[0] == "apt-get") <= 25 and n.sante.paquets.status()["t"] > s.t - 3700, "demandé toutes les 5 min pendant 24 h : un compte par heure, aucune écriture", len(w))
    # A66-08
    s, n = nouveau()
    s.files["/var/log/ydz/install.log"] = "ÉCHEC : nmcli password MotDePasseWifi\nÉCHEC : tailscale --authkey=tskey-auth-abcdefgh\n"
    n.conf.errors = ["clé=ValeurSecrete99"]
    r = json.dumps(controle(n, "materiel"), ensure_ascii=False)
    verifier("A66-08", "2 étapes en échec" in r and "MotDePasse" not in r and "tskey" not in r and "ValeurSecrete" not in r, "contrôle « Matériel » : jamais le texte d'install.log, le reste masqué", r)
    # A66-09
    d9 = {"en_cours": False, "fin": int(s.t), "resultats": [{"id": "maj_ydz", "etat": "ok", "faits": {"installee": "1.0.16.1", "attente": ["1.0.67", "1.0.18.1"]}}]}
    t9 = SA.fichier({"diagnostic": d9, "fiche": {"version": "1.0.20.1"}}, n.apps.catalog, s.t, "texte")[0].decode()
    verifier("A66-09", all(x in t9 for x in ("1.0.16.1", "1.0.18.1", "1.0.20.1")) and "1.0.16.1" in masquer("ydzd 1.0.16.1 : nœud forge") and "1.0.16.1" not in masquer("client 1.0.16.1"), "une version à quatre nombres n'est pas une adresse", t9[:300])
    # A66-10
    s, n = nouveau()
    s.files[MT.DT + "/chosen/power/power_reset"] = b"\0\0\0\2"
    n.sante.demarrage.noter()
    r = controle(n, "demarrage")
    n.sante.diagnostic.lancer(attendre=True)
    t10 = SA.fichier(n.sante.pour_fichier(), n.apps.catalog, s.t, "texte")[0].decode()
    verifier("A66-10", r["etat"] == "info" and "courant" not in r["phrase"] and "power_reset (non interprétée) : 2" in t10, "cause : seulement la marque de YDZ ; la puce en nombre brut dans le fichier", (r, t10[-900:]))
    # A66-11
    CAS = ["rsync justin:MonSecret1@nas.exemple.org:/x", 'nmcli password "MonSecret1 long"', "sshpass -p MonSecret1 ssh x", "curl -s -u justin:MonSecret1 http://x", "ADMIN_PW=MonSecret1",
           "DB_PASS: MonSecret1", "API_KEY='MonSecret1 x'", "passwd MonSecret1", "MA_TOKEN=MonSecret1", "nom justin.x@MonSecret1.com", "nom forge.MonSecret1.ts.net", "x_SECRET=MonSecret1", "psk=ma phrase MonSecret1", "X-YDZ-Local: MonSecret1", "GET /x?jeton%3DMonSecret1", "bot123456:AAH-abcdefghMonSecret1xyz"]
    f11 = [c_ for c_ in CAS if "MonSecret1" in masquer(c_)]
    t0 = time.time()
    for x in ("1.2.3." * 1400, "a:" * 4000, "a@" * 4000, "A_" * 4000 + "KEY", "curl " * 1600, "a." * 4000 + "ts.ne", "sshpass " * 1000):
        for _ in range(20):
            masquer(x)
    dt = time.time() - t0
    verifier("A66-11", not f11 and "100.101" not in masquer("pair 100.101.102.103") and dt < 3, "nouveaux motifs masqués ; coût borné (140 lignes hostiles en %.2f s)" % dt, (f11, dt))
    # A66-12
    s, n = nouveau()
    s.files["/sys/block/nvme0n1/stat"] = "1 2 3 4\n"
    n.sante.stockage.relever()
    s.lancees.clear()
    avancer(s, 3700)
    l1 = n.sante.stockage.relever()
    k1 = [a_ for a_ in s.lancees if a_[0] in ("smartctl", "nvme")]
    s.files["/sys/block/nvme0n1/stat"] = "9 2 3 4\n"
    avancer(s, 3700)
    n.sante.stockage.relever()
    k2 = [a_ for a_ in s.lancees if a_[0] in ("smartctl", "nvme")]
    n.hub.modes.agir({"mode": "vacances", "retour": "2027-03-20"})
    niv = {}
    for est in (True, False):
        n.alertes.clear()
        n.hub.alertes_sante.vu.clear()
        n.hub.alertes_sante.observer([{"nom": "vault", "en_ligne": True, "sante": {"stockage": [{"id": "sda", "usure_pct": 91, "usure_estimee": est}]}}])
        niv[est] = [(x["niveau"], "estimation" in x["texte"]) for x in n.alertes]
    verifier("A66-12", not k1 and k2 and l1[0]["temp"] and niv == {True: [("warn", True)], False: [("crit", False)]} and sm["usure_estimee"] is True,
             "disque sans activité : pas interrogé ; usure déduite : « estimation », jamais critique", (k1, len(k2), niv))
    # doute 3
    pr = lambda x: SA.programme(x, n.apps.catalog)      # noqa: E731
    verifier("A66-D3", pr({"nom": "java", "pct": 5, "genre": "app", "app": "minecraft"}) == "java 5,0 % (Minecraft)" and pr({"nom": "secret", "pct": 5, "genre": "app", "app": "zz"}) == "programme d'une app 5,0 %"
             and pr({"nom": "secret", "pct": 5, "genre": "conteneur"}) == "programme d'une app 5,0 %" and pr({"nom": "dockerd", "pct": 5, "genre": "systeme"}).startswith("dockerd"), "nom de programme : système et apps du catalogue seulement")
    # A66-14
    s, n = nouveau()
    for _ in range(3):
        n.hub.journal_service.lire("ydzd", "tout")
    k3 = sum(1 for a_ in s.lancees if "--list-boots" in a_)
    ctx = {"local": True, "interne": True}
    verifier("A66-14", k3 == 1 and n.dispatch("GET", "/api/sante", {"noeud": "forge\n"}, {}, ctx)[0] == 400, "liste des démarrages gardée 10 min ; « forge\\n » refusé", k3)
    # A66-15
    s, n = nouveau()
    n.tick()
    n.apps._statut["minecraft"] = {"niveau": "warn", "texte": "x"}
    r1 = controle(n, "apps")["etat"]
    n.apps._statut["minecraft"] = {"niveau": "crit", "texte": "x"}
    s.lancees.clear()
    controle(n, "heure")
    verifier("A66-15", r1 == "ok" and controle(n, "apps")["etat"] == "probleme" and not s.lancees and "27 W" not in SA.CONSEIL_ALIM, "avertissement de dossiers : pas « en panne » ; heure lue sans commande ; conseil 5 V 5 A", r1)

    # ================================================================================================ R. accès
    s, n = nouveau()
    n.tick()
    n.hub.agenda_tour.liste()
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        PORT = k.getsockname()[1]
    n.net_only = False
    srv = serve(n, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    ECRAN = {"Cookie": "%s=%s" % (n.local.COOKIE, n.local.cookie_valeur)}

    def http(chemin, entetes=None, corps=None):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, chemin), headers=dict(entetes or {}), method="GET" if corps is None else "POST",
                                     data=None if corps is None else json.dumps(corps).encode())
        try:
            with urllib.request.urlopen(req, timeout=60) as rep:
                b, h_ = rep.read(), rep.headers
                return rep.status, (json.loads(b) if "json" in h_["Content-Type"] and "attachment" not in (h_["Content-Disposition"] or "") else b), h_
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}"), ex.headers
    LECT = ["/api/sante", "/api/sante/diagnostic", "/api/sante/fichier", "/api/sante/integrite", "/api/sante/agenda", "/api/sante/journal",
            "/api/agent/sante", "/api/agent/sante/diagnostic", "/api/agent/sante/fichier", "/api/agent/sante/integrite"]
    ACT = ["/api/sante/diagnostic", "/api/sante/essai-ecriture", "/api/sante/paquets", "/api/sante/integrite/accepter", "/api/agent/sante/diagnostic", "/api/agent/sante/essai-ecriture",
           "/api/agent/sante/paquets", "/api/agent/sante/integrite/accepter"]
    connues = {(m, rx.pattern) for m, rx, _, _, _ in ROUTES if "sante" in rx.pattern}
    verifier("R1", connues == {("GET", "^%s$" % x) for x in LECT} | {("POST", "^%s$" % x) for x in ACT}, "l'essai connaît toutes les nouvelles routes", connues)
    # sans code PIN, sur l'écran : tout sauf le journal
    c0 = {x: http(x, ECRAN)[0] for x in LECT}
    verifier("R2", c0["/api/sante/journal"] == 403 and c0["/api/sante"] == 200 and c0["/api/sante/fichier"] == 409 and c0["/api/sante/integrite"] == 200,
             "avant le premier code PIN : le journal reste fermé, même sur l'écran", c0)
    http("/api/auth/pin", ECRAN, {"pin": PIN})
    jeton = http("/api/auth/connexion", None, {"pin": PIN})[1]["jeton"]
    SESSION = {"Authorization": "Bearer " + jeton}
    rac = n.hub.raccourcis.creer({"nom": "Siri", "permissions": ["etat"]})
    jr = re.search(r"ydzr_[A-Za-z0-9_-]+", json.dumps(rac)).group(0)
    bilan = {}
    for nom, ent in (("rien", {}), ("raccourci", {"Authorization": "Bearer " + jr}), ("faux jeton", {"Authorization": "Bearer xxxx"})):
        bilan[nom] = {http(x, ent)[0] for x in LECT} | {http(x, ent, {})[0] for x in ACT}
    verifier("R3", all(v <= {401, 403} for v in bilan.values()), "rien sans session, jeton de raccourci refusé partout", bilan)
    s.lancees.clear()
    ce, de, _ = http("/api/sante/diagnostic", ECRAN, {})
    for _ in range(300):
        if not n.sante.diagnostic.en_cours:
            break
        time.sleep(0.1)
    cx = {x: http(x, ECRAN) for x in ("/api/sante/fichier", "/api/sante/journal", "/api/sante/integrite", "/api/agent/sante/fichier", "/api/agent/sante/integrite")}
    cy = {x: http(x, ECRAN, {}) for x in ("/api/sante/essai-ecriture", "/api/agent/sante/essai-ecriture", "/api/sante/integrite/accepter", "/api/agent/sante/integrite/accepter")}
    verifier("R4", ce == 200 and de["ok"] and all(v[0] == 401 and v[1]["code"] == "pin_requis" for v in list(cx.values()) + list(cy.values())),
             "écran de la tour : le diagnostic se lance sans code ; fichier, journal, liste des fichiers et essai d'écriture demandent le code",
             (ce, {k_: v_[0] for k_, v_ in {**cx, **cy}.items()}))
    c, corps, ent = http("/api/sante/fichier", SESSION)
    cj, corpsj, entj = http("/api/sante/fichier?format=json", SESSION)
    verifier("R5", c == cj == 200 and corps.decode().startswith("DIAGNOSTIC YDZ OS") and 'filename="diagnostic-ydz-' in ent["Content-Disposition"] and ent["X-Content-Type-Options"] == "nosniff"
             and json.loads(corpsj)["controles"], "avec le code : fichier texte et JSON, en pièce jointe", (c, cj))
    print("\n".join("       | " + x for x in corps.decode().splitlines()[:14]))
    co = {x: http(x, SESSION)[0] for x in LECT if not x.startswith("/api/agent")}
    verifier("R6", set(co.values()) == {200}, "session PIN : tout se lit", co)
    mauvais = [http("/api/sante" + x, SESSION)[0] for x in ("?noeud=../x", "?noeud=INCONNU", "/journal?service=ssh", "/journal?service=ydzd&gravite=0")] + [http("/api/sante/diagnostic", SESSION, {"noeud": {"a": 1}})[0]]
    verifier("R7", mauvais == [400] * 5 and http("/api/sante?noeud=inconnu", SESSION)[0] == 404, "nœud, service ou gravité invalides refusés", mauvais)
    visiteur_txt = json.dumps(visiteur.etat_public(n.hub), ensure_ascii=False)
    st_anon = http("/api/status")[1]
    verifier("R8", "sante" not in visiteur_txt and "alimentation" not in visiteur_txt and "sante" not in st_anon, "rien pour les visiteurs, ni dans l'état public d'un Pi")
    srv.shutdown()
    # nœud pair : seulement un ordre signé du hub
    sv, nv = nouveau(Sys66("vault"), conf="noeuds=forge,vault\nrole=vault\n")
    AG = [("GET", x) for x in LECT if x.startswith("/api/agent")] + [("POST", x) for x in ACT if x.startswith("/api/agent")]
    ACC = ("POST", "/api/agent/sante/integrite/accepter")
    sans = {nv.dispatch(m, x, {}, {}, {"client": "192.168.1.50"})[0] for m, x in AG}
    avec = {nv.dispatch(m, x, {}, {}, {"client": "192.168.1.20", "sig": True})[0] for m, x in AG if (m, x) != ACC} | ({200} if nv.dispatch(*ACC, {}, {}, {"client": "192.168.1.20", "sig": True})[0] == 400 else {0})
    hubseul = {nv.dispatch("GET", x, {}, {}, {"local": True})[0] for x in LECT if not x.startswith("/api/agent")}
    verifier("R9", sans == {401} and avec == {200} and hubseul == {404}, "autre Pi : ordre signé du hub seulement, routes du hub absentes", (sans, avec, hubseul))
    vrai_agent = n.hub.agent

    def vieux_pi(*a, **k):
        raise ApiError(404, "Route inconnue.", "inconnu")
    n.hub.agent = vieux_pi
    c = n.dispatch("GET", "/api/sante", {"noeud": "vault"}, {}, {"local": True})
    n.hub.agent = lambda *a, **k: {"materiel": {"modele": "<script>x</script>"}, "paquets": {"commande": "rm -rf /", "noms": [1, "a"]}, "stockage": {"disques": ["x", {"id": "sda"}]}, "integrite": 5, "piege": 1}
    c2 = n.dispatch("GET", "/api/sante", {"noeud": "vault"}, {}, {"local": True})[1]
    n.hub.agent = vrai_agent
    verifier("R10", c[0] == 409 and "mets d'abord YDZ OS à jour" in c[1]["erreur"] and "<script>" not in json.dumps(c2) and c2["paquets"]["commande"] == MT.CMD_A_TAPER
             and c2["stockage"]["disques"] == [{"id": "sda"}] and c2["integrite"] is None and "piege" not in c2, "Pi plus ancien : dit clairement ; réponse d'un Pi nettoyée, commande affichée jamais prise chez lui", (c, c2))
    fd = SA.filtrer_diagnostic({"en_cours": "oui", "etape": "\x1b[1mx", "resultats": [{"id": "heure", "etat": "zz", "phrase": "p" * 5000, "faits": {"synchronisee": True, "x": 1}}, {"id": "zz"}, 5], "attente_s": 10 ** 9})
    verifier("R11", len(fd["resultats"]) == 1 and len(fd["resultats"][0]["phrase"]) == 400 and fd["resultats"][0]["etat"] == "non_verifie" and fd["resultats"][0]["faits"] == {"synchronisee": True}
             and fd["attente_s"] == 60 and fd["en_cours"] is False, "diagnostic d'un autre Pi refait champ par champ", fd)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)%s" % (len(echecs), " : " + ", ".join(echecs) if echecs else " — Tout passe"))
sys.exit(1 if echecs else 0)

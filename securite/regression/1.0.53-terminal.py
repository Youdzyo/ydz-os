#!/usr/bin/env python3
"""Régression 1.0.53 — terminal web (ttyd) : état, relance, installation, journal.

    python3 securite/regression/1.0.53-terminal.py [dossier src]

  E : l'état dit ce qui ne va pas (ok, arrêté, en panne, absent), avec une phrase claire ; il est gardé en cache et
      /api/etat ne lance aucune commande pour lui.
  A : accès. Anonyme : 401. Avant le premier code PIN : relancer est libre depuis l'écran, installer et le journal non.
      Code choisi : l'écran seul se voit demander le code (pin_requis) pour relancer, installer et lire le journal.
  C : commandes lancées : exactement celles attendues, rien d'autre ; aucun champ du corps n'en change une seule.
  I : installation seulement si l'unité manque ; une unité existante n'est jamais remplacée ; ttyd n'est installé que
      s'il manque ; l'unité écrite est celle livrée avec YDZ OS.
  J : journal nettoyé (ni séquence d'échappement ni caractère de contrôle) et borné.
Le démon tourne en simulation, en mémoire, sur un port libre, sans aucune commande réelle.
"""
import http.client as httpc
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1053-")
BASE = os.path.join(TMP, "opt-ydz")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True


class FauxResultat:
    returncode, stdout, stderr, pid = 0, b"", b"", 0

    def wait(self, *a, **k):
        return 0

    def communicate(self, *a, **k):
        return b"", b""

    def poll(self):
        return 0


subprocess.run = subprocess.Popen = lambda *a, **k: FauxResultat()

from ydz import auth as authmod          # noqa: E402
from ydz import config, majydz, paquet   # noqa: E402
from ydz import terminal as termmod      # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem, TERM_UNITE, TERM_UNITE_SIMULEE   # noqa: E402
from ydz.sysapi import Res               # noqa: E402

paquet.SAUVEGARDES = os.path.join(TMP, "sauvegardes")
paquet.JOURNAL = os.path.join(TMP, "paquets.log")
majydz.DOSSIER = os.path.join(TMP, "maj")
echecs = []
PIN = "482915"
SVC = "ydz-terminal.service"


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""),
          flush=True)
    if not ok:
        echecs.append(ident)


def port_libre():
    with socket.socket() as x:
        x.bind(("127.0.0.1", 0))
        return x.getsockname()[1]


s = SimSystem("forge", BASE)
cmds = []
vrai_run = s.run


def run_note(argv, input=None, timeout=30, env=None):
    cmds.append((list(argv), dict(env or {}), timeout))
    return vrai_run(argv, input=input, timeout=timeout, env=env)


s.run = run_note
node = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), BASE)
node.local.open = False
PORT = port_libre()
srv = serve(node, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
assert srv, "port indisponible"
ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
RACINE = {"X-YDZ-Local": s.files[authmod.LocalToken.FILE].strip()}
term = node.hub.terminal
from ydz import terminal as TM          # noqa: E402
TM.ENTRE_RELANCES = 0                   # les essais enchaînent les relances ; le délai a son propre essai (R1-R3)


def http(methode, chemin, corps=None, entetes=None):
    cx = httpc.HTTPConnection("127.0.0.1", PORT, timeout=30)
    h = dict(entetes or {})
    donnees = json.dumps(corps).encode() if corps is not None else None
    if donnees is not None:
        h.setdefault("Content-Type", "application/json")
    try:
        cx.request(methode, chemin, body=donnees, headers=h)
        r = cx.getresponse()
        brut = r.read()
        try:
            return r.status, json.loads(brut or b"{}")
        except ValueError:
            return r.status, {}
    finally:
        cx.close()


def du_terminal():
    """Commandes notées qui touchent au terminal (systemctl sur l'unité, apt, journalctl)."""
    return [c[0] for c in cmds if SVC in c[0] or c[0][:1] in (["apt-get"], ["journalctl"]) or c[0] == ["systemctl", "daemon-reload"]]


def attendre_tache(tid, limite=20):
    fin = time.time() + limite
    while time.time() < fin:
        t = node.tasks.get(tid)
        if t and t.state != "en_cours":
            return t
        time.sleep(0.1)
    return node.tasks.get(tid)


try:
    # ================================================================== E : états
    attendus = {"ok": ("ok", True), "arrete": ("arrete", False), "en_panne": ("en_panne", False),
                "casse": ("en_panne", False), "absent": ("absent", False), "sans_unite": ("absent", False)}
    for i, (sc, (etat, ecoute)) in enumerate(attendus.items(), 1):
        s.terminal_scenario(sc)
        e = term.status(forcer=True)
        verifier("E%d" % i, e["etat"] == etat and e["ecoute"] is ecoute and isinstance(e["message"], str)
                 and len(e["message"]) > 15 and set(e) >= {"unite", "ttyd", "actif", "active_au_demarrage", "ecoute",
                                                            "etat", "message"},
                 "scénario « %s » : état « %s », écoute %s, message clair" % (sc, etat, ecoute), (e["etat"], e["message"][:60]))
    s.terminal_scenario("arrete")
    e = term.status(forcer=True)
    verifier("E7", e["actif"] == "inactive" and e["active_au_demarrage"] is False and "ne démarre pas" in e["message"],
             "arrêté et désactivé : le message le dit", e["message"])
    s.terminal_scenario("absent")
    e = term.status(forcer=True)
    verifier("E8", e["unite"] is False and e["ttyd"] is False and "ttyd" in e["message"], "absent : ni unité ni ttyd", e)
    # cache : deux lectures rapprochées = une seule mesure
    s.terminal_scenario("ok")
    term.status(forcer=True)
    cmds.clear()
    term.status()
    term.status()
    verifier("E9", not du_terminal(), "état en cache : deux lectures rapprochées ne relancent aucune commande", du_terminal())
    cmds.clear()
    c, r = http("GET", "/api/etat", None, ECRAN)
    verifier("E10", c == 200 and "terminal" in r and not du_terminal(),
             "/api/etat : bloc « terminal » tiré du cache, aucune commande lancée pour lui", (c, r.get("terminal"), du_terminal()))

    # ================================================================== A : accès avant le premier code PIN
    s.terminal_scenario("en_panne")
    term.oublier()
    c, r = http("GET", "/api/terminal")
    verifier("A1", c in (401, 403), "anonyme, aucun code choisi : lecture refusée", (c, r.get("code")))
    c, r = http("POST", "/api/terminal/relancer", {})
    verifier("A2", c in (401, 403) and s.term["actif"] == "failed", "anonyme : relance refusée", (c, r.get("code")))
    cmds.clear()
    c, r = http("POST", "/api/terminal/relancer", {}, ECRAN)
    verifier("A3", c == 200 and r.get("ecoute") is True and r.get("etat") == "ok" and r.get("relance_ok") is True,
             "aucun code choisi (premier démarrage) : l'écran relance le terminal librement", (c, r.get("code"), r.get("etat")))
    verifier("C1", du_terminal() == [["systemctl", "reset-failed", SVC], ["systemctl", "enable", SVC], ["systemctl", "restart", SVC],
                                     ["systemctl", "is-active", SVC], ["systemctl", "is-enabled", SVC]],
             "relance : reset-failed, restart, puis relecture de l'état — rien d'autre", du_terminal())
    s.terminal_scenario("absent")
    cmds.clear()
    c, r = http("POST", "/api/terminal/installer", {}, ECRAN)
    verifier("A4", c == 403 and r.get("code") == "pin_non_defini" and not du_terminal() and not s.exists(TERM_UNITE),
             "aucun code choisi : installer reste refusé à l'écran (strict)", (c, r.get("code")))
    c, r = http("GET", "/api/terminal/journal", None, ECRAN)
    verifier("A5", c == 403 and r.get("code") == "pin_non_defini", "aucun code choisi : journal refusé à l'écran", (c, r.get("code")))

    # ================================================================== A : code choisi
    assert http("POST", "/api/auth/pin", {"pin": PIN}, RACINE)[0] == 200
    s.terminal_scenario("en_panne")
    term.oublier()
    for ident, m, chemin in (("A6", "GET", "/api/terminal"), ("A7", "POST", "/api/terminal/relancer"),
                             ("A8", "POST", "/api/terminal/installer"), ("A9", "GET", "/api/terminal/journal")):
        c, r = http(m, chemin, {} if m == "POST" else None)
        verifier(ident, c == 401, "anonyme : %s %s → 401" % (m, chemin), (c, r.get("code")))
    c, r = http("GET", "/api/terminal", None, ECRAN)
    verifier("A10", c == 200 and r.get("etat") == "en_panne", "l'écran lit l'état sans code", (c, r.get("etat")))
    cmds.clear()
    for ident, m, chemin in (("A11", "POST", "/api/terminal/relancer"), ("A12", "POST", "/api/terminal/installer"),
                             ("A13", "GET", "/api/terminal/journal")):
        c, r = http(m, chemin, {} if m == "POST" else None, ECRAN)
        verifier(ident, c == 401 and r.get("code") == "pin_requis" and r.get("preuve_forte") is True,
                 "code choisi, écran seul : %s %s → code demandé" % (m, chemin), (c, r.get("code")))
    verifier("A14", not du_terminal() and s.term["actif"] == "failed", "… et aucune commande n'a été lancée", du_terminal())
    c, r = http("POST", "/api/auth/connexion", {"pin": PIN}, RACINE)
    SESSION = dict(ECRAN, Authorization="Bearer %s" % r["jeton"])

    # ================================================================== C : le corps ne change rien
    cmds.clear()
    hostile = {"service": "ssh.service", "unite": "../../tmp/x", "commande": ["rm", "-rf", "/"], "paquet": "netcat",
               "port": 22, "options": "--interface 0.0.0.0", "noeud": "vault"}
    c, r = http("POST", "/api/terminal/relancer", hostile, SESSION)
    vu = du_terminal()
    tout = json.dumps([x[0] for x in cmds])
    verifier("C2", c == 200 and r.get("etat") == "ok" and vu == [["systemctl", "reset-failed", SVC], ["systemctl", "enable", SVC],
                                                                 ["systemctl", "restart", SVC],
                                                                 ["systemctl", "is-active", SVC],
                                                                 ["systemctl", "is-enabled", SVC]],
             "avec le code, corps hostile : la relance lance les mêmes commandes fixes", (c, vu))
    jetons = {a for x in cmds for a in x[0]}
    verifier("C3", not any(x in tout for x in ("ssh.service", "netcat", "0.0.0.0", "../tmp")) and "rm" not in jetons
             and "-rf" not in jetons and "22" not in jetons,
             "aucune valeur du corps n'apparaît dans une commande", tout[:200])
    lignes = [x for x in node.hub.activite.lignes if x.get("route") == "/api/terminal/relancer"]
    verifier("C4", lignes and lignes[-1]["texte"] == "Terminal relancé" and "ssh" not in json.dumps(lignes),
             "journal d'activité : « Terminal relancé », sans rien du corps", lignes[-1:] if lignes else lignes)

    # relance ratée (ttyd qui retombe à chaque fois)
    s.terminal_scenario("casse")
    term.oublier()
    c, r = http("POST", "/api/terminal/relancer", {}, SESSION)
    verifier("C5", c == 200 and r.get("relance_ok") is False and r.get("etat") == "en_panne" and "systemd" in r.get("message", ""),
             "relance ratée : rendue telle quelle (en panne, message de systemd)", (c, r.get("etat"), r.get("message", "")[:60]))
    lignes = [x for x in node.hub.activite.lignes if x.get("route") == "/api/terminal/relancer"]
    verifier("C6", lignes[-1]["texte"] == "Relance du terminal", "journal d'activité : la relance ratée n'est pas « relancé »",
             lignes[-1]["texte"])

    # ================================================================== I : installation
    s.terminal_scenario("ok")
    avant = s.files.get(TERM_UNITE)
    cmds.clear()
    c, r = http("POST", "/api/terminal/installer", hostile, SESSION)
    verifier("I1", c == 409 and r.get("code") == "deja" and s.files.get(TERM_UNITE) == avant == TERM_UNITE_SIMULEE
             and not du_terminal(), "unité présente : installer est refusé et l'unité n'est pas touchée", (c, r.get("code")))
    s.terminal_scenario("en_panne")
    c, r = http("POST", "/api/terminal/installer", {}, SESSION)
    verifier("I2", c == 409 and s.files.get(TERM_UNITE) == TERM_UNITE_SIMULEE, "unité présente mais en panne : toujours refusé", c)

    s.terminal_scenario("absent")
    term.oublier()
    cmds.clear()
    c, r = http("POST", "/api/terminal/installer", hostile, SESSION)
    t = attendre_tache(r.get("tache", {}).get("id", "")) if c == 200 else None
    livree = open(os.path.join(BASE, "systemd", SVC)).read()
    vu = du_terminal()
    verifier("I3", c == 200 and t and t.state == "ok" and t.target == "terminal",
             "absent : l'installation part en tâche de fond et réussit", (c, r.get("code"), t and t.state, t and t.message))
    verifier("I4", vu[:3] == [["apt-get", "-o", "DPkg::Lock::Timeout=120", "install", "-y", "--no-install-recommends", "ttyd"],
                          ["systemctl", "daemon-reload"],
                              ["systemctl", "enable", "--now", SVC]]
             and all(x[:2] in (["systemctl", "is-active"], ["systemctl", "is-enabled"]) for x in vu[3:])
             and ["systemctl", "disable", "--now", "ttyd.service"] in [x[0] for x in cmds],
             "commandes : apt-get install ttyd, coupure du service du paquet, daemon-reload, enable --now — rien d'autre", vu)
    apt = [x for x in cmds if x[0][:1] == ["apt-get"]]
    verifier("I5", apt and apt[0][1].get("DEBIAN_FRONTEND") == "noninteractive" and apt[0][2] >= 600,
             "apt : sans question, délai long", apt[:1])
    verifier("I6", s.files.get(TERM_UNITE) == livree and "--check-origin" in livree and "--max-clients 3" in livree
             and "--port 7681" in livree and "--writable" in livree and livree.rstrip().endswith("multi-user.target")
             and "Restart=on-failure" in livree and "RestartSec=3" in livree,
             "l'unité écrite est celle livrée (port 7681, origine vérifiée, 3 clients, login)")
    verifier("I7", not any(x in json.dumps(vu) for x in ("netcat", "ssh", "0.0.0.0")),
             "corps hostile à l'installation : aucune valeur reprise")
    e = term.status(forcer=True)
    verifier("I8", e["etat"] == "ok" and e["ecoute"] and e["active_au_demarrage"], "après installation : le terminal répond", e["etat"])

    # ttyd déjà là : pas d'apt
    s.terminal_scenario("sans_unite")
    cmds.clear()
    c, r = http("POST", "/api/terminal/installer", {}, SESSION)
    t = attendre_tache(r.get("tache", {}).get("id", "")) if c == 200 else None
    verifier("I9", c == 200 and t and t.state == "ok" and not any(x[:1] == ["apt-get"] for x in du_terminal()),
             "ttyd déjà présent : aucun apt, seulement l'unité", du_terminal())

    # apt en échec : rien n'est écrit
    s.terminal_scenario("absent")
    vrai_apt = s._cmd_apt_get
    s._cmd_apt_get = lambda argv, input: Res(100, "", "E: Impossible de trouver le paquet ttyd")
    cmds.clear()
    c, r = http("POST", "/api/terminal/installer", {}, SESSION)
    t = attendre_tache(r.get("tache", {}).get("id", "")) if c == 200 else None
    vu = du_terminal()
    verifier("I10", t and t.state == "erreur" and not s.exists(TERM_UNITE)
             and vu == [termmod.CMD_APT, termmod.CMD_APT_LISTES, termmod.CMD_APT],
             "apt en échec : une relecture des listes, un essai de plus, puis erreur ; aucune unité écrite", (t and t.message, vu))
    s._cmd_apt_get = vrai_apt

    # unité créée pendant le téléchargement de ttyd : pas remplacée
    s.terminal_scenario("absent")
    def apt_et_unite(argv, input):
        s.term["ttyd"] = True
        s.files[TERM_UNITE] = "[Unit]\nDescription=créée à la main entre-temps\n"
        return ""
    s._cmd_apt_get = apt_et_unite
    c, r = http("POST", "/api/terminal/installer", {}, SESSION)
    t = attendre_tache(r.get("tache", {}).get("id", "")) if c == 200 else None
    verifier("I11", t and t.state == "erreur" and "entre-temps" in s.files.get(TERM_UNITE, ""),
             "unité apparue pendant l'installation : laissée telle quelle", t and t.message)
    s._cmd_apt_get = vrai_apt
    lignes = [x for x in node.hub.activite.lignes if x.get("route") == "/api/terminal/installer" and x.get("ok")]
    verifier("I12", lignes and lignes[-1]["texte"] == "Installation du terminal lancée", "journal d'activité : installation notée",
             lignes[-1:] if lignes else lignes)

    # ================================================================== R : audit de la version (A53)
    s.terminal_scenario("ok")
    term.oublier()
    TM.ENTRE_RELANCES = 10
    term._relance_t = None
    c1, _ = http("POST", "/api/terminal/relancer", {}, SESSION)
    c2, r2 = http("POST", "/api/terminal/relancer", {}, SESSION)
    verifier("R1", c1 == 200 and c2 == 409 and r2.get("code") == "occupe", "deux relances coup sur coup : la seconde attend", (c1, c2))
    TM.ENTRE_RELANCES = 0
    # un autre programme répond sur le port, mais notre service est en échec : ce n'est pas « ok »
    e, m = TM.decrire(True, True, "failed", True, True)
    verifier("R2", e == "en_panne", "port occupé par un autre programme, service en échec : pas « ok »", (e, m[:50]))
    e, m = TM.decrire(False, True, "inactive", False, True)
    verifier("R3", e == "absent", "port qui répond sans unité ydz-terminal : « absent », l'installation est proposée", (e, m[:50]))
    verifier("R4", TM.nettoyer_journal("a\u202eb\x9bc\u2066d") == ["abcd"], "journal : marques de direction et contrôles C1 retirés",
             TM.nettoyer_journal("a\u202eb\x9bc\u2066d"))

    # ================================================================== J : journal
    s.terminal_scenario("en_panne")
    s.term["journal"] = ["\x1b[1;31mrouge\x1b[0m <b>gras</b>\x07\x00 fin"] + ["x" * 500] * 30
    cmds.clear()
    c, r = http("GET", "/api/terminal/journal", None, SESSION)
    texte = "\n".join(r.get("lignes", []))
    verifier("J1", c == 200 and du_terminal() == [termmod.CMD_JOURNAL] and termmod.CMD_JOURNAL ==
             ["journalctl", "-u", "ydz-terminal", "-n", "20", "--no-pager", "-o", "cat"],
             "journal : une seule commande, fixe (journalctl -u ydz-terminal -n 20)", du_terminal())
    verifier("J2", len(texte) <= 2000 and all(len(x) <= 200 for x in r.get("lignes", [])) and 0 < len(r.get("lignes", [])) <= 20,
             "journal borné (2 000 caractères, 20 lignes, 200 par ligne)", len(texte))
    propre = termmod.nettoyer_journal("\x1b[1;31mrouge\x1b[0m <b>gras</b>\x07\x00 fin\n\n")
    verifier("J3", propre == ["rouge <b>gras</b> fin"], "séquences d'échappement et caractères de contrôle retirés "
             "(le HTML reste du texte : l'interface l'échappe)", propre)
    c, r = http("GET", "/api/terminal/journal?unite=ssh&lignes=5000", None, SESSION)
    verifier("J4", c == 200 and du_terminal()[-1] == termmod.CMD_JOURNAL, "paramètres de l'adresse ignorés", du_terminal()[-1:])

    # ================================================================== le port 7681 reste interdit à la publication
    from ydz import acces
    verifier("P1", 7681 in acces.PORTS_INTERDITS and 7681 in acces.PORTS_FUNNEL_INTERDITS,
             "acces.py : le port 7681 du terminal ne peut toujours pas être publié")
finally:
    try:
        srv.shutdown()
        srv.server_close()
    except Exception:      # noqa: BLE001 — fermeture au mieux
        pass
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)%s" % (len(echecs), (" : " + ", ".join(echecs)) if echecs else " — Tout passe"))
sys.exit(1 if echecs else 0)

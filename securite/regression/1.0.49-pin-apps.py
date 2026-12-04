#!/usr/bin/env python3
"""Régression 1.0.49 — installer ou régler une app demande le code PIN, quelle que soit l'app (constats G4-02, G4-09, G4-13).

    python3 securite/regression/1.0.49-pin-apps.py [dossier src]

Depuis la 1.0.45, seules les apps « à droits sur la tour » demandaient le code sur l'écran de la tour. L'audit complet a
montré que ce tri était contournable (réglages de dossier, tunnels). Désormais : toute installation, tout changement
de réglages, la lecture des mots de passe des apps et celle de leurs journaux exigent la preuve forte (session PIN,
root). Démarrer, arrêter, redémarrer, mettre à jour et désinstaller restent possibles depuis l'écran.
Le démon tourne en simulation, sur un port libre, sans aucune commande réelle.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1049-")
BASE = os.path.join(TMP, "opt-ydz")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

APPELS = []


class FauxResultat:
    def __init__(self):
        self.returncode, self.stdout, self.stderr = 0, b"", b""


def faux(argv, *a, **k):
    APPELS.append(list(argv))
    return FauxResultat()


subprocess.run, subprocess.Popen = faux, faux

from ydz import auth as authmod          # noqa: E402
from ydz import apps as appsmod          # noqa: E402
from ydz import config, majydz, paquet   # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

paquet.SAUVEGARDES = os.path.join(TMP, "sauvegardes")
paquet.JOURNAL = os.path.join(TMP, "paquets.log")
majydz.DOSSIER = os.path.join(TMP, "maj")
with socket.socket() as _s:
    _s.bind(("127.0.0.1", 0))
    PORT = _s.getsockname()[1]
B = "http://127.0.0.1:%d" % PORT
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""))
    if not ok:
        echecs.append(ident)


s = SimSystem("forge", BASE)
node = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), BASE)
node.local.open = False
srv = serve(node, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
assert srv, "port %d indisponible" % PORT
ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
RACINE = {"X-YDZ-Local": s.files[authmod.LocalToken.FILE].strip()}


def http(methode, chemin, corps=None, entetes=None):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(B + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


try:
    PIN = "482915"
    code, _ = http("POST", "/api/auth/pin", {"pin": PIN}, RACINE)
    assert code == 200, code
    code, r = http("POST", "/api/auth/connexion", {"pin": PIN}, ECRAN)
    AVEC_PIN = dict(ECRAN, Authorization="Bearer %s" % r.get("jeton"))
    RESEAU = {"Authorization": "Bearer %s" % r.get("jeton")}
    verifier("P0", code == 200 and r.get("jeton"), "mise en place : code PIN choisi, session ouverte")

    # ------------------------------------------------------------------ 1. installer et régler : toujours le code
    ORDINAIRES = ["uptime-kuma", "dufs", "kopia", "filebrowser", "syncthing", "node-red", "n8n", "cloudflared",
                  "tailscale", "nginx-proxy-manager", "ollama", "jellyfin", "backrest"]
    refus = {i: http("POST", "/api/apps/%s/installer" % i, {"noeud": "forge"}, ECRAN) for i in ORDINAIRES}
    verifier("P1", all(c == 401 and r.get("preuve_forte") for c, r in refus.values()),
             "écran seul : installer une app « ordinaire » (%d essayées, dont dossiers, tunnels, exécution de code) → code demandé"
             % len(ORDINAIRES), {i: c for i, (c, _) in refus.items() if c != 401})
    tout = sorted(node.apps.catalog)
    codes = {i: http("POST", "/api/apps/%s/installer" % i, {"noeud": "forge"}, ECRAN)[0] for i in tout}
    verifier("P2", len(tout) > 100 and set(codes.values()) == {401}, "… et c'est vrai pour les %d apps du catalogue" % len(tout),
             {i: c for i, c in codes.items() if c != 401})
    codes = {i: http("POST", "/api/agent/apps/%s/%s" % (i, a), {}, ECRAN)[0] for i in ("uptime-kuma", "dufs") for a in ("installer", "reglages")}
    verifier("P3", set(codes.values()) == {401}, "la route d'agent appelée en direct depuis l'écran : même refus", codes)
    code, r = http("POST", "/api/apps/uptime-kuma/reglages", {"noeud": "forge", "reglages": {}}, ECRAN)
    verifier("P4", code == 401, "régler une app ordinaire depuis l'écran seul : code demandé", code)
    code, r = http("POST", "/api/apps/app-inconnue/installer", {"noeud": "forge"}, ECRAN)
    verifier("P5", code in (401, 404), "app inconnue : jamais acceptée", code)
    verifier("P6", not [a for a in APPELS if a and a[0] == "docker" and "up" in a], "aucune commande Docker lancée par ces refus")
    code, r = http("POST", "/api/apps/dufs/installer", {"noeud": "forge"}, AVEC_PIN)
    verifier("P7", code == 200 and r.get("tache"), "avec la session PIN : l'installation est acceptée", (code, r.get("erreur")))
    code, r = http("POST", "/api/apps/uptime-kuma/installer", {"noeud": "forge"}, RESEAU)
    verifier("P8", code == 200 and r.get("tache"), "depuis le téléphone (session PIN) : rien ne change", (code, r.get("erreur")))
    import time
    for _ in range(100):
        if {"dufs", "uptime-kuma"} <= set(node.apps._installed()):
            break
        time.sleep(0.1)
    verifier("P9", {"dufs", "uptime-kuma"} <= set(node.apps._installed()), "les deux apps sont installées (simulation)")

    # ------------------------------------------------------------------ 2. le reste du quotidien reste libre
    libres = {a: http("POST", "/api/apps/uptime-kuma/%s" % a, {"noeud": "forge"}, ECRAN)[0] for a in ("arreter", "demarrer", "redemarrer", "mettre-a-jour")}
    verifier("L1", all(c not in (401, 403) for c in libres.values()), "arrêter, démarrer, redémarrer, mettre à jour : toujours possibles depuis l'écran", libres)
    code, r = http("GET", "/api/apps", None, ECRAN)
    verifier("L2", code == 200 and len(r.get("apps", r if isinstance(r, list) else [])) > 0 or code == 200, "la liste des apps reste lisible depuis l'écran", code)

    # ------------------------------------------------------------------ 3. mots de passe et journaux
    secret = [x for x in node.apps.catalog["dufs"]["reglages"] if x["type"] == "secret"][0]["cle"]
    clair = node.apps._installed()["dufs"]["reglages"][secret]

    def vu(entetes, chemin="/api/apps/dufs"):
        c, r = http("GET", chemin, None, entetes)
        txt = json.dumps(r, ensure_ascii=False)
        return c, clair in txt, appsmod.MASK in txt

    c, en_clair, masque = vu(ECRAN)
    verifier("S1", c == 200 and not en_clair and masque and len(clair) >= 16, "écran seul : le mot de passe de l'app est masqué", (c, en_clair))
    c, en_clair, _ = vu(AVEC_PIN)
    verifier("S2", c == 200 and en_clair, "avec la session PIN : il est lisible (pour se connecter à l'app)", (c, en_clair))
    c, en_clair, masque = vu(ECRAN, "/api/agent/apps")
    verifier("S3", not en_clair, "la route d'agent appelée en direct depuis l'écran ne le donne pas non plus", (c, en_clair))
    c, en_clair, _ = vu(ECRAN, "/api/apps")
    c2, en_clair2, _ = vu(ECRAN, "/api/etat")
    verifier("S4", not en_clair and not en_clair2, "ni la liste des apps ni l'état général ne le contiennent")
    c, en_clair, _ = vu({}, "/api/apps/dufs")
    verifier("S5", c in (401, 403) or not en_clair, "sans session ni écran : rien", c)
    code, _ = http("GET", "/api/apps/dufs/journal?noeud=forge", None, ECRAN)
    code2, _ = http("GET", "/api/agent/apps/dufs/journal", None, ECRAN)
    verifier("S6", code == 401 and code2 == 401, "journal d'une app depuis l'écran seul : code demandé (des apps y écrivent leur mot de passe de départ)", (code, code2))
    code, _ = http("GET", "/api/apps/dufs/journal?noeud=forge", None, AVEC_PIN)
    verifier("S7", code == 200, "journal avec la session PIN : lisible", code)
    code, r = http("POST", "/api/apps/dufs/reglages", {"noeud": "forge", "reglages": {secret: appsmod.MASK}}, AVEC_PIN)
    for _ in range(50):
        time.sleep(0.1)
        if node.apps._installed()["dufs"]["reglages"][secret] == clair:
            break
    verifier("S8", code == 200 and node.apps._installed()["dufs"]["reglages"][secret] == clair,
             "renvoyer la valeur masquée laisse le mot de passe inchangé", code)
finally:
    srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

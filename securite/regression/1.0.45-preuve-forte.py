#!/usr/bin/env python3
"""Régression 1.0.45 — audit P-01 : la confiance de l'écran local ne suffit plus à faire exécuter du code en root.

    python3 securite/regression/1.0.45-preuve-forte.py [dossier src]        (par défaut : src/ du dépôt)

Le dossier src est d'abord COPIÉ dans un dossier temporaire : c'est la copie qui sert de /opt/ydz (un paquet accepté
y écrit). Le VRAI démon (Node + serveur HTTP de ydz/server.py) tourne dans ce processus, en simulation (SimSystem,
fichiers système en mémoire), sur 127.0.0.1:8795. On lui parle en HTTP comme le ferait le navigateur de l'écran.

Rien n'est lancé sur cette machine : les dossiers de paquet.py (sauvegardes, journal) et de majydz.py sont redirigés
vers le dossier temporaire, et subprocess.run / subprocess.Popen sont remplacés par un enregistreur. Seul cas
particulier : quand un paquet est ACCEPTÉ (avec le code PIN), l'enregistreur exécute son apres.sh « témoin »
(il ne fait que créer un fichier dans le dossier temporaire), pour prouver que le témoin marche ; quand le paquet
est refusé, le témoin ne doit jamais apparaître.
"""
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1045-")
BASE = os.path.join(TMP, "opt-ydz")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

# --- enregistreur de commandes (aucune commande réelle) -------------------------------------------------------
APPELS = []
EXECUTER_TEMOIN = {"permis": False}
_run_vrai, _popen_vrai = subprocess.run, subprocess.Popen


class FauxResultat:
    def __init__(self):
        self.returncode, self.stdout, self.stderr = 0, b"", b""


def faux_run(argv, *a, **k):
    argv = list(argv)
    APPELS.append(argv)
    if argv and argv[0] == "systemd-run" and EXECUTER_TEMOIN["permis"]:
        # paquet accepté : on lance SEULEMENT le apres.sh du paquet (bash script), sans l'enveloppe ni systemd
        script = argv[-2]
        # le vrai Popen (subprocess.run, lui, passerait par l'enregistreur)
        _popen_vrai(["bash", script], env={"PATH": "/usr/bin:/bin", "TEMOIN": TEMOIN}).wait(timeout=10)
    return FauxResultat()


def faux_popen(argv, *a, **k):
    APPELS.append(list(argv))
    return FauxResultat()


subprocess.run, subprocess.Popen = faux_run, faux_popen

from ydz import auth as authmod          # noqa: E402
from ydz import majydz, paquet           # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz import config                   # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

paquet.SAUVEGARDES = os.path.join(TMP, "sauvegardes")
paquet.JOURNAL = os.path.join(TMP, "paquets.log")
os.makedirs(paquet.SAUVEGARDES)
majydz.DOSSIER = os.path.join(TMP, "maj")
TEMOIN = os.path.join(TMP, "TEMOIN-apres-sh")
PORT = 8795
B = "http://127.0.0.1:%d" % PORT
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail else ""))
    if not ok:
        echecs.append(ident)


# --- le démon -------------------------------------------------------------------------------------------------
s = SimSystem("forge", BASE)
conf = config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n"))
node = Node(s, conf, BASE)
node.local.open = False                     # comme sur la tour : il faut le jeton (pas la simulation « ouverte »)
srv = serve(node, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
assert srv, "port %d indisponible" % PORT

JETON_ECRAN = s.files[authmod.LocalToken.KIOSK_FILE].strip()      # ce que lit le compte ydz-kiosk
JETON_MAITRE = s.files[authmod.LocalToken.FILE].strip()           # ce que lit root (CLI)
ECRAN = {"X-YDZ-Local": JETON_ECRAN}
RACINE = {"X-YDZ-Local": JETON_MAITRE}


def http(methode, chemin, corps=None, entetes=None, brut=None):
    donnees = brut if brut is not None else (json.dumps(corps).encode() if corps is not None else None)
    req = urllib.request.Request(B + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
    if donnees is not None and brut is None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def zip_paquet(nom, version="9.9.9", fichiers=None, apres=True):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("YDZ-PAQUET.json", json.dumps({"nom": nom, "version": version}))
        for rel, txt in (fichiers or {"ui/temoin-1045.txt": "paquet installé\n"}).items():
            z.writestr(rel, txt)
        if apres:
            z.writestr("apres.sh", '#!/bin/bash\necho "apres.sh exécuté" > "$TEMOIN"\n')
    return b.getvalue()


def sauvegardes():
    return sorted(os.listdir(paquet.SAUVEGARDES))


def systemd_run():
    return [a for a in APPELS if a and a[0] in ("systemd-run", "systemctl")]


FICHIER_PAQUET = os.path.join(BASE, "ui", "temoin-1045.txt")
PIN = "482915"
try:
    # ======================================================================== 1. les jetons
    verifier("J1", JETON_ECRAN and JETON_ECRAN != JETON_MAITRE and JETON_MAITRE not in s.files[authmod.LocalToken.KIOSK_FILE],
             "le compte de l'écran reçoit un jeton DÉRIVÉ, jamais le jeton maître (root)")
    verifier("J2", (authmod.LocalToken.KIOSK_FILE, "ydz-kiosk") in s.publies,
             "copie publiée par publier_secret (dossier root 0750, fichier 0440, groupe ydz-kiosk)")
    lt = node.local
    verifier("J3", lt.niveau(JETON_MAITRE) == "racine" and lt.niveau(JETON_ECRAN) == "ecran"
             and lt.niveau(lt.cookie_valeur) == "ecran" and lt.niveau("x" * 43) is None and lt.niveau(None) is None
             and lt.niveau("é" * 40) is None and lt.niveau(JETON_MAITRE + "\n") is None and lt.niveau("z" * 5000) is None,
             "niveaux : maître = racine ; jeton de l'écran / cookie = écran ; le reste (accents compris) = rien, sans erreur")
    code, _ = http("GET", "/api/etat", entetes={"X-YDZ-Local": "é" * 43})
    verifier("J4", code in (401, 403), "un en-tête local avec accents est simplement refusé (plus d'erreur de comparaison)", code)
    lt2 =authmod.LocalToken(type(s)("forge", BASE), path="/x/jeton", kiosk_path="/x/k", separe="/x/sep")
    lt2.sys.files["/x/jeton"] = "A" * 43 + "\n"
    lt2.sys.files.pop("/x/sep", None)
    lt3 = authmod.LocalToken(lt2.sys, path="/x/jeton", kiosk_path="/x/k", separe="/x/sep")
    lt4 = authmod.LocalToken(lt2.sys, path="/x/jeton", kiosk_path="/x/k", separe="/x/sep")
    verifier("J5", lt3.renouvele and lt3.token != "A" * 43 and not lt4.renouvele and lt4.token == lt3.token,
             "mise à jour : le jeton maître (lisible par l'écran jusqu'en 1.0.44) est tiré à nouveau, une seule fois")
    s.files[authmod.LocalToken.ANCIEN_KIOSK_FILE] = "ancien jeton maître\n"
    node.local.publish()
    verifier("J6", authmod.LocalToken.ANCIEN_KIOSK_FILE not in s.files,
             "l'ancienne copie d'avant 1.0.15 (jeton maître, dossier du kiosque) est effacée")

    # ======================================================================== 2. lecture : toujours permise en local
    lectures = ["/api/etat", "/api/auth", "/api/maj/ydz", "/api/maj/sauvegardes", "/api/apps", "/api/acces",
                "/api/sauvegarde", "/api/systeme"]
    codes = {c: http("GET", c, entetes=ECRAN)[0] for c in lectures}
    verifier("L1", all(v == 200 for v in codes.values()), "écran local : les routes de lecture répondent sans code", codes)
    _, a = http("GET", "/api/auth", entetes=ECRAN)
    verifier("L2", a.get("local") is True and a.get("connecte") is True and a.get("session_pin") is False,
             "écran local : « connecté », mais aucune session PIN ouverte", a)
    code, _ = http("GET", "/api/etat")
    verifier("L3", code in (401, 403), "sans jeton : lecture refusée (inchangé)", code)

    # ======================================================================== 3. premier code PIN (écran)
    code, r = http("POST", "/api/auth/pin", {"pin": PIN}, ECRAN)
    verifier("P1", code == 200, "le PREMIER code se choisit sur l'écran, sans ancien code (inchangé)", (code, r))

    # ======================================================================== 4. paquet SANS code : refusé
    avant = sauvegardes()
    n_appels = len(systemd_run())
    code, r = http("POST", "/api/maj/paquet", entetes=dict(ECRAN, **{"Content-Type": "application/zip"}),
                   brut=zip_paquet("pirate"))
    verifier("A1", code == 401 and r.get("code") == "pin_requis" and r.get("preuve_forte") is True,
             "écran seul : paquet refusé (401, code PIN demandé)", (code, r))
    verifier("A2", sauvegardes() == avant and not os.path.exists(FICHIER_PAQUET) and not os.path.exists(TEMOIN)
             and len(systemd_run()) == n_appels,
             "rien n'est écrit (ni fichier, ni sauvegarde) et rien n'est lancé : le apres.sh témoin n'a pas tourné")
    # le corps n'est même pas lu : en-têtes annonçant 30 Mo, quelques octets envoyés, réponse 401 immédiate
    sk = socket.create_connection(("127.0.0.1", PORT), timeout=5)
    sk.sendall(("POST /api/maj/paquet HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nX-YDZ-Local: %s\r\nContent-Type: application/zip\r\n"
                "Content-Length: 31457280\r\n\r\nPK" % (PORT, JETON_ECRAN)).encode())
    t0 = time.monotonic()
    rep = sk.recv(4096).decode("utf-8", "replace")
    sk.close()
    verifier("A3", rep.startswith("HTTP/1.1 401") and time.monotonic() - t0 < 3,
             "le refus arrive AVANT la lecture du corps (30 Mo annoncés, 2 octets envoyés)", rep.split("\r\n")[0])
    # cookie portant le jeton maître : jamais « racine » (le cookie est celui du navigateur de l'écran)
    code, r = http("POST", "/api/maj/paquet", entetes={"Cookie": "ydz_local=" + JETON_MAITRE, "Content-Type": "application/zip"},
                   brut=zip_paquet("pirate-cookie"))
    verifier("A4", code == 401 and not os.path.exists(FICHIER_PAQUET), "jeton maître glissé dans le cookie : refusé quand même", code)
    # relais (tailscale serve) avec le jeton de l'écran : pas local du tout
    code, r = http("POST", "/api/maj/paquet", entetes=dict(ECRAN, **{"X-Forwarded-For": "100.64.0.9", "Content-Type": "application/zip"}),
                   brut=zip_paquet("pirate-relais"))
    verifier("A5", code in (401, 403) and not os.path.exists(FICHIER_PAQUET), "requête relayée : refusée", code)

    # ======================================================================== 5. code PIN faux : refusé et compté
    client = "ecran:127.0.0.1"      # 1.0.49 (G1-05) : la clé de limitation porte le canal (« ecran », « relais », « reseau »)
    reponses = [http("POST", "/api/auth/connexion", {"pin": "000001"}, ECRAN) for _ in range(5)]
    code_bon, r_bon = http("POST", "/api/auth/connexion", {"pin": PIN}, ECRAN)
    verifier("F1", [c for c, _ in reponses[:4]] == [401] * 4 and reponses[4][0] in (401, 429)
             and node.hub.auth.limiter.wait(client) > 0,
             "PIN faux : refusé, et chaque essai compte (5 ratés -> verrou)", [c for c, _ in reponses])
    verifier("F2", code_bon == 429 and not r_bon.get("jeton"), "pendant le verrou, même le bon code est refusé", (code_bon, r_bon.get("code")))
    node.hub.auth.limiter.success(client)        # fin du verrou (l'essai ne va pas attendre 30 s)

    # ======================================================================== 6. changement du code depuis l'écran
    code, r = http("POST", "/api/auth/pin", {"pin": "731946"}, ECRAN)
    verifier("C1", code == 401 and r.get("code") == "pin_incorrect", "écran seul : changer le code SANS l'ancien est refusé", (code, r))
    code, r = http("POST", "/api/auth/pin", {"pin": "731946", "ancien": "111111"}, ECRAN)
    verifier("C2", code in (401, 429) and node.hub.auth.limiter.d.get(client, {}).get("n", 0) >= 1,
             "ancien code faux : refusé et compté par la limitation", (code, r.get("code")))
    node.hub.auth.limiter.success(client)
    code, r = http("POST", "/api/auth/pin", {"pin": "731946", "ancien": PIN}, ECRAN)
    verifier("C3", code == 200, "avec l'ancien code : changé", code)
    code, r = http("POST", "/api/auth/pin", {"pin": PIN}, RACINE)
    verifier("C4", code == 200, "CLI root (jeton maître, « sudo ydz pin ») : remplace un code oublié sans l'ancien", code)

    # ======================================================================== 7. avec le code : accepté
    code, r = http("POST", "/api/auth/connexion", {"pin": PIN}, ECRAN)
    jeton = r.get("jeton")
    AVEC_PIN = dict(ECRAN, Authorization="Bearer %s" % jeton)
    verifier("O1", code == 200 and jeton, "connexion par code depuis l'écran : session ouverte", code)
    EXECUTER_TEMOIN["permis"] = True
    code, r = http("POST", "/api/maj/paquet", entetes=dict(AVEC_PIN, **{"Content-Type": "application/zip"}), brut=zip_paquet("légitime"))
    EXECUTER_TEMOIN["permis"] = False
    lancement = [a for a in systemd_run() if a[0] == "systemd-run"]
    verifier("O2", code == 200 and r.get("script") is True and os.path.isfile(FICHIER_PAQUET) and len(sauvegardes()) == len(avant) + 1,
             "avec la session PIN : paquet installé (fichier copié, sauvegarde faite)", (code, r.get("erreur")))
    verifier("O3", lancement and os.path.isfile(TEMOIN), "… et son apres.sh est confié à systemd-run (ici : témoin exécuté)",
             lancement[-1][:6] if lancement else None)

    # ======================================================================== 8. retour arrière
    histo = http("GET", "/api/maj/sauvegardes", entetes=ECRAN)[1]["sauvegardes"]
    ident = histo[0]["id"]
    code, r = http("POST", "/api/maj/annuler", {"sauvegarde": ident}, ECRAN)
    verifier("R1", code == 401 and r.get("preuve_forte") and os.path.isfile(FICHIER_PAQUET),
             "écran seul : retour arrière refusé, rien n'est remis", (code, r.get("code")))
    code, r = http("POST", "/api/maj/annuler", {"sauvegarde": ident}, AVEC_PIN)
    verifier("R2", code == 200 and not os.path.exists(FICHIER_PAQUET), "avec la session PIN : paquet annulé", (code, r.get("erreur")))

    # ======================================================================== 9. source des mises à jour
    code, r = http("POST", "/api/maj/reglages", {"depot": "attaquant/faux", "maj_depot": "attaquant/faux",
                                                 "url": "https://exemple.invalid/x.zip", "auto_nuit": False}, ECRAN)
    verifier("S1", code == 200 and r.get("depot") == "Youdzyo/ydz-os" and node.hub.majydz.depot == "Youdzyo/ydz-os"
             and majydz.url_index(node.hub.majydz.depot).startswith("https://raw.githubusercontent.com/Youdzyo/ydz-os/"),
             "écran : aucun réglage ne change la source (dépôt lu dans ydz.conf, que l'API n'écrit pas)", r.get("depot"))
    conf_avant = s.files.get("/etc/ydz/ydz.conf", "")
    codes = [http("POST", "/api/ecran", {"rotation": "90\nmaj_depot=attaquant/faux"}, ECRAN)[0],
             http("POST", "/api/affichage", {"curseur": "oui\nmaj_depot=attaquant/faux"}, ECRAN)[0]]
    verifier("S2", codes == [400, 400] and "attaquant" not in s.files.get("/etc/ydz/ydz.conf", "") and
             s.files.get("/etc/ydz/ydz.conf", "") == conf_avant,
             "ydz.conf : une valeur avec retour à la ligne (maj_depot glissé) est refusée", codes)
    ecritures = sorted({str(r[1].pattern) for r in __import__("ydz.node", fromlist=["ROUTES"]).ROUTES if r[0] == "POST"})
    verifier("S3", not any("depot" in e or "source" in e for e in ecritures), "aucune route ne s'appelle « dépôt » ou « source »")
    code, r = http("POST", "/api/sauvegarde", {"hote": "192.168.1.66", "partage": "pirate"}, ECRAN)
    verifier("S4", code == 401 and r.get("preuve_forte") and node.hub.sauvegarde.reglages()["hote"] != "192.168.1.66",
             "écran seul : changer la DESTINATION des sauvegardes (archive de l'état de la tour) est refusé", code)
    code, r = http("POST", "/api/sauvegarde/preparer-pc", {}, ECRAN)
    verifier("S5", code == 401 and "phrase" not in r, "écran seul : la phrase de chiffrement des sauvegardes n'est pas montrée", code)
    code, _ = http("POST", "/api/sauvegarde", {"heure": "03:30"}, ECRAN)
    code2, _ = http("POST", "/api/sauvegarde", {"hote": "192.168.1.35"}, AVEC_PIN)
    verifier("S6", code == 200 and code2 == 200, "heure : sans code (inchangé) ; destination : avec la session PIN", (code, code2))

    # ======================================================================== 10. OTA officielle depuis l'écran, sans code
    os.makedirs(majydz.DOSSIER, exist_ok=True)
    v = "9.0.1"
    zv = zip_paquet("YDZ OS " + v, version=v, apres=False)
    with open(os.path.join(majydz.DOSSIER, "ydz-%s.zip" % v), "wb") as fh:
        fh.write(zv)
    import hashlib
    with open(os.path.join(majydz.DOSSIER, "ydz-%s.json" % v), "w") as fh:
        json.dump({"version": v, "taille": len(zv), "sha256": hashlib.sha256(zv).hexdigest()}, fh)
    node.hub.majydz._regler(releases=[{"version": v, "nom": "YDZ OS " + v, "fichier": "ydz-%s.zip" % v,
                                       "taille": len(zv), "sha256": hashlib.sha256(zv).hexdigest()}])
    s.spawned.clear()
    code, r = http("POST", "/api/maj/ydz/installer", {"versions": ["6.6.6"], "url": "https://exemple.invalid/x.zip",
                                                      "sha256": "0" * 64, "depot": "attaquant/faux"}, ECRAN)
    ch = majydz.lire_chaine(majydz.DOSSIER) or {}
    verifier("U1", code == 200 and r.get("versions") == [v] and ch.get("versions") == [v],
             "OTA officielle : « Installer » marche depuis l'écran SANS code, pour les seules versions vérifiées", (code, r.get("versions")))
    verifier("U2", s.spawned and s.spawned[-1][0] == "ydz-maj-chaine" and "attaquant" not in json.dumps(ch)
             and "exemple.invalid" not in json.dumps(ch),
             "… et l'appelant n'influence ni la liste, ni l'adresse, ni l'empreinte (corps ignoré)")
    ch.update(etat="fini")
    majydz.ecrire_chaine(ch, majydz.DOSSIER)

    # ======================================================================== 11. apps qui pilotent Docker
    code, r = http("POST", "/api/apps/portainer/installer", {"noeud": "forge"}, ECRAN)
    verifier("D1", code == 401 and r.get("preuve_forte"), "écran seul : installer Portainer (socket Docker) est refusé", (code, r.get("code")))
    code, r = http("POST", "/api/agent/apps/dockge/installer", {}, ECRAN)
    verifier("D2", code == 401 and r.get("preuve_forte"), "… même par la route d'agent du hub, appelée en direct", (code, r.get("code")))
    code, r = http("POST", "/api/apps/netdata/reglages", {"noeud": "forge"}, ECRAN)
    verifier("D3", code == 401, "régler une app à droits étendus (netdata) : refusé sans code", code)
    code, r = http("POST", "/api/apps/uptime-kuma/installer", {"noeud": "forge"}, ECRAN)
    # 1.0.49 : la preuve forte vaut désormais pour toute app (voir 1.0.49-pin-apps.py) — avant, celle-ci passait sans code.
    verifier("D4", code == 401 and r.get("preuve_forte"), "app ordinaire (Uptime Kuma) : le code est demandé aussi (depuis la 1.0.49)", (code, r.get("erreur")))
    code, r = http("POST", "/api/apps/portainer/installer", {"noeud": "forge"}, AVEC_PIN)
    verifier("D5", code == 200 and r.get("tache"), "Portainer avec la session PIN : accepté", (code, r.get("erreur")))

    # ------------------------------------------------------------------------ A45-01 : au-delà des drapeaux
    from ydz import apps as appsmod
    refus = {}
    for i in ("homeassistant", "music-assistant", "zigbee2mqtt", "wg-easy", "node-exporter"):
        refus[i] = http("POST", "/api/apps/%s/installer" % i, {"noeud": "forge"}, ECRAN)[0]
    verifier("D6", all(c == 401 for c in refus.values()),
             "écran seul : réseau de l'hôte, bus système, périphérique, modules du noyau, disque entier → refusés", refus)
    code, r = http("POST", "/api/agent/apps/homeassistant/reglages", {}, ECRAN)
    verifier("D7", code == 401 and r.get("preuve_forte"), "… réglages compris, route d'agent comprise", (code, r.get("code")))
    code, r = http("POST", "/api/apps/app-qui-n-existe-pas/installer", {"noeud": "forge"}, ECRAN)
    verifier("D8", code in (401, 404), "app inconnue du catalogue : jamais acceptée sans code", code)
    gabarit = "services:\n  x:\n    image: x\n    ports:\n      - \"8128:8080/tcp\"\n    volumes:\n      - ${YDZ_DATA}/d:/d\n%s"
    cas = {
        "données seules": ("", False),
        "volume nommé": ("      - donnees:/var/lib/x\n", False),
        "horloge en lecture seule": ("      - /etc/localtime:/etc/localtime:ro\n", False),
        "horloge en écriture": ("      - /etc/localtime:/etc/localtime\n", True),
        "bus système": ("      - /run/dbus:/run/dbus:ro\n", True),
        "disque entier": ("      - /:/host:ro\n", True),
        "entre guillemets": ("      - \"/etc:/etc-hote\"\n", True),
        "chemin relatif": ("      - ./x:/x\n", True),
        "dossier personnel": ("      - ~/.ssh:/cles\n", True),
        "forme longue": ("      - type: bind\n        source: /var/lib/ydz\n        target: /y\n", True),
        "réseau de l'hôte": ("    network_mode: \"host\"\n", True),
        "espace de processus": ("    pid: host\n", True),
        "ipc de l'hôte": ("    ipc: host\n", True),
        "périphérique": ("    devices:\n      - ${PERIPH}:/dev/x\n", True),
        "capacités": ("    cap_add:\n      - NET_ADMIN\n", True),
        "privilégié": ("    privileged: true\n", True),
        "socket Docker": ("      - /var/run/docker.sock:/var/run/docker.sock:ro\n", True),
        "volumes d'un autre": ("    volumes_from:\n      - autre\n", True),
    }
    faux = {n: appsmod.touche_hote({}, gabarit % c) for n, (c, attendu) in cas.items()
            if appsmod.touche_hote({}, gabarit % c) != attendu}
    verifier("D9", not faux, "touche_hote : %d formes de compose classées (montages de l'hôte, espaces de l'hôte, "
             "périphériques) sans confondre ports, volumes nommés ni données de l'app" % len(cas), faux)
    import re as _re
    oublies = []
    for i, a in sorted(node.apps.catalog.items()):
        c = open(os.path.join(BASE, "apps", i, "compose.yml"), encoding="utf-8").read()
        durs = [m for m in _re.findall(r"^\s*-\s*[\"']?(/[^:\"'\s]*):", c, _re.M) if m != "/etc/localtime"]
        if (durs or _re.search(r"(network_mode|pid|ipc):\s*[\"']?host|devices:|cap_add:|privileged:|security_opt:", c)) \
                and not a.get("hote"):
            oublies.append(i)
    sensibles = sorted(i for i, a in node.apps.catalog.items() if a.get("hote"))
    verifier("D10", not oublies and "uptime-kuma" not in sensibles and "ollama" not in sensibles
             and "jellyfin" not in sensibles and 8 <= len(sensibles) <= 20,
             "catalogue entier : toute app qui sort de ses données est marquée, les apps ordinaires ne le sont pas",
             (oublies, sensibles))
    z = node.apps.catalog["zigbee2mqtt"]
    def regler(v):
        try:
            appsmod.check_settings(z, {"PERIPH": v, "MQTT_PASSWORD": "motdepasse-assez-long"})
            return True
        except Exception:
            return False
    verifier("D11", regler("/dev/ttyUSB0") and regler("/dev/serial/by-id/usb-x") and not regler("/dev/../etc/shadow")
             and not regler("/dev/./sda") and not regler("/etc/shadow"),
             "réglage « périphérique » : sous /dev, sans détour par « .. »")
    avant = len(node.hub.auth.sessions)
    code, r = http("POST", "/api/auth/pin", {"pin": "123456", "ancien": PIN}, ECRAN)
    verifier("D12", code == 400 and len(node.hub.auth.sessions) == avant,
             "changement de code refusé (nouveau code trop simple) : aucune session ne reste ouverte (A45-03)",
             (code, avant, len(node.hub.auth.sessions)))

    # ======================================================================== 12. actions ordinaires : inchangées
    code, _ = http("POST", "/api/ventilo", {"mode": "silence"}, ECRAN)
    code2, _ = http("POST", "/api/maj/ydz/verifier", {}, ECRAN)
    verifier("N1", code == 200 and code2 == 200, "actions sans élévation (ventilateur, recherche de mises à jour) : sans code", (code, code2))

    # ======================================================================== 13. session fermée = preuve perdue
    http("POST", "/api/auth/deconnexion", {}, AVEC_PIN)
    code, _ = http("POST", "/api/maj/annuler", {}, AVEC_PIN)
    verifier("Z1", code == 401, "session fermée : le jeton ne vaut plus rien", code)
finally:
    srv.shutdown()
    subprocess.run, subprocess.Popen = _run_vrai, _popen_vrai
    shutil.rmtree(TMP, ignore_errors=True)

print()
print("%d échec(s)%s" % (len(echecs), (" : " + ", ".join(echecs)) if echecs else ""))
sys.exit(1 if echecs else 0)

#!/usr/bin/env python3
"""Régression 1.0.50 — Wi-Fi sous code PIN et serveur ntfy revérifié à chaque envoi (A49-06).

    python3 securite/regression/1.0.50-wifi-canal.py [dossier src]

  W : changer de Wi-Fi, en oublier un ou couper la radio demande le code PIN, même sur l'écran, sauf tant qu'aucun
      code n'est choisi (premier démarrage). Chercher les réseaux et rallumer le Wi-Fi restent libres.
  K : changer le serveur du Canal Claude demande le code.
  R : renommer la tour sur le réseau demande le code (A50-01). L : seuls le hub et les Pi vérifiés comptent comme « Pi du
      labo » pour le serveur ntfy (A50-02).
  N : l'adresse du serveur ntfy (alertes, Canal) est revérifiée avant chaque envoi ou relevé.
Le démon tourne en simulation, en mémoire, sur un port libre, sans aucune commande réelle ni requête sortante.
"""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1050-")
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
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

paquet.SAUVEGARDES = os.path.join(TMP, "sauvegardes")
paquet.JOURNAL = os.path.join(TMP, "paquets.log")
majydz.DOSSIER = os.path.join(TMP, "maj")
echecs = []
PIN = "482915"
HOTE_TS = "forge.tail1234.ts.net"


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""),
          flush=True)
    if not ok:
        echecs.append(ident)


def port_libre():
    with socket.socket() as x:
        x.bind(("127.0.0.1", 0))
        return x.getsockname()[1]


class Banc:
    """Un hub simulé : écoute web, et écoute du relais si demandé. Code PIN choisi, session ouverte."""

    def __init__(self, machine="forge", relais=False, **options):
        self.s = SimSystem(machine, BASE)
        self.node = Node(self.s, config.Config(*config.parse_conf("noeuds=%s\nrole=forge\n" % machine)), BASE, **options)
        self.node.local.open = False
        self.port, self.port_relais = port_libre(), None
        self.serveurs = [serve(self.node, self.port, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)]
        if relais:
            self.port_relais = port_libre()
            self.serveurs.append(serve(self.node, self.port_relais, os.path.join(BASE, "ui"), host="127.0.0.1",
                                       tries=1, relais=True))
        assert all(self.serveurs), "port indisponible"
        self.ECRAN = {"X-YDZ-Local": self.s.files[authmod.LocalToken.KIOSK_FILE].strip()}
        self.RACINE = {"X-YDZ-Local": self.s.files[authmod.LocalToken.FILE].strip()}
        assert self.http("POST", "/api/auth/pin", {"pin": PIN}, self.RACINE)[0] == 200
        c, r = self.http("POST", "/api/auth/connexion", {"pin": PIN}, self.RACINE)
        assert c == 200, (c, r)
        self.SESSION = {"Authorization": "Bearer %s" % r["jeton"]}

    def http(self, methode, chemin, corps=None, entetes=None, source=None, port=None):
        """source : adresse d'origine (127.0.0.x). 127.0.0.1 = la tour elle-même ; toute autre = « le réseau »."""
        cx = http.client.HTTPConnection("127.0.0.1", port or self.port, timeout=20,
                                        source_address=(source, 0) if source else None)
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

    def reponses(self, octets, port=None):
        """Envoie des octets bruts sur UNE connexion ; rend (lignes de statut reçues, connexion fermée par le serveur)."""
        x = socket.create_connection(("127.0.0.1", port or self.port), timeout=6)
        x.sendall(octets)
        recu, ferme = b"", False
        try:
            while True:
                m = x.recv(65536)
                if not m:
                    ferme = True
                    break
                recu += m
        except socket.timeout:
            pass
        finally:
            x.close()
        statuts, reste = [], recu
        while reste.startswith(b"HTTP/1.1 "):
            tete, _, suite = reste.partition(b"\r\n\r\n")
            statuts.append(int(tete.split(b" ")[1]))
            n = 0
            for ligne in tete.split(b"\r\n")[1:]:
                if ligne.lower().startswith(b"content-length:"):
                    n = int(ligne.split(b":")[1])
            reste = suite[n:]
        return statuts, ferme

    def fermer(self):
        for x in self.serveurs:
            x.shutdown()
            x.server_close()



bancs = []
try:
    # ================================================================== Wi-Fi : code PIN, sauf avant le premier code
    b = Banc.__new__(Banc)
    b.s = SimSystem("forge", BASE)
    b.node = Node(b.s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), BASE)
    b.node.local.open = False
    b.port = port_libre()
    b.serveurs = [serve(b.node, b.port, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)]
    bancs.append(b)
    ECRAN = {"X-YDZ-Local": b.s.files[authmod.LocalToken.KIOSK_FILE].strip()}
    RACINE = {"X-YDZ-Local": b.s.files[authmod.LocalToken.FILE].strip()}
    c, r = b.http("POST", "/api/wifi/connecter", {"ssid": "Voisin"}, ECRAN)
    verifier("W1", c != 401 and r.get("code") not in ("pin_requis", "pin_non_defini"),
             "aucun code PIN choisi (premier démarrage) : l'écran peut changer de Wi-Fi", (c, r.get("code")))
    assert b.http("POST", "/api/auth/pin", {"pin": PIN}, RACINE)[0] == 200
    for ident, chemin, corps in (("W2", "/api/wifi/connecter", {"ssid": "Voisin"}),
                                 ("W3", "/api/wifi/oublier", {"uuid": "x"}),
                                 ("W4", "/api/wifi/radio", {"actif": False}),
                                 ("W5", "/api/wifi/radio", {})):
        c, r = b.http("POST", chemin, corps, ECRAN)
        verifier(ident, c == 401 and r.get("code") == "pin_requis" and r.get("preuve_forte"),
                 "code choisi : écran seul, %s %s → code demandé" % (chemin, json.dumps(corps)), (c, r.get("code")))
    c, r = b.http("POST", "/api/wifi/radio", {"actif": True}, ECRAN)
    verifier("W6", c != 401, "rallumer le Wi-Fi reste libre", (c, r.get("code")))
    c, r = b.http("POST", "/api/wifi/scan", {}, ECRAN)
    verifier("W7", c == 200, "chercher les réseaux reste libre", c)
    c, r = b.http("POST", "/api/auth/connexion", {"pin": PIN}, RACINE)
    SESSION = dict(ECRAN, Authorization="Bearer %s" % r["jeton"])
    c, r = b.http("POST", "/api/wifi/connecter", {"ssid": "Voisin"}, SESSION)
    verifier("W8", c not in (401, 403), "avec le code : changer de Wi-Fi est permis", (c, r.get("code")))

    # ================================================================== A50-01 : renommer la tour sur le réseau
    c, r = b.http("POST", "/api/general/nom", {"hote": "forge2"}, ECRAN)
    verifier("R1", c == 401 and r.get("code") == "pin_requis", "écran seul : renommer la tour sur le réseau → code demandé",
             (c, r.get("code")))
    c, r = b.http("POST", "/api/general/nom", {"hote": "forge"}, ECRAN)
    verifier("R2", c == 200, "garder le même nom reste libre", (c, r.get("code")))

    # ================================================================== A50-02 : seuls les Pi vérifiés comptent
    from ydz import notifs as nm
    vrais_noeuds = b.node.hub.nodes
    b.node.hub.nodes = lambda st: [{"nom": "forge", "ip": "192.168.1.10"},
                                   {"nom": "vault", "ip": "192.168.1.20", "verifie": True},
                                   {"nom": "intrus", "ip": "192.168.1.1", "connu": True}]
    labo = b.node.hub.notifs._hotes_labo()
    verifier("L1", {"forge", "vault.local", "192.168.1.20"} <= labo and not ({"intrus", "intrus.local", "192.168.1.1"} & labo),
             "Pi du labo permis : le hub et les pairs vérifiés seulement", sorted(labo))
    b.node.hub.nodes = vrais_noeuds

    # ================================================================== A49-06 : serveur du Canal sous code PIN
    for ident, h, attendu in (("K1", ECRAN, 401), ("K2", SESSION, 200)):
        c, r = b.http("POST", "/api/agents", {"action": "canal", "serveur": "https://ntfy.sh"}, h)
        verifier(ident, c == attendu, "changer le serveur du Canal Claude : %s" % ("écran seul → code demandé"
                 if attendu == 401 else "avec le code → permis"), (c, r.get("code")))
    c, r = b.http("POST", "/api/agents", {"action": "canal", "actif": False}, ECRAN)
    verifier("K3", c == 200, "allumer ou couper le Canal reste libre", c)

    # ================================================================== A49-06 : hôte revérifié à chaque envoi
    from ydz import notifs as notifsmod, agents as agentsmod
    nt = b.node.hub.notifs
    ag = b.node.hub.agents
    envois = []
    vrai_http, vrai_brut = b.s.http, b.s.http_brut
    b.s.http = lambda *a, **k: (envois.append(a[1]), (200, {}))[1]
    b.s.http_brut = lambda *a, **k: (envois.append(a[1]), (200, {}, b""))[1]
    reponses = {"ntfy.exemple.fr": True}
    notifsmod.hote_public = lambda h: reponses.get(h, False)
    nt.reel = ag.canal.reel = True
    reg = dict(nt.reglages(), ntfy_serveur="https://ntfy.exemple.fr", ntfy_sujet="essai-1050")
    err = nt.envoyer("ntfy", {"type": "test", "texte": "t"}, reg)
    verifier("N1", err is None and envois == ["https://ntfy.exemple.fr/essai-1050"], "nom public : l'alerte part", (err, envois))
    reponses["ntfy.exemple.fr"] = False            # le DNS répond maintenant une adresse du réseau local
    envois.clear()
    err = nt.envoyer("ntfy", {"type": "test", "texte": "t"}, reg)
    verifier("N2", err and not envois, "le même nom mène au réseau local : rien n'est envoyé", (err, envois))
    ag.canal._tour({"serveur": "https://ntfy.exemple.fr", "sujet": "s", "cle": "k"})
    verifier("N3", not envois and ag.canal.erreur, "Canal Claude : aucun relevé vers ce nom", (envois, ag.canal.erreur))
    reponses["ntfy.exemple.fr"] = True
    ag.canal._tour({"serveur": "https://ntfy.exemple.fr", "sujet": "s", "cle": "k"})
    verifier("N4", len(envois) == 1, "nom de nouveau public : le relevé repart", envois)
    b.s.http, b.s.http_brut = vrai_http, vrai_brut
finally:
    for x in bancs:
        try:
            x.fermer()
        except Exception:      # noqa: BLE001 — fermeture au mieux
            pass
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)%s" % (len(echecs), (" : " + ", ".join(echecs)) if echecs else " — Tout passe"))
sys.exit(1 if echecs else 0)

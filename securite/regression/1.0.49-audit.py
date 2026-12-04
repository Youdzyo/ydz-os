#!/usr/bin/env python3
"""Régression 1.0.49 — suites de l'audit indépendant de la version (constats A49-01, A49-02, A49-03, A49-05, A49-10, A49-11).

    python3 securite/regression/1.0.49-audit.py [dossier src]

  A49-02 : une requête qui annonce un corps que le serveur ne lit pas reçoit UNE réponse, puis la connexion est fermée ;
           une longueur de corps ambiguë (Transfer-Encoding, Content-Length en double) est refusée.
  A49-01 : le budget d'essais « accès HTTPS » ne se choisit pas depuis le port web avec un en-tête de relais.
  A49-03 : formater un disque et changer le mot de passe des partages demandent le code PIN, même sur l'écran.
  A49-05 : les réglages d'une app absente du catalogue sont masqués sans preuve forte.
  A49-10 : une ligne d'en-tête mal formée (le reste des en-têtes est alors ignoré) ferme la connexion.
  A49-11 : le serveur de l'espace visiteurs ferme la connexion quand une requête annonce un corps.
Le démon tourne en simulation, en mémoire, sur des ports libres, sans aucune commande réelle.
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
TMP = tempfile.mkdtemp(prefix="ydz-1049a-")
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
    # ================================================================== A49-02 : un corps non lu ferme la connexion
    b = Banc(relais=True)
    bancs.append(b)
    avant = set(b.node.state.get("apps", {}))
    # La requête qui suit sur la même connexion : une action sous preuve forte, avec une session PIN valide. Elle ne
    # doit JAMAIS être traitée quand elle arrive à la place d'un corps annoncé.
    def cas_pour(hote, relaye):
        suite = ("POST /api/apps/dufs/installer HTTP/1.1\r\nHost: %s\r\nContent-Length: 0\r\n%s\r\n\r\n"
                 % (hote, "Authorization: " + b.SESSION["Authorization"])).encode()
        t = "Host: %s\r\n%s" % (hote, "X-Forwarded-For: 100.64.0.66\r\n" if relaye else "")

        def avec_corps(premiere_ligne, entetes=""):
            return ("%s\r\n%s%sContent-Type: text/plain\r\nContent-Length: %d\r\n\r\n"
                    % (premiere_ligne, t, entetes, len(suite))).encode() + suite

        return [
            ("D1", "POST hors /api/", avec_corps("POST /ailleurs HTTP/1.1"), 404),
            ("D2", "POST d'une autre origine", avec_corps("POST /api/tour/eteindre HTTP/1.1", "Origin: https://exemple.invalid\r\n"), 403),
            ("D3", "GET avec un corps", avec_corps("GET /api/ping HTTP/1.1"), 200),
            ("D4", "HEAD avec un corps", avec_corps("HEAD /api/ping HTTP/1.1"), None),
            ("D5", "PUT", avec_corps("PUT /api/ping HTTP/1.1"), 405),
            ("D6", "DELETE", avec_corps("DELETE /api/ping HTTP/1.1"), 405),
            ("D7", "GET d'un fichier de l'interface avec un corps", avec_corps("GET /manifest.webmanifest HTTP/1.1"), None),
            ("D8", "POST Transfer-Encoding",
             ("POST /api/ping HTTP/1.1\r\n%sTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n" % t).encode() + suite, 400),
            ("D9", "POST à deux Content-Length",
             ("POST /api/ping HTTP/1.1\r\n%sContent-Length: 0\r\nContent-Length: %d\r\n\r\n" % (t, len(suite))).encode() + suite, 400),
            ("D10", "GET à Content-Length illisible",
             ("GET /api/ping HTTP/1.1\r\n%sContent-Length: abc\r\n\r\n" % t).encode() + suite, 200),
        ]

    for port, nom in ((b.port_relais, "relais"), (b.port, "web")):
        relaye = port == b.port_relais
        for ident, texte, octets, attendu in cas_pour(HOTE_TS if relaye else "127.0.0.1:%d" % port, relaye):
            statuts, ferme = b.reponses(octets, port)
            verifier(ident, len(statuts) == 1 and ferme and (attendu is None or statuts[0] == attendu),
                     "%s (%s) : une seule réponse, connexion fermée" % (texte, nom), (statuts, ferme))
    verifier("D11", set(b.node.state.get("apps", {})) == avant and not b.node.tasks.busy(),
             "aucune installation lancée par une requête arrivée à la place d'un corps",
             sorted(set(b.node.state.get("apps", {})) - avant))

    # témoins : la connexion gardée ouverte continue de servir quand le corps a été lu (ou qu'il n'y en a pas)
    corps = b'{"pin":"000000"}'
    normal = ("POST /api/auth/connexion HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n"
              "Content-Length: %d\r\n\r\n" % (b.port, len(corps))).encode() + corps
    ping = ("GET /api/ping HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % b.port).encode()
    statuts, ferme = b.reponses(normal + ping)
    verifier("D12", statuts == [401, 200] and not ferme, "témoin : POST ordinaire (corps lu) puis GET sur la même connexion",
             (statuts, ferme))
    statuts, ferme = b.reponses(ping + ping + ping)
    verifier("D13", statuts == [200, 200, 200] and not ferme, "témoin : trois requêtes sans corps sur la même connexion",
             (statuts, ferme))
    zero = ("POST /api/ecran/billet HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Length: 0\r\n\r\n" % b.port).encode()
    statuts, ferme = b.reponses(zero + ping)
    verifier("D14", len(statuts) == 2 and statuts[1] == 200 and not ferme,
             "témoin : POST « Content-Length: 0 » puis GET sur la même connexion", (statuts, ferme))
    c, r = b.http("POST", "/api/auth/connexion", {"pin": PIN}, {"X-Forwarded-For": "100.64.0.9"}, port=b.port_relais)
    verifier("D15", c == 200 and r.get("jeton"), "témoin : connexion par code sur l'écoute du relais", c)

    # ================================================================== A49-01 : le canal « relais » ne se choisit pas
    for ident, texte, entetes in (("C1", "X-Forwarded-For", {"X-Forwarded-For": "1.2.3.4"}),
                                  ("C2", "Host en .ts.net", {"Host": "forge.autre.ts.net"})):
        b = Banc(relais=True)
        bancs.append(b)
        for i in range(authmod.Auth.CANAL_MAX if hasattr(authmod.Auth, "CANAL_MAX") else 20):
            b.http("POST", "/api/auth/connexion", {"pin": "000000"}, entetes, source="127.0.0.%d" % (10 + i))
        c, r = b.http("POST", "/api/auth/connexion", {"pin": PIN}, {"X-Forwarded-For": "100.64.0.7"}, port=b.port_relais)
        verifier(ident, c == 200 and r.get("jeton"),
                 "faux codes venus du port web avec « %s » : le bon code passe toujours par l'accès HTTPS" % texte,
                 (c, r.get("erreur")))
        c, r = b.http("POST", "/api/auth/connexion", {"pin": PIN}, entetes, source="127.0.0.200")
        verifier(ident + "b", c == 429, "… et ces essais ont bien été comptés sur le budget du réseau", (c, r.get("erreur")))
        c, r = b.http("POST", "/api/auth/connexion", {"pin": PIN}, b.ECRAN)
        verifier(ident + "c", c == 200, "… sans fermer l'écran de la tour", c)

    # ================================================================== A49-03 : formater, mot de passe des partages
    b = Banc("vault", sync_tasks=True)
    bancs.append(b)
    AVEC_PIN = dict(b.ECRAN, **b.SESSION)
    c, st = b.http("GET", "/api/stockage", None, b.ECRAN)
    cible = next(d for d in st.get("disques", []) if d["formatable"])
    c1, p = b.http("POST", "/api/stockage/formater/preparer", {"disque": cible["chemin"], "nom": "essai"}, b.ECRAN)
    verifier("S1", c1 == 200 and p.get("jeton"), "écran seul : préparer un formatage (n'écrit rien) reste possible", c1)
    appels = len(b.s.calls)
    c2, r = b.http("POST", "/api/stockage/confirmer", {"jeton": p.get("jeton"), "phrase": p.get("phrase")}, b.ECRAN)
    verifier("S2", c2 == 401 and r.get("code") == "pin_requis" and r.get("preuve_forte"),
             "écran seul : confirmer le formatage → code demandé", (c2, r.get("code")))
    c3, r = b.http("POST", "/api/agent/stockage/confirmer", {"jeton": p.get("jeton"), "phrase": p.get("phrase")}, b.ECRAN)
    outils = [x[0] for x in b.s.calls[appels:] if x and x[0] in ("wipefs", "sgdisk", "mkfs.ext4", "parted", "mdadm")]
    verifier("S3", c3 == 401 and not outils, "… y compris par la route du nœud, et rien n'a été lancé", (c3, outils))
    c4, r = b.http("POST", "/api/stockage/confirmer", {"jeton": p.get("jeton"), "phrase": p.get("phrase")}, AVEC_PIN)
    verifier("S4", c4 == 200 and r.get("tache"), "avec le code PIN : le formatage part", (c4, r.get("erreur")))
    for ident, chemin in (("S5", "/api/stockage/samba/mot-de-passe"), ("S6", "/api/agent/stockage/samba/mot-de-passe")):
        c, r = b.http("POST", chemin, {"mot_de_passe": "Essai-Partages-49"}, b.ECRAN)
        verifier(ident, c == 401 and r.get("code") == "pin_requis", "écran seul : %s → code demandé" % chemin, (c, r.get("code")))
    c, r = b.http("POST", "/api/stockage/samba/mot-de-passe", {"mot_de_passe": "Essai-Partages-49"}, AVEC_PIN)
    verifier("S7", c == 200, "avec le code PIN : le mot de passe des partages change", (c, r.get("erreur")))
    c, r = b.http("POST", "/api/stockage/liberer/apercu", {}, b.ECRAN)
    verifier("S8", c != 401, "écran seul : l'aperçu « libérer de la place » reste possible", c)

    # ================================================================== A49-10 : en-têtes mal formés
    b = Banc()
    bancs.append(b)
    suite = ("GET /api/ping HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % b.port).encode()
    for ident, texte, entete in (("E1", "espace avant les deux-points", b"Content-Length : %d\r\n"),
                                 ("E2", "ligne sans deux-points puis Content-Length", b"cassee\r\nContent-Length: %d\r\n"),
                                 ("E3", "Transfer-Encoding vide", b"Transfer-Encoding:\r\nContent-Length: %d\r\n")):
        for methode in (b"GET /api/ping", b"POST /nimporte"):
            octets = (methode + b" HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n" % b.port + entete % len(suite) + b"\r\n") + suite
            statuts, ferme = b.reponses(octets)
            verifier(ident, len(statuts) == 1 and ferme, "%s (%s) : une seule réponse, connexion fermée"
                     % (texte, methode.split()[0].decode()), (statuts, ferme))

    # ================================================================== A49-11 : serveur de l'espace visiteurs
    import threading
    from ydz import visiteur
    pv = port_libre()
    sv = visiteur.ServeurVisiteur(os.path.join(BASE, "ui"), port=pv)
    threading.Thread(target=sv.serve_forever, daemon=True).start()
    try:
        cachee = b"GET /CACHEE HTTP/1.1\r\nHost: x.ts.net\r\n\r\n"
        for ident, ligne in (("V1", b"POST /g/x HTTP/1.1"), ("V2", b"GET /g/x HTTP/1.1"), ("V3", b"OPTIONS / HTTP/1.1")):
            statuts, ferme = b.reponses(ligne + b"\r\nHost: x.ts.net\r\nContent-Length: %d\r\n\r\n" % len(cachee) + cachee, pv)
            verifier(ident, len(statuts) == 1 and ferme, "espace visiteurs, %s avec un corps : une seule réponse, connexion fermée"
                     % ligne.split()[0].decode(), (statuts, ferme))
        g = b"GET /g/x HTTP/1.1\r\nHost: x.ts.net\r\n\r\n"
        statuts, ferme = b.reponses(g + g, pv)
        verifier("V4", statuts == [404, 404], "témoin : deux visites sans corps sur la même connexion, servies toutes les deux",
                 (statuts, ferme))
    finally:
        sv.shutdown()
        sv.server_close()

    # ================================================================== A49-05 : app absente du catalogue
    b = Banc()
    bancs.append(b)
    apps = dict(b.node.state.get("apps", {}))
    apps["ancienne-app"] = {"reglages": {"MOT_DE_PASSE": "secret-TEMOIN-49", "VIDE": ""},
                            "donnees": "/var/lib/ydz/donnees/ancienne-app", "installe_le": 1}
    b.node.state.set("apps", apps)
    b.node.tick()
    c, etat = b.http("GET", "/api/etat", None, b.ECRAN)
    c2, ag = b.http("GET", "/api/agent/apps", None, b.ECRAN)
    verifier("H1", c == 200 and c2 == 200 and "secret-TEMOIN-49" not in json.dumps([etat, ag], ensure_ascii=False),
             "écran seul : les réglages d'une app absente du catalogue sont masqués (/api/etat, /api/agent/apps)")
    fiche = [a for a in ag.get("installees", ag.get("apps", [])) if a.get("id") == "ancienne-app"] if isinstance(ag, dict) else []
    verifier("H2", "ancienne-app" in json.dumps(ag), "… l'app reste listée", fiche[:1])
    c, ag = b.http("GET", "/api/agent/apps", None, dict(b.ECRAN, **b.SESSION))
    verifier("H3", c == 200 and "secret-TEMOIN-49" in json.dumps(ag, ensure_ascii=False),
             "avec le code PIN : ils sont lisibles")
finally:
    for x in bancs:
        try:
            x.fermer()
        except Exception:      # noqa: BLE001 — fermeture au mieux
            pass
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)%s" % (len(echecs), (" : " + ", ".join(echecs)) if echecs else " — Tout passe"))
sys.exit(1 if echecs else 0)

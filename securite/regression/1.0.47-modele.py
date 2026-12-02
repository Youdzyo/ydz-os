#!/usr/bin/env python3
"""Régression 1.0.47 — téléchargement du modèle local des agents (ydz/agents.py : ModeleLocal, route /api/agents/modele).

    python3 securite/regression/1.0.47-modele.py [dossier src]        (par défaut : src/ du dépôt)

Le VRAI démon (Node + serveur HTTP) tourne dans ce processus, en simulation, sur un port libre de 127.0.0.1, avec la
confiance locale FERMÉE (il faut un jeton). Ollama est remplacé par un FAUX serveur local (http.server sur un autre port
libre de 127.0.0.1) ; OLLAMA_URL est redirigée vers lui. Aucune autre machine n'est contactée, aucune commande n'est
lancée. Vérifie : progression agrégée sur les couches, succès, erreurs d'Ollama classées (jamais leur texte brut),
coupure puis reprise, silence mesuré sur les lignes utiles, phase de vérification, inondation, annulation, un seul
téléchargement à la fois (même sous rafale), délai entre deux lancements, nom du modèle jamais pris dans la requête et
limité à la bibliothèque d'Ollama, place disque contrôlée sur la taille annoncée, lignes hostiles, réponses HTTP
hostiles (découpage, en-têtes énormes ou lents), /api/tags hostile, bornes d'essais, de passes et de durée, aucune
autre adresse, aucune écriture pendant la progression, /api/etat jamais bloqué, Ollama sur un autre nœud, passage en
ligne pendant le téléchargement, niveau d'accès et origine de la route, simulation.
"""
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True

from ydz import agents as AG             # noqa: E402
from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""))
    if not ok:
        echecs.append(ident)


def port_libre():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ------------------------------------------------------------------------------------------ faux Ollama
def lj(**d):
    return (json.dumps(d) + "\n").encode()


FAUX = {"scenarios": [], "requetes": [], "modeles": [{"name": "llama3.2:3b", "model": "llama3.2:3b"}], "fin": threading.Event(),
        "tags_brut": None, "avance": 0, "ouverts": 0, "max_ouverts": 0}
VERROU_FAUX = threading.Lock()
NORMAL = [lj(status="pulling manifest"),
          lj(status="pulling sha256:aaa", digest="sha256:aaa", total=1000, completed=0),
          lj(status="pulling sha256:aaa", digest="sha256:aaa", total=1000, completed=500),
          lj(status="pulling sha256:bbb", digest="sha256:bbb", total=3000, completed=1000),
          lj(status="pulling sha256:aaa", digest="sha256:aaa", total=1000, completed=1000),
          lj(status="pulling sha256:bbb", digest="sha256:bbb", total=3000, completed=3000),
          lj(status="verifying sha256 digest"), lj(status="writing manifest"), lj(status="success")]
HOSTILE = [b"pas du json\n", b"\n", b"[1,2]\n", b"42\n", b"null\n",
           lj(status=["liste"], digest="sha256:x1", total=100, completed=5),
           lj(status="pulling", digest="sha256:neg", total=-5, completed=3),
           b'{"digest":"sha256:geant","total":' + b"9" * 5000 + b',"completed":1}\n',
           b'{"digest":"sha256:inf","total":1e999,"completed":1e999}\n',
           lj(digest="sha256:tera", total=(1 << 40) + 1, completed=1),
           lj(digest="sha256:zero", total=0, completed=0),
           lj(digest="sha256:bool", total=True, completed=True),
           lj(digest="<script>alert(1)</script>", total=50, completed=50),
           lj(digest="sha256:" + "a" * 500, total=50, completed=50),
           lj(digest="sha256:trop", total=10, completed=10 ** 9),
           b"[" * 15000 + b"\n",                         # JSON très profond, mais sous la borne de ligne
           b"{" * 200000 + b"\n",                        # ligne énorme : jetée sans tout garder
           b"x" * 70000 + b"\n"] + [lj(digest="sha256:c%03d" % i, total=10, completed=10) for i in range(100)] + [
           lj(status="success")]
# Erreurs qu'Ollama peut renvoyer, avec des adresses dedans : le démon ne doit JAMAIS reprendre ce texte.
ERREURS = {"err_introuvable": ("pull model manifest: file does not exist <script>‮", True),
           "err_reseau": ('pull model manifest: Get "https://10.0.0.1:443/v2/x": dial tcp 10.0.0.1:443: connect: connection refused', False),
           "err_disque": ("write /root/.ollama/models/blobs/x: no space left on device", True),
           "err_autre": ("quelque chose d'imprévu sur 192.168.1.7", False)}


class FauxOllama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _repondre(self, code, d):
        corps = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self):
        FAUX["requetes"].append(("GET", self.path, None, self.headers.get("Host")))
        if self.path == "/api/tags":
            if FAUX["tags_brut"] is not None:
                self.wfile.write(FAUX["tags_brut"])
                return
            return self._repondre(200, {"models": FAUX["modeles"]})
        self._repondre(404, {"error": "not found"})

    def do_POST(self):
        with VERROU_FAUX:
            FAUX["ouverts"] += 1
            FAUX["max_ouverts"] = max(FAUX["max_ouverts"], FAUX["ouverts"])
        try:
            self._post()
        finally:
            with VERROU_FAUX:
                FAUX["ouverts"] -= 1

    def _post(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            corps = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
        except ValueError:
            corps = None
        FAUX["requetes"].append(("POST", self.path, corps, self.headers.get("Host")))
        scen = FAUX["scenarios"].pop(0) if FAUX["scenarios"] else "normal"
        if scen == "400":
            return self._repondre(400, {"error": "invalid model name <b> 10.1.2.3"})
        if scen == "500":
            return self._repondre(500, {"error": "boom"})
        if scen == "500_disque":
            return self._repondre(500, {"error": "write /x: no space left on device"})
        if scen == "500_introuvable":
            return self._repondre(500, {"error": "pull model manifest: file does not exist"})
        try:
            if scen == "chunked":
                self.wfile.write(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n")
                return
            if scen == "entetes_enormes":
                self.wfile.write(b"HTTP/1.0 200 OK\r\n" + b"X-Bourrage: " + b"a" * 20000 + b"\r\n\r\n" + NORMAL[-1])
                return
            if scen == "entetes_lents":                       # un octet d'en-tête de temps en temps, jamais fini
                for _ in range(60):
                    self.wfile.write(b"H")
                    self.wfile.flush()
                    if FAUX["fin"].wait(0.2):
                        return
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            lignes, pause = {"normal": (NORMAL, 0.01), "hostile": (HOSTILE, 0)}.get(scen, ([], 0))
            if scen == "coupe":
                self.wfile.write(NORMAL[0] + NORMAL[1] + NORMAL[2] + b'{"status":"pulling sha256:bbb","dig')
                return                                          # coupure en plein milieu d'une ligne
            if scen == "avance":                                # chaque passe avance un peu, puis coupe
                FAUX["avance"] += 1
                self.wfile.write(NORMAL[0] + lj(status="pulling sha256:aaa", digest="sha256:aaa", total=100000,
                                                completed=FAUX["avance"] * 10))
                return
            if scen in ERREURS:
                lignes = [NORMAL[0], NORMAL[2], lj(error=ERREURS[scen][0])]
            if scen == "geant":                                 # llama3.1:405b : ~229 Go annoncés
                lignes = [NORMAL[0], lj(status="pulling sha256:gg", digest="sha256:gg", total=229 * 10 ** 9, completed=10 ** 6),
                          lj(status="pulling sha256:gg", digest="sha256:gg", total=229 * 10 ** 9, completed=10 ** 9), NORMAL[-1]]
            if scen == "muet":
                self.wfile.write(NORMAL[0] + NORMAL[2])
                self.wfile.flush()
                FAUX["fin"].wait(20)
                return
            if scen == "goutte":                                # une ligne utile, puis un octet de temps en temps
                self.wfile.write(NORMAL[0] + NORMAL[2])
                self.wfile.flush()
                for _ in range(100):
                    if FAUX["fin"].wait(0.3):
                        return
                    self.wfile.write(b" ")
                    self.wfile.flush()
                return
            if scen == "repete":                                # la même ligne sans progrès, sans fin
                self.wfile.write(NORMAL[0] + NORMAL[2])
                for _ in range(200):
                    self.wfile.write(NORMAL[2])
                    self.wfile.flush()
                    if FAUX["fin"].wait(0.05):
                        return
                return
            if scen == "verif":                                 # Ollama se tait pendant la vérification
                self.wfile.write(b"".join(NORMAL[:6]) + NORMAL[6])
                self.wfile.flush()
                if FAUX["fin"].wait(2.5):
                    return
                self.wfile.write(NORMAL[7] + NORMAL[8])
                return
            if scen in ("inonde", "gros_flux"):                 # lignes valides à plein débit, jamais « success »
                bloc = b"".join(lj(status="pulling sha256:%02d" % (i % 60), digest="sha256:%02d" % (i % 60), total=1000,
                                   completed=i % 1000) for i in range(500))
                if scen == "gros_flux":
                    bloc = b"".join(lj(status="pulling x" + " " * 3000, digest="sha256:aa", total=1000, completed=1) for _ in range(30))
                for _ in range(2000):
                    if FAUX["fin"].is_set():
                        return
                    self.wfile.write(bloc)
                return
            if scen == "lent":
                for i in range(400):
                    self.wfile.write(lj(status="pulling sha256:aaa", digest="sha256:aaa", total=10000, completed=i))
                    self.wfile.flush()
                    if FAUX["fin"].wait(0.05):
                        return
                return
            for l in lignes:
                self.wfile.write(l)
                self.wfile.flush()
                if pause:
                    time.sleep(pause)
        except OSError:
            pass


PORT_OLLAMA = port_libre()
faux = ThreadingHTTPServer(("127.0.0.1", PORT_OLLAMA), FauxOllama)
faux.daemon_threads = True
threading.Thread(target=faux.serve_forever, daemon=True).start()
AG.OLLAMA_URL = "http://127.0.0.1:%d" % PORT_OLLAMA

# Toute connexion ouverte par le module des agents est notée (adresse de destination).
CONNEXIONS = []
_VraieSocket = socket.socket


class SocketEspion(_VraieSocket):
    def connect(self, adresse):
        CONNEXIONS.append(adresse)
        return _VraieSocket.connect(self, adresse)


class _SocketMod:
    """Le module socket vu par agents.py : identique, sauf la classe socket espionnée."""
    def __getattr__(self, nom):
        return getattr(socket, nom)
    socket = SocketEspion


AG.socket = _SocketMod()

# Bornes resserrées pour que l'essai dure quelques secondes (les valeurs réelles sont vérifiées à part).
VRAIES = dict(essais=AG.PULL_ESSAIS_MAX, passes=AG.PULL_PASSES_MAX, duree=AG.PULL_DUREE_MAX, muet=AG.PULL_MUET,
              verif=AG.PULL_MUET_VERIF, entetes=AG.PULL_ENTETES_DELAI, attentes=AG.PULL_ATTENTES, couches=AG.PULL_COUCHES_MAX,
              ligne=AG.PULL_LIGNE_MAX, octets=AG.PULL_OCTETS_PASSE, lignes=AG.PULL_LIGNES_PASSE, relance=AG.PULL_RELANCE_MIN)
AG.PULL_MUET = 1.5
AG.PULL_MUET_VERIF = 6
AG.PULL_ENTETES_DELAI = 1.5
AG.PULL_LECTURE = 0.2
AG.PULL_ATTENTES = (0.05, 0.1, 0.2)
AG.PULL_RELANCE_MIN = 0

# ------------------------------------------------------------------------------------------ le démon
ETAT = "/var/lib/ydz/etat.json"


class Compteur(SimSystem):
    ecritures = []

    def write(self, path, data, mode=None):
        Compteur.ecritures.append(path)
        return SimSystem.write(self, path, data, mode)

    def append(self, path, data, mode=None):
        Compteur.ecritures.append(path)
        return SimSystem.append(self, path, data, mode)


s = Compteur("forge", SRC)
node = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), SRC)
node.local.open = False
PORT = port_libre()
srv = serve(node, PORT, os.path.join(SRC, "ui"), host="127.0.0.1", tries=1)
assert srv, "port %d indisponible" % PORT
B = "http://127.0.0.1:%d" % PORT
ag = node.hub.agents
md = ag.modele
md.reel = True                                   # le vrai chemin réseau, vers le faux Ollama
ag._ollama_cache = (True, 1e18)                  # l'app Ollama est « installée » quelque part…
APPS_AVEC = dict(node.apps._installed(), ollama={"reglages": {}, "donnees": "/var/lib/ydz/donnees/ollama", "installe_le": 0})
APPS_SANS = dict(node.apps._installed())
node.state.set("apps", APPS_AVEC)                # … et sur le hub lui-même
SANS_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http(methode, chemin, corps=None, entetes=None, delai=15):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(B + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with SANS_PROXY.open(req, timeout=delai) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
node.hub.auth.set_pin("482915")
jeton = http("POST", "/api/auth/connexion", {"pin": "482915"})[1].get("jeton")
TEL = {"Authorization": "Bearer %s" % jeton}

POSES = []
_vrai_poser = md._poser


def poser_espion(evenement=False, **kw):
    POSES.append(dict(kw))
    return _vrai_poser(evenement, **kw)


md._poser = poser_espion


def attendre_fin(delai=20):
    fin = time.time() + delai
    while time.time() < fin:
        if md.status()["etat"] != "en_cours" and not (md.fil and md.fil.is_alive()):
            return md.status()
        time.sleep(0.02)
    return md.status()


def lancer(scenarios):
    FAUX["scenarios"][:] = list(scenarios)
    del FAUX["requetes"][:]
    del POSES[:]
    md.lancer()
    return attendre_fin()


def posts():
    return [r for r in FAUX["requetes"] if r[0] == "POST"]


def relacher():
    """Libère les gestionnaires du faux serveur qui attendent encore."""
    FAUX["fin"].set()
    time.sleep(0.3)
    FAUX["fin"].clear()


try:
    # ---------------------------------------------------------------------------------------- 1. bornes réelles
    verifier("B0", VRAIES["essais"] == 30 and VRAIES["passes"] == 300 and VRAIES["duree"] == 3 * 3600 and VRAIES["muet"] == 60
             and VRAIES["verif"] == 15 * 60 and VRAIES["entetes"] == 30 and VRAIES["couches"] <= 64 and VRAIES["ligne"] <= 64 * 1024
             and VRAIES["octets"] == 64 * 1024 * 1024 and VRAIES["lignes"] == 500000 and VRAIES["relance"] == 3
             and VRAIES["attentes"][-1] <= 60,
             "bornes livrées : 30 essais sans progrès, 300 passes, 3 h, silences 60 s / 15 min / 30 s, 64 Mio et 500 000 lignes par passe, 3 s entre deux lancements",
             VRAIES)

    # ---------------------------------------------------------------------------------------- 2. noms de modèles
    canon = AG.nom_modele_canonique
    verifier("N1", canon("llama3.2") == "llama3.2:latest" and canon("llama3.2:3b") == "llama3.2:3b"
             and canon("Registry.Ollama.ai/library/Llama3.2:3B") == "llama3.2:3b" and canon("hf.co/a/b") == "hf.co/a/b:latest"
             and canon("hote:5000/m") == "hote:5000/m:latest" and canon(None) == "" and canon(["x"]) == "",
             "comparaison des noms : sans étiquette = « :latest », registre par défaut retiré, minuscules")
    bons = ["llama3.2:3b", "llama3.2", "qwen2.5:0.5b", "monespace/mon-modele:v1.2", "phi3:3.8b-mini-4k-instruct-q4_K_M"]
    verifier("N2", all(AG.modele_bibliotheque(n) for n in bons), "les noms de la bibliothèque d'Ollama sont acceptés par le bouton", bons)

    # ---------------------------------------------------------------------------------------- 3. succès, agrégation
    t = lancer(["normal"])
    verifier("S1", t["etat"] == "termine" and t["pct"] == 100 and t["message"] == "Modèle prêt." and t["passes"] == 1 and t["essais"] == 0,
             "téléchargement normal : terminé, 100 %, « Modèle prêt. »", t)
    agreg = [(p.get("octets"), p.get("total"), p.get("pct")) for p in POSES if "total" in p]
    verifier("S2", (1500, 4000, 37) in agreg and (4000, 4000, 99) in agreg and all(x[2] <= 99 for x in agreg),
             "progression agrégée sur les couches (somme des reçus / somme des tailles), 99 % au plus avant la fin", agreg)
    p = posts()
    verifier("S3", len(p) == 1 and p[0][1] == "/api/pull" and p[0][2] == {"model": "llama3.2:3b", "stream": True},
             "requête envoyée : POST /api/pull {model: modèle des réglages, stream: true}", p)
    verifier("S4", md.present("llama3.2:3b") is True and ag.cerveau_status()["modele_present"] is True,
             "à la fin, le modèle est « présent » sans attendre Ollama")
    j = node.hub.activite.liste(5)
    verifier("S5", any("téléchargé" in (e.get("texte") or "") and e.get("ok") for e in j),
             "le résultat final est noté au journal d'activité")
    verifier("S6", any(x.get("message") == "Vérification du fichier…" for x in POSES), "la phase de vérification est annoncée")

    # ---------------------------------------------------------------------------------------- 4. erreurs d'Ollama
    for scen, (brut, definitive) in ERREURS.items():
        t = lancer([scen, "normal"])
        msg = t["message"] if t["etat"] == "erreur" else " ".join(x.get("message", "") for x in POSES)
        fuite = any(x in msg for x in ("10.0.0.1", "192.168", "manifest", "<script>", "‮", "/root", "dial tcp"))
        attendu = (t["etat"] == "erreur" and len(posts()) == 1) if definitive else (t["etat"] == "termine" and len(posts()) == 2)
        verifier("E-" + scen[4:7], attendu and not fuite,
                 "erreur « %s » : %s, message fixe (aucun texte d'Ollama, aucune adresse)" % (scen[4:], "arrêt net" if definitive else "relance"),
                 msg[:110])
    t = lancer(["400"])
    verifier("E1", t["etat"] == "erreur" and "10.1.2.3" not in t["message"] and "<" not in t["message"] and len(posts()) == 1,
             "réponse HTTP 400 : erreur définitive, texte d'Ollama non repris", t["message"])
    t = lancer(["500", "normal"])
    verifier("E2", t["etat"] == "termine" and len(posts()) == 2, "réponse HTTP 500 sans cause reconnue : on relance")
    t = lancer(["500_disque", "normal"])
    t2 = lancer(["500_introuvable", "normal"])
    verifier("E3", t["etat"] == "erreur" and "disque" in t["message"].lower() and t2["etat"] == "erreur" and "introuvable" in t2["message"]
             and len(posts()) == 1,
             "réponse 5xx « disque plein » ou « introuvable » : erreur définitive, pas 30 relances (A47-05)", (t["message"][:40], t2["message"][:40]))

    # ---------------------------------------------------------------------------------------- 5. coupure, silence
    t = lancer(["coupe", "normal"])
    reprises = [x for x in POSES if x.get("reprise") is True]
    verifier("R1", t["etat"] == "termine" and t["passes"] == 2 and reprises and "Nouvel essai" in reprises[0]["message"],
             "coupure en plein flux : « nouvel essai », puis reprise jusqu'au bout", reprises[:1])
    verifier("R2", t["reprise"] is False, "une fois reparti, la mention de coupure disparaît")
    debut = time.time()
    t = lancer(["muet", "normal"])
    duree = time.time() - debut
    relacher()
    verifier("R3", t["etat"] == "termine" and t["passes"] == 2 and 1.4 < duree < 8,
             "flux muet plus de %.1f s : refermé et relancé" % AG.PULL_MUET, round(duree, 2))
    debut = time.time()
    t = lancer(["goutte", "normal"])
    duree = time.time() - debut
    relacher()
    verifier("R4", t["etat"] == "termine" and t["passes"] == 2 and duree < 6,
             "goutte-à-goutte (un octet toutes les 0,3 s, aucune ligne) : le silence compte quand même (A47-03)", round(duree, 2))
    debut = time.time()
    t = lancer(["repete", "normal"])
    duree = time.time() - debut
    relacher()
    verifier("R5", t["etat"] == "termine" and t["passes"] == 2 and duree < 6,
             "la même ligne répétée sans progrès ne compte pas comme un signe de vie", round(duree, 2))
    debut = time.time()
    t = lancer(["entetes_lents", "normal"])
    duree = time.time() - debut
    relacher()
    verifier("R6", t["etat"] == "termine" and t["passes"] == 2 and duree < 6,
             "en-têtes qui n'arrivent pas : délai propre (%.1f s ici, 30 s livrés), puis relance" % AG.PULL_ENTETES_DELAI, round(duree, 2))
    t = lancer(["verif"])
    verifier("R7", t["etat"] == "termine" and t["passes"] == 1,
             "pendant « verifying sha256 digest », Ollama peut se taire plus longtemps sans être coupé (A47-10)", t["passes"])

    # ---------------------------------------------------------------------------------------- 6. inondation, réponses HTTP hostiles
    AG.PULL_LIGNES_PASSE = 5000
    t = lancer(["inonde", "normal"])
    relacher()
    verifier("I1", t["etat"] == "erreur" and "trop de lignes" in t["message"] and len(posts()) == 1,
             "inondation de lignes valides sans « success » : arrêt net au plafond de lignes", t["message"])
    AG.PULL_LIGNES_PASSE = VRAIES["lignes"]
    AG.PULL_OCTETS_PASSE = 200 * 1024
    t = lancer(["gros_flux", "normal"])
    relacher()
    verifier("I2", t["etat"] == "erreur" and "trop de données" in t["message"] and len(posts()) == 1,
             "flux trop gros : arrêt net au plafond d'octets", t["message"])
    AG.PULL_OCTETS_PASSE = VRAIES["octets"]
    t = lancer(["chunked", "normal"])
    verifier("I3", t["etat"] == "erreur" and "découpage" in t["message"] and len(posts()) == 1,
             "réponse découpée (« chunked ») : refusée net", t["message"])
    t = lancer(["entetes_enormes", "normal"])
    verifier("I4", t["etat"] == "erreur" and "inattendue" in t["message"] and len(posts()) == 1,
             "en-têtes de plus de 16 Ko : refusés net", t["message"])

    # ---------------------------------------------------------------------------------------- 7. bornes d'essais
    AG.PULL_ESSAIS_MAX = 3
    t = lancer(["coupe"] * 8)
    verifier("L1", t["etat"] == "erreur" and len(posts()) == 4 and "3 essais de suite sans progrès" in t["message"]
             and "Dernière cause" in t["message"],
             "essais comptés DE SUITE sans progrès (ici 3, après une passe qui avançait), avec la dernière cause", (len(posts()), t["message"]))
    AG.PULL_PASSES_MAX = 6
    FAUX["avance"] = 0
    t = lancer(["avance"] * 10)
    verifier("L2", t["etat"] == "erreur" and len(posts()) == 6 and "6 reprises" in t["message"] and t["essais"] == 0,
             "chaque passe avance : le compteur d'essais reste à zéro, mais le nombre total de passes est borné", (len(posts()), t["message"][:60]))
    AG.PULL_PASSES_MAX = VRAIES["passes"]
    AG.PULL_ESSAIS_MAX = 4
    attentes = []
    md.attendre = lambda sec: (attentes.append(sec), md.arret.wait(0))[1]
    AG.PULL_ATTENTES = (2, 5, 10, 20)
    url = AG.OLLAMA_URL
    AG.OLLAMA_URL = "http://127.0.0.1:%d" % port_libre()          # rien n'écoute : connexion refusée
    t = lancer([])
    AG.OLLAMA_URL = url
    verifier("L3", t["etat"] == "erreur" and attentes == [2, 5, 10] and "Ollama ne répond pas sur la tour" in t["message"]
             and "Internet" not in t["message"],
             "Ollama injoignable : attente croissante, puis la VRAIE dernière cause (pas « vérifie Internet »)", (attentes, t["message"][:90]))
    AG.PULL_ESSAIS_MAX = VRAIES["essais"]
    AG.PULL_ATTENTES = (0.05, 0.1, 0.2)
    md.attendre = md.arret.wait
    horloge = [1000.0]

    def horloge_rapide():
        horloge[0] += 1800.0                                       # chaque lecture d'horloge : 30 min de plus
        return horloge[0]

    md.horloge = horloge_rapide
    t = lancer(["lent"] * 3)
    md.horloge = time.monotonic
    relacher()
    verifier("L4", t["etat"] == "erreur" and "3 h" in t["message"] and len(posts()) <= 3 and "en général" in t["message"],
             "durée totale bornée (horloge injectée) : arrêt avec un message clair", t["message"])

    # ---------------------------------------------------------------------------------------- 8. lignes hostiles
    t = lancer(["hostile"])
    verifier("H1", t["etat"] == "termine", "lignes malformées, énormes, profondes, nombres absurdes : ignorées, le flux finit", t["etat"])
    verifier("H2", len(md.couches) == AG.PULL_COUCHES_MAX and all(0 <= c[0] <= c[1] <= AG.PULL_OCTETS_MAX for c in md.couches.values())
             and all(AG.RE_DIGEST.fullmatch(k) for k in md.couches),
             "couches suivies bornées (%d), tailles cohérentes, identifiants vérifiés" % AG.PULL_COUCHES_MAX, len(md.couches))
    verifier("H3", "sha256:neg" not in md.couches and "sha256:geant" not in md.couches and "sha256:inf" not in md.couches
             and "sha256:zero" not in md.couches and "sha256:bool" not in md.couches and "sha256:tera" not in md.couches
             and md.couches.get("sha256:trop") == [10, 10],
             "négatif, géant, infini, zéro, booléen, plus d'1 Tio : ignorés ; reçu > taille : ramené à la taille")
    st = ag.snapshot()["cerveau"]["telechargement"]
    verifier("H4", json.dumps(st) and isinstance(st["pct"], int) and 0 <= st["pct"] <= 100 and isinstance(st["octets"], int),
             "l'état reste sérialisable et borné", st)

    # ---------------------------------------------------------------------------------------- 9. place disque
    s.vfs["/var/lib/ydz/donnees"] = (100 * 10 ** 9, 4 * 10 ** 9)                     # 4 Go libres
    t = lancer(["geant", "normal"])
    verifier("D1", t["etat"] == "erreur" and "trop petit" in t["message"] and "229" in t["message"] and len(posts()) == 1
             and t["total"] == 229 * 10 ** 9,
             "Ollama annonce 229 Go avec 4 Go libres : refus net, aucune relance, taille annoncée gardée pour l'écran (A47-02)", t["message"][:90])
    s.vfs["/var/lib/ydz/donnees"] = (100 * 10 ** 9, 1 * 10 ** 9)
    del FAUX["requetes"][:]
    code, rep = http("POST", "/api/agents/modele", {"action": "telecharger"}, TEL)
    verifier("D2", code == 507 and rep.get("code") == "disque_plein" and "Stockage" in rep.get("erreur", "") and not posts(),
             "moins de 3 Go libres au départ : refus clair, rien n'est demandé à Ollama", rep.get("erreur"))
    del s.vfs["/var/lib/ydz/donnees"]

    # ---------------------------------------------------------------------------------------- 10. annulation, 409, 429
    FAUX["scenarios"][:] = ["lent"]
    del FAUX["requetes"][:]
    md.lancer()
    time.sleep(0.5)
    try:
        md.lancer()
        double = None
    except ApiError as ex:
        double = ex.status
    c409, r409 = http("POST", "/api/agents/modele", {"action": "telecharger"}, TEL)
    verifier("C1", double == 409 and c409 == 409 and len(posts()) == 1,
             "un seul téléchargement à la fois : 409 (direct et par la route)", (double, c409))
    avancee = md.status()["octets"]
    t0 = time.time()
    code, rep = http("POST", "/api/agents/modele", {"action": "annuler"}, TEL)
    t = attendre_fin(5)
    verifier("C2", code == 200 and rep["telechargement"]["etat"] == "annule" and t["etat"] == "annule"
             and time.time() - t0 < 2 and not md.fil.is_alive() and md.sock is None and avancee > 0,
             "annuler : état « annule » tout de suite, fil terminé, connexion refermée", (code, t["etat"], round(time.time() - t0, 2)))
    relacher()
    code, rep = http("POST", "/api/agents/modele", {"action": "annuler"}, TEL)
    verifier("C3", code == 200 and rep["telechargement"]["etat"] == "annule", "annuler sans téléchargement en cours : sans effet")
    AG.PULL_RELANCE_MIN = 3
    nb_journal = len(node.hub.activite.liste(500))
    FAUX["scenarios"][:] = ["normal"]
    c429, r429 = http("POST", "/api/agents/modele", {"action": "telecharger"}, TEL)
    verifier("C4", c429 == 429 and r429.get("code") == "trop_vite" and md.status()["etat"] == "annule"
             and len(node.hub.activite.liste(500)) == nb_journal,
             "relancer moins de 3 s après le lancement précédent : 429, rien ne démarre, rien au journal (A47-07)", (c429, r429.get("erreur")))
    time.sleep(3.1)
    code, rep = http("POST", "/api/agents/modele", {"action": "telecharger"}, TEL)
    t = attendre_fin()
    verifier("C5", code == 200 and t["etat"] == "termine", "après 3 s, « Réessayer » relance et termine", (code, t["etat"]))
    AG.PULL_RELANCE_MIN = 0

    # ---------------------------------------------------------------------------------------- 11. rafale simultanée
    FAUX["scenarios"][:] = ["lent"]
    del FAUX["requetes"][:]
    FAUX["max_ouverts"] = 0
    codes = []
    barriere = threading.Barrier(30)

    def tirer(h):
        barriere.wait()
        codes.append(http("POST", "/api/agents/modele", {"action": "telecharger"}, h)[0])

    fils = [threading.Thread(target=tirer, args=((TEL, ECRAN)[i % 2],)) for i in range(30)]
    [f.start() for f in fils]
    [f.join() for f in fils]
    time.sleep(0.3)
    vivants = [x for x in threading.enumerate() if x.name == "ydz-modele"]
    verifier("C6", codes.count(200) == 1 and codes.count(409) == 29 and len(vivants) == 1 and len(posts()) == 1 and FAUX["max_ouverts"] == 1,
             "30 « telecharger » au même instant (téléphone et écran) : un seul accepté, un seul fil, un seul /api/pull",
             {c: codes.count(c) for c in set(codes)})
    md.annuler()
    md.fil.join(3)
    relacher()

    # ---------------------------------------------------------------------------------------- 12. le client ne choisit rien
    ag.regler_cerveau({"modele": "qwen2.5:0.5b"})
    FAUX["scenarios"][:] = ["normal"]
    del FAUX["requetes"][:]
    code, rep = http("POST", "/api/agents/modele", {"action": "telecharger", "modele": "evil/x:1", "model": "../../etc",
                                                     "url": "http://192.0.2.1:80", "hote": "10.0.0.1"}, TEL)
    attendre_fin()
    p = posts()
    verifier("M1", code == 200 and len(p) == 1 and p[0][2] == {"model": "qwen2.5:0.5b", "stream": True},
             "le corps de la requête n'est jamais lu pour le nom : seul le modèle des réglages part vers Ollama", p)
    for corps in ({}, {"action": ["telecharger"]}, {"action": None}, {"action": "TELECHARGER"}, {"action": "supprimer"}):
        c, _ = http("POST", "/api/agents/modele", corps, TEL)
        if c != 400:
            break
    verifier("M2", c == 400, "action inconnue ou mal typée : 400", (corps, c))
    AUDIT = ["evil.example/x/y:tag", "192.168.1.1:8443/a/b:c", "10.0.0.1:22/a/b", "http://169.254.169.254/a/b",
             "https://evil.example:444/a/b:c", "hf.co/quelquun/modele-piege:Q4", "localhost:2375/a/b",
             "host.docker.internal:8787/a/b", "registry.ollama.ai/library/llama3.1:405b"]
    resultats = {}
    for nom in AUDIT:
        node.state.set("agents_cerveau", dict(ag.cerveau_reglages(), modele=nom))   # même si le réglage l'avait laissé passer
        del FAUX["requetes"][:]
        code, rep = http("POST", "/api/agents/modele", {"action": "telecharger"}, TEL)
        resultats[nom] = (code, rep.get("code"), len(posts()), ag.cerveau_status()["modele_bibliotheque"])
    verifier("M3", all(r == (400, "modele", 0, False) for r in resultats.values())
             and "bibliothèque d'Ollama" in rep.get("erreur", ""),
             "les neuf noms de l'audit (hôte, IP, schéma, trois segments…) : 400, rien n'est demandé à Ollama, pas de bouton (A47-01)",
             [n for n, r in resultats.items() if r != (400, "modele", 0, False)] or rep.get("erreur", "")[:70])
    node.state.set("agents_cerveau", dict(ag.cerveau_reglages(), modele="../../x;rm -rf /"))
    try:
        md.lancer()
        m4 = None
    except ApiError as ex:
        m4 = ex.code
    verifier("M4", m4 == "modele", "un nom abîmé dans l'état est refusé (revérifié avant l'envoi)", m4)
    ag.regler_cerveau({"modele": "llama3.2:3b"})

    # ---------------------------------------------------------------------------------------- 13. adresse unique
    autres = [a for a in CONNEXIONS if a != ("127.0.0.1", PORT_OLLAMA)]
    verifier("U1", CONNEXIONS and all(a[0] == "127.0.0.1" for a in CONNEXIONS),
             "le démon n'ouvre de connexion que vers 127.0.0.1 (OLLAMA_URL ; plus le port fermé de L3, volontaire)", set(autres))
    url = AG.OLLAMA_URL
    for mauvaise in ("http://192.168.1.5:11434", "http://exemple.com:11434", "https://127.0.0.1:11434",
                     "http://127.0.0.1", "http://[::1]:11434", "http://127.0.0.1:99999", "http://user@127.0.0.1.nip.io:1"):
        AG.OLLAMA_URL = mauvaise
        del CONNEXIONS[:]
        t = lancer([])
        if t["etat"] != "erreur" or CONNEXIONS:
            break
    AG.OLLAMA_URL = url
    verifier("U2", t["etat"] == "erreur" and not CONNEXIONS and "invalide" in t["message"],
             "une adresse d'Ollama qui n'est pas une IPv4 de bouclage en http : refus, aucune connexion", (mauvaise, t["message"]))

    # ---------------------------------------------------------------------------------------- 14. aucune écriture
    del Compteur.ecritures[:]
    t = lancer(["coupe", "normal"])
    ecrites = list(Compteur.ecritures)
    verifier("W1", t["etat"] == "termine" and ETAT not in ecrites and len(ecrites) <= 1,
             "aucune écriture d'état pendant le téléchargement (au plus la ligne finale du journal)", ecrites)

    # ---------------------------------------------------------------------------------------- 15. /api/etat, /api/tags
    trou = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    trou.bind(("127.0.0.1", 0))
    trou.listen(8)                                    # accepte la connexion… et ne répond jamais
    AG.OLLAMA_URL = "http://127.0.0.1:%d" % trou.getsockname()[1]
    md.tags = (None, 0.0)
    t0 = time.time()
    code, e = http("GET", "/api/etat", entetes=TEL)
    d1 = time.time() - t0
    t0 = time.time()
    code2, a = http("GET", "/api/agents", entetes=TEL)
    d2 = time.time() - t0
    verifier("T1", code == 200 and code2 == 200 and d1 < 1.0 and d2 < 1.0
             and e["agents"]["cerveau"]["modele_present"] is None and a["cerveau"]["modele_present"] is None,
             "Ollama qui ne répond pas : /api/etat et /api/agents répondent tout de suite (modèle « inconnu »)",
             (round(d1, 2), round(d2, 2)))
    time.sleep(AG.TAGS_DELAI + 1.5)
    fils = [x.name for x in threading.enumerate() if x.name.startswith("ydz-modele")]
    verifier("T2", not fils and md.tags_en_cours is False, "la lecture de la liste des modèles s'arrête d'elle-même (délai borné)", fils)
    trou.close()
    AG.OLLAMA_URL = url

    def lire_tags(brut=None, modeles=None, nom="llama3.2:3b"):
        FAUX["tags_brut"] = brut
        if modeles is not None:
            FAUX["modeles"] = modeles
        md.tags = (None, 0.0)
        md.present(nom)
        fin = time.time() + 4
        while md.tags_en_cours and time.time() < fin:
            time.sleep(0.02)
        FAUX["tags_brut"] = None
        return md.present(nom)

    verifier("T3", lire_tags(modeles=[{"name": "llama3.2:3b"}]) is True, "liste lue chez Ollama : modèle présent")
    verifier("T4", lire_tags(modeles=[{"name": "Llama3.2"}], nom="llama3.2") is True
             and md.present("llama3.2:3b") is False,
             "« llama3.2 » (sans étiquette) vaut « llama3.2:latest », pas « llama3.2:3b »")
    h200 = b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n"
    hostiles = {"500": b"HTTP/1.0 500 Oops\r\n\r\n{\"models\":[{\"name\":\"llama3.2:3b\"}]}",
                "chunked": b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n{\"models\":[{\"name\":\"llama3.2:3b\"}]}",
                "pas json": h200 + b"<html>",
                "profond": h200 + b"[" * 50000,
                "models pas liste": h200 + b'{"models":{"name":"llama3.2:3b"}}',
                "noms pas chaînes": h200 + b'{"models":[{"name":["llama3.2:3b"]},{"name":42},"llama3.2:3b",null]}',
                "nom énorme": h200 + json.dumps({"models": [{"name": "llama3.2:3b" + "x" * 300}]}).encode(),
                "trop gros": h200 + b'{"models":[' + b'{"name":"a"},' * 40000 + b'{"name":"llama3.2:3b"}]}',
                "sans fin d'en-têtes": b"HTTP/1.0 200 OK\r\n" + b"X: y\r\n" * 10}
    vus = {k: lire_tags(v, modeles=[]) for k, v in hostiles.items()}
    nb = len(FAUX["modeles"])
    FAUX["modeles"] = [{"name": "m%d" % i} for i in range(2000)] + [{"name": "llama3.2:3b"}]
    beaucoup = lire_tags()
    FAUX["modeles"] = [{"name": "llama3.2:3b"}]
    verifier("T5", all(v is None or v is False for v in vus.values()) and beaucoup is False and len(md.tags[0]) <= AG.TAGS_NOMS_MAX
             and not md.tags_en_cours,
             "/api/tags hostile (erreur, découpé, pas JSON, profond, mauvais types, énorme, sans fin) : jamais « présent » à tort, liste bornée",
             vus)
    lire_tags()

    # ---------------------------------------------------------------------------------------- 16. mode en ligne, autre nœud
    FAUX["scenarios"][:] = ["lent"]
    md.lancer()
    time.sleep(0.4)
    r = ag.regler_cerveau({"mode": "online"})
    md.fil.join(3)
    relacher()
    verifier("O1", r["telechargement"]["etat"] == "annule" and "en ligne" in r["telechargement"]["message"] and not md.fil.is_alive()
             and r["modele_present"] is None,
             "le cerveau passe en ligne pendant un téléchargement : il est arrêté tout de suite (A47-06)", r["telechargement"]["message"])
    try:
        md.lancer()
        o2 = None
    except ApiError as ex:
        o2 = ex.status
    ag.regler_cerveau({"mode": "local"})
    node.state.set("apps", APPS_SANS)                 # Ollama n'est plus sur le hub…
    ag._ollama_cache = (True, 1e18)                   # … mais un autre nœud l'a
    try:
        md.lancer()
        o3 = None
    except ApiError as ex:
        o3 = (ex.code, ex.message)
    st = ag.cerveau_status()
    verifier("O2", o2 == 409 and o3 and o3[0] == "ollama_ailleurs" and "autre nœud" in o3[1] and st["ollama_hub"] is False
             and st["modele_present"] is None,
             "Ollama sur un autre nœud que le hub : pas de téléchargement, message honnête, présence « inconnue » (A47-04)", o3)
    ag._ollama_cache = (False, 1e18)
    try:
        md.lancer()
        o4 = None
    except ApiError as ex:
        o4 = ex.code
    verifier("O3", o4 == "ollama_absent", "Ollama installée nulle part : refus clair", o4)
    node.state.set("apps", APPS_AVEC)
    ag._ollama_cache = (True, 1e18)

    # ---------------------------------------------------------------------------------------- 17. accès à la route
    c1, _ = http("POST", "/api/agents/modele", {"action": "telecharger"})
    c2, _ = http("POST", "/api/agents/modele", {"action": "telecharger"}, {"Authorization": "Bearer faux"})
    c3, _ = http("POST", "/api/agents/modele", {"action": "annuler"}, {"X-YDZ-Local": "faux"})
    c4, r4 = http("POST", "/api/agents/modele", {"action": "telecharger"}, dict(TEL, Origin="http://evil.example"))
    c5, _ = http("POST", "/api/agents/modele", {"action": "telecharger"}, dict(ECRAN, Origin="null"))
    verifier("A1", c1 in (401, 403) and c2 in (401, 403) and c3 in (401, 403) and c4 == 403 and r4.get("code") == "origine"
             and c5 == 403 and md.status()["etat"] != "en_cours",
             "sans session, jeton faux, ou session valable mais Origin étrangère / null : refusé, rien ne démarre", (c1, c2, c3, c4, c5))
    FAUX["scenarios"][:] = ["normal"]
    code, _ = http("POST", "/api/agents/modele", {"action": "telecharger"}, ECRAN)
    t = attendre_fin()
    verifier("A2", code == 200 and t["etat"] == "termine", "l'écran de la tour peut lancer le téléchargement", code)

    # ---------------------------------------------------------------------------------------- 18. message « modèle absent »
    class SysAbsent:
        def http(self, *a, **k):
            return 404, {"error": "model not found"}

    cer = AG.Cerveau(ag)
    cer.sys = SysAbsent()
    try:
        cer._ollama([], {"modele": "llama3.2:3b"})
        msg = ""
    except ApiError as ex:
        msg = ex.message
    verifier("X1", "Télécharger le modèle" in msg and "sudo docker exec ydz-ollama-ollama-1 ollama pull llama3.2:3b" in msg,
             "modèle absent : renvoie vers le bouton, garde la commande du terminal", msg)

    # ---------------------------------------------------------------------------------------- 19. simulation
    s2 = SimSystem("forge", SRC)
    node2 = Node(s2, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), SRC)
    ag2 = node2.hub.agents
    node2.state.set("apps", dict(node2.apps._installed(), ollama={"reglages": {}, "donnees": "/var/lib/ydz/donnees/ollama"}))
    ag2._ollama_cache = (True, 1e18)
    m2 = ag2.modele
    vrai_pas = AG.SIM_PAS
    AG.SIM_PAS = 0.01
    del CONNEXIONS[:]
    avant = ag2.cerveau_status()["modele_present"]
    m2.lancer()
    vus = []
    for _ in range(300):
        vus.append(m2.status()["pct"])
        if m2.status()["etat"] != "en_cours":
            break
        time.sleep(0.005)
    m2.fil.join(2)
    st2 = m2.status()
    verifier("Z1", m2.reel is False and avant is False and st2["etat"] == "termine" and st2["passes"] == 2
             and ag2.cerveau_status()["modele_present"] is True and not CONNEXIONS and vus == sorted(vus),
             "simulation : progression déterministe (avec une coupure simulée), aucun réseau, modèle présent à la fin", st2)
    AG.SIM_PAS = 0.2
    AG.PULL_RELANCE_MIN = 0
    m2.sim_presents.clear()
    m2.lancer()
    time.sleep(0.3)
    m2.annuler()
    m2.fil.join(2)
    verifier("Z2", m2.status()["etat"] == "annule" and not m2.fil.is_alive(), "simulation : annulation")
    AG.SIM_PAS = vrai_pas

    # ---------------------------------------------------------------------------------------- 20. arrêt du démon
    FAUX["scenarios"][:] = ["lent"]
    md.lancer()
    time.sleep(0.3)
    node.hub.arreter()
    md.fil.join(3)
    verifier("F1", not md.fil.is_alive() and md.sock is None, "arrêt du démon : le fil et sa connexion se referment")
    relacher()
    fils = [x.name for x in threading.enumerate() if x.name.startswith("ydz-modele")]
    verifier("F2", not fils, "aucun fil de téléchargement ne reste derrière", fils)
finally:
    FAUX["fin"].set()
    srv.shutdown()
    faux.shutdown()

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

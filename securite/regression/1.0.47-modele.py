#!/usr/bin/env python3
"""Régression 1.0.47 — téléchargement du modèle local des agents (ydz/agents.py : ModeleLocal, route /api/agents/modele).

    python3 securite/regression/1.0.47-modele.py [dossier src]        (par défaut : src/ du dépôt)

Le VRAI démon (Node + serveur HTTP) tourne dans ce processus, en simulation, sur un port libre de 127.0.0.1, avec la
confiance locale FERMÉE (il faut un jeton). Ollama est remplacé par un FAUX serveur local (http.server sur un autre port
libre de 127.0.0.1) ; OLLAMA_URL est redirigée vers lui. Aucune autre machine n'est contactée, aucune commande n'est
lancée. Vérifie : progression agrégée sur les couches, succès, erreurs d'Ollama (définitives ou passagères), coupure
puis reprise, flux muet, annulation, un seul téléchargement à la fois, nom du modèle jamais pris dans la requête,
lignes hostiles, bornes d'essais et de durée, aucune autre adresse, aucune écriture pendant la progression, /api/etat
jamais bloqué par Ollama, niveau d'accès de la route, simulation.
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


FAUX = {"scenarios": [], "requetes": [], "modeles": [{"name": "llama3.2:3b", "model": "llama3.2:3b"}], "fin": threading.Event()}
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
            return self._repondre(200, {"models": FAUX["modeles"]})
        self._repondre(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            corps = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
        except ValueError:
            corps = None
        FAUX["requetes"].append(("POST", self.path, corps, self.headers.get("Host")))
        scen = FAUX["scenarios"].pop(0) if FAUX["scenarios"] else "normal"
        if scen in ("400", "500"):
            return self._repondre(int(scen), {"error": "invalid model name <b>" if scen == "400" else "boom"})
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        lignes, pause = {"normal": (NORMAL, 0.01), "hostile": (HOSTILE, 0)}.get(scen, ([], 0))
        try:
            if scen == "coupe":
                self.wfile.write(NORMAL[0] + NORMAL[1] + NORMAL[2] + b'{"status":"pulling sha256:bbb","dig')
                return                                          # coupure en plein milieu d'une ligne
            if scen == "erreur_def":
                lignes = [NORMAL[0], lj(error="pull model manifest: file does not exist <script>‮")]
            if scen == "erreur_trans":
                lignes = [NORMAL[0], NORMAL[2], lj(error="dial tcp: lookup registry.ollama.ai: connection reset by peer")]
            if scen == "disque":
                lignes = [NORMAL[0], lj(error="write /root/.ollama/models/blobs/x: no space left on device")]
            if scen == "muet":
                self.wfile.write(NORMAL[0] + NORMAL[2])
                self.wfile.flush()
                FAUX["fin"].wait(20)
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
            FAUX["fermees"] = FAUX.get("fermees", 0) + 1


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
VRAIES = dict(essais=AG.PULL_ESSAIS_MAX, duree=AG.PULL_DUREE_MAX, muet=AG.PULL_MUET, attentes=AG.PULL_ATTENTES,
              couches=AG.PULL_COUCHES_MAX, ligne=AG.PULL_LIGNE_MAX)
AG.PULL_MUET = 1.5
AG.PULL_LECTURE = 0.2
AG.PULL_ATTENTES = (0.05, 0.1, 0.2)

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
ag._ollama_cache = (True, 1e18)                  # l'app Ollama est « installée »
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


try:
    # ---------------------------------------------------------------------------------------- 1. bornes réelles
    verifier("B0", VRAIES["essais"] == 30 and VRAIES["duree"] == 3 * 3600 and VRAIES["muet"] == 60
             and VRAIES["couches"] <= 64 and VRAIES["ligne"] <= 64 * 1024 and VRAIES["attentes"][-1] <= 60,
             "bornes livrées : 30 essais, 3 h, 60 s de silence, 64 couches, lignes bornées", VRAIES)

    # ---------------------------------------------------------------------------------------- 2. noms de modèles
    canon = AG.nom_modele_canonique
    verifier("N1", canon("llama3.2") == "llama3.2:latest" and canon("llama3.2:3b") == "llama3.2:3b"
             and canon("Registry.Ollama.ai/library/Llama3.2:3B") == "llama3.2:3b" and canon("hf.co/a/b") == "hf.co/a/b:latest"
             and canon("hote:5000/m") == "hote:5000/m:latest" and canon(None) == "" and canon(["x"]) == "",
             "comparaison des noms : sans étiquette = « :latest », registre par défaut retiré, minuscules")

    # ---------------------------------------------------------------------------------------- 3. succès, agrégation
    t = lancer(["normal"])
    verifier("S1", t["etat"] == "termine" and t["pct"] == 100 and t["message"] == "Modèle prêt." and t["essais"] == 1,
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

    # ---------------------------------------------------------------------------------------- 4. erreurs d'Ollama
    t = lancer(["erreur_def"])
    verifier("E1", t["etat"] == "erreur" and "Ollama a refusé" in t["message"] and t["essais"] == 1 and len(posts()) == 1
             and "<" not in t["message"] and "‮" not in t["message"],
             "erreur définitive d'Ollama (modèle inconnu) : arrêt immédiat, message nettoyé", t["message"])
    t = lancer(["erreur_trans", "normal"])
    verifier("E2", t["etat"] == "termine" and t["essais"] == 2 and len(posts()) == 2,
             "erreur passagère d'Ollama (registre injoignable, la 4G) : on relance, et ça finit", t)
    t = lancer(["400"])
    verifier("E3", t["etat"] == "erreur" and "code 400" in t["message"] and "<" not in t["message"] and len(posts()) == 1,
             "réponse HTTP 400 : erreur définitive, texte nettoyé", t["message"])
    t = lancer(["500", "normal"])
    verifier("E4", t["etat"] == "termine" and len(posts()) == 2, "réponse HTTP 500 : on relance")
    t = lancer(["disque"])
    verifier("E5", t["etat"] == "erreur" and "disque" in t["message"].lower() and len(posts()) == 1,
             "disque plein côté Ollama : message clair, pas de relance", t["message"])

    # ---------------------------------------------------------------------------------------- 5. coupure, silence
    t = lancer(["coupe", "normal"])
    reprises = [x for x in POSES if x.get("reprise") is True]
    verifier("R1", t["etat"] == "termine" and t["essais"] == 2 and reprises and "Nouvel essai" in reprises[0]["message"],
             "coupure en plein flux : « nouvel essai », puis reprise jusqu'au bout", reprises[:1])
    verifier("R2", t["reprise"] is False, "une fois reparti, la mention de coupure disparaît")
    debut = time.time()
    t = lancer(["muet", "normal"])
    duree = time.time() - debut
    FAUX["fin"].set()
    verifier("R3", t["etat"] == "termine" and t["essais"] == 2 and 1.4 < duree < 8,
             "flux muet plus de %.1f s : refermé et relancé" % AG.PULL_MUET, round(duree, 2))
    FAUX["fin"].clear()

    # ---------------------------------------------------------------------------------------- 6. bornes
    AG.PULL_ESSAIS_MAX = 3
    t = lancer(["coupe"] * 6)
    verifier("L1", t["etat"] == "erreur" and len(posts()) == 3 and "3 fois" in t["message"],
             "au plus N essais (ici 3), puis erreur claire", (len(posts()), t["message"]))
    AG.PULL_ESSAIS_MAX = VRAIES["essais"]
    attentes = []
    md.attendre = lambda sec: (attentes.append(sec), md.arret.wait(0))[1]
    AG.PULL_ATTENTES = (2, 5, 10, 20)
    AG.PULL_ESSAIS_MAX = 4
    url = AG.OLLAMA_URL
    AG.OLLAMA_URL = "http://127.0.0.1:%d" % port_libre()          # rien n'écoute : connexion refusée
    t = lancer([])
    AG.OLLAMA_URL = url
    verifier("L2", t["etat"] == "erreur" and attentes == [2, 5, 10],
             "Ollama injoignable : attente croissante entre les essais", attentes)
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
    FAUX["fin"].set()
    verifier("L3", t["etat"] == "erreur" and "3 h" in t["message"] and len(posts()) <= 3,
             "durée totale bornée (horloge injectée) : arrêt avec un message clair", t["message"])
    time.sleep(0.2)
    FAUX["fin"].clear()

    # ---------------------------------------------------------------------------------------- 7. lignes hostiles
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

    # ---------------------------------------------------------------------------------------- 8. annulation, 409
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
    FAUX["fin"].set()
    time.sleep(0.1)
    FAUX["fin"].clear()
    code, rep = http("POST", "/api/agents/modele", {"action": "annuler"}, TEL)
    verifier("C3", code == 200 and rep["telechargement"]["etat"] == "annule", "annuler sans téléchargement en cours : sans effet")
    FAUX["scenarios"][:] = ["normal"]
    code, rep = http("POST", "/api/agents/modele", {"action": "telecharger"}, TEL)
    t = attendre_fin()
    verifier("C4", code == 200 and t["etat"] == "termine", "après une annulation, « Réessayer » relance et termine", (code, t["etat"]))

    # ---------------------------------------------------------------------------------------- 9. le client ne choisit rien
    ag.regler_cerveau({"modele": "qwen2.5:0.5b"})
    FAUX["scenarios"][:] = ["normal"]
    del FAUX["requetes"][:]
    code, rep = http("POST", "/api/agents/modele", {"action": "telecharger", "modele": "evil/x:1", "model": "../../etc",
                                                     "url": "http://192.0.2.1:80", "hote": "10.0.0.1"}, TEL)
    attendre_fin()
    p = posts()
    verifier("M1", code == 200 and len(p) == 1 and p[0][2] == {"model": "qwen2.5:0.5b", "stream": True},
             "le corps de la requête n'est jamais lu pour le nom : seul le modèle des réglages part vers Ollama", p)
    ag.regler_cerveau({"modele": "llama3.2:3b"})
    for corps in ({}, {"action": ["telecharger"]}, {"action": None}, {"action": "TELECHARGER"}, {"action": "supprimer"}):
        c, _ = http("POST", "/api/agents/modele", corps, TEL)
        if c != 400:
            break
    verifier("M2", c == 400, "action inconnue ou mal typée : 400", (corps, c))
    abime = dict(ag.cerveau_reglages(), modele="../../x;rm -rf /")
    node.state.set("agents_cerveau", abime)           # comme si l'état sur la carte avait été modifié à la main
    try:
        md.lancer()
        m3 = None
    except ApiError as ex:
        m3 = ex.code
    verifier("M3", m3 == "modele", "un nom de modèle abîmé dans l'état est refusé (revérifié avant l'envoi)", m3)
    ag.regler_cerveau({"modele": "llama3.2:3b"})

    # ---------------------------------------------------------------------------------------- 10. adresse unique
    autres = [a for a in CONNEXIONS if a[0] != "127.0.0.1" or a[1] not in (PORT_OLLAMA,)]
    refus = [a for a in autres if a[0] == "127.0.0.1"]           # le port fermé de L2, volontaire
    verifier("U1", CONNEXIONS and len(autres) == len(refus) and all(a[0] == "127.0.0.1" for a in CONNEXIONS),
             "le démon n'ouvre de connexion que vers OLLAMA_URL (127.0.0.1)", set(CONNEXIONS))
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

    # ---------------------------------------------------------------------------------------- 11. aucune écriture
    del Compteur.ecritures[:]
    t = lancer(["coupe", "normal"])
    ecrites = list(Compteur.ecritures)
    verifier("W1", t["etat"] == "termine" and ETAT not in ecrites and len(ecrites) <= 1,
             "aucune écriture d'état pendant le téléchargement (au plus la ligne finale du journal)", ecrites)

    # ---------------------------------------------------------------------------------------- 12. /api/etat jamais bloqué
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
    md.tags = (None, 0.0)
    md.present("llama3.2:3b")
    time.sleep(0.5)
    FAUX["modeles"] = [{"name": "Llama3.2"}]
    verifier("T3", md.present("llama3.2:3b") is True, "liste lue chez Ollama : modèle présent", md.tags[0])
    md.tags = (None, 0.0)
    md.present("llama3.2")
    time.sleep(0.5)
    verifier("T4", md.present("llama3.2") is True and md.present("llama3.2:3b") is False,
             "« llama3.2 » (sans étiquette) vaut « llama3.2:latest », pas « llama3.2:3b »")
    ag.regler_cerveau({"mode": "online"})
    verifier("T5", ag.cerveau_status()["modele_present"] is None, "cerveau en ligne : présence « inconnue » (null)")
    try:
        md.lancer()
        t6 = None
    except ApiError as ex:
        t6 = ex.status
    ag.regler_cerveau({"mode": "local"})
    ag._ollama_cache = (False, 1e18)
    try:
        md.lancer()
        t7 = None
    except ApiError as ex:
        t7 = ex.code
    verifier("T6", t6 == 409 and t7 == "ollama_absent" and md.present("llama3.2:3b") is None,
             "cerveau en ligne ou Ollama absent : refus clair, présence « inconnue »", (t6, t7))
    ag._ollama_cache = (True, 1e18)

    # ---------------------------------------------------------------------------------------- 13. espace disque
    s.vfs["/var/lib/ydz/donnees"] = (100 * 10 ** 9, 1 * 10 ** 9)
    del FAUX["requetes"][:]
    code, rep = http("POST", "/api/agents/modele", {"action": "telecharger"}, TEL)
    verifier("D1", code == 507 and rep.get("code") == "disque_plein" and "Stockage" in rep.get("erreur", "") and not posts(),
             "trop peu de place sur le disque des données des apps : refus clair, rien n'est demandé à Ollama", rep.get("erreur"))
    del s.vfs["/var/lib/ydz/donnees"]

    # ---------------------------------------------------------------------------------------- 14. accès à la route
    c1, _ = http("POST", "/api/agents/modele", {"action": "telecharger"})
    c2, _ = http("POST", "/api/agents/modele", {"action": "telecharger"}, {"Authorization": "Bearer faux"})
    c3, _ = http("POST", "/api/agents/modele", {"action": "annuler"}, {"X-YDZ-Local": "faux"})
    verifier("A1", c1 in (401, 403) and c2 in (401, 403) and c3 in (401, 403) and md.status()["etat"] != "en_cours",
             "sans jeton, avec un jeton faux : refusé, rien ne démarre", (c1, c2, c3))
    FAUX["scenarios"][:] = ["normal"]
    code, _ = http("POST", "/api/agents/modele", {"action": "telecharger"}, ECRAN)
    t = attendre_fin()
    verifier("A2", code == 200 and t["etat"] == "termine", "l'écran de la tour peut lancer le téléchargement", code)

    # ---------------------------------------------------------------------------------------- 15. message « modèle absent »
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

    # ---------------------------------------------------------------------------------------- 16. simulation
    s2 = SimSystem("forge", SRC)
    node2 = Node(s2, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), SRC)
    ag2 = node2.hub.agents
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
    verifier("Z1", m2.reel is False and avant is False and st2["etat"] == "termine" and st2["essais"] == 2
             and ag2.cerveau_status()["modele_present"] is True and not CONNEXIONS and vus == sorted(vus),
             "simulation : progression déterministe (avec une coupure simulée), aucun réseau, modèle présent à la fin", st2)
    AG.SIM_PAS = 0.2
    m2.sim_presents.clear()
    m2.lancer()
    time.sleep(0.3)
    m2.annuler()
    m2.fil.join(2)
    verifier("Z2", m2.status()["etat"] == "annule" and not m2.fil.is_alive(), "simulation : annulation")
    AG.SIM_PAS = vrai_pas

    # ---------------------------------------------------------------------------------------- 17. arrêt du démon
    FAUX["scenarios"][:] = ["lent"]
    md.lancer()
    time.sleep(0.3)
    node.hub.arreter()
    md.fil.join(3)
    verifier("F1", not md.fil.is_alive() and md.sock is None, "arrêt du démon : le fil et sa connexion se referment")
    FAUX["fin"].set()
    time.sleep(0.2)
    fils = [x.name for x in threading.enumerate() if x.name.startswith("ydz-modele")]
    verifier("F2", not fils, "aucun fil de téléchargement ne reste derrière", fils)
finally:
    FAUX["fin"].set()
    srv.shutdown()
    faux.shutdown()

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

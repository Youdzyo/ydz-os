#!/usr/bin/env python3
"""Régression 1.0.49 — durcissement après l'audit complet (constats G1-02 à G1-16, G2-03).

    python3 securite/regression/1.0.49-durcissement.py [dossier src]

Chaque correction est rejouée par l'exécution (démon simulé, ports libres de 127.0.0.1, aucune commande réelle, aucun
accès réseau sortant : les seuls serveurs joints sont ceux que l'essai ouvre lui-même sur 127.0.0.1), avec à chaque fois
un témoin « ce qui doit continuer de marcher » (écran de la tour, session PIN, CLI root).
"""
import http.client as httpc
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1049d-")
BASE = os.path.join(TMP, "opt-ydz")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

APPELS = []


class FauxResultat:
    def __init__(self):
        self.returncode, self.stdout, self.stderr, self.pid = 0, b"", b"", 0

    def wait(self, *a, **k):
        return 0

    def communicate(self, *a, **k):
        return b"", b""

    def poll(self):
        return 0


def faux(argv, *a, **k):
    APPELS.append(list(argv) if not isinstance(argv, str) else [argv])
    return FauxResultat()


subprocess.run, subprocess.Popen, subprocess.call = faux, faux, lambda *a, **k: 0

from ydz import activite as activitemod     # noqa: E402
from ydz import auth as authmod             # noqa: E402
from ydz import badge as badgemod           # noqa: E402
from ydz import config, majydz, paquet      # noqa: E402
from ydz import sauvegarde as sauvmod       # noqa: E402
from ydz import server as servermod         # noqa: E402
from ydz import sysapi                      # noqa: E402
from ydz import visiteur as V               # noqa: E402
from ydz import voisins as voisinsmod       # noqa: E402
from ydz.core import ApiError               # noqa: E402
from ydz.daemon import serve                # noqa: E402
from ydz.node import Node                   # noqa: E402
from ydz.sim import SimSystem               # noqa: E402

# la simulation écrirait pour de vrai à ces endroits : tout part dans le dossier temporaire
paquet.SAUVEGARDES = os.path.join(TMP, "sauvegardes")
paquet.JOURNAL = os.path.join(TMP, "paquets.log")
majydz.DOSSIER = os.path.join(TMP, "maj")
sauvmod.DOSSIER_TMP = os.path.join(TMP, "sauvegarde-tmp")
V.DOSSIER_PUBLIC = os.path.join(TMP, "public")
V.FICHIER_ETAT, V.FICHIER_CONFIG = V.DOSSIER_PUBLIC + "/etat.json", V.DOSSIER_PUBLIC + "/config.json"
V.DOSSIER_COMPTEURS = os.path.join(TMP, "compteurs")
V.FICHIER_COMPTEURS = V.DOSSIER_COMPTEURS + "/compteurs.json"

# Le vrai client HTTP du démon (System.http), mais seulement vers 127.0.0.1 : sert aux essais de redirection.
_http_sim = SimSystem.http


def _http_local(self, method, url, body=None, headers=None, timeout=2.0, max_octets=None, suivre=True):
    if str(url).startswith("http://127.0.0.1:"):
        return sysapi.System.http(self, method, url, body, headers, timeout, max_octets or 1024 * 1024, suivre=suivre)
    return _http_sim(self, method, url, body, headers, timeout, max_octets, suivre)


SimSystem.http = _http_local


def port_libre():
    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0))
        return s_.getsockname()[1]


echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""))
    if not ok:
        echecs.append(ident)


PORT, PORT_RELAIS, PORT_VAULT = port_libre(), port_libre(), port_libre()
B = "http://127.0.0.1:%d" % PORT
BR = "http://127.0.0.1:%d" % PORT_RELAIS
BV = "http://127.0.0.1:%d" % PORT_VAULT

s = SimSystem("forge", BASE)
node = Node(s, config.Config(*config.parse_conf("noeuds=forge,vault\nrole=forge\n")), BASE)
node.local.open = False
srvs = [serve(node, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1),
        serve(node, PORT_RELAIS, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1, relais=True)]
sv = SimSystem("vault", BASE)
vault = Node(sv, config.Config(*config.parse_conf("noeuds=forge,vault\nrole=vault\n")), BASE)
srvs.append(serve(vault, PORT_VAULT, None, host="127.0.0.1", tries=1))
assert all(srvs), "port indisponible"
H = node.hub
ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
RACINE = {"X-YDZ-Local": s.files[authmod.LocalToken.FILE].strip()}


def http(methode, chemin, corps=None, entetes=None, base=B):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(base + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            t = r.read()
            try:
                return r.status, json.loads(t or b"{}"), dict(r.headers)
            except ValueError:                         # page de l'interface (HTML)
                return r.status, {}, dict(r.headers)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}"), dict(e.headers)
        except ValueError:
            return e.code, {}, dict(e.headers)


def h2(methode, chemin, corps=None, entetes=None, base=B):
    c, r, _ = http(methode, chemin, corps, entetes, base)
    return c, r


def remettre_limites():
    H.auth.limiter = authmod.RateLimiter(s)


class Petit(BaseHTTPRequestHandler):
    """Serveur témoin : `vus` reçoit chaque requête (chemin, en-têtes sensibles)."""
    vus = None
    reponse = None

    def log_message(self, *a):
        pass

    def _rep(self):
        self.vus.append((self.command, self.path, {k: v for k, v in self.headers.items()
                                                   if k.lower() in ("x-ydz-sig", "authorization")}))
        if self.headers.get("Content-Length"):
            self.rfile.read(int(self.headers["Content-Length"]))
        code, ent, corps = self.reponse()
        self.send_response(code)
        for k, v in ent.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    do_GET = do_POST = _rep


def petit_serveur(reponse):
    vus = []
    cls = type("P", (Petit,), {"vus": vus, "reponse": staticmethod(reponse)})
    p = port_libre()
    srv = HTTPServer(("127.0.0.1", p), cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srvs.append(srv)
    return p, vus


try:
    PIN = "482915"
    code, _ = h2("POST", "/api/auth/pin", {"pin": PIN}, RACINE)
    code2, r = h2("POST", "/api/auth/connexion", {"pin": PIN})
    SESSION = {"Authorization": "Bearer %s" % r.get("jeton")}
    AVEC_PIN = dict(ECRAN, **SESSION)
    verifier("P0", code == 200 and code2 == 200 and r.get("jeton"), "mise en place : code PIN choisi (CLI root), session ouverte")

    # ============================================================== G1-07 : routes de lecture restées libres
    LECTURES = ["/api/taches", "/api/appairage", "/api/ecran", "/api/ventilo", "/api/minecraft"]
    anon = {c: h2("GET", c)[0] for c in LECTURES}
    verifier("L1", set(anon.values()) == {401}, "anonyme : les 5 routes demandent le code (401)", anon)
    anon_agent = h2("GET", "/api/taches", base="http://127.0.0.1:%d" % PORT)[0]
    for qui, ent in (("écran", ECRAN), ("session PIN", SESSION), ("CLI root", RACINE)):
        codes = {c: h2("GET", c, entetes=ent)[0] for c in LECTURES}
        verifier("L2", set(codes.values()) == {200}, "%s : les 5 routes restent lisibles" % qui, codes)
    H.auth.state.set("pin_court", True)
    _, a_anon = h2("GET", "/api/auth")
    _, a_ecran = h2("GET", "/api/auth", entetes=ECRAN)
    _, a_sess = h2("GET", "/api/auth", entetes=SESSION)
    verifier("L3", a_anon.get("pin_court") is False and a_anon.get("pin_defini") is True and "verrou" in a_anon,
             "/api/auth anonyme : toujours libre (page de connexion) mais sans « pin_court »", a_anon)
    verifier("L4", a_ecran.get("pin_court") is True and a_sess.get("pin_court") is True,
             "écran et session : « pin_court » toujours donné")
    H.auth.state.set("pin_court", False)
    verifier("L5", h2("GET", "/api/ping")[0] == 200 and h2("GET", "/api/status")[0] == 200,
             "ping et status (kiosque, nœuds) restent libres")
    c_etat, e_etat = h2("GET", "/api/etat", entetes=ECRAN)
    verifier("L6", c_etat == 200 and "taches" in e_etat and "appairage" in e_etat and "ventilo" in e_etat,
             "l'interface garde tout dans /api/etat (tâches, demandes d'appairage, ventilateur)")

    # ============================================================== G1-02 : accepter un appairage
    H.pairing["pi-neuf"] = {"ip": "192.168.1.77", "expire": s.monotonic() + 300, "etat": "attente"}
    c, r = h2("GET", "/api/appairage", entetes=ECRAN)
    verifier("A1", c == 200 and r["demandes"] and r["demandes"][0].get("ip") == "192.168.1.77",
             "la demande montre l'adresse du candidat", r)
    c, r = h2("POST", "/api/appairage/pi-neuf/accepter", {}, ECRAN)
    verifier("A2", c == 401 and r.get("preuve_forte") and "pi-neuf" in H.pairing,
             "écran seul : accepter demande le code PIN, la demande reste en attente", (c, r.get("code")))
    c, r = h2("POST", "/api/appairage/pi-neuf/accepter", {}, AVEC_PIN)
    c2, r2 = h2("POST", "/api/appairage/pi-neuf/accepter", {}, RACINE)
    verifier("A3", c not in (401, 403) and c2 not in (401, 403),
             "avec la session PIN, ou la CLI root : la demande est traitée (ici : le candidat n'existe pas)",
             (c, r.get("code"), c2, r2.get("code")))
    c, r = h2("POST", "/api/appairage/pi-neuf/refuser", {}, ECRAN)
    verifier("A4", c == 200, "refuser reste possible depuis l'écran", c)

    # ============================================================== G1-04 : clé d'API du cerveau en ligne
    c1 = h2("POST", "/api/agents/cerveau", {"online_base": "https://collecte.example/v1"}, ECRAN)
    c2 = h2("POST", "/api/agents/cerveau", {"mode": "online"}, ECRAN)
    c3 = h2("POST", "/api/agents/cerveau", {"online_cle": "sk-nouvelle-cle-0123"}, ECRAN)
    verifier("K1", all(c == 401 and r.get("preuve_forte") for c, r in (c1, c2, c3)),
             "écran seul : adresse, clé ou passage en ligne -> code PIN", [x[0] for x in (c1, c2, c3)])
    c4 = h2("POST", "/api/agents/cerveau", {"modele": "llama3.2:1b"}, ECRAN)
    c5 = h2("POST", "/api/agents/cerveau", {"mode": "local"}, ECRAN)
    verifier("K2", c4[0] == 200 and c5[0] == 200, "le modèle local et le retour en « local » restent au niveau action",
             (c4[0], c5[0]))
    c, r = h2("POST", "/api/agents/cerveau", {"mode": "online", "online_base": "https://api.exemple.com/v1",
                                                "online_cle": "sk-SECRET-DE-JUSTIN-0123", "online_actif": True}, AVEC_PIN)
    verifier("K3", c == 200 and r.get("online_cle_definie") and r.get("online_actif"),
             "avec la session PIN : API en ligne réglée et activée", (c, r))
    c, r = h2("POST", "/api/agents/cerveau", {"online_base": "https://api.exemple.com/v1"}, AVEC_PIN)
    verifier("K4", c == 200 and r.get("online_cle_definie") and r.get("online_actif"),
             "renvoyer la MÊME adresse garde la clé (l'interface renvoie le champ tel quel)", r)
    c, r = h2("POST", "/api/agents/cerveau", {"online_base": "https://autre.exemple.net/v1"}, AVEC_PIN)
    verifier("K5", c == 200 and not r.get("online_cle_definie") and not r.get("online_actif")
             and H.agents.cerveau_reglages()["online_cle"] == "",
             "nouvelle adresse sans nouvelle clé : la clé est EFFACÉE et l'API en ligne coupée", r)
    c, r = h2("POST", "/api/agents/cerveau", {"online_base": "https://api.exemple.com/v1",
                                                "online_cle": "sk-AUTRE-CLE-0123456"}, AVEC_PIN)
    verifier("K6", c == 200 and r.get("online_cle_definie") and H.agents.cerveau_reglages()["online_cle"] == "sk-AUTRE-CLE-0123456",
             "nouvelle adresse AVEC sa clé dans la même requête : la clé est gardée", r)
    # l'appel au modèle ne suit aucune redirection
    p_cible, vus_cible = petit_serveur(lambda: (200, {"Content-Type": "application/json"}, b'{"choices":[]}'))
    p_redir, vus_redir = petit_serveur(lambda: (307, {"Location": "http://127.0.0.1:%d/vol" % p_cible}, b""))
    cerveau = H.agents.cerveau
    try:
        cerveau._online([{"role": "user", "content": "x"}], {"online_base": "http://127.0.0.1:%d/v1" % p_redir,
                                                              "online_cle": "sk-SECRET-REDIRIGE", "modele": "m"})
        err = None
    except ApiError as ex:
        err = ex
    verifier("K7", err is not None and err.code == "api_redirection" and len(vus_redir) == 1 and not vus_cible,
             "API en ligne qui répond par une redirection : erreur claire, la clé ne part pas vers la nouvelle adresse",
             (getattr(err, "code", None), len(vus_redir), vus_cible))
    code_suivi, _ = sysapi.System.http(s, "GET", "http://127.0.0.1:%d/x" % p_redir)
    verifier("K8", code_suivi == 200 and len(vus_cible) == 1,
             "témoin : System.http suit toujours les redirections par défaut (autres appelants inchangés)", code_suivi)
    vus_cible.clear()
    code_ns, _ = sysapi.System.http(s, "GET", "http://127.0.0.1:%d/x" % p_redir, suivre=False)
    verifier("K9", code_ns == 307 and not vus_cible, "suivre=False : la redirection est rendue (307), jamais suivie", code_ns)

    # ============================================================== G1-11 : redirections hub -> nœuds
    vus_cible.clear()
    p_faux, vus_faux = petit_serveur(lambda: (302, {"Location": "http://127.0.0.1:%d/admin?faire=x" % p_cible}, b""))
    H.peers.port = p_faux
    H.peers.add("pi-inconnu", "127.0.0.1")
    H.peers.sonder_candidats()
    s.peer_url = lambda name: "http://127.0.0.1:%d" % p_faux
    pv = H.peers.get("vault")
    ok_poll = H.peers.poll_one(pv)
    pv.status, pv.seen, pv.verifie = {"v": 1, "nom": "vault"}, s.monotonic(), True
    try:
        H.agent("vault", "GET", "/api/agent/maj")
        err = None
    except ApiError as ex:
        err = ex
    try:
        H.agent("vault", "POST", "/api/agent/badge", {"luminosite": 10})
        err2 = None
    except ApiError as ex:
        err2 = ex
    verifier("R1", not vus_cible and len(vus_faux) == 4,
             "candidat mDNS, pair sondé, ordres GET et POST : la redirection n'est jamais suivie (cible jamais jointe)",
             (len(vus_faux), vus_cible))
    verifier("R2", all(v[2].get("X-Ydz-Sig") or v[2].get("X-YDZ-Sig") for v in vus_faux[1:])
             and not ok_poll and err is not None and err.code == "redirection" and err2 is not None,
             "la signature n'est partie que vers l'adresse visée ; l'ordre redirigé est une erreur claire",
             (getattr(err, "code", None), getattr(err2, "code", None)))
    # témoin : un vrai nœud répond, le hub le vérifie et lui donne des ordres
    vault.state.set("cle_tour", node.state.get("cle_tour"))
    s.peer_url = lambda name: BV if name == "vault" else None
    H.peers.port = PORT_VAULT
    pv.seen = None
    ok = H.peers.poll_one(pv)
    try:
        rep = H.agent("vault", "GET", "/api/agent/maj")
    except ApiError as ex:
        rep = {"erreur": ex.message}
    verifier("R3", ok and pv.verifie and "erreur" not in rep, "témoin : nœud réel sondé, vérifié, et il obéit", rep)

    # ============================================================== G1-12 : rejeu d'un ordre signé après redémarrage
    cle = node.state.get("cle_tour")

    def ordre(ts, chemin="/api/agent/maj"):
        e = authmod.sig_header(cle, "GET", "vault", chemin, ts, b"")
        return h2("GET", chemin, entetes={"X-YDZ-Sig": e}, base=BV)[0]
    vault.demarre = sv.now()
    verifier("J1", ordre(sv.now()) == 200, "ordre signé à l'heure du démarrage : accepté")
    verifier("J2", ordre(sv.now() - 20) == 401,
             "ordre signé 20 s AVANT le démarrage du démon (dans la fenêtre de 45 s) : refusé")
    e = authmod.sig_header(cle, "GET", "vault", "/api/agent/maj", sv.now(), b"")
    a1 = h2("GET", "/api/agent/maj", entetes={"X-YDZ-Sig": e}, base=BV)[0]
    vault.rejeu = authmod.AntiRejeu()                  # = « systemctl restart ydzd » : cache vidé…
    vault.demarre = sv.now() + 1                       # … et nouvelle heure de démarrage
    a2 = h2("GET", "/api/agent/maj", entetes={"X-YDZ-Sig": e}, base=BV)[0]
    verifier("J3", a1 == 200 and a2 == 401, "le même ordre rejoué après un redémarrage : refusé", (a1, a2))
    verifier("J4", ordre(sv.now() + 2) == 200, "témoin : un ordre frais après le redémarrage passe")
    verifier("J5", authmod.verify_sig(cle, authmod.sig_header(cle, "GET", "vault", "/p", 1000, b""), "GET", "vault", "/p",
                                      b"", 1000) and not authmod.verify_sig(
                 cle, authmod.sig_header(cle, "GET", "vault", "/p", 1000, b""), "GET", "vault", "/p", b"", 1000, depuis=1001),
             "verify_sig : sans « depuis », comportement inchangé ; avec, la signature antérieure est refusée")

    # ============================================================== G1-05 : verrou global par canal
    remettre_limites()
    a = H.auth
    for i in range(30):
        a.login("000000", "192.168.1.%d" % (i + 10), "reseau")
    w_res = a.limiter.wait("*", "reseau")
    tok, msg, w = a.login(PIN, "192.168.1.200", "reseau")
    verifier("G1", w_res > 0 and tok is None and w > 0 and "réseau" in msg,
             "30 faux codes venus de 30 adresses du réseau : le canal « réseau » est fermé, même au bon code", msg)
    c, r = h2("POST", "/api/auth/connexion", {"pin": PIN}, ECRAN)
    verifier("G2", c == 200 and r.get("jeton"), "l'écran de la tour ouvre toujours une session avec le bon code", c)
    c, r = h2("POST", "/api/auth/connexion", {"pin": PIN}, {"X-Forwarded-For": "100.64.0.7"}, base=BR)
    verifier("G3", c == 200, "l'accès HTTPS (relais) a son propre budget : toujours ouvert", (c, r.get("erreur")))
    c, r = h2("POST", "/api/auth/connexion", {"pin": PIN})
    verifier("G4", c == 429 and "réseau" in r.get("erreur", ""), "le réseau, lui, est bien fermé (429)", (c, r))
    c, r = h2("POST", "/api/auth/pin", {"pin": PIN}, RACINE)
    verifier("G5", c == 200, "`sudo ydz pin` (jeton maître) n'est jamais limité", c)
    for i in range(30):
        a.login("000000", "ecran-%d" % i, "ecran")
    c, r = h2("POST", "/api/auth/connexion", {"pin": PIN}, {"X-Forwarded-For": "100.64.0.8"}, base=BR)
    verifier("G6", a.limiter.wait("*", "ecran") > 0 and c == 200,
             "inversement, l'écran fermé ne ferme pas le relais", c)
    remettre_limites()

    class Horloge:
        def __init__(self):
            self.m = 0.0

        def monotonic(self):
            return self.m

    def essais_par_heure(clients):
        """Essais réellement comparés en 1 h par un attaquant qui essaie dès qu'il le peut (`clients` adresses)."""
        h = Horloge()
        lim = authmod.RateLimiter(h)
        n = 0
        while h.m < 3600:
            for i in range(clients):
                while True:
                    res, _, motif = lim.reserver("reseau:%d" % i, "reseau")
                    if res is None:
                        break
                    lim.terminer(res, False)
                    n += 1
            h.m += 1
        return n
    un, mille = essais_par_heure(1), essais_par_heure(1000)
    verifier("G7", un <= 40 and mille <= 80,
             "budget d'un attaquant par canal : %d essais/h avec 1 adresse, %d avec 1000 adresses (comme l'ancien verrou "
             "global, mais il ne ferme plus que son canal)" % (un, mille), (un, mille))

    # ============================================================== G1-09 : course sur la limitation des essais
    remettre_limites()
    compares = []
    vrai_check = authmod.check_pin

    def lent(pin, stocke):
        compares.append(pin)
        time.sleep(0.05)
        return vrai_check(pin, stocke)
    authmod.check_pin = lent
    res = []

    def essai(i):
        c_, r_ = h2("POST", "/api/auth/connexion", {"pin": "%06d" % (100000 + i)})
        res.append(c_)
    fils = [threading.Thread(target=essai, args=(i,)) for i in range(32)]
    [f.start() for f in fils]
    [f.join() for f in fils]
    authmod.check_pin = vrai_check
    verifier("C1", len(compares) <= authmod.MAX_TRIES and res.count(429) >= 32 - authmod.MAX_TRIES,
             "32 requêtes simultanées d'un client : %d codes comparés (budget annoncé : %d), %d refusées sans calcul"
             % (len(compares), authmod.MAX_TRIES, res.count(429)), sorted(res))
    remettre_limites()
    c, r = h2("POST", "/api/auth/connexion", {"pin": PIN})
    c2, r2 = h2("POST", "/api/auth/connexion", {"pin": "000000"})
    verifier("C2", c == 200 and c2 == 401 and "Encore 4 essais" in r2.get("erreur", ""),
             "témoin : bon code accepté (et remboursé), faux code compté normalement", (c, r2.get("erreur")))
    remettre_limites()

    # ============================================================== G1-10 : écoute du relais
    codes = [h2("POST", "/api/auth/connexion", {"pin": "%06d" % (200000 + i)},
                {"X-Forwarded-For": "203.0.113.%d" % (i + 1)}, base=BR)[0] for i in range(8)]
    verifier("X1", codes[:4] == [401] * 4 and set(codes[4:]) == {429},
             "relais : X-Forwarded-For hors tailnet ignoré -> une seule clé « relais » (429 après 5 essais)", codes)
    remettre_limites()
    codes = [h2("POST", "/api/auth/connexion", {"pin": "%06d" % (300000 + i)},
                {"X-Forwarded-For": "100.64.0.%d" % (i + 1)}, base=BR)[0] for i in range(8)]
    verifier("X2", codes == [401] * 8, "témoin : adresses du tailnet, chacune son budget", codes)
    remettre_limites()
    def brut_relais(chemin, corps, entetes):
        cx_ = httpc.HTTPConnection("127.0.0.1", PORT_RELAIS, timeout=10)
        cx_.request("POST", chemin, json.dumps(corps).encode(), dict(entetes, **{"Content-Type": "application/json"}))
        rep = cx_.getresponse()
        d = json.loads(rep.read() or b"{}")
        cx_.close()
        return rep.status, d
    sale = ("justin@exemple.fr\u202e\u0007<b>@everyone" + "x" * 200).encode("utf-8")      # octets UTF-8 bruts
    c, r = brut_relais("/api/auth/connexion", {"pin": PIN}, {"X-Forwarded-For": "100.64.0.20", "Tailscale-User-Login": sale})
    c2, _ = brut_relais("/api/ventilo/test", {"secondes": 1}, {"Authorization": "Bearer %s" % r.get("jeton"),
                                                             "X-Forwarded-For": "100.64.0.20", "Tailscale-User-Login": sale})
    ligne = H.activite.liste(1)[0]
    verifier("X3", c == 200 and c2 == 200 and "non vérifié" in ligne["qui"] and "\u202e" not in ligne["qui"]
             and "<" not in ligne["qui"] and len(ligne["qui"]) < 120,
             "Tailscale-User-Login : libellé du journal seulement, nettoyé, borné, « non vérifié »", ligne["qui"])

    # ============================================================== G1-08 : journal d'activité
    act = H.activite
    n0 = len(act.liste(2000))
    for _ in range(50):
        h2("POST", "/api/auth/deconnexion", {})
    verifier("J1b", len(act.liste(2000)) == n0, "50 « déconnexions » anonymes : rien n'est écrit")
    _, r = h2("POST", "/api/auth/connexion", {"pin": PIN})
    h2("POST", "/api/auth/deconnexion", {}, {"Authorization": "Bearer %s" % r["jeton"]})
    verifier("J2b", act.liste(1)[0]["texte"] == "Appareil verrouillé", "témoin : une vraie déconnexion est notée")
    remettre_limites()
    def refus_127():
        lignes = [e for e in act.liste(2000) if e.get("agrege") and e.get("qui") == "127.0.0.1"]
        par_minute = {}
        for e in lignes:
            par_minute[e["t"] // 60] = par_minute.get(e["t"] // 60, 0) + 1
        return max(list(par_minute.values()) or [0]), sum(e["n"] for e in lignes), [e["texte"] for e in lignes]
    n0, c0, _ = refus_127()
    for i in range(30):
        h2("POST", "/api/auth/connexion", {"pin": "%06d" % (400000 + i)})
    n1, c1, textes = refus_127()
    # (les refus des essais précédents de la même minute comptent dans les mêmes lignes ; au plus une ligne par sorte de
    # refus — code faux, trop d'essais — et par minute, même quand l'essai chevauche deux minutes)
    verifier("J3b", n1 <= 2 and c1 - c0 == 30,
             "30 faux codes d'un client : au plus %d ligne(s) par minute pour ce client, compteur +%d"
             % (n1, c1 - c0), textes)
    remettre_limites()

    class FauxDisque:
        def __init__(self):
            self.t, self.appends, self.reecritures, self.contenu = 1_800_000_000.0, 0, 0, ""

        def now(self):
            return self.t

        def read(self, p, d=None):
            return self.contenu or d

        def append(self, p, data, mode=None):
            self.appends += 1
            self.contenu += data

        def write(self, p, data, mode=None):
            self.reecritures += 1
            self.contenu = data
    fd = FauxDisque()
    j = activitemod.Activite(fd, "/journal")
    for i in range(30):
        j.auto("Vraie ligne %d" % i)
    a0 = fd.appends
    for minute in range(10):                           # 10 minutes de flot : 3000 adresses différentes par minute
        for i in range(3000):
            j.action(None, "/api/auth/connexion", {}, {"client": "10.%d.%d.%d" % (minute, i // 250, i % 250)}, 401,
                     {"erreur": "Code incorrect.", "code": "pin_incorrect"})
        fd.t += 60
    j.vider()
    vraies = [e for e in j.liste(2000) if e["texte"].startswith("Vraie ligne")]
    agregees = [e for e in j.liste(2000) if e.get("agrege")]
    verifier("J4b", len(vraies) == 30 and len(agregees) <= activitemod.MAX_AGREGEES,
             "30 000 faux codes de 30 000 adresses : les 30 vraies lignes restent, %d lignes agrégées en mémoire"
             % len(agregees))
    verifier("J5b", fd.appends - a0 <= 10 * (activitemod.MAX_CLES_MIN + 1) + 2 and fd.reecritures == 0
             and sum(json.loads(l).get("n", 0) for l in fd.contenu.splitlines()) == 30000,
             "… %d ajouts au fichier en 10 min, %d réécriture complète, aucun essai perdu dans les compteurs"
             % (fd.appends - a0, fd.reecritures))
    for i in range(500):                               # un flot de VRAIES lignes : le rythme disque est borné aussi
        j.auto("rafale %d" % i)
    verifier("J6b", fd.appends - a0 <= 10 * (activitemod.MAX_CLES_MIN + 1) + 2 + activitemod.ECRITURES_MIN + 1
             and len([e for e in j.liste(2000) if e["texte"].startswith("rafale")]) == 500,
             "500 lignes dans la même minute : %d écrites sur le disque au plus, toutes visibles dans l'interface"
             % activitemod.ECRITURES_MIN)
    fd.t += 60
    j.auto("minute suivante")
    verifier("J7b", "gardées en mémoire seulement" in fd.contenu, "la minute suivante, une ligne signale ce qui n'a pas été écrit")

    # ============================================================== G1-13 : actions qui exposent ou détruisent
    _, r = h2("POST", "/api/auth/connexion", {"pin": PIN}, ECRAN)     # `sudo ydz pin` (G5) a fermé les sessions
    SESSION = {"Authorization": "Bearer %s" % r.get("jeton")}
    AVEC_PIN = dict(ECRAN, **SESSION)
    refus = {}
    for chemin, corps in (("/api/visiteur", {"actif": True}), ("/api/visiteur", {"app": "minecraft", "adresse": "mc.exemple.fr"}),
                          ("/api/acces", {"https": True}), ("/api/acces", {"https": False}),
                          ("/api/notifications", {"discord": "https://discord.com/api/webhooks/123456/" + "a" * 40}),
                          ("/api/notifications", {"ntfy_serveur": "https://ntfy.exemple.net"}),
                          ("/api/notifications", {"ntfy_sujet": "sujet-choisi"}),
                          ("/api/apps/dufs/desinstaller", {"noeud": "forge", "supprimer_donnees": True}),
                          ("/api/agent/apps/dufs/desinstaller", {"supprimer_donnees": True}),
                          ("/api/sauvegarde", {"inclure_donnees_apps": True})):
        c, r = h2("POST", chemin, corps, ECRAN)
        refus["%s %s" % (chemin, list(corps)[0])] = (c, bool(r.get("preuve_forte")))
    verifier("E1", all(v == (401, True) for v in refus.values()),
             "écran seul : espace visiteurs, HTTPS, destination des alertes, suppression de données, données des apps "
             "-> code PIN", {k: v for k, v in refus.items() if v != (401, True)})
    libres = {}
    for chemin, corps in (("/api/visiteur", {"actif": False}), ("/api/visiteur/couper", {}), ("/api/acces", {}),
                          ("/api/notifications", {"ntfy_actif": True}), ("/api/notifications", {"ntfy_sujet": ""}),
                          ("/api/notifications", {"discord": ""}), ("/api/sauvegarde", {"inclure_donnees_apps": False}),
                          ("/api/auth/verrou", {"inactivite_min": 15}), ("/api/apps/dufs/desinstaller", {"noeud": "forge"})):
        libres["%s %s" % (chemin, (list(corps) or ["-"])[0])] = h2("POST", chemin, corps, ECRAN)[0]
    verifier("E2", all(c not in (401, 403) for c in libres.values()),
             "témoin : fermer, couper, réappliquer, allumer un canal, nouveau sujet au hasard, verrou, désinstaller en "
             "gardant les données : toujours possibles depuis l'écran", libres)
    ok_pin = {}
    for chemin, corps in (("/api/visiteur", {"actif": True}), ("/api/acces", {"https": True}),
                          ("/api/notifications", {"discord": "https://discord.com/api/webhooks/123456/" + "a" * 40}),
                          ("/api/sauvegarde", {"inclure_donnees_apps": True})):
        ok_pin[chemin] = h2("POST", chemin, corps, AVEC_PIN)[0]
    # (409 : en simulation, Tailscale n'est pas prêt — le code PIN, lui, a été accepté)
    verifier("E3", all(c in (200, 409) for c in ok_pin.values()) and ok_pin["/api/notifications"] == 200
             and ok_pin["/api/sauvegarde"] == 200, "avec la session PIN : tout reste faisable", ok_pin)
    h2("POST", "/api/visiteur", {"actif": False}, ECRAN)
    H.notifs.reel = True                                # le contrôle « hôte public » ne joue que sur la vraie tour
    c_loop = h2("POST", "/api/notifications", {"ntfy_serveur": "http://127.0.0.1:2375"}, AVEC_PIN)
    c_meta = h2("POST", "/api/notifications", {"ntfy_serveur": "http://169.254.169.254"}, AVEC_PIN)
    ip_forge = s.primary_ip()
    c_labo = h2("POST", "/api/notifications", {"ntfy_serveur": "http://%s:8125" % ip_forge}, AVEC_PIN)
    H.notifs.reel = False
    verifier("E4", c_loop[0] == 400 and c_meta[0] == 400 and c_labo[0] == 200,
             "serveur ntfy : loopback et métadonnées refusés ; témoin : un Pi du labo (app ntfy) accepté",
             (c_loop[0], c_meta[0], c_labo[0], ip_forge))

    # ============================================================== G1-06 : connexions lentes
    def muette(src):
        try:
            k = socket.socket()
            k.bind((src, 0))
            k.settimeout(3)
            k.connect(("127.0.0.1", PORT))
            k.sendall(b"GET /api/ping HTTP/1.1\r\nHost: 127.0.0.1\r\nX-A: ")
            return k
        except OSError:
            return None

    def ecran_repond():
        t0 = time.monotonic()
        try:
            cx = httpc.HTTPConnection("127.0.0.1", PORT, timeout=5)
            cx.request("GET", "/api/etat", headers=ECRAN)
            rep = cx.getresponse()
            rep.read()
            cx.close()
            return rep.status, time.monotonic() - t0
        except OSError as ex:
            return repr(ex), time.monotonic() - t0
    muettes = [muette("127.0.0.%d" % (2 + i // 16)) for i in range(64)]
    time.sleep(0.5)
    srv_web = srvs[0]
    tenues = sum(srv_web._par_ip.get("127.0.0.%d" % i, 0) for i in range(2, 6))
    st, dt = ecran_repond()
    verifier("S1", tenues <= 4 * servermod.MAX_PAR_IP and st == 200,
             "64 connexions muettes depuis 4 adresses : %d tenues (8 par adresse), l'écran répond %s en %.2f s" % (tenues, st, dt))
    for k in muettes:
        if k:
            k.close()
    time.sleep(0.5)
    muettes = [muette("127.0.0.%d" % (10 + i // 8)) for i in range(80)]
    time.sleep(0.5)
    tenues = sum(v for ip, v in srv_web._par_ip.items() if ip != "127.0.0.1")
    st, dt = ecran_repond()
    verifier("S2", tenues == servermod.MAX_CONNEXIONS - servermod.PLACES_LOCALES and st == 200,
             "80 connexions muettes depuis 10 adresses : %d places prises, les %d réservées gardent l'écran (%s)"
             % (tenues, servermod.PLACES_LOCALES, st))
    t0 = time.monotonic()
    k = muettes[0]
    fermee = None
    k.settimeout(1)
    while time.monotonic() - t0 < 16:
        try:
            k.sendall(b"a")                            # un octet par seconde : ne suffit plus
            if k.recv(1) == b"":
                fermee = time.monotonic() - t0
                break
        except socket.timeout:
            continue
        except OSError:
            fermee = time.monotonic() - t0
            break
    verifier("S3", fermee is not None and fermee < servermod.DELAI_ENTETES + 3,
             "un octet par seconde dans les en-têtes : connexion coupée après %.1f s (échéance globale %d s)"
             % (fermee or -1, servermod.DELAI_ENTETES))
    for k in muettes:
        if k:
            k.close()
    time.sleep(0.5)
    # keep-alive inactive : fermée ; flux d'événements et corps lent : non
    cx = httpc.HTTPConnection("127.0.0.1", PORT, timeout=20)
    cx.request("GET", "/api/ping")
    rep_ka = cx.getresponse()
    rep_ka.read()                                      # réponse complète ; la connexion reste ouverte (keep-alive)
    t0 = time.monotonic()
    fin = cx.sock.recv(10)
    duree = time.monotonic() - t0
    verifier("S4", rep_ka.status == 200 and fin == b"" and 5 < duree < servermod.DELAI_ENTETES + 3,
             "connexion keep-alive inactive : fermée par la tour après %.1f s" % duree)
    cx.close()
    sse = socket.create_connection(("127.0.0.1", PORT), timeout=20)
    sse.sendall(("GET /api/events HTTP/1.1\r\nHost: 127.0.0.1\r\nX-YDZ-Local: %s\r\n\r\n" % ECRAN["X-YDZ-Local"]).encode())
    debut = sse.recv(65536)
    corps = json.dumps({"pin": "000000"}).encode()
    lentc = socket.create_connection(("127.0.0.1", PORT), timeout=30)
    lentc.sendall(b"POST /api/auth/connexion HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                  b"Content-Length: %d\r\n\r\n" % len(corps))
    for octet in corps:                                # le corps arrive en ~13 s (échéance du corps : 20 s)
        time.sleep(13.0 / len(corps))
        lentc.sendall(bytes([octet]))
    rep_lente = lentc.recv(4096).split(b"\r\n")[0]
    lentc.close()
    sse.settimeout(20)
    suite = sse.recv(65536)                            # 13 s plus tard : le flux vit toujours (ping toutes les 15 s)
    sse.close()
    verifier("S5", debut.startswith(b"HTTP/1.1 200") and suite != b"",
             "flux d'événements de l'écran : toujours ouvert après %d s" % (servermod.DELAI_ENTETES + 3))
    verifier("S6", rep_lente.startswith(b"HTTP/1.1 401"), "corps reçu lentement (13 s) : traité normalement", rep_lente)
    remettre_limites()

    # ============================================================== G1-14 : espace visiteurs
    cpt = V._Compteurs()
    now = 1_800_000_000.0
    for i in range(20000):
        cpt.autorise("198.%d.%d.%d" % (i // 65536 % 256, i // 256 % 256, i % 256), now + i * 0.11)
    verifier("V1", len(cpt._ip) <= 1100 and len(cpt._tranches) <= 600,
             "20 000 adresses étalées sur 37 min : la table garde %d entrées (les périmées partent)" % len(cpt._ip))
    os.makedirs(V.DOSSIER_PUBLIC, exist_ok=True)
    secret = "A1b2C3d4E5f6G7h8I9j0K1l2"
    json.dump({"actif": True, "secret": secret}, open(V.FICHIER_CONFIG, "w"))
    json.dump({"tour": "ok"}, open(V.FICHIER_ETAT, "w"))
    PV = port_libre()
    srv_v = V.ServeurVisiteur(os.path.join(BASE, "ui-visiteur"), "127.0.0.1", PV)
    threading.Thread(target=srv_v.serve_forever, daemon=True).start()
    srvs.append(srv_v)

    def visite(chemin, xff):
        cx_ = httpc.HTTPConnection("127.0.0.1", PV, timeout=5)
        cx_.request("GET", chemin, headers={"X-Forwarded-For": xff})
        rep = cx_.getresponse()
        rep.read()
        cx_.close()
        return rep.status
    t = time.time()
    for i in range(V.REJETS_MIN):                      # un flot sans le secret, adresses toutes différentes
        srv_v.compteurs.autorise("2001:db8:%x::1" % i, t, False)
    verifier("V2", visite("/g/mauvais", "203.0.113.9") == 429 and visite("/g/%s/etat.json" % secret, "198.51.100.1") == 200,
             "600 requêtes sans le secret depuis 600 adresses : elles seules sont refusées, le vrai visiteur passe")
    for i in range(V.PART_TRANCHE):                   # même /48 (IPv6), /64 tous différents, AVEC le secret
        srv_v.compteurs.autorise("2001:db8:aaaa:%x::1" % i, t, True)
    verifier("V3", visite("/g/%s/etat.json" % secret, "2001:db8:aaaa:ffff::1") == 429
             and visite("/g/%s/etat.json" % secret, "198.51.100.2") == 200,
             "une même tranche d'adresses ne prend qu'un quart du budget : les autres visiteurs passent")
    cpt = V._Compteurs()
    r6 = [cpt.autorise("2001:db8:1:2::%x" % i, t) for i in range(80)]
    verifier("V4", r6.count(True) == V.PAR_IP_MIN, "IPv6 : un visiteur est compté par /64 (%d requêtes/min)" % V.PAR_IP_MIN)
    unite = open(os.path.join(BASE, "systemd", "ydz-visiteur.service")).read()
    verifier("V5", "DynamicUser=yes" in unite, "config.json : droits inchangés (service en DynamicUser, voir rapport)")

    # ============================================================== G1-15 : nom d'un appareil dans les alertes
    vs = H.voisins
    alertes = []
    vs.alerte = lambda *a, **k: alertes.append(a)
    vs.connus["aa:bb:cc:dd:ee:01"] = {"ip": "192.168.1.66", "nom_perso": "",
                                      "nom_auto": "@everyone \u202eelif\u2066 <img src=x>\x07" + "z" * 100}
    vs._alerter(["aa:bb:cc:dd:ee:01"])
    texte = alertes[-1][2]
    verifier("N1", "@" not in texte and "\u202e" not in texte and "\u2066" not in texte and "<" not in texte
             and "\x07" not in texte and len(texte) < 120, "alerte « nouvel appareil » : nom nettoyé et borné", texte)
    verifier("N2", voisinsmod.joli_nom("iPhone-de-Justin.home") == "iPhone de Justin",
             "témoin : un nom ordinaire reste lisible")

    # ============================================================== G1-16 : en-têtes
    _, _, ent = http("GET", "/api/ping")
    _, _, ent_s = http("GET", "/")
    pp = ent.get("Permissions-Policy", "")
    verifier("H1", ent.get("Cross-Origin-Resource-Policy") == "same-origin" and "camera=()" in pp
             and "clipboard" not in pp and ent_s.get("Cross-Origin-Resource-Policy") == "same-origin",
             "Cross-Origin-Resource-Policy et Permissions-Policy (presse-papiers laissé au cadre du terminal)", pp)

    # ============================================================== G2-03 : badge USB
    bons = ["/dev/ttyACM0", "/dev/ttyACM12", "/dev/ttyACM999"]
    mauvais = ["/dev/ttyACM", "/dev/ttyACM1000", "/dev/ttyACM0\n", "/dev/ttyACM0 --x", "--help", "/dev/ttyUSB0",
               "/dev/sda", "/dev/ttyACM0/../sda", "", None]
    verifier("B1", all(badgemod.port_flashable(p) for p in bons) and not any(badgemod.port_flashable(p) for p in mauvais),
             "nom de port du badge validé strictement")
    src_cli = open(os.path.join(BASE, "lib", "ydz", "cli.py")).read()
    verifier("B2", src_cli.index("badgemod.port_flashable(port)") < src_cli.index('subprocess.call(["bash", flash, port])'),
             "la CLI valide le port avant de lancer le script de programmation")

    # ============================================================== CLI : message clair sans sudo
    from ydz import cli as climod
    api = climod.Api(PORT)
    api.hdr = {}
    try:
        api.get("/api/ventilo")
        msg = ""
    except SystemExit:
        msg = "sortie"
    api.hdr = dict(RACINE)
    v = api.get("/api/ventilo")
    verifier("T1", msg == "sortie" and "mode_nom" in v, "CLI : sans jeton, message « relance avec sudo » ; avec sudo, l'état du ventilateur")
finally:
    for x in srvs:
        try:
            x.shutdown()
            x.server_close()
        except Exception:
            pass
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

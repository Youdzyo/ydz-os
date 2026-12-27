"""Serveur HTTP (bibliothèque standard) : API JSON, événements SSE, fichiers
statiques de l'interface (port web du hub uniquement).

1.0.15 (sécurité) :
  - Content-Security-Policy stricte + X-Content-Type-Options, Referrer-Policy, X-Frame-Options sur chaque réponse ;
  - l'en-tête Host doit désigner ce Pi (sinon 421) : plus de « DNS rebinding » ;
  - X-Forwarded-For n'est cru que sur l'écoute dédiée au relais `tailscale serve` (127.0.0.1:PORT_RELAIS) ;
  - l'accès et la taille sont vérifiés AVANT de lire le corps d'un paquet (40 Mo), un délai par connexion coupe
    les connexions traînantes (slowloris), et le nombre de connexions simultanées est borné.

1.0.61 (raccourcis Siri, voir raccourcis.py) : sur /api/raccourci/<action>, AVANT de lire le corps (2 Ko au plus) :
  aucun en-tête Origin (un navigateur n'a rien à faire là), aucune chaîne de requête (le jeton ne va jamais dans
  l'adresse), un seul en-tête Authorization, puis le contrôle du jeton (Raccourcis.controler). Le cookie de session n'est
  jamais lu pour ces routes ; le jeton n'est accepté nulle part ailleurs (ce n'est pas une session). Réponse en
  text/plain si l'appelant le demande (Accept), pour que Siri lise la phrase telle quelle.

1.0.49 (audit G1-06, G1-16) :
  - échéance GLOBALE de 10 s pour recevoir la ligne de requête et tous les en-têtes (un octet de temps en temps ne
    suffit plus à garder une connexion) ; la même échéance ferme une connexion keep-alive inactive. Le corps garde
    son échéance (DELAI_CORPS), le flux d'événements n'est pas concerné (ses en-têtes sont déjà reçus) ;
  - 8 connexions au plus par adresse, et des places réservées à 127.0.0.1 (écran de la tour, CLI) : le réseau
    saturé ne peut plus les priver de réponse ;
  - en-têtes Cross-Origin-Resource-Policy et Permissions-Policy.
"""
import json
import mimetypes
import os
import queue
import re
import socket
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, urlsplit

from . import auth as authmod
from .connexions import appareil_de, infos as infos_connexion
from .ecarts import BATTEMENT_S, Suivi
from .core import ApiError
from .photos import Fichier, MAX_VIGNETTE

MAX_BODY = 64 * 1024
MAX_PAQUET = 40 * 1024 * 1024          # paquets de mise à jour (.zip), route /api/maj/paquet
ROUTE_PAQUET = "/api/maj/paquet"
MAX_PHOTO = 12 * 1024 * 1024           # 1.0.60 : une photo du cadre (route /api/photos), voir photos.py
ROUTE_PHOTOS = "/api/photos"
RE_VIGNETTE = re.compile(r"/api/photos/[0-9a-f]{32}/vignette")     # 1.0.65 : corps brut aussi (60 Ko au plus)
ROUTE_RACCOURCI = "/api/raccourci/"    # 1.0.61 : appels des raccourcis Siri (jeton par raccourci)
MAX_RACCOURCI = 2048                   # corps d'un appel de raccourci (raccourcis.CORPS_MAX)
ROUTE_CONFIG = "/api/configuration"    # 1.0.73 : lire un fichier de configuration (preuve forte AVANT de lire un corps de plus de 64 Ko)
MAX_CONFIG = 512 * 1024
MAX_CONNEXIONS = 64                    # connexions traitées en même temps (le reste attend un peu, puis 503)
MAX_PAR_IP = 8                         # connexions ouvertes par adresse (1.0.49 : 16 -> 8)
MAX_PAR_IP_LOCAL = 24                  # 127.0.0.1 : l'écran (Chromium ouvre jusqu'à 6 connexions + le flux), la CLI, et,
                                       # sur l'écoute du relais, TOUS les visiteurs relayés par tailscaled
PLACES_LOCALES = 8                     # 1.0.49 : places des 64 que seul 127.0.0.1 peut prendre
DELAI_CORPS = 20.0                     # secondes pour recevoir le corps d'une requête (anti-slowloris)
DELAI_ENTETES = 10.0                   # 1.0.49 : ligne de requête + en-têtes (et attente en keep-alive), en tout
# Content-Security-Policy : l'interface n'a ni script ni gestionnaire en ligne (tout est dans des fichiers .js
# chargés depuis la même origine). Les styles en ligne (largeur des jauges…) sont permis. Le terminal (ttyd,
# port 7681) est affiché dans un cadre.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; frame-src 'self' http://*:7681 https://*:7681; "
       "object-src 'none'; base-uri 'none'; frame-ancestors 'self'; form-action 'self'")
RE_HOTE_CSP = __import__("re").compile(r"^(?:[a-z0-9-]{1,63}\.)*[a-z0-9-]{1,63}$|^\[[0-9a-f:.]{2,45}\]$")


def csp_pour(host):
    """1.0.49 (G3-08) : le cadre du terminal (ttyd, port 7681) n'est permis que sur l'HÔTE de la requête (celui que
    l'interface utilise pour construire l'adresse du terminal), plus sur n'importe quel hôte. Hôte absent ou
    inattendu : aucun cadre extérieur."""
    h = authmod.hote(host)
    if h and ":" in h:
        h = "[%s]" % h                                   # IPv6
    if not h or not RE_HOTE_CSP.match(h):
        return CSP.replace(" http://*:7681 https://*:7681", "")
    return CSP.replace("http://*:7681 https://*:7681", "http://%s:7681 https://%s:7681" % (h, h))


# 1.0.25 : frame-ancestors 'self' + X-Frame-Options SAMEORIGIN autorisent l'AUTO-encadrement même origine
# (aperçu « Voir l'écran de la tour » : un iframe /?affichage=1 dans l'appli) tout en bloquant toujours
# l'encadrement par un site tiers (protection anti-clickjacking conservée).
# 1.0.49 (G1-16) : aucune fonction sensible du navigateur n'est utilisée (la musique passe par Web Audio, qui n'en
# demande aucune). Le presse-papiers n'est PAS listé : le cadre du terminal (ttyd, autre port donc autre origine) le
# reçoit par allow="clipboard-read; clipboard-write", ce qu'une liste (self) interdirait. Plein écran et lecture
# automatique non plus (aperçu de l'écran, musique de la tour).
PERMISSIONS = ("camera=(), microphone=(), geolocation=(), usb=(), serial=(), hid=(), bluetooth=(), midi=(), "
               "payment=(), display-capture=(), magnetometer=(), gyroscope=(), accelerometer=()")
ENTETES_SECU = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "SAMEORIGIN", "Content-Security-Policy": CSP,
                "Cross-Origin-Resource-Policy": "same-origin", "Permissions-Policy": PERMISSIONS}
PLACEHOLDER = ("<!doctype html><meta charset=utf-8><title>YDZ OS</title>"
               "<body style='background:#000;color:#d9713f;font:20px sans-serif;padding:40px'>"
               "YDZ OS fonctionne. L'interface n'est pas encore installée (dossier ui/ vide).<br>"
               "<a style='color:#fff' href='/api/etat'>/api/etat</a></body>").encode()
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/manifest+json", ".webmanifest")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ydzd"
    sys_version = ""
    timeout = 30

    def log_message(self, fmt, *args):      # pas de journal par requête (carte SD)
        pass

    # --- 1.0.49 (G1-06) : échéance globale des en-têtes ---------------------------------------------
    def handle_one_request(self):
        """Chaque requête (et chaque attente en keep-alive) a DELAI_ENTETES secondes, en tout, pour envoyer sa ligne de
        requête et ses en-têtes ; passé ce délai, la veille du serveur coupe la connexion."""
        self.server.surveiller(self, time.monotonic() + DELAI_ENTETES)
        try:
            BaseHTTPRequestHandler.handle_one_request(self)
        finally:
            self.server.oublier(self)
            if getattr(self, "_corps_restant", False):       # A49-02 : même si aucune réponse n'est partie
                self.close_connection = True

    def parse_request(self):
        self._corps_restant = False
        ok = BaseHTTPRequestHandler.parse_request(self)      # lit aussi les en-têtes
        self.server.oublier(self)            # en-têtes reçus : le corps et le flux ont leurs propres règles
        if ok:
            self._corps_restant = self._corps_annonce()
        return ok

    # --- 1.0.49 (A49-02) : une réponse, puis plus rien, tant qu'un corps annoncé n'a pas été lu ------------------
    def _longueurs(self):
        return [v.strip() for v in (self.headers.get_all("Content-Length") or [])]

    def _corps_annonce(self):
        """Vrai si la requête annonce un corps : Transfer-Encoding, Content-Length en double, non nul ou illisible.
        Ce corps resterait dans la connexion et serait relu comme la requête SUIVANTE : derrière un relais qui partage
        ses connexions entre visiteurs, c'est la requête d'un autre. Tant qu'il n'est pas lu en entier, la réponse
        ferme la connexion (voir end_headers)."""
        if self._entetes_douteux():
            return True
        cl = self._longueurs()
        return len(cl) > 1 or (len(cl) == 1 and cl[0] != "0")

    @staticmethod
    def _longueur_nette(v):
        """Content-Length en chiffres seuls : « +0 », « -0 », vide ou « 0, 0 » se lisent différemment selon le relais."""
        return 0 < len(v) <= 12 and v.isascii() and v.isdigit()

    def _entetes_douteux(self):
        """A49-10 : Transfer-Encoding présent (même vide), ou ligne d'en-tête mal formée : Python cesse alors de lire
        les en-têtes, et un Content-Length placé après passerait inaperçu."""
        return "Transfer-Encoding" in self.headers or bool(getattr(self.headers, "defects", None))

    def _ambigu(self):
        """Longueur du corps que deux lecteurs pourraient comprendre différemment : jamais traitée."""
        cl = self._longueurs()
        return self._entetes_douteux() or len(cl) > 1 or (len(cl) == 1 and not self._longueur_nette(cl[0]))

    def end_headers(self):
        if getattr(self, "_corps_restant", False):
            self.send_header("Connection", "close")          # pose aussi close_connection
            self.close_connection = True
        BaseHTTPRequestHandler.end_headers(self)

    # --- en-têtes communs -------------------------------------------------------------
    def _secu(self):
        for k, v in ENTETES_SECU.items():
            if k == "Content-Security-Policy":
                v = csp_pour(self.headers.get("Host") if getattr(self, "headers", None) else None)
            self.send_header(k, v)

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            # 1.0.40 : « replace » — un demi-codet UTF-16 isolé dans une valeur (il ne s'encode pas en UTF-8) devient
            # « ? » au lieu de faire échouer toute la réponse.
            body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._secu()
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _relaye(self):
        """Vrai si la requête vient d'un relais (écoute dédiée au relais, ou en-têtes de relais présents)."""
        return bool(getattr(self.server, "relais", False)) or authmod.relaye(self.headers)

    def _hote_ok(self):
        """L'en-tête Host doit désigner ce Pi (anti « DNS rebinding »)."""
        node = self.server.node
        noms, dns = node.hotes_autorises()
        return authmod.hote_autorise(self.headers.get("Host"), noms, dns)

    def _ctx(self, raw, acces_connu=None):
        node = self.server.node
        pair = self.client_address[0]
        relais_fiable = bool(getattr(self.server, "relais", False))
        relaye = self._relaye()
        client = authmod.client_reel(pair, self.headers, relais=relais_fiable)
        tok = self.headers.get("X-YDZ-Jeton") or ""
        a = self.headers.get("Authorization") or ""
        if a.startswith("Bearer "):
            tok = a[7:].strip()
        sig = False
        if not node.hub:
            sig = authmod.verify_sig(node.state.get("cle_tour"), self.headers.get("X-YDZ-Sig"),
                                     self.command, node.name, self.path, raw, node.sys.now(), node.rejeu,
                                     getattr(node, "demarre", None))
        entete_local = self.headers.get("X-YDZ-Local")
        candidat = entete_local or self._cookie(node.local.COOKIE)
        local = node.local.trusted(pair, candidat) \
            and not node.net_only and not relaye and authmod.hote_local(self.headers)
        # 1.0.45 : « écran » = le navigateur de l'écran de la tour, reconnu à SA preuve (jeton dérivé du kiosque, ou
        # le cookie obtenu par billet). La simulation « ouverte » (127.0.0.1 cru sans jeton) ne le rend jamais vrai :
        # en essai, l'écran passe par le vrai chemin du kiosque (POST /api/ecran/billet puis /?billet=…).
        ecran = local and node.local.niveau(candidat) == "ecran"
        # 1.0.45 (P-01) : « racine » = le jeton MAÎTRE (root seul, CLI `sudo ydz`) dans l'en-tête X-YDZ-Local.
        # Jamais par cookie (le cookie est celui du navigateur du kiosque), jamais relayé, jamais en simulation ouverte.
        racine = local and node.local.racine(pair, entete_local)
        # identité du visiteur relayé : seulement sur l'écoute dédiée au relais. 1.0.49 (G1-10) : un programme local
        # qui joint cette écoute peut écrire l'en-tête : simple libellé du journal (« non vérifié »), nettoyé, borné.
        login = authmod.login_relais(self.headers.get("Tailscale-User-Login")) if relais_fiable else ""
        return {"client": client, "token": tok or None, "sig": bool(sig), "sig_nonce": sig or None,
                "local": local, "racine": bool(racine), "ecran": bool(ecran), "relaye": relaye,
                # 1.0.49 (A49-01) : « relais » = arrivé sur l'écoute dédiée au relais. « relaye » (en-têtes de relais
                # présents, que n'importe qui peut écrire) ne sert qu'à RESTREINDRE, jamais à choisir un budget.
                "relais": relais_fiable,
                "tailscale": authmod.est_tailscale(client), "tailscale_login": login or None,
                # 1.0.73 : genre d'appareil (liste fermée, connexions.py) et bon de double confirmation (bons.py)
                "appareil": appareil_de(self.headers.get("User-Agent")), "bon": self.headers.get("X-YDZ-Bon")}

    def _cookie(self, name):
        try:
            c = SimpleCookie(self.headers.get("Cookie") or "")
            return c[name].value if name in c else None
        except CookieError:
            return None

    def _api(self, raw=b""):
        node = self.server.node
        u = urlsplit(self.path)
        body = {}
        if (u.path in (ROUTE_PAQUET, ROUTE_PHOTOS) or RE_VIGNETTE.fullmatch(u.path)) and self.command == "POST":
            body = {"_brut": raw}             # zip ou photo brute : pas de JSON
        elif raw:
            try:
                body = json.loads(raw.decode("utf-8"))
                # Audit A40-05 : un demi-codet UTF-16 isolé (écrit échappé dans le JSON) ne s'encode pas en UTF-8 ;
                # on le refuse ici, pour toutes les routes, plutôt que de le laisser entrer dans l'état.
                json.dumps(body, ensure_ascii=False).encode("utf-8")
            except (ValueError, UnicodeDecodeError, UnicodeEncodeError, RecursionError):      # P-02 : JSON trop imbriqué
                return self._send(400, {"erreur": "Corps JSON illisible.", "code": "json"})
            if not isinstance(body, dict):
                return self._send(400, {"erreur": "Un objet JSON est attendu.", "code": "json"})
        ctx = self._ctx(raw)
        if u.path == "/api/events" and self.command == "GET":
            return self._sse(ctx)
        raccourci = u.path.startswith(ROUTE_RACCOURCI)
        if raccourci:
            # 1.0.61 : seule preuve de ces routes, l'autorisation posée par _raccourci_refuse (jeton contrôlé avant le
            # corps). Jamais la session : le jeton de session éventuel est retiré du contexte.
            ctx["token"] = None
            ctx["raccourci"] = getattr(self, "_autorisation", None) if self.command == "POST" else None
        code, data = node.dispatch(self.command, u.path, dict(parse_qsl(u.query)), body, ctx)
        if isinstance(data, Fichier):
            return self._send_fichier(data)
        if raccourci:
            return self._send_raccourci(code, data)
        self._send(code, data)

    def _veut_texte(self):
        a = (self.headers.get("Accept") or "").lower()
        return "text/plain" in a and "json" not in a

    def _send_raccourci(self, code, data):
        """1.0.61 : JSON {ok, texte} ; la phrase seule en text/plain si l'appelant le demande (Accept)."""
        if self._veut_texte() and isinstance(data, dict):
            t = data.get("texte") if isinstance(data.get("texte"), str) else data.get("erreur")
            return self._send(code, str(t or "").encode("utf-8", "replace"), "text/plain; charset=utf-8")
        self._send(code, data)

    def _send_fichier(self, f):
        """1.0.60 : réponse binaire (photo du cadre) : type fixé par le démon, nosniff, en-têtes de sécurité habituels
        (la CSP ne change pas : l'image est de la même origine)."""
        self.send_response(200)
        self.send_header("Content-Type", f.ctype)
        self.send_header("Content-Length", str(len(f.donnees)))
        self._secu()                          # porte déjà X-Content-Type-Options: nosniff
        for k, v in f.entetes.items():
            if k not in ENTETES_SECU:
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(f.donnees)

    def _sse(self, ctx):
        node = self.server.node
        if not node.hub:
            return self._send(404, {"erreur": "Ce nœud n'est pas le hub.", "code": "pas_hub"})
        # 1.0.15.1 : le flux temps réel porte le même instantané privé que /api/etat, donc il exige
        # le même accès « lecture » (écran local, signature du hub ou session PIN). Sans quoi un
        # invité anonyme — ou un visiteur relayé par Tailscale — lirait tout sans code et contournerait
        # l'écran de verrouillage. Une requête relayée sans session n'a ni « local » ni « sig » : refusée.
        try:
            node.check_access("lecture", ctx)
        except ApiError as ex:
            return self._send(ex.status, ex.body())
        # l'écran local / une session ont droit à 8 flux, les autres (signature) à 2 au plus
        session = None if ctx.get("local") or ctx.get("sig") else ctx.get("token")
        prioritaire = bool(ctx.get("local") or session)
        # 1.0.73 : les pages d'un téléphone ouvrent maintenant ce flux (voir api.js) : elles laissent toujours deux places à l'écran de la tour
        q = node.events.subscribe(prioritaire) if ctx.get("local") or node.events.listeners < node.events.MAX_CLIENTS - 2 else None
        if q is None:
            return self._send(503, {"erreur": "Trop d'écrans connectés en même temps.", "code": "occupe"})
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self._secu()
            self.end_headers()
            loin = bool(ctx.get("relaye") or ctx.get("tailscale"))
            etat = self._etat_pour(ctx, node.hub.snapshot(node.status()))
            self._event("etat", etat)
            # 1.0.73 : une page qui sait lire les écarts ne reçoit que ce qui change (ecarts.py). L'écran de la tour (EventSource, sur la machine même)
            # et les anciennes pages reçoivent toujours l'état entier : l'écran à chaque fois, les autres toutes les 3 secondes au plus.
            suivi = Suivi(etat, time.monotonic(), loin, node.sys.now) if session and self.headers.get("X-YDZ-Flux") == "ecarts" else None
            dit = time.monotonic()
            while not node.stop.is_set():
                if ctx.get("ecran"):
                    node.hub.ecran_vivant.signe_de_vie()          # 1.0.68 : la télécommande sait si l'écran est là
                # 1.0.73 : la session est revue avant CHAQUE envoi : verrouillée, expirée ou fermée de loin, le flux s'arrête aussitôt.
                # La regarder ne la prolonge pas.
                if session and not node.hub.auth.valid(session):
                    break
                try:
                    kind, data = q.get(timeout=min(2.0, suivi.delai(time.monotonic())) if suivi else 15)
                    if session and not node.hub.auth.valid(session):
                        break
                    if kind == "etat" and suivi:
                        suivi.nouveau(self._etat_pour(ctx, data))
                    elif kind == "etat" and session and time.monotonic() - dit < 3:
                        continue
                    elif kind != "etat" and node.hub.invites.concerne(ctx):
                        continue                                  # 1.0.68 : ni notification ni tâche pour les invités
                    else:
                        dit = time.monotonic() if kind == "etat" else dit
                        self._event(kind, self._etat_pour(ctx, data) if kind == "etat" else data)
                except queue.Empty:
                    if not suivi:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                if suivi:
                    mono = time.monotonic()
                    d = suivi.a_dire(mono)
                    if d:
                        self._event("ecart", d)
                    elif mono - suivi.signe >= BATTEMENT_S:
                        suivi.signe = mono
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
        except (OSError, ValueError):
            pass
        finally:
            node.events.unsubscribe(q)

    def _etat_pour(self, ctx, etat):
        """1.0.65 (A65-03f) : le flux porte le même état que /api/etat : même réduction pour l'écran sans code."""
        return self.server.node.hub.pour_ecran(etat, ctx)

    def _event(self, kind, data):
        self.wfile.write(("event: %s\ndata: %s\n\n" % (
            kind, json.dumps(data, ensure_ascii=False, separators=(",", ":")))).encode("utf-8", "replace"))
        self.wfile.flush()

    def _ticket(self):
        """/?billet=… : échange un billet à usage unique contre le cookie du kiosque, puis revient à /."""
        node = self.server.node
        q = parse_qs(urlsplit(self.path).query)
        self.send_response(302)
        if authmod.is_local(self.client_address[0]) and not self._relaye() \
                and node.local.redeem((q.get("billet") or [""])[0]):
            # 1.0.15 : le cookie n'est plus le jeton maître mais une valeur dérivée (fuite = pas le jeton CLI)
            self.send_header("Set-Cookie", "%s=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=315360000"
                             % (node.local.COOKIE, node.local.cookie_valeur))
        # on garde le mode d'affichage demandé par le kiosque (?affichage=1)
        self.send_header("Location", "/?affichage=1" if (q.get("affichage") or [""])[0] == "1" else "/")
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self._secu()
        self.end_headers()

    def _static(self):
        if "billet=" in urlsplit(self.path).query and urlsplit(self.path).path == "/":
            return self._ticket()
        root = os.path.realpath(self.server.ui_dir)
        rel = urlsplit(self.path).path.lstrip("/") or "index.html"
        full = os.path.realpath(os.path.join(root, rel))
        if not (full == root or full.startswith(root + os.sep)):
            return self._send(403, {"erreur": "Chemin refusé.", "code": "chemin"})
        if os.path.isdir(full):
            full = os.path.join(full, "index.html")
        if not os.path.isfile(full):
            if "." in os.path.basename(rel) and rel != "index.html":
                return self._send(404, {"erreur": "Fichier introuvable.", "code": "inconnu"})
            full = os.path.join(root, "index.html")       # routes de l'interface
            if not os.path.isfile(full):
                return self._send(200, PLACEHOLDER, "text/html; charset=utf-8")
        try:
            with open(full, "rb") as f:
                data = f.read()
        except OSError:
            return self._send(404, {"erreur": "Fichier introuvable.", "code": "inconnu"})
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        long = full.endswith((".woff2", ".png", ".jpg", ".webp"))
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=86400" if long else "no-cache")
        self._secu()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def finish(self):
        try:
            BaseHTTPRequestHandler.finish(self)
        except OSError:                      # client parti (SSE fermé, onglet quitté)
            pass

    # --- garde commune (Host) ---------------------------------------------------------
    def _garde(self):
        if not self._hote_ok():
            self._send(421, {"erreur": "Cette adresse ne correspond pas à la tour.", "code": "hote"})
            self.close_connection = True
            return False
        return True

    def do_GET(self):
        try:
            if not self._garde():
                return
            if self.path.startswith("/api/"):
                return self._api()
            if self.server.ui_dir:
                return self._static()
            self._send(404, {"erreur": "Ici, seule l'API répond (/api/status).", "code": "inconnu"})
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    do_HEAD = do_GET

    def _lire_corps(self, n):
        """Lit n octets avec un délai global (slowloris : un filet d'octets ne garde pas un fil éternellement)."""
        import time
        fin = time.monotonic() + DELAI_CORPS
        morceaux, lus = [], 0
        while lus < n:
            self.connection.settimeout(max(0.1, fin - time.monotonic()))
            try:
                b = self.rfile.read(min(262144, n - lus))
            except (OSError, ValueError):
                return None
            if not b:
                return None
            morceaux.append(b)
            lus += len(b)
            if time.monotonic() > fin:
                return None
        return b"".join(morceaux)

    def do_POST(self):
        self._autorisation = None            # 1.0.61 : jamais celle d'une requête précédente (keep-alive)
        try:
            if not self._garde():
                return
            if self._ambigu():               # A49-02 : Transfer-Encoding ou Content-Length en double
                self.close_connection = True
                return self._send(400, {"erreur": "Requête refusée : longueur du corps ambiguë.", "code": "corps"})
            if not self.path.startswith("/api/"):
                return self._send(404, {"erreur": "Route inconnue.", "code": "inconnu"})
            # une page d'un autre site ne doit pas pouvoir agir à la place de l'écran local
            origin = self.headers.get("Origin")
            # « Origin: null » (iframe isolée, page locale) est refusé aussi : c'est le cas d'une page piégée
            if origin and urlsplit(origin).netloc != (self.headers.get("Host") or "") \
                    and not self._origine_relayee(origin):
                return self._send(403, {"erreur": "Origine refusée.", "code": "origine"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            paquet = urlsplit(self.path).path == ROUTE_PAQUET
            photo = urlsplit(self.path).path == ROUTE_PHOTOS
            raccourci = urlsplit(self.path).path.startswith(ROUTE_RACCOURCI)
            # 1.0.61 : raccourci Siri : origine, adresse, taille et jeton contrôlés AVANT de lire le corps
            if raccourci:
                refus = self._raccourci_refuse(n)
                if refus:
                    self.close_connection = True
                    return self._send_raccourci(*refus)
            vignette = bool(RE_VIGNETTE.fullmatch(urlsplit(self.path).path))
            config = urlsplit(self.path).path == ROUTE_CONFIG and n > MAX_BODY
            limite = MAX_PAQUET if paquet else MAX_PHOTO if photo else MAX_VIGNETTE if vignette else MAX_CONFIG if config else MAX_BODY
            if n < 0 or n > limite:
                self.close_connection = True
                return self._send(413, {"erreur": "Photo trop lourde (12 Mo au plus)." if photo else
                                        "Vignette trop lourde (60 Ko au plus)." if vignette else "Requête trop grosse.",
                                        "code": "taille"})
            # 1.0.60 : une photo (12 Mo) : accès, preuve forte (si un code est choisi), débit par client, nombre de
            # photos et place restante vérifiés AVANT de lire le corps.
            if photo or vignette:
                refus = self._photo_refusee(n, vignette)
                if refus:
                    self.close_connection = True
                    return self._send(*refus)
            # 1.0.15 (F-10) : pour un paquet (40 Mo), on vérifie l'accès AVANT de lire le corps.
            # 1.0.45 (P-01) : un paquet peut contenir un apres.sh lancé en root : l'écran local seul ne suffit plus,
            # il faut une session ouverte par le code PIN (ou la CLI root). Le corps n'est jamais lu sans elle.
            if paquet and not self._paquet_autorise():
                self.close_connection = True
                node = self.server.node
                from .node import refus_preuve_forte
                code, corps = refus_preuve_forte(node, "installer un paquet")
                return self._send(code, corps)
            if config and n <= limite and not self._config_autorisee():
                self.close_connection = True
                from .node import refus_preuve_forte
                code, corps = refus_preuve_forte(self.server.node, "importer une configuration")
                return self._send(code, corps)
            corps = self._lire_corps(n) if n else b""
            if corps is None:
                self.close_connection = True
                return self._send(408, {"erreur": "Corps de requête incomplet.", "code": "delai"})
            self._corps_restant = False      # corps lu en entier : la connexion peut resservir
            self._api(corps)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        finally:
            try:
                self.connection.settimeout(self.timeout)
            except OSError:
                pass

    def _raccourci_refuse(self, taille):
        """1.0.61 : (statut, corps) du refus d'un appel de raccourci, ou None (self._autorisation est alors posée)."""
        node = self.server.node
        u = urlsplit(self.path)
        texte = lambda m, c, **x: dict(x, erreur=m, code=c, ok=False, texte=m)      # noqa: E731
        if not node.hub:
            return 404, texte("Ce nœud n'est pas le hub.", "pas_hub")
        if self.headers.get("Origin") is not None:
            return 403, texte("Origine refusée : un raccourci ne s'appelle pas depuis une page web.", "origine")
        if u.query or "?" in self.path:
            return 400, texte("Rien après « ? » dans l'adresse d'un raccourci : le jeton va dans l'en-tête "
                              "Authorization, jamais dans l'adresse.", "adresse")
        action = u.path[len(ROUTE_RACCOURCI):]
        from .raccourcis import ACTIONS
        if action not in ACTIONS:
            return 404, texte("Action de raccourci inconnue.", "inconnu")
        if taille < 0 or taille > MAX_RACCOURCI:
            return 413, texte("Corps trop gros pour un raccourci (2 Ko au plus).", "taille")
        if len(self.headers.get_all("Authorization") or []) > 1:
            return 400, texte("Un seul en-tête Authorization, s'il te plaît.", "jeton")
        ctx = self._ctx(b"")
        try:
            self._autorisation = node.hub.raccourcis.controler(self.headers.get("Authorization"), action, ctx)
            node.hub.connexions.noter("jeton_usage", infos_connexion(ctx), nom=self._autorisation.nom)      # 1.0.73 : compté par heure
        except ApiError as ex:
            return ex.status, ex.body()
        return None

    def _photo_refusee(self, taille, vignette=False):
        """(statut, corps) du refus d'un envoi de photo (ou de sa vignette), ou None si le corps peut être lu."""
        node = self.server.node
        if not node.hub:
            return 404, {"erreur": "Ce nœud n'est pas le hub.", "code": "pas_hub"}
        ctx = self._ctx(b"")
        from .node import autoriser_envoi_photo, autoriser_vignette
        try:
            if vignette:                       # 1.0.65 : même preuve, sans repousser le verrou d'inactivité
                node.check_access("lecture", ctx)
                autoriser_vignette(node, ctx)
                node.hub.photos.debit(ctx.get("client") or "?", vignette=True)
                return None
            node.check_access("action", ctx)
            autoriser_envoi_photo(node, ctx)
            node.hub.photos.debit(ctx.get("client") or "?")
            node.hub.photos.place_avant(taille)
        except ApiError as ex:
            return ex.status, ex.body()
        return None

    def _paquet_autorise(self):
        """Preuve forte (session PIN valide, ou CLI root) : seule elle peut envoyer un paquet. Jamais un visiteur
        relayé. 1.0.45 (P-01) : l'écran local SEUL ne suffit plus (son compte n'est pas root)."""
        node = self.server.node
        if not node.hub:
            return False
        ctx = self._ctx(b"")
        if ctx.get("relaye"):
            return False
        from .node import preuve_forte
        return preuve_forte(node, ctx, activite=False)

    def _config_autorisee(self):
        """1.0.73 : un fichier de configuration se lit avec une session ouverte par le code (ou la CLI root), relayée ou non."""
        node = self.server.node
        from .node import preuve_forte
        return bool(node.hub) and preuve_forte(node, self._ctx(b""), activite=False)

    def _origine_relayee(self, origin):
        """Derrière tailscale serve (relais sur la machine), le navigateur parle à forge.tailXXXX.ts.net :
        l'origine est alors comparée à X-Forwarded-Host (qu'aucune page web ne peut fabriquer)."""
        if not (getattr(self.server, "relais", False) and authmod.is_local(self.client_address[0])):
            return False
        fh = (self.headers.get("X-Forwarded-Host") or "").split(",")[0].strip()
        u = urlsplit(origin)
        return bool(fh) and u.scheme == "https" and authmod.hote(u.netloc) == authmod.hote(fh) \
            and authmod.hote(fh).endswith(".ts.net")

    def do_OPTIONS(self):
        self._send(405, {"erreur": "Méthode non permise.", "code": "methode"})

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32

    def handle_error(self, request, client_address):
        import sys
        if isinstance(sys.exc_info()[1], (OSError, ValueError)):
            return                           # coupure réseau : rien à signaler
        ThreadingHTTPServer.handle_error(self, request, client_address)

    def __init__(self, addr, node, ui_dir=None, relais=False):
        ThreadingHTTPServer.__init__(self, addr, Handler)
        self.node, self.ui_dir, self.relais = node, ui_dir, relais
        self._par_ip = {}
        self._occupees = 0                   # connexions en cours (toutes adresses)
        self._lock = threading.Lock()
        self._echeances = {}                 # 1.0.49 : handler -> échéance (monotonic) de ses en-têtes
        self._veille = None

    # 1.0.15 : borne les connexions simultanées (globale et par IP) contre l'épuisement des fils.
    # 1.0.49 (G1-06) : 8 par adresse ; les PLACES_LOCALES dernières places ne sont données qu'à 127.0.0.1.
    def process_request(self, request, client_address):
        ip = client_address[0]
        local = authmod.is_local(ip)
        with self._lock:
            plafond = MAX_CONNEXIONS if local else MAX_CONNEXIONS - PLACES_LOCALES
            if self._occupees >= plafond or self._par_ip.get(ip, 0) >= (MAX_PAR_IP_LOCAL if local else MAX_PAR_IP):
                refus = True
            else:
                refus = False
                self._occupees += 1
                self._par_ip[ip] = self._par_ip.get(ip, 0) + 1
        if refus:
            self._refuser(request)
            return
        ThreadingHTTPServer.process_request(self, request, client_address)

    # --- 1.0.49 (G1-06) : veille des échéances d'en-têtes (un seul fil pour tout le serveur) ----------------
    def surveiller(self, handler, echeance):
        with self._lock:
            self._echeances[handler] = echeance
            if self._veille is None:
                self._veille = threading.Thread(target=self._veiller, name="ydz-http-veille", daemon=True)
                self._veille.start()

    def oublier(self, handler):
        with self._lock:
            self._echeances.pop(handler, None)

    def _veiller(self):
        while True:
            time.sleep(0.5)
            now = time.monotonic()
            with self._lock:
                expires = [h for h, e in self._echeances.items() if e <= now]
                for h in expires:
                    self._echeances.pop(h, None)
            for h in expires:
                h.close_connection = True
                try:
                    h.connection.shutdown(socket.SHUT_RDWR)      # la lecture en cours rend « fin de flux »
                except OSError:
                    pass

    def finish_request(self, request, client_address):
        try:
            ThreadingHTTPServer.finish_request(self, request, client_address)
        finally:
            ip = client_address[0]
            with self._lock:
                n = self._par_ip.get(ip, 0) - 1
                if n > 0:
                    self._par_ip[ip] = n
                else:
                    self._par_ip.pop(ip, None)
                self._occupees -= 1

    def _refuser(self, request):
        try:
            request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n"
                            b"Connection: close\r\n\r\n")
        except OSError:
            pass
        try:
            self.shutdown_request(request)
        except OSError:
            pass

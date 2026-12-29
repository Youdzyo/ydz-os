#!/usr/bin/env python3
"""Régression 1.0.73 — home lab et sécurité : lab.py, sondes.py, bilan.py, connexions.py, bons.py, codes_invites.py, transfert.py.

    python3 securite/regression/1.0.73-lab.py [dossier src] [--tableau]

Démon simulé EN MÉMOIRE (horloge fausse), ports libres de 127.0.0.1 seulement, aucune requête vers Internet, jamais ydzd --sim. Sections :
  D rien par défaut, 48 h simulées ;  T tableau route × appelant, en vrai HTTP ;  L tous les Pi ;  W Pi qui décroche ;  M carte de la maison ;
  S sondes ;  B bilan ;  J journal des connexions ;  V verrouillage ;  C double confirmation ;  I code d'invité ;  X export et import ;
  E page d'état des visiteurs ;  K flux d'événements.
`--tableau` écrit le tableau route × appelant en Markdown (codes HTTP obtenus).
"""
import copy
import http.client
import json
import os
import re
import socket
import socketserver
import sys
import tempfile
import threading
import time

os.environ["TZ"] = "Europe/Paris"
time.tzset()
ICI = os.path.dirname(os.path.abspath(__file__))
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
SRC = os.path.abspath(ARGS[0] if ARGS else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="ydz-1073-")

from ydz import auth as authmod          # noqa: E402
from ydz import bilan as BI              # noqa: E402
from ydz import codes_invites as CI      # noqa: E402
from ydz import config                   # noqa: E402
from ydz import connexions as CO         # noqa: E402
from ydz import ecarts as EC             # noqa: E402
from ydz import lab as LA                # noqa: E402
from ydz import majydz                   # noqa: E402
from ydz import mondes                   # noqa: E402
from ydz import photos                   # noqa: E402
from ydz import sauvegarde               # noqa: E402
from ydz import sondes as SO             # noqa: E402
from ydz import sysapi                   # noqa: E402
from ydz import transfert as TR          # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.bons import ACTIONS             # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import ROUTES, Node        # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

majydz.DOSSIER, sauvegarde.DOSSIER_TMP, photos.DOSSIER, mondes.DOSSIER = (TMP + x for x in ("/maj", "/sv", "/photos", "/mondes"))
visiteur.DOSSIER_PUBLIC = TMP + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = TMP + "/public/etat.json", TMP + "/public/config.json"
PIN, J, PHRASE = "482915", 86400, "cheval orange fenêtre 12"
echecs, bons = [], [0]


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, "" if ok or detail == "" else " — " + str(detail)[:1400]), flush=True)
    if ok:
        bons[0] += 1
    else:
        echecs.append(ident)


class Essai:
    """Une tour neuve, son horloge fausse, et de quoi lui parler comme un téléphone, l'écran, un invité."""

    def __init__(self, pin=True, fichiers=None, t=None):
        s = self.s = SimSystem("forge", SRC)
        s.t, s.m = t or float(time.mktime((2026, 12, 9, 12, 0, 0, 0, 0, -1))), 5000.0
        s.now, s.monotonic = (lambda: s.t), (lambda: s.m)
        s.files.update(fichiers or {})
        self.ecrits, self.lances, self.noms = [], [], []
        w, a, r = s.write, s.append, s.run
        s.write = lambda p, d, mode=None: (self.ecrits.append((p, mode)), w(p, d, mode))[1]
        s.append = lambda p, d, mode=None: (self.ecrits.append((p, mode)), a(p, d, mode))[1]
        s.run = lambda argv, *x, **k: (self.lances.append(list(argv)), r(argv, *x, **k))[1]
        n = self.n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), SRC, sync_tasks=True)
        n.collector.refresh_docker()
        n._raw = n.collector.collect()
        n.local.open = False
        self.h, self.dits = n.hub, []
        self.h.notifs.reglages()
        self.h.relais.append(self.dits.append)
        self.sess = self.ecran("POST", "/api/auth/pin", {"pin": PIN}) and self.ouvrir() if pin else None

    def req(self, m, chemin, b=None, **ctx):
        c = {"client": "192.168.1.40", "appareil": "iPhone"}
        c.update(ctx)
        return self.n.dispatch(m, chemin, {}, b, c)

    def ecran(self, m, chemin, b=None, **c):
        return self.req(m, chemin, b, local=True, **c)

    def ouvrir(self, **c):
        return self.req("POST", "/api/auth/connexion", {"pin": PIN}, **c)[1].get("jeton")

    def tel(self, m, chemin, b=None, **c):
        if "token" not in c and not self.h.auth.valid(self.sess):      # verrouillé pendant une avance de l'horloge : le code est retapé
            self.sess = self.ouvrir()
        return self.req(m, chemin, b, token=c.pop("token", self.sess), **c)

    def deux(self, chemin, b, **c):
        r = self.tel("POST", chemin, b, **c)
        return self.tel("POST", chemin, b, bon=r[1]["bon"], **c) if r[0] == 428 else r

    def avance(self, sec, pas=None):
        fin = self.s.m + sec
        while self.s.m < fin:
            p = min(pas or sec, fin - self.s.m)
            self.s.t += p
            self.s.m += p
            self.tick()

    def regarder(self, sec):
        """Le temps passe, la page de la session reste à l'écran : elle donne signe de vie toutes les minutes, sans geste."""
        while sec > 0:
            self.avance(min(60, sec))
            sec -= 60
            self.req("GET", "/api/auth", None, token=self.sess)

    def tick(self):
        h = self.h
        h.auth.purger(), h.codes_invites.tick(), h.connexions.tick(), h.sondes.tick()

    def inviter(self, droits=CI.IDS_DROITS, duree="1h", nom="Sam"):
        return self.tel("POST", "/api/codes-invites", {"action": "creer", "nom": nom, "duree": duree, "droits": list(droits)})[1]

    def entrer(self, code, client="192.168.1.60", **c):
        return self.req("POST", "/api/invite/connexion", {"code": code}, client=client, **c)

    def inv(self, jeton, m="GET", chemin="etat", b=None, **c):
        return self.req(m, "/api/invite/" + chemin, b, token=jeton, client="192.168.1.60", **c)


def refus(fn, *a):
    try:
        fn(*a)
        return False
    except ApiError as ex:
        return ex.status == 400


def port_libre():
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


# ===================================================================================================== D. rien par défaut
def section_defaut():
    e = Essai()
    h = e.h
    sondes_faites, resolus = [], []
    e.s.sonde = lambda *a: sondes_faites.append(a)
    h.sondes.reel, h.sondes.fil = True, lambda f: f()
    vrai = e.s.resolve
    e.s.resolve = lambda x: (resolus.append(x), vrai(x))[1]
    etat0 = copy.deepcopy(e.n.state.d)
    e.ecrits.clear(), e.lances.clear(), e.dits.clear()
    for _ in range(48 * 60 * 2):                              # 48 h, un tour toutes les 30 s ; l'écran ne fait rien
        e.s.t += 30
        e.s.m += 30
        e.tick()
        h.decroche.observer(h.nodes({"nom": "forge", "role": "forge"}))
    ecrits = [p for p, _ in e.ecrits]
    verifier("D1", not sondes_faites and not resolus and not e.dits, "48 h sans rien régler : aucune sonde, aucun nom résolu, aucune notification", (sondes_faites, resolus, e.dits))
    verifier("D2", ecrits == [CO.FICHIER], "48 h au repos : une seule écriture, la fin de la session restée ouverte (journal des connexions)", ecrits)
    verifier("D3", not e.lances and e.n.state.d == etat0, "48 h au repos : aucune commande lancée, l'état n'a pas changé", e.lances)
    t = h.notifs.reglages()["types"]
    verifier("D4", t["sonde"] is False and t["wifi_noeud"] is False, "les deux alertes nouvelles sont décochées")
    neuf = Essai()
    verifier("D5", neuf.tel("GET", "/api/auth")[1].get("verrou", neuf.h.auth.verrou())["inactivite_min"] == 15 and neuf.h.auth.verrou()["inactivite_min"] == 15, "verrouillage automatique : 15 minutes, comme avant", neuf.h.auth.verrou())
    a = {x["id"]: x["actif"] for x in neuf.tel("GET", "/api/confirmations")[1]["actions"]}
    verifier("D6", not any(a[i] for i in ("alimentation", "app_retirer", "pc_eteindre", "version_avant")) and all(a[x[0]] for x in ACTIONS if x[2]), "confirmation : allumée pour ce qui efface, éteinte pour le reste", a)
    verifier("D7", neuf.tel("GET", "/api/sondes")[1]["cibles"] == [] and neuf.tel("GET", "/api/codes-invites")[1]["codes"] == [] and neuf.tel("GET", "/api/pieces")[1]["pieces"] == []
             and visiteur.page_reglages(neuf.n.state) == visiteur.PAGE_DEFAUT, "ni cible, ni code d'invité, ni pièce, ni page d'état")
    st = json.dumps(neuf.tel("GET", "/api/etat")[1])
    verifier("D8", not any('"%s"' % k in st for k in ("pieces", "sondes", "bilan", "connexions", "codes_invites", "confirmations")), "l'état périodique n'a aucun bloc nouveau")
    # une tour d'avant : ses réglages restent, à l'octet près, après le démarrage de la nouvelle version
    avant = {"verrou": {"inactivite_min": 30, "arriere_min": 5}, "routines": {"liste": [], "autos": [], "suspendu": False}, "notifications": {"types": {"pin": True}}}
    v = Essai(pin=False)
    v.n.state.set_plusieurs(copy.deepcopy(avant))
    v.avance(3600, 30)
    verifier("D9", all(v.n.state.get(k) == x for k, x in avant.items() if k != "notifications") and v.n.state.get("notifications")["types"]["pin"] is True and v.h.auth.verrou()["inactivite_min"] == 30, "réglages d'une version d'avant : inchangés", v.n.state.d)


# ===================================================================================================== T. qui peut quoi, en vrai HTTP
COLONNES = ("rien", "sans code", "session", "écran", "écran + code", "invité", "mode Invités", "jeton Siri", "Pi pair", "relais", "relais + code")
MESURE = [
    # (méthode, route, corps, libellé, codes attendus dans l'ordre de COLONNES). « 428 » : droit accordé, second geste demandé.
    ("GET", "/api/labo", None, "", (401, 403, 200, 200, 200, 401, 403, 401, 401, 401, 200)),
    ("GET", "/api/pieces", None, "", (401, 403, 200, 200, 200, 401, 403, 401, 401, 401, 200)),
    ("POST", "/api/pieces", {"action": "ordre", "ids": []}, "ranger", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
    ("GET", "/api/sondes", None, "", (401, 403, 200, 200, 200, 401, 403, 401, 401, 401, 200)),
    ("POST", "/api/sondes", {"action": "supprimer", "id": "00000000"}, "régler (404 : droit accordé, cible inconnue)", (401, 403, 404, 401, 404, 401, 403, 401, 401, 401, 404)),
    ("GET", "/api/bilan", None, "", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
    ("GET", "/api/connexions", None, "", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
    ("POST", "/api/connexions", {"action": "fermer", "id": "00000000"}, "fermer (404 : droit accordé, session inconnue)", (401, 403, 404, 401, 404, 401, 403, 401, 401, 401, 404)),
    ("POST", "/api/connexions", {"action": "effacer"}, "effacer", (401, 403, 428, 401, 428, 401, 403, 401, 401, 401, 428)),
    ("GET", "/api/confirmations", None, "", (401, 403, 200, 200, 200, 401, 403, 401, 401, 401, 200)),
    ("POST", "/api/confirmations", {"id": "pc_eteindre", "actif": True}, "allumer", (401, 403, 200, 200, 200, 401, 403, 401, 401, 401, 200)),
    ("POST", "/api/confirmations", {"id": "pc_eteindre", "actif": False}, "éteindre", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
    ("GET", "/api/codes-invites", None, "", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
    ("POST", "/api/codes-invites", {"action": "revoquer", "id": "00000000"}, "créer, retirer (404 : droit accordé)", (401, 403, 404, 401, 404, 401, 403, 401, 401, 401, 404)),
    ("GET", "/api/configuration", None, "", (401, 403, 200, 200, 200, 401, 403, 401, 401, 401, 200)),
    ("POST", "/api/configuration", {"action": "exporter", "phrase": PHRASE, "sections": ["courses"]}, "exporter", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
    ("POST", "/api/configuration", {"action": "apercu", "fichier": "x", "phrase": PHRASE}, "aperçu (400 : droit accordé, faux fichier)", (401, 403, 400, 401, 400, 401, 403, 401, 401, 401, 400)),
    ("POST", "/api/configuration", {"action": "importer", "apercu": "x", "sections": ["courses"]}, "importer", (401, 403, 428, 401, 428, 401, 403, 401, 401, 401, 428)),
    ("POST", "/api/configuration", {"action": "annuler"}, "annuler un import", (401, 403, 428, 401, 428, 401, 403, 401, 401, 401, 428)),
    ("POST", "/api/visiteur", {"page": {"tour": False}}, "composer la page d'état", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
    ("POST", "/api/auth/verrou", {"inactivite_min": 0}, "verrou « jamais »", (401, 403, 200, 401, 200, 401, 403, 401, 401, 401, 200)),
    ("GET", "/api/invite/etat", None, "", (401, 401, 401, 401, 401, 200, 401, 401, 401, 401, 401)),
    ("POST", "/api/invite/action", {"action": "musique", "volume": 30}, "", (401, 401, 401, 401, 401, 200, 401, 401, 401, 401, 401)),
    ("POST", "/api/invite/connexion", {"code": "x"}, "entrer (401 : code faux, 403 : pas depuis l'écran)", (401, 401, 401, 403, 403, 401, 403, 401, 401, 401, 401)),
    ("GET", "/api/etat", None, "existante", (401, 403, 200, 200, 200, 401, 200, 401, 401, 401, 200)),
    ("GET", "/api/events", None, "existante (flux)", (401, 403, 200, 200, 200, 401, 200, 401, 401, 401, 200)),
]


def appeler(port, m, route, corps=None, en=None, brut=None):
    """(code, corps). La tour peut répondre puis raccrocher AVANT d'avoir lu un gros corps refusé : l'envoi est alors coupé, on lit sa réponse ; si
    la coupure a emporté la réponse, on redemande (cinq fois au plus)."""
    d = brut if brut is not None else b"" if corps is None else json.dumps(corps).encode()
    for reste in range(4, -1, -1):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        try:
            c.putrequest(m, route)
            for k, v in dict({"Content-Type": "application/json"}, **(en or {})).items():
                c.putheader(k, v)
            if m == "POST":
                c.putheader("Content-Length", str(len(d)))
            c.endheaders()
            try:
                if d:
                    c.send(d)
            except OSError:
                pass
            r = c.getresponse()
            if route == "/api/events" and r.status == 200:
                return 200, {}
            t = r.read()
            try:
                return r.status, json.loads(t or b"{}")
            except ValueError:
                return r.status, {}
        except (ConnectionError, http.client.BadStatusLine):
            if not reste:
                raise
        finally:
            c.close()


def section_acces():
    niveaux = {(m, rx.pattern.strip("^$")): (a, hub) for m, rx, a, hub, _ in ROUTES}
    mes = {k: v for k, v in niveaux.items() if LA_MIENNE.match(k[1])}
    attendu = {("GET", "/api/" + x): ("lecture", True) for x in ("labo", "pieces", "sondes", "bilan", "connexions", "confirmations", "codes-invites", "configuration")}
    attendu.update({("POST", "/api/" + x): ("action", True) for x in ("pieces", "sondes", "connexions", "confirmations", "codes-invites", "configuration")})
    attendu.update({("POST", "/api/invite/connexion"): ("libre", True), ("POST", "/api/invite/deconnexion"): ("invite", True), ("GET", "/api/invite/etat"): ("invite", True), ("POST", "/api/invite/action"): ("invite", True)})
    verifier("T0", mes == attendu, "chaque route nouvelle a son niveau ; quatre seulement pour un invité", {k: v for k, v in mes.items() if attendu.get(k) != v})
    e, nu, fete = Essai(), Essai(pin=False), Essai()
    for x in (e, nu, fete):
        x.s.now, x.s.monotonic = time.time, time.monotonic
    e.sess = e.ouvrir()
    ports = {}
    fete.sess = fete.ouvrir()
    fete.tel("POST", "/api/invites", {"duree": "2h"})
    for nom, x, relais in (("tour", e, False), ("relais", e, True), ("nue", nu, False), ("fete", fete, False)):
        ports[nom] = port_libre()
        serve(x.n, ports[nom], os.path.join(SRC, "ui"), host="127.0.0.1", tries=1, relais=relais)
    cle_ecran, cle_fete = ({"X-YDZ-Local": x.s.files[authmod.LocalToken.KIOSK_FILE].strip()} for x in (e, fete))
    bearer = lambda j: {"Authorization": "Bearer " + j}      # noqa: E731
    invite = e.entrer(e.inviter(duree="7j")["code"])[1]["jeton"]
    perms = [p[0] for p in __import__("ydz.raccourcis", fromlist=["x"]).PERMISSIONS if p[0] != "agents"]
    siri = e.h.raccourcis.creer({"nom": "n", "permissions": perms})["jeton"]
    loin = {"X-Forwarded-For": "100.101.102.103", "X-Forwarded-Proto": "https"}
    cle = e.n.state.get("cle_tour")
    lignes, faux = [], []
    for m, route, corps, libelle, veut in MESURE:
        obtenu = []
        for col in COLONNES:
            e.h.auth.limiter = authmod.RateLimiter(e.s)
            nu.h.auth.limiter = authmod.RateLimiter(nu.s)
            e.n.state.set("verrou", {"inactivite_min": 15, "arriere_min": 5})
            for d in (e.h.transfert, e.h.pieces, e.h.sondes, e.h.codes_invites):
                d.debit.vus.clear()
            brut = b"" if corps is None else json.dumps(corps).encode()
            en = {"rien": {}, "sans code": {}, "session": bearer(e.sess), "écran": cle_ecran, "écran + code": dict(cle_ecran, **bearer(e.sess)), "invité": bearer(invite),
                  "mode Invités": cle_fete, "jeton Siri": bearer(siri), "Pi pair": {"X-YDZ-Sig": authmod.sig_header(cle, m, e.n.name, route, time.time(), brut)},
                  "relais": loin, "relais + code": dict(loin, **bearer(e.sess))}[col]
            r = appeler(ports["nue" if col == "sans code" else "fete" if col == "mode Invités" else "relais" if col.startswith("relais") else "tour"], m, route, corps, en)
            obtenu.append(r[0])
        lignes.append((m, route, libelle, obtenu))
        mauvais = [(c, o, v) for c, o, v in zip(COLONNES, obtenu, veut) if o != v]
        faux += [(m, route, libelle) + x for x in mauvais]
        verifier("T%d" % len(lignes), not mauvais, "%s %s %s : les onze appelants" % (m, route, libelle), mauvais)
    if "--tableau" in sys.argv:
        print("\n| Route | " + " | ".join(COLONNES) + " |\n|---|" + "---|" * len(COLONNES))
        for m, route, libelle, o in lignes:
            print("| `%s %s` %s | %s |" % (m, route, libelle, " | ".join(map(str, o))))
        print()
    # le contexte signé fabriqué : seconde barrière
    p = [e.n._dispatch(m, r, {}, c or {}, {"sig": True, "client": "x"})[0] for m, r, c, _, _ in MESURE if LA_MIENNE.match(r) and r != "/api/invite/connexion"]
    verifier("T90", set(p) <= {401, 403}, "un ordre signé, même s'il arrivait jusque-là, est refusé par check_access", p)
    # un jeton d'invité sur TOUTES les routes de la tour (aucune ne s'ouvre, sauf les siennes et celles qui sont libres)
    ouvertes = []
    for m, rx, a, hub, _ in ROUTES:
        if a in ("libre", "invite"):
            continue
        x = exemple(rx.pattern)
        try:
            if not rx.match(x):
                raise AssertionError
            e.n.check_access(a, {"token": invite, "client": "192.168.1.60"}, x)
            ouvertes.append((m, x))
        except ApiError:
            pass
        except AssertionError:
            ouvertes.append((m, rx.pattern, "non essayée"))
    verifier("T91", not ouvertes, "le jeton d'un invité contre les %d routes protégées de la tour : aucune ne s'ouvre" % sum(r[2] not in ("libre", "invite") for r in ROUTES), ouvertes)
    libres = sorted({rx.pattern.strip("^$") for _, rx, a, _, _ in ROUTES if a == "libre"} & {x for x in (rx.pattern.strip("^$") for _, rx, a, _, _ in ROUTES) if LA_MIENNE.match(x)})
    verifier("T92", libres == ["/api/invite/connexion"], "une seule route nouvelle sans aucun droit : la porte des invités", libres)
    r = appeler(ports["tour"], "POST", "/api/invite/connexion", {"code": "1"}, {"Origin": "http://mechant.example"})
    verifier("T93", r[0] in (401, 403) and r[1].get("code") != "code_incorrect", "porte des invités, demande venue d'un autre site : refusée avant de regarder le code", r)
    gros = json.dumps({"action": "apercu", "phrase": PHRASE, "fichier": "x" * 100000}).encode()
    r = [appeler(ports["tour"], "POST", "/api/configuration", None, en, gros)[0] for en in ({}, cle_ecran, bearer(invite), bearer(e.sess))]
    x = appeler(ports["tour"], "POST", "/api/pieces", None, bearer(e.sess), gros)[0]
    verifier("T94", r == [401, 401, 401, 400] and x == 413, "un corps de plus de 64 Ko : seulement /api/configuration, et seulement avec le code", (r, x))
    r = appeler(ports["tour"], "POST", "/api/configuration", None, bearer(e.sess), b"{" + b" " * (513 * 1024) + b"}")[0]
    verifier("T95", r == 413, "au-delà de 512 Ko : refusé, même avec le code", r)
    # espace visiteurs : un autre serveur, qui ne connaît aucune route /api
    public = json.dumps(visiteur.etat_public(e.h))
    verifier("T96", not any(k in public for k in ("pieces", "sondes", "connexions", "invite", "192.168")), "page des jeux des visiteurs : rien de nouveau", public[:300])
    return e, ports


CLE_MODE_INVITES = __import__("ydz.invites", fromlist=["x"]).CLE
LA_MIENNE = re.compile(r"/api/(labo|pieces|sondes|bilan|connexions|confirmations|codes-invites|configuration|invite)(/|$)")


def exemple(motif):
    """Un chemin que ce motif accepte (motifs simples de ROUTES : premier choix, longueur minimale)."""
    from re import _parser as P

    def dire(l):
        out = ""
        for op, a in l:
            n = str(op)
            if n == "LITERAL":
                out += chr(a)
            elif n == "IN":
                g, v = a[0]
                out += chr(v if str(g) == "LITERAL" else v[0]) if str(g) != "NEGATE" else "a"
            elif n in ("MAX_REPEAT", "MIN_REPEAT"):
                out += dire(a[2]) * a[0]
            elif n == "SUBPATTERN":
                out += dire(a[3])
            elif n == "BRANCH":
                out += dire(a[1][0])
            elif n == "ANY":
                out += "a"
        return out
    return dire(P.parse(motif))


# ===================================================================================================== L. tous les Pi ; W. un Pi qui décroche ; M. la maison
def noeud(nom, **k):
    d = {"nom": nom, "nom_affiche": "Pi " + nom.capitalize(), "role": nom, "connu": True, "verifie": True, "en_ligne": True, "vu_il_y_a": 1, "etat": "ok", "alertes": [], "temp": 45.0, "cpu": 10.0,
         "ram": {"pct": 30.0, "total": 8 * 2 ** 30}, "disk": 40.0, "version": config.version(), "uptime": 90000, "apps": [{"id": "x", "etat": "actif"}, {"id": "y", "etat": "arrete"}], "reseau": {"iface": "wlan0"}}
    d.update(k)
    return d


def section_labo():
    e = Essai()
    faux = [noeud("forge"), noeud("vault", etat="warn", alertes=["Disque rempli à 87 %"], disk=87.0), noeud("pulse", en_ligne=False, vu_il_y_a=300), noeud("atlas", etat="crit", temp=84.0, alertes=["Trop chaud"]),
            noeud("vieux", version="1.0.1"), noeud("inconnu", connu=False)]
    e.h.nodes = lambda own: copy.deepcopy(faux)
    e.lances.clear()
    d = e.tel("GET", "/api/labo")[1]
    p = {x["nom"]: x for x in d["pis"]}
    verifier("L1", [x["nom"] for x in d["pis"]] == ["atlas", "pulse", "vault", "vieux", "forge"], "ce qui cloche en premier : critique, hors ligne, à surveiller, en retard, puis le reste", [x["nom"] for x in d["pis"]])
    verifier("L2", p["pulse"]["temp"] is None and p["pulse"]["alertes"] == ["Ne répond plus."] and p["pulse"]["vu_s"] == 300 and "inconnu" not in p, "un Pi muet n'affiche pas de vieilles mesures ; un Pi jamais vu n'apparaît pas", p["pulse"])
    verifier("L3", p["vault"]["disque"] == 87.0 and p["vault"]["apps"] == 2 and p["vault"]["apps_actives"] == 1 and p["vault"]["lien"] == "wifi" and p["vieux"]["retard"] and not p["forge"]["retard"], "disque, apps, lien, version en retard", p["vault"])
    verifier("L4", not e.lances, "aucune commande, aucune requête de plus", e.lances)
    menteur = noeud("vault", temp="chaud", cpu=float("inf"), ram="x", disk=-4, version="<b>9</b>", uptime=[], apps="x", alertes=[1, "A" * 900] + ["b"] * 40, etat="<i>", reseau=5)
    faux[:] = [noeud("forge"), menteur]
    c, d = e.tel("GET", "/api/labo")
    x = next(x for x in d["pis"] if x["nom"] == "vault") if c == 200 else {}
    verifier("L5", c == 200 and x["temp"] is x["cpu"] is x["ram"] is x["disque"] is x["version"] is x["uptime"] is None and len(x["alertes"]) <= 8 and max(map(len, x["alertes"])) <= 160 and x["etat"] == "warn", "un Pi qui raconte n'importe quoi : bornes et types refaits", (c, x))

    # ---- W
    def coupures(e, noms, fois, redemarre=False, ecart=300):
        for _ in range(fois):
            for ligne, up in ((False, 0), (True, 50), (True, 350)) if redemarre else ((False, 0), (True, 90000 + int(e.s.m))):
                l = [noeud("forge")] + [noeud(n, en_ligne=ligne or n not in noms, uptime=up) for n in ("vault", "pulse")]
                e.h.decroche.observer(l)
                e.s.t += ecart
                e.s.m += ecart
    def pret(coche=True):      # noqa: E306
        e = Essai()
        if coche:
            e.tel("POST", "/api/notifications", {"types": {"wifi_noeud": True}})
        coupures(e, (), 1)
        e.dits.clear(), e.ecrits.clear()
        return e
    e = pret(False)
    coupures(e, ("vault",), 6)
    verifier("W1", not e.dits and not e.ecrits and e.h.decroche.pertes("vault") >= 4, "décochée : comptée, mais ni message ni écriture", (e.dits, e.ecrits))
    e = pret()
    coupures(e, ("vault",), 3)
    a = len(e.dits)
    coupures(e, ("vault",), 1)
    b = len(e.dits)
    coupures(e, ("vault",), 60)                               # dix heures de plus
    verifier("W2", (a, b, len(e.dits)) == (0, 1, 1) and e.dits[0]["type"] == "wifi_noeud" and e.dits[0]["niveau"] == "info", "quatre pertes en une heure : un message, et un seul dans la journée", (a, b, [x["texte"] for x in e.dits]))
    e.s.t += J
    e.s.m += J
    coupures(e, ("vault",), 5)
    verifier("W3", len(e.dits) == 2, "le lendemain : de nouveau un message", len(e.dits))
    e = pret()
    coupures(e, ("vault",), 6, redemarre=True)
    verifier("W4", not e.dits, "un Pi qui redémarre ne « décroche » pas")
    e = pret()
    coupures(e, ("vault", "pulse"), 6)
    verifier("W5", not e.dits, "tous les Pi perdus ensemble : c'est le réseau de la tour, pas eux", [x["texte"] for x in e.dits])
    e = pret()
    coupures(e, ("vault",), 8, ecart=1200)
    verifier("W6", not e.dits, "des pertes espacées (moins de quatre par heure) : rien", [x["texte"] for x in e.dits])

    # ---- M
    e = Essai()
    mac = "02:00:00:aa:bb:01"
    e.h.voisins.liste = lambda: [{"mac": mac, "ip": "192.168.1.50", "nom": "Tablette", "connu": True, "moi": False, "en_ligne": True},
                                 {"mac": "02:00:00:aa:bb:02", "ip": "192.168.1.51", "nom": "Intrus", "connu": False, "moi": False, "en_ligne": True}]
    f = lambda **b: e.tel("POST", "/api/pieces", b)      # noqa: E731
    r = f(action="piece", nom="Salon", icone="tv")
    i = r[1]["pieces"][0]["id"]
    refs = {x["ref"] for x in r[1]["a_ranger"]}
    verifier("M1", r[0] == 200 and "mac:" + mac in refs and "pi:forge" in refs and not any("bb:02" in x for x in refs), "on range ses Pi et ses appareils reconnus ; un inconnu du réseau n'est pas proposé", refs)
    r = f(action="ranger", ref="mac:" + mac, piece=i)
    j2 = f(action="piece", nom="Bureau")[1]["pieces"][1]["id"]
    r2 = f(action="ranger", ref="mac:" + mac, piece=j2)[1]["pieces"]
    verifier("M2", r[1]["pieces"][0]["appareils"][0]["nom"] == "Tablette" and not r2[0]["appareils"] and len(r2[1]["appareils"]) == 1, "un appareil est dans une seule pièce", r2)
    mauvais = [f(action="piece", nom="x" * 25), f(action="piece", nom=""), f(action="piece", nom=5), f(action="piece", nom="A", icone="../x"), f(action="piece", nom="salon"), f(action="ranger", ref="mac:02:00:00:aa:bb:02", piece=i),
               f(action="ranger", ref="../../etc", piece=i), f(action="ranger", ref="pi:forge", piece="zz"), f(action="ordre", ids=[i]), f(action="ordre", ids=[i, i]), f(action="inconnue"), f(action="piece", nom="B", refs=["pi:forge"])]
    verifier("M3", all(x[0] in (400, 404, 409) for x in mauvais), "noms, icônes, références et ordres mal formés : refusés", [x[0] for x in mauvais])
    e.h.pieces.debit.vus.clear()
    for k in range(20):
        c, r = f(action="piece", nom="P%d" % k)
    verifier("M4", c == 409 and len(e.tel("GET", "/api/pieces")[1]["pieces"]) == LA.PIECES_MAX, "douze pièces au plus", c)
    x = f(action="piece", id=i, nom="<b>Salon</b>")
    verifier("M5", x[0] == 200, "un nom est un texte : gardé tel quel, l'interface l'échappe", x)
    verifier("M6", f(action="piece_supprimer", id=j2)[0] == 200 and "mac:" + mac in {x["ref"] for x in e.tel("GET", "/api/pieces")[1]["a_ranger"]}, "pièce supprimée : ses appareils redeviennent à ranger")


# ===================================================================================================== S. les sondes
class Serveur(threading.Thread):
    """Un petit serveur de 127.0.0.1 qui garde ce qu'on lui demande et répond ce qu'on veut."""

    def __init__(self, reponse, attendre=0.0):
        super().__init__(daemon=True)
        self.k = socket.socket()
        self.k.bind(("127.0.0.1", 0))
        self.k.listen(8)
        self.port, self.reponse, self.attendre, self.recu, self.n = self.k.getsockname()[1], reponse, attendre, b"", 0
        self.start()

    def run(self):
        while True:
            try:
                c, _ = self.k.accept()
            except OSError:
                return
            self.n += 1
            with c:
                try:
                    c.settimeout(3)
                    self.recu += c.recv(4096) if self.reponse is not None else b""
                    time.sleep(self.attendre)
                    c.sendall(self.reponse or b"")
                except OSError:
                    pass


def section_sondes():
    sonde = lambda *a, **k: sysapi.System.sonde(None, *a, **k)      # noqa: E731
    h = {"tls": False, "hote": "nas.local", "chemin": "/etat"}
    but = Serveur(b"HTTP/1.1 200 OK\r\n\r\n")
    redir = Serveur(b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:%d/secret\r\nContent-Length: 5\r\n\r\nsalut" % but.port)
    r = sonde("127.0.0.1", redir.port, h)
    verifier("S1", r[0] == 302 and redir.n == 1 and but.n == 0, "une redirection n'est jamais suivie", (r, but.n))
    q = redir.recu.decode()
    verifier("S2", q.startswith("HEAD /etat HTTP/1.1\r\nHost: nas.local:%d\r\n" % redir.port) and "Authorization" not in q and "Cookie" not in q, "une requête HEAD, sans rien de la tour", q)
    t0 = time.monotonic()
    lent = Serveur(b"HTTP/1.1 200 OK\r\n\r\n", attendre=2.5)
    r = sonde("127.0.0.1", lent.port, h, 0.4)
    verifier("S3", r is None and time.monotonic() - t0 < 1.5, "un serveur trop lent : abandonné au délai", (r, time.monotonic() - t0))
    r = [sonde("127.0.0.1", Serveur(x).port, h, 1.0) for x in (b"\x00" * 5000, b"SSH-2.0-x\r\n", b"HTTP/1.1 200" + b"A" * 9000)]
    verifier("S4", r == [None] * 3, "réponses qui ne sont pas du web : « ne répond pas », 1 Ko lu au plus", r)
    r = (sonde("127.0.0.1", Serveur(None).port), sonde("127.0.0.1", port_libre(), None, 1.0))
    verifier("S5", r[0][0] == 0 and r[1] is None, "TCP : ouvert ou fermé, sans rien envoyer", r)

    e = Essai()
    f = lambda **b: (e.h.sondes.debit.vus.clear(), e.tel("POST", "/api/sondes", dict({"action": "cible"}, **b)))[1]      # noqa: E731
    mauvais = {}
    for x in ("ftp://exemple.fr/", "file:///etc/passwd", "gopher://a.fr/", "http://exemple.fr/?q=1", "http://moi:secret@exemple.fr/", "http://exemple.fr/#a", "http://exemple.fr:0/", "http://exemple.fr:65000/", "http://exemple.fr:22222222/",
              "http://exemple.fr/a b", "http://exemple.fr/a\r\nX: y", "http://[::1]/", "http://ex\u200bemple.fr/", "http://-a.fr/", "http://a..fr/", "http://0x7f000001/", "http://2130706433/", "http://127.1/", "exemple.fr", "", 5, None, "http://" + "a" * 600, "http://exemple.fr/" + "a" * 300,
              "http://exemple.fr\\@mechant.fr/"):
        mauvais[str(x)[:40]] = f(nom="A", type="http", adresse=x)[0]
    for a, p in (("nas.local", 0), ("nas.local", 49152), ("nas.local", 65536), ("nas.local", "443"), ("nas.local", True), ("nas.local", None), ("nas local", 80), ("nas.local;id", 80), ("$(id)", 80), ("-oProxy", 80), ("../x", 80), ("256.1.1.1", 80), ("1.2.3", 80), ("é.fr", 80), (["a"], 80)):
        mauvais["%s:%s" % (a, p)] = f(nom="A", type="tcp", adresse=a, port=p)[0]
    for k, b in {"type": dict(type="udp"), "type2": dict(type="icmp"), "intervalle": dict(intervalle_min=1), "intervalle2": dict(intervalle_min=True), "intervalle3": dict(intervalle_min=5.0), "champ": dict(commande="x"), "actif": dict(actif=1), "nom": dict(nom="x" * 31), "nom2": dict(nom="")}.items():
        mauvais[k] = f(**dict(dict(nom="A", type="tcp", adresse="nas.local", port=80), **b))[0]
    verifier("S6", set(mauvais.values()) == {400} and not e.h.sondes.cibles(), "%d cibles mal formées (schéma, port, nom hostile, identifiants, paramètres) : toutes refusées" % len(mauvais), {k: v for k, v in mauvais.items() if v != 400})
    r = {x: SO.permise(x) for x in ("127.0.0.1", "127.9.9.9", "169.254.169.254", "0.0.0.0", "224.0.0.1", "255.255.255.255", "240.0.0.1", "::1", "x", "192.168.1.1", "10.0.0.2", "93.184.216.34")}
    verifier("S7", [k for k, v in r.items() if v] == ["192.168.1.1", "10.0.0.2", "93.184.216.34"], "adresse obtenue revérifiée : ni boucle locale, ni lien local, ni groupe, ni réservée", r)
    # le vrai déroulé, avec une sonde fabriquée
    faites, noms, rep = [], [], {}
    ip = {"nas.local": "192.168.1.30", "exemple.fr": "93.184.216.34", "piege.exemple.fr": "127.0.0.1"}
    e.s.resolve = lambda x: (noms.append(x), ip.get(x))[1]
    e.s.sonde = lambda a, p, w, d: (faites.append((a, p, w and w["hote"], d, e.s.m)), rep.get(a, (0 if w is None else 200, 12)))[1]
    e.h.sondes.reel, e.h.sondes.fil = True, lambda g: g()
    i = f(nom="NAS", type="tcp", adresse="NAS.local.", port=445)[1]["cibles"][0]["id"]
    e.avance(1800, 2)
    verifier("S8", len(faites) in (6, 7) and all(b[4] - a[4] >= 300 for a, b in zip(faites, faites[1:])) and faites[0][:2] == ("192.168.1.30", 445) and faites[0][3] == 5.0, "toutes les 5 minutes, pas plus ; l'adresse contactée est celle qui a été vérifiée", faites[:3])
    verifier("S9", len(noms) == len(faites), "un nom résolu une seule fois par sonde", (len(noms), len(faites)))
    n0 = len(faites)
    for k in range(12):                                       # couper, rallumer, retirer, remettre : pas une sonde de plus
        f(id=i, actif=False), e.avance(4, 2), f(id=i, actif=True), e.avance(4, 2)
    e.deux("/api/sondes", {"action": "supprimer", "id": i})
    i = f(nom="NAS", type="tcp", adresse="nas.local", port=445)[1]["cibles"][0]["id"]
    e.avance(100, 2)
    verifier("S10", len(faites) - n0 <= 1, "couper et recréer une cible ne donne pas de sonde plus tôt", len(faites) - n0)
    f(nom="Piège", type="http", adresse="http://piege.exemple.fr/")
    n0 = [x for x in faites if x[0].startswith("127.")]
    e.avance(700, 2)
    d = next(x for x in e.tel("GET", "/api/sondes")[1]["cibles"] if x["nom"] == "Piège")
    verifier("S11", not n0 and not [x for x in faites if x[0].startswith("127.")] and d["etat"] == "ko" and "permise" in d["raison"], "un nom qui mène à la tour elle-même : jamais contacté", d)
    e.deux("/api/sondes", {"action": "supprimer", "id": d["id"]})
    s = f(nom="Mon site", type="http", adresse="https://exemple.fr/", intervalle_min=5)[1]
    site = next(x for x in s["cibles"] if x["nom"] == "Mon site")
    inventaire = json.dumps(e.h.donnees.status() if hasattr(e.h.donnees, "status") else {}, ensure_ascii=False)
    verifier("S12", site["cout_jour"] == 288 * SO.OCTETS["https"] and s["cout_jour"] == site["cout_jour"] and next(x for x in s["cibles"] if x["nom"] == "NAS")["cout_jour"] == 0, "coût 4G : 288 sondes par jour pour le site, rien pour le NAS de la maison", (site["cout_jour"], s["cout_jour"]))
    verifier("S13", "Sondes de disponibilité" in inventaire, "le coût est dans l'inventaire de la page Données", inventaire[:300])
    eco, e.h.economie = e.h.economie, lambda: True
    s = e.tel("GET", "/api/sondes")[1]
    verifier("S14", [x["intervalle_reel_min"] for x in s["cibles"]] == [5, 60] and s["cout_jour"] == 24 * SO.OCTETS["https"], "économie de données : une sonde par heure vers Internet, la maison ne change pas", [x["intervalle_reel_min"] for x in s["cibles"]])
    e.h.economie = eco
    # deux à la fois
    file_ = []
    e.h.sondes.fil = file_.append
    for k in range(10):
        c = f(nom="C%d" % k, type="tcp", adresse="192.168.1.%d" % (100 + k), port=80)
    plein = f(nom="De trop", type="tcp", adresse="192.168.1.99", port=80)[0]
    e.avance(3600, 30)
    verifier("S15", len(file_) == 2 and plein == 409 and len(e.h.sondes.cibles()) == 12, "douze cibles au plus, deux sondes en même temps au plus", (len(file_), plein))
    verifier("S16", all(e.req("POST", "/api/sondes", {"action": "supprimer", "id": i}, **k)[0] == 401 for k in ({"local": True}, {})) and len(e.h.sondes.cibles()) == 12, "changer une cible : le code, même sur l'écran de la tour")

    # historique et alertes
    def alerte(coche):
        e = Essai()
        e.s.resolve = lambda x: "192.168.1.30"
        rep.clear()
        e.s.sonde = lambda a, p, w, d: rep.get(a, (200, 10))
        e.h.sondes.reel, e.h.sondes.fil = True, lambda g: g()
        if coche:
            e.tel("POST", "/api/notifications", {"types": {"sonde": True}})
        for k in range(4):
            e.tel("POST", "/api/sondes", {"action": "cible", "nom": "C%d" % k, "type": "http", "adresse": "http://192.168.1.%d/" % (10 + k)})
        e.avance(1200, 5)
        e.dits.clear()
        return e
    e = alerte(False)
    rep["192.168.1.10"] = None
    e.avance(4 * 3600, 5)
    c = e.tel("GET", "/api/sondes")[1]["cibles"][0]
    verifier("S17", not e.dits and c["etat"] == "ko", "alerte décochée : l'historique dit la panne, aucun message", e.dits)
    e = alerte(True)
    rep["192.168.1.10"] = None
    e.avance(301, 5)
    un = len(e.dits)
    e.avance(4 * 3600, 5)
    verifier("S18", un == 0 and len(e.dits) == 1 and "ne répond plus" in e.dits[0]["texte"], "un seul raté : rien ; deux : un message ; quatre heures de panne : toujours un seul", [x["texte"] for x in e.dits])
    del rep["192.168.1.10"]
    e.avance(1200, 5)
    verifier("S19", len(e.dits) == 2 and "de nouveau" in e.dits[1]["texte"], "retour : un message", [x["texte"] for x in e.dits])
    e.dits.clear()
    for k in range(4):
        rep["192.168.1.%d" % (10 + k)] = None
    e.avance(3600, 5)
    verifier("S20", len(e.dits) <= 2 and any("4 cibles" in x["texte"] or "cibles ne répondent plus" in x["texte"] for x in e.dits), "tout tombe en même temps : pas une rafale, un message groupé", [x["texte"] for x in e.dits])
    rep.clear()
    e.avance(600, 5)
    rep["192.168.1.10"] = (503, 9)
    rep["192.168.1.11"] = (404, 9)
    e.avance(600, 5)
    c = e.tel("GET", "/api/sondes")[1]["cibles"]
    verifier("S21", c[0]["etat"] == "ko" and c[0]["code"] == 503 and c[1]["etat"] == "ok" and c[1]["code"] == 404, "503 : en panne ; 404 : le serveur répond", [(x["etat"], x["code"]) for x in c[:2]])
    e.ecrits.clear()
    e.avance(2 * J, 60)
    k = [p for p, _ in e.ecrits if p == SO.FICHIER]
    verifier("S22", 40 <= len(k) <= 49 and dict(e.ecrits)[SO.FICHIER] == 0o600, "l'historique s'écrit une fois par heure au plus (0600)", len(k))
    e.avance(31 * J, 3600)
    g = json.loads(e.s.files[SO.FICHIER])
    c = e.tel("GET", "/api/sondes")[1]["cibles"][2]
    verifier("S23", all(len(x["heures"]) <= SO.HEURES for x in g.values()) and c["bilans"]["j30"]["pct"] is not None and len(c["heures"]) == 24 and set(g[c["id"]]) == {"cle", "heures"}, "30 jours gardés, pas plus ; rien que des comptes par heure", [len(x["heures"]) for x in g.values()])
    for x in e.h.sondes.cibles():
        e.h.sondes.debit.vus.clear()
        e.deux("/api/sondes", {"action": "supprimer", "id": x["id"]})
    verifier("S24", json.loads(e.s.files[SO.FICHIER]) == {} and e.tel("GET", "/api/sondes")[1]["cibles"] == [], "plus de cible : plus d'historique")
    # A73-09 : la tour, ses ponts Docker, ses conteneurs
    trie = "Main:\n  +-- 0.0.0.0/0 3 0 5\n     |-- 192.168.1.20\n        /32 host LOCAL\n     |-- 192.168.1.255\n        /32 link BROADCAST\nLocal:\n     |-- 127.0.0.1\n        /32 host LOCAL\n     |-- 172.17.0.1\n        /32 host LOCAL\n     |-- 100.70.1.2\n        /32 host LOCAL\n     |-- 192.168.1.44\n        /32 host LOCAL\n"
    route = "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\neth0\t00000000\t0101A8C0\t0003\t0\t0\t0\t00000000\t0\t0\t0\neth0\t0001A8C0\t00000000\t0001\t0\t0\t0\t00FFFFFF\t0\t0\t0\n" \
            "docker0\t000011AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\nbr-abc\t000014AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\nmaison\t00001E0A\t00000000\t0001\t0\t0\t0\t00FFFFFF\t0\t0\t0\n"
    e = Essai(fichiers={"/proc/net/fib_trie": trie, "/proc/net/route": route, "/sys/class/net/maison/bridge": ""})
    x = {ip_: SO.chez_la_tour(e.s, ip_) for ip_ in ("192.168.1.20", "192.168.1.44", "172.17.0.1", "172.17.0.2", "172.20.3.4", "10.30.0.7", "100.70.1.2", "192.168.1.1", "192.168.1.21", "10.31.0.7", "93.184.216.34", "100.70.1.3")}
    verifier("S26", [k for k, v in x.items() if not v] == ["192.168.1.1", "192.168.1.21", "10.31.0.7", "93.184.216.34", "100.70.1.3"], "A73-09 : ses adresses, le pont Docker, les conteneurs : reconnus ; la maison et Internet : permis", x)
    f2 = lambda **b: (e.h.sondes.debit.vus.clear(), e.tel("POST", "/api/sondes", dict({"action": "cible", "nom": "A"}, **b)))[1]      # noqa: E731
    y = [f2(type="tcp", adresse=a_, port=80) for a_ in ("192.168.1.20", "172.17.0.2")] + [f2(type="http", adresse="http://172.17.0.2:9000/relay/0/on"), f2(type="tcp", adresse="127.0.0.1", port=22)]
    touches = []
    e.s.resolve, e.s.sonde = (lambda n_: {"ma-tour.local": "192.168.1.20", "conteneur.local": "172.17.0.3"}.get(n_)), (lambda *a_: touches.append(a_) or (200, 5))
    e.h.sondes.reel, e.h.sondes.fil = True, lambda g: g()
    f2(type="tcp", adresse="ma-tour.local", port=80), f2(type="http", adresse="http://conteneur.local:9000/")
    e.avance(700, 2)
    c = e.tel("GET", "/api/sondes")[1]["cibles"]
    verifier("S27", all(q[0] == 400 for q in y) and "Santé des apps" in y[0][1]["erreur"] and not touches and all(q["etat"] == "ko" and "Santé des apps" in q["raison"] for q in c), "en chiffres : refusée à la création ; par un nom : jamais contactée ; la raison renvoie à la Santé des apps", ([q[0] for q in y], touches, [q.get("raison") for q in c]))

    # A73-10 : une cible qui tombe et revient sans cesse
    e = alerte(True)
    motif, n_ = [None, None, (200, 5)], [0]

    def va_et_vient(a_, p_, w_, d_):
        if a_ != "192.168.1.10":
            return (200, 5)
        n_[0] += 1
        return motif[n_[0] % 3]
    e.s.sonde = va_et_vient
    e.avance(24 * 3600, 5)
    t = [q["texte"] for q in e.dits]
    verifier("S28", 4 <= len(t) <= 12 and sum("instable" in q for q in t) in (3, 4, 5) and "6 heures" in next(q for q in t if "instable" in q), "A73-10 : 24 h de va-et-vient : un message « instable », puis 6 heures de silence (%d messages au lieu de 192)" % len(t), t)
    e = alerte(True)
    e.s.sonde = lambda a_, p_, w_, d_: None if a_ == "192.168.1.10" and (e.s.m // 900 % 2 or fige[0]) else (200, 5)
    fige = [False]
    e.avance(4 * 3600, 5)
    k = [q for q in e.dits if "instable" in q["texte"]]
    fige[0] = True
    e.dits.clear()
    e.avance(7 * 3600, 5)
    verifier("S29", len(k) == 1 and [q["texte"] for q in e.dits].count("« C0 » ne répond plus") == 1, "à la fin du silence, une cible restée à terre est annoncée, une fois", ([q["texte"] for q in k], [q["texte"] for q in e.dits]))

    # A73-11 : ce que lit l'écran sans code ; une cible jointe par Tailscale
    e = Essai()
    s_ = e.tel("POST", "/api/sondes", {"action": "cible", "nom": "Webhook", "type": "http", "adresse": "https://nas.local:5001/webhook/JETONSECRET"})[1]
    e.tel("POST", "/api/sondes", {"action": "cible", "nom": "Chez Alex", "type": "tcp", "adresse": "100.101.7.8", "port": 445})
    x = e.ecran("GET", "/api/sondes")[1]
    d = json.dumps(x, ensure_ascii=False)
    complet = e.n.dispatch("GET", "/api/sondes", {"complet": "1"}, None, {"local": True, "client": "x"})[0], e.n.dispatch("GET", "/api/sondes", {"complet": "1"}, None, {"local": True, "client": "x", "token": e.sess})[1]["cibles"][0]["adresse"]
    verifier("S30", "Webhook" in d and "attente" in d and not any(q in d for q in ("JETONSECRET", "nas.local", "100.101")) and "JETONSECRET" in json.dumps(s_) and complet == (401, "https://nas.local:5001/webhook/JETONSECRET"), "A73-11 : l'écran sans code voit le nom et l'état, pas l'adresse ; l'adresse demande le code", (d[:300], complet))
    c = e.tel("GET", "/api/sondes")[1]["cibles"][1]
    e.h.economie = lambda: True
    eco_ = e.tel("GET", "/api/sondes")[1]["cibles"][1]["intervalle_reel_min"]
    verifier("S31", c["internet"] and c["cout_jour"] == 288 * SO.OCTETS["tcp"] and eco_ == 60, "une cible jointe par Tailscale compte dans les données 4G, et suit l'économie", c)
    # A73-19 : un serveur au goutte-à-goutte
    goutte = socket.socket()
    goutte.bind(("127.0.0.1", 0))
    goutte.listen(1)

    def verser():
        k_, _ = goutte.accept()
        try:
            for o in b"HTTP/1.1 200 " * 60:
                k_.sendall(bytes([o]))
                time.sleep(0.02)                             # plus court que le plus petit délai d'une lecture : seul le délai global arrête
        except OSError:
            pass
    threading.Thread(target=verser, daemon=True).start()
    t0 = time.monotonic()
    x = sonde("127.0.0.1", goutte.getsockname()[1], h, 0.8)
    verifier("S32", x is None and time.monotonic() - t0 < 1.6, "A73-19 : un octet de temps en temps : le délai vaut pour le tout", (x, time.monotonic() - t0))

    e = Essai(fichiers={SO.FICHIER: '{"' + "a" * 8 + '": {"cle": 3}, "x": [[[1]]]}'})
    e.n.state.set("sondes", {"cibles": [{"id": "aaaaaaaa", "nom": "A", "type": "http", "adresse": "file:///etc/shadow"}, {"id": "bbbbbbbb", "nom": "B", "type": "tcp", "adresse": "nas.local", "port": 80}, 5, {"id": 4}]})
    verifier("S25", [x["nom"] for x in e.tel("GET", "/api/sondes")[1]["cibles"]] == ["B"], "état ou historique abîmé sur le disque : l'entrée fausse saute, rien ne tombe")


# ===================================================================================================== B. le bilan
def section_bilan():
    e = Essai()
    e.lances.clear()
    d = e.tel("GET", "/api/bilan")[1]
    verifier("B1", [x for x in e.lances if x[0] == "ss"] == [["ss", "-H", "-ltnp"]] and not [x for x in e.lances if x[0] in ("nmap", "nc", "curl", "ping", "arping")], "une seule lecture locale (ss), aucun balayage", e.lances)
    p = {x["id"]: x for x in d["points"]}
    verifier("B2", {"pin", "pin_long", "verrou", "ecran", "https", "cle", "ports", "box", "apps", "maj", "paquets", "sauvegarde", "integrite", "alertes", "jetons", "routines", "invites", "visiteurs"} <= set(p), "tous les points demandés", sorted(p))
    verifier("B3", p["box"]["etat"] == "info" and "80" in p["box"]["texte"] and "7681" in p["box"]["texte"], "rappel : les ports 80 et 7681 jamais ouverts à Internet", p["box"])
    notes = [x for x in d["points"] if x["poids"] and x["etat"] != "info"]
    calc = int(100 * sum(x["poids"] * BI.POIDS[x["etat"]] for x in notes) / sum(x["poids"] for x in notes))
    verifier("B4", d["note"] == (min(calc, 49) if any(x["etat"] == "mauvais" for x in notes) else calc) and d["non_verifies"] == sum(x["etat"] == "non_verifie" for x in notes), "la note se recalcule à partir des points", (d["note"], calc))
    verifier("B5", BI.POIDS["non_verifie"] == 0 and d["non_verifies"] > 0 and d["note"] < 100, "« non vérifié » ne rapporte rien et interdit le 100", d["non_verifies"])
    e.h.bilan._ports = None
    e.s.which, w = (lambda x: None if x == "ss" else "/usr/bin/" + x), e.s.which
    x = {x["id"]: x for x in e.tel("GET", "/api/bilan")[1]["points"]}["ports"]
    verifier("B6", x["etat"] == "non_verifie", "sans la commande ss : « non vérifié », pas « bon »", x)
    e.s.which = w
    l = BI.lire_ports('LISTEN 0 128 0.0.0.0:80 0.0.0.0:* users:(("python3",pid=1,fd=3))\nLISTEN 0 5 [::1]:631 [::]:*\nLISTEN 0 5 192.168.1.10%eth0:4444 0.0.0.0:* users:(("<b>x</b>",pid=2,fd=1))\nn\'importe quoi\nLISTEN 0 5 0.0.0.0:99999 x')
    verifier("B7", [(x["port"], x["portee"]) for x in l] == [(80, "partout"), (631, "tour"), (4444, "reseau")] and "<" not in l[2]["programme"], "lecture de ss : portées, lignes fausses et noms hostiles", l)
    # A73-18 : ce que le bilan dit doit être vrai
    def ports_(texte):
        e.s._cmd_ss = lambda argv, input: texte
        e.h.bilan._ports = None
        q = e.tel("GET", "/api/bilan")[1]
        return {x_["id"]: x_ for x_ in q["points"]}["ports"], {x_["port"]: x_ for x_ in q["ports"]}
    L_ = 'LISTEN 0 128 0.0.0.0:%d 0.0.0.0:* users:(("%s",pid=1,fd=3))\n'
    a, pa = ports_(L_ % (80, "python3") + L_ % (7681, "ttyd"))
    b_, pb = ports_(L_ % (80, "python3") + L_ % (7681, "nc"))
    c_, pc = ports_(L_ % (80, "python3") + "LISTEN 0 128 0.0.0.0:7681 0.0.0.0:*\n")
    d_, pd = ports_(L_ % (80, "python3") + L_ % (22, "sshd"))
    verifier("B11", a["etat"] == "revoir" and "toute la maison" in a["texte"] and pb[7681]["qui"] == pc[7681]["qui"] == "autre" and b_["etat"] == c_["etat"] == "revoir" and d_["etat"] == "ok" and "22" in " ".join(d_["details"]), "port 7681 : jamais « bon » d'office ; un autre programme à sa place se voit ; SSH est dit", (a, pb.get(7681), pc.get(7681), d_))
    del e.s._cmd_ss
    e.h.bilan._ports = None
    e.n.sante.integrite.resume = lambda: {"etat": "modifie"}
    e.n.state.set("visiteur_actif", True)
    e.n.state.set("visiteur_page", {"actif": True})
    x = {x["id"]: x for x in e.tel("GET", "/api/bilan")[1]["points"]}
    verifier("B12", "image saine" in x["integrite"]["conseil"] and "ne suffit pas" in x["integrite"]["conseil"] and "page d'état" in x["visiteurs"]["texte"] and "effacer la mémoire des agents" in x["ecran"]["texte"] and "Installer, effacer" not in x["ecran"]["texte"]
             and str(sum(a_[2] for a_ in ACTIONS)) in x["confirmation"]["texte"], "fichiers modifiés, espace visiteurs, écran, double confirmation : des phrases exactes", {k: (x[k]["texte"], x[k]["conseil"]) for k in ("integrite", "visiteurs", "ecran", "confirmation")})
    e.h.bilan._pin = lambda: 1 / 0
    x = {x["id"]: x for x in e.tel("GET", "/api/bilan")[1]["points"]}["pin"]
    verifier("B8", x["etat"] == "non_verifie", "un contrôle qui plante : « non vérifié »", x)
    avant = copy.deepcopy(e.n.state.d)
    e.tel("GET", "/api/bilan")
    verifier("B9", e.n.state.d == avant, "lecture seule : l'état ne bouge pas")
    c, d = Essai(pin=False).ecran("GET", "/api/bilan")
    verifier("B10", c == 200 and d["note"] <= 49, "sans code PIN : lisible sur l'écran, et 49 au plus", (c, d.get("note")))


# ===================================================================================================== J. les connexions
def section_journal():
    e = Essai()
    faux, vrai_invite = ["739215", "11112222", "0000"], None
    for x in faux:
        e.req("POST", "/api/auth/connexion", {"pin": x}, client="192.168.1.70", appareil="Windows")
    vrai_invite = e.inviter()["code"]
    jeton = e.entrer(vrai_invite)[1]["jeton"]
    e.entrer("55556666", client="192.168.1.71")
    e.tel("POST", "/api/raccourcis", {"action": "creer", "nom": "Montre", "permissions": ["mode"]})
    e.avance(700, 10)
    l = e.tel("GET", "/api/connexions")[1]["journal"]
    q = [x["quoi"] for x in l]
    verifier("J1", {"ouverture", "echec", "invite_cree", "invite_ouverture", "invite_echec", "jeton_cree"} <= set(q), "ouvertures, codes refusés, invités, jetons : notés", q)
    x = next(x for x in l if x["quoi"] == "echec")
    verifier("J2", x["n"] == 3 and x["depuis"] <= x["t"] and x["ip"] == "192.168.1.70" and x["appareil"] == "Windows" and x["ou"] == "local", "trois codes refusés : une ligne, « 3 fois », l'adresse et le genre d'appareil", x)
    tout = json.dumps(l) + e.s.files.get(CO.FICHIER, "")
    secrets_ = faux[:2] + [PIN, vrai_invite, "55556666", jeton, jeton[5:20], e.sess]
    verifier("J3", not [x for x in secrets_ if x in tout], "aucun code tapé, juste ou faux, ni aucun jeton : ni dans la page, ni dans le fichier", [x for x in secrets_ if x in tout])
    tout_disque = json.dumps({k: v for k, v in e.s.files.items() if isinstance(v, str) and "/var/lib/ydz" in str(k)})
    verifier("J4", not [x for x in faux[:2] + ["55556666", vrai_invite, jeton] if x in tout_disque] and e.ecrits and dict(e.ecrits)[CO.FICHIER] == 0o600, "ni ailleurs dans /var/lib/ydz ; fichier 0600")
    verifier("J5", all(e.req("GET", "/api/connexions", None, **k)[0] == 401 for k in ({}, {"local": True}, {"token": jeton})), "lire : le code, même sur l'écran ; jamais un invité")
    e.ecrits.clear()
    for k in range(400):
        e.h.connexions.noter("echec", {"appareil": "Autre", "ou": "local", "ip": "10.0.%d.%d" % (k // 250, k % 250)})
    l = [x for x in e.h.connexions.journal() if x["quoi"] == "echec"]
    verifier("J6", len(e.ecrits) <= 16 and len(l) <= 16 and sum(x["n"] for x in l) == 403 and sum(x["plusieurs"] for x in l) == 1, "400 adresses qui insistent : 15 lignes, puis « plusieurs adresses », comptées ; 16 petites écritures", (len(e.ecrits), len(l)))
    e.ecrits.clear()
    e.avance(1300, 10)
    verifier("J7", len(e.ecrits) == 1, "les compteurs partent ensuite en une écriture", len(e.ecrits))
    # A73-01 : personne ne chasse les lignes de Justin
    n = Essai()
    c = n.inviter(duree="7j")["code"]
    n.req("POST", "/api/auth/connexion", {"pin": "739215"}, client="192.168.1.70", appareil="Windows")
    n.ouvrir(client="192.168.1.88", appareil="Mac")          # l'ouverture suspecte
    n.ecrits.clear()
    r = [n.entrer(c)[0] for _ in range(520)]
    l = n.h.connexions.journal()
    verifier("J15", r.count(200) == CI.ENTREES_H and sum(x["quoi"].startswith("invite_") for x in l) <= 5 and sum(p_ == CO.FICHIER for p_, _ in n.ecrits) <= 4 and any(x["quoi"] == "echec" for x in l) and any(x["ip"] == "192.168.1.88" for x in l),
             "un invité qui entre 520 fois : 20 entrées par heure, une ligne avec un compteur, le reste du journal intact", (r.count(200), len(l), len(n.ecrits)))
    vus = []
    for h in range(29 * 24 * 3):                              # 29 jours : un faux code PIN et un faux code d'invité toutes les 20 minutes, d'une adresse nouvelle à chaque fois
        n.s.t += 1200
        n.s.m += 1200
        ip = "192.168.%d.%d" % (h // 250 % 250, h % 250)
        n.h.connexions.noter("echec", {"appareil": "Autre", "ou": "local", "ip": ip})
        n.h.connexions.noter("invite_echec", {"appareil": "Autre", "ou": "local", "ip": ip})
        n.h.connexions.noter("invite_ouverture", {"appareil": "iPhone", "ou": "local", "ip": ip}, nom="Sam")
        n.h.connexions.tick()
        if h == 7 * 24 * 3:
            vus.append(any(x["quoi"] == "echec" and x["ip"] == "192.168.1.70" for x in n.h.connexions.journal()))
    l = n.h.connexions.journal()
    vus += [any(x["ip"] == "192.168.1.88" and x["quoi"] == "ouverture" for x in l), any(x["quoi"] == "invite_cree" for x in l)]
    par = {c_: sum(CO.CATEGORIE[x["quoi"]] == c_ for x in l) for c_ in CO.PLACES}
    verifier("J16", vus == [True, True, True] and all(par[c_] <= CO.PLACES[c_] for c_ in par) and len(l) <= CO.GARDER, "29 jours d'essais sans relâche, adresse changée à chaque fois : l'ouverture suspecte est toujours là, l'échec du premier jour encore là après 7 jours", (vus, par))
    n2 = Essai(fichiers={CO.FICHIER: n.s.files[CO.FICHIER]})
    a, b = [{k: x[k] for k in ("t", "quoi", "ip", "n")} for x in n2.h.connexions.journal() if x["t"] < n.s.t - 3600 and x["quoi"] != "ouverture"], [{k: x[k] for k in ("t", "quoi", "ip", "n")} for x in l if x["t"] < n.s.t - 3600 and x["quoi"] != "ouverture"]
    n2.s.t = n.s.t
    verifier("J17", len(n2.h.connexions.lignes) >= len(l) - 2 and n.s.files[CO.FICHIER].count("\n") <= CO.GARDER + CO.MARGE, "relu après un redémarrage : les mêmes lignes, un fichier borné", (len(a), len(b), n.s.files[CO.FICHIER].count("\n")))
    pire = Essai()
    pire.h.connexions.noter("echec", {"appareil": "Mac", "ou": "local", "ip": "192.168.1.7"})
    pire.h.connexions.noter("jeton_cree", {"appareil": "Mac", "ou": "local", "ip": "192.168.1.7"}, nom="Suspect")
    for j in range(7):
        for k in range(60):
            for q in CO.QUOI:
                pire.h.connexions.noter(q, {"appareil": "Autre", "ou": "local", "ip": "10.%d.%d.1" % (j, k)}, nom="n%d" % k)
        pire.s.t += J - 60
        pire.s.m += J - 60
    l = pire.h.connexions.journal()
    verifier("J8", any(x["ip"] == "192.168.1.7" and x["quoi"] == "echec" for x in l) and any(x["nom"] == "Suspect" for x in l) and len(l) <= CO.GARDER, "le pire cas (60 lignes de chaque genre par jour, 7 jours) : rien n'est chassé avant 7 jours", len(l))
    e.avance(32 * J, 3600)
    e.sess = e.ouvrir()
    verifier("J9", len(e.tel("GET", "/api/connexions")[1]["journal"]) <= 3 and e.s.files[CO.FICHIER].count("\n") <= 6, "après 30 jours : oublié, sur le disque aussi", e.s.files[CO.FICHIER][:300])
    autre = e.ouvrir(client="192.168.1.90", appareil="Mac")
    s = e.tel("GET", "/api/connexions")[1]["sessions"]
    verifier("J10", sum(x["moi"] for x in s) == 1 and len(s) == 2 and "ydz" not in json.dumps(s) and autre not in json.dumps(s), "sessions ouvertes, la mienne marquée, jamais un jeton", s)
    i = next(x["id"] for x in s if not x["moi"])
    r = e.tel("POST", "/api/connexions", {"action": "fermer", "id": i})[0]
    verifier("J11", r == 200 and e.tel("GET", "/api/etat", token=autre)[0] == 401 and e.tel("GET", "/api/etat")[0] == 200, "fermer une session de loin : elle, et elle seule")
    r = e.deux("/api/connexions", {"action": "effacer"})[0]
    l = e.tel("GET", "/api/connexions")[1]["journal"]
    verifier("J12", r == 200 and [x["quoi"] for x in l] == ["efface"] and e.s.files[CO.FICHIER].count("\n") == 1, "effacer : tout part, il reste « effacé le… »", l)
    e2 = Essai(fichiers={CO.FICHIER: 'pas du json\n{"t": 1}\n{"t": 1765270000, "quoi": "ouverture", "appareil": "<img>", "ou": "x", "ip": "<script>", "nom": 5, "n": -3}\n' + "[" * 5000 + "\n"})
    l = [x for x in e2.h.connexions.lignes.values() if x["t"] == 1765270000]
    verifier("J13", len(l) == 1 and l[0]["appareil"] == "Autre" and l[0]["ip"] is None and l[0]["n"] == 1, "fichier abîmé : chaque ligne est refaite ou sautée", l)
    verifier("J14", [CO.appareil_de(x) for x in ("Mozilla/5.0 (iPhone; CPU", "<script>", None, "x" * 9999)] == ["iPhone", "Autre", "Autre", "Autre"], "genre d'appareil : une liste fermée")


# ===================================================================================================== V. le verrouillage
def section_verrou():
    for m in (5, 15, 30, 60):
        e = Essai()
        r = e.tel("POST", "/api/auth/verrou", {"inactivite_min": m})
        e.regarder(m * 60 - 5)
        a = e.h.auth.valid(e.sess)
        e.avance(10)
        verifier("V%d" % m, r[0] == 200 and a and not e.h.auth.valid(e.sess), "verrou à %d minutes : ouvert juste avant, fermé juste après" % m, (r[0], a))
    e = Essai()
    r = e.tel("POST", "/api/auth/verrou", {"inactivite_min": 0})
    e.regarder(11 * 3600)
    a = e.h.auth.valid(e.sess)
    e.regarder(2 * 3600)
    verifier("V1", r[0] == 200 and a and not e.h.auth.valid(e.sess), "« jamais » : pas de verrou d'inactivité ; la session finit quand même à 12 heures", (r, a))
    e = Essai()
    r = [e.ecran("POST", "/api/auth/verrou", {"inactivite_min": x})[0] for x in (5, 30, 0, 15)]
    verifier("V2", r == [200, 401, 401, 401], "sur l'écran sans code : raccourcir oui, allonger non", r)
    r = [e.tel("POST", "/api/auth/verrou", {"inactivite_min": x})[0] for x in (1, 7, -5, True, "15", 10 ** 9, 15.0)]
    verifier("V3", all(x == 400 for x in r) and e.h.auth.verrou()["inactivite_min"] == 5, "autres valeurs : refusées", r)
    e = Essai()
    e.avance(3600, 600)
    e.ecran("POST", "/api/horloge", {"action": "minuteur", "duree_s": 60, "nom": "Pâtes"})
    e.avance(61)
    h = e.h.horloge
    h.tick()
    sonne = h.sonnerie
    r = e.ecran("GET", "/api/etat")[0], e.ecran("POST", "/api/horloge", {"action": "arreter", "id": sonne["id"]})[0] if sonne else None
    verifier("V4", not e.h.auth.valid(e.sess) and r == (200, 200), "session verrouillée : l'écran de la tour vit, et « Arrêter » la sonnerie marche sans code", (r, sonne))
    e = Essai()
    e.regarder(899)
    e.h.auth.identite(e.sess), e.h.auth.liste(), e.tel("GET", "/api/connexions")
    e.avance(2)
    verifier("V5", not e.h.auth.valid(e.sess), "être listé ou regarder le journal ne prolonge pas une session")
    # A73-16 : la page se tait (cachée, fermée, rechargée par le téléphone) : la tour ferme la session d'elle-même, « Jamais » compris
    e = Essai()
    e.tel("POST", "/api/auth/verrou", {"inactivite_min": 0})
    j = e.sess
    e.s.t += 11 * 3600
    e.s.m += 11 * 3600                                       # ni boucle du hub, ni purge : la première requête qui arrive est refusée
    r = [e.req("GET", "/api/auth", None, token=j)[1]["connecte"], e.req("GET", "/api/etat", None, token=j)[0], e.req("POST", "/api/horloge", {"action": "minuteur", "duree_s": 60}, token=j)[0], e.req("GET", "/api/bilan", None, token=j)[0], e.h.auth.valid(j)]
    verifier("V6", r == [False, 401, 401, 401, False], "« Jamais », app cachée 11 heures, puis une requête directe avec le jeton : refusée par la tour", r)
    r = []
    for fond in (1, 5, 15, 30):
        e = Essai()
        e.tel("POST", "/api/auth/verrou", {"inactivite_min": 60, "fond_min": fond})
        e.s.m += fond * 60 - 1
        a = e.h.auth.valid(e.sess)
        e.s.m += 1
        r.append((a, e.h.auth.valid(e.sess)))
    verifier("V7", r == [(True, False)] * 4, "le délai « app cachée » (1, 5, 15, 30 min) est tenu par la tour, à la seconde", r)
    e = Essai()
    e.s.m += 901                                             # A73-19 : valid() seule, sans purger() : une session finie est refusée ET retirée
    e.h.auth.sessions[e.sess]["signe"] = e.s.m
    verifier("V8", not e.h.auth.valid(e.sess) and e.sess not in e.h.auth.sessions, "Auth.valid retire elle-même une session sans action, sans attendre le ménage")
    e = Essai()
    e.tel("POST", "/api/auth/verrou", {"inactivite_min": 0})
    e.s.m += 13 * 3600
    e.h.auth.sessions[e.sess]["signe"] = e.s.m
    verifier("V9", not e.h.auth.valid(e.sess) and e.sess not in e.h.auth.sessions, "et une session de plus de 12 heures, même page ouverte et « Jamais »")
    # B73-03 : une lecture, même de niveau « action » ou sous preuve forte, ne repousse jamais le verrou ; une action, si
    e = Essai()
    j, codes = e.sess, []
    for _ in range(19):
        e.s.m += 50
        codes.append([e.req("GET", ch, None, token=j)[0] for ch in ("/api/activite", "/api/diagnostic", "/api/wol/cle", "/api/apps/minecraft/journal")])
    morte = not e.h.auth.valid(j)
    e = Essai()
    j = e.sess
    for _ in range(19):
        e.s.m += 50
        e.req("POST", "/api/horloge", {"action": "minuteur", "duree_s": 60}, token=j)
    verifier("V12", morte and 200 in codes[0] and 401 not in codes[0] + codes[16] and codes[-1] == [401] * 4 and e.h.auth.valid(j), "quatre lectures de niveau « action » relues toutes les 50 s : la session se ferme quand même après 15 minutes ; une vraie action la garde", (morte, codes[0], codes[16], codes[-1]))
    # le verrouillage ne coupe ni une routine en cours (1.0.71), ni la scène de l'écran (1.0.72)
    e = Essai()
    e.tel("POST", "/api/routines", {"action": "routine", "nom": "Longue", "icone": "moon", "actions": [{"type": "attendre", "minutes": 10}, {"type": "message", "texte": "Fin de la routine", "minutes": 5}]})
    c = e.tel("POST", "/api/routines", {"action": "lancer", "id": e.h.routines.liste()[0]["id"]})[0]
    e.h.routines.tick()
    j, encours = e.sess, len(e.h.routines.courantes)
    for _ in range(130):
        e.avance(5)
        e.h.routines.tick()
    m = [x["texte"] for x in e.h.ecran_vivant.file]
    verifier("V11", c == 200 and encours == 1 and not e.h.auth.valid(j) and m == ["Fin de la routine"] and e.ecran("GET", "/api/scene")[0] == 200, "session verrouillée pendant une routine de dix minutes : la routine va au bout, la scène de l'écran reste", (c, encours, m))
    e = Essai()
    r = [e.ecran("POST", "/api/auth/verrou", {"fond_min": x})[0] for x in (1, 5, 30, 1)]
    verifier("V10", r == [200, 401, 401, 200], "« app cachée » : l'écran sans code peut raccourcir, pas allonger", r)


# ===================================================================================================== C. la double confirmation
def section_bons():
    b = {"action": "effacer"}
    R = "/api/connexions"
    e = Essai()
    c, r = e.tel("POST", R, b)
    verifier("C1", c == 428 and r["code"] == "confirmation" and r["expire_s"] == 60 and len(r["bon"]) == 32 and len(e.h.connexions.journal()) > 0, "première demande : rien n'est fait, la tour donne un bon de 60 s", (c, r))
    x = e.tel("POST", R, b, bon=r["bon"])[0], e.tel("POST", R, b, bon=r["bon"])
    verifier("C2", x[0] == 200 and x[1][0] == 409 and x[1][1]["code"] == "bon_refuse", "le bon sert une fois ; rejoué : refusé", x)
    bon = e.tel("POST", R, b)[1]["bon"]
    x = e.tel("POST", "/api/configuration", {"action": "annuler"}, bon=bon)[0], e.tel("POST", R, b, bon=bon)[0]
    verifier("C3", x == (409, 409), "présenté pour une autre action : refusé, et perdu", x)
    autre = e.ouvrir(client="192.168.1.41")
    bon = e.tel("POST", R, b)[1]["bon"]
    x = e.tel("POST", R, b, token=autre, bon=bon)[0], e.tel("POST", R, b, bon=bon)[0]
    verifier("C4", x == (409, 409), "présenté par une autre session : refusé, et perdu", x)
    bon = e.tel("POST", R, b)[1]["bon"]
    e.avance(61)
    verifier("C5", e.tel("POST", R, b, bon=bon)[0] == 409, "après 60 secondes : refusé")
    faux = ["", "x", "A" * 32, "A" * 33, "é" * 32, None, 5, ["x"], {"a": 1}]
    x = [e.tel("POST", R, b, bon=f)[0] for f in faux]
    verifier("C6", set(x) <= {409, 428} and all(c == 409 for c, f in zip(x, faux) if f is not None), "bons forgés : refusés", x)
    e.tel("POST", "/api/connexions", {"action": "fermer", "id": "x"})
    bon = e.tel("POST", R, b)[1]["bon"]
    e.tel("POST", "/api/auth/deconnexion", {})
    e.sess = e.ouvrir()
    verifier("C7", e.tel("POST", R, b, bon=bon)[0] == 409, "session fermée puis rouverte : l'ancien bon ne vaut rien")
    vus = {e.tel("POST", R, b)[1]["bon"] for _ in range(200)}
    verifier("C8", len(vus) == 200 and max(sum(y["qui"] == q["qui"] for y in e.h.bons.bons) for q in e.h.bons.bons) == 8 and len(e.h.bons.bons) <= 64 and not any(v in json.dumps(e.h.bons.bons) for v in vus), "bons tirés au hasard, 8 au plus par session, gardés en empreinte seulement", len(e.h.bons.bons))
    verifier("C9", e.ecran("POST", R, b)[0] == 401, "le bon ne remplace pas le code : écran sans code refusé avant")
    # liste fermée, une par une
    ag = e.h.agents
    ids = [x["id"] for x in ag.roster()]
    for q in ids[:2] + [None]:
        ag.memoriser(q, "Question", "Réponse.", "termine")
    e.tel("POST", "/api/presence", {"action": "regler", "historique": True})
    cid = e.tel("POST", "/api/sondes", {"action": "cible", "nom": "NAS", "type": "tcp", "adresse": "nas.local", "port": 445})[1]["cibles"][0]["id"]
    neuve = e.tel("POST", "/api/sondes", {"action": "cible", "nom": "Neuve", "type": "tcp", "adresse": "nas2.local", "port": 445})[1]["cibles"][1]["id"]
    e.h.sondes._noter(e.h.sondes.cibles()[0], True, 5)
    e.h.jeux.regler({"action": "regler", "mondes": {"garder": 5}})
    demandes = {"agent_memoire": ("/api/agents", {"action": "supprimer", "id": ids[0]}), "archives_mondes": ("/api/jeux", {"action": "regler", "mondes": {"garder": 3}}), "liberer": ("/api/stockage/liberer", {"postes": ["apt", "journaux"], "garder": 2}),
                "sonde_historique": ("/api/sondes", {"action": "supprimer", "id": cid}), "iphone_notifs": ("/api/iphone", {"effacer": True}), "app_donnees": ("/api/apps/jellyfin/desinstaller", {"supprimer_donnees": True}), "photos_tout": ("/api/photos/supprimer", {"tout": True}), "memoire_agents": ("/api/agents", {"action": "memoire_effacer", "tout": True}),
                "journal_routines": ("/api/routines", {"action": "journal_effacer"}), "presence": ("/api/presence", {"action": "effacer"}), "records": ("/api/scene", {"action": "records_effacer"}), "journal_connexions": (R, b),
                "config_importer": ("/api/configuration", {"action": "importer", "apercu": "x", "sections": ["courses"]}), "config_annuler": ("/api/configuration", {"action": "annuler"})}
    x = {i: e.tel("POST", *d) for i, d in demandes.items()}
    verifier("C10", set(demandes) == {a[0] for a in ACTIONS if a[2]} and all(v[0] == 428 for v in x.values()), "tout ce qui efface demande deux temps, sans aucun réglage", {k: v[0] for k, v in x.items()})
    # A73-07 : les chemins détournés
    detours = [("/api/agents", {"action": "memoire_effacer", "id": ids[0]}), ("/api/agents", {"action": "memoire_effacer", "equipe": True}), ("/api/stockage/liberer", {"postes": ["sauvegardes"]}), ("/api/agent/stockage/liberer", {"postes": ["sauvegardes"]}),
               ("/api/presence", {"action": "regler", "historique": False}), ("/api/sondes", {"action": "cible", "id": cid, "adresse": "autre.local"}), ("/api/agent/apps/jellyfin/desinstaller", {"supprimer_donnees": True})]
    x = [e.ecran("POST", *d)[0] if d[0].startswith(("/api/agent/st", "/api/agents", "/api/stock")) else e.tel("POST", *d)[0] for d in detours[:-1]] + [e.tel("POST", *detours[-1])[0]]
    verifier("C16", x[:-1] == [428] * 6 and x[-1] in (401, 428) and len(ag.memoire_status(True)["agents"]) == 2 and ag.memoire_status(True)["equipe"], "A73-07 : agent par agent, l'équipe, la case de l'historique, l'adresse d'une cible, la route interne : deux gestes aussi, écran compris", x)
    quand = ag.memoire_status(True)["agents"][ids[1]][0]["quand"]
    x = [e.ecran("POST", "/api/agents", {"action": "memoire_effacer", "id": ids[1], "quand": quand})[0], e.ecran("POST", "/api/agents", {"action": "supprimer", "id": ids[2]})[0], e.ecran("POST", "/api/stockage/liberer", {"postes": ["apt"], "garder": 2})[0],
         e.tel("POST", "/api/sondes", {"action": "supprimer", "id": neuve})[0], e.tel("POST", "/api/sondes", {"action": "cible", "id": cid, "nom": "Le NAS"})[0], e.tel("POST", "/api/jeux", {"action": "regler", "mondes": {"garder": 10}})[0]]
    verifier("C17", 428 not in x and x[0] == x[1] == 200, "ce qui n'efface rien d'important reste en un geste : un souvenir, un agent sans mémoire, le cache, une cible neuve, renommer, garder plus", x)
    r = [e.ecran("POST", "/api/agents", {"action": "memoire_effacer", "id": ids[0]})]
    r.append(e.ecran("POST", "/api/agents", {"action": "memoire_effacer", "id": ids[0]}, bon=r[0][1].get("bon")))
    r2 = e.ecran("POST", "/api/agents", {"action": "memoire_effacer", "equipe": True}, bon=e.ecran("POST", "/api/agents", {"action": "memoire_effacer", "id": ids[0]})[1].get("bon"))
    verifier("C18", [q[0] for q in r] == [428, 200] and ids[0] not in ag.memoire_status(True)["agents"] and r2[0] == 409 and ag.memoire_status(True)["equipe"], "l'écran efface toujours la mémoire d'un agent, sans code, en deux gestes ; le bon d'un agent ne vaut pas pour l'équipe (A73-19)", ([q[0] for q in r], r2))
    connues = {fn.__name__ for *_, fn in ROUTES}
    verifier("C19", all(f in connues for a in ACTIONS for f in a[4]), "A73-08 : chaque action de la liste désigne une vraie route", [f for a in ACTIONS for f in a[4] if f not in connues])
    e.tel("POST", "/api/confirmations", {"id": "alimentation", "actif": True})
    x = [e.tel("POST", "/api/noeuds/%s/%s" % ("p" * n_, v), {})[0] for n_ in (1, 32, 33, 40, 63) for v in ("eteindre", "redemarrer")] + [e.tel("POST", "/api/apps/%s/desinstaller" % ("a" * n_), {"supprimer_donnees": True})[0] for n_ in (2, 40, 41, 60)]
    e.tel("POST", "/api/confirmations", {"id": "alimentation", "actif": False})
    verifier("C20", set(x) == {428}, "A73-08 : un Pi ou une app au nom très long : le garde voit ce que la route accepte", x)
    regl = {"alimentation": ("/api/tour/redemarrer", {}), "app_retirer": ("/api/apps/jellyfin/desinstaller", {"supprimer_donnees": False}), "pc_eteindre": ("/api/wol/pc/eteindre", {}), "version_avant": ("/api/maj/annuler", {})}
    off = {i: e.h.bons.allume(i) for i in regl}
    for i in regl:
        e.tel("POST", "/api/confirmations", {"id": i, "actif": True})
    x = {i: e.tel("POST", *d)[0] for i, d in regl.items()}
    y = e.ecran("POST", "/api/tour/eteindre", {})[0], e.ecran("POST", "/api/noeuds/vault/redemarrer", {})[0]
    verifier("C11", not any(off.values()) and set(x.values()) == {428} and y == (428, 428), "les autres s'allument une par une, écran et Pi compris", (x, y))
    r = [e.tel("POST", "/api/confirmations", z)[0] for z in ({"id": "photos_tout", "actif": False}, {"id": "x", "actif": True}, {"id": "alimentation"}, {"id": "alimentation", "actif": 0}, {"id": ["a"], "actif": True})]
    verifier("C12", r == [400] * 5 and e.h.bons.allume("photos_tout"), "ce qui efface ne s'éteint pas ; autres demandes : refusées", r)
    verifier("C13", e.n.dispatch("POST", "/api/tour/redemarrer", {}, {}, {"local": True, "racine": True, "client": "essai"})[0] != 428, "la commande « sudo ydz » (root) garde un seul temps")
    d = e.tel("GET", "/api/activite")[1]
    n = sum("onfirme" in json.dumps(x, ensure_ascii=False) for x in d.get("lignes", []))
    verifier("C14", n == 0, "demander un bon n'écrit rien au journal d'activité", n)
    x = e.tel("POST", "/api/photos/supprimer", {"tout": False, "ids": []})[0], e.tel("POST", "/api/presence", {"action": "effacer", "x": 1})[0]
    verifier("C15", x[0] != 428, "effacer quelques photos : un seul temps, comme avant", x)


# ===================================================================================================== I. le code d'invité
def section_invite():
    e = Essai()
    c = e.inviter()
    code = c["code"]
    verifier("I1", re.fullmatch(r"\d{8}", code) and code not in json.dumps(e.n.state.d) and code not in json.dumps(e.tel("GET", "/api/codes-invites")[1]), "8 chiffres, montrés une fois, gardés en empreinte", c)
    r = [e.req("POST", "/api/auth/connexion", {"pin": code}, client="192.168.1.61")[0], e.entrer(PIN, client="192.168.1.62")[0]]
    verifier("I2", r == [401, 401], "le code d'invité n'est pas le code de la tour, ni l'inverse", r)
    j = e.entrer(code)[1]["jeton"]
    d = e.inv(j)[1]
    verifier("I3", set(d) == {"droits", "nom", "fin", "heure", "accueil", "musique", "minuteur", "bornes_minuteur", "message", "jeux"} and set(d["accueil"]) == {"tout_va_bien", "meteo"} and set(d["musique"]) == {"allumee", "volume", "volume_max", "ecran"}, "la page de l'invité : une liste fermée de champs", d)
    t = json.dumps(d, ensure_ascii=False)
    verifier("I4", not re.search(r"\b\d+\.\d+\.\d+\.\d+\b|forge|vault|pulse|temperature|noms", t), "ni adresse, ni nom de Pi, ni température, ni pseudo", t[:400])
    # chaque droit : permis avec, refusé sans, absent de la page sans
    actes = {"musique": {"action": "musique", "commande": "pause"}, "minuteur": {"action": "minuteur", "minutes": 5}, "message": {"action": "message", "texte": "Coucou"}}
    x = {}
    for droit in CI.IDS_DROITS:
        f = Essai()
        j1 = f.entrer(f.inviter([droit])["code"])[1]["jeton"]
        page = set(f.inv(j1)[1]) - {"droits", "nom", "fin", "heure", "bornes_minuteur"}
        x[droit] = (page == {{"jeu": "jeux"}.get(droit, droit)}, {k: f.inv(j1, "POST", "action", b)[0] for k, b in actes.items()})
    verifier("I5", all(p and all(v == (200 if k == droit else 403) for k, v in a.items()) for droit, (p, a) in x.items()), "chaque droit coché ouvre sa partie, et elle seule", x)
    m = e.h.musique
    e.inv(j, "POST", "action", {"action": "musique", "volume": 70})
    r = [e.inv(j, "POST", "action", dict({"action": "musique"}, **b))[0] for b in ({"volume": 71}, {"volume": -1}, {"volume": True}, {"commande": "stop"}, {"commande": "regler"}, {"commande": "pause", "volume": 3}, {"station": "x"}, {})]
    verifier("I6", r == [400] * 8 and m.status()["volume"] == 70, "musique : volume 70 au plus, trois commandes, rien d'autre", (r, m.status()["volume"]))
    r = [e.inv(j, "POST", "action", {"action": "minuteur", "minutes": v})[0] for v in (0, 181, -1, "5", 2.5, True, 5, 5)]
    verifier("I7", r == [400] * 6 + [200, 409], "minuteur : 1 à 180 minutes, un seul à la fois", r)
    e.ecran("POST", "/api/horloge", {"action": "minuteur", "duree_s": 600, "nom": "Four"})
    r = [e.inv(j, "POST", "action", {"action": "minuteur_arreter"})[0], e.inv(j, "POST", "action", {"action": "minuteur_arreter"})[0], e.inv(j, "POST", "action", {"action": "minuteur_arreter", "id": e.h.horloge.status()["minuteurs"][0]["id"]})[0]]
    verifier("I8", r[0] == 200 and r[1] == 409 and r[2] >= 400 and [y["nom"] for y in e.h.horloge.status()["minuteurs"]] == ["Four"], "il n'arrête que le sien", r)
    r = [e.inv(j, "POST", "action", {"action": "message", "texte": v})[0] for v in ("", "x" * 101, 5, "Salut <b>vous</b>", "encore")]
    msg = json.dumps(e.h.ecran_vivant.status() if hasattr(e.h.ecran_vivant, "status") else {}, ensure_ascii=False)
    verifier("I9", r == [400, 400, 400, 200, 429] and "Invité : Salut" in msg, "message : 100 caractères, un par minute, signé « Invité »", (r, msg[:300]))
    j2 = e.entrer(code, client="192.168.1.63")[1]["jeton"]
    verifier("I10", e.inv(j2, "POST", "action", {"action": "message", "texte": "bis"})[0] == 429, "se reconnecter ne donne pas un message de plus")
    r = [e.inv(j, "POST", "action", b)[0] for b in ({"action": "eteindre"}, {"action": "app"}, {"action": ["musique"]}, {}, {"action": "_a_musique"}, {"action": "__init__"})]
    verifier("I11", r == [400] * 6, "actions hors liste : refusées", r)
    autres = [("GET", "/api/etat"), ("GET", "/api/apps"), ("GET", "/api/activite"), ("GET", "/api/appareils"), ("GET", "/api/presence"), ("GET", "/api/photos"), ("GET", "/api/connexions"), ("GET", "/api/pieces"), ("GET", "/api/horloge"), ("GET", "/api/raccourcis"),
              ("POST", "/api/tour/eteindre"), ("POST", "/api/horloge"), ("POST", "/api/musique"), ("POST", "/api/terminal"), ("POST", "/api/auth/pin"), ("POST", "/api/apps/minecraft/demarrer")]
    r = {x: e.inv(j) and e.req(x[0], x[1], {}, token=j, client="192.168.1.60")[0] for x in autres}
    verifier("I12", set(r.values()) <= {401, 404, 405} and r[("GET", "/api/etat")] == 401, "son jeton n'ouvre aucune autre route", r)
    # essais de codes
    f = Essai()
    c = f.inviter()["code"]
    r = [f.entrer("%08d" % (31415926 + k))[0] for k in range(12)]
    verifier("I13", r[:5] == [401] * 5 and r[-1] == 429, "essais de codes : bloqués après cinq ratés, comme le code PIN", r)
    verifier("I14", f.req("POST", "/api/auth/connexion", {"pin": PIN}, client="192.168.1.60")[0] == 200, "le code PIN de ce même appareil n'est pas bloqué : deux portes, deux compteurs")
    f = Essai()
    c = f.inviter()["code"]
    f.dits.clear()
    r = [f.entrer("%08d" % (31415926 + k), client="192.168.3.%d" % (k // 4))[0] for k in range(24)]      # 20 ratés : toute la porte des invités se ferme
    a = f.entrer(c, client="192.168.1.63")[0], f.req("POST", "/api/auth/connexion", {"pin": PIN}, client="192.168.1.40")[0]
    verifier("I27", 429 in r and a == (429, 200) and len(f.dits) == 1 and "d'invité" in f.dits[0]["texte"] and "PIN n'est pas concerné" in f.dits[0]["texte"], "A73-02 : 20 faux codes d'invité ferment leur porte, jamais celle du code PIN ; l'alerte dit laquelle", (a, [x["texte"] for x in f.dits]))
    f = Essai()
    c = f.inviter()["code"]
    [f.req("POST", "/api/auth/connexion", {"pin": "7392%02d" % k}, client="192.168.4.%d" % (k // 4)) for k in range(24)]
    a = f.req("POST", "/api/auth/connexion", {"pin": PIN}, client="192.168.1.41")[0], f.entrer(c)[0]
    verifier("I28", a == (429, 200), "et l'inverse : 20 faux codes PIN ne ferment pas la porte des invités", a)
    f = Essai()
    c = f.inviter()["code"]
    for _ in range(3):
        f.req("POST", "/api/auth/connexion", {"pin": "111222"}, client="192.168.1.60")
        f.entrer(c)
    r = [f.req("POST", "/api/auth/connexion", {"pin": "111222"}, client="192.168.1.60")[0] for _ in range(4)]
    verifier("I15", 429 in r, "un code d'invité juste n'efface pas les ratés du code PIN", r)
    verifier("I16", f.entrer(c, local=True)[0] in (403, 429), "pas depuis l'écran de la tour")
    vide = Essai()
    a, b = vide.entrer("12345678"), e.entrer("87654321", client="192.168.1.64")
    verifier("I17", (a[0], a[1]["erreur"]) == (b[0], b[1]["erreur"]) == (401, "Code incorrect."), "la réponse ne dit pas s'il existe un code en cours", (a, b))
    # fin
    f = Essai()
    c = f.inviter(duree="1h")
    j = f.entrer(c["code"])[1]["jeton"]
    f.avance(3590, 60)
    a = f.inv(j)[0]
    f.avance(20)
    verifier("I18", a == 200 and f.inv(j)[0] == 401 and f.entrer(c["code"])[0] == 401 and f.n.state.get("codes_invites") == {"liste": []}, "à l'heure dite : la page se ferme, le code ne marche plus, il n'en reste rien", (a, f.n.state.get("codes_invites")))
    f = Essai()
    f.entrer(f.inviter(duree="1h")["code"])
    f.s.t -= 40 * J                                             # l'horloge recule
    x = len(f.h.codes_invites.actifs())
    f = Essai()
    j = f.entrer(f.inviter(duree="1h")["code"])[1]["jeton"]
    f.s.m += 3700                                               # l'heure affichée n'a pas bougé, le temps a passé
    verifier("I19", x == 0 and f.inv(j)[0] == 401, "reculer ou figer l'horloge ne prolonge rien", x)
    # A73-04 : coupure de courant : la tour redémarre à une heure d'avant la création du code
    f = Essai()
    c = f.inviter(duree="7j")
    n = Essai(t=f.s.t - 1800)
    n.n.state.set("codes_invites", copy.deepcopy(f.n.state.get("codes_invites")))
    n.s.files.pop("/run/systemd/timesync/synchronized", None)
    n.avance(1200, 30)
    a = n.entrer(c["code"])[0]
    n.s.t = f.s.t + 1300                                      # le réseau rend l'heure
    n.s.files["/run/systemd/timesync/synchronized"] = ""
    n.avance(60, 30)
    b = n.entrer(c["code"])[0]
    loin = Essai(t=f.s.t + 300 * J)                           # une heure folle, en avance, pas encore sûre : rien n'est effacé non plus
    loin.n.state.set("codes_invites", copy.deepcopy(f.n.state.get("codes_invites")))
    loin.s.files.pop("/run/systemd/timesync/synchronized", None)
    loin.avance(120, 30)
    garde_ = len(loin.n.state.get("codes_invites")["liste"])
    verifier("I29", (a, b, garde_) == (401, 200, 1), "A73-04 : heure fausse au démarrage : le code est refusé pour l'instant, puis remarche ; jamais effacé", (a, b, garde_))
    # A73-03 : la nuit, et la file de messages
    f = Essai()
    js = [f.entrer(f.inviter(nom="N%d" % q)["code"], client="192.168.1.%d" % (60 + q))[1]["jeton"] for q in range(3)]
    f.h.screen.asleep = True if not isinstance(getattr(type(f.h.screen), "asleep", None), property) else f.h.screen.asleep
    f.h.maison.nuit = lambda *a_, **k_: {"en_cours": True, "mode": "eteint"}
    r = []
    for q in range(6):
        r.append(f.inv(js[q % 3], "POST", "action", {"action": "message", "texte": "Coucou %d" % q})[0])
        f.avance(61)
    m = [x["par"] for x in f.h.ecran_vivant.file]
    just = f.ecran("POST", "/api/ecran-vivant", {"action": "message", "texte": "De Justin"})[0]
    verifier("I30", r.count(200) == 2 and set(r) == {200, 409} and len(m) == 2 and just == 200, "A73-03 : la nuit, deux messages d'invités attendent au plus, tous codes confondus ; celui de Justin passe toujours", (r, m, just))
    vieux = f.h.screen.last = -1.0
    f.inv(js[0], "POST", "action", {"action": "minuteur", "minutes": 1})
    f.avance(61)
    f.h.horloge.tick()
    a = f.h.horloge.sonnerie, f.h.horloge.ecran_a_rallumer() if hasattr(f.h.horloge, "ecran_a_rallumer") else f.h.horloge.sonne(), list(f.h.horloge._rallumages), f.h.screen.last
    f.h.horloge._taire()
    f.ecran("POST", "/api/horloge", {"action": "minuteur", "duree_s": 60, "nom": "Four"})
    f.avance(61)
    f.h.horloge.tick()
    b = f.h.horloge.sonnerie, f.h.horloge.sonne(), len(f.h.horloge._rallumages)
    verifier("I31", a[0] and a[0]["nom"] == "Invité" and not a[1] and a[2] == [] and a[3] == vieux and b[0]["nom"] == "Four" and b[1] and b[2] == 1, "A73-03 : la nuit, le minuteur d'un invité sonne sans rallumer l'écran et ne prend aucun rallumage ; celui de Justin rallume", (a, b))
    f = Essai()
    c = f.inviter(duree="7j")
    j = f.entrer(c["code"])[1]["jeton"]
    r = f.tel("POST", "/api/codes-invites", {"action": "revoquer", "id": c["id"]})[0]
    verifier("I20", r == 200 and f.inv(j)[0] == 401 and f.entrer(c["code"])[0] == 401, "retiré : tout de suite")
    r = []
    for geste in ("/api/auth/deconnexion-partout", "/api/auth/pin"):
        f = Essai()
        c = f.inviter()["code"]
        j = f.entrer(c)[1]["jeton"]
        r.append((f.tel("POST", geste, {"ancien": PIN, "pin": "605938"} if geste.endswith("pin") else {})[0], f.inv(j)[0], f.entrer(c)[0]))
    verifier("I21", r == [(200, 401, 200), (200, 401, 401)], "« déconnecter partout » ferme leurs pages ; changer le code PIN retire aussi les codes (A73-05)", r)
    f = Essai()                                              # A73-19 : un invité pendant une sonnerie qui n'est pas la sienne
    j = f.entrer(f.inviter()["code"])[1]["jeton"]
    f.ecran("POST", "/api/horloge", {"action": "minuteur", "duree_s": 60, "nom": "Four"})
    f.inv(j, "POST", "action", {"action": "minuteur", "minutes": 30})
    f.avance(61)
    f.h.horloge.tick()
    a = f.h.horloge.sonnerie["nom"]
    r = f.inv(j, "POST", "action", {"action": "minuteur_arreter"})[0]
    r2 = f.inv(j, "POST", "action", {"action": "minuteur_arreter"})[0]
    verifier("I32", a == "Four" and r == 200 and r2 == 409 and f.h.horloge.sonnerie and f.h.horloge.sonnerie["nom"] == "Four", "A73-19 : « Arrêter » d'un invité ne fait jamais taire une sonnerie de Justin", (a, r, r2, f.h.horloge.sonnerie))
    f = Essai()                                              # A73-19 : l'heure murale seule finit un code (temps écoulé pas encore atteint)
    j = f.entrer(f.inviter(duree="1h")["code"])[1]["jeton"]
    f.s.t += 3700
    verifier("I33", f.inv(j)[0] == 401, "A73-19 : l'heure de la tour suffit à finir un code")
    f = Essai()
    k = [f.inviter(nom="N%d" % q) for q in range(4)]
    x = [f.tel("POST", "/api/codes-invites", dict({"action": "creer", "nom": "A", "duree": "1h", "droits": ["accueil"]}, **b))[0] for b in ({"duree": "30j"}, {"duree": 5}, {"droits": []}, {"droits": ["reglages"]}, {"droits": ["jeu", "jeu"]}, {"droits": "jeu"}, {"nom": ""}, {"nom": "x" * 25}, {"code": "12345678"})]
    verifier("I22", "code" in k[2] and k[3].get("code") == "plein" and x == [400] * 9, "trois codes au plus ; durée, droits et champs hors liste : refusés", (k[3], x))
    c = k[0]["code"]
    js = [f.entrer(c, client="192.168.2.%d" % q)[1].get("jeton") for q in range(7)]
    verifier("I23", [f.inv(q)[0] for q in js] == [401] * 2 + [200] * 5, "cinq appareils par code : la plus ancienne page laisse sa place", len(js))
    x = [f.inv(js[-1], "POST", "action", {"action": "musique", "commande": "suivant"})[0] for _ in range(90)]
    verifier("I24", x[0] == 200 and 429 in x, "un invité qui s'acharne est freiné", x.count(200))
    verifier("I25", all(f.req("GET", "/api/invite/etat", None, token=q)[0] == 401 for q in (f.sess, "", None, "ydzi_" + "A" * 43, 5, "ydzi_")), "ni une vraie session, ni un jeton forgé n'entre par la porte des invités")
    f.inv(js[-1], "POST", "deconnexion", {})
    verifier("I26", f.inv(js[-1])[0] == 401, "« Partir » ferme la page")


# ===================================================================================================== X. emporter ses réglages
SECRETS = {"pin": "pbkdf2$SECRETPIN", "cle_tour": "SECRETCLE", "raccourcis_siri": {"liste": [{"x": "SECRETJETON"}]}, "notifications": {"ntfy": {"actif": True, "sujet": "SECRETSUJET", "serveur": "https://SECRETNTFY.exemple.fr"}, "discord": {"actif": True, "url": "https://SECRETDISCORD"}, "types": {"pin": True}},
           "wifi": {"mdp": "SECRETWIFI"}, "partages": {"mdp": "SECRETSMB"}, "sauvegarde": {"mdp": "SECRETSAUV"}, "calendriers": [{"url": "https://SECRETICAL"}], "visiteur": {"secret": "SECRETVISITE"}}


def remplir(e):
    p = lambda r, **b: e.tel("POST", "/api/" + r, b)      # noqa: E731
    r = [p("tableau", action="note", texte="Rendre le livre", couleur="jaune"), p("tableau", action="compte", nom="Vacances", date="2027-02-13"), p("tableau", action="favori", nom="Lessive", duree_s=2700),
         p("quotidien", action="regler", nom="Poubelles", heure="19:00", frequence="semaine", jours=["lun"]), p("quotidien", action="anniversaire", genre="anniversaire", nom="Sam", jour=3, mois=5),
         p("horloge", action="reveil_regler", heure="07:15", jours=["lun", "mar"], nom="École"), p("courses", action="ajouter", nom="Pain", quantite="2"), p("pieces", action="piece", nom="Salon", icone="tv"),
         p("sondes", action="cible", nom="NAS", type="tcp", adresse="nas.local", port=445), p("donnees", forfait_go=80, jour=5),
         p("routines", action="routine", nom="Soir", icone="moon", actions=[{"type": "musique", "commande": "pause"}]),
         p("accueil", appareil="tel", tuiles=[["postit", "g"], ["tour", "p"]])]      # 1.0.75
    return [x[0] for x in r]


def section_transfert():
    e = Essai()
    codes = remplir(e)
    liste = e.h.routines.liste()
    e.n.state.set_plusieurs({k: v for k, v in SECRETS.items() if k not in ("pin", "cle_tour", "raccourcis_siri")})
    c, r = e.tel("POST", "/api/configuration", {"action": "exporter", "phrase": PHRASE})
    f = r["fichier"]
    clair = TR.dechiffrer(e.s, f, PHRASE)
    verifier("X1", set(codes) == {200} and c == 200 and set(clair["sections"]) == set(TR.IDS) and "Rendre le livre" not in f and "nas.local" not in f, "export : toutes les sections, illisible sans la phrase", (c, codes))
    t = json.dumps(clair)
    interdits = re.findall(r"SECRET[A-Z]+", t) + [x for x in (e.n.state.get("pin"), e.n.state.get("cle_tour"), PHRASE) if x and x in t]
    verifier("X2", not interdits, "aucun secret dans le fichier, même déchiffré", interdits)
    argv = [a for a in e.lances if a[0] == "openssl"]
    verifier("X3", argv and not any(PHRASE in x or re.fullmatch(r"[0-9a-f]{64}", x) for a in argv for x in a), "ni phrase ni clé dans une ligne de commande", argv)
    r = [e.tel("POST", "/api/configuration", {"action": "exporter", "phrase": p})[0] for p in ("court", "a" * 20, "123456789012", 5, None, "x" * 201, "abc\ndefghijkl")]
    verifier("X4", r == [400] * 7, "phrase trop faible ou mal formée : refusée", r)
    apercu = lambda q, fichier, phrase=PHRASE: (q.h.transfert.debit.vus.clear(), q.tel("POST", "/api/configuration", {"action": "apercu", "fichier": fichier, "phrase": phrase}))[1]      # noqa: E731
    d = json.loads(f)
    abimes = {"phrase": apercu(e, f, "cheval orange fenêtre 13")}
    for k, v in {"donnees": d["donnees"][:-8] + "AAAAAAA=", "sel": "0" * 32, "signature": "0" * 64, "format": 2, "kdf": dict(d["kdf"], n=2), "kdf2": None, "ydz": "autre"}.items():
        abimes[k] = apercu(e, json.dumps(dict(d, **({"kdf": {"n": 2 ** 30, "r": 8, "p": 1, "nom": "scrypt"}} if k == "kdf2" else {k: v}))))
    for k, v in {"vide": "", "liste": "[]", "imbrique": "[" * 100000, "nombre": 5, "plus": json.dumps(dict(d, x=1))}.items():
        abimes[k] = apercu(e, v)
    verifier("X5", all(x[0] == 400 for x in abimes.values()), "fichier modifié, tronqué, forgé, ou mauvaise phrase : refusé", {k: v[0] for k, v in abimes.items()})

    # un autre Pi
    b = Essai()
    b.tel("POST", "/api/tableau", {"action": "note", "texte": "À moi", "couleur": "bleu"})
    avant = copy.deepcopy(b.n.state.d)
    b.ecrits.clear()
    c, a = apercu(b, f)
    noms = {s["id"]: s for s in a["sections"]}
    verifier("X6", c == 200 and b.n.state.d == avant and not [p for p, _ in b.ecrits if "connexions" not in p and "activite" not in p], "l'aperçu n'écrit rien", b.ecrits)
    verifier("X7", any("Ajouté : Post-it « Rendre le livre »" in x for x in noms["tableau"]["changements"]) and any("Retiré : Post-it « À moi »" in x for x in noms["tableau"]["changements"]), "l'aperçu dit ce qui s'ajoute et ce qui part", noms["tableau"])
    x = {"action": "importer", "apercu": a["apercu"], "sections": ["tableau", "sondes"]}
    r1 = b.tel("POST", "/api/configuration", x)[0]
    r2 = b.deux("/api/configuration", x)
    n = b.h.tableau._lire()["notes"]
    verifier("X8", r1 == 428 and r2[0] == 200 and [q["texte"] for q in n] == ["Rendre le livre"], "import en deux temps, sections cochées seulement", (r1, r2, n))
    change = {k for k in set(avant) | set(b.n.state.d) if avant.get(k) != b.n.state.d.get(k)}
    verifier("X9", change <= {"tableau", "sondes"}, "rien d'autre n'a bougé dans l'état", change)
    verifier("X10", [q["actif"] for q in b.h.sondes.cibles()] == [False], "une sonde importée arrive éteinte")
    verifier("X11", b.deux("/api/configuration", x)[0] == 409, "le même aperçu ne sert pas deux fois")
    r = b.deux("/api/configuration", {"action": "annuler"})
    verifier("X12", r[0] == 200 and {k: v for k, v in b.n.state.d.items() if k in ("tableau", "sondes")} == {k: v for k, v in avant.items() if k in ("tableau", "sondes")}, "annuler : tout revient comme avant", r)
    verifier("X13", b.deux("/api/configuration", {"action": "annuler"})[0] == 409, "une seule fois")
    a = apercu(b, f)[1]
    autre = b.ouvrir(client="192.168.1.44")
    r = b.deux("/api/configuration", dict(x, apercu=a["apercu"]), token=autre)[0]
    b.avance(601)
    verifier("X14", r == 409 and b.deux("/api/configuration", dict(x, apercu=a["apercu"]))[0] == 409, "aperçu d'une autre session, ou vieux de dix minutes : refusé", r)

    def plein(*z, **k):
        raise OSError(28, "plein")

    # A73-13 : phrases faciles
    r = {p: e.tel("POST", "/api/configuration", {"action": "exporter", "phrase": p})[0] for p in ("azertyuiopqs", "motdepasse12", "m0tdepasse2026", "Justin2026!!", "passwordpassword", "aaaaaaaabcde", "abcabcabcabc", "wxcvbnwxcvbn", "Marseille-Paris-2026", "1234567890ab", "toulouse-toulouse-31")}
    verifier("X24", set(r.values()) == {400}, "phrases faciles (mots courants, suites de clavier, répétitions, noms de la maison) : refusées", r)
    e.h.transfert.debit.vus.clear()
    r = {p: e.tel("POST", "/api/configuration", {"action": "exporter", "phrase": p, "sections": ["courses"]})[0] for p in ("zigzag banane tortue", "vélo citron lampe", "correct horse battery staple")}
    verifier("X25", set(r.values()) == {200}, "trois mots sans rapport : acceptées", r)

    # A73-12 : l'aperçu est une vraie différence
    b = Essai()
    remplir(b)
    b.tel("POST", "/api/wol", {"nom": "Portable", "mac": "02:00:00:00:00:11", "diffusion": "192.168.1.255", "ip": "192.168.1.50"})
    b.tel("POST", "/api/routines", {"action": "auto", "nom": "Le soir", "actif": True, "declencheur": {"type": "soleil", "quand": "coucher", "decalage": 0, "jours": ["lun", "ven"]}, "quoi": {"action": {"type": "notification", "texte": "bonsoir"}}})
    sien = TR.Ombre(b.h)
    propre = {i: exp(sien) for i, _, _, exp, _, _, _ in TR.SECTIONS}
    verifier("X26", len(propre["pcs"]["pcs"]) == 1 and len(propre["routines"]["automatisations"]) == 1, "la tour d'essai a un PC et une automatisation", propre["routines"])
    c, a = apercu(b, TR.chiffrer(b.s, {"t": 1, "sections": propre}, PHRASE))
    dits = {s["id"]: s["changements"] for s in a["sections"]}
    verifier("X27", all("« allumé »" in x or "allumé : non" in x for v in dits.values() for x in v) and all(not v for k, v in dits.items() if k != "sondes"), "son propre export : rien ne change, sauf les sondes, qui arrivent éteintes (et c'est dit)", dits)
    # chaque valeur du fichier, modifiée une par une : si l'état change, c'était annoncé ; et la phrase parle du bon champ
    routine = propre["routines"]["routines"][0]
    cas = {"ip": ("pcs", lambda d: d["pcs"][0].update(ip="192.168.1.66"), "adresse IP"), "diffusion": ("pcs", lambda d: d["pcs"][0].update(diffusion="192.168.1.254"), "diffusion"), "mac": ("pcs", lambda d: d["pcs"][0].update(mac="02:00:00:00:00:12"), "MAC"),
           "actions": ("routines", lambda d: d["routines"][0].update(actions=[{"type": "mode", "mode": "absent", "duree": None}]), "Changer de mode"),
           "horaire": ("routines", lambda d: d["routines"][0].update(horaire={"actif": True, "heure": "22:00", "jours": ["lun", "ven"]}), "22:00"), "declencheur": ("routines", lambda d: d["automatisations"][0].update(declencheur={"type": "heure", "heure": "03:00", "jours": ["lun", "ven"]}), "03:00"),
           "quoi": ("routines", lambda d: d["automatisations"][0].update(quoi={"action": {"type": "musique", "commande": "suivant"}}), "Musique"), "eco": ("donnees", lambda d: d.update(eco_auto80=True), "80"), "port": ("sondes", lambda d: d["cibles"][0].update(port=446), "446"),
           "adresse": ("sondes", lambda d: d["cibles"][0].update(adresse="nas2.local"), "nas2.local"), "aube": ("reveils", lambda d: d["reveils"][0].update(aube=30), "aube"), "avance": ("rappels", lambda d: d["dates"][0].update(avance=1), "avance"),
           "jours": ("rappels", lambda d: d["rappels"][0].update(jours=["mar"]), "mar"), "couleur": ("tableau", lambda d: d["notes"][0].update(couleur="bleu"), "bleu"), "icone": ("pieces", lambda d: d["pieces"][0].update(icone="moon"), "icône")}
    faux = {}
    for nom, (sec, faire, dit) in cas.items():
        d = copy.deepcopy(propre)
        faire(d[sec])
        c, a = apercu(b, TR.chiffrer(b.s, {"t": 1, "sections": {sec: d[sec]}}, PHRASE))
        ch = [x for x in a["sections"][0]["changements"]] if c == 200 else [str(a)]
        if not any(dit in x for x in ch):
            faux[nom] = (ch, a["sections"][0]["refuses"] if c == 200 else "")
    verifier("X28", not faux, "PC, routine, automatisation, forfait, sonde, réveil, rappel… : %d changements d'un seul champ, tous annoncés en clair" % len(cas), faux)

    def feuilles(v, ch=()):
        if isinstance(v, dict):
            for k in v:
                yield from feuilles(v[k], ch + (k,))
        elif isinstance(v, list):
            for k in range(len(v)):
                yield from feuilles(v[k], ch + (k,))
            yield ch + ("+",) if v else ch
        else:
            yield ch
    essais_, muets = 0, []
    brut = lambda h, sec: {k: h.notifs.reglages()["types"] if k == TR.CLE_NOTIFS else getattr(h, "node", h).state.get(k) for s in TR.SECTIONS if s[0] == sec for k in s[2]}      # noqa: E731

    def sans_date(v):
        return {k: sans_date(x) for k, x in v.items() if k not in ("modifie", "id")} if isinstance(v, dict) else [sans_date(x) for x in v] if isinstance(v, list) else v
    base, origine = {}, {}
    for sec in TR.IDS:
        o, _ = b.h.transfert._rejouer(propre, [sec])
        base[sec] = brut(o, sec)
        origine[sec] = brut(b.h, sec)
    for sec in TR.IDS:
        for ch in list(feuilles(propre[sec])):
            for neuf in (True, False, 0, 1, 7, 45, "", "x", "08:08", "bleu", "2027-01-01", "exemple.fr", "02:00:00:00:00:77", None, []):
                d = copy.deepcopy(propre[sec])
                p = d
                for k in ch[:-1]:
                    p = p[k]
                if ch[-1] == "+":
                    p.append(copy.deepcopy(p[0]))
                    if isinstance(p[-1], dict) and "nom" in p[-1]:
                        p[-1]["nom"] = "Copie"
                else:
                    p[ch[-1]] = neuf
                o, _, diff = b.h.transfert._comparer({sec: d}, [sec])
                essais_ += 1
                # comparé à l'import de son propre export : tout écart de l'état brut doit avoir changé la différence montrée
                # (une valeur refusée laisse la clé telle qu'elle était : rien n'a changé non plus)
                if any(sans_date(v) not in (sans_date(base[sec][k]), sans_date(origine[sec][k])) for k, v in brut(o, sec).items()) and not [x for x, _ in diff[sec] if x not in dits[sec]]:
                    muets.append((sec, ch, neuf))
                if ch[-1] == "+":
                    break
    verifier("X29", essais_ > 700 and not muets, "%d fichiers, une valeur changée chacun : l'état ne change jamais sans une ligne d'aperçu" % essais_, muets[:12])
    # ce qui a changé entre l'aperçu et la confirmation
    c, a = apercu(b, f)
    y = {"action": "importer", "apercu": a["apercu"], "sections": ["tableau"]}
    bon = b.tel("POST", "/api/configuration", y)[1]["bon"]
    b.tel("POST", "/api/tableau", {"action": "note", "texte": "Entre-temps", "couleur": "bleu"})
    avant = copy.deepcopy(b.n.state.d)
    c, r = b.tel("POST", "/api/configuration", y, bon=bon)
    ok = c == 409 and r["code"] == "apercu_change" and any("Entre-temps" in x for x in r["apercu"]["sections"][0]["changements"]) and b.n.state.d == avant
    r2 = b.deux("/api/configuration", {"action": "importer", "apercu": r.get("apercu", {}).get("apercu"), "sections": ["tableau"]})
    verifier("X30", ok and r2[0] == 200, "un réglage a bougé depuis l'aperçu : rien n'est importé, l'aperçu est refait et peut être confirmé", (c, r, r2))
    # deux imports confirmés ensemble
    c, a = apercu(b, f)
    y = [{"action": "importer", "apercu": a["apercu"], "sections": [x]} for x in ("tableau", "courses")]
    bs = [b.tel("POST", "/api/configuration", x)[1]["bon"] for x in y]
    porte, vrai, codes = threading.Barrier(2, timeout=10), b.h.transfert._comparer, []
    b.h.transfert._comparer = lambda *z: (time.sleep(0.3), vrai(*z))[1]

    def aller(k):
        porte.wait()
        codes.append(b.tel("POST", "/api/configuration", y[k], bon=bs[k])[0])
    fils = [threading.Thread(target=aller, args=(k,)) for k in (0, 1)]
    [x.start() for x in fils], [x.join() for x in fils]
    b.h.transfert._comparer = vrai
    verifier("X31", sorted(codes) == [200, 409], "deux imports confirmés en même temps : un seul passe", codes)
    # A73-15 : l'import rate à chacune de ses trois écritures : rien ne change, et « annuler » garde l'import d'avant, ou n'est pas proposé
    r = []
    for panne in ("neuf", "etat", "renommer"):
        for deja in (False, True):
            b = Essai()
            if deja:
                a = apercu(b, f)[1]
                b.deux("/api/configuration", {"action": "importer", "apercu": a["apercu"], "sections": ["courses"]})
            a = apercu(b, f)[1]
            y = {"action": "importer", "apercu": a["apercu"], "sections": ["tableau"]}
            bon, avant, w, rn = b.tel("POST", "/api/configuration", y)[1]["bon"], copy.deepcopy(b.n.state.d), b.s.write, b.s.renommer
            b.s.write = lambda p_, d_, mode=None: plein() if panne == "neuf" and str(p_).endswith(".neuf") or panne == "etat" and str(p_).endswith("etat.json") else w(p_, d_, mode)
            b.s.renommer = (lambda *z: plein()) if panne == "renommer" else rn
            c = b.tel("POST", "/api/configuration", y, bon=bon)[0]
            b.s.write, b.s.renommer = w, rn
            an = b.tel("GET", "/api/configuration")[1]["annulable"]
            r.append((panne, deja, c == 507, b.n.state.d == avant, (an or {}).get("sections") == (["courses"] if deja else None), not [p_ for p_ in b.s.files if str(p_).endswith(".neuf")]))
    verifier("X35", all(all(x[2:]) for x in r), "A73-15 : carte pleine à chaque étape : rien ne change, « annuler » n'est jamais proposé à tort, l'import d'avant reste annulable", [x for x in r if not all(x[2:])])
    # A73-14 : l'essai à blanc ne touche pas au vrai hub
    b = Essai()
    remplir(b)
    apps = b.n.apps
    avant = (b.h.agenda._version, apps.avant_commande, copy.deepcopy(b.n.state.d), len(b.h.relais), b.h.routines.sur_action, copy.deepcopy(b.h.modes.etat()) if callable(getattr(b.h.modes, "etat", None)) else None)
    b.ecrits.clear(), b.lances.clear(), b.dits.clear()
    for _ in range(3):
        apercu(b, f)
    apres = (b.h.agenda._version, apps.avant_commande, copy.deepcopy(b.n.state.d), len(b.h.relais), b.h.routines.sur_action, copy.deepcopy(b.h.modes.etat()) if callable(getattr(b.h.modes, "etat", None)) else None)
    verifier("X32", avant == apres and [x for x in b.lances if x[0] != "openssl"] == [] and not b.dits and not [p for p, _ in b.ecrits if "activite" not in p and "connexions" not in p], "trois aperçus : ni le vrai hub (agenda, crochet des apps, relais), ni un fichier, ni une commande", (avant[0], apres[0]))
    o, r = TR.Ombre(b.h), []
    for fn in (lambda: o.minecraft, lambda: o.agent, lambda: o.modes.changer, lambda: setattr(o.modes, "version", 3), lambda: o.node.apps.maitrise.regler):
        try:
            fn()
            r.append("passé")
        except TR.HorsOmbre:
            r.append("arrêté")
    verifier("X33", r == ["arrêté"] * 5, "un module qui voudrait autre chose du vrai hub est arrêté", r)
    # la marque « Permettre quand même » n'arrive jamais
    forte = {"nom": "Forte", "actif": True, "declencheur": {"type": "telephone", "sens": "arrivee"}, "quoi": {"action": {"type": "pc", "cible": "pc"}}, "delai_min": 5, "vacances": False, "absent": True, "tiers": ["pc:pc::"]}
    c, a = apercu(b, TR.chiffrer(b.s, {"t": 1, "sections": {"routines": {"routines": [], "automatisations": [forte, dict(forte, tiers=True, nom="Forte 2")]}}}, PHRASE))
    r = b.deux("/api/configuration", {"action": "importer", "apercu": a["apercu"], "sections": ["routines"]})
    l = b.h.automatismes.liste()
    verifier("X34", r[0] == 200 and len(l) == 2 and not any(x["actif"] or x["tiers"] for x in l) and any("Permettre quand même" in x for x in a["sections"][0]["refuses"]), "automatisation qui touche un PC : arrive éteinte, sans la marque, et l'aperçu le dit", (r, l, a["sections"][0]["refuses"]))

    # un fichier hostile, bien signé
    bonne = {"nom": "R1", "icone": "moon", "actions": liste[0]["actions"], "horaire": None}
    mal = {"tableau": {"notes": [{"texte": "x" * 5000}, {"texte": 5}, 7, {"texte": "ok", "couleur": "jaune", "id": "../../x"}] + [{"texte": "n%d" % k} for k in range(500)], "comptes": "x", "favoris": [{"nom": "F", "duree_s": 10 ** 12}]},
           "rappels": {"rappels": [{"nom": "R", "heure": "99:99", "frequence": "jour"}], "dates": [{"nom": "D", "jour": 40, "mois": 2, "genre": "x"}]}, "reveils": {"reveils": [{"heure": "7h"}], "notifier": "oui"},
           "courses": {"articles": [{"nom": "Pain"}, {"nom": "pain"}]}, "ecran": {"affichage": {"rotation_s": -5, "nuit_debut": "x", "pin": "0000", "galerie_ecran": "tout"}, "meteo": {"ville": "X", "lat": 1e9, "lon": 0}, "veille_min": 10 ** 9},
           "habitudes": {"pomodoro": {"travail": 10 ** 6}, "musique": {"action": "suivant"}}, "donnees": {"forfait_go": -1, "jour": 99}, "pcs": {"pcs": [{"nom": "P", "mac": "$(id)", "diffusion": "x"}, {"nom": "Q", "mac": "02:00:00:00:00:09", "diffusion": "192.168.1.255", "ip": ";id"}]},
           "routines": {"routines": [dict(bonne, ecran=True, jeton=True, id="abcdef01"), dict(bonne, nom="R2", actions=[{"type": "shell", "commande": "id"}])], "automatisations": [{"nom": "A", "quoi": {"type": "shell"}}]},
           "pieces": {"pieces": [{"nom": "Salon", "icone": "tv", "refs": ["mac:02:00:00:99:99:99", "../x", 5]}]},
           "sondes": {"cibles": [{"nom": "S", "type": "http", "adresse": "file:///etc/shadow"}, {"nom": "T", "type": "tcp", "adresse": "nas.local", "port": 22, "actif": True}]},
           "alertes": {"types": {"pin": False, "inventee": True, "sonde": "oui"}},
           "playlists": {"playlists": [{"nom": "P", "morceaux": [99]}]}, "favoris": {"favoris": [{"type": "page", "ref": "../x"}]}, "apparence": {"theme": "x"}, "accueil": {"dispositions": {"tel": [["<b>", "p"]], "pc": "x"}}, "pin": {"x": 1}, "cle_tour": {"y": 2}}
    b = Essai()
    avant = copy.deepcopy(b.n.state.d)
    mauvais = TR.chiffrer(b.s, {"t": -5, "sections": mal}, PHRASE)
    c, a = apercu(b, mauvais)
    refuses = {s["id"]: s["nb_refuses"] for s in a.get("sections", [])}
    verifier("X15", c == 200 and set(refuses) == set(TR.IDS) and all(refuses[k] for k in TR.IDS), "fichier hostile bien signé : lu, et chaque section dit ce qu'elle refuse", (c, refuses, a.get("erreur")))
    c, r = b.deux("/api/configuration", {"action": "importer", "apercu": a["apercu"], "sections": list(TR.IDS)})
    d = b.n.state.d
    ids = [q["id"] for q in b.h.tableau._lire()["notes"]]
    verifier("X16", c == 200 and len(ids) <= 60 and all(re.fullmatch(r"[0-9a-f]{8}", i) for i in ids) and (d.get("affichage") or {}).get("rotation_s") != -5 and d.get("affichage", {}).get("galerie_ecran") == avant.get("affichage", {}).get("galerie_ecran"), "bornes, identifiants et réglage des photos : tenus", (c, len(ids)))
    rs = b.h.routines.liste()
    verifier("X17", bool(rs) and [q["nom"] for q in rs] == ["R1"] and not any(q["ecran"] or q["jeton"] for q in rs) and not b.h.automatismes.liste(), "« lançable sans code » (écran ou Siri) n'arrive jamais ; une action hors liste non plus", [(q["nom"], q["ecran"], q["jeton"]) for q in rs])
    verifier("X18", d.get("pin") == avant.get("pin") and d.get("cle_tour") == avant.get("cle_tour") and "inventee" not in b.h.notifs.reglages()["types"], "ni le code PIN ni la clé de la tour ne viennent d'un fichier")
    verifier("X19", [(q["nom"], q["actif"]) for q in b.h.sondes.cibles()] == [("T", False)] and b.h.pieces.liste()[0]["refs"] == [] and not any("$" in json.dumps(q) for q in b.h.wol.targets()), "sondes, pièces, PC : les mêmes contrôles que les routes")
    change = {k for k in set(avant) | set(d) if avant.get(k) != d.get(k)} - {"routines_etat", "routines_faits"}
    permis = {k for s in TR.SECTIONS for k in s[2]} | {"notifications"}
    verifier("X20", all(k in permis or k.startswith("routines") for k in change), "rien hors de la liste des sections", change - permis)
    prives = {k: v for k, v in e.n.state.d.items() if k == "notifications"}
    b2 = Essai()
    b2.n.state.set("notifications", copy.deepcopy(SECRETS["notifications"]))
    a = apercu(b2, f)[1]
    b2.deux("/api/configuration", {"action": "importer", "apercu": a["apercu"], "sections": ["alertes"]})
    n = b2.n.state.get("notifications")
    verifier("X21", n["ntfy"]["sujet"] == "SECRETSUJET" and n["discord"]["url"] == "https://SECRETDISCORD" and prives, "importer les cases des alertes ne touche pas aux adresses", n)
    # disque plein pendant l'import : rien à moitié
    b = Essai()
    a = apercu(b, f)[1]
    avant, w = copy.deepcopy(b.n.state.d), b.s.write
    y = {"action": "importer", "apercu": a["apercu"], "sections": ["tableau", "courses"]}
    bon = b.tel("POST", "/api/configuration", y)[1]["bon"]

    b.s.write = plein
    c = b.tel("POST", "/api/configuration", y, bon=bon)[0]
    b.s.write = w
    notes = b.h.tableau._lire()["notes"]
    avant2 = b.deux("/api/configuration", dict(y, apercu=apercu(b, f)[1]["apercu"]))[0]
    vide = b.h.tableau._lire()["notes"]
    b.s.write = plein
    bon = b.tel("POST", "/api/configuration", {"action": "annuler"})[1]["bon"]
    k = b.tel("POST", "/api/configuration", {"action": "annuler"}, bon=bon)[0]
    b.s.write = w
    verifier("X23", avant2 == 200 and k == 507 and vide and b.deux("/api/configuration", {"action": "annuler"})[0] == 200 and b.h.tableau._lire()["notes"] == [], "disque plein pendant l'annulation : elle reste possible ensuite", (avant2, k))
    verifier("X22", c == 507 and notes == [], "disque plein : l'import échoue, rien n'est changé à moitié", c)


# ===================================================================================================== E. la page d'état
def section_page():
    e = Essai()
    v = e.h.visiteur
    os.makedirs(visiteur.DOSSIER_PUBLIC, exist_ok=True)
    f = os.path.join(visiteur.DOSSIER_PUBLIC, visiteur.NOM_PAGE)
    e.s.write = lambda p, d, mode=None: open(p, "w").write(d) if str(p).startswith(TMP) else SimSystem.write(e.s, p, d, mode)
    e.n.state.set("visiteur_actif", True)
    v.ecrire_public()
    verifier("E1", not os.path.exists(f) and visiteur.page_publique(e.h) is None, "éteinte au départ, même espace visiteurs ouvert : le fichier n'existe pas")
    r = e.tel("POST", "/api/visiteur", {"page": {"actif": True}})
    v.ecrire_public()
    verifier("E2", r[0] == 200 and set(visiteur.page_publique(e.h)) == {"maj"}, "allumée sans rien cocher : elle ne dit que l'heure", visiteur.page_publique(e.h))
    e.h.jeux = getattr(e.h, "jeux", None)
    visiteur_jeux, visiteur.jeux_publics = visiteur.jeux_publics, lambda hub, nodes=None: [{"nom": "Minecraft", "en_ligne": True, "adresse": "mc.exemple.fr", "joueurs": 2, "max": 10}]
    e.tel("POST", "/api/visiteur", {"page": {"tour": True, "jeu": True, "message": "Ouvert <b>samedi</b>"}})
    a = visiteur.page_publique(e.h)
    e.tel("POST", "/api/visiteur", {"page": {"adresse": True}})
    b = visiteur.page_publique(e.h)
    visiteur.jeux_publics = visiteur_jeux
    verifier("E3", set(a) == {"maj", "tout_va_bien", "jeux", "message"} and a["jeux"] == [{"nom": "Minecraft", "en_ligne": True}] and b["jeux"][0]["adresse"] == "mc.exemple.fr" and "joueurs" not in b["jeux"][0], "rien que les cases cochées, champ par champ", (a, b))
    r = [e.tel("POST", "/api/visiteur", {"page": x})[0] for x in ({"temperature": True}, {"tour": 1}, {"message": 5}, {"message": "x" * 161}, {"message": "x" * 9999}, {}, [], "x")]
    verifier("E4", all(x == 400 for x in r), "champ inventé, mauvais type, message trop long : refusés", r)
    x = [e.ecran("GET", "/api/visiteur"), e.ecran("POST", "/api/visiteur", {}), e.ecran("POST", "/api/visiteur/lien", {})]
    v2 = e.n.dispatch("GET", "/api/visiteur", {"complet": "1"}, None, {"local": True, "client": "x"})[0], e.tel("GET", "/api/visiteur")[1]
    verifier("E8", all("page" not in q[1] and q[1].get("lien_public") is None and q[1].get("lien_cache") for q in x) and v2[0] == 401 and "page" in v2[1], "A73-20 : l'écran sans code ne lit ni la composition de la page d'état, ni le lien secret ; un téléphone connecté, si", (x[0][1].keys(), v2[0]))
    # le vrai petit serveur des visiteurs
    port = port_libre()
    secret = json.load(open(visiteur.FICHIER_CONFIG))["secret"]
    cls = next(c for c in vars(visiteur).values() if isinstance(c, type) and issubclass(c, socketserver.TCPServer) and c.__module__ == "ydz.visiteur")
    srv = cls(os.path.join(SRC, "ui-visiteur"), "127.0.0.1", port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def lire(x):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", x, headers={"X-Forwarded-For": "203.0.113.9"})
        r_ = c.getresponse()
        t = r_.read()
        c.close()
        return r_.status, t
    base = "/g/%s/" % secret
    if os.path.exists(f):
        os.remove(f)
    a = [lire(base + x)[0] for x in ("page.json", "etat.html", "page.js")]
    open(f, "w").write('{"maj": 1}')
    b = [lire(base + x)[0] for x in ("page.json", "etat.html", "page.js")]
    c = [lire(x)[0] for x in ("/page.json", "/g/faux/page.json", base + "../page.json", base + "api/etat", base + "%2e%2e/page.json")]
    verifier("E5", a == [404] * 3 and b == [200] * 3, "éteinte : introuvable ; allumée : servie par l'espace visiteurs", (a, b))
    verifier("E6", all(x == 404 for x in c), "sans le lien secret : introuvable", c)
    js = open(os.path.join(SRC, "ui-visiteur", "page.js")).read()
    verifier("E7", "innerHTML" not in js and "textContent" in js, "la page n'écrit que du texte")
    srv.shutdown()


# ===================================================================================================== K. le flux d'événements
def section_flux(e, ports):
    e.h.auth.limiter = authmod.RateLimiter(e.s)
    e.n.state.set("verrou", {"inactivite_min": 15, "arriere_min": 5})
    j = e.ouvrir()

    def ouvrir(port, en):
        k = socket.create_connection(("127.0.0.1", port), timeout=10)
        k.sendall(("GET /api/events HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n%s\r\n" % (port, "".join("%s: %s\r\n" % x for x in en.items()))).encode())
        return k, k.recv(4096).decode("utf-8", "replace")
    k, t = ouvrir(ports["tour"], {"Authorization": "Bearer " + j})
    verifier("K1", " 200 " in t.split("\r\n")[0] and "text/event-stream" in t, "un téléphone qui présente sa session a le flux (défaut corrigé : 401 à chaque essai)", t[:200])
    e.n.events.publish("notification", {"niveau": "info", "texte": "bonjour"})
    recu = t
    fin = time.monotonic() + 8
    while "bonjour" not in recu and time.monotonic() < fin:
        recu += k.recv(65536).decode("utf-8", "replace")
    verifier("K2", "bonjour" in recu, "et il y reçoit les notifications")
    e.h.auth.logout(j)
    e.n.events.publish("notification", {"niveau": "info", "texte": "secret-apres"})
    recu, ferme = "", False
    k.settimeout(20)
    try:
        while True:
            b = k.recv(65536)
            if not b:
                ferme = True
                break
            recu += b.decode("utf-8", "replace")
            if "secret-apres" in recu:
                break
    except OSError:
        pass
    verifier("K3", ferme and "secret-apres" not in recu, "session fermée : le flux s'arrête avant le message suivant", (ferme, recu[-200:]))
    r = {nom: ouvrir(ports["tour"], en)[1].split("\r\n")[0] for nom, en in (("rien", {}), ("fausse", {"Authorization": "Bearer x"}), ("dans l'adresse", {}))}
    verifier("K4", all(" 401" in x for x in r.values()), "sans session : toujours 401", r)
    # le flux par écarts : fidèle, groupé, et muet quand rien ne bouge
    import random
    alea, faux = random.Random(73), []

    def valeur(p_=0):
        c_ = alea.randrange(9 if p_ < 3 else 6)
        return (None, True, False, 1, 1.0, "é<b>")[c_] if c_ < 6 else [valeur(p_ + 1) for _ in range(alea.randrange(4))] if c_ == 6 else {alea.choice("abcdef"): valeur(p_ + 1) for _ in range(alea.randrange(5))}

    def bouger(v_, p_=0):
        if isinstance(v_, dict) and v_ and alea.random() < 0.8:
            q_ = dict(v_)
            k_ = alea.choice(list(q_))
            if alea.random() < 0.2:
                del q_[k_]
            else:
                q_[k_] = bouger(q_[k_], p_ + 1)
            return q_
        if isinstance(v_, list) and v_ and alea.random() < 0.7:
            q_ = list(v_)
            q_[alea.randrange(len(q_))] = valeur(p_ + 1)
            return q_
        return valeur(p_ + 1)
    for _ in range(4000):
        a = {k_: valeur() for k_ in "abcdef"}
        b = {k_: v_ for k_, v_ in ((k_, bouger(v_) if alea.random() < 0.5 else v_) for k_, v_ in a.items()) if alea.random() > 0.05}
        d = json.loads(json.dumps(EC.ecart(a, b)))
        if json.dumps(EC.appliquer(a, d), sort_keys=True) != json.dumps(b, sort_keys=True) or bool(d) != (json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True)):
            faux.append((a, b, d))
    verifier("K7", not faux, "4 000 états au hasard : l'écart appliqué redonne exactement l'état, et n'est vide que s'ils sont pareils", faux[:1])
    e_ = {"heure": 1, "noeuds": [{"cpu": 3, "nom": "a"}], "horloge": {"minuteurs": []}}
    sv, envois = EC.Suivi(e_, 0.0), []
    for k_ in range(1, 61):                                  # une minute, un état par seconde, seules les mesures bougent
        sv.nouveau({"heure": k_, "noeuds": [{"cpu": k_ % 7, "nom": "a"}], "horloge": {"minuteurs": []}})
        d = sv.a_dire(float(k_))
        if d:
            envois.append((k_, d))
    calme = EC.Suivi(e_, 0.0)
    for k_ in range(1, 61):
        calme.nouveau(copy.deepcopy(e_))
        assert calme.a_dire(float(k_)) is None
    act = EC.Suivi(e_, 0.0)
    act.nouveau(dict(e_, heure=9))
    a = act.a_dire(3.0)
    act.nouveau(dict(e_, horloge={"minuteurs": [1]}))
    b = act.a_dire(1.5), act.a_dire(4.0)
    act.nouveau(dict(e_, horloge={"minuteurs": [2]}))
    c = act.a_dire(5.0), act.a_dire(6.0)
    verifier("K8", len(envois) == 10 and a is None and b[1] == {"horloge": [2, {"minuteurs": [1, [1]]}]} and c == (None, {"horloge": [2, {"minuteurs": [2, {"0": [1, 2]}]}]}), "au plus un envoi toutes les 2 s, les mesures toutes les 6 s, rien si rien ne bouge, rien de perdu", (len(envois), a, b, c))

    def suivre(port_, plus, secondes, faire=None):
        k_, t_ = ouvrir(port_, dict({"Authorization": "Bearer " + j2, "X-YDZ-Flux": "ecarts"}, **plus))
        k_.settimeout(0.3)
        fin_ = time.monotonic() + secondes
        n_ = 0
        while time.monotonic() < fin_:
            if faire and n_ < 8:
                faire(n_)
                n_ += 1
            try:
                b_ = k_.recv(262144)
                if not b_:
                    break
                t_ += b_.decode("utf-8", "replace")
            except OSError:
                pass
        k_.close()
        ev = [(x_.split("\n")[0][7:], json.loads(x_.split("data: ", 1)[1])) for x_ in t_.split("\r\n\r\n", 1)[1].split("\n\n") if x_.startswith("event: ")]
        return ev
    e.h.auth.limiter = authmod.RateLimiter(e.s)
    j2 = e.sess = e.ouvrir()
    ev = suivre(ports["tour"], {}, 7.0, lambda n_: (e.tel("POST", "/api/tableau", {"action": "note", "texte": "n%d" % n_, "couleur": "jaune"}), e.h.publier()))
    etat = ev[0][1]
    for q_, d in ev[1:]:
        if q_ == "ecart":
            etat = EC.appliquer(etat, d)
    vrai = json.loads(json.dumps(e.tel("GET", "/api/etat")[1]))
    diff = [k_ for k_ in vrai if k_ not in ("heure", "noeuds", "horloge", "quotidien", "affichage", "journee", "historique") and etat.get(k_) != vrai[k_]]
    verifier("K9", [q_ for q_, _ in ev].count("etat") == 1 and 1 <= sum(q_ == "ecart" for q_, _ in ev) <= 4 and not diff and [x_["texte"] for x_ in etat["tableau"]["notes"]][-1] == "n7", "en vrai HTTP : un état, puis des écarts groupés ; appliqués, ils donnent l'état de la tour", ([q_ for q_, _ in ev], diff))
    # A73-19 : mode Invités : l'écran garde son flux, sans aucune notification
    cle_ = {"X-YDZ-Local": e.s.files[authmod.LocalToken.KIOSK_FILE].strip()}

    def entendre(texte, avant=None):
        k_, t_ = ouvrir(ports["tour"], cle_)
        k_.settimeout(3)
        if avant:
            avant()
        time.sleep(0.3)
        e.n.events.publish("notification", {"niveau": "info", "texte": texte})
        e.n.events.publish("etat", e.h.snapshot(e.n.status()))
        try:
            while "event: etat" not in t_.split("\r\n\r\n", 1)[-1] or texte not in t_ and len(t_) < 400000:
                b_ = k_.recv(65536)
                if not b_:
                    break
                t_ += b_.decode("utf-8", "replace")
        except OSError:
            pass
        k_.close()
        return texte in t_
    a = entendre("colis-arrive")
    e.h.auth.limiter = authmod.RateLimiter(e.s)
    e.sess = e.ouvrir()
    r = e.tel("POST", "/api/invites", {"duree": "2h"})[0]
    b = entendre("colis-secret"), entendre("colis-secret-2")
    e.n.state.delete(CLE_MODE_INVITES)
    verifier("K6", a and r == 200 and b == (False, False), "A73-19 : en mode Invités, aucune notification dans le flux de l'écran", (a, r, b))
    j = e.ouvrir()
    gardes, codes = [], []
    for _ in range(e.n.events.MAX_CLIENTS + 2):
        x = ouvrir(ports["tour"], {"Authorization": "Bearer " + j})
        gardes.append(x[0])
        codes.append(x[1].split(" ")[1])
    ecran = ouvrir(ports["tour"], {"X-YDZ-Local": e.s.files[authmod.LocalToken.KIOSK_FILE].strip()})
    verifier("K5", "503" in codes and " 200 " in ecran[1].split("\r\n")[0], "des téléphones trop nombreux laissent sa place à l'écran de la tour", (codes, ecran[1][:60]))
    for x in gardes:
        x.close()


# ===================================================================================================== G. le simulateur ne sort pas
def section_garde():
    """A73-06 : en dernier : rien de ce qui précède n'a tenté de sortir ; puis chaque porte de sortie, essayée exprès."""
    from ydz import sim
    avant = list(sim.SORTIES_REFUSEES)
    verifier("G1", not avant, "tous ces essais : aucune connexion ni aucun nom hors de 127.0.0.1, même tentés", avant[:10])
    e = Essai()
    r = [e.s.tcp_ouvert("192.168.1.35", 22), e.s.tcp_ouvert("192.168.1.35", 445), e.s.http("GET", "http://192.168.1.35/"), e.s.http("GET", "https://exemple.fr/"), e.s.sonde("192.168.1.35", 80), e.h.wol._online("192.168.1.35") in (True, False, None)]
    verifier("G2", r == [False, False, (0, None), (0, None), None, True] and not sim.SORTIES_REFUSEES, "le simulateur répond de lui-même pour une adresse d'exemple, sans rien ouvrir", (r, sim.SORTIES_REFUSEES))
    refus_ = []
    for fn in (lambda: socket.create_connection(("192.168.1.35", 22), 0.2), lambda: socket.create_connection(("exemple.fr", 80), 0.2), lambda: socket.getaddrinfo("nas.local", 80),
               lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("192.168.1.255", 9)), lambda: sysapi.System.sonde(None, "192.168.1.35", 80, None, 0.2)):
        try:
            refus_.append(fn())
        except OSError as ex:
            refus_.append(type(ex).__name__)
    verifier("G3", refus_ == ["OSError", "gaierror", "gaierror", "OSError", None] and len(sim.SORTIES_REFUSEES) == 5, "et la garde refuse au niveau des sockets : TCP, noms, UDP", (refus_, sim.SORTIES_REFUSEES))


if __name__ == "__main__":
    voulues = next((a[10:].split(",") for a in sys.argv if a.startswith("--section=")), None)      # --section=verrou,invite : seulement celles-là
    tour = []
    for nom_, fn_ in (("defaut", section_defaut), ("acces", lambda: tour.extend(section_acces())), ("labo", section_labo), ("sondes", section_sondes), ("bilan", section_bilan), ("journal", section_journal), ("verrou", section_verrou),
                      ("bons", section_bons), ("invite", section_invite), ("transfert", section_transfert), ("page", section_page), ("flux", lambda: section_flux(*(tour or section_acces()))), ("garde", section_garde)):
        if voulues is None or nom_ in voulues:
            t_ = time.time()
            fn_()
            if voulues:
                print("      (%s : %.0f s)" % (nom_, time.time() - t_))
    print("\n%d contrôles bons, %d en échec%s" % (bons[0], len(echecs), " : " + ", ".join(echecs) if echecs else ". Tout est bon."), flush=True)
    os._exit(1 if echecs else 0)

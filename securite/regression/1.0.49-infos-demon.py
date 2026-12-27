#!/usr/bin/env python3
"""Régression 1.0.49 — « flash info » côté démon (ydz/infos.py, routes /api/infos).

    python3 securite/regression/1.0.49-infos-demon.py [dossier src]        (par défaut : src/ du dépôt)

Le VRAI démon (Node + serveur HTTP) tourne dans ce processus, en simulation (fichiers système en mémoire), sur un port
libre de 127.0.0.1, avec la confiance locale FERMÉE (comme sur la tour). Aucune requête ne sort de cette machine :
la couche « récupérer des octets » d'Infos (infos.brut) est remplacée par un aiguillage vers un FAUX SERVEUR LOCAL
(http://127.0.0.1:<port>/<hôte><chemin>), servi par la vraie fonction Systeme.http_brut (sans redirection suivie,
taille plafonnée). Les adresses demandées sont notées : on vérifie qu'aucune ne sort de la liste fermée.
L'horloge du démon est celle de la simulation (avancée à la main pour la cadence).
"""
import http.server
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1,localhost"

from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import infos as IN              # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import System            # noqa: E402

ETAT = "/var/lib/ydz/etat.json"
echecs = []
nb = [0]


def verifier(ident, ok, texte, detail=""):
    nb[0] += 1
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail else ""))
    if not ok:
        echecs.append(ident)


def port_libre():
    while True:
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        p = s.getsockname()[1]
        s.close()
        if p not in (8792, 8795, 8796, 8797):
            return p


class Compteur(SimSystem):
    """Compte TOUTES les écritures (fichiers) de la simulation, et à part celles de l'état de la tour."""
    ecritures = 0
    etat = 0

    def write(self, path, data, mode=None):
        Compteur.ecritures += 1
        if path == ETAT:
            Compteur.etat += 1
        return SimSystem.write(self, path, data, mode)

    def append(self, path, data, mode=None):
        Compteur.ecritures += 1
        return SimSystem.append(self, path, data, mode)


# ------------------------------------------------------------------------------------- faux serveur local
REPONSES = {}            # « hôte/chemin » -> (code, en-têtes, corps) ou fonction () -> idem
DEMANDES = []            # adresses (https://…) demandées par le démon
BLOQUER = threading.Event()
BLOQUER.set()


class Faux(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        r = REPONSES.get(self.path.lstrip("/"), (404, {}, b"absent"))
        code, ent, corps = r() if callable(r) else r
        self.send_response(code)
        for k, v in ent.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)


PORT_FAUX = port_libre()
faux = http.server.ThreadingHTTPServer(("127.0.0.1", PORT_FAUX), Faux)
faux.handle_error = lambda *a: None                   # client qui coupe (flux trop gros) : pas de trace
threading.Thread(target=faux.serve_forever, daemon=True).start()
VRAI = System()


def aiguillage(methode, url, entetes=None, timeout=8, max_octets=None):
    """Remplace la couche « octets » : https://hôte/chemin -> http://127.0.0.1:<faux>/hôte/chemin (vraie http_brut)."""
    DEMANDES.append(url)
    BLOQUER.wait(30)
    u = urlsplit(url)
    return VRAI.http_brut(methode, "http://127.0.0.1:%d/%s%s" % (PORT_FAUX, u.hostname, u.path), entetes,
                          timeout=timeout, max_octets=max_octets)


def rss(titres, entete='<?xml version="1.0" encoding="UTF-8"?>'):
    items = "".join("<item><title>%s</title><link>https://exemple.invalid/a</link><description>texte long</description></item>" % t
                    for t in titres)
    return ('%s<rss version="2.0"><channel><title>Canal</title>%s</channel></rss>' % (entete, items)).encode("utf-8")


def servir(corps, chemin="www.francetvinfo.fr/titres.rss", code=200, ent=None):
    REPONSES[chemin] = (code, dict(ent or {"Content-Type": "application/rss+xml"}), corps)


# ------------------------------------------------------------------------------------- le démon
PORT = port_libre()
B = "http://127.0.0.1:%d" % PORT
s = Compteur("forge", SRC)
conf = config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n"))
node = Node(s, conf, SRC)
node.local.open = False
srv = serve(node, PORT, os.path.join(SRC, "ui"), host="127.0.0.1", tries=1)
assert srv, "port %d indisponible" % PORT
inf = node.hub.infos
brut_simule = inf.brut
inf.brut = aiguillage
ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
node.hub.auth.set_pin("482915")


def http(methode, chemin, corps=None, entetes=None, brut=None, delai=15):
    donnees = brut if brut is not None else (json.dumps(corps).encode() if corps is not None else None)
    req = urllib.request.Request(B + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def connexion():
    return {"Authorization": "Bearer %s" % http("POST", "/api/auth/connexion", {"pin": "482915"})[1].get("jeton")}


TEL = connexion()


def fin_recuperation(delai=10):
    t = time.time() + delai
    while inf.en_cours and time.time() < t:
        time.sleep(0.02)
    return not inf.en_cours


DECALAGE = [0.0]
s.monotonic = lambda: time.monotonic() + DECALAGE[0]  # horloge injectée : avancée à la main (sans dormir)
s.now = lambda: time.time() + DECALAGE[0]


def avancer(sec):
    global TEL
    DECALAGE[0] += sec
    TEL = connexion()                                  # la session PIN a pu expirer : on en rouvre une


def recuperer_maintenant():
    """Une récupération de force (cadence remise à zéro pour l'essai : on teste l'analyse, pas la cadence)."""
    inf.tentative_t = None
    lance, _ = inf.peut_etre_recuperer(force=True)
    fin_recuperation()
    return lance


try:
    # ================================================================================ 1. par défaut : éteint, rien ne sort
    d0 = http("GET", "/api/infos?ecoute=1", entetes=TEL)
    fin_recuperation()
    verifier("D1", d0[0] == 200 and d0[1]["actif"] is False and d0[1]["titres"] == [] and d0[1]["etat"] == "jamais"
             and d0[1]["source"] == "franceinfo" and d0[1]["tous_les"] == 3 and d0[1]["nombre"] == 3 and DEMANDES == [] and inf.fils == 0,
             "désactivé par défaut : un appareil qui écoute ne déclenche AUCUNE requête", d0[1].get("actif"))
    inf.ecoute_t = None                                # cet appareil a dit écouter : on l'oublie pour la suite
    verifier("D2", [x["cle"] for x in d0[1]["sources"]] == ["franceinfo", "lemonde", "france24"]
             and all(u.startswith("https://") for _, u in IN.SOURCES.values()),
             "liste fermée de trois sources, toutes en HTTPS, écrites en dur")

    # ================================================================================ 2. accès et origine
    c1 = http("GET", "/api/infos")[0]
    c2 = http("POST", "/api/infos", {"action": "regler", "actif": True})[0]
    c3 = http("POST", "/api/infos", {"action": "regler", "actif": True}, {"Authorization": "Bearer faux"})[0]
    c4 = http("POST", "/api/infos", {"action": "actualiser"})[0]
    verifier("A1", c1 in (401, 403) and c2 in (401, 403) and c3 in (401, 403) and c4 in (401, 403) and inf.reglages()["actif"] is False,
             "sans session (ou jeton faux) : lecture et réglages refusés, rien ne change", (c1, c2, c3, c4))
    o1 = http("POST", "/api/infos", {"action": "regler", "actif": True}, dict(TEL, Origin="https://piege.example"))
    o2 = http("POST", "/api/infos", {"action": "regler", "actif": True}, dict(ECRAN, Origin="null"))
    verifier("A2", o1[0] == 403 and o1[1].get("code") == "origine" and o2[0] == 403 and inf.reglages()["actif"] is False,
             "page d'un autre site (Origin étrangère ou « null ») : refusé (403 origine), même avec une session", (o1[0], o2[0]))
    av = Compteur.ecritures
    r_tel = http("POST", "/api/infos", {"action": "regler", "actif": True}, dict(TEL, Origin=B))
    r_ec = http("POST", "/api/infos", {"action": "regler", "tous_les": 4}, ECRAN)
    fin_recuperation()
    verifier("A3", r_tel[0] == 200 and r_ec[0] == 200 and r_ec[1]["actif"] is True and r_ec[1]["tous_les"] == 4
             and Compteur.ecritures - av >= 2,
             "téléphone (session PIN, même origine) et écran de la tour : réglages acceptés (comme POST /api/musique)", (r_tel[0], r_ec[0]))
    verifier("A4", DEMANDES == [] and inf.fils == 0, "allumé, mais personne n'écoute : toujours AUCUNE requête")

    # ================================================================================ 3. entrées hostiles
    avant = (Compteur.etat, dict(inf.reglages()), len(DEMANDES), inf.fils)
    hostiles = [
        {}, {"action": "x"}, {"action": ["regler"]}, {"action": None}, {"action": "regler"}, {"action": "regler", "inconnu": 1},
        {"action": "regler", "actif": "true"}, {"action": "regler", "actif": 1}, {"action": "regler", "actif": None},
        {"action": "regler", "source": "inconnue"}, {"action": "regler", "source": "FRANCEINFO"}, {"action": "regler", "source": "franceinfo "},
        {"action": "regler", "source": ["franceinfo"]}, {"action": "regler", "source": None}, {"action": "regler", "source": 1},
        {"action": "regler", "source": "https://piege.example/rss"}, {"action": "regler", "source": "piege.example/rss"},
        {"action": "regler", "url": "https://piege.example/rss"}, {"action": "regler", "actif": True, "adresse": "piege.example"},
        {"action": "regler", "actif": True, "hote": "piege.example"}, {"action": "regler", "actif": True, "chemin": "/rss"},
        {"action": "regler", "actif": True, "x": "http://piege.example"}, {"action": "actualiser", "url": "https://piege.example/"},
        {"action": "actualiser", "source": "https://piege.example/"},
        {"action": "regler", "tous_les": 1}, {"action": "regler", "tous_les": 11}, {"action": "regler", "tous_les": 3.0},
        {"action": "regler", "tous_les": True}, {"action": "regler", "tous_les": "3"}, {"action": "regler", "tous_les": None},
        {"action": "regler", "tous_les": 10 ** 30}, {"action": "regler", "tous_les": -3}, {"action": "regler", "nombre": 0},
        {"action": "regler", "nombre": 6}, {"action": "regler", "nombre": 2.5}, {"action": "regler", "nombre": False},
        {"action": "regler", "nombre": [2]}, {"action": "regler", "actif": True, "nombre": 99},
    ]
    codes = [http("POST", "/api/infos", h, TEL)[0] for h in hostiles]
    bruts = [b'{"action":"regler","tous_les":NaN}', b'{"action":"regler","nombre":Infinity}', b'{"action":"regler","nombre":1e400}',
             b"[1,2]", b'"regler"', b"[" * 50000, b'{"action":"regler","nombre":2', b'{"action":"regler","tous_les":3e0}']
    codes += [http("POST", "/api/infos", entetes=TEL, brut=x)[0] for x in bruts]
    fin_recuperation()
    verifier("H1", all(c == 400 for c in codes), "%d corps hostiles (source hors liste, adresse ou hôte dans le corps, types faux, "
             "bornes, NaN/Infinity, JSON cassé) : tous refusés (400)" % len(codes),
             [(i, c) for i, c in enumerate(codes) if c != 400][:5])
    verifier("H2", (Compteur.etat, dict(inf.reglages()), len(DEMANDES), inf.fils) == avant,
             "aucun effet : ni écriture de l'état, ni réglage changé, ni requête, ni fil (le refus est noté au journal)")
    ign = http("POST", "/api/infos", {"action": "regler", "nombre": 2, "truc": 5, "autre": [1]}, TEL)
    verifier("H3", ign[0] == 200 and ign[1]["nombre"] == 2 and "truc" not in ign[1], "clés inconnues (sans adresse) : ignorées")

    # ================================================================================ 4. qui écoute ? cadence
    servir(rss(["Premier titre", "Deuxième titre", "Troisième titre"]))
    DEMANDES.clear()
    http("GET", "/api/infos", entetes=TEL)              # sans « ecoute » : personne n'écoute
    fin_recuperation()
    verifier("C1", DEMANDES == [], "allumé, lecture de /api/infos sans « ecoute » et musique de la tour éteinte : aucune requête")
    av = Compteur.ecritures
    g = http("GET", "/api/infos?ecoute=1", entetes=TEL)
    fin_recuperation()
    st = inf.status()
    verifier("C2", g[0] == 200 and DEMANDES == ["https://www.francetvinfo.fr/titres.rss"] and st["etat"] == "ok"
             and st["titres"] == ["Premier titre", "Deuxième titre", "Troisième titre"] and isinstance(st["maj"], int),
             "un appareil qui JOUE demande les titres : une requête vers l'adresse écrite en dur, titres reçus", DEMANDES)
    verifier("W1", Compteur.ecritures == av, "récupération : aucune écriture disque (titres en mémoire seulement)", Compteur.ecritures - av)
    for _ in range(5):
        inf.lire(ecoute=True)
    avancer(29 * 60)
    inf.lire(ecoute=True)
    fin_recuperation()
    verifier("C3", len(DEMANDES) == 1, "réussite : plus aucune requête pendant 30 min (6 demandes, dont une à +29 min)", len(DEMANDES))
    avancer(61)
    inf.lire(ecoute=True)
    fin_recuperation()
    verifier("C4", len(DEMANDES) == 2, "… et une nouvelle après 30 min", len(DEMANDES))
    servir(b"panne", code=500)
    avancer(31 * 60)
    inf.lire(ecoute=True)
    fin_recuperation()
    e1 = inf.status()
    avancer(4 * 60)
    inf.lire(ecoute=True)
    fin_recuperation()
    n_echec = len(DEMANDES)
    avancer(61)
    servir(rss(["Premier titre", "Deuxième titre", "Troisième titre"]))
    inf.lire(ecoute=True)
    fin_recuperation()
    verifier("C5", e1["etat"] == "echec" and e1["erreur"] == IN.ERREURS["http"] and e1["titres"] == ["Premier titre", "Deuxième titre", "Troisième titre"]
             and n_echec == 3 and len(DEMANDES) == 4 and inf.status()["etat"] == "ok",
             "échec (500) : état « echec » + message fixe, anciens titres gardés ; nouvelle tentative 5 min après, pas avant",
             (e1["etat"], n_echec, len(DEMANDES)))
    a1 = http("POST", "/api/infos", {"action": "actualiser"}, TEL)
    avancer(59)
    a2 = inf.agir({"action": "actualiser"})
    avancer(2)
    a3 = inf.agir({"action": "actualiser"})
    fin_recuperation()
    verifier("C6", a1[0] == 200 and a1[1]["lance"] is False and a1[1]["attente_s"] > 0 and a2["lance"] is False
             and a3["lance"] is True and len(DEMANDES) == 5,
             "« actualiser » : jamais deux tentatives à moins de 60 s (refus poli avec l'attente), permis ensuite",
             (a1[1].get("attente_s"), a2["lance"], a3["lance"]))
    # la musique de la tour compte comme « quelqu'un écoute »
    inf.ecoute_t = None
    avancer(31 * 60)
    inf.lire(ecoute=False)
    fin_recuperation()
    sans = len(DEMANDES)
    http("POST", "/api/musique", {"action": "regler", "allumee": True}, TEL)
    http("POST", "/api/musique", {"action": "rapport", "joue": True, "numero": 3, "voix": False}, ECRAN)
    inf.lire(ecoute=False)
    fin_recuperation()
    verifier("C7", sans == 5 and len(DEMANDES) == 6, "personne n'écoute (plus de 10 min) : rien ; l'écran de la tour joue : récupération",
             (sans, len(DEMANDES)))
    http("POST", "/api/musique", {"action": "regler", "allumee": False}, TEL)
    # éteint : plus rien, même « actualiser » ou un appareil qui écoute
    http("POST", "/api/infos", {"action": "regler", "actif": False}, TEL)
    avancer(31 * 60)
    off1 = http("GET", "/api/infos?ecoute=1", entetes=TEL)[1]
    off2 = inf.agir({"action": "actualiser"})
    fin_recuperation()
    verifier("C8", len(DEMANDES) == 6 and off1["titres"] == [] and off2["lance"] is False and inf.titres == [],
             "désactivé : aucune requête (ni écoute, ni « actualiser ») et les titres sont oubliés", len(DEMANDES))
    http("POST", "/api/infos", {"action": "regler", "actif": True}, TEL)

    # ================================================================================ 5. un seul fil ; /api/etat jamais bloqué
    BLOQUER.clear()
    avancer(31 * 60)
    fils0, dem0 = inf.fils, len(DEMANDES)
    tt = [threading.Thread(target=lambda: (inf.lire(ecoute=True), inf.agir({"action": "actualiser"}))) for _ in range(8)]
    for t in tt:
        t.start()
    for t in tt:
        t.join()
    time.sleep(0.2)
    t0 = time.time()
    e = http("GET", "/api/etat", entetes=TEL, delai=5)
    g = http("GET", "/api/infos?ecoute=1", entetes=TEL, delai=5)
    duree = time.time() - t0
    verifier("T1", inf.fils - fils0 == 1 and len(DEMANDES) - dem0 == 1 and inf.en_cours,
             "16 demandes simultanées pendant une récupération lente : un seul fil, une seule requête", (inf.fils - fils0, len(DEMANDES) - dem0))
    verifier("T2", e[0] == 200 and g[0] == 200 and g[1]["en_cours"] is True and duree < 2,
             "pendant la récupération : /api/etat et /api/infos répondent tout de suite", "%.2f s" % duree)
    verifier("T3", "infos" not in e[1], "/api/etat n'a pas de bloc « infos » (l'écran lit /api/infos quand il joue)")
    BLOQUER.set()
    fin_recuperation()
    verifier("T4", not inf.en_cours and inf.status()["etat"] == "ok", "la récupération lente finit, la place est libérée")

    # ================================================================================ 6. formats (par le vrai chemin réseau local)
    def essai(corps, ent=None, code=200):
        servir(corps, code=code, ent=ent)
        inf.titres, inf.titres_source, inf.etat, inf.erreur = [], None, "jamais", None
        recuperer_maintenant()
        return inf.status()

    atom = ('<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>F</title>'
            '<entry><title type="html">&lt;b&gt;Atom&lt;/b&gt; en gras &amp;amp; propre</title><link href="https://x.invalid/"/></entry>'
            '<entry><title type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml">Second <i>titre</i></div></title></entry></feed>').encode()
    x = essai(atom)
    verifier("X1", x["titres"] == ["Atom en gras & propre", "Second titre"], "Atom (title html et xhtml) : texte seul", x["titres"])
    rdf = ('<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/">'
           '<channel><title>C</title></channel><item><title>RSS un</title></item></rdf:RDF>').encode()
    verifier("X2", essai(rdf)["titres"] == ["RSS un"], "RSS 1.0 (RDF) accepté")
    x = essai(rss(["<![CDATA[Titre en <b>CDATA</b> &amp; HTML]]>", "Caf&#233; &amp; th&#xE9;", "Doublon", "doublon", "   ", "<![CDATA[]]>"]))
    verifier("X3", x["titres"] == ["Titre en CDATA & HTML", "Café & thé", "Doublon"],
             "CDATA, entités HTML décodées une fois, doublons et titres vides écartés", x["titres"])
    x = essai(rss(["&lt;script&gt;alert(1)&lt;/script&gt;Après script", "<![CDATA[<img src=x onerror=alert(1)>Image]]>",
                   "Chevrons &lt; seuls &gt; et \"guillemets\" `accent`"]))
    verifier("X4", x["titres"][0] == "Après script" and x["titres"][1] == "Image" and all("<" not in t and ">" not in t and '"' not in t
                                                                                            and "`" not in t for t in x["titres"]),
             "balises et scripts retirés, chevrons et guillemets neutralisés", x["titres"])
    # (un caractère de contrôle brut est interdit en XML : il arrive par une entité HTML, décodée ensuite)
    x = essai(rss(["Contrôle&amp;#7;&amp;#27; et ‮direction‬​ et⁦ isol⁩­ ok", "Tab\tet\nretour"]))
    verifier("X5", x["titres"] == ["Contrôle et direction et isol ok", "Tab et retour"], "caractères de contrôle et de direction retirés", x["titres"])
    x = essai(rss(["A" * 10000, "B" * 300]))
    verifier("X6", [len(t) for t in x["titres"]] == [200, 200] and x["titres"][0].endswith("…"), "titre de 10 000 caractères : 200 au plus")
    t0 = time.time()
    x = essai(('<rss version="2.0"><channel>%s</channel></rss>' % "".join("<item><title>Item %d</title></item>" % i for i in range(5000))).encode())
    verifier("X7", len(x["titres"]) == 20 and x["titres"][0] == "Item 0" and time.time() - t0 < 5, "5000 items : 20 titres retenus, vite",
             "%.2f s" % (time.time() - t0))
    latin = rss(["Été à Noël, déjà"], entete='<?xml version="1.0" encoding="ISO-8859-1"?>').decode().encode("iso-8859-1")
    verifier("X8", essai(latin)["titres"] == ["Été à Noël, déjà"], "flux en ISO-8859-1 décodé correctement")
    st_x = essai(rss(["Titre"]))
    verifier("X9", set(st_x) == {"actif", "source", "sources", "tous_les", "nombre", "entre", "fixe", "fixe_nuit", "pas_lu", "titres", "maj", "etat", "erreur", "en_cours", "bornes", "voix_ecran"}
             and "exemple.invalid" not in json.dumps(st_x) and "texte long" not in json.dumps(st_x),
             "rien d'autre que les titres n'est gardé (ni liens, ni descriptions)")

    refus = {
        "vide": (b"", "vide"), "sans-titre": (b'<rss version="2.0"><channel><title>x</title></channel></rss>', "vide"),
        "tronqué": (rss(["Un", "Deux"])[:-30], "format"), "html": (b"<html><body><item><title>x</title></item></body></html>", "format"),
        "profond": (b'<rss><channel>' + b"<a>" * 200 + b"</a>" * 200 + b"</channel></rss>", "format"),
        "doctype": (b'<?xml version="1.0"?><!DOCTYPE rss><rss><channel><item><title>x</title></item></channel></rss>', "interdit"),
        "doctype-min": (b'<!doctype rss><rss><channel><item><title>x</title></item></channel></rss>', "interdit"),
        "entites": (b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
                    b'<rss><channel><item><title>&b;&b;&b;</title></item></channel></rss>', "interdit"),
        "externe": (b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY e SYSTEM "file:///etc/passwd">]><rss><channel><item><title>&e;</title>'
                    b'</item></channel></rss>', "interdit"),
        "entite-seule": (b'<rss><!ENTITY x "y"><channel><item><title>x</title></item></channel></rss>', "interdit"),
        "utf16": ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE x><rss><channel><item><title>x</title></item></channel></rss>'
                  .encode("utf-16"), "format"),
        "entite-inconnue": (b'<rss><channel><item><title>&nbsp;x</title></item></channel></rss>', "format"),
        "elements": (b"<rss><channel>" + b"<i/>" * 45000 + b"</channel></rss>", "format"),
        "binaire": (os.urandom(4000), "format"),
    }
    mauvais = {}
    for nom, (corps, cat) in refus.items():
        st = essai(corps)
        if st["etat"] != "echec" or st["erreur"] != IN.ERREURS[cat] or st["titres"]:
            mauvais[nom] = (st["etat"], st["erreur"])
    verifier("X10", not mauvais, "%d flux refusés proprement (vide, tronqué, HTML, profond, DOCTYPE/ENTITY dont « milliard de rires » "
             "et entité externe, UTF-16, entité inconnue, 45 000 éléments, binaire) : message fixe par catégorie" % len(refus), mauvais)
    servir(b"<rss>" + b"x" * (600 * 1024) + b"</rss>")
    inf.titres = []
    recuperer_maintenant()
    verifier("X11", inf.status()["erreur"] == IN.ERREURS["taille"], "flux de 600 Ko : refusé (512 Ko au plus), rien gardé")
    REPONSES.pop("www.francetvinfo.fr/titres.rss", None)
    recuperer_maintenant()
    st404 = inf.status()
    verifier("X12", st404["etat"] == "echec" and st404["erreur"] == IN.ERREURS["http"], "flux absent (404) : « échec » avec un message fixe")
    inf.brut = lambda *a, **k: (DEMANDES.append(a[1]), (0, {}, None))[1]
    recuperer_maintenant()
    inf.brut = aiguillage
    verifier("X13", inf.status()["erreur"] == IN.ERREURS["injoignable"], "site injoignable : « Site injoignable. »")
    inf.brut = lambda *a, **k: 1 / 0
    recuperer_maintenant()
    inf.brut = aiguillage
    verifier("X14", not inf.en_cours and inf.status()["etat"] == "echec", "exception dans la couche réseau : le fil libère la place")

    # ================================================================================ 7. redirections
    def redir(loc, suite=None):
        DEMANDES.clear()
        REPONSES["www.francetvinfo.fr/titres.rss"] = (302, {"Location": loc} if loc is not None else {}, b"")
        if suite:
            REPONSES[suite] = (200, {}, rss(["Après redirection"]))
        inf.titres, inf.titres_source, inf.etat, inf.erreur = [], None, "jamais", None
        recuperer_maintenant()
        return inf.status(), list(DEMANDES)

    st, dem = redir("https://www.francetvinfo.fr/autre.rss", "www.francetvinfo.fr/autre.rss")
    st2, dem2 = redir("https://francetvinfo.fr/nu.rss", "francetvinfo.fr/nu.rss")
    st3, _ = redir("/relatif.rss", "www.francetvinfo.fr/relatif.rss")
    verifier("R1", st["titres"] == ["Après redirection"] and len(dem) == 2 and st2["titres"] == ["Après redirection"]
             and dem2[-1] == "https://francetvinfo.fr/nu.rss" and st3["titres"] == ["Après redirection"],
             "redirection vers le même site (ou son jumeau sans « www. », ou un chemin relatif) : suivie", dem2)
    mauvais = {}
    for loc in ["https://piege.example/rss", "http://www.francetvinfo.fr/titres.rss", "https://www.francetvinfo.fr.piege.example/x",
                "https://piege.example@www.francetvinfo.fr/x", "https://www.francetvinfo.fr:8443/x", "https://127.0.0.1/x",
                "file:///etc/passwd", "https://autre.francetvinfo.fr/x", "//piege.example/x", "https://www.lemonde.fr/rss/une.xml", None, ""]:
        st, dem = redir(loc)
        if st["erreur"] != IN.ERREURS["redirection"] or len(dem) != 1 or st["titres"]:
            mauvais[str(loc)] = (st["erreur"], dem)
    verifier("R2", not mauvais, "redirection vers un autre site, en HTTP, avec identifiants, autre port, IP, file:, sous-domaine, "
             "autre source de la liste, sans adresse : refusée, la deuxième adresse n'est JAMAIS demandée", mauvais)
    DEMANDES.clear()
    for k in range(5):
        REPONSES["www.francetvinfo.fr/r%d" % k] = (302, {"Location": "/r%d" % (k + 1)}, b"")
    REPONSES["www.francetvinfo.fr/titres.rss"] = (302, {"Location": "/r0"}, b"")
    recuperer_maintenant()
    verifier("R3", inf.status()["erreur"] == IN.ERREURS["redirection"] and len(DEMANDES) == 4, "plus de 3 redirections : refusé", len(DEMANDES))
    servir(rss(["Premier titre"]))

    # ================================================================================ 8. sources : seules les adresses en dur
    for cle in ("lemonde", "france24"):
        http("POST", "/api/infos", {"action": "regler", "source": cle}, TEL)
        servir(rss(["Titre %s" % cle]), chemin=urlsplit(IN.SOURCES[cle][1]).hostname + urlsplit(IN.SOURCES[cle][1]).path)
        recuperer_maintenant()
    sources = {u for _, u in IN.SOURCES.values()}
    tous = set(DEMANDES)
    verifier("S1", "https://www.lemonde.fr/rss/une.xml" in tous and "https://www.france24.com/fr/rss" in tous
             and all(urlsplit(u).hostname in ("www.francetvinfo.fr", "francetvinfo.fr", "www.lemonde.fr", "www.france24.com") for u in tous),
             "chaque source n'interroge que son adresse écrite en dur (et son site)", sorted(tous - sources)[:3])
    st = http("GET", "/api/infos", entetes=TEL)[1]
    http("POST", "/api/infos", {"action": "regler", "source": "franceinfo"}, TEL)
    st_apres = http("GET", "/api/infos", entetes=TEL)[1]
    verifier("S2", st["titres"] == ["Titre france24"] and st_apres["titres"] == [] and st_apres["maj"] is None,
             "changement de source : les titres de l'ancienne sont oubliés aussitôt")

    # ================================================================================ 9. disque, journal, musique
    http("POST", "/api/infos", {"action": "regler", "nombre": 2, "tous_les": 4}, TEL)
    av = Compteur.etat
    for _ in range(5):
        http("POST", "/api/infos", {"action": "regler", "nombre": 2, "tous_les": 4}, TEL)
    verifier("W2", Compteur.etat == av, "réglages identiques répétés : l'état de la tour n'est pas réécrit (le journal d'activité, lui, note)")
    ajoutees = []
    vrai = node.hub.activite.ajouter
    node.hub.activite.ajouter = lambda e: (ajoutees.append(e), vrai(e))[1]
    http("POST", "/api/infos", {"action": "regler", "actif": False}, TEL)
    http("POST", "/api/infos", {"action": "regler", "actif": True}, TEL)
    http("POST", "/api/infos", {"action": "regler", "source": "<script>x</script>"}, TEL)
    servir(rss(["SECRET-DU-FLUX <b>x</b>"]))
    recuperer_maintenant()
    node.hub.activite.ajouter = vrai
    textes = [x.get("texte") for x in ajoutees]
    journal = json.dumps(node.hub.activite.liste(2000, "tout"), ensure_ascii=False)
    verifier("J1", textes[:2] == ["Flash info : désactivé", "Flash info : activé"] and "SECRET-DU-FLUX" not in journal and "<script>" not in journal
             and len(ajoutees) == 3, "journal d'activité : « Flash info : … » ; rien du flux ni du corps refusé n'y entre", textes)
    m1 = http("POST", "/api/musique", {"action": "rapport", "joue": True, "numero": 1, "voix": "oui"}, ECRAN)[0]
    m2 = http("POST", "/api/musique", {"action": "rapport", "joue": True, "numero": 1, "voix": True}, TEL)[0]
    m3 = http("POST", "/api/musique", {"action": "rapport", "joue": True, "numero": 1, "voix": True}, ECRAN)
    vx = http("GET", "/api/infos", entetes=TEL)[1]["voix_ecran"]
    verifier("M1", m1 == 400 and m2 == 403 and m3[0] == 200 and "voix" not in m3[1] and vx is True,
             "rapport de l'écran : « voix » booléen seulement, de l'écran seulement ; publié par /api/infos (pas /api/musique)", (m1, m2, vx))
    seq0 = node.hub.musique.status()["seq"]
    f1 = http("POST", "/api/musique", {"action": "flash"}, TEL)
    f2 = http("POST", "/api/musique", {"action": "flash", "titres": ["x"]}, TEL)[0]
    verifier("M2", f1[0] == 200 and f1[1]["commande"] == {"type": "flash"} and f1[1]["seq"] == seq0 + 1 and f1[1]["allumee"] is True and f2 == 400,
             "commande « flash » (Écouter un flash maintenant sur l'écran) : une commande, aucun champ accepté", f2)

    # ================================================================================ 10. simulation : titres factices, aucun réseau
    inf.brut = brut_simule
    servir(b"", chemin="rien")
    DEMANDES.clear()
    http("POST", "/api/infos", {"action": "regler", "actif": True, "source": "franceinfo"}, TEL)
    recuperer_maintenant()
    st = inf.status()
    verifier("Z1", DEMANDES == [] and len(st["titres"]) == 6 and all(t.startswith("Titre d'essai n° ") and "(fictif)" in t for t in st["titres"]),
             "simulation (ydzd --sim) : six titres factices clairement fictifs, aucune requête", st["titres"][:1])
    verifier("Z2", all(len(t) <= IN.TITRE_MAX for t in inf.titres) and len(inf.titres) <= IN.TITRES_MAX, "mémoire bornée : 20 titres de 200 caractères au plus")
finally:
    BLOQUER.set()
    srv.shutdown()
    faux.shutdown()

print()
print("%d vérifications, %d échec(s)%s" % (nb[0], len(echecs), (" : " + ", ".join(echecs)) if echecs else ""))
sys.exit(1 if echecs else 0)

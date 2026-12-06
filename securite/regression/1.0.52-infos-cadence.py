#!/usr/bin/env python3
"""Régression 1.0.52 — cadence du flash info par source, échéance de lecture (A52-01 à A52-05).

    python3 securite/regression/1.0.52-infos-cadence.py [dossier src]

Infos est monté seul, avec une horloge fausse et une couche réseau factice : aucune requête ne sort.
"""
import http.server
import os
import socket
import sys
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1,localhost"
from ydz import infos as IN          # noqa: E402
from ydz.sysapi import System        # noqa: E402

echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""), flush=True)
    if not ok:
        echecs.append(ident)


class Horloge:
    sim = True
    t = 1000.0

    def monotonic(self):
        return self.t

    def now(self):
        return 1_800_000_000 + self.t


class Etat(dict):
    def set(self, k, v):
        self[k] = v


class Noeud:
    def __init__(self):
        self.state = Etat()


class Hub:
    def __init__(self):
        self.sys, self.node, self.musique = Horloge(), Noeud(), None


FLUX = b'<?xml version="1.0"?><rss version="2.0"><channel><item><title>Titre fictif</title></item></channel></rss>'


def monter(reponse):
    h = Hub()
    i = IN.Infos(h)
    appels = []

    def brut(methode, url, entetes=None, timeout=None, max_octets=None):
        appels.append(url)
        return reponse(url)
    i.brut = brut
    i.agir({"action": "regler", "actif": True})
    return h, i, appels


def tourner(h, i, secondes, pas, action):
    fin = h.sys.t + secondes
    while h.sys.t < fin:
        action()
        f = time.time() + 2
        while i.en_cours and time.time() < f:
            time.sleep(0.002)
        h.sys.t += pas


# C1 : échec « à froid » (aucun titre en mémoire) : 5 minutes entre deux tentatives, pas 60 s
h, i, appels = monter(lambda u: (500, {}, b""))
appels.clear()
i.tentatives.clear()
i.tentative_t = None
tourner(h, i, 3600, 20, lambda: i.lire(ecoute=True))
verifier("C1", 11 <= len(appels) <= 13, "site en panne, aucun titre gardé, relu toutes les 20 s pendant 1 h : 12 tentatives environ", len(appels))

# C2 : changer de source en boucle n'échappe pas à la cadence de chaque source
h, i, appels = monter(lambda u: (200, {}, FLUX))
appels.clear()
i.tentatives.clear()
i.tentative_t = None
k = [0]


def alterner():
    k[0] += 1
    i.agir({"action": "regler", "source": IN.ORDRE[k[0] % 3]})
    i.lire(ecoute=True)


tourner(h, i, 3600, 61, alterner)
par_source = {c: sum(1 for u in appels if u == IN.SOURCES[c][1]) for c in IN.ORDRE}
verifier("C2", max(par_source.values()) <= 3 and len(appels) <= 9,
         "source alternée toutes les 61 s pendant 1 h : chaque site au plus toutes les 30 min", par_source)

# C3 : « actualiser » reste borné à une tentative par minute
h, i, appels = monter(lambda u: (200, {}, FLUX))
appels.clear()
i.tentatives.clear()
i.tentative_t = None
tourner(h, i, 300, 5, lambda: i.agir({"action": "actualiser"}))
verifier("C3", len(appels) <= 5, "« actualiser » toutes les 5 s pendant 5 min : 5 tentatives au plus", len(appels))

# C4 : flash éteint pendant une récupération : rien n'est gardé
feu = threading.Event()
h, i, appels = monter(lambda u: (feu.wait(5), (200, {}, FLUX))[1])
f = time.time() + 2
while not i.en_cours and time.time() < f:
    i.tentatives.clear()
    i.tentative_t = None
    i.lire(ecoute=True)
    time.sleep(0.01)
i.agir({"action": "regler", "actif": False})
feu.set()
f = time.time() + 3
while i.en_cours and time.time() < f:
    time.sleep(0.005)
verifier("C4", not i.en_cours and i.titres == [], "éteint pendant une récupération : aucun titre gardé en mémoire", i.titres)

# C5 : un fil impossible à lancer rend la place
h, i, appels = monter(lambda u: (200, {}, FLUX))
f = time.time() + 2
while i.en_cours and time.time() < f:
    time.sleep(0.005)
i.tentatives.clear()
i.tentative_t = None
vrai = threading.Thread.start
threading.Thread.start = lambda self: (_ for _ in ()).throw(RuntimeError("plus de fil"))
try:
    r = i.peut_etre_recuperer(force=True)
finally:
    threading.Thread.start = vrai
verifier("C5", r[0] is False and not i.en_cours, "fil impossible à lancer : la place est rendue", (r, i.en_cours))

# C6 : échéance totale de lecture (un serveur qui distille sa réponse ne retient pas le fil)
class Lent(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        try:
            for _ in range(40):
                self.wfile.write(b"x")
                self.wfile.flush()
                time.sleep(0.25)
        except OSError:
            pass

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Lent)
threading.Thread(target=srv.serve_forever, daemon=True).start()
S = System.__new__(System)
d = time.time()
r = S.http_brut("GET", "http://127.0.0.1:%d/" % srv.server_address[1], {}, timeout=2, max_octets=1000, echeance=1.5)
duree = time.time() - d
srv.shutdown()
verifier("C6", r[0] == 0 and duree < 4, "réponse distillée octet par octet : abandon à l'échéance", (r[0], round(duree, 1)))
verifier("C7", IN.ECHEANCE <= 60, "le flash info lit avec une échéance totale", IN.ECHEANCE)

print("\n%d échec(s)%s" % (len(echecs), (" : " + ", ".join(echecs)) if echecs else " — Tout passe"))
os._exit(1 if echecs else 0)

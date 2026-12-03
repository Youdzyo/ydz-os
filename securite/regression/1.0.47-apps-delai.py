#!/usr/bin/env python3
"""Régression 1.0.47 — délai de téléchargement d'une image d'app.

    python3 securite/regression/1.0.47-apps-delai.py [dossier src]

Le téléchargement d'une image a deux heures (une grosse image sur un partage 4G dépassait les 30 minutes) ; un délai
dépassé donne un message clair (« a pris trop de temps », « relance »), distinct d'une vraie panne de Docker.
"""
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True

from ydz import apps as AP               # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.sysapi import Res               # noqa: E402

echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""))
    if not ok:
        echecs.append(ident)


class Tache:
    def __init__(self):
        self.lignes = []

    def log(self, t):
        self.lignes.append(t)


class Faux(AP.Apps):
    def __init__(self):
        self.appels, self.rafraichi = [], 0

    def _refresh(self):
        self.rafraichi += 1


source = open(os.path.join(SRC, "lib", "ydz", "apps.py"), encoding="utf-8").read()
verifier("D1", AP.PULL_TIMEOUT == 7200 and source.count('"pull", timeout=PULL_TIMEOUT') == 2 and "timeout=1800" not in source,
         "installation et mise à jour : deux heures pour télécharger l'image", AP.PULL_TIMEOUT)
f = Faux()
try:
    f._step(Tache(), Res(124, "", "délai dépassé : docker compose pull"), "Le téléchargement")
    e = None
except ApiError as ex:
    e = ex
verifier("D2", e is not None and e.code == "docker_delai" and "trop de temps" in e.message and "Relance" in e.message and f.rafraichi == 1,
         "délai dépassé : message clair, on peut relancer", e and e.message)
try:
    f._step(Tache(), Res(1, "", "no such image"), "Le téléchargement")
    e = None
except ApiError as ex:
    e = ex
verifier("D3", e is not None and e.code == "docker" and "a échoué" in e.message, "vraie panne de Docker : message inchangé")
t = Tache()
f._step(t, Res(0, "x" * 5000, ""), "Le téléchargement")
verifier("D4", len(t.lignes) == 1 and len(t.lignes[0]) <= 1500, "succès : rien ne change, le journal de la tâche reste borné")

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

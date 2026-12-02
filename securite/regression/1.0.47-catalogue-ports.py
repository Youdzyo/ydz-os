#!/usr/bin/env python3
"""Régression 1.0.47 — ports du catalogue d'apps.

    python3 securite/regression/1.0.47-catalogue-ports.py [dossier src]

Aucune app du catalogue ne publie un port que la tour utilise elle-même (interface, relais HTTPS, espace
visiteurs et son accès Tailscale, terminal, agents), ni un port déjà publié par une autre app. Avant la 1.0.47,
SFTPGo publiait 8090 (espace visiteurs) et Nginx Proxy Manager 8443 (accès Tailscale de l'espace visiteurs) :
l'un des deux ne pouvait pas démarrer.
"""
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True

from ydz import acces as AC              # noqa: E402

echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""))
    if not ok:
        echecs.append(ident)


RE_PORT = re.compile(r"""(?m)^\s*-\s*["']?(?:[0-9.]+:)?([0-9]{1,5}):[0-9]{1,5}(?:/(tcp|udp))?["']?\s*$""")
# Ce que la tour écoute elle-même : interface (80, HTTPS 443 et son relais), espace visiteurs et son accès
# Tailscale, terminal, partages Windows, Tailscale, agents des nœuds, SSH. (Le port 53 n'en fait pas partie :
# c'est justement le rôle de Pi-hole de le prendre.)
RESERVES = {22, 80, 445, 7681, 8787, 8788, 8789, 41641,
            AC.PORT_YDZ, AC.PORT_RELAIS, AC.PORT_VISITEUR, AC.PORT_FUNNEL}
apps = {}
for nom in sorted(os.listdir(os.path.join(SRC, "apps"))):
    d = os.path.join(SRC, "apps", nom)
    fiche = json.load(open(os.path.join(d, "app.json"), encoding="utf-8"))
    compose = open(os.path.join(d, "compose.yml"), encoding="utf-8").read()
    apps[nom] = (fiche, {(int(p), proto or "tcp") for p, proto in RE_PORT.findall(compose)})

verifier("P0", len(apps) > 100 and {8090, 8443, 80, 443, 7681} <= RESERVES, "%d apps lues ; ports de la tour connus" % len(apps),
         sorted(RESERVES))
pris = {n: sorted(p for p, _ in ports if p in RESERVES) for n, (_, ports) in apps.items()}
pris = {n: p for n, p in pris.items() if p}
verifier("P1", not pris, "aucune app ne publie un port que la tour utilise elle-même", pris)
vus, doubles = {}, []
for n, (_, ports) in apps.items():
    for cle in ports:
        if cle in vus:
            doubles.append((cle, vus[cle], n))
        vus[cle] = n
verifier("P2", not doubles, "aucun port publié par deux apps à la fois", doubles)
ecarts = {}
for n, (fiche, ports) in apps.items():
    declares = {(p["port"], p["proto"]) for p in fiche.get("ports", [])}
    web = fiche.get("web") or {}
    hote = "network_mode" in open(os.path.join(SRC, "apps", n, "compose.yml"), encoding="utf-8").read()
    if not hote and not declares <= ports:
        ecarts[n] = sorted(declares - ports)
    if web.get("port") and web["port"] not in {p for p, _ in declares}:
        ecarts[n] = ecarts.get(n, []) + ["web %s" % web["port"]]
verifier("P3", not ecarts, "la fiche de chaque app annonce des ports que son compose publie vraiment", ecarts)
verifier("P4", (8091, "tcp") in apps["sftpgo"][1] and (8843, "tcp") in apps["nginx-proxy-manager"][1],
         "SFTPGo est sur 8091, Nginx Proxy Manager (HTTPS) sur 8843")
demo = open(os.path.join(SRC, "ui", "js", "demo-catalogue.js"), encoding="utf-8").read()
demo = json.loads(demo[demo.index("["):demo.rindex("]") + 1])
faux = [a["id"] for a in demo if a["id"] in apps
        and [(p["port"], p["proto"]) for p in a.get("ports", [])] != [(p["port"], p["proto"]) for p in apps[a["id"]][0].get("ports", [])]]
verifier("P5", not faux, "le catalogue du mode démo annonce les mêmes ports", faux)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

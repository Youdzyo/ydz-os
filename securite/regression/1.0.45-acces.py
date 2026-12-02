#!/usr/bin/env python3
"""Régression 1.0.45 — « Adresses HTTPS » (tailscale serve) ne doit plus jamais empêcher une app de démarrer.

    python3 securite/regression/1.0.45-acces.py [dossier src]        (par défaut : src/ du dépôt)

Avant : `tailscale serve --https=PORT` utilisait le MÊME port que celui que l'app publie avec Docker ; après un
redémarrage, tailscaled le reprenait avant Docker et l'app ne démarrait plus. Ici, le vrai Hub (ydz.node.Node, en
simulation) calcule ses règles ; l'exécuteur de commandes du démon (sys.run) est intercepté : les commandes
`tailscale` sont seulement NOTÉES (et `tailscale serve status --json` renvoie un état fabriqué). Rien n'est lancé.
"""
import glob
import json
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True

from ydz import acces as AC              # noqa: E402
from ydz import config                   # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import Res               # noqa: E402

echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail else ""))
    if not ok:
        echecs.append(ident)


STATUT = json.dumps({"BackendState": "Running", "Self": {"DNSName": "forge.tail1234.ts.net.", "TailscaleIPs": ["100.64.0.1"]},
                     "CurrentTailnet": {"Name": "tail1234.ts.net", "MagicDNSEnabled": True},
                     "CertDomains": ["forge.tail1234.ts.net"]})


class Tailscale:
    """Faux tailscaled : garde la configuration `serve` en mémoire, note chaque commande."""

    def __init__(self, regles=None):
        self.regles = dict(regles or {})      # port -> cible
        self.commandes = []

    def run(self, argv):
        argv = list(argv)
        self.commandes.append(argv)
        if argv[:3] == ["tailscale", "status", "--json"]:
            return Res(0, STATUT, "")
        if argv[:4] == ["tailscale", "serve", "status", "--json"]:
            web = {"forge.tail1234.ts.net:%d" % p: {"Handlers": {"/": {"Proxy": c}}} for p, c in self.regles.items()}
            return Res(0, json.dumps({"Web": web}), "")
        if argv[:2] == ["tailscale", "serve"]:
            m = re.match(r"^--https=(\d+)$", argv[-2] if argv[-1] == "off" else argv[3])
            port = int(m.group(1))
            if argv[-1] == "off":
                self.regles.pop(port, None)
            else:
                self.regles[port] = argv[4]
            return Res(0, "", "")
        return Res(1, "", "commande inattendue")


def tour(regles=None, etat=None):
    s = SimSystem("forge", SRC)
    if etat:
        s.files["/var/lib/ydz/etat.json"] = json.dumps(etat)
    conf = config.Config(*config.parse_conf("noeuds=forge,vault\nrole=forge\n"))
    node = Node(s, conf, SRC)
    ts = Tailscale(regles)
    vrai_run = s.run
    s.run = lambda argv, **k: ts.run(argv) if argv and argv[0] == "tailscale" else vrai_run(argv, **k)
    alertes = []
    node.hub.alerte = lambda *a, **k: alertes.append(a)
    return node, ts, alertes


# Ports que les apps du catalogue publient (déclarés, page web, et tout « hôte:conteneur » écrit dans un compose)
PUBLIES = set()
for f in glob.glob(os.path.join(SRC, "apps", "*", "app.json")):
    a = json.load(open(f, encoding="utf-8"))
    PUBLIES |= {p["port"] for p in a.get("ports", [])}
    if a.get("web"):
        PUBLIES.add(a["web"]["port"])
LARGE = set(PUBLIES)       # filet large : tout « nombre:nombre » d'un compose (y compris « chown 1000:1000 »)
for f in glob.glob(os.path.join(SRC, "apps", "*", "compose.yml")):
    for ligne in open(f, encoding="utf-8"):
        trouves = {int(m) for m in re.findall(r"(?<![0-9.])([0-9]{2,5}):[0-9]{2,5}", ligne)}
        LARGE |= trouves
        if "command:" not in ligne:
            PUBLIES |= trouves

node, ts, alertes = tour()
catalogue = node.apps.catalog
avec_web = sorted(i for i, a in catalogue.items() if a.get("web"))
NOEUDS = [{"nom": "forge", "en_ligne": True, "apps": [{"id": i} for i in avec_web]},
          {"nom": "vault", "en_ligne": True, "ip": "192.168.1.42", "apps": [{"id": "jellyfin"}, {"id": "uptime-kuma"}]}]

# ---------------------------------------------------------------------------------------- 0. la plage
verifier("P1", not any(AC.PLAGE_HTTPS[0] <= p <= AC.PLAGE_HTTPS[1] for p in LARGE),
         "aucune app du catalogue ne publie un port de la plage HTTPS %d-%d" % AC.PLAGE_HTTPS, len(LARGE))
verifier("P2", AC.PLAGE_HTTPS[1] < 32768 and not (AC.PORTS_SYSTEME & set(range(AC.PLAGE_HTTPS[0], AC.PLAGE_HTTPS[1] + 1))),
         "plage sous les ports éphémères de Linux, sans port du système")
verifier("P3", PUBLIES <= set(node.hub.acces._interdits()), "le démon interdit bien tous ces ports (lus dans le catalogue et les compose)",
         sorted(PUBLIES - set(node.hub.acces._interdits()))[:5])

# ---------------------------------------------------------------------------------------- 1. activation
node.hub.acces.state.set("acces_https", True)
node.hub.acces.lire()
node.hub.acces.appliquer(NOEUDS)
serve = [c for c in ts.commandes if c[:2] == ["tailscale", "serve"] and "--bg" in c]
ports = [int(c[3].split("=")[1]) for c in serve]
cibles = [c[4] for c in serve]
verifier("A1", len(serve) == len(avec_web) + 2 + 1, "une règle par app (forge, plus les deux de vault) et une pour YDZ", len(serve))
verifier("A2", not (set(ports) & PUBLIES), "AUCUNE commande n'utilise un port publié par une app",
         sorted(set(ports) & PUBLIES))
verifier("A3", len(set(ports)) == len(ports) and all(p == 443 or AC.PLAGE_HTTPS[0] <= p <= AC.PLAGE_HTTPS[1] for p in ports),
         "ports tous différents, tous dans la plage (443 pour YDZ seul)")
verifier("A4", all(re.match(r"^(http|https\+insecure)://127\.0\.0\.1:[0-9]{1,5}$", c) for c in cibles)
         and dict(zip(ports, cibles))[443] == "http://127.0.0.1:%d" % AC.PORT_RELAIS,
         "chaque règle relaie vers 127.0.0.1 seulement ; YDZ vers son écoute dédiée")
verifier("A5", not any("funnel" in c for c in ts.commandes) and all(isinstance(x, str) for c in ts.commandes for x in c),
         "jamais de `tailscale funnel` ; des listes d'arguments, jamais une ligne de shell")
liens = {(l["app"], l["noeud"]): l for l in node.hub.acces.status()["liens"]}
k = liens.get(("uptime-kuma", "forge"))
verifier("A6", k and k["port_app"] == 3001 and k["port"] != 3001 and k["url"] == "https://forge.tail1234.ts.net:%d/" % k["port"]
         and k["actif"], "l'interface reçoit la nouvelle adresse (port Tailscale) et le port de la maison", k and k["url"])
jf = liens.get(("jellyfin", "vault"))
verifier("A7", jf and jf["port"] != liens[("jellyfin", "forge")]["port"],
         "deux nœuds avec la même app : deux adresses distinctes (avant : la seconde était perdue)")

# ---------------------------------------------------------------------------------------- 2. stabilité
avant = {p: c for p, c in ts.regles.items()}
n = node.hub.acces.appliquer(NOEUDS)
node2, ts2, _ = tour(dict(avant), etat=json.loads(node.sys.files["/var/lib/ydz/etat.json"]))
node2.hub.acces.lire()
node2.hub.acces.appliquer(NOEUDS)
verifier("B1", n == 0 and ts2.regles == avant and not [c for c in ts2.commandes if c[:2] == ["tailscale", "serve"] and len(c) > 3
                                                       and c[2] != "status"],
         "rien ne change d'une application à l'autre, ni après un redémarrage du démon (ports gardés)")
verifier("B2", AC.port_prefere("forge:uptime-kuma") == AC.port_prefere("forge:uptime-kuma")
         and AC.PLAGE_HTTPS[0] <= AC.port_prefere("forge:uptime-kuma") <= AC.PLAGE_HTTPS[1],
         "place naturelle déterministe (empreinte de « nœud:app »)")
moins = [dict(NOEUDS[0], apps=[{"id": "uptime-kuma"}]), dict(NOEUDS[1], en_ligne=False)]
node2.hub.acces.appliquer(moins)
node2.hub.acces.appliquer(NOEUDS)
verifier("B3", ts2.regles == avant, "un nœud éteint puis rallumé retrouve les mêmes adresses (place réservée)")

# ---------------------------------------------------------------------------------------- 3. migration
anciennes = {443: "http://127.0.0.1:8790", 3001: "http://127.0.0.1:3001", 9000: "http://127.0.0.1:9000",
             8096: "http://127.0.0.1:47100",          # ancienne règle vers le relais de vault (état perdu)
             5555: "http://127.0.0.1:5555",           # règle faite à la main, hors catalogue : on n'y touche pas
             8123: "http://127.0.0.1:9999"}           # port d'app mais cible étrangère : faite à la main, gardée
etat = {"acces_https": True, "acces_ports": [443, 3001, 9000], "acces_relais": {"vault:jellyfin": 47100}}
node3, ts3, alertes3 = tour(anciennes, etat)
node3.hub.acces.lire()
node3.hub.acces.appliquer([{"nom": "forge", "en_ligne": True, "apps": [{"id": "uptime-kuma"}, {"id": "portainer"}]},
                           NOEUDS[1]])
off = sorted(int(c[2].split("=")[1]) for c in ts3.commandes if c[-1] == "off")
verifier("M1", off == [3001, 8096, 9000], "migration : les anciennes règles « même port » sont retirées (y compris hors état)", off)
verifier("M2", ts3.regles.get(5555) == "http://127.0.0.1:5555" and ts3.regles.get(8123) == "http://127.0.0.1:9999",
         "les règles faites à la main (autre port, autre cible) restent en place")
verifier("M3", not (set(ts3.regles) & (PUBLIES - {8123})) and node3.hub.acces.migration["ports"] == [3001, 8096, 9000] and alertes3,
         "après migration, plus aucune règle YDZ sur un port d'app ; Justin est prévenu", node3.hub.acces.migration)
st3 = node3.hub.acces.status()
verifier("M4", st3["migration"] and st3["plage_https"] == list(AC.PLAGE_HTTPS), "l'état transmis à l'interface signale la migration")
# option éteinte, état perdu : la migration se fait quand même (au démarrage du démon)
node4, ts4, _ = tour({3001: "http://127.0.0.1:3001", 443: "http://127.0.0.1:8790"}, {"acces_https": False})
node4.hub.acces.lire()
node4.hub.acces.appliquer(NOEUDS)
verifier("M5", 3001 not in ts4.regles and not [c for c in ts4.commandes if "--bg" in c],
         "option éteinte : l'ancienne règle est retirée, aucune nouvelle n'est créée", ts4.regles)

# (A45-02) la reconnaissance « à la forme » ne sert qu'une fois : une règle de cette forme faite à la main PLUS TARD reste
ts3.regles[8096] = "http://127.0.0.1:8096"
ts3.commandes.clear()
node3.hub.acces.appliquer([{"nom": "forge", "en_ligne": True, "apps": [{"id": "uptime-kuma"}, {"id": "portainer"}]},
                           NOEUDS[1]])
verifier("M6", ts3.regles.get(8096) == "http://127.0.0.1:8096" and not [c for c in ts3.commandes if c[-1] == "off"]
         and node3.state.get("acces_migre_145") is True,
         "migration faite une seule fois : une règle « même port » créée à la main ensuite n'est jamais retirée",
         [c for c in ts3.commandes if c[-1] == "off"])

# ---------------------------------------------------------------------------------------- 4. désactivation
node2.hub.acces.regler(False)
verifier("D1", not ts2.regles, "désactiver l'option retire TOUTES les règles que YDZ avait posées", ts2.regles)
verifier("D2", node2.hub.acces.status()["liens"] == [], "et l'interface n'affiche plus d'adresse")

# ---------------------------------------------------------------------------------------- 5. entrées hostiles
refuses = 0
essais = [(0, "http://127.0.0.1:3001"), (65536, "http://127.0.0.1:3001"), (-1, "http://127.0.0.1:3001"),
          (True, "http://127.0.0.1:3001"), ("18400", "http://127.0.0.1:3001"), (3001, "http://127.0.0.1:3001"),
          (22, "http://127.0.0.1:3001"), (8443, "http://127.0.0.1:8090"), (18399, "http://127.0.0.1:3001"),
          (18800, "http://127.0.0.1:3001"), (443, "http://127.0.0.1:80"), (18400, "http://127.0.0.1:80"),
          (18400, "http://127.0.0.1:7681"), (18400, "http://192.168.1.10:3001"), (18400, "http://127.0.0.1:3001/"),
          (18400, "http://127.0.0.1:3001; rm -rf /"), (18400, "http://127.0.0.1:3001\n--funnel"),
          (18400, "http://127.0.0.1:99999"), (18400, "http://127.0.0.1:0"), (18400, None), (18400, ["http://127.0.0.1:3001"]),
          (18400, "https+insecure://127.0.0.1:3001 --set-path=/"), (18400, "file:///etc/shadow")]
for port, cible in essais:
    try:
        AC.commande_serve(port, cible, interdits=PUBLIES)
    except (ValueError, TypeError):
        refuses += 1
verifier("H1", refuses == len(essais), "commande_serve refuse ports hors bornes, ports d'app/système, cibles douteuses",
         "%d/%d" % (refuses, len(essais)))
ok = AC.commande_serve(18400, "http://127.0.0.1:3001", interdits=PUBLIES)
verifier("H2", ok == ["tailscale", "serve", "--bg", "--https=18400", "http://127.0.0.1:3001"], "une règle légitime passe", ok)
n_off = 0
for p in ("443", -1, 0, 70000, True, None, 1.5):
    try:
        AC.commande_off(p)
    except ValueError:
        n_off += 1
verifier("H3", n_off == 7, "commande_off refuse tout port qui n'est pas un entier 1-65535")
node5, ts5, _ = tour(etat={"acces_https": True, "acces_https_ports": {"forge:uptime-kuma": 3001, "x": "18401", "forge:netdata": 22}})
node5.hub.acces.lire()
hostiles = [{"nom": "forge", "en_ligne": True, "apps": [{"id": "uptime-kuma"}, {"id": "netdata"}, {"id": "../x"}, {"id": "a b"},
                                                         {"id": "uptime-kuma;id"}, {"id": None}, "pas un objet"]},
            {"nom": "vault;reboot", "en_ligne": True, "ip": "192.168.1.42", "apps": [{"id": "jellyfin"}]},
            {"nom": "VAULT", "en_ligne": True, "ip": "1.2.3.4", "apps": [{"id": "jellyfin"}]}]
try:
    node5.hub.acces.appliquer(hostiles)
    plante = None
except Exception as ex:               # noqa: BLE001
    plante = ex
tout = " ".join(x for c in ts5.commandes for x in c)
p5 = [int(c[3].split("=")[1]) for c in ts5.commandes if "--bg" in c]
verifier("H4", plante is None and not any(x in tout for x in ("..", ";", "a b", "reboot", "VAULT", "1.2.3.4")),
         "pairs menteurs (noms d'app ou de nœud farfelus) : ignorés, jamais dans une commande", plante or "")
verifier("H5", 3001 not in p5 and 22 not in p5 and all(p == 443 or AC.dans_plage(p) for p in p5),
         "état trafiqué (port d'app ou port système gardé dans l'état) : réattribué dans la plage", p5)
verifier("H6", AC.choisir_port("x", set(range(AC.PLAGE_HTTPS[0], AC.PLAGE_HTTPS[1] + 1)), set()) is None,
         "plage pleine : aucun port plutôt qu'un port interdit")

print()
print("%d échec(s)%s" % (len(echecs), (" : " + ", ".join(echecs)) if echecs else ""))
sys.exit(1 if echecs else 0)

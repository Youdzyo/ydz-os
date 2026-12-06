#!/usr/bin/env python3
"""Régression 1.0.58 — suivi : appareils connus et alerte, clé Tailscale qui expire, sauvegarde vérifiée.

    python3 securite/regression/1.0.58-suivi.py [dossier src]

Le démon simulé EN MÉMOIRE (horloge fausse : s.now = lambda: s.t, horloge monotone fausse aussi ; le serveur HTTP sur un
port libre de 127.0.0.1, jamais ydzd --sim). Vérifie :
  * appareils : migration (nommé = connu), alerte « inconnu » à l'arrivée puis au plus une fois par jour (jamais / une
    fois / chaque jour), persistance du rappel après un redémarrage, « tout reconnaître » (présents seulement),
    « Préviens-moi » (5 au plus, connus seulement, présence lissée : parti après 10 min, pas d'alerte pour une veille du
    Wi-Fi), nom hostile (libellé fixe gardé, texte envoyé nettoyé par texte_alerte), écritures comptées ;
  * clé Tailscale : lecture tolérante de Self.KeyExpiry (absente, nulle, farfelue, hostile), au plus une fois par heure
    sur l'appel existant (aucune autre commande), alertes 14 j / 3 j / jour même une seule fois chacune (redémarrage
    compris), palier le plus urgent seulement, clé renouvelée, état publié ;
  * sauvegarde vérifiée : commandes exactes (envoi, relecture, déchiffrement), deux écritures de l'état par sauvegarde
    vérifiée, fichier corrompu sur le PC détecté, phrase fausse, archive incomplète, archive hostile (chemins « .. »,
    absolus, liens : rien n'est écrit), bornes (entrées, durée), annulation, jamais deux à la fois, PC éteint (impossible
    puis reprise automatique), phrase de chiffrement absente des commandes, des journaux, des alertes et de l'état publié ;
  * accès par niveau (anonyme, écran, code PIN) ; rien dans l'espace visiteurs.
"""
import hashlib
import io
import json
import os
import shutil
import socket
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request

os.environ["TZ"] = "Europe/Paris"
time.tzset()

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1058-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import acces as AC              # noqa: E402
from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import sauvegarde as SV         # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz import voisins as VO            # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import Res               # noqa: E402

SV.DOSSIER_TMP = os.path.join(TMP, "travail")
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
echecs = []
CONF = "noeuds=forge\nrole=forge\n"
XSS = "<img src=x onerror=alert(1)> @everyone [clic](https://piege.example) ‮elif"


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-5s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""),
          flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h, mi, s=0):
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


def nouveau(s=None, t=None):
    """Un démon simulé. Avec `s` : le MÊME système (fichiers gardés) — c'est un redémarrage du démon."""
    if s is None:
        s = SimSystem("forge", BASE)
        s.t = heure(2027, 3, 1, 9, 0) if t is None else t
        s.m = 1000.0
        s.now = lambda: s.t
        s.monotonic = lambda: s.m
    node = Node(s, config.Config(*config.parse_conf(CONF)), BASE)
    node.local.open = False
    node.hub.notifs.reglages()            # sujet ntfy tiré une fois (écriture d'installation, hors des comptes)
    alertes = []
    node.hub.relais.append(alertes.append)
    return s, node, alertes


def avancer(s, sec):
    s.t += sec
    s.m += sec


def compter_ecritures(s, node):
    ecrits = []
    vraie = s.write

    def ecrire(path, *a, **k):
        if path == node.state.path:
            ecrits.append(path)
            if os.environ.get("YDZ_DEBUG"):
                import traceback
                traceback.print_stack(limit=6)
        return vraie(path, *a, **k)
    s.write = ecrire
    return ecrits


def erreur(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return (e.status, e.code)


try:
    # ================================================================================ 1. appareils connus
    s, node, al = nouveau()
    node.state.set("appareils", {
        "aa:00:00:00:00:01": {"ip": "192.168.1.11", "nom_perso": "PC de Justin", "nom_auto": "DESKTOP", "premiere_vue": 1,
                              "derniere_vue": 1},
        "aa:00:00:00:00:02": {"ip": "192.168.1.12", "nom_perso": "", "nom_auto": "Galaxy", "premiere_vue": 1,
                              "derniere_vue": 1}})
    s, node, al = nouveau(s)                                    # redémarrage après la mise à jour
    v = node.hub.voisins
    v.chercher_nom = lambda ip: ""
    l = {a["mac"]: a for a in v.liste()}
    verifier("A1", l["aa:00:00:00:00:01"]["connu"] is True and l["aa:00:00:00:00:02"]["connu"] is False
             and all(a["prevenir"] is False for a in l.values()),
             "migration : l'appareil nommé par Justin est connu, l'autre non ; « Préviens-moi » éteint partout")
    ecrits = compter_ecritures(s, node)
    maison = {"aa:00:00:00:00:01": "192.168.1.11", "aa:00:00:00:00:02": "192.168.1.12"}
    v.integrer(dict(maison))
    st = v.status()
    rap1 = [a for a in al if a["type"] == "nouvel_appareil"]
    verifier("A2", st["inconnus_presents"] == 1 and "inconnus" not in st and len(rap1) == 1
             and rap1[0]["texte"] == "Un appareil inconnu est toujours sur le réseau" and len(ecrits) == 1,
             "inconnu déjà là à la mise à jour : un rappel (libellé fixe), une écriture (appareils + rappel ensemble)",
             (st["inconnus_presents"], [a["texte"] for a in rap1], len(ecrits)))
    del al[:], ecrits[:]
    v.chercher_nom = lambda ip: XSS
    for i in range(12):                                         # une heure de balayages
        avancer(s, 300)
        v.integrer(dict(maison, **({"bb:00:00:00:00:09": "192.168.1.66"} if i >= 1 else {})))
    inc = [a for a in al if a["type"] == "nouvel_appareil"]
    envoi = inc[0].get("texte_envoi", "") if inc else ""
    verifier("A3", len(inc) == 1 and inc[0]["texte"] == "Appareil inconnu sur le réseau" and inc[0]["niveau"] == "warn"
             and "192.168.1.66" in envoi and "BB:00:00:00:00:09" in envoi and "img" in envoi
             and not any(c in envoi for c in "<>@[]\u202e") and "https" not in envoi and "piege.example" not in envoi,
             "appareil nouveau : une alerte, libellé fixe ; le nom hostile n'est que dans le texte envoyé, nettoyé", envoi)
    journal = [x.get("texte") for x in node.hub.activite.liste(30, "auto")]
    recentes = [x.get("texte") for x in node.hub.notifs.recentes]
    verifier("A4", not any("img" in (t or "") or "everyone" in (t or "") for t in journal + recentes),
             "journal d'activité et liste des alertes : jamais le nom venu du réseau", journal[:3])
    verifier("A5", len(ecrits) <= 3, "une heure de balayages (un nouvel appareil) : %d écriture(s) de l'état" % len(ecrits))
    del al[:]
    for i in range(12 * 23):                                    # 23 h de plus : pas de rappel (le dernier date d'1 h)
        avancer(s, 300)
        v.integrer(dict(maison, **{"bb:00:00:00:00:09": "192.168.1.66"}))
    verifier("A6", not [a for a in al if a["type"] == "nouvel_appareil"], "moins de 24 h après l'alerte : rien")
    for i in range(12):
        avancer(s, 300)
        v.integrer(dict(maison, **{"bb:00:00:00:00:09": "192.168.1.66"}))
    rap = [a for a in al if a["type"] == "nouvel_appareil"]
    verifier("A7", len(rap) == 1 and rap[0]["texte"] == "2 appareils inconnus sont toujours sur le réseau",
             "« chaque jour » : un seul rappel par 24 h tant que des inconnus restent", [a["texte"] for a in rap])
    s, node, al = nouveau(s)                                    # redémarrage : le rappel est persisté
    v = node.hub.voisins
    v.chercher_nom = lambda ip: ""
    avancer(s, 300)
    v.integrer(dict(maison, **{"bb:00:00:00:00:09": "192.168.1.66"}))
    verifier("A8", not [a for a in al if a["type"] == "nouvel_appareil"], "redémarrage du démon : pas de rappel en double")
    v.regler_suivi({"alerte_inconnus": "une_fois"})
    avancer(s, 2 * 86400)
    v.integrer(dict(maison, **{"bb:00:00:00:00:09": "192.168.1.66", "bb:00:00:00:00:0a": "192.168.1.67"}))
    une = [a["texte"] for a in al if a["type"] == "nouvel_appareil"]
    v.regler_suivi({"alerte_inconnus": "jamais"})
    v.integrer(dict(maison, **{"bb:00:00:00:00:0b": "192.168.1.68"}))
    jamais = [a["texte"] for a in al if a["type"] == "nouvel_appareil"]
    verifier("A9", une == ["Appareil inconnu sur le réseau"] and jamais == une
             and erreur(v.regler_suivi, {"alerte_inconnus": "souvent"}) == (400, "alerte_inconnus"),
             "« une fois » : l'arrivée seulement, pas de rappel ; « jamais » : rien ; valeur inconnue refusée", jamais)
    v.regler_suivi({"alerte_inconnus": "chaque_jour"})
    # « tout reconnaître » : les présents seulement
    v.integrer(dict(maison))                                     # les bb:… sont partis
    n_tout = v.tout_reconnaitre()
    l = {a["mac"]: a for a in v.liste()}
    verifier("A10", n_tout == 1 and l["aa:00:00:00:00:02"]["connu"] and not l["bb:00:00:00:00:09"]["connu"]
             and v.status()["inconnus_presents"] == 0, "« tout reconnaître » : seulement les appareils présents", n_tout)
    # « Préviens-moi »
    verifier("A11", erreur(v.prevenir, "bb:00:00:00:00:09", True) == (400, "prevenir")
             and erreur(v.prevenir, "aa:00:00:00:00:01", "oui") == (400, "prevenir")
             and erreur(v.reconnaitre, "aa:00:00:00:00:01", 1) == (400, "connu")
             and erreur(v.reconnaitre, "cc:00:00:00:00:00", True) == (404, "appareil"),
             "« Préviens-moi » : connus seulement, booléens stricts ; appareil absent : 404")
    tel = "aa:00:00:00:00:02"
    v.prevenir(tel, True)
    del al[:]
    pres = lambda: [(a["texte"], a.get("texte_envoi")) for a in al if a["type"] == "presence"]   # noqa: E731
    avancer(s, 300)
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11"})           # absent 5 min (veille du Wi-Fi)
    avancer(s, 300)
    v.integrer(dict(maison))                                     # revenu
    p1 = pres()
    avancer(s, 300)
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11"})
    avancer(s, 300)
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11"})           # absent depuis 10 min
    p2 = pres()
    avancer(s, 300)
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11"})
    avancer(s, 300)
    v.integrer(dict(maison))
    p3 = pres()
    verifier("A12", p1 == [] and len(p2) == 1 and p2[0][0] == "Appareil suivi : parti du réseau"
             and len(p3) == 2 and p3[1][0] == "Appareil suivi : arrivé sur le réseau" and "img src" in (p3[1][1] or "")
             and not any(c in (p3[1][1] or "") for c in "<>@[]"),
             "présence lissée : 5 min d'absence ne disent rien ; parti après 10 min ; arrivé au retour (nom dans l'envoi)",
             p3)
    v.reconnaitre(tel, False)
    verifier("A13", v.liste()[[a["mac"] for a in v.liste()].index(tel)]["prevenir"] is False,
             "ne plus reconnaître un appareil coupe « Préviens-moi »")
    for i in range(6):
        mac = "dd:00:00:00:00:%02x" % i
        v.connus[mac] = {"ip": "192.168.1.%d" % (90 + i), "nom_perso": "", "nom_auto": "", "connu": True, "prevenir": False}
    for i in range(5):
        v.prevenir("dd:00:00:00:00:%02x" % i, True)
    verifier("A14", erreur(v.prevenir, "dd:00:00:00:00:05", True) == (400, "prevenir") and v.status()["suivis"] == 5,
             "5 appareils suivis au plus")
    # écritures : réseau calme, 2 h
    del ecrits[:]
    ecrits = compter_ecritures(s, node)
    for i in range(24):
        avancer(s, 300)
        v.integrer(dict(maison))
    verifier("A15", len(ecrits) <= 2, "réseau calme pendant 2 h : %d écriture(s)" % len(ecrits))
    # A58-07 : inondation d'adresses MAC (3 nouvelles par balayage pendant 1 h) : une alerte par balayage, budget à part
    s, node, al = nouveau()
    v = node.hub.voisins
    v.chercher_nom = lambda ip: ""
    node.state.set("notifications", dict(node.state.get("notifications"), ntfy_actif=True))
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11"})
    n_ = 0
    for b in range(12):
        avancer(s, 300)
        vus = {"aa:00:00:00:00:01": "192.168.1.11"}
        for _ in range(3):
            n_ += 1
            vus["02:00:%02x:%02x:00:01" % (n_ >> 8 & 255, n_ & 255)] = "192.168.1.200"
        v.integrer(vus)
    inc = [a for a in al if a["type"] == "nouvel_appareil"]
    lim = node.hub.notifs.limiteur
    warn_avant = len(lim.envois.get("warn", []))
    sauv = node.hub.notifs.relayer({"type": "sauvegarde", "niveau": "warn", "texte": "Sauvegarde ratée : essai", "heure": int(s.t)})
    verifier("A58-07", len(inc) == 12 and all(a["texte"] == "3 appareils inconnus sur le réseau" for a in inc)
             and len(lim.envois.get("voisins", [])) == 10 and warn_avant == 0 and sauv is True,
             "3 inconnus par balayage pendant 1 h : une alerte par balayage, budget « voisins » (10/h) à part, « Sauvegarde ratée » part toujours",
             (len(inc), len(lim.envois.get("voisins", [])), sauv))
    st = node.dispatch("GET", "/api/etat", {}, {}, {"local": True})[1]["reseau_maison"]
    detail = node.dispatch("GET", "/api/appareils", {}, {}, {"local": True})[1]
    verifier("A58-11", st["inconnus_presents"] == 4 and "inconnus" not in st and "192.168.1.200" not in json.dumps(st)
             and "02:00" not in json.dumps(st) and detail["nouveaux"] and detail["nouveaux"][0]["mac"].startswith("02:00"),
             "/api/etat (niveau « lecture ») : le nombre d'inconnus seulement, ni nom, ni adresse IP, ni adresse matérielle "
             "(le détail reste dans GET /api/appareils)")
    reseau_js = open(os.path.join(BASE, "ui", "js", "vues", "reseau.js"), encoding="utf-8").read()
    verifier("A58-11b", "copie l'adresse matérielle d'un appareil connu passe pour lui" in reseau_js,
             "interface : la limite « un appareil qui copie l'adresse matérielle d'un appareil connu passe pour lui » est écrite")

    # ================================================================================ 2. clé Tailscale
    s, node, al = nouveau(t=heure(2027, 3, 1, 9, 0))
    ac = node.hub.acces
    TS = {"exp": None, "brut": None}
    appels = []

    def tailscale_status():
        d = {"BackendState": "Running", "Self": {"DNSName": "forge.tail1234.ts.net.", "TailscaleIPs": ["100.64.0.1"]},
             "CurrentTailnet": {"MagicDNSEnabled": True}, "CertDomains": ["forge.tail1234.ts.net"]}
        if TS["brut"] is not None:
            d["Self"]["KeyExpiry"] = TS["brut"]
        elif TS["exp"] is not None:
            d["Self"]["KeyExpiry"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(TS["exp"]))
        return json.dumps(d)
    vrai_run = s.run

    def run_ts(argv, input=None, timeout=30, env=None):
        appels.append(list(argv))
        if argv[:2] == ["tailscale", "status"]:
            return Res(0, tailscale_status(), "")
        return vrai_run(argv, input, timeout, env)
    s.run = run_ts
    ecrits = compter_ecritures(s, node)
    TS["exp"] = s.t + 20 * 86400
    ac.lire()
    c = ac.status()["cle"]
    verifier("K1", c and c["expire"] == int(TS["exp"]) and c["jours"] == 20 and c["n_expire_pas"] is False
             and ac.status()["console_machines"] == "https://login.tailscale.com/admin/machines"
             and not [a for a in al if a["type"] == "cle_tailscale"] and ecrits == [],
             "expire dans 20 jours : affichée, pas d'alerte, rien d'écrit", c)
    TS["exp"] = s.t + 13 * 86400
    avancer(s, 60)
    ac.lire()
    verifier("K2", ac.status()["cle"]["jours"] == 19, "relue au plus une fois par heure (même appel existant)")
    n_appels = len(appels)
    for i in range(60):
        avancer(s, 60)
        ac.lire()
    k = [a for a in al if a["type"] == "cle_tailscale"]
    verifier("K3", len(k) == 1 and k[0]["niveau"] == "warn" and "dans 13 jours" in k[0]["texte"]
             and "console Tailscale" in k[0]["texte"] and len(ecrits) == 1
             and all(a == ["tailscale", "status", "--json", "--peers=false"] for a in appels[n_appels:]),
             "à moins de 14 jours : une alerte « warn », une écriture ; seule commande : tailscale status --json --peers=false",
             (k[0]["texte"] if k else None, len(ecrits)))
    for i in range(48):
        avancer(s, 3600)
        ac.lire()
    s, node, al2 = nouveau(s)                                  # redémarrage
    s.run = run_ts
    node.hub.acces.lire()
    ac = node.hub.acces
    verifier("K4", len([a for a in al if a["type"] == "cle_tailscale"]) == 1 and not al2,
             "48 h plus tard et après un redémarrage : pas de répétition")
    al = al2
    avancer(s, 9 * 86400)                                      # reste ~2 jours
    ac.lire()
    avancer(s, 3600)
    ac.lire()
    k = [a for a in al if a["type"] == "cle_tailscale"]
    verifier("K5", len(k) == 1 and k[0]["niveau"] == "warn" and "dans 2 jours" in k[0]["texte"], "à 3 jours : une alerte", k)
    avancer(s, 30 * 3600)                                       # reste < 24 h
    ac.lire()
    k = [a for a in al if a["type"] == "cle_tailscale"]
    verifier("K6", len(k) == 2 and k[1]["niveau"] == "crit" and "aujourd'hui" in k[1]["texte"],
             "le jour même : « crit »", k[-1]["texte"] if k else None)
    ecrits = compter_ecritures(s, node)
    TS["exp"] = s.t + 180 * 86400                               # clé renouvelée
    avancer(s, 3600)
    ac.lire()
    avancer(s, 3600)
    ac.lire()
    verifier("K7", len([a for a in al if a["type"] == "cle_tailscale"]) == 2 and len(ecrits) == 1
             and node.state.get("acces_cle") == {"expire": int(TS["exp"]), "faits": []} and ac.status()["cle"]["jours"] == 179,
             "clé renouvelée : paliers remis à zéro (une écriture), pas d'alerte", node.state.get("acces_cle"))
    s, node, al = nouveau(t=heure(2027, 3, 1, 9, 0))           # démarrage à J-2 : le palier le plus urgent seulement
    s.run = run_ts
    TS["exp"] = s.t + 2 * 86400
    node.hub.acces.lire()
    k = [a for a in al if a["type"] == "cle_tailscale"]
    verifier("K8", len(k) == 1 and "dans 2 jours" in k[0]["texte"]
             and node.state.get("acces_cle")["faits"] == ["3", "14"],
             "première lecture à J-2 : une seule alerte (3 jours), celle de 14 jours n'est pas rattrapée", k)
    hostiles = [None, "0001-01-01T00:00:00Z", "", "<script>alert(1)</script>", "x" * 5000, 1234567890, ["2027"],
                {"a": 1}, "2027-13-45T99:99:99Z", "2027-03-10T10:00:00", "9999-01-01T00:00:00Z", "2027-03-10T10:00:00.123456789+02:00"]
    res = []
    for h in hostiles:
        s, node, al = nouveau(t=heure(2027, 3, 1, 9, 0))
        s.run = run_ts
        TS["exp"], TS["brut"] = None, h
        try:
            node.hub.acces.lire()
            res.append(node.hub.acces.status()["cle"])
        except Exception as ex:                                 # noqa: BLE001
            res.append("EXCEPTION %r" % ex)
    TS["brut"] = None
    attendu = AC.lire_expiration("2027-03-10T10:00:00.123456789+02:00")
    verifier("K9", all(isinstance(r, dict) and r["n_expire_pas"] for r in res[:-1])
             and res[-1]["expire"] == attendu == int(heure(2027, 3, 10, 9, 0)) and res[-1]["jours"] == 9,
             "Self.KeyExpiry absent, nul, farfelu ou hostile : « n'expire pas », jamais d'erreur ; décalage horaire lu",
             [r if not isinstance(r, dict) else r.get("n_expire_pas") for r in res])
    s, node, al = nouveau()
    node.hub.acces.lire()                                       # sortie vide (Tailscale ne répond pas)
    verifier("K10", node.hub.acces.status()["cle"] is None, "Tailscale muet : date inconnue (rien d'inventé)")
    s.run = lambda argv, *a, **k: Res(0, json.dumps({"BackendState": "Running", "Self": ["pas", "un", "objet"]}), "")
    node.hub.acces.lire()
    verifier("K11", node.hub.acces.status()["cle"] == {"expire": None, "n_expire_pas": True, "jours": None,
                                                       "lu": int(s.t)}, "Self qui n'est pas un objet : toléré")

    # A58-08 : date gardée, paliers, types
    s, node, al = nouveau(t=heure(2027, 3, 1, 9, 0))
    ac = node.hub.acces
    T8 = {"etat": "Running", "k": None}

    def run8(argv, *a, **k):
        d = {"BackendState": T8["etat"], "Self": {"DNSName": "forge.t.ts.net."}}
        if T8["k"]:
            d["Self"]["KeyExpiry"] = T8["k"]
        return Res(0, json.dumps(d), "")
    s.run = run8
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))   # noqa: E731
    exp = s.t + 2 * 86400
    T8["k"] = iso(exp); ac.lire(forcer=True)
    T8["k"] = None; ac.lire(forcer=True)
    T8["k"] = iso(exp); ac.lire(forcer=True)
    T8["k"] = iso(exp + 1); ac.lire(forcer=True)
    n1 = len([a for a in al if a["type"] == "cle_tailscale"])
    avancer(s, 3 * 86400)                                       # la clé expire pendant que la tour est déconnectée
    T8["etat"], T8["k"] = "NeedsLogin", None
    ac.lire(forcer=True)
    c8 = ac.status()["cle"]
    k8 = [a for a in al if a["type"] == "cle_tailscale"]
    T8["etat"], T8["k"] = "Running", iso(exp + 3600)
    ac.lire(forcer=True)
    n3 = len([a for a in al if a["type"] == "cle_tailscale"])
    T8["k"] = iso(s.t + 180 * 86400)
    ac.lire(forcer=True)
    bizarres = [{"Self": {"DNSName": 5}}, {"Self": {"TailscaleIPs": 7}}, {"CertDomains": 3, "Self": {"DNSName": "a."}},
                {"BackendState": ["Running"]}, {"CurrentTailnet": {"Name": 5, "MagicDNSEnabled": "oui"}},
                {"Self": {"KeyExpiry": "2027-02-31T00:00:00Z"}}, {"Self": {"KeyExpiry": "2027-03-01T00:00:00+99:99"}}]
    res8 = []
    for b in bizarres:
        try:
            res8.append(AC.lire_statut(json.dumps(b)))
        except Exception as ex:                                 # noqa: BLE001
            res8.append("EXCEPTION %r" % ex)
    verifier("A58-08", n1 == 1 and c8 and c8["expiree"] is True and abs(c8["expire"] - int(exp)) <= 1 and len(k8) == 2
             and k8[1]["niveau"] == "crit" and "a expiré" in k8[1]["texte"] and n3 == 2
             and node.state.get("acces_cle")["faits"] == []
             and all(isinstance(r, dict) for r in res8) and res8[0]["nom_dns"] is None and res8[3]["etat"] is None
             and res8[5]["cle_expire"] is None and res8[6]["cle_expire"] is None,
             "clé : date absente une fois ou qui bouge d'une seconde = pas de nouvelle alerte ; déconnectée (NeedsLogin) = "
             "« expirée le … » + alerte « crit » ; paliers remis à zéro seulement si la date avance de plus d'un jour ; types farfelus tolérés",
             (n1, c8, [a["niveau"] for a in k8], n3))
    # ================================================================================ 3. sauvegarde vérifiée
    DONNEES = os.path.join(TMP, "donnees")
    os.makedirs(os.path.join(DONNEES, "etc"), exist_ok=True)
    for i in range(5):
        with open(os.path.join(DONNEES, "etc", "f%d.conf" % i), "w") as f:
            f.write("valeur=%d\n" % i * 40)
    PC = {"allume": True, "fichiers": {}, "lent": 0.0, "injoignable": False, "aide": "  --client-protection=sign|encrypt|off\n"}
    CMD = []                                                    # toutes les commandes (run et processus), avec env

    def chiffre(data, phrase):
        cle = hashlib.sha256(phrase.encode()).digest()
        return b"Salted__" + hashlib.sha256(cle).digest()[:8] + bytes(b ^ cle[i % 32] for i, b in enumerate(data))

    def dechiffre(data, phrase):
        cle = hashlib.sha256(phrase.encode()).digest()
        ok = data[:8] == b"Salted__" and data[8:16] == hashlib.sha256(cle).digest()[:8]
        return ok, bytes(b ^ cle[i % 32] for i, b in enumerate(data[16:]))

    class Proc:
        def __init__(self, out, rc, lent=0.0):
            self.stdout = self
            self._b, self.returncode, self.lent, self.tue = io.BytesIO(out), rc, lent, False

        def read(self, n=-1):
            if self.tue:
                return b""
            if self.lent:
                time.sleep(self.lent)
            return self._b.read(min(n, 1024) if self.lent and n and n > 0 else n)

        def poll(self):
            return self.returncode if (self.tue or not self.lent or self._b.tell() >= len(self._b.getvalue())) else None

        def wait(self, timeout=None):
            return -9 if self.tue else self.returncode

        def kill(self):
            self.tue = True

    def run_sv(argv, input=None, timeout=30, env=None):
        CMD.append((list(argv), dict(env or {})))
        if argv[:2] == ["openssl", "enc"] and "-d" not in argv:
            src, dest = argv[argv.index("-in") + 1], argv[argv.index("-out") + 1]
            with open(src, "rb") as f:
                data = f.read()
            with open(dest, "wb") as f:
                f.write(chiffre(data, env["YDZ_PHRASE"]))
            return Res(0, "", "")
        if argv == ["smbclient", "--help"]:
            return Res(0, "Usage: smbclient [OPTIONS] service <password>\n" + PC["aide"], "")
        if argv[0] == "smbclient":
            c = argv[argv.index("-c") + 1]
            if c.startswith("put "):
                local, distant = [x.strip('"') for x in c[4:].split('" "')]
                with open(local.strip('"'), "rb") as f:
                    PC["fichiers"][distant.strip('"')] = f.read()
                return Res(0, "putting file\n", "")
            if c.startswith("ls "):
                return Res(0, "".join("  %s   A   %d  Mon Mar  1 09:00:00 2027\n" % (k, len(v)) for k, v in PC["fichiers"].items()), "")
            if c.startswith("del "):
                for n_ in c.split('"')[1::2]:
                    PC["fichiers"].pop(n_, None)
                return Res(0, "", "")
        return Res(0, "", "")

    def processus_sv(argv, env=None, erreurs=False):
        CMD.append((list(argv), dict(env or {})))
        fsize = None
        if argv[0] == "prlimit":                                # le noyau borne la taille du fichier écrit
            fsize, argv = int(argv[1].split("=")[1]), argv[argv.index("--") + 1:]
        if argv[0] == "smbclient":
            c = argv[argv.index("-c") + 1]
            distant, local = c[5:-1].split('" "')
            if PC["injoignable"]:
                return Proc(b"do_connect: Connection to 192.168.1.23 failed (Error NT_STATUS_HOST_UNREACHABLE)\n", 1)
            if distant not in PC["fichiers"]:
                return Proc(b"NT_STATUS_OBJECT_NAME_NOT_FOUND opening remote file \\" + distant.encode() + b"\n", 1)
            data = PC["fichiers"][distant] + PC.get("rallonge", b"")
            with open(local, "wb") as f:
                f.write(data[:fsize] if fsize is not None else data)
            if fsize is not None and len(data) > fsize:
                return Proc(b"getting file\n", -25)              # SIGXFSZ
            return Proc(b"getting file \\%s of size %d as %s\n" % (distant.encode(), len(PC["fichiers"][distant]), local.encode()), 0)
        if argv[:3] == ["openssl", "enc", "-d"]:
            with open(argv[argv.index("-in") + 1], "rb") as f:
                ok, clair = dechiffre(f.read(), env["YDZ_PHRASE"])
            return Proc(clair if ok else os.urandom(max(16, len(clair))), 0 if ok else 1, PC["lent"])
        return Proc(b"", 127)

    def demon_sv(t=None):
        s, node, al = nouveau(t=t)
        s.run, s.processus = run_sv, processus_sv
        sv = node.hub.sauvegarde
        sv.sources = (os.path.join(DONNEES, "etc"),)
        sv.pc_allume = lambda r: PC["allume"]
        node.state.set("sauvegarde", dict(SV.DEFAUTS, actif=True, hote="192.168.1.23"))
        sv.reglages()                                            # mot de passe et phrase tirés une fois
        return s, node, al, sv

    s, node, al, sv = demon_sv()
    PHRASE = sv.reglages()["phrase"]
    MDP = sv.reglages()["mot_de_passe"]
    ecrits = compter_ecritures(s, node)
    del CMD[:]
    sv.lancer(manuel=True)
    d = sv.status()["derniere"]
    nom = d["fichier"]
    T = SV.DOSSIER_TMP
    attendues = [
        ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt", "-in", T + "/" + nom[:-4], "-out",
         T + "/" + nom, "-pass", "env:YDZ_PHRASE"],
        ["smbclient", "--help"],
        ["smbclient", "//192.168.1.23/YDZ-Sauvegardes", "-A", T + "/smb-auth", "-m", "SMB3", "--client-protection=encrypt",
         "-c", 'put "%s/%s" "%s"' % (T, nom, nom)],
        ["smbclient", "//192.168.1.23/YDZ-Sauvegardes", "-A", T + "/smb-auth", "-m", "SMB3", "--client-protection=encrypt",
         "-c", "ls ydz-forge-*.tar.gz*"],
        ["prlimit", "--fsize=%d" % (len(PC["fichiers"][nom]) + SV.MARGE_RELECTURE), "--core=0", "--",
         "smbclient", "//192.168.1.23/YDZ-Sauvegardes", "-A", T + "/smb-auth-verif", "-m", "SMB3",
         "--client-protection=encrypt", "-c", 'get "%s" "%s/verif.tar.gz.enc"' % (nom, T)],
        ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-in", T + "/verif.tar.gz.enc", "-pass",
         "env:YDZ_PHRASE"],
    ]
    verifier("S1", [c for c, _ in CMD] == attendues, "commandes lancées : exactement l'envoi, le ménage, la relecture, "
             "le déchiffrement (rien d'autre)", [c[:3] for c, _ in CMD])
    verifier("S2", d["ok"] and d["verifiee"] == "oui" and d["verifiee_le"] == int(s.t) and d["verif_raison"] is None
             and "sha256" not in d and len(ecrits) == 2,
             "sauvegarde réussie puis vérifiée : « oui », daté ; empreinte non publiée ; deux écritures de l'état",
             (d, len(ecrits)))
    brut = node.state.get("sauvegarde_etat")["derniere"]
    with open(os.path.join(TMP, "pc-copie"), "wb") as f:
        f.write(PC["fichiers"][nom])
    verifier("S3", brut["sha256"] == hashlib.sha256(PC["fichiers"][nom]).hexdigest() and brut["taille_envoi"] == len(PC["fichiers"][nom])
             and not os.path.exists(T + "/verif.tar.gz.enc") and not os.path.exists(T + "/smb-auth-verif")
             and T + "/smb-auth-verif" not in s.files,
             "empreinte de l'envoi gardée ; copie relue et identifiants effacés après")
    tout = json.dumps([c for c, _ in CMD]) + json.dumps(node.hub.activite.liste(100, "tout"), ensure_ascii=False) \
        + json.dumps(al, ensure_ascii=False) + json.dumps(list(node.hub.notifs.recentes), ensure_ascii=False) \
        + json.dumps(node.dispatch("GET", "/api/etat", {}, {}, {"local": True})[1], ensure_ascii=False) \
        + json.dumps(sv.status(), ensure_ascii=False)
    verifier("S4", PHRASE not in tout and MDP not in tout and all(e.get("YDZ_PHRASE") == PHRASE for c, e in CMD if c[0] == "openssl")
             and not any(e for c, e in CMD if c[0] in ("smbclient", "prlimit")),
             "phrase et mot de passe : jamais dans une commande, un journal, une alerte ni l'état publié (phrase par l'environnement)")
    # fichier corrompu sur le PC
    del al[:]
    contenu = bytearray(PC["fichiers"][nom])
    contenu[len(contenu) // 2] ^= 0x40
    PC["fichiers"][nom] = bytes(contenu)
    ecrits = compter_ecritures(s, node)
    sv.verifier(manuel=True)
    d = sv.status()["derniere"]
    w = [a for a in al if a["type"] == "sauvegarde"]
    verifier("S5", d["verifiee"] == "non" and d["verif_raison"] == SV.RAISONS["empreinte"] and len(w) == 1
             and w[0]["niveau"] == "warn" and SV.RAISONS["empreinte"] in w[0]["texte"] and len(ecrits) == 1,
             "un octet changé sur le PC : « non » (empreinte différente), une alerte « warn », une écriture", d)
    # fichier supprimé sur le PC
    PC["fichiers"].pop(nom)
    sv.verifier(manuel=True)
    verifier("S6", sv.status()["derniere"]["verif_raison"] == SV.RAISONS["introuvable"], "fichier disparu du PC : introuvable")
    # phrase changée depuis (archive illisible)
    with open(os.path.join(TMP, "pc-copie"), "rb") as f:
        PC["fichiers"][nom] = f.read()
    r_ = dict(node.state.get("sauvegarde"))
    node.state.set("sauvegarde", dict(r_, phrase="Autrephrase0123456789AB"))
    sv.verifier(manuel=True)
    verifier("S7", sv.status()["derniere"]["verif_raison"] == SV.RAISONS["illisible"],
             "l'archive ne se déchiffre pas avec la phrase : « non »", sv.status()["derniere"]["verif_raison"])
    node.state.set("sauvegarde", r_)

    def deposer(membres, tgz=None):
        """Archive arbitraire (chiffrée avec la vraie phrase) déposée sur le PC à la place de la dernière."""
        if tgz is None:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                for ti, data in membres:
                    tar.addfile(ti, io.BytesIO(data) if data is not None else None)
            tgz = buf.getvalue()
        enc = chiffre(tgz, PHRASE)
        PC["fichiers"][nom] = enc
        e = dict(node.state.get("sauvegarde_etat"))
        e["derniere"] = dict(e["derniere"], sha256=hashlib.sha256(enc).hexdigest(), taille_envoi=len(enc), verifiee=None)
        node.state.set("sauvegarde_etat", e)

    def ti(nom_, taille=0, type_=tarfile.REGTYPE, lien=""):
        t = tarfile.TarInfo(nom_)
        t.size, t.type, t.linkname = taille, type_, lien
        return t
    deposer([(ti("etc/ydz/ydz.conf", 3), b"a=1")])
    sv.verifier(manuel=True)
    verifier("S8", sv.status()["derniere"]["verif_raison"] == SV.RAISONS["incomplete"],
             "archive lisible mais sans le résumé de la sauvegarde : incomplète")
    cwd = os.getcwd()
    os.chdir(os.path.join(TMP, "travail"))
    piege = os.path.join(TMP, "evasion-1058")
    deposer([(ti("../../evasion-1058", 4), b"pwnd"), (ti(piege, 4), b"pwnd"), (ti("lien", type_=tarfile.SYMTYPE, lien="/etc/shadow"), None),
             (ti("dur", type_=tarfile.LNKTYPE, lien="/etc/passwd"), None), (ti("dev", type_=tarfile.CHRTYPE), None),
             (ti(XSS, 3), b"xss"), (ti(SV.RESUME_ARCHIVE, 2), b"{}")])
    sv.verifier(manuel=True)
    os.chdir(cwd)
    dd = sv.status()["derniere"]
    verifier("S9", dd["verifiee"] == "oui" and not os.path.exists(piege) and not os.path.exists(os.path.join(TMP, "lien"))
             and sorted(os.listdir(os.path.join(TMP, "travail"))) == [] and "img" not in json.dumps(sv.status())
             and "evasion" not in json.dumps(node.hub.activite.liste(50, "tout")),
             "archive hostile (« .. », chemin absolu, liens, périphérique, nom piégé) : listée, rien d'écrit, aucun nom repris",
             os.listdir(os.path.join(TMP, "travail")))
    import gzip
    import resource
    # A58-04 : en-tête PAX et nom long GNU de 50 Mio (des zéros, quelques Ko compressés) : refusés sans être chargés
    res_ = []
    for typ in (b"x", b"L"):
        t_ = ti("PaxHeaders/x" if typ == b"x" else "././@LongLink", 50 << 20, typ)
        deposer(None, gzip.compress(t_.tobuf(tarfile.GNU_FORMAT) + bytes(50 << 20), 9))
        avant_mem = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        sv.verifier(manuel=True)
        res_.append((sv.status()["derniere"]["verif_raison"] == SV.RAISONS["trop"],
                     (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - avant_mem) // 1024))
    verifier("A58-04", all(ok for ok, _ in res_) and all(m < 20 for _, m in res_),
             "en-tête PAX / nom long GNU de 50 Mio : « trop », sans charger l'en-tête (mémoire en plus, Mo : %s)" % [m for _, m in res_])
    # A58-04 : bombe de décompression (octets décompressés comptés après gzip)
    SV.CLAIR_PLANCHER, SV.CLAIR_FACTEUR = 1 << 20, 10
    t_ = ti("gros", 30 << 20)
    deposer(None, gzip.compress(t_.tobuf(tarfile.GNU_FORMAT) + bytes(30 << 20) + bytes(1024), 9))
    sv.verifier(manuel=True)
    SV.CLAIR_PLANCHER, SV.CLAIR_FACTEUR = 2**30, 200
    verifier("S11", sv.status()["derniere"]["verif_raison"] == SV.RAISONS["trop"], "bombe de décompression : arrêt au plafond d'octets décompressés")
    # A58-05 : beaucoup d'entrées (comme une vraie sauvegarde avec les données des apps) : pas de faux « trop »
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        for i in range(60000):
            gz.write(ti("var/lib/ydz/donnees/mc/region/f%06d" % i, 0).tobuf(tarfile.GNU_FORMAT))
        gz.write(ti(SV.RESUME_ARCHIVE, 2).tobuf(tarfile.GNU_FORMAT) + b"{}".ljust(512, b"\0") + bytes(1024))
    deposer(None, buf.getvalue())
    sv.verifier(manuel=True)
    verifier("A58-05", sv.status()["derniere"]["verifiee"] == "oui" and SV.DUREE_VERIF_MAX == 30 * 60 and not hasattr(SV, "MEMBRES_MAX"),
             "60 000 entrées : « oui » (plus de plafond d'entrées, durée de la liste bornée à 30 min, rien gardé en mémoire)")
    deposer(None, b"\x1f\x8b" + os.urandom(300))
    sv.verifier(manuel=True)
    verifier("S12", sv.status()["derniere"]["verif_raison"] == SV.RAISONS["illisible"], "archive abîmée : « illisible »")
    # durée bornée
    ALEA = os.urandom(40000)                                    # incompressible : beaucoup de lectures
    deposer([(ti("a", len(ALEA)), ALEA), (ti(SV.RESUME_ARCHIVE, 2), b"{}")])
    PC["lent"], SV.DUREE_VERIF_MAX = 0.2, 0.5
    t0 = time.monotonic()
    sv.verifier(manuel=True)
    duree = time.monotonic() - t0
    PC["lent"], SV.DUREE_VERIF_MAX = 0.0, 30 * 60
    verifier("S13", sv.status()["derniere"]["verif_raison"] == SV.RAISONS["trop"] and duree < 3,
             "durée bornée : arrêt (« trop ») en %.1f s" % duree)
    # annulation, jamais deux à la fois (fil à part, comme sur la tour)
    sv.reel = True
    PC["lent"] = 0.2
    avant = dict(node.state.get("sauvegarde_etat")["derniere"])
    sv.verifier(manuel=True)
    time.sleep(0.3)
    deux = erreur(sv.verifier, manuel=True)
    lancer = erreur(sv.lancer, manuel=True)
    en_cours = sv.status()["derniere"]["verifiee"]
    sv.annuler_verification()
    for _ in range(50):
        if not sv.verif_en_cours:
            break
        time.sleep(0.1)
    PC["lent"] = 0.0
    sv.reel = False
    journal = [x.get("texte") for x in node.hub.activite.liste(20, "auto")]
    verifier("S14", deux == (409, "verification_en_cours") and lancer == (409, "verification_en_cours")
             and en_cours == "en_cours" and not sv.verif_en_cours
             and node.state.get("sauvegarde_etat")["derniere"]["verifiee"] == "annulee"
             and "Vérification de la sauvegarde annulée" in journal and erreur(sv.annuler_verification) == (409, "rien_a_annuler"),
             "annulable ; jamais deux à la fois ; pas de sauvegarde pendant ; annulée : notée, une ligne au journal",
             (deux, lancer, en_cours))
    # A58-02 : après « Annuler », pas de relance automatique (la planification attend la prochaine sauvegarde ou un clic)
    n_get = len([c for c, _ in CMD if "smbclient" in c and c[0] == "prlimit"])
    sv._pc_depuis = s.t - 600
    for _ in range(30):
        avancer(s, 60)
        sv._verifier_en_attente(sv.reglages())
    verifier("A58-02", len([c for c, _ in CMD if "smbclient" in c and c[0] == "prlimit"]) == n_get
             and sv.status()["derniere"]["verifiee"] == "annulee",
             "30 minutes après « Annuler », PC allumé : aucune relecture relancée ; « Vérifier maintenant » reste possible")
    # PC éteint : manuel refusé ; automatique « impossible » puis reprise quand le PC répond depuis 2 min
    s, node, al, sv = demon_sv()
    PC["fichiers"].clear()
    sv.lancer(manuel=True)
    PC["allume"] = False
    verifier("S15", erreur(sv.verifier, manuel=True) == (409, "pc_eteint"), "« Vérifier maintenant », PC éteint : 409")
    sv.verifier(manuel=False)
    d = sv.status()["derniere"]
    verifier("S16", d["verifiee"] == "impossible" and d["verif_raison"] == SV.RAISONS["pc_eteint"],
             "automatique, PC rendormi : « impossible », sans alerte", d["verifiee"])
    PC["allume"] = True
    PC["injoignable"] = True
    avancer(s, 3 * 3600 + 60)
    sv.planifier()
    avancer(s, 180)
    sv.planifier()                                              # PC vu depuis 3 min : vérification relancée
    d = sv.status()["derniere"]
    verifier("S17", d["verifiee"] == "impossible" and d["verif_raison"] == SV.RAISONS["pc_injoignable"]
             and not [a for a in al if a["type"] == "sauvegarde" and a["niveau"] == "warn"],
             "PC qui ne répond plus pendant la relecture : « impossible » (pas « non »), sans alerte", d["verif_raison"])
    PC["injoignable"] = False
    avancer(s, 3600)
    sv.planifier()
    verifier("S18", sv.status()["derniere"]["verifiee"] == "impossible", "après « impossible » : pas de nouvel essai avant 3 h")
    avancer(s, 2 * 3600 + 60)
    sv.planifier()
    v18 = sv.status()["derniere"]["verifiee"]
    avancer(s, 9 * 3600)
    sv.planifier()
    verifier("S19", v18 == "impossible" and sv.status()["derniere"]["verifiee"] == "oui",
             "après deux « impossible » : l'essai suivant attend 12 h (pas 3 h), puis reprise automatique, « oui »")
    # ancienne sauvegarde (d'avant la 1.0.58), rien à vérifier
    e = dict(node.state.get("sauvegarde_etat"))
    e["derniere"] = {k: v_ for k, v_ in e["derniere"].items() if k not in ("sha256", "taille_envoi", "verifiee")}
    node.state.set("sauvegarde_etat", e)
    verifier("S20", erreur(sv.verifier) == (409, "ancienne") and sv.status()["derniere"]["verifiable"] is False,
             "sauvegarde d'avant la vérification : refusée proprement")
    e["derniere"] = dict(e["derniere"], sha256="0" * 64)
    node.state.set("sauvegarde_etat", e)
    verifier("A58-01b", erreur(sv.verifier) == (409, "ancienne") and sv.status()["derniere"]["verifiable"] is False,
             "empreinte connue mais taille envoyée inconnue : pas de relecture (rien ne la bornerait)")
    e["derniere"]["fichier"] = '../../etc/passwd" "x'
    node.state.set("sauvegarde_etat", e)
    verifier("S21", erreur(sv.verifier) == (409, "rien_a_verifier"), "nom de fichier abîmé dans l'état : jamais dans une commande")

    # A58-01 : le PC renvoie bien plus que la taille envoyée : copie bornée par le noyau (faux PC), raison fixe
    s, node, al, sv = demon_sv()
    PC["fichiers"].clear()
    sv.lancer(manuel=True)
    PC["rallonge"] = bytes(5 << 20)
    sv.verifier(manuel=True)
    PC.pop("rallonge")
    d = sv.status()["derniere"]
    verifier("A58-01", d["verifiee"] == "non" and d["verif_raison"] == SV.RAISONS["taille"] and os.listdir(SV.DOSSIER_TMP) == [],
             "PC qui renvoie 5 Mio de trop : copie arrêtée à la taille envoyée + 4 Kio, effacée, « le fichier n'a pas la bonne taille »", d["verif_raison"])
    # A58-01 (vrai processus) : faux smbclient local qui écrit 300 Mio, vrai prlimit, vrai System.processus
    from ydz.sysapi import System
    if shutil.which("prlimit"):
        bin_ = os.path.join(TMP, "bin")
        os.makedirs(bin_, exist_ok=True)
        with open(os.path.join(bin_, "smbclient"), "w") as f:
            f.write('#!/bin/sh\nfor a in "$@"; do c="$a"; done\nf=$(printf "%s" "$c" | sed \'s/.*" "\\(.*\\)"$/\\1/\')\n'
                    'dd if=/dev/zero of="$f" bs=1M count=300 2>/dev/null\necho "getting file"\n')
        os.chmod(os.path.join(bin_, "smbclient"), 0o755)
        chemin = os.environ["PATH"]
        os.environ["PATH"] = bin_ + ":" + chemin
        s.processus = lambda argv, env=None, erreurs=False: System.processus(s, argv, env=env, erreurs=erreurs)
        pic, fini = [0], threading.Event()
        local = os.path.join(SV.DOSSIER_TMP, SV.FICHIER_VERIF)

        def guet():
            while not fini.is_set():
                try:
                    pic[0] = max(pic[0], os.path.getsize(local))
                except OSError:
                    pass
                time.sleep(0.002)
        threading.Thread(target=guet, daemon=True).start()
        sv.verifier(manuel=True)
        fini.set()
        os.environ["PATH"] = chemin
        s.processus = processus_sv
        attendu = node.state.get("sauvegarde_etat")["derniere"]["taille_envoi"] + SV.MARGE_RELECTURE
        verifier("A58-01c", pic[0] <= attendu and sv.status()["derniere"]["verif_raison"] == SV.RAISONS["taille"]
                 and os.listdir(SV.DOSSIER_TMP) == [],
                 "vrai processus (faux smbclient qui écrit 300 Mio) : le fichier ne dépasse jamais %d octets (pic : %d)" % (attendu, pic[0]))
    else:
        verifier("A58-01c", False, "prlimit absent de la machine d'essai")
    # A58-06 : PC allumé qui refuse la relecture pendant 30 jours : essais espacés, écritures rares, alerte au bout de 3 jours
    s, node, al, sv = demon_sv()
    PC["fichiers"].clear()
    sv.lancer(manuel=True)
    e = dict(node.state.get("sauvegarde_etat"))
    e["derniere"] = dict(e["derniere"], verifiee=None)
    node.state.set("sauvegarde_etat", e)
    essais = []
    s.processus = lambda argv, env=None, erreurs=False: (essais.append(s.t), Proc(
        b"do_connect: Connection to 192.168.1.23 failed (Error NT_STATUS_CONNECTION_REFUSED)\n", 1))[1]
    sv.lancer = lambda manuel=True: None
    sv.surveiller_retard = lambda: None
    ecrits = compter_ecritures(s, node)
    del al[:]
    for _ in range(30 * 24 * 60):
        avancer(s, 60)
        sv.planifier()
    av = [a for a in al if "vérifiée depuis" in a["texte"]]
    verifier("A58-06", 1 <= len(av) <= 5 and av[0]["niveau"] == "warn" and "3 jours" in av[0]["texte"] and len(essais) <= 65
             and len(ecrits) <= len(av) + 2,
             "30 jours de relecture refusée : %d essais (3 h puis 12 h), %d alertes (à 3 jours puis chaque semaine), %d écritures"
             % (len(essais), len(av), len(ecrits)))
    s.processus = processus_sv
    # A58-09 : smbclient sans --client-protection : demandé une fois (--help), jamais déduit d'une session ; une alerte
    s, node, al, sv = demon_sv()
    PC["fichiers"].clear()
    PC["aide"] = "  -m, --max-protocol=LEVEL\n"
    PC["fichiers"]["Unknown nrecognized client-protection.txt"] = b"x"
    del CMD[:]
    sv.lancer(manuel=True)
    sv.verifier(manuel=True)
    smb = [c for c, _ in CMD if "smbclient" in c]
    alertes_smb = [a for a in al if "chiffrer la connexion SMB" in a["texte"]]
    PC["aide"] = "  --client-protection=sign|encrypt|off\n"
    PC["fichiers"].pop("Unknown nrecognized client-protection.txt")
    s, node, al2, sv2 = demon_sv()
    PC["fichiers"].clear()
    del CMD[:]
    sv2.lancer(manuel=True)
    sv2.verifier(manuel=True)
    smb2 = [c for c, _ in CMD if "smbclient" in c and "--help" not in c]
    verifier("A58-09", sum(1 for c in smb if "--help" in c) == 1 and not any("--client-protection=encrypt" in c for c in smb)
             and len(alertes_smb) == 1 and alertes_smb[0]["niveau"] == "warn"
             and all("--client-protection=encrypt" in c for c in smb2) and sum(1 for c, _ in CMD if "--help" in c) == 1
             and sv2.status()["derniere"]["verifiee"] == "oui",
             "chiffrement SMB : décidé une fois par « smbclient --help » (envoi comme vérification), un nom de fichier du partage n'y change rien ; sans lui : une alerte")
    # A58-10 : restes d'une vérification interrompue, dossier en 0755 : ménage au démarrage, 0700
    os.makedirs(SV.DOSSIER_TMP, exist_ok=True)
    os.chmod(SV.DOSSIER_TMP, 0o755)
    for f in ("verif.tar.gz.enc", "verif.x", "smb-auth-verif", "smb-auth", "autre.txt"):
        open(os.path.join(SV.DOSSIER_TMP, f), "w").write("reste")
    s, node, al, sv = demon_sv()
    import stat
    verifier("A58-10", sorted(os.listdir(SV.DOSSIER_TMP)) == ["autre.txt"] and stat.S_IMODE(os.stat(SV.DOSSIER_TMP).st_mode) == 0o700,
             "démarrage du démon : copie relue et identifiants SMB d'avant effacés, dossier de travail en 0700",
             (os.listdir(SV.DOSSIER_TMP), oct(stat.S_IMODE(os.stat(SV.DOSSIER_TMP).st_mode))))
    os.remove(os.path.join(SV.DOSSIER_TMP, "autre.txt"))

    # ---------------------------------------------------------------- contre-vérification (A58-20 à A58-24)
    import zlib

    def lister_gz(gz):
        L = SV.Lecteur(io.BytesIO(gz), len(gz) + 64, min(SV.CLAIR_MAX, SV.CLAIR_FACTEUR * len(gz) + SV.CLAIR_PLANCHER),
                       time.monotonic() + 30, threading.Event())
        try:
            return ("ok",) + SV.lister_tar(L)
        except (SV.Annulee, SV._Trop):
            return ("trop",)
        except (SV.Illisible, EOFError, OSError, zlib.error, ValueError):
            return ("illisible",)
    FIN = ti(SV.RESUME_ARCHIVE, 2).tobuf(tarfile.GNU_FORMAT) + b"{}".ljust(512, b"\0") + bytes(1024)

    def rec(cle_val):                                      # enregistrement PAX bien formé
        n = len(cle_val) + 2
        while len(b"%d %s\n" % (n, cle_val)) != n:
            n += 1
        return b"%d %s\n" % (n, cle_val)

    def entete_x(corps):
        t_ = ti("PaxHeaders/gros", len(corps), b"x")
        return t_.tobuf(tarfile.GNU_FORMAT) + corps.ljust(-(-len(corps) // 512) * 512, b"\0")
    # A58-20 : vraie archive PAX (tarfile) d'un fichier de 8 Gio : taille dans « size= », 0 dans l'en-tête ustar
    gros = tarfile.TarInfo("var/lib/ydz/donnees/monde.img")
    gros.size = 8 * 2**30
    h8 = gros.tobuf(format=tarfile.PAX_FORMAT)

    class Virtuel:
        """Lecteur sans gzip : en-têtes réels, puis 8 Gio de contenu « sautés » sans exister (aucun octet écrit)."""
        def __init__(self, debut, contenu, fin):
            self.parts, self.clair_max = [io.BytesIO(debut), contenu, io.BytesIO(fin)], SV.CLAIR_MAX
            self.reste = contenu

        def lire(self, n):
            out = b""
            while n > len(out) and self.parts:
                p_ = self.parts[0]
                if isinstance(p_, int):
                    k = min(p_, n - len(out))
                    out += bytes(k)
                    self.parts[0] -= k
                    if not self.parts[0]:
                        self.parts.pop(0)
                    continue
                b_ = p_.read(n - len(out))
                if not b_:
                    self.parts.pop(0)
                out += b_
            return out

        def sauter(self, n):
            while n > 0:
                if self.parts and isinstance(self.parts[0], int):
                    k = min(n, self.parts[0])
                    self.parts[0] -= k
                    n -= k
                    if not self.parts[0]:
                        self.parts.pop(0)
                    continue
                b_ = self.lire(min(n, 1 << 20))
                if not b_:
                    raise EOFError()
                n -= len(b_)

        def vider(self):
            pass
    r8 = SV.lister_tar(Virtuel(h8, 8 * 2**30, FIN))
    corps_reel = rec(b"size=3000000")
    reel = lister_gz(gzip.compress(entete_x(corps_reel) + ti("gros.bin", 0).tobuf(tarfile.GNU_FORMAT)
                                   + b"contenu, pas un en-tete".ljust(3000000, b".") + bytes(-3000000 % 512) + FIN))
    verifier("A58-20", h8[156:157] == b"x" and b"size=8589934592" in h8 and r8 == (2, True) and reel == ("ok", 2, True),
             "fichier de 8 Gio et plus (taille dans l'enregistrement PAX « size= », 0 dans l'en-tête) : contenu sauté selon "
             "« size= », le résumé est trouvé ; vrai gzip avec « size=3000000 » : « oui »", (r8, reel))
    # A58-21 : forme des enregistrements PAX
    mauvais = [b"12 size=5\n", b"8 size=5 ", b"07 a=b\n", b"x size=5\n", b"6 =ab\n", b"9 sizeab\n",
               rec(b"size=-1"), rec(b"size=0x10"), rec(b"size= 5"), rec(b"size=" + b"9" * 21)]
    res21 = [lister_gz(gzip.compress(entete_x(m) + ti("f", 0).tobuf(tarfile.GNU_FORMAT) + FIN)) for m in mauvais]
    bon = lister_gz(gzip.compress(entete_x(rec(b"path=" + "é".encode() * 200) + rec(b"mtime=1.5")) + ti("f", 0).tobuf(tarfile.GNU_FORMAT) + FIN))
    tg = ti("PaxHeaders/global", 0, b"g")
    corps_g = rec(b"path=autre/nom")
    tg.size = len(corps_g)
    glob_ = lister_gz(gzip.compress(tg.tobuf(tarfile.GNU_FORMAT) + corps_g.ljust(512, b"\0") + FIN))
    verifier("A58-21", all(r == ("illisible",) for r in res21) and bon == ("ok", 2, True) and glob_ == ("ok", 1, False),
             "enregistrements PAX : longueur incohérente, sans « = », sans saut de ligne, taille non décimale → « illisible » ; "
             "enregistrements bien formés : « oui » ; un « path » global (« g ») renomme les entrées suivantes, comme pour tarfile",
             (res21, glob_))
    # A58-22 : pas de fichier core après SIGXFSZ
    relecture = [c for c, _ in CMD if c and c[0] == "prlimit"]
    s_ = open(os.path.join(BASE, "lib", "ydz", "sauvegarde.py"), encoding="utf-8").read()
    verifier("A58-22", '"--core=0", "--"' in s_ and all(c[1].startswith("--fsize=") and c[2] == "--core=0" and c[3] == "--" for c in relecture),
             "relecture : prlimit --fsize=N --core=0 -- smbclient … (aucun fichier core avec la mémoire de smbclient)")
    # A58-23 : « smbclient --help » qui échoue une fois : rien de retenu, on chiffre quand même, on redemande
    s, node, al, sv = demon_sv()
    aides = [Res(1, "", ""), Res(0, "", ""), Res(0, "  --client-protection=sign|encrypt|off\n", "")]
    vrai_run_sv = s.run
    s.run = lambda argv, *a, **k: aides.pop(0) if argv == ["smbclient", "--help"] else vrai_run_sv(argv, *a, **k)
    a1, m1 = sv.smb_chiffre(), sv._smb_chiffre
    argv1 = sv._argv_smb(sv.reglages(), "/x", "ls")
    a3 = sv.smb_chiffre()
    verifier("A58-23", a1 is True and m1 is None and "--client-protection=encrypt" in argv1 and a3 is True
             and sv._smb_chiffre is True and aides == [] and not [x for x in al if "chiffrer" in x["texte"]],
             "« smbclient --help » en échec ou muet : rien de retenu, l'envoi part chiffré, la question est reposée ; "
             "réponse valable : retenue")
    # A58-24 : fin du flux : CRC gzip faux, données après le gzip
    tgz = gzip.compress(ti("a", 3).tobuf(tarfile.GNU_FORMAT) + b"abc".ljust(512, b"\0") + FIN + bytes(8192))
    crc = bytearray(tgz)
    crc[-6] ^= 0xFF                                         # CRC32 du membre gzip
    verifier("A58-24", lister_gz(tgz) == ("ok", 2, True) and lister_gz(bytes(crc)) == ("illisible",)
             and lister_gz(tgz + b"rembourrage") == ("illisible",) and lister_gz(tgz + gzip.compress(b"x")) == ("illisible",),
             "après le bloc de fin : flux lu jusqu'au bout, CRC gzip vérifié (faux → « illisible »), rien après le gzip")

    # ================================================================================ 4. accès par niveau, visiteurs

    def port_libre():
        so = socket.socket()
        so.bind(("127.0.0.1", 0))
        p = so.getsockname()[1]
        so.close()
        return p

    PORT = port_libre()
    B = "http://127.0.0.1:%d" % PORT
    s4 = SimSystem("forge", BASE)
    node4 = Node(s4, config.Config(*config.parse_conf(CONF)), BASE)
    node4.local.open = False
    v4 = node4.hub.voisins
    v4.chercher_nom = lambda ip: ""
    v4.integrer({"aa:00:00:00:00:01": "192.168.1.11"})
    v4.integrer({"aa:00:00:00:00:01": "192.168.1.11", "bb:00:00:00:00:09": "192.168.1.66"})
    srv = serve(node4, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    ECRAN = {"X-YDZ-Local": s4.files[authmod.LocalToken.KIOSK_FILE].strip()}

    def http(methode, chemin, corps=None, entetes=None):
        donnees = json.dumps(corps).encode() if corps is not None else None
        req = urllib.request.Request(B + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
        if donnees is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=20) as rep:
                return rep.status, json.loads(rep.read() or b"{}")
        except urllib.error.HTTPError as e_:
            try:
                return e_.code, json.loads(e_.read() or b"{}")
            except ValueError:
                return e_.code, {}

    try:
        MAC = "/api/appareils/bb:00:00:00:00:09"
        c0, r0 = http("POST", MAC, {"connu": True}, ECRAN)
        http("POST", MAC, {"connu": False}, ECRAN)
        verifier("H1", c0 == 200 and r0["appareil"]["connu"] is True, "sans code PIN choisi : l'écran peut reconnaître (premier démarrage)")
        http("POST", "/api/auth/pin", {"pin": "482915"}, ECRAN)
        anon = [http("GET", "/api/appareils")[0], http("POST", MAC, {"connu": True})[0],
                http("POST", "/api/appareils/reconnaitre-tout", {})[0], http("POST", "/api/sauvegarde/verifier", {})[0],
                http("GET", "/api/acces")[0]]
        verifier("H2", all(c == 401 for c in anon), "anonyme : lecture et actions refusées", anon)
        ecran = [http("POST", MAC, {"connu": True}, ECRAN), http("POST", MAC, {"prevenir": True}, ECRAN),
                 http("POST", "/api/appareils/reconnaitre-tout", {}, ECRAN),
                 http("POST", "/api/appareils/reglages", {"alerte_inconnus": "jamais"}, ECRAN),
                 http("POST", "/api/sauvegarde/verifier", {}, ECRAN), http("POST", "/api/sauvegarde/verifier", {"annuler": True}, ECRAN)]
        nom_ok = http("POST", MAC, {"nom": "Téléphone d'un invité"}, ECRAN)
        lu = http("GET", "/api/appareils", entetes=ECRAN)
        verifier("H3", all(c == 401 and r.get("code") == "pin_requis" for c, r in ecran) and nom_ok[0] == 200
                 and not v4.connus["bb:00:00:00:00:09"]["connu"] and lu[0] == 200
                 and lu[1]["suivi"]["alerte_inconnus"] == "chaque_jour"
                 and [a["connu"] for a in lu[1]["appareils"] if a["mac"] == "bb:00:00:00:00:09"] == [False],
                 "écran, code PIN choisi : reconnaître, suivre, tout reconnaître, régler l'alerte, vérifier demandent le "
                 "code (renommer reste libre)", [c for c, _ in ecran])
        c, r = http("POST", "/api/auth/connexion", {"pin": "482915"}, ECRAN)
        PIN = dict(ECRAN, **{"X-YDZ-Jeton": r.get("jeton", "")})
        ok = [http("POST", MAC, {"connu": True}, PIN), http("POST", MAC, {"prevenir": True}, PIN),
              http("POST", "/api/appareils/reglages", {"alerte_inconnus": "une_fois"}, PIN),
              http("POST", "/api/appareils/reconnaitre-tout", {}, PIN)]
        mauvais = [http("POST", MAC, {"connu": "oui"}, PIN)[0], http("POST", MAC, {"prevenir": 1}, PIN)[0],
                   http("POST", "/api/appareils/reglages", {"alerte_inconnus": "<b>"}, PIN)[0],
                   http("POST", "/api/appareils/zz:00:00:00:00:09", {"connu": True}, PIN)[0],
                   http("POST", "/api/sauvegarde/verifier", {}, PIN)[0]]
        verifier("H4", all(c == 200 for c, _ in ok) and ok[1][1]["appareil"]["prevenir"] is True
                 and v4.reglages_suivi()["alerte_inconnus"] == "une_fois" and mauvais[:3] == [400, 400, 400]
                 and mauvais[3] == 404 and mauvais[4] == 409,
                 "avec le code : tout passe ; valeurs invalides 400, adresse farfelue 404, rien à vérifier 409",
                 ([c for c, _ in ok], mauvais))
        oubli_connu = http("POST", MAC, {"oublier": True}, ECRAN)
        v4.connus["cc:00:00:00:00:01"] = {"ip": "192.168.1.70", "nom_perso": "", "nom_auto": "", "connu": False, "prevenir": False}
        oubli_inconnu = http("POST", "/api/appareils/cc:00:00:00:00:01", {"oublier": True}, ECRAN)
        verifier("A58-03", oubli_connu[0] == 401 and oubli_connu[1].get("code") == "pin_requis" and "bb:00:00:00:00:09" in v4.connus
                 and v4.connus["bb:00:00:00:00:09"]["prevenir"] is True and oubli_inconnu[0] == 200 and "cc:00:00:00:00:01" not in v4.connus,
                 "« oublier » un appareil reconnu ou suivi demande le code (comme connu/prevenir) ; un inconnu s'oublie au niveau « action »",
                 (oubli_connu[0], oubli_inconnu[0]))
        e4 = http("GET", "/api/etat", entetes=ECRAN)[1]
        rm = e4.get("reseau_maison", {})
        verifier("H5", rm.get("inconnus_presents") == 0 and rm.get("alerte_inconnus") == "une_fois" and "cle" in e4.get("acces", {})
                 and "verifiee" in (e4.get("sauvegarde", {}).get("derniere") or {"verifiee": None}),
                 "/api/etat : inconnus présents, réglage, clé, vérification", sorted(rm)[:6])
        pub = json.dumps(visiteur.etat_public(node4.hub), ensure_ascii=False)
        verifier("H6", not any(x in pub for x in ("bb:00", "192.168.1.66", "inconnu", "cle", "verifiee", "expire", "Téléphone")),
                 "espace visiteurs : rien des appareils, de la clé ni de la sauvegarde")
    finally:
        srv.shutdown()
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

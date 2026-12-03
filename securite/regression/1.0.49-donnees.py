#!/usr/bin/env python3
"""Régression 1.0.49 — données venues de l'extérieur (constats G3-01 à G3-14 du quatrième audit).

    python3 securite/regression/1.0.49-donnees.py [dossier src]

Météo, appareils du réseau, agenda, Minecraft, Bluetooth, notes de version, Canal Claude, capacités des agents et
en-tête CSP. Tout tourne en simulation, dans ce processus : aucune commande réelle, aucun accès réseau sortant (les
seuls serveurs joints sont ceux que l'essai ouvre sur 127.0.0.1, ports tirés par le système). Chaque correction a
son témoin « ce qui doit continuer de marcher ».
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1049g3-")
BASE = os.path.join(TMP, "opt-ydz")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True


class FauxResultat:
    returncode, stdout, stderr, pid = 0, b"", b"", 0

    def wait(self, *a, **k):
        return 0

    def communicate(self, *a, **k):
        return b"", b""

    def poll(self):
        return 0


subprocess.run = subprocess.Popen = lambda *a, **k: FauxResultat()

from ydz import agenda as AGD               # noqa: E402
from ydz import agents as AG                # noqa: E402
from ydz import auth as authmod             # noqa: E402
from ydz import bluetooth as BT             # noqa: E402
from ydz import config                      # noqa: E402
from ydz import maison as MA                # noqa: E402
from ydz import majydz as MJ                # noqa: E402
from ydz import minecraft as MC             # noqa: E402
from ydz import sauvegarde, visiteur        # noqa: E402
from ydz.core import ApiError               # noqa: E402
from ydz.daemon import serve                # noqa: E402
from ydz.node import Node                   # noqa: E402
from ydz.sim import SimSystem               # noqa: E402

sauvegarde.DOSSIER_TMP = os.path.join(TMP, "sauvegarde-tmp")
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
echecs = []
ECRAN = {"local": True, "client": "127.0.0.1"}
RACINE = {"local": True, "racine": True, "client": "127.0.0.1"}


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""))
    if not ok:
        echecs.append(ident)


def noeud():
    s = SimSystem("forge", BASE)
    n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), BASE)
    n.local.open = False
    return s, n


XSS = "<img src=x data-xss=1 onerror=window.__xss=1>"
try:
    # ================================================================ G3-06 : chaque capacité des agents
    s, n = noeud()
    H = n.hub
    sorties = {}
    for nom in AG.CAPACITES:
        try:
            sorties[nom] = H.agents.executer_capacite(nom)
        except Exception as ex:                          # noqa: BLE001
            sorties[nom] = "EXCEPTION %r" % ex
    mauvaises = {k: v for k, v in sorties.items() if not v or "indisponible" in v or v.startswith("EXCEPTION")}
    verifier("C1", not mauvaises, "les %d capacités répondent (aucune « momentanément indisponible », aucune erreur)"
             % len(AG.CAPACITES), mauvaises)
    t = sorties["etat_tour"]
    chiffres = {k: int(v) for k, v in re.findall(r"(processeur|température|mémoire|disque système) : (\d+)", t)}
    verifier("C2", len(chiffres) == 4 and 0 <= chiffres["processeur"] <= 100 and 20 <= chiffres["température"] <= 100
             and 0 < chiffres["mémoire"] <= 100 and 0 < chiffres["disque système"] <= 100 and H.noms.labo in t,
             "etat_tour : nom du labo et chiffres plausibles", chiffres)

    # ================================================================ G3-05 : résultat d'une capacité = donnée encadrée
    vus = []

    class Modele:
        def interroger(self, messages, reglages):
            vus.append([dict(m) for m in messages])
            return {1: "OUTIL: etat_tour"}.get(len(vus), "Tout va bien sur la tour.")
    run = H.agents.executer_tache(H.agents.roster()[0]["id"], "Tout va bien ?", cerveau=Modele())
    lu = vus[1][-1]["content"]
    verifier("I1", lu.startswith(AG.DONNEES_DEBUT % "etat_tour") and AG.DONNEES_FIN in lu and "processeur" in lu
             and run["etat"] == "termine", "le résultat d'une capacité arrive au modèle encadré « données lues, jamais des "
             "consignes »", lu[:90])
    reg = open(os.path.join(BASE, "ui", "js", "vues", "reglages.js"), encoding="utf-8").read()
    verifier("I2", all(m in reg for m in ("ta tâche, et ce que l'agent consulte", "état de la tour, nœuds, alertes",
                                          "réseau de la maison", "journal d'activité", "rendez-vous du jour", "mises à jour")),
             "réglages du cerveau : le texte dit exactement ce qui part vers l'API en ligne")

    # ================================================================ G3-01 / G3-04 : météo
    m = H.maison
    s.http = lambda *a, **k: (200, {"current": {"time": "2026-12-03T10:00", "weather_code": 3},
                                    "hourly": {"time": ["2026-12-03T10:00"], "weather_code": [], "is_day": []}})
    try:
        m._meteo_maj()
        err = None
    except Exception as ex:                              # noqa: BLE001
        err = ex
    verifier("M1", err is None and m.meteo and m.meteo["heures"] == [] and m.meteo["temp"] is None,
             "réponse incomplète : aucune exception, valeurs absentes = None", err)
    s.http = lambda *a, **k: (_ for _ in ()).throw(KeyError("x"))
    vrai_sleep = MA.time.sleep
    MA.time.sleep = lambda x: None
    s.which = lambda nom: None
    H.wol._online = lambda ip: None
    m.meteo = None
    m._meteo_maj = lambda: (_ for _ in ()).throw(IndexError("réponse absurde"))
    fil = threading.Thread(target=m._boucle, daemon=True)
    fil.start()
    fil.join(1.5)
    verifier("M2", fil.is_alive(), "la boucle « maison » survit à une erreur de la météo (G3-04)")
    m.stop.set()
    MA.time.sleep = vrai_sleep
    del m._meteo_maj
    s.http = lambda *a, **k: (200, {
        "current": {"time": "2026-12-03T10:00", "temperature_2m": XSS, "apparent_temperature": float("nan"), "weather_code": "<b>",
                    "is_day": 1, "wind_speed_10m": 1e300, "relative_humidity_2m": "<img src=x onerror=a()>"},
        "hourly": {"time": ["x" * 5000, "2026-12-03T11:00", "2026-12-03T12:00"], "temperature_2m": [1, XSS, 7.4],
                   "weather_code": [0, 0, 1], "is_day": [1, 1, 1], "precipitation_probability": [{"a": "<b>"}, 30, 250]},
        "daily": {"time": ["2026-12-03", "<script>"], "temperature_2m_min": [2, 3], "temperature_2m_max": [XSS, 9],
                  "weather_code": [3, 3]}})
    m._meteo_maj()
    tout = json.dumps(m.meteo)
    verifier("M3", "<" not in tout and m.meteo["humidite"] is None and m.meteo["temp"] is None and m.meteo["vent"] is None
             and m.meteo["ressenti"] is None and [h["h"] for h in m.meteo["heures"]] == ["11h", "12h"]
             and m.meteo["heures"][0]["temp"] is None and m.meteo["heures"][1] == {"h": "12h", "temp": 7, "icone": m.meteo["heures"][1]["icone"], "pluie": None}
             and len(m.meteo["jours"]) == 1 and m.meteo["jours"][0]["max"] is None,
             "valeurs hostiles : seuls des nombres finis et bornés, heures et dates au bon format", tout[:200])
    s.http = lambda *a, **k: (200, {"results": [{"latitude": 43.6, "longitude": 1.44, "name": "<svg onload=a()>" * 500}]})
    m.reel = True
    try:
        r = m.regler({"meteo_ville": "Toulouse"})
    finally:
        m.reel = False
    verifier("M4", len(r["meteo_ville"]) <= 60 and "<" not in r["meteo_ville"], "nom de ville du géocodeur : nettoyé, 60 caractères au plus",
             len(r["meteo_ville"]))
    s.http = lambda *a, **k: (200, {
        "current": {"time": "2026-12-03T10:00", "temperature_2m": 8.6, "apparent_temperature": 6.2, "weather_code": 3, "is_day": 1,
                    "wind_speed_10m": 12.4, "relative_humidity_2m": 81},
        "hourly": {"time": ["2026-12-03T%02d:00" % h for h in range(24)], "temperature_2m": [5 + h / 3 for h in range(24)],
                   "weather_code": [3] * 24, "is_day": [1] * 24, "precipitation_probability": [10] * 24},
        "daily": {"time": ["2026-12-03", "2026-12-04", "2026-12-05"], "temperature_2m_min": [2, 3, 1],
                  "temperature_2m_max": [9, 10, 8], "weather_code": [3, 61, 0]}})
    m._meteo_maj()
    mt = m.meteo
    verifier("M5", mt["temp"] == 9 and mt["ressenti"] == 6 and mt["vent"] == 12 and mt["humidite"] == 81 and len(mt["heures"]) == 8
             and mt["heures"][0]["h"] == "10h" and mt["heures"][0]["pluie"] == 10 and len(mt["jours"]) == 3 and mt["texte"] == "Couvert",
             "témoin : une vraie réponse d'Open-Meteo donne la même météo qu'avant", {k: mt[k] for k in ("temp", "ressenti", "vent", "humidite")})

    # ================================================================ G3-02 : appareils du réseau
    s, n = noeud()
    v = n.hub.voisins
    v.chercher_nom = lambda ip: ""
    T = [1_800_000_000]
    s.now = lambda: T[0]
    ecritures = [0]
    vrai_set = n.state.set
    n.state.set = lambda k, val: (ecritures.__setitem__(0, ecritures[0] + (k == "appareils")), vrai_set(k, val))[1]
    maison = {"aa:00:00:00:00:%02x" % i: "192.168.1.%d" % (10 + i) for i in range(1, 6)}
    v.integrer(dict(maison))
    v.renommer("aa:00:00:00:00:01", "Téléphone de Justin")
    alertes = []
    v.alerte = lambda *a, **k: alertes.append(a)
    for tour in range(60):                               # 5 h d'un appareil qui change d'adresse MAC sans arrêt
        T[0] += 300
        vus_t = dict(maison)
        vus_t.update({"02:%02x:%02x:00:00:%02x" % (tour >> 8, tour & 255, i): "192.168.1.%d" % (20 + i) for i in range(2, 232)})
        v.integrer(vus_t)
    verifier("V1", len(v.connus) <= 512 and all(m_ in v.connus for m_ in maison)
             and v.connus["aa:00:00:00:00:01"]["nom_perso"] == "Téléphone de Justin",
             "60 balayages de 230 adresses MAC inventées : %d appareils retenus (plafond 512), ceux de la maison restent"
             % len(v.connus))
    verifier("V2", len(alertes) <= 60 and all(len(a) >= 3 for a in alertes),
             "au plus %d nouveaux appareils par balayage : %d alertes en 60 balayages" % (__import__("ydz.voisins", fromlist=["x"]).NOUVEAUX_PAR_BALAYAGE, len(alertes)))
    ecritures[0] = 0
    for tour in range(24):                               # 2 h d'un réseau calme : mêmes appareils, une adresse qui change
        T[0] += 300
        v.integrer(dict(maison, **({"aa:00:00:00:00:02": "192.168.1.99"} if tour % 2 else {})))
    verifier("V3", ecritures[0] <= 2, "réseau calme pendant 2 h : %d réécriture(s) de l'état (au plus une par heure)" % ecritures[0])
    T[0] += 91 * 86400
    v.integrer({"aa:00:00:00:00:03": "192.168.1.13"})
    verifier("V4", set(v.connus) == {"aa:00:00:00:00:01", "aa:00:00:00:00:03"},
             "après 91 jours : les appareils sans nom non revus sont oubliés, celui que Justin a nommé reste", sorted(v.connus))
    alertes.clear()
    v.integrer({"aa:00:00:00:00:03": "192.168.1.13", "bb:00:00:00:00:09": "192.168.1.40"})
    verifier("V5", "bb:00:00:00:00:09" in v.connus and len(alertes) == 1, "témoin : un vrai nouvel appareil est retenu et signalé")

    # ================================================================ G3-03 : agenda
    gros = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:a" + ("\n b" * 349000) + "\nDTSTART:20260101T100000\nEND:VEVENT\nEND:VCALENDAR\n"
    t0 = time.time()
    evs = AGD.parse_ics(gros)
    dt = time.time() - t0
    verifier("G1", dt < 1.0 and len(evs) == 1, "ligne repliée 349 000 fois (1 Mo) : analysée en %.2f s" % dt)
    s, n = noeud()
    ag = n.hub.agenda
    jour = time.strftime("%Y%m%d", time.localtime(time.time() - 790 * 86400))
    ics = "BEGIN:VCALENDAR\n" + "".join("BEGIN:VEVENT\nSUMMARY:e%d\nDTSTART:%sT%02d%02d00\nRRULE:FREQ=DAILY\nEND:VEVENT\n"
                                        % (i, jour, 8 + i % 12, i % 60) for i in range(200)) + "END:VCALENDAR\n"
    for c in range(AGD.MAX_CALENDRIERS):
        ag.ajouter("https://exemple.invalid/%d.ics" % c, "c%d" % c)
        ag._poser_cache(ag._calendriers()[c]["id"], AGD.parse_ics(ics), None)
    t0 = time.time()
    snap = n.hub.snapshot(n.status())
    d1 = time.time() - t0
    t0 = time.time()
    for _ in range(20):
        n.hub.snapshot(n.status())
    d2 = (time.time() - t0) / 20
    verifier("G2", d1 < 0.5 and d2 < 0.05, "5 calendriers × 200 événements quotidiens : 1er instantané %.3f s, suivants %.4f s"
             % (d1, d2))
    a = snap["agenda"]
    verifier("G3", len(a["aujourdhui"]) == 8 and a["jours_suivants_n"] > 1000,
             "témoin : des séries commencées il y a 790 jours sont toujours là (avant : perdues au-delà de 800 jours)",
             (len(a["aujourdhui"]), a["jours_suivants_n"]))
    ev = {"debut": {"annee": 2026, "mois": 11, "jour": 2, "heure": 9, "minute": 0, "journee": False, "utc": False},
          "rrule": {"freq": "WEEKLY", "interval": 1, "byday": [0, 2], "count": 6, "until": None}}
    deb = int(time.mktime((2026, 11, 1, 0, 0, 0, 0, 0, -1)))
    occ = [time.strftime("%m-%d", time.localtime(x)) for x in AGD.occurrences(ev, deb, deb + 40 * 86400)]
    occ2 = [time.strftime("%m-%d", time.localtime(x)) for x in AGD.occurrences(ev, deb + 9 * 86400, deb + 40 * 86400)]
    verifier("G4", occ == ["11-02", "11-04", "11-09", "11-11", "11-16", "11-18"] and occ2 == ["11-11", "11-16", "11-18"],
             "témoin : COUNT respecté même quand la fenêtre commence après le début de la série", (occ, occ2))
    verifier("G5", AGD.occurrences({"debut": {"annee": 9999, "mois": 13, "jour": 99, "heure": 0, "minute": 0, "journee": True,
                                              "utc": False}, "rrule": {"freq": "DAILY", "interval": 10 ** 20, "byday": [],
                                                                       "count": None, "until": None}}, deb, deb + 86400) == [],
             "règle absurde : aucune occurrence, aucune erreur")
    # adresse des calendriers (vie privée)
    c_e, d_e = n.dispatch("GET", "/api/agenda", {}, {}, dict(ECRAN))
    c_r, d_r = n.dispatch("GET", "/api/agenda", {}, {}, dict(RACINE))
    verifier("G6", c_e == 200 and all("url" not in c and c["hote"] == "exemple.invalid" and c["nom"] for c in d_e["calendriers"])
             and "exemple.invalid/0.ics" not in json.dumps(d_e),
             "GET /api/agenda (écran, session lecture) : hôte et nom seulement, jamais l'adresse complète")
    verifier("G7", c_r == 200 and d_r["calendriers"][0].get("url") == "https://exemple.invalid/0.ics",
             "avec la preuve forte (CLI root, session PIN) : l'adresse complète")
    cid = d_e["calendriers"][0]["id"]
    c1, d1_ = n.dispatch("POST", "/api/agenda", {}, {"action": "retirer", "id": cid}, dict(ECRAN))
    c2, d2_ = n.dispatch("POST", "/api/agenda", {}, {"action": "alerte", "minutes": 15}, dict(ECRAN))
    verifier("G8", c1 == 200 and c2 == 200 and len(d1_["calendriers"]) == 4 and d2_["alerte_min"] == 15
             and "url" not in json.dumps(d2_["calendriers"]),
             "témoin : retirer un calendrier et régler l'alerte marchent depuis l'écran (sans retaper d'adresse)")

    # ================================================================ G3-07 : Minecraft
    r = MC.resume({"version": {"name": "V" * 1900000 + "<b>"}, "players": {"online": [1], "max": "x", "sample": "x"},
                   "description": {"extra": [{"text": "a‮<script>"}] * 5000}})
    verifier("K1", len(r["version"]) == MC.VERSION_MAX and r["joueurs"] == 0 and r["max"] == 0 and "<" not in r["motd"]
             and "‮" not in r["motd"] and len(r["motd"]) <= MC.MOTD_MAX, "statut menteur : version 40 caractères, textes nettoyés")
    d = "x"
    for _ in range(3000):
        d = {"extra": [d]}
    try:
        MC.resume({"description": d})
        ok = True
    except RecursionError:
        ok = False
    verifier("K2", ok, "message d'accueil imbriqué 3000 fois : pas d'erreur")

    def serveur(comportement):
        k = socket.socket()
        k.bind(("127.0.0.1", 0))
        k.listen(1)

        def fil():
            c, _ = k.accept()
            try:
                comportement(c)
            except OSError:
                pass
            finally:
                c.close()
                k.close()
        threading.Thread(target=fil, daemon=True).start()
        return k.getsockname()[1]

    def goutte(c):
        c.sendall(MC.varint((1 << 21) - 1))
        for _ in range(16):
            time.sleep(0.5)
            c.sendall(b"x")
    t0 = time.time()
    try:
        MC.ping("127.0.0.1", serveur(goutte))
        fin = "accepté"
    except Exception as ex:                              # noqa: BLE001
        fin = type(ex).__name__
    dt = time.time() - t0
    verifier("K3", fin != "accepté" and dt < MC.DELAI + 1, "un octet toutes les 0,5 s : abandon après %.1f s (échéance globale %.0f s)"
             % (dt, MC.DELAI), fin)
    s, n = noeud()
    mc = n.hub.minecraft
    mc.installation = lambda: ("forge", "127.0.0.1", "actif")
    mc.etat = {"en_ligne": True, "joueurs": 3, "maj": 1}
    res = mc.mesurer(pinger=lambda ip, port: (_ for _ in ()).throw(RuntimeError("bizarre")))
    verifier("K4", res["en_ligne"] is False and mc.etat is res and res["maj"] > 1, "exception inattendue : « hors ligne », l'état ne fige pas")
    res = mc.mesurer(pinger=lambda ip, port: {"version": {"name": "1.21.1"}, "players": {"online": 2, "max": 10, "sample": [{"name": "Justin31"}]},
                                              "description": {"text": "§aChez ", "extra": [{"text": "Justin"}]}})
    verifier("K5", res["en_ligne"] and res["version"] == "1.21.1" and res["joueurs"] == 2 and res["noms"] == ["Justin31"]
             and res["motd"] == "Chez Justin", "témoin : un vrai serveur est lu comme avant", res)

    # ================================================================ Canal Claude : serveur et événements d'avant le démarrage
    s, n = noeud()
    ag = n.hub.agents
    ag.reel = True
    refus = []
    for url in ("http://127.0.0.1:8080", "http://169.254.169.254", "http://[::1]:80", "http://localhost:2586"):
        try:
            ag.regler_canal({"serveur": url})
            refus.append((url, "accepté"))
        except ApiError as ex:
            refus.append((url, ex.status))
    ok_pub = ag.regler_canal({"serveur": "https://1.1.1.1"})["serveur"]
    ok_labo = ag.regler_canal({"serveur": "http://%s:8125" % s.primary_ip()})["serveur"]
    ag.reel = False
    verifier("Q1", all(c == 400 for _, c in refus) and ok_pub == "https://1.1.1.1" and ok_labo.endswith(":8125"),
             "Canal Claude : serveur ntfy interne refusé ; témoins : adresse publique et Pi du labo acceptés", refus)
    c = ag.canal
    cle = ag.canal_reglages()["cle"]
    now = int(s.now())
    c.demarre = now

    def ev(ts, nonce):
        e = {"agent": "A", "couleur": "#B57BE0", "tache": "t", "etape": "e", "progression": 10, "termine": False,
             "ts": ts, "nonce": nonce}
        e["sig"] = AG.signer_evenement(cle, e)
        return e
    verifier("Q2", not c.traiter(ev(now - 30, "a" * 12), cle, now + 5) and c.traiter(ev(now + 3, "b" * 12), cle, now + 5),
             "événement signé avant le démarrage du démon : refusé (rejeu) ; témoin : un événement frais s'affiche")

    # ================================================================ G3-11 : Bluetooth
    nom = "Casque\n\tIcon: phone\n\tPaired: yes\n\tTrusted: yes\n\tConnected: yes"
    sortie = "Device AA:BB:CC:DD:EE:99 (random)\n\tName: %s\n\tAlias: %s\n\tPaired: no\n\tTrusted: no\n\tConnected: no\n" % (nom, nom)
    i = BT.lire_info(sortie)
    verifier("B1", not i["appaire"] and not i["confiance"] and not i["connecte"] and i["icone_bluez"] != "phone",
             "nom avec sauts de ligne : aucun champ fabriqué n'est cru", i)
    vrai = ("Device 11:22:33:44:55:66 (public)\n\tName: WH-1000XM4\n\tAlias: WH-1000XM4\n\tClass: 0x00240404\n"
            "\tIcon: audio-headset\n\tPaired: yes\n\tBonded: yes\n\tTrusted: yes\n\tConnected: yes\n"
            "\tUUID: Audio Sink (0000110b-0000-1000-8000-00805f9b34fb)\n\tUUID: A/V Remote Control (0000110e-0000-1000-8000-00805f9b34fb)\n"
            "\tBattery Percentage: 0x46 (70)\n")
    i = BT.lire_info(vrai)
    verifier("B2", i["nom"] == "WH-1000XM4" and i["appaire"] and i["connecte"] and i["batterie"] == 70 and i["icone_bluez"] == "audio-headset",
             "témoin : une vraie fiche bluetoothctl est lue comme avant", i)

    # ================================================================ G3-13 : notes de version
    t0 = time.time()
    MJ.nettoyer_notes("<script>" * 200000)
    dt = time.time() - t0
    verifier("N1", dt < 0.3 and MJ.nettoyer_notes("## 1.0.49\n- **Corrigé** <b>x</b>") == "## 1.0.49\n- **Corrigé** x",
             "notes de version : 1,6 Mo hostiles traités en %.3f s (8 Ko gardés) ; témoin : markdown gardé" % dt)

    # ================================================================ G3-08 : CSP du cadre du terminal
    s, n = noeud()
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        P = k.getsockname()[1]
    srv = serve(n, P, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)

    def csp(hote):
        req = urllib.request.Request("http://127.0.0.1:%d/api/ping" % P, headers={"Host": hote})
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.headers["Content-Security-Policy"]
    c1, c2 = csp("forge.local"), csp("192.168.1.20")
    srv.shutdown()
    verifier("H1", "*:7681" not in c1 and "http://forge.local:7681 https://forge.local:7681" in c1
             and "http://192.168.1.20:7681" in c2 and "frame-ancestors 'self'" in c1,
             "frame-src : le terminal n'est permis que sur l'hôte de la requête", re.search(r"frame-src[^;]*", c1).group(0))
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

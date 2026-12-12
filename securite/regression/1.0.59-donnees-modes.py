#!/usr/bin/env python3
"""Régression 1.0.59 — données 4G (compteur, forfait, mode économie) et modes en un bouton (Nuit, Absent, Cinéma).

    python3 securite/regression/1.0.59-donnees-modes.py [dossier src]

Le démon simulé EN MÉMOIRE (horloge fausse : s.now = lambda: s.t, horloge monotone fausse aussi ; le serveur HTTP sur un
port libre de 127.0.0.1, jamais ydzd --sim). Vérifie :
  * compteur : point de départ, cumul jour / mois / période, remise à zéro (interface relancée, Pi redémarré), interface
    changée, écart incohérent jeté, changement de jour et de mois, 30 jours et 12 mois gardés, fichiers hostiles,
    écritures comptées (au plus une par heure, plus l'arrêt), démon tué entre deux écritures (rien de perdu) ;
  * forfait : alertes 80 % et 100 % une fois chacune par période, saut direct à 100 % (une alerte), nouvelle période,
    économie automatique à 80 % (et retirée à la période suivante), budget de notifications à part ;
  * mode économie : chaque cadence réellement changée (contrôle du débit, test de la nuit, vérification et
    téléchargement des mises à jour de YDZ OS, flash info, météo, agenda, Canal Claude), téléchargement manuel permis,
    alerte « en attente depuis 3 jours » une fois, alertes jamais suspendues ;
  * modes : chaque mode touche exactement sa liste, restauration, réglage changé à la main non écrasé, économie rallumée
    à la main laissée, durée et retour automatique, redémarrage du démon, chaleur pendant Cinéma, notifications en
    attente (critiques qui passent, fin des 3 h), arrivées d'inconnus en mode Absent sans toucher au réglage protégé,
    une écriture par changement ;
  * accès (anonyme, écran, code PIN), débit par client, validation hostile, état abîmé ; rien dans l'espace visiteurs.
"""
import json
import os
import shutil
import socket
import sys
import tempfile
import time
import urllib.error
import urllib.request

os.environ["TZ"] = "Europe/Paris"
time.tzset()

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1059-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import donnees as DO            # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import modes as MO              # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.notifs import Limiteur          # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

MJ.DOSSIER = os.path.join(TMP, "maj")
os.makedirs(MJ.DOSSIER)
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
echecs = []
CONF = "noeuds=forge\nrole=forge\n"
STAT = "/sys/class/net/%s/statistics/%s_bytes"
BOOT = "/proc/sys/kernel/random/boot_id"
BOOT1 = "11111111-2222-4333-8444-555555555555"
BOOT2 = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
MO_ = 1_000_000
GO = 1_000_000_000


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
        compteurs(s, 0, 0, BOOT1)
    node = Node(s, config.Config(*config.parse_conf(CONF)), BASE)
    node.local.open = False
    node.hub.notifs.reglages()            # sujet ntfy tiré une fois (écriture d'installation, hors des comptes)
    node.hub.fan.hottest = 52.0
    alertes = []
    node.hub.relais.append(alertes.append)
    return s, node, alertes


def compteurs(s, rx, tx, boot=None, iface="eth0"):
    s.files["/proc/net/route"] = "Iface\tDestination\tGateway\n%s\t00000000\t0101A8C0\n" % iface
    s.files[STAT % (iface, "rx")] = "%d\n" % rx
    s.files[STAT % (iface, "tx")] = "%d\n" % tx
    if boot is not None:
        s.files[BOOT] = boot + "\n"


def avancer(s, sec):
    s.t += sec
    s.m += sec


def compter_ecritures(s, node):
    ecrits = []
    vraie = s.write

    def ecrire(path, *a, **k):
        if path == node.state.path:
            ecrits.append(path)
        return vraie(path, *a, **k)
    s.write = ecrire
    return ecrits


def cles_changees(node, fn):
    """Les clés de l'état qui changent pendant fn()."""
    avant = json.loads(json.dumps(node.state.d))
    fn()
    apres = node.state.d
    return {k for k in set(avant) | set(apres) if avant.get(k) != apres.get(k)}


def erreur(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return (e.status, e.code)


try:
    # ================================================================================ 1. compteur
    s, node, al = nouveau()
    d = node.hub.donnees
    ecrits = compter_ecritures(s, node)
    r0 = d.mesurer()
    compteurs(s, 5 * MO_, 1 * MO_)
    avancer(s, 60)
    r1 = d.mesurer()
    res = d.resume()
    verifier("C1", r0 == (0, 0) and r1 == (5 * MO_, 1 * MO_) and res["aujourdhui"] == {"rx": 5 * MO_, "tx": 1 * MO_}
             and res["mois"] == {"rx": 5 * MO_, "tx": 1 * MO_} and res["periode"]["octets"] == 6 * MO_
             and res["disponible"] and res["interface"] == "eth0" and res["portee"] == "local_compris",
             "premier relevé = point de départ ; l'écart suivant va au jour, au mois et à la période", (r0, r1))
    compteurs(s, 2 * MO_, 1 * MO_ + 500)                    # interface relancée : compteur plus petit
    avancer(s, 60)
    r2 = d.mesurer()
    compteurs(s, 3 * MO_, 2 * MO_, BOOT2)                   # Pi redémarré (boot_id différent), compteur plus grand
    avancer(s, 60)
    r3 = d.mesurer()
    verifier("C2", r2 == (2 * MO_, 500) and r3 == (3 * MO_, 2 * MO_),
             "remise à zéro : interface relancée (valeur plus petite) et Pi redémarré (boot_id) comptés depuis zéro",
             (r2, r3))
    compteurs(s, 900 * MO_, 900 * MO_, BOOT2, iface="wwan0")
    avancer(s, 60)
    r4 = d.mesurer()
    compteurs(s, 910 * MO_, 901 * MO_, BOOT2, iface="wwan0")
    avancer(s, 60)
    r5 = d.mesurer()
    verifier("C3", r4 == (0, 0) and r5 == (10 * MO_, 1 * MO_) and d.resume()["portee"] == "internet",
             "interface changée (modem 4G) : nouveau point de départ, puis comptée ; portée « internet »", (r4, r5))
    compteurs(s, 910 * MO_ + 10 ** 14, 901 * MO_, BOOT2, iface="wwan0")
    avancer(s, 60)
    r6 = d.mesurer()
    verifier("C4", r6 == (0, 0), "écart incohérent (100 To en une minute) : jeté", r6)
    jour1 = d.resume()["aujourdhui"]
    avancer(s, 86400)                                         # 2 mars
    compteurs(s, 910 * MO_ + 10 ** 14 + 7 * MO_, 901 * MO_, BOOT2, iface="wwan0")
    d.mesurer()
    st = d.status()
    verifier("C5", st["aujourdhui"] == {"rx": 7 * MO_, "tx": 0} and len(st["jours"]) == 2 and st["jours"][0]["date"] == "2027-03-01"
             and st["jours"][0]["rx"] == jour1["rx"] and st["mois"]["rx"] == jour1["rx"] + 7 * MO_,
             "changement de jour : nouvelle journée, le mois continue", [x["date"] for x in st["jours"]])
    base = 910 * MO_ + 10 ** 14 + 7 * MO_
    for i in range(45):                                       # 45 jours de plus : 30 jours et 2 mois de plus
        avancer(s, 86400)
        base += MO_
        compteurs(s, base, 901 * MO_, BOOT2, iface="wwan0")
        d.mesurer()
    st = d.status()
    verifier("C6", len(st["jours"]) == 30 and st["jours"][-1]["date"] == DO.jour_de(s.t)
             and [m["mois"] for m in st["mois_liste"]] == ["2027-03", "2027-04"],
             "30 jours gardés ; mois par mois", (len(st["jours"]), [m["mois"] for m in st["mois_liste"]]))
    for i in range(14):                                       # 14 mois de plus : 12 mois gardés
        avancer(s, 31 * 86400)
        base += MO_
        compteurs(s, base, 901 * MO_, BOOT2, iface="wwan0")
        d.mesurer()
    verifier("C7", len(d.status()["mois_liste"]) == 12, "12 mois gardés", len(d.status()["mois_liste"]))
    # fichiers hostiles
    hostiles = ["-5\n", "abc\n", "1e9\n", "%d\n" % 2 ** 70, "", "<b>12</b>"]
    ok_h = True
    for h in hostiles:
        s.files[STAT % ("wwan0", "rx")] = h
        try:
            out = d.mesurer()
            ok_h = ok_h and out == (0, 0) and d.disponible is False
        except Exception:
            ok_h = False
    hostile_iface = True
    for ligne in ("<img src=x>\t00000000\t0101A8C0", "eth0;rm\t00000000\t0101A8C0", "%s\t00000000\t0101A8C0" % ("x" * 40)):
        s.files["/proc/net/route"] = "Iface\tDestination\tGateway\n%s\n" % ligne
        try:
            d.mesurer()
            hostile_iface = hostile_iface and (d.iface is None or d.iface == "eth0") and "<" not in json.dumps(d.resume())
        except Exception:
            hostile_iface = False
    verifier("C8", ok_h and hostile_iface, "compteurs farfelus (négatif, texte, 2^70, vide) et nom d'interface hostile : "
             "rien de compté, rien ne casse")
    # écritures : au plus une par heure, plus l'arrêt
    s, node, al = nouveau()
    d = node.hub.donnees
    ecrits = compter_ecritures(s, node)
    rx = 0
    for i in range(180):                                      # 3 heures de boucle du hub (un tour toutes les 2 s : 1 relevé/min)
        for _ in range(30):
            avancer(s, 2)
            d.tick()
        rx += 2 * MO_
        compteurs(s, rx, rx // 10, BOOT1)
    n_3h = len(ecrits)
    node.hub.arreter()
    n_arret = len(ecrits)
    verifier("C9", 2 <= n_3h <= 3 and n_arret == n_3h + 1, "3 h de relevés (180) : au plus une écriture par heure ; une de "
             "plus à l'arrêt", (n_3h, n_arret))
    # démon tué entre deux écritures (même démarrage du Pi) : le relevé suivant recompte ce qui manque
    total_avant = d.resume()["aujourdhui"]["rx"]
    ecrit_rx = node.state.d["donnees_compteur"]["rx"]
    rx += 50 * MO_
    compteurs(s, rx, rx // 10, BOOT1)
    s, node2, _ = nouveau(s)
    node2.hub.donnees.mesurer()
    verifier("C10", node2.hub.donnees.resume()["aujourdhui"]["rx"] == total_avant + rx - ecrit_rx
             and rx - ecrit_rx == 52 * MO_,
             "démon tué après la dernière écriture : au redémarrage, l'écart depuis le dernier relevé écrit est compté",
             (total_avant, node2.hub.donnees.resume()["aujourdhui"]["rx"]))

    # ================================================================================ 2. forfait
    s, node, al = nouveau(t=heure(2027, 3, 10, 9, 0))
    d = node.hub.donnees
    d.mesurer()
    d.regler({"forfait_go": 10, "jour": 5})
    per = d.resume()["periode"]
    verifier("F0", per["debut"] == "2027-03-05" and per["fin"] == "2027-04-04", "période du 5 mars au 4 avril", per)

    def consommer(octets):
        rx = int(s.files[STAT % ("eth0", "rx")]) + octets
        compteurs(s, rx, 0)
        avancer(s, 60)
        d.mesurer()
        d.verifier_forfait()

    consommer(7 * GO)
    a79 = [a for a in al if a["type"] == "donnees"]
    consommer(int(1.2 * GO))
    consommer(100 * MO_)
    a80 = [a for a in al if a["type"] == "donnees"]
    consommer(2 * GO)
    consommer(GO)
    a100 = [a for a in al if a["type"] == "donnees"]
    verifier("F1", not a79 and len(a80) == 1 and "80 %" in a80[0]["texte"] and a80[0]["niveau"] == "warn"
             and len(a100) == 2 and "dépassé" in a100[1]["texte"],
             "alertes 80 % puis 100 %, une fois chacune (niveau warn)", [a["texte"] for a in a100])
    avancer(s, 26 * 86400)                                    # 5 avril : nouvelle période
    d.mesurer()
    d.verifier_forfait()
    verifier("F2", d.resume()["periode"]["debut"] == "2027-04-05" and d.resume()["periode"]["octets"] == 0
             and d.reglages()["alertes"] == {"periode": "2027-04-05", "p80": False, "p100": False, "auto": False},
             "nouvelle période : compteur de période à zéro, alertes réarmées")
    n0 = len([a for a in al if a["type"] == "donnees"])
    consommer(15 * GO)
    sauts = [a for a in al if a["type"] == "donnees"][n0:]
    verifier("F3", len(sauts) == 1 and "dépassé" in sauts[0]["texte"], "saut direct au-delà de 100 % : une seule alerte (100 %)",
             [a["texte"] for a in sauts])
    # économie automatique à 80 %
    s, node, al = nouveau(t=heure(2027, 3, 10, 9, 0))
    d = node.hub.donnees
    d.mesurer()
    d.regler({"forfait_go": 10, "jour": 5, "eco_auto80": True, "eco_auto80_local": True})
    consommer(8500 * MO_)
    r = d.reglages()
    textes = [a["texte"] for a in al if a["type"] == "donnees"]
    verifier("F4", r["eco"] and r["eco_par"] == "auto80" and node.hub.economie() and any("tout seul" in t for t in textes),
             "« l'activer tout seul à 80 % » : économie allumée, alerte", textes)
    avancer(s, 26 * 86400)
    d.mesurer()
    d.verifier_forfait()
    verifier("F5", not d.reglages()["eco"], "nouvelle période : l'économie allumée toute seule se retire")
    d.regler({"eco": True})
    avancer(s, 31 * 86400)
    d.mesurer()
    d.verifier_forfait()
    verifier("F6", d.reglages()["eco"] is True, "économie allumée à la main : la nouvelle période n'y touche pas")
    lim = Limiteur()
    for i in range(40):
        lim.autoriser(("donnees", i), 10.0, Limiteur.budget({"type": "donnees", "niveau": "warn"}))
    crit_ok = lim.autoriser(("tour", "x"), 10.0, Limiteur.budget({"type": "tour", "niveau": "crit"}))
    warn_ok = lim.autoriser(("sauvegarde", "x"), 10.0, Limiteur.budget({"type": "sauvegarde", "niveau": "warn"}))
    verifier("F7", Limiteur.budget({"type": "donnees", "niveau": "warn"}) == "donnees" and crit_ok and warn_ok,
             "alertes « donnees » : budget à part ; 40 d'entre elles ne privent ni une critique ni « Sauvegarde ratée »")

    # ================================================================================ 3. mode économie : cadences
    s, node, al = nouveau(t=heure(2027, 3, 10, 3, 35))
    h = node.hub
    rs = h.reseau
    lances = []
    rs.lancer_debit = lambda auto=False: lances.append(auto)
    rs.lancer_controle = lambda attendre=False: lances.append("controle")
    hors = (rs.intervalle_effectif(), rs.test_nuit_permis(), rs._nuit())
    rs._nuit_faite = None
    h.donnees.regler({"eco": True})
    eco = (rs.intervalle_effectif(), rs.test_nuit_permis(), rs._nuit())
    h.donnees.regler({"eco_debit": "jamais"})
    jamais = rs.intervalle_effectif()
    verifier("E1", hors == (60, True, True) and eco == (1440, False, False) and jamais == 0 and lances == [True],
             "mesure du débit : 1 h et test de la nuit hors économie ; 1 fois par jour (ou jamais) et pas de test la nuit en "
             "économie", (hors, eco, jamais, lances))
    h.donnees.regler({"eco_debit": "jour"})
    rs._prochain_controle = None
    rs._controle_horaire()
    prevu = rs._prochain_controle - s.m
    avancer(s, 3 * 3600)
    avant = list(lances)
    rs._controle_horaire()
    verifier("E2", prevu >= 23 * 3600 and lances == avant, "contrôle planifié à 24 h en économie (rien au bout de 3 h)",
             round(prevu))
    v = rs.regler_controle({"intervalle_min": 360})
    errs = [erreur(rs.regler_controle, {"intervalle_min": x}) for x in (45, True, "60", 1441)]
    h.donnees.regler({"eco": False})
    est = {c["intervalle_min"]: c["mo_jour"] for c in rs.status_cadence()["choix"]}
    verifier("E3", v["intervalle_min"] == 360 and rs.intervalle_effectif() == 360 and all(e and e[0] == 400 for e in errs)
             and est == {60: 420, 360: 60, 1440: 15, 0: 0} and not rs.test_nuit_permis(),
             "cadence réglable (1 h, 6 h, 1 jour, jamais) avec l'estimation ; valeurs farfelues refusées", est)
    # mises à jour de YDZ OS
    mj = h.majydz
    mj.version_fn = lambda: "1.0.59"
    index = json.dumps({"format": 1, "versions": [{"version": "1.0.60", "fichier": "ydz-1.0.60.zip", "taille": 3_900_000,
                                                   "sha256": "a" * 64, "notes": "Correctifs."}]}).encode()
    requetes, telecharges = [], []
    mj._requete = lambda url, hotes, entetes=None, max_octets=None, timeout=20: (requetes.append(url) or (200, {"etag": '"e1"'}, index))
    mj.telecharger_une = lambda r: telecharges.append(r["version"])
    h.donnees.regler({"eco": True})
    mj.verifier()
    st = mj.status()
    auto = (list(telecharges), mj.intervalle(), st["economie"], st["a_telecharger"], st["disponibles"][0]["taille"])
    due = mj.verification_auto_due()
    avancer(s, 25 * 3600)
    due2 = mj.verification_auto_due()
    mj.verifier(manuel=True)
    verifier("E4", auto == ([], 86400, True, ["1.0.60"], 3_900_000) and not due and due2 and telecharges == ["1.0.60"],
             "économie : vérification 1 fois par jour, paquet NON téléchargé tout seul (taille annoncée), « Télécharger » à "
             "la main permis", (auto, due, due2, telecharges))
    h.donnees.regler({"eco": False})
    verifier("E5", mj.intervalle() == 6 * 3600 and mj.verification_auto_due(), "hors économie : toutes les 6 h, comme avant")
    # alerte : mise à jour en attente depuis 3 jours pendant l'économie
    s, node, al = nouveau(t=heure(2027, 3, 10, 9, 0))
    h = node.hub
    mj = h.majydz
    mj.version_fn = lambda: "1.0.59"
    mj._requete = lambda url, hotes, entetes=None, max_octets=None, timeout=20: (200, {"etag": '"e1"'}, index)
    mj.telecharger_une = lambda r: None
    h.donnees.regler({"eco": True})
    mj.verifier()
    avancer(s, 2 * 86400)
    a2 = h.donnees.verifier_maj_attente()
    avancer(s, 86400 + 60)
    a3 = h.donnees.verifier_maj_attente()
    avancer(s, 3600)
    a4 = h.donnees.verifier_maj_attente()
    txt = [a for a in al if a["type"] == "maj_ydz" and "attend" in a["texte"]]
    verifier("E6", a2 is None and a3 == "1.0.60" and a4 is None and len(txt) == 1 and txt[0]["niveau"] == "warn"
             and "sécurité" in txt[0]["texte"], "économie : mise à jour en attente depuis plus de 3 jours -> une alerte claire, "
             "une seule fois", [a["texte"] for a in txt])
    # flash info, météo, agenda, Canal Claude
    inf = h.infos
    inf.agir({"action": "regler", "actif": True})
    inf.ecoute_t = s.m
    auto_eco = inf.peut_etre_recuperer()
    manuel_eco = inf.peut_etre_recuperer(force=True)
    verifier("E7", auto_eco == (False, 0) and manuel_eco[0] is True, "flash info suspendu en économie ; « actualiser » à la "
             "main permis", (auto_eco, manuel_eco))
    ma = h.maison
    ma._meteo_t = s.m
    ma.meteo = {"temp": 10}
    avancer(s, 20 * 60)
    m_eco = (ma.meteo_intervalle(), ma.meteo_due())
    h.donnees.regler({"eco": False})
    m_hors = (ma.meteo_intervalle(), ma.meteo_due())
    h.donnees.regler({"eco": True})
    ag = (h.agenda.intervalle(), h.agents.canal.pause())
    h.donnees.regler({"eco": False})
    ag2 = (h.agenda.intervalle(), h.agents.canal.pause())
    verifier("E8", m_eco == (3 * 3600, False) and m_hors == (900, True) and ag == (3 * 3600, 60) and ag2 == (1800, 5),
             "économie : météo et agenda toutes les 3 h, Canal Claude toutes les minutes (sinon 15 min, 30 min, 5 s)",
             (m_eco, m_hors, ag, ag2))
    # les alertes ne sont jamais suspendues
    h.donnees.regler({"eco": True})
    h.notifs.regler({"ntfy_actif": True})
    ok_relais = h.notifs.relayer({"type": "sauvegarde", "niveau": "warn", "texte": "Sauvegarde ratée", "heure": 1})
    verifier("E9", ok_relais is True and h.economie(), "économie allumée : une alerte part quand même")

    # ================================================================================ 4. modes
    s, node, al = nouveau(t=heure(2027, 3, 10, 14, 0))
    h = node.hub
    mo = h.modes
    h.musique.agir({"action": "regler", "allumee": True, "volume": 40})
    h.fan.set_mode("performance")
    h.voisins.regler_suivi({"alerte_inconnus": "une_fois"})
    ecrits = compter_ecritures(s, node)
    k_nuit = cles_changees(node, lambda: mo.agir({"mode": "nuit"}))
    nuit = (h.maison.nuit()["en_cours"], h.maison.nuit()["mode"], h.musique.reglages()["allumee"], h.fan.curve.mode)
    k_norm = cles_changees(node, lambda: mo.agir({"mode": "normal"}))
    apres_nuit = (h.maison.nuit()["en_cours"], h.musique.reglages(), h.fan.curve.mode)
    k_abs = cles_changees(node, lambda: mo.agir({"mode": "absent"}))
    absent = (h.maison.nuit()["mode"], h.musique.reglages()["allumee"], h.economie(), h.fan.curve.mode,
              h.voisins.reglages_suivi()["alerte_inconnus"])
    k_cin = cles_changees(node, lambda: mo.agir({"mode": "cinema"}))
    cinema = (h.maison.nuit()["mode"], h.musique.reglages()["allumee"], h.economie(), h.fan.curve.mode)
    k_n2 = cles_changees(node, lambda: mo.agir({"mode": "normal"}))
    fin = (h.musique.reglages(), h.fan.curve.mode, h.economie(), h.maison.nuit()["en_cours"])
    verifier("M1", k_nuit == {"musique_tour", "mode"} and nuit == (True, "eteint", False, "performance"),
             "Nuit : écran en nuit tout de suite, musique coupée ; rien d'autre (clés : %s)" % sorted(k_nuit), nuit)
    verifier("M2", k_norm == {"musique_tour", "mode"} and apres_nuit == (False, {"allumee": True, "volume": 40}, "performance"),
             "Normal : tout revient (musique rallumée, volume gardé, écran de jour)", apres_nuit)
    verifier("M3", k_abs == {"musique_tour", "donnees_reglages", "mode"}
             and absent == ("eteint", False, True, "performance", "une_fois"),
             "Absent : écran éteint, musique coupée, économie allumée ; le réglage protégé « alerte inconnus » intact (clés : "
             "%s)" % sorted(k_abs), absent)
    verifier("M4", k_cin == {"donnees_reglages", "ventilo_mode", "mode"} and cinema == ("eteint", False, False, "silence"),
             "Absent -> Cinéma : l'économie revient, le ventilateur passe en Silence, la musique reste coupée (clés : %s)"
             % sorted(k_cin), cinema)
    verifier("M5", k_n2 == {"musique_tour", "ventilo_mode", "mode"} and fin == ({"allumee": True, "volume": 40}, "performance",
                                                                                False, False),
             "Cinéma -> Normal : musique, ventilateur, économie et écran comme au départ", fin)
    verifier("M6", len(ecrits) == 5, "une écriture par changement de mode (5 changements)", len(ecrits))
    n_av = len(ecrits)
    mo.agir({"mode": "normal"})
    verifier("M7", len(ecrits) == n_av, "Normal alors que déjà Normal : aucune écriture")
    # réglage changé à la main pendant le mode : on ne l'écrase pas
    mo.agir({"mode": "cinema"})
    h.musique.agir({"action": "regler", "allumee": True})        # Justin remet la musique pendant le film
    h.fan.set_mode("equilibre")                                  # et change le ventilateur
    out = mo.agir({"mode": "normal"})
    verifier("M8", h.musique.reglages()["allumee"] is True and h.fan.curve.mode == "equilibre" and out["remis"] == [],
             "réglages changés à la main pendant le mode : ni la musique ni le ventilateur ne sont écrasés", out["remis"])
    mo.agir({"mode": "absent"})
    h.donnees.regler({"eco": False})
    h.donnees.regler({"eco": True})                              # éteinte puis rallumée à la main
    mo.agir({"mode": "normal"})
    verifier("M9", h.economie() is True, "économie rallumée à la main pendant Absent : laissée allumée au retour")
    h.donnees.regler({"eco": False})
    # durées
    mo.agir({"mode": "nuit", "duree": "1h"})
    st = mo.status()
    avancer(s, 3500)
    mo.tick()
    encore = mo.actif()
    avancer(s, 200)
    r_tick = mo.tick()
    verifier("M10", st["reste_s"] == 3600 and encore == "nuit" and r_tick == "fin" and mo.actif() == "normal"
             and h.musique.reglages()["allumee"] is True, "durée 1 h : retour automatique à Normal, réglages remis",
             (st["reste_s"], encore, r_tick))
    t20 = heure(2027, 3, 10, 22, 0)
    t2 = heure(2027, 3, 11, 2, 0)
    verifier("M11", mo.fin_pour("7h", t20) == heure(2027, 3, 11, 7, 0) and mo.fin_pour("7h", t2) == heure(2027, 3, 11, 7, 0)
             and mo.fin_pour("3h", t20) == t20 + 3 * 3600, "« jusqu'à 7 h » : le prochain 7 h (le soir comme la nuit)")
    # redémarrage du démon
    mo.agir({"mode": "cinema", "duree": "3h"})
    s, node2, al2 = nouveau(s)
    h2 = node2.hub
    surv = (h2.modes.actif(), h2.fan.curve.mode, h2.maison.nuit()["mode"], h2.musique.reglages()["allumee"])
    avancer(s, 4 * 3600)                                          # démon arrêté pendant la fin prévue
    s, node3, al3 = nouveau(s)
    node3.hub.modes.tick()
    verifier("M12", surv == ("cinema", "silence", "eteint", False) and node3.hub.modes.actif() == "normal"
             and node3.hub.fan.curve.mode == "equilibre" and node3.hub.musique.reglages()["allumee"] is True,
             "redémarrage : le mode survit ; fin dépassée pendant l'arrêt -> Normal au premier tour, réglages remis", surv)
    # chaleur pendant Cinéma
    h = node3.hub
    mo = h.modes
    h.fan.hottest = 76.0
    mo.agir({"mode": "cinema"})
    chaud = (h.fan.curve.mode, mo.etat()["pose"])
    mo.agir({"mode": "normal"})
    h.fan.hottest = 50.0
    mo.agir({"mode": "cinema"})
    h.fan.hottest = 71.0
    r_ch = mo.tick()
    st = mo.status()
    verifier("M13", chaud == ("equilibre", {"musique": False}) and r_ch == "chaleur" and h.fan.curve.mode == "equilibre"
             and st["ventilo_rendu"] is True and "ventilo" not in mo.etat()["pose"],
             "Cinéma : tour déjà chaude -> ventilateur intact ; tour qui chauffe -> ventilateur rendu à son mode", chaud)
    mo.agir({"mode": "normal"})
    # notifications en attente (Cinéma)
    h.notifs.regler({"ntfy_actif": True})
    envoyes = []
    vraie_pousser = h.notifs.pousser
    h.notifs.pousser = lambda a, canaux=None: (envoyes.append(a["texte"]) or True)
    mo.agir({"mode": "cinema"})
    h.alerte("app", "warn", "Jellyfin en panne")
    h.alerte("maj_apps", "info", "Mise à jour disponible pour Pi-hole")
    h.alerte("temperature", "crit", "PI ONE à 82 °C")
    pendant = list(envoyes)
    att = mo.status()["notifs_en_attente"]
    mo.agir({"mode": "normal"})
    verifier("M14", pendant == ["PI ONE à 82 °C"] and att == 2 and envoyes == ["PI ONE à 82 °C", "Jellyfin en panne", "Mise à jour disponible pour Pi-hole"],
             "Cinéma : la critique passe, les autres attendent puis partent au retour", envoyes)
    envoyes.clear()
    mo.agir({"mode": "cinema", "duree": "7h"})
    avancer(s, 3600)
    h.alerte("app", "warn", "Jellyfin en panne 2")
    avancer(s, 2 * 3600 + 10)
    r_lib = mo.tick()
    h.alerte("app", "warn", "Jellyfin en panne")
    verifier("M15", r_lib == "liberees" and envoyes == ["Jellyfin en panne 2", "Jellyfin en panne"] and mo.actif() == "cinema",
             "Cinéma plus long que 3 h : les notifications repartent au bout de 3 h", (r_lib, envoyes))
    mo.agir({"mode": "normal"})
    envoyes.clear()
    mo.agir({"mode": "cinema"})
    for i in range(30):
        h.alerte("app", "warn", "Panne %d" % i)
    verifier("M16", len(mo.retenues) == MO.RETENUES_MAX and mo.retenues_perdues == {"warn": 10, "info": 0},
             "attente bornée : 20 gardées, les autres comptées", len(mo.retenues))
    mo.agir({"mode": "normal"})
    verifier("M17", len(envoyes) == 21 and "10 autres" in envoyes[-1] and "10 avertissements" in envoyes[-1], "au retour : 20 envois + un résumé", envoyes[-1:])
    h.notifs.pousser = vraie_pousser
    # Absent : alerte à chaque arrivée d'un appareil inconnu, sans toucher au réglage protégé
    v = h.voisins
    v.chercher_nom = lambda ip: ""
    v.regler_suivi({"alerte_inconnus": "jamais"})
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11"})            # apprentissage
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11", "bb:00:00:00:00:02": "192.168.1.12"})
    n0 = len([a for a in al3 if a["type"] == "nouvel_appareil"])
    mo.agir({"mode": "absent"})
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11", "bb:00:00:00:00:02": "192.168.1.12"})   # point de départ
    deja = len([a for a in al3 if a["type"] == "nouvel_appareil"]) - n0
    avancer(s, 300)
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11", "bb:00:00:00:00:02": "192.168.1.12", "cc:00:00:00:00:03": "192.168.1.13"})
    neuf = [a for a in al3 if a["type"] == "nouvel_appareil"][n0:]
    for _ in range(3):                                            # bb et cc partent (balayages toutes les 5 min)
        avancer(s, 300)
        v.integrer({"aa:00:00:00:00:01": "192.168.1.11"})
    avancer(s, 900)                                               # un balayage en retard : aa, toujours là, ne sonne pas
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11", "bb:00:00:00:00:02": "192.168.1.12"})   # bb revient après 20 min
    retour = [a for a in al3 if a["type"] == "nouvel_appareil"][n0:]
    mo.agir({"mode": "normal"})
    avancer(s, 900)
    v.integrer({"aa:00:00:00:00:01": "192.168.1.11", "cc:00:00:00:00:03": "192.168.1.13"})
    hors_mode = [a for a in al3 if a["type"] == "nouvel_appareil"][n0:]
    verifier("M18", deja == 0 and len(neuf) == 1 and neuf[0].get("mac") == "cc:00:00:00:00:03" and len(retour) == 2
             and retour[1].get("mac") == "bb:00:00:00:00:02" and len(hors_mode) == 2
             and v.reglages_suivi()["alerte_inconnus"] == "jamais",
             "Absent (réglage « jamais ») : alerte à chaque arrivée d'un inconnu (pas pour ceux déjà là au début), plus rien "
             "après ; le réglage n'a pas bougé", [a["texte"] for a in retour])

    # ================================================================================ 5. validation hostile, état abîmé
    hostile_modes = [{"mode": "NUIT"}, {"mode": 1}, {"mode": None}, {"mode": "nuit\n"}, {"mode": "nuit", "x": 1},
                     {"mode": "nuit", "duree": "2h"}, {"mode": "nuit", "duree": 1}, {"mode": "normal", "duree": "1h"},
                     {"mode": ["nuit"]}, {}, {"mode": "nuit", "duree": True}, {"mode": "__proto__"}]
    codes = [erreur(mo.agir, b) for b in hostile_modes]
    verifier("V1", all(c and c[0] == 400 for c in codes) and mo.actif() == "normal", "mode : valeurs hostiles refusées (400)",
             codes)
    hostile_d = [{"forfait_go": True}, {"forfait_go": 1.5}, {"forfait_go": 0}, {"forfait_go": 1001}, {"forfait_go": "20"},
                 {"jour": 29}, {"jour": 0}, {"jour": False}, {"eco": "true"}, {"eco": 1}, {"eco_auto80": None},
                 {"eco_debit": "heure"}, {"x": 1}, {}, {"forfait_go": 10, "url": "http://x"}]
    codes = [erreur(h.donnees.regler, b) for b in hostile_d]
    verifier("V2", all(c and c[0] == 400 for c in codes), "données : valeurs hostiles refusées (400)", codes)
    node3.state.d["donnees_reglages"] = {"forfait_go": "<b>", "jour": 99, "eco": "oui", "eco_par": "pirate",
                                         "alertes": [], "maj_alerte": {"version": "../etc", "t": 1}, "eco_debit": 3}
    node3.state.d["donnees_compteur"] = {"iface": "eth0;rm", "rx": -1, "jours": {"x": 1, "2027-03-01": "a"}, "mois": [],
                                        "periode": "z"}
    node3.state.d["mode"] = {"id": "cinema", "avant": {"musique": "oui", "ventilo": "turbo", "eco": True},
                            "pose": {"musique": False, "ventilo": "silence"}, "debut": "x", "fin": -5}
    try:
        r = h.donnees.reglages()
        c = h.donnees._charger_compteur()
        e = mo.etat()
        snap = h.snapshot(node3.status())
        abime = (r["forfait_go"] is None and r["jour"] == 1 and r["eco"] is False and r["eco_par"] is None
                 and r["maj_alerte"] is None and c["iface"] is None and c["rx"] is None and c["jours"] == {"2027-03-01": [0, 0]}
                 and e["id"] == "cinema" and e["avant"] == {} and e["fin"] is None and snap["mode"]["actif"] == "cinema"
                 and snap["donnees"] is not None)
        node3.state.d["mode"] = "n'importe quoi"
        abime = abime and mo.etat()["id"] == "normal"
    except Exception as ex:
        abime = False
        print(repr(ex))
    verifier("V3", abime, "état persisté abîmé : repli sur les défauts (forfait, compteur, mode), /api/etat tient")
    node3.state.d.pop("mode", None)
    for i in range(MO.DEBIT_MAX):
        mo.agir({"mode": "normal"}, client="192.168.1.50")
    trop = erreur(mo.agir, {"mode": "normal"}, client="192.168.1.50")
    autre = erreur(mo.agir, {"mode": "normal"}, client="192.168.1.51")
    avancer(s, 61)
    apres = erreur(mo.agir, {"mode": "normal"}, client="192.168.1.50")
    for i in range(DO.DEBIT_MAX):
        h.donnees.regler({"jour": 3}, client="192.168.1.50")
    trop_d = erreur(h.donnees.regler, {"jour": 3}, client="192.168.1.50")
    verifier("V4", trop == (429, "trop_vite") and autre is None and apres is None and trop_d == (429, "trop_vite"),
             "débit par client : 20 changements par minute, puis 429 (un autre client n'est pas gêné)", (trop, autre, apres, trop_d))

    # ================================================================================ 5 bis. constats de l'audit (A59)
    import threading
    INDEX60 = json.dumps({"format": 1, "versions": [{"version": "1.0.60", "fichier": "ydz-1.0.60.zip", "taille": 3_900_000,
                                                     "sha256": "a" * 64, "notes": "Correctifs."}]}).encode()

    def preparer_maj(h):
        mj = h.majydz
        mj.version_fn = lambda: "1.0.59"
        mj._requete = lambda url, hotes, entetes=None, max_octets=None, timeout=20: (200, {"etag": '"e1"'}, INDEX60)
        tele = []
        mj.telecharger_une = lambda r: tele.append(r["version"])
        return mj, tele

    def envois(h, accepter=True):
        env = []
        h.notifs.regler({"ntfy_actif": True})
        h.notifs.pousser = lambda a, canaux=None: (env.append(a["texte"]) or accepter)
        return env

    # A59-01 : alerte « en attente » : traverse Cinéma, marquée seulement après un envoi accepté, répétée, type maj_ydz
    s, node, al = nouveau(t=heure(2027, 3, 10, 9, 0))
    h = node.hub
    mj, tele = preparer_maj(h)
    refuse = [True]
    env = []
    h.notifs.regler({"ntfy_actif": True, "types": {"donnees": False}})
    h.notifs.pousser = lambda a, canaux=None: (env.append(a["texte"]) or not refuse[0])
    h.donnees.regler({"eco": True})
    mj.verifier()
    h.modes.agir({"mode": "cinema"})
    avancer(s, 3 * 86400 + 60)
    v1 = h.donnees.verifier_maj_attente()
    marque1 = h.donnees.reglages()["maj_alerte"]
    avancer(s, 600)
    v2 = h.donnees.verifier_maj_attente()                # moins d'une heure : pas de nouvel essai
    refuse[0] = False
    avancer(s, 3600)
    v3 = h.donnees.verifier_maj_attente()                # limiteur d'accord cette fois
    marque3 = h.donnees.reglages()["maj_alerte"]
    avancer(s, 2 * 86400)
    v4 = h.donnees.verifier_maj_attente()
    avancer(s, 86400 + 60)
    v5 = h.donnees.verifier_maj_attente()
    verifier("A59-01", v1 is None and marque1 is None and v2 is None and v3 == "1.0.60" and marque3["version"] == "1.0.60"
             and v4 is None and v5 == "1.0.60" and len([e for e in env if "attend depuis" in e]) == 3 and not h.modes.retenues
             and any(a["type"] == "maj_ydz" and "attend" in a["texte"] for a in al),
             "alerte « en attente » : type maj_ydz (case « Données 4G » décochée : part quand même), traverse Cinéma, "
             "notée seulement après un envoi accepté (refus -> nouvel essai dans l'heure), répétée tous les 3 jours",
             (v1, v2, v3, v4, v5, len(env)))
    h.modes.agir({"mode": "normal"})
    s.t = heure(*time.localtime(s.t + 30 * 86400)[:3], 4, 10)
    s.m += 30 * 86400
    mj._regler(auto_nuit=False)                          # installation de nuit coupée par Justin : jamais sans lui
    sans = mj.garde_fou_economie()
    verifier("A59-01c", sans is False and tele == [], "garde-fou : installation de nuit coupée → rien n'est installé sans Justin", (sans, tele))
    mj._regler(auto_nuit=True)
    fait = mj.planifier_nuit()
    fait2 = mj.planifier_nuit()
    txt_gf = [a["texte"] for a in al if a["type"] == "maj_ydz" and "en suspens" in a["texte"]]
    verifier("A59-01b", fait is True and fait2 is False and tele == ["1.0.60"] and len(txt_gf) == 1
             and any("14 jours" in t for t in DO.EFFETS_ECO),
             "garde-fou : en économie, au-delà de 14 jours, téléchargée et installée à 04:00 (une fois par nuit), alerte, "
             "et le texte du mode économie le dit", (fait, fait2, tele, txt_gf[:1]))

    # A59-02 : Cinéma : alertes de sécurité jamais retenues, éviction des « info » d'abord, file persistée
    s, node, al = nouveau()
    h = node.hub
    env = envois(h)
    h.modes.agir({"mode": "cinema"})
    secu = [("nouvel_appareil", "warn", "Appareil inconnu"), ("sauvegarde", "warn", "Sauvegarde ratée"),
            ("cle_tailscale", "warn", "Clé qui expire"), ("donnees", "warn", "Forfait 80 %"), ("maj_ydz", "info", "YDZ OS prête"),
            ("maj_ydz", "warn", "YDZ OS attend")]
    for t_, n_, x_ in secu:
        h.alerte(t_, n_, x_)
    passes = list(env)
    h.alerte("sauvegarde", "ok", "Sauvegarde réussie")
    for i in range(20):
        h.alerte("app", "info", "Info %d" % i)
    for i in range(5):
        h.alerte("app", "warn", "Panne %d" % i)
    garde = [a["niveau"] for a in h.modes.retenues]
    ec = compter_ecritures(s, node)
    h.modes.tick()
    avancer(s, 30)
    h.alerte("app", "warn", "Panne 5")
    h.modes.tick()
    ecr_30s = len(ec)
    avancer(s, 31)
    h.modes.tick()
    ecr_61s = len(ec)
    s, node2, al2 = nouveau(s)                               # redémarrage : la file revient
    h2 = node2.hub
    env2 = envois(h2)
    rec = len(h2.modes.retenues)
    h2.modes.agir({"mode": "normal"})
    resume = env2[-1] if env2 else ""
    verifier("A59-02", passes == [x for _, _, x in secu] and garde.count("warn") == 5 and len(garde) == 20 and ecr_30s == 1
             and ecr_61s == 2 and rec == 20 and len(env2) == 21 and "avertissement" not in resume and "7 informations" in resume
             and node2.state.get(MO.CLE_RETENUES) is None,
             "Cinéma : inconnu, sauvegarde ratée, clé, données, mises à jour passent ; file pleine : les « info » cèdent leur "
             "place ; file écrite au plus une fois par minute, retrouvée après un redémarrage, vidée au retour ; résumé par niveau",
             (passes[:2], garde.count("warn"), ecr_30s, ecr_61s, rec, resume[:120]))

    # A59-03 : économie automatique : jamais sur eth0 sans « forcer » ; une fois par période ; éteinte à la main, elle le reste
    s, node, al = nouveau(t=heure(2027, 3, 10, 9, 0))
    h = node.hub
    d = h.donnees
    d.mesurer()
    d.regler({"forfait_go": 10, "eco_auto80": True})
    compteurs(s, 9 * GO, 0)
    avancer(s, 60)
    d.mesurer()
    d.verifier_forfait()
    sans_forcer = (d.eco_actif(), d.resume()["eco"]["auto80_effectif"])
    txt80 = [a["texte"] for a in al if a["type"] == "donnees"]
    d.regler({"eco_auto80_local": True})
    d.verifier_forfait()
    force = d.eco_actif()
    d.regler({"eco": False})
    compteurs(s, 9500 * MO_, 0)
    avancer(s, 60)
    d.mesurer()
    d.verifier_forfait()
    reste_eteinte = d.eco_actif()
    avancer(s, 30 * 86400)                                     # période suivante
    compteurs(s, 18 * GO, 0)
    avancer(s, 60)
    d.mesurer()
    d.verifier_forfait()
    verifier("A59-03", sans_forcer == (False, False) and "réseau local compris" in txt80[0] and force is True
             and reste_eteinte is False and d.eco_actif() is True,
             "économie auto à 80 % : sans effet sur eth0 tant qu'elle n'est pas forcée (l'alerte dit la portée) ; une fois "
             "par période ; éteinte à la main, elle reste éteinte jusqu'à la période suivante",
             (sans_forcer, txt80[:1], force, reste_eteinte, d.eco_actif()))

    # A59-04 : sortie de l'économie : prochaine vérification dans quelques minutes
    s, node, al = nouveau()
    h = node.hub
    mj, tele = preparer_maj(h)
    h.donnees.regler({"eco": True})
    mj.verifier()
    loin = mj.prochaine - s.m
    h.donnees.regler({"eco": False})
    verifier("A59-04", loin > 20 * 3600 and 60 <= mj.prochaine - s.m <= 600,
             "sortie de l'économie : la vérification des mises à jour repart dans 2 à 10 min (pas 24 h)",
             (round(loin / 3600, 1), round(mj.prochaine - s.m)))

    # A59-05 : début de mode dans le futur
    s, node, al = nouveau()
    h = node.hub
    h.modes.agir({"mode": "cinema"})
    st_ = dict(node.state.get("mode"))
    st_["debut"] = int(s.t) + 10 * 365 * 86400
    node.state.d["mode"] = st_
    e_ = h.modes.etat()
    h.modes.tick()
    verifier("A59-05", e_["debut"] == int(s.t) and node.state.get("mode")["debut"] == int(s.t)
             and h.modes.status()["notifs_jusqua"] == int(s.t) + MO.NOTIFS_S,
             "début de mode dans le futur : compté pour maintenant, et réécrit ainsi")

    # A59-06 : noms d'interface
    verifier("A59-06", [x for x in (".", "..", ".eth0", "eth0", "wlan0", "a/b", "eth0\n") if DO.RE_IFACE.fullmatch(x)] == ["eth0", "wlan0"],
             "RE_IFACE : ni « . », ni « .. », ni nom commençant par un point")

    # A59-07 : réglage touché à la main pendant le mode, même revenu à la valeur posée : pas restauré
    s, node, al = nouveau(t=heure(2027, 3, 10, 14, 0))
    h = node.hub
    h.musique.agir({"action": "regler", "allumee": True})
    h.modes.agir({"mode": "nuit"})
    h.musique.agir({"action": "regler", "allumee": True})
    h.musique.agir({"action": "regler", "allumee": False})
    h.modes.tick()
    persiste = h.modes.etat()["touches"]
    out = h.modes.agir({"mode": "normal"})
    verifier("A59-07", persiste == ["musique"] and out["remis"] == [] and h.musique.reglages()["allumee"] is False,
             "musique rallumée puis recoupée à la main pendant Nuit : notée « touchée », pas rallumée au retour", (persiste, out["remis"]))

    # A59-08 : changer le jour de remise ne rejoue pas les alertes
    s, node, al = nouveau(t=heure(2027, 3, 20, 9, 0))
    h = node.hub
    d = h.donnees
    d.mesurer()
    d.regler({"forfait_go": 10})
    compteurs(s, 9 * GO, 0)
    avancer(s, 60)
    d.mesurer()
    d.verifier_forfait()
    n1 = len([a for a in al if a["type"] == "donnees"])
    for i in range(6):
        d.regler({"jour": 1 if i % 2 else 15})
        avancer(s, 61)
        d.mesurer()
        d.verifier_forfait()
    verifier("A59-08", n1 == 1 and len([a for a in al if a["type"] == "donnees"]) == 1,
             "jour de remise changé 6 fois, toujours au-dessus de 80 % : l'alerte ne repart pas", n1)

    # A59-09 : listes fixes seulement sur GET /api/mode
    snap = h.snapshot(node.status())
    complet = h.modes.status(complet=True)
    verifier("A59-09", "modes" not in snap["mode"] and "durees" not in snap["mode"] and len(complet["modes"]) >= 4   # 1.0.63 : 6 modes
             and complet["durees"] == ["1h", "3h", "7h"], "/api/etat sans les listes fixes ; GET /api/mode les donne")

    # A59-11 : changer() prend le verrou de Donnees
    s, node, al = nouveau()
    h = node.hub
    fini = []
    h.donnees.lock.acquire()
    fil = threading.Thread(target=lambda: fini.append(h.modes.changer("absent")))
    fil.start()
    fil.join(0.5)
    bloque = not fini
    h.donnees.lock.release()
    fil.join(5)
    verifier("A59-11", bloque and fini and h.economie(), "changement de mode : attend le verrou de Donnees avant d'en lire et "
             "d'en écrire les réglages")

    # ================================================================================ 6. accès par niveau, visiteurs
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
    node4.hub.fan.hottest = 50.0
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
        http("POST", "/api/auth/pin", {"pin": "482915"}, ECRAN)
        anon = [http("GET", "/api/donnees")[0], http("POST", "/api/donnees", {"eco": True})[0],
                http("GET", "/api/mode")[0], http("POST", "/api/mode", {"mode": "nuit"})[0]]
        verifier("H1", all(c == 401 for c in anon) and node4.hub.modes.actif() == "normal",
                 "anonyme : lecture et actions refusées", anon)
        c1, r1 = http("POST", "/api/mode", {"mode": "cinema", "duree": "3h"}, ECRAN)
        c2, r2 = http("POST", "/api/donnees", {"forfait_go": 50, "jour": 12}, ECRAN)
        c3, r3 = http("GET", "/api/donnees", entetes=ECRAN)
        e4 = http("GET", "/api/etat", entetes=ECRAN)[1]
        verifier("H2", c1 == 200 and r1["actif"] == "cinema" and 3 * 3600 - 30 <= r1["reste_s"] <= 3 * 3600 and c2 == 200
                 and r2["forfait"] == {"go": 50, "jour": 12} and c3 == 200 and len(r3["inventaire"]) >= 10
                 and e4["mode"]["actif"] == "cinema" and e4["donnees"]["forfait"]["go"] == 50
                 and e4["affichage"]["nuit"]["en_cours"] is True,
                 "écran de la tour (code PIN choisi) : mode et forfait sans code ; /api/etat porte « mode » et « donnees »",
                 (c1, c2, c3))
        c, r = http("POST", "/api/auth/connexion", {"pin": "482915"}, ECRAN)
        PIN = {"X-YDZ-Jeton": r.get("jeton", "")}
        c5, _ = http("POST", "/api/mode", {"mode": "normal"}, PIN)
        c6, r6 = http("POST", "/api/mode", {"mode": "<script>"}, PIN)
        verifier("H3", c5 == 200 and node4.hub.modes.actif() == "normal" and c6 == 400 and "<script>" not in json.dumps(r6),
                 "avec le code : changement permis ; mode farfelu refusé sans écho", (c5, c6))
        lignes = [x.get("texte") for x in node4.hub.activite.liste(20)]
        verifier("H4", "Mode Cinéma" in lignes and "Mode normal" in lignes, "journal : libellés fixes", lignes[:4])
        node4.hub.modes.changer("absent")
        pub = json.dumps(visiteur.etat_public(node4.hub), ensure_ascii=False)
        verifier("H5", not any(x in pub for x in ("donnees", "forfait", "absent", "mode", "eco", "eth0")),
                 "espace visiteurs : ni le mode, ni les données, ni le forfait")
    finally:
        srv.shutdown()
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

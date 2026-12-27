#!/usr/bin/env python3
"""Régression 1.0.72 — la scène, le jeu et la progression (ydz/scene.py), l'apparence des agents, l'effacement d'un souvenir.

    python3 securite/regression/1.0.72-scene.py [dossier src]

Démon simulé EN MÉMOIRE (horloge fausse, faux modèle, port libre de 127.0.0.1), jamais ydzd --sim. Sections :
  D rien par défaut, rien au repos ;  C le chat ;  R records ;  E échéances et rappels ;  M migration et mission d'équipe ;  P progression ;
  B bulletin ;  A année ;  G agents et mémoire ;  F fichier abîmé, disque plein ;  N niveaux d'accès, Invités, jeton Siri, pair.
"""
import datetime
import json
import os
import re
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
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True
TMP = tempfile.mkdtemp(prefix="ydz-1072-")

from ydz import agents as AG             # noqa: E402
from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import majydz                   # noqa: E402
from ydz import mondes                   # noqa: E402
from ydz import notifs as NO             # noqa: E402
from ydz import photos                   # noqa: E402
from ydz import rapport as R             # noqa: E402
from ydz import sauvegarde               # noqa: E402
from ydz import scene as SC              # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import ROUTES, Node        # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

majydz.DOSSIER, sauvegarde.DOSSIER_TMP, photos.DOSSIER, mondes.DOSSIER = (TMP + x for x in ("/maj", "/sv", "/photos", "/mondes"))
visiteur.DOSSIER_PUBLIC = TMP + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = TMP + "/public/etat.json", TMP + "/public/config.json"
F, PIN, J = SC.FICHIER, "482915", 86400
LOCAL = {"local": True, "client": "essai"}
echecs, bons = [], [0]


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, "" if ok or detail == "" else " — " + str(detail)[:1400]), flush=True)
    if ok:
        bons[0] += 1
    else:
        echecs.append(ident)


def heure(a, mo, j, h=12, mi=0):
    return float(time.mktime((a, mo, j, h, mi, 0, 0, 0, -1)))


def nouveau(t=None, fichiers=None):
    s = SimSystem("forge", SRC)
    s.t, s.m = t or heure(2026, 12, 9), 5000.0
    s.now, s.monotonic = (lambda: s.t), (lambda: s.m)
    s.ecrits = []
    s.files.update(fichiers or {})
    s.files["@date:" + SC.MACHINE] = int(heure(2025, 9, 14))
    vraie = s.write
    s.write = lambda p, d, mode=None: (s.ecrits.append((p, mode)), vraie(p, d, mode))[1]
    n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), SRC, sync_tasks=True)
    n.s, n.local.open, n.dits = s, False, []
    h = n.hub
    n.sc = h.scene
    h.notifs.reglages()
    h.relais.append(n.dits.append)
    # un mois de décembre commencé à l'heure, sans rien de compté
    h.rapport.d["courant"].update(R.nouveau_mois(R.mois_de(s.t), R.debut_mois(R.mois_de(s.t))))
    h.rapport.d["mois"].clear()
    h.rapport.d["semaines"].clear()
    return n


def avance(n, sec, tick=True):
    n.s.t += sec
    n.s.m += sec
    if tick:
        n.sc.tick()


def post(q, /, **b):
    q.sc.debit.vus.clear()
    return q.dispatch("POST", "/api/scene", {}, b, dict(LOCAL))


def code(q, /, **b):
    return post(q, **b)[0]


def deux_temps(q, chemin, b):
    """1.0.73 : ce qui efface tout se demande en deux requêtes (ydz/bons.py). La première DOIT être refusée (428) sans rien effacer, la seconde
    présente le bon : son code est rendu. Un effacement en un seul geste rend « un seul geste » : l'essai échoue."""
    avant = json.dumps([q.hub.agents.memoire_status(True), lire(q)[1].get("records")], sort_keys=True, default=str)
    c, r = q.dispatch("POST", chemin, {}, b, dict(LOCAL))
    if c != 428 or json.dumps([q.hub.agents.memoire_status(True), lire(q)[1].get("records")], sort_keys=True, default=str) != avant:
        return "un seul geste" if c == 200 else c
    return q.dispatch("POST", chemin, {}, b, dict(LOCAL, bon=r["bon"]))[0]


def lire(n, x="", **q):
    return n.dispatch("GET", "/api/scene" + x, q, None, dict(LOCAL))


def iso(n, jours=0):
    return (datetime.date.fromtimestamp(n.s.t) + datetime.timedelta(days=jours)).isoformat()


def crit(n, t, niveau="crit", type_="temperature"):
    with n.hub.journal_alertes.lock:
        n.hub.journal_alertes.lignes.append({"t": int(t), "type": type_, "niveau": niveau, "texte": "x"})
    n.sc._crit = n.sc._cache = None


def scenes(n):
    return [p for p, _ in n.s.ecrits if p == F]


def disque(n):
    return json.loads(n.s.files[F])


def tout():
    # ============================================================================================ D. rien par défaut, rien au repos
    n = nouveau()
    st = lire(n)[1]
    verifier("D1", st["reglages"]["decor"] == "auto" and st["reglages"]["bulletin_notifier"] is False and st["rappels"] is False and st["records"] == {}
             and st["echeances"] == [] and st["chat"]["affection"] == 0 and st["chat"]["accessoire"] == "", "au départ : décor du jour, aucune notification, rien de porté", st)
    types = n.hub.notifs.reglages()["types"]
    avant = {t[0]: t[3] for t in NO.TYPES if t[0] not in ("echeance", "bulletin")}
    verifier("D2", types["echeance"] is False and all(types[k] == v for k, v in avant.items()), "rappels de missions éteints ; les autres types inchangés", types)
    n.s.ecrits.clear()
    for _ in range(3 * 24 * 60):
        avance(n, 60)
    lire(n), lire(n, "/bulletin"), lire(n, "/annee"), n.sc.resume()
    verifier("D3", not scenes(n) and F not in n.s.files and not [d for d in n.dits if d["type"] in ("echeance", "bulletin")], "trois jours sans rien toucher : aucune écriture de scene.json, aucune notification", scenes(n))
    post(n, action="echeance", tache="x" * 160, date=iso(n, 3))
    n.sc.d["chat"].update(a=100.0, max=100, acc="couronne", panier="etoiles")
    b = n.hub.snapshot(n.status())["scene"]              # le bloc réellement PUBLIÉ (A72-14)
    long = len(json.dumps(b, ensure_ascii=False, separators=(",", ":")).encode())
    verifier("D4", long <= 300 and set(b) == set(n.sc.resume()) and "x" * 20 not in json.dumps(b), "bloc « scene » : %d octets (300 au plus), sans le texte des missions" % long, b)
    verifier("D5", lire(n)[1]["reglages"]["anniversaire"] == {"date": "2025-09-14", "estimee": True} and code(n, action="regler", fete="2024-02-29") == 200
             and lire(n)[1]["reglages"]["anniversaire"] == {"date": "2024-02-29", "estimee": False}, "anniversaire : la date d'installation, dite estimée, puis celle qu'on donne")

    # ============================================================================================ C. le chat
    n = nouveau()
    n.s.ecrits.clear()
    for _ in range(30):
        post(n, action="caresse", n=3)
    c = lire(n)[1]["chat"]
    verifier("C1", c["affection"] == 4 and c["caresses_reste"] == 0 and not scenes(n), "90 caresses : 4 comptent, et rien n'est écrit tout de suite", (c, scenes(n)))
    avance(n, 599), avance(n, 60)
    a = len(scenes(n))
    for _ in range(30):
        avance(n, 60)
    verifier("C2", a == 1 and len(scenes(n)) == 1 and (F, 0o600) in n.s.ecrits, "les caresses s'écrivent en une fois, 10 minutes après, en 0600", scenes(n))
    r = [code(n, action="gamelle"), code(n, action="gamelle")]
    avance(n, 4 * 3600)
    r += [code(n, action="gamelle"), code(n, action="gamelle")]
    avance(n, 4 * 3600)
    r += [code(n, action="gamelle")]
    avance(n, J)
    r += [code(n, action="gamelle")]
    verifier("C3", r[:4] == [200, 409, 200, 409] and r[5] == 200, "gamelle : 4 h d'écart, deux par jour, une neuve le lendemain", r)
    n = nouveau()
    n.sc.d["chat"].update(a=50.0, max=50, t=int(n.s.t))
    r = [code(n, action="chat", accessoire=x) for x in ("bonnet", "chapeau", "couronne", "<img>", None, 3, ["bonnet"])] + [code(n, action="chat", panier=x) for x in ("etoiles", "royal", "grelot")]
    verifier("C4", r == [200, 409, 409, 400, 400, 400, 400, 200, 409, 400] and disque(n)["chat"]["acc"] == "bonnet", "accessoires : liste fermée, et seulement ce qui est débloqué", r)
    avance(n, 40 * J)
    c = lire(n)[1]["chat"]
    verifier("C5", 5 <= c["affection"] <= 12 and c["max"] == 50 and c["accessoire"] == "bonnet" and code(n, action="chat", accessoire="bandana") == 200, "40 jours sans venir : il s'éloigne (-1 par jour calme), mais garde tout ce qu'il a gagné", c)
    crit(n, n.s.t - 3 * J), crit(n, n.s.t - 2 * J)
    n.sc.d["chat"].update(a=50.0, t=int(n.s.t - 5 * J))
    verifier("C6", lire(n)[1]["chat"]["affection"] == 43, "un jour d'alerte critique ne donne pas son point (50 - 2 × 5 + 3)", lire(n)[1]["chat"])
    n.sc.d["chat"].update(a=99.0, t=int(n.s.t) + 9 * J)
    verifier("C7", lire(n)[1]["chat"]["affection"] <= 100, "horloge qui recule : toujours entre 0 et 100")
    r = [code(n, action="caresse", n=x) for x in (0, 21, -1, 1.5, True, "3", None)] + [code(n, action=x) for x in ("inconnue", "status", "__init__", None, 3, ["gamelle"])] + [code(n, action="gamelle", plus=1), code(n)]
    verifier("C8", set(r) == {400}, "nombres hors bornes, actions inconnues, champs en trop : 400", r)

    # A72-06 : l'horloge de la tour saute (avance d'un an le temps d'une caresse, puis revient ; recule d'un an)
    def saut(q, sec):
        q.s.t += sec
        q.sc.tick()
    n = nouveau()
    n.sc.d["chat"].update(a=80.0, max=80, t=int(n.s.t))
    r = []
    for sec in (365 * J, -365 * J, -365 * J, 365 * J, 90 * J, -90 * J):
        saut(n, sec)
        code(n, action="caresse")
        r.append(lire(n)[1]["chat"]["affection"])
    code(n, action="gamelle")
    avance(n, 5 * 3600)
    verifier("C9", min(r) >= 80 and code(n, action="gamelle") == 200, "horloge qui saute d'un an, dans un sens ou dans l'autre : l'affection reste, la gamelle suivante aussi", r)
    avance(n, 10 * J)
    verifier("C10", 70 <= lire(n)[1]["chat"]["affection"] <= 82, "le temps qui passe vraiment compte toujours (dix jours)", lire(n)[1]["chat"]["affection"])
    n.sc.d["chat"].update(a=80.0, t=int(n.s.t))
    code(n, action="chat", accessoire="grelot")
    m = nouveau(n.s.t + 400 * J, {F: n.s.files[F]})
    verifier("C11", 45 <= lire(m)[1]["chat"]["affection"] <= 80, "démarrage avec une heure fausse d'un an : trente jours d'absence au plus sont comptés", lire(m)[1]["chat"]["affection"])
    # A72-14 : les écritures d'une journée de jeu
    n = nouveau(heure(2026, 12, 9, 8))
    partie = dict(action="record", jeu="2048", score=12000, tuile=1024, coups=700, duree_s=600)
    n.s.ecrits.clear()
    for k in range(12 * 30):
        post(n, action="caresse"), post(n, action="gamelle"), post(n, **partie), post(n, action="record", jeu="paires", paires=6, coups=9, duree_s=30), post(n, action="record", jeu="morpion", niveau="facile", serie=2, duree_s=30)
        avance(n, 60), avance(n, 60)
    verifier("C12", len(scenes(n)) <= 7, "douze heures à jouer sans arrêt : %d écritures de scene.json (deux gamelles, trois records, les caresses groupées ; un record égalé n'écrit rien)" % len(scenes(n)))
    n = nouveau(heure(2026, 12, 9, 8))
    n.s.ecrits.clear()
    for k in range(4):
        post(n, action="caresse"), avance(n, 60)
    a = len(scenes(n))
    for _ in range(30):
        avance(n, 60)
    verifier("C13", a == 0 and len(scenes(n)) == 1, "quatre caresses en quatre minutes : une seule écriture, plus tard", (a, len(scenes(n))))

    # ============================================================================================ R. records
    n = nouveau()
    bon = dict(action="record", jeu="2048", score=12000, tuile=1024, coups=700, duree_s=600)
    faux = [dict(bon, **x) for x in ({"score": 3_999_996}, {"score": 12001}, {"score": 10 ** 9}, {"tuile": 1000}, {"tuile": 262144}, {"coups": 10}, {"coups": 199_000, "duree_s": 80000}, {"duree_s": 5}, {"duree_s": 0}, {"score": 4},
                                     {"score": True}, {"tuile": "1024"}, {"score": 12000.0}, {"duree_s": None}, {"duree_s": -5}, {"duree_s": 10 ** 9})]
    faux += [dict(action="record", jeu="paires", **x) for x in ({"paires": 8, "coups": 7, "duree_s": 40}, {"paires": 7, "coups": 9, "duree_s": 40}, {"paires": 8, "coups": 9, "duree_s": 1}, {"paires": True, "coups": 9, "duree_s": 9})]
    faux += [dict(action="record", jeu="morpion", **x) for x in ({"niveau": "difficile", "serie": 3, "duree_s": 60}, {"niveau": "facile", "serie": 1000, "duree_s": 9000}, {"niveau": "facile", "serie": 30, "duree_s": 5}, {"niveau": [], "serie": 1, "duree_s": 5})]
    faux += [dict(action="record", jeu=x, score=4) for x in ("pong", None, {}, "__class__")]
    r = [code(n, **x) for x in faux]
    verifier("R1", set(r) == {400} and F not in n.s.files, "%d records impossibles ou hostiles : refusés, rien d'écrit" % len(faux), r)
    # de vraies parties, jouées ici au hasard, sont toujours acceptées
    import random
    alea, refuses, tuiles = random.Random(72), 0, set()
    for _ in range(150):
        g, score, coups = [0] * 16, 0, 0

        def semer():
            g[alea.choice([i for i in range(16) if not g[i]])] = 2 if alea.random() < 0.9 else 4
        semer(), semer()
        while True:
            for sens in alea.sample(range(4), 4) if alea.random() < 0.2 else (0, 2, 1, 3):
                neuf, pts = [0] * 16, 0
                for k in range(4):
                    cases = [k * 4 + i if sens == 0 else k * 4 + 3 - i if sens == 1 else i * 4 + k if sens == 2 else (3 - i) * 4 + k for i in range(4)]
                    lig, out, i = [g[c] for c in cases if g[c]], [], 0
                    while i < len(lig):
                        if i + 1 < len(lig) and lig[i] == lig[i + 1]:
                            out.append(2 * lig[i])
                            pts += 2 * lig[i]
                            i += 1
                        else:
                            out.append(lig[i])
                        i += 1
                    for c, v in zip(cases, out):
                        neuf[c] = v
                if neuf != g:
                    break
            else:
                break
            g[:], score, coups = neuf, score + pts, coups + 1
            semer()
            if SC.plausible("2048", {"score": score, "tuile": max(g), "coups": coups, "duree_s": coups // 10 + 1}) is None and score:
                refuses += 1
        tuiles.add(max(g))
    verifier("R2", not refuses and max(tuiles) >= 256, "150 vraies parties de 2048, à chaque coup : jamais refusées (tuiles atteintes : %s)" % sorted(tuiles), refuses)
    r1, r2, r3 = post(n, **bon), post(n, **dict(bon, score=11000)), post(n, **dict(bon, score=14000, coups=800))
    k = len(scenes(n))
    post(n, **dict(bon, score=11000))
    verifier("R3", [r1[1]["texte"], r2[1]["texte"], r3[1]["texte"]] == ["Nouveau record !", None, "Nouveau record !"] and disque(n)["records"]["2048"]["m"]["score"] == 14000 and len(scenes(n)) == k,
             "un record n'est écrit que s'il bat l'ancien", (r1[1]["texte"], r2[1]["texte"], r3[1]["texte"]))
    post(n, action="record", jeu="paires", paires=6, coups=9, duree_s=30), post(n, action="record", jeu="paires", paires=6, coups=9, duree_s=25), post(n, action="record", jeu="paires", paires=6, coups=12, duree_s=20)
    verifier("R4", disque(n)["records"]["paires"]["6"]["duree_s"] == 25 and deux_temps(n, "/api/scene", {"action": "records_effacer"}) == 200 and disque(n)["records"] == {}, "paires : le moins d'essais, puis le plus vite ; tout s'efface")

    r = [post(n, action="record", jeu="2048", score=16000, tuile=1024, coups=900, duree_s=90000), post(n, action="record", jeu="morpion", niveau="normal", serie=4, duree_s=400000)]
    verifier("R5", [x[0] for x in r] == [200, 200] and disque(n)["records"]["2048"]["m"]["duree_s"] == 86400, "page restée ouverte plus de 24 h : un vrai record est gardé (durée bornée)", [x[0] for x in r])

    # ============================================================================================ E. échéances
    n = nouveau(heure(2026, 12, 9, 12))
    r = [code(n, action="echeance", tache=t, date=d) for t, d in (("", iso(n)), ("  ", iso(n)), ("a" * 161, iso(n)), (None, iso(n)), (3, iso(n)), ("ok", None), ("ok", "demain"), ("ok", "2026-02-30"), ("ok", iso(n, -1)), ("ok", iso(n, 367)), ("ok", "2026-12-09T00"), ("ok", 20261209))]
    verifier("E1", set(r) == {400} and F not in n.s.files, "titre vide ou trop long, date absente, passée, lointaine ou inexistante : refusés", r)
    x = post(n, action="echeance", tache="Trier <b>les\x00 photos</b>\u202e ; $(reboot)\n`id`", date=iso(n, 1))
    e = x[1]["echeances"][0]
    verifier("E2", x[0] == 200 and "\x00" not in e["tache"] and "\u202e" not in e["tache"] and "\n" not in e["tache"] and e["jours"] == 1 and not any("reboot" in str(c) for c in getattr(n.s, "commandes", [])), "texte hostile : gardé comme du texte, nettoyé, jamais une commande", e)
    i = e["id"]
    r = [code(n, action="echeance_faite", id=v, faite=True) for v in ("zzzzzzzz", "../../etc", None, 3, "00000000")] + [code(n, action="echeance_faite", id=i, faite=1)]
    verifier("E3", r == [400, 400, 400, 400, 404, 400], "identifiant étranger : 400 ou 404", r)
    codes = [code(n, action="echeance", tache="m%d" % k, date=iso(n, 5)) for k in range(25)]
    verifier("E4", codes.count(200) == 19 and codes.count(409) == 6, "vingt missions à faire au plus", codes)
    n = nouveau(heure(2026, 12, 9, 12))
    i = post(n, action="echeance", tache="Trier les photos", date=iso(n, 2))[1]["echeances"][0]["id"]
    ech = lambda: [d for d in n.dits if d["type"] == "echeance"]          # noqa: E731
    for _ in range(4 * 24 * 60):
        avance(n, 60)
    verifier("E5", not ech(), "rappels éteints (départ) : ni la veille ni le jour même", ech())
    s_ = lire(n)[1]["echeances"][0]
    verifier("E6", s_["jours"] == -2 and not s_["faite"], "date passée : « en retard » de deux jours, rien d'autre ne se passe", s_)
    n = nouveau(heure(2026, 12, 9, 12))
    n.hub.notifs.regler({"types": {"echeance": True}})
    for t in ("Trier les photos", "Changer la pile"):
        i = post(n, action="echeance", tache=t, date="2026-12-11")[1]["echeances"][-1]["id"]
    quand = []
    for _ in range(4 * 24 * 60):
        k = len(ech())
        avance(n, 60)
        if len(ech()) > k:
            quand.append(time.strftime("%d %H:%M", time.localtime(n.s.t)))
    l = ech()
    verifier("E7", quand == ["10 18:00", "11 09:00"] and "Trier les photos" in l[0]["texte_envoi"] and "Changer la pile" in l[0]["texte_envoi"], "allumés : la veille à 18 h et le jour même à 9 h, un seul envoi pour toutes", (quand, [a["texte_envoi"] for a in l]))
    n2 = nouveau(heure(2026, 12, 9, 12))
    n2.hub.notifs.regler({"types": {"echeance": True}})
    i = post(n2, action="echeance", tache="Une seule fois", date="2026-12-10")[1]["echeances"][0]["id"]
    n2.s.t = heure(2026, 12, 9, 18, 1)
    n2.sc.tick()
    n3 = nouveau(heure(2026, 12, 9, 18, 30), {F: n2.s.files[F]})
    n3.hub.notifs.regler({"types": {"echeance": True}})
    n3.sc.tick()
    n4 = nouveau(heure(2026, 12, 9, 22, 30))
    n4.hub.notifs.regler({"types": {"echeance": True}})
    post(n4, action="echeance", tache="Trop tard", date="2026-12-10"), n4.sc.tick()
    f_ = lambda q: [d for d in q.dits if d["type"] == "echeance"]         # noqa: E731
    verifier("E8", len(f_(n2)) == 1 and not f_(n3) and not f_(n4), "redémarrage après l'envoi : pas de doublon ; tour allumée trop tard (plus de 3 h) : rien", (len(f_(n2)), len(f_(n3)), len(f_(n4))))
    post(n2, action="echeance_faite", id=i, faite=True)
    n2.s.t = heure(2026, 12, 10, 9, 1)
    n2.sc.tick()
    a = [code(n2, action="echeance_faite", id=i, faite=False), code(n2, action="echeance_supprimer", id=i), code(n2, action="echeance_supprimer", id=i)]
    verifier("E9", len(f_(n2)) == 1 and a == [200, 200, 404], "mission faite : plus de rappel ; rouverte, supprimée", a)
    b_ = [NO.Limiteur().budget({"type": x, "niveau": "info"}) if hasattr(NO, "Limiteur") else x for x in ("echeance", "bulletin")]
    verifier("E10", b_ == ["echeance", "bulletin"], "chacun a son propre budget d'envois : ils ne prennent la place d'aucune alerte", b_)

    # ============================================================================================ M. migration, mission d'équipe
    n = nouveau()
    ids = [a["id"] for a in n.hub.agents.roster()]
    ag = n.hub.agents
    ag.memoriser(ids[0], "Est-ce que tout va bien ?", "Oui.", "termine"), ag.memoriser(None, "Fais le point", "Tout va bien.", "termine")
    prog = {"jours": ["lun"], "heure": "08:00"}
    n.state.set("agents_essai", prog)
    fiches = [dict(a) for a in ag.roster()]
    fiches[0].update(nom="Un nom bien plus long que seize", couleur="#123456")
    for a in fiches:
        a.pop("bureau", None)
    n.state.set("agents", fiches)
    for _ in range(20):
        avance(n, 60, False)
        n.tick()
    memoire, etat = json.dumps(n.state.get("agents_memoire"), sort_keys=True), n.s.files["/var/lib/ydz/etat.json"]
    m = nouveau(n.s.t, {"/var/lib/ydz/etat.json": etat})
    lire(m), lire(m, "/bulletin"), m.sc.tick()
    eq = m.hub.agents.roster()
    verifier("M1", json.dumps(m.state.get("agents_memoire"), sort_keys=True) == memoire and len(m.hub.agents.memoire_status(True)["equipe"]) == 1 and eq[0]["nom"] == fiches[0]["nom"] and eq[0]["couleur"] == "#123456"
             and [a["id"] for a in eq] == ids and m.state.get("agents_essai") == prog, "état d'avant (nom long, autre couleur, sans bureau, mémoire) : gardé tel quel", [a["nom"] for a in eq])

    class Modele:
        def __init__(self, r):
            self.r = r

        def interroger(self, messages, reglages):
            if isinstance(self.r, Exception):
                raise self.r
            return self.r
    lancer = m.hub.agents.lancer_mission
    rep = ["La tour va bien, aucune alerte en cours."]
    m.hub.agents.lancer_mission = lambda t, **k: lancer(t, cerveau=Modele(rep[0]), **k)
    i = post(m, action="echeance", tache="Fais le point complet", date=iso(m, 1))[1]["echeances"][0]["id"]
    c0 = code(m, action="echeance_lancer", id=i)
    fin = time.time() + 6
    while time.time() < fin and not lire(m)[1]["echeances"][0]["faite"]:
        time.sleep(0.02)
    e = lire(m)[1]["echeances"][0]
    pub = m.hub.agents.mission_publique()
    verifier("M2", c0 == 200 and e["faite"] and "aucune alerte" in e["resultat"] and pub["echeance"] == e["date"] and "_echeance" not in pub, "confiée à l'équipe : faite toute seule, avec la réponse ; la date est publiée, pas l'identifiant", (c0, e, pub))
    verifier("M3", code(m, action="echeance_lancer", id=i) == 409, "une mission faite ne se relance pas")
    m2 = nouveau()
    l2 = m2.hub.agents.lancer_mission
    m2.hub.agents.lancer_mission = lambda t, **k: l2(t, cerveau=Modele(RuntimeError("panne")), **k)
    i = post(m2, action="echeance", tache="Fais le point complet", date=iso(m2, 1))[1]["echeances"][0]["id"]
    post(m2, action="echeance_lancer", id=i)
    time.sleep(0.6)
    verifier("M4", not lire(m2)[1]["echeances"][0]["faite"], "le modèle ne répond pas : la mission reste à faire", (m2.hub.agents.mission_publique() or {}).get("etat"))

    # ============================================================================================ P. progression
    n = nouveau(heure(2026, 12, 21, 12))
    rp = n.hub.rapport
    rp.d["courant"].update(vu_s=20 * J, sauvegardes_ok=20, maj_ydz=2, missions=3, taches_agents=5)
    p = n.sc.progression(True)
    verifier("P1", p["points"] == 20 + 40 + 40 + 20 + 6 + 5 and p["niveau"] == SC.niveau_de(131)[0] == 2 and p["calme"] == 20, "points : jours, jours calmes, sauvegardes, mises à jour, missions, tâches", p)
    crit(n, heure(2026, 12, 15, 9)), crit(n, heure(2026, 12, 15, 11))
    q = n.sc.progression(True)
    verifier("P2", q["points"] == p["points"] - 2 and q["calme"] == 6 and q["calme_depuis"], "deux alertes le même jour : un seul jour calme de moins ; la série repart de ce jour", q)
    verifier("P3", [SC.niveau_de(x)[0] for x in (0, 49, 50, 149, 150, 2250, 10 ** 9)] == [1, 1, 2, 2, 3, 10, 99] and all(0 <= b_ < c_ for _, b_, c_ in map(SC.niveau_de, range(0, 200000, 77))), "paliers des niveaux, bornés à 99")
    # quatorze mois passent : rapport.py oublie les plus vieux, le total ne baisse jamais
    n = nouveau(heure(2026, 1, 15))
    rp, vus, ecr = n.hub.rapport, [], []
    for k in range(16):
        a, mo = 2026 + (k // 12), k % 12 + 1
        cle = "%04d-%02d" % (a, mo)
        if k:
            prec = dict(rp.d["courant"], donnees_o=None, forfait_go=None)
            rp.d["mois"][prec["mois"]] = prec
            for v in sorted(rp.d["mois"])[:-13]:
                del rp.d["mois"][v]
        rp.d["courant"] = dict(rp.d["courant"], **R.nouveau_mois(cle, R.debut_mois(cle)))
        rp.d["courant"].update(vu_s=14 * J, sauvegardes_ok=10)
        n.s.t = heure(a, mo, 15)
        n.s.m += 30 * J
        x = len(scenes(n))
        for _ in range(3):
            avance(n, 60)
        ecr.append(len(scenes(n)) - x)
        vus.append(n.sc.progression(True)["points"])
    verifier("P4", vus == sorted(vus) and vus[-1] == 62 * 16 and max(ecr) <= 1 and disque(n)["points"]["n"] > 0, "seize mois : le total ne perd rien quand rapport.py oublie ; une écriture par mois au plus", (vus, ecr))
    m = nouveau(n.s.t, {F: n.s.files[F]})
    m.hub.rapport.d.update(courant=dict(rp.d["courant"]), mois={k: dict(v) for k, v in rp.d["mois"].items()})
    verifier("P5", m.sc.progression(True)["points"] == vus[-1], "le même total après un redémarrage (aucun mois compté deux fois)", (m.sc.progression(True)["points"], vus[-1]))

    # ============================================================================================ B. bulletin
    n = nouveau(heure(2026, 12, 21, 18, 50))
    n.hub.rapport.d["courant"]["debut"] = int(heure(2026, 12, 18, 9))
    b18 = lire(n, "/bulletin")[1]
    avance(n, 1200)
    b19 = lire(n, "/bulletin")[1]
    ids = [a["id"] for a in n.hub.agents.roster()]
    verifier("B1", b18["jour"] == "2026-12-20" and b19["jour"] == "2026-12-21" and [p["id"] for p in b19["phrases"]] == ids[:6] and all(5 < len(p["texte"]) < 200 for p in b19["phrases"]), "l'édition du jour paraît à 19 h ; une phrase par agent", b19)
    verifier("B2", b19["jours"] == ["2026-12-21", "2026-12-20", "2026-12-19", "2026-12-18"] and lire(n, "/bulletin")[1]["phrases"] == b19["phrases"], "jamais avant le début de la tour ; la même édition, relue, dit la même chose", b19["jours"])
    r = [lire(n, "/bulletin", jour=x)[0] for x in ("2026-12-10", "2026-12-22", "../../etc/passwd", "", "2026-12-20")]
    verifier("B3", r[:3] == [404] * 3 and r[4] == 200, "jour hors de la semaine ou hostile : 404", r)
    crit(n, n.s.t - 3600)
    verifier("B4", any("critique" in p["texte"] and p["sujet"] == "alertes" for p in lire(n, "/bulletin")[1]["phrases"]), "une alerte critique dans la journée est dite, jamais « rien à signaler »", lire(n, "/bulletin")[1]["phrases"])
    # fusion de la 1.0.71 : une ligne marquée (écrite par une allée ou venue du téléphone) ne ressort nulle part
    def dit(q):
        q.sc._crit = q.sc._cache = None
        q.sc.progression(True)
        return json.dumps([lire(q, "/bulletin")[1]["phrases"], q.sc.progression(True), lire(q, "/annee")[1], q.sc.resume()], sort_keys=True, ensure_ascii=False)
    m = nouveau(heure(2026, 12, 21, 20))
    sans = dit(m)
    with m.hub.journal_alertes.lock:
        for ty, niv in (("temperature", "crit"), ("app", "crit"), ("sauvegarde", "warn"), ("nouvel_appareil", "info"), ("routine", "info"), ("mode", "info")):
            m.hub.journal_alertes.lignes.append({"t": int(m.s.t) - 7200, "type": ty, "niveau": niv, "texte": "Ton téléphone est parti", "m": 1})
    m.state.set("presence_etat", {"present": False, "depuis": int(m.s.t) - 7200})
    avec = dit(m)
    crit(m, m.s.t - 7200)
    verifier("B7", avec == sans and "léphone" not in avec and dit(m) != sans, "bulletin, niveau, séries, récap et état : identiques avec six lignes marquées « présence » ; une ligne ordinaire, elle, compte")
    bul = lambda q: [d for d in q.dits if d["type"] == "bulletin"]        # noqa: E731
    post(n, action="regler", bulletin_notifier=True)
    avance(n, 60)
    juste = len(bul(n))
    for _ in range(2 * 24 * 60):
        avance(n, 60)
    verifier("B5", juste == 0 and len(bul(n)) == 2 and all(time.localtime(d["heure"])[3:5] == (19, 0) for d in bul(n)), "allumé : une notification à 19 h chaque soir, pas celle déjà parue", (juste, [time.strftime("%d %H:%M", time.localtime(d["heure"])) for d in bul(n)]))
    q = "".join(p["texte"] for p in b19["phrases"])
    verifier("B6", not n.s.__dict__.get("requetes") and "None" not in q and "%" not in q.replace(" %", ""), "phrases toutes faites, sans trou")

    # ============================================================================================ A. année
    a = lire(n, "/annee")[1]
    verifier("A1", a["annee"] == 2026 and a["mois"] == 1 and any("18 décembre" in x for x in a["manque"]) and a["octets"] is None, "récap : ce que la tour sait, et ce qui manque dit franchement", a)
    r = [lire(n, "/annee", annee=x)[0] for x in ("2025", "2020", "2027", "x", "9" * 40, "٢٠٢٦")]
    verifier("A2", r[0] == 200 and set(r[1:]) == {404}, "autre année, texte : 404", r)

    # ============================================================================================ G. agents, mémoire
    n = nouveau()
    ag = n.hub.agents
    while len(ag.roster()) < 4:
        ag.creer("Recrue")
    ids = [x["id"] for x in ag.roster()]
    pa = lambda **b: n.dispatch("POST", "/api/agents", {}, dict(b, action="apparence"), dict(LOCAL))      # noqa: E731
    r = [pa(id=ids[0], **x)[0] for x in ({"nom": ""}, {"nom": "a" * 17}, {"nom": 3}, {"nom": "\x00\u202e"}, {"couleur": "red"}, {"couleur": "#5aa9e6;}"}, {"couleur": 3}, {"place": 6}, {"place": -1}, {"place": True}, {"place": "1"}, {"origine": False}, {"origine": True, "nom": "x"}, {"perso": 1})]
    r2 = [pa(id=x, nom="Tourni")[0] for x in ("inconnu", None, "../x")]
    verifier("G1", set(r) == {400} and set(r2) == {404}, "nom de 1 à 16 caractères, douze couleurs, six bureaux : le reste est refusé", (r, r2))
    x = pa(id=ids[0], nom="  Capitaine\n Tour ", couleur="#F6C445", place=2)
    pl = AG.places_bureaux(ag.roster())
    verifier("G2", x[0] == 200 and ag.roster()[0]["nom"] == "Capitaine Tour" and pl == [2, 1, 0, 3], "renommé, recoloré ; le bureau était pris : ils échangent", (x[1], pl))
    zalgo = pa(id=ids[1], nom="a" + "\u0301" * 15)
    accents = [pa(id=ids[1], nom=x)[0] and ag.roster()[1]["nom"] for x in ("e\u0301" * 16, "\u0301\u0301", "Zoé", "Zoe\u0301", "x\u0323\u0307y")]
    ag.configurer(ids[3], {"nom": "o" + "\u0308" * 20})
    verifier("G6", zalgo[0] == 200 and accents[0] == "é" * 16 and accents[2:4] == ["Zoé", "Zoé"] and not any(re.search("[\u0300-\u036f]{2}", x) for x in accents[1:] + [zalgo[1]["equipe"][1]["nom"] if "equipe" in zalgo[1] else "", ag.roster()[3]["nom"]]) and len(ag.roster()[3]["nom"]) <= 2, "un accent au plus par lettre, dans toutes les façons de nommer un agent", (accents, ag.roster()[3]["nom"]))
    pa(id=ids[0], origine=True)
    a0 = ag.roster()[0]
    verifier("G3", a0["nom"] == AG.NOMS_DEFAUT[0] and AG.places_bureaux(ag.roster()) == [0, 1, 2, 3] and a0["id"] == ids[0], "« Remettre d'origine » : nom, couleur et bureau de départ, le même agent", a0)
    # un seul souvenir (« quand ») : un geste ; toute une mémoire : deux
    eff = lambda **b: (n.dispatch("POST", "/api/agents", {}, dict(b, action="memoire_effacer"), dict(LOCAL))[0] if "quand" in b else deux_temps(n, "/api/agents", dict(b, action="memoire_effacer")))    # noqa: E731
    for k in range(3):
        ag.memoriser(ids[0], "Question %d" % k, "Réponse numéro %d." % k, "termine")
        n.s.t += 60
    ag.memoriser(None, "Mission", "Réponse.", "termine")
    mem = ag.memoire_status(True)
    q = mem["agents"][ids[0]][1]["quand"]
    r = [eff(id=ids[0], quand=q), eff(id=ids[0], quand=q), eff(id=ids[0], quand="x"), eff(tout=True, quand=q), eff(equipe=True, quand=mem["equipe"][0]["quand"])]
    apres = ag.memoire_status(True)
    verifier("G4", r == [200, 404, 400, 400, 200] and [e["tache"] for e in apres["agents"][ids[0]]] == ["Question 2", "Question 0"] and not apres["equipe"], "un seul souvenir oublié, les autres restent", (r, apres))
    verifier("G5", eff(tout=True) == 200 and not ag.memoire_status(True)["agents"], "tout oublier marche comme avant")

    # ============================================================================================ F. fichier abîmé, disque plein
    abimes = ["", "{", "[]", "null", "[" * 5000, json.dumps({"chat": [], "records": 3, "echeances": {}, "points": "x", "reglages": None}),
              json.dumps({"chat": {"a": 1e9, "t": -3, "max": "x", "acc": "couronne", "panier": ["x"], "soin": {"j": "x", "c": 99}}, "records": {"2048": {"m": {"score": 10 ** 9}}, "x": 1}, "points": {"mois": "2026-99x", "n": -5},
                          "echeances": [None, {"id": "x"}, {"id": "0123abcd", "tache": "a", "date": "2026-13-45"}, {"id": "0123abcd", "tache": "Bonne", "date": "2026-12-12", "dit": "<x>", "faite": "oui"}], "reglages": {"decor": "../x", "avril": 0, "fete": 3, "bulletin_notifier": 1}, "edition": 5})]
    ok = []
    for t in abimes:
        n = nouveau(None, {F: t})
        g = lire(n)
        ok.append(g[0] == 200 and g[1]["reglages"]["decor"] == "auto" and g[1]["reglages"]["bulletin_notifier"] is False and g[1]["chat"]["accessoire"] == "" and g[1]["records"] == {} and code(n, action="gamelle") == 200)
    verifier("F1", all(ok) and len(g[1]["echeances"]) == 1 and g[1]["echeances"][0]["tache"] == "Bonne", "fichier vide, coupé ou absurde : chaque champ abîmé reprend sa valeur de départ, le reste est gardé", (ok, g[1]["echeances"]))
    n = nouveau()
    post(n, action="echeance", tache="Avant", date=iso(n, 1))
    ecrire = n.s.write

    def plein(p, d, mode=None):
        if p == F:
            raise OSError(28, "No space left on device")
        return ecrire(p, d, mode)
    n.s.write = plein
    i = lire(n)[1]["echeances"][0]["id"]
    r = [code(n, action="echeance", tache="Perdue", date=iso(n, 1)), code(n, action="gamelle"), code(n, action="regler", decor="hiver"), code(n, action="echeance_faite", id=i, faite=True), code(n, action="echeance_supprimer", id=i), code(n, **bon)]
    g = lire(n)[1]
    verifier("F2", set(r) == {507} and len(g["echeances"]) == 1 and not g["echeances"][0]["faite"] and g["reglages"]["decor"] == "auto" and g["chat"]["affection"] == 0 and g["records"] == {}, "disque plein : c'est dit (507), et rien n'est cru enregistré", (r, g["echeances"]))
    n.hub.notifs.regler({"types": {"echeance": True}})
    n.s.t = heure(2026, 12, 9, 18, 5)
    for _ in range(5):
        avance(n, 60)
    verifier("F3", not [d for d in n.dits if d["type"] == "echeance"], "disque plein à l'heure d'un rappel : pas d'envoi en boucle")
    n = nouveau()
    n.sc.debit.vus.clear()
    vus = [n.dispatch("POST", "/api/scene", {}, {"action": "caresse"}, dict(LOCAL))[0] for _ in range(200)]
    verifier("F4", 429 in vus and vus[0] == 200, "trop de demandes à la fois : freinées (429)", (vus.count(200), vus.count(429)))
    lignes = lambda: len(n.hub.activite.liste(500)["lignes"] if isinstance(n.hub.activite.liste(500), dict) else n.hub.activite.liste(500))      # noqa: E731
    k = lignes()
    for _ in range(10):
        avance(n, 60)
        post(n, action="gamelle"), post(n, action="chat", accessoire=""), post(n, action="caresse"), post(n, **bon)
    joue = lignes() - k
    post(n, action="regler", decor="hiver")
    verifier("F5", joue == 0 and lignes() == k + 1, "quarante demandes de jeu : pas une ligne au journal d'activité (un réglage : une ligne)", (joue, lignes() - k))

    # ============================================================================================ N. niveaux d'accès
    n = nouveau()
    s, h = n.s, n.hub
    s.now, s.monotonic = time.time, time.monotonic
    niveaux = {(m_, rx.pattern.strip("^$")): (a_, hb) for m_, rx, a_, hb, _ in ROUTES}
    mes = {k: v for k, v in niveaux.items() if "scene" in k[1]}
    verifier("N1", mes == {("GET", "/api/scene"): ("lecture", True), ("POST", "/api/scene"): ("action", True), ("GET", "/api/scene/bulletin"): ("lecture", True), ("GET", "/api/scene/annee"): ("lecture", True)}, "quatre routes, chacune avec son niveau", mes)
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        port = k.getsockname()[1]
    srv = serve(n, port, os.path.join(SRC, "ui"), host="127.0.0.1", tries=1)

    def http(m, route, corps=None, en=None):
        n.sc.debit.vus.clear()
        rq = urllib.request.Request("http://127.0.0.1:%d%s" % (port, route), method=m, data=None if corps is None else json.dumps(corps).encode(), headers=dict(en or {}, **{"Content-Type": "application/json"}))
        try:
            with urllib.request.urlopen(rq, timeout=20) as r_:
                return r_.status, json.loads(r_.read().decode() or "{}")
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read().decode() or "{}")
    ecran = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
    http("POST", "/api/auth/pin", {"pin": PIN}, ecran)
    session = {"Authorization": "Bearer " + http("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
    perms = [p[0] for p in __import__("ydz.raccourcis", fromlist=["x"]).PERMISSIONS if p[0] != "agents"]
    jeton = {"Authorization": "Bearer " + h.raccourcis.creer({"nom": "n", "permissions": perms})["jeton"]}
    routes = [("GET", "/api/scene", None), ("GET", "/api/scene/bulletin", None), ("GET", "/api/scene/annee", None), ("POST", "/api/scene", {"action": "caresse"}), ("POST", "/api/scene", {"action": "regler", "decor": "hiver"})]
    r = {nom: [http(m_, x, c_, en)[0] for m_, x, c_ in routes] for nom, en in (("rien", None), ("siri", jeton), ("relais", dict(ecran, **{"X-Forwarded-For": "192.168.1.77"})), ("session", session), ("écran", ecran))}
    verifier("N2", r["rien"] == r["siri"] == r["relais"] == [401] * 5 and r["session"] == r["écran"] == [200] * 5, "sans session, jeton Siri (toutes permissions), relais : refusés ; téléphone connecté et écran : permis", r)
    x = http("POST", "/api/scene", {"action": "caresse"}, dict(session, Origin="http://mechant.example"))
    verifier("N3", x[0] in (401, 403), "demande venue d'un autre site : refusée", x)
    # A72-01 : un vrai Pi du labo, qui connaît la clé de la tour et signe juste, par le vrai chemin HTTP
    cle, aid = n.state.get("cle_tour"), h.agents.roster()[0]["id"]
    n.hub.agents.memoriser(aid, "Souvenir", "Réponse gardée.", "termine")
    visees = routes + [("GET", "/api/agents", None), ("POST", "/api/agents", {"action": "apparence", "id": aid, "nom": "Pirate"}), ("POST", "/api/agents", {"action": "memoire_effacer", "tout": True}), ("GET", "/api/etat", None)]
    p = []
    for m_, x, c_ in visees:
        brut = b"" if c_ is None else json.dumps(c_).encode()
        p.append(http(m_, x, c_, {"X-YDZ-Sig": authmod.sig_header(cle, m_, n.name, x, time.time(), brut)})[0])
    juste = authmod.verify_sig(cle, authmod.sig_header(cle, "GET", n.name, "/api/scene", time.time()), "GET", n.name, "/api/scene", b"", time.time(), None) if cle else False
    verifier("N4", bool(cle) and p == [401] * len(visees) and h.agents.roster()[0]["nom"] != "Pirate" and h.agents.memoire_status(True)["agents"], "Pi du labo, signature valide, en vrai HTTP : 401 partout, agents compris ; rien n'a changé", (p, juste))
    # seconde barrière : même si le hub lisait un jour cette signature
    p = [n._dispatch(m_, x, {}, c_ or {}, {"sig": True, "client": "x"}) for m_, x, c_ in visees[:-1]]
    verifier("N8", all(x[0] == 403 and x[1]["code"] == "pairs" for x in p), "contexte signé fabriqué : check_access refuse l'équipe d'agents et la scène", [x[0] for x in p])
    pub = json.dumps(visiteur.etat_public(h), ensure_ascii=False)
    verifier("N5", not any(k_ in pub for k_ in ("scene", "affection", "echeance", "bulletin", "decor")), "page des visiteurs : rien de nouveau", pub[:300])
    http("POST", "/api/scene", {"action": "echeance", "tache": "Cadeau surprise", "date": datetime.date.today().isoformat()}, session)
    n.hub.agents.memoriser(h.agents.roster()[0]["id"], "Secret", "Réponse secrète", "termine")
    h.minecraft.etat = {"en_ligne": True, "joueurs": 1, "max": 10, "noms": ["Pixel_31"]}
    n.hub.agents.modifier(aid, {"bureau": {"decor": "Photo de famille"}}) if hasattr(n.hub.agents, "modifier") else n.hub.agents.configurer(aid, {"bureau": {"decor": "Photo de famille"}})
    http("POST", "/api/agents", {"action": "apparence", "id": aid, "place": 3}, session)
    http("POST", "/api/invites", {"duree": "2h"}, session)
    r = [http(m_, x, c_, ecran)[0] for m_, x, c_ in routes]
    r.append(http("POST", "/api/agents", {"action": "apparence", "id": h.agents.roster()[0]["id"], "nom": "X"}, ecran)[0])
    e = http("GET", "/api/etat", None, ecran)[1]
    verifier("N6", set(r) == {403} and set(e["scene"]) == {"chat", "decor", "avril", "invites"} and set(e["scene"]["chat"]) == {"o", "n"} and "Pixel_31" not in json.dumps(e) and "Cadeau" not in json.dumps(e) and "famille" not in json.dumps(e) and e["agents"]["equipe"][0]["bureau"] == {"place": 3}
             and "ecr" not in str(e.get("minecraft")),
             "mode Invités à l'écran : routes refusées ; l'état n'a que le décor et le chat, ni pseudos, ni missions, ni séries", (r, e.get("scene")))
    r = [http(m_, x, c_, session)[0] for m_, x, c_ in routes]
    verifier("N7", r == [200] * 5, "pendant ce temps, le téléphone connecté garde tout", r)
    h.arreter() if hasattr(h, "arreter") else n.sc.arreter()
    srv.shutdown() if hasattr(srv, "shutdown") else None


try:
    tout()
finally:
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)
print("\n%s" % ("%d échec(s) : %s" % (len(echecs), ", ".join(echecs)) if echecs else "Tout est bon (%d)." % bons[0]), flush=True)
os._exit(1 if echecs else 0)

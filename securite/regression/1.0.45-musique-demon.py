#!/usr/bin/env python3
"""Régression 1.0.45 — « musique de la tour » côté démon (ydz/musique.py, route /api/musique).

    python3 securite/regression/1.0.45-musique-demon.py [dossier src]        (par défaut : src/ du dépôt)

Le VRAI démon (Node + serveur HTTP) tourne dans ce processus, en simulation (fichiers système en mémoire), sur
127.0.0.1:8796, avec la confiance locale FERMÉE (comme sur la tour : il faut le jeton). Trois clients :
  - l'écran de la tour : jeton dérivé du kiosque (X-YDZ-Local) ou cookie obtenu par billet ;
  - un téléphone : session ouverte par le code PIN (Authorization: Bearer) ;
  - la CLI root : jeton maître (elle n'est PAS l'écran).
Aucune commande n'est lancée, aucun fichier n'est écrit sur cette machine.
"""
import json
import os
import socket
import sys
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True

from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import musique as MU            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

PORT = 8796
B = "http://127.0.0.1:%d" % PORT
ETAT = "/var/lib/ydz/etat.json"
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail else ""))
    if not ok:
        echecs.append(ident)


class Compteur(SimSystem):
    """Compte les écritures de l'état de la tour (etat.json)."""
    ecritures = 0

    def write(self, path, data, mode=None):
        if path == ETAT:
            Compteur.ecritures += 1
        return SimSystem.write(self, path, data, mode)


def demon(fichiers=None, port=PORT):
    s = Compteur("forge", SRC)
    if fichiers:
        s.files.update(fichiers)
    conf = config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n"))
    node = Node(s, conf, SRC)
    node.local.open = False
    srv = serve(node, port, os.path.join(SRC, "ui"), host="127.0.0.1", tries=1) if port else None
    return s, node, srv


def http(methode, chemin, corps=None, entetes=None, brut=None):
    donnees = brut if brut is not None else (json.dumps(corps).encode() if corps is not None else None)
    req = urllib.request.Request(B + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


s, node, srv = demon()
assert srv, "port %d indisponible" % PORT
ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}
COOKIE_ECRAN = {"Cookie": "%s=%s" % (authmod.LocalToken.COOKIE, node.local.cookie_valeur)}
RACINE = {"X-YDZ-Local": s.files[authmod.LocalToken.FILE].strip()}
node.hub.auth.set_pin("482915")
jeton = http("POST", "/api/auth/connexion", {"pin": "482915"})[1].get("jeton")
TEL = {"Authorization": "Bearer %s" % jeton}
mus = node.hub.musique

try:
    # ---------------------------------------------------------------------------------------- 1. qui est qui
    a_ecran = http("GET", "/api/auth", entetes=ECRAN)[1]
    a_cookie = http("GET", "/api/auth", entetes=COOKIE_ECRAN)[1]
    a_tel = http("GET", "/api/auth", entetes=TEL)[1]
    a_root = http("GET", "/api/auth", entetes=RACINE)[1]
    node.local.open = True                                    # la simulation « ouverte » : 127.0.0.1 cru sans jeton
    a_ouvert = http("GET", "/api/auth")[1]
    node.local.open = False
    verifier("Q1", a_ecran.get("ecran") is True and a_cookie.get("ecran") is True,
             "/api/auth : l'écran de la tour (jeton du kiosque ou cookie par billet) est reconnu")
    verifier("Q2", a_tel.get("ecran") is False and a_root.get("ecran") is False and a_ouvert.get("ecran") is False
             and a_ouvert.get("local") is True,
             "un téléphone, la CLI root et 127.0.0.1 en simulation ouverte ne sont JAMAIS l'écran",
             (a_tel.get("ecran"), a_root.get("ecran"), a_ouvert.get("ecran")))
    code_relais = http("GET", "/api/auth", entetes=dict(ECRAN, **{"X-Forwarded-For": "100.64.0.2"}))[1].get("ecran")
    verifier("Q3", code_relais is False, "jeton de l'écran passé par un relais (Tailscale) : pas l'écran")

    # ---------------------------------------------------------------------------------------- 2. accès
    c1 = http("GET", "/api/musique")[0]
    c2 = http("POST", "/api/musique", {"action": "regler", "allumee": True})[0]
    c3 = http("POST", "/api/musique", {"action": "regler", "allumee": True}, {"Authorization": "Bearer faux"})[0]
    verifier("A1", c1 in (401, 403) and c2 in (401, 403) and c3 in (401, 403) and mus.reglages()["allumee"] is False,
             "sans authentification (ou jeton de session faux) : lecture et commande refusées, rien ne change", (c1, c2, c3))

    # ---------------------------------------------------------------------------------------- 3. entrées hostiles
    avant_ecr, avant_st = Compteur.ecritures, mus.status()
    hostiles = [
        {}, {"action": "x"}, {"action": ["regler"]}, {"action": None}, {"action": "regler"},
        {"action": "regler", "volume": True}, {"action": "regler", "volume": False}, {"action": "regler", "volume": 101},
        {"action": "regler", "volume": -1}, {"action": "regler", "volume": 50.0}, {"action": "regler", "volume": 50.5},
        {"action": "regler", "volume": "50"}, {"action": "regler", "volume": None}, {"action": "regler", "volume": 10 ** 30},
        {"action": "regler", "volume": [50]}, {"action": "regler", "allumee": "true"}, {"action": "regler", "allumee": 1},
        {"action": "regler", "allumee": None}, {"action": "regler", "allumee": True, "volume": 200},
        {"action": "regler", "volume": 5, "titre": "x"}, {"action": "regler", "volume": 5, "url": "http://x"},
        {"action": "suivant", "morceau": 3}, {"action": "choisir"}, {"action": "choisir", "morceau": 30},
        {"action": "choisir", "morceau": -1}, {"action": "choisir", "morceau": True}, {"action": "choisir", "morceau": 3.0},
        {"action": "choisir", "morceau": "3"}, {"action": "choisir", "morceau": "x" * 60000},
        {"action": "rapport", "joue": "oui"}, {"action": "rapport", "joue": 1}, {"action": "rapport"},
        {"action": "rapport", "joue": True, "numero": 30}, {"action": "rapport", "joue": True, "numero": True},
        {"action": "rapport", "joue": True, "numero": 2.0}, {"action": "rapport", "joue": True, "numero": "Velours"},
        {"action": "rapport", "joue": True, "numero": 3, "titre": "<script>"},
    ]
    codes = [http("POST", "/api/musique", h, ECRAN)[0] for h in hostiles]
    bruts = [b'{"action":"regler","volume":NaN}', b'{"action":"regler","volume":Infinity}', b'{"action":"regler","volume":-Infinity}',
             b'{"action":"regler","volume":1e400}', b'{"action":"choisir","morceau":1e2}', b"[1,2]", b'"regler"', b"[" * 50000,
             b'{"action":"regler","volume":5', b'{"action":"regler","allumee":true,"action":"x"}']
    codes += [http("POST", "/api/musique", entetes=ECRAN, brut=x)[0] for x in bruts]
    gros = http("POST", "/api/musique", entetes=ECRAN, brut=json.dumps({"action": "regler", "volume": 5, "x": "y" * 70000}).encode())[0]
    verifier("H1", all(c == 400 for c in codes), "%d corps hostiles (types, bornes, NaN/Infinity, booléens, chaînes géantes, "
             "champs en trop, JSON cassé) : tous refusés (400)" % len(codes), [c for c in codes if c != 400])
    verifier("H2", gros == 413, "corps énorme (70 Ko) : refusé avant lecture (413)", gros)
    apres_st = mus.status()
    verifier("H3", Compteur.ecritures == avant_ecr and {k: apres_st[k] for k in ("allumee", "volume", "seq", "commande", "joue", "numero")}
             == {k: avant_st[k] for k in ("allumee", "volume", "seq", "commande", "joue", "numero")},
             "aucun effet : ni écriture disque, ni changement d'état, ni commande")

    # ---------------------------------------------------------------------------------------- 4. rapport : l'écran seul
    r_tel = http("POST", "/api/musique", {"action": "rapport", "joue": True, "numero": 4}, TEL)
    r_root = http("POST", "/api/musique", {"action": "rapport", "joue": True, "numero": 4}, RACINE)
    verifier("R1", r_tel[0] == 403 and r_tel[1].get("code") == "ecran" and r_root[0] == 403 and mus.status()["joue"] is False,
             "« rapport » refusé au téléphone et à la CLI root (403), sans effet", (r_tel[0], r_root[0]))
    av = Compteur.ecritures
    r_ec = http("POST", "/api/musique", {"action": "rapport", "joue": True, "numero": 4}, ECRAN)
    r_ck = http("POST", "/api/musique", {"action": "rapport", "joue": False, "numero": None}, COOKIE_ECRAN)
    verifier("R2", r_ec[0] == 200 and r_ck[0] == 200 and r_ck[1]["joue"] is False and r_ck[1]["numero"] is None
             and r_ck[1]["rapport_il_y_a_s"] == 0 and Compteur.ecritures == av,
             "l'écran rapporte (jeton ou cookie) ; un rapport n'écrit jamais sur le disque", (r_ec[0], r_ck[0]))

    # ---------------------------------------------------------------------------------------- 5. réglages, /api/etat, disque
    av = Compteur.ecritures
    r = http("POST", "/api/musique", {"action": "regler", "allumee": True, "volume": 55}, TEL)
    une = Compteur.ecritures - av
    e = http("GET", "/api/etat", entetes=TEL)[1].get("musique") or {}
    verifier("E1", r[0] == 200 and e.get("allumee") is True and e.get("volume") == 55 and "seq" in e and "id" in e
             and une == 1,
             "téléphone (session PIN, sans preuve forte) : réglage accepté, une écriture, visible dans /api/etat", (r[0], e))
    av = Compteur.ecritures
    for _ in range(5):
        http("POST", "/api/musique", {"action": "regler", "allumee": True, "volume": 55}, TEL)
        http("POST", "/api/musique", {"action": "regler", "volume": 55}, ECRAN)
    verifier("E2", Compteur.ecritures == av, "rien ne change : aucune écriture disque (10 envois identiques)", Compteur.ecritures - av)
    # 1.0.74 : « liste » (la playlist à suivre : identifiant, numéros, jamais son nom) et « pl » (une révision) ; sans playlist : None et 0
    verifier("E3", set(e) == {"allumee", "volume", "id", "seq", "commande", "joue", "numero", "rapport_il_y_a_s", "morceaux", "auto", "pause_alerte", "liste", "pl"}
             and all(not isinstance(v, str) or k == "id" for k, v in e.items()) and e["liste"] is None and e["pl"] == 0,
             "l'état publié ne contient aucune chaîne venue d'un client (le titre se déduit du numéro)", sorted(e))

    # ---------------------------------------------------------------------------------------- 6. séquence des commandes
    s0 = mus.status()["seq"]
    r1 = http("POST", "/api/musique", {"action": "suivant"}, TEL)[1]
    r2 = http("POST", "/api/musique", {"action": "choisir", "morceau": 7}, ECRAN)[1]
    http("POST", "/api/musique", {"action": "choisir", "morceau": 70}, TEL)
    r3 = mus.status()
    verifier("S1", r1["seq"] == s0 + 1 and r1["commande"] == {"type": "suivant"} and r2["seq"] == s0 + 2
             and r2["commande"] == {"type": "choisir", "morceau": 7} and r3["seq"] == s0 + 2,
             "chaque commande avance la séquence d'un pas ; une commande refusée ne la touche pas", (r1["seq"], r2["seq"], r3["seq"]))
    http("POST", "/api/musique", {"action": "regler", "allumee": False}, TEL)
    r4 = http("POST", "/api/musique", {"action": "suivant"}, TEL)[1]
    verifier("S2", r4["allumee"] is True, "« suivant » (ou « choisir ») rallume la musique, comme sur l'appareil")
    id_avant = mus.id
    mus.seq = MU.SEQ_MAX - 1
    a = http("POST", "/api/musique", {"action": "suivant"}, TEL)[1]
    b = http("POST", "/api/musique", {"action": "suivant"}, TEL)[1]
    c = http("POST", "/api/musique", {"action": "suivant"}, TEL)[1]
    verifier("S3", a["seq"] == MU.SEQ_MAX and a["id"] == id_avant and b["seq"] == 1 and b["id"] != id_avant and c["seq"] == 2
             and c["id"] == b["id"], "à la borne (2^31-1) : nouvel id et la séquence repart à 1 — jamais de débordement",
             (a["seq"], b["seq"], c["seq"]))
    vus = set()
    for _ in range(200):
        x = http("POST", "/api/musique", {"action": "suivant"}, TEL)[1]
        vus.add((x["id"], x["seq"]))
    verifier("S4", len(vus) == 200, "200 commandes : 200 couples (id, seq) différents (la séquence ne régresse jamais)")

    # ---------------------------------------------------------------------------------------- journal d'activité
    ajoutees = []
    vrai_ajouter = node.hub.activite.ajouter
    node.hub.activite.ajouter = lambda e: (ajoutees.append(e), vrai_ajouter(e))[1]
    for _ in range(3):
        http("POST", "/api/musique", {"action": "rapport", "joue": True, "numero": 1}, ECRAN)
    pendant_rapports = len(ajoutees)
    http("POST", "/api/musique", {"action": "regler", "allumee": False}, TEL)
    node.hub.activite.ajouter = vrai_ajouter
    toutes = [x for x in node.hub.activite.liste(2000, "tout") if x.get("route") == "/api/musique"]
    verifier("J1", pendant_rapports == 0 and [e.get("texte") for e in ajoutees] == ["Musique de la tour : pause"]
             and all(x["texte"].startswith("Musique de la tour") for x in toutes),
             "journal d'activité : commandes notées « Musique de la tour : … », les rapports de l'écran jamais",
             (pendant_rapports, [e.get("texte") for e in ajoutees], sorted({x["texte"] for x in toutes if not x["texte"].startswith("Musique de la tour")})[:3]))

    # ---------------------------------------------------------------------------------------- 7. redémarrage du démon
    http("POST", "/api/musique", {"action": "regler", "allumee": True, "volume": 63}, TEL)
    http("POST", "/api/musique", {"action": "rapport", "joue": True, "numero": 9}, ECRAN)
    fichiers = {ETAT: s.files[ETAT]}
    _, node2, _ = demon(fichiers, port=None)
    st2 = node2.hub.musique.status()
    verifier("P1", st2["allumee"] is True and st2["volume"] == 63, "après redémarrage : allumée et volume gardés", st2)
    verifier("P2", st2["seq"] == 0 and st2["commande"] is None and st2["joue"] is False and st2["numero"] is None
             and st2["rapport_il_y_a_s"] is None and st2["id"] != mus.id,
             "… mais ni la commande, ni le rapport de l'écran (nouvel id : l'écran n'exécute aucune vieille commande)")
    st_corrompu = demon({ETAT: json.dumps({MU.CLE: {"allumee": "oui", "volume": 1000}})}, port=None)[1].hub.musique.status()
    verifier("P3", st_corrompu["allumee"] is False and st_corrompu["volume"] == MU.VOLUME_DEFAUT,
             "état sur disque trafiqué : valeurs par défaut")
finally:
    srv.shutdown()

print()
print("%d échec(s)%s" % (len(echecs), (" : " + ", ".join(echecs)) if echecs else ""))
sys.exit(1 if echecs else 0)

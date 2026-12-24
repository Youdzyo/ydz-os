#!/usr/bin/env python3
"""Régression 1.0.60 — cadre photo, rapport du mois, alerte « Code PIN ».

    python3 securite/regression/1.0.60-photos-rapport.py [dossier src]

Le démon simulé EN MÉMOIRE (horloge fausse : s.now = lambda: s.t, horloge monotone fausse aussi ; serveur HTTP sur un port
libre de 127.0.0.1, jamais ydzd --sim). Le dossier des photos est un vrai dossier temporaire (liens symboliques réels).
Vérifie :
  * photos, analyse : chaque type accepté (JPEG ligne de base et progressif, PNG, WebP avec et sans perte), EXIF retiré
    (position GPS, marque) et orientation gardée, refus de SVG, GIF (simple et animé), WebP animé, APNG, HEIC, JPEG sans
    perte, HTML déguisé en .jpg, fichier tronqué, CRC faux, dimensions énormes annoncées ; polyglotte JPEG+HTML nettoyé ;
  * photos, HTTP : accès anonyme 401 (403 sans code), écran seul avec code choisi (lecture oui, écriture non), session PIN,
    nom d'origine hostile ignoré (nom généré, droits 0700/0600), type servi d'après l'analyse, nosniff, inline, cache
    privé, CSP inchangée, corps trop gros refusé AVANT d'être lu, identifiant forgé et traversée de chemin, lien
    symbolique dans le dossier (jamais suivi), dossier remplacé par un lien, doublon, 501e photo, quota, disque presque
    plein, débit par client, espace visiteurs, journal, réglages du cadre ;
  * rapport : cumuls (alertes par niveau, sauvegardes, apps, agents, inconnus, température, fonctionnement), redémarrage
    et mise à jour détectés au démarrage, changement de mois (données 4G et part du forfait), 12 mois gardés, alerte
    unique le 1er à 09:00 (même après un redémarrage du démon), aperçu du 1er, écritures (au plus une par jour), état
    abîmé, budgets ;
  * code PIN : alerte au verrouillage, par canal et en clair, au plus une par quart d'heure, critique à la 3e en une
    heure, verrou de tout un canal, jamais retenue par le mode Cinéma, texte sans code ni adresse.
"""
import base64
import json
import os
import shutil
import socket
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zlib

os.environ["TZ"] = "Europe/Paris"
time.tzset()

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1060-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import photos as PH             # noqa: E402
from ydz import rapport as RA            # noqa: E402
from ydz import server as SV             # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.notifs import Limiteur, TYPES   # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

MJ.DOSSIER = os.path.join(TMP, "maj")
os.makedirs(MJ.DOSSIER)
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
PH.DOSSIER = os.path.join(TMP, "srv", "cadre-photo")
echecs = []
CONF = "noeuds=forge\nrole=forge\n"
BOOT = "/proc/sys/kernel/random/boot_id"
BOOT1 = "11111111-2222-4333-8444-555555555555"
BOOT2 = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
PIN = "482915"

# Petites images faites une fois (24 × 16) : EXIF avec marque, position GPS et orientation 6 ; progressif ; WebP avec
# EXIF ; WebP sans perte ; GIF animé ; WebP animé.
JPEG_EXIF = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/4QCuRXhpZgAATU0AKgAAAAgAAwEPAAIAAAAOAAAAMgESAAMAAAABAAYAAIglAAQAAAABAAAAQAAAAABN"
    "YXJxdWVTZWNyZXRlAAAEAAEAAgAAAAJOAAAAAAIABQAAAAMAAAB2AAMAAgAAAAJFAAAAAAQABQAAAAMAAACOAAAAAAAAACsAAAABAAAAJAAA"
    "AAEAAAARAAAAAQAAAAEAAAABAAAAGgAAAAEAAAAnAAAAAf/bAEMACgcHCAcGCggICAsKCgsOGBAODQ0OHRUWERgjHyUkIh8iISYrNy8mKTQp"
    "ISIwQTE0OTs+Pj4lLkRJQzxINz0+O//bAEMBCgsLDg0OHBAQHDsoIig7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7"
    "Ozs7Ozs7Ozs7O//AABEIABAAGAMBIgACEQEDEQH/xAAfAAABBQEBAQEBAQAAAAAAAAAAAQIDBAUGBwgJCgv/xAC1EAACAQMDAgQDBQUEBAAA"
    "AX0BAgMABBEFEiExQQYTUWEHInEUMoGRoQgjQrHBFVLR8CQzYnKCCQoWFxgZGiUmJygpKjQ1Njc4OTpDREVGR0hJSlNUVVZXWFlaY2RlZmdo"
    "aWpzdHV2d3h5eoOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4eLj5OXm5+jp6vHy8/T19vf4"
    "+fr/xAAfAQADAQEBAQEBAQEBAAAAAAAAAQIDBAUGBwgJCgv/xAC1EQACAQIEBAMEBwUEBAABAncAAQIDEQQFITEGEkFRB2FxEyIygQgUQpGh"
    "scEJIzNS8BVictEKFiQ04SXxFxgZGiYnKCkqNTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqCg4SFhoeIiYqSk5SVlpeY"
    "mZqio6Slpqeoqaqys7S1tre4ubrCw8TFxsfIycrS09TV1tfY2dri4+Tl5ufo6ery8/T19vf4+fr/2gAMAwEAAhEDEQA/AOKt9I6fLWnb6R0+"
    "Wumt9I6fLWnb6R0+WvoK2YeZ5mXZrtqczb6R0+Wiu5t9I6fLRXmzzDXc+3w+a+5uf//Z")
JPEG_PROG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAoHBwgHBgoICAgLCgoLDhgQDg0NDh0VFhEYIx8lJCIfIiEmKzcvJik0KSEiMEExNDk7Pj4+JS5E"
    "SUM8SDc9Pjv/2wBDAQoLCw4NDhwQEBw7KCIoOzs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozv/wgAR"
    "CAAQABgDASIAAhEBAxEB/8QAFgABAQEAAAAAAAAAAAAAAAAABQAE/8QAFQEBAQAAAAAAAAAAAAAAAAAABAX/2gAMAwEAAhADEAAAARNSemgU"
    "ydjXP//EABYQAAMAAAAAAAAAAAAAAAAAAAACA//aAAgBAQABBQJZCyFkLIWQsj//xAAXEQADAQAAAAAAAAAAAAAAAAAAAwQh/9oACAEDAQE/"
    "AZ6hdWH/xAAXEQADAQAAAAAAAAAAAAAAAAAAAQQC/9oACAECAQE/Ad0DoP/EABQQAQAAAAAAAAAAAAAAAAAAACD/2gAIAQEABj8CX//EABUQ"
    "AQEAAAAAAAAAAAAAAAAAAABh/9oACAEBAAE/IYooooov/9oADAMBAAIAAwAAABCXD//EABcRAQADAAAAAAAAAAAAAAAAAAAhMVH/2gAIAQMB"
    "AT8Qrlrf/8QAFxEBAAMAAAAAAAAAAAAAAAAAACExYf/aAAgBAgEBPxDRNb//xAAVEAEBAAAAAAAAAAAAAAAAAAAAMf/aAAgBAQABPxCJEiRI"
    "kT//2Q==")
WEBP_EXIF = base64.b64decode(
    "UklGRigBAABXRUJQVlA4WAoAAAAIAAAAFwAADwAAVlA4IFwAAAAQBACdASoYABAAPrVWoUsnJSMhsAgA4BaJbACdMoRwN5AAYIEVZlZ+UAD+"
    "8tl9gzck0nmLwl/4iaZsNJxHU5A6fNABLWsy8TxNinGWCetwI6vl4otYaW/veAAAAEVYSUamAAAATU0AKgAAAAgAAwEPAAIAAAAOAAAAMgES"
    "AAMAAAABAAYAAIglAAQAAAABAAAAQAAAAABNYXJxdWVTZWNyZXRlAAAEAAEAAgAAAAJOAAAAAAIABQAAAAMAAAB2AAMAAgAAAAJFAAAAAAQA"
    "BQAAAAMAAACOAAAAAAAAACsAAAABAAAAJAAAAAEAAAARAAAAAQAAAAEAAAABAAAAGgAAAAEAAAAnAAAAAQ==")
WEBP_LL = base64.b64decode(
    "UklGRi4AAABXRUJQVlA4TCIAAAAvF8ADALkyRPQ/dhHR/wCRtk0d3L/jwcNRGNqYAKoeqP8E")
GIF_ANIME = base64.b64decode(
    "R0lGODlhCAAIAIEAAP8AAAAAAAAAAAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQACgAAACwAAAAACAAIAAAIDwABCBxIsKDBgwgTKkwYEAAh"
    "+QQBCgABACwAAAAACAAIAIEA/wAAAAAAAAAAAAAIDwABCBxIsKDBgwgTKkwYEAA7")
WEBP_ANIME = base64.b64decode(
    "UklGRsoAAABXRUJQVlA4WAoAAAACAAAABwAABwAAQU5JTQYAAAAAAAAAAABBTk1GSgAAAAAAAAAAAAcAAAcAAGQAAAJWUDggMgAAADABAJ0B"
    "KggACAABQCYloAADcAD+8ut///mwP/bz/wR6Af//0uD//pcH//S4P/SkAAAAQU5NRkwAAAAAAAAAAAAHAAAHAABkAAAAVlA4IDQAAAA0AQCd"
    "ASoIAAgAAAAmJaAAA3AA/ukiH//3nz//ufP/+58/6M///yn7//I4//8jj/5QIAAA")


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-5s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""),
          flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h, mi, s=0):
    return float(time.mktime((a, mo, j, h, mi, s, 0, 0, -1)))


def nouveau(s=None, t=None, boot=BOOT1):
    """Un démon simulé. Avec `s` : le MÊME système (fichiers gardés) — c'est un redémarrage du démon."""
    if s is None:
        s = SimSystem("forge", BASE)
        s.t = heure(2027, 3, 10, 12, 0) if t is None else t
        s.m = 1000.0
        s.now = lambda: s.t
        s.monotonic = lambda: s.m
    s.files[BOOT] = boot + "\n"
    node = Node(s, config.Config(*config.parse_conf(CONF)), BASE)
    node.local.open = False
    node.hub.notifs.reglages()
    node.hub.fan.hottest = 52.0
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
        return vraie(path, *a, **k)
    s.write = ecrire
    return ecrits


def code(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except PH.ImageRefusee as e:
        return e.code


# --- images fabriquées ---------------------------------------------------------------------------------------------
def bloc_png(typ, d):
    return struct.pack(">I", len(d)) + typ + d + struct.pack(">I", zlib.crc32(typ + d) & 0xFFFFFFFF)


def png(l=6, h=4, avant=(), apres=(), ihdr=None, idat=True, graine=0):
    brut = b"".join(b"\x00" + b"".join(bytes(((x * 40 + graine) % 256, (y * 60 + (graine >> 8)) % 256, 90))
                                       for x in range(l)) for y in range(h))
    out = PH.PNG_SIG + bloc_png(b"IHDR", ihdr or struct.pack(">IIBBBBB", l, h, 8, 2, 0, 0, 0))
    for typ, d in avant:
        out += bloc_png(typ, d)
    if idat:
        out += bloc_png(b"IDAT", zlib.compress(brut))
    for typ, d in apres:
        out += bloc_png(typ, d)
    return out + bloc_png(b"IEND", b"")


def jpeg_avec_com(j, texte):
    return j[:2] + b"\xff\xfe" + struct.pack(">H", len(texte) + 2) + texte + j[2:]


def jpeg_sof(j, l, h, marqueur=None):
    i = next(i for i in range(2, len(j) - 1) if j[i] == 0xFF and j[i + 1] in (0xC0, 0xC1, 0xC2))
    b = bytearray(j)
    if marqueur:
        b[i + 1] = marqueur
    b[i + 5:i + 9] = struct.pack(">HH", h, l)
    return bytes(b)


SVG = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
HTML_JPG = b"<html><body><script>alert(document.cookie)</script></body></html>"
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 64
GIF_SIMPLE = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
POLY = jpeg_avec_com(JPEG_EXIF, b"<html><script>alert(1)</script>") + b"<html><script>alert(2)</script></html>"


try:
    # ================================================================================ 1. analyse des photos (sans réseau)
    a = PH.analyser(JPEG_EXIF)
    app1 = a["octets"][a["octets"].find(b"\xff\xe1") + 4:]
    verifier("P1", a["type"] == "jpeg" and a["ctype"] == "image/jpeg" and (a["largeur"], a["hauteur"]) == (16, 24)
             and a["orientation"] == 6 and b"MarqueSecrete" not in a["octets"] and b"\x88\x25" not in a["octets"]
             and PH.orientation_exif(app1) == 6 and a["octets"].endswith(b"\xff\xd9") and len(a["octets"]) < len(JPEG_EXIF),
             "JPEG : accepté ; EXIF retiré (marque, position GPS) ; orientation gardée seule ; dimensions affichées échangées",
             (a["largeur"], a["hauteur"], a["orientation"]))
    a = PH.analyser(JPEG_PROG)
    verifier("P2", a["type"] == "jpeg" and (a["largeur"], a["hauteur"]) == (24, 16) and a["orientation"] == 1,
             "JPEG progressif : accepté", (a["largeur"], a["hauteur"]))
    p = png(avant=[(b"tEXt", b"GPS\x0043.6047 N 1.4442 E"), (b"eXIf", b"MM\x00*" + b"\x00" * 8)],
            apres=[(b"iTXt", b"Lieu\x00\x00\x00\x00\x00chez moi")])
    a = PH.analyser(p + b"<html>apres IEND</html>")
    verifier("P3", a["type"] == "png" and (a["largeur"], a["hauteur"]) == (6, 4) and b"43.6047" not in a["octets"]
             and b"chez moi" not in a["octets"] and b"eXIf" not in a["octets"] and a["octets"].endswith(bloc_png(b"IEND", b""))
             and b"<html>" not in a["octets"],
             "PNG : accepté ; blocs de texte et EXIF retirés ; rien après IEND", len(a["octets"]))
    a = PH.analyser(WEBP_EXIF)
    o = a["octets"]
    verifier("P4", a["type"] == "webp" and (a["largeur"], a["hauteur"]) == (24, 16) and b"MarqueSecrete" not in o
             and b"EXIF" not in o and o[20] & 0x08 == 0 and struct.unpack("<I", o[4:8])[0] + 8 == len(o),
             "WebP avec perte : accepté ; bloc EXIF retiré, drapeau VP8X corrigé, taille RIFF juste", len(o))
    a = PH.analyser(WEBP_LL)
    verifier("P5", a["type"] == "webp" and (a["largeur"], a["hauteur"]) == (24, 16), "WebP sans perte : accepté")
    refus = {"svg": code(PH.analyser, SVG), "gif": code(PH.analyser, GIF_SIMPLE), "gif_anime": code(PH.analyser, GIF_ANIME),
             "webp_anime": code(PH.analyser, WEBP_ANIME), "html_jpg": code(PH.analyser, HTML_JPG),
             "heic": code(PH.analyser, HEIC), "apng": code(PH.analyser, png(avant=[(b"acTL", b"\x00\x00\x00\x02\x00\x00\x00\x00")])),
             "jpeg_sans_perte": code(PH.analyser, jpeg_sof(JPEG_PROG, 24, 16, 0xC3)), "vide": code(PH.analyser, b"")}
    verifier("P6", refus == {"svg": "type", "gif": "type", "gif_anime": "type", "webp_anime": "anime", "html_jpg": "type",
                             "heic": "type", "apng": "anime", "jpeg_sans_perte": "type", "vide": "vide"},
             "refus : SVG, GIF, GIF animé, WebP animé, HTML déguisé en .jpg, HEIC, APNG, JPEG sans perte", refus)
    tr = [code(PH.analyser, JPEG_EXIF[:len(JPEG_EXIF) // 2]), code(PH.analyser, JPEG_EXIF[:-2]),
          code(PH.analyser, png()[:-20]), code(PH.analyser, WEBP_EXIF[:60]), code(PH.analyser, png(idat=False))]
    verifier("P7", tr[:4] == ["tronque"] * 4 and tr[4] == "invalide", "fichier tronqué (JPEG coupé, sans fin, PNG, WebP) : refusé", tr)
    dims = [code(PH.analyser, png(ihdr=struct.pack(">IIBBBBB", 10000, 10000, 8, 2, 0, 0, 0))),
            code(PH.analyser, jpeg_sof(JPEG_PROG, 9000, 9000)), code(PH.analyser, jpeg_sof(JPEG_PROG, 60000, 1)),
            code(PH.analyser, png(ihdr=struct.pack(">IIBBBBB", 0, 4, 8, 2, 0, 0, 0))),
            code(PH.analyser, jpeg_sof(JPEG_PROG, 24, 0))]
    verifier("P8", dims == ["trop_de_pixels", "trop_de_pixels", "dimensions", "dimensions", "dimensions"],
             "dimensions énormes annoncées (100 et 81 mégapixels, 60000 de large), nulles : refusées sans décoder", dims)
    mauvais = bytearray(png())
    mauvais[40] ^= 0xFF
    verifier("P9", code(PH.analyser, bytes(mauvais)) == "invalide" and code(PH.analyser, b"x" * (PH.MAX_OCTETS + 1)) == "taille",
             "PNG à la somme de contrôle fausse ; plus de 12 Mo : refusés")
    a = PH.analyser(POLY)
    verifier("P10", a["type"] == "jpeg" and b"<script" not in a["octets"] and b"<html" not in a["octets"]
             and a["octets"].endswith(b"\xff\xd9"),
             "polyglotte JPEG+HTML : accepté comme JPEG, commentaire et données après la fin retirés")

    # ================================================================================ 2. photos par HTTP
    def port_libre():
        so = socket.socket()
        so.bind(("127.0.0.1", 0))
        p_ = so.getsockname()[1]
        so.close()
        return p_

    PORT = port_libre()
    B = "http://127.0.0.1:%d" % PORT
    s4, node4, al4 = nouveau()
    srv = serve(node4, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    ECRAN = {"X-YDZ-Local": s4.files[authmod.LocalToken.KIOSK_FILE].strip()}
    ph = node4.hub.photos

    def http(methode, chemin, corps=None, entetes=None, brut=None):
        donnees = brut if brut is not None else (json.dumps(corps).encode() if corps is not None else None)
        req = urllib.request.Request(B + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
        if corps is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=20) as rep:
                donnees = rep.read()
                return rep.status, (json.loads(donnees or b"{}") if "json" in rep.headers.get("Content-Type", "") else donnees), rep.headers
        except urllib.error.HTTPError as e_:
            d = e_.read()
            try:
                return e_.code, json.loads(d or b"{}"), e_.headers
            except ValueError:
                return e_.code, {}, e_.headers

    def envoi_brut(entetes, attendre=3.0):
        """En-têtes seuls (aucun octet de corps) : la réponse doit arriver sans que le corps soit lu."""
        so = socket.create_connection(("127.0.0.1", PORT), timeout=attendre)
        so.sendall(("POST /api/photos HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n%s\r\n" % (
            PORT, "".join("%s: %s\r\n" % kv for kv in entetes.items()))).encode())
        debut = time.monotonic()
        try:
            rep = so.recv(4096).decode("utf-8", "replace")
        except socket.timeout:
            rep = ""
        so.close()
        return rep.split(" ", 2)[1] if rep.startswith("HTTP/") else None, time.monotonic() - debut

    def fichiers():
        return sorted(os.listdir(ph.dossier)) if os.path.isdir(ph.dossier) else []

    try:
        c0 = http("GET", "/api/photos")[0]
        http("POST", "/api/auth/pin", {"pin": PIN}, ECRAN)
        anon = [http("GET", "/api/photos")[0], http("GET", "/api/photos/" + "a" * 32)[0],
                http("POST", "/api/photos", brut=JPEG_PROG)[0], http("POST", "/api/photos/supprimer", {"tout": True})[0],
                http("GET", "/api/rapport")[0]]
        verifier("H1", c0 == 403 and anon == [401] * 5 and fichiers() == [],
                 "anonyme : 403 tant qu'aucun code n'est choisi, puis 401 partout (liste, photo, envoi, effacement, rapport)",
                 (c0, anon))
        c1, r1, _ = http("GET", "/api/photos", entetes=ECRAN)
        c2, r2, _ = http("POST", "/api/photos", entetes=ECRAN, brut=JPEG_PROG)
        c3, r3, _ = http("POST", "/api/photos/supprimer", {"tout": True}, ECRAN)
        verifier("H2", c1 == 200 and r1["nombre"] == 0 and c2 == 401 and r2.get("code") == "pin_requis"
                 and r2.get("preuve_forte") is True and c3 == 401 and fichiers() == [],
                 "écran de la tour seul, code choisi : lecture oui, envoi et effacement demandent le code", (c1, c2, c3))
        c, r, _ = http("POST", "/api/auth/connexion", {"pin": PIN}, ECRAN)
        JETON = {"X-YDZ-Jeton": r.get("jeton", "")}
        hostile = dict(JETON, **{"Content-Type": "text/html", "X-Nom-Fichier": "../../../etc/cron.d/x.html",
                                 "Content-Disposition": 'attachment; filename="../../evil.php"'})
        c, r, _ = http("POST", "/api/photos", entetes=hostile, brut=JPEG_EXIF)
        fs = fichiers()
        st_d = os.stat(ph.dossier)
        st_f = os.stat(os.path.join(ph.dossier, r.get("id", "x") + ".jpg")) if c == 200 else None
        idx = open(os.path.join(ph.dossier, "index.json")).read() if c == 200 else ""
        verifier("H3", c == 200 and r["type"] == "jpeg" and fs == sorted([r["id"] + ".jpg", "index.json"])
                 and PH.RE_ID.fullmatch(r["id"]) and oct(st_d.st_mode & 0o777) == "0o700" and oct(st_f.st_mode & 0o777) == "0o600"
                 and "evil" not in idx and "html" not in idx and not os.path.exists(os.path.join(TMP, "evil.php"))
                 and "nom" not in r,
                 "envoi avec nom d'origine et type annoncé hostiles : ignorés ; nom généré (empreinte.jpg), dossier 0700, fichier 0600",
                 (c, fs))
        ID_JPEG = r.get("id")
        types = []
        for img in (png(graine=1), WEBP_EXIF, WEBP_LL, JPEG_PROG):
            c, r, _ = http("POST", "/api/photos", entetes=JETON, brut=img)
            types.append((c, r.get("type")))
        verifier("H4", types == [(200, "png"), (200, "webp"), (200, "webp"), (200, "jpeg")] and len(fichiers()) == 6,
                 "chaque type accepté par HTTP (PNG, WebP avec et sans perte, JPEG progressif)", types)
        c, r, h = http("GET", "/api/photos/" + ID_JPEG, entetes=ECRAN)
        disque = open(os.path.join(ph.dossier, ID_JPEG + ".jpg"), "rb").read()
        csp = h.get("Content-Security-Policy", "")
        verifier("H5", c == 200 and h.get("Content-Type") == "image/jpeg" and h.get("X-Content-Type-Options") == "nosniff"
                 and h.get("Content-Disposition") == "inline" and h.get("Cache-Control", "").startswith("private")
                 and r == disque and b"MarqueSecrete" not in r and csp == SV.csp_pour("127.0.0.1:%d" % PORT)
                 and "img-src 'self' data:;" in csp and "blob:" not in csp and len(h.get_all("X-Content-Type-Options")) == 1,
                 "photo servie : type d'après l'analyse, nosniff (une fois), inline, cache privé, CSP inchangée, sans EXIF",
                 (c, h.get("Content-Type"), h.get("Cache-Control")))
        c, r, _ = http("POST", "/api/photos", entetes=dict(JETON, **{"Content-Type": "text/html"}), brut=POLY)
        c2, r2, h2 = http("GET", "/api/photos/" + r.get("id", ""), entetes=JETON)
        verifier("H6", c == 200 and c2 == 200 and h2.get("Content-Type") == "image/jpeg"
                 and h2.get("X-Content-Type-Options") == "nosniff" and b"<script" not in r2 and b"<html" not in r2
                 and r.get("id") == ID_JPEG and r.get("deja") is True,
                 "polyglotte JPEG+HTML (annoncé text/html) : nettoyé, c'est la même photo ; servie en image/jpeg, nosniff, sans HTML",
                 (c, c2))
        avant = fichiers()
        refus = [http("POST", "/api/photos", entetes=JETON, brut=x)[:2] for x in
                 (SVG, GIF_SIMPLE, HTML_JPG, JPEG_EXIF[:300], png(ihdr=struct.pack(">IIBBBBB", 10000, 10000, 8, 2, 0, 0, 0)))]
        verifier("H7", [x[0] for x in refus] == [415, 415, 415, 400, 400] and fichiers() == avant
                 and all("<" not in json.dumps(x[1]) for x in refus),
                 "refus par HTTP (SVG, GIF, HTML, tronqué, 100 Mpx) : rien n'est écrit, aucun écho du contenu",
                 [(x[0], x[1].get("code")) for x in refus])
        trop, t1 = envoi_brut(dict(JETON, **{"Content-Length": str(13 * 1024 * 1024)}))
        anon_gros, t2 = envoi_brut({"Content-Length": str(5 * 1024 * 1024)})
        ecran_gros, t3 = envoi_brut(dict(ECRAN, **{"Content-Length": str(5 * 1024 * 1024)}))
        verifier("H8", trop == "413" and anon_gros == "401" and ecran_gros == "401" and max(t1, t2, t3) < 2.5,
                 "corps trop gros (13 Mo), anonyme ou écran seul : refusés AVANT de lire le corps", (trop, anon_gros, ecran_gros))
        forges = [http("GET", x, entetes=JETON)[0] for x in (
            "/api/photos/../../../etc/passwd", "/api/photos/%2e%2e%2f%2e%2e%2fetc%2fpasswd", "/api/photos/" + ID_JPEG.upper(),
            "/api/photos/" + ID_JPEG + ".jpg", "/api/photos/" + ID_JPEG + "/", "/api/photos/" + "0" * 32,
            "/api/photos/" + ID_JPEG[:31])]
        sup = [http("POST", "/api/photos/supprimer", x, JETON)[0] for x in (
            {"id": "../../etc/passwd"}, {"id": ["x"]}, {"id": "0" * 32}, {"tout": "oui"}, {})]
        verifier("H9", all(x == 404 for x in forges) and sup == [404] * 5 and len(fichiers()) == 6,
                 "identifiant forgé, traversée de chemin, majuscules, extension : 404 ; rien d'effacé", (forges, sup))
        try:
            ph.lire("../" + "a" * 29)
            lu_trav = "lu"
        except Exception as e_:
            lu_trav = getattr(e_, "status", "?")
        c, r, _ = http("POST", "/api/photos", entetes=JETON, brut=JPEG_EXIF)
        verifier("H10", c == 200 and r["deja"] is True and r["id"] == ID_JPEG and len(fichiers()) == 6 and lu_trav == 404,
                 "même photo renvoyée : gardée une fois (jamais réécrite)", (c, r.get("deja")))
        # liens symboliques dans le dossier : jamais suivis
        secret = os.path.join(TMP, "secret.txt")
        open(secret, "w").write("SECRET-DU-SYSTEME")
        faux = "f" * 32
        os.symlink(secret, os.path.join(ph.dossier, faux + ".jpg"))
        d_idx = json.load(open(os.path.join(ph.dossier, "index.json")))
        d_idx["photos"][faux] = {"type": "jpeg", "o": 17, "l": 1, "h": 1, "t": 1, "or": 1}
        open(os.path.join(ph.dossier, "index.json"), "w").write(json.dumps(d_idx))
        ID_PNG = [x["id"] for x in ph.liste()["photos"] if x["type"] == "png"][0]
        os.unlink(os.path.join(ph.dossier, ID_PNG + ".png"))
        os.symlink(secret, os.path.join(ph.dossier, ID_PNG + ".png"))
        ph.index = None                                  # index relu (comme après un redémarrage du démon)
        l_ = ph.liste()
        c1, r1, _ = http("GET", "/api/photos/" + faux, entetes=JETON)
        c2, r2, _ = http("GET", "/api/photos/" + ID_PNG, entetes=JETON)
        verifier("H11", faux not in [x["id"] for x in l_["photos"]] and ID_PNG not in [x["id"] for x in l_["photos"]]
                 and c1 == 404 and c2 == 404 and b"SECRET" not in json.dumps(r1).encode() + json.dumps(r2).encode(),
                 "liens symboliques déposés dans le dossier (photo inventée, photo remplacée) : ni listés, ni suivis", (c1, c2))
        ph.index[ID_PNG] = {"type": "png", "o": 17, "l": 6, "h": 4, "t": 5, "or": 1}   # l'index croit encore à la photo
        c3, _, _ = http("GET", "/api/photos/" + ID_PNG, entetes=JETON)
        c4, r4, _ = http("POST", "/api/photos", entetes=JETON, brut=png(graine=1))
        verifier("H12", c3 == 404 and c4 == 409 and r4.get("code") == "conflit" and os.path.islink(os.path.join(ph.dossier, ID_PNG + ".png"))
                 and open(secret).read() == "SECRET-DU-SYSTEME",
                 "lien à la place d'une photo connue : lecture refusée (O_NOFOLLOW), envoi refusé sans rien écraser", (c3, c4))
        os.unlink(os.path.join(ph.dossier, ID_PNG + ".png"))
        os.unlink(os.path.join(ph.dossier, faux + ".jpg"))
        ph.index = None
        # dossier remplacé par un lien symbolique
        vrai = ph.dossier
        ailleurs = os.path.join(TMP, "ailleurs")
        os.makedirs(ailleurs)
        os.rename(vrai, vrai + ".bak")
        os.symlink(ailleurs, vrai)
        ph.index = None
        c, r, _ = http("POST", "/api/photos", entetes=JETON, brut=png(graine=77))
        verifier("H13", c == 500 and r.get("code") == "dossier_photos" and os.listdir(ailleurs) == [],
                 "dossier des photos remplacé par un lien symbolique : refusé, rien n'est écrit ailleurs", (c, r.get("code")))
        os.unlink(vrai)
        os.rename(vrai + ".bak", vrai)
        ph.index = None
        # 500 photos au plus ; quota ; disque presque plein
        n0 = ph.liste()["nombre"]
        for i in range(PH.MAX_PHOTOS - n0):
            ph.ajouter(png(graine=1000 + i))
        avant = len(fichiers())
        c, r, _ = http("POST", "/api/photos", entetes=JETON, brut=png(graine=5000))
        plein, _t = envoi_brut(dict(JETON, **{"Content-Length": "4000"}))
        verifier("H14", ph.liste()["nombre"] == 500 and c == 409 and r.get("code") == "plein" and plein == "409"
                 and len(fichiers()) == avant,
                 "501e photo refusée (et refusée avant de lire le corps)", (c, r.get("code"), plein))
        c, r, _ = http("POST", "/api/photos/supprimer", {"tout": True}, JETON)
        un_geste = c, ph.liste()["nombre"]            # 1.0.73 : une seule requête ne suffit plus (ydz/bons.py), et n'efface rien
        c, r, _ = http("POST", "/api/photos/supprimer", {"tout": True}, dict(JETON, **{"X-YDZ-Bon": r.get("bon", "")}))
        verifier("H15", un_geste == (428, 500) and c == 200 and r["retirees"] == 500 and fichiers() == ["index.json"] and ph.liste()["nombre"] == 0,
                 "tout retirer : 500 photos effacées, l'index reste", (c, r.get("retirees")))
        PH.MAX_TOTAL = len(JPEG_EXIF) + 10            # la taille annoncée (brute) passe ; nettoyée, la photo prend moins
        c1, r1, _ = http("POST", "/api/photos", entetes=JETON, brut=JPEG_EXIF)
        c2, r2, _ = http("POST", "/api/photos", entetes=JETON, brut=JPEG_PROG)
        PH.MAX_TOTAL = 2 * 1000 ** 3
        s4.vfs["/"] = (100 * 10 ** 9, 9 * 10 ** 9)          # 9 % libre
        c3, r3, _ = http("POST", "/api/photos", entetes=JETON, brut=JPEG_PROG)
        s4.vfs["/"] = (100 * 10 ** 9, 1 * 10 ** 9 + 1000)    # 1 Go à peine
        c4, r4, _ = http("POST", "/api/photos", entetes=JETON, brut=JPEG_PROG)
        s4.vfs["/"] = (235 * 10 ** 9, 171 * 10 ** 9)
        verifier("H16", c1 == 200 and c2 == 409 and r2.get("code") == "quota" and c3 == 507 and c4 == 507
                 and r3.get("code") == "disque_plein" and ph.liste()["nombre"] == 1,
                 "place totale bornée (quota), disque presque plein (moins de 10 % ou d'1 Go après l'écriture) : refusés",
                 (c1, c2, c3, c4))
        avancer(s4, 61)
        codes = [http("POST", "/api/photos", entetes=JETON, brut=JPEG_EXIF)[0] for _ in range(45)]
        verifier("H17", 429 in codes and codes.index(429) == 40 and all(x == 200 for x in codes[:40]),
                 "débit par client : au plus 40 envois par minute", (codes.count(200), codes.count(429)))
        avancer(s4, 61)
        pub = json.dumps(visiteur.etat_public(node4.hub), ensure_ascii=False)
        verifier("H18", not any(x in pub for x in ("photo", "cadre", ID_JPEG, "rapport")),
                 "espace visiteurs : ni photos, ni cadre, ni rapport")
        lignes = [x.get("texte") for x in node4.hub.activite.liste(80)]
        verifier("H19", "Photo ajoutée au cadre" in lignes and "Toutes les photos du cadre retirées" in lignes
                 and not any("evil" in (t or "") or "../" in (t or "") for t in lignes),
                 "journal : libellés fixes, jamais le nom d'origine", [t for t in lignes if "hoto" in (t or "")][:3])
        e = http("GET", "/api/etat", entetes=ECRAN)[1]
        mauvais = [http("POST", "/api/affichage", x, ECRAN)[0] for x in (
            {"cadre_duree_s": 5}, {"cadre_duree_s": 301}, {"cadre_duree_s": 30.5}, {"cadre_ordre": "<b>"},
            {"cadre_horloge": "milieu"}, {"cadre_actif": "oui"}, {"cadre_debut": "25:00"})]
        c, r, _ = http("POST", "/api/affichage", {"cadre_actif": True, "cadre_duree_s": 45, "cadre_ordre": "date",
                                                 "cadre_plage": True, "cadre_debut": "08:00", "cadre_fin": "21:30",
                                                 "cadre_seul": True, "cadre_horloge": "haut-gauche"}, ECRAN)
        cad = r.get("cadre") or {}
        verifier("H20", e["photos"]["nombre"] == 1 and e["affichage"]["cadre"]["actif"] is False and mauvais == [400] * 7
                 and c == 200 and cad == {"actif": True, "duree_s": 45, "ordre": "date", "plage": True, "debut": "08:00",
                                          "fin": "21:30", "seul": True, "horloge": "haut-gauche", "en_cours": True},
                 "réglages du cadre (éteint par défaut) : validés strictement ; /api/etat porte photos et affichage.cadre",
                 (mauvais, cad))
        node4.state.set("affichage", dict(node4.state.get("affichage"), cadre_duree_s="x", cadre_ordre=None, cadre_actif=3))
        cad = node4.hub.maison.cadre()
        verifier("H21", cad["duree_s"] == 30 and cad["ordre"] == "aleatoire" and cad["actif"] is False,
                 "réglages du cadre abîmés dans l'état : défauts", cad)
        c, r, _ = http("GET", "/api/rapport", entetes=ECRAN)
        verifier("H22", c == 200 and r["courant"]["jusqu_ici"] is True and r["mois"] == [],
                 "GET /api/rapport : écran de la tour (lecture)", c)
    finally:
        srv.shutdown()

    # ================================================================================ 3. rapport du mois
    s, node, al = nouveau()
    rp = node.hub.rapport
    ecrits = compter_ecritures(s, node)
    node.hub.alerte("app", "warn", "x")
    node.hub.alerte("temperature", "crit", "y")
    node.hub.alerte("noeud", "ok", "z")
    node.hub.alerte("test", "ok", "t")
    sv = node.hub.sauvegarde
    sv._enregistrer(True, taille=10, sha256="a" * 64, taille_envoi=10, t=int(s.t))
    sv._noter_verif(int(s.t), "oui", None)
    sv._noter_verif(int(s.t), "oui", None)
    avancer(s, 60)
    sv._enregistrer(False, erreur="PC éteint")
    rp.compter("missions")
    rp.compter("taches_agents", 2)
    rp.compter("inconnu_au_bataillon")
    v = node.hub.voisins
    v.integrer({"aa:bb:cc:00:00:01": "192.168.1.30"})
    v.integrer({"aa:bb:cc:00:00:01": "192.168.1.30", "aa:bb:cc:00:00:02": "192.168.1.31", "aa:bb:cc:00:00:03": "192.168.1.32"})

    def noeuds(temp, apps):
        return [{"nom": "forge", "en_ligne": True, "connu": True, "verifie": True, "temp": temp,
                 "apps": [{"id": x} for x in apps]},
                {"nom": "vault", "en_ligne": False, "connu": True, "verifie": True, "temp": 99.0, "apps": []}]
    for i in range(3600):                                     # 2 heures de boucle du hub (toutes les 2 s)
        avancer(s, 2)
        apps = ["jellyfin"] if i < 1800 else ["jellyfin", "pihole", "ntfy"] if i < 3000 else []
        rp.tick(noeuds(50.0 if (i // 30) % 2 else 60.0, apps))
    c = rp.status()["courant"]
    verifier("R1", c["alertes"] == {"crit": 1, "warn": 2, "info": 1} and c["sauvegardes"] == {"reussies": 1, "ratees": 1, "verifiees": 1}
             and c["missions"] == 1 and c["taches_agents"] == 2 and c["inconnus"] == 2
             and c["apps"] == {"installees": 2, "retirees": 3},
             "cumuls : alertes par niveau (pas le test ; l'appareil inconnu est un avertissement), sauvegardes (vérifiée une fois), agents, inconnus, apps (Pi hors ligne ignoré)",
             json.dumps({k: c[k] for k in ("alertes", "sauvegardes", "apps", "missions", "inconnus")}))
    verifier("R2", c["temp_max"] == 60.0 and 54.5 <= c["temp_moy"] <= 55.5 and 7080 <= c["fonctionnement_s"] <= 7200
             and c["fonctionnement_pct"] is not None and json.dumps(c).find("99") < 0,
             "température (Pi le plus chaud EN LIGNE : moyenne, maximum) ; temps de fonctionnement", (c["temp_moy"], c["temp_max"], c["fonctionnement_s"]))
    verifier("R3", rp.ecritures == 1, "écritures du rapport : aucune dans l'heure qui suit le démarrage, puis une seule ce jour-là",
             rp.ecritures)
    n_ecrits = len(ecrits)
    for _ in range(3 * 1440):                                 # 3 jours, un relevé par minute
        avancer(s, 60)
        rp.tick(noeuds(55.0, []))
    verifier("R4", rp.ecritures == 4 and len(ecrits) - n_ecrits == 3, "3 jours de plus : une écriture par jour",
             (rp.ecritures, len(ecrits) - n_ecrits))
    # redémarrage du Pi et mise à jour de YDZ OS
    node.hub.arreter()
    vraie_version = config.version
    config.version = lambda sys=None: "9.9.9"
    s, node, al = nouveau(s, boot=BOOT2)
    rp = node.hub.rapport
    c = rp.status()["courant"]
    node.hub.arreter()
    s, node, al = nouveau(s, boot=BOOT2)
    c2 = node.hub.rapport.status()["courant"]
    config.version = lambda sys=None: "1.0.1"
    s, node, al = nouveau(s, boot=BOOT2)
    c3 = node.hub.rapport.status()["courant"]
    config.version = vraie_version
    verifier("R5", c["redemarrages"] == 1 and c["maj_ydz"] == 1 and c2["redemarrages"] == 1 and c2["maj_ydz"] == 1
             and c3["maj_ydz"] == 1 and c["alertes"]["crit"] == 1,
             "au démarrage : Pi redémarré (boot_id) et YDZ OS plus récent comptés une fois ; démon relancé ou retour arrière : rien",
             (c["redemarrages"], c["maj_ydz"], c2["redemarrages"], c3["maj_ydz"]))
    # changement de mois : données 4G de mars, part du forfait
    rp = node.hub.rapport
    d = node.hub.donnees
    d.c["mois"]["2027-03"] = [3 * 10 ** 9, 1 * 10 ** 9]
    d.regler({"forfait_go": 50, "jour": 12})
    s.t = heure(2027, 4, 1, 0, 0, 30)
    s.m += 3600
    rp.tick(noeuds(50.0, []))
    st = rp.status()
    m0 = st["mois"][0] if st["mois"] else {}
    verifier("R6", m0.get("mois") == "2027-03" and m0.get("nom") == "mars 2027" and m0["jusqu_ici"] is False
             and m0["donnees"] == {"octets": 4 * 10 ** 9, "forfait_go": 50, "part_pct": 8.0}
             and st["courant"]["mois"] == "2027-04" and st["courant"]["alertes"] == {"crit": 0, "warn": 0, "info": 0}
             and m0["alertes"]["crit"] == 1,
             "changement de mois : mars rangé (données 4G : 4 Go, 8 % d'un forfait de 50 Go), avril repart de zéro",
             json.dumps(m0.get("donnees")))
    s.t = heure(2027, 4, 1, 8, 59)
    rp.tick(noeuds(50.0, []))
    avant = [a for a in al if a["type"] == "rapport"]
    s.t = heure(2027, 4, 1, 9, 0)
    rp.tick(noeuds(50.0, []))
    for _ in range(30):
        avancer(s, 60)
        rp.tick(noeuds(50.0, []))
    apres = [a for a in al if a["type"] == "rapport"]
    res = rp.resume()
    node.hub.arreter()
    s, node, al = nouveau(s, boot=BOOT2)
    for _ in range(60):
        avancer(s, 60)
        node.hub.rapport.tick(noeuds(50.0, []))
    encore = [a for a in al if a["type"] == "rapport"]
    verifier("R7", avant == [] and len(apres) == 1 and apres[0]["niveau"] == "info" and apres[0]["texte"] == "Le rapport de mars est prêt"
             and encore == [] and res["pret"] is True and res["mois"] == "2027-03" and res["apercu"]["mois"] == "2027-03",
             "le 1er à 09:00 : « Le rapport de mars est prêt » une fois (pas à 08:59, pas après un redémarrage) ; aperçu du jour",
             [a["texte"] for a in apres])
    s.t = heure(2027, 4, 2, 9, 0)
    verifier("R8", node.hub.rapport.resume() == {"pret": False, "mois": "2027-03", "nom": "mars"},
             "le 2 : plus d'aperçu dans /api/etat", node.hub.rapport.resume())
    rp = node.hub.rapport
    for i in range(14):                                       # 14 mois de plus
        s.t += 31 * 86400
        s.m += 31 * 86400
        rp.tick(noeuds(50.0, []))
    st = rp.status()
    verifier("R9", len(st["mois"]) == 12 and st["mois"][0]["mois"] > st["mois"][-1]["mois"] and "2027-03" not in [m["mois"] for m in st["mois"]],
             "12 mois gardés (du plus récent au plus ancien), les plus vieux oubliés", [m["mois"] for m in st["mois"]][:3])
    cles = set()

    def parcourir(x):
        if isinstance(x, dict):
            for k, v_ in x.items():
                cles.add(k)
                parcourir(v_)
        elif isinstance(x, list):
            for v_ in x:
                parcourir(v_)
        elif isinstance(x, str):
            cles.add("str:" + ("mois" if RA.RE_MOIS.fullmatch(x) else "nom" if x.split(" ")[0] in RA.NOMS_MOIS else x))
    parcourir(st)
    chaines = {k for k in cles if k.startswith("str:")}
    verifier("R10", chaines <= {"str:mois", "str:nom"}, "aucun texte libre : seulement des mois et des noms de mois", chaines)
    # état abîmé
    node.state.set("rapport", {"courant": {"mois": "2027-13", "vu_s": "x"}, "mois": {
        "2027-01": {"vu_s": -5, "alertes_crit": True, "temp_max": 1e9, "temp_s": float("nan"), "donnees_o": "1"},
        "<script>": {"vu_s": 1}, "2026-12": "x"}, "apps": {"forge": "x", "../": ["a"]}, "boot": "../", "annonce": 5,
        "version": "<b>", "jour_ecrit": []})
    s, node, al = nouveau(s, boot=BOOT2)
    st = node.hub.rapport.status()
    verifier("R11", [m["mois"] for m in st["mois"]] == ["2027-01"] and st["mois"][0]["alertes"]["crit"] == 0
             and st["mois"][0]["temp_max"] is None and st["mois"][0]["fonctionnement_s"] == 0
             and st["mois"][0]["donnees"]["octets"] is None,
             "état abîmé : chaque nombre revérifié, mois illisibles oubliés, rien ne casse", [m["mois"] for m in st["mois"]])
    verifier("R12", Limiteur.budget({"type": "rapport", "niveau": "info"}) == "rapport"
             and Limiteur.budget({"type": "pin", "niveau": "crit", "canal": "relais"}) == "pin_relais"
             and ("rapport", "Rapport du mois") == next((t[0], t[1]) for t in TYPES if t[0] == "rapport")
             and next(t[3] for t in TYPES if t[0] == "pin") is True and next(t[3] for t in TYPES if t[0] == "rapport") is True,
             "types « Code PIN » et « Rapport du mois » (cochés par défaut), budgets à part (jamais crit ni warn)")

    # ================================================================================ 4. alerte « Code PIN »
    s, node, al = nouveau()
    au = node.hub.auth
    au.set_pin(PIN)
    node.hub.notifs.regler({"ntfy_actif": True})

    def rater(n, client="10.0.0.7", canal="reseau"):
        for _ in range(n):
            au.login("111111", client, canal)
    rater(5)
    p1 = [a for a in al if a["type"] == "pin"]
    avancer(s, 40)
    rater(5)
    avancer(s, 130)
    rater(5)
    p2 = [a for a in al if a["type"] == "pin"]
    texte = " ".join(a["texte"] for a in p1)
    verifier("N1", len(p1) == 1 and p1[0]["niveau"] == "warn" and "depuis le réseau" in p1[0]["texte"]
             and "10.0.0.7" not in texte and "111111" not in texte and len(p2) == 2 and p2[1]["niveau"] == "crit"
             and "3 fois en une heure" in p2[1]["texte"],
             "5 codes faux depuis le réseau : une alerte (canal en clair, ni adresse ni code) ; 2e verrou tu (quart d'heure) ; "
             "3e en une heure : alerte critique quand même (A60-03)", [a["texte"][:50] for a in p2])
    avancer(s, 5 * 60)
    rater(5)
    p3 = [a for a in al if a["type"] == "pin"]
    avancer(s, 15 * 60)
    rater(5)
    p3b = [a for a in al if a["type"] == "pin"]
    verifier("N2", len(p3) == 3 and "bloquée 15 minutes" in p3[2]["texte"] and p3[2]["niveau"] == "crit"
             and len(p3b) == 4 and p3b[3]["niveau"] == "crit" and "5 fois en une heure" in p3b[3]["texte"],
             "20 ratés en 15 min : le verrou de TOUT le canal est annoncé même 5 min après la précédente (A60-03) ; "
             "verrou de client suivant annoncé après le quart d'heure", [a["texte"][:60] for a in p3b])
    rater(5, "local", "ecran")
    avancer(s, 1)
    rater(5, "100.64.0.9", "relais")
    p4 = [a for a in al if a["type"] == "pin"][4:]
    verifier("N3", [a["texte"].split(" : ")[0] for a in p4] == ["Code PIN faux plusieurs fois depuis l'écran de la tour",
                                                                  "Code PIN faux plusieurs fois par l'accès à distance"]
             and all(a["niveau"] == "warn" for a in p4) and "100.64" not in " ".join(a["texte"] for a in p4),
             "chaque canal a son alerte (écran de la tour, accès à distance), au clair", [a["texte"] for a in p4])
    s, node, al = nouveau()
    au = node.hub.auth
    au.set_pin(PIN)
    node.hub.notifs.regler({"ntfy_actif": True})
    node.hub.modes.changer("cinema")
    for i in range(20):
        au.login("000000", "10.0.1.%d" % i, "reseau")
    p5 = [a for a in al if a["type"] == "pin"]
    rec = [r for r in node.hub.notifs.recentes if r["type"] == "pin"]
    verifier("N4", len(p5) == 1 and "bloquée 15 minutes" in p5[0]["texte"] and "depuis le réseau" in p5[0]["texte"]
             and node.hub.modes.retenues == [] and rec and node.hub.notifs.limiteur.envois.get("pin_reseau"),
             "20 codes faux de 20 adresses : verrou du canal « réseau », alerte envoyée malgré le mode Cinéma (jamais retenue)",
             p5[0]["texte"] if p5 else None)
    # par HTTP : 5 codes faux (anonyme, canal réseau)
    PORT2 = port_libre()
    s6, node6, al6 = nouveau()
    srv = serve(node6, PORT2, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    B = "http://127.0.0.1:%d" % PORT2
    try:
        E6 = {"X-YDZ-Local": s6.files[authmod.LocalToken.KIOSK_FILE].strip()}
        http("POST", "/api/auth/pin", {"pin": PIN}, E6)
        codes = [http("POST", "/api/auth/connexion", {"pin": "13579%d" % i})[0] for i in range(6)]
        p6 = [a for a in al6 if a["type"] == "pin"]
        verifier("N5", codes[:4] == [401] * 4 and codes[5] == 429 and len(p6) == 1 and "127.0.0.1" not in p6[0]["texte"]
                 and not any("13579" in a["texte"] for a in p6),
                 "par HTTP : 5 codes faux -> 429 et une alerte, sans adresse ni code", (codes, [a["texte"] for a in p6]))
    finally:
        srv.shutdown()

    # ================================================================================ 5. corrections de l'audit (A60)
    from ydz import apps as AP              # noqa: E402
    from ydz import sauvegarde as SA        # noqa: E402
    s, node, al = nouveau()
    verifier("A60-01a", PH.Photos.__init__.__defaults__ is not None and "/var/lib/ydz/cadre-photo" in open(
        os.path.join(BASE, "lib", "ydz", "photos.py")).read().split("DOSSIER = ")[1][:40]
             and SA.exclu("/var/lib/ydz/cadre-photo/" + "a" * 32 + ".jpg") and SA.exclu("/var/lib/ydz/cadre-photo"),
             "dossier du cadre sous l'état du démon (/var/lib/ydz/cadre-photo), exclu de la sauvegarde vers le PC")
    app = {"reglages": [{"cle": "MEDIA", "type": "texte", "nom": "Dossier", "chemin": True}]}

    def reglage(v):
        try:
            AP.check_settings(app, {"MEDIA": v})
            return "accepte"
        except Exception as e_:
            return getattr(e_, "status", "?")
    refus = {v: reglage(v) for v in ("/srv/ydz/cadre-photo", "/srv/ydz/cadre-photo/x", "/var/lib/ydz", "/var/lib/ydz/cadre-photo",
                                     PH.DOSSIER, "/srv/ydz", "/srv/ydz/films")}
    verifier("A60-01b", refus["/srv/ydz"] == "accepte" and refus["/srv/ydz/films"] == "accepte"
             and all(v == 400 for k, v in refus.items() if k not in ("/srv/ydz", "/srv/ydz/films")),
             "réglage d'app : jamais l'état du démon, le dossier du cadre ni son ancien emplacement", refus)
    # B60-01 : plus aucune migration : l'ancien emplacement (préparé par un conteneur) n'est jamais lu ni touché
    ancien, nouveau_d = os.path.join(TMP, "b60", "srv", "cadre-photo"), os.path.join(TMP, "b60", "var", "cadre-photo")
    os.makedirs(ancien)
    p_a = PH.analyser(png(graine=4242))["octets"]
    ida = __import__("hashlib").sha256(p_a).hexdigest()[:32]
    open(os.path.join(ancien, ida + ".png"), "wb").write(p_a)
    open(os.path.join(ancien, "index.json"), "w").write(json.dumps({"photos": {ida: {"type": "png", "o": len(p_a), "l": 6, "h": 4, "t": 1}}}))
    gardien = os.open(ancien, os.O_RDONLY | os.O_DIRECTORY)          # le « conteneur » garde un descripteur ouvert
    vd, va = PH.DOSSIER, PH.ANCIEN_DOSSIER
    PH.DOSSIER, PH.ANCIEN_DOSSIER = nouveau_d, ancien
    ph5 = PH.Photos(node.hub)
    l5 = ph5.liste()
    r5 = ph5.ajouter(png(graine=4243))
    PH.DOSSIER, PH.ANCIEN_DOSSIER = vd, va
    neuf = os.stat(nouveau_d)
    verifier("B60-01a", l5["nombre"] == 0 and sorted(os.listdir(ancien)) == sorted([ida + ".png", "index.json"])
             and os.stat(ancien).st_ino == os.fstat(gardien).st_ino and oct(neuf.st_mode & 0o777) == "0o700"
             and neuf.st_ino != os.fstat(gardien).st_ino and sorted(os.listdir(nouveau_d)) == sorted([r5["id"] + ".png", "index.json"]),
             "aucune migration : l'ancien /srv/ydz/cadre-photo n'est ni lu, ni déplacé, ni copié ; le dossier neuf est créé en 0700",
             (l5["nombre"], sorted(os.listdir(nouveau_d))))
    os.close(gardien)
    ouvert = os.path.join(TMP, "b60", "ouvert")
    os.makedirs(ouvert)
    os.chmod(ouvert, 0o755)
    try:
        PH.Photos(node.hub, ouvert).ajouter(png(graine=5))
        c_ouvert = 200
    except Exception as e_:
        c_ouvert = (getattr(e_, "status", "?"), getattr(e_, "code", "?"))
    verifier("B60-01b", c_ouvert == (500, "dossier_photos") and os.listdir(ouvert) == [],
             "dossier des photos ouvert aux autres (0755) : refus propre, rien n'est écrit (pas de « réparation » des droits)", c_ouvert)
    # A60-02 : tube nommé à la place d'une photo ; resume ne touche jamais le disque
    d2 = os.path.join(TMP, "a60", "tube")
    ph2 = PH.Photos(node.hub, d2)
    r = ph2.ajouter(png(graine=1))
    os.unlink(os.path.join(d2, r["id"] + ".png"))
    os.mkfifo(os.path.join(d2, r["id"] + ".png"))
    t0 = time.monotonic()
    try:
        ph2.lire(r["id"])
        c2 = 200
    except Exception as e_:
        c2 = getattr(e_, "status", "?")
    duree = time.monotonic() - t0
    vraie_open = os.open
    os.open = lambda *a, **k: (_ for _ in ()).throw(AssertionError("disque touché"))
    try:
        res = ph2.resume()
        ok_resume = True
    except AssertionError:
        ok_resume = False
    finally:
        os.open = vraie_open
    verifier("A60-02", c2 == 404 and duree < 1 and ok_resume and res["nombre"] == 0,
             "tube nommé à la place d'une photo : 404 tout de suite (O_NONBLOCK, S_ISREG) ; resume() sans disque ni attente",
             (c2, round(duree, 2), res))
    # A60-03 : le verrou de tout un canal et le premier passage en critique ne sont jamais tus
    ap = authmod.AlertesPin(lambda: s.m)
    e1 = ap.evenement("reseau", "client")
    avancer(s, 60)
    e2 = ap.evenement("reseau", "canal")
    ap2 = authmod.AlertesPin(lambda: s.m)
    ev = []
    for _ in range(3):
        ev.append(ap2.evenement("reseau", "client"))
        avancer(s, 60)
    verifier("A60-03", e1[0] == "warn" and e2 is not None and "bloquée 15 minutes" in e2[1] and ev[1] is None
             and ev[2] is not None and ev[2][0] == "crit",
             "verrou du canal annoncé 1 min après un verrou de client ; 3 verrous en 3 min : la critique part", (e2, ev[2]))
    # A60-04 : fichier changé sur le disque -> 404, retiré de l'index, ligne au journal
    d4 = os.path.join(TMP, "a60", "ecart")
    ph4 = PH.Photos(node.hub, d4)
    r1 = ph4.ajouter(PH.analyser(JPEG_PROG)["octets"])
    r2 = ph4.ajouter(png(graine=9))
    f1 = os.path.join(d4, r1["id"] + ".jpg")
    open(f1, "wb").write(b"<html><script>x</script></html>")
    b2 = bytearray(open(os.path.join(d4, r2["id"] + ".png"), "rb").read())
    # même taille, en-tête changé (dimensions)
    b2[16:24] = struct.pack(">II", 4, 6)
    b2[29:33] = struct.pack(">I", zlib.crc32(bytes(b2[12:29])) & 0xFFFFFFFF)
    open(os.path.join(d4, r2["id"] + ".png"), "wb").write(bytes(b2))
    codes = []
    for i_ in (r1["id"], r2["id"]):
        try:
            ph4.lire(i_)
            codes.append(200)
        except Exception as e_:
            codes.append(getattr(e_, "status", "?"))
    lignes = [x.get("texte") for x in node.hub.activite.liste(20)]
    verifier("A60-04", codes == [404, 404] and ph4.liste()["nombre"] == 0 and any("écartée (taille changée)" in (t or "") for t in lignes)
             and any("écartée (en-tête changé)" in (t or "") for t in lignes),
             "photo remplacée (HTML, autre taille) ou en-tête changé (même taille) : 404, retirée de l'index, au journal", codes)
    # A60-05 : reconstruction bornée, hors du verrou ; resume reste instantané
    d5 = os.path.join(TMP, "a60", "lent")
    os.makedirs(d5, 0o700)
    for i_ in range(12):
        o_ = PH.analyser(png(graine=300 + i_))["octets"]          # nommé par l'empreinte de son contenu (B60-04)
        open(os.path.join(d5, __import__("hashlib").sha256(o_).hexdigest()[:32] + ".png"), "wb").write(o_)
    vr = PH.MAX_RELUS
    PH.MAX_RELUS = 5
    ph6 = PH.Photos(node.hub, d5)
    n6 = ph6.liste()["nombre"]
    PH.MAX_RELUS = vr
    verifier("A60-05", n6 == 5 and ph6.ignores == 7 and any("non relu" in (t or "") for t in [x.get("texte") for x in node.hub.activite.liste(20)]),
             "index absent, 12 fichiers : 5 relus au plus (borne), le reste laissé de côté et signalé", (n6, ph6.ignores))
    # A60-06 : liste blanche JPEG et PNG
    j = PH.analyser(JPEG_PROG)["octets"]
    seg = lambda m, d: b"\xff" + bytes((m,)) + struct.pack(">H", len(d) + 2) + d
    html = b"<html><script>alert(1)</script></html>"
    gros_jfif = j[:2] + seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x01\x01" + b"\x00\x00\x00" + html) + j[2 + 18:]
    adobe = j[:2] + seg(0xEE, b"Adobe" + html) + j[2:]
    mpf = j[:2] + seg(0xE2, b"MPF\x00" + html) + seg(0xE5, html) + j[2:]
    reserve = j[:2] + seg(0x4F, html) + j[2:]
    jpg7 = j[:2] + seg(0xF7, html) + j[2:]
    sorties = [PH.analyser(x)["octets"] for x in (gros_jfif, adobe, mpf)]
    p_prive = png(avant=[(b"prVt", html), (b"pHYs", b"\x00\x00\x0b\x13\x00\x00\x0b\x13\x01"), (b"gAMA", b"\x00\x00\xb1\x8f")])
    po = PH.analyser(p_prive)["octets"]
    verifier("A60-06", all(b"<script" not in x for x in sorties) and code(PH.analyser, reserve) == "type"
             and code(PH.analyser, jpg7) == "type" and b"prVt" not in po and b"pHYs" in po and b"gAMA" in po
             and PH.analyser(JPEG_PROG)["octets"] == JPEG_PROG and PH.analyser(sorties[0])["octets"] == sorties[0],
             "liste blanche : HTML dans APP0 (miniature), APP14, APP2 non ICC, APPn inconnu retiré ; marqueurs réservés refusés ; "
             "PNG : bloc privé retiré, pHYs/gAMA gardés ; photo ordinaire intacte, sortie stable")
    verifier("A60-07", code(PH.analyser, png(ihdr=struct.pack(">IIBBBBB", 6000, 4500, 8, 2, 0, 0, 0))) == "trop_de_pixels"
             and code(PH.analyser, png(ihdr=struct.pack(">IIBBBBB", 6000, 4000, 8, 2, 0, 0, 0))) != "trop_de_pixels"
             and code(PH.analyser, png(ihdr=struct.pack(">IIBBBBB", 5712, 4284, 8, 2, 0, 0, 0))) != "trop_de_pixels",
             "27 mégapixels refusés, 24 acceptés (borne abaissée pour l'écran du Pi)")
    # A60-08 : horloge qui recule, horloge en 2000
    s, node, al = nouveau(t=heure(2027, 3, 10, 12, 0))
    ra = node.hub.rapport
    for _ in range(7):
        ra.compter("sauvegardes_ok")
    s.t = heure(2027, 4, 2, 8, 0)
    ra.tick([])
    ra.compter("sauvegardes_ok", 3)
    s.t = heure(2027, 3, 31, 23, 0)
    ra.tick([])
    ra.compter("sauvegardes_ok")
    s.t = heure(2027, 4, 2, 9, 0)
    ra.tick([])
    m1 = (ra.d["mois"]["2027-03"]["sauvegardes_ok"], ra.d["courant"]["mois"], ra.d["courant"]["sauvegardes_ok"])
    s.t = heure(2000, 1, 1, 0, 5)
    ra.tick([])
    ra.compter("missions")
    s.t = heure(2027, 4, 2, 10, 0)
    ra.tick([])
    s2, node2, _ = nouveau(t=heure(2000, 1, 1, 0, 5))
    node2.hub.rapport.compter("missions", 2)
    s2.t = heure(2027, 5, 3, 10, 0)
    node2.hub.rapport.tick([])
    st2 = node2.hub.rapport.status()
    verifier("A60-08", m1 == (11, "2027-04", 0) and sorted(ra.d["mois"]) == ["2027-03"] and ra.d["courant"]["missions"] == 1
             and [m["mois"] for m in st2["mois"]] == [] and st2["courant"]["mois"] == "2027-05" and st2["courant"]["missions"] == 2,
             "horloge qui recule (B60-08) : avril reporté dans mars rouvert, rien de perdu (7+3+1) ; horloge en 2000 : pas de mois "
             "fantôme, compteurs reportés",
             (m1, sorted(ra.d["mois"]), [m["mois"] for m in st2["mois"]]))
    # A60-09 : temporaires orphelins, « tout retirer » retire aussi ce qui a été écarté
    d9 = os.path.join(TMP, "a60", "restes")
    ph9 = PH.Photos(node.hub, d9)
    ph9.ajouter(png(graine=77))
    open(os.path.join(d9, ".envoi-0123456789abcdef.tmp"), "wb").write(b"x" * 1000)
    open(os.path.join(d9, ".index-0123456789abcdef.tmp"), "wb").write(b"{}")
    open(os.path.join(d9, "e" * 32 + ".jpg"), "wb").write(b"pas une image")
    os.symlink(secret, os.path.join(d9, "c" * 32 + ".png"))
    ph9.index = None
    l9 = ph9.liste()
    restes = sorted(os.listdir(d9))
    ph9.supprimer(tout=True)
    verifier("A60-09", l9["nombre"] == 1 and not any(x.endswith(".tmp") for x in restes) and os.listdir(d9) == ["index.json"]
             and open(secret).read() == "SECRET-DU-SYSTEME",
             "temporaires orphelins supprimés au chargement ; « tout retirer » retire aussi les fichiers écartés et les liens (sans les suivre)",
             restes)

    # ================================================================================ 6. contre-vérification (B60)
    # B60-02 : index hostile (types faux) : jamais de 500 ni de fil mort ; reconstruction depuis les fichiers
    d6 = os.path.join(TMP, "b60", "index")
    ph7 = PH.Photos(node.hub, d6)
    rb = ph7.ajouter(png(graine=61))
    for hostile in ({"photos": {"0" * 32: {"type": []}}}, {"photos": {rb["id"]: {"type": {"a": 1}, "o": [], "l": None}}},
                    {"photos": []}, [1, 2], {"photos": {rb["id"]: {"type": "png", "o": True, "l": 6.0, "h": 4, "t": "1"}}}):
        open(os.path.join(d6, "index.json"), "w").write(json.dumps(hostile))
        ph7.index = None
        mort = []
        ph7.start()
        time.sleep(0.2)
        res = []
        for fn in (ph7.liste, lambda: ph7.lire(rb["id"]), lambda: ph7.place_avant(10)):
            try:
                fn()
                res.append(200)
            except Exception as e_:
                res.append(getattr(e_, "status", type(e_).__name__))
        mort.append(res)
        if res != [200, 200, 200] or ph7.liste()["nombre"] != 1:
            break
    verifier("B60-02", res == [200, 200, 200] and ph7.liste()["nombre"] == 1 and ph7.resume()["nombre"] == 1,
             "index aux types hostiles (liste, objet, booléen…) : aucune erreur 500, la photo est retrouvée par ses octets", res)
    # B60-04 : un fichier dont le nom n'est pas l'empreinte de son contenu nettoyé n'est ni servi ni adopté
    d8 = os.path.join(TMP, "b60", "empreinte")
    ph8 = PH.Photos(node.hub, d8)
    def png0(g):                                              # sans compression : même taille quel que soit le contenu
        brut = b"".join(b"\x00" + bytes(((x * 40 + g) % 256, y * 60 % 256, 90)) * 1 for y in range(4) for x in range(6))
        return PH.PNG_SIG + bloc_png(b"IHDR", struct.pack(">IIBBBBB", 6, 4, 8, 2, 0, 0, 0)) + bloc_png(b"IDAT", zlib.compress(brut, 0)) \
            + bloc_png(b"IEND", b"")
    r8 = ph8.ajouter(png0(81))
    autre = PH.analyser(png0(82))["octets"]
    f8 = os.path.join(d8, r8["id"] + ".png")
    open(f8, "wb").write(autre)                               # même taille, mêmes dimensions, autre contenu
    try:
        ph8.lire(r8["id"])
        c8 = 200
    except Exception as e_:
        c8 = getattr(e_, "status", "?")
    faux = "a" * 32
    open(os.path.join(d8, faux + ".png"), "wb").write(autre)
    os.unlink(os.path.join(d8, "index.json"))
    os.makedirs(os.path.join(d8, "sous-dossier"))
    ph8.index = None
    n8 = ph8.liste()["nombre"]
    ph8.supprimer(tout=True)
    lignes = [x.get("texte") for x in node.hub.activite.liste(200)]
    verifier("B60-04", c8 == 404 and n8 == 0 and sorted(os.listdir(d8)) == ["index.json", "sous-dossier"]
             and any("sous-dossier" in (t or "") for t in lignes) and any("contenu changé" in (t or "") for t in lignes),
             "contenu posé sous un nom qui n'est pas son empreinte : 404 et écarté, jamais adopté à la reconstruction ; "
             "« tout retirer » laisse un sous-dossier et le dit au journal", (c8, n8, sorted(os.listdir(d8))))
    # B60-07 : un budget par canal
    lim = Limiteur()
    perdues = 0
    for h_ in range(10):                                      # deux canaux saturés
        lim.autoriser(("pin", "reseau", h_), 100 + h_, Limiteur.budget({"type": "pin", "canal": "reseau"}))
        lim.autoriser(("pin", "relais", h_), 100 + h_, Limiteur.budget({"type": "pin", "canal": "relais"}))
    ok_ecran = lim.autoriser(("pin", "ecran", 0), 200, Limiteur.budget({"type": "pin", "canal": "ecran", "niveau": "crit"}))
    plein = lim.autoriser(("pin", "reseau", 99), 201, Limiteur.budget({"type": "pin", "canal": "reseau"}))
    verifier("B60-07", ok_ecran and not plein and Limiteur.BUDGETS["pin_reseau"] == 10 and "pin" not in Limiteur.BUDGETS,
             "deux canaux attaqués (budgets pleins) : l'alerte du troisième part quand même (10 par heure et par canal)")
    # B60-08 : saut bref dans le futur : aucune trace durable
    s, node, al = nouveau(t=heure(2026, 12, 6, 12, 0))
    ra = node.hub.rapport
    ra.compter("missions", 3)
    s.t = heure(2031, 5, 1, 12, 0)
    ra.tick([])
    ra.compter("missions", 1)
    s.t = heure(2026, 12, 6, 12, 1)
    ra.tick([])
    ra.compter("missions", 1)
    for a_, m_ in ((2027, 1), (2027, 6), (2028, 1)):
        s.t = heure(a_, m_, 2, 12, 0)
        ra.tick([])
        ra.compter("missions", 1)
    archives = sorted(ra.d["mois"])
    dec = ra.d["mois"].get("2026-12", {}).get("missions")
    verifier("B60-08", ra.d["courant"]["mois"] == "2028-01" and "2031-05" not in archives and dec == 5
             and archives == ["2026-12", "2027-01", "2027-06"],
             "horloge un instant en 2031 : pas de mois fantôme, ses compteurs reviennent en décembre, la rotation continue",
             (ra.d["courant"]["mois"], archives, dec))
    # B60-09 : lien symbolique posé sous /srv/ydz vers l'état du démon
    lien = os.path.join(TMP, "b60", "lien-etat")
    vrai_etat = AP.ETAT_DEMON
    AP.ETAT_DEMON = os.path.join(TMP, "b60", "etat-demon")
    os.makedirs(AP.ETAT_DEMON)
    os.symlink(AP.ETAT_DEMON, lien)
    vraie_norm = AP.os.path.normpath if hasattr(AP, "os") else None
    import posixpath
    orig_realpath = posixpath.realpath
    posixpath.realpath = lambda x, **k: orig_realpath(lien if x == "/srv/ydz/lien-vers-etat" else x, **k)
    try:
        b9 = reglage("/srv/ydz/lien-vers-etat")
        ok9 = reglage("/srv/ydz/films")
    finally:
        posixpath.realpath = orig_realpath
        AP.ETAT_DEMON = vrai_etat
    verifier("B60-09", b9 == 400 and ok9 == "accepte",
             "réglage d'app : un chemin sous /srv/ydz qui mène (lien symbolique) à l'état du démon est refusé", (b9, ok9))
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

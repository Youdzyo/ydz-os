#!/usr/bin/env python3
"""Régression 1.0.65 — écran et cadre photo : dates, albums, photo du jour, réglages, écran sans code, vignettes.

    python3 securite/regression/1.0.65-cadre.py [dossier src]

Démon simulé EN MÉMOIRE (horloge fausse, port libre de 127.0.0.1), jamais ydzd --sim. Le dossier des photos est un vrai
dossier temporaire ; openssl est le vrai ; smbclient est un faux (un dossier tient lieu de PC). Vérifie :
  * date de prise de vue lue dans l'EXIF (JPEG, PNG, WebP ; petit et gros boutiste) puis RETIRÉE : ni date, ni position GPS,
    ni marque dans les octets gardés et servis ; dates hostiles ou absurdes refusées (repli : jour de l'ajout) ;
  * index 1.0.60 repris sans rien perdre ni réécrire ; index et albums hostiles ; tailles maximales ;
  * albums : bornes, noms hostiles, doublons, photo supprimée retirée des albums, album supprimé, une écriture par demande ;
  * photo du jour : stable toute la journée et après un redémarrage, « ce jour-là les années passées » d'abord ;
  * accès : rien sans session, rien pour les visiteurs, écran de la tour en lecture seule, jeton de raccourci refusé ;
  * audit A65 : photos jamais dans la sauvegarde (réglage refusé, état ancien relu éteint) ; écran sans code : seulement ce que
    le réglage « Galerie sur l'écran de la tour » permet (liste, photo, vignette, photo du jour) ; vignettes hostiles, quotas,
    suppression ; noms d'albums ; dates d'usine ; écritures ; dossier de la simulation effacé.
Les constats A60 et B60 sont rejoués par 1.0.60-photos-rapport.py (à lancer aussi).
"""
import io
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zlib

os.environ["TZ"] = "Europe/Paris"
time.tzset()
ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1065-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz import maison as MA             # noqa: E402
from ydz import majydz as MJ             # noqa: E402
from ydz import photos as PH             # noqa: E402
from ydz import sauvegarde as SA         # noqa: E402
from ydz import visiteur                 # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402
from ydz.sysapi import Res, System       # noqa: E402

MJ.DOSSIER = os.path.join(TMP, "maj")
os.makedirs(MJ.DOSSIER)
visiteur.DOSSIER_PUBLIC = os.path.join(TMP, "public")
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = visiteur.DOSSIER_PUBLIC + "/etat.json", visiteur.DOSSIER_PUBLIC + "/config.json"
PH.DOSSIER = os.path.join(TMP, "etat", "cadre-photo")
SA.DOSSIER_TMP = os.path.join(TMP, "sv-tmp")
PIN = "482915"
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)[:400]) if detail != "" else ""), flush=True)
    if not ok:
        echecs.append(ident)


def heure(a, mo, j, h=12, mi=0):
    return float(time.mktime((a, mo, j, h, mi, 0, 0, 0, -1)))


def nouveau(t=None, s=None):
    if s is None:
        s = SimSystem("forge", BASE)
        s.t, s.m = t or heure(2027, 3, 10), 1000.0
        s.now, s.monotonic = (lambda: s.t), (lambda: s.m)
    n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), BASE)
    n.local.open = False
    n.hub.notifs.reglages()
    n.hub.fan.hottest = 50.0
    return s, n


def erreur(fn, *a, **k):
    try:
        fn(*a, **k)
        return None
    except ApiError as e:
        return e.code


# --- images fabriquées, avec un EXIF complet (marque, date, position GPS) --------------------------------------------
def tiff(date=b"2024:07:14 18:30:05\x00", o=">", tag=0x9003, typ=2, compte=None, gps=True):
    p = lambda f, *v: struct.pack(o + f, *v)                                    # noqa: E731
    marque = b"MarqueSecrete\x00"
    n0 = 3 if gps else 2
    d0 = 8
    apres0 = d0 + 2 + 12 * n0 + 4
    dexif = apres0 + len(marque)
    ddate = dexif + 2 + 12 + 4
    dgps = ddate + len(date)
    dlat = dgps + 2 + 24 + 4
    out = (b"MM\x00*" if o == ">" else b"II*\x00") + p("I", d0) + p("H", n0)
    out += p("HHII", 0x010F, 2, len(marque), apres0) + p("HHII", 0x8769, 4, 1, dexif)
    if gps:
        out += p("HHII", 0x8825, 4, 1, dgps)
    out += p("I", 0) + marque + p("H", 1) + p("HHII", tag, typ, len(date) if compte is None else compte, ddate) + p("I", 0) + date
    out += p("H", 2) + p("HHI", 1, 2, 2) + b"N\x00\x00\x00" + p("HHII", 2, 5, 3, dlat) + p("I", 0) + p("IIIIII", 43, 1, 36, 1, 1700, 100)
    return out


def bloc_png(typ, d):
    return struct.pack(">I", len(d)) + typ + d + struct.pack(">I", zlib.crc32(typ + d) & 0xFFFFFFFF)


def png(graine=0, exif=None, bourre=0):
    l, h = 24, 16
    brut = b"".join(b"\x00" + bytes(v for x in range(l) for v in ((x * 9 + graine) % 256, (y * 15 + graine // 256) % 256, 80)) for y in range(h))
    b = PH.PNG_SIG + bloc_png(b"IHDR", struct.pack(">IIBBBBB", l, h, 8, 2, 0, 0, 0))
    if exif is not None:
        b += bloc_png(b"eXIf", exif)
    if bourre:                                     # données de profil incompressibles, gardées : une « grosse » photo
        b += bloc_png(b"iCCP", b"p\x00\x00" + os.urandom(bourre))
    return b + bloc_png(b"IDAT", zlib.compress(brut)) + bloc_png(b"IEND", b"")


# JPEG minuscule (structure valable pour l'analyse, qui ne décode pas) : SOI, [APP1], DQT, SOF0, DHT, SOS, données, EOI
def jpeg(graine=0, exif=None, prefixe=b"Exif\x00\x00"):
    seg = lambda m, d: b"\xff" + bytes((m,)) + struct.pack(">H", len(d) + 2) + d             # noqa: E731
    b = b"\xff\xd8"
    if exif is not None:
        b += seg(0xE1, prefixe + exif)
    b += seg(0xDB, b"\x00" + bytes(range(1, 65))) + seg(0xC0, struct.pack(">BHHB", 8, 16, 24, 1) + b"\x01\x11\x00")
    b += seg(0xC4, b"\x00" + bytes(16)) + seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + bytes((graine % 255, graine // 255, 7, 8))
    return b + b"\xff\xd9"


def webp(exif, graine=0):
    vp8l = b"\x2f" + struct.pack("<I", 23 | (15 << 14)) + bytes((graine,)) * 5
    blocs = b"VP8X" + struct.pack("<I", 10) + bytes((0x08, 0, 0, 0, 23, 0, 0, 15, 0, 0)) + b"VP8L" + struct.pack("<I", 10) + vp8l
    blocs += b"EXIF" + struct.pack("<I", len(exif)) + exif + (b"\x00" if len(exif) & 1 else b"")
    return b"RIFF" + struct.pack("<I", 4 + len(blocs)) + b"WEBP" + blocs


SECRETS = (b"2024:07:14", b"2024", b"MarqueSecrete", b"\x88\x25", struct.pack(">II", 1700, 100), struct.pack("<II", 1700, 100), b"\x90\x03", b"\x03\x90")
srv = None
try:
    # ================================================================================ 1. dates
    s, n = nouveau()
    ph = n.hub.photos
    cas = {"jpeg": jpeg(1, tiff()), "jpeg petit-boutiste": jpeg(2, tiff(o="<")), "png": png(3, tiff()), "webp": webp(tiff()),
           "webp avec en-tête": webp(b"Exif\x00\x00" + tiff(date=b"2023:01:02 00:00:00\x00"), 9), "numérisée (9004)": jpeg(4, tiff(tag=0x9004))}
    res = {k: ph.ajouter(v) for k, v in cas.items()}
    octets = {k: open(os.path.join(ph.dossier, "%s.%s" % (r["id"], PH.TYPES[r["type"]][0])), "rb").read() for k, r in res.items()}
    servis = {k: ph.lire(r["id"]).donnees for k, r in res.items()}
    fuites = [(k, x) for k in res for x in SECRETS if x in octets[k] or x in servis[k]]
    verifier("D1", all(r["date"] == ("2023-01-02" if "en-tête" in k else "2024-07-14") and r["date_source"] == "prise" for k, r in res.items()),
             "jour de prise de vue lu dans l'EXIF (JPEG, PNG, WebP, deux ordres d'octets, date de numérisation)", {k: r["date"] for k, r in res.items()})
    verifier("D2", not fuites and servis == octets and all(x in cas["jpeg"] for x in (b"2024:07:14", b"MarqueSecrete")),
             "fichier gardé et servi : ni date, ni position GPS, ni marque, ni étiquette EXIF de date (octets vérifiés)", fuites)
    idx = open(os.path.join(ph.dossier, "index.json")).read()
    verifier("D3", "18:30" not in idx and "Marque" not in idx and "1700" not in idx
             and all(set(v) == {"type", "o", "l", "h", "t", "or", "d", "ds"} for v in json.loads(idx)["photos"].values()),
             "index : le jour seulement (jamais l'heure, la position ni la marque)")
    hostiles = {"zéros": b"0000:00:00 00:00:00\x00", "31 février": b"2024:02:31 10:00:00\x00", "mois 13": b"2024:13:01 10:00:00\x00",
                "1969": b"1969:12:31 10:00:00\x00", "avenir": b"2031:01:01 10:00:00\x00", "9999": b"9999:12:31 23:59:59\x00", "balise": b"<img onerror=1>1234\x00",
                "tirets": b"2024-07-14 18:30:05\x00", "chiffres larges": "２０２４:07".encode()[:19].ljust(20, b"\x00"), "saut": b"2024:07:14\n18:30:05\x00",
                "vide": b"\x00" * 20}
    dates = {}
    for i, (k, v) in enumerate(hostiles.items()):
        r = ph.ajouter(jpeg(100 + i, tiff(date=v)))
        dates[k] = (r["date"], r["date_source"])
    casses = [tiff()[:k] for k in range(0, len(tiff()), 3)] + [tiff(compte=0xFFFFFFFF), tiff(typ=7), tiff(compte=2 ** 31),
              b"MM\x00*\xff\xff\xff\xff" + b"\xff" * 60, b"II*\x00\x08\x00\x00\x00\xff\xff" + b"\x69\x87\x04\x00\x01\x00\x00\x00\x08\x00\x00\x00" * 300]
    try:
        lues = [PH.date_exif(b"Exif\x00\x00" + x) for x in casses]
        solide = all(x is None or x == "2024-07-14" for x in lues)
    except Exception as ex:                                      # noqa: BLE001
        solide, lues = False, repr(ex)
    verifier("D4", all(v == ("2027-03-10", "ajout") for v in dates.values()) and solide,
             "dates hostiles ou absurdes (31 février, mois 13, 1969, avenir, zéros, balise, EXIF tronqué ou en boucle) : jour de l'ajout, aucune erreur",
             {k: v for k, v in dates.items() if v != ("2027-03-10", "ajout")} or len(casses))
    a = ph.ajouter(png(900))
    ph.supprimer(a["id"])
    a1 = ph.ajouter(png(901))
    a2 = ph.ajouter(png(901, tiff(date=b"2020:05:06 07:08:09\x00")))
    verifier("D5", a1["date_source"] == "ajout" and a2["deja"] is True and a2["id"] == a1["id"] and (a2["date"], a2["date_source"]) == ("2020-05-06", "prise"),
             "photo déjà là, renvoyée avec sa date : la date est prise, le fichier n'est pas doublé", (a1["date"], a2["date"]))

    # ================================================================================ 2. index 1.0.60, index et albums hostiles
    d = json.load(open(os.path.join(ph.dossier, "index.json")))
    for v in d["photos"].values():
        v.pop("d"), v.pop("ds")
        v["t"] = int(heure(2026, 11, 5))
    vieux = json.dumps(d)
    chemin = os.path.join(ph.dossier, "index.json")
    open(chemin, "w").write(vieux)
    s2, n2 = nouveau()
    l2 = n2.hub.photos.liste()
    verifier("M1", l2["nombre"] == len(d["photos"]) and all(p["date"] == "2026-11-05" and p["date_source"] == "ajout" for p in l2["photos"])
             and open(chemin).read() == vieux and l2["albums"] == [],
             "index 1.0.60 (sans date) : toutes les photos gardées, datées de leur ajout, aucune réécriture au démarrage", l2["nombre"])
    un = sorted(d["photos"])[0]
    ok_h = []
    for faux in ({"d": "2024-02-31", "ds": "p"}, {"d": ["x"], "ds": "p"}, {"d": "2024-07-14", "ds": "<b>"}, {"d": None}, {"d": "2024-07-14\n", "ds": "p"}):
        h = json.loads(vieux)
        h["photos"][un].update(faux)
        open(chemin, "w").write(json.dumps(h))
        n2.hub.photos.index = None
        x = [p for p in n2.hub.photos.liste()["photos"] if p["id"] == un]
        ok_h.append(len(x) == 1 and (x[0]["date"], x[0]["date_source"]) == ("2026-11-05", "ajout"))
    fa = os.path.join(ph.dossier, "albums.json")
    mauvais = ["{", "[]", '{"albums": 5}', '{"albums": {"aaaaaaaa": 3, "../../x": {"n": "x", "c": 1, "p": []}, "bbbbbbbb": {"n": "\\u0000", "c": 1, "p": []}}}',
               '{"albums": {"cccccccc": {"n": "ok", "c": true, "p": []}, "dddddddd": {"n": "Bon", "c": 1, "p": ["../x", 5, null, "%s", "%s", "%s"]}}}' % (un, un, "0" * 32),
               "[" * 100000, json.dumps({"albums": {"%08x" % i: {"n": "a%d" % i, "c": 1, "p": []} for i in range(60)}})]
    lus = []
    for m in mauvais:
        open(fa, "w").write(m)
        n2.hub.photos.index = None
        lus.append([(a["nom"], a["photos"]) for a in n2.hub.photos.liste()["albums"]])
    verifier("M2", all(ok_h) and lus[:4] == [[]] * 4 and lus[4] == [("Bon", [un])] and lus[5] == [] and len(lus[6]) == 20,
             "dates ou albums hostiles dans les fichiers du démon : ignorés champ par champ, les photos restent", (ok_h, [len(x) for x in lus]))
    os.unlink(fa)
    os.symlink("/etc/passwd", fa)
    n2.hub.photos.index = None
    r_lien = n2.hub.photos.liste()["albums"]
    n2.hub.photos.regler_album({"creer": "Neuf"})
    verifier("M3", r_lien == [] and not os.path.islink(fa) and oct(os.stat(fa).st_mode & 0o777) == "0o600" and "root" in open("/etc/passwd").read(),
             "albums.json remplacé par un lien : jamais suivi ; réécrit en vrai fichier 0600")
    n2.hub.photos.supprimer(tout=True)

    # ================================================================================ 3. albums
    shutil.rmtree(PH.DOSSIER)
    s, n = nouveau()
    ph = n.hub.photos
    ids = [ph.ajouter(png(1000 + i))["id"] for i in range(6)]
    ecrits = []
    vrai = PH.Photos._ecrire_json
    PH.Photos._ecrire_json = staticmethod(lambda fd, nom, corps: (ecrits.append(nom), vrai(fd, nom, corps))[1])
    r = ph.regler_album({"creer": "  Été\u202e à  la\nmer\x00 <img src=x onerror=1> et un nom vraiment trop long  ", "photos": ids[:3] + ids[:2]})
    A = r["album"]
    a = r["albums"][0]
    verifier("L1", a["nom"] == "Été à la mer <img src=x onerror=1> et un" and len(a["nom"]) <= 40 and a["photos"] == ids[:3] and ecrits == ["albums.json"],
             "album créé : nom sur une ligne, sans caractère invisible, 40 au plus ; doublons retirés ; une seule écriture", (a["nom"], ecrits))
    codes = [erreur(ph.regler_album, x) for x in ({"creer": ""}, {"creer": "\u200b \x01"}, {"creer": 5}, {"creer": "x" * 500}, {"creer": "ÉTÉ à la mer <IMG src=x onerror=1> et un"},
                                                  {"album": "zz"}, {"album": ["x"]}, {"album": "0" * 8, "supprimer": True}, {}, {"album": A, "ajouter": "x"},
                                                  {"album": A, "ajouter": ["../../etc/passwd"]}, {"album": A, "ajouter": [ids[0]] * 501}, {"album": A, "nom": "\n"})]
    verifier("L2", codes == ["nom", "nom", "nom", "nom", "existe", "album", "album", "album", "album", "photos", "photos", "photos", "nom"]
             and ph.liste()["albums"][0]["photos"] == ids[:3],
             "noms vides, invisibles, trop longs ou déjà pris ; album inconnu ; listes hostiles : refusés, rien ne change", codes)
    ph.regler_album({"album": A, "ajouter": [ids[4], "f" * 32], "retirer": [ids[0]], "nom": "Mer"})
    B2 = ph.regler_album({"creer": "Jardin", "photos": [ids[1], ids[5]]})["album"]
    etat1 = {x["nom"]: x["photos"] for x in ph.liste()["albums"]}
    v1 = ph.resume()["version"]
    ph.supprimer(ids[1])
    etat2 = {x["nom"]: x["photos"] for x in ph.liste()["albums"]}
    avant = len(ecrits)
    ph.regler_album({"album": A, "ajouter": [ids[4]]})
    verifier("L3", etat1 == {"Mer": [ids[1], ids[2], ids[4]], "Jardin": [ids[1], ids[5]]} and etat2 == {"Mer": [ids[2], ids[4]], "Jardin": [ids[5]]}
             and ph.resume()["version"] != v1 and len(ecrits) == avant,
             "une photo dans deux albums ; photo inconnue ignorée ; photo effacée retirée des deux ; demande sans effet : aucune écriture", etat2)
    s, n = nouveau(s=s)                                          # redémarrage du démon
    ph = n.hub.photos
    relu = {x["nom"]: x["photos"] for x in ph.liste()["albums"]}
    n.hub.maison.regler({"cadre_source": "album:" + B2})
    src1 = n.hub.maison.status()["cadre_source"]
    ph.regler_album({"album": B2, "supprimer": True})
    src2 = n.hub.maison.status()["cadre_source"]
    verifier("L4", relu == etat2 and src1 == "album:" + B2 and src2 == "tout" and ids[5] in [p["id"] for p in ph.liste()["photos"]],
             "albums gardés après un redémarrage ; album supprimé : ses photos restent, le cadre rejoue tout", (src1, src2))
    s.m += 61
    for i in range(19):
        ph.regler_album({"creer": "Album %d" % i})
    c21 = erreur(ph.regler_album, {"creer": "Un de trop"})
    s.m += 61
    rafale = [erreur(ph.regler_album, {"album": A, "nom": "Mer"}, client="1.2.3.4") for _ in range(22)]
    verifier("L5", c21 == "plein" and rafale[:20] == [None] * 20 and rafale[20:] == ["trop_vite"] * 2, "A65-09 : 20 albums au plus ; 20 demandes par minute et par client", c21)
    PH.Photos._ecrire_json = staticmethod(vrai)
    # taille maximale : 500 photos, 20 albums qui les contiennent toutes, noms de 40 caractères de 4 octets
    p2 = PH.Photos(n.hub, dossier=os.path.join(TMP, "plein"))
    import hashlib
    tout = [hashlib.sha256(b"%d" % i).hexdigest()[:32] for i in range(500)]
    p2.index = {k: {"type": "jpeg", "o": PH.MAX_OCTETS, "l": 30000, "h": 30000, "t": 2 ** 40, "or": 8, "d": "2027-03-10", "ds": "p"} for k in tout}
    p2.albums = {"%08x" % i: {"n": "🎄" * 40, "c": 2 ** 40, "p": list(tout)} for i in range(20)}
    t1, t2 = len(p2._corps_index()), len(p2._corps_albums())
    verifier("L6", t1 < 80_000 and t2 < 380_000 and t2 < PH.MAX_FICHIER_ALBUMS and t1 < 2 * 1024 * 1024, "taille maximale : index %d octets, albums %d octets" % (t1, t2))
    ph.supprimer(tout=True)
    verifier("L7", len(ph.liste()["albums"]) == 20 and all(x["nombre"] == 0 for x in ph.liste()["albums"]) and sorted(os.listdir(ph.dossier)) == ["albums.json", "index.json"],
             "tout retirer : les photos partent, les albums restent, vides")

    # ================================================================================ 4. photo du jour
    shutil.rmtree(PH.DOSSIER)
    s, n = nouveau(t=heure(2027, 7, 14, 7, 30))
    ph, ma = n.hub.photos, n.hub.maison
    vide = (ma.regler({"photo_jour": True}), ma.status()["photo_jour"])[1]
    ids = [ph.ajouter(png(2000 + i, tiff(date=b"2022:03:%02d 10:00:00\x00" % (i + 1))))["id"] for i in range(12)]
    j1 = ma.status()["photo_jour"]
    choix = set()
    for m in range(0, 150, 10):
        s.t = heure(2027, 7, 14, 6, 30) + m * 60
        choix.add(ma.status()["photo_jour"]["id"])
    s, n = nouveau(s=s)
    ph, ma = n.hub.photos, n.hub.maison
    ph.liste()
    apres = ma.status()["photo_jour"]["id"]
    neuves = [ph.ajouter(png(2100 + i))["id"] for i in range(5)]
    s.t += 60
    encore = ma.status()["photo_jour"]["id"]
    autres = set()
    for j in range(15, 31):
        s.t = heure(2027, 7, j, 7, 30)
        autres.add(ma.status()["photo_jour"]["id"])
    verifier("J1", vide["en_cours"] is False and vide["id"] is None and j1["en_cours"] and j1["annees"] is None and choix == {j1["id"]} and apres == encore == j1["id"] and len(autres) >= 6,
             "photo du jour : la même toute la matinée, après un redémarrage et des ajouts ; une autre les jours suivants ; rien sans photo", (len(choix), len(autres)))
    s.t = heure(2027, 7, 14, 7, 30)
    n.hub.photos._du_jour = None
    s1 = ph.ajouter(png(2200, tiff(date=b"2024:07:14 18:30:05\x00")))["id"]
    ph.ajouter(png(2201, tiff(date=b"2027:07:14 06:00:00\x00")))                # ce matin même : pas un souvenir
    n.hub.photos._du_jour = None
    sv = ma.status()["photo_jour"]
    s.t = heure(2027, 7, 14, 11, 0)
    hors = ma.status()["photo_jour"]
    s.t = heure(2027, 7, 14, 7, 30)
    ph.supprimer(s1)
    sans = ma.status()["photo_jour"]
    ma.regler({"matin_actif": False})
    coupe = ma.status()["photo_jour"]
    ma.regler({"matin_actif": True, "photo_jour": False})
    eteint = ma.status()["photo_jour"]
    verifier("J2", (sv["id"], sv["annees"]) == (s1, 3) and not hors["en_cours"] and hors["id"] is None and sans["id"] != s1 and sans["en_cours"]
             and not coupe["en_cours"] and not eteint["en_cours"] and MA.DEFAUTS["photo_jour"] is False and MA.DEFAUTS["fond_anime"] is False,
             "« ce jour-là, il y a 3 ans » d'abord ; hors de la fenêtre du matin, rapport du matin coupé ou option éteinte : rien", sv)
    acces = []
    garde = PH.Photos._ouvrir
    PH.Photos._ouvrir = lambda self, creer=False: (acces.append(1), garde(self, creer))[1]
    for _ in range(20):
        ma.status()
    PH.Photos._ouvrir = garde
    verifier("J3", acces == [], "l'état (toutes les 2 s) ne touche jamais le dossier des photos")
    codes = [erreur(ma.regler, {"cadre_source": x}) for x in ("album:" + "0" * 8, "mois:2027-13", "mois:2027-03\n", "annee:27", "<b>", 5, None, "album:../../x")]
    bons = [erreur(ma.regler, {"cadre_source": x}) for x in ("ce-mois", "mois:2024-07", "annee:2024", "tout")]
    types = [erreur(ma.regler, {k: "oui"}) for k in ("photo_jour", "fond_anime")]
    n.state.set("affichage", dict(n.state.get("affichage"), cadre_source=["x"], photo_jour="oui", fond_anime=1))
    rep = ma.status()
    verifier("J4", codes == ["cadre_source"] * 8 and bons == [None] * 4 and types == ["photo_jour", "fond_anime"] and rep["cadre_source"] == "tout"
             and rep["fond_anime"] is False and rep["photo_jour"]["actif"] is False, "réglages : formes fermées, album existant ; état abîmé : repli sur les défauts", codes)

    # ================================================================================ 5. accès par HTTP
    shutil.rmtree(PH.DOSSIER)
    s, n = nouveau()
    so = socket.socket()
    so.bind(("127.0.0.1", 0))
    PORT = so.getsockname()[1]
    so.close()
    srv = serve(n, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
    ECRAN = {"X-YDZ-Local": s.files[authmod.LocalToken.KIOSK_FILE].strip()}

    def http(methode, chemin, corps=None, entetes=None, brut=None):
        donnees = brut if brut is not None else (json.dumps(corps).encode() if corps is not None else None)
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, chemin), data=donnees, method=methode, headers=dict(entetes or {}))
        if corps is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=20) as rep_:
                b = rep_.read()
                return rep_.status, json.loads(b) if "json" in rep_.headers.get("Content-Type", "") else b
        except urllib.error.HTTPError as e_:
            b = e_.read()
            try:
                return e_.code, json.loads(b or b"{}")
            except ValueError:
                return e_.code, {}

    http("POST", "/api/auth/pin", {"pin": PIN}, ECRAN)
    c, r = http("POST", "/api/auth/connexion", {"pin": PIN})
    J = {"X-YDZ-Jeton": r.get("jeton", "")}
    c, r = http("POST", "/api/photos", entetes=J, brut=jpeg(7, tiff()))
    ID = r["id"]
    c1, al1 = http("POST", "/api/photos/albums", {"creer": "Privé Mamie", "photos": [ID]}, J)
    anon = [http("GET", "/api/photos")[0], http("GET", "/api/photos/" + ID)[0], http("POST", "/api/photos/albums", {"creer": "x"})[0],
            http("POST", "/api/affichage", {"photo_jour": True})[0], http("POST", "/api/sauvegarde", {"inclure_photos": True})[0], http("GET", "/api/sauvegarde")[0]]
    ecran = [http("GET", "/api/photos", entetes=ECRAN)[0], http("GET", "/api/photos/" + ID, entetes=ECRAN)[0]]
    ecran_non = [http("POST", "/api/photos/albums", x, ECRAN) for x in ({"creer": "x"}, {"album": al1["album"], "supprimer": True}, {"album": al1["album"], "retirer": [ID]})]
    ecran_non += [http("POST", "/api/photos/supprimer", {"id": ID}, ECRAN)]
    verifier("H1", c1 == 200 and anon == [401] * 6 and ecran == [200, 200] and all(x[0] == 401 and x[1].get("preuve_forte") is True for x in ecran_non)
             and http("GET", "/api/photos", entetes=J)[1]["albums"][0]["photos"] == [ID],
             "anonyme : 401 partout ; écran de la tour : lecture seule (ranger et retirer demandent le code)", (anon, ecran, [x[0] for x in ecran_non]))
    c, r = http("POST", "/api/raccourcis", {"action": "creer", "nom": "Essai", "permissions": ["etat"]}, J)
    jr = next((v for v in (r.get("jeton"), (r.get("raccourci") or {}).get("jeton") if isinstance(r.get("raccourci"), dict) else None) if isinstance(v, str)), None)
    B_ = {"Authorization": "Bearer %s" % jr}
    racc = [http("GET", "/api/photos", entetes=B_)[0], http("GET", "/api/photos/" + ID, entetes=B_)[0], http("POST", "/api/photos/albums", {"creer": "x"}, B_)[0],
            http("POST", "/api/raccourci/photos", {}, B_)[0]]
    verifier("H2", jr is not None and racc[:3] == [401] * 3 and racc[3] in (401, 404), "jeton de raccourci Siri : refusé sur les photos et les albums", (c, racc))
    n.hub.maison.regler({"photo_jour": True})
    s.t = heure(2027, 3, 11, 7, 30)
    pj = http("GET", "/api/etat", entetes=ECRAN)[1]["affichage"]["photo_jour"]
    pub = json.dumps(visiteur.etat_public(n.hub), ensure_ascii=False)
    lignes = [x.get("texte") or "" for x in n.hub.activite.liste(80)]
    verifier("H3", pj["id"] == ID and not any(x in pub for x in (ID, "Mamie", "album", "photo", "cadre")) and "Album du cadre créé" in lignes and not any("Mamie" in t for t in lignes),
             "espace visiteurs : ni photo du jour, ni album ; le nom d'un album n'est pas écrit au journal", [t for t in lignes if "lbum" in t][:3])
    c, r = http("POST", "/api/photos/supprimer", {"id": ID}, J)
    verifier("H4", c == 200 and http("GET", "/api/photos", entetes=J)[1]["albums"][0]["nombre"] == 0, "photo retirée par HTTP : retirée de son album")

    # ================================================================================ 6. A65-01 à 07 : photos hors de la sauvegarde
    PC, CONFIG = os.path.join(TMP, "pc"), os.path.join(TMP, "config-etc")
    os.makedirs(PC), os.makedirs(CONFIG)
    open(os.path.join(CONFIG, "ydz.conf"), "w").write("noeuds=forge\n")

    def run_sv(argv, input=None, timeout=30, env=None):
        if argv[0] == "openssl":
            return System.run(s, argv, input=input, timeout=timeout, env=env)
        if argv == ["smbclient", "--help"]:
            return Res(0, "--client-protection=sign|encrypt|off", "")
        if argv[0] == "smbclient" and argv[-1].startswith("put "):
            shutil.copy(argv[-1].split('"')[1], os.path.join(PC, argv[-1].split('"')[3]))
        return Res(0, "", "")
    vrai_run, vrai_processus = s.run, s.processus
    sv = n.hub.sauvegarde
    formes = [http("POST", "/api/sauvegarde", {"inclure_photos": v}, h) for v in (True, False, "oui", None) for h in (J, ECRAN)]
    n.state.set("sauvegarde", dict(sv.reglages(), inclure_photos=True))            # état d'une version de développement
    relu = (sv.reglages(), http("GET", "/api/sauvegarde", entetes=J)[1], http("GET", "/api/etat", entetes=J)[1]["sauvegarde"])
    s.run = run_sv
    sv.sources = (CONFIG, os.path.dirname(PH.DOSSIER))
    vraie_exclusion = SA.EXCLUS
    SA.EXCLUS = SA.EXCLUS + (PH.DOSSIER,)                       # l'emplacement d'essai tient lieu de /var/lib/ydz/cadre-photo
    sv.pc_allume = lambda r_: True
    sv.regler({"hote": "192.168.1.23", "actif": True})
    ph = n.hub.photos
    ph.ajouter(png(3000, tiff()))
    sv.verifier_apres = False
    sv.lancer(manuel=False)
    f = os.path.join(PC, sv.derniere()["fichier"])
    clair = os.path.join(TMP, "clair.tar.gz")
    subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-in", f, "-out", clair, "-pass", "env:P"],
                   check=True, env=dict(os.environ, P=sv.reglages()["phrase"]))
    with tarfile.open(clair) as t_:
        noms = t_.getnames()
    SA.EXCLUS, s.run = vraie_exclusion, vrai_run
    verifier("S1", all(c_ == 400 and r_.get("code") == "inclure_photos" and "pas encore disponible" in r_["erreur"] for c_, r_ in formes)
             and not any("inclure_photos" in x for x in relu) and sv.derniere()["ok"] and any("ydz.conf" in x for x in noms)
             and not any("cadre-photo" in x for x in noms) and SA.exclu("/var/lib/ydz/cadre-photo/index.json"),
             "A65-01/02/04 : « inclure les photos » refusé (400, pas encore disponible) ; un état ancien qui le portait est relu éteint ; aucune photo dans l'archive",
             ([c_ for c_, _r in formes], noms))
    verifier("S2", not any(hasattr(x, y) for x, y in ((ph, "pour_sauvegarde"), (SA, "ajouter_photos"), (SA, "RE_RESTE"))), "A65-06 : plus aucun code d'archive de photos")

    # ================================================================================ 7. A65-03 : l'écran sans code
    s.m += 61
    ph.supprimer(tout=True)
    for a_ in ph.liste()["albums"]:
        ph.regler_album({"album": a_["id"], "supprimer": True})
    s.t = heure(2027, 7, 14, 7, 30)
    dates = ("2024:07:14", "2023:07:02", "2025:01:05", "2026:02:06", "2026:02:09")
    ids = [ph.ajouter(jpeg(400 + i, tiff(date=d_.encode() + b" 10:00:00\x00")))["id"] for i, d_ in enumerate(dates)]
    MINI = [jpeg(700 + i) for i in range(5)]
    for i, k in enumerate(ids):
        ph.ajouter_vignette(k, MINI[i])
    MONTRE = ph.regler_album({"creer": "Montré", "photos": [ids[2], ids[3]]})["album"]
    PRIVE = ph.regler_album({"creer": "Privé Mamie", "photos": [ids[0], ids[3]]})["album"]
    ma = n.hub.maison
    ma.regler({"cadre_source": "album:" + MONTRE, "photo_jour": True, "cadre_actif": True})

    def vue(h):
        c_, l_ = http("GET", "/api/photos", entetes=h)
        return l_, [http("GET", "/api/photos/" + k, entetes=h)[0] for k in ids], [http("GET", "/api/photos/%s/vignette" % k, entetes=h)[0] for k in ids]
    le, pe, ve = vue(ECRAN)
    lj, pj_, vj = vue(J)
    brut = json.dumps(le, ensure_ascii=False)
    verifier("V1", ma.reglages()["galerie_ecran"] == "cadre" and le["restreinte"] is True and {p["id"] for p in le["photos"]} == {ids[2], ids[3]} and le["nombre"] == 2
             and [a_["nom"] for a_ in le["albums"]] == ["Montré"] and not any(x in brut for x in ("Mamie", PRIVE, ids[0], ids[1], ids[4], "2024-07-14", "2023-07-02", "2026-02-09"))
             and pe == ve == [404, 404, 200, 200, 404],
             "A65-03 : par défaut, l'écran sans code ne reçoit que la sélection du cadre : liste, photos et vignettes ; rien des autres (ni nom, ni date)", (pe, ve))
    verifier("V2", lj["restreinte"] is False and lj["nombre"] == 5 and len(lj["albums"]) == 2 and pj_ == vj == [200] * 5, "A65-03 : avec une session PIN : tout", (pj_, vj))
    melange = dict(ECRAN, **J)
    faux = dict(ECRAN, **{"X-YDZ-Jeton": "x" * 43})
    verifier("V3", vue(melange)[0]["nombre"] == 5 and vue(faux)[1] == pe, "écran avec une session PIN ouverte : tout ; avec un faux jeton : la sélection seulement")
    # photo du jour : le 14 juillet 2024 est un « souvenir » parfait, mais il n'est pas dans la sélection
    e1 = http("GET", "/api/etat", entetes=ECRAN)[1]
    jour1 = e1["affichage"]["photo_jour"]
    v1 = e1["photos"]["version"]
    ref = [http("POST", "/api/affichage", x, ECRAN) for x in ({"galerie_ecran": "tout"}, {"galerie_ecran": "eteinte"}, {"cadre_source": "tout"}, {"cadre_source": "album:" + PRIVE})]
    meme = http("POST", "/api/affichage", {"galerie_ecran": "cadre", "cadre_source": "album:" + MONTRE, "cadre_duree_s": 60}, ECRAN)[0]
    verifier("V4", all(c_ == 401 and r_.get("preuve_forte") is True for c_, r_ in ref) and meme == 200 and ma.reglages()["galerie_ecran"] == "cadre" and vue(ECRAN)[1] == pe,
             "A65-03 : l'écran ne peut pas élargir lui-même ce qu'il voit (galerie, sélection du cadre : code PIN) ; le reste de ses réglages marche", [c_ for c_, _r in ref])
    c_, r_ = http("POST", "/api/affichage", {"galerie_ecran": "tout"}, J)
    ph._du_jour = None                                           # (le choix du matin est gardé tant qu'il reste permis)
    e2 = http("GET", "/api/etat", entetes=ECRAN)[1]
    lt, pt, vt = vue(ECRAN)
    verifier("V5", jour1["id"] in (ids[2], ids[3]) and c_ == 200 and r_["galerie_ecran"] == "tout" and lt["nombre"] == 5 and len(lt["albums"]) == 2 and pt == vt == [200] * 5
             and (e2["affichage"]["photo_jour"]["id"], e2["affichage"]["photo_jour"]["annees"]) == (ids[0], 3) and e2["photos"]["version"] != v1,
             "A65-03 : photo du jour tirée dans ce que l'écran voit ; « toutes les photos » : tout ; la version change (le cadre relit)", (jour1, e2["affichage"]["photo_jour"]))
    http("POST", "/api/affichage", {"galerie_ecran": "eteinte"}, J)
    lo, po, vo = vue(ECRAN)
    ma.regler({"cadre_actif": False, "photo_jour": False})
    lo2, po2, vo2 = vue(ECRAN)
    ma.regler({"photo_jour": True})
    jour3 = ma.status()["photo_jour"]["id"]
    po3 = vue(ECRAN)[1]
    ma.regler({"cadre_actif": True})
    verifier("V6", lo["photos"] == [] and lo["albums"] == [] and lo["nombre"] == 0 and set(lo["cadre"]) == {ids[2], ids[3]} and po == pe
             and lo2["cadre"] == [] and po2 == vo2 == [404] * 5 and [k for k, c in zip(ids, po3) if c == 200] == [jour3] and "Montré" not in json.dumps(lo, ensure_ascii=False),
             "A65-03 : galerie éteinte : liste vide ; le cadre lit encore ce qu'il joue (identifiants seulement) ; cadre éteint aussi : plus rien, sauf la photo du jour", (po, po2, po3))
    ma.regler({"galerie_ecran": "cadre", "cadre_source": "ce-mois"})
    cm = {p["id"] for p in vue(ECRAN)[0]["photos"]}
    v_juil = ph.resume()["version"]
    s.t = heure(2027, 11, 2, 7, 30)                              # novembre : aucun souvenir : le cadre joue tout, l'écran le voit
    lv = vue(ECRAN)[0]
    ma.regler({"cadre_source": "tout"})
    ltout = vue(ECRAN)[0]
    s.t = heure(2027, 7, 14, 7, 30)
    verifier("V7", cm == {ids[0], ids[1]} and lv["nombre"] == 5 and lv["albums"] == [] and ph.resume()["version"] != v_juil and ltout["restreinte"] is False and len(ltout["albums"]) == 2,
             "sélection qui suit le mois ; sélection vide : le cadre joue tout, l'écran voit les photos (sans noms d'albums) ; « toutes les photos » choisi : tout")
    # A65-03b, c, d, f : album vide, supprimé, introuvable ; nombre de photos dans l'état
    def etat_(h):
        return http("GET", "/api/etat", entetes=h)[1]

    def flux(h):
        with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/api/events" % PORT, headers=h), timeout=20) as f_:
            f_.readline()
            return json.loads(f_.readline()[5:])
    ma.regler({"galerie_ecran": "cadre", "cadre_source": "album:" + MONTRE, "photo_jour": True})
    nbs = [etat_(ECRAN)["photos"]["nombre"], flux(ECRAN)["photos"]["nombre"], etat_(J)["photos"]["nombre"], flux(J)["photos"]["nombre"]]
    ma.regler({"galerie_ecran": "tout"})
    nbs.append(etat_(ECRAN)["photos"]["nombre"])
    ma.regler({"galerie_ecran": "cadre"})
    verifier("A65-03f", nbs == [2, 2, 5, 5, 5], "/api/etat et le flux : l'écran sans code reçoit le nombre de sa sélection, une session PIN le total", nbs)
    s.m += 61
    J = {"X-YDZ-Jeton": http("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
    http("POST", "/api/photos/albums", {"album": MONTRE, "retirer": ids}, J)
    lb, pb, vb = vue(ECRAN)
    eb = etat_(ECRAN)
    verifier("A65-03b", lb["photos"] == lb["albums"] == [] and pb == vb == [404] * 5 and eb["photos"]["nombre"] == 0 and eb["affichage"]["cadre_vide"] == "vide"
             and eb["affichage"]["photo_jour"]["id"] is None and vue(J)[0]["nombre"] == 5, "album du cadre vide : l'écran sans code ne voit rien (ni liste, ni photo, ni photo du jour) ; jamais toutes les photos", pb)
    c_, r_ = http("POST", "/api/photos/albums", {"album": MONTRE, "supprimer": True}, J)
    brute = n.state.get("affichage")["cadre_source"]
    ma.regler({"cadre_source": "album:" + PRIVE})
    MONTRE = http("POST", "/api/photos/albums", {"creer": "Montré", "photos": [ids[2], ids[3]]}, J)[1]["album"]
    r2_ = http("POST", "/api/photos/albums", {"album": MONTRE, "supprimer": True}, J)[1]
    verifier("A65-03c", c_ == 200 and r_["cadre_source"] == "tout" and brute == "tout" and "cadre_source" not in r2_ and ma.reglages()["cadre_source"] == "album:" + PRIVE,
             "supprimer l'album que le cadre joue : le réglage devient « tout », écrit en clair ; un autre album : rien ne change", (r_.get("cadre_source"), brute))
    n.state.set("affichage", dict(n.state.get("affichage"), cadre_source="album:" + "0" * 8))
    ld, pd, vd = vue(ECRAN)
    ed = etat_(ECRAN)["affichage"]
    http("POST", "/api/affichage", {"galerie_ecran": "eteinte"}, J)
    ld2, pd2, _x = vue(ECRAN)
    choisir = http("POST", "/api/affichage", {"cadre_source": "tout"}, ECRAN)[0], http("POST", "/api/affichage", {"cadre_source": "tout", "galerie_ecran": "cadre"}, J)[0]
    verifier("A65-03d", ld["photos"] == [] and pd == vd == pd2 == [404] * 5 and ld2["cadre"] == [] and ed["cadre_vide"] == "supprime" and ed["cadre_source"] == "album:" + "0" * 8
             and ed["photo_jour"]["id"] is None and choisir == (401, 200) and etat_(ECRAN)["affichage"]["cadre_vide"] is None and vue(ECRAN)[0]["nombre"] == 5,
             "état qui pointe un album inexistant : le cadre ne joue rien, l'écran ne voit rien, jusqu'à ce qu'une source soit choisie (avec le code)", (pd, choisir))
    codes = [erreur(ma.regler, {"galerie_ecran": x}) for x in ("", "Tout", None, 1, ["tout"])]
    n.state.set("affichage", dict(n.state.get("affichage"), galerie_ecran="partout"))
    verifier("V8", codes == ["galerie_ecran"] * 5 and ma.reglages()["galerie_ecran"] == "cadre", "réglage de forme fermée ; état abîmé : le défaut (le plus prudent pour les photos)", codes)
    anon = [http(m_, "/api/photos/%s/vignette" % ids[2], brut=b_)[0] for m_, b_ in (("GET", None), ("POST", jpeg(1)))]
    racc = [http(m_, "/api/photos/%s/vignette" % ids[2], entetes=B_, brut=b_)[0] for m_, b_ in (("GET", None), ("POST", jpeg(1)))]
    entetes = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/api/photos/%s/vignette" % (PORT, ids[2]), headers=J)).headers
    verifier("V9", anon == racc == [401, 401] and entetes["Content-Type"] == "image/jpeg" and entetes["X-Content-Type-Options"] == "nosniff" and "Authorization" in entetes["Vary"]
             and "private" in entetes["Cache-Control"], "vignettes : anonyme et jeton Siri refusés ; type fixe, nosniff, cache privé séparé selon la session", (anon, racc))

    # ================================================================================ 8. A65-05 : vignettes
    s.m += 61
    J = {"X-YDZ-Jeton": http("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
    neuf = ph.ajouter(png(5000, tiff()))
    N = neuf["id"]
    url = "/api/photos/%s/vignette" % N
    sale = jpeg(5, tiff()).replace(b"\xff\xdb", b"\xff\xfe\x00\x0ccommentair\xff\xdb", 1) + b"<script>apres</script>"

    def dims(l_, h_):
        return jpeg(6).replace(struct.pack(">BHHB", 8, 16, 24, 1), struct.pack(">BHHB", 8, h_, l_, 1))
    hostiles = {"png": png(1), "webp": webp(tiff()), "html": b"<html>", "vide": b"", "trop lourde": jpeg(1) + b"x" * PH.MAX_VIGNETTE, "361 px": dims(361, 10), "haute": dims(10, 361),
                "30000 px": dims(30000, 30000), "65535 px": dims(65535, 65535), "0 px": dims(24, 0), "tronquée": jpeg(1)[:-6], "arithmétique": jpeg(1).replace(b"\xff\xc0", b"\xff\xc9")}
    rep = {k: http("POST", url, entetes=J, brut=v) for k, v in hostiles.items()}
    rien = not os.path.exists(os.path.join(ph.dossier, N + ".v.jpg")) and http("GET", url, entetes=J)[0] == 404
    attendus = {"png": 415, "webp": 415, "html": 415, "vide": 400, "trop lourde": 413, "361 px": 400, "haute": 400, "30000 px": 400, "65535 px": 400, "0 px": 400, "tronquée": 400, "arithmétique": 415}
    verifier("W1", {k: c_ for k, (c_, _r) in rep.items()} == attendus and rien, "A65-05 : vignette hostile (autre type, trop lourde, trop grande, dimensions énormes, tronquée) : refusée, rien n'est écrit",
             {k: c_ for k, (c_, _r) in rep.items() if c_ != attendus[k]})
    lignes0 = len(n.hub.activite.liste(500))
    avant = {f_: os.stat(os.path.join(ph.dossier, f_)).st_mtime_ns for f_ in ("index.json", "albums.json")}
    oct0 = ph.liste()["octets"]
    sans_code = http("POST", url, entetes=ECRAN, brut=jpeg(1))
    c1, r1 = http("POST", url, entetes=J, brut=sale)
    c2, r2 = http("POST", url, entetes=J, brut=jpeg(9))
    sur = open(os.path.join(ph.dossier, N + ".v.jpg"), "rb").read()
    servi = http("GET", url, entetes=J)[1]
    verifier("W2", sans_code[0] == 401 and sans_code[1].get("preuve_forte") is True and (c1, r1["deja"], c2, r2["deja"]) == (200, False, 200, True) and sur == servi == PH.analyser(sale)["octets"]
             and not any(x in sur for x in SECRETS + (b"commentair", b"script", b"Exif")) and oct(os.stat(os.path.join(ph.dossier, N + ".v.jpg")).st_mode & 0o777) == "0o600",
             "A65-05 : vignette nettoyée comme une photo (EXIF, position, commentaire, suite du fichier retirés), 0600 ; code PIN exigé ; déjà là : rien n'est réécrit", (c1, c2, len(sale), len(sur)))
    verifier("W3", ph.liste()["octets"] == oct0 + len(sur) and avant == {f_: os.stat(os.path.join(ph.dossier, f_)).st_mtime_ns for f_ in avant} and len(n.hub.activite.liste(500)) == lignes0
             and [p["vignette"] for p in ph.liste()["photos"] if p["id"] == N] == [True] and http("POST", "/api/photos/%s/vignette" % ("0" * 32), entetes=J, brut=jpeg(1))[0] == 404,
             "A65-05 : comptée dans la place ; ni l'index ni les albums réécrits ; pas de ligne au journal ; photo inconnue : 404")
    garde = PH.MAX_TOTAL
    ph.lire_vignette(N)
    P2 = ph.ajouter(png(5001))["id"]
    PH.MAX_TOTAL = ph.liste()["octets"] + 10
    q1 = erreur(ph.ajouter_vignette, P2, jpeg(2))
    PH.MAX_TOTAL = garde
    vrai_statvfs = s.statvfs
    s.statvfs = lambda p_: (10 ** 11, 10 ** 9)
    q2 = erreur(ph.ajouter_vignette, P2, jpeg(2))
    s.statvfs = vrai_statvfs
    s.m += 61
    J = {"X-YDZ-Jeton": http("POST", "/api/auth/connexion", {"pin": PIN})[1]["jeton"]}
    rafale = [http("POST", "/api/photos/%s/vignette" % ("0" * 32), entetes=J, brut=jpeg(1))[0] for _ in range(62)]
    verifier("W4", (q1, q2) == ("quota", "disque_plein") and rafale == [404] * 60 + [429] * 2, "A65-05 : mêmes 2 Go et même réserve de disque que les photos ; 60 vignettes par minute et par client", (q1, q2, rafale.count(429)))
    # le verrou d'inactivité : fabriquer des vignettes en tâche de fond ne garde pas la session ouverte
    vu = [x["vu"] for x in n.hub.auth.sessions.values()]
    s.m += 70
    http("POST", url, entetes=J, brut=jpeg(1)), http("GET", url, entetes=J), http("GET", "/api/photos", entetes=J)
    verifier("W5", [x["vu"] for x in n.hub.auth.sessions.values()] == vu, "A65-05 : envoyer ou lire des vignettes ne repousse pas le verrou d'inactivité de la session")
    # sur le disque : contenu remplacé, lien, orpheline ; redémarrage ; suppression avec la photo
    fv = os.path.join(ph.dossier, N + ".v.jpg")
    mauvais = []
    for poser in (lambda: open(fv, "wb").write(jpeg(1, tiff())), lambda: open(fv, "wb").write(b"x" * len(sur)), lambda: open(fv, "wb").write(dims(5000, 4000)), lambda: os.symlink("/etc/passwd", fv), lambda: os.mkfifo(fv)):
        if os.path.lexists(fv):
            os.unlink(fv)
        ph.vignettes.pop(N, None)
        ph.ajouter_vignette(N, sale)
        os.unlink(fv)
        poser()
        if os.path.isfile(fv) and not os.path.islink(fv):
            ph.vignettes[N] = os.path.getsize(fv)
        mauvais.append((erreur(ph.lire_vignette, N), os.path.lexists(fv), N in ph.vignettes, erreur(ph.ajouter_vignette, N, sale)))
    verifier("W6", mauvais == [("vignette", False, False, None)] * 5 and "root" in open("/etc/passwd").read() and ph.lire(N).donnees,
             "A65-05 : vignette remplacée sur le disque (métadonnées, octets, grandes dimensions, lien, tube) : jamais servie, effacée, refabricable ; la photo reste", mauvais)
    # B65-03 : photo retirée normalement pendant qu'on lit sa vignette : rien au journal ; vignette vraiment changée : une ligne
    compte_ = lambda: sum("Vignette d'une photo du cadre effacée" in (x.get("texte") or "") for x in n.hub.activite.liste(500))    # noqa: E731
    P4 = ph.ajouter(png(5002))["id"]
    ph.ajouter_vignette(P4, jpeg(4))
    vraie_lecture, j0 = PH.Photos._lire_fichier, compte_()

    def retiree(fd, nom, attendu=None, maxi=PH.MAX_OCTETS):
        if P4 in ph.index:
            ph.supprimer(P4)
        return vraie_lecture(fd, nom, attendu=attendu, maxi=maxi)
    PH.Photos._lire_fichier = staticmethod(retiree)
    e4 = erreur(ph.lire_vignette, P4)
    PH.Photos._lire_fichier = staticmethod(vraie_lecture)
    j1 = compte_()
    open(fv, "wb").write(b"x")
    e5 = erreur(ph.lire_vignette, N)
    j2 = compte_()
    ph.ajouter_vignette(N, sale)
    verifier("B65-03", (e4, e5, j1 - j0, j2 - j1) == ("vignette", "vignette", 0, 1), "journal : une ligne seulement quand la vignette est réellement écartée", (j0, j1, j2))
    v_ = [http("GET", "/api/photos/%s%s?v=%s" % (N, x, y), entetes=J)[0] for x in ("", "/vignette") for y in ("abc", "", "%00%0a&v=2")]
    verifier("B65-04", v_ == [200] * 6, "le paramètre « v » des adresses d'images est ignoré par la tour", v_)
    os.unlink(os.path.join(ph.dossier, P2 + ".png"))
    open(os.path.join(ph.dossier, P2 + ".v.jpg"), "wb").write(jpeg(1))
    open(os.path.join(ph.dossier, "e" * 32 + ".v.jpg"), "wb").write(jpeg(1))
    os.symlink("/etc/passwd", os.path.join(ph.dossier, "d" * 32 + ".v.jpg"))
    p3 = PH.Photos(n.hub, dossier=ph.dossier)
    l3 = p3.liste()
    reste = {f_ for f_ in os.listdir(ph.dossier) if f_.endswith(".v.jpg")}
    p3.supprimer(N)
    apres = {f_ for f_ in os.listdir(ph.dossier) if N in f_}
    p3.supprimer(tout=True)
    verifier("W7", l3["nombre"] == 6 and all(p["vignette"] for p in l3["photos"]) and reste == {k + ".v.jpg" for k in ids + [N]} and apres == set()
             and sorted(os.listdir(ph.dossier)) == ["albums.json", "index.json"] and p3.liste()["octets"] == 0,
             "A65-05 : après un redémarrage, vignettes retrouvées, orphelines effacées ; retirer une photo (ou tout) retire sa vignette", sorted(reste)[:2])

    # ================================================================================ 9. A65-08, A65-09, simulation
    fam, coeur = "\U0001F468\u200d\U0001F469\u200d\U0001F467", "\u2764\ufe0f\u200d\U0001F525"
    noms = {"\u3164\u3164": None, "\u2800": None, "\u115f\u1160": None, "\uffa0 \u034f": None, "\u0301\u0301": None, "\u200d": None, "\u00a0": None, "abc\u202edef": "abcdef",
            fam: fam, "Nous " + fam: "Nous " + fam, coeur: coeur, "a\u200db": "ab", "\u200d" + fam + "\u200d": fam, "\U0001F44B\U0001F3FD": "\U0001F44B\U0001F3FD",
            "a" + "\u0301" * 39: "\u00e1" + "\u0301" * 4, "جدة": "جدة", "e\u0301te\u0301": "été", "2024": "2024", "!": "!", "x" * 39 + fam: "x" * 39 + "\U0001F468"}
    faux = {k: PH.nom_album(k) for k, v in noms.items() if PH.nom_album(k) != v}
    verifier("N1", not faux, "A65-08 : noms invisibles refusés, 4 signes combinants au plus par lettre, émojis composés gardés (rien ne pend après la coupe à 40)", {ascii(k): ascii(v) for k, v in faux.items()})
    ph.index = None
    d_ = {"%08x" % i: {"n": x, "c": 1, "p": []} for i, x in enumerate(("Mamie", "MAMIE", "mamie", "Été", "E\u0301TE\u0301", "\u3164", "y" * 40, "Y" * 40))}
    open(os.path.join(ph.dossier, "albums.json"), "w").write(json.dumps({"albums": d_}))
    charges = [a_["nom"] for a_ in ph.liste()["albums"]]
    verifier("N2", sorted(charges) == sorted(["Mamie", "MAMIE (2)", "mamie (3)", "Été", "ÉTÉ (2)", "y" * 40, "Y" * 35 + " (2)"]) and len({PH.cle_nom(x) for x in charges}) == len(charges),
             "A65-08 : albums.json avec le même nom en majuscules et minuscules : renommés au chargement, aucun album perdu", charges)
    usine = {d_: (lambda r_: (r_["date"], r_["date_source"]))(ph.ajouter(jpeg(800 + i, tiff(date=d_.encode() + b" 00:00:00\x00"))))
             for i, d_ in enumerate(("1970:01:01", "1980:01:01", "1989:12:31", "1990:01:01", "2000:02:29"))}
    verifier("N3", usine == {"1970:01:01": ("2027-07-14", "ajout"), "1980:01:01": ("2027-07-14", "ajout"), "1989:12:31": ("2027-07-14", "ajout"), "1990:01:01": ("1990-01-01", "prise"), "2000:02:29": ("2000-02-29", "prise")},
             "A65-09 : dates d'usine (1970, 1980 : avant 1990) : jour de l'ajout", usine)
    s.m += 61
    fa = os.path.join(ph.dossier, "albums.json")
    AL = ph.regler_album({"creer": "Un"})["album"]
    ecrits = []
    PH.Photos._ecrire_json = staticmethod(lambda fd, nom, corps: (ecrits.append(nom), vrai(fd, nom, corps))[1])
    for x in ({"album": AL, "nom": "Un"}, {"album": AL, "ajouter": []}, {"album": AL, "retirer": [ids[0]]}, {"album": AL}):
        ph.regler_album(x)
    nuls = list(ecrits)
    ph.regler_album({"album": AL, "nom": "Deux"})
    PH.Photos._ecrire_json = staticmethod(vrai)
    os.unlink(fa)
    os.mkdir(fa)
    try:
        ph.regler_album({"creer": "Dossier"})
        dit = None
    except ApiError as ex:
        dit = (ex.code, ex.body()["erreur"])
    verifier("N4", nuls == [] and ecrits == ["albums.json"] and dit and dit[0] == "albums" and "n'est pas un fichier" in dit[1] and "disque plein" not in dit[1],
             "A65-09 : demande qui ne change rien : aucune écriture ; albums.json devenu un dossier : message juste", (nuls, dit))
    os.rmdir(fa)
    # simulation : dossier sous TMPDIR, créé au premier envoi, effacé à l'arrêt et en fin de programme
    code_sim = """
import os, sys, tempfile
sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
from ydz import photos as PH
class S: sim = sys.argv[2] == "sim"
class H: sys = S()
S.now = staticmethod(lambda: 1.8e9); S.statvfs = staticmethod(lambda p: None)
if not S.sim: PH.DOSSIER = sys.argv[4]
a, b = PH.Photos(H()), PH.Photos(H())
L = lambda: sorted(x for x in os.listdir(tempfile.gettempdir()) if x.startswith("ydz-cadre-photo-sim-"))
n0 = len(L())
j = open(sys.argv[3], "rb").read()
a.ajouter(j); n1 = len(L())
b.ajouter(j) if S.sim else None
a.arreter()
print(n0, n1, len(L()), os.path.isdir(a.dossier))
"""
    ici, vrai_d = os.path.join(TMP, "tmpdir"), os.path.join(TMP, "vrai-demon")
    os.makedirs(ici)
    open(os.path.join(TMP, "j.jpg"), "wb").write(jpeg(3))
    sorties = [subprocess.run([sys.executable, "-c", code_sim, os.path.join(BASE, "lib"), m_, os.path.join(TMP, "j.jpg"), vrai_d], env=dict(os.environ, TMPDIR=ici), capture_output=True, text=True).stdout.split()
               for m_ in ("sim", "vrai")]
    verifier("N5", sorties == [["0", "1", "1", "False"], ["0", "0", "0", "True"]] and os.listdir(ici) == [] and len(os.listdir(vrai_d)) == 2,
             "simulation : dossier créé sous TMPDIR au premier envoi, effacé à l'arrêt et à la fin du programme ; le vrai dossier n'est jamais effacé", sorties)
finally:
    if srv is not None:
        srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)
print("\n%d échec(s)%s" % (len(echecs), " : " + ", ".join(echecs) if echecs else ""))
sys.exit(1 if echecs else 0)

#!/usr/bin/env python3
"""Régression 1.0.65 — écran et cadre photo : dates, albums, photo du jour, réglages, photos dans la sauvegarde.

    python3 securite/regression/1.0.65-cadre.py [dossier src]

Démon simulé EN MÉMOIRE (horloge fausse, port libre de 127.0.0.1), jamais ydzd --sim. Le dossier des photos est un vrai
dossier temporaire ; openssl est le vrai ; smbclient est un faux (un dossier tient lieu de PC). Vérifie :
  * date de prise de vue lue dans l'EXIF (JPEG, PNG, WebP ; petit et gros boutiste) puis RETIRÉE : ni date, ni position GPS,
    ni marque dans les octets gardés et servis ; dates hostiles ou absurdes refusées (repli : jour de l'ajout) ;
  * index 1.0.60 repris sans rien perdre ni réécrire ; index et albums hostiles ; tailles maximales ;
  * albums : bornes, noms hostiles, doublons, photo supprimée retirée des albums, album supprimé, une écriture par demande ;
  * photo du jour : stable toute la journée et après un redémarrage, « ce jour-là les années passées » d'abord ;
  * accès : rien sans session, rien pour les visiteurs, écran de la tour en lecture seule, jeton de raccourci refusé ;
  * sauvegarde : photos exclues par défaut, preuve forte pour les inclure, taille annoncée = taille mise, droits 0700/0600 à la
    restauration, archive vérifiée, place insuffisante (la configuration part quand même), photo abîmée jamais emportée.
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
    rafale = [erreur(ph.regler_album, {"album": A, "nom": "Mer"}, client="1.2.3.4") for _ in range(62)]
    verifier("L5", c21 == "plein" and rafale[:60] == [None] * 60 and rafale[60:] == ["trop_vite"] * 2, "20 albums au plus ; 60 demandes par minute et par client", c21)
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
    ecran_non += [http("POST", "/api/photos/supprimer", {"id": ID}, ECRAN), http("POST", "/api/sauvegarde", {"inclure_photos": True}, ECRAN)]
    verifier("H1", c1 == 200 and anon == [401] * 6 and ecran == [200, 200] and all(x[0] == 401 and x[1].get("preuve_forte") is True for x in ecran_non)
             and http("GET", "/api/photos", entetes=J)[1]["albums"][0]["photos"] == [ID],
             "anonyme : 401 partout ; écran de la tour : lecture seule (ranger, retirer, inclure dans la sauvegarde demandent le code)", (anon, ecran, [x[0] for x in ecran_non]))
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

    # ================================================================================ 6. sauvegarde
    PC = os.path.join(TMP, "pc")
    os.makedirs(PC)
    CONFIG = os.path.join(TMP, "config-etc")
    os.makedirs(CONFIG)
    open(os.path.join(CONFIG, "ydz.conf"), "w").write("noeuds=forge\n")
    appels = []

    def run_sv(argv, input=None, timeout=30, env=None):
        appels.append((list(argv), timeout))
        if argv[0] == "openssl":
            return System.run(s, argv, input=input, timeout=timeout, env=env)
        if argv == ["smbclient", "--help"]:
            return Res(0, "--client-protection=sign|encrypt|off", "")
        if argv[0] == "smbclient":
            cmd = argv[-1]
            if cmd.startswith("put "):
                shutil.copy(cmd.split('"')[1], os.path.join(PC, cmd.split('"')[3]))
            return Res(0, "", "")
        return Res(0, "", "")

    def processus_sv(argv, env=None, erreurs=False):
        appels.append((list(argv), None))
        if argv[0] == "prlimit":                                  # le vrai prlimit, un faux « smbclient get » (cp)
            c_ = argv[-1].split('"')
            i = argv.index("--")
            argv = argv[:i + 1] + ["cp", os.path.join(PC, c_[1]), c_[3]]
        return System.processus(s, argv, env=env, erreurs=erreurs)
    vrai_run = s.run
    s.run, s.processus = run_sv, processus_sv
    sv = n.hub.sauvegarde
    sv.sources = (CONFIG,)
    sv.pc_allume = lambda r_: True
    sv.regler({"hote": "192.168.1.23", "actif": True})
    s.statvfs = lambda p_: (10 ** 11, 6 * 10 ** 10)
    alertes = []
    n.hub.relais.append(alertes.append)

    def contenu():
        """(entrées de la dernière archive du PC : nom -> (mode, type, taille, uid), chemin du .tar.gz déchiffré)"""
        f = os.path.join(PC, sv.derniere()["fichier"])
        clair = os.path.join(TMP, "clair.tar.gz")
        subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-in", f, "-out", clair, "-pass", "env:P"],
                       check=True, env=dict(os.environ, P=sv.reglages()["phrase"]))
        with tarfile.open(clair) as t_:
            return {m.name: (oct(m.mode), m.type, m.size, m.uid) for m in t_}, clair
    ids = [ph_["id"] for ph_ in (n.hub.photos.ajouter(png(3000 + i, tiff(), bourre=150_000)) for i in range(6))]
    alb = n.hub.photos.regler_album({"creer": "Vacances", "photos": ids[:2]})["album"]
    dossier = n.hub.photos.dossier
    sv.lancer(manuel=False)
    e0, _ = contenu()
    d0 = sv.status(complet=True)
    verifier("S1", SA.DEFAUTS["inclure_photos"] is False and d0["inclure_photos"] is False and not any("cadre-photo" in k for k in e0) and "ydz-sauvegarde.json" in e0
             and d0["derniere"]["photos"] is None and SA.exclu("/var/lib/ydz/cadre-photo") and SA.exclu("/var/lib/ydz/cadre-photo/index.json"),
             "par défaut : aucune photo dans l'archive, le dossier reste exclu du parcours", sorted(e0)[:4])
    p = d0["photos_cadre"]
    vraie = sum(os.path.getsize(os.path.join(dossier, f)) for f in os.listdir(dossier) if not f.endswith(".json"))
    verifier("S2", p["nombre"] == 6 and p["octets"] == vraie and p["octets_pc"] == 7 * vraie and p["place_ok"] is True, "taille annoncée avant d'activer = taille réelle des photos", (p["octets"], vraie))
    phrases = {h: SA.chemin_reseau(h, "192.168.1.41")[0] for h in ("192.168.1.23", "192.168.8.2", "10.0.0.4", "100.101.102.103", "82.64.1.2", None, "999.1.1.1", "x")}
    verifier("S3", phrases == {"192.168.1.23": "maison", "192.168.8.2": "autre", "10.0.0.4": "autre", "100.101.102.103": "tailscale", "82.64.1.2": "internet", None: "inconnu", "999.1.1.1": "inconnu", "x": "inconnu"}
             and "n'use pas la 4G" in p["chemin_texte"], "chemin réseau : « ça reste dans la maison » seulement pour un PC sur le même réseau que la tour", phrases)
    c1, _ = http("POST", "/api/sauvegarde", {"inclure_photos": "oui"}, J)
    c2, r2 = http("POST", "/api/sauvegarde", {"inclure_photos": True}, J)
    s.t += 100
    sv.lancer(manuel=False)
    e1, clair = contenu()
    d1 = sv.status(complet=True)
    dans = {k: v for k, v in e1.items() if "cadre-photo" in k}
    verifier("S4", c1 == 400 and c2 == 200 and r2["inclure_photos"] is True and dans.get("var/lib/ydz/cadre-photo", (0, 0))[:2] == ("0o700", tarfile.DIRTYPE)
             and {k.rsplit("/", 1)[1] for k in dans if k.count("/") == 4} == {i + ".png" for i in ids} | {"index.json", "albums.json"}
             and all(v[0] == "0o600" and v[1] == tarfile.REGTYPE and v[3] == 0 for k, v in dans.items() if k.count("/") == 4) and d1["derniere"]["photos"] == 6,
             "avec le code : les 6 photos, l'index et les albums, en 0600 dans un dossier 0700, à root", len(dans))
    verifier("S5", d1["derniere"]["verifiee"] == "oui" and d1["controles"][0]["resultat"] == "oui" and d1["controles"][0]["fichiers"] == len(e1)
             and len(d1["controles"][0]["relu"]) == 5 and any(a_[0][:2] == ["prlimit", "--fsize=%d" % (sv.derniere()["taille_envoi"] + SA.MARGE_RELECTURE)] for a_ in appels),
             "archive avec photos relue sur le PC, empreinte comparée, déchiffrée, listée ; compte rendu juste ; prlimit à la taille envoyée", d1["controles"][0])
    # restauration : le démon relit les photos restaurées, droits compris
    rest = os.path.join(TMP, "restaure")
    os.makedirs(rest)
    subprocess.run(["tar", "-xzf", clair, "-C", rest], check=True, stderr=subprocess.DEVNULL)
    d_r = os.path.join(rest, "var/lib/ydz/cadre-photo")
    pr = PH.Photos(n.hub, dossier=d_r)
    lr = pr.liste()
    verifier("S6", oct(os.stat(d_r).st_mode & 0o777) == "0o700" and lr["nombre"] == 6 and {x["date"] for x in lr["photos"]} == {"2024-07-14"} and next(x["photos"] for x in lr["albums"] if x["id"] == alb) == ids[:2]
             and pr.lire(ids[0]).donnees == n.hub.photos.lire(ids[0]).donnees and oct(os.stat(dossier).st_mode & 0o777) == "0o700",
             "restauration avec tar : dossier 0700, photos acceptées par le démon, dates et albums retrouvés ; le dossier d'origine garde ses droits")
    # contenu hostile dans le dossier : jamais emporté
    os.symlink("/etc/shadow", os.path.join(dossier, "e" * 32 + ".jpg"))
    open(os.path.join(dossier, ".envoi-0123456789abcdef.tmp"), "wb").write(b"x" * 1000)
    f0 = os.path.join(dossier, ids[0] + ".png")
    b0 = open(f0, "rb").read()
    open(f0, "wb").write(b0[:-20] + b"Y" * 20)                      # même taille, autre contenu
    os.unlink(os.path.join(dossier, ids[1] + ".png"))
    os.symlink("/etc/passwd", os.path.join(dossier, ids[1] + ".png"))
    s.t += 100
    sv.lancer(manuel=False)
    e2, _ = contenu()
    noms = {k.rsplit("/", 1)[1] for k in e2 if "cadre-photo/" in k}
    verifier("S7", noms == {i + ".png" for i in ids[2:]} | {"index.json", "albums.json"} and sv.derniere()["photos"] == 4 and sv.derniere()["verifiee"] == "oui",
             "photo modifiée, liens symboliques, fichier temporaire : jamais dans l'archive ; le nombre annoncé est celui des photos mises", len(noms))
    # place insuffisante : la configuration part quand même
    s.statvfs = lambda p_: (10 ** 11, 10 ** 9)
    al0 = len(alertes)
    for _ in range(2):
        s.t += 100
        sv.lancer(manuel=False)
    e3, _ = contenu()
    d3 = sv.status(complet=True)
    al3 = [x["texte"] for x in alertes[al0:] if "photos du cadre" in x["texte"]]
    verifier("S8", d3["derniere"]["ok"] and d3["derniere"]["photos_absentes"] == "place" and d3["derniere"]["photos"] is None and not any("cadre-photo" in k for k in e3) and "ydz-sauvegarde.json" in e3
             and d3["photos_cadre"]["place_ok"] is False and len(al3) == 1 and "sans les photos" in al3[0] and d3["derniere"]["verifiee"] == "oui",
             "pas assez de place sur la tour : la configuration est sauvegardée sans les photos, c'est dit, une seule alerte", al3)
    s.statvfs = lambda p_: (10 ** 11, 6 * 10 ** 10)
    # dossier des photos refusé (ouvert aux autres) : pareil
    os.chmod(dossier, 0o755)
    s.t += 100
    sv.lancer(manuel=False)
    d4 = sv.derniere_publique()
    os.chmod(dossier, 0o700)
    verifier("S9", d4["ok"] and d4["photos_absentes"] == "illisible" and d4["verifiee"] == "oui", "dossier des photos refusé : la configuration part quand même, et c'est dit", (d4["photos"], d4["photos_absentes"]))
    # délai du chiffrement selon la taille ; une grosse archive a le temps
    delais = [t_ for a_, t_ in appels if a_[:2] == ["openssl", "enc"] and "-d" not in a_]
    gros = os.path.join(TMP, "gros")
    with open(gros, "wb") as f_:
        f_.truncate(2_100_000_000)
    vus = []
    s.run = lambda argv, input=None, timeout=30, env=None: (vus.append(timeout), Res(0, "", ""))[1]
    sv._chiffrer(gros, gros + ".enc", "x")
    s.run = vrai_run
    verifier("S10", all(600 <= x < 610 for x in delais) and vus == [1020] and SA.CLAIR_MAX > 2.1e9 and not os.listdir(SA.DOSSIER_TMP),
             "chiffrement : 10 min pour une petite archive, 17 min pour 2,1 Go ; dossier de travail vidé", (delais[:2], vus))
    restes = ["ydz-forge-20270310-120000.tar.gz", "ydz-forge-20270310-120000.tar.gz.enc", "autre.txt"]
    for x in restes:
        open(os.path.join(SA.DOSSIER_TMP, x), "w").write("x")
    nouveau(s=s)
    verifier("S11", os.listdir(SA.DOSSIER_TMP) == ["autre.txt"],
             "coupure de courant pendant une sauvegarde : l'archive restée (en clair ou chiffrée) est effacée au démarrage")
finally:
    if srv is not None:
        srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)
print("\n%d échec(s)%s" % (len(echecs), " : " + ", ".join(echecs) if echecs else ""))
sys.exit(1 if echecs else 0)

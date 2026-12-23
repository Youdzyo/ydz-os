"""Cadre photo (1.0.60) : les photos de Justin sur l'écran de la tour, comme un cadre numérique.

Où : DOSSIER (/var/lib/ydz/cadre-photo), dans l'état du démon (StateDirectory=ydz de l'unité ydzd, 0700, root) : le
service peut y écrire sans changer l'unité (ProtectSystem=true laisse /var écrivable). A60-01 : surtout PAS sous
/srv/ydz, que les apps Docker montent dans leurs conteneurs ; apps.check_settings refuse d'ailleurs tout chemin de
réglage d'app qui vaut, contient ou est contenu dans /var/lib/ydz ou ce dossier. Le dossier est en 0700, chaque photo
en 0600 : seul le démon les lit, et il les sert par l'API (session PIN, ou écran de la tour), jamais par l'espace
visiteurs ni anonymement. Les photos ne sont PAS dans la sauvegarde vers le PC (sauvegarde.EXCLUS : jusqu'à 2 Go) :
les originaux restent sur le téléphone. B60-01 : le démon ne lit, ne déplace, ne copie et ne supprime JAMAIS rien
sous l'ancien emplacement de développement /srv/ydz/cadre-photo (jamais publié) : un conteneur aurait pu le préparer.
Le dossier neuf est créé par le démon lui-même (mkdir 0700), puis ouvert en O_DIRECTORY | O_NOFOLLOW et vérifié
(propriétaire = le démon, aucun droit pour les autres) ; sinon, refus propre.

Comment : un fichier par requête (POST /api/photos, corps brut, 12 Mo au plus, lu seulement APRÈS le contrôle d'accès :
voir server.py). Le type est reconnu à ses OCTETS (jamais au nom du fichier ni au Content-Type annoncé) : JPEG
(ligne de base, étendu ou progressif), PNG, WebP — rien d'autre (ni SVG, ni GIF, ni HEIC, ni image animée). Le démon ne
décode pas l'image : il parcourt seulement sa structure (segments JPEG, blocs PNG avec leur CRC, blocs RIFF du WebP),
lit les dimensions dans l'en-tête (24 mégapixels au plus : une photo plus grande ralentirait l'écran du Pi ; pas de
bombe de décompression) et refuse un fichier tronqué ou mal formé. A60-06 : on ne GARDE qu'une liste blanche ; le
reste est retiré (une photo légitime avec un bloc exotique passe quand même) :
  - JPEG : DQT, DHT, DRI, SOF0/1/2, SOS (et ses données), APP0 JFIF (sans miniature), APP2 ICC_PROFILE, APP14 Adobe
    (12 octets) ; plus un segment EXIF neuf qui ne contient que l'orientation (lue dans l'EXIF d'origine). Tout le reste
    (EXIF et sa position GPS, XMP, IPTC, MPF, commentaires…) est retiré, ainsi que tout ce qui suit la fin de l'image.
    Marqueurs réservés ou propres aux JPEG que l'écran n'affiche pas : refus ;
  - PNG : IHDR, PLTE, tRNS, IDAT, IEND, gAMA, cHRM, sRGB, iCCP, sBIT, bKGD, pHYs ; le reste (texte, EXIF…) est retiré,
    et tout ce qui suit IEND ; une image animée (APNG) est refusée ;
  - WebP : VP8X (drapeaux corrigés), ICCP, ALPH, VP8/VP8L ; EXIF, XMP et blocs inconnus retirés, rien après le RIFF.
Les pixels ne sont jamais touchés (pas de recompression).

Le nom d'origine n'est JAMAIS utilisé : le fichier s'appelle <empreinte>.<extension> (32 caractères hexadécimaux de
SHA-256 du fichier nettoyé, extension d'après le type reconnu). Écriture atomique dans le dossier ouvert une fois
(O_DIRECTORY | O_NOFOLLOW) : fichier temporaire créé en O_EXCL | O_NOFOLLOW (0600), fsync, puis lien dur vers le nom
final, qui échoue si ce nom existe déjà (jamais d'écrasement). Aucun chemin ne vient du client ; aucun lien symbolique
n'est suivi ; toute lecture ouvre en O_NOFOLLOW | O_NONBLOCK et vérifie S_ISREG sur le descripteur (A60-02 : un tube
nommé ne bloque rien). A60-04 : avant de servir une photo, sa taille réelle et son en-tête (type, dimensions) sont
revérifiés contre l'index ; un écart l'écarte (404, retirée de l'index, ligne au journal).

Bornes : 500 photos, 2 Go en tout, et jamais quand le disque est presque plein (après l'écriture, il doit rester au
moins 1 Go et 10 % du disque). Deux envois traités à la fois au plus ; 40 envois par minute et par client.

Index : index.json dans le même dossier, écrit à chaque ajout ou suppression seulement. Abîmé ou absent, il est
reconstruit à partir des fichiers présents (mêmes contrôles), A60-05 : au plus 600 fichiers relus et 20 s, HORS du
verrou des photos et jamais depuis /api/etat (resume() ne lit que ce qui est en mémoire). Fichiers temporaires
orphelins (démon tué pendant un envoi) supprimés au chargement (A60-09).

1.0.65, dates : la date de prise de vue est lue dans l'EXIF AVANT son retrait, vérifiée strictement (vraie date, entre
1990 et demain : avant, c'est un appareil à l'horloge remise à zéro) et gardée UNIQUEMENT dans l'index, au jour près ({"d": "AAAA-MM-JJ", "ds": "p"}) ; à défaut, le jour de
l'ajout ("ds": "a"). Jamais l'heure, jamais la position GPS (elle n'est même pas lue), jamais rien dans le fichier servi.
Une photo d'un index 1.0.60 (sans « d ») prend son jour d'ajout, en mémoire ; l'index n'est réécrit qu'au prochain
changement.

1.0.65, albums : ceux par mois et par année se déduisent des dates (rien à garder). Les albums de Justin sont dans
albums.json, à part de l'index (ajouter une photo ne réécrit pas les albums) : 20 au plus, nom nettoyé de 40 caractères,
des identifiants de photos connues seulement. Une demande = une écriture au plus (aucune si rien ne change), même pour 500 photos ; 20
demandes par minute et par client. La tour ne reconnaît ni visages ni lieux : c'est Justin qui range.

1.0.65, vignettes (A65-05) : <identifiant de la photo>.v.jpg, à côté de la photo : un JPEG de 360 px et 60 Ko au plus,
fabriqué par le NAVIGATEUR qui envoie la photo (ou plus tard par la page Réglages) ; le démon ne décode toujours rien, il
l'analyse et la nettoie comme une photo (analyser_vignette), à l'arrivée puis de nouveau avant de la servir. Elle compte dans
les 2 Go, part avec sa photo ; une vignette abîmée ou orpheline est effacée (elle se refabrique). Les vignettes connues ne
sont pas dans l'index (en mémoire, d'après les fichiers présents) : en ajouter une ne réécrit rien d'autre.

1.0.65, écran de la tour (A65-03) : sans session PIN, l'écran ne reçoit que ce que le réglage galerie_ecran permet : ce que
le cadre joue (défaut), tout, ou rien (« eteinte » : seulement les identifiants que le cadre joue, pour le diaporama). Le
filtre est ici (liste, lire, lire_vignette, photo_du_jour, pour_ecran) : la page n'a rien à cacher, elle ne reçoit pas le reste.

Ce que le cadre joue quand sa source ne donne rien (A65-03b à d) :
  - un ALBUM de Justin est un choix de vie privée : vide, ou introuvable (état ancien ou abîmé), le cadre ne joue RIEN et
    l'écran sans code ne voit rien ; il ne retombe jamais sur toutes les photos. Supprimer l'album que le cadre joue met le
    réglage sur « tout », explicitement (c'est fait sous code, et la confirmation le dit) ;
  - une source PAR DATE (mois, année, « ce mois-ci les années passées ») n'en est pas un : vide (un mois sans souvenir), le
    cadre rejoue toutes les photos ; l'écran sans code les voit donc toutes, sans les noms d'albums. C'est voulu.
"""
import atexit
import calendar
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import struct
import tempfile
import threading
import time
import unicodedata
import zlib

from .core import ApiError

DOSSIER = "/var/lib/ydz/cadre-photo"
ANCIEN_DOSSIER = "/srv/ydz/cadre-photo"     # B60-01 : jamais lu ni touché ; seulement refusé comme réglage d'app
INDEX = "index.json"
ALBUMS = "albums.json"                 # 1.0.65 : albums de Justin (20 au plus)
MAX_ALBUMS, MAX_NOM_ALBUM = 20, 40
MAX_FICHIER_ALBUMS = 1024 * 1024       # 20 albums × 500 identifiants × 35 octets = 350 Ko au plus
DEBIT_ALBUMS = 20                      # demandes sur les albums, par minute et par client
MAX_COMBINANTS = 4                     # accents et autres signes combinants par lettre, dans un nom d'album (A65-08)
ANNEE_MIN = 1990                       # A65-09 : avant, c'est la date d'usine d'un appareil (1970, 1980) : jour de l'ajout
MAX_VIGNETTE, COTE_VIGNETTE = 60 * 1024, 360       # A65-05 : une vignette, au plus (octets, pixels de côté)
DEBIT_VIGNETTES = 60                   # vignettes envoyées, par minute et par client
MAX_OCTETS = 12 * 1024 * 1024          # une photo (corps de la requête)
MAX_PHOTOS = 500
MAX_TOTAL = 2 * 1000 ** 3              # 2 Go en tout
MAX_PIXELS = 25_000_000                # « 24 mégapixels » : un iPhone récent fait 5712 × 4284 = 24,5 (A60-07 : au-delà, l'écran du Pi peine)
MAX_COTE = 30000
LIBRE_MIN = 1000 ** 3                  # il reste au moins 1 Go…
LIBRE_PCT = 10                         # … et 10 % du disque après l'écriture
DEBIT_FENETRE, DEBIT_MAX = 60, 40      # envois par minute et par client
EN_MEME_TEMPS = 2                      # envois traités en même temps (corps de 12 Mo en mémoire)
MAX_SEGMENTS = 20000                   # segments JPEG / blocs PNG ou WebP parcourus, au plus

TYPES = {"jpeg": ("jpg", "image/jpeg"), "png": ("png", "image/png"), "webp": ("webp", "image/webp")}
RE_ID = re.compile(r"[0-9a-f]{32}")
RE_FICHIER = re.compile(r"([0-9a-f]{32})\.(jpg|png|webp)")
RE_VIGNETTE = re.compile(r"([0-9a-f]{32})\.v\.jpg")
RE_ALBUM = re.compile(r"[0-9a-f]{8}")
RE_JOUR = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
RE_DATE_EXIF = re.compile(rb"([0-9]{4}):([0-9]{2}):([0-9]{2}) [0-9]{2}:[0-9]{2}:[0-9]{2}")
# contrôles, sens d'écriture, largeur nulle, et (A65-08) signes qui s'affichent vides (remplissages hangul, braille vide…) ;
# U+200D et U+FE0F restent ici : _composer ne les garde qu'à leur place, dans un émoji
RE_NOM_SALE = re.compile(r"[\x00-\x1f\x7f-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b\u200c\u200e\u200f"
                         r"\u2028-\u202e\u2060-\u206f\u2800\u3164\ufe00-\ufe0e\ufeff\uffa0\ufff0-\uffff\ud800-\udfff"
                         r"\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")
RE_TMP = re.compile(r"\.(envoi|index|albums)-[0-9a-f]{16}\.tmp")
MAX_RELUS, MAX_RELUS_S = 600, 20.0     # A60-05 : reconstruction de l'index bornée
EXT_TYPE = {v[0]: k for k, v in TYPES.items()}


class ImageRefusee(ValueError):
    def __init__(self, code, message):
        ValueError.__init__(self, message)
        self.code, self.message = code, message


def _refus(code, message):
    raise ImageRefusee(code, message)


def _bornes(l, h):
    if not (1 <= l <= MAX_COTE and 1 <= h <= MAX_COTE):
        _refus("dimensions", "Dimensions de l'image impossibles (%d × %d)." % (l, h))
    if l * h > MAX_PIXELS:
        _refus("trop_de_pixels", "Image trop grande : %d × %d pixels (24 mégapixels au plus : envoie-la en taille normale)." % (l, h))


# ------------------------------------------------------------------------------------------------ JPEG
SOF_AFFICHES = (0xC0, 0xC1, 0xC2)      # ligne de base, séquentiel étendu, progressif (ce que Chromium affiche)
SOF_TOUS = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def orientation_exif(seg):
    """Orientation (1 à 8) lue dans un segment APP1 « Exif », ou None. Chaque lecture est bornée."""
    if not seg.startswith(b"Exif\x00\x00") or len(seg) < 14:
        return None
    t = seg[6:]
    if t[:4] == b"II*\x00":
        o = "<"
    elif t[:4] == b"MM\x00*":
        o = ">"
    else:
        return None
    try:
        (ifd,) = struct.unpack(o + "I", t[4:8])
        if ifd < 8 or ifd + 2 > len(t):
            return None
        (n,) = struct.unpack(o + "H", t[ifd:ifd + 2])
        for i in range(min(n, 256)):
            p = ifd + 2 + 12 * i
            if p + 12 > len(t):
                return None
            tag, typ, cnt = struct.unpack(o + "HHI", t[p:p + 8])
            if tag == 0x0112 and typ == 3 and cnt == 1:
                (v,) = struct.unpack(o + "H", t[p + 8:p + 10])
                return v if 1 <= v <= 8 else None
    except struct.error:
        return None
    return None


def jour_valide(a, m, j, maxi=None):
    """« AAAA-MM-JJ » si c'est un vrai jour du calendrier, de 1990 à `maxi` (un « AAAA-MM-JJ » lui aussi), sinon None."""
    if not (ANNEE_MIN <= a <= 9999 and 1 <= m <= 12 and 1 <= j <= calendar.monthrange(a, m)[1]):
        return None
    out = "%04d-%02d-%02d" % (a, m, j)
    return out if maxi is None or out <= maxi else None


def _entrees_ifd(t, o, ifd):
    """Entrées (étiquette, type, nombre, position de la valeur) d'un répertoire TIFF, 256 au plus, chaque lecture bornée."""
    if ifd < 8 or ifd + 2 > len(t):
        return
    (n,) = struct.unpack(o + "H", t[ifd:ifd + 2])
    for i in range(min(n, 256)):
        p = ifd + 2 + 12 * i
        if p + 12 > len(t):
            return
        yield struct.unpack(o + "HHI", t[p:p + 8]) + (p + 8,)


def date_exif(bloc):
    """1.0.65 : jour de la prise de vue (« AAAA-MM-JJ ») lu dans un bloc EXIF (avec ou sans l'en-tête « Exif »), ou None.
    Seules les étiquettes DateTimeOriginal (9003) et, à défaut, DateTimeDigitized (9004) sont lues : ni la position GPS, ni
    la marque, ni rien d'autre. Forme stricte « AAAA:MM:JJ HH:MM:SS », vrai jour du calendrier."""
    t = bloc[6:] if bloc[:6] == b"Exif\x00\x00" else bloc
    o = {b"II*\x00": "<", b"MM\x00*": ">"}.get(bytes(t[:4]))
    if o is None or len(t) < 8:
        return None
    trouve = {}
    try:
        (ifd0,) = struct.unpack(o + "I", t[4:8])
        for tag, typ, n, p in _entrees_ifd(t, o, ifd0):
            if tag == 0x8769 and typ == 4 and n == 1:
                (sous,) = struct.unpack(o + "I", t[p:p + 4])
                for tag2, typ2, n2, p2 in _entrees_ifd(t, o, sous):
                    if tag2 in (0x9003, 0x9004) and typ2 == 2 and n2 in (19, 20) and tag2 not in trouve:
                        (pos,) = struct.unpack(o + "I", t[p2:p2 + 4])
                        m = RE_DATE_EXIF.fullmatch(bytes(t[pos:pos + 19]))
                        if m:
                            trouve[tag2] = jour_valide(*(int(x) for x in m.groups()))
                break
    except struct.error:
        return None
    return trouve.get(0x9003) or trouve.get(0x9004)


def _emoji(c):
    """Pictogramme qui peut entrer dans un émoji composé (famille, cœur en feu…), couleurs de peau comprises."""
    return "\u2600" <= c <= "\u27bf" or "\u2b00" <= c <= "\u2bff" or "\U0001f000" <= c <= "\U0001faff" or c in "\u2194\u2195"


def _composer(v):
    """A65-08 : ne laisse U+200D (liant) qu'ENTRE deux émojis, U+FE0F (style émoji) que juste après un émoji, et 4 signes
    combinants (accents…) au plus par lettre, jamais sans lettre avant."""
    out, combinants = [], 0
    for i, c in enumerate(v):
        avant = out[-1] if out else ""
        if c == "\u200d":
            base = out[-2] if avant == "\ufe0f" and len(out) > 1 else avant
            if not (base and _emoji(base) and i + 1 < len(v) and _emoji(v[i + 1])):
                continue
        elif c == "\ufe0f":
            if not (avant and _emoji(avant)):
                continue
        elif unicodedata.category(c).startswith("M"):
            combinants += 1
            if combinants > MAX_COMBINANTS or not avant or avant == " ":
                continue
        else:
            combinants = 0
        out.append(c)
    return "".join(out)


def nom_album(v):
    """Nom d'album nettoyé (une ligne, sans caractère de contrôle, invisible ou de sens d'écriture) et borné, ou None s'il
    ne reste aucun caractère visible (lettre, chiffre, ponctuation ou symbole : A65-08)."""
    if not isinstance(v, str) or len(v) > 400:
        return None
    propre = " ".join(RE_NOM_SALE.sub("", unicodedata.normalize("NFC", v.replace("\t", " ").replace("\n", " "))).split())
    propre = _composer(_composer(propre)[:MAX_NOM_ALBUM]).strip()       # recoupé : rien ne pend après la coupe
    return propre if any(unicodedata.category(c)[0] in "LNPS" for c in propre) else None


def cle_nom(nom):
    """Ce qui rend deux noms d'album « pareils » : ni la casse, ni les liants invisibles ne comptent."""
    return unicodedata.normalize("NFC", nom.replace("\u200d", "").replace("\ufe0f", "").casefold())


def exif_orientation_seule(v):
    """Segment APP1 neuf qui ne porte QUE l'orientation (TIFF gros-boutiste, une entrée dans IFD0)."""
    tiff = b"MM\x00*\x00\x00\x00\x08" + struct.pack(">H", 1) + struct.pack(">HHIHH", 0x0112, 3, 1, v, 0) + b"\x00" * 4
    corps = b"Exif\x00\x00" + tiff
    return b"\xff\xe1" + struct.pack(">H", len(corps) + 2) + corps


RE_REMPLISSAGE = re.compile(rb"\xff+")
RE_MARQUEUR = re.compile(rb"\xff[^\x00\xd0-\xd7]")    # fin des données compressées (FF00 et RSTn en font partie)
JPEG_GARDES = (0xC4, 0xDB, 0xDD)                        # DHT, DQT, DRI


def _app_garde(m, seg):
    """A60-06 : les seuls APPn gardés (le reste est retiré) ; un JFIF perd sa miniature."""
    if m == 0xE0 and seg[:5] == b"JFIF\x00" and len(seg) >= 14:
        return b"\xff\xe0" + struct.pack(">H", 16) + seg[:12] + b"\x00\x00"
    if m == 0xE2 and seg.startswith(b"ICC_PROFILE\x00"):
        return b"\xff\xe2" + struct.pack(">H", len(seg) + 2) + seg
    if m == 0xEE and seg.startswith(b"Adobe") and len(seg) == 12:
        return b"\xff\xee" + struct.pack(">H", 14) + seg
    return None


def _jpeg(b, exif):
    n = len(b)
    sortie = [b"\xff\xd8"]
    i, sof, sos, orient, segments = 2, None, False, None, 0
    while True:
        segments += 1
        if segments > MAX_SEGMENTS:
            _refus("invalide", "JPEG mal formé (trop de segments).")
        if i >= n:
            _refus("tronque", "Fichier incomplet : la fin de l'image manque.")
        if b[i] != 0xFF:
            _refus("invalide", "JPEG mal formé.")
        i = RE_REMPLISSAGE.match(b, i).end()   # octets de remplissage (FF répétés), d'un coup
        if i >= n:
            _refus("tronque", "Fichier incomplet : la fin de l'image manque.")
        m = b[i]
        i += 1
        if m == 0xD9:                          # EOI : tout ce qui suit est jeté
            sortie.append(b"\xff\xd9")
            break
        if m in (0x00, 0x01, 0xD8) or 0xD0 <= m <= 0xD7:
            _refus("invalide", "JPEG mal formé (marqueur inattendu).")
        if m in SOF_TOUS and m not in SOF_AFFICHES:
            _refus("type", "Ce genre de JPEG (sans perte, hiérarchique ou arithmétique) n'est pas affiché par l'écran.")
        if not (m in SOF_AFFICHES or m in JPEG_GARDES or m == 0xDA or 0xE0 <= m <= 0xEF or m == 0xFE):
            _refus("type", "JPEG avec un marqueur réservé ou inconnu : refusé.")    # C8, CC, DC, DE, DF, F0-FD, 02-BF
        if i + 2 > n:
            _refus("tronque", "Fichier incomplet.")
        longueur = (b[i] << 8) | b[i + 1]
        if longueur < 2:
            _refus("invalide", "JPEG mal formé (segment vide).")
        if i + longueur > n:
            _refus("tronque", "Fichier incomplet.")
        seg = b[i + 2:i + longueur]
        brut = b"\xff" + bytes((m,)) + b[i:i + longueur]
        i += longueur
        if m in SOF_AFFICHES:
            if sof is not None or len(seg) < 6:
                _refus("invalide", "JPEG mal formé (en-tête d'image).")
            h, l = struct.unpack(">HH", seg[1:5])
            if h == 0:
                _refus("dimensions", "JPEG sans hauteur déclarée : refusé.")
            _bornes(l, h)
            sof = (l, h)
            sortie.append(brut)
        elif 0xE0 <= m <= 0xEF:
            if m == 0xE1 and orient is None:   # EXIF : retiré, l'orientation est gardée à part
                orient = orientation_exif(seg)
            if m == 0xE1 and not exif and seg[:6] == b"Exif\x00\x00":
                exif.append(seg)               # 1.0.65 : pour y lire le jour de prise de vue (index seulement)
            g = _app_garde(m, seg)
            if g:
                sortie.append(g)
        elif m == 0xFE:                        # commentaire : retiré
            pass
        elif m == 0xDA:                        # SOS : en-tête du balayage, puis données compressées jusqu'au marqueur suivant
            if sof is None:
                _refus("invalide", "JPEG mal formé (données avant l'en-tête).")
            sos = True
            sortie.append(brut)
            t = RE_MARQUEUR.search(b, i)
            if t is None:
                _refus("tronque", "Fichier incomplet : la fin de l'image manque.")
            sortie.append(b[i:t.start()])
            i = t.start()
        else:
            sortie.append(brut)                # DQT, DHT, DRI
    if sof is None or not sos:
        _refus("invalide", "JPEG sans image.")
    l, h = sof
    if orient and orient != 1:
        sortie.insert(2 if len(sortie) > 1 and sortie[1][:2] == b"\xff\xe0" else 1, exif_orientation_seule(orient))
    else:
        orient = 1
    return b"".join(sortie), l, h, orient


# ------------------------------------------------------------------------------------------------- PNG
PNG_SIG = b"\x89PNG\r\n\x1a\n"
PNG_GARDES = {b"PLTE", b"tRNS", b"IDAT", b"IEND", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"bKGD", b"pHYs"}   # A60-06
RE_TYPE_PNG = re.compile(rb"[A-Za-z]{4}")


def _png(b, exif):
    n = len(b)
    sortie = [PNG_SIG]
    i, ihdr, idat, segments = 8, None, False, 0
    while True:
        segments += 1
        if segments > MAX_SEGMENTS:
            _refus("invalide", "PNG mal formé (trop de blocs).")
        if i + 8 > n:
            _refus("tronque", "Fichier incomplet : la fin de l'image manque.")
        (longueur,) = struct.unpack(">I", b[i:i + 4])
        typ = b[i + 4:i + 8]
        if longueur > 0x7FFFFFFF or not RE_TYPE_PNG.fullmatch(typ):
            _refus("invalide", "PNG mal formé.")
        if i + 12 + longueur > n:
            _refus("tronque", "Fichier incomplet.")
        donnees = b[i + 8:i + 8 + longueur]
        (crc,) = struct.unpack(">I", b[i + 8 + longueur:i + 12 + longueur])
        if zlib.crc32(typ + donnees) & 0xFFFFFFFF != crc:
            _refus("invalide", "PNG abîmé (somme de contrôle fausse).")
        bloc = b[i:i + 12 + longueur]
        i += 12 + longueur
        if ihdr is None:
            if typ != b"IHDR" or longueur != 13:
                _refus("invalide", "PNG mal formé (en-tête).")
            l, h = struct.unpack(">II", donnees[:8])
            prof, coul, comp, filtre, entrel = donnees[8:13]
            if comp != 0 or filtre != 0 or entrel not in (0, 1) or coul not in (0, 2, 3, 4, 6) \
                    or prof not in (1, 2, 4, 8, 16):
                _refus("invalide", "PNG mal formé (en-tête).")
            _bornes(l, h)
            ihdr = (l, h)
            sortie.append(bloc)
            continue
        if typ in (b"acTL", b"fcTL", b"fdAT"):
            _refus("anime", "Image animée (APNG) : refusée, le cadre n'affiche que des photos fixes.")
        if typ == b"IHDR":
            _refus("invalide", "PNG mal formé (deux en-têtes).")
        if typ == b"IDAT":
            idat = True
        if typ == b"IEND":
            sortie.append(bloc)
            break
        if typ == b"eXIf" and not exif:
            exif.append(donnees)
        if typ in PNG_GARDES:                  # A60-06 : liste blanche ; le reste (texte, EXIF…) est retiré
            sortie.append(bloc)
    if not idat:
        _refus("invalide", "PNG sans image.")
    return b"".join(sortie), ihdr[0], ihdr[1], 1


# ------------------------------------------------------------------------------------------------ WebP
def _webp_dims(fourcc, d):
    if fourcc == b"VP8 ":
        if len(d) < 10 or d[3:6] != b"\x9d\x01\x2a" or d[0] & 1:
            _refus("invalide", "WebP mal formé (image VP8).")
        l = struct.unpack("<H", d[6:8])[0] & 0x3FFF
        h = struct.unpack("<H", d[8:10])[0] & 0x3FFF
        return l, h
    if len(d) < 5 or d[0] != 0x2F:
        _refus("invalide", "WebP mal formé (image VP8L).")
    (v,) = struct.unpack("<I", d[1:5])
    return (v & 0x3FFF) + 1, ((v >> 14) & 0x3FFF) + 1


def _webp(b, exif):
    n = len(b)
    if n < 20:
        _refus("tronque", "Fichier incomplet.")
    (taille,) = struct.unpack("<I", b[4:8])
    if taille < 12 or taille % 2:
        _refus("invalide", "WebP mal formé.")
    if 8 + taille > n:
        _refus("tronque", "Fichier incomplet : la fin de l'image manque.")
    fin = 8 + taille                     # ce qui suit le RIFF est jeté
    i, blocs, vp8x, image, segments = 12, [], None, None, 0
    while i < fin:
        segments += 1
        if segments > MAX_SEGMENTS:
            _refus("invalide", "WebP mal formé (trop de blocs).")
        if i + 8 > fin:
            _refus("tronque", "Fichier incomplet.")
        premier = i == 12
        fourcc = b[i:i + 4]
        (longueur,) = struct.unpack("<I", b[i + 4:i + 8])
        pas = 8 + longueur + (longueur & 1)
        if premier and fourcc not in (b"VP8X", b"VP8 ", b"VP8L"):
            _refus("invalide", "WebP mal formé (premier bloc inattendu).")
        if i + 8 + longueur > fin:
            _refus("tronque", "Fichier incomplet.")
        d = b[i + 8:i + 8 + longueur]
        brut = b[i:i + 8 + longueur] + (b"\x00" if longueur & 1 else b"")
        i += pas
        if fourcc in (b"ANIM", b"ANMF"):
            _refus("anime", "Image animée : refusée, le cadre n'affiche que des photos fixes.")
        if premier and fourcc == b"VP8X":
            if longueur < 10:
                _refus("invalide", "WebP mal formé (en-tête étendu).")
            if d[0] & 0x02:
                _refus("anime", "Image animée : refusée, le cadre n'affiche que des photos fixes.")
            _bornes(1 + (d[4] | d[5] << 8 | d[6] << 16), 1 + (d[7] | d[8] << 8 | d[9] << 16))
            vp8x = bytearray(d[:10])
            continue
        if fourcc in (b"VP8 ", b"VP8L"):
            if image is not None:
                _refus("invalide", "WebP mal formé (deux images).")
            image = _webp_dims(fourcc, d)
            _bornes(*image)
            blocs.append(brut)
        elif vp8x is not None and fourcc in (b"ICCP", b"ALPH"):
            blocs.append(brut)
        elif vp8x is not None and fourcc == b"EXIF" and not exif:
            exif.append(d)
        # EXIF, XMP et blocs inconnus : retirés
        if vp8x is None and image is not None:
            break                         # format simple : une seule image, le reste est jeté
    if image is None:
        _refus("invalide", "WebP sans image.")
    l, h = image
    if vp8x is not None:
        # la toile (VP8X) est ce que le navigateur dessine : c'est elle qui compte (bornée plus haut, comme l'image)
        l, h = 1 + (vp8x[4] | vp8x[5] << 8 | vp8x[6] << 16), 1 + (vp8x[7] | vp8x[8] << 8 | vp8x[9] << 16)
        vp8x[0] &= ~(0x04 | 0x08) & 0xFF  # plus d'EXIF ni de XMP
        corps = b"VP8X" + struct.pack("<I", 10) + bytes(vp8x) + b"".join(blocs)
    else:
        corps = b"".join(blocs)
    return b"RIFF" + struct.pack("<I", 4 + len(corps)) + b"WEBP" + corps, l, h, 1


def analyser(brut):
    """Octets d'un fichier envoyé -> {type, ext, ctype, octets (nettoyés), largeur, hauteur, orientation,
    prise (jour de prise de vue « AAAA-MM-JJ », ou None : pour l'index seulement)}.
    Lève ImageRefusee (code, message) pour tout ce qui n'est pas une photo JPEG, PNG ou WebP fixe et bien formée."""
    if not isinstance(brut, (bytes, bytearray)) or not brut:
        _refus("vide", "Aucun fichier reçu.")
    if len(brut) > MAX_OCTETS:
        _refus("taille", "Photo trop lourde (12 Mo au plus).")
    b = bytes(brut)
    exif = []
    if b[:3] == b"\xff\xd8\xff":
        typ, (octets, l, h, o) = "jpeg", _jpeg(b, exif)
    elif b[:8] == PNG_SIG:
        typ, (octets, l, h, o) = "png", _png(b, exif)
    elif b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        typ, (octets, l, h, o) = "webp", _webp(b, exif)
    elif b[:6] in (b"GIF87a", b"GIF89a"):
        _refus("type", "GIF refusé : le cadre n'affiche que des photos JPEG, PNG ou WebP.")
    elif b[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypmsf1", b"ftypavif", b"ftyphevc"):
        _refus("type", "HEIC et AVIF refusés : l'écran de la tour ne les affiche pas. Envoie la photo en JPEG "
                       "(sur iPhone : Réglages › Appareil photo › Formats › « Le plus compatible »).")
    else:
        _refus("type", "Ce fichier n'est pas une photo JPEG, PNG ou WebP.")
    ext, ctype = TYPES[typ]
    if o in (5, 6, 7, 8):                 # photo tournée d'un quart de tour : dimensions affichées échangées
        l, h = h, l
    return {"type": typ, "ext": ext, "ctype": ctype, "octets": octets, "largeur": l, "hauteur": h, "orientation": o,
            "prise": date_exif(exif[0]) if exif else None}


def analyser_vignette(brut):
    """1.0.65 (A65-05) : la vignette fabriquée par le navigateur : la MÊME analyse et le même nettoyage que les photos (liste
    blanche, rien n'est décodé), et en plus : 60 Ko au plus, JPEG seulement, 360 px au plus de côté."""
    if isinstance(brut, (bytes, bytearray)) and len(brut) > MAX_VIGNETTE:
        _refus("taille", "Vignette trop lourde (60 Ko au plus).")
    a = analyser(brut)
    if a["type"] != "jpeg":
        _refus("type", "Une vignette est un JPEG.")
    if max(a["largeur"], a["hauteur"]) > COTE_VIGNETTE or len(a["octets"]) > MAX_VIGNETTE:
        _refus("dimensions", "Vignette trop grande (%d pixels de côté au plus)." % COTE_VIGNETTE)
    return a


# ----------------------------------------------------------------------------------------------- dossier
class Fichier:
    """Réponse binaire d'une route (server.py l'envoie telle quelle, avec ces en-têtes)."""

    def __init__(self, donnees, ctype, entetes=None):
        self.donnees, self.ctype, self.entetes = donnees, ctype, dict(entetes or {})


def _entier(v, lo, hi):
    return type(v) is int and lo <= v <= hi


# Vary : le même navigateur (l'écran de la tour) peut lire avec puis sans session PIN : jamais la réponse de l'une pour l'autre
ENTETES_IMAGE = {"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff", "Vary": "Authorization, X-YDZ-Jeton, Cookie"}


class Ecart(Exception):
    """Le fichier sur le disque ne correspond plus à l'index (A60-04)."""


O_LECTURE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)


class Photos:
    def __init__(self, hub, dossier=None):
        self.hub = hub
        self.sys = hub.sys
        self._ephemere = None                   # simulation : dossier temporaire à effacer à l'arrêt ; None pour le vrai démon
        if dossier is None:
            dossier = DOSSIER
            if getattr(self.sys, "sim", False) and dossier == "/var/lib/ydz/cadre-photo":
                # ydzd --sim : jamais dans /var/lib de la machine de développement. 1.0.65 : sous TMPDIR, créé seulement au
                # premier envoi (comme le vrai), effacé à l'arrêt : une simulation ne laisse plus rien derrière elle
                dossier = self._ephemere = os.path.join(tempfile.gettempdir(), "ydz-cadre-photo-sim-%s" % secrets.token_hex(8))
                atexit.register(self.arreter)
        self.dossier = dossier
        self.lock = threading.Lock()            # index en mémoire et écritures ; jamais pris par /api/etat
        self._chargement = threading.Lock()     # une seule reconstruction de l'index à la fois (hors de self.lock)
        self.envois = threading.BoundedSemaphore(EN_MEME_TEMPS)
        self.index = None                   # id -> {type, o, l, h, or, t, d, ds}
        self.albums = {}                    # 1.0.65 : id d'album -> {"n": nom, "c": création, "p": [identifiants]}
        self.vignettes = {}                 # 1.0.65 : id -> taille de sa vignette (d'après les fichiers présents)
        self._vig_lues = {}
        # 1.0.65 : (((id, jour, source), …) par date d'ajout, {album: (id, …)}) : ce que le cadre joue, sans verrou
        self._vue = ((), {})
        self._du_jour = None                # (jour, version, choix) : calculé une fois par jour
        self._resume = {"nombre": 0, "version": None}
        self._debits = {}
        self._debits_albums = {}
        self._debits_vignettes = {}
        self.ignores = 0                    # fichiers non relus faute de temps (A60-05), pour les essais

    def start(self):
        """Démarrage du démon : l'index est chargé dans un fil à part (l'écran de la tour n'attend jamais le disque)."""
        def charger():
            try:
                self._pret()
            except Exception:                   # dossier refusé : les routes le diront ; le fil ne meurt pas en silence
                pass
        threading.Thread(target=charger, name="ydz-photos", daemon=True).start()

    def arreter(self):
        """Arrêt du démon : rien à faire pour le vrai ; la simulation efface son dossier temporaire (jamais un autre)."""
        d, self._ephemere = self._ephemere, None
        if d:
            shutil.rmtree(d, ignore_errors=True)
            atexit.unregister(self.arreter)

    def _journal(self, texte):
        try:
            self.hub.activite.auto(texte, ok=False, categorie="photos", niveau="warn")
        except Exception:
            pass

    # --- dossier --------------------------------------------------------------------------------
    def _ouvrir(self, creer=False):
        """Descripteur du dossier (O_DIRECTORY | O_NOFOLLOW). Un lien symbolique, un dossier à quelqu'un d'autre que le
        démon, un dossier ouvert aux autres ou autre chose qu'un dossier est refusé."""
        drap = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        try:
            fd = os.open(self.dossier, drap)
        except FileNotFoundError:
            if not creer:
                return None
            parent = os.path.dirname(self.dossier.rstrip("/"))
            os.makedirs(parent, mode=0o755, exist_ok=True)
            try:
                os.mkdir(self.dossier, 0o700)
            except FileExistsError:
                pass
            try:
                fd = os.open(self.dossier, drap)
            except OSError as ex:
                raise ApiError(500, "Le dossier des photos est refusé : %s." % ex.strerror, "dossier_photos")
        except OSError as ex:
            raise ApiError(500, "Le dossier des photos est refusé (lien symbolique ou illisible) : %s." % ex.strerror,
                           "dossier_photos")
        st = os.fstat(fd)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) & 0o077:
            os.close(fd)                        # B60-01 : à quelqu'un d'autre, ou ouvert aux autres : refus propre
            raise ApiError(500, "Le dossier des photos n'appartient pas au démon (ou est ouvert aux autres) : refusé.",
                           "dossier_photos")
        return fd

    @staticmethod
    def _regulier(fd, nom):
        try:
            st = os.stat(nom, dir_fd=fd, follow_symlinks=False)
        except OSError:
            return None
        return st if stat.S_ISREG(st.st_mode) else None

    @staticmethod
    def _lire_fichier(fd, nom, attendu=None, maxi=MAX_OCTETS):
        """A60-02 : O_NOFOLLOW | O_NONBLOCK (un tube nommé ne bloque jamais), S_ISREG vérifié sur le DESCRIPTEUR avant
        de lire, taille bornée ; A60-04 : `attendu` = taille connue de l'index (un écart lève Ecart)."""
        f = os.open(nom, O_LECTURE, dir_fd=fd)
        try:
            st = os.fstat(f)
            if not stat.S_ISREG(st.st_mode):
                raise Ecart("pas un fichier ordinaire")
            if st.st_size > maxi:
                raise Ecart("trop grand")
            if attendu is not None and st.st_size != attendu:
                raise Ecart("taille changée")
            morceaux, reste = [], st.st_size
            while reste > 0:
                x = os.read(f, min(reste, 1 << 20))
                if not x:
                    break
                morceaux.append(x)
                reste -= len(x)
            donnees = b"".join(morceaux)
            if attendu is not None and len(donnees) != attendu:
                raise Ecart("taille changée")
            return donnees
        finally:
            os.close(f)

    def _lire_index(self, fd):
        try:
            d = json.loads(self._lire_fichier(fd, INDEX, maxi=2 * 1024 * 1024).decode("utf-8"))
        except (OSError, Ecart, ValueError, UnicodeDecodeError, RecursionError):
            return {}
        out = {}
        if not isinstance(d, dict) or not isinstance(d.get("photos"), dict):
            return {}
        for k, v in list(d["photos"].items())[:MAX_PHOTOS * 2]:
            if not (isinstance(k, str) and RE_ID.fullmatch(k) and isinstance(v, dict)):
                continue
            if not isinstance(v.get("type"), str) or v["type"] not in TYPES or not _entier(v.get("o"), 1, MAX_OCTETS) \
                    or not _entier(v.get("l"), 1, MAX_COTE) or not _entier(v.get("h"), 1, MAX_COTE) \
                    or not _entier(v.get("t"), 0, 2 ** 40) or not _entier(v.get("or", 1), 1, 8):
                continue
            out[k] = {"type": v["type"], "o": v["o"], "l": v["l"], "h": v["h"], "t": v["t"], "or": v.get("or", 1)}
            out[k].update(self._date_lue(v, v["t"]))
        return out

    def _jour_de(self, t):
        """Jour local de la tour (« AAAA-MM-JJ ») d'un horodatage."""
        try:
            lt = time.localtime(t)
            return jour_valide(lt.tm_year, lt.tm_mon, lt.tm_mday) or "%d-01-01" % ANNEE_MIN
        except (OverflowError, ValueError, OSError):
            return "%d-01-01" % ANNEE_MIN

    def _date_lue(self, v, t):
        """{"d", "ds"} d'une entrée d'index : revérifiés ; absents (index 1.0.60) ou faux : le jour de l'ajout."""
        m = RE_JOUR.fullmatch(v["d"]) if isinstance(v.get("d"), str) else None
        d = jour_valide(*(int(x) for x in m.groups())) if m else None
        if d and v.get("ds") in ("p", "a"):
            return {"d": d, "ds": v["ds"]}
        return {"d": self._jour_de(t), "ds": "a"}

    def _lire_albums(self, fd):
        """albums.json, revérifié champ par champ. Illisible ou absent : aucun album (les photos ne sont pas touchées)."""
        try:
            d = json.loads(self._lire_fichier(fd, ALBUMS, maxi=MAX_FICHIER_ALBUMS).decode("utf-8"))
        except (OSError, Ecart, ValueError, UnicodeDecodeError, RecursionError):
            return {}
        out, noms = {}, set()
        for k, v in list(d["albums"].items() if isinstance(d, dict) and isinstance(d.get("albums"), dict) else ()):
            if len(out) >= MAX_ALBUMS:
                break
            nom = nom_album(v.get("n")) if isinstance(v, dict) else None
            if not RE_ALBUM.fullmatch(k) or not nom or not isinstance(v.get("p"), list) or not _entier(v.get("c"), 0, 2 ** 40):
                continue
            base, i = nom, 1
            while cle_nom(nom) in noms:             # A65-08 : « Mamie » et « MAMIE » : le second devient « MAMIE (2) »
                i += 1
                nom = "%s (%d)" % (base[:MAX_NOM_ALBUM - 5].strip(), i)
            noms.add(cle_nom(nom))
            ids = dict.fromkeys(x for x in v["p"][:MAX_PHOTOS * 2] if isinstance(x, str) and RE_ID.fullmatch(x))
            out[k] = {"n": nom, "c": v["c"], "p": list(ids)[:MAX_PHOTOS]}
        return out

    def _corps_index(self):
        return json.dumps({"v": 1, "photos": self.index}, separators=(",", ":"), sort_keys=True).encode()

    def _corps_albums(self):
        return json.dumps({"v": 1, "albums": self.albums}, separators=(",", ":"), sort_keys=True).encode()

    def _ecrire_index(self, fd):
        self._ecrire_json(fd, INDEX, self._corps_index())

    def _ecrire_albums(self, fd):
        self._ecrire_json(fd, ALBUMS, self._corps_albums())

    @staticmethod
    def _ecrire_json(fd, nom, corps):
        tmp = ".%s-%s.tmp" % (nom.split(".")[0], secrets.token_hex(8))
        f = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                    0o600, dir_fd=fd)
        try:
            with os.fdopen(f, "wb") as h:
                h.write(corps)
                h.flush()
                os.fsync(h.fileno())
            os.replace(tmp, nom, src_dir_fd=fd, dst_dir_fd=fd)
        except BaseException:
            try:
                os.unlink(tmp, dir_fd=fd)
            except OSError:
                pass
            raise

    def _publier(self):
        """(sous self.lock) Ce que /api/etat montre : calculé ici, une fois par changement (resume ne touche pas au disque)."""
        self.vignettes = {k: v for k, v in self.vignettes.items() if k in (self.index or {})}
        ids = sorted(self.index or {})
        h = hashlib.sha256(",".join(ids).encode())
        if self.albums:                         # 1.0.65 : un album qui change relance la lecture du cadre
            h.update(self._corps_albums())
        for e in (self.index or {}).values():
            if "d" not in e:
                e.update(self._date_lue(e, e["t"]))
        self._vue = (tuple((k, e["d"], e["ds"]) for k, e in sorted((self.index or {}).items(), key=lambda kv: (kv[1]["t"], kv[0]))),
                     {k: tuple(a["p"]) for k, a in self.albums.items()})
        self._resume = {"nombre": len(ids), "version": h.hexdigest()[:12]}

    def _pret(self):
        """Index chargé (ou reconstruit) — jamais sous self.lock, jamais depuis /api/etat (A60-05)."""
        if self.index is not None:
            return
        with self._chargement:
            if self.index is not None:
                return
            fd = self._ouvrir(creer=False)
            if fd is None:
                with self.lock:
                    if self.index is None:
                        self.index = {}
                        self._publier()
                return
            try:
                try:
                    index, change = self._reconstruire(fd)
                except ApiError:
                    raise
                except Exception:               # B60-02 : index hostile ou bug : on repart des seuls fichiers
                    self._journal("Cadre photo : index illisible, reconstruit à partir des fichiers")
                    try:
                        index, change = self._reconstruire(fd, sans_index=True)
                    except Exception:
                        index, change = {}, True
                try:
                    albums = self._lire_albums(fd)
                except Exception:               # comme l'index : un fichier hostile ne fait jamais tomber le cadre
                    albums = {}
                for a in albums.values():       # une photo disparue n'est plus dans aucun album (réécrit au prochain geste)
                    a["p"] = [x for x in a["p"] if x in index]
                with self.lock:
                    if self.index is None:
                        self.index = index
                        self.albums = albums
                        self.vignettes = dict(self._vig_lues)
                        self._publier()
                        if change:
                            try:
                                self._ecrire_index(fd)
                            except OSError:
                                pass
            finally:
                os.close(fd)

    def _reconstruire(self, fd, sans_index=False):
        """Index lu, réconcilié avec les fichiers réellement présents (réguliers, bien nommés, de la bonne taille) ;
        fichiers temporaires orphelins supprimés (A60-09) ; relectures bornées en nombre et en temps (A60-05)."""
        lu = {} if sans_index else self._lire_index(fd)
        presents, vignettes = {}, {}
        for nom in os.listdir(fd)[:MAX_PHOTOS * 4]:
            if RE_TMP.fullmatch(nom):
                try:
                    os.unlink(nom, dir_fd=fd)
                except OSError:
                    pass
                continue
            m = RE_VIGNETTE.fullmatch(nom)
            if m:                                   # 1.0.65 : contenu revérifié au moment de la servir
                st = self._regulier(fd, nom)
                vignettes[m.group(1)] = st.st_size if st is not None and 0 < st.st_size <= MAX_VIGNETTE else None
                continue
            m = RE_FICHIER.fullmatch(nom)
            st = self._regulier(fd, nom) if m else None
            if st is not None:
                presents[m.group(1)] = (nom, EXT_TYPE[m.group(2)], st.st_size)
        for ident, taille in list(vignettes.items()):
            if taille is None or ident not in presents:     # pas une vignette, ou sa photo n'est plus là : effacée
                del vignettes[ident]
                self._effacer_vignette(fd, ident)
        self._vig_lues = vignettes
        index, change, relus, debut = {}, False, 0, time.monotonic()
        for ident, (nom, typ, taille) in presents.items():
            e = lu.get(ident)
            if e is not None and e["type"] == typ and e["o"] == taille:
                index[ident] = e
                continue
            change = True
            if relus >= MAX_RELUS or time.monotonic() - debut > MAX_RELUS_S:
                self.ignores += 1               # laissé de côté jusqu'au prochain démarrage
                continue
            relus += 1
            e = self._relire(fd, nom, typ, ident)
            if e is not None:
                index[ident] = e
        if set(lu) - set(index):
            change = True
        if self.ignores:
            self._journal("Cadre photo : %d fichier(s) non relu(s) au démarrage (trop nombreux ou trop lents)" % self.ignores)
        return dict(sorted(index.items(), key=lambda kv: kv[1]["t"])[:MAX_PHOTOS]), change

    def _relire(self, fd, nom, typ, ident):
        try:
            st = self._regulier(fd, nom)
            donnees = self._lire_fichier(fd, nom)
            a = analyser(donnees)
        except (OSError, Ecart, ImageRefusee, ApiError):
            return None
        # B60-04 : adopté seulement si le fichier est exactement sa version nettoyée ET que son nom en est l'empreinte
        if a["type"] != typ or st is None or a["octets"] != donnees or hashlib.sha256(donnees).hexdigest()[:32] != ident:
            return None
        t = max(0, int(st.st_mtime))
        return {"type": typ, "o": len(donnees), "l": a["largeur"], "h": a["hauteur"], "t": t,
                "or": a["orientation"], "d": self._jour_de(t), "ds": "a"}

    # --- lecture --------------------------------------------------------------------------------
    def _total(self):
        return sum(e["o"] for e in self.index.values()) + sum(self.vignettes.values())

    # --- ce que le cadre joue, et ce que l'écran de la tour voit (1.0.65, A65-03) ------------------
    def _reglages(self, ecran=False):
        """(source du cadre, galerie sur l'écran, cadre allumé). Mémoire seulement."""
        maison = getattr(self.hub, "maison", None)
        r = maison.reglages() if maison is not None else {}
        galerie = r.get("galerie_ecran", "cadre")
        if ecran and self._invites():       # A68-03 : du monde devant l'écran : le diaporama seul (des identifiants), sans galerie
            galerie = "eteinte"
        return r.get("cadre_source", "tout"), galerie, r.get("cadre_actif") is True

    def _invites(self):
        inv = getattr(self.hub, "invites", None)
        return inv is not None and inv.actif()

    def _jouees(self, source, t):
        """(entrées (id, jour, source du jour) que le cadre joue, vrai si c'est bien la source choisie). Une source par date
        vide : toutes les photos ; un album vide ou introuvable : rien, jamais le reste (voir l'en-tête). Sans verrou."""
        dates, albums = self._vue
        genre, _x, valeur = source.partition(":")
        if genre == "tout":
            return dates, True
        if genre == "album":
            voulus = set(albums.get(valeur, ()))
            return tuple(e for e in dates if e[0] in voulus), True
        elif genre == "ce-mois":
            jour = self._jour_de(t)
            lot = tuple(e for e in dates if e[2] == "p" and e[1][5:7] == jour[5:7] and e[1][:4] < jour[:4])
        else:                                       # mois:AAAA-MM, annee:AAAA
            lot = tuple(e for e in dates if e[1].startswith(valeur + "-"))
        return (lot, True) if lot else (dates, False)

    def cadre_vide(self):
        """Pourquoi le cadre ne joue rien : « vide » (son album n'a pas de photo), « supprime » (son album n'existe pas), ou
        None. Mémoire seulement (/api/etat)."""
        source = self._reglages()[0]
        if self.index is None or not source.startswith("album:"):
            return None
        if source[6:] not in self._vue[1]:
            return "supprime"
        return None if self._jouees(source, 0)[0] else "vide"

    def pour_ecran(self, etat):
        """A65-03f : l'état donné à l'écran sans code : le nombre des photos qu'il peut lire, pas le total (copie : le même état
        est partagé avec les autres appareils)."""
        source, galerie, actif = self._reglages(ecran=True)
        if galerie == "tout" or not isinstance(etat.get("photos"), dict):
            return etat
        n = 0 if galerie == "eteinte" and not actif else len(self._jouees(source, self.sys.now())[0])
        return dict(etat, photos=dict(etat["photos"], nombre=n))

    def _permise(self, ident):
        """L'écran de la tour, sans code, peut-il lire cette photo (et sa vignette) ?"""
        source, galerie, actif = self._reglages(ecran=True)
        if galerie == "tout":
            return True
        if galerie == "eteinte" and not actif:      # pas de galerie, pas de cadre : seule la photo du jour, quand on la montre
            maison = getattr(self.hub, "maison", None)
            if self._invites():                     # 1.0.68 : la photo du jour est cachée aux invités
                return False
            return maison is not None and maison.photo_jour(maison.matin())["id"] == ident
        return any(e[0] == ident for e in self._jouees(source, self.sys.now())[0])

    def liste(self, ecran=False):
        """Les photos et les albums. `ecran` : l'appelant n'est que l'écran de la tour (pas de session PIN) : il ne reçoit que
        ce que le réglage galerie_ecran permet, sans rien dire des autres (ni identifiants, ni dates, ni noms d'albums)."""
        self._pret()
        out = self._liste_entiere()
        source, galerie, actif = self._reglages(ecran=ecran)
        out.update(galerie=galerie, restreinte=False)
        if not ecran or galerie == "tout" or (galerie == "cadre" and source == "tout"):
            return out
        lot, choisie = self._jouees(source, self.sys.now())
        jouees = {e[0] for e in lot}
        album = source[6:] if lot and choisie and source.startswith("album:") else None
        out["restreinte"] = True
        if galerie == "eteinte":                    # le diaporama, lui, continue : des identifiants, rien d'autre
            out.update(photos=[], albums=[], cadre=[e[0] for e in lot] if actif else [])
        else:                                       # l'album que le cadre joue est montré : son nom aussi ; pas les autres
            out.update(photos=[p for p in out["photos"] if p["id"] in jouees], albums=[a for a in out["albums"] if a["id"] == album])
        out.update(nombre=len(out["photos"]), octets=sum(p["octets"] for p in out["photos"]))
        return out

    def _liste_entiere(self):
        with self.lock:
            photos = [{"id": k, "type": e["type"], "octets": e["o"], "largeur": e["l"], "hauteur": e["h"],
                       "ajout": e["t"], "date": e.get("d"), "date_source": "prise" if e.get("ds") == "p" else "ajout",
                       "vignette": k in self.vignettes}
                      for k, e in sorted(self.index.items(), key=lambda kv: (-kv[1]["t"], kv[0]))]
            total = self._total()
            version = self.resume()["version"]
            albums = self._albums_publics()
        libre = self._libre()
        return {"photos": photos, "nombre": len(photos), "octets": total, "max_photos": MAX_PHOTOS,
                "max_octets": MAX_TOTAL, "max_fichier": MAX_OCTETS, "max_pixels": MAX_PIXELS,
                "disque_libre": libre[1] if libre else None, "version": version, "types": ["JPEG", "PNG", "WebP"],
                "albums": albums, "max_albums": MAX_ALBUMS}

    def _albums_publics(self):
        """(sous self.lock) Les albums, par nom : leurs photos dans l'ordre où Justin les a mises."""
        return [{"id": k, "nom": a["n"], "photos": list(a["p"]), "nombre": len(a["p"])}
                for k, a in sorted(self.albums.items(), key=lambda kv: (kv[1]["n"].casefold(), kv[0]))]

    def album_existe(self, ident):
        return ident in self.albums

    def photo_du_jour(self, t):
        """1.0.65 : la photo du jour, la même toute la journée (et après un redémarrage) : {"id", "annees"} ou None.
        De préférence une photo PRISE ce jour-là une année passée (annees = il y a combien d'années) ; sinon n'importe
        laquelle (annees = None). Le tirage est l'empreinte de « jour|identifiant » la plus petite : rien à garder sur
        le disque, et ajouter une photo ne change presque jamais le choix du jour. Mémoire seulement (/api/etat).
        A65-03 : tirée dans ce que l'écran de la tour a le droit de montrer (sinon, dans ce que le cadre joue)."""
        source, galerie, _actif = self._reglages()
        dates = self._vue[0] if galerie == "tout" else self._jouees(source, t)[0]
        jour, version = self._jour_de(t), self.resume(t)["version"]
        vu = self._du_jour
        if vu is not None and vu[0] == jour and vu[1] == version:
            return dict(vu[2]) if vu[2] else None
        presents = {k for k, _d, _s in dates}
        if vu is not None and vu[0] == jour and vu[2] and vu[2]["id"] in presents:
            choix = vu[2]                       # des photos ont été ajoutées ou retirées, pas celle-ci : on la garde
        else:
            passes = [(k, d) for k, d, s in dates if s == "p" and d[5:] == jour[5:] and d[:4] < jour[:4]]
            lot = passes or [(k, None) for k, _d, _s in dates]
            choix = None
            if lot:
                k, d = min(lot, key=lambda x: hashlib.sha256(("%s|%s" % (jour, x[0])).encode()).digest())
                choix = {"id": k, "annees": int(jour[:4]) - int(d[:4]) if d else None}
        self._du_jour = (jour, version, choix)
        return dict(choix) if choix else None

    def resume(self, t=None):
        """Pour /api/etat (l'écran) : le nombre et une version de la liste. A60-02/05 : rien que la mémoire, sans
        verrou ni disque (avant le premier chargement : zéro photo). 1.0.65 : la version change aussi avec ce que l'écran a le
        droit de voir (source du cadre, galerie, mois en cours) : il relit alors sa liste."""
        r = dict(self._resume)
        source, galerie, actif = self._reglages(ecran=True)
        if r["version"] is not None and (source, galerie) != ("tout", "cadre"):
            suite = (source, galerie, actif, self._jour_de(self.sys.now() if t is None else t)[:7] if source == "ce-mois" else "")
            r["version"] = hashlib.sha256(("%s|%r" % (r["version"], suite)).encode()).hexdigest()[:12]
        return r

    def lire(self, ident, ecran=False):
        """La photo : (octets, type MIME d'après le type reconnu à l'ajout). Identifiant validé par fullmatch.
        A60-04 : taille réelle et en-tête (type, dimensions) revérifiés ; un écart écarte la photo.
        A65-03 : `ecran` (pas de session PIN) : une photo que l'écran ne doit pas voir est « introuvable », comme une autre."""
        if not isinstance(ident, str) or not RE_ID.fullmatch(ident):
            raise ApiError(404, "Photo introuvable.", "photo")
        self._pret()
        with self.lock:
            e = self.index.get(ident)
            e = dict(e) if e else None
        if e is None or (ecran and not self._permise(ident)):
            raise ApiError(404, "Photo introuvable.", "photo")
        fd = self._ouvrir(creer=False)
        if fd is None:
            raise ApiError(404, "Photo introuvable.", "photo")
        raison = None
        try:
            donnees = self._lire_fichier(fd, "%s.%s" % (ident, TYPES[e["type"]][0]), attendu=e["o"])
            a = analyser(donnees)
            if a["type"] != e["type"] or (a["largeur"], a["hauteur"]) != (e["l"], e["h"]):
                raison = "en-tête changé"
            elif a["octets"] != donnees or hashlib.sha256(donnees).hexdigest()[:32] != ident:
                raison = "contenu changé"           # B60-04 : on ne sert que ce que l'analyse accepte, à l'octet près
        except FileNotFoundError:
            raison = "fichier disparu"
        except (OSError, Ecart) as ex:          # lien symbolique (ELOOP), tube, taille changée : jamais suivi ni lu
            raison = str(ex) if isinstance(ex, Ecart) else "fichier refusé"
        except ImageRefusee:
            raison = "ce n'est plus une photo valable"
        finally:
            os.close(fd)
        if raison:
            self._ecarter(ident, raison)
            raise ApiError(404, "Photo introuvable.", "photo")
        return Fichier(donnees, TYPES[e["type"]][1], dict(ENTETES_IMAGE, **{"Cache-Control": "private, max-age=86400, immutable"}))

    # --- vignettes (1.0.65, A65-05) -------------------------------------------------------------
    @staticmethod
    def _effacer_vignette(fd, ident):
        try:
            os.unlink(ident + ".v.jpg", dir_fd=fd)      # un lien symbolique : le lien lui-même, jamais sa cible
        except OSError:
            pass

    def lire_vignette(self, ident, ecran=False):
        """La vignette d'une photo : même filtre que la photo. Revérifiée à chaque fois (fichier ordinaire, taille, JPEG de
        petites dimensions, égal à sa version nettoyée) ; un écart l'efface : elle sera refabriquée."""
        absente = ApiError(404, "Pas de vignette pour cette photo.", "vignette")
        if not isinstance(ident, str) or not RE_ID.fullmatch(ident):
            raise absente
        self._pret()
        with self.lock:
            taille = self.vignettes.get(ident) if ident in self.index else None
        if taille is None or (ecran and not self._permise(ident)):
            raise absente
        fd = self._ouvrir(creer=False)
        if fd is None:
            raise absente
        try:
            try:
                donnees = self._lire_fichier(fd, ident + ".v.jpg", attendu=taille, maxi=MAX_VIGNETTE)
                bonne = analyser_vignette(donnees)["octets"] == donnees
            except (OSError, Ecart, ImageRefusee):
                bonne = False
            if not bonne:
                with self.lock:
                    ecartee = self.vignettes.get(ident) == taille
                    if ecartee:
                        del self.vignettes[ident]
                        self._effacer_vignette(fd, ident)
                if ecartee:                     # B65-03 : sinon, la photo vient d'être retirée normalement : rien à signaler
                    self._journal("Vignette d'une photo du cadre effacée : le fichier a changé sur le disque")
                raise absente
        finally:
            os.close(fd)
        return Fichier(donnees, "image/jpeg", dict(ENTETES_IMAGE, **{"Cache-Control": "private, max-age=86400"}))

    def ajouter_vignette(self, ident, brut):
        """Range la vignette d'une photo connue. Une seule écriture (l'index ne bouge pas) ; déjà là : rien n'est réécrit."""
        try:
            octets = analyser_vignette(brut)["octets"]
        except ImageRefusee as ex:
            raise ApiError({"type": 415, "anime": 415, "taille": 413}.get(ex.code, 400), ex.message, "photo_" + ex.code)
        self._pret()
        with self.lock:
            if not isinstance(ident, str) or ident not in self.index:
                raise ApiError(404, "Photo introuvable.", "photo")
            if ident in self.vignettes:
                return {"id": ident, "deja": True}
            self._place(len(octets))
            fd = self._ouvrir(creer=False)
            if fd is None:
                raise ApiError(404, "Photo introuvable.", "photo")
            try:
                self._effacer_vignette(fd, ident)       # un reste inconnu (lien, fichier refusé au chargement)
                self._ecrire_photo(fd, ident + ".v.jpg", octets)
                self.vignettes[ident] = len(octets)
            except OSError:
                raise ApiError(507, "La vignette n'a pas pu être enregistrée (disque plein ?).", "disque_plein")
            finally:
                os.close(fd)
        return {"id": ident, "deja": False}

    def _ecarter(self, ident, raison):
        """A60-04 : la photo ne correspond plus à l'index : retirée de l'index (le fichier reste, « tout retirer »
        l'efface), une ligne au journal. Elle n'est plus jamais servie."""
        with self.lock:
            if ident not in self.index:
                return
            del self.index[ident]
            retires = self._oublier([ident])
            self._publier()
            fd = self._ouvrir(creer=False)
            if fd is not None:
                self._effacer_vignette(fd, ident)
                try:
                    self._ecrire_index(fd)
                    if retires:
                        self._ecrire_albums(fd)
                except OSError:
                    pass
                finally:
                    os.close(fd)
        self._journal("Photo du cadre écartée (%s) : le fichier a changé sur le disque" % raison)

    def _libre(self):
        try:
            return self.sys.statvfs(self.dossier)
        except Exception:
            return None

    # --- écriture -------------------------------------------------------------------------------
    def debit(self, client, vignette=False):
        """40 envois par minute et par client (60 pour les vignettes, comptées à part) ; au-delà, 429."""
        if vignette:
            self._debiter(self._debits_vignettes, client, DEBIT_VIGNETTES, "Trop de vignettes d'un coup : attends une minute.")
        elif client is not None:
            self._debiter(self._debits, client, DEBIT_MAX, "Trop de photos d'un coup : attends une minute, l'envoi reprendra.")

    def _debiter(self, seaux, client, maxi, message):
        t = self.sys.monotonic()
        with self.lock:
            for k in [k for k, v in seaux.items() if not v or t - v[-1] >= DEBIT_FENETRE]:
                del seaux[k]
            l = seaux.setdefault(str(client)[:64], [])
            l[:] = [x for x in l if t - x < DEBIT_FENETRE]
            if len(l) >= maxi:
                raise ApiError(429, message, "trop_vite")
            if len(seaux) > 64:
                del seaux[min(seaux, key=lambda k: seaux[k][-1] if seaux[k] else 0)]
            l.append(t)

    def place_avant(self, annonce):
        """Contrôle rapide AVANT de lire le corps (server.py) : nombre de photos et place, d'après la taille annoncée."""
        self._pret()
        with self.lock:
            self._quota(annonce)

    def _quota(self, taille):
        if len(self.index) >= MAX_PHOTOS:
            raise ApiError(409, "Le cadre est plein : %d photos au plus. Retire-en d'abord." % MAX_PHOTOS, "plein")
        self._place(taille)

    def _place(self, taille):
        """(sous self.lock) Les 2 Go en tout (vignettes comprises) et le disque de la tour."""
        if self._total() + taille > MAX_TOTAL:
            raise ApiError(409, "Plus de place pour les photos (2 Go au plus). Retire-en d'abord.", "quota")
        libre = self._libre()
        if libre:
            total, dispo = libre
            if dispo - taille < LIBRE_MIN or (total and (dispo - taille) * 100 < total * LIBRE_PCT):
                raise ApiError(507, "Le disque de la tour est presque plein : la photo n'est pas enregistrée.",
                               "disque_plein")

    def ajouter(self, brut):
        """Analyse, nettoie et écrit une photo. Renvoie sa fiche (avec « deja » si elle était déjà là)."""
        if not self.envois.acquire(blocking=False):
            raise ApiError(503, "Un autre envoi de photo est en cours : réessaie dans un instant.", "occupe")
        try:
            try:
                a = analyser(brut)
            except ImageRefusee as ex:
                raise ApiError(415 if ex.code in ("type", "anime") else 400 if ex.code != "taille" else 413,
                               ex.message, "photo_" + ex.code)
            octets = a["octets"]
            ident = hashlib.sha256(octets).hexdigest()[:32]
            nom = "%s.%s" % (ident, a["ext"])
            fd0 = self._ouvrir(creer=True)      # crée le dossier au premier envoi
            os.close(fd0)
            self._pret()
            with self.lock:
                fd = self._ouvrir(creer=True)
                try:
                    if ident in self.index and self._regulier(fd, nom):
                        # 1.0.65 : photo ajoutée avant la 1.0.65 (jour d'ajout) et renvoyée avec sa date : on la prend
                        d = self._date_ajout(a["prise"])
                        if d["ds"] == "p" and self.index[ident].get("ds") != "p":
                            self.index[ident].update(d)
                            self._publier()
                            self._ecrire_index(fd)
                        return dict(self._fiche(ident), deja=True)
                    self._quota(len(octets))
                    self._ecrire_photo(fd, nom, octets)
                    self.index[ident] = {"type": a["type"], "o": len(octets), "l": a["largeur"], "h": a["hauteur"],
                                         "t": int(self.sys.now()), "or": a["orientation"]}
                    self.index[ident].update(self._date_ajout(a["prise"]))
                    self._publier()
                    self._ecrire_index(fd)
                finally:
                    os.close(fd)
            return dict(self._fiche(ident), deja=False, retire=len(brut) - len(octets))
        finally:
            self.envois.release()

    def _date_ajout(self, prise):
        """1.0.65 : le jour gardé dans l'index : celui de la prise de vue s'il n'est pas dans l'avenir (un jour de marge
        pour les fuseaux horaires), sinon celui de l'ajout."""
        now = self.sys.now()
        if prise and prise <= self._jour_de(now + 86400):
            return {"d": prise, "ds": "p"}
        return {"d": self._jour_de(now), "ds": "a"}

    # --- albums de Justin (1.0.65) --------------------------------------------------------------
    def _oublier(self, idents):
        """(sous self.lock) Retire des photos de tous les albums. Vrai si un album a changé."""
        idents, change = set(idents), False
        for a in self.albums.values():
            reste = [x for x in a["p"] if x not in idents]
            if len(reste) != len(a["p"]):
                a["p"], change = reste, True
        return change

    def _liste_ids(self, v):
        """(sous self.lock) Liste d'identifiants reçue : 500 au plus, bien formés, de photos connues ; sans doublon."""
        if not isinstance(v, list) or len(v) > MAX_PHOTOS or not all(isinstance(x, str) and RE_ID.fullmatch(x) for x in v):
            raise ApiError(400, "Liste de photos invalide (%d au plus)." % MAX_PHOTOS, "photos")
        return [x for x in dict.fromkeys(v) if x in self.index]

    def _nom_libre(self, v, sauf=None):
        nom = nom_album(v)
        if not nom:
            raise ApiError(400, "Donne un nom à l'album (%d caractères au plus)." % MAX_NOM_ALBUM, "nom")
        if any(k != sauf and cle_nom(a["n"]) == cle_nom(nom) for k, a in self.albums.items()):
            raise ApiError(409, "Un album porte déjà ce nom.", "existe")
        return nom

    def regler_album(self, b, client="?"):
        """Une demande = au plus une écriture : {"creer": nom, "photos": […]} ; {"album": id, "nom": …, "ajouter": […],
        "retirer": […]} ; {"album": id, "supprimer": true} (les photos restent dans le cadre)."""
        self._debiter(self._debits_albums, client, DEBIT_ALBUMS, "Trop de changements d'un coup : attends une minute.")
        fd = self._ouvrir(creer=True)           # le dossier est refusé AVANT de changer quoi que ce soit en mémoire
        try:
            self._pret()
            with self.lock:
                nouveau = {k: dict(a, p=list(a["p"])) for k, a in self.albums.items()}
                if "creer" in b:
                    if len(nouveau) >= MAX_ALBUMS:
                        raise ApiError(409, "Déjà %d albums : supprimes-en un d'abord." % MAX_ALBUMS, "plein")
                    ident = secrets.token_hex(4)
                    while ident in nouveau:
                        ident = secrets.token_hex(4)
                    nouveau[ident] = {"n": self._nom_libre(b["creer"]), "c": int(self.sys.now()),
                                      "p": self._liste_ids(b.get("photos", []))}
                else:
                    ident = b.get("album")
                    if not isinstance(ident, str) or ident not in nouveau:
                        raise ApiError(404, "Album introuvable.", "album")
                    if b.get("supprimer") is True:
                        del nouveau[ident]
                    else:
                        a = nouveau[ident]
                        if "nom" in b:
                            a["n"] = self._nom_libre(b["nom"], sauf=ident)
                        if "retirer" in b:
                            dehors = set(self._liste_ids(b["retirer"]))
                            a["p"] = [x for x in a["p"] if x not in dehors]
                        if "ajouter" in b:
                            a["p"] = list(dict.fromkeys(a["p"] + self._liste_ids(b["ajouter"])))
                if nouveau != self.albums:
                    avant, self.albums = self.albums, nouveau
                    try:
                        self._ecrire_albums(fd)
                    except OSError as ex:
                        self.albums = avant
                        if isinstance(ex, IsADirectoryError):       # A65-09 : seul root a pu poser un dossier à sa place
                            raise ApiError(500, "L'album n'est pas enregistré : %s n'est pas un fichier dans le dossier des "
                                                "photos de la tour. Retire-le (en administrateur)." % ALBUMS, "albums")
                        raise ApiError(507, "L'album n'a pas pu être enregistré (disque plein ?).", "disque_plein")
                    self._publier()
                out = {"album": ident if ident in self.albums else None, "albums": self._albums_publics()}
        finally:
            os.close(fd)
        # A65-03c : l'album que le cadre jouait vient d'être supprimé (sous code) : le réglage devient « tout », en clair. Après la
        # suppression : si l'écriture du réglage manquait, le cadre ne jouerait rien (le cas prudent).
        if b.get("supprimer") is True and "creer" not in b and self._reglages()[0] == "album:" + ident:
            self.hub.maison.regler({"cadre_source": "tout"})
            out["cadre_source"] = "tout"
        return out

    def _fiche(self, ident):
        e = self.index[ident]
        return {"id": ident, "type": e["type"], "octets": e["o"], "largeur": e["l"], "hauteur": e["h"], "ajout": e["t"],
                "date": e["d"], "date_source": "prise" if e["ds"] == "p" else "ajout",
                "vignette": ident in self.vignettes}

    @staticmethod
    def _ecrire_photo(fd, nom, octets):
        """Fichier temporaire (O_EXCL, O_NOFOLLOW, 0600), fsync, puis lien dur vers le nom final : échoue si ce nom
        existe (jamais d'écrasement, jamais de lien symbolique suivi)."""
        tmp = ".envoi-%s.tmp" % secrets.token_hex(8)
        f = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                    0o600, dir_fd=fd)
        try:
            with os.fdopen(f, "wb") as h:
                h.write(octets)
                h.flush()
                os.fsync(h.fileno())
            try:
                os.link(tmp, nom, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
            except FileExistsError:
                raise ApiError(409, "Un fichier inattendu porte déjà ce nom dans le dossier des photos : rien n'est "
                                    "écrasé.", "conflit")
        finally:
            try:
                os.unlink(tmp, dir_fd=fd)
            except OSError:
                pass

    def supprimer(self, ident=None, tout=False):
        """Une photo, ou tout. « Tout » retire aussi ce que l'index ne connaît pas (fichiers écartés, restes, liens) :
        tout sauf l'index, jamais un sous-dossier, jamais à travers un lien (unlink retire le lien lui-même)."""
        self._pret()
        with self.lock:
            fd = self._ouvrir(creer=False)
            if fd is None:
                self.index = {}
                self.albums = {}
                self.vignettes = {}
                self._publier()
                return {"retirees": 0}
            try:
                if tout:
                    cibles = list(self.index)
                    dossiers = 0
                    for nom in os.listdir(fd)[:MAX_PHOTOS * 8]:
                        if nom in (INDEX, ALBUMS):      # les albums restent, vides (réécrits plus bas)
                            continue
                        try:
                            if stat.S_ISDIR(os.stat(nom, dir_fd=fd, follow_symlinks=False).st_mode):
                                dossiers += 1           # jamais suivi ni vidé
                            else:
                                os.unlink(nom, dir_fd=fd)
                        except OSError:
                            pass
                    if dossiers:
                        self._journal("Cadre photo : %d sous-dossier(s) inattendu(s) laissé(s) en place (seul root a pu les "
                                      "poser)" % dossiers)
                    self.index = {}
                else:
                    if not isinstance(ident, str) or not RE_ID.fullmatch(ident) or ident not in self.index:
                        raise ApiError(404, "Photo introuvable.", "photo")
                    cibles = [ident]
                    try:
                        os.unlink("%s.%s" % (ident, TYPES[self.index[ident]["type"]][0]), dir_fd=fd)
                    except FileNotFoundError:
                        pass
                    self._effacer_vignette(fd, ident)
                    del self.index[ident]
                change = self._oublier(cibles)          # 1.0.65 : retirée(s) aussi des albums
                self._publier()
                self._ecrire_index(fd)
                if change:
                    self._ecrire_albums(fd)
            finally:
                os.close(fd)
        return {"retirees": len(cibles)}

"""Sauvegarde automatique vers le PC (1.0.11).

1.0.12 : par défaut, la sauvegarde part « dès que le PC s'allume » (PC vu en ligne 2 minutes de suite, et
aucune sauvegarde réussie depuis 20 h). Aucune alerte quand le PC est simplement éteint : seulement en cas
d'échec, ou après 3 jours sans sauvegarde réussie (puis tous les 3 jours). Le mode « à heure fixe » reste
possible, avec son ancienne logique d'essais.

À heure fixe (04:00 par défaut), si le PC répond, forge emballe sa configuration (/etc/ydz, /var/lib/ydz,
sans les sauvegardes de paquets, les caches ni, par défaut, les données des apps) dans un
ydz-forge-AAAAMMJJ-HHMM.tar.gz, l'envoie dans le partage Windows « YDZ-Sauvegardes » avec smbclient,
puis ne garde que les N plus récentes sur le PC. PC éteint : nouvel essai toutes les heures jusqu'à
09:00, puis une alerte.

Côté PC, un compte local dédié (ydz-sauvegarde) n'a accès qu'à ce partage ; son mot de passe est tiré
au hasard par le Pi et n'apparaît que dans le script « Préparer le PC » (route protégée par le PIN).
Le mot de passe passe à smbclient par un fichier d'identification en mode 600, jamais en argument.

1.0.58 : sauvegarde VÉRIFIÉE. Pendant l'écriture, forge calcule l'empreinte SHA-256 du fichier chiffré envoyé. Après
chaque sauvegarde réussie (et sur « Vérifier maintenant »), il relit ce fichier sur le PC (smbclient get, même commande
et mêmes protections que l'envoi, vers un fichier temporaire de son dossier de travail), compare l'empreinte, puis
vérifie que l'archive se déchiffre (openssl, la phrase par l'environnement) et se LISTE en flux (tarfile « r|gz » sur la
sortie d'openssl : rien n'est extrait, aucun chemin de l'archive n'est écrit ni montré, taille et durée bornées). En tâche
de fond, annulable, jamais deux à la fois, jamais pendant une sauvegarde, pas si le PC s'est rendormi. Résultat gardé
avec la sauvegarde : verifiee = oui / non / impossible (PC éteint), date, raison en phrase fixe.

1.0.65 : photos du cadre, sur demande (« Inclure les photos du cadre », éteint par défaut, code PIN pour l'allumer). Le
dossier des photos reste dans EXCLUS (jamais parcouru) : photos.pour_sauvegarde() donne les photos de l'index une par
une, revérifiées, plus l'index et les albums ; l'archive porte aussi le dossier lui-même (0700, root) pour qu'une
restauration le recrée avec ses droits. Adapté à une grosse archive (2 Go) : compression légère (des photos ne se
compressent pas), délai du chiffrement selon la taille, place libre vérifiée AVANT (archive en clair + chiffrée) : s'il en
manque, la configuration part quand même, sans les photos, et c'est dit. Envoi (1 h), relecture (1 h, bornée par
prlimit à la taille envoyée), déchiffrement et liste (30 min) : les bornes d'origine suffisent.
"""
import hashlib
import io
import ipaddress
import json
import os
import re
import secrets
import string
import tarfile
import threading
import time
import zlib

from . import config
from .core import ApiError

DOSSIER_TMP = "/var/lib/ydz/tmp"
SOURCES = ("/etc/ydz", "/var/lib/ydz")
DONNEES_APPS = "/var/lib/ydz/donnees"
# 1.0.15 (F-04) : secrets re-créables exclus de l'archive (régénérés à la restauration) : jeton de l'écran local,
# clé SSH d'extinction du PC, sauvegardes/caches. La clé de la tour (cle_tour dans etat.json) reste incluse mais
# l'archive est chiffrée.
EXCLUS = ("/var/lib/ydz/sauvegardes", "/var/lib/ydz/tmp", "/var/lib/ydz/cache",
          "/var/lib/ydz/jeton-local", "/var/lib/ydz/cle-pc", "/var/lib/ydz/cle-pc.pub",
          "/var/lib/ydz/cadre-photo")       # 1.0.60 (A60-01) : photos du cadre (jusqu'à 2 Go) : hors de la sauvegarde
PHOTOS_ARCHIVE = "var/lib/ydz/cadre-photo"      # 1.0.65 : place des photos dans l'archive (celle d'origine)
MARGE_PHOTOS = 10**9                    # 1.0.65 : à laisser libre sur la tour, en plus de l'archive en clair et chiffrée
CHIFFREMENT_S, CHIFFREMENT_DEBIT = 600, 5 * 10**6       # délai d'openssl : 10 min, plus 1 s par tranche de 5 Mo
DOSSIERS_CACHE = ("cache", ".cache", "__pycache__")
DOSSIER_PC = "C:\\YDZ-Sauvegardes"
REGLE_PC = "YDZ-SMB-forge"
RE_HEURE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
RE_PARTAGE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
RE_UTILISATEUR = re.compile(r"^[a-z0-9_-]{1,20}$")
FIN_ESSAIS = 9 * 60          # PC éteint : on réessaie toutes les heures jusqu'à 09:00
MODES = ("pc_allume", "heure")
PC_STABLE_S = 120            # le PC doit répondre 2 minutes de suite avant qu'on lui envoie quoi que ce soit
REESSAI_ECHEC_S = 3 * 3600   # après un échec, mode « PC allumé » : nouvel essai 3 h plus tard
RETARD_ALERTE_S = 3 * 86400  # alerte après 3 jours sans sauvegarde réussie, puis tous les 3 jours
# 1.0.62 : le seuil de l'alerte « aucune sauvegarde réussie depuis N jours » se règle (3, 7, 14, 30 jours, ou jamais :
# 0) ; 7 par défaut. Une alerte au passage du seuil, puis au plus une tous les 3 jours (RETARD_ALERTE_S).
SEUILS_RETARD = (3, 7, 14, 30, 0)
SEUIL_RETARD_DEFAUT = 7
# 1.0.62 : disque du PC plein. Reconnu dans la réponse de smbclient pendant l'envoi ; plus aucun envoi automatique tant
# que la place libre du partage (lue par « du », sans rien envoyer, au plus une fois toutes les 6 h quand le PC est
# allumé) n'a pas de quoi recevoir la dernière archive avec une marge. « Sauvegarder maintenant » reste permis.
MOTIFS_PLEIN = ("NT_STATUS_DISK_FULL", "NT_STATUS_QUOTA_EXCEEDED", "NT_STATUS_ALLOTTED_SPACE_EXCEEDED",
                "No space left on device")
SONDE_PLEIN_S = 6 * 3600
ESSAI_REEL_S = 24 * 3600                # A62-05 : sonde illisible 3 fois : un vrai envoi au plus une fois par 24 h
MARGE_PLEIN = 1.5                       # place à retrouver : 1,5 × la dernière archive envoyée…
MARGE_PLEIN_MIN = 50 * 10**6            # … et au moins 50 Mo
RE_DU = re.compile(r"(\d+)\s+blocks of size\s+(\d+)\.\s+(\d+)\s+blocks available")
CONTROLES_GARDES = 10                   # 1.0.62 : comptes rendus des 10 derniers contrôles de sauvegarde

# 1.0.58 : vérification
# A62-11 : AAAAMMJJ-HHMMSS depuis la 1.0.62 (deux sauvegardes dans la même minute n'ont plus le même nom) ; l'ancien
# format AAAAMMJJ-HHMM reste reconnu (relecture, ménage)
RE_FICHIER = re.compile(r"^ydz-[a-z0-9-]{1,40}-\d{8}-\d{4}(?:\d{2})?\.tar\.gz\.enc$")    # seul nom relu sur le PC
RE_RESTE = re.compile(r"ydz-[a-z0-9-]{1,40}-\d{8}-\d{4}(?:\d{2})?\.tar\.gz(?:\.enc)?")
RE_SHA = re.compile(r"^[0-9a-f]{64}$")
FICHIER_VERIF = "verif.tar.gz.enc"      # copie relue (dossier de travail, effacée après)
DUREE_RELECTURE_MAX = 3600              # relecture sur le PC : 1 h au plus
DUREE_VERIF_MAX = 30 * 60               # A58-05 : déchiffrement + liste : 30 min au plus
MARGE_RELECTURE = 4096                  # A58-01 : la copie relue ne dépasse jamais la taille envoyée + 4 Kio
ENTETE_ETENDU_MAX = 1 << 20             # A58-04 : en-tête PAX ou nom long GNU : 1 Mio au plus
CLAIR_FACTEUR = 1100                    # A58-04 : octets décompressés au plus : 1100 × la taille chiffrée (gzip ne
                                        # compresse jamais mieux que 1032:1 : un vrai fichier presque vide passe) + 1 Gio…
CLAIR_PLANCHER = 2**30                  # (+ 1 Gio)
CLAIR_MAX = 256 * 2**30                 # … et jamais plus de 256 Gio
MARGE_DISQUE = 64 * 10**6               # place à laisser libre sur la tour en plus de la copie relue
REESSAIS_VERIF_S = (3 * 3600, 12 * 3600)   # A58-06 : vérification impossible : nouvel essai 3 h, puis 12 h plus tard
ALERTE_VERIF_S = 3 * 86400              # A58-06 : alerte quand aucune vérification n'a abouti depuis 3 jours…
ALERTE_VERIF_RAPPEL_S = 7 * 86400       # … puis au plus une par semaine
RESUME_ARCHIVE = "ydz-sauvegarde.json"  # dernier fichier ajouté à chaque archive : sa présence dit qu'elle est complète
RAISONS = {                             # phrases fixes : jamais un texte venu du PC, de smbclient ou de l'archive
    "pc_eteint": "Le PC est éteint : la vérification se fera quand il sera allumé.",
    "pc_injoignable": "Le PC ne répond plus (rendormi ?) : la vérification se fera quand il sera allumé.",
    "place": "Pas assez de place sur la tour pour relire la sauvegarde.",
    "usurpation": "L'adresse du PC répond avec une autre carte réseau que prévu : vérification annulée.",
    "introuvable": "Le fichier de la sauvegarde est introuvable sur le PC.",
    "relecture": "Le fichier n'a pas pu être relu sur le PC.",
    "empreinte": "Le fichier relu sur le PC n'est pas celui qui a été envoyé (empreinte différente).",
    "illisible": "L'archive ne se déchiffre pas ou est abîmée.",
    "dechiffrement": "Le déchiffrement de l'archive s'est mal terminé (fichier abîmé ?).",
    "incomplete": "L'archive est incomplète (le résumé de la sauvegarde manque).",
    "trop": "L'archive dépasse la taille ou la durée prévues pour la vérification.",
    "taille": "Le fichier sur le PC n'a pas la bonne taille.",
    "inattendue": "La vérification s'est arrêtée sur une erreur inattendue.",
}
# 1.0.62 : ce qui a été relu, étape par étape (compte rendu d'un contrôle) : phrases fixes, dans l'ordre
ETAPES_CONTROLE = ("Fichier relu sur le PC", "Taille comparée", "Empreinte SHA-256 comparée",
                   "Archive déchiffrée", "Contenu listé (sans rien extraire)")
ETATS_VERIF = ("oui", "non", "impossible", "annulee")   # A58-02 : « annulée » attend un geste de Justin


class Annulee(Exception):
    pass


class _Trop(Exception):
    pass


def empreinte(chemin, annuler=None, fin=None):
    """SHA-256 (hexadécimal) d'un fichier, lu par blocs ; s'arrête si `annuler` est levé ou après `fin` (monotonic)."""
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        while True:
            if annuler is not None and annuler.is_set():
                raise Annulee()
            if fin is not None and time.monotonic() > fin:
                raise _Trop()
            bloc = f.read(1 << 20)
            if not bloc:
                return h.hexdigest()
            h.update(bloc)


class Lecteur:
    """A58-04 : flux tar.gz (sortie d'openssl) DÉCOMPRESSÉ ici, par morceaux bornés : on compte les octets chiffrés
    lus (au plus `maxi`) ET les octets décompressés (au plus `clair_max`), jusqu'à `fin` (monotonic), arrêt sur
    `annuler`. Une archive « bombe » s'arrête au plafond, sans jamais tenir plus de 1 Mio en mémoire."""

    def __init__(self, flux, maxi, clair_max, fin, annuler):
        self.flux, self.maxi, self.clair_max, self.fin, self.annuler = flux, maxi, clair_max, fin, annuler
        self.lus, self.clairs = 0, 0
        self.z = zlib.decompressobj(31)                    # gzip, un seul membre
        self.tampon = b""
        self.fini = False

    def _verifier(self):
        if self.annuler.is_set():
            raise Annulee()
        if time.monotonic() > self.fin:
            raise _Trop()

    def lire(self, n):
        """Exactement `n` octets décompressés (moins seulement à la fin du flux)."""
        morceaux, besoin = [], n
        while besoin > 0:
            if not self.tampon:
                if self.fini:
                    break
                self._verifier()
                if self.z.unconsumed_tail:
                    entree = self.z.unconsumed_tail
                else:
                    entree = self.flux.read(65536) or b""
                    self.lus += len(entree)
                    if self.lus > self.maxi:
                        raise _Trop()
                    if not entree:
                        if not self.z.eof:
                            raise zlib.error("flux tronqué")
                        self.fini = True
                        break
                self.tampon = self.z.decompress(entree, 1 << 20)
                self.clairs += len(self.tampon)
                if self.clairs > self.clair_max:
                    raise _Trop()
                if self.z.eof:
                    self.fini = True
                continue
            pris = self.tampon[:besoin]
            self.tampon = self.tampon[len(pris):]
            morceaux.append(pris)
            besoin -= len(pris)
        return b"".join(morceaux)

    def sauter(self, n):
        while n > 0:
            b = self.lire(min(n, 1 << 20))
            if not b:
                raise EOFError()
            n -= len(b)

    def vider(self):
        """A58-24 : après la fin de l'archive, lit le flux jusqu'au bout (mêmes bornes) : la fin du gzip est atteinte,
        son CRC et sa taille vérifiés par zlib. Rien après le gzip (ni second membre, ni rembourrage)."""
        while self.lire(1 << 20):
            pass
        if not self.z.eof or self.z.unused_data:
            raise Illisible()
        self._verifier()
        if self.flux.read(1):
            raise Illisible()


class Illisible(Exception):
    pass


def _nombre_tar(champ):
    """Champ numérique d'un en-tête tar : octal ASCII, ou binaire (base 256, premier octet 0x80)."""
    if champ[:1] == b"\x80":
        return int.from_bytes(champ[1:], "big")
    t = champ.replace(b"\0", b" ").strip()
    if not t:
        return 0
    if not re.match(rb"^[0-7]+$", t):
        raise Illisible()
    return int(t, 8)


RE_PAX = re.compile(rb"^([1-9][0-9]{0,6}) ")


def lire_pax(donnees, plafond):
    """A58-21 : enregistrements PAX « <longueur> clé=valeur\\n », longueur cohérente, sinon Illisible. Retourne
    {"size": int, "path": bytes} pour ce qui nous sert (A58-20 : taille d'un fichier de 8 Gio et plus)."""
    out, i = {}, 0
    while i < len(donnees):
        if donnees[i:].strip(b"\0") == b"":
            break                                          # rembourrage de fin de bloc
        m = RE_PAX.match(donnees[i:i + 8])
        if not m:
            raise Illisible()
        n = int(m.group(1))
        rec = donnees[i:i + n]
        if len(rec) != n or not rec.endswith(b"\n") or b"=" not in rec[m.end():]:
            raise Illisible()
        cle, val = rec[m.end():-1].split(b"=", 1)
        if not cle:
            raise Illisible()
        if cle == b"size":
            if not re.match(rb"^[0-9]{1,20}$", val):
                raise Illisible()
            if int(val) > plafond:
                raise _Trop()
            out["size"] = int(val)
        elif cle == b"path":
            out["path"] = val
        i += n
    return out


def lister_tar(lecteur):
    """A58-04/05 : liste un flux tar SANS tarfile ni extraction : en-têtes de 512 octets lus un par un, contenus sautés,
    aucun nom gardé (seule question : le résumé de la sauvegarde est-il là ?). En-têtes étendus (PAX « x »/« g », GNU
    « L »/« K ») bornés à 1 Mio. Mémoire stable quelle que soit la taille. Retourne (entrées, résumé présent)."""
    n, resume, etendu, pax, glob = 0, False, False, {}, {}
    while True:
        h = lecteur.lire(512)
        if len(h) < 512:
            raise Illisible()                          # pas de fin d'archive (deux blocs nuls) : tronquée
        if h == b"\0" * 512:
            lecteur.vider()                            # A58-24 : jusqu'au bout du gzip (CRC vérifié)
            return n, resume
        somme = _nombre_tar(h[148:156])
        if somme != sum(h[:148]) + 256 + sum(h[156:]):
            raise Illisible()
        taille = _nombre_tar(h[124:136])
        typ = h[156:157]
        if typ in (b"x", b"g", b"L", b"K"):
            if taille > ENTETE_ETENDU_MAX:
                raise _Trop()
            contenu = lecteur.lire(taille)             # au plus 1 Mio
            if len(contenu) < taille:
                raise EOFError()
            lecteur.sauter(-(-taille // 512) * 512 - taille)
            if typ in (b"x", b"g"):
                lu = lire_pax(contenu, lecteur.clair_max)      # A58-21 : forme vérifiée
                if typ == b"x":
                    pax = lu                           # A58-20 : s'applique à l'entrée suivante seulement
                else:
                    glob.update(lu)                    # « g » : à toutes les entrées suivantes (comme tarfile)
            else:
                etendu = True                          # nom long GNU : l'entrée suivante n'est pas le résumé
            continue
        eff = dict(glob, **pax)
        if "size" in eff:
            taille = eff["size"]                       # A58-20 : fichier de 8 Gio et plus (taille 0 dans l'en-tête)
        nom = eff.get("path", h[:100].split(b"\0", 1)[0] if h[345:350] == b"\0" * 5 else None)
        n += 1
        if not etendu and nom == RESUME_ARCHIVE.encode() and typ in (b"0", b"\0"):
            resume = True
        etendu, pax = False, {}
        if typ not in (b"1", b"2", b"3", b"4", b"5", b"6"):   # liens, périphériques, dossiers, tubes : sans contenu
            lecteur.sauter(-(-taille // 512) * 512)


DEFAUTS = {"actif": False, "hote": None, "partage": "YDZ-Sauvegardes", "utilisateur": "ydz-sauvegarde",
           "mot_de_passe": None, "heure": "04:00", "garder": 7, "inclure_donnees_apps": False,
           "inclure_photos": False, "mode": "pc_allume", "intervalle_h": 20, "alerte_jours": SEUIL_RETARD_DEFAUT}


class ErreurSauvegarde(Exception):
    pass


def mot_de_passe(n=20):
    """Lettres et chiffres seulement (rien à échapper dans PowerShell ni dans smbclient), avec au moins une
    majuscule, une minuscule et un chiffre (règles de complexité de Windows si elles sont actives)."""
    alpha = string.ascii_letters + string.digits
    while True:
        p = "".join(secrets.choice(alpha) for _ in range(n))
        if any(c.islower() for c in p) and any(c.isupper() for c in p) and any(c.isdigit() for c in p):
            return p


def minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def fin_essais(debut):
    """Fin de la fenêtre d'essais : 09:00 pour une sauvegarde de nuit, sinon 5 h après (même jour)."""
    return FIN_ESSAIS if debut < FIN_ESSAIS else min(debut + 300, 24 * 60)


def nom_archive(noeud, t):
    return "ydz-%s-%s.tar.gz" % (noeud, time.strftime("%Y%m%d-%H%M%S", time.localtime(t)))


def cle_horo(nom):
    """Clé de tri d'un nom d'archive : AAAAMMJJ-HHMMSS (l'ancien format sans secondes compte pour :00)."""
    m = re.search(r"(\d{8})-(\d{4})(\d{2})?\.tar", nom)
    return (m.group(1) + m.group(2) + (m.group(3) or "00")) if m else ""


def exclu(chemin, inclure_donnees=False):
    """Vrai si ce chemin absolu ne doit pas entrer dans l'archive."""
    for e in EXCLUS + (() if inclure_donnees else (DONNEES_APPS,)):
        if chemin == e or chemin.startswith(e + "/"):
            return True
    return any(p in DOSSIERS_CACHE for p in chemin.split("/"))


def chemin_reseau(hote, ip_tour):
    """1.0.65 : par où passe l'envoi, d'après l'adresse du PC : (genre, phrase). smbclient parle directement à cette
    adresse (SMB3) : la tour ne choisit pas la route, on ne dit donc que ce que l'adresse permet d'affirmer."""
    try:
        ip = ipaddress.IPv4Address(hote)
    except ValueError:
        return "inconnu", "L'adresse du PC n'est pas encore réglée."
    if ip in ipaddress.IPv4Network("100.64.0.0/10"):
        return "tailscale", ("Attention : %s est une adresse Tailscale. L'envoi peut passer par Internet, donc par ta 4G." % ip)
    if not any(ip in ipaddress.IPv4Network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        return "internet", "Attention : %s n'est pas une adresse de la maison. L'envoi passerait par Internet, donc par ta 4G." % ip
    try:
        meme = ip in ipaddress.IPv4Network("%s/24" % ip_tour, strict=False)
    except ValueError:
        meme = False
    if meme:
        return "maison", ("La tour envoie directement au PC (%s), sur le même réseau qu'elle : ça reste dans la maison et "
                          "n'use pas la 4G." % ip)
    return "autre", ("Le PC (%s) n'est pas sur le même réseau que la tour : selon ta box, l'envoi peut sortir de la "
                     "maison." % ip)


def ajouter_photos(tar, photos):
    """1.0.65 : le dossier du cadre (0700) puis ses fichiers (0600), à leur place d'origine. `photos` : itérable de
    (nom, octets, date). Retourne le nombre de fichiers ajoutés."""
    n = 0
    d = tarfile.TarInfo(PHOTOS_ARCHIVE)
    d.type, d.mode, d.mtime = tarfile.DIRTYPE, 0o700, int(time.time())
    tar.addfile(d)                                  # propriétaire : root (0:0), valeur par défaut de TarInfo
    for nom, donnees, t in photos:
        ti = tarfile.TarInfo(PHOTOS_ARCHIVE + "/" + nom)
        ti.size, ti.mtime, ti.mode = len(donnees), int(t), 0o600
        tar.addfile(ti, io.BytesIO(donnees))
        n += 1
    return n


def construire_archive(dest, sources, exclure, extra=None, photos=None):
    """tar.gz de `sources` (chemins absolus) moins ce que `exclure(chemin)` refuse, plus `extra`
    ({nom: octets}) et, sur demande, les photos du cadre (`photos` : voir ajouter_photos). Un fichier qui disparaît ou change pendant la lecture est sauté, pas fatal.
    Retourne (nombre de fichiers, liste des sautés)."""
    n, sautes = 0, []
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with tarfile.open(dest, "w:gz", compresslevel=6 if photos is None else 1) as tar:
        for src in sources:
            if not os.path.isdir(src) or exclure(src):
                continue
            for racine, dossiers, fichiers in os.walk(src):
                dossiers[:] = sorted(d for d in dossiers if not exclure(os.path.join(racine, d)))
                for f in sorted(fichiers):
                    p = os.path.join(racine, f)
                    if exclure(p) or os.path.abspath(p) == os.path.abspath(dest):
                        continue
                    if not (os.path.isfile(p) or os.path.islink(p)):
                        continue                         # sockets, tubes…
                    try:
                        tar.add(p, arcname=p.lstrip("/"), recursive=False)
                        n += 1
                    except OSError:
                        sautes.append(p)
        if photos is not None:
            n += ajouter_photos(tar, photos)
        for nom, data in (extra or {}).items():
            ti = tarfile.TarInfo(nom)
            ti.size, ti.mtime, ti.mode = len(data), int(time.time()), 0o600
            tar.addfile(ti, io.BytesIO(data))
            n += 1
    return n, sautes


def erreur_smb(texte):
    """Sortie de smbclient -> explication en français."""
    t = texte or ""
    for motif, msg in (
            ("NT_STATUS_LOGON_FAILURE", "Le PC refuse le mot de passe : relance « Préparer le PC »."),
            ("NT_STATUS_ACCOUNT_DISABLED", "Le compte ydz-sauvegarde est désactivé sur le PC : relance « Préparer le PC »."),
            ("NT_STATUS_PASSWORD_EXPIRED", "Le mot de passe a expiré sur le PC : relance « Préparer le PC »."),
            ("NT_STATUS_BAD_NETWORK_NAME", "Le partage n'existe pas sur le PC : lance « Préparer le PC »."),
            ("NT_STATUS_ACCESS_DENIED", "Le PC refuse l'écriture dans le partage : relance « Préparer le PC »."),
            ("NT_STATUS_DISK_FULL", "Le disque du PC est plein."),
            ("NT_STATUS_QUOTA_EXCEEDED", "Le disque du PC est plein (quota du compte ydz-sauvegarde atteint)."),
            ("NT_STATUS_ALLOTTED_SPACE_EXCEEDED", "Le disque du PC est plein (espace alloué dépassé)."),
            ("No space left on device", "Le disque du PC est plein."),
            ("NT_STATUS_IO_TIMEOUT", "Le PC ne répond pas sur le port 445 (pare-feu ?) : relance « Préparer le PC »."),
            ("NT_STATUS_CONNECTION_REFUSED", "Le partage de fichiers du PC ne répond pas (port 445 fermé)."),
            ("NT_STATUS_HOST_UNREACHABLE", "Le PC est injoignable."),
            ("NT_STATUS_NETWORK_UNREACHABLE", "Le PC est injoignable."),
            ("NT_STATUS_UNSUCCESSFUL", "Le PC est injoignable sur le port 445 (pare-feu ?).")):
        if motif in t:
            return msg
    m = re.search(r"NT_STATUS_[A-Z_]+", t)
    if m:
        return "Le PC a répondu %s." % m.group(0)
    lignes = [x for x in t.strip().splitlines() if x.strip()]
    return "smbclient : %s" % lignes[-1][:160] if lignes else "Envoi impossible (raison inconnue)."


def disque_plein(texte):
    """1.0.62 : la réponse de smbclient dit-elle que le disque du PC (ou le quota du compte) est plein ?"""
    return any(m in (texte or "") for m in MOTIFS_PLEIN)


def lire_du(texte):
    """Sortie de `smbclient -c du` -> octets libres sur le partage, ou None."""
    m = RE_DU.search(texte or "")
    if not m:
        return None
    return int(m.group(2)) * int(m.group(3))


def lire_ls(texte, prefixe):
    """Sortie de `smbclient -c ls` -> noms des archives YDZ de ce nœud, triées du plus ancien au plus récent.
    1.0.15 : chiffrées (.tar.gz.enc) comme anciennes (.tar.gz) ; tri sur l'horodatage AAAAMMJJ-HHMM."""
    rx = re.compile(r"^\s*(%s-\d{8}-\d{4}(?:\d{2})?\.tar\.gz(?:\.enc)?)\s" % re.escape(prefixe))
    noms = {m.group(1) for m in (rx.match(l) for l in (texte or "").splitlines()) if m}
    return sorted(noms, key=cle_horo)


def octets_fr(n):
    for u, d in (("Go", 1e9), ("Mo", 1e6), ("Ko", 1e3)):
        if n >= d:
            return ("%.1f %s" % (n / d, u)).replace(".", ",")
    return "%d octets" % n


def script_powershell(utilisateur, mdp, partage, ip_pi, dossier=DOSSIER_PC, regle=REGLE_PC):
    """Commandes à coller dans un PowerShell administrateur sur le PC. On peut les relancer :
    elles mettent à jour ce qui existe déjà (mot de passe, droits, partage, pare-feu)."""
    for v, rx in ((utilisateur, RE_UTILISATEUR), (partage, RE_PARTAGE), (mdp, re.compile(r"^[A-Za-z0-9]{12,64}$")),
                  (ip_pi, config._RE_IP)):
        if not isinstance(v, str) or not rx.match(v):
            raise ValueError("valeur refusée dans le script : %r" % (v,))
    return "\n".join([
        "$ErrorActionPreference = 'Stop'",
        "$u = '%s'; $p = ConvertTo-SecureString '%s' -AsPlainText -Force" % (utilisateur, mdp),
        "$d = '%s'; $s = '%s'" % (dossier, partage),
        "# 1. compte local dédié (mot de passe sans expiration), caché de l'écran de connexion",
        "if (Get-LocalUser -Name $u -ErrorAction SilentlyContinue) { Set-LocalUser -Name $u -Password $p "
        "-PasswordNeverExpires $true -UserMayChangePassword $false; Enable-LocalUser -Name $u }",
        "else { New-LocalUser -Name $u -Password $p -PasswordNeverExpires -UserMayNotChangePassword "
        "-AccountNeverExpires -Description 'Sauvegardes de la tour YDZ' | Out-Null }",
        "$k = 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon\\SpecialAccounts\\UserList'",
        "New-Item -Path $k -Force | Out-Null; New-ItemProperty -Path $k -Name $u -Value 0 -PropertyType DWord -Force | Out-Null",
        "# 2. dossier, avec le droit « Modifier » pour ce compte",
        "New-Item -ItemType Directory -Force -Path $d | Out-Null",
        "icacls $d /grant \"${u}:(OI)(CI)M\" | Out-Null",
        "# 3. partage réservé à ce compte",
        "if (Get-SmbShare -Name $s -ErrorAction SilentlyContinue) {",
        "  Grant-SmbShareAccess -Name $s -AccountName $u -AccessRight Full -Force | Out-Null",
        "  Get-SmbShareAccess -Name $s | Where-Object { $_.AccountName -notlike \"*\\$u\" } | "
        "ForEach-Object { Revoke-SmbShareAccess -Name $s -AccountName $_.AccountName -Force | Out-Null }",
        "} else { New-SmbShare -Name $s -Path $d -FullAccess $u -Description 'Sauvegardes YDZ' | Out-Null }",
        "# 4. pare-feu : port 445 ouvert pour forge seulement, quel que soit le profil réseau (Public compris)",
        "Remove-NetFirewallRule -Name '%s' -ErrorAction SilentlyContinue" % regle,
        "New-NetFirewallRule -Name '%s' -DisplayName 'YDZ : sauvegardes de forge (SMB)' -Direction Inbound "
        "-Protocol TCP -LocalPort 445 -RemoteAddress %s -Action Allow -Profile Any | Out-Null" % (regle, ip_pi),
        "Write-Host 'YDZ : le PC est pret a recevoir les sauvegardes.' -ForegroundColor Green",
    ])


class Sauvegarde:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.conf = hub.node.conf
        self.reel = type(self.sys).__name__ == "System"
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.en_cours = False
        self.etape = None
        self.sources = SOURCES
        self.dossier_tmp = DOSSIER_TMP
        self._jour = None             # jour (AAAA-MM-JJ) déjà traité par la planification
        self._essaye = None           # jour où un essai a eu lieu (PC éteint)
        self._essai = None            # prochain essai (minutes depuis minuit)
        self._pc_depuis = None        # mode « PC allumé » : depuis quand le PC répond (heure)
        self._apres = 0               # mode « PC allumé » : pas de nouvel essai avant (heure), après un échec
        # 1.0.58 : vérification (en mémoire ; le résultat va avec la sauvegarde dans l'état)
        self.verif_en_cours = False
        self.verif_etape = None
        self._annuler = threading.Event()
        self._verif_apres = 0         # pas de nouvel essai automatique avant (heure), après « impossible »
        self._impossibles = 0         # A58-06 : essais « impossible » d'affilée (espacement 3 h puis 12 h)
        self._smb_chiffre = None      # A58-09 : smbclient connaît --client-protection ? (demandé une fois)
        self._deja_plein = False      # 1.0.62 : le mode « disque du PC plein » était-il déjà là (alerte une seule fois)
        self._verif_info = {}         # 1.0.62 : ce que la vérification en cours a relu (compte rendu)
        self._menage_demande = False  # A62-05 : « garder » a baissé : ménage sur le PC dès qu'il répond
        self._menage_tmp()

    def _menage_tmp(self):
        """A58-10 : au démarrage du démon, restes d'une vérification ou d'un envoi interrompus (copie relue,
        identifiants SMB) effacés ; le dossier de travail est en 0700."""
        try:
            if os.path.isdir(self.dossier_tmp):
                for f in os.listdir(self.dossier_tmp):
                    if f.startswith("verif.") or f in ("smb-auth-verif", "smb-auth", "smb-auth-sonde", "smb-auth-menage") \
                            or RE_RESTE.fullmatch(f):    # 1.0.65 : archive d'un envoi coupé (courant) : photos comprises
                        try:
                            os.remove(os.path.join(self.dossier_tmp, f))
                        except OSError:
                            pass
                os.chmod(self.dossier_tmp, 0o700)
        except OSError:
            pass

    def _dossier(self):
        os.makedirs(self.dossier_tmp, mode=0o700, exist_ok=True)
        try:
            os.chmod(self.dossier_tmp, 0o700)
        except OSError:
            pass

    # --- réglages --------------------------------------------------------------------------------------
    def reglages(self):
        r = dict(DEFAUTS)
        r.update(self.state.get("sauvegarde") or {})
        if r.get("mode") not in MODES:          # réglages d'avant 1.0.12 : le nouveau mode par défaut
            r["mode"] = DEFAUTS["mode"]
        if r.get("alerte_jours") not in SEUILS_RETARD or isinstance(r.get("alerte_jours"), bool):
            r["alerte_jours"] = SEUIL_RETARD_DEFAUT  # 1.0.62 : seuil de l'alerte « aucune sauvegarde depuis N jours »
        if not r.get("hote"):
            r["hote"] = self.conf.get("wol_ip")
        if not r.get("mot_de_passe"):
            r["mot_de_passe"] = mot_de_passe()
            self.state.set("sauvegarde", r)
        if not r.get("phrase"):                       # 1.0.15 : phrase de chiffrement de l'archive (montrée une fois)
            r["phrase"] = mot_de_passe(24)
            self.state.set("sauvegarde", r)
        return r

    def derniere(self):
        return (self.state.get("sauvegarde_etat") or {}).get("derniere")

    def derniere_publique(self):
        """La dernière sauvegarde pour l'interface : sans l'empreinte, avec l'état de la vérification (1.0.58)."""
        d = self.derniere()
        if not isinstance(d, dict):
            return None
        out = {k: d.get(k) for k in ("t", "ok", "taille", "erreur", "fichier")}
        v = d.get("verifiee") if d.get("verifiee") in ETATS_VERIF else None
        out["verifiee"] = "en_cours" if self.verif_en_cours else v
        out["verifiee_le"] = d.get("verifiee_le") if v else None
        out["verif_raison"] = d.get("verif_raison") if v in ("non", "impossible") and d.get("verif_raison") in RAISONS.values() else None
        out["verifiable"] = self._verifiable(d)
        # 1.0.65 : photos du cadre dans cette sauvegarde (nombre), ou pourquoi elles n'y sont pas
        out["photos"] = d["photos"] if type(d.get("photos")) is int and d["photos"] >= 0 else None
        out["photos_absentes"] = d.get("photos_absentes") if d.get("photos_absentes") in ("place", "illisible") else None
        return out

    def configuree(self, r=None):
        """1.0.62 : la sauvegarde automatique est-elle en place (activée, avec l'adresse du PC) ?"""
        r = r or self.reglages()
        return bool(r["actif"] and r.get("hote"))

    def retard(self, r=None, e=None):
        """1.0.62 : {"jours", "depuis", "seuil"} quand aucune sauvegarde n'a réussi depuis le seuil choisi (sauvegarde
        configurée seulement), sinon None. Sert au bandeau de l'accueil et à l'alerte."""
        r = r or self.reglages()
        e = e if e is not None else (self.state.get("sauvegarde_etat") or {})
        seuil = r["alerte_jours"]
        if not seuil or not self.configuree(r):
            return None
        ok = e.get("dernier_ok") if isinstance(e.get("dernier_ok"), int) else 0
        suivi = e.get("suivi_depuis") if isinstance(e.get("suivi_depuis"), int) else 0
        ref = max(ok, suivi)
        if not ref:
            return None
        jours = int((self.sys.now() - ref) // 86400)
        if jours < seuil:
            return None
        return {"jours": jours, "depuis": ok or None, "seuil": seuil, "pc_plein": bool(self.pc_plein(e))}

    def pc_plein(self, e=None):
        """1.0.62 : l'état « disque du PC plein » (mode dégradé), ou None."""
        e = e if e is not None else (self.state.get("sauvegarde_etat") or {})
        p = e.get("pc_plein")
        return p if isinstance(p, dict) and isinstance(p.get("depuis"), int) else None

    def degrade_public(self, e=None):
        p = self.pc_plein(e)
        if not p:
            return None
        return {"raison": "pc_plein", "depuis": p["depuis"], "besoin": p.get("besoin") if isinstance(p.get("besoin"), int) else None,
                "libre_pc": p.get("libre") if isinstance(p.get("libre"), int) else None,
                "sonde_le": p.get("sonde_le") if isinstance(p.get("sonde_le"), int) else None,
                "texte": "Le disque du PC est plein : les sauvegardes automatiques sont en pause.",
                "quoi_faire": ["Libère de la place sur le disque du PC (Corbeille, Téléchargements, vieux fichiers).",
                               "Ou garde moins de sauvegardes sur le PC (« Garder sur le PC », plus bas).",
                               "La tour regarde toute seule la place libre quand le PC est allumé (toutes les 6 h au plus) "
                               "et reprend dès qu'il y a de quoi ; « Sauvegarder maintenant » essaie tout de suite."]}

    def controles(self):
        """1.0.62 : comptes rendus des 10 derniers contrôles (du plus récent au plus ancien), champs vérifiés."""
        out = []
        for c in (self.state.get("sauvegarde_etat") or {}).get("controles") or []:
            if not isinstance(c, dict) or not isinstance(c.get("t"), int) or c.get("resultat") not in ETATS_VERIF:
                continue
            entier = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
            out.append({"t": c["t"], "duree_s": entier(c.get("duree_s")), "taille": entier(c.get("taille")),
                        "fichiers": entier(c.get("fichiers")), "resultat": c["resultat"],
                        "relu": [x for x in c.get("relu") or [] if x in ETAPES_CONTROLE],
                        "raison": c.get("raison") if c.get("raison") in RAISONS.values() else None,
                        "sauvegarde_t": entier(c.get("sauvegarde_t")), "manuel": c.get("manuel") is True})
        return list(reversed(out[-CONTROLES_GARDES:]))

    def status(self, complet=False):
        """Pour /api/etat et GET /api/sauvegarde : jamais le mot de passe. 1.0.62 : `complet` (GET /api/sauvegarde)
        ajoute les comptes rendus des derniers contrôles."""
        r = self.reglages()
        e = self.state.get("sauvegarde_etat") or {}
        ok = e.get("dernier_ok")
        extra = {"alerte_jours": r["alerte_jours"], "seuils_alerte": list(SEUILS_RETARD), "configuree": self.configuree(r),
                 "retard": self.retard(r, e), "degrade": self.degrade_public(e)}
        if complet:
            extra["controles"] = self.controles()
            extra["photos_cadre"] = self.photos_cadre(r)
        return dict(extra, **{"actif": r["actif"], "heure": r["heure"], "garder": r["garder"], "mode": r["mode"],
                "intervalle_h": r["intervalle_h"], "fait_aujourdhui": bool(ok) and time.strftime(
                    "%Y-%m-%d", time.localtime(ok)) == time.strftime("%Y-%m-%d", time.localtime(self.sys.now())),
                "pc_en_ligne_depuis": self._pc_depuis,
                "inclure_donnees_apps": r["inclure_donnees_apps"], "inclure_photos": r["inclure_photos"] is True, "hote": r["hote"], "partage": r["partage"],
                "utilisateur": r["utilisateur"], "mot_de_passe_defini": bool(r["mot_de_passe"]),
                "derniere": self.derniere_publique(), "verif_etape": self.verif_etape if self.verif_en_cours else None,
                "dernier_succes": (self.state.get("sauvegarde_etat") or {}).get("dernier_ok"),
                "prochaine": self.prochaine(r), "en_cours": self.en_cours, "etape": self.etape,
                "phrase_definie": bool(r.get("phrase")), "chiffree": True,
                "smbclient": bool(self.sys.which("smbclient")), "openssl": bool(self.sys.which("openssl"))})

    def photos_cadre(self, r=None):
        """1.0.65 : ce qu'inclure les photos du cadre veut dire, annoncé AVANT d'activer : nombre, taille, place sur le PC
        avec le nombre de sauvegardes gardées, place qui manque sur la tour, chemin réseau."""
        r = r or self.reglages()
        try:
            nombre, octets = self.hub.photos.poids()
        except Exception:
            return None                          # dossier des photos refusé : la page du cadre le dit
        genre, phrase = chemin_reseau(r.get("hote"), self.sys.primary_ip())
        return {"nombre": nombre, "octets": octets, "garder": r["garder"], "octets_pc": octets * r["garder"],
                "place_ok": self._place_photos(octets), "chemin": genre, "chemin_texte": phrase}

    def _place_photos(self, octets):
        """L'archive en clair PUIS la chiffrée tiennent-elles ensemble dans le dossier de travail, avec une marge ?"""
        libre = self.sys.statvfs(self.dossier_tmp) or self.sys.statvfs(os.path.dirname(self.dossier_tmp))
        return not libre or libre[1] >= 2 * octets + MARGE_PHOTOS

    def regler(self, b):
        r = self.reglages()
        avant_actif = r["actif"]
        avant_conf = self.configuree(r)
        avant_garder = r["garder"]
        for k in ("actif", "inclure_donnees_apps", "inclure_photos"):
            if k in b:
                if not isinstance(b[k], bool):
                    raise ApiError(400, "Champ « %s » invalide." % k, k)
                r[k] = b[k]
        if "mode" in b:
            if b["mode"] not in MODES:
                raise ApiError(400, "Mode inconnu : « pc_allume » (dès que le PC s'allume) ou « heure ».", "mode")
            r["mode"] = b["mode"]
        if "intervalle_h" in b:
            v = b["intervalle_h"]
            if isinstance(v, bool) or not isinstance(v, int) or not 6 <= v <= 72:
                raise ApiError(400, "Écart entre deux sauvegardes : de 6 à 72 heures.", "intervalle_h")
            r["intervalle_h"] = v
        if "alerte_jours" in b:                  # 1.0.62 : 3, 7, 14, 30 jours, ou 0 (jamais)
            v = b["alerte_jours"]
            if isinstance(v, bool) or v not in SEUILS_RETARD:
                raise ApiError(400, "Alerte après 3, 7, 14 ou 30 jours sans sauvegarde, ou jamais (0).", "alerte_jours")
            r["alerte_jours"] = v
        if "heure" in b:
            if not isinstance(b["heure"], str) or not RE_HEURE.match(b["heure"]):
                raise ApiError(400, "Heure invalide (forme attendue : 04:00).", "heure")
            r["heure"] = b["heure"]
        if "garder" in b:
            v = b["garder"]
            if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 60:
                raise ApiError(400, "Garde de 1 à 60 sauvegardes sur le PC.", "garder")
            r["garder"] = v
        if "hote" in b:
            if not isinstance(b["hote"], str) or not config._RE_IP.match(b["hote"]):
                raise ApiError(400, "Adresse IP du PC invalide (exemple : 192.168.1.23).", "hote")
            r["hote"] = b["hote"]
        if "partage" in b:
            if not isinstance(b["partage"], str) or not RE_PARTAGE.match(b["partage"]):
                raise ApiError(400, "Nom de partage invalide : lettres, chiffres et tirets.", "partage")
            r["partage"] = b["partage"]
        if (b.get("actif") is True and not avant_actif) or (not avant_conf and self.configuree(r)):
            e = dict(self.state.get("sauvegarde_etat") or {})
            # le compte de l'alerte de retard repart de l'activation, ou du moment où la sauvegarde devient configurée
            # (adresse du PC saisie après coup : A62-11)
            e["suivi_depuis"] = int(self.sys.now())
            self.state.set("sauvegarde_etat", e)
        if r["garder"] < avant_garder:
            self._menage_demande = True            # A62-05 : ménage sur le PC dès qu'il répond
        self.state.set("sauvegarde", r)
        self._jour = None             # nouvelle heure : la planification repart de zéro
        self._apres = 0
        return self.status()

    def preparer_pc(self, nouveau=False):
        """Script PowerShell pour le PC. Contient le mot de passe : route « action » seulement."""
        r = self.reglages()
        if nouveau:
            r["mot_de_passe"] = mot_de_passe()
            self.state.set("sauvegarde", r)
        ip = self.sys.primary_ip() or "192.168.1.41"
        return {"script": script_powershell(r["utilisateur"], r["mot_de_passe"], r["partage"], ip),
                "utilisateur": r["utilisateur"], "partage": r["partage"], "hote": r["hote"], "dossier": DOSSIER_PC,
                "ip_pi": ip, "regle": REGLE_PC, "phrase": r["phrase"],      # montrée une fois : à noter de côté
                "restaurer": "openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in ARCHIVE.tar.gz.enc "
                             "-out ydz.tar.gz -pass pass:<phrase>  puis  sudo tar -xzf ydz.tar.gz -C /"}

    # --- planification -----------------------------------------------------------------------------------
    def prochaine(self, r=None):
        r = r or self.reglages()
        if not r["actif"]:
            return None
        now = self.sys.now()
        if r["mode"] == "pc_allume":
            # pas d'heure : « dès que le PC s'allume », mais pas avant la fin de l'écart depuis la dernière réussie
            ok = (self.state.get("sauvegarde_etat") or {}).get("dernier_ok")
            return int(max(now, (ok or 0) + r["intervalle_h"] * 3600, self._apres))
        t = time.localtime(now)
        m = t.tm_hour * 60 + t.tm_min
        debut = minutes(r["heure"])
        fin = fin_essais(debut)
        jour = time.strftime("%Y-%m-%d", t)

        def a(jours, mins):
            base = time.mktime((t.tm_year, t.tm_mon, t.tm_mday + jours, mins // 60, mins % 60, 0, 0, 0, -1))
            return int(base)
        if self._jour == jour or m >= fin:
            return a(1, debut)
        if m < debut:
            return a(0, debut)
        return a(0, self._essai) if self._essai and self._essaye == jour and self._essai > m else int(now)

    def start(self):
        if self.reel:
            threading.Thread(target=self._boucle, name="ydz-sauvegarde", daemon=True).start()

    def _boucle(self):
        time.sleep(30)
        while not self.stop.is_set():
            try:
                self.planifier()
            except Exception:
                pass
            self.stop.wait(60)

    def pc_allume(self, r):
        return bool(self.hub.wol._online(r["hote"]))

    def planifier(self):
        r = self.reglages()
        if not r["actif"]:
            self._pc_depuis = None
            return
        self.surveiller_retard()
        if self.en_cours:
            return
        if self._menage_demande and not self.verif_en_cours and self.pc_allume(r):
            self._menage_demande = False
            auth = os.path.join(self.dossier_tmp, "smb-auth-menage")
            try:
                self._dossier()
                self.sys.write(auth, "username = %s\npassword = %s\n" % (r["utilisateur"], r["mot_de_passe"]), mode=0o600)
                self._elaguer(r, auth)
            except Exception:
                pass
            finally:
                self.sys.remove(auth)
        self._verifier_en_attente(r)
        if r["mode"] == "pc_allume":
            return self._planifier_pc(r)
        t = time.localtime(self.sys.now())
        jour = time.strftime("%Y-%m-%d", t)
        m = t.tm_hour * 60 + t.tm_min
        debut = minutes(r["heure"])
        fin = fin_essais(debut)
        if self._jour is None:
            # au démarrage du démon : la sauvegarde du jour est-elle déjà faite ?
            d = self.derniere()
            self._jour = ""
            if d and d.get("t"):
                td = time.localtime(d["t"])
                if time.strftime("%Y-%m-%d", td) == jour and td.tm_hour * 60 + td.tm_min >= debut:
                    self._jour = jour
        if self._jour == jour:
            return
        if debut <= m < fin:
            if self._essaye == jour and self._essai is not None and m < self._essai:
                return
            self._essaye = jour
            if not self.pc_allume(r):
                self._essai = m + 60
                return
            if not self._place_retrouvee(r):     # 1.0.62 : disque du PC plein : pas d'envoi, pas d'alerte quotidienne
                self._jour = jour
                return
            self._jour = jour
            self._essai = None
            try:
                self.lancer(manuel=False)
            except ApiError:
                pass
        elif m >= fin and self._essaye == jour:
            self._jour = jour
            self._essai = None
            self._enregistrer(False, erreur="Le PC est resté éteint jusqu'à %02d:%02d." % (fin // 60, fin % 60))
            self.hub.alerte("sauvegarde", "warn", "Sauvegarde impossible : le PC est éteint")

    def _planifier_pc(self, r):
        """Mode « dès que le PC s'allume » (appelé chaque minute). Aucune alerte quand le PC est éteint."""
        now = self.sys.now()
        if not self.pc_allume(r):
            self._pc_depuis = None
            return
        if self._pc_depuis is None:
            self._pc_depuis = now
            return
        if now - self._pc_depuis < PC_STABLE_S or now < self._apres:
            return
        ok = (self.state.get("sauvegarde_etat") or {}).get("dernier_ok")
        if ok and now - ok < r["intervalle_h"] * 3600:
            return
        if not self._place_retrouvee(r):         # 1.0.62 : disque du PC plein : aucun envoi tant que la place manque
            return
        self._apres = now + REESSAI_ECHEC_S      # en cas d'échec, on ne réessaie pas avant 3 h
        try:
            self.lancer(manuel=False)
        except ApiError:
            pass

    def _place_retrouvee(self, r):
        """1.0.62 : mode « disque du PC plein » : vrai si un envoi automatique peut partir. Au plus une fois toutes les
        6 h (PC allumé), la tour lit la place libre du partage (« du » : quelques octets, rien n'est envoyé). Assez de
        place pour la dernière archive avec une marge : l'envoi repart. Sinon : rien, ni essai, ni alerte."""
        e = dict(self.state.get("sauvegarde_etat") or {})
        p = self.pc_plein(e)
        if not p:
            return True
        now = self.sys.now()
        if now - (p.get("sonde_le") or 0) < SONDE_PLEIN_S or not self.sys.which("smbclient"):
            return False
        auth = os.path.join(self.dossier_tmp, "smb-auth-sonde")       # A62-11 : jamais celui d'un envoi en cours
        libre = None
        try:
            self._dossier()
            self.sys.write(auth, "username = %s\npassword = %s\n" % (r["utilisateur"], r["mot_de_passe"]), mode=0o600)
            res = self._smb(r, auth, "du", timeout=60)
            libre = lire_du(res.out + "\n" + res.err) if res.ok else None
        except Exception:
            libre = None
        finally:
            self.sys.remove(auth)
        illisibles = 0 if libre is not None else int(p.get("illisibles") or 0) + 1
        p = dict(p, sonde_le=int(now), libre=libre, illisibles=illisibles)
        # A62-05 : la sonde ne se lit pas (droits, sortie inattendue, délai) 3 fois de suite : un VRAI envoi est tenté, au
        # plus une fois par 24 h ; le mode dégradé ne reste jamais bloqué pour toujours
        essai = illisibles >= 3 and now - (p.get("essai_reel_le") or 0) >= ESSAI_REEL_S
        if essai:
            p["essai_reel_le"] = int(now)
        e["pc_plein"] = p
        self.state.set("sauvegarde_etat", e)
        return essai or (libre is not None and libre >= (p.get("besoin") or MARGE_PLEIN_MIN))

    def surveiller_retard(self):
        """1.0.62 : alerte « aucune sauvegarde réussie depuis N jours » (N réglable : 3, 7 par défaut, 14, 30, ou jamais),
        seulement si la sauvegarde est configurée ; une alerte au passage du seuil, puis au plus une tous les 3 jours
        (horodatage gardé : un redémarrage du démon ne la répète pas). Le PC éteint est le cas normal : le message dit
        quoi faire. Une écriture par alerte, aucune sinon (sauf le tout premier point de départ)."""
        now = self.sys.now()
        r = self.reglages()
        e = dict(self.state.get("sauvegarde_etat") or {})
        ref = max(e.get("dernier_ok") or 0, e.get("suivi_depuis") or 0)
        if not ref:
            e["suivi_depuis"] = int(now)          # sauvegarde activée sans réussite connue : on compte d'ici
            self.state.set("sauvegarde_etat", e)
            return None
        ret = self.retard(r, e)
        if not ret:
            return None
        derniere_alerte = e.get("alerte_retard") or 0
        if derniere_alerte > ref and now - derniere_alerte < RETARD_ALERTE_S:
            return None
        e["alerte_retard"] = int(now)
        self.state.set("sauvegarde_etat", e)
        jours = ret["jours"]
        if ret["pc_plein"]:
            texte = ("Aucune sauvegarde réussie depuis %d jours : le disque du PC est plein. Libère de la place sur le PC "
                     "(ou garde moins de sauvegardes) : Réglages > Sauvegarde." % jours)
        elif not self.pc_allume(r):
            texte = ("Aucune sauvegarde réussie depuis %d jours : allume ton PC pour que la sauvegarde parte (elle part "
                     "toute seule dans les minutes qui suivent)." % jours)
        else:
            texte = ("Aucune sauvegarde réussie depuis %d jours, alors que le PC répond : regarde Réglages > Sauvegarde."
                     % jours)
        self.hub.alerte("sauvegarde", "warn", texte)
        return texte

    # --- exécution ------------------------------------------------------------------------------------
    def lancer(self, manuel=True):
        r = self.reglages()
        with self.lock:
            if self.en_cours:
                raise ApiError(409, "Une sauvegarde est déjà en cours.", "sauvegarde_en_cours")
            if self.verif_en_cours:
                raise ApiError(409, "Une vérification est en cours : attends sa fin, ou annule-la.", "verification_en_cours")
            if not self.sys.which("smbclient"):
                raise ApiError(409, "smbclient n'est pas installé sur forge : lance « sudo apt install smbclient ».",
                               "smbclient")
            if manuel and not self.pc_allume(r):
                raise ApiError(409, "Le PC est éteint : allume-le (bouton Réveiller dans Réseau) puis recommence.",
                               "pc_eteint")
            self.en_cours, self.etape = True, "Préparation de l'archive"
        if self.reel:
            threading.Thread(target=self._executer, args=(r, manuel), name="ydz-sauvegarde-envoi", daemon=True).start()
        else:
            self._executer(r, manuel)
        return self.status()

    @staticmethod
    def _base_smb(r, auth):
        return ["smbclient", "//%s/%s" % (r["hote"], r["partage"]), "-A", auth, "-m", "SMB3"]

    def smb_chiffre(self):
        """A58-09 : smbclient sait-il chiffrer (--client-protection) ? Demandé UNE fois (`smbclient --help`), jamais
        déduit de la sortie d'une session (un nom de fichier du partage ne doit pas pouvoir faire tomber le
        chiffrement). Non : une alerte, une fois ; l'envoi part en SMB3 simple (l'archive, elle, reste chiffrée)."""
        if self._smb_chiffre is None:
            res = self.sys.run(["smbclient", "--help"], timeout=10)
            aide = (res.out or "") + (res.err or "")
            if not res.ok or not aide.strip():
                return True                    # A58-23 : échec passager : rien de retenu, et dans le doute on chiffre
            self._smb_chiffre = "--client-protection" in aide
            if not self._smb_chiffre and getattr(self, "hub", None):
                try:
                    self.hub.alerte("sauvegarde", "warn", "smbclient ne sait pas chiffrer la connexion SMB (trop ancien) : "
                                    "les sauvegardes partent quand même, l'archive elle-même reste chiffrée.")
                except Exception:
                    pass
        return self._smb_chiffre

    def _argv_smb(self, r, auth, commande):
        return self._base_smb(r, auth) + (["--client-protection=encrypt"] if self.smb_chiffre() else []) + ["-c", commande]

    def _smb(self, r, auth, commande, timeout=120):
        """1.0.15 (F-04) : SMB3 chiffré et signé (--client-protection=encrypt) si smbclient le sait (A58-09)."""
        return self.sys.run(self._argv_smb(r, auth, commande), timeout=timeout)

    def _mac_pc_ok(self, r):
        """1.0.15 : avant d'envoyer, vérifie que l'IP du PC répond bien avec la MAC attendue (anti-usurpation
        d'IP quand le PC est éteint). Refuse SEULEMENT sur un désaccord franc ; inconnue -> on laisse passer."""
        attendue = re.sub(r"[^0-9a-f]", "", (self.conf.get("wol_mac") or "").lower())
        if not attendue or not self.reel:
            return True
        arp = self.sys.read("/proc/net/arp", "") or ""
        for ligne in arp.splitlines()[1:]:
            ch = ligne.split()
            if len(ch) >= 4 and ch[0] == r["hote"]:
                vue = re.sub(r"[^0-9a-f]", "", ch[3].lower())
                return not vue or vue == "000000000000" or vue == attendue
        return True

    def _chiffrer(self, src, dest, phrase):
        """Chiffre `src` -> `dest` avec openssl (AES-256-CBC, PBKDF2 200000 itérations). Vrai si réussi.
        La phrase passe par l'environnement (jamais dans la ligne de commande)."""
        if not self.sys.which("openssl"):
            raise ErreurSauvegarde("openssl n'est pas installé : impossible de chiffrer la sauvegarde "
                                   "(sudo apt install openssl).")
        res = self.sys.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt",
                            "-in", src, "-out", dest, "-pass", "env:YDZ_PHRASE"],
                           timeout=CHIFFREMENT_S + os.path.getsize(src) // CHIFFREMENT_DEBIT, env={"YDZ_PHRASE": phrase})
        if not res.ok:
            raise ErreurSauvegarde("chiffrement impossible (openssl) : %s" % (res.err or res.out or "").strip()[:120])
        return True

    def _executer(self, r, manuel):
        t0 = self.sys.now()
        nom = nom_archive(self.hub.node.name, t0)
        envoi = nom + ".enc"                    # 1.0.15 : ce qui part sur le PC est chiffré
        archive = os.path.join(self.dossier_tmp, nom)
        chiffree = archive + ".enc"
        auth = os.path.join(self.dossier_tmp, "smb-auth")
        taille, err, sha, taille_envoi = None, None, None, None
        plein = False
        nb_photos, absentes = None, None         # 1.0.65 : photos du cadre dans cette archive, ou pourquoi pas
        try:
            if not self._mac_pc_ok(r):
                raise ErreurSauvegarde("L'adresse du PC répond avec une autre carte réseau que prévu : "
                                       "sauvegarde annulée (usurpation d'adresse ?).")
            photos, suivi = None, {"photos": 0, "rate": False}

            def suivre(lot):
                """Compte les photos vraiment mises ; une erreur entre deux photos arrête les photos, pas la sauvegarde."""
                try:
                    for f in lot:
                        suivi["photos"] += not f[0].endswith(".json")
                        yield f
                except Exception:
                    suivi["rate"] = True
            if r["inclure_photos"] is True:
                try:
                    nb_photos, poids = self.hub.photos.poids()
                    if not self._place_photos(poids):
                        absentes = "place"
                    else:
                        photos = suivre(self.hub.photos.pour_sauvegarde())
                except Exception:                # dossier des photos refusé : la configuration part quand même
                    absentes = "illisible"
                if absentes:
                    nb_photos = None
            resume = dict(self._resume(r, t0), photos_cadre=nb_photos or 0)
            extra = {"ydz-sauvegarde.json": json.dumps(resume, ensure_ascii=False, indent=1).encode("utf-8")}
            incl = r["inclure_donnees_apps"]
            self._dossier()                    # A58-10 : dossier de travail en 0700
            try:
                construire_archive(archive, self.sources, lambda p: exclu(p, incl), extra, photos)
                taille = os.path.getsize(archive)
                if photos is not None:
                    nb_photos = suivi["photos"]
                    if suivi["rate"]:
                        absentes = "illisible"
            except OSError as ex:
                raise ErreurSauvegarde("Archive impossible à créer : %s" % ex)
            self.etape = "Chiffrement"
            self._chiffrer(archive, chiffree, r["phrase"])
            try:
                os.remove(archive)             # le clair ne reste jamais sur le disque
            except OSError:
                pass
            try:                               # 1.0.58 : empreinte de ce qui part, pour la relecture
                sha, taille_envoi = empreinte(chiffree), os.path.getsize(chiffree)
            except OSError:
                sha, taille_envoi = None, None
            self.etape = "Envoi vers le PC"
            self.sys.write(auth, "username = %s\npassword = %s\n" % (r["utilisateur"], r["mot_de_passe"]), mode=0o600)
            if self.pc_plein():
                # A62-05 : disque du PC plein : le ménage passe AVANT l'envoi (la dernière vérifiée n'est jamais touchée)
                self.etape = "Ménage sur le PC"
                try:
                    self._elaguer(r, auth, exiger_protegee=True)
                except Exception:
                    pass
                self.etape = "Envoi vers le PC"
            res = self._smb(r, auth, 'put "%s" "%s"' % (chiffree, envoi), timeout=3600)
            sortie = res.out + "\n" + res.err
            if not res.ok or "NT_STATUS_" in sortie:
                if disque_plein(sortie):
                    plein = True
                    # 1.0.62 : le morceau de CETTE archive (nom horodaté de cet envoi, jamais une autre) est retiré du PC
                    # pour ne pas laisser un fichier tronqué prendre la place ; les anciennes sauvegardes ne bougent pas
                    protegee = (self.state.get("sauvegarde_etat") or {}).get("derniere_verifiee") or {}
                    if envoi != (protegee.get("fichier") if isinstance(protegee, dict) else None):   # A62-11
                        try:
                            self._smb(r, auth, 'del "%s"' % envoi, timeout=120)
                        except Exception:
                            pass
                raise ErreurSauvegarde(erreur_smb(sortie))
            self.etape = "Ménage sur le PC"
            try:
                self._elaguer(r, auth)
            except Exception:
                pass                   # le ménage raté n'annule pas une sauvegarde réussie
        except ErreurSauvegarde as ex:
            err = str(ex)
        except Exception as ex:        # jamais de trace dans le démon : un message clair
            err = "Erreur inattendue : %r" % ex
        finally:
            self.sys.remove(auth)              # le mot de passe ne reste jamais sur le disque
            for f in (archive, chiffree):
                try:
                    if os.path.exists(f):
                        os.remove(f)
                except OSError:
                    pass
            self.en_cours, self.etape = False, None
        deja_absentes = (self.derniere() or {}).get("photos_absentes")
        self._enregistrer(err is None, taille=taille, erreur=err, fichier=envoi, t=int(t0), sha256=sha,
                          taille_envoi=taille_envoi, plein=plein, photos=nb_photos, absentes=absentes)
        if err is None and absentes and absentes != deja_absentes:      # une alerte au changement, pas à chaque sauvegarde
            self.hub.alerte("sauvegarde", "warn", "Sauvegarde faite sans %sles photos du cadre : %s." % (
                "toutes " if nb_photos else "", "pas assez de place libre sur la tour pour préparer l'archive" if absentes == "place"
                else "le dossier des photos n'a pas pu être lu"))
        if plein:
            if not self._deja_plein:
                self.hub.alerte("sauvegarde", "warn", "Sauvegarde impossible : le disque du PC est plein. Les sauvegardes "
                                "automatiques sont en pause (aucun nouvel essai en boucle) ; les anciennes sont gardées. "
                                "Libère de la place sur le PC, ou garde moins de sauvegardes : Réglages > Sauvegarde.")
        elif err:
            self.hub.alerte("sauvegarde", "warn", "Sauvegarde ratée : %s" % err)
        elif manuel:
            self.hub.alerte("sauvegarde", "ok", "Sauvegarde envoyée sur le PC (%s)" % octets_fr(taille or 0))
        elif getattr(self.hub, "activite", None):        # 1.0.12 : la sauvegarde automatique va au journal
            self.hub.activite.auto("Sauvegarde automatique envoyée sur le PC (%s)" % octets_fr(taille or 0),
                                   categorie="sauvegarde")
        if err is None and sha:
            try:                               # 1.0.58 : relecture tout de suite, si le PC est toujours là
                self.verifier(manuel=False)
            except ApiError:
                pass

    def _elaguer(self, r, auth, exiger_protegee=False):
        # 1.0.13 : les archives faites sous l'ancien nom du Pi (ydz-forge-…) comptent aussi
        noms = []
        anciens = list(getattr(getattr(self.hub, "noms", None), "anciens", []) or [])
        for h in [self.hub.node.name] + anciens:
            prefixe = "ydz-%s" % h
            res = self._smb(r, auth, "ls %s-*.tar.gz*" % prefixe)   # .tar.gz et .tar.gz.enc
            noms += lire_ls(res.out, prefixe)
        noms.sort(key=cle_horo)  # du plus ancien au plus récent (anciens noms sans secondes compris)
        trop = noms[:-r["garder"]] if len(noms) > r["garder"] else []
        # 1.0.62 : la dernière sauvegarde VÉRIFIÉE n'est jamais effacée tant qu'une plus récente n'a pas été vérifiée à
        # son tour (une archive envoyée mais abîmée ne doit pas pousser dehors la dernière bonne)
        protegee = (self.state.get("sauvegarde_etat") or {}).get("derniere_verifiee")
        protegee = protegee.get("fichier") if isinstance(protegee, dict) else None
        if exiger_protegee and (not protegee or protegee not in noms):
            return []                     # B62-04 : sans dernière vérifiée connue ET présente sur le PC, rien n'est effacé
        trop = [n for n in trop if n != protegee]
        if trop:
            self._smb(r, auth, "; ".join('del "%s"' % n for n in trop))
        return trop

    def _resume(self, r, t):
        apps = self.state.get("apps") or {}
        return {"ydz": config.version(), "noeud": self.hub.node.name, "date": int(t),
                "contenu": list(self.sources), "donnees_apps": r["inclure_donnees_apps"],
                "apps": {k: {"reglages": v.get("reglages"), "donnees": v.get("donnees"), "installe_le": v.get("installe_le")}
                         for k, v in apps.items()},
                "chiffrement": "openssl aes-256-cbc pbkdf2 200000", "jeton_local": "régénéré au redémarrage",
                "cle_pc": "à recréer dans Réseau > Éteindre le PC", "archive": nom_archive(self.hub.node.name, t) + ".enc",
                "restaurer": "1) openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in %s.enc -out ydz.tar.gz "
                             "-pass pass:<phrase>  2) sudo systemctl stop ydzd  3) sudo tar -xzf ydz.tar.gz -C /"
                             % nom_archive(self.hub.node.name, t)}

    def _enregistrer(self, ok, taille=None, erreur=None, fichier=None, t=None, sha256=None, taille_envoi=None,
                     plein=False, photos=None, absentes=None):
        e = dict(self.state.get("sauvegarde_etat") or {})
        self._deja_plein = bool(self.pc_plein(e))
        if plein:                                       # 1.0.62 : mode dégradé « disque du PC plein »
            ancien = self.pc_plein(e) or {}
            besoin = max(MARGE_PLEIN_MIN, int((taille_envoi or taille or 0) * MARGE_PLEIN))
            e["pc_plein"] = {"depuis": ancien.get("depuis") or int(t or self.sys.now()), "besoin": besoin,
                             "sonde_le": int(self.sys.now()), "libre": None,
                             # A62-05 : le compte des sondes illisibles et le dernier vrai essai sont gardés
                             "illisibles": int(ancien.get("illisibles") or 0),
                             "essai_reel_le": int(ancien.get("essai_reel_le") or 0)}
        elif ok:
            e.pop("pc_plein", None)                     # une sauvegarde est passée : fin du mode dégradé
        e["derniere"] = {"t": int(t or self.sys.now()), "ok": ok, "taille": taille, "erreur": erreur, "fichier": fichier}
        if photos is not None:
            e["derniere"]["photos"] = photos
        if absentes:
            e["derniere"]["photos_absentes"] = absentes
        if ok and sha256:
            e["derniere"].update(sha256=sha256, taille_envoi=taille_envoi)
            if not e.get("non_verifiee_depuis"):          # A58-06 : depuis quand aucune vérification n'a abouti
                e["non_verifiee_depuis"] = e["derniere"]["t"]
            self._impossibles, self._verif_apres = 0, 0
        if ok:
            e["dernier_ok"] = e["derniere"]["t"]
        self.state.set("sauvegarde_etat", e)
        self._compter("sauvegardes_ok" if ok else "sauvegardes_ratees")

    def _compter(self, cle):
        """1.0.60 : rapport du mois (sauvegardes réussies, ratées, vérifiées)."""
        r = getattr(self.hub, "rapport", None)
        if r is not None:
            try:
                r.compter(cle)
            except Exception:
                pass

    # --- 1.0.58 : vérification ---------------------------------------------------------------------------
    @staticmethod
    def _verifiable(d):
        """Une sauvegarde réussie dont on connaît l'empreinte ET la taille envoyée (A58-01 : sans taille, pas de
        relecture : rien ne bornerait la copie)."""
        t = d.get("taille_envoi") if isinstance(d, dict) else None
        return (isinstance(d, dict) and bool(d.get("ok")) and bool(RE_SHA.match(str(d.get("sha256") or "")))
                and isinstance(t, int) and not isinstance(t, bool) and t > 0)

    def verifier(self, manuel=True):
        """Relit la dernière sauvegarde sur le PC, compare son empreinte, la déchiffre et la liste en flux. En tâche
        de fond (fil à part sur le vrai système). Jamais deux à la fois, jamais pendant une sauvegarde."""
        r = self.reglages()
        with self.lock:
            if self.verif_en_cours:
                raise ApiError(409, "Une vérification est déjà en cours.", "verification_en_cours")
            if self.en_cours:
                raise ApiError(409, "Une sauvegarde est en cours : elle sera vérifiée juste après.", "sauvegarde_en_cours")
            d = self.derniere()
            if not isinstance(d, dict) or not d.get("ok") or not RE_FICHIER.match(str(d.get("fichier") or "")):
                raise ApiError(409, "Aucune sauvegarde réussie à vérifier pour l'instant.", "rien_a_verifier")
            if not self._verifiable(d):
                raise ApiError(409, "Cette sauvegarde date d'avant la vérification (empreinte et taille inconnues) : "
                                    "la prochaine sera vérifiée toute seule.", "ancienne")
            for outil in ("smbclient", "openssl", "prlimit"):
                if not self.sys.which(outil):
                    raise ApiError(409, "%s n'est pas installé sur forge : vérification impossible." % outil, outil)
            if not self.pc_allume(r):
                if manuel:
                    raise ApiError(409, "Le PC est éteint : allume-le (bouton Réveiller dans Réseau) puis recommence.",
                                   "pc_eteint")
                self._noter_impossible(d["t"], RAISONS["pc_eteint"])
                return self.status()
            self.verif_en_cours, self.verif_etape = True, "Relecture sur le PC"
            self._annuler.clear()
        if self.reel:
            threading.Thread(target=self._verifier, args=(r, dict(d), manuel), name="ydz-sauvegarde-verif",
                             daemon=True).start()
        else:
            self._verifier(r, dict(d), manuel)
        return self.status()

    def annuler_verification(self):
        if not self.verif_en_cours:
            raise ApiError(409, "Aucune vérification en cours.", "rien_a_annuler")
        self._annuler.set()
        return self.status()

    def _verifier_en_attente(self, r):
        """Planification (chaque minute) : une sauvegarde réussie restée sans vérification (PC rendormi, démon
        redémarré) est vérifiée quand le PC répond depuis 2 minutes ; après « impossible », pas avant 3 h, puis 12 h.
        Jamais après « annulée » (A58-02) : elle attend la prochaine sauvegarde ou « Vérifier maintenant »."""
        self._surveiller_verif()
        d = self.derniere()
        if self.verif_en_cours or not isinstance(d, dict) or not d.get("ok") or d.get("verifiee") in ("oui", "non", "annulee"):
            return
        if not self._verifiable(d) or self.sys.now() < self._verif_apres:
            return
        if r["mode"] == "pc_allume":
            if self._pc_depuis is None or self.sys.now() - self._pc_depuis < PC_STABLE_S:
                return
        elif not self.pc_allume(r):
            return
        try:
            self.verifier(manuel=False)
        except ApiError:
            self._espacer()

    def _espacer(self):
        self._impossibles += 1
        self._verif_apres = self.sys.now() + REESSAIS_VERIF_S[min(self._impossibles, len(REESSAIS_VERIF_S)) - 1]

    def _surveiller_verif(self):
        """A58-06 : une alerte « warn » quand des sauvegardes ont eu lieu mais qu'aucune vérification n'a abouti depuis
        3 jours (PC qui refuse la relecture, annulations…), puis au plus une par semaine. Une écriture par alerte."""
        e = self.state.get("sauvegarde_etat") or {}
        depuis = e.get("non_verifiee_depuis")
        d = e.get("derniere") if isinstance(e.get("derniere"), dict) else {}
        if not isinstance(depuis, int) or isinstance(depuis, bool):
            # état d'avant ce compteur : la dernière sauvegarde réussie, vérifiable, jamais vérifiée jusqu'au bout
            if not (self._verifiable(d) and d.get("verifiee") not in ("oui", "non") and isinstance(d.get("t"), int)):
                return
            depuis = d["t"]
        now = self.sys.now()
        if now - depuis < ALERTE_VERIF_S or now - (e.get("alerte_verif") or 0) < ALERTE_VERIF_RAPPEL_S:
            return
        e = dict(e, alerte_verif=int(now))
        self.state.set("sauvegarde_etat", e)
        self.hub.alerte("sauvegarde", "warn", "Aucune sauvegarde n'a pu être vérifiée depuis %d jours : regarde "
                        "Réglages > Sauvegarde (le PC refuse-t-il la relecture ?)." % int((now - depuis) // 86400))

    def _verifier(self, r, d, manuel):
        local = os.path.join(self.dossier_tmp, FICHIER_VERIF)
        auth = os.path.join(self.dossier_tmp, "smb-auth-verif")
        etat, raison = None, None
        t0, m0 = self.sys.now(), time.monotonic()
        self._verif_info = {"relu": [], "fichiers": None}      # 1.0.62 : rempli étape par étape
        try:
            etat, raison = self._verifier_etapes(r, d, local, auth)
        except Annulee:
            etat = "annulee"
        except _Trop:
            etat, raison = "non", RAISONS["trop"]
        except Exception:                                    # jamais de trace (ni chemin, ni nom venu de l'archive)
            etat, raison = "non", RAISONS["inattendue"]
        finally:
            self.sys.remove(auth)                            # le mot de passe ne reste jamais sur le disque
            try:
                if os.path.exists(local):
                    os.remove(local)
            except OSError:
                pass
            self.verif_en_cours, self.verif_etape = False, None
        # 1.0.62 : compte rendu lisible de ce contrôle (gardé avec les 9 précédents)
        cr = {"t": int(t0), "duree_s": max(0, int(round(time.monotonic() - m0))), "taille": d.get("taille_envoi"),
              "fichiers": self._verif_info.get("fichiers"), "relu": list(self._verif_info.get("relu") or []),
              "resultat": etat if etat in ETATS_VERIF else "non", "raison": raison if raison in RAISONS.values() else None,
              "sauvegarde_t": d.get("t"), "manuel": bool(manuel)}
        act = getattr(self.hub, "activite", None)
        if etat == "annulee":
            self._noter_verif(d["t"], "annulee", None, controle=cr)       # A58-02 : pas de relance automatique
            if act:
                act.auto("Vérification de la sauvegarde annulée", categorie="sauvegarde")
            return
        if etat == "impossible":
            self._noter_impossible(d["t"], raison, controle=cr)
            return
        self._noter_verif(d["t"], etat, raison, controle=cr)
        if etat == "non":
            self.hub.alerte("sauvegarde", "warn", "Vérification de la sauvegarde ratée : %s" % raison)
        elif etat == "oui" and manuel:
            self.hub.alerte("sauvegarde", "ok", "Sauvegarde vérifiée : relue sur le PC, identique, déchiffrée")
        elif etat == "oui" and act:
            act.auto("Sauvegarde vérifiée : relue sur le PC, identique, déchiffrée", categorie="sauvegarde")

    def _verifier_etapes(self, r, d, local, auth):
        """(état, raison) : ("oui", None) si tout va bien. Commandes fixes ; le seul nom de fichier passé à
        smbclient est celui de la sauvegarde, revérifié par RE_FICHIER."""
        if not self._mac_pc_ok(r):
            return "non", RAISONS["usurpation"]
        taille = d["taille_envoi"]
        try:
            self._dossier()
            st = os.statvfs(self.dossier_tmp)
            if st.f_bavail * st.f_frsize < taille + MARGE_RELECTURE + MARGE_DISQUE:
                return "impossible", RAISONS["place"]
        except OSError:
            pass
        # 1. relecture sur le PC (fichier temporaire), annulable, bornée en taille par le noyau (A58-01)
        self.sys.write(auth, "username = %s\npassword = %s\n" % (r["utilisateur"], r["mot_de_passe"]), mode=0o600)
        commande = 'get "%s" "%s"' % (d["fichier"], local)
        sortie, rc, trop = self._relire(r, auth, commande, local, taille + MARGE_RELECTURE,
                                        time.monotonic() + DUREE_RELECTURE_MAX)
        if trop:
            return "non", RAISONS["taille"]
        if rc != 0 or "NT_STATUS_" in sortie or not os.path.exists(local):
            if any(x in sortie for x in ("NT_STATUS_HOST_UNREACHABLE", "NT_STATUS_NETWORK_UNREACHABLE",
                                         "NT_STATUS_IO_TIMEOUT", "NT_STATUS_CONNECTION_REFUSED", "NT_STATUS_UNSUCCESSFUL")) \
                    or not self.pc_allume(r):
                return "impossible", RAISONS["pc_injoignable"]
            if "NT_STATUS_OBJECT_NAME_NOT_FOUND" in sortie or "NT_STATUS_NO_SUCH_FILE" in sortie:
                return "non", RAISONS["introuvable"]
            return "non", RAISONS["relecture"]
        relu = self._verif_info.setdefault("relu", [])
        relu.append(ETAPES_CONTROLE[0])
        # 2. taille, puis empreinte
        self.verif_etape = "Comparaison de l'empreinte"
        if os.path.getsize(local) != taille:
            return "non", RAISONS["taille"]
        relu.append(ETAPES_CONTROLE[1])
        fin = time.monotonic() + DUREE_VERIF_MAX
        if empreinte(local, self._annuler, fin) != d["sha256"]:
            return "non", RAISONS["empreinte"]
        relu.append(ETAPES_CONTROLE[2])
        # 3. déchiffrement et liste en flux (rien n'est extrait, aucun nom d'entrée n'est gardé)
        self.verif_etape = "Déchiffrement et lecture de l'archive"
        p = self.sys.processus(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000",
                                "-in", local, "-pass", "env:YDZ_PHRASE"], env={"YDZ_PHRASE": r["phrase"]})
        self._garder(p, fin)
        lect = Lecteur(p.stdout, taille + 64, min(CLAIR_MAX, CLAIR_FACTEUR * taille + CLAIR_PLANCHER), fin, self._annuler)
        try:
            lu, resume = lister_tar(lect)
        except (Annulee, _Trop):
            self._tuer(p)
            raise
        except (Illisible, EOFError, OSError, zlib.error, ValueError):
            self._tuer(p)
            return "non", RAISONS["illisible"]
        finally:
            try:
                p.stdout.close()
            except Exception:
                pass
        try:
            rc = p.wait(timeout=60)
        except Exception:
            self._tuer(p)
            rc = -1
        if self._annuler.is_set():
            raise Annulee()
        if rc != 0:
            return "non", RAISONS["dechiffrement"]
        relu.append(ETAPES_CONTROLE[3])
        self._verif_info["fichiers"] = lu
        if not lu or not resume:
            return "non", RAISONS["incomplete"]
        relu.append(ETAPES_CONTROLE[4])
        return "oui", None

    def _relire(self, r, auth, commande, local, maxi, fin):
        """smbclient sans attendre (annulable, durée bornée), sous `prlimit --fsize` : le noyau refuse toute écriture
        au-delà de `maxi` octets (A58-01). Retourne (fin de la sortie, code de retour, trop gros ?)."""
        # A58-22 : --core=0 : pas de fichier core (mémoire de smbclient, identifiants compris) après SIGXFSZ
        p = self.sys.processus(["prlimit", "--fsize=%d" % maxi, "--core=0", "--"] + self._argv_smb(r, auth, commande),
                               erreurs=True)
        self._garder(p, fin, local, maxi)
        garde = b""
        try:
            while True:
                bloc = p.stdout.read(4096)
                if not bloc:
                    break
                garde = (garde + bloc)[-8192:]          # messages de smbclient : la fin suffit
        except (OSError, ValueError):
            pass
        try:
            rc = p.wait(timeout=30)
        except Exception:
            self._tuer(p)
            rc = -1
        if self._annuler.is_set():
            raise Annulee()
        if time.monotonic() > fin:
            raise _Trop()
        try:
            trop = os.path.getsize(local) >= maxi
        except OSError:
            trop = False
        if trop:
            try:
                os.remove(local)
            except OSError:
                pass
        return garde.decode("utf-8", "replace"), rc, trop

    def _garder(self, p, fin, fichier=None, maxi=None):
        """Arrête le processus `p` sur « annuler », après `fin` (monotonic), ou (relecture) dès que `fichier` atteint
        `maxi` octets — en plus de la limite du noyau —, même s'il ne produit plus rien."""
        def boucle():
            while p.poll() is None:
                trop = False
                if fichier:
                    try:
                        trop = os.path.getsize(fichier) >= maxi
                    except OSError:
                        pass
                if trop or self._annuler.wait(0.05 if fichier else 0.5) or time.monotonic() > fin:
                    self._tuer(p)
                    return
        threading.Thread(target=boucle, name="ydz-sauvegarde-garde", daemon=True).start()

    @staticmethod
    def _tuer(p):
        try:
            if p.poll() is None:
                p.kill()
        except Exception:
            pass

    def _noter_impossible(self, t, raison, controle=None):
        self._espacer()
        self._noter_verif(t, "impossible", raison, controle=controle)

    def _noter_verif(self, t, etat, raison, controle=None):
        """Résultat gardé AVEC la sauvegarde (une écriture, et aucune si rien ne change : A58-06). Rien si une autre
        sauvegarde a pris sa place."""
        e = dict(self.state.get("sauvegarde_etat") or {})
        if controle is not None:                      # 1.0.62 : le compte rendu, même si une autre sauvegarde a suivi
            avant = [c for c in e.get("controles") or [] if isinstance(c, dict)]
            # « impossible » ou « annulée » répétés pour la même sauvegarde et la même raison : un seul compte rendu (la
            # carte SD n'est pas réécrite à chaque essai espacé, A58-06)
            if avant and controle["resultat"] in ("impossible", "annulee") and all(
                    avant[-1].get(k) == controle[k] for k in ("resultat", "raison", "sauvegarde_t")):
                controle = None
            else:
                e["controles"] = (avant + [controle])[-CONTROLES_GARDES:]
        d = dict(e.get("derniere") or {})
        if d.get("t") != t:
            if controle is not None:
                self.state.set("sauvegarde_etat", e)
            return
        raison = raison if raison in RAISONS.values() else None
        if d.get("verifiee") == etat and d.get("verif_raison") == raison and etat in ("impossible", "annulee"):
            if controle is not None:
                self.state.set("sauvegarde_etat", e)
            return
        if etat == "oui" and d.get("verifiee") != "oui":
            self._compter("sauvegardes_verifiees")
        d.update(verifiee=etat, verifiee_le=int(self.sys.now()), verif_raison=raison)
        e["derniere"] = d
        if etat == "oui" and RE_FICHIER.match(str(d.get("fichier") or "")):
            e["derniere_verifiee"] = {"fichier": d["fichier"], "t": d.get("t")}   # 1.0.62 : protégée au ménage
        if etat in ("oui", "non"):                    # une vérification a abouti : le compte des 3 jours repart
            e.pop("non_verifiee_depuis", None)
            self._impossibles, self._verif_apres = 0, 0
        self.state.set("sauvegarde_etat", e)

"""Archives des mondes Minecraft (1.0.70) : estimer, archiver, faire tourner. Appelé par jeux.py, jamais par une route.

Les fichiers du monde appartiennent au conteneur, qui peut y mettre ce qu'il veut pendant qu'on lit. Donc :
  - tout s'ouvre à partir du descripteur du dossier de données (openat), composant par composant, avec O_NOFOLLOW : un lien
    symbolique n'est JAMAIS suivi, même s'il remplace un vrai dossier entre deux lectures ; il n'est pas archivé non plus ;
  - seuls les fichiers ordinaires sont lus (O_NONBLOCK : un tube ne bloque pas) ; profondeur, nombre de fichiers, octets et durée
    sont bornés ; un fichier qui change de taille pendant la lecture est complété ou coupé à la taille annoncée ;
  - le nom du monde vient de server.properties : gardé seulement s'il a la forme d'un nom de dossier simple.

Rangement : /var/lib/ydz/mondes/<app>/ (0700, archives 0600), hors de portée des conteneurs (montages.py) et hors de la sauvegarde vers
le PC (sauvegarde.EXCLUS : le monde y est déjà si « données des apps » est coché). Les noms sont faits ici : une date et une raison
d'une liste fermée. L'archive s'écrit à côté (« .partiel ») puis est renommée : une archive visible est toujours complète.
"""
import gzip
import os
import re
import stat
import tarfile
import time

from .core import ApiError

DOSSIER = "/var/lib/ydz/mondes"
RAISONS = {"auto": "programmée", "main": "à la demande", "maj": "avant une mise à jour", "version": "avant un changement de version",
           "demar": "avant un démarrage automatique"}
RE_ARCHIVE = re.compile(r"monde-(\d{8}-\d{6})-(auto|main|maj|version|demar)\.tar\.gz")
RE_PARTIEL = re.compile(r"monde-\d{8}-\d{6}-(?:auto|main|maj|version|demar)\.tar\.gz\.partiel")
RE_MONDE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9 _.-]{0,63}")
SUITES = ("", "_nether", "_the_end")       # Paper range le Nether et l'End dans deux dossiers voisins
FICHIERS_MAX = 200_000                     # tout compte : fichiers, dossiers, liens
PROFONDEUR_MAX = 24
OCTETS_MAX = 20 * 10 ** 9                  # au-delà, l'archive n'est pas faite (dit clairement)
DUREE_MAX_S = 30 * 60
ESTIMATION_MAX_S = 60
TROP_GROS = "Le monde est trop gros pour une archive ici (20 Go ou 200 000 fichiers et dossiers au plus)."
BLOC = 1024 * 1024
CONTROLE_PLACE = 128 * 1024 * 1024         # place revérifiée tous les 128 Mo écrits
O_DOSSIER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
O_FICHIER = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


def nom_monde(proprietes):
    """« level-name » de server.properties, ou « world » s'il est absent ou d'une forme inattendue."""
    m = re.search(r"^level-name=(.*)$", proprietes or "", re.M)
    v = m.group(1).strip() if m else ""
    return v if RE_MONDE.fullmatch(v) and not v.endswith((".", " ")) else "world"


class Parcours:
    """Un parcours borné des dossiers d'un monde. `fichier(chemin relatif, descripteur, stat)` est appelé pour chaque fichier."""

    def __init__(self, data, noms, duree_max, mono=time.monotonic):
        self.data, self.noms, self.mono = data, noms, mono
        self.fin = mono() + duree_max
        self.n = self.octets = self.ignores = self.recent = self.entrees = 0
        self.niveau = False                   # level.dat vu dans le dossier principal

    def verifier_temps(self):
        if self.mono() > self.fin:
            raise ApiError(504, "Lire le monde prend trop de temps : l'archive a été abandonnée.", "monde_lent")

    def parcourir(self, fichier=None, dossier=None):
        try:
            racine = os.open(self.data, O_DOSSIER)
        except OSError:
            raise ApiError(409, "Aucun monde trouvé : le serveur n'a pas encore créé le sien.", "monde_absent") from None
        try:
            for nom in self.noms:
                try:
                    fd = os.open(nom, O_DOSSIER, dir_fd=racine)
                except OSError:               # absent, ou lien symbolique : jamais suivi
                    continue
                self._dossier(fd, nom, 0, fichier, dossier)
        finally:
            os.close(racine)
        if not self.niveau:
            raise ApiError(409, "Aucun monde trouvé : le serveur n'a pas encore créé le sien.", "monde_absent")
        return self

    def _dossier(self, fd, chemin, prof, fichier, dossier):
        """Prend possession de `fd` et le ferme."""
        try:
            if prof > PROFONDEUR_MAX:
                raise ApiError(409, "Le dossier du monde a trop de sous-dossiers imbriqués : pas d'archive.", "monde_bizarre")
            if dossier:
                dossier(chemin, os.fstat(fd))
            with os.scandir(fd) as l:         # lu au fil de l'eau : un dossier géant n'est jamais tenu en mémoire
                self._entrees(l, fd, chemin, prof, fichier, dossier)
        finally:
            os.close(fd)

    def _entrees(self, l, fd, chemin, prof, fichier, dossier):
        for e in l:
            nom, est_dossier, est_fichier = e.name, e.is_dir(follow_symlinks=False), e.is_file(follow_symlinks=False)
            self.verifier_temps()
            self.entrees += 1
            if self.entrees > FICHIERS_MAX:
                raise ApiError(409, TROP_GROS, "monde_gros")
            if nom == "session.lock":     # verrou du serveur en marche, sans intérêt dans une archive
                continue
            if not (est_dossier or est_fichier):
                self.ignores += 1         # lien symbolique, tube, prise…
                continue
            try:
                f = os.open(nom, O_DOSSIER if est_dossier else O_FICHIER, dir_fd=fd)
            except OSError:               # disparu, ou devenu un lien entre-temps
                self.ignores += 1
                continue
            if est_dossier:
                self._dossier(f, "%s/%s" % (chemin, nom), prof + 1, fichier, dossier)
                continue
            try:
                st = os.fstat(f)
                if not stat.S_ISREG(st.st_mode):
                    self.ignores += 1
                    continue
                self.n += 1
                self.octets += st.st_size
                self.recent = max(self.recent, int(st.st_mtime))
                if self.octets > OCTETS_MAX:
                    raise ApiError(409, TROP_GROS, "monde_gros")
                if prof == 0 and nom == "level.dat" and chemin == self.noms[0]:
                    self.niveau = True
                if fichier:
                    fichier("%s/%s" % (chemin, nom), f, st)
            finally:
                os.close(f)


def noms_dossiers(monde):
    return [monde + s for s in SUITES]


def estimer(data, monde):
    """Parcours sans rien lire des fichiers : nombre, octets, date du plus récent."""
    return Parcours(data, noms_dossiers(monde), ESTIMATION_MAX_S).parcourir()


class _Exact:
    """Lit exactement `taille` octets d'un descripteur : un fichier raccourci est complété par des zéros, un fichier allongé est
    coupé (l'en-tête tar a déjà annoncé sa taille)."""

    def __init__(self, fd, taille, controle):
        self.fd, self.reste, self.controle = fd, taille, controle

    def read(self, n=-1):
        n = min(self.reste, BLOC if n is None or n < 0 else n)
        if n <= 0:
            return b""
        self.controle(n)
        b = os.read(self.fd, n) or b"\0" * n
        self.reste -= len(b)
        return b


class _Plein:
    """tarfile veut des lectures complètes : regroupe celles de _Exact."""

    def __init__(self, source):
        self.source = source

    def read(self, n):
        out = []
        while n > 0:
            b = self.source.read(n)
            if not b:
                break
            out.append(b)
            n -= len(b)
        return b"".join(out)


def archiver(data, monde, dest, raison, horo, place, duree_max=DUREE_MAX_S):
    """Écrit l'archive et rend (nom, octets de l'archive, parcours). `place()` : vrai tant que le disque a de la marge. Rien ne
    reste si quoi que ce soit échoue."""
    if raison not in RAISONS:
        raise ValueError(raison)
    os.makedirs(DOSSIER, mode=0o700, exist_ok=True)      # makedirs ne donne ce mode qu'au dernier dossier créé
    os.makedirs(dest, mode=0o700, exist_ok=True)
    nom = "monde-%s-%s.tar.gz" % (horo, raison)
    final, partiel = "%s/%s" % (dest, nom), "%s/%s.partiel" % (dest, nom)
    if os.path.lexists(final):
        raise ApiError(409, "Une archive vient d'être faite : réessaie dans un instant.", "trop_vite")
    p = Parcours(data, noms_dossiers(monde), duree_max)
    lus = [0]

    def controle(n):
        p.verifier_temps()
        avant, lus[0] = lus[0] // CONTROLE_PLACE, lus[0] + n
        if lus[0] // CONTROLE_PLACE != avant and not place():
            raise ApiError(507, "Le disque se remplit : l'archive a été abandonnée, rien n'a été gardé.", "place")
    fd = os.open(partiel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, "wb") as brut:
            # niveau 1 : les régions sont déjà compressées par le jeu, un niveau plus haut coûterait du processeur pour rien
            with gzip.GzipFile(filename="", fileobj=brut, mode="wb", compresslevel=1) as gz, \
                    tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
                def info(chemin, st, genre):
                    ti = tarfile.TarInfo(chemin)
                    ti.type, ti.mode, ti.mtime = genre, stat.S_IMODE(st.st_mode) & 0o777, int(st.st_mtime)
                    ti.uid, ti.gid = st.st_uid, st.st_gid
                    return ti

                def fichier(chemin, f, st):
                    ti = info(chemin, st, tarfile.REGTYPE)
                    ti.size = st.st_size
                    tar.addfile(ti, _Plein(_Exact(f, st.st_size, controle)))
                    tar.members.clear()       # tarfile garderait une fiche par fichier en mémoire

                def dossier(chemin, st):
                    tar.addfile(info(chemin, st, tarfile.DIRTYPE))
                    tar.members.clear()
                p.parcourir(fichier, dossier)
            brut.flush()
            os.fsync(brut.fileno())
            taille = brut.tell()
        os.rename(partiel, final)
        dfd = os.open(dest, O_DOSSIER)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except BaseException as ex:
        try:
            os.unlink(partiel)
        except OSError:
            pass
        if isinstance(ex, OSError):
            raise ApiError(507 if ex.errno == 28 else 500, "L'archive n'a pas pu être écrite (%s)."
                           % ("disque plein" if ex.errno == 28 else "erreur du disque"), "place" if ex.errno == 28 else "monde_disque") from None
        raise
    return nom, taille, p


def lister(dest):
    """Les archives, de la plus récente à la plus ancienne. Un nom inattendu n'est pas à nous : ignoré, jamais effacé."""
    out = []
    try:
        noms = os.listdir(dest)
    except OSError:
        return []
    for n in noms:
        m = RE_ARCHIVE.fullmatch(n)
        if not m:
            continue
        try:
            st = os.lstat("%s/%s" % (dest, n))
            t = int(time.mktime(time.strptime(m.group(1), "%Y%m%d-%H%M%S")))
        except (OSError, ValueError, OverflowError):
            continue
        if stat.S_ISREG(st.st_mode):
            out.append({"nom": n, "t": t, "octets": st.st_size, "raison": m.group(2)})
    return sorted(out, key=lambda x: x["nom"], reverse=True)


def tourner(dest, garder, neuve):
    """Garde les `garder` archives les plus récentes. Celle qui vient d'être faite n'est jamais effacée, même si l'horloge a reculé.
    Les archives « avant un démarrage automatique » tournent à part : une série de réveils n'efface pas les archives choisies par Justin."""
    effacees = []

    def demar(n):
        return n.endswith("-demar.tar.gz")
    autres = [a["nom"] for a in lister(dest) if a["nom"] != neuve and demar(a["nom"]) == demar(neuve)]
    for nom in autres[max(0, garder - 1):]:
        try:
            os.unlink("%s/%s" % (dest, nom))
            effacees.append(nom)
        except OSError:
            pass
    return effacees


def nettoyer(dest):
    """Retire ce qu'une coupure de courant a laissé en plan. À n'appeler que si aucune archive n'est en cours."""
    try:
        for n in os.listdir(dest):
            if RE_PARTIEL.fullmatch(n):
                os.unlink("%s/%s" % (dest, n))
    except OSError:
        pass

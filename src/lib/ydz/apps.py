"""Applications : catalogue déclaratif (apps/<id>/app.json + compose.yml) et
cycle de vie sur un nœud, via Docker Compose.

Le nœud n'exécute QUE les fichiers compose de son propre catalogue (installé
avec YDZ OS) : le hub ne lui envoie que l'identifiant de l'app et les réglages,
validés ici un par un. Aucun YAML ne voyage sur le réseau.
"""
import json
import re
import secrets

from . import permissions
from .core import ApiError

RE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")
RE_KEY = re.compile(r"^[A-Z][A-Z0-9_]{0,40}$")
TYPES = ("texte", "nombre", "choix", "booleen", "secret")
APPS_DIR = "/var/lib/ydz/apps"
DATA_DIR = "/var/lib/ydz/donnees"
ETAT_DEMON = "/var/lib/ydz"            # 1.0.60 (A60-01) : jamais monté dans un conteneur
MASK = "••••••"
# 1.0.47 : télécharger une grosse image (Ollama, Immich…) sur une connexion lente (partage 4G) dépassait les 30 minutes
# accordées : l'installation échouait en route. Deux heures ; Docker garde les couches déjà reçues d'un essai à l'autre.
PULL_TIMEOUT = 7200
CONTROLE_FOND_S = 900                  # 1.0.62 : dossiers montés revérifiés toutes les 15 min (et au démarrage du démon)
VUS_MAX = 8                            # B62-03 : chemins réels déjà signalés gardés par montage
DELAI_TACHE_S = 45                     # B62-02 : dans une tâche (installation, mise à jour), on attend un disque qui
                                       # se réveille : 45 s, puis une seconde chance de 45 s avant d'abandonner
DELAI_CONTROLE_S = 1.5                 # A62-08 : contrôle avant « Démarrer / Redémarrer » : réponse claire au-delà
PLACE_IMAGE_MIN = 300 * 10**6         # 1.0.62 (A62-02) : place pour la nouvelle image d'une app : au moins 300 Mo…
PLACE_IMAGE_MARGE = 1.5                # … ou 1,5 × la taille de ses images actuelles…
PLACE_IMAGE_INCONNUE = 2 * 10**9       # … ou 2 Go quand on ne la connaît pas
PLACE_PLANCHER = 300 * 10**6           # et toujours 300 Mo de plus pour que le système respire


DIFFICULTES = ("facile", "moyen", "avancé")


def load_catalog(sys, base):
    """Lit apps/*/app.json (+ details.json optionnel). Retourne (dict id -> app, liste d'erreurs)."""
    cat, errs = {}, []
    for name in sys.listdir(base):
        raw = sys.read("%s/%s/app.json" % (base, name))
        if raw is None:
            continue
        try:
            app = json.loads(raw)
            validate_app(app, name)
        except (ValueError, KeyError, TypeError) as ex:
            errs.append("app « %s » ignorée : %s" % (name, ex))
            continue
        compose = sys.read("%s/%s/compose.yml" % (base, name))
        if compose is None:
            errs.append("app « %s » ignorée : compose.yml absent" % name)
            continue
        # 1.0.17 : fiche détaillée optionnelle (details.json) et drapeaux calculés.
        app["details"] = read_details(sys.read("%s/%s/details.json" % (base, name)), app)
        app["drapeaux"] = flags(app, compose)
        app["hote"] = touche_hote(app, compose)     # 1.0.45 : installer ou régler cette app demande le code PIN
        app["permissions"] = permissions.lire(compose)      # 1.0.67 : ce qu'elle demande à la tour, en clair
        montees = permissions.variables_montees(compose)
        for s in app.get("reglages", []):
            if s["cle"] in montees:
                s["monte"] = True                            # A67-04 : sa valeur ne contient jamais « .. » (check_settings)
        cat[name] = app
    return cat, errs


def read_details(raw, app):
    """Lit details.json (nouveau en 1.0.17). Tolérant : champ manquant ou invalide → défaut.
    Ne lève jamais : une fiche incomplète ne doit pas écarter l'app du catalogue."""
    d = {}
    if raw:
        try:
            d = json.loads(raw)
            if not isinstance(d, dict):
                d = {}
        except ValueError:
            d = {}

    def chaine(cle):
        v = d.get(cle)
        return v.strip() if isinstance(v, str) else ""

    dif = d.get("difficulte")
    dif = dif if dif in DIFFICULTES else "moyen"
    site = chaine("site")
    if not re.match(r"^https?://[^\s'\"<>]+$", site):     # seulement une vraie URL http(s), sinon rien
        site = ""
    ram = d.get("ram_mo")
    if not isinstance(ram, int) or isinstance(ram, bool) or ram < 0:
        ram = app.get("ram_mo")
    return {"a_quoi_ca_sert": chaine("a_quoi_ca_sert"), "pour_qui": chaine("pour_qui"),
            "difficulte": dif, "ram_mo": ram, "alternative_a": chaine("alternative_a"), "site": site}


def flags(app, compose):
    """Drapeaux d'avertissement d'une app, déduits de ses champs et de son compose.
    Codes : socket_docker, reseau_hote, usb, lourd, privilegie (droits étendus hors socket)."""
    c = compose or ""
    out = []
    socket = "docker.sock" in c
    if socket:
        out.append("socket_docker")
    if app.get("reseau_hote") or re.search(r"network_mode:\s*[\"']?host", c):
        out.append("reseau_hote")
    if "devices:" in c or "/dev/tty" in c or "/dev/serial" in c or "/dev/bus/usb" in c:
        out.append("usb")
    if (app.get("ram_mo") or 0) >= 1500:
        out.append("lourd")
    # 1.0.17.1 (A-03) : les droits étendus sont détectés dans le compose lui-même, pas seulement via le champ
    # déclaré — sinon une app comme photoprism (seccomp/apparmor unconfined) ou un « privileged: true » glissé
    # dans un compose passait sans avertissement.
    etendu = bool(app.get("privilegie")) or bool(re.search(
        r"(privileged:\s*true|cap_add:|seccomp:unconfined|apparmor:unconfined|pid:\s*[\"']?host|/proc|/sys:)", c))
    if etendu and not socket:                              # droits étendus distincts du socket Docker
        out.append("privilegie")
    return out


# 1.0.45 (A45-01) : ce qui, dans un compose, sort le conteneur de ses propres données. Les seuls montages sans
# conséquence sont les variables du fichier .env (données de l'app, dossiers sous /srv/ydz validés par
# check_settings), les volumes nommés et l'horloge en lecture seule.
RE_HOTE = re.compile(r"(privileged:\s*[\"']?true|cap_add:|security_opt:|devices:|device_cgroup_rules:|volumes_from:|"
                     r"sysctls:|(?:network_mode|pid|ipc|uts|userns_mode|cgroup):\s*[\"']?host)")
RE_MONTAGE = re.compile(r"^\s*-\s*[\"']?(?P<src>[/~.][^:\"'\s]*)\s*:(?P<reste>[^\"'\s]*)", re.M)
RE_SOURCE = re.compile(r"^\s*source:\s*[\"']?(?P<src>[/~.][^\"'\s]*)", re.M)
MONTAGES_ANODINS = ("/etc/localtime", "/etc/timezone")


def touche_hote(app, compose):
    """Vrai si l'app obtient autre chose que ses propres données : socket Docker, droits étendus, réseau ou
    périphérique de l'hôte, ou montage d'un chemin de l'hôte écrit en dur dans le compose (bus système, /proc,
    disque entier…). Installer ou régler une telle app peut mener à du code en administrateur sur la tour : la
    décision ne repose pas sur les seuls drapeaux d'avertissement."""
    c = compose or ""
    if set(flags(app, c)) & {"socket_docker", "privilegie", "reseau_hote", "usb"}:
        return True
    if RE_HOTE.search(c):
        return True
    for m in RE_MONTAGE.finditer(c):
        lecture_seule = m.group("reste").split(":")[-1] == "ro"
        if not (m.group("src") in MONTAGES_ANODINS and lecture_seule):
            return True
    return bool(RE_SOURCE.search(c))


def validate_app(app, dirname):
    if app.get("id") != dirname or not RE_ID.match(dirname):
        raise ValueError("« id » doit valoir le nom du dossier")
    for k in ("nom", "description", "categorie", "icone"):
        if not isinstance(app.get(k), str) or not app[k]:
            raise ValueError("champ « %s » manquant" % k)
    for p in app.get("ports", []):
        if not (isinstance(p.get("port"), int) and 0 < p["port"] < 65536 and p.get("proto") in ("tcp", "udp")):
            raise ValueError("port invalide : %r" % (p,))
    for s in app.get("reglages", []):
        if not RE_KEY.match(s.get("cle", "")) or s.get("type") not in TYPES or not s.get("nom"):
            raise ValueError("réglage invalide : %r" % (s.get("cle"),))
        if s["cle"].startswith("YDZ_"):
            raise ValueError("le préfixe YDZ_ est réservé")
        if s["type"] == "choix" and not s.get("choix"):
            raise ValueError("réglage %s : « choix » vide" % s["cle"])


# 1.0.48 (G2-01) — ce qui peut s'écrire dans le fichier .env d'une app. Chaque valeur y est mise entre apostrophes ;
# Docker Compose laisse une barre oblique inverse « protéger » l'apostrophe qui suit : une valeur finissant par « \\ »
# avalait donc l'apostrophe fermante, et la ligne suivante était relue comme une AUTRE variable (un dossier monté,
# par exemple). Le filtre d'avant refusait l'apostrophe et le retour à la ligne, pas la barre oblique inverse.
# Désormais : ni apostrophe, ni barre oblique inverse, ni aucun caractère de contrôle ou de fin de ligne.
RE_CLE_ENV = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
FINS_DE_LIGNE = "\u0085\u2028\u2029"


def valeur_env_sure(v, maxlen=256):
    """Vrai si la chaîne peut être écrite telle quelle entre apostrophes dans un .env sans pouvoir en sortir."""
    return (isinstance(v, str) and len(v) <= maxlen
            and not any(c in "'\\" or ord(c) < 32 or ord(c) == 127 or c in FINS_DE_LIGNE for c in v))


# --- 1.0.62 (B60-09, révisé après l'audit A62) : dossiers donnés aux apps -----------------------------------------
# Validation STRICTE (nouvelle installation, nouvelle valeur d'un réglage) : sous /srv/ydz, jamais dans l'espace réservé
# au système, et un chemin réel qui reste sur un disque de données (/srv, /mnt, /media, ou le vrai emplacement de
# /srv/ydz). Pour une app DÉJÀ installée, le contrôle au démarrage et de fond suit ydz/montages.py : seul un montage qui
# mène DANS l'état du démon arrête ou refuse ; le reste ne fait qu'alerter, une fois.
RACINE_APPS = "/srv/ydz"
RACINES_DISQUES = ("/srv", "/mnt", "/media")


def est_chemin(s, v):
    """1.0.15 (F-13) / 1.0.17.1 (A-01) : un réglage sert de chemin monté s'il est marqué « chemin », si son motif vise
    un point de montage (/srv /mnt /media), OU si sa valeur est un chemin absolu (hors périphérique /dev)."""
    return bool(s.get("chemin") or re.search(r"/(srv|mnt|media)\b", s.get("motif") or "")
                or (isinstance(v, str) and v.startswith("/") and not v.startswith("/dev/")))


def _sous(chemin, racine):
    """Vrai si `chemin` est `racine` ou se trouve dessous (comparaison de chemins absolus déjà normalisés)."""
    racine = racine.rstrip("/") or "/"
    return chemin == racine or chemin.startswith(racine + "/") or racine == "/"


def _interdits():
    from . import photos as _photos
    return (ETAT_DEMON, _photos.DOSSIER)


def _touche_interdit(chemin, contenant=True):
    """Vrai si `chemin` est un dossier de YDZ (état du démon, photos du cadre), se trouve dessous ou, avec `contenant`,
    le contient (monter /var/lib monterait aussi l'état du démon)."""
    import os as _os
    for interdit in _interdits():
        for x in {interdit, _os.path.realpath(interdit)}:
            if _sous(chemin, x) or (contenant and x.startswith(chemin.rstrip("/") + "/")):
                return True
    return False


def racines_reelles():
    import os as _os
    return tuple(sorted(set(RACINES_DISQUES) | {_os.path.realpath(RACINE_APPS)}))


def _min(t):
    """Première lettre en minuscule (phrase reprise au milieu d'une autre)."""
    return t[:1].lower() + t[1:] if t else t


def verifier_chemin(nom, cle, v):
    """Contrôle STRICT d'un réglage de type chemin (nouvelle installation, nouvelle valeur). Lève ApiError(400) avec un
    message distinct et vrai : hors de /srv/ydz, espace réservé au système (dedans ou qui le contient), lien
    symbolique vers ailleurs. Une valeur héritée inchangée n'y passe pas (voir check_settings)."""
    import os as _os
    norm = _os.path.normpath(v)
    # 1.0.15 (F-13) / 1.0.17.1 (A-01) : sous /srv/ydz, sans « . » ni « .. » (« /srv/ydz/.. » monterait tout le disque)
    if v != norm or ".." in v.split("/") or not (norm == RACINE_APPS or norm.startswith(RACINE_APPS + "/")):
        raise ApiError(400, "« %s » est hors de /srv/ydz : choisis un dossier sous /srv/ydz, sans « .. »." % nom,
                       "reglages", cle=cle)
    from . import photos as _photos
    ancien = _photos.ANCIEN_DOSSIER     # ancien emplacement de développement : jamais monté non plus
    reel = _os.path.realpath(norm)
    for chemin in (norm, reel):
        # 1.0.60 (A60-01) / B60-09 : jamais l'état du démon (/var/lib/ydz, photos du cadre), chemin écrit ET chemin réel
        if _touche_interdit(chemin, contenant=False) or _sous(chemin, ancien):
            raise ApiError(400, "« %s » mène dans l'espace réservé au système (état de YDZ, photos du cadre)." % nom,
                           "reglages", cle=cle)
        if _touche_interdit(chemin):
            raise ApiError(400, "« %s » contient l'espace réservé au système (état de YDZ, photos du cadre) : choisis un "
                                "dossier plus précis." % nom, "reglages", cle=cle)
    # 1.0.62 : et ce chemin réel reste sur un disque de données (pas /etc, /root, /var/run, /opt/ydz…)
    if not any(_sous(reel, r) for r in racines_reelles() if r != "/"):
        raise ApiError(400, "« %s » est un lien symbolique vers %s, hors des disques de données (/srv, /mnt, /media)."
                       % (nom, reel), "reglages", cle=cle)
    return reel


RE_MONTAGE_VAR = re.compile(r"""(?:^\s*-\s*|^\s*source:\s*)["']?\$\{(?P<var>[A-Za-z_][A-Za-z0-9_]*)\}(?P<sous>[^:"'\s]*)""",
                            re.M)


def montages_compose(compose):
    """(variable, sous-chemin) de chaque dossier de l'hôte monté par le compose sous la forme ${VAR}/sous-chemin."""
    out = []
    for m in RE_MONTAGE_VAR.finditer(compose or ""):
        out.append((m.group("var"), m.group("sous")))
    return out


def check_settings(app, given, previous=None):
    """Valide les réglages fournis ; complète avec l'existant puis les défauts.
    Retourne le dict complet clé -> chaîne. Lève ApiError(400)."""
    given = given or {}
    if not isinstance(given, dict):
        raise ApiError(400, "« reglages » doit être un objet.", "reglages")
    known = {s["cle"] for s in app.get("reglages", [])}
    unknown = sorted(set(given) - known)
    if unknown:
        raise ApiError(400, "Réglage inconnu : %s" % ", ".join(unknown), "reglages")
    out = {}
    for s in app.get("reglages", []):
        k, typ = s["cle"], s["type"]
        v = given.get(k)
        if typ == "secret" and v == MASK:
            v = None                      # valeur masquée renvoyée telle quelle : inchangée
        if v is None or v == "":
            v = (previous or {}).get(k)
        if v is None or v == "":
            v = s.get("defaut", "")
            if typ == "secret" and not v and s.get("genere"):
                v = secrets.token_urlsafe(18)
        if typ == "booleen":
            v = "true" if v in (True, "true", "oui", "1", 1) else "false"
        v = str(v)
        nom = s["nom"]
        if s.get("requis") and not v:
            raise ApiError(400, "« %s » est obligatoire." % nom, "reglages", cle=k)
        if not valeur_env_sure(v):
            raise ApiError(400, "« %s » contient un caractère interdit (apostrophe, barre oblique inverse « \\ », "
                                "tabulation, retour à la ligne) ou est trop long." % nom, "reglages", cle=k)
        if v and typ == "choix" and v not in [str(c["valeur"] if isinstance(c, dict) else c) for c in s["choix"]]:
            raise ApiError(400, "Valeur non proposée pour « %s »." % nom, "reglages", cle=k)
        if v and typ == "nombre":
            try:
                n = int(v)
            except ValueError:
                raise ApiError(400, "« %s » doit être un nombre." % nom, "reglages", cle=k)
            if n < s.get("min", -2**31) or n > s.get("max", 2**31):
                raise ApiError(400, "« %s » doit être entre %s et %s." % (nom, s.get("min"), s.get("max")),
                               "reglages", cle=k)
        herite = bool(previous) and v == (previous or {}).get(k) and est_chemin(s, v)   # A62-01 : dossier hérité
        if v and s.get("motif") and not herite and not re.match(s["motif"], v):
            raise ApiError(400, "« %s » : format invalide. %s" % (nom, s.get("aide", "")), "reglages", cle=k)
        # 1.0.15 (F-13) / 1.0.17.1 (A-01) : un réglage qui sert de chemin monté dans un conteneur doit rester
        # sous /srv/ydz, sans « . » ni « .. » (sinon « /srv/ydz/.. » ou « /srv/.. » monterait tout le disque de
        # l'hôte en lecture-écriture). Le contrôle s'applique à TOUT réglage de type chemin : marqué « chemin »,
        # dont le motif vise un point de montage (/srv /mnt /media), OU dont la valeur est un chemin absolu
        # (hors périphérique /dev, qui a son propre motif précis). On ne se fie plus au seul motif de l'app.
        # A62-01 : une valeur héritée, inchangée, est acceptée telle quelle (« Enregistrer » sans rien changer passe) ;
        # le contrôle strict ne vaut que pour une nouvelle installation ou une NOUVELLE valeur
        if v and est_chemin(s, v) and not (previous and v == (previous or {}).get(k)):
            verifier_chemin(nom, k, v)
        # 1.0.67 (A67-04) : un réglage qui sert de source à un montage, même relatif, ne remonte pas hors de son dossier
        if v and s.get("monte") and ".." in v.split("/") and v != (previous or {}).get(k):
            raise ApiError(400, "« %s » ne peut pas contenir « .. »." % nom, "reglages", cle=k)
        # 1.0.45 : un périphérique (/dev/…) se donne sans détour : pas de « .. » ni de « . » qui en sortirait.
        if v.startswith("/dev/"):
            import os as _os
            if v != _os.path.normpath(v) or ".." in v.split("/"):
                raise ApiError(400, "« %s » doit être un périphérique sous /dev, sans « .. »." % nom, "reglages", cle=k)
        if v and typ == "secret" and len(v) < s.get("min", 0):
            raise ApiError(400, "« %s » : %d caractères au minimum." % (nom, s["min"]), "reglages", cle=k)
        out[k] = v
    return out


def env_text(env):
    """Le contenu du fichier .env : une ligne CLE='valeur' par variable. Dernier rempart (1.0.48, G2-01) : rien n'est
    écrit si une clé ou une valeur pouvait changer le sens d'une autre ligne — d'où qu'elle vienne (réglage, ancienne
    valeur gardée, valeur par défaut du catalogue, variable interne YDZ_…)."""
    lignes = []
    for k in sorted(env):
        v = env[k]
        if not isinstance(k, str) or not RE_CLE_ENV.match(k) or not valeur_env_sure(v, 1024):
            raise ApiError(400, "Le réglage « %s » contient un caractère interdit (apostrophe, barre oblique inverse, "
                                "retour à la ligne) : corrige-le dans les réglages de l'app." % str(k)[:64],
                           "reglages", cle=str(k)[:64])
        lignes.append("%s='%s'\n" % (k, v))
    return "".join(lignes)


def mask_settings(app, settings):
    secret = {s["cle"] for s in app.get("reglages", []) if s["type"] == "secret"}
    return {k: (MASK if k in secret and v else v) for k, v in (settings or {}).items()}


class Apps:
    def __init__(self, sys, state, tasks, base, collector=None):
        self.sys, self.state, self.tasks, self.base = sys, state, tasks, base
        self.collector = collector
        self.catalog, self.errors = load_catalog(sys, base)
        self._compose = None
        from .majapps import MajApps
        self.maj = MajApps(self)                 # 1.0.12 : nouvelles versions des images
        # 1.0.62 : contrôle des dossiers montés (voir ydz/montages.py)
        self.alerter = None                      # Hub.alerte, posé par le nœud quand il est le hub
        self._statut = dict(self._dossiers()["statut"])     # app -> {niveau, texte}, gardé dans l'état (A62-08)
        self.refusees = {k: v["texte"] for k, v in self._statut.items() if isinstance(v, dict) and v.get("niveau") == "crit"}
        self._alertes_a_envoyer = []
        self._sale = False
        self._controle_a = None                  # horloge monotone du dernier contrôle de fond
        self._fond = None                        # fil du contrôle de fond en cours (un seul à la fois)
        self._verifs = {}                        # app -> fil de contrôle avant démarrage (délai)
        self._docker_racine = None               # A62-02 : racine de Docker (docker info), lue une fois
        # 1.0.67 : limites, horaires, suspension, permissions, mesures (voir ydz/maitrise.py)
        from .maitrise import Maitrise
        self.maitrise = Maitrise(self, getattr(collector, "cores", 4) or 4)
        # 1.0.70 : crochets de jeux.py (hub seulement ; None : rien ne change)
        self.avant_commande = None               # (app, verbe) avant chaque commande Compose : rendre le port du jeu
        self.avant_maj = None                    # (tâche, app, sans_archive) avant une mise à jour : archiver le monde, ou refuser
        self.avant_reglage = None                # (tâche, app, anciens, nouveaux, sans_archive) : pareil avant un changement de version

    dossier = property(lambda self: APPS_DIR)

    def zones(self):
        """(état du démon, photos du cadre, données des apps) : les zones de montages.py."""
        from . import photos as _photos
        return ETAT_DEMON, _photos.DOSSIER, DATA_DIR

    # --- 1.0.62 : dossiers montés (voir ydz/montages.py : gravités, ce qui arrête, ce qui alerte, limites) ---------
    def _dossiers(self):
        d = self.state.get("apps_dossiers")
        d = dict(d) if isinstance(d, dict) else {}
        for k in ("acceptes", "signales", "statut"):
            d[k] = dict(d.get(k)) if isinstance(d.get(k), dict) else {}
        return d

    def _analyser(self, app_id, app=None, inst=None, settings=None, data=None):
        from . import montages as MT
        from . import photos as _photos
        app = app or self.catalog.get(app_id) or {}
        inst = inst if inst is not None else (self._installed().get(app_id) or {})
        settings = dict(settings if settings is not None else (inst.get("reglages") or {}))
        data = data or inst.get("donnees") or ""
        compose = self.sys.read("%s/%s/compose.yml" % (APPS_DIR, app_id)) or self.sys.read(
            "%s/%s/compose.yml" % (self.base, app_id)) or ""
        return MT.analyser(app, settings, data, compose, ETAT_DEMON, _photos.DOSSIER, DATA_DIR)

    def controler_montages(self, app_id, app=None, inst=None, settings=None, data=None, strict=False, analyse=None):
        """Lève ApiError(409, « dossier_interdit ») si un montage mène DANS l'espace réservé au système (motif B60-09).
        Avec `strict` (nouvelle installation) : refuse aussi tout autre défaut. Renvoie la liste des montages analysés.
        Aucune écriture, aucune commande."""
        nom = (app or self.catalog.get(app_id) or {}).get("nom", app_id)
        m = analyse if analyse is not None else self._analyser(app_id, app, inst, settings, data)
        graves = [x for x in m if x["gravite"] == "etat" or (strict and x["gravite"])]
        if graves:
            raise ApiError(409, "%s ne démarre pas : %s Retire ce lien (ou corrige le réglage), puis relance l'app."
                           % (nom, _min(graves[0]["texte"])), "dossier_interdit", app=app_id)
        return m

    def accepter_montages(self, app_id, analyse=None):
        """Mémorise le chemin réel de chaque montage comme « valeur acceptée » (installation, réglages validés, premier
        passage de la 1.0.62). Une écriture seulement si quelque chose change."""
        m = analyse if analyse is not None else self._analyser(app_id)
        d = self._dossiers()
        vu = {x["cle"]: x["reel"] for x in m}
        if d["acceptes"].get(app_id) != vu or app_id in self._statut:
            d["acceptes"][app_id] = vu
            d["signales"].pop(app_id, None)
            if (self._statut.get(app_id) or {}).get("niveau") == "warn":
                self._statut.pop(app_id, None)        # réglages validés : l'avertissement doux est levé
            d["statut"] = dict(self._statut)
            self.state.set("apps_dossiers", d)

    def _avec_delai(self, app_id, fn, delai=None, essais=1):
        """A62-08 / B62-02 : sur la tour, le contrôle a un délai : `essais` attentes de `delai` secondes (1,5 s pour une
        réponse HTTP immédiate ; 45 s puis une seconde chance dans une tâche). Un disque réseau figé (realpath qui ne
        répond plus) donne alors une réponse claire au lieu d'une requête ou d'une tâche bloquée."""
        if type(self.sys).__name__ != "System":
            return fn()
        import threading
        delai = DELAI_CONTROLE_S if delai is None else delai

        def attendre(fil):
            for _ in range(essais):
                fil.join(delai)
                if not fil.is_alive():
                    return True
            return False
        fil = self._verifs.get(app_id)
        if fil is not None and fil.is_alive() and not attendre(fil):     # le contrôle précédent ne répond toujours pas
            raise ApiError(504, "Le contrôle des dossiers de cette app ne répond pas (disque réseau figé, disque en "
                                "veille ?) : réessaie dans un moment.", "controle_lent")
        res = {}

        def lancer():
            try:
                res["ok"] = fn()
            except Exception as ex:          # ApiError ou autre : rendue à l'appelant
                res["err"] = ex
        fil = threading.Thread(target=lancer, name="ydz-apps-verif", daemon=True)
        self._verifs[app_id] = fil
        fil.start()
        if not attendre(fil):
            raise ApiError(504, "Le contrôle des dossiers de cette app ne répond pas (disque réseau figé, disque en "
                                "veille ?) : réessaie dans un moment.", "controle_lent")
        if "err" in res:
            raise res["err"]
        return res.get("ok")

    def _controler(self, task, app_id, app=None, **k):
        """Contrôle juste avant un `up`/`restart` : seul le motif B60-09 (montage DANS l'état du démon) refuse. Un refus
        va au journal de la tâche, au journal du démon (une ligne par changement) et en alerte critique."""
        try:
            # B62-02 : 1,5 s pour une réponse HTTP immédiate ; dans une tâche, 45 s puis une seconde chance
            m = self._avec_delai(app_id, lambda: self.controler_montages(app_id, app, **k),
                                 DELAI_TACHE_S if task is not None else DELAI_CONTROLE_S, 2 if task is not None else 1)
            if (self._statut.get(app_id) or {}).get("niveau") == "crit":
                self._noter(app_id, None, None)        # le motif a disparu : le refus est oublié
                self._ecrire_statut()
            return m
        except ApiError as ex:
            if ex.code == "dossier_interdit":
                if task is not None:
                    task.log(ex.message)
                if (self._statut.get(app_id) or {}).get("niveau") != "crit":   # déjà signalée : ni ligne, ni alerte
                    self._noter(app_id, "crit", ex.message, alerte=True)
                self._ecrire_statut()
            raise

    def _noter(self, app_id, niveau, texte, alerte=False):
        """Statut d'une app (gardé dans l'état) ; une ligne au journal seulement s'il change ; l'alerte part une fois."""
        st = self._statut.get(app_id)
        nouveau = {"niveau": niveau, "texte": texte} if texte else None
        if st == nouveau:
            return False
        if nouveau:
            self._statut[app_id] = nouveau
            print("ydzd : dossiers de l'app %s : %s" % (app_id, texte), flush=True)
            if niveau == "crit":
                self.refusees[app_id] = texte
            if alerte:
                self._alertes_a_envoyer.append((niveau, app_id, texte))
        else:
            self._statut.pop(app_id, None)
            self.refusees.pop(app_id, None)
            print("ydzd : dossiers de l'app %s : de nouveau en ordre" % app_id, flush=True)
        self._sale = True
        return True

    def _ecrire_statut(self):
        if self._sale:
            d = self._dossiers()
            d["statut"] = dict(self._statut)
            self.state.set("apps_dossiers", d)
            self._sale = False
        envoyer, self._alertes_a_envoyer = self._alertes_a_envoyer, []
        if not envoyer or not self.alerter:
            return
        try:
            if len(envoyer) > 3:            # A62-08 : beaucoup d'apps d'un coup : UNE alerte groupée
                pire = "crit" if any(n == "crit" for n, _, _ in envoyer) else "warn"
                noms = ", ".join(self.catalog.get(a, {}).get("nom", a) for _, a, _ in envoyer[:12])
                self.alerter("app", pire, "Dossiers des apps : %d apps concernées (%s%s). Détail dans la fiche de chaque "
                             "app." % (len(envoyer), noms, "…" if len(envoyer) > 12 else ""))
            else:
                for niveau, app_id, texte in envoyer:
                    self.alerter("app", niveau, texte, app=app_id)
        except Exception:
            pass

    def controler_installees(self, arreter=True):
        """Démarrage du démon, puis toutes les 15 min. Seul le motif B60-09 (un montage mène DANS l'état du démon) ARRÊTE
        l'app (alerte critique). « Contient l'état » : alerte seule. Le reste : alerte douce une fois, seulement si le
        chemin réel a changé depuis la dernière valeur acceptée. Renvoie les apps arrêtées (ou à arrêter)."""
        d = self._dossiers()
        acceptes, signales = d["acceptes"], d["signales"]
        change = False
        arretees = []
        conteneurs = ((self.collector._slow.get("docker") or {}).get("conteneurs") or []) if self.collector else []
        for app_id, inst in sorted(self._installed().items()):
            app = self.catalog.get(app_id)
            if not app:
                continue
            try:
                m = self._analyser(app_id, app, inst)
            except Exception:
                continue
            nom = app.get("nom", app_id)
            if app_id not in acceptes:                 # premier passage de la 1.0.62 : l'existant est la référence
                acceptes[app_id] = {x["cle"]: x["reel"] for x in m}
                change = True
            base = acceptes[app_id]
            # B62-03 : par montage, l'ensemble (borné à 8) des chemins réels déjà signalés : chacun une fois pour toutes
            deja = {k: ([v] if isinstance(v, str) else [x for x in v if isinstance(x, str)][-VUS_MAX:])
                    for k, v in (signales.get(app_id) or {}).items() if isinstance(v, (str, list))}
            avant_deja = {k: list(v) for k, v in deja.items()}

            def vu(montage, valeur):
                l = deja.setdefault(montage, [])
                if valeur in l:
                    return False
                l.append(valeur)
                del l[:-VUS_MAX]
                return True
            graves = [x for x in m if x["gravite"] == "etat"]
            if graves:
                arretees.append(app_id)
                texte = "%s ne démarre pas : %s Retire ce lien (ou corrige le réglage), puis relance l'app." % (
                    nom, _min(graves[0]["texte"]))
                tourne = any(c.get("app") == app_id and c.get("etat") in ("running", "restarting") for c in conteneurs)
                arretee = False
                if arreter and (tourne or self._statut.get(app_id, {}).get("niveau") != "crit"):
                    try:
                        arretee = self._dc(app_id, "stop", timeout=120).ok
                    except ApiError:
                        arretee = False
                    self._refresh()
                nouveau = vu(graves[0]["cle"], "etat|" + graves[0]["reel"])
                avant = self._statut.get(app_id) or {}
                if arretee:
                    texte += " Elle a été arrêtée."
                elif avant.get("niveau") == "crit" and not nouveau:
                    texte = avant.get("texte") or texte          # même cause : statut inchangé, aucune ligne de plus
                self._noter(app_id, "crit", texte, alerte=nouveau)
                if deja != avant_deja:
                    signales[app_id] = deja
                    change = True
                continue
            avis = []
            for x in m:
                if x["gravite"] == "contient" or (x["gravite"] == "doux" and base.get(x["cle"]) != x["reel"]):
                    avis.append(x)
            nouveaux = [x for x in avis if vu(x["cle"], "%s|%s" % (x["gravite"], x["reel"]))]
            for x in nouveaux:
                self._alertes_a_envoyer.append(("warn", app_id, "%s : %s" % (nom, _min(x["texte"]))))
            if deja != avant_deja:                     # aucune écriture quand rien de nouveau
                signales[app_id] = deja
                change = True
            if nouveaux:                               # B62-03 : le statut ne bouge que sur du nouveau
                self._noter(app_id, "warn", "%s : %s" % (nom, _min(nouveaux[0]["texte"])))
            elif (self._statut.get(app_id) or {}).get("niveau") == "crit":
                self._noter(app_id, None, None)        # le motif B60-09 a disparu : l'arrêt est oublié
            # un avertissement doux déjà donné reste affiché (fiche de l'app) jusqu'à la prochaine validation
        for app_id in [a for a in list(acceptes) if a not in self._installed()]:
            acceptes.pop(app_id, None)
            signales.pop(app_id, None)
            change = True
        if change or self._sale:
            d["statut"] = dict(self._statut)
            self.state.set("apps_dossiers", d)
            self._sale = False
        self._ecrire_statut()
        return arretees

    def tick_controle(self, docker_dispo):
        """Appelé par la boucle du nœud (toutes les 2 s) : le contrôle de fond, dès que Docker répond, puis toutes les
        15 min. Un seul à la fois (A62-08) : si le précédent n'a pas fini (disque figé), on saute ce tour."""
        if not docker_dispo or not self._installed():
            return False
        mono = self.sys.monotonic()
        if self._controle_a is not None and mono - self._controle_a < CONTROLE_FOND_S:
            return False
        if self._fond is not None and self._fond.is_alive():
            return False
        self._controle_a = mono

        def controle():
            try:
                self.controler_installees()
            except Exception as ex:
                print("ydzd : contrôle des dossiers d'apps : %r" % ex, flush=True)
        if type(self.sys).__name__ == "System":       # un arrêt d'app peut prendre une minute : jamais dans la boucle
            import threading
            self._fond = threading.Thread(target=controle, name="ydz-apps-dossiers", daemon=True)
            self._fond.start()
        else:
            controle()
        return True

    # --- 1.0.62 : place sur le disque avant une mise à jour d'app ------------------------------------------------
    def besoin_image(self, app_id):
        """Octets à prévoir pour mettre à jour une app : l'image neuve arrive à côté de l'ancienne (retirée seulement
        après le redémarrage). max(300 Mo, 1,5 × la taille de ses images actuelles) + 300 Mo ; 2 Go + 300 Mo quand la
        taille est inconnue (A62-02 : proportionné, plus de plancher d'1 Go)."""
        t = 0
        try:
            images = self.maj.images(app_id)
        except ApiError:
            images = []
        for img in images:
            r = self.sys.run(["docker", "image", "inspect", "--format", "{{.Size}}", img], timeout=20)
            v = (r.out or "").strip() if r.ok else ""
            t += int(v) if v.isdigit() else 0
        return (max(PLACE_IMAGE_MIN, int(t * PLACE_IMAGE_MARGE)) if t > 0 else PLACE_IMAGE_INCONNUE) + PLACE_PLANCHER

    def place_mise_a_jour(self, ids):
        """(besoin, libre) en octets. Les apps se mettent à jour l'une après l'autre (et chacune est revérifiée juste
        avant) : il faut la place de la PLUS GROSSE, pas la somme (A62-02). Lève ApiError(507) avant de commencer."""
        from .disque import octets_fr
        besoins = {app_id: self.besoin_image(app_id) for app_id in ids}
        if not besoins:
            return 0, None
        pire = max(besoins, key=besoins.get)
        besoin = besoins[pire]
        libre = None
        for chemin in (self._racine_docker(), "/"):
            v = self.sys.statvfs(chemin)
            if v:
                libre = v[1]
                break
        if libre is not None and libre < besoin:
            manque = besoin - libre
            nom = self.catalog.get(pire, {}).get("nom", pire)
            raise ApiError(507, "Pas assez de place pour mettre à jour %s : il faut environ %s libres sur le disque de "
                                "Docker, il y en a %s. Libère au moins %s (Stockage > Libérer de l'espace : images Docker "
                                "inutilisées, vieilles sauvegardes de paquets), puis relance. Rien n'a été touché."
                           % (nom, octets_fr(besoin), octets_fr(libre), octets_fr(manque)), "place",
                           besoin=besoin, libre=libre, manque=manque)
        return besoin, libre

    def _racine_docker(self):
        """A62-02 : la racine de Docker (`docker info --format {{.DockerRootDir}}`, lue une fois), sinon
        /var/lib/docker s'il existe, sinon « / »."""
        if self._docker_racine is None:
            r = self.sys.run(["docker", "info", "--format", "{{.DockerRootDir}}"], timeout=15)
            v = (r.out or "").strip() if r.ok else ""
            if v.startswith("/") and "\n" not in v and len(v) < 256:
                self._docker_racine = v
            else:
                return "/var/lib/docker" if self.sys.exists("/var/lib/docker") else "/"
        return self._docker_racine

    # --- Docker ----------------------------------------------------------
    def compose_cmd(self):
        if self._compose is None:
            if self.sys.which("docker") and self.sys.run(["docker", "compose", "version"], timeout=10).ok:
                self._compose = ["docker", "compose"]
            elif self.sys.which("docker-compose"):
                self._compose = ["docker-compose"]
            else:
                raise ApiError(503, "Docker n'est pas installé sur ce nœud. Lance « sudo ydz diagnostic ».",
                               "docker_absent")
        return self._compose

    def commande(self, app_id, *args, limites=True):
        """La commande Compose d'une app (liste d'arguments). 1.0.67 : un second « -f » seulement si elle a une limite."""
        d = "%s/%s" % (APPS_DIR, app_id)
        limites = self.maitrise.surcharge(app_id) if limites else None
        return (self.compose_cmd() + ["-p", "ydz-" + app_id, "--project-directory", d, "-f", d + "/compose.yml"]
                + (["-f", limites] if limites else []) + ["--env-file", d + "/.env"] + list(args))

    def _dc(self, app_id, *args, timeout=120):
        if self.avant_commande and args:
            self.avant_commande(app_id, args[0])
        return self.sys.run(self.commande(app_id, *args), timeout=timeout)

    def _monter(self, task, app_id, quoi, *args, timeout=600):
        """Un `up` (ou un `restart`). 1.0.67 : une app limitée est éprouvée ensuite ; si elle ne tient pas, la limite est
        retirée et l'app relancée sans elle (renvoie faux ; None : YDZ n'a pas pu vérifier). Sans limite : une seule commande, comme avant."""
        if not self.maitrise.limitee(app_id):
            self._step(task, self._dc(app_id, *args, timeout=timeout), quoi)
            return True
        avant = self.maitrise.photo(app_id)          # redémarrages déjà comptés par Docker : ils ne comptent pas (A67-01)
        res = self._dc(app_id, *args, timeout=timeout)
        if not res.ok:                               # une panne passagère de Docker n'est pas la faute de la limite
            task.log((res.out + "\n" + res.err)[-1500:])
            task.log("Docker a échoué : nouvel essai, avec la limite.")
            res = self._dc(app_id, *args, timeout=timeout)
        task.log((res.out + "\n" + res.err)[-1500:])
        if res.ok:
            task.log("Vérification avec la limite…")
        raison = self.maitrise.eprouver(app_id, avant) if res.ok else "commande"
        if raison == "ok":
            return True
        if raison == "inconnu":
            task.log("YDZ n'a pas pu vérifier que l'app tient avec sa limite (Docker ne répond pas) : la limite est gardée.")
            return None
        # `up` recrée les conteneurs sans la limite (un `restart` garderait l'ancienne)
        up = args if args[0] == "up" else ("up", "-d")
        if raison == "commande":
            seul = self.sys.run(self.commande(app_id, *up, limites=False), timeout=timeout)
            if not seul.ok:                          # la limite n'y est pour rien : elle est gardée, l'échec est dit
                self._step(task, seul, quoi)
            self.maitrise.retirer_limites(app_id, raison)
        else:
            from .maitrise import RAISONS
            task.log("Limite retirée (%s) : l'app est relancée sans elle." % RAISONS[raison])
            self.maitrise.retirer_limites(app_id, raison)
            self._step(task, self._dc(app_id, *up, timeout=timeout), quoi)
        return False

    def _remonter(self, task, app_id, quoi):
        """`up` d'une app installée (réglages, mise à jour). 1.0.67 : fermée par son horaire, elle est préparée sans être
        démarrée ; suspendue, elle a été reprise avant."""
        if self.maitrise.fermee(app_id):
            task.log("Fermée par son horaire : elle démarrera à l'heure prévue.")
            self._step(task, self._dc(app_id, "up", "--no-start", "--remove-orphans", timeout=600), quoi)
            self.maitrise.recreee_fermee(app_id)
            return True
        return self._monter(task, app_id, quoi, "up", "-d", "--remove-orphans")

    def _installed(self):
        return dict(self.state.get("apps", {}))

    def _app(self, app_id, installed=None):
        app = self.catalog.get(app_id) if RE_ID.match(app_id or "") else None
        if not app:
            raise ApiError(404, "Application inconnue.", "app_inconnue")
        if installed is True and app_id not in self._installed():
            raise ApiError(409, "%s n'est pas installée sur ce nœud." % app["nom"], "non_installee")
        if installed is False and app_id in self._installed():
            raise ApiError(409, "%s est déjà installée sur ce nœud." % app["nom"], "deja_installee")
        return app

    # --- lecture ---------------------------------------------------------
    def list(self, containers, secrets_ok=False):
        """État des apps installées, d'après `docker ps` (déjà collecté)."""
        out = []
        for app_id, inst in sorted(self._installed().items()):
            app = self.catalog.get(app_id)
            cs = [c for c in containers if c.get("app") == app_id]
            run = [c for c in cs if c["etat"] == "running"]
            etat = "actif" if cs and len(run) == len(cs) else "arrete" if not run else "partiel"
            if any(c["etat"] == "paused" for c in cs):          # 1.0.67 : gelée, mémoire gardée
                etat = "suspendue"
            if any(c["etat"] in ("restarting", "dead") for c in cs):
                etat = "erreur"
            regl = inst.get("reglages", {})
            out.append({"id": app_id, "etat": etat, "conteneurs": cs,
                        # 1.0.49 (A49-05) : sans fiche de catalogue, on ne sait plus lesquels sont secrets : tous
                        # masqués sans preuve forte.
                        "reglages": regl if secrets_ok else mask_settings(app, regl) if app
                        else {k: (MASK if v else v) for k, v in (regl or {}).items()},
                        "donnees": inst.get("donnees"), "installe_le": inst.get("installe_le"),
                        "au_catalogue": app is not None, "maj": self.maj.info(app_id),
                        # A62-04 : raison d'un arrêt ou d'une alerte sur ses dossiers (relayée par le hub, montrée dans
                        # la fiche de l'app), ou None
                        "raison_dossiers": self._statut.get(app_id),
                        # 1.0.67 : limites, horaire, suspension, permissions ajoutées ; None tant que rien n'est réglé
                        "maitrise": self.maitrise.resume(app_id)})
        return out

    def _data_root(self, emplacement):
        if not emplacement:
            return DATA_DIR
        if not re.match(r"^/srv/ydz/[a-z0-9][a-z0-9-]{0,15}$", emplacement):
            raise ApiError(400, "Emplacement de données invalide.", "emplacement")
        mounts = [ln.split()[1] for ln in (self.sys.read("/proc/mounts", "") or "").splitlines()
                  if len(ln.split()) > 1]
        if emplacement not in mounts:
            raise ApiError(409, "Le disque %s n'est pas monté." % emplacement, "emplacement")
        return emplacement + "/apps"

    def _ports_conflict(self, app):
        mine = {(p["port"], p["proto"]) for p in app.get("ports", [])}
        for other_id in self._installed():
            other = self.catalog.get(other_id)
            if not other or other_id == app["id"]:
                continue
            clash = mine & {(p["port"], p["proto"]) for p in other.get("ports", [])}
            if clash:
                port = sorted(clash)[0]
                raise ApiError(409, "Le port %d est déjà pris par %s sur ce nœud. Installe %s sur un autre "
                                    "nœud ou désinstalle %s." % (port[0], other["nom"], app["nom"], other["nom"]),
                               "port_pris", port=port[0])

    def _write(self, app, settings, data):
        d = "%s/%s" % (APPS_DIR, app["id"])
        self.sys.makedirs(d, 0o700)
        self.sys.makedirs(data, 0o755)
        for sub in app.get("donnees", []):
            if re.match(r"^[a-z0-9][a-z0-9/_-]*$", sub) and ".." not in sub:
                self.sys.makedirs("%s/%s" % (data, sub), 0o755)
        env = dict(settings)
        # 1.0.48 : les variables internes ne viennent pas d'un client, mais du système (nom de la machine, fuseau) :
        # une forme inattendue est remplacée par une valeur neutre plutôt que d'empêcher l'installation.
        hote, ip = str(self.sys.hostname() or ""), str(self.sys.primary_ip() or "")
        tz = (self.sys.read("/etc/timezone", "") or "").strip()
        env.update({"YDZ_DATA": data,
                    "YDZ_HOTE": hote if re.match(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,62}$", hote) else "ydz",
                    "YDZ_IP": ip if re.match(r"^[0-9A-Fa-f:.]{2,45}$", ip) else "127.0.0.1",
                    "YDZ_TZ": tz if re.match(r"^[A-Za-z0-9_+/-]{1,64}$", tz) else "Europe/Paris"})
        self.sys.write(d + "/compose.yml", self.sys.read("%s/%s/compose.yml" % (self.base, app["id"])))
        self.sys.write(d + "/.env", env_text(env), mode=0o600)

    def _refresh(self):
        if self.collector:
            self.collector.refresh_docker()

    def _step(self, task, res, what):
        task.log((res.out + "\n" + res.err)[-1500:])
        if not res.ok:
            self._refresh()
            if res.rc == 124:                       # délai dépassé (sysapi.run) : ce n'est pas une panne
                raise ApiError(504, "%s a pris trop de temps et s'est arrêté. Relance : ce qui est déjà téléchargé "
                                    "est gardé." % what, "docker_delai")
            raise ApiError(500, "%s a échoué. Ouvre le journal de la tâche pour le détail." % what, "docker")

    # --- actions (retournent une tâche) -----------------------------------
    def install(self, app_id, reglages=None, emplacement=None):
        app = self._app(app_id, installed=False)
        self.compose_cmd()
        if permissions.illisible(app.get("permissions") or []):      # A67-02
            raise ApiError(409, "YDZ ne sait pas lire ce que %s demande à la tour : installation refusée. Mets YDZ OS à jour, ou signale-le."
                           % app["nom"], "illisible")
        settings = check_settings(app, reglages)
        self._ports_conflict(app)
        need = app.get("ram_mo", 0) * 1024 * 1024
        total = 0
        m = re.search(r"MemTotal:\s+(\d+)", self.sys.read("/proc/meminfo", "") or "")
        if m:
            total = int(m.group(1)) * 1024
        if need and total and need > total * 0.9:
            raise ApiError(409, "%s demande environ %d Mo de mémoire : ce nœud n'en a pas assez."
                           % (app["nom"], app["ram_mo"]), "memoire")
        # 1.0.21 : garde-fou réserve d'espace — ne jamais remplir « / » à 100 % (une app qui gonfle
        # casserait tout) et garder la place d'une mise à jour OTA. On refuse tôt si le disque système
        # est déjà sous la réserve ; la place est à récupérer dans Stockage > Libérer de l'espace.
        from .disque import reserve_configuree, octets_fr
        reserve = reserve_configuree(self.state)   # N-2 : honore l'override configuré, pas seulement le défaut
        v = self.sys.statvfs("/")
        if v and v[1] < reserve:
            raise ApiError(507, "Le disque système est presque plein (moins de %s libres). Libère de l'espace "
                                "dans Stockage avant d'installer une app." % octets_fr(reserve), "disque_plein")
        data = "%s/%s" % (self._data_root(emplacement), app_id)

        def job(task):
            self._write(app, settings, data)
            task.log("Téléchargement de %s… (sur une connexion lente, cela peut prendre longtemps)" % app["nom"])
            self._step(task, self._dc(app_id, "pull", timeout=PULL_TIMEOUT), "Le téléchargement")
            task.log("Démarrage…")
            # 1.0.62 : le téléchargement a pu durer des heures : les dossiers sont revérifiés juste avant le montage
            m = self._controler(task, app_id, app, inst={}, settings=settings, data=data, strict=True)
            self._step(task, self._dc(app_id, "up", "-d", "--remove-orphans", timeout=600), "Le démarrage")
            self.accepter_montages(app_id, m)          # nouvelle installation validée : chemins réels de référence
            apps = self._installed()
            apps[app_id] = {"reglages": settings, "donnees": data, "installe_le": int(self.sys.now())}
            self.state.set("apps", apps)
            self._refresh()
            return "%s est installée." % app["nom"]
        return self.tasks.start("app", "Installation de %s" % app["nom"], job, app_id, "app:" + app_id)

    def configure(self, app_id, reglages, permissions=None, sans_archive=False):
        app = self._app(app_id, installed=True)
        self.maitrise.exiger_permissions(app_id, permissions)      # 1.0.67 : le compose du catalogue va être repris
        inst = self._installed()[app_id]
        settings = check_settings(app, reglages, inst.get("reglages"))

        def job(task):
            if self.avant_reglage:                     # 1.0.70 : lève une erreur, et aucun réglage n'a changé
                self.avant_reglage(task, app_id, inst.get("reglages") or {}, settings, sans_archive)
            self._write(app, settings, inst["donnees"])
            m = self._controler(task, app_id, app, inst=inst, settings=settings)   # 1.0.62 : motif B60-09 seulement
            self.maitrise.reprendre_avant(task, app_id)
            self._remonter(task, app_id, "Le redémarrage")
            self.accepter_montages(app_id, m)          # réglages validés : chemins réels de référence
            apps = self._installed()
            apps[app_id] = dict(inst, reglages=settings)
            self.state.set("apps", apps)
            self._refresh()
            return "Réglages de %s appliqués." % app["nom"]
        return self.tasks.start("app", "Réglages de %s" % app["nom"], job, app_id, "app:" + app_id)

    def _simple(self, app_id, verb, title, done, *args):
        app = self._app(app_id, installed=True)
        if verb in ("up", "restart"):
            self._controler(None, app_id, app)         # 1.0.62 : refus immédiat et clair, sans tâche

        def job(task):
            if verb in ("up", "restart"):              # 1.0.62 : un démarrage remonte les dossiers : contrôle d'abord
                self._controler(task, app_id, app)
            self.maitrise.reprendre_avant(task, app_id)      # 1.0.67 : rien de lancé si l'app n'est pas suspendue
            if verb in ("up", "restart"):
                self._monter(task, app_id, title, *args, timeout=300)
            else:
                self._step(task, self._dc(app_id, *args, timeout=300), title)
            if verb in ("up", "stop"):
                self.maitrise.geste_manuel(app_id)           # A67-06 : l'horaire ne défait pas un geste de Justin
            self._refresh()
            return done % app["nom"]
        return self.tasks.start("app", "%s de %s" % (title, app["nom"]), job, app_id, "app:" + app_id)

    def start(self, app_id):
        return self._simple(app_id, "up", "Démarrage", "%s est démarrée.", "up", "-d")

    def stop(self, app_id):
        return self._simple(app_id, "stop", "Arrêt", "%s est arrêtée.", "stop")

    def restart(self, app_id):
        return self._simple(app_id, "restart", "Redémarrage", "%s a redémarré.", "restart")

    def _mettre_a_jour(self, task, app_id, app, nouveau_compose=False, sans_archive=False):
        """pull + up -d (réglages et volumes gardés), puis retrait des anciennes images de cette app. 1.0.67 : avec
        `nouveau_compose` (permissions ajoutées par le catalogue, acceptées sous code), le compose du catalogue est repris.
        1.0.70 : d'abord l'archive du monde, si Justin l'a demandée (`avant_maj` lève une erreur : rien n'a commencé)."""
        if self.avant_maj:
            self.avant_maj(task, app_id, sans_archive)
        if nouveau_compose:
            inst = self._installed()[app_id]
            self._write(app, check_settings(app, {}, inst.get("reglages")), inst["donnees"])
        imgs = self.maj.images(app_id)
        avant = {i: self.maj.id_local(i) for i in imgs}
        task.log("Téléchargement de la nouvelle version de %s…" % app["nom"])
        self._step(task, self._dc(app_id, "pull", timeout=PULL_TIMEOUT), "Le téléchargement")
        task.log("Redémarrage de %s…" % app["nom"])
        self._controler(task, app_id, self.catalog.get(app_id))     # 1.0.62 : juste avant de remonter les dossiers
        reprise = self.maitrise.reprendre_avant(task, app_id)
        self._remonter(task, app_id, "Le redémarrage")
        for img, ancien in avant.items():
            if ancien and ancien != self.maj.id_local(img):
                r = self.sys.run(["docker", "image", "rm", ancien], timeout=60)
                task.log("Ancienne image retirée (%s)" % img if r.ok else "Ancienne image gardée (encore utilisée)")
        self.maj.marquer_a_jour(app_id)
        return reprise

    def update(self, app_id, permissions=None, sans_nouvel_acces=False, sans_archive=False):
        """1.0.67 : quand le catalogue ajoute une permission sensible, il faut choisir (409, « permissions ») : `permissions`
        (la signature de la liste lue) reprend le compose du catalogue ; `sans_nouvel_acces` met seulement l'image à jour, avec
        le compose déjà installé, comme toujours avant : les correctifs passent, l'accès non (A67-03)."""
        app = self._app(app_id, installed=True)
        neuf = False if sans_nouvel_acces else self.maitrise.exiger_permissions(app_id, permissions)
        if neuf:                                  # dit avant de lancer, pas au milieu de la tâche
            try:
                check_settings(app, {}, self._installed()[app_id].get("reglages"))
            except ApiError as ex:
                raise ApiError(400, "La nouvelle version de %s a un réglage à remplir d'abord : %s Ouvre ses réglages. Rien n'a changé."
                               % (app["nom"], ex.message), "reglages", **ex.extra)
        self.compose_cmd()
        self._controler(None, app_id, app)        # 1.0.62 : refus clair AVANT de télécharger (motif B60-09)
        self.place_mise_a_jour([app_id])          # 1.0.62 : et assez de place pour l'image neuve

        def job(task):
            reprise = self._mettre_a_jour(task, app_id, app, neuf, sans_archive)
            self._refresh()
            return "%s est à jour%s.%s" % (app["nom"], " (sans le nouvel accès)" if sans_nouvel_acces and self.maitrise.permissions_ajoutees(app_id) else "",
                                           " Elle était suspendue : elle a repris." if reprise else "")
        return self.tasks.start("app", "Mise à jour de %s" % app["nom"], job, app_id, "app:" + app_id)

    def update_all(self, ids=None):
        """« Tout mettre à jour », ou 1.0.67 la sélection `ids` : les apps de ce nœud, l'une après l'autre. Une app qui échoue
        n'arrête pas les suivantes (chacune est indépendante) ; les ratées sont nommées à la fin. Une app à qui le catalogue
        ajoute des permissions est mise à jour SANS elles (image seule, compose installé), et nommée à la fin."""
        if ids is None:
            ids = self.maj.a_mettre_a_jour()
        else:
            if not isinstance(ids, list) or not ids or len(ids) > 64 or any(not isinstance(i, str) for i in ids) or len(set(ids)) != len(ids):
                raise ApiError(400, "Choisis au moins une app à mettre à jour.", "apps")
            for i in ids:
                self._app(i, installed=True)
        if not ids:
            raise ApiError(409, "Aucune mise à jour d'app en attente sur ce nœud.", "rien_a_faire")
        self.compose_cmd()
        self.place_mise_a_jour(ids)               # 1.0.62 : la place pour TOUTES, sinon aucune ne commence

        def job(task):
            faites, ratees, reprises, sans = [], [], [], []
            for app_id in ids:
                app = self.catalog.get(app_id, {"nom": app_id})
                try:
                    self.place_mise_a_jour([app_id])  # 1.0.62 : la place a pu fondre entre-temps : pas commencée
                    if self._mettre_a_jour(task, app_id, app):
                        reprises.append(app["nom"])
                    faites.append(app["nom"])
                    if self.maitrise.permissions_ajoutees(app_id):
                        sans.append(app["nom"])
                except ApiError as ex:
                    if ex.code in ("place", "dossier_interdit", "monde_archive"):
                        task.log(ex.message)
                    ratees.append(app["nom"])
            self._refresh()
            suite = " Sans leur nouvel accès (à lire dans leur fiche) : %s." % ", ".join(sans) if sans else ""
            suite += " Suspendues, elles ont repris : %s." % ", ".join(reprises) if reprises else ""
            if ratees:
                raise ApiError(500, "Échec pour %s%s.%s" % (", ".join(ratees),
                                                           " (%s à jour)" % ", ".join(faites) if faites else "", suite), "docker")
            return "%s à jour.%s" % (", ".join(faites), suite)
        return self.tasks.start("app", "Mise à jour de %d app%s" % (len(ids), "s" if len(ids) > 1 else ""), job,
                                None, "apps:maj")

    def uninstall(self, app_id, supprimer_donnees=False):
        if not RE_ID.match(app_id or "") or app_id not in self._installed():
            raise ApiError(409, "Cette application n'est pas installée sur ce nœud.", "non_installee")
        inst = self._installed()[app_id]
        nom = self.catalog.get(app_id, {}).get("nom", app_id)

        def job(task):
            d = "%s/%s" % (APPS_DIR, app_id)
            self.maitrise.reprendre_avant(task, app_id)
            if self.sys.exists(d + "/compose.yml"):
                self._step(task, self._dc(app_id, "down", "--remove-orphans", "--volumes", timeout=300),
                           "L'arrêt")
            self.sys.remove(d)
            data = inst.get("donnees") or ""
            # garde-fou : on ne supprime qu'un dossier « …/<id> » sous une racine YDZ
            ok_root = data.startswith(DATA_DIR + "/") or re.match(r"^/srv/ydz/[a-z0-9-]+/apps/", data)
            if supprimer_donnees and ok_root and data.endswith("/" + app_id) and ".." not in data:
                self.sys.remove(data)
                task.log("Données supprimées : %s" % data)
            apps = self._installed()
            apps.pop(app_id, None)
            self.state.set("apps", apps)
            self.maitrise.oublier(app_id)             # 1.0.67 : limites, horaire, suspension
            self._refresh()
            return "%s est désinstallée%s." % (nom, "" if supprimer_donnees else " (données conservées)")
        return self.tasks.start("app", "Désinstallation de %s" % nom, job, app_id, "app:" + app_id)

    def logs(self, app_id, lines=200):
        """1.0.67 : 200 lignes au plus, masquées, taille et nombre de lectures bornés (voir maitrise.journal)."""
        return self.maitrise.journal(app_id, lines)

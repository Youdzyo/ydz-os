"""Applications : catalogue déclaratif (apps/<id>/app.json + compose.yml) et
cycle de vie sur un nœud, via Docker Compose.

Le nœud n'exécute QUE les fichiers compose de son propre catalogue (installé
avec YDZ OS) : le hub ne lui envoie que l'identifiant de l'app et les réglages,
validés ici un par un. Aucun YAML ne voyage sur le réseau.
"""
import json
import re
import secrets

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
PLACE_IMAGE_MIN = 10**9                # 1.0.62 : place demandée pour la nouvelle image d'une app : au moins 1 Go…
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


# --- 1.0.62 (B60-09) : dossiers donnés aux apps, vérifiés sur leur chemin RÉEL -------------------------------------
# Un dossier monté dans un conteneur doit, une fois les liens symboliques résolus, rester sur un disque de données :
# sous /srv, /mnt ou /media (ou sous le vrai emplacement de /srv/ydz, si /srv/ydz est lui-même un lien vers un disque),
# et ne jamais mener à l'état du démon ni au dossier du cadre photo. Le contrôle est refait juste avant chaque
# démarrage, redémarrage ou mise à jour lancé par le démon (un lien posé APRÈS l'installation est ainsi refusé), au
# démarrage du démon, puis toutes les 15 minutes (conteneurs relancés par Docker lui-même).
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


def verifier_chemin(nom, cle, v):
    """Contrôle d'un réglage de type chemin (valeur `v`). Lève ApiError(400) avec un message en français."""
    import os as _os
    norm = _os.path.normpath(v)
    # 1.0.15 (F-13) / 1.0.17.1 (A-01) : sous /srv/ydz, sans « . » ni « .. » (« /srv/ydz/.. » monterait tout le disque)
    if v != norm or ".." in v.split("/") or not (norm == RACINE_APPS or norm.startswith(RACINE_APPS + "/")):
        raise ApiError(400, "« %s » doit être un dossier sous /srv/ydz, sans « .. »." % nom, "reglages", cle=cle)
    # 1.0.60 (A60-01) : jamais l'état du démon (/var/lib/ydz, où sont aussi les photos du cadre), ni un dossier qui le
    # contient ou qu'il contient (redit ici même si la règle /srv/ydz l'exclut déjà)
    if _touche_interdit(norm):
        raise ApiError(400, "« %s » : ce dossier appartient à YDZ (état du démon, photos du cadre)." % nom,
                       "reglages", cle=cle)
    from . import photos as _photos
    ancien = _photos.ANCIEN_DOSSIER     # ancien emplacement de développement : jamais monté non plus
    if _sous(norm, ancien):
        raise ApiError(400, "« %s » : ce dossier appartient à YDZ (photos du cadre)." % nom, "reglages", cle=cle)
    # B60-09 : la même règle sur le chemin RÉEL (liens symboliques résolus sur ce qui existe déjà)
    reel = _os.path.realpath(norm)
    if _touche_interdit(reel) or _sous(reel, ancien):
        raise ApiError(400, "« %s » : ce dossier mène à YDZ (état du démon, photos du cadre)." % nom, "reglages", cle=cle)
    # 1.0.62 : et ce chemin réel reste sur un disque de données (pas /etc, /root, /var/run, /opt/ydz…)
    if not any(_sous(reel, r) for r in racines_reelles() if r != "/"):
        raise ApiError(400, "« %s » : ce dossier mène hors des disques de données (lien symbolique vers le système ?)."
                       % nom, "reglages", cle=cle)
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
        if v and s.get("motif") and not re.match(s["motif"], v):
            raise ApiError(400, "« %s » : format invalide. %s" % (nom, s.get("aide", "")), "reglages", cle=k)
        # 1.0.15 (F-13) / 1.0.17.1 (A-01) : un réglage qui sert de chemin monté dans un conteneur doit rester
        # sous /srv/ydz, sans « . » ni « .. » (sinon « /srv/ydz/.. » ou « /srv/.. » monterait tout le disque de
        # l'hôte en lecture-écriture). Le contrôle s'applique à TOUT réglage de type chemin : marqué « chemin »,
        # dont le motif vise un point de montage (/srv /mnt /media), OU dont la valeur est un chemin absolu
        # (hors périphérique /dev, qui a son propre motif précis). On ne se fie plus au seul motif de l'app.
        if v and est_chemin(s, v):
            verifier_chemin(nom, k, v)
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
        # 1.0.62 : contrôle des dossiers montés (refus : alerte une fois par app et par raison)
        self.alerter = None                      # Hub.alerte, posé par le nœud quand il est le hub
        self.refusees = {}                       # app -> raison du dernier refus (en mémoire)
        self._controle_a = None                  # horloge monotone du dernier contrôle de fond

    # --- 1.0.62 : dossiers montés, revérifiés juste avant chaque démarrage --------------------------------------
    def controler_montages(self, app_id, app=None, inst=None, settings=None, data=None):
        """Lève ApiError(409, « dossier_interdit ») si un dossier que le conteneur va monter mène, une fois les liens
        symboliques résolus, hors de sa place : réglage de type chemin hors des disques de données ou vers YDZ, dossier
        de données de l'app (ou un de ses sous-dossiers montés) qui sort de lui-même. Aucune écriture, aucune commande."""
        import os as _os
        app = app or self.catalog.get(app_id) or {}
        inst = inst if inst is not None else (self._installed().get(app_id) or {})
        settings = dict(settings if settings is not None else (inst.get("reglages") or {}))
        data = data or inst.get("donnees") or ""
        nom = app.get("nom", app_id)

        def refus(texte):
            raise ApiError(409, "%s ne démarre pas : %s Corrige ce dossier (ou retire le lien symbolique), puis relance "
                                "l'app." % (nom, texte), "dossier_interdit", app=app_id)
        reels = {}
        for s in app.get("reglages", []):
            v = settings.get(s["cle"])
            if v and est_chemin(s, v):
                try:
                    reels[s["cle"]] = verifier_chemin(s["nom"], s["cle"], v)
                except ApiError as ex:
                    refus("le réglage « %s » %s" % (s["nom"], "mène à un dossier interdit (état de YDZ, photos du cadre "
                                                    "ou hors des disques de données)." if ex.status == 400 else "est refusé."))
        # dossier de données de l'app : …/donnees/<id> (ou /srv/ydz/<disque>/apps/<id>), choisi par le démon lui-même à
        # l'installation. Jamais un lien ; et si un lien se trouve sur son chemin, il doit mener au même endroit (sous
        # l'emplacement des données des apps, ou sur un disque de données). Sans aucun lien, il reste tel qu'installé
        # (une installation d'une version plus ancienne n'est pas cassée).
        if data:
            norm = _os.path.normpath(data)
            parent = _os.path.dirname(norm)
            reel_parent = _os.path.realpath(parent)
            reel = _os.path.realpath(norm)
            if norm != data or reel != _os.path.join(reel_parent, _os.path.basename(norm)):
                refus("son dossier de données est un lien symbolique.")
            if _sous(norm, DATA_DIR):
                if not _sous(reel, _os.path.realpath(DATA_DIR)):
                    refus("son dossier de données mène hors de l'emplacement des données des apps.")
            elif reel != norm and (not any(_sous(reel, r) for r in racines_reelles() if r != "/") or _touche_interdit(reel)):
                refus("son dossier de données mène hors des disques de données.")
            reels["YDZ_DATA"] = reel
        # sous-dossiers montés par le compose (${YDZ_DATA}/config, ${MEDIAS}/films…) : restent dans leur dossier
        compose = self.sys.read("%s/%s/compose.yml" % (APPS_DIR, app_id)) or self.sys.read(
            "%s/%s/compose.yml" % (self.base, app_id)) or ""
        valeurs = dict(settings, YDZ_DATA=data)
        for var, sous in montages_compose(compose):
            base = valeurs.get(var)
            if not base or not sous.strip("/") or var not in reels:
                continue
            reel = _os.path.realpath(_os.path.normpath(base + "/" + sous.lstrip("/")))
            if not _sous(reel, reels[var]):
                refus("le dossier « %s » qu'elle monte est un lien qui sort de %s." % (
                    sous.strip("/")[:60], "ses données" if var == "YDZ_DATA" else "« %s »" % var))
        return True

    def _controler(self, task, app_id, app=None, **k):
        """Contrôle juste avant un `up`/`restart` : un refus va au journal de la tâche, au journal du démon et en alerte."""
        try:
            self.controler_montages(app_id, app, **k)
        except ApiError as ex:
            if task is not None:
                task.log(ex.message)
            self._signaler_refus(app_id, ex.message)
            raise
        self.refusees.pop(app_id, None)

    def _signaler_refus(self, app_id, message):
        print("ydzd : dossiers d'app refusés (%s) : %s" % (app_id, message), flush=True)
        if self.refusees.get(app_id) == message:
            return                                   # même refus déjà signalé : pas de nouvelle alerte
        self.refusees[app_id] = message
        if self.alerter:
            try:
                self.alerter("app", "crit", message, app=app_id)
            except Exception:
                pass

    def controler_installees(self, arreter=True):
        """Démarrage du démon, puis toutes les 15 min : une app installée dont un dossier monté est devenu interdit
        (lien posé après coup, conteneur relancé par Docker lui-même) est arrêtée, avec une alerte. Renvoie les apps
        refusées."""
        refusees = []
        for app_id, inst in sorted(self._installed().items()):
            app = self.catalog.get(app_id)
            if not app:
                continue
            try:
                self.controler_montages(app_id, app, inst)
                self.refusees.pop(app_id, None)
            except ApiError as ex:
                refusees.append(app_id)
                deja = self.refusees.get(app_id) == ex.message
                arretee = False
                if arreter:
                    conteneurs = ((self.collector._slow.get("docker") or {}).get("conteneurs") or []) \
                        if self.collector else []
                    tourne = any(c.get("app") == app_id and c.get("etat") in ("running", "restarting")
                                 for c in conteneurs)
                    if tourne or not deja:
                        try:
                            arretee = self._dc(app_id, "stop", timeout=120).ok
                        except ApiError:
                            arretee = False
                        self._refresh()
                self._signaler_refus(app_id, ex.message + (" Elle a été arrêtée." if arretee and not deja else ""))
        return refusees

    def tick_controle(self, docker_dispo):
        """Appelé par la boucle du nœud (toutes les 2 s) : le contrôle de fond, dès que Docker répond, puis toutes les
        15 min. Coût : quelques appels à realpath par app, aucune commande tant que tout va bien."""
        if not docker_dispo or not self._installed():
            return False
        mono = self.sys.monotonic()
        if self._controle_a is not None and mono - self._controle_a < CONTROLE_FOND_S:
            return False
        self._controle_a = mono

        def controle():
            try:
                self.controler_installees()
            except Exception as ex:
                print("ydzd : contrôle des dossiers d'apps : %r" % ex, flush=True)
        if type(self.sys).__name__ == "System":       # un arrêt d'app peut prendre une minute : jamais dans la boucle
            import threading
            threading.Thread(target=controle, name="ydz-apps-dossiers", daemon=True).start()
        else:
            controle()
        return True

    # --- 1.0.62 : place sur le disque avant une mise à jour d'app ------------------------------------------------
    def place_mise_a_jour(self, ids):
        """(besoin, libre, détail) en octets pour mettre à jour ces apps : l'image neuve arrive à côté de l'ancienne
        (retirée seulement après le redémarrage). Besoin par app : 1,5 × la taille de ses images actuelles, au moins
        1 Go ; 2 Go quand la taille est inconnue. Lève ApiError(507) avant de commencer s'il en manque."""
        from .disque import octets_fr
        besoin, noms = 0, []
        for app_id in ids:
            t = 0
            try:
                images = self.maj.images(app_id)
            except ApiError:
                images = []
            for img in images:
                r = self.sys.run(["docker", "image", "inspect", "--format", "{{.Size}}", img], timeout=20)
                v = (r.out or "").strip() if r.ok else ""
                t += int(v) if v.isdigit() else 0
            besoin += max(PLACE_IMAGE_MIN, int(t * PLACE_IMAGE_MARGE)) if t > 0 else PLACE_IMAGE_INCONNUE
            noms.append(self.catalog.get(app_id, {}).get("nom", app_id))
        besoin += PLACE_PLANCHER
        libre = None
        for chemin in (self._racine_docker(), "/"):
            v = self.sys.statvfs(chemin)
            if v:
                libre = v[1]
                break
        if libre is not None and libre < besoin:
            manque = besoin - libre
            raise ApiError(507, "Pas assez de place pour mettre à jour %s : il faut environ %s libres sur le disque de "
                                "Docker, il y en a %s. Libère au moins %s (Stockage > Libérer de l'espace : images Docker "
                                "inutilisées, vieilles sauvegardes de paquets), puis relance. Rien n'a été touché."
                           % (", ".join(noms), octets_fr(besoin), octets_fr(libre), octets_fr(manque)), "place",
                           besoin=besoin, libre=libre, manque=manque)
        return besoin, libre

    def _racine_docker(self):
        return "/var/lib/docker" if self.sys.exists("/var/lib/docker") else "/"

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

    def _dc(self, app_id, *args, timeout=120):
        d = "%s/%s" % (APPS_DIR, app_id)
        return self.sys.run(self.compose_cmd() + ["-p", "ydz-" + app_id, "--project-directory", d,
                                                  "-f", d + "/compose.yml", "--env-file", d + "/.env"]
                            + list(args), timeout=timeout)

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
            if any(c["etat"] in ("restarting", "dead") for c in cs):
                etat = "erreur"
            regl = inst.get("reglages", {})
            out.append({"id": app_id, "etat": etat, "conteneurs": cs,
                        # 1.0.49 (A49-05) : sans fiche de catalogue, on ne sait plus lesquels sont secrets : tous
                        # masqués sans preuve forte.
                        "reglages": regl if secrets_ok else mask_settings(app, regl) if app
                        else {k: (MASK if v else v) for k, v in (regl or {}).items()},
                        "donnees": inst.get("donnees"), "installe_le": inst.get("installe_le"),
                        "au_catalogue": app is not None, "maj": self.maj.info(app_id)})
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
            self._controler(task, app_id, app, inst={}, settings=settings, data=data)
            self._step(task, self._dc(app_id, "up", "-d", "--remove-orphans", timeout=600), "Le démarrage")
            apps = self._installed()
            apps[app_id] = {"reglages": settings, "donnees": data, "installe_le": int(self.sys.now())}
            self.state.set("apps", apps)
            self._refresh()
            return "%s est installée." % app["nom"]
        return self.tasks.start("app", "Installation de %s" % app["nom"], job, app_id, "app:" + app_id)

    def configure(self, app_id, reglages):
        app = self._app(app_id, installed=True)
        inst = self._installed()[app_id]
        settings = check_settings(app, reglages, inst.get("reglages"))

        def job(task):
            self._write(app, settings, inst["donnees"])
            self._controler(task, app_id, app, inst=inst, settings=settings)       # 1.0.62
            self._step(task, self._dc(app_id, "up", "-d", "--remove-orphans", timeout=600), "Le redémarrage")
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
            self._step(task, self._dc(app_id, *args, timeout=300), title)
            self._refresh()
            return done % app["nom"]
        return self.tasks.start("app", "%s de %s" % (title, app["nom"]), job, app_id, "app:" + app_id)

    def start(self, app_id):
        return self._simple(app_id, "up", "Démarrage", "%s est démarrée.", "up", "-d")

    def stop(self, app_id):
        return self._simple(app_id, "stop", "Arrêt", "%s est arrêtée.", "stop")

    def restart(self, app_id):
        return self._simple(app_id, "restart", "Redémarrage", "%s a redémarré.", "restart")

    def _mettre_a_jour(self, task, app_id, app):
        """pull + up -d (réglages et volumes gardés), puis retrait des anciennes images de cette app."""
        imgs = self.maj.images(app_id)
        avant = {i: self.maj.id_local(i) for i in imgs}
        task.log("Téléchargement de la nouvelle version de %s…" % app["nom"])
        self._step(task, self._dc(app_id, "pull", timeout=PULL_TIMEOUT), "Le téléchargement")
        task.log("Redémarrage de %s…" % app["nom"])
        self._controler(task, app_id, self.catalog.get(app_id))     # 1.0.62 : juste avant de remonter les dossiers
        self._step(task, self._dc(app_id, "up", "-d", "--remove-orphans", timeout=600), "Le redémarrage")
        for img, ancien in avant.items():
            if ancien and ancien != self.maj.id_local(img):
                r = self.sys.run(["docker", "image", "rm", ancien], timeout=60)
                task.log("Ancienne image retirée (%s)" % img if r.ok else "Ancienne image gardée (encore utilisée)")
        self.maj.marquer_a_jour(app_id)

    def update(self, app_id):
        app = self._app(app_id, installed=True)
        self.compose_cmd()
        self.controler_montages(app_id, app)      # 1.0.62 : refus clair AVANT de télécharger quoi que ce soit
        self.place_mise_a_jour([app_id])          # 1.0.62 : et assez de place pour l'image neuve

        def job(task):
            self._mettre_a_jour(task, app_id, app)
            self._refresh()
            return "%s est à jour." % app["nom"]
        return self.tasks.start("app", "Mise à jour de %s" % app["nom"], job, app_id, "app:" + app_id)

    def update_all(self):
        """« Tout mettre à jour » : les apps de ce nœud qui ont une nouvelle version, l'une après l'autre."""
        ids = self.maj.a_mettre_a_jour()
        if not ids:
            raise ApiError(409, "Aucune mise à jour d'app en attente sur ce nœud.", "rien_a_faire")
        self.compose_cmd()
        self.place_mise_a_jour(ids)               # 1.0.62 : la place pour TOUTES, sinon aucune ne commence

        def job(task):
            faites, ratees = [], []
            for app_id in ids:
                app = self.catalog.get(app_id, {"nom": app_id})
                try:
                    self.place_mise_a_jour([app_id])  # 1.0.62 : la place a pu fondre entre-temps : pas commencée
                    self._mettre_a_jour(task, app_id, app)
                    faites.append(app["nom"])
                except ApiError as ex:
                    if ex.code in ("place", "dossier_interdit"):
                        task.log(ex.message)
                    ratees.append(app["nom"])
            self._refresh()
            if ratees:
                raise ApiError(500, "Échec pour %s%s." % (", ".join(ratees),
                                                         " (%s à jour)" % ", ".join(faites) if faites else ""), "docker")
            return "%s à jour." % ", ".join(faites)
        return self.tasks.start("app", "Mise à jour de %d app%s" % (len(ids), "s" if len(ids) > 1 else ""), job,
                                None, "apps:maj")

    def uninstall(self, app_id, supprimer_donnees=False):
        if not RE_ID.match(app_id or "") or app_id not in self._installed():
            raise ApiError(409, "Cette application n'est pas installée sur ce nœud.", "non_installee")
        inst = self._installed()[app_id]
        nom = self.catalog.get(app_id, {}).get("nom", app_id)

        def job(task):
            d = "%s/%s" % (APPS_DIR, app_id)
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
            self._refresh()
            return "%s est désinstallée%s." % (nom, "" if supprimer_donnees else " (données conservées)")
        return self.tasks.start("app", "Désinstallation de %s" % nom, job, app_id, "app:" + app_id)

    def logs(self, app_id, lines=200):
        self._app(app_id, installed=True)
        lines = max(10, min(int(lines), 1000))
        r = self._dc(app_id, "logs", "--no-color", "--tail", str(lines), timeout=20)
        text = r.out if r.ok else (r.err or r.out)
        return {"id": app_id, "lignes": text.splitlines()[-lines:], "ok": r.ok}

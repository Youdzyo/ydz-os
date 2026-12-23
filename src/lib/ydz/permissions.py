"""Ce qu'une app demande à la tour (1.0.67) : lecture EN CLAIR de son fichier compose, par yamlmini.py.

`lire(compose)` -> liste de {"cle", "genre", "niveau", "titre", "detail"} :
  docker         accès à la prise Docker : contrôle total de la tour (même « en lecture seule » : la prise reste une prise) ;
  privilegie     mode privilégié : plus aucune barrière entre l'app et la tour ;
  hote           réseau, processus, communications ou utilisateurs de la tour partagés avec l'app ;
  peripherique   périphériques de la tour (/dev/…) ;
  dossier        dossiers de la tour écrits en dur dans le compose, hors des données de l'app ;
  capacite       droits du noyau ajoutés (cap_add) ;
  securite       protections du système retirées (apparmor, seccomp…) ;
  noyau          réglages du noyau changés (sysctls) ;
  option         clé de compose que YDZ ne connaît pas : signalée telle quelle, jamais ignorée ;
  illisible      le fichier sort de ce que YDZ sait lire : traité comme le cas le plus sensible ;
  port           ports ouverts sur le réseau de la maison (pour information) ;
  choisi         dossier que tu choisis toi-même dans les réglages (pour information).

« Sensible » = tout sauf port et choisi. `ajoutees(avant, apres)` : les permissions sensibles qu'une nouvelle version du
catalogue ajoute à une app installée ; elles demandent une confirmation sous code (voir apps.Apps).

Une clé (« cle ») identifie une permission d'une version à l'autre. Les textes viennent d'ici et du catalogue (livré avec
YDZ), jamais d'un client ; l'interface les échappe quand même.
"""
import hashlib
import posixpath
import re

from . import yamlmini

INFORMATIFS = ("port", "choisi")
ANODINS = ("/etc/localtime", "/etc/timezone")           # l'heure, en lecture seule
# dossiers qui contiennent la prise Docker, ou d'où l'on prend la main sur la tour
PRISE = ("/var/run/docker.sock", "/run/docker.sock")
CONTROLE = ("/", "/etc", "/root", "/home", "/boot", "/usr", "/bin", "/sbin", "/lib", "/opt", "/var", "/var/lib", "/var/lib/docker",
            "/var/lib/ydz", "/run", "/var/run", "/dev", "/proc", "/sys", "/run/systemd", "/run/containerd")
# clés de service sans effet sur l'isolement : tout ce qui n'est ni ici ni analysé plus bas est signalé (« option »)
NEUTRES = {"image", "restart", "environment", "depends_on", "command", "entrypoint", "user", "stop_grace_period", "stop_signal",
           "tty", "stdin_open", "hostname", "domainname", "working_dir", "tmpfs", "shm_size", "read_only", "healthcheck", "labels",
           "networks", "init", "logging", "expose", "container_name", "mem_limit", "mem_reservation", "cpus", "cap_drop",
           "platform", "pull_policy", "dns", "extra_hosts", "ulimits"}
HOTE = {"network_mode": ("Réseau de la tour en direct", "Elle utilise le réseau de la tour sans séparation : elle voit les appareils de la "
                         "maison et ouvre les ports qu'elle veut."),
        "pid": ("Voit les programmes de la tour", "Elle voit (et peut toucher) les programmes qui tournent en dehors d'elle."),
        "ipc": ("Mémoire partagée de la tour", "Elle partage la mémoire des programmes de la tour."),
        "uts": ("Nom de la tour", "Elle partage le nom de machine de la tour."),
        "userns_mode": ("Utilisateurs de la tour", "Ses comptes sont ceux de la tour, sans séparation."),
        "cgroup": ("Groupes de contrôle de la tour", "Elle voit les groupes de contrôle de la tour.")}
CAPACITES = {"NET_ADMIN": "régler le réseau", "SYS_ADMIN": "administrer le système", "SYS_MODULE": "charger des modules du noyau",
             "SYS_PTRACE": "observer d'autres programmes", "NET_RAW": "fabriquer des paquets réseau", "SYS_TIME": "changer l'heure",
             "DAC_READ_SEARCH": "lire tous les fichiers", "SYS_RAWIO": "accéder au matériel", "ALL": "tous les droits du noyau"}
CRITIQUES = {"SYS_ADMIN", "SYS_MODULE", "SYS_PTRACE", "SYS_RAWIO", "DAC_READ_SEARCH", "ALL"}
SECURITE = {"apparmor": "protection AppArmor", "seccomp": "filtre des appels au noyau (seccomp)", "label": "étiquettes de sécurité",
            "systempaths": "fichiers sensibles du noyau"}
RE_VAR = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)(?::?[-?+][^}]*)?\}")


class _Lecture:
    def __init__(self):
        self.p = {}

    def ajouter(self, cle, genre, niveau, titre, detail=""):
        cle = str(cle)[:160]
        if cle not in self.p:
            self.p[cle] = {"cle": cle, "genre": genre, "niveau": niveau, "titre": str(titre)[:120], "detail": str(detail)[:300]}

    # --- dossiers et périphériques -------------------------------------------------------------------
    def montage(self, src, mode, volumes=None):
        """Un dossier `src` de la tour donné à l'app ; `mode` : options (« ro », « ro,rslave »…)."""
        src = str(src or "").strip()
        ro = "ro" in str(mode or "").split(",")
        v = RE_VAR.match(src)
        if v:
            if ".." in src[v.end():].split("/") or v.group(0) != "${%s}" % v.group(1):
                self.ajouter("dossier:" + src, "dossier", "crit", "Dossier de la tour indéterminé", src)
            elif v.group(1) != "YDZ_DATA":
                self.ajouter("choisi:" + v.group(1), "choisi", "info", "Un dossier que tu choisis",
                             "Tu le règles à l'installation (sous /srv/ydz)%s." % (", en lecture seule" if ro else ""))
            return
        if not src or not (src[0] in "/.~" or "$" in src):
            d = (volumes or {}).get(src)                # volume nommé : anodin, sauf s'il désigne un dossier de la tour
            opts = d.get("driver_opts") if isinstance(d, dict) else None
            if isinstance(opts, dict) and opts.get("device"):
                self.montage(opts["device"], opts.get("o"))
            elif isinstance(d, dict) and (d.get("driver") not in (None, "", "local") or d.get("external")):
                self.ajouter("option:volume:" + src, "option", "warn", "Volume particulier", src)
            return
        n = posixpath.normpath(src)
        n = n[1:] if n.startswith("//") else n
        if n in ANODINS and ro:
            return
        if n in PRISE or n.endswith("/docker.sock"):
            self.ajouter("docker", "docker", "crit", "Accès à la prise Docker : contrôle total de la tour",
                         "Elle peut créer, modifier et effacer n'importe quel conteneur, et par là prendre la main sur toute la tour. "
                         "Installe-la seulement si tu lui fais entièrement confiance.")
            return
        if n.startswith("/dev/") and n not in ("/dev/shm",):
            self.peripherique(n)
            return
        grave = n in CONTROLE or n.startswith("/var/lib/ydz") or n[:1] != "/" or (not ro and n.startswith(("/etc/", "/run/", "/var/run/", "/proc/", "/sys/")))
        quoi = "Toute la tour" if n == "/" else "Dossier de la tour : %s" % n
        self.ajouter("dossier:%s:%s" % (n, "ro" if ro else "rw"), "dossier", "crit" if grave else "warn", quoi,
                     ("Elle peut lire ce qu'il contient, sans le modifier." if ro else "Elle peut lire ET modifier ce qu'il contient."))

    def peripherique(self, src):
        src = str(src or "").strip()
        v = RE_VAR.match(src)
        nom = "celui que tu indiques dans les réglages" if v else src
        self.ajouter("peripherique:" + src, "peripherique", "warn", "Accès à un périphérique branché", nom)

    # --- un service ----------------------------------------------------------------------------------
    def service(self, s, volumes):
        if not isinstance(s, dict):
            raise yamlmini.ErreurYaml("service invalide")
        for k, v in s.items():
            if k in NEUTRES:
                continue
            if k == "privileged":
                if str(v).lower() not in ("false", "no", "off"):
                    self.ajouter("privilegie", "privilegie", "crit", "Mode privilégié : plus aucune barrière",
                                 "Elle a les mêmes pouvoirs que l'administrateur de la tour.")
            elif k in HOTE:
                if str(v) == "host":
                    self.ajouter("hote:" + k, "hote", "warn" if k == "network_mode" else "crit", *HOTE[k])
                elif "$" in str(v) or not re.fullmatch(r"(?:private|bridge|none|shareable|service:[\w.-]+|container:ydz-[\w.-]+)", str(v)):
                    self.ajouter("option:%s:%s" % (k, v), "option", "warn", "Réglage inhabituel", "%s: %s" % (k, v))
            elif k == "volumes":
                for m in self._liste(v):
                    if isinstance(m, dict):
                        t = m.get("type", "volume")
                        if t == "tmpfs":
                            continue
                        self.montage(m.get("source") or m.get("src"), "ro" if str(m.get("read_only", "")).lower() == "true" else "", volumes)
                    else:
                        src, mode = self._court(m)
                        if src is not None:
                            self.montage(src, mode, volumes)
            elif k == "devices":
                for d in self._liste(v):
                    self.peripherique(d.get("source") if isinstance(d, dict) else RE_VAR.match(d).group(0) if RE_VAR.match(d) else d.split(":")[0])
            elif k in ("device_cgroup_rules", "gpus", "runtime", "group_add", "device_requests"):
                self.ajouter("peripherique:" + k, "peripherique", "warn", "Accès au matériel de la tour", "%s: %s" % (k, v))
            elif k == "cap_add":
                for c in self._liste(v):
                    c = str(c).upper()
                    c = c[4:] if c.startswith("CAP_") else c
                    self.ajouter("capacite:" + c, "capacite", "crit" if c in CRITIQUES else "warn", "Droit du noyau ajouté : %s" % c,
                                 "Elle peut %s." % CAPACITES[c] if c in CAPACITES and c != "ALL" else CAPACITES.get(c, ""))
            elif k == "security_opt":
                for o in self._liste(v):
                    o = str(o).replace("=", ":", 1)
                    if o in ("no-new-privileges", "no-new-privileges:true"):
                        continue
                    self.ajouter("securite:" + o, "securite", "warn", "Protection retirée ou changée",
                                 "%s (%s)" % (SECURITE.get(o.split(":")[0], "sécurité du conteneur"), o))
            elif k == "sysctls":
                for x in (["%s=%s" % i for i in v.items()] if isinstance(v, dict) else self._liste(v)):
                    self.ajouter("noyau:" + str(x), "noyau", "warn", "Réglage du noyau changé (pour elle seule)", x)
            elif k == "ports":
                for x in self._liste(v):
                    self.port(x)
            elif k in ("configs", "secrets"):
                continue                                  # contenu au niveau du document : vu dans document()
            elif k == "deploy":
                res = (v.get("resources") or {}) if isinstance(v, dict) else {}
                if not isinstance(v, dict) or not isinstance(res, dict) or set(v) - {"resources", "replicas"}:
                    self.ajouter("option:deploy", "option", "warn", "Réglage inhabituel", "deploy")
                if "devices" in str(res):
                    self.ajouter("peripherique:deploy", "peripherique", "warn", "Accès au matériel de la tour", "deploy.resources")
            else:                                          # env_file, extends, build, volumes_from, cgroup_parent… : jamais au catalogue
                self.ajouter("option:" + k, "option", "warn", "Réglage inhabituel", k)

    @staticmethod
    def _liste(v):
        if v in ("", None):
            return []
        if not isinstance(v, list):
            raise yamlmini.ErreurYaml("liste attendue")
        return v

    @staticmethod
    def _court(m):
        """« source:cible[:options] » -> (source, options) ; (None, "") pour un volume anonyme."""
        v = RE_VAR.match(m)
        debut = v.end() if v else 0
        reste = m[debut:].split(":")
        if len(reste) == 1:
            return None, ""
        if len(reste) > 3:
            raise yamlmini.ErreurYaml("montage illisible")
        return m[:debut] + reste[0], reste[2] if len(reste) > 2 else ""

    def port(self, x):
        if isinstance(x, dict):
            pub, proto, ip = str(x.get("published", "")), x.get("protocol", "tcp"), x.get("host_ip", "")
        else:
            corps, _, proto = str(x).partition("/")
            morceaux = corps.rsplit(":", 2)
            pub = morceaux[-2] if len(morceaux) > 1 else ""
            ip = morceaux[0] if len(morceaux) > 2 else ""
            proto = proto or "tcp"
        if pub:
            local = ip.startswith("127.")
            self.ajouter("port:%s%s/%s" % ("local:" if local else "", pub, proto), "port", "info", "Port %s%s" % (pub, "" if proto == "tcp" else " (%s)" % proto),
                         "Ouvert pour la tour seulement." if local else "Ouvert sur le réseau de la maison.")

    def document(self, doc):
        if not isinstance(doc, dict) or not isinstance(doc.get("services"), dict) or not doc["services"]:
            raise yamlmini.ErreurYaml("aucun service")
        volumes = doc.get("volumes") if isinstance(doc.get("volumes"), dict) else {}
        for k, v in doc.items():
            if k in ("services", "volumes", "version", "name"):
                continue
            if k == "networks":
                for nom, r in (v.items() if isinstance(v, dict) else ()):
                    if isinstance(r, dict) and (r.get("external") or r.get("driver") not in (None, "", "bridge") or r.get("name") == "host"):
                        self.ajouter("option:reseau:" + nom, "option", "warn", "Réseau particulier", nom)
            elif k in ("configs", "secrets"):
                for nom, r in (v.items() if isinstance(v, dict) else ()):
                    if isinstance(r, dict) and set(r) - {"content", "name", "environment"}:
                        self.montage(r.get("file") or "./?", "ro")
            else:
                self.ajouter("option:" + k, "option", "warn", "Réglage inhabituel", k)
        for s in doc["services"].values():
            self.service(s, volumes)


ORDRE = {"crit": 0, "warn": 1, "info": 2}


def lire(compose):
    """Les permissions d'un compose, les plus sensibles d'abord."""
    l = _Lecture()
    try:
        l.document(yamlmini.lire(compose))
    except (yamlmini.ErreurYaml, RecursionError, AttributeError, TypeError, ValueError):
        l.p = {}
        l.ajouter("illisible", "illisible", "crit", "Permissions illisibles",
                  "YDZ ne sait pas lire ce que cette app demande : considère qu'elle demande tout.")
    return sorted(l.p.values(), key=lambda p: ORDRE[p["niveau"]])


def services(compose):
    """{nom du service: dict} d'un compose, ou {} s'il est illisible."""
    try:
        d = yamlmini.lire(compose)
        s = d.get("services") if isinstance(d, dict) else None
        return {k: v for k, v in s.items() if isinstance(v, dict)} if isinstance(s, dict) else {}
    except (yamlmini.ErreurYaml, RecursionError):
        return {}


def sensibles(perms):
    return [p for p in perms if p["genre"] not in INFORMATIFS]


def ajoutees(avant, apres):
    """Permissions sensibles de `apres` que `avant` (deux listes de lire()) n'avait pas. Passer de « lecture et écriture »
    à « lecture seule » n'est pas un ajout."""
    vues = {p["cle"] for p in avant}
    vues |= {c[:-3] + ":ro" for c in vues if c.startswith("dossier:") and c.endswith(":rw")}
    return [p for p in sensibles(apres) if p["cle"] not in vues]


def signature(perms):
    """Empreinte courte d'une liste de permissions : la confirmation ne vaut que pour la liste affichée."""
    return hashlib.sha256("\n".join(sorted(p["cle"] for p in perms)).encode("utf-8")).hexdigest()[:12]

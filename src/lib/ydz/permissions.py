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
  choisi         dossier que tu choisis toi-même dans les réglages (pour information) ;
  protection     protection que l'app s'impose (droits retirés, lecture seule, compte ordinaire) : pour information, mais
                 son RETRAIT par une nouvelle version compte comme une permission ajoutée (A67-04).

« Sensible » = tout sauf port, choisi et protection. `ajoutees(avant, apres)` : les permissions sensibles qu'une nouvelle version du
catalogue ajoute à une app installée ; elles demandent une confirmation sous code (voir apps.Apps).

Une clé (« cle ») identifie une permission d'une version à l'autre. Les textes viennent d'ici et du catalogue (livré avec
YDZ), jamais d'un client ; l'interface les échappe quand même.
"""
import hashlib
import posixpath
import re

from . import yamlmini

INFORMATIFS = ("port", "choisi", "protection")
PROJET = "/var/lib/ydz/apps/<app>"      # dossier du projet : là où Compose résout une source relative (dans l'état de YDZ)
ANODINS = ("/etc/localtime", "/etc/timezone")           # l'heure, en lecture seule
# dossiers qui contiennent la prise Docker, ou d'où l'on prend la main sur la tour
RE_PRISE = re.compile(r"/(?:docker|containerd|podman|crio|dockershim)\.sock$")
CONTROLE = ("/", "/etc", "/root", "/home", "/boot", "/usr", "/bin", "/sbin", "/lib", "/opt", "/var", "/var/lib", "/var/lib/docker",
            "/var/lib/ydz", "/run", "/var/run", "/dev", "/proc", "/sys", "/run/systemd", "/run/containerd")
# clés de service sans effet sur l'isolement : tout ce qui n'est ni ici ni analysé plus bas est signalé (« option »)
NEUTRES = {"image", "restart", "environment", "depends_on", "command", "entrypoint", "user", "stop_grace_period", "stop_signal",
           "tty", "stdin_open", "hostname", "domainname", "working_dir", "tmpfs", "shm_size", "read_only", "healthcheck", "labels",
           "networks", "init", "logging", "expose", "container_name", "mem_limit", "mem_reservation", "cpus", "cap_drop",
           "platform", "pull_policy", "dns", "extra_hosts", "ulimits",
           # A67-03 : clés qui restreignent l'app ou n'ouvrent rien
           "pids_limit", "memswap_limit", "mem_swappiness", "cpu_shares", "cpu_quota", "cpu_period", "cpuset", "cpu_count",
           "cpu_percent", "oom_score_adj", "profiles", "annotations", "attach", "dns_search", "dns_opt", "scale"}
DEPLOY_NEUTRES = {"resources", "replicas", "restart_policy", "mode", "labels", "update_config", "rollback_config"}
MONTAGE_CLES = {"type", "source", "target", "read_only", "consistency", "bind", "volume", "tmpfs"}
BIND_CLES = {"propagation", "create_host_path", "selinux", "recursive"}
RE_NOM_VOLUME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
RE_PORT_SERIE = re.compile(r"/dev/(?:tty|serial/)[\w./-]*")
RACINE = ("", "0", "root", "0:0", "root:root", "0:root", "root:0")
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
        self.p, self.services = {}, set()

    def ajouter(self, cle, genre, niveau, titre, detail=""):
        cle = str(cle)[:160]
        if cle not in self.p:
            self.p[cle] = {"cle": cle, "genre": genre, "niveau": niveau, "titre": str(titre)[:120], "detail": str(detail)[:300]}

    # --- dossiers et périphériques -------------------------------------------------------------------
    def prise(self):
        self.ajouter("docker", "docker", "crit", "Accès à la prise Docker : contrôle total de la tour",
                     "Elle peut créer, modifier et effacer n'importe quel conteneur, et par là prendre la main sur toute la tour. "
                     "Installe-la seulement si tu lui fais entièrement confiance.")

    def montage(self, src, mode, volumes=None, cible="", bind=False):
        """Un dossier `src` de la tour donné à l'app ; `mode` : options (« ro », « ro,rslave »…) ; `bind` : forme longue, la
        source est TOUJOURS un chemin (relative : depuis le dossier du projet, dans l'état de YDZ)."""
        src = str(src or "").strip()
        options = str(mode or "").split(",")
        ro = "ro" in options
        if RE_PRISE.search(posixpath.normpath(str(cible or "").strip() or "/")):      # A67-04 : quelle que soit la source
            self.prise()
        if {"shared", "rshared"} & set(options):
            self.ajouter("option:propagation", "option", "warn", "Réglage inhabituel", "Ses montages se répercutent sur la tour (shared).")
        if src.replace("$$", "").count("$") > 1:          # deux variables : la seconde peut mener n'importe où
            self.ajouter("dossier:" + src, "dossier", "crit", "Dossier de la tour indéterminé", src)
            return
        v = RE_VAR.match(src)
        if v:
            if ".." in src[v.end():].split("/") or v.group(0) != "${%s}" % v.group(1):
                self.ajouter("dossier:" + src, "dossier", "crit", "Dossier de la tour indéterminé", src)
            elif v.group(1) != "YDZ_DATA":
                self.ajouter("choisi:" + v.group(1), "choisi", "info", "Un dossier que tu choisis",
                             "Tu le règles à l'installation (sous /srv/ydz)%s." % (", en lecture seule" if ro else ""))
            return
        if bind:
            if not src:
                raise yamlmini.ErreurYaml("montage sans source")
            if src[0] not in "/~" and "$" not in src:
                src = posixpath.normpath(PROJET + "/" + src)
        elif not src or not (src[0] in "/.~" or "$" in src):
            if src and not RE_NOM_VOLUME.fullmatch(src):
                raise yamlmini.ErreurYaml("nom de volume illisible")
            d = (volumes or {}).get(src)                # volume nommé : anodin, sauf s'il désigne un dossier de la tour
            opts = d.get("driver_opts") if isinstance(d, dict) else None
            if d not in (None, "") and not isinstance(d, dict):
                raise yamlmini.ErreurYaml("volume illisible")
            if opts not in (None, "") and not isinstance(opts, dict):
                raise yamlmini.ErreurYaml("volume illisible")
            if isinstance(opts, dict) and (opts.get("device") or opts.get("o")):
                dev = str(opts.get("device") or "")
                if dev.startswith("/") and "$" not in dev:
                    self.montage(dev, opts.get("o"))
                else:                                      # variable, dossier relatif, partage réseau : indéterminé
                    self.ajouter("dossier:" + (dev or src), "dossier", "crit", "Dossier de la tour indéterminé", dev or str(opts.get("o")))
            elif isinstance(d, dict) and (d.get("driver") not in (None, "", "local") or d.get("external")):
                self.ajouter("option:volume:" + src, "option", "warn", "Volume particulier", src)
            return
        n = posixpath.normpath(src)
        n = n[1:] if n.startswith("//") else n
        if n in ANODINS and ro:
            return
        if RE_PRISE.search(n):
            self.prise()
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
        if v:                                             # A67-03 : une clé USB par défaut ne change pas la permission
            defaut = re.fullmatch(r"\$\{\w+:?-([^}]*)\}", v.group(0))
            if defaut is None or RE_PORT_SERIE.fullmatch(defaut.group(1)) and ".." not in defaut.group(1):
                src = "${%s}" % v.group(1)
        self.ajouter("peripherique:" + src, "peripherique", "warn", "Accès à un périphérique branché", nom)

    # --- un service ----------------------------------------------------------------------------------
    def service(self, nom, s, volumes, services):
        if not isinstance(s, dict):
            raise yamlmini.ErreurYaml("service invalide")
        self.protections(nom, s)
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
                elif str(v) in ("private", "bridge", "none", "shareable") or str(v).startswith("service:") and str(v)[8:] in services:
                    continue
                elif str(v).startswith(("container:", "service:")):      # A67-04 : chez une AUTRE app que la sienne
                    self.ajouter("hote:%s:%s" % (k, v), "hote", "crit", "Entre chez une autre app", "%s: %s" % (k, v))
                else:
                    self.ajouter("option:%s:%s" % (k, v), "option", "warn", "Réglage inhabituel", "%s: %s" % (k, v))
            elif k == "volumes":
                for m in self._liste(v):
                    if isinstance(m, dict):
                        self.montage_long(m, volumes)
                    else:
                        src, cible, mode = self._court(m)
                        if src is not None:
                            self.montage(src, mode, volumes, cible)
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
                if not isinstance(v, dict) or not isinstance(res, dict) or set(v) - DEPLOY_NEUTRES:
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
        """« source:cible[:options] » -> (source, cible, options) ; (None, "", "") pour un volume anonyme."""
        v = RE_VAR.match(m)
        debut = v.end() if v else 0
        reste = m[debut:].split(":")
        if len(reste) == 1:
            return None, "", ""
        if len(reste) > 3:
            raise yamlmini.ErreurYaml("montage illisible")
        return m[:debut] + reste[0], reste[1], reste[2] if len(reste) > 2 else ""

    def montage_long(self, m, volumes):
        """Montage en forme longue (A67-02) : seules les clés connues, et un `bind` est un dossier de la tour quelle que soit sa
        source."""
        t = m.get("type")
        if set(m) - MONTAGE_CLES or t not in ("bind", "volume", "tmpfs") or any(not isinstance(m.get(k, ""), str) for k in ("source", "target", "read_only", "consistency")):
            raise yamlmini.ErreurYaml("montage illisible")
        if t == "tmpfs":
            return
        ro = str(m.get("read_only", "")).lower()
        if ro not in ("", "true", "false"):
            ro = ""                                        # variable, « yes »… : compté comme « lecture et écriture »
        b = m.get("bind", "")
        if b and (not isinstance(b, dict) or set(b) - BIND_CLES):
            raise yamlmini.ErreurYaml("montage illisible")
        mode = ("ro," if ro == "true" else "") + str(b.get("propagation", "") if b else "")
        if t == "volume" and not m.get("source"):
            return
        self.montage(m.get("source"), mode, volumes, m.get("target"), bind=t == "bind")

    def protections(self, nom, s):
        """Ce que l'app s'interdit elle-même. Affiché pour information ; ajoutees() en signale le retrait."""
        def p(cle, titre, detail=""):
            self.ajouter("protection:%s:%s" % (nom, cle), "protection", "info", titre, detail)
        for c in self._liste(s.get("cap_drop")):
            c = str(c).upper()
            c = c[4:] if c.startswith("CAP_") else c
            p("cap_drop:" + c, "Se retire tous les droits du noyau" if c == "ALL" else "Se retire un droit du noyau", c)
        if str(s.get("read_only", "")).lower() == "true":
            p("read_only", "Ne peut pas modifier ses propres programmes")
        if str(s.get("user", "")).strip() not in RACINE:
            p("user", "Ne tourne pas en administrateur", "compte %s" % s["user"])
        if any(str(o).replace("=", ":", 1) in ("no-new-privileges", "no-new-privileges:true") for o in self._liste(s.get("security_opt"))):
            p("no-new-privileges", "Ne peut pas gagner de droits en cours de route")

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
                        self.montage(r.get("file") or "./?", "ro", bind=True)
            else:
                self.ajouter("option:" + k, "option", "warn", "Réglage inhabituel", k)
        self.services = set(doc["services"])
        for nom, s in doc["services"].items():
            self.service(nom, s, volumes, self.services)


class Permissions(list):
    """Liste de permissions, avec les services du compose lu (pour juger le retrait d'une protection)."""
    services = frozenset()


ORDRE = {"crit": 0, "warn": 1, "info": 2}


def lire(compose):
    """Les permissions d'un compose, les plus sensibles d'abord."""
    l = _Lecture()
    try:
        l.document(yamlmini.lire(compose))
    except (yamlmini.ErreurYaml, RecursionError, AttributeError, TypeError, ValueError):
        l.p, l.services = {}, set()
        l.ajouter("illisible", "illisible", "crit", "Permissions illisibles",
                  "YDZ ne sait pas lire ce que cette app demande : considère qu'elle demande tout.")
    out = Permissions(sorted(l.p.values(), key=lambda p: ORDRE[p["niveau"]]))
    out.services = frozenset(l.services)
    return out


def illisible(perms):
    return any(p["genre"] == "illisible" for p in perms)


def variables_montees(compose):
    """Réglages qui servent de source à un montage ou à un périphérique : leur valeur ne contient jamais « .. »."""
    out = set()
    for s in services(compose).values():
        for k in ("volumes", "devices"):
            for m in s.get(k) if isinstance(s.get(k), list) else []:
                src = m.get("source") if isinstance(m, dict) else m
                out |= set(re.findall(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)", str(src or "")))
    return out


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
    à « lecture seule » n'est pas un ajout. Une protection abandonnée en est un ; un fichier illisible, toujours."""
    vues = {p["cle"] for p in avant}
    vues |= {c[:-3] + ":ro" for c in vues if c.startswith("dossier:") and c.endswith(":rw")}
    out = [p for p in sensibles(apres) if p["cle"] not in vues or p["genre"] == "illisible"]
    ici = {p["cle"] for p in apres}
    for p in avant:
        if p["genre"] == "protection" and p["cle"] not in ici and not illisible(apres):
            service = p["cle"].split(":")[1]
            if service not in getattr(apres, "services", (service,)) or ("cap_drop:" in p["cle"] and "protection:%s:cap_drop:ALL" % service in ici):
                continue                                  # service disparu, ou protection remplacée par une plus large
            out.append({"cle": "retrait:" + p["cle"][11:], "genre": "securite", "niveau": "warn", "titre": "Protection abandonnée",
                        "detail": "Avant : « %s »%s." % (p["titre"], " (%s)" % p["detail"] if p["detail"] else "")})
    return out


def signature(perms):
    """Empreinte courte d'une liste de permissions : la confirmation ne vaut que pour la liste affichée."""
    return hashlib.sha256("\n".join(sorted(p["cle"] for p in perms)).encode("utf-8")).hexdigest()[:12]

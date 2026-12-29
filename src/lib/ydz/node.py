"""Le nœud YDZ : boucle de mesure, badge, et toutes les routes de l'API.

Niveaux d'accès d'une route :
  libre   lecture pour tout le réseau local ;
  action  écran local (127.0.0.1) OU session PIN (hub) OU ordre signé du hub ;
  agent   écran/CLI local OU ordre signé du hub (routes internes /api/agent/…) ;
  invite  1.0.73 : une session d'INVITÉ (codes_invites.py), et elle seule. Son jeton n'ouvre aucun autre niveau.

1.0.45 (audit P-01) — « preuve forte ». Le compte de l'écran (ydz-kiosk) n'est pas root : la confiance locale
seule ne doit jamais suffire à faire exécuter du code choisi par l'appelant en root, ni à changer ce qui le sera.
Les quelques actions concernées (voir exiger_preuve_forte) demandent EN PLUS une session ouverte par le code PIN
— le même mécanisme que pour l'accès à distance, avec la même limitation des essais — ou la CLI root (jeton
maître). L'installation OTA officielle n'en fait pas partie : sa source, son contenu et son empreinte ne
dépendent pas de l'appelant (dépôt lu dans /etc/ydz/ydz.conf, index HTTPS, SHA-256 de l'index).
"""
import ipaddress
import re
import threading
from urllib.parse import quote

from . import auth as authmod
from . import config, diag, journee
from .apps import Apps, mask_settings
from .badge import BadgeLink
from .connexions import infos as infos_connexion
from .core import ApiError, Events, Tasks
from .disque import DisqueSysteme
from .fan import MODES
from .hub import Hub
from .journee import empreinte
from .metrics import Collector
from .processus import Processeur
from .sante import Sante
from .services import Updates
from .storage import Storage

ROUTES = []


def route(method, pattern, acces="libre", hub=False):
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), acces, hub, fn))
        return fn
    return deco


def preuve_forte(node, ctx, activite=True):
    """Vrai si l'appelant a prouvé plus que « je suis l'écran local » :
      - ctx « interne » : appel du démon à lui-même (Hub.agent -> dispatch_local), APRÈS que la route du hub a
        elle-même exigé la preuve ; jamais posé par une requête HTTP (server._ctx construit le dict à la main) ;
      - ctx « racine » : jeton maître (root seul) présenté depuis 127.0.0.1, sans relais ;
      - ordre signé du hub, sur un nœud qui n'est pas le hub (le hub a exigé la preuve avant de signer) ;
      - session PIN valide sur le hub (une action repousse le verrou d'inactivité, comme pour « action »)."""
    if ctx.get("interne") or ctx.get("racine"):
        return True
    if not node.hub:
        return bool(ctx.get("sig"))
    return node.hub.auth.valid(ctx.get("token"), activite=activite and not ctx.get("sans_geste"))   # B73-03 : une lecture ne repousse rien


def refus_preuve_forte(node, quoi):
    """(statut HTTP, corps) du refus. Le code « pin_requis » fait ouvrir le pavé PIN par l'interface."""
    if not node.hub:
        return 401, {"erreur": "Accès refusé : %s demande un ordre signé du hub." % quoi, "code": "signature"}
    if not node.hub.auth.pin_set:
        return 403, {"erreur": "Pour %s, choisis d'abord un code PIN (Réglages > Code PIN) : cette action le "
                               "demande même sur l'écran de la tour." % quoi, "code": "pin_non_defini",
                     "preuve_forte": True}
    return 401, {"erreur": "Code PIN demandé pour %s : cette action touche à ce qui tourne en administrateur "
                           "sur la tour, l'écran seul ne suffit pas." % quoi, "code": "pin_requis",
                 "preuve_forte": True}


def exiger_preuve_forte(node, ctx, quoi):
    if not preuve_forte(node, ctx):
        code, corps = refus_preuve_forte(node, quoi)
        extra = {k: v for k, v in corps.items() if k not in ("erreur", "code")}
        raise ApiError(code, corps["erreur"], corps["code"], **extra)


def exiger_preuve_forte_si_pin(node, ctx, quoi):
    """1.0.50 : comme exiger_preuve_forte, mais tant qu'aucun code PIN n'est choisi (premier démarrage, la tour
    n'est peut-être reliée à rien), l'action reste libre : il n'y a encore rien à protéger, et sans Wi-Fi on ne
    pourrait même pas ouvrir l'interface depuis un téléphone pour choisir le code."""
    if node.hub and not node.hub.auth.pin_set:
        return
    exiger_preuve_forte(node, ctx, quoi)


RE_JAMAIS_PAIR = re.compile(r"/api/(agents|scene|labo|pieces|sondes|bilan|connexions|confirmations|codes-invites|configuration|invite|favoris|apparence|playlists|accueil)(/|$)")   # A72-01, 1.0.73, 1.0.74, 1.0.75

# Apps dont l'installation ou les réglages peuvent mener à du code en root sur l'hôte.
# 1.0.45 (A45-01) : on ne se fie plus aux seuls drapeaux « socket Docker » et « droits étendus » : est concernée
# toute app dont le compose sort de ses propres données (apps.touche_hote : réseau de l'hôte, périphérique,
# montage d'un chemin de l'hôte comme le bus système…). Une app inconnue du catalogue est traitée comme telle.
def app_donne_root(app):
    if not app:
        return True
    return bool(app.get("hote", True))


def nettoyer_nom(nom):
    """Un nom d'app pour un message d'erreur : court, sans caractère de contrôle."""
    return re.sub(r"[\x00-\x1f\x7f]", "", str(nom))[:40]


class Req:
    def __init__(self, params, query, body, ctx):
        self.p, self.q, self.b, self.ctx = params, query, body, ctx

    def str(self, key, default=None):
        v = self.b.get(key, default)
        if v is not None and not isinstance(v, str):
            raise ApiError(400, "Champ « %s » invalide." % key, "champ")
        return v


class Node:
    def __init__(self, sys, conf, base, sync_tasks=False, net_only=False):
        self.sys, self.conf, self.base = sys, conf, base
        self.name = sys.hostname()
        self.state = config.State(sys)
        self.role = config.choisir_role(conf, self.name, self.state)
        conf.vals["role"] = self.role     # métriques, CLI : même rôle partout, même après un renommage
        self.net_only = net_only          # --sim-reseau : 127.0.0.1 traité comme le réseau
        self.local = authmod.LocalToken(sys)
        if self.local.renouvele and getattr(sys, "spawn", None):
            # 1.0.45 : jeton maître tiré à nouveau (séparation écran/root) -> le cookie du kiosque a changé ;
            # l'écran se relance pour en obtenir un neuf (sinon il passerait en « mode réseau »).
            sys.spawn(["systemctl", "--no-block", "try-restart", "ydz-kiosk.service"])
        self.rejeu = authmod.AntiRejeu()  # 1.0.15 : nonces déjà vus (anti-rejeu des ordres signés)
        self.demarre = sys.now()          # 1.0.49 (G1-12) : aucune signature d'avant ce démarrage (cache vidé)
        self.events = Events()
        self.tasks = Tasks(sys, self.name, self._task_changed, sync=sync_tasks)
        self.collector = Collector(sys, conf)
        self.badge = BadgeLink(sys, conf, self.state)
        self.apps = Apps(sys, self.state, self.tasks, base + "/apps", self.collector)
        self.storage = Storage(sys, self.state, self.tasks)
        self.disque = DisqueSysteme(sys, self.state, self.tasks, self.apps)   # 1.0.21 : disque système
        self.updates = Updates(sys, conf, self.state, self.tasks, base)
        # 1.0.62 : « Qui utilise le processeur » (calculé seulement à la demande : GET /api/processus)
        self.processeur = Processeur(sys, lambda: self.collector.ids,
                                     lambda app: (self.apps.catalog.get(app) or {}).get("nom", app),
                                     self.collector.cores)
        self.sante = Sante(self)          # 1.0.66 : diagnostic, alimentation, stockage, intégrité, fiche matériel
        self.halting = None
        self.lock = threading.Lock()
        self.hub = Hub(self) if self.role == "forge" else None
        if self.hub:
            self.apps.alerter = self.hub.alerte   # 1.0.62 : dossier d'app refusé au démarrage -> alerte
        self._raw = self.collector.collect()
        self.stop = threading.Event()

    # --- boucle -------------------------------------------------------------
    def status(self):
        st = dict(self._raw)
        st["heure"] = int(self.sys.now())      # horloge fraîche : le hub signe ses ordres avec
        st["badge"] = self.badge.status()
        st["appaire"] = bool(self.state.get("cle_tour"))
        st["apps"] = self.apps.list(st["docker"]["conteneurs"])
        st["taches"] = self.tasks.list()[:8]
        try:
            st["sante"] = self.sante.resume()      # 1.0.66 : courant, disques, intégrité (petit, sans commande)
        except Exception:
            st["sante"] = None
        avis = self.apps.maitrise.avis_publics()       # 1.0.67 : le hub en fait des alertes, une fois chacun
        if avis:
            st["apps_avis"] = avis
        if self.halting:
            st["etat"] = "halt"
        return st

    def tick(self):
        self._raw = self.collector.collect()
        try:
            self.sante.alimentation.observer(self._raw.get("throttle"))      # 1.0.66 : épisodes de manque de courant
        except Exception:
            pass
        try:                              # 1.0.62 : dossiers des apps revérifiés (démarrage du démon, puis toutes les 15 min)
            self.apps.tick_controle(bool((self._raw.get("docker") or {}).get("dispo")))
        except Exception:
            pass
        try:                              # 1.0.67 : suspensions, horaires, mesures des apps (commandes dans un fil ou une tâche)
            self.apps.maitrise.tick(bool((self._raw.get("docker") or {}).get("dispo")))
        except Exception:
            pass
        st = self.status()
        self.badge.tick(st, "halt" if self.halting else None)
        if self.hub:
            self.hub.tick(st)
            if self.events.listeners:
                self.events.publish("etat", self.hub.snapshot(st))
        return st

    def run(self):
        self.apps.maj.start()             # 1.0.12 : nouvelles versions des apps, chaque jour vers 05:00
        self.sante.start()                # 1.0.66 : relevés de fond (stockage, intégrité, paquets en attente)
        if self.hub:
            self.hub.start()
        while not self.stop.is_set():
            try:
                self.tick()
            except Exception as ex:           # la boucle ne meurt jamais
                print("ydzd : erreur de boucle : %r" % ex, flush=True)
            self.stop.wait(2.0)

    def shutdown(self, system_halting=False):
        """Arrêt du démon. Ventilateur relâché = 100 % (sécurité)."""
        self.stop.set()
        self.apps.maj.stop.set()
        self.sante.stop.set()
        try:
            self.apps.maitrise.mesures.sauver(force=True)      # 1.0.67 : compteurs des apps
        except Exception:
            pass
        if system_halting or self.halting:
            try:
                self.sante.demarrage.arret()      # 1.0.66 : le prochain démarrage saura que l'arrêt était normal
            except Exception:
                pass
        if self.hub:
            try:
                self.hub.arreter()        # 1.0.12 : dernière écriture de l'historique
            except Exception:
                pass
        if system_halting or self.halting:
            self.badge.halt(self.status())
        if self.hub:
            self.hub.fan.pwm.release()

    def _task_changed(self, task):
        self.events.publish("tache", task.as_dict())

    def power(self, action, delay=2):
        if self.halting:
            return
        self.halting = action
        st = self.status()
        self.badge.halt(st)
        nom = self.hub.aff(self.name) if self.hub else self.name.upper()
        self.events.publish("notification", {"niveau": "info", "texte": "%s : %s en cours" % (
            nom, "extinction" if action == "eteindre" else "redémarrage")})
        cmd = ["systemctl", "poweroff" if action == "eteindre" else "reboot"]
        t = threading.Timer(delay, lambda: self.sys.spawn(cmd))
        t.daemon = True
        t.start()

    # --- accès ----------------------------------------------------------------
    def check_access(self, acces, ctx, path=""):
        # A72-01 : l'équipe d'agents et la scène ne s'ouvrent jamais à la signature d'un autre Pi du labo. Le hub ne lit aucune
        # signature aujourd'hui (server.py) : c'est une seconde barrière, pour le jour où il en lirait une.
        if self.hub and ctx.get("sig") and not ctx.get("local") and RE_JAMAIS_PAIR.match(path) \
                and not self.hub.auth.valid(ctx.get("token")):
            raise ApiError(403, "Cette page est réservée à l'écran de la tour et à tes appareils.", "pairs")
        if acces == "invite":
            if not self.hub:
                raise ApiError(404, "Ce nœud n'est pas le hub.", "pas_hub")
            self.hub.codes_invites.exiger(ctx)               # ni l'écran, ni une session, ni un pair : le jeton d'un invité vivant
            return
        if acces == "libre" or ctx.get("local") or ctx.get("sig"):
            return
        if acces == "lecture" and self.hub:
            # 1.0.15 : lecture de données privées = écran local, signature du hub, ou session PIN ouverte.
            # Une lecture ne prolonge PAS la session (le verrou d'inactivité se referme même en regardant).
            if self.hub.auth.valid(ctx.get("token")):
                return
            if not self.hub.auth.pin_set:
                raise ApiError(403, "Choisis d'abord un code PIN sur l'écran de la tour (Réglages > Code PIN) "
                                    "pour consulter la tour depuis le réseau.", "pin_non_defini")
            raise ApiError(401, "Code PIN demandé.", "pin_requis")
        if acces == "action" and self.hub:
            # une action repousse le verrou d'inactivité ; une lecture (GET), même de niveau « action », jamais (B73-03)
            if self.hub.auth.valid(ctx.get("token"), activite=not ctx.get("sans_geste")):
                return
            if not self.hub.auth.pin_set:
                raise ApiError(403, "Aucun code PIN n'est défini. Choisis-en un sur l'écran de la tour "
                                    "(Réglages > Code PIN) pour agir depuis le réseau.", "pin_non_defini")
            raise ApiError(401, "Code PIN demandé.", "pin_requis")
        raise ApiError(401, "Accès refusé : cette route est réservée au hub et à l'écran local.", "signature")

    def dispatch(self, method, path, query, body, ctx):
        """Retourne (code HTTP, dict). 1.0.12 : chaque POST du hub est noté au journal d'activité."""
        if self.hub and ctx.get("token"):
            self.hub.auth.signe(ctx["token"])                # A73-16 : la page de cette session est à l'écran (le flux ne passe pas ici)
        code, data = self._dispatch(method, path, query, body, ctx)
        if self.hub and method == "POST" and not (code in (404, 405) and isinstance(data, dict)
                                                  and data.get("code") in ("inconnu", "methode")):
            try:
                self.hub.activite.action(self, path, body, ctx, code, data)
            except Exception:
                pass
        return code, data

    def _dispatch(self, method, path, query, body, ctx):
        if method == "GET":
            # B73-03 : aucune lecture ne compte comme un geste, sinon une page qui relit en boucle (« Suivre le journal »)
            # garderait la session ouverte à la place de la personne. Copie : la marque ne suit pas le contexte de l'appelant.
            ctx = dict(ctx, sans_geste=True)
        found = False
        for m, rx, acces, hub_only, fn in ROUTES:
            mt = rx.match(path)
            if not mt:
                continue
            found = True
            if m != method:
                continue
            try:
                if hub_only and not self.hub:
                    raise ApiError(404, "Ce nœud n'est pas le hub. Adresse-toi au Pi qui affiche l'interface.", "pas_hub")
                self.check_access(acces, ctx, path)
                invites = self.hub.invites if self.hub and self.hub.invites.concerne(ctx) else None
                if invites:                        # 1.0.68 : écran sans code en mode Invités : listes blanches
                    invites.garder(method, path, body)
                if self.hub:                       # 1.0.73 : actions lourdes : deux requêtes (bons.py)
                    self.hub.bons.garder(method, path, body, ctx, fn.__name__, mt.groupdict())
                res = fn(self, Req(mt.groupdict(), query or {}, body if isinstance(body, dict) else {}, ctx))
                if isinstance(res, tuple):
                    return res
                if invites and self.hub.invites.concerne(ctx):
                    res = invites.reduire(path, res)
                return 200, res
            except ApiError as ex:
                return ex.status, ex.body()
            except Exception as ex:          # un bug de route ne doit ni tuer le fil HTTP ni fuiter une trace
                print("ydzd : erreur inattendue sur %s %s : %r" % (method, path, ex), flush=True)
                return 500, {"erreur": "Erreur interne du démon. Détail : ydz journal.", "code": "interne"}
        if found:
            return 405, {"erreur": "Méthode non permise.", "code": "methode"}
        return 404, {"erreur": "Route inconnue.", "code": "inconnu"}

    def dispatch_local(self, method, path, body=None):
        q = {}
        if "?" in path:
            from urllib.parse import parse_qsl
            path, qs = path.split("?", 1)
            q = dict(parse_qsl(qs))
        # « interne » : appel du démon à lui-même (Hub.agent), après les contrôles de la route du hub appelante
        code, data = self.dispatch(method, path, q, body or {}, {"local": True, "interne": True, "client": "interne"})
        if code >= 400:
            extra = {k: v for k, v in data.items() if k not in ("erreur", "code")}
            raise ApiError(code, data.get("erreur", "Erreur."), data.get("code", "erreur"), **extra)
        data.setdefault("noeud", self.name)
        return data

    def hotes_autorises(self):
        """Noms que l'en-tête Host peut porter (anti « DNS rebinding ») et nom MagicDNS du tailnet."""
        noms = {self.name}
        dns = None
        if self.hub:
            try:
                noms |= set(getattr(self.hub.noms, "anciens", []) or [])
                dns = (self.hub.acces.st or {}).get("nom_dns")
            except Exception:
                pass
        return noms, dns


def _task(t):
    return {"ok": True, "tache": t.as_dict()}


def _int(v, default, lo, hi):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


# =============================================================================
# Routes de tous les nœuds (port 8787)
# =============================================================================
@route("GET", "/api/status")
def r_status(n, r):
    """Statut du nœud. 1.0.15 : complet (avec preuve d'identité) pour le hub signé ou l'écran local ;
    réduit (nom, rôle, version, santé) pour un visiteur anonyme du réseau."""
    plein = n.status()
    nonce = r.ctx.get("sig_nonce")
    if nonce and n.state.get("cle_tour"):          # le hub a prouvé qu'il a la clé : on lui prouve la nôtre
        plein["preuve"] = authmod.preuve_status(n.state.get("cle_tour"), n.name, nonce, plein)
        return plein
    if r.ctx.get("local"):
        return plein
    garde = ("v", "nom", "role", "version", "etat", "temp", "appaire", "hub", "heure")
    return {k: plein.get(k) for k in garde}


@route("GET", "/api/ping")
def r_ping(n, r):
    return {"ydz": 1, "nom": n.name, "role": n.role, "hub": bool(n.hub), "version": config.version()}


@route("POST", "/api/pair")
def r_pair(n, r):
    """Appairage « à la première rencontre » : un nœud sans clé accepte celle
    du premier hub qui se présente depuis le réseau local."""
    if n.hub:
        raise ApiError(409, "Le hub ne s'appaire pas.", "hub")
    if n.state.get("cle_tour"):
        raise ApiError(409, "Ce nœud est déjà appairé. Pour recommencer : « sudo ydz appairer ».", "deja_appaire")
    try:
        ip = ipaddress.ip_address(r.ctx.get("client", "").replace("::ffff:", ""))
        private = ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        private = False
    key = r.str("cle")
    if not private or not key or not re.match(r"^[A-Za-z0-9_-]{32,64}$", key):
        raise ApiError(403, "Appairage refusé.", "appairage")
    n.state.set("cle_tour", key)
    n.state.set("hub", (r.str("hub") or "")[:32])
    return {"ok": True, "nom": n.name}


@route("POST", "/api/ecran/billet", hub=True)
def r_ticket(n, r):
    """Billet à usage unique que le script du kiosque échange contre le cookie « écran local »."""
    if not r.ctx.get("local"):
        raise ApiError(403, "Réservé au kiosque de la tour.", "local")
    return {"billet": n.local.make_billet()}


@route("POST", "/api/agent/nom-hote", "agent")
def a_nom_hote(n, r):
    """1.0.13 : le hub demande à ce nœud de prendre le nom réseau du Pi qu'il remplace."""
    from . import noms
    if n.hub:
        raise ApiError(409, "Le hub se renomme depuis Réglages > Général.", "hub")
    nom = r.str("nom")
    err = noms.valider_hote(nom)
    if err:
        raise ApiError(400, err, "nom")
    role = r.str("role")
    if role is not None and role not in config.ROLES:
        raise ApiError(400, "Rôle inconnu.", "role")
    if nom == n.name:
        return {"ok": True, "nom": nom, "deja": True}
    res = n.sys.run(noms.commande_renommage(n.base, nom, role=role), timeout=15)
    if not res.ok:
        raise ApiError(500, "Renommage impossible (%s)." % (res.err or "").strip()[:120], "systemd")
    return {"ok": True, "nom": nom}


@route("POST", "/api/appairage/oublier", "agent")
def r_unpair(n, r):
    if n.hub:
        raise ApiError(409, "Sur le hub, il n'y a rien à oublier.", "hub")
    n.state.delete("cle_tour")
    return {"ok": True}


@route("POST", "/api/(?P<action>redemarrer|eteindre)", "action")
def r_power(n, r):
    n.power(r.p["action"])
    return {"ok": True, "noeud": n.name, "action": r.p["action"], "delai_s": 2}


# --- routes d'agent ------------------------------------------------------------
@route("GET", "/api/agent/apps", "agent")
def a_apps(n, r):
    # 1.0.49 (G4-13) : les mots de passe des apps ne sont rendus en clair qu'avec la preuve forte (session PIN, ordre du
    # hub, root). L'écran de la tour seul les voit masqués.
    return {"apps": n.apps.list(n._raw["docker"]["conteneurs"], secrets_ok=preuve_forte(n, r.ctx, activite=False))}


@route("POST", "/api/agent/apps/(?P<id>[a-z0-9-]+)/(?P<action>installer|demarrer|arreter|redemarrer|suspendre|reprendre|"
               "mettre-a-jour|desinstaller|reglages)", "agent")
def a_app_action(n, r):
    a, i = r.p["action"], r.p["id"]
    # 1.0.45 (P-01) : cette route d'agent répond aussi sur le hub, à l'écran local. Installer ou régler une app qui
    # tient le socket Docker ou des droits étendus = du code en root : preuve forte (le hub l'a déjà exigée quand
    # il relaie, d'où « interne » / ordre signé).
    # 1.0.49 (G4-02, G4-09) : la preuve forte vaut maintenant pour TOUTE app. Trier les apps « sans risque » s'est
    # révélé fragile trois fois de suite (drapeaux, fichier de réglages, dossiers choisis par réglage, tunnels).
    if a in ("installer", "reglages"):
        exiger_preuve_forte(n, r.ctx, "installer ou régler une app")
    if a == "desinstaller" and r.b.get("supprimer_donnees") is True:      # 1.0.49 (G1-13) : destruction de données
        exiger_preuve_forte(n, r.ctx, "supprimer les données d'une app")
    if r.b.get("sans_archive") is True:                      # 1.0.70 : mettre à jour Minecraft (ou changer sa version) sans archiver le monde
        exiger_preuve_forte(n, r.ctx, "mettre à jour sans archiver le monde")
    sig = r.str("permissions")
    if sig is not None:                                      # 1.0.67 : accepter les permissions qu'une nouvelle version ajoute
        exiger_preuve_forte(n, r.ctx, "donner de nouvelles permissions à une app")
    if a == "installer":
        return _task(n.apps.install(i, r.b.get("reglages"), r.str("emplacement")))
    if a == "reglages":
        return _task(n.apps.configure(i, r.b.get("reglages"), sig, r.b.get("sans_archive") is True))
    if a == "mettre-a-jour":
        return _task(n.apps.update(i, sig, r.b.get("sans_nouvel_acces") is True, r.b.get("sans_archive") is True))
    if a == "desinstaller":
        return _task(n.apps.uninstall(i, r.b.get("supprimer_donnees") is True))
    # 1.0.67 : suspendre et reprendre ont le niveau d'« Arrêter » (l'écran de la tour, sans code)
    return _task({"demarrer": n.apps.start, "arreter": n.apps.stop, "redemarrer": n.apps.restart,
                  "suspendre": n.apps.maitrise.suspendre, "reprendre": n.apps.maitrise.reprendre}[a](i))


# 1.0.67 : apps maîtrisées (voir ydz/maitrise.py). La preuve forte est redite ici : ces routes répondent aussi sur le hub.
@route("POST", "/api/agent/apps/(?P<id>[a-z0-9-]+)/(?P<quoi>limites|horaire)", "agent")
def a_app_maitrise(n, r):
    if r.p["quoi"] == "limites":
        exiger_preuve_forte(n, r.ctx, "limiter une app")
        if set(r.b) != {"cpu", "memoire"}:
            raise ApiError(400, "Une limite a deux champs : cpu, memoire (null : sans limite).", "limites")
        return _task(n.apps.maitrise.regler_limites(r.p["id"], r.b["cpu"], r.b["memoire"]))
    exiger_preuve_forte(n, r.ctx, "régler les heures d'ouverture d'une app")
    return n.apps.maitrise.regler_horaire(r.p["id"], r.b)


@route("GET", "/api/agent/apps-(?P<quoi>suivi|donnees)", "agent")
def a_apps_mesures(n, r):
    return n.apps.maitrise.sante() if r.p["quoi"] == "suivi" else n.apps.maitrise.donnees()


@route("POST", "/api/agent/apps/maj/(?P<action>verifier|tout|selection)", "agent")
def a_apps_maj(n, r):
    if r.p["action"] == "verifier":
        return _task(n.apps.maj.lancer_verification())
    if r.p["action"] == "selection":
        if not isinstance(r.b.get("apps"), list):
            raise ApiError(400, "Choisis au moins une app à mettre à jour.", "apps")
        return _task(n.apps.update_all(r.b["apps"]))
    return _task(n.apps.update_all())


@route("GET", "/api/agent/apps/(?P<id>[a-z0-9-]+)/journal", "agent")
def a_app_logs(n, r):
    # 1.0.49 (G4-07, G4-13) : plusieurs apps écrivent leur mot de passe de départ dans leur journal.
    exiger_preuve_forte(n, r.ctx, "lire le journal d'une app")
    return n.apps.logs(r.p["id"], _int(r.q.get("lignes"), 200, 10, 200))


# 1.0.62 : « Qui utilise le processeur » : les 8 processus les plus gourmands (nom court, jamais la ligne de commande),
# la part de chaque conteneur et une phrase. Calculé seulement à la demande.
@route("GET", "/api/agent/processus", "agent")
def a_processus(n, r):
    return dict(n.processeur.mesurer(), noeud=n.name)


@route("GET", "/api/agent/stockage", "agent")
def a_storage(n, r):
    ov = n.storage.overview()
    try:                                   # 1.0.21 : répartition du disque système (jamais bloquante)
        ov["systeme"] = n.disque.repartition((n._raw.get("docker") or {}).get("conteneurs"))
    except Exception:
        ov["systeme"] = None
    return ov


@route("POST", "/api/agent/stockage/liberer/apercu", "agent")
def a_liberer_apercu(n, r):               # 1.0.21 : aperçu AVANT confirmation (rien n'est effacé)
    return n.disque.apercu_liberation(r.b.get("garder"))


@route("POST", "/api/agent/stockage/liberer", "agent")
def a_liberer(n, r):                      # 1.0.21 : exécute la libération (niveau action)
    return _task(n.disque.liberer(r.b.get("postes"), r.b.get("garder")))


@route("POST", "/api/agent/stockage/(?P<kind>formater|miroir)/preparer", "agent")
def a_storage_prepare(n, r):
    mirror = r.p["kind"] == "miroir"
    paths = r.b.get("disques") if mirror else [r.b.get("disque")]
    return n.storage.prepare(paths, r.b.get("nom"), mirror)


@route("POST", "/api/agent/stockage/confirmer", "agent")
def a_storage_confirm(n, r):
    exiger_preuve_forte(n, r.ctx, "formater un disque")      # 1.0.49 (A49-03) : efface tout le disque
    return _task(n.storage.confirm(r.b.get("jeton"), r.b.get("phrase")))


@route("POST", "/api/agent/stockage/remonter", "agent")
def a_storage_remount(n, r):
    return dict(n.storage.remount(r.b.get("disque")), ok=True)


@route("POST", "/api/agent/stockage/partages", "agent")
def a_share_add(n, r):
    return {"ok": True, "partage": n.storage.add_share(r.b.get("nom"), r.b.get("disque"),
                                                       r.b.get("acces", "prive"))}


@route("POST", "/api/agent/stockage/partages/supprimer", "agent")
def a_share_del(n, r):
    n.storage.remove_share(r.b.get("nom"))
    return {"ok": True}


@route("POST", "/api/agent/stockage/samba/mot-de-passe", "agent")
def a_smb_pw(n, r):
    exiger_preuve_forte(n, r.ctx, "changer le mot de passe des partages")      # 1.0.49 (A49-03)
    n.storage.set_password(r.b.get("mot_de_passe"))
    return {"ok": True}


@route("GET", "/api/agent/maj", "agent")
def a_maj(n, r):
    return n.updates.status()


@route("POST", "/api/agent/maj/verifier", "agent")
def a_maj_check(n, r):
    return _task(n.updates.check())


@route("POST", "/api/agent/maj/appliquer", "agent")
def a_maj_apply(n, r):
    n.updates.apply()
    return {"ok": True}


@route("POST", "/api/agent/badge", "agent")
def a_badge(n, r):
    b = r.b
    if "luminosite" in b:
        if not isinstance(b["luminosite"], int) or isinstance(b["luminosite"], bool) or not 0 <= b["luminosite"] <= 100:
            raise ApiError(400, "La luminosité va de 0 à 100.", "luminosite")
        n.state.set("badge_lum", b["luminosite"])
    if "accent" in b:
        if not isinstance(b["accent"], str) or not re.match(r"^#?[0-9A-Fa-f]{6}$", b["accent"]):
            raise ApiError(400, "Couleur attendue : RRGGBB.", "accent")
        n.state.set("accent", b["accent"].lstrip("#").upper())
    if "retourne" in b:
        n.state.set("badge_rot", 1 if b["retourne"] else 0)
    return {"ok": True, "badge": n.badge.status()}


@route("GET", "/api/agent/taches/(?P<id>[0-9a-f]+)", "agent")
def a_task(n, r):
    t = n.tasks.get(r.p["id"])
    if not t:
        raise ApiError(404, "Tâche inconnue (trop ancienne ?).", "tache")
    return {"tache": t.as_dict(full=True)}


@route("GET", "/api/agent/diagnostic", "agent")
def a_diag(n, r):
    return {"noeud": n.name, "controles": diag.run(n)}


# --- santé (1.0.66) : voir ydz/sante.py. Ces routes d'agent répondent aussi sur le hub, à l'écran local : la preuve forte
# y est donc redite (« interne » ou ordre signé quand le hub, qui l'a déjà exigée, relaie).
@route("GET", "/api/agent/sante", "agent")
def a_sante(n, r):
    return n.sante.status()


@route("GET", "/api/agent/sante/diagnostic", "agent")
def a_sante_diag(n, r):
    return n.sante.diagnostic.status()


@route("POST", "/api/agent/sante/diagnostic", "agent")
def a_sante_diag_lancer(n, r):
    return n.sante.diagnostic.lancer()


@route("GET", "/api/agent/sante/fichier", "agent")
def a_sante_fichier(n, r):
    exiger_preuve_forte_si_pin(n, r.ctx, "télécharger le fichier de diagnostic")
    return n.sante.pour_fichier()


@route("GET", "/api/agent/sante/integrite", "agent")
def a_sante_integrite(n, r):
    exiger_preuve_forte_si_pin(n, r.ctx, "voir la liste des fichiers modifiés")
    return n.sante.integrite.detail()


@route("POST", "/api/agent/sante/integrite/accepter", "agent")
def a_sante_accepter(n, r):
    exiger_preuve_forte(n, r.ctx, "accepter des fichiers modifiés")
    n.sante.integrite.accepter(r.b.get("sig"))
    return dict(n.sante.integrite.detail(), ok=True)


@route("POST", "/api/agent/sante/essai-ecriture", "agent")
def a_sante_essai(n, r):
    exiger_preuve_forte_si_pin(n, r.ctx, "essayer la vitesse d'écriture du disque")
    return _task(n.sante.stockage.essayer())


@route("POST", "/api/agent/sante/paquets", "agent")
def a_sante_paquets(n, r):
    t = n.sante.paquets.lancer()
    return _task(t) if t else {"ok": True, "cache": True}


# =============================================================================
# Routes du hub (ports 80 et 8787 de forge)
# =============================================================================
@route("GET", "/api/etat", "lecture", hub=True)
def h_etat(n, r):
    if r.ctx.get("ecran"):
        n.hub.ecran_vivant.signe_de_vie()
    return n.hub.pour_ecran(n.hub.snapshot(n.status()), r.ctx)       # 1.0.65 (A65-03f), 1.0.68


@route("GET", "/api/noeuds", "lecture", hub=True)
def h_nodes(n, r):
    return {"noeuds": n.hub.nodes(n.status())}


@route("GET", "/api/noeuds/(?P<nom>[a-z0-9-]+)", "lecture", hub=True)
def h_node(n, r):
    for x in n.hub.nodes(n.status()):
        if x["nom"] == r.p["nom"]:
            return x
    raise ApiError(404, "Nœud inconnu.", "noeud")


@route("POST", "/api/noeuds/(?P<nom>[a-z0-9-]+)/(?P<action>redemarrer|eteindre)", "action", hub=True)
def h_node_power(n, r):
    return n.hub.agent(r.p["nom"], "POST", "/api/" + r.p["action"], {}, timeout=5)


@route("POST", "/api/tour/(?P<action>redemarrer|eteindre)", "action", hub=True)
def h_tower(n, r):
    return {"ok": True, "action": r.p["action"], "noeuds": n.hub.tower(r.p["action"])}


@route("GET", "/api/systeme", "lecture", hub=True)
def h_system(n, r):
    c = n.conf
    return {"nom": n.name, "role": n.role, "version": config.version(), "modele": n.collector.model,
            "config": {k: c.get(k) for k in ("role", "noeuds", "port", "port_web", "kiosk", "rotation",
                                             "ventilo_gpio", "ventilo_hz", "badge", "accent", "docker",
                                             "maj_auto")},
            "erreurs_config": c.errors, "erreurs_catalogue": n.apps.errors, "simulation": bool(n.sys.sim)}


# --- appairage des nœuds (confirmation explicite) -------------------------------------
# 1.0.49 (G1-07) : « lecture » (et plus libre) : la liste dit quels Pi frappent à la porte et à quelle adresse.
# L'interface ne l'appelle jamais (elle lit les demandes dans /api/etat) ; la CLI `sudo ydz appairer` a le jeton maître.
# Chaque demande porte l'adresse « ip » d'où le candidat a répondu (G1-02) : c'est ce que Justin accepte.
@route("GET", "/api/appairage", "lecture", hub=True)
def h_pairing(n, r):
    return {"demandes": n.hub.pending()}


@route("POST", "/api/appairage/(?P<nom>[a-z0-9-]+)/(?P<action>accepter|refuser)", "action", hub=True)
def h_pairing_answer(n, r):
    if r.p["action"] == "accepter":
        # 1.0.49 (G1-02) : accepter un Pi lui donne de quoi recevoir (et signer) les ordres du hub, donc de faire tourner
        # du code en root sur les nœuds : code PIN, même sur l'écran de la tour (la CLI root passe). Refuser reste libre.
        exiger_preuve_forte(n, r.ctx, "accepter un Pi dans le labo")
        return n.hub.accept_pair(r.p["nom"], r.b.get("remplace") or None)   # 1.0.13 : « Remplace Pi X »
    return n.hub.refuse_pair(r.p["nom"])


# --- authentification ------------------------------------------------------------
@route("GET", "/api/auth", hub=True)
def h_auth(n, r):
    a = n.hub.auth
    tok = r.ctx.get("token")
    # 1.0.49 (G1-07) : /api/auth reste libre (page de connexion, écran de verrouillage) mais ne dit plus à un anonyme
    # que le code est court (< 6 chiffres) ; l'interface lit cette information dans /api/etat, après connexion.
    vu = bool(r.ctx.get("local") or r.ctx.get("sig")) or a.valid(tok)
    return {"pin_defini": a.pin_set, "pin_court": a.pin_court if vu else False, "pin_min": authmod.PIN_MIN,
            "local": bool(r.ctx.get("local")),
            # 1.0.45 : ce client EST le navigateur de l'écran de la tour (jeton ou cookie de l'écran) : c'est lui
            # qui joue « la musique de la tour ». Jamais vrai pour un téléphone, ni pour 127.0.0.1 sans jeton.
            "ecran": bool(r.ctx.get("ecran")),
            "connecte": bool(r.ctx.get("local")) or a.valid(tok),
            # 1.0.45 : session ouverte par le code (la « preuve forte » des actions qui touchent au code root)
            "session_pin": a.valid(tok),
            "reste_s": a.reste(tok) if a.valid(tok) else 0, "verrou": a.verrou(),
            "attente_s": a.attente(r.ctx.get("client"), authmod.canal_de(r.ctx))}


@route("POST", "/api/auth/verrou", "action", hub=True)
def h_auth_verrou(n, r):
    """Réglage du verrouillage automatique (minutes d'inactivité, minutes en arrière-plan).
    1.0.73 : le rendre plus lâche (plus long, ou « jamais ») demande le code, même sur l'écran de la tour."""
    m = r.b.get("inactivite_min")
    if type(m) is int and m in authmod.VERROU_CHOIX and (m or 10 ** 6) > (n.hub.auth.verrou()["inactivite_min"] or 10 ** 6):
        exiger_preuve_forte_si_pin(n, r.ctx, "laisser un appareil déverrouillé plus longtemps")
    f = r.b.get("fond_min")
    if type(f) is int and f in authmod.VERROU_FOND_CHOIX and f > n.hub.auth.verrou()["fond_min"]:      # A73-16 : la tour s'en sert aussi
        exiger_preuve_forte_si_pin(n, r.ctx, "laisser un appareil déverrouillé plus longtemps")
    try:
        v = n.hub.auth.regler_verrou(r.b.get("inactivite_min"), r.b.get("fond_min"))
    except ValueError as ex:
        raise ApiError(400, str(ex), "verrou")
    return {"ok": True, "verrou": v}


@route("POST", "/api/auth/deconnexion-partout", "action", hub=True)
def h_logout_all(n, r):
    """Ferme toutes les sessions PIN ouvertes (sur tous les appareils). 1.0.73 : et celles des invités."""
    n.hub.auth.logout_partout()
    n.hub.codes_invites.fermer_tout()
    return {"ok": True}


@route("POST", "/api/auth/connexion", hub=True)
def h_login(n, r):
    tok, msg, wait = n.hub.auth.login(r.b.get("pin"), r.ctx.get("client"), authmod.canal_de(r.ctx), infos_connexion(r.ctx))
    if tok:
        return {"ok": True, "jeton": tok, "expire_s": authmod.SESSION_TTL}
    if wait:
        raise ApiError(429, msg, "trop_d_essais", attente_s=wait)
    raise ApiError(401 if n.hub.auth.pin_set else 403, msg,
                   "pin_incorrect" if n.hub.auth.pin_set else "pin_non_defini", attente_s=0)


@route("POST", "/api/auth/deconnexion", hub=True)
def h_logout(n, r):
    # 1.0.49 (G1-08) : une « déconnexion » sans session ouverte ne ferme rien : elle n'écrit rien au journal (un
    # anonyme pouvait sinon le remplir de « Appareil verrouillé »).
    if not n.hub.auth.valid(r.ctx.get("token")):
        r.ctx["pas_de_journal"] = True
    n.hub.auth.logout(r.ctx.get("token"))
    return {"ok": True}


@route("POST", "/api/auth/pin", hub=True)
def h_set_pin(n, r):
    """Choisir ou changer le code PIN.
    1.0.45 (P-01) : le code PIN est la preuve forte qui protège les paquets ; l'écran local ne peut donc plus le
    CHANGER sans donner l'ancien (sinon : changer le code, puis s'en servir). Le PREMIER code se choisit toujours
    sur l'écran ; la CLI root (`sudo ydz pin`, jeton maître) peut toujours le remplacer (code oublié)."""
    a = n.hub.auth
    if r.ctx.get("racine"):
        pass
    elif not r.ctx.get("local") or a.pin_set:
        if not a.pin_set:
            raise ApiError(403, "Le premier code PIN se choisit sur l'écran de la tour.", "pin_non_defini")
        if not r.ctx.get("local") and not a.valid(r.ctx.get("token")):
            raise ApiError(401, "Code PIN demandé.", "pin_requis")
        tok, msg, wait = a.login(r.b.get("ancien"), r.ctx.get("client"), authmod.canal_de(r.ctx), dict(infos_connexion(r.ctx), muet=True))
        if not tok:
            raise ApiError(429 if wait else 401, "Ancien code incorrect." if not wait else msg,
                           "trop_d_essais" if wait else "pin_incorrect", attente_s=wait)
        a.logout(tok)             # la vérification de l'ancien code ne laisse aucune session derrière elle (A45-03)
    try:
        a.set_pin(r.b.get("pin"))
    except ValueError as ex:
        raise ApiError(400, str(ex), "pin_invalide")
    n.hub.codes_invites.tout_revoquer(infos_connexion(r.ctx))      # 1.0.73 (A73-05) : les codes d'invité aussi, pas seulement leurs pages
    return {"ok": True}


# --- ventilateur -------------------------------------------------------------------
# 1.0.49 (G1-07) : « lecture ». Personne ne la lit sans session : l'interface prend le ventilateur dans /api/etat,
# `ydz ventilo` passe par le jeton maître (sudo).
@route("GET", "/api/ventilo", "lecture", hub=True)
def h_fan(n, r):
    return n.hub.fan.status()


@route("POST", "/api/ventilo", "action", hub=True)
def h_fan_set(n, r):
    if r.b.get("mode") not in MODES:
        raise ApiError(400, "Mode inconnu (silence, equilibre, performance).", "mode")
    n.hub.fan.set_mode(r.b["mode"])
    return {"ok": True, "ventilo": n.hub.fan.status()}


@route("POST", "/api/ventilo/test", "action", hub=True)
def h_fan_test(n, r):
    n.hub.fan.test(_int(r.b.get("secondes"), 5, 1, 30))
    return {"ok": True}


# --- applications --------------------------------------------------------------------
def _installations(n, app_id=None):
    out = {}
    for node in n.hub.nodes(n.status()):
        if not node.get("en_ligne"):
            continue
        for a in node.get("apps", []):
            if app_id and a["id"] != app_id:
                continue
            app = n.apps.catalog.get(a["id"], {})
            web = app.get("web")
            url = None
            if web and node.get("ip"):
                url = "%s://%s:%d%s" % (web.get("schema", "http"), node["ip"], web["port"], web.get("chemin", "/"))
            url_https = n.hub.acces.url_app(a["id"], node["nom"]) if url else None
            out.setdefault(a["id"], []).append(dict(a, noeud=node["nom"], url=url, url_https=url_https))
    return out


def _app_nodes(n):
    out = []
    for node in n.hub.nodes(n.status()):
        if not node.get("connu"):
            continue
        ram = node.get("ram", {})
        out.append({"nom": node["nom"], "role": node.get("role"), "en_ligne": node["en_ligne"],
                    "docker": bool(node.get("docker", {}).get("dispo")),
                    "ram_total": ram.get("total"), "ram_libre": (ram.get("total", 0) - ram.get("utilise", 0)),
                    "emplacements": [d["point"] for d in node.get("disques", [])
                                     if d["point"].startswith("/srv/ydz/")]})
    return out


@route("GET", "/api/apps", "lecture", hub=True)
def h_apps(n, r):
    inst = _installations(n)
    cat = [dict(a, installations=inst.get(a["id"], [])) for a in
           sorted(n.apps.catalog.values(), key=lambda a: (a["categorie"], a["nom"]))]
    return {"catalogue": cat, "noeuds": _app_nodes(n), "erreurs": n.apps.errors}


# --- mises à jour des apps (1.0.12) ---------------------------------------------------------------
@route("POST", "/api/apps/maj/(?P<action>verifier|tout)", "action", hub=True)
def h_apps_maj(n, r):
    """Sur chaque nœud en ligne qui a des apps : recherche (verifier) ou mise à jour de tout (tout)."""
    res = []
    for node in n.hub.nodes(n.status()):
        if not node.get("en_ligne") or not node.get("apps"):
            continue
        if r.p["action"] == "tout" and not any((a.get("maj") or {}).get("maj_disponible") for a in node["apps"]):
            continue
        try:
            res.append(dict(n.hub.agent(node["nom"], "POST", "/api/agent/apps/maj/" + r.p["action"], {}),
                            noeud=node["nom"]))
        except ApiError as ex:
            res.append({"noeud": node["nom"], "ok": False, "erreur": ex.message})
    if not res:
        raise ApiError(409, "Aucune app à %s." % ("vérifier" if r.p["action"] == "verifier" else "mettre à jour"),
                       "rien_a_faire")
    return {"ok": all(x.get("ok") for x in res), "noeuds": res}


@route("POST", "/api/apps/maj/selection", "action", hub=True)
def h_apps_maj_selection(n, r):
    """1.0.67 : {"apps": [{"id", "noeud"}…]} : mêmes règles que « tout mettre à jour », pour les apps cochées."""
    l = r.b.get("apps")
    if not isinstance(l, list) or not l or len(l) > 64:
        raise ApiError(400, "Choisis au moins une app à mettre à jour.", "apps")
    par_noeud = {}
    for x in l:
        if not isinstance(x, dict) or not isinstance(x.get("id"), str) or x["id"] not in n.apps.catalog or not isinstance(x.get("noeud"), str) \
                or not re.fullmatch(r"[a-z0-9-]{1,32}", x["noeud"]):
            raise ApiError(400, "Sélection invalide.", "apps")
        ids = par_noeud.setdefault(x["noeud"], [])
        if x["id"] not in ids:
            ids.append(x["id"])
    res = []
    for noeud, ids in sorted(par_noeud.items()):
        try:
            res.append(dict(n.hub.agent(noeud, "POST", "/api/agent/apps/maj/selection", {"apps": ids}), noeud=noeud))
        except ApiError as ex:
            if len(par_noeud) == 1:
                raise
            res.append({"noeud": noeud, "ok": False, "erreur": ex.message})
    return {"ok": all(x.get("ok") for x in res), "noeuds": res}


# --- apps maîtrisées (1.0.67) : santé des apps, données par app. Niveau « lecture », comme la liste des apps.
def _apps_mesures(n, quoi, fn, filtre):
    """La réponse de chaque nœud en ligne qui a des apps ; celle d'un autre Pi est refaite champ par champ."""
    res = []
    for node in n.hub.nodes(n.status()):
        if not node.get("en_ligne") or not (node.get("apps") or node["nom"] == n.name):
            continue
        try:
            d = fn() if node["nom"] == n.name else \
                filtre(n.hub.agent(node["nom"], "GET", "/api/agent/apps-" + quoi, timeout=8), n.apps.catalog)
            res.append(dict(d, noeud=node["nom"]))
        except ApiError as ex:
            res.append({"noeud": node["nom"], "apps": [], "erreur": "Ce Pi n'a pas encore cette fonction : mets YDZ OS à jour dessus."
                        if ex.code == "inconnu" else ex.message})
    return {"noeuds": res}


@route("GET", "/api/apps-suivi", "lecture", hub=True)
def h_apps_sante(n, r):
    from .maitrise import filtrer_sante
    return _apps_mesures(n, "suivi", n.apps.maitrise.sante, filtrer_sante)


@route("GET", "/api/apps-donnees", "lecture", hub=True)
def h_apps_donnees(n, r):
    from .maitrise import filtrer_donnees
    return _apps_mesures(n, "donnees", n.apps.maitrise.donnees, filtrer_donnees)


@route("POST", "/api/apps/(?P<id>[a-z0-9-]+)/(?P<quoi>limites|horaire)", "action", hub=True)
def h_app_maitrise(n, r):
    """Limites et heures d'ouverture : preuve forte STRICTE (même avant le premier code PIN, même sur l'écran)."""
    exiger_preuve_forte(n, r.ctx, "limiter une app" if r.p["quoi"] == "limites" else "régler les heures d'ouverture d'une app")
    return n.hub.agent(r.str("noeud"), "POST", "/api/agent/apps/%s/%s" % (r.p["id"], r.p["quoi"]),
                       {k: v for k, v in r.b.items() if k != "noeud"})


@route("GET", "/api/apps/(?P<id>[a-z0-9-]+)", "lecture", hub=True)
def h_app(n, r):
    app = n.apps.catalog.get(r.p["id"])
    if not app:
        raise ApiError(404, "Application inconnue.", "app_inconnue")
    inst = _installations(n, app["id"]).get(app["id"], [])
    if preuve_forte(n, r.ctx, activite=False):
        for i in inst:                    # réglages en clair : seulement avec la preuve forte (1.0.49, G4-13)
            try:
                full = n.hub.agent(i["noeud"], "GET", "/api/agent/apps")["apps"]
                i["reglages"] = next((x["reglages"] for x in full if x["id"] == app["id"]), i["reglages"])
            except ApiError:
                pass
    return dict(app, installations=inst, noeuds=_app_nodes(n))


@route("POST", "/api/apps/(?P<id>[a-z0-9-]+)/(?P<action>installer|demarrer|arreter|redemarrer|suspendre|reprendre|"
               "mettre-a-jour|desinstaller|reglages)", "action", hub=True)
def h_app_action(n, r):
    app = n.apps.catalog.get(r.p["id"], {})
    if r.p["action"] in ("installer", "reglages"):
        # 1.0.49 : installer une app ou changer ses réglages demande le code PIN, quelle que soit l'app, même sur
        # l'écran de la tour. Démarrer, arrêter, redémarrer, mettre à jour et désinstaller restent libres.
        exiger_preuve_forte(n, r.ctx, "installer ou régler %s" % nettoyer_nom(app.get("nom", r.p["id"])))
    if r.p["action"] == "desinstaller" and r.b.get("supprimer_donnees") is True:
        # 1.0.49 (G1-13) : désinstaller en EFFAÇANT les données (mondes, bases…) ne se rattrape pas : code PIN.
        # Désinstaller en gardant les données reste possible depuis l'écran.
        exiger_preuve_forte(n, r.ctx, "supprimer les données de %s" % nettoyer_nom(app.get("nom", r.p["id"])))
    if r.b.get("permissions") is not None:
        exiger_preuve_forte(n, r.ctx, "donner de nouvelles permissions à %s" % nettoyer_nom(app.get("nom", r.p["id"])))      # 1.0.67
    if r.b.get("sans_archive") is True:                       # 1.0.70
        exiger_preuve_forte(n, r.ctx, "mettre à jour sans archiver le monde")
    body = {k: r.b[k] for k in ("reglages", "emplacement", "supprimer_donnees", "permissions", "sans_nouvel_acces", "sans_archive") if k in r.b}
    return n.hub.agent(r.str("noeud"), "POST", "/api/agent/apps/%s/%s" % (r.p["id"], r.p["action"]), body,
                       default=app.get("noeud_conseille") if r.p["action"] == "installer" and
                       n.hub.peers.get(app.get("noeud_conseille") or "") and
                       n.hub.peers.online(n.hub.peers.get(app["noeud_conseille"])) else None)


@route("GET", "/api/apps/(?P<id>[a-z0-9-]+)/journal", "action", hub=True)
def h_app_logs(n, r):
    exiger_preuve_forte(n, r.ctx, "lire le journal d'une app")
    return n.hub.agent(r.q.get("noeud"), "GET", "/api/agent/apps/%s/journal?lignes=%d"
                       % (r.p["id"], _int(r.q.get("lignes"), 200, 10, 200)))


# --- stockage --------------------------------------------------------------------------
def _storage_node(n, name):
    if name:
        return name
    v = n.hub.peers.get("vault")
    return "vault" if v and n.hub.peers.online(v) else n.name


@route("GET", "/api/stockage", "lecture", hub=True)
def h_storage(n, r):
    return n.hub.agent(_storage_node(n, r.q.get("noeud")), "GET", "/api/agent/stockage")


@route("POST", "/api/stockage/(?P<sub>formater/preparer|miroir/preparer|confirmer|remonter|partages|"
               "partages/supprimer|samba/mot-de-passe|liberer/apercu|liberer)", "action", hub=True)
def h_storage_action(n, r):
    # 1.0.49 (A49-03) : effacer un disque ou remplacer le mot de passe des partages ne se rattrape pas : code PIN,
    # même sur l'écran de la tour. Préparer (qui n'écrit rien), remonter, partager et libérer restent libres.
    if r.p["sub"] == "confirmer":
        exiger_preuve_forte(n, r.ctx, "formater un disque")
    if r.p["sub"] == "samba/mot-de-passe":
        exiger_preuve_forte(n, r.ctx, "changer le mot de passe des partages")
    body = {k: v for k, v in r.b.items() if k != "noeud"}
    return n.hub.agent(_storage_node(n, r.str("noeud")), "POST", "/api/agent/stockage/" + r.p["sub"], body,
                       timeout=30)


# --- Wake-on-LAN -------------------------------------------------------------------------
@route("GET", "/api/wol", "lecture", hub=True)
def h_wol(n, r):
    return n.hub.wol.status()


@route("POST", "/api/wol", "action", hub=True)
def h_wol_add(n, r):
    return {"ok": True, "cible": n.hub.wol.add(r.b.get("nom"), r.b.get("mac"), r.b.get("diffusion"),
                                               r.b.get("ip", ""))}


@route("POST", "/api/wol/(?P<id>[a-z0-9]+)/reveiller", "action", hub=True)
def h_wol_wake(n, r):
    t = n.hub.wol.wake(r.p["id"], origine=("ecran",) if ecran_seul(n, r.ctx) else ())
    return {"ok": True, "message": "Signal de réveil envoyé à %s." % t["nom"]}


@route("POST", "/api/wol/(?P<id>[a-z0-9]+)/eteindre", "action", hub=True)
def h_wol_off(n, r):
    t = n.hub.wol.eteindre(r.p["id"], origine=("ecran",) if ecran_seul(n, r.ctx) else ())
    return {"ok": True, "cible": t}


@route("GET", "/api/wol/cle", "action", hub=True)
def h_wol_key(n, r):
    return {"cle": n.hub.wol.cle_publique(), "utilisateur": n.conf.get("wol_utilisateur")}


@route("POST", "/api/wol/(?P<id>[a-z0-9]+)/supprimer", "action", hub=True)
def h_wol_del(n, r):
    n.hub.wol.remove(r.p["id"])
    return {"ok": True}


# --- mises à jour ----------------------------------------------------------------------------
def _targets(n, names):
    online = [x["nom"] for x in n.hub.nodes(n.status()) if x["en_ligne"]]
    if names is None:
        return online
    if not isinstance(names, list) or any(not isinstance(x, str) for x in names):
        raise ApiError(400, "« noeuds » doit être une liste de noms.", "noeuds")
    return names


@route("GET", "/api/maj", "lecture", hub=True)
def h_maj(n, r):
    out = []
    for name in _targets(n, None):
        try:
            out.append(n.hub.agent(name, "GET", "/api/agent/maj", timeout=8))
        except ApiError as ex:
            out.append({"noeud": name, "erreur": ex.message})
    return {"noeuds": out}


@route("POST", "/api/maj/(?P<action>verifier|appliquer)", "action", hub=True)
def h_maj_action(n, r):
    res = []
    names = _targets(n, r.b.get("noeuds"))
    for name in sorted(names, key=lambda x: x == n.name):     # le hub en dernier
        try:
            res.append(dict(n.hub.agent(name, "POST", "/api/agent/maj/" + r.p["action"], {}), noeud=name))
        except ApiError as ex:
            res.append({"noeud": name, "ok": False, "erreur": ex.message})
    return {"ok": all(x.get("ok") for x in res), "noeuds": res}


# 1.0.14 : mises à jour automatiques de YDZ OS (GitHub). « /api/maj/verifier » reste la vérification des
# paquets Debian de chaque nœud : les routes de YDZ OS vivent sous /api/maj/ydz/…
@route("GET", "/api/maj/ydz", "lecture", hub=True)
def h_maj_ydz(n, r):
    return n.hub.majydz.status()


@route("POST", "/api/maj/ydz/verifier", "action", hub=True)
def h_maj_ydz_verifier(n, r):
    t = n.hub.majydz.lancer_verification()
    out = {"ok": True, "maj_ydz": n.hub.majydz.status()}
    if t:
        out["tache"] = t.as_dict()
    return out


@route("POST", "/api/maj/ydz/installer", "action", hub=True)
def h_maj_ydz_installer(n, r):
    ch = n.hub.majydz.installer("manuel")
    return {"ok": True, "versions": ch["versions"], "maj_ydz": n.hub.majydz.status()}


@route("POST", "/api/maj/reglages", "action", hub=True)
def h_maj_reglages(n, r):
    return dict(n.hub.majydz.regler(r.b), ok=True)


def _pas_pendant_la_chaine(n):
    if n.hub.majydz.chaine_active():
        raise ApiError(409, "Une installation de mises à jour est en cours : attends qu'elle se termine.", "occupe")


@route("POST", "/api/maj/paquet", "action", hub=True)
def h_maj_paquet(n, r):
    """Installe un paquet YDZ (.zip) déposé depuis l'interface. Corps : le zip brut."""
    from . import paquet
    import subprocess
    # 1.0.45 (P-01) : déjà vérifié par le serveur AVANT la lecture du corps ; redit ici (défense en profondeur :
    # la route ne doit jamais dépendre d'un seul contrôle, ni d'un appel qui ne passerait pas par server.py).
    exiger_preuve_forte(n, r.ctx, "installer un paquet")
    _pas_pendant_la_chaine(n)
    brut = r.b.get("_brut") or b""

    def redemarrer():
        try:
            subprocess.Popen(["systemctl", "restart", "--no-block", "ydzd"])
        except OSError:
            pass
    try:
        res = paquet.installer(n.base, brut, redemarrer)
    except paquet.ErreurPaquet as ex:
        raise ApiError(400, str(ex), "paquet")
    return res


@route("GET", "/api/maj/sauvegardes", "lecture", hub=True)
def h_maj_sauvegardes(n, r):
    """Historique des paquets installés (sans contenu : dates, noms, versions)."""
    from . import paquet
    return {"sauvegardes": paquet.historique(), "version": config.version()}


@route("POST", "/api/maj/annuler", "action", hub=True)
def h_maj_annuler(n, r):
    """Annule le dernier paquet : remet les fichiers d'avant, puis redémarre ydzd et l'écran.
    1.0.45 (P-01) : revenir en arrière change le code exécuté en root (retour possible vers une version qui avait
    une faille corrigée depuis) : preuve forte."""
    from . import paquet
    exiger_preuve_forte(n, r.ctx, "revenir à une version précédente")
    _pas_pendant_la_chaine(n)
    try:
        return paquet.annuler(n.base, r.str("sauvegarde"), n.hub.relancer_annulation)
    except paquet.ErreurPaquet as ex:
        raise ApiError(409, str(ex), "annulation")


# --- écran, badges ---------------------------------------------------------------------------
@route("GET", "/api/ecran", "lecture", hub=True)          # 1.0.49 (G1-07) : le kiosque n'appelle que ping et billet
def h_screen(n, r):
    return n.hub.screen.status()


@route("POST", "/api/ecran", "action", hub=True)
def h_screen_set(n, r):
    restart = n.hub.screen.set(r.b.get("luminosite"), r.b.get("veille_min"), r.b.get("rotation"))
    return {"ok": True, "redemarrage_kiosque": restart, "ecran": n.hub.screen.status()}


@route("POST", "/api/affichage/test-veille", "action", hub=True)
def h_affichage_test_veille(n, r):
    """1.0.14 : l'écran HDMI passe en veille 10 s (sortie coupée), puis revient tout seul."""
    return n.hub.maison.tester_veille(10)


@route("GET", "/api/affichage", "lecture", hub=True)
def h_affichage(n, r):
    return dict(n.hub.maison.status(n.hub.nodes(n.status())), reglages=n.hub.maison.reglages())


@route("POST", "/api/affichage", "action", hub=True)
def h_affichage_set(n, r):
    # 1.0.65 (A65-03) : ce que l'écran sans code peut voir des photos dépend de ces deux réglages : quelqu'un devant l'écran
    # ne doit pas pouvoir élargir lui-même ce qu'il voit. Code PIN dès qu'il est choisi, seulement si la valeur change.
    actuels = n.hub.maison.reglages()
    if any(k in r.b and r.b[k] != actuels[k] for k in ("galerie_ecran", "cadre_source")):
        exiger_preuve_forte_si_pin(n, r.ctx, "changer les photos que l'écran de la tour montre")
    if "curseur" in r.b:                  # 1.0.12 : écrit dans ydz.conf, comme la rotation, puis relance le kiosque
        n.hub.screen.set_curseur(r.b["curseur"])
    n.hub.maison.regler({k: v for k, v in r.b.items() if k != "curseur"})
    return dict(n.hub.maison.status(n.hub.nodes(n.status())), ok=True, reglages=n.hub.maison.reglages())


# --- réseau de la maison (1.0.10) -----------------------------------------------------------
@route("GET", "/api/appareils", "lecture", hub=True)
def h_appareils(n, r):
    v = n.hub.voisins
    return {"appareils": v.liste(seul=ecran_seul(n, r.ctx)), "maj": (v.res or {}).get("maj"), "nouveaux": v.nouveaux_detail(),
            "suivi": v.reglages_suivi()}


# 1.0.58 : reconnaître un appareil, le suivre, régler l'alerte « inconnu » : code PIN (s'il est choisi), sinon quelqu'un
# devant l'écran ferait taire l'alerte pour son propre appareil, ou suivrait les allées et venues d'un autre.
@route("POST", "/api/appareils/reconnaitre-tout", "action", hub=True)
def h_appareils_tout(n, r):
    exiger_preuve_forte_si_pin(n, r.ctx, "reconnaître les appareils présents")
    v = n.hub.voisins
    nb = v.tout_reconnaitre()
    return {"ok": True, "reconnus": nb, "appareils": v.liste(), "suivi": v.reglages_suivi()}


@route("POST", "/api/appareils/reglages", "action", hub=True)
def h_appareils_reglages(n, r):
    exiger_preuve_forte_si_pin(n, r.ctx, "changer l'alerte des appareils inconnus")
    return {"ok": True, "suivi": n.hub.voisins.regler_suivi(r.b)}


@route("POST", "/api/appareils/(?P<mac>[0-9a-fA-F:]{17})", "action", hub=True)
def h_appareil(n, r):
    v = n.hub.voisins
    if r.b.get("oublier") is True:
        # A58-03 : oublier un appareil reconnu ou suivi efface ces deux réglages (protégés par le code) : même preuve.
        # Oublier un inconnu reste au niveau « action ».
        a = v.connus.get((r.p["mac"] or "").lower()) or {}
        if a.get("connu") is True or a.get("prevenir") is True:
            exiger_preuve_forte_si_pin(n, r.ctx, "oublier un appareil reconnu")
        v.oublier(r.p["mac"])
        return {"ok": True}
    if "connu" in r.b:
        exiger_preuve_forte_si_pin(n, r.ctx, "reconnaître un appareil (ou ne plus le reconnaître)")
        return {"ok": True, "appareil": v.reconnaitre(r.p["mac"], r.b.get("connu"))}
    if "prevenir" in r.b:
        exiger_preuve_forte_si_pin(n, r.ctx, "suivre les allées et venues d'un appareil")
        return {"ok": True, "appareil": v.prevenir(r.p["mac"], r.b.get("prevenir"))}
    if "nom" not in r.b:
        raise ApiError(400, "Indique « nom » (vide pour effacer), « connu », « prevenir » ou « oublier ».", "nom")
    return {"ok": True, "appareil": v.renommer(r.p["mac"], r.b.get("nom"))}


@route("GET", "/api/reseau", "lecture", hub=True)
def h_reseau(n, r):
    return {"reseau_maison": n.hub.reseau_maison(), "pihole": n.hub.reseau.pihole}


@route("POST", "/api/reseau/debit", "action", hub=True)
def h_reseau_debit(n, r):
    return dict(n.hub.reseau.lancer_debit(), ok=True)


@route("POST", "/api/reseau/controle", "action", hub=True)
def h_reseau_controle(n, r):
    """1.0.15 : règle le contrôle réseau horaire, ou en lance un tout de suite (action=lancer)."""
    if r.b.get("action") == "lancer":
        return dict(controle=n.hub.reseau.lancer_controle(), ok=True)
    return dict(controle=n.hub.reseau.regler_controle(r.b), ok=True)


# --- qui utilise le processeur (1.0.62) : niveau « lecture » (écran de la tour, session PIN, hub signé), jamais anonyme
@route("GET", "/api/processus", "lecture", hub=True)
def h_processus(n, r):
    noeud = r.q.get("noeud") or n.name
    if not isinstance(noeud, str) or not re.match(r"^[a-z0-9-]{1,32}$", noeud):
        raise ApiError(400, "Nœud invalide.", "noeud")
    if noeud == n.name:
        return dict(n.processeur.mesurer(), noeud=n.name)
    from .processus import filtrer
    # A62-10 : la réponse d'un autre Pi est refaite champ par champ (genres de la liste, textes et nombres bornés)
    return dict(filtrer(n.hub.agent(noeud, "GET", "/api/agent/processus", timeout=10)), noeud=noeud)


# --- santé (1.0.66) : diagnostic, alimentation, stockage, fiche matériel, agenda de la tour, journal du service ------------
def _noeud_sante(n, v):
    noeud = v if v is not None else n.name
    if not isinstance(noeud, str) or not re.fullmatch(r"[a-z0-9-]{1,32}", noeud):
        raise ApiError(400, "Nœud invalide.", "noeud")
    return noeud


def _sante_agent(n, noeud, methode, chemin, timeout=15, corps=None):
    """Relais vers le Pi demandé. Un Pi resté sur une version plus ancienne ne connaît pas ces routes : on le dit."""
    try:
        return n.hub.agent(noeud, methode, "/api/agent/sante" + chemin, corps or {}, timeout=timeout)
    except ApiError as ex:
        if ex.status == 404 and ex.code == "inconnu":
            raise ApiError(409, "%s n'a pas encore cette fonction : mets d'abord YDZ OS à jour sur ce Pi." % n.hub.aff(noeud),
                           "version")
        raise


@route("GET", "/api/sante", "lecture", hub=True)
def h_sante(n, r):
    from .sante import filtrer_status
    noeud = _noeud_sante(n, r.q.get("noeud"))
    if noeud == n.name:
        return dict(n.sante.status(), noeud=noeud)
    return dict(filtrer_status(_sante_agent(n, noeud, "GET", "")), noeud=noeud)


@route("GET", "/api/sante/diagnostic", "lecture", hub=True)
def h_sante_diag(n, r):
    from .sante import filtrer_diagnostic
    noeud = _noeud_sante(n, r.q.get("noeud"))
    d = n.sante.diagnostic.status() if noeud == n.name else filtrer_diagnostic(_sante_agent(n, noeud, "GET", "/diagnostic"))
    return dict(d, noeud=noeud)


@route("POST", "/api/sante/diagnostic", "action", hub=True)
def h_sante_diag_lancer(n, r):
    """Niveau « action » : l'écran de la tour le lance sans code. Un seul à la fois, un par minute, durée bornée."""
    from .sante import filtrer_diagnostic
    noeud = _noeud_sante(n, r.b.get("noeud"))
    d = n.sante.diagnostic.lancer() if noeud == n.name else filtrer_diagnostic(_sante_agent(n, noeud, "POST", "/diagnostic"))
    return dict(d, ok=True, noeud=noeud)


@route("GET", "/api/sante/fichier", "lecture", hub=True)
def h_sante_fichier(n, r):
    """Le fichier de diagnostic (texte, ou JSON avec ?format=json) : preuve forte dès qu'un code PIN existe. Composé ici, sur
    le hub, à travers la liste blanche de sante.py, même pour un autre Pi."""
    from .photos import Fichier
    from .sante import fichier
    exiger_preuve_forte_si_pin(n, r.ctx, "télécharger le fichier de diagnostic")
    noeud = _noeud_sante(n, r.q.get("noeud"))
    octets, ctype, nom = fichier(_sante_agent(n, noeud, "GET", "/fichier"), n.apps.catalog, n.sys.now(),
                                 "json" if r.q.get("format") == "json" else "texte")
    return Fichier(octets, ctype, {"Content-Disposition": 'attachment; filename="%s"' % nom, "Cache-Control": "no-store"})


@route("GET", "/api/sante/integrite", "lecture", hub=True)
def h_sante_integrite(n, r):
    from .sante import filtrer_integrite
    exiger_preuve_forte_si_pin(n, r.ctx, "voir la liste des fichiers modifiés")
    noeud = _noeud_sante(n, r.q.get("noeud"))
    return dict(filtrer_integrite(_sante_agent(n, noeud, "GET", "/integrite")), noeud=noeud)


@route("POST", "/api/sante/integrite/accepter", "action", hub=True)
def h_sante_accepter(n, r):
    """« J'ai fait ce changement » : la liste affichée (`sig`) devient la référence. Preuve forte STRICTE ; noté au journal
    d'activité comme toute action."""
    from .sante import filtrer_integrite
    exiger_preuve_forte(n, r.ctx, "accepter des fichiers modifiés")
    noeud = _noeud_sante(n, r.b.get("noeud"))
    sig = r.b.get("sig") if isinstance(r.b.get("sig"), str) else ""
    return dict(filtrer_integrite(_sante_agent(n, noeud, "POST", "/integrite/accepter", timeout=60, corps={"sig": sig[:12]})), ok=True, noeud=noeud)


@route("POST", "/api/sante/essai-ecriture", "action", hub=True)
def h_sante_essai(n, r):
    exiger_preuve_forte_si_pin(n, r.ctx, "essayer la vitesse d'écriture du disque")
    return _sante_agent(n, _noeud_sante(n, r.b.get("noeud")), "POST", "/essai-ecriture")


@route("POST", "/api/sante/paquets", "action", hub=True)
def h_sante_paquets(n, r):
    """Compte les paquets en attente d'après les listes locales (simulation) : ni réseau, ni installation."""
    return _sante_agent(n, _noeud_sante(n, r.b.get("noeud")), "POST", "/paquets")


@route("GET", "/api/sante/agenda", "lecture", hub=True)
def h_sante_agenda(n, r):
    return n.hub.agenda_tour.liste()


@route("GET", "/api/sante/journal", "lecture", hub=True)
def h_sante_journal(n, r):
    """Preuve forte STRICTE (même avant le premier code PIN, même sur l'écran) : un journal peut contenir des choses privées."""
    exiger_preuve_forte(n, r.ctx, "lire le journal du service")
    return n.hub.journal_service.lire(r.q.get("service", "ydzd"), r.q.get("gravite", "tout"))


# --- sauvegarde vers le PC (1.0.11) ------------------------------------------------------------------
@route("GET", "/api/sauvegarde", "lecture", hub=True)
def h_sauvegarde(n, r):
    return n.hub.sauvegarde.status(complet=True)         # jamais le mot de passe ; 1.0.62 : comptes rendus des contrôles


@route("POST", "/api/sauvegarde", "action", hub=True)
def h_sauvegarde_set(n, r):
    # 1.0.45 (P-01) : l'archive contient l'état de la tour (dont l'empreinte du code PIN, que 6 à 8 chiffres
    # rendent devinable hors ligne). En changer la DESTINATION demande la preuve forte ; le reste (heure, rythme,
    # marche/arrêt) non.
    if "hote" in r.b or "partage" in r.b:
        exiger_preuve_forte(n, r.ctx, "changer la destination des sauvegardes")
    # 1.0.49 (G1-13) : y ajouter les données des apps (bases, mots de passe de leurs comptes) fait sortir bien plus
    # de la tour : code PIN pour l'activer (le couper reste libre).
    if r.b.get("inclure_donnees_apps") is True:
        exiger_preuve_forte(n, r.ctx, "inclure les données des apps dans la sauvegarde")
    return dict(n.hub.sauvegarde.regler(r.b), ok=True)


@route("POST", "/api/sauvegarde/lancer", "action", hub=True)
def h_sauvegarde_lancer(n, r):
    return dict(n.hub.sauvegarde.lancer(manuel=True), ok=True)


@route("POST", "/api/sauvegarde/verifier", "action", hub=True)
def h_sauvegarde_verifier(n, r):
    """1.0.58 : relire la dernière sauvegarde sur le PC et la déchiffrer (ou annuler la vérification en cours). Code PIN
    s'il est choisi : la relecture se lance en tâche de fond et occupe le PC ; l'annuler retarde la preuve qu'elle est bonne."""
    exiger_preuve_forte_si_pin(n, r.ctx, "vérifier la sauvegarde (ou annuler la vérification)")
    if r.b.get("annuler") is True:
        return dict(n.hub.sauvegarde.annuler_verification(), ok=True)
    return dict(n.hub.sauvegarde.verifier(manuel=True), ok=True)


@route("POST", "/api/sauvegarde/preparer-pc", "action", hub=True)
def h_sauvegarde_pc(n, r):
    """Script PowerShell pour le PC : seul endroit où le mot de passe du compte ydz-sauvegarde apparaît.
    1.0.45 (P-01) : il montre aussi la phrase qui déchiffre l'archive (état de la tour) : preuve forte."""
    exiger_preuve_forte(n, r.ctx, "voir la phrase de chiffrement des sauvegardes")
    return dict(n.hub.sauvegarde.preparer_pc(r.b.get("nouveau_mot_de_passe") is True), ok=True)


# --- notifications Discord / ntfy (1.0.11) ------------------------------------------------------------
@route("GET", "/api/notifications", "lecture", hub=True)
def h_notifs(n, r):
    return n.hub.notifs.status(ecran=ecran_seul(n, r.ctx))      # adresse du webhook masquée ; 1.0.74 : sujet ntfy aussi, sans code


@route("POST", "/api/notifications", "action", hub=True)
def h_notifs_set(n, r):
    # 1.0.49 (G1-13) : les alertes racontent la vie de la tour (connexions, appareils, sauvegardes). En changer la
    # DESTINATION (webhook Discord, serveur ou sujet ntfy choisis) demande le code PIN. Allumer/couper un canal,
    # effacer le webhook ou tirer un nouveau sujet au hasard (sujet vide) restent libres.
    b = r.b
    if b.get("discord") not in (None, "", _masque_notifs()) or "ntfy_serveur" in b \
            or b.get("ntfy_sujet") not in (None, ""):
        exiger_preuve_forte(n, r.ctx, "changer la destination des notifications")
    n.hub.notifs.regler(r.b)
    return dict(n.hub.notifs.status(ecran=ecran_seul(n, r.ctx)), ok=True)


def _masque_notifs():
    from .notifs import MASQUE
    return MASQUE


@route("POST", "/api/notifications/test", "action", hub=True)
def h_notifs_test(n, r):
    return n.hub.notifs.tester(r.str("canal"))


@route("GET", "/api/minecraft", "lecture", hub=True)       # 1.0.49 (G1-07) : joueurs, adresse ; l'espace visiteurs lit son fichier
def h_minecraft(n, r):
    return {"minecraft": n.hub.minecraft.etat}


# --- accès à distance, historique, journal d'activité (1.0.12) -----------------------------------------------
@route("GET", "/api/acces", "lecture", hub=True)
def h_acces(n, r):
    return n.hub.acces.status()


@route("POST", "/api/acces", "action", hub=True)
def h_acces_set(n, r):
    if "https" in r.b:
        # 1.0.49 (G1-13) : activer les adresses HTTPS ouvre la tour (et les apps) au tailnet ; les couper prive Justin
        # de son accès à distance. Les deux demandent le code PIN. « Réappliquer » (corps vide) reste libre.
        exiger_preuve_forte(n, r.ctx, "activer ou couper les adresses HTTPS")
        return dict(n.hub.acces.regler(r.b["https"]), ok=True)
    n.hub.acces.lire(forcer=True)          # 1.0.58 : « Vérifier » relit aussi la date d'expiration de la clé
    n.hub.acces.appliquer()
    return dict(n.hub.acces.status(), ok=True)


# --- espace visiteurs (1.0.16) : lecture protégée (le lien avec secret n'est rendu qu'à une session) ---
@route("GET", "/api/visiteur", "lecture", hub=True)
def h_visiteur(n, r):
    if r.q.get("complet") == "1" and n.hub.auth.pin_set:
        exiger_preuve_forte(n, r.ctx, "voir le lien secret des visiteurs")
    return _visiteur(n, r, n.hub.visiteur.status_complet())


def _visiteur(n, r, d):
    """A73-20 : l'écran de la tour sans code ne lit ni le lien secret (celui de la page d'état en est la suite), ni ce que la page d'état montre."""
    return dict({k: v for k, v in d.items() if k != "page"}, lien_public=None, lien_cache=True) if n.hub.auth.pin_set and ecran_seul(n, r.ctx) else d


@route("POST", "/api/visiteur", "action", hub=True)
def h_visiteur_set(n, r):
    # 1.0.49 (G1-13) : ouvrir l'espace visiteurs publie un lien sur Internet (Tailscale funnel), et l'adresse affichée
    # aux visiteurs est choisie ici : code PIN. FERMER reste libre, comme l'interrupteur d'arrêt /api/visiteur/couper
    # (fermer n'expose rien ; le bloquer ne protégerait de rien puisque « couper » fait la même chose).
    if r.b.get("actif") or "app" in r.b or "page" in r.b:
        exiger_preuve_forte(n, r.ctx, "ouvrir l'espace visiteurs ou changer ce qu'il affiche")
    if "actif" in r.b:
        return dict(_visiteur(n, r, n.hub.visiteur.regler(bool(r.b["actif"]))), ok=True)
    if "app" in r.b:
        return dict(_visiteur(n, r, n.hub.visiteur.regler_adresse(r.str("app"), r.str("adresse"))), ok=True)
    if "page" in r.b:                                        # 1.0.73 : la page d'état : ce qu'elle montre, champ par champ
        return dict(_visiteur(n, r, n.hub.visiteur.regler_page(r.b["page"])), ok=True)
    return dict(_visiteur(n, r, n.hub.visiteur.status_complet()), ok=True)


@route("POST", "/api/visiteur/lien", "action", hub=True)
def h_visiteur_lien(n, r):
    return dict(_visiteur(n, r, n.hub.visiteur.roter()), ok=True)


@route("POST", "/api/visiteur/couper", "action", hub=True)
def h_visiteur_couper(n, r):
    return dict(_visiteur(n, r, n.hub.visiteur.couper()), ok=True)


# --- agenda du jour (iCloud, lecture seule), rappels, Wi-Fi invités (1.0.18) ------------------------------
@route("GET", "/api/agenda", "lecture", hub=True)
def h_agenda(n, r):
    # 1.0.49 : l'adresse complète d'un calendrier public vaut un mot de passe : seulement avec la preuve forte
    return n.hub.agenda.status_complet(avec_url=preuve_forte(n, r.ctx, activite=False))


@route("POST", "/api/agenda", "action", hub=True)
def h_agenda_set(n, r):
    a = r.b.get("action")
    if a == "ajouter":
        return dict(n.hub.agenda.ajouter(r.str("url"), r.str("nom")), ok=True)
    if a == "retirer":
        return dict(n.hub.agenda.retirer(r.str("id")), ok=True)
    if a == "alerte":
        return dict(n.hub.agenda.regler_alerte(r.b.get("minutes")), ok=True)
    raise ApiError(400, "Action inconnue (ajouter, retirer, alerte).", "action")


@route("GET", "/api/rappels", "lecture", hub=True)
def h_rappels(n, r):
    return n.hub.rappels.status()


@route("POST", "/api/rappels", "action", hub=True)
def h_rappels_set(n, r):
    a = r.b.get("action")
    if a == "ajouter":
        return dict(n.hub.rappels.ajouter(r.str("texte")), ok=True)
    if a == "basculer":
        return dict(n.hub.rappels.basculer(r.str("id")), ok=True)
    if a == "retirer":
        return dict(n.hub.rappels.retirer(r.str("id")), ok=True)
    if a == "vider":
        return dict(n.hub.rappels.vider_faits(), ok=True)
    raise ApiError(400, "Action inconnue (ajouter, basculer, retirer, vider).", "action")


@route("GET", "/api/wifi-invite", "lecture", hub=True)
def h_wifi_invite(n, r):
    return n.hub.wifi_invite.status()                    # jamais le mot de passe, jamais le QR


@route("GET", "/api/wifi-invite/qr", "lecture", hub=True)
def h_wifi_invite_qr(n, r):
    """1.0.68 : le QR encode le mot de passe : servi au SEUL écran de la tour (jamais au réseau, même avec une session), et
    seulement pendant les minutes que Justin a ouvertes avec son code."""
    if not r.ctx.get("local"):
        raise ApiError(403, "La carte Wi-Fi se montre seulement sur l'écran de la tour.", "ecran_seulement")
    return n.hub.wifi_invite.qr()


@route("POST", "/api/wifi-invite", "action", hub=True)
def h_wifi_invite_set(n, r):
    """1.0.68 : saisir le réseau ou montrer la carte : preuve forte STRICTE (session PIN ou CLI root), même sur l'écran.
    Effacer : preuve forte dès qu'un code existe. Cacher la carte : niveau « action » (un toucher sur l'écran)."""
    a, w = r.b.get("action"), n.hub.wifi_invite
    if a == "cacher" and set(r.b) == {"action"}:
        out = w.cacher()
    elif a == "note_vue" and set(r.b) == {"action"}:
        exiger_preuve_forte(n, r.ctx, "fermer cette note")   # B68-05 : ni l'écran seul, ni un jeton
        if not w.note_vue():
            r.ctx["pas_de_journal"] = True                   # déjà lue : rien à écrire
        out = w.status()
    elif a == "montrer" and set(r.b) <= {"action", "clair"}:
        exiger_preuve_forte(n, r.ctx, "montrer la carte Wi-Fi")
        clair = r.b.get("clair", False)
        if not n.hub.maison.nuit()["en_cours"]:
            n.hub.screen.activity()
            n.hub.maison._ecrire_nuit()
        out = w.montrer(clair)
    elif r.b == {"ssid": ""}:
        exiger_preuve_forte_si_pin(n, r.ctx, "effacer le Wi-Fi invités")
        out = w.regler(r.b)
    elif "action" in r.b:
        raise ApiError(400, "Action inconnue (montrer, cacher, note_vue).", "action")
    else:
        exiger_preuve_forte(n, r.ctx, "enregistrer le Wi-Fi invités")
        out = w.regler(r.b)
    n.hub.publier()
    c = out["carte"]                      # A68-07 : la vérité : affichée maintenant, ou en attente et pourquoi
    return dict(out, ok=True, ecran_absent=not n.hub.ecran_vivant.present(), affichee=bool(c and c["fin"]),
                attente_raison=w.raison() if c and not c["fin"] else None)


# --- agents assistants + Canal Claude (1.0.19) -----------------------------------------------------------
@route("GET", "/api/agents", "lecture", hub=True)
def h_agents(n, r):
    """Roster, état des agents, réglages du cerveau et du Canal Claude. Jamais de secret en clair :
    la clé d'API et la clé du canal sont masquées (mises à nu seulement par les routes « action »)."""
    out = n.hub.agents.status()
    # La clé du Canal Claude n'est donnée qu'à l'écran local ou à une session PIN (jamais anonyme).
    if r.ctx.get("local") or r.ctx.get("sig") or n.hub.auth.valid(r.ctx.get("token")):
        out["canal"] = n.hub.agents.canal_status(avec_secret=True)
    return out


@route("POST", "/api/agents", "action", hub=True)
def h_agents_action(n, r):
    a = r.b.get("action")
    ag = n.hub.agents
    if a == "creer":
        return dict(agent=ag.creer(r.str("nom")), ok=True)
    if a == "configurer":
        return dict(agent=ag.configurer(r.str("id"), r.b), ok=True)
    if a == "supprimer":
        return dict(ag.supprimer(r.str("id")), ok=True)
    if a == "apparence":                              # 1.0.72 : nom affiché, couleur, bureau (listes fermées), ou « remettre d'origine »
        return dict(agent=ag.apparence(r.b), ok=True)
    if a == "tache":
        return dict(ag.assigner(r.str("id"), r.str("tache")), ok=True)
    if a == "annuler":
        return dict(ag.annuler(r.str("id")), ok=True)
    if a == "canal":
        if "serveur" in r.b:                          # 1.0.50 (A49-06) : comme le serveur ntfy des notifications
            exiger_preuve_forte(n, r.ctx, "changer le serveur du Canal Claude")
        return dict(ag.regler_canal(r.b), ok=True)
    if a == "bureaux":
        return dict(bureaux=ag.regler_bureaux(r.b), ok=True)
    # 1.0.48 : mission d'équipe (une demande pour toute l'équipe ; agents en LECTURE SEULE, comme pour une tâche)
    if a == "mission":
        return ag.lancer_mission(r.str("tache"))
    if a == "mission_annuler":
        return ag.annuler_mission()
    if a == "mission_effacer":
        return ag.effacer_mission()
    # 1.0.56 : une mission programmée fait travailler le modèle sans personne devant (avec une API en ligne payante,
    # c'est de l'argent) : une fois un code PIN choisi, l'écran seul ne peut ni en créer ni en changer.
    if a == "programme_regler":
        exiger_preuve_forte_si_pin(n, r.ctx, "programmer une mission des agents")
        return dict(ag.regler_programme(r.b), ok=True)
    if a == "programme_supprimer":
        exiger_preuve_forte_si_pin(n, r.ctx, "supprimer une mission programmée")
        return dict(ag.supprimer_programme(r.str("id")), ok=True)
    if a == "memoire_effacer":
        return dict(ag.effacer_memoire(r.b), ok=True)
    if a == "memoire_regler":
        return dict(ag.regler_memoire(r.b), ok=True)
    raise ApiError(400, "Action inconnue (creer, configurer, supprimer, tache, annuler, canal, bureaux, mission, "
                        "mission_annuler, mission_effacer, programme_regler, programme_supprimer, memoire_effacer, "
                        "memoire_regler).", "action")


@route("POST", "/api/agents/cerveau", "action", hub=True)
def h_agents_cerveau(n, r):
    # 1.0.49 (G1-04) : tout ce qui décide OÙ part la clé d'API (adresse, clé, passage en ligne) demande le code PIN,
    # même sur l'écran de la tour. Changer le modèle local ou revenir en « local » reste au niveau « action ».
    b = r.b
    if "online_base" in b or "online_cle" in b or b.get("mode") == "online" or b.get("online_actif") is True:
        exiger_preuve_forte(n, r.ctx, "régler l'API en ligne des agents")
    # 1.0.56 (A56-09) : en ligne, le modèle choisi décide du prix de chaque appel (missions programmées comprises)
    if "modele" in b and b.get("mode") != "local" and n.hub.agents.cerveau_reglages().get("mode") == "online":
        exiger_preuve_forte(n, r.ctx, "changer le modèle de l'API en ligne des agents")
    return dict(n.hub.agents.regler_cerveau(r.b), ok=True)


# --- musique de la tour (1.0.45) : le téléphone choisit, l'écran de la tour joue (voir ydz/musique.py) ----------
@route("GET", "/api/musique", "lecture", hub=True)
def h_musique(n, r):
    return n.hub.musique.status()


@route("POST", "/api/musique", "action", hub=True)
def h_musique_set(n, r):
    """Niveau « action » ordinaire (session PIN ou écran local), sans preuve forte : rien n'est exécuté ici.
    « rapport » n'est accepté que de l'écran de la tour (jeton ou cookie de l'écran, voir server._ctx)."""
    etat, pour_ecran = n.hub.musique.agir(r.b, ecran=bool(r.ctx.get("ecran")),
                                          client=r.ctx.get("client") or ("local" if r.ctx.get("local") else "?"))
    if pour_ecran and n.events.listeners:
        # l'écran (et les autres appareils) voient la commande tout de suite, sans attendre le prochain tour de boucle
        try:
            n.events.publish("etat", n.hub.snapshot(n.status()))
        except Exception:
            pass
    return dict(etat, ok=True)


# --- favoris épinglés, thème par défaut, playlists (1.0.74) : ydz/favoris.py, ydz/playlists.py. Lire : « lecture » ; changer : « action »
# (l'écran de la tour ou une session PIN), sans preuve forte : des choix dans des listes fermées, un nom affiché, rien d'exécuté. Un favori
# ne donne aucun droit : il se rejoue par la route ordinaire. Ni le mode Invités (liste blanche d'invites.py), ni un invité temporaire, ni un
# jeton Siri, ni l'espace visiteurs, ni un autre Pi (RE_JAMAIS_PAIR) n'ont ces routes.
@route("GET", "/api/favoris", "lecture", hub=True)
def h_favoris(n, r):
    return n.hub.favoris.status(ecran=ecran_seul(n, r.ctx))


@route("POST", "/api/favoris", "action", hub=True)
def h_favoris_set(n, r):
    n.hub.favoris.agir(r.b, client=_client(r), ecran=ecran_seul(n, r.ctx))
    n.hub.publier()
    return dict(h_favoris(n, r), ok=True)


@route("GET", "/api/apparence", "lecture", hub=True)
def h_apparence(n, r):
    return n.hub.apparence.status()


@route("POST", "/api/apparence", "action", hub=True)
def h_apparence_set(n, r):
    etat = n.hub.apparence.agir(r.b, client=_client(r))
    n.hub.publier()
    return dict(etat, ok=True)


@route("GET", "/api/playlists", "lecture", hub=True)
def h_playlists(n, r):
    return n.hub.playlists.status()


@route("POST", "/api/playlists", "action", hub=True)
def h_playlists_set(n, r):
    etat = n.hub.playlists.agir(r.b, client=_client(r))
    n.hub.publier()
    return dict(etat, ok=True)


# --- disposition de l'accueil (1.0.75) : ydz/accueil.py. Mêmes niveaux et mêmes refus que les favoris. L'écran sans code n'arrange que l'écran.
@route("GET", "/api/accueil", "lecture", hub=True)
def h_accueil(n, r):
    return n.hub.accueil.status(ecran=ecran_seul(n, r.ctx))


@route("POST", "/api/accueil", "action", hub=True)
def h_accueil_set(n, r):
    if r.b.get("appareil") != "ecran":
        exiger_preuve_forte(n, r.ctx, "arranger l'accueil de tes autres appareils")
    n.hub.accueil.agir(r.b, client=_client(r))
    n.hub.publier()
    return dict(h_accueil(n, r), ok=True)


# --- minuteur et réveil (1.0.57) : le téléphone ou l'écran règle, l'écran de la tour sonne (voir ydz/horloge.py) ------
@route("GET", "/api/horloge", "lecture", hub=True)
def h_horloge(n, r):
    """Lue aussi par l'écran de la tour pendant sa veille (flux coupé) : une sonnerie doit le réveiller."""
    if r.ctx.get("ecran"):
        n.hub.ecran_vivant.signe_de_vie()
    return n.hub.horloge.status()


@route("POST", "/api/horloge", "action", hub=True)
def h_horloge_set(n, r):
    """Niveau « action » ordinaire (écran local ou session PIN), sans preuve forte : rien n'est exécuté, rien de coûteux
    ni de sensible ; tailles et nombres bornés dans ydz/horloge.py."""
    # A57-05 : débit par client (adresse ; l'écran local compte pour un client)
    etat, pour_ecran = n.hub.horloge.agir(r.b, client=r.ctx.get("client") or ("local" if r.ctx.get("local") else "?"))
    if pour_ecran and n.events.listeners:
        try:
            n.events.publish("etat", n.hub.snapshot(n.status()))
        except Exception:
            pass
    return dict(etat, ok=True)


# --- vie quotidienne (1.0.63) : rappels récurrents et datés (voir ydz/quotidien.py) -------------------------------
@route("GET", "/api/quotidien", "lecture", hub=True)
def h_quotidien(n, r):
    return dict(n.hub.quotidien.status(), revision=journee.dates(n.hub)["revision"])


@route("POST", "/api/quotidien", "action", hub=True)
def h_quotidien_set(n, r):
    """Niveau « action » ordinaire (écran de la tour ou session PIN), sans preuve forte : un rappel n'est qu'un texte
    affiché, rien n'est exécuté ; tailles, nombres et listes fermées vérifiés dans ydz/quotidien.py ; débit par client."""
    etat = n.hub.quotidien.agir(r.b, client=r.ctx.get("client") or ("local" if r.ctx.get("local") else "?"))
    if n.events.listeners:
        try:
            n.events.publish("etat", n.hub.snapshot(n.status()))
        except Exception:
            pass
    return dict(etat, revision=journee.dates(n.hub)["revision"], ok=True)


# --- écran vivant (1.0.68) : messages, télécommande, carrousel, veilleuse (ydz/ecran_vivant.py) ; post-it, comptes à rebours,
# minuteurs favoris (ydz/tableau.py) ; mode Invités (ydz/invites.py). Lecture : « lecture » ; agir : « action » (l'écran de la
# tour ou une session PIN) : rien n'est exécuté, ce ne sont que des textes et des choix dans des listes fermées.
def _client(r):
    return r.ctx.get("client") or ("local" if r.ctx.get("local") else "?")


@route("GET", "/api/ecran-vivant", "lecture", hub=True)
def h_ecran_vivant(n, r):
    etat = n.hub.ecran_vivant.status()
    return dict(etat, file=[], non_montres=[]) if ecran_seul(n, r.ctx) else etat


@route("POST", "/api/ecran-vivant", "action", hub=True)
def h_ecran_vivant_set(n, r):
    """« Réveiller l'écran » demande la session PIN (preuve forte stricte). La télécommande et la veilleuse n'écrivent rien sur
    le disque, pas même au journal."""
    from .ecran_vivant import SANS_JOURNAL
    a = r.b.get("action")
    if isinstance(a, str) and a in SANS_JOURNAL:
        r.ctx["pas_de_journal"] = True
    fort = False
    if a == "message" and r.b.get("reveiller") is True:
        exiger_preuve_forte(n, r.ctx, "réveiller l'écran avec un message")
        fort = True
    etat, plus = n.hub.ecran_vivant.agir(r.b, client=_client(r), reveil_permis=fort)
    n.hub.publier()
    if ecran_seul(n, r.ctx):
        etat = dict(etat, file=[], non_montres=[])
    return dict(etat, ok=True, **plus)


@route("GET", "/api/tableau", "lecture", hub=True)
def h_tableau(n, r):
    return n.hub.tableau.status()


@route("POST", "/api/tableau", "action", hub=True)
def h_tableau_set(n, r):
    etat = n.hub.tableau.agir(r.b, client=_client(r))
    n.hub.publier()
    return dict(etat, ok=True)


# --- quotidien, suite (1.0.69) : liste de courses, Pomodoro, soleil et lune, alertes météo, résumé du soir, export .ics.
# Lire : « lecture » ; changer : « action » (l'écran de la tour ou une session PIN), sans preuve forte : des textes affichés, des
# choix dans des listes fermées, aucune destination, rien d'exécuté. En mode Invités, l'écran n'a accès à aucune de ces routes.
# Chaque réponse porte la `revision` de son bloc (ydz/journee.py) : une page ne relit que quand celle de l'état change.
@route("GET", "/api/courses", "lecture", hub=True)
def h_courses(n, r):
    return journee.courses(n.hub)


@route("POST", "/api/courses", "action", hub=True)
def h_courses_set(n, r):
    if r.b.get("action") == "cocher":
        r.ctx["pas_de_journal"] = True                 # un article coché n'écrit que la liste, pas une ligne de journal
    _, plus = n.hub.courses.agir(r.b, client=_client(r))
    n.hub.publier()
    return dict(journee.courses(n.hub), ok=True, **plus)


@route("GET", "/api/pomodoro", "lecture", hub=True)
def h_pomodoro(n, r):
    return journee.pomodoro(n.hub)


@route("POST", "/api/pomodoro", "action", hub=True)
def h_pomodoro_set(n, r):
    n.hub.pomodoro.agir(r.b, client=_client(r))
    n.hub.publier()
    return dict(journee.pomodoro(n.hub), ok=True)


@route("GET", "/api/ciel", "lecture", hub=True)
def h_ciel(n, r):
    return journee.ciel(n.hub)


@route("POST", "/api/ciel", "action", hub=True)
def h_ciel_set(n, r):
    n.hub.ciel.agir(r.b, client=_client(r))
    n.hub.publier()
    return dict(journee.ciel(n.hub), ok=True)


@route("GET", "/api/resume-soir", "lecture", hub=True)
def h_resume_soir(n, r):
    """Avec l'aperçu : ce que le message dirait maintenant."""
    return dict(journee.soir(n.hub), apercu=n.hub.resume_soir.apercu())


@route("POST", "/api/resume-soir", "action", hub=True)
def h_resume_soir_set(n, r):
    n.hub.resume_soir.agir(r.b, client=_client(r))
    n.hub.publier()
    return dict(journee.soir(n.hub), ok=True)


@route("GET", "/api/quotidien/ics", "lecture", hub=True)
def h_quotidien_ics(n, r):
    """Les rappels, réveils qui se répètent et anniversaires, en .ics (ydz/ics.py). Composé à la demande, jamais écrit sur le
    disque, jamais publié à une adresse : il faut une session PIN ou l'écran de la tour."""
    from .ics import NOM, fichier
    from .photos import Fichier
    return Fichier(fichier(n.hub), "text/calendar; charset=utf-8",
                   {"Content-Disposition": 'attachment; filename="%s"' % NOM, "Cache-Control": "no-store"})


# --- serveurs de jeu (1.0.70) : ydz/jeux.py. Lire : « lecture ». Agir : « action » pour ce qui ne change rien au serveur (dire un message,
# demander les joueurs, enregistrer le monde) ; preuve forte STRICTE pour le reste (jeux.FORTES), même sur l'écran de la tour. Démarrer,
# arrêter et lire le journal passent par les routes des apps. Ni l'espace visiteurs, ni le mode Invités, ni un jeton Siri n'y ont accès.
@route("GET", "/api/jeux", "lecture", hub=True)
def h_jeux(n, r):
    return n.hub.jeux.status()


@route("POST", "/api/jeux", "action", hub=True)
def h_jeux_set(n, r):
    texte = n.hub.jeux.agir(r.b, _client(r), lambda quoi: exiger_preuve_forte(n, r.ctx, quoi))
    n.hub.publier()
    return dict(n.hub.jeux.status(), ok=True, texte=texte)


# --- routines et automatisations (1.0.71) : ydz/routines.py, automatismes.py, presence.py, pc_auto.py, archive_photos.py.
#   /api/routines  lire : « lecture » (l'écran sans code n'a que les boutons marqués pour lui). Agir : « action » ; lancer une routine marquée,
#                  arrêter et suspendre depuis l'écran ; tout le reste demande la preuve forte STRICTE (Routines.agir).
#   /api/presence  lire ET régler : preuve forte stricte (allées et venues : personnel).
#   /api/pc-auto   lire : « lecture » (l'écran sans code n'a que les horaires) ; régler : preuve forte stricte.
# Ni l'espace visiteurs, ni le mode Invités, ni les autres Pi n'y ont accès ; un jeton Siri n'a que /api/raccourci/routine.
@route("GET", "/api/routines", "lecture", hub=True)
def h_routines(n, r):
    if ecran_seul(n, r.ctx) or r.q.get("boutons") == "1":
        b = n.hub.routines.boutons()
        return dict(b or {"ecran": []}, reduit=True, suspendu=n.hub.routines.suspendu(), revision=empreinte(b) if b else None)
    return dict(n.hub.routines.status(), **n.hub.automatismes.status())


@route("POST", "/api/routines", "action", hub=True)
def h_routines_set(n, r):
    fort = not ecran_seul(n, r.ctx)
    texte = n.hub.routines.agir(r.b, _client(r), lambda quoi: exiger_preuve_forte(n, r.ctx, quoi), fort, n.hub.automatismes)
    n.hub.publier()
    return dict(h_routines(n, r), ok=True, texte=texte)


@route("GET", "/api/presence", "lecture", hub=True)
def h_presence(n, r):
    if ecran_seul(n, r.ctx):                              # lire ne repousse pas le verrou d'inactivité
        exiger_preuve_forte(n, r.ctx, "voir les allées et venues de ton téléphone")
    return n.hub.presence.status()


@route("POST", "/api/presence", "action", hub=True)
def h_presence_set(n, r):
    exiger_preuve_forte(n, r.ctx, "régler le suivi de ton téléphone")
    n.hub.presence.agir(r.b, client=_client(r))
    return dict(n.hub.presence.status(), ok=True)


@route("GET", "/api/pc-auto", "lecture", hub=True)
def h_pc_auto(n, r):
    return n.hub.pc_auto.status(reduit=ecran_seul(n, r.ctx))      # A71-16 : « une session est ouverte » dit si quelqu'un est là


@route("POST", "/api/pc-auto", "action", hub=True)
def h_pc_auto_set(n, r):
    exiger_preuve_forte(n, r.ctx, "régler ce que la tour fait de ton PC")
    texte = n.hub.pc_auto.agir(r.b, client=_client(r))
    return dict(n.hub.pc_auto.status(), ok=True, texte=texte)


# --- scène, jeux et progression (1.0.72) : ydz/scene.py. Lire : « lecture » ; agir : « action » (l'écran de la tour ou une session PIN), sans
# preuve forte : des choix dans des listes fermées, des nombres bornés, un texte affiché. Le mode Invités n'a aucune de ces routes ; ni
# l'espace visiteurs, ni un jeton Siri, ni un autre Pi du labo (RE_JAMAIS_PAIR). Effacer les records demande le code.
@route("GET", "/api/scene", "lecture", hub=True)
def h_scene(n, r):
    return n.hub.scene.status()


@route("POST", "/api/scene", "action", hub=True)
def h_scene_set(n, r):
    from .scene import SANS_JOURNAL as muettes
    s, a = n.hub.scene, r.b.get("action")
    if isinstance(a, str) and a in muettes:
        r.ctx["pas_de_journal"] = True                 # du jeu : pas une ligne au journal d'activité
    if a == "records_effacer":                          # A72-05 : pas d'un simple toucher sur l'écran de la tour
        exiger_preuve_forte_si_pin(n, r.ctx, "effacer les records")
    etat, texte = s.agir(r.b, client=_client(r))
    if a not in ("caresse", "record"):
        n.hub.publier()
    return dict(etat, ok=True, texte=texte)


@route("GET", "/api/scene/bulletin", "lecture", hub=True)
def h_scene_bulletin(n, r):
    return n.hub.scene.bulletin(r.q.get("jour"))


@route("GET", "/api/scene/annee", "lecture", hub=True)
def h_scene_annee(n, r):
    return n.hub.scene.annee(r.q.get("annee"))


@route("GET", "/api/invites", "lecture", hub=True)
def h_invites(n, r):
    return n.hub.invites.status()


@route("POST", "/api/invites", "action", hub=True)
def h_invites_set(n, r):
    """L'écran peut l'allumer ; le quitter (ou en changer la durée) y demande le code quand un code existe."""
    etat = n.hub.invites.regler(r.b, seul=ecran_seul(n, r.ctx), client=_client(r),
                                exiger=lambda quoi: exiger_preuve_forte(n, r.ctx, quoi))
    n.hub.publier()
    return dict(etat, ok=True)


# --- données 4G (1.0.59) : compteur, forfait, mode économie (voir ydz/donnees.py) -----------------------------------
@route("GET", "/api/donnees", "lecture", hub=True)
def h_donnees(n, r):
    return n.hub.donnees.status()


@route("POST", "/api/donnees", "action", hub=True)
def h_donnees_set(n, r):
    """Niveau « action » : forfait, économie de données. Rien n'est exécuté ; valeurs bornées ; débit par client."""
    return dict(n.hub.donnees.regler(r.b, client=r.ctx.get("client") or ("local" if r.ctx.get("local") else "?")),
                ok=True)


# --- modes en un bouton (1.0.59) : Nuit, Absent, Cinéma, Normal (voir ydz/modes.py) ------------------------------
@route("GET", "/api/mode", "lecture", hub=True)
def h_mode(n, r):
    return n.hub.modes.status(complet=True)


@route("POST", "/api/mode", "action", hub=True)
def h_mode_set(n, r):
    """Niveau « action » : l'écran de la tour peut le faire sans code. Un mode ne touche aucun réglage protégé par la
    preuve forte (voir ydz/modes.py) ; nom de mode et durée pris dans des listes fermées ; débit par client."""
    out = n.hub.modes.agir(r.b, client=r.ctx.get("client") or ("local" if r.ctx.get("local") else "?"),
                           par=("ecran",) if ecran_seul(n, r.ctx) else ())      # 1.0.71 (A71-15) : une automatisation saura d'où il vient
    if n.events.listeners:
        try:
            n.events.publish("etat", n.hub.snapshot(n.status()))
        except Exception:
            pass
    return dict(out, ok=True)


# --- cadre photo (1.0.60) : les photos sur l'écran de la tour (voir ydz/photos.py) ----------------------------------
# Lecture : « lecture » (session PIN, écran de la tour, ou hub signé) : jamais anonyme, jamais l'espace visiteurs (il a
# son propre serveur, qui ne connaît pas ces routes). Écrire ou effacer des fichiers sur la tour : « action » ET la preuve
# forte dès qu'un code PIN est choisi (l'écran seul ne suffit plus alors).
def ecran_seul(n, ctx):
    """1.0.65 (A65-03) : l'appelant lit seulement parce qu'il est l'écran de la tour (pas de session PIN) : il ne voit des
    photos que ce que le réglage « Galerie sur l'écran de la tour » permet. Lire ne repousse pas le verrou d'inactivité."""
    return not preuve_forte(n, ctx, activite=False)


@route("GET", "/api/photos", "lecture", hub=True)
def h_photos(n, r):
    return n.hub.photos.liste(ecran=ecran_seul(n, r.ctx))


@route("GET", "/api/photos/(?P<id>[0-9a-f]{32})", "lecture", hub=True)
def h_photo(n, r):
    """Le fichier lui-même (server.py l'envoie tel quel : type d'après l'analyse faite à l'ajout, nosniff, inline)."""
    return n.hub.photos.lire(r.p["id"], ecran=ecran_seul(n, r.ctx))


@route("GET", "/api/photos/(?P<id>[0-9a-f]{32})/vignette", "lecture", hub=True)
def h_photo_vignette(n, r):
    """1.0.65 (A65-05) : la petite image d'une photo (JPEG de 360 px au plus) : même niveau et même filtre que la photo."""
    return n.hub.photos.lire_vignette(r.p["id"], ecran=ecran_seul(n, r.ctx))


def autoriser_vignette(n, ctx):
    """Écrire une vignette : la même preuve qu'ajouter une photo, mais SANS repousser le verrou d'inactivité : la page
    Réglages les fabrique en tâche de fond, et une tâche de fond ne doit pas garder une session ouverte. Fait par server.py
    avant de lire le corps, puis redit par la route."""
    if n.hub.auth.pin_set and not preuve_forte(n, ctx, activite=False):
        exiger_preuve_forte(n, ctx, "ajouter des photos sur la tour")


@route("POST", "/api/photos/(?P<id>[0-9a-f]{32})/vignette", "lecture", hub=True)
def h_photo_vignette_ajouter(n, r):
    """Corps : le JPEG brut fabriqué par le navigateur (60 Ko au plus). Niveau « lecture » ET autoriser_vignette : voir
    ci-dessus. Pas de ligne au journal d'activité (une par photo : il serait noyé)."""
    r.ctx["pas_de_journal"] = True
    autoriser_vignette(n, r.ctx)
    brut = r.b.get("_brut")
    if not isinstance(brut, (bytes, bytearray)) or not brut:
        raise ApiError(400, "Envoie la vignette telle quelle.", "photo_vide")
    return dict(n.hub.photos.ajouter_vignette(r.p["id"], brut), ok=True)


def autoriser_envoi_photo(n, ctx):
    """Contrôles d'un envoi de photo, faits par server.py AVANT de lire le corps (12 Mo), puis redits par la route."""
    exiger_preuve_forte_si_pin(n, ctx, "ajouter des photos sur la tour")


@route("POST", "/api/photos", "action", hub=True)
def h_photos_ajouter(n, r):
    """Corps : le fichier brut (un seul par requête). Le nom d'origine n'est jamais transmis ni utilisé."""
    autoriser_envoi_photo(n, r.ctx)          # défense en profondeur : server.py l'a déjà vérifié avant la lecture
    brut = r.b.get("_brut")
    if not isinstance(brut, (bytes, bytearray)) or not brut:
        raise ApiError(400, "Envoie le fichier de la photo tel quel (un seul par envoi).", "photo_vide")
    return dict(n.hub.photos.ajouter(brut), ok=True)


@route("POST", "/api/photos/supprimer", "action", hub=True)
def h_photos_supprimer(n, r):
    """{"id": "<32 hex>"} ou {"tout": true}."""
    exiger_preuve_forte_si_pin(n, r.ctx, "retirer des photos de la tour")
    if r.b.get("tout") is True:
        return dict(n.hub.photos.supprimer(tout=True), ok=True)
    return dict(n.hub.photos.supprimer(r.b.get("id")), ok=True)


@route("POST", "/api/photos/albums", "action", hub=True)
def h_photos_albums(n, r):
    """1.0.65 : créer, renommer, remplir, vider ou supprimer un album. Ranger les photos s'écrit sur la tour : même niveau
    que l'ajout (« action » et preuve forte dès qu'un code est choisi) : l'écran de la tour seul lit, sans rien ranger."""
    exiger_preuve_forte_si_pin(n, r.ctx, "ranger les photos de la tour")
    return dict(n.hub.photos.regler_album(r.b, client=r.ctx.get("client") or ("local" if r.ctx.get("local") else "?")),
                ok=True)


# --- rapport du mois (1.0.60) : voir ydz/rapport.py ------------------------------------------------------------------
@route("GET", "/api/rapport", "lecture", hub=True)
def h_rapport(n, r):
    return n.hub.rapport.status()


# --- 1.0.64 : rapport de la semaine et journal des alertes (lecture : session ou écran de la tour) ------------------
@route("GET", "/api/rapport/semaine", "lecture", hub=True)
def h_rapport_semaine(n, r):
    return n.hub.rapport.status_semaine()


@route("GET", "/api/alertes", "lecture", hub=True)
def h_alertes(n, r):
    """Filtres en liste fermée, limite et décalage bornés, recherche en sous-chaîne (voir journal_alertes.py)."""
    return n.hub.journal_alertes.liste({k: v for k, v in r.q.items() if isinstance(v, str)})


# --- raccourcis Siri et « Parler à la tour » (1.0.61) : voir ydz/raccourcis.py ---------------------------------------
@route("GET", "/api/raccourcis", "lecture", hub=True)
def h_raccourcis(n, r):
    """Liste des raccourcis (nom, permissions, dates, usages), jamais un jeton ni une empreinte."""
    return n.hub.raccourcis.status()


@route("POST", "/api/raccourcis", "action", hub=True)
def h_raccourcis_set(n, r):
    """Créer un jeton : preuve forte STRICTE (session PIN ou CLI root ; sans code PIN choisi, refusé). Révoquer : preuve
    forte dès qu'un code existe."""
    a = r.b.get("action")
    if a == "creer":
        exiger_preuve_forte(n, r.ctx, "créer un raccourci Siri")
        out = n.hub.raccourcis.creer(r.b)
        n.hub.connexions.noter("jeton_cree", infos_connexion(r.ctx), nom=out["raccourci"]["nom"])      # 1.0.73
        return dict(out, ok=True)
    if a == "revoquer":
        exiger_preuve_forte_si_pin(n, r.ctx, "révoquer un raccourci Siri")
        out = n.hub.raccourcis.revoquer(r.b)
        n.hub.connexions.noter("jeton_revoque", infos_connexion(r.ctx), nom=out["revoque"]["nom"])     # 1.0.73
        return dict(out, ok=True)
    raise ApiError(400, "Action inconnue (creer, revoquer).", "action")


# Niveau « libre » ici : le contrôle est le JETON, fait par server.py avant de lire le corps (Raccourcis.controler), qui
# pose ctx["raccourci"] ; sans lui (appel interne, essai, requête qui n'est pas passée par là), la route refuse tout.
# Liste FERMÉE d'actions : toute autre adresse sous /api/raccourci/ répond 404.
RE_ACTIONS_RACCOURCI = "etat|mode|minuteur|minuteur_arreter|musique|reveiller_pc|message|veilleuse|courses|jeu_demarrer|routine|parler"


@route("POST", "/api/raccourci/(?P<action>%s)" % RE_ACTIONS_RACCOURCI, "libre", hub=True)
def h_raccourci(n, r):
    return n.hub.raccourcis.route(r.p["action"], r.b, r.ctx)


@route("POST", "/api/parler", "action", hub=True)
def h_parler(n, r):
    """« Parler à la tour » depuis l'interface (session PIN ou écran de la tour) : mêmes phrases, mêmes réponses."""
    return n.hub.raccourcis.parler_session(r.b, r.ctx)


# --- flash info (1.0.49) : les titres du jour entre deux morceaux (voir ydz/infos.py) ------------------------
@route("GET", "/api/infos", "lecture", hub=True)
def h_infos(n, r):
    """`?ecoute=1` : l'appareil qui demande joue la musique (seul cas où la tour va chercher des titres)."""
    return n.hub.infos.lire(ecoute=str(r.q.get("ecoute")) == "1")


@route("POST", "/api/infos", "action", hub=True)
def h_infos_set(n, r):
    """Même niveau que POST /api/musique : rien n'est exécuté ; aucune adresse ne vient du client."""
    return dict(n.hub.infos.agir(r.b), ok=True)


@route("GET", "/api/historique", "lecture", hub=True)
def h_historique(n, r):
    h = n.hub.historique
    jours = 7 if str(r.q.get("jours")) == "7" else 1
    series = [x for x in (r.q.get("serie") or "").split(",") if x][:12]
    if not series:
        return {"disponibles": h.disponibles(), "jours": jours}
    noeud = r.q.get("noeud") or n.name
    if not re.match(r"^[a-z0-9-]{1,32}$", noeud):
        raise ApiError(400, "Nœud invalide.", "noeud")
    out = []
    for s in series:
        d = h.serie(noeud, s, jours)
        if d is None:
            raise ApiError(400, "Série inconnue : %s." % s[:20], "serie")
        out.append(d)
    return out[0] if len(out) == 1 else {"series": out, "noeud": noeud, "jours": jours}


@route("GET", "/api/activite", "action", hub=True)
def h_activite(n, r):
    """Journal d'activité : niveau « action » (il montre des adresses IP et des comptes Tailscale)."""
    filtre = r.q.get("filtre") if r.q.get("filtre") in ("tout", "actions", "auto", "erreurs") else "tout"
    return {"entrees": n.hub.activite.liste(_int(r.q.get("limite"), 200, 1, 2000), filtre), "filtre": filtre}


@route("POST", "/api/ecran/activite", hub=True)
def h_screen_touch(n, r):
    """Appelée par l'interface locale à chaque appui : repousse la veille."""
    if not r.ctx.get("local"):
        return {"ok": True, "reveil": False}
    reveil = n.hub.screen.activity()
    if reveil:
        n.hub.maison._ecrire_nuit()           # 1.0.68 : écran HDMI mis en veille par la télécommande : sa sortie revient
    return {"ok": True, "reveil": reveil}


@route("POST", "/api/badges", "action", hub=True)
def h_badges(n, r):
    body = {k: r.b[k] for k in ("luminosite", "accent", "retourne") if k in r.b}
    names = _targets(n, [r.b["noeud"]] if r.b.get("noeud") else None)
    res = []
    for name in names:
        try:
            res.append(n.hub.agent(name, "POST", "/api/agent/badge", body, timeout=5))
        except ApiError as ex:
            res.append({"noeud": name, "ok": False, "erreur": ex.message})
    return {"ok": all(x.get("ok") for x in res), "noeuds": res}


# --- tâches, diagnostic ----------------------------------------------------------------------
# 1.0.49 (G1-07) : « lecture » : les titres et journaux des tâches en cours (installations…) ne sont plus publics.
@route("GET", "/api/taches", "lecture", hub=True)
def h_tasks(n, r):
    return {"taches": n.hub.snapshot(n.status())["taches"]}


@route("GET", "/api/taches/(?P<id>[0-9a-f]+)", "lecture", hub=True)
def h_task(n, r):
    return n.hub.agent(r.q.get("noeud"), "GET", "/api/agent/taches/" + quote(r.p["id"]), timeout=5)


@route("GET", "/api/diagnostic", "action", hub=True)
def h_diag(n, r):
    return n.hub.agent(r.q.get("noeud"), "GET", "/api/agent/diagnostic", timeout=40)


# --- réglages généraux (1.0.13) : noms, Wi-Fi, Bluetooth, heure, son ---------------------------------------
@route("GET", "/api/general", "lecture", hub=True)
def h_general(n, r):
    h = n.hub
    nodes = h.nodes(n.status())
    return {"labo": h.noms.status([x["nom"] for x in nodes]), "nom_hote": n.name, "ip": n.status().get("ip"),
            "adresse": "http://%s.local/" % n.name, "heure": h.heure.status(), "son": h.son.status(),
            "ecran": h.screen.status()}


@route("POST", "/api/general/nom", "action", hub=True)
def h_general_nom(n, r):
    from . import noms
    h, out = n.hub, {"ok": True}
    if "labo" in r.b:
        out["labo"] = h.noms.renommer_labo(r.b["labo"])
    if "nom" in r.b:
        cible = r.str("noeud") or n.name
        out["nom"] = h.noms.renommer(cible, r.b["nom"])
    if "hote" in r.b:
        nouveau = r.str("hote")
        if nouveau != n.name:             # 1.0.50 (A50-01) : changer l'adresse .local de la tour, comme le Wi-Fi
            exiger_preuve_forte_si_pin(n, r.ctx, "renommer la tour sur le réseau")
        err = noms.valider_hote(nouveau)
        if err:
            raise ApiError(400, err, "hote")
        if nouveau != n.name:
            if h.peers.get(nouveau) or nouveau in [p.name for p in h.peers.all()]:
                raise ApiError(409, "Un autre Pi du labo s'appelle déjà « %s » sur le réseau." % nouveau, "hote")
            res = n.sys.run(noms.commande_renommage(n.base, nouveau, role=n.role), timeout=15)
            if not res.ok:
                raise ApiError(500, "Renommage impossible (%s)." % (res.err or "").strip()[:120], "systemd")
            out.update(nom_hote=nouveau, adresse="http://%s.local/" % nouveau, ip=n.status().get("ip"),
                       redemarrage=True)
    out["etat_labo"] = h.noms.status([x["nom"] for x in h.nodes(n.status())])
    return out


@route("GET", "/api/general/fuseaux", hub=True)
def h_fuseaux(n, r):
    return {"fuseaux": n.hub.heure.fuseaux(), "actuel": n.hub.heure.status()["fuseau"]}


@route("POST", "/api/general/heure", "action", hub=True)
def h_heure(n, r):
    return dict(n.hub.heure.regler(r.b.get("fuseau")), ok=True)


@route("POST", "/api/general/son", "action", hub=True)
def h_son(n, r):
    return dict(n.hub.son.regler(r.b.get("volume"), r.b.get("sortie")), ok=True)


@route("GET", "/api/wifi", "lecture", hub=True)
def h_wifi(n, r):
    return n.hub.wifi.status()


@route("POST", "/api/wifi/scan", "action", hub=True)
def h_wifi_scan(n, r):
    n.hub.wifi.scanner(forcer=True)
    return dict(n.hub.wifi.status(), ok=True)


@route("POST", "/api/wifi/connecter", "action", hub=True)
def h_wifi_connecter(n, r):
    """Mot de passe : lu ici, écrit seulement dans le profil NetworkManager (0600), jamais renvoyé.
    1.0.50 : code PIN demandé, même sur l'écran (changer de réseau peut couper la tour de tout)."""
    exiger_preuve_forte_si_pin(n, r.ctx, "changer le réseau Wi-Fi de la tour")
    d = n.hub.wifi.connecter(r.str("ssid"), r.b.get("mot_de_passe"), r.str("uuid"))
    return {"ok": True, "ssid": d["ssid"], "ancien": d["ancien"], "en_cours": True, "delai_s": 60}


@route("POST", "/api/wifi/oublier", "action", hub=True)
def h_wifi_oublier(n, r):
    exiger_preuve_forte_si_pin(n, r.ctx, "oublier un réseau Wi-Fi")      # 1.0.50
    return {"ok": True, "ssid": n.hub.wifi.oublier(r.str("uuid"))}


@route("POST", "/api/wifi/radio", "action", hub=True)
def h_wifi_radio(n, r):
    if r.b.get("actif") is not True:                  # 1.0.50 : couper le Wi-Fi demande le code ; le rallumer, non
        exiger_preuve_forte_si_pin(n, r.ctx, "couper le Wi-Fi de la tour")
    return {"ok": True, "actif": n.hub.wifi.regler_radio(r.b.get("actif"))}


# --- terminal web (1.0.53) : ttyd, port 7681. Aucune valeur du corps n'entre dans une commande. ----------------
@route("GET", "/api/terminal", "lecture", hub=True)
def h_terminal(n, r):
    return n.hub.terminal.status()


@route("POST", "/api/terminal/relancer", "action", hub=True)
def h_terminal_relancer(n, r):
    exiger_preuve_forte_si_pin(n, r.ctx, "relancer le terminal")
    return dict(n.hub.terminal.relancer(), ok=True)


@route("POST", "/api/terminal/installer", "action", hub=True)
def h_terminal_installer(n, r):
    """Strict (même avant le premier code PIN) : crée un service qui ouvre une invite de connexion Linux sur le
    réseau local."""
    exiger_preuve_forte(n, r.ctx, "installer le terminal")
    return _task(n.hub.terminal.installer())


@route("GET", "/api/terminal/journal", "lecture", hub=True)
def h_terminal_journal(n, r):
    exiger_preuve_forte(n, r.ctx, "lire le journal du terminal")
    return n.hub.terminal.journal()


@route("GET", "/api/bluetooth", "lecture", hub=True)
def h_bt(n, r):
    return n.hub.bluetooth.status()


@route("POST", "/api/bluetooth", "action", hub=True)
def h_bt_set(n, r):
    n.hub.bluetooth.regler(r.b.get("actif"))
    return dict(n.hub.bluetooth.status(), ok=True)


@route("POST", "/api/bluetooth/scan", "action", hub=True)
def h_bt_scan(n, r):
    return {"ok": True, "duree_s": n.hub.bluetooth.rechercher()}


@route("POST", "/api/bluetooth/appareil", "action", hub=True)
def h_bt_appareil(n, r):
    n.hub.bluetooth.action(r.str("mac"), r.str("action"))
    return dict(n.hub.bluetooth.status(), ok=True)


@route("POST", "/api/bluetooth/pin", "action", hub=True)
def h_bt_pin(n, r):
    n.hub.bluetooth.donner_pin(r.str("mac"), r.str("pin"))
    return {"ok": True}


@route("POST", "/api/bluetooth/confirmer", "action", hub=True)
def h_bt_confirmer(n, r):
    """1.0.15 : accepter (ou refuser) explicitement le code à 6 chiffres affiché pendant l'appairage."""
    n.hub.bluetooth.confirmer_appairage(r.str("mac"), r.b.get("accepter") is True)
    return dict(n.hub.bluetooth.status(), ok=True)


# --- iPhone en Bluetooth LE (1.0.20) : notifications (ANCS) + musique (AMS), AFFICHAGE SEUL --------------
# Lecture (voir les notifs/l'état média) : « lecture » (écran local, session PIN ou hub signé), jamais
# anonyme — une notification d'iPhone est privée. Les commandes média : « action » (PIN ou écran local).
@route("GET", "/api/iphone", "lecture", hub=True)
def h_iphone(n, r):
    return n.hub.iphone.status_complet()


@route("POST", "/api/iphone", "action", hub=True)
def h_iphone_set(n, r):
    if "commande" in r.b:
        return dict(n.hub.iphone.commande(r.str("commande")), ok=True)
    if r.b.get("effacer") is True:
        return dict(n.hub.iphone.effacer_notifs(), ok=True)
    return dict(n.hub.iphone.regler(r.b), ok=True)


# --- home lab et sécurité (1.0.73) : lab.py, sondes.py, bilan.py, connexions.py, bons.py, codes_invites.py, transfert.py -------------------
#   /api/labo           lire : « lecture » (ce que /api/noeuds donne déjà, mis en ligne et trié).
#   /api/pieces         lire : « lecture » (ce que /api/appareils donne déjà). Ranger : « action » et le code dès qu'il est choisi.
#   /api/sondes         lire : « lecture ». Ajouter, changer, retirer une cible : preuve forte STRICTE (le démon s'y connecte).
#   /api/bilan          lire : le code dès qu'il est choisi (il dit où sont les faiblesses).
#   /api/connexions     lire et agir : preuve forte STRICTE.
#   /api/confirmations  lire : « lecture » ; allumer : « action » ; éteindre : preuve forte.
#   /api/codes-invites  lire et agir : preuve forte STRICTE.
#   /api/configuration  lire : « lecture » ; exporter, aperçu, importer, annuler : preuve forte STRICTE (et un bon pour les deux derniers).
#   /api/invite/*       « libre » pour entrer ; le reste au niveau « invite » : la session d'un invité, et elle seule.
# Aucune n'est ouverte au mode Invités (liste blanche d'invites.py), à l'espace visiteurs (autre serveur), à un jeton Siri (autre préfixe) ni à
# la signature d'un autre Pi (RE_JAMAIS_PAIR).
@route("GET", "/api/labo", "lecture", hub=True)
def h_labo(n, r):
    from .lab import comparer
    out = comparer(n.hub)
    for p in out["pis"]:
        p["pertes"] = n.hub.decroche.pertes(p["nom"])
    return dict(out, alerte_wifi=n.hub.notifs.reglages()["types"].get("wifi_noeud") is True)


@route("GET", "/api/pieces", "lecture", hub=True)
def h_pieces(n, r):
    return n.hub.pieces.status()


@route("POST", "/api/pieces", "action", hub=True)
def h_pieces_set(n, r):
    exiger_preuve_forte_si_pin(n, r.ctx, "changer les pièces de la maison")
    return dict(n.hub.pieces.agir(r.b, client=_client(r)), ok=True)


@route("GET", "/api/sondes", "lecture", hub=True)
def h_sondes(n, r):
    """A73-11 : l'écran de la tour sans code voit le nom des cibles, leur état et leur historique, jamais leur adresse. `?complet=1` demande le code."""
    if not n.hub.auth.pin_set or not ecran_seul(n, r.ctx):
        return n.hub.sondes.status()
    if r.q.get("complet") == "1":
        exiger_preuve_forte(n, r.ctx, "voir l'adresse des cibles")
    d = n.hub.sondes.status()
    return dict(d, sans_adresses=True, cibles=[{k: v for k, v in c.items() if k not in ("adresse", "port", "code", "type")} for c in d["cibles"]])


@route("POST", "/api/sondes", "action", hub=True)
def h_sondes_set(n, r):
    exiger_preuve_forte(n, r.ctx, "régler les sondes")
    return dict(n.hub.sondes.agir(r.b, client=_client(r)), ok=True)


@route("GET", "/api/bilan", "lecture", hub=True)
def h_bilan(n, r):
    if n.hub.auth.pin_set and ecran_seul(n, r.ctx):          # lire ne repousse pas le verrou d'inactivité
        exiger_preuve_forte(n, r.ctx, "voir le bilan de sécurité")
    return n.hub.bilan.status()


@route("GET", "/api/connexions", "lecture", hub=True)
def h_connexions(n, r):
    if ecran_seul(n, r.ctx):
        exiger_preuve_forte(n, r.ctx, "voir le journal des connexions")
    moi = n.hub.auth.identite(r.ctx.get("token"))
    l = [dict(s, invite=None, moi=s["id"] == moi) for s in n.hub.auth.liste()] + [dict(s, moi=False) for s in n.hub.codes_invites.liste()]
    return {"sessions": l, "journal": n.hub.connexions.journal(), "jours": 30, "verrou": n.hub.auth.verrou()}


@route("POST", "/api/connexions", "action", hub=True)
def h_connexions_set(n, r):
    """{"action": "fermer", "id"} : une session, de la tour ou d'un invité. {"action": "effacer"} : le journal (avec un bon)."""
    exiger_preuve_forte(n, r.ctx, "agir sur les connexions")
    if r.b.get("action") == "effacer" and set(r.b) == {"action"}:
        n.hub.connexions.effacer(infos_connexion(r.ctx))
    elif r.b.get("action") == "fermer" and set(r.b) == {"action", "id"}:
        i = r.b["id"]
        if not isinstance(i, str) or not (n.hub.auth.fermer(i) or n.hub.codes_invites.fermer(i)):
            raise ApiError(404, "Cette session est déjà fermée.", "inconnu_id")
    else:
        raise ApiError(400, "Action inconnue (fermer, effacer).", "action")
    return {"ok": True}


@route("GET", "/api/confirmations", "lecture", hub=True)
def h_confirmations(n, r):
    return n.hub.bons.status()


@route("POST", "/api/confirmations", "action", hub=True)
def h_confirmations_set(n, r):
    return dict(n.hub.bons.regler(r.b, lambda quoi: exiger_preuve_forte(n, r.ctx, quoi)), ok=True)


@route("GET", "/api/codes-invites", "lecture", hub=True)
def h_codes_invites(n, r):
    if ecran_seul(n, r.ctx):
        exiger_preuve_forte(n, r.ctx, "voir les codes d'invité")
    return n.hub.codes_invites.status()


@route("POST", "/api/codes-invites", "action", hub=True)
def h_codes_invites_set(n, r):
    exiger_preuve_forte(n, r.ctx, "donner ou retirer un code d'invité")
    c, plus = n.hub.codes_invites, {}
    if r.b.get("action") == "creer":
        plus = c.creer(r.b, infos_connexion(r.ctx))
    elif r.b.get("action") == "revoquer" and set(r.b) == {"action", "id"}:
        c.revoquer(r.b["id"], infos_connexion(r.ctx))
    else:
        raise ApiError(400, "Action inconnue (creer, revoquer).", "action")
    return dict(c.status(), ok=True, **plus)


@route("GET", "/api/configuration", "lecture", hub=True)
def h_configuration(n, r):
    return n.hub.transfert.status()


@route("POST", "/api/configuration", "action", hub=True)
def h_configuration_set(n, r):
    exiger_preuve_forte(n, r.ctx, "exporter ou importer la configuration")
    t, a = n.hub.transfert, r.b.get("action")
    qui = n.hub.auth.identite(r.ctx.get("token")) or "root"
    if a == "exporter":
        return dict(t.exporter(r.b, client=_client(r)), ok=True)
    if a == "apercu":
        return dict(t.lire(r.b, qui, client=_client(r)), ok=True)
    if a == "importer":
        return dict(t.importer(r.b, qui), ok=True)
    if a == "annuler":
        return dict(t.annuler(r.b), ok=True)
    raise ApiError(400, "Action inconnue (exporter, apercu, importer, annuler).", "action")


@route("POST", "/api/invite/connexion", "libre", hub=True)
def h_invite_entrer(n, r):
    """La porte des invités : un code d'invité, jamais le code PIN. Même limiteur que le code PIN."""
    if r.ctx.get("local"):
        raise ApiError(403, "Un code d'invité s'utilise sur le téléphone de l'invité, pas sur l'écran de la tour.", "ecran")
    return {"ok": True, "jeton": n.hub.codes_invites.connexion(r.b, r.ctx, infos_connexion(r.ctx))}


@route("POST", "/api/invite/deconnexion", "invite", hub=True)
def h_invite_sortir(n, r):
    n.hub.codes_invites.deconnexion(r.ctx)
    return {"ok": True}


@route("GET", "/api/invite/etat", "invite", hub=True)
def h_invite_etat(n, r):
    return n.hub.codes_invites.etat(r.ctx)


@route("POST", "/api/invite/action", "invite", hub=True)
def h_invite_agir(n, r):
    texte = n.hub.codes_invites.agir(r.b, r.ctx)
    n.hub.publier()
    return dict(n.hub.codes_invites.etat(r.ctx), ok=True, texte=texte)


__all__ = ["Node", "ROUTES", "mask_settings"]

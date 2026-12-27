"""Apps maîtrisées (1.0.67) : limites de processeur et de mémoire, heures d'ouverture, suspension, permissions, santé.

Principe : rien ici n'agit sur une app tant que Justin ne l'a pas demandé pour elle. Sans réglage, chaque commande Docker
lancée par apps.py est exactement celle d'avant la 1.0.67 (essai « 135 apps » de 1.0.67-apps.py).

LIMITES. Un fichier de surcharge Compose, `limites.yml`, à côté du compose de l'app (/var/lib/ydz/apps/<app>/, 0600), ajouté
aux commandes par un second « -f ». Le compose du catalogue n'est jamais modifié. Son contenu est fait UNIQUEMENT de nombres
tirés des listes fermées CPU et MEMOIRE et des noms de services lus dans le compose (vérifiés) ; il est refait avant chaque
commande s'il a changé.
  Chaque conteneur de l'app reçoit la limite choisie (et non une part) : partager « 512 Mo » entre une base de données et un
  serveur obligerait à deviner qui a besoin de quoi, et un mauvais partage tue la base. Une app à quatre conteneurs limitée à
  1 cœur peut donc en prendre quatre au total : l'interface le dit, et montre l'usage réel de l'app entière.
  Emplacement : /var/lib/ydz est l'espace réservé au système (montages.py : gravité « etat ») : aucun conteneur ne peut y
  monter un dossier. C'est revérifié à l'écriture ; sinon, pas de limite.
  Garde-fous : mémoire jamais sous le besoin de l'app (« ram_mo » du catalogue, 256 Mo au moins, et la mémoire réglée d'un
  serveur Java plus 1 Go) ; refus si le noyau ne sait pas limiter la mémoire (cas du Raspberry Pi OS d'origine : Docker
  ignorerait la limite en silence). Après chaque démarrage avec une limite, l'app est ÉPROUVÉE : ses conteneurs en marche (un
  service « une fois » terminé avec le code 0 compte comme bon), sans nouveau redémarrage ni manque de mémoire pendant 12 s,
  en 90 s au plus. Sinon la limite est retirée, l'app relancée sans elle, et une alerte le dit. « Je n'ai pas pu regarder »
  n'est pas un échec : la limite est gardée. Même chose plus tard si elle manque de mémoire ou redémarre en boucle : une
  limite de mémoire protège la tour, elle ne « contient » pas l'app. Ce n'est pas non plus une barrière de sécurité.
  L'interface montre la limite RÉELLE, lue sur le conteneur (« réglée mais sans effet » si elle diffère).

HEURES D'OUVERTURE. Une plage par app : « arrêter à, démarrer à », les jours où elle s'ARRÊTE. La tour ne rallume que ce que
l'horaire a lui-même arrêté : un « Arrêter » ou un « Démarrer » à la main efface cette marque. Les bascules sont étalées : une
app à la fois, 5 s entre deux. Une fermeture n'est faite qu'une fois : un démarrage à la
main pendant les heures fermées tient jusqu'à la suivante. Activer un horaire en pleine fermeture n'arrête rien tout de suite.
  Horloge : rien tant que l'heure n'est pas synchronisée (ou 10 min après le démarrage du démon) ; un saut de plus de 90 s
  entre l'horloge et le temps écoulé suspend les horaires 10 min ; une action par app et par 10 min au plus ; une horloge qui
  recule de moins de 2 h avant le début d'une fermeture ne rouvre rien.

SUSPENSION. `docker compose pause` : les conteneurs sont gelés, leur mémoire gardée. Reprise avant toute autre action.
Rappel après 24 h.

DÉMARRAGE EN DOUCEUR APRÈS UNE COUPURE : pas construit. Le seul moyen de faire démarrer les apps une par une est de retirer
à Docker leur redémarrage automatique (« restart: no ») et de confier l'ordre au démon : s'il ne démarre pas, elles restent
à terre. Geler les suivantes en attendant leur tour a le même défaut (gelées si le démon s'arrête). Ce qui adoucit vraiment
un démarrage, sans dépendre de YDZ, c'est la limite de processeur : elle est inscrite dans le conteneur et vaut dès sa
première seconde.

AVIS. Un nœud n'envoie pas d'alerte lui-même : il publie des avis (code d'une liste fermée, app) dans son état, le hub en
fait des phrases (AvisApps), une seule fois chacun.
"""
import datetime
import os
import re
import secrets
import signal
import threading
import time
from collections import deque

from . import appsmesures as AM
from . import montages as MT
from . import permissions as PM
from .core import ApiError
from .donnees import entier

CLE = "apps_maitrise"
CPU = (0.5, 1, 2, 3)                              # cœurs
MEMOIRE = (256, 512, 1024, 2048, 4096, 8192)      # Mo
MEMOIRE_MIN = 256
MARGE_JAVA = 1024                                 # un serveur Java prend plus que sa mémoire réglée
FICHIER_LIMITES = "limites.yml"
RE_SERVICE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")
RE_TAS = re.compile(r"(\d{1,3})G")
RAISONS = {"memoire": "pas assez de mémoire", "redemarrages": "elle redémarrait sans cesse",
           "arret": "elle n'était pas en marche après 90 secondes, sans cause établie",
           "commande": "Docker a échoué deux fois de suite avec elle, et réussi sans"}
EPREUVE_MAX_S, EPREUVE_CALME_S, EPREUVE_PAS_S = 90, 12, 3

JOURS = ("lun", "mar", "mer", "jeu", "ven", "sam", "dim")
RE_HEURE = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
SAUT_S = 90                                       # écart horloge / temps écoulé au-delà duquel l'horloge a sauté
CALME_S = 600                                     # … et attente avant de se fier de nouveau à elle
ETALEMENT_S = 5                                   # entre deux bascules d'horaire (une app à la fois)
DELAI_ACTION_S = 600                              # une bascule par app et par 10 minutes au plus
RECUL_S = 7200
ESSAIS = 3
HORLOGE_SURE = "/run/systemd/timesync/synchronized"

RAPPEL_S = 86400                                  # suspension oubliée
BOUCLE_ALERTE_S = 6 * 3600
CODES = ("limite_retiree", "suspension_oubliee", "boucle", "horaire_arret", "horaire_demarrage", "horaire_echec")
AVIS_MAX, AVIS_S = 20, 3600
AVIS_PAR_HEURE = 6                                # A67-08 : avis neufs pris en compte par autre Pi et par heure
AVIS_ECRITURE_S = 60

JOURNAL_LIGNES, JOURNAL_LIGNE, JOURNAL_CARACTERES = 200, 400, 48_000
JOURNAL_COUPE = 1000                              # chaque ligne est coupée AVANT le masquage (coût borné)
JOURNAL_OCTETS = 1_000_000                        # sortie brute gardée : la FIN
JOURNAL_FLOT = 64_000_000                         # sortie brute lue au plus, en tout
JOURNAL_PAR_MIN = 6
RE_LIGNE_JOURNAL = re.compile(r"^(?:([\w.-]{1,80}?)(?:-\d+)?\s*\| ?)?(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?Z ?(.*)$", re.S)


def cpu_ok(v):
    return v is None or (type(v) in (int, float) and v in CPU)


def memoire_ok(v):
    return v is None or (type(v) is int and v in MEMOIRE)


def horaire_propre(h):
    """L'horaire vérifié champ par champ, ou None."""
    if not isinstance(h, dict) or not isinstance(h.get("actif"), bool):
        return None
    a, d, j = h.get("arret"), h.get("demarrage"), h.get("jours")
    if not all(isinstance(x, str) and RE_HEURE.fullmatch(x) for x in (a, d)) or a == d:
        return None
    if not isinstance(j, list) or not j or len(j) > 7 or any(x not in JOURS for x in j if isinstance(x, str)) \
            or any(not isinstance(x, str) for x in j) or len(set(j)) != len(j):
        return None
    return {"actif": h["actif"], "arret": a, "demarrage": d, "jours": [x for x in JOURS if x in j]}


def _instant(jour, hhmm):
    return time.mktime((jour.year, jour.month, jour.day, int(hhmm[:2]), int(hhmm[3:]), 0, 0, 0, -1))


def plages(h, now, avant=1, apres=8):
    """Fermetures (clé, début, fin) des jours autour de `now`, dans l'ordre. La clé est la date du jour où elle commence."""
    out = []
    j0 = datetime.date.fromtimestamp(now)
    for k in range(-avant, apres + 1):
        j = j0 + datetime.timedelta(days=k)
        if JOURS[j.weekday()] in h["jours"]:
            fin = j if h["demarrage"] > h["arret"] else j + datetime.timedelta(days=1)
            out.append(("%sT%s" % (j.isoformat(), h["arret"]), int(_instant(j, h["arret"])), int(_instant(fin, h["demarrage"]))))
    return out


def fermeture(h, now):
    """La fermeture en cours (clé, début, fin), ou None."""
    return next((p for p in reversed(plages(h, now, 1, 0)) if p[1] <= now < p[2]), None) if h and h["actif"] else None


class Maitrise:
    def __init__(self, apps, coeurs=4):
        self.apps, self.sys, self.state, self.tasks = apps, apps.sys, apps.state, apps.tasks
        self.coeurs = coeurs
        self.lock = threading.RLock()
        col = apps.collector
        self.mesures = AM.Mesures(self.sys, self._conteneurs, (lambda: col.ids if col else {}), apps._installed, lambda: apps.catalog)
        self.avis = deque(maxlen=AVIS_MAX)
        self._perms = {}                 # texte d'un compose (empreinte) -> permissions
        self._depart = self.sys.monotonic()
        self._ref = None                 # (horloge, temps écoulé) du dernier tour
        self._calme = None               # horaires suspendus jusqu'à cet instant (temps écoulé)
        self._actions = {}               # app -> (dernière bascule de l'horaire, ratés)
        self._boucle_dite = {}           # app -> instant de la dernière alerte « en boucle »
        self._sans_pause = {}            # app -> premier instant où l'app n'est plus vue suspendue
        self._bascule = (None, None)     # (instant, tâche) de la dernière bascule d'horaire
        self._textes = {}                # chemin d'un compose -> (empreinte du fichier, texte)
        self._services_lus = {}          # texte -> services
        self._lectures = []              # instants des lectures de journal
        self._fil = None
        self._retraits = set()           # apps dont la limite est en cours de retrait
        self._boot = (self.sys.read("/proc/sys/kernel/random/boot_id", "") or "").strip()[:36]

    # ================================================================================================ état
    def _tout(self):
        d = self.state.get(CLE)
        return d if isinstance(d, dict) else {}

    def fiche(self, app_id):
        """Réglages d'une app, vérifiés : une valeur abîmée retombe sur « rien »."""
        f = self._tout().get(app_id)
        f = f if isinstance(f, dict) else {}
        e = f.get("etat_horaire") if isinstance(f.get("etat_horaire"), dict) else {}
        s = f.get("suspendue")
        return {"cpu": f.get("cpu") if cpu_ok(f.get("cpu")) else None,
                "memoire": f.get("memoire") if memoire_ok(f.get("memoire")) else None,
                "horaire": horaire_propre(f.get("horaire")),
                "etat_horaire": {"cle": e.get("cle") if isinstance(e.get("cle"), str) and len(e["cle"]) <= 20 else None,
                                 "debut": e.get("debut") if entier(e.get("debut"), 0, 2 ** 40) else 0,
                                 "fin": e.get("fin") if entier(e.get("fin"), 0, 2 ** 40) else 0,
                                 "arretee": e.get("arretee") is True,
                                 "recree": e.get("recree") if isinstance(e.get("recree"), str) else None},
                "suspendue": s if entier(s, 1, 2 ** 40) else None, "rappel": f.get("rappel") is True}

    def _poser(self, app_id, **k):
        with self.lock:
            d = dict(self._tout())
            f = dict(self.fiche(app_id), **k)
            vide = f["cpu"] is None and f["memoire"] is None and f["horaire"] is None and not f["suspendue"] and not f["etat_horaire"]["arretee"]
            if vide:
                d.pop(app_id, None)
            else:
                d[app_id] = f
            self.state.set(CLE, d)

    def oublier(self, app_id):
        with self.lock:
            d = dict(self._tout())
            if d.pop(app_id, None) is not None:
                self.state.set(CLE, d)
            self._actions.pop(app_id, None)

    def _conteneurs(self):
        c = self.apps.collector
        return ((c._slow.get("docker") or {}).get("conteneurs") or []) if c else []

    def _etats(self, app_id):
        return [c.get("etat") for c in self._conteneurs() if c.get("app") == app_id]

    def tourne(self, app_id):
        return any(e in ("running", "restarting", "paused") for e in self._etats(app_id))

    def suspendue(self, app_id):
        return "paused" in self._etats(app_id) or bool(self.fiche(app_id)["suspendue"])

    def fermee(self, app_id):
        """Vrai si l'horaire a arrêté l'app et qu'elle l'est toujours : une mise à jour ne doit pas la rallumer."""
        return self.fiche(app_id)["etat_horaire"]["arretee"] and not self.tourne(app_id)

    def arret_voulu(self, app_id):
        f = self.fiche(app_id)
        return bool(f["etat_horaire"]["arretee"] or f["suspendue"])

    def resume(self, app_id):
        """Bloc « maitrise » d'une app dans l'état du nœud : None tant que rien n'est réglé."""
        f = self.fiche(app_id)
        ajout = bool(self.permissions_ajoutees(app_id))
        paused = "paused" in self._etats(app_id)
        if f["cpu"] is None and f["memoire"] is None and f["horaire"] is None and not f["suspendue"] and not paused and not ajout:
            return None
        h = f["horaire"]
        if h:
            now = self.sys.now()
            w = fermeture(h, now)
            suite = [p for p in plages(h, now) if p[1] > now] if h["actif"] else []
            h = dict(h, fermee=self.fermee(app_id), prochain_arret=suite[0][1] if suite else None,
                     prochain_demarrage=(f["etat_horaire"]["fin"] if f["etat_horaire"]["arretee"] else w[2] if w else None))
        return {"cpu": f["cpu"], "memoire": f["memoire"], "horaire": h, "suspendue": f["suspendue"], "permissions_ajoutees": ajout,
                "sans_effet": self.sans_effet(app_id, f)}

    def sans_effet(self, app_id, f=None):
        """A67-07 : la limite réglée est-elle appliquée par Docker ? None si oui (ou pas encore su), sinon pourquoi : « noyau » (ce
        système ne limite pas la mémoire) ou « ecart » (un conteneur tourne sans elle)."""
        f = f or self.fiche(app_id)
        if f["cpu"] is None and f["memoire"] is None or "app:" + app_id in getattr(self.tasks, "locks", ()):
            return None
        if f["memoire"] is not None and not self.noyau_limite_memoire():
            return "noyau"
        for nano, mem in self.mesures.limites_reelles(app_id):
            if f["cpu"] is not None and nano != int(f["cpu"] * 1e9):
                return "ecart"
            if f["memoire"] is not None and mem is not None and not 0 < mem <= f["memoire"] * 2 ** 20:
                return "ecart"                             # plus bas : le catalogue limitait déjà cette app
        return None

    def lire_compose(self, chemin):
        """Le texte d'un compose, relu seulement si le fichier a changé (taille, date) : resume() est appelé toutes les 2 s."""
        try:
            e = self.sys.empreinte_fichier(chemin)
        except Exception:
            return self.sys.read(chemin)
        if e is None:
            self._textes.pop(chemin, None)
            return None
        vu = self._textes.get(chemin)
        if vu is None or vu[0] != e:
            if len(self._textes) > 400:
                self._textes.clear()
            vu = self._textes[chemin] = (e, self.sys.read(chemin))
        return vu[1]

    def _avis(self, code, app_id, detail=None):
        self.avis.append({"id": secrets.token_hex(4), "code": code, "app": app_id, "detail": detail, "t": int(self.sys.now()),
                          "_m": self.sys.monotonic()})

    def avis_publics(self):
        m = self.sys.monotonic()
        return [{k: v for k, v in a.items() if k != "_m"} for a in list(self.avis) if m - a["_m"] < AVIS_S]

    # ================================================================================================ permissions
    def permissions(self, compose):
        if compose not in self._perms:
            if len(self._perms) > 400:
                self._perms.clear()
            self._perms[compose] = PM.lire(compose)
        return self._perms[compose]

    def permissions_ajoutees(self, app_id, frais=False):
        """Permissions sensibles que le catalogue de cette version ajoute à l'app installée. [] sans compose installé. `frais` :
        les fichiers sont relus (avant d'agir) ; sinon, seulement s'ils ont changé (affichage)."""
        lire = self.sys.read if frais else self.lire_compose
        ici = lire("%s/%s/compose.yml" % (self.apps.dossier, app_id))
        cat = lire("%s/%s/compose.yml" % (self.apps.base, app_id)) if app_id in self.apps.catalog else None
        if ici is None or cat is None or ici == cat:
            return []
        return PM.ajoutees(self.permissions(ici), self.permissions(cat))

    def exiger_permissions(self, app_id, sig):
        """Avant une mise à jour ou un réglage : refuse (409, « permissions ») tant que la liste affichée n'est pas acceptée.
        Renvoie vrai si l'app reçoit de nouvelles permissions, acceptées (la route a exigé la preuve forte)."""
        a = self.permissions_ajoutees(app_id, frais=True)
        if not a:
            return False
        s = PM.signature(a)
        if PM.illisible(a):                          # A67-02 : ce qu'on ne sait pas lire ne s'accepte pas
            raise ApiError(409, "YDZ ne sait pas lire ce que demande la nouvelle version de %s : impossible de l'accepter. Rien n'a changé."
                           % self.apps.catalog[app_id]["nom"], "permissions", app=app_id, sig=None, illisible=True, ajoutees=[dict(p) for p in a[:20]])
        if sig != s:
            nom = self.apps.catalog[app_id]["nom"]
            raise ApiError(409, "%s demande de nouvelles permissions : lis-les, puis confirme avec le code PIN. Rien n'a changé." % nom,
                           "permissions", app=app_id, sig=s, ajoutees=[dict(p) for p in a[:20]])
        return True

    # ================================================================================================ limites
    def noyau_limite_memoire(self):
        """Faux si le noyau ne peut PAS limiter la mémoire d'un conteneur (Docker ignorerait la limite en silence)."""
        c = self.sys.read("/sys/fs/cgroup/cgroup.controllers")
        if c is not None:
            return "memory" in c.split()
        for l in (self.sys.read("/proc/cgroups", "") or "").splitlines():
            p = l.split()
            if len(p) == 4 and p[0] == "memory":
                return p[3] == "1"
        return True

    def plancher(self, app_id):
        """Mémoire minimale (Mo) d'une app, et pourquoi."""
        app = self.apps.catalog.get(app_id) or {}
        ram = app.get("ram_mo") if entier(app.get("ram_mo"), 1, 10 ** 6) else 0
        mini, raison = max(MEMOIRE_MIN, ram), "elle a besoin d'environ %s" % (("%.1f Go" % (ram / 1024)).replace(".0 ", " ").replace(".", ",") if ram >= 1024 else "%d Mo" % ram) if ram > MEMOIRE_MIN else "256 Mo est le minimum"
        tas = RE_TAS.fullmatch(str(((self.apps._installed().get(app_id) or {}).get("reglages") or {}).get("MEMOIRE") or ""))
        if tas and int(tas.group(1)) * 1024 + MARGE_JAVA > mini:
            mini = int(tas.group(1)) * 1024 + MARGE_JAVA
            raison = "ses réglages lui donnent déjà %s Go de mémoire, et il lui en faut 1 de plus pour tourner" % tas.group(1)
        return mini, raison

    def options(self, app_id):
        """Ce que l'interface propose pour cette app."""
        mini, raison = self.plancher(app_id)
        n = len(self._services(app_id))
        return {"cpu": [c for c in CPU if c <= self.coeurs], "memoire": [m for m in MEMOIRE if m >= mini], "plancher": mini,
                "raison": raison, "noyau_memoire": self.noyau_limite_memoire(), "services": n, "coeurs": self.coeurs}

    def _services(self, app_id):
        t = self.lire_compose("%s/%s/compose.yml" % (self.apps.dossier, app_id)) or self.lire_compose("%s/%s/compose.yml" % (self.apps.base, app_id)) or ""
        if t not in self._services_lus:
            if len(self._services_lus) > 200:
                self._services_lus.clear()
            self._services_lus[t] = PM.services(t)
        return self._services_lus[t]

    def surcharge_texte(self, services, cpu, memoire):
        """Le fichier de surcharge : des nombres des listes fermées, des noms de services vérifiés, rien d'autre."""
        l = ["# Écrit par YDZ OS (limites choisies dans la fiche de l'app). Ne pas modifier : refait avant chaque commande.", "services:"]
        for nom in sorted(services):
            if not RE_SERVICE.fullmatch(nom):
                raise ApiError(409, "Le fichier de cette app ne permet pas de limite.", "limites")
            l.append('  "%s":' % nom)
            deja = ((services[nom].get("deploy") or {}).get("resources") or {}).get("limits") if isinstance(services[nom].get("deploy"), dict) \
                and isinstance((services[nom]["deploy"].get("resources") or {}), dict) else None
            if "deploy" in services[nom]:                 # Compose refuse les deux écritures dans un même service
                l += ["    deploy:", "      resources:", "        limits:"]
                if cpu is not None:
                    l.append('          cpus: "%s"' % float(cpu))
                m = self._octets((deja or {}).get("memory")) if isinstance(deja, dict) else None
                if memoire is not None:                   # le catalogue limite déjà plus bas : sa limite reste
                    l.append('          memory: "%d"' % min(memoire * 2 ** 20, m or 2 ** 62))
            else:
                if cpu is not None:
                    l.append("    cpus: %s" % float(cpu))
                if memoire is not None:
                    l.append("    mem_limit: %d" % (memoire * 2 ** 20))
        return "\n".join(l) + "\n"

    @staticmethod
    def _octets(v):
        m = re.fullmatch(r"(\d{1,12})([bkmg]?)b?", str(v or "").lower())
        return int(m.group(1)) * {"": 1, "b": 1, "k": 2 ** 10, "m": 2 ** 20, "g": 2 ** 30}[m.group(2)] if m else None

    def surcharge(self, app_id):
        """Chemin du fichier de surcharge à ajouter à la commande, ou None (sans limite, ou si quoi que ce soit cloche : une
        limite ne doit jamais empêcher une commande)."""
        f = self.fiche(app_id)
        if f["cpu"] is None and f["memoire"] is None:
            return None
        try:
            d = "%s/%s" % (self.apps.dossier, app_id)
            if not self.dossier_sur(d):
                return None
            services = self._services(app_id)
            if not services:
                return None
            texte, chemin = self.surcharge_texte(services, f["cpu"], f["memoire"]), "%s/%s" % (d, FICHIER_LIMITES)
            if self.sys.read(chemin) != texte:
                self.sys.write(chemin, texte, mode=0o600)
            return chemin
        except Exception as ex:
            print("ydzd : limites de %s ignorées : %r" % (app_id, ex), flush=True)
            return None

    def dossier_sur(self, d):
        """Le dossier de l'app est-il hors de portée des conteneurs ? Mêmes zones que montages.py : dans l'état du démon, et
        pas dans les données des apps ni dans un dossier qu'on leur ouvre (/srv/ydz)."""
        etat, photos, donnees = self.apps.zones()
        reserve, permis = MT.zones(etat, photos, donnees)
        r = MT.reel(d)
        return MT.gravite(r, reserve, permis) == MT.ETAT and not MT.sous(r, MT.reel(MT.RACINE_APPS))

    def regler_limites(self, app_id, cpu, memoire):
        """POST limites : applique (l'app est recréée avec ses données et ses réglages), éprouve, retire si elle ne tient pas."""
        app = self.apps._app(app_id, installed=True)
        if not cpu_ok(cpu) or (cpu is not None and cpu > self.coeurs):
            raise ApiError(400, "Limite de processeur : sans limite, 0,5, 1, 2 ou 3 cœurs.", "cpu")
        if not memoire_ok(memoire):
            raise ApiError(400, "Limite de mémoire : sans limite, 256 Mo, 512 Mo, 1, 2, 4 ou 8 Go.", "memoire")
        cpu = float(cpu) if cpu is not None else None
        f = self.fiche(app_id)
        if memoire is not None and memoire != f["memoire"]:
            mini, raison = self.plancher(app_id)
            if memoire < mini:
                raise ApiError(409, "Trop peu de mémoire pour %s : %s." % (app["nom"], raison), "memoire", plancher=mini)
            if not self.noyau_limite_memoire():
                raise ApiError(409, "Le système de ce Pi ne sait pas limiter la mémoire d'une app : la limite serait ignorée. Pour l'activer, "
                                    "ajoute « cgroup_enable=memory » à la fin de l'unique ligne de /boot/firmware/cmdline.txt, puis "
                                    "redémarre le Pi. La limite de processeur, elle, fonctionne.", "noyau_memoire")
        if (cpu, memoire) != (None, None):
            if not self.dossier_sur("%s/%s" % (self.apps.dossier, app_id)):
                raise ApiError(409, "Pas de limite possible : l'état de YDZ est rangé dans un dossier ouvert aux apps, qui pourraient la "
                                    "réécrire. Range-le ailleurs d'abord.", "dossier")
            if not self._services(app_id):
                raise ApiError(409, "Le fichier de cette app ne permet pas de limite.", "limites")
        self.apps.compose_cmd()
        if (cpu, memoire) == (f["cpu"], f["memoire"]):
            raise ApiError(409, "Rien à changer : c'est déjà la limite de %s." % app["nom"], "rien_a_faire")

        def job(task):
            self._poser(app_id, cpu=cpu, memoire=memoire)
            if (cpu, memoire) == (None, None):
                self._effacer_fichier(app_id)
            elif self.surcharge(app_id) is None:          # A67-07 : jamais « appliquées » si rien n'a pu être écrit
                self._poser(app_id, cpu=f["cpu"], memoire=f["memoire"])
                raise ApiError(507, "La limite de %s n'a pas pu être écrite (disque plein, ou carte en lecture seule ?) : rien n'a changé."
                               % app["nom"], "ecriture")
            if not self.tourne(app_id):
                return "Limites de %s enregistrées : elles s'appliqueront à son prochain démarrage." % app["nom"]
            reprise = self.reprendre_avant(task, app_id)
            self.apps._controler(task, app_id, app)
            tenue = self.apps._monter(task, app_id, "Le redémarrage", "up", "-d", "--remove-orphans")
            self.apps._refresh()
            if tenue is False:
                raise ApiError(409, "La limite de %s a été retirée et l'app relancée sans elle : %s." % (app["nom"], self.dernier_retrait),
                               "limite_retiree")
            suite = " Elle était suspendue : elle a repris." if reprise else ""
            if (cpu, memoire) == (None, None):
                return "%s n'a plus de limite.%s" % (app["nom"], suite)
            if tenue is None:
                return "Limites de %s posées, mais YDZ n'a pas pu vérifier que l'app tient (Docker ne répond pas).%s" % (app["nom"], suite)
            return "Limites de %s appliquées.%s" % (app["nom"], suite)
        return self.tasks.start("app", "Limites de %s" % app["nom"], job, app_id, "app:" + app_id)

    def _effacer_fichier(self, app_id):
        self.sys.remove("%s/%s/%s" % (self.apps.dossier, app_id, FICHIER_LIMITES))

    def limitee(self, app_id):
        f = self.fiche(app_id)
        return f["cpu"] is not None or f["memoire"] is not None

    def photo(self, app_id):
        """{identifiant: fiche} des conteneurs de l'app en ce moment, ou None si Docker ne répond pas."""
        r = self.apps._dc(app_id, "ps", "-a", "-q", timeout=20)
        if not r.ok:
            return None
        ids = [x.strip() for x in (r.out or "").splitlines() if x.strip()]
        return AM.inspecter(self.sys, ids) or (None if ids else {})

    def eprouver(self, app_id, avant=None):
        """L'app tient-elle avec sa limite ? « ok » ; « memoire » (tuée faute de mémoire) ; « redemarrages » (survenus PENDANT
        l'épreuve) ; « arret » (pas en marche, sans cause établie) ; « inconnu » (YDZ n'a pas pu regarder). `avant` : photo()
        prise juste avant la commande."""
        fin, repere, depuis, vu = self.sys.monotonic() + EPREUVE_MAX_S, None, None, None
        avant, limitee = avant or {}, self.fiche(app_id)["memoire"] is not None

        def neufs(i, f):
            a = avant.get(i)
            return f["redem"] - a["redem"] if a and f["redem"] >= a["redem"] else f["redem"]
        while True:
            fs = self.photo(app_id)
            mono = self.sys.monotonic()
            if fs:
                pannes = [f for i, f in fs.items() if not (i in avant and avant[i]["debut"] == f["debut"])]      # pas d'avant la commande
                if limitee and any(f["oom"] or f["code"] == 137 and f["etat"] != "running" for f in pannes):
                    return "memoire"
                n = sum(max(0, neufs(i, f)) for i, f in fs.items())
                if n >= 3:
                    return "redemarrages"
                actifs = [f for f in fs.values() if not AM.fini_normalement(f)]
                vu = (n, bool(actifs) and all(f["etat"] == "running" for f in actifs))
                if vu[1]:
                    etat = sorted((i, f["debut"], f["redem"]) for i, f in fs.items())
                    if etat != repere:
                        repere, depuis = etat, mono
                    elif mono - depuis >= EPREUVE_CALME_S:
                        return "ok"
                else:
                    repere = None
            if mono >= fin:
                if vu is None or vu[1]:                    # jamais pu regarder, ou en marche à la dernière observation
                    return "inconnu" if vu is None or not vu[0] else "redemarrages"
                return "redemarrages" if vu[0] else "arret"
            self.sys.sleep(EPREUVE_PAS_S)

    dernier_retrait = ""

    def retirer_limites(self, app_id, raison):
        """Oublie les limites d'une app (elle ne tient pas) : l'appelant la relance sans elles."""
        raison = raison if raison in RAISONS else "arret"
        self.dernier_retrait = RAISONS[raison]
        self._poser(app_id, cpu=None, memoire=None)
        self._effacer_fichier(app_id)
        self._avis("limite_retiree", app_id, raison)
        print("ydzd : limites de l'app %s retirées (%s)" % (app_id, raison), flush=True)

    def _retrait_de_fond(self, app_id, raison):
        """Plus tard, l'app limitée manque de mémoire ou redémarre en boucle : même remède."""
        app = self.apps.catalog.get(app_id) or {"nom": app_id}

        def job(task):
            try:
                if not self.limitee(app_id):
                    return "Rien à faire."
                task.log("%s ne tient pas avec sa limite : elle est retirée." % app["nom"])
                self.retirer_limites(app_id, raison)
                self.apps._controler(task, app_id, app)
                self.apps._step(task, self.apps._dc(app_id, "up", "-d", timeout=300), "Le redémarrage")
                self.apps._refresh()
                return "%s a été relancée sans limite." % app["nom"]
            finally:
                self._retraits.discard(app_id)
        if app_id in self._retraits:
            return
        self._retraits.add(app_id)
        try:
            self.tasks.start("app", "Retrait de la limite de %s" % app["nom"], job, app_id, "app:" + app_id)
        except ApiError:                       # une autre opération est en cours : au prochain relevé
            self._retraits.discard(app_id)

    # ================================================================================================ suspension
    def suspendre(self, app_id):
        app = self.apps._app(app_id, installed=True)
        self.apps.compose_cmd()
        etats = self._etats(app_id)
        if "paused" in etats:
            raise ApiError(409, "%s est déjà suspendue." % app["nom"], "suspendue")
        if "running" not in etats:
            raise ApiError(409, "%s ne tourne pas : il n'y a rien à suspendre." % app["nom"], "arretee")

        def job(task):
            self.apps._step(task, self.apps._dc(app_id, "pause", timeout=60), "La suspension")
            self._sans_pause.pop(app_id, None)
            self._poser(app_id, suspendue=max(1, int(self.sys.now())), rappel=False)
            self.apps._refresh()
            return "%s est suspendue : elle ne travaille plus, sa mémoire est gardée." % app["nom"]
        return self.tasks.start("app", "Suspension de %s" % app["nom"], job, app_id, "app:" + app_id)

    def reprendre(self, app_id):
        app = self.apps._app(app_id, installed=True)
        self.apps.compose_cmd()
        if not self.suspendue(app_id):
            raise ApiError(409, "%s n'est pas suspendue." % app["nom"], "pas_suspendue")

        def job(task):
            self.apps._step(task, self.apps._dc(app_id, "unpause", timeout=60), "La reprise")
            self._poser(app_id, suspendue=None, rappel=False)
            self.apps._refresh()
            return "%s a repris." % app["nom"]
        return self.tasks.start("app", "Reprise de %s" % app["nom"], job, app_id, "app:" + app_id)

    def reprendre_avant(self, task, app_id):
        """Avant un arrêt, un redémarrage, une mise à jour… : Docker refuse d'agir sur un conteneur gelé. Aucune commande si
        l'app n'est pas suspendue ; un échec n'arrête rien (elle ne l'était plus)."""
        if not self.suspendue(app_id):
            return False
        r = self.apps._dc(app_id, "unpause", timeout=60)
        if task is not None:
            task.log("%s était suspendue : elle est reprise avant l'opération." % (self.apps.catalog.get(app_id) or {}).get("nom", app_id) if r.ok else (r.err or "")[-300:])
        self._poser(app_id, suspendue=None, rappel=False)
        return r.ok

    def _suivre_suspensions(self):
        for app_id in self.apps._installed():
            f, gelee = self.fiche(app_id), "paused" in self._etats(app_id)
            mono, now = self.sys.monotonic(), int(self.sys.now())
            if gelee:
                self._sans_pause.pop(app_id, None)
                if not f["suspendue"] or f["suspendue"] > now + 60:
                    self._poser(app_id, suspendue=max(1, now), rappel=f["rappel"])          # gelée à la main, ou horloge revenue en arrière
                elif now - f["suspendue"] >= RAPPEL_S and not f["rappel"]:
                    self._poser(app_id, rappel=True)
                    self._avis("suspension_oubliee", app_id)
            elif f["suspendue"]:                    # plus gelée (Pi redémarré, reprise à la main) : oublié au bout d'une minute
                if mono - self._sans_pause.setdefault(app_id, mono) >= 60:
                    self._sans_pause.pop(app_id, None)
                    self._poser(app_id, suspendue=None, rappel=False)

    # ================================================================================================ heures d'ouverture
    def regler_horaire(self, app_id, b):
        app = self.apps._app(app_id, installed=True)
        permis = {"actif", "arret", "demarrage", "jours"}
        if not isinstance(b, dict) or set(b) != permis:
            raise ApiError(400, "Un horaire a quatre champs : actif, arret, demarrage, jours.", "horaire")
        if b.get("arret") == b.get("demarrage"):
            raise ApiError(400, "L'heure d'arrêt et l'heure de démarrage doivent être différentes.", "demarrage")
        h = horaire_propre(b)
        if h is None:
            raise ApiError(400, "Horaire invalide : deux heures (HH:MM) et au moins un jour de la semaine.", "horaire")
        with self.lock:
            e = self.fiche(app_id)["etat_horaire"]
            w = fermeture(h, self.sys.now())
            # en pleine fermeture : comptée comme déjà faite. Une app que l'ancien horaire avait arrêtée garde cette marque :
            # elle sera rallumée dès que le nouvel horaire la veut ouverte.
            e = dict(e, cle=w[0] if w else None, debut=w[1] if w else e["debut"], fin=w[2] if w else e["fin"])
            self._actions.pop(app_id, None)
            self._poser(app_id, horaire=h, etat_horaire=e)
        return {"ok": True, "app": app["id"], "maitrise": self.resume(app_id)}

    def heure_sure(self):
        """L'horloge est-elle fiable ? Synchronisée, ou 10 min de marche sans saut."""
        mono, now = self.sys.monotonic(), self.sys.now()
        if self._ref is not None and abs((now - self._ref[0]) - (mono - self._ref[1])) > SAUT_S:
            self._calme = mono + CALME_S
        self._ref = (now, mono)
        if self._calme is not None:
            if mono < self._calme:
                return False
            self._calme = None
        return self.sys.exists(HORLOGE_SURE) or mono - self._depart >= CALME_S

    def _suivre_horaires(self):
        if not self.heure_sure():
            return
        occupes = set(getattr(self.tasks, "locks", ()))
        if "apps:maj" in occupes:
            return
        mono, now = self.sys.monotonic(), self.sys.now()
        libre = (self._bascule[0] is None or mono - self._bascule[0] >= ETALEMENT_S) and getattr(self._bascule[1], "state", "") != "en_cours"
        for app_id in sorted(self.apps._installed()):
            f = self.fiche(app_id)
            h, e = f["horaire"], f["etat_horaire"]
            if not h:
                if e["arretee"]:                      # marque sans horaire (état restauré) : elle ne démarre rien
                    self._poser(app_id, etat_horaire=dict(e, arretee=False))
                continue
            if not libre or "app:" + app_id in occupes:      # A67-06 : une app à la fois ; les autres au tour suivant
                continue
            if app_id not in self.apps.catalog:       # sortie du catalogue : plus de fermeture, mais elle rouvre normalement
                h = dict(h, actif=h["actif"] and bool(e["arretee"]))
            quand, rates = self._actions.get(app_id, (None, 0))
            if quand is not None and mono - quand < (DELAI_ACTION_S if rates < ESSAIS else 3600):
                continue
            w, tourne = fermeture(h, now), self.tourne(app_id)
            if w:
                rallumee = bool(e["recree"]) and e["recree"] != self._boot and tourne      # recréée fermée, puis Pi redémarré
                if e["cle"] == w[0] and not rallumee:
                    continue
                e2 = {"cle": w[0], "debut": w[1], "fin": w[2], "arretee": tourne or e["arretee"], "recree": None}
                self._poser(app_id, etat_horaire=e2)
                if tourne:
                    self._basculer(app_id, "arret", rates)
                    return
            elif e["arretee"]:
                if h and h["actif"] and e["debut"] - RECUL_S <= now < e["debut"]:
                    continue                          # l'horloge a un peu reculé, juste avant la fermeture : on ne rouvre pas
                if tourne:
                    self._poser(app_id, etat_horaire=dict(e, arretee=False, recree=None))
                else:
                    self._basculer(app_id, "demarrage", rates)
                    return

    def geste_manuel(self, app_id):
        """« Arrêter » ou « Démarrer » à la main : l'app n'est plus « arrêtée par l'horaire », la tour ne la rallumera pas."""
        e = self.fiche(app_id)["etat_horaire"]
        if e["arretee"]:
            self._poser(app_id, etat_horaire=dict(e, arretee=False, recree=None))

    def _basculer(self, app_id, sens, rates):
        """Arrête ou démarre une app à l'heure dite, par une tâche ordinaire (mêmes verrous, mêmes contrôles)."""
        nom = (self.apps.catalog.get(app_id) or {}).get("nom", app_id)
        self._actions[app_id] = (self.sys.monotonic(), rates)

        def rate():
            n = self._actions.get(app_id, (0, 0))[1] + 1
            self._actions[app_id] = (self.sys.monotonic(), n)
            if n == ESSAIS:
                self._avis("horaire_echec", app_id, sens)
            return n

        def arret(task):
            try:
                self.reprendre_avant(task, app_id)
                self.apps._step(task, self.apps._dc(app_id, "stop", timeout=300), "L'arrêt")
            except Exception:
                n, e = rate(), self.fiche(app_id)["etat_horaire"]
                self._poser(app_id, etat_horaire=dict(e, cle=None if n < ESSAIS else e["cle"]))      # nouvel essai dans 10 min
                raise
            self._actions[app_id] = (self._actions[app_id][0], 0)
            self.apps._refresh()
            self._avis("horaire_arret", app_id)
            return "%s est arrêtée jusqu'à l'heure prévue." % nom

        def demarrage(task):
            try:
                self.apps._controler(task, app_id, self.apps.catalog.get(app_id))
                self.apps._monter(task, app_id, "Le démarrage", "up", "-d", timeout=300)
            except Exception:
                rate()                                # toujours marquée « arrêtée par l'horaire » : réessayée
                raise
            e = self.fiche(app_id)["etat_horaire"]
            # rouverte avant la fin prévue (horloge revenue en arrière, horaire changé) : la fermeture à venir compte de nouveau
            self._poser(app_id, etat_horaire=dict(e, arretee=False, recree=None, cle=e["cle"] if self.sys.now() >= e["fin"] else None))
            self._actions[app_id] = (self._actions[app_id][0], 0)
            self.apps._refresh()
            self._avis("horaire_demarrage", app_id)
            return "%s est démarrée, comme prévu." % nom
        self._bascule = (self.sys.monotonic(), None)
        try:
            t = self.tasks.start("app", "%s de %s (horaire)" % ("Arrêt" if sens == "arret" else "Démarrage", nom),
                             arret if sens == "arret" else demarrage, app_id, "app:" + app_id)
            self._bascule = (self.sys.monotonic(), t)
        except ApiError:                              # une opération vient de commencer : au prochain tour
            self._actions.pop(app_id, None)
            if sens == "arret":
                self._poser(app_id, etat_horaire=dict(self.fiche(app_id)["etat_horaire"], cle=None, arretee=False))

    def recreee_fermee(self, app_id):
        """Mise à jour pendant une fermeture : conteneurs neufs jamais démarrés. Docker pourrait les lancer au prochain
        démarrage du Pi : on retient sur quel démarrage ils ont été créés pour les refermer."""
        self._poser(app_id, etat_horaire=dict(self.fiche(app_id)["etat_horaire"], recree=self._boot or "?"))

    # ================================================================================================ tour de boucle
    def tick(self, docker_dispo):
        """Appelé par la boucle du nœud (2 s). Sans app installée : rien. Les commandes partent dans un fil ou une tâche."""
        if not docker_dispo or not self.apps._installed():
            return
        self._suivre_suspensions()
        self._suivre_horaires()
        if self.mesures.tick() and not (self._fil is not None and self._fil.is_alive()):
            if type(self.sys).__name__ == "System":
                self._fil = threading.Thread(target=self._relever, name="ydz-apps-mesures", daemon=True)
                self._fil.start()
            else:
                self._relever()

    def _relever(self):
        try:
            self.mesures.relever()
            self._apres_releve()
        except Exception as ex:
            print("ydzd : mesures des apps : %r" % ex, flush=True)

    def _actives(self):
        return [a for a in sorted(self.apps._installed()) if self._etats(a) and all(e == "running" for e in self._etats(a))]

    def _apres_releve(self):
        mono = self.sys.monotonic()
        for app_id in self.apps._installed():
            boucle = self.mesures.en_boucle(app_id)
            if self.limitee(app_id) and not self.arret_voulu(app_id):
                memoire = self.fiche(app_id)["memoire"] is not None and any(
                    f["oom"] for c, f in self.mesures.fiches.items() if (self.mesures.ids().get(c) or {}).get("app") == app_id)
                if boucle or memoire:
                    self._retrait_de_fond(app_id, "memoire" if memoire else "redemarrages")
                    continue
            dite = self._boucle_dite.get(app_id)
            if boucle and (dite is None or mono - dite >= BOUCLE_ALERTE_S):
                self._boucle_dite[app_id] = mono
                self._avis("boucle", app_id)

    # ================================================================================================ santé, données, journal
    def sante(self):
        """GET santé des apps : relit processeur et mémoire, et mesure les temps de réponse trop vieux (5 min)."""
        if self.mesures.perimee():
            self.mesures.relever()
        self.mesures.echantillon()
        self.mesures.mesurer_reponses(self._actives())
        out = []
        for a in self.apps.list(self._conteneurs()):
            app = self.apps.catalog.get(a["id"])
            if app is None:
                continue
            m = a.get("maitrise") or {}
            out.append(dict(self.mesures.app(a["id"], self.coeurs), id=a["id"], nom=app["nom"], icone=app["icone"], etat=a["etat"],
                            boucle=self.mesures.en_boucle(a["id"]), cpu_limite=m.get("cpu"), memoire_limite=m.get("memoire"), sans_effet=m.get("sans_effet"),
                            horaire=m.get("horaire"), suspendue=m.get("suspendue"), options=self.options(a["id"])))
        return {"apps": out[:AM.MAX_APPS], "coeurs": self.coeurs, "noyau_memoire": self.noyau_limite_memoire()}

    def donnees(self):
        d = self.mesures.donnees()
        for e in d["apps"]:
            e["nom"] = (self.apps.catalog.get(e["id"]) or {}).get("nom", e["id"])
            e["installee"] = e["id"] in self.apps._installed()
        d["reseau_hote"] = [(self.apps.catalog.get(a) or {}).get("nom", a) for a in d["reseau_hote"]]
        return d

    def journal(self, app_id, lignes=JOURNAL_LIGNES):
        """Les 200 dernières lignes de l'app, masquées. La route a exigé la preuve forte."""
        self.apps._app(app_id, installed=True)
        n = max(10, min(int(lignes), JOURNAL_LIGNES))
        with self.lock:
            t = self.sys.monotonic()
            self._lectures = [x for x in self._lectures if t - x < 60]
            if len(self._lectures) >= JOURNAL_PAR_MIN:
                raise ApiError(429, "Six lectures par minute au plus : réessaie dans un instant.", "trop_vite")
            self._lectures.append(t)
        cmd = self.apps.commande(app_id, "logs", "--no-color", "--timestamps", "--tail", str(n))
        texte, ok, coupe = sortie_bornee(self.sys, cmd, 20, JOURNAL_OCTETS)
        l = lire_journal(texte, n)
        garde, total = [], 0
        for x in reversed(l):
            total += len(x) + 1
            if total > JOURNAL_CARACTERES:
                coupe = True
                break
            garde.append(x)
        return {"id": app_id, "lignes": garde[::-1], "ok": ok, "coupe": coupe}


def sortie_bornee(sys, argv, delai, maxi):
    """(texte, réussie, coupée) d'une commande : les `maxi` DERNIERS octets de sa sortie (une app peut écrire des lignes énormes
    dans son journal). Après `delai` secondes, ou JOURNAL_FLOT octets, tout son groupe de processus est arrêté, et la réponse
    part même si un processus échappé garde la sortie ouverte (A67-09)."""
    p = sys.processus(argv, erreurs=True, groupe=True)
    fin, total, verrou = bytearray(), [0], threading.Lock()

    def lire():
        lit = getattr(p.stdout, "read1", p.stdout.read)
        try:
            while total[0] <= JOURNAL_FLOT:
                b = lit(65536)
                if not b:
                    return
                with verrou:
                    total[0] += len(b)
                    fin.extend(b)
                    if len(fin) > 2 * maxi:
                        del fin[:-maxi]
        except (OSError, ValueError):
            pass
    fil = threading.Thread(target=lire, name="ydz-app-journal", daemon=True)
    fil.start()
    fil.join(delai)
    fini = not fil.is_alive() and total[0] <= JOURNAL_FLOT
    if not fini:
        arreter_groupe(p)
        fil.join(1.0)
    try:
        rc = p.wait(timeout=2)
    except Exception:
        arreter_groupe(p)
        rc = None
    if not fil.is_alive():                                    # sinon un processus échappé tient la sortie : on l'abandonne
        p.stdout.close()
    with verrou:
        brut, coupe = bytes(fin[-maxi:]), total[0] > maxi
    if coupe:
        brut = brut.partition(b"\n")[2] or brut               # la première ligne est coupée au milieu
    return brut.decode("utf-8", "replace"), fini and rc == 0, coupe


def arreter_groupe(p):
    """Tue la commande et ses enfants (`docker` lance un greffon `compose`)."""
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (AttributeError, OSError, TypeError):
        try:
            p.kill()
        except OSError:
            pass


def lire_journal(texte, n):
    """Sortie de `docker compose logs --timestamps` -> `n` lignes au plus, dans l'ordre du temps, heure locale, masquées."""
    from .masque import masquer
    l, dernier, services = [], "", set()
    for i, brut in enumerate((texte or "").split("\n")[-20000:]):
        brut = brut[:JOURNAL_COUPE + 120]                     # 120 : nom du service et heure
        m = RE_LIGNE_JOURNAL.match(brut)
        if m:
            t = AM.epoch(m.group(2) + "Z")
            dernier = m.group(2) + (m.group(3) or "")
            services.add(m.group(1) or "")
            l.append((dernier, i, t, m.group(1) or "", m.group(4)))
        elif brut.strip():
            l.append((dernier, i, None, "", brut))
    l.sort(key=lambda x: (x[0], x[1]))
    out = []
    for _, _, t, service, msg in l[-n:]:
        msg = masquer(msg.replace("\r", " ")[:JOURNAL_COUPE]).rstrip()[:JOURNAL_LIGNE]
        if msg.strip():
            out.append("%s%s%s" % (time.strftime("%d/%m %H:%M:%S  ", time.localtime(t)) if t else "",
                                   "[%s] " % service if len(services) > 1 and service else "", msg))
    return out


# ====================================================================================================== côté hub
class AvisApps:
    """Transforme les avis publiés par chaque nœud en alertes ou en lignes du journal d'activité, une seule fois chacun."""
    CLE = "apps_avis_vus"

    def __init__(self, hub):
        self.hub, self.state, self.sys = hub, hub.node.state, hub.sys
        self.vus = [x for x in (self.state.get(self.CLE) or []) if isinstance(x, str)][-200:]
        self.budget = {}                 # autre Pi -> instants des avis pris en compte
        self._ecrit, self._sale = None, False

    def _nom(self, app_id):
        return self.hub.node.apps.catalog.get(app_id, {}).get("nom", app_id)

    def observer(self, noeuds):
        neufs, mono = [], self.sys.monotonic()
        for n in noeuds:
            if not n.get("en_ligne") or not isinstance(n.get("apps_avis"), list):
                continue
            for a in n["apps_avis"][:AVIS_MAX]:
                if not isinstance(a, dict) or a.get("code") not in CODES or not AM.RE_APP.fullmatch(str(a.get("app"))) \
                        or not re.fullmatch(r"[0-9a-f]{8}", str(a.get("id"))):
                    continue
                cle = "%s:%s" % (n["nom"], a["id"])
                if cle in self.vus:
                    continue
                # A67-08 : un autre Pi qui déraille ne noie ni les alertes, ni le journal, ni le disque du hub. La tour elle-même
                # n'est pas bornée : sept apps fermées à 23 h doivent toutes être notées.
                if n["nom"] != self.hub.node.name:
                    b = self.budget.setdefault(n["nom"], [])
                    b[:] = [x for x in b if mono - x < 3600]
                    if len(b) >= AVIS_PAR_HEURE:
                        continue
                    b.append(mono)
                neufs.append(cle)
                self.vus.append(cle)
                self.dire(n["nom"], a["code"], a["app"], a.get("detail"))
        if neufs:
            del self.vus[:-200]
            self._sale = True
        if self._sale and (self._ecrit is None or mono - self._ecrit >= AVIS_ECRITURE_S):
            self.sauver()
        return neufs

    def sauver(self):
        if self._sale:
            self._ecrit, self._sale = self.sys.monotonic(), False
            self.state.set(self.CLE, list(self.vus))

    def dire(self, noeud, code, app_id, detail):
        nom, sur = self._nom(app_id), "" if noeud == self.hub.node.name else " (%s)" % self.hub.aff(noeud)
        if code in ("horaire_arret", "horaire_demarrage"):       # un arrêt voulu n'est pas une alerte : journal d'activité
            self.hub.activite.auto("%s de %s par son horaire%s" % ("Arrêt" if code == "horaire_arret" else "Démarrage", nom, sur), categorie="app_suivi")
            return
        jeux = getattr(self.hub, "jeux", None)
        if code == "boucle" and jeux is not None and jeux.plantage(noeud, app_id, "boucle"):      # 1.0.70 : l'alerte dédiée, pas deux
            return
        niveau, texte = {
            # « ne tenait pas » seulement quand la cause est établie (A67-01)
            "limite_retiree": ("warn", ("%s%s ne tenait pas avec sa limite (%s) : la limite a été retirée et l'app relancée sans elle."
                                        if detail in ("memoire", "redemarrages") else
                                        "La limite de %s%s a été retirée par précaution (%s) et l'app relancée sans elle.")
                               % (nom, sur, RAISONS.get(detail if isinstance(detail, str) else "", RAISONS["arret"]))),
            "suspension_oubliee": ("info", "%s%s est suspendue depuis plus de 24 h : reprends-la, ou arrête-la pour libérer sa mémoire." % (nom, sur)),
            "boucle": ("warn", "%s%s redémarre en boucle : 3 redémarrages en 10 minutes. Regarde son journal, ou arrête-la." % (nom, sur)),
            "horaire_echec": ("warn", "%s%s n'a pas pu %s à l'heure prévue, après 3 essais. Regarde sa fiche."
                              % (nom, sur, "s'arrêter" if detail == "arret" else "démarrer"))}[code]
        self.hub.alerte("app_suivi", niveau, texte, app=app_id)


# --- réponses d'un autre Pi, refaites champ par champ -----------------------------------------------------------
def _nb(v, maxi):
    return v if type(v) in (int, float) and v == v and 0 <= v <= maxi else None


def _paire(v):
    return [v[0], v[1]] if isinstance(v, list) and len(v) == 2 and all(entier(x, 0, 10 ** 15) for x in v) else [0, 0]


def filtrer_horaire(h):
    p = horaire_propre(h)
    if p:
        p.update(fermee=h.get("fermee") is True, **{k: h[k] if entier(h.get(k), 0, 2 ** 40) else None for k in ("prochain_arret", "prochain_demarrage")})
    return p


def filtrer_sante(d, catalogue):
    d = d if isinstance(d, dict) else {}
    coeurs = d["coeurs"] if entier(d.get("coeurs"), 1, 256) else 4
    out = []
    for a in (d.get("apps") if isinstance(d.get("apps"), list) else [])[:AM.MAX_APPS]:
        if not isinstance(a, dict) or a.get("id") not in catalogue:
            continue
        o = a.get("options") if isinstance(a.get("options"), dict) else {}
        r, dn = a.get("reponse"), a.get("donnees")
        out.append({"id": a["id"], "nom": catalogue[a["id"]]["nom"], "icone": catalogue[a["id"]]["icone"],
                    "etat": a.get("etat") if a.get("etat") in ("actif", "arrete", "partiel", "erreur", "suspendue") else "erreur",
                    **{k: a[k] if entier(a.get(k), 0, 2 ** 53) else None for k in ("depuis", "conteneurs", "redemarrages", "redemarrages_7j", "memoire", "suspendue")},
                    "cpu": _nb(a.get("cpu"), 256), "reseau_hote": a.get("reseau_hote") is True, "web": a.get("web") is True, "boucle": a.get("boucle") is True, "mesure": a.get("mesure") is not False,
                    "sans_effet": a.get("sans_effet") if a.get("sans_effet") in ("noyau", "ecart") else None,
                    "donnees": {k: dn[k] if entier(dn.get(k), 0, 10 ** 15) else 0 for k in ("rx", "tx")} if isinstance(dn, dict) else None,
                    "reponse": {k: _nb(r.get(k), 2 ** 40) for k in ("t", "ms", "code")} if isinstance(r, dict) else None,
                    "cpu_limite": a.get("cpu_limite") if cpu_ok(a.get("cpu_limite")) else None,
                    "memoire_limite": a.get("memoire_limite") if memoire_ok(a.get("memoire_limite")) else None,
                    "horaire": filtrer_horaire(a.get("horaire")),
                    "options": {"cpu": [c for c in CPU if c in (o.get("cpu") if isinstance(o.get("cpu"), list) else [])],
                                "memoire": [m for m in MEMOIRE if m in (o.get("memoire") if isinstance(o.get("memoire"), list) else [])],
                                "plancher": _nb(o.get("plancher"), 10 ** 6), "raison": str(o.get("raison") or "")[:160],
                                "noyau_memoire": o.get("noyau_memoire") is not False, "services": _nb(o.get("services"), 64), "coeurs": coeurs}})
    return {"apps": out, "coeurs": coeurs, "noyau_memoire": d.get("noyau_memoire") is not False}


def filtrer_donnees(d, catalogue):
    d = d if isinstance(d, dict) else {}
    noms = {a["nom"] for a in catalogue.values()}
    j = d.get("depuis")
    return {"apps": [{"id": a["id"], "nom": catalogue[a["id"]]["nom"], "installee": a.get("installee") is True,
                      **{k: _paire(a.get(k)) for k in ("aujourdhui", "j7", "mois")}}
                     for a in (d.get("apps") if isinstance(d.get("apps"), list) else [])[:AM.MAX_APPS] if isinstance(a, dict) and a.get("id") in catalogue],
            "reseau_hote": [x for x in (d.get("reseau_hote") if isinstance(d.get("reseau_hote"), list) else []) if isinstance(x, str) and x in noms][:AM.MAX_APPS],
            "depuis": j if isinstance(j, str) and AM.RE_JOUR.fullmatch(j) else None, "lu": d["lu"] if entier(d.get("lu"), 0, 2 ** 40) else None}

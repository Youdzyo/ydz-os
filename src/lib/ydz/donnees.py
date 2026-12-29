"""Données Internet de la tour (1.0.59) : compteur, forfait 4G, mode « économie de données ».

La connexion de la maison passe par un forfait 4G : chaque Mo compte. Trois briques :

  Compteur   la tour lit ce qui passe réellement par son interface réseau (celle de la route par défaut) :
             /sys/class/net/<interface>/statistics/rx_bytes et tx_bytes, par la couche `sys` (une simple lecture de
             fichier, aucune commande). Cumul par jour (30 jours gardés), par mois (12 gardés) et sur la période du
             forfait. Remise à zéro du compteur du noyau (redémarrage du Pi : boot_id différent ; interface relancée :
             valeur plus petite) : la nouvelle valeur compte depuis zéro, rien n'est perdu ni compté deux fois.
             Écriture de l'état AU PLUS une fois par heure (et à l'arrêt du démon) : le dernier relevé brut part avec
             les cumuls, donc un démon tué entre deux écritures recompte ce qui manque au relevé suivant (même
             démarrage du Pi) ; seul un redémarrage du Pi entre deux écritures perd au plus une heure.
             Honnêteté : c'est le trafic de la TOUR (ses apps comprises), pas celui de toute la maison. Quand
             l'interface est celle de la box (Ethernet, Wi-Fi), le trafic local (sauvegarde vers le PC, autres Pi,
             téléphone qui affiche l'interface) passe par la même interface et est compté avec : les compteurs du
             noyau ne séparent pas les destinations, et les séparer demanderait une commande privilégiée nouvelle
             (iptables, nftables) : non. L'état publié le dit (`portee`), l'interface l'écrit en clair. Quand
             l'interface est un modem 4G branché sur le Pi (wwan*, ppp*, usb*, rmnet*), elle ne porte que
             l'Internet : `portee` = « internet ».
  Forfait    facultatif : N Go par mois, remis à zéro le J du mois (1 à 28). Alertes à 80 % et à 100 %, une seule fois
             chacune par période (niveau « warn », type « donnees », budget de notifications à part : jamais pris sur
             celui des alertes critiques). D'un coup au-delà de 100 % : seule l'alerte « 100 % » part.
  Économie   interrupteur (éteint par défaut), option « l'activer tout seul à 80 % du forfait » (et le rendre à la
             période suivante s'il s'est activé tout seul). Quand il est allumé, les autres modules espacent ou
             suspendent ce qu'ils font tout seuls (voir EFFETS_ECO) ; jamais les alertes, la sauvegarde, l'accès à
             distance, l'heure, ni une mise à jour lancée à la main. Une mise à jour de YDZ OS en attente depuis plus
             de 3 jours pendant le mode économie déclenche une alerte claire (une fois par version).

Chaque champ venu d'un client est vérifié strictement (entiers exacts bornés, booléens stricts, listes fermées) ;
un état persisté abîmé (fichier modifié à la main) retombe sur les défauts sans rien casser.
"""
import datetime
import re
import threading
import time

from .core import ApiError
from .metrics import default_iface, parse_netdev

CLE_REGLAGES = "donnees_reglages"      # forfait, économie, alertes déjà parties (écrit à chaque changement, rare)
CLE_COMPTEUR = "donnees_compteur"      # cumuls et dernier relevé (au plus une écriture par heure, plus l'arrêt)
JOURS_GARDES = 30
MOIS_GARDES = 12
LECTURE_S = 60                         # un relevé des compteurs par minute (lecture de fichier, rien n'est écrit)
ECRITURE_S = 3600                      # au plus une écriture de l'état par heure
FORFAIT_GO = (1, 1000)                 # bornes du forfait, en Go
JOUR_REMISE = (1, 28)                  # jour de remise à zéro (28 au plus : il existe chaque mois)
DEBIT_ECO = ("jour", "jamais")         # mesure du débit en mode économie
MAJ_ATTENTE_S = 3 * 86400              # mode économie : alerte si une mise à jour de YDZ OS attend depuis 3 jours (et tous les 3 jours)
MAJ_REESSAI_S = 3600                   # A59-01 : alerte refusée par le limiteur ou un canal : nouvel essai au plus une fois par heure
DEBIT_MAX_OCTETS_S = 1_250_000_000     # 10 Gbit/s : au-delà, un écart de compteur est une incohérence (jeté)
OCTETS_MAX = 10 ** 15
GO = 1_000_000_000
DEBIT_FENETRE, DEBIT_MAX = 60, 20      # 20 réglages par minute et par client, au plus

RE_IFACE = re.compile(r"(?!\.)[A-Za-z0-9_.-]{1,15}")   # A59-06 : ni « . », ni « .. », ni nom qui commence par un point
RE_MOBILE = re.compile(r"(wwan|ppp|rmnet|wwp|usb)[A-Za-z0-9_.-]*")
RE_BOOT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
RE_JOUR = re.compile(r"\d{4}-\d{2}-\d{2}")
RE_MOIS = re.compile(r"\d{4}-\d{2}")
PAR_ECO = ("main", "mode", "auto80")

DEFAUTS = {"forfait_go": None, "jour": 1, "eco": False, "eco_auto80": False, "eco_auto80_local": False, "eco_par": None,
           "eco_debit": "jour", "eco_depuis": None, "alertes": {"periode": None, "p80": False, "p100": False, "auto": False},
           "maj_alerte": None}
RE_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}(\.\d{1,4})?")

# Ce que le mode économie change (texte affiché tel quel par l'interface).
EFFETS_ECO = [
    "Mesure du débit : une fois par jour (ou jamais, réglable) au lieu de la cadence choisie ; pas de test complet la nuit.",
    "Mises à jour de YDZ OS : vérifiées une fois par jour ; téléchargement automatique suspendu (« Télécharger » à la main). "
    "Une alerte tous les 3 jours tant qu'une version attend ; au-delà de 14 jours, elle est téléchargée (quelques Mo) et "
    "installée quand même à 04:00 si l'installation automatique de nuit est allumée : ce sont souvent des correctifs de "
    "sécurité.",
    "Flash info : suspendu.",
    "Météo et agenda : relevés toutes les 3 h.",
    "Canal Claude : relevé toutes les minutes au lieu de toutes les 5 s.",
    "Jamais touchés : alertes, sauvegarde, accès à distance, heure, mises à jour lancées à la main.",
]

# Inventaire de ce que le démon envoie ou télécharge TOUT SEUL sur Internet (ordres de grandeur, en Mo par jour).
# « normal » et « eco » : estimations ; None = pas concerné / variable. Tenu à jour à la main avec le code.
INVENTAIRE = [
    {"cle": "controle", "nom": "Contrôle du débit (Cloudflare)", "cadence": "toutes les heures (réglable)",
     "normal_mo": 360, "eco_mo": 15, "eco": "1 fois par jour ou jamais"},
    {"cle": "debit_nuit", "nom": "Test de débit complet (03:30)", "cadence": "chaque nuit, si le contrôle est fréquent",
     "normal_mo": 60, "eco_mo": 0, "eco": "suspendu"},
    {"cle": "canal", "nom": "Canal Claude (ntfy), s'il est activé", "cadence": "toutes les 5 s",
     "normal_mo": 60, "eco_mo": 5, "eco": "toutes les minutes"},
    {"cle": "agenda", "nom": "Agenda (.ics), par calendrier", "cadence": "toutes les 30 min",
     "normal_mo": 5, "eco_mo": 1, "eco": "toutes les 3 h"},
    {"cle": "meteo", "nom": "Météo, 7 jours et alertes (Open-Meteo)", "cadence": "toutes les 15 min",
     "normal_mo": 1.2, "eco_mo": 0.1, "eco": "toutes les 3 h"},
    {"cle": "infos", "nom": "Flash info (RSS), si quelqu'un écoute", "cadence": "toutes les 30 min au plus",
     "normal_mo": 1, "eco_mo": 0, "eco": "suspendu"},
    {"cle": "maj_ydz", "nom": "Mises à jour de YDZ OS : vérification", "cadence": "toutes les 6 h (réponse 304 le plus souvent)",
     "normal_mo": 0.1, "eco_mo": 0.03, "eco": "1 fois par jour"},
    {"cle": "maj_ydz_paquet", "nom": "Mises à jour de YDZ OS : paquet", "cadence": "à chaque version (≈ 4 Mo)",
     "normal_mo": None, "eco_mo": 0, "eco": "à la main seulement"},
    {"cle": "maj_apps", "nom": "Mises à jour des apps : vérification", "cadence": "1 fois par jour (requêtes HEAD)",
     "normal_mo": 0.1, "eco_mo": 0.1, "eco": "inchangé (déjà 1 fois par jour)"},
    {"cle": "images", "nom": "Images des apps", "cadence": "jamais tout seul (bouton « Mettre à jour »)",
     "normal_mo": 0, "eco_mo": 0, "eco": "inchangé"},
    {"cle": "notifs", "nom": "Notifications (ntfy, Discord)", "cadence": "à chaque alerte",
     "normal_mo": 0.5, "eco_mo": 0.5, "eco": "jamais suspendues"},
    {"cle": "agents", "nom": "API en ligne des agents (si choisie)", "cadence": "missions programmées",
     "normal_mo": None, "eco_mo": None, "eco": "inchangé (tu les programmes)"},
    {"cle": "systeme", "nom": "Hors démon : heure (NTP), Tailscale, listes de paquets Debian", "cadence": "système",
     "normal_mo": 10, "eco_mo": 10, "eco": "pas piloté par YDZ"},
]


def entier(v, lo, hi):
    """Entier Python exact (ni booléen, ni décimal, ni texte) dans [lo, hi]."""
    return type(v) is int and lo <= v <= hi


def _octets(v):
    return v if entier(v, 0, OCTETS_MAX) else 0


def _paire(v):
    """[rx, tx] d'un état persisté, ou [0, 0] s'il est abîmé."""
    if isinstance(v, list) and len(v) == 2:
        return [_octets(v[0]), _octets(v[1])]
    return [0, 0]


def jour_de(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def debut_periode(t, jour):
    """Premier jour (date) de la période du forfait qui contient l'instant t (remise à zéro le `jour` du mois)."""
    d = datetime.date.fromtimestamp(t)
    if d.day >= jour:
        return d.replace(day=jour)
    m, a = (d.month - 1, d.year) if d.month > 1 else (12, d.year - 1)
    return datetime.date(a, m, jour)


def fin_periode(debut):
    """Dernier jour (date) de la période qui commence à `debut`."""
    m, a = (debut.month + 1, debut.year) if debut.month < 12 else (1, debut.year + 1)
    return datetime.date(a, m, debut.day) - datetime.timedelta(days=1)


def portee(iface):
    """« internet » pour un modem 4G branché sur le Pi, sinon « local_compris » (box Ethernet ou Wi-Fi)."""
    return "internet" if iface and RE_MOBILE.fullmatch(iface) else "local_compris"


class Donnees:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.lock = threading.RLock()
        self.c = self._charger_compteur()
        self.iface = None
        self.disponible = False
        self._lu = None                     # horloge monotone du dernier relevé
        self._ecrit = self.sys.monotonic()  # première écriture au plus tôt une heure après le démarrage
        self._sale = False
        self._debits = {}
        self.ecritures = 0                  # écritures du compteur (essais)
        self._maj_essai = None              # A59-01 : dernier essai d'alerte « mise à jour en attente » (monotone)

    # =========================================================================================== réglages
    def reglages(self):
        """Réglages persistés, vérifiés un par un (repli sur le défaut pour une valeur abîmée)."""
        r = self.state.get(CLE_REGLAGES)
        r = r if isinstance(r, dict) else {}
        go = r.get("forfait_go")
        a = r.get("alertes") if isinstance(r.get("alertes"), dict) else {}
        per = a.get("periode")
        maj = r.get("maj_alerte") if isinstance(r.get("maj_alerte"), dict) else {}
        dep = r.get("eco_depuis")
        return {"forfait_go": go if entier(go, *FORFAIT_GO) else None,
                "jour": r.get("jour") if entier(r.get("jour"), *JOUR_REMISE) else DEFAUTS["jour"],
                "eco": r.get("eco") if isinstance(r.get("eco"), bool) else False,
                "eco_auto80": r.get("eco_auto80") if isinstance(r.get("eco_auto80"), bool) else False,
                "eco_auto80_local": r.get("eco_auto80_local") if isinstance(r.get("eco_auto80_local"), bool) else False,
                "eco_par": r.get("eco_par") if r.get("eco_par") in PAR_ECO else None,
                "eco_debit": r.get("eco_debit") if r.get("eco_debit") in DEBIT_ECO else DEFAUTS["eco_debit"],
                "eco_depuis": dep if entier(dep, 0, 2 ** 40) else None,
                "alertes": {"periode": per if isinstance(per, str) and RE_JOUR.fullmatch(per) else None,
                            "p80": a.get("p80") is True, "p100": a.get("p100") is True, "auto": a.get("auto") is True},
                # A59-01 : dernière alerte « mise à jour en attente » ACCEPTÉE (version, moment) ; répétée tous les 3 jours
                "maj_alerte": {"version": maj["version"], "t": maj["t"]}
                if isinstance(maj.get("version"), str) and RE_VERSION.fullmatch(maj["version"]) and entier(maj.get("t"), 0, 2 ** 40)
                else None}

    def eco_actif(self):
        return self.reglages()["eco"]

    def avec_eco(self, r, actif, par):
        """Copie des réglages `r` avec l'économie posée à `actif` (par « main », « mode » ou « auto80 »)."""
        r = dict(r, alertes=dict(r["alertes"]))
        if r["eco"] != actif:
            r["eco_depuis"] = int(self.sys.now()) if actif else None
        r["eco"] = actif
        r["eco_par"] = par if actif else None
        return r

    def apres_eco(self):
        """Après un changement du mode économie : les cadences se replanifient tout de suite. A59-04 : en sortant de
        l'économie, la prochaine vérification des mises à jour de YDZ OS repart dans quelques minutes (pas dans 24 h)."""
        try:
            self.hub.reseau._prochain_controle = None
        except Exception:
            pass
        try:
            if not self.eco_actif():
                self.hub.majydz.apres_economie()
        except Exception:
            pass

    def auto80_permis(self, r=None):
        """A59-03 : l'économie automatique à 80 % ne compte que si le compteur ne voit QUE l'Internet (modem 4G sur le
        Pi), ou si Justin l'a forcée en connaissance de cause (le compteur inclut alors le réseau local : il surestime)."""
        r = r or self.reglages()
        return bool(r["eco_auto80"] and (portee(self.iface) == "internet" or r["eco_auto80_local"]))

    def _debit(self, client):
        if client is None:
            return
        t = self.sys.monotonic()
        for k in [k for k, v in self._debits.items() if not v or t - v[-1] >= DEBIT_FENETRE]:
            del self._debits[k]
        l = self._debits.setdefault(str(client)[:64], [])
        l[:] = [x for x in l if t - x < DEBIT_FENETRE]
        if len(l) >= DEBIT_MAX:
            raise ApiError(429, "Trop de réglages d'un coup : attends une minute.", "trop_vite")
        if len(self._debits) > 64:
            del self._debits[min(self._debits, key=lambda k: self._debits[k][-1] if self._debits[k] else 0)]
        l.append(t)

    def regler(self, b, client=None):
        """POST /api/donnees : {forfait_go (null = pas de forfait), jour, eco, eco_auto80, eco_auto80_local, eco_debit}."""
        permis = {"forfait_go", "jour", "eco", "eco_auto80", "eco_auto80_local", "eco_debit"}
        if not isinstance(b, dict) or not b:
            raise ApiError(400, "Indique au moins un réglage (forfait_go, jour, eco, eco_auto80, eco_debit).", "champ")
        en_trop = set(b) - permis
        if en_trop:
            raise ApiError(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
        if "forfait_go" in b and b["forfait_go"] is not None and not entier(b["forfait_go"], *FORFAIT_GO):
            raise ApiError(400, "Forfait : un nombre entier de Go, de %d à %d (ou rien)." % FORFAIT_GO, "forfait_go")
        if "jour" in b and not entier(b["jour"], *JOUR_REMISE):
            raise ApiError(400, "Jour de remise à zéro : de %d à %d." % JOUR_REMISE, "jour")
        for k in ("eco", "eco_auto80", "eco_auto80_local"):
            if k in b and not isinstance(b[k], bool):
                raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
        if "eco_debit" in b and b["eco_debit"] not in DEBIT_ECO:
            raise ApiError(400, "Mesure du débit en économie : « jour » ou « jamais ».", "eco_debit")
        with self.lock:
            self._debit(client)
            r = self.reglages()
            avant_jour = r["jour"]
            if "forfait_go" in b:
                r["forfait_go"] = b["forfait_go"]
            if "jour" in b:
                r["jour"] = b["jour"]
            for k in ("eco_auto80", "eco_auto80_local", "eco_debit"):
                if k in b:
                    r[k] = b[k]
            change_eco = "eco" in b and b["eco"] != r["eco"]
            if change_eco:
                r = self.avec_eco(r, b["eco"], "main")
            self.state.set(CLE_REGLAGES, r)
            if r["jour"] != avant_jour:
                self._recalculer_periode()
                # A59-08 : nouvelle date de remise : les alertes déjà parties ne repartent pas si le pourcentage recalculé
                # reste au-dessus de leur seuil (elles se réarment seulement s'il passe dessous)
                p = self.periode(r)
                pc = p["pourcent"] or 0
                a = r["alertes"]
                r["alertes"] = {"periode": p["debut"], "p80": a["p80"] and pc >= 80, "p100": a["p100"] and pc >= 100,
                                "auto": a["auto"] and pc >= 80}
                self.state.set(CLE_REGLAGES, r)
        if change_eco:
            self.apres_eco()
        return self.status()

    # =========================================================================================== compteur
    def _charger_compteur(self):
        c = self.state.get(CLE_COMPTEUR)
        c = c if isinstance(c, dict) else {}
        iface = c.get("iface")
        boot = c.get("boot")
        jours = c.get("jours") if isinstance(c.get("jours"), dict) else {}
        mois = c.get("mois") if isinstance(c.get("mois"), dict) else {}
        per = c.get("periode") if isinstance(c.get("periode"), dict) else {}
        out = {"iface": iface if isinstance(iface, str) and RE_IFACE.fullmatch(iface) else None,
               "boot": boot if isinstance(boot, str) and RE_BOOT.fullmatch(boot) else None,
               "rx": c.get("rx") if entier(c.get("rx"), 0, 2 ** 64) else None,
               "tx": c.get("tx") if entier(c.get("tx"), 0, 2 ** 64) else None,
               "t": c.get("t") if entier(c.get("t"), 0, 2 ** 40) else None,
               "jours": {k: _paire(v) for k, v in list(jours.items())[:200] if isinstance(k, str) and RE_JOUR.fullmatch(k)},
               "mois": {k: _paire(v) for k, v in list(mois.items())[:200] if isinstance(k, str) and RE_MOIS.fullmatch(k)},
               "periode": {"debut": per.get("debut") if isinstance(per.get("debut"), str) and RE_JOUR.fullmatch(per["debut"])
                           else None, "rx": _octets(per.get("rx")), "tx": _octets(per.get("tx"))}}
        out["jours"] = dict(sorted(out["jours"].items())[-JOURS_GARDES:])
        out["mois"] = dict(sorted(out["mois"].items())[-MOIS_GARDES:])
        return out

    def _interface(self):
        nd = parse_netdev(self.sys.read("/proc/net/dev", "") or "")
        i = default_iface(self.sys.read("/proc/net/route", "") or "", nd)
        return i if isinstance(i, str) and RE_IFACE.fullmatch(i) and i != "lo" else None

    def _lire_entier(self, chemin):
        try:
            v = int((self.sys.read(chemin, "") or "").strip())
        except (TypeError, ValueError):
            return None
        return v if 0 <= v < 2 ** 64 else None

    def mesurer(self):
        """Un relevé : lit les compteurs de l'interface et ajoute l'écart aux cumuls (en mémoire). Renvoie l'écart."""
        iface = self._interface()
        if not iface:
            self.iface, self.disponible = None, False
            return 0, 0
        base = "/sys/class/net/%s/statistics/" % iface
        rx, tx = self._lire_entier(base + "rx_bytes"), self._lire_entier(base + "tx_bytes")
        if rx is None or tx is None:
            self.iface, self.disponible = iface, False
            return 0, 0
        boot = (self.sys.read("/proc/sys/kernel/random/boot_id", "") or "").strip()
        boot = boot if RE_BOOT.fullmatch(boot) else None
        now = int(self.sys.now())
        self.iface, self.disponible = iface, True
        with self.lock:
            c = self.c
            drx = dtx = 0
            if c["iface"] == iface and c["rx"] is not None and c["tx"] is not None:
                if boot and c["boot"] and boot != c["boot"]:
                    drx, dtx = rx, tx                       # le Pi a redémarré : le compteur repart de zéro
                else:
                    drx = rx - c["rx"] if rx >= c["rx"] else rx      # compteur remis à zéro (interface relancée)
                    dtx = tx - c["tx"] if tx >= c["tx"] else tx
                ecart = max(LECTURE_S, min(40 * 86400, now - (c["t"] or now)))
                if drx + dtx > DEBIT_MAX_OCTETS_S * ecart:
                    drx = dtx = 0                           # incohérent (horloge, compteur farfelu) : jeté
            # interface changée (ou premier relevé) : point de départ seulement, rien n'est compté
            c.update(iface=iface, boot=boot or c["boot"], rx=rx, tx=tx, t=now)
            if drx or dtx:
                self._ajouter(now, drx, dtx)
            self._sale = True
        return drx, dtx

    def _ajouter(self, now, drx, dtx):
        c = self.c
        j = jour_de(now)
        m = j[:7]
        v = c["jours"].get(j, [0, 0])
        c["jours"][j] = [min(OCTETS_MAX, v[0] + drx), min(OCTETS_MAX, v[1] + dtx)]
        if len(c["jours"]) > JOURS_GARDES:
            c["jours"] = dict(sorted(c["jours"].items())[-JOURS_GARDES:])
        v = c["mois"].get(m, [0, 0])
        c["mois"][m] = [min(OCTETS_MAX, v[0] + drx), min(OCTETS_MAX, v[1] + dtx)]
        if len(c["mois"]) > MOIS_GARDES:
            c["mois"] = dict(sorted(c["mois"].items())[-MOIS_GARDES:])
        debut = debut_periode(now, self.reglages()["jour"]).isoformat()
        p = c["periode"]
        if p["debut"] != debut:
            c["periode"] = p = {"debut": debut, "rx": 0, "tx": 0}
        p["rx"], p["tx"] = min(OCTETS_MAX, p["rx"] + drx), min(OCTETS_MAX, p["tx"] + dtx)

    def _recalculer_periode(self):
        """Jour de remise changé : la période repart des jours gardés (30 jours au plus)."""
        with self.lock:
            debut = debut_periode(self.sys.now(), self.reglages()["jour"]).isoformat()
            rx = sum(v[0] for k, v in self.c["jours"].items() if k >= debut)
            tx = sum(v[1] for k, v in self.c["jours"].items() if k >= debut)
            self.c["periode"] = {"debut": debut, "rx": rx, "tx": tx}
            self._sale = True

    def sauver(self, force=False):
        """Écrit les cumuls : au plus une fois par heure, ou tout de suite à l'arrêt (force)."""
        with self.lock:
            if not self._sale:
                return False
            if not force and self.sys.monotonic() - self._ecrit < ECRITURE_S:
                return False
            c = self.c
            d = {"v": 1, "iface": c["iface"], "boot": c["boot"], "rx": c["rx"], "tx": c["tx"], "t": c["t"],
                 "jours": {k: list(v) for k, v in c["jours"].items()}, "mois": {k: list(v) for k, v in c["mois"].items()},
                 "periode": dict(c["periode"])}
            try:
                self.state.set(CLE_COMPTEUR, d)
            except Exception:
                return False
            self._ecrit = self.sys.monotonic()
            self._sale = False
            self.ecritures += 1
            return True

    # =========================================================================================== période, alertes
    def periode(self, r=None):
        r = r or self.reglages()
        now = self.sys.now()
        d = debut_periode(now, r["jour"])
        with self.lock:
            p = self.c["periode"]
            total = p["rx"] + p["tx"] if p["debut"] == d.isoformat() else 0
        out = {"debut": d.isoformat(), "fin": fin_periode(d).isoformat(), "octets": total, "pourcent": None,
               "jours_restants": (fin_periode(d) - datetime.date.fromtimestamp(now)).days + 1}
        if r["forfait_go"]:
            out["pourcent"] = round(100.0 * total / (r["forfait_go"] * GO), 1)
        return out

    def tick(self):
        """Appelé par la boucle du hub (toutes les 2 s) : un relevé par minute, puis forfait et mises à jour."""
        mono = self.sys.monotonic()
        if self._lu is not None and mono - self._lu < LECTURE_S:
            return
        self._lu = mono
        try:
            self.mesurer()
        except Exception:
            pass
        try:
            self.verifier_forfait()
        except Exception:
            pass
        try:
            self.verifier_maj_attente()
        except Exception:
            pass
        self.sauver()

    def verifier_forfait(self):
        """Alertes 80 % / 100 % (une fois chacune par période) ; économie automatique à 80 % si demandée."""
        with self.lock:
            r = self.reglages()
            p = self.periode(r)
            ecrire, alertes, eco_change = False, [], False
            # sans forfait (et sans économie automatique), rien à suivre : aucune écriture
            if r["alertes"]["periode"] != p["debut"] and (r["forfait_go"] or r["eco_par"] == "auto80"):
                if r["alertes"]["periode"] is not None and r["eco"] and r["eco_par"] == "auto80":
                    r = self.avec_eco(r, False, None)        # nouvelle période : l'économie automatique se retire
                    eco_change = True
                    alertes.append(("info", "Nouvelle période du forfait : le mode économie de données, activé tout "
                                            "seul à 80 %, est désactivé."))
                r["alertes"] = {"periode": p["debut"], "p80": False, "p100": False, "auto": False}
                ecrire = True
            pc = p["pourcent"]
            if pc is not None:
                # A59-03 : l'alerte dit ce que le compteur voit (réseau local compris, ou Internet seul)
                quoi = ("compteur de la tour, Internet seul" if portee(self.iface) == "internet"
                        else "compteur de la tour, réseau local compris : il surestime")
                go = "%s Go sur %d" % (_fr(round(p["octets"] / GO, 1)), r["forfait_go"])
                if pc >= 100 and not r["alertes"]["p100"]:
                    r["alertes"]["p100"] = r["alertes"]["p80"] = True
                    ecrire = True
                    alertes.append(("warn", "Forfait 4G dépassé : %s (%s)." % (go, quoi)))
                elif pc >= 80 and not r["alertes"]["p80"]:
                    r["alertes"]["p80"] = True
                    ecrire = True
                    alertes.append(("warn", "Forfait 4G : 80 %% consommés (%s, %s)." % (go, quoi)))
                # A59-03 : une seule fois par période ; éteinte à la main, elle le reste jusqu'à la période suivante
                if pc >= 80 and self.auto80_permis(r) and not r["eco"] and not r["alertes"]["auto"]:
                    r = self.avec_eco(r, True, "auto80")
                    r["alertes"]["auto"] = True
                    ecrire = eco_change = True
                    alertes.append(("warn", "Mode économie de données activé tout seul (80 %% du forfait, %s)." % quoi))
            if ecrire:
                self.state.set(CLE_REGLAGES, r)
        if eco_change:
            self.apres_eco()
        for niveau, texte in alertes:
            self.hub.alerte("donnees", niveau, texte)
        return [t for _, t in alertes]

    def verifier_maj_attente(self):
        """Mode économie : une mise à jour de YDZ OS qui attend depuis plus de 3 jours -> une alerte, répétée tous les
        3 jours tant qu'elle attend. A59-01 : type « maj_ydz » (une alerte de sécurité, rangée avec les mises à jour :
        elle traverse le mode Cinéma et ne dépend pas de la case « Données 4G ») ; elle n'est notée comme faite
        qu'APRÈS un envoi accepté (sinon nouvel essai dans l'heure)."""
        r = self.reglages()
        if not r["eco"]:
            return None
        maj = getattr(self.hub, "majydz", None)
        if maj is None:
            return None
        v, depuis = maj.attente_la_plus_vieille()
        now = self.sys.now()
        if not v or depuis is None or now - depuis < MAJ_ATTENTE_S:
            return None
        der = r["maj_alerte"]
        if der and der["version"] == v and now - der["t"] < MAJ_ATTENTE_S:
            return None
        mono = self.sys.monotonic()
        if self._maj_essai is not None and mono - self._maj_essai < MAJ_REESSAI_S:
            return None
        self._maj_essai = mono
        jours = int((now - depuis) // 86400)
        envoye = self.hub.alerte("maj_ydz", "warn", "Mode économie de données : YDZ OS %s attend depuis %d jours (elle "
                                 "peut contenir des correctifs de sécurité). Installe-la à la main : Réglages > Mises à "
                                 "jour." % (v, jours),
                                 version=v, cle_limite=("maj_ydz", "attente", v, int(now) // MAJ_ATTENTE_S))
        if not envoye:
            return None
        with self.lock:
            r = self.reglages()
            r["maj_alerte"] = {"version": v, "t": int(now)}
            self.state.set(CLE_REGLAGES, r)
        return v

    # =========================================================================================== état publié
    def resume(self):
        """Bloc « donnees » de /api/etat : court (aujourd'hui, période, forfait, économie)."""
        r = self.reglages()
        now = self.sys.now()
        with self.lock:
            j = self.c["jours"].get(jour_de(now), [0, 0])
            m = self.c["mois"].get(jour_de(now)[:7], [0, 0])
        return {"disponible": self.disponible, "interface": self.iface, "portee": portee(self.iface),
                "aujourdhui": {"rx": j[0], "tx": j[1]}, "mois": {"rx": m[0], "tx": m[1]},
                "periode": self.periode(r),
                "forfait": {"go": r["forfait_go"], "jour": r["jour"]},
                "eco": {"actif": r["eco"], "auto80": r["eco_auto80"], "auto80_local": r["eco_auto80_local"],
                        "auto80_effectif": self.auto80_permis(r), "par": r["eco_par"], "debit": r["eco_debit"],
                        "depuis": r["eco_depuis"]}}

    def status(self):
        """GET /api/donnees : le résumé, plus l'historique, l'inventaire et les bornes."""
        out = self.resume()
        with self.lock:
            out["jours"] = [{"date": k, "rx": v[0], "tx": v[1]} for k, v in sorted(self.c["jours"].items())]
            out["mois_liste"] = [{"mois": k, "rx": v[0], "tx": v[1]} for k, v in sorted(self.c["mois"].items())]
        out["inventaire"] = [dict(x) for x in INVENTAIRE]
        try:                                                 # 1.0.73 : les sondes vers Internet, d'après les cibles de Justin
            mo = round(self.hub.sondes.cout() / 1e6, 1)
            if mo:
                out["inventaire"].insert(5, {"cle": "sondes", "nom": "Sondes de disponibilité (cibles sur Internet)", "cadence": "selon chaque cible, 5 min au moins",
                                             "normal_mo": mo, "eco_mo": mo, "eco": "une par heure et par cible"})
        except Exception:                                    # noqa: BLE001
            pass
        out["effets_eco"] = list(EFFETS_ECO)
        out["bornes"] = {"forfait_go": list(FORFAIT_GO), "jour": list(JOUR_REMISE), "eco_debit": list(DEBIT_ECO)}
        try:
            out["controle"] = self.hub.reseau.status_cadence()
        except Exception:
            out["controle"] = None
        return out


def _fr(v):
    return str(v).replace(".", ",")

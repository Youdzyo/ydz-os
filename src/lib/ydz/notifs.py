"""Notifications vers le téléphone (1.0.11) : Discord (webhook) et ntfy, plus le « veilleur » qui
transforme les changements d'état de la tour en alertes.

Chaque alerte passe par Hub.alerte() : notification dans l'interface, puis les relais enregistrés
dans Hub.relais. Les relais d'ici filtrent par type (cases à cocher dans Réglages), limitent le
débit (même alerte une fois par heure au plus, 20 par heure en tout) et envoient dans un fil à part,
avec un délai court : un service injoignable ne bloque jamais le démon.
Rien ne part sur le réseau en simulation ou dans les tests.
"""
import base64
import collections
import queue
import re
import secrets
import string
import threading

from urllib.parse import urlsplit

from .agenda import hote_public
from .core import ApiError

MASQUE = "••••••"
NTFY_SERVEUR = "https://ntfy.sh"
RE_DISCORD = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/\d{5,30}/[A-Za-z0-9_-]{20,120}/?$")
RE_SUJET = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
RE_SERVEUR = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?/?$")
ENTETES = {"User-Agent": "YDZ-OS/1.0"}

# Types d'événements : (id, nom, description, coché par défaut). L'interface les affiche tels quels.
TYPES = [
    ("noeud", "Nœud hors ligne", "Un Pi de la tour ne répond plus, puis revient.", True),
    ("temperature", "Température", "Un Pi chauffe : 75 °C (attention), 80 °C (critique).", True),
    ("tour", "Tour en alerte", "La tour passe en état critique.", True),
    ("app", "Application en panne", "Une application s'arrête ou redémarre en boucle.", True),
    ("disque", "Disque presque plein", "Un disque dépasse 90 %.", True),
    ("nouvel_appareil", "Appareil inconnu", "Un appareil que tu n'as pas reconnu est sur le réseau (réglable dans Réseau).", True),
    ("presence", "Allées et venues", "Un appareil que tu suis (Réseau, « Préviens-moi ») arrive ou part.", True),
    ("sauvegarde", "Sauvegarde", "La sauvegarde vers le PC ou sa vérification échoue (ou réussit, quand tu la lances).", True),
    ("cle_tailscale", "Clé Tailscale", "La clé Tailscale de la tour expire bientôt : 14 jours, 3 jours, le jour même.", True),
    ("debit", "Test de débit", "Le test de débit Internet échoue.", True),
    ("minecraft", "Joueurs Minecraft", "Quelqu'un rejoint le serveur Minecraft.", False),
    ("maj_apps", "Mises à jour des apps", "Une nouvelle version d'une application est disponible.", True),
    ("maj_ydz", "Mises à jour de YDZ OS", "Une nouvelle version de YDZ OS est prête à installer, ou vient d'être installée.", True),
    ("agents", "Missions programmées", "Le résultat d'une mission programmée des agents (si tu l'as demandé pour elle).", True),
    ("horloge", "Minuteur et réveil", "Un minuteur ou un réveil sonne (si « prévenir aussi par notification » est coché).", True),
    ("donnees", "Données 4G", "Forfait à 80 % et à 100 %, mode économie activé tout seul, mise à jour de YDZ OS en attente "
                              "depuis 3 jours pendant le mode économie.", True),
    # 1.0.60
    ("pin", "Code PIN", "Quelqu'un rate le code plusieurs fois et le verrouille (écran de la tour, réseau ou accès à "
                        "distance). Critique si cela se répète 3 fois en une heure.", True),
    ("rapport", "Rapport du mois", "Le 1er du mois à 9 h : le bilan du mois écoulé est prêt.", True),
    # 1.0.61
    ("raccourci", "Raccourcis Siri", "Des jetons de raccourci faux arrivent plusieurs fois (écran de la tour, réseau ou "
                                     "accès à distance). Critique si cela se répète 3 fois en une heure.", True),
    # 1.0.63
    ("rappel", "Rappels", "Un rappel (poubelles, plantes, rendez-vous…) arrive, s'il a « notification téléphone » coché.",
     True),
    # 1.0.64 : cochée par défaut, comme celle du mois
    ("rapport_semaine", "Rapport de la semaine", "Le lundi à 8 h : le bilan de la semaine écoulée est prêt.", True),
    # 1.0.66 : santé du Pi
    ("alimentation", "Alimentation du Pi", "Un Pi manque de courant (alimentation 5 V 5 A ou câble trop faible). Au plus une "
                                           "alerte par heure tant que cela dure.", True),
    ("stockage", "Santé des disques", "Un disque ou une carte SD s'use, fait des erreurs ou passe en lecture seule.", True),
    ("integrite", "Fichiers de YDZ OS modifiés", "Des fichiers du système ont changé depuis l'installation.", True),
    # 1.0.67 : apps maîtrisées
    ("app_suivi", "Suivi des apps", "Une app redémarre 3 fois en 10 minutes, ne tient pas avec sa limite, manque son horaire ou reste "
                                    "suspendue plus de 24 h.", True),
    # 1.0.69 : rien ne part tant que ces alertes ne sont pas allumées à part (page « Quotidien »)
    ("meteo", "Météo", "Gel, pluie ou canicule annoncés, pour les alertes que tu as allumées (Quotidien › Météo). Une par jour et par "
                       "type au plus.", True),
    ("resume_soir", "Résumé du soir", "Un seul message qui compte les alertes de la journée, si tu l'as allumé (Quotidien › Soir).", True),
    # 1.0.70 : comme la météo, rien ne part tant que ce n'est pas allumé à part (page « Serveurs de jeu »)
    ("jeux_serveur", "Serveur de jeu en panne", "Un serveur de jeu plante, redémarre en boucle ou n'a pas pu se réveiller, si tu as allumé ces "
                                                "alertes (Serveurs de jeu).", True),
    ("jeux_lenteur", "Serveur de jeu lent", "Le serveur Minecraft n'arrive plus à suivre, si tu as allumé cette alerte (Serveurs de jeu). Une par "
                                            "heure au plus.", True),
    ("jeux_monde", "Archives des mondes", "L'archive programmée d'un monde Minecraft, ou celle d'avant une mise à jour, a échoué.", True),
    # 1.0.71 : rien ne part sans une routine ou une automatisation de Justin
    ("routine", "Routines", "Ce qu'une de tes routines t'envoie, ou une automatisation mise en pause (Routines).", True),
    # 1.0.72 : éteint par défaut ; le bulletin, lui, ne part que si tu l'as allumé dans sa page
    ("echeance", "Missions à finir", "La veille et le jour même, une mission avec une date limite (Scène et fun › Missions).", False),
    ("bulletin", "Bulletin des agents", "Le soir à 19 h, ce que les agents ont vu dans la journée, si tu l'as allumé (Scène et fun › Bulletin).", True),
    # 1.0.73 : éteints par défaut
    ("sonde", "Sondes de disponibilité", "Une de tes cibles (box, NAS, site) ne répond plus, puis répond de nouveau (Labo › Sondes).", False),
    ("wifi_noeud", "Pi qui décroche", "Un Pi perd le contact 4 fois en une heure : son Wi-Fi est peut-être instable. Une par jour et par Pi au plus.", False),
]
IDS_TYPES = [t[0] for t in TYPES]
NIVEAUX = {
    # niveau -> (couleur Discord, priorité ntfy, étiquette ntfy, titre)
    "crit": (0xE5484D, 5, "rotating_light", "YDZ : critique"),
    "warn": (0xE8A33D, 4, "warning", "YDZ : attention"),
    "ok": (0x7FBF8E, 3, "white_check_mark", "YDZ : tout va bien"),
    "info": (0x5AA9E6, 3, "information_source", "YDZ"),
}
TITRES = {
    "noeud": "Nœud", "temperature": "Température", "tour": "Tour", "app": "Application", "disque": "Disque",
    "nouvel_appareil": "Appareil inconnu", "presence": "Allées et venues", "cle_tailscale": "Clé Tailscale",
    "sauvegarde": "Sauvegarde", "debit": "Débit Internet",
    "minecraft": "Minecraft", "test": "Test", "maj_apps": "Mises à jour des apps", "maj_ydz": "YDZ OS",
    "agents": "Agents", "horloge": "Minuteur et réveil", "donnees": "Données 4G",
    "mode": "Modes", "pin": "Code PIN", "rapport": "Rapport du mois", "raccourci": "Raccourcis Siri", "rappel": "Rappel",
    "rapport_semaine": "Rapport de la semaine",
    "alimentation": "Alimentation", "stockage": "Santé des disques", "integrite": "Fichiers de YDZ OS",
    "app_suivi": "Suivi des apps",
    "meteo": "Météo", "resume_soir": "Résumé du soir",
    "jeux_serveur": "Serveur de jeu", "jeux_lenteur": "Serveur de jeu lent", "jeux_monde": "Archives des mondes",
    "routine": "Routines", "echeance": "Missions à finir", "bulletin": "Bulletin des agents",
    "sonde": "Sondes", "wifi_noeud": "Pi qui décroche",
}


def discord_valide(url):
    return isinstance(url, str) and bool(RE_DISCORD.match(url.strip()))


def sujet_aleatoire():
    return "ydz-" + "".join(secrets.choice(string.ascii_lowercase) for _ in range(16))


def masquer_discord(url):
    """https://discord.com/api/webhooks/123456/abcdef… -> https://discord.com/api/webhooks/12…56/••••••"""
    if not url:
        return None
    m = re.match(r"^(https://[^/]+/api/webhooks/)(\d+)/", url)
    if not m:
        return MASQUE
    ident = m.group(2)
    return "%s%s…%s/%s" % (m.group(1), ident[:2], ident[-2:], MASQUE)


def entete_utf8(texte):
    """Valeur d'en-tête HTTP : ASCII tel quel, sinon mot encodé RFC 2047 (ntfy le décode)."""
    try:
        texte.encode("ascii")
        return texte
    except UnicodeEncodeError:
        return "=?UTF-8?B?%s?=" % base64.b64encode(texte.encode("utf-8")).decode("ascii")


class Limiteur:
    """Même clé (type, texte) au plus une fois par `fenetre` secondes ; `max_total` envois par fenêtre et par BUDGET.

    1.0.57 (A57-01) : les budgets sont séparés, pour qu'un envoi d'information ne puisse jamais priver une alerte
    critique de sa place : « crit », « warn », « info » (niveaux info et ok, notification de test, missions des agents
    quel que soit leur niveau) et « horloge » (minuteurs et réveils : 6 par heure, à part de tout le reste)."""

    BUDGETS = {"crit": 20, "warn": 20, "info": 20, "horloge": 6, "voisins": 10, "donnees": 6, "rapport": 2,
               "pin_ecran": 10, "pin_reseau": 10, "pin_relais": 10,
               "raccourci_ecran": 6, "raccourci_reseau": 6, "raccourci_relais": 6, "rappel": 10,
               "alimentation": 4, "stockage": 6, "integrite": 4, "app_suivi": 6, "meteo": 3, "resume_soir": 2,
               "jeux_serveur": 4, "jeux_lenteur": 1, "jeux_monde": 3, "routine": 6, "routine_alerte": 4, "routine_heure": 6,
               "echeance": 2, "bulletin": 1, "sonde": 6, "wifi_noeud": 3}

    def __init__(self, fenetre=3600, max_total=20):
        self.fenetre, self.max_total = fenetre, max_total
        self.derniers = {}
        self.envois = {}                        # budget -> deque des instants d'envoi
        self.lock = threading.Lock()

    @staticmethod
    def budget(a):
        """Le budget d'une alerte (dict de Hub.alerte)."""
        type_, niveau = a.get("type"), a.get("niveau")
        if type_ == "horloge":
            return "horloge"
        if type_ == "rappel":                   # 1.0.63 : rappels du quotidien, 10 par heure, à part de tout le reste
            return "rappel"
        # 1.0.58 (A58-07) : appareils inconnus et allées et venues : budget à part (10 par heure). Une inondation
        # d'adresses MAC ne doit jamais priver « Sauvegarde ratée » ou une alerte critique de leur place.
        if type_ in ("nouvel_appareil", "presence"):
            return "voisins"
        # 1.0.59 : forfait 4G, économie de données : budget à part (6 par heure), jamais pris sur « crit » ni « warn »
        if type_ == "donnees":
            return "donnees"
        # 1.0.60 : rapport du mois : budget à part. Code PIN (B60-07) : un budget PAR CANAL (10 par heure : au pire
        # 4 verrous du canal entier, 4 verrous de client et un passage en critique par heure), jamais pris sur « crit »
        # ni « warn » : attaquer deux canaux ne peut jamais faire perdre l'alerte (verrou, critique) du troisième.
        if type_ in ("rapport", "rapport_semaine"):        # 1.0.64 : la semaine partage le budget du mois (2 par heure)
            return "rapport"
        if type_ in ("pin", "raccourci"):
            # 1.0.61 : jetons de raccourci faux : même découpage par canal que le code PIN, budgets à part des siens
            canal = a.get("canal")
            return type_ + "_" + (canal if canal in ("ecran", "reseau", "relais") else "reseau")
        if type_ in ("alimentation", "stockage", "integrite", "app_suivi", "meteo", "resume_soir"):      # 1.0.66 : chacune son budget, jamais pris aux autres
            return type_
        if type_ == "routine" and a.get("reserve"):      # 1.0.71 (B71-11) : une routine à l'heure : personne d'autre ne peut prendre sa place
            return "routine_heure"
        if type_ == "routine" and niveau == "warn":      # 1.0.71 : « en pause », « tout est suspendu » : une routine bavarde ne les fait pas taire
            return "routine_alerte"
        if type_ in ("jeux_serveur", "jeux_lenteur", "jeux_monde", "routine", "echeance", "bulletin", "sonde", "wifi_noeud"):      # 1.0.70 : idem
            return type_
        if type_ in ("agents", "test") or niveau not in ("crit", "warn"):
            return "info"
        return niveau

    def autoriser(self, cle, t, budget="warn"):
        with self.lock:
            envois = self.envois.setdefault(budget, collections.deque())
            plafond = self.BUDGETS.get(budget, self.max_total)
            while envois and t - envois[0] >= self.fenetre:
                envois.popleft()
            d = self.derniers.get(cle)
            if d is not None and t - d < self.fenetre:
                return False
            if len(envois) >= plafond:
                return False
            self.derniers[cle] = t
            envois.append(t)
            if len(self.derniers) > 500:            # ménage : on oublie les vieilles clés
                for k in [k for k, v in self.derniers.items() if t - v >= self.fenetre]:
                    del self.derniers[k]
            return True


class Notifications:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.reel = type(self.sys).__name__ == "System"
        self.limiteur = Limiteur()
        self.file = queue.Queue(maxsize=50)
        self.fil = None
        self.recentes = collections.deque(maxlen=15)   # dernières alertes (en mémoire), pour l'interface
        self.erreur = {}                                # canal -> dernière erreur d'envoi

    def oublier(self, avant=None):
        """1.0.71 (B71-01) : les alertes récentes marquées."""
        for x in [x for x in list(self.recentes) if x.get("m") and (avant is None or (x["t"] or 0) < avant)]:
            self.recentes.remove(x)

    # --- réglages --------------------------------------------------------------------------------
    def reglages(self):
        r = dict(self.state.get("notifications") or {})
        if not r.get("ntfy_sujet"):
            r["ntfy_sujet"] = sujet_aleatoire()
            self.state.set("notifications", r)
        r.setdefault("ntfy_serveur", NTFY_SERVEUR)
        r.setdefault("ntfy_actif", False)
        r.setdefault("discord", "")
        r.setdefault("discord_actif", bool(r.get("discord")))
        types = dict((t[0], t[3]) for t in TYPES)
        types.update({k: bool(v) for k, v in (r.get("types") or {}).items() if k in types})
        r["types"] = types
        return r

    def status(self, ecran=False):
        """Ce que les routes GET renvoient : jamais l'adresse complète du webhook. `ecran` (A74-08) : l'écran de la tour sans code ne lit pas le
        sujet ntfy, qui vaut mot de passe ; il sait seulement qu'il est caché."""
        r = self.reglages()
        return {
            "discord": {"defini": bool(r["discord"]), "actif": bool(r["discord"]) and r["discord_actif"],
                        "apercu": masquer_discord(r["discord"]), "erreur": self.erreur.get("discord")},
            "ntfy": {"actif": r["ntfy_actif"], "sujet": "" if ecran else r["ntfy_sujet"], "sujet_cache": bool(ecran), "serveur": r["ntfy_serveur"],
                     "erreur": self.erreur.get("ntfy")},
            "types": [{"id": i, "nom": n, "description": d, "actif": r["types"][i]} for i, n, d, _ in TYPES],
            "recentes": [{k: v for k, v in x.items() if k != "m"} for x in list(self.recentes)[::-1]],
        }

    def regler(self, b):
        r = self.reglages()
        if "discord" in b:
            v = b["discord"]
            if v in (None, ""):
                r["discord"], r["discord_actif"] = "", False
            elif v != MASQUE:
                if not discord_valide(v):
                    raise ApiError(400, "Adresse de webhook Discord invalide. Elle commence par "
                                        "https://discord.com/api/webhooks/…", "discord")
                r["discord"], r["discord_actif"] = v.strip(), True
                self.erreur.pop("discord", None)
        for k in ("discord_actif", "ntfy_actif"):
            if k in b:
                if not isinstance(b[k], bool):
                    raise ApiError(400, "Champ « %s » invalide." % k, k)
                r[k] = b[k]
        if r["discord_actif"] and not r["discord"]:
            raise ApiError(400, "Colle d'abord l'adresse du webhook Discord.", "discord")
        if "ntfy_sujet" in b:
            v = b["ntfy_sujet"]
            if v in (None, ""):
                v = sujet_aleatoire()
            if not isinstance(v, str) or not RE_SUJET.match(v.strip()):
                raise ApiError(400, "Sujet ntfy invalide : lettres, chiffres, tirets, 64 caractères au plus.",
                               "ntfy_sujet")
            r["ntfy_sujet"] = v.strip()
        if "ntfy_serveur" in b:
            v = b["ntfy_serveur"] or NTFY_SERVEUR
            if not isinstance(v, str) or not RE_SERVEUR.match(v.strip()):
                raise ApiError(400, "Adresse du serveur ntfy invalide (exemple : https://ntfy.sh).", "ntfy_serveur")
            # 1.0.49 (G1-13) : même contrôle « hôte public » que l'agenda et l'API des agents (pas de requête du démon
            # vers le réseau local, le loopback ou une adresse de métadonnées). Exception : un Pi du labo, pour l'app
            # ntfy installée sur la tour (http://pulse.local:8125).
            hote = (urlsplit(v.strip()).hostname or "").lower().rstrip(".")
            if self.reel and not hote_public(hote) and hote not in self._hotes_labo():
                raise ApiError(400, "Serveur ntfy refusé : il doit être sur Internet (ou être un Pi du labo).",
                               "ntfy_serveur")
            r["ntfy_serveur"] = v.strip().rstrip("/")
        if "types" in b:
            if not isinstance(b["types"], dict) or any(k not in IDS_TYPES or not isinstance(v, bool)
                                                      for k, v in b["types"].items()):
                raise ApiError(400, "Types d'alertes invalides.", "types")
            r["types"].update(b["types"])
        self.state.set("notifications", r)
        return self.status()

    def hote_permis(self, url):
        """1.0.50 (A49-06) : revérifié à CHAQUE envoi, pas seulement à l'enregistrement : un nom dont le DNS change
        de réponse ne doit pas faire écrire le démon vers le réseau local."""
        hote = (urlsplit(url).hostname or "").lower().rstrip(".")
        return bool(hote) and (hote_public(hote) or hote in self._hotes_labo())

    def _hotes_labo(self):
        """Noms (avec et sans .local) et adresses des Pi du labo, hub compris. Jamais une adresse de bouclage, de lien
        local (métadonnées) ou « non spécifiée », même si un pair l'annonce."""
        import ipaddress
        out = set()
        try:
            moi = self.hub.node.name
            for n in self.hub.nodes(self.hub.node.status()):
                # 1.0.50 (A50-02) : seulement le hub et les pairs qui ont prouvé qu'ils ont la clé du labo ; un pair
                # seulement « suivi » pourrait annoncer n'importe quelle adresse du réseau local.
                if n.get("nom") != moi and not n.get("verifie"):
                    continue
                if n.get("nom"):
                    out |= {n["nom"], n["nom"] + ".local"}
                try:
                    ip = ipaddress.ip_address(str(n.get("ip") or ""))
                except ValueError:
                    continue
                if not (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast):
                    out.add(str(ip))
        except Exception:
            pass
        return out

    # --- relais (appelé par Hub.alerte pour chaque alerte) ------------------------------------------
    def relayer(self, a):
        self.recentes.append(dict({"t": a.get("heure"), "type": a.get("type"), "niveau": a.get("niveau"),
                                   "texte": a.get("texte")}, **({"m": 1} if a.get("m") else {})))
        r = self.reglages()
        canaux = self._canaux(r)
        if not canaux or not r["types"].get(a.get("type"), a.get("type") == "test"):
            return "non_voulu"            # A59-01 : aucun canal, ou type décoché : rien à retenter (Hub.alerte le sait)
        # 1.0.59 : mode Cinéma (Ne pas déranger) : les alertes non critiques attendent la fin (3 h au plus)
        modes = getattr(self.hub, "modes", None)
        try:
            if modes is not None and modes.retenir(a):
                return False
        except Exception:
            pass
        return self.pousser(a, canaux)

    def pousser(self, a, canaux=None):
        """Limiteur puis file d'envoi (sans repasser par la liste « récentes » ni par la mise en attente)."""
        if canaux is None:
            canaux = self._canaux(self.reglages())
            if not canaux:
                return False
        # 1.0.57 : « cle_limite » (sonnerie : son id et son début) distingue deux envois au même libellé fixe
        cle = a.get("cle_limite") or (a.get("type"), a.get("texte"))
        if not self.limiteur.autoriser(cle, self.sys.monotonic(), Limiteur.budget(a)):
            return False
        if not self.reel:                     # simulation, tests : rien ne sort
            return True
        self._demarrer()
        try:
            self.file.put_nowait((a, canaux))
        except queue.Full:
            return False
        return True

    def _canaux(self, r):
        c = []
        if r["discord"] and r["discord_actif"]:
            c.append("discord")
        if r["ntfy_actif"] and r["ntfy_sujet"]:
            c.append("ntfy")
        return c

    def _demarrer(self):
        if self.fil is None or not self.fil.is_alive():
            self.fil = threading.Thread(target=self._boucle, name="ydz-notifs", daemon=True)
            self.fil.start()

    def _boucle(self):
        while True:
            a, canaux = self.file.get()
            for c in canaux:
                try:
                    self.envoyer(c, a)
                except Exception:
                    pass

    # --- envoi -------------------------------------------------------------------------------------
    def envoyer(self, canal, a, r=None):
        """Envoie une alerte sur un canal. Retourne None si c'est parti, sinon le message d'erreur."""
        r = r or self.reglages()
        niv = NIVEAUX.get(a.get("niveau"), NIVEAUX["info"])
        titre = "%s · %s" % (niv[3], TITRES.get(a.get("type"), "Alerte")) if a.get("type") != "test" else "YDZ : test"
        if canal == "discord":
            # 1.0.56 (A56-05) : « texte_envoi » (détail réservé à l'envoi) prime sur le libellé gardé partout ailleurs
            corps = {"username": "YDZ", "embeds": [{"title": titre, "description": (a.get("texte_envoi") or a.get("texte", ""))[:2000],
                                                    "color": niv[0]}]}
            code, _ = self.sys.http("POST", r["discord"], corps, dict(ENTETES), timeout=8, suivre=False)
            err = None if 200 <= code < 300 else self._message(code, "Discord")
        elif canal == "ntfy":
            h = dict(ENTETES, Title=entete_utf8(titre), Priority=str(niv[1]), Tags=niv[2])
            h["Content-Type"] = "text/plain; charset=utf-8"
            url = "%s/%s" % (r["ntfy_serveur"].rstrip("/"), r["ntfy_sujet"])
            if self.reel and not self.hote_permis(url):
                self.erreur[canal] = "Serveur ntfy refusé : son adresse ne mène plus sur Internet ni vers un Pi du labo."
                return self.erreur[canal]
            code, _ = self.sys.http("POST", url, (a.get("texte_envoi") or a.get("texte", "")).encode("utf-8"), h, timeout=8,
                                    suivre=False)          # 1.0.49 : une redirection ne contourne pas le contrôle d'hôte
            err = None if 200 <= code < 300 else self._message(code, "ntfy")
        else:
            return "Canal inconnu."
        if err:
            self.erreur[canal] = err
        else:
            self.erreur.pop(canal, None)
        return err

    @staticmethod
    def _message(code, qui):
        if code == 0:
            return "%s ne répond pas (Internet coupé ?)." % qui
        if code in (401, 403, 404):
            return "%s refuse l'envoi (code %d) : vérifie l'adresse." % (qui, code)
        if code == 429:
            return "%s demande de ralentir (trop d'envois)." % qui
        return "%s a répondu par une erreur (code %d)." % (qui, code)

    def tester(self, canal=None):
        """Envoi immédiat (dans la requête) d'un message de test, sans limite de débit."""
        r = self.reglages()
        canaux = [canal] if canal else self._canaux(r)
        if canal == "discord" and not r["discord"]:
            raise ApiError(400, "Colle d'abord l'adresse du webhook Discord.", "discord")
        if canal not in (None, "discord", "ntfy"):
            raise ApiError(400, "Canal inconnu (discord ou ntfy).", "canal")
        if not canaux:
            raise ApiError(400, "Active d'abord Discord ou ntfy.", "canal")
        a = {"type": "test", "niveau": "ok", "texte": "Ceci est un test : les alertes de ta tour YDZ arriveront ici.",
             "heure": int(self.sys.now())}
        res = {}
        for c in canaux:
            res[c] = self.envoyer(c, a, r) if self.reel else None
        return {"ok": all(v is None for v in res.values()),
                "resultats": {c: {"ok": v is None, "erreur": v} for c, v in res.items()}}


# =====================================================================================================
# Veilleur : compare l'état d'un tour de boucle au précédent et lève des alertes sur les changements.
# =====================================================================================================
TEMP_WARN, TEMP_CRIT, TEMP_MARGE = 75, 80, 3
DISQUE_WARN, DISQUE_CRIT, DISQUE_MARGE = 85, 95, 3   # 1.0.21 : alerte progressive (avertissement / alerte forte)


class Veilleur:
    def __init__(self, alerte, now=None, nom=None):
        self.alerte = alerte
        self.now = now or (lambda: 0)
        self.nom = nom or (lambda x: x.upper())     # 1.0.13 : « Pi One » plutôt que « FORGE »
        self.vu = False
        self.en_ligne = {}       # nœud -> bool
        self.chaleur = {}        # nœud -> 0 (ok), 1 (warn), 2 (crit)
        self.tour_crit = False
        self.conteneurs = {}     # (nœud, conteneur) -> état docker
        self.disques = {}        # (nœud, point) -> plein ?
        self.detourner = None    # 1.0.70 : (nœud, app, état) -> vrai si l'alerte dédiée des serveurs de jeu s'en charge

    def observer(self, noeuds):
        premier = not self.vu
        self.vu = True
        crit = []
        for n in noeuds:
            if not n.get("connu", True):
                continue
            nom = n["nom"]
            NOM = self.nom(nom)
            ligne = bool(n.get("en_ligne"))
            avant = self.en_ligne.get(nom)
            self.en_ligne[nom] = ligne
            if avant is not None and avant != ligne and not premier:
                if ligne:
                    self.alerte("noeud", "ok", "%s est de nouveau en ligne" % NOM, noeud=nom)
                else:
                    self.alerte("noeud", "warn", "%s ne répond plus" % NOM, noeud=nom)
            if not ligne:
                continue
            # température (avec une marge à la descente : pas d'alerte en rafale autour du seuil)
            t = n.get("temp")
            if t is not None:
                ancien = self.chaleur.get(nom, 0)
                niv = 2 if t >= TEMP_CRIT else 1 if t >= TEMP_WARN else 0
                if niv < ancien:
                    seuil = TEMP_CRIT if ancien == 2 else TEMP_WARN
                    if t > seuil - TEMP_MARGE:
                        niv = ancien
                self.chaleur[nom] = niv
                if niv > ancien and not premier:
                    self.alerte("temperature", "crit" if niv == 2 else "warn",
                                "%s chauffe : %d °C" % (NOM, round(t)), noeud=nom, temp=t)
            if n.get("etat") == "crit":
                crit += ["%s : %s" % (NOM, x) for x in (n.get("alertes") or [])] or ["%s en alerte" % NOM]
            # applications : un conteneur qui tournait et qui s'arrête tout seul
            taches = n.get("taches") or []
            for c in (n.get("docker") or {}).get("conteneurs", []):
                cle = (nom, c.get("nom"))
                ancien, etat = self.conteneurs.get(cle), c.get("etat")
                self.conteneurs[cle] = etat
                if premier or ancien != "running" or etat not in ("exited", "restarting", "dead"):
                    continue
                app = c.get("app")
                # 1.0.67 : arrêt voulu par l'horaire de l'app, ou app suspendue : pas une panne
                m = next((a.get("maitrise") for a in n.get("apps") or [] if a.get("id") == app), None)
                if isinstance(m, dict) and etat == "exited" and (m.get("suspendue") or (m.get("horaire") or {}).get("fermee")):
                    continue
                voulu = any(x.get("type") == "app" and x.get("cible") == app and
                            (x.get("etat") == "en_cours" or (x.get("fin") or 0) > self.now() - 180) for x in taches)
                if app and not voulu and not (self.detourner and self.detourner(nom, app, etat)):
                    self.alerte("app", "warn", "%s : %s %s" % (NOM, app, "redémarre en boucle" if etat == "restarting"
                                                               else "s'est arrêtée"), noeud=nom, app=app)
            # disques : alerte progressive avec marge à la descente (pas de rafale autour du seuil)
            for d in n.get("disques") or []:
                cle = (nom, d.get("point"))
                p = d.get("pct") or 0
                ancien = self.disques.get(cle, 0)
                niv = 2 if p >= DISQUE_CRIT else 1 if p >= DISQUE_WARN else 0
                if niv < ancien:
                    seuil = DISQUE_CRIT if ancien == 2 else DISQUE_WARN
                    if p > seuil - DISQUE_MARGE:
                        niv = ancien
                self.disques[cle] = niv
                if niv > ancien and not premier:
                    self.alerte("disque", "crit" if niv == 2 else "warn",
                                "%s : disque « %s » %s à %d %%" % (NOM, d.get("nom") or d.get("point"),
                                "presque plein" if niv == 2 else "se remplit", p), noeud=nom)
        est_crit = bool(crit)
        if est_crit and not self.tour_crit and not premier:
            self.alerte("tour", "crit", "Tour en alerte : %s" % crit[0])
        self.tour_crit = est_crit

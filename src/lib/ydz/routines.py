"""Routines (1.0.71) : un nom et une suite d'actions prises dans une LISTE FERMÉE. Vit sur le hub.

RIEN AU DÉPART. Sans routine, ce module n'écrit, ne lance et ne notifie rien.

ACTIONS (VERIFIER). Chacune appelle la fonction qui existe déjà, avec ses contrôles et ses limites : mode (sauf Vacances, qui demande une
date), minuteur favori, musique, page ou veille de l'écran, veilleuse, message (jamais de réveil de l'écran), réveil d'un PC enregistré,
démarrer ou arrêter une app installée sur la tour, notification à soi-même, attendre. Ce qui éteint la tour ou un PC, touche à la
sécurité, installe, désinstalle ou supprime n'est PAS dans la liste, et aucun texte n'est jamais interprété.

QUI PEUT QUOI. Créer, modifier, supprimer : preuve forte stricte (session ouverte par le code PIN, ou root), quelle que soit l'action.
Lancer : une session avec code lance tout ; l'écran sans code et un jeton Siri ne lancent que les routines marquées pour eux, et la
marque se pose sous preuve forte. Changer une routine se fait aussi sous preuve forte : une marque ne couvre jamais une action ajoutée
par quelqu'un d'autre. Un jeton, un horaire ou une automatisation ne sort jamais la tour du mode Vacances.

D'OÙ ÇA VIENT. Chaque exécution porte son ORIGINE : vide pour une session avec code ou un horaire ; sinon l'écran, un jeton et ses
permissions, un tiers (alerte, joueur, présence, PC, température). Un mode posé la garde (modes.py, « par »), et une automatisation que ce
mode déclenche en hérite : elle ne fait que ce que cette origine aurait pu faire elle-même ; le reste est sauté, et le journal le dit
(permise()).

EXÉCUTION. Une seule à la fois par routine, 4 en tout. Pas de fil : la boucle du hub avance chaque exécution. Une étape qui échoue arrête la
routine (ce qui est déjà fait reste fait) ; « arrêter » empêche l'étape suivante. Une exécution ne survit pas à un redémarrage du démon : le
journal dit alors « interrompue » (celles qui durent sont notées dans l'état, une écriture au départ, une à la fin).

ÉTAT. Clé « routines » (réglages), clé « routines_etat » (dernière échéance traitée, échecs, pauses), écrites quand elles changent. Journal
des 100 dernières exécutions dans un fichier à part : il peut dire quand la maison est vide, il n'est lu qu'avec une session.
"""
import json
import secrets
import threading
import time

from .core import ApiError, avec_marque
from .ecran_vivant import INTENSITES, MINUTES_MESSAGE, PAGES_TELE, SIRI_MINUTES, TEINTES, TEXTE_MAX, VEILLEUSE_MIN, Debit, champs, nettoyer_texte
from .horloge import JOURS, RE_HEURE, RE_ID, cible_locale, entier, midi
from .journee import empreinte
from .modes import NOMS as NOMS_MODES
from .musique import NB_MORCEAUX

CLE, CLE_ETAT = "routines", "routines_etat"
FICHIER_JOURNAL = "/var/lib/ydz/routines-journal.json"
ROUTINES_MAX, ACTIONS_MAX, NOM_MAX = 20, 12, 30
ATTENTE_MIN = (1, 60)                      # une action « attendre », en minutes
DUREE_MAX_MIN = 120                        # toutes les attentes d'une routine
EN_MEME_TEMPS = 4
JEU = "minecraft"
APP_S = 600                                # une app a 10 minutes pour démarrer ou s'arrêter
JOURNAL_MAX = 100
ECRITURE_JOURNAL_S = 10
JETON_S = 10                               # un lancement par jeton et par 10 s
HORLOGE_SURE = "/run/systemd/timesync/synchronized"
RETARD_S = 300                             # une heure dite se rattrape 5 minutes, jamais plus
SAUT_S = 90                                # écart entre l'heure et le temps écoulé qui compte pour un saut
CALME_S = 600                              # sans synchronisation, l'horloge est crue après 10 minutes de marche

ICONES = ("moon", "door-open", "clapperboard", "sun", "music", "lightbulb", "laptop", "gamepad-2", "house", "bell", "timer", "sparkles")
MODES = {"normal": (), "nuit": ("1h", "3h", "7h"), "absent": ("1h", "3h", "7h"), "cinema": ("1h", "3h", "7h"), "travail": ("1h", "2h", "4h")}
DUREES = {"1h": "1 heure", "2h": "2 heures", "3h": "3 heures", "4h": "4 heures", "7h": "jusqu'à 7 h"}
MUSIQUE = ("lecture", "pause", "suivant", "morceau", "volume", "playlist")      # 1.0.74 : playlist
ECRAN = ("page", "auto", "allumer", "veille")
PAGES = tuple(p for p in PAGES_TELE if p != "veilleuse")
LANCEURS = {"session": "à la main", "ecran": "depuis l'écran", "jeton": "par un raccourci", "horaire": "à l'heure dite", "auto": "par une automatisation"}
MODELES = (
    {"nom": "Bonne nuit", "icone": "moon", "actions": [{"type": "musique", "commande": "pause"}, {"type": "veilleuse", "teinte": "bougie",
     "intensite": "faible", "minutes": 30}, {"type": "attendre", "minutes": 30}, {"type": "mode", "mode": "nuit", "duree": "7h"}]},
    {"nom": "Je pars", "icone": "door-open", "actions": [{"type": "musique", "commande": "pause"}, {"type": "mode", "mode": "absent", "duree": None}]},
    {"nom": "Soirée film", "icone": "clapperboard", "actions": [{"type": "message", "texte": "Bon film !", "minutes": 1}, {"type": "attendre", "minutes": 1},
     {"type": "mode", "mode": "cinema", "duree": "3h"}]},
    {"nom": "Réveil en douceur", "icone": "sun", "actions": [{"type": "veilleuse", "teinte": "miel", "intensite": "faible", "minutes": 15},
     {"type": "attendre", "minutes": 10}, {"type": "mode", "mode": "normal", "duree": None}, {"type": "musique", "commande": "volume", "valeur": 20},
     {"type": "musique", "commande": "lecture"}, {"type": "ecran", "commande": "page", "page": "accueil"}]},
)


# ===================================================================================================== l'heure
class Garde:
    """Les échéances, sans rafale : une heure dite se rattrape 5 minutes au plus ; après un saut d'horloge, ce qui était prévu avant
    l'instant du saut est perdu ; tant que l'horloge n'est ni synchronisée ni éprouvée, rien ne part."""

    def __init__(self, sys):
        self.sys = sys
        self.depart = sys.monotonic()
        self.depuis = 0
        self._ref = None

    def tick(self):
        now, mono = self.sys.now(), self.sys.monotonic()
        if self._ref is not None and abs((now - self._ref[0]) - (mono - self._ref[1])) > SAUT_S:
            self.depuis = now
        self._ref = (now, mono)

    def sure(self):
        return self.sys.exists(HORLOGE_SURE) or self.sys.monotonic() - self.depart >= CALME_S

    def due(self, cible, fait):
        """L'échéance `cible` (epoch) doit-elle partir maintenant ? `fait` : la dernière échéance traitée."""
        now = self.sys.now()
        if fait > now + 26 * 3600:                           # noté par une horloge très en avance, corrigée depuis
            fait = 0
        return cible is not None and self.sure() and cible <= now < cible + RETARD_S and cible > max(self.depuis, fait)


def echeance(heure, jours, now, avenir=False):
    """La dernière échéance « HH:MM, ces jours-là » passée depuis hier (ou, avec `avenir`, la prochaine), en epoch ; None sinon."""
    for k in (range(0, 9) if avenir else (0, -1)):
        c = int(cible_locale(midi(now, k), heure))
        if (c > now if avenir else c <= now) and JOURS[time.localtime(c).tm_wday] in jours:
            return c
    return None


def lire_jours(v):
    if not isinstance(v, list) or not v or len(v) > 7 or any(not isinstance(x, str) or x not in JOURS for x in v) or len(set(v)) != len(v):
        raise ApiError(400, "Choisis au moins un jour de la semaine.", "jours")
    return [j for j in JOURS if j in v]


def lire_heure(v):
    if not isinstance(v, str) or not RE_HEURE.fullmatch(v):
        raise ApiError(400, "Une heure de la forme 07:30.", "heure")
    return v


# ===================================================================================================== les actions
def _choix(a, cle, permis, quoi):
    v = a.get(cle)
    if type(v) not in (str, int) or not any(type(v) is type(x) and v == x for x in permis):
        raise ApiError(400, "%s : choix non proposé." % quoi, cle)
    return v


def _borne(a, cle, bornes, quoi):
    if not entier(a.get(cle), *bornes):
        raise ApiError(400, "%s : de %d à %d." % (quoi, bornes[0], bornes[1]), cle)
    return a[cle]


def _v_mode(hub, a):
    m, d = _choix(a, "mode", MODES, "Mode"), a.get("duree")
    if d is not None and (not isinstance(d, str) or d not in MODES[m]) or d is None and m == "travail":
        raise ApiError(400, "Durée du mode %s : choix non proposé." % NOMS_MODES[m], "duree")
    return {"mode": m, "duree": d}


def _v_minuteur(hub, a):
    i = a.get("favori")
    if not isinstance(i, str) or not any(f["id"] == i for f in hub.tableau.status()["favoris"]):
        raise ApiError(400, "Ce minuteur favori n'existe plus.", "favori")
    return {"favori": i}


def _v_musique(hub, a):
    c = _choix(a, "commande", MUSIQUE, "Musique")
    if c == "volume":
        return {"commande": c, "valeur": _borne(a, "valeur", (0, 100), "Volume")}
    if c == "morceau":
        return {"commande": c, "valeur": _borne(a, "valeur", (0, NB_MORCEAUX - 1), "Morceau")}
    if c == "playlist":
        i = a.get("valeur")
        if not isinstance(i, str) or hub.playlists.trouver(i) is None:
            raise ApiError(400, "Cette playlist n'existe plus.", "valeur")
        return {"commande": c, "valeur": i}
    return {"commande": c}


def _v_ecran(hub, a):
    c = _choix(a, "commande", ECRAN, "Écran")
    return {"commande": c, "page": _choix(a, "page", PAGES, "Page")} if c == "page" else {"commande": c}


def _v_veilleuse(hub, a):
    if a.get("eteindre") is True:
        return {"eteindre": True}
    return {"teinte": _choix(a, "teinte", TEINTES, "Teinte"), "intensite": _choix(a, "intensite", INTENSITES, "Intensité"),
            "minutes": _borne(a, "minutes", VEILLEUSE_MIN, "Minutes de veilleuse")}


def _v_message(hub, a):
    return {"texte": nettoyer_texte(a.get("texte"), TEXTE_MAX), "minutes": _borne(a, "minutes", MINUTES_MESSAGE, "Minutes d'affichage")}


def _v_pc(hub, a):
    i = a.get("cible")
    if not isinstance(i, str) or not any(t["id"] == i for t in hub.wol.targets()):
        raise ApiError(400, "Ce PC n'est plus dans la liste (Réseau).", "cible")
    return {"cible": i}


def _v_app(hub, a):
    i, s = a.get("app"), _choix(a, "sens", ("demarrer", "arreter"), "App")
    if not isinstance(i, str) or i not in hub.node.apps._installed() or i not in hub.node.apps.catalog:
        raise ApiError(400, "Cette app n'est pas installée sur la tour.", "app")
    return {"app": i, "sens": s}


def _v_notification(hub, a):
    return {"texte": nettoyer_texte(a.get("texte"), TEXTE_MAX)}


def _v_attendre(hub, a):
    return {"minutes": _borne(a, "minutes", ATTENTE_MIN, "Minutes d'attente")}


# --------------------------------------------------------------------------------------- qui a le droit de provoquer quoi
# Réveiller un PC, démarrer ou arrêter une app : ce qu'une demande du réseau n'obtient jamais sans le code. Provoquées par un tiers,
# elles demandent que l'automatisation soit marquée pour ça, sous preuve forte.
FORTES = ("pc", "app")
TIERS = {"tiers", "depart", "arrivee"}
PRESENCE = {"depart", "arrivee"}
SANS_EFFET = ("notification", "attendre")
DE_JUSTIN = {"horaire"}                    # une heure que Justin a fixée : une origine, mais pas une limite
# action -> permission qu'un jeton Siri doit avoir pour en faire autant lui-même (raccourcis.py) ; absente : jamais
JETON_PEUT = {"mode": "mode", "minuteur": "minuteur", "musique": "musique", "veilleuse": "ecran", "message": "message", "pc": "reveiller_pc"}


def permise(a, origine, marquee=False):
    """Une automatisation provoquée par `origine` peut-elle faire l'action `a` ? `marquee` : Justin l'a permis à des tiers, sous code."""
    t = a["type"]
    if t in SANS_EFFET:
        return True                                          # prévenir Justin ne donne aucun pouvoir (6 par heure au plus)
    if "securite" in origine or t in FORTES and not marquee and TIERS & set(origine):
        return False
    for o in origine:
        if o.startswith("jeton:"):
            perms = o.split(":")[2].split(",")
            if JETON_PEUT.get(t) not in perms or t == "pc" and a.get("cible") != "pc" or t == "musique" and a.get("commande") not in ("lecture", "pause", "suivant"):
                return False
    return True                                              # l'écran sans code a déjà toutes ces actions (routes « action »)


def etrangere(origine):
    """Qui est derrière, quand ce n'est ni Justin avec son code ni une heure qu'il a fixée : le nom du budget que ses effets consomment (B71-08)."""
    for o in origine:
        if o.startswith("jeton:"):
            return o.split(":")[1]                           # le même compte que ses demandes directes
    l = set(origine) - DE_JUSTIN
    return None if not l else "presence" if PRESENCE & l else "tiers" if (TIERS | {"securite"}) & l else "ecran"


def empreinte_action(a):
    """Une action forte, telle qu'une marque « Permettre quand même » la couvre (B71-09)."""
    return ":".join(str(a.get(k) or "") for k in ("type", "cible", "app", "sens"))


class Saute(Exception):
    """Une étape qui n'a plus de sens : elle est sautée, la routine continue."""


# type -> (vérificateur, champs permis, nom)
VERIFIER = {
    "mode": (_v_mode, {"mode", "duree"}, "Changer de mode"),
    "minuteur": (_v_minuteur, {"favori"}, "Lancer un minuteur"),
    "musique": (_v_musique, {"commande", "valeur"}, "Musique"),
    "ecran": (_v_ecran, {"commande", "page"}, "Écran de la tour"),
    "veilleuse": (_v_veilleuse, {"teinte", "intensite", "minutes", "eteindre"}, "Veilleuse"),
    "message": (_v_message, {"texte", "minutes"}, "Message à l'écran"),
    "pc": (_v_pc, {"cible"}, "Réveiller un PC"),
    "app": (_v_app, {"app", "sens"}, "Démarrer ou arrêter une app"),
    "notification": (_v_notification, {"texte"}, "M'envoyer une notification"),
    "attendre": (_v_attendre, {"minutes"}, "Attendre"),
}


def verifier_action(hub, a):
    """Une action venue d'un client ou de l'état gardé, reconstruite champ par champ ; ApiError(400) si elle n'est pas dans la liste."""
    if not isinstance(a, dict) or not isinstance(a.get("type"), str) or a["type"] not in VERIFIER:
        raise ApiError(400, "Action hors de la liste.", "action_inconnue")
    fn, permis, _ = VERIFIER[a["type"]]
    if set(a) - permis - {"type"}:
        raise ApiError(400, "Champ non permis dans une action.", "champ")
    return dict(fn(hub, a), type=a["type"])


def lire_nom(v):
    return nettoyer_texte(v, NOM_MAX, "nom")


def cle_nom(v):
    from .raccourcis import normaliser
    return " ".join(normaliser(v))


# ===================================================================================================== le module
class Routines:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()                        # liste des exécutions et journal ; jamais tenu pendant une action
        self.debit = Debit(self.sys.monotonic)
        self.garde = Garde(self.sys)
        self.courantes = []
        self.contexte = threading.local()                    # chaîne d'automatisations de l'action en cours (automatismes.py)
        self.journal = self._charger_journal()
        self._sale, self._ecrit = False, None
        self._restes = self.etat()["encours"]                # en cours quand le démon s'est arrêté : dit au premier tour de boucle
        self._jetons = {}
        self._num = 0
        self._minuteurs = set()                              # minuteurs lancés par un tiers, un jeton ou l'écran
        self.sur_action = None                               # automatismes : fonction(type d'action, chaîne) après une action
        self._jeu_seul = False                               # l'arrêt de Minecraft en cours vient d'une routine que personne n'a lancée
        apps = hub.node.apps
        apps.avant_commande = self._avant_commande(apps.avant_commande)

    def _avant_commande(self, suite):
        """Devant le crochet de jeux.py, qui garde le dernier mot : retient si le dernier arrêt de Minecraft vient d'une routine automatique
        (elle pourra le redémarrer) ; toute autre commande efface cette marque : un arrêt à la main n'est jamais défait."""
        def crochet(app_id, verbe):
            if app_id == JEU and verbe in ("up", "start", "restart", "stop", "down"):
                try:
                    v, self._jeu_seul = self._jeu_seul and verbe == "stop", False
                    with self.lock:
                        e = self.etat()
                        if e["jeu"] != v:
                            self.state.set(CLE_ETAT, dict(e, jeu=v))
                except Exception as ex:                      # noqa: BLE001 : jamais un obstacle à la commande
                    print("ydzd : routines, serveur de jeu : %r" % ex, flush=True)
            if suite:
                suite(app_id, verbe)
        return crochet

    # ------------------------------------------------------------------------------------- état gardé
    def _brut(self):
        d = self.state.get(CLE)
        return d if isinstance(d, dict) else {}

    def suspendu(self):
        return self._brut().get("suspendu") is True

    def liste(self):
        """Les routines gardées, revérifiées : une entrée abîmée saute. Une action devenue impossible (app retirée) reste, marquée."""
        out = []
        l = self._brut().get("liste")
        for x in (l if isinstance(l, list) else [])[:ROUTINES_MAX]:
            try:
                if not RE_ID.fullmatch(x["id"]) or any(y["id"] == x["id"] for y in out) or not isinstance(x["actions"], list):
                    continue
                actions = [a for a in x["actions"][:ACTIONS_MAX] if isinstance(a, dict) and a.get("type") in VERIFIER]
                if not actions or len(actions) != len(x["actions"]):
                    continue
                out.append({"id": x["id"], "nom": lire_nom(x["nom"]), "icone": x.get("icone") if x.get("icone") in ICONES else "sparkles",
                            "actions": actions, "ecran": x.get("ecran") is True, "jeton": x.get("jeton") is True, "horaire": self._horaire(x.get("horaire"))})
            except (KeyError, TypeError, ApiError):
                continue
        return out

    @staticmethod
    def _horaire(h):
        try:
            return {"actif": h["actif"] is True, "heure": lire_heure(h["heure"]), "jours": lire_jours(h["jours"])}
        except (KeyError, TypeError, ApiError):
            return None

    def etat(self):
        d = self.state.get(CLE_ETAT)
        d = d if isinstance(d, dict) else {}

        def carte(cle, ok):
            m = d.get(cle)
            return {k: v for k, v in (m.items() if isinstance(m, dict) else ()) if isinstance(k, str) and RE_ID.fullmatch(k) and ok(v)}
        return {"faits": carte("faits", lambda v: entier(v, 0, 2 ** 40)), "echecs": carte("echecs", lambda v: entier(v, 1, 99)),
                "pauses": carte("pauses", lambda v: isinstance(v, dict) and v.get("raison") in ("echecs", "boucle") and entier(v.get("t"), 0, 2 ** 40)),
                "jeu": d.get("jeu") is True,                 # Minecraft arrêté par une routine automatique
                "departs": carte("departs", lambda v: isinstance(v, list) and 0 < len(v) <= 24 and all(entier(t, 0, 2 ** 40) for t in v)),
                "encours": carte("encours", lambda v: isinstance(v, dict) and isinstance(v.get("nom"), str) and v.get("par") in LANCEURS)}

    def noter_etat(self, cle, ident, v):
        """Une valeur de « routines_etat » (None : l'enlève). N'écrit que si elle change."""
        with self.lock:
            e = self.etat()
            if v is None:
                if ident not in e[cle]:
                    return
                del e[cle][ident]
            else:
                e[cle][ident] = v
            self.state.set(CLE_ETAT, e)

    def enregistrer(self, **k):
        """Remplace des clés de l'état « routines » ; oublie les notes des entrées qui n'existent plus."""
        with self.lock:
            d = dict(self._brut(), **k)
            ids = {x.get("id") for x in (d.get("liste") or []) + (d.get("autos") or []) if isinstance(x, dict)}
            e = {c: {i: v for i, v in m.items() if i in ids} if isinstance(m, dict) else m for c, m in self.etat().items()}
            self.state.set_plusieurs({CLE: d} if self.state.get(CLE_ETAT) is None and not any(e.values()) else {CLE: d, CLE_ETAT: e})

    # ------------------------------------------------------------------------------------- journal des exécutions
    def _charger_journal(self):
        try:
            l = json.loads(self.sys.read(FICHIER_JOURNAL, "", maxi=200_000) or "[]")
        except (OSError, ValueError, RecursionError):
            return []
        out = []
        for x in l if isinstance(l, list) else []:
            if isinstance(x, dict) and entier(x.get("t"), 0, 2 ** 40) and all(isinstance(x.get(k), str) for k in ("nom", "par", "texte")):
                out.append(dict({"t": x["t"], "nom": x["nom"][:60], "par": x["par"][:60], "ok": x.get("ok") is True, "texte": x["texte"][:300]},
                                **({"presence": True} if x.get("presence") is True else {})))
        return out[-JOURNAL_MAX:]

    def noter(self, nom, par, ok, texte, origine=()):
        """`origine` : une ligne causée par une allée ou une venue du téléphone est marquée ; historique éteint, elle n'est pas écrite du tout."""
        x = {"t": int(self.sys.now()), "nom": nom[:60], "par": par[:60], "ok": ok, "texte": texte[:300]}
        if PRESENCE & set(origine):
            if not self.hub.presence.reglages()["historique"]:
                return
            x["presence"] = True
        with self.lock:
            self.journal = (self.journal + [x])[-JOURNAL_MAX:]
            self._sale = True

    def oublier_presence(self, avant=None):
        """Retire du journal ce que la présence a causé (tout, ou ce qui date d'avant l'instant `avant`), sur le disque aussi."""
        with self.lock:
            l = [x for x in self.journal if not x.get("presence") or avant is not None and x["t"] >= avant]
            if len(l) == len(self.journal):
                return
            self.journal, self._sale = l, True
        self.sauver(force=True)

    def _interrompues(self):
        """Au premier tour de boucle : ce qui était en cours quand le démon s'est arrêté."""
        restes, self._restes = self._restes, None
        for i, v in restes.items():
            self.noter(nettoyer_texte(v["nom"], NOM_MAX, "nom"), LANCEURS[v["par"]], False, "Interrompue par un redémarrage de la tour : les étapes suivantes n'ont pas été faites.",
                       ("depart",) if v.get("presence") is True else ())
            if not any(c["id"] == i for c in self.courantes):
                self.noter_etat("encours", i, None)

    def sauver(self, force=False):
        with self.lock:
            mono = self.sys.monotonic()
            if not self._sale or not force and self._ecrit is not None and mono - self._ecrit < ECRITURE_JOURNAL_S:
                return False
            self._ecrit, self._sale = mono, False            # un disque plein n'est pas réessayé à chaque tour
            try:
                self.sys.write(FICHIER_JOURNAL, json.dumps(self.journal, ensure_ascii=False, separators=(",", ":")), mode=0o600)
            except Exception:                                # noqa: BLE001
                return False
            return True

    # ------------------------------------------------------------------------------------- lancer
    def lancer(self, ident, par="session", chaine=(), sur_fin=None, origine=(), marquee=False):
        r = next((x for x in self.liste() if x["id"] == ident), None)
        if r is None:
            raise ApiError(404, "Cette routine n'existe plus.", "inconnu_id")
        if par in ("ecran", "jeton") and not r[par]:
            raise ApiError(403, "Cette routine n'est pas permise d'ici.", "non_permis")
        if par in ("ecran", "horaire"):
            origine = (par,)
        return self.executer(r["nom"], r["actions"], par, ident, chaine, sur_fin, origine, marquee)

    def executer(self, nom, actions, par, ident, chaine=(), sur_fin=None, origine=(), marquee=False):
        """`origine` suit les effets ; elle ne filtre les étapes que d'une automatisation (une routine marquée est déjà une permission)."""
        fixe = bool(DE_JUSTIN & set(origine))                # B71-11 : une heure fixe a ses propres places, et prend celle d'un autre lanceur
        if fixe:
            autre = next((c for c in list(self.courantes) if c["id"] == ident and etrangere(c["origine"])), None)
            if autre:
                autre["stop"] = True
                self._avancer(autre)
        with self.lock:
            if any(c["id"] == ident for c in self.courantes):
                raise ApiError(409, "Elle est déjà en cours.", "en_cours")
            if sum(fixe == bool(DE_JUSTIN & set(c["origine"])) for c in self.courantes) >= EN_MEME_TEMPS:
                raise ApiError(409, "Déjà %d routines en cours : attends la fin d'une d'elles." % EN_MEME_TEMPS, "trop")
            self._num += 1
            c = {"num": self._num, "id": ident, "nom": nom, "actions": [dict(a) for a in actions], "i": 0, "par": par, "chaine": tuple(chaine),
                 "debut": int(self.sys.now()), "jusqua": None, "tache": None, "stop": False, "sur_fin": sur_fin, "verrou": threading.Lock(),
                 "origine": tuple(origine), "marquee": marquee, "sautees": []}
            self.courantes.append(c)
        self._avancer(c)
        with self.lock:
            # elle dure : notée, pour pouvoir dire « interrompue ». Causée par la présence : seulement si l'historique est gardé
            p = bool(PRESENCE & set(c["origine"]))
            if c in self.courantes and not (p and not self.hub.presence.reglages()["historique"]):
                self.noter_etat("encours", ident, dict({"nom": nom, "par": par}, **({"presence": True} if p else {})))
        return c

    def arreter(self, ident):
        with self.lock:
            c = next((x for x in self.courantes if x["id"] == ident), None)
            if c is None:
                raise ApiError(409, "Elle n'est pas en cours.", "pas_en_cours")
            c["stop"] = True
        self._avancer(c)

    def _avancer(self, c):
        """Fait les étapes prêtes de l'exécution `c`. Un seul fil à la fois ; aucun verrou du module n'est tenu pendant une action."""
        if not c["verrou"].acquire(blocking=False):
            return
        try:
            with avec_marque(PRESENCE & set(c["origine"])):  # B71-01 : ce qu'une allée ou venue fait écrire partira avec « Effacer »
                self._boucler(c)
        finally:
            c["verrou"].release()

    def _boucler(self, c):
        """(sous c["verrou"])"""
        while c in self.courantes:
            if c["stop"]:
                return self._finir(c, None, "Arrêtée à l'étape %d sur %d." % (self._rang(c), len(c["actions"])))
            try:
                if not self._prete(c):
                    return
                if c["i"] >= len(c["actions"]):
                    return self._finir(c, True, self._bilan(c))
                a = c["actions"][c["i"]]
                if c["par"] == "auto" and not permise(a, c["origine"], c["marquee"]):
                    self._sauter(c, a, "pas permis à ce qui l'a déclenchée")
                else:
                    try:
                        self._etape(c, a)
                    except Saute as ex:
                        self._sauter(c, a, str(ex))
                c["i"] += 1
            except ApiError as ex:
                return self._echec(c, ex.message)
            except Exception as ex:                      # noqa: BLE001
                print("ydzd : routine, étape %d : %r" % (c["i"] + 1, ex), flush=True)
                return self._echec(c, "erreur inattendue.")

    @staticmethod
    def _sauter(c, a, raison):
        x = "%s (%s)" % (VERIFIER[a["type"]][2].lower(), raison)
        if x not in c["sautees"]:
            c["sautees"].append(x)

    @staticmethod
    def _bilan(c):
        return "Terminée." if not c["sautees"] else "Terminée, sauf : %s." % " ; ".join(c["sautees"])

    @staticmethod
    def _rang(c):
        """Le numéro de l'étape en cours : une attente ou une app qui démarre compte tant qu'elle n'est pas finie."""
        return min(c["i"] + (0 if c["jusqua"] is not None else 1), len(c["actions"]))

    def _echec(self, c, message):
        a = c["actions"][min(c["i"], len(c["actions"]) - 1)]
        self._finir(c, False, "Arrêtée à l'étape %d (%s) : %s" % (min(c["i"], len(c["actions"]) - 1) + 1, VERIFIER[a["type"]][2].lower(), message))

    def _finir(self, c, ok, texte):
        with self.lock:
            self.courantes = [x for x in self.courantes if x is not c]
            self.noter_etat("encours", c["id"], None)
        self.noter(c["nom"], LANCEURS[c["par"]], ok is not False, texte, c["origine"])
        c["resultat"] = (ok, texte)
        if ok is False and self.hub.node.events.listeners:
            # sans le nom ni la cause : l'écran sans code reçoit aussi ces messages
            self.hub.node.events.publish("notification", {"niveau": "warn", "texte": "Une routine s'est arrêtée en route (détail dans Routines)."})
        if c["sur_fin"]:
            c["sur_fin"](ok, texte)

    def _prete(self, c):
        """L'étape précédente est-elle finie ? (attente échue, app démarrée)"""
        if c["jusqua"] is not None and c["tache"] is None:
            if self.sys.monotonic() < c["jusqua"]:
                return False
            c["jusqua"] = None
        if c["tache"] is not None:
            t = self.hub.node.tasks.get(c["tache"])
            if t is not None and t.state == "en_cours":
                if self.sys.monotonic() < c["jusqua"]:
                    return False
                c["i"] -= 1
                raise ApiError(504, "l'app n'a pas fini en %d minutes." % (APP_S // 60), "delai")
            c["tache"] = c["jusqua"] = None
            self._jeu_seul = False
            if t is not None and t.state == "erreur":
                c["i"] -= 1
                raise ApiError(502, t.message, "app")
        return True

    def _etape(self, c, a):
        a = verifier_action(self.hub, a)                     # revérifiée au moment d'agir : une app ou un favori a pu disparaître
        self.contexte.chaine = c["chaine"]
        try:
            fait = getattr(self, "_f_" + a["type"])(c, a)
        finally:
            self.contexte.chaine = ()
        if self.sur_action and fait is not False:
            self.sur_action(a, c["chaine"])

    def _f_mode(self, c, a):
        m = self.hub.modes
        with m.lock:
            e = m.etat()
            if c["par"] in ("horaire", "auto") and e["id"] == a["mode"] and e["fin"] is None and a["duree"] is None and not e["apres_vacances"]:
                return False                                 # déjà là, sans fin : le reposer changerait seulement son début et son origine
            origine = c["origine"]
            if c["par"] in ("horaire", "auto") and a["mode"] == e["id"] == "absent" and "depart" in e["par"] and "depart" not in origine:
                origine += ("depart",)                       # par-dessus l'Absent du départ : il finit au retour, comme lui
            p = self.hub.presence.etat() if "depart" in c["origine"] else None
            if a["mode"] == "absent" and p and p["present"]:
                raise Saute("ton téléphone est déjà revenu")
            if c["par"] in ("jeton", "horaire", "auto") and m.actif() == "vacances":
                raise ApiError(409, "la tour est en mode Vacances, qui se quitte à la main.", "vacances")
            m.agir({"mode": a["mode"]} if a["duree"] is None else {"mode": a["mode"], "duree": a["duree"]}, par=origine)

    def _f_minuteur(self, c, a):
        f = next(f for f in self.hub.tableau.status()["favoris"] if f["id"] == a["favori"])
        if etrangere(c["origine"]):                          # trois minuteurs en tout : un seul pour ce que Justin n'a pas lancé (B71-11)
            la = {m["id"] for m in self.hub.horloge.status()["minuteurs"]}
            self._minuteurs &= la
            if self._minuteurs:
                raise Saute("un minuteur lancé de la même façon tourne déjà")
            self.hub.horloge.agir({"action": "minuteur", "duree_s": f["duree_s"], "nom": f["nom"]})
            self._minuteurs = {m["id"] for m in self.hub.horloge.status()["minuteurs"]} - la
            return
        self.hub.horloge.agir({"action": "minuteur", "duree_s": f["duree_s"], "nom": f["nom"]})

    def _f_musique(self, c, a):
        k = a["commande"]
        self.hub.musique.agir({"lecture": {"action": "regler", "allumee": True}, "pause": {"action": "regler", "allumee": False}, "suivant": {"action": "suivant"},
                               "volume": {"action": "regler", "volume": a.get("valeur")}, "morceau": {"action": "choisir", "morceau": a.get("valeur")},
                               "playlist": {"action": "playlist", "id": a.get("valeur")}}[k])

    def _f_ecran(self, c, a):
        b = {"action": "tele", "commande": a["commande"]}
        self.hub.ecran_vivant.agir(dict(b, page=a["page"]) if a["commande"] == "page" else b)

    def _f_veilleuse(self, c, a):
        qui = etrangere(c["origine"])
        if qui and not a.get("eteindre"):
            try:
                return self.hub.raccourcis.veilleuse_par(a, qui)
            except ApiError as ex:
                raise Saute(ex.message.rstrip("."))
        self.hub.ecran_vivant.agir({"action": "veilleuse_arreter"} if a.get("eteindre") else
                                   {"action": "veilleuse", "teinte": a["teinte"], "intensite": a["intensite"], "minutes": a["minutes"]})

    def _f_message(self, c, a):
        qui = etrangere(c["origine"])
        if qui:                                              # B71-08 : compté comme un message de jeton : 2 par origine, 4 en tout, 15 minutes
            try:
                self.hub.ecran_vivant.agir({"action": "message", "texte": a["texte"], "minutes": min(a["minutes"], SIRI_MINUTES)}, par="siri", jeton=qui)
            except ApiError as ex:
                raise Saute(ex.message.rstrip("."))
            return
        self.hub.ecran_vivant.agir({"action": "message", "texte": a["texte"], "minutes": a["minutes"]})      # jamais « réveiller »

    def _f_pc(self, c, a):
        self.hub.wol.wake(a["cible"], origine=c["origine"])

    def _f_app(self, c, a):
        """Par la route d'agent, donc avec tous ses contrôles ; une app déjà dans l'état voulu n'est pas touchée. Lancée toute seule (heure
        fixe, automatisation), elle ne rouvre pas une app que son horaire tient fermée. Minecraft : par jeux.py, avec ses gardes."""
        seul = c["par"] in ("horaire", "auto")
        if a["app"] == JEU:
            return self._jeu(c, a, seul)
        if seul and a["sens"] == "demarrer" and self.hub.node.apps.maitrise.fermee(a["app"]):
            raise ApiError(409, "l'app est fermée par son horaire.", "fermee")
        m = self.hub.node.apps.maitrise
        gelee = a["sens"] == "demarrer" and "paused" in m._etats(a["app"])       # suspendue : elle a l'air de tourner, elle ne fait rien
        if m.tourne(a["app"]) == (a["sens"] == "demarrer") and not gelee:
            return
        r = self.hub.agent(self.hub.node.name, "POST", "/api/agent/apps/%s/%s" % (a["app"], "reprendre" if gelee else a["sens"]), {})
        c["tache"], c["jusqua"] = r["tache"]["id"], self.sys.monotonic() + APP_S

    def _jeu(self, c, a, seul):
        j, apps = self.hub.jeux, self.hub.node.apps
        if a["sens"] == "demarrer":
            if seul:
                t = j.demarrer_seul(LANCEURS[c["par"]], self.etat()["jeu"], compter=bool(etrangere(c["origine"])), sans_heure=bool(PRESENCE & set(c["origine"])))
            else:
                t = j.demarrer("par une routine") and next((x for x in reversed(apps.tasks.items) if x.target == JEU), None)
            if t:
                c["tache"], c["jusqua"] = t.id, self.sys.monotonic() + APP_S
            return
        if not j.tourne() and not apps.maitrise.suspendue(JEU):
            return
        if seul and j._joueurs() != 0:                       # quelqu'un joue, ou on n'en sait rien
            raise ApiError(409, "quelqu'un joue peut-être sur le serveur Minecraft : dans le doute, il reste allumé.", "joueurs")
        self._jeu_seul = seul
        try:
            r = self.hub.agent(self.hub.node.name, "POST", "/api/agent/apps/%s/arreter" % JEU, {})
        except Exception:
            self._jeu_seul = False
            raise
        c["tache"], c["jusqua"] = r["tache"]["id"], self.sys.monotonic() + APP_S

    def _f_notification(self, c, a):
        s = {}
        self.hub.alerte("routine", "info", "Notification d'une routine", ui=False, suivi=s, reserve=bool(DE_JUSTIN & set(c["origine"])), texte_envoi=a["texte"],
                        cle_limite=("routine", c["id"], c["i"], int(self.sys.monotonic())))
        if s.get("envoi") is True:
            return
        if s.get("envoi") == "non_voulu":
            raise Saute("non envoyée : ni Discord ni ntfy n'est réglé, ou ce type est décoché")
        if self.hub.modes.actif() in ("cinema", "travail"):
            raise Saute("gardée jusqu'à la fin du mode %s" % NOMS_MODES[self.hub.modes.actif()])
        raise Saute("non envoyée : déjà 6 en une heure")

    def _f_attendre(self, c, a):
        c["jusqua"] = self.sys.monotonic() + a["minutes"] * 60

    # ------------------------------------------------------------------------------------- la boucle
    def tick(self):
        """Boucle du hub (toutes les 2 s). Ne lève jamais."""
        try:
            self.garde.tick()
            if self._restes is not None:
                self._interrompues()
            for c in list(self.courantes):
                self._avancer(c)
            if not self.suspendu():
                self._horaires()
            self.sauver()
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : routines : %r" % ex, flush=True)

    def _horaires(self):
        now = self.sys.now()
        l = [r for r in self.liste() if r["horaire"] and r["horaire"]["actif"]]
        if not l:
            return
        faits = self.etat()["faits"]
        for r in l:
            c = echeance(r["horaire"]["heure"], r["horaire"]["jours"], now)
            if not self.garde.due(c, faits.get(r["id"], 0)):
                continue
            self.noter_etat("faits", r["id"], c)             # noté AVANT de lancer : jamais deux fois
            if self.hub.modes.actif() == "vacances":
                self.noter(r["nom"], LANCEURS["horaire"], True, "Pas lancée : mode Vacances.")
                continue
            try:
                self.lancer(r["id"], "horaire")
            except ApiError as ex:
                self.noter(r["nom"], LANCEURS["horaire"], False, ex.message)

    def prochaine(self, r):
        h = r["horaire"]
        return echeance(h["heure"], h["jours"], self.sys.now(), True) if h and h["actif"] and not self.suspendu() else None

    # ------------------------------------------------------------------------------------- ce que l'interface lit
    def resume(self):
        """Bloc « routines » de /api/etat, envoyé toutes les 2 s : une révision, comme jeux.py ; None sans routine marquée pour l'écran. La
        page lit GET /api/routines?boutons=1 à son ouverture, puis seulement quand elle change."""
        b = self.boutons()
        return b and {"r": empreinte(b)}

    def boutons(self):
        """Les routines marquées pour l'écran, et rien d'autre (l'écran sans code les lit)."""
        l = [r for r in self.liste() if r["ecran"]]
        encours = {c["id"] for c in list(self.courantes)}
        return {"ecran": [{"id": r["id"], "nom": r["nom"], "icone": r["icone"], "en_cours": r["id"] in encours} for r in l]} if l else None

    def options(self):
        """Les choix de l'éditeur : listes fermées, et ce qui est installé ou enregistré."""
        apps = self.hub.node.apps
        return {"modes": [{"id": m, "nom": NOMS_MODES[m], "durees": list(d)} for m, d in MODES.items()], "pages": list(PAGES), "teintes": list(TEINTES),
                "intensites": list(INTENSITES), "icones": list(ICONES), "morceaux": NB_MORCEAUX,
                "playlists": [{"id": p["id"], "nom": p["nom"]} for p in self.hub.playlists.status()["playlists"]],      # 1.0.74
                "favoris": [{"id": f["id"], "nom": f["nom"]} for f in self.hub.tableau.status()["favoris"]],
                "pcs": [{"id": t["id"], "nom": str(t.get("nom") or "PC")[:40]} for t in self.hub.wol.targets()],
                "apps": [{"id": i, "nom": apps.catalog[i].get("nom", i)} for i in sorted(apps._installed()) if i in apps.catalog],
                "bornes": {"routines": ROUTINES_MAX, "actions": ACTIONS_MAX, "attente": DUREE_MAX_MIN, "nom": NOM_MAX, "texte": TEXTE_MAX}}

    def _actions_dites(self, actions):
        out = []
        for a in actions:
            try:
                out.append(dict(verifier_action(self.hub, a), ok=True))
            except ApiError as ex:
                out.append(dict(a, ok=False, raison=ex.message))
        return out

    def status(self):
        encours = {c["id"]: c for c in list(self.courantes)}
        l = []
        for r in self.liste():
            c = encours.get(r["id"])
            l.append(dict(r, actions=self._actions_dites(r["actions"]), prochaine=self.prochaine(r),
                          en_cours={"etape": self._rang(c), "sur": len(c["actions"]), "depuis": c["debut"]} if c else None))
        with self.lock:
            journal = [dict(x) for x in reversed(self.journal)]
        return {"routines": l, "suspendu": self.suspendu(), "journal": journal, "options": self.options(), "modeles": [dict(m) for m in MODELES]}

    # ------------------------------------------------------------------------------------- la route
    ACTIONS = {"lancer": {"id"}, "arreter": {"id"}, "suspendre": {"actif"}, "routine": {"id", "nom", "icone", "actions", "ecran", "jeton", "horaire"},
               "routine_supprimer": {"id"}, "journal_effacer": set()}

    def agir(self, b, client, exiger, fort, seconde=None):
        """POST /api/routines. `exiger(quoi)` lève l'erreur qui fait demander le code ; `fort` : l'appelant a déjà une session avec code.
        `seconde` : le module des automatisations (ses actions partagent la route)."""
        toutes = dict(self.ACTIONS, **(seconde.ACTIONS if seconde else {}))
        a = champs(b, toutes)
        if a == "arreter" or a == "suspendre" and b.get("actif") is True:
            pass                                             # arrêter et suspendre ne donnent aucun pouvoir : jamais refusés
        elif a == "lancer":
            r = next((x for x in self.liste() if x["id"] == b.get("id")), None)
            if not fort and not (r and r["ecran"]):
                exiger("lancer cette routine")
            self.debit.compter(client)
        else:
            exiger("lever la suspension" if a == "suspendre" else "régler les routines et les automatisations")
            self.debit.compter(client)
        if a not in self.ACTIONS:
            return seconde.agir(a, b)
        return getattr(self, "_a_" + a)(b, "session" if fort else "ecran")

    @staticmethod
    def _id(b):
        if not isinstance(b.get("id"), str) or not RE_ID.fullmatch(b["id"]):
            raise ApiError(400, "« id » invalide.", "id")
        return b["id"]

    def _a_lancer(self, b, par):
        c = self.lancer(self._id(b), par)
        ok, texte = c.get("resultat", (True, "Routine lancée."))
        if ok is False:
            raise ApiError(409, texte if par == "session" else "La routine s'est arrêtée en route.", "etape")
        return "C'est fait." if texte == "Terminée." else texte

    def _a_arreter(self, b, par):
        self.arreter(self._id(b))
        return "Routine arrêtée : les étapes déjà faites le restent."

    def _a_suspendre(self, b, par):
        if not isinstance(b.get("actif"), bool):
            raise ApiError(400, "« actif » doit valoir vrai ou faux.", "actif")
        if not b["actif"]:
            self.oublier_passe()
        neuf = b["actif"] and not self.suspendu()
        self.enregistrer(suspendu=b["actif"])
        if neuf and par == "ecran":                          # sans code : Justin doit l'apprendre (la reprise, elle, demande le code)
            self.noter("Tout suspendre", LANCEURS["ecran"], True, "Plus rien ne se lance tout seul, sauvegarde de la nuit comprise.")
            self.hub.alerte("routine", "warn", "Tout est suspendu depuis l'écran de la tour : routines, automatisations et sauvegarde de la nuit ne partent plus.",
                            cle_limite=("routine", "suspendu", int(self.sys.now())))
        if b["actif"]:
            for c in [c for c in list(self.courantes) if c["par"] in ("horaire", "auto")]:
                c["stop"] = True
                self._avancer(c)
        return "Tout est suspendu : plus rien ne se lance tout seul." if b["actif"] else "Les automatisations reprennent."

    def oublier_passe(self):
        """À la reprise, une heure passée pendant la suspension ne se rattrape pas."""
        self.garde.depuis = self.sys.now()

    def _a_journal_effacer(self, b, par):
        with self.lock:
            self.journal, self._sale = [], True
        self.sauver(force=True)
        return "Journal effacé."

    def _a_routine(self, b, par):
        l = self.liste()
        avant = None
        if "id" in b:
            avant = next((x for x in l if x["id"] == self._id(b)), None)
            if avant is None:
                raise ApiError(404, "Cette routine n'existe plus.", "inconnu_id")
        elif len(l) >= ROUTINES_MAX:
            raise ApiError(409, "Déjà %d routines : supprimes-en une d'abord." % ROUTINES_MAX, "plein")
        r = dict(avant or {"id": self.nouvel_id(), "nom": None, "icone": "sparkles", "actions": None, "ecran": False, "jeton": False, "horaire": None})
        if "nom" in b or avant is None:
            r["nom"] = lire_nom(b.get("nom"))
            if not cle_nom(r["nom"]):
                raise ApiError(400, "Un nom avec au moins une lettre ou un chiffre.", "nom")
            if any(cle_nom(x["nom"]) == cle_nom(r["nom"]) for x in l if x["id"] != r["id"]):
                raise ApiError(409, "Une routine porte déjà ce nom.", "nom_pris")
        if "icone" in b:
            r["icone"] = _choix(b, "icone", ICONES, "Icône")
        if "actions" in b or avant is None:
            r["actions"] = self._lire_actions(b.get("actions"))
        for k in ("ecran", "jeton"):
            if k in b:
                if not isinstance(b[k], bool):
                    raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
                r[k] = b[k]
        faits = None
        if "horaire" in b:
            h = b["horaire"]
            if h is not None:
                if not isinstance(h, dict) or set(h) != {"actif", "heure", "jours"} or not isinstance(h["actif"], bool):
                    raise ApiError(400, "Un horaire a trois champs : actif, heure, jours.", "horaire")
                h = {"actif": h["actif"], "heure": lire_heure(h["heure"]), "jours": lire_jours(h["jours"])}
            if h != r["horaire"]:
                faits = int(self.sys.now())                  # l'heure déjà passée aujourd'hui ne se rattrape pas
            r["horaire"] = h
        # B71-09 : une marque « Permettre quand même » ne couvre que les actions fortes que Justin a vues en la posant
        autos, tombees = [dict(x) for x in self._brut().get("autos") or [] if isinstance(x, dict)], []
        fortes = {empreinte_action(a) for a in r["actions"] if a["type"] in FORTES}
        for x in autos:
            if (x.get("quoi") or {}).get("routine") == r["id"] and x.get("tiers") and not (isinstance(x["tiers"], list) and fortes <= set(x["tiers"])):
                x["tiers"] = False
                tombees.append(lire_nom(x.get("nom")))
        self.enregistrer(liste=[r if x["id"] == r["id"] else x for x in l] if avant else l + [r], **({"autos": autos} if tombees else {}))
        if faits:
            self.noter_etat("faits", r["id"], faits)
        return "Routine enregistrée." if not tombees else ("Routine enregistrée. D'autres que toi peuvent déclencher « %s », qui la lance : ses nouvelles actions "
                                                           "sur un PC ou une app seront sautées. Ouvre-la pour les permettre." % " », « ".join(tombees))

    def _lire_actions(self, l):
        if not isinstance(l, list) or not l or len(l) > ACTIONS_MAX:
            raise ApiError(400, "Une routine a de 1 à %d actions." % ACTIONS_MAX, "actions")
        l = [verifier_action(self.hub, a) for a in l]
        if sum(a["minutes"] for a in l if a["type"] == "attendre") > DUREE_MAX_MIN:
            raise ApiError(400, "Les attentes d'une routine font %d minutes au plus en tout." % DUREE_MAX_MIN, "duree")
        return l

    def nouvel_id(self):
        d = self._brut()
        pris = {x.get("id") for x in (d.get("liste") or []) + (d.get("autos") or []) if isinstance(x, dict)}
        i = secrets.token_hex(4)
        while i in pris:
            i = secrets.token_hex(4)
        return i

    def _a_routine_supprimer(self, b, par):
        i, l = self._id(b), self.liste()
        if not any(x["id"] == i for x in l):
            raise ApiError(404, "Cette routine n'existe plus.", "inconnu_id")
        autos = [x for x in self._brut().get("autos") or [] if isinstance(x, dict)]
        if any((x.get("quoi") or {}).get("routine") == i for x in autos):
            raise ApiError(409, "Une automatisation lance cette routine : supprime-la ou change-la d'abord.", "utilisee")
        self.enregistrer(liste=[x for x in l if x["id"] != i])
        return "Routine supprimée."

    # ------------------------------------------------------------------------------------- raccourci Siri
    def par_jeton(self, nom, jeton, origine=()):
        """POST /api/raccourci/routine : une routine marquée, par son nom. Un nom inconnu et une routine non marquée : même réponse."""
        if not isinstance(nom, str) or not 0 < len(nom) <= 100:
            raise ApiError(400, "« nom » : le nom d'une routine.", "nom")
        t, d = self.sys.monotonic(), self._jetons.get(jeton)
        if d is not None and t - d < JETON_S:
            raise ApiError(429, "Une routine toutes les %d secondes par raccourci." % JETON_S, "trop_vite")
        self._jetons = {k: v for k, v in self._jetons.items() if t - v < JETON_S}
        self._jetons[jeton] = t
        r = next((x for x in self.liste() if x["jeton"] and cle_nom(x["nom"]) == cle_nom(nom)), None)
        if r is None:
            raise ApiError(404, "Aucune routine de ce nom n'est permise aux raccourcis.", "inconnu_id")
        c = self.lancer(r["id"], "jeton", origine=origine)
        if c.get("resultat", (True,))[0] is False:
            raise ApiError(409, "La routine s'est arrêtée en route : regarde la page Routines.", "etape")
        return "Routine %s lancée." % r["nom"]


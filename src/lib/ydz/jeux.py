"""Serveurs de jeu (1.0.70) : commandes, liste blanche, arrêt automatique et réveil, redémarrage programmé, temps de jeu, adresses,
lenteur, plantage, archives des mondes. Vit sur le hub.

RIEN N'AGIT PAR DÉFAUT. Sans réglage, ce module ne lance aucune commande Docker, n'arrête, ne démarre et ne notifie rien. Il note
seulement le temps de jeu, à partir des relevés que minecraft.py fait déjà.

SUR QUEL PI. La liste des serveurs, les joueurs, le temps de jeu, les adresses, « Démarrer » et le journal marchent où que soit le serveur
(« Démarrer » et le journal passent par les ordres signés existants). Le reste touche au conteneur ou à ses fichiers : il ne marche que si
Minecraft Java est installé sur la tour elle-même. Aucun nouvel ordre à distance n'est créé.

CONSOLE. `docker exec <identifiant> rcon-cli <commande>` : une liste d'arguments, jamais de shell. rcon-cli est dans l'image itzg ; RCON y
est allumé par défaut, avec un mot de passe tiré à chaque démarrage, et n'écoute que DANS le conteneur : YDZ ne publie pas son port et ne
connaît pas ce mot de passe. La commande vient d'une liste fermée (RE_COMMANDE la revérifie juste avant l'envoi) ; un pseudo a la forme
[A-Za-z0-9_]{3,16}. Un message passe par « tellraw » en texte littéral : le jeu n'y interprète ni sélecteur ni commande.
Bedrock n'a pas cette console : seuls son état, son adresse et ses boutons ordinaires sont proposés.

ARRÊT QUAND C'EST VIDE. N minutes de relevés « en ligne, 0 joueur » de suite, avec un compte LISIBLE. Un relevé qui échoue, qui manque ou
qui ne dit pas le compte remet tout à zéro : dans le doute, le serveur reste allumé. Juste avant d'arrêter, la tour redemande le nombre de
joueurs à deux sources : le statut réseau et « list » par la console. « Je vais arrêter » (arret_prevu) est écrit AVANT la commande, puis
devient « arrêté par moi » (arret_auto) ; un démon tué au milieu retrouve la marque. Toute autre commande (arrêter, démarrer, mettre à
jour… : `avant_commande`, appelé par apps._dc) efface les deux. Un arrêt à la main ou par l'horaire n'est donc jamais défait ici.

RÉVEIL. Seulement tant que la marque est là et que l'arrêt automatique est allumé : voir reveil_jeu.py. Le port est rendu AVANT toute
commande qui démarre l'app, dans `avant_commande`, sous le même verrou que l'ouverture. Pendant les heures de fermeture de l'horaire
(1.0.67), personne ne réveille. Un inconnu peut déclarer n'importe quel pseudo : les réveils sont donc comptés SUR DISQUE (6 par 24 h),
une pause s'allonge après chaque réveil « pour rien » (personne vu en 10 minutes), et la réponse est la même pour tout le monde.

VERSION. Avec VERSION=LATEST, chaque démarrage peut installer une version plus récente et convertir le monde. Le réveil et le redémarrage
programmé, qui ajoutent des démarrages, demandent donc une version figée ou une archive avant chacun (`_risques`). Changer VERSION ou
TYPE archive d'abord le monde (`avant_reglage`).

REDÉMARRAGE PROGRAMMÉ. Annoncé 5 min puis 1 min avant, fait à l'heure dite même si quelqu'un joue. Les deux annonces doivent être
réellement parties, et chaque joueur présent à l'heure dite doit avoir pu lire la dernière : sinon il est sauté, et la page le dit.
Sauté aussi si le serveur (ou le démon) a démarré depuis moins de 15 minutes. Un serveur arrêté n'est pas démarré.

ARCHIVES. Serveur en marche : save-off, save-all flush, archive, save-on. « save-off envoyé » est écrit dans l'état AVANT l'envoi : si le
démon meurt au milieu, il renvoie save-on à son retour. save-on doit être confirmé par la réponse du serveur ; sinon des essais espacés,
puis une alerte importante. Pas de restauration en un clic : la page dit où sont les fichiers.
"""
import contextlib
import datetime
import ipaddress
import json
import re
import threading
import time

from . import journee as JO
from . import maitrise as MA
from . import metrics as ME
from . import minecraft as MC
from . import mondes as MO
from . import reveil_jeu as RJ
from .core import ApiError
from .donnees import entier
from .ecran_vivant import Debit, champs

APP = "minecraft"
# Les serveurs de jeu du catalogue : (genre, port, protocole). Liste fermée : « Jeux » contient aussi des apps sans serveur de jeu.
SERVEURS = {"minecraft": ("java", 25565, "tcp"), "minecraft-bedrock": ("bedrock", 19132, "udp"), "crafty": ("crafty", 25500, "tcp"),
            "luanti": ("luanti", 30000, "udp")}
CLE, CLE_ETAT = "jeux", "jeux_etat"
FICHIER_TEMPS = "/var/lib/ydz/jeux-temps.json"

MINUTES = (10, 15, 30, 60, 120)
GARDER = (3, 5, 7, 14)
RE_PSEUDO = RJ.RE_PSEUDO
MESSAGE_MAX = 120
HEURES = {"jour": "day", "midi": "noon", "nuit": "night", "minuit": "midnight"}
METEOS = {"clair": "clear", "pluie": "rain", "orage": "thunder"}
RE_COMMANDE = re.compile(r'list|save-all(?: flush)?|save-off|save-on|time set (?:day|noon|night|midnight)|weather (?:clear|rain|thunder)|'
                         r'kick [A-Za-z0-9_]{3,16}|whitelist (?:on|off|(?:add|remove) [A-Za-z0-9_]{3,16})|'
                         r'tellraw @a \[\{"text":"\[Tour\] ","color":"gold"\},\{"text":"[^"\\/\x00-\x1f\x7f]{1,%d}"\}\]' % MESSAGE_MAX)
RE_SALE = re.compile("[\x00-\x1f\x7f-\x9f\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\ud800-\udfff\ufeff\ufff9-\ufffb]")
RE_LISTE = re.compile(r"There are (\d{1,4})\D{1,16}(\d{1,4}) players online:?([^\n]*(?:\n[^\n]*)?)")
RE_LENT = re.compile(r"(?:\[[^\]\n]{1,80}\] ?){1,4}: Can't keep up! [^\n]{0,60}?Running (\d{1,9})ms ")
CONSOLE_OCTETS = 16_000

RELEVE_VIEUX_S = 180                       # relevé de joueurs plus vieux que ça : on ne s'y fie pas
REESSAI_S = 600
ANNONCES = (300, 60)
RETARD_REDEM_S = 600
RETARD_MONDE_S = 6 * 3600
LENTEUR_PAS_S, LENTEUR_ALERTE_S = 300, 3600
LENTEUR_N, LENTEUR_MS = 3, 10_000          # 3 retards en 5 min, ou un seul de 10 s
PLANTAGE_PAS_S, PLANTAGE_CALME_S, BOUCLE_CALME_S = 30, 1800, 6 * 3600
REVEILS_JOUR = 6                           # par 24 heures, compté sur disque
REVEIL_JUGE_S = 600                        # personne vu 10 minutes après un réveil : « pour rien »
PAUSES_S = (0, 15 * 60, 3600, 3 * 3600, 6 * 3600)      # après 0, 1, 2, 3, 4 réveils pour rien de suite (et plus)
RIEN_ALERTE = 3
JEUNE_S = 15 * 60                          # un serveur démarré depuis moins longtemps n'est pas redémarré
SAVE_ON_S = (60, 120, 300, 600, 3600)      # essais de save-on après l'échec d'une archive ; alerte au 4e, puis un par heure
RE_SAVE_ON = re.compile(r"automatic saving is now enabled|already turned on|turned on world", re.I)
RE_FIGEE = re.compile(r"[0-9]{1,2}(?:\.[0-9]{1,3}){1,2}")
RE_PLAUSIBLE = re.compile(r"1\.[1-9][0-9]?(?:\.[0-9]{1,2})?|2[5-9]\.[1-9][0-9]?(?:\.[0-9]{1,2})?")      # 1.21.4 ; 26.1 depuis 2026
REFUS_ALERTE_S = 24 * 3600                 # arrêt automatique allumé mais empêché depuis tout ce temps : dit une fois
CONSOLE_ESSAIS, CONSOLE_CALME_S = 3, 3600  # contrôle par la console en échec 3 fois : une fois par heure au plus
PHRASE_VEILLE = "Serveur en veille. Si tu peux le réveiller, il démarre : reviens dans une minute ou deux."
JOURS_GARDES, JOUEURS_MAX = 35, 64
ECRITURE_TEMPS_S = 600
TYPES_SERVEUR = {"VANILLA": "Vanilla", "PAPER": "Paper", "FABRIC": "Fabric", "NEOFORGE": "NeoForge", "FORGE": "Forge"}

DEFAUTS = {
    "arret_vide": {"actif": False, "minutes": 30},
    "reveil": {"actif": False, "liste_blanche": True, "internet": False},
    "redemarrage": {"actif": False, "heure": "05:00", "jours": list(MA.JOURS)},
    "mondes": {"actif": False, "frequence": "jour", "heure": "04:30", "jour": "lun", "garder": 5, "avant_maj": True,
               "avant_demarrage": False},
    "alertes": {"lenteur": False, "plantage": False},
}


def _bool(v):
    return isinstance(v, bool)


def _heure(v):
    return isinstance(v, str) and bool(MA.RE_HEURE.fullmatch(v))


def _dans(*permis):
    return lambda v: type(v) in (str, int) and any(type(v) is type(x) and v == x for x in permis)


def _jours(v):
    return isinstance(v, list) and 0 < len(v) <= 7 and all(isinstance(x, str) and x in MA.JOURS for x in v) and len(set(v)) == len(v)


VERIFIER = {
    "arret_vide": {"actif": _bool, "minutes": _dans(*MINUTES)},
    "reveil": {"actif": _bool, "liste_blanche": _bool, "internet": _bool},
    "redemarrage": {"actif": _bool, "heure": _heure, "jours": _jours},
    "mondes": {"actif": _bool, "frequence": _dans("jour", "semaine"), "heure": _heure, "jour": _dans(*MA.JOURS), "garder": _dans(*GARDER),
               "avant_maj": _bool, "avant_demarrage": _bool},
    "alertes": {"lenteur": _bool, "plantage": _bool},
}
ACTIONS = {"dire": {"texte"}, "joueurs": set(), "sauver": set(), "heure": {"valeur"}, "meteo": {"valeur"}, "expulser": {"joueur"},
           "liste_ajouter": {"joueur"}, "liste_retirer": {"joueur"}, "liste_activer": {"actif"}, "monde_archiver": set(),
           "figer": {"version"}, "regler": set(VERIFIER)}
# Ces actions changent le serveur ou la tour : preuve forte (session ouverte par le code PIN, ou root), même sur l'écran de la tour.
FORTES = {"heure": "changer l'heure du jeu", "meteo": "changer la météo du jeu", "expulser": "expulser un joueur",
          "liste_ajouter": "modifier la liste blanche", "liste_retirer": "modifier la liste blanche",
          "liste_activer": "modifier la liste blanche", "monde_archiver": "archiver le monde", "figer": "figer la version de Minecraft",
          "regler": "régler le serveur de jeu"}


def nettoyer_message(v):
    """Le texte à afficher dans le jeu : une ligne, sans « / » ni guillemet ni barre inverse ni code couleur, 120 caractères au plus."""
    if not isinstance(v, str) or len(v) > 4 * MESSAGE_MAX:
        raise ApiError(400, "Écris un message de %d caractères au plus." % MESSAGE_MAX, "texte")
    t = re.sub(r"§.?", "", v).translate({ord('"'): "”", ord("\\"): " ", ord("/"): " "})
    t = " ".join(RE_SALE.sub(" ", t).split())
    if not t:
        raise ApiError(400, "Écris le message à afficher dans le jeu.", "texte")
    if len(t) > MESSAGE_MAX:
        raise ApiError(400, "Écris un message de %d caractères au plus." % MESSAGE_MAX, "texte")
    return t


def commande_dire(texte):
    return "tellraw @a " + json.dumps([{"text": "[Tour] ", "color": "gold"}, {"text": texte}], ensure_ascii=False, separators=(",", ":"))


def pseudo(v):
    if not isinstance(v, str) or not RE_PSEUDO.fullmatch(v):
        raise ApiError(400, "Pseudo Minecraft Java : 3 à 16 lettres, chiffres ou « _ ».", "joueur")
    return v


def lire_liste(texte):
    """Réponse de « list » -> (joueurs, max, noms), ou None."""
    m = RE_LISTE.search(texte or "")
    if not m:
        return None
    noms = [x.strip() for x in re.split(r"[,\n]", m.group(3))]
    return int(m.group(1)), int(m.group(2)), sorted({x for x in noms if RE_PSEUDO.fullmatch(x)}, key=str.lower)[:100]


def retards(texte):
    """Les retards (ms) annoncés par le serveur lui-même dans son journal. Une ligne de discussion (« <Tibo> Can't keep up! ») commence
    autrement : elle n'est pas comptée."""
    out = []
    for l in (texte or "").split("\n")[-2000:]:
        m = MA.RE_LIGNE_JOURNAL.match(l[:1000])
        n = RE_LENT.match(re.sub(r"\x1b\[[0-9;]*m", "", m.group(4)).strip()) if m else None
        if n:
            out.append(int(n.group(1)))
    return out


# ===================================================================================================== temps de jeu
class Temps:
    """Temps de jeu par joueur, à la minute près, d'après les relevés de joueurs. 64 joueurs et 35 jours gardés ; écrit au plus toutes
    les 10 minutes, et seulement si quelqu'un a joué."""

    def __init__(self, sys):
        self.sys, self.lock = sys, threading.Lock()
        self.joueurs, self._sale, self._ecrit, self._dernier = {}, False, None, None
        self._charger()

    def _charger(self):
        try:
            d = json.loads(self.sys.read(FICHIER_TEMPS, "", maxi=1_000_000) or "{}")
        except (OSError, ValueError, RecursionError):
            return
        l = d.get("joueurs") if isinstance(d, dict) else None
        for nom, v in list(l.items() if isinstance(l, dict) else ())[:JOUEURS_MAX]:
            if not RE_PSEUDO.fullmatch(nom) or not isinstance(v, dict) or not entier(v.get("total"), 0, 2 ** 40):
                continue
            j = v.get("jours") if isinstance(v.get("jours"), dict) else {}
            self.joueurs[nom] = {"total": v["total"], "vu": v["vu"] if entier(v.get("vu"), 0, 2 ** 40) else 0,
                                 "jours": {k: s for k, s in list(j.items())[:60] if re.fullmatch(r"\d{4}-\d\d-\d\d", k) and entier(s, 0, 90000)}}

    def noter(self, noms):
        """Un relevé : chaque joueur vu gagne le temps écoulé depuis le précédent (2 minutes au plus : la tour a pu dormir)."""
        with self.lock:
            mono, now = self.sys.monotonic(), int(self.sys.now())
            ecart = 0 if self._dernier is None else int(round(min(120, max(0, mono - self._dernier))))
            self._dernier = mono
            jour = time.strftime("%Y-%m-%d", time.localtime(now))
            for nom in noms:
                if not RE_PSEUDO.fullmatch(nom):
                    continue
                if nom not in self.joueurs:
                    if len(self.joueurs) >= JOUEURS_MAX:      # celui qui a le moins joué laisse sa place, jamais un habitué
                        self.joueurs.pop(min((n for n in self.joueurs if n not in noms), default=min(self.joueurs),
                                             key=lambda n: (self.joueurs[n]["total"], self.joueurs[n]["vu"])))
                    self.joueurs[nom] = {"total": 0, "jours": {}, "vu": now}
                f = self.joueurs[nom]
                f["total"], f["vu"] = f["total"] + ecart, now
                f["jours"][jour] = min(90000, f["jours"].get(jour, 0) + ecart)
                f["jours"] = dict(sorted(f["jours"].items())[-JOURS_GARDES:])
                self._sale = True

    def sauver(self, force=False):
        with self.lock:
            mono = self.sys.monotonic()
            if not self._sale or (not force and self._ecrit is not None and mono - self._ecrit < ECRITURE_TEMPS_S):
                return False
            self._ecrit = mono                                # un disque plein n'est pas réessayé à chaque tour
            try:
                self.sys.write(FICHIER_TEMPS, json.dumps({"v": 1, "joueurs": self.joueurs}, separators=(",", ":")), mode=0o600)
            except Exception:                                 # noqa: BLE001
                return False
            self._sale = False
            return True

    def somme(self, jours):
        """{joueur: secondes} sur ces dates, sans les zéros."""
        with self.lock:
            out = {n: sum(f["jours"].get(j, 0) for j in jours) for n, f in self.joueurs.items()}
        return {n: s for n, s in out.items() if s > 0}

    def tableau(self):
        auj = datetime.date.fromtimestamp(self.sys.now())
        j7 = [(auj - datetime.timedelta(days=k)).isoformat() for k in range(7)]
        mois = [auj.replace(day=k).isoformat() for k in range(1, auj.day + 1)]
        a, b, c = self.somme(j7[:1]), self.somme(j7), self.somme(mois)
        with self.lock:
            l = [{"nom": n, "aujourdhui": a.get(n, 0), "j7": b.get(n, 0), "mois": c.get(n, 0), "total": f["total"], "vu": f["vu"]}
                 for n, f in self.joueurs.items()]
        return sorted(l, key=lambda x: (-x["j7"], -x["total"], x["nom"].lower()))


# ===================================================================================================== le module
class Jeux:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.apps = hub.node.apps
        self.maitrise = self.apps.maitrise
        self.reel = type(self.sys).__name__ == "System"
        self.pinger = MC.ping
        self.temps = Temps(self.sys)
        self.debit = Debit(self.sys.monotonic, maxi=30)
        self.debit_console = Debit(self.sys.monotonic, maxi=10)
        self.debit_total = Debit(self.sys.monotonic, maxi=30)
        self.debit_sauver = Debit(self.sys.monotonic, maxi=1)
        self.verrou = threading.RLock()                       # marque « arrêté par moi » et écoute du port, toujours ensemble
        self.ecoute, self.ecoute_erreur = None, None
        self.ecouter = self.reel                              # simulation : jamais de vrai port
        self.port_jeu, self.hotes = MC.PORT, RJ.HOTES
        self._demande = None
        self._interne = threading.local()
        self._vide, self._vides = None, 0                     # monotone : début de la période sans joueur ; relevés vides de suite
        self._arret_refus = None                              # pourquoi le dernier contrôle avant l'arrêt a dit non (texte)
        self._refus_console = 0                               # contrôles par la console ratés de suite
        self._manque = None                                   # échéance de redémarrage qui passe sans pouvoir être traitée : (clé, raison)
        self._reseau = None                                   # monotone, réseaux de la maison
        self._depuis = None                                   # monotone : depuis quand on voit le serveur en marche
        self._releve = None                                   # monotone : dernier relevé
        self._tour = self._ecoute_essai = self._arret_essai = self._lent_lu = self._lent_dit = self._plante_lu = None
        self._annonces = {}                                   # l'échéance en cours : annonces parties, joueurs qui ont pu les lire
        self._save_on = [0, None]                             # essais ratés de save-on, monotone du dernier
        self._plantes = {}
        self._marque_a = None                                 # monotone : quand la marque « arrêté par moi » a été posée
        self._reveille = None                                 # monotone : dernier réveil par connexion, pas encore vérifié
        self._fils = {}
        self._archive = threading.Lock()
        self._propre = False
        hub.minecraft.suite = self.releve
        self.apps.avant_commande = self.avant_commande
        self.apps.avant_maj, self.apps.avant_reglage = self.avant_maj, self.avant_reglage
        hub.veilleur.detourner = lambda noeud, app, etat: self.plantage(noeud, app, "arret")
        self._ranger()

    # ================================================================================================= réglages, état gardé
    def reglages(self):
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        out = {}
        for bloc, defaut in DEFAUTS.items():
            b = d.get(bloc) if isinstance(d.get(bloc), dict) else {}
            out[bloc] = {k: (b[k] if k in b and VERIFIER[bloc][k](b[k]) else (list(v) if isinstance(v, list) else v)) for k, v in defaut.items()}
        return out

    def _etat(self):
        d = self.state.get(CLE_ETAT)
        d = d if isinstance(d, dict) else {}
        r = d.get("derniere") if isinstance(d.get("derniere"), dict) else None
        m = d.get("maj_refusee") if isinstance(d.get("maj_refusee"), dict) else None

        s = d.get("redem_saute") if isinstance(d.get("redem_saute"), dict) else None

        def phrase(x):
            return {"t": x["t"] if entier(x.get("t"), 0, 2 ** 40) else 0, "ok": x.get("ok") is True, "texte": str(x.get("texte") or "")[:400]} if x else None

        def instant(k):
            return d[k] if entier(d.get(k), 1, 2 ** 40) else None
        refus = phrase(m)
        if refus:                                             # ce qu'il faudrait renvoyer pour passer outre : une mise à jour, ou ces deux réglages
            v = m.get("reglages") if isinstance(m.get("reglages"), dict) else {}
            refus["reglages"] = {k: v[k] for k in ("VERSION", "TYPE") if isinstance(v.get(k), str) and len(v[k]) <= 20} or None
        return {"arret_auto": instant("arret_auto"), "arret_prevu": instant("arret_prevu"), "save_off": d.get("save_off") is True,
                "redem_fait": str(d.get("redem_fait") or "")[:20], "monde_fait": str(d.get("monde_fait") or "")[:20],
                "derniere": phrase(r), "maj_refusee": refus, "redem_saute": phrase(s),
                "reveils": [x for x in (d["reveils"] if isinstance(d.get("reveils"), list) else [])[-REVEILS_JOUR:] if entier(x, 1, 2 ** 40)],
                "refus_t": instant("refus_t"), "refus_dit": d.get("refus_dit") is True,
                "reveil_t": instant("reveil_t"), "rien": d["rien"] if entier(d.get("rien"), 0, 1000) else 0, "pause_fin": instant("pause_fin")}

    def _noter(self, **k):
        with self.verrou:
            self.state.set(CLE_ETAT, dict(self._etat(), **k))

    def regler(self, b):
        blocs = {k: v for k, v in b.items() if k != "action"}
        if not blocs:
            raise ApiError(400, "Indique ce qu'il faut régler (%s)." % ", ".join(VERIFIER), "champ")
        r = self.reglages()
        for nom, v in blocs.items():
            if not isinstance(v, dict) or not v or set(v) - set(VERIFIER[nom]):
                raise ApiError(400, "Réglage « %s » : %s." % (nom, ", ".join(VERIFIER[nom])), nom)
            for k, x in v.items():
                if not VERIFIER[nom][k](x):
                    raise ApiError(400, "Valeur non proposée pour « %s »." % k, k)
                r[nom][k] = [j for j in MA.JOURS if j in x] if k == "jours" else x
        neufs = self._risques(r) - self._risques(self.reglages())      # éteindre reste toujours possible
        if neufs:
            raise ApiError(409, "Minecraft est réglé sur %s : chaque démarrage peut installer une version plus récente et convertir le monde, sans "
                           "retour possible. Fige d'abord la version, ou allume « Archiver le monde avant chaque démarrage automatique »."
                           % self._version_reglee(), "version")
        now = self.sys.now()
        plus = {}
        if "redemarrage" in blocs:                            # l'échéance déjà passée ne se rattrape pas
            o = self._occurrence(r["redemarrage"]["heure"], r["redemarrage"]["jours"], now, 0)
            plus["redem_fait"] = o[0] if o and o[1] <= now else ""
            plus["redem_saute"] = None
        if "mondes" in blocs:
            o = self._occurrence_monde(r["mondes"], now)
            plus["monde_fait"] = o[0] if o else ""
        with self.verrou:
            self.state.set(CLE, r)
            if plus:
                self._noter(**plus)
            self._vide, self._vides = None, 0                 # le compte « personne ne joue » repart de maintenant
            self._arret_refus, self._refus_console = None, 0
        self._reconcilier()

    # ================================================================================================= version du serveur
    def _version_reglee(self):
        r = (self.installee() or {}).get("reglages")
        v = r.get("VERSION") if isinstance(r, dict) else None
        return v if isinstance(v, str) and v else "LATEST"

    def _version_actuelle(self):
        """La version que le serveur en marche annonce (« Paper 1.21.1 » -> « 1.21.1 »), ou None au moindre doute : plusieurs numéros
        (« 1.8.x-1.21.4 »), préversion, numéro invraisemblable."""
        e = self.hub.minecraft.etat or {}
        if not e.get("en_ligne") or e.get("noeud") != self.hub.node.name:
            return None
        v = e.get("version") or ""
        l = re.findall(r"[0-9]+(?:\.[0-9xX*]+)+", v)
        return l[0] if len(l) == 1 and RE_PLAUSIBLE.fullmatch(l[0]) and not re.search(r"snapshot|pre|rc|beta|alpha", v, re.I) else None

    def _risques(self, r):
        """Les fonctions allumées qui ajoutent des démarrages alors qu'un démarrage peut convertir le monde sans archive."""
        if self.installee() is None or RE_FIGEE.fullmatch(self._version_reglee()) or r["mondes"]["avant_demarrage"]:
            return set()
        return ({"redemarrage"} if r["redemarrage"]["actif"] else set()) | ({"reveil"} if r["arret_vide"]["actif"] and r["reveil"]["actif"] else set())

    def figer(self, version):
        v = self._version_actuelle()
        if v is None:
            raise ApiError(409, "La version en marche n'est pas connue avec certitude : choisis-la dans les réglages de l'app.", "version")
        if version != v:
            raise ApiError(409, "Le serveur est maintenant en version %s : relis la page." % v, "version")
        self.apps.configure(APP, {"VERSION": v})
        return "Version %s figée : le monde est archivé, puis le serveur redémarre avec ce réglage." % v

    # ================================================================================================= où est le serveur
    def installee(self):
        return self.apps._installed().get(APP)

    def tourne(self):
        return "running" in self.maitrise._etats(APP)

    def _local(self):
        i = self.installee()
        if not i:
            raise ApiError(409, "Cette fonction ne marche que pour un serveur Minecraft Java installé sur la tour elle-même.", "pas_local")
        return i

    def _conteneur(self):
        """L'identifiant du conteneur en marche (jamais un nom venu d'ailleurs que de `docker ps`)."""
        self._local()
        etats = self.maitrise._etats(APP)
        if "paused" in etats:
            raise ApiError(409, "Le serveur est suspendu : reprends-le d'abord.", "suspendue")
        if "running" not in etats:
            raise ApiError(409, "Le serveur est arrêté : démarre-le d'abord.", "arretee")
        # le conteneur du service « minecraft » du compose, pas un autre que quelqu'un aurait ajouté au même projet
        marche = {c.get("nom") for c in self.maitrise._conteneurs() if c.get("app") == APP and c.get("etat") == "running"
                  and re.fullmatch(r"ydz-minecraft-minecraft-\d{1,3}", str(c.get("nom") or ""))}
        for i, c in (self.apps.collector.ids or {}).items():
            if c.get("app") == APP and c.get("nom") in marche and re.fullmatch(r"[0-9a-f]{12,64}", i):
                return i
        raise ApiError(409, "Le conteneur du serveur vient de changer : réessaie dans quelques secondes.", "conteneur")

    def _occupee(self):
        l = getattr(self.apps.tasks, "locks", ())
        return "app:" + APP in l or "apps:maj" in l

    def fermee_par_horaire(self):
        h = self.maitrise.fiche(APP)["horaire"]
        return MA.fermeture(h, self.sys.now()) if h else None

    # ================================================================================================= console
    def console(self, commande, delai=15):
        """Envoie une commande de la liste fermée ; rend la réponse du serveur, nettoyée (texte hostile)."""
        if not RE_COMMANDE.fullmatch(commande):
            raise ApiError(400, "Commande non permise.", "commande")
        texte, ok, _ = MA.sortie_bornee(self.sys, ["docker", "exec", self._conteneur(), "rcon-cli", commande], delai, CONSOLE_OCTETS)
        texte = "\n".join(" ".join(RE_SALE.sub(" ", l).split()) for l in re.sub(r"\x1b\[[0-9;]*m|§.", "", texte).split("\n")).strip()[:4000]
        if not ok or "Failed to " in texte[:200]:
            raise ApiError(502, "La console du serveur ne répond pas : il démarre peut-être encore. Réessaie dans une minute.", "console")
        return texte

    def agir(self, b, client, exiger):
        """POST /api/jeux. `exiger(quoi)` lève l'erreur qui fait demander le code PIN. Rend la phrase à afficher."""
        a = champs(b, ACTIONS)
        if a in FORTES:
            exiger(FORTES[a])
        self.debit.compter(client)
        if a == "regler":
            self.regler(b)
            return "Réglage enregistré."
        self._local()
        if a == "monde_archiver":
            self.lancer_archive("main")
            return "Archive du monde lancée."
        if a == "figer":
            return self.figer(b.get("version"))
        self.debit_console.compter(client, "Dix commandes par minute au plus : attends un peu.")
        self.debit_total.compter("tous", "Trop de commandes d'un coup : attends une minute.")
        return getattr(self, "_a_" + a)(b)

    def _a_dire(self, b):
        r = self.console(commande_dire(nettoyer_message(b.get("texte"))))
        return "Personne n'est connecté : le message n'a été vu par personne." if "No player" in r else "Message affiché dans le jeu."

    def _a_joueurs(self, b):
        l = lire_liste(self.console("list"))
        if l is None:
            raise ApiError(502, "Le serveur a répondu autre chose que sa liste de joueurs.", "reponse")
        return "Personne n'est connecté." if not l[0] else "%d joueur%s sur %d : %s." % (
            l[0], "s" * (l[0] > 1), l[1], ", ".join(l[2][:30]) or "noms non donnés")

    def _a_sauver(self, b):
        self.debit_sauver.compter("tous", "Le monde vient d'être enregistré : attends une minute.")
        self.console("save-all")
        if self._etat()["save_off"] and not self._archive.locked():
            self._rallumer_enregistrement()
        return "Le serveur enregistre le monde."

    def _choix(self, b, table, quoi):
        v = b.get("valeur")
        if not isinstance(v, str) or v not in table:
            raise ApiError(400, "%s : %s." % (quoi, ", ".join(table)), "valeur")
        return table[v]

    def _a_heure(self, b):
        self.console("time set " + self._choix(b, HEURES, "Heure du jeu"))
        return "Heure du jeu changée."

    def _a_meteo(self, b):
        self.console("weather " + self._choix(b, METEOS, "Météo du jeu"))
        return "Météo du jeu changée."

    def _a_expulser(self, b):
        j = pseudo(b.get("joueur"))
        r = self.console("kick " + j)
        if "No player" in r:
            raise ApiError(409, "%s n'est pas connecté." % j, "absent")
        return "Joueur expulsé : %s.%s" % (j, "" if self.liste_blanche()["active"] else " Sans liste blanche, rien n'empêche son retour.")

    def _a_liste_ajouter(self, b):
        j = pseudo(b.get("joueur"))
        r = self.console("whitelist add " + j)
        if "does not exist" in r:
            raise ApiError(409, "Aucun compte Minecraft ne s'appelle %s." % j, "joueur_inconnu")
        return "%s était déjà dans la liste blanche." % j if "already" in r else "%s est dans la liste blanche." % j

    def _a_liste_retirer(self, b):
        j = pseudo(b.get("joueur"))
        r = self.console("whitelist remove " + j)
        if "not whitelisted" in r or "does not exist" in r:
            raise ApiError(409, "%s n'est pas dans la liste blanche." % j, "joueur_inconnu")
        return "%s n'est plus dans la liste blanche." % j

    def _a_liste_activer(self, b):
        if not _bool(b.get("actif")):
            raise ApiError(400, "« actif » : vrai ou faux.", "actif")
        if b["actif"] and not self.liste_blanche()["noms"]:
            raise ApiError(409, "La liste blanche est vide : ajoute d'abord un joueur, sinon personne ne pourrait entrer.", "liste_vide")
        self.console("whitelist on" if b["actif"] else "whitelist off")
        return "Liste blanche allumée : seuls ses joueurs entrent." if b["actif"] else "Liste blanche éteinte."

    # ================================================================================================= fichiers du serveur
    def _data(self):
        d = (self.installee() or {}).get("donnees")
        return d + "/data" if isinstance(d, str) and d.startswith("/") else None

    def _fichier(self, nom, maxi):
        """Un fichier du dossier du serveur, écrit par le conteneur : lecture bornée, jamais à travers un lien. None si illisible."""
        d = self._data()
        try:
            return self.sys.read("%s/%s" % (d, nom), None, maxi=maxi) if d else None
        except OSError:
            return None

    def liste_blanche(self):
        """{"active", "noms"}. server.properties contient aussi le mot de passe RCON : seule la ligne utile en est lue."""
        m = re.search(r"^white-list=(true|false)\s*$", self._fichier("server.properties", 200_000) or "", re.M)
        try:
            l = json.loads(self._fichier("whitelist.json", 500_000) or "[]")
        except (ValueError, RecursionError):
            l = []
        noms = {x["name"] for x in (l if isinstance(l, list) else [])[:1000] if isinstance(x, dict) and isinstance(x.get("name"), str)
                and RE_PSEUDO.fullmatch(x["name"])}
        return {"active": bool(m and m.group(1) == "true"), "noms": sorted(noms, key=str.lower)[:200]}

    # ================================================================================================= démarrer
    def demarrer(self, origine):
        """Démarre le serveur Minecraft Java, où qu'il soit, celui de la tour d'abord (raccourci Siri). Ne sait faire que ça."""
        inst = next((x for x in sorted(self.serveurs(), key=lambda x: not x["local"]) if x["id"] == APP), None)
        if inst is None:
            raise ApiError(409, "Aucun serveur Minecraft Java n'est installé.", "non_installee")
        if inst["etat"] in ("actif", "partiel"):
            return False
        if inst["etat"] == "suspendue":
            raise ApiError(409, "Le serveur Minecraft est suspendu : reprends-le depuis l'interface.", "suspendue")
        if inst["fermee"]:
            raise ApiError(409, "Le serveur Minecraft est fermé par son horaire.", "fermee")
        self.hub.agent(inst["noeud"], "POST", "/api/agent/apps/%s/demarrer" % APP, {})
        self.hub.activite.auto("Serveur Minecraft démarré %s" % origine, categorie="jeux_serveur")
        return True

    def demarrer_seul(self, origine, permis, compter=False, sans_heure=False):
        """1.0.71 (routines.py) : un démarrage que personne ne demande à l'instant (routine à heure fixe, automatisation). Mêmes gardes que
        le réveil et le redémarrage programmé : jamais pendant la fermeture de l'horaire, jamais une version qui peut convertir le monde sans
        archive avant, jamais un serveur que Justin a arrêté lui-même (`permis` : une routine automatique l'avait arrêté). `compter` : la cause
        vient de l'extérieur, le démarrage compte dans les réveils du jour (`sans_heure` : au jour près, sans dire quand). Rend la tâche, ou None
        s'il tourne déjà."""
        self._local()
        if self.maitrise.suspendue(APP):
            raise ApiError(409, "le serveur Minecraft est suspendu : reprends-le toi-même.", "suspendue")
        if self.tourne():
            return None
        if self.fermee_par_horaire() or self.maitrise.fermee(APP):
            raise ApiError(409, "le serveur Minecraft est fermé par son horaire.", "fermee")
        avant = self.reglages()["mondes"]["avant_demarrage"]
        if not RE_FIGEE.fullmatch(self._version_reglee()) and not avant:
            raise ApiError(409, "Minecraft est réglé sur %s : un démarrage automatique pourrait convertir le monde. Fige la version, ou allume « Archiver le "
                           "monde avant chaque démarrage automatique » (Serveurs de jeu)." % self._version_reglee(), "version")
        if not self._etat()["arret_auto"] and not permis:
            raise ApiError(409, "le serveur Minecraft a été arrêté à la main : la tour ne le rallume pas toute seule.", "arret_main")
        if compter:
            recents, now = self._reveils_recents(self._etat()), max(1, int(self.sys.now()))
            if len(recents) >= REVEILS_JOUR:
                raise ApiError(409, "le serveur Minecraft a déjà été réveillé %d fois en 24 heures : c'est le maximum." % REVEILS_JOUR, "reveils")
            self._noter(reveils=recents + [(now // 86400 + 1) * 86400 if sans_heure else now])      # avant de démarrer, comme _relever_demande

        def job(task):
            if "running" in self._etats_frais():
                return "Le serveur tourne déjà."
            if avant:
                self.archiver(task, "demar")
            self.apps._controler(task, APP, self.apps.catalog.get(APP))
            self.apps._monter(task, APP, "Le démarrage", "up", "-d", timeout=300)
            self.apps._refresh()
            self.hub.activite.auto("Serveur Minecraft démarré %s" % origine, categorie="jeux_serveur")
            return "Minecraft est démarré."
        return self.apps.tasks.start("app", "Démarrage de Minecraft (routine)", job, APP, "app:" + APP)

    # ================================================================================================= crochets d'apps.py
    def avant_commande(self, app_id, verbe):
        """Appelé par apps._dc avant CHAQUE commande Compose. Une commande qui arrête ou démarre Minecraft, et qui ne vient pas de l'arrêt
        automatique, efface la marque « arrêté par moi » et rend le port du jeu."""
        if app_id != APP or verbe not in ("up", "start", "restart", "unpause", "stop", "down") or getattr(self._interne, "oui", False):
            return
        with self.verrou:
            self._fermer_ecoute()
            self._depuis = None
            try:
                e = self._etat()
                if e["arret_auto"] or e["arret_prevu"] or e["reveil_t"]:
                    self._noter(arret_auto=None, arret_prevu=None, reveil_t=None)
            except Exception as ex:                           # noqa: BLE001 — disque plein : l'app démarre quand même
                print("ydzd : serveur de jeu, état non écrit : %r" % ex, flush=True)

    def avant_maj(self, task, app_id, sans_archive=False):
        """Appelé par apps._mettre_a_jour, avant le téléchargement. Lève ApiError : la mise à jour n'a pas lieu."""
        m = self.reglages()["mondes"]
        if app_id != APP or not (m["actif"] and m["avant_maj"]):
            return
        if sans_archive:
            task.log("Mise à jour demandée sans archive du monde.")
            self._noter(maj_refusee=None)
            return
        self._archiver_avant(task, "maj", "Mise à jour refusée")

    def avant_reglage(self, task, app_id, anciens, nouveaux, sans_archive=False):
        """Appelé par apps.configure avant d'écrire quoi que ce soit : changer VERSION ou TYPE peut convertir le monde ou le rendre
        illisible. Il est archivé d'abord, que les archives régulières soient allumées ou non. Lève ApiError : rien n'a changé."""
        defauts = {s.get("cle"): s.get("defaut") for s in (self.apps.catalog.get(APP) or {}).get("reglages", [])}
        neufs = {k: nouveaux.get(k) for k in ("VERSION", "TYPE") if nouveaux.get(k) != (anciens.get(k) or defauts.get(k))}
        if app_id != APP or not neufs:
            return
        if sans_archive:
            task.log("Changement de version ou de type demandé sans archive du monde.")
            self._noter(maj_refusee=None)
            return
        self._archiver_avant(task, "version", "Réglages refusés, rien n'a changé", neufs)

    def _archiver_avant(self, task, raison, refus, reglages=None):
        # « Tout mettre à jour » ne tient que son propre verrou : celui de l'app est pris le temps de l'archive
        verrou = contextlib.nullcontext() if getattr(task, "target", None) == APP else self.apps.tasks.tenir("app:" + APP)
        try:
            with verrou:
                task.log("Archive du monde %s…" % MO.RAISONS[raison])
                self.archiver(task, raison)
        except ApiError as ex:
            if ex.code == "monde_absent":                     # serveur neuf : rien à perdre
                task.log("Pas encore de monde : rien à archiver.")
                self._noter(maj_refusee=None)
                return
            texte = "%s : le monde n'a pas pu être archivé avant. %s" % (refus, ex.message)
            self._noter(maj_refusee={"t": int(self.sys.now()), "texte": texte, "reglages": reglages})
            raise ApiError(409, texte, "monde_archive") from None
        self._noter(maj_refusee=None)

    # ================================================================================================= relevé de joueurs
    def releve(self, res):
        """Après chaque relevé de minecraft.py (une minute)."""
        ligne = bool(res and res.get("en_ligne") and res.get("noeud") == self.hub.node.name)
        if self.maitrise.heure_sure():                        # sinon le temps irait à une date qui n'existe pas
            self.temps.noter(res["noms"] if ligne else [])    # serveur de la tour seulement : un autre Pi pourrait annoncer n'importe quels noms
        mono = self.sys.monotonic()
        with self.verrou:
            troue = self._releve is not None and mono - self._releve > RELEVE_VIEUX_S
            self._releve = mono
            vide = ligne and self.hub.minecraft.lisible and res.get("joueurs") == 0 and not res.get("noms")
            self._vide = (self._vide if self._vide is not None and not troue else mono) if vide else None
            self._vides = (0 if troue else self._vides) + 1 if vide else 0
            if self._joueurs():
                self._arret_refus, self._refus_console = None, 0
                e = self._etat()
                if e["rien"] or e["reveil_t"]:                # quelqu'un joue : les réveils ne sont plus « pour rien »
                    self._noter(rien=0, reveil_t=None)

    def _joueurs(self):
        """Joueurs connectés au serveur de la tour d'après un relevé récent, ou None si on ne sait pas."""
        e = self.hub.minecraft.etat
        if not e or not e.get("en_ligne") or e.get("noeud") != self.hub.node.name or self._releve is None \
                or self.sys.monotonic() - self._releve > RELEVE_VIEUX_S:
            return None
        return e.get("joueurs") or len(e.get("noms") or []) or (0 if self.hub.minecraft.lisible else None)

    # ================================================================================================= boucle
    def tick(self):
        """Boucle du hub (2 s). Ne lève jamais, n'attend jamais : les commandes partent dans une tâche ou un fil."""
        try:
            self.temps.sauver()
            if self.installee() is None:
                with self.verrou:
                    self._fermer_ecoute()
                self._veiller_plantage()
                return
            mono = self.sys.monotonic()
            if self._tour is not None and mono - self._tour < 4:
                return
            self._tour = mono
            r = self.reglages()
            self._depuis = (self._depuis if self._depuis is not None else mono) if self.tourne() else None
            self._reconcilier(r)
            self._relever_demande(r)
            self._juger_reveil()
            self._reparer()
            self._suivre_refus(r)
            self._suivre_echeance(r)
            if not self._occupee():
                self._arret_vide(r)
                if self.maitrise.heure_sure():
                    self._redemarrage(r)
                    self._archive_programmee(r["mondes"])
            self._lenteur(r["alertes"]["lenteur"])
            self._veiller_plantage()
        except Exception as ex:                               # noqa: BLE001
            print("ydzd : serveurs de jeu : %r" % ex, flush=True)

    def _fond(self, nom, fn):
        """Une commande courte hors de la boucle, une à la fois par `nom`."""
        def lancer():
            try:
                fn()
            except ApiError as ex:
                print("ydzd : serveur de jeu, %s : %s" % (nom, ex.message), flush=True)
            except Exception as ex:                           # noqa: BLE001
                print("ydzd : serveur de jeu, %s : %r" % (nom, ex), flush=True)
        if not self.reel:
            return lancer()
        f = self._fils.get(nom)
        if f is None or not f.is_alive():
            self._fils[nom] = threading.Thread(target=lancer, name="ydz-jeu-" + nom, daemon=True)
            self._fils[nom].start()

    def arreter(self):
        """Arrêt du démon : le port est rendu, le temps de jeu écrit."""
        with self.verrou:
            self._fermer_ecoute()
        self.temps.sauver(force=True)

    # ------------------------------------------------------------------------------------------------- arrêt quand c'est vide
    def _arret_vide(self, regl):
        r, mono = regl["arret_vide"], self.sys.monotonic()
        if not r["actif"] or self._vide is None or self._vides < 3 or mono - self._vide < r["minutes"] * 60 or self._joueurs() != 0 or not self.tourne() \
                or self.maitrise.suspendue(APP) or (self._arret_essai is not None and mono - self._arret_essai < (REESSAI_S if self._refus_console < CONSOLE_ESSAIS else CONSOLE_CALME_S)):
            return
        if "reveil" in self._risques(regl):                   # VERSION remise sur LATEST depuis : un réveil pourrait convertir le monde
            return
        self._arret_essai = mono
        minutes = r["minutes"]

        def refus(texte, vide=False):
            if vide:
                self._vide, self._vides = None, 0
            self._arret_refus = texte
            return texte

        def job(task):
            try:
                brut = self.pinger("127.0.0.1", MC.PORT)
            except Exception:                                 # noqa: BLE001
                return refus("Le serveur ne répond pas : dans le doute, il n'est pas arrêté.")
            n = MC.resume(brut)
            if n["joueurs"] or n["noms"]:
                self._vide, self._vides = None, 0
                return "Quelqu'un vient d'arriver : le serveur reste allumé."
            if not MC.compte_lisible(brut):
                return refus("Le serveur ne dit pas combien de joueurs sont là : dans le doute, il n'est pas arrêté.", True)
            try:
                l = lire_liste(self.console("list"))          # une autre source que le statut réseau
            except ApiError:
                l = None
            if l is None or l[0] or l[2]:
                self._refus_console += 1
            if l is None:
                return refus("La console n'a pas confirmé que personne ne joue : dans le doute, le serveur n'est pas arrêté.")
            if l[0] or l[2]:
                return refus("La console annonce quelqu'un, alors que le statut du serveur dit que personne ne joue : dans le doute, il n'est pas arrêté.", True)
            t = max(1, int(self.sys.now()))
            self._noter(arret_prevu=t)                        # avant la commande : un démon tué ici retrouve la marque à son retour
            self._interne.oui = True
            try:
                self.apps._step(task, self.apps._dc(APP, "stop", timeout=300), "L'arrêt")
                self._marquer(t)
            finally:
                self._interne.oui = False
                self._marque_a = self.sys.monotonic()
            self.apps._refresh()
            self._vide, self._vides, self._arret_refus, self._refus_console = None, 0, None, 0
            self.hub.activite.auto("Serveur Minecraft arrêté : personne n'y jouait depuis %d minutes" % minutes, categorie="jeux_serveur")
            return "Personne ne jouait : le serveur est arrêté."
        self.apps.tasks.start("app", "Arrêt de Minecraft (personne ne joue)", job, APP, "app:" + APP)

    def _arret_empeche(self, r):
        """Pourquoi l'arrêt automatique, allumé, ne peut pas agir en ce moment. None : rien ne l'empêche, ou il n'a rien à faire."""
        if not r["arret_vide"]["actif"] or not self.tourne() or self.maitrise.suspendue(APP):
            return None
        if "reveil" in self._risques(r):
            return "Minecraft est réglé sur %s : l'arrêt automatique attend, car le réveil qui suivrait pourrait convertir le monde. Fige la version." % self._version_reglee()
        e, mono = self.hub.minecraft.etat, self.sys.monotonic()
        if self._depuis is not None and mono - self._depuis >= JEUNE_S and self._joueurs() is None:      # le temps qu'il démarre
            if e and e.get("en_ligne") and e.get("noeud") == self.hub.node.name:
                return "Le serveur ne dit pas combien de joueurs sont là : dans le doute, il n'est pas arrêté."
            return "Le serveur ne répond pas quand la tour lui demande combien de joueurs sont là (« enable-status » éteint ?) : dans le doute, il n'est pas arrêté."
        return self._arret_refus

    def _suivre_refus(self, r):
        """Un arrêt automatique qui n'agit jamais doit se voir : la page le dit tout de suite, une alerte douce après 24 heures de suite."""
        e, texte = self._etat(), self._arret_empeche(r)
        if texte is None:
            fini = not r["arret_vide"]["actif"] or not self.tourne() or self._joueurs()      # ce n'est plus, ou pas, un empêchement
            if fini and (e["refus_t"] or e["refus_dit"]):
                self._noter(refus_t=None, refus_dit=False)
            return
        now = max(1, int(self.sys.now()))
        if not e["refus_t"] or e["refus_t"] > now:
            self._noter(refus_t=now)
        elif not e["refus_dit"] and now - e["refus_t"] >= REFUS_ALERTE_S and self.maitrise.heure_sure():
            self._noter(refus_dit=True)
            self.hub.alerte("jeux_serveur", "info", "L'arrêt automatique de Minecraft est allumé, mais il ne peut pas agir depuis 24 heures. %s" % texte, app=APP)

    def _marquer(self, t):
        """« Arrêté par moi » : la pause du réveil, plus longue après des réveils pour rien, commence ici."""
        with self.verrou:
            self._marque_a = self.sys.monotonic()
            pause = PAUSES_S[min(self._etat()["rien"], len(PAUSES_S) - 1)]
            self._noter(arret_auto=t, arret_prevu=None, pause_fin=int(self.sys.now()) + pause if pause else None)

    # ------------------------------------------------------------------------------------------------- réveil par connexion
    def _fermer_ecoute(self):
        """(sous self.verrou) Rend le port. Au retour, il est libre."""
        e, self.ecoute = self.ecoute, None
        if e is not None:
            e.fermer()

    def _reconcilier(self, r=None):
        """L'écoute suit l'état : ouverte seulement si le réveil ET l'arrêt automatique sont allumés, si la tour a elle-même arrêté le
        serveur, si rien n'est en cours et si l'horaire ne le tient pas fermé."""
        r = r or self.reglages()
        with self.verrou:
            e, etats = self._etat(), self.maitrise._etats(APP)
            marque = e["arret_auto"]
            # `_refresh` demande un « docker ps » au prochain tour, il ne le fait pas : d'ici là, l'état dit encore « en marche »
            frais = self._marque_a is None or self.apps.collector._t_dock > self._marque_a
            if marque and frais and self.maitrise.tourne(APP) and not self._occupee():      # démarré ailleurs que dans YDZ
                self._noter(arret_auto=None)
                marque = None
            if e["arret_prevu"] and not marque and frais and etats and not self._occupee():
                if not self.maitrise.tourne(APP):             # le démon est mort pendant l'arrêt, qui a bien eu lieu
                    self._marquer(e["arret_prevu"])
                    marque = e["arret_prevu"]
                elif abs(self.sys.now() - e["arret_prevu"]) > 600:
                    self._noter(arret_prevu=None)
            # « created » : un autre outil prépare le conteneur, Docker va avoir besoin du port
            voulue = bool(marque and frais and self.ecouter and r["reveil"]["actif"] and r["arret_vide"]["actif"] and etats and set(etats) <= {"exited", "dead"}
                          and not self._occupee() and not self._risques(r) & {"reveil"} and not self.fermee_par_horaire())
            if not voulue:
                self._fermer_ecoute()
                self.ecoute_erreur = None
                return
            if self.ecoute is not None and self.ecoute.vivante():
                return
            mono = self.sys.monotonic()
            if self._ecoute_essai is not None and mono - self._ecoute_essai < 30:
                return
            self._fermer_ecoute()
            try:
                self.ecoute, self.ecoute_erreur, self._ecoute_essai = RJ.Ecoute(self.port_jeu, self._decider, hotes=self.hotes), None, None
                self.ecoute.accepter = self._accepter
            except OSError:
                self._ecoute_essai = mono
                self.ecoute_erreur = "Le port %d est pris par un autre programme : le réveil par connexion ne marche pas." % self.port_jeu

    def _accepter(self, ip, locale=None, portee=0):
        """(fil de l'écoute) La maison et Tailscale ; Internet seulement si Justin l'a voulu. Interfaces ou Tailscale illisibles : Internet."""
        if self.reglages()["reveil"]["internet"]:
            return True
        mono = self.sys.monotonic()
        if self._reseau is None or not 0 <= mono - self._reseau[0] < 10:
            self._reseau = (mono, RJ.reseaux(self.sys.read("/proc/net/route", ""), self.sys.read("/proc/net/if_inet6", "")))
        st = getattr(self.hub.acces, "st", None)
        ts = st.get("ip") if isinstance(st, dict) and st.get("etat") == "Running" else None
        return RJ.maison(ip, locale, portee, self._reseau[1], ts)

    def _reveils_recents(self, e):
        now = self.sys.now()
        return [x for x in e["reveils"] if abs(now - x) < 86400]

    def _pause_fin(self, e):
        """Quand la pause se termine, ou None. Une date impossible (horloge qui a reculé) est ignorée."""
        reste = (e["pause_fin"] or 0) - self.sys.now()
        return e["pause_fin"] if 0 < reste <= PAUSES_S[-1] else None

    def _decider(self, nom):
        """(fil de l'écoute) Un joueur frappe à la porte : la phrase à lui montrer. Ne démarre rien : note la demande. La phrase est la
        même pour tous : sinon elle dirait à un inconnu quels pseudos sont dans la liste blanche."""
        r, e = self.reglages()["reveil"], self._etat()
        if (not r["liste_blanche"] or nom.lower() in {x.lower() for x in self.liste_blanche()["noms"]}) \
                and len(self._reveils_recents(e)) < REVEILS_JOUR and not self._pause_fin(e):
            self._demande = nom
        return PHRASE_VEILLE

    def _relever_demande(self, r):
        t = self.sys.monotonic()
        if self._reveille is not None and t - self._reveille >= 60 and not self._occupee():
            self._reveille = None                             # l'app est tombée aussitôt : dit une fois
            if not self.maitrise.tourne(APP):
                self._reveil_rate("regarde son journal.")
        nom, self._demande = self._demande, None
        e = self._etat()
        if nom is None or not e["arret_auto"] or self._occupee() or not (r["reveil"]["actif"] and r["arret_vide"]["actif"]):
            return
        recents = self._reveils_recents(e)
        if len(recents) >= REVEILS_JOUR:
            return
        now = max(1, int(self.sys.now()))
        self._noter(reveils=recents + [now])                  # avant de démarrer : un disque plein empêche le réveil, pas le compte
        if len(recents) + 1 == REVEILS_JOUR:
            self.hub.alerte("jeux_serveur", "info", "Le serveur Minecraft a été réveillé %d fois en 24 heures : c'est le maximum. La prochaine fois, "
                            "démarre-le toi-même depuis YDZ." % REVEILS_JOUR, app=APP)

        def job(task):
            try:
                if "running" in self._etats_frais():
                    return "Le serveur tourne déjà."
                if r["mondes"]["avant_demarrage"]:
                    self.archiver(task, "demar")
                self.apps._controler(task, APP, self.apps.catalog.get(APP))
                self.apps._monter(task, APP, "Le démarrage", "up", "-d", timeout=300)
            except ApiError as ex:
                self._reveil_rate(ex.message)
                raise
            self.apps._refresh()
            self._noter(reveil_t=max(1, int(self.sys.now())))
            self._reveille = self.sys.monotonic()
            self.hub.activite.auto("Serveur Minecraft démarré par la connexion de %s (pseudo non vérifié)" % nom, categorie="jeux_serveur")
            return "Minecraft est réveillé."
        self.apps.tasks.start("app", "Réveil de Minecraft", job, APP, "app:" + APP)

    def _juger_reveil(self):
        """Dix minutes après un réveil : quelqu'un est-il venu ? `releve` efface la question dès qu'un joueur est vu."""
        e = self._etat()
        if not e["reveil_t"] or abs(self.sys.now() - e["reveil_t"]) < REVEIL_JUGE_S:
            return
        self._noter(reveil_t=None, rien=e["rien"] + 1)
        if e["rien"] + 1 == RIEN_ALERTE:
            self.hub.alerte("jeux_serveur", "info", "Le serveur Minecraft a été réveillé %d fois de suite sans que personne n'entre. Les pauses entre deux "
                            "réveils s'allongent. Si ça continue, éteins « Une connexion le réveille »." % RIEN_ALERTE, app=APP)

    def _reveil_rate(self, raison):
        self.hub.alerte("jeux_serveur", "warn", "Quelqu'un a voulu jouer, mais le serveur Minecraft n'a pas pu démarrer : %s" % raison, app=APP)

    # ------------------------------------------------------------------------------------------------- redémarrage programmé
    @staticmethod
    def _occurrence(heure, jours, now, marge):
        """(clé, instant) de l'échéance la plus récente qui commence au plus dans `marge` secondes, ou None."""
        j0 = datetime.date.fromtimestamp(now)
        for k in range(1, -9, -1):
            j = j0 + datetime.timedelta(days=k)
            if MA.JOURS[j.weekday()] in jours:
                t = int(MA._instant(j, heure))
                if t - marge <= now:
                    return "%sT%s" % (j.isoformat(), heure), t
        return None

    def prochain(self, heure, jours):
        now = self.sys.now()
        j0 = datetime.date.fromtimestamp(now)
        for k in range(0, 9):
            j = j0 + datetime.timedelta(days=k)
            if MA.JOURS[j.weekday()] in jours and MA._instant(j, heure) > now:
                return int(MA._instant(j, heure))
        return None

    def _sauter(self, cle, raison):
        texte = "Redémarrage prévu de Minecraft sauté : %s" % raison
        self._noter(redem_fait=cle, redem_saute={"t": int(self.sys.now()), "texte": texte})
        self.hub.activite.auto(texte, categorie="jeux_serveur")
        return texte

    def _suivre_echeance(self, regl):
        """L'heure passe pendant que l'app est occupée, ou que l'horloge n'est pas sûre : le redémarrage n'a pas lieu, et c'est dit."""
        r, now = regl["redemarrage"], self.sys.now()
        o = self._occurrence(r["heure"], r["jours"], now, ANNONCES[0]) if r["actif"] and self.tourne() else None
        fait = self._etat()["redem_fait"]
        if o and now - o[1] <= RETARD_REDEM_S and o[0] != fait:
            if not self.maitrise.heure_sure():
                self._manque = (o[0], "l'heure de la tour n'était pas sûre.")
            elif self._occupee():
                self._manque = (o[0], "une autre opération sur les apps était en cours à ce moment-là.")
        elif self._manque:
            cle, raison = self._manque
            self._manque = None
            if o and o[0] == cle != fait:
                self._sauter(cle, raison)

    def _annoncer(self, a, etape, t):
        """(hors de la boucle) Une annonce ne compte que si la console l'a prise. La liste est lue AVANT : qui y est a pu la lire."""
        l = lire_liste(self.console("list"))
        minutes = max(1, int(round((t - self.sys.now()) / 60)))
        self.console(commande_dire("Le serveur redémarre dans %d minute%s. Le monde sera enregistré." % (minutes, "s" * (minutes > 1))))
        a["prevenus"] = set(l[2]) if l else set()
        a["faites"].add(etape)

    def _redemarrage(self, regl):
        r, now, mono = regl["redemarrage"], self.sys.now(), self.sys.monotonic()
        o = self._occurrence(r["heure"], r["jours"], now, ANNONCES[0]) if r["actif"] else None
        if not o or now - o[1] > RETARD_REDEM_S or not self.tourne() or self._etat()["redem_fait"] == o[0]:
            return
        cle, t = o
        if self._annonces.get("cle") != cle:
            self._annonces = {"cle": cle, "faites": set(), "essai": None, "prevenus": set()}
        a = self._annonces
        if "redemarrage" in self._risques(regl):
            return self._sauter(cle, "Minecraft est réglé sur %s, et un démarrage pourrait convertir le monde." % self._version_reglee())
        if self._depuis is None or mono - self._depuis + (t - now) < JEUNE_S:
            return self._sauter(cle, "le serveur ou la tour vient de démarrer (moins de 15 minutes avant).")
        if now < t:
            etape = ANNONCES[1] if t - now <= ANNONCES[1] else ANNONCES[0]
            if etape not in a["faites"] and (a["essai"] is None or mono - a["essai"] >= 15):
                a["essai"] = mono
                self._fond("annonce", lambda: self._annoncer(a, etape, t))
            return
        if a["faites"] != set(ANNONCES):
            return self._sauter(cle, "les annonces dans le jeu n'ont pas pu être faites.")

        def job(task):
            if "running" not in self._etats_frais():          # arrêté à la main à l'instant : « restart » le rallumerait
                return "Le serveur est arrêté : il le reste."
            if regl["mondes"]["avant_demarrage"]:
                try:
                    self.archiver(task, "demar")
                except ApiError as ex:
                    return self._sauter(cle, "le monde n'a pas pu être archivé avant. %s" % ex.message)
            try:
                l = lire_liste(self.console("list"))
            except ApiError:
                l = None
            if l is None or l[0] and (l[0] != len(l[2]) or not set(l[2]) <= a["prevenus"]):
                return self._sauter(cle, "la console ne répond pas." if l is None else "quelqu'un est arrivé après la dernière annonce.")
            try:
                self.console("save-all flush", 120)
            except ApiError as ex:                            # docker l'enregistre aussi en s'arrêtant
                task.log(ex.message)
            self.apps._controler(task, APP, self.apps.catalog.get(APP))
            self.apps._monter(task, APP, "Le redémarrage", "restart", timeout=300)
            self.apps._refresh()
            self._noter(redem_saute=None)
            self.hub.activite.auto("Redémarrage programmé de Minecraft", categorie="jeux_serveur")
            return "Minecraft a redémarré, comme prévu."
        self.apps.tasks.start("app", "Redémarrage programmé de Minecraft", job, APP, "app:" + APP)
        self._noter(redem_fait=cle)

    # ================================================================================================= archives des mondes
    @property
    def dossier_mondes(self):
        return "%s/%s" % (MO.DOSSIER, APP)

    def _ranger(self):
        """Au démarrage du démon : une archive restée en plan (coupure de courant) est retirée."""
        if self.reel:
            MO.nettoyer(self.dossier_mondes)

    def _occurrence_monde(self, m, now):
        return self._occurrence(m["heure"], MA.JOURS if m["frequence"] == "jour" else (m["jour"],), now, 0)

    def _archive_programmee(self, m):
        now = self.sys.now()
        o = self._occurrence_monde(m, now) if m["actif"] else None
        if not o or self._etat()["monde_fait"] == o[0]:
            return
        if now - o[1] <= RETARD_MONDE_S:                      # tour éteinte plus longtemps que ça : échéance sautée
            self.lancer_archive("auto")
        self._noter(monde_fait=o[0])                          # un seul essai par échéance

    def lancer_archive(self, raison):
        self._local()

        def job(task):
            return self.archiver(task, raison)
        return self.apps.tasks.start("app", "Archive du monde Minecraft", job, APP, "app:" + APP)

    def archiver(self, task, raison):
        """Dans une tâche (qui tient déjà le verrou de l'app : ni arrêt, ni mise à jour pendant ce temps)."""
        if not self._archive.acquire(blocking=False):
            raise ApiError(409, "Une archive est déjà en cours.", "occupe")
        try:
            nom, octets, p, effacees = self._archiver(task, raison)
        except Exception as ex:
            texte = (ex.message if isinstance(ex, ApiError) else "Erreur inattendue.") + self._suite_save_off()
            if not isinstance(ex, ApiError):
                print("ydzd : archive du monde : %r" % ex, flush=True)
            self._noter(derniere={"t": int(self.sys.now()), "ok": False, "texte": texte})
            if raison != "main":                              # demandée à la main : l'erreur est déjà sous les yeux
                self.hub.alerte("jeux_monde", "warn", "Le monde Minecraft n'a pas été archivé : %s" % texte, app=APP)
            if isinstance(ex, ApiError):
                raise ApiError(ex.status, texte, ex.code, **ex.extra) from None
            raise ApiError(500, "L'archive du monde a échoué.%s" % self._suite_save_off(), "monde") from None
        finally:
            self._archive.release()
        from .disque import octets_fr
        suite = self._suite_save_off()
        texte = "Monde archivé (%s).%s" % (octets_fr(octets), suite)
        self._noter(derniere={"t": int(self.sys.now()), "ok": not suite, "texte": texte})
        if p.ignores:
            task.log("%d élément(s) non ordinaire(s) (liens…) laissé(s) de côté." % p.ignores)
        if effacees:
            task.log("Ancienne(s) archive(s) retirée(s) : %d." % len(effacees))
        self.hub.activite.auto("Monde Minecraft archivé (%s)" % MO.RAISONS[raison], categorie="jeux_monde")
        return texte

    def _etats_frais(self):
        """L'état des conteneurs demandé à Docker maintenant : le dernier relevé peut dater d'avant un démarrage."""
        r = self.sys.run(["docker", "ps", "-a", "--no-trunc", "--format", "{{json .}}"], timeout=15)
        if not r.ok:
            raise ApiError(503, "Docker ne répond pas : rien n'a été fait.", "docker")
        l = ME.parse_docker_ps(r.out)
        self.apps.collector._slow["docker"] = {"dispo": True, "conteneurs": l}
        self.apps.collector.ids = ME.ids_docker(r.out)
        return [c["etat"] for c in l if c["app"] == APP]

    def _archiver(self, task, raison):
        from .disque import octets_fr, reserve_configuree
        self._local()
        etats = self._etats_frais()
        if "paused" in etats:
            raise ApiError(409, "Le serveur est suspendu : reprends-le d'abord, pour qu'il enregistre le monde.", "suspendue")
        if "restarting" in etats:
            raise ApiError(409, "Le serveur redémarre sans arrêt : son monde n'est peut-être pas complet.", "boucle")
        data, monde = self._data(), MO.nom_monde(self._fichier("server.properties", 200_000))
        p = MO.estimer(data, monde)
        reserve = reserve_configuree(self.state)

        def libre():
            v = self.sys.statvfs("/var/lib/ydz")
            return v[1] if v else None
        dispo, besoin = libre(), p.octets + reserve          # la place du monde NON compressé : c'est le pire cas
        if dispo is None or dispo < besoin:
            raise ApiError(507, "Pas assez de place : le monde fait %s, il faut garder %s libres, et il reste %s. Rien n'a été fait."
                           % (octets_fr(p.octets), octets_fr(reserve), octets_fr(dispo or 0)), "place", besoin=besoin, libre=dispo)
        task.log("Monde de %s, %d fichiers." % (octets_fr(p.octets), p.n))
        horo = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.sys.now()))
        en_marche = "running" in etats
        self._doucement()
        try:
            if en_marche:
                self._noter(save_off=True)
                self.console("save-off")
                self.console("save-all flush", 120)
            nom, octets, p = MO.archiver(data, monde, self.dossier_mondes, raison, horo, lambda: (libre() or 0) > reserve)
        finally:
            if en_marche:
                self._rallumer_enregistrement()
        return nom, octets, p, MO.tourner(self.dossier_mondes, self.reglages()["mondes"]["garder"], nom)

    def _doucement(self):
        """Le fil de la tâche passe en basse priorité : le jeu et l'écran d'abord."""
        if self.reel:
            try:
                import os
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)
            except OSError:
                pass

    def _suite_save_off(self):
        return " Attention : l'enregistrement automatique du serveur n'a pas pu être remis, la tour réessaie." if self._etat()["save_off"] else ""

    def _rallumer_enregistrement(self):
        """save-on, CONFIRMÉ par la réponse du serveur. Ne lève jamais : en cas d'échec, la marque reste et la boucle réessaie (_reparer)."""
        self._save_on[1] = self.sys.monotonic()
        for k in range(3):
            if k:
                self.sys.sleep(2)
            try:
                if RE_SAVE_ON.search(self.console("save-on")):
                    if self._save_on[0] >= len(SAVE_ON_S) - 1:
                        self.hub.activite.auto("Enregistrement automatique de Minecraft remis", categorie="jeux_monde")
                    self._noter(save_off=False)
                    self._save_on = [0, None]
                    return True
            except ApiError as ex:
                if ex.code == "arretee":                      # au prochain démarrage, le serveur enregistre de nouveau de lui-même
                    self._noter(save_off=False)
                    return True
                if ex.code == "conteneur":
                    break
            except Exception:                                 # noqa: BLE001
                pass
        self._save_on[0] += 1
        if self._save_on[0] == len(SAVE_ON_S) - 1:
            self.hub.alerte("jeux_monde", "crit", "Le serveur Minecraft n'enregistre plus le monde tout seul : après une archive, la tour n'a pas pu remettre "
                            "l'enregistrement automatique. Redémarre le serveur : il enregistre en s'arrêtant, puis tout redevient normal.", app=APP)
        return False

    def _reparer(self):
        """« save-off » sans « save-on » confirmé (démon tué pendant une archive, console muette) : essais de plus en plus espacés."""
        if not self._etat()["save_off"]:
            self._save_on = [0, None]
            return
        if self._occupee() or self._archive.locked():
            return
        if not self.maitrise.tourne(APP) and self.maitrise._etats(APP):
            self._noter(save_off=False)                       # arrêté : ce réglage ne survit pas à un redémarrage du serveur
        elif self.tourne():
            n, dernier = self._save_on
            if dernier is None or self.sys.monotonic() - dernier >= SAVE_ON_S[min(n, len(SAVE_ON_S)) - 1 if n else 0]:
                self._fond("save-on", self._rallumer_enregistrement)

    # ================================================================================================= lenteur, plantage
    def _lenteur(self, actif):
        mono = self.sys.monotonic()
        if not actif or not self._joueurs() or not self.tourne() or (self._lent_lu is not None and mono - self._lent_lu < LENTEUR_PAS_S) \
                or (self._lent_dit is not None and mono - self._lent_dit < LENTEUR_ALERTE_S):
            return
        self._lent_lu = mono

        def lire():
            cmd = self.apps.commande(APP, "logs", "--no-color", "--timestamps", "--since", "5m", "--tail", "400")
            l = retards(MA.sortie_bornee(self.sys, cmd, 20, 200_000)[0])
            if len(l) >= LENTEUR_N or any(x >= LENTEUR_MS for x in l):
                self._lent_dit = self.sys.monotonic()
                self.hub.alerte("jeux_lenteur", "info", "Le serveur Minecraft n'arrive plus à suivre (%d retard%s en 5 minutes, jusqu'à %s s). "
                                "Moins de distance d'affichage ou moins de machines l'aiderait." % (len(l), "s" * (len(l) > 1),
                                                                                                    ("%.1f" % (max(l) / 1000)).replace(".", ",")), app=APP)
        self._fond("lenteur", lire)

    def _veiller_plantage(self):
        """Redémarrages tout seuls des serveurs de jeu de la tour, comptés par les mesures de la 1.0.67 (aucune commande de plus)."""
        mono = self.sys.monotonic()
        if self._plante_lu is not None and mono - self._plante_lu < PLANTAGE_PAS_S:
            return
        self._plante_lu = mono
        redem = self.maitrise.mesures.redem
        for app in SERVEURS:
            n = sum(v.get(app, 0) for v in list(redem.values()))
            avant = self._plantes.get("n:" + app)
            self._plantes["n:" + app] = n
            if avant is not None and n > avant:
                self.plantage(self.hub.node.name, app, "redemarre")

    def plantage(self, noeud, app_id, genre):
        """Vrai si l'alerte dédiée s'en charge : l'appelant n'envoie alors pas la sienne (« Application en panne », « Suivi des apps »).
        Option éteinte, ou pas un serveur de jeu : faux, et tout reste comme avant."""
        if app_id not in SERVEURS or not self.reglages()["alertes"]["plantage"]:
            return False
        cle, mono = "%s:%s:%s" % (noeud, app_id, "boucle" if genre == "boucle" else "un"), self.sys.monotonic()
        d = self._plantes.get(cle)
        if d is not None and mono - d < (BOUCLE_CALME_S if genre == "boucle" else PLANTAGE_CALME_S):
            return True
        self._plantes[cle] = mono
        nom = self.apps.catalog.get(app_id, {}).get("nom", app_id) + ("" if noeud == self.hub.node.name else " (%s)" % self.hub.aff(noeud))
        texte = {"boucle": "%s redémarre en boucle : 3 redémarrages en 10 minutes. Regarde son journal, ou arrête-le.",
                 "redemarre": "%s a planté, puis a redémarré tout seul. Son journal dit peut-être pourquoi.",
                 "arret": "%s s'est arrêté tout seul. Son journal dit peut-être pourquoi."}[genre] % nom
        self.hub.alerte("jeux_serveur", "warn", texte, app=app_id)
        return True

    # ================================================================================================= lecture
    def _adresses(self, noeud, app_id):
        """Les adresses à donner, dans l'ordre : maison (nombre, puis nom), Tailscale (la tour seulement), Internet (celle que Justin a écrite)."""
        genre, port, _ = SERVEURS[app_id]
        suite = "" if genre == "java" else ":%d" % port
        out = []

        def ajouter(quoi, v):
            if isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,120}", v):
                out.append({"genre": quoi, "adresse": v + suite})
        for v in (noeud.get("ip"), noeud.get("adresse")):
            try:
                ip = ipaddress.ip_address(str(v))
            except ValueError:
                continue
            if ip.version == 4 and not ip.is_loopback and not ip.is_unspecified:
                ajouter("maison", str(ip))
                break
        ajouter("nom", str(noeud.get("nom") or "") + ".local")
        if noeud.get("nom") == self.hub.node.name:
            st = self.hub.acces.st if isinstance(getattr(self.hub.acces, "st", None), dict) else {}
            if st.get("etat") == "Running":
                ajouter("tailscale", st.get("ip"))
        pub = (self.state.get("visiteur_adresses") or {}).get(app_id)
        if isinstance(pub, str) and re.fullmatch(r"[A-Za-z0-9.-]{1,80}(?::\d{1,5})?", pub):
            out.append({"genre": "internet", "adresse": pub})
        return out

    def serveurs(self, noeuds=None):
        out, mc = [], self.hub.minecraft.etat or {}
        for n in noeuds if noeuds is not None else self.hub.nodes(self.hub.node.status()):
            if not n.get("en_ligne"):
                continue
            vus = set()
            for a in n["apps"][:200] if isinstance(n.get("apps"), list) else []:      # un autre Pi peut envoyer n'importe quoi
                i = a.get("id") if isinstance(a, dict) else None
                if not isinstance(i, str) or i not in SERVEURS or i in vus:
                    continue
                vus.add(i)
                app = self.apps.catalog.get(i) or {}
                genre, port, proto = SERVEURS[i]
                local = n["nom"] == self.hub.node.name
                h = a["maitrise"].get("horaire") if isinstance(a.get("maitrise"), dict) else None
                h = h if isinstance(h, dict) else {}
                r = a.get("reglages") if isinstance(a.get("reglages"), dict) else {}
                x = {"id": i, "nom": app.get("nom", i), "icone": app.get("icone"), "genre": genre, "noeud": n["nom"], "local": local,
                     "etat": a.get("etat") if a.get("etat") in ("actif", "arrete", "partiel", "erreur", "suspendue") else "erreur", "port": port,
                     "proto": proto, "fermee": h.get("fermee") is True or bool(local and i == APP and self.fermee_par_horaire()),
                     "adresses": self._adresses(n, i), "type": TYPES_SERVEUR.get(str(r.get("TYPE") or "VANILLA")[:20]) if i == APP else None,
                     "version": None, "en_ligne": None, "joueurs": None, "max": None, "noms": [], "motd": None}
                if i == APP and mc.get("noeud") == n["nom"]:
                    x.update({k: mc.get(k) for k in ("version", "en_ligne", "joueurs", "max", "noms", "motd")})
                out.append(x)
        return out

    def status(self):
        """GET /api/jeux."""
        e, r, local = self._etat(), self.reglages(), self.installee() is not None
        v, refus = self._version_reglee(), self._arret_empeche(r) if local else None
        m, d = r["mondes"], r["redemarrage"]
        noeuds = self.hub.nodes(self.hub.node.status())
        return {"serveurs": self.serveurs(noeuds), "revision": (self.etat(noeuds) or {}).get("r"), "local": local, "reglages": r,
                "choix": {"minutes": list(MINUTES), "garder": list(GARDER), "jours": list(MA.JOURS), "message": MESSAGE_MAX},
                "liste_blanche": self.liste_blanche() if local else None, "arret_auto": e["arret_auto"],
                "ecoute": {"active": self.ecoute is not None, "erreur": self.ecoute_erreur},
                "version": {"reglee": v, "figee": bool(RE_FIGEE.fullmatch(v)), "actuelle": self._version_actuelle(), "risques": sorted(self._risques(r))} if local else None,
                "reveils": {"n": len(self._reveils_recents(e)), "max": REVEILS_JOUR, "rien": e["rien"], "pause_fin": self._pause_fin(e)},
                "arret_refus": refus and {"t": e["refus_t"] or int(self.sys.now()), "texte": refus}, "redem_saute": e["redem_saute"],
                "redemarrage_prochain": self.prochain(d["heure"], d["jours"]) if d["actif"] and local else None,
                "mondes": {"archives": MO.lister(self.dossier_mondes), "dossier": self.dossier_mondes, "derniere": e["derniere"],
                           "en_cours": self._archive.locked(), "save_off": e["save_off"] and not self._archive.locked(), "maj_refusee": e["maj_refusee"],
                           "prochaine": self.prochain(m["heure"], MA.JOURS if m["frequence"] == "jour" else (m["jour"],)) if m["actif"] and local else None},
                "temps": self.temps.tableau(), "heure": int(self.sys.now())}

    def resume(self, noeuds=None):
        """Ce que montre la page des jeux de l'écran ; None sans serveur de jeu. Sert à la révision (`etat`)."""
        s = self.serveurs(noeuds)
        if not s:
            return None
        return {"serveurs": [{k: x[k] for k in ("id", "nom", "icone", "genre", "etat", "type", "version", "en_ligne", "joueurs", "max", "noms",
                                                "adresses", "fermee")} for x in s[:6]],
                "veille": bool(self._etat()["arret_auto"]), "ecoute": self.ecoute is not None,
                "classement": [{k: x[k] for k in ("nom", "aujourdhui", "j7", "total")} for x in self.temps.tableau()[:8]]}

    def etat(self, noeuds):
        """Bloc « jeux » de /api/etat, envoyé toutes les 2 s : une révision et les identifiants, comme journee.py. La page lit GET /api/jeux
        à son ouverture, puis seulement quand la révision change."""
        d = self.resume(noeuds)
        return d and {"r": JO.empreinte(d), "ids": sorted({x["id"] for x in d["serveurs"]})}

    def semaine(self, jours):
        """Rapport de la semaine : les 5 plus présents sur ces dates (35 jours gardés : une semaine plus vieille n'a plus de détail)."""
        return [{"nom": n, "s": s} for n, s in sorted(self.temps.somme(jours).items(), key=lambda x: (-x[1], x[0].lower()))[:5]]

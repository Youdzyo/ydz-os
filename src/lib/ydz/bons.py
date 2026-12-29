"""Double confirmation (1.0.73) : une action lourde se demande en DEUX requêtes, et c'est la tour qui l'exige.

La première requête, avec tous ses droits (session ouverte par le code quand l'action la demande déjà), ne fait rien : la tour répond 428
avec un « bon ». La seconde, identique, présente ce bon dans l'en-tête X-YDZ-Bon. Un bon :
  - est tiré au hasard (secrets) et gardé en mémoire seulement, sous forme d'empreinte ;
  - ne sert qu'UNE fois : présenté, il disparaît, que la requête soit la bonne ou non ;
  - vaut 60 secondes, pour CETTE action (chemin et corps au caractère près), depuis CETTE session. Session fermée : bon mort.
Le geste (tenir 2 secondes, retaper le nom) est dans l'interface ; la tour ne peut vérifier que les deux temps.

LISTE FERMÉE (ACTIONS). « efface » : ce qui détruit des données est TOUJOURS confirmé, sans réglage pour le couper, même quand l'écran de la tour
le faisait déjà sans code. Les autres sont éteintes au départ et s'allument une par une. Les droits de chaque action ne changent pas : le bon
s'ajoute au code, il ne le remplace jamais. N'en ont pas besoin : la commande `sudo ydz` (root), les appels du démon à lui-même, et un autre Pi du
labo qui reçoit l'ordre signé (la tour a déjà demandé le bon). Formater un disque a déjà ses deux temps (jeton et phrase à retaper, storage.py).

UNE ACTION EST RECONNUE PAR SA ROUTE (A73-08) : la fonction que node.py va appeler, et les paramètres que SON motif a lus. Aucun second motif à
tenir d'accord ici : ce que la route accepte, le garde le voit.
"""
import hashlib
import hmac
import json
import re
import secrets
import threading

from .core import ApiError

CLE = "double_confirmation"
DUREE_S = 60
BONS_MAX, PAR_SESSION = 64, 8
RE_BON = re.compile(r"[A-Za-z0-9_-]{32}")


APPS = ("h_app_action", "a_app_action")                      # la route de l'interface, et celle d'un nœud


def _archives(h, b):
    """Garder moins d'archives de mondes efface celles en trop."""
    m, n = b.get("mondes"), h.jeux.reglages()["mondes"]["garder"]
    return b.get("action") == "regler" and isinstance(m, dict) and type(m.get("garder")) is int and m["garder"] < n


def _un_agent(h, b):
    """Retirer un agent emporte sa mémoire."""
    return b.get("action") == "supprimer" and isinstance(b.get("id"), str) and bool(h.agents.memoire_status(True)["agents"].get(b["id"]))


# id, nom, détruit des données ?, preuve que la route demande déjà (« ! » : stricte ; « ? » : dès qu'un code est choisi ; None : aucune), avec
# le texte de la demande, puis les fonctions de node.py concernées, et : est-ce bien cette action ? (hub, paramètres du chemin, corps)
ACTIONS = (
    ("app_donnees", "Désinstaller une app et effacer ses données", True, "!supprimer les données d'une app", APPS,
     lambda h, p, b: p["action"] == "desinstaller" and b.get("supprimer_donnees") is True),
    ("photos_tout", "Effacer toutes les photos du cadre", True, "?retirer des photos de la tour", ("h_photos_supprimer",), lambda h, p, b: b.get("tout") is True),
    # un seul souvenir (« quand ») : un seul geste, comme un post-it
    ("memoire_agents", "Effacer la mémoire d'un agent, de l'équipe ou de tous", True, None, ("h_agents_action",), lambda h, p, b: b.get("action") == "memoire_effacer" and b.get("quand") is None),
    ("agent_memoire", "Retirer un agent et tout ce dont il se souvient", True, None, ("h_agents_action",), lambda h, p, b: _un_agent(h, b)),
    ("journal_routines", "Effacer le journal des routines", True, "!effacer le journal des routines", ("h_routines_set",), lambda h, p, b: b.get("action") == "journal_effacer"),
    ("presence", "Effacer l'historique de présence", True, "!effacer l'historique de présence", ("h_presence_set",),
     lambda h, p, b: b.get("action") == "effacer" or b.get("action") == "regler" and b.get("historique") is False and h.presence.reglages()["historique"]),
    ("records", "Effacer les records des mini-jeux", True, "?effacer les records", ("h_scene_set",), lambda h, p, b: b.get("action") == "records_effacer"),
    ("archives_mondes", "Garder moins d'archives de mondes (les plus vieilles sont effacées)", True, "!régler le serveur de jeu", ("h_jeux_set",), lambda h, p, b: _archives(h, b)),
    ("liberer", "Libérer de la place : journaux et sauvegardes effacés", True, None, ("h_storage_action", "a_liberer"),
     lambda h, p, b: p.get("sub", "liberer") == "liberer" and isinstance(b.get("postes"), list) and any(x in b["postes"] for x in ("journaux", "sauvegardes"))),
    ("sonde_historique", "Effacer l'historique d'une cible", True, "!régler les sondes", ("h_sondes_set",), lambda h, p, b: h.sondes.efface(b)),
    ("iphone_notifs", "Effacer les notifications reçues de l'iPhone", True, None, ("h_iphone_set",), lambda h, p, b: "commande" not in b and b.get("effacer") is True),
    ("journal_connexions", "Effacer le journal des connexions", True, "!effacer le journal des connexions", ("h_connexions_set",), lambda h, p, b: b.get("action") == "effacer"),
    ("config_importer", "Importer une configuration", True, "!importer une configuration", ("h_configuration_set",), lambda h, p, b: b.get("action") == "importer"),
    ("config_annuler", "Annuler un import de configuration", True, "!annuler l'import", ("h_configuration_set",), lambda h, p, b: b.get("action") == "annuler"),
    ("alimentation", "Éteindre ou redémarrer la tour ou un Pi", False, None, ("r_power", "h_node_power", "h_tower"), lambda h, p, b: True),
    ("app_retirer", "Désinstaller une app en gardant ses données", False, None, APPS, lambda h, p, b: p["action"] == "desinstaller" and b.get("supprimer_donnees") is not True),
    ("pc_eteindre", "Éteindre un PC", False, None, ("h_wol_off",), lambda h, p, b: True),
    ("version_avant", "Revenir à la version précédente de YDZ OS", False, "!revenir à une version précédente", ("h_maj_annuler",), lambda h, p, b: True),
)
REGLABLES = tuple(a[0] for a in ACTIONS if not a[2])


def empreinte(*x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


class Bons:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.Lock()
        self.bons = []                     # {"h": empreinte du bon, "quoi": empreinte de la demande, "qui", "fin": monotone}

    # ------------------------------------------------------------------------------------- réglages
    def allume(self, ident):
        if ident not in REGLABLES:
            return True
        d = self.state.get(CLE)
        return isinstance(d, dict) and d.get(ident) is True

    def status(self):
        return {"actions": [{"id": i, "nom": n, "efface": e, "actif": self.allume(i), "reglable": not e} for i, n, e, _, _, _ in ACTIONS], "duree_s": DUREE_S}

    def regler(self, b, exiger):
        """{"id", "actif"} : allumer est libre (niveau « action ») ; éteindre demande le code."""
        if set(b) != {"id", "actif"} or not isinstance(b["actif"], bool) or not isinstance(b["id"], str) or b["id"] not in REGLABLES:
            raise ApiError(400, "Choisis une action réglable (%s), et « actif »." % ", ".join(REGLABLES), "id")
        if not b["actif"]:
            exiger("ne plus demander de confirmation")
        d = self.state.get(CLE)
        d = {k: v for k, v in (d.items() if isinstance(d, dict) else ()) if k in REGLABLES and isinstance(v, bool)}
        d[b["id"]] = b["actif"]
        self.state.set(CLE, d)
        return self.status()

    # ------------------------------------------------------------------------------------- le contrôle
    def trouver(self, route, p, b):
        """L'action de la liste que cette requête ferait, ou None. `route` : le nom de la fonction de node.py ; `p` : les paramètres de son chemin."""
        return next((a for a in ACTIONS if route in a[4] and a[5](self.hub, p, b)), None)

    def garder(self, methode, chemin, b, ctx, route, p):
        """Appelé par Node._dispatch, après le niveau d'accès et avant la route. Lève 428 (avec un bon) tant que le bon n'est pas présenté."""
        if methode != "POST" or ctx.get("interne") or ctx.get("racine"):
            return
        b = b if isinstance(b, dict) else {}
        a = self.trouver(route, p, b)
        if a is None or not self.allume(a[0]):
            return
        from .node import exiger_preuve_forte, exiger_preuve_forte_si_pin
        node = self.hub.node
        if a[3]:                                             # le code d'abord : un bon ne se donne qu'à qui aurait pu agir
            (exiger_preuve_forte if a[3][0] == "!" else exiger_preuve_forte_si_pin)(node, ctx, a[3][1:])
        ident = self.hub.auth.identite(ctx.get("token"))
        qui = "session:" + ident if ident else "ecran" if ctx.get("local") else "?" + str(ctx.get("client"))[:64]
        quoi = empreinte(a[0], chemin, b)
        ctx["pas_de_journal"] = True                         # la demande n'est pas l'action : une seule ligne au journal, la vraie
        bon = ctx.get("bon")
        if bon is not None:
            if not self._prendre(bon, quoi, qui):
                raise ApiError(409, "Cette confirmation ne vaut plus (une minute, une seule fois) : recommence.", "bon_refuse")
            ctx["pas_de_journal"] = False
            return
        app = self.hub.node.apps.catalog.get(p["id"]) if a[2] and route in APPS else None
        raise ApiError(428, "Confirme : %s." % (a[1][0].lower() + a[1][1:]), "confirmation", bon=self._donner(quoi, qui), expire_s=DUREE_S, quoi=a[1], efface=a[2],
                       nom=str(app.get("nom"))[:40] if app else None)

    def _donner(self, quoi, qui):
        t = self.sys.monotonic()
        bon = secrets.token_urlsafe(24)
        with self.lock:
            self.bons = [x for x in self.bons if x["fin"] > t]
            miens = [x for x in self.bons if x["qui"] == qui]
            if len(miens) >= PAR_SESSION:
                self.bons.remove(miens[0])
            del self.bons[:max(0, len(self.bons) - BONS_MAX + 1)]
            self.bons.append({"h": empreinte(bon), "quoi": quoi, "qui": qui, "fin": t + DUREE_S})
        return bon

    def _prendre(self, bon, quoi, qui):
        """Vrai une seule fois. Un bon présenté est retiré quoi qu'il arrive ensuite."""
        if not isinstance(bon, str) or not RE_BON.fullmatch(bon):
            return False
        t, h, vu = self.sys.monotonic(), empreinte(bon), None
        with self.lock:
            for x in self.bons:                              # toutes les comparaisons sont faites
                if hmac.compare_digest(x["h"], h):
                    vu = x
            if vu is not None:
                self.bons.remove(vu)
        return vu is not None and vu["fin"] > t and hmac.compare_digest(vu["quoi"], quoi) and hmac.compare_digest(vu["qui"].encode(), qui.encode())

"""Double confirmation (1.0.73) : une action lourde se demande en DEUX requêtes, et c'est la tour qui l'exige.

La première requête, avec tous ses droits (session ouverte par le code quand l'action la demande déjà), ne fait rien : la tour répond 428
avec un « bon ». La seconde, identique, présente ce bon dans l'en-tête X-YDZ-Bon. Un bon :
  - est tiré au hasard (secrets) et gardé en mémoire seulement, sous forme d'empreinte ;
  - ne sert qu'UNE fois : présenté, il disparaît, que la requête soit la bonne ou non ;
  - vaut 60 secondes, pour CETTE action (chemin et corps au caractère près), depuis CETTE session. Session fermée : bon mort.
Le geste (tenir 2 secondes, retaper le nom) est dans l'interface ; la tour ne peut vérifier que les deux temps.

LISTE FERMÉE (ACTIONS). « efface » : ce qui détruit des données est TOUJOURS confirmé, sans réglage pour le couper. Les autres sont
éteintes au départ et s'allument une par une. Les droits de chaque action ne changent pas : le bon s'ajoute au code, il ne le remplace
jamais. N'en ont pas besoin : la commande `sudo ydz` (root), les appels du démon à lui-même, et un autre Pi du labo qui reçoit l'ordre
signé (la tour a déjà demandé le bon). Formater un disque a déjà ses deux temps (jeton et phrase à retaper, storage.py).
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


def _app(p, b):
    m = re.fullmatch(r"/api/(?:agent/)?apps/([a-z0-9-]{1,40})/desinstaller", p)
    return m.group(1) if m else None


# id, nom, détruit des données ?, preuve que la route demande déjà (« ! » : stricte ; « ? » : dès qu'un code est choisi ; None : aucune), avec
# le texte de la demande, puis : reconnaît(chemin, corps)
ACTIONS = (
    ("app_donnees", "Désinstaller une app et effacer ses données", True, "!supprimer les données d'une app", lambda p, b: _app(p, b) and b.get("supprimer_donnees") is True),
    ("photos_tout", "Effacer toutes les photos du cadre", True, "?retirer des photos de la tour", lambda p, b: p == "/api/photos/supprimer" and b.get("tout") is True),
    ("memoire_agents", "Effacer toute la mémoire des agents", True, None, lambda p, b: p == "/api/agents" and b.get("action") == "memoire_effacer" and b.get("tout") is True),
    ("journal_routines", "Effacer le journal des routines", True, "!effacer le journal des routines", lambda p, b: p == "/api/routines" and b.get("action") == "journal_effacer"),
    ("presence", "Effacer l'historique de présence", True, "!effacer l'historique de présence", lambda p, b: p == "/api/presence" and b.get("action") == "effacer"),
    ("records", "Effacer les records des mini-jeux", True, "?effacer les records", lambda p, b: p == "/api/scene" and b.get("action") == "records_effacer"),
    ("journal_connexions", "Effacer le journal des connexions", True, "!effacer le journal des connexions", lambda p, b: p == "/api/connexions" and b.get("action") == "effacer"),
    ("config_importer", "Importer une configuration", True, "!importer une configuration", lambda p, b: p == "/api/configuration" and b.get("action") == "importer"),
    ("config_annuler", "Annuler un import de configuration", True, "!annuler l'import", lambda p, b: p == "/api/configuration" and b.get("action") == "annuler"),
    ("alimentation", "Éteindre ou redémarrer la tour ou un Pi", False, None,
     lambda p, b: re.fullmatch(r"/api/(?:tour/|noeuds/[a-z0-9-]{1,32}/)?(?:redemarrer|eteindre)", p) is not None),
    ("app_retirer", "Désinstaller une app en gardant ses données", False, None, lambda p, b: _app(p, b) and b.get("supprimer_donnees") is not True),
    ("pc_eteindre", "Éteindre un PC", False, None, lambda p, b: re.fullmatch(r"/api/wol/[a-z0-9]{1,40}/eteindre", p) is not None),
    ("version_avant", "Revenir à la version précédente de YDZ OS", False, "!revenir à une version précédente", lambda p, b: p == "/api/maj/annuler"),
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
        return {"actions": [{"id": i, "nom": n, "efface": e, "actif": self.allume(i), "reglable": not e} for i, n, e, _, _ in ACTIONS], "duree_s": DUREE_S}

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
    @staticmethod
    def trouver(chemin, b):
        for a in ACTIONS:
            if a[4](chemin, b):
                return a
        return None

    def garder(self, methode, chemin, b, ctx):
        """Appelé par Node._dispatch, après le niveau d'accès et avant la route. Lève 428 (avec un bon) tant que le bon n'est pas présenté."""
        if methode != "POST" or ctx.get("interne") or ctx.get("racine"):
            return
        b = b if isinstance(b, dict) else {}
        a = self.trouver(chemin, b)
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
        app = self.hub.node.apps.catalog.get(_app(chemin, b) or "") if a[2] else None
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

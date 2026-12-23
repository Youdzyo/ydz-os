"""Code invité temporaire (1.0.73) : Justin prête un code pour une durée choisie ; l'invité a une petite page à lui, et rien d'autre.

DEUX MONDES SÉPARÉS. Une session d'invité n'est PAS une session de la tour : son jeton (« ydzi_… ») n'est connu que d'ici. Auth.valid le
refuse, donc aucune route existante ou à venir ne s'ouvre avec lui : ni réglages, ni apps, ni fichiers, ni journaux, ni présence, ni
terminal, ni preuve forte. L'invité n'a que les routes /api/invite/* (niveau « invite » de Node.check_access), et chacune revérifie le droit.

DROITS (DROITS, liste fermée, cochés un par un) : l'accueil réduit (heure, météo sans la ville, « tout va bien » ou non), la musique
(lecture, pause, suivant, volume jusqu'à 70), UN minuteur à la fois (et arrêter le sien), un message à l'écran (signé « Invité : », un par
minute, ne rallume jamais l'écran), comment rejoindre le serveur de jeu (l'adresse que Justin a déjà choisie pour ses visiteurs).

LE CODE. 8 chiffres tirés au hasard par la tour, montrés une fois, gardés sous forme d'empreinte (PBKDF2, comme le code PIN). Sa porte
n'est pas celle du code PIN : le code de Justin y est « incorrect », et inversement. Les essais se comptent avec ceux du code PIN (même
limiteur, mêmes budgets par appareil et par canal), et un code d'invité juste ne remet AUCUN compteur à zéro (RateLimiter.rembourser) :
il ne donne pas un essai de plus sur le code de Justin.

FIN. À l'heure dite (heure de la tour ET temps écoulé : avancer ou reculer l'horloge ne prolonge rien), ou d'un geste de Justin. Les
sessions d'invité sont en mémoire : un redémarrage redemande le code. Changer le code PIN ou « déconnecter partout » les ferme aussi.
"""
import re
import secrets
import threading

from . import auth as authmod
from .core import ApiError
from .ecran_vivant import Debit, champs, nettoyer_texte
from .horloge import RE_ID, entier

CLE = "codes_invites"
DUREES = {"1h": 3600, "3h": 3 * 3600, "6h": 6 * 3600, "1j": 86400, "3j": 3 * 86400, "7j": 7 * 86400}
DROITS = (("accueil", "Voir l'accueil réduit", "L'heure, la météo, et si la tour va bien. Aucun détail."),
          ("musique", "Piloter la musique", "Lecture, pause, morceau suivant, volume jusqu'à 70."),
          ("minuteur", "Lancer un minuteur", "Un à la fois. Il sonne sur l'écran de la tour."),
          ("message", "Afficher un message à l'écran", "Un par minute, signé « Invité ». Il ne rallume pas l'écran."),
          ("jeu", "Voir comment rejoindre le jeu", "S'il est en marche, et l'adresse que tu donnes déjà à tes visiteurs."))
IDS_DROITS = tuple(d[0] for d in DROITS)
CODES_MAX, SESSIONS_MAX = 3, 5             # codes en même temps ; sessions par code
NOM_MAX = 24
CHIFFRES = 8
VOLUME_MAX = 70
MINUTEUR_MIN = (1, 180)
MESSAGE_MAX, MESSAGE_MIN = 100, 5
MESSAGE_S = 60
PREFIXE = "ydzi_"
RE_JETON = re.compile(r"ydzi_[A-Za-z0-9_-]{43}")
RE_CODE = re.compile(r"[0-9]{%d}" % CHIFFRES)
FAUX = authmod.hash_pin("00000000", salt=b"\0" * 16)      # calcul fait même sans code en cours : la réponse ne dit pas s'il y en a un
ACTIONS = {"musique": {"commande", "volume"}, "minuteur": {"minutes"}, "minuteur_arreter": set(), "message": {"texte"}}


class CodesInvites:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.sessions = {}                 # empreinte du jeton -> {"id", "code", "debut", "vu", "infos", "minuteur": id}
        self._fins = {}                    # id du code -> échéance monotone
        self.messages = {}                 # id du code -> instant (monotone) de son dernier message : se reconnecter n'en donne pas un de plus
        self.debit = Debit(self.sys.monotonic)

    # ------------------------------------------------------------------------------------- les codes gardés
    def _lire(self):
        d = self.state.get(CLE)
        l = d.get("liste") if isinstance(d, dict) and isinstance(d.get("liste"), list) else []
        out = []
        for x in l[:CODES_MAX]:
            if isinstance(x, dict) and isinstance(x.get("id"), str) and RE_ID.fullmatch(x["id"]) and all(y["id"] != x["id"] for y in out) \
                    and isinstance(x.get("empreinte"), str) and entier(x.get("cree"), 0, 2 ** 40) and x.get("duree") in DUREES and isinstance(x.get("nom"), str) \
                    and isinstance(x.get("droits"), list):
                out.append({"id": x["id"], "nom": x["nom"][:NOM_MAX], "empreinte": x["empreinte"], "cree": x["cree"], "duree": x["duree"],
                            "droits": [i for i in IDS_DROITS if i in x["droits"]]})
        return out

    def _reste(self, x):
        """Secondes restantes. Négatif : fini. L'horloge murale ne peut que raccourcir ; une heure d'avant la création ne vaut rien."""
        now, t, duree = self.sys.now(), self.sys.monotonic(), DUREES[x["duree"]]
        if now < x["cree"] - 120:
            return -1
        fin = self._fins.setdefault(x["id"], t + min(duree, x["cree"] + duree - now))
        return min(x["cree"] + duree - now, fin - t)

    def actifs(self):
        with self.lock:
            return [x for x in self._lire() if self._reste(x) > 0]

    def tick(self):
        """Boucle du hub : un code fini s'efface (une écriture), ses sessions se ferment. Ne lève jamais."""
        try:
            with self.lock:
                l = self._lire()
                finis = [x for x in l if self._reste(x) <= 0]
                if finis:
                    self.state.set(CLE, {"liste": [x for x in l if x not in finis]})
                    for x in finis:
                        self._fins.pop(x["id"], None)
                        self._fermer(lambda s, i=x["id"]: s["code"] == i, "expire")
        except Exception:                                    # noqa: BLE001
            pass

    # ------------------------------------------------------------------------------------- Justin
    def status(self):
        now = self.sys.now()
        with self.lock:
            return {"codes": [{"id": x["id"], "nom": x["nom"], "droits": x["droits"], "cree": x["cree"], "duree": x["duree"], "fin": int(now + self._reste(x)),
                               "sessions": sum(s["code"] == x["id"] for s in self.sessions.values())} for x in self.actifs()],
                    "droits": [{"id": i, "nom": n, "aide": a} for i, n, a in DROITS], "durees": list(DUREES), "max": CODES_MAX, "nom_max": NOM_MAX}

    def creer(self, b, infos=None):
        """{"action": "creer", "nom", "duree", "droits"} (preuve forte vérifiée par la route). Le code n'est montré qu'ici."""
        if set(b) != {"action", "nom", "duree", "droits"}:
            raise ApiError(400, "Un code d'invité a un nom, une durée et des droits.", "champ")
        nom = nettoyer_texte(b["nom"], NOM_MAX, "nom")
        if not isinstance(b["duree"], str) or b["duree"] not in DUREES:
            raise ApiError(400, "Durée : %s." % ", ".join(DUREES), "duree")
        d = b["droits"]
        if not isinstance(d, list) or not d or len(d) > len(IDS_DROITS) or any(not isinstance(x, str) or x not in IDS_DROITS for x in d) or len(set(d)) != len(d):
            raise ApiError(400, "Coche au moins un droit de la liste.", "droits")
        with self.lock:
            l = self.actifs()
            if len(l) >= CODES_MAX:
                raise ApiError(409, "Déjà %d codes d'invité : retires-en un d'abord." % CODES_MAX, "plein")
            pris = [x["empreinte"] for x in l] + [self.state.get("pin") or ""]
            code = None
            while code is None or authmod.weak_pin(code) or any(authmod.check_pin(code, h) for h in pris):
                code = "".join(secrets.choice("0123456789") for _ in range(CHIFFRES))
            i = secrets.token_hex(4)
            while any(x["id"] == i for x in l):
                i = secrets.token_hex(4)
            self.state.set(CLE, {"liste": l + [{"id": i, "nom": nom, "empreinte": authmod.hash_pin(code), "cree": int(self.sys.now()), "duree": b["duree"],
                                                "droits": [x for x in IDS_DROITS if x in d]}]})
        self.hub.connexions.noter("invite_cree", infos, nom=nom)
        return {"code": code, "id": i}

    def revoquer(self, i, infos=None):
        if not isinstance(i, str) or not RE_ID.fullmatch(i):
            raise ApiError(400, "« id » invalide.", "id")
        with self.lock:
            l = self._lire()
            x = next((x for x in l if x["id"] == i), None)
            if x is None:
                raise ApiError(404, "Ce code n'existe plus.", "inconnu_id")
            self.state.set(CLE, {"liste": [y for y in l if y["id"] != i]})
            self._fins.pop(i, None)
            self._fermer(lambda s: s["code"] == i, "revoque")
        self.hub.connexions.noter("invite_revoque", infos, nom=x["nom"])

    def liste(self):
        """Les sessions d'invité ouvertes, pour la page des connexions."""
        t = self.sys.monotonic()
        with self.lock:
            return [{"id": s["id"], "debut": s["debut"], "vu_s": int(t - s["vu"]), "infos": dict(s["infos"]), "invite": s["nom"]} for s in self.sessions.values()]

    def _fermer(self, choix, raison):
        """(sous self.lock) Ferme les sessions choisies. Rend leur nombre."""
        l = [k for k, s in self.sessions.items() if choix(s)]
        for k in l:
            s = self.sessions.pop(k)
            self.hub.connexions.noter("invite_fin", s["infos"], raison, s["nom"])
        return len(l)

    def fermer(self, ident):
        with self.lock:
            return self._fermer(lambda s: s["id"] == ident, "fermee") > 0

    def fermer_tout(self, raison="partout"):
        with self.lock:
            self._fermer(lambda s: True, raison)

    # ------------------------------------------------------------------------------------- l'invité : entrer
    def connexion(self, b, ctx, infos):
        """{"code"} : (jeton). Mêmes protections, mêmes compteurs que le code PIN ; un code juste ne rembourse que lui-même."""
        if set(b) != {"code"}:
            raise ApiError(400, "Un seul champ : le code.", "champ")
        code, au = b["code"], self.hub.auth
        canal = authmod.canal_de(ctx)
        canal = canal if canal in authmod.CANAUX else "reseau"
        res, reste, motif = au.limiter.reserver(au._cle(ctx.get("client"), canal), canal)
        if res is None:
            self.hub.connexions.noter("bloque", infos)
            raise ApiError(429, "Trop d'essais. Réessaie dans %d s." % reste, "trop_d_essais", attente_s=reste)
        trouve = None
        try:
            forme = isinstance(code, str) and RE_CODE.fullmatch(code) is not None
            l = self.actifs()
            for x in l + [{"empreinte": FAUX, "id": None}] * (CODES_MAX - len(l)):      # toujours le même nombre de calculs
                if authmod.check_pin(code if forme else "x", x["empreinte"]) and forme and x["id"]:
                    trouve = x
        finally:
            if trouve is not None:
                au.limiter.rembourser(res)
            else:
                au.limiter.terminer(res, False)
        if trouve is None:
            au.alerter()
            self.hub.connexions.noter("invite_echec", infos)
            raise ApiError(401, "Code incorrect.", "code_incorrect")
        jeton = PREFIXE + secrets.token_urlsafe(32)
        with self.lock:
            siennes = [k for k, s in self.sessions.items() if s["code"] == trouve["id"]]
            if len(siennes) >= SESSIONS_MAX:                  # la plus ancienne laisse sa place
                self._fermer(lambda s, k0=self.sessions[siennes[0]]: s is k0, "place")
            ids = {s["id"] for s in self.sessions.values()}
            i = secrets.token_hex(4)
            while i in ids:
                i = secrets.token_hex(4)
            t = self.sys.monotonic()
            self.sessions[self._h(jeton)] = {"id": i, "code": trouve["id"], "nom": trouve["nom"], "debut": int(self.sys.now()), "vu": t, "infos": dict(infos or {}),
                                             "minuteur": None}
        self.hub.connexions.noter("invite_ouverture", infos, nom=trouve["nom"])
        return jeton

    @staticmethod
    def _h(jeton):
        import hashlib
        return hashlib.sha256(jeton.encode()).hexdigest()

    def session(self, jeton):
        """(session, code) d'un jeton d'invité vivant, ou None. La recherche se fait sur l'empreinte : le temps ne dit rien du jeton."""
        if not isinstance(jeton, str) or not RE_JETON.fullmatch(jeton):
            return None
        h = self._h(jeton)
        with self.lock:
            s = self.sessions.get(h)
            c = next((x for x in self.actifs() if x["id"] == s["code"]), None) if s else None
            if s and c is None:
                self._fermer(lambda x: x is s, "expire")
            if c is None:
                return None
            s["vu"] = self.sys.monotonic()
            return s, c

    def exiger(self, ctx):
        r = self.session(ctx.get("token"))
        if r is None:
            raise ApiError(401, "Ce code d'invité n'est plus valable.", "invite_requis")
        return r

    def deconnexion(self, ctx):
        s, _ = self.exiger(ctx)
        with self.lock:
            self._fermer(lambda x: x is s, "deconnexion")

    # ------------------------------------------------------------------------------------- l'invité : voir
    def etat(self, ctx):
        """Un état NEUF, fait champ par champ, d'après les droits cochés. Jamais un morceau de /api/etat."""
        s, c = self.exiger(ctx)
        now = self.sys.now()
        out = {"droits": c["droits"], "nom": c["nom"], "fin": int(now + self._reste(c)), "heure": int(now)}
        h = self.hub
        if "accueil" in c["droits"]:
            from .visiteur import _niveau_tour
            m = h.maison.meteo if isinstance(h.maison.meteo, dict) else None
            out["accueil"] = {"tout_va_bien": _niveau_tour(h, h.nodes(h.node.status())) == "ok",
                              "meteo": {k: m.get(k) for k in ("temp", "texte", "icone")} if m else None}
        if "musique" in c["droits"]:
            m = h.musique.status()
            out["musique"] = {"allumee": m["allumee"], "volume": m["volume"], "volume_max": VOLUME_MAX, "ecran": h.ecran_vivant.present()}
        if "minuteur" in c["droits"]:
            mien = self._minuteur(s)
            out["minuteur"] = {"fin": mien["fin"], "duree_s": mien["duree_s"]} if mien else None
            out["bornes_minuteur"] = list(MINUTEUR_MIN)
        if "message" in c["droits"]:
            out["message"] = {"max": MESSAGE_MAX, "attente_s": self._attente(s)}
        if "jeu" in c["droits"]:
            from .visiteur import jeux_publics
            out["jeux"] = [{k: j[k] for k in ("nom", "en_ligne", "adresse", "joueurs", "max")} for j in jeux_publics(h)[:6]]
        return out

    def _attente(self, s):
        d = self.messages.get(s["code"])
        return 0 if d is None else max(0, int(MESSAGE_S - (self.sys.monotonic() - d) + 0.999))

    def _minuteur(self, s):
        return next((m for m in self.hub.horloge.status()["minuteurs"] if m["id"] == s["minuteur"]), None) if s["minuteur"] else None

    # ------------------------------------------------------------------------------------- l'invité : agir
    def agir(self, b, ctx):
        s, c = self.exiger(ctx)
        a = champs(b, ACTIONS)
        if (a if a != "minuteur_arreter" else "minuteur") not in c["droits"]:
            raise ApiError(403, "Ton code ne permet pas ça.", "non_permis")
        self.debit.compter("invite:" + s["id"])
        return getattr(self, "_a_" + a)(b, s, c)

    def _a_musique(self, b, s, c):
        m = self.hub.musique
        if set(b) == {"action", "volume"}:
            if not entier(b["volume"], 0, VOLUME_MAX):
                raise ApiError(400, "Volume : de 0 à %d." % VOLUME_MAX, "volume")
            m.agir({"action": "regler", "volume": b["volume"]}, client="invite:" + s["id"])
            return "Volume réglé."
        o = {"lecture": {"action": "regler", "allumee": True}, "pause": {"action": "regler", "allumee": False}, "suivant": {"action": "suivant"}}
        if set(b) != {"action", "commande"} or not isinstance(b["commande"], str) or b["commande"] not in o:
            raise ApiError(400, "Musique : lecture, pause ou suivant.", "commande")
        m.agir(o[b["commande"]], client="invite:" + s["id"])
        return {"lecture": "Musique lancée.", "pause": "Musique en pause.", "suivant": "Morceau suivant."}[b["commande"]]

    def _a_minuteur(self, b, s, c):
        if set(b) != {"action", "minutes"} or not entier(b["minutes"], *MINUTEUR_MIN):
            raise ApiError(400, "Un minuteur de %d à %d minutes." % MINUTEUR_MIN, "minutes")
        with self.lock:
            # un seul à la fois pour TOUS les invités (reconnu à son nom : même après une reconnexion ou un redémarrage) : les autres places
            # restent à la maison
            en_cours = self.hub.horloge.status()["minuteurs"]
            if any(m["nom"] == "Invité" for m in en_cours):
                raise ApiError(409, "Un minuteur d'invité tourne déjà.", "plein")
            avant = {m["id"] for m in en_cours}
            e, _ = self.hub.horloge.agir({"action": "minuteur", "duree_s": b["minutes"] * 60, "nom": "Invité"}, client="invite:" + s["id"])
            s["minuteur"] = next((m["id"] for m in e["minuteurs"] if m["id"] not in avant), None)
        return "Minuteur lancé."

    def _a_minuteur_arreter(self, b, s, c):
        """Le sien seulement : l'annuler, ou faire taire sa sonnerie."""
        i, h = s["minuteur"], self.hub.horloge
        sonne = h.sonnerie is not None and i is not None and h.sonnerie["id"] == i
        if not sonne and self._minuteur(s) is None:
            raise ApiError(409, "Ton minuteur est fini.", "pas_de_minuteur")
        h.agir({"action": "arreter" if sonne else "minuteur_annuler", "id": i})
        s["minuteur"] = None
        return "Minuteur arrêté."

    def _a_message(self, b, s, c):
        texte = nettoyer_texte(b.get("texte"), MESSAGE_MAX)
        with self.lock:
            if self._attente(s):
                raise ApiError(429, "Un message par minute : attends un peu.", "trop_vite")
            self.hub.ecran_vivant.agir({"action": "message", "texte": "Invité : " + texte, "minutes": MESSAGE_MIN})
            self.messages = {k: t for k, t in self.messages.items() if self.sys.monotonic() - t < MESSAGE_S}
            self.messages[s["code"]] = self.sys.monotonic()
        return "Message envoyé à l'écran."

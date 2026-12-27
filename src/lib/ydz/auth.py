"""Code PIN (PBKDF2), sessions par jeton (verrou après inactivité), limitation des essais, signature hub -> nœud.

1.0.15 (sécurité) :
  - nouveaux codes : 6 à 8 chiffres (un ancien code à 4 ou 5 chiffres marche encore, l'interface demande
    de le changer) ;
  - chaque essai raté compte pour le client ET pour un compteur global : 20 ratés en 15 min verrouillent la
    connexion par PIN pour tout le monde pendant 15 min (l'écran de la tour, lui, n'a pas besoin du code) ;
  - une session se referme après N minutes sans action de l'utilisateur (réglage, 15 min par défaut) : les
    lectures automatiques (/api/etat, flux) ne la prolongent pas ;
  - signatures v2 : méthode, nœud visé, chemin, heure DU HUB, nonce à usage unique (cache anti-rejeu), corps.

1.0.49 (audit G1-05, G1-09, G1-10, G1-12) :
  - le verrou global n'est plus UN verrou pour toute la tour : chaque CANAL a son budget (« ecran » : l'écran de la
    tour, reconnu à son jeton ; « relais » : l'écoute HTTPS de tailscale serve ; « reseau » : le reste). Des essais
    ratés venus du réseau ne ferment plus que le réseau : l'écran de la tour garde son code. `sudo ydz pin` (jeton
    maître) n'est jamais limité ;
  - un essai est RÉSERVÉ sous verrou avant le calcul PBKDF2 (compté comme raté d'avance, remboursé s'il réussit) :
    un seul essai en vol par client, et une salve simultanée ne dépasse plus le budget annoncé ;
  - relais : X-Forwarded-For n'est cru que s'il donne une adresse du tailnet ; sinon tous ces appels partagent la
    clé « relais » ;
  - une signature datée d'avant le démarrage du démon est refusée (le cache anti-rejeu est en mémoire : sans cela,
    un ordre capturé pouvait être rejoué dans les 45 s suivant un redémarrage).

1.0.73 : chaque session a un numéro (jamais tiré du jeton), un appareil et une provenance, pour le journal des connexions
(connexions.py) ; `sur_session` est prévenu des ouvertures, des échecs et des fins, jamais du code tapé. Le verrou d'inactivité peut
valoir 0 (« jamais ») : la session s'arrête alors au bout de SESSION_TTL, comme toutes.
"""
import hashlib
import hmac
import os
import re
import secrets
import threading

PBKDF2_ITER = 200_000
SESSION_TTL = 12 * 3600
MAX_TRIES = 5
LOCK_BASE = 30
LOCK_MAX = 900
GLOBAL_MAX = 20            # 20 essais ratés (tous clients confondus)…
GLOBAL_FENETRE = 900       # … en 15 minutes…
GLOBAL_VERROU = 900        # … verrouillent la connexion par PIN 15 minutes
SIG_SKEW = 45              # fenêtre des signatures (horloges NTP des Pi)
PIN_MIN = 6                # longueur minimale d'un NOUVEAU code
PIN_MAX = 8
VERROU_CHOIX = (0, 5, 15, 30, 60)       # minutes sans action avant que la session se referme (1.0.73 : 0 = jamais)
VERROU_FOND_CHOIX = (1, 5, 15, 30)      # minutes en arrière-plan (app fermée/cachée) avant de reverrouiller
VERROU_DEFAUT, VERROU_FOND_DEFAUT = 15, 5
CANAUX = ("ecran", "relais", "reseau")  # 1.0.49 (G1-05) : un budget d'essais (et un verrou global) par canal
LIBELLES_CANAL = {"ecran": "sur l'écran de la tour", "relais": "par l'accès HTTPS (Tailscale)",
                  "reseau": "depuis le réseau"}
# 1.0.60 : alerte « Code PIN » vers le téléphone quand un canal (ou un client de ce canal) se verrouille
LIBELLES_ALERTE = {"ecran": "depuis l'écran de la tour", "reseau": "depuis le réseau", "relais": "par l'accès à distance"}
PIN_ALERTE_S = 900                      # au plus une alerte par canal et par quart d'heure
PIN_REPETE_N, PIN_REPETE_S = 3, 3600    # 3 verrouillages du même canal en une heure : alerte critique


def canal_de(ctx):
    """Canal d'une requête pour la limitation des essais : « racine » (CLI root, jamais limitée), « ecran »,
    « relais » ou « reseau ». `local` n'est vrai que pour l'écran reconnu à son jeton (ou la simulation ouverte)."""
    ctx = ctx or {}
    if ctx.get("racine"):
        return "racine"
    if ctx.get("local"):
        return "ecran"
    if ctx.get("relais"):                  # A49-01 : l'écoute du relais, pas un en-tête que le client écrit
        return "relais"
    return "reseau"


def hash_pin(pin, salt=None, iterations=PBKDF2_ITER):
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, iterations)
    return "pbkdf2_sha256$%d$%s$%s" % (iterations, salt.hex(), dk.hex())


def check_pin(pin, stored):
    try:
        algo, it, salt, dk = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(calc.hex(), dk)
    except (ValueError, AttributeError):
        return False


def valid_pin(pin):
    """Règle des NOUVEAUX codes : 6 à 8 chiffres."""
    return isinstance(pin, str) and bool(re.match(r"^\d{%d,%d}$" % (PIN_MIN, PIN_MAX), pin))


def pin_saisi_valide(pin):
    """Ce qu'on accepte de vérifier à la connexion (un ancien code peut faire 4 chiffres)."""
    return isinstance(pin, str) and bool(re.match(r"^\d{4,%d}$" % PIN_MAX, pin))


def weak_pin(pin):
    suites = "01234567890", "09876543210"
    return len(set(pin)) == 1 or any(pin in s for s in suites) or pin in ("123123", "121212", "112233", "456456")


class RateLimiter:
    """Par client : 5 essais, puis verrou de 30 s qui double à chaque nouvelle série ratée (15 min au plus).
    Par canal (1.0.49) : 20 ratés en 15 min, tous clients du canal confondus -> 15 min de verrou pour CE canal.

    1.0.49 (G1-09) : `reserver` compte l'essai comme raté AVANT le calcul du code (sous verrou) ; `succes` le
    rembourse. Un client n'a qu'un essai en vol à la fois : les requêtes simultanées sont refusées sans calcul."""

    def __init__(self, sys):
        self.sys = sys
        self.d = {}
        self.globaux = {c: [] for c in CANAUX}        # instants (monotonic) des derniers essais ratés, par canal
        self.verrou_global = {c: 0 for c in CANAUX}
        self.en_vol = set()                           # clients dont un essai est en cours de calcul
        self.alertes = []                             # canaux dont le verrou vient de se fermer (pour une alerte)
        self.lock = threading.Lock()

    def _attente(self, key, canal, now):
        if key == "*":
            return max(0, int(self.verrou_global.get(canal, 0) - now + 0.999))
        e = self.d.get(key)
        return max(0, int(e["until"] - now + 0.999)) if e else 0

    def wait(self, key, canal="reseau"):
        with self.lock:
            return self._attente(key, canal, self.sys.monotonic())

    def _compter(self, key, canal, now):
        """Un raté pour `key` et pour le canal. Renvoie (essais restants, verrou global fermé à l'instant, verrou du
        client posé à l'instant)."""
        ferme = serie = False
        g = [t for t in self.globaux[canal] if now - t < GLOBAL_FENETRE] + [now]
        self.globaux[canal] = g
        if len(g) >= GLOBAL_MAX and self.verrou_global[canal] <= now:
            self.verrou_global[canal] = now + GLOBAL_VERROU
            self.globaux[canal] = []
            ferme = True
        if len(self.d) > 4096:                      # pas de croissance sans fin (adresses fabriquées)
            self.d = {k: v for k, v in self.d.items() if v["until"] > now or v["n"]}
            while len(self.d) > 4096:
                self.d.pop(next(iter(self.d)))
        e = self.d.setdefault(key, {"n": 0, "series": 0, "until": 0})
        e["n"] += 1
        if e["n"] >= MAX_TRIES:
            e["n"] = 0
            e["series"] += 1
            e["until"] = now + min(LOCK_BASE * 2 ** (e["series"] - 1), LOCK_MAX)
            serie = True
        return (MAX_TRIES - e["n"] if e["n"] else 0), ferme, serie

    def reserver(self, key, canal):
        """Réserve un essai. Renvoie (None, attente_s, motif) si refusé — motif « client », « canal » ou « en_vol » —,
        sinon (jeton de réservation, essais restants si celui-ci rate, None)."""
        with self.lock:
            now = self.sys.monotonic()
            w = self._attente(key, canal, now)
            if w:
                return None, w, "client"
            w = self._attente("*", canal, now)
            if w:
                return None, w, "canal"
            if key in self.en_vol:
                return None, 1, "en_vol"
            avant = (dict(self.d[key]) if key in self.d else None, self.verrou_global[canal],
                     list(self.globaux[canal]))
            left, ferme, serie = self._compter(key, canal, now)
            self.en_vol.add(key)
            return {"key": key, "canal": canal, "avant": avant, "ferme": ferme, "serie": serie}, left, None

    def terminer(self, res, ok):
        """Fin du calcul : un essai réussi est remboursé (le client repart à zéro, le compteur du canal aussi pour
        cet essai) ; un essai raté reste compté (et l'alerte part si le verrou du canal vient de se fermer)."""
        with self.lock:
            self.en_vol.discard(res["key"])
            if ok:
                self.d.pop(res["key"], None)
                _, verrou, globaux = res["avant"]
                if res["ferme"]:
                    self.verrou_global[res["canal"]] = verrou
                    self.globaux[res["canal"]] = globaux
                elif self.globaux[res["canal"]]:
                    self.globaux[res["canal"]].pop()
            elif res["ferme"]:
                self.alertes.append((res["canal"], "canal"))
            elif res.get("serie"):
                self.alertes.append((res["canal"], "client"))     # 1.0.60 : verrou d'un client (5 essais ratés)
            del self.alertes[:-16]

    def rembourser(self, res):
        """1.0.73 : la réservation `res` n'a servi ni à réussir ni à rater le code PIN (code d'invité juste) : tout revient comme avant
        elle, SANS remettre à zéro les ratés de ce client. Sinon, un invité effacerait à volonté ses essais du code de Justin."""
        with self.lock:
            self.en_vol.discard(res["key"])
            client, verrou, globaux = res["avant"]
            if client is None:
                self.d.pop(res["key"], None)
            else:
                self.d[res["key"]] = client
            if res["ferme"]:
                self.verrou_global[res["canal"]], self.globaux[res["canal"]] = verrou, globaux
            elif self.globaux[res["canal"]]:
                self.globaux[res["canal"]].pop()

    def fail(self, key, canal="reseau"):
        """Un essai raté pour `key` (sans réservation). Renvoie les essais restants."""
        with self.lock:
            left, ferme, serie = self._compter(key, canal, self.sys.monotonic())
            if ferme or serie:
                self.alertes.append((canal, "canal" if ferme else "client"))
                del self.alertes[:-16]
            return left

    def prendre_alerte(self):
        """(canal, « canal » | « client ») d'un verrou qui vient de se fermer (une fois), ou None."""
        with self.lock:
            return self.alertes.pop(0) if self.alertes else None

    def success(self, key):
        with self.lock:
            self.d.pop(key, None)


class Auth:
    def __init__(self, sys, state):
        self.sys, self.state = sys, state
        # jeton -> {"fin": monotonic absolu, "vu": dernière requête née d'un geste, "signe": dernière requête tout court, "id", "debut", "infos"}
        self.sessions = {}
        self.limiter = RateLimiter(sys)
        self.lock = threading.Lock()
        # 1.0.60 : fonction(canal, nature) appelée quand un verrou se ferme : celui du canal entier (« canal ») ou celui
        # d'un client après 5 essais ratés (« client ») ; le hub en fait l'alerte « Code PIN » (voir AlertesPin)
        self.sur_verrou = None
        self.sur_session = None    # 1.0.73 : fonction(quoi, infos, raison) : « ouverture », « echec », « bloque », « fin »

    def _dire(self, quoi, infos, raison=None):
        """Prévient le journal des connexions, hors du verrou des sessions. Ne lève jamais."""
        if self.sur_session and not (infos or {}).get("muet"):
            try:
                self.sur_session(quoi, infos or {}, raison)
            except Exception:                                # noqa: BLE001
                pass

    @property
    def pin_set(self):
        return bool(self.state.get("pin"))

    @property
    def pin_court(self):
        """Vrai si le code actuel a moins de 6 chiffres (connu à la 1re connexion réussie, ou au réglage)."""
        return self.pin_set and bool(self.state.get("pin_court"))

    # --- réglages du verrou --------------------------------------------------------------------------
    def verrou(self):
        v = self.state.get("verrou") or {}
        m = v.get("inactivite_min")
        m = m if type(m) is int and m in VERROU_CHOIX else VERROU_DEFAUT
        f = v.get("fond_min") if v.get("fond_min") in VERROU_FOND_CHOIX else VERROU_FOND_DEFAUT
        return {"inactivite_min": m, "fond_min": f}

    def regler_verrou(self, inactivite_min=None, fond_min=None):
        v = self.verrou()
        if inactivite_min is not None:
            if type(inactivite_min) is not int or inactivite_min not in VERROU_CHOIX:      # 1.0.73 : 15.0 passait, et se relisait « 15 »
                raise ValueError("Durée d'inactivité : 5, 15, 30 ou 60 minutes, ou 0 (jamais).")
            v["inactivite_min"] = inactivite_min
        if fond_min is not None:
            if fond_min not in VERROU_FOND_CHOIX or isinstance(fond_min, bool):
                raise ValueError("Durée en arrière-plan : 1, 5, 15 ou 30 minutes.")
            v["fond_min"] = fond_min
        self.state.set("verrou", v)
        return v

    def set_pin(self, pin):
        if not valid_pin(pin):
            raise ValueError("Le code doit faire %d à %d chiffres." % (PIN_MIN, PIN_MAX))
        if weak_pin(pin):
            raise ValueError("Ce code est trop facile à deviner. Choisis-en un autre.")
        self.state.set("pin", hash_pin(pin))
        self.state.set("pin_court", False)
        self.logout_partout("code")

    @staticmethod
    def _cle(client, canal):
        return "%s:%s" % (canal, client)

    def attente(self, client, canal="reseau"):
        if canal == "racine":
            return 0
        return max(self.limiter.wait(self._cle(client, canal), canal), self.limiter.wait("*", canal))

    def login(self, pin, client, canal="reseau", infos=None):
        """Retourne (jeton|None, message, attente_s). `canal` : voir canal_de (1.0.49). `infos` (1.0.73) : appareil et provenance."""
        if not self.pin_set:
            return None, "Aucun code PIN n'est encore défini.", 0
        res = None
        if canal != "racine":                         # la CLI root n'est jamais limitée
            canal = canal if canal in CANAUX else "reseau"
            res, left, motif = self.limiter.reserver(self._cle(client, canal), canal)
            if res is None:
                w = left
                self._dire("bloque", dict(infos or {}, muet=False))
                if motif == "canal":
                    return None, ("Trop d'essais ratés %s : la connexion par code y est bloquée %d min."
                                  % (LIBELLES_CANAL[canal], max(1, (w + 59) // 60))), w
                if motif == "en_vol":
                    return None, "Un essai est déjà en cours. Réessaie dans une seconde.", w
                return None, "Trop d'essais. Réessaie dans %d s." % w, w
        ok = False
        try:
            ok = pin_saisi_valide(pin) and check_pin(pin, self.state.get("pin"))
        finally:
            if res is not None:
                self.limiter.terminer(res, ok)
        if not ok:
            self.alerter()
            self._dire("echec", dict(infos or {}, muet=False))
            if canal == "racine":
                return None, "Code incorrect.", 0
            w = self.attente(client, canal)
            if w:
                return None, "Trop d'essais. Réessaie dans %d s." % w, w
            return None, "Code incorrect. Encore %d essai%s." % (left, "s" if left > 1 else ""), 0
        if len(pin) < PIN_MIN and not self.state.get("pin_court"):
            self.state.set("pin_court", True)           # ancien code à 4 chiffres : l'interface demandera d'en changer
        tok = secrets.token_urlsafe(32)
        self.purger()
        vieille = None
        with self.lock:
            now = self.sys.monotonic()
            if len(self.sessions) > 64:
                vieille = self.sessions.pop(next(iter(self.sessions)))
            ids = {e.get("id") for e in self.sessions.values()}
            i = secrets.token_hex(4)
            while i in ids:
                i = secrets.token_hex(4)
            self.sessions[tok] = {"fin": now + SESSION_TTL, "vu": now, "signe": now, "id": i, "debut": int(self.sys.now()), "infos": dict(infos or {})}
        if vieille:
            self._dire("fin", vieille.get("infos"), "place")
        self._dire("ouverture", infos)
        return tok, "ok", 0

    def alerter(self):
        """Un verrou vient peut-être de se fermer : l'alerte « Code PIN » (voir AlertesPin)."""
        ev = self.limiter.prendre_alerte()
        if ev and self.sur_verrou:
            try:
                self.sur_verrou(*ev)
            except Exception:
                pass

    def _fin(self, e, now):
        """None si la session vit, sinon pourquoi elle est finie. A73-16 : c'est la TOUR qui compte, pas la page :
          - « duree »      12 heures, toujours ;
          - « inactivite » plus d'action depuis le délai réglé (0 : jamais) ;
          - « cachee »     plus AUCUNE requête depuis le délai « app cachée ». Une page à l'écran en envoie au moins une toutes les 20 s à une minute
                           (ui/js/verrou.js) ; cachée, fermée ou téléphone éteint, elle se tait. Le flux d'événements ne compte pas."""
        v = self.verrou()
        return "duree" if e["fin"] <= now else "inactivite" if v["inactivite_min"] and now - e["vu"] >= v["inactivite_min"] * 60 \
            else "cachee" if now - e["signe"] >= v["fond_min"] * 60 else None

    def _vivante(self, e, now):
        return self._fin(e, now) is None

    def signe(self, token):
        """A73-16 : une requête de cette session vient d'arriver (Node.dispatch) : sa page est à l'écran. Ne ranime jamais une session finie."""
        if self.valid(token):
            with self.lock:
                e = self.sessions.get(token)
                if e:
                    e["signe"] = self.sys.monotonic()

    def purger(self):
        """1.0.73 : oublie les sessions finies (et le dit au journal des connexions)."""
        with self.lock:
            now = self.sys.monotonic()
            finies = [(t, e, self._fin(e, now)) for t, e in self.sessions.items() if not self._vivante(e, now)]
            for t, _, _ in finies:
                del self.sessions[t]
        for _, e, pourquoi in finies:
            self._dire("fin", e.get("infos"), pourquoi)

    def liste(self):
        """1.0.73 : les sessions ouvertes, sans leur jeton."""
        with self.lock:
            now = self.sys.monotonic()
            return [{"id": e.get("id"), "debut": e.get("debut"), "vu_s": int(now - e["vu"]), "infos": dict(e.get("infos") or {})}
                    for e in self.sessions.values() if self._vivante(e, now)]

    def identite(self, token):
        """1.0.73 : le numéro de la session de ce jeton (None si elle est fermée)."""
        if not self.valid(token):
            return None
        with self.lock:
            return (self.sessions.get(token) or {}).get("id")

    def fermer(self, ident):
        """1.0.73 : ferme la session de ce numéro. Faux si elle n'existe plus."""
        with self.lock:
            t = next((t for t, e in self.sessions.items() if isinstance(ident, str) and e.get("id") == ident), None)
            e = self.sessions.pop(t) if t else None
        if e:
            self._dire("fin", e.get("infos"), "fermee")
        return e is not None

    def valid(self, token, activite=False):
        """Session ouverte ? `activite` : une action de l'utilisateur repousse le verrou d'inactivité."""
        if not token or not isinstance(token, str):
            return False
        finie = None
        with self.lock:
            e = self.sessions.get(token)
            now = self.sys.monotonic()
            if e and not self._vivante(e, now):
                finie = self.sessions.pop(token, None)
                pourquoi = self._fin(finie, now)
            elif e and activite:
                e["vu"] = now
        if finie:
            self._dire("fin", finie.get("infos"), pourquoi)
        return bool(e) and finie is None

    def reste(self, token):
        """Secondes avant que la session se referme faute d'action (0 si fermée)."""
        with self.lock:
            e = self.sessions.get(token) if isinstance(token, str) else None
            if not e:
                return 0
            now = self.sys.monotonic()
            m = self.verrou()["inactivite_min"]
            return max(0, int(min(e["fin"] - now, m * 60 - (now - e["vu"])) if m else int(e["fin"] - now)))

    def logout(self, token):
        with self.lock:
            e = self.sessions.pop(token, None) if isinstance(token, str) else None
        if e:
            self._dire("fin", e.get("infos"), "deconnexion")

    def logout_partout(self, raison="partout"):
        with self.lock:
            l = list(self.sessions.values())
            self.sessions.clear()
        for e in l:
            self._dire("fin", e.get("infos"), raison)


class AlertesPin:
    """1.0.60 : de chaque verrouillage (canal entier ou client) à l'alerte « Code PIN ».
    A60-03 : le verrou de TOUT un canal est toujours annoncé (il arrive au plus une fois par 15 min et par canal, c'est
    sa durée) ; le premier passage au niveau critique (3 verrous du même canal en une heure) aussi. La limite d'une
    alerte par canal et par quart d'heure ne s'applique qu'aux verrous de client répétés.
    Le texte ne dit que le canal, en clair : jamais le code tapé, jamais l'adresse d'un client."""

    def __init__(self, monotonic):
        self.mono = monotonic
        self.derniere = {}                # canal -> instant de la dernière alerte
        self.crit = {}                    # canal -> instant de la dernière alerte critique
        self.verrous = {c: [] for c in CANAUX}
        self.lock = threading.Lock()

    def evenement(self, canal, nature="canal"):
        """(niveau, texte) de l'alerte à envoyer, ou None (verrou de client déjà annoncé il y a moins d'un quart d'heure)."""
        canal = canal if canal in CANAUX else "reseau"
        t = self.mono()
        with self.lock:
            l = [x for x in self.verrous[canal] if t - x < PIN_REPETE_S] + [t]
            self.verrous[canal] = l[-PIN_REPETE_N * 4:]
            repete = len(l) >= PIN_REPETE_N
            c = self.crit.get(canal)
            premier_crit = repete and (c is None or t - c >= PIN_REPETE_S)
            d = self.derniere.get(canal)
            if nature != "canal" and not premier_crit and d is not None and t - d < PIN_ALERTE_S:
                return None
            self.derniere[canal] = t
            if premier_crit:
                self.crit[canal] = t
        ou = LIBELLES_ALERTE[canal]
        if repete:
            return "crit", ("Code PIN verrouillé %d fois en une heure %s : quelqu'un essaie peut-être de deviner ton "
                            "code." % (len(l), ou)) + (" La connexion par code y est bloquée 15 minutes."
                                                        if nature == "canal" else "")
        if nature == "canal":
            return "warn", ("Code PIN verrouillé %s : trop d'essais ratés, la connexion par code y est bloquée "
                            "15 minutes." % ou)
        return "warn", "Code PIN faux plusieurs fois %s : les essais sont bloqués un moment." % ou


def is_local(addr):
    return addr in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


# --- requêtes relayées (1.0.12 : `tailscale serve`) ------------------------------------------------------
# tailscaled relaie les visiteurs du tailnet vers http://127.0.0.1:80 : vue du démon, la requête vient de
# 127.0.0.1, comme l'écran de la tour. Elle ne doit JAMAIS être prise pour l'écran local. Un relais ajoute
# toujours au moins un de ces en-têtes (Tailscale : Tailscale-User-*, X-Forwarded-*), et son Host est le nom
# public du tailnet (forge.tailXXXX.ts.net). Le kiosque et la CLI, eux, appellent http://127.0.0.1/ en direct.
EN_TETES_RELAIS = ("Tailscale-User-Login", "Tailscale-User-Name", "Tailscale-User-Profile-Pic",
                   "Tailscale-Headers-Info", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto",
                   "Forwarded", "X-Real-IP", "Via")
HOTES_LOCAUX = ("127.0.0.1", "localhost", "::1", "")


def hote(host):
    """« forge.tail1234.ts.net:443 » -> « forge.tail1234.ts.net » ; « [::1]:80 » -> « ::1 »."""
    h = (host or "").strip().lower()
    if h.startswith("["):
        h = h[1:].split("]", 1)[0]
    elif h.count(":") == 1:
        h = h.split(":", 1)[0]
    return h.rstrip(".")


def relaye(headers):
    """Vrai si la requête est passée par un relais (tailscale serve ou autre proxy)."""
    if any(headers.get(k) for k in EN_TETES_RELAIS):
        return True
    h = hote(headers.get("Host"))
    return h.endswith(".ts.net") or h.endswith(".beta.tailscale.net")


def hote_local(headers):
    """L'écran local n'appelle que 127.0.0.1 / localhost (ou sans Host, HTTP/1.0)."""
    return hote(headers.get("Host")) in HOTES_LOCAUX


def client_reel(pair, headers, relais=False):
    """Adresse du vrai visiteur (clé de la limitation des essais).
    1.0.15 : X-Forwarded-For n'est cru QUE sur l'écoute réservée au relais `tailscale serve` (127.0.0.1:8790,
    que rien d'autre n'utilise) ; on prend alors le DERNIER saut (celui ajouté par tailscaled). Sur le port 80,
    n'importe quel programme local pourrait fabriquer l'en-tête : il est ignoré."""
    if relais and is_local(pair):
        xff = (headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
        # 1.0.49 (G1-10) : seule une adresse du tailnet est crue (c'est ce que tailscaled écrit). N'importe quel
        # programme local qui joint cette écoute pouvait sinon choisir une adresse neuve à chaque essai.
        if xff and len(xff) <= 45 and all(c in "0123456789abcdefABCDEF.:" for c in xff) and est_tailscale(xff):
            return xff
        return "relais"
    return pair


def est_tailscale(ip):
    """Adresse du tailnet (100.64.0.0/10 ou fd7a:115c:a1e0::/48)."""
    import ipaddress
    try:
        a = ipaddress.ip_address((ip or "").replace("::ffff:", ""))
    except ValueError:
        return False
    return a in ipaddress.ip_network("100.64.0.0/10") or a in ipaddress.ip_network("fd7a:115c:a1e0::/48")


RE_LOGIN_SALE = re.compile(r"[^A-Za-z0-9@._+-]")


def login_relais(v):
    """1.0.49 (G1-10) : Tailscale-User-Login n'est qu'un LIBELLÉ de journal (tout programme local qui joint l'écoute
    du relais peut l'écrire) : caractères sûrs seulement, 64 au plus."""
    return RE_LOGIN_SALE.sub("", str(v or ""))[:64]


def est_ip(h):
    import ipaddress
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        return False


def hote_autorise(host, noms, nom_dns=None):
    """1.0.15 (anti « DNS rebinding ») : l'en-tête Host doit désigner ce Pi.
    Acceptés : une adresse IP (une page piégée passe toujours par un NOM qu'elle contrôle), localhost,
    `noms` (nom d'hôte, anciens noms) avec ou sans .local, tout nom en .local (résolu seulement sur le réseau
    de la maison), le nom MagicDNS du tailnet et <nom>.<tailnet>.ts.net. Host absent (HTTP/1.0) : accepté."""
    h = hote(host)
    if not h:
        return True
    if est_ip(h) or h in ("localhost", "localhost.localdomain"):
        return True
    if h.endswith(".local") and len(h) > 6:
        return True
    noms = {n.lower() for n in noms if n}
    if h in noms:
        return True
    if nom_dns and h == nom_dns.lower().rstrip("."):
        return True
    if h.endswith(".ts.net") and h.split(".", 1)[0] in noms:
        return True
    return False


def egal(a, b):
    """Comparaison en temps constant de deux chaînes, sur leurs OCTETS UTF-8.
    hmac.compare_digest refuse (TypeError) deux str dont l'une n'est pas en ASCII : un en-tête fabriqué avec un
    caractère accentué aurait fait planter la requête au lieu d'être simplement refusé."""
    if not isinstance(a, str) or not isinstance(b, str):
        return False
    return hmac.compare_digest(a.encode("utf-8", "surrogatepass"), b.encode("utf-8", "surrogatepass"))


class LocalToken:
    """Confiance « écran local » : la preuve n'est pas l'adresse 127.0.0.1 (un conteneur en réseau hôte
    y arrive aussi) mais un jeton que seuls root (CLI) et le groupe du kiosque savent lire.
    Le navigateur du kiosque l'échange contre un cookie via un billet à usage unique (le jeton ne
    passe donc jamais dans la ligne de commande de Chromium).
    1.0.15 : la copie du kiosque vit dans /run/ydz-kiosk (dossier de root, groupe ydz-kiosk, 0750 ; fichier 0440),
    écrite sans jamais suivre un lien symbolique ; le cookie n'est plus le jeton lui-même mais une valeur dérivée.

    1.0.45 (audit P-01) : DEUX niveaux de confiance locale.
      - « racine » : le jeton MAÎTRE (/var/lib/ydz/jeton-local, 0600, root seul) — celui de la CLI `ydz` lancée
        avec sudo. Root peut déjà tout faire sur la tour : ce jeton ne lui donne rien de plus.
      - « écran » : le compte du kiosque (ydz-kiosk) ne reçoit plus le jeton maître mais une valeur DÉRIVÉE
        (HMAC du jeton maître), et son navigateur un cookie dérivé lui aussi. Elle suffit pour lire et pour
        les actions ordinaires, jamais pour ce qui change le code exécuté en root (voir node.preuve_forte).
    Le jeton maître a été lisible par le compte du kiosque jusqu'en 1.0.44 : il est donc TIRÉ À NOUVEAU une
    fois (marqueur FICHIER_SEPARE), sinon un kiosque compromis avant la mise à jour en garderait une copie."""
    FILE = "/var/lib/ydz/jeton-local"
    FICHIER_SEPARE = "/var/lib/ydz/jeton-local.separe"
    KIOSK_FILE = "/run/ydz-kiosk/jeton-local"
    ANCIEN_KIOSK_FILE = "/var/lib/ydz-kiosk/jeton-local"
    KIOSK_USER = "ydz-kiosk"
    BILLET_TTL = 120
    COOKIE = "ydz_local"

    def __init__(self, sys, path=FILE, kiosk_path=KIOSK_FILE, kiosk_user=KIOSK_USER, separe=FICHIER_SEPARE):
        self.sys, self.path, self.kiosk_path, self.kiosk_user = sys, path, kiosk_path, kiosk_user
        self.open = False                    # simulation seulement : 127.0.0.1 est cru sur parole (niveau « écran »)
        self.billets = {}
        self.lock = threading.Lock()
        self.renouvele = False               # vrai si le jeton maître vient d'être tiré à nouveau (séparation 1.0.45)
        tok = (sys.read(path, "") or "").strip()
        if len(tok) < 32 or not sys.exists(separe):
            # Premier démarrage, ou premier démarrage en 1.0.45 : jeton maître neuf, jamais montré au kiosque.
            self.renouvele = len(tok) >= 32
            tok = secrets.token_urlsafe(32)
            sys.write(path, tok + "\n", mode=0o600)
            sys.write(separe, "1.0.45 : jeton maître séparé de celui de l'écran\n", mode=0o600)
        self.token = tok
        self.jeton_ecran = hmac.new(tok.encode(), b"ydz:jeton-ecran", hashlib.sha256).hexdigest()
        self.cookie_valeur = hmac.new(tok.encode(), b"ydz:cookie-kiosque", hashlib.sha256).hexdigest()
        self.publish()

    def publish(self):
        """Copie DÉRIVÉE (jamais le jeton maître) lisible par le seul groupe du kiosque, dans un dossier de root.
        L'ancienne copie d'avant 1.0.15 (/var/lib/ydz-kiosk/jeton-local) contenait le jeton maître : effacée."""
        # Ce dossier appartient au compte du kiosque : root n'y fait qu'un unlink (jamais rmtree, jamais à travers
        # un lien : unlink retire le lien lui-même ; un dossier mis à la place fait simplement échouer l'appel).
        if isinstance(getattr(self.sys, "files", None), dict):          # système factice (essais, simulation)
            self.sys.files.pop(self.ANCIEN_KIOSK_FILE, None)
        else:
            try:
                os.unlink(self.ANCIEN_KIOSK_FILE)
            except OSError:
                pass
        publier = getattr(self.sys, "publier_secret", None)
        if publier is None:
            return False
        try:
            return publier(self.kiosk_path, self.jeton_ecran + "\n", self.kiosk_user)
        except OSError:
            return False

    def niveau(self, candidate):
        """« racine » (jeton maître), « ecran » (jeton dérivé du kiosque ou cookie du navigateur) ou None.
        Chaque comparaison est en temps constant ; les trois sont toujours faites (pas de sortie anticipée)."""
        if not candidate or not isinstance(candidate, str) or len(candidate) > 256:
            return None
        racine = egal(candidate, self.token)
        ecran = egal(candidate, self.jeton_ecran)
        cookie = egal(candidate, self.cookie_valeur)
        return "racine" if racine else "ecran" if (ecran or cookie) else None

    def check(self, candidate):
        return self.niveau(candidate) is not None

    def trusted(self, client, candidate):
        return is_local(client) and (self.open or self.check(candidate))

    def racine(self, client, candidate):
        """Vrai seulement pour le jeton MAÎTRE présenté depuis 127.0.0.1 (CLI root). Jamais en simulation
        « ouverte » : 127.0.0.1 sans jeton n'y vaut que l'écran."""
        return is_local(client) and self.niveau(candidate) == "racine"

    def make_billet(self):
        now = self.sys.monotonic()
        with self.lock:
            self.billets = {b: e for b, e in self.billets.items() if e > now}
            b = secrets.token_urlsafe(24)
            self.billets[b] = now + self.BILLET_TTL
        return b

    def redeem(self, billet):
        now = self.sys.monotonic()
        with self.lock:
            e = self.billets.pop(billet, None) if isinstance(billet, str) else None
        return bool(e and e > now)


# --- signature des ordres hub -> nœud (v2, 1.0.15) ------------------------------------------------------
# En-tête : X-YDZ-Sig: v2:<heure du hub>:<nonce>:<hmac>. Message signé :
#   v2 \n MÉTHODE \n nœud visé \n chemin \n heure \n nonce \n sha256(corps)
# avec une clé propre à chaque nœud, dérivée de la clé de la tour : HMAC(cle_tour, "noeud:<nom>").
# Le nœud refuse une signature pour un autre nœud, hors de ±45 s autour de SON heure, ou dont le nonce a déjà
# servi (cache anti-rejeu). Le hub signe toujours avec sa propre horloge (jamais celle annoncée par le pair).
RE_NONCE = re.compile(r"^[0-9a-f]{16,64}$")


def cle_noeud(cle_tour, noeud):
    return hmac.new(str(cle_tour).encode(), ("noeud:" + str(noeud)).encode(), hashlib.sha256).digest()


def sign(cle_tour, method, noeud, path, ts, nonce, body=b""):
    msg = "\n".join(["v2", method.upper(), noeud, path, str(int(ts)), nonce,
                     hashlib.sha256(body or b"").hexdigest()]).encode()
    return hmac.new(cle_noeud(cle_tour, noeud), msg, hashlib.sha256).hexdigest()


def nonce():
    return secrets.token_hex(12)


def sig_header(cle_tour, method, noeud, path, ts, body=b"", nonce_=None):
    n = nonce_ or nonce()
    return "v2:%d:%s:%s" % (int(ts), n, sign(cle_tour, method, noeud, path, ts, n, body))


def lire_sig(header):
    """« v2:ts:nonce:hmac » -> (ts, nonce, hmac) ou None."""
    if not isinstance(header, str) or len(header) > 200:
        return None
    p = header.split(":")
    if len(p) != 4 or p[0] != "v2" or not RE_NONCE.match(p[2]) or not re.match(r"^[0-9a-f]{64}$", p[3]):
        return None
    try:
        return int(p[1]), p[2], p[3]
    except ValueError:
        return None


class AntiRejeu:
    """Nonces vus pendant 2 x SIG_SKEW. Borné : plein (attaque), on refuse plutôt que d'oublier."""
    MAX = 4096

    def __init__(self):
        self.vus = {}
        self.lock = threading.Lock()

    def premiere_fois(self, n, now):
        with self.lock:
            if len(self.vus) >= self.MAX:
                self.vus = {k: e for k, e in self.vus.items() if e > now}
                if len(self.vus) >= self.MAX:
                    return False
            if n in self.vus and self.vus[n] > now:
                return False
            self.vus[n] = now + 2 * SIG_SKEW + 5
            return True


def verify_sig(cle_tour, header, method, noeud, path, body, now, rejeu=None, depuis=None):
    """Vrai si la signature est valable pour CE nœud, maintenant, et jamais vue (si `rejeu` est donné).
    Renvoie le nonce (chaîne vraie) en cas de succès, sinon False.
    1.0.49 (G1-12) : `depuis` = heure (murale) du démarrage du démon : une signature plus ancienne est refusée.
    Le cache des nonces vit en mémoire ; sans cela, un ordre capturé se rejouait juste après un redémarrage."""
    if not cle_tour or not noeud:
        return False
    p = lire_sig(header)
    if not p:
        return False
    ts, n, mac = p
    if abs(now - ts) > SIG_SKEW:
        return False
    if depuis is not None and ts < int(depuis):
        return False
    if not hmac.compare_digest(sign(cle_tour, method, noeud, path, ts, n, body), mac):
        return False
    if rejeu is not None and not rejeu.premiere_fois(n, now):
        return False
    return n


# --- preuve d'identité dans /api/status (1.0.15) -----------------------------------------------------------
# Le hub interroge /api/status avec une signature (nonce frais). Le nœud répond avec « preuve » =
# HMAC(clé du nœud, "status\n" + nonce + "\n" + sha256(JSON canonique du reste)). Sans preuve valable, le
# hub ne fusionne rien de ce que le pair raconte (noms, tâches, apps…).
def json_canonique(d):
    import json
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def preuve_status(cle_tour, noeud, nonce_, st):
    corps = {k: v for k, v in st.items() if k != "preuve"}
    msg = b"status\n" + nonce_.encode() + b"\n" + hashlib.sha256(json_canonique(corps)).hexdigest().encode()
    return hmac.new(cle_noeud(cle_tour, noeud), msg, hashlib.sha256).hexdigest()


def verifier_preuve(cle_tour, noeud, nonce_, st):
    p = st.get("preuve") if isinstance(st, dict) else None
    if not cle_tour or not isinstance(p, str):
        return False
    try:
        return hmac.compare_digest(preuve_status(cle_tour, noeud, nonce_, st), p)
    except (TypeError, ValueError):
        return False

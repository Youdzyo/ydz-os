"""Sondes de disponibilité (1.0.73) : « ma box, mon NAS, mon site répondent-ils ? », avec un historique. Vit sur le hub.

RIEN AU DÉPART : sans cible, ce module ne résout, ne contacte, n'écrit et ne notifie rien.

LE DÉMON EST ROOT ET SE CONNECTE À UNE ADRESSE CHOISIE. D'où des règles étroites :
  types     deux, et pas d'autre : une connexion TCP refermée aussitôt, ou une requête HTTP(S) HEAD, sans suivre de redirection ;
  cibles    12 au plus ; un nom de domaine ou une IPv4 bien formés ; ports 1 à 49151 ; un chemin simple (ni « ? », ni identifiants) ;
            jamais la tour elle-même (boucle locale, ou l'une de ses adresses), ni ses ponts Docker et leurs conteneurs (une app de la tour se
            regarde dans la Santé des apps), ni une adresse de lien local, de groupe ou réservée ;
  une fois  le nom est résolu UNE fois par sonde, l'adresse obtenue est vérifiée, et c'est elle qu'on contacte (sysapi.sonde) ;
  rythme    5 minutes au moins entre deux sondes d'une cible, 2 sondes en même temps au plus, 5 secondes chacune ;
  retour    seulement « répond ou non », le code HTTP et le temps. Aucun contenu, aucun en-tête n'est lu au-delà de la ligne d'état.
Ajouter, changer ou retirer une cible demande la preuve forte (node.py).

RÉPOND : la connexion s'ouvre (TCP), ou un code HTTP sous 500. Une redirection (3xx) ou un refus (4xx) viennent d'un serveur en marche.

HISTORIQUE : par cible et par heure (sondes réussies, sondes faites, temps cumulé), 30 jours. Fichier à part, écrit une fois par heure au
plus, seulement s'il y a des sondes, et à l'arrêt du démon.

ALERTE (type « sonde », décochée au départ) : deux échecs de suite pour « ne répond plus », une réussite pour « répond de nouveau ». Si
plusieurs cibles tombent ensemble, un seul message : c'est sans doute la connexion de la tour. A73-10 : à la 3e fois qu'une cible change d'état
en une heure, UN message « instable », puis plus rien sur elle pendant 6 heures (l'historique, lui, continue).

DONNÉES 4G : chaque cible hors de la maison coûte un peu ; `cout` l'estime par jour, et la page « Données » le reprend. En économie de
données, ces cibles-là passent à une sonde par heure.
"""
import ipaddress
import json
import re
import secrets
import threading

from .core import ApiError
from .ecran_vivant import Debit, champs, nettoyer_texte
from .horloge import RE_ID, entier

CLE = "sondes"
FICHIER = "/var/lib/ydz/sondes.json"
CIBLES_MAX, NOM_MAX = 12, 30
INTERVALLES = (5, 10, 15, 30, 60)          # minutes
PORTS = (1, 49151)
EN_MEME_TEMPS = 2
DELAI_S = 5.0
HEURES = 30 * 24
ECRITURE_S = 3600
RATES = 2                                  # échecs de suite avant de dire « ne répond plus »
GROUPE_S = 90                              # des chutes si rapprochées font un seul message
INSTABLE_N, INSTABLE_S, SILENCE_S = 3, 3600, 6 * 3600
ECO_MIN = 60
OCTETS = {"tcp": 500, "http": 1300, "https": 7500}        # une sonde, nom compris (ordre de grandeur)
RE_ETIQUETTE = re.compile(r"(?!-)[a-z0-9_-]{1,63}(?<!-)")
RE_CHEMIN = re.compile(r"/[A-Za-z0-9/._~%-]{0,199}")
PONT_DOCKER = ipaddress.ip_network("172.17.0.0/16")
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
LOCAUX = (".local", ".lan", ".home", ".box", ".internal", ".home.arpa")
ACTIONS = {"cible": {"id", "nom", "type", "adresse", "port", "intervalle_min", "actif"}, "supprimer": {"id"}}


def lire_hote(v):
    """Un nom de domaine ou une IPv4, en minuscules ; ApiError(400) sinon."""
    h = v.strip().lower().rstrip(".") if isinstance(v, str) and len(v) <= 300 else ""
    if re.fullmatch(r"[0-9.]+", h):
        try:
            return str(ipaddress.IPv4Address(h))
        except ValueError:
            h = ""
    if not h or len(h) > 253 or not h.isascii() or not all(RE_ETIQUETTE.fullmatch(x) for x in h.split(".")) or re.fullmatch(r"(0x)?[0-9a-f]+", h.split(".")[-1]) and \
            h.split(".")[-1][:1].isdigit():
        raise ApiError(400, "Adresse mal formée : un nom (nas.local, exemple.fr) ou une adresse comme 192.168.1.1.", "adresse")
    return h


def lire_url(v):
    """« https://exemple.fr:8443/page » -> (tls, hôte, port, chemin). Http et https seulement ; ni identifiants, ni « ? », ni « # »."""
    m = re.fullmatch(r"(https?)://([^/:@?#\s\\]+)(?::([0-9]{1,5}))?(/[^\s]*)?", v.strip(), re.I) if isinstance(v, str) and len(v) <= 500 else None
    if not m:
        raise ApiError(400, "Une adresse web qui commence par http:// ou https://, sans mot de passe ni « ? ».", "adresse")
    chemin = m.group(4) or "/"
    if not RE_CHEMIN.fullmatch(chemin):
        raise ApiError(400, "Le chemin de l'adresse a un caractère non permis (lettres, chiffres, « / . _ ~ % - »).", "adresse")
    tls = m.group(1).lower() == "https"
    return tls, lire_hote(m.group(2)), lire_port(int(m.group(3)) if m.group(3) else 443 if tls else 80), chemin


def lire_port(v):
    if not entier(v, *PORTS):
        raise ApiError(400, "Un port de %d à %d." % PORTS, "port")
    return v


def permise(ip):
    """L'adresse RÉSOLUE peut-elle être contactée ? Revu à chaque sonde : un nom peut changer de réponse."""
    try:
        a = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    return not (a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified or a.is_reserved or a in ipaddress.ip_network("0.0.0.0/8"))


ICI = "c'est la tour elle-même, ou une de ses apps : regarde la Santé des apps"
RE_PONT = re.compile(r"(?:docker|br-|veth|virbr|cni|podman)")


def chez_la_tour(sys, ip):
    """A73-09 : `ip` est-elle une adresse de la tour (table « local » du noyau), ou dans un réseau de conteneurs (route vers un pont) ? Deux petits
    fichiers de /proc relus à chaque sonde : aucune commande. Le réseau de la maison (celui de la route par défaut) n'est jamais un pont de ce genre."""
    a = ipaddress.IPv4Address(ip)
    vu = None
    siennes = {sys.primary_ip()}
    for l in (sys.read("/proc/net/fib_trie", "", maxi=512 * 1024) or "").splitlines():
        m = re.match(r"\s*\|-- ([0-9.]{7,15})\s*$", l)
        if m:
            vu = m.group(1)
        elif "/32 host LOCAL" in l and vu:
            siennes.add(vu)
    if ip in siennes:
        return True
    lignes = [l.split() for l in (sys.read("/proc/net/route", "", maxi=128 * 1024) or "").splitlines()[1:]]
    lignes = [l for l in lignes if len(l) >= 8 and all(re.fullmatch(r"[0-9A-Fa-f]{8}", l[k]) for k in (1, 7))]
    dehors, maison = {l[0] for l in lignes if l[1] == "00000000"}, False
    for l in lignes:
        dest, masque = (int.from_bytes(bytes.fromhex(l[k])[::-1], "big") for k in (1, 7))
        maison = maison or bool(masque) and l[0] in dehors and int(a) & masque == dest
        if masque and l[0] not in dehors and int(a) & masque == dest and (RE_PONT.match(l[0]) or re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", l[0]) and sys.exists("/sys/class/net/%s/bridge" % l[0])):
            return True
    return a in PONT_DOCKER and not maison                   # le réseau par défaut de Docker, même quand la table n'a pas pu être lue


class Sondes:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.debit = Debit(self.sys.monotonic, maxi=20, fenetre=3600)      # chaque changement de cible relance une sonde
        self.reel = type(self.sys).__name__ == "System"      # simulation et essais : aucune connexion, sauf si l'essai le demande
        self.fil = lambda f: threading.Thread(target=f, name="ydz-sonde", daemon=True).start()
        self.depart = self.sys.monotonic()
        self.vus = {}                      # id -> {"cle", "du": monotone de la prochaine, "ok", "code", "ms", "t", "rates", "tombee", "ip"}
        self.faites = {}                   # cible (type, adresse, port) -> monotone de sa dernière sonde : ni la retirer, ni la couper, ni la
        #                                    recréer ne donne une sonde de plus avant 5 minutes
        self.en_cours = set()
        self.tombees = []                  # [(monotone, id)] : chutes à dire
        self.h = None                      # id -> {"cle", "heures": {heure (epoch // 3600): [ok, n, ms]}} ; chargé à la première cible
        self._sale, self._ecrit = False, self.sys.monotonic()

    # ------------------------------------------------------------------------------------- les cibles
    def cibles(self):
        d = self.state.get(CLE)
        l = d.get("cibles") if isinstance(d, dict) and isinstance(d.get("cibles"), list) else []
        out = []
        for x in l[:CIBLES_MAX]:
            try:
                if RE_ID.fullmatch(x["id"]) and all(y["id"] != x["id"] for y in out):
                    out.append(dict(self._valider(x), id=x["id"]))
            except (KeyError, TypeError, ApiError):
                continue                                     # une entrée abîmée saute
        return out

    @staticmethod
    def _valider(x):
        """Une cible, vérifiée champ par champ (venue d'un client, de l'état gardé ou d'un import : le même chemin)."""
        nom = nettoyer_texte(x.get("nom"), NOM_MAX, "nom")
        t = x.get("type")
        if not isinstance(t, str) or t not in ("tcp", "http"):
            raise ApiError(400, "Type de sonde : tcp (un port) ou http (une page web).", "type")
        if t == "http":
            if x.get("port") is not None:
                raise ApiError(400, "Le port d'une page web se met dans son adresse (https://nas.local:5001).", "port")
            tls, hote, port, chemin = lire_url(x.get("adresse"))
            adresse, port = "%s://%s%s%s" % ("https" if tls else "http", hote, "" if port == (443 if tls else 80) else ":%d" % port, chemin), None
        else:
            adresse, port = lire_hote(x.get("adresse")), lire_port(x.get("port"))
        i = x.get("intervalle_min", 5)
        if type(i) is not int or i not in INTERVALLES:
            raise ApiError(400, "Une sonde toutes les %s minutes." % ", ".join(map(str, INTERVALLES)), "intervalle_min")
        if not isinstance(x.get("actif", True), bool):
            raise ApiError(400, "« actif » doit valoir vrai ou faux.", "actif")
        return {"nom": nom, "type": t, "adresse": adresse, "port": port, "intervalle_min": i, "actif": x.get("actif", True)}

    @staticmethod
    def _cle(c):
        return "%s %s %s" % (c["type"], c["adresse"], c["port"])

    @staticmethod
    def _hote(c):
        return lire_url(c["adresse"])[1] if c["type"] == "http" else c["adresse"]

    def efface(self, b):
        """Cette demande ferait-elle perdre un historique ? Retirer une cible qui en a un, ou changer son adresse (bons.py). Ne lève jamais."""
        i = b.get("id")
        with self.lock:
            c = next((x for x in self.cibles() if x["id"] == i), None) if isinstance(i, str) else None
            h = self._charger().get(i) if c else None
            if not h or not h["heures"]:
                return False
            if b.get("action") != "cible":
                return b.get("action") == "supprimer"
            try:
                return self._cle(self._valider(dict(c, **{k: v for k, v in b.items() if k in ("nom", "type", "adresse", "port")}))) != h["cle"]
            except ApiError:
                return False                                 # la route dira ce qui ne va pas

    def agir(self, b, client=None):
        """POST /api/sondes (preuve forte vérifiée par la route)."""
        a = champs(b, ACTIONS)
        with self.lock:
            l = self.cibles()
            avant = None
            if "id" in b or a == "supprimer":
                avant = next((x for x in l if x["id"] == b.get("id")), None)
                if avant is None:
                    raise ApiError(404, "Cette cible n'existe plus.", "inconnu_id")
            if a == "supprimer":
                l = [x for x in l if x is not avant]
                self.vus.pop(avant["id"], None)
                if self._charger().pop(avant["id"], None):
                    self._sale = True
            else:
                self.debit.compter(client)
                if avant is None and len(l) >= CIBLES_MAX:
                    raise ApiError(409, "Déjà %d cibles : retires-en une d'abord." % CIBLES_MAX, "plein")
                c = self._valider(dict(avant or {}, **{k: v for k, v in b.items() if k not in ("action", "id")}))
                i = avant["id"] if avant else secrets.token_hex(4)
                while avant is None and any(x["id"] == i for x in l):
                    i = secrets.token_hex(4)
                c["id"] = i
                h = self._hote(c)
                if re.fullmatch(r"[0-9.]+", h) and (not permise(h) or chez_la_tour(self.sys, h)):      # une adresse écrite en chiffres se juge tout de suite
                    raise ApiError(400, "Cette adresse n'est pas permise : %s." % (ICI if permise(h) else "adresse réservée"), "adresse")
                l = [c if x is avant else x for x in l] if avant else l + [c]
            self.state.set(CLE, {"cibles": l})
            if not l:                                        # plus une cible : plus d'historique non plus
                self.sauver(force=True)
        return self.status()

    # ------------------------------------------------------------------------------------- l'historique
    def _charger(self):
        if self.h is None:
            self.h = {}
            try:
                d = json.loads(self.sys.read(FICHIER, "", maxi=2 * 1024 * 1024) or "{}")
            except (OSError, ValueError, RecursionError):
                d = {}
            for i, x in list(d.items())[:CIBLES_MAX] if isinstance(d, dict) else ():
                if RE_ID.fullmatch(i) and isinstance(x, dict) and isinstance(x.get("cle"), str) and isinstance(x.get("heures"), dict):
                    h = {int(k): v for k, v in list(x["heures"].items())[:2 * HEURES] if re.fullmatch(r"[0-9]{1,8}", k) and isinstance(v, list) and len(v) == 3
                         and all(entier(y, 0, 10 ** 9) for y in v) and v[0] <= v[1]}
                    self.h[i] = {"cle": x["cle"][:600], "heures": h}
        return self.h

    def _noter(self, c, ok, ms):
        h = self._charger()
        x = h.get(c["id"])
        if x is None or x["cle"] != self._cle(c):            # une autre adresse : un autre historique
            x = h[c["id"]] = {"cle": self._cle(c), "heures": {}}
        k = int(self.sys.now() // 3600)
        v = x["heures"].setdefault(k, [0, 0, 0])
        v[0] += ok
        v[1] += 1
        v[2] += ms if ok else 0
        if len(x["heures"]) > HEURES:
            for vieux in sorted(x["heures"])[:-HEURES]:
                del x["heures"][vieux]
        self._sale = True

    def sauver(self, force=False):
        with self.lock:
            mono = self.sys.monotonic()
            if not self._sale or not force and mono - self._ecrit < ECRITURE_S:
                return False
            self._sale, self._ecrit = False, mono
            ids = {c["id"] for c in self.cibles()}
            try:
                self.sys.write(FICHIER, json.dumps({i: {"cle": x["cle"], "heures": {str(k): v for k, v in x["heures"].items()}} for i, x in (self.h or {}).items() if i in ids},
                                                   ensure_ascii=False, separators=(",", ":")), mode=0o600)
            except Exception:                                # noqa: BLE001
                return False
            return True

    def _bilan(self, i, heures):
        """Disponibilité (%) et temps moyen sur les `heures` dernières heures ; None sans sonde."""
        x, k = self._charger().get(i), int(self.sys.now() // 3600)
        l = [v for h, v in (x["heures"].items() if x else ()) if k - heures < h <= k]
        ok, n, ms = (sum(v[j] for v in l) for j in range(3))
        return {"n": n, "pct": round(100.0 * ok / n, 2) if n else None, "ms": int(round(ms / ok)) if ok else None}

    # ------------------------------------------------------------------------------------- le rythme
    def _internet(self, c):
        """Une cible hors de la maison ? D'après la dernière adresse obtenue ; à défaut, d'après son nom."""
        ip = (self.vus.get(c["id"]) or {}).get("ip")
        h = self._hote(c)
        if re.fullmatch(r"[0-9.]+", h):
            ip = h
        if ip:                                               # A73-11 : 100.64.0.0/10 : un appareil Tailscale, joint par Internet
            a = ipaddress.IPv4Address(ip)
            return a.is_global or a in TAILSCALE
        return "." in h and not h.endswith(LOCAUX)

    def _intervalle(self, c):
        return max(c["intervalle_min"], ECO_MIN if self._internet(c) and self.hub.economie() else 0)

    def cout(self, c=None):
        """Octets par jour, estimés, des cibles actives hors de la maison (ou d'une seule)."""
        n = 0
        for x in [c] if c else self.cibles():
            if x["actif"] and self._internet(x):
                n += 1440 // self._intervalle(x) * OCTETS["tcp" if x["type"] == "tcp" else x["adresse"].split(":")[0]]
        return n

    def tick(self):
        """Boucle du hub (toutes les 2 s). Ne lève jamais."""
        try:
            l = [c for c in self.cibles() if c["actif"]]
            if not l and not self.vus:
                return
            mono = self.sys.monotonic()
            with self.lock:
                self.vus = {i: v for i, v in self.vus.items() if any(c["id"] == i for c in l)}
                for n, c in enumerate(l):
                    v = self.vus.get(c["id"])
                    if v is None or v["cle"] != self._cle(c):
                        v = self.vus[c["id"]] = {"cle": self._cle(c), "du": max(mono + 5 * n, self.depart + 30 + 5 * n, self.faites.get(self._cle(c), -1e9) + INTERVALLES[0] * 60), "rates": 0, "tombee": False, "ok": None, "code": None,
                                                 "ms": None, "t": None, "ip": None}
                    if v["du"] <= mono and c["id"] not in self.en_cours and len(self.en_cours) < EN_MEME_TEMPS:
                        v["du"] = mono + max(5, self._intervalle(c)) * 60
                        if self.reel:
                            self.en_cours.add(c["id"])
                            self.faites = {k: t for k, t in self.faites.items() if mono - t < INTERVALLES[0] * 60}
                            self.faites[self._cle(c)] = mono
                            self.fil(lambda c=c: self._sonder(c))
                for i, v in self.vus.items():                # fin d'un silence : si elle est toujours à terre, c'est dit
                    if v.get("silence") and mono >= v["silence"]:
                        v["silence"] = 0
                        if v["tombee"]:
                            self.tombees.append((mono, i))
                self._dire_chutes(mono)
            self.sauver()
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : sondes : %r" % ex, flush=True)

    def _sonder(self, c):
        """Une sonde : un nom, une adresse, une connexion. Dans un fil à part."""
        r, ip, raison = None, None, "ne répond pas"
        try:
            http = None
            if c["type"] == "http":
                tls, hote, port, chemin = lire_url(c["adresse"])
                http = {"tls": tls, "hote": hote, "chemin": chemin}
            else:
                hote, port = c["adresse"], c["port"]
            ip = hote if re.fullmatch(r"[0-9.]+", hote) else self.sys.resolve(hote)      # la seule résolution de cette sonde
            if not ip:
                raison = "nom introuvable"
            elif not permise(ip):
                raison, ip = "adresse non permise", None
            elif chez_la_tour(self.sys, ip):
                raison, ip = ICI, None
            else:
                r = self.sys.sonde(ip, port, http, DELAI_S)
        except Exception:                                    # noqa: BLE001
            r = None
        finally:
            with self.lock:
                self.en_cours.discard(c["id"])
                self._resultat(c, r, ip, raison)

    def _resultat(self, c, r, ip, raison):
        """(sous self.lock)"""
        v = self.vus.get(c["id"])
        if v is None or v["cle"] != self._cle(c):            # retirée ou changée pendant la sonde
            return
        ok = r is not None and r[0] < 500
        v.update(ok=ok, code=r[0] or None if r else None, ms=r[1] if r else None, t=int(self.sys.now()), ip=ip or v["ip"], raison=None if ok else
                 "erreur du serveur (%d)" % r[0] if r else raison)
        self._noter(c, ok, r[1] if ok else 0)
        if ok:
            if v["tombee"]:
                v["tombee"] = False
                self.tombees = [x for x in self.tombees if x[1] != c["id"]]
                if not self._change(c, v) and v.pop("dit", False):
                    self._alerter("ok", "« %s » répond de nouveau" % c["nom"], ("sonde", "ok", c["id"]))
            v["rates"] = 0
        else:
            v["rates"] += 1
            if v["rates"] >= RATES and not v["tombee"]:
                v["tombee"] = True
                if not self._change(c, v):
                    self.tombees.append((self.sys.monotonic(), c["id"]))

    def _change(self, c, v):
        """(sous self.lock) A73-10 : la cible vient de tomber ou de revenir. Vrai si rien d'autre ne doit être dit (instable, ou silence en cours)."""
        t = self.sys.monotonic()
        if t < v.get("silence", 0):
            return True
        l = v["change"] = [x for x in v.get("change", []) if t - x < INSTABLE_S] + [t]
        if len(l) < INSTABLE_N:
            return False
        v["silence"], v["change"] = t + SILENCE_S, []
        v.pop("dit", None)
        self.tombees = [x for x in self.tombees if x[1] != c["id"]]
        self._alerter("warn", "« %s » est instable : %d changements en une heure. Plus de message sur cette cible pendant 6 heures." % (c["nom"], INSTABLE_N), ("sonde", "instable", c["id"]))
        return True

    def _dire_chutes(self, mono):
        """(sous self.lock) Un message par chute, ou un seul pour toutes celles d'une même minute et demie."""
        if not self.tombees or mono - self.tombees[0][0] < GROUPE_S:
            return
        ids = [i for _, i in self.tombees]
        self.tombees = []
        l = [c for c in self.cibles() if c["id"] in ids and c["id"] in self.vus]
        if not l:
            return
        texte = "« %s » ne répond plus" % l[0]["nom"] if len(l) == 1 else \
            "%d cibles ne répondent plus (%s%s) : peut-être la connexion de la tour" % (len(l), ", ".join("« %s »" % c["nom"] for c in l[:3]), "…" if len(l) > 3 else "")
        if self._alerter("warn", texte, ("sonde", "chute") + tuple(sorted(c["id"] for c in l))):
            for c in l:
                self.vus[c["id"]]["dit"] = True

    def alerte_voulue(self):
        return self.hub.notifs.reglages()["types"].get("sonde") is True

    def _alerter(self, niveau, texte, cle):
        """Rien, nulle part, tant que Justin n'a pas coché ce type d'alerte."""
        if not self.alerte_voulue():
            return False
        self.hub.alerte("sonde", niveau, texte, cle_limite=cle)
        return True

    # ------------------------------------------------------------------------------------- ce que l'interface lit
    def status(self):
        with self.lock:
            l = []
            for c in self.cibles():
                v = self.vus.get(c["id"]) or {}
                h, k = (self._charger().get(c["id"]) or {"heures": {}})["heures"], int(self.sys.now() // 3600)
                l.append(dict(c, etat="arretee" if not c["actif"] else "attente" if v.get("ok") is None else "ok" if v["ok"] else "ko", code=v.get("code"), ms=v.get("ms"), t=v.get("t"),
                              raison=v.get("raison"), internet=self._internet(c), intervalle_reel_min=self._intervalle(c), cout_jour=self.cout(c),
                              bilans={"j1": self._bilan(c["id"], 24), "j7": self._bilan(c["id"], 168), "j30": self._bilan(c["id"], HEURES)},
                              # les 24 dernières heures : [réussies, faites, temps moyen], la plus ancienne d'abord ; None sans sonde
                              heures=[[x[0], x[1], x[2] // x[0] if x[0] else None] if (x := h.get(k - 23 + j)) else None for j in range(24)]))
            return {"cibles": l, "alerte": self.alerte_voulue(), "cout_jour": self.cout(), "economie": self.hub.economie(), "intervalles": list(INTERVALLES),
                    "bornes": {"cibles": CIBLES_MAX, "nom": NOM_MAX, "ports": list(PORTS)}}

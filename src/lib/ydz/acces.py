"""Accès à distance (1.0.12) : de vraies adresses HTTPS dans le tailnet, avec `tailscale serve`.

  https://forge.tailXXXX.ts.net/          -> YDZ (http://127.0.0.1:8790, écoute dédiée au relais)
  https://forge.tailXXXX.ts.net:18437/    -> Home Assistant (http://127.0.0.1:8123)

1.0.45 : chaque app a son PROPRE port HTTPS, pris dans une plage réservée (18400-18799), jamais le port que
l'app publie avec Docker. Avant, `tailscale serve --https=8123` réservait le port 8123 sur l'adresse Tailscale du
Pi ; après un redémarrage, tailscaled le reprenait AVANT Docker, et le conteneur ne démarrait plus (« port is
already allocated »). Le port d'une app est déterministe (empreinte de « nœud:app » dans la plage, puis la place
libre suivante) et gardé dans l'état : il ne change pas d'un redémarrage à l'autre. Les anciennes règles
« même port » sont retirées à la première application (démarrage du démon, ou changement du réglage).

Uniquement `tailscale serve` (visible des appareils du tailnet de Justin) : JAMAIS `tailscale funnel`, rien
n'est publié sur Internet. YDZ ne touche qu'aux ports qu'il a lui-même configurés (liste gardée dans l'état) :
une configuration `serve` faite à la main sur d'autres ports reste en place.

`tailscale serve` ne relaie que vers 127.0.0.1 : pour une app installée sur un autre nœud (vault, pulse), un
petit relais TCP écoute sur 127.0.0.1:47100+ (jamais sur le réseau) et passe les octets au nœud.

Prérequis dans la console Tailscale (DNS) : MagicDNS et « HTTPS Certificates ». Sans eux, `tailscale serve`
attendrait une confirmation interactive : on vérifie donc `CertDomains` dans `tailscale status --json`
avant de lancer quoi que ce soit.

1.0.58 : la clé d'un appareil Tailscale expire (180 jours par défaut) ; ce jour-là, l'accès à distance tombe sans
prévenir. Sa date (`Self.KeyExpiry`, absente si l'expiration est désactivée pour la machine) est lue dans le MÊME
`tailscale status --json` que ci-dessus (aucune commande de plus), retenue au plus une fois par heure, montrée dans
Accès à distance, et une alerte part à 14 jours, 3 jours et le jour même (une seule fois chacune, même après un
redémarrage : paliers gardés dans l'état).
"""
import calendar
import hashlib
import json
import re
import select
import socket
import threading
import time

from .core import ApiError

CONSOLE_DNS = "https://login.tailscale.com/admin/dns"
# 1.0.58 : page « Machines » de la console (rouvrir la session de la tour, ou désactiver l'expiration de sa clé).
# Adresse fixe, jamais une adresse venue de tailscale ou du client.
CONSOLE_MACHINES = "https://login.tailscale.com/admin/machines"
CLE_RELUE_S = 3600                    # la date d'expiration est retenue au plus une fois par heure
PALIERS_CLE = ((0, 86400, "crit"), (3, 3 * 86400, "warn"), (14, 14 * 86400, "warn"))   # (jours, seuil, niveau)
RE_DATE_TS = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$")
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
        "décembre")
PORT_YDZ = 443
PORT_RELAIS = 8790   # 1.0.15 : écoute dédiée (127.0.0.1) où `tailscale serve` pointe ; X-Forwarded-For y est fiable
RELAIS_BASE = 47100
PORTS_INTERDITS = {22, 53, 80, 445, 7681, 8787}

# 1.0.16 : espace visiteurs publié sur Internet via `tailscale funnel`. Le funnel ne doit JAMAIS viser
# ydzd (port 80), le port des nœuds (8787), le terminal (7681) ni une app : seulement le petit serveur
# « visiteur », isolé, en lecture seule, sur 127.0.0.1:8090. Le port public est 8443 (un des trois ports
# autorisés par Tailscale pour un funnel : 443, 8443, 10000) et jamais le 443 d'YDZ.
PORT_VISITEUR = 8090
PORT_FUNNEL = 8443
FUNNEL_CIBLE = "http://127.0.0.1:%d" % PORT_VISITEUR
# Ports qu'un funnel ne doit jamais viser (ydzd, nœuds, terminal). Les ports d'app sont refusés en plus
# par la liste blanche : la seule cible permise est FUNNEL_CIBLE, donc tout autre port est écarté d'office.
PORTS_FUNNEL_INTERDITS = {80, 443, 8787, 7681}

# 1.0.45 : plage des ports HTTPS des apps dans le tailnet. Sous la plage éphémère de Linux (32768-60999 : jamais un
# port pris au hasard par une connexion sortante), hors des ports du système et du catalogue (vérifié par l'essai
# 1.0.45-acces et, à l'exécution, contre les ports réellement déclarés par chaque app).
PLAGE_HTTPS = (18400, 18799)
# Ports que `tailscale serve` ne doit JAMAIS prendre : système, ydzd, terminal, relais, visiteur, funnel.
PORTS_SYSTEME = PORTS_INTERDITS | {PORT_YDZ, PORT_RELAIS, PORT_VISITEUR, PORT_FUNNEL, 41641}
RE_CIBLE = re.compile(r"^(http|https\+insecure)://127\.0\.0\.1:([0-9]{1,5})$")
RE_NOM = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")          # nom de nœud et identifiant d'app (cf. apps.RE_ID)
RE_PORT_COMPOSE = re.compile(r"""(?m)^\s*-\s*["']?(?:[0-9.]+:)?([0-9]{1,5})(?:-[0-9]{1,5})?:[0-9]{1,5}""")


def port_valide(p):
    return isinstance(p, int) and not isinstance(p, bool) and 0 < p < 65536


def dans_plage(p):
    return port_valide(p) and PLAGE_HTTPS[0] <= p <= PLAGE_HTTPS[1]


def port_cible(cible):
    """Port d'une cible « http://127.0.0.1:PORT » strictement formée, sinon None."""
    m = RE_CIBLE.match(cible) if isinstance(cible, str) else None
    if not m:
        return None
    p = int(m.group(2))
    return p if port_valide(p) else None


def port_prefere(cle):
    """Place « naturelle » d'une app dans la plage : empreinte SHA-256 de « nœud:app » (stable partout)."""
    n = PLAGE_HTTPS[1] - PLAGE_HTTPS[0] + 1
    return PLAGE_HTTPS[0] + int(hashlib.sha256(cle.encode("utf-8")).hexdigest()[:8], 16) % n


def choisir_port(cle, pris, interdits):
    """Premier port libre à partir de la place naturelle (on fait le tour de la plage). None si tout est pris."""
    n = PLAGE_HTTPS[1] - PLAGE_HTTPS[0] + 1
    depart = port_prefere(cle) - PLAGE_HTTPS[0]
    for i in range(n):
        p = PLAGE_HTTPS[0] + (depart + i) % n
        if p not in pris and p not in interdits:
            return p
    return None


def ports_publies(catalogue, lire_compose=None):
    """Tous les ports qu'une app du catalogue peut publier (déclarés, page web, et ceux écrits dans son compose)."""
    out = set()
    for app_id, app in (catalogue or {}).items():
        for p in app.get("ports") or []:
            if isinstance(p, dict) and port_valide(p.get("port")):
                out.add(p["port"])
        web = app.get("web") or {}
        if port_valide(web.get("port")):
            out.add(web["port"])
        if lire_compose:
            for m in RE_PORT_COMPOSE.finditer(lire_compose(app_id) or ""):
                p = int(m.group(1))
                if port_valide(p):
                    out.add(p)
    return out


def _port_de_cible(cible):
    """Extrait le port d'une cible « http://127.0.0.1:PORT » ; None si illisible."""
    try:
        return int(str(cible).rsplit(":", 1)[1].split("/", 1)[0])
    except (IndexError, ValueError):
        return None


def funnel_autorise(https_port, cible):
    """Vrai seulement pour l'unique funnel permis : 8443 (public) -> le serveur visiteur en loopback.
    Tout le reste est refusé — en particulier un funnel qui viserait :80, :8787, :7681 ou un port d'app
    (aucun d'eux n'égale le port du serveur visiteur, donc la liste blanche les écarte)."""
    if https_port != PORT_FUNNEL:
        return False
    if _port_de_cible(cible) in PORTS_FUNNEL_INTERDITS:
        return False
    return cible == FUNNEL_CIBLE


def commande_funnel(actif):
    """Commande `tailscale funnel` d'activation (en arrière-plan) ou de coupure, sur le seul port permis."""
    if actif:
        return ["tailscale", "funnel", "--bg", "--https=%d" % PORT_FUNNEL, FUNNEL_CIBLE]
    return ["tailscale", "funnel", "--https=%d" % PORT_FUNNEL, "off"]


def lire_funnel(texte):
    """`tailscale funnel status --json` -> True si le funnel permis (8443 -> visiteur) est bien en place."""
    try:
        d = json.loads(texte or "") or {}
    except ValueError:
        return False
    for hote, web in (d.get("Web") or {}).items():
        try:
            port = int(hote.rsplit(":", 1)[1])
        except (IndexError, ValueError):
            continue
        if port != PORT_FUNNEL:
            continue
        for h in ((web or {}).get("Handlers") or {}).values():
            if h.get("Proxy") == FUNNEL_CIBLE:
                return True
    return False


def lire_expiration(v):
    """`Self.KeyExpiry` (texte RFC 3339 écrit par tailscale) -> heure Unix, ou None (absente, date nulle « 0001-01-01 »,
    illisible ou farfelue : expiration désactivée ou inconnue). Ne lève jamais."""
    if not isinstance(v, str) or len(v) > 40:
        return None
    m = RE_DATE_TS.match(v.strip())
    if not m:
        return None
    a, mo, j, h, mi, se = (int(x) for x in m.groups()[:6])
    if not (2000 <= a <= 2200 and 1 <= mo <= 12 and h <= 23 and mi <= 59 and se <= 60):
        return None
    if not 1 <= j <= calendar.monthrange(a, mo)[1]:         # A58-08 : pas de « 31 février »
        return None
    try:
        t = calendar.timegm((a, mo, j, h, mi, min(se, 59), 0, 0, 0))
    except (ValueError, OverflowError):
        return None
    z = m.group(7)
    if z != "Z":
        if int(z[1:3]) > 14 or int(z[4:6]) > 59:
            return None
        signe = 1 if z[0] == "+" else -1
        t -= signe * (int(z[1:3]) * 3600 + int(z[4:6]) * 60)
    return int(t)


def date_fr(t):
    """« 20 décembre » (heure locale de la tour)."""
    lt = time.localtime(t)
    return "%d %s" % (lt.tm_mday, MOIS[lt.tm_mon - 1])


def lire_statut(texte):
    """`tailscale status --json` -> faits utiles (sans les pairs)."""
    try:
        d = json.loads(texte or "")
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    # 1.0.58 (A58-08) : chaque champ est vérifié (type, longueur) : une sortie farfelue ne lève jamais
    def texte(v, n=253):
        return v[:n] if isinstance(v, str) else ""

    def liste(v):
        return v if isinstance(v, list) else []
    moi = d.get("Self") if isinstance(d.get("Self"), dict) else {}
    nom = texte(moi.get("DNSName")).rstrip(".").lower()
    tn = d.get("CurrentTailnet") if isinstance(d.get("CurrentTailnet"), dict) else {}
    magic = tn.get("MagicDNSEnabled")
    if not isinstance(magic, bool):
        magic = bool(texte(d.get("MagicDNSSuffix")))
    certs = [c[:253].rstrip(".").lower() for c in liste(d.get("CertDomains"))[:16] if isinstance(c, str)]
    ips = [ip[:45] for ip in liste(moi.get("TailscaleIPs"))[:4] if isinstance(ip, str)]
    etat = d.get("BackendState") if isinstance(d.get("BackendState"), str) else None
    return {"etat": etat[:32] if etat else None, "nom_dns": nom or None, "magicdns": magic,
            "certificats": bool(certs) and (not nom or nom in certs), "ip": ips[0] if ips else None,
            "tailnet": texte(tn.get("Name"), 100) or None, "cle_expire": lire_expiration(moi.get("KeyExpiry"))}


def lire_serve(texte):
    """`tailscale serve status --json` -> {port: cible} pour la racine « / » de chaque port HTTPS."""
    try:
        d = json.loads(texte or "") or {}
    except ValueError:
        return {}
    out = {}
    for hote, web in (d.get("Web") or {}).items():
        try:
            port = int(hote.rsplit(":", 1)[1])
        except (IndexError, ValueError):
            continue
        h = ((web or {}).get("Handlers") or {}).get("/") or {}
        if h.get("Proxy"):
            out[port] = h["Proxy"]
    return out


CIBLE_YDZ = "http://127.0.0.1:%d" % PORT_RELAIS


def commande_serve(port, cible, interdits=()):
    """Commande d'ajout (tailnet seulement, en arrière-plan, persistante). Liste d'arguments, jamais de shell.
    1.0.45 : seules deux formes sont permises —
      * 443 -> l'écoute dédiée au relais de YDZ (127.0.0.1:8790) ;
      * un port de PLAGE_HTTPS -> une cible 127.0.0.1:PORT strictement formée, hors ports du système,
        et jamais un port que publie une app (`interdits`) : sinon tailscaled le prendrait avant Docker.
    Jamais de `funnel` ici (rien n'est publié sur Internet)."""
    if port == PORT_YDZ and port_valide(port):
        if cible != CIBLE_YDZ:
            raise ValueError("cible refusée pour le port %d : %r" % (port, cible))
    elif not dans_plage(port) or port in PORTS_SYSTEME or port in set(interdits):
        raise ValueError("port refusé : %r" % (port,))
    pc = port_cible(cible)
    if pc is None or pc in PORTS_INTERDITS:
        raise ValueError("cible refusée : %r" % (cible,))
    return ["tailscale", "serve", "--bg", "--https=%d" % port, cible]


def commande_off(port):
    if not port_valide(port):
        raise ValueError("port refusé : %r" % (port,))
    return ["tailscale", "serve", "--https=%d" % port, "off"]


def raison(st, installe=True):
    if not installe:
        return "Tailscale n'est pas installé sur ce Pi."
    if not st:
        return "Tailscale ne répond pas sur ce Pi (sudo systemctl status tailscaled)."
    if st["etat"] != "Running":
        return "Tailscale est déconnecté sur ce Pi (sudo tailscale up)."
    if not st["magicdns"] or not st["nom_dns"]:
        return "MagicDNS est désactivé dans la console Tailscale."
    if not st["certificats"]:
        return "Les certificats HTTPS ne sont pas activés dans la console Tailscale."
    return None


class Relais:
    """Relais TCP 127.0.0.1:port_local -> ip:port (une app d'un autre nœud). Jamais sur le réseau."""

    def __init__(self, port_local, ip, port):
        self.port_local, self.ip, self.port = port_local, ip, port
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port_local))
        self.srv.listen(16)
        self.ouvert = True
        threading.Thread(target=self._accepter, name="ydz-relais-%d" % port_local, daemon=True).start()

    def _accepter(self):
        while self.ouvert:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._pomper, args=(c,), daemon=True).start()

    def _pomper(self, c):
        try:
            d = socket.create_connection((self.ip, self.port), timeout=5)
        except OSError:
            c.close()
            return
        d.settimeout(None)
        try:
            paires = {c: d, d: c}
            while self.ouvert:
                prets, _, _ = select.select(list(paires), [], [], 300)
                if not prets:
                    break                             # 5 min sans un octet : on ferme
                for s in prets:
                    data = s.recv(65536)
                    if not data:
                        return
                    paires[s].sendall(data)
        except OSError:
            pass
        finally:
            c.close()
            d.close()

    def fermer(self):
        self.ouvert = False
        try:
            self.srv.close()
        except OSError:
            pass


class Acces:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.reel = type(self.sys).__name__ == "System"
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.st = None
        self.installe = None
        self.erreur = None
        self.applique = {}                # port -> cible réellement en place (dernière lecture)
        self.relais = {}                  # port local -> Relais
        self._empreinte = None
        self.migration = None             # 1.0.45 : anciennes règles « même port » retirées (ports, heure)
        self.cle = None                   # 1.0.58 : {"expire": heure Unix ou None (n'expire pas), "lu": heure}
        self._cle_lue = None              # monotonic de la dernière prise en compte

    # --- réglages ------------------------------------------------------------------------------------
    @property
    def actif(self):
        return bool(self.state.get("acces_https"))

    def _ports_geres(self):
        return {int(p) for p in (self.state.get("acces_ports") or [])}

    def _port_relais(self, cle):
        m = dict(self.state.get("acces_relais") or {})
        if cle not in m:
            pris = set(m.values())
            p = RELAIS_BASE
            while p in pris:
                p += 1
            m[cle] = p
            self.state.set("acces_relais", m)
        return m[cle]

    def _interdits(self):
        """Ports que `tailscale serve` ne prendra jamais : système + tout port publiable par une app du catalogue."""
        apps = self.hub.node.apps
        base = getattr(apps, "base", None)

        def lire(app_id):
            if not base or not RE_NOM.match(app_id or ""):
                return ""
            return self.sys.read("%s/%s/compose.yml" % (base, app_id), "") or ""
        cache = getattr(self, "_cache_interdits", None)
        cle = tuple(sorted(apps.catalog))
        if not cache or cache[0] != cle:
            cache = (cle, frozenset(PORTS_SYSTEME | ports_publies(apps.catalog, lire)))
            self._cache_interdits = cache
        return cache[1]

    def ports_https(self, cles):
        """Port HTTPS de chaque « nœud:app » voulue. Stable (gardé dans l'état), déterministe à la création,
        toujours dans la plage, jamais un port interdit, jamais deux fois le même. La place d'une app absente pour
        l'instant (nœud éteint) reste réservée, pour qu'elle retrouve la même adresse ; ces réservations ne sont
        libérées que si la plage venait à manquer de place."""
        cles = sorted({c for c in cles if isinstance(c, str)})
        interdits = self._interdits()
        ancien = self.state.get("acces_https_ports")
        ancien = {k: v for k, v in (ancien.items() if isinstance(ancien, dict) else [])
                  if isinstance(k, str) and dans_plage(v) and v not in interdits}
        out, pris = {}, set()
        # 1. on garde les ports déjà attribués et toujours valables (ordre stable : par clé)
        for cle in cles:
            p = ancien.get(cle)
            if p is not None and p not in pris:
                out[cle] = p
                pris.add(p)
        reserves = {k: v for k, v in sorted(ancien.items()) if k not in out and v not in pris}
        # 2. les nouvelles (ou devenues invalides) prennent leur place naturelle, ou la suivante libre
        for cle in cles:
            if cle in out:
                continue
            p = choisir_port(cle, pris | set(reserves.values()), interdits)
            if p is None:                    # plage pleine : on libère les réservations des apps absentes
                reserves = {}
                p = choisir_port(cle, pris, interdits)
            if p is not None:
                out[cle] = p
                pris.add(p)
        a_garder = dict(reserves, **out)
        if a_garder != self.state.get("acces_https_ports"):
            self.state.set("acces_https_ports", a_garder)
        return out

    # --- lecture -------------------------------------------------------------------------------------
    def lire(self, forcer=False):
        self.installe = bool(self.sys.which("tailscale"))
        if not self.installe:
            self.st = None
            return None
        r = self.sys.run(["tailscale", "status", "--json", "--peers=false"], timeout=8)
        self.st = lire_statut(r.out) if r.ok else None
        try:
            self._noter_cle(forcer)
        except Exception:                   # la clé ne doit jamais gêner la lecture de l'accès
            pass
        return self.st

    # --- 1.0.58 : expiration de la clé de la tour ------------------------------------------------------
    def _noter_cle(self, forcer=False):
        """Retient la date lue (au plus une fois par heure, ou tout de suite sur « Vérifier »), puis les alertes."""
        mono = self.sys.monotonic()
        if not forcer and self._cle_lue is not None and mono - self._cle_lue < CLE_RELUE_S:
            return
        st = self.st
        if not st:
            return                          # Tailscale muet : on garde ce qu'on savait (relu au prochain passage)
        if st.get("etat") == "Running":
            self._cle_lue = mono
            self.cle = {"expire": st.get("cle_expire"), "lu": int(self.sys.now())}
        elif st.get("cle_expire") is not None:
            # A58-08 : déconnecté (clé expirée : NeedsLogin) mais la date est encore donnée : on la garde
            self.cle = {"expire": st.get("cle_expire"), "lu": int(self.sys.now())}
        elif self.cle is None:
            memo = self.state.get("acces_cle")      # après un redémarrage : la dernière date connue (paliers)
            exp = memo.get("expire") if isinstance(memo, dict) else None
            if isinstance(exp, int) and not isinstance(exp, bool):
                self.cle = {"expire": exp, "lu": None}
            else:
                return
        self.surveiller_cle()

    def surveiller_cle(self):
        """Une alerte par palier (14 jours, 3 jours, moins de 24 h), une seule fois chacun pour une même date
        d'expiration ; le palier le plus urgent seulement (un démarrage à J-2 n'envoie pas aussi celle de J-14).
        Écrit l'état seulement quand une alerte part, ou quand la date change après une alerte (clé renouvelée)."""
        exp = (self.cle or {}).get("expire")
        if exp is None:
            return None                     # n'expire pas (ou date absente une fois) : les paliers ne bougent pas
        memo = self.state.get("acces_cle")
        memo = memo if isinstance(memo, dict) else {}
        faits = [x for x in (memo.get("faits") or []) if x in ("0", "3", "14")]
        avant = memo.get("expire")
        # A58-08 : paliers remis à zéro seulement quand la date AVANCE de plus d'un jour (clé vraiment renouvelée) ;
        # une date qui bouge d'une seconde ou disparaît une fois ne refait pas partir les alertes.
        if isinstance(avant, int) and exp > avant + 86400:
            if faits:
                self.state.set("acces_cle", {"expire": exp, "faits": []})
            faits = []
        reste = exp - self.sys.now()
        palier = next((p for p in PALIERS_CLE if reste <= p[1]), None)
        if palier is None or str(palier[0]) in faits:
            return None
        jours, _, niveau = palier
        faits = sorted(set(faits) | {str(p[0]) for p in PALIERS_CLE if p[0] >= jours}, key=int)
        self.state.set("acces_cle", {"expire": exp if not isinstance(avant, int) or exp > avant + 86400 else avant,
                                     "faits": faits})
        quoi = "rouvre la session de la tour dans la console Tailscale (Machines), ou désactive l'expiration de sa clé"
        if reste <= 0:
            texte = "La clé Tailscale de la tour a expiré : l'accès à distance est coupé. Sur place, %s." % quoi
        elif jours == 0:
            texte = "La clé Tailscale de la tour expire aujourd'hui (à %s) : l'accès à distance va tomber. %s." % (
                time.strftime("%H:%M", time.localtime(exp)), quoi[0].upper() + quoi[1:])
        else:
            n = max(1, int(-(-reste // 86400)))
            texte = "La clé Tailscale de la tour expire dans %d jour%s (le %s) : %s." % (n, "s" if n > 1 else "", date_fr(exp), quoi)
        try:
            self.hub.alerte("cle_tailscale", niveau, texte, cle_limite=("cle_tailscale", exp, jours))
        except Exception:
            pass
        return jours

    def status_cle(self):
        c = self.cle
        if not c:
            return None
        exp = c.get("expire")
        if exp is None:
            return {"expire": None, "n_expire_pas": True, "jours": None, "lu": c.get("lu")}
        reste = exp - self.sys.now()
        return {"expire": int(exp), "n_expire_pas": False, "jours": int(reste // 86400) if reste > 0 else 0,
                "expiree": reste <= 0, "lu": c.get("lu")}

    def voulus(self, nodes=None):
        """Liste des correspondances voulues : [{port, cible, nom, app, noeud, relais?}]. YDZ d'abord."""
        node = self.hub.node
        # 1.0.15 : la racine YDZ pointe vers l'écoute dédiée au relais (127.0.0.1:PORT_RELAIS) et non le port 80 :
        # c'est là, et là seulement, que X-Forwarded-For (le vrai visiteur du tailnet) est digne de confiance.
        out = [{"port": PORT_YDZ, "cible": CIBLE_YDZ, "nom": "YDZ OS",
                "app": "ydz", "noeud": node.name, "chemin": "/"}]
        nodes = nodes if nodes is not None else self.hub.nodes(node.status())
        candidats = []
        for n in nodes:                    # le hub est le premier de la liste
            if not n.get("en_ligne") or not isinstance(n.get("nom"), str) or not RE_NOM.match(n["nom"]):
                continue
            for a in n.get("apps", []):
                app_id = a.get("id") if isinstance(a, dict) else None
                if not isinstance(app_id, str) or not RE_NOM.match(app_id):
                    continue                 # nom farfelu (pair qui ment) : jamais dans une commande ni une clé
                app = node.apps.catalog.get(app_id) or {}
                web = app.get("web") or {}
                port = web.get("port")
                if not port_valide(port) or port in PORTS_INTERDITS:
                    continue
                schema = "https+insecure" if web.get("schema") == "https" else "http"
                if n["nom"] == node.name:
                    cible, rel = "%s://127.0.0.1:%d" % (schema, port), None
                else:
                    ip = n.get("ip") or n.get("adresse")
                    if not ip:
                        continue
                    lp = self._port_relais("%s:%s" % (n["nom"], app_id))
                    cible, rel = "%s://127.0.0.1:%d" % (schema, lp), (lp, ip, port)
                candidats.append(("%s:%s" % (n["nom"], app_id), {
                    "port_app": port, "cible": cible, "nom": app.get("nom", app_id), "app": app_id,
                    "noeud": n["nom"], "chemin": web.get("chemin", "/"), "relais": rel, "icone": app.get("icone")}))
        # 1.0.45 : port HTTPS propre à chaque app (jamais celui qu'elle publie : voir l'en-tête du module).
        ports = self.ports_https([c for c, _ in candidats])
        vus = set()
        for cle, v in candidats:
            p = ports.get(cle)
            if p is None or cle in vus:
                continue
            vus.add(cle)
            out.append(dict(v, port=p))
        return out

    def liens(self, voulus=None):
        if not self.st or not self.st.get("nom_dns"):
            return []
        nom = self.st["nom_dns"]
        out = []
        for v in voulus if voulus is not None else self.voulus():
            url = "https://%s%s%s" % (nom, "" if v["port"] == 443 else ":%d" % v["port"], v.get("chemin") or "/")
            out.append({"app": v["app"], "nom": v["nom"], "noeud": v["noeud"], "url": url, "port": v["port"],
                        "port_app": v.get("port_app"),
                        "actif": self.applique.get(v["port"]) == v["cible"], "icone": v.get("icone")})
        return out

    def url_app(self, app_id, noeud):
        """Adresse HTTPS d'une app (pour /api/apps), si l'accès HTTPS est en place."""
        if not self.actif or not self.st or not self.st.get("nom_dns"):
            return None
        for l in self.liens(self._dernier_voulus or []):
            if l["app"] == app_id and l["noeud"] == noeud:
                return l["url"]
        return None

    _dernier_voulus = None

    def status(self):
        st = self.st or {}
        r = raison(self.st, self.installe is not False) if self.installe is not None else None
        voulus = self._dernier_voulus or []
        return {"disponible": self.installe is not None and r is None, "installe": self.installe,
                "connecte": st.get("etat") == "Running", "nom_dns": st.get("nom_dns"), "ip": st.get("ip"),
                "magicdns": st.get("magicdns"), "certificats": st.get("certificats"),
                "https_actif": self.actif, "raison_si_indispo": r, "erreur": self.erreur,
                "liens": self.liens(voulus) if self.actif else [], "console": CONSOLE_DNS,
                "cle": self.status_cle(), "console_machines": CONSOLE_MACHINES,
                "plage_https": list(PLAGE_HTTPS), "migration": self.migration}

    # --- action --------------------------------------------------------------------------------------
    def regler(self, actif):
        if not isinstance(actif, bool):
            raise ApiError(400, "Champ « https » invalide (vrai ou faux).", "https")
        if actif:
            self.lire()
            r = raison(self.st, self.installe)
            if r:
                raise ApiError(409, r + " Suis les 3 étapes ci-dessous, puis réessaie.", "https_indispo")
        self.state.set("acces_https", actif)
        self._empreinte = None
        self.appliquer()
        return self.status()

    def appliquer(self, nodes=None):
        """Met `tailscale serve` en accord avec ce qui est voulu (idempotent). Retourne le nombre de commandes."""
        with self.lock:
            voulus = self.voulus(nodes)
            self._dernier_voulus = voulus
            if self.st is None:
                self.lire()
            if not self.installe:
                return 0
            r = self.sys.run(["tailscale", "serve", "status", "--json"], timeout=8)
            courant = lire_serve(r.out) if r.ok else {}
            geres = {p for p in self._ports_geres() if port_valide(p)}
            interdits = self._interdits()
            n, erreurs = 0, []
            dispo = raison(self.st, self.installe) is None
            cibles = {v["port"]: v for v in voulus} if self.actif and dispo else {}
            # 1. retirer ce que YDZ avait mis et qui n'est plus voulu (jamais les ports réglés à la main).
            # 1.0.45 (migration) : les anciennes règles « même port que l'app » sont dans `geres` (état) ; si l'état
            # les a perdues, on les reconnaît à leur forme exacte — port publié par une app du catalogue, relayé
            # vers 127.0.0.1 sur CE MÊME port ou vers un relais YDZ (47100+) — et on les retire aussi : ce sont elles
            # qui empêchaient Docker de démarrer l'app. Toute autre règle faite à la main reste en place.
            # (A45-02) Cette reconnaissance « à la forme » ne sert qu'UNE fois, au premier passage réussi après la
            # mise à jour : une règle de cette forme créée à la main plus tard n'est jamais retirée par YDZ.
            relais_ydz = {p for p in (self.state.get("acces_relais") or {}).values() if port_valide(p)}
            anciennes = set()
            if r.ok and not self.state.get("acces_migre_145"):
                anciennes = {p for p, c in courant.items()
                             if p in interdits and p != PORT_YDZ and p not in PORTS_SYSTEME
                             and port_cible(c) is not None and (port_cible(c) == p or port_cible(c) in relais_ydz)}
            retires = []
            for port in sorted(geres | anciennes):
                if port not in cibles and port in courant:
                    self.sys.run(commande_off(port), timeout=20)
                    courant.pop(port, None)
                    n += 1
                    if port in interdits:
                        retires.append(port)
            if r.ok and not self.state.get("acces_migre_145"):
                self.state.set("acces_migre_145", True)
            if retires:
                self.migration = {"ports": retires, "t": int(self.sys.now())}
                try:
                    self.hub.alerte("acces", "info", "Adresses HTTPS : chaque app a maintenant son propre port dans "
                                    "Tailscale (Réglages > Accès à distance). Les anciennes règles qui réservaient le "
                                    "port des apps (%s) sont retirées : si une app ne s'était pas relancée au dernier "
                                    "redémarrage, touche « Démarrer »." % ", ".join(str(p) for p in retires[:8]))
                except Exception:
                    pass
            # 2. relais TCP vers les autres nœuds (vrai système seulement)
            self._relais(cibles)
            # 3. ajouter / corriger
            for port, v in sorted(cibles.items()):
                if courant.get(port) == v["cible"]:
                    continue
                if port in courant and port not in geres:
                    erreurs.append("Le port %d sert déjà autre chose dans Tailscale : %s laissé de côté." % (port, v["nom"]))
                    continue
                try:
                    cmd = commande_serve(port, v["cible"], interdits)
                except ValueError:
                    erreurs.append("%s : adresse refusée (port %s)." % (v["nom"], port))
                    continue
                res = self.sys.run(cmd, timeout=20)
                n += 1
                if res.ok:
                    courant[port] = v["cible"]
                else:
                    erreurs.append("%s : %s" % (v["nom"], (res.err or res.out or "refusé").strip().splitlines()[-1][:160]
                                                if (res.err or res.out) else "refusé"))
            nouveaux = sorted(p for p in cibles if courant.get(p) == cibles[p]["cible"])
            if set(nouveaux) != geres:
                self.state.set("acces_ports", nouveaux)
            self.applique = courant
            self.erreur = " · ".join(erreurs) or None
            return n

    def _relais(self, cibles):
        if not self.reel:
            return
        voulus = {v["relais"][0]: v["relais"] for v in cibles.values() if v.get("relais")}
        for lp in list(self.relais):
            r = self.relais[lp]
            if lp not in voulus or (r.ip, r.port) != voulus[lp][1:]:
                r.fermer()
                del self.relais[lp]
        for lp, (_, ip, port) in voulus.items():
            if lp not in self.relais:
                try:
                    self.relais[lp] = Relais(lp, ip, port)
                except OSError:
                    pass

    # --- boucle --------------------------------------------------------------------------------------
    def start(self):
        if self.reel:
            threading.Thread(target=self._boucle, name="ydz-acces", daemon=True).start()
        else:
            self.lire()

    def _boucle(self):
        self.stop.wait(20)                         # laisse tailscaled et les pairs se présenter
        tours = 0
        while not self.stop.is_set():
            try:
                self.lire()
                voulus = self.voulus()
                empreinte = json.dumps([self.actif, (self.st or {}).get("nom_dns"),
                                        [(v["port"], v["cible"]) for v in voulus]])
                # au démarrage, quand une app arrive ou part, et toutes les 30 min au cas où
                if empreinte != self._empreinte or tours % 30 == 0:
                    self.appliquer()
                    self._empreinte = empreinte
                self._dernier_voulus = voulus
            except Exception:
                pass
            tours += 1
            self.stop.wait(60)

"""Réveil à la demande du serveur Minecraft (1.0.70) : la tour tient le port du jeu pendant que le serveur dort.

Ouvert par jeux.py, seulement si Justin l'a allumé ET si le serveur a été arrêté par l'arrêt automatique. Cette écoute ne démarre rien
elle-même : elle note une demande, que la boucle de jeux.py relève. Elle rend toujours le port avant que Docker n'en ait besoin
(`fermer` ne revient qu'une fois les prises fermées).

Ce qu'elle comprend, et rien d'autre (protocole de Minecraft Java) :
  - poignée de main puis « statut » (la liste des serveurs) : répond « en veille », ne réveille rien ;
  - poignée de main puis « login » avec un pseudo valide : c'est quelqu'un qui veut jouer. `decider(pseudo)` dit la phrase à lui
    montrer ; il la lit sur son écran « Déconnecté ».
Tout le reste (balayage de ports, HTTP, vieux protocoles, paquets trop longs) est fermé sans réponse.

QUI. Par défaut, seulement la maison et Tailscale, d'après l'adresse source ET l'adresse de la tour qui a reçu la connexion (`maison`).
Les autres sont fermés sans un mot. Justin peut l'ouvrir à Internet, sous code PIN (jeux.py).

Bornes : 2 Ko reçus par connexion, 5 s en tout (2 s pour une connexion muette), 8 connexions à la fois dont 5 par adresse, 12 par minute et
par adresse, 120 par minute en tout, 128 adresses suivies. Un simple « statut » complet ne compte pas dans ces 12 : plusieurs joueurs
derrière la même adresse actualisent leur liste sans se bloquer (60 connexions par minute et par adresse au plus, 300 en tout). Un seul fil, sans attente bloquante. Rien de ce que le client envoie n'est gardé, sauf le pseudo, une fois vérifié
([A-Za-z0-9_], 3 à 16). Ce pseudo est DÉCLARÉ, pas prouvé : la vérification du compte est faite par le vrai serveur, une fois réveillé.
"""
import ipaddress
import json
import re
import selectors
import socket
import struct
import threading
import time

from .minecraft import chaine, lire_varint, paquet

RECU_MAX = 2048
DUREE_S = 5.0
MUETTE_S = 2.0                         # rien reçu au bout de ce temps : la place est rendue
PAUSE_S = 1.0                          # « accept » a échoué (plus de descripteurs…) : pas de boucle folle
FERMETURE_S = 1.0                      # laisse au client le temps de lire la réponse
SIMULTANEES = 8
SIMULTANEES_ADRESSE = 5
PAR_ADRESSE, EN_TOUT, FENETRE_S = 12, 120, 60.0
BRUT_ADRESSE, BRUT_TOUT = 60, 300      # tout compris, simples statuts aussi
HOTES = ("0.0.0.0", "::")
PRIVES = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7", "fe80::/10")]
CGNAT = ipaddress.ip_network("100.64.0.0/10")
RE_IFACE_MAISON = re.compile(r"(?:eth|en|end|wl)[a-z0-9]{1,14}")      # câble et Wi-Fi ; ni wwan, ppp, usb, docker0, br-…, veth…, tailscale0, wg0
ADRESSES_MAX = 128
RE_PSEUDO = re.compile(r"[A-Za-z0-9_]{3,16}")
STATUT = {"version": {"name": "En veille", "protocol": -1}, "players": {"max": 0, "online": 0},
          "description": {"text": "Serveur en veille : connecte-toi pour le réveiller."}}


class Incomplet(Exception):
    pass


def lire_paquet(tampon):
    """(identifiant, corps, octets consommés) du premier paquet, ou Incomplet, ou ValueError s'il ne peut pas être bon."""
    pos = [0]

    def lire(n):
        b = bytes(tampon[pos[0]:pos[0] + n])
        if len(b) < n:
            raise Incomplet
        pos[0] += n
        return b
    n = lire_varint(lire)
    if not 1 <= n <= RECU_MAX - 5:
        raise ValueError("longueur")
    corps = lire(n)
    c = [0]

    def dans(k):
        b = corps[c[0]:c[0] + k]
        if len(b) < k:
            raise ValueError("paquet tronqué")
        c[0] += k
        return b
    ident = lire_varint(dans)
    return ident, dans, corps, c, pos[0]


def lire_texte(dans, maxi):
    n = lire_varint(dans)
    if not 0 <= n <= maxi * 4:
        raise ValueError("texte trop long")
    t = dans(n).decode("utf-8")
    if len(t) > maxi:
        raise ValueError("texte trop long")
    return t


class Client:
    """Une connexion : ce qu'elle a envoyé, où elle en est. `statut` : elle n'a demandé que l'état du serveur. `avancer` rend les octets à répondre (b"" : rien encore) et pose `fini`."""

    def __init__(self, decider):
        self.decider, self.tampon, self.recus, self.etape, self.fini, self.statut = decider, bytearray(), 0, "poignee", False, False

    def avancer(self, donnees):
        self.recus += len(donnees)
        if self.recus > RECU_MAX:
            raise ValueError("trop de données")
        self.tampon += donnees
        out = b""
        while self.tampon and not self.fini:
            try:
                ident, dans, corps, c, pris = lire_paquet(self.tampon)
            except Incomplet:
                break
            del self.tampon[:pris]
            out += self._paquet(ident, dans, corps, c)
        return out

    def _paquet(self, ident, dans, corps, c):
        if self.etape == "poignee":
            if ident != 0:
                raise ValueError("poignée de main attendue")
            lire_varint(dans)                          # version du protocole : sans intérêt ici
            lire_texte(dans, 255)                      # adresse tapée par le joueur : jamais gardée
            dans(2)
            suite = lire_varint(dans)
            if c[0] != len(corps) or suite not in (1, 2):
                raise ValueError("poignée de main invalide")
            self.etape = "statut" if suite == 1 else "login"
            return b""
        if self.etape == "statut":
            if ident == 0 and len(corps) == 1:
                self.etape, self.statut = "ping", True
                return paquet(0, chaine(json.dumps(STATUT, ensure_ascii=False)))
            raise ValueError("statut invalide")
        if self.etape == "ping":
            if ident != 1:
                raise ValueError("ping invalide")
            self.fini = True
            return paquet(1, dans(8))
        if ident != 0:                                 # login : le pseudo d'abord ; la suite dépend de la version, elle est ignorée
            raise ValueError("login invalide")
        pseudo = lire_texte(dans, 16)
        self.fini = True
        if not RE_PSEUDO.fullmatch(pseudo):
            raise ValueError("pseudo invalide")
        return paquet(0, chaine(json.dumps({"text": self.decider(pseudo)}, ensure_ascii=False)))


def cle_adresse(ip):
    """L'adresse qui compte pour le débit : IPv4 telle quelle, IPv6 par /64 (un appareil en change à volonté)."""
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return "?"
    a = getattr(a, "ipv4_mapped", None) or a
    return str(a) if a.version == 4 else str(ipaddress.ip_network((a, 64), strict=False).network_address)


def adresse(ip):
    """L'adresse IP (IPv4 mappée ramenée à son IPv4, zone retirée), ou None."""
    if not isinstance(ip, str):
        return None
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return None
    return getattr(a, "ipv4_mapped", None) or a


def reseaux(route, inet6):
    """Les réseaux de la maison : (réseau, numéro d'interface ou None), et les passerelles. Lus dans /proc/net/route et /proc/net/if_inet6 :
    aucune commande. Seules comptent les interfaces câblées ou Wi-Fi ; une clé 4G, un pont Docker, un VPN n'en sont pas."""
    nets, passerelles = [], set()
    for l in (route or "").split("\n")[1:200]:
        c = l.split()
        try:
            iface, dest, gw, masque = c[0], int(c[1], 16), int(c[2], 16), int(c[7], 16)
            if not RE_IFACE_MAISON.fullmatch(iface):
                continue
            if gw:
                passerelles.add(ipaddress.ip_address(socket.inet_ntoa(struct.pack("<I", gw))))
                continue
            n = ipaddress.ip_network("%s/%s" % (socket.inet_ntoa(struct.pack("<I", dest)), socket.inet_ntoa(struct.pack("<I", masque))))
        except (ValueError, IndexError, OSError, struct.error):
            continue
        if n.prefixlen <= 30 and any(n.subnet_of(p) for p in PRIVES if p.version == 4):
            nets.append((n, None))
    for l in (inet6 or "").split("\n")[:200]:
        c = l.split()
        try:
            if not RE_IFACE_MAISON.fullmatch(c[5]):
                continue
            n = ipaddress.ip_network((int(c[0], 16), int(c[2], 16)), strict=False)
            if n.version == 6 and 64 <= n.prefixlen <= 126 and any(n.subnet_of(p) for p in PRIVES if p.version == 6):
                nets.append((n, int(c[1], 16)))
        except (ValueError, IndexError):
            continue
    return nets, passerelles


def maison(source, locale=None, portee=0, reseau=((), ()), tailscale=None):
    """D'où vient cette connexion ? Vrai pour un appareil de la maison ou de Tailscale ; tout le reste, et tout doute, compte comme Internet.

    Maison : `source` est dans le MÊME réseau câblé ou Wi-Fi que `locale`, l'adresse de la tour qui a reçu la connexion. Une adresse privée
    ne suffit pas : les opérateurs mobiles en donnent aussi, et un tunnel ou un relais installé ici se présente avec l'adresse de la tour,
    de la boucle locale ou d'un pont Docker. La passerelle est refusée : une box qui relaie Internet peut parler en son nom.
    Tailscale : reçue sur l'adresse Tailscale de la tour, depuis 100.64.0.0/10."""
    s, l = adresse(source), adresse(locale)
    if s is None or l is None or s == l or s.version != l.version:
        return False
    if tailscale and l == adresse(tailscale):
        return s.version == 4 and s in CGNAT
    nets, passerelles = reseau
    if s in passerelles:
        return False
    return any(n.version == s.version and s in n and l in n and (not s.is_link_local or iface == portee) for n, iface in nets)


class Debits:
    def __init__(self, mono=time.monotonic):
        self.mono, self.vus, self.tout = mono, {}, []

    def permis(self, ip):
        t = self.mono()
        self.tout = [x for x in self.tout if t - x[0] < FENETRE_S]
        for k in [k for k, v in self.vus.items() if t - v[-1][0] >= FENETRE_S]:
            del self.vus[k]
        cle = cle_adresse(ip)
        l = [x for x in self.vus.get(cle, []) if t - x[0] < FENETRE_S]
        if len(self.tout) >= BRUT_TOUT or len(l) >= BRUT_ADRESSE or sum(x[1] for x in self.tout) >= EN_TOUT or sum(x[1] for x in l) >= PAR_ADRESSE \
                or (cle not in self.vus and len(self.vus) >= ADRESSES_MAX):
            return False
        jeton = [t, True]
        self.tout.append(jeton)
        self.vus[cle] = l + [jeton]
        return jeton


class Ecoute:
    def __init__(self, port, decider, hotes=HOTES):
        """Prend le port tout de suite (OSError s'il est occupé), puis écoute dans un fil. `accepter(source,
        locale, portée)` : personne, tant que l'appelant n'a rien mis."""
        self.port, self.decider, self.accepter = port, decider, maison
        self.prises, self.debits = [], Debits()
        self.stop = threading.Event()
        self.reveil_l, self.reveil_e = socket.socketpair()
        try:
            for h in hotes:
                self._ouvrir(h)
            if not self.prises:
                raise OSError("aucune adresse")
        except OSError:
            self._tout_fermer()
            raise
        self.fil = threading.Thread(target=self._boucle, name="ydz-reveil-jeu", daemon=True)
        self.fil.start()

    def _ouvrir(self, hote):
        six = ":" in hote
        try:
            s = socket.socket(socket.AF_INET6 if six else socket.AF_INET, socket.SOCK_STREAM)
        except OSError:
            if six:
                return                                 # Pi sans IPv6 : l'IPv4 suffit
            raise
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if six:
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            s.bind((hote, self.port))
            s.listen(SIMULTANEES)
            s.setblocking(False)
        except OSError as ex:
            s.close()
            if six and ex.errno in (97, 99):           # IPv6 coupée dans le noyau
                return
            raise
        self.prises.append(s)

    def _tout_fermer(self):
        for s in self.prises + [self.reveil_l, self.reveil_e]:
            try:
                s.close()
            except OSError:
                pass
        self.prises = []

    def fermer(self):
        """Rend le port. Au retour, plus aucune prise n'écoute."""
        self.stop.set()
        try:
            self.reveil_e.send(b"x")
        except OSError:
            pass
        if self.fil is not threading.current_thread():
            self.fil.join(5)
        if self.fil.is_alive():                        # ne devrait pas arriver : aucune étape du fil n'attend
            self._tout_fermer()

    def vivante(self):
        return self.fil.is_alive() and not self.stop.is_set()

    # ------------------------------------------------------------------------------------------ le fil
    def _boucle(self):
        sel = selectors.DefaultSelector()
        clients = {}                                   # prise -> [Client, échéance, à envoyer, début, jeton de débit, adresse]
        pauses = {}                                    # prise d'écoute -> quand la reprendre

        def lacher(s):
            clients.pop(s, None)
            try:
                sel.unregister(s)
            except (KeyError, ValueError):
                pass
            try:
                s.close()
            except OSError:
                pass
        try:
            for s in self.prises:
                sel.register(s, selectors.EVENT_READ, "ecoute")
            sel.register(self.reveil_l, selectors.EVENT_READ, "stop")
            while not self.stop.is_set():
                fin = min([c[1] for c in clients.values()] + list(pauses.values()), default=None)
                for cle, _ in sel.select(None if fin is None else max(0.0, min(5.0, fin - time.monotonic()))):
                    if cle.data == "ecoute":
                        if not self._accepter(cle.fileobj, sel, clients, lacher):
                            sel.unregister(cle.fileobj)
                            pauses[cle.fileobj] = time.monotonic() + PAUSE_S
                    elif cle.data == "client":
                        try:
                            self._servir(cle.fileobj, sel, clients)
                        except Exception:              # noqa: BLE001 — paquet invalide, client parti : fermé sans un mot
                            lacher(cle.fileobj)
                t = time.monotonic()
                for s in [s for s, c in clients.items() if c[1] <= t]:
                    lacher(s)
                for s in [s for s, q in pauses.items() if q <= t]:
                    del pauses[s]
                    sel.register(s, selectors.EVENT_READ, "ecoute")
        except Exception as ex:                        # noqa: BLE001
            print("ydzd : écoute du port du jeu : %r" % ex, flush=True)
        finally:
            for s in list(clients):
                lacher(s)
            sel.close()
            self._tout_fermer()

    def _accepter(self, prise, sel, clients, lacher):
        """Faux si « accept » a échoué pour de bon : la prise reste prête, il faut la laisser tranquille un moment."""
        try:
            s, adresse = prise.accept()
        except (BlockingIOError, InterruptedError, ConnectionAbortedError):
            return True                                # le client est déjà reparti
        except OSError:
            return False
        jeton = None
        try:
            cle = cle_adresse(adresse[0])
            if self.accepter(adresse[0], s.getsockname()[0], adresse[3] if len(adresse) > 3 else 0):
                siennes = [x for x, c in clients.items() if c[5] == cle]
                plein = siennes if len(siennes) >= SIMULTANEES_ADRESSE else list(clients) if len(clients) >= SIMULTANEES else []
                muette = next((x for x in plein if not clients[x][0].recus), None)
                if muette is not None:                 # plein : une connexion qui n'a encore rien dit laisse sa place
                    lacher(muette)
                if not plein or muette is not None:
                    jeton = self.debits.permis(adresse[0])
        except Exception as ex:                        # noqa: BLE001 — réglage illisible : refusé
            print("ydzd : écoute du port du jeu : %r" % ex, flush=True)
        if not jeton:
            s.close()
            return True
        t = time.monotonic()
        s.setblocking(False)
        clients[s] = [Client(self.decider), t + MUETTE_S, b"", t, jeton, cle]
        sel.register(s, selectors.EVENT_READ, "client")
        return True

    def _servir(self, s, sel, clients):
        c = clients[s]
        client, attente = c[0], c[2]
        if attente:                                    # la prise est redevenue libre pour écrire
            c[2] = attente[s.send(attente):]
        else:
            donnees = s.recv(RECU_MAX + 1)
            if not donnees:
                raise ValueError("fin")
            if client.fini:                            # il a eu sa réponse : ce qu'il ajoute est jeté jusqu'à l'échéance
                return
            c[1] = c[3] + DUREE_S
            rep = client.avancer(donnees)
            c[4][1] = not client.statut
            if rep:
                try:
                    c[2] = rep[s.send(rep):]
                except BlockingIOError:
                    c[2] = rep
        if c[2]:
            sel.modify(s, selectors.EVENT_WRITE, "client")
            return
        sel.modify(s, selectors.EVENT_READ, "client")
        if client.fini:
            c[1] = min(c[1], time.monotonic() + FERMETURE_S)
            s.shutdown(socket.SHUT_WR)

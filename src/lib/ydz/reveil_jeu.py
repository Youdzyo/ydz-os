"""Réveil à la demande du serveur Minecraft (1.0.70) : la tour tient le port du jeu pendant que le serveur dort.

Ouvert par jeux.py, seulement si Justin l'a allumé ET si le serveur a été arrêté par l'arrêt automatique. Cette écoute ne démarre rien
elle-même : elle note une demande, que la boucle de jeux.py relève. Elle rend toujours le port avant que Docker n'en ait besoin
(`fermer` ne revient qu'une fois les prises fermées).

Ce qu'elle comprend, et rien d'autre (protocole de Minecraft Java) :
  - poignée de main puis « statut » (la liste des serveurs) : répond « en veille », ne réveille rien ;
  - poignée de main puis « login » avec un pseudo valide : c'est quelqu'un qui veut jouer. `decider(pseudo)` dit la phrase à lui
    montrer ; il la lit sur son écran « Déconnecté ».
Tout le reste (balayage de ports, HTTP, vieux protocoles, paquets trop longs) est fermé sans réponse.

Bornes : 2 Ko reçus par connexion, 5 s en tout, 8 connexions à la fois, 12 par minute et par adresse, 120 par minute en tout, 128 adresses
suivies. Un seul fil, sans attente bloquante. Rien de ce que le client envoie n'est gardé, sauf le pseudo, une fois vérifié
([A-Za-z0-9_], 3 à 16). Ce pseudo est DÉCLARÉ, pas prouvé : la vérification du compte est faite par le vrai serveur, une fois réveillé.
"""
import ipaddress
import json
import re
import selectors
import socket
import threading
import time

from .minecraft import chaine, lire_varint, paquet

RECU_MAX = 2048
DUREE_S = 5.0
FERMETURE_S = 1.0                      # laisse au client le temps de lire la réponse
SIMULTANEES = 8
PAR_ADRESSE, EN_TOUT, FENETRE_S = 12, 120, 60.0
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
    """Une connexion : ce qu'elle a envoyé, où elle en est. `avancer` rend les octets à répondre (b"" : rien encore) et pose `fini`."""

    def __init__(self, decider):
        self.decider, self.tampon, self.recus, self.etape, self.fini = decider, bytearray(), 0, "poignee", False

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
                self.etape = "ping"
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


class Debits:
    def __init__(self, mono=time.monotonic):
        self.mono, self.vus, self.tout = mono, {}, []

    def permis(self, ip):
        t = self.mono()
        self.tout = [x for x in self.tout if t - x < FENETRE_S]
        for k in [k for k, v in self.vus.items() if t - v[-1] >= FENETRE_S]:
            del self.vus[k]
        cle = cle_adresse(ip)
        l = [x for x in self.vus.get(cle, []) if t - x < FENETRE_S]
        if len(self.tout) >= EN_TOUT or len(l) >= PAR_ADRESSE or (cle not in self.vus and len(self.vus) >= ADRESSES_MAX):
            return False
        self.tout.append(t)
        self.vus[cle] = l + [t]
        return True


class Ecoute:
    def __init__(self, port, decider, hotes=("0.0.0.0", "::")):
        """Prend le port tout de suite (OSError s'il est occupé), puis écoute dans un fil."""
        self.port, self.decider = port, decider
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
        clients = {}                                   # prise -> [Client, échéance, à envoyer]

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
                fin = min([c[1] for c in clients.values()], default=None)
                for cle, _ in sel.select(None if fin is None else max(0.0, min(5.0, fin - time.monotonic()))):
                    if cle.data == "ecoute":
                        self._accepter(cle.fileobj, sel, clients)
                    elif cle.data == "client":
                        try:
                            self._servir(cle.fileobj, sel, clients)
                        except Exception:              # noqa: BLE001 — paquet invalide, client parti : fermé sans un mot
                            lacher(cle.fileobj)
                t = time.monotonic()
                for s in [s for s, c in clients.items() if c[1] <= t]:
                    lacher(s)
        except Exception as ex:                        # noqa: BLE001
            print("ydzd : écoute du port du jeu : %r" % ex, flush=True)
        finally:
            for s in list(clients):
                lacher(s)
            sel.close()
            self._tout_fermer()

    def _accepter(self, prise, sel, clients):
        try:
            s, adresse = prise.accept()
        except OSError:
            return
        if len(clients) >= SIMULTANEES or not self.debits.permis(adresse[0]):
            s.close()
            return
        s.setblocking(False)
        clients[s] = [Client(self.decider), time.monotonic() + DUREE_S, b""]
        sel.register(s, selectors.EVENT_READ, "client")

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
            rep = client.avancer(donnees)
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

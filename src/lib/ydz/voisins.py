"""Appareils connectés au réseau de la maison (accueil, vue Réseau, écran du Pi).

Toutes les 5 minutes, le hub « touche » chaque adresse de son réseau /24 avec un petit paquet UDP
(port 9, ignoré par tout le monde) : le noyau doit alors trouver l'adresse matérielle de chacun, et
la table ARP (/proc/net/arp) contient ensuite les appareils réellement présents. On compte aussi les
appareils Tailscale en ligne. Rien n'est envoyé hors du réseau local.

1.0.10 : chaque appareil vu est retenu (adresse MAC, IP, nom trouvé par la box ou en mDNS, nom
choisi par Justin, première et dernière apparition). Un appareil jamais vu déclenche une alerte,
sauf au tout premier balayage après l'installation, qui apprend simplement ce qui est déjà là.

1.0.58 (suivi) : chaque appareil est « de la maison » (connu : Justin l'a reconnu) ou inconnu. Au premier démarrage après
la mise à jour, les appareils que Justin avait nommés sont connus, les autres non. Un inconnu présent fait une alerte
« appareil inconnu sur le réseau » à son arrivée, répétée au plus une fois par jour tant qu'un inconnu reste là (réglable :
jamais, une fois, chaque jour). « Préviens-moi » (5 appareils connus au plus, éteint par défaut) : une alerte quand
l'appareil arrive ou part, avec une présence lissée (parti = absent depuis 10 minutes : pas d'alerte à chaque veille du
Wi-Fi). Le nom d'un appareil vient du réseau : il n'entre jamais dans le libellé gardé (journal, liste des alertes), et
ne part vers ntfy/Discord qu'après agents.texte_alerte. Limite : un appareil qui change d'adresse matérielle (adresse
Wi-Fi privée des téléphones récents) revient comme inconnu.
"""
import ipaddress
import json
import re
import socket
import threading
import time

from .core import ApiError

PERIODE = 300
NOM_MAX = 40
RE_MAC = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")
SUFFIXES = (".home", ".lan", ".local", ".localdomain", ".box", ".fritz.box", ".station", ".internal")
PERSISTE_VU = 3600          # la date de dernière vue n'est réécrite sur la carte SD qu'une fois par heure
NOMS_REVUS = 6 * 3600       # les noms trouvés automatiquement sont redemandés toutes les 6 h
NOUVEAUX_MAX = 5
# 1.0.49 (G3-02) : un invité qui change d'adresse MAC à chaque balayage ne doit pas faire grossir l'état sans fin.
MAX_APPAREILS = 512         # appareils retenus au plus
OUBLI_S = 90 * 86400        # un appareil sans nom choisi par Justin, non revu depuis 90 jours, est oublié
NOUVEAUX_PAR_BALAYAGE = 16  # appareils inconnus ajoutés par balayage au plus (les suivants le seront aux balayages d'après)
# 1.0.58 : appareils connus et alertes
MODES_ALERTE = ("jamais", "une_fois", "chaque_jour")
MODE_ALERTE_DEFAUT = "chaque_jour"
RAPPEL_S = 86400            # « chaque jour » : au plus une alerte « inconnu » par 24 h tant qu'un inconnu reste présent
SUIVIS_MAX = 5              # « Préviens-moi » : 5 appareils au plus
ABSENCE_S = 600             # un appareil suivi est « parti » après 10 minutes sans être vu
# 1.0.49 (G1-15) : le nom d'un appareil vient du réseau (box, mDNS) : n'importe quel voisin choisit le sien. Il part
# dans les alertes (interface, Discord, ntfy) : comme hub._propre, ni caractère de contrôle ou de direction (texte
# retourné), ni balisage, ni « @ » (« @everyone » sur Discord), et borné.
RE_SALE = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff@]")
REMPLACE = str.maketrans({"<": "‹", ">": "›", '"': "”", "'": "’", "`": "ˋ", "\\": "/"})


def propre(nom):
    """Nom d'appareil sûr à afficher et à envoyer dans une alerte."""
    return " ".join(RE_SALE.sub("", str(nom or "")[:200]).translate(REMPLACE).split())[:NOM_MAX]


def lire_arp(texte, dev, net):
    """Contenu de /proc/net/arp -> {mac: ip} des voisins complets de `dev` dans le réseau `net`."""
    vus = {}
    for ligne in (texte or "").splitlines()[1:]:
        c = ligne.split()
        if len(c) < 6 or c[2] != "0x2" or c[5] != dev or c[3] == "00:00:00:00:00:00":
            continue
        try:
            if ipaddress.ip_address(c[0]) in net:
                vus[c[3].lower()] = c[0]
        except ValueError:
            pass
    return vus


def joli_nom(brut, ip=""):
    """« iPhone-de-Justin.home » -> « iPhone de Justin ». Vide si rien d'utile."""
    n = (brut or "").strip().rstrip(".")
    if not n or n == ip:
        return ""
    bas = n.lower()
    for s in SUFFIXES:
        if bas.endswith(s):
            n = n[:-len(s)]
            break
    if re.match(r"^[\d.]+$", n):          # une adresse, pas un nom
        return ""
    n = re.sub(r"[-_]+", " ", n).strip()
    return propre(n)


def lire_getent(texte, ip):
    """Sortie de `getent hosts <ip>` -> nom (premier nom de la ligne)."""
    for ligne in (texte or "").splitlines():
        c = ligne.split()
        if len(c) >= 2 and c[0] == ip:
            return joli_nom(c[1], ip)
    return ""


def lire_avahi(texte, ip):
    """Sortie de `avahi-resolve -a <ip>` -> nom."""
    for ligne in (texte or "").splitlines():
        c = ligne.split()
        if len(c) >= 2 and c[0] == ip:
            return joli_nom(c[1], ip)
    return ""


def verifier_nom(v):
    """Nom choisi dans l'interface : chaîne de 0 à 40 caractères, sans caractère de contrôle."""
    if v is None:
        return ""
    if not isinstance(v, str):
        raise ApiError(400, "Le nom doit être un texte.", "nom")
    if any(ord(c) < 32 or c in "<>" for c in v):
        raise ApiError(400, "Ce nom contient un caractère interdit.", "nom")
    v = " ".join(v.split())
    if len(v) > NOM_MAX:
        raise ApiError(400, "Nom trop long : %d caractères au plus." % NOM_MAX, "nom")
    return v


class Voisins:
    def __init__(self, sys, state=None, alerte=None):
        self.sys = sys
        self.state = state
        self.alerte = alerte or (lambda *a, **k: None)
        self.suivi_tel = lambda: None      # 1.0.71 : l'adresse du téléphone que presence.py suit, ou None
        self.res = None            # {"appareils": n, "tailscale": m|None, "maj": t}
        self.stop = threading.Event()
        self.reel = type(sys).__name__ == "System"   # pas de balayage en simulation / tests
        self.lock = threading.Lock()
        brut = state.get("appareils") if state is not None else None
        self.apprentissage = brut is None            # premier balayage après l'installation : on apprend
        self.connus = {k: dict(v) for k, v in (brut or {}).items() if isinstance(v, dict)}
        # 1.0.58 : au premier démarrage après la mise à jour, « connu » = nommé par Justin. Écrit au prochain
        # enregistrement (le calcul est le même à chaque démarrage d'ici là).
        for a in self.connus.values():
            if not isinstance(a.get("connu"), bool):
                a["connu"] = bool(a.get("nom_perso"))
            if not isinstance(a.get("prevenir"), bool) or not a["connu"]:
                a["prevenir"] = bool(a.get("prevenir") is True and a["connu"])
        s = state.get("appareils_suivi") if state is not None else None
        s = s if isinstance(s, dict) else {}
        self.suivi = {"alerte_inconnus": s.get("alerte_inconnus") if s.get("alerte_inconnus") in MODES_ALERTE
                      else MODE_ALERTE_DEFAUT,
                      "rappel": s.get("rappel") if isinstance(s.get("rappel"), int) and not isinstance(s.get("rappel"), bool)
                      else 0}
        self._presence = {}        # 1.0.58 : mac suivi -> présent (présence lissée), en mémoire
        self.en_ligne = set()
        self.moi = None            # adresse MAC du Pi
        self.nouveaux = []         # dernières alertes « nouvel appareil » (en mémoire)
        self._noms_le = {}         # mac -> monotonic de la dernière recherche de nom
        self._ecrit = 0            # 1.0.49 : heure de la dernière écriture de l'état (balayages)
        # 1.0.59 : mode « Absent » (modes.py) : alerte à CHAQUE arrivée d'un appareil inconnu, sans toucher au réglage
        # « alerte_inconnus » (protégé par le code PIN) : un supplément d'alertes, jamais un silence. En mémoire.
        self.mode_absent = lambda: False
        self._absent_vus = None    # mac inconnu -> dernière fois vu (epoch) pendant le mode Absent ; None = hors mode
        self._absent_dernier = set()   # inconnus présents au balayage précédent (mode Absent)
        self.sur_nouveaux = None   # 1.0.60 : fonction(n) : n appareils inconnus vus pour la première fois (rapport du mois)

    def start(self):
        if self.reel:
            threading.Thread(target=self._boucle, name="ydz-voisins", daemon=True).start()

    # --- lecture ----------------------------------------------------------------------------
    @staticmethod
    def nom(a):
        return propre(a.get("nom_perso") or a.get("nom_auto") or "")

    def liste(self, seul=False):
        """Tous les appareils connus, en ligne d'abord, puis du plus récemment vu au plus ancien. `seul` (1.0.71) : pour l'écran sans code,
        qui ne sait pas quand le téléphone suivi (page Présence) a été vu."""
        tel = self.suivi_tel() if seul else None
        with self.lock:
            out = []
            for mac, a in self.connus.items():
                out.append({"mac": mac, "ip": a.get("ip"), "nom": self.nom(a), "nom_perso": a.get("nom_perso") or "",
                            "nom_auto": a.get("nom_auto") or "", "premiere_vue": a.get("premiere_vue"),
                            "derniere_vue": a.get("derniere_vue") if mac != tel else None, "en_ligne": mac in self.en_ligne,
                            "moi": mac == self.moi, "connu": mac == self.moi or a.get("connu") is True,
                            "prevenir": a.get("prevenir") is True and a.get("connu") is True})
        out.sort(key=lambda x: (not x["moi"], not x["en_ligne"], -(x["derniere_vue"] or 0), x["nom"].lower(),
                                x["ip"] or ""))
        return out

    def status(self):
        r = dict(self.res or {"appareils": None, "tailscale": None, "maj": None})
        with self.lock:
            r["connus"] = len(self.connus)
            # A58-11 : l'état (/api/etat, niveau « lecture », écran de la tour) ne donne ni le nom ni l'adresse d'un
            # inconnu : « nouveaux » détaillés seulement dans GET /api/appareils (nouveaux_detail), « recents » sans
            # nom ni IP pour un appareil non reconnu.
            r["nouveaux"] = [{"t": x["t"]} for x in self.nouveaux]
            recents = sorted(((m, a) for m, a in self.connus.items() if m != self.moi),
                             key=lambda x: -(x[1].get("premiere_vue") or 0))[:6]
            r["recents"] = [{"nom": self.nom(a) if a.get("connu") is True else "",
                             "ip": a.get("ip") if a.get("connu") is True else None, "en_ligne": m in self.en_ligne,
                             "premiere_vue": a.get("premiere_vue"), "connu": a.get("connu") is True}
                            for m, a in recents]
            # 1.0.58 : inconnus présents (pastille de l'accueil, rapport du matin), du plus récent au plus ancien
            inconnus = sorted(((m, a) for m, a in self.connus.items() if self._inconnu(m, a) and m in self.en_ligne),
                              key=lambda x: -(x[1].get("premiere_vue") or 0))
            # A58-11 : le nombre seulement (l'état est lu au niveau « lecture ») ; noms et adresses : GET /api/appareils
            r["inconnus_presents"] = len(inconnus)
            r["suivis"] = sum(1 for m, a in self.connus.items() if self._suivi_actif(m, a))
            r["alerte_inconnus"] = self.suivi["alerte_inconnus"]
        return r

    def nouveaux_detail(self):
        with self.lock:
            return [dict(x) for x in self.nouveaux]

    def _inconnu(self, mac, a):
        return mac != self.moi and a.get("connu") is not True

    def _suivi_actif(self, mac, a):
        return mac != self.moi and a.get("connu") is True and a.get("prevenir") is True

    def reglages_suivi(self):
        with self.lock:
            return {"alerte_inconnus": self.suivi["alerte_inconnus"], "modes": list(MODES_ALERTE),
                    "suivis": sum(1 for m, a in self.connus.items() if self._suivi_actif(m, a)), "suivis_max": SUIVIS_MAX}

    # --- modification depuis l'interface --------------------------------------------------------
    def renommer(self, mac, nom):
        mac = (mac or "").lower()
        nom = verifier_nom(nom)
        with self.lock:
            a = self.connus.get(mac)
            if a is None:
                raise ApiError(404, "Cet appareil n'est pas (ou plus) connu.", "appareil")
            if (a.get("nom_perso") or "") == nom:
                return self._vue(mac)
            a["nom_perso"] = nom
            self._sauver()
        return self._vue(mac)

    def reconnaitre(self, mac, connu):
        """1.0.58 : « de la maison » ou non. Ne plus reconnaître un appareil coupe aussi « Préviens-moi »."""
        mac = (mac or "").lower()
        if not isinstance(connu, bool):
            raise ApiError(400, "Champ « connu » invalide (vrai ou faux).", "connu")
        with self.lock:
            a = self.connus.get(mac)
            if a is None:
                raise ApiError(404, "Cet appareil n'est pas (ou plus) connu.", "appareil")
            if mac == self.moi:
                raise ApiError(400, "Le Pi lui-même est toujours de la maison.", "appareil")
            a["connu"] = connu
            if not connu:
                a["prevenir"] = False
                self._presence.pop(mac, None)
            self._sauver()
        return self._vue(mac)

    def prevenir(self, mac, actif):
        """1.0.58 : « Préviens-moi quand il arrive ou part » (appareils connus seulement, 5 au plus)."""
        mac = (mac or "").lower()
        if not isinstance(actif, bool):
            raise ApiError(400, "Champ « prevenir » invalide (vrai ou faux).", "prevenir")
        with self.lock:
            a = self.connus.get(mac)
            if a is None:
                raise ApiError(404, "Cet appareil n'est pas (ou plus) connu.", "appareil")
            if actif:
                if mac == self.moi or a.get("connu") is not True:
                    raise ApiError(400, "Reconnais d'abord cet appareil comme étant de la maison.", "prevenir")
                if not a.get("prevenir") and sum(1 for m, x in self.connus.items()
                                                 if self._suivi_actif(m, x)) >= SUIVIS_MAX:
                    raise ApiError(400, "%d appareils suivis au plus : coupe « Préviens-moi » sur un autre d'abord."
                                   % SUIVIS_MAX, "prevenir")
                self._presence[mac] = mac in self.en_ligne       # point de départ : pas d'alerte pour l'état actuel
            else:
                self._presence.pop(mac, None)
            a["prevenir"] = actif
            self._sauver()
        return self._vue(mac)

    def tout_reconnaitre(self):
        """1.0.58 : les appareils présents maintenant deviennent « de la maison ». Une seule écriture."""
        with self.lock:
            n = 0
            for mac in self.en_ligne:
                a = self.connus.get(mac)
                if a is not None and self._inconnu(mac, a):
                    a["connu"] = True
                    n += 1
            if n:
                self._sauver()
        return n

    def regler_suivi(self, b):
        v = b.get("alerte_inconnus") if isinstance(b, dict) else None
        if v not in MODES_ALERTE:
            raise ApiError(400, "Alerte pour un inconnu : « jamais », « une_fois » ou « chaque_jour ».", "alerte_inconnus")
        with self.lock:
            if self.suivi["alerte_inconnus"] != v:
                self.suivi["alerte_inconnus"] = v
                self._sauver()
        return self.reglages_suivi()

    def oublier(self, mac):
        mac = (mac or "").lower()
        with self.lock:
            if mac == self.moi:
                raise ApiError(400, "Le Pi lui-même ne peut pas être oublié.", "appareil")
            if self.connus.pop(mac, None) is None:
                raise ApiError(404, "Cet appareil n'est pas (ou plus) connu.", "appareil")
            self.en_ligne.discard(mac)
            self._presence.pop(mac, None)
            self._sauver()

    def _vue(self, mac):
        return next((x for x in self.liste() if x["mac"] == mac), None)

    def _sauver(self):
        """Appareils et réglages du suivi (1.0.58) : une seule écriture, aucune si rien n'a changé."""
        if self.state is not None:
            # 1.0.71 (B71-01) : du téléphone suivi, l'état (sauvegardé) ne garde que le jour, jamais l'heure à laquelle on l'a vu
            tel = self.suivi_tel()
            self.state.set_plusieurs({"appareils": {k: dict(v, derniere_vue=(v.get("derniere_vue") or 0) // 86400 * 86400) if k == tel else dict(v)
                                                    for k, v in self.connus.items()},
                                      "appareils_suivi": dict(self.suivi)})

    # --- balayage ------------------------------------------------------------------------------
    def _boucle(self):
        time.sleep(20)                        # laisse le réseau se lever au démarrage
        while not self.stop.is_set():
            try:
                self.res = self.mesure()
            except Exception:                 # une mesure ratée ne doit jamais gêner le démon
                pass
            self.stop.wait(PERIODE)

    def _reseau(self):
        """(interface, adresse, réseau /24) de la route par défaut."""
        r = self.sys.run(["ip", "-4", "-o", "route", "get", "1.1.1.1"], timeout=5)
        mots = (r.out or "").split()
        if not r.ok or "dev" not in mots or "src" not in mots:
            return None
        dev, src = mots[mots.index("dev") + 1], mots[mots.index("src") + 1]
        net = ipaddress.ip_network(src + "/24", strict=False)
        return dev, src, net

    def chercher_nom(self, ip):
        """Nom d'un appareil : DNS inverse (la Livebox connaît ses clients DHCP), sinon mDNS."""
        r = self.sys.run(["getent", "hosts", ip], timeout=3)
        n = lire_getent(r.out, ip) if r.ok else ""
        if not n and self.sys.which("avahi-resolve"):
            r = self.sys.run(["avahi-resolve", "-4", "-a", ip], timeout=3)
            n = lire_avahi(r.out, ip) if r.ok else ""
        return n

    def integrer(self, vus, moi=None):
        """Range un balayage ({mac: ip}, + (mac, ip, nom) du Pi) dans la liste des appareils connus.
        Écrit l'état au plus une fois, et seulement si quelque chose d'important a changé.
        Retourne la liste des nouveaux appareils (vide au premier balayage, qui apprend)."""
        now = int(self.sys.now())
        mono = self.sys.monotonic()
        vus = {m.lower(): ip for m, ip in list(vus.items())[:1024] if isinstance(m, str) and RE_MAC.match(m.lower())}
        if moi and moi[0]:
            self.moi = moi[0].lower()
            vus[self.moi] = moi[1]
        # noms cherchés hors verrou (getent peut prendre quelques secondes)
        noms, inconnus = {}, 0
        for mac, ip in vus.items():
            if mac == self.moi and moi:
                noms[mac] = moi[2]
                continue
            a = self.connus.get(mac)
            if a is None and not self.apprentissage:
                inconnus += 1
                if inconnus > NOUVEAUX_PAR_BALAYAGE:
                    continue                  # 1.0.49 : pas de recherche de nom pour un flot d'inconnus
            if a is None or a.get("ip") != ip or mono - self._noms_le.get(mac, -1e9) > NOMS_REVUS:
                try:
                    noms[mac] = self.chercher_nom(ip)
                except Exception:
                    noms[mac] = (a or {}).get("nom_auto", "")
                self._noms_le[mac] = mono
        nouveaux, change, mineur = [], False, False
        with self.lock:
            # 1.0.49 (G3-02) : oubli des appareils sans nom choisi, non revus depuis 90 jours (jamais ceux que Justin
            # a nommés, jamais le Pi lui-même)
            for mac in [m for m, a in self.connus.items() if not a.get("nom_perso") and not a.get("connu")
                        and m not in vus and m != self.moi and now - (a.get("derniere_vue") or 0) > OUBLI_S]:
                del self.connus[mac]
                change = True
            ajoutes = 0
            for mac, ip in vus.items():
                a = self.connus.get(mac)
                if a is None:
                    if not self.apprentissage and mac != self.moi and ajoutes >= NOUVEAUX_PAR_BALAYAGE:
                        continue                      # le reste attendra les balayages suivants
                    if len(self.connus) >= MAX_APPAREILS and not self._faire_place(vus):
                        continue                      # plein d'appareils nommés ou présents : on n'ajoute rien
                    a = self.connus[mac] = {"nom_perso": "", "premiere_vue": now, "derniere_vue": now,
                                            "ip": ip, "nom_auto": noms.get(mac, ""), "connu": mac == self.moi,
                                            "prevenir": False}
                    change = True
                    ajoutes += 1
                    if not self.apprentissage and mac != self.moi:
                        nouveaux.append(mac)
                    continue
                if a.get("ip") != ip:
                    a["ip"], mineur = ip, True       # 1.0.49 : une adresse qui change n'impose pas d'écrire tout de suite
                if mac in noms and noms[mac] and noms[mac] != a.get("nom_auto"):
                    a["nom_auto"], change = noms[mac], True
                a["derniere_vue"] = now
                mineur = True
            self.en_ligne = set(vus)
            # 1.0.58 : alertes « inconnu » (arrivée, rappel du jour) et allées et venues des appareils suivis. Calculées
            # sous le verrou, envoyées après ; l'heure du dernier rappel part avec l'écriture ci-dessous.
            if self.apprentissage:
                self.suivi["rappel"] = now          # installation : un jour pour reconnaître ce qui est déjà là
            alertes = self._suivre(now, vus, nouveaux)
            if alertes.pop("ecrire", False):
                change = True
            if len(self._noms_le) > 2 * MAX_APPAREILS:
                self._noms_le = {m: t for m, t in self._noms_le.items() if m in self.connus}
            # 1.0.49 : l'état (fichier entier) n'est réécrit que si quelque chose d'utile a changé (appareil nouveau ou
            # oublié, nom trouvé) ; adresses et dates de dernière vue, au plus une fois par heure.
            if change or self.apprentissage or (mineur and now - self._ecrit >= PERSISTE_VU):
                self._sauver()
                self._ecrit = now
            self.apprentissage = False
            for mac in nouveaux:
                a = self.connus[mac]
                self.nouveaux.insert(0, {"t": now, "mac": mac, "ip": a["ip"], "nom": self.nom(a)})
            del self.nouveaux[NOUVEAUX_MAX:]
        self._envoyer(alertes)
        if nouveaux and self.sur_nouveaux is not None:      # 1.0.60 : rapport du mois (appareils inconnus vus)
            try:
                self.sur_nouveaux(len(nouveaux))
            except Exception:
                pass
        return nouveaux

    def _faire_place(self, vus):
        """Retire l'appareil sans nom choisi, absent de ce balayage, vu il y a le plus longtemps. Faux si aucun."""
        cands = [(a.get("derniere_vue") or 0, m) for m, a in self.connus.items()
                 if not a.get("nom_perso") and not a.get("connu") and m not in vus and m != self.moi]
        if not cands:
            return False
        del self.connus[min(cands)[1]]
        return True

    def _suivre(self, now, vus, nouveaux):
        """(sous le verrou) Alertes à envoyer : {"inconnus": [...], "rappel": [...], "presence": [...], "ecrire": bool}."""
        mode = self.suivi["alerte_inconnus"]
        out = {"inconnus": [], "rappel": [], "presence": [], "ecrire": False}
        neufs = [m for m in nouveaux if self._inconnu(m, self.connus.get(m) or {})]
        if neufs and mode != "jamais":
            out["inconnus"] = [self._fiche(m) for m in neufs]
            self.suivi["rappel"] = now
            out["ecrire"] = True
        elif mode == "chaque_jour":
            presents = [m for m in vus if m in self.connus and self._inconnu(m, self.connus[m])]
            if presents and now - (self.suivi.get("rappel") or 0) >= RAPPEL_S:
                presents.sort(key=lambda m: -(self.connus[m].get("premiere_vue") or 0))
                out["rappel"] = [self._fiche(m) for m in presents]
                self.suivi["rappel"] = now
                out["ecrire"] = True
        out["arrivees"] = self._arrivees_absent(now, vus, out["inconnus"])
        # allées et venues (présence lissée) ; un appareil vu pour la première fois depuis le démarrage : point de départ
        for mac in [m for m in self._presence if not self._suivi_actif(m, self.connus.get(m) or {})]:
            del self._presence[mac]
        for mac, a in self.connus.items():
            if not self._suivi_actif(mac, a):
                continue
            avant = self._presence.get(mac)
            if mac in vus:
                present = True
            elif avant and now - (a.get("derniere_vue") or 0) >= ABSENCE_S:
                present = False
            else:
                present = bool(avant)
            self._presence[mac] = present
            if avant is not None and present != avant:
                out["presence"].append(dict(self._fiche(mac), arrive=present))
        return out

    def _arrivees_absent(self, now, vus, deja):
        """(sous le verrou) Mode Absent : les appareils inconnus qui ARRIVENT (pas vus depuis 10 min, ou jamais depuis
        le début du mode). Le premier balayage du mode sert de point de départ (ce qui est déjà là ne sonne pas)."""
        try:
            absent = bool(self.mode_absent())
        except Exception:
            absent = False
        if not absent:
            self._absent_vus, self._absent_dernier = None, set()
            return []
        presents = [m for m in vus if m != self.moi and m in self.connus and self._inconnu(m, self.connus[m])][:256]
        premier = self._absent_vus is None
        vus_avant = self._absent_vus or {}
        dejas = {f["mac"] for f in deja}
        # arrivée = absent du balayage précédent ET pas vu depuis 10 min (une veille du Wi-Fi n'est pas une arrivée)
        precedent = self._absent_dernier
        arrivees = [] if premier else [m for m in presents if m not in dejas and m not in precedent and
                                       (m not in vus_avant or now - vus_avant[m] >= ABSENCE_S)]
        self._absent_dernier = set(presents)
        vus_avant = {m: t for m, t in vus_avant.items() if now - t < 86400}
        vus_avant.update({m: now for m in presents})
        if len(vus_avant) > 512:
            vus_avant = dict(sorted(vus_avant.items(), key=lambda x: -x[1])[:512])
        self._absent_vus = vus_avant
        return [self._fiche(m) for m in arrivees[:NOUVEAUX_PAR_BALAYAGE]]

    def _alerter(self, macs):
        """Alerte « appareil inconnu » pour ces adresses (forme d'avant la 1.0.58, gardée pour les essais)."""
        self._envoyer({"inconnus": [self._fiche(m) for m in macs]})

    def _fiche(self, mac):
        a = self.connus.get(mac) or {}
        return {"mac": mac, "ip": a.get("ip") or "", "nom": self.nom(a)}

    def _envoyer(self, alertes):
        """Libellé FIXE (journal, liste des alertes, interface) ; le nom, venu du réseau, seulement dans le texte envoyé
        (texte_envoi), après agents.texte_alerte (ni lien, ni balisage, ni mention)."""
        from .agents import texte_alerte

        def nom(f):
            return texte_alerte(f["nom"], 40) if f["nom"] else ""

        def detail(f):
            n = nom(f)
            adr = " · ".join(x for x in (f["ip"], f["mac"].upper()) if x)
            return "%s (%s)" % (n, adr) if n else adr

        inc = alertes.get("inconnus") or []
        if len(inc) > 1:                         # A58-07 : une seule alerte par balayage, quel que soit leur nombre
            self.alerte("nouvel_appareil", "warn", "%d appareils inconnus sur le réseau" % len(inc),
                        texte_envoi="%d appareils inconnus sur le réseau : %s…" % (len(inc), ", ".join(detail(f) for f in inc[:3])),
                        cle_limite=("nouvel_appareil", "lot", tuple(f["mac"] for f in inc[:8])), appareils=[f["mac"] for f in inc])
        else:
            for f in inc:
                self.alerte("nouvel_appareil", "warn", "Appareil inconnu sur le réseau",
                            texte_envoi="Appareil inconnu sur le réseau : %s" % detail(f),
                            cle_limite=("nouvel_appareil", f["mac"]), mac=f["mac"], ip=f["ip"])
        for f in alertes.get("arrivees") or []:          # 1.0.59 : mode Absent (libellé fixe, comme ci-dessus)
            self.alerte("nouvel_appareil", "warn", "Mode Absent : un appareil inconnu arrive sur le réseau",
                        texte_envoi="Mode Absent : un appareil inconnu arrive sur le réseau : %s" % detail(f),
                        cle_limite=("nouvel_appareil", "absent", f["mac"], int(self.sys.now()) // ABSENCE_S),
                        mac=f["mac"], ip=f["ip"])
        rap = alertes.get("rappel") or []
        if rap:
            libelle = ("Un appareil inconnu est toujours sur le réseau" if len(rap) == 1
                       else "%d appareils inconnus sont toujours sur le réseau" % len(rap))
            self.alerte("nouvel_appareil", "warn", libelle,
                        texte_envoi="%s : %s%s" % (libelle, ", ".join(detail(f) for f in rap[:3]), "…" if len(rap) > 3 else ""),
                        cle_limite=("nouvel_appareil", "rappel", int(self.sys.now()) // RAPPEL_S))
        for f in alertes.get("presence") or []:
            n = nom(f) or "Un appareil suivi"
            if f["arrive"]:
                self.alerte("presence", "info", "Appareil suivi : arrivé sur le réseau",
                            texte_envoi="%s vient d'arriver sur le réseau de la maison." % n,
                            cle_limite=("presence", f["mac"], "arrive", int(self.sys.now())), mac=f["mac"])
            else:
                self.alerte("presence", "info", "Appareil suivi : parti du réseau",
                            texte_envoi="%s n'est plus sur le réseau de la maison depuis 10 minutes." % n,
                            cle_limite=("presence", f["mac"], "parti", int(self.sys.now())), mac=f["mac"])

    def mesure(self):
        r = self._reseau()
        if not r:
            return None
        dev, src, net = r
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            for h in net.hosts():
                if str(h) == src:
                    continue
                try:
                    s.sendto(b"\0", (str(h), 9))
                except OSError:
                    pass
                time.sleep(0.004)             # ~1 s pour tout le réseau, sans saturer un Wi-Fi faible
        finally:
            s.close()
        time.sleep(3)                         # le temps que les réponses ARP arrivent
        vus = lire_arp(self.sys.read("/proc/net/arp", ""), dev, net)
        mac_pi = (self.sys.read("/sys/class/net/%s/address" % dev, "") or "").strip().lower()
        try:
            self.integrer(vus, (mac_pi, src, self.sys.hostname()) if RE_MAC.match(mac_pi) else None)
        except Exception:
            pass
        ts = None
        if self.sys.which("tailscale"):
            t = self.sys.run(["tailscale", "status", "--json"], timeout=8)
            if t.ok:
                try:
                    pairs = (json.loads(t.out).get("Peer") or {}).values()
                    ts = sum(1 for p in pairs if p.get("Online"))
                except ValueError:
                    ts = None
        # + 1 : le hub lui-même est un appareil du réseau
        return {"appareils": len(vus) + 1, "tailscale": ts, "maj": int(self.sys.now())}

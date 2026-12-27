"""Présence du téléphone de Justin (1.0.71) : mode Absent automatique et historique des arrivées et départs. Vit sur le hub.

TOUT EST ÉTEINT AU DÉPART (trois cases séparées) : suivre le téléphone, passer en mode Absent, garder l'historique.

D'OÙ VIENT L'INFORMATION. Du balayage que voisins.py fait déjà toutes les 5 minutes : AUCUN relevé de plus. Justin désigne un appareil
« de la maison ». Le lien Bluetooth de l'iPhone (iphone.py) n'est pas utilisé : il est expérimental, et bluetoothctl peut rendre des
services gardés en mémoire quand le téléphone est parti ; il dirait « là » à tort.

CE QUE ÇA NE SAIT PAS FAIRE. Un téléphone en veille peut ne pas répondre plusieurs fois de suite ; son adresse Wi-Fi privée peut changer
(réglage « Fixe » de l'iPhone pour ce réseau) : il a alors l'air parti. Rien ici n'est une preuve, seulement un indice lissé :
  départ      absent de TOUS les balayages sûrs depuis N minutes de suite (N dans une liste fermée), trois balayages au moins ;
  arrivée     vu une fois ;
  incertain   balayage raté, trop ancien, ou qui n'a vu aucun autre appareil (réseau en panne) : le compte repart de zéro, rien ne change ;
  la nuit     (plage réglable) un départ n'est jamais conclu : le téléphone dort.

N'IMPORTE QUEL APPAREIL DU RÉSEAU PEUT IMITER CE TÉLÉPHONE (son adresse se copie) : la présence règle du confort, jamais de la sécurité.
Pour une automatisation, elle compte comme un déclencheur extérieur (automatismes.py).

LE MODE. Au départ, seulement si la tour est en mode Normal : mode Absent, sans fin. Au retour : si la tour est en Absent et que ce mode
vient de CE départ (posé ici, ou par une automatisation que le départ a lancée : modes.py, « par »), la tour reprend le mode d'avant le
départ. Un mode choisi à la main entre-temps, même Absent, n'est jamais touché. Un Absent que Justin a posé lui-même (bouton, page, raccourci,
routine) moins de 30 minutes avant le départ, quand « Absent tout seul » est allumé, veut dire « je pars » : il finit aussi au retour.

HISTORIQUE. /var/lib/ydz/presence.json : 30 jours, 400 lignes au plus, écrit seulement quand quelque chose change, hors de la sauvegarde
(sinon « effacer » ne serait pas vrai). Lu seulement avec une session (routes en preuve forte) ; ni l'écran seul, ni les visiteurs, ni un
rapport, ni le diagnostic, ni le journal d'activité. L'état (clé « presence_etat ») dit seulement
« là » ou « parti ». Ce que les actions d'un départ ou d'un retour écrivent AILLEURS (journal d'activité, alertes, tâches) porte une
marque muette (core.avec_marque) : 30 jours au plus, et « effacer » l'emporte. Case éteinte : aucune allée ni venue datée n'est écrite, ici ni dans le journal des
routines (Routines.noter) ; « effacer » efface les deux, et la date gardée dans l'état.
"""
import json
import threading
import time

from .core import ApiError, avec_marque
from .ecran_vivant import Debit, champs
from .horloge import RE_HEURE, entier
from .maison import dans_plage
from .voisins import RE_MAC

CLE, CLE_ETAT, CLE_MODE = "presence", "presence_etat", "presence_mode"
FICHIER = "/var/lib/ydz/presence.json"
MINUTES = (10, 15, 20, 30, 45, 60)
JOURS_GARDES, LIGNES_MAX = 30, 400
BALAYAGES_MIN = 3
AVANT_S = 30 * 60                          # Absent posé par Justin si peu avant de partir : « je pars »
TROU_S = 12 * 60                           # plus de 12 minutes entre deux balayages : on ne sait pas ce qui s'est passé
DEFAUT = {"actif": False, "mac": None, "absent_auto": False, "historique": False, "minutes": 15, "nuit_debut": "22:00", "nuit_fin": "08:00"}
ACTIONS = {"regler": set(DEFAUT), "effacer": set()}


class Presence:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()                        # pris AVANT celui de Modes, jamais après
        self.debit = Debit(self.sys.monotonic)
        self.sur_evenement = None                            # automatismes : fonction("arrivee" ou "depart")
        self._vu = None                                      # le dernier balayage traité
        self._balayage_m = None                              # monotone de ce balayage
        self._absent = None                                  # [monotone du premier balayage sans lui, nombre] ou None
        self._depuis = None                                  # l'instant de la dernière allée ou venue : en mémoire (l'historique, s'il est gardé, le sait aussi)
        self._jour = None
        self._vu_t = None                                    # l'heure du dernier balayage qui l'a vu

    def reglages(self):
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        r = {k: d.get(k) is True for k in ("actif", "absent_auto", "historique")}
        r["mac"] = d["mac"] if isinstance(d.get("mac"), str) and RE_MAC.match(d["mac"]) else None
        r["minutes"] = d["minutes"] if type(d.get("minutes")) is int and d["minutes"] in MINUTES else DEFAUT["minutes"]
        for k in ("nuit_debut", "nuit_fin"):
            r[k] = d[k] if isinstance(d.get(k), str) and RE_HEURE.fullmatch(d[k]) else DEFAUT[k]
        r["actif"] = r["actif"] and r["mac"] is not None
        return r

    def suit(self):
        return self.reglages()["actif"]

    def etat(self):
        """{"present", "depuis"} gardé, ou None : on ne sait pas encore."""
        d = self.state.get(CLE_ETAT)
        return {"present": d["present"], "depuis": d["depuis"]} if isinstance(d, dict) and isinstance(d.get("present"), bool) and entier(d.get("depuis"), 0, 2 ** 40) else None

    # ------------------------------------------------------------------------------------- le temps passe
    def tick(self):
        """Boucle du hub (toutes les 2 s). Ne lève jamais, ne demande rien au réseau."""
        try:
            self._purger()
            r = self.reglages()
            if not r["actif"]:
                return
            quoi = None
            with self.lock:
                b = self._balayage(r["mac"])
                if b is not None:
                    with avec_marque(True):
                        quoi = self._suivre(r, *b)
            if quoi and self.sur_evenement:
                self.sur_evenement(quoi)
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : présence : %r" % ex, flush=True)

    def _balayage(self, mac):
        """Un nouveau balayage de voisins.py : (vu, sûr), ou None s'il n'y en a pas de nouveau."""
        v, mono = self.hub.voisins, self.sys.monotonic()
        res = v.res
        if self._balayage_m is not None and mono - self._balayage_m > TROU_S:
            self._absent = None
        if not isinstance(res, dict):                        # réseau introuvable au dernier balayage
            self._absent = None
            return None
        if res is self._vu:
            return None
        self._vu, self._balayage_m = res, mono
        with v.lock:
            en_ligne, moi = set(v.en_ligne), v.moi
        return mac in en_ligne, bool(en_ligne - {mac, moi})

    def _suivre(self, r, vu, sur):
        """(sous self.lock) Rend « arrivee », « depart » ou None."""
        e, now, mono = self.etat(), int(self.sys.now()), self.sys.monotonic()
        if vu:
            self._absent, self._vu_t = None, now
            if e is None:
                self._ecrire(True, now)                      # point de départ : on le voit pour la première fois
                return None
            if e["present"]:
                return None
            self._ecrire(True, now, r["historique"])
            self._rendre_mode(now)
            return "arrivee"
        if not sur or e is None or not e["present"] or self._de_nuit(r):
            self._absent = None
            return None
        if self._absent is None:
            self._absent = [mono, 0]
        self._absent[1] += 1
        if mono - self._absent[0] < r["minutes"] * 60 or self._absent[1] < BALAYAGES_MIN:
            return None
        self._absent = None
        self._retenir_mode()
        self._ecrire(False, now, r["historique"])
        if r["absent_auto"] and not self.hub.routines.suspendu():
            self._poser_mode(now)
        self._vu_t = None
        return "depart"

    def _de_nuit(self, r):
        t = time.localtime(self.sys.now())
        return dans_plage(t.tm_hour * 60 + t.tm_min, r["nuit_debut"], r["nuit_fin"])

    def _ecrire(self, present, now, historique=False):
        self._depuis = now
        self.state.set(CLE_ETAT, {"present": present, "depuis": 0})      # jamais la date ici : l'état part dans la sauvegarde
        if historique:
            self._noter(present, now)

    # ------------------------------------------------------------------------------------- le mode de la tour
    def _retenir_mode(self):
        """Au départ : le mode de la tour, pour le retour."""
        e = self.hub.modes.etat()
        self.state.set(CLE_MODE, {"avant": {k: list(e[k]) if k == "par" else e[k] for k in ("id", "debut", "fin", "duree", "par")}})

    def _poser_mode(self, now):
        m = self.hub.modes
        with m.lock:
            e = m.etat()
            if e["id"] == "normal":
                m.imposer("absent", debut=now, par=("depart",))
            elif e["id"] == "absent" and not e["apres_vacances"] and self._vu_t and (e["debut"] or 0) >= self._vu_t - AVANT_S \
                    and all(o == "ecran" or o.startswith("jeton:") for o in e["par"]):
                a = m.precedent                              # le mode que ce « je pars » a remplacé ; oublié par un redémarrage : Normal
                self.state.set(CLE_MODE, {"avant": dict(a, par=list(a["par"])) if a else {"id": "normal"}, "main": True})
                m.adopter("depart")

    def _rendre_mode(self, now):
        m, d = self.hub.modes, self.state.get(CLE_MODE)
        with m.lock:
            e = m.etat()
            if e["id"] != "absent" or e["apres_vacances"] or "depart" not in e["par"]:
                if d is not None:
                    self.state.set(CLE_MODE, None)
                return
            a = d.get("avant") if isinstance(d, dict) else None
            a = a if isinstance(a, dict) else {}
            if isinstance(d, dict) and d.get("main") is True:
                self.hub.activite.auto("Mode Absent terminé : retour au mode d'avant", categorie="mode")
                self.hub.routines.noter("Mode Absent", "présence", True, "Terminé au retour de ton téléphone : tu l'avais mis moins de 30 minutes avant de partir.", ("arrivee",))
            t = {k: a[k] if entier(a.get(k), 0, 2 ** 40) else None for k in ("debut", "fin")}
            if a.get("id") in ("nuit", "absent", "cinema", "travail") and (t["fin"] or a["id"] != "travail") and (t["fin"] is None or t["fin"] > now):
                m.imposer(a["id"], debut=t["debut"], fin=t["fin"], duree=a.get("duree"), plus={CLE_MODE: None}, par=(m.origine_propre(a.get("par") or None) + ("arrivee",))[-8:])
            else:
                m.imposer("normal", plus={CLE_MODE: None}, par=("arrivee",))

    # ------------------------------------------------------------------------------------- historique
    def _lire(self):
        try:
            d = json.loads(self.sys.read(FICHIER, "", maxi=100_000) or "[]")
        except (OSError, ValueError, RecursionError):
            return []
        return [{"t": x["t"], "present": x["present"]} for x in (d if isinstance(d, list) else [])
                if isinstance(x, dict) and entier(x.get("t"), 0, 2 ** 40) and isinstance(x.get("present"), bool)][-LIGNES_MAX:]

    def _garder(self, l):
        now = self.sys.now()
        return [x for x in l if now - JOURS_GARDES * 86400 <= x["t"] <= now + 86400][-LIGNES_MAX:]

    def _noter(self, present, now):
        self._sauver(self._garder(self._lire() + [{"t": now, "present": present}]))

    def _sauver(self, l):
        try:
            if l:
                self.sys.write(FICHIER, json.dumps(l, separators=(",", ":")), mode=0o600)
            elif self.sys.exists(FICHIER):
                self.sys.remove(FICHIER)
        except OSError:
            pass

    def _purger(self):
        """Une fois par jour, même quand tout est éteint : ce qui a plus de 30 jours disparaît du disque."""
        jour = int(self.sys.now() // 86400)
        if jour == self._jour:
            return
        self._jour = jour
        self.hub.routines.oublier_presence(self.sys.now() - JOURS_GARDES * 86400)
        self.hub.oublier_effacables(self.sys.now() - JOURS_GARDES * 86400)
        with self.lock:
            l = self._lire()
            if l and self._garder(l) != l:
                self._sauver(self._garder(l))

    # ------------------------------------------------------------------------------------- les routes (preuve forte)
    def status(self):
        r, v = self.reglages(), self.hub.voisins
        l = [x for x in v.liste() if x["connu"] and not x["moi"]]
        a = next((x for x in l if x["mac"] == r["mac"]), None)
        with self.lock:
            e = self.etat() if r["actif"] else None
            if e:
                e["depuis"] = self._depuis
            hist = self._garder(self._lire())[::-1]
            if e and not e["depuis"] and hist and hist[0]["present"] == e["present"]:      # la tour a redémarré : l'historique le sait encore
                e["depuis"] = hist[0]["t"]
        return {"reglages": r, "minutes": list(MINUTES), "appareils": [{"mac": x["mac"], "nom": x["nom"] or "Appareil sans nom", "en_ligne": x["en_ligne"]} for x in l][:200],
                "telephone": {"nom": a["nom"] or "Appareil sans nom", "derniere_vue": a["derniere_vue"]} if a else None,
                "etat": e, "historique": hist, "jours": JOURS_GARDES, "mode_pose": (lambda m: m["id"] == "absent" and "depart" in m["par"])(self.hub.modes.etat())}

    def _oublier(self):
        """Toute allée ou venue datée : l'historique, les lignes du journal des routines qu'elles ont causées, la date de la dernière. Reste
        seulement « le téléphone est parti » quand c'est le cas, sans date : sans lui, le retour ne serait pas vu et le mode Absent resterait."""
        self._sauver([])
        self._depuis = None
        e = self.etat()
        self.state.set(CLE_ETAT, {"present": False, "depuis": 0} if e and not e["present"] else None)
        self.hub.routines.oublier_presence()
        self.hub.oublier_effacables()                        # et ce que leurs actions ont écrit ailleurs

    def agir(self, b, client=None):
        """POST /api/presence."""
        a = champs(b, ACTIONS)
        with self.lock:
            self.debit.compter(client)
            if a == "effacer":
                self._oublier()
                return
            r = self.reglages()
            avant = dict(r)
            if not set(b) - {"action"}:
                raise ApiError(400, "Rien à régler.", "champ")
            for k in ("actif", "absent_auto", "historique"):
                if k in b:
                    if not isinstance(b[k], bool):
                        raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
                    r[k] = b[k]
            if "mac" in b:
                if not isinstance(b["mac"], str) or not any(x["mac"] == b["mac"] and x["connu"] and not x["moi"] for x in self.hub.voisins.liste()):
                    raise ApiError(400, "Choisis un appareil reconnu comme étant de la maison (Réseau).", "mac")
                r["mac"] = b["mac"]
            if "minutes" in b:
                if type(b["minutes"]) is not int or b["minutes"] not in MINUTES:
                    raise ApiError(400, "Absent depuis : %s minutes." % ", ".join(map(str, MINUTES)), "minutes")
                r["minutes"] = b["minutes"]
            for k in ("nuit_debut", "nuit_fin"):
                if k in b:
                    if not isinstance(b[k], str) or not RE_HEURE.fullmatch(b[k]):
                        raise ApiError(400, "Une heure de la forme 22:00.", k)
                    r[k] = b[k]
            if r["nuit_debut"] == r["nuit_fin"]:
                raise ApiError(400, "La plage de nuit doit durer un peu : le téléphone en veille ne répond pas toujours.", "nuit_fin")
            if r["actif"] and r["mac"] is None:
                raise ApiError(400, "Désigne d'abord ton téléphone.", "mac")
            self.state.set(CLE, r)
            if avant["historique"] and not r["historique"]:
                self._oublier()                              # case éteinte : ce qui était gardé s'en va aussi
            if r["mac"] != avant["mac"] or r["actif"] != avant["actif"]:      # un autre téléphone, ou un suivi repris : tout est à revoir
                self._absent = None
                self._vu = self.hub.voisins.res
                self._depuis = None
                self.state.set(CLE_ETAT, None)
                if self.state.get(CLE_MODE) is not None:
                    self.state.set(CLE_MODE, None)           # le mode Absent posé ici reste ; Justin est là, il choisit

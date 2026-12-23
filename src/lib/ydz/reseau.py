"""Réseau de la maison (1.0.10) : qualité du Wi-Fi du Pi, test de débit la nuit, pubs bloquées par Pi-hole.

Tout tourne dans un fil à part, seulement sur le vrai système : la simulation et les tests
n'envoient rien dehors. Le test de débit (les seuls octets qui sortent vers Internet) utilise
les points de mesure publics de Cloudflare, une fois par nuit à 03:30 ou à la demande.
Pi-hole est interrogé en local (sur le nœud où l'app est installée), avec le mot de passe que
YDZ a enregistré pour l'app ; la session obtenue est gardée tant qu'elle est valable.
"""
import re
import threading
import time

from .core import ApiError

URL_DOWN = "https://speed.cloudflare.com/__down?bytes=25000000"
URL_PING = "https://speed.cloudflare.com/__down?bytes=0"
URL_UP = "https://speed.cloudflare.com/__up"
OCTETS_UP = 10_000_000
ENTETES = {"User-Agent": "YDZ-OS"}
HEURE_DEBIT = (3, 30)
DEBITS_MAX = 30
PIHOLE_PORT = 8081
PIHOLE_PERIODE = 300

# --- contrôle réseau horaire (1.0.15) -------------------------------------------------------
URL_DOWN_LEGER = "https://speed.cloudflare.com/__down?bytes=10000000"   # ~10 Mo
OCTETS_UP_LEGER = 5_000_000                                             # ~5 Mo
URL_DNS = "https://speed.cloudflare.com/__down?bytes=0"                 # test DNS + joignabilité
HOTE_DNS = "one.one.one.one"
CONTROLE_INTERVALLES = (0, 30, 60, 180, 360, 1440)   # minutes (0 = désactivé) ; 1.0.59 : 6 h et 1 jour (forfait 4G)
CONTROLE_DEFAUT = 60
SEUIL_DEFAUT = 50                              # Mbit/s : alerte si le débit descend sous ce seuil
CONTROLES_JOURS = 7
OCTETS_PAR_CONTROLE = 15_000_000               # ~10 Mo descendants + 5 Mo montants
OCTETS_TEST_NUIT = 60_000_000                  # test complet : 2 x 25 Mo descendants + 10 Mo montants
# 1.0.59 : le test complet de la nuit ne tourne qu'avec un contrôle fréquent (3 h au plus) ; avec « 6 h », « 1 jour »
# ou « jamais » (forfait 4G), il se tait aussi. Le bouton « Lancer un test » reste toujours permis.
NUIT_SI_INTERVALLE_MAX = 180
ECO_INTERVALLES = {"jour": 1440, "jamais": 0}  # 1.0.59 : mode économie de données
# 1.0.62 : « seulement quand la tour est au calme » (activé par défaut, sans changer la cadence choisie). Une mesure due
# est repoussée (nouvel essai 5 min plus tard) si le processeur est chargé, si une sauvegarde, une mise à jour ou un
# téléchargement d'app est en cours, ou si le réseau est déjà chargé (elle fausserait le résultat et chargerait la 4G
# deux fois) ; jamais plus de 24 h après l'heure prévue : elle part alors quand même. La règle du mode économie
# (« jamais ») reste la plus forte : rien ne force une mesure qu'elle interdit.
CALME_CPU_PCT = 70                 # processeur occupé à 70 % ou plus…
CALME_CHARGE_COEUR = 0.8           # … ou charge sur 1 min de 0,8 par cœur
CALME_RESEAU_BPS = 3_000_000       # réseau déjà chargé : 3 Mbit/s ou plus (reçus + envoyés)
CALME_REESSAI_S = 300              # nouvel essai 5 min plus tard
CALME_MAX_S = 24 * 3600            # jamais repoussée plus de 24 h


# --- Wi-Fi ---------------------------------------------------------------------------------
def qualite(dbm):
    """-90 dBm -> 0 %, -50 dBm -> 100 % (linéaire entre les deux)."""
    if dbm is None:
        return None
    return int(round(max(0.0, min(100.0, (dbm + 90) * 2.5))))


def niveau(pct):
    if pct is None:
        return None
    return "excellent" if pct >= 75 else "bon" if pct >= 50 else "moyen" if pct >= 25 else "faible"


def lire_iw(texte):
    """Sortie de `iw dev wlan0 link` -> {ssid, signal_dbm, qualite_pct, debit_mbps, frequence_mhz, niveau}
    ou None si le Wi-Fi n'est pas connecté."""
    t = texte or ""
    if "Connected to" not in t:
        return None

    def cherche(motif, conv=str):
        m = re.search(motif, t, re.M)
        try:
            return conv(m.group(1).strip()) if m else None
        except ValueError:
            return None
    dbm = cherche(r"^\s*signal:\s*(-?\d+(?:\.\d+)?)\s*dBm", float)
    dbm = int(round(dbm)) if dbm is not None else None
    debit = cherche(r"^\s*tx bitrate:\s*([\d.]+)\s*MBit/s", float)
    freq = cherche(r"^\s*freq:\s*([\d.]+)", float)
    pct = qualite(dbm)
    return {"ssid": cherche(r"^\s*SSID:\s*(.+)$"), "signal_dbm": dbm, "qualite_pct": pct,
            "debit_mbps": round(debit) if debit is not None else None,
            "frequence_mhz": int(freq) if freq is not None else None, "niveau": niveau(pct)}


def lire_proc_wireless(texte, dev="wlan0"):
    """Repli sans `iw` : /proc/net/wireless (niveau du signal seulement)."""
    for ligne in (texte or "").splitlines():
        if ligne.strip().startswith(dev + ":"):
            c = ligne.split()
            try:
                dbm = int(float(c[3].rstrip(".")))
            except (IndexError, ValueError):
                return None
            if dbm >= 0:
                return None
            pct = qualite(dbm)
            return {"ssid": None, "signal_dbm": dbm, "qualite_pct": pct, "debit_mbps": None,
                    "frequence_mhz": None, "niveau": niveau(pct)}
    return None


# --- débit ---------------------------------------------------------------------------------
def ajouter_debit(liste, res, garder=DEBITS_MAX):
    """Ajoute un résultat à l'historique et ne garde que les `garder` derniers."""
    out = [x for x in (liste or []) if isinstance(x, dict)] + [res]
    return out[-garder:]


def mbps(octets, secondes):
    return round(octets * 8 / secondes / 1e6, 1) if octets and secondes else None


def mediane(v):
    v = sorted(v)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def mesurer_debit(sys):
    """Mesure réelle (2 téléchargements de 25 Mo, garde le meilleur ; 10 Mo envoyés ; latence médiane de 5)."""
    lat = sys.http_latence(URL_PING, 5, headers=ENTETES)
    downs = []
    for _ in range(2):
        r = sys.http_download_time(URL_DOWN, timeout=60, headers=ENTETES)
        if r and r[0] > 1_000_000:
            downs.append(mbps(*r))
    up = sys.http_upload_time(URL_UP, OCTETS_UP, timeout=60, headers=ENTETES)
    if not downs:
        return None
    p = mediane(lat)
    return {"t": int(sys.now()), "down_mbps": max(downs), "up_mbps": mbps(*up) if up else None,
            "ping_ms": round(p, 1) if p is not None else None}


def gigue(valeurs):
    """Gigue (jitter) : moyenne des écarts absolus entre latences successives (ms)."""
    v = [x for x in (valeurs or []) if x is not None]
    if len(v) < 2:
        return None
    return round(sum(abs(v[i] - v[i - 1]) for i in range(1, len(v))) / (len(v) - 1), 1)


def mesurer_controle(sys, n_sondes=8):
    """Contrôle léger (1.0.15) : ~10 Mo descendants, ~5 Mo montants, latence/gigue/perte (n petites requêtes),
    passerelle joignable, DNS qui répond, état du Wi-Fi du Pi. Renvoie un dict compact."""
    t = int(sys.now())
    lat = sys.http_sondes(URL_PING, n_sondes, headers=ENTETES)
    perte = round(100.0 * (n_sondes - len(lat)) / n_sondes, 1)
    ping = mediane(lat)
    down = sys.http_download_time(URL_DOWN_LEGER, timeout=40, headers=ENTETES)
    up = sys.http_upload_time(URL_UP, OCTETS_UP_LEGER, timeout=40, headers=ENTETES)
    down_mbps = mbps(*down) if down and down[0] > 500_000 else None
    gw = sys.passerelle()
    passerelle_ok = bool(gw) and sys.run(["ping", "-c", "1", "-W", "1", gw], timeout=3).ok if gw else None
    dns_ok = bool(sys.resolve(HOTE_DNS))
    internet = down_mbps is not None or bool(lat)
    return {"t": t, "down_mbps": down_mbps, "up_mbps": mbps(*up) if up else None,
            "ping_ms": round(ping, 1) if ping is not None else None, "gigue_ms": gigue(lat),
            "perte_pct": perte, "passerelle": passerelle_ok, "dns": dns_ok, "internet": internet}


def elaguer_controles(liste, maintenant, jours=CONTROLES_JOURS, maxi=400):
    """Garde les contrôles des `jours` derniers jours (et au plus `maxi`)."""
    limite = maintenant - jours * 86400
    out = [x for x in (liste or []) if isinstance(x, dict) and (x.get("t") or 0) >= limite]
    return out[-maxi:]


# --- Pi-hole -------------------------------------------------------------------------------
def resume_pihole(d):
    """Réponse de GET /api/stats/summary (Pi-hole v6) -> ce que YDZ affiche."""
    if not isinstance(d, dict) or not isinstance(d.get("queries"), dict):
        return None
    q, g = d["queries"], d.get("gravity") or {}

    def entier(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None
    pct = q.get("percent_blocked")
    try:
        pct = round(float(pct), 1)
    except (TypeError, ValueError):
        pct = None
    return {"bloquees": entier(q.get("blocked")), "requetes": entier(q.get("total")), "pourcentage": pct,
            "domaines_liste": entier(g.get("domains_being_blocked"))}


class Reseau:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.reel = type(self.sys).__name__ == "System"
        self.stop = threading.Event()
        self.wifi = None
        self.pihole = None
        self.debit_en_cours = False
        self.debit_erreur = None
        self.fil_debit = None
        self._debit_lock = threading.Lock()
        self._nuit_faite = None
        self._sid = None              # session Pi-hole (jamais exposée)
        self._sid_fin = 0
        self._sid_hote = None
        # 1.0.15 : contrôle réseau horaire
        self.controle_en_cours = False
        self._controle_lock = threading.Lock()
        self._prochain_controle = None   # monotonic de la prochaine mesure
        self._net_coupe_depuis = None    # horloge murale du début de la coupure Internet (alerte « rétabli »)
        self._sous_seuil = 0             # nombre de contrôles d'affilée sous le seuil de débit
        # 1.0.62 : mesure repoussée parce que la tour est occupée (en mémoire : l'échéance d'origine se recalcule d'après
        # le dernier contrôle gardé, donc un redémarrage du démon ne remet pas le compteur des 24 h à zéro)
        self.repousse = None             # {"raison", "depuis", "t", "limite", "quoi"} tant qu'une mesure attend
        self.derniere_repousse = None    # la dernière mesure repoussée, une fois faite (ou sautée)
        self._nuit_sautee = None         # jour où le test complet de la nuit a été sauté (la nuit suivante, il part)
        self._en_charge = False          # A62-09 : la prochaine mesure part tour occupée (au bout de 24 h)

    def start(self):
        if self.reel:
            threading.Thread(target=self._boucle, name="ydz-reseau", daemon=True).start()

    # --- contrôle horaire : réglages + état ------------------------------------------------------
    def controle_reglages(self):
        r = self.state.get("reseau_controle") or {}
        inter = r.get("intervalle_min")
        seuil = r.get("seuil_mbps")
        return {"intervalle_min": inter if inter in CONTROLE_INTERVALLES else CONTROLE_DEFAUT,
                "seuil_mbps": seuil if isinstance(seuil, int) and not isinstance(seuil, bool)
                and 1 <= seuil <= 10000 else SEUIL_DEFAUT,
                "calme": r.get("calme") if isinstance(r.get("calme"), bool) else True}

    def controles(self):
        return [x for x in (self.state.get("controles") or []) if isinstance(x, dict)]

    def regler_controle(self, b):
        r = self.controle_reglages()
        if "intervalle_min" in b:
            v = b["intervalle_min"]
            if v not in CONTROLE_INTERVALLES or isinstance(v, bool):
                raise ApiError(400, "Fréquence : 30 min, 1 h, 3 h, 6 h, 1 jour ou « jamais ».", "intervalle_min")
            r["intervalle_min"] = v
        if "seuil_mbps" in b:
            v = b["seuil_mbps"]
            if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 10000:
                raise ApiError(400, "Seuil de débit : de 1 à 10000 Mbit/s.", "seuil_mbps")
            r["seuil_mbps"] = v
        if "calme" in b:                                  # 1.0.62 : seulement quand la tour est au calme
            if not isinstance(b["calme"], bool):
                raise ApiError(400, "« calme » doit valoir vrai ou faux.", "calme")
            r["calme"] = b["calme"]
            if not b["calme"]:
                self.repousse = None
        self.state.set("reseau_controle", r)
        if "intervalle_min" in b:
            self._prochain_controle = None   # nouvelle fréquence : on replanifie (le réglage « calme » n'y touche pas)
        return self.status_controle()

    # --- 1.0.59 : cadence effective (mode économie de données) ---------------------------------------------
    def _eco(self):
        try:
            return self.hub.economie()
        except Exception:
            return False

    def intervalle_effectif(self):
        """Minutes entre deux contrôles, mode économie compris (une fois par jour, ou jamais)."""
        if self._eco():
            try:
                return ECO_INTERVALLES[self.hub.donnees.reglages()["eco_debit"]]
            except Exception:
                return ECO_INTERVALLES["jour"]
        return self.controle_reglages()["intervalle_min"]

    def test_nuit_permis(self):
        """Le test complet de la nuit : seulement hors économie, avec un contrôle toutes les 3 h ou plus souvent."""
        if self._eco():
            return False
        i = self.controle_reglages()["intervalle_min"]
        return 0 < i <= NUIT_SI_INTERVALLE_MAX

    @staticmethod
    def estimation_mo(intervalle_min):
        """Mo par jour consommés par la mesure de débit pour une cadence (contrôles + test complet de la nuit)."""
        par_jour = (24 * 60 / intervalle_min) if intervalle_min else 0
        nuit = OCTETS_TEST_NUIT if 0 < intervalle_min <= NUIT_SI_INTERVALLE_MAX else 0
        return round((par_jour * OCTETS_PAR_CONTROLE + nuit) / 1e6)

    def status_cadence(self):
        """Pour le panneau des données : cadence choisie, cadence effective et estimation de chaque choix."""
        r = self.controle_reglages()
        eff = self.intervalle_effectif()
        return {"intervalle_min": r["intervalle_min"], "effectif_min": eff, "eco": self._eco(),
                "test_nuit": self.test_nuit_permis(), "calme": r["calme"], "repousse": self.repousse,
                "derniere_repousse": self.derniere_repousse,
                "choix": [{"intervalle_min": i, "mo_jour": self.estimation_mo(i)} for i in (60, 360, 1440, 0)],
                "mo_jour": round(((24 * 60 / eff) if eff else 0) * OCTETS_PAR_CONTROLE / 1e6
                                 + (OCTETS_TEST_NUIT / 1e6 if self.test_nuit_permis() else 0))}

    def status_controle(self):
        r = self.controle_reglages()
        h = self.controles()
        eff = self.intervalle_effectif()
        par_jour = (24 * 60 / eff) if eff else 0
        return {"intervalle_min": r["intervalle_min"], "seuil_mbps": r["seuil_mbps"],
                "actif": eff > 0, "en_cours": self.controle_en_cours,
                "dernier": h[-1] if h else None, "historique": h,
                "internet_coupe": self._net_coupe_depuis is not None,
                "conso_jour_mo": round(par_jour * OCTETS_PAR_CONTROLE / 1e6),
                "effectif_min": eff, "eco": self._eco(), "test_nuit": self.test_nuit_permis(),
                "calme": r["calme"], "repousse": self.repousse, "derniere_repousse": self.derniere_repousse}

    # --- état ----------------------------------------------------------------------------------
    def debits(self):
        return [x for x in (self.state.get("debits") or []) if isinstance(x, dict)]

    def status_debit(self):
        h = self.debits()
        return {"en_cours": self.debit_en_cours, "dernier": h[-1] if h else None, "historique": h,
                "erreur": self.debit_erreur, "heure_nuit": "%02d:%02d" % HEURE_DEBIT}

    # --- boucle -------------------------------------------------------------------------------
    def _boucle(self):
        time.sleep(15)
        tours = 0
        while not self.stop.is_set():
            try:
                self.wifi = self.mesure_wifi()
            except Exception:
                pass
            if tours % (PIHOLE_PERIODE // 60) == 0:
                try:
                    self.pihole = self.mesure_pihole()
                except Exception:
                    self.pihole = None
            try:
                self._nuit()
            except Exception:
                pass
            try:
                self._controle_horaire()
            except Exception:
                pass
            tours += 1
            self.stop.wait(60)

    # --- contrôle réseau horaire -----------------------------------------------------------------
    def _controle_horaire(self):
        inter = self.intervalle_effectif()             # 1.0.59 : mode économie compris
        if inter <= 0:
            self._prochain_controle = None
            return False
        mono = self.sys.monotonic()
        if self._prochain_controle is None:
            # première échéance : après l'écart choisi depuis le dernier contrôle connu (ou ~1 min après le démarrage)
            h = self.controles()
            # 1.0.59 : en économie de données, sans contrôle connu, on attend l'intervalle entier (pas ~1 min)
            depuis = (self.sys.now() - h[-1]["t"]) if h else (0 if self._eco() else 1e9)
            self._prochain_controle = mono + max(45, inter * 60 - depuis)
            return False
        if mono < self._prochain_controle or self.debit_en_cours or self.controle_en_cours:
            return False
        if self._au_calme_ou_trop_tard("controle", inter):
            return False
        self._prochain_controle = mono + inter * 60
        self.lancer_controle()
        return True

    # --- 1.0.66 : prochaines échéances (agenda de la tour) : lecture seule, rien n'est planifié ni écrit ---------
    def prochain_controle(self):
        """Date (epoch) de la prochaine mesure de débit, ou None (coupée, ou pas encore planifiée après un démarrage)."""
        if self.intervalle_effectif() <= 0 or self._prochain_controle is None:
            return None
        return int(self.sys.now() + max(0, self._prochain_controle - self.sys.monotonic()))

    def prochain_test_nuit(self):
        """Date (epoch) du prochain test complet de la nuit, ou None s'il n'est pas permis."""
        if not self.test_nuit_permis():
            return None
        t = time.localtime(self.sys.now())
        passe = (t.tm_hour, t.tm_min) >= HEURE_DEBIT
        return int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday + (1 if passe else 0)) + tuple(HEURE_DEBIT) + (0, 0, 0, -1)))

    # --- 1.0.62 : la mesure attend que la tour soit au calme ------------------------------------------------
    def raison_occupee(self):
        """None si la tour est au calme, sinon la raison en français (« une sauvegarde est en cours »…). Rien que des
        valeurs déjà en mémoire (dernier relevé du nœud, état des tâches) : aucune commande, aucune lecture de disque."""
        hub, node = self.hub, self.hub.node
        sv = getattr(hub, "sauvegarde", None)
        if sv is not None and (sv.en_cours or sv.verif_en_cours):
            return "une sauvegarde est en cours"
        mj = getattr(hub, "majydz", None)
        try:
            if mj is not None and (mj.telechargement or mj.chaine_active()):
                return "une mise à jour de YDZ OS est en cours"
        except Exception:
            pass
        for t in node.tasks.list():
            if t.get("etat") == "en_cours" and t.get("type") in ("app", "maj_apps", "maj_ydz", "maj"):
                return ("un téléchargement ou une mise à jour d'app est en cours" if t.get("type") in ("app", "maj_apps")
                        else "une mise à jour est en cours")
        if getattr(getattr(node.apps, "maj", None), "en_cours", False):
            return "la recherche de mises à jour des apps est en cours"
        raw = getattr(node, "_raw", None) or {}
        cpu = raw.get("cpu") if isinstance(raw.get("cpu"), (int, float)) else 0
        charge = (raw.get("charge") or [0])[0] if isinstance(raw.get("charge"), list) else 0
        coeurs = raw.get("coeurs") if isinstance(raw.get("coeurs"), int) and raw.get("coeurs") > 0 else 4
        if cpu >= CALME_CPU_PCT or charge / coeurs >= CALME_CHARGE_COEUR:
            return "le processeur est occupé (%d %%)" % round(max(cpu, min(100, 100 * charge / coeurs)))
        rs = raw.get("reseau") if isinstance(raw.get("reseau"), dict) else {}
        bps = (rs.get("rx_bps") or 0) + (rs.get("tx_bps") or 0)
        if bps >= CALME_RESEAU_BPS:
            return "le réseau est déjà chargé (%s Mbit/s)" % _fr(round(bps / 1e6, 1))
        return None

    def _au_calme_ou_trop_tard(self, quoi, inter=None):
        """Vrai si la mesure `quoi` (« controle » ou « nuit ») doit attendre : la tour est occupée et l'heure prévue
        date de moins de 24 h. Note la raison (affichée dans l'interface) ; quand la mesure part enfin, la garde dans
        `derniere_repousse` (avec « forcee » si elle part au bout des 24 h malgré tout)."""
        now = self.sys.now()
        if not self.controle_reglages()["calme"]:
            self.repousse = None
            return False
        rep = self.repousse if self.repousse and self.repousse.get("quoi") == quoi else None
        if rep:
            depuis = rep["depuis"]
        elif quoi == "controle" and inter:
            h = self.controles()                       # heure prévue : d'après le dernier contrôle gardé
            depuis = min(now, h[-1]["t"] + inter * 60) if h and isinstance(h[-1].get("t"), (int, float)) else now
        else:
            depuis = now
        raison = self.raison_occupee()
        if raison and now - depuis < CALME_MAX_S:
            self.repousse = {"quoi": quoi, "raison": raison, "depuis": int(depuis), "t": int(now),
                             "limite": int(depuis + CALME_MAX_S)}
            if quoi == "controle":
                self._prochain_controle = self.sys.monotonic() + CALME_REESSAI_S
            return True
        if rep:
            self.derniere_repousse = dict(rep, faite=int(now), forcee=bool(raison), raison_finale=raison)
        self.repousse = None
        if quoi == "controle":
            self._en_charge = bool(raison)   # A62-09 : partie au bout de 24 h, tour occupée : « faite en charge »
        return False

    def lancer_controle(self, attendre=False):
        with self._controle_lock:
            if self.controle_en_cours:
                return self.status_controle()
            self.controle_en_cours = True
        if self.reel and not attendre:
            threading.Thread(target=self._controle, name="ydz-controle", daemon=True).start()
        else:
            self._controle()
        return self.status_controle()

    def _controle(self):
        try:
            res = mesurer_controle(self.sys)
        except Exception:
            res = {"t": int(self.sys.now()), "down_mbps": None, "up_mbps": None, "ping_ms": None,
                   "gigue_ms": None, "perte_pct": 100.0, "passerelle": None, "dns": False, "internet": False}
        if self._en_charge:
            res = dict(res, en_charge=True)  # A62-09 : faite tour occupée : ne compte pas pour « Débit faible »
            self._en_charge = False
        try:
            self.state.set("controles", elaguer_controles(self.controles() + [res], int(self.sys.now())))
            self._alerter_controle(res)
        finally:
            self.controle_en_cours = False
        return res

    def _alerter_controle(self, res):
        r = self.controle_reglages()
        now = self.sys.now()
        if not res.get("internet"):
            if self._net_coupe_depuis is None:
                self._net_coupe_depuis = now
                self.hub.alerte("reseau", "crit", "Internet est coupé.")
            self._sous_seuil = 0
            return
        if self._net_coupe_depuis is not None:            # rétabli : on dit depuis combien de temps
            duree = int(now - self._net_coupe_depuis)
            self._net_coupe_depuis = None
            self.hub.alerte("reseau", "ok", "Internet est rétabli (coupure de %s)." % _duree_fr(duree))
        d = res.get("down_mbps")
        if res.get("en_charge"):
            return                                        # A62-09 : mesure faussée par la charge : pas comptée
        if d is not None and d < r["seuil_mbps"]:
            self._sous_seuil += 1
            if self._sous_seuil == 3:                     # 3 contrôles d'affilée sous le seuil : une alerte
                self.hub.alerte("reseau", "warn", "Débit faible : %s Mbit/s depuis 3 contrôles (seuil %d)."
                                % (_fr(d), r["seuil_mbps"]))
        else:
            self._sous_seuil = 0

    # --- Wi-Fi -------------------------------------------------------------------------------
    def mesure_wifi(self, dev="wlan0"):
        if not self.sys.exists("/sys/class/net/%s" % dev):
            return {"filaire": True}
        if self.sys.which("iw"):
            r = self.sys.run(["iw", "dev", dev, "link"], timeout=5)
            if r.ok:
                w = lire_iw(r.out)
                return w if w else {"connecte": False}
        w = lire_proc_wireless(self.sys.read("/proc/net/wireless", ""), dev)
        return w if w else {"connecte": False}

    # --- débit -------------------------------------------------------------------------------
    def _nuit(self):
        t = time.localtime(self.sys.now())
        jour = time.strftime("%Y-%m-%d", t)
        if self._nuit_faite is None:          # au démarrage : la mesure de cette nuit est-elle déjà faite ?
            h = self.debits()
            self._nuit_faite = time.strftime("%Y-%m-%d", time.localtime(h[-1]["t"])) if h else ""
            if h:
                d = time.localtime(h[-1]["t"])
                if (d.tm_hour, d.tm_min) < HEURE_DEBIT:
                    self._nuit_faite = ""
        minutes = t.tm_hour * 60 + t.tm_min
        debut = HEURE_DEBIT[0] * 60 + HEURE_DEBIT[1]
        rep = self.repousse if (self.repousse or {}).get("quoi") == "nuit" else None
        if rep and minutes >= debut + 59 and self._nuit_faite != jour:
            # A62-09 : la fenêtre se finit (ou est passée entre deux tours de boucle) alors que le test attendait : il est
            # noté « sauté » pour cette nuit-là ; la nuit suivante, il part quoi qu'il arrive
            nuit = time.strftime("%Y-%m-%d", time.localtime(rep["depuis"]))
            self._nuit_faite, self._nuit_sautee = nuit, nuit
            self.derniere_repousse = dict(rep, faite=None, sautee=True)
            self.repousse = None
            if minutes >= debut + 60 or nuit != jour:
                return False
        if debut <= minutes < debut + 60 and self._nuit_faite != jour:
            if not self.test_nuit_permis():           # 1.0.59 : économie de données, ou contrôle peu fréquent
                self._nuit_faite = jour
                return False
            # 1.0.62 : au calme seulement ; sinon nouvel essai chaque minute jusqu'à 04:30. Sautée une nuit (tour occupée
            # toute l'heure), elle part quoi qu'il arrive la nuit suivante : jamais plus de 24 h de retard.
            force = self._nuit_sautee is not None and self._nuit_sautee != jour
            if not force and self._au_calme_ou_trop_tard("nuit"):
                return False
            if force:
                avant = self.derniere_repousse if (self.derniere_repousse or {}).get("quoi") == "nuit" else {}
                self.derniere_repousse = dict(avant, quoi="nuit", faite=int(self.sys.now()), forcee=True, sautee=False)
                self.repousse = None
            self._nuit_faite, self._nuit_sautee = jour, None
            try:
                self.lancer_debit(auto=True)
            except ApiError:
                pass
            return True
        return False

    def lancer_debit(self, auto=False):
        with self._debit_lock:
            if self.debit_en_cours:
                raise ApiError(409, "Un test de débit est déjà en cours. Il dure moins d'une minute.", "debit_en_cours")
            self.debit_en_cours = True
            self.debit_erreur = None
        self.fil_debit = threading.Thread(target=self._debit, args=(auto,), name="ydz-debit", daemon=True)
        self.fil_debit.start()
        return self.status_debit()

    def _debit(self, auto):
        try:
            res = mesurer_debit(self.sys)
        except Exception:
            res = None
        if res is None:
            self.debit_erreur = "Mesure impossible : Internet ne répond pas."
            # 1.0.11 : l'échec part aussi vers Discord/ntfy (la nuit, sans bulle dans l'interface)
            self.hub.alerte("debit", "warn", "Test de débit impossible : Internet ne répond pas.", ui=not auto)
        else:
            self.state.set("debits", ajouter_debit(self.debits(), res))
            if auto and getattr(self.hub, "activite", None):     # 1.0.12 : journal d'activité
                self.hub.activite.auto("Test de débit de la nuit : ↓ %s Mbit/s" % _fr(res["down_mbps"]),
                                       categorie="debit")
            if not auto:
                txt = "Test de débit : ↓ %s Mbit/s" % _fr(res["down_mbps"])
                if res["up_mbps"] is not None:
                    txt += " · ↑ %s Mbit/s" % _fr(res["up_mbps"])
                if res["ping_ms"] is not None:
                    txt += " · %s ms" % _fr(round(res["ping_ms"]))
                self.hub.node.events.publish("notification", {"niveau": "ok", "texte": txt})
        self.debit_en_cours = False

    # --- Pi-hole -------------------------------------------------------------------------------
    def _ou_pihole(self):
        """(hôte, mot de passe) de l'installation Pi-hole connue de YDZ, ou None."""
        node = self.hub.node
        inst = (node.state.get("apps") or {}).get("pihole")
        if inst is not None:
            return "127.0.0.1", (inst.get("reglages") or {}).get("MOT_DE_PASSE", "")
        for n in self.hub.nodes(node.status())[1:]:
            if n.get("en_ligne") and any(a.get("id") == "pihole" for a in n.get("apps", [])):
                try:
                    full = self.hub.agent(n["nom"], "GET", "/api/agent/apps", timeout=5)["apps"]
                except (ApiError, KeyError, TypeError):
                    return None
                regl = next((a.get("reglages") or {} for a in full if a.get("id") == "pihole"), {})
                ip = n.get("ip") or n.get("adresse")
                return (ip, regl.get("MOT_DE_PASSE", "")) if ip else None
        return None

    def _session(self, base, mdp, neuve=False):
        mono = self.sys.monotonic()
        if not neuve and self._sid_hote == base and mono < self._sid_fin:
            return self._sid
        self._sid, self._sid_fin, self._sid_hote = None, 0, None
        code, d = self.sys.http("POST", base + "/api/auth", {"password": mdp or ""}, timeout=5)
        s = (d or {}).get("session") or {}
        if code != 200 or not s.get("valid"):
            return False
        self._sid, self._sid_hote = s.get("sid"), base
        self._sid_fin = mono + max(60, int(s.get("validity") or 300) - 60)
        return self._sid

    def mesure_pihole(self):
        ou = self._ou_pihole()
        if not ou:
            self._sid = None
            return None
        hote, mdp = ou
        base = "http://%s:%d" % (hote, PIHOLE_PORT)
        for essai in range(2):
            sid = self._session(base, mdp, neuve=essai > 0)
            if sid is False:
                return None
            code, d = self.sys.http("GET", base + "/api/stats/summary", None,
                                    {"X-FTL-SID": sid} if sid else None, timeout=5)
            if code == 401:
                continue                      # session expirée côté Pi-hole : on en ouvre une neuve
            if code != 200:
                return None
            r = resume_pihole(d)
            if r is not None:
                r["maj"] = int(self.sys.now())
            return r
        return None


def _fr(v):
    return str(v).replace(".", ",")


def _duree_fr(s):
    s = int(s or 0)
    if s < 60:
        return "%d s" % s
    if s < 3600:
        return "%d min" % (s // 60)
    h, m = s // 3600, (s % 3600) // 60
    return "%d h %02d" % (h, m) if m else "%d h" % h

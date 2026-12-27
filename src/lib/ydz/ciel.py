"""Soleil, lune et alertes météo douces (1.0.69).

Soleil et lune : calculés ici, sans réseau (maison.lever_coucher pour le soleil ; formule courte de Meeus pour la lune, à
moins d'une heure près sur l'instant d'une phase).

« Luminosité de l'écran selon le soleil » (éteinte au départ ; seulement si l'écran a un rétroéclairage) : baisse doucement au
coucher (30 min), remonte au lever. C'est une COUCHE en mémoire au-dessus de la luminosité choisie par Justin, réglages ou télécommande
(services.Screen.soleil), qui n'est jamais réécrite. L'écran montre la plus basse des deux, et la couche s'efface devant :
  - un réglage fait à la main (curseur des réglages ou télécommande) : il garde la main jusqu'au lever du soleil suivant ;
  - une sonnerie, le lever de soleil d'un réveil, la veilleuse ;
  - la nuit de l'écran et le mode Nuit : pendant ce temps, elle ne remonte jamais la luminosité.
Un écran éteint ou en veille ne reçoit aucune commande : la valeur est appliquée quand il se rallume.

Alertes météo (éteintes au départ) : elles lisent la météo DÉJÀ relevée par maison.py, jamais une requête de plus.
  gel        le minimum prévu entre 20 h et 9 h descend au seuil ; dite entre 16 h et 23 h ;
  pluie      « dans l'heure » (probabilité de l'heure en cours ou de la suivante, entre 7 h et 22 h) ou « demain » (18 h - 22 h) ;
  canicule   le maximum du jour atteint le seuil (dite entre 8 h et 12 h), ou celui de demain (18 h - 22 h).
Heures et jours sont ceux de la VILLE (A69-05 : décalage rendu par le service dans la même réponse) ; décalage inconnu : ni « dans
l'heure », ni « la nuit prochaine ». Rien non plus entre 23 h et 7 h à l'heure de la tour. « Dans l'heure » se périme : retenue plus
d'une heure par un mode, elle est abandonnée (A69-06).
Une par jour et par type au plus (gardé sur le disque), type de notification « meteo » (budget à part), niveau « info » : les modes
Cinéma et Travail les retiennent comme les autres. Rien ne part en mode Nuit, ni sur un relevé de plus de 4 heures.
"""
import datetime as _dt
import math
import threading
import time

from .core import ApiError
from .ecran_vivant import Debit, champs
from .horloge import entier
from .maison import hhmm, lever_coucher

CLE = "ciel"
SOIRS = (10, 20, 30, 40, 50, 60)           # luminosité du soir, en %
RAMPE_S = 30 * 60
SEUILS = {"gel": (3, 2, 1, 0, -2, -5), "pluie": (50, 60, 70, 80, 90), "canicule": (30, 32, 34, 35, 36, 38, 40)}
QUANDS = ("heure", "demain")
DEFAUT = {"gel": {"actif": False, "seuil": 0}, "pluie": {"actif": False, "seuil": 70, "quand": "heure"},
          "canicule": {"actif": False, "seuil": 35}}
FRAICHE_S = 4 * 3600                       # un relevé plus vieux ne déclenche rien (3 h entre deux en économie de données)
ACTIONS = {"alertes": {"gel", "pluie", "canicule"}, "luminosite": {"actif", "soir"}}
PHASES = (("Nouvelle lune", "nouvelle"), ("Premier croissant", "croissant"), ("Premier quartier", "quartier"),
          ("Lune gibbeuse croissante", "gibbeuse"), ("Pleine lune", "pleine"), ("Lune gibbeuse décroissante", "gibbeuse"),
          ("Dernier quartier", "quartier"), ("Dernier croissant", "croissant"))
MOIS_LUNAIRE_S = 29.530588853 * 86400


def angle_lune(t):
    """Avance de la lune sur le soleil, en degrés (0 : nouvelle, 90 : premier quartier, 180 : pleine) à l'instant `t`."""
    jd = t / 86400.0 + 2440587.5
    c = (jd - 2451545.0) / 36525.0
    d = 297.8501921 + 445267.1114034 * c - 0.0018819 * c * c
    m = math.radians(357.5291092 + 35999.0502909 * c)
    mp = math.radians(134.9633964 + 477198.8675055 * c + 0.0087414 * c * c)
    dr = math.radians(d)
    return (d + 6.289 * math.sin(mp) - 2.100 * math.sin(m) + 1.274 * math.sin(2 * dr - mp) + 0.658 * math.sin(2 * dr)
            + 0.214 * math.sin(2 * mp) + 0.110 * math.sin(dr)) % 360


def prochaine_phase(t, angle):
    """L'instant où la lune atteindra `angle` (par approches successives : la vitesse moyenne suffit)."""
    x = t + ((angle - angle_lune(t)) % 360) / 360 * MOIS_LUNAIRE_S
    for _ in range(6):
        ecart = (angle_lune(x) - angle + 180) % 360 - 180
        x -= ecart / 360 * MOIS_LUNAIRE_S
    return int(x) if x > t else int(prochaine_phase(t + 2 * 86400, angle))


def lune(t):
    a = angle_lune(t)
    # nouvelle, pleine et quartiers : le nom vaut une demi-journée de chaque côté (6 degrés)
    for i, exact in enumerate((0, 90, 180, 270)):
        if abs((a - exact + 180) % 360 - 180) <= 6.1:
            k = 2 * i
            break
    else:
        k = 2 * int(a // 90) + 1
    return {"nom": PHASES[k][0], "forme": PHASES[k][1], "angle": int(round(a)) % 360,
            "eclairee": int(round((1 - math.cos(math.radians(a))) * 50)),
            "pleine": prochaine_phase(t, 180), "nouvelle": prochaine_phase(t, 0)}


def soleil(t, lat, lon):
    """Lever, coucher, durée du jour et écart avec la veille ; None aux pôles quand le soleil ne se lève (ou ne se couche) pas."""
    auj = lever_coucher(t, lat, lon)
    if auj is None:
        return None
    hier = lever_coucher(t - 86400, lat, lon)
    return {"lever": auj[0], "coucher": auj[1], "lever_h": hhmm(auj[0]), "coucher_h": hhmm(auj[1]), "duree_s": auj[1] - auj[0],
            "ecart_s": (auj[1] - auj[0]) - (hier[1] - hier[0]) if hier else None}


class Ciel:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.debit = Debit(self.sys.monotonic)
        self._cache = None                 # ((demi-heure, lat, lon), {"soleil", "lune"})
        self._minute = None
        self._en_retard = False            # luminosité changée pendant que l'écran était éteint : à appliquer quand il se rallume
        self._manuel = None                # dernier réglage de luminosité fait à la main (télécommande : en mémoire seulement)
        hub.screen.sur_manuel = self._regle_a_la_main

    # ------------------------------------------------------------------------------------- réglages persistants
    def reglages(self):
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        out = {}
        for k, defaut in DEFAUT.items():
            v = d.get(k) if isinstance(d.get(k), dict) else {}
            out[k] = dict(defaut, actif=v.get("actif") is True)
            if type(v.get("seuil")) is int and v["seuil"] in SEUILS[k]:
                out[k]["seuil"] = v["seuil"]
        if isinstance(d.get("pluie"), dict) and d["pluie"].get("quand") in QUANDS:
            out["pluie"]["quand"] = d["pluie"]["quand"]
        l = d.get("luminosite") if isinstance(d.get("luminosite"), dict) else {}
        out["luminosite"] = {"actif": l.get("actif") is True, "soir": l["soir"] if type(l.get("soir")) is int and l["soir"] in SOIRS
                             else 30, "manuel": l["manuel"] if entier(l.get("manuel"), 0, 2 ** 40) else None}
        f = d.get("faits") if isinstance(d.get("faits"), dict) else {}
        out["faits"] = {k: v for k, v in f.items() if k in SEUILS and isinstance(v, str) and len(v) == 10}
        return out

    def agir(self, b, client=None):
        """POST /api/ciel."""
        a = champs(b, ACTIONS)
        if not set(b) - {"action"}:
            raise ApiError(400, "Rien à régler.", "champ")
        with self.lock:
            self.debit.compter(client)
            r = self.reglages()
            if a == "luminosite":
                self._regler(r["luminosite"], b, {"actif": None, "soir": SOIRS})
                if b.get("actif") is True:
                    self._manuel = r["luminosite"]["manuel"] = None
            else:
                for k in SEUILS:
                    if k in b:
                        if not isinstance(b[k], dict) or not b[k] or set(b[k]) - set(DEFAUT[k]):
                            raise ApiError(400, "Réglage « %s » invalide." % k, k)
                        self._regler(r[k], b[k], {"actif": None, "seuil": SEUILS[k], "quand": QUANDS})
            self.state.set(CLE, r)
            self._minute = None
            self._luminosite(self.sys.now())
        return self.status()

    @staticmethod
    def _regler(r, b, permis):
        for k, liste in permis.items():
            if k not in b:
                continue
            v = b[k]
            if liste is None:
                if not isinstance(v, bool):
                    raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
            elif isinstance(v, bool) or not isinstance(v, (int, str)) or v not in liste:
                raise ApiError(400, "« %s » : %s." % (k, ", ".join(map(str, liste))), k)
            r[k] = v

    # ------------------------------------------------------------------------------------- état publié
    def _lieu(self):
        r = self.hub.maison.reglages()
        return r["meteo_lat"], r["meteo_lon"]

    def astres(self):
        """Soleil du jour et lune, recalculés au plus une fois par demi-heure. B69-01 : la lune est celle de midi, comme
        dans un calendrier : une valeur par jour, qui change à minuit avec le soleil, pas une nouvelle à chaque degré."""
        now = self.sys.now()
        lt = time.localtime(now)
        cle = (lt.tm_yday, int(now // 1800)) + self._lieu()
        if self._cache is None or self._cache[0] != cle:
            self._cache = (cle, {"soleil": soleil(now, *cle[2:]), "lune": lune(time.mktime(lt[:3] + (12, 0, 0, 0, 0, -1)))})
        return self._cache[1]

    def status(self):
        r = self.reglages()
        sc = self.hub.screen
        l = r["luminosite"]
        return dict(self.astres(), alertes={k: r[k] for k in SEUILS},
                    luminosite={"actif": l["actif"], "soir": l["soir"], "possible": bool(sc.path and sc.max),
                                "baissee": sc.soleil is not None, "a_la_main": l["actif"] and self._tenu(self.sys.now(), l)},
                    meteo=self._meteo())

    def _meteo(self):
        """Les sept jours (l'état, lui, n'en porte que trois) ; `fuseau` faux : le décalage de la ville n'est pas connu."""
        m = self.hub.maison
        if not isinstance(m.meteo, dict):
            return None
        return {"jours": m.meteo.get("jours") or [], "maj": m.meteo.get("maj"), "fuseau": m.decalage is not None}

    # ------------------------------------------------------------------------------------- luminosité
    def _regle_a_la_main(self, durable):
        """Screen : Justin vient de régler la luminosité lui-même. `durable` : le curseur des réglages (gardé sur le disque avec
        lui) ; la télécommande, elle, n'écrit jamais rien."""
        with self.lock:
            r = self.reglages()
            if not r["luminosite"]["actif"]:
                return
            self._manuel = int(self.sys.now())
            self.hub.screen.soleil = None
            if durable:
                r["luminosite"]["manuel"] = self._manuel
                self.state.set(CLE, r)

    def _tenu(self, now, l):
        """Un réglage à la main garde la main jusqu'au lever du soleil suivant."""
        m = min(int(now), max(self._manuel or 0, l["manuel"] or 0))
        if not m:
            return False
        lieu = self._lieu()
        auj = lever_coucher(now, *lieu)
        if auj is None:
            return True
        dernier = auj[0] if now >= auj[0] else (lever_coucher(now - 86400, *lieu) or auj)[0]
        return m >= dernier

    def _luminosite(self, now):
        """(sous self.lock) Pose, change ou enlève la couche du soleil."""
        sc, r = self.hub.screen, self.reglages()
        l = r["luminosite"]
        if not (sc.path and sc.max):
            sc.soleil = None
            return
        if l["actif"] and max(self._manuel or 0, l["manuel"] or 0) > now + 60:
            # A69-08c : réglée à la main pendant que l'horloge avançait : cela compte pour maintenant (une écriture, une fois)
            if self._manuel is not None:
                self._manuel = min(self._manuel, int(now))
            if l["manuel"] is not None:
                l["manuel"] = min(l["manuel"], int(now))
                self.state.set(CLE, r)
        h = self.hub.horloge
        libre = not l["actif"] or h.sonnerie is not None or h.aube is not None or self.hub.ecran_vivant.veilleuse is not None \
            or self._tenu(now, l)
        s = None if libre else soleil(now, *self._lieu())
        cible, avant = None, sc.luminosite()
        if s is not None:
            jour = sc.voulue()
            baisse = min(1.0, max(0.0, (now - s["coucher"]) / RAMPE_S)) if now >= s["lever"] else 1.0
            if s["lever"] <= now < s["lever"] + RAMPE_S:
                baisse = max(baisse, 1 - (now - s["lever"]) / RAMPE_S)
            if baisse > 0 and l["soir"] < jour:
                cible = int(round(jour + (l["soir"] - jour) * baisse))
            if self.hub.maison.nuit()["en_cours"] and sc.soleil is not None and (cible is None or cible > sc.soleil):
                cible = sc.soleil                            # la nuit de l'écran ne remonte jamais la luminosité
        sc.soleil = cible
        self._en_retard = self._en_retard or sc.luminosite() != avant
        if self._en_retard and sc.asleep:
            self._en_retard = False                          # au réveil, l'écran prend de lui-même la bonne valeur
        elif self._en_retard and self.hub.maison.sortie() != "eteint":
            self._en_retard = False
            sc._apply()

    # ------------------------------------------------------------------------------------- alertes
    def _heure_ville(self, t):
        """L'heure de la ville de la météo (celle de la tour tant que le décalage n'est pas connu)."""
        z = self.hub.maison.decalage
        return time.localtime(t) if z is None else time.gmtime(t + z)

    def _candidates(self, r, now):
        """[(type, texte)] des alertes à donner maintenant."""
        m = self.hub.maison
        if not isinstance(m.meteo, dict) or not 0 <= now - (m.meteo.get("maj") or 0) <= FRAICHE_S:
            return []
        lt, connu = self._heure_ville(now), m.decalage is not None
        h, auj = lt.tm_hour, _dt.date(*lt[:3])
        demain = (auj + _dt.timedelta(days=1)).isoformat()
        jours = {j["date"]: j for j in m.meteo.get("jours") or []}
        out = []
        if r["gel"]["actif"] and connu and 16 <= h < 23:
            t = [x[1] for x in m.previsions if auj.isoformat() + "T20" <= x[0] <= demain + "T09" and x[1] is not None]
            if t and min(t) <= r["gel"]["seuil"]:
                out.append(("gel", "Gel possible la nuit prochaine : %s °C au plus froid." % _signe(min(t))))
        if r["pluie"]["actif"]:
            if r["pluie"]["quand"] == "heure" and connu and 7 <= h < 22:
                ici = time.strftime("%Y-%m-%dT%H", lt)
                suite = time.strftime("%Y-%m-%dT%H", self._heure_ville(now + 3600))
                p = [x[2] for x in m.previsions if x[0] in (ici, suite) and x[2] is not None]
                if p and max(p) >= r["pluie"]["seuil"]:
                    out.append(("pluie", "Pluie probable dans l'heure (%d %%)." % max(p)))
            elif r["pluie"]["quand"] == "demain" and 18 <= h < 22:
                p = (jours.get(demain) or {}).get("pluie")
                if p is not None and p >= r["pluie"]["seuil"]:
                    out.append(("pluie", "Pluie probable demain (%d %%)." % p))
        if r["canicule"]["actif"]:
            quand, j = ("aujourd'hui", auj.isoformat()) if 8 <= h < 12 else ("demain", demain) if 18 <= h < 22 else (None, None)
            t = (jours.get(j) or {}).get("max") if j else None
            if t is not None and t >= r["canicule"]["seuil"]:
                out.append(("canicule", "Forte chaleur %s : jusqu'à %d °C." % (quand, t)))
        return out

    def _alerter(self, now):
        r = self.reglages()
        if not any(r[k]["actif"] for k in SEUILS) or self.hub.modes.actif() == "nuit" \
                or not 7 <= time.localtime(now).tm_hour < 23:
            return
        auj = time.strftime("%Y-%m-%d", self._heure_ville(now))
        for k, texte in self._candidates(r, now):
            with self.lock:
                r = self.reglages()
                if r["faits"].get(k, "") == auj:
                    continue
                r["faits"][k] = auj
                self.state.set(CLE, r)                       # noté AVANT l'envoi : jamais deux fois
            self.hub.alerte("meteo", "info", texte, cle_limite=("meteo", k, auj),
                            **({"expire": int(now) + 3600} if k == "pluie" and r["pluie"]["quand"] == "heure" else {}))

    def tick(self):
        """Boucle du hub (toutes les 2 s) ; les alertes : une fois par minute. Ne lève jamais."""
        try:
            now = self.sys.now()
            with self.lock:
                self._luminosite(now)
            if int(now // 60) != self._minute:
                self._minute = int(now // 60)
                self._alerter(now)
        except Exception:                                    # noqa: BLE001
            pass


def _signe(v):
    return ("−%d" % -v) if v < 0 else "%d" % v

"""Écran du Pi (1.0.9) : réglages d'affichage, nuit, météo, état du PC, des services et conso électrique.

Tout ce qui touche au réseau (météo, contrôle des services, ping du PC) tourne dans un fil à part,
seulement sur le vrai système : la simulation et les tests n'envoient rien dehors.
La nuit, le hub écrit l'état voulu (« jour », « horloge » ou « eteint ») dans FICHIER_NUIT ; le kiosque
le lit et éteint la sortie HDMI quand il faut (l'interface, elle, dessine l'horloge de nuit).
"""
import calendar
import math
import re
import threading
import time

from .core import ApiError

FICHIER_NUIT = "/run/ydz/ecran-nuit"
RE_HEURE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

DEFAUTS = {
    "nuit_actif": True, "nuit_debut": "00:00", "nuit_fin": "07:00", "nuit_mode": "eteint",
    "rotation_s": 30, "meteo_ville": "Toulouse", "meteo_lat": 43.6047, "meteo_lon": 1.4442,
    "prix_kwh": 0.194,
    # 1.0.24 : page épinglée sur l'écran. "" = défilement (selon rotation_s) ; sinon une seule page fixe.
    "page_fixe": "",
    # 1.0.13 : la nuit peut suivre le soleil (coucher + décalage -> lever + décalage), en minutes
    "nuit_decalage_coucher": 60, "nuit_decalage_lever": 0,
    # 1.0.57 : rapport du matin (une page de plus dans la rotation de l'écran, seulement dans cette plage horaire)
    "matin_actif": True, "matin_debut": "06:30", "matin_fin": "10:00",
    # 1.0.57 (A57-03) : sur l'écran de la tour (vu par quiconque passe devant), le rapport ne montre le détail (texte de
    # la mission, des alertes de la nuit, de l'erreur de sauvegarde) que si Justin le demande
    "matin_detail": False,
    # 1.0.60 : cadre photo (une page de plus dans la rotation, éteinte par défaut ; voir photos.py)
    "cadre_actif": False, "cadre_duree_s": 30, "cadre_ordre": "aleatoire", "cadre_plage": False,
    "cadre_debut": "08:00", "cadre_fin": "22:00", "cadre_seul": False, "cadre_horloge": "bas-droite",
    # 1.0.65 : ce que le cadre joue ("tout", "ce-mois" : ce mois-ci les années passées, "mois:AAAA-MM", "annee:AAAA",
    # "album:<id>"), photo du jour (dans la fenêtre du rapport du matin), fond animé de l'accueil : éteints par défaut
    "cadre_source": "tout", "photo_jour": False, "fond_anime": False,
    # 1.0.65 (A65-03) : ce que l'écran de la tour, sans code, peut voir des photos : "cadre" (ce que le cadre joue), "tout",
    # "eteinte" (pas de galerie ; le cadre joue quand même). Appliqué par le démon (photos.Photos), pas seulement par la page.
    "galerie_ecran": "cadre",
}
RE_SOURCE_CADRE = re.compile(r"tout|ce-mois|mois:[0-9]{4}-(?:0[1-9]|1[0-2])|annee:[0-9]{4}|album:[0-9a-f]{8}")
CADRE_DUREE = (10, 300)            # 1.0.60 : secondes par photo
GALERIES_ECRAN = ("cadre", "tout", "eteinte")
CADRE_ORDRES = ("aleatoire", "date")
CADRE_HORLOGES = ("bas-droite", "bas-gauche", "haut-droite", "haut-gauche", "aucune")
METEO_S = 15 * 60                  # météo : toutes les 15 min
METEO_ECO_S = 3 * 3600             # 1.0.59 : mode économie de données (forfait 4G) : toutes les 3 h
METEO_REESSAI_S = 3 * 60           # pas encore de météo : nouvel essai après 3 min (30 min en économie)
HEURES_REGLAGES = ("nuit_debut", "nuit_fin", "matin_debut", "matin_fin", "cadre_debut", "cadre_fin")
BOOLEENS_REGLAGES = ("nuit_actif", "matin_actif", "matin_detail", "cadre_actif", "cadre_plage", "cadre_seul",
                     "photo_jour", "fond_anime")
DECALAGE_MIN, DECALAGE_MAX = -120, 240

# codes météo WMO (Open-Meteo) -> (texte, icône)
METEO = {
    0: ("Ciel dégagé", "sun"), 1: ("Plutôt dégagé", "sun"), 2: ("Partiellement nuageux", "cloud-sun"),
    3: ("Couvert", "cloud"), 45: ("Brouillard", "cloud-fog"), 48: ("Brouillard givrant", "cloud-fog"),
    51: ("Bruine légère", "cloud-drizzle"), 53: ("Bruine", "cloud-drizzle"), 55: ("Forte bruine", "cloud-drizzle"),
    56: ("Bruine verglaçante", "cloud-drizzle"), 57: ("Bruine verglaçante", "cloud-drizzle"),
    61: ("Pluie faible", "cloud-rain"), 63: ("Pluie", "cloud-rain"), 65: ("Forte pluie", "cloud-rain"),
    66: ("Pluie verglaçante", "cloud-rain"), 67: ("Pluie verglaçante", "cloud-rain"),
    71: ("Neige faible", "cloud-snow"), 73: ("Neige", "cloud-snow"), 75: ("Forte neige", "cloud-snow"),
    77: ("Grains de neige", "cloud-snow"), 80: ("Averses", "cloud-rain"), 81: ("Averses", "cloud-rain"),
    82: ("Fortes averses", "cloud-rain"), 85: ("Averses de neige", "cloud-snow"), 86: ("Averses de neige", "cloud-snow"),
    95: ("Orage", "cloud-lightning"), 96: ("Orage et grêle", "cloud-lightning"), 99: ("Orage et grêle", "cloud-lightning"),
}


def meteo_texte(code, jour=True):
    code = nombre_meteo(code, -1, 1000)
    txt, ico = METEO.get(int(code) if code is not None else -1, ("—", "cloud"))
    if not jour and ico in ("sun", "cloud-sun"):
        ico = "moon" if ico == "sun" else "cloud-moon"
    return txt, ico


# --- 1.0.49 (G3-01) : la réponse du service météo n'est pas de confiance -------------------------------------
RE_SALE_METEO = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff<>\"'`\\]")
RE_HEURE_METEO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
RE_DATE_METEO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def nombre_meteo(v, lo, hi):
    """Un nombre fini (pas un booléen) entre lo et hi, sinon None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if v != v or v in (float("inf"), float("-inf")) or not lo <= v <= hi:
        return None
    return v


def arrondi_meteo(v, lo, hi):
    v = nombre_meteo(v, lo, hi)
    return None if v is None else round(v)


def liste_meteo(d, cle, n):
    """La liste `cle` de `d` si c'en est une d'au moins `n` éléments, sinon None."""
    v = d.get(cle) if isinstance(d, dict) else None
    return v if isinstance(v, list) and len(v) >= n else None


def ville_propre(v):
    """Nom de ville rendu par le géocodeur : texte simple, 60 caractères au plus."""
    return " ".join(RE_SALE_METEO.sub("", v if isinstance(v, str) else "").split())[:60]


def minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def dans_plage(maintenant_min, debut, fin):
    """Vrai si l'heure (en minutes) est dans [debut, fin[, plage pouvant passer minuit."""
    d, f = minutes(debut), minutes(fin)
    if d == f:
        return False
    return d <= maintenant_min < f if d < f else (maintenant_min >= d or maintenant_min < f)


# --- lever et coucher du soleil (formules NOAA, calcul local, sans réseau) -----------------------------
def _jour_julien(a, m, j):
    if m <= 2:
        a, m = a - 1, m + 12
    s = a // 100
    return int(365.25 * (a + 4716)) + int(30.6001 * (m + 1)) + j + 2 - s + s // 4 - 1524.5


def _soleil_pos(jd):
    """Déclinaison (radians) et équation du temps (minutes) au jour julien `jd`."""
    t = (jd - 2451545.0) / 36525.0
    l0 = math.radians((280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360)
    m = math.radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    c = (math.sin(m) * (1.914602 - t * (0.004817 + 0.000014 * t)) + math.sin(2 * m) * (0.019993 - 0.000101 * t)
         + math.sin(3 * m) * 0.000289)
    om = math.radians(125.04 - 1934.136 * t)
    lam = math.radians(math.degrees(l0) + c - 0.00569 - 0.00478 * math.sin(om))
    eps0 = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60
    eps = math.radians(eps0 + 0.00256 * math.cos(om))
    decl = math.asin(math.sin(eps) * math.sin(lam))
    y = math.tan(eps / 2) ** 2
    eqt = 4 * math.degrees(y * math.sin(2 * l0) - 2 * e * math.sin(m) + 4 * e * y * math.sin(m) * math.cos(2 * l0)
                           - 0.5 * y * y * math.sin(4 * l0) - 1.25 * e * e * math.sin(2 * m))
    return decl, eqt


def lever_coucher_utc(a, m, j, lat, lon):
    """Lever et coucher du soleil du jour (a, m, j) en minutes après 00:00 UTC (longitude est > 0).
    None si le soleil ne se lève ou ne se couche pas (régions polaires)."""
    jd0 = _jour_julien(a, m, j)
    out = []
    for signe in (1, -1):                   # 1 : lever, -1 : coucher
        minutes = 720.0
        for _ in range(3):                  # deux affinages suffisent (écart < 10 s)
            decl, eqt = _soleil_pos(jd0 + minutes / 1440.0)
            phi = math.radians(lat)
            cos_h = math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl)) - math.tan(phi) * math.tan(decl)
            if not -1 <= cos_h <= 1:
                return None
            h = math.degrees(math.acos(cos_h))
            minutes = 720 - 4 * (lon + signe * h) - eqt
        out.append(minutes)
    return out[0], out[1]


def lever_coucher(t, lat, lon):
    """Horodatages (epoch) du lever et du coucher du soleil le jour LOCAL de l'instant t."""
    lt = time.localtime(t)
    r = lever_coucher_utc(lt.tm_year, lt.tm_mon, lt.tm_mday, lat, lon)
    if r is None:
        return None
    minuit_utc = calendar.timegm((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0))
    return int(minuit_utc + r[0] * 60), int(minuit_utc + r[1] * 60)


def plage_soleil(t, lat, lon, dec_coucher=60, dec_lever=0):
    """Nuit « soleil » vue de l'instant t : (en_cours, début, fin, lever du jour, coucher du jour) en epoch.
    La nuit va du coucher (+ décalage) au lever du lendemain (+ décalage) : elle passe minuit."""
    auj = lever_coucher(t, lat, lon)
    if auj is None:
        return None
    hier = lever_coucher(t - 86400, lat, lon) or auj
    dem = lever_coucher(t + 86400, lat, lon) or auj
    fin_matin = auj[0] + dec_lever * 60
    if t < fin_matin:                       # avant le lever (+ décalage) : la nuit a commencé hier soir
        debut, fin = hier[1] + dec_coucher * 60, fin_matin
    else:
        debut, fin = auj[1] + dec_coucher * 60, dem[0] + dec_lever * 60
    return debut <= t < fin, debut, fin, auj[0], auj[1]


def hhmm(t):
    return time.strftime("%H:%M", time.localtime(t))


def lire_pmic(texte):
    """Sortie de `vcgencmd pmic_read_adc` -> puissance du Pi en watts (somme courant x tension par rail)."""
    courants, tensions = {}, {}
    for l in (texte or "").splitlines():
        m = re.match(r"\s*(\S+)_([AV])\s+\S+=([\d.]+)([AV])", l)
        if not m:
            continue
        (courants if m.group(2) == "A" else tensions)[m.group(1)] = float(m.group(3))
    w = sum(courants[k] * tensions[k] for k in courants if k in tensions)
    return round(w, 2) if w > 0 else None


def estimer_watts(noeud):
    """Estimation quand la mesure n'existe pas : Pi 5 ≈ 3 W au repos, ≈ 8 W à fond, + disques."""
    cpu = noeud.get("cpu") or 0
    disques = max(0, len(noeud.get("disques") or []) - 1)
    return round(3.0 + 5.0 * cpu / 100.0 + 1.5 * disques, 1)


class Maison:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.reel = type(self.sys).__name__ == "System"
        self.stop = threading.Event()
        self.meteo = None
        self.decalage = None               # 1.0.69 (A69-05) : décalage de la ville avec UTC, en secondes ; None : pas connu
        self.previsions = []               # 1.0.69 : (« AAAA-MM-JJTHH », température, pluie %) des 36 h à venir, pour ciel.py
        self.services = None
        self.pc = None                     # {"nom", "en_ligne", "depuis"}
        self.watts_hub = None
        self._nuit_ecrite = None
        self.test_veille = None            # 1.0.14 : fin (horloge monotone) du test « mise en veille 10 s »
        self._meteo_t = None               # 1.0.59 : horloge monotone de la dernière tentative météo

    # --- réglages ------------------------------------------------------------------------
    def reglages(self):
        r = dict(DEFAUTS)
        lu = self.state.get("affichage", {})
        r.update(lu if isinstance(lu, dict) else {})
        # A57-07 : un état abîmé (fichier modifié à la main) ne fait plus tomber /api/etat : repli sur les défauts
        for k in HEURES_REGLAGES:
            if not (isinstance(r.get(k), str) and RE_HEURE.fullmatch(r[k])):
                r[k] = DEFAUTS[k]
        for k in BOOLEENS_REGLAGES:
            if not isinstance(r.get(k), bool):
                r[k] = DEFAUTS[k]
        if r.get("nuit_mode") not in ("eteint", "horloge"):
            r["nuit_mode"] = DEFAUTS["nuit_mode"]
        if type(r.get("cadre_duree_s")) is not int or not CADRE_DUREE[0] <= r["cadre_duree_s"] <= CADRE_DUREE[1]:
            r["cadre_duree_s"] = DEFAUTS["cadre_duree_s"]
        if r.get("cadre_ordre") not in CADRE_ORDRES:
            r["cadre_ordre"] = DEFAUTS["cadre_ordre"]
        if r.get("cadre_horloge") not in CADRE_HORLOGES:
            r["cadre_horloge"] = DEFAUTS["cadre_horloge"]
        if not (isinstance(r.get("cadre_source"), str) and RE_SOURCE_CADRE.fullmatch(r["cadre_source"])):
            r["cadre_source"] = DEFAUTS["cadre_source"]
        if r.get("galerie_ecran") not in GALERIES_ECRAN:
            r["galerie_ecran"] = DEFAUTS["galerie_ecran"]
        for k in ("nuit_decalage_coucher", "nuit_decalage_lever"):
            if type(r.get(k)) is not int or not DECALAGE_MIN <= r[k] <= DECALAGE_MAX:
                r[k] = DEFAUTS[k]
        for k, lim in (("meteo_lat", 90), ("meteo_lon", 180)):
            if nombre_meteo(r.get(k), -lim, lim) is None:
                r[k] = DEFAUTS[k]
        if type(r.get("rotation_s")) is not int or not 0 <= r["rotation_s"] <= 600:
            r["rotation_s"] = DEFAUTS["rotation_s"]
        if r.get("nuit_plage") not in ("heures", "soleil"):
            # 1.0.13 : qui n'a jamais touché aux heures (00:00 -> 07:00) suit désormais le soleil
            r["nuit_plage"] = "soleil" if (r["nuit_debut"], r["nuit_fin"]) == ("00:00", "07:00") else "heures"
        return r

    def regler(self, b):
        r = self.reglages()
        if "nuit_actif" in b:
            if not isinstance(b["nuit_actif"], bool):
                raise ApiError(400, "Champ « nuit_actif » invalide.", "nuit_actif")
            r["nuit_actif"] = b["nuit_actif"]
        for k in ("matin_actif", "matin_detail", "cadre_actif", "cadre_plage", "cadre_seul", "photo_jour", "fond_anime"):
            if k in b:
                if not isinstance(b[k], bool):
                    raise ApiError(400, "Champ « %s » invalide (vrai ou faux)." % k, k)
                r[k] = b[k]
        for k in ("nuit_debut", "nuit_fin", "matin_debut", "matin_fin", "cadre_debut", "cadre_fin"):
            if k in b:
                if not isinstance(b[k], str) or not RE_HEURE.fullmatch(b[k]):   # 1.0.57 : fullmatch (« 07:30\n » refusé)
                    raise ApiError(400, "Heure invalide (forme attendue : 07:30).", k)
                r[k] = b[k]
        if "nuit_plage" in b:
            if b["nuit_plage"] not in ("heures", "soleil"):
                raise ApiError(400, "La nuit suit des « heures » fixes ou le « soleil ».", "nuit_plage")
            r["nuit_plage"] = b["nuit_plage"]
        for k in ("nuit_decalage_coucher", "nuit_decalage_lever"):
            if k in b:
                v = b[k]
                if isinstance(v, bool) or not isinstance(v, int) or not DECALAGE_MIN <= v <= DECALAGE_MAX or v % 15:
                    raise ApiError(400, "Décalage de -120 à +240 minutes, par pas de 15.", k)
                r[k] = v
        if "cadre_duree_s" in b:
            v = b["cadre_duree_s"]
            if type(v) is not int or not CADRE_DUREE[0] <= v <= CADRE_DUREE[1]:
                raise ApiError(400, "Chaque photo reste de 10 secondes à 5 minutes.", "cadre_duree_s")
            r["cadre_duree_s"] = v
        if "cadre_ordre" in b:
            if b["cadre_ordre"] not in CADRE_ORDRES:
                raise ApiError(400, "Ordre des photos : « aleatoire » ou « date ».", "cadre_ordre")
            r["cadre_ordre"] = b["cadre_ordre"]
        if "cadre_horloge" in b:
            if b["cadre_horloge"] not in CADRE_HORLOGES:
                raise ApiError(400, "Place de l'horloge inconnue.", "cadre_horloge")
            r["cadre_horloge"] = b["cadre_horloge"]
        if "cadre_source" in b:
            v = b["cadre_source"]
            if not isinstance(v, str) or not RE_SOURCE_CADRE.fullmatch(v) \
                    or (v.startswith("album:") and not self.hub.photos.album_existe(v[6:])):
                raise ApiError(400, "Le cadre joue toutes les photos, ce mois-ci les années passées, un mois, une année "
                                    "ou un de tes albums.", "cadre_source")
            r["cadre_source"] = v
        if "galerie_ecran" in b:
            if b["galerie_ecran"] not in GALERIES_ECRAN:
                raise ApiError(400, "Galerie sur l'écran de la tour : « cadre », « tout » ou « eteinte ».", "galerie_ecran")
            r["galerie_ecran"] = b["galerie_ecran"]
        if "nuit_mode" in b:
            if b["nuit_mode"] not in ("eteint", "horloge"):
                raise ApiError(400, "La nuit, l'écran peut être « eteint » ou « horloge ».", "nuit_mode")
            r["nuit_mode"] = b["nuit_mode"]
        if "rotation_s" in b:
            v = b["rotation_s"]
            if isinstance(v, bool) or not isinstance(v, int) or not (v == 0 or 10 <= v <= 600):
                raise ApiError(400, "Les pages tournent toutes les 10 à 600 secondes (0 = jamais).", "rotation_s")
            r["rotation_s"] = v
        if "page_fixe" in b:
            # 1.0.24 : "" (défilement) ou une page précise. La liste des pages possibles vit côté UI
            # (accueil.js : "tour", "maison", "reseau", "agents", "iphone") ; on valide ici l'ensemble connu.
            v = b["page_fixe"]
            if v not in ("", "tour", "maison", "reseau", "agents", "iphone"):
                raise ApiError(400, "Page d'affichage inconnue.", "page_fixe")
            r["page_fixe"] = v
        if "prix_kwh" in b:
            v = b["prix_kwh"]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 2:
                raise ApiError(400, "Prix du kWh invalide (en euros, par exemple 0.194).", "prix_kwh")
            r["prix_kwh"] = round(float(v), 4)
        if "meteo_ville" in b:
            v = b["meteo_ville"]
            if not isinstance(v, str) or not 0 < len(v.strip()) <= 60:
                raise ApiError(400, "Nom de ville invalide.", "meteo_ville")
            if v.strip() != r["meteo_ville"]:
                lat, lon, nom = self._geocoder(v.strip())
                r.update(meteo_ville=nom, meteo_lat=lat, meteo_lon=lon)
                self.meteo, self.previsions, self.decalage = None, [], None
        self.state.set("affichage", r)
        self._ecrire_nuit()
        if self.reel and "meteo_ville" in b:
            threading.Thread(target=self._meteo_maj, daemon=True).start()
        return self.status()

    def _geocoder(self, ville):
        if not self.reel:
            return DEFAUTS["meteo_lat"], DEFAUTS["meteo_lon"], ville
        from urllib.parse import quote
        code, d = self.sys.http("GET", "https://geocoding-api.open-meteo.com/v1/search?count=1&language=fr&name="
                                + quote(ville), timeout=6)
        res = (d or {}).get("results") if isinstance(d, dict) else None
        r0 = res[0] if isinstance(res, list) and res and isinstance(res[0], dict) else {}
        lat, lon = nombre_meteo(r0.get("latitude"), -90, 90), nombre_meteo(r0.get("longitude"), -180, 180)
        if code != 200 or lat is None or lon is None:
            raise ApiError(404, "Ville introuvable : %s." % ville_propre(ville), "meteo_ville")
        # 1.0.49 (G3-01) : coordonnées vérifiées, nom nettoyé et borné
        return round(lat, 4), round(lon, 4), ville_propre(r0.get("name")) or ville_propre(ville)

    # --- nuit ----------------------------------------------------------------------------
    def nuit(self, modes=True):
        """Nuit de l'écran. `modes` faux (B68-03) : la plage RÉGLÉE seule, sans la nuit qu'impose un mode."""
        r = self.reglages()
        maintenant = self.sys.now()
        t = time.localtime(maintenant)
        out = {"actif": r["nuit_actif"], "debut": r["nuit_debut"], "fin": r["nuit_fin"], "mode": r["nuit_mode"],
               "plage": r["nuit_plage"], "decalage_coucher": r["nuit_decalage_coucher"],
               "decalage_lever": r["nuit_decalage_lever"], "lever": None, "coucher": None}
        sol = plage_soleil(maintenant, r["meteo_lat"], r["meteo_lon"], r["nuit_decalage_coucher"],
                           r["nuit_decalage_lever"])
        if sol:
            out["lever"], out["coucher"] = hhmm(sol[3]), hhmm(sol[4])
        if r["nuit_plage"] == "soleil" and sol:
            en_cours = sol[0]
            out.update(debut_effectif=hhmm(sol[1]), fin_effective=hhmm(sol[2]))
        else:
            en_cours = dans_plage(t.tm_hour * 60 + t.tm_min, r["nuit_debut"], r["nuit_fin"])
            out.update(debut_effectif=r["nuit_debut"], fin_effective=r["nuit_fin"])
        out["en_cours"] = bool(r["nuit_actif"]) and en_cours
        # 1.0.59 : un mode (Nuit, Absent, Cinéma) met l'écran en nuit TOUT DE SUITE, sans attendre l'heure
        force = self._ecran_force() if modes else None
        if force:
            out.update(en_cours=True, mode=force, force_par_mode=True)
        return out

    def nuit_a(self, t):
        """1.0.74 (A74-02) : à l'instant `t`, la nuit RÉGLÉE de l'écran ({"de", "a", "soleil"}), ou None. Même calcul que nuit(), sans les modes."""
        r = self.reglages()
        if not r["nuit_actif"]:
            return None
        sol = plage_soleil(t, r["meteo_lat"], r["meteo_lon"], r["nuit_decalage_coucher"], r["nuit_decalage_lever"]) if r["nuit_plage"] == "soleil" else None
        if sol:
            return {"de": hhmm(sol[1]), "a": hhmm(sol[2]), "soleil": True} if sol[0] else None
        lt = time.localtime(t)
        return {"de": r["nuit_debut"], "a": r["nuit_fin"], "soleil": False} if dans_plage(lt.tm_hour * 60 + lt.tm_min, r["nuit_debut"], r["nuit_fin"]) else None

    def _ecran_force(self):
        modes = getattr(self.hub, "modes", None)
        try:
            return modes.ecran_force() if modes is not None else None
        except Exception:
            return None

    def _ecrire_nuit(self):
        v = self.sortie()
        if v != self._nuit_ecrite and self.reel:
            try:
                self.sys.write(FICHIER_NUIT, v + "\n", mode=0o644)
                self._nuit_ecrite = v
            except Exception:
                pass

    def sortie(self):
        """Ce que la sortie vidéo doit montrer maintenant : « jour », « horloge » ou « eteint »."""
        n = self.nuit()
        v = n["mode"] if n["en_cours"] else "jour"
        vivant = getattr(self.hub, "ecran_vivant", None)
        if vivant is not None:                # 1.0.68 : veilleuse, message qui réveille, veille par la télécommande
            v = vivant.sortie(v)
        if self.test_veille is not None:
            if self.sys.monotonic() < self.test_veille:
                v = "eteint"
            else:
                self.test_veille = None
        # 1.0.57 : un minuteur ou un réveil sonne : l'écran se rallume (même la nuit, même pendant un test de veille)
        horloge = getattr(self.hub, "horloge", None)
        if horloge is not None and (horloge.sonne() or horloge.aube_ecran()):     # 1.0.63 : lever de soleil
            v = "jour"
        return v

    def tester_veille(self, secondes=10):
        """1.0.14 : « Tester la mise en veille » : « eteint » pendant `secondes`, puis l'état normal revient.
        Le guetteur du kiosque coupe la sortie vidéo : le moniteur doit afficher « pas de signal » puis dormir."""
        if self.test_veille is not None and self.sys.monotonic() < self.test_veille:
            raise ApiError(409, "Un test de mise en veille est déjà en cours.", "occupe")
        self.test_veille = self.sys.monotonic() + secondes
        self._ecrire_nuit()
        if self.reel:
            t = threading.Timer(secondes + 0.5, self._ecrire_nuit)
            t.daemon = True
            t.start()
        return {"ok": True, "secondes": secondes}

    # --- boucle --------------------------------------------------------------------------
    def start(self):
        if self.reel:
            threading.Thread(target=self._boucle, name="ydz-maison", daemon=True).start()

    def _boucle(self):
        tours = 0
        self._ecrire_nuit()
        time.sleep(8)
        while not self.stop.is_set():
            for f in (self._ecrire_nuit, self._pc_maj, self._watts_maj):
                try:
                    f()
                except Exception:
                    pass
            if tours % 2 == 0:                     # services : toutes les 2 minutes
                try:
                    self._services_maj()
                except Exception:
                    pass
            if self.meteo_due():                   # météo : 15 min (3 h en économie de données)
                self._meteo_t = self.sys.monotonic()
                try:                               # 1.0.49 (G3-04) : une réponse inattendue tuait ce fil
                    self._meteo_maj()
                except Exception:
                    pass
            tours += 1
            self.stop.wait(60)

    def meteo_intervalle(self):
        """Secondes entre deux relevés météo réussis : 15 min, ou 3 h en mode économie de données."""
        try:
            return METEO_ECO_S if self.hub.economie() else METEO_S
        except Exception:
            return METEO_S

    def meteo_due(self):
        if self._meteo_t is None:
            return True
        inter = self.meteo_intervalle()
        if self.meteo is None:                     # pas encore de météo : on réessaie plus tôt
            inter = min(inter, METEO_REESSAI_S if inter == METEO_S else 30 * 60)
        return self.sys.monotonic() - self._meteo_t >= inter

    def _meteo_maj(self):
        """1.0.49 (G3-01) : de la réponse d'Open-Meteo, on ne garde que des nombres finis et bornés (sinon None), des
        heures et dates au bon format, des listes dont la longueur est vérifiée. Le nom de ville est déjà nettoyé.
        1.0.69 : 7 jours au lieu de 3, dans la MÊME requête, au même rythme. `forecast_hours` limite le détail heure par heure à
        36 h (les 72 h d'avant suivaient `forecast_days`) : la réponse est plus petite qu'avant."""
        r = self.reglages()
        url = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
               "&current=temperature_2m,apparent_temperature,weather_code,is_day,wind_speed_10m,relative_humidity_2m"
               "&hourly=temperature_2m,weather_code,is_day,precipitation_probability"
               "&daily=temperature_2m_max,temperature_2m_min,weather_code,precipitation_sum,precipitation_probability_max"
               "&timezone=auto&forecast_days=7&forecast_hours=36" % (r["meteo_lat"], r["meteo_lon"]))
        try:
            code, d = self.sys.http("GET", url, timeout=8)
        except Exception:
            return
        if code != 200 or not isinstance(d, dict) or not isinstance(d.get("current"), dict):
            return
        c = d["current"]
        txt, ico = meteo_texte(c.get("weather_code"), nombre_meteo(c.get("is_day", 1), 0, 1) != 0)
        heures, previsions = [], []
        h = d.get("hourly") if isinstance(d.get("hourly"), dict) else {}
        maint = c.get("time") if isinstance(c.get("time"), str) and RE_HEURE_METEO.match(c["time"]) else ""
        temps = liste_meteo(h, "time", 0) or []
        n = len(temps)
        codes, jours_h = liste_meteo(h, "weather_code", n), liste_meteo(h, "is_day", n)
        t2m, pluies = liste_meteo(h, "temperature_2m", n), liste_meteo(h, "precipitation_probability", n)
        if maint and codes is not None and jours_h is not None and t2m is not None:
            for i, t in enumerate(temps[:96]):
                if not (isinstance(t, str) and RE_HEURE_METEO.match(t)) or t < maint[:13]:
                    continue
                if len(previsions) < 36:
                    previsions.append((t[:13], arrondi_meteo(t2m[i], -90, 70),
                                       arrondi_meteo(pluies[i], 0, 100) if pluies is not None else None))
                if len(heures) >= 8:
                    continue
                _, hi = meteo_texte(codes[i], nombre_meteo(jours_h[i], 0, 1) != 0)
                heures.append({"h": t[11:13] + "h", "temp": arrondi_meteo(t2m[i], -90, 70), "icone": hi,
                               "pluie": arrondi_meteo(pluies[i], 0, 100) if pluies is not None else None})
        jours = []
        dj = d.get("daily") if isinstance(d.get("daily"), dict) else {}
        dates = liste_meteo(dj, "time", 0) or []
        n = len(dates)
        jc, jmin, jmax = liste_meteo(dj, "weather_code", n), liste_meteo(dj, "temperature_2m_min", n), \
            liste_meteo(dj, "temperature_2m_max", n)
        if jc is not None and jmin is not None and jmax is not None:
            jp, jmm = liste_meteo(dj, "precipitation_probability_max", n), liste_meteo(dj, "precipitation_sum", n)
            for i, t in enumerate(dates[:7]):
                if not (isinstance(t, str) and RE_DATE_METEO.match(t)):
                    continue
                jt, ji = meteo_texte(jc[i])
                mm = nombre_meteo(jmm[i], 0, 2000) if jmm is not None else None
                jours.append({"texte": jt, "pluie": arrondi_meteo(jp[i], 0, 100) if jp is not None else None,
                              "mm": round(mm, 1) if mm is not None else None, "date": t, "min": arrondi_meteo(jmin[i], -90, 70),
                              "max": arrondi_meteo(jmax[i], -90, 70), "icone": ji})
        self.previsions = previsions
        z = d.get("utc_offset_seconds")               # rendu par le service avec `timezone=auto`, dans la même réponse
        self.decalage = z if type(z) is int and -12 * 3600 <= z <= 14 * 3600 else None
        self.meteo = {"ville": ville_propre(r["meteo_ville"]), "temp": arrondi_meteo(c.get("temperature_2m"), -90, 70),
                      "ressenti": arrondi_meteo(c.get("apparent_temperature"), -90, 70), "texte": txt, "icone": ico,
                      "vent": arrondi_meteo(c.get("wind_speed_10m"), 0, 500),
                      "humidite": arrondi_meteo(c.get("relative_humidity_2m"), 0, 100),
                      "heures": heures, "jours": jours, "maj": int(self.sys.now())}

    def _pc_maj(self):
        t = self.hub.wol.targets()[0]
        en_ligne = self.hub.wol._online(t.get("ip")) if t.get("ip") else None
        if self.pc is None or self.pc["en_ligne"] != en_ligne:
            self.pc = {"nom": t.get("nom") or "PC", "en_ligne": en_ligne, "depuis": int(self.sys.now())}
        else:
            self.pc["nom"] = t.get("nom") or "PC"

    def _watts_maj(self):
        if self.sys.which("vcgencmd"):
            r = self.sys.run(["vcgencmd", "pmic_read_adc"], timeout=5)
            if r.ok:
                self.watts_hub = lire_pmic(r.out)

    def _services_maj(self):
        out = []
        for node in self.hub.nodes(self.hub.node.status()):
            if not node.get("en_ligne"):
                continue
            for a in node.get("apps", []):
                app = self.hub.node.apps.catalog.get(a["id"], {})
                etat = "ok" if a.get("etat") == "actif" else ("off" if a.get("etat") in ("arrete", "suspendue") else "crit")
                web = app.get("web")
                if etat == "ok" and web and node.get("ip"):
                    url = "%s://%s:%d%s" % (web.get("schema", "http"), node["ip"], web["port"], web.get("chemin", "/"))
                    code, _ = self.sys.http("GET", url, timeout=4)
                    if not code or code >= 500:
                        etat = "warn"
                out.append({"id": a["id"], "nom": app.get("nom", a["id"]), "icone": app.get("icone", "box"),
                            "noeud": node["nom"], "etat": etat})
        self.services = sorted(out, key=lambda s: s["nom"].lower())

    # --- conso ---------------------------------------------------------------------------
    def conso(self, nodes):
        prix = self.reglages()["prix_kwh"]
        total, mesure = 0.0, False
        for n in nodes:
            if not n.get("en_ligne"):
                continue
            if n.get("hub") and self.watts_hub:
                total += self.watts_hub + 0.8     # + écran USB/HDMI, Wi-Fi, ventilateur hors PMIC
                mesure = True
            else:
                total += estimer_watts(n)
        kwh_mois = total * 24 * 30 / 1000.0
        return {"watts": round(total, 1), "mesure": mesure, "kwh_mois": round(kwh_mois, 1),
                "euros_mois": round(kwh_mois * prix, 2), "prix_kwh": prix}

    def matin(self):
        """1.0.57 : le rapport du matin (réglage et « c'est le moment », à l'heure locale de la tour)."""
        r = self.reglages()
        t = time.localtime(self.sys.now())
        en_cours = bool(r["matin_actif"]) and dans_plage(t.tm_hour * 60 + t.tm_min, r["matin_debut"], r["matin_fin"])
        return {"actif": bool(r["matin_actif"]), "debut": r["matin_debut"], "fin": r["matin_fin"], "en_cours": en_cours,
                "detail": bool(r["matin_detail"])}

    def cadre(self):
        """1.0.60 : le cadre photo (réglages et « c'est le moment », à l'heure locale de la tour)."""
        r = self.reglages()
        t = time.localtime(self.sys.now())
        dans = not r["cadre_plage"] or dans_plage(t.tm_hour * 60 + t.tm_min, r["cadre_debut"], r["cadre_fin"])
        return {"actif": r["cadre_actif"], "duree_s": r["cadre_duree_s"], "ordre": r["cadre_ordre"],
                "plage": r["cadre_plage"], "debut": r["cadre_debut"], "fin": r["cadre_fin"], "seul": r["cadre_seul"],
                "horloge": r["cadre_horloge"], "en_cours": bool(r["cadre_actif"] and dans)}

    def _cadre_vide(self):
        """1.0.65 (A65-03b, d) : « vide » ou « supprime » si le cadre ne joue rien à cause de son album, sinon None."""
        photos = getattr(self.hub, "photos", None)
        return photos.cadre_vide() if photos is not None else None

    def photo_jour(self, matin):
        """1.0.65 : la photo du jour, dans la fenêtre du rapport du matin. Mémoire seulement (appelé par /api/etat)."""
        out = {"actif": self.reglages()["photo_jour"], "en_cours": False, "id": None, "annees": None}
        photos = getattr(self.hub, "photos", None)
        if out["actif"] and matin["en_cours"] and photos is not None:
            p = photos.photo_du_jour(self.sys.now())
            if p:
                out.update(en_cours=True, **p)
        return out

    def meteo_etat(self):
        """A69-13 : la météo de l'état envoyé toutes les 2 s : trois jours, comme avant ; les sept sont dans GET /api/ciel."""
        m = self.meteo
        if not isinstance(m, dict) or not isinstance(m.get("jours"), list):
            return m
        return dict(m, jours=[{k: j.get(k) for k in ("date", "min", "max", "icone")} for j in m["jours"][:3]])

    def status(self, nodes=None):
        r = self.reglages()
        matin = self.matin()
        return {"nuit": self.nuit(), "matin": matin, "cadre": self.cadre(), "cadre_source": r["cadre_source"], "cadre_vide": self._cadre_vide(), "photo_jour": self.photo_jour(matin),
                "fond_anime": r["fond_anime"], "galerie_ecran": r["galerie_ecran"],
                "rotation_s": r["rotation_s"], "page_fixe": r["page_fixe"], "meteo_ville": r["meteo_ville"],
                "meteo": self.meteo_etat(), "pc": self.pc, "services": self.services,
                "curseur": self.hub.node.conf.get("curseur") == "oui",
                "conso": self.conso(nodes) if nodes is not None else None}

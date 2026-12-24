"""« Perso » (1.0.18) : agenda du jour (iCloud, lecture seule), rappels du jour, Wi-Fi invités (QR code).

Trois petites briques réunies ici car elles servent le quotidien de Justin sur l'écran et dans l'appli :

- Agenda : Justin colle un ou plusieurs liens de calendrier PUBLIC iCloud (« Calendrier public » partagé, soit
  webcal:// soit https://….ics). ydzd télécharge le .ics toutes les ~30 min (HTTPS seulement, l'hôte saisi et
  lui seul, taille bornée, 10 s, aucune redirection suivie), lit les VEVENT avec un petit analyseur maison, et
  expose les événements du jour + le prochain. AUCUN identifiant, AUCUNE connexion CalDAV : seulement un
  abonnement en lecture.
- Rappels : la petite liste de choses à faire du jour, cochable, affichée sur l'écran « maison ».
- WifiInvite : la carte Wi-Fi invités (SSID + mot de passe en QR code), montrée 5 minutes sur l'écran de la tour quand
  Justin le demande avec son code (1.0.68). Le mot de passe est un secret : voir la classe.

Comme ailleurs dans YDZ : tout ce qui touche au réseau ne tourne que sur le vrai système ; la simulation et les
tests n'envoient rien dehors. Les textes affichés sont nettoyés (contrôle, bidi) comme le `_propre` du hub.
"""
import ipaddress
import re
import socket
import threading
import time
import unicodedata
from urllib.parse import urlsplit

from .core import ApiError
from . import qr


def hote_public(hote):
    """Vrai si TOUTES les adresses IP de l'hôte sont publiques (routables sur Internet).
    1.0.18.1 (audit S-18-01) : empêche qu'un lien d'agenda piégé fasse interroger le réseau local du Pi,
    le loopback ou une adresse de métadonnées (SSRF). Couvre aussi les IP écrites en décimal/hexa/octal,
    169.254.169.254, 0.0.0.0, etc., car getaddrinfo les normalise. En cas de doute (résolution impossible)
    on refuse."""
    if not hote:
        return False
    try:
        infos = socket.getaddrinfo(hote, 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError):
        return False
    adresses = {ai[4][0] for ai in infos}
    if not adresses:
        return False
    for a in adresses:
        try:
            ip = ipaddress.ip_address(a.split("%")[0])
        except ValueError:
            return False
        if not ip.is_global or ip.is_multicast:
            return False
    return True

# --- limites ------------------------------------------------------------------------------------------
MAX_CALENDRIERS = 5
MAX_ICS = 1024 * 1024               # 1 Mo par calendrier au plus
DELAI_FETCH = 10                    # 10 s
INTERVALLE_FETCH = 30 * 60         # toutes les 30 min
INTERVALLE_ECO = 3 * 3600          # 1.0.59 : mode économie de données (forfait 4G) : toutes les 3 h
FENETRE_JOURS = 14                 # on développe les récurrences sur 2 semaines
MAX_EVENEMENTS = 200               # garde-fou mémoire par calendrier
RE_URL = re.compile(r"^https://[A-Za-z0-9.\-]+(:\d+)?(/[^\s]*)?$")
RE_CTRL = re.compile(r"[\x00-\x1f\x7f​-‏‪-‮⁦-⁩]")
JOURS_SEMAINE = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _propre(s, maxi=200):
    """Texte lisible : sans caractère de contrôle ni caractère Unicode invisible/bidi (comme le hub)."""
    s = RE_CTRL.sub("", str(s or ""))
    s = "".join(c for c in s if unicodedata.category(c) not in ("Cc", "Cf"))
    return s.strip()[:maxi]


# =====================================================================================================
# Analyseur iCalendar minimal (bibliothèque standard seule)
# =====================================================================================================
LIGNE_MAX = 8000                   # 1.0.49 (G3-03) : caractères d'une ligne dépliée (le reste est ignoré)


def deplier(texte):
    """Déplie les lignes repliées (RFC 5545 : une ligne suivante qui commence par une espace ou une
    tabulation continue la précédente).
    1.0.49 (G3-03) : les morceaux sont rassemblés dans une liste puis joints (« += » sur une chaîne recopiait toute
    la ligne à chaque morceau : 349 000 morceaux = des minutes de calcul), et une ligne est bornée à LIGNE_MAX."""
    lignes = []                        # chaque ligne : [morceaux, longueur]
    for brute in (texte or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if brute[:1] in (" ", "\t") and lignes:
            cur = lignes[-1]
            if cur[1] < LIGNE_MAX:
                cur[0].append(brute[1:])
                cur[1] += len(brute) - 1
        else:
            lignes.append([[brute], len(brute)])
    return ["".join(m)[:LIGNE_MAX] for m, _ in lignes]


def _decouper_ligne(ligne):
    """« NOM;PARAM=val:valeur » -> (nom, {param: val}, valeur). Le premier « : » non entre guillemets sépare."""
    i, entre = 0, False
    while i < len(ligne):
        c = ligne[i]
        if c == '"':
            entre = not entre
        elif c == ":" and not entre:
            break
        i += 1
    tete, valeur = ligne[:i], ligne[i + 1:]
    bouts = tete.split(";")
    nom = bouts[0].upper()
    params = {}
    for p in bouts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k.upper()] = v.strip('"')
    return nom, params, valeur


def _detexte(v):
    """Dé-échappe une valeur TEXT iCalendar (\\n, \\, \\; \\\\)."""
    out, i = [], 0
    while i < len(v):
        c = v[i]
        if c == "\\" and i + 1 < len(v):
            n = v[i + 1]
            out.append("\n" if n in ("n", "N") else n)
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _parse_dt(valeur, params):
    """Valeur DTSTART/DTEND -> dict {annee, mois, jour, heure, minute, journee, utc}. None si illisible."""
    v = valeur.strip()
    journee = params.get("VALUE", "").upper() == "DATE" or (len(v) == 8 and "T" not in v)
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$", v)
    if not m:
        return None
    a, mo, j = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if journee or m.group(4) is None:
        return {"annee": a, "mois": mo, "jour": j, "heure": 0, "minute": 0, "journee": True, "utc": False}
    return {"annee": a, "mois": mo, "jour": j, "heure": int(m.group(4)), "minute": int(m.group(5)),
            "journee": False, "utc": m.group(7) == "Z"}


def _parse_rrule(valeur):
    """RRULE -> dict. On gère au moins FREQ=DAILY/WEEKLY, INTERVAL, BYDAY, COUNT, UNTIL."""
    d = {}
    for part in valeur.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            d[k.upper()] = v
    freq = d.get("FREQ", "").upper()
    if freq not in ("DAILY", "WEEKLY"):
        return None
    out = {"freq": freq, "interval": 1, "byday": [], "count": None, "until": None}
    try:
        out["interval"] = max(1, int(d.get("INTERVAL", "1")))
    except ValueError:
        pass
    out["byday"] = [JOURS_SEMAINE[x[-2:]] for x in d.get("BYDAY", "").split(",")
                    if x[-2:] in JOURS_SEMAINE]
    try:
        out["count"] = int(d["COUNT"]) if "COUNT" in d else None
    except ValueError:
        pass
    u = _parse_dt(d.get("UNTIL", ""), {}) if "UNTIL" in d else None
    out["until"] = u
    return out


def parse_ics(texte):
    """Analyse un .ics -> liste d'événements bruts {titre, lieu, debut, fin, rrule}. Ignore ce qui résiste."""
    evs, cur = [], None
    for ligne in deplier(texte):
        if not ligne:
            continue
        nom, params, valeur = _decouper_ligne(ligne)
        if nom == "BEGIN" and valeur.upper() == "VEVENT":
            cur = {"titre": "", "lieu": "", "debut": None, "fin": None, "rrule": None}
        elif nom == "END" and valeur.upper() == "VEVENT":
            if cur is not None and cur["debut"]:
                evs.append(cur)
                if len(evs) >= MAX_EVENEMENTS:
                    break
            cur = None
        elif cur is not None:
            if nom == "SUMMARY":
                cur["titre"] = _propre(_detexte(valeur), 120)
            elif nom == "LOCATION":
                cur["lieu"] = _propre(_detexte(valeur), 80)
            elif nom == "DTSTART":
                cur["debut"] = _parse_dt(valeur, params)
            elif nom == "DTEND":
                cur["fin"] = _parse_dt(valeur, params)
            elif nom == "RRULE":
                cur["rrule"] = _parse_rrule(valeur)
    return evs


# --- développement des occurrences --------------------------------------------------------------------
def _epoch(dt):
    """Un dict date/heure -> epoch. UTC si `utc`, sinon heure locale (mur) du Pi."""
    t = (dt["annee"], dt["mois"], dt["jour"], dt["heure"], dt["minute"], 0, 0, 0, -1)
    if dt.get("utc"):
        import calendar
        return calendar.timegm(t[:6] + (0, 0, 0))
    try:
        return int(time.mktime(t))
    except (OverflowError, ValueError):
        return None


def occurrences(ev, debut_fenetre, fin_fenetre):
    """Epochs de début de l'événement `ev` tombant dans [debut_fenetre, fin_fenetre]. Développe une RRULE
    simple (quotidienne/hebdomadaire). Pour un événement unique, au plus une occurrence.
    1.0.49 (G3-03) : le calcul part directement de la fenêtre utile (avant : jusqu'à 800 jours parcourus depuis le
    premier jour de la série, pour chaque événement et à chaque calcul — et une série commencée il y a plus de 800 jours
    disparaissait). COUNT reste respecté : les occurrences d'avant la fenêtre sont comptées par calcul. Une règle
    absurde (date impossible, intervalle gigantesque) ne donne rien, sans erreur."""
    try:
        return _occurrences(ev, debut_fenetre, fin_fenetre)
    except (ValueError, OverflowError, TypeError, KeyError):
        return []


def _occurrences(ev, debut_fenetre, fin_fenetre):
    import datetime as _dt
    d0 = ev["debut"]
    base = _epoch(d0)
    if base is None:
        return []
    rr = ev["rrule"]
    if not rr:
        return [base] if debut_fenetre <= base <= fin_fenetre else []
    date0 = _dt.date(d0["annee"], d0["mois"], d0["jour"])
    deb_date = _dt.date(*time.localtime(debut_fenetre)[:3])
    fin_date = _dt.date(*time.localtime(fin_fenetre)[:3])
    if rr["until"]:
        fin_date = min(fin_date, _dt.date(rr["until"]["annee"], rr["until"]["mois"], rr["until"]["jour"]))
    debut = max(date0, deb_date)
    iv, count = rr["interval"], rr["count"]
    if iv > 100000 or (count is not None and count <= 0):
        return [base] if iv > 100000 and debut_fenetre <= base <= fin_fenetre else []
    out = []

    def poser(jour):
        e = _epoch({"annee": jour.year, "mois": jour.month, "jour": jour.day, "heure": d0["heure"],
                    "minute": d0["minute"], "journee": d0["journee"], "utc": False})
        if e is not None and debut_fenetre <= e <= fin_fenetre:
            out.append(e)

    if rr["freq"] == "DAILY":
        k = -(-(debut - date0).days // iv)          # premier rang dont le jour est dans la fenêtre
        while len(out) < 400:
            if count is not None and k >= count:
                break
            jour = date0 + _dt.timedelta(days=k * iv)
            if jour > fin_date:
                break
            poser(jour)
            k += 1
        return out
    # WEEKLY : semaines numérotées depuis le lundi de la semaine du premier jour ; une semaine sur `iv` est active
    jours = sorted(set(rr["byday"] or [date0.weekday()]))
    lundi0 = date0 - _dt.timedelta(days=date0.weekday())
    w = (debut - lundi0).days // 7
    # occurrences d'avant la semaine w : semaines actives 0..w-1, moins les jours de la 1re semaine avant date0
    rang = ((w + iv - 1) // iv) * len(jours) - (len([j for j in jours if j < date0.weekday()]) if w > 0 else 0)
    while len(out) < 400:
        lundi = lundi0 + _dt.timedelta(days=7 * w)
        if lundi > fin_date:
            break
        if w % iv == 0:
            for j in jours:
                jour = lundi + _dt.timedelta(days=j)
                if jour < date0:
                    continue
                if count is not None and rang >= count:
                    return out
                rang += 1
                if jour < debut or jour > fin_date:
                    continue
                poser(jour)
        w += 1
    return out


def _hhmm(t):
    return time.strftime("%H:%M", time.localtime(t))


# =====================================================================================================
# Agenda (module de fond du hub)
# =====================================================================================================
class Agenda:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.reel = type(self.sys).__name__ == "System"
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.caches = {}               # id -> {"evs": [...], "maj": epoch, "erreur": str|None}
        self._alertes_envoyees = set()
        self._version = 0              # 1.0.49 (G3-03) : change avec les calendriers (vue mise en cache 60 s)
        self._vue_cache = None
        # 1.0.63 : rendez-vous saisis sur la tour (quotidien.py) : fonction(debut, fin) -> [(epoch, titre)], posée par
        # le hub. Ils s'ajoutent aux événements des calendriers (écran « Aujourd'hui », rapport du matin) ; jamais
        # envoyés nulle part, jamais d'alerte « bientôt » (le rappel a déjà sa carte).
        self.locaux = None
        self.locaux_journee = None     # 1.0.69 : anniversaires du jour : fonction(instant) -> [titre], posée par le hub

    # --- réglages persistants ---------------------------------------------------------------------
    def _calendriers(self):
        return list(self.state.get("agenda_calendriers") or [])

    @property
    def alerte_min(self):
        v = self.state.get("agenda_alerte_min")
        return int(v) if isinstance(v, int) and 0 <= v <= 120 else 0

    # --- actions ----------------------------------------------------------------------------------
    def ajouter(self, url, nom=None):
        url = (url or "").strip()
        if url.lower().startswith("webcal://"):
            url = "https://" + url[len("webcal://"):]
        if not RE_URL.match(url) or len(url) > 400:
            raise ApiError(400, "Adresse de calendrier invalide : colle un lien iCloud « Calendrier public » "
                                "(il commence par webcal:// ou https:// et finit souvent par .ics).", "url")
        cals = self._calendriers()
        if len(cals) >= MAX_CALENDRIERS:
            raise ApiError(409, "Au plus %d calendriers. Retires-en un d'abord." % MAX_CALENDRIERS, "trop")
        if any(c["url"] == url for c in cals):
            raise ApiError(409, "Ce calendrier est déjà là.", "doublon")
        import secrets
        cid = secrets.token_hex(4)
        hote = urlsplit(url).hostname or ""
        cals.append({"id": cid, "url": url, "hote": hote, "nom": _propre(nom, 40) or hote})
        self.state.set("agenda_calendriers", cals)
        self._version += 1
        if self.reel:
            threading.Thread(target=self._fetch_un, args=(cals[-1],), daemon=True).start()
        return self.status_complet()

    def retirer(self, cid):
        cals = [c for c in self._calendriers() if c["id"] != cid]
        self.state.set("agenda_calendriers", cals)
        with self.lock:
            self.caches.pop(cid, None)
            self._version += 1
        return self.status_complet()

    def regler_alerte(self, minutes):
        if isinstance(minutes, bool) or not isinstance(minutes, int) or not 0 <= minutes <= 120:
            raise ApiError(400, "Alerte « bientôt » : de 0 (coupée) à 120 minutes.", "alerte_min")
        self.state.set("agenda_alerte_min", minutes)
        return self.status_complet()

    # --- téléchargement (vrai système seulement) --------------------------------------------------
    def _fetch_un(self, cal):
        """Télécharge et analyse UN calendrier. HTTPS seulement, l'hôte saisi et lui seul, sans suivre de
        redirection (http_brut), taille bornée."""
        url = cal["url"]
        u = urlsplit(url)
        if u.scheme != "https" or (u.hostname or "") != cal.get("hote"):
            self._poser_cache(cal["id"], None, "Adresse refusée (sécurité).")
            return
        # S-18-01 : l'hôte doit pointer sur une adresse publique (jamais le réseau local, le loopback ni une
        # adresse de métadonnées). Vérifié juste avant la requête pour réduire la fenêtre de « DNS rebinding ».
        if self.reel and not hote_public(u.hostname or ""):
            self._poser_cache(cal["id"], None, "Adresse refusée : le calendrier doit être sur Internet, "
                                               "pas sur le réseau local.")
            return
        try:
            code, _ent, corps = self.sys.http_brut("GET", url, {"Accept": "text/calendar, text/plain"},
                                                   timeout=DELAI_FETCH, max_octets=MAX_ICS)
        except Exception:
            self._poser_cache(cal["id"], None, "Calendrier injoignable.")
            return
        if code == -1:
            self._poser_cache(cal["id"], None, "Calendrier trop volumineux.")
            return
        if code != 200 or not corps:
            # une redirection (3xx) ou une erreur : on ne suit jamais ailleurs
            self._poser_cache(cal["id"], None, "Calendrier indisponible (code %s)." % code)
            return
        try:
            evs = parse_ics(corps.decode("utf-8", "replace"))
        except Exception:
            self._poser_cache(cal["id"], None, "Calendrier illisible.")
            return
        self._poser_cache(cal["id"], evs, None)

    def _poser_cache(self, cid, evs, erreur):
        with self.lock:
            c = self.caches.get(cid) or {}
            if evs is not None:
                c["evs"] = evs
            c["maj"] = int(self.sys.now())
            c["erreur"] = erreur
            self.caches[cid] = c
            self._version += 1

    # --- construction de la vue -------------------------------------------------------------------
    def _tous_evenements(self):
        with self.lock:
            return [(cid, c.get("evs") or []) for cid, c in self.caches.items()]

    def vue(self):
        """Prochain événement, événements du jour, nombre d'événements à venir dans la fenêtre.
        1.0.49 (G3-03) : calculée au plus une fois par minute (l'instantané d'état la demande toutes les 2 s), et à
        nouveau dès qu'un calendrier change."""
        now = int(self.sys.now())
        cle = (now // 60, self._version)
        c = self._vue_cache
        if c is not None and c[0] == cle:
            return dict(c[1])
        v = self._calculer_vue(now)
        self._vue_cache = (cle, v)
        return dict(v)

    def _calculer_vue(self, now):
        lt = time.localtime(now)
        debut_jour = int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)))
        fin_jour = debut_jour + 86400
        fin_fenetre = debut_jour + FENETRE_JOURS * 86400
        occ = []
        for cid, evs in self._tous_evenements():
            for ev in evs:
                for e in occurrences(ev, debut_jour, fin_fenetre):
                    occ.append((e, ev))
        if self.locaux is not None:
            try:
                for e, titre in self.locaux(debut_jour, fin_fenetre)[:MAX_EVENEMENTS]:
                    occ.append((e, {"titre": _propre(titre, 120), "lieu": "", "debut": {"journee": False},
                                    "local": True}))
            except Exception:
                pass
        if self.locaux_journee is not None:
            try:
                for titre in self.locaux_journee(now)[:MAX_EVENEMENTS]:
                    occ.append((debut_jour, {"titre": _propre(titre, 120), "lieu": "", "debut": {"journee": True}, "local": True,
                                             "fete": True}))
            except Exception:
                pass
        occ.sort(key=lambda x: x[0])
        aujourdhui, prochain, suivants = [], None, 0
        for e, ev in occ:
            jd = ev["debut"].get("journee")
            if debut_jour <= e < fin_jour:
                aujourdhui.append({"debut": e, "heure": "" if jd else _hhmm(e), "titre": ev["titre"] or "(sans titre)",
                                   "lieu": ev["lieu"] or None, "journee_entiere": bool(jd),
                                   "local": bool(ev.get("local")), **({"fete": True} if ev.get("fete") else {})})
            elif e >= now:
                suivants += 1
            # prochain = première occurrence encore à venir (y compris aujourd'hui), non journée entière passée
            if prochain is None and not ev.get("fete"):        # 1.0.69 : un anniversaire ne cache pas le prochain rendez-vous
                fin_ev = e + 86400 if jd else e + 3600
                if fin_ev >= now:
                    prochain = {"titre": ev["titre"] or "(sans titre)", "debut": e, "lieu": ev["lieu"] or None,
                                "journee_entiere": bool(jd), "local": bool(ev.get("local")),
                                "bientot_min": max(0, (e - now) // 60) if not jd else None}
        return {"prochain": prochain, "aujourdhui": aujourdhui[:8], "jours_suivants_n": suivants}

    # --- alerte « bientôt » -----------------------------------------------------------------------
    def _verifier_alertes(self):
        seuil = self.alerte_min
        if not seuil:
            return
        v = self.vue()
        p = v.get("prochain")
        if not p or p.get("journee_entiere") or p.get("bientot_min") is None or p.get("local"):
            return
        if 0 < p["bientot_min"] <= seuil:
            cle = (p["titre"], p["debut"])
            if cle not in self._alertes_envoyees:
                self._alertes_envoyees.add(cle)
                self.hub.alerte("agenda", "info", "Bientôt (%d min) : %s à %s"
                                % (p["bientot_min"], p["titre"], _hhmm(p["debut"])))

    # --- statuts ----------------------------------------------------------------------------------
    def status(self):
        """Pour /api/etat (écran, lecture) : jamais les URL complètes des calendriers."""
        v = self.vue()
        with self.lock:
            erreurs = [c.get("erreur") for c in self.caches.values() if c.get("erreur")]
        v.update(actif=bool(self._calendriers()) or bool(v.get("aujourdhui")), erreur=erreurs[0] if erreurs else None)
        return v

    def status_complet(self, avec_url=False):
        """Pour la route /api/agenda (lecture) et les actions : liste des calendriers.
        1.0.49 : l'adresse complète d'un calendrier public iCloud vaut un mot de passe (qui l'a lit tout le
        calendrier) : seuls l'hôte et le nom sont rendus, l'adresse complète seulement avec `avec_url` (preuve forte)."""
        s = self.status()
        cals = []
        with self.lock:
            for c in self._calendriers():
                cache = self.caches.get(c["id"]) or {}
                cals.append({"id": c["id"], "nom": c.get("nom"), "hote": c.get("hote"),
                             "maj": cache.get("maj"), "erreur": cache.get("erreur"),
                             "evenements_n": len(cache.get("evs") or [])})
                if avec_url:
                    cals[-1]["url"] = c.get("url")
        s["calendriers"] = cals
        s["alerte_min"] = self.alerte_min
        return s

    # --- boucle -----------------------------------------------------------------------------------
    def start(self):
        if self.reel:
            threading.Thread(target=self._boucle, name="ydz-agenda", daemon=True).start()

    def intervalle(self):
        """Secondes entre deux relevés des calendriers : 30 min, ou 3 h en mode économie de données."""
        try:
            return INTERVALLE_ECO if self.hub.economie() else INTERVALLE_FETCH
        except Exception:
            return INTERVALLE_FETCH

    def _boucle(self):
        self.stop.wait(6)
        dernier = 0
        while not self.stop.is_set():
            try:
                now = self.sys.monotonic()
                if now - dernier >= self.intervalle() or dernier == 0:
                    dernier = now
                    for cal in self._calendriers():
                        if self.stop.is_set():
                            break
                        self._fetch_un(cal)
                self._verifier_alertes()
            except Exception:
                pass
            self.stop.wait(60)


# =====================================================================================================
# Rappels du jour
# =====================================================================================================
MAX_RAPPELS = 20
MAX_TEXTE = 120
RE_TEXTE_CTRL = re.compile(r"[\x00-\x1f\x7f]")


class Rappels:
    def __init__(self, hub):
        self.hub = hub
        self.state = hub.node.state
        self.sys = hub.sys

    def _liste(self):
        return list(self.state.get("rappels") or [])

    def status(self):
        return {"rappels": self._liste()}

    def _valider_texte(self, texte):
        if not isinstance(texte, str):
            raise ApiError(400, "Texte du rappel manquant.", "texte")
        t = _propre(RE_TEXTE_CTRL.sub("", texte).strip(), MAX_TEXTE + 1)
        if not t:
            raise ApiError(400, "Écris le rappel.", "texte")
        if len(t) > MAX_TEXTE:
            raise ApiError(400, "Rappel trop long (%d caractères au plus)." % MAX_TEXTE, "texte")
        return t

    def ajouter(self, texte):
        t = self._valider_texte(texte)
        l = self._liste()
        if len(l) >= MAX_RAPPELS:
            raise ApiError(409, "Trop de rappels (%d au plus) : coches-en ou retires-en." % MAX_RAPPELS, "trop")
        import secrets
        l.append({"id": secrets.token_hex(4), "texte": t, "fait": False, "cree": int(self.sys.now())})
        self.state.set("rappels", l)
        return self.status()

    def basculer(self, rid):
        l = self._liste()
        for r in l:
            if r["id"] == rid:
                r["fait"] = not r.get("fait")
                self.state.set("rappels", l)
                return self.status()
        raise ApiError(404, "Rappel inconnu.", "rappel")

    def retirer(self, rid):
        l = [r for r in self._liste() if r["id"] != rid]
        self.state.set("rappels", l)
        return self.status()

    def vider_faits(self):
        l = [r for r in self._liste() if not r.get("fait")]
        self.state.set("rappels", l)
        return self.status()


# =====================================================================================================
# Wi-Fi invités (QR code)
# =====================================================================================================
RE_SSID = re.compile(r"[^\x00-\x1f\x7f]{1,32}")
CARTE_S = 5 * 60                   # « Montrer la carte 5 minutes »
CARTE_ATTENTE_S = 10 * 60          # A68-07 : l'écran ne peut pas la montrer : elle attend, pas plus
RE_MDP_WIFI = re.compile(r"[\x20-\x7e]{8,63}")          # A68-08 : la règle WPA (ASCII imprimable)
CLE_NOTE = "wifi_invite_note"      # A68-09 : « a_lire » puis « vue » : ce qui a changé depuis la 1.0.18


class WifiInvite:
    """Carte Wi-Fi invités (1.0.68 ; avant : un QR code qui pouvait rester à l'écran, lu par tout appelant « lecture »).

    Le nom et le mot de passe d'un Wi-Fi à donner aux invités (pas forcément celui de la tour) sont posés avec le code de
    Justin et gardés dans l'état du démon (clé « wifi_invite » de /var/lib/ydz/etat.json : root, 0600). Le mot de passe n'en
    ressort que par UN chemin : `qr()`, servi au seul écran de la tour, pendant les 5 minutes que Justin ouvre avec une session
    PIN — dans la matrice du QR code (c'est ce qu'un téléphone lit) et, seulement s'il l'a coché, en clair. Ni status(), ni
    /api/etat, ni le journal, ni le diagnostic ne le portent ; la sauvegarde vers le PC est chiffrée."""

    def __init__(self, hub):
        self.hub = hub
        self.state = hub.node.state
        self.sys = hub.sys
        self.lock = threading.RLock()
        self._carte = None                # {"fin": monotone ou None (attend l'écran), "demande", "clair"} : volatile
        self._dire_migration()

    def _dire_migration(self):
        """A68-09 : un réseau enregistré par une version d'avant : une note à lire sur la page, une ligne au journal, une fois."""
        if self._complet(self._reglages()) and self.state.get(CLE_NOTE) not in ("a_lire", "vue"):
            self.state.set(CLE_NOTE, "a_lire")
            try:
                self.hub.activite.auto("Wi-Fi invités : le QR permanent n'existe plus, la carte se montre 5 minutes avec ton code",
                                       categorie="ecran")
            except Exception:                                # noqa: BLE001
                pass

    def note_vue(self):
        """« Compris » (session exigée par la route). Vrai si la note était à lire : une seule écriture, une seule ligne au journal."""
        with self.lock:
            if self.state.get(CLE_NOTE) != "a_lire":
                return False
            self.state.set(CLE_NOTE, "vue")
            return True

    def _reglages(self):
        r = self.state.get("wifi_invite")
        return dict(r) if isinstance(r, dict) else {}

    @staticmethod
    def _complet(r):
        return bool(r.get("ssid")) and (bool(r.get("mdp")) or r.get("securite") == "nopass")

    @property
    def defini(self):
        return self._complet(self._reglages())

    def regler(self, b):
        """{ssid, securite, mdp} : preuve forte exigée par la route. Un nom vide efface tout. Changer le réseau ferme la carte."""
        en_trop = set(b) - {"ssid", "securite", "mdp"}
        if en_trop or not b:
            raise ApiError(400, "Indique le réseau (ssid), la sécurité (securite) et le mot de passe (mdp).", "champ")
        with self.lock:
            r = {k: v for k, v in self._reglages().items() if k in ("ssid", "mdp", "securite")}
            if "securite" in b:
                if b["securite"] not in ("WPA", "nopass"):
                    raise ApiError(400, "Sécurité « WPA » (avec mot de passe) ou « nopass » (ouvert).", "securite")
                r["securite"] = b["securite"]
            r.setdefault("securite", "WPA")
            if "ssid" in b:
                v = b["ssid"]
                if v in (None, ""):
                    r = {}
                else:
                    if not isinstance(v, str) or not RE_SSID.fullmatch(v) or v != _propre(v, 32) or len(v.encode("utf-8")) > 32:
                        raise ApiError(400, "Nom de réseau (SSID) invalide (1 à 32 caractères).", "ssid")
                    if v != r.get("ssid") and not b.get("mdp"):
                        r.pop("mdp", None)            # un autre réseau : l'ancien mot de passe n'a plus rien à y faire
                    r["ssid"] = v
            if r and b.get("mdp") not in (None, ""):
                v = b["mdp"]
                if not isinstance(v, str) or not RE_MDP_WIFI.fullmatch(v):
                    raise ApiError(400, "Mot de passe Wi-Fi : de 8 à 63 caractères, sans accent ni émoji (c'est la règle du "
                                        "Wi-Fi).", "mdp")
                r["mdp"] = v
            if r.get("securite") == "nopass":
                r.pop("mdp", None)
            if r:
                if self.state.get(CLE_NOTE) is None:         # réseau saisi avec la nouvelle carte : rien à expliquer
                    self.state.set(CLE_NOTE, "vue")
                self.state.set("wifi_invite", r)
            else:
                self.state.delete("wifi_invite")
            self._carte = None
        return self.status()

    # --- la carte à l'écran -------------------------------------------------------------------------
    def montrer(self, clair):
        """« Montrer la carte 5 minutes » (session PIN exigée par la route)."""
        if not isinstance(clair, bool):
            raise ApiError(400, "« clair » doit valoir vrai ou faux.", "clair")
        with self.lock:
            if not self.defini:
                raise ApiError(409, "Renseigne d'abord le nom du réseau et le mot de passe.", "non_defini")
            self._carte = {"fin": None, "demande": self.sys.monotonic(), "clair": clair}
        return self.status()

    def raison(self):
        """Pourquoi la carte attend, pour la réponse au téléphone."""
        ev = self.hub.ecran_vivant
        return "absent" if not ev.present() else "alerte" if ev.critique else "veille" if self.hub.screen.asleep else "nuit"

    def _peut_se_montrer(self):
        ev = getattr(self.hub, "ecran_vivant", None)
        return ev is not None and ev.visible()

    def cacher(self):
        with self.lock:
            self._carte = None
        return self.status()

    def carte(self):
        """La carte demandée, ou None. Sa fenêtre part quand l'écran, présent, peut la montrer (A68-07) ; `fin` None : elle attend."""
        with self.lock:
            c, t = self._carte, self.sys.monotonic()
            if c is None:
                return None
            if c["fin"] is None and t - c["demande"] < CARTE_ATTENTE_S and self._peut_se_montrer() \
                    and self.hub.ecran_vivant.present():
                c["fin"] = t + CARTE_S
            if t >= (c["fin"] if c["fin"] is not None else c["demande"] + CARTE_ATTENTE_S):
                self._carte = None
            return dict(self._carte) if self._carte and self.defini else None

    def status(self):
        """Pour /api/etat et GET /api/wifi-invite : JAMAIS le mot de passe, JAMAIS le QR (il l'encode)."""
        r, c = self._reglages(), self.carte()
        return {"ssid": r.get("ssid"), "securite": r.get("securite", "WPA"), "defini": self._complet(r),
                "mdp_defini": bool(r.get("mdp")),
                "note": self.state.get(CLE_NOTE) == "a_lire",
                "carte": {"fin": int(round(self.sys.now() + c["fin"] - self.sys.monotonic())) if c["fin"] is not None else None,
                          "clair": c["clair"]} if c else None}

    def qr(self):
        """GET /api/wifi-invite/qr, pour l'écran de la tour seulement et pendant la fenêtre : la matrice (lignes de 0 et de 1)."""
        with self.lock:
            c, r = self.carte(), self._reglages()
            if c is not None and c["fin"] is None and self._peut_se_montrer():
                self._carte["fin"] = c["fin"] = self.sys.monotonic() + CARTE_S       # c'est l'écran qui demande : il est là
        if c is None or c["fin"] is None:
            raise ApiError(404, "La carte Wi-Fi n'est pas affichée.", "carte_fermee")
        try:
            m = qr.matrice(qr.charge_wifi(r["ssid"], r.get("mdp", ""), r.get("securite", "WPA")))
        except Exception:                                    # noqa: BLE001  A68-08 : trop long pour un QR (ancien réglage) : en texte
            m = []
        out = {"ssid": r["ssid"], "securite": r.get("securite", "WPA"),
               "matrice": ["".join("1" if x else "0" for x in ligne) for ligne in m]}
        if c["clair"] and r.get("mdp"):
            out["mdp"] = r["mdp"]
        return out

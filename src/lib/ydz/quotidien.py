"""Vie quotidienne (1.0.63) : rappels récurrents et rappels datés (« rendez-vous »), affichés sur l'écran de la tour.

Un rappel n'est QU'UN TEXTE affiché : jamais une commande, jamais une adresse, jamais rien d'exécuté. Comme le minuteur
(horloge.py), le démon garde l'heure et dit quand une carte apparaît ; l'interface dessine la carte (écran de la tour et
accueil) et, si on l'a demandé, joue une sonnerie courte synthétisée (Web Audio).

Un rappel :
  id          8 caractères hexadécimaux, tirés par le démon ;
  nom         nettoyé (ni contrôle, ni caractère invisible ou de balisage), 40 caractères gardés, refusé au-delà de 200 ;
  heure       « HH:MM », heure LOCALE de la tour ;
  icone       liste FERMÉE : poubelle, plante, courses, rendez-vous, sport, autre ;
  frequence   jour       chaque jour ;
              semaine    les jours choisis (« jours », au moins un) chaque semaine ;
              2semaines  les jours choisis une semaine sur deux ; la semaine (du lundi au dimanche) qui contient
                         « depart » (AAAA-MM-JJ) est une semaine « oui » (« jaune un mardi sur deux ») ;
              mois       le jour N du mois (« jour_mois », 1 à 31) ; un mois plus court : son dernier jour (le 31 -> le 30
                         avril, le 28 ou 29 février) ;
              date       une seule fois, le jour « date » (AAAA-MM-JJ, d'aujourd'hui à un an) : un « rendez-vous ». Il
                         s'ajoute aussi à l'agenda du jour (agenda.py : écran « Aujourd'hui », rapport du matin) ;
  annonce     visuel     une carte (écran de la tour, accueil) jusqu'à ce qu'on touche « Fait » ;
              son        la même carte, plus une sonnerie courte sur l'écran de la tour ;
  notifier    en plus, une notification téléphone (type « rappel », budget à part : 10 par heure) ;
  actif       interrupteur.

Bornes : 20 rappels au plus ; une carte par rappel (une nouvelle échéance remplace la carte d'avant).

Heure : une échéance est vue dans la boucle du hub (toutes les 2 s, calcul au plus une fois par minute). Après un arrêt du
démon, ou si l'horloge saute en avant : AU PLUS la dernière échéance manquée est montrée, et seulement si elle a moins de
12 heures ; les autres sont oubliées (une ligne au journal). Si l'horloge recule : rien ne se répète (« faits » garde la
dernière échéance vue de chaque rappel ; « modifie » est ramené au présent). Un rappel ne s'affiche jamais pour une heure
d'avant sa création ou sa modification.

Modes (modes.py) : la sonnerie courte ne joue qu'en mode Normal, et jamais la nuit (la carte attend le matin : l'écran de
la tour ne la montre qu'une fois la nuit finie). Vacances : rien ne sonne sur la tour, la notification téléphone part si
elle est cochée. Travail, Cinéma : sans sonnerie ; leurs notifications sont retenues comme les autres.

Anniversaires et dates qui reviennent (1.0.69) : le MÊME mécanisme, avec une fréquence de plus, « annee » : un prénom, un jour et
un mois, l'année de départ si on veut l'âge, une carte le jour même et, au choix, N jours avant. Une liste à part (40 au plus, clé
« anniversaires » de l'état : une version plus ancienne l'ignore sans l'effacer), publiée à part des rappels ; les cartes, « Fait »,
la sonnerie, la notification (décochée au départ), le rattrapage et les modes sont ceux d'un rappel. Le 29 février tombe le 28 les
années ordinaires, comme dans tableau.py.

Écritures sur la carte SD (clé « quotidien » de l'état) : à la création, la modification, la suppression, au déclenchement
et à « Fait » ; jamais une écriture par minute. Rien de cet état ne va à l'espace visiteurs (liste blanche de
visiteur.etat_public).
"""
import datetime as _dt
import re
import secrets
import threading
import time

from .core import ApiError
from .horloge import JOURS, RE_HEURE, RE_ID, RE_SALE, REMPLACE, cible_locale, entier, midi

CLE = "quotidien"
MAX_RAPPELS = 20
NOM_MAX = 40
NOM_BRUT_MAX = 200
ICONES = ("poubelle", "plante", "courses", "rendez-vous", "sport", "autre")
FREQUENCES = ("jour", "semaine", "2semaines", "mois", "date")
ANNONCES = ("visuel", "son")
RATTRAPAGE_S = 12 * 3600          # une échéance manquée de plus de 12 h n'est jamais montrée
SON_S = 20                        # la sonnerie courte : l'écran la joue dans les 20 s qui suivent l'échéance
DATE_MAX_JOURS = 366              # un rendez-vous : d'aujourd'hui à un an
PURGE_JOURS = 7                   # un rendez-vous passé (et sans carte) disparaît 7 jours après
DEBIT_MAX, DEBIT_FENETRE = 30, 60
RE_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
CLE_ANNIV = "anniversaires"       # 1.0.69
MAX_ANNIV = 40
GENRES_ANNIV = ("anniversaire", "date")   # « Léa » (l'âge) ; « Contrôle technique » (une date qui revient)
AVANCES = (0, 1, 2, 3, 7, 14)     # rappel N jours avant, en plus du jour même (0 : non)
ANNEE_MIN = 1900
JOURS_MOIS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
ACTIONS = {
    "regler": {"id", "nom", "heure", "icone", "frequence", "jours", "jour_mois", "date", "depart", "annonce", "notifier",
               "actif"},
    "supprimer": {"id"},
    "fait": {"id"},
    "anniversaire": {"id", "genre", "nom", "jour", "mois", "annee", "avance", "heure", "annonce", "notifier", "actif"},
}
LIBELLES_ICONES = {"poubelle": "Poubelle", "plante": "Plante", "courses": "Courses", "rendez-vous": "Rendez-vous",
                   "sport": "Sport", "autre": "Autre"}


def nettoyer_nom(v):
    """Comme horloge.nettoyer_nom, mais 40 caractères gardés."""
    t = RE_SALE.sub("", v).translate(REMPLACE)
    return " ".join(t.split())[:NOM_MAX].strip()


def lire_date(v):
    """« AAAA-MM-JJ » -> datetime.date, ou None (forme ou date impossible)."""
    if not isinstance(v, str) or not RE_DATE.fullmatch(v):
        return None
    try:
        return _dt.date(int(v[:4]), int(v[5:7]), int(v[8:10]))
    except ValueError:
        return None


def jour_local(t):
    return _dt.date(*time.localtime(t)[:3])


def dernier_du_mois(a, m):
    suivant = _dt.date(a + (m == 12), m % 12 + 1, 1)
    return (suivant - _dt.timedelta(days=1)).day


def fete_le(r, d):
    """1.0.69 : l'anniversaire `r` tombe-t-il le jour `d` ? (29 février : le 28 les années ordinaires)"""
    if (r["mois"], r["jour"]) == (2, 29) and dernier_du_mois(d.year, 2) == 28:
        return (d.month, d.day) == (2, 28)
    return (d.month, d.day) == (r["mois"], r["jour"])


def prochaine_fete(r, auj):
    """Le prochain jour (aujourd'hui compris) où tombe l'anniversaire `r`."""
    for a in (auj.year, auj.year + 1):
        d = _dt.date(a, r["mois"], min(r["jour"], dernier_du_mois(a, r["mois"])))
        if d >= auj:
            return d


def age_le(r, d):
    """« 30 ans » (ou depuis combien d'années), si l'année est connue."""
    return d.year - r["annee"] if r["annee"] and d.year > r["annee"] else None


def titre_fete(r, nom):
    return "Anniversaire : %s" % nom if r["genre"] == "anniversaire" and not nom.lower().startswith("anniversaire") else nom


def tombe_le(r, d):
    """Le rappel `r` a-t-il une échéance le jour `d` (datetime.date) ?"""
    f = r["frequence"]
    if f == "annee":                                      # le jour même, et `avance` jours avant
        return fete_le(r, d) or bool(r["avance"]) and fete_le(r, d + _dt.timedelta(days=r["avance"]))
    if f == "jour":
        return True
    if f == "date":
        return r["date"] == d.isoformat()
    if f == "mois":
        return d.day == min(r["jour_mois"], dernier_du_mois(d.year, d.month))
    if JOURS[d.weekday()] not in r["jours"]:
        return False
    if f == "semaine":
        return True
    dep = lire_date(r["depart"]) or d                     # 2semaines : parité des semaines depuis celle de « depart »
    lundi = d - _dt.timedelta(days=d.weekday())
    lundi0 = dep - _dt.timedelta(days=dep.weekday())
    return ((lundi - lundi0).days // 7) % 2 == 0


class Quotidien:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.lock = threading.RLock()
        self._debits = {}
        self._minute = None               # dernière minute (heure murale // 60) examinée par la boucle
        self._refus = 0                   # A63-11 : notifications de rappel refusées par le budget, pas encore au journal
        self._refus_journal = None        # horloge monotone de la dernière ligne au journal à ce sujet

    # =========================================================================================== état persisté
    def _propre(self, r, now):
        """Un rappel lu de l'état, revérifié ; None s'il est abîmé (l'entrée saute, rien ne casse)."""
        if not (isinstance(r, dict) and isinstance(r.get("id"), str) and RE_ID.fullmatch(r["id"])
                and isinstance(r.get("nom"), str) and len(r["nom"]) <= NOM_BRUT_MAX
                and isinstance(r.get("heure"), str) and RE_HEURE.fullmatch(r["heure"])
                and r.get("icone") in ICONES and r.get("frequence") in FREQUENCES and r.get("annonce") in ANNONCES
                and isinstance(r.get("notifier"), bool) and isinstance(r.get("actif"), bool)
                and isinstance(r.get("jours"), list) and all(isinstance(j, str) and j in JOURS for j in r["jours"])):
            return None
        f = r["frequence"]
        jours = [j for j in JOURS if j in r["jours"]]
        if f in ("semaine", "2semaines") and not jours:
            return None
        jm = r.get("jour_mois") if entier(r.get("jour_mois"), 1, 31) else None
        if f == "mois" and jm is None:
            return None
        date = r.get("date") if lire_date(r.get("date")) else None
        if f == "date" and date is None:
            return None
        depart = r.get("depart") if lire_date(r.get("depart")) else None
        if f == "2semaines" and depart is None:
            return None
        return {"id": r["id"], "nom": nettoyer_nom(r["nom"]), "heure": r["heure"], "icone": r["icone"], "frequence": f,
                "jours": jours if f in ("semaine", "2semaines") else [], "jour_mois": jm if f == "mois" else None,
                "date": date if f == "date" else None, "depart": depart if f == "2semaines" else None,
                "annonce": r["annonce"], "notifier": r["notifier"], "actif": r["actif"],
                "modifie": min(r["modifie"], int(now)) if entier(r.get("modifie"), 0, 2 ** 40) else 0}

    @staticmethod
    def _anniv(i, genre, nom, jour, mois, annee, avance, heure, annonce, notifier, actif, modifie):
        """Un anniversaire : la même forme qu'un rappel, plus sa date."""
        return {"id": i, "nom": nom, "heure": heure, "icone": "anniversaire", "frequence": "annee", "jours": [], "jour_mois": None,
                "date": None, "depart": None, "annonce": annonce, "notifier": notifier, "actif": actif, "modifie": modifie,
                "genre": genre, "jour": jour, "mois": mois, "annee": annee, "avance": avance}

    def _propre_anniv(self, r, now):
        """Un anniversaire lu de l'état, revérifié ; None s'il est abîmé."""
        try:
            if not (RE_ID.fullmatch(r["id"]) and r["genre"] in GENRES_ANNIV and isinstance(r["nom"], str) and len(r["nom"]) <= NOM_BRUT_MAX
                    and nettoyer_nom(r["nom"]) and entier(r["mois"], 1, 12) and entier(r["jour"], 1, JOURS_MOIS[r["mois"] - 1])
                    and (r["annee"] is None or entier(r["annee"], ANNEE_MIN, 9999)) and type(r["avance"]) is int
                    and r["avance"] in AVANCES and RE_HEURE.fullmatch(r["heure"]) and r["annonce"] in ANNONCES
                    and isinstance(r["notifier"], bool) and isinstance(r["actif"], bool)):
                return None
        except (KeyError, TypeError):
            return None
        return self._anniv(r["id"], r["genre"], nettoyer_nom(r["nom"]), r["jour"], r["mois"], r["annee"], r["avance"], r["heure"],
                           r["annonce"], r["notifier"], r["actif"],
                           min(r["modifie"], int(now)) if entier(r.get("modifie"), 0, 2 ** 40) else 0)

    def _lire(self):
        now = self.sys.now()
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        rappels, corrige = [], False
        for r in d.get("rappels") if isinstance(d.get("rappels"), list) else []:
            x = self._propre(r, now)
            if x is not None and len(rappels) < MAX_RAPPELS and all(y["id"] != x["id"] for y in rappels):
                rappels.append(x)
                corrige = corrige or (entier(r.get("modifie"), 0, 2 ** 40) and r["modifie"] > now)
        an = self.state.get(CLE_ANNIV)                          # 1.0.69
        n = 0
        for r in an.get("liste") if isinstance(an, dict) and isinstance(an.get("liste"), list) else []:
            x = self._propre_anniv(r, now)
            if x is not None and n < MAX_ANNIV and all(y["id"] != x["id"] for y in rappels):
                rappels.append(x)
                n += 1
                corrige = corrige or (entier(r.get("modifie"), 0, 2 ** 40) and r["modifie"] > now)
        ids = {r["id"] for r in rappels}
        faits = {k: v for k, v in (d.get("faits") if isinstance(d.get("faits"), dict) else {}).items()
                 if k in ids and isinstance(v, str) and len(v) <= 16}
        # A63-04 : une échéance « déjà vue » dans le futur (horloge un instant en avance) rendrait le rappel muet jusqu'à
        # cette fausse date : ramenée au présent (réécrite une fois par la boucle)
        present = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
        for k, v in list(faits.items()):
            if v > present:
                faits[k] = present
                corrige = True
        cartes = []
        for c in d.get("cartes") if isinstance(d.get("cartes"), list) else []:
            if isinstance(c, dict) and c.get("id") in ids and entier(c.get("depuis"), 0, 2 ** 40) \
                    and isinstance(c.get("son"), bool) and isinstance(c.get("cle"), str) and len(c["cle"]) <= 16 \
                    and all(x["id"] != c["id"] for x in cartes):
                cartes.append({"id": c["id"], "depuis": min(c["depuis"], int(now)), "son": c["son"], "cle": c["cle"]})
        return {"rappels": rappels, "faits": faits, "cartes": cartes, "corrige": corrige}

    def _ecrire(self, d):
        v = {"rappels": [dict(r, jours=list(r["jours"])) for r in d["rappels"] if r["frequence"] != "annee"],
             "faits": dict(d["faits"]), "cartes": [dict(c) for c in d["cartes"]]}
        an = {"liste": [{k: r[k] for k in ("id", "genre", "nom", "jour", "mois", "annee", "avance", "heure", "annonce", "notifier", "actif",
                                           "modifie")} for r in d["rappels"] if r["frequence"] == "annee"]}
        if an["liste"] or self.state.get(CLE_ANNIV) is not None:
            self.state.set_plusieurs({CLE: v, CLE_ANNIV: an})   # une seule écriture
        else:
            self.state.set(CLE, v)
        try:                                   # l'agenda du jour (rendez-vous) se recalcule tout de suite
            self.hub.agenda._version += 1
        except Exception:
            pass

    def _nouvel_id(self, d):
        pris = {r["id"] for r in d["rappels"]}
        while True:
            i = secrets.token_hex(4)
            if i not in pris:
                return i

    # =========================================================================================== heures
    def prochain(self, r, now=None):
        """Prochaine échéance (epoch) d'un rappel actif, dans les 62 jours ; None sinon."""
        if not r["actif"]:
            return None
        now = self.sys.now() if now is None else now
        for k in range(0, 63):
            m = midi(now, k)
            d = jour_local(m)
            if not tombe_le(r, d):
                continue
            c = cible_locale(m, r["heure"])
            if c <= now or c <= r["modifie"]:
                continue
            return int(c)
        return None

    def rendez_vous(self, debut, fin):
        """Pour agenda.py : les rendez-vous (rappels datés actifs) entre deux instants -> [(epoch, nom)]."""
        out = []
        with self.lock:
            d = self._lire()
        for r in d["rappels"]:
            if r["frequence"] != "date" or not r["actif"]:
                continue
            j = lire_date(r["date"])
            c = cible_locale(time.mktime((j.year, j.month, j.day, 12, 0, 0, 0, 0, -1)), r["heure"])
            if debut <= c < fin:
                out.append((int(c), r["nom"] or "Rendez-vous"))
        return sorted(out)

    def anniversaires_du_jour(self, t):
        """1.0.69, pour agenda.py : ce qui tombe le jour local de l'instant t -> [« Anniversaire : Léa (30 ans) »]."""
        j = jour_local(t)
        with self.lock:
            d = self._lire()
        out = []
        for r in d["rappels"]:
            if r["frequence"] == "annee" and r["actif"] and fete_le(r, j):
                a = age_le(r, j)
                out.append("%s%s" % (titre_fete(r, r["nom"]), " (%d an%s)" % (a, "s" * (a > 1)) if a else ""))
        return out

    # =========================================================================================== contexte
    def _mode(self):
        try:
            return self.hub.modes.actif()
        except Exception:
            return "normal"

    def _de_nuit(self):
        try:
            return bool(self.hub.maison.nuit()["en_cours"])
        except Exception:
            return False

    def muet(self):
        """Pourquoi la sonnerie courte ne jouerait pas maintenant (texte), ou None."""
        m = self._mode()
        if m != "normal":
            from .modes import NOMS
            return "mode %s" % NOMS.get(m, m)
        if self._de_nuit():
            return "nuit"
        return None

    def son_en_cours(self):
        """Une carte qui sonne en ce moment (horloge.status : l'écran de la tour en veille se réveille pour elle)."""
        now = self.sys.now()
        with self.lock:
            return any(c["son"] and 0 <= now - c["depuis"] < SON_S for c in self._lire()["cartes"])

    # =========================================================================================== état publié
    def dates(self):
        """1.0.69 : les anniversaires et dates qui reviennent, du plus proche au plus lointain."""
        jour = jour_local(self.sys.now())
        with self.lock:
            l = [r for r in self._lire()["rappels"] if r["frequence"] == "annee"]
        out = []
        for r in l:
            fete = prochaine_fete(r, jour)
            out.append(dict({k: r[k] for k in ("id", "genre", "nom", "jour", "mois", "annee", "avance", "heure", "annonce", "notifier",
                                               "actif")}, prochain=fete.isoformat(), jours=(fete - jour).days, age=age_le(r, fete)))
        return sorted(out, key=lambda x: (x["jours"], x["nom"]))

    def status(self, complet=True):
        """`complet` faux : l'état envoyé toutes les 2 s (A69-13), sans les dates."""
        now = self.sys.now()
        with self.lock:
            d = self._lire()
        par_id = {r["id"]: r for r in d["rappels"]}
        nuit = self._de_nuit()
        cartes = []
        for c in sorted(d["cartes"], key=lambda x: -x["depuis"]):
            r = par_id[c["id"]]
            cartes.append({"id": c["id"], "nom": r["nom"], "icone": r["icone"], "heure": r["heure"], "depuis": c["depuis"],
                           "son": c["son"] and now - c["depuis"] < SON_S, "date": r["date"]})
        jour = jour_local(now)
        for c in cartes:                                       # 1.0.69 : « aujourd'hui », « dans 3 jours », recalculé à la lecture
            r = par_id[c["id"]]
            if r["frequence"] == "annee":
                fete = self._fete_de_la_carte(r, next(x["cle"] for x in d["cartes"] if x["id"] == c["id"]), jour)
                c["anniversaire"] = {"genre": r["genre"], "jours": (fete - jour).days, "age": age_le(r, fete)}
        auj = jour.isoformat()
        plus = {"anniversaires": self.dates()} if complet else {}
        return dict(plus, **{
                "rappels": [{"id": r["id"], "nom": r["nom"], "heure": r["heure"], "icone": r["icone"],
                             "frequence": r["frequence"], "jours": list(r["jours"]), "jour_mois": r["jour_mois"],
                             "date": r["date"], "depart": r["depart"], "annonce": r["annonce"], "notifier": r["notifier"],
                             "actif": r["actif"], "prochain": self.prochain(r, now),
                             "passe": r["frequence"] == "date" and (r["id"] in d["faits"] or r["date"] < auj)}
                            for r in d["rappels"] if r["frequence"] != "annee"],
                "cartes": cartes, "attente_matin": nuit and bool(cartes), "muet": self.muet(), "heure": int(now),
                "bornes": {"rappels": MAX_RAPPELS, "nom": NOM_MAX, "rattrapage_h": RATTRAPAGE_S // 3600,
                           "date_jours": DATE_MAX_JOURS}})

    @staticmethod
    def _fete_de_la_carte(r, cle, jour):
        """Le jour de fête dont parle une carte (« cle » : le jour où elle est apparue) : ce jour-là, ou `avance` jours après."""
        d = lire_date(cle[:10]) or jour
        return d if fete_le(r, d) else d + _dt.timedelta(days=r["avance"])

    # =========================================================================================== la route
    def _debit(self, client):
        if client is None:
            return
        t = self.sys.monotonic()
        for k in [k for k, v in self._debits.items() if not v or t - v[-1] >= DEBIT_FENETRE]:
            del self._debits[k]
        l = self._debits.setdefault(str(client)[:64], [])
        l[:] = [x for x in l if t - x < DEBIT_FENETRE]
        if len(l) >= DEBIT_MAX:
            raise ApiError(429, "Trop de réglages d'un coup sur les rappels : attends une minute.", "trop_vite")
        if len(self._debits) > 64:
            del self._debits[min(self._debits, key=lambda k: self._debits[k][-1] if self._debits[k] else 0)]
        l.append(t)

    def agir(self, b, client=None):
        """POST /api/quotidien. Corps décodé (dict). Lève ApiError(400/404/409/429). Renvoie l'état."""
        if not isinstance(b, dict):
            raise ApiError(400, "Corps invalide.", "champ")
        action = b.get("action")
        if not isinstance(action, str) or action not in ACTIONS:
            raise ApiError(400, "Action inconnue (regler, anniversaire, supprimer, fait).", "action")
        en_trop = set(b) - {"action"} - ACTIONS[action]
        if en_trop:
            raise ApiError(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
        now = self.sys.now()
        with self.lock:
            self._debit(client)
            d = self._lire()
            if action == "regler":
                self._regler(d, b, now)
            elif action == "anniversaire":
                self._regler_anniv(d, b, now)
            else:
                i = b.get("id")
                if not isinstance(i, str) or not RE_ID.fullmatch(i):
                    raise ApiError(400, "« id » invalide.", "id")
                if action == "supprimer":
                    if not any(r["id"] == i for r in d["rappels"]):
                        raise ApiError(404, "Ce rappel n'existe pas.", "inconnu_id")
                    d["rappels"] = [r for r in d["rappels"] if r["id"] != i]
                    d["faits"].pop(i, None)
                    d["cartes"] = [c for c in d["cartes"] if c["id"] != i]
                else:                                            # fait : la carte disparaît (aucune autre trace)
                    if not any(c["id"] == i for c in d["cartes"]):
                        raise ApiError(404, "Cette carte n'est plus affichée.", "inconnu_id")
                    d["cartes"] = [c for c in d["cartes"] if c["id"] != i]
                self._ecrire(d)
        if action == "fait":
            self._compter("rappels_faits", 1)
        return self.status()

    def _compter(self, cle, n):
        """1.0.64 : rapport de la semaine (rappels affichés, faits, manqués). Des nombres seulement, jamais un nom."""
        if not n:
            return
        try:
            self.hub.rapport.compter(cle, n)
        except Exception:                                # noqa: BLE001
            pass

    def _regler(self, d, b, now):
        """Sans « id » : crée (nom, heure et fréquence requis). Avec : modifie les seuls champs donnés."""
        if "heure" in b and not (isinstance(b["heure"], str) and RE_HEURE.fullmatch(b["heure"])):
            raise ApiError(400, "« heure » : de la forme 07:30.", "heure")
        if "icone" in b and b["icone"] not in ICONES:
            raise ApiError(400, "« icone » : %s." % ", ".join(ICONES), "icone")
        if "frequence" in b and b["frequence"] not in FREQUENCES:
            raise ApiError(400, "« frequence » : jour, semaine, 2semaines, mois ou date.", "frequence")
        if "annonce" in b and b["annonce"] not in ANNONCES:
            raise ApiError(400, "« annonce » : visuel ou son.", "annonce")
        for k in ("notifier", "actif"):
            if k in b and not isinstance(b[k], bool):
                raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
        if "jours" in b:
            j = b["jours"]
            if not isinstance(j, list) or len(j) > 7 or any(not isinstance(x, str) or x not in JOURS for x in j) \
                    or len(set(j)) != len(j):
                raise ApiError(400, "« jours » : une liste parmi lun, mar, mer, jeu, ven, sam, dim.", "jours")
        if "jour_mois" in b and b["jour_mois"] is not None and not entier(b["jour_mois"], 1, 31):
            raise ApiError(400, "« jour_mois » : un entier de 1 à 31.", "jour_mois")
        auj = jour_local(now)
        for k in ("date", "depart"):
            if k in b and b[k] is not None and lire_date(b[k]) is None:
                raise ApiError(400, "« %s » : une date de la forme 2027-01-31." % k, k)
        if "nom" in b:
            if not isinstance(b["nom"], str) or len(b["nom"]) > NOM_BRUT_MAX:
                raise ApiError(400, "« nom » : un texte de %d caractères au plus." % NOM_MAX, "nom")
            nom = nettoyer_nom(b["nom"])
            if not nom:
                raise ApiError(400, "Donne un nom au rappel (« Poubelle jaune », « Arroser les plantes »…).", "nom")
        if "id" in b:
            i = b["id"]
            if not isinstance(i, str) or not RE_ID.fullmatch(i):
                raise ApiError(400, "« id » invalide.", "id")
            r = next((x for x in d["rappels"] if x["id"] == i and x["frequence"] != "annee"), None)
            if r is None:
                raise ApiError(404, "Ce rappel n'existe pas.", "inconnu_id")
            avant = dict(r, jours=list(r["jours"]))
        else:
            for k in ("nom", "heure", "frequence"):
                if k not in b:
                    raise ApiError(400, "Indique « %s »." % k, k)
            if sum(x["frequence"] != "annee" for x in d["rappels"]) >= MAX_RAPPELS:
                raise ApiError(409, "Déjà %d rappels : supprime-en un d'abord." % MAX_RAPPELS, "plein")
            r = {"id": self._nouvel_id(d), "nom": "", "heure": "08:00", "icone": "autre", "frequence": "jour",
                 "jours": [], "jour_mois": None, "date": None, "depart": None, "annonce": "visuel", "notifier": False,
                 "actif": True, "modifie": 0}
            avant = None
        for k in ("heure", "icone", "frequence", "annonce", "notifier", "actif", "jour_mois", "date", "depart"):
            if k in b:
                r[k] = b[k]
        if "nom" in b:
            r["nom"] = nom
        if "jours" in b:
            r["jours"] = [x for x in JOURS if x in b["jours"]]
        f = r["frequence"]
        # cohérence de la fréquence (et nettoyage des champs qui ne la concernent pas)
        if f in ("semaine", "2semaines"):
            if not r["jours"]:
                raise ApiError(400, "Choisis au moins un jour de la semaine.", "jours")
        else:
            r["jours"] = []
        if f == "mois":
            if r["jour_mois"] is None:
                raise ApiError(400, "Indique le jour du mois (1 à 31).", "jour_mois")
        else:
            r["jour_mois"] = None
        if f == "date":
            j = lire_date(r["date"])
            if j is None:
                raise ApiError(400, "Indique la date du rendez-vous.", "date")
            if (avant is None or "date" in b) and not auj <= j <= auj + _dt.timedelta(days=DATE_MAX_JOURS):
                raise ApiError(400, "Date : d'aujourd'hui à dans un an.", "date")
        else:
            r["date"] = None
        if f == "2semaines":
            if r["depart"] is None:                      # par défaut : la semaine qui vient (cette semaine comprise)
                r["depart"] = auj.isoformat()
            dep = lire_date(r["depart"])
            if abs((dep - auj).days) > DATE_MAX_JOURS:
                raise ApiError(400, "« depart » : à moins d'un an d'aujourd'hui.", "depart")
        else:
            r["depart"] = None
        if avant is not None and r == avant:
            return                                       # rien ne change : aucune écriture
        # comme un réveil : jamais d'échéance pour une heure déjà passée au moment du réglage
        if avant is None or any(r[k] != avant[k] for k in ("heure", "frequence", "jours", "jour_mois", "date", "depart",
                                                           "actif")):
            r["modifie"] = int(now)
        if avant is None:
            d["rappels"].append(r)
        self._ecrire(d)

    def _regler_anniv(self, d, b, now):
        """1.0.69. Sans « id » : crée (nom, jour et mois requis). Avec : modifie les seuls champs donnés."""
        if "id" in b:
            if not isinstance(b["id"], str) or not RE_ID.fullmatch(b["id"]):
                raise ApiError(400, "« id » invalide.", "id")
            r = next((x for x in d["rappels"] if x["id"] == b["id"] and x["frequence"] == "annee"), None)
            if r is None:
                raise ApiError(404, "Cette date n'existe plus.", "inconnu_id")
        else:
            for k in ("nom", "jour", "mois"):
                if k not in b:
                    raise ApiError(400, "Indique « %s »." % k, k)
            if sum(x["frequence"] == "annee" for x in d["rappels"]) >= MAX_ANNIV:
                raise ApiError(409, "Déjà %d dates : supprime-en une d'abord." % MAX_ANNIV, "plein")
            r = None
        n = dict(r) if r else self._anniv(self._nouvel_id(d), "anniversaire", "", 1, 1, None, 0, "09:00", "visuel", False, True, 0)
        n.update({k: b[k] for k in b if k not in ("action", "id")})
        if n["genre"] not in GENRES_ANNIV:
            raise ApiError(400, "« genre » : anniversaire ou date.", "genre")
        if not isinstance(n["nom"], str) or len(n["nom"]) > NOM_BRUT_MAX or not nettoyer_nom(n["nom"]):
            raise ApiError(400, "Donne un prénom ou un nom (%d caractères au plus)." % NOM_MAX, "nom")
        n["nom"] = nettoyer_nom(n["nom"])
        if not entier(n["mois"], 1, 12):
            raise ApiError(400, "« mois » : de 1 à 12.", "mois")
        if not entier(n["jour"], 1, JOURS_MOIS[n["mois"] - 1]):
            raise ApiError(400, "Ce jour n'existe pas dans ce mois.", "jour")
        auj = jour_local(now)
        if n["annee"] is not None:
            if not entier(n["annee"], ANNEE_MIN, auj.year):
                raise ApiError(400, "« annee » : de %d à %d, ou rien." % (ANNEE_MIN, auj.year), "annee")
            if (n["mois"], n["jour"]) == (2, 29) and dernier_du_mois(n["annee"], 2) == 28:
                raise ApiError(400, "Il n'y a pas eu de 29 février cette année-là.", "annee")
            if (n["annee"], n["mois"], n["jour"]) > (auj.year, auj.month, auj.day):
                raise ApiError(400, "Cette date est dans le futur.", "annee")
        if type(n["avance"]) is not int or n["avance"] not in AVANCES:
            raise ApiError(400, "« avance » : %s jours." % ", ".join(map(str, AVANCES)), "avance")
        if not isinstance(n["heure"], str) or not RE_HEURE.fullmatch(n["heure"]):
            raise ApiError(400, "« heure » : de la forme 09:00.", "heure")
        if n["annonce"] not in ANNONCES:
            raise ApiError(400, "« annonce » : visuel ou son.", "annonce")
        for k in ("notifier", "actif"):
            if not isinstance(n[k], bool):
                raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
        if n == r:
            return                                       # rien ne change : aucune écriture
        if r is None or any(n[k] != r[k] for k in ("jour", "mois", "avance", "heure", "actif")):
            n["modifie"] = int(now)                      # jamais de carte pour une heure déjà passée au moment du réglage
        if r is None:
            d["rappels"].append(n)
        else:
            d["rappels"] = [n if x is r else x for x in d["rappels"]]
        self._ecrire(d)

    # =========================================================================================== boucle
    def tick(self):
        """Boucle du hub (toutes les 2 s) ; le calcul ne se fait qu'une fois par minute. Ne lève jamais."""
        try:
            self._tick()
        except Exception:                                # noqa: BLE001
            pass

    def _tick(self, force=False):
        now = self.sys.now()
        minute = int(now // 60)
        if not force and minute == self._minute:
            return
        self._minute = minute
        nouvelles, oubliees, remplacees = [], 0, 0
        with self.lock:
            d = self._lire()
            change = d["corrige"]
            son_permis = self.muet() is None
            auj = jour_local(now)
            for r in d["rappels"]:
                if not r["actif"]:
                    continue
                meilleure = None
                for k in (1, 0):                          # hier (23:59 vu à 00:01), puis aujourd'hui
                    m = midi(now, -k)
                    j = jour_local(m)
                    if not tombe_le(r, j):
                        continue
                    c = cible_locale(m, r["heure"])
                    if c > now or c <= r["modifie"]:
                        continue
                    cle = "%s %s" % (j.isoformat(), r["heure"])
                    if d["faits"].get(r["id"], "") >= cle:
                        continue
                    meilleure = (c, cle)                  # la plus récente gagne : jamais de rafale
                if meilleure is None:
                    continue
                c, cle = meilleure
                d["faits"][r["id"]] = cle
                change = True
                if now - c >= RATTRAPAGE_S:
                    oubliees += 1
                    continue
                son = r["annonce"] == "son" and son_permis and now - c < SON_S
                if any(x["id"] == r["id"] for x in d["cartes"]) and r["frequence"] != "annee":
                    remplacees += 1                       # 1.0.64 : la carte d'avant n'a jamais eu « Fait » : manquée
                d["cartes"] = [x for x in d["cartes"] if x["id"] != r["id"]]
                d["cartes"].append({"id": r["id"], "depuis": int(now), "son": son, "cle": cle})
                nouvelles.append((r, son))
            # ménage : un rendez-vous passé depuis 7 jours, sans carte, disparaît
            garde = []
            for r in d["rappels"]:
                if r["frequence"] == "date" and (auj - lire_date(r["date"])).days > PURGE_JOURS \
                        and not any(c["id"] == r["id"] for c in d["cartes"]):
                    change = True
                    d["faits"].pop(r["id"], None)
                    continue
                garde.append(r)
            d["rappels"] = garde
            if change:
                self._ecrire(d)                           # au déclenchement seulement
        if oubliees:
            try:
                self.hub.activite.auto("Rappel manqué depuis plus de 12 h (tour arrêtée ou horloge changée) : "
                                       "il n'est pas affiché", ok=False, categorie="rappel", niveau="warn")
            except Exception:
                pass
        self._compter("rappels_affiches", len(nouvelles))
        # A64-12 : « manqués » = des cartes AFFICHÉES et jamais faites (remplacées). Un rappel jamais affiché (tour éteinte
        # plus de 12 h) n'y entre pas : les trois nombres parlent des mêmes cartes. Il reste écrit au journal d'activité.
        self._compter("rappels_manques", remplacees)
        for r, son in nouvelles:
            self._annoncer(r, now, son)
        self._notifier([r for r, _ in nouvelles if r["notifier"]], now)
        if nouvelles:
            try:
                n = self.hub.node
                if n.events.listeners:
                    n.events.publish("etat", self.hub.snapshot(n.status()))
            except Exception:
                pass

    def _annoncer(self, r, now, son=False):
        """Journal à libellé fixe (le nom n'y entre pas) ; notification seulement si cochée, le nom dans le texte ENVOYÉ
        seulement, passé par agents.texte_alerte (ni lien, ni balisage, ni mention). Une carte qui sonne (jamais la nuit)
        rallume le rétroéclairage, comme un appui."""
        if son:
            try:
                self.hub.screen.activity()
            except Exception:
                pass
        if not r["notifier"]:
            try:
                self.hub.activite.auto("Rappel affiché", categorie="rappel")
            except Exception:
                pass

    @staticmethod
    def _nom_envoye(r, nom, now):
        """Le nom dans une notification ; pour un anniversaire : « Anniversaire : Léa, dans 3 jours, 30 ans »."""
        if r["frequence"] != "annee":
            return nom
        j = jour_local(now)
        fete = prochaine_fete(r, j)
        n, a = (fete - j).days, age_le(r, fete)
        if n > r["avance"]:                              # vue après minuit : la fête était hier
            return titre_fete(r, nom)
        return titre_fete(r, nom) + "%s%s" % (", aujourd'hui" if n == 0 else ", demain" if n == 1 else ", dans %d jours" % n,
                         ", %d an%s" % (a, "s" * (a > 1)) if a else "")

    def _notifier(self, l, now):
        """A63-11 : UNE notification pour tous les rappels de la même minute (« 3 rappels : … », noms nettoyés par
        agents.texte_alerte, bornée). Refusée par le budget (10 par heure) : comptée, et une ligne au journal par heure
        au plus avec le compte (une notification retenue par Cinéma ou Travail n'est pas un refus)."""
        if not l:
            return
        try:
            from .agents import texte_alerte
            noms = [self._nom_envoye(r, texte_alerte(r["nom"], 40) or "Rappel", now) for r in l]
            texte = "Rappel : %s" % noms[0] if len(noms) == 1 else "%d rappels : %s" % (len(noms), ", ".join(noms))
            if len(texte) > 300:
                texte = texte[:299].rstrip() + "…"
            ok = self.hub.alerte("rappel", "info", "Rappel" if len(l) == 1 else "Rappels", ui=False, texte_envoi=texte,
                                 cle_limite=("rappel", int(now) // 60))
        except Exception:
            return
        if ok or self._mode() in ("cinema", "travail"):
            return
        self._refus += len(l)
        t = self.sys.monotonic()
        if self._refus_journal is None or t - self._refus_journal >= 3600:
            try:
                self.hub.activite.auto("Notifications de rappel refusées (plus de 10 en une heure) : %d" % self._refus,
                                       ok=False, categorie="rappel", niveau="warn")
            except Exception:
                pass
            self._refus_journal, self._refus = t, 0

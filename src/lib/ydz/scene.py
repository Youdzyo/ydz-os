"""La scène, le jeu et la progression (1.0.72) : le chat, les décors, les records, les missions à échéance, le niveau de la tour, le
bulletin des agents, le récap de l'année.

Tout est du confort : rien ici ne lance de commande, ne parle au réseau ni ne notifie tant qu'on ne l'a pas demandé.

  Le chat         affection de 0 à 100. Une caresse +1 (4 par jour comptent), une gamelle +3 (2 par jour, 4 h entre deux), un jour sans
                  alerte critique +1 ; chaque jour qui passe -2. Le plus haut atteint est gardé : ce qu'il a débloqué reste débloqué. La
                  valeur du moment est CALCULÉE à la lecture (aucune écriture pour la faire descendre).
  Décors          « auto » (la date), « eteint », ou un décor choisi (liste fermée). C'est la page qui les dessine, à sa date.
  Records         2048, paires, morpion : bornés, et refusés s'ils sont impossibles (voir `plausible`). Un record n'est écrit que s'il bat
                  l'ancien. Un joueur décidé peut encore mentir : c'est un jeu, il n'y a rien à y gagner.
  Échéances       une mission notée avec une date limite ; l'équipe d'agents peut la faire (mission d'équipe de la 1.0.48) ou on la
                  coche. Rappel la veille à 18 h et le jour même à 9 h : type « echeance », ÉTEINT par défaut.
  Progression     points et séries calculés à partir du journal des alertes et des cumuls du mois (rapport.py) : aucun relevé de plus.
                  Rien n'enlève de points. Un mois fini est replié en un nombre, puisque rapport.py n'en garde que 13.
  Bulletin        fabriqué à la lecture, à partir de phrases toutes faites. L'édition du jour paraît à 19 h.

FICHIER : quelques Ko, écrit de façon atomique (sys.write), 0600. Un réglage, une gamelle, un record ou une échéance s'écrivent tout de
suite ; les caresses attendent (une écriture toutes les 10 minutes au plus, et à l'arrêt). Au repos : aucune écriture, sauf un mois à
replier (une fois par mois au plus). Relu champ par champ : ce qui est abîmé reprend sa valeur de départ.
"""
import datetime as _dt
import json
import re
import secrets
import threading
import time

from . import rapport as R
from .agents import MISSION_RESULTAT_MAX, nettoyer, nettoyer_lignes, texte_alerte
from .core import ApiError
from .ecran_vivant import Debit, champs, nettoyer_texte
from .horloge import entier

FICHIER = "/var/lib/ydz/scene.json"
LU_MAX = 200_000
MINUTE_CACHE_S = 60
CARESSES_ECRITURE_S = 600
RE_ID = re.compile(r"[0-9a-f]{8}")
RE_JOUR = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
RE_MOIS = re.compile(r"[0-9]{4}-[0-9]{2}")

# --- le chat : (nom, affection à atteindre). L'ordre est celui de l'interface.
CARESSES_JOUR, CARESSE_PTS = 4, 1
GAMELLES_JOUR, GAMELLE_PTS, GAMELLE_ECART_S = 2, 3, 4 * 3600
ACCESSOIRES = {"grelot": 10, "noeud": 20, "bandana": 30, "bonnet": 45, "chapeau": 60, "couronne": 80}
PANIERS = {"bleu": 15, "etoiles": 40, "royal": 70}
PALIERS = (0, 20, 40, 60, 80)

DECORS = ("auto", "eteint", "hiver", "printemps", "ete", "automne", "halloween", "noel", "nouvel-an", "anniversaire")
MACHINE = "/etc/machine-id"           # créé au premier démarrage du système : sa date est celle de l'installation

# --- mini-jeux
JEUX = ("2048", "paires", "morpion")
PAIRES = (6, 8, 10)
NIVEAUX_MORPION = ("facile", "normal")

# --- échéances
ECHEANCES_MAX = 20
TACHE_MAX = 160
ECHEANCE_JOURS_MAX = 366
FAITES_JOURS = 30                     # une mission faite reste visible 30 jours
RAPPELS = (("v", 18), ("j", 9))       # la veille à 18 h, le jour même à 9 h
RAPPEL_RETARD_S = 3 * 3600            # tour éteinte à l'heure dite : au plus 3 h après, sinon tant pis

EDITION_H = 19
BULLETIN_JOURS = 7

ACTIONS = {
    "caresse": {"n"}, "gamelle": set(), "chat": {"accessoire", "panier"},
    "regler": {"decor", "avril", "fete", "astuce", "bulletin_notifier"},
    "record": {"jeu", "score", "tuile", "coups", "duree_s", "paires", "niveau", "serie"}, "records_effacer": set(),
    "echeance": {"id", "tache", "date"}, "echeance_faite": {"id", "faite"}, "echeance_supprimer": {"id"}, "echeance_lancer": {"id"},
}
SANS_JOURNAL = ("caresse", "gamelle", "chat", "record")      # du jeu : pas une ligne au journal d'activité


def lire_jour(v):
    if not isinstance(v, str) or not RE_JOUR.fullmatch(v):
        return None
    try:
        return _dt.date.fromisoformat(v)
    except ValueError:
        return None


def date_de(t):
    return _dt.date.fromtimestamp(t)


def a_l_heure(jour, h):
    """Epoch de « h heures » le jour donné, à l'heure de la tour (mktime règle le changement d'heure)."""
    return int(time.mktime((jour.year, jour.month, jour.day, h, 0, 0, 0, 0, -1)))


SAUT_S = 3600                      # A72-06 : l'heure bouge de plus d'une heure d'un coup : un saut d'horloge, pas du temps passé
ABSENCE_MAX_J = 30                 # au démarrage, une absence plus longue compte pour 30 jours (l'heure peut être fausse)


def plausible(jeu, b):
    """Le record annoncé est-il possible ? Rend la fiche à garder, ou None. Les bornes viennent des règles du jeu :
      2048     chaque coup ajoute une tuile 2 ou 4 : la somme du plateau est entre 2 et 4 fois (coups + 2) ; faire une tuile T rapporte au
               moins T × (log2 T - 2) points, et jamais plus de (somme du plateau) × (log2 T - 1) ; 16 cases, toutes ≤ T ;
      paires   au moins un essai par paire ;
      morpion  au moins 3 coups par partie gagnée.
    Et personne ne joue plus de 15 coups par seconde (2048), ni ne retourne deux cartes en moins d'un tiers de seconde."""
    d = b.get("duree_s")
    if not entier(d, 1, 10 ** 8):
        return None
    d = min(d, 86400)                                        # A72-04 : une page laissée ouverte des jours ne fait pas perdre un record
    if jeu == "2048":
        s, t, c = b.get("score"), b.get("tuile"), b.get("coups")
        if not (entier(s, 0, 4_000_000) and entier(t, 4, 131072) and entier(c, 1, 200_000)) or t & (t - 1) or s % 4:
            return None
        k = t.bit_length() - 1
        haut, bas = 4 * (c + 2), 2 * (c + 2)
        if haut < t or bas > 16 * t or s < t * (k - 2) or s > min(haut, 16 * t) * (k - 1) or c > d * 15:
            return None
        return {"score": s, "tuile": t, "coups": c, "duree_s": d}
    if jeu == "paires":
        p, c = b.get("paires"), b.get("coups")
        if type(p) is not int or p not in PAIRES or not entier(c, p, 500) or c > d * 3:
            return None
        return {"coups": c, "duree_s": d}
    if jeu == "morpion":
        n, s = b.get("niveau"), b.get("serie")
        if not isinstance(n, str) or n not in NIVEAUX_MORPION or not entier(s, 1, 999) or s > d:
            return None
        return {"serie": s}
    return None


def meilleur(jeu, neuf, ancien):
    if ancien is None:
        return True
    if jeu == "2048":
        return neuf["score"] > ancien["score"]
    if jeu == "paires":
        return (neuf["coups"], neuf["duree_s"]) < (ancien["coups"], ancien["duree_s"])
    return neuf["serie"] > ancien["serie"]


def niveau_de(points):
    """(niveau, points dans ce niveau, points du niveau) : le niveau n commence à 25 × n × (n - 1) points (0, 50, 150, 300, 500…)."""
    n = 1
    while n < 99 and 25 * (n + 1) * n <= points:
        n += 1
    bas = 25 * n * (n - 1)
    return n, points - bas, 50 * n


class Scene:
    def __init__(self, hub):
        self.hub, self.sys = hub, hub.sys
        self.lock = threading.RLock()
        self._ecart = self.sys.now() - self.sys.monotonic()
        self.debit = Debit(self.sys.monotonic)
        self.d = self._charger()
        self._sale = False
        self._ecrit = None
        self._minute = None
        self._cache = None                   # (moment, progression)
        self._crit = None                    # (moment, jours à alerte critique, premier jour couvert)
        self._machine = None

    # ============================================================================================== état
    def _charger(self):
        try:
            b = json.loads(self.sys.read(FICHIER, "", maxi=LU_MAX) or "{}")
        except (OSError, ValueError, RecursionError):
            b = {}
        b = b if isinstance(b, dict) else {}
        now = int(self.sys.now())

        def dico(v):
            return v if isinstance(v, dict) else {}
        c = dico(b.get("chat"))
        a = c.get("a")
        a = float(a) if isinstance(a, (int, float)) and not isinstance(a, bool) and 0 <= a <= 100 else 0.0
        haut = max(int(a), c["max"] if entier(c.get("max"), 0, 100) else 0)
        soin = dico(c.get("soin"))
        chat = {"a": a, "t": max(min(c["t"], now), now - ABSENCE_MAX_J * 86400) if entier(c.get("t"), 1, 2 ** 40) else now, "max": haut,
                "acc": c["acc"] if isinstance(c.get("acc"), str) and haut >= ACCESSOIRES.get(c["acc"], 999) else "",
                "panier": c["panier"] if isinstance(c.get("panier"), str) and haut >= PANIERS.get(c["panier"], 999) else "",
                "soin": {"j": soin["j"] if lire_jour(soin.get("j")) else "", "c": soin["c"] if entier(soin.get("c"), 0, CARESSES_JOUR) else 0,
                         "g": soin["g"] if entier(soin.get("g"), 0, GAMELLES_JOUR) else 0,
                         "gt": min(soin["gt"], now) if entier(soin.get("gt"), 0, 2 ** 40) else 0}}
        rec, brut = {}, dico(b.get("records"))
        for jeu, cle, plus in [("2048", "m", {})] + [("paires", str(n), {"paires": n}) for n in PAIRES] \
                + [("morpion", n, {"niveau": n, "duree_s": 86400}) for n in NIVEAUX_MORPION]:
            v = dico(dico(brut.get(jeu)).get(cle))
            x = plausible(jeu, dict(v, **plus))              # les mêmes bornes qu'à l'arrivée
            if x is not None:
                rec.setdefault(jeu, {})[cle] = dict(x, t=v["t"] if entier(v.get("t"), 0, 2 ** 40) else 0)
        ech = []
        for x in b.get("echeances") if isinstance(b.get("echeances"), list) else []:
            if len(ech) >= 2 * ECHEANCES_MAX or not isinstance(x, dict) or not isinstance(x.get("id"), str) or not RE_ID.fullmatch(x["id"]) \
                    or any(y["id"] == x["id"] for y in ech) or lire_jour(x.get("date")) is None:
                continue
            tache = nettoyer(x.get("tache"), TACHE_MAX)
            if tache:
                ech.append({"id": x["id"], "tache": tache, "date": x["date"], "cree": x["cree"] if entier(x.get("cree"), 0, 2 ** 40) else 0,
                            "faite": x["faite"] if entier(x.get("faite"), 1, 2 ** 40) else None, "resultat": nettoyer_lignes(x.get("resultat"), 300),
                            "dit": x["dit"] if isinstance(x.get("dit"), str) and re.fullmatch(r"(?:[vj][0-9]{4}-[0-9]{2}-[0-9]{2})?", x["dit"]) else ""})
        p, r = dico(b.get("points")), dico(b.get("reglages"))
        mois = p["mois"] if isinstance(p.get("mois"), str) and RE_MOIS.fullmatch(p["mois"]) else ""
        return {"chat": chat, "records": rec, "echeances": ech,
                "points": {"mois": mois, "n": p["n"] if mois and entier(p.get("n"), 0, 10 ** 7) else 0,
                           "jours": p["jours"] if mois and entier(p.get("jours"), 0, 10 ** 5) else 0},
                "reglages": {"decor": r["decor"] if isinstance(r.get("decor"), str) and r["decor"] in DECORS else "auto",
                             "avril": r.get("avril") is not False, "astuce": r.get("astuce") is not False,
                             "fete": r["fete"] if lire_jour(r.get("fete")) else None,
                             "bulletin_notifier": r.get("bulletin_notifier") is True},
                "edition": b["edition"] if lire_jour(b.get("edition")) else ""}

    def _ecrire(self):
        """(sous self.lock) Tout de suite. Lève si le disque refuse : l'appelant le dit, rien n'est cru enregistré à tort."""
        self._replier()
        self.sys.write(FICHIER, json.dumps(dict(self.d, v=1), ensure_ascii=False, separators=(",", ":")), mode=0o600)
        self._sale, self._ecrit = False, self.sys.monotonic()

    def _valider(self, avant):
        """(sous self.lock) Écrit un changement ; si le disque refuse, revient à l'état d'avant et le dit."""
        try:
            self._ecrire()
        except Exception:                                    # noqa: BLE001
            self.d = avant
            raise ApiError(507, "La tour n'a pas pu enregistrer (disque plein ou en lecture seule).", "disque") from None

    def _copie(self):
        return json.loads(json.dumps(self.d))

    def sauver(self, force=False):
        """Les caresses en attente : au plus toutes les 10 minutes, et à l'arrêt du démon."""
        with self.lock:
            if not self._sale or (not force and self._ecrit is not None and self.sys.monotonic() - self._ecrit < CARESSES_ECRITURE_S):
                return False
            self._ecrit = self.sys.monotonic()               # un disque plein n'est pas réessayé à chaque tour
            try:
                self._ecrire()
                return True
            except Exception:                                # noqa: BLE001
                return False

    # ============================================================================================== progression
    def _jours_crit(self):
        """({jours qui ont eu une alerte critique}, premier jour que le journal couvre), d'après le journal des alertes."""
        from .journal_alertes import AGE_MAX_S, GARDER
        j, now, mono = self.hub.journal_alertes, self.sys.now(), self.sys.monotonic()
        if self._crit and mono - self._crit[0] < MINUTE_CACHE_S:
            return self._crit[1:]
        with j.lock:
            plein = min((e["t"] for e in j.lignes), default=now) if len(j.lignes) >= GARDER else None
            l = [(e["t"], e["niveau"]) for e in j.lignes if not e.get("m")]      # jamais une ligne venue d'une allée ou venue (1.0.71)
        debut = now - AGE_MAX_S
        if plein is not None:                                 # journal plein : il ne remonte qu'à sa plus vieille ligne
            debut = max(debut, plein)
        self._crit = (mono, {date_de(t).isoformat() for t, n in l if n == "crit" and t <= now}, date_de(debut) + _dt.timedelta(days=1))
        return self._crit[1:]

    def _mois(self, r, crit, couvert, auj):
        """(points, jours allumés, jours calmes) d'un mois de rapport.py. Aujourd'hui n'est jamais compté calme : il n'est pas fini."""
        cle = r["mois"]
        d0 = max(date_de(r["debut"]), date_de(R.debut_mois(cle)))
        d1 = min(date_de(R.fin_mois(cle)), auj)
        finis = max(0, (d1 - d0).days)
        allumes = min(max(finis, 0), int(r["vu_s"] / 86400 + 0.5))
        if d0 >= couvert:
            mauvais = sum(1 for j in crit if d0.isoformat() <= j < d1.isoformat())
        else:                                                # trop vieux pour le journal : au pire, un jour par alerte critique
            mauvais = r["alertes_crit"]
        calmes = max(0, allumes - mauvais)
        pts = allumes + 2 * calmes + 2 * r["sauvegardes_ok"] + r["sauvegardes_verifiees"] + 10 * r["maj_ydz"] \
            + 2 * min(30, r["missions"]) + min(30, r["taches_agents"])
        return pts, allumes, calmes

    def _releves(self):
        """(mois en cours, {mois finis}, semaines de la plus récente à la plus vieille) : des copies de ce que garde rapport.py."""
        rp = self.hub.rapport
        with rp.lock:
            return (dict(rp.d["courant"]), {k: dict(v) for k, v in rp.d["mois"].items()},
                    [dict(rp.d["semaine"])] + [dict(v) for _, v in sorted(rp.d["semaines"].items(), reverse=True)])

    def _replier(self):
        """(sous self.lock) Les mois finis depuis plus d'un jour entrent dans le total gardé : rapport.py finira par les oublier."""
        try:
            cour, mois, _ = self._releves()
            crit, couvert = self._jours_crit()
        except Exception:                                    # noqa: BLE001
            return
        p, now = self.d["points"], self.sys.now()
        for cle in sorted(mois):
            if cle > p["mois"] and cle < cour["mois"] and now - R.fin_mois(cle) > 86400:
                pts, jours, _ = self._mois(mois[cle], crit, couvert, date_de(now))
                p.update(mois=cle, n=p["n"] + pts, jours=p["jours"] + jours)

    def progression(self, frais=False):
        """Niveau et séries. Refait au plus une fois par minute."""
        mono = self.sys.monotonic()
        with self.lock:
            if frais:
                self._crit = None
            if self._cache and not frais and mono - self._cache[0] < MINUTE_CACHE_S:
                return self._cache[1]
            cour, mois, semaines = self._releves()
            crit, couvert = self._jours_crit()
            auj, base = date_de(self.sys.now()), self.d["points"]
            reste = [r for cle, r in mois.items() if cle > base["mois"] and cle < cour["mois"]]
            total, jours, detail = base["n"], base["jours"], {"calmes": 0, "allumes": 0}
            for r in reste:
                p, j, _ = self._mois(r, crit, couvert, auj)
                total, jours = total + p, jours + j
            p, j, calmes = self._mois(cour, crit, couvert, auj)
            total, jours = total + p, jours + j
            detail.update(calmes=calmes, allumes=j, sauvegardes=cour["sauvegardes_ok"], maj=cour["maj_ydz"], missions=cour["missions"],
                          taches=cour["taches_agents"], points=p)
            n, dans, large = niveau_de(total)
            serie, connu = self._serie_calme(cour, mois, crit, auj)
            out = {"points": total, "niveau": n, "dans": dans, "large": large, "calme": serie, "calme_depuis": connu,
                   "sauvegardes": self._serie_sauvegardes(semaines, mois), "jours": jours, "mois": detail}
            self._cache = (mono, out)
            return out

    @staticmethod
    def _serie_calme(cour, mois, crit, auj):
        """(jours finis depuis la dernière alerte critique, vrai si on connaît cette alerte). Sans alerte connue : depuis que la tour compte."""
        if crit:
            return max(0, (auj - _dt.date.fromisoformat(max(crit))).days), True
        debut = date_de(cour["debut"])
        if cour["alertes_crit"]:                             # comptée ce mois-ci, mais plus dans le journal : au pire, hier
            return 0, True
        cle = R.mois_precedent(cour["mois"])
        while cle in mois:
            if mois[cle]["alertes_crit"]:
                return max(0, (auj - date_de(R.fin_mois(cle))).days), True
            debut, cle = date_de(mois[cle]["debut"]), R.mois_precedent(cle)
        return max(0, (auj - debut).days), False

    @staticmethod
    def _serie_sauvegardes(semaines, mois):
        """Sauvegardes réussies d'affilée, au moins : on remonte semaine par semaine, puis mois par mois, jusqu'à la première période qui
        a connu un échec (ses propres réussites ne comptent pas : on ne sait pas si elles sont d'avant ou d'après)."""
        n, attendue = 0, None
        for s in semaines:
            if (attendue and s["semaine"] != attendue) or s["sauvegardes_ratees"]:
                return n
            n, attendue = n + s["sauvegardes_ok"], R.semaine_precedente(s["semaine"])
        borne = R.debut_semaine(semaines[-1]["semaine"])
        for cle in sorted(mois, reverse=True):
            if R.fin_mois(cle) > borne:
                continue
            if mois[cle]["sauvegardes_ratees"]:
                break
            n += mois[cle]["sauvegardes_ok"]
        return n

    # ============================================================================================== le chat
    def _horloge(self):
        """(sous self.lock) A72-06 : l'heure de la tour a-t-elle sauté (synchronisation, réglage) ? On compare avec l'horloge qui ne
        recule jamais : le saut est ajouté aux dates du chat, il ne compte donc ni comme une absence, ni comme une avance."""
        ecart = self.sys.now() - self.sys.monotonic()
        saut, self._ecart = ecart - self._ecart, ecart
        if abs(saut) > SAUT_S:
            c = self.d["chat"]
            c["t"] = max(1, int(c["t"] + saut))
            c["soin"]["gt"] = max(0, int(c["soin"]["gt"] + saut)) if c["soin"]["gt"] else 0

    def _affection(self):
        """(sous self.lock) L'affection maintenant : -2 par jour passé, +1 par jour fini sans alerte critique."""
        self._horloge()
        c, now = self.d["chat"], self.sys.now()
        jours = max(0.0, (now - c["t"]) / 86400)
        if jours < 0.01:
            return c["a"]
        j0, j1 = date_de(c["t"]), date_de(now)
        crit, _ = self._jours_crit()
        calmes = sum(1 for k in range(min(120, (j1 - j0).days)) if (j0 + _dt.timedelta(days=k)).isoformat() not in crit)
        return max(0.0, min(100.0, c["a"] - 2 * jours + calmes))

    def _soin(self):
        """(sous self.lock) Les soins d'aujourd'hui (remis à zéro à minuit)."""
        self._horloge()
        s, auj = self.d["chat"]["soin"], date_de(self.sys.now()).isoformat()
        if s["j"] != auj:
            s.update(j=auj, c=0, g=0)
        return s

    def _aimer(self, points):
        c = self.d["chat"]
        c["a"] = round(min(100.0, self._affection() + points), 2)
        c["t"], c["max"] = int(self.sys.now()), max(c["max"], int(c["a"]))

    def _peut_manger(self, s):
        return s["g"] < GAMELLES_JOUR and self.sys.now() - s["gt"] >= GAMELLE_ECART_S

    def chat(self):
        with self.lock:
            c, s, a = self.d["chat"], self._soin(), self._affection()
            return {"affection": int(a), "max": c["max"], "palier": sum(1 for p in PALIERS[1:] if a >= p), "accessoire": c["acc"],
                    "panier": c["panier"], "caresses_reste": CARESSES_JOUR - s["c"], "gamelle": self._peut_manger(s),
                    "gamelle_a": s["gt"] + GAMELLE_ECART_S if s["g"] < GAMELLES_JOUR and not self._peut_manger(s) else None,
                    "accessoires": [{"id": k, "a": v, "ouvert": c["max"] >= v} for k, v in ACCESSOIRES.items()],
                    "paniers": [{"id": k, "a": v, "ouvert": c["max"] >= v} for k, v in PANIERS.items()]}

    # ============================================================================================== décors
    def anniversaire(self):
        """La date de naissance de la tour : {date, estimee}. Celle donnée dans les réglages ; sinon celle de l'installation du système."""
        f = self.d["reglages"]["fete"]
        if f:
            return {"date": f, "estimee": False}
        if self._machine is None:
            t = self.sys.date_fichier(MACHINE)
            self._machine = date_de(t).isoformat() if entier(t, R.debut_mois("2024-01"), int(self.sys.now())) else ""
        return {"date": self._machine or None, "estimee": True}

    # ============================================================================================== publié
    def resume(self):
        """Bloc « scene » de /api/etat (toutes les 2 s, vers chaque écran) : le strict nécessaire, moins de 300 octets."""
        with self.lock:
            p, c, r = self.progression(), self.chat(), self.d["reglages"]
            auj = date_de(self.sys.now()).isoformat()
            ouvertes = [e for e in self.d["echeances"] if not e["faite"]]
            return {"chat": {"a": c["affection"], "o": c["accessoire"], "n": c["panier"], "g": c["gamelle"], "c": c["caresses_reste"]},
                    "decor": r["decor"], "avril": r["avril"], "fete": self.anniversaire()["date"], "astuce": r["astuce"],
                    "niv": p["niveau"], "pc": int(100 * p["dans"] / p["large"]), "calme": p["calme"], "sauv": p["sauvegardes"], "jours": p["jours"],
                    "ed": self.edition().isoformat(), "ech": [len(ouvertes), sum(e["date"] < auj for e in ouvertes)]}

    def resume_invites(self):
        """Mode Invités : le décor et le chat, rien d'autre (ni séries, ni échéances, ni bulletin, ni date d'installation)."""
        with self.lock:
            c, r = self.d["chat"], self.d["reglages"]
            return {"chat": {"o": c["acc"], "n": c["panier"]}, "decor": r["decor"], "avril": r["avril"], "invites": True}

    def status(self):
        """GET /api/scene."""
        with self.lock:
            auj = date_de(self.sys.now())
            ech = sorted(self.d["echeances"], key=lambda e: (bool(e["faite"]), -(e["faite"] or 0), e["date"], e["cree"]))
            return {"chat": self.chat(), "reglages": dict(self.d["reglages"], anniversaire=self.anniversaire()),
                    "records": self._copie()["records"], "progression": self.progression(),
                    "echeances": [dict({k: e[k] for k in ("id", "tache", "date", "faite", "resultat")},
                                       jours=(lire_jour(e["date"]) - auj).days) for e in ech],
                    "rappels": self._rappels_voulus(), "edition": self.edition().isoformat(), "heure": int(self.sys.now()),
                    "bornes": {"echeances": ECHEANCES_MAX, "tache": TACHE_MAX, "decors": list(DECORS), "paires": list(PAIRES)}}

    # ============================================================================================== la route
    def agir(self, b, client=None):
        """POST /api/scene. Rend (état complet, phrase à afficher ou None)."""
        a = champs(b, ACTIONS)
        with self.lock:
            self.debit.compter(client)
            avant = self._copie()
            texte = getattr(self, "_" + a)(b, avant)
        return self.status(), texte

    def _caresse(self, b, avant):
        n = b.get("n", 1)
        if not entier(n, 1, 20):
            raise ApiError(400, "« n » : de 1 à 20.", "n")
        s = self._soin()
        n = min(n, CARESSES_JOUR - s["c"])
        if n > 0:
            s["c"] += n
            self._aimer(n * CARESSE_PTS)
            self._sale = True
            if self._ecrit is None:                          # la première attend aussi : on ne réécrit pas à chaque visite
                self._ecrit = self.sys.monotonic()
        return None

    def _gamelle(self, b, avant):
        s = self._soin()
        if not self._peut_manger(s):
            raise ApiError(409, "Il n'a plus faim pour l'instant." if s["g"] < GAMELLES_JOUR else "Il a bien mangé aujourd'hui.", "plus_faim")
        s["g"], s["gt"] = s["g"] + 1, int(self.sys.now())
        self._aimer(GAMELLE_PTS)
        self._valider(avant)
        return "Gamelle remplie."

    def _chat(self, b, avant):
        c = self.d["chat"]
        for cle, champ, liste in (("accessoire", "acc", ACCESSOIRES), ("panier", "panier", PANIERS)):
            if cle not in b:
                continue
            v = b[cle]
            if not isinstance(v, str) or (v and v not in liste):
                raise ApiError(400, "« %s » : %s, ou rien." % (cle, ", ".join(liste)), cle)
            if v and c["max"] < liste[v]:
                raise ApiError(409, "Pas encore : il faut %d d'affection." % liste[v], "pas_encore")
            c[champ] = v
        if self.d != avant:
            self._valider(avant)
        return None

    def _regler(self, b, avant):
        r = self.d["reglages"]
        if len(b) < 2:
            raise ApiError(400, "Rien à régler.", "champ")
        if "decor" in b:
            if not isinstance(b["decor"], str) or b["decor"] not in DECORS:
                raise ApiError(400, "« decor » : %s." % ", ".join(DECORS), "decor")
        for k in ("avril", "astuce", "bulletin_notifier"):
            if k in b and not isinstance(b[k], bool):
                raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
        if b.get("fete") is not None:
            j = lire_jour(b["fete"])
            if j is None or not _dt.date(2000, 1, 1) <= j <= date_de(self.sys.now()):
                raise ApiError(400, "« fete » : une date passée, de la forme 2025-09-14.", "fete")
        r.update({k: b[k] for k in b if k != "action"})
        if b.get("bulletin_notifier") is True and not avant["reglages"]["bulletin_notifier"]:
            self.d["edition"] = self.edition().isoformat()   # l'édition déjà parue ne part pas : la prochaine
        if self.d != avant:
            self._valider(avant)
        return "Réglage enregistré."

    def _record(self, b, avant):
        jeu = b.get("jeu")
        if not isinstance(jeu, str) or jeu not in JEUX:
            raise ApiError(400, "« jeu » : %s." % ", ".join(JEUX), "jeu")
        x = plausible(jeu, b)
        if x is None:
            raise ApiError(400, "Ce record n'est pas possible : il n'est pas gardé.", "record")
        cle = "m" if jeu == "2048" else str(b["paires"]) if jeu == "paires" else b["niveau"]
        l = self.d["records"].setdefault(jeu, {})
        if not meilleur(jeu, x, l.get(cle)):
            self.d = avant
            return None
        l[cle] = dict(x, t=int(self.sys.now()))
        self._valider(avant)
        return "Nouveau record !"

    def _records_effacer(self, b, avant):
        if self.d["records"]:
            self.d["records"] = {}
            self._valider(avant)
        return "Records effacés."

    # ============================================================================================== échéances
    def _trouver(self, b):
        i = b.get("id")
        if not isinstance(i, str) or not RE_ID.fullmatch(i):
            raise ApiError(400, "« id » invalide.", "id")
        e = next((x for x in self.d["echeances"] if x["id"] == i), None)
        if e is None:
            raise ApiError(404, "Cette mission n'existe plus.", "inconnu_id")
        return e

    def _echeance(self, b, avant):
        auj = date_de(self.sys.now())
        l = self.d["echeances"]
        e = self._trouver(b) if "id" in b else None
        if "tache" in b or e is None:
            tache = nettoyer(nettoyer_texte(b.get("tache"), TACHE_MAX, "tache"), TACHE_MAX)
        if "date" in b or e is None:
            j = lire_jour(b.get("date"))
            if j is None or not auj <= j <= auj + _dt.timedelta(days=ECHEANCE_JOURS_MAX):
                raise ApiError(400, "Choisis une date, d'aujourd'hui à dans un an.", "date")
        if e is None:
            l[:] = [x for x in l if not x["faite"] or self.sys.now() - x["faite"] < FAITES_JOURS * 86400]
            if sum(1 for x in l if not x["faite"]) >= ECHEANCES_MAX:
                raise ApiError(409, "Déjà %d missions à faire : termines-en une d'abord." % ECHEANCES_MAX, "plein")
            while len(l) >= 2 * ECHEANCES_MAX:
                l.remove(min((x for x in l if x["faite"]), key=lambda x: x["faite"]))
            e = {"id": secrets.token_hex(4), "cree": int(self.sys.now()), "faite": None, "resultat": "", "dit": ""}
            l.append(e)
        if "tache" in b:
            e["tache"] = tache
        if "date" in b:
            e["date"] = b["date"]
        if self.d != avant:
            self._valider(avant)
        return "Mission enregistrée."

    def _echeance_faite(self, b, avant):
        e = self._trouver(b)
        if not isinstance(b.get("faite"), bool):
            raise ApiError(400, "« faite » doit valoir vrai ou faux.", "faite")
        if bool(e["faite"]) != b["faite"]:
            e["faite"] = int(self.sys.now()) if b["faite"] else None
            self._valider(avant)
        return "Mission faite." if b["faite"] else "Mission rouverte."

    def _echeance_supprimer(self, b, avant):
        e = self._trouver(b)
        self.d["echeances"].remove(e)
        self._valider(avant)
        return "Mission supprimée."

    def _echeance_lancer(self, b, avant):
        e = self._trouver(b)
        if e["faite"]:
            raise ApiError(409, "Cette mission est déjà faite.", "faite")
        self.hub.agents.lancer_mission(e["tache"], echeance=(e["id"], e["date"]))
        return "Mission confiée à toute l'équipe."

    def mission_finie(self, ident, resultat):
        """agents.py : la mission d'équipe lancée pour cette échéance a réussi. Ne lève jamais."""
        with self.lock:
            e = next((x for x in self.d["echeances"] if x["id"] == ident and not x["faite"]), None)
            if e is None:
                return
            e["faite"], e["resultat"] = int(self.sys.now()), nettoyer_lignes(str(resultat)[:MISSION_RESULTAT_MAX], 300)
            try:
                self._ecrire()
            except Exception:                                # noqa: BLE001
                self._sale = True

    def _rappels_voulus(self):
        try:
            return self.hub.notifs.reglages()["types"].get("echeance") is True
        except Exception:                                    # noqa: BLE001
            return False

    def _rappeler(self, now):
        """La veille à 18 h, le jour même à 9 h : une notification pour toutes les missions concernées. Type éteint : rien, pas même une
        ligne de journal. Noté sur le disque AVANT l'envoi : jamais deux fois."""
        auj = date_de(now)
        for quoi, h in RAPPELS:
            if not 0 <= now - a_l_heure(auj, h) < RAPPEL_RETARD_S:
                continue
            cible = (auj + _dt.timedelta(days=1 if quoi == "v" else 0)).isoformat()
            with self.lock:
                l = [e for e in self.d["echeances"] if not e["faite"] and e["date"] == cible and e["dit"] != quoi + cible]
                if not l:
                    continue
                avant = self._copie()
                noms = [texte_alerte(e["tache"], 80) for e in l]
                for e in l:
                    e["dit"] = quoi + cible
                try:
                    self._valider(avant)
                except ApiError:
                    continue
            quand = "demain" if quoi == "v" else "aujourd'hui"
            texte = "À finir %s : %s" % (quand, " ; ".join(noms))
            self.hub.alerte("echeance", "info", "Mission à finir %s" % quand, ui=False,
                            texte_envoi=texte if len(texte) <= 300 else texte[:299].rstrip() + "…", cle_limite=("echeance", quoi, cible))

    # ============================================================================================== bulletin des agents
    def edition(self, now=None):
        """Le jour de la dernière édition parue : aujourd'hui à partir de 19 h, hier avant."""
        now = self.sys.now() if now is None else now
        j = date_de(now)
        return j if time.localtime(now).tm_hour >= EDITION_H else j - _dt.timedelta(days=1)

    def _faits(self, jour):
        """Les faits d'un jour, d'après ce que la tour garde déjà. None : inconnu (le sujet n'est alors pas traité)."""
        iso, now = jour.isoformat(), self.sys.now()
        auj = date_de(now) == jour
        d0, d1 = a_l_heure(jour, 0), a_l_heure(jour + _dt.timedelta(days=1), 0)
        h, f = self.hub, {"auj": auj}
        with h.journal_alertes.lock:
            al = [dict(e) for e in h.journal_alertes.lignes if d0 <= e["t"] < d1 and not e.get("m")]      # 1.0.71 : rien de la présence
        f["crit"], f["warn"] = (sum(e["niveau"] == n for e in al) for n in ("crit", "warn"))
        f["info"] = len(al) - f["crit"] - f["warn"]
        d = h.sauvegarde.derniere() if auj or now - d1 < 86400 else None
        f["sauv"] = None
        if any(e["type"] == "sauvegarde" and e["niveau"] in ("crit", "warn") for e in al):
            f["sauv"] = False
        elif isinstance(d, dict) and entier(d.get("t"), 0, 2 ** 40) and d0 <= d["t"] < d1:
            f["sauv"] = d.get("ok") is True
        try:
            with h.donnees.lock:
                v = h.donnees.c["jours"].get(iso)
            f["donnees"] = int(v[0]) + int(v[1]) if v else None
        except Exception:                                    # noqa: BLE001
            f["donnees"] = None
        try:
            f["joueurs"] = sorted(h.jeux.temps.somme([iso]).items(), key=lambda x: (-x[1], x[0].lower()))
        except Exception:                                    # noqa: BLE001
            f["joueurs"] = []
        f["apps"] = f["pannes"] = f["maj"] = None
        f["pannes"] = sum(e["type"] in ("app", "app_suivi") and e["niveau"] in ("crit", "warn") for e in al)
        if auj:
            own = h.node.status()
            f["apps"] = sum(a.get("etat") == "actif" for a in own.get("apps") or [])
            f["maj"] = len(h.maj_apps([dict(own, en_ligne=True)]))
        f["inconnus"] = sum(e["type"] == "nouvel_appareil" for e in al)
        with self.lock:
            f["a_finir"] = sum(not e["faite"] and e["date"] <= (jour + _dt.timedelta(days=1)).isoformat() for e in self.d["echeances"])
            f["finies"] = sum(bool(e["faite"]) and d0 <= e["faite"] < d1 for e in self.d["echeances"])
        ag = h.agents
        with ag.verrou_memoire:
            mem = ag._memoire()
            f["taches"] = {k: sum(d0 <= e["quand"] < d1 for e in v) for k, v in mem["agents"].items()}
        return f

    def bulletin(self, jour=None):
        """GET /api/scene/bulletin : {jour, phrases: [{id, nom, couleur, sujet, texte}], jours}. Fabriqué ici, à la demande."""
        der = self.edition()
        cour, mois, _ = self._releves()                      # jamais un jour d'avant que la tour compte (« pas une alerte » serait faux)
        debut = date_de(min([cour["debut"]] + [r["debut"] for r in mois.values()]))
        permis = [(der - _dt.timedelta(days=k)).isoformat() for k in range(BULLETIN_JOURS) if not k or der - _dt.timedelta(days=k) >= debut]
        if jour is not None and jour not in permis:
            raise ApiError(404, "Le bulletin de ce jour n'est plus gardé.", "jour")
        j = _dt.date.fromisoformat(jour) if jour else der
        f, equipe = self._faits(j), self.hub.agents.roster()[:6]
        phrases, sujets = [], [s for s in SUJETS if SUJETS[s](f)]
        for rang, a in enumerate(equipe):
            n = f["taches"].get(a["id"], 0)
            if n:                                            # il a travaillé ce jour-là : il parle de lui
                sujet, l = "taches", ["J'ai fini %d tâche%s pour toi." % (n, "s" * (n > 1)), "%d tâche%s bouclée%s de mon côté." % (n, "s" * (n > 1), "s" * (n > 1))]
            elif sujets:
                sujet = sujets.pop(0)
                l = SUJETS[sujet](f)
            else:
                sujet, l = "calme", CALME
            graine = sum(map(ord, j.isoformat() + str(a["id"]))) + rang
            phrases.append({"id": a["id"], "nom": nettoyer(a.get("nom"), 24) or "Agent", "couleur": a.get("couleur"), "sujet": sujet,
                            "texte": l[graine % len(l)]})
        return {"jour": j.isoformat(), "phrases": phrases, "jours": permis, "notifier": self.d["reglages"]["bulletin_notifier"],
                "heure_edition": EDITION_H}

    def _publier_bulletin(self, now):
        """La notification du soir, si elle est allumée. Une par édition, notée AVANT l'envoi."""
        with self.lock:
            der = self.edition(now)
            if not self.d["reglages"]["bulletin_notifier"] or self.d["edition"] >= der.isoformat() \
                    or not 0 <= now - a_l_heure(der, EDITION_H) < RAPPEL_RETARD_S:
                return
            avant = self._copie()
            self.d["edition"] = der.isoformat()
            try:
                self._valider(avant)
            except ApiError:
                return
        l = ["%s : %s" % (texte_alerte(p["nom"], 24), texte_alerte(p["texte"], 160)) for p in self.bulletin(der.isoformat())["phrases"]]
        self.hub.alerte("bulletin", "info", "Le bulletin des agents est paru", ui=False, texte_envoi="\n".join(l)[:900],
                        cle_limite=("bulletin", der.isoformat()))

    # ============================================================================================== récap de l'année
    def annee(self, voulue=None):
        """GET /api/scene/annee : ce que la tour garde d'une année, et ce qui lui manque, dit franchement."""
        now = self.sys.now()
        auj = date_de(now)
        a = auj.year if voulue is None else int(voulue) if re.fullmatch(r"[0-9]{4}", str(voulue)) else 0
        if not auj.year - 1 <= a <= auj.year:
            raise ApiError(404, "La tour ne garde rien de cette année-là.", "annee")
        cour, mois, _ = self._releves()
        tous = dict(mois, **{cour["mois"]: cour})
        l = [(k, v) for k, v in sorted(tous.items()) if k.startswith("%04d-" % a)]
        s = {k: sum(v[k] for _, v in l) for k in R.COMPTEURS}
        oct_ = []
        for k, v in l:
            o = self.hub.rapport._donnees(k)["donnees_o"] if k == cour["mois"] else v.get("donnees_o")
            if o is not None:
                oct_.append(o)
        manque = []
        if l:
            d0 = date_de(l[0][1]["debut"])
            if (d0.month, d0.day) != (1, 1):
                manque.append("La tour compte depuis le %d%s %s %d : ce qui s'est passé avant n'est pas dans ce bilan."
                              % (d0.day, "er" * (d0.day == 1), R.NOMS_MOIS[d0.month - 1], d0.year))
            trous = [k for k in ("%04d-%02d" % (a, m) for m in range(int(l[0][0][5:]), int(l[-1][0][5:]) + 1)) if k not in tous]
            if trous:
                manque.append("Rien n'est gardé pour : %s." % ", ".join(R.nom_mois(k) for k in trous))
            if len(oct_) < len(l):
                manque.append("Les données consommées ne sont connues que pour %d mois sur %d." % (len(oct_), len(l)))
        joueurs = []
        if a == auj.year:
            try:
                joueurs = [{"nom": x["nom"], "s": x["total"]} for x in sorted(self.hub.jeux.temps.tableau(), key=lambda x: -x["total"]) if x["total"] >= 60]
            except Exception:                                # noqa: BLE001
                pass
            if joueurs:
                manque.append("Le temps de jeu est le total depuis que la tour le compte, pas seulement celui de cette année.")
        manque.append("Les trophées sont gardés par chaque appareil : ceux-ci sont ceux de l'appareil que tu regardes.")
        temps = [v["temp_max"] for _, v in l if v["temp_max"] is not None]
        p = self.progression()
        with self.lock:
            finies = sum(bool(e["faite"]) and date_de(e["faite"]).year == a for e in self.d["echeances"])
        return {"annee": a, "annees": [y for y in (auj.year, auj.year - 1) if any(k.startswith("%04d-" % y) for k in tous)],
                "mois": len(l), "jours": int(sum(v["vu_s"] for _, v in l) / 86400 + 0.5), "compteurs": s, "octets": sum(oct_) if oct_ else None,
                "temp_max": round(max(temps), 1) if temps else None, "joueurs": joueurs[:5], "secondes_jeu": sum(x["s"] for x in joueurs),
                "calme": p["calme"], "niveau": p["niveau"], "points": p["points"], "echeances": finies, "manque": manque,
                "par_mois": [{"mois": k, "jours": round(v["vu_s"] / 86400, 1), "alertes": v["alertes_crit"] + v["alertes_warn"]} for k, v in l]}

    # ============================================================================================== boucle
    def tick(self):
        """Boucle du hub ; regardé une fois par minute. Ne lève jamais, n'écrit rien au repos."""
        try:
            now = self.sys.now()
            if int(now // 60) == self._minute:
                return
            self._minute = int(now // 60)
            self.sauver()
            if self.d["reglages"]["bulletin_notifier"]:
                self._publier_bulletin(now)
            if self.d["echeances"] and self._rappels_voulus():
                self._rappeler(now)
            self._sauver_mois(now)
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : scène : %r" % ex, flush=True)

    def _sauver_mois(self, now):
        """Un mois fini depuis plus de 45 jours et pas encore replié : une écriture (le journal sait encore ses jours calmes)."""
        with self.lock:
            rp = self.hub.rapport
            with rp.lock:
                vieux = any(k > self.d["points"]["mois"] and now - R.fin_mois(k) > 45 * 86400 for k in rp.d["mois"])
            if vieux and now >= R.debut_mois("2024-01"):
                self._sale = True
                self.sauver()

    def arreter(self):
        self.sauver(force=True)


# ================================================================================================== les phrases du bulletin
def _s(n, un="", plus="s"):
    return plus if n > 1 else un


def _duree(s):
    m = int(s // 60)
    return "%d min" % m if m < 60 else "%d h%s" % (m // 60, " %02d" % (m % 60) if m % 60 else "")


def _octets(o):
    return ("%.1f Go" % (o / 1e9)).replace(".", ",") if o >= 1e9 else "%d Mo" % max(1, round(o / 1e6))


def _p_alertes(f):
    if f["crit"]:
        return ["%d alerte%s critique%s dans la journée : le journal des alertes dit tout." % (f["crit"], _s(f["crit"]), _s(f["crit"]))]
    if f["warn"]:
        return ["Rien de critique, mais %d avertissement%s à lire quand tu as le temps." % (f["warn"], _s(f["warn"])),
                "J'ai noté %d avertissement%s. Rien qui presse." % (f["warn"], _s(f["warn"]))]
    return ["Pas une alerte de la journée. J'ai fait ma ronde pour rien, et c'est tant mieux.", "Journée sans alerte : la tour ronronne.",
            "J'ai tout surveillé : rien à signaler."]


def _p_sauvegarde(f):
    if f["sauv"] is None:
        return []
    return ["La sauvegarde est bien arrivée sur le PC.", "Sauvegarde faite : tes réglages sont à l'abri."] if f["sauv"] else [
        "La sauvegarde n'est pas passée. Elle réessaiera au prochain rendez-vous."]


def _p_joueurs(f):
    l = f["joueurs"]
    if not l:
        return []
    if len(l) == 1:
        return ["%s a joué %s sur le serveur Minecraft." % (l[0][0], _duree(l[0][1]))]
    return ["%d joueurs sur le serveur Minecraft ; le plus assidu : %s, %s." % (len(l), l[0][0], _duree(l[0][1]))]


def _p_apps(f):
    if f["pannes"]:
        return ["%d souci%s d'application dans la journée : jette un œil à la page Apps." % (f["pannes"], _s(f["pannes"]))]
    if f["maj"]:
        return ["%d mise%s à jour d'application %s." % (f["maj"], _s(f["maj"]), "t'attendent" if f["maj"] > 1 else "t'attend")]
    return ["%d application%s en marche, aucune en panne." % (f["apps"], _s(f["apps"]))] if f["apps"] else []


def _p_donnees(f):
    return ["La tour a consommé %s de données." % _octets(f["donnees"]), "%s sont passés par la connexion de la tour." % _octets(f["donnees"])] if f["donnees"] else []


def _p_reseau(f):
    n = f["inconnus"]
    return ["%d appareil%s que tu ne connais pas %s sur le réseau." % (n, _s(n), "sont passés" if n > 1 else "est passé")] if n else []


def _p_missions(f):
    if f["finies"]:
        return ["%d mission%s à échéance terminée%s. Bien joué." % (f["finies"], _s(f["finies"]), _s(f["finies"]))]
    n = f["a_finir"]
    return ["%d mission%s à finir bientôt. On s'y met ?" % (n, _s(n))] if n else []


SUJETS = {"alertes": _p_alertes, "sauvegarde": _p_sauvegarde, "missions": _p_missions, "joueurs": _p_joueurs, "apps": _p_apps, "reseau": _p_reseau,
          "donnees": _p_donnees}
CALME = ["De mon côté, journée tranquille.", "J'ai rangé mon bureau et arrosé la plante.", "Rien à ajouter : tout roule.",
         "J'ai donné un coup de main au ménage.", "J'ai tenu compagnie au chat."]

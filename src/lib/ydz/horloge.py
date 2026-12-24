"""Minuteur et réveil de l'écran de la tour (1.0.57) : le téléphone (ou l'écran tactile) règle, l'écran de la tour sonne.

Comme la musique (musique.py), le démon ne joue aucun son : il garde l'heure. La sonnerie est SYNTHÉTISÉE par
l'interface (ui/js/horloge.js, Web Audio) ; le démon dit seulement QUAND ça sonne, et rallume l'écran pour l'occasion.

État persistant (clé « horloge » de l'état de la tour), écrit SEULEMENT à la création, à la suppression et au
déclenchement (jamais une écriture par seconde pour un minuteur : sa fin est une heure absolue) :

  minuteurs    au plus 3 : {id, nom, fin (epoch), duree_s (1 s à 24 h)} ;
  reveils      au plus 5 : {id, heure "HH:MM", jours (lun..dim, vide = une seule fois), nom, actif}
               + `modifie` (epoch, interne : un réveil ne sonne jamais pour une heure d'avant son réglage) ;
  repetition   « Répéter dans 9 min » : {id (du réveil), nom, fin}, ou None ;
  faits        réveil -> « AAAA-MM-JJ HH:MM » de sa dernière sonnerie (une fois, même après un redémarrage) ;
  notifier     « prévenir aussi par notification » (éteint par défaut).

Volatile : la sonnerie en cours {id, type, nom, depuis}, qui s'arrête seule après 3 minutes.

1.0.63 — réveil « lever de soleil » : option par réveil (`aube` : 0, 10, 20 ou 30 minutes). Pendant les N minutes qui
précèdent l'heure, l'écran de la tour se rallume (comme pour une sonnerie : 4 rallumages par heure au plus la nuit) et
l'interface passe doucement du noir à une lumière chaude puis claire (bloc volatil `aube` : {id, debut, fin}) ; puis la
sonnerie habituelle. Un appui sur l'écran l'arrête (action « aube_arreter ») : la lumière s'éteint, l'écran retrouve sa
nuit, le réveil sonne quand même à l'heure. Jamais en mode Absent ni Vacances. Aucune écriture (volatil).
1.0.63 — mode Vacances : les réveils (et leur répétition) ne sonnent pas sur la tour (une ligne au journal) ; un minuteur,
lancé par quelqu'un qui est là, sonne toujours.

Règles d'heure : un réveil suit l'heure LOCALE de la tour (time.mktime, changements d'heure compris) ; il sonne une fois
par jour voulu, dans les 2 minutes qui suivent son heure (jamais de rattrapage au-delà : tour arrêtée à 7 h, rien à
7 h 05). Un minuteur échu pendant que le démon était arrêté sonne au retour s'il a moins de 10 minutes de retard ;
au-delà, il est retiré sans sonner (une ligne au journal le dit).

Chaque champ est vérifié strictement (re.fullmatch, booléens et entiers exacts, bornes) ; les identifiants sont tirés
par le démon ; les noms sont nettoyés (ni contrôle, ni caractère invisible ou de balisage) et coupés à 30 caractères.
Rien de cet état ne va à l'espace visiteurs (liste blanche de visiteur.etat_public).
"""
import re
import secrets
import threading
import time

from .core import ApiError, avec_marque, effacable

CLE = "horloge"
MAX_MINUTEURS = 3
MAX_REVEILS = 5
DUREE_MIN, DUREE_MAX = 1, 24 * 3600
NOM_MAX = 30                     # caractères gardés d'un nom (après nettoyage)
NOM_BRUT_MAX = 200               # au-delà, le nom est refusé (pas tronqué en silence)
FENETRE_REVEIL = 120             # un réveil sonne dans les 2 minutes qui suivent son heure, jamais plus tard
RETARD_MINUTEUR = 600            # un minuteur échu démon arrêté sonne au retour s'il a moins de 10 min de retard
SONNERIE_MAX = 180               # la sonnerie s'arrête seule après 3 minutes
REPETITION_S = 9 * 60            # « Répéter dans 9 min »
JOURS = ("lun", "mar", "mer", "jeu", "ven", "sam", "dim")      # dans l'ordre de time.struct_time.tm_wday
RALLUMAGES_NUIT = 4              # A57-04 : la nuit, la sonnerie rallume l'écran éteint 4 fois par heure au plus
DEBIT_MAX, DEBIT_FENETRE = 30, 60   # A57-05 : 30 actions qui écrivent par minute et par client, au plus
ECRIVENT = {"minuteur", "minuteur_annuler", "reveil_regler", "reveil_supprimer", "repeter", "regler"}
AUBES = (0, 10, 20, 30)          # 1.0.63 : minutes de « lever de soleil » avant un réveil (0 : sans)
SANS_AUBE = ("absent", "vacances")   # 1.0.63 : modes où le lever de soleil ne se déclenche jamais

RE_ID = re.compile(r"[0-9a-f]{8}")
RE_HEURE = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
RE_SALE = re.compile(r"[\x00-\x1f\x7f-\x9f­؜᠎​-‏ -‮⁠-⁯﻿￹-￻]")
REMPLACE = str.maketrans({"<": "‹", ">": "›", '"': "”", "'": "’", "`": "ˋ", "\\": "/"})

ACTIONS = {                      # action -> champs permis (en plus de « action »)
    "minuteur": {"duree_s", "nom"},
    "minuteur_annuler": {"id"},
    "reveil_regler": {"id", "heure", "jours", "nom", "actif", "aube"},
    "reveil_supprimer": {"id"},
    "arreter": {"id"},
    "repeter": {"id"},
    "regler": {"notifier"},
    "aube_arreter": {"id"},          # 1.0.63 : un appui sur l'écran arrête le lever de soleil
}


def entier(v, lo, hi):
    """Entier Python exact (ni booléen, ni décimal, ni texte) dans [lo, hi]."""
    return type(v) is int and lo <= v <= hi


def nettoyer_nom(v):
    """Nom affichable : sans caractère de contrôle, invisible ni de balisage, espaces resserrés, 30 caractères."""
    t = RE_SALE.sub("", v).translate(REMPLACE)
    return " ".join(t.split())[:NOM_MAX].strip()


def lire_nom(b):
    """Le champ « nom » (facultatif) d'un corps, nettoyé ; lève ApiError(400) s'il n'est pas un texte raisonnable."""
    if "nom" not in b or b["nom"] is None:
        return ""
    if not isinstance(b["nom"], str) or len(b["nom"]) > NOM_BRUT_MAX:
        raise ApiError(400, "« nom » : un texte de %d caractères au plus." % NOM_MAX, "nom")
    return nettoyer_nom(b["nom"])


def lire_id(b, requis=True):
    v = b.get("id")
    if v is None and not requis:
        return None
    if not isinstance(v, str) or not RE_ID.fullmatch(v):
        raise ApiError(400, "« id » invalide.", "id")
    return v


def cible_locale(t_jour, heure):
    """Epoch de « heure » (HH:MM, heure locale) le jour local de l'instant t_jour. time.mktime (isdst=-1) choisit
    l'heure d'été ou d'hiver qui convient ; une heure qui n'existe pas (passage à l'heure d'été) est décalée par la
    bibliothèque C (02:30 -> 03:30), et sonne donc quand même, une fois."""
    lt = time.localtime(t_jour)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, int(heure[:2]), int(heure[3:]), 0, 0, 0, -1))


def midi(t, decalage_jours=0):
    """Epoch de midi (heure locale), `decalage_jours` jours après le jour local de l'instant t. Midi, et non t ± 24 h :
    les jours de changement d'heure durent 23 ou 25 heures (t - 86400 pourrait sauter ou répéter un jour)."""
    lt = time.localtime(t)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + decalage_jours, 12, 0, 0, 0, 0, -1))


class Horloge:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.lock = threading.RLock()
        self.sonnerie = None             # {"id", "type", "nom", "depuis"} (volatile)
        self._sonne_mono = None          # horloge monotone du début de la sonnerie (arrêt automatique)
        # A57-06 : échéances monotones (clé -> horloge monotone de la fin), tant que le démon vit : un saut de l'heure
        # murale ne fait ni sonner trop tôt ni trop tard. Clé : id du minuteur, ou « r:<id>:<fin> » pour une répétition.
        self.eph = set()                                     # 1.0.71 : minuteurs marqués (core.avec_marque)
        self._echeances = {}
        # A57-04 : la sonnerie en cours a-t-elle rallumé l'écran ? Rallumages de nuit (horloge monotone), « last » de
        # l'écran avant la sonnerie et celui qu'on a posé (pour le rendre si personne n'a touché l'écran entre-temps).
        self._rallume = False
        self._rallumages = []
        self._last_avant = None
        self._last_pose = None
        self._debits = {}                # A57-05 : client -> instants (monotones) de ses actions qui écrivent
        self.aube = None                 # 1.0.63 : lever de soleil en cours {id, debut, fin} (volatil)
        self._aube_stop = None           # (id, fin) du lever de soleil arrêté d'un appui : il ne reprend pas
        self._aubes_comptees = set()     # A63-02 : (id, fin) des levers de soleil déjà comptés dans les rallumages

    # --- état persistant ------------------------------------------------------------------------------
    def _lire(self):
        """L'état gardé, revérifié (un fichier abîmé ou modifié à la main ne casse rien : l'entrée fautive saute).
        A57-07 : un nom de plus de 200 caractères écarte l'entrée (jamais nettoyée à chaque tour) ; « fin » est bornée
        à maintenant + 24 h (une répétition : + 9 min) ; A57-06 : « modifie » est borné au présent."""
        now = int(self.sys.now())
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        mins = []
        for m in d.get("minuteurs") if isinstance(d.get("minuteurs"), list) else []:
            if isinstance(m, dict) and isinstance(m.get("id"), str) and RE_ID.fullmatch(m["id"]) \
                    and entier(m.get("duree_s"), DUREE_MIN, DUREE_MAX) and entier(m.get("fin"), 0, 2 ** 40) \
                    and isinstance(m.get("nom"), str) and len(m["nom"]) <= NOM_BRUT_MAX and len(mins) < MAX_MINUTEURS \
                    and all(x["id"] != m["id"] for x in mins):
                mins.append({"id": m["id"], "nom": nettoyer_nom(m["nom"]), "fin": min(m["fin"], now + DUREE_MAX),
                             "duree_s": m["duree_s"], **{k: 1 for k in ("m", "inv") if m.get(k) == 1}})
                if m.get("m") == 1:
                    self.eph.add(m["id"])
        revs, corrige = [], False
        for r in d.get("reveils") if isinstance(d.get("reveils"), list) else []:
            if isinstance(r, dict) and isinstance(r.get("id"), str) and RE_ID.fullmatch(r["id"]) \
                    and isinstance(r.get("heure"), str) and RE_HEURE.fullmatch(r["heure"]) \
                    and isinstance(r.get("jours"), list) and all(isinstance(j, str) and j in JOURS for j in r["jours"]) \
                    and isinstance(r.get("nom"), str) and len(r["nom"]) <= NOM_BRUT_MAX and isinstance(r.get("actif"), bool) \
                    and len(revs) < MAX_REVEILS \
                    and all(x["id"] != r["id"] for x in revs):
                revs.append({"id": r["id"], "heure": r["heure"], "jours": [j for j in JOURS if j in r["jours"]],
                             "nom": nettoyer_nom(r["nom"]), "actif": r["actif"],
                             "aube": r["aube"] if r.get("aube") in AUBES and type(r.get("aube")) is int else 0,
                             "modifie": min(r["modifie"], now) if entier(r.get("modifie"), 0, 2 ** 40) else 0})
                corrige = corrige or (entier(r.get("modifie"), 0, 2 ** 40) and r["modifie"] > now)
        rep = d.get("repetition")
        if not (isinstance(rep, dict) and isinstance(rep.get("id"), str) and RE_ID.fullmatch(rep["id"])
                and entier(rep.get("fin"), 0, 2 ** 40) and isinstance(rep.get("nom"), str)
                and len(rep["nom"]) <= NOM_BRUT_MAX):
            rep = None
        else:
            rep = {"id": rep["id"], "nom": nettoyer_nom(rep["nom"]), "fin": min(rep["fin"], now + REPETITION_S)}
        ids = {r["id"] for r in revs}
        faits = {k: v for k, v in (d.get("faits") if isinstance(d.get("faits"), dict) else {}).items()
                 if k in ids and isinstance(v, str) and len(v) <= 16}
        # A63-04 : une clé « faits » dans le futur (horloge un instant en avance) rendrait le réveil muet jusqu'à cette
        # fausse date : ramenée au présent (réécrite une fois, par la boucle)
        present = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
        for k, v in list(faits.items()):
            if v > present:
                faits[k] = present
                corrige = True
        return {"minuteurs": mins, "reveils": revs, "repetition": rep, "faits": faits,
                "notifier": d.get("notifier") is True, "corrige": corrige}

    def _ecrire(self, d):
        # State.set n'écrit que si la valeur change ; toujours la même forme (copie neuve, clés fixes)
        self.state.set(CLE, {"minuteurs": [dict(m) for m in d["minuteurs"]],
                             "reveils": [dict(r, jours=list(r["jours"])) for r in d["reveils"]],
                             "repetition": dict(d["repetition"]) if d["repetition"] else None,
                             "faits": dict(d["faits"]), "notifier": bool(d["notifier"])})

    def _nouvel_id(self, d):
        pris = {m["id"] for m in d["minuteurs"]} | {r["id"] for r in d["reveils"]}
        while True:
            i = secrets.token_hex(4)
            if i not in pris:
                return i

    # --- heures ---------------------------------------------------------------------------------------
    def prochain(self, r, now=None):
        """Prochaine sonnerie (epoch) d'un réveil actif, ou None."""
        if not r["actif"]:
            return None
        now = self.sys.now() if now is None else now
        for k in range(0, 9):
            c = cible_locale(midi(now, k), r["heure"])
            if c <= now or c <= r["modifie"]:
                continue
            if r["jours"] and JOURS[time.localtime(c).tm_wday] not in r["jours"]:
                continue
            return int(c)
        return None

    # --- échéances monotones (A57-06) -----------------------------------------------------------------
    def _echeance(self, cle, fin, now):
        """Fin (horloge monotone) d'un minuteur ou d'une répétition : posée à sa création, ou à la première lecture
        après un démarrage du démon (alors d'après l'heure murale, seule référence qui ait survécu)."""
        e = self._echeances.get(cle)
        if e is None:
            e = self._echeances[cle] = self.sys.monotonic() + (fin - now)
        return e

    def _reste(self, cle, fin, now):
        with self.lock:
            return self._echeance(cle, fin, now) - self.sys.monotonic()

    # --- état publié ----------------------------------------------------------------------------------
    def status(self):
        now = self.sys.now()
        with self.lock:
            d = self._lire()
            s = dict(self.sonnerie) if self.sonnerie else None
        if s is not None:
            s["fin_auto"] = s["depuis"] + SONNERIE_MAX
        mins = []
        for m in d["minuteurs"]:
            reste = self._reste(m["id"], m["fin"], now)
            mins.append(dict({k: v for k, v in m.items() if k not in ("m", "inv")}, fin=int(round(now + reste)), reste_s=max(0, int(round(reste)))))
        return {"minuteurs": mins,
                "reveils": [{"id": r["id"], "heure": r["heure"], "jours": list(r["jours"]), "nom": r["nom"],
                             "actif": r["actif"], "aube": r["aube"], "prochain": self.prochain(r, now)}
                            for r in d["reveils"]],
                "aube": dict(self.aube) if self.aube else None,
                "repetition": {"nom": d["repetition"]["nom"], "fin": int(round(now + self._reste(
                    "r:%s:%d" % (d["repetition"]["id"], d["repetition"]["fin"]), d["repetition"]["fin"], now)))}
                if d["repetition"] else None,
                "sonnerie": s, "notifier": d["notifier"], "heure": int(now),
                "rappel_son": self._rappel_son(),       # 1.0.63 : l'écran en veille relit cette route : il se réveille
                "ecran_veille": bool(self.hub.screen.asleep),    # 1.0.68 : rallumé par la télécommande, un message, la veilleuse
                "bornes": {"minuteurs": MAX_MINUTEURS, "reveils": MAX_REVEILS, "duree_max_s": DUREE_MAX,
                           "nom": NOM_MAX, "repetition_s": REPETITION_S, "sonnerie_s": SONNERIE_MAX,
                           "aubes": list(AUBES)}}

    # --- la route ---------------------------------------------------------------------------------------
    def _debit(self, client):
        """(sous self.lock) A57-05 : 30 actions qui écrivent par minute et par client ; au-delà, 429."""
        if client is None:                   # appel interne (essais, démon lui-même)
            return
        t = self.sys.monotonic()
        for k in [k for k, v in self._debits.items() if not v or t - v[-1] >= DEBIT_FENETRE]:
            del self._debits[k]
        l = self._debits.setdefault(str(client)[:64], [])
        l[:] = [x for x in l if t - x < DEBIT_FENETRE]
        if len(l) >= DEBIT_MAX:
            raise ApiError(429, "Trop de réglages d'un coup sur le minuteur et le réveil : attends une minute.", "trop_vite")
        if len(self._debits) > 64:           # beaucoup de clients : on oublie le plus ancien
            del self._debits[min(self._debits, key=lambda k: self._debits[k][-1] if self._debits[k] else 0)]
        l.append(t)

    def agir(self, b, client=None, invite=False):
        """Corps déjà décodé (dict). Lève ApiError(400/404/409/429). Renvoie (état, changé_pour_l_ecran).
        `client` : qui demande (adresse), pour le débit ; None = appel interne, sans débit. `invite` (1.0.73, A73-03) : le minuteur d'un
        invité sonne, mais ne rallume jamais l'écran la nuit et ne prend aucun des rallumages de Justin."""
        action = b.get("action")
        if not isinstance(action, str) or action not in ACTIONS:
            raise ApiError(400, "Action inconnue (minuteur, minuteur_annuler, reveil_regler, reveil_supprimer, "
                                "arreter, repeter, regler, aube_arreter).", "action")
        en_trop = set(b) - {"action"} - ACTIONS[action]
        if en_trop:
            raise ApiError(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
        now = self.sys.now()
        ecran = False
        with self.lock:
            if action in ECRIVENT:
                self._debit(client)
            d = self._lire()
            if action == "minuteur":
                if not entier(b.get("duree_s"), DUREE_MIN, DUREE_MAX):
                    raise ApiError(400, "« duree_s » : un entier de 1 à %d secondes (24 h)." % DUREE_MAX, "duree_s")
                nom = lire_nom(b)
                if len(d["minuteurs"]) >= MAX_MINUTEURS:
                    raise ApiError(409, "Déjà %d minuteurs en cours : annule-en un d'abord." % MAX_MINUTEURS, "plein")
                ident = self._nouvel_id(d)
                d["minuteurs"].append({"id": ident, "nom": nom, "fin": int(now) + b["duree_s"], "duree_s": b["duree_s"], **({"m": 1} if effacable() else {}), **({"inv": 1} if invite else {})})
                self._echeances[ident] = self.sys.monotonic() + b["duree_s"]
                self._ecrire(d)
                ecran = True
            elif action == "minuteur_annuler":
                i = lire_id(b)
                if not any(m["id"] == i for m in d["minuteurs"]):
                    raise ApiError(404, "Ce minuteur n'existe plus (il a peut-être déjà sonné).", "inconnu_id")
                d["minuteurs"] = [m for m in d["minuteurs"] if m["id"] != i]
                self._ecrire(d)
                ecran = True
            elif action == "reveil_regler":
                ecran = self._regler_reveil(d, b, now)
            elif action == "reveil_supprimer":
                i = lire_id(b)
                if not any(r["id"] == i for r in d["reveils"]):
                    raise ApiError(404, "Ce réveil n'existe pas.", "inconnu_id")
                d["reveils"] = [r for r in d["reveils"] if r["id"] != i]
                d["faits"].pop(i, None)
                if d["repetition"] and d["repetition"]["id"] == i:
                    d["repetition"] = None
                self._ecrire(d)
                ecran = True
            elif action == "arreter":
                i = lire_id(b, requis=False)
                if self.sonnerie is None:
                    raise ApiError(409, "Rien ne sonne.", "silence")
                if i is not None and i != self.sonnerie["id"]:
                    raise ApiError(409, "Une autre sonnerie a pris sa place : regarde l'écran.", "autre_sonnerie")
                self._taire()
                ecran = True
            elif action == "repeter":
                i = lire_id(b, requis=False)
                if self.sonnerie is None:
                    raise ApiError(409, "Rien ne sonne.", "silence")
                if i is not None and i != self.sonnerie["id"]:
                    raise ApiError(409, "Une autre sonnerie a pris sa place : regarde l'écran.", "autre_sonnerie")
                if self.sonnerie["type"] != "reveil":
                    raise ApiError(409, "Seul un réveil se répète (un minuteur se relance).", "pas_reveil")
                d["repetition"] = {"id": self.sonnerie["id"], "nom": self.sonnerie["nom"],
                                   "fin": int(now) + REPETITION_S}
                self._echeances["r:%s:%d" % (self.sonnerie["id"], int(now) + REPETITION_S)] = \
                    self.sys.monotonic() + REPETITION_S
                self._ecrire(d)
                self._taire()
                ecran = True
            elif action == "aube_arreter":                   # 1.0.63 : un appui sur l'écran éteint le lever de soleil
                i = lire_id(b, requis=False)
                if self.aube is None:
                    raise ApiError(409, "Aucun lever de soleil en cours.", "pas_d_aube")
                if i is not None and i != self.aube["id"]:
                    raise ApiError(409, "Un autre réveil a pris sa place : regarde l'écran.", "autre_aube")
                self._aube_stop = (self.aube["id"], self.aube["fin"])
                self.aube = None
                ecran = True
            else:                                            # regler
                if not isinstance(b.get("notifier"), bool):
                    raise ApiError(400, "« notifier » doit valoir vrai ou faux.", "notifier")
                d["notifier"] = b["notifier"]
                self._ecrire(d)
        if action in ("arreter", "repeter") or (action == "aube_arreter" and self.sonnerie is None):
            self._apres_sonnerie()
        return self.status(), ecran

    def _regler_reveil(self, d, b, now):
        """reveil_regler : sans « id », crée (« heure » requise) ; avec, modifie les seuls champs donnés."""
        if "heure" in b and not (isinstance(b["heure"], str) and RE_HEURE.fullmatch(b["heure"])):
            raise ApiError(400, "« heure » : de la forme 07:30.", "heure")
        if "jours" in b:
            j = b["jours"]
            if not isinstance(j, list) or len(j) > len(JOURS) or len(set(x for x in j if isinstance(x, str))) != len(j) \
                    or any(not isinstance(x, str) or x not in JOURS for x in j):
                raise ApiError(400, "« jours » : une liste parmi lun, mar, mer, jeu, ven, sam, dim (vide : une fois).",
                               "jours")
        if "actif" in b and not isinstance(b["actif"], bool):
            raise ApiError(400, "« actif » doit valoir vrai ou faux.", "actif")
        if "aube" in b and not (type(b["aube"]) is int and b["aube"] in AUBES):
            raise ApiError(400, "« aube » : 0 (sans), 10, 20 ou 30 minutes.", "aube")
        nom = lire_nom(b) if "nom" in b else None
        if "id" in b:
            i = lire_id(b)
            r = next((x for x in d["reveils"] if x["id"] == i), None)
            if r is None:
                raise ApiError(404, "Ce réveil n'existe pas.", "inconnu_id")
            avant = dict(r, jours=list(r["jours"]))
        else:
            if "heure" not in b:
                raise ApiError(400, "Indique l'« heure » du réveil.", "heure")
            if len(d["reveils"]) >= MAX_REVEILS:
                raise ApiError(409, "Déjà %d réveils : supprime-en un d'abord." % MAX_REVEILS, "plein")
            r = {"id": self._nouvel_id(d), "heure": b["heure"], "jours": [], "nom": "", "actif": True, "aube": 0,
                 "modifie": 0}
            d["reveils"].append(r)
            avant = None
        if "heure" in b:
            r["heure"] = b["heure"]
        if "jours" in b:
            r["jours"] = [x for x in JOURS if x in b["jours"]]
        if nom is not None:
            r["nom"] = nom
        if "actif" in b:
            r["actif"] = b["actif"]
        if "aube" in b:
            r["aube"] = b["aube"]
        if avant is not None and r == avant:
            return False                                     # rien ne change : aucune écriture
        # une heure ou des jours changés, un réveil rallumé : il ne sonne pas pour une heure déjà passée
        if avant is None or (r["heure"], r["jours"], r["actif"]) != (avant["heure"], avant["jours"], avant["actif"]):
            r["modifie"] = int(now)
        if avant is not None and not r["actif"] and d["repetition"] and d["repetition"]["id"] == r["id"]:
            d["repetition"] = None                           # réveil coupé : sa répétition aussi
        self._ecrire(d)
        return True

    # --- sonnerie -------------------------------------------------------------------------------------
    def _sonner(self, ident, type_, nom, now):
        """(sous self.lock) Une sonnerie commence (elle remplace celle qui sonnait encore)."""
        self.sonnerie = {"id": ident, "type": type_, "nom": nom, "depuis": int(now)}
        self._sonne_mono = self.sys.monotonic()
        return self.sonnerie

    def _taire(self):
        self.sonnerie, self._sonne_mono = None, None

    def _de_nuit(self):
        try:
            return bool(self.hub.maison.nuit()["en_cours"])
        except Exception:
            return False

    def _rallumer(self, compter=True, invite=False):
        """L'écran doit se voir : rétroéclairage (écran tactile DSI, sysfs, comme un appui) et sortie HDMI (le hub écrit
        « jour » dans /run/ydz/ecran-nuit, que le guetteur du kiosque lit déjà). Aucune commande nouvelle.
        A57-04 : la nuit, 4 rallumages par heure au plus ; au-delà, la sonnerie existe (pages ouvertes, son) mais
        l'écran éteint le reste.
        A63-02 : `compter` faux (la sonnerie d'un RÉVEIL — 5 au plus, voulus par Justin —, ou le lever de soleil d'un
        réveil déjà compté) : rallumé toujours, hors limite et sans consommer de rallumage."""
        t = self.sys.monotonic()
        self._rallumages = [x for x in self._rallumages if t - x < 3600]
        if self._de_nuit() and invite:                       # A73-03
            self._rallume = False
            return
        if self._de_nuit() and compter:
            if len(self._rallumages) >= RALLUMAGES_NUIT:
                self._rallume = False
                return
            self._rallumages.append(t)
        self._rallume = True
        sc = self.hub.screen
        if self._last_avant is None:
            self._last_avant = getattr(sc, "last", None)
        self._garder_allume()
        self._rallumer_selon_nuit()

    def _garder_allume(self):
        try:
            self.hub.screen.activity()
            self._last_pose = self.hub.screen.last
        except Exception:
            pass

    def _apres_sonnerie(self):
        """Fin d'une sonnerie (arrêtée par l'API, répétée, ou au bout de 3 min). A57-04 : la sonnerie ne compte pas
        comme une activité de l'écran : si personne ne l'a touché depuis, sa veille repart d'avant la sonnerie (un
        arrêt depuis un téléphone rend l'écran à sa veille)."""
        sc = self.hub.screen
        try:
            if self._last_avant is not None and self._last_pose is not None and sc.last == self._last_pose:
                sc.last = self._last_avant
        except Exception:
            pass
        self._rallume, self._last_avant, self._last_pose = False, None, None
        self._rallumer_selon_nuit()

    def _rallumer_selon_nuit(self):
        try:
            self.hub.maison._ecrire_nuit()
        except Exception:
            pass

    def sonne(self):
        """Pour maison._ecrire_nuit : vrai tant qu'une sonnerie qui a rallumé l'écran est en cours (même la nuit)."""
        return self.sonnerie is not None and self._rallume

    def _rappel_son(self):
        try:
            return bool(self.hub.quotidien.son_en_cours())
        except Exception:
            return False

    def aube_ecran(self):
        """1.0.63 : pour maison._ecrire_nuit : vrai tant qu'un lever de soleil qui a rallumé l'écran est en cours."""
        return self.aube is not None and self._rallume

    def _mode(self):
        try:
            return self.hub.modes.actif()
        except Exception:
            return "normal"

    def _aube_voulue(self, d, now):
        """(sous self.lock) Le lever de soleil qui devrait être en cours maintenant, ou None : le plus proche réveil actif
        avec `aube`, dont l'heure arrive dans moins de `aube` minutes ; jamais en mode Absent ni Vacances."""
        if self._mode() in SANS_AUBE:
            return None
        meilleur = None
        for r in d["reveils"]:
            if not r["actif"] or not r["aube"]:
                continue
            p = self.prochain(r, now)
            if p is None or not p - r["aube"] * 60 <= now < p or self._aube_stop == (r["id"], p):
                continue
            if meilleur is None or p < meilleur["fin"]:
                meilleur = {"id": r["id"], "debut": p - r["aube"] * 60, "fin": p, "nom": r["nom"]}
        return meilleur

    def _annoncer(self, d, son):
        with avec_marque(son["id"] in self.eph):             # 1.0.71 (B71-01) : un minuteur lancé par une allée ou venue
            self._dire(d, son)

    def _dire(self, d, son):
        libelle = "Minuteur terminé" if son["type"] == "minuteur" else "Réveil sonné"
        try:
            if d["notifier"]:
                # A57-08 : libellé fixe partout (journal, liste des alertes) ; le nom seulement dans le texte ENVOYÉ.
                # A57-02 : ce nom passe par agents.texte_alerte (ni balisage Markdown, ni lien, ni mention).
                from .agents import texte_alerte
                nom = texte_alerte(son["nom"], 60) if son["nom"] else ""
                self.hub.alerte("horloge", "info", libelle, ui=False,
                                texte_envoi="%s : %s" % (libelle, nom) if nom else libelle,
                                cle_limite=("horloge", son["id"], son["depuis"]))
            else:
                # libellé fixe : le nom choisi n'entre pas au journal
                self.hub.activite.auto("Minuteur terminé" if son["type"] == "minuteur" else "Réveil sonné", categorie="horloge")
        except Exception:
            pass

    def tick(self):
        """Appelé par la boucle du hub (toutes les 2 s). Ne lève jamais."""
        try:
            self._tick()
        except Exception:                                    # noqa: BLE001
            pass

    def _tick(self):
        now = self.sys.now()
        mono = self.sys.monotonic()
        nouvelle, manques, reveils_manques, muets = None, 0, 0, 0
        try:                                             # 1.0.63 : Vacances (et l'Absent qui la suit, A63-03) : les
            vacances = bool(self.hub.modes.reveils_muets())   # réveils se taisent (un minuteur sonne toujours)
        except Exception:
            vacances = False
        with self.lock:
            d = self._lire()
            change = d["corrige"]          # A57-06 : un « modifie » du futur (horloge corrigée depuis) est réécrit au présent
            vivantes = set()
            d_invite = False
            for m in list(d["minuteurs"]):
                vivantes.add(m["id"])
                fin_m = self._echeance(m["id"], m["fin"], now)        # A57-06 : l'heure murale peut sauter
                if fin_m <= mono:
                    d["minuteurs"].remove(m)
                    change = True
                    if mono - fin_m <= RETARD_MINUTEUR:
                        nouvelle, d_invite = self._sonner(m["id"], "minuteur", m["nom"], now), m.get("inv") == 1
                    else:
                        manques += 1
            rep = d["repetition"]
            if rep:
                cle_rep = "r:%s:%d" % (rep["id"], rep["fin"])
                vivantes.add(cle_rep)
                fin_r = self._echeance(cle_rep, rep["fin"], now)
                if fin_r <= mono:
                    d["repetition"] = None
                    change = True
                    if vacances:
                        muets += 1
                    elif mono - fin_r <= RETARD_MINUTEUR:
                        nouvelle = self._sonner(rep["id"], "reveil", rep["nom"], now)
            for k in [k for k in self._echeances if k not in vivantes]:
                del self._echeances[k]
            for r in d["reveils"]:
                if not r["actif"]:
                    continue
                for k in (1, 0):                             # hier (réveil de 23:59 vu à 00:01), puis aujourd'hui
                    c = cible_locale(midi(now, -k), r["heure"])
                    if c > now or c <= r["modifie"]:
                        continue
                    lt = time.localtime(c)
                    if r["jours"] and JOURS[lt.tm_wday] not in r["jours"]:
                        continue
                    cle = "%04d-%02d-%02d %s" % (lt.tm_year, lt.tm_mon, lt.tm_mday, r["heure"])
                    if d["faits"].get(r["id"], "") >= cle:   # déjà sonné (ou manqué) pour cette heure-là
                        continue
                    d["faits"][r["id"]] = cle
                    if not r["jours"]:
                        r["actif"] = False                   # une seule fois : il s'éteint (qu'il sonne ou qu'il soit manqué)
                    change = True
                    if now < c + FENETRE_REVEIL and vacances:
                        muets += 1
                    elif now < c + FENETRE_REVEIL:
                        nouvelle = self._sonner(r["id"], "reveil", r["nom"], now)
                    else:
                        reveils_manques += 1                 # A57-06 : jamais de rattrapage, mais une trace
            if change:
                self._ecrire(d)                              # au déclenchement seulement
            fini = self.sonnerie is not None and mono - self._sonne_mono >= SONNERIE_MAX
            if fini:
                self._taire()
            # 1.0.63 : lever de soleil (volatil, aucune écriture)
            aube_avant = self.aube
            self.aube = None if self.sonnerie is not None else self._aube_voulue(d, now)
            if self._aube_stop is not None and self._aube_stop[1] < now - 3600:
                self._aube_stop = None
            aube_debut = self.aube is not None and (aube_avant is None or aube_avant["id"] != self.aube["id"])
            aube_fin = aube_avant is not None and self.aube is None and nouvelle is None and self.sonnerie is None
            en_cours = (self.sonnerie is not None or self.aube is not None) and self._rallume
        for n, texte in ((manques, "Minuteur échu pendant l'arrêt de la tour : il n'a pas sonné"),
                         (reveils_manques, "Réveil manqué (tour arrêtée ou occupée à son heure) : il n'a pas sonné"),
                         (muets, "Réveil muet : mode Vacances" if self._mode() == "vacances"
                          else "Réveil muet : mode Absent, à la suite des vacances")):
            if n:
                try:
                    self.hub.activite.auto(texte, ok=False, categorie="horloge", niveau="warn")
                except Exception:
                    pass
        if nouvelle:
            self._annoncer(d, nouvelle)
            self._rallumer(compter=nouvelle["type"] != "reveil", invite=nouvelle["type"] == "minuteur" and d_invite)      # A63-02 : un réveil rallume toujours l'écran
        elif aube_debut:
            # 1.0.63 : le lever de soleil rallume l'écran (même la nuit) ; compté une fois par réveil et par heure
            cle_aube = (self.aube["id"], self.aube["fin"])
            self._aubes_comptees = {x for x in self._aubes_comptees if x[1] > now - 3600}
            self._rallumer(compter=cle_aube not in self._aubes_comptees)
            self._aubes_comptees.add(cle_aube)
        elif en_cours:
            self._garder_allume()                            # la veille de l'écran ne coupe pas une sonnerie
        elif fini or aube_fin:
            self._apres_sonnerie()

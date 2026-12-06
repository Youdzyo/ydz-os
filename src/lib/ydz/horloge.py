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

from .core import ApiError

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

RE_ID = re.compile(r"[0-9a-f]{8}")
RE_HEURE = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
RE_SALE = re.compile(r"[\x00-\x1f\x7f-\x9f­؜᠎​-‏ -‮⁠-⁯﻿￹-￻]")
REMPLACE = str.maketrans({"<": "‹", ">": "›", '"': "”", "'": "’", "`": "ˋ", "\\": "/"})

ACTIONS = {                      # action -> champs permis (en plus de « action »)
    "minuteur": {"duree_s", "nom"},
    "minuteur_annuler": {"id"},
    "reveil_regler": {"id", "heure", "jours", "nom", "actif"},
    "reveil_supprimer": {"id"},
    "arreter": {"id"},
    "repeter": {"id"},
    "regler": {"notifier"},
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

    # --- état persistant ------------------------------------------------------------------------------
    def _lire(self):
        """L'état gardé, revérifié (un fichier abîmé ou modifié à la main ne casse rien : l'entrée fautive saute)."""
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        mins = []
        for m in d.get("minuteurs") if isinstance(d.get("minuteurs"), list) else []:
            if isinstance(m, dict) and isinstance(m.get("id"), str) and RE_ID.fullmatch(m["id"]) \
                    and entier(m.get("duree_s"), DUREE_MIN, DUREE_MAX) and entier(m.get("fin"), 0, 2 ** 40) \
                    and isinstance(m.get("nom"), str) and len(mins) < MAX_MINUTEURS \
                    and all(x["id"] != m["id"] for x in mins):
                mins.append({"id": m["id"], "nom": nettoyer_nom(m["nom"]), "fin": m["fin"], "duree_s": m["duree_s"]})
        revs = []
        for r in d.get("reveils") if isinstance(d.get("reveils"), list) else []:
            if isinstance(r, dict) and isinstance(r.get("id"), str) and RE_ID.fullmatch(r["id"]) \
                    and isinstance(r.get("heure"), str) and RE_HEURE.fullmatch(r["heure"]) \
                    and isinstance(r.get("jours"), list) and all(isinstance(j, str) and j in JOURS for j in r["jours"]) \
                    and isinstance(r.get("nom"), str) and isinstance(r.get("actif"), bool) and len(revs) < MAX_REVEILS \
                    and all(x["id"] != r["id"] for x in revs):
                revs.append({"id": r["id"], "heure": r["heure"], "jours": [j for j in JOURS if j in r["jours"]],
                             "nom": nettoyer_nom(r["nom"]), "actif": r["actif"],
                             "modifie": r["modifie"] if entier(r.get("modifie"), 0, 2 ** 40) else 0})
        rep = d.get("repetition")
        if not (isinstance(rep, dict) and isinstance(rep.get("id"), str) and RE_ID.fullmatch(rep["id"])
                and entier(rep.get("fin"), 0, 2 ** 40) and isinstance(rep.get("nom"), str)):
            rep = None
        else:
            rep = {"id": rep["id"], "nom": nettoyer_nom(rep["nom"]), "fin": rep["fin"]}
        ids = {r["id"] for r in revs}
        faits = {k: v for k, v in (d.get("faits") if isinstance(d.get("faits"), dict) else {}).items()
                 if k in ids and isinstance(v, str) and len(v) <= 16}
        return {"minuteurs": mins, "reveils": revs, "repetition": rep, "faits": faits,
                "notifier": d.get("notifier") is True}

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

    # --- état publié ----------------------------------------------------------------------------------
    def status(self):
        now = self.sys.now()
        with self.lock:
            d = self._lire()
            s = dict(self.sonnerie) if self.sonnerie else None
        if s is not None:
            s["fin_auto"] = s["depuis"] + SONNERIE_MAX
        return {"minuteurs": [dict(m, reste_s=max(0, int(round(m["fin"] - now)))) for m in d["minuteurs"]],
                "reveils": [{"id": r["id"], "heure": r["heure"], "jours": list(r["jours"]), "nom": r["nom"],
                             "actif": r["actif"], "prochain": self.prochain(r, now)} for r in d["reveils"]],
                "repetition": {"nom": d["repetition"]["nom"], "fin": d["repetition"]["fin"]} if d["repetition"] else None,
                "sonnerie": s, "notifier": d["notifier"], "heure": int(now),
                "bornes": {"minuteurs": MAX_MINUTEURS, "reveils": MAX_REVEILS, "duree_max_s": DUREE_MAX,
                           "nom": NOM_MAX, "repetition_s": REPETITION_S, "sonnerie_s": SONNERIE_MAX}}

    # --- la route ---------------------------------------------------------------------------------------
    def agir(self, b):
        """Corps déjà décodé (dict). Lève ApiError(400/404/409). Renvoie (état, changé_pour_l_ecran)."""
        action = b.get("action")
        if not isinstance(action, str) or action not in ACTIONS:
            raise ApiError(400, "Action inconnue (minuteur, minuteur_annuler, reveil_regler, reveil_supprimer, "
                                "arreter, repeter, regler).", "action")
        en_trop = set(b) - {"action"} - ACTIONS[action]
        if en_trop:
            raise ApiError(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
        now = self.sys.now()
        ecran = False
        with self.lock:
            d = self._lire()
            if action == "minuteur":
                if not entier(b.get("duree_s"), DUREE_MIN, DUREE_MAX):
                    raise ApiError(400, "« duree_s » : un entier de 1 à %d secondes (24 h)." % DUREE_MAX, "duree_s")
                nom = lire_nom(b)
                if len(d["minuteurs"]) >= MAX_MINUTEURS:
                    raise ApiError(409, "Déjà %d minuteurs en cours : annule-en un d'abord." % MAX_MINUTEURS, "plein")
                d["minuteurs"].append({"id": self._nouvel_id(d), "nom": nom, "fin": int(now) + b["duree_s"],
                                       "duree_s": b["duree_s"]})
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
                self._ecrire(d)
                self._taire()
                ecran = True
            else:                                            # regler
                if not isinstance(b.get("notifier"), bool):
                    raise ApiError(400, "« notifier » doit valoir vrai ou faux.", "notifier")
                d["notifier"] = b["notifier"]
                self._ecrire(d)
        if action in ("arreter", "repeter"):
            self._rallumer_selon_nuit()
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
            r = {"id": self._nouvel_id(d), "heure": b["heure"], "jours": [], "nom": "", "actif": True, "modifie": 0}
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

    def _rallumer(self):
        """L'écran doit se voir : rétroéclairage (écran tactile DSI, sysfs, comme un appui) et sortie HDMI (le hub écrit
        « jour » dans /run/ydz/ecran-nuit, que le guetteur du kiosque lit déjà). Aucune commande nouvelle."""
        try:
            self.hub.screen.activity()
        except Exception:
            pass
        self._rallumer_selon_nuit()

    def _rallumer_selon_nuit(self):
        try:
            self.hub.maison._ecrire_nuit()
        except Exception:
            pass

    def sonne(self):
        """Pour maison._ecrire_nuit : vrai tant qu'une sonnerie est en cours (l'écran reste allumé, même la nuit)."""
        return self.sonnerie is not None

    def _annoncer(self, d, son):
        texte = ("Minuteur terminé" if son["type"] == "minuteur" else "Réveil sonné") + (" : %s" % son["nom"] if son["nom"] else "")
        try:
            if d["notifier"]:
                self.hub.alerte("horloge", "info", texte, ui=False)          # canal habituel (+ journal, par le relais)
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
        nouvelle, manques = None, 0
        with self.lock:
            d = self._lire()
            change = False
            for m in list(d["minuteurs"]):
                if m["fin"] <= now:
                    d["minuteurs"].remove(m)
                    change = True
                    if now - m["fin"] <= RETARD_MINUTEUR:
                        nouvelle = self._sonner(m["id"], "minuteur", m["nom"], now)
                    else:
                        manques += 1
            rep = d["repetition"]
            if rep and rep["fin"] <= now:
                d["repetition"] = None
                change = True
                if now - rep["fin"] <= RETARD_MINUTEUR:
                    nouvelle = self._sonner(rep["id"], "reveil", rep["nom"], now)
            for r in d["reveils"]:
                if not r["actif"]:
                    continue
                for k in (0, 1):                             # aujourd'hui, et hier (réveil de 23:59 vu à 00:01)
                    c = cible_locale(midi(now, -k), r["heure"])
                    if not c <= now < c + FENETRE_REVEIL or c <= r["modifie"]:
                        continue
                    lt = time.localtime(c)
                    if r["jours"] and JOURS[lt.tm_wday] not in r["jours"]:
                        continue
                    cle = "%04d-%02d-%02d %s" % (lt.tm_year, lt.tm_mon, lt.tm_mday, r["heure"])
                    if d["faits"].get(r["id"]) == cle:
                        continue
                    d["faits"][r["id"]] = cle
                    if not r["jours"]:
                        r["actif"] = False                   # une seule fois : il s'éteint après avoir sonné
                    change = True
                    nouvelle = self._sonner(r["id"], "reveil", r["nom"], now)
            if change:
                self._ecrire(d)                              # au déclenchement seulement
            fini = self.sonnerie is not None and self.sys.monotonic() - self._sonne_mono >= SONNERIE_MAX
            if fini:
                self._taire()
            en_cours = self.sonnerie is not None
        if manques:
            try:
                self.hub.activite.auto("Minuteur échu pendant l'arrêt de la tour : il n'a pas sonné", ok=False,
                                       categorie="horloge", niveau="warn")
            except Exception:
                pass
        if nouvelle:
            self._annoncer(d, nouvelle)
            self._rallumer()
        elif en_cours:
            try:
                self.hub.screen.activity()                   # la veille de l'écran ne coupe pas une sonnerie
            except Exception:
                pass
        elif fini:
            self._rallumer_selon_nuit()

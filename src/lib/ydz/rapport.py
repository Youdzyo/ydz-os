"""Rapport du mois (1.0.60) : le bilan d'un mois de la tour, le 1er du mois suivant.

Tout vient de ce que le démon voit DÉJÀ ; seulement des nombres et des libellés fixes, aucun texte venu d'ailleurs :
  - données 4G : le compteur de 1.0.59 (donnees.py) garde déjà 12 mois (octets reçus et envoyés par mois) : lu tel quel,
    rapporté au forfait réglé (si la période du forfait ne commence pas le 1er, la part est une approximation : dit) ;
  - le reste n'est pas gardé assez longtemps ailleurs (historique : 7 jours ; journal d'activité : 2000 lignes ; état de
    la sauvegarde : la dernière seulement) : un PETIT CUMUL MENSUEL est tenu ici, sous la clé « rapport » de l'état :
      fonctionnement      secondes où le démon tournait (relevé chaque minute, écart borné à 2 minutes) ;
      redémarrages        changement de /proc/sys/kernel/random/boot_id au démarrage du démon (Pi redémarré) ;
      température         somme, nombre et maximum de la température du Pi le plus chaud, une fois par minute ;
      sauvegardes         réussies, ratées, vérifiées (sauvegarde.py appelle compter) ;
      mises à jour        de YDZ OS installées : version plus récente au démarrage du démon que celle notée ;
      alertes             par niveau (critique, attention, information), comptées au passage dans Hub.alerte ;
      apps                installées ou retirées : la liste des apps de chaque Pi EN LIGNE comparée minute après
                          minute (un Pi hors ligne ne « retire » rien) ;
      agents              missions d'équipe et tâches d'agents terminées (agents.py appelle compter) ;
      appareils inconnus  vus pour la première fois sur le réseau (voisins.py appelle compter).
    12 mois gardés, quelques nombres par mois. Écriture de l'état AU PLUS une fois par jour (le premier relevé d'un
    nouveau jour, donc aussi au changement de mois ; jamais dans l'heure qui suit le démarrage du démon), plus à
    l'arrêt du démon. Un démon tué perd au plus la journée en
    cours des compteurs (pas le mois).

Alerte : le 1er du mois, à partir de 09:00 (1.0.64 : jusqu'au 3 si la tour était éteinte), « Le rapport de novembre est prêt » (type « rapport », niveau info, une
fois : le mois annoncé est noté ; budget de notifications à part, voir notifs.Limiteur). Le même jour, /api/etat porte
un aperçu (bloc du rapport du matin).

État persisté abîmé (fichier modifié à la main) : chaque nombre est revérifié (entier ou décimal fini, borné) ; ce qui
ne passe pas retombe à zéro, un mois illisible est oublié. Rien n'est jamais exécuté.

1.0.64 (rapports et historique) :
  - 13 MOIS gardés au lieu de 12 (le même mois de l'an dernier sert de comparaison : « par rapport à décembre 2025 »).
    Migration douce : un état 1.0.63 (12 mois) est relu tel quel, rien n'est perdu ; le 13e mois s'ajoute au mois
    suivant. /api/rapport montre toujours les 12 derniers mois finis ; chaque mois porte « an_dernier » (le même mois
    un an plus tôt) seulement s'il est gardé : jamais de zéro inventé.
  - RAPPORT DE LA SEMAINE (semaine ISO, du lundi 00:00 au dimanche 23:59, heure locale de la tour) : les mêmes cumuls
    que le mois, plus les rappels (affichés, faits, manqués : quotidien.py appelle compter), et les données 4G de la
    semaine (somme des jours gardés par donnees.py). 8 semaines gardées, sous la même clé « rapport » de l'état (donc
    écrites avec elle, au plus une fois par jour). Mêmes garde-fous d'horloge que le mois (pas de semaine fantôme, une
    semaine archivée n'est jamais écrasée). Le lundi à partir de 08:00 : « Le rapport de la semaine est prêt » (type
    « rapport_semaine », cochée par défaut comme celle du mois, même budget de notifications) et un aperçu dans le
    rapport du matin du lundi (bloc « rapport_semaine » de /api/etat). Lu par GET /api/rapport/semaine (lecture).
  - Annonces : notées SUR LE DISQUE avant d'être envoyées (A64-01 : une coupure de courant ne les rejoue pas ; une
    écriture de plus par semaine et par mois). Tour éteinte le lundi (ou le 1er) : l'annonce part au premier tour de
    boucle jusqu'au mercredi inclus (jusqu'au 3 du mois), une seule fois (A64-06).
  - Rappels manqués : seulement des cartes AFFICHÉES puis remplacées sans « Fait » (A64-12). Un rappel jamais affiché
    (tour éteinte plus de 12 h) n'est dans aucun des trois nombres ; le journal d'activité le dit.

Horloge qui saute, ce qui est corrigé et ce qui ne l'est pas (A64-05) :
  - saut bref en avant : l'archive la plus vieille, écartée pendant le saut, est gardée de côté en mémoire et reprend sa
    place au retour (perdue seulement si le démon redémarre PENDANT le saut) ; une annonce faite trop tôt est oubliée,
    donc refaite au vrai moment, sur la période complète ;
  - LIMITE CONNUE, recul bref dans la période d'avant : les compteurs de la période en cours passent dans le rapport de la
    période d'avant (même déjà annoncé) et la période en cours repart de zéro. Le code ne peut pas distinguer ce recul
    d'un saut en avant qui vient d'être corrigé, où ce report est juste. Rien n'est perdu, mais c'est rangé une période
    trop tôt ; si l'on est encore dans les jours d'annonce, ce rapport, qui a changé, est annoncé de nouveau.
"""
import datetime
import re
import threading
import time

from . import config

CLE = "rapport"
MOIS_GARDES = 13                  # 1.0.64 : 13 (le même mois de l'an dernier) ; 12 en 1.0.60 à 1.0.63
MOIS_AFFICHES = 12                # /api/rapport : les 12 derniers mois finis (le 13e sert à la comparaison)
SEMAINES_GARDEES = 8              # 1.0.64 : rapport de la semaine
HEURE_ANNONCE_SEMAINE = 8         # le lundi, à partir de 08:00
JOUR_MAX_ANNONCE = 3              # A64-06 : tour éteinte le 1er : annonce possible jusqu'au 3 du mois inclus
JOUR_MAX_ANNONCE_SEMAINE = 2      # A64-06 : tour éteinte le lundi : jusqu'au mercredi inclus (tm_wday, lundi = 0)
RESERVE_MAX = 4                   # A64-05 : archives écartées gardées de côté (mémoire), par type de période
RELEVE_S = 60                     # un relevé par minute
ECART_MAX_S = 120                 # écart compté au plus entre deux relevés (démon suspendu, horloge qui saute)
HEURE_ANNONCE = 9
BOOT = "/proc/sys/kernel/random/boot_id"
COMPTEURS = ("redemarrages", "sauvegardes_ok", "sauvegardes_ratees", "sauvegardes_verifiees", "maj_ydz",
             "alertes_crit", "alertes_warn", "alertes_info", "apps_installees", "apps_retirees", "missions",
             "taches_agents", "inconnus")
COMPTEURS_SEMAINE = COMPTEURS + ("rappels_affiches", "rappels_faits", "rappels_manques")   # 1.0.64
MAX_COMPTEUR = 10 ** 9
SEMAINE_MIN = "2024-W01"          # même borne que les mois (horloge pas réglée)
MOIS_MIN = "2024-01"              # A60-08 : avant, l'horloge n'est pas réglée (Pi sans pile) : jamais archivé
NOMS_MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre")
RE_MOIS = re.compile(r"(19|20)\d\d-(0[1-9]|1[0-2])")
RE_JOUR = re.compile(r"(19|20)\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])")
RE_SEMAINE = re.compile(r"(19|20)\d\d-W(0[1-9]|[1-4]\d|5[0-3])")
RE_BOOT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
RE_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")
RE_APP = re.compile(r"[a-z0-9-]{1,40}")
RE_NOEUD = re.compile(r"[a-z0-9-]{1,32}")


def mois_de(t):
    return time.strftime("%Y-%m", time.localtime(t))


def nom_mois(cle, annee=False):
    a, m = cle.split("-")
    return "%s %s" % (NOMS_MOIS[int(m) - 1], a) if annee else NOMS_MOIS[int(m) - 1]


def mois_precedent(cle):
    a, m = int(cle[:4]), int(cle[5:7])
    return "%04d-%02d" % ((a, m - 1) if m > 1 else (a - 1, 12))


def mois_an_dernier(cle):
    """1.0.64 : le même mois, un an plus tôt (« 2026-12 » -> « 2025-12 »)."""
    return "%04d-%s" % (int(cle[:4]) - 1, cle[5:7])


def debut_mois(cle):
    """Epoch du 1er du mois à 00:00, heure locale de la tour."""
    return int(time.mktime((int(cle[:4]), int(cle[5:7]), 1, 0, 0, 0, 0, 0, -1)))


def fin_mois(cle):
    a, m = int(cle[:4]), int(cle[5:7])
    return debut_mois("%04d-%02d" % ((a, m + 1) if m < 12 else (a + 1, 1)))


# --- 1.0.64 : semaines ISO (lundi -> dimanche, heure locale de la tour) -------------------------------------------
def _cle_semaine(d):
    a, w, _ = d.isocalendar()
    return "%04d-W%02d" % (a, w)


def semaine_de(t):
    """« 2026-W50 » : la semaine ISO de l'instant `t` (heure locale). Le 31 décembre peut être en W01 de l'année
    suivante, le 1er janvier en W52 ou W53 de l'année d'avant : c'est la règle ISO, suivie telle quelle."""
    return _cle_semaine(datetime.date.fromtimestamp(t))


def semaine_valide(cle):
    """La clé existe vraiment (W53 seulement les années qui en ont une)."""
    if not isinstance(cle, str) or not RE_SEMAINE.fullmatch(cle):
        return False
    try:
        datetime.date.fromisocalendar(int(cle[:4]), int(cle[6:8]), 1)
        return True
    except ValueError:
        return False


def lundi_de(cle):
    return datetime.date.fromisocalendar(int(cle[:4]), int(cle[6:8]), 1)


def _minuit(d):
    return int(time.mktime((d.year, d.month, d.day, 0, 0, 0, 0, 0, -1)))


def debut_semaine(cle):
    """Epoch du lundi à 00:00, heure locale (changement d'heure compris : mktime le règle)."""
    return _minuit(lundi_de(cle))


def fin_semaine(cle):
    return _minuit(lundi_de(cle) + datetime.timedelta(days=7))


def semaine_precedente(cle):
    return _cle_semaine(lundi_de(cle) - datetime.timedelta(days=7))


def jours_semaine(cle):
    """Les 7 dates « AAAA-MM-JJ » de la semaine (clés des jours du compteur de données)."""
    l0 = lundi_de(cle)
    return [(l0 + datetime.timedelta(days=i)).isoformat() for i in range(7)]


class Periode:
    """Ce qui distingue un mois d'une semaine : le reste (cumuls, horloge qui ment, rangement) est commun."""

    def __init__(self, champ, cle_de, debut, fin, garde, mini, compteurs, valide, jours, courant, archives, annonce):
        self.champ, self.cle_de, self.debut, self.fin = champ, cle_de, debut, fin
        self.garde, self.mini, self.compteurs, self.valide = garde, mini, compteurs, valide
        self.jours, self.courant, self.archives, self.annonce = jours, courant, archives, annonce


MOIS = Periode("mois", mois_de, debut_mois, fin_mois, MOIS_GARDES, MOIS_MIN, COMPTEURS,
               lambda c: isinstance(c, str) and bool(RE_MOIS.fullmatch(c)), 32, "courant", "mois", "annonce")
SEMAINE = Periode("semaine", semaine_de, debut_semaine, fin_semaine, SEMAINES_GARDEES, SEMAINE_MIN, COMPTEURS_SEMAINE,
                  semaine_valide, 8, "semaine", "semaines", "annonce_semaine")


def _entier(v, lo=0, hi=MAX_COMPTEUR):
    return type(v) is int and lo <= v <= hi


def _decimal(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and lo <= v <= hi


def _version(v):
    try:
        return tuple(int(x) for x in v.split("."))
    except (AttributeError, ValueError):
        return None


def nouvelle_periode(p, cle, debut):
    r = {p.champ: cle, "debut": int(debut), "vu_s": 0, "temp_s": 0.0, "temp_n": 0, "temp_max": None}
    r.update({k: 0 for k in p.compteurs})
    return r


def nouveau_mois(cle, debut):
    return nouvelle_periode(MOIS, cle, debut)


def ajouter_temp(rec, p, somme, n):
    """A64-04 : `n` relevés de température (de somme `somme`) ajoutés à `rec`. Plafond de relevés atteint : la somme ne
    monte plus non plus (sinon la moyenne dépasserait le maximum). Ce qui ne tient qu'en partie est pris au prorata."""
    pris = min(n, max(0, p.jours * 1440 - rec["temp_n"]))
    if pris > 0:
        rec["temp_s"] += somme if pris == n else somme * pris / n
        rec["temp_n"] += pris


def fusionner(rec, autre, p=MOIS):
    """B60-08 : ajoute les compteurs de `autre` (une période tenue par erreur) à `rec`, bornés."""
    for k in p.compteurs:
        rec[k] = min(MAX_COMPTEUR, rec.get(k, 0) + autre.get(k, 0))
    rec["vu_s"] = min(p.jours * 86400, rec["vu_s"] + autre.get("vu_s", 0))
    ajouter_temp(rec, p, autre.get("temp_s", 0.0), autre.get("temp_n", 0))
    if autre.get("temp_max") is not None:
        rec["temp_max"] = autre["temp_max"] if rec["temp_max"] is None else max(rec["temp_max"], autre["temp_max"])
    return rec


def propre_periode(p, cle, v, fini=False):
    """Une période relue de l'état : chaque champ revérifié, None si elle est illisible."""
    if not p.valide(cle) or not isinstance(v, dict):
        return None
    d0 = p.debut(cle)
    r = nouvelle_periode(p, cle, v["debut"] if _entier(v.get("debut"), d0, p.fin(cle)) else d0)
    r["vu_s"] = v["vu_s"] if _entier(v.get("vu_s"), 0, p.jours * 86400) else 0
    r["temp_n"] = v["temp_n"] if _entier(v.get("temp_n"), 0, p.jours * 1440) else 0
    r["temp_s"] = float(v["temp_s"]) if _decimal(v.get("temp_s"), 0, 150.0 * p.jours * 1440) and r["temp_n"] else 0.0
    r["temp_max"] = float(v["temp_max"]) if _decimal(v.get("temp_max"), -50, 150) else None
    for k in p.compteurs:
        r[k] = v[k] if _entier(v.get(k)) else 0
    if fini:
        r["donnees_o"] = v["donnees_o"] if _entier(v.get("donnees_o"), 0, 10 ** 15) else None
        if p is MOIS:
            r["forfait_go"] = v["forfait_go"] if _entier(v.get("forfait_go"), 1, 1000) else None
    return r


def propre_mois(cle, v, fini=False):
    return propre_periode(MOIS, cle, v, fini)


class Rapport:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.lock = threading.RLock()
        self.ecritures = 0                 # écritures de l'état (essais)
        self._releve = None                # horloge monotone du dernier relevé
        self._sale = False
        self._reserve = {MOIS.archives: {}, SEMAINE.archives: {}}   # A64-05 : archives écartées, reprises après un saut
        self._demarre = self.sys.monotonic()   # première écriture au plus tôt une heure après le démarrage (sauf l'arrêt)
        self.d = self._charger()
        now = self.sys.now()
        with self.lock:
            self._changer_de_periode(MOIS, now)
            self._changer_de_periode(SEMAINE, now)
            self._demarrage()

    # --- état -------------------------------------------------------------------------------------
    def _charger(self):
        brut = self.state.get(CLE)
        brut = brut if isinstance(brut, dict) else {}
        now = self.sys.now()
        out = {}
        for p in (MOIS, SEMAINE):
            bc = brut.get(p.courant)
            c = propre_periode(p, bc.get(p.champ) if isinstance(bc, dict) else None, bc)
            archives = {}
            vus = brut.get(p.archives) if isinstance(brut.get(p.archives), dict) else {}
            for k, v in list(vus.items())[:100]:
                r = propre_periode(p, k, v, fini=True)
                if r is not None and k >= p.mini:
                    archives[k] = r
            # 1.0.64 : migration douce (un état 1.0.63 a 12 mois : tous gardés, rien n'est perdu)
            out[p.courant] = c or nouvelle_periode(p, p.cle_de(now), now)
            out[p.archives] = dict(sorted(archives.items())[-p.garde:])
        apps = {}
        va = brut.get("apps") if isinstance(brut.get("apps"), dict) else {}
        for n, l in list(va.items())[:16]:
            if isinstance(n, str) and RE_NOEUD.fullmatch(n) and isinstance(l, list):
                apps[n] = sorted({x for x in l[:64] if isinstance(x, str) and RE_APP.fullmatch(x)})
        b, v = brut.get("boot"), brut.get("version")
        a, j, a_s = brut.get("annonce"), brut.get("jour_ecrit"), brut.get("annonce_semaine")
        out.update({"apps": apps,
                    "boot": b if isinstance(b, str) and RE_BOOT.fullmatch(b) else None,
                    "version": v if isinstance(v, str) and RE_VERSION.fullmatch(v) else None,
                    "annonce": a if isinstance(a, str) and RE_MOIS.fullmatch(a) else None,
                    "annonce_semaine": a_s if semaine_valide(a_s) else None,
                    "jour_ecrit": j if isinstance(j, str) and RE_JOUR.fullmatch(j) else None})
        return out

    def _demarrage(self):
        """(sous self.lock) Pi redémarré (boot_id changé) ; YDZ OS mis à jour (version plus récente que la notée)."""
        b = (self.sys.read(BOOT, "") or "").strip()
        if RE_BOOT.fullmatch(b):
            if self.d["boot"] and self.d["boot"] != b:
                self._ajouter("redemarrages", 1)
            if self.d["boot"] != b:
                self.d["boot"] = b             # noté avec la prochaine écriture (une première fois : rien de pressé)
        v = config.version()
        if RE_VERSION.fullmatch(v or ""):
            avant = _version(self.d["version"]) if self.d["version"] else None
            if avant is not None and _version(v) > avant:
                self._ajouter("maj_ydz", 1)
            if self.d["version"] != v:
                self.d["version"] = v

    def _changer_de_mois(self, now):
        return self._changer_de_periode(MOIS, now)

    def _changer_de_periode(self, p, now):
        """(sous self.lock) La période (mois ou semaine) a changé : la courante est rangée (avec ses données 4G), une
        nouvelle commence. A60-08 / B60-08 : l'horloge peut mentir un moment (Pi sans pile avant NTP, réglage faux,
        horloge qui recule).
          - heure d'avant 2024 : rien ne change (l'horloge n'est pas réglée) ;
          - période courante enregistrée d'avant 2024, ou PLUS RÉCENTE que la réelle (saut dans le futur, retour en
            arrière) : ses compteurs sont reportés sur la période réelle ; si la période réelle avait été archivée
            entre-temps (à tort, pendant le saut), cette archive est rouverte et fusionnée (rien n'est perdu ni compté
            deux fois). Un saut bref ne laisse donc aucune période fantôme ;
          - une période déjà archivée n'est jamais écrasée ;
          - un saut en avant de plusieurs semaines (ou mois) ne crée pas les périodes sautées : seule la période
            courante est rangée, les autres n'existent pas (aucun zéro inventé)."""
        cle = p.cle_de(now)
        c = self.d[p.courant]
        ancienne = c[p.champ]
        if ancienne == cle or cle < p.mini:
            return False
        arch = self.d[p.archives]
        if ancienne < p.mini or ancienne > cle:
            base = arch.pop(cle, None)
            if base:
                # A64-05 : l'archive rouverte n'était pas finie. Si elle a déjà été annoncée, elle le sera au vrai moment ;
                # et la plus vieille archive, écartée pour lui faire de la place, revient
                if self.d[p.annonce] == cle:
                    self.d[p.annonce] = None
                self._reprendre(p, arch)
            rec = nouvelle_periode(p, cle, max(p.debut(cle), min(int(now), p.fin(cle))))
            if base:
                rec.update({k: v for k, v in base.items() if k in rec})
                rec[p.champ] = cle
            fusionner(rec, c, p)
            self.d[p.courant] = rec
            self._sale = True
            return True
        if ancienne not in arch:
            fini = dict(c)
            fini.update(self._donnees(ancienne) if p is MOIS else self._donnees_semaine(ancienne))
            arch[ancienne] = fini
            self._elaguer(p, arch)
        self.d[p.courant] = nouvelle_periode(p, cle, max(p.debut(cle), min(int(now), p.fin(cle))))
        self._sale = True
        return True

    def _elaguer(self, p, arch):
        """(sous self.lock) Garde les `p.garde` archives les plus récentes. A64-05 : celles qui partent restent de côté en
        mémoire (jamais sur le disque) : si ce changement de période venait d'un saut d'horloge, _reprendre les rend."""
        tri = sorted(arch.items())
        reserve = self._reserve[p.archives]
        reserve.update(tri[:-p.garde])
        self._reserve[p.archives] = dict(sorted(reserve.items())[-RESERVE_MAX:])
        self.d[p.archives] = dict(tri[-p.garde:])

    def _reprendre(self, p, arch):
        """(sous self.lock) Après un retour en arrière : les archives écartées reprennent les places libres (les plus
        récentes d'abord)."""
        reserve = self._reserve[p.archives]
        while reserve and len(arch) < p.garde:
            k = max(reserve)
            arch.setdefault(k, reserve.pop(k))

    def _donnees(self, cle):
        """Octets du mois (compteur de données 4G, reçus + envoyés) et forfait réglé à ce moment."""
        out = {"donnees_o": None, "forfait_go": None}
        d = getattr(self.hub, "donnees", None)
        if d is None:
            return out
        try:
            with d.lock:
                v = d.c["mois"].get(cle)
            if v:
                out["donnees_o"] = int(v[0]) + int(v[1])
            f = d.reglages().get("forfait_go")
            out["forfait_go"] = f if _entier(f, 1, 1000) else None
        except Exception:
            pass
        return out

    def _donnees_semaine(self, cle):
        """1.0.64 : octets de la semaine = somme des jours gardés par le compteur de données (30 jours). Aucun jour
        connu : None (jamais un zéro trompeur)."""
        out = {"donnees_o": None}
        d = getattr(self.hub, "donnees", None)
        if d is None:
            return out
        try:
            with d.lock:
                vals = [d.c["jours"].get(j) for j in jours_semaine(cle)]
            vals = [v for v in vals if v]
            if vals:
                out["donnees_o"] = min(10 ** 15, sum(int(v[0]) + int(v[1]) for v in vals))
        except Exception:
            pass
        return out

    def _ajouter(self, cle, n):
        for p in (MOIS, SEMAINE):
            if cle in p.compteurs:
                c = self.d[p.courant]
                c[cle] = min(MAX_COMPTEUR, c.get(cle, 0) + n)
        self._sale = True

    def sauver(self, force=False, en_plus=False):
        """Au plus une écriture par jour (le premier relevé d'un nouveau jour), plus l'arrêt du démon (force).
        `en_plus` (annonce, A64-01) : cette écriture ne remplace pas celle du jour, qui aura lieu à son heure : un démon
        tué ne perd jamais plus de compteurs à cause d'elle."""
        with self.lock:
            if not self._sale:
                return False
            jour = time.strftime("%Y-%m-%d", time.localtime(self.sys.now()))
            if not force and (self.d["jour_ecrit"] == jour or self.sys.monotonic() - self._demarre < 3600):
                return False
            if en_plus:
                jour = self.d["jour_ecrit"]
            self.d["jour_ecrit"] = jour
            out = {"v": 2, "courant": dict(self.d["courant"]), "mois": {k: dict(v) for k, v in self.d["mois"].items()},
                   "semaine": dict(self.d["semaine"]),
                   "semaines": {k: dict(v) for k, v in self.d["semaines"].items()},
                   "apps": {k: list(v) for k, v in self.d["apps"].items()}, "boot": self.d["boot"],
                   "version": self.d["version"], "annonce": self.d["annonce"],
                   "annonce_semaine": self.d["annonce_semaine"], "jour_ecrit": jour}
            try:
                self.state.set(CLE, out)
            except Exception:
                return False
            self._sale = False
            self.ecritures += 1
            return True

    # --- ce qui arrive ----------------------------------------------------------------------------
    def compter(self, cle, n=1):
        """Un événement (sauvegarde, mission, appareil inconnu, rappel…). Rien n'est écrit tout de suite."""
        if cle not in COMPTEURS_SEMAINE or not _entier(n, 1, 100000):
            return
        with self.lock:
            now = self.sys.now()
            self._changer_de_periode(MOIS, now)
            self._changer_de_periode(SEMAINE, now)
            self._ajouter(cle, n)

    def relayer(self, a):
        """Relais de Hub.alerte : chaque alerte compte, par niveau (pas le test, pas l'annonce des rapports eux-mêmes)."""
        if a.get("type") in ("test", "rapport", "rapport_semaine", "resume_soir", "bulletin", "echeance"):
            return None
        niveau = a.get("niveau")
        self.compter("alertes_crit" if niveau == "crit" else "alertes_warn" if niveau == "warn" else "alertes_info")
        return None

    def tick(self, nodes=None):
        """Boucle du hub (toutes les 2 s) : changement de mois et de semaine, un relevé par minute, écriture du jour,
        annonce du 1er (mois) et du lundi (semaine), notée sur le disque avant d'être envoyée."""
        now = self.sys.now()
        mono = self.sys.monotonic()
        annonce = annonce_s = None
        with self.lock:
            self._changer_de_periode(MOIS, now)
            self._changer_de_periode(SEMAINE, now)
            if self._releve is None or mono - self._releve >= RELEVE_S:
                if self._releve is not None:
                    ecart = int(min(ECART_MAX_S, max(0, mono - self._releve)))
                    for p in (MOIS, SEMAINE):
                        c = self.d[p.courant]
                        c["vu_s"] = min(p.jours * 86400, c["vu_s"] + ecart)
                    self._sale = True
                self._releve = mono
                self._relever(nodes or [])
            lt = time.localtime(now)
            prec = mois_precedent(self.d["courant"]["mois"])
            # A64-06 : le 1er à partir de 09:00 ; tour éteinte ce jour-là : au premier tour de boucle, jusqu'au 3
            quand = lt.tm_hour >= HEURE_ANNONCE if lt.tm_mday == 1 else lt.tm_mday <= JOUR_MAX_ANNONCE
            if quand and prec in self.d["mois"] and self.d["annonce"] != prec:
                self.d["annonce"], self._sale = prec, True
                annonce = prec
            cs = self.d["semaine"]["semaine"]
            prec_s = semaine_precedente(cs) if semaine_valide(cs) else None
            quand = lt.tm_hour >= HEURE_ANNONCE_SEMAINE if lt.tm_wday == 0 else lt.tm_wday <= JOUR_MAX_ANNONCE_SEMAINE
            if quand and cs == semaine_de(now) and prec_s in self.d["semaines"] and self.d["annonce_semaine"] != prec_s:
                self.d["annonce_semaine"], self._sale = prec_s, True
                annonce_s = prec_s
            if annonce or annonce_s:
                # A64-01 : sur le disque AVANT l'envoi. Démon tué entre les deux : au pire une annonce non envoyée,
                # jamais la même à chaque redémarrage
                self.sauver(force=True, en_plus=True)
        if annonce:
            try:
                self.hub.alerte("rapport", "info", "Le rapport de %s est prêt" % nom_mois(annonce),
                                cle_limite=("rapport", annonce))
            except Exception:
                pass
        if annonce_s:
            try:
                self.hub.alerte("rapport_semaine", "info", "Le rapport de la semaine est prêt",
                                cle_limite=("rapport_semaine", annonce_s))
            except Exception:
                pass
        self.sauver()

    def _relever(self, nodes):
        """(sous self.lock) Température du Pi le plus chaud ; apps installées ou retirées sur les Pi en ligne."""
        temps = [n.get("temp") for n in nodes if isinstance(n, dict) and n.get("en_ligne")]
        temps = [float(t) for t in temps if _decimal(t, -50, 150)]
        if temps:
            t = max(temps)
            for p in (MOIS, SEMAINE):
                c = self.d[p.courant]
                ajouter_temp(c, p, t, 1)
                c["temp_max"] = t if c["temp_max"] is None else max(c["temp_max"], t)
            self._sale = True
        for n in nodes[:16]:
            if not isinstance(n, dict) or not n.get("en_ligne") or not n.get("connu", True) \
                    or not n.get("verifie", True) or not isinstance(n.get("nom"), str) or not RE_NOEUD.fullmatch(n["nom"]):
                continue
            ids = sorted({a.get("id") for a in (n.get("apps") or [])[:64] if isinstance(a, dict)
                          and isinstance(a.get("id"), str) and RE_APP.fullmatch(a["id"])})
            avant = self.d["apps"].get(n["nom"])
            if avant is None:
                if len(self.d["apps"]) < 16:
                    self.d["apps"][n["nom"]], self._sale = ids, True
                continue
            plus, moins = len(set(ids) - set(avant)), len(set(avant) - set(ids))
            if plus:
                self._ajouter("apps_installees", plus)
            if moins:
                self._ajouter("apps_retirees", moins)
            if plus or moins:
                self.d["apps"][n["nom"]] = ids

    # --- lecture ----------------------------------------------------------------------------------
    @staticmethod
    def _commun(r, debut, duree):
        return {
            "debut": debut, "secondes": duree, "fonctionnement_s": r["vu_s"],
            "fonctionnement_pct": round(min(100.0, 100.0 * r["vu_s"] / duree), 1) if duree >= 3600 else None,
            "redemarrages": r["redemarrages"],
            "temp_moy": round(r["temp_s"] / r["temp_n"], 1) if r["temp_n"] else None,
            "temp_max": round(r["temp_max"], 1) if r["temp_max"] is not None else None,
            "sauvegardes": {"reussies": r["sauvegardes_ok"], "ratees": r["sauvegardes_ratees"],
                            "verifiees": r["sauvegardes_verifiees"]},
            "maj_ydz": r["maj_ydz"],
            "alertes": {"crit": r["alertes_crit"], "warn": r["alertes_warn"], "info": r["alertes_info"]},
            "apps": {"installees": r["apps_installees"], "retirees": r["apps_retirees"]},
            "missions": r["missions"], "taches_agents": r["taches_agents"], "inconnus": r["inconnus"],
        }

    def _sortie(self, r, jusqu_ici, now):
        cle = r["mois"]
        debut = max(debut_mois(cle), r["debut"])
        fin = min(int(now), fin_mois(cle)) if jusqu_ici else fin_mois(cle)
        duree = max(0, fin - debut)
        if jusqu_ici:
            don = self._donnees(cle)
        else:
            don = {"donnees_o": r.get("donnees_o"), "forfait_go": r.get("forfait_go")}
        part = None
        if don["donnees_o"] is not None and don["forfait_go"]:
            part = round(100.0 * don["donnees_o"] / (don["forfait_go"] * 1e9), 1)
        out = {"mois": cle, "nom": nom_mois(cle, annee=True), "jusqu_ici": jusqu_ici}
        out.update(self._commun(r, debut, duree))
        out["donnees"] = {"octets": don["donnees_o"], "forfait_go": don["forfait_go"], "part_pct": part}
        return out

    def _sortie_semaine(self, r, jusqu_ici, now):
        cle = r["semaine"]
        debut = max(debut_semaine(cle), r["debut"])
        fin = min(int(now), fin_semaine(cle)) if jusqu_ici else fin_semaine(cle)
        duree = max(0, fin - debut)
        don = self._donnees_semaine(cle) if jusqu_ici else {"donnees_o": r.get("donnees_o")}
        j = jours_semaine(cle)
        out = {"semaine": cle, "lundi": j[0], "dimanche": j[6], "jusqu_ici": jusqu_ici}
        out.update(self._commun(r, debut, duree))
        out["donnees"] = {"octets": don["donnees_o"]}
        out["rappels"] = {"affiches": r["rappels_affiches"], "faits": r["rappels_faits"], "manques": r["rappels_manques"]}
        jeux = getattr(self.hub, "jeux", None)                 # 1.0.70 : qui a joué sur le serveur (35 jours gardés)
        out["jeux"] = jeux.semaine(j) if jeux is not None else []
        return out

    def status(self):
        """GET /api/rapport : le mois en cours (jusqu'ici) et les 12 derniers mois finis, du plus récent au plus ancien.
        1.0.64 : chaque mois porte « an_dernier », le même mois un an plus tôt, seulement s'il est gardé (sinon None)."""
        now = self.sys.now()
        with self.lock:
            self._changer_de_periode(MOIS, now)
            c = dict(self.d["courant"])
            archives = {k: dict(v) for k, v in self.d["mois"].items()}
        mois = [v for _, v in sorted(archives.items(), reverse=True)][:MOIS_AFFICHES]

        def avec(r, jusqu_ici):
            out = self._sortie(r, jusqu_ici, now)
            a = archives.get(mois_an_dernier(r["mois"]))
            out["an_dernier"] = self._sortie(a, False, now) if a else None
            return out
        return {"courant": avec(c, True), "mois": [avec(m, False) for m in mois],
                "genere": int(now), "garde_mois": MOIS_GARDES}

    def status_semaine(self):
        """GET /api/rapport/semaine (1.0.64) : la semaine en cours (jusqu'ici) et les 8 dernières semaines finies."""
        now = self.sys.now()
        with self.lock:
            self._changer_de_periode(SEMAINE, now)
            c = dict(self.d["semaine"])
            sem = [dict(v) for _, v in sorted(self.d["semaines"].items(), reverse=True)][:SEMAINES_GARDEES]
        return {"courante": self._sortie_semaine(c, True, now),
                "semaines": [self._sortie_semaine(s, False, now) for s in sem],
                "genere": int(now), "garde_semaines": SEMAINES_GARDEES}

    def resume(self):
        """Pour /api/etat : le 1er du mois (le rapport du mois d'avant est prêt), un aperçu ; sinon presque rien."""
        now = self.sys.now()
        with self.lock:
            prec = mois_precedent(mois_de(now))
            r = self.d["mois"].get(prec)
            r = dict(r) if r else None
        pret = time.localtime(now).tm_mday == 1 and r is not None
        out = {"pret": pret, "mois": prec if r else None, "nom": nom_mois(prec) if r else None}
        if pret:
            out["apercu"] = self._sortie(r, False, now)
        return out

    def resume_semaine(self):
        """1.0.64, pour /api/etat : le lundi à partir de 08:00, un aperçu de la semaine écoulée (et la semaine d'avant,
        pour comparer) ; sinon presque rien."""
        now = self.sys.now()
        lt = time.localtime(now)
        prec = semaine_precedente(semaine_de(now))
        with self.lock:
            r = self.d["semaines"].get(prec)
            r = dict(r) if r else None
            av = self.d["semaines"].get(semaine_precedente(prec))
            av = dict(av) if av else None
        pret = lt.tm_wday == 0 and lt.tm_hour >= HEURE_ANNONCE_SEMAINE and r is not None
        out = {"pret": pret, "semaine": prec if r else None}
        if pret:
            out["apercu"] = self._sortie_semaine(r, False, now)
            out["avant"] = self._sortie_semaine(av, False, now) if av else None
        return out

"""Écran vivant (1.0.68) : messages, télécommande, carrousel, veilleuse et économiseur de l'écran de la tour.

Comme la musique et le minuteur, le démon ne dessine rien : il garde CE QUE l'écran doit montrer, l'interface dessine. Tout
passe par le bloc « ecran_vivant » de /api/etat (flux d'événements : l'écran suit en moins de 2 s) et par
GET/POST /api/ecran-vivant.

VOLATIL (jamais écrit sur la carte SD ; un redémarrage du démon oublie tout) :
  veille      « Mettre en veille » de la télécommande : jusqu'à un toucher, un ordre, une sonnerie, une alerte critique ou un
              message de Justin ; au plus tard à la prochaine fin de la nuit RÉGLÉE de l'écran (jamais à la fin d'un mode), ou après 12 heures. Écran à
              rétroéclairage : il s'éteint. Autre écran (HDMI) : un calque noir de la page, la sortie vidéo n'est JAMAIS coupée
              (un écran tactile dont la sortie est coupée pourrait ne plus rendre les touchers) ;
  messages    5 au plus, un seul affiché à la fois. D'un jeton Siri : 2 au plus par jeton, 4 pour tous, 15 minutes au plus, et ils laissent leur place
              à un message de Justin, qui passe aussi devant ceux qui attendent. Un texte de 120 caractères, nettoyé, jamais exécuté, échappé par la page.
              1 à 60 minutes (5 par défaut), ou jusqu'à ce qu'on le touche. La durée commence quand l'écran PEUT le montrer :
              écran en veille, en nuit (réglage ou mode), alerte critique, carte Wi-Fi : il attend, 12 heures au plus. Passé ce
              délai il n'est plus montré, et la page « Écran » le dit (`non_montres`), avec une ligne au journal.
              Il ne rallume jamais l'écran, sauf `reveiller` (session PIN exigée par la route, jamais un jeton), et la nuit
              dans la limite des 4 rallumages par heure de horloge.py ;
  tele        télécommande : la page demandée (liste FERMÉE), un décalage de pages, un numéro qui change à chaque ordre ;
  eveil       l'écran rallumé pendant sa nuit pour un message ou par la télécommande, jusqu'à une heure connue ;
  veilleuse   teinte et intensité (listes fermées), 15 min à 8 h. Elle rallume l'écran même la nuit : c'est son but, elle ne
              compte pas dans les rallumages.
Toutes ces durées se comptent à l'horloge MONOTONE : une heure murale qui saute ne les raccourcit ni ne les allonge.

PERSISTANT (clé « ecran_vivant », écrit seulement quand Justin change un réglage) :
  carrousel   actif, pages choisies, 30 s à 10 min par page (éteint par défaut) ;
  economiseur aucun (défaut), volets, etoiles ou aquarium, après 1 à 60 minutes sans toucher.

Journal d'activité : libellés FIXES, jamais le texte d'un message. La télécommande et la veilleuse n'y écrivent rien.
"""
import re
import secrets
import threading
import unicodedata

from .core import ApiError, effacable
from .horloge import DEBIT_FENETRE, DEBIT_MAX, RALLUMAGES_NUIT, RE_ID, RE_SALE, REMPLACE, entier

CLE = "ecran_vivant"
TEXTE_MAX, TEXTE_BRUT_MAX = 120, 1000
MESSAGES_MAX = 5
MINUTES_MESSAGE = (1, 60)
MINUTES_DEFAUT = 5
SIRI_MAX, SIRI_TOTAL, SIRI_MINUTES = 2, 4, 15    # messages venus d'un jeton : par jeton, pour tous (B68-06), et durée
ATTENTE_MAX_S = 12 * 3600                 # un message que l'écran n'a pas pu montrer : l'expéditeur l'apprend (`non_montres`)
NON_MONTRES_MAX = 5
VEILLE_MAX_S = 12 * 3600                  # veille posée par la télécommande : jamais plus longtemps
PAGES_TELE = ("accueil", "cadre", "scene", "agenda", "musique", "veilleuse", "courses", "pomodoro", "jeux", "routines")     # 1.0.69 ; 1.0.70 : jeux ; 1.0.71 : routines
PAGES_PRIVEES = ("agenda", "courses", "pomodoro", "jeux", "routines")      # jamais en mode Invités
COMMANDES = ("page", "suivante", "precedente", "auto", "veille", "allumer", "luminosite")
EVEIL_TELE_S = 10 * 60                    # « rallumer » pendant la nuit de l'écran : 10 minutes
PAGES_CARROUSEL = ("accueil", "cadre", "scene", "agenda", "meteo", "courses")
CARROUSEL_S = (30, 600)
TEINTES = ("bougie", "ambre", "peche", "corail", "rose", "miel")
INTENSITES = ("faible", "moyenne", "forte")
VEILLEUSE_MIN = (15, 480)
VEILLEUSE_DEFAUT = 30
ECONOMISEURS = ("aucun", "volets", "etoiles", "aquarium")
ECONOMISEUR_MIN = (1, 60)
PRESENT_S = 20                            # l'écran donne signe de vie au moins toutes les 15 s (flux ou veille)
ACTIONS = {
    "message": {"texte", "minutes", "reveiller"},
    "message_fermer": {"id"},
    "message_vu": {"id"},                 # « Compris » : un message jamais montré est retiré de la liste
    "tele": {"commande", "page", "valeur"},
    "veilleuse": {"teinte", "intensite", "minutes"},
    "veilleuse_arreter": set(),
    "regler": {"carrousel", "economiseur"},
}
SANS_JOURNAL = ("tele", "veilleuse", "veilleuse_arreter")       # aucune écriture, pas même une ligne de journal
DEFAUT_CARROUSEL = {"actif": False, "pages": ["accueil", "scene"], "duree_s": 60}
DEFAUT_ECONOMISEUR = {"type": "aucun", "minutes": 5}


def nettoyer_texte(v, maxi, quoi="texte", brut=TEXTE_BRUT_MAX):
    """Un texte à afficher : sans contrôle, ni caractère invisible ou de balisage, sans empilement de signes ; espaces
    resserrés. Trop long : refusé, jamais coupé en silence. Lève ApiError(400)."""
    if not isinstance(v, str) or len(v) > brut:
        raise ApiError(400, "Un texte de %d caractères au plus." % maxi, quoi)
    t = re.sub(r"[\t\n\r\v\f\u2028\u2029]+", " ", v)
    t = RE_SALE.sub("", t).translate(REMPLACE)
    out, marques = [], 0
    for c in unicodedata.normalize("NFC", t):
        cat = unicodedata.category(c)
        if cat in ("Cs", "Co", "Cn", "Cf", "Cc"):
            continue
        marques = marques + 1 if cat in ("Mn", "Me") else 0
        if marques <= 2:                                     # deux signes au plus sur une lettre
            out.append(c)
    t = " ".join("".join(out).split())
    if len(t) > maxi:
        raise ApiError(400, "Trop long : %d caractères au plus." % maxi, quoi)
    if not any(unicodedata.category(c)[0] in "LNPS" and c not in "\u3164\u115f\u1160\uffa0\u2800" for c in t):
        raise ApiError(400, "Écris un texte.", quoi)
    return t


class Debit:
    """Demandes par minute et par client (30 par défaut), en mémoire, 64 clients suivis au plus."""

    def __init__(self, mono, maxi=DEBIT_MAX, fenetre=DEBIT_FENETRE):
        self.mono, self.maxi, self.fenetre, self.vus = mono, maxi, fenetre, {}

    def compter(self, client, message="Trop de demandes d'un coup : attends une minute."):
        if client is None:                                   # appel interne
            return
        t = self.mono()
        for k in [k for k, v in self.vus.items() if not v or t - v[-1] >= self.fenetre]:
            del self.vus[k]
        l = self.vus.setdefault(str(client)[:64], [])
        l[:] = [x for x in l if t - x < self.fenetre]
        if len(l) >= self.maxi:
            raise ApiError(429, message, "trop_vite")
        if len(self.vus) > 64:
            del self.vus[min(self.vus, key=lambda k: self.vus[k][-1] if self.vus[k] else 0)]
        l.append(t)


def champs(b, actions):
    """L'action d'un corps, si elle est connue et n'a aucun champ en trop."""
    if not isinstance(b, dict):
        raise ApiError(400, "Corps invalide.", "champ")
    a = b.get("action")
    if not isinstance(a, str) or a not in actions:
        raise ApiError(400, "Action inconnue (%s)." % ", ".join(actions), "action")
    en_trop = set(b) - {"action"} - actions[a]
    if en_trop:
        raise ApiError(400, "Champ non permis : %s." % ", ".join(sorted(str(k)[:20] for k in en_trop)[:3]), "champ")
    return a


class EcranVivant:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.file = []                    # messages, dans l'ordre d'arrivée ; le premier est (ou sera) affiché
        self.tele = {"n": 0, "page": None, "decal": 0}
        self.eveil = None                 # {"message": id ou None, "fin": monotone}
        self.veilleuse = None             # {"id", "teinte", "intensite", "minutes", "fin": monotone}
        self.critique = False             # une alerte critique est en cours (vu par le dernier instantané du hub)
        self.veille = None                # fin (monotone) de la veille posée par la télécommande
        self._de_nuit = False             # la nuit RÉGLÉE était en cours au dernier passage (pour voir le matin)
        self.non_montres = []             # [{id, texte, quand}] : attente trop longue, à dire à l'expéditeur
        self._passage = self.sys.monotonic()
        self._vu = None                   # dernier signe de vie de l'écran (monotone)
        self._avant = self._pose = None   # veille de l'écran avant de l'avoir tenu allumé, et ce qu'on a posé
        self.debit = Debit(self.sys.monotonic)

    # ------------------------------------------------------------------------------------- réglages persistants
    def reglages(self):
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        c = d.get("carrousel") if isinstance(d.get("carrousel"), dict) else {}
        e = d.get("economiseur") if isinstance(d.get("economiseur"), dict) else {}
        pages = [p for p in PAGES_CARROUSEL if isinstance(c.get("pages"), list) and p in c["pages"]]
        return {"carrousel": {"actif": c.get("actif") is True and len(pages) > 1,
                              "pages": pages or list(DEFAUT_CARROUSEL["pages"]),
                              "duree_s": c["duree_s"] if entier(c.get("duree_s"), *CARROUSEL_S) else 60},
                "economiseur": {"type": e.get("type") if e.get("type") in ECONOMISEURS else "aucun",
                                "minutes": e["minutes"] if entier(e.get("minutes"), *ECONOMISEUR_MIN) else 5}}

    def _regler(self, b):
        r = self.reglages()
        if not set(b) - {"action"}:
            raise ApiError(400, "Rien à régler.", "champ")
        for bloc, permis in (("carrousel", {"actif", "pages", "duree_s"}), ("economiseur", {"type", "minutes"})):
            if bloc not in b:
                continue
            v = b[bloc]
            if not isinstance(v, dict) or not v or set(v) - permis:
                raise ApiError(400, "Réglage « %s » invalide." % bloc, bloc)
            r[bloc].update(v)
        c, e = r["carrousel"], r["economiseur"]
        if not isinstance(c["actif"], bool):
            raise ApiError(400, "« actif » doit valoir vrai ou faux.", "actif")
        p = c["pages"]
        if not isinstance(p, list) or not p or any(not isinstance(x, str) or x not in PAGES_CARROUSEL for x in p) \
                or len(set(p)) != len(p):
            raise ApiError(400, "Pages du carrousel : %s." % ", ".join(PAGES_CARROUSEL), "pages")
        c["pages"] = [x for x in PAGES_CARROUSEL if x in p]
        if c["actif"] and len(p) < 2:
            raise ApiError(400, "Choisis au moins deux pages pour le carrousel.", "pages")
        if not entier(c["duree_s"], *CARROUSEL_S):
            raise ApiError(400, "Chaque page reste de 30 secondes à 10 minutes.", "duree_s")
        if not isinstance(e["type"], str) or e["type"] not in ECONOMISEURS:
            raise ApiError(400, "Économiseur : %s." % ", ".join(ECONOMISEURS), "type")
        if not entier(e["minutes"], *ECONOMISEUR_MIN):
            raise ApiError(400, "L'économiseur vient après 1 à 60 minutes sans toucher.", "minutes")
        self.state.set(CLE, r)                               # n'écrit que si quelque chose change

    # ------------------------------------------------------------------------------------- présence de l'écran
    def signe_de_vie(self):
        self._vu = self.sys.monotonic()

    def present(self):
        return self._vu is not None and self.sys.monotonic() - self._vu < PRESENT_S

    # ------------------------------------------------------------------------------------- écran physique
    def _nuit(self):
        try:
            return bool(self.hub.maison.nuit()["en_cours"])
        except Exception:
            return False

    def _nuit_reglee(self):
        try:
            return bool(self.hub.maison.nuit(modes=False)["en_cours"])
        except Exception:
            return False

    def visible(self):
        """L'écran peut-il montrer un message maintenant ? (allumé, hors nuit ou rallumé pour lui, pas d'alerte critique)"""
        if self.critique or self.hub.screen.asleep:
            return False
        return self.eveil is not None or not self._nuit()

    def _carte_wifi(self):
        c = self.hub.wifi_invite.carte()
        return c is not None and c["fin"] is not None

    def _lever_veille(self):
        """Fin de la veille posée par la télécommande (elle seule : la veille ordinaire garde ses règles)."""
        if self.veille is not None:
            self.veille = None
            self.hub.screen.activity()
            self._ecrire_nuit()

    def sortie(self, v):
        """Pour maison._ecrire_nuit : ce que la sortie vidéo doit faire (« jour », « horloge » ou « eteint »)."""
        if self.veilleuse is not None or self.eveil is not None:
            return "jour"
        return v                                             # veille de la télécommande : jamais la sortie vidéo (A68-01)

    def _ecrire_nuit(self):
        try:
            self.hub.maison._ecrire_nuit()
        except Exception:
            pass

    def _tenir(self):
        """L'écran reste allumé, sans que cela compte comme un toucher (voir _relacher)."""
        sc = self.hub.screen
        if self._avant is None:
            self._avant = sc.last
        sc.activity()
        self._pose = sc.last

    def _relacher(self):
        """Plus rien ne tient l'écran : si personne ne l'a touché entre-temps, sa veille repart d'avant."""
        if self.veilleuse is None and self.eveil is None and self._avant is not None:
            if self.hub.screen.last == self._pose:
                self.hub.screen.last = self._avant
            self._avant = self._pose = None
        self._ecrire_nuit()

    def _reveiller(self, m):
        """Un message envoyé avec « réveiller l'écran » : la nuit, dans la limite de 4 rallumages par heure partagée avec
        les minuteurs (horloge.py). Faux : l'écran reste éteint, le message attend."""
        t = self.sys.monotonic()
        if self._nuit() and self.eveil is None:
            h = self.hub.horloge
            with h.lock:
                h._rallumages = [x for x in h._rallumages if t - x < 3600]
                if len(h._rallumages) >= RALLUMAGES_NUIT:
                    return False
                h._rallumages.append(t)
        self.eveil = {"message": m["id"], "fin": t + (m["minutes"] or MINUTES_MESSAGE[1]) * 60}
        self._tenir()
        self._ecrire_nuit()
        return True

    # ------------------------------------------------------------------------------------- le temps passe
    def _retirer(self, m):
        self.file.remove(m)
        if self.eveil is not None and self.eveil["message"] == m["id"]:
            self.eveil = None
            self._relacher()

    def _maj(self):
        """(sous self.lock) Fait passer le temps : fins de message, d'éveil, de veilleuse ; message suivant."""
        t = self.sys.monotonic()
        ecoule, self._passage = t - self._passage, t
        nuit, reglee = self._nuit(), self._nuit_reglee()
        matin, self._de_nuit = self._de_nuit and not reglee, reglee       # B68-03 : la fin d'un mode n'est pas le matin
        if self.veille is not None:                          # A68-01
            if not self.hub.screen.asleep:
                self.veille = None                           # un toucher, une sonnerie, une veilleuse l'a déjà rallumé
            elif matin or t >= self.veille or self.critique:
                self._lever_veille()
        carte = self._carte_wifi()
        if carte and self.file and self.file[0]["debut"] is not None:
            self.file[0]["debut"] += ecoule                  # A68-07 : sous la carte Wi-Fi, le temps du message ne court pas
        if self.veilleuse is not None and t >= self.veilleuse["fin"]:
            self.veilleuse = None
            self._relacher()
        if self.eveil is not None and t >= self.eveil["fin"]:
            self.eveil = None
            self._relacher()
        while self.file:
            m = self.file[0]
            if m["debut"] is not None:
                if m["minutes"] and t - m["debut"] >= m["minutes"] * 60:
                    self._retirer(m)
                    continue
                break
            if t - m["recu"] >= ATTENTE_MAX_S:
                self._retirer(m)
                self._pas_montre(m)
                continue
            if carte:
                break
            if self.veille is not None and m["par"] != "siri" and not nuit:
                self._lever_veille()                         # A68-01 : jamais pour un jeton, jamais pendant la nuit
            if m["reveiller"] and not m["essaye"] and not self.critique:
                m["essaye"] = True
                if not self.visible():
                    m["refus_eveil"] = not self._reveiller(m)
            if self.visible():
                m["debut"], m["depuis"] = t, int(self.sys.now())
            break

    def _pas_montre(self, m):
        """A68-01 : un message jamais affiché : dit à l'expéditeur (page « Écran ») et au journal, sans son texte."""
        self.non_montres = (self.non_montres + [{"id": m["id"], "texte": m["texte"], "quand": m["recu_t"], "eph": m["eph"]}])[-NON_MONTRES_MAX:]
        try:
            self.hub.activite.auto("Message jamais montré : l'écran de la tour est resté éteint ou occupé 12 heures", ok=False,
                                   categorie="ecran", niveau="warn")
        except Exception:                                    # noqa: BLE001
            pass

    def tick(self):
        """Boucle du hub (toutes les 2 s). Ne lève jamais, n'écrit rien sur le disque (sauf la ligne d'un message perdu)."""
        try:
            with self.lock:
                self._maj()
                if self.veilleuse is not None or self.eveil is not None:
                    self._tenir()
        except Exception:                                    # noqa: BLE001
            pass

    # ------------------------------------------------------------------------------------- état publié
    def status(self):
        now, t = self.sys.now(), self.sys.monotonic()
        with self.lock:
            self._maj()
            m = self.file[0] if self.file and self.file[0]["debut"] is not None else None
            message = None
            if m is not None:
                message = {"id": m["id"], "texte": m["texte"], "depuis": m["depuis"], "par": "invite" if m["jeton"] == "invites" else m["par"],
                           "fin": int(round(now + m["minutes"] * 60 - (t - m["debut"]))) if m["minutes"] else None}
            v = self.veilleuse
            r = self.reglages()
            sc = self.hub.screen
            return {"message": message,
                    "file": [{"id": x["id"], "texte": x["texte"], "minutes": x["minutes"]} for x in self.file if x is not m],
                    "attente": len(self.file) - (m is not None), "non_montres": [{k: v for k, v in x.items() if k != "eph"} for x in self.non_montres],
                    "tele": dict(self.tele), "eveil": self.eveil is not None,
                    "veilleuse": {"id": v["id"], "teinte": v["teinte"], "intensite": v["intensite"],
                                  "fin": int(round(now + v["fin"] - t))} if v else None,
                    "carrousel": r["carrousel"], "economiseur": r["economiseur"],
                    "ecran": {"present": self.present(), "en_veille": sc.asleep, "nuit": self._nuit(),
                              "luminosite": sc.voulue() if sc.path and sc.max else None},
                    "bornes": {"texte": TEXTE_MAX, "messages": MESSAGES_MAX}}

    # ------------------------------------------------------------------------------------- actions
    def agir(self, b, client=None, reveil_permis=False, par="interface", jeton=None):
        """POST /api/ecran-vivant (et raccourcis.py). `reveil_permis` : l'appelant a une session PIN (vérifié par la route).
        Renvoie (état, détails de la réponse)."""
        a = champs(b, ACTIONS)
        plus = {}
        with self.lock:
            if a not in ("message_fermer", "message_vu", "veilleuse_arreter"):         # éteindre n'est jamais refusé
                self.debit.compter(client)
            self._maj()
            if a == "message":
                plus = self._message(b, reveil_permis, par, jeton)
            elif a == "message_fermer":
                i = b.get("id")
                if not isinstance(i, str) or not RE_ID.fullmatch(i):
                    raise ApiError(400, "« id » invalide.", "id")
                m = next((x for x in self.file if x["id"] == i), None)
                if m is None:
                    raise ApiError(404, "Ce message n'est plus affiché.", "inconnu_id")
                self._retirer(m)
            elif a == "message_vu":
                i = b.get("id")
                if not any(x["id"] == i for x in self.non_montres):
                    raise ApiError(404, "Ce message n'est plus dans la liste.", "inconnu_id")
                self.non_montres = [x for x in self.non_montres if x["id"] != i]
            elif a == "tele":
                self._telecommande(b)
            elif a == "veilleuse":
                self._allumer_veilleuse(b)
            elif a == "veilleuse_arreter":
                self.eteindre_veilleuse()
            else:
                self._regler(b)
            etat = self.status()
        return etat, plus

    def oublier(self, avant=None):
        """1.0.71 (B71-01) : l'heure des messages marqués (core.avec_marque)."""
        with self.lock:
            self.non_montres = [x for x in self.non_montres if not x["eph"] or avant is not None and x["quand"] >= avant]
            for m in self.file:
                if m["eph"] and avant is None:
                    m["recu_t"] = int(self.sys.now())

    def _message(self, b, reveil_permis, par, jeton=None):
        texte = nettoyer_texte(b.get("texte"), TEXTE_MAX)
        minutes = b.get("minutes", MINUTES_DEFAUT)
        if minutes is not None and not entier(minutes, *MINUTES_MESSAGE):
            raise ApiError(400, "« minutes » : de 1 à 60, ou rien pour « jusqu'à ce qu'on le touche ».", "minutes")
        reveiller = b.get("reveiller", False)
        if not isinstance(reveiller, bool):
            raise ApiError(400, "« reveiller » doit valoir vrai ou faux.", "reveiller")
        if reveiller and not reveil_permis:
            raise ApiError(403, "Réveiller l'écran demande ton code PIN.", "reveil_refuse")
        siri = [m for m in self.file if m["par"] == "siri"]
        if par == "siri":                                    # A68-06
            if minutes is None or minutes > SIRI_MINUTES:
                raise ApiError(400, "Par un raccourci, un message reste %d minutes au plus." % SIRI_MINUTES, "minutes")
            if sum(m["jeton"] == jeton for m in siri) >= SIRI_MAX:
                raise ApiError(409, "Déjà %d messages de ce raccourci en attente : attends qu'ils passent." % SIRI_MAX, "plein")
            if len(siri) >= SIRI_TOTAL:
                raise ApiError(409, "Déjà %d messages de raccourcis en attente : attends qu'ils passent." % SIRI_TOTAL, "plein")
        elif len(self.file) >= MESSAGES_MAX and siri:
            self._retirer(siri[0])                           # un message de Justin prend la place du plus ancien d'un jeton
        if len(self.file) >= MESSAGES_MAX:
            raise ApiError(409, "Déjà %d messages en attente : attends qu'ils passent." % MESSAGES_MAX, "plein")
        ids = {m["id"] for m in self.file}
        i = secrets.token_hex(4)
        while i in ids:
            i = secrets.token_hex(4)
        m = {"id": i, "texte": texte, "minutes": minutes, "reveiller": reveiller, "essaye": False, "refus_eveil": False,
             "par": "siri" if par == "siri" else "interface", "jeton": jeton if par == "siri" else None, "recu": self.sys.monotonic(), "recu_t": int(self.sys.now()), "debut": None, "depuis": None, "eph": effacable()}
        rang = len(self.file)
        if par != "siri":                                    # devant ceux d'un jeton qui attendent, jamais devant celui qui s'affiche
            rang = next((k for k, x in enumerate(self.file) if x["par"] == "siri" and x["debut"] is None), rang)
        self.file.insert(rang, m)
        self._maj()
        raison = None
        if m["debut"] is None:
            raison = ("file" if self.file[0] is not m else "carte" if self._carte_wifi() else "alerte" if self.critique else "rallumages" if m["refus_eveil"]
                      else "nuit" if self._nuit() else "veille")
        return {"message_id": i, "affiche": m["debut"] is not None, "attente_raison": raison, "ecran_absent": not self.present()}

    def _telecommande(self, b):
        c = b.get("commande")
        if not isinstance(c, str) or c not in COMMANDES:
            raise ApiError(400, "Commande inconnue (%s)." % ", ".join(COMMANDES), "commande")
        if ("page" in b) != (c == "page") or ("valeur" in b) != (c == "luminosite"):
            raise ApiError(400, "Champ non permis avec cette commande.", "champ")
        sc = self.hub.screen
        if c == "page":
            p = b["page"]
            if not isinstance(p, str) or p not in PAGES_TELE:
                raise ApiError(400, "Page inconnue (%s)." % ", ".join(PAGES_TELE), "page")
            if p == "cadre" and not self.hub.photos.resume().get("nombre"):
                raise ApiError(409, "Le cadre photo n'a pas encore de photo.", "sans_photo")
            if p == "cadre" and self.hub.invites.actif() and not self.hub.maison.reglages()["cadre_actif"]:
                raise ApiError(409, "Mode Invités : le cadre photo est éteint, il ne montre rien.", "invites")
            if p in PAGES_PRIVEES and self.hub.invites.actif():
                raise ApiError(409, "Mode Invités : %s caché%s sur l'écran." % (
                    {"agenda": "l'agenda reste", "courses": "la liste de courses reste", "pomodoro": "le Pomodoro reste",
                     "jeux": "les serveurs de jeu restent", "routines": "les routines restent"}[p],
                    "e" if p == "courses" else ""), "invites")
            if p == "veilleuse":
                self._allumer_veilleuse({})
            else:
                self.eteindre_veilleuse()
                self.tele["page"] = p
        elif c in ("suivante", "precedente"):
            self.tele["page"] = None
            self.tele["decal"] = (self.tele["decal"] + (1 if c == "suivante" else -1)) % 27720      # multiple de 1 à 12 pages
        elif c == "auto":
            self.tele["page"], self.tele["decal"] = None, 0
        elif c == "luminosite":
            v = b["valeur"]
            if not entier(v, 5, 100):
                raise ApiError(400, "La luminosité va de 5 à 100.", "luminosite")
            if not (sc.path and sc.max):
                raise ApiError(409, "Cet écran ne laisse pas la tour régler sa luminosité.", "sans_reglage")
            sc.eclairer(v)
        elif c == "veille":
            self.veilleuse = self.eveil = self._avant = self._pose = None
            sc.dormir()
            self.veille = self.sys.monotonic() + VEILLE_MAX_S
            self._ecrire_nuit()
        if c == "allumer" and self._nuit():
            self.eveil = {"message": None, "fin": self.sys.monotonic() + EVEIL_TELE_S}
            self._tenir()
            self._ecrire_nuit()
        elif c not in ("veille", "luminosite") and (sc.asleep or c == "allumer") and not self._nuit():
            sc.activity()                                    # le jour, choisir une page rallume l'écran ; la nuit, jamais
            self._ecrire_nuit()
        self.tele["n"] += 1

    def _allumer_veilleuse(self, b):
        t, i, m = b.get("teinte", TEINTES[0]), b.get("intensite", "moyenne"), b.get("minutes", VEILLEUSE_DEFAUT)
        if not isinstance(t, str) or t not in TEINTES:
            raise ApiError(400, "Teinte : %s." % ", ".join(TEINTES), "teinte")
        if not isinstance(i, str) or i not in INTENSITES:
            raise ApiError(400, "Intensité : %s." % ", ".join(INTENSITES), "intensite")
        if not entier(m, *VEILLEUSE_MIN):
            raise ApiError(400, "La veilleuse dure de 15 minutes à 8 heures.", "minutes")
        self.veilleuse = {"id": secrets.token_hex(4), "teinte": t, "intensite": i, "minutes": m,
                          "fin": self.sys.monotonic() + m * 60}
        self._tenir()
        self._ecrire_nuit()

    def eteindre_veilleuse(self):
        with self.lock:
            if self.veilleuse is None:
                return False
            self.veilleuse = None
            self._relacher()
            return True

    def oublier_page(self):
        """Mode Invités : une page qui montre du privé n'est plus demandée."""
        with self.lock:
            if self.tele["page"] in PAGES_PRIVEES or self.tele["decal"]:
                self.tele["page"] = None if self.tele["page"] in PAGES_PRIVEES else self.tele["page"]
                self.tele["decal"] = 0                       # l'écran repart de l'accueil des invités
                self.tele["n"] += 1

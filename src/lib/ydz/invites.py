"""Mode Invités de l'écran de la tour (1.0.68) : ce que l'écran sans code reçoit et peut faire quand il y a du monde.

Le filtrage est fait ICI, par le démon : la page ne reçoit pas ce qu'elle ne doit pas montrer. Il vise l'« écran seul » :
l'écran de la tour (confiance locale) sans session PIN. Un téléphone ou un PC avec une session, et la CLI root, voient tout
comme d'habitude (avec la pastille « Invités »).

  Lire     liste BLANCHE de routes (LECTURES) ; toute autre lecture est refusée (403 « invites »). /api/etat et le flux
           d'événements portent un état REFAIT champ par champ (reduire_etat) : ce qui n'est pas cité n'y est pas, y compris
           ce qu'une prochaine version ajouterait. Les notifications et les tâches du flux ne partent pas (elles nomment des
           appareils, des apps, des rendez-vous).
  Agir     liste BLANCHE (permise) : minuteur, arrêt ou répétition d'une sonnerie, veilleuse, fermer un message, musique en
           pause. Rien d'autre.
  Photos   les identifiants de ce que le cadre joue, rien d'autre (ni dates, ni albums, ni galerie à feuilleter), et rien du
           tout si le cadre est éteint ; toute autre photo est « introuvable » ; la photo du jour est cachée (A68-03, photos.py).

Le mode dure 2 h, 6 h, jusqu'à demain 7 h, ou jusqu'au code de Justin. L'écran seul peut l'allumer ; tant qu'il est là, l'écran
seul ne peut ni le quitter ni en changer la durée sans le code (s'il y en a un). La durée se compte à l'horloge monotone tant que
le démon vit : avancer l'heure ne fait pas sortir du mode. Il survit à un redémarrage (clé « invites »), avec une écriture à
l'entrée, à la sortie et à la fin.
"""
import re
import threading
import time

from .core import ApiError
from .ecran_vivant import Debit
from .horloge import entier

CLE = "invites"
DUREES = ("2h", "6h", "demain", "code")
ALERTE = "Une alerte demande ton attention : ouvre l'appli sur ton téléphone."
# Routes que l'écran seul peut lire pendant le mode Invités (les réponses de FILTREES passent par `reduire`)
LECTURES = re.compile(r"/api/(?:etat|events|ping|status|auth|horloge|musique|infos|ecran-vivant|tableau|invites|wifi-invite/qr|"
                      r"photos(?:/[0-9a-f]{32}(?:/vignette)?)?)")
LIBRES = ("/api/auth/connexion", "/api/auth/deconnexion", "/api/ecran/activite", "/api/ecran/billet", "/api/invites")
HORLOGE = ("minuteur", "minuteur_annuler", "arreter", "repeter", "aube_arreter")
VIVANT = ("veilleuse", "veilleuse_arreter", "message_fermer")


def prendre(d, *cles):
    d = d if isinstance(d, dict) else {}
    return {k: d.get(k) for k in cles}


class Invites:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.debit = Debit(self.sys.monotonic)
        self._fin = None                  # échéance monotone (None : pas encore calculée, ou « jusqu'au code »)

    # ------------------------------------------------------------------------------------- état
    def _lire(self):
        d = self.state.get(CLE)
        if not isinstance(d, dict) or d.get("actif") is not True:
            return None
        return {"depuis": d["depuis"] if entier(d.get("depuis"), 0, 2 ** 40) else 0,
                "duree": d["duree"] if d.get("duree") in DUREES else "code",
                "fin": d["fin"] if entier(d.get("fin"), 0, 2 ** 40) else None}

    def _reste(self, d):
        """(sous self.lock) Secondes restantes ; None : jusqu'au code (ou état abîmé : on reste caché)."""
        if d["duree"] == "code" or d["fin"] is None:
            return None
        if self._fin is None:                                # après un redémarrage : l'heure murale est la seule référence
            self._fin = self.sys.monotonic() + min(d["fin"] - self.sys.now(), 48 * 3600)
        return self._fin - self.sys.monotonic()

    def actif(self):
        with self.lock:
            d = self._lire()
            if d is None:
                return False
            r = self._reste(d)
            return r is None or r > 0

    def status(self):
        with self.lock:
            d = self._lire() if self.actif() else None
            if d is None:
                return {"actif": False, "fin": None, "duree": None, "depuis": None, "code": bool(self.hub.auth.pin_set)}
            r = self._reste(d)
            return {"actif": True, "fin": None if r is None else int(round(self.sys.now() + r)), "duree": d["duree"],
                    "depuis": d["depuis"], "code": bool(self.hub.auth.pin_set)}

    def tick(self):
        """Boucle du hub : la fin du mode (une écriture)."""
        with self.lock:
            if self._lire() is not None and not self.actif():
                self._finir()
                fini = True
            else:
                fini = False
        if fini:
            try:
                self.hub.activite.auto("Mode Invités terminé", categorie="ecran")
            except Exception:                                # noqa: BLE001
                pass

    def _finir(self):
        self._fin = None
        self.state.set(CLE, {"actif": False})

    def regler(self, b, seul, exiger, client=None):
        """POST /api/invites : {"duree": …} allume (ou change la durée), {"quitter": true} éteint. `seul` : l'appelant n'a pas
        de session PIN ; `exiger()` lève l'erreur qui fait demander le code."""
        if not isinstance(b, dict) or len(b) != 1 or not set(b) <= {"duree", "quitter"}:
            raise ApiError(400, "Indique une durée (%s), ou « quitter »." % ", ".join(DUREES), "champ")
        with self.lock:
            self.debit.compter(client)
            if "quitter" in b:
                if b["quitter"] is not True:
                    raise ApiError(400, "« quitter » doit valoir vrai.", "quitter")
                if not self.actif():
                    raise ApiError(409, "Le mode Invités n'est pas allumé.", "pas_invites")
                if seul and self.hub.auth.pin_set:
                    exiger("quitter le mode Invités")
                self._finir()
                return self.status()
            duree = b["duree"]
            if not isinstance(duree, str) or duree not in DUREES:
                raise ApiError(400, "Durée : %s." % ", ".join(DUREES), "duree")
            if seul and self.actif() and self.hub.auth.pin_set:
                exiger("changer la durée du mode Invités")
            now = int(self.sys.now())
            fin = None
            if duree in ("2h", "6h"):
                fin = now + int(duree[0]) * 3600
            elif duree == "demain":
                lt = time.localtime(now)
                fin = int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 7, 0, 0, 0, 0, -1)))
            self._fin = None if fin is None else self.sys.monotonic() + (fin - now)
            self.state.set(CLE, {"actif": True, "depuis": now, "duree": duree, "fin": fin})
        self.hub.ecran_vivant.oublier_page()
        return self.status()

    # ------------------------------------------------------------------------------------- filtre
    def concerne(self, ctx):
        """L'appelant est-il l'écran seul, pendant le mode Invités ?"""
        if not ctx.get("local") or not self.actif():
            return False
        from .node import ecran_seul
        return ecran_seul(self.hub.node, ctx)

    @staticmethod
    def permise(methode, chemin, b):
        """L'écran seul peut-il faire cette demande pendant le mode Invités ? Listes blanches."""
        if methode != "POST":
            return bool(LECTURES.fullmatch(chemin))
        if chemin in LIBRES:
            return True
        b = b if isinstance(b, dict) else {}
        a = b.get("action")
        if chemin == "/api/horloge":
            return isinstance(a, str) and a in HORLOGE
        if chemin == "/api/ecran-vivant":
            return isinstance(a, str) and a in VIVANT
        if chemin == "/api/wifi-invite":
            return b == {"action": "cacher"}
        if chemin == "/api/musique":                         # la pause, et l'écran qui redit ce qu'il joue
            return a == "rapport" or b == {"action": "regler", "allumee": False}
        return False

    def garder(self, methode, chemin, b):
        if not self.permise(methode, chemin, b):
            raise ApiError(403, "Mode Invités : seuls le minuteur, la veilleuse et la pause de la musique marchent sur cet écran. "
                                "Quitte-le avec ton code.", "invites")

    def reduire(self, chemin, r):
        """La réponse d'une route permise, sans rien de privé."""
        if not isinstance(r, dict):
            return r                                         # une photo : photos.py a déjà appliqué son filtre
        plus = {"ok": True} if r.get("ok") is True else {}
        if chemin == "/api/horloge":
            return dict(self.horloge(r), **plus)
        if chemin == "/api/ecran-vivant":
            return dict(self.vivant(r), **dict(plus, **{k: r[k] for k in ("affiche",) if k in r}))
        if chemin == "/api/tableau":
            return self.tableau(r)
        if chemin == "/api/auth":                            # A68-13 : ni la longueur du code, ni les réglages du verrou
            return {k: v for k, v in r.items() if k not in ("pin_court", "verrou")}
        if chemin in ("/api/status", "/api/ping"):
            return {k: v for k, v in r.items() if k in ("ydz", "v", "heure", "version")}
        return r

    @staticmethod
    def horloge(h):
        """Minuteurs et sonnerie ; ni les réveils, ni leurs noms."""
        h = h if isinstance(h, dict) else {}
        s, a = h.get("sonnerie"), h.get("aube")
        if isinstance(s, dict) and s.get("type") != "minuteur":
            s = dict(s, nom="")
        return dict(prendre(h, "minuteurs", "heure", "rappel_son", "ecran_veille", "bornes"), reveils=[], repetition=None,
                    notifier=False, sonnerie=s, aube=dict(a, nom="") if isinstance(a, dict) else None)

    @staticmethod
    def vivant(v):
        return dict(prendre(v, "message", "attente", "tele", "eveil", "veilleuse", "carrousel", "economiseur", "ecran", "bornes"),
                    file=[], non_montres=[])

    @staticmethod
    def tableau(t):
        return dict(prendre(t, "favoris", "bornes"), notes=[], comptes=[])

    @staticmethod
    def place(b):
        p = b.get("place") if isinstance(b, dict) else None
        return {"place": p} if type(p) is int and 0 <= p < 6 else {}

    @staticmethod
    def musique(m):
        if not isinstance(m, dict):
            return m
        c = m.get("commande")
        return dict({k: v for k, v in m.items() if k not in ("liste", "pl")}, commande={k: v for k, v in c.items() if k != "id"} if isinstance(c, dict) else None)

    def reduire_etat(self, e):
        """/api/etat et le flux, pour l'écran seul : un état NEUF, fait de ce qui est cité ici."""
        aff = e.get("affichage") if isinstance(e.get("affichage"), dict) else {}
        tour = e.get("tour") if isinstance(e.get("tour"), dict) else {}
        niveau = tour.get("etat") if tour.get("etat") in ("ok", "warn", "crit") else "ok"
        ag = e.get("agents") if isinstance(e.get("agents"), dict) else {}
        met = aff.get("meteo")
        photos = prendre(e.get("photos"), "nombre", "version")
        wifi = e.get("wifi_invite") if isinstance(e.get("wifi_invite"), dict) else {}
        return {
            "heure": e.get("heure"), "hub": "tour", "version": e.get("version"),
            "tour": {"etat": niveau, "arret_en_cours": bool(tour.get("arret_en_cours")),
                     "alertes": [{"noeud": "tour", "niveau": "crit", "texte": ALERTE}] if niveau == "crit" else []},
            "noeuds": [], "ventilo": {"vitesse": 0, "mode_nom": "", "noeud": None, "pwm": True}, "taches": [], "appairage": [],
            "maj_apps": [], "ecran": e.get("ecran"),
            "affichage": dict(prendre(aff, "nuit", "cadre", "cadre_vide", "fond_anime", "rotation_s", "curseur"), page_fixe="",
                              meteo=met, matin={"actif": False, "en_cours": False}, galerie_ecran="eteinte",
                              cadre_source="tout" if aff.get("cadre_source") == "tout" else "autre",
                              photo_jour={"actif": False, "en_cours": False, "id": None, "annees": None}, services=[], pc=None),
            "auth": prendre(e.get("auth"), "pin_defini", "pin_min"), "labo": {"nom": "", "noms": {}}, "minecraft": None, "reseau_maison": None,
            # la scène des Bureaux : les personnages, sans leurs tâches ni leurs résultats
            # (A72-03 : du bureau, seulement son numéro ; son « decor » est un texte libre)
            "agents": {"equipe": [dict(prendre(a, "id", "nom", "couleur", "perso"), bureau=self.place(a.get("bureau")))
                                  for a in ag.get("equipe") or [] if isinstance(a, dict)],
                       "distants": [], "mission": None,
                       "bureaux": prendre(ag.get("bureaux"), "theme", "dialogue_vitesse", "dialogue_taille", "panneau", "boite")},
            # 1.0.74 (A74-05) : ni la playlist en cours, ni la révision des playlists : l'écran garde celle qu'il connaît (musique.js)
            "musique": self.musique(e.get("musique")), "horloge": self.horloge(e.get("horloge")),
            "mode": prendre(e.get("mode"), "actif", "nom", "icone", "fin", "reste_s"), "photos": photos,
            "ecran_vivant": self.vivant(e.get("ecran_vivant")), "tableau": self.tableau(e.get("tableau")),
            "wifi_invite": {"carte": wifi.get("carte")},
            "scene": self.hub._bloc(self.hub.scene.resume_invites),        # 1.0.72 : le décor et le chat, rien d'autre
            "invites": dict(e.get("invites") or {}, restreint=True)}

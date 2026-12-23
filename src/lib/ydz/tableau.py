"""Tableau de l'écran (1.0.68) : post-it, comptes à rebours et minuteurs favoris.

État (clé « tableau »), écrit SEULEMENT quand quelqu'un change quelque chose : jamais au passage d'un jour, ni à l'affichage.
  notes    10 au plus : {id, texte (140 caractères), couleur (liste fermée)} ; « Fait » retire la note ;
  comptes  10 au plus : {id, nom (40), date AAAA-MM-JJ, icone (liste fermée), annuel}. Le nombre de jours se calcule à chaque
           lecture, au jour près et à l'heure LOCALE de la tour. Le lendemain du jour J, un événement unique n'est plus montré
           et un événement annuel compte pour l'année suivante. Un événement passé n'est effacé du disque que 7 jours plus
           tard, au prochain changement fait par Justin : une horloge qui saute en avant puis revient ne fait rien perdre ;
  favoris  8 au plus : {id, nom (30), duree_s, icone (liste fermée)}. Tant qu'ils n'ont pas été modifiés, ceux d'origine. Un
           favori n'est qu'un préréglage : le lancer passe par POST /api/horloge, avec ses limites (3 minuteurs actifs).
Un texte n'est jamais qu'affiché. Rien de cet état ne va à l'espace visiteurs, ni à l'écran en mode Invités (sauf les favoris).
"""
import datetime as _dt
import secrets
import threading

from .core import ApiError
from .ecran_vivant import Debit, champs, nettoyer_texte
from .horloge import RE_ID, entier
from .quotidien import jour_local, lire_date

CLE = "tableau"
NOTES_MAX, NOTE_TEXTE = 10, 140
COULEURS = ("jaune", "rose", "vert", "bleu", "orange")
COMPTES_MAX, COMPTE_NOM = 10, 40
ICONES_COMPTE = ("vacances", "voyage", "anniversaire", "fete", "concert", "sport", "examen", "travail", "maison", "autre")
AVENIR_MAX_J = 3660                       # un événement : dans dix ans au plus
PASSE_MAX = _dt.date(1900, 1, 1)          # un anniversaire peut porter sa vraie date
OUBLI_J = 7
FAVORIS_MAX, FAVORI_NOM = 8, 30
FAVORI_S = (10, 24 * 3600)
ICONES_FAVORI = ("pates", "the", "lessive", "pause", "four", "sport", "etude", "sieste", "autre")
FAVORIS_DEFAUT = ({"id": "fa000001", "nom": "Pâtes", "duree_s": 600, "icone": "pates"},
                  {"id": "fa000002", "nom": "Thé", "duree_s": 240, "icone": "the"},
                  {"id": "fa000003", "nom": "Lessive", "duree_s": 5400, "icone": "lessive"},
                  {"id": "fa000004", "nom": "Pause", "duree_s": 900, "icone": "pause"})
ACTIONS = {
    "note": {"id", "texte", "couleur"},
    "note_faite": {"id"},
    "compte": {"id", "nom", "date", "icone", "annuel"},
    "compte_supprimer": {"id"},
    "favori": {"id", "nom", "duree_s", "icone"},
    "favori_supprimer": {"id"},
}


def prochaine(date, annuel, auj):
    """Le jour qui compte pour cet événement vu de `auj` : sa date, ou son prochain anniversaire (le 29 février tombe le 28
    les années ordinaires)."""
    if not annuel or date >= auj:
        return date
    for a in (auj.year, auj.year + 1):
        try:
            d = date.replace(year=a)
        except ValueError:
            d = _dt.date(a, 2, 28)
        if d >= auj:
            return d
    return date


class Tableau:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.debit = Debit(self.sys.monotonic)

    def _lire(self):
        """L'état gardé, revérifié entrée par entrée : une entrée abîmée saute, rien ne casse."""
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}

        def propres(cle, maxi, texte, champ, reste):
            out = []
            for x in d.get(cle) if isinstance(d.get(cle), list) else []:
                try:
                    if len(out) < maxi and isinstance(x["id"], str) and RE_ID.fullmatch(x["id"]) \
                            and all(y["id"] != x["id"] for y in out):
                        out.append(dict(reste(x), id=x["id"], **{champ: nettoyer_texte(x[champ], texte)}))
                except (KeyError, TypeError, ValueError, ApiError):
                    continue
            return out

        def note(x):
            return {"couleur": x["couleur"] if x["couleur"] in COULEURS else "jaune"}

        def compte(x):
            if lire_date(x["date"]) is None:
                raise ValueError
            return {"date": x["date"], "icone": x["icone"] if x["icone"] in ICONES_COMPTE else "autre",
                    "annuel": x["annuel"] is True}

        def favori(x):
            if not entier(x["duree_s"], *FAVORI_S):
                raise ValueError
            return {"duree_s": x["duree_s"], "icone": x["icone"] if x["icone"] in ICONES_FAVORI else "autre"}

        return {"notes": propres("notes", NOTES_MAX, NOTE_TEXTE, "texte", note),
                "comptes": propres("comptes", COMPTES_MAX * 2, COMPTE_NOM, "nom", compte),
                "favoris": propres("favoris", FAVORIS_MAX, FAVORI_NOM, "nom", favori)
                if isinstance(d.get("favoris"), list) else [dict(f) for f in FAVORIS_DEFAUT]}

    def _jours(self, c, auj):
        d = prochaine(lire_date(c["date"]), c["annuel"], auj)
        return (d - auj).days, d

    def status(self):
        auj = jour_local(self.sys.now())
        with self.lock:
            d = self._lire()
        comptes = []
        for c in d["comptes"]:
            n, jour = self._jours(c, auj)
            if n >= 0:
                comptes.append(dict(c, jours=n, jour=jour.isoformat()))
        return {"notes": d["notes"], "comptes": sorted(comptes, key=lambda c: (c["jours"], c["nom"]))[:COMPTES_MAX],
                "favoris": d["favoris"],
                "bornes": {"notes": NOTES_MAX, "note": NOTE_TEXTE, "comptes": COMPTES_MAX, "favoris": FAVORIS_MAX}}

    # ------------------------------------------------------------------------------------- la route
    def agir(self, b, client=None):
        """POST /api/tableau. Renvoie l'état. Une écriture par changement, aucune si rien ne change."""
        a = champs(b, ACTIONS)
        with self.lock:
            self.debit.compter(client)
            d = self._lire()
            if a == "note":
                self._poser(d["notes"], b, NOTES_MAX, "notes", self._note)
            elif a == "compte":
                self._oublier_passes(d)
                self._poser(d["comptes"], b, COMPTES_MAX, "comptes à rebours", self._compte, visibles=self._visibles)
            elif a == "favori":
                self._poser(d["favoris"], b, FAVORIS_MAX, "minuteurs favoris", self._favori)
            else:
                cle = {"note_faite": "notes", "compte_supprimer": "comptes", "favori_supprimer": "favoris"}[a]
                i = self._id(b)
                if not any(x["id"] == i for x in d[cle]):
                    raise ApiError(404, "Il n'est plus là.", "inconnu_id")
                d[cle] = [x for x in d[cle] if x["id"] != i]
            self.state.set(CLE, d)
        return self.status()

    @staticmethod
    def _id(b):
        i = b.get("id")
        if not isinstance(i, str) or not RE_ID.fullmatch(i):
            raise ApiError(400, "« id » invalide.", "id")
        return i

    def _visibles(self, l):
        auj = jour_local(self.sys.now())
        return [c for c in l if self._jours(c, auj)[0] >= 0]

    def _oublier_passes(self, d):
        auj = jour_local(self.sys.now())
        d["comptes"] = [c for c in d["comptes"] if self._jours(c, auj)[0] >= -OUBLI_J]
        while len(d["comptes"]) >= COMPTES_MAX * 2:          # borne dure : le plus ancien événement passé s'en va
            vieux = min(d["comptes"], key=lambda c: self._jours(c, auj)[0])
            if self._jours(vieux, auj)[0] >= 0:
                break
            d["comptes"].remove(vieux)

    def _poser(self, l, b, maxi, quoi, valider, visibles=None):
        """Sans « id » : ajoute ; avec : modifie les seuls champs donnés."""
        if "id" in b:
            i = self._id(b)
            x = next((x for x in l if x["id"] == i), None)
            if x is None:
                raise ApiError(404, "Il n'est plus là.", "inconnu_id")
            x.update(valider(b, dict(x)))
            return
        if len(visibles(l) if visibles else l) >= maxi:
            raise ApiError(409, "Déjà %d %s : retires-en d'abord." % (maxi, quoi), "plein")
        pris = {x["id"] for x in l}
        i = secrets.token_hex(4)
        while i in pris:
            i = secrets.token_hex(4)
        l.append(dict(valider(b, {}), id=i))

    @staticmethod
    def _liste(b, avant, cle, permis, defaut):
        v = b.get(cle, avant.get(cle, defaut))
        if not isinstance(v, str) or v not in permis:
            raise ApiError(400, "« %s » : %s." % (cle, ", ".join(permis)), cle)
        return v

    def _note(self, b, avant):
        texte = avant["texte"] if avant and "texte" not in b else nettoyer_texte(b.get("texte"), NOTE_TEXTE)
        return {"texte": texte, "couleur": self._liste(b, avant, "couleur", COULEURS, "jaune")}

    def _compte(self, b, avant):
        nom = avant["nom"] if avant and "nom" not in b else nettoyer_texte(b.get("nom"), COMPTE_NOM, "nom")
        annuel = b.get("annuel", avant.get("annuel", False))
        if not isinstance(annuel, bool):
            raise ApiError(400, "« annuel » doit valoir vrai ou faux.", "annuel")
        date = lire_date(b.get("date", avant.get("date")))
        if date is None:
            raise ApiError(400, "« date » : une date de la forme 2027-01-31.", "date")
        auj = jour_local(self.sys.now())
        if (not avant or "date" in b or "annuel" in b) and not (
                (PASSE_MAX if annuel else auj) <= date <= auj + _dt.timedelta(days=AVENIR_MAX_J)):
            raise ApiError(400, "Choisis une date entre aujourd'hui et dans dix ans (une date passée va avec « chaque année »).",
                           "date")
        return {"nom": nom, "date": date.isoformat(), "annuel": annuel,
                "icone": self._liste(b, avant, "icone", ICONES_COMPTE, "autre")}

    def _favori(self, b, avant):
        nom = avant["nom"] if avant and "nom" not in b else nettoyer_texte(b.get("nom"), FAVORI_NOM, "nom")
        s = b.get("duree_s", avant.get("duree_s"))
        if not entier(s, *FAVORI_S):
            raise ApiError(400, "Une durée de 10 secondes à 24 heures.", "duree_s")
        return {"nom": nom, "duree_s": s, "icone": self._liste(b, avant, "icone", ICONES_FAVORI, "autre")}

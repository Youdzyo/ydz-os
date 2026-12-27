"""Emporter ses réglages sur un autre Pi (1.0.73) : un fichier chiffré, et un import avec aperçu.

CE N'EST PAS UNE SAUVEGARDE. Une liste FERMÉE de réglages (SECTIONS), écrits champ par champ ; jamais l'état entier. NON_EMPORTE dit ce qui
manque, et la page le montre : code PIN, jetons, clés, mots de passe, adresses de notification, présence, journaux, données des apps.

LE FICHIER. Rien d'inventé : la phrase de Justin passe par scrypt (hashlib ; 32 Mo, sel au hasard), qui donne deux clés. La première chiffre
avec `openssl enc -aes-256-cbc` (le même outil que la sauvegarde ; clé par l'environnement, jamais dans la ligne de commande). La seconde
signe l'en-tête et le texte chiffré avec HMAC-SHA256 (« chiffrer puis signer ») : openssl seul ne détecte pas un fichier modifié. À la
lecture, la signature est vérifiée AVANT de déchiffrer, et les paramètres sont les nôtres : ceux du fichier doivent leur être égaux.

UN FICHIER IMPORTÉ EST UN TEXTE HOSTILE, même bien signé. Il est rejoué sur une OMBRE du hub : une copie de l'état en mémoire, un système qui
n'écrit et ne lance rien, et les MÊMES modules que les routes (Tableau, Quotidien, Routines…). Chaque valeur passe par leur fonction `agir` :
ce qu'une route refuserait est refusé ici, et dit dans l'aperçu. Puis, d'un coup (State.set_plusieurs), les clés des sections cochées passent
de l'ombre au vrai. Rien d'autre ne peut changer. Du vrai hub, l'ombre ne lit qu'une liste fermée de choses (VRAI_LU), et n'y écrit rien.

L'APERÇU EST UNE VRAIE DIFFÉRENCE (A73-12) : chaque réglage, avant et après l'essai à blanc, champ par champ (FICHES). Le numéro de l'aperçu
contient l'empreinte de cette différence ; le bon de la double confirmation est lié à ce numéro. Au moment d'importer, tout est rejoué : si la
différence des sections cochées n'est plus EXACTEMENT celle qui a été montrée, rien n'est écrit et un nouvel aperçu est rendu.

CE QUI ARRIVE ÉTEINT : les marques « lançable depuis l'écran » et « par Siri » des routines, et les sondes. À remettre à la main.

ANNULER. Les clés touchées sont gardées telles qu'elles étaient (configuration-avant.json, 0600) ; « annuler » les remet, une fois.
"""
import base64
import copy
import hashlib
import hmac
import json
import re
import secrets
import threading
import unicodedata

from .core import ApiError
from .ecran_vivant import Debit
from .horloge import RE_ID
from .sysapi import Res

FICHIER_AVANT = "/var/lib/ydz/configuration-avant.json"
SCRYPT = {"n": 32768, "r": 8, "p": 1}
FORMAT = 1
PHRASE_MIN, PHRASE_MAX = 12, 200
FICHIER_MAX = 400 * 1024                   # le texte du fichier
CLAIR_MAX = 256 * 1024
ENTREES_MAX = 200                          # entrées lues par liste, quoi que dise le fichier
APERCU_S = 600
LIGNES_MAX = 60
CLE_NOTIFS = "notifications.types"         # clé virtuelle : seulement les cases des alertes, jamais les adresses
NON_EMPORTE = ("Le code PIN et les codes d'invité", "Les raccourcis Siri (leurs jetons)", "Les clés des autres Pi et la clé qui éteint le PC",
               "Les mots de passe : Wi-Fi, Wi-Fi invités, partages, sauvegarde, API des agents", "Les adresses de tes notifications (ntfy, Discord) et de tes calendriers",
               "Le téléphone suivi et ses allées et venues", "Les appareils reconnus du réseau", "L'espace visiteurs et l'accès à distance", "Les photos, les journaux, les rapports, le chat et ses records",
               "Les apps et leurs données", "Le mode en cours et la musique qui joue")
AFFICHAGE = ("nuit_actif", "nuit_debut", "nuit_fin", "nuit_mode", "nuit_plage", "nuit_decalage_coucher", "nuit_decalage_lever", "rotation_s", "page_fixe", "matin_actif", "matin_debut",
             "matin_fin", "matin_detail", "cadre_actif", "cadre_duree_s", "cadre_ordre", "cadre_plage", "cadre_debut", "cadre_fin", "cadre_seul", "cadre_horloge", "cadre_source",
             "photo_jour", "fond_anime", "prix_kwh")


# ===================================================================================================== le fichier
MOTS_COURANTS = ("motdepasse", "passe", "password", "passw0rd", "secret", "admin", "administrateur", "bonjour", "salut", "coucou", "bienvenue", "welcome", "letmein", "soleil", "chocolat", "doudou",
                 "loulou", "chouchou", "nounours", "jetaime", "iloveyou", "amour", "princesse", "princess", "dragon", "monkey", "football", "basketball", "baseball", "superman", "batman", "pokemon", "minecraft",
                 "starwars", "marseille", "toulouse", "paris", "france", "maison", "famille", "vacances", "raspberry", "configuration", "sauvegarde", "phrase", "ydz", "labo", "tour", "janvier", "fevrier",
                 "mars", "avril", "juin", "juillet", "aout", "septembre", "octobre", "novembre", "decembre", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche", "code", "test", "abcd", "azer", "qwer")
SUITES = ("azertyuiopqsdfghjklmwxcvbn", "qwertyuiopasdfghjklzxcvbnm", "azertyuiop", "qsdfghjklm", "wxcvbn", "asdfghjkl", "zxcvbnm", "abcdefghijklmnopqrstuvwxyz", "01234567890", "1a2z3e4r5t6y", "1q2w3e4r5t6y")


def contenu_phrase(p, perso=()):
    """Ce qui reste d'une phrase une fois retiré ce qu'on essaie en premier : suites de clavier, répétitions, mots courants, noms connus de la tour,
    chiffres et ponctuation (une année ou « 12 !! » en bout n'ajoutent presque rien)."""
    t = "".join(c for c in unicodedata.normalize("NFKD", p.lower()) if not unicodedata.combining(c))
    t = "".join(c if c.isalpha() else " " if c in " -_.,;:/'" else "" for c in t.translate(str.maketrans("0134578@$", "oieastbas")) if True) if re.search(r"[a-z][013457@$][a-z]", t) else \
        "".join(c if c.isalpha() else " " for c in t)
    mots = t.split()
    colle = "".join(mots)
    for s in SUITES:                                         # 4 touches de suite ou plus, dans un sens ou dans l'autre
        for x in (s, s[::-1]):
            for n in range(len(x), 3, -1):
                for j in range(len(x) - n + 1):
                    colle = colle.replace(x[j:j + n], "")
    for m in sorted(set(MOTS_COURANTS) | {x for x in perso if len(x) >= 3}, key=len, reverse=True):
        colle = colle.replace(m, "")
    return re.sub(r"(.{1,12}?)\1+", r"\1", colle)            # « abcabcabc » vaut « abc »


def lire_phrase(p):
    if not isinstance(p, str) or not 0 < len(p) <= PHRASE_MAX or any(ord(c) < 32 for c in p):
        raise ApiError(400, "Une phrase de %d à %d caractères." % (PHRASE_MIN, PHRASE_MAX), "phrase")
    try:
        return p.encode("utf-8")
    except UnicodeEncodeError:
        raise ApiError(400, "Cette phrase a un caractère illisible.", "phrase")


def verifier_phrase(p, perso=()):
    """Une phrase pour un NOUVEAU fichier."""
    b = lire_phrase(p)
    if len(p) < PHRASE_MIN:
        raise ApiError(400, "Une phrase de %d à %d caractères." % (PHRASE_MIN, PHRASE_MAX), "phrase")
    reste = contenu_phrase(p, perso)
    if len(reste) < 10 or len(set(reste)) < 6:
        raise ApiError(400, "Cette phrase est trop facile à deviner. Prends trois ou quatre mots sans rapport entre eux, ni suite de clavier, ni nom, ni date.", "phrase")
    return b


def cles(phrase, sel):
    """(clé de chiffrement en hexadécimal, clé de signature)."""
    k = hashlib.scrypt(phrase, salt=sel, maxmem=64 * 1024 * 1024, dklen=64, **SCRYPT)
    return k[:32].hex(), k[32:]


def _signature(cle, entete, chiffre):
    return hmac.new(cle, (json.dumps(entete, sort_keys=True, separators=(",", ":")) + "\n" + chiffre).encode(), hashlib.sha256).hexdigest()


def _openssl(sys, args, texte, cle):
    if not sys.which("openssl"):
        raise ApiError(409, "openssl n'est pas installé sur la tour (sudo apt install openssl).", "openssl")
    r = sys.run(["openssl", "enc"] + args + ["-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-base64", "-A", "-pass", "env:YDZ_CLE"], input=texte, timeout=30, env={"YDZ_CLE": cle})
    if not r.ok or not r.out:
        raise ApiError(500, "Le chiffrement n'a pas marché (openssl).", "openssl")
    return r.out.strip()


def chiffrer(sys, donnees, phrase, perso=()):
    clair = json.dumps(donnees, ensure_ascii=True, separators=(",", ":"))
    if len(clair) > CLAIR_MAX:
        raise ApiError(409, "Il y a trop de réglages pour un seul fichier.", "taille")
    sel = secrets.token_bytes(16)
    k, signe = cles(verifier_phrase(phrase, perso), sel)
    entete = {"ydz": "configuration", "format": FORMAT, "kdf": dict(SCRYPT, nom="scrypt"), "sel": sel.hex()}
    c = _openssl(sys, ["-salt"], clair, k)
    return json.dumps(dict(entete, signature=_signature(signe, entete, c), donnees=c), indent=1)


def dechiffrer(sys, texte, phrase):
    """Le contenu d'un fichier (dict), ou ApiError. Même message pour une mauvaise phrase et un fichier abîmé : on ne peut pas les distinguer."""
    phrase = lire_phrase(phrase)
    if not isinstance(texte, str) or not 0 < len(texte) <= FICHIER_MAX:
        raise ApiError(400, "Ce fichier est vide ou trop gros pour une configuration.", "fichier")
    try:
        d = json.loads(texte)
        ok = isinstance(d, dict) and set(d) == {"ydz", "format", "kdf", "sel", "signature", "donnees"} and d["ydz"] == "configuration"
    except (ValueError, RecursionError):
        ok = False
    if not ok:
        raise ApiError(400, "Ce n'est pas un fichier de configuration de YDZ OS.", "fichier")
    if type(d["format"]) is not int or d["format"] != FORMAT or d["kdf"] != dict(SCRYPT, nom="scrypt"):
        raise ApiError(400, "Ce fichier vient d'une autre version de YDZ OS.", "version")
    if not isinstance(d["sel"], str) or not re.fullmatch(r"[0-9a-f]{32}", d["sel"]) or not isinstance(d["signature"], str) or not re.fullmatch(r"[0-9a-f]{64}", d["signature"]) \
            or not isinstance(d["donnees"], str) or not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", d["donnees"]):
        raise ApiError(400, "Ce fichier est abîmé.", "fichier")
    k, signe = cles(phrase, bytes.fromhex(d["sel"]))
    if not hmac.compare_digest(_signature(signe, {x: d[x] for x in ("ydz", "format", "kdf", "sel")}, d["donnees"]), d["signature"]):
        raise ApiError(400, "Phrase incorrecte, ou fichier modifié.", "phrase_fausse")
    clair = _openssl(sys, ["-d"], d["donnees"], k)
    try:
        out = json.loads(clair) if len(clair) <= CLAIR_MAX else None
        json.dumps(out, ensure_ascii=False).encode("utf-8")  # A40-05 : ni demi-codet UTF-16 isolé, ni imbrication sans fin
    except (ValueError, RecursionError, UnicodeEncodeError):
        out = None
    if not isinstance(out, dict) or not isinstance(out.get("sections"), dict):
        raise ApiError(400, "Ce fichier est abîmé.", "fichier")
    return out


# ===================================================================================================== l'ombre
class EtatOmbre:
    """Une copie de l'état, en mémoire : mêmes méthodes que config.State, aucune écriture."""

    def __init__(self, state):
        with state.lock:
            self.d = copy.deepcopy(state.d)
        self.lock = threading.RLock()

    def get(self, k, defaut=None):
        return self.d.get(k, defaut)

    def set(self, k, v):
        self.d[k] = v

    def set_plusieurs(self, valeurs):
        self.d.update(valeurs)

    def delete(self, k):
        self.d.pop(k, None)


class SysOmbre:
    """Le système, en lecture seule : l'heure et les fichiers ; ni écriture, ni commande, ni réseau."""
    sim = True

    def __init__(self, sys):
        self._sys = sys
        for k in ("now", "monotonic", "read", "exists", "glob", "listdir", "which", "hostname"):
            setattr(self, k, getattr(sys, k))

    def write(self, *a, **k):
        return None

    append = write

    def write_sys(self, *a):
        return True

    def run(self, *a, **k):
        return Res(1, "", "ombre")

    def spawn(self, *a):
        return False


class _Muet:
    """Ce que les modules appellent au passage (journal, rapport, événements) : ne fait rien."""
    listeners = 0

    def __getattr__(self, k):
        return lambda *a, **kw: None


class HorsOmbre(RuntimeError):
    """Un module rejoué a voulu toucher au vrai hub : l'aperçu s'arrête, et l'essai le voit (A73-14)."""


class Lecture:
    """Une chose du vrai hub, en lecture seule : seulement les noms permis ; les données sont copiées ; rien ne s'écrit."""

    def __init__(self, nom, vrai, permis):
        self.__dict__.update(_nom=nom, _vrai=vrai, _permis=permis)

    def __getattr__(self, k):
        if k not in self._permis:
            raise HorsOmbre("%s.%s : hors de l'ombre" % (self._nom, k))
        v = getattr(self._vrai, k)
        return v if callable(v) else copy.deepcopy(v)

    def __setattr__(self, k, v):
        raise HorsOmbre("%s.%s : écriture hors de l'ombre" % (self._nom, k))


# Ce que les modules rejoués ont le droit de LIRE sur le vrai hub. Rien d'autre n'est rendu, rien n'est écrit.
VRAI_LU = {"modes": ("actif", "ecran_force", "reveils_muets", "version"), "photos": ("cadre_vide", "album_existe", "resume"), "voisins": ("liste", "res"),
           "presence": ("suit", "reglages"), "wifi_invite": ("carte",), "invites": ("actif",), "jeux": ("tourne",), "pc_auto": ("reveil_interne",)}


class _Apps:
    """Les apps installées, pour vérifier une action de routine. Son crochet « avant_commande » est à l'ombre : Routines le remplace sans rien changer au vrai."""

    def __init__(self, vraies):
        self._vraies, self.catalog, self.avant_commande = vraies, vraies.catalog, None
        self.maitrise = Lecture("maitrise", vraies.maitrise, ("fermee", "suspendue"))

    def _installed(self):
        return set(self._vraies._installed())


class _Agenda:
    _version = 0                                             # quotidien.py l'augmente pour refaire l'affichage : ici, sans effet


class Ombre:
    """Le hub vu par les modules rejoués : l'état est une copie ; ce qui n'est pas refait ici n'existe pas (voir VRAI_LU)."""

    def __init__(self, hub):
        from .accueil import Accueil
        from .automatismes import Automatismes
        from .ciel import Ciel
        from .courses import Courses
        from .donnees import Donnees
        from .ecran_vivant import EcranVivant
        from .favoris import Apparence, Favoris
        from .horloge import Horloge
        from .lab import Pieces
        from .maison import Maison
        from .musique import MusiqueTour
        from .notifs import Notifications
        from .playlists import Playlists
        from .pomodoro import Pomodoro
        from .quotidien import Quotidien
        from .resume_soir import ResumeSoir
        from .routines import Routines
        from .services import Screen, Wol
        from .sondes import Sondes
        from .tableau import Tableau
        self.sys = SysOmbre(hub.sys)
        vrai_noeud, etat = hub.node, EtatOmbre(hub.node.state)

        class Noeud:
            state, name, conf, apps, events, tasks = etat, vrai_noeud.name, vrai_noeud.conf, _Apps(vrai_noeud.apps), _Muet(), _Muet()
            status = staticmethod(vrai_noeud.status)
        self.node, self.state = Noeud(), etat
        self.relais, self.activite, self.rapport = [], _Muet(), _Muet()
        self.majydz = self.reseau = _Muet()
        self.agenda = _Agenda()
        for k, permis in VRAI_LU.items():
            setattr(self, k, Lecture(k, getattr(hub, k), permis))
        self.nodes, self.aff = hub.nodes, hub.aff            # deux lectures : la liste des Pi (refaite à chaque appel), leur nom affiché
        for nom, cls in (("notifs", Notifications), ("maison", Maison), ("ecran_vivant", EcranVivant), ("horloge", Horloge), ("musique", MusiqueTour), ("donnees", Donnees),
                         ("quotidien", Quotidien), ("tableau", Tableau), ("courses", Courses), ("pomodoro", Pomodoro), ("resume_soir", ResumeSoir), ("routines", Routines),
                         ("pieces", Pieces), ("sondes", Sondes), ("playlists", Playlists), ("favoris", Favoris), ("apparence", Apparence), ("accueil", Accueil)):
            if nom == "maison":
                self.wol = Wol(self.sys, self.node.conf, etat)
                self.screen = Screen(self.sys, self.node.conf, etat)
            setattr(self, nom, cls(self))
        self.ciel = Ciel(self)
        self.automatismes = Automatismes(self)

    def __getattr__(self, k):
        raise HorsOmbre("hub.%s : hors de l'ombre" % k)

    def alerte(self, *a, **k):
        return False

    def publier(self, *a, **k):
        return None

    def economie(self):
        return False


# ===================================================================================================== les sections
def _prendre(d, *champs):
    return {k: d[k] for k in champs if k in d}


def _entrees(v):
    return [x for x in v[:ENTREES_MAX] if isinstance(x, dict)] if isinstance(v, list) else []


def _objet(v):
    return v if isinstance(v, dict) else {}


class Rejeu:
    """Rejoue une liste d'entrées une par une ; garde ce qui est refusé, avec la raison du module."""

    def __init__(self):
        self.refus = []

    @staticmethod
    def ident(*x):
        """Un identifiant pour une entrée du fichier qui n'en a pas de bon : tiré de son contenu, donc le même à chaque rejeu."""
        return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:8]

    def essayer(self, nom, fn):
        try:
            fn()
            return True
        except ApiError as ex:
            raison = ex.message
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
            raison = "entrée illisible."
        self.refus.append("%s : %s" % (str(nom)[:40] if isinstance(nom, str) else "Sans nom", raison))
        return False

    def liste(self, h, cle, sous, entrees, champ, agir):
        """Vide state[cle][sous], rejoue `agir` pour chaque entrée, puis redonne à chacune son identifiant du fichier (vérifié, unique) : une
        routine retrouve son minuteur favori. Renvoie les identifiants gardés."""
        d = dict(h.state.get(cle) or {}, **{sous: []})
        h.state.set(cle, d)
        ids = []
        for x in entrees:
            if self.essayer(x.get(champ), lambda x=x: agir(x)):
                i = x.get("id")
                i = i if isinstance(i, str) and RE_ID.fullmatch(i) and i not in ids else self.ident(cle, sous, len(ids), x)
                ids.append(i if i not in ids else self.ident(i, len(ids)))
        l = (h.state.get(cle) or {}).get(sous) or []
        if len(l) == len(ids):
            for x, i in zip(l, ids):
                x["id"] = i
        return ids


def _s_tableau(h):
    return h.tableau._lire()


def _i_tableau(h, d, r):
    t = h.tableau
    r.liste(h, "tableau", "notes", _entrees(d.get("notes")), "texte", lambda x: t.agir(dict(_prendre(x, "texte", "couleur"), action="note")))
    r.liste(h, "tableau", "comptes", _entrees(d.get("comptes")), "nom", lambda x: t.agir(dict(_prendre(x, "nom", "date", "icone", "annuel"), action="compte")))
    r.liste(h, "tableau", "favoris", _entrees(d.get("favoris")), "nom", lambda x: t.agir(dict(_prendre(x, "nom", "duree_s", "icone"), action="favori")))


R_RAPPEL = ("nom", "heure", "icone", "frequence", "jours", "jour_mois", "date", "depart", "annonce", "notifier", "actif")
R_DATE = ("genre", "nom", "jour", "mois", "annee", "avance", "heure", "annonce", "notifier", "actif")


def _s_rappels(h):
    l = h.quotidien._lire()["rappels"]
    return {"rappels": [_prendre(x, "id", *R_RAPPEL) for x in l if x["frequence"] != "annee"], "dates": [_prendre(x, "id", *R_DATE) for x in l if x["frequence"] == "annee"]}


def _i_rappels(h, d, r):
    q, avant = h.quotidien, h.quotidien._lire()
    h.state.set("quotidien", {"rappels": [], "faits": {}, "cartes": []})
    h.state.set("anniversaires", {"liste": []})
    r.liste(h, "quotidien", "rappels", _entrees(d.get("rappels")), "nom", lambda x: q.agir(dict({k: v for k, v in _prendre(x, *R_RAPPEL).items() if v is not None}, action="regler")))
    r.liste(h, "anniversaires", "liste", _entrees(d.get("dates")), "nom", lambda x: q.agir(dict(_prendre(x, *R_DATE), action="anniversaire")))
    # ce qui est en cours n'est pas dans le fichier : les rappels affichés et déjà faits restent, pour ceux qui restent
    ids = {x["id"] for x in q._lire()["rappels"]}
    h.state.set("quotidien", dict(h.state.get("quotidien"), faits={k: v for k, v in avant["faits"].items() if k in ids}, cartes=[c for c in avant["cartes"] if c["id"] in ids]))


def _i_reveils(h, d, r):
    avant = h.horloge._lire()
    h.state.set("horloge", dict(h.state.get("horloge") or {}, reveils=[], faits={}, repetition=None))
    r.liste(h, "horloge", "reveils", _entrees(d.get("reveils")), "heure", lambda x: h.horloge.agir(dict(_prendre(x, "heure", "jours", "nom", "actif", "aube"), action="reveil_regler")))
    ids = {x["id"] for x in h.horloge._lire()["reveils"]}
    rep = avant["repetition"]
    h.state.set("horloge", dict(h.state.get("horloge"), faits={k: v for k, v in avant["faits"].items() if k in ids}, repetition=rep if rep and rep.get("id") in ids else None))
    if "notifier" in d:
        r.essayer("Notification des sonneries", lambda: h.horloge.agir({"action": "regler", "notifier": d["notifier"]}))


def _i_courses(h, d, r):
    def un(x):
        if h.courses.agir(dict(_prendre(x, "nom", "quantite"), action="ajouter"))[1]["deja"]:
            raise ApiError(409, "deux fois dans le fichier.", "deja")
        if x.get("coche") is True:
            l = h.state.get("courses")["articles"]
            l[-1]["coche"] = True
    r.liste(h, "courses", "articles", _entrees(d.get("articles")), "nom", un)


def _s_ecran(h):
    m, v = h.maison.reglages(), h.ecran_vivant.reglages()
    return {"affichage": {k: m[k] for k in AFFICHAGE if k in m}, "meteo": {"ville": m["meteo_ville"], "lat": m["meteo_lat"], "lon": m["meteo_lon"]},
            "carrousel": v["carrousel"], "economiseur": v["economiseur"], "veille_min": int(h.state.get("ecran_veille", 10))}


def _i_ecran(h, d, r):
    from .maison import nombre_meteo, ville_propre
    for k, v in _objet(d.get("affichage")).items():
        if k in AFFICHAGE:
            r.essayer(LIBELLES.get(k, k), lambda k=k, v=v: h.maison.regler({k: v}))
    m = _objet(d.get("meteo"))
    if m:                                                    # jamais par le géocodeur : aucune requête pendant un import
        ville, lat, lon = ville_propre(m.get("ville") if isinstance(m.get("ville"), str) else ""), nombre_meteo(m.get("lat"), -90, 90), nombre_meteo(m.get("lon"), -180, 180)
        if ville and lat is not None and lon is not None:
            h.state.set("affichage", dict(h.maison.reglages(), meteo_ville=ville, meteo_lat=round(lat, 4), meteo_lon=round(lon, 4)))
        else:
            r.refus.append("Ville de la météo : illisible.")
    for k in ("carrousel", "economiseur"):
        if k in d:
            r.essayer(k.capitalize(), lambda k=k: h.ecran_vivant.agir({"action": "regler", k: d[k]}))
    if "veille_min" in d:
        r.essayer("Veille de l'écran", lambda: h.screen.set(veille_min=d["veille_min"]))


LIBELLES = {"nuit_actif": "Nuit de l'écran", "nuit_debut": "Début de la nuit", "nuit_fin": "Fin de la nuit", "nuit_mode": "La nuit, l'écran est", "nuit_plage": "La nuit suit", "rotation_s": "Pages : secondes",
            "page_fixe": "Page épinglée", "matin_actif": "Rapport du matin", "matin_debut": "Matin : début", "matin_fin": "Matin : fin", "matin_detail": "Matin : détail", "cadre_actif": "Cadre photo",
            "cadre_duree_s": "Cadre : secondes par photo", "cadre_source": "Cadre : photos jouées", "photo_jour": "Photo du jour", "fond_anime": "Fond animé", "prix_kwh": "Prix du kWh",
            "nuit_decalage_coucher": "Nuit : minutes après le coucher", "nuit_decalage_lever": "Nuit : minutes après le lever", "cadre_ordre": "Cadre : ordre", "cadre_plage": "Cadre : à certaines heures",
            "cadre_debut": "Cadre : début", "meteo_ville": "Ville de la météo", "meteo_lat": "Météo : latitude", "meteo_lon": "Météo : longitude", "galerie_ecran": "Photos que voit l'écran sans code",
            "veille": "Veille de l'écran (minutes)", "suspendu": "Tout est suspendu", "forfait_go": "Go par mois", "eco": "économie de données", "eco_auto80": "économie automatique à 80 %",
            "eco_auto80_local": "économie automatique : la musique aussi", "eco_debit": "débit en économie", "cadre_fin": "Cadre : fin", "cadre_seul": "Cadre seul", "cadre_horloge": "Cadre : place de l'heure", "actif": "allumé", "soir": "soir", "seuil": "seuil"}


def _s_habitudes(h):
    c, a = h.ciel.reglages(), h.musique.auto()
    return {"pomodoro": h.pomodoro.reglages(), "resume_soir": _prendre(h.resume_soir.reglages(), "actif", "heure"), "luminosite": _prendre(c["luminosite"], "actif", "soir"),
            "alertes_meteo": {k: c[k] for k in ("gel", "pluie", "canicule") if k in c}, "musique": _prendre(a, "nuit_actif", "nuit_volume", "pause_critique")}


def _i_habitudes(h, d, r):
    for k, nom, fn in (("pomodoro", "Pomodoro", lambda v: h.pomodoro.agir(dict(v, action="regler"))), ("resume_soir", "Résumé du soir", lambda v: h.resume_soir.agir(v)),
                       ("luminosite", "Luminosité du soir", lambda v: h.ciel.agir(dict(v, action="luminosite"))), ("alertes_meteo", "Alertes météo", lambda v: h.ciel.agir(dict(v, action="alertes"))),
                       ("musique", "Musique la nuit", lambda v: h.musique.agir(dict(v, action="regler_auto")))):
        if isinstance(d.get(k), dict) and "action" not in d[k]:
            r.essayer(nom, lambda k=k, fn=fn: fn(d[k]))


def _s_routines(h):
    return {"routines": [_prendre(x, "id", "nom", "icone", "actions", "horaire") for x in h.routines.liste()],
            "automatisations": [_prendre(x, "id", "nom", "actif", "declencheur", "quoi", "delai_min", "vacances", "absent") for x in h.automatismes.liste()]}


def _i_routines(h, d, r):
    """Par les mêmes fonctions que POST /api/routines. Les marques « écran » et « jeton » ne sont même pas lues : elles arrivent éteintes."""
    h.state.set("routines", {"liste": [], "autos": [], "suspendu": h.routines.suspendu()})
    ro, au = h.routines, h.automatismes
    r.liste(h, "routines", "liste", _entrees(d.get("routines")), "nom", lambda x: ro._a_routine(_prendre(x, "nom", "icone", "actions", "horaire"), "session"))

    def une(x):
        """Ni marque « Permettre quand même » (elle n'est pas dans le fichier, et ne serait pas lue) : celle qui en a besoin arrive éteinte."""
        b = _prendre(x, "nom", "actif", "declencheur", "quoi", "delai_min", "vacances", "absent")
        try:
            au.agir("auto", b)
        except ApiError as ex:
            if ex.code != "tiers":
                raise
            au.agir("auto", dict(b, actif=False))
            r.refus.append("%s : arrive éteinte. Ouvre-la et coche « Permettre quand même » si c'est voulu." % str(x.get("nom"))[:40])
    r.liste(h, "routines", "autos", _entrees(d.get("automatisations")), "nom", une)


def _i_pcs(h, d, r):
    h.state.set("wol", [])
    ids = []
    for x in _entrees(d.get("pcs")):
        i = x.get("id")
        if r.essayer(x.get("nom"), lambda x=x: h.wol.add(x["nom"], x["mac"], x["diffusion"], x.get("ip") or "")):
            ids.append(i if isinstance(i, str) and re.fullmatch(r"m[0-9]{1,3}", i) and i not in ids else None)
    if None not in ids:
        for x, i in zip(h.state.get("wol"), ids):
            x["id"] = i


def _i_pieces(h, d, r):
    h.state.set("pieces", {"liste": []})
    p = h.pieces
    for x in _entrees(d.get("pieces")):
        if r.essayer(x.get("nom"), lambda x=x: p.agir(dict(_prendre(x, "nom", "icone"), action="piece"))):
            l = p.liste()
            i = l[-1]["id"] = r.ident("piece", len(l), l[-1]["nom"])
            h.state.set("pieces", {"liste": l})
            for ref in (x["refs"][:ENTREES_MAX] if isinstance(x.get("refs"), list) else []):
                r.essayer("%s, un appareil" % x["nom"], lambda ref=ref: p.agir({"action": "ranger", "ref": ref, "piece": i}))


def _i_sondes(h, d, r):
    h.state.set("sondes", {"cibles": []})
    r.liste(h, "sondes", "cibles", _entrees(d.get("cibles")), "nom", lambda x: h.sondes.agir(dict(_prendre(x, "nom", "type", "adresse", "intervalle_min"), action="cible", actif=False,
            **({"port": x["port"]} if x.get("port") is not None else {}))))


def _s_playlists(h):
    d = h.playlists._lire()
    return {"playlists": [_prendre(x, "id", "nom", "morceaux", "aleatoire") for x in d["listes"]], "plages": d["plages"]}


def _i_playlists(h, d, r):
    """1.0.74 : par la fonction de POST /api/playlists. La playlist en cours n'est pas dans le fichier : elle reste, si elle existe encore."""
    p, choix = h.playlists, h.playlists._lire()["choix"]
    h.state.set("playlists", {})
    ids = r.liste(h, "playlists", "listes", _entrees(d.get("playlists")), "nom", lambda x: p.agir(dict(_prendre(x, "nom", "morceaux", "aleatoire"), action="playlist")))
    for q in ("matin", "soir"):
        x = _prendre(_objet(_objet(d.get("plages")).get(q)), "de", "a", "playlist", "actif")
        if x:
            r.essayer("Playlist du " + q, lambda q=q, x=x: p.agir(dict({k: v for k, v in x.items() if v is not None}, action="plage", quand=q)))
    h.state.set("playlists", dict(p._lire(), choix=choix if choix in ids else None))


def _titre_favori(h, x):
    n = h.favoris._nom(x["type"], x["ref"])
    return (n and n[0]) or re.sub("[/-]", " ", x["ref"])


def _i_favoris(h, d, r):
    """1.0.74 : par la fonction de POST /api/favoris. Ce qui n'existe pas sur cette tour est écarté, et dit ; le nom du fichier ne sert qu'à le dire."""
    f, avant = h.favoris, {(x["type"], x["ref"]): x["id"] for x in h.favoris._lire()}
    h.state.set("favoris", [])
    for x in _entrees(d.get("favoris")):
        r.essayer(x.get("nom") or x.get("ref"), lambda x=x: f.agir(dict(_prendre(x, "type", "ref"), action="epingler")))
    h.state.set("favoris", [dict(x, id=avant.get((x["type"], x["ref"])) or r.ident("favori", x["type"], x["ref"])) for x in f._lire()])


def _i_apparence(h, d, r):
    for k, nom in (("theme", "Thème"), ("accent", "Teinte")):
        if k in d:
            r.essayer(nom, lambda k=k: h.apparence.agir({k: d[k]}))


def _i_accueil(h, d, r):
    """1.0.75 : par la fonction de POST /api/accueil. Un appareil absent du fichier garde sa disposition ; « null » : d'origine."""
    from .accueil import APPAREILS
    for a, nom in APPAREILS.items():
        if a in _objet(d.get("dispositions")):
            l = d["dispositions"][a]
            r.essayer("Accueil : " + nom, lambda a=a, l=l: h.accueil.agir({"appareil": a, "origine": True} if l is None else {"appareil": a, "tuiles": l}))


# ===================================================================================================== les fiches de l'aperçu
CHAMPS = {"texte": "texte", "couleur": "couleur", "date": "date", "icone": "icône", "annuel": "chaque année", "duree_s": "durée", "heure": "heure", "jours": "jours", "frequence": "fréquence",
          "jour_mois": "jour du mois", "depart": "départ", "annonce": "annonce", "notifier": "notification", "actif": "allumé", "genre": "genre", "jour": "jour", "mois": "mois", "annee": "année",
          "avance": "jours d'avance", "aube": "lumière d'aube", "quantite": "quantité", "coche": "coché", "mac": "adresse MAC", "ip": "adresse IP", "diffusion": "adresse de diffusion",
          "utilisateur": "compte", "actions": "actions", "horaire": "horaire", "ecran": "lançable depuis l'écran sans code", "jeton": "lançable par Siri", "declencheur": "déclencheur", "quoi": "ce qu'elle fait",
          "delai_min": "délai entre deux départs", "vacances": "pendant le mode Vacances", "absent": "pendant le mode Absent", "tiers": "« Permettre quand même »", "refs": "appareils", "type": "type",
          "adresse": "adresse", "port": "port", "intervalle_min": "minutes entre deux sondes", "nom": "nom", "fixe": "PC principal", "": "réglage"}
MOTS = {"mode": "mode", "duree": "pendant", "favori": "minuteur favori", "commande": "ordre", "valeur": "valeur", "page": "page", "teinte": "teinte", "intensite": "force", "minutes": "minutes", "eteindre": "éteindre",
        "texte": "texte", "cible": "PC", "app": "app", "sens": "ordre", "quand": "au", "decalage": "minutes de décalage", "seuil": "à partir de", "alerte": "alerte"}
VOLATILS = ("id", "modifie", "corrige")                      # ni affichés, ni comparés : le numéro interne, et la date du dernier enregistrement


def dire(v):
    if isinstance(v, bool):
        return "oui" if v else "non"
    if isinstance(v, list):
        return " ; ".join(dire(x) for x in v) or "rien"
    if isinstance(v, dict):
        return ", ".join("%s : %s" % (LIBELLES.get(k, CHAMPS.get(k, MOTS.get(k, k))), dire(x)) for k, x in v.items() if k not in VOLATILS)
    return "rien" if v in (None, "") else str(v)[:120]


def dire_action(a):
    from .routines import VERIFIER
    t = a.get("type")
    return (VERIFIER[t][2] if isinstance(t, str) and t in VERIFIER else str(t)[:40]) + "".join(" (%s)" % x for x in [", ".join("%s : %s" % (MOTS.get(k, k), dire(v)) for k, v in sorted(a.items()) if k != "type" and v is not None)] if x)


def _fiches(genre, l, titre=None, **dits):
    """[(genre, titre, identifiant, {champ: (valeur entière, ce qu'on en dit)})]. TOUS les champs gardés y sont, connus ou non : un champ ajouté demain sera comparé."""
    return [(genre, "%s « %s »" % (genre, str((titre(x) if titre else x.get("nom")) or "sans nom")[:60]), x.get("id"),
             {k: (v, dits[k](v) if k in dits else dire(v)) for k, v in x.items() if k not in VOLATILS}) for x in l]


def _un(titre, valeurs, sauf=()):
    """Des réglages simples : une fiche par réglage."""
    return [("Réglage", "%s%s" % (titre, LIBELLES.get(k, CHAMPS.get(k, k))), k, {"": (v, dire(v))}) for k, v in valeurs.items() if k not in sauf]


def _f_tableau(h):
    d = h.tableau._lire()
    return _fiches("Post-it", d["notes"], lambda x: x["texte"]) + _fiches("Compte à rebours", d["comptes"]) + _fiches("Minuteur favori", d["favoris"], duree_s=lambda v: "%d s" % v)


def _f_rappels(h):
    d = h.quotidien._lire()
    noms = {x["id"]: x["nom"] for x in d["rappels"]}
    return _fiches("Rappel", [x for x in d["rappels"] if x["frequence"] != "annee"]) + _fiches("Date", [x for x in d["rappels"] if x["frequence"] == "annee"]) + \
        [("Rappel affiché", "Rappel affiché en ce moment « %s »" % noms.get(c["id"], "?"), "carte" + c["id"], {}) for c in d["cartes"]] + \
        [("Déjà fait", "Marque « déjà fait » de « %s »" % noms.get(k, "?"), "fait" + k, {"": (v, str(v)[:20])}) for k, v in d["faits"].items()]


def _f_reveils(h):
    d = h.horloge._lire()
    return _fiches("Réveil", d["reveils"], lambda x: x["heure"] + (" " + x["nom"] if x["nom"] else "")) + _un("Sonneries : ", {"notifier": d["notifier"]}) + \
        ([("Répétition", "Réveil répété en ce moment", "repetition", {})] if d["repetition"] else []) + [("Déjà sonné", "Marque « déjà sonné »", "fait" + k, {"": (v, str(v)[:20])}) for k, v in d["faits"].items()]


def _f_ecran(h):
    v = h.ecran_vivant.reglages()
    return _un("", h.maison.reglages()) + [x for k in ("carrousel", "economiseur") for x in _un(k.capitalize() + " : ", v[k])] + _un("", {"veille": int(h.state.get("ecran_veille", 10))})


def _f_habitudes(h):
    c = h.ciel.reglages()
    return _un("Pomodoro : ", h.pomodoro.reglages()) + _un("Résumé du soir : ", h.resume_soir.reglages(), ("fait",)) + _un("Musique : ", h.musique.auto(), ("baisse",)) + \
        [x for k, n in (("luminosite", "Luminosité du soir"), ("gel", "Alerte gel"), ("pluie", "Alerte pluie"), ("canicule", "Alerte canicule")) if k in c for x in _un(n + " : ", c[k])]


def _f_routines(h):
    l = h.routines.liste()
    noms = {x["id"]: x["nom"] for x in l}
    quoi = lambda q: "lancer la routine « %s » : %s" % (noms.get(q["routine"], "disparue"), " ; ".join(dire_action(a) for x in l if x["id"] == q["routine"] for a in x["actions"])) if "routine" in q else dire_action(q["action"])      # noqa: E731
    return _fiches("Routine", l, actions=lambda v: " ; ".join(dire_action(a) for a in v)) + _fiches("Automatisation", h.automatismes.liste(), quoi=quoi) + _un("", {"suspendu": h.routines.suspendu()})


def _f_playlists(h):
    d = h.playlists._lire()
    noms = {x["id"]: x["nom"] for x in d["listes"]}
    return _fiches("Playlist", d["listes"], morceaux=lambda v: "%d (%s)" % (len(v), ", ".join("n° %d" % (n + 1) for n in v)), aleatoire=lambda v: "au hasard" if v else "dans l'ordre") + \
        [("Plage", "Playlist du %s" % q, q, {"": (p, "%s, de %s à %s, %s" % (noms.get(p["playlist"], "aucune"), p["de"], p["a"], "allumée" if p["actif"] else "éteinte"))}) for q, p in d["plages"].items()]


def _f_favoris(h):
    return [("Favori", "Favori « %s »" % _titre_favori(h, x), x["type"] + ":" + x["ref"], {"type": (x["type"], x["type"])}) for x in h.favoris._lire()]


def _f_apparence(h):
    from .favoris import NOMS_APPARENCE
    return [("Réglage", nom, k, {"": (v, NOMS_APPARENCE[v])}) for (k, v), nom in zip(sorted(h.apparence.status().items(), reverse=True), ("Thème par défaut", "Teinte par défaut"))]


def _f_accueil(h):
    from .accueil import APPAREILS, TAILLES, TUILES
    d = h.accueil._lire()
    return [("Accueil", "Accueil, " + nom, a, {"": (d.get(a), ", ".join("%s (%s)" % (TUILES[t], TAILLES[k]) for t, k in d[a]) if a in d else "disposition d'origine")}) for a, nom in APPAREILS.items()]


def _f_pieces(h):
    noms = {k: v["nom"] for k, v in h.pieces.appareils().items()}
    return _fiches("Pièce", h.pieces.liste(), refs=lambda v: ", ".join(noms.get(x, x) for x in v) or "aucun")


def _f_alertes(h):
    from .notifs import TYPES
    noms = {t[0]: t[1] for t in TYPES}
    return [("Alerte", "Alerte « %s »" % noms.get(k, k), k, {"": (v, "cochée" if v else "décochée")}) for k, v in h.notifs.reglages()["types"].items()]


def difference(avant, apres):
    """Ce qui change entre deux listes de fiches : [(phrase, tout ce qui a servi à la dire)]. Une fiche est retrouvée par son identifiant, à défaut par son titre."""
    out, reste = [], list(avant)
    for f in apres:
        a = next((x for x in reste if x[0] == f[0] and x[2] == f[2]), None) or next((x for x in reste if x[:2] == f[:2] and not any(y[2] == x[2] and y[0] == x[0] for y in apres)), None)
        if a is None:
            out.append(("Ajouté : %s%s" % (f[1], " : " + ", ".join("%s : %s" % (CHAMPS.get(k, k), d) for k, (v, d) in f[3].items() if k and k != "nom" and v not in (None, "", [], False)) if f[3] else ""), ["+", f[1], {k: v for k, (v, _) in f[3].items()}]))
            continue
        reste.remove(a)
        for k in list(f[3]) + [x for x in a[3] if x not in f[3]]:
            (v0, d0), (v1, d1) = a[3].get(k, (None, "rien")), f[3].get(k, (None, "rien"))
            if json.dumps(v0, sort_keys=True, default=str) != json.dumps(v1, sort_keys=True, default=str):
                out.append(("Changé : %s%s : %s, au lieu de %s" % (f[1] if a[1] == f[1] else "%s (avant : %s)" % (f[1], a[1]), " › " + CHAMPS.get(k, k) if k else "", d1, d0), ["~", a[1], f[1], k, v0, v1]))
    out += [("Retiré : %s" % a[1], ["-", a[1], {k: v for k, (v, _) in a[3].items()}]) for a in reste]
    ordre = lambda l, autres: [x[2] for x in l if any(y[0] == x[0] and y[2] == x[2] for y in autres)]      # noqa: E731
    if ordre(avant, apres) != ordre(apres, avant):
        out.append(("Changé : l'ordre de la liste", ["ordre", ordre(apres, avant)]))
    return out


# id, nom, clés de l'état touchées, exporter, importer, fiches (pour l'aperçu), note
F_DONNEES = ("forfait_go", "jour", "eco_auto80", "eco_auto80_local", "eco_debit")
SECTIONS = (
    ("tableau", "Post-it, comptes à rebours, minuteurs favoris", ("tableau",), _s_tableau, _i_tableau, _f_tableau, None),
    ("rappels", "Rappels, anniversaires et dates", ("quotidien", "anniversaires"), _s_rappels, _i_rappels, _f_rappels, None),
    ("reveils", "Réveils", ("horloge",), lambda h: {"reveils": [_prendre(x, "id", "heure", "jours", "nom", "actif", "aube") for x in h.horloge._lire()["reveils"]], "notifier": h.horloge._lire()["notifier"]},
     _i_reveils, _f_reveils, None),
    ("courses", "Liste de courses", ("courses",), lambda h: {"articles": h.courses._lire()}, _i_courses, lambda h: _fiches("Article", h.courses._lire()), None),
    ("ecran", "Écran de la tour et cadre photo", ("affichage", "ecran_vivant", "ecran_veille"), _s_ecran, _i_ecran, _f_ecran, "Ce que l'écran sans code voit des photos ne change pas."),
    ("habitudes", "Pomodoro, résumé du soir, météo, musique la nuit", ("pomodoro", "resume_soir", "ciel", "musique_auto"), _s_habitudes, _i_habitudes, _f_habitudes, None),
    ("donnees", "Forfait 4G", ("donnees_reglages",), lambda h: _prendre(h.donnees.reglages(), *F_DONNEES),
     lambda h, d, r: r.essayer("Forfait", lambda: h.donnees.regler(_prendre(d, *F_DONNEES))), lambda h: _un("Forfait : ", h.donnees.reglages(), ("alertes", "maj_alerte")), None),
    ("pcs", "PC à réveiller", ("wol",), lambda h: {"pcs": [_prendre(x, "id", "nom", "mac", "diffusion", "ip") for x in h.wol.targets() if not x["fixe"]]}, _i_pcs,
     lambda h: _fiches("PC", h.wol.targets()), None),
    ("playlists", "Playlists, matin et soir", ("playlists",), _s_playlists, _i_playlists, _f_playlists, None),
    ("routines", "Routines et automatisations", ("routines",), _s_routines, _i_routines, _f_routines, "Aucune n'arrive « lançable sans code » ni « Permettre quand même » : remets les marques à la main."),
    ("pieces", "Pièces de la maison", ("pieces",), lambda h: {"pieces": [_prendre(x, "nom", "icone", "refs") for x in h.pieces.liste()]}, _i_pieces, _f_pieces,
     "Seuls les appareils que cette tour connaît déjà y sont rangés."),
    ("sondes", "Sondes de disponibilité", ("sondes",), lambda h: {"cibles": [_prendre(x, "id", "nom", "type", "adresse", "port", "intervalle_min") for x in h.sondes.cibles()]}, _i_sondes,
     lambda h: _fiches("Cible", h.sondes.cibles()), "Elles arrivent éteintes : allume celles que tu veux."),
    ("alertes", "Alertes cochées", (CLE_NOTIFS,), lambda h: {"types": h.notifs.reglages()["types"]},
     lambda h, d, r: [r.essayer(k, lambda k=k, v=v: h.notifs.regler({"types": {k: v}})) for k, v in list(_objet(d.get("types")).items())[:ENTREES_MAX]], _f_alertes,
     "Seulement les cases : pas l'adresse où les alertes partent."),
    ("favoris", "Favoris épinglés", ("favoris",), lambda h: {"favoris": [dict(_prendre(x, "type", "ref"), nom=_titre_favori(h, x)) for x in h.favoris._lire()]}, _i_favoris, _f_favoris,
     "Un favori vers une routine, un minuteur, une playlist ou une app que cette tour n'a pas est laissé de côté."),
    ("apparence", "Thème et teinte par défaut", ("apparence",), lambda h: h.apparence.status(), _i_apparence, _f_apparence, "Le choix fait sur un appareil reste sur cet appareil."),
    ("accueil", "Accueil", ("accueil",), lambda h: {"dispositions": {a: h.accueil._lire().get(a) for a in ("tel", "pc", "ecran")}}, _i_accueil, _f_accueil,
     "Les tuiles, leur ordre et leur taille : téléphone, PC, écran de la tour."),
)
IDS = tuple(s[0] for s in SECTIONS)


class Transfert:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.Lock()                         # une dérivation de clé (32 Mo) à la fois
        self.ecriture = threading.Lock()                     # un import, ou une annulation, à la fois
        self.debit = Debit(self.sys.monotonic, maxi=10, fenetre=600)
        self.apercu = None                                   # {"id", "qui", "sections", "fin"} : le dernier fichier lu, déchiffré, en mémoire

    def status(self):
        a = self._avant()
        return {"sections": [{"id": i, "nom": n, "note": note} for i, n, _, _, _, _, note in SECTIONS], "non_emporte": list(NON_EMPORTE), "phrase_min": PHRASE_MIN,
                "annulable": {"t": a["t"], "sections": a["sections"]} if a else None}

    # ------------------------------------------------------------------------------------- exporter
    def exporter(self, b, client=None):
        if set(b) - {"action", "phrase", "sections"}:
            raise ApiError(400, "Champ non permis.", "champ")
        perso = self._noms()
        verifier_phrase(b.get("phrase"), perso)
        choix = self._choix(b.get("sections", list(IDS)))
        self.debit.compter(client)
        ombre = Ombre(self.hub)                              # une copie : l'export ne peut rien changer
        d = {"t": int(self.sys.now()), "sections": {i: s(ombre) for i, _, _, s, _, _, _ in SECTIONS if i in choix}}
        import time
        with self.lock:
            return {"fichier": chiffrer(self.sys, d, b["phrase"], perso), "nom": "configuration-ydz-%s.json" % time.strftime("%Y-%m-%d", time.localtime(self.sys.now()))}

    def _noms(self):
        """Les noms que quelqu'un essaierait : la ville, les Pi, les PC, les comptes."""
        l = [str(self.hub.maison.reglages().get("meteo_ville") or ""), self.hub.node.name] + [str(x.get(k) or "") for x in self.hub.wol.targets() for k in ("nom", "utilisateur")]
        return {y for x in l for y in "".join(c if c.isalpha() else " " for c in unicodedata.normalize("NFKD", x.lower()) if not unicodedata.combining(c)).split()}

    @staticmethod
    def _choix(v):
        if not isinstance(v, list) or not v or len(v) > len(IDS) or any(not isinstance(x, str) or x not in IDS for x in v) or len(set(v)) != len(v):
            raise ApiError(400, "Choisis au moins une section de la liste.", "sections")
        return v

    # ------------------------------------------------------------------------------------- importer
    def _rejouer(self, sections, choix):
        """(ombre après rejeu, {section: refus}) : les sections choisies, dans l'ordre de SECTIONS."""
        ombre, refus = Ombre(self.hub), {}
        for i, _, _, _, importer, _, _ in SECTIONS:
            if i in choix and isinstance(sections.get(i), dict):
                r = Rejeu()
                importer(ombre, sections[i], r)
                refus[i] = r.refus
        return ombre, refus

    def lire(self, b, qui, client=None):
        """{"action": "apercu", "fichier", "phrase"} : ce qui changerait, section par section. Rien n'est écrit."""
        if set(b) != {"action", "fichier", "phrase"}:
            raise ApiError(400, "Donne le fichier et sa phrase.", "champ")
        self.debit.compter(client)
        with self.lock:
            d = dechiffrer(self.sys, b["fichier"], b["phrase"])
        sections = {i: d["sections"][i] for i in IDS if isinstance(d["sections"].get(i), dict)}
        if not sections:
            raise ApiError(400, "Ce fichier ne contient aucun réglage que cette tour connaisse.", "fichier")
        return self._apercu(sections, qui, d.get("t"))

    def _comparer(self, sections, choix):
        """(ombre après rejeu, {section: refus}, {section: différence}) des sections choisies."""
        ombre, refus = self._rejouer(sections, choix)
        ici = Ombre(self.hub)
        return ombre, refus, {i: difference(fiches(ici), fiches(ombre)) for i, _, _, _, _, fiches, _ in SECTIONS if i in choix}

    @staticmethod
    def _empreinte(refus, diff, choix):
        return hashlib.sha256(json.dumps([[i, refus[i], [x for _, x in diff[i]]] for i in IDS if i in choix], sort_keys=True, default=str).encode()).hexdigest()

    def _apercu(self, sections, qui, t):
        _, refus, diff = self._comparer(sections, list(sections))
        out = []
        for i, nom, _, _, _, _, note in SECTIONS:
            if i not in sections:
                continue
            l = [x for x, _ in diff[i]]
            out.append({"id": i, "nom": nom, "note": note, "nb": len(l), "changements": l[:LIGNES_MAX], "refuses": refus[i][:LIGNES_MAX], "nb_refuses": len(refus[i])})
        self.apercu = {"id": "%s-%s" % (secrets.token_hex(8), self._empreinte(refus, diff, list(sections))[:32]), "qui": qui, "sections": sections, "t": t,
                       "vus": {i: self._empreinte(refus, diff, [i]) for i in sections}, "fin": self.sys.monotonic() + APERCU_S}
        return {"apercu": self.apercu["id"], "sections": out, "t": t if type(t) is int and 0 <= t < 2 ** 40 else None, "expire_s": APERCU_S}

    def importer(self, b, qui):
        """{"action": "importer", "apercu", "sections"} : les sections cochées de CET aperçu (preuve forte et bon déjà vérifiés)."""
        if set(b) != {"action", "apercu", "sections"}:
            raise ApiError(400, "Choisis les sections à importer.", "champ")
        choix = self._choix(b["sections"])
        if not self.ecriture.acquire(blocking=False):
            raise ApiError(409, "Un import est déjà en cours.", "occupe")
        try:
            return self._importer(b, choix, qui)
        finally:
            self.ecriture.release()

    def _importer(self, b, choix, qui):
        a = self.apercu
        if a is None or not isinstance(b["apercu"], str) or not hmac.compare_digest(a["id"].encode(), b["apercu"].encode("utf-8", "replace")) or a["qui"] != qui \
                or self.sys.monotonic() >= a["fin"]:
            raise ApiError(409, "Cet aperçu ne vaut plus : relis le fichier.", "apercu")
        if any(i not in a["sections"] for i in choix):
            raise ApiError(400, "Cette section n'est pas dans le fichier.", "sections")
        self.apercu = None
        ombre, refus, diff = self._comparer(a["sections"], choix)
        if any(self._empreinte(refus, diff, [i]) != a["vus"][i] for i in choix):      # un réglage a bougé, ou une section dépendait d'une autre, non cochée
            raise ApiError(409, "Ce qui changerait n'est plus ce que tu as vu. Rien n'a été importé : relis l'aperçu.", "apercu_change",
                           apercu=self._apercu({i: a["sections"][i] for i in a["sections"] if i in choix}, qui, a["t"]))
        valeurs = {}
        for i, _, cl, _, _, _, _ in SECTIONS:
            if i in choix and diff[i]:                       # une section où rien ne change n'est pas réécrite
                for k in cl:
                    v = ombre.notifs.reglages()["types"] if k == CLE_NOTIFS else ombre.state.get(k)
                    if v is not None:
                        valeurs[k] = v
        avant = {k: self._lire(k) for k in valeurs}
        try:
            # A73-15 : la copie d'avant attend sous un autre nom ; elle ne remplace la précédente qu'une fois l'import écrit
            self.sys.write(FICHIER_AVANT + ".neuf", json.dumps({"t": int(self.sys.now()), "sections": choix, "cles": avant}, ensure_ascii=True, separators=(",", ":")), mode=0o600)
            self._ecrire(valeurs)                            # une seule écriture : tout, ou rien
            try:
                self.sys.renommer(FICHIER_AVANT + ".neuf", FICHIER_AVANT)
            except OSError:
                self._remettre(avant)                        # sans copie d'avant, pas d'annulation possible : on défait
                raise
        except OSError:
            try:
                self.sys.remove(FICHIER_AVANT + ".neuf")
            except OSError:
                pass
            raise ApiError(507, "La tour n'a pas pu écrire (carte pleine ?). Rien n'a été importé.", "disque")
        if "routines" in choix:                              # une heure déjà passée aujourd'hui ne se rattrape pas, même après un redémarrage
            for x in self.hub.routines.liste() + self.hub.automatismes.liste():
                if x.get("horaire") or (x.get("declencheur") or {}).get("type") in ("heure", "soleil"):
                    self.hub.routines.noter_etat("faits", x["id"], int(self.sys.now()))
        return {"importees": choix, "refuses": {i: r[:LIGNES_MAX] for i, r in refus.items() if r}}

    def _lire(self, k):
        """La valeur actuelle d'une clé, dans une liste d'un élément ; liste vide : elle n'existe pas."""
        if k == CLE_NOTIFS:
            return [dict(self.hub.notifs.reglages()["types"])]
        with self.state.lock:
            return [copy.deepcopy(self.state.d[k])] if k in self.state.d else []

    def _ecrire(self, valeurs):
        v = dict(valeurs)
        if CLE_NOTIFS in v:
            v["notifications"] = dict(self.state.get("notifications") or {}, types=v.pop(CLE_NOTIFS))
        self.state.set_plusieurs(v)
        self._apres()

    def _apres(self):
        """Les modules relisent l'état à chaque usage ; ceux qui gardent quelque chose en mémoire l'oublient ici."""
        h = self.hub
        for fn in (h.maison._ecrire_nuit, h.routines.oublier_passe, h.donnees._recalculer_periode, lambda: setattr(h.ciel, "_minute", None), lambda: setattr(h.maison, "meteo", None),
                   lambda: setattr(h.musique, "_nuit_vue", None), h.publier):
            try:
                fn()
            except Exception as ex:                          # noqa: BLE001
                print("ydzd : après l'import : %r" % ex, flush=True)

    # ------------------------------------------------------------------------------------- annuler
    def _avant(self):
        try:
            d = json.loads(self.sys.read(FICHIER_AVANT, "", maxi=2 * 1024 * 1024) or "null")
        except (OSError, ValueError, RecursionError):
            return None
        permises = {k for s in SECTIONS for k in s[2]}
        if not isinstance(d, dict) or type(d.get("t")) is not int or not isinstance(d.get("cles"), dict) or not isinstance(d.get("sections"), list) or set(d["cles"]) - permises \
                or any(not isinstance(v, list) or len(v) > 1 for v in d["cles"].values()):
            return None
        return dict(d, sections=[i for i in IDS if i in d["sections"]])

    def _remettre(self, cles):
        self._ecrire({k: v[0] for k, v in cles.items() if v})
        for k, v in cles.items():
            if not v:
                self.state.delete(k)

    def annuler(self, b):
        """Remet les réglages d'avant le dernier import, une fois."""
        if set(b) != {"action"}:
            raise ApiError(400, "Champ non permis.", "champ")
        if not self.ecriture.acquire(blocking=False):
            raise ApiError(409, "Un import est déjà en cours.", "occupe")
        try:
            return self._annuler()
        finally:
            self.ecriture.release()

    def _annuler(self):
        d = self._avant()
        if d is None:
            raise ApiError(409, "Aucun import à annuler.", "rien")
        try:                                                 # la copie d'avant ne part qu'une fois les réglages remis
            self._remettre(d["cles"])
            self.sys.remove(FICHIER_AVANT)
        except OSError:
            raise ApiError(507, "La tour n'a pas pu écrire (carte pleine ?). Réessaie quand il y aura de la place.", "disque")
        return {"remises": d["sections"]}

"""Intégrité des fichiers de YDZ OS (1.0.66) : « quelqu'un (ou quelque chose) a-t-il changé le code de la tour ? ».

Au premier démarrage d'une version, ydzd note l'empreinte SHA-256 de chacun de ses fichiers (/opt/ydz : code, interface,
apps, scripts ; et les unités systemd de YDZ dans /etc/systemd/system). Ensuite, une fois par jour et dans le diagnostic,
il les recalcule et signale tout fichier MODIFIÉ, AJOUTÉ ou DISPARU sans installation depuis. Un changement voulu
(administrateur) s'accepte par un bouton, sous code PIN : la liste affichée devient la référence. La lecture se fait par blocs de 256 Ko, avec une pause régulière (fil de fond) pour ménager le disque.

CE QUE ÇA NE PROTÈGE PAS, honnêtement :
  - quelqu'un qui est déjà administrateur (root) sur la tour peut refaire la référence, ou changer ce module : ce contrôle
    voit une erreur, un disque qui s'abîme ou un intrus maladroit, pas un intrus soigneux ;
  - une modification faite AVANT le premier démarrage de la version (paquet déjà piégé, copie à la main puis redémarrage)
    entre dans la référence et n'est pas vue : c'est l'empreinte du paquet, vérifiée au téléchargement, qui couvre ce cas ;
  - une modification faite en même temps qu'un changement du fichier VERSION passe pour une mise à jour ;
  - le reste du système (noyau, Python, Docker, réglages de /etc/ydz, données des apps) n'est pas surveillé ;
  - les fichiers compilés de Python (__pycache__, *.pyc) sont ignorés : ils apparaissent quand on lance la commande ydz ;
    les copies d'éditeur (*~, *.swp, *.orig, *.rej) et .DS_Store aussi ;
  - pendant une installation (chaîne de mise à jour, apres.sh), rien n'est comparé.
"""
import hashlib
import json
import os
import re
import threading
import time

from . import paquet
from .core import ApiError
from .masque import propre

FICHIER = "/var/lib/ydz/integrite.json"
UNITES = "/etc/systemd/system"
RE_UNITE = re.compile(r"ydz[A-Za-z0-9@._~-]{0,60}")
BLOC = 256 * 1024
PAUSE_OCTETS, PAUSE_S = 1024 * 1024, 0.05
MAX_FICHIERS, MAX_OCTETS = 6000, 400 * 1024 * 1024
JOUR = 86400
LISTE_MAX = 200
RE_SIG = re.compile(r"[0-9a-f]{12}")
RE_IGNORES = re.compile(r"(?:.*(?:\.pyc|\.ydz-tmp|~|\.swp|\.orig|\.rej)|\.DS_Store)", re.S)
CMD_INSTALLATION = ["systemctl", "list-units", "--no-legend", "--plain", "--full", "--state=active,activating,deactivating",
                    "ydz-paquet-*.service", "ydz-maj-chaine.service"]
RE_SHA = re.compile(r"^(?:[0-9a-f]{64}|lien:[0-9a-f]{64}|special)$")


class Abandon(Exception):
    """Délai dépassé, arrêt du démon ou trop de fichiers : rien n'est conclu."""


class Integrite:
    def __init__(self, sys, base, stop=None, fichier=None, unites=None, state=None):
        self.sys, self.base, self.state = sys, base, state
        self.fichier, self.unites = fichier or FICHIER, unites or UNITES
        self.stop = stop or threading.Event()
        self.verrou = threading.Lock()
        self.resultat = None                # dernier résultat (dict) ou None
        self.dormir = time.sleep
        self.pas_avant = None               # monotonic : référence impossible à écrire, nouvel essai plus tard
        self._echec_dit = False
        self._derniers = None               # (marque, empreintes) du dernier contrôle, pour le bouton « J'ai fait ce changement »

    # --- lecture du disque ---------------------------------------------------------------------------------------
    def _chemins(self):
        """[(nom affiché, chemin réel)] : liens et fichiers spéciaux compris, dossiers jamais suivis par un lien."""
        out = []
        for racine, dossiers, noms in os.walk(self.base, followlinks=False):
            dossiers[:] = sorted(d for d in dossiers if d != "__pycache__")
            for n in sorted(noms) + [d for d in dossiers if os.path.islink(os.path.join(racine, d))]:
                if RE_IGNORES.fullmatch(n):
                    continue
                c = os.path.join(racine, n)
                out.append((os.path.relpath(c, self.base).replace(os.sep, "/"), c))
                if len(out) > MAX_FICHIERS:
                    raise Abandon("trop de fichiers")
        try:
            unites = sorted(os.listdir(self.unites))
        except OSError:
            unites = []
        for n in unites:
            c = os.path.join(self.unites, n)
            if not RE_UNITE.fullmatch(n) or RE_IGNORES.fullmatch(n):
                continue
            if os.path.isdir(c) and not os.path.islink(c):           # ydz-kiosk.service.d/…
                try:
                    out += [("systemd:%s/%s" % (n, x), os.path.join(c, x)) for x in sorted(os.listdir(c))[:50] if not RE_IGNORES.fullmatch(x)]
                except OSError:
                    pass
            else:
                out.append(("systemd:" + n, c))
        return out

    def _empreinte(self, chemin, compteur, pause, fin):
        if os.path.islink(chemin):
            return "lien:" + hashlib.sha256(os.readlink(chemin).encode("utf-8", "surrogateescape")).hexdigest()
        if not os.path.isfile(chemin):
            return "special"
        h = hashlib.sha256()
        fd = os.open(chemin, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            while True:
                b = f.read(BLOC)
                if not b:
                    return h.hexdigest()
                h.update(b)
                avant, compteur[0] = compteur[0], compteur[0] + len(b)
                if compteur[0] > MAX_OCTETS:
                    raise Abandon("trop d'octets")
                if self.stop.is_set() or (fin is not None and time.monotonic() > fin):
                    raise Abandon("délai dépassé")
                if pause and avant // PAUSE_OCTETS != compteur[0] // PAUSE_OCTETS:
                    self.dormir(PAUSE_S)

    def empreintes(self, pause=False, delai=None):
        fin = None if delai is None else time.monotonic() + delai
        out, compteur = {}, [0]
        for nom, chemin in self._chemins():
            try:
                out[nom] = self._empreinte(chemin, compteur, pause, fin)
            except FileNotFoundError:
                continue                     # disparu pendant la lecture : le calcul suivant tranchera
            except OSError:
                out[nom] = "special"         # illisible (disque abîmé) : signalé comme différent
        return out

    # --- référence -------------------------------------------------------------------------------------------------
    def version_disque(self):
        try:
            with open(os.path.join(self.base, "VERSION"), encoding="utf-8") as f:
                return f.read(40).strip()
        except OSError:
            return ""

    def paquets(self):
        """(horodatage du dernier paquet installé ou "", date de la dernière annulation ou 0) d'après les sauvegardes encore
        là. Lève Abandon si un paquet est à moitié copié."""
        try:
            noms = sorted((n for n in os.listdir(paquet.SAUVEGARDES) if paquet.RE_HORO.match(n)), key=paquet._cle_horo)
        except OSError:
            noms = []
        annule = 0
        for n in noms:
            try:
                with open(os.path.join(paquet.SAUVEGARDES, n, paquet.MANIFESTE), encoding="utf-8") as f:
                    m = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(m, dict):
                if n == noms[-1] and m.get("en_cours") is True:
                    raise Abandon("mise à jour en cours")
                if type(m.get("annulee")) in (int, float):
                    annule = max(annule, int(m["annulee"]))
        return (noms[-1] if noms else ""), annule

    def _installation_depuis(self, ref, version, dernier, annule):
        """Une vraie installation (ou un retour arrière) a-t-elle eu lieu depuis la référence ? VERSION différente, paquet PLUS
        RÉCENT que celui noté dans la référence, ou annulation plus récente. La purge des vieilles sauvegardes (« Libérer de
        l'espace ») ne fait que retirer des noms : elle ne compte jamais (A66-05)."""
        return ref["version"] != version or bool(dernier and (
            not ref["paquet"] or paquet._cle_horo(dernier) > paquet._cle_horo(ref["paquet"]))) or annule > ref["annule"]

    def installation_en_cours(self):
        """Chaîne de mise à jour ou apres.sh d'un paquet en marche (unités systemd) : on ne conclut rien (A66-13)."""
        r = self.sys.run(CMD_INSTALLATION, timeout=10)
        return r.ok and "ydz-" in r.out

    def _controle_possible(self):
        """(version, dernier paquet, dernière annulation), ou Abandon."""
        if self.installation_en_cours():
            raise Abandon("mise à jour en cours")
        return (self.version_disque(),) + self.paquets()

    def _lire_reference(self):
        """La référence, « abimee » si le fichier existe mais ne se relit pas, None s'il n'y en a pas."""
        brut = self.sys.read(self.fichier)
        if brut is None:
            return None
        try:
            d = json.loads(brut)
            f = d["fichiers"]
            if d.get("format") == 1 and isinstance(d["version"], str) and isinstance(d["paquet"], str) and type(d["annule"]) is int \
                    and (not d["paquet"] or paquet.RE_HORO.match(d["paquet"])) and isinstance(f, dict) \
                    and f and all(isinstance(k, str) and isinstance(v, str) and RE_SHA.match(v) for k, v in f.items()) \
                    and d.get("somme") == self._somme(f):
                return d
        except (ValueError, KeyError, TypeError, RecursionError):
            pass
        return "abimee"

    @staticmethod
    def _somme(fichiers):
        return hashlib.sha256(json.dumps(sorted(fichiers.items())).encode("utf-8", "surrogatepass")).hexdigest()

    def _ecrire_reference(self, marque, avant, fichiers):
        """`avant` : l'ancienne référence (ou None) ; son dernier paquet est gardé s'il est plus récent que ce qui reste."""
        version, dernier, annule = marque
        if isinstance(avant, dict) and avant["paquet"] and (not dernier or paquet._cle_horo(avant["paquet"]) > paquet._cle_horo(dernier)):
            dernier = avant["paquet"]
        if isinstance(avant, dict):
            annule = max(annule, avant["annule"])
        try:
            self.sys.write(self.fichier, json.dumps({"format": 1, "version": version, "paquet": dernier, "annule": annule,
                                                     "fichiers": fichiers, "somme": self._somme(fichiers),
                                                     "t": int(self.sys.now())}), mode=0o600)
        except OSError as ex:
            if not self._echec_dit:                    # une seule ligne au journal, pas une par essai (A66-13)
                print("ydzd : intégrité : la référence n'a pas pu être enregistrée (%s)" % ex.__class__.__name__, flush=True)
                self._echec_dit = True
            self.pas_avant = self.sys.monotonic() + 3600
            raise Abandon("la liste de référence n'a pas pu être enregistrée")
        self._echec_dit = False
        self._retenir_modifie(False)

    def _retenir_modifie(self, oui):
        """« Des fichiers ont changé » est retenu dans l'état : une référence effacée ou abîmée ENSUITE n'est alors jamais
        refaite toute seule (A66-05). Écrit seulement quand cela change."""
        try:
            if self.state is not None and bool(self.state.get("integrite_modifie")) != oui:
                self.state.set("integrite_modifie", oui)
        except Exception:
            pass

    # --- contrôle --------------------------------------------------------------------------------------------------
    def _calculer(self, pause, delai):
        marque = self._controle_possible()
        actuels = self.empreintes(pause, delai)
        if self._controle_possible() != marque:
            raise Abandon("mise à jour en cours")
        return marque, actuels

    def verifier(self, pause=False, delai=None):
        """Recalcule et compare. Rend le résultat ; lève Abandon si le calcul n'a pas pu finir (rien n'est conclu)."""
        if not self.verrou.acquire(timeout=0.5 if delai is not None else 5):
            raise Abandon("déjà en cours")
        try:
            ref = self._lire_reference()
            marque, actuels = self._derniers = self._calculer(pause, delai)
            perdue = not isinstance(ref, dict)
            if perdue and self.state is not None and self.state.get("integrite_modifie") is True:
                # la liste a disparu alors que des fichiers étaient changés : seul le bouton sous code la refait
                return self._resultat("modifie", marque, actuels, ["(liste de référence disparue ou abîmée)"], [], [])
            if perdue or self._installation_depuis(ref, *marque):
                self._ecrire_reference(marque, ref, actuels)
                return self._resultat("refaite" if ref == "abimee" else "reference", marque, actuels, [], [], [])
            f = ref["fichiers"]
            return self._resultat(None, marque, actuels, sorted(k for k in f if k in actuels and actuels[k] != f[k]),
                                  sorted(k for k in actuels if k not in f and not self._unite_de_ydz(k, actuels)),
                                  sorted(k for k in f if k not in actuels))
        finally:
            self.verrou.release()

    def _resultat(self, etat, marque, actuels, modifies, ajoutes, disparus):
        """« modifie » : au moins un fichier de /opt/ydz ; « unites » : seulement des réglages de services systemd."""
        tous = modifies + ajoutes + disparus
        unites = sum(1 for k in tous if k.startswith("systemd:"))
        etat = etat or ("modifie" if len(tous) > unites else "unites" if unites else "ok")
        r = {"etat": etat, "modifies": modifies, "ajoutes": ajoutes, "disparus": disparus, "t": int(self.sys.now()),
             "version": marque[0], "fichiers": len(actuels), "nb": len(tous) - unites, "unites": unites,
             "sig": hashlib.sha256(json.dumps([marque[0], [[k, actuels.get(k)] for k in tous]]).encode(
                 "utf-8", "surrogatepass")).hexdigest()[:12] if tous else None}
        if etat in ("modifie", "ok"):
            self._retenir_modifie(etat == "modifie")
        self.resultat = r
        return r

    def accepter(self, sig):
        """« J'ai fait ce changement » (bouton, preuve forte stricte exigée par la route) : la liste affichée devient la
        nouvelle référence. `sig` : celle de la liste que la personne a sous les yeux ; si d'autres fichiers ont changé
        entre-temps, rien n'est accepté."""
        if not isinstance(sig, str) or not RE_SIG.fullmatch(sig):
            raise ApiError(400, "Ouvre d'abord la liste des fichiers changés.", "sig")
        try:
            r = self.verifier(delai=25)
            if r["sig"] is None:
                return r
            if r["sig"] != sig:
                raise ApiError(409, "D'autres fichiers ont changé depuis : relis la liste, puis recommence.", "change")
            with self.verrou:                     # exactement ce qui vient d'être comparé, rien de plus récent
                marque, actuels = self._derniers
                ref = self._lire_reference()
                self._ecrire_reference(marque, ref if isinstance(ref, dict) else None, actuels)
                return self._resultat("reference", marque, actuels, [], [], [])
        except Abandon as ex:
            raise ApiError(409, "Impossible maintenant (%s) : réessaie dans quelques minutes." % ex, "occupe")

    @staticmethod
    def _unite_de_ydz(nom, actuels):
        """Une unité systemd identique à son modèle livré avec YDZ (terminal installé depuis l'interface) est normale."""
        return nom.startswith("systemd:") and actuels.get("systemd/" + nom[8:]) == actuels[nom]

    def du(self):
        if self.pas_avant is not None and self.sys.monotonic() < self.pas_avant:
            return False
        r = self.resultat
        return r is None or not 0 <= self.sys.now() - r["t"] < JOUR

    def prochain(self):
        return int(self.resultat["t"] + JOUR) if self.resultat else None

    def resume(self):
        """Pour l'état du nœud : jamais un nom de fichier."""
        r = self.resultat
        return {"etat": r["etat"], "nb": r["nb"], "unites": r["unites"], "sig": r["sig"], "t": r["t"]} if r else None

    def detail(self):
        """La liste des fichiers (sous code) : noms nettoyés, bornés."""
        r = self.resultat
        if not r:
            return {"etat": None}
        out = {k: r[k] for k in ("etat", "nb", "unites", "sig", "t", "version", "fichiers")}
        for k in ("modifies", "ajoutes", "disparus"):
            out[k] = [propre(x.encode("utf-8", "replace").decode("utf-8"), 160) for x in r[k][:LISTE_MAX]]
        return out

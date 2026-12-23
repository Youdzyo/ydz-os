"""Intégrité des fichiers de YDZ OS (1.0.66) : « quelqu'un (ou quelque chose) a-t-il changé le code de la tour ? ».

Au premier démarrage d'une version, ydzd note l'empreinte SHA-256 de chacun de ses fichiers (/opt/ydz : code, interface,
apps, scripts ; et les unités systemd de YDZ dans /etc/systemd/system). Ensuite, une fois par jour et dans le diagnostic,
il les recalcule et signale tout fichier MODIFIÉ, AJOUTÉ ou DISPARU alors que ni la version ni le dernier paquet installé
n'ont changé. La lecture se fait par blocs de 256 Ko, avec une pause régulière (fil de fond) pour ménager le disque.

CE QUE ÇA NE PROTÈGE PAS, honnêtement :
  - quelqu'un qui est déjà administrateur (root) sur la tour peut refaire la référence, ou changer ce module : ce contrôle
    voit une erreur, un disque qui s'abîme ou un intrus maladroit, pas un intrus soigneux ;
  - une modification faite AVANT le premier démarrage de la version (paquet déjà piégé, copie à la main puis redémarrage)
    entre dans la référence et n'est pas vue : c'est l'empreinte du paquet, vérifiée au téléchargement, qui couvre ce cas ;
  - une modification faite en même temps qu'un changement du fichier VERSION passe pour une mise à jour ;
  - le reste du système (noyau, Python, Docker, réglages de /etc/ydz, données des apps) n'est pas surveillé ;
  - les fichiers compilés de Python (__pycache__, *.pyc) sont ignorés : ils apparaissent quand on lance la commande ydz.
"""
import hashlib
import json
import os
import re
import threading
import time

from . import paquet
from .masque import propre

FICHIER = "/var/lib/ydz/integrite.json"
UNITES = "/etc/systemd/system"
RE_UNITE = re.compile(r"^ydz[a-z0-9@.-]{0,60}$")
BLOC = 256 * 1024
PAUSE_OCTETS, PAUSE_S = 1024 * 1024, 0.05
MAX_FICHIERS, MAX_OCTETS = 6000, 400 * 1024 * 1024
JOUR = 86400
LISTE_MAX = 200
RE_SHA = re.compile(r"^(?:[0-9a-f]{64}|lien:[0-9a-f]{64}|special)$")


class Abandon(Exception):
    """Délai dépassé, arrêt du démon ou trop de fichiers : rien n'est conclu."""


class Integrite:
    def __init__(self, sys, base, stop=None, fichier=None, unites=None):
        self.sys, self.base = sys, base
        self.fichier, self.unites = fichier or FICHIER, unites or UNITES
        self.stop = stop or threading.Event()
        self.verrou = threading.Lock()
        self.resultat = None                # dernier résultat (dict) ou None
        self.dormir = time.sleep

    # --- lecture du disque ---------------------------------------------------------------------------------------
    def _chemins(self):
        """[(nom affiché, chemin réel)] : liens et fichiers spéciaux compris, dossiers jamais suivis par un lien."""
        out = []
        for racine, dossiers, noms in os.walk(self.base, followlinks=False):
            dossiers[:] = sorted(d for d in dossiers if d != "__pycache__")
            for n in sorted(noms) + [d for d in dossiers if os.path.islink(os.path.join(racine, d))]:
                if n.endswith((".pyc", ".ydz-tmp")):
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
            if not RE_UNITE.match(n):
                continue
            if os.path.isdir(c) and not os.path.islink(c):           # ydz-kiosk.service.d/…
                try:
                    out += [("systemd:%s/%s" % (n, x), os.path.join(c, x)) for x in sorted(os.listdir(c))[:50]]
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
    def marque(self):
        """(version sur le disque, dernier paquet installé ou annulé) : change à chaque mise à jour légitime. Le second
        élément vaut None pendant qu'un paquet est en train d'être copié."""
        try:
            with open(os.path.join(self.base, "VERSION"), encoding="utf-8") as f:
                version = f.read(40).strip()
        except OSError:
            version = ""
        dernier = "aucun"
        try:
            noms = [n for n in os.listdir(paquet.SAUVEGARDES) if paquet.RE_HORO.match(n)]
        except OSError:
            noms = []
        if noms:
            n = max(noms, key=paquet._cle_horo)
            annules, en_cours = [], False
            for x in noms:
                try:
                    with open(os.path.join(paquet.SAUVEGARDES, x, paquet.MANIFESTE), encoding="utf-8") as f:
                        m = json.load(f)
                except (OSError, ValueError):
                    continue
                if isinstance(m, dict):
                    if m.get("annulee"):
                        annules.append(x)
                    if x == n and m.get("en_cours") is True:
                        en_cours = True
            if en_cours:
                return version, None
            dernier = n + ("/" + max(annules, key=paquet._cle_horo) if annules else "")
        return version, dernier

    def _lire_reference(self):
        """La référence, « abimee » si le fichier existe mais ne se relit pas, None s'il n'y en a pas."""
        brut = self.sys.read(self.fichier)
        if brut is None:
            return None
        try:
            d = json.loads(brut)
            f = d["fichiers"]
            if d.get("format") == 1 and isinstance(d["version"], str) and isinstance(d["paquet"], str) and isinstance(f, dict) \
                    and f and all(isinstance(k, str) and isinstance(v, str) and RE_SHA.match(v) for k, v in f.items()) \
                    and d.get("somme") == self._somme(f):
                return d
        except (ValueError, KeyError, TypeError, RecursionError):
            pass
        return "abimee"

    @staticmethod
    def _somme(fichiers):
        return hashlib.sha256(json.dumps(sorted(fichiers.items())).encode("utf-8", "surrogatepass")).hexdigest()

    def _ecrire_reference(self, version, dernier, fichiers):
        self.sys.write(self.fichier, json.dumps({"format": 1, "version": version, "paquet": dernier, "fichiers": fichiers,
                                                 "somme": self._somme(fichiers), "t": int(self.sys.now())}), mode=0o600)

    # --- contrôle --------------------------------------------------------------------------------------------------
    def verifier(self, pause=False, delai=None):
        """Recalcule et compare. Rend le résultat ; lève Abandon si le calcul n'a pas pu finir (rien n'est conclu)."""
        if not self.verrou.acquire(timeout=0.5 if delai is not None else 5):
            raise Abandon("déjà en cours")
        try:
            avant = self.marque()
            if avant[1] is None:
                raise Abandon("mise à jour en cours")     # fichiers à moitié copiés
            ref = self._lire_reference()
            actuels = self.empreintes(pause, delai)
            if self.marque() != avant:
                raise Abandon("mise à jour en cours")
            t = int(self.sys.now())
            neuve = ref is None or ref == "abimee" or (ref["version"], ref["paquet"]) != avant
            if neuve:
                self._ecrire_reference(avant[0], avant[1], actuels)
                etat = "refaite" if ref == "abimee" else "reference"
                r = {"etat": etat, "modifies": [], "ajoutes": [], "disparus": []}
            else:
                f = ref["fichiers"]
                r = {"modifies": sorted(k for k in f if k in actuels and actuels[k] != f[k]),
                     "ajoutes": sorted(k for k in actuels if k not in f and not self._unite_de_ydz(k, actuels)),
                     "disparus": sorted(k for k in f if k not in actuels)}
                r["etat"] = "modifie" if r["modifies"] or r["ajoutes"] or r["disparus"] else "ok"
            nb = len(r["modifies"]) + len(r["ajoutes"]) + len(r["disparus"])
            r.update(t=t, version=avant[0], fichiers=len(actuels), nb=nb, sig=hashlib.sha256(json.dumps(
                [avant, [[k, actuels.get(k)] for k in r["modifies"] + r["ajoutes"] + r["disparus"]]]).encode(
                "utf-8", "surrogatepass")).hexdigest()[:12] if nb else None)
            self.resultat = r
            return r
        finally:
            self.verrou.release()

    @staticmethod
    def _unite_de_ydz(nom, actuels):
        """Une unité systemd identique à son modèle livré avec YDZ (terminal installé depuis l'interface) est normale."""
        return nom.startswith("systemd:") and actuels.get("systemd/" + nom[8:]) == actuels[nom]

    def du(self):
        r = self.resultat
        return r is None or not 0 <= self.sys.now() - r["t"] < JOUR

    def prochain(self):
        return int(self.resultat["t"] + JOUR) if self.resultat else None

    def resume(self):
        """Pour l'état du nœud : jamais un nom de fichier."""
        r = self.resultat
        return {"etat": r["etat"], "nb": r["nb"], "sig": r["sig"], "t": r["t"]} if r else None

    def detail(self):
        """La liste des fichiers (sous code) : noms nettoyés, bornés."""
        r = self.resultat
        if not r:
            return {"etat": None}
        out = {k: r[k] for k in ("etat", "nb", "t", "version", "fichiers")}
        for k in ("modifies", "ajoutes", "disparus"):
            out[k] = [propre(x.encode("utf-8", "replace").decode("utf-8"), 160) for x in r[k][:LISTE_MAX]]
        return out

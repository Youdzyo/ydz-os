"""« Qui utilise le processeur » (1.0.62).

Justin voit « Processeur 100 % » sur l'accueil sans savoir pourquoi. Ce module répond, À LA DEMANDE seulement (le panneau
de l'interface ouvert relit toutes les 3 s ; rien ne tourne en continu) :

  - les 8 processus qui prennent le plus de processeur : deux relevés de /proc/<pid>/stat (temps utilisateur + système)
    écartés d'une demi-seconde, rapportés au total de tous les cœurs (/proc/stat, ligne « cpu ») : 100 % = toute la
    machine. Aucune commande lancée (ni top, ni ps) ;
  - pour chacun, le NOM COURT du programme (/proc/<pid>/stat, champ « comm », 15 caractères au plus), JAMAIS sa ligne de
    commande : les arguments peuvent contenir des mots de passe (/proc/<pid>/cmdline n'est jamais lu) ;
  - à quoi il appartient, d'après son groupe de contrôle (/proc/<pid>/cgroup) : une app Docker (identifiant du
    conteneur -> nom de l'app, d'après le dernier « docker ps » du relevé habituel, aucune commande de plus), l'écran de
    la tour (service ydz-kiosk), le service YDZ (ydzd, la chaîne de mise à jour, l'espace visiteurs), ou le système ;
  - la part de chaque conteneur (somme de ses processus) et une phrase en clair.

Coût : une lecture de /proc/<pid>/stat par processus, deux fois ; /proc/<pid>/cgroup seulement pour ceux qui ont
travaillé pendant l'intervalle. Deux demandes à moins d'une seconde d'écart reçoivent le même résultat ; un relevé de
moins de 30 s sert de point de départ au suivant (pas de nouvelle attente quand le panneau est ouvert).
Route : GET /api/processus (niveau « lecture » : écran de la tour, session PIN ou hub signé ; jamais l'espace visiteurs).
"""
import re
import threading
import time

ECHANTILLON_S = 0.5            # écart entre les deux relevés de la première demande
CACHE_S = 1.0                  # deux demandes à moins d'1 s : même réponse
BASE_MAX_S = 30.0              # un relevé de moins de 30 s sert de point de départ
TOP = 8
MAX_PROCESSUS = 4096           # au-delà, on s'arrête (machine anormale) : la réponse le dit
RE_PID = re.compile(r"^[0-9]{1,9}$")
RE_DOCKER = re.compile(r"(?:docker[-/]|/docker/)([0-9a-f]{64})")
RE_PROPRE = re.compile(r"[^\w .:/@+#=,-]", re.U)
UNITES_YDZ = ("ydzd.service", "ydz-maj-chaine", "ydz-visiteur.service", "ydz-terminal.service")
UNITE_ECRAN = "ydz-kiosk.service"


def lire_stat(texte):
    """Contenu de /proc/<pid>/stat -> (nom court, tics utilisateur + système) ou None.
    Le nom est entre la PREMIÈRE parenthèse ouvrante et la DERNIÈRE fermante (il peut lui-même en contenir)."""
    if not texte:
        return None
    a, b = texte.find("("), texte.rfind(")")
    if a < 0 or b < a:
        return None
    reste = texte[b + 1:].split()
    try:
        tics = int(reste[11]) + int(reste[12])
    except (IndexError, ValueError):
        return None
    return nom_propre(texte[a + 1:b]), tics


def nom_propre(nom):
    """Nom court affichable : sans caractère de contrôle ni de balisage, 32 caractères au plus."""
    n = RE_PROPRE.sub("", str(nom or ""))[:32].strip()
    return n or "?"


def total_cpu(texte):
    """Ligne « cpu » de /proc/stat -> (somme des tics de tous les cœurs, tics inactifs) ou (None, None)."""
    for ligne in (texte or "").splitlines():
        if ligne.startswith("cpu "):
            v = [int(x) for x in ligne.split()[1:9] if x.isdigit()]
            if len(v) >= 4:
                return sum(v), v[3] + (v[4] if len(v) > 4 else 0)
    return None, None


def appartenance(cgroup, ids):
    """(genre, app, conteneur) d'après le contenu de /proc/<pid>/cgroup et la table {identifiant: {"nom", "app"}} des
    conteneurs. genre : « app », « conteneur » (conteneur hors YDZ), « ecran », « ydz » ou « systeme »."""
    t = cgroup or ""
    m = RE_DOCKER.search(t)
    if m:
        c = ids.get(m.group(1)) or {}
        if c.get("app"):
            return "app", c["app"], c.get("nom")
        return "conteneur", None, c.get("nom") or m.group(1)[:12]
    if UNITE_ECRAN in t:
        return "ecran", None, None
    if any(u in t for u in UNITES_YDZ):
        return "ydz", None, None
    return "systeme", None, None


class Processeur:
    def __init__(self, sys, ids_fn=lambda: {}, noms_fn=lambda app: app, coeurs=4):
        self.sys = sys
        self.ids_fn = ids_fn            # identifiants des conteneurs (dernier « docker ps » du relevé habituel)
        self.noms_fn = noms_fn          # nom d'affichage d'une app (catalogue)
        self.coeurs = coeurs
        self.lock = threading.Lock()
        self._base = None               # (monotonic, total, {pid: (nom, tics)})
        self._resultat = None           # (monotonic, résultat)
        self.releves = 0                # nombre de relevés de /proc (essais : « jamais en continu »)
        self.attendre = time.sleep

    def _releve(self):
        self.releves += 1
        total, inactif = total_cpu(self.sys.read("/proc/stat", ""))
        procs = {}
        for p in self.sys.listdir("/proc"):
            if not RE_PID.match(p):
                continue
            if len(procs) >= MAX_PROCESSUS:
                break
            st = lire_stat(self.sys.read("/proc/%s/stat" % p))
            if st:
                procs[p] = st
        return self.sys.monotonic(), total, procs, inactif

    def mesurer(self):
        """Le résultat (dict). Deux relevés : le précédent s'il a moins de 30 s, sinon un nouveau puis une demi-seconde."""
        with self.lock:
            mono = self.sys.monotonic()
            if self._resultat and mono - self._resultat[0] < CACHE_S:
                return self._resultat[1]
            base = self._base
            if base is None or mono - base[0] > BASE_MAX_S or mono - base[0] < 0.2:
                base = self._releve()
                self.attendre(ECHANTILLON_S)
            fin = self._releve()
            self._base = fin
            res = self._calculer(base, fin)
            self._resultat = (self.sys.monotonic(), res)
            return res

    def _calculer(self, a, b):
        tot_a, pa = a[1], a[2]
        tot_b, pb = b[1], b[2]
        dt = (tot_b - tot_a) if tot_a is not None and tot_b is not None else 0
        ids = {}
        try:
            ids = dict(self.ids_fn() or {})
        except Exception:
            ids = {}
        lignes = []
        for pid, (nom, tics) in pb.items():
            av = pa.get(pid)
            if not av or av[0] != nom or tics < av[1]:
                continue                     # processus né entre les deux relevés (ou pid réutilisé) : ignoré
            d = tics - av[1]
            if d > 0 and dt > 0:
                lignes.append((d, pid, nom))
        groupes, conteneurs = {}, {}
        total_procs = 0.0
        sortie = []
        lignes.sort(key=lambda x: -x[0])
        for d, pid, nom in lignes:
            pct = 100.0 * d / dt
            total_procs += pct
            genre, app, cont = appartenance(self.sys.read("/proc/%s/cgroup" % pid, "") or "", ids)
            cle = (genre, app or cont if genre in ("app", "conteneur") else None)
            groupes[cle] = groupes.get(cle, 0.0) + pct
            if genre in ("app", "conteneur") and cont:
                c = conteneurs.setdefault(cont, {"conteneur": nom_propre(cont), "app": app, "pct": 0.0})
                c["pct"] += pct
            if len(sortie) < TOP:
                sortie.append({"nom": nom, "pct": round(pct, 1), "genre": genre, "app": app,
                               "app_nom": nom_propre(self.noms_fn(app)) if app else None,
                               "conteneur": nom_propre(cont) if cont else None})
        machine = total_procs
        if dt > 0 and a[3] is not None and b[3] is not None:
            machine = 100.0 * (dt - (b[3] - a[3])) / dt      # toute la machine (processus trop brefs compris)
        parts = sorted(({"genre": g, "app": k if g == "app" else None,
                         "nom": self._nom_groupe(g, k), "pct": round(v, 1)} for (g, k), v in groupes.items()),
                       key=lambda x: -x["pct"])
        return {"t": int(self.sys.now()), "processus": sortie,
                "conteneurs": sorted(({"conteneur": c["conteneur"], "app": c["app"],
                                       "app_nom": nom_propre(self.noms_fn(c["app"])) if c["app"] else None,
                                       "pct": round(c["pct"], 1)} for c in conteneurs.values()), key=lambda x: -x["pct"]),
                "parts": parts, "total_pct": round(max(0.0, min(100.0, machine)), 1), "coeurs": self.coeurs,
                "phrase": phrase(parts, machine), "complet": len(pb) < MAX_PROCESSUS,
                "intervalle_s": round(max(0.0, b[0] - a[0]), 1)}

    def _nom_groupe(self, genre, cle):
        if genre == "app":
            return nom_propre(self.noms_fn(cle))
        if genre == "conteneur":
            return "Conteneur « %s »" % nom_propre(cle)
        return {"ecran": "Écran de la tour", "ydz": "Service YDZ", "systeme": "Système"}.get(genre, "Système")


def phrase(parts, total):
    """La phrase d'explication, en clair."""
    if not parts or total < 15:
        return "Le processeur est presque au repos en ce moment."
    p = parts[0]
    pct = "%d %%" % round(p["pct"])
    if p["genre"] == "app":
        return "C'est l'app « %s » qui occupe le processeur (%s de la machine)." % (p["nom"], pct)
    if p["genre"] == "conteneur":
        return "C'est un conteneur Docker hors du catalogue YDZ (%s) qui occupe le processeur (%s)." % (p["nom"], pct)
    if p["genre"] == "ecran":
        return ("C'est l'écran de la tour (le navigateur qui affiche l'interface) qui occupe le processeur (%s). "
                "Une page animée ou une vidéo en est souvent la cause." % pct)
    if p["genre"] == "ydz":
        return "C'est le service YDZ lui-même qui occupe le processeur (%s)." % pct
    return "C'est le système (Linux et ses services) qui occupe le processeur (%s)." % pct


GENRES = ("app", "conteneur", "ecran", "ydz", "systeme")
RE_APP = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def filtrer(d):
    """A62-10 : la réponse d'un nœud pair, relayée par le hub, est refaite champ par champ : genres de la liste, textes
    courts et nettoyés, nombres finis et bornés, 8 processus et 16 lignes au plus. Rien d'autre ne passe."""
    d = d if isinstance(d, dict) else {}

    def nombre(v, maxi=100.0):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            return None
        return round(max(0.0, min(maxi, float(v))), 1)

    def texte(v, n=40):
        return nom_propre(v)[:n] if isinstance(v, str) and v else None

    def app_id(v):
        return v if isinstance(v, str) and RE_APP.match(v) else None

    def genre(v):
        return v if v in GENRES else "systeme"
    procs = []
    for p in (d.get("processus") if isinstance(d.get("processus"), list) else [])[:TOP]:
        if isinstance(p, dict) and texte(p.get("nom")) and nombre(p.get("pct")) is not None:
            procs.append({"nom": texte(p["nom"]), "pct": nombre(p["pct"]), "genre": genre(p.get("genre")),
                          "app": app_id(p.get("app")), "app_nom": texte(p.get("app_nom")),
                          "conteneur": texte(p.get("conteneur"), 64)})
    conts = []
    for c in (d.get("conteneurs") if isinstance(d.get("conteneurs"), list) else [])[:16]:
        if isinstance(c, dict) and texte(c.get("conteneur"), 64) and nombre(c.get("pct")) is not None:
            conts.append({"conteneur": texte(c["conteneur"], 64), "app": app_id(c.get("app")),
                          "app_nom": texte(c.get("app_nom")), "pct": nombre(c["pct"])})
    parts = []
    for p in (d.get("parts") if isinstance(d.get("parts"), list) else [])[:16]:
        if isinstance(p, dict) and texte(p.get("nom"), 60) and nombre(p.get("pct")) is not None:
            parts.append({"genre": genre(p.get("genre")), "app": app_id(p.get("app")), "nom": texte(p["nom"], 60),
                          "pct": nombre(p["pct"])})
    total = nombre(d.get("total_pct"))
    coeurs = d.get("coeurs") if isinstance(d.get("coeurs"), int) and not isinstance(d.get("coeurs"), bool) \
        and 1 <= d.get("coeurs") <= 256 else None
    t = d.get("t") if isinstance(d.get("t"), int) and not isinstance(d.get("t"), bool) and 0 <= d["t"] < 2**40 else None
    return {"t": t, "processus": procs, "conteneurs": conts, "parts": parts, "total_pct": total or 0.0,
            "coeurs": coeurs, "phrase": phrase(parts, total or 0.0), "complet": d.get("complet") is True,
            "intervalle_s": nombre(d.get("intervalle_s"), 3600.0)}

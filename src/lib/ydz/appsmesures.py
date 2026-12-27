"""Mesures par app (1.0.67) : octets reçus et envoyés, processeur, mémoire, redémarrages, temps de réponse.

D'où viennent les chiffres (au plus économique) : les fichiers du NOYAU, une lecture par minute, sans `docker stats` (il
coûte deux secondes de processeur à Docker et arrondit ses compteurs : « 1.23GB »).
  - `docker inspect` (une commande pour tous les conteneurs, au plus toutes les 5 minutes, ou quand un conteneur vient de
    changer) donne le numéro du processus principal, l'heure de démarrage et le nombre de redémarrages ;
  - /proc/<pid>/cgroup DOIT contenir l'identifiant complet du conteneur (un numéro de processus réutilisé est donc écarté) ;
  - /proc/<pid>/net/dev : les compteurs de SON réseau (interfaces eth*). « reçu » = reçu par l'app ;
  - /sys/fs/cgroup/<groupe du conteneur>/cpu.stat, memory.current, memory.stat.

Limites, dites en clair dans l'interface : c'est le trafic TOTAL de l'app (réseau de la maison compris) ; une app en réseau
« hôte » partage les compteurs de la tour : non mesurable ; un conteneur qui emprunte le réseau d'un autre
(network_mode: service:…) n'est pas compté deux fois.

Remises à zéro : les compteurs d'un conteneur repartent de zéro quand il redémarre. On garde, par conteneur, l'heure de son
démarrage et la dernière valeur lue : même démarrage -> l'écart ; nouveau démarrage -> la valeur entière ; conteneur jamais
vu, mais démarré avant la dernière lecture (premier passage de la 1.0.67) -> point de départ, rien n'est compté. Jamais de
chiffre négatif, jamais de saut au-delà de ce qu'une carte réseau peut transporter. Ce qui passe entre la dernière lecture
et l'arrêt d'un conteneur (une minute au plus) n'est pas compté. Le trafic entre deux conteneurs d'une même app est compté
des deux côtés ; les téléchargements d'images sont faits par Docker, hors de tout conteneur : attribués à aucune app.

Écriture : /var/lib/ydz/apps-mesures.json (0600), au plus une fois par heure, et à l'arrêt du démon, si quelque chose a
changé. 35 jours, 64 apps et 128
conteneurs au plus.
"""
import calendar
import json
import re
import threading
import time

from .donnees import DEBIT_MAX_OCTETS_S, OCTETS_MAX, entier, jour_de
from .metrics import parse_netdev

FICHIER = "/var/lib/ydz/apps-mesures.json"
JOURS_GARDES = 35
JOURS_REDEM = 7
MAX_APPS = 64
MAX_CONTENEURS = 128
RELEVE_S = 60                  # une lecture des compteurs par minute
INSPECT_S = 300                # `docker inspect` : au plus toutes les 5 minutes…
INSPECT_ANOMALIE_S = 30        # … ou 30 s quand un conteneur vient de changer (redémarrage, démarrage récent)
ECRITURE_S = 3600
REPONSE_S = 300                # une mesure du temps de réponse par app toutes les 5 minutes au plus
REPONSE_DELAI = 3.0
BOUCLE_N, BOUCLE_S = 3, 600    # « redémarre en boucle » : 3 redémarrages en 10 minutes
FORMAT = ('{"id":{{json .Id}},"pid":{{.State.Pid}},"debut":{{json .State.StartedAt}},"redem":{{.RestartCount}},'
          '"oom":{{.State.OOMKilled}},"etat":{{json .State.Status}},"code":{{.State.ExitCode}},'
          '"reseau":{{json .HostConfig.NetworkMode}},"politique":{{json .HostConfig.RestartPolicy.Name}},'
          '"nano":{{.HostConfig.NanoCpus}},"memoire":{{.HostConfig.Memory}}}')
RE_ID = re.compile(r"[0-9a-f]{64}")
RE_APP = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
RE_JOUR = re.compile(r"\d{4}-\d{2}-\d{2}")
RE_ETH = re.compile(r"eth\d{1,3}")
RE_CGROUPE = re.compile(r"^0::(/[A-Za-z0-9_./:@\\-]{1,400})$", re.M)
RE_DEBUT = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d+)?Z")
RE_RECENT = re.compile(r"^(?:Up (?:Less than a second|\d+ seconds?|About a minute)|Restarting)")
RE_CHEMIN_WEB = re.compile(r"/[A-Za-z0-9/_.-]{0,100}")


def epoch(texte):
    """« 2026-12-23T10:11:12.123456789Z » -> epoch, ou None (« 0001-01-01… » : jamais démarré)."""
    m = RE_DEBUT.fullmatch(texte or "")
    try:
        t = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S")) if m else 0
    except (ValueError, OverflowError):
        return None
    return t if t > 0 else None


def lire_inspect(texte):
    """Sortie de `docker inspect --format FORMAT` -> {identifiant: fiche}. Une ligne illisible est ignorée."""
    out = {}
    for l in (texte or "").splitlines():
        try:
            d = json.loads(l)
        except ValueError:
            continue
        if not isinstance(d, dict) or not RE_ID.fullmatch(str(d.get("id"))):
            continue
        out[d["id"]] = {"pid": d["pid"] if entier(d.get("pid"), 1, 2 ** 31) else None, "debut": epoch(d.get("debut")),
                        "redem": d["redem"] if entier(d.get("redem"), 0, 10 ** 9) else 0, "oom": d.get("oom") is True,
                        "etat": str(d.get("etat") or "")[:20], "code": d["code"] if entier(d.get("code"), -1, 65535) else None,
                        "reseau": str(d.get("reseau") or "")[:120],
                        # A67-07 : ce que Docker applique VRAIMENT (0 : aucune limite) ; None si Docker ne l'a pas dit
                        "politique": str(d["politique"])[:20] if isinstance(d.get("politique"), str) else None,
                        "nano": d["nano"] if entier(d.get("nano"), 0, 2 ** 60) else None,
                        "memoire": d["memoire"] if entier(d.get("memoire"), 0, 2 ** 60) else None}
    return out


def fini_normalement(f):
    """Service « une fois » (init-droits…) : terminé avec le code 0, et Docker ne doit pas le relancer."""
    return f["etat"] == "exited" and f["code"] == 0 and f["politique"] in (None, "", "no", "on-failure")


def inspecter(sys, ids, timeout=15):
    ids = [i for i in ids if RE_ID.fullmatch(i)][:MAX_CONTENEURS]
    if not ids:
        return {}
    return lire_inspect(sys.run(["docker", "inspect", "--type", "container", "--format", FORMAT] + ids, timeout=timeout).out)


class Mesures:
    def __init__(self, sys, conteneurs, ids, installees, catalogue):
        """conteneurs() : dernier `docker ps` ; ids() : {identifiant: {"nom", "app"}} ; installees() : apps installées."""
        self.sys, self.conteneurs, self.ids, self.installees, self.catalogue = sys, conteneurs, ids, installees, catalogue
        self.lock = threading.RLock()
        self.fiches = {}               # identifiant -> fiche de `docker inspect`
        self.muets = set()             # conteneurs en marche dont le groupe de contrôle ne se lit pas (cgroups v1…)
        self.usage = {}                # identifiant -> [(mono, µs de processeur)…2, mémoire]
        self.boucles = {}              # app -> [instants (mono) des redémarrages récents]
        self.reponses = {}             # app -> {"t", "ms", "code", "mono"}
        self._lu = self._inspecte = None
        self._etats = {}
        self._change = False
        self._ecrit = sys.monotonic()
        self._sale = False
        self.ecritures = 0
        self._fil_reponses = None
        self._charger()

    # --- état gardé ----------------------------------------------------------------------------------
    def _charger(self):
        try:
            d = json.loads(self.sys.read(FICHIER, "", maxi=2_000_000) or "{}")
        except TypeError:                    # système d'essai sans lecture bornée
            try:
                d = json.loads(self.sys.read(FICHIER, "") or "{}")
            except ValueError:
                d = {}
        except (OSError, ValueError, RecursionError):
            d = {}
        d = d if isinstance(d, dict) else {}

        def table(v):
            return v if isinstance(v, dict) else {}
        self.jours, self.redem, self.der = {}, {}, {}
        for j, apps in list(table(d.get("jours")).items())[:200]:
            if RE_JOUR.fullmatch(str(j)):
                self.jours[j] = {a: [v[0], v[1]] for a, v in list(table(apps).items())[:MAX_APPS] if RE_APP.fullmatch(a)
                                 and isinstance(v, list) and len(v) == 2 and all(entier(x, 0, OCTETS_MAX) for x in v)}
        for j, apps in list(table(d.get("redemarrages")).items())[:60]:
            if RE_JOUR.fullmatch(str(j)):
                self.redem[j] = {a: n for a, n in list(table(apps).items())[:MAX_APPS] if RE_APP.fullmatch(a) and entier(n, 0, 10 ** 6)}
        for c, v in list(table(d.get("conteneurs")).items())[:MAX_CONTENEURS]:
            if RE_ID.fullmatch(c) and isinstance(v, dict) and all(entier(v.get(k), 0, 2 ** 64) for k in ("debut", "rx", "tx", "redem")):
                self.der[c] = {k: v[k] for k in ("debut", "rx", "tx", "redem")}
        self.t = d.get("t") if entier(d.get("t"), 0, 2 ** 40) else None
        self._borner()

    def _borner(self):
        demain = jour_de(self.sys.now() + 86400)          # une horloge partie dans le futur ne laisse pas de jour fantôme
        self.jours = dict(sorted((j, v) for j, v in self.jours.items() if j <= demain)[-JOURS_GARDES:])
        self.redem = dict(sorted((j, v) for j, v in self.redem.items() if j <= demain)[-JOURS_REDEM - 1:])

    def sauver(self, force=False):
        with self.lock:
            if not self._sale or (not force and self.sys.monotonic() - self._ecrit < ECRITURE_S):
                return False
            self._borner()
            self._ecrit = self.sys.monotonic()             # un disque plein n'est pas réessayé à chaque tour
            try:
                self.sys.write(FICHIER, json.dumps({"v": 1, "t": self.t, "jours": self.jours, "redemarrages": self.redem,
                                                    "conteneurs": self.der}, separators=(",", ":")), mode=0o600)
            except Exception:
                return False
            self._sale = False
            self.ecritures += 1
            return True

    # --- relevé --------------------------------------------------------------------------------------
    def _suivis(self):
        inst = self.installees()
        return {c: x["app"] for c, x in list(self.ids().items())[:MAX_CONTENEURS] if x.get("app") in inst}

    def anomalie(self):
        """Vrai si le dernier `docker ps` montre un conteneur d'app qui a changé d'état, vient de démarrer ou redémarre."""
        etats = {c.get("nom"): c.get("etat") for c in self.conteneurs() if c.get("app")}
        self._change, self._etats = self._change or etats != self._etats, etats
        return self._change or any(c.get("app") and RE_RECENT.match(c.get("statut") or "") for c in self.conteneurs())

    def tick(self):
        """Faut-il faire un relevé maintenant ? (appelé à chaque tour de boucle, sans rien lire)."""
        if not self._suivis() and not self.der:
            return False
        mono = self.sys.monotonic()
        depuis = None if self._lu is None else mono - self._lu
        return depuis is None or depuis >= RELEVE_S or (depuis >= INSPECT_ANOMALIE_S and self.anomalie())

    def relever(self):
        """Un relevé complet. Renvoie les apps qui viennent de redémarrer toutes seules."""
        with self.lock:
            mono, now = self.sys.monotonic(), int(self.sys.now())
            suivis = self._suivis()
            anomalie = self.anomalie()
            self._change = False
            self._lu = mono
            neufs = self._neufs(suivis)
            avant = (json.dumps(self.jours), json.dumps(self.redem), json.dumps(self.der))
            if suivis and (self._inspecte is None or neufs or anomalie or mono - self._inspecte >= INSPECT_S):
                self._inspecte = mono
                self.fiches.update(inspecter(self.sys, sorted(suivis)))
                self.muets = {c for c in self._en_marche(suivis) if not self._groupe(c)}
            for t in (self.fiches, self.usage):
                for c in [c for c in t if c not in suivis]:
                    t.pop(c)
            redemarrees = set()
            for c, app in suivis.items():
                f = self.fiches.get(c)
                if f and f["debut"]:
                    if self._compter(c, app, f, now, mono):
                        redemarrees.add(app)
                    self._usage(c, mono)
            for c in [c for c in self.der if c not in suivis]:
                self.der.pop(c)
            self.t = now
            if avant != (json.dumps(self.jours), json.dumps(self.redem), json.dumps(self.der)):      # A67-05 : rien de neuf, rien d'écrit
                self._sale = True
            for a in list(self.boucles):
                self.boucles[a] = [x for x in self.boucles[a] if mono - x < BOUCLE_S]
                if not self.boucles[a]:
                    del self.boucles[a]
        self.sauver()
        return redemarrees

    def _en_marche(self, suivis):
        marche = {c.get("nom") for c in self.conteneurs() if c.get("etat") in ("running", "paused")}
        ids = self.ids()
        return [c for c in suivis if (ids.get(c) or {}).get("nom") in marche]

    def _neufs(self, suivis):
        """Conteneurs dont la fiche manque ou ne correspond plus. A67-05 : un conteneur ARRÊTÉ n'a plus de processus, il n'est pas
        « neuf » ; un groupe de contrôle illisible sur ce système n'est redemandé qu'au rythme normal (5 min)."""
        marche = set(self._en_marche(suivis))
        return [c for c in suivis if c not in self.fiches or (c in marche and c not in self.muets and not self._groupe(c))]

    def _groupe(self, c):
        """Chemin du groupe de contrôle du conteneur, vérifié : son processus principal est bien le sien. None sinon."""
        f = self.fiches.get(c)
        if not f or not f["pid"]:
            return None
        m = RE_CGROUPE.search(self.sys.read("/proc/%d/cgroup" % f["pid"], "") or "")
        if not m or c not in m.group(1) or ".." in m.group(1):
            return None
        return m.group(1)

    def _compter(self, c, app, f, now, mono):
        d = self.der.get(c)
        nouveau = d is None and self.t is not None and f["debut"] >= self.t - 5     # né depuis la dernière lecture
        # redémarrages tout seuls (compteur de Docker : remis à zéro par un démarrage à la main)
        n = 0
        if d is not None:
            n = f["redem"] - d["redem"] if f["redem"] >= d["redem"] else f["redem"]
        elif nouveau:
            n = f["redem"]
        if n:
            j = self.redem.setdefault(jour_de(now), {})
            j[app] = min(10 ** 6, j.get(app, 0) + n)
            self.boucles[app] = (self.boucles.get(app, []) + [mono] * min(n, BOUCLE_N))[-BOUCLE_N:]
        rx = tx = None
        if self.mesurable(f) and self._groupe(c):
            nd = parse_netdev(self.sys.read("/proc/%d/net/dev" % f["pid"], "") or "")
            eth = [v for k, v in nd.items() if RE_ETH.fullmatch(k)]
            if eth and self._groupe(c):                   # relu après : le processus n'a pas changé de main entre-temps
                rx, tx = sum(v[0] for v in eth), sum(v[1] for v in eth)
        if rx is None:
            if d is not None:
                d["redem"] = f["redem"]
            else:
                self.der[c] = {"debut": 0, "rx": 0, "tx": 0, "redem": f["redem"]}
            return bool(n)
        drx = dtx = 0
        if d is not None and d["debut"] == f["debut"]:
            drx, dtx = (rx - d["rx"] if rx >= d["rx"] else rx), (tx - d["tx"] if tx >= d["tx"] else tx)
        elif nouveau or (d is not None and (d["debut"] or (self.t or now) - 5 <= f["debut"])):
            drx, dtx = rx, tx                              # conteneur redémarré ou neuf : ses compteurs partent de zéro
        ecart = max(RELEVE_S, min(JOURS_GARDES * 86400, now - (self.t or now)))
        if drx + dtx > DEBIT_MAX_OCTETS_S * ecart:
            drx = dtx = 0
        self.der[c] = {"debut": f["debut"], "rx": rx, "tx": tx, "redem": f["redem"]}
        if drx or dtx:
            j = self.jours.setdefault(jour_de(now), {})
            if app in j or len(j) < MAX_APPS:
                v = j.get(app, [0, 0])
                j[app] = [min(OCTETS_MAX, v[0] + drx), min(OCTETS_MAX, v[1] + dtx)]
        return bool(n)

    @staticmethod
    def mesurable(f):
        return f["reseau"] != "host" and not f["reseau"].startswith("container:")

    # --- processeur et mémoire -----------------------------------------------------------------------
    def _nombre(self, chemin, cle=None):
        t = self.sys.read(chemin, "") or ""
        if cle:
            m = re.search(r"^%s (\d{1,20})$" % cle, t, re.M)
            return int(m.group(1)) if m else None
        t = t.strip()
        return int(t) if t.isdigit() and len(t) <= 20 else None

    def _usage(self, c, mono):
        g = self._groupe(c)
        if not g:
            self.usage.pop(c, None)
            return
        base = "/sys/fs/cgroup" + g
        us = self._nombre(base + "/cpu.stat", "usage_usec")
        mem = self._nombre(base + "/memory.current")
        if mem is not None:                                # comme `docker stats` : sans le cache de fichiers inactif
            mem = max(0, mem - (self._nombre(base + "/memory.stat", "inactive_file") or 0))
        avant = [x for x in self.usage.get(c, {}).get("cpu", []) if us is not None and x[1] <= us]
        if us is not None and (not avant or mono - avant[-1][0] >= 1.5):
            avant = avant[-1:] + [(mono, us)]
        self.usage[c] = {"cpu": avant, "mem": mem}

    def perimee(self):
        """Page ouverte : un conteneur vient-il d'être remplacé (sa fiche ne correspond plus) ? 3 s au moins entre deux."""
        with self.lock:
            return (self._inspecte is None or self.sys.monotonic() - self._inspecte >= 3) and bool(self._neufs(self._suivis()))

    def echantillon(self):
        """Relit processeur et mémoire (page ouverte) : de simples lectures de fichiers, aucune commande."""
        with self.lock:
            mono = self.sys.monotonic()
            for c in self._suivis():
                if c in self.fiches:
                    self._usage(c, mono)

    # --- temps de réponse ----------------------------------------------------------------------------
    def web(self, app_id):
        w = (self.catalogue().get(app_id) or {}).get("web")
        if not isinstance(w, dict) or not entier(w.get("port"), 1, 65535) or w.get("schema", "http") not in ("http", "https"):
            return None
        ch = w.get("chemin", "/")
        return w["port"], w.get("schema") == "https", ch if isinstance(ch, str) and RE_CHEMIN_WEB.fullmatch(ch) else "/"

    def mesurer_reponses(self, actives):
        """Temps de réponse de la page web de chaque app active, sur 127.0.0.1 et le port du CATALOGUE seulement. A67-05 :
        uniquement quand la page « Santé des apps » est ouverte, jamais en fond."""
        mono = self.sys.monotonic()
        a_faire = [a for a in actives if self.web(a) and (a not in self.reponses or mono - self.reponses[a]["mono"] >= REPONSE_S)][:MAX_APPS]
        if not a_faire or (self._fil_reponses is not None and self._fil_reponses.is_alive()):
            return False

        def mesurer():
            for a in a_faire:
                port, https, chemin = self.web(a)
                try:
                    r = self.sys.chrono_http(port, https, chemin, REPONSE_DELAI)
                except Exception:
                    r = None
                self.reponses[a] = {"t": int(self.sys.now()), "mono": self.sys.monotonic(), "code": r[0] if r else None, "ms": r[1] if r else None}
        if type(self.sys).__name__ == "System":
            self._fil_reponses = threading.Thread(target=mesurer, name="ydz-apps-reponse", daemon=True)
            self._fil_reponses.start()
        else:
            mesurer()
        return True

    # --- lecture -------------------------------------------------------------------------------------
    def app(self, app_id, coeurs):
        """Ce que la page « Santé des apps » montre d'une app."""
        with self.lock:
            cs = [c for c, a in self._suivis().items() if a == app_id]
            fs = [self.fiches[c] for c in cs if c in self.fiches]
            us = [self.usage[c] for c in cs if c in self.usage]
            cpu = None
            for u in us:
                if len(u["cpu"]) == 2 and u["cpu"][1][0] > u["cpu"][0][0]:
                    cpu = (cpu or 0.0) + (u["cpu"][1][1] - u["cpu"][0][1]) / 1e6 / (u["cpu"][1][0] - u["cpu"][0][0])
            mems = [u["mem"] for u in us if u["mem"] is not None]
            marche = [f["debut"] for f in fs if f["etat"] in ("running", "paused") and f["debut"]]
            jour = self.jours.get(jour_de(self.sys.now()), {}).get(app_id)
            hote = bool(fs) and not any(self.mesurable(f) for f in fs)
            rep = self.reponses.get(app_id)
            limite = jour_de(self.sys.now() - (JOURS_REDEM - 1) * 86400)
            actifs = self._en_marche(cs)
            return {"depuis": max(marche) if marche else None, "conteneurs": len(cs),
                    "mesure": not actifs or any(c not in self.muets for c in actifs),
                    "redemarrages": sum(f["redem"] for f in fs) if fs else None,
                    "redemarrages_7j": sum(v.get(app_id, 0) for j, v in self.redem.items() if j >= limite),
                    "cpu": round(max(0.0, min(float(coeurs), cpu)), 2) if cpu is not None else None,
                    "memoire": sum(mems) if mems else None, "reseau_hote": hote,
                    "donnees": None if hote else {"rx": (jour or [0, 0])[0], "tx": (jour or [0, 0])[1]},
                    "web": self.web(app_id) is not None,
                    "reponse": {k: rep[k] for k in ("t", "ms", "code")} if rep else None}

    def limites_reelles(self, app_id):
        """[(nano, mémoire)] de chaque conteneur en marche dont la fiche est à jour : ce que Docker applique."""
        with self.lock:
            cs = [c for c, a in self._suivis().items() if a == app_id]
            return [(self.fiches[c]["nano"], self.fiches[c]["memoire"]) for c in self._en_marche(cs)
                    if c in self.fiches and (c in self.muets or self._groupe(c)) and self.fiches[c]["nano"] is not None]

    def en_boucle(self, app_id):
        mono = self.sys.monotonic()
        return len([x for x in self.boucles.get(app_id, []) if mono - x < BOUCLE_S]) >= BOUCLE_N

    def donnees(self):
        """« Quelles apps consomment » : aujourd'hui, 7 jours, mois en cours."""
        with self.lock:
            now = self.sys.now()
            auj, d7, mois = jour_de(now), jour_de(now - 6 * 86400), jour_de(now)[:7]
            out = {}
            for j, apps in self.jours.items():
                for a, (rx, tx) in apps.items():
                    e = out.setdefault(a, {"id": a, "aujourdhui": [0, 0], "j7": [0, 0], "mois": [0, 0]})
                    for k, ok in (("aujourdhui", j == auj), ("j7", d7 <= j <= auj), ("mois", j[:7] == mois)):
                        if ok:
                            e[k][0] += rx
                            e[k][1] += tx
            hote = sorted({a for c, a in self._suivis().items() if c in self.fiches and self.fiches[c]["reseau"] == "host"})
            l = [e for e in out.values() if e["mois"] != [0, 0] or e["j7"] != [0, 0]]
            return {"apps": sorted(l, key=lambda e: -sum(e["mois"]))[:MAX_APPS], "reseau_hote": hote,
                    "depuis": min(self.jours) if self.jours else None, "lu": self.t}

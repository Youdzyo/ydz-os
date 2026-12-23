"""Fiche matériel de chaque Pi, alimentation, cause du dernier démarrage, paquets du système en attente (1.0.66).

Alimentation : l'état de sous-tension et de bridage est lu par le relevé habituel (metrics.Collector), au plus une fois par
minute : `vcgencmd get_throttled` s'il est là, sinon les fichiers du noyau (attribut get_throttled du firmware, ou alarme
du capteur « rpi_volt », qui ne dit que la sous-tension). Un « épisode » = passage de « courant suffisant » à « manque de
courant » VU par ydzd ; un manque trop bref (entre deux lectures) est rattrapé par le bit « depuis le démarrage » quand ce
bit APPARAÎT pendant que ydzd tourne. Un bit déjà posé au premier relevé (creux au branchement des disques, avant ydzd) est
seulement montré : ni épisode, ni date, ni alerte (A66-01). Le compteur est donc un MINIMUM. Écrit dans l'état seulement quand il change, au plus toutes les 10 min.

Paquets en attente : `apt-get -s dist-upgrade` = SIMULATION d'après les listes déjà présentes sur le disque. Jamais
d'`apt update` ici (c'est de la 4G), jamais d'installation, aucun cache écrit. Le nombre vaut donc ce que valent les
listes : leur date est montrée à côté.
"""
import re
import threading

from .core import ApiError
from .masque import propre

BOOT_ID = "/proc/sys/kernel/random/boot_id"
DT = "/proc/device-tree"
FICHIERS_THROTTLED = ("/sys/devices/platform/soc/soc:firmware/get_throttled",
                      "/sys/devices/platform/soc*/soc*:firmware/get_throttled",
                      "/sys/devices/platform/axi/axi:firmware/get_throttled")
RE_THROTTLED = re.compile(r"^(?:throttled=)?(?:0x)?([0-9a-fA-F]{1,8})$")
BITS = ((0, "sous_tension"), (1, "limite_freq"), (2, "bride"), (3, "temp_limite"),
        (16, "deja_sous_tension"), (17, "deja_limite_freq"), (18, "deja_bride"), (19, "deja_temp_limite"))
DEMARRAGE_S = 600
ECRITURE_S = 600                  # compteur d'épisodes : au plus une écriture toutes les 10 min
CMD_TENSION = ["vcgencmd", "pmic_read_adc", "EXT5V_V"]
CMD_FIRMWARE = ["vcgencmd", "bootloader_version"]

CMD_PAQUETS = ["apt-get", "-s", "-q", "-o", "Debug::NoLocking=true", "-o", "Dir::Cache::pkgcache=",
               "-o", "Dir::Cache::srcpkgcache=", "dist-upgrade"]
LISTES_APT = "/var/lib/apt/lists"
CMD_A_TAPER = "sudo apt update && sudo apt full-upgrade"
PAQUETS_MAX_AFFICHES = 40
JOUR = 86400
PAQUETS_REESSAI_S = 3600          # à la demande : au plus une fois par heure, sinon le dernier compte (A66-07)
RE_INST = re.compile(r"^Inst ([a-z0-9][a-z0-9.+-]{0,80})(?::[a-z0-9]+)? (?:\[[^\]]*\] )?\(([^)]*)\)")


# =================================================================================================== alimentation
def lire_bits(texte):
    """« throttled=0x50005 » ou « 50005 » -> dict de booléens, ou None."""
    m = RE_THROTTLED.match((texte or "").strip())
    if not m:
        return None
    v = int(m.group(1), 16)
    return dict({n: bool(v >> b & 1) for b, n in BITS}, brut="0x%x" % v)


def lire_throttled(sys):
    """L'état d'alimentation (dict avec « source ») ou None si ce Pi ne le donne pas."""
    r = sys.run(["vcgencmd", "get_throttled"], timeout=5)
    d = lire_bits(r.out) if r.ok else None
    if d:
        return dict(d, source="vcgencmd")
    for motif in FICHIERS_THROTTLED:
        for f in sys.glob(motif):
            d = lire_bits(sys.read(f, ""))
            if d:
                return dict(d, source="noyau")
    for f in sys.glob("/sys/class/hwmon/hwmon*/name"):
        if (sys.read(f, "") or "").strip() == "rpi_volt":
            v = (sys.read(f[:-len("name")] + "in0_lcrit_alarm", "") or "").strip()
            if v in ("0", "1"):                      # ce capteur ne dit que la sous-tension du moment
                return dict({n: False for _, n in BITS}, sous_tension=v == "1", brut=None, source="capteur")
    return None


def tension_entree(sys):
    """Tension d'entrée en volts (Pi 5 seulement) ou None."""
    r = sys.run(CMD_TENSION, timeout=5)
    m = re.search(r"EXT5V_V\s+volt\(\d+\)=(\d{1,2}\.\d{1,8})V", r.out or "") if r.ok else None
    v = float(m.group(1)) if m else None
    return round(v, 2) if v is not None and 1.0 < v < 30.0 else None


class Alimentation:
    def __init__(self, sys, state):
        self.sys, self.state = sys, state
        self.boot = (sys.read(BOOT_ID, "") or "").strip()[:36]
        e = state.get("alimentation")
        e = e if isinstance(e, dict) else {}
        entier = lambda v: v if type(v) is int and 0 <= v < 2 ** 40 else None      # noqa: E731
        meme = bool(self.boot) and e.get("boot") == self.boot
        self.episodes = min(entier(e.get("episodes")) or 0, 10 ** 6) if meme else 0
        self.dernier = entier(e.get("dernier"))
        self._avant = False
        self._deja = None                            # bit « depuis le démarrage » au relevé d'avant (None : premier relevé)
        self._sale, self._ecrit = False, None
        self.courant = None                          # dernier état lu (dict de lire_throttled)

    def observer(self, th):
        """À chaque tour de boucle, avec le dernier état lu : ne fait quelque chose que s'il a changé."""
        self.courant = th
        if not th:
            return
        now, deja = bool(th.get("sous_tension")), bool(th.get("deja_sous_tension"))
        if now and not self._avant:
            self._episode()
        elif deja and self._deja is False and not now and not self._demarre_encore():
            self._episode()                          # trop bref pour être vu, mais le bit vient d'apparaître
        self._avant, self._deja = now, deja or now
        self.sauver()

    def _demarre_encore(self):
        """Les 10 premières minutes d'allumage : un creux bref quand disques et apps se lancent ensemble est montré, pas
        annoncé (sinon la même alerte reviendrait à chaque redémarrage)."""
        try:
            return float((self.sys.read("/proc/uptime", "") or "").split()[0]) < DEMARRAGE_S
        except (ValueError, IndexError):
            return False

    def _episode(self):
        self.episodes += 1
        self.dernier = int(self.sys.now())
        self._sale = True

    def sauver(self):
        mono = self.sys.monotonic()
        if not self._sale or (self._ecrit is not None and mono - self._ecrit < ECRITURE_S):
            return
        self._ecrit, self._sale = mono, False
        try:
            self.state.set("alimentation", {"boot": self.boot, "episodes": self.episodes, "dernier": self.dernier})
        except Exception:                            # carte en lecture seule : le compteur vit en mémoire
            self._sale = True

    def resume(self):
        """Ce qui part dans l'état du nœud (petit : lu toutes les 2 s)."""
        th = self.courant
        if not th:
            return {"connu": False}
        chaleur = bool(th.get("temp_limite") or (th.get("bride") and not th.get("sous_tension")))
        deja = bool(th.get("deja_temp_limite") or (th.get("deja_bride") and not th.get("deja_sous_tension")))
        return {"connu": True, "sous_tension": bool(th.get("sous_tension")),
                "deja_sous_tension": bool(th.get("deja_sous_tension") or self.episodes),
                "chaleur": chaleur, "deja_chaleur": deja or chaleur, "episodes": self.episodes,
                "dernier": self.dernier if self.episodes else None, "boot": self.boot[:8]}


# =================================================================================================== fiche matériel
def _entier_dt(octets):
    return int.from_bytes(octets[:4], "big") if octets and len(octets) >= 4 else None


def _texte_dt(octets, n=80):
    return propre((octets or b"").split(b"\0")[0].decode("utf-8", "replace"), n) or None


def lire_os(texte):
    m = re.search(r'^PRETTY_NAME="?([^"\n]{1,80})"?', texte or "", re.M)
    return propre(m.group(1), 80) if m else None


def masquer_serie(serie):
    s = re.sub(r"[^0-9a-zA-Z]", "", serie or "")
    return "••••" + s[-4:] if len(s) >= 8 else None


class Materiel:
    """La fiche : valeurs fixes lues une fois par démarrage du démon, à la première demande."""

    def __init__(self, sys, modele):
        self.sys, self.modele = sys, modele
        self._fixe = None
        self._tension = (None, None)

    def _firmware(self):
        """(version, date epoch) du micrologiciel de démarrage, d'après l'arbre du firmware puis vcgencmd."""
        s = self.sys
        date = _entier_dt(s.lire_octets(DT + "/chosen/bootloader/build-timestamp", 4))
        version = _texte_dt(s.lire_octets(DT + "/chosen/bootloader/version", 80))
        if not (version and date):
            r = s.run(CMD_FIRMWARE, timeout=5)
            if r.ok:
                m = re.search(r"^version ([0-9a-f]{7,64})", r.out, re.M)
                d = re.search(r"^timestamp (\d{9,11})", r.out, re.M)
                version = version or (m.group(1) if m else None)
                date = date or (int(d.group(1)) if d else None)
        if not re.fullmatch(r"[0-9a-f]{7,64}", version or ""):
            version = None
        return (version[:8] if version else None), (date if date and 10 ** 9 < date < 2 ** 33 else None)

    def _lire_fixe(self):
        s = self.sys
        cpu = s.read("/proc/cpuinfo", "") or ""
        rev = re.search(r"^Revision\s*:\s*([0-9a-fA-F]{4,10})", cpu, re.M)
        serie = _texte_dt(s.lire_octets(DT + "/serial-number", 64))
        if not serie:
            m = re.search(r"^Serial\s*:\s*([0-9a-fA-F]{8,32})", cpu, re.M)
            serie = m.group(1) if m else None
        mem = re.search(r"^MemTotal:\s+(\d+) kB", s.read("/proc/meminfo", "") or "", re.M)
        version, date = self._firmware()
        noyau = propre(s.read("/proc/sys/kernel/osrelease", "") or "", 60) or None
        image = re.search(r"(\d{4}-\d{2}-\d{2})", (s.read("/etc/rpi-issue", "") or "")[:200])
        debian = re.match(r"^\d{1,3}(?:\.\d{1,3})?", (s.read("/etc/debian_version", "") or "").strip())
        courant = _entier_dt(s.lire_octets(DT + "/chosen/power/max_current", 4))
        return {"modele": propre(self.modele, 80), "memoire": int(mem.group(1)) * 1024 if mem else None,
                "revision": rev.group(1).lower() if rev else None, "serie": masquer_serie(serie),
                "firmware_version": version, "firmware_date": date,
                "systeme": lire_os(s.read("/etc/os-release", "")), "debian": debian.group(0) if debian else None,
                "image": image.group(1) if image else None, "noyau": noyau,
                "alim_annoncee_ma": courant if courant and 500 <= courant <= 10000 else None}

    def fiche(self):
        if self._fixe is None:
            self._fixe = self._lire_fixe()
        try:
            depuis = int(float((self.sys.read("/proc/uptime", "0") or "0").split()[0]))
        except (ValueError, IndexError):
            depuis = 0
        return dict(self._fixe, allume_s=depuis, redemarrage_requis=bool(self.sys.exists("/run/reboot-required")))

    def tension(self):
        """Tension d'entrée, relue au plus une fois par minute."""
        t, v = self._tension
        mono = self.sys.monotonic()
        if t is None or mono - t >= 60:
            v = tension_entree(self.sys)
            self._tension = (mono, v)
        return v


# =================================================================================================== dernier démarrage
CAUSES = {
    "propre": "Arrêt normal avant ce démarrage.",
    "coupure": "Arrêt brutal avant ce démarrage : le Pi ne s'est pas éteint normalement.",
    "inconnue": "On ne sait pas encore comment le Pi s'était arrêté : YDZ le saura au prochain démarrage.",
}


class Demarrage:
    """Comment le Pi s'était arrêté, d'après la seule marque de ydzd (state « demarrage ») : posée quand le système s'arrête
    normalement, absente sinon. Au premier lancement : inconnue. Une écriture par démarrage du Pi et une par arrêt.
    A66-10 : ce que rapporte la puce d'alimentation du Pi 5 (power_reset) peut dater d'une vieille coupure et n'a pas été
    vérifié sur la tour : il va seulement dans le fichier de diagnostic, en nombre brut."""

    def __init__(self, sys, state):
        self.sys, self.state = sys, state
        self.boot = (sys.read(BOOT_ID, "") or "").strip()[:36]
        self.cause = None

    def puce(self):
        return _entier_dt(self.sys.lire_octets(DT + "/chosen/power/power_reset", 4))

    def noter(self):
        """Au démarrage du démon (fil de fond)."""
        e = self.state.get("demarrage")
        e = e if isinstance(e, dict) else {}
        if self.boot and e.get("boot") == self.boot and e.get("cause") in CAUSES:
            self.cause = e["cause"]
            if e.get("propre"):                       # le démon seul avait été arrêté pendant un arrêt annulé
                self.state.set("demarrage", {"boot": self.boot, "cause": self.cause, "propre": False})
            return self.cause
        self.cause = "propre" if e.get("propre") is True else "coupure" if e.get("boot") else "inconnue"
        if self.boot:
            self.state.set("demarrage", {"boot": self.boot, "cause": self.cause, "propre": False})
        return self.cause

    def arret(self):
        """ydzd s'arrête parce que tout le système s'arrête : le prochain démarrage saura que c'était normal."""
        if self.boot:
            self.state.set("demarrage", {"boot": self.boot, "cause": self.cause or "inconnue", "propre": True})

    def resume(self):
        c = self.cause or "inconnue"
        return {"cause": c, "texte": CAUSES[c]}


# =================================================================================================== paquets en attente
def lire_simulation(texte):
    """Sortie de `apt-get -s dist-upgrade` -> [{"nom", "securite"}]."""
    out = []
    for l in (texte or "").splitlines():
        m = RE_INST.match(l)
        if m:
            out.append({"nom": m.group(1), "securite": "security" in m.group(2).lower()})
    return out


class Paquets:
    def __init__(self, sys, state, tasks):
        self.sys, self.state, self.tasks = sys, state, tasks
        self._essai = None
        self._dernier = None          # dernier compte, en mémoire : l'état n'est réécrit que si le compte change (A66-07)
        self.verrou = threading.Lock()

    def _etat(self):
        if self._dernier:
            return self._dernier
        e = self.state.get("paquets_attente")
        return e if isinstance(e, dict) and type(e.get("t")) is int else {}

    def du(self):
        """Une fois par jour (et après un échec, pas avant une heure)."""
        t = self._etat().get("t")
        now = self.sys.now()
        if t is not None and 0 <= now - t < JOUR:
            return False
        return self._essai is None or self.sys.monotonic() - self._essai >= 3600

    def compter(self):
        """Simulation locale. Lève ApiError si apt n'est pas là ou échoue. Aucun réseau."""
        with self.verrou:
            self._essai = self.sys.monotonic()
            r = self.sys.run(CMD_PAQUETS, timeout=180)
            if not r.ok:
                raise ApiError(500, "Le système n'a pas pu compter ses mises à jour (une installation est peut-être en cours).",
                               "apt")
            l = lire_simulation(r.out)
            dates = [d for d in (self.sys.date_fichier("/var/lib/apt/periodic/update-success-stamp"),
                                 self.sys.date_fichier(LISTES_APT)) if d]
            e = {"t": int(self.sys.now()), "nb": len(l), "securite": sum(1 for p in l if p["securite"]),
                 "noms": [p["nom"] for p in l][:PAQUETS_MAX_AFFICHES], "listes": max(dates) if dates else None}
            avant = self.state.get("paquets_attente")
            avant = avant if isinstance(avant, dict) else {}
            if any(avant.get(k) != e[k] for k in ("nb", "securite", "noms")):
                self.state.set("paquets_attente", e)
            self._dernier = e
            return e

    def lancer(self):
        """À la demande, en tâche de fond ; None si le dernier compte a moins d'une heure (il est alors resservi)."""
        if self._essai is not None and self.sys.monotonic() - self._essai < PAQUETS_REESSAI_S:
            return None

        def job(task):
            e = self.compter()
            return "%d mise%s à jour du système en attente." % (e["nb"], "s" if e["nb"] > 1 else "") if e["nb"] \
                else "Le système est à jour, d'après les listes présentes sur la tour."
        return self.tasks.start("paquets", "Compte des mises à jour du système", job, None, "paquets")

    def status(self):
        e = self._etat()
        nombre = lambda v: v if type(v) is int and v >= 0 else None      # noqa: E731
        return {"t": nombre(e.get("t")), "nb": nombre(e.get("nb")), "securite": nombre(e.get("securite")),
                "noms": [propre(x, 80) for x in e.get("noms") or [] if isinstance(x, str)][:PAQUETS_MAX_AFFICHES],
                "listes": nombre(e.get("listes")), "commande": CMD_A_TAPER,
                "prochain": nombre(e.get("t")) + JOUR if nombre(e.get("t")) else None}

"""Terminal web de la tour (1.0.53) : le service « ydz-terminal » (ttyd, port 7681) que montre la page Terminal.

Jusqu'ici ce service était installé à la main : quand il tombait, la page restait blanche et il fallait un PC pour
le relancer. ydzd sait maintenant :
  - dire ce qui ne va pas (unité présente ? ttyd présent ? service actif ? port 7681 qui répond ?) ;
  - relancer le service (systemctl reset-failed puis restart) ;
  - l'installer s'il manque : ttyd par apt si besoin, puis l'unité livrée avec YDZ OS (systemd/ydz-terminal.service),
    activée au démarrage. Une unité déjà présente n'est JAMAIS remplacée ;
  - montrer les dernières lignes de son journal.

Toutes les commandes sont fixes : aucune valeur venue du client n'y entre. L'unité n'est pas installée par les mises
à jour de YDZ OS (apres.sh) : seulement à la demande, par installer(). Le port 7681 reste réservé au réseau local
(acces.py refuse de le publier).
"""
import re
import threading

from .core import ApiError

UNITE = "ydz-terminal"
SERVICE = UNITE + ".service"
FICHIER_UNITE = "/etc/systemd/system/" + SERVICE
# Une unité du même nom peut vivre ailleurs (paquet, administrateur) : on la respecte aussi, jamais de doublon dans /etc.
AUTRES_UNITES = tuple(d + SERVICE for d in ("/run/systemd/system/", "/usr/local/lib/systemd/system/",
                                            "/usr/lib/systemd/system/", "/lib/systemd/system/"))
PORT = 7681
HOTE = "127.0.0.1"
DELAI_TCP = 0.5
CACHE_S = 4                      # l'état est gardé quelques secondes : la page le relit toutes les 5 s
MAX_JOURNAL = 2000               # caractères du journal rendus, au plus
LIGNES_JOURNAL = 20

TTYD = "/usr/bin/ttyd"           # celui que l'unité lance (A53-04) : un ttyd ailleurs dans le PATH ne compte pas
ENTRE_RELANCES = 10              # secondes au moins entre deux relances (A53-03)
# A53-05 : on attend le verrou de dpkg deux minutes plutôt que d'échouer si une mise à jour tourne
CMD_APT = ["apt-get", "-o", "DPkg::Lock::Timeout=120", "install", "-y", "--no-install-recommends", "ttyd"]
# A53-01 : le paquet Debian lance son propre service ttyd sur le même port (en local seulement) : on le coupe,
# sinon ydz-terminal ne peut pas ouvrir le port.
CMD_COUPER_PAQUET = ["systemctl", "disable", "--now", "ttyd.service"]
CMD_APT_LISTES = ["apt-get", "update", "-q"]
ENV_APT = {"DEBIAN_FRONTEND": "noninteractive"}
CMD_JOURNAL = ["journalctl", "-u", UNITE, "-n", str(LIGNES_JOURNAL), "--no-pager", "-o", "cat"]

RE_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[@-_]")
RE_CONTROLE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")


def nettoyer_journal(texte, max_car=MAX_JOURNAL, max_lignes=LIGNES_JOURNAL):
    """Sortie de journalctl -> lignes lisibles : sans séquence d'échappement ni caractère de contrôle, 200 caractères
    par ligne au plus, les dernières lignes gardées tant que le total tient dans `max_car`."""
    lignes = []
    for l in (texte or "").splitlines():
        l = RE_CONTROLE.sub("", RE_ANSI.sub("", l)).rstrip()
        if l.strip():
            lignes.append(l[:200])
    lignes = lignes[-max_lignes:]
    out, total = [], 0
    for l in reversed(lignes):
        if total + len(l) + 1 > max_car:
            break
        out.append(l)
        total += len(l) + 1
    return list(reversed(out))


def decrire(unite, ttyd, actif, au_demarrage, ecoute):
    """(etat, message) : l'état en un mot, et une phrase claire pour Justin."""
    if ecoute and unite and actif == "active":
        return "ok", "Le terminal répond."
    if not unite:
        if ecoute:
            return "absent", ("Un autre programme répond sur le port %d (sans doute le service ttyd du paquet, joignable "
                              "seulement depuis la tour), mais le service ydz-terminal n'existe pas. Installe-le : "
                              "YDZ OS le crée et prend le relais." % PORT)
        if ttyd:
            return "absent", ("Le service ydz-terminal n'existe pas sur cette tour (le programme ttyd, lui, est là). "
                              "Installe-le : YDZ OS le crée et le lance au démarrage.")
        return "absent", ("Le terminal n'est pas installé sur cette tour : ni le service ydz-terminal, ni le programme "
                          "ttyd. Installe-le : YDZ OS télécharge ttyd (Internet nécessaire), puis le lance au démarrage.")
    if not ttyd:
        return "en_panne", ("Le service ydz-terminal existe mais le programme ttyd est introuvable : le relancer ne "
                            "suffira pas. Réinstalle ttyd sur la tour (sudo apt install ttyd), puis relance.")
    if actif == "failed":
        return "en_panne", ("Le service ydz-terminal s'est arrêté sur une erreur. Relance-le ; s'il retombe, "
                            "regarde son journal.")
    if actif in ("inactive", "deactivating", "unknown", ""):
        return "arrete", "Le service ydz-terminal est arrêté%s. Relance-le." % (
            "" if au_demarrage else " et ne démarre pas avec la tour")
    if actif in ("activating", "reloading"):
        return "en_panne", "Le service ydz-terminal démarre encore. Patiente quelques secondes, ou relance-le."
    if ecoute:
        return "en_panne", ("Un autre programme occupe le port %d : le service ydz-terminal ne peut pas l'ouvrir. "
                            "Regarde son journal." % PORT)
    return "en_panne", ("Le service ydz-terminal tourne mais ne répond pas sur le port %d. Relance-le ; s'il ne "
                        "répond toujours pas, regarde son journal." % PORT)


class Terminal:
    def __init__(self, sys, tasks, base):
        self.sys, self.tasks, self.base = sys, tasks, base
        self.lock = threading.Lock()
        self._cache = (None, None)       # (monotonic, état)
        self._relance = threading.Lock() # une relance à la fois (A53-03)
        self._relance_t = None

    # --- lecture ----------------------------------------------------------------------------------
    def _mesurer(self):
        unite = bool(self._unite_presente())
        ttyd = bool(self.sys.exists(TTYD))
        actif, au_demarrage = "inactive", False
        if unite:
            r = self.sys.run(["systemctl", "is-active", SERVICE], timeout=5)
            actif = (r.out or "").strip().splitlines()[0][:20] if (r.out or "").strip() else "unknown"
            r = self.sys.run(["systemctl", "is-enabled", SERVICE], timeout=5)
            au_demarrage = (r.out or "").strip() in ("enabled", "enabled-runtime", "alias")
        ecoute = bool(self.sys.tcp_ouvert(HOTE, PORT, DELAI_TCP))
        etat, message = decrire(unite, ttyd, actif, au_demarrage, ecoute)
        return {"unite": unite, "ttyd": ttyd, "actif": actif, "active_au_demarrage": au_demarrage,
                "ecoute": ecoute, "etat": etat, "message": message, "port": PORT,
                "installation": self.installation_en_cours()}

    def _unite_presente(self):
        return any(self.sys.exists(f) for f in (FICHIER_UNITE,) + AUTRES_UNITES)

    def status(self, forcer=False):
        with self.lock:
            t, e = self._cache
            now = self.sys.monotonic()
            if forcer or e is None or now - t >= CACHE_S:
                e = self._mesurer()
                self._cache = (now, e)
            return dict(e)

    def snapshot(self):
        """Pour /api/etat : le dernier état connu, sans jamais lancer de commande (None si jamais mesuré)."""
        e = self._cache[1]
        return {"etat": e["etat"], "ecoute": e["ecoute"]} if e else None

    def oublier(self):
        with self.lock:
            self._cache = (None, None)

    def installation_en_cours(self):
        return any(t.get("cible") == "terminal" and t.get("etat") == "en_cours" for t in self.tasks.list())

    def _attendre_ecoute(self, secondes):
        """Après un (re)démarrage, ttyd met un instant à ouvrir son port."""
        for _ in range(int(secondes / 0.5)):
            if self.sys.tcp_ouvert(HOTE, PORT, DELAI_TCP):
                return True
            self.sys.sleep(0.5)
        return bool(self.sys.tcp_ouvert(HOTE, PORT, DELAI_TCP))

    # --- actions ----------------------------------------------------------------------------------
    def relancer(self):
        if not self._unite_presente():
            raise ApiError(409, "Le service ydz-terminal n'est pas installé : installe-le d'abord.", "absent")
        if self.installation_en_cours():
            raise ApiError(409, "L'installation du terminal est en cours. Attends qu'elle se termine.", "occupe")
        if not self._relance.acquire(blocking=False):
            raise ApiError(409, "Une relance du terminal est déjà en cours.", "occupe")
        try:
            now = self.sys.monotonic()
            if self._relance_t is not None and now - self._relance_t < ENTRE_RELANCES:
                raise ApiError(409, "Le terminal vient d'être relancé : attends quelques secondes.", "occupe")
            self._relance_t = now
            # reset-failed : après trop de redémarrages ratés, systemd refuse un simple restart
            self.sys.run(["systemctl", "reset-failed", SERVICE], timeout=10)
            self.sys.run(["systemctl", "enable", SERVICE], timeout=20)      # A53-08 : il repartira avec la tour
            r = self.sys.run(["systemctl", "restart", SERVICE], timeout=30)
            self._attendre_ecoute(3 if r.ok else 0)
        finally:
            self._relance.release()
        self.oublier()
        e = self.status(forcer=True)
        e["relance_ok"] = bool(r.ok and e["etat"] == "ok")
        if not r.ok:
            e["message"] = "systemd n'a pas pu relancer le service. %s" % e["message"]
        return e

    def installer(self):
        if self._unite_presente():
            raise ApiError(409, "Le service ydz-terminal existe déjà sur cette tour : il n'est pas remplacé. "
                                "Relance-le plutôt.", "deja")
        modele = self.sys.read(self.base + "/systemd/" + SERVICE, None)
        if not modele:
            raise ApiError(500, "L'unité du terminal manque dans YDZ OS (systemd/%s)." % SERVICE, "modele")

        def job(task):
            try:
                return etapes(task)
            finally:
                self.oublier()

        def etapes(task):
            if not self.sys.exists(TTYD):
                task.log("Installation de ttyd (apt)…")
                r = self.sys.run(CMD_APT, timeout=900, env=ENV_APT)
                if not r.ok:
                    # listes de paquets trop vieilles : on les relit une fois, puis on réessaie
                    task.log("Échec, relecture des listes de paquets…")
                    self.sys.run(CMD_APT_LISTES, timeout=600, env=ENV_APT)
                    r = self.sys.run(CMD_APT, timeout=900, env=ENV_APT)
                # A53-06 : la sortie d'apt ne va pas dans le journal de la tâche (lisible sans code)
                task.log("ttyd installé." if r.ok else "apt a échoué.")
                if not r.ok or not self.sys.exists(TTYD):
                    raise ApiError(500, "ttyd n'a pas pu être installé (Internet coupé, ou une mise à jour en cours ?).",
                                   "apt")
            if self._unite_presente():           # créée entre-temps : on n'y touche pas
                raise ApiError(409, "Le service ydz-terminal est apparu pendant l'installation : il n'est pas "
                                    "remplacé.", "deja")
            task.log("Création du service ydz-terminal…")
            self.sys.run(CMD_COUPER_PAQUET, timeout=30)      # sans effet s'il n'existe pas
            self.sys.write(FICHIER_UNITE, modele, mode=0o644)
            r = self.sys.run(["systemctl", "daemon-reload"], timeout=60)
            if not r.ok:
                raise ApiError(500, "systemd n'a pas relu ses services (%s)." % (r.err or "").strip()[:120], "systemd")
            r = self.sys.run(["systemctl", "enable", "--now", SERVICE], timeout=60)
            if not r.ok:
                raise ApiError(500, "Le service ydz-terminal n'a pas démarré (%s)." % (r.err or "").strip()[:120],
                               "systemd")
            self._attendre_ecoute(5)
            self.oublier()
            ok = self.status(forcer=True)["etat"] == "ok"
            return "Terminal installé : il répond." if ok else \
                "Terminal installé, mais il ne répond pas encore : relance-le depuis la page Terminal."

        try:
            return self.tasks.start("terminal", "Installation du terminal", job, "terminal", "terminal")
        finally:
            self.oublier()

    def journal(self):
        r = self.sys.run(CMD_JOURNAL, timeout=10)
        lignes = nettoyer_journal(r.out if r.ok else "")
        return {"lignes": lignes, "vide": not lignes}

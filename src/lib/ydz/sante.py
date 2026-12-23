"""Santé du Pi (1.0.66) : « Tout vérifier », fichier de diagnostic, relevés de fond, alertes.

DIAGNOSTIC EN UN CLIC. Une série de contrôles, chacun « ok », « surveiller », « probleme », « non_verifie » (délai dépassé,
panne du contrôle) ou « info » (rien à juger), avec une phrase et un conseil. Un seul à la fois, au plus un par minute,
90 s en tout ; chaque contrôle tourne dans son propre fil avec son délai : un contrôle bloqué est laissé derrière, les
autres continuent. Internet : une résolution de nom et une ouverture de connexion TCP (quelques centaines d'octets).

FICHIER DE DIAGNOSTIC. Il est construit à partir d'une LISTE BLANCHE (BLANCHE, plus bas) : pour chaque contrôle, les seuls
« faits » qui peuvent y entrer, chacun avec son type (oui/non, nombre borné, mot d'une liste, version, nom court de
programme, nom d'app DU CATALOGUE). Un fait absent de cette table n'est jamais écrit, même si le contrôle l'a produit ;
les phrases, les messages d'erreur, les journaux, les noms d'hôte, d'appareil et de disque, les adresses, les réglages et
les lignes de commande n'ont aucune place où aller. En dernier filet, masque.masquer repasse sur le tout.

Relevés de fond (un seul fil, basse cadence) : stockage chaque heure, intégrité et paquets en attente une fois par jour.
Alertes : AlertesSante, sur le hub, d'après l'état publié par chaque Pi (le sien compris).
"""
import json
import re
import threading
import time

from . import config, diag
from .core import ApiError
from .integrite import Abandon, Integrite
from .masque import masquer, propre
from .materiel import Alimentation, CAUSES, Demarrage, Materiel, Paquets
from .sante_stockage import USURE_ALERTE, SanteStockage

ETATS = ("ok", "surveiller", "probleme", "non_verifie", "info")
PAUSE_S = 60.0                     # entre deux diagnostics
DUREE_MAX = 90.0
JOUR = 86400
IP_INTERNET = ("1.1.1.1", "9.9.9.9")
NOM_INTERNET = "github.com"


# ======================================================================================== liste blanche du fichier
def oui_non(v):
    return ("oui" if v else "non") if isinstance(v, bool) else None


def entier(lo, hi, unite=""):
    return lambda v: "%d%s" % (v, unite) if type(v) is int and lo <= v <= hi else None


def nombre(lo, hi, unite="", d=1):
    def f(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            return None
        return ("%.*f%s" % (d, v, unite)).replace(".", ",")
    return f


def mot(*permis):
    return lambda v: v if isinstance(v, str) and v in permis else None


def forme(motif, n=60):
    rx = re.compile(motif)
    return lambda v: v if isinstance(v, str) and len(v) <= n and rx.match(v) else None


def date(v):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(v)) if type(v) is int and 0 < v < 2 ** 33 else None


def duree(v):
    if type(v) is not int or not 0 <= v < 2 ** 33:
        return None
    return "%d j %d h" % (v // 86400, v % 86400 // 3600) if v >= 86400 else "%d h %02d min" % (v // 3600, v % 3600 // 60)


def liste(f, maxi=20):
    def g(v):
        l = [f(x) for x in v[:maxi]] if isinstance(v, list) else []
        l = [x for x in l if x]
        return ", ".join(l) if l else None
    return g


def programme(v):
    """{"nom": nom court, "pct": part, "genre": mot} -> « java 41,0 % (app) »."""
    from .processus import GENRES, nom_propre
    if not isinstance(v, dict) or v.get("genre") not in GENRES:
        return None
    p = nombre(0, 100, " %")(v.get("pct"))
    return "%s %s (%s)" % (nom_propre(v.get("nom"))[:16], p, v["genre"]) if p else None


SERVICES = {"ydzd": ("Service principal", "ydzd.service"), "ecran": ("Écran", "ydz-kiosk.service"),
            "terminal": ("Terminal", "ydz-terminal.service"), "docker": ("Docker", "docker.service")}
ETATS_UNITE = ("active", "inactive", "failed", "activating", "deactivating", "reloading", "unknown")
VERSION = forme(r"^\d{1,4}(\.\d{1,5}){1,3}([-+~][0-9A-Za-z.+~-]{1,20})?$")
PCT = nombre(0, 100, " %")
CONTROLES_MATERIEL = {"config": "Fichier ydz.conf", "nom": "Nom d'hôte", "usb": "Courant USB", "eeprom": "EEPROM", "ventilo": "Ventilateur",
                      "ecran": "Écran", "badge": "Badge", "sata": "Contrôleur SATA", "samba": "Partages Samba", "nvme": "SSD NVMe",
                      "zram": "Mémoire compressée (zram)", "avahi-daemon": "Découverte réseau (avahi)",
                      "unattended-upgrades": "Mises à jour de sécurité automatiques", "install": "Installation",
                      "catalogue": "Catalogue d'apps", "appairage": "Appairage avec le hub"}
APPS = lambda v: None                # listes d'apps : validées à part, avec le catalogue (composer)      # noqa: E731

BLANCHE = {   # contrôle -> [(clé du fait, libellé, validateur)] : RIEN d'autre n'entre dans le fichier
    "processeur": [("total", "Processeur occupé", PCT), ("coeurs", "Cœurs", entier(1, 256)),
                   ("programmes", "Les plus gourmands", liste(programme, 8))],
    "heure": [("synchronisee", "Heure synchronisée", oui_non)],
    "passerelle": [("route", "Route vers Internet", oui_non), ("repond", "Le routeur répond", oui_non)],
    "dns": [("ok", "Noms de sites résolus", oui_non)],
    "internet": [("ok", "Internet joignable", oui_non), ("economie", "Économie de données allumée", oui_non)],
    "disque": [("pct", "Disque du système rempli", entier(0, 100, " %")), ("libre_mo", "Place libre", entier(0, 10 ** 9, " Mo")),
               ("lecture_seule", "En lecture seule", oui_non), ("autres_pct", "Autres disques remplis", liste(entier(0, 100, " %"), 16))],
    "memoire": [("pct", "Mémoire utilisée", PCT), ("total_mo", "Mémoire", entier(1, 10 ** 7, " Mo")),
                ("echange_pct", "Échange (swap) utilisé", PCT)],
    "temperature": [("degres", "Température", nombre(-40, 130, " °C"))],
    "alimentation": [("sous_tension", "Manque de courant en ce moment", oui_non),
                     ("deja", "A manqué de courant depuis le démarrage", oui_non), ("episodes", "Épisodes vus", entier(0, 10 ** 6)),
                     ("chaleur", "Bridé par la chaleur", oui_non), ("tension", "Tension d'entrée", nombre(1, 30, " V", 2))],
    "stockage": [("disques", "Disques contrôlés", entier(0, 64)), ("usure", "Usure la plus forte", entier(0, 100, " %")),
                 ("erreurs", "Erreurs de lecture ou d'écriture (24 h)", entier(0, 10 ** 5)),
                 ("lecture_seule", "Un disque en lecture seule", oui_non), ("panne", "Un disque annonce une panne", oui_non)],
    "docker": [("installe", "Docker installé", oui_non), ("repond", "Docker répond", oui_non), ("version", "Version", VERSION),
               ("tourne", "Conteneurs en marche", entier(0, 10 ** 4)), ("total", "Conteneurs", entier(0, 10 ** 4))],
    "services": [(k, "Service « %s »" % v[0], mot(*ETATS_UNITE, "absent")) for k, v in SERVICES.items()],
    "apps": [("installees", "Apps installées", entier(0, 500)), ("en_panne", "En panne", APPS),
             ("boucle", "Redémarrent en boucle", APPS), ("arretees", "Arrêtées", APPS),
             ("hors_catalogue", "Conteneurs en boucle hors catalogue", entier(0, 10 ** 4))],
    "acces": [("connecte", "Accès à distance connecté", oui_non), ("https", "Adresses HTTPS actives", oui_non),
              ("cle_jours", "Accès valable encore", entier(0, 10 ** 5, " jours"))],
    "sauvegarde": [("active", "Sauvegarde activée", oui_non), ("dernier_succes", "Dernière réussie", date),
                   ("derniere_ok", "La dernière a réussi", oui_non), ("verifiee", "Dernière vérifiée", mot("oui", "non", "impossible", "annulee")),
                   ("retard_jours", "Retard", entier(0, 10 ** 5, " jours")), ("pc_plein", "Disque du PC plein", oui_non)],
    "maj_ydz": [("installee", "Version installée", VERSION), ("attente", "Versions en attente", liste(VERSION)),
                ("nuit", "Installation de nuit", oui_non), ("erreur", "Dernière recherche en erreur", oui_non)],
    "paquets": [("nb", "Mises à jour du système en attente", entier(0, 10 ** 5)), ("securite", "Dont sécurité", entier(0, 10 ** 5)),
                ("compte_le", "Compté le", date), ("redemarrage", "Redémarrage nécessaire", oui_non)],
    "demarrage": [("depuis_s", "Allumé depuis", duree), ("cause", "Cause du dernier démarrage", mot(*CAUSES))],
    "integrite": [("etat", "Fichiers de YDZ OS", mot("ok", "modifie", "reference", "refaite")), ("fichiers", "Fichiers contrôlés", entier(0, 10 ** 5)),
                  ("modifies", "Modifiés", entier(0, 10 ** 5)), ("ajoutes", "Ajoutés", entier(0, 10 ** 5)), ("disparus", "Disparus", entier(0, 10 ** 5))],
    "materiel": [(k, v, mot("ok", "warn", "err", "info")) for k, v in CONTROLES_MATERIEL.items()]
                + [("autres_pi", "Autres Pi en ligne", entier(0, 64)), ("autres_pi_absents", "Autres Pi hors ligne", entier(0, 64))],
}
FICHE = [("role", "Rôle", mot(*config.ROLES)), ("version", "YDZ OS", VERSION),
         ("modele", "Modèle", forme(r"^Raspberry Pi [A-Za-z0-9 .+-]{1,60}$", 80)),
         ("memoire_mo", "Mémoire", entier(1, 10 ** 7, " Mo")), ("revision", "Révision", forme(r"^[0-9a-f]{4,10}$")),
         ("firmware_version", "Micrologiciel", forme(r"^[0-9a-f]{7,8}$")), ("firmware_date", "Date du micrologiciel", date),
         ("systeme", "Système", forme(r"^(Debian|Raspbian|Raspberry Pi OS)[A-Za-z0-9 ./()-]{0,60}$", 80)), ("debian", "Debian", VERSION),
         ("image", "Image d'origine", forme(r"^\d{4}-\d{2}-\d{2}$")), ("noyau", "Noyau", forme(r"^\d+\.\d+[A-Za-z0-9.+_-]{0,50}$")),
         ("alim_annoncee_ma", "Courant annoncé par le bloc", entier(500, 10000, " mA")), ("allume_s", "Allumé depuis", duree)]


# ======================================================================================== les contrôles
def C(etat, phrase, conseil=None, /, **faits):
    return {"etat": etat, "phrase": phrase, "conseil": conseil, "faits": faits}


def _pl(n, un, plusieurs=None):
    return "%d %s" % (n, un if n < 2 else plusieurs or un + "s")


def c_processeur(n):
    m = n.processeur.mesurer()
    total = m["total_pct"]
    faits = {"total": total, "coeurs": m["coeurs"], "programmes": [{k: p[k] for k in ("nom", "pct", "genre")} for p in m["processus"]]}
    if total < 85:
        return C("ok", "Le processeur est occupé à %d %%." % round(total), **faits)
    charge = (n._raw.get("charge") or [0, 0, 0])[2]
    longtemps = charge >= 0.85 * m["coeurs"]
    return C("probleme" if longtemps else "surveiller",
             "Le processeur est à %d %%%s. %s" % (round(total), " depuis au moins un quart d'heure" if longtemps else "", m["phrase"]),
             "Touche « Processeur » sur la carte du Pi pour voir qui l'occupe. Si c'est une app : redémarre-la ou arrête-la. Si "
             "c'est l'écran de la tour : relance-le.", **faits)


def c_heure(n):
    r = n.sys.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], timeout=5)
    if not r.ok or r.out.strip() not in ("yes", "no"):
        return C("non_verifie", "Le système n'a pas dit si l'heure est synchronisée.")
    ok = r.out.strip() == "yes"
    return C("ok", "L'heure est synchronisée avec Internet.", synchronisee=True) if ok else \
        C("surveiller", "L'heure n'est pas synchronisée : réveils, rappels et sauvegardes peuvent se décaler.",
          "Vérifie qu'Internet marche ; l'heure se remet seule en quelques minutes.", synchronisee=False)


def c_passerelle(n):
    gw = n.sys.passerelle()
    if not gw:
        r = n.sys.run(["ip", "route"], timeout=4)
        if r.ok and re.search(r"^default\b", r.out, re.M):          # modem 4G branché en direct : route sans adresse
            return C("ok", "La tour est reliée directement à Internet (pas de routeur entre les deux).", route=True)
        return C("probleme", "La tour n'a pas de chemin vers Internet : aucun routeur trouvé.",
                 "Vérifie le Wi-Fi ou le câble réseau (Réglages > Général), et que la box ou le modem 4G est allumé.", route=False)
    if not re.match(r"^[0-9a-fA-F.:]{2,45}$", gw):
        return C("non_verifie", "L'adresse du routeur est illisible.", route=True)
    ok = n.sys.run(["ping", "-c", "1", "-W", "2", gw], timeout=5).ok
    if ok:
        return C("ok", "Le routeur répond.", route=True, repond=True)
    return C("info", "Le routeur ne répond pas au test, ce que certaines box font exprès. Regarde les deux lignes suivantes.",
             route=True, repond=False)


def c_dns(n):
    ok = bool(n.sys.resolve(NOM_INTERNET))
    return C("ok", "Les noms de sites sont bien trouvés.", ok=True) if ok else \
        C("probleme", "La tour n'arrive pas à trouver l'adresse des sites (DNS).",
          "Si Pi-hole tourne sur la tour, vérifie qu'il est en marche. Sinon, redémarre la box ou le modem 4G.", ok=False)


def c_internet(n):
    eco = n.hub.economie() if n.hub else None
    for ip in IP_INTERNET:
        if n.sys.tcp_ouvert(ip, 443, 3):
            return C("ok", "Internet répond.", ok=True, economie=eco)
    return C("probleme", "Internet ne répond pas.", "Regarde si le modem 4G a du réseau et si le forfait n'est pas épuisé.",
             ok=False, economie=eco)


def c_disque(n):
    ds = n.collector._disks()
    racine = next((d for d in ds if d["point"] == "/"), None)
    if not racine:
        return C("non_verifie", "La place du disque du système n'a pas pu être lue.")
    seule = bool(n.sante.stockage.seule_maintenant())
    autres = [d["pct"] for d in ds if d["point"] != "/"]
    pire = max([racine["pct"]] + autres)
    faits = {"pct": racine["pct"], "libre_mo": int((racine["total"] - racine["utilise"]) // 10 ** 6), "lecture_seule": seule,
             "autres_pct": autres}
    if seule:
        return C("probleme", "Un disque est passé en lecture seule : la tour ne peut plus rien y enregistrer.",
                 "C'est souvent un disque ou une carte SD qui fatigue. Sauvegarde ce qui compte, puis redémarre la tour ; si cela "
                 "revient, remplace le disque.", **faits)
    from .disque import SEUIL_CRIT, SEUIL_WARN, octets_fr
    libre = octets_fr(racine["total"] - racine["utilise"])
    if pire >= SEUIL_WARN:
        return C("probleme" if pire >= SEUIL_CRIT else "surveiller", "Un disque est rempli à %d %% (disque du système : %s libres)."
                 % (pire, libre), "Page Stockage > « Libérer de l'espace ».", **faits)
    return C("ok", "Il reste %s sur le disque du système (rempli à %d %%)." % (libre, racine["pct"]), **faits)


def c_memoire(n):
    from .metrics import parse_meminfo
    t = n.sys.read("/proc/meminfo", "") or ""
    ram = parse_meminfo(t)
    if not ram["total"]:
        return C("non_verifie", "La mémoire n'a pas pu être lue.")
    v = {m.group(1): int(m.group(2)) for m in re.finditer(r"^(SwapTotal|SwapFree):\s+(\d+)", t, re.M)}
    ech = round(100.0 * (v["SwapTotal"] - v["SwapFree"]) / v["SwapTotal"], 1) if v.get("SwapTotal") and "SwapFree" in v else None
    faits = {"pct": ram["pct"], "total_mo": ram["total"] // 10 ** 6, "echange_pct": ech}
    conseil = "Arrête une app gourmande dont tu ne te sers pas (page Apps)."
    if ram["pct"] >= 92:
        return C("probleme", "La mémoire est presque pleine (%d %%)." % round(ram["pct"]), conseil, **faits)
    if ech is not None and ech >= 80 and ram["pct"] >= 75:
        return C("surveiller", "La mémoire est juste : %d %% utilisés, et la mémoire de secours est remplie à %d %%."
                 % (round(ram["pct"]), round(ech)), conseil, **faits)
    return C("ok", "La mémoire est utilisée à %d %%." % round(ram["pct"]), **faits)


def c_temperature(n):
    t = n.collector._temp()
    if t is None:
        return C("non_verifie", "La température n'a pas pu être lue.")
    if t >= 70:
        return C("probleme" if t >= 80 else "surveiller", "Le Pi est à %d °C : %s." % (round(t), "trop chaud, il ralentit" if t >= 80
                 else "c'est chaud"), "Vérifie que le ventilateur tourne et que l'air circule autour de la tour.", degres=t)
    return C("ok", "Le Pi est à %d °C." % round(t), degres=t)


CONSEIL_ALIM = ("Utilise le bloc d'alimentation officiel Raspberry Pi 27 W (5 V, 5 A) et un câble USB-C court. Débranche les disques "
                "USB gourmands pour essayer.")


def c_alimentation(n):
    a = n.sante.alimentation.resume()
    if not a["connu"]:
        return C("non_verifie", "Ce Pi ne donne pas l'état de son alimentation (outil vcgencmd absent).")
    v = n.sante.materiel.tension()
    faits = {"sous_tension": a["sous_tension"], "deja": a["deja_sous_tension"], "episodes": a["episodes"], "chaleur": a["chaleur"],
             "tension": v}
    volts = " (%s V à l'entrée)" % ("%.2f" % v).replace(".", ",") if v else ""
    if a["sous_tension"]:
        return C("probleme", "Le Pi manque de courant en ce moment%s." % volts, CONSEIL_ALIM, **faits)
    if a["deja_sous_tension"]:
        return C("surveiller", "Le Pi a manqué de courant depuis son démarrage (%s vu%s)."
                 % (_pl(max(1, a["episodes"]), "épisode"), "s" if a["episodes"] > 1 else ""), CONSEIL_ALIM, **faits)
    if a["chaleur"]:
        return C("surveiller", "Le Pi ralentit à cause de la chaleur.", "Vérifie le ventilateur et l'air autour de la tour.", **faits)
    return C("ok", "Le courant est suffisant%s." % volts, **faits)


def c_stockage(n):
    s = n.sante.stockage
    ds = s.relever()
    if not ds:
        return C("non_verifie", "Aucun disque n'a pu être contrôlé.")
    usures = [d["usure_pct"] for d in ds if d["usure_pct"] is not None]
    erreurs = sum(d["erreurs"] or 0 for d in ds) if s._compte else None
    seule, panne = bool(s.seule_maintenant()), any(d["sain"] is False for d in ds)
    faits = {"disques": len(ds), "usure": max(usures) if usures else None, "erreurs": erreurs, "lecture_seule": seule, "panne": panne}
    remplacer = "Vérifie tes sauvegardes, puis prévois de remplacer ce disque."
    if panne:
        return C("probleme", "Un disque annonce lui-même une panne proche.", remplacer, **faits)
    if seule:
        return C("probleme", "Un disque est en lecture seule.", "Redémarre la tour ; si cela revient, remplace le disque.", **faits)
    if erreurs:
        return C("probleme" if erreurs >= 10 else "surveiller", "%s de lecture ou d'écriture en 24 h." % _pl(erreurs, "erreur").capitalize(),
                 "Rebranche le câble du disque (un câble USB fatigué suffit). Si cela continue : " + remplacer[0].lower() + remplacer[1:],
                 **faits)
    if usures and max(usures) >= USURE_ALERTE:
        return C("probleme" if max(usures) >= 95 else "surveiller", "Un disque est usé à %d %%." % max(usures), remplacer, **faits)
    if usures:
        return C("ok", "Les disques vont bien (usure la plus forte : %d %%)." % max(usures), **faits)
    return C("ok", "Aucune erreur vue. L'usure n'est pas disponible sur %s." % ("ce disque" if len(ds) == 1 else "ces disques"), **faits)


def c_docker(n):
    if n.conf.get("docker") == "non":
        return C("info", "Docker est désactivé sur ce Pi (réglage).")
    if not n.sys.which("docker"):
        return C("probleme", "Docker n'est pas installé : les apps ne peuvent pas tourner.", "Relance l'installation de YDZ OS avec "
                 "Internet branché.", installe=False)
    r = n.sys.run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=10)
    cs = (n._raw.get("docker") or {}).get("conteneurs") or []
    faits = {"installe": True, "repond": r.ok, "version": r.out.strip()[:40] if r.ok else None,
             "tourne": sum(1 for c in cs if c.get("etat") == "running"), "total": len(cs)}
    if not r.ok:
        return C("probleme", "Docker ne répond pas : les apps sont arrêtées ou injoignables.", "Redémarre la tour. Si cela continue, "
                 "télécharge le fichier de diagnostic et envoie-le à ton assistant.", **faits)
    return C("ok", "Docker répond : %s en marche sur %d." % (_pl(faits["tourne"], "conteneur"), faits["total"]), **faits)


def _unite(n, unite):
    r = n.sys.run(["systemctl", "is-active", unite], timeout=5)
    v = (r.out or "").strip().splitlines()
    return v[0] if v and v[0] in ETATS_UNITE else "unknown"


def c_services(n):
    faits, mauvais, doute = {"ydzd": "active"}, [], []
    if n.conf.get("docker") != "non":
        faits["docker"] = _unite(n, SERVICES["docker"][1])
    if n.hub:
        if n.conf.get("kiosk") != "non":
            faits["ecran"] = _unite(n, SERVICES["ecran"][1])
        faits["terminal"] = _unite(n, SERVICES["terminal"][1]) if n.hub.terminal._unite_presente() else "absent"
    for k, v in faits.items():
        if v == "failed" or (v == "inactive" and k != "terminal"):
            mauvais.append(SERVICES[k][0])
        elif v not in ("active", "absent"):
            doute.append(SERVICES[k][0])
    if mauvais:
        return C("probleme", "En panne ou arrêté : %s." % ", ".join(mauvais), "Redémarre la tour ; le journal du service (plus bas) dit "
                 "souvent pourquoi.", **faits)
    if doute:
        return C("surveiller", "Pas tout à fait prêt : %s." % ", ".join(doute), "Relance la vérification dans une minute.", **faits)
    return C("ok", "Les services de la tour tournent.", **faits)


def c_apps(n):
    st = n._raw.get("docker") or {}
    if not st.get("dispo"):
        return C("non_verifie", "Docker ne répond pas : l'état des apps est inconnu.")
    cs, cat = st.get("conteneurs") or [], n.apps.catalog
    inst = n.apps._installed()
    boucle = sorted({c["app"] for c in cs if c.get("etat") == "restarting" and c.get("app") in cat})
    morts = sorted({c["app"] for c in cs if c.get("etat") == "dead" and c.get("app") in cat} |
                   {i for i in inst if i in cat and n.apps._statut.get(i)})
    marche = {c.get("app") for c in cs if c.get("etat") in ("running", "restarting")}
    arret = sorted(i for i in inst if i in cat and i not in marche and i not in morts)
    ailleurs = sum(1 for c in cs if c.get("etat") == "restarting" and c.get("app") not in cat)
    faits = {"installees": len(inst), "en_panne": morts, "boucle": boucle, "arretees": arret, "hors_catalogue": ailleurs}
    noms = lambda l: ", ".join(propre(cat[i]["nom"], 40) for i in l)      # noqa: E731
    if boucle or morts or ailleurs:
        quoi = "Redémarre en boucle : %s." % noms(boucle) if boucle else "En panne : %s." % noms(morts) if morts else \
            "%s hors du catalogue redémarre en boucle." % _pl(ailleurs, "conteneur").capitalize()
        return C("probleme", quoi, "Une app qui redémarre en boucle occupe beaucoup le processeur. Arrête-la (page Apps), puis regarde son "
                 "journal.", **faits)
    if arret:
        return C("info", "Arrêtée%s : %s." % ("s" if len(arret) > 1 else "", noms(arret)), "Normal si tu l'as arrêtée toi-même.", **faits)
    return C("ok", "%s, tout tourne." % _pl(len(inst), "app installée", "apps installées") if inst else "Aucune app installée.", **faits)


def c_acces(n):
    a = n.hub.acces.status()
    if a["installe"] is None:
        return C("non_verifie", "L'accès à distance n'a pas encore été lu (la tour vient de démarrer).")
    if not a["installe"]:
        return C("info", "L'accès à distance (Tailscale) n'est pas installé.")
    cle = a.get("cle") or {}
    j = cle.get("jours")
    faits = {"connecte": bool(a["connecte"]), "https": bool(a["https_actif"]), "cle_jours": j if type(j) is int else None}
    if not a["connecte"]:
        return C("surveiller", "L'accès à distance est coupé : la tour n'est joignable que chez toi.", "Réglages > Accès à distance.", **faits)
    if cle.get("expiree") or (type(j) is int and j <= 14):
        return C("surveiller", "La clé d'accès à distance expire %s." % ("aujourd'hui" if not j else "dans " + _pl(j, "jour")),
                 "Réglages > Accès à distance : renouvelle la clé.", **faits)
    return C("ok", "L'accès à distance est connecté.", **faits)


def c_sauvegarde(n):
    s = n.hub.sauvegarde.status()
    d = s.get("derniere") or {}
    retard = s.get("retard") or {}
    faits = {"active": bool(s["actif"]), "dernier_succes": s.get("dernier_succes"), "derniere_ok": bool(d.get("ok")) if d else None,
             "verifiee": d.get("verifiee"), "retard_jours": retard.get("jours"), "pc_plein": bool(s.get("degrade"))}
    if not s["actif"]:
        return C("surveiller", "Aucune sauvegarde automatique : si le disque lâche, tout est perdu.", "Réglages > Sauvegarde : choisis ton PC.",
                 **faits)
    if s.get("degrade"):
        return C("probleme", "Le disque du PC est plein : les sauvegardes sont en pause.", "Libère de la place sur le PC.", **faits)
    if retard:
        return C("probleme", "Aucune sauvegarde réussie depuis %s." % _pl(int(retard["jours"]), "jour"), "Allume le PC et laisse-le allumé "
                 "un moment, ou lance-la à la main (Réglages > Sauvegarde).", **faits)
    if d and not d.get("ok"):
        return C("surveiller", "La dernière sauvegarde n'a pas réussi.", "Réglages > Sauvegarde dit pourquoi ; la tour réessaie seule.", **faits)
    if d.get("verifiee") == "non":
        return C("probleme", "La dernière sauvegarde ne se relit pas correctement.", "Relance une sauvegarde (Réglages > Sauvegarde).", **faits)
    return C("ok", "La dernière sauvegarde a réussi." if d else "La première sauvegarde n'a pas encore eu lieu.", **faits)


def c_maj_ydz(n):
    m = n.hub.majydz.status()
    att = [x["version"] for x in m["disponibles"]]
    faits = {"installee": m["version_installee"], "attente": att, "nuit": m["auto_nuit"], "erreur": bool(m["erreur"])}
    if att:
        return C("surveiller", "%s de YDZ OS en attente." % _pl(len(att), "mise à jour", "mises à jour").capitalize(),
                 "Réglages > Mises à jour > Installer.", **faits)
    if m["erreur"]:
        return C("info", "YDZ OS %s. La dernière recherche de mise à jour n'a pas abouti." % faits["installee"], **faits)
    return C("ok", "YDZ OS %s est à jour." % faits["installee"], **faits)


def c_paquets(n):
    p = n.sante.paquets
    if p.du():
        try:
            p.compter()
        except ApiError as ex:
            return C("non_verifie", ex.message)
    e = p.status()
    red = n.sys.exists("/run/reboot-required")
    if e["nb"] is None:
        return C("non_verifie", "Les mises à jour du système n'ont pas encore été comptées.", redemarrage=red)
    faits = {"nb": e["nb"], "securite": e["securite"], "compte_le": e["t"], "redemarrage": red}
    if red:
        return C("surveiller", "Des mises à jour du système attendent un redémarrage.", "Redémarre la tour quand tu ne t'en sers pas.", **faits)
    if e["securite"]:
        return C("surveiller", "%s du système en attente, dont %d de sécurité." % (_pl(e["nb"], "mise à jour", "mises à jour").capitalize(),
                 e["securite"]), "Les mises à jour de sécurité s'installent en général toutes seules.", **faits)
    if e["nb"]:
        return C("info", "%s du système en attente (rien d'urgent)." % _pl(e["nb"], "mise à jour", "mises à jour").capitalize(), **faits)
    return C("ok", "Le système est à jour, d'après les listes présentes sur la tour.", **faits)


def c_demarrage(n):
    d = n.sante.demarrage.resume()
    try:
        s = int(float((n.sys.read("/proc/uptime", "") or "").split()[0]))
    except (ValueError, IndexError):
        return C("non_verifie", "La durée depuis le démarrage n'a pas pu être lue.")
    faits = {"depuis_s": s, "cause": d["cause"]}
    phrase = "Allumé depuis %s. %s" % (duree(s), d["texte"])
    if d["cause"] in ("propre", "inconnue"):
        return C("ok" if d["cause"] == "propre" else "info", phrase, **faits)
    return C("surveiller", phrase, "Si tu n'as pas débranché la tour toi-même : vérifie le bloc d'alimentation, le câble et la multiprise.", **faits)


def c_integrite(n):
    try:
        r = n.sante.integrite.verifier(delai=25)
    except Abandon as ex:
        return C("non_verifie", "Les fichiers de YDZ OS n'ont pas pu être vérifiés (%s)." % ex)
    faits = {"etat": r["etat"], "fichiers": r["fichiers"], "modifies": len(r["modifies"]), "ajoutes": len(r["ajoutes"]),
             "disparus": len(r["disparus"])}
    if r["etat"] == "modifie":
        return C("probleme", "%s de YDZ OS modifié%s, ajouté%s ou disparu%s sans mise à jour."
                 % ((_pl(r["nb"], "fichier").capitalize(),) + ("s" if r["nb"] > 1 else "",) * 3),
                 "Si ce n'est pas toi : change ton code PIN et envoie le fichier de diagnostic à ton assistant. Réinstaller la dernière "
                 "version remet les bons fichiers.", **faits)
    if r["etat"] == "refaite":
        return C("surveiller", "La liste de référence des fichiers était abîmée : elle vient d'être refaite.", "Rien à faire si cela "
                 "n'arrive qu'une fois.", **faits)
    if r["etat"] == "reference":
        return C("ok", "Les %d fichiers de YDZ OS viennent d'être notés : les prochains contrôles s'y compareront." % r["fichiers"], **faits)
    return C("ok", "Les %d fichiers de YDZ OS sont intacts." % r["fichiers"], **faits)


def c_materiel(n):
    l = diag.run(n, sauf=("alim", "docker", "heure"))
    pi = [x for x in l if x["id"].startswith("pair-")]
    reste = [x for x in l if not x["id"].startswith("pair-")]
    rang = {"err": 3, "warn": 2, "info": 0, "ok": 1}
    faits = {}
    for x in reste:                                     # le pire l'emporte si un contrôle revient deux fois
        if rang[x["etat"]] >= rang.get(faits.get(x["id"]), -1):
            faits[x["id"]] = x["etat"]
    faits["autres_pi"] = sum(1 for x in pi if x["etat"] == "ok")
    faits["autres_pi_absents"] = sum(1 for x in pi if x["etat"] == "warn")
    pire = sorted((x for x in l if x["etat"] in ("err", "warn")), key=lambda x: -rang[x["etat"]])
    if not pire:
        return C("ok", "Écran, ventilateur, badge et réglages de démarrage : rien à signaler.", **faits)
    p = pire[0]
    plus = " (et %s)" % _pl(len(pire) - 1, "autre point", "autres points") if len(pire) > 1 else ""
    return dict(C("probleme" if p["etat"] == "err" else "surveiller", propre("%s : %s%s." % (p["nom"], p["detail"], plus), 300),
                  propre(p["conseil"], 400) or None if p["conseil"] else None, **faits),
                details=[{"nom": propre(x["nom"], 60), "etat": x["etat"], "detail": propre(x["detail"], 300)} for x in pire][:12])


# (identifiant, nom, délai en secondes, hub seulement, fonction). Le processeur d'abord : le reste ne fausse pas sa mesure.
CONTROLES = [
    ("processeur", "Processeur", 8, False, c_processeur), ("temperature", "Température", 4, False, c_temperature),
    ("alimentation", "Alimentation", 12, False, c_alimentation), ("memoire", "Mémoire", 4, False, c_memoire),
    ("disque", "Place sur les disques", 6, False, c_disque), ("stockage", "Santé des disques", 45, False, c_stockage),
    ("heure", "Heure", 6, False, c_heure), ("passerelle", "Routeur", 10, False, c_passerelle),
    ("dns", "Noms de sites (DNS)", 8, False, c_dns), ("internet", "Internet", 8, False, c_internet),
    ("docker", "Docker", 12, False, c_docker), ("apps", "Apps", 4, False, c_apps), ("services", "Services", 22, False, c_services),
    ("acces", "Accès à distance", 5, True, c_acces), ("sauvegarde", "Sauvegarde", 5, True, c_sauvegarde),
    ("maj_ydz", "Mises à jour de YDZ OS", 5, True, c_maj_ydz), ("paquets", "Mises à jour du système", 30, False, c_paquets),
    ("demarrage", "Dernier démarrage", 4, False, c_demarrage), ("integrite", "Fichiers de YDZ OS", 30, False, c_integrite),
    ("materiel", "Matériel et réglages", 30, False, c_materiel),
]
NOMS = {c[0]: c[1] for c in CONTROLES}


# ======================================================================================== le moteur
class Diagnostic:
    def __init__(self, node):
        self.node, self.sys = node, node.sys
        self.controles = CONTROLES
        self.verrou = threading.Lock()
        self.en_cours = False
        self.etape = None
        self.resultats = []
        self.debut = self.fin = None
        self._lance = None
        self._coinces = {}                   # contrôle -> fil encore bloqué d'un diagnostic précédent

    def attente(self):
        return 0 if self._lance is None else int(max(0, PAUSE_S - (self.sys.monotonic() - self._lance)) + 0.999)

    def lancer(self, attendre=False):
        with self.verrou:
            if self.en_cours:
                raise ApiError(409, "Un diagnostic est déjà en cours.", "occupe")
            a = self.attente()
            if a:
                raise ApiError(429, "Un diagnostic par minute au plus : réessaie dans %d s." % a, "trop_vite", attente_s=a)
            self.en_cours, self._lance = True, self.sys.monotonic()
            self.resultats, self.etape = [], None
            self.debut, self.fin = int(self.sys.now()), None
        if attendre:
            self._tout()
        else:
            threading.Thread(target=self._tout, name="ydz-diagnostic", daemon=True).start()
        return self.status()

    def _tout(self):
        t0 = time.monotonic()
        try:
            for ident, nom, delai, hub, fn in self.controles:
                if hub and not self.node.hub:
                    continue
                self.etape = nom
                reste = DUREE_MAX - (time.monotonic() - t0)
                r = self._un(ident, fn, min(delai, reste)) if reste > 0.5 else \
                    C("non_verifie", "Pas eu le temps : le diagnostic s'arrête au bout de %d s." % DUREE_MAX)
                self.resultats.append(dict(r, id=ident, nom=nom))
        finally:
            self.etape, self.fin = None, int(self.sys.now())
            self.en_cours = False

    def _un(self, ident, fn, delai):
        """Un contrôle, dans son fil ; dépassé ou en panne : « non vérifié », jamais une exception."""
        vieux = self._coinces.get(ident)
        if vieux is not None and vieux.is_alive():
            return C("non_verifie", "Ce contrôle est encore bloqué depuis la dernière fois.")
        boite = []

        def travail():
            try:
                boite.append(fn(self.node))
            except Exception as ex:              # le détail va au journal du service, jamais dans le résultat
                print("ydzd : diagnostic, contrôle « %s » : %r" % (ident, ex), flush=True)
                boite.append(C("non_verifie", "Ce contrôle n'a pas pu se faire."))
        fil = threading.Thread(target=travail, name="ydz-controle-" + ident, daemon=True)
        fil.start()
        fil.join(delai)
        if not boite:
            self._coinces[ident] = fil
            return C("non_verifie", "Pas de réponse à temps (%d s)." % max(1, round(delai)))
        return boite[0]

    def bilan(self):
        n = {e: sum(1 for r in self.resultats if r["etat"] == e) for e in ETATS}
        return dict(n, total=len(self.resultats))

    def status(self):
        nb = sum(1 for c in self.controles if self.node.hub or not c[3])
        return {"en_cours": self.en_cours, "etape": self.etape, "faits": len(self.resultats), "sur": nb, "debut": self.debut,
                "fin": self.fin, "bilan": self.bilan(), "resultats": list(self.resultats), "attente_s": self.attente()}


def filtrer_diagnostic(d):
    """La réponse d'un autre Pi, refaite champ par champ par le hub : contrôles connus, états de la liste, textes courts et
    nettoyés, faits passés par la liste blanche au moment d'écrire le fichier."""
    d = d if isinstance(d, dict) else {}
    ent = lambda v: v if type(v) is int and 0 <= v < 2 ** 40 else None      # noqa: E731
    res = []
    for r in (d.get("resultats") if isinstance(d.get("resultats"), list) else [])[:len(CONTROLES)]:
        if not isinstance(r, dict) or r.get("id") not in NOMS or any(x["id"] == r["id"] for x in res):
            continue
        faits = r.get("faits") if isinstance(r.get("faits"), dict) else {}
        o = {"id": r["id"], "nom": NOMS[r["id"]], "etat": r["etat"] if r.get("etat") in ETATS else "non_verifie",
             "phrase": propre(r.get("phrase"), 400), "conseil": propre(r.get("conseil"), 400) or None if r.get("conseil") else None,
             "faits": {k: faits[k] for k, _, _ in BLANCHE[r["id"]] if k in faits}}
        if isinstance(r.get("details"), list):
            o["details"] = [{"nom": propre(x.get("nom"), 60), "etat": x["etat"] if x.get("etat") in ("err", "warn") else "warn",
                             "detail": propre(x.get("detail"), 300)} for x in r["details"][:12] if isinstance(x, dict)]
        res.append(o)
    bilan = {e: sum(1 for r in res if r["etat"] == e) for e in ETATS}
    return {"en_cours": d.get("en_cours") is True, "etape": propre(d.get("etape"), 60) or None if d.get("etape") else None,
            "faits": len(res), "sur": min(ent(d.get("sur")) or len(res), len(CONTROLES)), "debut": ent(d.get("debut")),
            "fin": ent(d.get("fin")), "bilan": dict(bilan, total=len(res)), "resultats": res,
            "attente_s": min(ent(d.get("attente_s")) or 0, 60)}


# ======================================================================================== le fichier de diagnostic
MOTS_ETAT = {"ok": "OK", "surveiller": "À SURVEILLER", "probleme": "PROBLÈME", "non_verifie": "non vérifié", "info": "info"}


def valeurs_blanches(champs, faits):
    """[(clé, libellé, texte)] : les seuls faits de la liste blanche dont la valeur passe son validateur."""
    out = []
    for cle, libelle, valide in champs:
        v = faits.get(cle) if isinstance(faits, dict) else None
        if v is None:
            continue
        t = valide(v)
        if t is not None:
            out.append((cle, libelle, t))
    return out


def _apps(catalogue, l):
    return [propre(catalogue[v]["nom"], 40) for v in l[:20] if isinstance(v, str) and v in catalogue] if isinstance(l, list) else []


def composer(diag_, fiche, catalogue, maintenant):
    """(texte, dict JSON) du fichier. Ne lit que `faits` et la fiche, à travers la liste blanche."""
    def champs(ident):
        # les listes d'apps : identifiants du catalogue -> noms du catalogue
        return [(c, l, (lambda v: ", ".join(_apps(catalogue, v)) or None) if ident == "apps" and c in ("en_panne", "boucle", "arretees")
                 else f) for c, l, f in BLANCHE[ident]]
    entete = valeurs_blanches(FICHE, fiche)
    j = {"format": 1, "quand": date(int(maintenant)), "tour": {c: t for c, _, t in entete}, "controles": []}
    lignes = ["DIAGNOSTIC YDZ OS", "Fait le %s" % date(int(maintenant)), "",
              "Ce fichier ne contient ni code, ni mot de passe, ni jeton, ni adresse, ni nom d'appareil.", "", "LA TOUR"]
    lignes += ["  %s : %s" % (l, t) for _, l, t in entete]
    par_etat = {"probleme": 0, "surveiller": 0, "non_verifie": 0, "ok": 0, "info": 0}
    for r in diag_["resultats"]:
        if r["id"] in BLANCHE and r["etat"] in par_etat:
            par_etat[r["etat"]] += 1
    lignes += ["", "BILAN", "  %d problème(s), %d à surveiller, %d non vérifié(s), %d bon(s)"
               % (par_etat["probleme"], par_etat["surveiller"], par_etat["non_verifie"], par_etat["ok"]), "", "CONTRÔLES"]
    ordre = {"probleme": 0, "surveiller": 1, "non_verifie": 2, "info": 3, "ok": 4}
    for r in sorted((r for r in diag_["resultats"] if r["id"] in BLANCHE and r["etat"] in ordre), key=lambda x: ordre[x["etat"]]):
        vals = valeurs_blanches(champs(r["id"]), r.get("faits"))
        lignes.append("[%s] %s" % (MOTS_ETAT[r["etat"]], NOMS[r["id"]]))
        lignes += ["    %s : %s" % (l, t) for _, l, t in vals]
        j["controles"].append({"id": r["id"], "etat": r["etat"], "faits": {c: t for c, _, t in vals}})
    propre_json = lambda o: {k: propre_json(v) for k, v in o.items()} if isinstance(o, dict) else \
        [propre_json(x) for x in o] if isinstance(o, list) else masquer(o) if isinstance(o, str) else o      # noqa: E731
    return "\n".join(masquer(l) for l in lignes) + "\n", propre_json(j)


# ======================================================================================== un Pi
class Sante:
    """Tout ce qui touche à la santé d'UN Pi (le hub comme les autres nœuds)."""

    def __init__(self, node):
        self.node, self.sys = node, node.sys
        self.alimentation = Alimentation(node.sys, node.state)
        self.materiel = Materiel(node.sys, node.collector.model)
        self.demarrage = Demarrage(node.sys, node.state)
        self.paquets = Paquets(node.sys, node.state, node.tasks)
        self.stockage = SanteStockage(node.sys, node.state, node.storage, node.tasks)
        self.integrite = Integrite(node.sys, node.base)
        self.diagnostic = Diagnostic(node)
        self.stop = self.integrite.stop

    # --- relevés de fond ---------------------------------------------------------------------------------------
    def start(self):
        threading.Thread(target=self._boucle, name="ydz-sante", daemon=True).start()

    def _boucle(self):
        try:
            self.demarrage.noter()
        except Exception as ex:
            print("ydzd : cause du démarrage : %r" % ex, flush=True)
        self.stop.wait(90)                       # la tour finit de démarrer
        while not self.stop.is_set():
            self.fond()
            self.stop.wait(60)

    def fond(self):
        """Un tour : ce qui est dû, un relevé après l'autre."""
        if self.diagnostic.en_cours:
            return
        for du, faire in ((self.stockage.du, self.stockage.relever), (self.integrite.du, self._integrite), (self.paquets.du, self.paquets.compter)):
            if self.stop.is_set():
                return
            try:
                if du():
                    faire()
            except (Abandon, ApiError):
                pass                             # refait plus tard
            except Exception as ex:
                print("ydzd : santé : %r" % ex, flush=True)

    _integrite_apres = None

    def _integrite(self):
        """Après un abandon (mise à jour en cours, disque occupé), pas avant 10 min."""
        mono = self.sys.monotonic()
        if self._integrite_apres is not None and mono < self._integrite_apres:
            return
        self._integrite_apres = mono + 600
        self.integrite.verifier(pause=True)

    # --- état publié ---------------------------------------------------------------------------------------------
    def resume(self):
        """Pour /api/status et /api/etat (toutes les 2 s) : petit, sans commande ni lecture lente."""
        return {"alimentation": self.alimentation.resume(), "stockage": self.stockage.resume(), "integrite": self.integrite.resume()}

    def status(self):
        d = self.diagnostic.status()
        a = self.alimentation.resume()
        return {"materiel": self.materiel.fiche(), "alimentation": dict(a, tension=self.materiel.tension() if a["connu"] else None),
                "stockage": self.stockage.status(), "paquets": self.paquets.status(), "integrite": self.integrite.resume(),
                "demarrage": self.demarrage.resume(), "diagnostic": {k: d[k] for k in ("en_cours", "fin", "bilan")},
                "heure": int(self.sys.now())}

    def fiche_fichier(self):
        """Les valeurs de la fiche qui peuvent entrer dans le fichier (la liste blanche FICHE fait le tri final)."""
        f = self.materiel.fiche()
        return dict(f, role=self.node.role, version=config.version(), memoire_mo=(f["memoire"] or 0) // 10 ** 6 or None)

    def pour_fichier(self):
        """Ce qu'un nœud envoie au hub qui compose le fichier."""
        return {"diagnostic": self.diagnostic.status(), "fiche": self.fiche_fichier()}


# ======================================================================================== les alertes (hub)
class AlertesSante:
    """Alertes d'alimentation, de stockage et d'intégrité, pour chaque Pi, d'après ce qu'il publie dans son état.
    Mémoire des alertes déjà données : state « sante_alertes » (écrit seulement à chaque alerte), et une copie en mémoire
    qui fait foi si le disque est passé en lecture seule (sinon la même alerte repartirait toutes les 2 s)."""
    ALIM_S, LECTURE_SEULE_S, ERREURS_S, PANNE_S = 6 * 3600, 6 * 3600, JOUR, 7 * JOUR
    PALIERS = (USURE_ALERTE, 90, 100)

    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        d = self.state.get("sante_alertes")
        self.vu = {k: v for k, v in d.items() if isinstance(k, str) and isinstance(v, dict)} if isinstance(d, dict) else {}

    def _attendre(self, cle, duree_s):
        """Vrai si la dernière alerte `cle` a moins de `duree_s` (une horloge revenue en arrière ne bloque rien)."""
        t = (self.vu.get(cle) or {}).get("t")
        return type(t) is int and 0 <= self.sys.now() - t < duree_s

    def _noter(self, cle, **v):
        self.vu[cle] = dict(v, t=int(self.sys.now()))
        if len(self.vu) > 200:
            for k in sorted(self.vu, key=lambda k: self.vu[k].get("t") or 0)[:50]:
                del self.vu[k]
        try:
            self.state.set("sante_alertes", dict(self.vu))
        except Exception:
            pass

    def _dire(self, type_, niveau, texte, cle, noeud, **v):
        self._noter(cle, **v)                       # d'abord noté : même si l'envoi échoue, jamais en rafale
        self.hub.alerte(type_, niveau, texte, noeud=noeud, cle_limite=(type_, cle, self.vu[cle]["t"]))

    def observer(self, noeuds):
        for n in noeuds:
            s = n.get("sante")
            if not n.get("en_ligne") or not isinstance(s, dict) or not isinstance(n.get("nom"), str):
                continue
            nom = n["nom"]
            for fn, cle in ((self._alimentation, "alimentation"), (self._stockage, "stockage"), (self._integrite, "integrite")):
                try:
                    fn(nom, self.hub.aff(nom), s.get(cle))
                except Exception as ex:
                    print("ydzd : alertes de santé : %r" % ex, flush=True)

    def _alimentation(self, nom, aff, a):
        if not isinstance(a, dict) or a.get("connu") is not True or a.get("deja_sous_tension") is not True:
            return
        ep = a["episodes"] if type(a.get("episodes")) is int and a["episodes"] > 0 else 1
        boot = str(a.get("boot") or "")[:8]
        cle = "alim:" + nom
        v = self.vu.get(cle) or {}
        if (v.get("boot"), v.get("ep")) == (boot, ep) or self._attendre(cle, self.ALIM_S):
            return
        quand = "manque de courant en ce moment" if a.get("sous_tension") is True else "a manqué de courant"
        self._dire("alimentation", "warn", "%s %s%s. Vérifie le bloc d'alimentation (l'officiel 27 W) et le câble USB-C."
                   % (aff, quand, " (%d fois depuis le démarrage)" % ep if ep > 1 else ""), cle, nom, boot=boot, ep=ep)

    def _stockage(self, nom, aff, l):
        for d in (l if isinstance(l, list) else [])[:16]:
            if not isinstance(d, dict) or not re.match(r"^[a-zA-Z0-9/_-]{1,40}$", str(d.get("id") or "")):
                continue
            ident, dn = "%s:%s" % (nom, d["id"]), propre(d.get("nom"), 40) or "Disque"
            cle = "ro:" + ident
            if d.get("lecture_seule") is True and not self._attendre(cle, self.LECTURE_SEULE_S):
                self._dire("stockage", "crit", "%s : le disque « %s » est passé en lecture seule, la tour ne peut plus rien y enregistrer"
                           % (aff, dn), cle, nom)
            cle = "panne:" + ident
            if d.get("sain") is False and not self._attendre(cle, self.PANNE_S):
                self._dire("stockage", "crit", "%s : le disque « %s » annonce une panne proche. Vérifie tes sauvegardes et remplace-le."
                           % (aff, dn), cle, nom)
            e, cle = d.get("erreurs"), "err:" + ident
            if type(e) is int and e > 0 and not self._attendre(cle, self.ERREURS_S):
                self._dire("stockage", "warn", "%s : %s de lecture ou d'écriture en 24 h sur le disque « %s ». Vérifie son câble."
                           % (aff, _pl(e, "erreur"), dn), cle, nom)
            u, cle = d.get("usure_pct"), "usure:" + ident
            if type(u) is int and u >= USURE_ALERTE:
                p = max(x for x in self.PALIERS if u >= x)
                if ((self.vu.get(cle) or {}).get("palier") or 0) < p:
                    self._dire("stockage", "warn", "%s : le disque « %s » est usé à %d %%. Prévois de le remplacer."
                               % (aff, dn, min(100, u)), cle, nom, palier=p)

    def _integrite(self, nom, aff, i):
        if not isinstance(i, dict):
            return
        cle = "integrite:" + nom
        if i.get("etat") == "modifie" and type(i.get("nb")) is int and i["nb"] > 0:
            sig = str(i.get("sig") or "")[:12]
            if (self.vu.get(cle) or {}).get("sig") != sig:
                self._dire("integrite", "crit", "%s : des fichiers du système ont été modifiés (%d) sans mise à jour. Regarde la page Santé."
                           % (aff, i["nb"]), cle, nom, sig=sig)
        elif i.get("etat") == "refaite":
            sig = "refaite-%s" % i.get("t")
            if (self.vu.get(cle) or {}).get("sig") != sig:
                self._dire("integrite", "warn", "%s : la liste de référence des fichiers du système était abîmée, elle a été refaite"
                           % aff, cle, nom, sig=sig)


def filtrer_status(d):
    """GET /api/sante d'un autre Pi, relayé par le hub : mêmes champs, types vérifiés, textes nettoyés et bornés."""
    from .hub import _propre
    d = _propre(d) if isinstance(d, dict) else {}
    out = {k: d.get(k) if isinstance(d.get(k), dict) else None
           for k in ("materiel", "alimentation", "stockage", "paquets", "integrite", "demarrage", "diagnostic")}
    if out["stockage"]:
        out["stockage"]["disques"] = [x for x in out["stockage"].get("disques") or [] if isinstance(x, dict)] \
            if isinstance(out["stockage"].get("disques"), list) else []
    if out["paquets"]:
        from .materiel import CMD_A_TAPER
        out["paquets"]["commande"] = CMD_A_TAPER            # une commande à recopier ne vient jamais d'un autre Pi
        out["paquets"]["noms"] = [x for x in out["paquets"].get("noms") or [] if isinstance(x, str)] \
            if isinstance(out["paquets"].get("noms"), list) else []
    return dict(out, heure=d.get("heure") if type(d.get("heure")) is int else None)


def filtrer_integrite(d):
    d = d if isinstance(d, dict) else {}
    ent = lambda v: v if type(v) is int and 0 <= v < 2 ** 40 else None      # noqa: E731
    out = {"etat": d.get("etat") if d.get("etat") in ("ok", "modifie", "reference", "refaite") else None,
           "version": VERSION(d.get("version")), "nb": ent(d.get("nb")), "t": ent(d.get("t")), "fichiers": ent(d.get("fichiers"))}
    for k in ("modifies", "ajoutes", "disparus"):
        out[k] = [propre(x, 160) for x in d.get(k)[:200] if isinstance(x, str)] if isinstance(d.get(k), list) else []
    return out


def fichier(donnees, catalogue, maintenant, format_):
    """(octets, type, nom du fichier) pour la route de téléchargement."""
    d = donnees if isinstance(donnees, dict) else {}
    diag_ = filtrer_diagnostic(d.get("diagnostic"))
    if not diag_["resultats"] or diag_["en_cours"]:
        raise ApiError(409, "Lance d'abord « Tout vérifier », puis télécharge le fichier.", "aucun")
    texte, j = composer(diag_, d.get("fiche") if isinstance(d.get("fiche"), dict) else {}, catalogue, diag_["fin"] or maintenant)
    nom = "diagnostic-ydz-" + time.strftime("%Y%m%d-%H%M", time.localtime(diag_["fin"] or maintenant))
    if format_ == "json":
        return json.dumps(j, ensure_ascii=False, indent=1).encode("utf-8"), "application/json; charset=utf-8", nom + ".json"
    return texte.encode("utf-8"), "text/plain; charset=utf-8", nom + ".txt"

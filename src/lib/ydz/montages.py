"""Dossiers montés dans les conteneurs des apps (1.0.62, B60-09 ; révisé après l'audit A62).

Principe : cette mise à jour s'installe seule sur la tour. Elle n'arrête ni ne refuse JAMAIS une app installée qui
tournait sainement avant. Trois gravités :

  « etat »      le chemin RÉEL d'un montage mène DANS l'espace réservé au système : l'état du démon (/var/lib/ydz, chemin
                réel compris s'il est lui-même un lien) ou le dossier du cadre photo, hors de l'emplacement des données des
                apps (/var/lib/ydz/donnees, où chaque app a ses propres données). C'est le motif de B60-09 : démarrage,
                redémarrage et mise à jour refusés ; le contrôle de fond ARRÊTE l'app ; alerte critique.
  « contient »  le montage CONTIENT l'espace réservé (par exemple /srv/ydz monté par une app alors que l'état du démon est
                rangé sous /srv/ydz) : alerte seule, sans arrêt (l'app tournait ainsi avant ; c'est le rangement de
                l'état qu'il faut revoir).
  « doux »      tout le reste : hors de /srv/ydz, lien symbolique vers un autre disque ou un autre dossier, dossier de
                données (ou sous-dossier monté) devenu un lien. Pour une app DÉJÀ installée : ni arrêt, ni refus ; une
                alerte douce, une seule fois (gardée dans l'état), et seulement si le chemin réel a CHANGÉ depuis la
                dernière valeur acceptée (mémorisée au premier passage de la 1.0.62 et à chaque validation réussie).
                Le refus strict ne vaut que pour une NOUVELLE installation et un réglage changé vers une NOUVELLE valeur.

Contrôle : juste avant chaque démarrage, redémarrage, mise à jour ou réglage lancé par le démon (avec un délai : un disque
réseau figé ne bloque pas la requête), au démarrage du démon dès que Docker répond, puis toutes les 15 min (un seul
contrôle de fond à la fois).

LIMITE (A62-03b, choix assumé) : le contrôle regarde le CHEMIN au moment du contrôle, pas ce que le conteneur a
réellement monté. Un lien posé, puis retiré entre deux contrôles, pendant que Docker relance le conteneur tout seul
(restart: unless-stopped), n'est pas vu : le conteneur garde ce montage jusqu'à son prochain arrêt. « docker inspect »
ne le dirait pas non plus (il rapporte le chemin déclaré, pas sa résolution au moment du montage) ; le vérifier pour de
bon demanderait de lire le /proc/<pid>/mountinfo du conteneur et de rapprocher périphériques et racines de systèmes de
fichiers : ni simple, ni sûr à faire ici. Il faut, pour cette course, un conteneur qui a déjà le droit d'écrire dans le
dossier parent du montage d'une autre app.
"""
import os
import posixpath
import re

RACINE_APPS = "/srv/ydz"
RACINES_DISQUES = ("/srv", "/mnt", "/media")
RE_MONTAGE_VAR = re.compile(r"""(?:^\s*-\s*|^\s*source:\s*)["']?\$\{(?P<var>[A-Za-z_][A-Za-z0-9_]*)\}(?P<sous>[^:"'\s]*)""",
                            re.M)
ETAT, CONTIENT, DOUX = "etat", "contient", "doux"


def reel(p):
    return os.path.realpath(p)


def sous(chemin, racine):
    """Vrai si `chemin` est `racine` ou se trouve dessous (chemins absolus normalisés)."""
    racine = racine.rstrip("/") or "/"
    return chemin == racine or racine == "/" or chemin.startswith(racine + "/")


def est_chemin(s, v):
    """Un réglage sert de chemin monté s'il est marqué « chemin », si son motif vise un point de montage, OU si sa valeur
    est un chemin absolu (hors périphérique /dev)."""
    return bool(s.get("chemin") or re.search(r"/(srv|mnt|media)\b", s.get("motif") or "")
                or (isinstance(v, str) and v.startswith("/") and not v.startswith("/dev/")))


def montages_compose(compose):
    """(variable, sous-chemin) de chaque dossier de l'hôte monté par le compose sous la forme ${VAR}/sous-chemin."""
    return [(m.group("var"), m.group("sous")) for m in RE_MONTAGE_VAR.finditer(compose or "")]


def zones(etat_demon, photos, donnees):
    """Chemins (bruts ET réels) de l'espace réservé, et de l'emplacement des données des apps (qui est dedans)."""
    reserve = sorted({etat_demon, reel(etat_demon), photos, reel(photos)})
    permis = sorted({donnees, reel(donnees)})
    return reserve, permis


def gravite(chemin_reel, reserve, permis, propres=None):
    """« etat », « contient » ou None pour un chemin réel. `propres` : les données de l'app elle-même (toujours permises)."""
    if propres and any(sous(chemin_reel, p) for p in propres):
        return None
    for z in reserve:
        if sous(chemin_reel, z):
            if any(sous(chemin_reel, p) for p in permis):
                return None                  # données d'une app (les siennes ou une autre : « doux » s'il y a lieu)
            return ETAT
    for z in reserve:
        if z.startswith(chemin_reel.rstrip("/") + "/") or chemin_reel == "/":
            return CONTIENT
    return None


def racines_reelles():
    return tuple(sorted(set(RACINES_DISQUES) | {reel(RACINE_APPS)}))


def analyser(app, settings, data, compose, etat_demon, photos, donnees_dir):
    """Liste des montages {cle, nom, chemin, reel, gravite, texte} d'une app. `gravite` vaut None si rien à dire.
    Aucune écriture, aucune commande : des appels à realpath seulement."""
    reserve, permis = zones(etat_demon, photos, donnees_dir)
    out, reels = [], {}
    propres, donnees_liees = [], False
    if data:
        n = posixpath.normpath(data)
        # B62-01 : là où le dossier de données mènerait sans aucun lien (seuls /var/lib/ydz/donnees, ou /srv/ydz, peuvent
        # être eux-mêmes des liens vers un disque). S'il ne mène pas là (lui ou un de ses composants sous le disque de
        # données est devenu un lien), AUCUNE exemption : son chemin réel et ses sous-dossiers montés sont jugés comme les
        # autres, et un dossier de données qui CONTIENT l'état du système compte comme « etat » (jamais une disposition
        # légitime : c'est ce qu'un conteneur obtiendrait en remplaçant son dossier par un lien vers /var ou /).
        if sous(n, donnees_dir):
            attendu = reel(donnees_dir) + n[len(donnees_dir.rstrip("/")):]
        elif sous(n, RACINE_APPS):
            attendu = reel(RACINE_APPS) + n[len(RACINE_APPS):]
        else:
            attendu = n
        donnees_liees = reel(n) != attendu
        propres = [] if donnees_liees else [n]

    def ajouter(cle, nom, chemin, r, doux=None):
        de_donnees = cle.startswith(("donnees", "sous:YDZ_DATA"))
        g = gravite(r, reserve, permis, propres if de_donnees else None)
        if g == CONTIENT and de_donnees and donnees_liees:
            g = ETAT
        if g == ETAT:
            texte = "%s mène dans l'espace réservé au système (état de YDZ, photos du cadre) : %s." % (nom, r)
        elif g == CONTIENT:
            texte = ("%s contient l'espace réservé au système : l'état de YDZ est rangé dans un dossier ouvert aux apps "
                     "(%s). Range l'état de YDZ ailleurs, ou choisis un dossier plus précis." % (nom, r))
        elif doux:
            g, texte = DOUX, doux
        else:
            texte = None
        out.append({"cle": cle, "nom": nom, "chemin": chemin, "reel": r, "gravite": g, "texte": texte})

    for s in app.get("reglages", []):
        v = settings.get(s["cle"])
        if not v or not est_chemin(s, v):
            continue
        n = posixpath.normpath(v)
        r = reel(n)
        nom = "Le réglage « %s »" % s["nom"]
        doux = None
        # là où le chemin mènerait sans aucun lien (sauf /srv/ydz lui-même, qui peut être un lien vers un disque)
        attendu = reel(RACINE_APPS) + n[len(RACINE_APPS):] if sous(n, RACINE_APPS) else n
        if r != attendu:
            doux = "%s est un lien symbolique vers %s." % (nom, r)
        elif not sous(n, RACINE_APPS):
            doux = "%s est hors de /srv/ydz (%s)." % (nom, n)
        reels[s["cle"]] = r
        ajouter("reglage:" + s["cle"], nom, n, r, doux)
    if data:
        n = posixpath.normpath(data)
        rp = reel(posixpath.dirname(n))
        r = reel(n)
        doux = None
        if donnees_liees or r != posixpath.join(rp, posixpath.basename(n)):
            doux = "Son dossier de données est un lien symbolique vers %s." % r
        elif sous(n, donnees_dir) and not any(sous(r, p) for p in permis):
            doux = "Son dossier de données mène hors de l'emplacement des données des apps (%s)." % r
        reels["YDZ_DATA"] = r
        ajouter("donnees", "Son dossier de données", n, r, doux)
    valeurs = dict(settings, YDZ_DATA=data)
    for var, s_ in montages_compose(compose):
        base = valeurs.get(var)
        if not base or not s_.strip("/") or var not in reels:
            continue
        n = posixpath.normpath(base + "/" + s_.lstrip("/"))
        r = reel(n)
        nom = "Le dossier « %s »" % s_.strip("/")[:60]
        doux = None if sous(r, reels[var]) else "%s est un lien symbolique vers %s." % (nom, r)
        ajouter("sous:%s/%s" % (var, s_.strip("/")[:60]), nom, n, r, doux)
    return out

"""Journal d'activité (1.0.12) : qui a fait quoi, quand, d'où, et avec quel résultat.

Chaque route POST d'action du hub est notée (jamais les lectures), avec une phrase en français construite
à partir de champs choisis un par un : le corps des requêtes n'est JAMAIS recopié (codes PIN, mots de passe,
webhooks). Les événements automatiques (sauvegarde de la nuit, test de débit, nouvel appareil, mise à jour
d'app trouvée…) arrivent par Hub.alerte.

Stockage : /var/log/ydz/activite.jsonl, une ligne JSON par événement, ajoutée en fin de fichier (une petite
écriture, pas de réécriture : carte SD). Le fichier est réduit aux 2000 dernières lignes quand il en dépasse
2200. Il révèle des adresses IP : la route de lecture est de niveau « action ».

1.0.49 (audit G1-08) : un anonyme ne peut plus ni noyer le journal ni user la carte SD.
  - une « déconnexion » sans session n'écrit rien (Node la marque « pas_de_journal ») ;
  - les codes PIN refusés et les refus « trop d'essais » (429) sont AGRÉGÉS : une ligne par client et par minute,
    avec un compteur (« Code PIN refusé (12 fois) »), écrite sur le disque quand sa minute est finie ;
    au-delà de 20 clients distincts dans la même minute, les suivants partagent une ligne « plusieurs adresses » ;
  - ces lignes agrégées ne sont jamais plus de 200 en mémoire : elles ne chassent pas les vraies lignes ;
  - au plus 60 lignes par minute sont ajoutées au fichier (le reste reste en mémoire, et une ligne le signale) :
    la réécriture complète du fichier (toutes les 200 lignes) ne peut donc plus tourner en boucle.
"""
import json
import re
import threading
from collections import deque

from .core import effacable

FICHIER = "/var/log/ydz/activite.jsonl"
GARDER = 2000
MARGE = 200
TYPES = ("action", "auto")
ECRITURES_MIN = 60             # 1.0.49 : lignes ajoutées au fichier par minute, au plus
MAX_AGREGEES = 200             # 1.0.49 : lignes agrégées (refus anonymes) gardées en mémoire, au plus
MAX_CLES_MIN = 20              # 1.0.49 : clients distincts agrégés par minute avant de les regrouper

# routes POST jamais notées : bruit (appui sur l'écran), échanges internes, routes d'agent
IGNOREES = re.compile(r"^/api/(ecran/activite|ecran/billet|pair|agent/.*|appairage/oublier)$")

RE_URL = re.compile(r"https?://\S+")
RE_JETON = re.compile(r"[A-Za-z0-9_\-]{24,}")
RE_NOM = re.compile(r"^[A-Za-z0-9 _.\-]{1,40}$")
_VERBES = {"installer": "Installation", "demarrer": "Démarrage", "arreter": "Arrêt", "redemarrer": "Redémarrage",
           "mettre-a-jour": "Mise à jour", "desinstaller": "Désinstallation", "suspendre": "Suspension", "reprendre": "Reprise"}


def nettoyer(texte, n=200):
    """Message d'erreur sans adresse (webhooks), sans jeton ni mot de passe recopié."""
    t = RE_URL.sub("[adresse]", str(texte or ""))
    t = RE_JETON.sub("••••••", t)
    return t.replace("\n", " ").strip()[:n]


def _nom_sur(v):
    """Un nom tiré du corps n'est gardé que s'il est court et sans caractère spécial."""
    return v if isinstance(v, str) and RE_NOM.match(v) else None


def _aff(node, hote):
    """1.0.13 : nom d'affichage (« Pi One ») si le hub le connaît."""
    try:
        return node.hub.aff(hote)
    except Exception:
        return str(hote or "").upper()


_NODE = [None]


def _noeud(b):
    v = _nom_sur(b.get("noeud"))
    return " sur %s" % _aff(_NODE[0], v) if v else ""


def libelle(node, path, b, d):
    """Phrase française pour une route POST. `b` : corps (seuls quelques champs sûrs sont lus), `d` : réponse."""
    b = b if isinstance(b, dict) else {}
    d = d if isinstance(d, dict) else {}
    _NODE[0] = node
    cat = node.apps.catalog if node else {}
    m = re.match(r"^/api/(?:noeuds/(?P<nom>[a-z0-9-]+)/)?(?P<a>redemarrer|eteindre)$", path)
    if m:
        nom = _aff(node, m.group("nom") or (node.name if node else "le nœud"))
        return ("Redémarrage de %s" if m.group("a") == "redemarrer" else "Extinction de %s") % nom
    m = re.match(r"^/api/tour/(redemarrer|eteindre)$", path)
    if m:
        return "Redémarrage de la tour" if m.group(1) == "redemarrer" else "Extinction de la tour"
    m = re.match(r"^/api/appairage/([a-z0-9-]+)/(accepter|refuser)$", path)
    if m:
        if m.group(2) == "accepter" and _nom_sur(b.get("remplace")):
            return "%s accepté : remplace %s" % (m.group(1), _aff(node, b["remplace"]))
        return ("%s accepté dans le labo" if m.group(2) == "accepter" else "Demande de %s refusée") % m.group(1)
    if path == "/api/auth/connexion":
        return "Connexion avec le code PIN"
    if path == "/api/auth/deconnexion":
        return "Appareil verrouillé"
    if path == "/api/auth/pin":
        return "Code PIN modifié"
    if path == "/api/ventilo":
        mode = b.get("mode") if b.get("mode") in ("silence", "equilibre", "performance") else None
        return "Ventilateur : mode %s" % {"silence": "Silence", "equilibre": "Équilibré",
                                          "performance": "Performance"}[mode] if mode else "Réglage du ventilateur"
    if path == "/api/ventilo/test":
        return "Test du ventilateur"
    if path == "/api/musique":                    # 1.0.45 : musique de la tour (aucun texte du client n'est repris)
        a = b.get("action") if isinstance(b.get("action"), str) else None
        if a == "regler" and isinstance(b.get("allumee"), bool):
            return "Musique de la tour : %s" % ("lecture" if b["allumee"] else "pause")
        return {"regler": "Musique de la tour : volume", "suivant": "Musique de la tour : morceau suivant",
                "choisir": "Musique de la tour : morceau choisi",
                "flash": "Musique de la tour : flash info", "playlist": "Musique de la tour : playlist",
                "regler_auto": "Musique de la tour : réglages automatiques"}.get(a, "Musique de la tour")
    if path == "/api/favoris":                    # 1.0.74 : rien du client n'est repris
        return {"epingler": "Favori épinglé", "retirer": "Favori retiré", "ordonner": "Favoris rangés"}.get(
            b.get("action") if isinstance(b.get("action"), str) else None, "Favoris")
    if path == "/api/accueil":
        return "Accueil remis d'origine" if "origine" in b else "Accueil arrangé"
    if path == "/api/apparence":
        return "Thème par défaut de la tour"
    if path == "/api/playlists":
        return {"playlist": "Playlist modifiée" if "id" in b else "Playlist créée", "supprimer": "Playlist supprimée",
                "plage": "Playlists du matin et du soir : réglage"}.get(b.get("action") if isinstance(b.get("action"), str) else None, "Playlists")
    if path == "/api/horloge":                    # 1.0.57 : minuteur et réveil (le nom choisi n'est jamais repris)
        a = b.get("action") if isinstance(b.get("action"), str) else None
        if a == "minuteur" and type(b.get("duree_s")) is int and 0 < b["duree_s"] <= 86400:
            s = b["duree_s"]
            return "Minuteur lancé (%s)" % ("%d min" % (s // 60) if s % 60 == 0 else "%d s" % s if s < 60
                                            else "%d min %02d s" % (s // 60, s % 60))
        if a == "reveil_regler" and isinstance(b.get("heure"), str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", b["heure"]):
            return "Réveil réglé à %s" % b["heure"]
        return {"minuteur": "Minuteur lancé", "minuteur_annuler": "Minuteur annulé", "reveil_regler": "Réveil modifié",
                "reveil_supprimer": "Réveil supprimé", "arreter": "Sonnerie arrêtée",
                "repeter": "Réveil répété dans 9 minutes", "regler": "Minuteur et réveil : réglage",
                "aube_arreter": "Lever de soleil arrêté"}.get(a, "Minuteur et réveil")
    if path == "/api/quotidien":                  # 1.0.63 : rappels (le nom choisi n'est jamais repris)
        a = b.get("action") if isinstance(b.get("action"), str) else None
        if a == "regler":
            return "Rappel modifié" if "id" in b else "Rappel ajouté"
        if a == "anniversaire":                   # 1.0.69
            return "Anniversaire modifié" if "id" in b else "Anniversaire ajouté"
        return {"supprimer": "Rappel supprimé", "fait": "Rappel fait"}.get(a, "Rappels")
    if path == "/api/ecran-vivant":               # 1.0.68 : écran vivant (jamais le texte d'un message)
        return {"message": "Message envoyé à l'écran de la tour", "message_fermer": "Message fermé sur l'écran de la tour",
                "regler": "Écran de la tour : carrousel ou économiseur réglé"}.get(
                    b.get("action") if isinstance(b.get("action"), str) else None, "Écran de la tour")
    if path == "/api/tableau":                    # 1.0.68 : post-it, comptes à rebours, minuteurs favoris (jamais leur texte)
        m = "id" in b
        return {"note": "Post-it modifié" if m else "Post-it ajouté", "note_faite": "Post-it retiré",
                "compte": "Compte à rebours modifié" if m else "Compte à rebours ajouté",
                "compte_supprimer": "Compte à rebours supprimé",
                "favori": "Minuteur favori modifié" if m else "Minuteur favori ajouté",
                "favori_supprimer": "Minuteur favori supprimé"}.get(
                    b.get("action") if isinstance(b.get("action"), str) else None, "Tableau de l'écran")
    a69 = b.get("action") if isinstance(b.get("action"), str) else None
    if path == "/api/courses":                    # 1.0.69 : jamais le nom d'un article
        return {"ajouter": "Liste de courses : article ajouté", "vider_coches": "Liste de courses : articles cochés retirés",
                "supprimer": "Liste de courses : article retiré"}.get(a69, "Liste de courses modifiée")
    if path == "/api/pomodoro":
        return {"demarrer": "Pomodoro démarré", "arreter": "Pomodoro arrêté", "passer": "Pomodoro : phase passée"}.get(a69, "Pomodoro : réglages")
    if path == "/api/ciel":
        return "Alertes météo : réglages" if a69 == "alertes" else "Luminosité de l'écran selon le soleil : réglage"
    if path == "/api/resume-soir":
        return "Résumé du soir : réglages"
    if path == "/api/jeux":                       # 1.0.70 : jamais le message ni le pseudo
        return {"dire": "Message envoyé dans le jeu", "sauver": "Monde Minecraft enregistré par le serveur", "joueurs": "Joueurs Minecraft demandés",
                "heure": "Heure du jeu changée", "meteo": "Météo du jeu changée", "expulser": "Joueur expulsé du serveur Minecraft",
                "liste_ajouter": "Liste blanche : joueur ajouté", "liste_retirer": "Liste blanche : joueur retiré",
                "liste_activer": "Liste blanche allumée" if b.get("actif") is True else "Liste blanche éteinte",
                "monde_archiver": "Archive du monde Minecraft lancée", "regler": "Serveurs de jeu : réglages"}.get(a69, "Serveurs de jeu")
    if path == "/api/routines":                   # 1.0.71 : jamais un nom de routine
        return {"lancer": "Routine lancée", "arreter": "Routine arrêtée", "suspendre": "Automatisations suspendues" if b.get("actif") is True else
                "Automatisations reprises", "routine": "Routine modifiée" if "id" in b else "Routine créée", "routine_supprimer": "Routine supprimée",
                "auto": "Automatisation modifiée" if "id" in b else "Automatisation créée", "auto_supprimer": "Automatisation supprimée",
                "auto_reprendre": "Automatisation relancée", "journal_effacer": "Journal des routines effacé"}.get(a69, "Routines")
    if path == "/api/presence":
        return "Suivi du téléphone : historique effacé" if a69 == "effacer" else "Suivi du téléphone : réglages"
    if path == "/api/scene":                      # 1.0.72 : jamais le texte d'une mission
        return {"regler": "Scène et fun : réglages", "records_effacer": "Records des mini-jeux effacés",
                "echeance": "Mission à échéance modifiée" if "id" in b else "Mission à échéance ajoutée", "echeance_faite": "Mission à échéance cochée"
                if b.get("faite") is True else "Mission à échéance rouverte", "echeance_supprimer": "Mission à échéance supprimée",
                "echeance_lancer": "Mission à échéance confiée aux agents"}.get(a69, "Scène et fun")
    if path == "/api/pieces":                     # 1.0.73 : jamais un nom de pièce, de cible ni d'invité
        return "Pièces de la maison modifiées"
    if path == "/api/sondes":
        return {"cible": "Sonde modifiée" if "id" in b else "Sonde ajoutée", "supprimer": "Sonde retirée"}.get(a69, "Sondes")
    if path == "/api/connexions":
        return {"fermer": "Session fermée à distance", "effacer": "Journal des connexions effacé"}.get(a69, "Connexions")
    if path == "/api/confirmations":
        return "Double confirmation : réglage"
    if path == "/api/codes-invites":
        return {"creer": "Code d'invité créé", "revoquer": "Code d'invité retiré"}.get(a69, "Codes d'invité")
    if path == "/api/configuration":
        return {"exporter": "Configuration exportée", "apercu": "Fichier de configuration lu (aperçu)", "importer": "Configuration importée",
                "annuler": "Import de configuration annulé"}.get(a69, "Configuration")
    if path.startswith("/api/invite/"):
        return {"connexion": "Connexion avec un code d'invité", "deconnexion": "Invité parti"}.get(path[len("/api/invite/"):], {
            "musique": "Invité : musique", "minuteur": "Invité : minuteur lancé", "minuteur_arreter": "Invité : minuteur arrêté",
            "message": "Invité : message à l'écran"}.get(a69, "Invité"))
    if path == "/api/pc-auto":
        return "Archive des photos lancée" if a69 == "photos_lancer" else "Réveil, extinction et sauvegarde du PC : réglages"
    if path == "/api/invites":                    # 1.0.68
        return "Mode Invités quitté" if "quitter" in b else "Mode Invités allumé"
    if path == "/api/wifi-invite":                # 1.0.68 : carte Wi-Fi (jamais le réseau ni le mot de passe)
        return {"montrer": "Carte Wi-Fi invités montrée sur l'écran", "cacher": "Carte Wi-Fi invités cachée",
                "note_vue": "Note sur le Wi-Fi invités lue"}.get(
            b.get("action") if isinstance(b.get("action"), str) else None,
            "Wi-Fi invités effacé" if b.get("ssid") == "" else "Wi-Fi invités enregistré")
    if path == "/api/mode":                       # 1.0.59 : modes en un bouton (liste fermée, rien du client n'est repris)
        m = b.get("mode") if b.get("mode") in ("normal", "nuit", "absent", "cinema", "vacances", "travail") else None
        return {"normal": "Mode normal", "nuit": "Mode Nuit", "absent": "Mode Absent",
                "cinema": "Mode Cinéma", "vacances": "Mode Vacances",
                "travail": "Mode Travail"}.get(m, "Changement de mode")
    if path == "/api/donnees":                    # 1.0.59 : forfait 4G, économie de données
        if isinstance(b.get("eco"), bool):
            return "Économie de données : %s" % ("activée" if b["eco"] else "désactivée")
        return "Données 4G : réglages"
    if path == "/api/raccourcis":                 # 1.0.61 : raccourcis Siri (jamais le jeton, qui est dans la réponse)
        r = d.get("raccourci") if b.get("action") == "creer" else d.get("revoque")
        nom = nettoyer(r.get("nom"), 30) if isinstance(r, dict) and isinstance(r.get("nom"), str) else None
        if b.get("action") == "creer":
            return "Raccourci Siri créé%s" % (" : « %s »" % nom if nom else "")
        if b.get("action") == "revoquer":
            return "Raccourci Siri révoqué%s" % (" : « %s »" % nom if nom else "")
        return "Raccourcis Siri"
    if path == "/api/parler" or path.startswith("/api/raccourci/"):
        return "Parler à la tour" if path == "/api/parler" else "Raccourci Siri"
    if path == "/api/infos":                      # 1.0.49 : flash info (aucun texte du client n'est repris)
        if b.get("action") == "actualiser":
            return "Flash info : titres actualisés"
        if isinstance(b.get("actif"), bool):
            return "Flash info : %s" % ("activé" if b["actif"] else "désactivé")
        return "Flash info : réglages"
    if path == "/api/apps/maj/verifier":
        return "Recherche de mises à jour des apps"
    if path == "/api/apps/maj/tout":
        return "Mise à jour de toutes les apps"
    if path == "/api/apps/maj/selection":         # 1.0.67
        return "Mise à jour d'une sélection d'apps"
    m = re.match(r"^/api/apps/([a-z0-9-]+)/([a-z-]+)$", path)
    if m:
        nom = cat.get(m.group(1), {}).get("nom", m.group(1))
        if m.group(2) in ("limites", "horaire"):  # 1.0.67 : aucune valeur du client n'est reprise
            return ("Limites de %s modifiées%s" if m.group(2) == "limites" else "Horaire de %s modifié%s") % (nom, _noeud(b))
        if m.group(2) == "reglages":
            return "Réglages de %s modifiés%s" % (nom, _noeud(b))
        return "%s de %s%s" % (_VERBES.get(m.group(2), "Action"), nom, _noeud(b))
    m = re.match(r"^/api/stockage/(.+)$", path)
    if m:
        return {"formater/preparer": "Préparation du formatage d'un disque", "miroir/preparer": "Préparation d'un miroir",
                "confirmer": "Formatage confirmé", "remonter": "Disque remonté",
                "partages": "Partage « %s » créé" % (_nom_sur(b.get("nom")) or "?"),
                "partages/supprimer": "Partage « %s » supprimé" % (_nom_sur(b.get("nom")) or "?"),
                "samba/mot-de-passe": "Mot de passe des partages modifié"}.get(m.group(1), "Action sur le stockage")
    m = re.match(r"^/api/wol(?:/([a-z0-9]+)/(reveiller|eteindre|supprimer))?$", path)
    if m:
        if not m.group(1):
            return "Machine « %s » ajoutée au réveil" % (_nom_sur(b.get("nom")) or "?")
        cible = "le PC"
        try:
            t = next((x for x in node.hub.wol.targets() if x.get("id") == m.group(1)), None)
            cible = _nom_sur(t.get("nom")) or cible if t else cible
        except Exception:
            pass
        return {"reveiller": "Réveil de %s", "eteindre": "Extinction de %s",
                "supprimer": "%s retiré du réveil à distance"}[m.group(2)] % cible
    if path == "/api/maj/verifier":
        return "Recherche de mises à jour du système"
    if path == "/api/maj/appliquer":
        return "Mises à jour du système lancées"
    if path == "/api/maj/paquet":
        nom = d.get("nom") if isinstance(d.get("nom"), str) else None
        v = re.search(r"\d+\.\d+\.\d+", nom or "")
        return "Paquet %s installé" % v.group(0) if v else "Paquet YDZ installé"
    if path == "/api/photos":                 # 1.0.60 : jamais le nom d'origine (il n'est même pas transmis)
        return "Photo déjà dans le cadre" if d.get("deja") is True else "Photo ajoutée au cadre"
    if path == "/api/photos/supprimer":
        return "Toutes les photos du cadre retirées" if b.get("tout") is True else "Photo retirée du cadre"
    if path == "/api/photos/albums":          # 1.0.65 : jamais le nom de l'album (un prénom, un lieu : c'est privé)
        return "Album du cadre créé" if "creer" in b else "Album du cadre supprimé" if b.get("supprimer") is True \
            else "Album du cadre modifié"
    if path.startswith("/api/sante/"):        # 1.0.66 : santé du Pi
        return {"diagnostic": "Diagnostic lancé", "essai-ecriture": "Essai de vitesse d'écriture",
                "paquets": "Compte des mises à jour du système",
                "integrite/accepter": "Fichiers modifiés acceptés (« J'ai fait ce changement »)"}.get(path[len("/api/sante/"):], "Santé du Pi") + _noeud(b)
    if path == "/api/maj/ydz/verifier":
        return "Recherche de mises à jour de YDZ OS"
    if path == "/api/maj/ydz/installer":
        vs = [x for x in (d.get("versions") or []) if isinstance(x, str) and re.match(r"^\d+\.\d+\.\d+$", x)] \
            if isinstance(d.get("versions"), list) else []
        return "Installation de YDZ OS %s lancée" % ", ".join(vs[:5]) if vs else "Installation des mises à jour de YDZ OS"
    if path == "/api/maj/reglages":
        if b.get("auto_nuit") is True:
            return "Mises à jour de YDZ OS : installation automatique la nuit activée"
        if b.get("auto_nuit") is False:
            return "Mises à jour de YDZ OS : installation automatique la nuit coupée"
        return "Réglages des mises à jour"
    if path == "/api/maj/annuler":
        v = d.get("version_avant") if isinstance(d.get("version_avant"), str) else None
        return "Annulation de paquet%s" % (" (retour à %s)" % v if v and re.match(r"^[\d.]{1,12}$", v) else "")
    if path == "/api/ecran":
        return "Réglages de l'écran"
    if path == "/api/affichage/test-veille":
        return "Test de mise en veille de l'écran (10 s)"
    if path == "/api/affichage":
        return "Réglages de l'écran d'affichage"
    if path.startswith("/api/appareils/"):
        return "Appareil oublié" if b.get("oublier") is True else "Appareil renommé"
    if path == "/api/reseau/debit":
        return "Test de débit lancé"
    if path == "/api/sauvegarde":
        return "Réglages de la sauvegarde"
    if path == "/api/sauvegarde/lancer":
        return "Sauvegarde lancée"
    if path == "/api/sauvegarde/preparer-pc":
        return "Nouveau mot de passe de sauvegarde" if b.get("nouveau_mot_de_passe") is True \
            else "Script « Préparer le PC » affiché"
    if path == "/api/notifications":
        return "Réglages des notifications"
    if path == "/api/notifications/test":
        return "Notification de test"
    if path == "/api/badges":
        return "Réglages des badges"
    if path == "/api/acces":
        if b.get("https") is True:
            return "Adresses HTTPS activées"
        if b.get("https") is False:
            return "Adresses HTTPS désactivées"
        return "Accès à distance réappliqué"
    # 1.0.13 : réglages généraux (jamais le mot de passe Wi-Fi : seul le nom du réseau est lu)
    if path == "/api/wifi/connecter":
        ssid = d.get("ssid") if isinstance(d.get("ssid"), str) else None
        return "Changement de réseau Wi-Fi%s" % (" vers « %s »" % nettoyer(ssid, 40) if ssid else "")
    if path == "/api/wifi/oublier":
        return "Réseau Wi-Fi oublié"
    if path == "/api/wifi/radio":
        return "Wi-Fi %s" % ("allumé" if b.get("actif") is True else "coupé")
    if path == "/api/wifi/scan":
        return "Recherche de réseaux Wi-Fi"
    if path == "/api/terminal/relancer":          # 1.0.53
        return "Terminal relancé" if d.get("relance_ok") is True else "Relance du terminal"
    if path == "/api/terminal/installer":
        return "Installation du terminal lancée"
    if path == "/api/bluetooth":
        return "Bluetooth %s" % ("allumé" if b.get("actif") is True else "coupé")
    if path == "/api/bluetooth/scan":
        return "Recherche d'appareils Bluetooth"
    if path == "/api/bluetooth/appareil":
        a = {"appairer": "Appairage", "connecter": "Connexion", "deconnecter": "Déconnexion",
             "oublier": "Oubli"}.get(b.get("action"), "Action")
        return "Bluetooth : %s d'un appareil" % a.lower()
    if path == "/api/bluetooth/pin":
        return "Bluetooth : code d'appairage saisi"
    if path == "/api/general/nom":
        if b.get("hote"):
            return "Nom réseau du Pi changé : %s" % (_nom_sur(b.get("hote")) or "?")
        return "Noms du labo modifiés"
    if path == "/api/general/heure":
        f = b.get("fuseau") if isinstance(b.get("fuseau"), str) and re.match(r"^[A-Za-z_/+-]{1,40}$", b["fuseau"]) else None
        return "Fuseau horaire : %s" % f if f else "Fuseau horaire modifié"
    if path == "/api/general/son":
        return "Réglages du son"
    if path == "/api/agents":                     # 1.0.48 : aucun texte du client n'est repris
        a = b.get("action") if isinstance(b.get("action"), str) else None
        return {"mission": "Mission d'équipe confiée aux agents", "mission_annuler": "Mission d'équipe annulée",
                "mission_effacer": "Mission d'équipe effacée",
                # 1.0.56
                "programme_regler": "Mission programmée enregistrée", "programme_supprimer": "Mission programmée supprimée",
                "memoire_effacer": "Mémoire des agents effacée", "memoire_regler": "Réglage de la mémoire des agents",
                "apparence": "Apparence d'un agent",                       # 1.0.72
                }.get(a, "Action agents")
    return "Action %s" % path[len("/api/"):][:60]


def origine(ctx):
    """(origine, qui) : écran du Pi, réseau local (IP), Tailscale (compte ou IP du tailnet).
    1.0.61 : un appel de raccourci Siri est dit comme tel, avec le nom (nettoyé) du raccourci, jamais son jeton."""
    ctx = ctx or {}
    if isinstance(ctx.get("raccourci_nom"), str):
        o, qui = origine({k: v for k, v in ctx.items() if k not in ("raccourci_nom", "local")})
        return o, "Raccourci « %s » · %s" % (nettoyer(ctx["raccourci_nom"], 30), qui)
    if ctx.get("local"):
        return "ecran", "Écran du Pi"
    client = str(ctx.get("client") or "?")[:45]
    if ctx.get("tailscale_login"):
        # 1.0.49 (G1-10) : le compte annoncé par le relais n'est pas vérifié par YDZ (en-tête) : dit comme tel
        return "tailscale", "%s (non vérifié, %s)" % (str(ctx["tailscale_login"])[:64], client)
    if ctx.get("tailscale"):
        return "tailscale", client
    return "reseau", client


class Activite:
    def __init__(self, sys, chemin=FICHIER):
        self.sys, self.chemin = sys, chemin
        self.lock = threading.Lock()
        self.lignes = deque(maxlen=GARDER)
        self.n_fichier = 0
        self.agreges = {}              # 1.0.49 : (origine, qui, sorte) -> {"e": ligne, "minute", "base"}
        self.n_agregees = 0            # lignes agrégées en mémoire (recompté quand le plafond semble atteint)
        self.budget = [None, 0]        # [minute, lignes ajoutées au fichier pendant cette minute]
        self.non_ecrites = 0
        for l in (sys.read(chemin, "") or "").splitlines():
            try:
                e = json.loads(l)
            except ValueError:
                continue
            if isinstance(e, dict) and isinstance(e.get("t"), (int, float)):
                self.lignes.append(e)
                self.n_fichier += 1

    # --- écriture ------------------------------------------------------------------------------------
    def ajouter(self, e):
        e = {k: v for k, v in e.items() if v is not None}
        if effacable():
            e["m"] = 1
        with self.lock:
            self._vider(int(self.sys.now()) // 60)
            self.lignes.append(e)
            self._ecrire(e)
        return e

    def _ecrire(self, e):
        """Ajout au fichier, dans la limite de ECRITURES_MIN lignes par minute (appelé sous self.lock)."""
        minute = int(self.sys.now()) // 60
        if self.budget[0] != minute:
            self.budget = [minute, 0]
            if self.non_ecrites:
                n, self.non_ecrites = self.non_ecrites, 0
                self._ecrire({"t": int(self.sys.now()), "type": "auto", "origine": "auto", "qui": "YDZ", "ok": False,
                              "texte": "%d ligne%s du journal gardée%s en mémoire seulement (trop d'activité)"
                                       % (n, "s" if n > 1 else "", "s" if n > 1 else "")})
        if self.budget[1] >= ECRITURES_MIN:
            self.non_ecrites += 1
            return False
        self.budget[1] += 1
        try:
            self.sys.append(self.chemin, json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
            self.n_fichier += 1
            if self.n_fichier > GARDER + MARGE:          # rotation : on garde les 2000 dernières lignes
                self.sys.write(self.chemin, "".join(json.dumps(x, ensure_ascii=False, separators=(",", ":"))
                                                    + "\n" for x in self.lignes), mode=0o640)
                self.n_fichier = len(self.lignes)
        except Exception:
            pass                                         # un journal en panne ne bloque jamais une action
        return True

    # --- refus agrégés (1.0.49, G1-08) ---------------------------------------------------------------
    def _vider(self, minute):
        """Écrit sur le disque les lignes agrégées dont la minute est finie (sous self.lock)."""
        for k in [k for k, a in self.agreges.items() if a["minute"] < minute]:
            self._ecrire(self.agreges.pop(k)["e"])

    def vider(self):
        """Appelé par la boucle du hub : les lignes agrégées d'une minute finie partent sur le disque."""
        with self.lock:
            self._vider(int(self.sys.now()) // 60)

    def refus(self, sorte, texte, path, o, qui, err):
        """Un refus anonyme (code faux, trop d'essais) : compté dans la ligne de ce client pour cette minute."""
        t = int(self.sys.now())
        minute = t // 60
        with self.lock:
            self._vider(minute)
            cle = (o, qui, sorte)
            if cle not in self.agreges and sum(1 for a in self.agreges.values() if a["minute"] == minute) >= MAX_CLES_MIN:
                qui = "plusieurs adresses"
                cle = (o, qui, sorte)
            a = self.agreges.get(cle)
            if a:
                a["e"]["n"] += 1
                a["e"]["texte"] = "%s (%d fois)" % (a["base"], a["e"]["n"])
                return a["e"]
            self.n_agregees += 1
            if self.n_agregees > MAX_AGREGEES:           # recompte exact, puis la plus ancienne laisse sa place
                self.n_agregees = sum(1 for x in self.lignes if x.get("agrege")) + 1
                if self.n_agregees > MAX_AGREGEES:
                    vieille = next(x for x in self.lignes if x.get("agrege"))
                    self.lignes.remove(vieille)
                    self.n_agregees -= 1
            e = {"t": t, "type": "action", "texte": texte, "route": path[:80], "origine": o, "qui": qui,
                 "ok": False, "erreur": err, "n": 1, "agrege": True}
            self.lignes.append(e)
            self.agreges[cle] = {"e": e, "minute": minute, "base": texte}
            return e

    def action(self, node, path, body, ctx, code, data):
        """Appelé par Node.dispatch après chaque POST."""
        if IGNOREES.match(path) or (ctx or {}).get("client") == "interne" or (ctx or {}).get("sig") \
                or (ctx or {}).get("pas_de_journal"):
            return None
        # 1.0.45 : l'écran de la tour redit ce qu'il joue (toutes les 20 s au plus) : ce n'est pas une action
        if path == "/api/musique" and isinstance(body, dict) and body.get("action") == "rapport":
            return None
        err = None
        if code >= 400:
            c = (data or {}).get("code") if isinstance(data, dict) else None
            if c in ("pin_requis", "pin_non_defini"):
                return None                                  # l'interface redemande le code puis rejoue
            err = nettoyer((data or {}).get("erreur") if isinstance(data, dict) else "Erreur")
            if code == 429 or path == "/api/invite/connexion" or (path == "/api/auth/connexion" and not (ctx or {}).get("local")):
                o, qui = origine(ctx)
                if code == 429:
                    return self.refus("429", "Trop d'essais : demande refusée", path, o, qui, err)
                return self.refus("pin", "Code PIN refusé", path, o, qui, err)
        try:
            texte = libelle(node, path, body, data)
        except Exception:
            texte = "Action %s" % path
        # 1.0.61 : libellé fixe posé par la route (raccourci Siri, « Parler à la tour ») : jamais le texte dicté
        if isinstance((ctx or {}).get("journal_libelle"), str):
            texte = nettoyer(ctx["journal_libelle"], 120)
        o, qui = origine(ctx)
        return self.ajouter({"t": int(self.sys.now()), "type": "action", "texte": texte, "route": path[:80],
                             "origine": o, "qui": qui, "ok": code < 400, "erreur": err})

    def auto(self, texte, ok=True, categorie=None, niveau=None):
        return self.ajouter({"t": int(self.sys.now()), "type": "auto", "texte": nettoyer(texte, 200),
                             "origine": "auto", "qui": "YDZ", "ok": bool(ok), "categorie": categorie,
                             "niveau": niveau})

    def relayer(self, a):
        """Relais de Hub.alerte : chaque alerte devient une ligne « automatique »."""
        if a.get("type") == "test":
            return
        # un nouvel appareil est signalé en « warn » mais n'est pas une erreur ; le reste des warn/crit, si
        ok = a.get("niveau") in ("ok", "info") or a.get("type") == "nouvel_appareil"
        self.auto(a.get("texte"), ok=ok, categorie=a.get("type"),
                  niveau=a.get("niveau"))

    # --- lecture -------------------------------------------------------------------------------------
    def liste(self, limite=200, filtre="tout"):
        with self.lock:
            l = list(self.lignes)
        if filtre == "actions":
            l = [e for e in l if e.get("type") == "action"]
        elif filtre == "auto":
            l = [e for e in l if e.get("type") == "auto"]
        elif filtre == "erreurs":
            l = [e for e in l if not e.get("ok")]
        return [{k: v for k, v in e.items() if k != "m"} for e in l[::-1][:limite]]

    def oublier(self, avant=None):
        """1.0.71 (B71-01) : retire les lignes marquées (core.avec_marque), toutes ou celles d'avant l'instant `avant`, sur le disque aussi."""
        with self.lock:
            l = [e for e in self.lignes if not e.get("m") or avant is not None and e["t"] >= avant]
            if len(l) == len(self.lignes):
                return
            self.lignes.clear()
            self.lignes.extend(l)
            try:
                self.sys.write(self.chemin, "".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in l), mode=0o640)
                self.n_fichier = len(l)
            except Exception:                                # noqa: BLE001
                pass

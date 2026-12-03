"""Agents assistants (1.0.19) : une petite équipe de « mini-Claude » à qui Justin confie une tâche.

Deux parties, et la SÉCURITÉ est la règle n°1 :

  * le « cerveau » d'un agent est un modèle de langage, local par défaut (app Ollama, API sur
    127.0.0.1:11434), ou en ligne au choix (une base d'API + une clé que Justin saisit dans Réglages,
    rangée comme un secret). Un modèle de langage ne peut JAMAIS lancer de commande, écrire un fichier,
    installer ou supprimer quoi que ce soit : pour s'appuyer sur des faits, il ne dispose que d'une
    liste fermée de « capacités » EN LECTURE SEULE (état de la tour, alertes, apps, réseau, journal,
    agenda) exécutées ici, une par une, après vérification du nom dans la liste blanche. Toute demande
    d'un outil inconnu ou dangereux est refusée (jamais exécutée) ;

  * le « Canal Claude » (Partie C) reçoit, via un sujet ntfy secret, les événements signés que l'appli
    Claude publie quand elle fait tourner des agents pour Justin. Le transport public (ntfy.sh) est
    traité comme hostile : chaque événement doit porter une signature HMAC valide (clé partagée), sinon
    il est jeté. Ce canal sert UNIQUEMENT à animer des personnages à l'écran : rien de ce qu'il reçoit
    n'est exécuté ; les textes sont échappés, bornés, débarrassés des caractères de contrôle, et le
    nombre d'agents distants est plafonné.

Rien ne part sur le réseau en simulation ni dans les tests (le fil ntfy et les appels au modèle ne
tournent que sur le vrai système).

1.0.47 : le modèle local se télécharge depuis l'interface (ModeleLocal : progression, reprise après coupure). Le nom
téléchargé est toujours celui des réglages du cerveau, et on ne parle qu'à OLLAMA_URL (bouclage IPv4).
"""
import sys
import hashlib
import hmac
import json
import re
import secrets
import socket
import threading
import time

from urllib.parse import urlsplit

from .core import ApiError
from .agenda import hote_public

MASQUE = "••••••"
NTFY_SERVEUR = "https://ntfy.sh"
OLLAMA_URL = "http://127.0.0.1:11434"

# Bornes d'une tâche (un agent ne doit jamais tourner sans fin ni gonfler la mémoire).
MAX_AGENTS = 6                 # agents de l'équipe
MAX_ITER = 4                   # tours de modèle au plus : jusqu'à 3 consultations, puis la réponse
TACHE_TIMEOUT = 240            # secondes au total pour une tâche (1.0.46 : un petit modèle local écrit lentement)
MODELE_TIMEOUT = 120           # secondes pour UNE réponse du modèle
PROMPT_MAX = 4000              # caractères envoyés au modèle (la tâche de Justin)
SORTIE_MODELE_MAX = 2000       # caractères gardés d'une réponse du modèle
CAPACITE_MAX = 1800            # caractères gardés d'une capacité (contexte au modèle)
RESULTAT_MAX = 1200            # caractères du résultat montré à Justin
JETONS_MAX = 512               # jetons de réponse demandés au modèle (num_predict)

# Canal Claude (Partie C).
CANAL_MAX_AGENTS = 8           # agents distants affichés au plus
CANAL_FENETRE = 300            # un événement plus vieux que 5 min est ignoré (anti-rejeu)
CANAL_TTL = 120               # un agent distant disparaît 2 min après son dernier signe de vie
RE_SUJET = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
RE_SERVEUR = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?/?$")
RE_COULEUR = re.compile(r"#[0-9A-Fa-f]{6}")      # toujours avec fullmatch (voir couleur_valide)

# Nettoyage de texte : pas de balisage, pas de caractère de contrôle, de marque invisible ni de réécriture bidi.
# 1.0.40 : la classe est construite à partir des NUMÉROS des caractères (plus aucun caractère invisible dans ce
# fichier) et couvre aussi les demi-codets UTF-16 isolés (U+D800 à U+DFFF). json.loads les accepte dans une requête
# (écrits sous leur forme échappée), mais ils ne s'écrivent pas en UTF-8 : un seul, dans un nom d'agent, empêchait
# d'enregistrer l'état et de répondre à /api/etat jusqu'au redémarrage du service.
REMPLACE = str.maketrans({"<": "‹", ">": "›", '"': "”", "`": "ˋ", "\\": "/"})
INTERDITS = ((0x00, 0x1F), (0x7F, 0x9F), (0xAD, 0xAD), (0x061C, 0x061C), (0x115F, 0x1160), (0x200B, 0x200F),
             (0x2028, 0x202E), (0x2060, 0x2069), (0x3164, 0x3164), (0xD800, 0xDFFF), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0),
             (0xE0000, 0xE007F))
RE_CTRL = re.compile("[" + "".join("%s-%s" % (re.escape(chr(de)), re.escape(chr(a))) for de, a in INTERDITS) + "]")

ETATS = ("en_attente", "travaille", "besoin_aide", "erreur", "termine")
PALETTE = ["#E5484D", "#E8A33D", "#7FBF8E", "#5AA9E6", "#B57BE0", "#4FC3C7"]
ACCESSOIRES = ("aucun", "lunettes", "casquette", "casque")
# 1.0.40 : les agents sont joués à l'écran par l'un des 24 personnages dessinés (planche ui/img/bureaux/agents.png).
# « perso.sprite » = son numéro dans la planche : un entier de 0 à 23, rien d'autre n'est accepté. Le n° 20
# (« Chapeau ») est celui du patron — Claude — à l'écran : il est réservé, aucun agent ne peut le prendre.
# Ces trois valeurs doivent rester celles de l'interface (PERSOS, PAR_DEFAUT et PATRON.sprite dans ui/js/bureaux.js).
NB_PERSONNAGES = 24
PERSONNAGE_PATRON = 20
PERSONNAGES_DEFAUT = (11, 0, 15, 6, 17, 21)     # un personnage distinct par bureau, tant que rien n'est choisi


def couleur_valide(v):
    return isinstance(v, str) and RE_COULEUR.fullmatch(v) is not None


def personnage_valide(n):
    """Un numéro de personnage qu'un agent peut porter : un entier (pas un booléen) de 0 à 23, sauf celui du patron."""
    return isinstance(n, int) and not isinstance(n, bool) and 0 <= n < NB_PERSONNAGES and n != PERSONNAGE_PATRON


def personnage_libre(pris, rang):
    """Un personnage que personne n'a encore : celui du rang d'abord (celui que l'écran montrait déjà), puis les
    autres. Jamais celui du patron. S'ils sont tous pris (impossible avec 6 agents), celui du rang."""
    rang = rang % len(PERSONNAGES_DEFAUT) if isinstance(rang, int) and not isinstance(rang, bool) else 0
    for n in (PERSONNAGES_DEFAUT[rang],) + PERSONNAGES_DEFAUT + tuple(range(NB_PERSONNAGES)):
        if n not in pris and n != PERSONNAGE_PATRON:
            return n
    return PERSONNAGES_DEFAUT[rang]


def _sprite(agent):
    perso = agent.get("perso") if isinstance(agent, dict) else None
    n = perso.get("sprite") if isinstance(perso, dict) else None
    return n if personnage_valide(n) else None


def nettoyer(texte, maxlen=200):
    """Chaîne sûre à afficher : bornée, sans caractère de contrôle ni de balisage."""
    if not isinstance(texte, str):
        return ""
    return RE_CTRL.sub("", texte[:maxlen]).translate(REMPLACE).strip()


def nettoyer_lignes(texte, maxlen=200):
    """Comme nettoyer, mais garde les retours à la ligne (1.0.46). Le texte échangé avec le modèle en a besoin :
    sans eux, « Je regarde.\\nOUTIL: noeuds » devenait « Je regarde.OUTIL: noeuds » (demande non reconnue, prise pour
    la réponse), et les listes rendues par les capacités arrivaient collées. Chaque ligne passe par nettoyer ; les
    lignes vides sont retirées ; une tabulation vaut une espace."""
    if not isinstance(texte, str):
        return ""
    lignes = texte[:maxlen].replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ").split("\n")
    return "\n".join(l for l in (nettoyer(x, maxlen) for x in lignes) if l)


def sujet_aleatoire():
    return "ydz-claude-" + "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(14))


def cle_aleatoire():
    return secrets.token_urlsafe(32)


# =====================================================================================================
# Capacités : la liste BLANCHE, en LECTURE SEULE, des faits sur lesquels un agent peut s'appuyer.
# Chaque fonction prend le hub et rend un court texte. Aucune n'écrit, n'installe ni ne lance de commande.
# =====================================================================================================
def _cap_tour(hub):
    own = hub.node.status()
    d = own.get("disques") or []
    sys_disk = next((x for x in d if x.get("point") == "/"), d[0] if d else {})
    return ("État de la tour « %s » (nœud principal %s) :\n"
            "- processeur : %s %%\n- température : %s °C\n- mémoire : %s %% utilisée\n- disque système : %s %% utilisé\n"
            "- allumée depuis : %s heures" % (
                nettoyer(hub.noms.labo(), 40),
                nettoyer(own.get("nom", "forge"), 30),
                round(own.get("cpu") or 0), round(own.get("temp") or 0),
                round((own.get("ram") or {}).get("pct") or 0), round(sys_disk.get("pct") or 0),
                round((own.get("uptime") or 0) / 3600)))


def _cap_noeuds(hub):
    nodes = hub.nodes(hub.node.status())
    lignes = []
    for n in nodes:
        if not n.get("connu"):
            continue
        lignes.append("- %s : %s, %s °C, cpu %s %%" % (
            nettoyer(n.get("nom_affiche") or n.get("nom"), 30),
            "en ligne" if n.get("en_ligne") else "hors ligne",
            round(n.get("temp") or 0), round(n.get("cpu") or 0)))
    return "Nœuds du labo :\n" + "\n".join(lignes[:16])


def _cap_alertes(hub):
    snap = hub.snapshot(hub.node.status())
    al = snap.get("tour", {}).get("alertes") or []
    recentes = list(getattr(hub.notifs, "recentes", []))[::-1][:8]
    out = ["État général : %s." % {"ok": "tout va bien", "warn": "à surveiller", "crit": "attention requise"}.get(
        snap.get("tour", {}).get("etat"), "inconnu")]
    if al:
        out.append("Alertes en cours :")
        out += ["- " + nettoyer(a.get("texte"), 160) for a in al[:8]]
    if recentes:
        out.append("Dernières notifications :")
        out += ["- " + nettoyer(a.get("texte"), 160) for a in recentes]
    if len(out) == 1:
        out.append("Aucune alerte.")
    return "\n".join(out)


def _cap_apps(hub):
    nodes = hub.nodes(hub.node.status())
    lignes = []
    for n in nodes:
        if not n.get("en_ligne"):
            continue
        for a in n.get("apps", []):
            app = hub.node.apps.catalog.get(a.get("id"), {})
            lignes.append("- %s sur %s : %s" % (nettoyer(app.get("nom", a.get("id")), 40),
                                                nettoyer(n.get("nom"), 20), a.get("etat", "?")))
    return ("Applications installées :\n" + "\n".join(lignes[:40])) if lignes else "Aucune application installée."


def _cap_reseau(hub):
    r = hub.reseau_maison()
    debit = (r.get("debit") or {}).get("dernier") or {}
    wifi = r.get("wifi") or {}
    out = ["Réseau de la maison : %s appareils en ligne." % (r.get("appareils") or 0)]
    if debit:
        out.append("Dernier test de débit : réception %s Mbit/s, envoi %s Mbit/s, latence %s ms." % (
            round(debit.get("down_mbps") or 0), round(debit.get("up_mbps") or 0), round(debit.get("ping_ms") or 0)))
    if wifi.get("signal_dbm") is not None:
        out.append("Wi-Fi du Pi : %s dBm (%s %%)." % (wifi.get("signal_dbm"), wifi.get("qualite_pct")))
    elif wifi.get("filaire"):
        out.append("Le Pi est relié par câble Ethernet.")
    return "\n".join(out)


def _cap_journal(hub):
    try:
        entrees = hub.activite.liste(12, "tout")
    except Exception:
        entrees = []
    if not entrees:
        return "Journal d'activité vide."
    return "Dernières actions de la tour :\n" + "\n".join(
        "- " + nettoyer(e.get("texte"), 160) for e in entrees[:12])


def _cap_maj(hub):
    """1.0.46 : ce que la tour sait déjà des mises à jour (YDZ OS et apps). Lecture de l'état en mémoire : aucune
    vérification n'est lancée, rien n'est téléchargé ni installé."""
    out = []
    try:
        st = hub.majydz.status()
    except Exception:
        st = None
    if st:
        out.append("YDZ OS installé : version %s." % nettoyer(st.get("version_installee"), 20))
        dispo = [nettoyer(d.get("version"), 20) for d in (st.get("disponibles") or [])[:8] if d.get("version")]
        if st.get("en_cours"):
            out.append("Une mise à jour de YDZ OS est en cours d'installation.")
        elif dispo:
            out.append("Mise à jour de YDZ OS disponible : %s (à installer dans Réglages > Mises à jour)." % ", ".join(dispo))
        else:
            out.append("YDZ OS est à jour.")
        if st.get("erreur"):
            out.append("La dernière vérification a échoué : %s" % nettoyer(st.get("erreur"), 120))
        out.append("Installation automatique la nuit : %s." % ("activée" if st.get("auto_nuit") else "désactivée"))
    try:
        apps = hub.maj_apps(hub.nodes(hub.node.status()))
    except Exception:
        apps = None
    if apps:
        out.append("Apps avec une nouvelle version :")
        out += ["- %s sur %s" % (nettoyer(a.get("nom"), 40), nettoyer(a.get("noeud"), 20)) for a in apps[:20]]
    elif apps is not None:
        out.append("Aucune app n'a de nouvelle version connue.")
    return "\n".join(out) or "État des mises à jour indisponible."


def _cap_agenda(hub):
    try:
        ag = hub.agenda.status()
    except Exception:
        ag = None
    if not ag or not ag.get("actif"):
        return "Aucun calendrier relié."
    auj = ag.get("aujourdhui") or []
    if not auj:
        return "Rien de prévu aujourd'hui."
    return "Rendez-vous d'aujourd'hui :\n" + "\n".join(
        "- %s %s" % (nettoyer(e.get("heure", "journée"), 10), nettoyer(e.get("titre"), 80)) for e in auj[:8])


# name -> (libellé pour Justin et le modèle, fonction LECTURE SEULE)
CAPACITES = {
    "etat_tour": ("état actuel de la tour (processeur, température, disque)", _cap_tour),
    "noeuds": ("liste des nœuds du labo et leur état", _cap_noeuds),
    "alertes": ("alertes et notifications récentes", _cap_alertes),
    "apps": ("applications installées et leur état", _cap_apps),
    "reseau": ("réseau de la maison et dernier test de débit", _cap_reseau),
    "journal": ("dernières actions enregistrées", _cap_journal),
    "agenda": ("rendez-vous du jour", _cap_agenda),
    "mises_a_jour": ("mises à jour de YDZ OS et des apps", _cap_maj),
}


def liste_capacites():
    return [{"id": k, "nom": v[0]} for k, v in CAPACITES.items()]


# Jeton que le modèle écrit pour demander une capacité : « OUTIL: <nom> ». Le reste est la réponse.
# 1.0.46 : tolère la mise en forme des petits modèles (« **OUTIL:** noeuds », « - OUTIL : noeuds »). Le nom reste
# vérifié contre la liste blanche avant toute exécution.
RE_OUTIL = re.compile(r"(?:^|\n)[\s*_ˋ«”-]*OUTIL\s*[*_]*\s*[:=]\s*[*_ˋ«”\s]*([A-Za-z0-9_]{1,40})", re.IGNORECASE)
RE_AIDE = re.compile(r"(?:^|\n)\s*AIDE\s*[:=]\s*(.*)", re.IGNORECASE)


def analyser_reponse(texte):
    """Lit une réponse du modèle. Rend l'un de :
       {"type": "outil", "nom": <demandé>}  — le modèle veut une capacité (le nom est vérifié ensuite) ;
       {"type": "aide", "texte": ...}       — le modèle a besoin d'une décision humaine ;
       {"type": "final", "texte": ...}      — réponse finale.
    Rien ici n'exécute quoi que ce soit : on ne fait que classer un texte."""
    t = texte or ""
    m = RE_OUTIL.search(t)
    if m:
        return {"type": "outil", "nom": m.group(1).strip().lower()}
    a = RE_AIDE.search(t)
    if a:
        return {"type": "aide", "texte": nettoyer(a.group(1), 400) or "L'agent a besoin d'une décision."}
    return {"type": "final", "texte": nettoyer_lignes(t, RESULTAT_MAX)}


def sans_outil(texte):
    """Ce que le modèle a écrit en dehors de ses lignes « OUTIL: … » (1.0.46) : sert de réponse quand il redemande
    une capacité alors qu'on lui a demandé de conclure. Texte nettoyé, vide s'il n'a rien écrit d'utile."""
    lignes = [l for l in (texte or "").split("\n") if not RE_OUTIL.match("\n" + l)]
    t = nettoyer_lignes("\n".join(lignes), RESULTAT_MAX)
    return t if len(t) >= 20 else ""


SYSTEME = (
    "Tu es un petit agent assistant du système domestique YDZ OS de Justin. Réponds en français, bref et "
    "concret. Tu ne peux RIEN modifier : tu n'exécutes aucune commande, tu n'installes rien, tu n'écris aucun "
    "fichier. Pour t'appuyer sur des faits réels, tu peux demander UNE capacité en lecture seule parmi :\n%s\n"
    "Pour l'utiliser, écris une ligne « OUTIL: <nom> » (et rien d'autre). Tu recevras le résultat puis tu "
    "pourras en demander un autre ou répondre. Quand tu as la réponse, donne-la directement, en cinq phrases au "
    "plus. Ne demande jamais deux fois la même capacité. Si la demande est un simple essai ou une salutation, "
    "réponds tout de suite, sans capacité. C'est toi qui consultes et qui réponds : personne d'autre ne vérifiera "
    "à ta place, ne renvoie pas la question à Justin ni à quelqu'un d'autre quand une capacité peut y répondre.\n"
    "Exemple. Justin : « Est-ce que tout va bien sur la tour ? » Toi : « OUTIL: etat_tour ». Tu reçois les chiffres. "
    "Toi : une phrase qui dit si tout va bien, avec les chiffres reçus. Ne donne jamais un chiffre que tu n'as pas "
    "reçu.\n"
    "Seulement si aucune capacité ne peut répondre, ou qu'une décision humaine est nécessaire, écris "
    "« AIDE: <ce qu'il faut décider> »."
)
# 1.0.46 : ajouté au dernier résultat transmis, pour que le modèle conclue au lieu de consulter encore.
CONCLURE = ("C'est ta dernière consultation. Réponds maintenant à Justin avec ce que tu as lu, en français, en cinq "
            "phrases au plus, sans écrire « OUTIL ».")
REPONSE_VIDE = "Ta réponse était vide. Réponds à la demande de Justin en une à cinq phrases."
# 1.0.46 : le modèle demande de l'aide sans avoir rien regardé : on le renvoie une fois vers ses capacités.
REGARDE_DABORD = ("Tu n'as encore rien consulté. Regarde d'abord par toi-même : écris « OUTIL: etat_tour » (ou une "
                  "autre capacité de la liste), puis réponds à Justin. N'écris « AIDE » que si aucune capacité ne "
                  "peut répondre.")
DEJA_LU = "Tu as déjà reçu le résultat de « %s » plus haut : ne le redemande pas."


def invite_systeme():
    return SYSTEME % "\n".join("- %s : %s" % (k, v[0]) for k, v in CAPACITES.items())


# =====================================================================================================
# Cerveau : le client du modèle de langage (local Ollama, ou en ligne au choix). Réseau sur le vrai système.
# =====================================================================================================
class Cerveau:
    def __init__(self, agents):
        self.agents = agents
        self.sys = agents.sys
        self.reel = type(self.sys).__name__ == "System"

    def interroger(self, messages, reglages):
        """Un aller-retour avec le modèle. Rend le texte de la réponse, ou lève ApiError si injoignable.
        `messages` : liste [{role, content}]. Borné (num_predict, timeout)."""
        if reglages.get("mode") == "online" and reglages.get("online_actif"):
            return self._online(messages, reglages)
        return self._ollama(messages, reglages)

    def _ollama(self, messages, reglages):
        url = OLLAMA_URL + "/api/chat"
        corps = {"model": reglages.get("modele") or "llama3.2:3b", "messages": messages, "stream": False,
                 "options": {"num_predict": JETONS_MAX, "temperature": 0.4}}
        code, d = self.sys.http("POST", url, corps, {"Content-Type": "application/json"}, timeout=MODELE_TIMEOUT)
        if code == 0:
            raise ApiError(503, "Ollama ne répond pas sur ce nœud, ou met trop de temps à répondre. Vérifie que l'app "
                                "Ollama est démarrée (Apps), ou bascule sur une API en ligne dans Réglages.",
                           "ollama_absent")
        if code == 404:
            # 1.0.46 : Ollama tourne dans un conteneur ; « ollama pull » tout seul ne marche pas sur la tour.
            modele = reglages.get("modele") or "llama3.2:3b"
            # 1.0.47 : un bouton le télécharge, avec la progression (la commande marche toujours).
            raise ApiError(409, "Le modèle « %s » n'est pas encore téléchargé. Télécharge-le depuis la page Agents "
                                "(bouton « Télécharger le modèle »), ou dans le terminal de la tour : "
                                "sudo docker exec ydz-ollama-ollama-1 ollama pull %s" % (modele, modele),
                           "modele_absent")
        if code >= 400 or not isinstance(d, dict):
            raise ApiError(502, "Le modèle local a renvoyé une erreur (code %d)." % code, "modele")
        return nettoyer_lignes((d.get("message") or {}).get("content") or "", SORTIE_MODELE_MAX)

    def _online(self, messages, reglages):
        base = (reglages.get("online_base") or "").rstrip("/")
        cle = reglages.get("online_cle") or ""
        if not base or not cle:
            raise ApiError(400, "Renseigne l'adresse de l'API et la clé dans Réglages.", "api_incomplete")
        # A-19-01 : on revérifie l'hôte juste avant l'envoi (contre un re-pointage DNS entre
        # l'enregistrement et l'appel), pour ne jamais envoyer la clé « Bearer » vers une adresse interne.
        if self.reel and not hote_public(urlsplit(base).hostname or ""):
            raise ApiError(400, "Adresse d'API refusée : elle vise le réseau local, pas Internet.", "online_base")
        url = base + "/chat/completions"
        corps = {"model": reglages.get("modele") or "gpt-4o-mini", "messages": messages,
                 "max_tokens": JETONS_MAX, "temperature": 0.4}
        code, d = self.sys.http("POST", url, corps, {"Content-Type": "application/json",
                                                     "Authorization": "Bearer " + cle}, timeout=60)
        if code == 0:
            raise ApiError(503, "L'API en ligne ne répond pas. Vérifie l'adresse et ta connexion.", "api_injoignable")
        if code in (401, 403):
            raise ApiError(502, "L'API en ligne refuse la clé. Vérifie-la dans Réglages.", "api_cle")
        if code >= 400 or not isinstance(d, dict):
            raise ApiError(502, "L'API en ligne a renvoyé une erreur (code %d)." % code, "api")
        choix = (d.get("choices") or [{}])[0]
        return nettoyer_lignes((choix.get("message") or {}).get("content") or "", SORTIE_MODELE_MAX)


# =====================================================================================================
# Modèle local (1.0.47) : savoir s'il est téléchargé, et le télécharger avec une vraie progression.
#
# Justin a dû taper « docker exec … ollama pull » dans le terminal ; sa connexion (partage 4G) a coupé à 2 % et il
# n'avait aucune progression. Ici : un seul téléchargement à la fois, dans un fil dédié, lu en flux ligne à ligne ;
# s'il casse ou se tait trop longtemps, on referme et on relance après une attente croissante (Ollama reprend en
# général les couches déjà reçues). Bornes dures : essais de suite sans progrès, nombre total de passes, durée totale.
#
# SÉCURITÉ : le nom du modèle est TOUJOURS celui des réglages du cerveau, et ce bouton n'accepte qu'un nom de la
# bibliothèque officielle d'Ollama (« nom[:étiquette] » ou « espace/nom[:étiquette] » : jamais d'hôte, donc jamais
# de registre choisi par le client). On ne parle qu'à OLLAMA_URL (adresse IPv4 de bouclage, sinon refus), sans
# mandataire, et seulement si l'app Ollama est installée SUR LE HUB. Tout ce qu'Ollama renvoie est une donnée non
# fiable : types vérifiés, nombres bornés, lignes, octets et lignes par passe bornés, couches suivies bornées ; son
# texte d'erreur n'est JAMAIS repris (il peut contenir des adresses) : il est seulement classé en catégories fixes.
# Aucune écriture disque pendant la progression : l'état vit en mémoire (un redémarrage du service le remet à
# « inactif », et il suffit de relancer).
# =====================================================================================================
PULL_ESSAIS_MAX = 30           # essais DE SUITE sans aucun progrès, au plus
PULL_PASSES_MAX = 300          # passes au total (avec ou sans progrès), au plus
PULL_DUREE_MAX = 3 * 3600      # secondes au total, attentes comprises
PULL_MUET = 60                 # secondes sans ligne utile (progrès ou nouvelle phase) : on coupe et on relance
PULL_MUET_VERIF = 15 * 60      # idem pendant « verifying sha256 digest » / « writing manifest » (Ollama se tait)
PULL_ENTETES_DELAI = 30        # secondes pour recevoir les en-têtes de réponse
PULL_ATTENTES = (2, 5, 10, 20, 30, 60)   # attente avant l'essai suivant (la dernière valeur sert ensuite)
PULL_RELANCE_MIN = 3           # secondes au moins entre deux lancements (annuler / relancer en boucle)
PULL_CONNEXION = 5.0           # délai pour se connecter à Ollama
PULL_LECTURE = 1.0             # délai d'une lecture (l'annulation et le silence sont vérifiés à ce rythme)
PULL_LIGNE_MAX = 16 * 1024     # une ligne du flux plus longue est ignorée (jusqu'à la fin de ligne)
PULL_ENTETES_MAX = 16 * 1024   # en-têtes de réponse
PULL_CORPS_ERREUR = 4096       # corps d'une réponse en erreur (on n'en garde que la catégorie)
PULL_OCTETS_PASSE = 64 * 1024 * 1024    # octets reçus au plus en une passe (un vrai flux en fait quelques dizaines de Mo)
PULL_LIGNES_PASSE = 500000     # lignes au plus en une passe
PULL_COUCHES_MAX = 64          # couches suivies au plus (un modèle en a moins de dix)
PULL_OCTETS_MAX = 1 << 40      # 1 Tio : une taille au-delà (ou négative) est ignorée
PULL_EVENEMENT = 1.0           # au plus un instantané poussé par seconde
PULL_ESPACE_PAS = 10           # secondes entre deux contrôles de la place restante pendant le téléchargement
MODELE_ESPACE_MIN = 3 * 1000 ** 3     # place libre demandée avant de commencer (llama3.2:3b fait ~2 Go)
MODELE_ESPACE_MARGE = 1000 ** 3       # place gardée libre en plus de ce qui reste à recevoir
TAGS_CACHE = 30                # secondes de cache de la liste des modèles présents
TAGS_DELAI = 2.0               # délai total d'une lecture de /api/tags
TAGS_MAX = 256 * 1024          # octets lus au plus de /api/tags
TAGS_NOMS_MAX = 500            # modèles retenus au plus
SIM_TOTAL = 2019393189         # simulation : taille de llama3.2:3b
SIM_PAS = 0.4                  # simulation : une étape de 5 % toutes les 0,4 s (coupure simulée à 40 %)
# Nom téléchargeable par le bouton : bibliothèque officielle d'Ollama seulement. « nom[:étiquette] » ou
# « espace/nom[:étiquette] » ; l'espace n'a ni point ni deux-points (sinon Ollama y verrait un hôte), jamais plus de
# deux segments, jamais « :// ». Longueur totale vérifiée à part (60 au plus, comme regler_cerveau).
RE_MODELE_BIBLIO = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9_-]{0,38}/)?[A-Za-z0-9][A-Za-z0-9._-]{0,58}"
                              r"(?::[A-Za-z0-9][A-Za-z0-9._-]{0,58})?")
RE_DIGEST = re.compile(r"[A-Za-z0-9:._-]{1,128}")
RE_LOOPBACK = re.compile(r"127\.\d{1,3}\.\d{1,3}\.\d{1,3}")
# Catégories d'erreurs d'Ollama (texte anglais de son serveur). Le texte lui-même n'est jamais montré.
ERREURS_OLLAMA = (
    ("disque", re.compile(r"no space left|disk full|quota", re.I), True,
     "Le disque de la tour est plein : libère de l'espace dans Stockage."),
    ("introuvable", re.compile(r"does not exist|not found|manifest unknown|unknown model|no such", re.I), True,
     "Ce modèle est introuvable dans la bibliothèque d'Ollama : vérifie son nom dans les réglages du cerveau."),
    ("refus", re.compile(r"unauthori[sz]ed|denied|forbidden", re.I), True,
     "La bibliothèque d'Ollama refuse ce téléchargement."),
    ("version", re.compile(r"invalid|unsupported|newer version|requires", re.I), True,
     "Ollama ne peut pas télécharger ce modèle (nom refusé, ou app Ollama trop ancienne : mets-la à jour)."),
    ("reseau", re.compile(r"dial|lookup|connect|connection|timeout|timed out|reset|refused|unreachable|tls|eof|"
                          r"broken pipe|temporar|i/o|network|proxy|too many requests|503|502|504", re.I), False,
     "Ollama n'arrive pas à joindre sa bibliothèque (connexion Internet de la tour coupée ?)."),
)
ERREUR_AUTRE = "Ollama signale un problème pendant le téléchargement."
PHASES = (("pulling manifest", "Préparation…"), ("pulling", "Téléchargement…"),
          ("verifying", "Vérification du fichier…"), ("writing", "Enregistrement…"), ("removing", "Nettoyage…"))
PHASES_LENTES = ("Vérification du fichier…", "Enregistrement…")
REPRISE = "Ollama reprend en général où il en était."


def nom_modele_canonique(nom):
    """Nom comparable d'un modèle Ollama : minuscules, sans le registre par défaut, « :latest » si pas d'étiquette.
    « llama3.2 » vaut « llama3.2:latest » ; « registry.ollama.ai/library/llama3.2:3b » vaut « llama3.2:3b »."""
    if not isinstance(nom, str):
        return ""
    n = nom.strip().lower()[:200]
    for prefixe in ("registry.ollama.ai/", "library/"):
        if n.startswith(prefixe):
            n = n[len(prefixe):]
    if n and ":" not in n.rsplit("/", 1)[-1]:
        n += ":latest"
    return n


def modele_bibliotheque(nom):
    """Vrai si le bouton peut télécharger ce nom : un modèle de la bibliothèque officielle d'Ollama, jamais un hôte."""
    return isinstance(nom, str) and 0 < len(nom) <= 60 and "://" not in nom and RE_MODELE_BIBLIO.fullmatch(nom) is not None


def classer_erreur(texte):
    """(définitive ?, message fixe en français) pour un texte d'erreur d'Ollama. Le texte n'est jamais repris."""
    t = texte[:2000] if isinstance(texte, str) else ""
    for _cat, motif, definitive, message in ERREURS_OLLAMA:
        if motif.search(t):
            return definitive, message
    return False, ERREUR_AUTRE


def _octets(v):
    """Un nombre d'octets venu d'Ollama : entier (ou flottant fini) de 0 à 1 Tio, sinon None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return None
        v = int(v)
    if isinstance(v, int) and 0 <= v <= PULL_OCTETS_MAX:
        return v
    return None


class _Coupure(Exception):
    """Fin d'une passe : `genre` = transitoire (on relance), definitif (on s'arrête), annule, duree."""

    def __init__(self, genre, message=""):
        Exception.__init__(self, message)
        self.genre, self.message = genre, message


def _adresse_ollama():
    """(hôte, port) d'OLLAMA_URL. Seule une adresse IPv4 de bouclage est acceptée : rien ne part ailleurs."""
    try:
        u = urlsplit(OLLAMA_URL)
        schema, hote, port = u.scheme, u.hostname or "", u.port
    except ValueError:
        schema, hote, port = "", "", None
    if schema != "http" or not port or not RE_LOOPBACK.fullmatch(hote):
        raise _Coupure("definitif", "Adresse d'Ollama invalide.")
    return hote, port


def _requete_ollama(methode, chemin, corps=None):
    """Connexion TCP IPv4 vers Ollama et envoi d'une requête HTTP/1.0 (le serveur répond alors sans découpage et
    ferme la connexion à la fin). `chemin` et `corps` sont écrits par le démon, jamais par le client. Rend la socket."""
    hote, port = _adresse_ollama()
    donnees = json.dumps(corps).encode("utf-8") if corps is not None else b""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.settimeout(PULL_CONNEXION)
        s.connect((hote, port))
        s.settimeout(PULL_LECTURE)
        tete = "%s %s HTTP/1.0\r\nHost: %s:%d\r\nUser-Agent: ydzd\r\nAccept: application/json\r\nConnection: close\r\n" % (
            methode, chemin, hote, port)
        if corps is not None:
            tete += "Content-Type: application/json\r\nContent-Length: %d\r\n" % len(donnees)
        s.sendall((tete + "\r\n").encode("ascii") + donnees)
        return s
    except BaseException:
        s.close()
        raise


class ModeleLocal:
    """Présence du modèle du cerveau dans Ollama (/api/tags, en cache, jamais bloquant) et son téléchargement."""

    def __init__(self, agents):
        self.agents = agents
        self.sys = agents.sys
        self.reel = agents.reel
        self.lock = threading.Lock()
        self.arret = threading.Event()
        self.fil = None
        self.sock = None
        self.horloge = time.monotonic          # injectables (essais)
        self.attendre = self.arret.wait        # attendre(s) -> vrai si annulé pendant l'attente
        self.etat = self._vierge()
        self.couches = {}                      # digest -> [reçus, total] (borné à PULL_COUCHES_MAX)
        self.tags = (None, 0.0)                # (ensemble de noms canoniques | None, expiration monotone)
        self.tags_en_cours = False
        self.sim_presents = set()
        self.dernier_evt = 0.0
        self.dernier_lancement = None          # horloge du dernier lancement accepté
        self.prochain_espace = 0.0             # prochain contrôle de la place restante
        self.total_vu = 0

    @staticmethod
    def _vierge():
        return {"etat": "inactif", "modele": None, "pct": 0, "octets": 0, "total": 0, "message": "", "debut": None,
                "essais": 0, "essais_max": PULL_ESSAIS_MAX, "passes": 0, "reprise": False}

    def disponible(self):
        """L'app Ollama est-elle installée SUR LE HUB ? (on ne parle qu'à son 127.0.0.1 ; une app posée sur un autre
        nœud n'est pas joignable par ce bouton)."""
        try:
            return "ollama" in self.agents.hub.node.apps._installed()
        except Exception:                                   # noqa: BLE001
            return False

    # --- présence du modèle -----------------------------------------------------------------------
    def present(self, nom):
        """True / False, ou None si on ne sait pas (Ollama absent du hub, pas encore de réponse). Ne bloque JAMAIS :
        la liste vient d'un cache de 30 s, rafraîchi dans un fil à part (un /api/etat n'attend pas Ollama)."""
        canon = nom_modele_canonique(nom)
        if not canon or not self.disponible():
            return None
        if not self.reel:
            return canon in self.sim_presents
        with self.lock:
            noms, expire = self.tags
            lancer = self.horloge() >= expire and not self.tags_en_cours
            if lancer:
                self.tags_en_cours = True
        if lancer:
            threading.Thread(target=self._lire_tags, name="ydz-modele-tags", daemon=True).start()
        return None if noms is None else canon in noms

    def _lire_tags(self):
        noms = None
        try:
            noms = self._tags_ollama()
        except Exception:                                   # noqa: BLE001  Ollama arrêté, réponse illisible…
            noms = None
        finally:
            with self.lock:
                self.tags = (noms, self.horloge() + TAGS_CACHE)
                self.tags_en_cours = False

    def _tags_ollama(self):
        """GET /api/tags, borné en taille et en temps. Rend l'ensemble des noms canoniques, ou None."""
        fin = self.horloge() + TAGS_DELAI
        s = _requete_ollama("GET", "/api/tags")
        try:
            brut = bytearray()
            while True:
                if self.horloge() > fin or len(brut) > PULL_ENTETES_MAX + TAGS_MAX:
                    return None
                try:
                    b = s.recv(65536)
                except socket.timeout:
                    continue
                if not b:
                    break
                brut += b
        finally:
            s.close()
        tete, _, corps = bytes(brut).partition(b"\r\n\r\n")
        if not re.match(rb"HTTP/1\.[01] 200 ", tete) or re.search(rb"(?i)transfer-encoding\s*:[^\r\n]*chunked", tete):
            return None
        try:
            d = json.loads(corps.decode("utf-8", "replace"))
        except Exception:                                   # noqa: BLE001  ValueError, RecursionError
            return None
        modeles = d.get("models") if isinstance(d, dict) else None
        if not isinstance(modeles, list):
            return None
        noms = set()
        for m in modeles[:TAGS_NOMS_MAX]:
            if isinstance(m, dict):
                for cle in ("name", "model"):
                    if isinstance(m.get(cle), str) and len(m[cle]) <= 200:
                        noms.add(nom_modele_canonique(m[cle]))
        return noms

    def _noter_present(self, nom):
        canon = nom_modele_canonique(nom)
        with self.lock:
            noms = set(self.tags[0] or ())
            noms.add(canon)
            self.tags = (noms, self.horloge() + TAGS_CACHE)
        self.sim_presents.add(canon)

    # --- état ---------------------------------------------------------------------------------------
    def status(self):
        with self.lock:
            return dict(self.etat)

    def _poser(self, evenement=False, **kw):
        with self.lock:
            self.etat.update(kw)
        self._signaler(evenement)

    def _signaler(self, force=False):
        """Pousse un instantané aux écrans (flux d'événements), au plus une fois par seconde, sauf aux transitions."""
        now = self.horloge()
        if not force and now - self.dernier_evt < PULL_EVENEMENT:
            return
        self.dernier_evt = now
        try:
            node = self.agents.hub.node
            if node.events.listeners:
                node.events.publish("etat", self.agents.hub.snapshot(node.status()))
        except Exception:                                   # noqa: BLE001  un écran qui n'écoute pas ne gêne rien
            pass

    def _journal(self, texte, ok):
        try:
            self.agents.hub.activite.auto(texte, ok=ok, categorie="agents")
        except Exception:                                   # noqa: BLE001
            pass

    def _espace_libre(self):
        """Octets libres sur le disque où Ollama range ses modèles (données de l'app), sinon celui des données des
        apps, sinon « / ». None si illisible."""
        from .apps import DATA_DIR
        chemins = []
        try:
            inst = self.agents.hub.node.apps._installed().get("ollama") or {}
            if isinstance(inst.get("donnees"), str) and inst["donnees"].startswith("/"):
                chemins.append(inst["donnees"])
        except Exception:                                   # noqa: BLE001
            pass
        for chemin in chemins + [DATA_DIR, "/"]:
            v = self.sys.statvfs(chemin)
            if v:
                return v[1]
        return None

    def _verifier_espace(self, octets, total):
        """Pendant le téléchargement : ce qui reste à recevoir doit tenir sur le disque (avec une marge)."""
        libre = self._espace_libre()
        if libre is not None and total - octets > libre - MODELE_ESPACE_MARGE:
            from .disque import octets_fr
            raise _Coupure("definitif", "Le disque de la tour est trop petit pour ce modèle : il annonce %s, il reste "
                                        "%s de libre. Libère de l'espace dans Stockage, ou choisis un modèle plus "
                                        "petit." % (octets_fr(total), octets_fr(libre)))

    # --- commandes ----------------------------------------------------------------------------------
    def lancer(self):
        """POST /api/agents/modele {action: telecharger}. Le modèle est celui des réglages, rien d'autre."""
        reg = self.agents.cerveau_reglages()
        if reg.get("mode") != "local":
            raise ApiError(409, "Le cerveau est réglé sur une API en ligne : il n'y a pas de modèle local à télécharger.",
                           "mode")
        nom = reg.get("modele")
        if not modele_bibliotheque(nom):
            raise ApiError(400, "Ce bouton ne télécharge que les modèles de la bibliothèque d'Ollama (par exemple "
                                "llama3.2:3b), jamais depuis un autre serveur. Pour un autre modèle, utilise le "
                                "terminal de la tour.", "modele")
        if not self.disponible():
            if self.agents.ollama_installe():
                raise ApiError(409, "Ollama est installée sur un autre nœud : le téléchargement depuis ce bouton n'est "
                                    "possible que sur la tour principale.", "ollama_ailleurs")
            raise ApiError(409, "Installe d'abord l'app Ollama depuis le catalogue.", "ollama_absent")
        libre = self._espace_libre()
        if libre is not None and libre < MODELE_ESPACE_MIN:
            from .disque import octets_fr
            raise ApiError(507, "Il ne reste que %s sur le disque des données des apps : il en faut au moins %s pour "
                                "le modèle. Libère de l'espace dans Stockage." % (octets_fr(libre),
                                                                                   octets_fr(MODELE_ESPACE_MIN)),
                           "disque_plein")
        fil = self.fil
        if fil is not None and fil.is_alive() and self.arret.is_set():
            fil.join(3)                                    # un téléchargement annulé finit de se refermer
        with self.lock:
            if (self.fil is not None and self.fil.is_alive()) or self.etat["etat"] == "en_cours":
                raise ApiError(409, "Un téléchargement de modèle est déjà en cours.", "occupe")
            now = time.monotonic()                         # vraie horloge (jamais celle injectée par les essais)
            if self.dernier_lancement is not None and now - self.dernier_lancement < PULL_RELANCE_MIN:
                raise ApiError(429, "Attends quelques secondes avant de relancer le téléchargement.", "trop_vite")
            self.dernier_lancement = now
            self.arret.clear()
            self.couches = {}
            self.total_vu = 0
            self.prochain_espace = 0.0
            self.etat = dict(self._vierge(), etat="en_cours", modele=nom, message="Connexion à Ollama…",
                             debut=int(self.sys.now()))
            self.fil = threading.Thread(target=self._travail if self.reel else self._simuler, args=(nom,),
                                        name="ydz-modele", daemon=True)
            self.fil.start()
        self._signaler(True)
        return self.status()

    def annuler(self, message="Téléchargement annulé."):
        """POST /api/agents/modele {action: annuler}. Ferme la connexion ; sans téléchargement en cours, ne fait rien.
        Appelé aussi quand le cerveau passe en ligne (`message` dit pourquoi)."""
        with self.lock:
            en_cours = self.etat["etat"] == "en_cours"
            if en_cours:
                self.arret.set()
                self.etat.update(etat="annule", message=message, reprise=False)
            s = self.sock
        if en_cours and s is not None:
            try:
                s.shutdown(socket.SHUT_RDWR)                # réveille le fil bloqué en lecture
            except OSError:
                pass
        if en_cours:
            self._signaler(True)
        return self.status()

    def arreter(self):
        """Arrêt du démon : le fil se referme de lui-même (il est « daemon » de toute façon)."""
        self.arret.set()
        with self.lock:
            s = self.sock
        if s is not None:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    # --- le fil de téléchargement -------------------------------------------------------------------
    def _toujours_voulu(self):
        """Raison d'arrêter si, entre deux passes, le cerveau est passé en ligne ou Ollama a quitté le hub."""
        if self.agents.cerveau_reglages().get("mode") != "local":
            return "Téléchargement arrêté : le cerveau est passé sur une API en ligne."
        if not self.disponible():
            return "Téléchargement arrêté : l'app Ollama n'est plus installée sur la tour."
        return None

    def _travail(self, nom):
        debut = self.horloge()
        rang = 0                  # rang de la prochaine attente
        sans_progres = 0          # essais ratés de suite sans recevoir un octet de plus
        fin, texte, cause = None, "", ""
        try:
            for passe in range(1, PULL_PASSES_MAX + 1):
                if self.arret.is_set():
                    fin = "annule"
                    break
                raison = self._toujours_voulu() if passe > 1 else None
                if raison:
                    fin, texte = "annule", raison
                    break
                self._poser(passes=passe)
                avant = self.status()["octets"]
                try:
                    self._passe(nom, debut)
                    fin = "termine"
                    break
                except _Coupure as c:
                    if c.genre in ("annule", "definitif"):
                        fin, texte = ("annule", "") if c.genre == "annule" else ("erreur", c.message)
                        break
                    cause = c.message
                    if c.genre == "duree" or self.horloge() - debut >= PULL_DUREE_MAX:
                        fin, texte = "erreur", ("Le téléchargement a pris plus de %d h : arrêté. Réessaie : %s"
                                                % (PULL_DUREE_MAX // 3600, REPRISE))
                        break
                    if self.status()["octets"] > avant:
                        sans_progres, rang = 0, 0               # ça avançait : compteur et attente remis à zéro
                    else:
                        sans_progres += 1
                    self._poser(essais=sans_progres)
                    if sans_progres >= PULL_ESSAIS_MAX:
                        fin, texte = "erreur", ("Arrêté après %d essais de suite sans progrès. Dernière cause : %s"
                                                % (sans_progres, cause))
                        break
                    if passe >= PULL_PASSES_MAX:
                        fin, texte = "erreur", ("Arrêté après %d reprises. Dernière cause : %s" % (passe, cause))
                        break
                    attente = PULL_ATTENTES[min(rang, len(PULL_ATTENTES) - 1)]
                    rang += 1
                    attente = max(0, min(attente, int(PULL_DUREE_MAX - (self.horloge() - debut))))
                    self._poser(True, reprise=True, message="%s Nouvel essai dans %d s…" % (cause, attente))
                    if self.attendre(attente) or self.arret.is_set():
                        fin = "annule"
                        break
        except Exception as ex:                             # noqa: BLE001  le fil ne doit jamais tuer le démon
            fin, texte = "erreur", "Erreur interne : %s" % type(ex).__name__
        finally:
            with self.lock:
                self.sock = None
        if fin == "termine":
            self._noter_present(nom)
            st = self.status()
            self._poser(True, etat="termine", pct=100, octets=max(st["octets"], st["total"]), message="Modèle prêt.",
                        reprise=False)
            self._journal("Modèle « %s » téléchargé pour les agents" % nettoyer(nom, 60), True)
        elif fin == "annule" or self.arret.is_set():
            with self.lock:                                 # annuler() a déjà posé l'état (et son message)
                if self.etat["etat"] != "annule":
                    self.etat.update(etat="annule", message=texte or "Téléchargement annulé.", reprise=False)
            self._signaler(True)
        else:
            self._poser(True, etat="erreur", message=nettoyer(texte, 300) or "Le téléchargement a échoué.", reprise=False)
            self._journal("Téléchargement du modèle « %s » : échec" % nettoyer(nom, 60), False)

    def _passe(self, nom, debut):
        """Un essai : POST /api/pull en flux. Revient sur succès, lève _Coupure sinon."""
        try:
            s = _requete_ollama("POST", "/api/pull", {"model": nom, "stream": True})
        except OSError:
            raise _Coupure("transitoire", "Ollama ne répond pas sur la tour (il redémarre peut-être).")
        with self.lock:
            self.sock = s
        try:
            if self.arret.is_set():
                raise _Coupure("annule")
            reste = self._entetes(s, debut)
            self._flux(s, reste, debut)
        finally:
            with self.lock:
                self.sock = None
            s.close()

    def _recevoir(self, s, debut, depuis, limite, message):
        """Une lecture. Rend les octets (b"" = fin). Lève _Coupure si annulé, si rien d'utile depuis `limite`
        secondes (depuis[0] = horloge du dernier signe utile), ou si la durée totale est dépassée."""
        while True:
            if self.arret.is_set():
                raise _Coupure("annule")
            now = self.horloge()
            if now - debut >= PULL_DUREE_MAX:
                raise _Coupure("duree")
            if now - depuis[0] >= limite():
                raise _Coupure("transitoire", message)
            try:
                b = s.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                if self.arret.is_set():
                    raise _Coupure("annule")
                raise _Coupure("transitoire", "Connexion avec Ollama coupée.")
            if not b and self.arret.is_set():
                raise _Coupure("annule")
            return b

    def _entetes(self, s, debut):
        """Lit la ligne d'état et les en-têtes (bornés en taille et en temps). Rend le début du corps déjà reçu."""
        depuis = [self.horloge()]
        brut = bytearray()
        attente = "Ollama ne répond pas (pas de réponse en %d s)." % PULL_ENTETES_DELAI
        while b"\r\n\r\n" not in brut:
            if len(brut) > PULL_ENTETES_MAX:
                raise _Coupure("definitif", "Réponse inattendue d'Ollama.")
            b = self._recevoir(s, debut, depuis, lambda: PULL_ENTETES_DELAI, attente)
            if not b:
                raise _Coupure("transitoire", "Connexion coupée par Ollama.")
            brut += b
        tete, _, reste = bytes(brut).partition(b"\r\n\r\n")
        if len(tete) > PULL_ENTETES_MAX:
            raise _Coupure("definitif", "Réponse inattendue d'Ollama.")
        lignes = tete.decode("latin-1").split("\r\n")
        m = re.match(r"HTTP/1\.[01] (\d{3})( |$)", lignes[0])
        if not m:
            raise _Coupure("definitif", "Réponse inattendue d'Ollama.")
        code = int(m.group(1))
        if any(l.lower().replace(" ", "").startswith("transfer-encoding:") and "chunked" in l.lower() for l in lignes[1:]):
            raise _Coupure("definitif", "Réponse inattendue d'Ollama (découpage non pris en charge).")
        if code != 200:
            corps = bytearray(reste)
            depuis[0] = self.horloge()
            try:
                while len(corps) <= PULL_CORPS_ERREUR:
                    b = self._recevoir(s, debut, depuis, lambda: PULL_ENTETES_DELAI, attente)
                    if not b:
                        break
                    corps += b
            except _Coupure as c:
                if c.genre == "annule":
                    raise
            erreur = ""
            try:
                d = json.loads(bytes(corps[:PULL_CORPS_ERREUR]).decode("utf-8", "replace"))
                erreur = d.get("error") if isinstance(d, dict) and isinstance(d.get("error"), str) else ""
            except Exception:                               # noqa: BLE001
                pass
            definitive, message = classer_erreur(erreur)
            if message == ERREUR_AUTRE:                    # rien de reconnu : 4xx = refus net, 5xx = on retente
                definitive = code < 500
                message = "Ollama a refusé le téléchargement (code %d)." % code
            raise _Coupure("definitif" if definitive else "transitoire", message)
        return reste

    def _limite_silence(self):
        return PULL_MUET_VERIF if self.status()["message"] in PHASES_LENTES else PULL_MUET

    def _flux(self, s, reste, debut):
        """Lit le corps ligne à ligne. Revient sur « success », lève _Coupure sinon. Bornes : taille d'une ligne,
        octets et lignes par passe ; silence mesuré sur la dernière ligne UTILE (pas sur le dernier octet reçu)."""
        depuis = [self.horloge()]
        tampon, jeter = bytearray(reste), False
        recus, lignes = len(reste), 0
        muet = "Ollama ne donne plus de nouvelles."
        while True:
            while True:
                i = tampon.find(b"\n")
                if i < 0:
                    if len(tampon) > PULL_LIGNE_MAX:            # ligne démesurée : jetée jusqu'à sa fin
                        del tampon[:]
                        jeter = True
                    break
                ligne = bytes(tampon[:i])
                del tampon[:i + 1]
                lignes += 1
                if lignes > PULL_LIGNES_PASSE:
                    raise _Coupure("definitif", "Ollama envoie un flux anormal (trop de lignes) : arrêté.")
                if jeter:
                    jeter = False
                    continue
                r = self._ligne(ligne)
                if r == "fini":
                    return
                if r == "utile":
                    depuis[0] = self.horloge()
            b = self._recevoir(s, debut, depuis, self._limite_silence, muet)
            if not b:
                if tampon and not jeter and self._ligne(bytes(tampon)) == "fini":
                    return
                raise _Coupure("transitoire", "Connexion coupée en cours de route.")
            recus += len(b)
            if recus > PULL_OCTETS_PASSE:
                raise _Coupure("definitif", "Ollama envoie un flux anormal (trop de données) : arrêté.")
            tampon += b

    def _ligne(self, ligne):
        """Une ligne JSON d'Ollama. Rend « fini » sur « success », « utile » si elle fait avancer (octets en plus, ou
        nouvelle phase), None sinon ; lève _Coupure sur une erreur. Toute ligne illisible est ignorée."""
        if len(ligne) > PULL_LIGNE_MAX or not ligne.strip():
            return None
        try:
            d = json.loads(ligne.decode("utf-8", "replace"))
        except Exception:                                   # noqa: BLE001  ValueError, RecursionError, nombre géant
            return None
        if not isinstance(d, dict):
            return None
        if "error" in d:
            definitive, message = classer_erreur(d["error"])
            raise _Coupure("definitif" if definitive else "transitoire", message)
        statut = d.get("status") if isinstance(d.get("status"), str) else ""
        if statut == "success":
            return "fini"
        st = self.status()
        digest, total, recu = d.get("digest"), _octets(d.get("total")), _octets(d.get("completed"))
        maj, utile, controle = {}, False, None
        if isinstance(digest, str) and RE_DIGEST.fullmatch(digest) and total:
            if digest in self.couches or len(self.couches) < PULL_COUCHES_MAX:
                ancien = self.couches.get(digest)
                self.couches[digest] = [min(recu or 0, total), total]
                if self.couches[digest] != ancien:
                    octets = sum(c[0] for c in self.couches.values())
                    tot = sum(c[1] for c in self.couches.values())
                    utile = octets > st["octets"] or tot != st["total"]
                    maj.update(octets=octets, total=tot, pct=min(99, octets * 100 // tot) if tot else 0)
                    now = self.horloge()
                    if tot != self.total_vu or now >= self.prochain_espace:
                        self.total_vu, self.prochain_espace = tot, now + PULL_ESPACE_PAS
                        controle = (octets, tot)
        phase = next((p for cle, p in PHASES if statut[:40].lower().startswith(cle)), None)
        if phase and phase != st["message"]:
            maj["message"] = phase
            utile = True
        if maj:
            if "octets" in maj and maj["octets"] > st["octets"] and st["reprise"]:
                maj["reprise"] = False                      # ça repart : on n'affiche plus la coupure
            self._poser(**maj)
        if controle:
            self._verifier_espace(*controle)                # la taille annoncée doit tenir sur le disque (après l'avoir
        return "utile" if utile else None                   # notée : l'écran montre ce qu'Ollama annonçait)

    # --- simulation (ydzd --sim) : rien ne sort, progression déterministe ---------------------------
    def _simuler(self, nom):
        fin = "termine"
        try:
            self._poser(passes=1, total=SIM_TOTAL, message="Préparation…")
            for i in range(1, 21):
                if self.attendre(SIM_PAS) or self.arret.is_set():
                    fin = "annule"
                    break
                if i == 9 and self.status()["passes"] == 1:       # une coupure, pour voir la reprise à l'écran
                    self._poser(True, reprise=True, essais=1, message="Connexion coupée. Nouvel essai dans 2 s…")
                    if self.attendre(SIM_PAS * 3) or self.arret.is_set():
                        fin = "annule"
                        break
                    self._poser(passes=2, essais=0)
                octets = SIM_TOTAL * i // 20
                self._poser(octets=octets, pct=min(99, octets * 100 // SIM_TOTAL), reprise=False,
                            message="Vérification du fichier…" if i == 20 else "Téléchargement…")
        except Exception:                                   # noqa: BLE001
            fin = "erreur"
        if fin == "termine":
            self._noter_present(nom)
            self._poser(True, etat="termine", pct=100, octets=SIM_TOTAL, message="Modèle prêt.", reprise=False)
        elif fin == "annule" or self.arret.is_set():
            with self.lock:
                if self.etat["etat"] != "annule":
                    self.etat.update(etat="annule", message="Téléchargement annulé.", reprise=False)
            self._signaler(True)
        else:
            self._poser(True, etat="erreur", message="Le téléchargement a échoué.", reprise=False)


# =====================================================================================================
# Canal Claude (Partie C) : réception d'événements signés via un sujet ntfy. AFFICHAGE SEUL.
# =====================================================================================================
def message_signe(ev):
    """Chaîne signée d'un événement (ordre fixe, faciles à reproduire côté appli et dans claude-statut.sh)."""
    return "\n".join([
        str(ev.get("agent", "")), str(ev.get("couleur", "")), str(ev.get("tache", "")),
        str(ev.get("etape", "")), str(int(ev.get("progression", 0) or 0)),
        "1" if ev.get("termine") else "0", str(int(ev.get("ts", 0) or 0)), str(ev.get("nonce", ""))])


def signer_evenement(cle, ev):
    return hmac.new(str(cle).encode(), message_signe(ev).encode("utf-8"), hashlib.sha256).hexdigest()


class CanalClaude:
    """Reçoit les événements d'agents publiés par l'appli Claude. Le transport (ntfy.sh) n'est pas de
    confiance : seule une signature HMAC valide, fraîche et jamais vue fait apparaître un agent. Jamais
    d'exécution : on ne fait qu'animer des personnages."""

    def __init__(self, agents):
        self.agents = agents
        self.sys = agents.sys
        self.reel = type(self.sys).__name__ == "System"
        self.stop = threading.Event()
        self.distants = {}        # nom d'agent -> état nettoyé pour l'affichage
        self.nonces = {}          # nonce -> expiration (anti-rejeu)
        self.lock = threading.Lock()
        self.erreur = None

    # --- vérification (testable sans réseau) ------------------------------------------------------
    def verifier(self, ev, cle, now):
        """Rend un dict d'agent nettoyé si l'événement est authentique, frais et jamais vu ; sinon None.
        Ne lève jamais : un événement hostile doit juste être ignoré (audit P-03 : NaN, Infinity, demi-codets…)."""
        try:
            return self._verifier(ev, cle, now)
        except Exception:                                   # noqa: BLE001
            return None

    def _verifier(self, ev, cle, now):
        if not cle or not isinstance(ev, dict):
            return None
        sig = ev.get("sig")
        if not isinstance(sig, str) or not re.match(r"^[0-9a-f]{64}$", sig):
            return None
        try:
            ts = int(ev.get("ts", 0))
        except (TypeError, ValueError):
            return None
        if abs(now - ts) > CANAL_FENETRE:                 # trop vieux ou venu du futur : rejeu probable
            return None
        nonce = ev.get("nonce")
        if not isinstance(nonce, str) or not re.match(r"^[A-Za-z0-9_-]{8,64}$", nonce):
            return None
        attendu = signer_evenement(cle, ev)
        if not hmac.compare_digest(attendu, sig):         # signature fausse : jeté
            return None
        with self.lock:
            self.nonces = {k: e for k, e in self.nonces.items() if e > now}
            if nonce in self.nonces:                      # déjà vu : rejeu, jeté
                return None
            if len(self.nonces) >= 4096:
                return None
            self.nonces[nonce] = now + 2 * CANAL_FENETRE
        nom = nettoyer(ev.get("agent"), 40) or "Claude"
        couleur = ev.get("couleur") if couleur_valide(ev.get("couleur")) else "#B57BE0"
        prog = ev.get("progression")
        prog = int(prog) if isinstance(prog, (int, float)) and not isinstance(prog, bool) and 0 <= prog <= 100 else 0
        return {"nom": nom, "couleur": couleur, "tache": nettoyer(ev.get("tache"), 120),
                "etape": nettoyer(ev.get("etape"), 120), "progression": prog,
                "termine": bool(ev.get("termine")), "distant": True, "ts": ts}

    def traiter(self, ev, cle, now):
        """Vérifie puis range (ou retire) un agent distant. Plafonne le nombre d'agents distants."""
        a = self.verifier(ev, cle, now)
        if a is None:
            return False
        with self.lock:
            if a["termine"]:
                # on garde l'agent « terminé » un court instant puis on l'oublie (TTL)
                a["expire"] = now + 20
            else:
                a["expire"] = now + CANAL_TTL
            if a["nom"] not in self.distants and len(self.distants) >= CANAL_MAX_AGENTS:
                # plafond atteint : on remplace le plus ancien
                vieux = min(self.distants.values(), key=lambda x: x.get("ts", 0))
                self.distants.pop(vieux["nom"], None)
            self.distants[a["nom"]] = a
        return True

    def traiter_ligne(self, ligne, cle, now):
        """Une ligne du flux ntfy /json : {..., "event":"message", "message":"<json de l'événement>"}."""
        try:
            msg = json.loads(ligne)
        except (ValueError, TypeError):
            return False
        if not isinstance(msg, dict) or msg.get("event") != "message":
            return False
        corps = msg.get("message")
        if not isinstance(corps, str) or len(corps) > 4096:
            return False
        try:
            ev = json.loads(corps)
        except (ValueError, TypeError):
            return False
        return self.traiter(ev, cle, now)

    def status(self):
        now = self.sys.now()
        with self.lock:
            self.distants = {k: v for k, v in self.distants.items() if v.get("expire", 0) > now}
            agents = [{k: v[k] for k in ("nom", "couleur", "tache", "etape", "progression", "termine", "distant")}
                      for v in sorted(self.distants.values(), key=lambda x: x.get("ts", 0))]
        return agents

    # --- boucle (vrai système seulement) ----------------------------------------------------------
    def start(self):
        if self.reel:
            threading.Thread(target=self._boucle, name="ydz-canal-claude", daemon=True).start()

    def _boucle(self):
        while not self.stop.is_set():
            reg = self.agents.canal_reglages()
            if reg.get("actif") and reg.get("cle") and reg.get("sujet"):
                try:
                    self._tour(reg)
                except Exception as ex:
                    self.erreur = str(ex)[:120]
            self.stop.wait(5)

    def _tour(self, reg):
        url = "%s/%s/json?poll=1&since=%ds" % (reg["serveur"].rstrip("/"), reg["sujet"], CANAL_FENETRE)
        # http_brut renvoie (code, entêtes, corps) : on déballe bien les 3 (corrige « too many values to unpack »)
        code, _ent, brut = self.sys.http_brut("GET", url, {"User-Agent": "YDZ-OS/1.0"}, timeout=8,
                                              max_octets=256 * 1024)
        if code != 200 or not brut:
            return
        now = self.sys.now()
        for ligne in brut.decode("utf-8", "replace").splitlines():
            if ligne.strip():
                self.traiter_ligne(ligne, reg["cle"], now)


# =====================================================================================================
# Agents : l'équipe, le cerveau, l'exécution bornée, le Canal Claude.
# =====================================================================================================
class Agents:
    def __init__(self, hub):
        self.hub = hub
        self.sys = hub.sys
        self.state = hub.node.state
        self.reel = type(self.sys).__name__ == "System"
        self.cerveau = Cerveau(self)
        self.canal = CanalClaude(self)
        self.modele = ModeleLocal(self)     # 1.0.47 : présence et téléchargement du modèle local
        self.runs = {}            # id d'agent -> état de la tâche en cours (en mémoire, non persisté)
        self.lock = threading.Lock()
        # 1.0.40 : une seule modification de l'équipe à la fois. Sans lui, deux requêtes simultanées (créer,
        # personnaliser, retirer) lisaient la même liste, et la seconde enregistrée effaçait le travail de la première.
        # Ordre des verrous : verrou_equipe, puis celui de State (pris dans get/set), puis self.lock. Jamais l'inverse.
        self.verrou_equipe = threading.RLock()

    def start(self):
        # Audit A40-01 : rien ici ne doit empêcher le service de démarrer. Si la mise à niveau de l'équipe échoue
        # (disque plein, carte en lecture seule), on continue avec ce qu'on a ; elle sera retentée à la prochaine lecture.
        try:
            self.assurer_roster()
        except Exception as ex:                             # noqa: BLE001
            self._noter("équipe d'agents : mise à niveau reportée (%s)" % type(ex).__name__)
        self.canal.start()

    def _noter(self, texte):
        try:
            sys.stderr.write("ydz agents : %s\n" % texte)
        except Exception:                                   # noqa: BLE001
            pass

    # --- roster -----------------------------------------------------------------------------------
    @staticmethod
    def _fiches(valeur):
        """L'équipe telle qu'on peut s'en servir : une liste de fiches (objets avec un identifiant). Un état abîmé
        (« agents » qui n'est pas une liste, entrées qui ne sont pas des fiches) ne doit jamais faire tomber le service."""
        if not isinstance(valeur, list):
            return []
        return [a for a in valeur if isinstance(a, dict) and isinstance(a.get("id"), str) and a["id"]]

    def assurer_roster(self):
        brut = self.state.get("agents")
        liste = self._fiches(brut)
        if liste and len(liste) == len(brut) and not any(_sprite(a) is None for a in liste):
            return brut                                    # le cas de tous les jours : rien à corriger, pas de verrou
        with self.verrou_equipe:
            brut = self.state.get("agents")                # relu sous le verrou : une autre requête a pu passer avant
            liste = self._fiches(brut)
            if liste and (not isinstance(brut, list) or len(liste) != len(brut)):
                self.state.set("agents", liste)            # entrées illisibles écartées
            if not liste:
                self.state.set("agents", [self._defaut(0, "Docteur"), self._defaut(1, "Scout"), self._defaut(2, "Pixel")])
            elif any(_sprite(a) is None for a in liste):
                # 1.0.40 : les équipes créées avant reçoivent, une fois pour toutes, un personnage distinct chacune
                # (celui que l'écran leur donnait déjà, selon leur rang). On écrit des COPIES : State.set n'enregistre
                # que si la valeur diffère de celle qu'il détient.
                pris = {_sprite(a) for a in liste} - {None}
                neuf = []
                for i, a in enumerate(liste):
                    if _sprite(a) is None:
                        a = dict(a)
                        perso = dict(a["perso"]) if isinstance(a.get("perso"), dict) else {}
                        perso["sprite"] = personnage_libre(pris, i)
                        pris.add(perso["sprite"])
                        a["perso"] = perso
                    neuf.append(a)
                self.state.set("agents", neuf)
            return self._fiches(self.state.get("agents"))

    def _defaut(self, i, nom):
        return {"id": secrets.token_hex(4), "nom": nom, "couleur": PALETTE[i % len(PALETTE)],
                "perso": {"peau": "#E8B98A", "cheveux": "#5A3A22", "vetements": PALETTE[i % len(PALETTE)],
                          "accessoire": ACCESSOIRES[(i + 1) % len(ACCESSOIRES)],
                          "sprite": PERSONNAGES_DEFAUT[i % len(PERSONNAGES_DEFAUT)]},
                "bureau": {"decor": "plante" if i % 2 else "ecran"},
                "personnalite": "", "phrases": []}

    def roster(self):
        return list(self.assurer_roster())

    def _trouver(self, agent_id):
        for a in self.roster():
            if a["id"] == agent_id:
                return a
        return None

    def creer(self, nom):
        with self.verrou_equipe:
            liste = self.roster()
            if len(liste) >= MAX_AGENTS:
                raise ApiError(409, "L'équipe est au complet (%d agents au plus)." % MAX_AGENTS, "trop")
            nom = nettoyer(nom, 24) or "Agent"
            a = self._defaut(len(liste), nom)
            a["perso"]["sprite"] = personnage_libre({_sprite(x) for x in liste}, len(liste))   # pas deux fois le même
            liste.append(a)
            self.state.set("agents", liste)
            return a

    def configurer(self, agent_id, champs):
        # 1.0.40 : on modifie des COPIES des fiches. Avant, la fiche détenue par State était modifiée sur place :
        # State.set la voyait « inchangée » et n'écrivait rien sur le disque (réglages perdus au redémarrage suivant
        # si rien d'autre n'avait été enregistré entre-temps).
        with self.verrou_equipe:
            liste = [dict(x) for x in self.roster()]
            a = next((x for x in liste if x["id"] == agent_id), None)
            if not a:
                raise ApiError(404, "Agent inconnu.", "agent")
            if "nom" in champs:
                a["nom"] = nettoyer(champs["nom"], 24) or a["nom"]
            if couleur_valide(champs.get("couleur")):
                a["couleur"] = champs["couleur"]
            if "personnalite" in champs:
                a["personnalite"] = nettoyer(champs["personnalite"], 280)
            if isinstance(champs.get("phrases"), list):
                a["phrases"] = [x for x in (nettoyer(p, 80) for p in champs["phrases"][:8]) if x]
            if isinstance(champs.get("perso"), dict):
                p = dict(a["perso"]) if isinstance(a.get("perso"), dict) else {}
                for k in ("peau", "cheveux", "vetements"):
                    if couleur_valide(champs["perso"].get(k)):
                        p[k] = champs["perso"][k]
                acc = champs["perso"].get("accessoire")
                if isinstance(acc, str) and acc in ACCESSOIRES:
                    p["accessoire"] = acc
                if personnage_valide(champs["perso"].get("sprite")):      # entier de 0 à 23, jamais celui du patron
                    p["sprite"] = champs["perso"]["sprite"]
                a["perso"] = p
            if isinstance(champs.get("bureau"), dict):
                b = dict(a["bureau"]) if isinstance(a.get("bureau"), dict) else {}
                if isinstance(champs["bureau"].get("decor"), str):
                    b["decor"] = nettoyer(champs["bureau"]["decor"], 20)
                a["bureau"] = b
            self.state.set("agents", liste)
            return a

    def supprimer(self, agent_id):
        with self.verrou_equipe:
            self.state.set("agents", [a for a in self.roster() if a["id"] != agent_id])
        with self.lock:
            self.runs.pop(agent_id, None)
        return {"ok": True}

    # --- exécution bornée d'une tâche -------------------------------------------------------------
    def executer_capacite(self, nom):
        """Exécute UNE capacité de la liste blanche, en lecture seule. Rend le texte, ou None si le nom
        n'est pas une capacité connue (demande refusée : rien n'est exécuté)."""
        cap = CAPACITES.get(nom)
        if cap is None:
            return None
        try:
            return nettoyer_lignes(cap[1](self.hub), CAPACITE_MAX)
        except Exception:
            return "(capacité momentanément indisponible)"

    def _poser_run(self, agent_id, **kw):
        with self.lock:
            run = self.runs.setdefault(agent_id, {})
            run.update(kw)
            if "etape" in kw:
                run.setdefault("etapes", []).append(nettoyer(kw["etape"], 120))
                run["etapes"] = run["etapes"][-8:]
        return run

    def executer_tache(self, agent_id, prompt, cerveau=None):
        """Boucle bornée : le modèle réfléchit, demande au plus MAX_ITER - 1 capacités (lecture seule), puis
        répond (1.0.46 : le dernier tour est réservé à la réponse ; une capacité déjà lue n'est pas relancée). Met à jour l'état de l'agent (travaille -> termine / besoin_aide / erreur). Rend le run.
        `cerveau` : injectable pour les tests (objet avec .interroger(messages, reglages))."""
        agent = self._trouver(agent_id)
        if not agent:
            raise ApiError(404, "Agent inconnu.", "agent")
        prompt = nettoyer(prompt, PROMPT_MAX)
        if not prompt:
            raise ApiError(400, "Écris une tâche pour l'agent.", "tache")
        brain = cerveau or self.cerveau
        reg = self.cerveau_reglages_clair()
        debut = self.sys.monotonic()
        self._poser_run(agent_id, etat="travaille", tache=prompt, progression=5, resultat=None,
                        etapes=[], outils=[], debut=int(self.sys.now()), fin=None, erreur=None)
        messages = [{"role": "system", "content": invite_systeme()}, {"role": "user", "content": prompt}]
        try:
            vus, relance = [], False
            for i in range(MAX_ITER):
                if self.sys.monotonic() - debut > TACHE_TIMEOUT:
                    return self._fin(agent_id, "erreur", resultat="La tâche a pris trop de temps : arrêtée.")
                dernier = i == MAX_ITER - 1
                self._poser_run(agent_id, progression=min(90, 20 + i * 20))
                if dernier:
                    self._poser_run(agent_id, etape="rédige sa réponse")
                reponse = brain.interroger(messages, reg)
                messages.append({"role": "assistant", "content": reponse})
                acte = analyser_reponse(reponse)
                if acte["type"] == "final" and not acte["texte"].strip():
                    # 1.0.46 : un petit modèle renvoie parfois une réponse vide. Ce n'est pas une réponse : on le
                    # relance (ce tour est compté), et au dernier tour on le dit clairement.
                    if dernier:
                        return self._fin(agent_id, "besoin_aide",
                                         resultat="Le modèle n'a rien répondu, malgré plusieurs essais. Repose ta question, "
                                                  "ou choisis un modèle plus capable dans les réglages du cerveau.")
                    self._poser_run(agent_id, etape="réponse vide : nouvel essai")
                    messages[-1] = {"role": "assistant", "content": "(réponse vide)"}
                    messages.append({"role": "user", "content": REPONSE_VIDE
                                     + ("\n\n" + CONCLURE if i >= MAX_ITER - 2 else "")})
                    continue
                if acte["type"] == "final":
                    return self._fin(agent_id, "termine", resultat=acte["texte"])
                if acte["type"] == "aide" and not vus and not relance and not dernier:
                    relance = True                      # une seule fois : ensuite sa demande d'aide est transmise
                    self._poser_run(agent_id, etape="invité à vérifier lui-même")
                    messages.append({"role": "user", "content": REGARDE_DABORD})
                    continue
                if acte["type"] == "aide":
                    return self._fin(agent_id, "besoin_aide", resultat=acte["texte"])
                # type == "outil" : le nom DOIT être dans la liste blanche, sinon refus (jamais exécuté)
                nom = acte["nom"]
                if nom not in CAPACITES:
                    with self.lock:
                        self.runs.setdefault(agent_id, {}).setdefault("outils", []).append({"nom": nom, "refuse": True})
                    self._poser_run(agent_id, etape="outil refusé : « %s »" % nom)
                    return self._fin(agent_id, "besoin_aide",
                                     resultat="L'agent a demandé un outil non autorisé (« %s ») : refusé. "
                                              "Une décision humaine est nécessaire." % nettoyer(nom, 40))
                if dernier:
                    # On lui a demandé de conclure et il redemande une capacité : rien n'est exécuté. S'il a écrit
                    # autre chose que sa demande, c'est sa réponse ; sinon on dit clairement quoi faire.
                    texte = sans_outil(reponse)
                    if texte:
                        return self._fin(agent_id, "termine", resultat=texte)
                    break
                suite = "\n\n" + CONCLURE if i >= MAX_ITER - 2 else ""
                if nom in vus:                          # déjà lu : on ne relance pas la capacité
                    messages.append({"role": "user", "content": DEJA_LU % nom + suite})
                    continue
                resultat = self.executer_capacite(nom)
                vus.append(nom)
                with self.lock:
                    self.runs.setdefault(agent_id, {}).setdefault("outils", []).append({"nom": nom, "refuse": False})
                self._poser_run(agent_id, etape="consulte : %s" % CAPACITES[nom][0])
                messages.append({"role": "user", "content": "Résultat de « %s » :\n%s%s" % (nom, resultat, suite)})
            return self._fin(agent_id, "besoin_aide",
                             resultat="L'agent a consulté ce qu'il fallait mais n'a pas su conclure. Pose-lui une "
                                      "question plus précise (par exemple « Est-ce que tout va bien sur la tour ? »), "
                                      "ou choisis un modèle plus capable dans les réglages du cerveau.")
        except ApiError as ex:
            return self._fin(agent_id, "erreur", resultat=ex.message)
        except Exception as ex:
            return self._fin(agent_id, "erreur", resultat="Erreur interne : %s" % str(ex)[:120])

    def _fin(self, agent_id, etat, resultat):
        return self._poser_run(agent_id, etat=etat, progression=100 if etat == "termine" else 100,
                               resultat=nettoyer_lignes(resultat, RESULTAT_MAX), fin=int(self.sys.now()))

    def assigner(self, agent_id, prompt):
        """Lance la tâche. Sur le vrai système, dans un fil (l'appel au modèle est lent) ; sinon tout de
        suite (simulation, tests : rien ne sort, le cerveau factice répond)."""
        agent = self._trouver(agent_id)
        if not agent:
            raise ApiError(404, "Agent inconnu.", "agent")
        with self.lock:
            en_cours = self.runs.get(agent_id, {}).get("etat") in ("travaille",)
        if en_cours:
            raise ApiError(409, "Cet agent travaille déjà. Attends qu'il ait fini.", "occupe")
        prompt = nettoyer(prompt, PROMPT_MAX)
        self._poser_run(agent_id, etat="travaille", tache=prompt, progression=2, resultat=None, etapes=[],
                        outils=[], debut=int(self.sys.now()), fin=None, erreur=None)
        if self.reel:
            threading.Thread(target=self.executer_tache, args=(agent_id, prompt), name="ydz-agent",
                             daemon=True).start()
        else:
            try:
                self.executer_tache(agent_id, prompt)
            except ApiError:
                raise
        return {"ok": True, "agent": agent_id, "etat": self.runs.get(agent_id, {}).get("etat")}

    def annuler(self, agent_id):
        if not self._trouver(agent_id):                    # audit P-04 : un identifiant inconnu faisait grossir self.runs
            raise ApiError(404, "Agent inconnu.", "agent")
        self._poser_run(agent_id, etat="en_attente", tache=None, progression=0, resultat=None, fin=None)
        return {"ok": True}

    # --- réglages du cerveau ----------------------------------------------------------------------
    def cerveau_reglages(self):
        r = dict(self.state.get("agents_cerveau") or {})
        r.setdefault("mode", "local")
        r.setdefault("modele", "llama3.2:3b")
        r.setdefault("online_base", "")
        r.setdefault("online_cle", "")
        r.setdefault("online_actif", False)
        return r

    def cerveau_reglages_clair(self):
        return self.cerveau_reglages()          # usage interne : avec la clé en clair

    def regler_cerveau(self, b):
        r = self.cerveau_reglages()
        if "mode" in b:
            if b["mode"] not in ("local", "online"):
                raise ApiError(400, "Le cerveau est « local » (Ollama) ou « online » (API).", "mode")
            r["mode"] = b["mode"]
        if "modele" in b:
            v = nettoyer(b["modele"], 60)
            if v and not re.match(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,58}$", v):
                raise ApiError(400, "Nom de modèle invalide.", "modele")
            r["modele"] = v or r["modele"]
        if "online_base" in b:
            v = str(b["online_base"] or "").strip().rstrip("/")
            if v and not re.match(r"^https://[A-Za-z0-9.-]+(:\d{1,5})?(/[A-Za-z0-9._/-]*)?$", v):
                raise ApiError(400, "Adresse d'API invalide (elle commence par https://).", "online_base")
            # A-19-01 : l'API en ligne doit être sur Internet, jamais une adresse interne (sinon on pourrait
            # faire envoyer la clé d'API vers le réseau local / le loopback / une métadonnée).
            if v and self.reel and not hote_public(urlsplit(v).hostname or ""):
                raise ApiError(400, "Adresse refusée : l'API doit être sur Internet, pas sur le réseau local.",
                               "online_base")
            r["online_base"] = v
        if "online_cle" in b:
            v = b["online_cle"]
            if v in (None, ""):
                r["online_cle"], r["online_actif"] = "", False
            elif v != MASQUE:
                if not isinstance(v, str) or not 8 <= len(v) <= 200:
                    raise ApiError(400, "Clé d'API invalide.", "online_cle")
                r["online_cle"] = v.strip()
        if "online_actif" in b:
            if not isinstance(b["online_actif"], bool):
                raise ApiError(400, "Champ « online_actif » invalide.", "online_actif")
            r["online_actif"] = b["online_actif"]
        if r["online_actif"] and (not r["online_base"] or not r["online_cle"]):
            raise ApiError(400, "Renseigne l'adresse de l'API et la clé avant de l'activer.", "online_cle")
        self.state.set("agents_cerveau", r)
        if r["mode"] != "local":
            # 1.0.47 (A47-06) : un téléchargement du modèle local n'a plus de sens : on l'arrête tout de suite.
            self.modele.annuler("Téléchargement arrêté : le cerveau est passé sur une API en ligne.")
        return self.cerveau_status()

    def ollama_installe(self):
        """Détecte si l'app Ollama est posée sur un nœud (sans jamais la lancer ni l'installer).
        Résultat mis en cache ~30 s : /api/etat est interrogé souvent, inutile de reparcourir les nœuds à chaque fois."""
        now = self.sys.monotonic()
        cache = getattr(self, "_ollama_cache", None)
        if cache is not None and now < cache[1]:
            return cache[0]
        trouve = False
        try:
            for n in self.hub.nodes(self.hub.node.status()):
                if any(a.get("id") == "ollama" for a in n.get("apps", [])):
                    trouve = True
                    break
        except Exception:
            pass
        self._ollama_cache = (trouve, now + 30)
        return trouve

    def modele_present(self, reglages=None):
        """1.0.47 : le modèle local des réglages est-il téléchargé ? True / False / None (inconnu, Ollama absent,
        cerveau en ligne). Jamais bloquant (voir ModeleLocal.present)."""
        r = reglages or self.cerveau_reglages()
        if r.get("mode") != "local":
            return None
        return self.modele.present(r.get("modele"))

    def cerveau_status(self):
        r = self.cerveau_reglages()
        return {"mode": r["mode"], "modele": r["modele"], "online_base": r["online_base"],
                "online_cle_definie": bool(r["online_cle"]), "online_actif": r["online_actif"],
                "ollama_installe": self.ollama_installe(), "modele_present": self.modele_present(r),
                **self._bloc_modele(r)}

    def _bloc_modele(self, r):
        """1.0.47 : ce que l'interface doit savoir pour proposer (ou non) le bouton de téléchargement."""
        return {"ollama_hub": self.modele.disponible(), "modele_bibliotheque": modele_bibliotheque(r.get("modele")),
                "telechargement": self.modele.status()}

    # --- réglages du Canal Claude -----------------------------------------------------------------
    def canal_reglages(self):
        r = dict(self.state.get("agents_canal") or {})
        if not r.get("sujet"):
            r["sujet"] = sujet_aleatoire()
        if not r.get("cle"):
            r["cle"] = cle_aleatoire()
        r.setdefault("serveur", NTFY_SERVEUR)
        r.setdefault("actif", False)
        if "sujet" not in (self.state.get("agents_canal") or {}) or "cle" not in (self.state.get("agents_canal") or {}):
            self.state.set("agents_canal", r)
        return r

    def regler_canal(self, b):
        r = self.canal_reglages()
        if "actif" in b:
            if not isinstance(b["actif"], bool):
                raise ApiError(400, "Champ « actif » invalide.", "actif")
            r["actif"] = b["actif"]
        if b.get("rotation") is True:                 # nouvelle clé (et nouveau sujet) : on invalide l'ancienne
            r["cle"] = cle_aleatoire()
            r["sujet"] = sujet_aleatoire()
            with self.canal.lock:
                self.canal.distants.clear()
                self.canal.nonces.clear()
        if "serveur" in b:
            v = str(b["serveur"] or NTFY_SERVEUR).strip()
            if not RE_SERVEUR.match(v):
                raise ApiError(400, "Adresse du serveur ntfy invalide (exemple : https://ntfy.sh).", "serveur")
            r["serveur"] = v.rstrip("/")
        self.state.set("agents_canal", r)
        return self.canal_status()

    def canal_status(self, avec_secret=False):
        r = self.canal_reglages()
        out = {"actif": r["actif"], "sujet": r["sujet"], "serveur": r["serveur"],
               "cle_definie": bool(r["cle"]), "erreur": self.canal.erreur}
        if avec_secret:                               # rendu seulement à une session (jamais anonyme)
            out["cle"] = r["cle"]
        return out

    # --- réglages des bureaux (thème, boîte de dialogue, panneau) ---------------------------------
    def bureaux_reglages(self):
        r = dict(self.state.get("agents_bureaux") or {})
        r.setdefault("theme", "auto")         # auto (jour/nuit réels) | jour | nuit
        r.setdefault("dialogue_vitesse", 45)  # caractères/s de la boîte de dialogue
        r.setdefault("dialogue_taille", 20)   # px
        r.setdefault("panneau", True)         # panneau « Équipe d'agents »
        r.setdefault("boite", True)           # boîte de dialogue RPG
        return r

    def regler_bureaux(self, b):
        r = self.bureaux_reglages()
        if b.get("theme") in ("auto", "jour", "nuit"):
            r["theme"] = b["theme"]
        if isinstance(b.get("dialogue_vitesse"), (int, float)) and not isinstance(b.get("dialogue_vitesse"), bool):
            r["dialogue_vitesse"] = int(max(5, min(120, b["dialogue_vitesse"])))
        if isinstance(b.get("dialogue_taille"), (int, float)) and not isinstance(b.get("dialogue_taille"), bool):
            r["dialogue_taille"] = int(max(12, min(40, b["dialogue_taille"])))
        for k in ("panneau", "boite"):
            if isinstance(b.get(k), bool):
                r[k] = b[k]
        self.state.set("agents_bureaux", r)
        return r

    # --- instantané pour /api/etat et /api/agents -------------------------------------------------
    def _run_public(self, agent_id):
        with self.lock:
            run = dict(self.runs.get(agent_id) or {})
        return {"etat": run.get("etat", "en_attente"), "tache": run.get("tache"),
                "progression": run.get("progression", 0), "resultat": run.get("resultat"),
                "etapes": list(run.get("etapes") or [])[-4:], "fin": run.get("fin")}

    def snapshot(self):
        """Ce que /api/etat porte sous « agents » : jamais de secret (clés masquées)."""
        c = self.cerveau_reglages()
        equipe = [{"id": a["id"], "nom": nettoyer(a["nom"], 24), "couleur": a["couleur"],
                   "perso": a.get("perso"), "bureau": a.get("bureau"),
                   "run": self._run_public(a["id"])} for a in self.roster()]
        return {"equipe": equipe, "distants": self.canal.status(), "bureaux": self.bureaux_reglages(),
                "cerveau": {"mode": c["mode"], "modele": c["modele"],
                            "en_ligne_actif": c["online_actif"], "ollama_installe": self.ollama_installe(),
                            "modele_present": self.modele_present(c), **self._bloc_modele(c)},
                "canal_actif": bool((self.state.get("agents_canal") or {}).get("actif"))}

    def status(self):
        """GET /api/agents : roster + état + réglages (secrets masqués)."""
        return {"equipe": [dict(a, run=self._run_public(a["id"])) for a in self.roster()],
                "distants": self.canal.status(), "cerveau": self.cerveau_status(),
                "canal": self.canal_status(), "bureaux": self.bureaux_reglages(),
                "capacites": liste_capacites()}

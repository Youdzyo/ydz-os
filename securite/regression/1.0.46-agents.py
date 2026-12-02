#!/usr/bin/env python3
"""Régression 1.0.46 — les agents concluent au lieu d'abandonner.

    python3 securite/regression/1.0.46-agents.py [dossier src]

Le démon en simulation, avec un faux modèle (aucun réseau). Vérifie : un modèle qui consulte à chaque tour est
amené à répondre au dernier tour ; une capacité déjà lue n'est pas relancée ; rien n'est exécuté au dernier tour ;
un outil hors liste blanche est toujours refusé (y compris au dernier tour) ; les bornes tiennent (tours, durée,
longueur) ; le message « modèle absent » donne la bonne commande.
"""
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.dont_write_bytecode = True

from ydz import agents as AG             # noqa: E402
from ydz import config                   # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""))
    if not ok:
        echecs.append(ident)


class FauxModele:
    """Rend les réponses données, dans l'ordre ; garde ce qu'on lui a envoyé."""
    def __init__(self, reponses):
        self.reponses, self.vus = list(reponses), []

    def interroger(self, messages, reglages):
        self.vus.append([dict(m) for m in messages])
        r = self.reponses[min(len(self.vus) - 1, len(self.reponses) - 1)]
        if isinstance(r, Exception):
            raise r
        return r


s = SimSystem("forge", SRC)
node = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), SRC)
ag = node.hub.agents
agent = ag.roster()[0]["id"]
appels = []
vraie = ag.executer_capacite
ag.executer_capacite = lambda nom: (appels.append(nom), vraie(nom))[1]


def lancer(reponses, tache="test"):
    del appels[:]
    m = FauxModele(reponses)
    return ag.executer_tache(agent, tache, cerveau=m), m


# ------------------------------------------------------------------------------------------ 1. le cas de Justin
run, m = lancer(["OUTIL: noeuds", "OUTIL: alertes", "OUTIL: apps", "Tout va bien : la tour est en ligne."])
dernier = m.vus[-1][-1]["content"]
verifier("A1", run["etat"] == "termine" and run["resultat"].startswith("Tout va bien") and len(m.vus) == 4,
         "trois consultations puis une réponse : la tâche se termine", (run["etat"], len(m.vus)))
verifier("A2", AG.CONCLURE in dernier and "apps" in dernier and AG.CONCLURE not in m.vus[1][-1]["content"],
         "avant le dernier tour, le modèle est prévenu que c'est le moment de conclure (et pas plus tôt)")
verifier("A3", appels == ["noeuds", "alertes", "apps"] and "rédige sa réponse" in run["etapes"],
         "trois capacités lues, une étape « rédige sa réponse »", (appels, run["etapes"]))

# modèle têtu : il redemande une capacité au dernier tour
run, m = lancer(["OUTIL: noeuds", "OUTIL: alertes", "OUTIL: apps", "OUTIL: reseau"])
verifier("A4", run["etat"] == "besoin_aide" and "plus précise" in run["resultat"] and appels == ["noeuds", "alertes", "apps"]
         and len(m.vus) == AG.MAX_ITER,
         "modèle qui ne conclut jamais : rien n'est exécuté au dernier tour, message clair, %d tours au plus" % AG.MAX_ITER,
         (run["etat"], appels))
run, m = lancer(["OUTIL: noeuds", "OUTIL: alertes", "OUTIL: apps",
                 "Les trois nœuds sont en ligne et aucune alerte n'est ouverte.\nOUTIL: reseau"])
verifier("A5", run["etat"] == "termine" and run["resultat"].startswith("Les trois nœuds") and "OUTIL" not in run["resultat"]
         and "reseau" not in appels,
         "au dernier tour, une réponse suivie d'une demande de capacité : la réponse est gardée, la demande ignorée",
         run["resultat"])

# ------------------------------------------------------------------------------------------ 2. capacité déjà lue
run, m = lancer(["OUTIL: noeuds", "OUTIL: noeuds", "OUTIL: NOEUDS", "Trois nœuds en ligne, rien à signaler."])
verifier("B1", appels == ["noeuds"] and run["etat"] == "termine" and (AG.DEJA_LU % "noeuds") in m.vus[2][-1]["content"],
         "la même capacité demandée trois fois n'est lue qu'une fois ; le modèle est prévenu", appels)
verifier("B2", len([o for o in run["outils"] if not o["refuse"]]) == 1, "le journal des outils ne compte qu'une lecture", run["outils"])

# ------------------------------------------------------------------------------------------ 3. liste blanche
for ident, reponses in (("C1", ["OUTIL: shell"]), ("C2", ["OUTIL: noeuds", "OUTIL: alertes", "OUTIL: apps", "OUTIL: rm_rf"])):
    run, m = lancer(reponses)
    verifier(ident, run["etat"] == "besoin_aide" and "non autorisé" in run["resultat"]
             and run["outils"][-1] == {"nom": reponses[-1].split(": ")[1], "refuse": True}
             and reponses[-1].split(": ")[1] not in appels,
             "outil hors liste blanche : refusé, jamais exécuté%s" % (" (même au dernier tour)" if ident == "C2" else ""),
             run["resultat"][:60])
run, m = lancer(["Bonjour Justin, tout est prêt."])
verifier("C3", run["etat"] == "termine" and appels == [] and len(m.vus) == 1, "réponse directe : aucun outil, un seul tour")
run, m = lancer(["AIDE: demander à Claude de vérifier", "OUTIL: etat_tour", "Oui, tout va bien : 48 °C."],
                "Est-ce que tout va bien sur la tour ?")
verifier("C4", run["etat"] == "termine" and appels == ["etat_tour"] and AG.REGARDE_DABORD in m.vus[1][-1]["content"]
         and "invité à vérifier lui-même" in run["etapes"],
         "il demande de l'aide sans avoir rien consulté : renvoyé vers ses capacités, il vérifie et répond",
         (run["etat"], run["resultat"]))
run, m = lancer(["AIDE: faut-il redémarrer la tour ?", "AIDE: faut-il redémarrer la tour ?"])
verifier("C5", run["etat"] == "besoin_aide" and "redémarrer" in run["resultat"] and len(m.vus) == 2 and appels == [],
         "s'il redemande de l'aide, sa demande est transmise (une seule relance)", len(m.vus))
run, m = lancer(["OUTIL: apps", "AIDE: faut-il désinstaller Jellyfin ?"])
verifier("C6", run["etat"] == "besoin_aide" and "Jellyfin" in run["resultat"] and len(m.vus) == 2,
         "demande d'aide après une consultation : transmise telle quelle")
verifier("C7", "etat_tour" in AG.CAPACITES and "OUTIL: etat_tour" in AG.invite_systeme() and "%%" not in AG.invite_systeme(),
         "les consignes donnent un exemple complet avec une capacité qui existe")

# ------------------------------------------------------------------------------------------ 3b. réponse vide
run, m = lancer(["", "Oui, tout va bien sur la tour."], "Est-ce que tout va bien sur la tour ?")
verifier("V1", run["etat"] == "termine" and run["resultat"].startswith("Oui") and len(m.vus) == 2
         and AG.REPONSE_VIDE in m.vus[1][-1]["content"] and "réponse vide : nouvel essai" in run["etapes"],
         "réponse vide : ce n'est pas une réponse, le modèle est relancé et répond", (run["etat"], run["resultat"]))
run, m = lancer(["  \n ", "", "\u200b", ""])
verifier("V2", run["etat"] == "besoin_aide" and "rien répondu" in run["resultat"] and len(m.vus) == AG.MAX_ITER,
         "toujours vide : %d tours au plus, puis un message clair (plus de « Terminé. » sans rien)" % AG.MAX_ITER,
         (run["etat"], len(m.vus)))
run, m = lancer(["OUTIL: noeuds", "", "Trois nœuds en ligne."])
verifier("V3", run["etat"] == "termine" and appels == ["noeuds"] and run["resultat"] == "Trois nœuds en ligne.",
         "vide après une consultation : relancé, la réponse arrive")
verifier("V4", all(msg["content"].strip() for tour in m.vus for msg in tour),
         "aucun message vide n'est renvoyé au modèle")

# ------------------------------------------------------------------------------------------ 3c. mises à jour
lancees = []
vraie_run, vraie_spawn = s.run, getattr(s, "spawn", None)
s.run = lambda *a, **k: (lancees.append(a), vraie_run(*a, **k))[1]
ecrits = []
vraie_write = s.write
s.write = lambda path, *a, **k: (ecrits.append(path), vraie_write(path, *a, **k))[1]
run, m = lancer(["OUTIL: mises_a_jour", "YDZ OS est à jour."], "Est-ce qu'il y a des mises à jour ?")
lu = m.vus[1][-1]["content"]
s.run, s.write = vraie_run, vraie_write
verifier("M1", run["etat"] == "termine" and appels == ["mises_a_jour"] and "YDZ OS installé : version" in lu
         and open(os.path.join(SRC, "VERSION")).read().strip() in lu,
         "capacité « mises à jour » : la version installée et ce qui est disponible", lu[:160])
verifier("M2", not lancees and not [p for p in ecrits if "maj" in p or "paquet" in p],
         "lecture seule : aucune commande lancée, rien de téléchargé ni d'écrit pour les mises à jour", (lancees, ecrits))
node.hub.majydz.status = lambda: {"version_installee": "1.0.46", "disponibles": [{"version": "<b>9.9.9</b>" + "x" * 500}],
                                  "erreur": "\u202eévil" * 80, "auto_nuit": True}
texte = AG._cap_maj(node.hub)
verifier("M3", "<" not in texte and "\u202e" not in texte and len(texte) < 600 and "activée" in texte,
         "ce que rend la capacité est nettoyé et borné, même si l'état contient n'importe quoi", len(texte))
del node.hub.majydz.status

# ------------------------------------------------------------------------------------------ 3d. retours à la ligne
run, m = lancer(["Je regarde l'état des nœuds.\nOUTIL: noeuds", "Voici :\n- forge : en ligne\n- vault : en ligne"])
verifier("L1", appels == ["noeuds"] and run["etat"] == "termine",
         "« phrase, puis OUTIL: … à la ligne » est bien une demande de capacité (avant : prise pour la réponse)", appels)
verifier("L2", run["resultat"] == "Voici :\n- forge : en ligne\n- vault : en ligne",
         "la réponse garde ses lignes", repr(run["resultat"]))
verifier("L3", "\n- " in m.vus[1][-1]["content"], "le résultat d'une capacité arrive au modèle ligne par ligne, plus collé")
formes = {"**OUTIL:** apps": "apps", "- OUTIL : etat_tour": "etat_tour", "`OUTIL: reseau`": "reseau", "outil = NOEUDS": "noeuds"}
lus = {f: AG.analyser_reponse(AG.nettoyer_lignes(f, 200)).get("nom") for f in formes}
verifier("L4", lus == formes, "mises en forme de petit modèle reconnues (gras, tiret, accent grave)", lus)
phrases = ["Utilise un outil: marteau", "OUTILS: x", "Je pense que l'outil: noeuds est utile"]
verifier("L5", all(AG.analyser_reponse(x)["type"] == "final" for x in phrases), "une phrase qui contient le mot « outil » reste une réponse")
sale = "a\r\n\r\n  b\tc\n<script>\n\u202e\n\x00\x1b[31mrouge" + "\n" * 50 + "fin"
propre_ = AG.nettoyer_lignes(sale, 500)
verifier("L6", propre_ == "a\nb c\n‹script›\n[31mrouge\nfin" and AG.nettoyer_lignes(None) == "" and len(AG.nettoyer_lignes("x\n" * 9999, 100)) <= 100,
         "nettoyer_lignes : ni balisage, ni caractère de contrôle, ni ligne vide ; borné", repr(propre_))

# ------------------------------------------------------------------------------------------ 4. bornes
run, m = lancer(["OUTIL: noeuds", "OUTIL: alertes", "OUTIL: apps", "x" * 50000])
verifier("D1", run["etat"] == "termine" and len(run["resultat"]) <= AG.RESULTAT_MAX, "réponse énorme : bornée", len(run["resultat"]))
verifier("D2", all(len(msg["content"]) <= AG.CAPACITE_MAX + 400 for msg in m.vus[-1][2:] if msg["role"] == "user"),
         "ce qui retourne au modèle reste borné")
verifier("D3", AG.MAX_ITER == 4 and AG.TACHE_TIMEOUT <= 300 and AG.MODELE_TIMEOUT <= 120 and AG.JETONS_MAX <= 512,
         "bornes : %d tours, %d s par tâche, %d s par réponse" % (AG.MAX_ITER, AG.TACHE_TIMEOUT, AG.MODELE_TIMEOUT))
horloge = [0.0]
vraie_mono = s.monotonic
s.monotonic = lambda: horloge[0]


class Lent(FauxModele):
    def interroger(self, messages, reglages):
        horloge[0] += AG.TACHE_TIMEOUT + 1
        return FauxModele.interroger(self, messages, reglages)


del appels[:]
lent = Lent(["OUTIL: noeuds", "OUTIL: alertes", "fini"])
run = ag.executer_tache(agent, "test", cerveau=lent)
s.monotonic = vraie_mono
verifier("D4", run["etat"] == "erreur" and "trop de temps" in run["resultat"] and len(lent.vus) == 1,
         "tâche trop longue : arrêtée dès le tour suivant", (run["etat"], len(lent.vus)))
run, m = lancer([ApiError(503, "Ollama ne répond pas.", "ollama_absent")])
verifier("D5", run["etat"] == "erreur" and "Ollama" in run["resultat"], "modèle injoignable : erreur affichée, pas de plantage")
verifier("D6", AG.sans_outil("OUTIL: noeuds") == "" and AG.sans_outil("ok\nOUTIL: apps") == ""
         and AG.sans_outil("<b>Tout</b> va bien sur la tour.\n outil = apps") == "‹b›Tout‹/b› va bien sur la tour.",
         "sans_outil : retire les demandes, nettoie le balisage, ignore un texte trop court")

# ------------------------------------------------------------------------------------------ 5. message « modèle absent »
class SysAbsent:
    def http(self, *a, **k):
        return 404, {"error": "model not found"}


cerveau = AG.Cerveau(ag)
cerveau.sys = SysAbsent()
try:
    cerveau._ollama([], {"modele": "llama3.2:3b"})
    msg = ""
except ApiError as ex:
    msg = ex.message
verifier("E1", "sudo docker exec ydz-ollama-ollama-1 ollama pull llama3.2:3b" in msg,
         "modèle absent : la commande indiquée est celle qui marche sur la tour (Ollama est dans un conteneur)", msg)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

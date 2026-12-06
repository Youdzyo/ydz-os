#!/usr/bin/env python3
"""Régression 1.0.48 — la mission d'équipe : une demande pour toute l'équipe, traitée ensemble.

    python3 securite/regression/1.0.48-mission.py [dossier src]

Le démon en simulation, avec un faux modèle (aucun réseau). Vérifie : le déroulé complet (réunion, parts, notes,
réponse commune) et le contrat de données exact ; N membres + 1 appels au modèle, jamais en parallèle ; les replis
(synthèse vide ou en erreur, chiffres inventés, membre en erreur ou muet, « RIEN ») ; les refus (moins de deux agents
libres, mission déjà en cours, tâche individuelle pendant la mission, agent occupé non enrôlé) ; l'annulation à chaque
phase et l'effacement ; les bornes (durée, longueurs, 6 membres) ; les textes hostiles (une sortie du modèle ne
déclenche jamais une capacité hors de la part du membre) ; aucune écriture d'état par étape ; le niveau d'accès de la
route et le contrôle d'Origin, par le vrai serveur HTTP sur 127.0.0.1.
"""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "..", "..", "src"))
TMP = tempfile.mkdtemp(prefix="ydz-1048-")
BASE = os.path.join(TMP, "src")
shutil.copytree(SRC, BASE, ignore=shutil.ignore_patterns("__pycache__"))
sys.path.insert(0, os.path.join(BASE, "lib"))
sys.dont_write_bytecode = True

from ydz import agents as AG             # noqa: E402
from ydz import auth as authmod          # noqa: E402
from ydz import config                   # noqa: E402
from ydz.core import ApiError            # noqa: E402
from ydz.daemon import serve             # noqa: E402
from ydz.node import Node                # noqa: E402
from ydz.sim import SimSystem            # noqa: E402

echecs = []
CLES_MISSION = {"n", "tache", "etat", "phase", "progression", "membres", "rapporteur", "resultat", "debut", "fin"}
CLES_MEMBRE = {"id", "nom", "couleur", "part", "etat", "note"}


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail != "" else ""))
    if not ok:
        echecs.append(ident)


class FauxModele:
    """Rend les réponses données, dans l'ordre (une exception est levée). Garde ce qu'on lui a envoyé, compte les
    appels simultanés, et peut appeler une fonction à chaque appel (pour regarder l'état pendant la mission)."""
    def __init__(self, reponses, pendant=None, attente=None):
        self.reponses, self.vus, self.pendant, self.attente = list(reponses), [], pendant, attente
        self.actifs, self.max_actifs, self.verrou = 0, 0, threading.Lock()

    def interroger(self, messages, reglages):
        with self.verrou:
            self.actifs += 1
            self.max_actifs = max(self.max_actifs, self.actifs)
        try:
            self.vus.append([dict(m) for m in messages])
            if self.pendant:
                self.pendant(len(self.vus))
            if self.attente:
                self.attente(len(self.vus))
            r = self.reponses[min(len(self.vus) - 1, len(self.reponses) - 1)]
            if isinstance(r, Exception):
                raise r
            return r
        finally:
            with self.verrou:
                self.actifs -= 1


def nouveau(nb_agents=3):
    s = SimSystem("forge", BASE)
    node = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), BASE)
    ag = node.hub.agents
    while len(ag.roster()) < nb_agents:
        ag.creer("Recrue")
    while len(ag.roster()) > nb_agents:
        ag.supprimer(ag.roster()[-1]["id"])
    appels = []
    vraie = ag.executer_capacite
    ag.executer_capacite = lambda nom: (appels.append(nom), vraie(nom))[1]
    return s, node, ag, appels


def attendre(cond, delai=5.0):
    fin = time.time() + delai
    while time.time() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


# ============================================================================================ 1. le déroulé complet
s, node, ag, appels = nouveau(3)
ids = [a["id"] for a in ag.roster()]
vu_pendant = []


def regarder(i):
    m = ag.mission_publique()
    vu_pendant.append({"phase": m["phase"], "prog": m["progression"],
                       "membres": [(x["etat"], x["note"]) for x in m["membres"]],
                       "runs": [ag._run_public(x) for x in ids]})


NOTES = ["La tour va bien : 49 °C, processeur à 14 %.", "Aucune alerte en cours.", "YDZ OS est à jour."]
SYNTH = "Tout va bien, Justin : 49 °C et aucune alerte.\nYDZ OS est à jour."
m1 = FauxModele(NOTES + [SYNTH], pendant=regarder)
ecrits = []
# Une première lecture de « alertes » passe par hub.snapshot, qui pose une fois pour toutes les réglages par défaut de
# la sauvegarde (comportement d'avant 1.0.48, pas une écriture « par étape ») : on lit chaque capacité une fois avant.
for c in AG.CAPACITES:
    ag.executer_capacite(c)
del appels[:]
vraie_write, vraie_append, vrai_set = s.write, s.append, node.state.set
s.write = lambda path, *a, **k: (ecrits.append(path), vraie_write(path, *a, **k))[1]
s.append = lambda path, *a, **k: (ecrits.append(path), vraie_append(path, *a, **k))[1]
node.state.set = lambda *a, **k: (ecrits.append("state:" + str(a[0])), vrai_set(*a, **k))[1]
r = ag.lancer_mission("Fais le point complet sur la tour.", cerveau=m1)
s.write, s.append, node.state.set = vraie_write, vraie_append, vrai_set
mp = ag.mission_publique()
verifier("A1", r["ok"] and mp["etat"] == "termine" and mp["phase"] == "fini" and mp["progression"] == 100
         and mp["resultat"] == SYNTH and mp["n"] == 1 and isinstance(mp["fin"], int) and isinstance(mp["debut"], int),
         "mission complète : terminée, réponse commune du rapporteur", (mp["etat"], mp["resultat"]))
verifier("A2", set(mp) == CLES_MISSION and all(set(x) == CLES_MEMBRE for x in mp["membres"])
         and mp["rapporteur"] == ids[0] and [x["id"] for x in mp["membres"]] == ids,
         "contrat de données exact (mission et membres), le premier membre est le rapporteur", sorted(mp))
verifier("A3", len(m1.vus) == len(ids) + 1 and m1.max_actifs == 1,
         "appels au modèle = membres + 1, jamais deux à la fois", (len(m1.vus), m1.max_actifs))
parts = AG.partager(3)
verifier("A4", appels == [c for p in parts for c in p] and [x["part"] for x in mp["membres"]] == [AG.libelle_part(p) for p in parts]
         and all(len(p) in (1, 2) for p in parts),
         "chaque membre lit SA part (tour de rôle, une ou deux capacités), dans l'ordre", appels)
autres_ok = True
for i, p in enumerate(parts):
    texte = m1.vus[i][-1]["content"]
    mes_libelles = [AG.CAPACITES[c][0] for c in p]
    autres = [AG.CAPACITES[c][0] for q in parts if q is not p for c in q]
    autres_ok &= all(l in texte for l in mes_libelles) and not any(("« %s »" % l) in texte for l in autres)
verifier("A5", autres_ok and all("Fais le point complet" in v[-1]["content"] for v in m1.vus),
         "chaque appel reçoit la demande + ce que CE membre a lu (rien des autres)")
synth = m1.vus[-1][-1]["content"]
verifier("A6", all(n in synth for n in NOTES) and all(x["nom"] in synth for x in mp["membres"])
         and AG.SYNTHESE_SYSTEME.split("%s")[0] in m1.vus[-1][0]["content"],
         "la synthèse reçoit la demande et les notes de chacun, avec leur nom")
verifier("A7", [v["phase"] for v in vu_pendant] == ["travail", "travail", "travail", "synthese"]
         and [v["prog"] for v in vu_pendant] == sorted(v["prog"] for v in vu_pendant),
         "phases vues pendant les appels : travail ×3 puis synthese ; la progression ne recule jamais",
         [v["phase"] for v in vu_pendant])
v2 = vu_pendant[1]
verifier("A8", v2["membres"][0] == ("termine", NOTES[0]) and v2["membres"][1][0] == "travaille" and v2["membres"][2] == ("attend", None),
         "pendant la part de Scout : Docteur a rendu sa note, Pixel attend", v2["membres"])
runs_ok = all(run["etat"] == "travaille" and run["mission"] == 1 and run["tache"] == "Fais le point complet sur la tour."
              for v in vu_pendant for run in v["runs"])
verifier("A9", runs_ok and "consulte : " + AG.CAPACITES[parts[0][0]][0] in vu_pendant[1]["runs"][0]["etapes"],
         "pendant la mission, chaque run porte mission: 1, etat travaille (même part finie), la demande et ses étapes")
fin_runs = [ag._run_public(x) for x in ids]
verifier("A10", all(run["etat"] == "termine" and run["mission"] == 1 for run in fin_runs)
         and [run["resultat"] for run in fin_runs] == NOTES,
         "à la fin, chaque run est « termine » et son résultat est la note du membre", [run["resultat"] for run in fin_runs])
verifier("A11", ecrits == [], "aucune écriture d'état ni de fichier pendant la mission", ecrits)
snap, st = ag.snapshot(), ag.status()
verifier("A12", snap["mission"] == mp and st["mission"] == mp and json.dumps(snap) and json.dumps(st)
         and all(a["run"].get("mission") == 1 for a in snap["equipe"]),
         "/api/etat (snapshot) et GET /api/agents (status) portent la même mission, sérialisable")
ag.runs[ids[0]]["etat"] = "termine"
indiv = FauxModele(["Seul : tout va bien."])
ag.executer_tache(ids[0], "test", cerveau=indiv)
verifier("A13", "mission" not in ag._run_public(ids[0]) and ag._run_public(ids[1]).get("mission") == 1,
         "une tâche individuelle après la mission : sa clé « mission » disparaît (les autres gardent la leur)")

# ============================================================================================ 2. replis
def mission(reponses, nb=3, tache="Fais le point.", **kw):
    s, node, ag, appels = nouveau(nb)
    m = FauxModele(reponses, **kw)
    ag.lancer_mission(tache, cerveau=m)
    return ag, m, ag.mission_publique(), appels


ag2, m, mp, _ = mission(NOTES + [""])
attendu = "\n".join("%s : %s" % (x["nom"], n) for x, n in zip(mp["membres"], NOTES))
verifier("B1", mp["etat"] == "termine" and mp["resultat"] == attendu and len(m.vus) == 4,
         "synthèse vide : la réponse commune est l'assemblage des notes (« Docteur : … », une ligne par membre)", mp["resultat"])
ag2, m, mp, _ = mission(NOTES + [ApiError(503, "Ollama ne répond pas.", "ollama_absent")])
verifier("B2", mp["etat"] == "termine" and mp["resultat"] == attendu, "synthèse en erreur : même repli")
ag2, m, mp, _ = mission(NOTES + ["Tout va bien : 72 °C et 5 alertes."])
verifier("B3", mp["resultat"] == attendu, "synthèse avec des chiffres absents des notes : repli sur l'assemblage", mp["resultat"])
ag2, m, mp, _ = mission(NOTES + ["OUTIL: reseau"])
verifier("B4", mp["resultat"] == attendu, "synthèse qui demande une capacité : rien n'est lu, repli sur l'assemblage")
ag2, m, mp, _ = mission([NOTES[0], ApiError(502, "Le modèle local a renvoyé une erreur (code 500).", "modele"), "", SYNTH])
mb = mp["membres"]
verifier("B5", mb[1]["etat"] == "erreur" and mb[1]["note"].startswith("(erreur du modèle") and mb[2]["note"] == AG.RIEN_A_SIGNALER
         and mb[2]["etat"] == "termine" and mp["etat"] == "termine" and len(m.vus) == 4,
         "un membre en erreur, un membre muet : notes claires, la mission continue et se termine", [x["note"] for x in mb])
verifier("B6", NOTES[0] in m.vus[-1][-1]["content"] and "Scout" not in m.vus[-1][-1]["content"]
         and "Pixel" not in m.vus[-1][-1]["content"], "la synthèse ne reçoit que les notes utiles")
ag2, m, mp, _ = mission(["RIEN", "**Rien.**", "« RIEN »"])
verifier("B7", mp["etat"] == "besoin_aide" and "rien trouvé d'utile" in mp["resultat"] and len(m.vus) == 3
         and all(x["note"] == AG.RIEN_A_SIGNALER for x in mp["membres"]),
         "tout le monde répond « RIEN » : pas d'appel de synthèse, message clair (besoin_aide)", (mp["etat"], len(m.vus)))
ag2, m, mp, _ = mission([ApiError(503, "Ollama ne répond pas sur ce nœud.", "ollama_absent")])
verifier("B8", mp["etat"] == "erreur" and "Ollama ne répond pas" in mp["resultat"] and len(m.vus) == 3
         and all(r["etat"] == "erreur" and r["resultat"] == mp["resultat"] for r in (ag2._run_public(x["id"]) for x in mp["membres"])),
         "modèle injoignable pour tous : mission en erreur avec le message, reporté sur chaque run", mp["resultat"])
ag2, m, mp, _ = mission([RuntimeError("boum")])
verifier("B9", mp["etat"] == "erreur" and "erreur interne" in mp["resultat"], "exception inattendue du modèle : erreur claire")
s3, node3, ag3, _ = nouveau(3)
ag3.executer_capacite = lambda nom: (_ for _ in ()).throw(RuntimeError("panne"))
ag3.lancer_mission("Fais le point.", cerveau=FauxModele(["x"]))
mp = ag3.mission_publique()
verifier("B10", mp["etat"] == "erreur" and mp["phase"] == "fini" and mp["resultat"],
         "panne inattendue au milieu : la mission finit quand même avec un message", mp["resultat"])
s3, node3, ag3, _ = nouveau(3)
ag3.lancer_mission("Fais le point.")      # le vrai Cerveau en simulation : aucun réseau, réponse immédiate
mp = ag3.mission_publique()
verifier("B11", mp["etat"] == "erreur" and "Ollama" in mp["resultat"],
         "simulation sans faux modèle : aucun réseau, la mission finit tout de suite en erreur claire", mp["resultat"][:60])

# ============================================================================================ 3. refus
s3, node3, ag3, _ = nouveau(1)
try:
    ag3.lancer_mission("Fais le point.", cerveau=FauxModele(["x"]))
    code = None
except ApiError as ex:
    code = (ex.status if hasattr(ex, "status") else None, ex.code, ex.message)
verifier("C1", code and code[1] == "equipe_trop_petite" and "deux agents" in code[2] and ag3.mission_publique() is None,
         "un seul agent dans l'équipe : refus clair, aucune mission", code)
s3, node3, ag3, _ = nouveau(3)
i3 = [a["id"] for a in ag3.roster()]
ag3.runs[i3[0]] = {"etat": "travaille", "tache": "x"}
ag3.runs[i3[1]] = {"etat": "travaille", "tache": "y"}
try:
    ag3.lancer_mission("Fais le point.", cerveau=FauxModele(["x"]))
    code = None
except ApiError as ex:
    code = ex.code
verifier("C2", code == "agents_occupes" and ag3.mission_publique() is None, "moins de deux agents libres : refus (409)", code)
s3, node3, ag3, _ = nouveau(4)
i3 = [a["id"] for a in ag3.roster()]
ag3.runs[i3[1]] = {"etat": "travaille", "tache": "tâche à lui", "etapes": []}
ag3.lancer_mission("Fais le point.", cerveau=FauxModele(["Note.", "Réponse."]))
mp = ag3.mission_publique()
verifier("C3", [x["id"] for x in mp["membres"]] == [i3[0], i3[2], i3[3]] and "mission" not in ag3.runs[i3[1]]
         and ag3.runs[i3[1]]["tache"] == "tâche à lui",
         "un agent déjà occupé n'est pas enrôlé, sa tâche n'est pas touchée", [x["nom"] for x in mp["membres"]])

# ============================================================================================ 4. en fil : en cours, refus, annulation
AG.MISSION_REUNION = 0.4
s4, node4, ag4, appels4 = nouveau(3)
ag4.reel = True                       # le chemin du vrai système (un fil), avec le faux modèle injecté
i4 = [a["id"] for a in ag4.roster()]
feu = threading.Event()
m4 = FauxModele(["Note A.", "Note B.", "Note C.", "Réponse commune."], attente=lambda n: feu.wait(5) if n == 1 else None)
ag4.lancer_mission("Fais le point.", cerveau=m4)
mp = ag4.mission_publique()
verifier("D1", mp["phase"] == "reunion" and mp["etat"] == "travaille" and len(m4.vus) == 0
         and all(x["etat"] == "attend" for x in mp["membres"]),
         "au lancement : phase « reunion », avant tout appel au modèle", mp["phase"])
refus = {}
for nom, fn in (("mission", lambda: ag4.lancer_mission("autre", cerveau=m4)), ("tache", lambda: ag4.assigner(i4[1], "x")),
                ("tache_directe", lambda: ag4.executer_tache(i4[1], "x", cerveau=m4)), ("annuler", lambda: ag4.annuler(i4[1])),
                ("supprimer", lambda: ag4.supprimer(i4[2]))):
    try:
        fn()
        refus[nom] = None
    except ApiError as ex:
        refus[nom] = ex.code
verifier("D2", refus == {"mission": "mission_en_cours", "tache": "mission", "tache_directe": "mission", "annuler": "mission",
                         "supprimer": "mission"} and len(ag4.roster()) == 3,
         "pendant la mission : 2e mission, tâche, réinitialisation et retrait d'un membre refusés", refus)
verifier("D3", attendre(lambda: len(m4.vus) == 1) and ag4.mission_publique()["phase"] == "travail",
         "le fil passe à « travail » et appelle le modèle pour le premier membre")
ag4.annuler_mission()
feu.set()
fil = ag4._fil_mission
fil.join(3)
mp = ag4.mission_publique()
verifier("D4", not fil.is_alive() and mp["etat"] == "annulee" and mp["phase"] == "fini" and len(m4.vus) == 1
         and mp["membres"][0]["note"] is None and all(x["etat"] in ("attend",) for x in mp["membres"]),
         "annulée pendant le travail : la réponse qui arrive après n'écrit rien, plus aucun appel, le fil s'arrête",
         (mp["etat"], len(m4.vus), [x["etat"] for x in mp["membres"]]))
verifier("D5", all(ag4._run_public(x) == {"etat": "en_attente", "tache": None, "progression": 0, "resultat": None, "etapes": [], "fin": None}
                   for x in i4),
         "annulée : les membres repassent en_attente, sans clé « mission »", ag4._run_public(i4[0]))
try:
    ag4.annuler_mission()
    code = None
except ApiError as ex:
    code = ex.code
verifier("D6", code == "mission", "annuler deux fois : refus clair (aucune mission en cours)")

# annulation pendant la réunion
AG.MISSION_REUNION = 3.0
m5 = FauxModele(["x"])
t0 = time.time()
ag4.lancer_mission("Fais le point.", cerveau=m5)
ag4.annuler_mission()
ag4._fil_mission.join(2)
verifier("D7", not ag4._fil_mission.is_alive() and time.time() - t0 < 1.5 and len(m5.vus) == 0
         and ag4.mission_publique()["etat"] == "annulee" and ag4.mission_publique()["n"] == 2,
         "annulée pendant la réunion : aucun appel, le fil s'arrête aussitôt (attente interrompue)")
AG.MISSION_REUNION = 0.05
# annulation pendant la synthèse
feu2 = threading.Event()
m6 = FauxModele(["Note A.", "Note B.", "Note C.", "Réponse commune."], attente=lambda n: feu2.wait(5) if n == 4 else None)
ag4.lancer_mission("Fais le point.", cerveau=m6)
verifier("D8", attendre(lambda: len(m6.vus) == 4) and ag4.mission_publique()["phase"] == "synthese"
         and ag4.mission_publique()["progression"] == 90, "phase « synthese » pendant le dernier appel")
ag4.annuler_mission()
feu2.set()
ag4._fil_mission.join(3)
mp = ag4.mission_publique()
verifier("D9", mp["etat"] == "annulee" and mp["resultat"] is None and len(m6.vus) == 4
         and [x["note"] for x in mp["membres"]] == ["Note A.", "Note B.", "Note C."],
         "annulée pendant la synthèse : la réponse arrivée trop tard est ignorée, les notes restent", mp["resultat"])
# relancer pendant qu'un fil finit encore sa phrase
feu3 = threading.Event()
m7 = FauxModele(["Note A.", "R."], attente=lambda n: feu3.wait(5) if n == 1 else None)
ag4.lancer_mission("Fais le point.", cerveau=m7)
attendre(lambda: len(m7.vus) == 1)
ag4.annuler_mission()
try:
    ag4.lancer_mission("Encore.", cerveau=m7)
    code = None
except ApiError as ex:
    code = ex.code
feu3.set()
ag4._fil_mission.join(3)
verifier("D10", code == "mission_en_cours" and threading.active_count() < 10,
         "annulée puis relancée aussitôt : refus tant que l'ancien fil n'a pas fini (jamais deux fils de mission)", code)
# fil complet, sans blocage, puis effacement
m8 = FauxModele(["Note A.", "Note B.", "Note C.", "Réponse commune."])
ag4.lancer_mission("Fais le point.", cerveau=m8)
ag4._fil_mission.join(5)
mp = ag4.mission_publique()
verifier("D11", mp["etat"] == "termine" and mp["resultat"] == "Réponse commune." and m8.max_actifs == 1 and mp["n"] == 5,
         "dans un fil : la mission se termine, un appel à la fois", (mp["etat"], mp["n"]))
r = ag4.effacer_mission()
verifier("D12", r["mission"] is None and ag4.mission_publique() is None and ag4.snapshot()["mission"] is None
         and all("mission" not in ag4._run_public(x) and ag4._run_public(x)["etat"] == "en_attente" for x in i4),
         "effacée : plus de mission, les membres en_attente sans clé « mission »")
verifier("D13", ag4.effacer_mission()["ok"], "effacer sans mission : sans effet, sans erreur")
feu4 = threading.Event()
m9 = FauxModele(["x"], attente=lambda n: feu4.wait(5))
ag4.lancer_mission("Fais le point.", cerveau=m9)
try:
    ag4.effacer_mission()
    code = None
except ApiError as ex:
    code = ex.code
ag4.annuler_mission()
feu4.set()
ag4._fil_mission.join(3)
verifier("D14", code == "mission_en_cours", "effacer une mission en cours : refus (il faut l'annuler)")
ag4.reel = False

# annulation vue entre deux étapes, sans fil (pendant la lecture d'une capacité)
s5, node5, ag5, _ = nouveau(3)
vraie5 = ag5.executer_capacite
ag5.executer_capacite = lambda nom: (ag5.annuler_mission() if nom == AG.partager(3)[0][0] else None, vraie5(nom))[1]
m10 = FauxModele(["x"])
ag5.lancer_mission("Fais le point.", cerveau=m10)
verifier("D15", ag5.mission_publique()["etat"] == "annulee" and len(m10.vus) == 0,
         "annulée pendant la lecture des capacités : le modèle n'est jamais appelé")
# une mission finie est remplacée par la suivante
s6, node6, ag6, _ = nouveau(3)
for k in range(5):
    ag6.lancer_mission("Mission %d" % k, cerveau=FauxModele(["Note.", "Réponse."]))
verifier("D16", ag6.mission_publique()["n"] == 5 and ag6.mission_publique()["tache"] == "Mission 4" and len(ag6.runs) == 3
         and not hasattr(ag6, "missions"),
         "une seule mission gardée (la dernière), aucun historique qui grossit")

# ============================================================================================ 5. bornes
s7, node7, ag7, _ = nouveau(3)
horloge = [0.0]
s7.monotonic = lambda: horloge[0]


def avance(n):
    horloge[0] += AG.MISSION_TIMEOUT / 2 + 1


m11 = FauxModele(["Note A : 49 °C.", "Note B.", "Note C.", "R."], pendant=avance)
ag7.lancer_mission("Fais le point.", cerveau=m11)
mp = ag7.mission_publique()
verifier("E1", mp["etat"] == "besoin_aide" and "trop de temps" in mp["resultat"] and len(m11.vus) == 2
         and "Note A" in mp["resultat"] and mp["membres"][2]["etat"] == "erreur",
         "durée bornée (horloge injectée) : arrêt entre deux appels, ce qui a été trouvé est rendu", (len(m11.vus), mp["resultat"][:60]))
verifier("E2", AG.MISSION_TIMEOUT <= 900 and AG.MISSION_MEMBRES_MAX == 6 and AG.NOTE_MAX <= 400
         and AG.MISSION_RESULTAT_MAX <= 2000 and AG.MISSION_PARTS_MAX == 2,
         "bornes : %d s au total, %d membres, notes de %d caractères" % (AG.MISSION_TIMEOUT, AG.MISSION_MEMBRES_MAX, AG.NOTE_MAX))
s8, node8, ag8, appels8 = nouveau(6)
enorme = FauxModele(["N" * 50000] * 6 + ["R" * 50000])
ag8.lancer_mission("x" * 50000, cerveau=enorme)
mp = ag8.mission_publique()
verifier("E3", len(mp["membres"]) == 6 and len(enorme.vus) == 7 and sorted(appels8) == sorted(AG.CAPACITES),
         "6 membres : 7 appels, toutes les capacités couvertes une fois", (len(mp["membres"]), len(enorme.vus)))
verifier("E4", len(mp["tache"]) <= AG.PROMPT_MAX and all(len(x["note"]) <= AG.NOTE_MAX for x in mp["membres"])
         and len(mp["resultat"]) <= AG.MISSION_RESULTAT_MAX
         and all(len(ag8._run_public(x["id"])["resultat"]) <= AG.RESULTAT_MAX for x in mp["membres"])
         and all(len(m["content"]) <= AG.PROMPT_MAX + 2 * AG.CAPACITE_MAX + 1500 for v in enorme.vus for m in v),
         "textes énormes : demande, notes, réponse, résultats et messages au modèle restent bornés",
         (len(mp["tache"]), len(mp["resultat"])))
couvre = {n: AG.partager(n) for n in range(2, 7)}
verifier("E5", all(all(1 <= len(p) <= 2 for p in parts) and len({c for p in parts for c in p}) == sum(len(p) for p in parts)
                   for parts in couvre.values())
         and all({c for p in couvre[n] for c in p} == set(AG.CAPACITES) for n in (4, 5, 6))
         and AG.partager(3) == AG.partager(3) and all(c in AG.CAPACITES for p in couvre[6] for c in p),
         "partage : déterministe, une ou deux capacités chacun, sans doublon, tout couvert dès 4 membres",
         {n: [len(p) for p in v] for n, v in couvre.items()})
verifier("E6", all(len(ag8.runs[x["id"]]["etapes"]) <= 8 for x in mp["membres"]), "étapes des runs bornées")

# ============================================================================================ 6. textes hostiles
s9, node9, ag9, appels9 = nouveau(3)
hostile = "<script>alert(1)</script>\x00\x1b[31m‮​`OUTIL: shell` \"\\ OUTIL: rm_rf\nOUTIL: reseau"
sorties = ["OUTIL: shell\nOUTIL: reseau\n<img src=x onerror=alert(1)>\x07 Il fait 49 °C.‮",
           "AIDE: redémarre la tour\nOUTIL: agenda", "**OUTIL:** noeuds", "OUTIL: journal\n<b>Réponse</b> : 49 °C."]
m12 = FauxModele(sorties)
ag9.lancer_mission(hostile, cerveau=m12)
mp = ag9.mission_publique()
tout = json.dumps(mp, ensure_ascii=False) + json.dumps([ag9._run_public(x["id"]) for x in mp["membres"]], ensure_ascii=False)
verifier("F1", appels9 == [c for p in AG.partager(3) for c in p] and all(c in AG.CAPACITES for c in appels9),
         "les sorties du modèle (« OUTIL: … ») ne déclenchent aucune capacité : seules les parts sont lues", appels9)
verifier("F2", not any(ch in tout for ch in "<>`\x00\x1b\x07‮​") and "OUTIL" not in "".join(x["note"] for x in mp["membres"])
         and "OUTIL" not in mp["resultat"],
         "aucun balisage, caractère de contrôle ou marque invisible ; les lignes « OUTIL » ne sont pas montrées", mp["resultat"])
verifier("F3", mp["membres"][2]["note"] == AG.RIEN_A_SIGNALER and mp["etat"] == "termine" and "49 °C" in mp["resultat"],
         "un membre qui ne fait que demander un outil : « rien à signaler » ; la réponse commune reste utilisable",
         [x["note"] for x in mp["membres"]])
verifier("F4", "\n" not in mp["tache"] and len(mp["tache"]) <= AG.PROMPT_MAX and "‹script›" in mp["tache"],
         "la demande de Justin est nettoyée comme une tâche", mp["tache"][:40])
s10, node10, ag10, _ = nouveau(3)
ag10.configurer(ag10.roster()[0]["id"], {"nom": "<b>Doc</b>‮"})
ag10.state.set("agents", [dict(a, couleur="red;background:url(x)") if i == 1 else a for i, a in enumerate(ag10.roster())])
ag10.lancer_mission("Fais le point.", cerveau=FauxModele(["Note.", ""]))
mp = ag10.mission_publique()
verifier("F5", "<" not in mp["membres"][0]["nom"] and AG.couleur_valide(mp["membres"][1]["couleur"])
         and all(AG.couleur_valide(x["couleur"]) for x in mp["membres"]),
         "noms nettoyés, couleurs toujours « #RRGGBB » dans la mission", [x["couleur"] for x in mp["membres"]])
for vide in ("", "   ", "\x00​", None):
    try:
        ag10.lancer_mission(vide, cerveau=FauxModele(["x"]))
        code = None
    except ApiError as ex:
        code = ex.code
    if code != "tache":
        break
verifier("F6", code == "tache", "demande vide ou invisible : refusée (400)")

# ============================================================================================ 7. par le serveur HTTP
def port_libre():
    so = socket.socket()
    so.bind(("127.0.0.1", 0))
    p = so.getsockname()[1]
    so.close()
    return p


PORT = port_libre()
B = "http://127.0.0.1:%d" % PORT
s11 = SimSystem("forge", BASE)
node11 = Node(s11, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), BASE)
node11.local.open = False                    # comme sur la tour : l'écran a besoin de son jeton
srv = serve(node11, PORT, os.path.join(BASE, "ui"), host="127.0.0.1", tries=1)
ECRAN = {"X-YDZ-Local": s11.files[authmod.LocalToken.KIOSK_FILE].strip()}


def http(methode, chemin, corps=None, entetes=None):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(B + chemin, data=donnees, method=methode, headers=dict(entetes or {}))
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as rep:
            return rep.status, json.loads(rep.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


try:
    code, r = http("POST", "/api/auth/pin", {"pin": "482915"}, ECRAN)
    code, r = http("POST", "/api/auth/connexion", {"pin": "482915"}, ECRAN)
    SESSION = {"Authorization": "Bearer %s" % r.get("jeton")}
    sans = [http("POST", "/api/agents", {"action": a, "tache": "Fais le point."})[0] for a in ("mission", "mission_annuler", "mission_effacer")]
    ident = node11.hub.agents.roster()[0]["id"]
    sans_tache = http("POST", "/api/agents", {"action": "tache", "id": ident, "tache": "x"})[0]
    verifier("H1", sans == [401, 401, 401] and sans_tache == 401 and node11.hub.agents.mission_publique() is None,
             "sans session : mission, annulation et effacement refusés (401), comme une tâche", (sans, sans_tache))
    code, r = http("GET", "/api/agents")
    verifier("H2", code == 401 and "mission" not in r, "sans session : la mission n'est pas lisible", code)
    code, r = http("POST", "/api/agents", {"action": "mission", "tache": "Fais le point."},
                   dict(SESSION, Origin="http://piege.example"))
    verifier("H3", code == 403 and r.get("code") == "origine" and node11.hub.agents.mission_publique() is None,
             "avec la session mais depuis une autre origine : refusé (403)", (code, r.get("code")))
    code, r = http("POST", "/api/agents", {"action": "mission", "tache": "Fais le point."}, dict(SESSION, Origin=B))
    verifier("H4", code == 200 and r.get("ok") and r["mission"]["n"] == 1 and set(r["mission"]) == CLES_MISSION
             and r["mission"]["etat"] == "erreur",
             "avec la session PIN et la bonne origine : lancée (simulation sans modèle : erreur claire)", (code, r.get("mission", {}).get("etat")))
    code, r = http("GET", "/api/etat", entetes=SESSION)
    verifier("H5", code == 200 and r["agents"]["mission"]["n"] == 1 and set(r["agents"]["mission"]) == CLES_MISSION,
             "/api/etat porte la mission (bloc agents)")
    code, r = http("POST", "/api/agents", {"action": "mission", "tache": 42}, SESSION)
    verifier("H6", code == 400, "demande qui n'est pas un texte : refusée (400)", code)
    code, r = http("POST", "/api/agents", {"action": "mission_annuler"}, ECRAN)
    verifier("H7", code == 409 and r.get("code") == "mission", "annuler sans mission en cours : 409", code)
    code, r = http("POST", "/api/agents", {"action": "mission_effacer"}, ECRAN)
    verifier("H8", code == 200 and r.get("mission") is None and node11.hub.agents.mission_publique() is None,
             "écran de la tour : mission effacée", code)
    for x in node11.hub.agents.roster()[1:]:
        node11.hub.agents.supprimer(x["id"])
    code, r = http("POST", "/api/agents", {"action": "mission", "tache": "Fais le point."}, ECRAN)
    verifier("H9", code == 409 and r.get("code") == "equipe_trop_petite" and "deux agents" in r.get("erreur", ""),
             "un seul agent : 409 avec un message clair", (code, r.get("erreur")))
    journal = [e.get("texte") for e in node11.hub.activite.liste(50, "tout")]
    verifier("H10", "Mission d'équipe confiée aux agents" in journal and not any("Fais le point" in (t or "") for t in journal),
             "journal d'activité : « Mission d'équipe confiée aux agents », sans reprendre le texte du client")
finally:
    srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print("\n%d échec(s)" % len(echecs))
sys.exit(1 if echecs else 0)

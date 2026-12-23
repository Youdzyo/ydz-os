"""« Ce que la tour va faire » (1.0.66) : les prochaines tâches automatiques, triées, « cette nuit » mise en avant.

Lecture seule : chaque module donne sa prochaine échéance par une petite fonction sans effet de bord ; ici, rien n'est
planifié, écrit ni lancé. Une échéance inconnue n'est JAMAIS inventée : la tâche va alors dans « sans heure » avec la
raison (« dès que le PC sera allumé »), ou n'apparaît pas. Un module en panne n'empêche pas de montrer les autres.
Route : GET /api/sante/agenda (niveau « lecture » : les noms des rappels et des réveils sont personnels).
"""
import datetime
import time

from .masque import propre
from .quotidien import jour_local, prochaine_fete, titre_fete

HORIZON_J = 40                       # au-delà, une échéance n'aide personne
MAX = 60
SOIR, MATIN = 22, 8                  # « cette nuit » : de 22:00 (ou maintenant) à 08:00


def fenetre_nuit(now):
    """(début, fin) de la nuit en cours ou de la prochaine nuit."""
    t = time.localtime(now)

    def a(jour, h):
        return int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday + jour, h, 0, 0, 0, 0, -1)))
    if t.tm_hour < MATIN:
        return int(now), a(0, MATIN)
    return (a(0, SOIR) if t.tm_hour < SOIR else int(now)), a(1, MATIN)


def prochain_mois(now, heure):
    """Le prochain 1er du mois à `heure`."""
    t = time.localtime(now)
    c = int(time.mktime((t.tm_year, t.tm_mon, 1, heure, 0, 0, 0, 0, -1)))
    return c if c > now else int(time.mktime((t.tm_year, t.tm_mon + 1, 1, heure, 0, 0, 0, 0, -1)))


def prochain_lundi(now, heure):
    t = time.localtime(now)
    for k in range(0, 8):
        c = int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday + k, heure, 0, 0, 0, 0, -1)))
        if time.localtime(c).tm_wday == 0 and c > now:
            return c
    return None


class AgendaTour:
    def __init__(self, hub):
        self.hub, self.sys = hub, hub.sys

    # chaque source rend une liste de (epoch ou None, genre, nom, détail, page) ; None = « sans heure »
    def _sauvegarde(self, now):
        s = self.hub.sauvegarde
        r = s.reglages()
        if not r["actif"]:
            return []
        out = []
        if s.en_cours:
            out.append((None, "sauvegarde", "Sauvegarde vers le PC", "en cours en ce moment", "reglages/sauvegarde"))
        else:
            q = s.prochaine(r)
            if r["mode"] == "pc_allume":
                if q and q > now + 60:
                    out.append((q, "sauvegarde", "Sauvegarde vers le PC", "à partir de cette heure, dès que le PC est allumé",
                                "reglages/sauvegarde"))
                else:
                    out.append((None, "sauvegarde", "Sauvegarde vers le PC", "dès que le PC sera allumé", "reglages/sauvegarde"))
            elif q:
                out.append((max(q, int(now)), "sauvegarde", "Sauvegarde vers le PC", "si le PC répond à cette heure-là",
                            "reglages/sauvegarde"))
        d = s.derniere()
        if s.verif_en_cours:
            out.append((None, "verification", "Vérification de la sauvegarde", "en cours en ce moment", "reglages/sauvegarde"))
        elif isinstance(d, dict) and d.get("ok") and d.get("verifiee") not in ("oui", "non", "annulee"):
            out.append((None, "verification", "Vérification de la dernière sauvegarde", "dès que le PC sera allumé",
                        "reglages/sauvegarde"))
        return out

    def _maj(self, now):
        m = self.hub.majydz
        out = []
        i = m.prochaine_installation()
        if i:
            out.append((i[0], "installation", "Installation de YDZ OS %s" % propre(", ".join(i[1]), 60),
                        "la tour ne répond pas pendant une à deux minutes", "reglages/mises-a-jour"))
        v = m.prochaine_verification()
        if v:
            out.append((v, "recherche", "Recherche d'une mise à jour de YDZ OS", "quelques Ko sur Internet", "reglages/mises-a-jour"))
        a = self.hub.node.apps.maj.prochaine_verification()
        if a:
            out.append((a, "recherche", "Recherche de nouvelles versions des apps", "entre 5 h et 6 h", "apps"))
        return out

    def _reseau(self, now):
        r = self.hub.reseau
        out = []
        c = r.prochain_controle()
        if c:
            out.append((c, "debit", "Mesure du débit Internet", "attend que la tour soit au calme" if
                        r.controle_reglages()["calme"] else "quelques Mo", "reseau"))
        n = r.prochain_test_nuit()
        if n:
            out.append((n, "debit", "Test de débit complet", "chaque nuit", "reseau"))
        return out

    def _rapports(self, now):
        from .rapport import HEURE_ANNONCE, HEURE_ANNONCE_SEMAINE
        return [(prochain_lundi(now, HEURE_ANNONCE_SEMAINE), "rapport", "Rapport de la semaine", "", "rapport/semaine"),
                (prochain_mois(now, HEURE_ANNONCE), "rapport", "Rapport du mois", "", "rapport")]

    def _horloge(self, now):
        h = self.hub.horloge.status()
        out = [(r["prochain"], "reveil", "Réveil%s" % (" « %s »" % propre(r["nom"], 40) if r["nom"] else ""),
                "avec lever de soleil" if r["aube"] else "", None) for r in h["reveils"] if r["prochain"]]
        out += [(m["fin"], "minuteur", "Minuteur%s" % (" « %s »" % propre(m["nom"], 40) if m["nom"] else ""), "", None)
                for m in h["minuteurs"]]
        if h["repetition"]:
            out.append((h["repetition"]["fin"], "reveil", "Répétition du réveil", "", None))
        return out

    def _rappels(self, now):
        return [(r["prochain"], "rappel", propre(r["nom"], 60) or "Rappel", "", None)
                for r in self.hub.quotidien.status()["rappels"] if r["prochain"]]

    def _anniversaires(self, now):
        """1.0.69 : la prochaine carte de chaque anniversaire (le jour même, ou N jours avant)."""
        q = self.hub.quotidien
        with q.lock:
            l = [r for r in q._lire()["rappels"] if r["frequence"] == "annee"]
        out = []
        for r in l:
            p = q.prochain(r, now)
            if p:
                n = (prochaine_fete(r, jour_local(p)) - jour_local(p)).days
                out.append((p, "anniversaire", propre(titre_fete(r, r["nom"]), 70), "c'est dans %d jour%s" % (n, "s" * (n > 1)) if n else
                            "", "quotidien/dates"))
        return out

    def _soir(self, now):
        return [(self.hub.resume_soir.prochain(), "resume", "Résumé du soir", "si la journée a eu des alertes", "quotidien/soir")] \
            if self.hub.resume_soir.prochain() else []

    def _jeux(self, now):
        """1.0.70 : redémarrage et archive programmés du serveur Minecraft, s'ils sont allumés."""
        s = self.hub.jeux.status()
        return [(t, "jeu", titre, detail, "jeux/" + o) for t, titre, detail, o in (
            (s["redemarrage_prochain"], "Redémarrage du serveur Minecraft", "s'il tourne ; les joueurs sont prévenus", "reglages"),
            (s["mondes"]["prochaine"], "Archive du monde Minecraft", "", "mondes")) if t]

    def _routines(self, now):
        """1.0.71 : routines et automatisations à heure dite (jamais leur nom), et ce qui est prévu pour le PC. La présence n'y est pas."""
        h, a, pc = self.hub.routines, self.hub.automatismes, self.hub.pc_auto.status()
        out = [(h.prochaine(r), "routine", "Routine programmée", "", "routines") for r in h.liste()]
        out += [(a.echeance(x["declencheur"], True), "routine", "Automatisation programmée", "", "routines/autos") for x in a.actives()
                if x["declencheur"]["type"] in ("heure", "soleil")]
        out += [(pc[q]["prochaine"], "pc", titre, detail, "routines/pc") for q, titre, detail in (
            ("sauvegarde", "Sauvegarde de la nuit", "la tour réveille le PC s'il est éteint"), ("reveil", "Réveil du PC", ""),
            ("extinction", "Extinction du PC", "seulement s'il est libre"))]
        return [x for x in out if x[0]]

    def _missions(self, now):
        return [(max(p["prochain"], int(now)), "mission", "Mission des agents", "programmée", "agents")
                for p in self.hub.agents.programmes_publics() if p.get("prochain")]

    def _mode(self, now):
        m = self.hub.modes.status()
        if m["actif"] == "normal":
            return []
        if m["fin"] is None:
            return [(None, "mode", "Fin du mode %s" % m["nom"], "quand tu le décideras", None)]
        return [(m["fin"], "mode", "Fin du mode %s" % m["nom"], "retour au mode normal", None)]

    def _donnees(self, now):
        d = self.hub.donnees
        if not d.reglages()["forfait_go"]:
            return []
        fin = datetime.date.fromisoformat(d.periode()["fin"]) + datetime.timedelta(days=1)
        return [(int(time.mktime((fin.year, fin.month, fin.day, 0, 0, 0, 0, 0, -1))), "donnees",
                 "Remise à zéro du compteur de données 4G", "", "reglages/donnees")]

    def _sante(self, now):
        s = self.hub.node.sante
        return [(s.stockage.prochain(), "stockage", "Contrôle de la santé du stockage", "toutes les heures", "sante"),
                (s.integrite.prochain(), "integrite", "Vérification des fichiers de YDZ OS", "une fois par jour", "sante"),
                (s.paquets.status()["prochain"], "paquets", "Compte des mises à jour du système", "sans Internet", "sante")]

    def liste(self):
        now = self.sys.now()
        nuit_a, nuit_z = fenetre_nuit(now)
        avec, sans, rates = [], [], []
        toujours = ("stockage", "integrite", "paquets")
        for nom in ("_sauvegarde", "_maj", "_reseau", "_rapports", "_horloge", "_rappels", "_anniversaires", "_soir", "_jeux", "_routines", "_missions", "_mode", "_donnees",
                    "_sante"):
            try:
                lignes = getattr(self, nom)(now)
            except Exception as ex:           # un module en panne : les autres restent affichés, et on le dit
                print("ydzd : agenda de la tour, %s : %r" % (nom[1:], ex), flush=True)
                rates.append(nom[1:])
                continue
            for quand, genre, titre, detail, page in lignes:
                e = {"genre": genre, "nom": titre, "detail": detail, "page": page}
                if quand is None:
                    if genre not in toujours:             # pas encore planifiée après un démarrage : on ne montre rien
                        sans.append(e)
                elif now - 60 <= quand <= now + HORIZON_J * 86400:
                    avec.append(dict(e, quand=int(quand), nuit=nuit_a <= quand < nuit_z))
                elif genre in toujours and quand < now:
                    avec.append(dict(e, quand=int(now), nuit=nuit_a <= now < nuit_z))      # en retard : imminente
        avec.sort(key=lambda x: (x["quand"], x["nom"]))
        return {"heure": int(now), "nuit": {"debut": nuit_a, "fin": nuit_z}, "taches": avec[:MAX], "sans_heure": sans[:10],
                "illisibles": rates}

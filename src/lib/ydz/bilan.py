"""Bilan de sécurité (1.0.73) : ce que la tour sait de sa propre protection, noté et expliqué. LECTURE SEULE : rien n'est changé ici.

Aucun balayage : ni du réseau, ni d'Internet. Les ports ouverts viennent d'une seule commande locale, `ss -H -ltnp` (liste d'arguments fixe),
qui dit ce qui écoute SUR LA TOUR.

LA NOTE. Chaque point vérifié rapporte son poids s'il est bon, la moitié s'il est à revoir, rien s'il est mauvais. Un point que la tour n'a
pas pu vérifier est dit « non vérifié » : il compte dans le total et ne rapporte rien, donc une note pleine veut dire que tout a été
regardé. Un point mauvais plafonne la note à 49. Les points « pour info » n'ont pas de poids. Ce que la tour ne peut pas savoir (ce que la
box laisse entrer) est rappelé, sans note.

La page n'est lue qu'avec une session ouverte par le code dès qu'un code existe : elle dit où sont les faiblesses.
"""
import re
import threading

from . import permissions as PM
from .acces import PLAGE_HTTPS, PORT_FUNNEL, PORT_RELAIS, PORT_VISITEUR, PORT_YDZ, RELAIS_BASE

CACHE_S = 15
PORTS_MAX = 64
RE_LIGNE = re.compile(r"^\S+\s+\d+\s+\d+\s+(\S+):(\d{1,5})\s+\S+(?:\s+users:\(\(\"([^\"]{1,64})\")?")
CONNUS = {22: ("Connexion SSH", "systeme"), 139: ("Partages de fichiers (Samba)", "systeme"), 445: ("Partages de fichiers (Samba)", "systeme"),
          631: ("Impression (CUPS)", "systeme"), 53: ("Noms de domaine (DNS)", "systeme"), 5353: ("Découverte du réseau", "systeme")}
POIDS = {"ok": 1.0, "revoir": 0.5, "mauvais": 0.0, "non_verifie": 0.0}
JOUR = 86400


def lire_ports(texte):
    """Sortie de `ss -H -ltnp` -> [{port, portee, programme}], une ligne par port et par portée."""
    out = {}
    for l in (texte or "").splitlines()[:400]:
        m = RE_LIGNE.match(l.strip())
        if not m or not 0 < int(m.group(2)) < 65536:
            continue
        a = m.group(1).strip("[]").split("%")[0].replace("::ffff:", "")
        portee = ("tour" if a.startswith("127.") or a == "::1" else "tailscale" if a.startswith("fd7a:115c:a1e0:") or re.match(r"100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.", a)
                  else "partout" if a in ("0.0.0.0", "*", "::") else "reseau")
        prog = re.sub(r"[^A-Za-z0-9 ._:/-]", "", m.group(3) or "")[:32] or None
        cle = (int(m.group(2)), portee)
        out[cle] = out.get(cle) or prog
    return [{"port": p, "portee": q, "programme": g} for (p, q), g in sorted(out.items())][:PORTS_MAX]


class Bilan:
    def __init__(self, hub):
        self.hub, self.sys = hub, hub.sys
        self.lock = threading.Lock()
        self._ports = None                 # (monotone, liste ou None)

    # ------------------------------------------------------------------------------------- les ports de la tour
    def ports(self):
        """La liste, avec qui a ouvert chaque port ; None si la tour ne peut pas la lire."""
        with self.lock:
            t = self.sys.monotonic()
            if self._ports is None or t - self._ports[0] >= CACHE_S:
                l = None
                if self.sys.which("ss"):
                    r = self.sys.run(["ss", "-H", "-ltnp"], timeout=5)
                    l = lire_ports(r.out) if r.ok else None
                self._ports = (t, l or None)                 # vide : la tour elle-même écoute toujours, donc la lecture a échoué
            l = self._ports[1]
        return [dict(p, **self._qui(p)) for p in l] if l is not None else None

    def _qui(self, p):
        h, n, conf = self.hub, p["port"], self.hub.node.conf
        ydz = {conf.int("port_web"): "Interface de la tour", conf.int("port"): "Échanges entre les Pi", PORT_RELAIS: "Accès à distance (relais)",
               PORT_VISITEUR: "Espace visiteurs", 7681: "Terminal"}
        prog = p["programme"] or ""
        if n in ydz:                                         # A73-18 : le bon numéro ne suffit pas : c'est aussi le bon programme
            if n == 7681 and prog.startswith("ttyd") or n != 7681 and (not prog or re.match(r"python|ydz", prog)):
                return {"qui": "ydz", "nom": ydz[n]}
            return {"qui": "autre", "nom": "%s, à la place de « %s »" % (prog, ydz[n]) if prog else "Programme non identifié, sur le port « %s »" % ydz[n]}
        if RELAIS_BASE <= n < RELAIS_BASE + 200 and p["portee"] == "tour":
            return {"qui": "ydz", "nom": "Accès à distance d'une app"}
        if p["portee"] == "tailscale" and (n in (PORT_YDZ, PORT_FUNNEL) or PLAGE_HTTPS[0] <= n <= PLAGE_HTTPS[1]):
            return {"qui": "ydz", "nom": "Accès à distance (Tailscale)"}
        apps = h.node.apps
        for i in sorted(apps._installed()):
            a = apps.catalog.get(i) or {}
            if n in [x.get("port") for x in a.get("ports") or [] if isinstance(x, dict)] + [(a.get("web") or {}).get("port")]:
                return {"qui": "app", "nom": str(a.get("nom") or i)[:40], "app": i}
        if p["programme"] == "docker-proxy":
            return {"qui": "app", "nom": "Une app Docker"}
        if n in CONNUS:
            return {"qui": CONNUS[n][1], "nom": CONNUS[n][0]}
        if (p["programme"] or "").startswith("tailscale"):
            return {"qui": "systeme", "nom": "Tailscale"}
        return {"qui": "autre", "nom": p["programme"] or "Programme non identifié"}

    # ------------------------------------------------------------------------------------- les points
    def status(self):
        pts = []
        for ident, nom, poids, fn in (
                ("pin", "Code PIN", 4, self._pin), ("pin_long", "Longueur du code", 2, self._pin_long), ("verrou", "Verrouillage automatique", 2, self._verrou),
                ("ecran", "Écran de la tour", 0, self._ecran), ("https", "Accès à distance", 1, self._https), ("cle", "Clé Tailscale", 1, self._cle),
                ("ports", "Ports ouverts", 3, self._p_ports), ("box", "Ce que ta box laisse entrer", 0, self._box), ("apps", "Apps aux accès forts", 2, self._apps),
                ("maj", "YDZ OS à jour", 2, self._maj), ("paquets", "Système à jour", 2, self._paquets), ("sauvegarde", "Sauvegarde", 3, self._sauvegarde),
                ("integrite", "Fichiers de YDZ OS", 2, self._integrite), ("alertes", "Être prévenu", 1, self._alertes), ("jetons", "Raccourcis Siri", 1, self._jetons),
                ("routines", "Routines sans code", 0, self._routines), ("invites", "Codes d'invité", 0, self._invites), ("visiteurs", "Espace visiteurs", 0, self._visiteurs),
                ("confirmation", "Double confirmation", 0, self._confirmation)):
            try:
                p = fn()
            except Exception:                                # noqa: BLE001 — un point illisible n'est pas un point bon
                p = ("non_verifie", "La tour n'a pas réussi à lire ce point.", None, None, [])
            etat, texte, conseil, lien, details = p
            pts.append({"id": ident, "nom": nom, "etat": etat, "poids": poids, "texte": texte, "conseil": conseil, "lien": lien, "details": details[:20]})
        notes = [p for p in pts if p["poids"] and p["etat"] != "info"]
        total = sum(p["poids"] for p in notes)
        note = int(100 * sum(p["poids"] * POIDS[p["etat"]] for p in notes) / total) if total else 0
        if any(p["etat"] == "mauvais" for p in notes):
            note = min(note, 49)
        return {"note": note, "points": pts, "ports": self.ports(), "non_verifies": sum(p["etat"] == "non_verifie" for p in notes), "sur": len(notes), "t": int(self.sys.now())}

    def _pin(self):
        if self.hub.auth.pin_set:
            return "ok", "Un code protège les actions depuis le réseau et les réglages importants.", None, None, []
        return "mauvais", "Aucun code n'est choisi.", "Choisis un code de 6 à 8 chiffres sur l'écran de la tour.", "reglages/code-pin", []

    def _pin_long(self):
        s = self.hub.node.state
        if not self.hub.auth.pin_set:
            return "mauvais", "Pas de code.", None, "reglages/code-pin", []
        if s.get("pin_court") is True:
            return "revoir", "Ton code a moins de 6 chiffres.", "Change-le pour un code de 6 à 8 chiffres.", "reglages/code-pin", []
        if s.get("pin_court") is False:
            return "ok", "Ton code a au moins 6 chiffres.", None, None, []
        return "non_verifie", "La tour ne connaît pas la longueur d'un ancien code avant qu'il serve.", "Déverrouille un appareil avec ton code, puis reviens ici.", "reglages/code-pin", []

    def _verrou(self):
        m = self.hub.auth.verrou()["inactivite_min"]
        if m == 0:
            return "revoir", "Un appareil déverrouillé le reste jusqu'à 12 heures.", "Choisis 15 minutes ou moins : un téléphone oublié ne garde pas la main.", "reglages/code-pin", []
        if m > 15:
            return "revoir", "Un appareil se reverrouille après %d minutes sans rien faire." % m, "15 minutes suffisent en général.", "reglages/code-pin", []
        return "ok", "Un appareil se reverrouille après %d minutes sans rien faire." % m, None, None, []

    def _ecran(self):
        return ("info", "L'écran de la tour agit sans code : musique, minuteurs, modes, démarrer ou arrêter une app, éteindre la tour. En deux gestes, il peut aussi effacer la "
                "mémoire des agents et libérer de la place. Installer une app et régler la sécurité y demandent le code.", "Quand il y a du monde, allume le mode Invités.", "ecran", [])

    def _https(self):
        a = self.hub.acces
        if a.installe is None:
            return "non_verifie", "La tour n'a pas encore regardé Tailscale.", None, "reglages/acces", []
        if a.actif and (a.st or {}).get("etat") == "Running":
            return "ok", "De loin, la tour s'ouvre par Tailscale, en HTTPS.", None, None, []
        if a.actif:
            return "revoir", "L'accès à distance est réglé, mais Tailscale est déconnecté.", "Rouvre la session de la tour dans Tailscale.", "reglages/acces", []
        return ("revoir", "La tour s'ouvre en http simple : sur le Wi-Fi de la maison, ton code y passe en clair.", "Les adresses HTTPS de Tailscale le chiffrent, même à la maison.",
                "reglages/acces", [])

    def _cle(self):
        c = self.hub.acces.status_cle()
        if not self.hub.acces.actif:
            return "info", "Sans accès à distance, rien à surveiller.", None, None, []
        if c is None:
            return "non_verifie", "La date de fin de la clé n'est pas connue.", None, "reglages/acces", []
        if c.get("n_expire_pas"):
            return "ok", "La clé de la tour n'expire pas.", None, None, []
        if c.get("expiree"):
            return "mauvais", "La clé de la tour a expiré : plus d'accès à distance.", "Rouvre la session de la tour dans la console Tailscale.", "reglages/acces", []
        if c["jours"] <= 14:
            return "revoir", "La clé de la tour expire dans %d jour%s." % (c["jours"], "s" * (c["jours"] > 1)), "Rouvre la session de la tour dans la console Tailscale.", "reglages/acces", []
        return "ok", "La clé de la tour est bonne encore %d jours." % c["jours"], None, None, []

    def _p_ports(self):
        l = self.ports()
        if l is None:
            return "non_verifie", "La tour n'a pas pu lire ses ports ouverts.", None, None, []
        ouverts = [p for p in l if p["portee"] in ("partout", "reseau")]
        autres = [p for p in ouverts if p["qui"] == "autre"]
        t = "%d port%s ouvert%s sur le réseau de la maison" % (len(ouverts), "s" * (len(ouverts) > 1), "s" * (len(ouverts) > 1))
        # A73-18 : ce qui donne la main sur la tour depuis tout le Wi-Fi est dit, même quand c'est voulu
        mains = [p for p in ouverts if p["port"] in (22, 7681) and p["qui"] != "autre"]
        dits = ["Port %d : %s, ouvert à toute la maison : le mot de passe du système suffit pour entrer" % (p["port"], p["nom"]) for p in mains]
        if any(p["port"] == 7681 for p in mains) and not autres:
            return ("revoir", "%s. Le terminal est ouvert à toute la maison : le mot de passe du système y passe en clair sur le Wi-Fi." % t,
                    "Garde un mot de passe solide. Si tu ne te sers pas du terminal, éteins-le : sudo systemctl disable --now ydz-terminal.", "terminal", dits)
        if autres:
            return ("revoir", "%s, dont %d que YDZ ne reconnaît pas." % (t, len(autres)), "Si un programme de la liste ne te dit rien, cherche qui l'a installé avant de le garder.", None,
                    ["Port %d : %s" % (p["port"], p["nom"]) for p in autres] + dits)
        return "ok", "%s, tous reconnus : YDZ, tes apps ou le système." % t, None, None, dits

    def _box(self):
        return ("info", "La tour ne sait pas ce que ta box laisse entrer : ce point n'est pas noté. Les ports 80 (interface) et 7681 (terminal) ne doivent jamais être ouverts "
                "à Internet.", "Dans les réglages de ta box, vérifie qu'aucune redirection de port ne mène à la tour. Pour y accéder de loin, passe par Tailscale.", "reglages/acces", [])

    def _apps(self):
        cat, forts, avis = self.hub.node.apps.catalog, [], []
        for n in self.hub.nodes(self.hub.node.status()):
            for a in n.get("apps") or []:
                app = cat.get(a.get("id") if isinstance(a, dict) else None)
                if not app:
                    continue
                s = PM.sensibles(app.get("permissions") or [])
                if any(p["niveau"] == "crit" for p in s):
                    forts.append("%s : %s" % (app["nom"], next(p["titre"] for p in s if p["niveau"] == "crit")))
                elif s:
                    avis.append("%s : %s" % (app["nom"], s[0]["titre"]))
        if forts:
            return ("revoir", "%d app%s peu%s prendre la main sur la tour." % (len(forts), "s" * (len(forts) > 1), "vent" if len(forts) > 1 else "t"),
                    "Garde-les si tu leur fais confiance et qu'elles te servent. Sinon, désinstalle-les.", "apps", forts + avis)
        return "ok", "Aucune app n'a d'accès total à la tour." + (" %d en %s un accès particulier." % (len(avis), "ont" if len(avis) > 1 else "a") if avis else ""), None, None, avis

    def _maj(self):
        m = self.hub.majydz.status()
        if m["disponibles"]:
            return "revoir", "YDZ OS %s est disponible." % m["disponibles"][-1]["version"], "Installe-la : elle peut corriger une faille.", "reglages/mises-a-jour", []
        t = m["derniere_verification"]
        if not isinstance(t, (int, float)) or self.sys.now() - t > 7 * JOUR:
            return "non_verifie", "La tour n'a pas cherché de nouvelle version depuis une semaine.", "Lance une recherche.", "reglages/mises-a-jour", []
        return "ok", "YDZ OS est à jour.", None, None, []

    def _paquets(self):
        p = self.hub.node.sante.status().get("paquets") or {}
        if type(p.get("nb")) is not int:
            return "non_verifie", "Les mises à jour du système n'ont pas encore été comptées.", "Page Santé, « Recompter ».", "sante", []
        if type(p.get("listes")) in (int, float) and self.sys.now() - p["listes"] > 30 * JOUR:
            return "non_verifie", "Les listes de mises à jour du système ont plus d'un mois : la tour ne sait pas ce qui manque.", "Cherche les mises à jour du système.", "reglages/mises-a-jour", []
        if p.get("securite"):
            return "revoir", "%d mise%s à jour de sécurité attend%s." % (p["securite"], "s" * (p["securite"] > 1), "ent" * (p["securite"] > 1)), "Installe-les.", "reglages/mises-a-jour", []
        return "ok", "Aucune mise à jour de sécurité du système en attente.", None, None, []

    def _sauvegarde(self):
        s = self.hub.sauvegarde
        if not s.reglages()["actif"]:
            return "mauvais", "Aucune sauvegarde automatique.", "Règle la sauvegarde vers ton PC : c'est ce qui sauve tout si la carte lâche.", "reglages/sauvegarde", []
        t = (self.hub.node.state.get("sauvegarde_etat") or {}).get("dernier_ok")
        if not t:
            return "mauvais", "La sauvegarde n'a encore jamais réussi.", "Lance-la une fois à la main.", "reglages/sauvegarde", []
        j = int((self.sys.now() - t) // JOUR)
        if j > 7:
            return "revoir", "La dernière sauvegarde réussie a %d jours." % j, "Vérifie que le PC est allumé à l'heure prévue.", "reglages/sauvegarde", []
        return "ok", "Dernière sauvegarde réussie : %s." % ("aujourd'hui" if j == 0 else "il y a %d jour%s" % (j, "s" * (j > 1))), None, None, []

    def _integrite(self):
        r = self.hub.node.sante.integrite.resume()
        e = (r or {}).get("etat")
        if e == "modifie":
            return "mauvais", "Des fichiers de YDZ OS ont changé depuis l'installation.", ("Regarde d'abord la liste. Si ce n'est pas toi, une mise à jour par-dessus ne suffit pas : ce qui a changé ces fichiers est "
                    "peut-être encore là. Débranche la tour du réseau, refais sa carte depuis une image saine, puis change le code PIN, les raccourcis Siri et les mots de passe."), "sante", []
        if e == "ok":
            return "ok", "Les fichiers de YDZ OS sont ceux de l'installation.", None, None, []
        if e == "unites":
            return "revoir", "Un réglage de service a changé depuis l'installation.", "Regarde la liste dans la page Santé.", "sante", []
        return "non_verifie", "Le contrôle des fichiers n'a pas encore eu lieu.", None, "sante", []

    def _alertes(self):
        n = self.hub.notifs
        r = n.reglages()
        if n._canaux(r) and r["types"].get("pin"):
            return "ok", "Ton téléphone est prévenu si quelqu'un essaie de deviner ton code.", None, None, []
        return "revoir", "Personne n'est prévenu si quelqu'un essaie de deviner ton code.", "Allume ntfy ou Discord, et coche « Code PIN ».", "reglages/notifications", []

    def _jetons(self):
        from .raccourcis import NOMS_PERMISSIONS
        l = self.hub.raccourcis.status()["raccourcis"]
        now = self.sys.now()
        dits = ["%s : %s" % (e["nom"], ", ".join(NOMS_PERMISSIONS[p].lower() for p in e["permissions"])) for e in l]
        vieux = [e["nom"] for e in l if now - max(e["dernier"] or 0, e["cree"]) > 90 * JOUR]
        if vieux:
            return "revoir", "%d raccourci%s, dont %d inutilisé%s depuis 3 mois." % (len(l), "s" * (len(l) > 1), len(vieux), "s" * (len(vieux) > 1)), "Retire ceux qui ne servent plus.", "reglages/raccourcis-siri", dits
        return "ok", "%d raccourci%s actif%s." % (len(l), "s" * (len(l) > 1), "s" * (len(l) > 1)) if l else "Aucun raccourci.", None, "reglages/raccourcis-siri" if l else None, dits

    def _routines(self):
        l = ["%s : %s" % (r["nom"], " et ".join(x for x, k in (("l'écran", "ecran"), ("un raccourci Siri", "jeton")) if r[k])) for r in self.hub.routines.liste() if r["ecran"] or r["jeton"]]
        return ("info", "%d routine%s se lance%s sans code." % (len(l), "s" * (len(l) > 1), "nt" * (len(l) > 1)) if l else "Aucune routine ne se lance sans code.",
                "Retire la marque de celles qui n'en ont pas besoin." if l else None, "routines" if l else None, l)

    def _invites(self):
        l = self.hub.codes_invites.status()["codes"]
        return ("info", "%d code%s d'invité en cours." % (len(l), "s" * (len(l) > 1)) if l else "Aucun code d'invité en cours.", None, "labo/invites" if l else None,
                ["%s : %s" % (c["nom"], ", ".join(c["droits"])) for c in l])

    def _visiteurs(self):
        if self.hub.visiteur.actif:
            from .visiteur import page_reglages
            plus = " et ta page d'état (ce que tu y as coché)" if page_reglages(self.hub.node.state)["actif"] else ""
            return "info", "L'espace visiteurs est ouvert sur Internet : qui a le lien voit tes serveurs de jeu%s, rien d'autre." % plus, "Change de lien si tu l'as trop partagé.", "reglages/visiteurs", []
        return "info", "L'espace visiteurs est fermé.", None, None, []

    def _confirmation(self):
        l = [a["nom"] for a in self.hub.bons.status()["actions"] if a["reglable"] and not a["actif"]]
        n = sum(a["efface"] for a in self.hub.bons.status()["actions"])
        return ("info", "%d actions qui effacent un journal, un historique, une mémoire ou des données d'app demandent toujours deux gestes ; retirer un post-it ou un rappel, un seul." % n
                + (" Éteindre, désinstaller ou revenir en arrière : %d n'en demandent qu'un." % len(l) if l else " Éteindre, désinstaller et revenir en arrière aussi en demandent deux."), None, "labo/securite", l)

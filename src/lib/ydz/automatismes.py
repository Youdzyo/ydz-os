"""Automatisations « si… alors… » (1.0.71) : un déclencheur et une action, chacun dans une liste fermée. Vit sur le hub.

Un déclencheur (TYPES) : une heure et des jours, le lever ou le coucher du soleil, un passage de mode, le téléphone désigné qui arrive ou part
(presence.py), le PC allumé ou éteint, une alerte d'un type donné, un joueur sur le serveur Minecraft, le Pi trop chaud. Alors : une
routine, ou une seule action de routines.VERIFIER. Rien n'est évalué ; aucune condition n'est un texte libre.

AUCUN RELEVÉ DE PLUS : la météo, le PC (maison.py, chaque minute), le réseau (voisins.py), la température et les alertes sont déjà là.

GARDE-FOUS
  démarrage  le premier état vu sert de point de départ ; les alertes de la première minute ne déclenchent rien. Une heure dite se
             rattrape 5 minutes au plus (routines.Garde), un autre déclencheur manqué est perdu ;
  boucle     chaque effet porte la CHAÎNE des automatisations qui l'ont causé : les modes, les alertes et les états du PC qui en
             viennent en héritent. Une automatisation déjà dans la chaîne n'est pas relancée : elle est mise en pause, avec un message.
             Au-delà de 2 niveaux, plus rien ne part ;
  débit      un délai minimal entre deux départs, 6 par heure et 24 par jour pour chacune, 60 par jour pour toutes ;
  échecs     3 échecs de suite : en pause jusqu'à ce que Justin la relance ;
  modes      en Vacances et en Absent, elle ne part que si sa case le dit ;
  suspendre  un bouton arrête tout ce qui se lance tout seul (routines.suspendu).
Les compteurs sont en mémoire ; les échecs, les pauses et les heures traitées sont gardés, écrits quand ils changent.
"""
import collections
import time

from .core import ApiError
from .horloge import RE_ID, midi
from .maison import lever_coucher
from .modes import MODES as TOUS_MODES, NOMS as NOMS_MODES
from .notifs import IDS_TYPES, TYPES as TYPES_ALERTES
from .routines import echeance, lire_heure, lire_jours, lire_nom, verifier_action

AUTOS_MAX = 20
DELAIS = (1, 5, 15, 30, 60, 180)           # minutes entre deux départs
DECALAGES = (-60, -45, -30, -15, 0, 15, 30, 45, 60)
SEUILS = (60, 65, 70, 75, 80)
ECART_C = 5                                # le Pi doit redescendre de 5 °C avant de déclencher à nouveau
CHAUD_TOURS = 5                            # relevés de suite au-dessus du seuil (la boucle en fait un toutes les 2 s)
NIVEAUX_MAX = 2
PAR_HEURE, PAR_JOUR, TOTAL_JOUR = 6, 24, 60
ECHECS_MAX = 3
DEPART_S = 60                              # les alertes de la première minute du démon ne déclenchent rien
PC_ETEINT_S = 150                          # le PC ne répond plus depuis au moins trois relevés
SUITE_PC_S, SUITE_APP_S = 600, 900         # un PC réveillé, une app lancée : ce qui en découle peut-être leur est rattaché
# « routine » est ce que ce module envoie ; « horloge », « rappel » et les rapports ont leur propre heure
EXCLUES = ("routine", "horloge", "rappel", "rapport", "rapport_semaine", "resume_soir", "presence", "minecraft")
ALERTES = tuple(t for t in IDS_TYPES if t not in EXCLUES)
TYPES = {"heure": {"heure", "jours"}, "soleil": {"quand", "decalage", "jours"}, "mode": {"mode"}, "telephone": {"sens"}, "pc": {"sens"},
         "alerte": {"alerte"}, "joueur": set(), "temperature": {"seuil"}}
SENS = {"telephone": ("arrivee", "depart"), "pc": ("allume", "eteint")}


def _parmi(d, cle, permis):
    v = d.get(cle)
    if type(v) not in (str, int) or not any(type(v) is type(x) and v == x for x in permis):
        raise ApiError(400, "Déclencheur : choix non proposé.", cle)
    return v


def verifier_declencheur(d):
    if not isinstance(d, dict) or not isinstance(d.get("type"), str) or d["type"] not in TYPES:
        raise ApiError(400, "Déclencheur hors de la liste.", "declencheur")
    t = d["type"]
    if set(d) != TYPES[t] | {"type"}:
        raise ApiError(400, "Déclencheur incomplet, ou champ en trop.", "champ")
    if t == "heure":
        return {"type": t, "heure": lire_heure(d["heure"]), "jours": lire_jours(d["jours"])}
    if t == "soleil":
        return {"type": t, "quand": _parmi(d, "quand", ("lever", "coucher")), "decalage": _parmi(d, "decalage", DECALAGES), "jours": lire_jours(d["jours"])}
    if t == "mode":
        return {"type": t, "mode": _parmi(d, "mode", TOUS_MODES)}
    if t in SENS:
        return {"type": t, "sens": _parmi(d, "sens", SENS[t])}
    if t == "alerte":
        return {"type": t, "alerte": _parmi(d, "alerte", ALERTES)}
    if t == "temperature":
        return {"type": t, "seuil": _parmi(d, "seuil", SEUILS)}
    return {"type": t}


class Automatismes:
    ACTIONS = {"auto": {"id", "nom", "actif", "declencheur", "quoi", "delai_min", "vacances", "absent"}, "auto_supprimer": {"id"}, "auto_reprendre": {"id"}}

    def __init__(self, hub):
        self.hub, self.sys, self.r = hub, hub.sys, hub.routines
        self.r.sur_action = self._apres_action
        self.depart = self.sys.monotonic()
        self.alertes = collections.deque(maxlen=50)          # (type, chaîne, sûre) : remplie par Hub.alerte, vidée par la boucle
        self.departs = {}                                    # id -> instants (monotones) des départs du jour
        self.dit = {}                                        # id -> instant du dernier « budget atteint » noté
        self._mode = None                                    # (actif, version) au tour précédent
        self._mode_pose = None                               # {"version", "chaine", "fin"} : le dernier mode posé par une chaîne
        self._pc, self._pc_off = None, None
        self._suites = {}                                    # "pc" / "alerte" -> (jusqu'à, chaîne)
        self._chaud = {}                                     # id -> relevés de suite au-dessus du seuil ; None : déclenché, à réarmer
        hub.relais.append(self.relayer)

    # ------------------------------------------------------------------------------------- état gardé
    def liste(self):
        out = []
        l = self.r._brut().get("autos")
        for x in (l if isinstance(l, list) else [])[:AUTOS_MAX]:
            try:
                if not RE_ID.fullmatch(x["id"]) or any(y["id"] == x["id"] for y in out):
                    continue
                q = x["quoi"]
                if set(q) == {"routine"} and RE_ID.fullmatch(q["routine"]):
                    q = {"routine": q["routine"]}
                elif set(q) == {"action"} and isinstance(q["action"], dict):
                    q = {"action": q["action"]}              # revérifiée à la lecture et au moment d'agir
                else:
                    continue
                out.append({"id": x["id"], "nom": lire_nom(x["nom"]), "actif": x.get("actif") is True, "declencheur": verifier_declencheur(x["declencheur"]),
                            "quoi": q, "delai_min": x["delai_min"] if x.get("delai_min") in DELAIS else 5, "vacances": x.get("vacances") is True,
                            "absent": x.get("absent") is not False})
            except (KeyError, TypeError, ApiError):
                continue
        return out

    def actives(self, type_=None):
        if self.r.suspendu():
            return []
        l = [a for a in self.liste() if a["actif"] and type_ in (None, a["declencheur"]["type"])]
        pauses = self.r.etat()["pauses"] if l else {}
        return [a for a in l if a["id"] not in pauses]

    # ------------------------------------------------------------------------------------- d'où vient un effet
    def _apres_action(self, type_, chaine):
        """routines.py : une action vient d'être faite par l'exécution qui porte `chaine`."""
        if not chaine:
            return
        mono = self.sys.monotonic()
        if type_ == "mode":
            self._mode_pose = {"version": self.hub.modes.version, "chaine": chaine, "fin": self.hub.modes.etat()["fin"]}
        elif type_ == "pc":
            self._suites["pc"] = self._suites["alerte"] = (mono + SUITE_PC_S, chaine)
        elif type_ == "app":
            self._suites["alerte"] = (mono + SUITE_APP_S, chaine)

    def _suite(self, quoi):
        s = self._suites.get(quoi)
        return s[1] if s and self.sys.monotonic() < s[0] else ()

    def relayer(self, a):
        """Relais de Hub.alerte. N'agit pas ici (on peut être au milieu d'une action) : la boucle s'en charge."""
        t = a.get("type")
        if (t in ALERTES or t == "minecraft") and self.sys.monotonic() - self.depart >= DEPART_S:
            directe = getattr(self.r.contexte, "chaine", ())
            self.alertes.append((t, directe or self._suite("alerte"), bool(directe)))
        return None

    # ------------------------------------------------------------------------------------- la boucle
    def tick(self, temp=None):
        """Boucle du hub (toutes les 2 s), après routines.tick. Ne lève jamais, ne demande rien au réseau."""
        try:
            self._sur_mode()
            self._sur_pc()
            while self.alertes:
                t, chaine, directe = self.alertes.popleft()
                self.evenement("joueur" if t == "minecraft" else "alerte", None if t == "minecraft" else t, chaine, directe)
            l = self.actives()
            if l:
                self._heures(l)
                self._temperature(l, temp)
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : automatisations : %r" % ex, flush=True)

    def _sur_mode(self):
        m = self.hub.modes
        with m.lock:
            actif, version = m.actif(), m.version
        avant, self._mode = self._mode, (actif, version)
        if avant is None or avant[0] == actif:
            return
        p, chaine = self._mode_pose, ()
        if p is not None and (p["version"] == version or
                              p["version"] == avant[1] and version == avant[1] + 1 and p["fin"] is not None and self.sys.now() >= p["fin"]):
            chaine = p["chaine"]                             # posé par une automatisation, ou fin prévue de ce mode-là
        self.evenement("mode", actif, chaine, True)

    def _sur_pc(self):
        pc = self.hub.maison.pc
        v = pc.get("en_ligne") if isinstance(pc, dict) else None
        if v is None:
            self._pc_off = None
            return
        if v is True:
            self._pc_off = None
        else:
            # la tour coupée du réseau ne voit plus le PC : ce n'est pas un PC éteint
            if self._pc_off is None:
                self._pc_off = self.sys.monotonic()
            if self._pc is not False and (self.sys.monotonic() - self._pc_off < PC_ETEINT_S or not self.sys.primary_ip()):
                return
        avant, self._pc = self._pc, v
        if avant is not None and avant != v:
            self.evenement("pc", "allume" if v else "eteint", self._suite("pc") if v else (), False)

    def _heures(self, l):
        g, faits = self.r.garde, None
        for a in l:
            d = a["declencheur"]
            if d["type"] not in ("heure", "soleil"):
                continue
            faits = self.r.etat()["faits"] if faits is None else faits
            fait = faits.get(a["id"], 0)
            c = self.echeance(d)
            if not g.due(c, fait):
                continue
            self.r.noter_etat("faits", a["id"], c)           # noté AVANT d'agir
            self._declencher(a, (), True)

    def echeance(self, d, avenir=False):
        now = self.sys.now()
        if d["type"] == "heure":
            return echeance(d["heure"], d["jours"], now, avenir)
        lieu = self.hub.ciel._lieu()
        for k in (range(0, 9) if avenir else (0, -1)):
            jour = midi(now, k)
            s = lever_coucher(jour, *lieu)
            if s is None:
                continue
            c = s[0 if d["quand"] == "lever" else 1] + d["decalage"] * 60
            if (c > now if avenir else c <= now) and ("lun", "mar", "mer", "jeu", "ven", "sam", "dim")[time.localtime(jour).tm_wday] in d["jours"]:
                return c
        return None

    def _temperature(self, l, temp):
        if type(temp) not in (int, float):
            return
        for a in l:
            if a["declencheur"]["type"] != "temperature":
                continue
            seuil, n = a["declencheur"]["seuil"], self._chaud.get(a["id"], "?")
            if temp < seuil - ECART_C:
                self._chaud[a["id"]] = 0
            elif temp < seuil:
                self._chaud[a["id"]] = 0 if n not in (None, "?") else n
            elif n == "?":
                self._chaud[a["id"]] = None                  # déjà chaud au premier regard : point de départ
            elif n is not None:
                self._chaud[a["id"]] = n + 1
                if n + 1 >= CHAUD_TOURS:
                    self._chaud[a["id"]] = None
                    self._declencher(a, (), True)

    def evenement(self, type_, valeur, chaine=(), sure=True):
        """Quelque chose vient de se passer. `sure` : la chaîne est certaine (sinon seulement probable : on coupe, sans mettre en pause)."""
        cle = {"mode": "mode", "telephone": "sens", "pc": "sens", "alerte": "alerte"}.get(type_)
        for a in self.actives(type_):
            if cle is None or a["declencheur"][cle] == valeur:
                self._declencher(a, chaine, sure)

    # ------------------------------------------------------------------------------------- déclencher, ou pas
    def _pause(self, a, raison, texte):
        self.r.noter_etat("pauses", a["id"], {"raison": raison, "t": int(self.sys.now())})
        self.r.noter(a["nom"], "automatisation", False, texte)
        self.hub.alerte("routine", "warn", "Une automatisation est en pause : regarde la page Routines.", cle_limite=("routine", "pause", a["id"]))

    def _declencher(self, a, chaine, sure):
        mono, i = self.sys.monotonic(), a["id"]
        mode = self.hub.modes.actif()
        if mode == "vacances" and not a["vacances"] or mode == "absent" and not a["absent"]:
            return
        if i in chaine or self._boucle(a):
            if sure or i not in chaine:
                self._pause(a, "boucle", "Boucle coupée : cette automatisation se relançait elle-même. Elle est en pause.")
            else:
                self.r.noter(a["nom"], "automatisation", True, "Pas relancée : elle est peut-être la cause de ce qui vient de se passer.")
            return
        if len(chaine) >= NIVEAUX_MAX:
            self.r.noter(a["nom"], "automatisation", True, "Pas lancée : déjà %d automatisations à la suite." % NIVEAUX_MAX)
            return
        self.departs = {k: [t for t in l if mono - t < 86400] for k, l in self.departs.items()}
        l = self.departs.get(i, [])
        if l and mono - l[-1] < a["delai_min"] * 60:
            return
        if sum(1 for t in l if mono - t < 3600) >= PAR_HEURE or len(l) >= PAR_JOUR or sum(map(len, self.departs.values())) >= TOTAL_JOUR:
            if mono - self.dit.get(i, -1e9) >= 3600:         # dit une fois par heure au plus
                self.dit[i] = mono
                self.r.noter(a["nom"], "automatisation", True, "Pas lancée : elle est déjà partie trop souvent (au plus %d fois par heure et %d par jour)."
                             % (PAR_HEURE, PAR_JOUR))
            return
        self.departs[i] = l + [mono]
        fin = lambda ok, texte: self._fin(a, ok)             # noqa: E731
        try:
            if "routine" in a["quoi"]:
                self.r.lancer(a["quoi"]["routine"], "auto", chaine + (i,), fin)
            else:
                self.r.executer(a["nom"], [a["quoi"]["action"]], "auto", i, chaine + (i,), fin)
        except ApiError as ex:
            self.r.noter(a["nom"], "automatisation", ex.code == "en_cours", "Pas lancée : %s" % ex.message)
            if ex.code not in ("en_cours", "trop"):
                self._fin(a, False)

    def _fin(self, a, ok):
        n = self.r.etat()["echecs"].get(a["id"], 0)
        if ok is not False:
            if n:
                self.r.noter_etat("echecs", a["id"], None)
            return
        if n + 1 >= ECHECS_MAX:
            self.r.noter_etat("echecs", a["id"], None)
            self._pause(a, "echecs", "%d échecs de suite : cette automatisation est en pause." % ECHECS_MAX)
        else:
            self.r.noter_etat("echecs", a["id"], n + 1)

    def _actions(self, a):
        if "action" in a["quoi"]:
            return [a["quoi"]["action"]]
        r = next((x for x in self.r.liste() if x["id"] == a["quoi"]["routine"]), None)
        return r["actions"] if r else []

    def _boucle(self, a):
        """Une boucle visible d'avance : « quand le PC s'éteint, le réveiller »."""
        return a["declencheur"] == {"type": "pc", "sens": "eteint"} and any(x.get("type") == "pc" for x in self._actions(a))

    # ------------------------------------------------------------------------------------- ce que l'interface lit, et les réglages
    def status(self):
        e = self.r.etat()
        l = []
        for a in self.liste():
            d = a["declencheur"]
            q = {"action": self.r._actions_dites([a["quoi"]["action"]])[0]} if "action" in a["quoi"] else a["quoi"]
            l.append(dict(a, quoi=q, pause=e["pauses"].get(a["id"]), echecs=e["echecs"].get(a["id"], 0),
                          prochaine=self.echeance(d, True) if a["actif"] and a["id"] not in e["pauses"] and not self.r.suspendu()
                          and d["type"] in ("heure", "soleil") else None))
        noms = {t[0]: t[1] for t in TYPES_ALERTES}
        return {"autos": l, "options_autos": {"delais": list(DELAIS), "decalages": list(DECALAGES), "seuils": list(SEUILS), "max": AUTOS_MAX,
                                              "alertes": [{"id": t, "nom": noms[t]} for t in ALERTES], "modes": [{"id": m, "nom": NOMS_MODES[m]} for m in TOUS_MODES],
                                              "par_heure": PAR_HEURE, "par_jour": PAR_JOUR, "telephone": self.hub.presence.suit()}}

    def agir(self, action, b):
        """Actions de POST /api/routines (preuve forte déjà vérifiée par Routines.agir)."""
        l = self.liste()
        avant = None
        if "id" in b or action != "auto":
            avant = next((x for x in l if x["id"] == self.r._id(b)), None)
            if avant is None:
                raise ApiError(404, "Cette automatisation n'existe plus.", "inconnu_id")
        if action == "auto_supprimer":
            self.r.enregistrer(autos=[x for x in l if x["id"] != avant["id"]])
            return "Automatisation supprimée."
        if action == "auto_reprendre":
            self._remettre(avant["id"])
            return "L'automatisation reprend."
        if avant is None and len(l) >= AUTOS_MAX:
            raise ApiError(409, "Déjà %d automatisations : supprimes-en une d'abord." % AUTOS_MAX, "plein")
        a = dict(avant or {"id": self.r.nouvel_id(), "nom": None, "actif": True, "declencheur": None, "quoi": None, "delai_min": 5, "vacances": False, "absent": True})
        if "nom" in b or avant is None:
            a["nom"] = lire_nom(b.get("nom"))
        if "declencheur" in b or avant is None:
            a["declencheur"] = verifier_declencheur(b.get("declencheur"))
        if "quoi" in b or avant is None:
            a["quoi"] = self._lire_quoi(b.get("quoi"))
        for k in ("actif", "vacances", "absent"):
            if k in b:
                if not isinstance(b[k], bool):
                    raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
                a[k] = b[k]
        if "delai_min" in b:
            a["delai_min"] = _parmi(b, "delai_min", DELAIS)
        d = a["declencheur"]
        if d == {"type": "mode", "mode": "vacances"} and not a["vacances"] or d == {"type": "mode", "mode": "absent"} and not a["absent"]:
            raise ApiError(400, "Pour partir au passage en mode %s, elle doit être permise pendant ce mode." % NOMS_MODES[d["mode"]], "vacances")
        if self._boucle(a):
            raise ApiError(400, "Réveiller le PC quand il s'éteint : il ne pourrait plus jamais s'éteindre.", "boucle")
        self.r.enregistrer(autos=[a if x["id"] == a["id"] else x for x in l] if avant else l + [a])
        self._remettre(a["id"], a != avant)
        return "Automatisation enregistrée."

    def _remettre(self, i, change=True):
        """Modifiée ou relancée à la main : échecs et pause oubliés, une heure déjà passée ne se rattrape pas."""
        if not change:
            return
        self.r.noter_etat("pauses", i, None)
        self.r.noter_etat("echecs", i, None)
        self._chaud.pop(i, None)
        self._suites = {k: s for k, s in self._suites.items() if i not in s[1]}      # Justin la relance : ce qu'elle avait causé est oublié
        a = next((x for x in self.liste() if x["id"] == i), None)
        if a and a["declencheur"]["type"] in ("heure", "soleil"):
            self.r.noter_etat("faits", i, int(self.sys.now()))

    def _lire_quoi(self, q):
        if isinstance(q, dict) and set(q) == {"routine"}:
            if not isinstance(q["routine"], str) or not any(r["id"] == q["routine"] for r in self.r.liste()):
                raise ApiError(400, "Cette routine n'existe plus.", "routine")
            return {"routine": q["routine"]}
        if isinstance(q, dict) and set(q) == {"action"}:
            a = verifier_action(self.hub, q["action"])
            if a["type"] == "attendre":
                raise ApiError(400, "« Attendre » tout seul ne sert à rien.", "action")
            return {"action": a}
        raise ApiError(400, "Alors : une routine, ou une action de la liste.", "quoi")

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
  débit      un délai minimal entre deux départs, 6 par heure et 24 par jour pour chacune, 60 par jour pour toutes celles qu'un événement
             déclenche (l'heure et le soleil n'y comptent pas : bornés d'avance, personne ne peut les priver de leur tour) ;
  niveau     un événement donne à ce qui suit une ORIGINE (routines.permise) : un mode posé par un jeton ou par l'écran ne fait faire que
             ce que ce lanceur aurait pu faire lui-même. Ce qu'un tiers peut provoquer (EXTERNES : téléphone, PC, alerte, joueur,
             température) ne réveille un PC et ne touche à une app que si l'automatisation est marquée pour ça (« tiers »), sous preuve
             forte. Une alerte de SÉCURITÉ ne fait qu'une chose : prévenir ;
  échecs     3 échecs de suite : en pause jusqu'à ce que Justin la relance ;
  modes      en Vacances et en Absent, elle ne part que si sa case le dit ;
  suspendre  un bouton arrête tout ce qui se lance tout seul (routines.suspendu).
Les départs du jour, les échecs, les pauses et les heures traitées sont gardés, écrits quand ils changent (jamais un départ causé par une
allée ou une venue du téléphone : il en donnerait l'heure).
"""
import collections
import time

from .core import ApiError, avec_marque, effacable
from .horloge import RE_ID, midi
from .maison import lever_coucher
from .modes import MODES as TOUS_MODES, NOMS as NOMS_MODES
from .notifs import IDS_TYPES, TYPES as TYPES_ALERTES
from .routines import FORTES, PRESENCE, SANS_EFFET, echeance, empreinte_action, lire_heure, lire_jours, lire_nom, permise, verifier_action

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
SECURITE = ("pin", "raccourci", "integrite", "nouvel_appareil", "cle_tailscale")
ALERTES_APP = ("app", "app_suivi", "jeux_serveur", "jeux_lenteur")      # celles qu'une app qu'on vient de lancer peut causer
EXTERNES = ("telephone", "pc", "alerte", "joueur", "temperature")
# Qui peut provoquer un déclencheur, sans code ni jeton (montré par l'éditeur)
QUI = {"telephone": "n'importe quel appareil de ton réseau (l'adresse d'un téléphone se copie)",
       "pc": "n'importe quel appareil de ton réseau (il peut réveiller le PC ou se faire passer pour lui)",
       "joueur": "tout joueur qui peut entrer sur ton serveur Minecraft",
       "temperature": "tout ce qui fait travailler la tour, une app ou un joueur compris",
       "alerte": "quelqu'un d'autre que toi (une alerte se provoque, parfois depuis le réseau)"}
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
    ACTIONS = {"auto": {"id", "nom", "actif", "declencheur", "quoi", "delai_min", "vacances", "absent", "tiers"}, "auto_supprimer": {"id"}, "auto_reprendre": {"id"}}

    def __init__(self, hub):
        self.hub, self.sys, self.r = hub, hub.sys, hub.routines
        self.r.sur_action = self._apres_action
        self.depart = self.sys.monotonic()
        self.alertes = collections.deque(maxlen=50)          # (type, chaîne, sûre) : remplie par Hub.alerte, vidée par la boucle
        mono, now = self.depart, self.sys.now()              # id -> instants (monotones) des départs du jour, relus après un redémarrage
        self.departs = {i: sorted(mono - min(max(0, now - t), 86400) for t in l) for i, l in self.r.etat()["departs"].items()}
        self.dit = {}                                        # id -> instant du dernier « budget atteint » noté
        self._mode = None                                    # (actif, version) au tour précédent
        self._mode_pose = None                               # {"version", "chaine", "fin"} : le dernier mode posé par une chaîne
        self._pc, self._pc_off = None, None
        self._suites = {}                                    # "pc" ou un type d'alerte -> (jusqu'à, chaîne)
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
                            "absent": x.get("absent") is not False, "tiers": False})
                out[-1]["tiers"] = self._couverte(out[-1], x.get("tiers"))
            except (KeyError, TypeError, ApiError):
                continue
        return out

    def _couverte(self, a, marque):
        """La marque gardée (la liste des actions fortes vues en la posant), si elle couvre encore tout ce que fait l'automatisation ; sinon faux."""
        return marque if isinstance(marque, list) and marque and all(isinstance(m, str) for m in marque) \
            and {empreinte_action(x) for x in self._a_marquer(a)} <= set(marque) else False

    def actives(self, type_=None):
        if self.r.suspendu():
            return []
        l = [a for a in self.liste() if a["actif"] and type_ in (None, a["declencheur"]["type"])]
        pauses = self.r.etat()["pauses"] if l else {}
        return [a for a in l if a["id"] not in pauses]

    # ------------------------------------------------------------------------------------- d'où vient un effet
    def _apres_action(self, a, chaine):
        """routines.py : l'action `a` vient d'être faite par l'exécution qui porte `chaine`. Ce qu'elle peut causer, et rien d'autre."""
        if not chaine:
            return
        mono = self.sys.monotonic()
        if a["type"] == "mode":
            self._mode_pose = {"version": self.hub.modes.version, "chaine": chaine, "fin": self.hub.modes.etat()["fin"]}
        elif a["type"] == "pc":
            self._suites["pc"] = (mono + SUITE_PC_S, chaine)
        elif a["type"] == "app":
            for t in ALERTES_APP + (("minecraft",) if a["app"] == "minecraft" else ()):
                self._suites[t] = (mono + SUITE_APP_S, chaine)

    def _suite(self, quoi):
        s = self._suites.get(quoi)
        return s[1] if s and self.sys.monotonic() < s[0] else ()

    def relayer(self, a):
        """Relais de Hub.alerte. N'agit pas ici (on peut être au milieu d'une action) : la boucle s'en charge."""
        t = a.get("type")
        if (t in ALERTES or t == "minecraft") and self.sys.monotonic() - self.depart >= DEPART_S:
            directe = getattr(self.r.contexte, "chaine", ())
            self.alertes.append((t, directe or self._suite(t), bool(directe), effacable()))
        return None

    # ------------------------------------------------------------------------------------- la boucle
    def tick(self, temp=None):
        """Boucle du hub (toutes les 2 s), après routines.tick. Ne lève jamais, ne demande rien au réseau."""
        try:
            self._sur_mode()
            self._sur_pc()
            while self.alertes:
                t, chaine, directe, marque = self.alertes.popleft()
                origine = ("securite",) if t in SECURITE else ("tiers",)
                self.evenement("joueur" if t == "minecraft" else "alerte", None if t == "minecraft" else t, chaine, directe,
                               origine + ("arrivee",) if marque else origine)      # causée par une allée ou venue : ses suites aussi
            l = self.actives()
            if l:
                self._heures(l)
                self._temperature(l, temp)
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : automatisations : %r" % ex, flush=True)

    def _sur_mode(self):
        m = self.hub.modes
        with m.lock:
            actif, version, par = m.actif(), m.version, m.par
        avant, self._mode = self._mode, (actif, version)
        if avant is None or avant[0] == actif:
            return
        p, chaine = self._mode_pose, ()
        if p is not None and (p["version"] == version or
                              p["version"] == avant[1] and version == avant[1] + 1 and p["fin"] is not None and self.sys.now() >= p["fin"]):
            chaine = p["chaine"]                             # posé par une automatisation, ou fin prévue de ce mode-là
        self.evenement("mode", actif, chaine, True, par)

    def _sur_pc(self):
        pc = self.hub.maison.pc
        v = pc.get("en_ligne") if isinstance(pc, dict) else None
        if self.hub.pc_auto.reveil_interne():                # A71-02 : la tour l'allume et l'éteint pour sa sauvegarde : ce n'est pas un événement
            self._pc, self._pc_off = v if v is not None else self._pc, None
            return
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
            # B71-07 : la tour sait souvent qui l'a demandé ; sinon, un tiers
            cause = self.hub.wol.cause(self.hub.wol.targets()[0]["id"], v, SUITE_PC_S)
            self.evenement("pc", "allume" if v else "eteint", self._suite("pc") if v else (), False, ("tiers",) if cause is None else cause)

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
            self._declencher(a, (), True, ("horaire",))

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
                    self._declencher(a, (), True, ("tiers",))

    def evenement(self, type_, valeur, chaine=(), sure=True, origine=None):
        """Quelque chose vient de se passer. `sure` : la chaîne est certaine (sinon seulement probable : on coupe, sans mettre en pause).
        `origine` : d'où vient un changement de mode ; les autres événements viennent d'un tiers."""
        if origine is None:
            origine = (valeur,) if type_ == "telephone" else ("securite",) if type_ == "alerte" and valeur in SECURITE else ("tiers",)
        cle = {"mode": "mode", "telephone": "sens", "pc": "sens", "alerte": "alerte"}.get(type_)
        for a in self.actives(type_):
            if cle is None or a["declencheur"][cle] == valeur:
                self._declencher(a, chaine, sure, origine)

    # ------------------------------------------------------------------------------------- déclencher, ou pas
    def _pause(self, a, raison, texte, origine=()):
        cachee = PRESENCE & set(origine) and not self.hub.presence.reglages()["historique"]      # l'heure d'une allée ou venue ne s'écrit pas
        self.r.noter_etat("pauses", a["id"], {"raison": raison, "t": 0 if cachee else int(self.sys.now())})
        self.r.noter(a["nom"], "automatisation", False, texte, origine)
        self.hub.alerte("routine", "warn", "Une automatisation est en pause : regarde la page Routines.", cle_limite=("routine", "pause", a["id"]))

    def _declencher(self, a, chaine, sure, origine=()):
        with avec_marque(PRESENCE & set(origine)):
            self._partir(a, chaine, sure, origine)

    def _partir(self, a, chaine, sure, origine):
        noter = lambda ok, texte: self.r.noter(a["nom"], "automatisation", ok, texte, origine)      # noqa: E731
        mono, i = self.sys.monotonic(), a["id"]
        mode = self.hub.modes.actif()
        if mode == "vacances" and not a["vacances"] or mode == "absent" and not a["absent"]:
            return
        if i in chaine or self._boucle(a) or chaine and self._defait_extinction(a, chaine):
            if sure or i not in chaine:
                self._pause(a, "boucle", "Boucle coupée : cette automatisation se relançait elle-même, ou rallumait le PC dès qu'il s'éteint. Elle est en pause.", origine)
            else:
                noter(True, "Pas relancée : elle est peut-être la cause de ce qui vient de se passer.")
            return
        if len(chaine) >= NIVEAUX_MAX:
            noter(True, "Pas lancée : déjà %d automatisations à la suite." % NIVEAUX_MAX)
            return
        self.departs = {k: [t for t in l if mono - t < 86400] for k, l in self.departs.items()}
        l = self.departs.get(i, [])
        if l and mono - l[-1] < a["delai_min"] * 60:
            return
        propre = sum(1 for t in l if mono - t < 3600) >= PAR_HEURE or len(l) >= PAR_JOUR
        horaires = {x["id"] for x in self.liste() if x["declencheur"]["type"] in ("heure", "soleil")}
        commun = i not in horaires and sum(len(x) for k, x in self.departs.items() if k not in horaires) >= TOTAL_JOUR
        if propre or commun:
            if mono - self.dit.get(i, -1e9) >= 3600:         # dit une fois par heure au plus
                self.dit[i] = mono
                noter(True, "Pas lancée : elle est déjà partie trop souvent (au plus %d fois par heure et %d par jour)." % (PAR_HEURE, PAR_JOUR) if propre else
                      "Pas lancée : les automatisations sont déjà parties %d fois aujourd'hui, toutes ensemble." % TOTAL_JOUR)
            return
        self.departs[i] = l + [mono]
        if not PRESENCE & set(origine):
            now = self.sys.now()
            self.r.noter_etat("departs", i, [max(0, int(now - (mono - t))) for t in self.departs[i]][-PAR_JOUR:])
        fin = lambda ok, texte: self._fin(a, ok, origine)    # noqa: E731
        marquee = bool(a["tiers"]) and a["declencheur"]["type"] in EXTERNES
        try:
            if "routine" in a["quoi"]:
                self.r.lancer(a["quoi"]["routine"], "auto", chaine + (i,), fin, origine, marquee)
            else:
                self.r.executer(a["nom"], [a["quoi"]["action"]], "auto", i, chaine + (i,), fin, origine, marquee)
        except ApiError as ex:
            noter(ex.code == "en_cours", "Pas lancée : %s" % ex.message)
            if ex.code not in ("en_cours", "trop"):
                self._fin(a, False, origine)

    def _fin(self, a, ok, origine=()):
        n = self.r.etat()["echecs"].get(a["id"], 0)
        if ok is not False:
            if n:
                self.r.noter_etat("echecs", a["id"], None)
            return
        if n + 1 >= ECHECS_MAX:
            self.r.noter_etat("echecs", a["id"], None)
            self._pause(a, "echecs", "%d échecs de suite : cette automatisation est en pause." % ECHECS_MAX, origine)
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

    def _defait_extinction(self, a, chaine):
        """La même, en plusieurs temps : le PC s'éteint, une automatisation change le mode, ce mode le réveille."""
        eteint = {x["id"] for x in self.liste() if x["declencheur"] == {"type": "pc", "sens": "eteint"}}
        return bool(eteint & set(chaine)) and any(x.get("type") == "pc" for x in self._actions(a))

    def _boucle_a_deux(self, autos):
        """Vue d'avance, à l'enregistrement : ces automatisations rallument-elles le PC dès qu'il s'éteint, par un mode ?"""
        modes = {m for a in autos if a["actif"] and a["declencheur"] == {"type": "pc", "sens": "eteint"} for x in self._actions(a) if x.get("type") == "mode"
                 for m in (x.get("mode"), "normal" if x.get("duree") else None)}      # un mode qui a une fin ramène Normal
        return any(a["actif"] and a["declencheur"]["type"] == "mode" and a["declencheur"]["mode"] in modes and any(x.get("type") == "pc" for x in self._actions(a)) for a in autos)

    def _a_marquer(self, a):
        """Les actions fortes qu'un tiers provoquerait : elles demandent la marque « tiers »."""
        d = a["declencheur"]
        return [x for x in self._actions(a) if x.get("type") in FORTES] if d["type"] in EXTERNES and d.get("alerte") not in SECURITE else []

    def avertissement(self, a):
        """La phrase à lire avant de marquer l'automatisation `a` (l'éditeur montre la même)."""
        types = {x["type"] for x in self._a_marquer(a)}
        fait = " et ".join(t for k, t in (("pc", "réveiller un PC"), ("app", "démarrer ou arrêter une app")) if k in types)
        return "Attention : %s peut déclencher cette automatisation sans ton code. Elle pourra alors %s." % (QUI[a["declencheur"]["type"]], fait)

    # ------------------------------------------------------------------------------------- ce que l'interface lit, et les réglages
    def status(self):
        e = self.r.etat()
        l = []
        for a in self.liste():
            d = a["declencheur"]
            q = {"action": self.r._actions_dites([a["quoi"]["action"]])[0]} if "action" in a["quoi"] else a["quoi"]
            sautees = [] if a["tiers"] else [x["type"] for x in self._a_marquer(a)]      # la routine a pu changer depuis
            if d.get("alerte") in SECURITE:
                sautees = [x["type"] for x in self._actions(a) if x["type"] not in SANS_EFFET]
            l.append(dict(a, tiers=bool(a["tiers"]), quoi=q, sautees=sorted(set(sautees)), pause=e["pauses"].get(a["id"]), echecs=e["echecs"].get(a["id"], 0),
                          prochaine=self.echeance(d, True) if a["actif"] and a["id"] not in e["pauses"] and not self.r.suspendu()
                          and d["type"] in ("heure", "soleil") else None))
        noms = {t[0]: t[1] for t in TYPES_ALERTES}
        return {"autos": l, "options_autos": {"delais": list(DELAIS), "decalages": list(DECALAGES), "seuils": list(SEUILS), "max": AUTOS_MAX,
                                              "alertes": [{"id": t, "nom": noms[t]} for t in ALERTES], "modes": [{"id": m, "nom": NOMS_MODES[m]} for m in TOUS_MODES],
                                              "qui": dict(QUI), "fortes": list(FORTES), "securite": list(SECURITE), "par_heure": PAR_HEURE, "par_jour": PAR_JOUR, "telephone": self.hub.presence.suit()}}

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
        a = dict(avant or {"id": self.r.nouvel_id(), "nom": None, "actif": True, "declencheur": None, "quoi": None, "delai_min": 5, "vacances": False, "absent": True, "tiers": False})
        if "nom" in b or avant is None:
            a["nom"] = lire_nom(b.get("nom"))
        if "declencheur" in b or avant is None:
            a["declencheur"] = verifier_declencheur(b.get("declencheur"))
        if "quoi" in b or avant is None:
            a["quoi"] = self._lire_quoi(b.get("quoi"))
        for k in ("actif", "vacances", "absent", "tiers"):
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
        if d.get("alerte") in SECURITE and any(x.get("type") not in SANS_EFFET for x in self._actions(a)):
            raise ApiError(400, "Une alerte de sécurité ne peut que t'envoyer une notification : n'importe qui peut la provoquer.", "securite")
        if avant and "tiers" not in b and (a["quoi"], d) != (avant["quoi"], avant["declencheur"]):
            a["tiers"] = False                               # la marque valait pour ce qu'elle faisait
        # la marque garde la liste de ce qu'elle couvre : elle ne vaut pas pour une action choisie plus tard
        a["tiers"] = bool(a["tiers"]) and (sorted({empreinte_action(x) for x in self._a_marquer(a)}) or False)
        if self._a_marquer(a) and not a["tiers"] and a["actif"]:
            raise ApiError(400, "%s Coche « Permettre quand même » pour l'accepter." % self.avertissement(a), "tiers")
        l2 = [a if x["id"] == a["id"] else x for x in l] if avant else l + [a]
        if a["actif"] and self._boucle_a_deux(l2) and not self._boucle_a_deux([x for x in l2 if x["id"] != a["id"]]):
            raise ApiError(400, "Deux automatisations rallumeraient le PC dès qu'il s'éteint : l'une change le mode, l'autre le réveille à ce mode.", "boucle")
        self.r.enregistrer(autos=l2)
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

"""Résumé du soir (1.0.69) : à l'heure choisie, UN message qui compte les alertes de la journée. Éteint au départ.

Il s'ajoute aux alertes, il ne remplace, ne retient ni ne retarde aucune d'elles : il lit seulement le journal des alertes
(journal_alertes.py), après coup. Pas d'envoi si la journée est vide. Type « resume_soir », niveau « info », budget à part ; il
ne parle que des types COCHÉS dans Notifications : les autres n'y sont que comptés, sans nom ni texte (« et 2 autres dans le
journal »), et ne font pas partir de message à eux seuls (A69-09). Il passe par Hub.alerte comme le reste :
retenu par les modes qui retiennent une notification ordinaire (Cinéma, Travail), envoyé dans les autres. Une fois par jour (gardé sur le disque ; une date dans le futur, laissée par une
horloge fausse, est oubliée : A69-10) ; tour éteinte à l'heure dite : envoyé au retour, 2 heures plus tard
au plus, sinon oublié.
"""
import threading
import time

from .core import ApiError
from .ecran_vivant import Debit
from .horloge import cible_locale

CLE = "resume_soir"
HEURES = ("18:00", "19:00", "20:00", "21:00", "22:00", "23:00")
DEFAUT_HEURE = "21:00"
RETARD_MAX_S = 2 * 3600
SANS = ("resume_soir", "rapport", "rapport_semaine", "bulletin", "echeance")          # le résumé ne se résume pas lui-même
LIBELLE = "Résumé du soir"


class ResumeSoir:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.debit = Debit(self.sys.monotonic)
        self._minute = None

    def reglages(self):
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        return {"actif": d.get("actif") is True, "heure": d["heure"] if d.get("heure") in HEURES else DEFAUT_HEURE,
                "fait": d["fait"] if isinstance(d.get("fait"), str) and len(d["fait"]) == 10 else ""}

    def prochain(self):
        """Pour l'agenda de la tour : le prochain résumé, ou None."""
        r = self.reglages()
        if not r["actif"]:
            return None
        now = self.sys.now()
        c = cible_locale(now, r["heure"])
        return int(c if c > now else cible_locale(now + 86400, r["heure"]))

    def status(self):
        r = self.reglages()
        try:
            n = self.hub.notifs
            canal = bool(n._canaux(n.reglages()))
        except Exception:                                    # noqa: BLE001
            canal = False
        return {"actif": r["actif"], "heure": r["heure"], "canal": canal}

    def apercu(self):
        """Ce que le message dirait maintenant (GET /api/resume-soir), ou None si la journée est vide."""
        return self._message(self.sys.now())

    def agir(self, b, client=None):
        """POST /api/resume-soir : {actif?, heure?}."""
        if not isinstance(b, dict) or not b or set(b) - {"actif", "heure"}:
            raise ApiError(400, "Indique « actif » ou « heure ».", "champ")
        if "actif" in b and not isinstance(b["actif"], bool):
            raise ApiError(400, "« actif » doit valoir vrai ou faux.", "actif")
        if "heure" in b and (not isinstance(b["heure"], str) or b["heure"] not in HEURES):
            raise ApiError(400, "« heure » : %s." % ", ".join(HEURES), "heure")
        with self.lock:
            self.debit.compter(client)
            r = self.reglages()
            avant = dict(r)
            r.update(b)
            now = self.sys.now()
            if (r["actif"], r["heure"]) != (avant["actif"], avant["heure"]) and now >= cible_locale(now, r["heure"]):
                r["fait"] = time.strftime("%Y-%m-%d", time.localtime(now))      # heure déjà passée : demain
            self.state.set(CLE, r)
            self._minute = None
        return self.status()

    # ------------------------------------------------------------------------------------- le message
    def _entrees(self, now):
        lt = time.localtime(now)
        debut = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        j = self.hub.journal_alertes
        with j.lock:
            return [dict(e) for e in j.lignes if debut <= e["t"] <= now and e["type"] not in SANS]

    def _message(self, now):
        coches = self.hub.notifs.reglages()["types"]
        l = self._entrees(now)
        dits = [e for e in l if coches.get(e["type"]) is True]
        t, n = self._texte(dits), len(l) - len(dits)
        if t and n:
            t += "\nEt %d autre%s dans le journal." % (n, "s" * (n > 1))
        return t

    @staticmethod
    def _texte(l):
        """« 4 alertes aujourd'hui : 1 critique, 1 avertissement, 2 informations. Sauvegarde (2)… » : des comptes et des titres
        fixes, puis au plus deux alertes graves, repassées par agents.texte_alerte."""
        if not l:
            return None
        from .agents import texte_alerte
        from .notifs import TITRES
        n = {"crit": 0, "warn": 0, "info": 0}
        types = {}
        for e in l:
            n[e["niveau"] if e["niveau"] in n else "info"] += 1
            types[e["type"]] = types.get(e["type"], 0) + 1
        s = lambda k: "s" * (k > 1)                                                     # noqa: E731
        graves = ", ".join(x for x in ("%d critique%s" % (n["crit"], s(n["crit"])) if n["crit"] else "",
                                       "%d avertissement%s" % (n["warn"], s(n["warn"])) if n["warn"] else "",
                                       "%d information%s" % (n["info"], s(n["info"])) if n["info"] else "") if x)
        tries = sorted(types.items(), key=lambda x: (-x[1], x[0]))
        t = "%d alerte%s aujourd'hui : %s. %s%s." % (len(l), s(len(l)), graves, ", ".join(
            "%s%s" % (TITRES.get(k, "Autre"), " (%d)" % v if v > 1 else "") for k, v in tries[:6]),
            " et %d autre%s" % (len(tries) - 6, s(len(tries) - 6)) if len(tries) > 6 else "")
        top = [e for e in l if e["niveau"] == "crit"] or [e for e in l if e["niveau"] == "warn"]
        vus = []
        for e in reversed(top):
            x = texte_alerte(e["texte"], 100)
            if x and x not in vus and len(vus) < 2:
                vus.append(x)
        return t + "".join("\n- %s" % x for x in vus)

    def tick(self):
        """Boucle du hub ; regardé une fois par minute. Ne lève jamais."""
        try:
            now = self.sys.now()
            if int(now // 60) == self._minute:
                return
            self._minute = int(now // 60)
            with self.lock:
                r = self.reglages()
                auj = time.strftime("%Y-%m-%d", time.localtime(now))
                cible = cible_locale(now, r["heure"])
                if r["fait"] > auj:                          # avant l'heure du soir : rien n'est fait ; après : on ne redit pas
                    r["fait"] = auj if now >= cible else ""
                    self.state.set(CLE, r)
                if not r["actif"] or now < cible or r["fait"] >= auj:
                    return
                self.state.set(CLE, dict(r, fait=auj))       # noté AVANT l'envoi : jamais deux fois
            texte = self._message(now) if now - cible < RETARD_MAX_S else None
            if texte:
                self.hub.alerte("resume_soir", "info", LIBELLE, ui=False, texte_envoi=texte, cle_limite=("resume_soir", auj))
        except Exception:                                    # noqa: BLE001
            pass

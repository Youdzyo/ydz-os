"""Le PC, tout seul (1.0.71) : sauvegarde de la nuit, réveil et extinction à heure fixe. Vit sur le hub. Éteint au départ.

SAUVEGARDE DE LA NUIT. Pilote la sauvegarde qui existe (sauvegarde.py), n'en invente pas une autre :
  1. le PC répond ? sinon, réveil (Wake-on-LAN, l'adresse du PC enregistré doit être celle de la sauvegarde), 5 minutes au plus ;
  2. sauvegarde de la configuration, sa vérification, puis l'archive des photos si elle est allumée et en a une à envoyer ;
  3. rééteindre, que la sauvegarde ait réussi ou raté, seulement si TOUT est vrai : la case est cochée, c'est CETTE sauvegarde qui a
     réveillé le PC, personne d'autre ne l'a demandé allumé (bouton, routine, raccourci, réveil programmé), ni dans les 10 minutes
     d'avant ni depuis, plus rien n'est en cours, et le PC est « libre » deux fois à une minute d'écart (services.Wol.occupation).
Un échec : une seule alerte cette nuit-là, et plus rien avant le lendemain. Un PC qui refuse de s'éteindre n'est pas une sauvegarde ratée.
PAS DE DOUBLE : une sauvegarde réussie depuis moins de 12 heures suffit ; celle de la nuit saute alors son tour (sans réveiller le PC), et
l'horaire habituel saute le sien après elle (sauvegarde.planifier). Chacune le dit.
CAUSE INTERNE : ce réveil et cette extinction ne sont pas « le PC s'allume », « le PC s'éteint » pour les automatisations (reveil_interne).

EXTINCTION À HEURE FIXE : le même « libre » deux fois. L'extinction existante force la fermeture des programmes et ne vérifie rien : dans le
doute (session ouverte, même verrouillée ; mise à jour de Windows ; réponse inhabituelle), le PC reste allumé, et la page dit pourquoi.

VACANCES : ni réveil ni sauvegarde de la nuit, sauf si leur case le dit. Une seule tâche à la fois, dans un fil à part. Une heure dite se
rattrape 5 minutes au plus (routines.Garde). État gardé : la dernière échéance et le dernier résultat de chacune, une écriture par passage.
"""
import threading
import time

from .core import ApiError
from .ecran_vivant import Debit, champs
from .horloge import JOURS, entier
from .routines import echeance, lire_heure, lire_jours

CLE, CLE_ETAT = "pc_auto", "pc_auto_etat"
PC = "pc"                                  # le PC de ydz.conf, celui des sauvegardes
REVEIL_S, RELANCES_S = 300, (60, 150)
SAUVEGARDE_S, SUITES_S = 2 * 3600, 3 * 3600
LIBRE_S = 60
DEMANDE_S = 600                            # un allumage demandé depuis moins de 10 minutes : quelqu'un attend ce PC
RECENTE_S = 12 * 3600
RALLUMER_S = 180                           # après l'ordre d'extinction : le temps que le PC s'éteigne, au cas où quelqu'un vient de le demander
NUITS_LAISSE = 3                           # autant de nuits de suite réveillé et laissé allumé : une information, une seule
APRES_S = 600                              # après la sauvegarde de la nuit, le temps que maison.py voie le PC s'éteindre
DEFAUTS = {
    "sauvegarde": {"actif": False, "heure": "03:00", "jours": list(JOURS), "vacances": False, "reeteindre": False},
    "reveil": {"actif": False, "heure": "07:30", "jours": list(JOURS[:5]), "vacances": False},
    "extinction": {"actif": False, "heure": "23:30", "jours": list(JOURS)},
}
NOMS = {"sauvegarde": "Sauvegarde de la nuit", "reveil": "Réveil du PC", "extinction": "Extinction du PC"}
ACTIONS = {"regler": set(DEFAUTS) | {"photos"}, "photos_lancer": set()}


class Rate(Exception):
    pass


class PcAuto:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.reel = type(self.sys).__name__ == "System"
        self.lock = threading.Lock()
        self.debit = Debit(self.sys.monotonic)
        self.en_cours, self.etape = None, None
        self._nuit = None                                    # {"depuis", "jusqua"} : le PC a été réveillé par la sauvegarde de la nuit
        self._alerte = None                                  # instant de la dernière alerte « sauvegarde » (une seule par nuit d'échec)
        hub.relais.append(self._voir)

    def _voir(self, a):
        """Relais de Hub.alerte."""
        if a.get("type") == "sauvegarde" and a.get("niveau") in ("warn", "crit"):
            self._alerte = self.sys.monotonic()

    def _voulu(self):
        """Quelqu'un d'autre a-t-il demandé ce PC allumé, juste avant la sauvegarde de la nuit ou depuis ?"""
        return self._nuit is not None and self.hub.wol.voulu_depuis(PC, self._nuit["depuis"] - DEMANDE_S)

    def reveil_interne(self):
        """Le PC est-il allumé (ou vient-il d'être éteint) par la sauvegarde de la nuit, pour elle seule ? (automatismes.py)"""
        n = self._nuit
        return n is not None and (n["jusqua"] is None or self.sys.monotonic() < n["jusqua"]) and not self._voulu()

    def deja_faite(self):
        """L'instant de la dernière sauvegarde réussie, si la sauvegarde de la nuit est allumée et qu'elle a moins de 12 heures ; sinon None."""
        ok, now = (self.state.get("sauvegarde_etat") or {}).get("dernier_ok"), self.sys.now()
        return ok if self.reglages()["sauvegarde"]["actif"] and entier(ok, 1, 2 ** 40) and 0 <= now - ok < RECENTE_S else None

    def reglages(self):
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        out = {}
        for bloc, defaut in DEFAUTS.items():
            b = d.get(bloc) if isinstance(d.get(bloc), dict) else {}
            r = {k: b.get(k) is True if isinstance(v, bool) else v for k, v in defaut.items()}
            for k, lire in (("heure", lire_heure), ("jours", lire_jours)):
                try:
                    r[k] = lire(b[k])
                except (KeyError, ApiError):
                    pass
            out[bloc] = r
        return out

    def etat(self):
        d = self.state.get(CLE_ETAT)
        d = d if isinstance(d, dict) else {}
        out = {}
        for q in DEFAUTS:
            x = d.get(q) if isinstance(d.get(q), dict) else {}
            out[q] = {"fait": x["fait"] if entier(x.get("fait"), 0, 2 ** 40) else 0, "t": x["t"] if entier(x.get("t"), 0, 2 ** 40) else None,
                      "ok": x.get("ok") is True, "texte": str(x.get("texte") or "")[:300]}
            if q == "sauvegarde" and entier(x.get("laisse"), 1, 99):      # nuits de suite où le PC réveillé est resté allumé
                out[q]["laisse"] = x["laisse"]
        return out

    def _noter(self, quoi, **k):
        with self.lock:
            e = self.etat()
            e[quoi] = dict(e[quoi], **k)
            self.state.set(CLE_ETAT, e)

    # ------------------------------------------------------------------------------------- la boucle
    def tick(self):
        """Boucle du hub (toutes les 2 s). Ne lève jamais."""
        try:
            r = self.reglages()
            if not any(x["actif"] for x in r.values()) or self.hub.routines.suspendu():
                return
            e, now = None, self.sys.now()
            for quoi in ("reveil", "sauvegarde", "extinction"):
                if not r[quoi]["actif"]:
                    continue
                e = e or self.etat()
                c = echeance(r[quoi]["heure"], r[quoi]["jours"], now)
                if not self.hub.routines.garde.due(c, e[quoi]["fait"]):
                    continue
                if quoi != "reveil" and self.en_cours:
                    self._noter(quoi, fait=c, t=int(now), ok=False, texte="Pas faite : « %s » était en cours." % NOMS[self.en_cours])
                    continue
                if quoi != "extinction" and not r[quoi]["vacances"] and self.hub.modes.actif() == "vacances":
                    self._noter(quoi, fait=c, t=int(now), ok=True, texte="Pas faite : mode Vacances.")
                    continue
                self._noter(quoi, fait=c)                    # noté AVANT d'agir : jamais deux fois
                if quoi == "reveil":
                    self._reveil()
                else:
                    self._lancer(quoi)
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : PC : %r" % ex, flush=True)

    def _lancer(self, quoi):
        self.en_cours = quoi
        fn = {"sauvegarde": self._sauvegarde, "extinction": self._extinction}[quoi]

        def job():
            ok, texte, debut = False, "Erreur inattendue.", self.sys.monotonic()
            self._laisse, self._rallume = None, False
            try:
                ok, texte = True, fn()
            except Rate as ex:
                texte = str(ex)
            except ApiError as ex:
                texte = ex.message
            except Exception as ex:                          # noqa: BLE001
                print("ydzd : PC, %s : %r" % (quoi, ex), flush=True)
            if quoi == "sauvegarde":
                try:
                    texte = self._rendre_pc(ok, texte)
                except Exception as ex:                      # noqa: BLE001
                    print("ydzd : PC, extinction : %r" % ex, flush=True)
                if self._nuit is not None:
                    self._nuit["jusqua"] = self.sys.monotonic() + APRES_S
            self.en_cours, self.etape = None, None
            suite = {}
            if quoi == "sauvegarde" and not texte.startswith("Pas refaite"):
                suite["laisse"] = min(99, self.etat()[quoi].get("laisse", 0) + 1) if self._laisse and self._nuit is not None else 0
            self._noter(quoi, t=int(self.sys.now()), ok=ok, texte=texte, **suite)
            if suite.get("laisse") == NUITS_LAISSE:
                self.hub.alerte("sauvegarde", "info", "Trois nuits de suite, le PC réveillé pour la sauvegarde est resté allumé : %s (Routines › PC)." % self._laisse,
                                cle_limite=("sauvegarde", "laisse", int(debut)))
            # une information par nuit d'échec, pas deux : sauvegarde.py a pu prévenir ; l'extinction manquée se lit dans la page
            if not ok and quoi == "sauvegarde" and (self._alerte is None or self._alerte < debut):
                self.hub.alerte("sauvegarde", "info", "Sauvegarde de la nuit : %s" % texte, cle_limite=("sauvegarde", "nuit", int(debut)))
        if self.reel:
            threading.Thread(target=job, name="ydz-pc-" + quoi, daemon=True).start()
        else:
            job()

    def _reveil(self):
        """Un signal, sans attendre la réponse (un PC déjà allumé l'ignore) ; il compte aussi comme « quelqu'un veut ce PC allumé »."""
        try:
            self.hub.wol.wake(PC, origine=("horaire",))
            ok, texte = True, "Signal de réveil envoyé."
        except ApiError as ex:
            ok, texte = False, ex.message
        self._noter("reveil", t=int(self.sys.now()), ok=ok, texte=texte)

    # ------------------------------------------------------------------------------------- étapes
    def _attendre(self, cond, delai, pas=5):
        """Vrai dès que `cond()` ; faux après `delai` secondes, ou si tout est suspendu."""
        fin = self.sys.monotonic() + delai
        while not cond():
            if self.sys.monotonic() >= fin or self.hub.routines.suspendu():
                return False
            self.sys.sleep(pas)
        return True

    def _allume(self, ip):
        return self.hub.wol._online(ip) is True

    def _sauvegarde(self):
        sv, wol = self.hub.sauvegarde, self.hub.wol
        rs, self._nuit, self._calme = sv.reglages(), None, False
        if not sv.configuree(rs):
            raise Rate("la sauvegarde vers le PC n'est pas allumée (Réglages › Sauvegarde).")
        recente = self.deja_faite()
        if recente:
            return "Pas refaite : la sauvegarde de %s a moins de 12 heures." % time.strftime("%H:%M", time.localtime(recente))
        self.etape = "Le PC répond-il ?"
        ip = rs["hote"]
        if not self._allume(ip):
            self.sys.sleep(12)                               # wol garde sa réponse 10 s : un second regard, pas la même réponse
        if not self._allume(ip):
            t = next(t for t in wol.targets() if t["id"] == PC)
            if t.get("ip") != ip:
                raise Rate("le PC des sauvegardes n'est pas celui que la tour sait réveiller.")
            self.etape = "Réveil du PC"
            t0, relances = self.sys.monotonic(), list(RELANCES_S)
            self._nuit = {"depuis": t0, "jusqua": None}
            wol.wake(PC, nuit=True)

            def pret():
                if relances and self.sys.monotonic() - t0 >= relances[0]:
                    relances.pop(0)
                    wol.wake(PC, nuit=True)
                return self._allume(ip) and self._partage(ip)
            if not self._attendre(pret, REVEIL_S):
                raise Rate("le PC ne s'est pas réveillé en %d minutes." % (REVEIL_S // 60))
        self.etape = "Sauvegarde"
        debut = int(self.sys.now())
        if not sv.en_cours:                                  # « dès que le PC s'allume » a pu partir la première
            if sv.verif_en_cours and not self._attendre(lambda: not sv.verif_en_cours, SAUVEGARDE_S):
                raise Rate("une vérification n'en finit pas.")
            if not sv._place_retrouvee(rs):
                raise Rate("le disque du PC est plein.")
            try:
                sv.lancer(manuel=False)
            except ApiError as ex:
                if ex.code != "sauvegarde_en_cours":
                    raise
        if not self._attendre(lambda: not sv.en_cours, SAUVEGARDE_S):
            raise Rate("la sauvegarde n'a pas fini à temps.")
        d = sv.derniere() or {}
        if not d.get("ok") or (d.get("t") or 0) < debut - 3600:
            raise Rate("la sauvegarde a échoué (%s)." % str(d.get("erreur") or "raison inconnue")[:150].rstrip(". "))
        self.etape = "Vérification et photos"
        photos = self.hub.archive_photos

        def fini():
            photos.tick()
            return not (sv.en_cours or sv.verif_en_cours or photos.en_cours or photos.a_faire())
        self._calme = self._attendre(fini, SUITES_S)
        return "Sauvegarde faite."

    def _rendre_pc(self, ok, texte):
        """Après la sauvegarde de la nuit, réussie ou ratée : rend le texte complet, avec ce qu'est devenu le PC."""
        if not self.reglages()["sauvegarde"]["reeteindre"] or texte.startswith("Pas refaite"):
            return texte
        if self._nuit is None:
            return texte + " Le PC était déjà allumé : il le reste." if ok else texte
        if not self._allume(self.hub.sauvegarde.reglages()["hote"]):
            return texte                                     # il ne s'est jamais réveillé, ou plus là
        reste = texte + " Le PC reste allumé : %s."
        if ok and not self._calme:
            return reste % "quelque chose était encore en cours"
        try:
            raison = self._eteindre_si_libre(lambda: not self._voulu())
        except ApiError:
            return texte + " Le PC n'a pas accepté de s'éteindre."
        if raison:
            return reste % raison
        if self._rallume:
            return texte + " Le PC a été éteint, puis rallumé : quelqu'un venait de le demander."
        return "Sauvegarde faite, PC rééteint." if ok else texte + " Le PC est rééteint."

    def _partage(self, ip):
        """Le partage de fichiers répond (port 445) : Windows a fini de démarrer."""
        return self.sys.tcp_ouvert(ip, 445, 0.5)

    def _extinction(self):
        t = next(t for t in self.hub.wol.targets() if t["id"] == PC)
        if not self._allume(t.get("ip")):
            return "Le PC était déjà éteint."
        debut = self.sys.monotonic()                         # un allumage demandé juste avant, ou pendant les questions, la fait sauter
        raison = self._eteindre_si_libre(lambda: not self.hub.wol.voulu_depuis(PC, debut - DEMANDE_S))
        if self._rallume:
            return "PC éteint, puis rallumé : quelqu'un venait de le demander."
        return "PC éteint." if raison is None else "Le PC reste allumé : %s." % raison

    def _eteindre_si_libre(self, encore):
        """Éteint le PC s'il est libre deux fois de suite ; sinon rend la raison (None : l'ordre est parti)."""
        self.etape = "Le PC est-il libre ?"
        sv, wol, photos = self.hub.sauvegarde, self.hub.wol, self.hub.archive_photos
        for tour in (0, 1):
            if tour:
                self.sys.sleep(LIBRE_S)
            if self.hub.routines.suspendu():
                return "tout est suspendu"
            if sv.en_cours or sv.verif_en_cours or photos.en_cours:
                return "une sauvegarde est en cours"
            if not encore():
                return "quelqu'un l'a demandé allumé"
            etat, raison = wol.occupation(PC)
            if etat != "libre":
                self._laisse = raison
                return raison
        instant = self.sys.monotonic()
        if not encore():                                     # demandé pendant la dernière question
            return "quelqu'un l'a demandé allumé"
        wol.eteindre(PC, origine=("horaire",))
        ip = next(t for t in wol.targets() if t["id"] == PC).get("ip")
        fin = self.sys.monotonic() + RALLUMER_S
        while self._allume(ip) and self.sys.monotonic() < fin:
            self.sys.sleep(5)
        if wol.voulu_depuis(PC, instant):                    # demandé pendant l'ordre : le PC, encore allumé, n'a pas vu ce réveil
            self._rallume = True
            wol.wake(PC, nuit=True)
        return None

    # ------------------------------------------------------------------------------------- les routes (régler : preuve forte)
    def _extinction_possible(self):
        return bool(self.sys.exists(self.hub.wol.CLE))

    def status(self, reduit=False):
        """`reduit` : l'écran sans code n'a que les horaires. Le dernier résultat (« une session est ouverte ») dirait qui est là."""
        if reduit:
            r = self.reglages()
            return dict({q: {k: r[q][k] for k in ("actif", "heure", "jours")} for q in DEFAUTS}, reduit=True)
        r, e, now, off = self.reglages(), self.etat(), self.sys.now(), self.hub.routines.suspendu()
        out = {q: dict(r[q], prochaine=echeance(r[q]["heure"], r[q]["jours"], now, True) if r[q]["actif"] and not off else None,
                       dernier={"t": e[q]["t"], "ok": e[q]["ok"], "texte": e[q]["texte"]} if e[q]["t"] else None) for q in DEFAUTS}
        t = next(t for t in self.hub.wol.targets() if t["id"] == PC)
        return dict(out, pc=str(t.get("nom") or "PC")[:40], en_cours=self.en_cours, etape=self.etape, suspendu=off,
                    extinction_possible=self._extinction_possible(), sauvegarde_configuree=self.hub.sauvegarde.configuree(),
                    photos=self.hub.archive_photos.status())

    def agir(self, b, client=None):
        """POST /api/pc-auto."""
        a = champs(b, ACTIONS)
        self.debit.compter(client)
        if a == "photos_lancer":
            self.hub.archive_photos.lancer(True)
            return "Archive des photos lancée."
        blocs = {k: v for k, v in b.items() if k != "action"}
        if not blocs:
            raise ApiError(400, "Rien à régler.", "champ")
        r, faits = self.reglages(), []
        for nom, v in blocs.items():
            permis = {"actif", "garder"} if nom == "photos" else set(DEFAUTS[nom])
            if not isinstance(v, dict) or not v or set(v) - permis:
                raise ApiError(400, "Réglage « %s » invalide." % nom, nom)
            if nom == "photos":
                continue
            for k, x in v.items():
                if k in ("heure", "jours"):
                    r[nom][k] = lire_heure(x) if k == "heure" else lire_jours(x)
                elif isinstance(x, bool):
                    r[nom][k] = x
                else:
                    raise ApiError(400, "« %s » doit valoir vrai ou faux." % k, k)
            if v.get("actif") is True and nom == "sauvegarde" and not self.hub.sauvegarde.configuree():
                raise ApiError(409, "Allume d'abord la sauvegarde vers le PC (Réglages › Sauvegarde).", "sauvegarde")
            if (v.get("actif") is True and nom == "extinction" or v.get("reeteindre") is True) and not self._extinction_possible():
                raise ApiError(409, "Configure d'abord l'extinction à distance (Réseau, sur la carte du PC).", "non_configure")
            if set(v) & {"actif", "heure", "jours"}:
                faits.append(nom)
        if "photos" in blocs:
            self.hub.archive_photos.regler(blocs["photos"])
        if set(blocs) - {"photos"}:
            self.state.set(CLE, r)
        for nom in faits:                                    # l'heure déjà passée aujourd'hui ne se rattrape pas
            self._noter(nom, fait=int(self.sys.now()))
        return "Réglage enregistré."

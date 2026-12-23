"""Le PC, tout seul (1.0.71) : sauvegarde de la nuit, réveil et extinction à heure fixe. Vit sur le hub. Éteint au départ.

SAUVEGARDE DE LA NUIT. Pilote la sauvegarde qui existe (sauvegarde.py), n'en invente pas une autre :
  1. le PC répond ? sinon, réveil (Wake-on-LAN, l'adresse du PC enregistré doit être celle de la sauvegarde), 5 minutes au plus ;
  2. sauvegarde de la configuration, sa vérification, puis l'archive des photos si elle est allumée et en a une à envoyer ;
  3. rééteindre, seulement si TOUT est vrai : la case est cochée, c'est CETTE sauvegarde qui a réveillé le PC, personne n'a demandé un
     autre réveil depuis, plus rien n'est en cours, et le PC est « libre » deux fois à une minute d'écart (services.Wol.occupation).
Un échec : une alerte douce, et plus rien avant le lendemain.

EXTINCTION À HEURE FIXE : le même « libre » deux fois. L'extinction existante force la fermeture des programmes et ne vérifie rien : dans le
doute (session ouverte, même verrouillée ; mise à jour de Windows ; réponse inhabituelle), le PC reste allumé, et la page dit pourquoi.

VACANCES : ni réveil ni sauvegarde de la nuit, sauf si leur case le dit. Une seule tâche à la fois, dans un fil à part. Une heure dite se
rattrape 5 minutes au plus (routines.Garde). État gardé : la dernière échéance et le dernier résultat de chacune, une écriture par passage.
"""
import threading

from .core import ApiError
from .ecran_vivant import Debit, champs
from .horloge import JOURS, entier
from .routines import echeance, lire_heure, lire_jours

CLE, CLE_ETAT = "pc_auto", "pc_auto_etat"
PC = "pc"                                  # le PC de ydz.conf, celui des sauvegardes
REVEIL_S, RELANCES_S = 300, (60, 150)
SAUVEGARDE_S, SUITES_S = 2 * 3600, 3 * 3600
LIBRE_S = 60
DEFAUTS = {
    "sauvegarde": {"actif": False, "heure": "03:00", "jours": list(JOURS), "vacances": False, "reeteindre": False},
    "reveil": {"actif": False, "heure": "07:30", "jours": list(JOURS[:5]), "vacances": False},
    "extinction": {"actif": False, "heure": "23:30", "jours": list(JOURS)},
}
NOMS = {"sauvegarde": "Sauvegarde de la nuit", "reveil": "Réveil du PC", "extinction": "Extinction du PC"}
ACTIONS = {"regler": set(DEFAUTS) | {"photos"}, "photos_lancer": set()}


class Rate(Exception):
    """`dite` : la sauvegarde elle-même a déjà prévenu, une seconde alerte n'apprendrait rien."""

    def __init__(self, texte, dite=False):
        Exception.__init__(self, texte)
        self.dite = dite


class PcAuto:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.reel = type(self.sys).__name__ == "System"
        self.lock = threading.Lock()
        self.debit = Debit(self.sys.monotonic)
        self.en_cours, self.etape = None, None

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
            ok, texte, dite = False, "Erreur inattendue.", False
            try:
                ok, texte = True, fn()
            except Rate as ex:
                texte, dite = str(ex), ex.dite
            except ApiError as ex:
                texte = ex.message
            except Exception as ex:                          # noqa: BLE001
                print("ydzd : PC, %s : %r" % (quoi, ex), flush=True)
            finally:
                self.en_cours, self.etape = None, None
            self._noter(quoi, t=int(self.sys.now()), ok=ok, texte=texte)
            if not ok and not dite and quoi == "sauvegarde":              # douce : une information, une fois ; l'extinction manquée se lit dans la page
                self.hub.alerte("sauvegarde", "info", "Sauvegarde de la nuit : %s" % texte)
        if self.reel:
            threading.Thread(target=job, name="ydz-pc-" + quoi, daemon=True).start()
        else:
            job()

    def _reveil(self):
        """Un signal, sans attendre la réponse (un PC déjà allumé l'ignore) ; il compte aussi comme « quelqu'un veut ce PC allumé »."""
        try:
            self.hub.wol.wake(PC)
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
        rs = sv.reglages()
        if not sv.configuree(rs):
            raise Rate("la sauvegarde vers le PC n'est pas allumée (Réglages › Sauvegarde).")
        self.etape = "Le PC répond-il ?"
        ip, reveille, reveils = rs["hote"], False, None
        if not self._allume(ip):
            self.sys.sleep(12)                               # wol garde sa réponse 10 s : un second regard, pas la même réponse
        if not self._allume(ip):
            t = next(t for t in wol.targets() if t["id"] == PC)
            if t.get("ip") != ip:
                raise Rate("le PC des sauvegardes n'est pas celui que la tour sait réveiller.")
            self.etape = "Réveil du PC"
            t0, relances = self.sys.monotonic(), list(RELANCES_S)
            avant = wol.reveils
            wol.wake(PC)
            envoyes = 1

            def pret():
                nonlocal envoyes
                if relances and self.sys.monotonic() - t0 >= relances[0]:
                    relances.pop(0)
                    wol.wake(PC)
                    envoyes += 1
                return self._allume(ip) and self._partage(ip)
            if not self._attendre(pret, REVEIL_S):
                raise Rate("le PC ne s'est pas réveillé en %d minutes." % (REVEIL_S // 60))
            reveille, reveils = True, avant + envoyes
        self.etape = "Sauvegarde"
        debut = int(self.sys.now())
        if not sv.en_cours:                                  # « dès que le PC s'allume » a pu partir la première
            if sv.verif_en_cours and not self._attendre(lambda: not sv.verif_en_cours, SAUVEGARDE_S):
                raise Rate("une vérification n'en finit pas.")
            if not sv._place_retrouvee(rs):
                raise Rate("le disque du PC est plein.", dite=True)
            try:
                sv.lancer(manuel=False)
            except ApiError as ex:
                if ex.code != "sauvegarde_en_cours":
                    raise
        if not self._attendre(lambda: not sv.en_cours, SAUVEGARDE_S):
            raise Rate("la sauvegarde n'a pas fini à temps.")
        d = sv.derniere() or {}
        if not d.get("ok") or (d.get("t") or 0) < debut - 3600:
            raise Rate("la sauvegarde a échoué (%s)." % str(d.get("erreur") or "raison inconnue")[:150].rstrip(". "), dite=True)
        self.etape = "Vérification et photos"
        photos = self.hub.archive_photos

        def fini():
            photos.tick()
            return not (sv.en_cours or sv.verif_en_cours or photos.en_cours or photos.a_faire())
        calme = self._attendre(fini, SUITES_S)
        if not self.reglages()["sauvegarde"]["reeteindre"]:
            return "Sauvegarde faite."
        if not reveille:
            return "Sauvegarde faite. Le PC était déjà allumé : il le reste."
        if not calme:
            return "Sauvegarde faite. Le PC reste allumé : quelque chose était encore en cours."
        raison = self._eteindre_si_libre(lambda: wol.reveils == reveils)
        return "Sauvegarde faite, PC rééteint." if raison is None else "Sauvegarde faite. Le PC reste allumé : %s." % raison

    def _partage(self, ip):
        """Le partage de fichiers répond (port 445) : Windows a fini de démarrer."""
        return self.sys.tcp_ouvert(ip, 445, 0.5)

    def _extinction(self):
        t = next(t for t in self.hub.wol.targets() if t["id"] == PC)
        if not self._allume(t.get("ip")):
            return "Le PC était déjà éteint."
        raison = self._eteindre_si_libre(lambda: True)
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
            etat, raison = wol.occupation(PC)
            if etat != "libre":
                return raison
            if not encore():
                return "quelqu'un d'autre l'a réveillé entre-temps"
        wol.eteindre(PC)
        return None

    # ------------------------------------------------------------------------------------- les routes (régler : preuve forte)
    def _extinction_possible(self):
        return bool(self.sys.exists(self.hub.wol.CLE))

    def status(self):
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

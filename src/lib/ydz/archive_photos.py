"""Archive des photos du cadre vers le PC (1.0.71), À PART de la sauvegarde de la configuration. Éteinte au départ.

JAMAIS AU DÉTRIMENT DE LA CONFIGURATION. Elle ne part qu'après une sauvegarde de la configuration réussie (et sa vérification), avec ses
propres fichiers, son propre nom sur le PC, son propre « garder », ses propres erreurs. Elle n'écrit rien dans l'état de la sauvegarde.
Avant d'envoyer, elle exige sur le PC sa propre taille plus une marge, pour que la configuration y ait toujours sa place.

SEULEMENT SI LES PHOTOS ONT CHANGÉ depuis la dernière envoyée (empreinte de la liste des photos et des albums ; aucun fichier relu).

EN FLUX. Un tar est écrit directement dans l'entrée d'openssl (même méthode, même phrase que la sauvegarde) ; seul le fichier CHIFFRÉ
touche le disque de la tour, dans le dossier de travail, le temps de l'envoi. Sa taille est comparée sur le PC après l'envoi.

DES PHOTOS ILLISIBLES (disque qui fatigue, fichier abîmé) sont comptées et nommées ; l'archive part sans elles, la page et une information
le disent, et ce jour-là aucune archive n'est retirée du PC : une plus complète y est peut-être.

UN ÉCHEC attend la sauvegarde suivante : pas de nouvel essai en boucle. Un PC éteint n'est pas un échec. Pas de restauration en un clic : la
page dit où sont les archives et comment les ouvrir.
"""
import io
import os
import re
import subprocess
import tarfile
import threading
import time

from .core import ApiError
from .horloge import entier
from .sauvegarde import DOSSIER_PC, disque_plein, erreur_smb, lire_du, octets_fr
from .photos import ALBUMS, TYPES

CLE, CLE_ETAT = "photos_archive", "photos_archive_etat"
GARDER = (1, 2, 3, 5)
DEFAUT_GARDER = 2
FICHIER, AUTH = "photos.tar.enc", "smb-auth-photos"
MARGE_PC = 2 * 10 ** 9                     # place à laisser sur le PC en plus de l'archive…
MARGE_CONF = 5                             # … ou 5 sauvegardes de la configuration, si c'est plus
MARGE_TOUR = 10 ** 9
ENVOI_S, CHIFFRER_S = 7200, 3600
NOMS_MAX = 10                              # photos illisibles nommées dans la page
REVOIR_S = 600                             # PC éteint : on regarde à nouveau dans 10 minutes, sans le noter comme un échec


class Echec(Exception):
    pass


class ArchivePhotos:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.reel = type(self.sys).__name__ == "System"
        self.lock = threading.Lock()
        self.en_cours, self.etape = False, None
        self._vue = None                                     # la sauvegarde de la configuration déjà examinée
        self._revoir = None
        self.effacer_restes()

    def effacer_restes(self):
        d = self.hub.sauvegarde.dossier_tmp
        for f in (FICHIER, AUTH):
            try:
                os.remove(os.path.join(d, f))
            except OSError:
                pass

    def reglages(self):
        d = self.state.get(CLE)
        d = d if isinstance(d, dict) else {}
        return {"actif": d.get("actif") is True, "garder": d["garder"] if type(d.get("garder")) is int and d["garder"] in GARDER else DEFAUT_GARDER,
                "depuis": d["depuis"] if entier(d.get("depuis"), 0, 2 ** 40) else 0}

    def etat(self):
        d = self.state.get(CLE_ETAT)
        d = d if isinstance(d, dict) else {}

        def fiche(x):
            return {"t": x["t"], "fichier": str(x.get("fichier") or "")[:120], "taille": x["taille"] if entier(x.get("taille"), 0, 2 ** 50) else 0,
                    "nombre": x["nombre"] if entier(x.get("nombre"), 0, 10 ** 6) else 0,
                    "illisibles": x["illisibles"] if entier(x.get("illisibles"), 0, 10 ** 6) else 0,
                    "noms": [n[:60] for n in x["noms"][:NOMS_MAX] if isinstance(n, str)] if isinstance(x.get("noms"), list) else []} if isinstance(x, dict) and entier(x.get("t"), 0, 2 ** 40) else None
        e = d.get("erreur")
        return {"derniere": fiche(d.get("derniere")), "signature": d.get("signature") if isinstance(d.get("signature"), str) else None,
                "erreur": {"t": e["t"], "texte": str(e.get("texte") or "")[:300]} if isinstance(e, dict) and entier(e.get("t"), 0, 2 ** 40) else None,
                "pour": d["pour"] if entier(d.get("pour"), 0, 2 ** 40) else 0}

    # ------------------------------------------------------------------------------------- quand
    def _config_ok(self):
        t = (self.state.get("sauvegarde_etat") or {}).get("dernier_ok")
        return t if entier(t, 1, 2 ** 40) else 0

    def signature(self):
        """L'empreinte de la liste des photos et des albums ; None s'il n'y a pas de photo."""
        r = self.hub.photos._resume                          # resume() change aussi avec les réglages du cadre
        return r["version"] if r.get("nombre") and isinstance(r.get("version"), str) else None

    def a_faire(self):
        """Une sauvegarde de la configuration plus récente que la dernière examinée, et des photos qui ont changé."""
        r, t = self.reglages(), self._config_ok()
        if not r["actif"] or not t or t <= r["depuis"] or t == self._vue:
            return False
        s, e = self.signature(), self.etat()
        if s is None or s == e["signature"] or e["pour"] == t:
            if s is not None or self.hub.photos.index is not None:      # l'index des photos est peut-être encore en lecture
                self._vue = t
            return False
        return True

    def tick(self):
        """Boucle du hub (toutes les 2 s) ; aussi appelée par la sauvegarde nocturne. Ne lève jamais."""
        try:
            sv, mono = self.hub.sauvegarde, self.sys.monotonic()
            if self.en_cours or sv.en_cours or sv.verif_en_cours or self._revoir is not None and mono < self._revoir or not self.a_faire():
                return
            self._revoir = mono + REVOIR_S
            self.lancer(False)
        except ApiError:
            pass
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : archive des photos : %r" % ex, flush=True)

    def lancer(self, manuel=True):
        sv = self.hub.sauvegarde
        with self.lock:
            if self.en_cours:
                raise ApiError(409, "L'archive des photos est déjà en cours.", "en_cours")
            if sv.en_cours or sv.verif_en_cours:
                raise ApiError(409, "La sauvegarde de la configuration passe d'abord : attends sa fin.", "sauvegarde_en_cours")
            for outil in ("smbclient", "openssl"):
                if not self.sys.which(outil):
                    raise ApiError(409, "%s n'est pas installé sur la tour." % outil, outil)
            if manuel and self.signature() is None:
                raise ApiError(409, "Le cadre n'a pas de photo.", "sans_photo")
            self.en_cours, self.etape = True, "Préparation"
        if self.reel:
            threading.Thread(target=self._executer, args=(manuel,), name="ydz-photos-archive", daemon=True).start()
        else:
            self._executer(manuel)

    # ------------------------------------------------------------------------------------- l'archive
    def _executer(self, manuel):
        sv = self.hub.sauvegarde
        local, auth = os.path.join(sv.dossier_tmp, FICHIER), os.path.join(sv.dossier_tmp, AUTH)
        t0, pour, signature = int(self.sys.now()), self._config_ok(), self.signature()
        erreur, fiche = None, None
        try:
            r = sv.reglages()
            if not sv.pc_allume(r):
                if not manuel:
                    return                                   # pas un échec : revu dans 10 minutes
                raise Echec("Le PC est éteint.")
            fiche = self._faire(sv, r, local, auth, t0)
        except Echec as ex:
            erreur = str(ex)
        except ApiError as ex:
            erreur = ex.message
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : archive des photos : %r" % ex, flush=True)
            erreur = "Erreur inattendue."
        finally:
            for f in (local, auth):
                try:
                    os.remove(f)
                except OSError:
                    pass
            self.sys.remove(auth)
            self.en_cours, self.etape = False, None
        self._revoir = None
        e = self.etat()
        if erreur:
            self.state.set(CLE_ETAT, dict(e, erreur={"t": t0, "texte": erreur}, pour=pour))
            if not manuel:
                self.hub.alerte("sauvegarde", "info", "Archive des photos non envoyée (la sauvegarde de la configuration, elle, est faite) : %s" % erreur)
        else:
            self.state.set(CLE_ETAT, {"derniere": fiche, "signature": signature, "erreur": None, "pour": pour})
            self.hub.activite.auto("Archive des photos envoyée sur le PC (%s)" % octets_fr(fiche["taille"]), categorie="sauvegarde")
            if fiche["illisibles"]:
                self.hub.alerte("sauvegarde", "info", "Archive des photos envoyée, sauf %d photo%s illisible%s sur la tour (détail dans Routines › PC)."
                                % (fiche["illisibles"], "s" * (fiche["illisibles"] > 1), "s" * (fiche["illisibles"] > 1)))

    def _nom(self, t):
        return "ydz-photos-%s-%s.tar.enc" % (self.hub.node.name, time.strftime("%Y%m%d-%H%M%S", time.localtime(t)))

    def _smb(self, sv, r, auth, commande, delai):
        res = sv._smb(r, auth, commande, timeout=delai)
        sortie = res.out + "\n" + res.err
        if not res.ok or "NT_STATUS_" in sortie:
            raise Echec("Le disque du PC est plein." if disque_plein(sortie) else erreur_smb(sortie))
        return sortie

    def _faire(self, sv, r, local, auth, t0):
        p = self.hub.photos
        fd = p._ouvrir()
        if fd is None:
            raise Echec("Le cadre n'a pas de photo.")
        try:
            p._pret()
            with p.lock:
                index, albums = {k: dict(v) for k, v in (p.index or {}).items()}, p._corps_albums()
            total = sum(v["o"] for v in index.values()) + 2048 * (len(index) + 2)
            if not index:
                raise Echec("Le cadre n'a pas de photo.")
            if not sv._mac_pc_ok(r):
                raise Echec("L'adresse du PC répond avec une autre carte réseau que prévu.")
            sv._dossier()
            st = os.statvfs(sv.dossier_tmp)
            if st.f_bavail * st.f_frsize < total + MARGE_TOUR:
                raise Echec("Pas assez de place sur la tour pour préparer l'archive (%s, plus une marge)." % octets_fr(total))
            self.sys.write(auth, "username = %s\npassword = %s\n" % (r["utilisateur"], r["mot_de_passe"]), mode=0o600)
            conf = ((self.state.get("sauvegarde_etat") or {}).get("derniere") or {}).get("taille")
            besoin = total + max(MARGE_PC, MARGE_CONF * conf if entier(conf, 0, 2 ** 50) else 0)
            libre = lire_du(self._smb(sv, r, auth, "du", 60))
            if libre is None or libre < besoin:
                raise Echec("La place libre sur le PC ne se lit pas." if libre is None else
                            "Pas assez de place sur le PC : il faut %s de libre, il reste %s." % (octets_fr(besoin), octets_fr(libre)))
            self.etape = "Chiffrement"
            nombre, illisibles = self._chiffrer(fd, index, albums, local, r["phrase"])
        finally:
            os.close(fd)
        taille, nom = os.path.getsize(local), self._nom(t0)
        self.etape = "Envoi vers le PC"
        try:
            self._smb(sv, r, auth, 'put "%s" "%s"' % (local, nom), ENVOI_S)
            if self._lister(sv, r, auth).get(nom) != taille:
                raise Echec("Le fichier arrivé sur le PC n'a pas la bonne taille.")
        except Echec:
            try:                                             # le morceau de CET envoi, jamais une autre archive
                sv._smb(r, auth, 'del "%s"' % nom, timeout=120)
            except Exception:                                # noqa: BLE001
                pass
            raise
        self.etape = "Ménage sur le PC"
        try:
            trop = sorted(n for n in self._lister(sv, r, auth) if n != nom)
            garder = self.reglages()["garder"] - 1
            trop = trop[:-garder] if garder else trop
            if trop and not illisibles:
                self._smb(sv, r, auth, "; ".join('del "%s"' % n for n in trop), 120)
        except Exception:                                    # noqa: BLE001
            pass                                             # le ménage raté n'annule pas une archive arrivée
        return {"t": t0, "fichier": nom, "taille": taille, "nombre": nombre, "illisibles": len(illisibles), "noms": illisibles[:NOMS_MAX]}

    def _lister(self, sv, r, auth):
        """{nom: taille} des archives de photos de cette tour sur le PC."""
        prefixe = "ydz-photos-%s-" % self.hub.node.name
        texte = self._smb(sv, r, auth, "ls %s*.tar.enc" % prefixe, 120)
        return {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s*(%s\d{8}-\d{6}\.tar\.enc)\s+[A-Za-z]*\s+(\d+)\s" % re.escape(prefixe), texte, re.M)}

    def _chiffrer(self, fd, index, albums, dest, phrase):
        """tar -> openssl -> fichier chiffré. Rend le nombre de photos et les noms de celles qui n'ont pas pu être lues."""
        os.close(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
        p = self.sys.processus(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt", "-out", dest, "-pass", "env:YDZ_PHRASE"],
                               env={"YDZ_PHRASE": phrase}, entree=True)
        garde = threading.Timer(CHIFFRER_S, p.kill)          # un disque bloqué ne garde pas ce fil pour toujours
        garde.daemon = True
        garde.start()
        n, illisibles = 0, []
        try:
            with tarfile.open(fileobj=p.stdin, mode="w|", format=tarfile.PAX_FORMAT) as tar:
                def ajouter(nom, octets, t):
                    ti = tarfile.TarInfo(nom)
                    ti.size, ti.mtime, ti.mode = len(octets), t, 0o600
                    tar.addfile(ti, io.BytesIO(octets))
                ajouter("photos/" + ALBUMS, albums, int(self.sys.now()))
                for k, v in sorted(index.items(), key=lambda x: (x[1]["t"], x[0])):
                    ext = TYPES[v["type"]][0]
                    try:
                        octets = self.hub.photos._lire_fichier(fd, "%s.%s" % (k, ext), attendu=v["o"])
                    except Exception:                        # noqa: BLE001
                        if k in (self.hub.photos.index or {}):      # sinon Justin vient de la retirer : rien ne manque
                            illisibles.append("%s_%s.%s" % (v["d"], k[:8], ext))
                        continue
                    ajouter("photos/%s_%s.%s" % (v["d"], k, ext), octets, v["t"])
                    n += 1
            p.stdin.close()
            rc = p.wait(timeout=120)
        except (OSError, ValueError, tarfile.TarError, subprocess.TimeoutExpired):
            rc = -1
        finally:
            garde.cancel()
            if p.poll() is None:
                p.kill()
                p.wait()
        if rc != 0 or not os.path.exists(dest):
            raise Echec("Le chiffrement de l'archive a échoué (disque de la tour plein ?).")
        if not n:
            raise Echec("Aucune photo n'a pu être lue.")
        return n, illisibles

    # ------------------------------------------------------------------------------------- pour l'interface
    def regler(self, b):
        r = self.reglages()
        if "actif" in b:
            if not isinstance(b["actif"], bool):
                raise ApiError(400, "« actif » doit valoir vrai ou faux.", "actif")
            if b["actif"] and not r["actif"]:
                if not self.hub.sauvegarde.configuree():
                    raise ApiError(409, "Allume d'abord la sauvegarde vers le PC (Réglages › Sauvegarde).", "sauvegarde")
                r["depuis"] = int(self.sys.now())            # la première part après la prochaine sauvegarde de la configuration
            r["actif"] = b["actif"]
        if "garder" in b:
            if type(b["garder"]) is not int or b["garder"] not in GARDER:
                raise ApiError(400, "Archives gardées : %s." % ", ".join(map(str, GARDER)), "garder")
            r["garder"] = b["garder"]
        self.state.set(CLE, r)

    def status(self):
        r, e, p = self.reglages(), self.etat(), self.hub.photos.resume()
        s = self.signature()
        return {"actif": r["actif"], "garder": r["garder"], "choix": list(GARDER), "en_cours": self.en_cours, "etape": self.etape, "derniere": e["derniere"],
                "erreur": e["erreur"], "nombre": p.get("nombre") or 0, "a_jour": s is not None and s == e["signature"], "dossier": DOSSIER_PC,
                "ouvrir": "openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in ARCHIVE.tar.enc -out photos.tar  puis  tar -xf photos.tar"}

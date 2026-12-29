"""Le labo d'un coup d'œil (1.0.73) : tous les Pi côte à côte, le Pi dont le Wi-Fi décroche, et la carte de la maison en pièces.

AUCUNE REQUÊTE DE PLUS. Tout vient de ce que le hub sait déjà : l'état que chaque Pi lui donne toutes les 2 s (Hub.nodes), les appareils vus
sur le réseau (voisins.py), le PC (maison.py).

  LesPi       la comparaison (GET /api/labo) : une ligne par Pi, le plus abîmé d'abord ;
  Decroche    compte les pertes de contact d'un Pi. 4 en une heure : une alerte douce, une par jour et par Pi au plus (type « wifi_noeud »,
              décoché au départ : tant qu'il l'est, rien n'est envoyé ni écrit). Ne comptent pas : un Pi qui a redémarré, et une coupure qui
              touche plusieurs Pi à la fois (c'est alors le réseau de la tour, pas ce Pi) ;
  Pieces      des pièces (12 au plus) et ce que Justin y range, par référence : « pi:<nom> », « pc:<id> », « mac:<adresse> ». L'état de
              chaque appareil est relu à l'affichage. Ni plan, ni position.
"""
import re
import secrets
import threading

from . import config
from .core import ApiError
from .ecran_vivant import Debit, champs, nettoyer_texte
from .horloge import RE_ID
from .voisins import RE_MAC

RANG = {"crit": 0, "hors_ligne": 1, "warn": 2, "ok": 4}


def nombre(v, lo, hi):
    """Un nombre venu d'un autre Pi, borné ; None sinon."""
    return v if type(v) in (int, float) and lo <= v <= hi else None


def comparer(hub):
    """Une ligne par Pi connu, ce qui cloche en premier. Tout est relu champ par champ : un pair peut mentir."""
    ici = config.version()
    l = []
    for n in hub.nodes(hub.node.status()):
        if not n.get("connu"):
            continue
        ligne = bool(n.get("en_ligne"))
        ram = n.get("ram") if isinstance(n.get("ram"), dict) else {}
        apps = [a for a in n.get("apps") or [] if isinstance(a, dict)]
        res = n.get("reseau") if isinstance(n.get("reseau"), dict) else {}
        iface = res.get("iface") if isinstance(res.get("iface"), str) else ""
        v = n.get("version") if isinstance(n.get("version"), str) and re.fullmatch(r"[0-9.]{1,15}", n["version"]) else None
        alertes = [str(a)[:160] for a in n.get("alertes") or [] if isinstance(a, str)][:8] if ligne else []
        if not ligne:
            alertes = ["Ne répond plus."]
        if n.get("cle_invalide"):
            alertes.append("Ne prouve pas qu'il a la clé de la tour.")
        if n.get("horloge_ecart"):
            alertes.append("Son horloge est décalée.")
        retard = bool(v) and config.vercmp(v, ici) < 0
        etat = "hors_ligne" if not ligne else n.get("etat") if n.get("etat") in ("crit", "warn", "ok") else "warn"
        if etat == "ok" and alertes:
            etat = "warn"
        l.append({"nom": n["nom"], "affiche": str(n.get("nom_affiche") or n["nom"])[:40], "hub": n["nom"] == hub.node.name, "etat": etat, "en_ligne": ligne,
                  "vu_s": nombre(n.get("vu_il_y_a"), 0, 10 ** 9), "temp": nombre(n.get("temp"), -40, 150) if ligne else None,
                  "cpu": nombre(n.get("cpu"), 0, 100) if ligne else None, "ram": nombre(ram.get("pct"), 0, 100) if ligne else None,
                  "ram_total": nombre(ram.get("total"), 0, 2 ** 50), "disque": nombre(n.get("disk"), 0, 100) if ligne else None, "version": v, "retard": retard,
                  "lien": ("wifi" if re.match(r"wl", iface) else "cable" if re.match(r"e(th|n)", iface) else None) if ligne else None,
                  "uptime": nombre(n.get("uptime"), 0, 10 ** 10) if ligne else None, "apps": len(apps),
                  "apps_actives": sum(a.get("etat") in ("actif", "partiel") for a in apps) if ligne else None, "alertes": alertes})
    l.sort(key=lambda x: (RANG[x["etat"]] + (1 if x["etat"] == "ok" and not x["retard"] else 0), -(x["temp"] or 0), x["affiche"]))
    return {"pis": l, "version": ici}


# ===================================================================================================== un Pi qui décroche
PERTES, FENETRE_S = 4, 3600
ENSEMBLE_S = 12                            # deux Pi perdus à moins de 12 s d'écart : le réseau de la tour, pas l'un d'eux
JOUR_S = 86400
CLE_WIFI = "wifi_noeuds"


class Decroche:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.vus = {}                      # nom -> {"ligne": bool, "uptime", "pertes": [monotone], "en_cours": monotone de la perte à juger}

    def observer(self, noeuds):
        """Boucle du hub. Ne compte qu'en mémoire ; n'écrit que l'heure d'une alerte envoyée. Ne lève jamais."""
        try:
            mono = self.sys.monotonic()
            for n in noeuds:
                if n.get("nom") == self.hub.node.name or not n.get("connu") or not n.get("verifie"):
                    continue
                ligne, up = bool(n.get("en_ligne")), nombre(n.get("uptime"), 0, 10 ** 10)
                v = self.vus.setdefault(n["nom"], {"ligne": ligne, "uptime": up, "pertes": [], "en_cours": None})
                if v["ligne"] and not ligne:
                    v["en_cours"] = mono
                elif not v["ligne"] and ligne:
                    if v["en_cours"] is not None:
                        ensemble = any(abs(t - v["en_cours"]) < ENSEMBLE_S for nom, x in self.vus.items() if nom != n["nom"]
                                       for t in x["pertes"] + ([x["en_cours"]] if x["en_cours"] is not None else []) + x.get("ecartees", []))
                        redemarre = up is None or v["uptime"] is None or up < v["uptime"]
                        cible = "ecartees" if ensemble or redemarre else "pertes"
                        v[cible] = [t for t in v.get(cible, []) if mono - t < FENETRE_S][-50:] + [v["en_cours"]]
                        v["en_cours"] = None
                        self._juger(n["nom"], v, mono, n)
                v["ligne"] = ligne
                if ligne:
                    v["uptime"] = up
            if len(self.vus) > 64:
                self.vus = {k: v for k, v in self.vus.items() if any(n.get("nom") == k for n in noeuds)}
        except Exception as ex:                              # noqa: BLE001
            print("ydzd : pertes de contact : %r" % ex, flush=True)

    def _juger(self, nom, v, mono, n):
        v["pertes"] = [t for t in v["pertes"] if mono - t < FENETRE_S]
        if len(v["pertes"]) < PERTES or self.hub.notifs.reglages()["types"].get("wifi_noeud") is not True:
            return
        d, now = self.state.get(CLE_WIFI), int(self.sys.now())
        d = {k: t for k, t in (d.items() if isinstance(d, dict) else ()) if type(t) is int and 0 <= now - t < JOUR_S}
        if nom in d:
            return
        d[nom] = now
        self.state.set(CLE_WIFI, d)                          # noté AVANT l'envoi : jamais deux dans la journée
        i = (n.get("reseau") or {}).get("iface") if isinstance(n.get("reseau"), dict) else None
        cause = "vérifie son câble réseau" if isinstance(i, str) and i.startswith(("eth", "en")) else "son Wi-Fi est peut-être instable (trop loin de la box, ou gêné)"
        self.hub.alerte("wifi_noeud", "info", "%s a perdu le contact %d fois en une heure : %s." % (self.hub.aff(nom), len(v["pertes"]), cause),
                        cle_limite=("wifi_noeud", nom, now // JOUR_S))

    def pertes(self, nom):
        mono = self.sys.monotonic()
        return sum(mono - t < FENETRE_S for t in (self.vus.get(nom) or {}).get("pertes", []))


# ===================================================================================================== la carte de la maison
CLE_PIECES = "pieces"
PIECES_MAX, PAR_PIECE, NOM_MAX = 12, 20, 24
ICONES = ("house", "tv", "chef-hat", "moon", "droplets", "laptop", "gamepad-2", "washing-machine", "wrench", "leaf", "door-open", "book-open")
RE_REF = re.compile(r"pi:[a-z0-9-]{1,32}|pc:[a-z0-9]{1,40}|mac:(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
ACTIONS = {"piece": {"id", "nom", "icone"}, "piece_supprimer": {"id"}, "ordre": {"ids"}, "ranger": {"ref", "piece"}}


class Pieces:
    def __init__(self, hub):
        self.hub, self.sys, self.state = hub, hub.sys, hub.node.state
        self.lock = threading.RLock()
        self.debit = Debit(self.sys.monotonic, maxi=60)

    def liste(self):
        d = self.state.get(CLE_PIECES)
        out, vues = [], set()
        for x in (d.get("liste") if isinstance(d, dict) and isinstance(d.get("liste"), list) else [])[:PIECES_MAX]:
            try:
                if not RE_ID.fullmatch(x["id"]) or any(y["id"] == x["id"] for y in out):
                    continue
                refs = [r for r in x["refs"] if isinstance(r, str) and RE_REF.fullmatch(r) and r not in vues][:PAR_PIECE]
                vues.update(refs)
                out.append({"id": x["id"], "nom": nettoyer_texte(x["nom"], NOM_MAX, "nom"), "icone": x.get("icone") if x.get("icone") in ICONES else "house", "refs": refs})
            except (KeyError, TypeError, ApiError):
                continue
        return out

    def appareils(self):
        """{référence: {nom, genre, etat}} de ce que la tour connaît : ses Pi, les PC à réveiller, les appareils RECONNUS du réseau."""
        h, out = self.hub, {}
        ips, macs = set(), set()
        for n in h.nodes(h.node.status()):
            if n.get("connu") and RE_REF.fullmatch("pi:" + str(n["nom"])):
                out["pi:" + n["nom"]] = {"nom": str(n.get("nom_affiche") or n["nom"])[:40], "genre": "pi", "etat": "la" if n.get("en_ligne") else "absent"}
                ips.add(n.get("ip"))
                macs.add(str(n.get("mac") or "").lower())
        voisins = h.voisins.liste()
        par_mac = {v["mac"]: v for v in voisins}
        for t in h.wol.targets():
            mac, vu = str(t.get("mac") or "").lower().replace("-", ":"), None
            vu = par_mac.get(mac)
            pc = h.maison.pc if t["id"] == "pc" and isinstance(h.maison.pc, dict) else {}      # relevé chaque minute par maison.py
            la = pc.get("en_ligne") if isinstance(pc.get("en_ligne"), bool) else vu["en_ligne"] if vu else None
            if RE_REF.fullmatch("pc:" + str(t["id"])):
                out["pc:" + t["id"]] = {"nom": str(t.get("nom") or "PC")[:40], "genre": "pc", "etat": "la" if la else "absent" if la is False else "inconnu"}
                macs.add(mac)
        for v in voisins:
            if v["connu"] and not v["moi"] and v["mac"] not in macs and v["ip"] not in ips and RE_MAC.fullmatch(v["mac"]):
                out["mac:" + v["mac"]] = {"nom": v["nom"] or "Appareil sans nom", "genre": "appareil", "etat": "la" if v["en_ligne"] else "absent"}
        return out

    def status(self):
        a = self.appareils()
        l = self.liste()
        ranges = {r for p in l for r in p["refs"]}
        return {"pieces": [{"id": p["id"], "nom": p["nom"], "icone": p["icone"],
                            "appareils": [dict(a.get(r) or {"nom": "Appareil oublié", "genre": "appareil", "etat": "inconnu"}, ref=r) for r in p["refs"]]} for p in l],
                "a_ranger": [dict(x, ref=r) for r, x in a.items() if r not in ranges], "icones": list(ICONES),
                "bornes": {"pieces": PIECES_MAX, "par_piece": PAR_PIECE, "nom": NOM_MAX}, "maj": (self.hub.voisins.res or {}).get("maj")}

    def agir(self, b, client=None):
        """POST /api/pieces."""
        a = champs(b, ACTIONS)
        with self.lock:
            self.debit.compter(client)
            l = self.liste()
            if a == "piece":
                p = self._piece(l, b["id"]) if "id" in b else None
                if p is None and len(l) >= PIECES_MAX:
                    raise ApiError(409, "Déjà %d pièces : supprimes-en une d'abord." % PIECES_MAX, "plein")
                nom = nettoyer_texte(b.get("nom"), NOM_MAX, "nom") if p is None or "nom" in b else p["nom"]
                icone = b.get("icone", p["icone"] if p else "house")
                if not isinstance(icone, str) or icone not in ICONES:
                    raise ApiError(400, "Icône : %s." % ", ".join(ICONES), "icone")
                if any(x is not p and x["nom"].casefold() == nom.casefold() for x in l):
                    raise ApiError(409, "Une pièce porte déjà ce nom.", "nom_pris")
                if p is None:
                    i = secrets.token_hex(4)
                    while any(x["id"] == i for x in l):
                        i = secrets.token_hex(4)
                    p = {"id": i, "refs": []}
                    l.append(p)
                p.update(nom=nom, icone=icone)
            elif a == "piece_supprimer":
                l.remove(self._piece(l, b.get("id")))
            elif a == "ordre":
                ids = b.get("ids")
                if not isinstance(ids, list) or any(not isinstance(x, str) for x in ids) or sorted(ids) != sorted(p["id"] for p in l):
                    raise ApiError(400, "« ids » : toutes les pièces, dans leur nouvel ordre.", "ids")
                l.sort(key=lambda p: ids.index(p["id"]))
            else:
                self._ranger(l, b.get("ref"), b.get("piece"))
            self.state.set(CLE_PIECES, {"liste": l})
        return self.status()

    @staticmethod
    def _piece(l, i):
        p = next((x for x in l if isinstance(i, str) and x["id"] == i), None)
        if p is None:
            raise ApiError(404, "Cette pièce n'existe plus.", "inconnu_id")
        return p

    def _ranger(self, l, ref, piece):
        """`piece` null : l'appareil redevient « à ranger ». Un appareil est dans une seule pièce."""
        if not isinstance(ref, str) or not RE_REF.fullmatch(ref):
            raise ApiError(400, "Appareil invalide.", "ref")
        p = self._piece(l, piece) if piece is not None else None
        if p is not None:
            if ref not in self.appareils():
                raise ApiError(404, "La tour ne connaît pas cet appareil.", "ref")
            if ref not in p["refs"] and len(p["refs"]) >= PAR_PIECE:
                raise ApiError(409, "%d appareils au plus par pièce." % PAR_PIECE, "plein")
        for x in l:
            if x is not p and ref in x["refs"]:
                x["refs"].remove(ref)
        if p is not None and ref not in p["refs"]:
            p["refs"].append(ref)

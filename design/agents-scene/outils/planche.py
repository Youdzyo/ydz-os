#!/usr/bin/env python3
"""Étape 2 — planche d'animation des personnages.

À partir des vues détourées (decoupe.py), fabrique pour chaque personnage 9 images :
  face : arrêt, pas gauche, pas droit · dos : arrêt, pas gauche, pas droit · profil (vers la droite) : arrêt, foulée A, foulée B
Les pas sont obtenus sans redessiner le personnage : on ne déplace que ses jambes (les 20 derniers pixels),
le haut du corps reste tel que Justin l'a dessiné. Le profil gauche est le miroir du profil droit (fait par le moteur).

Sortie : agents.png (planche), agents.json (géométrie) et, avec --controle, une planche de contrôle.
"""
import sys, os, json
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

CW, CH = 120, 164          # cellule
AX, GY = 60, 154           # ancrage dans la cellule : centre des pieds, ligne du sol
COLS = 18                  # 2 personnages par rangée
HANCHE = 20                # hauteur des jambes (px) pour un pantalon
JUPES = {4: 23, 5: 23, 6: 23, 7: 23, 13: 23, 21: 23}
PROFIL = {11: 3}           # personnages dont on préfère la 2e vue de profil
DEMI_JAMBES = 27           # demi-largeur de la zone des jambes autour du centre des pieds
LEVER, POSER = 4, 3        # pas de face/dos : jambe arrière levée de 4 px, jambe avant descendue de 3 px
FOULEE = 8                 # profil : avance du pied (px)
NOMS = ["Sac à dos rouge", "Sweat noir", "Blond", "Bleu nuit", "Cheveux longs", "Chemisier blanc", "Rose",
        "Queue de cheval", "Cheveux blancs", "Casquette noire", "Sweat vert", "Costume et lunettes",
        "Casquette rouge", "Rousse", "Capuche noire", "Casque audio", "Masque noir", "Cheveux verts",
        "Veste rouge", "Pull crème", "Chapeau", "Bonnet chat", "Veste violette", "Blanc et noir"]


def charger(dossier):
    meta = json.load(open(os.path.join(dossier, "vues.json")))
    vues = {}
    for v in meta["vues"]:
        v["img"] = np.asarray(Image.open(os.path.join(dossier, v["nom"] + ".png")).convert("RGBA"))
        vues[(v["perso"], v["vue"])] = v
    return vues


def poser(cell, img, dx, dy):
    """Colle img (RVBA) dans cell à (dx, dy) en respectant la transparence (alpha binaire)."""
    h, w = img.shape[:2]
    x0, y0 = max(0, dx), max(0, dy)
    x1, y1 = min(cell.shape[1], dx + w), min(cell.shape[0], dy + h)
    if x1 <= x0 or y1 <= y0:
        return
    src = img[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    m = src[..., 3] > 0
    cell[y0:y1, x0:x1][m] = src[m]


def decouper(v, hanche):
    """Sépare la vue en (corps, jambes) ; renvoie aussi les bornes de la zone des jambes."""
    img = v["img"]
    g, cx = v["sol"], int(round(v["cx"]))
    y0 = g - hanche + 1
    xa, xb = max(0, cx - DEMI_JAMBES), min(img.shape[1], cx + DEMI_JAMBES + (8 if v["vue"] >= 2 else 0))
    jambes = np.zeros_like(img)
    jambes[y0:g + 1, xa:xb] = img[y0:g + 1, xa:xb]
    corps = img.copy()
    corps[y0:g + 1, xa:xb] = 0
    return corps, jambes, (xa, xb, y0, g, cx)


def cellule():
    return np.zeros((CH, CW, 4), np.uint8)


def arret(v):
    c = cellule()
    poser(c, v["img"], AX - int(round(v["cx"])), GY - v["sol"])
    return c


def pas(v, hanche, avant):
    """Face ou dos. avant = -1 : la jambe de gauche (à l'écran) avance ; +1 : celle de droite."""
    corps, jambes, (xa, xb, y0, g, cx) = decouper(v, hanche)
    ox, oy = AX - cx, GY - g
    c = cellule()
    for cote in (-1, 1):
        bande = np.zeros_like(jambes)
        if cote < 0:
            bande[:, xa:cx] = jambes[:, xa:cx]
        else:
            bande[:, cx:xb] = jambes[:, cx:xb]
        if cote == avant:                       # jambe d'appui, vers nous : plus basse, la cuisse s'allonge
            for k in range(POSER):
                ligne = np.zeros_like(bande)
                ligne[y0] = bande[y0]
                poser(c, ligne, ox, oy + k)
            poser(c, bande, ox, oy + POSER)
        else:                                   # jambe arrière : levée, son haut passe derrière le bassin
            poser(c, bande, ox, oy - LEVER)
    poser(c, corps, ox, oy)
    return c


def nettoyer_jambes(c, y_haut):
    """Après déplacement des jambes : retire les filets de 1-2 px, bouche les crans et referme le contour noir."""
    zone = np.zeros(c.shape[:2], bool)
    zone[y_haut:] = True
    a = c[..., 3] > 0
    propre = ndi.binary_closing(ndi.binary_opening(a, np.ones((3, 3), bool)), np.ones((3, 3), bool))
    propre = np.where(zone, propre, a)
    ajout = propre & ~a
    c[ajout] = (7, 6, 9, 255)
    c[~propre] = 0
    # contour : tout pixel clair à moins de 2 px du vide, dans la zone des jambes, redevient du trait
    dist = ndi.distance_transform_cdt(propre, metric="chessboard")
    clair = c[..., :3].astype(np.int32).sum(2) > 60
    c[zone & propre & (dist <= 2) & clair] = (7, 6, 9, 255)
    return c


def foulee(v, hanche, sens):
    """Profil (regard à droite). sens = +1 : la jambe proche avance ; -1 : elle recule."""
    corps, jambes, (xa, xb, y0, g, cx) = decouper(v, hanche)
    ox, oy = AX - cx, GY - g
    c = cellule()
    nb = (g - y0 + 1 + 3) // 4
    loin = jambes.copy()
    loin[..., :3] = (loin[..., :3].astype(np.float32) * 0.66).astype(np.uint8)

    def balancer(src, direction, lever):
        # par bandes de 4 px (la taille d'un « pixel » du dessin) : le haut de la cuisse reste sous le bassin,
        # le genou suit de 4 px, la cheville et la chaussure partent d'un bloc de 8 px. Le pied arrière se lève de 4 px.
        for k in range(nb):
            ya, yb = y0 + 4 * k, min(g + 1, y0 + 4 * k + 4)
            bande = np.zeros_like(src)
            bande[ya:yb] = src[ya:yb]
            dec = 0 if k == 0 else 4 if k == 1 else 8
            poser(c, bande, ox + direction * dec, oy - (lever if k >= 1 else 0))

    balancer(loin, -sens, 4 if sens > 0 else 0)       # jambe éloignée, plus sombre, d'abord
    balancer(jambes, sens, 4 if sens < 0 else 0)      # jambe proche par-dessus
    nettoyer_jambes(c, oy + y0 - 4)
    poser(c, corps, ox, oy)
    return c


def construire(dossier):
    vues = charger(dossier)
    n = 24
    lignes = (n * 9 + COLS - 1) // COLS
    planche = np.zeros((lignes * CH, COLS * CW, 4), np.uint8)
    infos = []
    for p in range(n):
        h = JUPES.get(p, HANCHE)
        face, dos, prof = vues[(p, 0)], vues[(p, 1)], vues[(p, PROFIL.get(p, 2))]
        images = [arret(face), pas(face, h, -1), pas(face, h, 1),
                  arret(dos), pas(dos, h, -1), pas(dos, h, 1),
                  arret(prof), foulee(prof, h, 1), foulee(prof, h, -1)]
        for k, im in enumerate(images):
            i = p * 9 + k
            y, x = (i // COLS) * CH, (i % COLS) * CW
            planche[y:y + CH, x:x + CW] = im
        infos.append({"nom": NOMS[p], "hanche": h,
                      "h": [int(v["sol"] - v["haut"] + 1) for v in (face, dos, prof)],
                      "g": [int(round(v["cx"])) - int(v["gauche"]) for v in (face, dos, prof)],
                      "d": [int(v["droite"]) - int(round(v["cx"])) for v in (face, dos, prof)]})
    return planche, infos


if __name__ == "__main__":
    dossier, dest = sys.argv[1], sys.argv[2]
    planche, infos = construire(dossier)
    os.makedirs(dest, exist_ok=True)
    Image.fromarray(planche, "RGBA").save(os.path.join(dest, "agents.png"), optimize=True)
    json.dump({"cw": CW, "ch": CH, "ax": AX, "gy": GY, "cols": COLS, "n": len(infos), "images": 9, "persos": infos},
              open(os.path.join(dest, "agents.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    print("planche", planche.shape[1], "x", planche.shape[0],
          "| demi-largeur max g/d :", max(max(i["g"]) for i in infos), max(max(i["d"]) for i in infos),
          "| hauteur max :", max(max(i["h"]) for i in infos))

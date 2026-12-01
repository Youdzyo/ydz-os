#!/usr/bin/env python3
"""Étape 1 — détourage des 24 personnages.

Source : la planche de Justin sur fond dégradé (pixels d'origine intacts) ; la version sur fond noir est la même
planche, alignée au pixel près, dont le fond a été effacé (ce qui a aussi rongé le contour et laissé un halo).
Principe : chaque personnage est cerné d'un trait noir fermé (somme RVB <= 34), plus sombre que n'importe quel
point du fond. On inonde depuis le bord de l'image à travers tout ce qui n'est pas du trait : ce que le trait
protège, c'est le personnage, trait compris. Aucune retouche des pixels intérieurs.

Sortie : un dossier de PNG RVBA (un par vue) + vues.json (boîtes, ancrage au sol, regroupement par personnage).
"""
import sys, os, json
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

SEUIL_TRAIT = 34          # somme RVB maximale du trait de contour
BOUCHAGE = 2              # trous du trait bouchés jusqu'à 4 px de large
K3 = np.ones((3, 3), bool)
C4 = ndi.generate_binary_structure(2, 1)
MOTIF = (4, 3, 3, 4)      # par rangée : nombre de vues de chacun des 4 personnages (face, dos, profil[, profil 2])
NOIR_TRAIT = (7, 6, 9)


def detourer(rgb):
    somme = rgb.astype(np.int32).sum(2)
    trait = somme <= SEUIL_TRAIT
    passable = ~trait
    p = passable
    for _ in range(BOUCHAGE):
        p = ndi.binary_erosion(p, K3, border_value=1)
    etiq, _ = ndi.label(p, C4)
    bord = np.unique(np.concatenate([etiq[0], etiq[-1], etiq[:, 0], etiq[:, -1]]))
    dehors = np.isin(etiq, bord[bord > 0])
    for _ in range(BOUCHAGE):
        dehors = ndi.binary_dilation(dehors, K3) & passable
    dedans = ~dehors
    # petites entailles laissées aux endroits bouchés, puis aspérités d'un ou deux pixels
    dedans = ndi.binary_closing(dedans, K3)
    dedans = ndi.binary_opening(dedans, K3)
    etiq, n = ndi.label(dedans, C4)
    aires = ndi.sum(dedans, etiq, range(1, n + 1))
    dedans = np.isin(etiq, 1 + np.flatnonzero(aires > 1500))
    dedans = ndi.binary_fill_holes(dedans)
    return dedans, somme


def lisser_bord(m):
    """Retire les pixels isolés qui dépassent et comble les crans d'un pixel (vote majoritaire 3x3 sur le bord)."""
    for _ in range(2):
        v = ndi.uniform_filter(m.astype(np.float32), 3)
        m = np.where(v > 0.56, True, np.where(v < 0.34, False, m))
    return ndi.binary_fill_holes(m)


def main(src, dest):
    os.makedirs(dest, exist_ok=True)
    rgb = np.asarray(Image.open(src).convert("RGB"))
    masque, somme = detourer(rgb)
    etiq, n = ndi.label(masque, C4)
    objs = ndi.find_objects(etiq)
    boites = []
    for i, sl in enumerate(objs, 1):
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        boites.append((i, x0, y0, x1, y1))
    assert len(boites) == 84, "attendu 84 vues, trouvé %d" % len(boites)
    # rangées : tri par centre vertical, 14 vues par rangée ; puis de gauche à droite
    boites.sort(key=lambda b: (b[2] + b[4]) / 2)
    rangees = [sorted(boites[r * 14:(r + 1) * 14], key=lambda b: b[1]) for r in range(6)]
    vues = []
    for r, rg in enumerate(rangees):
        k = 0
        for c, nb in enumerate(MOTIF):
            for v in range(nb):
                i, x0, y0, x1, y1 = rg[k]; k += 1
                marge = 2
                X0, Y0, X1, Y1 = x0 - marge, y0 - marge, x1 + marge, y1 + marge
                m = etiq[Y0:Y1, X0:X1] == i
                m = lisser_bord(m)
                px = rgb[Y0:Y1, X0:X1].copy()
                s = somme[Y0:Y1, X0:X1]
                # liseré extérieur : 2 px de trait garanti (les pixels de fond rattrapés par le lissage deviennent du trait)
                dist = ndi.distance_transform_cdt(m, metric="chessboard")
                px[m & (dist <= 2) & (s > SEUIL_TRAIT)] = NOIR_TRAIT
                rgba = np.dstack([px, np.where(m, 255, 0).astype(np.uint8)])
                rgba[~m] = 0
                ys, xs = np.nonzero(m)
                bas = int(ys.max())                       # dernière ligne opaque = le sol
                pieds = m[max(0, bas - 13):bas + 1]
                cx = float(np.nonzero(pieds)[1].mean())   # centre des pieds
                nom = "p%02d_v%d" % (r * 4 + c, v)
                Image.fromarray(rgba, "RGBA").save(os.path.join(dest, nom + ".png"))
                vues.append({"perso": r * 4 + c, "vue": v, "nom": nom, "source": [int(X0), int(Y0), int(X1), int(Y1)],
                             "l": int(X1 - X0), "h": int(Y1 - Y0), "sol": bas, "cx": round(cx, 1),
                             "haut": int(ys.min()), "gauche": int(xs.min()), "droite": int(xs.max())})
    json.dump({"vues": vues, "motif": MOTIF}, open(os.path.join(dest, "vues.json"), "w"), indent=1)
    print("vues :", len(vues), "| hauteur min/max :", min(v["sol"] - v["haut"] + 1 for v in vues), max(v["sol"] - v["haut"] + 1 for v in vues),
          "| largeur min/max :", min(v["droite"] - v["gauche"] + 1 for v in vues), max(v["droite"] - v["gauche"] + 1 for v in vues))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

#!/usr/bin/env python3
"""Affiche du mur de gauche (1.0.72) : un coucher de soleil sur des montagnes, dessin original.

    python3 affiche.py <image> [reference]      -> repeint l'affiche DANS l'image (deux passages donnent la même image)

Le cadre de papier, son contour et son ombre restent ceux du décor ; seul le dessin imprimé dessus change. Aucun lissage :
des carrés de 2 px, comme le reste du décor. `reference` : l'image avec les personnages, où l'affiche est décalée de 3 px.
Ensuite : construire.py, qui recopie la source vers src/ui/img/bureaux/decor.png.
"""
import sys
from PIL import Image, ImageDraw

# Le bord du dessin imprimé (px de l'image), dans le sens des aiguilles d'une montre à partir du haut à gauche.
BORD = [(43, 157), (78, 150), (83, 170), (87, 212), (82, 240), (72, 268), (43, 336), (40, 336), (32, 288), (23, 240), (31, 192), (36, 170)]
CIEL = [(176, (58, 38, 58)), (190, (104, 52, 62)), (204, (160, 72, 56)), (218, (219, 115, 64)), (232, (240, 160, 84)), (999, (250, 198, 120))]
TRAIT, SOLEIL = (28, 24, 30), (255, 232, 168)
LOIN, NEIGE, PRES, EAU, REFLET = (126, 70, 78), (240, 214, 196), (58, 42, 56), (92, 54, 64), (236, 152, 84)
PENTE = 0.35                                            # le mur fuit : les lignes montent vers la droite


def ligne(points, x):
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return 999


MONTS = [(0, 262), (30, 246), (44, 222), (52, 234), (62, 214), (74, 238), (100, 252)]
COLLINES = [(0, 262), (24, 268), (40, 258), (56, 270), (72, 260), (100, 274)]


def couleur(x, y):
    v = y + PENTE * (x - 55)                            # hauteur dans l'affiche, redressée
    if v > 288:
        return REFLET if (int(v) // 4) % 3 == 0 and abs(x - 52) < 13 - (v - 288) / 5 else EAU
    if v > ligne(COLLINES, x):
        return PRES
    m = ligne(MONTS, x)
    if v > m:
        return NEIGE if m < 228 and v < m + 7 else LOIN
    if (x - 53) ** 2 * 1.9 + (v - 218) ** 2 < 150:
        return SOLEIL
    return next(c for haut, c in CIEL if v < haut)


def peindre(chemin, decale=0):
    im = Image.open(chemin)
    infos = {k: im.info[k] for k in ("dpi", "exif") if k in im.info}
    im = im.convert("RGB")
    bord = [(x + (decale if x < 60 else 0), y) for x, y in BORD]
    dedans = Image.new("1", im.size)
    ImageDraw.Draw(dedans).polygon(bord, fill=1)
    m, px = dedans.load(), im.load()
    dans = lambda x, y: bool(m[x // 2 * 2, y // 2 * 2])      # noqa: E731
    for y in range(140, 346):
        for x in range(12, 96):
            if not dans(x, y):
                continue
            gx, gy = x // 2 * 2, y // 2 * 2
            if any(not dans(gx + dx, gy + dy) for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2))):
                px[x, y] = TRAIT
            else:
                px[x, y] = couleur(gx - decale, gy)
    im.save(chemin, optimize=True, **infos)


if __name__ == "__main__":
    peindre(sys.argv[1], -3 if "reference" in sys.argv[2:] else 0)

#!/usr/bin/env python3
"""Étape 3 — calques tirés du décor de Justin (aucun pixel redessiné, hormis le tableau vidé en 1.0.41).

  decor.png   : le décor de Justin, pixel pour pixel (vérifié à chaque fabrication) — sauf l'intérieur du tableau,
                vidé de ses post-it à sa demande (1.0.41, tableau_vide).
  avant.png   : les 6 bureaux seuls (écran, cloisons, objets posés), sur fond transparent. Le moteur les
                redessine PAR-DESSUS un personnage qui passe derrière : il est caché comme il faut.
  vitres.png  : masque des vitres (fenêtres) — sert à peindre le ciel de nuit, l'aube, la neige.
  chaise.png  : la chaise de bureau, prise dans l'image d'origine (celle avec les personnages assis).
  corbeille.png : la corbeille à papier que Justin a dessinée en bas à droite de son décor (1.0.41), détourée : le
                moteur la pose, réduite, contre le mur du fond, entre la fontaine et l'imprimante (la poubelle à post-it).
  mesures.json: bureaux, écrans, horloge, intérieur du tableau, couleurs du sol.
"""
import sys, os, json
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

C4 = ndi.generate_binary_structure(2, 1)
K3 = np.ones((3, 3), bool)
NOIR_TRAIT = (9, 8, 10)


def inonder(passable, graines):
    """Zone atteinte depuis les graines à travers `passable`, les trous de 1-2 px du contour étant bouchés."""
    p = ndi.binary_erosion(passable, K3)
    etiq, _ = ndi.label(p, C4)
    ids = np.unique([etiq[y, x] for x, y in graines])
    zone = np.isin(etiq, ids[ids > 0])
    return ndi.binary_dilation(zone, K3) & passable


def bureaux(decor):
    somme = decor.astype(np.int32).sum(2)
    sol = inonder(somme > 250, [(770, 500)])
    objets = ~sol
    etiq, n = ndi.label(objets, C4)
    res = []
    for i, sl in enumerate(ndi.find_objects(etiq), 1):
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        if 250 < x1 - x0 < 420 and 100 < y1 - y0 < 190 and 180 < x0 < 1100 and 250 < y0 < 700:
            res.append((i, x0, y0, x1, y1))
    res.sort(key=lambda t: (round(t[2] / 100), t[1]))
    assert len(res) == 6, len(res)
    masque = np.zeros(somme.shape, bool)
    boites = []
    for i, x0, y0, x1, y1 in res:
        m = ndi.binary_fill_holes(ndi.binary_opening(etiq == i, K3))
        masque |= m
        boites.append([int(x0), int(y0), int(x1), int(y1)])
    return masque, boites, sol


def vitres(decor):
    """Vitres des deux fenêtres : on part du bleu du ciel et on s'arrête aux montants et aux objets posés devant.

    1.0.39 — deux défauts corrigés (la nuit ou le soir, des morceaux de vitre restaient « de jour ») :
      - la bonbonne de la fontaine, bleue comme le ciel, était retirée par un rectangle : toute la vitre autour
        d'elle restait claire. Elle est maintenant délimitée par son propre contour ;
      - les petits coins de ciel enfermés derrière la plante et la boîte posées sur la bibliothèque n'étaient pas
        atteints par l'inondation. On ajoute tout morceau qui a la couleur du ciel de la même fenêtre.
    """
    somme = decor.astype(np.int32).sum(2)
    r, g, b = [decor[..., k].astype(np.int32) for k in range(3)]
    zone = np.zeros(somme.shape, bool)
    zone[8:172, 160:560] = True
    zone[8:172, 980:1376] = True
    ciel = zone & (b > 190) & (b > r + 40)
    passable = zone & (somme > 300)
    dans = [(x, y) for x in range(1036, 1066, 5) for y in range(142, 180, 5)]      # des points à l'intérieur de la bonbonne
    bonbonne = inonder(somme > 300, dans)
    assert 800 < bonbonne.sum() < 4500, bonbonne.sum()   # son contour est fermé : l'inondation n'en sort pas
    graines = [(int(x), int(y)) for y, x in zip(*np.nonzero(ndi.binary_erosion(ciel & ~bonbonne, np.ones((7, 7), bool))))][::97]
    m = inonder(passable & ~bonbonne, graines)
    m = ndi.binary_opening(m, K3)
    # Les coins de ciel enfermés derrière un objet : même couleur que le ciel de la même fenêtre aux mêmes lignes
    # (les classeurs bleus de la bibliothèque, plus foncés, n'en sont pas).
    etiq, n = ndi.label(ciel & ~m & ~bonbonne, C4)
    for i, sl in enumerate(ndi.find_objects(etiq), 1):
        coin = etiq[sl] == i
        if coin.sum() < 6:
            continue
        cols = slice(160, 560) if sl[1].start < 700 else slice(980, 1376)
        ref = (m & ciel)[sl[0], cols]
        if ref.sum() < 20:
            continue
        ecart = np.abs(np.median(decor[sl][coin], axis=0) - np.median(decor[sl[0], cols][ref], axis=0)).max()
        if ecart <= 26:
            m[sl] |= coin
    return m


def chaise(orig):
    """La chaise du bureau en bas à droite de l'image d'origine (la mieux dégagée). Son côté droit touche le bras
    du personnage et le bas du bureau : on garde la moitié gauche, propre, et on la reporte en miroir."""
    o = orig.astype(np.int32)
    poly = [(1086, 701), (1146, 701), (1148, 704), (1148, 731), (1151, 735), (1151, 757), (1146, 760), (1145, 778),
            (1090, 778), (1089, 760), (1083, 757), (1083, 733), (1085, 729), (1085, 704)]
    pm = Image.new("L", (o.shape[1], o.shape[0]), 0)
    ImageDraw.Draw(pm).polygon(poly, fill=255)
    P = np.asarray(pm) > 0
    s = o.sum(2)
    r, b = o[..., 0], o[..., 2]
    m = P & (((s <= 345) & (b >= r - 10)) | (s <= 70))
    m = ndi.binary_opening(m, K3)
    etiq, n = ndi.label(m, C4)
    aires = ndi.sum(m, etiq, range(1, n + 1))
    m = etiq == (1 + int(np.argmax(aires)))
    m = ndi.binary_fill_holes(ndi.binary_closing(m, K3))
    ys, xs = np.nonzero(m)
    y0, y1 = ys.min(), ys.max() + 1
    axe = 1116                                          # axe de symétrie : la colonne centrale du piètement
    demi = axe - xs.min() + 1
    gauche_m = m[y0:y1, axe - demi + 1:axe + 1]
    gauche_px = orig[y0:y1, axe - demi + 1:axe + 1]
    mm = np.concatenate([gauche_m, gauche_m[:, ::-1]], axis=1)
    px = np.concatenate([gauche_px, gauche_px[:, ::-1]], axis=1).copy()
    mm = np.pad(mm, 1); px = np.pad(px, ((1, 1), (1, 1), (0, 0)))
    for _ in range(2):                                  # bord régulier
        v = ndi.uniform_filter(mm.astype(np.float32), 3)
        mm = np.where(v > 0.56, True, np.where(v < 0.34, False, mm))
    mm = ndi.binary_fill_holes(mm)
    for y in range(8):                                  # petites « cornes » aux coins du dossier : on ne garde que le bord droit du haut
        ligne = mm[y]
        if ligne.sum() < 34:
            mm[y] = False
    dist = ndi.distance_transform_cdt(mm, metric="chessboard")
    clair = px.astype(np.int32).sum(2) > 90
    px[mm & (dist <= 2) & clair] = NOIR_TRAIT           # liseré de trait garanti tout autour
    rgba = np.dstack([px, np.where(mm, 255, 0).astype(np.uint8)])
    rgba[~mm] = 0
    return rgba


def corbeille(decor):
    """La corbeille du décor (en bas à droite, x 1227-1290, y 861-955), détourée comme la chaise : un contour tracé à la
    main sur son trait noir (le fond, mur brun foncé et ombre, est trop proche du trait pour un seuil seul), puis un
    liseré de trait garanti tout autour. Aucun pixel de l'intérieur n'est retouché."""
    poly = [(1233, 861), (1281, 861), (1285, 865), (1289, 869), (1289, 912), (1286, 913), (1286, 951), (1283, 954),
            (1234, 954), (1231, 951), (1231, 940), (1227, 939), (1227, 912), (1229, 911), (1229, 867), (1232, 864)]
    pm = Image.new("L", (decor.shape[1], decor.shape[0]), 0)
    ImageDraw.Draw(pm).polygon(poly, fill=255, outline=255)
    m = np.asarray(pm) > 0
    ys, xs = np.nonzero(m)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    mm = np.pad(m[y0:y1, x0:x1], 1)
    px = np.pad(decor[y0:y1, x0:x1].copy(), ((1, 1), (1, 1), (0, 0)))
    dist = ndi.distance_transform_cdt(mm, metric="chessboard")
    clair = px.astype(np.int32).sum(2) > 75
    px[mm & (dist <= 1) & clair] = NOIR_TRAIT           # bord net : une ligne de trait partout
    rgba = np.dstack([px, np.where(mm, 255, 0).astype(np.uint8)])
    rgba[~mm] = 0
    return rgba


def horloge(decor):
    s = decor.astype(np.int32).sum(2)
    z = np.zeros(s.shape, bool)
    z[140:215, 1452:1502] = True
    blanc = z & (s > 600)
    etiq, n = ndi.label(blanc)
    aires = ndi.sum(blanc, etiq, range(1, n + 1))
    m = ndi.binary_fill_holes(etiq == (1 + int(np.argmax(aires))))
    ys, xs = np.nonzero(m)
    return {"cx": round(float(xs.mean()), 1), "cy": round(float(ys.mean()), 1),
            "rx": round((xs.max() - xs.min() + 1) / 2, 1), "ry": round((ys.max() - ys.min() + 1) / 2, 1)}


def tableau_vide(decor):
    """Le tableau, vidé de ses post-it et de ses feuilles (1.0.41, à la demande de Justin : « fais en sorte que le
    tableau soit vide de post-it » — désormais, seuls ceux que le patron y colle apparaissent, dessinés par le moteur).

    C'est la SEULE retouche du décor. Elle ne touche que l'intérieur du cadre : le blanc d'origine est gardé tel quel
    là où il est visible, et chaque post-it est rebouché par le blanc qui l'entoure (moyenne pondérée du blanc connu,
    de proche en proche). Le cadre, son bord et les deux plantes qui passent devant les coins du bas sont intacts.
    Rend (décor retouché, boîte [x0, y0, x1, y1] de l'intérieur du tableau)."""
    d = decor.astype(np.int32)
    s = d.sum(2)
    r, g, b = d[..., 0], d[..., 1], d[..., 2]
    blanc = (s > 630) & (np.abs(r - b) < 22) & (np.abs(r - g) < 22)
    zone = np.zeros(s.shape, bool)
    zone[40:215, 575:965] = True
    etiq, n = ndi.label(blanc & zone)
    aires = ndi.sum(blanc & zone, etiq, range(1, n + 1))
    ys, xs = np.nonzero(etiq == (1 + int(np.argmax(aires))))
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    assert (x0, y0, x1, y1) == (591, 62, 947, 202), (x0, y0, x1, y1)      # le dessin a changé ? on vérifie avant de retoucher
    dedans = np.zeros(s.shape, bool)
    dedans[y0:y1, x0:x1] = True
    bord = dedans & ~ndi.binary_erosion(dedans, np.ones((7, 7), bool))   # l'anneau flou contre le cadre : intact
    # les deux plantes, devant les coins du bas : dans ces coins, on ne rebouche que ce qui a une couleur de post-it
    # (ni vert, ni trait sombre, ni gris du contour adouci) et son halo
    X, Y = np.arange(s.shape[1])[None, :], np.arange(s.shape[0])[:, None]
    coins = dedans & ((X <= x0 + 42) | (X >= x1 - 20)) & (Y >= 132)
    vif = (d.max(2) - d.min(2) > 34) & ~((g > r + 8) & (g > b + 8)) & (s > 330)
    plante = coins & ~ndi.binary_dilation(coins & vif, np.ones((5, 5), bool))
    connu = dedans & blanc & ~ndi.binary_dilation(dedans & ~blanc & ~bord & ~plante, np.ones((7, 7), bool))
    trou = dedans & ~bord & ~plante & ~connu
    out = decor.astype(np.float32)
    reste, su = trou.copy(), connu.copy()
    for sigma in (5, 10, 20, 40, 80):                                    # d'abord ce qui touche du blanc connu
        if not reste.any():
            break
        poids = ndi.gaussian_filter(su.astype(np.float32), sigma)
        pret = reste & (poids > 0.08)
        for k in range(3):
            v = ndi.gaussian_filter(np.where(su, out[..., k], 0).astype(np.float32), sigma) / np.maximum(poids, 1e-6)
            out[..., k] = np.where(pret, v, out[..., k])
        su |= pret
        reste &= ~pret
    assert not reste.any(), int(reste.sum())
    res = np.clip(np.rint(out), 0, 255).astype(np.uint8)
    res[~trou] = decor[~trou]
    return res, [x0, y0, x1, y1]


def construire(f_decor, f_orig, dest):
    os.makedirs(dest, exist_ok=True)
    decor = np.asarray(Image.open(f_decor).convert("RGB"))
    orig = np.asarray(Image.open(f_orig).convert("RGB"))
    mb, boites, sol = bureaux(decor)
    mv = vitres(decor)

    def masque(m, nom):
        Image.fromarray(np.dstack([np.full(m.shape + (3,), 255, np.uint8), np.where(m, 255, 0).astype(np.uint8)]), "RGBA").save(
            os.path.join(dest, nom), optimize=True)

    masque(mb, "masque-bureaux.png")
    masque(mv, "masque-vitres.png")
    ch = chaise(orig)
    Image.fromarray(ch, "RGBA").save(os.path.join(dest, "chaise.png"), optimize=True)
    co = corbeille(decor)
    Image.fromarray(co, "RGBA").save(os.path.join(dest, "corbeille.png"), optimize=True)
    vide, boite_tableau = tableau_vide(decor)
    Image.fromarray(vide, "RGB").save(os.path.join(dest, "decor.png"), optimize=True)       # sans perte
    relu = np.asarray(Image.open(os.path.join(dest, "decor.png")).convert("RGB"))
    hors = np.ones(decor.shape[:2], bool)
    hors[boite_tableau[1]:boite_tableau[3], boite_tableau[0]:boite_tableau[2]] = False
    assert relu.shape == decor.shape and np.array_equal(relu[hors], decor[hors]), \
        "hors de l'intérieur du tableau, decor.png doit rester le dessin de Justin, au pixel près"
    mes = {"bureaux": boites, "horloge": horloge(decor), "tableau": boite_tableau, "chaise": [ch.shape[1], ch.shape[0]], "corbeille": [co.shape[1], co.shape[0]],
           "sol": [int(v) for v in np.median(decor[sol & (decor.astype(np.int32).sum(2) > 640)], axis=0)]}
    return mes


if __name__ == "__main__":
    print(json.dumps(construire(*sys.argv[1:4])))

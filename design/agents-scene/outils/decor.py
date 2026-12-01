#!/usr/bin/env python3
"""Étape 3 — calques tirés du décor de Justin (aucun pixel redessiné).

  decor.png   : le décor de Justin, pixel pour pixel — sauf l'affiche du mur de gauche (1.0.39 : emblème « HPL »).
  avant.png   : les 6 bureaux seuls (écran, cloisons, objets posés), sur fond transparent. Le moteur les
                redessine PAR-DESSUS un personnage qui passe derrière : il est caché comme il faut.
  vitres.png  : masque des vitres (fenêtres) — sert à peindre le ciel de nuit, l'aube, la neige.
  chaise.png  : la chaise de bureau, prise dans l'image d'origine (celle avec les personnages assis).
  mesures.json: bureaux, écrans, horloge, emplacements libres du tableau, couleurs du sol.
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


# Les initiales de l'emblème, en gros pixels (5 x 7), comme le reste du dessin.
LETTRES = {
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
}


def embleme(cote=512, texte="HPL"):
    """L'emblème rond de l'appli — « HPL », Home Pi Lab : fond sombre, anneau orange, initiales en gros pixels (la
    lettre du milieu en orange, comme dans le logo). Vu de face ; affiche() le pose sur le mur.
    Les lettres sont dessinées plus larges que hautes : sur le mur, vu très de biais, tout est resserré en largeur."""
    S = 3                                                # suréchantillonnage : un cercle net
    n = cote * S
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([0, 0, n - 1, n - 1], fill=NOIR_TRAIT + (255,))
    a = n * 0.045; d.ellipse([a, a, n - 1 - a, n - 1 - a], fill=(224, 122, 69, 255))
    a = n * 0.105; d.ellipse([a, a, n - 1 - a, n - 1 - a], fill=(30, 22, 18, 255))
    cols = len(texte) * 5 + (len(texte) - 1) * 1.3       # 5 colonnes par lettre, un peu plus d'une entre deux
    cl = n * 0.76 / cols                                 # largeur d'un gros pixel…
    ch = n * 0.34 / 7                                    # … et sa hauteur : des lettres hautes, qui remplissent l'emblème
    gras = cl * 0.42                                     # les jambages sont épaissis (sur le mur, tout est resserré en largeur)
    x0, y0 = (n - cols * cl) / 2, (n - 7 * ch) / 2
    for i, lettre in enumerate(texte):
        ton = (224, 122, 69, 255) if i == len(texte) // 2 else (246, 238, 226, 255)
        for r, ligne in enumerate(LETTRES[lettre]):
            for c, v in enumerate(ligne):
                if v == "1":
                    x = x0 + (i * 6.3 + c) * cl; y = y0 + r * ch
                    d.rectangle([round(x - gras / 2), round(y), round(x + cl + gras / 2), round(y + ch)], fill=ton)
    return im.resize((cote, cote), Image.LANCZOS)


def affiche(decor):
    """1.0.39 — à la demande de Justin, les initiales de l'appli (« HPL », Home Pi Lab) remplacent la Poké Ball de
    l'affiche du mur de gauche. La feuille blanche du dessin est gardée telle quelle ; on y efface la balle, et on pose
    à sa place un emblème rond, exactement dans l'ellipse de la balle : c'est elle qui donne la perspective du mur
    (un rond vu très de biais). L'emblème suit donc le mur comme la balle le suivait.
    Renvoie le décor modifié (une copie) et ce qui a été mesuré."""
    d = decor.astype(np.int32)
    s = d.sum(2); r, g, b = d[..., 0], d[..., 1], d[..., 2]
    z = np.zeros(s.shape, bool); z[130:356, 4:104] = True
    papier = z & (s > 430) & (np.abs(r - b) < 40)
    noir = z & (s < 150) & (np.abs(r - b) < 14)
    rouge = z & (r > 140) & (g < 95) & (b < 95)
    # la balle : son anneau noir (la plus grande tache noire de la zone), bouché
    etiq, n = ndi.label(ndi.binary_closing(noir | rouge, K3))
    aires = ndi.sum(noir | rouge, etiq, range(1, n + 1))
    balle = ndi.binary_fill_holes(ndi.binary_closing(etiq == (1 + int(np.argmax(aires))), np.ones((5, 5), bool)))
    ys, xs = np.nonzero(balle)
    c = np.array([xs.mean(), ys.mean()])
    E = 4 * np.cov(np.vstack([xs - c[0], ys - c[1]]))    # ellipse pleine : (p - c)' E^-1 (p - c) <= 1
    Ei = np.linalg.inv(E)
    feuille = ndi.binary_fill_holes(ndi.binary_closing(papier | balle, np.ones((5, 5), bool)))
    etiq, n = ndi.label(feuille)
    feuille = etiq == etiq[int(round(c[1])), int(round(c[0]))]
    # Les deux axes de l'emblème sur le mur sont ceux de la balle elle-même : son « haut » va du milieu de sa moitié
    # blanche au milieu de sa moitié rouge ; sa largeur est le diamètre conjugué dans l'ellipse (la bande de la balle).
    blanc = balle & (s > 600)
    ry, rx = np.nonzero(rouge & balle); by, bx = np.nonzero(blanc)
    p = np.array([rx.mean() - bx.mean(), ry.mean() - by.mean()])
    p = p / np.sqrt(p @ Ei @ p)                          # demi-hauteur : jusqu'au bord de l'ellipse
    q = np.array([-(Ei @ p)[1], (Ei @ p)[0]])            # diamètre conjugué : l'image de « vers la droite »
    q = q / np.sqrt(q @ Ei @ q)
    if q[0] < 0:
        q = -q
    k = 1.0                                              # la taille de la balle, exactement (elle est effacée juste après)
    coins = [c - k * q + k * p, c + k * q + k * p, c + k * q - k * p, c - k * q - k * p]      # haut-gauche, haut-droite, bas-droite, bas-gauche
    # on efface la balle avec la teinte du papier de la même ligne
    out = decor.copy()
    teinte = np.median(decor[papier & feuille], axis=0)
    efface = ndi.binary_dilation(balle, iterations=4) & feuille
    for y in np.unique(np.nonzero(efface)[0]):
        ligne = papier[y] & feuille[y] & ~efface[y]
        ton = np.median(decor[y][ligne], axis=0) if ligne.sum() >= 3 else teinte
        out[y][efface[y]] = (0.5 * ton + 0.5 * teinte).astype(np.uint8)
    # l'emblème, déformé sur son parallélogramme (transformation affine : écran = c + u*q - v*p, u et v dans [-k, k])
    cote = 512
    logo = embleme(cote)
    x0, y0 = int(np.floor(min(v[0] for v in coins))) - 1, int(np.floor(min(v[1] for v in coins))) - 1
    x1, y1 = int(np.ceil(max(v[0] for v in coins))) + 1, int(np.ceil(max(v[1] for v in coins))) + 1
    M = np.linalg.inv(np.column_stack([q, -p]))
    def vers_logo(X, Y):
        uv = M @ (np.array([X, Y]) - c)
        return (uv[0] / k + 1) * cote / 2, (uv[1] / k + 1) * cote / 2
    o = vers_logo(x0, y0); dx = np.subtract(vers_logo(x0 + 1, y0), o); dy = np.subtract(vers_logo(x0, y0 + 1), o)
    SUR = 4                                              # suréchantillonnage : bords nets sans crénelage
    l, h = (x1 - x0) * SUR, (y1 - y0) * SUR
    coef = (dx[0] / SUR, dy[0] / SUR, o[0], dx[1] / SUR, dy[1] / SUR, o[1])
    im = np.asarray(logo.transform((l, h), Image.AFFINE, coef, resample=Image.BILINEAR).resize((x1 - x0, y1 - y0), Image.LANCZOS)).astype(np.float32)
    al = im[..., 3] / 255 * feuille[y0:y1, x0:x1]        # jamais hors de la feuille
    zone = out[y0:y1, x0:x1].astype(np.float32)
    out[y0:y1, x0:x1] = (zone * (1 - al[..., None]) + im[..., :3] * al[..., None]).round().astype(np.uint8)
    return out, {"centre": [round(float(v), 1) for v in c], "largeur": [round(float(v), 1) for v in q], "hauteur": [round(float(v), 1) for v in p],
                 "coins": [[round(float(v), 1) for v in w] for w in coins]}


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


def tableau(decor, cote=22):
    """Emplacements libres du tableau (carrés de 22 px presque entièrement blancs), pour les post-it que les agents
    ajoutent. Les plus dégagés d'abord ; le moteur (POSTIT.places dans bureaux.js) en utilise douze."""
    s = decor.astype(np.int32).sum(2)
    r, b = decor[..., 0].astype(np.int32), decor[..., 2].astype(np.int32)
    blanc = (s > 630) & (np.abs(r - b) < 22)
    part = ndi.uniform_filter(blanc.astype(np.float32), cote)
    d = cote // 2
    candidats = sorted(((float(part[y, x]), x, y) for y in range(63 + d, 198 - d) for x in range(593 + d, 944 - d) if part[y, x] >= 0.86), reverse=True)
    pris = np.zeros(s.shape, bool)
    places = []
    for f, x, y in candidats:
        if not pris[y - d - 3:y + d + 3, x - d - 3:x + d + 3].any():
            places.append([x - d, y - d, round(f, 2)])
            pris[y - d:y + d, x - d:x + d] = True
    return places


def construire(f_decor, f_orig, dest):
    os.makedirs(dest, exist_ok=True)
    decor = np.asarray(Image.open(f_decor).convert("RGB"))
    decor, mes_affiche = affiche(decor)                  # le seul endroit où le décor affiché diffère du dessin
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
    Image.fromarray(decor, "RGB").save(os.path.join(dest, "decor.png"), optimize=True)      # sans perte : au pixel près
    mes = {"bureaux": boites, "horloge": horloge(decor), "tableau": tableau(decor), "chaise": [ch.shape[1], ch.shape[0]],
           "sol": [int(v) for v in np.median(decor[sol & (decor.astype(np.int32).sum(2) > 640)], axis=0)]}
    mes["affiche"] = mes_affiche
    return mes


if __name__ == "__main__":
    print(json.dumps(construire(*sys.argv[1:4])))

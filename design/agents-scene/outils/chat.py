#!/usr/bin/env python3
"""Le chat du bureau et son panier (1.0.39) — dessinés ici, pixel par pixel.

Contrairement au décor et aux personnages, ce n'est pas un dessin de Justin : il n'y avait pas de chat dans ses
planches. Pour le remplacer par le sien, il suffit de refaire chat.png avec les mêmes cases (voir CASES).

    python3 chat.py <dossier de sortie> [--controle <image.png>]

chat.png : une rangée de cases de 96 x 64 px (24 x 16 « gros pixels » de 4 px, comme les personnages), ancrées en bas
au milieu : marche A, marche B (profil droit), assis, assis content (de face), endormi en boule, panier, bord avant
du panier (redessiné par-dessus le chat qui dort dedans).
"""
import sys, os
import numpy as np
from PIL import Image

PX = 4                                                   # un « gros pixel »
CL, CH = 24, 16                                          # une case, en gros pixels
CASES = ["marcheA", "marcheB", "assis", "content", "dort", "panier", "panierDevant", "debout"]
TONS = {
    "K": (27, 20, 16),      # trait
    "O": (233, 150, 62),    # roux
    "D": (198, 114, 40),    # rayures, ombre
    "C": (251, 232, 200),   # crème : museau, ventre, bout des pattes
    "P": (242, 160, 168),   # rose : truffe, oreilles
    "E": (36, 28, 22),      # œil
    "W": (255, 255, 255),   # reflet
    "B": (150, 98, 52),     # osier du panier
    "b": (116, 72, 36),     # osier, ombre
    "R": (214, 72, 70),     # coussin
    "r": (170, 50, 54),     # coussin, ombre
}

# Chaque dessin : des lignes de même longueur, « . » = vide. Le bas du dessin est posé sur le sol.
DESSINS = {
    # profil droit, debout
    "debout": [
        "..............K..K.",
        ".K...........KOKKOK",
        "KOK..........KOOOOK",
        "KOK.........KOOEOOK",
        ".KOK........KOOOOPK",
        ".KOK.KKKKKKKKOOCCK.",
        "..KOKODOODOOOOCCK..",
        "..KOOODOODOOOOOK...",
        "...KOOOOOOOOOOCK...",
        "...KOOCCCCCCOOK....",
        "...KOK.KOK.KOKOK...",
        "...KCK.KCK.KCKCK...",
        "...KK..KK..KK.KK...",
    ],
    # profil droit, un pas : pattes écartées
    "marcheA": [
        "..............K..K.",
        ".K...........KOKKOK",
        "KOK..........KOOOOK",
        "KOK.........KOOEOOK",
        ".KOK........KOOOOPK",
        ".KOK.KKKKKKKKOOCCK.",
        "..KOKODOODOOOOCCK..",
        "..KOOODOODOOOOOK...",
        "...KOOOOOOOOOOCK...",
        "...KOOCCCCCCOOK....",
        "..KOK..KOK.KOK.KOK.",
        ".KCK....KCKKCK..KCK",
        ".KK......KK.KK...KK",
    ],
    # profil droit, l'autre pas : pattes rassemblées, la queue plus basse
    "marcheB": [
        "..............K..K.",
        ".............KOKKOK",
        ".............KOOOOK",
        "KK..........KOOEOOK",
        "KOKK........KOOOOPK",
        ".KOOKKKKKKKKKOOCCK.",
        "..KKOODOODOOOOCCK..",
        "...KOODOODOOOOOK...",
        "...KOOOOOOOOOOCK...",
        "...KOOCCCCCCOOK....",
        "....KOKOK.KOKOK....",
        "....KCKCK.KCKCK....",
        "....KK.KK.KK.KK....",
    ],
    # de face, assis, la queue enroulée à droite
    "assis": [
        "..K.......K....",
        ".KOK.....KOK...",
        ".KOPK...KPOK...",
        ".KOOOKKKOOOK...",
        "KOOOOOOOOOOOK..",
        "KOOEOOOOOEOOK..",
        "KOOEOCPCOEOOK..",
        "KDOOCCCCCOODK..",
        ".KOOOCCCOOOK...",
        "..KKOOOOOKK....",
        "..KOOCCCOOK.KK.",
        ".KOOCCCCCOOKOOK",
        ".KOOCCCCCOOKODK",
        ".KOOCCCCCOOKOK.",
        ".KOCKCCCKCOKK..",
        "..KKKKKKKKK....",
    ],
    # de face, assis, les yeux fermés : on le caresse
    "content": [
        "..K.......K....",
        ".KOK.....KOK...",
        ".KOPK...KPOK...",
        ".KOOOKKKOOOK...",
        "KOOOOOOOOOOOK..",
        "KOOOOOOOOOOOK..",
        "KOEEOCPCOEEOK..",
        "KDOOCCCCCOODK..",
        ".KOOOCKCOOOK...",
        "..KKOOOOOKK....",
        "..KOOCCCOOK.KK.",
        ".KOOCCCCCOOKOOK",
        ".KOOCCCCCOOKODK",
        ".KOOCCCCCOOKOK.",
        ".KOCKCCCKCOKK..",
        "..KKKKKKKKK....",
    ],
    # en boule, endormi
    "dort": [
        "....KK.....KK....",
        "...KOOKKKKKOOK...",
        "..KOOOOOOOOOOOK..",
        ".KODOODOODOOOOOK.",
        ".KOOOOOOOOOEEOOK.",
        "KOOOOOOOOOOOOCPK.",
        "KOOOKKKKKKOOCCCK.",
        ".KOOOOOOOOKKKKK..",
        "..KKKKKKKKK......",
    ],
    # le panier (avec son coussin)
    "panier": [
        "....KKKKKKKKKKKKKKK....",
        "..KKbbbbbbbbbbbbbbbKK..",
        ".KbbrrrrrrrrrrrrrrrbbK.",
        "KBbrRRRRRRRRRRRRRRRrbBK",
        "KBbRRRRRRRRRRRRRRRRRbBK",
        "KBBbRRRRRRRRRRRRRRRbBBK",
        "KBbBBbbbbbbbbbbbbbBBbBK",
        "KBBbBBBBBBBBBBBBBBBbBBK",
        ".KBBbBBbBBbBBbBBbBBBBK.",
        "..KKBBBBBBBBBBBBBBBKK..",
        "....KKKKKKKKKKKKKKK....",
    ],
    # le bord avant du panier seul : repasse devant le chat couché dedans
    "panierDevant": [
        ".......................",
        ".......................",
        ".......................",
        ".......................",
        ".......................",
        "K.....................K",
        "KBbBBbbbbbbbbbbbbbBBbBK",
        "KBBbBBBBBBBBBBBBBBBbBBK",
        ".KBBbBBbBBbBBbBBbBBBBK.",
        "..KKBBBBBBBBBBBBBBBKK..",
        "....KKKKKKKKKKKKKKK....",
    ],
}


def case(nom):
    lignes = DESSINS[nom]
    l = max(len(x) for x in lignes)
    assert all(len(x) == l for x in lignes), (nom, [len(x) for x in lignes])
    assert l <= CL and len(lignes) <= CH, (nom, l, len(lignes))
    a = np.zeros((CH, CL, 4), np.uint8)
    x0, y0 = (CL - l) // 2, CH - len(lignes)             # ancré en bas, au milieu
    for y, ligne in enumerate(lignes):
        for x, c in enumerate(ligne):
            if c != ".":
                a[y0 + y, x0 + x] = TONS[c] + (255,)
    return a


def planche():
    return np.concatenate([np.kron(case(n), np.ones((PX, PX, 1), np.uint8)) for n in CASES], axis=1)


if __name__ == "__main__":
    dest = sys.argv[1]
    pl = planche()
    Image.fromarray(pl, "RGBA").save(os.path.join(dest, "chat.png"), optimize=True)
    print("chat.png", pl.shape[1], "x", pl.shape[0])
    if "--controle" in sys.argv:
        f = sys.argv[sys.argv.index("--controle") + 1]
        fond = Image.new("RGBA", (pl.shape[1], pl.shape[0]), (242, 231, 190, 255))
        fond.alpha_composite(Image.fromarray(pl, "RGBA"))
        fond.resize((fond.width * 2, fond.height * 2), Image.NEAREST).save(f)

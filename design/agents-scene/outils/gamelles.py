#!/usr/bin/env python3
"""Les distributeurs du chat (1.0.41) : eau et croquettes — dessinés ici, pixel par pixel, comme le chat (chat.py).

Ce n'est PAS un dessin de Justin. Pour les remplacer par les siens, il suffit de refaire gamelles.png avec les mêmes
cases (voir CASES).

    python3 gamelles.py <dossier de sortie> [--controle <image.png>]

gamelles.png : une rangée de cases de 48 x 80 px (12 x 20 « gros pixels » de 4 px), ancrées en bas au milieu :
eau0..eau3 (bonbonne vide, puis de plus en plus pleine ; à 0, l'écuelle est vide aussi), puis croq0..croq3 (la trémie
de croquettes, pareil).
"""
import sys, os
import numpy as np
from PIL import Image

PX = 4
CL, CH = 12, 20
CASES = ["eau0", "eau1", "eau2", "eau3", "croq0", "croq1", "croq2", "croq3"]
TONS = {
    "K": (27, 20, 16),      # trait
    "v": (222, 238, 246),   # verre vide
    "B": (86, 170, 236),    # eau
    "b": (150, 208, 246),   # eau, reflet
    "G": (236, 240, 244),   # socle clair
    "g": (190, 198, 210),   # socle, ombre
    "E": (206, 212, 222),   # écuelle vide
    "R": (232, 96, 72),     # couvercle et socle des croquettes
    "r": (186, 62, 52),     # … ombre
    "C": (150, 96, 50),     # croquette
    "c": (196, 140, 80),    # croquette claire
    "j": (240, 232, 214),   # trémie vide
}


def eau(niveau):
    plein = [0, 3, 6, 9][niveau]                         # lignes d'eau dans la bonbonne (sur 9)
    l = ["....KKKK....", "...KvvvvK..."]
    for i in range(7):                                   # le corps de la bonbonne : 7 lignes
        dedans = "bBBBBB" if (7 - i) + 2 <= plein else "vvvvvv"
        l.append("..K" + dedans + "K..")
    for i, forme in enumerate(["...K%sK...", "....K%sK...."]):      # le goulot : 2 lignes
        n = 4 if i == 0 else 2
        l.append(forme % (("B" * n) if (2 - i) <= plein else ("v" * n)))
    l += [".KKKKKKKKKK.", ".KGGGGGGGGK.", ".KGgggggggK.", "KKKKKKKKKKKK",
          "K" + ("bBBBBBBBBb" if niveau else "EEEEEEEEEE") + "K", "KGGGGGGGGGGK", ".KKKKKKKKKK."]
    return l


def croq(niveau):
    plein = [0, 3, 6, 9][niveau]
    motif = ["cCcCcC", "CcCcCc"]
    l = ["..KKKKKKKK..", "..KRRRRRRK..", "..KKKKKKKK.."]
    for i in range(6):                                   # la trémie : 6 lignes
        l.append("..K" + (motif[i % 2] if (6 - i) + 3 <= plein else "jjjjjj") + "K..")
    for i, forme in enumerate(["...K%sK...", "....K%sK...."]):      # l'entonnoir : 2 lignes
        n = 4 if i == 0 else 2
        l.append(forme % ((motif[i % 2][:n]) if (2 - i) + 1 <= plein else ("j" * n)))
    l += [".KKKKKKKKKK.", ".KRRRRRRRRK.", ".KRrrrrrrrK.", "KKKKKKKKKKKK",
          "K" + ("cCcCcCcCcC" if niveau else "EEEEEEEEEE") + "K", "KRRRRRRRRRRK", ".KKKKKKKKKK."]
    return l


def case(nom):
    lignes = (eau if nom.startswith("eau") else croq)(int(nom[-1]))
    assert all(len(x) == CL for x in lignes), (nom, [len(x) for x in lignes])
    assert len(lignes) <= CH, (nom, len(lignes))
    a = np.zeros((CH, CL, 4), np.uint8)
    y0 = CH - len(lignes)
    for y, ligne in enumerate(lignes):
        for x, c in enumerate(ligne):
            if c != ".":
                a[y0 + y, x] = TONS[c] + (255,)
    return a


def planche():
    return np.concatenate([np.kron(case(n), np.ones((PX, PX, 1), np.uint8)) for n in CASES], axis=1)


if __name__ == "__main__":
    dest = sys.argv[1]
    pl = planche()
    Image.fromarray(pl, "RGBA").save(os.path.join(dest, "gamelles.png"), optimize=True)
    print("gamelles.png", pl.shape[1], "x", pl.shape[0])
    if "--controle" in sys.argv:
        f = sys.argv[sys.argv.index("--controle") + 1]
        fond = Image.new("RGBA", (pl.shape[1], pl.shape[0]), (242, 231, 190, 255))
        fond.alpha_composite(Image.fromarray(pl, "RGBA"))
        fond.resize((fond.width * 3, fond.height * 3), Image.NEAREST).save(f)

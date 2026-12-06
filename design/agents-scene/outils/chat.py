#!/usr/bin/env python3
"""Le chat du bureau et son panier.

1.0.39 : dessiné ici, pixel par pixel (il n'y avait pas de chat dans les planches de Justin).
1.0.41 : **c'est maintenant le chat de Justin**. Il a retouché la planche (chat plus gros partout, à la taille du chat
assis ; panier agrandi) et l'a envoyée le 2 décembre 2026 : sources/chat-justin.png. Les dessins ci-dessous en sont la
copie case par case, gros pixel par gros pixel (grille 32 x 20 par case, couleurs ramenées à la palette TONS). Pour en
changer, refaire chat.png avec les mêmes cases (voir CASES) ou modifier les dessins ci-dessous.

    python3 chat.py <dossier de sortie> [--controle <image.png>]

chat.png : une rangée de cases de 128 x 80 px (32 x 20 « gros pixels » de 4 px, comme les personnages), ancrées en bas
au milieu : marche A, marche B (profil droit), assis, assis content (de face), endormi en boule, panier, bord avant
du panier (redessiné par-dessus le chat qui dort dedans).

1.0.55 : deux cases de plus, dessinées ici dans le style des siennes (mêmes tons, même trait ; ce ne sont pas des dessins
de Justin) : « etire » (il s'étire au réveil, l'arrière-train en l'air, les pattes avant allongées) et « dos » (il se
roule sur le dos, le ventre en l'air, quand on le caresse plusieurs fois de suite). Les huit premières cases sont
inchangées, pixel pour pixel.
"""
import sys, os
import numpy as np
from PIL import Image

PX = 4                                                   # un « gros pixel »
CL, CH = 32, 20                                          # une case, en gros pixels (1.0.41 : 24 x 16 avant)
CASES = ["marcheA", "marcheB", "assis", "content", "dort", "panier", "panierDevant", "debout", "etire", "dos"]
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
        "..................K....K........",
        ".................KOK..KOK.......",
        "...K.............KOPKKOPK.......",
        "..KOK............KOOOOOOOK......",
        "..KOK............KOOOOOOOOK.....",
        "...KOK...........KOOOOKOOOK.....",
        "...KOKKKKKKKKKKKKKOOOOKOCCPK....",
        "....KOOODOODOODOOODOOOOCCCK.....",
        ".....KOOOOOOOOOOOOOOOOOCCK......",
        ".....KOOOOOOOOOOOOOKKKKKK.......",
        ".....KOOOOOOOOOOOOCK............",
        ".....KOOCCCCCCCCOOCK............",
        ".....KOOCCCCCCCCOOOK............",
        ".....KOOKOOKKKOOKOOK............",
        ".....KOOKOOK.KOOKOOK............",
        ".....KCCKCCK.KCCKCCK............",
        ".....KKKKKKK.KKKKKKK............",
    ],
    # profil droit, un pas
    "marcheA": [
        "..................K....K........",
        ".................KOK..KOK.......",
        "...K.............KOPKKOPK.......",
        "..KOK............KOOOOOOOK......",
        "..KOK............KOOOOOOOOK.....",
        "...KOK...........KOOOOKOOOK.....",
        "...KOKKKKKKKKKKKKKOOOOKOCCPK....",
        "....KOOODOODOODOOODOOOOCCCK.....",
        ".....KOOOOOOOOOOOOOOOOOCCK......",
        ".....KOOOOOOOOOOOOOKKKKKK.......",
        ".....KOOOOOOOOOOOOCK............",
        ".....KOOCCCCCCCCOOCK............",
        ".....KOOCCCCCCCCOOOK............",
        "....KOOKKKOOKKKOOKOOK...........",
        "...KOOK...KOOK.KOOKOOK..........",
        "...KCCK...KCCK.KCCKCCK..........",
        "...KKKK...KKKK.KKKKKKK..........",
    ],
    # profil droit, l'autre pas : la queue plus basse
    "marcheB": [
        "..................K....K........",
        ".................KOK..KOK.......",
        ".................KOPKKOPK.......",
        ".................KOOOOOOOK......",
        "..KK.............KOOOOOOOOK.....",
        "..KOKK...........KOOOOKOOOK.....",
        "...KOOKKKKKKKKKKKKOOOOKOCCPK....",
        "....KKOODOODOODOOODOOOOCCCK.....",
        ".....KOOOOOOOOOOOOOOOOOCCK......",
        ".....KOOOOOOOOOOOOOKKKKKK.......",
        ".....KOOOOOOOOOOOOCK............",
        ".....KOOCCCCCCCCOOCK............",
        ".....KOOCCCCCCCCOOOK............",
        ".....KKOOKOOKKOOKOOK............",
        "......KOOKOOKKOOKOOK............",
        "......KCCKCCKKCCKCCK............",
        "......KKKKKKKKKKKKKK............",
    ],
    # de face, assis, la queue enroulée à droite
    "assis": [
        "..........K.......K.............",
        "..........KK.....KK.............",
        ".........KOPK...KPOK............",
        ".........KOOOKKKOOOK............",
        "........KOOOOOOOOOOOK...........",
        "........KOOKOOOOOKOOK...........",
        "........KOOKOCPCOKOOK...........",
        "........KDOOCCCCCOODK...........",
        ".........KOOOCCCOOOK............",
        "..........KKOOOOOKK.............",
        "..........KOOCCCOOK.KK..........",
        ".........KOOCCCCCOOKOOK.........",
        ".........KOOCCCCCOOKODK.........",
        ".........KOOCCCCCOOKOK..........",
        ".........KOCKCCCKCOKK...........",
        "..........KKKKKKKKK.............",
    ],
    # de face, assis, les yeux fermés : on le caresse
    "content": [
        "..........K.......K.............",
        "..........KK.....KK.............",
        ".........KOPK...KPOK............",
        ".........KOOOKKKOOOK............",
        "........KOOOOOOOOOOOK...........",
        "........KOOOOOOOOOOOK...........",
        "........KOKKOCPCOKKOK...........",
        "........KDOOCCCCCOODK...........",
        ".........KOOOCKCOOOK............",
        "..........KKOOOOOKK.............",
        "..........KOOCCCOOK.KK..........",
        ".........KOOCCCCCOOKOOK.........",
        ".........KOOCCCCCOOKODK.........",
        ".........KOOCCCCCOOKOK..........",
        ".........KOCKCCCKCOKK...........",
        "..........KKKKKKKKK.............",
    ],
    # en boule, endormi
    "dort": [
        "..................KK.KK.........",
        ".................KOPKPOK........",
        ".........KKKKKKKKOOOOOOOK.......",
        "........KOOOOOOOOOOOOOOOOK......",
        ".......KODOODOODOOOOOOOOOK......",
        "......KOODOODOODOOOOOOOOOOK.....",
        "......KOOOOOOOOOOOKKOOOKKOK.....",
        ".....KOOOOOOOOOOOOOOCPCOOOK.....",
        ".....KOOKKKKKKKKKKOCCCCCOOK.....",
        ".....KKOOOOOOOOOODKOCCCOOK......",
        "......KOOOOOOOOOOOKKKKKKK.......",
        "......KKKKKKKKKKKKK.............",
    ],
    # le panier (avec son coussin)
    "panier": [
        "......KKKKKKKKKKKKKKKKKKKK......",
        "....KKbbbbbbbbbbbbbbbbbbbbKK....",
        "..KKbbrrrrrrrrrrrrrrrrrrrrbbKK..",
        ".KBbbrRRRRRRRRRRRRRRRRRRRRrbbBK.",
        ".KBbrRRRRRRRRRRRRRRRRRRRRRRrbBK.",
        ".KBbrRRRRRRRRRRRRRRRRRRRRRRrbBK.",
        ".KBBbrRRRRRRRRRRRRRRRRRRRRrbBBK.",
        ".KBbBBbbbbbbbbbbbbbbbbbbbbBBbBK.",
        ".KBBbBBBBBBBBBBBBBBBBBBBBBBbBBK.",
        ".KBBBbBBbBBbBBbBBbBBbBBbBBbBBBK.",
        "..KBBBBbBBbBBbBBbBBbBBbBBBBBBK..",
        "...KKBBBBBBBBBBBBBBBBBBBBBBKK...",
        ".....KKKKKKKKKKKKKKKKKKKKKK.....",
    ],
    # le bord avant du panier seul : repasse devant le chat couché dedans
    "panierDevant": [
        ".K............................K.",
        ".KBbBBbbbbbbbbbbbbbbbbbbbbBBbBK.",
        ".KBBbBBBBBBBBBBBBBBBBBBBBBBbBBK.",
        ".KBBBbBBbBBbBBbBBbBBbBBbBBbBBBK.",
        "..KBBBBbBBbBBbBBbBBbBBbBBBBBBK..",
        "...KKBBBBBBBBBBBBBBBBBBBBBBKK...",
        ".....KKKKKKKKKKKKKKKKKKKKKK.....",
    ],
    # 1.0.55 — il s'étire (profil droit) : l'arrière-train en l'air, la tête basse, les pattes avant allongées
    "etire": [
        "..K.............................",
        ".KOK............................",
        ".KOK............................",
        "..KOK...........................",
        "..KOKKKKKKK.....................",
        "...KOODOODOKKK.......K....K.....",
        "...KOOOOOOOODOKK....KOK..KOK....",
        "...KOOOOOOOOOODOKK..KOPKKOPK....",
        "...KOOOOOOOOOOOOODKKKOOOOOOOK...",
        "...KOOOOOOOOOOOOOOOOOOOOOOOOOK..",
        "...KOOCCCOOOOOOOOOOOOOOOOKOOOK..",
        "...KOOKKKCCCCOOOOOOOOOOOOKOCCPK.",
        "...KOOK..KKKKCCCCOOOODOOOOCCCK..",
        "...KOOK......KKKKCCCOOOOOOCCK...",
        "...KOOK.........KKKKKKKKKKKKK...",
        "...KOOK.........KOOOOOOOOOOCCK..",
        "...KCCK.........KOOOOOOOOOOCCK..",
        "...KKKK.........KKKKKKKKKKKKKK..",
    ],
    # 1.0.55 — sur le dos, le ventre en l'air, les quatre pattes repliées vers le haut, la tête à l'envers
    "dos": [
        "...KKK.KKK..KKK.KKK.............",
        "...KCK.KCK..KCK.KCK.............",
        "...KOK.KOK..KOK.KOK..KKOOOOOKK..",
        "...KOK.KOK..KOK.KOK.KOOOCKCOOOK.",
        "...KOKKKOKKKKOKKKOKKDOOCCCCCOODK",
        "...KCCCCCCCCCCCCCCCCOKKOCPCOKKOK",
        "..KCCCCCCCCCCCCCCCCCOOOOOOOOOOOK",
        "KKOOCCCCCCCCCCCCCCCOOOOOOOOOOOOK",
        "KOODOODOODOODOOOOOOOKOOOKKKOOOK.",
        "KOOOOOOOOOOOOOOOOOOOKOPK...KPOK.",
        ".KKKKKKKKKKKKKKKKKKK.KK.....KK..",
        ".....................K.......K..",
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

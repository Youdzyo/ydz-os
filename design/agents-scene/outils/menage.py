#!/usr/bin/env python3
"""Les accessoires de l'homme de ménage (1.0.41) — dessinés ici, pixel par pixel, comme le chat (chat.py).

Ce n'est PAS un dessin de Justin : ses planches n'avaient ni balai ni plumeau. L'homme de ménage lui-même est l'un de
ses 24 personnages (agents.png) ; seuls ses outils viennent d'ici. Pour les remplacer par les siens, il suffit de
refaire menage.png avec les mêmes cases (voir CASES).

    python3 menage.py <dossier de sortie> [--controle <image.png>]

menage.png : une rangée de cases de 96 x 96 px (24 x 24 « gros pixels » de 4 px, comme les personnages), ancrées en bas
au milieu : balai (deux temps du va-et-vient, de profil, poussé vers la droite), plumeau (deux temps), étincelle de
propreté (trois tailles), puis serpillière (deux temps), aspirateur (deux temps) et chiffon (deux plis).
"""
import sys, os
import numpy as np
from PIL import Image

PX = 4                                                   # un « gros pixel »
CL, CH = 24, 24                                          # une case, en gros pixels
CASES = ["balaiA", "balaiB", "plumeauA", "plumeauB", "eclat1", "eclat2", "eclat3", "serpA", "serpB", "aspiA", "aspiB", "chiffonA", "chiffonB"]
TONS = {
    "K": (27, 20, 16),      # trait
    "M": (150, 96, 50),     # manche (bois)
    "m": (112, 68, 34),     # manche, ombre
    "R": (204, 62, 58),     # ligature rouge du balai
    "S": (236, 196, 92),    # paille
    "s": (196, 150, 58),    # paille, ombre
    "P": (240, 120, 170),   # plumes roses
    "p": (196, 78, 130),    # plumes, ombre
    "V": (150, 110, 220),   # plumes violettes
    "B": (110, 190, 240),   # plumes bleues
    "W": (255, 255, 250),   # éclat : cœur
    "J": (255, 228, 120),   # éclat : jaune
    "C": (120, 170, 210),   # éclat : contour bleuté (reste lisible sur le sol clair)
    "F": (232, 236, 242),   # franges de la serpillière
    "f": (176, 190, 208),   # franges, ombre (mouillées)
    "T": (70, 150, 210),    # pince bleue de la serpillière
    "A": (220, 70, 64),     # aspirateur : coque rouge
    "a": (164, 44, 48),     # coque, ombre
    "G": (64, 66, 74),      # aspirateur : brosse et roue
    "g": (150, 156, 168),   # aspirateur : tube métal
    "L": (255, 236, 150),   # aspirateur : voyant
    "Y": (250, 214, 90),    # chiffon jaune
    "y": (214, 170, 52),    # chiffon, plis
}

DESSINS = {
    # le balai, tenu en biais : le manche monte vers la main (en haut à gauche), la paille balaie le sol (à droite)
    "balaiA": [
        "KK..............",
        "KMK.............",
        ".KMK............",
        "..KMK...........",
        "...KmK..........",
        "....KMK.........",
        ".....KMK........",
        "......KmK.......",
        ".......KMK......",
        "........KMK.....",
        ".........KRK....",
        "........KRRRK...",
        ".......KSSSSSK..",
        "......KSSsSSsSK.",
        ".....KSsSSsSSsSK",
        ".....KSSsSSsSSsK",
        "......KKKKKKKKK.",
    ],
    # l'autre temps : la paille ramenée, un peu plus couchée
    "balaiB": [
        "KK................",
        "KMK...............",
        ".KMK..............",
        "..KMK.............",
        "...KmK............",
        "....KMK...........",
        ".....KMK..........",
        "......KmK.........",
        ".......KMK........",
        "........KMK.......",
        ".........KMK......",
        "..........KRK.....",
        ".........KRRRK....",
        "........KSSSSSSK..",
        ".......KSsSSsSSsK.",
        "......KSSsSSsSSsSK",
        ".......KKKKKKKKKK.",
    ],
    # le plumeau : un manche court, un bouquet de plumes
    "plumeauA": [
        "...K.K.K.K...",
        "..KPKVKBKPK..",
        ".KPPVVBBBPPK.",
        "KPPpVVVBBBpPK",
        ".KPVVpVBpBPK.",
        "KPPpVVpBBBPPK",
        ".KPPVVpBBPPK.",
        "..KKPVVBPKK..",
        "....KKMKK....",
        ".....KMK.....",
        ".....KmK.....",
        ".....KMK.....",
        ".....KmK.....",
        ".....KKK.....",
    ],
    "plumeauB": [
        "..K.K.K.K....",
        ".KBKPKVKBK...",
        "KBBPPVVVBBK..",
        "KBpPPVVBBpBK.",
        ".KBPVVpVBBPK.",
        "KBBPVpVVPBBK.",
        ".KBBPVVPPBK..",
        "..KKBVVPKK...",
        "....KKMKK....",
        ".....KMK.....",
        ".....KmK.....",
        ".....KMK.....",
        ".....KmK.....",
        ".....KKK.....",
    ],
    # l'étincelle de propreté : elle naît, grandit, s'éteint
    "eclat1": [
        ".C.",
        "CWC",
        ".C.",
    ],
    "eclat2": [
        "..C..",
        "..J..",
        "CJWJC",
        "..J..",
        "..C..",
    ],
    "eclat3": [
        "...C...",
        "...J...",
        ".C.J.C.",
        "CJJWJJC",
        ".C.J.C.",
        "...J...",
        "...C...",
    ],
    # la serpillière (1.0.41), tenue comme le balai : franges mouillées au sol
    "serpA": [
        "KK..............",
        "KMK.............",
        ".KMK............",
        "..KMK...........",
        "...KmK..........",
        "....KMK.........",
        ".....KMK........",
        "......KmK.......",
        ".......KMK......",
        "........KMK.....",
        ".........KMK....",
        "........KTTTK...",
        ".......KTTTTTK..",
        "......KFfFFfFFK.",
        ".....KFFfFFfFfFK",
        ".....KfFFfFFfFFK",
        "......KKKKKKKKK.",
    ],
    # l'autre temps
    "serpB": [
        "KK................",
        "KMK...............",
        ".KMK..............",
        "..KMK.............",
        "...KmK............",
        "....KMK...........",
        ".....KMK..........",
        "......KmK.........",
        ".......KMK........",
        "........KMK.......",
        ".........KMK......",
        "..........KMK.....",
        ".........KTTTK....",
        "........KTTTTTTK..",
        ".......KFfFFfFFfK.",
        "......KfFFfFFfFFfK",
        "......KKKKKKKKKKKK",
    ],
    # l'aspirateur-balai (1.0.41), poussé devant lui : tube, coque rouge, brosse au sol
    "aspiA": [
        "KK..............",
        "KgK.............",
        ".KgK............",
        "..KgK...........",
        "...KgK..........",
        "....KgK.........",
        ".....KgK........",
        "......KgKKKK....",
        "......KAAAAAK...",
        ".....KAAAAAAAK..",
        ".....KAALAAAAK..",
        ".....KAAAAAAaK..",
        ".....KaAAAAaaK..",
        "....KKaaaaaaKKK.",
        "...KGGKKKKKKGGGK",
        "...KGGGGGGGGGGGK",
        "....KKKKKKKKKKK.",
    ],
    # l'autre temps : il avance d'un cran, le voyant s'éteint
    "aspiB": [
        "KK..............",
        "KgK.............",
        ".KgK............",
        "..KgK...........",
        "...KgK..........",
        "....KgK.........",
        ".....KgK........",
        "......KgKKKK....",
        "......KAAAAAK...",
        ".....KAAAAAAAK..",
        ".....KAAAAAAAK..",
        ".....KAAAAAAaK..",
        ".....KaAAAAaaK..",
        "....KKaaaaaaKKK.",
        "..KGGGKKKKKKGGGK",
        "..KGGGGGGGGGGGGK",
        "...KKKKKKKKKKKK.",
    ],
    # le chiffon (1.0.41), pour les vitres : deux plis
    "chiffonA": [
        ".KKKKKK.",
        "KYYYYYYK",
        "KYyYYyYK",
        "KYYYYYYK",
        "KyYYyYYK",
        ".KKKKKK.",
    ],
    "chiffonB": [
        "..KKKKK.",
        ".KYYYYYK",
        "KYYyYYYK",
        "KYyYYyYK",
        "KYYYYYK.",
        ".KKKKK..",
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
    Image.fromarray(pl, "RGBA").save(os.path.join(dest, "menage.png"), optimize=True)
    print("menage.png", pl.shape[1], "x", pl.shape[0])
    if "--controle" in sys.argv:
        f = sys.argv[sys.argv.index("--controle") + 1]
        fond = Image.new("RGBA", (pl.shape[1], pl.shape[0]), (242, 231, 190, 255))
        fond.alpha_composite(Image.fromarray(pl, "RGBA"))
        fond.resize((fond.width * 2, fond.height * 2), Image.NEAREST).save(f)

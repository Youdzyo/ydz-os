#!/usr/bin/env python3
"""Reconstruit toutes les images des Bureaux de Claude à partir des dessins de Justin (dossier ../sources).

    python3 construire.py            -> écrit dans src/ui/img/bureaux/
    python3 construire.py --controle -> écrit aussi des planches de contrôle dans ../controle/

Rien n'est redessiné : les personnages et le décor sont ceux de Justin. Le script détoure (decoupe.py),
fabrique les images de marche en ne déplaçant que les jambes (planche.py) et isole les calques du décor (decor.py),
dont la corbeille de son décor (1.0.41). Seuls le chat (chat.py), les outils du ménage (menage.py) et les distributeurs du
chat (gamelles.py) sont dessinés ici ; le tableau du décor est vidé de ses post-it (decor.tableau_vide, 1.0.41).
"""
import os, sys, json, tempfile
import numpy as np
from PIL import Image
import decoupe, planche, decor, chat, menage, gamelles

ICI = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ICI, "..", "sources")
DEST = os.path.normpath(os.path.join(ICI, "..", "..", "..", "src", "ui", "img", "bureaux"))


def portraits(pl, infos):
    """Vignettes 96x96 (tête et épaules, de face) pour l'interface : 6 colonnes x 4 rangées."""
    out = Image.new("RGBA", (6 * 96, 4 * 96), (0, 0, 0, 0))
    cote = 112                                           # assez large pour les coiffures, ramené à 96 px
    for p, inf in enumerate(infos):
        i = p * 9
        y, x = (i // planche.COLS) * planche.CH, (i % planche.COLS) * planche.CW
        cel = Image.fromarray(pl[y:y + planche.CH, x:x + planche.CW], "RGBA")
        y0 = max(0, planche.GY - inf["h"][0] - 7)
        x0 = planche.AX - cote // 2
        v = cel.crop((x0, y0, x0 + cote, y0 + cote)).convert("RGBa").resize((96, 96), Image.LANCZOS).convert("RGBA")
        out.alpha_composite(v, ((p % 6) * 96, (p // 6) * 96))
    return np.asarray(out)


def main():
    os.makedirs(DEST, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        decoupe.main(os.path.join(SRC, "personnages-fond-degrade.png"), tmp)
        pl, infos = planche.construire(tmp)
    Image.fromarray(pl, "RGBA").save(os.path.join(DEST, "agents.png"), optimize=True)
    Image.fromarray(portraits(pl, infos), "RGBA").save(os.path.join(DEST, "portraits.png"), optimize=True)
    mes = decor.construire(os.path.join(SRC, "decor.png"), os.path.join(SRC, "reference-avec-personnages.png"), DEST)
    Image.fromarray(chat.planche(), "RGBA").save(os.path.join(DEST, "chat.png"), optimize=True)      # le chat et son panier (dessinés par chat.py)
    Image.fromarray(menage.planche(), "RGBA").save(os.path.join(DEST, "menage.png"), optimize=True)  # balai, plumeau, étincelles, serpillière, aspirateur (menage.py)
    Image.fromarray(gamelles.planche(), "RGBA").save(os.path.join(DEST, "gamelles.png"), optimize=True)  # eau et croquettes du chat (gamelles.py)
    mes["planche"] = {"cw": planche.CW, "ch": planche.CH, "ax": planche.AX, "gy": planche.GY, "cols": planche.COLS,
                      "l": pl.shape[1], "h": pl.shape[0]}
    mes["persos"] = infos
    json.dump(mes, open(os.path.join(ICI, "..", "mesures.json"), "w"), ensure_ascii=False, indent=1)
    print("images écrites dans", DEST)
    for f in sorted(os.listdir(DEST)):
        print("  %-22s %7d octets" % (f, os.path.getsize(os.path.join(DEST, f))))
    print("persos (nom, hanche, hauteur face/dos/profil) :")
    print(json.dumps([[i["nom"], i["hanche"], i["h"]] for i in infos], ensure_ascii=False))
    print("tableau :", mes["tableau"], "| horloge :", mes["horloge"], "| sol :", mes["sol"])


if __name__ == "__main__":
    main()

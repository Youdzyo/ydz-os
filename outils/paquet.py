#!/usr/bin/env python3
"""Fabrique le paquet de mise à jour de la version en cours (celle de src/VERSION).

    python3 outils/paquet.py

Écrit paquets/ydz-X.zip, paquets/ydz-X.zip.sha256, met à jour l'entrée X de paquets/index.json et la ligne
« SHA-256 » à la fin de paquets/notes/X.md (les notes doivent déjà exister).

Le paquet est CUMULATIF : il contient tous les fichiers de src/ qui ont changé depuis la 1.0.31 (BASE), pour
qu'une tour restée sur une version intermédiaire reçoive tout en une fois. Les fichiers d'essai (_test*) et les
caches n'y entrent jamais. Le zip produit est relu par le vrai lecteur de la tour (ydz.paquet.lire) avant d'être gardé.
"""
import hashlib, io, json, os, subprocess, sys, time, zipfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(RACINE, "src")
BASE = "ccde789^"                      # l'état juste avant la 1.0.31
EXCLUS = ("_test", "__pycache__", ".pyc", ".DS_Store")


def git(*args):
    return subprocess.run(["git", "-C", RACINE, *args], check=True, stdout=subprocess.PIPE, text=True).stdout.splitlines()


def fichiers():
    vus = set(git("diff", "--name-only", BASE, "--", "src/")) | set(git("ls-files", "--others", "--exclude-standard", "src/"))
    vus |= {"src/VERSION", "src/YDZ-PAQUET.json"}
    out = []
    for f in sorted(vus):
        if any(x in f for x in EXCLUS) or not os.path.isfile(os.path.join(RACINE, f)):
            continue
        out.append(f[len("src/"):])
    return out


def main():
    version = open(os.path.join(SRC, "VERSION")).read().strip()
    infos = json.load(open(os.path.join(SRC, "YDZ-PAQUET.json"), encoding="utf-8"))
    assert infos.get("version") == version, "YDZ-PAQUET.json n'est pas à la version %s" % version
    notes = os.path.join(RACINE, "paquets", "notes", version + ".md")
    assert os.path.isfile(notes), "notes manquantes : paquets/notes/%s.md" % version
    nom = "ydz-%s.zip" % version
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in fichiers():
            chemin = os.path.join(SRC, rel)
            zi = zipfile.ZipInfo(rel, time.localtime(os.path.getmtime(chemin))[:6])
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o100755 if os.access(chemin, os.X_OK) and rel.startswith(("bin/", "kiosk/")) else 0o100644) << 16
            z.writestr(zi, open(chemin, "rb").read(), compresslevel=9)
    brut = tampon.getvalue()
    # relu par le lecteur de la tour : un paquet qu'elle refuserait ne sort pas d'ici
    sys.path.insert(0, os.path.join(SRC, "lib"))
    from ydz import paquet
    lu_infos, lus, apres = paquet.lire(brut)
    assert lu_infos.get("version") == version
    # apres.sh (script lancé en root sur la tour après la copie) : il n'entre dans le paquet que s'il est dans src/,
    # et ce doit être exactement ce fichier-là, octet pour octet.
    chemin_apres = os.path.join(SRC, "apres.sh")
    attendu = open(chemin_apres, "rb").read() if "apres.sh" in fichiers() else None
    assert apres == attendu, "apres.sh du paquet différent de src/apres.sh"
    empreinte = hashlib.sha256(brut).hexdigest()
    with open(os.path.join(RACINE, "paquets", nom), "wb") as f:
        f.write(brut)
    with open(os.path.join(RACINE, "paquets", nom + ".sha256"), "w") as f:
        f.write("%s  %s\n" % (empreinte, nom))
    # index
    chemin_index = os.path.join(RACINE, "paquets", "index.json")
    index = json.load(open(chemin_index, encoding="utf-8"))
    entree = {"version": version, "titre": infos["nom"], "fichier": nom, "taille": len(brut), "sha256": empreinte,
              "notes": "notes/%s.md" % version}
    index["versions"] = [v for v in index["versions"] if v.get("version") != version] + [entree]
    with open(chemin_index, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
        f.write("\n")
    # notes : la ligne d'empreinte, toujours la dernière
    lignes = [l for l in open(notes, encoding="utf-8").read().rstrip("\n").split("\n") if not l.startswith("SHA-256 de ydz-")]
    with open(notes, "w", encoding="utf-8") as f:
        f.write("\n".join(lignes).rstrip("\n") + "\nSHA-256 de %s : %s\n" % (nom, empreinte))
    print("%s : %d octets, %d fichiers, sha256 %s" % (nom, len(brut), len(lus), empreinte))
    for rel, data, exe in lus:
        print("  %-40s %8d%s" % (rel, len(data), "  (exécutable)" if exe else ""))
    print("démon redémarré à l'installation :", any(rel.startswith(("lib/", "bin/")) for rel, _, _ in lus))
    print("script root apres.sh :", "oui, %d octets, sha256 %s" % (len(apres), hashlib.sha256(apres).hexdigest()) if apres is not None else "non")


if __name__ == "__main__":
    main()

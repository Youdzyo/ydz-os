#!/usr/bin/env python3
"""Régression 1.0.40 — apres.sh, le script lancé en root sur la tour après l'installation d'un paquet.

    python3 securite/regression/1.0.40-apres.py [chemin de apres.sh]        (par défaut : src/apres.sh)

Le script est lancé pour de vrai (bash), dans un dossier temporaire qui imite le dossier de sauvegarde du paquet
(apres.sh à côté de manifeste.json), avec de faux « systemd-run » et « systemctl » en tête du PATH : ils ne font que
noter leurs arguments. Rien n'est relancé sur cette machine.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile

SCRIPT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src", "apres.sh"))
LIGNE_PATH = "PATH=/usr/sbin:/usr/bin:/sbin:/bin\n"
ATTENDU = ["--quiet", "--collect", "--no-block", "--on-active=25", "/bin/systemctl", "try-restart", "ydz-kiosk.service"]
echecs = []


def verifier(ident, ok, texte, detail=""):
    print("%-5s %-4s %s%s" % ("OK" if ok else "ÉCHEC", ident, texte, (" — " + str(detail)) if detail else ""))
    if not ok:
        echecs.append(ident)


def lancer(manifeste=None, brut=None, lien=False, code_systemd=0, sans_systemd=False, arguments=()):
    """Lance apres.sh comme le fait le service. Renvoie (code, sortie, appels à systemd-run, fichiers du dossier, témoin)."""
    racine = tempfile.mkdtemp(prefix="ydz-apres-")
    try:
        sauve = os.path.join(racine, "sauvegardes", "20261201-204700")
        faux = os.path.join(racine, "bin")
        os.makedirs(sauve)
        os.makedirs(faux)
        journal = os.path.join(racine, "appels.txt")
        temoin = os.path.join(racine, "PIRATE")
        # Le script fixe son PATH (durcissement). Pour l'essai, cette seule ligne est remplacée dans la COPIE, afin
        # que les faux systemd-run / systemctl soient utilisés ; la vraie ligne est vérifiée plus bas (T4).
        texte_script = open(SCRIPT, encoding="utf-8").read()
        assert texte_script.count(LIGNE_PATH) == 1, "ligne PATH attendue dans apres.sh"
        with open(os.path.join(sauve, "apres.sh"), "w", encoding="utf-8") as f:
            f.write(texte_script.replace(LIGNE_PATH, "PATH=%s:%s\n" % (os.path.join(racine, "bin"), os.path.join(racine, "outils"))))
        os.chmod(os.path.join(sauve, "apres.sh"), 0o700)
        if brut is not None:
            with open(os.path.join(sauve, "manifeste.json"), "w", encoding="utf-8") as f:
                f.write(brut)
        elif manifeste is not None:
            cible = os.path.join(racine, "ailleurs.json") if lien else os.path.join(sauve, "manifeste.json")
            with open(cible, "w", encoding="utf-8") as f:
                json.dump(manifeste, f, ensure_ascii=False, indent=1)      # exactement comme ydz/paquet.py
            if lien:
                os.symlink(cible, os.path.join(sauve, "manifeste.json"))
        if not sans_systemd:
            with open(os.path.join(faux, "systemd-run"), "w") as f:
                f.write('#!/bin/bash\nprintf "%%s\\n" "$@" >> "%s"\necho "---" >> "%s"\nexit %d\n' % (journal, journal, code_systemd))
            os.chmod(os.path.join(faux, "systemd-run"), 0o755)
        with open(os.path.join(faux, "systemctl"), "w") as f:      # ne doit jamais être appelé directement par le script
            f.write('#!/bin/bash\necho "systemctl direct : $*" >> "%s"\nexit 0\n' % journal)
        os.chmod(os.path.join(faux, "systemctl"), 0o755)
        # PATH : les faux d'abord, puis le strict nécessaire (bash, sed, sort, head, date, dirname) — pas le vrai systemd
        outils = os.path.join(racine, "outils")
        os.makedirs(outils)
        for nom in ("bash", "sed", "sort", "head", "date", "dirname", "printf", "cat"):
            vrai = shutil.which(nom)
            if vrai:
                os.symlink(vrai, os.path.join(outils, nom))
        env = {"PATH": faux + ":" + outils, "LANG": "C.UTF-8", "TEMOIN": temoin}
        avant = sorted(os.listdir(sauve))
        r = subprocess.run([shutil.which("bash"), os.path.join(sauve, "apres.sh"), *arguments], cwd=racine, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=20)
        appels = []
        if os.path.exists(journal):
            bloc = []
            for ligne in open(journal, encoding="utf-8").read().splitlines():
                if ligne == "---":
                    appels.append(bloc)
                    bloc = []
                else:
                    bloc.append(ligne)
            if bloc:
                appels.append(bloc)
        return r.returncode, r.stdout, appels, (avant, sorted(os.listdir(sauve))), os.path.exists(temoin) or os.path.exists(os.path.join(sauve, "PIRATE"))
    finally:
        shutil.rmtree(racine, ignore_errors=True)


def manifeste(avant):
    return {"format": 1, "nom": "YDZ OS 1.0.40", "version": "1.0.40", "version_avant": avant, "date": 1796154420,
            "remplaces": ["VERSION"], "nouveaux": [], "annulee": None, "en_cours": False}


mode = stat.S_IMODE(os.stat(SCRIPT).st_mode)
r = subprocess.run(["bash", "-n", SCRIPT], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
verifier("A0", r.returncode == 0, "apres.sh : syntaxe bash correcte", r.stdout.strip())

# --- la tour vient d'une version sans rechargement automatique : l'écran est relancé, une fois, 25 s plus tard ------
for ident, avant in (("A1", "1.0.39"), ("A2", "1.0.38"), ("A3", "1.0.9"), ("A4", "0.9.99"), ("A5", "1.0.31"), ("A6", "1.0.39.1"), ("A7", "1.0.20.1")):
    code, sortie, appels, (f0, f1), pirate = lancer(manifeste(avant))
    verifier(ident, code == 0 and appels == [ATTENDU] and f0 == f1 and not pirate,
             "depuis la %s : l'écran est relancé (try-restart, dans 25 s), un seul appel, code 0, aucun fichier créé" % avant, appels if appels != [ATTENDU] else "")

# --- la tour est déjà en 1.0.40 ou plus : rien ---------------------------------------------------------------------
for ident, avant in (("B1", "1.0.40"), ("B2", "1.0.41"), ("B3", "1.0.100"), ("B4", "1.1.0"), ("B5", "2.0.0"), ("B6", "1.10.0"), ("B7", "1.0.40.1"), ("B8", "1.0.41.3")):
    code, sortie, appels, (f0, f1), pirate = lancer(manifeste(avant))
    verifier(ident, code == 0 and appels == [] and "rien à faire" in sortie and f0 == f1,
             "depuis la %s : rien n'est relancé (l'écran se recharge de lui-même)" % avant, appels or sortie.strip()[-60:])

# --- manifeste absent, illisible ou piégé : jamais de commande injectée, on relance l'écran par prudence -----------
cas = {
    "C1": ("manifeste absent", dict()),
    "C2": ("version d'avant inconnue (null)", dict(manifeste=manifeste(None))),
    "C3": ("manifeste vide", dict(brut="")),
    "C4": ("manifeste qui n'est pas du JSON", dict(brut="\x00\x01 pas du json \n\n")),
    "C5": ("version piégée : point-virgule et commande", dict(manifeste=manifeste('1.0.41"; touch "$TEMOIN'))),
    "C6": ("version piégée : $( ) et accents graves", dict(manifeste=manifeste("$(touch $TEMOIN)`touch $TEMOIN`"))),
    "C7": ("version piégée : retour à la ligne puis fausse clé", dict(brut='{\n "version_avant": "9.9.9\n", "x": "1"\n}\n')),
    "C8": ("version piégée : option pour sort (-o fichier)", dict(manifeste=manifeste("-o PIRATE"))),
    "C9": ("version à 5 nombres ou trop longue", dict(manifeste=manifeste("1.0.41.1.2"))),
    "CA": ("version avec espaces autour", dict(manifeste=manifeste(" 1.0.41 "))),
    "CB": ("manifeste = lien symbolique vers un autre fichier", dict(manifeste=manifeste("1.0.41"), lien=True)),
    "CC": ("deux clés version_avant (la première seule compte)", dict(brut='{\n "version_avant": "1.0.39",\n "version_avant": "9.9.9"\n}\n')),
    "CD": ("clé version_avant imbriquée dans une chaîne sur la même ligne", dict(brut='{\n "nom": "x \\"version_avant\\": \\"9.9.9\\"",\n "version_avant": "1.0.39"\n}\n')),
}
for ident, (texte, kw) in cas.items():
    code, sortie, appels, (f0, f1), pirate = lancer(**kw)
    verifier(ident, code == 0 and appels == [ATTENDU] and f0 == f1 and not pirate and "systemctl direct" not in sortie,
             texte + " : écran relancé par prudence, rien d'autre n'est exécuté", ("PIRATE créé" if pirate else "") or (appels if appels != [ATTENDU] else ""))

# --- une relance impossible ne fait jamais échouer la mise à jour --------------------------------------------------
code, sortie, appels, _, _ = lancer(manifeste("1.0.39"), code_systemd=1)
verifier("D1", code == 0 and "impossible" in sortie, "systemd-run échoue : message dans le journal, code de sortie 0 quand même")
code, sortie, appels, _, _ = lancer(manifeste("1.0.39"), sans_systemd=True)
verifier("D2", code == 0 and "impossible" in sortie and appels == [], "systemd-run introuvable : message, code de sortie 0")
code, sortie, appels, (f0, f1), pirate = lancer(manifeste("1.0.41"), arguments=("; touch $TEMOIN", "--on-active=0", "$(touch PIRATE)"))
verifier("D3", code == 0 and appels == [] and not pirate and f0 == f1, "des arguments passés au script sont ignorés (il n'en lit aucun)")
code, sortie, appels, _, _ = lancer(manifeste("1.0.39"))
verifier("D4", sortie.count("\n") == 1 and sortie[:4].isdigit() and "apres.sh" in sortie, "une seule ligne, datée, dans le journal des paquets", repr(sortie[:80]))

# --- le texte du script : aucune commande dangereuse, aucune écriture ------------------------------------------------
texte = open(SCRIPT, encoding="utf-8").read()
code_seul = "\n".join(l for l in texte.splitlines() if not l.lstrip().startswith("#"))
interdits = ["rm ", "eval", "curl", "wget", "chmod", "chown", "mv ", "cp ", ">>", "tee", "$1", "$@", "$*", "source ", "sudo", "bash -c", "python", "| sh", "exec "]
trouves = [m for m in interdits if m in code_seul]
verifier("T1", not trouves and " > " not in code_seul.replace("2>/dev/null", ""), "le script ne supprime, ne télécharge, n'écrit et n'évalue rien", trouves)
commandes = [l.strip() for l in code_seul.splitlines() if l.strip().startswith(("systemd-run", "systemctl", "/bin/systemctl"))]
verifier("T2", len(commandes) == 1 and commandes[0].startswith("systemd-run --quiet --collect --no-block --on-active=25 /bin/systemctl try-restart ydz-kiosk.service")
         and code_seul.count("try-restart ydz-kiosk.service") == 1 and "restart ydzd" not in code_seul,
         "une seule action possible : try-restart de ydz-kiosk.service, programmée par systemd-run")
verifier("T3", code_seul.rstrip().endswith("exit 0"), "le script finit toujours par « exit 0 »")
lignes_code = [l for l in code_seul.splitlines() if l.strip()]
verifier("T4", lignes_code[0] == LIGNE_PATH.strip() and lignes_code[1] == "export PATH", "le script fixe son PATH avant toute commande (il ne dépend pas de celui qu'on lui donne)", lignes_code[0:2])

print()
if echecs:
    print("ÉCHECS : " + ", ".join(echecs))
    sys.exit(1)
print("Tout passe")

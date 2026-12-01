#!/bin/bash
# YDZ OS — après l'installation d'un paquet.
#
# Lancé en root par le service de la tour (lib/ydz/paquet.py), dans une unité systemd détachée, depuis le dossier de
# sauvegarde du paquet : /var/lib/ydz/sauvegardes/<horodatage>/apres.sh, à côté de manifeste.json.
#
# Son seul rôle (1.0.40) : relancer l'écran de la tour UNE fois, pour une tour qui arrive d'une version plus ancienne
# que la 1.0.40. Avant elle, la page affichée sur l'écran gardait l'ancienne interface après une mise à jour, jusqu'à
# ce qu'on relance l'écran à la main. Depuis la 1.0.40, cette page se recharge d'elle-même quand la version change :
# pour une tour déjà en 1.0.40 ou plus, ce script ne fait rien.
#
# Il ne lit qu'une chose : la version d'avant, dans le manifeste écrit par le service (chiffres et points, rien
# d'autre n'est accepté). Il ne prend aucun argument, n'écrit aucun fichier et sort toujours avec le code 0 (une
# relance d'écran impossible ne doit jamais faire échouer une mise à jour).

PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
SEUIL="1.0.40"
quand() { date '+%Y-%m-%d %H:%M:%S'; }

ici="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)"
avant=""
if [ -n "$ici" ] && [ -f "$ici/manifeste.json" ] && [ ! -L "$ici/manifeste.json" ]; then
    avant="$(sed -n 's/^[[:space:]]*"version_avant":[[:space:]]*"\([0-9]\{1,4\}\.[0-9]\{1,4\}\.[0-9]\{1,4\}\(\.[0-9]\{1,4\}\)\{0,1\}\)",\{0,1\}[[:space:]]*$/\1/p' "$ici/manifeste.json" 2>/dev/null | head -n 1)"
fi

# Version d'avant inconnue, ou plus petite que le seuil : l'écran tourne encore avec une interface qui ne sait pas
# se recharger seule.
ancienne=1
if [ -n "$avant" ]; then
    plus_petite="$(printf '%s\n%s\n' "$avant" "$SEUIL" | sort -V | head -n 1)"
    [ "$plus_petite" = "$SEUIL" ] && ancienne=0          # avant >= seuil
fi

if [ "$ancienne" = 1 ]; then
    echo "$(quand) apres.sh : version d'avant « ${avant:-inconnue} », plus ancienne que la $SEUIL : l'écran de la tour sera relancé dans 25 s."
    # try-restart : seulement si l'écran tourne déjà (un écran arrêté exprès le reste). 25 s : le service de la tour,
    # redémarré juste après ce script, a le temps de revenir.
    systemd-run --quiet --collect --no-block --on-active=25 /bin/systemctl try-restart ydz-kiosk.service \
        || echo "$(quand) apres.sh : relance de l'écran impossible (systemd-run a échoué)."
else
    echo "$(quand) apres.sh : version d'avant $avant : l'écran se recharge de lui-même, rien à faire."
fi
exit 0

# Changelog

Toutes les évolutions notables de YDZ OS (Home Pi Lab) sont notées ici, de la plus récente à la plus ancienne.
Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Les paquets (`ydz-1.0.X.zip`) et leurs notes
sont dans le dossier [`paquets/`](paquets/) ; à partir de la 1.0.15, la tour les télécharge et les installe toute seule.

## [1.0.75] — 2026-12-27 — Nouvel accueil

### Ajouté
- Accueil en mosaïque : `js/vues/accueil.js` refait, `js/tuiles.js`, `js/disposition.js` (disposition d'origine par appareil, mode « Arranger »), `css/accueil.css`.
- `accueil.py` : disposition gardée par genre d'appareil (téléphone, PC, écran), rien que des mots de listes fermées, écrite seulement au changement.
- Routes `GET /api/accueil` (lecture) et `POST /api/accueil` (action ; hors disposition de l'écran : session à code) ; refusées aux visiteurs, au mode Invités, à l'invité temporaire, aux jetons et aux pairs.
- Blocs « accueil » et « a_voir » de l'état périodique (None tant qu'il n'y a rien) ; section « Accueil » de `transfert.py`, par la fonction de la route.

### Changé
- L'en-tête ne quitte « Tout va bien » que pour une alerte en cours ; rappels et informations vont dans « À regarder ».
- Trois animations continues retirées de l'accueil ; la barre de favoris ne s'affiche plus sur l'accueil.

### Corrigé
- Écran 1024 × 600 : favoris et minuteurs tiennent ensemble. Page Apps : la barre de favoris lance de nouveau.

### Sécurité et fiabilité (relecture indépendante, constats A75)
- A75-01 : l'écran d'affichage sans code n'ouvre plus le dialogue des favoris. A75-02 : le focus suit la tuile déplacée au clavier. A75-04, A75-07 : état du PC écrit, avertissement quand « Maintenant » est masquée.
- Limites connues : non essayé sur un vrai Pi ni un iPhone.

### Tests
- Nouveaux : `1.0.75-accueil.py`, `1.0.75-accueil.cjs`. Onze essais anciens adaptés aux nouveaux sélecteurs ; `1.0.71-routines.cjs` Q18 exige le lien des routines dans sa tuile et dans « Outils ».

## [1.0.74] — 2026-12-27 — Tableau de bord et thèmes

### Ajouté
- `css/themes.css` (toutes les couleurs : huit teintes, thèmes clair et sombre), `js/theme-tot.js` (thème posé avant le premier affichage, sans script en ligne), `js/apparence.js` (quatre modes par appareil, défaut de la tour).
- `js/palette.js` (recherche globale), `favoris.py` et `js/favoris.js` (douze favoris, type et référence seulement), `playlists.py` et `js/playlists.js` (huit playlists, plages matin et soir, action « playlist » des routines), flash info complété dans `infos.py`.
- `css/briques.css`, `js/briques.js` : briques réutilisables de l'interface.
- Sections « playlists », « favoris » et « apparence » dans `transfert.py`, par les fonctions de validation des routes.
- Routes `/api/favoris*`, `/api/playlists*`, `/api/apparence*` : lecture au niveau « lecture », changements au niveau « action », refusées aux visiteurs, au mode Invités, à l'invité temporaire, aux jetons et aux pairs.

### Changé
- Teintes : « ambre » et « sauge » retirées (trop proches des couleurs d'état) ; un appareil qui les avait choisies passe à « mousse » et « lagon ». Nouvelles : mousse, lagon, indigo, ardoise.
- Menu de gauche, titres de page à 390 px, page météo et rapport du matin de l'écran, pied de page : cinq défauts d'affichage corrigés.

### Sécurité et fiabilité (relecture indépendante, constats A74)
- A74-01 : la révision des favoris ne laisse plus rien deviner d'une routine non marquée. A74-03, A74-06 : récents et cache de la recherche vidés au verrouillage, à la déconnexion et à l'entrée en mode Invités.
- A74-02 : un flash à heure fixe pendant la nuit de l'écran est annoncé d'avance et laisse une trace. A74-07 : « Lire les titres » respecte l'économie de données.
- A74-05 : l'état du mode Invités ne porte plus la playlist en cours. A74-08 : le sujet d'une adresse de notification est masqué dans `/api/diagnostic` et `/api/notifications` pour l'écran sans code.
- A74-04, A74-09 à A74-11 : thème pendant la nuit de l'écran, teintes, favoris sur PC, page Réseau à 1024 × 600.
- Limites connues : non essayé sur un vrai Pi ni un iPhone ; voix simulée.

### Tests
- Nouveaux : `1.0.74-themes.py`, `1.0.74-themes.cjs`. `1.0.66-sante.cjs` S1 rendu déterministe.

## [1.0.73] — 2026-12-27 — Home lab et sécurité

### Ajouté
- `lab.py` (Pi côte à côte, carte de la maison), `bilan.py` (bilan de sécurité), `sondes.py`, `bons.py` (double confirmation côté serveur), `codes_invites.py`, `connexions.py` (journal des connexions), `transfert.py` (export et import chiffrés), page d'état des visiteurs, `vues/labo.js`, `invite.js`, `verrou.js`.
- Routes `/api/labo*`, `/api/pieces*`, `/api/sondes*`, `/api/bilan*`, `/api/connexions*`, `/api/confirmations*`, `/api/codes-invites*`, `/api/invite*`, `/api/configuration*` : niveaux relevés route par route ; les visiteurs, le mode Invités, les jetons et les pairs n'y obtiennent rien de nouveau.

### Corrigé
- `GET /api/events` répondait 401 à une session valide : l'interface lit le flux avec `fetch` et son jeton. Le flux n'envoie plus que ce qui change.
- L'écran de verrouillage ne revenait plus après un premier déverrouillage ; la session se ferme maintenant sur la tour.

### Sécurité et fiabilité (audit indépendant, constats A73, puis contre-vérification)
- A73-16 : verrouillage tenu côté serveur (délai sans action, délai « app cachée », 12 h au plus). A73-12, A73-14, A73-15 : aperçu d'import lié à la différence montrée, essai à blanc sans écriture, deux imports refusés.
- A73-01 à A73-05 : journal des connexions borné par catégorie, limiteur à part pour les codes d'invité, budgets des messages d'invités, codes retirés au changement de code PIN.
- A73-07, A73-08 : 14 actions toujours confirmées en deux gestes. A73-09 à A73-11, A73-20 : cibles de sondes refusées ou cachées selon l'appelant.
- A73-06 : le simulateur et les essais ne sortent plus de la machine. A73-13, A73-17 à A73-19 : phrase d'export, mise en page, textes, contrôles.
- Limites connues : non essayé sur un vrai Pi ni dans Safari sur iPhone.

### Tests
- Nouveaux : `1.0.73-lab.py`, `1.0.73-lab.cjs`. Six essais existants prouvent le refus en un geste puis la réussite en deux.

## [1.0.72] — 2026-12-24 — Scène et fun

### Ajouté
- `scene.py` (chat, décors, records des mini-jeux, niveau et séries, bulletin, bilan de l'année, astuces), extensions de `agents.py` (apparence des agents, missions à échéance, mémoire consultable), `scene-tour.js`, `vues/scene.js`, mini-jeux 2048, Paires et Morpion, ambiances sonores synthétisées, joueurs Minecraft en visite, quatre trophées de fiabilité.
- Routes `/api/scene*` : lecture au niveau « lecture », changements au niveau « action », refusées aux visiteurs, au mode Invités, aux jetons et aux pairs.

### Changé
- `src/ui/img/bureaux/decor.png` : l'affiche du mur de gauche est remplacée par une affiche originale.
- Données d'exemple : prénoms et pseudos inventés partout.
- Sur l'écran, une alerte critique et un message passent devant un dialogue ou un jeu resté ouvert.

### Sécurité et fiabilité (relecture indépendante, constats A72)
- A72-01 : `/api/agents*` et `/api/scene*` refusés explicitement à un nœud pair. A72-03 : le décor libre d'un bureau ne part plus dans l'état du mode Invités.
- A72-04 à A72-06, A72-08 : records (durée comptée depuis le début de la partie, effacement), affection du chat à l'abri d'un saut d'horloge, noms d'agents normalisés.
- A72-09 à A72-12 : calques de l'écran (alerte, message, sonnerie, plaque du niveau), page Mémoire à 390 px.
- A72-14 : essais corrigés ; l'essai `1.0.55-bureaux-chat-trophees.mjs` est déterministe.
- Limites connues : non essayé sur un vrai Pi ni un vrai écran ; coût mesuré hors du Pi.

### Tests
- Nouveaux : `1.0.72-scene.mjs`, `1.0.72-scene.py`, `1.0.72-scene.cjs`.

## [1.0.71] — 2026-12-23 — Routines et automatisations

### Ajouté
- `routines.py` (routines : dix actions en liste fermée, heure fixe, marquage pour l'écran et les raccourcis), `automatismes.py` (« si… alors… » : huit déclencheurs, chaîne de causes, budgets), `presence.py` (mode Absent automatique, historique de 30 jours), `pc_auto.py` (sauvegarde de la nuit, réveil et extinction programmés, contrôle « libre ? » par deux commandes fixes), archive séparée des photos du cadre.
- Page `#/routines`, boutons de routines sur l'écran ; permission de raccourci `routines` (décochée).
- Routes nouvelles : créer et modifier sous preuve forte ; lancer selon le marquage de la routine.

### Sécurité et fiabilité (audit indépendant, constats A71, puis contre-vérification)
- A71-15 : le niveau du lanceur suit la chaîne de causes ; action forte derrière un déclencheur extérieur seulement si marquée sous preuve forte ; alerte de sécurité → notification seulement.
- A71-18 : retour au mode d'avant quand Absent a été posé par le départ. A71-01, A71-02, A71-19 : réextinction du PC annulée par toute demande d'allumage ; causes internes sans effet sur les automatisations.
- A71-04 à A71-06 : « libre ? » plus strict (connexions établies, sortie bornée, liste partielle = inconnu). A71-12 : aucune trace de présence hors de l'historique.
- B71-01 à B71-11, B71-14 : traces de présence purgées de tous les journaux ; « occupé » dès qu'un programme tourne dans une session d'utilisateur ; garde de fin sur les deux commandes et IPv6 ; origine connue d'un réveil du PC ; budgets des jetons pour les ricochets ; marque liée aux actions fortes exactes ; réserve de l'heure fixe.
- A71-03, A71-07 à A71-10, A71-13, A71-14, A71-16, A71-17, A71-20, A71-21 : pas de double sauvegarde, budgets écrits sur disque, routine interrompue notée, photos illisibles comptées, réponse réduite pour l'écran, affichage, essais renforcés.
- Limites connues : non essayé sur un vrai PC Windows, un vrai iPhone ni la tour.

### Tests
- Nouveaux : `1.0.71-routines.py`, `1.0.71-routines.cjs`.

## [1.0.70] — 2026-12-23 — Jeux et Minecraft

### Ajouté
- `jeux.py` (page des serveurs de jeu, commandes en liste fermée par `docker exec … rcon-cli`, liste blanche, arrêt quand vide, redémarrage programmé, temps de jeu, alertes), `mondes.py` (archives de mondes, rotation, place vérifiée), `reveil_jeu.py` (écoute du port du jeu pendant la veille, éteinte par défaut).
- Page `#/jeux`, page « Comment rejoindre » de l'écran ; permission de raccourci `jeux` (décochée, démarrer seulement).
- Routes nouvelles : lecture au niveau « lecture », messages au niveau « action », le reste sous preuve forte.

### Sécurité et fiabilité (audit indépendant, constats A70, puis contre-vérification)
- A70-01, A70-03 à A70-05 : réveils comptés sur disque, 6 par jour, origine limitée à la maison et à Tailscale par défaut, écoute fermée avec l'arrêt automatique.
- A70-12 : l'arrêt automatique exige un compte de joueurs lisible et un second contrôle par la console. A70-02, A70-13 : pas de redémarrage sans annonces faites ni sur un serveur qui vient de démarrer.
- A70-08 : `save-on` confirmé après une archive, alerte sinon. A70-14 : garde sur `VERSION=LATEST`, archive avant un changement de version.
- A70-09, A70-10, A70-17, A70-20, A70-22 : verrou pendant la mise à jour groupée, parcours borné du monde, données des pairs validées, adresses lisibles, essais renforcés.
- Limites connues : non essayé avec un vrai Docker ni un vrai serveur Minecraft ; IPv6 non exercé ; l'écoute tourne dans le service principal.

### Tests
- Nouveaux : `1.0.70-jeux.py`, `1.0.70-jeux.cjs`.

## [1.0.69] — 2026-12-23 — Quotidien

### Ajouté
- `courses.py` (liste de courses, permission de raccourci `courses` décochée), anniversaires dans `quotidien.py`, `pomodoro.py`, `ciel.py` (soleil, lune, alertes météo, luminosité selon le soleil), `ics.py` (export RFC 5545), `resume_soir.py`, `calculs.py` (analyseur à la main, sans évaluation).
- Page `#/quotidien`, pages « Courses » et « Pomodoro » de l'écran ; météo sur 7 jours (même requête, champs ajoutés).
- Routes nouvelles : lecture au niveau « lecture », changement au niveau « action » ; refusées sans session, aux jetons hors permission, au relais, aux pairs, au mode Invités.

### Sécurité et fiabilité (audit indépendant, constats A69)
- A69-09 : le résumé du soir ne contient que les types cochés. A69-13 : l'état périodique ne porte plus les listes, seulement des compteurs et une révision par bloc.
- A69-03, A69-04 : le Pomodoro ne remplace que le mode Normal. A69-05, A69-06 : alertes météo dans le fuseau de la ville ; « pluie dans l'heure » abandonnée si elle est retenue plus d'une heure.
- A69-07, A69-08 : la luminosité selon le soleil ne peut que baisser, n'envoie rien à un écran éteint. A69-02 : écritures ambiguës refusées, arrondi commercial. A69-16 : pas d'année de naissance dans le `.ics`.
- A69-01, A69-10 à A69-15 : phrases de la 1.0.68 conservées, horloge fausse, articles multiples par la voix, essais renforcés, affichage à 390 px et 1024 × 600.
- Limites connues : non essayé sur la vraie tour ni sur un vrai iPhone ; coût réseau de la météo calculé.

### Tests
- Nouveaux : `1.0.69-quotidien.py`, `1.0.69-quotidien.cjs`.

## [1.0.68] — 2026-12-23 — Écran vivant

### Ajouté
- `ecran_vivant.py` : message sur l'écran (file bornée), télécommande (page, veille, rallumage, luminosité), carrousel, veilleuse, économiseurs ; `GET/POST /api/ecran-vivant`.
- `tableau.py` : post-it, comptes à rebours, minuteurs favoris ; `GET/POST /api/tableau`.
- `invites.py` : mode Invités filtré par le démon (listes blanches de routes et d'état) ; `GET/POST /api/invites`.
- Carte Wi-Fi : `GET/POST /api/wifi-invite`, `GET /api/wifi-invite/qr` (écran de la tour seul, pendant la fenêtre).
- Raccourcis : permissions `message` et `ecran` (décochées), `POST /api/raccourci/message`, `POST /api/raccourci/veilleuse`.

### Changé
- L'ancien Wi-Fi invités (1.0.18) est remplacé par la carte Wi-Fi : plus de QR permanent ni de QR sur le téléphone, preuve forte pour enregistrer et montrer. Une note le dit une fois dans la page.
- Mot de passe du Wi-Fi invités : 8 à 63 caractères ASCII imprimables.
- Haut de l'accueil de l'écran sans chevauchement de 1024 à 1920.

### Sécurité et fiabilité (audit indépendant, constats A68, puis contre-vérification)
- A68-01 : la veille de la télécommande est un calque, bornée, levée par une alerte critique, une sonnerie ou un message. A68-02 : la carte de rappel reste devant une alerte critique. A68-03 : en mode Invités, les photos se limitent à ce que le cadre joue.
- A68-04, B68-01 : formes fermées pour afficher un message par la voix ; heure, délai, virgule, question et négation bloquent hors deux-points ou guillemets. A68-05, A68-06 : veilleuse et messages d'un jeton bornés ; un message envoyé avec une session passe toujours. A68-07, A68-08 : la fenêtre de la carte part à l'affichage, QR impossible traité proprement.
- B68-02 à B68-06 : budget de veilleuse propre aux jetons et borné par nuit ; un changement de mode ne lève plus la veille ; un pair sans clé prouvée ne déclenche plus d'alerte critique ; « Compris » demande une session ; 2 messages par jeton, 4 au total.
- A68-09 à A68-15 : note de migration, saut d'horloge, textes, carrousel, état réduit du mode Invités, veilleuse allégée, compteur « à distance ».
- Limites connues : non essayé sur un vrai écran ; coût des animations sur le Pi non mesuré.

### Tests
- Nouveaux : `1.0.68-ecran.py`, `1.0.68-ecran.cjs`.

## [1.0.67] — 2026-12-23 — Apps maîtrisées

### Ajouté
- `maitrise.py` : limites de processeur et de mémoire par app (fichier de surcharge `/var/lib/ydz/apps/<app>/limites.yml` généré depuis des listes fermées, épreuve après démarrage), heures d'ouverture, suspension (`compose pause`/`unpause`), santé des apps, alerte `app_suivi`.
- `appsmesures.py` : données réseau par app (compteurs du noyau, 35 jours, `apps-mesures.json`).
- `permissions.py`, `yamlmini.py` : lecture des permissions d'un compose ; accord sous preuve forte quand le catalogue ajoute un accès ; « mettre à jour sans ce nouvel accès ».
- Journal d'une app borné (200 lignes, fin gardée), masqué, 6 lectures par minute ; mise à jour groupée (`POST /api/apps/maj/selection`).

### Non construit
- Démarrage en douceur après une coupure (il aurait retiré à Docker le redémarrage automatique des apps).

### Sécurité et fiabilité (audit indépendant, constats A67)
- Vérifié : sans réglage, mêmes commandes Docker que la 1.0.66 pour les 135 apps.
- A67-01 : l'épreuve d'une limite ignore les services « une fois », compte les redémarrages pendant l'épreuve, garde la limite quand Docker ne répond pas. A67-02, A67-04, A67-10 : clés en ligne contrôlées, `type: bind` toujours jugé comme un dossier de la tour, cibles sensibles, variables multiples, espaces partagés, protections retirées, lignes trop longues refusées.
- A67-03 : deux choix quand un accès est ajouté. A67-05 à A67-12 : surveillance moins coûteuse, horaires qui respectent un arrêt à la main, limite réelle affichée, avis d'un pair bornés, fin du journal gardée.
- Limites connues : non essayé avec un vrai démon Docker ni sur un vrai Pi ; lecteur de permissions comparé à Docker Compose 5.7 seulement.

### Tests
- Nouveaux : `1.0.67-apps.py`, `1.0.67-apps.cjs`.

## [1.0.66] — 2026-12-23 — Diagnostic et santé du Pi

### Ajouté
- `sante.py` : diagnostic en un clic (une vingtaine de contrôles en fils bornés, un à la fois, un par minute) et fichier de diagnostic par liste blanche (`GET /api/sante/fichier`, preuve forte) ; routes `/api/sante*` et `/api/agent/sante*`.
- `materiel.py` : alimentation (`get_throttled`, tension du Pi 5), fiche matériel, paquets système en attente (`apt-get -s`, sans réseau, jamais d'installation). Types d'alerte `alimentation`, `stockage`, `integrite`.
- `sante_stockage.py` : usure, erreurs du noyau, lecture seule, essai d'écriture de 16 Mo à la demande.
- `integrite.py` : référence SHA-256 des fichiers du système par version, contrôle quotidien, acceptation sous preuve forte.
- `journal_service.py`, `masque.py` : journaux des unités YDZ (liste fermée, preuve forte stricte, masquage).
- Agenda de la tour (`GET /api/sante/agenda`) ; page `#/sante`.

### Sécurité et fiabilité (audit indépendant, constats A66)
- A66-01 : alerte d'alimentation seulement pour une sous-tension vue en direct ; une sous-tension en cours reste critique. A66-02 : lecture seule seulement sur un passage observé de `rw` à `ro`. A66-03, A66-05, A66-13 : intégrité (fichiers d'éditeur ignorés, unités en avertissement, référence jamais refaite en silence, pas de contrôle pendant une installation).
- A66-04, A66-06 : un Pi appairé ne peut plus faire réécrire l'état du hub ni inonder les alertes ; une alerte refusée par le budget repart. A66-07 à A66-15 : compte des paquets, masquage, cause du démarrage, disques en veille, robustesse de la page.
- Limites connues : chemins du micrologiciel et attributs SMART non vérifiés sur un vrai Pi ; masquage du journal incomplet par nature ; mémoire d'`apt-get -s` à mesurer sur la tour.

### Tests
- Nouveaux : `1.0.66-sante.py`, `1.0.66-sante.cjs`.

## [1.0.65] — 2026-12-23 — Écran et cadre photo

### Ajouté
- `photos.py` : jour de prise de vue lu avant le retrait des métadonnées et gardé dans l'index seulement ; albums automatiques (mois, année) et 20 albums manuels (`albums.json`) ; `POST /api/photos/albums` ; source du cadre (`cadre_source`) ; vignettes fabriquées par le navigateur, analysées et nettoyées comme les photos (`GET/POST /api/photos/<id>/vignette`).
- Réglage `galerie_ecran` (`cadre` par défaut, `tout`, `eteinte`) : sans session, la liste, les photos, les vignettes et la photo du jour se limitent à la sélection que le cadre joue.
- Interface : `galerie.js` (galerie tactile, trois grandes images au plus), photo du jour dans le rapport du matin, ciel animé en CSS (`fond_anime`).

### Retiré avant publication
- L'option « Inclure les photos du cadre » dans la sauvegarde (constats A65-01, 02, 04, 06, 07) : reportée, sous forme d'archive séparée.

### Sécurité et vie privée (audit indépendant et contre-vérification, constats A65)
- A65-03 : galerie de l'écran filtrée par le démon ; changer la source du cadre ou ce réglage demande le code. Un album vide ou introuvable ne retombe jamais sur toutes les photos.
- A65-05 : plus aucune photo entière chargée comme vignette. A65-08, A65-09 : noms d'albums, dates d'usine refusées, toucher sous une alerte critique, débit des demandes d'albums.
- B65-01 à B65-04 (contre-vérification) : le rattrapage des vignettes ne part plus seul à distance ; aide exacte quand aucun code n'est choisi ; ligne de journal juste ; adresses versionnées sur l'écran.
- Limites connues : rien n'a été mesuré sur le vrai Pi (fluidité de la galerie et du ciel animé) ; la fabrication des vignettes n'a pas été essayée sur Safari.

### Tests
- Nouveaux : `1.0.65-cadre.py`, `1.0.65-cadre.cjs`.

## [1.0.64] — 2026-12-23 — Rapports et historique

### Ajouté
- `rapport.py` : rapport de la semaine (semaine ISO, 8 gardées, type d'alerte `rapport_semaine`, annonce le lundi dès 08:00 et jusqu'au mercredi si la tour était éteinte), 13 mois gardés (état v2, migration sans perte), champ `an_dernier` ; `GET /api/rapport/semaine`.
- `journal_alertes.py` : journal des alertes dans `/var/log/ydz/alertes.jsonl` (500 entrées ou 90 jours, écritures groupées hors du verrou des alertes, rotation atomique) ; `GET /api/alertes` (filtres en listes fermées, limite 100, décalage 500).
- Interface : `graphes-rapport.js` (graphiques SVG), vue d'impression A4, export CSV, `vues/alertes.js`.
- `quotidien.py` : compte des rappels affichés, faits, manqués.

### Sécurité et fiabilité (audit indépendant, constats A64)
- A64-01 : l'annonce est écrite sur le disque avant l'envoi. A64-02 : le journal n'est jamais vidé par une horloge fausse. A64-03 : une entrée illisible n'empêche plus l'écriture des autres.
- A64-04 à A64-12 : moyenne de température au plafond, périodes gardées après un saut d'horloge, annonce rattrapée, paramètre `limite`, relecture sans boucle, journal sans adresses ni titres de rendez-vous, lecture bornée et sans suivre de lien (`System.append`).
- Limites connues : recul bref de l'horloge (compteurs rangés dans la période d'avant) ; horloge en avance de plus de 90 jours pendant plus d'une heure.

### Tests
- Nouveaux : `1.0.64-rapports.py`, `1.0.64-rapports.cjs`.

## [1.0.63] — 2026-12-12 — Vie quotidienne

### Ajouté
- `lib/ydz/quotidien.py` : rappels récurrents et datés (20 au plus, carte jusqu'à « Fait », sonnerie et notification de type `rappel` en option) ; `GET/POST /api/quotidien`. Rendez-vous locaux dans `agenda.py`.
- `horloge.py` : lever de soleil avant un réveil (`aube` 0, 10, 20, 30 min).
- `modes.py` : modes Vacances (alertes renforcées par `modes.renforcer`, fin automatique vers Absent) et Travail.
- `musique.py` : pause sur alerte critique, volume de nuit (éteint par défaut), morceau en cours sur l'écran.

### Sécurité et fiabilité (audit indépendant, constats A63)
- A63-01 : un jeton de raccourci ne change aucun mode pendant Vacances. A63-02 : la sonnerie d'un réveil rallume toujours l'écran. A63-03 : fin de Vacances vers Absent, rien ne se rallume. A63-04 : une échéance « déjà vue » dans le futur est ramenée au présent (rappels et réveils).
- A63-05 à A63-14 : Travail laisse passer nœud, température et disque ; rendez-vous locaux jamais envoyés aux agents ; pause musique seulement pour les alertes matérielles acceptées ; débit sur les réglages de la musique ; notifications de rappel groupées ; essais 1.0.57 et 1.0.59 rétablis.
- Limites connues : l'arrêt du lever de soleil ne survit pas à un redémarrage du service ; en mode économie, une mise à jour peut attendre 14 jours pendant des vacances.

### Tests
- Nouveaux : `1.0.63-quotidien.py`, `1.0.63-quotidien.cjs`.

## [1.0.62] — 2026-12-12 — Fiabilité

### Ajouté
- `lib/ydz/processus.py` : les 8 processus les plus gourmands (deux lectures de `/proc/<pid>/stat`, nom court seulement, jamais la ligne de commande), part par app ; `GET /api/processus` (lecture), calcul à la demande.
- `lib/ydz/montages.py` et `apps.py` : chemin réel des dossiers d'apps vérifié avant chaque démarrage et toutes les 15 min (ferme B60-09). Trois gravités : mène dans l'état du démon (arrêt, refus, alerte critique) ; contient l'état (alerte) ; autre écart (alerte douce une fois si le chemin réel a changé).
- `sauvegarde.py` : alerte sans sauvegarde depuis N jours (`alerte_jours`, 7), comptes rendus des 10 derniers contrôles, mode dégradé « disque du PC plein », archives nommées à la seconde.
- `majydz.py`, `apps.py` : place vérifiée avant mise à jour (refus 507 avant de commencer).
- `reseau.py` : mesure de débit repoussée quand la tour n'est pas au calme (`reseau_controle.calme`, au plus 24 h).

### Modifié
- Interface : `/api/apps` relu toutes les 5 s seulement sur la page Apps (sinon une fois par minute et à chaque fin de tâche) ; animations en pause pendant la veille ; scène arrêtée quand elle est cachée.
- Ménage des sauvegardes : la dernière vérifiée n'est jamais effacée avant qu'une plus récente soit vérifiée.

### Sécurité (audit indépendant et contre-vérification, constats A62)
- A62-01 : une app déjà installée n'est arrêtée que si un montage mène dans l'état du démon. A62-02, A62-06 : besoin de place calculé pour la plus grosse mise à jour, pas la somme. A62-05 : le mode dégradé ne peut plus rester bloqué. A62-04, A62-07 à A62-11 : raison publiée par les nœuds, relecture forcée, un seul contrôle de fond, réponse d'un pair filtrée.
- Limite connue (A62-03) : le contrôle regarde le chemin, pas ce que Docker a réellement monté ; un conteneur root qui écrit dans `/srv/ydz` garde une fenêtre de course.
- B62-01 à B62-04 (contre-vérification) : dossier de données devenu un lien jugé sans exemption ; attente de 45 s dans une tâche (disque qui se réveille) ; un même chemin réel signalé une seule fois ; ménage avant envoi seulement si la dernière sauvegarde vérifiée est encore sur le PC.

### Tests
- Nouveaux : `1.0.62-fiabilite.py`, `1.0.62-fiabilite.cjs`.

## [1.0.61] — 2026-12-12 — Raccourcis Siri et parler à la tour

### Ajouté
- `lib/ydz/raccourcis.py` : jetons de raccourci (256 bits, montrés une fois, seule l'empreinte SHA-256 est gardée, 8 au plus, permissions par jeton, création sous preuve forte). `POST /api/raccourci/<action>` avec `Authorization: Bearer` pour une liste fermée : `etat`, `mode`, `minuteur`, `minuteur_arreter`, `musique`, `reveiller_pc`, `parler`. Verrou des jetons faux séparé de celui du code PIN, alerte de type `raccourci` (budget par canal), journal à libellés fixes.
- « Parler à la tour » : phrases simples comprises par règles ; `POST /api/parler` en session ; permission `agents` facultative (`agents.lancer_mission(question=…)`, question entre marqueurs de données, jamais publiée).
- `GET/POST /api/raccourcis` (gestion), `vues/raccourcis-siri.js`, `vues/parler.js`, entrée dans la palette, démonstration.

### Sécurité (audit indépendant, constats A61)
- A61-01 : questions et refus n'exécutent rien ; une action demande une forme complète et courte.
- A61-02 : chaque réponse de l'équipe est notifiée. A61-03 : question dictée non publiée, entre marqueurs de données, budgets par jeton et par jour.
- A61-04 : le jeton est comparé d'abord ; les verrous ne visent que les jetons faux. A61-05 : `etat` ne dit le mode qu'avec la permission `mode`.
- A61-06 : minuteur d'au moins 60 s, 6 créations par minute ; un jeton n'annule que les minuteurs lancés par raccourci et ne coupe pas un réveil. A61-08 : en-tête `Authorization` au format exact.
- Limites connues : jeton en clair sur `http://forge.local` ; pas d'expiration automatique (mention après 6 mois).

### Tests
- Nouveaux : `1.0.61-raccourcis.py`, `1.0.61-raccourcis.cjs`. `1.0.55-bureaux-chat-trophees.mjs` : cas A4 stabilisé.

## [1.0.60] — 2026-12-06 — Cadre photo, rapport du mois, alerte code PIN

### Ajouté
- `lib/ydz/photos.py` : cadre photo. `GET/POST/DELETE /api/photos` (un fichier par requête, corps brut, 12 Mo, 25 millions de pixels, 500 photos, 2 Go, débit par client). Type reconnu aux octets (JPEG, PNG, WebP), structure parcourue sans décodage, métadonnées retirées par liste blanche (orientation gardée), nom = empreinte, écriture atomique sans suivre de lien. Dossier `/var/lib/ydz/cadre-photo` (0700), exclu de la sauvegarde. Réglages `cadre_*` dans `maison.py`.
- `lib/ydz/rapport.py` : cumul mensuel (fonctionnement, redémarrages, température, sauvegardes, mises à jour, alertes, apps, agents, appareils inconnus) sous la clé `rapport`, 12 mois, écriture au plus une fois par jour ; `GET /api/rapport` ; alerte de type `rapport` le 1er du mois.
- `auth.AlertesPin` et type `pin` dans `notifs.TYPES` (budget à part, jamais retenu par le mode Cinéma) : alerte au verrouillage du code PIN.
- Interface : `vues/photos.js`, `vues/rapport.js`, cadre sur l'écran de la tour, démonstration.

### Sécurité (audit indépendant et contre-vérification, constats A60)
- A60-01 : dossier des photos sorti de `/srv/ydz` (monté par les apps) ; `apps.check_settings` refuse tout chemin sous l'état du démon.
- A60-02 : lectures en `O_NOFOLLOW | O_NONBLOCK` avec `S_ISREG` vérifié sur le descripteur ; `resume()` sans disque ni verrou.
- A60-03 : le verrou d'un canal et le premier passage en critique sont toujours annoncés.
- A60-04 à A60-09 : revalidation avant de servir, reconstruction d'index bornée, liste blanche de segments et de blocs, rapport robuste à l'horloge qui recule, ménage des fichiers temporaires.
- B60-01 à B60-06 (contre-vérification) : aucune migration depuis `/srv/ydz` ; dossier créé par le démon et contrôlé par `fstat` ; index validé champ par champ, toute erreur mène à une reconstruction ; une photo n'est servie ou adoptée que si son nom est l'empreinte de son contenu nettoyé.
- B60-07 : budget d'alertes `pin` par canal. B60-08 : un mois « futur » est reporté sur le mois réel. B60-09 : `check_settings` compare aussi le chemin réel.
- Limite connue : le chemin réel des dossiers d'apps est vérifié à la validation, pas à chaque démarrage du conteneur.

### Tests
- Nouveaux : `1.0.60-photos-rapport.py`, `1.0.60-photos-rapport.cjs`.

## [1.0.59] — 2026-12-06 — Données 4G et modes en un bouton

### Ajouté
- `lib/ydz/donnees.py` : compteur de trafic de la tour (`/sys/class/net/…/statistics`, un relevé par minute, cumuls par jour, mois et période ; écriture au plus une fois par heure), forfait et alertes à 80 % et 100 % (type `donnees`), mode économie (`eco`, `eco_auto80`, `eco_debit`) lu par `reseau.py`, `majydz.py`, `infos.py`, `agenda.py`, `maison.py`, `agents.py`. `GET/POST /api/donnees`.
- Cadence de la mesure de débit réglable (1 h, 6 h, 1 jour, jamais).
- `lib/ydz/modes.py` : modes `normal`, `nuit`, `absent`, `cinema` (`GET/POST /api/mode`), durée facultative, réglages mémorisés et restaurés, survie au redémarrage.
- Interface : `vues/donnees.js`, boutons de mode sur l'accueil et l'écran, palette, bandeau d'économie.

### Sécurité (audit indépendant, constats A59)
- A59-01 : alerte « YDZ OS en attente » de type `maj_ydz`, notée après un envoi accepté, répétée tous les 3 jours, jamais retenue ; garde-fou : installation à 04:00 au-delà de 14 jours si `auto_nuit` est allumé.
- A59-02 : liste fermée de types jamais retenus par le mode Cinéma ; file persistée (`mode_retenues`), les « info » évincées avant les « warn ».
- A59-03 : économie automatique une fois par période, sans effet quand le compteur inclut le réseau local (`eco_auto80_local` pour forcer).
- A59-04 à A59-11 : vérification relancée en sortant de l'économie, début de mode futur, nom d'interface, réglage touché à la main non restauré, alertes non rejouées, listes fixes hors de `/api/etat`, échappement, verrou.
- À regarder : aucun type d'alerte `pin` n'existe dans `notifs.py` (les verrouillages du code PIN ne partent pas vers le téléphone ; antérieur à cette version).

### Corrigé
- `majydz.status()` : la taille d'une version pas encore téléchargée était toujours vide.

### Tests
- Nouveaux : `1.0.59-donnees-modes.py`, `1.0.59-donnees-modes.cjs`.

## [1.0.58] — 2026-12-06 — Suivi : appareils, clé Tailscale, sauvegarde vérifiée

### Ajouté
- **Appareils** (`voisins.py`) : statut `connu` et `prevenir` ; `POST /api/appareils/<mac>`, `/reconnaitre-tout`, `/reglages` sous preuve forte dès qu'un code est choisi ; alerte « appareil inconnu » au plus une fois par jour ; alertes de présence (5 appareils, départ après 10 minutes, type `presence`).
- **Clé Tailscale** (`acces.py`) : `Self.KeyExpiry` lu dans l'appel `tailscale status` existant, publié dans `acces.cle` ; alertes à 14 jours, 3 jours et moins de 24 h (type `cle_tailscale`, paliers persistés).
- **Sauvegarde vérifiée** (`sauvegarde.py`, `sysapi.py`) : empreinte SHA-256 à l'envoi ; relecture par `smbclient get`, déchiffrement et lecture en flux de l'archive sans extraction ; `POST /api/sauvegarde/verifier` ; `verifiee`, `verif_raison` dans l'état.
- Interface : page Réseau (inconnus en haut), panneaux Accès à distance et Sauvegarde, accueil, rapport du matin, démonstration.

### Sécurité (audit indépendant et contre-vérification, constats A58)
- A58-01, A58-22 : relecture sous `prlimit --fsize=N --core=0`, copie effacée au dépassement. A58-02 : état « annulée » sans relance. A58-03 : oublier un appareil reconnu ou suivi demande la preuve forte.
- A58-04, 05, 20, 21, 24 : `lister_tar`, lecteur tar en flux (octets chiffrés et décompressés bornés, en-têtes PAX validés et `size=` appliqué, CRC gzip vérifié, aucun nom gardé), 30 minutes au plus.
- A58-06 : alerte après 3 jours sans vérification aboutie. A58-07 : une alerte « inconnus » par balayage, budget `voisins` à part. A58-08 : clé expirée affichée et alertée, paliers stables. A58-09, 23 : chiffrement SMB décidé par `smbclient --help`. A58-10 : ménage du dossier de travail au démarrage, 0700. A58-11 : `/api/etat` ne publie que le nombre d'inconnus.

### Tests
- Nouveaux : `1.0.58-suivi.py`, `1.0.58-suivi.cjs`.

## [1.0.57] — 2026-12-06 — Minuteur, réveil, rapport du matin

### Ajouté
- `lib/ydz/horloge.py` : 3 minuteurs et 5 réveils au plus (clé `horloge`), `GET/POST /api/horloge` (actions `minuteur`, `minuteur_annuler`, `reveil_regler`, `reveil_supprimer`, `arreter`, `repeter`, `regler`), bloc `horloge` dans l'état ; sonnerie de 3 minutes au plus ; l'écran est rallumé pendant une sonnerie (`screen.activity()`, `/run/ydz/ecran-nuit`) ; alerte optionnelle (type `horloge`).
- `maison.py` : réglages `matin_actif`, `matin_debut`, `matin_fin` ; heures validées jusqu'à la fin de la chaîne.
- Interface : `horloge.js` (panneau, pastille, sonnerie par-dessus tout, cloche synthétisée), `vues/matin.js` (rapport du matin, calculé depuis l'état publié), accueil, palette, réglages, démonstration.

### Sécurité (audit indépendant, constats A57)
- A57-01 : budgets de notifications séparés (`crit`, `warn`, `info`, `horloge` : 6 par heure). A57-02, A57-08 : le nom ne part que dans `texte_envoi`, neutralisé ; libellés fixes au journal.
- A57-03 : la page du matin en rotation ne montre que des résumés ; réglage `matin_detail` (éteint par défaut).
- A57-04 : quatre rallumages de l'écran par heure au plus la nuit. A57-05 : 30 actions qui écrivent par minute et par client (429). A57-06 : échéance monotone des minuteurs, réveil manqué journalisé. A57-07 : réglages et état abîmés repris sur leurs défauts.

### Tests
- Nouveaux : `1.0.57-horloge.py`, `1.0.57-horloge.cjs`.

## [1.0.56] — 2026-12-06 — Missions programmées, mémoire des agents

### Ajouté
- **Missions programmées** (`agents.py`, `hub.py`) : au plus 3 programmes `{tache, heure, jours, actif, notifier}` (`agents_programmes`), déclenchés par la boucle du hub (fenêtre d'une minute en heure locale, jour écrit avant le lancement, une mission programmée par heure au plus, saut si l'équipe est occupée, jamais de rattrapage) ; 5 derniers passages par programme ; alerte optionnelle (type `agents`, `notifs.py`). `POST /api/agents` actions `programme_regler`, `programme_supprimer` sous preuve forte dès qu'un code est choisi.
- **Mémoire des agents** : 5 dernières tâches par agent et 5 missions (`agents_memoire`, écriture différée groupée `State.set_plusieurs`) ; rappel borné et neutralisé ajouté aux messages du modèle ; actions `memoire_effacer`, `memoire_regler`.
- Interface (`vues/agents.js`, `vues/reglages.js`, `ydz.css`, `demo.js`) : section « Missions programmées », dialogues, mémoire par agent et de l'équipe, réglage général.

### Sécurité (audit indépendant, constats A56)
- A56-01 : `texte_alerte` retire tout lien (`://`, `www.`, domaine nu) du texte envoyé à ntfy/Discord. A56-02 : heure et identifiant validés jusqu'à la fin de la chaîne.
- A56-03 : pas de lancement programmé sans trace écrite sur le disque (`State.set_plusieurs` relance l'erreur). A56-04 : dernier lancement programmé gardé à part (`agents_programmes_dernier`).
- A56-05 : le détail du résultat ne va que dans l'envoi ; alertes récentes et journal gardent un libellé fixe. A56-06 : souvenirs de 7 jours au plus, pas de recopie du rappel.
- A56-07 : mémoire écrite au plus une fois par minute. A56-08 : état abîmé toléré. A56-09 : preuve forte pour changer le modèle d'une API en ligne. A56-11 : tâche d'un programme limitée à 600 caractères.
- Limites connues : homoglyphes dans un rappel ; une horloge reculée d'un jour peut relancer une mission.

### Tests
- Nouveaux : `1.0.56-programmes-memoire.py`, `1.0.56-programmes-memoire.cjs`.

## [1.0.55] — 2026-12-06 — Le chat, les bruitages, les trophées

### Ajouté (interface seulement)
- `bureaux.js`, `vues/accueil.js` : appui sur le chat (réveil, ronron, sur le dos, bouderie après 5 appuis en 6 s) et sur un agent (bulle d'état) ; zone d'appui de 44 px au moins, un glissement ne compte pas. Deux poses de plus dans `img/bureaux/chat.png`.
- `bureaux-sons.js` (nouveau) : neuf bruitages synthétisés (Web Audio), éteints par défaut, bouton haut-parleur, `localStorage` `ydz_bureaux_sons` ; jamais avant un geste, page cachée, veille ou mode nuit de l'écran ; trois sons au plus ; volume de la musique (`musique.js` : `volumeMusique`).
- `bureaux-trophees.js` (nouveau) : huit trophées calculés depuis l'état publié, retenus par appareil (`ydz_bureaux_trophees`) ; tableau d'honneur dans la scène, dialogue de la liste. Icônes `trophy` et `heart`.
- Démonstration : `?demo=1&trophees=1`.

### Tests
- Nouveaux : `1.0.55-bureaux-chat-trophees.mjs`, `1.0.55-bureaux-sons-trophees.cjs`.

### Sécurité
- Interface pure : audit par relecture (aucune requête nouvelle, textes échappés, stockage local relu comme une donnée douteuse).

## [1.0.54] — 2026-12-06 — La scène vit avec la maison

### Ajouté (interface seulement : `bureaux.js`, `bureaux-paroles.js`, `vues/accueil.js`, `demo.js`)
- Météo aux fenêtres d'après `affichage.meteo` (pluie, forte pluie, orage avec éclairs, neige, brouillard, nuages, clair) ; jour et nuit d'après `affichage.nuit.lever` / `.coucher`. Sans météo : ambiance inchangée.
- Décors de saison : sapin et guirlande (décembre), citrouille (15 octobre – 2 novembre), plantes en fleurs (printemps), ventilateur (été).
- Signes de la tour : lueur et réplique à 75 °C (retour sous 72 °C), colis si une mise à jour attend, voyant de l'imprimante pendant une sauvegarde. Mouvement réduit respecté.
- Démonstration : `?demo=1&meteo=…&saison=…&tour=…&theme=…`.

### Tests
- Nouveau : `1.0.54-bureaux-ambiance.mjs` (19 vérifications, données hostiles comprises).

### Sécurité
- Interface pure lisant l'état existant : audit par relecture (aucune requête nouvelle, aucune insertion HTML, données vérifiées).

## [1.0.53] — 2026-12-06 — Le terminal se répare depuis l'appli

### Ajouté
- `lib/ydz/terminal.py` : état du terminal web (unité, binaire, `is-active`, port 7681 en local), `relancer()` (`reset-failed` puis `restart`), `installer()` (seulement si aucune unité `ydz-terminal` n'existe, y compris hors de `/etc` : `apt-get install ttyd` si besoin, unité livrée `systemd/ydz-terminal.service`, `enable --now`), `journal()` (20 lignes nettoyées). Commandes fixes, aucune valeur du client.
- Routes : `GET /api/terminal` (lecture), `POST /api/terminal/relancer` (preuve forte dès qu'un code est choisi), `POST /api/terminal/installer` et `GET /api/terminal/journal` (preuve forte).
- Page Terminal (`vues/terminal.js`, `ydz.css`, `demo.js`) : carte de diagnostic à la place du cadre blanc, boutons Relancer, Installer, Voir le journal, Vérifier.

### Sécurité (audit indépendant, constats A53)
- A53-01 : `ok` seulement si l'unité est active ET le port répond ; l'installation coupe le service `ttyd.service` du paquet (même port).
- A53-03 : une relance à la fois, 10 s entre deux. A53-04 : `/usr/bin/ttyd` testé précisément. A53-05 : `DPkg::Lock::Timeout=120`. A53-06 : la sortie d'apt ne va plus dans le journal de la tâche. A53-07 : marques de direction et contrôles C1 retirés du journal. A53-08 : la relance fait aussi `enable`.
- Limite connue (A53-02) : ttyd écoute sur toutes les interfaces (réseau local et Tailscale), jamais publié sur Internet.

### Tests
- Nouveaux : `1.0.53-terminal.py`, `1.0.53-terminal.cjs`.

## [1.0.52] — 2026-12-06 — Flash info entre les musiques

### Ajouté
- `lib/ydz/infos.py` : titres d'un flux RSS/Atom parmi une liste fermée (franceinfo, Le Monde, France 24), en mémoire seulement ; HTTPS, redirections vérifiées (même domaine, trois au plus), 512 Ko au plus, aucune déclaration de type ni entité, profondeur et éléments bornés, 20 titres de 200 caractères ; une récupération à la fois, 30 min entre deux réussites, seulement si quelqu'un écoute.
- `GET/POST /api/infos` (`regler`, `actualiser`) ; `musique.py` : action `flash`, `voix` dans le rapport de l'écran.
- Interface (`musique.js`, `vues/reglages.js`, `ydz.css`, `demo.js`) : jingle, lecture par `speechSynthesis`, bandeau si l'appareil n'a pas de voix, réglages.

### Sécurité (audit indépendant, constats A52)
- A52-01, A52-02 : cadence tenue par source (`tentatives`) : 30 min après une réussite, 5 min après un échec, même sans titre en mémoire et même en changeant de source ; plancher global de 60 s inchangé.
- A52-03 : `System.http_brut(..., echeance=)` : durée totale de lecture bornée (30 s pour un flux).
- A52-04, A52-05 : résultat jeté si le flash a été éteint entre-temps ; place rendue si le fil ne peut pas démarrer.

### Tests
- Nouveaux : `1.0.49-infos-demon.py`, `1.0.49-flash.cjs`, `1.0.52-infos-cadence.py`.

## [1.0.51] — 2026-12-06 — Mission d'équipe

### Ajouté
- **Mission d'équipe** (`lib/ydz/agents.py`) : `lancer_mission`, `executer_mission`, `annuler_mission`, `effacer_mission`, `mission_publique`. 2 à 6 agents libres, une ou deux capacités de lecture par membre, N + 1 appels au modèle, 600 s au plus, annulation vue entre deux appels. `POST /api/agents` actions `mission`, `mission_annuler`, `mission_effacer` ; `mission` dans l'état des agents.
- Page Agents (`vues/agents.js`, `ydz.css`, `demo.js`) : bouton, carte de mission, démonstration `?demo=1&mission=1`.
- Scène (`bureaux.js`, `bureaux-paroles.js`, `vues/accueil.js`) : grand post-it rayé, réunion au tableau, coches, fête d'équipe, décrochage.
- Ce que les membres lisent et les notes remises au rapporteur sont marqués comme des données (même règle que 1.0.49, G3-05).

### Sécurité (audit indépendant, constats A51)
- A51-01, A51-02 : un seul fil vivant par agent (`fils`, `gens`) ; `annuler` change la génération, le fil d'une tâche annulée n'écrit plus rien et ne rappelle pas le modèle ; `assigner` refusé (409 `occupe`) tant que ce fil vit.
- A51-03 : `assigner` refusé tant que le fil d'une mission annulée attend le modèle ; une mission n'enrôle pas un agent dont le fil vit.
- A51-04 : `neutraliser()` retire des données lues et des notes toute imitation des marqueurs et de « Demande de Justin ».
- Limites connues : le délai de 600 s est vérifié entre deux appels (A51-05) ; réglages du cerveau lus au début de la mission (A51-07).

### Corrigé
- Notes PDF 1.0.49 et 1.0.50 : numéros de version erronés dans trois phrases.

### Tests
- Nouveaux : `1.0.48-mission.py`, `1.0.48-mission.cjs`, `1.0.48-bureaux-mission.mjs`, `1.0.51-agents-fils.py`.
- `1.0.39-bureaux-patron.mjs` C1 : seuils abaissés (tirage au sort non semé, échec occasionnel).

## [1.0.50] — 2026-12-06 — Code PIN pour le Wi-Fi

### Sécurité
- `node.py` : nouvelle garde `exiger_preuve_forte_si_pin` (preuve forte dès qu'un code PIN est choisi). Appliquée à `wifi/connecter`, `wifi/oublier` et `wifi/radio` quand il coupe la radio. `wifi/scan` et rallumer restent libres.
- `node.py` : preuve forte pour changer le serveur du Canal Claude (`/api/agents`, action `canal` avec `serveur`) (A49-06).
- `node.py` : preuve forte (si un code est choisi) pour changer le nom d'hôte de la tour (`/api/general/nom`, `hote`) (A50-01).
- `notifs.py` : `_hotes_labo()` ne retient que le hub et les pairs `verifie` (A50-02).
- `notifs.py`, `agents.py` : `Notifs.hote_permis()` revérifie l'hôte du serveur ntfy avant chaque envoi d'alerte et chaque relevé du Canal (A49-06).

### Tests
- Nouveau : `1.0.50-wifi-canal.py` (W1-W8, R1-R2, L1, K1-K3, N1-N4).
- `1.0.49-durcissement.cjs`, `1.0.49-donnees.cjs` : mode nuit coupé dans le hub simulé.

### Sécurité
- Audit indépendant : aucun contournement ; A50-01 et A50-02 corrigés. Limites connues : double résolution DNS entre le contrôle et l'envoi (A50-03, il faut le code pour choisir le serveur) ; un état illisible au démarrage repart sans code (A50-04, accès physique requis).

## [1.0.49] — 2026-12-03 — Durcissement après l'audit complet

### Sécurité — apps (`lib/ydz/node.py`, constats G4)
- Preuve forte pour `installer` et `reglages` de **toute** app (routes hub et agent), plus seulement celles qui touchent à l'hôte ; pour `desinstaller` avec `supprimer_donnees` ; pour le journal d'une app.
- Réglages secrets d'une app rendus en clair seulement avec la preuve forte ; pour une app absente du catalogue, toutes les valeurs sont masquées sans elle (A49-05, `apps.py`).
- Stockage : preuve forte pour `stockage/confirmer` (formatage, miroir) et `stockage/samba/mot-de-passe`, routes hub et agent (A49-03).

### Sécurité — accès et serveur (`auth.py`, `server.py`, `hub.py`, `node.py`, `notifs.py`, `visiteur.py`, `activite.py`, constats G1)
- Essais du code PIN verrouillés **par canal** (écran, relais, réseau) ; essai réservé avant le calcul ; `X-Forwarded-For` du relais cru seulement dans le tailnet ; signatures antérieures au démarrage refusées (`Node.demarre`).
- Serveur (A49-02) : une requête qui annonce un corps non lu (hors `/api/`, origine refusée, GET, méthode non permise) reçoit `Connection: close` ; `Transfer-Encoding` (même vide), `Content-Length` en double ou non numérique, et lignes d'en-tête mal formées (`headers.defects`) refusés en 400 ou connexion fermée (A49-10).
- Espace visiteurs (A49-11, `visiteur.py`) : connexion fermée quand une requête annonce un corps.
- Canal des essais (A49-01) : « relais » ne vaut que pour l'écoute dédiée au relais (`ctx["relais"]`) ; des en-têtes de relais sur le port web restent comptés « réseau ».
- Serveur : échéance globale de 10 s pour les en-têtes et le keep-alive, 8 connexions par adresse, places réservées au loopback ; en-têtes `Cross-Origin-Resource-Policy` et `Permissions-Policy`.
- Preuve forte pour : accepter un Pi, régler l'API en ligne des agents (la clé est effacée quand l'adresse change), ouvrir l'espace visiteurs, activer ou couper les adresses HTTPS, changer la destination des notifications, inclure les données des apps dans la sauvegarde.
- Aucune redirection suivie vers le modèle en ligne, les pairs et les candidats à l'appairage.
- Serveur ntfy (notifications, Canal Claude) : hôte public exigé, Pi du labo permis.
- `/api/taches`, `/api/appairage`, `/api/ecran`, `/api/ventilo`, `/api/minecraft` au niveau « lecture » ; `pin_court` retiré de `/api/auth` anonyme.
- Journal d'activité : refus agrégés par client et par minute, écritures disque plafonnées.
- Espace visiteurs : ménage des entrées périmées, budgets séparés, IPv6 compté par /64.
- Badge : nom du port validé avant le script de programmation (G2-03).

### Sécurité — données venues de l'extérieur (`maison.py`, `voisins.py`, `agenda.py`, `minecraft.py`, `bluetooth.py`, `majydz.py`, `agents.py`, interface, constats G3)
- Météo : nombres finis et bornés, listes vérifiées, ville nettoyée ; la boucle « maison » survit à une erreur de mise à jour.
- Appareils du réseau : 512 au plus, oubli à 90 jours des appareils sans nom choisi, 16 nouveaux par balayage, écritures d'état limitées.
- Agenda : dépliage par liste, lignes bornées, occurrences calculées depuis la fenêtre utile, vue en cache 60 s ; `GET /api/agenda` ne rend l'adresse complète qu'avec la preuve forte.
- Minecraft : textes et nombres bornés, échéance globale, toute erreur = hors ligne.
- Bluetooth : champ en double ignoré, nom nettoyé. Notes de version : 8 Ko au plus avant analyse.
- Agents : résultat d'une capacité remis au modèle comme une donnée lue ; le texte des réglages dit ce qui part vers une API en ligne.
- Interface : champs des autres nœuds dans « Mises à jour » échappés ou ramenés à un nombre (A49-04) ; `esc()` sur les identifiants et valeurs affichés, `lienWeb()` (http(s) seulement), `frame-src` de la CSP limité à l'hôte de la requête.

### Corrigé
- **Agents** : la capacité `etat_tour` appelait une propriété comme une fonction et répondait toujours « indisponible ».
- **Agenda** : une série commencée il y a plus de 800 jours n'apparaissait plus.
- `?demo=1` n'efface plus le jeton enregistré ; une adresse mal encodée ne casse plus la page.

### Tests
- Nouveaux : `1.0.49-pin-apps.py`, `1.0.49-durcissement.py` et `.cjs`, `1.0.49-donnees.py` et `.cjs`, `1.0.49-audit.py` (constats A49 de l'audit indépendant). `1.0.45-preuve-forte.py` suit le nouveau comportement (D4 : 401).

### Sécurité
- Corrections issues de l'audit complet (quatre auditeurs), puis audit indépendant de cette version, en simulation, sur une copie : constats A49-01 à A49-05, A49-10 et A49-11 corrigés (contre-vérification derrière un relais Go de la bibliothèque standard), A49-06 et A49-07 (revérification de l'hôte à chaque envoi, horloges à l'anti-rejeu) reportés.

## [1.0.48] — 2026-12-03 — Correctif de sécurité : réglages des apps

### Sécurité (`lib/ydz/apps.py`) — constat G2-01 de l'audit complet
- `check_settings` refusait l'apostrophe et le retour à la ligne dans un réglage, pas la barre oblique inverse : dans le `.env` (lignes `CLE='valeur'`), elle protégeait l'apostrophe fermante et la ligne suivante était relue par Docker Compose comme une autre variable. Un réglage pouvait ainsi en remplacer un autre, validé par ailleurs (dossier monté), pour une app installable sans preuve forte.
- `valeur_env_sure` : ni apostrophe, ni barre oblique inverse, ni caractère de contrôle, ni fin de ligne Unicode ; utilisée par `check_settings`.
- `env_text` : dernier rempart, refuse d'écrire une clé ou une valeur qui ne se relit pas à l'identique (clé `^[A-Za-z_][A-Za-z0-9_]*$`).
- Variables internes `YDZ_HOTE`, `YDZ_IP`, `YDZ_TZ` : forme vérifiée, valeur neutre sinon.

### Tests
- `securite/regression/1.0.48-env-apps.py` (relecture du `.env` avec la règle de Compose : cas de l'audit, 20 000 tirages fixés, 135 apps).

## [1.0.47] — 2026-12-03 — Des questions toutes prêtes pour les agents

### Ajouté (interface)
- `vues/agents.js` : quatre questions toutes prêtes par carte (`IDEES`, action `ag-idee`), envoyées par la route existante des tâches ; cinq dernières étapes affichées au lieu de trois. `ydz.css` : `.ag-idees`.

### Corrigé
- **Scène** (`ui/js/bureaux.js`, `piloterChat`) : devant le balai, un chat qui vient de se poser sur un plateau (bond terminé, pas encore installé) saute d'abord au sol avant de filer au panier ; il partait à pied à travers le bureau (défaut de la 1.0.41).
- **Apps** (`lib/ydz/apps.py`) : `PULL_TIMEOUT` = 7200 s pour `docker compose pull` (installation et mise à jour), au lieu de 1800 ; délai dépassé → erreur `docker_delai` avec un message clair.
- **Catalogue** : SFTPGo publie 8091 (au lieu de 8090, port de l'espace visiteurs), Nginx Proxy Manager 8843 (au lieu de 8443, port Funnel de l'espace visiteurs). `demo-catalogue.js` aligné.

### Tests
- Nouveaux : `1.0.47-bureaux-chat-balai.mjs` (tirages fixés), `1.0.47-agents-idees.cjs`, `1.0.47-apps-delai.py`, `1.0.47-catalogue-ports.py`.
- Stabilisés : `1.0.44-bureaux-chat.mjs` (CH2, seuil de visites aléatoire) et `1.0.41-bureaux-postit.mjs` (PI8b, attente du retour au calme portée à 8000 images).

### Sécurité
- Auto-audit (pas de route, pas de droit nouveau).

## [1.0.46] — 2026-12-02 — Les agents vont au bout de leur réponse

### Corrigé (démon, `lib/ydz/agents.py`)
- **Retours à la ligne** : `nettoyer` retirait les `\n` de la sortie du modèle et des résultats des capacités. « phrase, puis `OUTIL: x` à la ligne » n'était plus reconnu (`RE_OUTIL` attend un début de ligne) et passait pour la réponse finale ; les listes arrivaient collées au modèle. Nouveau `nettoyer_lignes` (chaque ligne nettoyée, lignes vides retirées), utilisé pour la sortie du modèle, les capacités et le résultat.
- **Boucle** (`executer_tache`) : le dernier des `MAX_ITER` tours est réservé à la réponse (`CONCLURE` joint au dernier résultat ; aucune capacité exécutée à ce tour ; `sans_outil` garde ce que le modèle a écrit d'autre) ; une capacité déjà lue n'est pas relancée (`DEJA_LU`) ; une demande d'aide sans aucune consultation est renvoyée une fois vers les capacités (`REGARDE_DABORD`) ; une réponse vide n'est plus une réponse (`REPONSE_VIDE`).
- `RE_OUTIL` tolère la mise en forme (gras, tiret, accent grave) ; le nom reste vérifié contre la liste blanche.
- Consignes au modèle : exemple complet, « ne renvoie pas la question », cinq phrases au plus, jamais un chiffre non reçu.
- `TACHE_TIMEOUT` 90 → 240 s, `MODELE_TIMEOUT` 120 s. Message `modele_absent` : la commande passe par le conteneur.

### Ajouté
- Capacité `mises_a_jour` (lecture de `majydz.status()` et `hub.maj_apps()`, sans vérification ni réseau).
- Interface : `.ag-resultat p { white-space: pre-line }` ; la note des réglages du cerveau donne la commande avec `sudo`.

### Sécurité
- Auto-audit (pas de route, pas de droit nouveau, liste blanche inchangée dans son principe). Tests : `securite/regression/1.0.46-agents.py`.

## [1.0.45] — 2026-12-02 — Le code PIN protège la tour, la musique se pilote du téléphone

### Sécurité (démon : `auth.py`, `server.py`, `node.py`, `apps.py`)
- **Preuve forte** : envoyer un paquet (`/api/maj/paquet`, refus avant lecture du corps), revenir en arrière (`/api/maj/annuler`), changer le code (`/api/auth/pin`, ancien code exigé), installer ou régler une app qui a des droits sur l'hôte, changer la destination de la sauvegarde ou lire « Préparer le PC » exigent une session PIN (ou la CLI root), y compris depuis l'écran local. L'installation des mises à jour officielles (index du dépôt, SHA-256) reste possible depuis l'écran sans code.
- **Séparation des jetons** : l'écran ne reçoit plus qu'un jeton dérivé (HMAC) du jeton maître ; le maître est tiré à nouveau une fois (témoin `jeton-local.separe`), l'ancienne copie est effacée, l'écran est relancé. Comparaisons en temps constant.
- **Apps à droits sur l'hôte** (`apps.touche_hote`, champ `hote` du catalogue) : la décision ne repose plus sur les seuls drapeaux `socket_docker`/`privilegie` mais sur le compose lui-même — réseau, espaces ou périphériques de l'hôte, capacités, tout montage d'un chemin de l'hôte écrit en dur (hors horloge en lecture seule). Une app inconnue du catalogue est refusée sans code. Réglage de périphérique : sous `/dev`, sans `..`.
- Changer le code ne laisse plus de session ouverte quand le nouveau code est refusé.
- Audit indépendant (lecture seule sur une copie, essais en simulation) : publiable sous réserve ; la réserve (apps à droits sur l'hôte) est corrigée dans cette version.

### Corrigé (`acces.py`)
- **Adresses HTTPS** : `tailscale serve` n'écoute plus sur le port des apps (il le prenait avant Docker au redémarrage). Un port HTTPS à part par app dans 18400–18799, stable, jamais un port publié par une app ni un port système ; cibles `127.0.0.1` uniquement ; jamais `funnel`. Les anciennes règles « même port » sont retirées une seule fois (témoin `acces_migre_145`), avec une alerte.

### Ajouté
- **Musique de la tour pilotée à distance** : `lib/ydz/musique.py`, routes `GET/POST /api/musique` (`regler`, `suivant`, `choisir`, `rapport` réservé à l'écran), état `musique_tour` persistant, bloc `musique` dans `/api/etat`, `ecran` dans `/api/auth`. Interface (`ui/js/musique.js`) : « Jouer sur : Cet appareil | L'écran de la tour » ; l'écran de la tour démarre l'audio sans geste et suit l'état du démon.

### Tests
- `securite/regression/1.0.45-preuve-forte.py`, `1.0.45-acces.py`, `1.0.45-musique-demon.py`, `1.0.45-pin-ecran.cjs`, `1.0.45-musique-tour.cjs`.

## [1.0.44] — 2026-12-02 — Le chat ne traverse plus les bureaux

### Corrigé (interface, `ui/js/bureaux.js`)
- **Le chat à pied sur un bureau** (essai `C2` de la suite 1.0.39, intermittent) : `piloterPatron` interrompt le chat qui venait vers le bureau où il va aider ; si le chat était déjà en plein bond (`vol`), sa file était vidée, il se posait sur le plateau sans y être installé (`sur` < 0), puis `piloterChat` le faisait repartir à pied depuis là. Désormais, un chat posé hors de son nœud sans être installé redescend d'un bond (`A.sauter`) vers ce nœud.
- Tests : `securite/regression/1.0.44-bureaux-chat.mjs` (CH1 reproduit le cas — il échoue sur la 1.0.43 —, CH2 endurance).

### Sécurité
- Interface seule (auto-audit) : aucun fichier du démon modifié, aucune route, aucun appel réseau, CSP inchangée.

## [1.0.43] — 2026-12-02 — Les agents de l'appli Claude travaillent dans le bureau du patron

### Changé (interface, `ui/js/bureaux.js`)
- **Agents distants** (`visite`) : ils ne prennent plus un poste debout (`POSTES_VISITEURS`, supprimé) ; ils vont à `patron-dedans` et y disparaissent (`cabinet`, `entrerAuCabinet`). La porte du patron s'ouvre aussi pour eux (entrée, et sortie via `sort`), et ils sont dessinés dans l'embrasure comme le patron.
- **Bulle à la porte** (`BULLE_PORTE`) : un visiteur dans le bureau du patron « parle » par la porte — « Travail en cours… », puis `nom : étape` — une seule bulle à la fois (`monde.portePris`).
- Tâche finie ou visiteur retiré de la liste : `sortirDuCabinet`, salut, sortie par la porte vitrée. Reprise d'une tâche : retour au bureau du patron. Affichage direct (page cachée, mouvement réduit) : posé dans le bureau du patron, invisible.
- Tests : `securite/regression/1.0.43-bureaux-cabinet.mjs`.

### Sécurité
- Interface seule (auto-audit) : aucun fichier du démon modifié, aucune route, aucun appel réseau, CSP inchangée. Les données des agents distants restent nettoyées et bornées (`texte`, `propre`, `couleurSure`, 8 au plus).

## [1.0.42] — 2026-12-02 — Une petite musique chill en fond

### Ajouté (interface)
- **Musique de fond** : `ui/js/musique-partitions.js` (partie pure : 30 morceaux déterministes à partir d'une graine — tonalité, tempo 60–88, grille d'accords, mélodie, basse, batterie —, file mélangée sans répétition, courbe de volume) et `ui/js/musique.js` (moteur Web Audio : nœuds standards, réverbération et bruit calculés, passe-bas, compresseur, limiteur ; contrôleur unique ; mini-panneau ; banc d'essai `_banc`).
- Commandes : bouton dans l'en-tête (`cadre.js`) et dans la signature de l'écran de la tour (`vues/accueil.js`), mini-panneau (`main.js`), section Réglages → Musique (`vues/reglages.js`). Deux icônes (`volume-1`, `touche`).
- Réglages par appareil (`localStorage`, clé `ydz_musique`) : éteinte par défaut, volume 30 %. Le contexte audio n'est créé que sur un geste ; reprise au premier geste après rechargement ; suspendu en pause. Pas de musique dans l'aperçu encadré de l'écran de la tour.
- Tests : `securite/regression/1.0.42-musique-partitions.mjs`, `1.0.42-musique-bout-en-bout.cjs`.

### Connu
- Après un rechargement automatique de l'écran de la tour, la musique attend un appui (le kiosque autoriserait la reprise sans geste : choix laissé à Justin).
- Non vérifié : son réel sur la tour, charge du Pi 5 en lecture, Safari sur iPhone.

### Sécurité
- Interface seule (auto-audit) : aucun fichier du démon modifié, aucune route, aucun appel réseau, aucune ressource externe, CSP inchangée. Noms échappés (`esc`), index de morceau validé (entier 0–29), réglages relus avec contrôle de type.

## [1.0.41] — 2026-12-02 — Post-it, poubelle, ménage et gamelles : les Bureaux s'animent

### Ajouté (interface, `ui/js/bureaux.js`)
- **Le post-it d'une tâche** : agent qui passe à `travaille` → le patron sort coller au tableau un post-it de la couleur de l'agent (`monde.commandes`, `planCollage`) ; l'agent vient le prendre, le pose contre son écran (`POSTIT_BUREAU`), travaille, puis le froisse et le lance dans la poubelle (`lancer`, `monde.jets` ; une fois sur cinq, raté : du papier par terre).
- **Le tableau du décor est vide** : `decor.tableau_vide` retire les post-it dessinés (seule retouche du décor ; égalité au pixel près vérifiée hors de l'intérieur du tableau). `POSTIT.places` : douze places sur deux rangées.
- **Poubelle** (`CORBEILLE`, `corbeille.png` : la corbeille du décor de Justin) entre la fontaine et l'imprimante ; boules de papier (`boule`).
- **Saleté** (`SALE`, `monde.saletes`, bornée à 6, une par endroit) : traces de pas et taches sur les vitres (de temps en temps), flaque (après un verre d'eau, une fois sur deux), papier (lancer raté, feuille d'imprimante).
- **Homme de ménage** (`MENAGE`, `ETAPES_MENAGE`) : déclenché par poubelle pleine, trois taches ou gamelle vide ; poubelle, gamelles, taches de proche en proche (serpillière, aspirateur, ou chiffon devant la fenêtre), plumeau, balai, sortie. `menage.png` : balai, plumeau, étincelles, serpillière, aspirateur, chiffon.
- **Gamelles du chat** (`GAMELLES`, `gamelles.png`) : eau et croquettes, quatre niveaux ; le chat y va (`repas`), les niveaux baissent d'un quart.
- **Le chat de Justin** : `sources/chat-justin.png`, repris case par case dans `chat.py` ; cases de 128 × 80 ; panier agrandi. `VERSION_IMAGES` passe à 3.
- Démo : une tâche dure une demi-minute (avant 3 s), pour que la scène ait le temps de la montrer.
- Tests : `securite/regression/1.0.41-bureaux-postit.mjs`.

### Connu
- Essai `C2` de la suite 1.0.39 (le chat ne marche jamais sur un bureau) : échoue environ une fois sur huit, déjà en 1.0.40 — le chat traverse parfois le plateau d'un bureau pendant quelques images. Corrigé en 1.0.44.

### Sécurité
- Interface seule (auto-audit) : aucun fichier du démon modifié (le paquet, cumulatif, contient ceux de la 1.0.40 à l'identique : le démon redémarre à l'installation), aucune route, aucun appel réseau, CSP inchangée. Couleurs validées (`couleurSure`), collections bornées.

## [1.0.40] — 2026-12-01 — À chaque agent son personnage, et l'écran qui se recharge tout seul

### Ajouté
- **Choix du personnage de chaque agent** : `perso.sprite` (entier 0–23, jamais 20, le patron) accepté par `Agents.configurer`, renvoyé dans `/api/etat`. Le sélecteur de l'éditeur (page Agents, bouton palette), en place mais masqué depuis la 1.0.38, s'affiche. Migration au démarrage : les agents existants reçoivent le personnage de leur bureau (`PERSONNAGES_DEFAUT`), un nouvel agent un personnage libre (`personnage_libre`).
- **La scène des Bureaux en haut de la page Agents** (`ui/js/vues/agents.js`, `sceneBureaux`) : même hôte `bureaux-canvas` que sur l'écran de la tour, pris en charge par le cycle de vie unique de `vues/accueil.js` (créée quand l'hôte apparaît, arrêtée quand il disparaît ou que la page est cachée). Proportions du décor, 64 % de la hauteur de la fenêtre au plus ; bouton « agrandir » (plein écran en `position: fixed`, réduit par le même bouton, Échap ou un changement de page). Deux icônes ajoutées à la planche (`agrandir`, `reduire`).
- **Rechargement automatique de l'écran de la tour** (`ui/js/veille-version.js`) : quand la version annoncée par `/api/etat` change, l'écran attend 12 s, interroge `/api/ping` et vérifie que la nouvelle interface est servie, puis se recharge — une fois par version, quatre fois par heure au plus, en attendant qu'aucune fenêtre ne soit ouverte et qu'on ne touche plus l'écran (dix minutes au plus ; sans attendre en mode affichage).
- **`apres.sh`** : script d'après-installation (root, unité systemd détachée). En venant d'une version < 1.0.40, il programme `systemctl try-restart ydz-kiosk.service` 25 s plus tard — l'ancienne interface ne sait pas se recharger. `outils/paquet.py` ne l'accepte que s'il est identique à `src/apres.sh` et affiche son empreinte.
- Tests : `securite/regression/1.0.40-demon.py`, `1.0.40-apres.py`, `1.0.40-veille-version.mjs`, `1.0.40-bout-en-bout.cjs`.

### Corrigé
- **`Agents.configurer` n'écrivait pas sur le disque** : `State.get` rend l'objet vivant, et `State.set` ne sauvegarde que si la valeur diffère — modifiée en place, elle ne différait jamais. `creer`, `configurer`, `supprimer` travaillent sur des copies, sous un verrou d'équipe (`verrou_equipe`) : deux modifications simultanées ne s'écrasent plus.
- **Demi-caractère (substitut isolé) dans un nom** : `State._save` et les réponses HTTP/SSE levaient `UnicodeEncodeError`, ce qui bloquait l'enregistrement et coupait le flux d'état. Retiré à l'entrée (`INTERDITS`), refusé en 400 par `_api`, et l'écriture comme l'envoi ont un repli.
- **Démarrage** : `assurer_roster()` tolère un état abîmé (fiches qui ne sont pas des objets, identifiants vides) et une écriture impossible ; `annuler` sur un agent inconnu répond 404 ; `CanalClaude.verifier` ne laisse plus sortir d'exception.

### Sécurité
- Audit indépendant (lecture seule sur une copie, preuves en bac à sable) : feu vert sous réserve de cinq constats (A40-01 à A40-05), tous corrigés et couverts par les tests ci-dessus. Aucune nouvelle route, aucun port, CSP inchangée. `apres.sh` ne lit que `manifeste.json` posé par l'installeur (version validée par motif strict), fixe son `PATH`, sort toujours en 0.

## [1.0.39] — 2026-12-01 — Le patron, le chat et des bulles qui parlent

### Ajouté
- **Le patron (Claude)** : le personnage n° 20 de la planche (« Chapeau »). Son bureau est derrière la porte du mur de droite, sous l'horloge ; quand un agent est coincé (erreur d'abord, sinon question), la porte s'ouvre (le battant glisse le long du mur), il sort, se place à droite de l'agent, puis rentre. Réseau de chemins : allée de droite et une place « patron » devant chaque bureau, à lui seul (`ui/js/bureaux.js`).
- **Bulles en texte** (`ui/js/bureaux-paroles.js`) : ce que le démon donne dans `/api/etat` — tâche, dernière étape, résultat (la question d'un agent en `besoin_aide`, le message d'une `erreur`) — est dit en toutes lettres : conversation agent coincé / patron, étape annoncée quand elle change, « Terminé ! », « Fait : … » au tableau, activité des agents distants, visites entre collègues (on parle de la tâche finie s'il y en a une, sinon on papote). `maj()` reçoit un contexte (`tour` : ok / warn / crit) pour que le papotage n'affirme rien de faux sur la tour.
- **Le chat du bureau** et son panier (`ui/img/bureaux/chat.png`, dessiné par `design/agents-scene/outils/chat.py` — ce n'est pas un dessin de Justin) : dort dans son panier (surtout la nuit), se promène, saute sur le bureau d'un agent assis pour se faire caresser, se frotte aux jambes.
- Goutte d'eau en couleurs dans la bulle de la fontaine.
- `securite/regression/1.0.39-bureaux-patron.mjs` : patron (sortie, retour, priorité, image fixe), paroles, chat, données hostiles, endurance.

### Modifié
- En 1.0.38, c'était un collègue libre qui se levait pour aider : c'est maintenant le patron. La boîte de dialogue le fait parler (« X a besoin d'un coup de main… j'arrive ! »).
- Les étiquettes de nom sont dessinées sous les bulles : rien ne passe devant ce qui se dit.
- Le personnage au chapeau n'est plus proposé dans le sélecteur de personnages (toujours masqué tant que le démon ne renvoie pas `perso.sprite`).
- `VERSION_IMAGES` passe à 2 (masque des vitres, chat). Le décor, lui, ne change pas : `decor.png` reste le dessin de Justin au pixel près, et `decor.py` le vérifie désormais à chaque fabrication.

### Corrigé
- **Porte vitrée** : ceux qui entrent ou sortent marchaient sur le haut du cadre ; le linteau est redessiné par-dessus eux, ils passent dessous.
- **Vitres le soir et la nuit** : la bonbonne de la fontaine était retirée du masque des vitres par un rectangle (la vitre autour restait « de jour ») et les coins de ciel enfermés derrière la plante de la bibliothèque n'étaient pas atteints. `decor.py` délimite la bonbonne par son contour et reconnaît ces coins à leur couleur.

### Connu
- L'écran de la tour ne se recharge pas tout seul après une mise à jour d'interface, et `Agents.configurer` n'écrit pas tout de suite sur le disque : corrigé en 1.0.40.

### Sécurité
- Interface uniquement : aucun fichier de `lib/` ni de `bin/` dans le paquet, aucune nouvelle route, CSP inchangée. Les textes venus du démon passent par `propre()` / `court()` (chaîne seulement, caractères de contrôle et marques invisibles retirés, 70 caractères au plus) et sont dessinés avec `fillText` — jamais insérés dans le DOM ; cache des bulles borné (40). Le patron et le chat ont des identifiants que les données ne peuvent pas porter (`e:…`, `d:…`). Auto-audit rigoureux + tests de régression au vert.

## [1.0.38] — 2026-12-01 — Les Bureaux de Claude sur tes dessins

### Modifié
- **Écran Agents entièrement refait sur les dessins de Justin** : son décor (`ui/img/bureaux/decor.png`, identique au pixel près) et ses 24 personnages (`agents.png` : détourage par inondation depuis le trait de contour, marche 4 directions obtenue en ne déplaçant que les jambes). Les images sont fabriquées par `design/agents-scene/outils/construire.py` à partir de `design/agents-scene/sources/`.
- **Moteur réécrit** (`ui/js/bureaux.js`) : agents assis sur une chaise, de dos, face à leur écran (écrans animés selon l'état) ; déplacements sur un réseau d'allées (jamais sur un bureau, deux files par couloir) avec tri en profondeur ; fontaine, tableau à post-it, bibliothèque, imprimante, visites entre collègues ; entraide quand un agent est bloqué ; confettis et post-it à la fin d'une tâche ; agents de l'appli Claude et recrues qui entrent par la porte vitrée ; horloge à l'heure, nuit/aube/soir par les fenêtres, lueur des écrans, neige en décembre.
- **Rendu net** : le canvas est dessiné à la taille exacte de l'écran, proportions du décor conservées ; qualité abaissée d'elle-même si la machine ne suit pas ; image fixe avec `prefers-reduced-motion`.
- **Éditeur d'un agent** (page Agents, icône palette) : aperçu animé du personnage à la place des réglages peau / cheveux / vêtements / accessoire, sans effet sur des personnages dessinés. Les valeurs déjà enregistrées sont renvoyées telles quelles au démon.

### Ajouté
- **Un portrait par agent** dans le panneau « Équipe d'agents » et sur les cartes de la page Agents (`ui/img/bureaux/portraits.png`). Chaque agent a le personnage de son bureau.
- **Choix du personnage prêt côté interface, masqué** : le sélecteur des 24 personnages n'apparaît que si le démon renvoie `perso.sprite` (entier de 0 à 23) pour ses agents. Le démon de cette version ne le fait pas : la partie serveur (validation, migration des équipes existantes) sort en 1.0.39, après son audit indépendant.
- `outils/paquet.py` : fabrique le paquet cumulatif, son empreinte et l'entrée d'index, et le fait relire par le lecteur de la tour.
- `securite/regression/1.0.38-bureaux-scene.mjs` : données malformées, volume hostile, endurance, personne sur un bureau, personne coincé.

### Corrigé
- La boîte de dialogue annonçait toujours « Docteur » comme aidant ; elle nomme maintenant l'agent qui se lève réellement (même règle que la scène).
- Index des paquets : titres des versions 1.0.35 à 1.0.37 (ils valaient « ## Ajouté »).

### Connu
- L'écran de la tour (kiosque) ne se recharge pas tout seul après une mise à jour d'interface : il faut le relancer (Réglages → Écran → « Afficher le curseur de la souris », ou redémarrage de la tour). Prévu en 1.0.39.
- `Agents.configurer` n'écrit les réglages d'un agent sur le disque qu'au prochain enregistrement d'autre chose (fiche modifiée sur place, `State.set` la voit inchangée). Corrigé dans la partie serveur de la 1.0.39.

### Sécurité
- Interface uniquement : aucun fichier de `lib/` ni de `bin/` dans le paquet (le démon ne redémarre pas), aucune nouvelle route, CSP inchangée (`img-src 'self' data:`), six images PNG servies par le serveur statique existant. Données d'agents assainies avant dessin (noms tronqués à 24 caractères, couleurs `#RRGGBB` strictes, états en liste blanche, 6 agents + 8 agents distants + 24 personnages au plus) ; aucun `innerHTML`/`eval` ajouté, gabarits échappés ; caches bornés, rien ne s'accumule quand l'écran est caché. Auto-audit rigoureux + tests de régression au vert.
- L'audit indépendant de la partie serveur (choix du personnage) n'a pas pu se terminer le 2026-12-01 : cette partie est retirée du paquet et reportée en 1.0.39.

## [1.0.37] — 2026-11-30 — Favoris d'apps + barre du bas épurée

### Ajouté
- **Favoris d'applications** : une étoile sur chaque carte du catalogue épingle l'app en tête de liste. Choix propre à l'appareil (localStorage). L'étoile est **toujours visible sur téléphone** (tactile) et **affichée au survol sur PC** (souris), via `@media (hover)`.

### Modifié
- **Barre de navigation du bas (téléphone) allégée** : Accueil, Apps, Stockage, Réseau, Réglages + une loupe (palette). Les autres pages (Historique, iPhone, Terminal, Agents) restent accessibles via la loupe/les raccourcis. Sur PC, le menu reste complet. Corrige aussi le débordement introduit en 1.0.36.

### Sécurité
- Interface uniquement : favoris en localStorage (liste d'identifiants plafonnée), clic sur l'étoile sans navigation (preventDefault), aucune nouvelle route serveur. Auto-audit (XSS/injection) au vert.

## [1.0.36] — 2026-11-30 — Historique dans le menu

### Ajouté
- **Historique au menu** : l'écran de courbes 24 h / 7 jours (température, processeur, mémoire, réseau, disque — et pour la tour : consommation, ventilateur, Wi-Fi) rejoint le menu de gauche, entre Réseau et Agents. Il n'était jusqu'ici accessible que depuis la fiche d'un nœud. Déjà aligné avec le raccourci `g h` et la palette.

### Sécurité
- Interface uniquement : entrée de menu vers une vue existante (1.0.12) lisant la route `/api/historique` déjà en place. Aucune nouvelle route. Auto-audit au vert.

## [1.0.35] — 2026-11-30 — Les Bureaux de Claude, nouvelle version

### Modifié
- **Écran Agents** : décor repensé en open space lumineux (d'après une direction visuelle) — sol carrelé clair, deux fenêtres à rais de lumière, bibliothèque, tableau d'équipe à post-it (EN COURS / FAIT), horloge, fontaine à eau, imprimante, double porte vitrée d'entrée, affiche YDZ, pots blancs, mugs et papiers sur les bureaux. Thème jour/nuit conservé (nuit chaude et tamisée, ciel étoilé, lueur de lampe).
- Comportement inchangé : agents pilotés par les vraies données, file à la machine à café, réunions, confettis, déplacements du directeur, collision entre corps.

### Sécurité
- Interface uniquement : dessin sur `<canvas>` à partir des données agents déjà fournies, aucune nouvelle route serveur, aucun `eval`/`innerHTML`, aucun accès réseau. Nombre d'agents borné, décor pré-rendu une seule fois (perf Pi 5 inchangée). Auto-audit au vert.

## [1.0.34] — 2026-11-30 — Couleur d'accent

### Ajouté
- **Réglages → Apparence** : couleur d'accent de l'interface au choix (Terracotta par défaut, Ambre, Sauge, Azur, Lilas, Rose), appliquée partout. Choix propre à l'appareil (localStorage), retenu d'une session à l'autre ; l'écran de la tour garde sa couleur par défaut.

### Sécurité
- Interface uniquement : couleur validée contre une liste fermée, valeurs CSS en dur, aucune nouvelle route. Auto-audit au vert.

## [1.0.33] — 2026-11-30 — Raccourcis clavier

### Ajouté
- **Navigation au clavier** : `g` puis une lettre pour changer de page (`g a` Accueil, `g s` Stockage, `g r` Réseau, `g c` Agents, `g h` Historique, `g o` Réglages…), `?` pour l'aide, `/` ou Ctrl/Cmd+K pour la palette. Jamais actif dans un champ de saisie, un dialogue ouvert ou sur l'écran de la tour. Complète la palette de la 1.0.32.

### Sécurité
- Interface uniquement, libellés en dur, aucune donnée externe ni nouvelle route. Auto-audit (XSS/injection) au vert.

## [1.0.32] — 2026-11-30 — Palette de commandes

### Ajouté
- **Palette de commandes (Ctrl/Cmd + K)** : une recherche instantanée pour sauter vers n'importe quelle page, application installée ou section de réglages. Filtrage insensible aux accents, navigation au clavier (↑↓ / Entrée / Échap), et un bouton « Rechercher » dans le rail pour la découvrir au doigt. 100 % interface, aucune donnée serveur nouvelle.

### Sécurité
- Ajout purement additif côté interface : tous les noms affichés passent par `esc()`, aucune nouvelle route serveur, et une URL d'app n'est ouverte que si elle est bien `http(s)://`. Auto-audit (XSS/injection) au vert.

## [1.0.22] – [1.0.31] — 2026-11-29/30 — Écran, kiosque, agents

Série de correctifs et d'améliorations (chaque version auditée avant publication, notes détaillées dans [`paquets/notes/`](paquets/notes/)) :

### Corrigé
- **Écran de la tour noir** (1.0.22–1.0.24) : bac à sable Chromium inutilisable sur trixie (`--no-sandbox`), résolution d'hôtes et egress réseau verrouillés sur localhost sans casser `127.0.0.1`.
- **Disque saturé** (1.0.27) : la télémétrie Chromium (`BrowserMetrics`) gonflait jusqu'à ~50 Go → purge automatique (timer systemd toutes les 10 min) + nettoyage profond à l'installation.
- **CPU à 100 %** (1.0.30) : les instances du kiosque s'empilaient à chaque redémarrage (jusqu'à 19 Chromium en parallèle) car elles échappaient au périmètre du service → on tue désormais l'ancien avant/après chaque (re)démarrage, sans jamais toucher les conteneurs Docker (filtre au namespace de l'hôte).

### Ajouté
- **Aperçu « Voir l'écran de la tour »** (1.0.25–1.0.26, 1.0.28, 1.0.31) : un retour en direct de l'écran HDMI dans l'appli, qui remplit le PC et pivote sur téléphone portrait.
- **Écran Agents refait — « Les Bureaux de Claude »** (1.0.29) : bureaux cloisonnés, agents avec un corps (collision + file d'attente au café), petits événements (confettis, réunion, un chat), piloté par l'état réel des agents.
- **Choix de page fixe sur l'écran** (1.0.24) : afficher en continu une page plutôt que le défilement.

### Sécurité
- Audit offensif avant **chaque** version (sous-agent dédié, lecture seule, PoC en conteneur jamais contre un hôte réel). Plusieurs failles trouvées et corrigées avant publication, notamment le kill du kiosque qui aurait touché des conteneurs Docker en uid 1001 (1.0.30) — corrigé par restriction au namespace de l'hôte. Tests de régression archivés dans [`securite/regression/`](securite/regression/).

## [1.0.21] — 2026-11-22 — Gestion du disque

### Ajouté
- **Répartition du disque système** dans l'onglet Stockage : ce qui occupe la place, poste par poste (apps/conteneurs Docker, sauvegardes de paquets, cache apt, journaux, cache Docker inutilisé, reste).
- **Bouton « Libérer de l'espace »** (niveau action, PIN/écran local) avec aperçu de ce qui sera récupéré avant confirmation : purge Docker **inutilisé seulement** (jamais les apps actives), suppression des vieilles sauvegardes (garde les N récentes), apt clean, vacuum des journaux.
- **Garde-fous** : alerte disque à deux niveaux (≥85 % / ≥95 %) et **réserve d'espace** (~1,5 Go) pour qu'une mise à jour OTA puisse toujours s'installer ; une installation d'app est refusée tôt si le disque est trop plein.

### Sécurité
- Tout tourne en root : actions destructrices réservées au niveau action, jamais au réseau anonyme, avec aperçu + confirmation. `sys.run` toujours en liste (pas de shell) ; prune Docker à sous-commandes fixes (jamais `-a`/`rm`/`down`) ; suppressions limitées aux sous-dossiers horodatés de `/var/lib/ydz/sauvegardes/` (pas de « .. », pas de symlink suivi).
- **Attaque menée avant publication** (axée sur les suppressions) : aucune suppression hors zone, aucune injection, aucun accès anonyme, aucun plantage du démon — prouvé par PoC. Une faiblesse mineure (A-21-01) corrigée + deux durcissements. 453 tests au vert.

## [1.0.20.1] — 2026-11-22 — Correctif Canal Claude

### Corrigé
- **Canal Claude** : erreur « too many values to unpack » qui empêchait la lecture du flux ntfy (le code ne déballait que 2 valeurs sur les 3 renvoyées). Les agents signés de l'appli Claude peuvent de nouveau s'afficher sur l'écran de la tour.

### Sécurité
- Rétablit un comportement déjà audité (affichage seul, signature HMAC obligatoire). Contrôle offensif ciblé sur le chemin remis en service : flux malformé, signatures forgées et flot massif rejetés sans planter. Test de non-régression ajouté — 421 tests au vert.

## [1.0.20] — 2026-11-22 — iPhone Bluetooth

### Ajouté
- **Notifications de l'iPhone sur l'écran de la tour** (affichage seul) par Bluetooth LE : ANCS pour les notifications iOS (app, titre, texte), AMS pour la musique (titre, artiste, lecture/pause).
- **Télécommande musique** (précédent / lecture-pause / suivant) derrière le code PIN.
- Section **iPhone** dans les Réglages et nouvelle page sur l'écran (affichée seulement si activée).

### Sécurité
- Tout ce qui vient de l'iPhone est traité comme **hostile** : nettoyage (contrôle/invisibles/bidi), bornes, troncature, file limitée à 20 ; rien n'est exécuté ni interprété comme HTML.
- Notifications, musique et **adresse MAC** restent **privés** : jamais servis au réseau anonyme ; commandes musique réservées à l'accès « action ».
- **Attaque menée avant publication — A-20-01 corrigée avant publication** : seule faiblesse trouvée (la validation d'adresse Bluetooth acceptait un saut de ligne final — sans impact réel, argument de liste jamais passé à un shell). Corrigée (validation stricte). Les 4 points sensibles vérifiés par preuves. 420 tests au vert.

### Limites connues
- Le lien BLE réel (ANCS/AMS) n'a pas pu être testé sur matériel ici : marqué **expérimental**. Répondre à une notification est impossible (restriction iOS).

## [1.0.19] — 2026-11-22 — Agents

### Ajouté
- **Agents assistants** (menu « Agents ») : une petite équipe de « mini-Claude » à qui confier une tâche en français ; suivi de leur travail (en attente → travaille → terminé / besoin d'aide / erreur).
- **Cerveau au choix** : en local via l'app **Ollama** (rien ne sort de la tour) ou une **API en ligne** (adresse + clé, rangée comme un secret).
- **« Les Bureaux de Claude »** : 4ᵉ page pixel-art de l'écran de la tour, dessinée entièrement en code — mur des tâches, agents qui bossent, bulles d'état (… ? ! ✓), le directeur (Claude) qui vient aider un agent bloqué, pauses café, ambiance jour/nuit, thème de Noël en décembre. Personnalisation poussée (noms, couleurs, accessoires, personnalités).
- **Canal Claude** (ntfy signé) : voir en direct, sur l'écran, les agents que Claude fait tourner pour toi dans l'appli.

### Sécurité
- Un modèle de langage **ne peut jamais prendre la main sur le Pi** : liste fermée de lecteurs seulement, tout outil inconnu ou dangereux est refusé, chaque tâche est bornée (délai, allers-retours, taille).
- Le Canal Claude est un **simple affichage** : transport public traité comme hostile, signature HMAC obligatoire (fraîche et jamais vue), textes échappés/bornés/nettoyés, rien n'est exécuté.
- **Attaque menée avant publication — A-19-01 corrigée avant publication** : une adresse d'API en ligne piégée (réseau local, loopback, métadonnée) aurait pu faire exfiltrer la clé « Bearer » vers un hôte interne. Corrigé : l'adresse doit viser Internet, vérifiée à l'enregistrement **et** juste avant chaque appel (anti re-pointage DNS). 391 tests au vert.

## [1.0.18.1] — 2026-11-22 — Correctif Internet (IPv4)

### Corrigé
- « GitHub injoignable » alors qu'Internet marche : les box qui annoncent une IPv6 non fonctionnelle bloquaient les téléchargements. La tour utilise désormais l'IPv4 en priorité (mises à jour, agenda, météo, débit, Pi-hole).

## [1.0.18] — 2026-11-22 — Perso

### Ajouté
- **Agenda du jour** sur l'écran (calendrier iCloud public, lecture seule), **rappels du jour**, et un **QR code Wi-Fi invités** à faire scanner pour se connecter sans taper le mot de passe.

### Sécurité
- Attaque menée avant publication : un lien d'agenda piégé pouvait faire interroger le réseau local du Pi (SSRF). Corrigé : l'agenda ne vise que des adresses publiques. Le mot de passe du Wi-Fi n'est jamais réaffiché ; le QR n'est visible que si tu l'actives.

### Corrigé
- Écran de verrouillage : le clavier du code était coupé en orientation paysage / petite fenêtre — il tient désormais en entier.

## [1.0.17] — 2026-11-22 — Catalogue d'applications

### Ajouté
- Un vrai magasin d'applications : **plus de 130 applications** (Immich, Jellyfin, Plex, les *arr, Grafana, Paperless, Mealie, Forgejo, Ollama…) avec recherche, catégories, filtres et une fiche détaillée par app (à quoi ça sert, pour qui, difficulté, mémoire, ce que ça remplace).

### Sécurité
- Attaque menée avant publication : deux correctifs. Une faille grave d'installation (certaines apps pouvaient monter tout le disque du Pi via un chemin piégé) — le confinement sous `/srv/ydz` s'applique à tout réglage de dossier. Le catalogue, qui révélait les adresses internes des nœuds, passe derrière le code.
- Les apps à droits étendus (socket Docker, réseau hôte, USB) sont signalées avant l'installation.
- Inclut le correctif écran de la 1.0.16.1.

## [1.0.16.1] — 2026-11-22 — Correctif urgent (écran)

### Corrigé
- **Écran du Pi noir** après le durcissement du 1.0.15 : labwc et Chromium ne pouvaient plus écrire leur dossier de travail. Dossier toujours inscriptible + dossier d'exécution autorisé. À installer à la main.

## [1.0.16] — 2026-11-22 — Espace visiteurs

### Ajouté
- Un **espace visiteurs** séparé pour les amis : adresse et état des serveurs de jeu, état de la tour, sans rien de l'administration. Bouton « Créer un serveur » présent mais désactivé (« Bientôt »).
- Éteint par défaut. Dans Réglages → Espace visiteurs : activer, copier le lien secret à partager, générer un nouveau lien (l'ancien meurt aussitôt), tout couper.

### Sécurité
- Programme séparé et sans privilège (`ydz-visiteur`), isolé de la tour ; les données ne circulent que dans un sens (liste blanche). Jamais de noms, IP, MAC, Wi-Fi, versions ni journaux.
- Lien public via Tailscale Funnel sur son propre port (8443) uniquement ; garde-fou contre toute exposition de l'interface, des nœuds, du terminal ou d'une application.
- Attaque menée avant publication : sûr à exposer sur Internet ; trois durcissements ajoutés (nettoyage des textes publics, comparaison du lien en temps constant).

## [1.0.15] — 2026-11-22 — Sécurité

### Ajouté
- Écran de verrouillage sur le téléphone et l'ordinateur : rien ne s'affiche ni ne se charge sans le code.
- Contrôle réseau léger toutes les heures (débit, latence, perte, Wi-Fi), avec alerte en cas de coupure ou de débit faible.
- Mises à jour automatiques depuis le dépôt GitHub (`paquets/index.json`), vérifiées par empreinte SHA-256.

### Corrigé / Sécurité
- Les 20 failles de l'audit de sécurité sont corrigées (faux appareil réseau, contournement du code PIN, signatures entre Pi, « DNS rebinding », etc.).
- Sauvegardes désormais chiffrées (AES-256) et envoyées en SMB3 chiffré.
- Faille trouvée lors de l'attaque menée sur cette version : le flux temps réel (`/api/events`) laissait consulter la tour sans le code — corrigée avant publication.

### À faire après l'installation
- Installer la 1.0.15 à la main une dernière fois ; ensuite les versions arrivent toutes seules.
- Passer le code PIN à 6 chiffres ou plus (une bannière mène au bon endroit).
- Noter la phrase secrète de sauvegarde (Réglages → Sauvegarde) : elle est gardée sur la tour et sert à restaurer une archive chiffrée.

## [1.0.14] — 2026-11-20 — Mises à jour automatiques

**Mises à jour automatiques** : à partir de cette version, les nouvelles versions de YDZ OS arrivent toutes seules depuis ce dépôt.

> Installer après la 1.0.13. ⚠️ Cette version lisait les *Releases* de GitHub (non utilisées), donc ses mises à jour automatiques ne trouvaient rien : c'est la **1.0.15** qui corrige la source (dossier `paquets/`) et devient la dernière à installer à la main.

### Ajouté
- **Vérification automatique** des nouvelles versions sur GitHub (dépôt public `Youdzyo/ydz-os`) toutes les 6 heures, ou à la demande avec **« Rechercher des mises à jour »**. Une seule requête à l'API publique, sans compte (l'ETag évite de tout retélécharger ; limite de débit de GitHub respectée).
- **Téléchargement automatique et vérifié** : empreinte SHA-256 comparée au fichier `.sha256`, paquet relu, version du paquet = étiquette de la release, HTTPS uniquement depuis les sites GitHub (chaque redirection est contrôlée).
- **Notification** « YDZ OS 1.0.X est prête à installer » avec le début des nouveautés (interface, journal, téléphone).
- **Réglages → Mises à jour** : les versions en attente avec leurs notes ; **« Installer »** les installe toutes, dans l'ordre, chacune avec sa sauvegarde, avec l'avancement en direct (« Installation 2/3 : 1.0.15… ») et arrêt au premier problème.
- Option **« Installer automatiquement la nuit »** (à 04:00, **coupée par défaut**).
- L'écran HDMI signale discrètement une version prête.
- **Horloge de nuit avec les secondes.**
- Réglages → Général : bouton **« Tester la mise en veille (10 s) »**.
- Nouveau module `majydz.py` et script `bin/ydz-maj-chaine` (la chaîne d'installation tourne dans une unité systemd détachée qui survit aux redémarrages de YDZ). Routes : `/api/maj`, `/api/maj/verifier`, `/api/maj/appliquer`.

### Modifié
- En mode **« Écran éteint »**, le Pi coupe vraiment la sortie HDMI (plus de signal : le moniteur se met en veille).
- Le **dépôt manuel d'un `.zip`** reste possible, en secours (« Installer un fichier de mise à jour (secours) »).

### Sécurité
- Rien n'est installé sans empreinte SHA-256 valide ni paquet relu ; aucun téléchargement hors des sites GitHub ; l'installation automatique de nuit est désactivée par défaut.
- Chaque version garde sa sauvegarde : « Annuler ce paquet » marche une version à la fois.

### À faire après l'installation
- **Installer cette version à la main** (sa source de mises à jour ne lisait pas encore le dépôt — voir 1.0.15).
- `apres.sh` crée `/var/lib/ydz/maj` (droits 700), installe `wlr-randr` / `wlopm` si besoin et teste l'accès à GitHub (jamais bloquant).
- Facultatif : activer « Installer automatiquement la nuit » dans Réglages → Mises à jour.

### Limites connues
- Sans accès à GitHub, YDZ réessaie toutes les 6 heures sans bloquer le reste.
- Limite de GitHub : 60 requêtes par heure et par adresse IP ; si elle est atteinte, YDZ attend l'heure indiquée.
- Une chaîne d'installation coupée par un redémarrage du Pi est signalée et reprend à la prochaine installation.

## [1.0.13] — 2026-11-20 — Réglages généraux

**Réglages généraux** : la section « Général » regroupe tout ce qui concerne le Pi lui-même.

> Installer après la 1.0.12. Attention : cette version **renomme le Pi** (voir ci-dessous).

### Ajouté
- **Réglages → Général** (remplace « Écran ») avec : Nom, **Wi-Fi**, **Bluetooth**, **Souris**, **Écran**, **Heure**, **Son**.
- **Wi-Fi sûr** : réseaux à portée et enregistrés ; le changement de réseau est une transaction. Si la passerelle ou le DNS ne répondent pas dans les 60 s, **le Pi revient tout seul à l'ancien réseau** (et efface le nouveau profil s'il vient d'être créé). Le mot de passe n'apparaît jamais dans une commande ni dans un journal.
- **Bluetooth** : marche/arrêt, recherche, appairage (code à confirmer dans l'interface), connexion, oubli ; manettes, claviers, casques, enceintes.
- **Fuseau horaire** et **Son** (PipeWire ou ALSA selon ce qui est disponible).
- **Noms du labo** : l'ensemble s'appelle **« Home Pi Lab »**, ce Pi devient **« Pi One »**, puis « Pi Two »… YDZ OS reste le nom du logiciel.
- **Animations entre les pages** de l'écran HDMI.
- **Nuit calée sur le soleil** : l'écran peut s'éteindre au coucher et se rallumer au lever (calcul local, décalages réglables, 60 min après le coucher par défaut).
- Nouvelles routes : `/api/general/*`, `/api/wifi/*`, `/api/bluetooth/*`.

### Modifié
- **Renommage réseau : `forge` devient `pi-one`**. Nouvelle adresse : **http://pi-one.local/**. L'adresse IP ne change pas ; sous Tailscale le nom devient `pi-one`. Le renommage se fait une seule fois, via le script `bin/ydz-nom-hote`, et l'historique est conservé. Les rôles internes (forge, vault, pulse) ne changent pas.

### À faire après l'installation
- Mettre à jour tes favoris : `http://forge.local/` → `http://pi-one.local/`.
- Si le renommage échoue, le Pi garde le nom `forge` ; recommence dans Réglages → Général → Nom.
- `apres.sh` installe BlueZ s'il manque (jamais bloquant), passe le fuseau à Europe/Paris si le Pi était en UTC et recharge l'écran.

### Limites connues
- Pas de puce Bluetooth (ou BlueZ absent) : la section Bluetooth reste indisponible.
- Sur Pi OS Lite, le son ne passe en général que par les sorties HDMI (sans réglage de volume matériel).
- Les anciennes adresses `forge.local` ne répondent plus après le renommage.

## [1.0.12] — 2026-11-20 — Apps et accès

**Apps et accès** : des adresses HTTPS pour tes appareils, des apps à jour en un clic, de l'historique et un journal.

> Installer après la 1.0.11.

### Ajouté
- **Adresses HTTPS via Tailscale serve** (`https://<nom>.tailXXXX.ts.net/` pour YDZ, et un port par app comme Home Assistant), visibles **uniquement par tes appareils Tailscale**. Jamais `tailscale funnel`, rien n'est publié sur Internet. Activation dans Réglages → Accès à distance. Un petit relais local (127.0.0.1) dessert les apps installées sur un autre Pi.
- **Mise à jour des apps en 1 clic** : YDZ compare l'empreinte de l'image Docker locale à celle du registre (sans rien télécharger), vérifie chaque matin vers 05:00 et à la demande, et prévient une seule fois par nouvelle version.
- **Historique 7 jours** avec graphiques (CPU, température, RAM, disque, réseau, ventilateur, consommation, signal Wi-Fi), une moyenne toutes les 5 minutes. Écriture sur la carte SD limitée à une fois toutes les 30 minutes.
- **Journal d'activité** : qui a fait quoi, quand, d'où (fichier `/var/log/ydz/activite.jsonl`). Le contenu des requêtes n'est jamais recopié (ni codes PIN, ni mots de passe, ni webhooks).
- **Sauvegarde « dès que le PC s'allume »** (mode par défaut) : partie quand le PC est vu en ligne 2 minutes de suite et qu'aucune sauvegarde n'a réussi depuis 20 h. Plus d'alerte quand le PC est simplement éteint : seulement en cas d'échec ou après 3 jours sans sauvegarde. Le mode « à heure fixe » reste possible.
- **Écran HDMI** : curseur de souris masqué (réactivable dans Réglages → Écran).
- Nouvelles routes : `/api/acces`, `/api/activite`, `/api/historique`, `/api/apps/maj/…`.

### Modifié
- Mises à jour des apps, sauvegarde, notifications et pages Réseau/Apps/Réglages adaptées (nouvelle vue Historique).

### Corrigé
- La **bulle « Google Traduction »** ne s'affiche plus sur l'écran du Pi (traduction coupée dans le profil du navigateur).

### Sécurité
- Une requête relayée par Tailscale arrive au démon comme venant de 127.0.0.1, exactement comme l'écran de la tour. YDZ la **reconnaît désormais comme relayée** (en-têtes `Tailscale-*`, `X-Forwarded-*`, nom d'hôte `*.ts.net`) et ne la prend **jamais pour l'écran local** : elle doit s'authentifier comme tout visiteur distant.
- Le journal d'activité est lisible par root seulement (il contient des adresses IP) ; la route de lecture exige le niveau « action ».

### À faire après l'installation
- Si tu veux les adresses HTTPS : dans la console Tailscale (onglet DNS), activer **MagicDNS** et **HTTPS Certificates**, puis Réglages → Accès à distance. Sans Tailscale, elles restent indisponibles (le reste fonctionne).
- `apres.sh` règle les droits du journal, rend le script du kiosque exécutable et relance l'écran (nécessaire pour masquer le curseur).

### Limites connues
- L'historique est gardé en mémoire et écrit toutes les 30 minutes : un arrêt brutal peut perdre jusqu'à 30 minutes de courbes.
- La détection de mise à jour d'app compare les empreintes de l'étiquette suivie (par exemple `latest`) : une image figée sur un numéro de version précis ne signale rien.

## [1.0.11] — 2026-11-20 — Fiabilité

**Fiabilité** : pouvoir revenir en arrière, sauvegarder, être prévenu.

> Installer après la 1.0.10.

### Ajouté
- **Historique des paquets et annulation** : Réglages → Mises à jour liste les paquets installés et permet d'annuler le dernier (chaque installation garde une copie des fichiers remplacés avec un manifeste).
- **Sauvegarde automatique vers le PC** (partage Windows SMB `YDZ-Sauvegardes`, via `smbclient`) : la configuration du Pi (`/etc/ydz`, `/var/lib/ydz`) est emballée en `.tar.gz`, envoyée au PC, et seules les N plus récentes sont gardées. Le script **« Préparer le PC »** crée côté Windows un compte local dédié qui n'a accès qu'à ce partage.
- **Notifications sur le téléphone** : **ntfy** et **Discord** (webhook), avec cases à cocher par type d'alerte et limite de débit (même alerte au plus une fois par heure, 20 par heure en tout).
- **Joueurs Minecraft** : joueurs connectés, noms, version et message d'accueil du serveur Minecraft de l'app, sur la tuile Apps.
- Nouvelles routes : `/api/maj/annuler`, `/api/maj/sauvegardes`, `/api/sauvegarde`, `/api/sauvegarde/lancer`, `/api/sauvegarde/preparer-pc`, `/api/notifications`, `/api/notifications/test`, `/api/minecraft`.

### À faire après l'installation
- Pour la sauvegarde : lancer « Préparer le PC » dans Réglages (sur le PC Windows), puis renseigner le PC. Sans `smbclient` ou sans PC prêt, Réglages l'indique et le reste de YDZ fonctionne.
- Pour les notifications : coller l'URL du webhook Discord et/ou le sujet ntfy dans Réglages, puis « Envoyer un test ».
- `apres.sh` installe `smbclient` et crée `/var/lib/ydz/tmp` (droits 700).

### Limites connues
- La sauvegarde ne s'envoie que si le PC est allumé (essais toutes les heures jusqu'à 09:00, puis une alerte).
- Les données des apps ne sont pas sauvegardées par défaut (seulement la configuration de YDZ).
- Les sauvegardes de paquets d'avant la 1.0.11 n'ont pas de manifeste : le nom du paquet est retrouvé dans `paquets.log`.

## [1.0.10] — 2026-11-20 — Réseau

**Réseau** : tout ce qui se passe sur le réseau de la maison, d'un coup d'œil.

> Installer après la 1.0.9.

### Ajouté
- **Liste des appareils** du réseau, que tu peux **renommer** (« iPhone de Justin », « Télé salon »…).
- **Alerte nouvel appareil** : une notification quand un appareil inconnu rejoint le réseau.
- **Statistiques Pi-hole** : nombre de pubs et de requêtes bloquées (si l'app Pi-hole est installée).
- **Test de débit** chaque nuit à 03:30 (points de mesure publics de Cloudflare), ou à la demande depuis la page Réseau.
- **Qualité du Wi-Fi du Pi** (signal en dBm, qualité en %, débit).
- **3e page de l'écran HDMI : « réseau »**.
- Nouvelles routes : `/api/appareils`, `/api/reseau`, `/api/reseau/debit`.

### Modifié
- Nouveau module `reseau.py` ; les modules `voisins`, `hub`, `sysapi` et l'interface (accueil, réseau) évoluent en conséquence.

### À faire après l'installation
- Rien : `apres.sh` installe `iw` (lecture du Wi-Fi) s'il manque et recharge l'écran.
- Facultatif : `avahi-resolve` donne un nom aux appareils que ta box ne nomme pas.

### Limites connues
- Sans `iw`, le signal Wi-Fi est lu dans `/proc/net/wireless` (moins de détails).
- Le test de débit consomme un peu de bande passante (quelques dizaines de Mo) une fois par nuit.

## [1.0.9] — 2026-11-20 — Écran du Pi

**Écran du Pi** : l'écran HDMI branché sur le Pi devient un vrai tableau de bord de la maison.

> Installer après la 1.0.8 (première version publiée ici, aucune version antérieure requise sur GitHub).

### Ajouté
- La **version de YDZ OS** s'affiche sur l'écran du Pi.
- **Veille ou horloge de nuit** : la nuit, l'écran HDMI s'éteint (mise en veille avec `wlopm`, ou coupure de la sortie avec `wlr-randr`) ou affiche une grande horloge. Horaires et mode réglables dans Réglages (par défaut 00:00 → 07:00).
- **Tuile « PC »** : le PC de la tour est affiché allumé ou éteint.
- **Météo de Toulouse** (Open-Meteo, sans compte ni clé).
- **Alerte plein écran** : une alerte importante prend tout l'écran du Pi.
- **État des services** (tour, apps) visible d'un coup d'œil.
- **Pages qui tournent** : l'écran alterne entre la page « tour » et la page « maison ».
- **Consommation électrique** du Pi mesurée par le PMIC de la carte, avec le coût estimé.

### À faire après l'installation
- Rien : `apres.sh` installe `wlopm` si besoin, passe le Pi à l'heure de Paris s'il était resté en UTC (la nuit et la météo suivent l'heure locale) et recharge l'écran.

### Limites connues
- Sans `wlopm` (paquet indisponible), la sortie HDMI est coupée avec `wlr-randr`: certains écrans mettent plus de temps à se réveiller.
- La météo est celle de Toulouse (lieu non modifiable à ce stade).


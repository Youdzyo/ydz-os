# Les Bureaux de Claude — dessins et fabrication des images

Depuis la **1.0.38**, l'écran « Agents » est construit sur les dessins de Justin : **son décor** et
**ses 24 personnages**. Rien n'est redessiné ; ce dossier garde les originaux et les outils qui
fabriquent les images utilisées par l'interface (`src/ui/img/bureaux/`).

## Ce qu'il y a ici

| Dossier / fichier | Rôle |
|---|---|
| `sources/decor.png` | Le décor (bureau vide), 1536 × 1024. Copié dans l'interface ; depuis la 1.0.41, seul l'intérieur du tableau y est retouché (vidé de ses post-it, à la demande de Justin). Depuis la 1.0.72, l'affiche du mur de gauche y est un dessin original (coucher de soleil sur des montagnes), peint par `outils/affiche.py` — comme dans `reference-avec-personnages.png`. |
| `sources/personnages-fond-degrade.png` | La planche des 24 personnages (face, dos, profil), pixels d'origine intacts. C'est elle qui sert au détourage (la version « fond noir » de la même planche avait le contour rongé et un halo : non gardée). |
| `sources/reference-avec-personnages.png` | Le dessin d'origine avec des personnages assis. Sert de modèle pour la pose assise, et c'est de là que vient la chaise. |
| `outils/` | Les scripts (Python : Pillow, NumPy, SciPy). |
| `mesures.json` | Ce que les scripts ont mesuré (bureaux, horloge, emplacements libres du tableau, tailles des personnages). Les constantes de `src/ui/js/bureaux.js` en viennent. |
| `scene-concept.*` | L'ancien concept (scène dessinée en code, 1.0.19 à 1.0.37). Remplacé. |

## Refaire les images

```
cd design/agents-scene/outils
python3 construire.py
```

Écrit dans `src/ui/img/bureaux/` :

- `decor.png` — le décor, **identique au pixel près** à `sources/decor.png` partout **sauf l'intérieur du tableau**
  (x 591–947, y 62–202), vidé de ses post-it et de ses feuilles en 1.0.41 à la demande de Justin (`decor.tableau_vide` :
  le blanc d'origine est gardé, chaque post-it est rebouché par le blanc qui l'entoure ; cadre et plantes intacts). Le
  script vérifie l'égalité au pixel près en dehors de cette boîte et s'arrête sinon. Le moteur n'y dessine plus que les
  post-it que le patron colle (`POSTIT.places` dans `bureaux.js` : douze places sur deux rangées) ;
- `agents.png` — la planche d'animation : 24 personnages × 9 images (face, dos, profil : arrêt + 2 pas),
  une cellule de 120 × 164, ancrée au centre des pieds ;
- `portraits.png` — 24 vignettes (tête et épaules) pour le panneau « Équipe » et le choix du personnage ;
- `chaise.png` — la chaise de bureau ;
- `chat.png` — le chat du bureau et son panier. 1.0.39 : dessiné pixel par pixel dans `outils/chat.py` (la planche de
  Justin n'avait pas de chat). 1.0.41 : **c'est le chat de Justin** — il a retouché la planche (chat plus gros partout,
  à la taille du chat assis ; panier agrandi) et l'a envoyée : `sources/chat-justin.png`. `chat.py` en contient la copie
  case par case (cases de 128 × 80, `CHAT` dans `bureaux.js`) ;
- `gamelles.png` — les distributeurs du chat (1.0.41) : eau et croquettes, quatre niveaux chacun, posés à droite de
  l'imprimante. **Pas des dessins de Justin** : `outils/gamelles.py`. Le chat y boit et y mange (les niveaux baissent),
  l'homme de ménage les remplit ;
- `masque-bureaux.png`, `masque-vitres.png` — où sont les 6 bureaux et les vitres dans le décor ;
- `corbeille.png` — la poubelle à post-it (1.0.41) : **la corbeille que Justin a dessinée** en bas à droite de son
  décor, détourée par `decor.py` (contour suivi sur son trait noir, liseré de trait, fond transparent ; aucun pixel de
  l'intérieur retouché). Le moteur la pose, réduite (× 0,54), contre le mur du fond, entre la fontaine et l'imprimante ;
- `menage.png` — les outils de l'homme de ménage (1.0.41) : balai (2 temps), plumeau (2 temps), étincelle (3 tailles),
  serpillière (2 temps), aspirateur (2 temps), chiffon (2 plis, pour les vitres).
  **Ce ne sont pas des dessins de Justin** : dessinés en « gros pixels » de 4 px dans `outils/menage.py`, comme le chat.
  L'homme de ménage lui-même est l'un des 24 personnages de Justin (celui que personne ne porte à ce moment).

Si une image change, augmenter `VERSION_IMAGES` dans `src/ui/js/bureaux.js` (les navigateurs gardent
les images un jour en cache).

## Comment ça marche

1. **Détourage** (`decoupe.py`). Chaque personnage est cerné d'un trait noir fermé, plus sombre que
   n'importe quel point du fond. On « inonde » la planche depuis ses bords à travers tout ce qui n'est
   pas du trait : ce que le trait protège, c'est le personnage, trait compris. Les pixels intérieurs ne
   sont pas touchés. Le script exige de trouver 84 vues (6 rangées × 14) et s'arrête sinon.
2. **Images de marche** (`planche.py`). On ne redessine rien : seules les **jambes** (les 20 derniers
   pixels, 23 pour les jupes) sont déplacées. De face et de dos, une jambe descend de 3 px et l'autre
   monte de 4 ; de profil, la jambe proche et la jambe éloignée (assombrie) s'écartent de 8 px, par
   bandes de 4 px — la taille d'un « pixel » du dessin. Le profil gauche est le miroir du droit.
3. **Calques du décor** (`decor.py`). Les 6 bureaux sont isolés (le moteur les redessine par-dessus un
   personnage qui passe derrière), ainsi que les vitres (ciel de nuit, neige). La chaise est prise dans
   le dessin d'origine ; son côté droit touchait un personnage, la moitié gauche est reportée en miroir.
   Vitres : la bonbonne de la fontaine (bleue comme le ciel) est délimitée par son propre contour, et les
   coins de ciel enfermés derrière la plante de la bibliothèque sont reconnus à leur couleur (1.0.39 : avant,
   ces morceaux de vitre restaient « de jour » la nuit).

## Changer ou ajouter un personnage

Remplacer la planche dans `sources/` en gardant la même disposition (6 rangées ; par rangée 4 personnages
avec 4, 3, 3 et 4 vues : face, dos, profil, éventuellement un second profil), puis relancer
`construire.py`. Les noms affichés dans l'éditeur sont dans `planche.py` (`NOMS`) et dans
`src/ui/js/bureaux.js` (`PERSONNAGES`) ; un personnage en jupe se déclare dans `JUPES`.

Le personnage n° 20 (« Chapeau ») est celui du patron — Claude — depuis la 1.0.39 : il sort de son bureau, par la
porte du mur de droite, pour aider un agent coincé (`PATRON` dans `bureaux.js`). Depuis la 1.0.41, il sort aussi coller
au tableau le post-it (de la couleur de l'agent) de chaque tâche confiée ; l'agent vient le prendre, le colle sur son
bureau (contre le cadre de son écran), travaille, puis le froisse et le jette dans la poubelle (une boule de papier ;
une fois sur cinq elle tombe à côté). La saleté apparaît toute seule — traces de pas, flaque devant la fontaine, papier
par terre, taches sur les vitres (`SALE` dans `bureaux.js`, bornée). Poubelle pleine (4 ou 5 boules), trois taches, ou une gamelle vide :
un homme de ménage passe (préférés : n° 10 « Sweat vert », 9, 19, 14, 22, 23 — jamais celui d'un agent ni du patron).

Depuis la 1.0.40, chaque agent a le personnage qu'on lui choisit (page Agents, bouton palette) : `perso.sprite`,
enregistré par le démon. Sans choix, il a celui de son bureau (`PAR_DEFAUT` dans `bureaux.js`,
`PERSONNAGES_DEFAUT` dans `lib/ydz/agents.py`). Le démon connaît lui aussi le nombre de personnages
(`NB_PERSONNAGES` = 24) et réserve celui du patron (`PERSONNAGE_PATRON` = 20) : ajouter un personnage à la
planche demande de mettre à jour ces deux constantes.

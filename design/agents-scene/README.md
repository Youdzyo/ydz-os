# Les Bureaux de Claude — dessins et fabrication des images

Depuis la **1.0.38**, l'écran « Agents » est construit sur les dessins de Justin : **son décor** et
**ses 24 personnages**. Rien n'est redessiné ; ce dossier garde les originaux et les outils qui
fabriquent les images utilisées par l'interface (`src/ui/img/bureaux/`).

## Ce qu'il y a ici

| Dossier / fichier | Rôle |
|---|---|
| `sources/decor.png` | Le décor (bureau vide), 1536 × 1024. Copié tel quel dans l'interface. |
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

- `decor.png` — le décor, **identique au pixel près** à `sources/decor.png`, sauf l'affiche du mur de gauche : depuis la
  1.0.39, à la demande de Justin, un emblème « HPL » (Home Pi Lab) y remplace la Poké Ball ;
- `agents.png` — la planche d'animation : 24 personnages × 9 images (face, dos, profil : arrêt + 2 pas),
  une cellule de 120 × 164, ancrée au centre des pieds ;
- `portraits.png` — 24 vignettes (tête et épaules) pour le panneau « Équipe » et le choix du personnage ;
- `chaise.png` — la chaise de bureau ;
- `chat.png` — le chat du bureau et son panier (1.0.39). **Ce n'est pas un dessin de Justin** : sa planche n'avait pas de
  chat, il est dessiné pixel par pixel dans `outils/chat.py`. Pour mettre le sien, refaire `chat.png` avec les mêmes cases ;
- `masque-bureaux.png`, `masque-vitres.png` — où sont les 6 bureaux et les vitres dans le décor.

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
4. **Affiche** (`decor.py`, `affiche` et `embleme`). La balle de l'affiche est repérée (son anneau noir) et
   effacée avec la teinte du papier. À sa place, un emblème rond « HPL » (initiales en gros pixels) est posé
   exactement dans son ellipse, avec ses axes : le « haut » de la balle va de sa moitié blanche à sa moitié
   rouge, sa largeur est le diamètre conjugué. C'est cette ellipse qui donne la perspective du mur.

## Changer ou ajouter un personnage

Remplacer la planche dans `sources/` en gardant la même disposition (6 rangées ; par rangée 4 personnages
avec 4, 3, 3 et 4 vues : face, dos, profil, éventuellement un second profil), puis relancer
`construire.py`. Les noms affichés dans l'éditeur sont dans `planche.py` (`NOMS`) et dans
`src/ui/js/bureaux.js` (`PERSONNAGES`) ; un personnage en jupe se déclare dans `JUPES`.

Le personnage n° 20 (« Chapeau ») est celui du patron — Claude — depuis la 1.0.39 : il sort de son bureau, par la
porte du mur de droite, pour aider un agent coincé (`PATRON` dans `bureaux.js`).

En 1.0.38, chaque agent a le personnage de son bureau (`PAR_DEFAUT` dans `bureaux.js`). Le choix du
personnage par agent (`perso.sprite`, enregistré par le démon) arrivera avec la partie démon, après son audit :
le démon devra alors connaître lui aussi le nombre de personnages (24) et réserver celui du patron.

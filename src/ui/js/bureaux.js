// YDZ — « Les Bureaux de Claude ».
//
// 1.0.38 — Refonte complète sur les dessins de Justin : SON décor (img/bureaux/decor.png, pas un pixel
// retouché) et SES 24 personnages (img/bureaux/agents.png, détourés puis animés : seules les jambes bougent
// d'une image à l'autre, le reste du dessin est intact). Les images sont fabriquées par
// design/agents-scene/outils/construire.py à partir de design/agents-scene/sources/.
//
// Ce que fait le moteur :
//   - chaque agent a son bureau ; il s'y assoit sur une chaise, de dos, face à son écran, comme sur le dessin
//     d'origine ; son écran vit selon son état (veille, code qui défile, ✓, ?, !) ;
//   - les agents marchent dans les allées (jamais sur un bureau) : un petit réseau de chemins, deux files
//     dans les couloirs, et un tri en profondeur — un personnage qui passe derrière un bureau est caché par lui ;
//   - vie de bureau : fontaine à eau, tableau à post-it, fenêtres, imprimante, visites entre collègues ;
//     une tâche finie se fête et finit en post-it ;
//   - le patron, c'est Claude (1.0.39) : son bureau est derrière la porte du mur de droite, sous l'horloge. Quand un
//     agent est coincé (une erreur, une question), il se lève et fait signe ; la porte s'ouvre, le patron sort, vient
//     se tenir à côté de lui, puis retourne dans son bureau. (En 1.0.38, c'était un collègue libre qui se levait.)
//   - les bulles montrent du texte (1.0.39) : ce dont chacun parle — sa tâche, son étape, son résultat, sa question
//     (bureaux-paroles.js) ;
//   - le chat du bureau (1.0.39) : il dort dans son panier, se balade, saute sur un bureau se faire caresser, se frotte
//     aux jambes ;
//   - les agents de l'appli Claude (« distants ») entrent par la porte vitrée et vont travailler dans le bureau du patron
//     (1.0.43 : avant, debout devant le tableau) : une bulle sort de sa porte ; puis ils ressortent et repartent ;
//   - ambiance : horloge murale à l'heure, nuit et crépuscule dans les fenêtres, lueur des écrans, neige en décembre ;
//   - le post-it de chaque tâche (1.0.41) : une tâche confiée à un agent, le patron va coller au tableau un post-it de la
//     couleur de l'agent ; l'agent vient le prendre, le colle sur son bureau, et alors seulement il se met au travail.
//     Tâche finie : il le jette dans la poubelle (la corbeille dessinée par Justin, posée entre la fontaine et
//     l'imprimante). Poubelle pleine (4 ou 5 post-it) : un homme de ménage passe — l'un des 24 personnages de Justin,
//     que personne ne porte à ce moment —, la vide, balaie les allées, fait la poussière, puis s'en va.
//   - la mission d'équipe (1.0.48) : une tâche confiée à plusieurs agents à la fois. Le patron colle au tableau un GRAND
//     post-it multicolore (une bande par membre, dans l'ordre) et l'annonce à toute l'équipe ; les membres se réunissent
//     devant le tableau (deux rangs), chacun dit sa part, puis tous retournent travailler — sans post-it individuel : un
//     petit post-it multicolore sur leur bureau, une coche à l'écran pour qui a fini sa part. Le rapporteur rédige la
//     réponse ; mission réussie : fête d'équipe, puis il décroche le grand post-it et le jette. Erreur ou question : le
//     patron vient le décrocher. Annulée : il disparaît, chacun retourne à sa place.
//
// Perf (Pi 5) : le décor est mis à l'échelle UNE fois dans un canvas hors écran et recopié tel quel ; ~30 images/s
// quand quelqu'un bouge, ~12 sinon ; en pause quand la page n'est pas affichée. prefers-reduced-motion : image fixe.
//
// Toutes les mesures sont en pixels du décor (1536 × 1024).

import { propre, dureeLecture, PAROLES } from "./bureaux-paroles.js";

const L = 1536, H = 1024;
const VERSION_IMAGES = "3";
const url = (nom) => new URL(`../img/bureaux/${nom}?v=${VERSION_IMAGES}`, import.meta.url).href;

// ------------------------------------------------------------------------------------ personnages
// Planche : une cellule de 120 × 164 par image, 9 images par personnage (face ×3, dos ×3, profil droit ×3),
// ancrée au centre des pieds (60) et à la ligne du sol (154).
const PL = { cw: 120, ch: 164, ax: 60, gy: 154, cols: 18 };
// nom, hauteur des jambes, hauteur du personnage de face / de dos / de profil
const PERSOS = [
  ["Sac à dos rouge", 20, 148, 145, 141], ["Sweat noir", 20, 144, 144, 140], ["Blond", 20, 140, 144, 139],
  ["Bleu nuit", 20, 131, 140, 136], ["Cheveux longs", 23, 147, 143, 142], ["Chemisier blanc", 23, 140, 140, 140],
  ["Rose", 23, 139, 140, 138], ["Queue de cheval", 23, 143, 147, 139], ["Cheveux blancs", 20, 137, 133, 137],
  ["Casquette noire", 20, 135, 132, 134], ["Sweat vert", 20, 135, 132, 132], ["Costume et lunettes", 20, 137, 131, 132],
  ["Casquette rouge", 20, 147, 142, 142], ["Rousse", 23, 143, 146, 142], ["Capuche noire", 20, 144, 141, 139],
  ["Casque audio", 20, 140, 140, 138], ["Masque noir", 20, 137, 130, 134], ["Cheveux verts", 20, 132, 131, 134],
  ["Veste rouge", 20, 134, 131, 131], ["Pull crème", 20, 130, 130, 129], ["Chapeau", 20, 138, 139, 138],
  ["Bonnet chat", 23, 137, 137, 141], ["Veste violette", 20, 139, 139, 138], ["Blanc et noir", 20, 133, 133, 127],
];
/** Les 24 personnages proposés dans l'éditeur (id = numéro dans la planche). */
export const PERSONNAGES = PERSOS.map(([nom], id) => ({ id, nom }));
const PAR_DEFAUT = [11, 0, 15, 6, 17, 21];      // sans choix enregistré : un personnage distinct par bureau
/** Le patron, c'est Claude : son personnage (le chapeau noir de la planche), son nom, sa couleur. */
export const PATRON = { id: "patron", nom: "Claude", sprite: 20, couleur: "#D9713F" };
/** Personnage d'un agent : celui choisi (perso.sprite), sinon un par défaut selon son rang dans l'équipe.
 *  Le personnage du patron est réservé : si une donnée le donne à un agent, l'agent garde celui de son rang. */
export function personnageDe(perso, rang = 0) {
  const n = perso?.sprite;
  return Number.isInteger(n) && n >= 0 && n < PERSOS.length && n !== PATRON.sprite ? n : PAR_DEFAUT[Math.abs(Math.trunc(rang) || 0) % PAR_DEFAUT.length];
}
/**
 * Entraide : quel agent est coincé — une erreur d'abord, sinon une question ? C'est lui que le patron vient aider.
 * Renvoie son rang dans l'équipe (-1 = personne). La boîte de dialogue de l'accueil s'en sert pour faire parler le patron.
 */
export function entraide(equipe) {
  // 1.0.48 : un agent dont le run porte une mission d'équipe n'est pas « coincé » seul — c'est la mission entière qui
  // l'est, et le patron va au tableau décrocher son grand post-it, pas à son bureau
  const etat = (a) => (Number.isSafeInteger(a?.run?.mission) ? "en_attente" : a?.run?.etat || "en_attente");
  const liste = (Array.isArray(equipe) ? equipe : []).filter((x) => x && typeof x === "object").slice(0, 6);
  let bloque = liste.findIndex((a) => etat(a) === "erreur");
  if (bloque < 0) bloque = liste.findIndex((a) => etat(a) === "besoin_aide");
  return { bloque };
}
// Le chat du bureau. Planche img/bureaux/chat.png : des cases de 128 × 80, ancrées en bas au milieu (1.0.41 : de profil et
// endormi, il est redessiné à la taille du chat assis, que Justin préfère ; son panier est agrandi d'autant — dessinées par
// design/agents-scene/outils/chat.py — ce n'est pas un dessin de Justin : sa planche n'avait pas de chat).
const CHAT = { id: "chat", cw: 128, ch: 80, echelle: 0.66, img: { marcheA: 0, marcheB: 1, assis: 2, content: 3, dort: 4, panier: 5, panierDevant: 6, debout: 7 } };
const PANIER = { x: 1468, y: 772 };              // son panier : dans le coin en bas à droite, à l'écart des allées
const ECHELLE = 0.83;                             // taille des personnages dans le décor
const persp = (y) => 1 + 0.00017 * (y - 345);    // le décor est en légère perspective : plus grand vers le bas
const IMAGE = { bas: 0, haut: 3, droite: 6, gauche: 6 };

// ------------------------------------------------------------------------------------ décor (mesuré sur le dessin)
const BUREAUX = [                                // boîte du meuble, vitre de l'écran [x, y, l, h]
  { boite: [223, 275, 575, 415], ecran: [389, 286, 56, 33] }, { boite: [959, 278, 1312, 416], ecran: [1128, 286, 57, 32] },
  { boite: [201, 435, 569, 578], ecran: [382, 444, 56, 31] }, { boite: [965, 436, 1335, 580], ecran: [1131, 445, 57, 30] },
  { boite: [184, 607, 559, 765], ecran: [368, 618, 59, 32] }, { boite: [976, 607, 1352, 765], ecran: [1144, 618, 60, 33] },
];
// La chaise : devant le bureau, à gauche de l'écran (qui reste visible), exactement comme sur le dessin d'origine.
const SIEGES = BUREAUX.map((b) => ({ x: Math.round(b.ecran[0] + b.ecran[2] / 2 - 72), y: b.boite[3] + 10, gauche: b.boite[0] < 700 }));
const CHAISE = { l: 70, h: 77, echelle: 0.845 };
const HORLOGE = { x: 1473.3, y: 179.5, rx: 12.5, ry: 28 };
const PORTE = { x0: 667, x1: 873, y0: 797, y1: 905, axe: 770 };
// Le haut du cadre de la porte vitrée (son linteau). Vu d'en haut, c'est une barre au-dessus du passage : celui qui
// sort ou qui entre passe DESSOUS — elle est redessinée par-dessus lui (1.0.39 ; avant, il marchait dessus).
const LINTEAU = [632, 775, 907, 798];
const FONTAINE = { x0: 1032, x1: 1068, y0: 138, y1: 182 };
const IMPRIMANTE = { x: 1241, y: 203, l: 30 };
// Le tableau est VIDE dans le décor (1.0.41, à la demande de Justin : decor.py en a retiré les post-it dessinés) : seuls
// y apparaissent les post-it que le patron colle, un par tâche confiée, de la couleur de l'agent. Douze places sur deux
// rangées, dans le haut du tableau (au-dessus des têtes de ceux qui se tiennent devant), à peine désalignées.
const POSTIT = { c: 22, places: [[618, 74], [674, 77], [730, 72], [786, 76], [842, 73], [898, 77],
  [621, 110], [677, 107], [733, 111], [789, 108], [845, 110], [901, 106]] };
// 1.0.41 — le post-it d'une tâche, collé sur le bureau de l'agent : contre le bord droit du cadre de son écran, en haut
// (la vitre reste dégagée ; ni l'agent assis, à gauche de l'écran, ni le chat, posé plus bas sur le plateau, ne le cachent).
const POSTIT_BUREAU = { c: 15, places: BUREAUX.map(({ ecran: [x, y, l] }) => [x + l + 1, y - 4]) };
const POSTIT_MAIN = 11;                           // dans la main de celui qui le porte
// 1.0.48 — le grand post-it d'une mission d'équipe : une fois et demie un post-it de tâche (et plus), rayé aux couleurs des
// membres. Il se colle par-dessus DEUX places voisines du tableau, gardées libres tant qu'il y est (les post-it des tâches
// prennent les dix autres : il n'y en a jamais plus de six). « paires » : les places voisines, du centre vers les bords,
// la rangée du haut d'abord ; il est centré sur elles et ne déborde sur aucune autre place.
const GRAND = { c: 38, main: 17, bureau: 15, paires: [[2, 3], [1, 2], [3, 4], [0, 1], [4, 5], [8, 9], [7, 8], [9, 10], [6, 7], [10, 11]] };
// La poubelle : la corbeille que Justin a dessinée en bas à droite de son décor (corbeille.png, détourée par decor.py,
// rien de redessiné), réduite et posée contre le mur du fond, entre la fontaine et l'imprimante. (x, y) : le milieu de
// sa base ; l, h : taille de l'image ; bord : haut du rebord avant (ligne de l'image) — les post-it jetés dépassent au-dessus.
const CORBEILLE = { x: 1142, y: 262, l: 65, h: 96, echelle: 0.54, bord: 35 };
const POUBELLE_MAX = 8;                           // ce qu'elle garde au plus (on n'en voit que 5)
const DEPASSE = [[-6, -1], [6, 0], [0, -6], [9, -5], [-10, -4]];     // où dépassent les boules de papier (du milieu du bord haut)
// L'homme de ménage : l'un des 24 personnages de Justin (pas de nouveau dessin), choisi parmi ceux que personne ne porte.
// Ses outils — balai, plumeau, étincelles, serpillière, aspirateur, chiffon — sont dessinés par design/agents-scene/outils/menage.py (pas des dessins de
// Justin) : planche menage.png, cases de 96 × 96 ancrées en bas au milieu.
const MENAGE = { id: "menage", nom: "Ménage", couleur: "#A9B0BE", preferes: [10, 9, 19, 14, 22, 23], pause: 40, cw: 96, ch: 96,
  img: { balaiA: 0, balaiB: 1, plumeauA: 2, plumeauB: 3, eclat1: 4, eclat2: 5, eclat3: 6, serpilliereA: 7, serpilliereB: 8, aspirateurA: 9, aspirateurB: 10, chiffonA: 11, chiffonB: 12 } };
const OUTILS_SOL = ["balai", "serpilliere", "aspirateur"];      // ceux qu'il pousse devant lui (le chat s'en méfie)
// 1.0.41 — les distributeurs du chat (eau, croquettes), à droite de l'imprimante, contre le mur du fond. Planche
// gamelles.png (dessinée par design/agents-scene/outils/gamelles.py — pas un dessin de Justin) : eau0..eau3 puis
// croq0..croq3, des cases de 48 × 80 ancrées en bas au milieu. Le chat y boit et y mange : les niveaux baissent ;
// l'homme de ménage les remplit et les nettoie quand il passe (et il passe quand l'un des deux est vide).
const GAMELLES = { eau: 1297, croq: 1333, y: 269, cw: 48, ch: 80, echelle: 0.74, part: 0.25 };
// 1.0.41 — la saleté : traces de pas, flaque devant la fontaine, papier par terre, taches sur les vitres. Chaque endroit est à côté d'un nœud du
// réseau (le ménage s'y tient, tourné vers la tache : son outil tombe dessus). Bornée : une tache par endroit.
const SALE = {
  max: 6, seuil: 3,
  pas: [["c2", 34, 6], ["c3", -34, 4], ["c1", 34, 6], ["h-tab0", -30, 9], ["h-tab3", 30, 9], ["h-centre", 30, 12]],
  // devant la fontaine, la poubelle et l'imprimante, le sol visible est une bande étroite au pied du mur (plus bas, c'est
  // le dos des bureaux) : ces taches-là sont à côté des postes, pas du couloir
  flaque: [["fontaine", -34, -8], ["fontaine", 30, -7]],
  papier: [["poubelle", -26, -17], ["imprimante", 44, -9], ["h-tab2", 28, 10]],
  // les taches sur les vitres : dans le bas du carreau, au-dessus de la tête (et de l'étiquette) de celui qui se tient devant
  vitre: [["fenetreG", -30, -160], ["fenetreG", 30, -168], ["fenetreD", -30, -162], ["fenetreD", -62, -170]],
};
const VITRES = [[160, 8, 400, 164], [980, 8, 396, 164]];
// Où le chat se pose sur chaque bureau (ses pattes) : une place libre du plateau, à droite de l'écran — souvent sur la feuille.
const CHAT_BUREAU = [[482, 359], [1226, 360], [466, 519], [1235, 520], [478, 691], [1255, 691]];
const ETOILES = [[196, 34], [232, 58], [268, 30], [338, 44], [372, 28], [410, 62], [478, 36], [520, 52], [1012, 40], [1046, 28], [1130, 52],
  [1166, 30], [1204, 46], [1262, 60], [1338, 34], [1350, 58]];
const SOL = "#F2E7BE";
// La porte du patron : le panneau gris du mur de droite, sous l'horloge (mesuré sur le dessin : ses pixels gris). Le
// mur est vu de biais, c'est donc un quadrilatère — haut, coin droit, bas, coin gauche ; son bord bas-gauche est le
// seuil, au pied du mur. « glisse » : le long du pied du mur (le battant coulisse dans le mur, comme la porte vitrée).
// « seuil » : en deçà (x plus petit), le patron est dans la pièce ; au-delà, il est encore dans l'embrasure.
const PORTE_PATRON = { quad: [[1465, 213], [1499, 288], [1468.5, 446], [1441.5, 359]], boite: [1436, 208, 1506, 452], glisse: [27, 87], seuil: 1440, x: 1458, y: 402 };

// ------------------------------------------------------------------------------------ chemins
// Un petit réseau : le couloir du haut (derrière la première rangée de bureaux), l'allée de gauche, l'allée
// centrale jusqu'à la porte, et pour chaque bureau ses accès. « voie » = demi-écart entre les deux files d'un
// couloir (on tient sa droite) ; 0 pour un accès où l'on ne se croise pas.
// Autour d'un bureau : « siege » (debout entre le bureau et sa chaise — on n'y passe jamais, on y arrive ou on en
// part), « aide » (devant le bureau, côté allée centrale : c'est là que se tient le collègue venu discuter)
// et, pour la colonne de gauche, « gauche » (la sortie vers l'allée de gauche).
const G = (() => {
  const noeuds = [], idx = {};
  const N = (nom, x, y, impasse = false) => { idx[nom] = noeuds.length; noeuds.push({ nom, x, y, v: [], impasse }); };
  const lier = (a, b, voie = 0) => {
    const A = noeuds[idx[a]], B = noeuds[idx[b]], d = Math.hypot(A.x - B.x, A.y - B.y);
    A.v.push({ n: idx[b], d, voie }); B.v.push({ n: idx[a], d, voie });
  };
  const Y0 = 296;
  // (1.0.48 : h-reu0 et h-reu1, deux points de plus sur la même ligne droite, mènent au second rang de la réunion)
  const haut = [["h-gauche", 150], ["h-fenG", 318], ["h-biblio", 394], ["h-m1", 530], ["h-tab0", 650], ["h-reu0", 690], ["h-tab1", 729], ["h-centre", 770],
    ["h-tab2", 811], ["h-reu1", 850], ["h-tab3", 890], ["h-m2", 992], ["h-font", 1108], ["h-impr", 1184], ["h-fenD", 1326]];
  haut.forEach(([n, x]) => N(n, x, Y0));
  for (let i = 1; i < haut.length; i++) lier(haut[i - 1][0], haut[i][0], 7);
  [["fenetreG", "h-fenG", 277], ["biblio", "h-biblio", 278], ["tableau0", "h-tab0", 276], ["tableau1", "h-tab1", 276],
    ["tableau2", "h-tab2", 276], ["tableau3", "h-tab3", 276], ["fontaine", "h-font", 281], ["poubelle", "h-impr", 292, 1194],
    ["imprimante", "h-impr", 284], ["fenetreD", "h-fenD", 280, 1366]].forEach(([nom, acces, y, x]) => { N(nom, x ?? noeuds[idx[acces]].x, y); lier(acces, nom); });
  // 1.0.48 — le second rang de la réunion d'équipe, devant le premier (les quatre postes du tableau) : au sol libre entre
  // les deux colonnes de bureaux, chacun entre deux places du premier rang, à l'écart de l'allée centrale, et assez bas
  // pour qu'on ne cache pas les jambes du premier rang (la tête arrive à ses pieds). On y descend tout droit depuis le couloir.
  [["reunion0", "h-reu0"], ["reunion1", "h-reu1"]].forEach(([nom, acces]) => { N(nom, noeuds[idx[acces]].x, 395); lier(acces, nom); });
  ["g", "c"].forEach((cote) => {
    const x = cote === "g" ? 150 : 770, voie = cote === "g" ? 11 : 24;
    let prec = cote === "g" ? "h-gauche" : "h-centre";
    for (let r = 0; r < 3; r++) { const nom = cote + (r + 1); N(nom, x, SIEGES[r * 2 + (cote === "g" ? 0 : 1)].y); lier(prec, nom, voie); prec = nom; }
  });
  N("porte", 770, 806); lier("c3", "porte");
  N("paillasson", 770, 950); lier("porte", "paillasson");
  N("dehors", 770, 1085); lier("paillasson", "dehors");
  SIEGES.forEach((s, i) => {
    const r = Math.floor(i / 2) + 1;
    N("siege" + i, s.x, s.y - 8, true);
    N("aide" + i, s.gauche ? s.x + 112 : s.x - 80, s.y + (s.gauche ? 2 : 0));
    lier("siege" + i, "aide" + i); lier("aide" + i, "c" + r);
    if (s.gauche) { N("gauche" + i, s.x - 68, s.y); lier("siege" + i, "gauche" + i); lier("gauche" + i, "g" + r); }
  });
  // 1.0.39 — le bureau du patron (derrière la porte du mur de droite) et l'allée de droite, qui y mène : lui seul
  // s'en sert. Devant chaque bureau, « patron » est la place où il se tient pour aider l'agent : à sa droite, juste
  // après l'écran (ni lui ni son nom ne le cachent). On y vient par l'allée centrale pour la colonne de gauche, par
  // l'allée de droite pour celle de droite. « patron-dedans » est une impasse : on n'y passe pas, on en sort.
  const XD = 1385;
  N("h-droite", XD, Y0); lier("h-fenD", "h-droite", 7);
  N("d0", XD, PORTE_PATRON.y); lier("h-droite", "d0");
  N("patron-seuil", PORTE_PATRON.seuil, PORTE_PATRON.y); lier("d0", "patron-seuil");
  N("patron-dedans", 1501, PORTE_PATRON.y, true); lier("patron-seuil", "patron-dedans");
  for (let r = 0, prec = "d0"; r < 3; r++) {
    const i = r * 2 + 1, s = SIEGES[i], nom = "d" + (r + 1);
    N(nom, XD, s.y + 2); lier(prec, nom); prec = nom;
    N("patron" + i, s.x + 132, s.y + 2); lier(nom, "patron" + i);
    const g = SIEGES[i - 1];
    N("patron" + (i - 1), g.x + 132, g.y + 2); lier("c" + (r + 1), "patron" + (i - 1));
  }
  // le chat : le pied de son panier, et quatre coins tranquilles du sol (entre l'allée centrale et les bureaux) où s'asseoir
  N("chat-panier", 1410, SIEGES[5].y + 2); lier("d3", "chat-panier");
  // 1.0.41 — où il se met pour boire (à gauche de l'eau, tourné vers elle) et pour manger (à droite des croquettes)
  N("chat-eau", 1244, 282); lier("h-impr", "chat-eau");
  N("chat-croq", 1386, 282); lier("h-fenD", "chat-croq");
  [["chat-a", 662, 506, "c1", "c2"], ["chat-b", 880, 506, "c1", "c2"], ["chat-c", 662, 684, "c2", "c3"], ["chat-d", 880, 684, "c2", "c3"]]
    .forEach(([nom, x, y, a, b]) => { N(nom, x, y); lier(nom, a); lier(nom, b); });
  return { noeuds, idx };
})();
// 1.0.43 — les agents de l'appli Claude (« distants ») travaillent DANS le bureau du patron, derrière sa porte (demande de
// Justin : avant, ils restaient debout devant le tableau). Ils y entrent et disparaissent ; tant qu'ils y sont, une bulle sort
// de la porte (« Travail en cours… », puis ce qu'ils font) ; la tâche finie, ils ressortent, saluent et repartent.
const BULLE_PORTE = { x: PORTE_PATRON.x - 6, y: 300 };         // la pointe de la bulle : sur la porte, sous l'horloge
/** Il va au bureau du patron et y entre. */
const entrerAuCabinet = () => [A.aller("patron-dedans", 1.05), A.fn((q, tt) => { q.alpha = 0; q.cabinet = true; q.sort = false; q.bulle = null; q.ditApres = tt + 0.9; q.ditQuoi = 0; })];
/** Il en ressort : la porte s'ouvre, il apparaît dans l'embrasure et fait deux pas dans la pièce. */
const sortirDuCabinet = () => [A.fn((q) => { q.sort = true; q.bulle = null; }), A.pause(0.5), A.fn((q) => { q.alpha = 1; q.cabinet = false; q.dir = "gauche"; }),
  A.aller("d0", 1.05), A.fn((q) => { q.sort = false; })];
// De quel côté on regarde une fois au poste : fontaine, imprimante et bibliothèque se prennent de côté (on les voit encore).
// La poubelle (1.0.41) se prend de côté, depuis sa droite, au pied de l'imprimante : on la voit encore, et le post-it
// lancé avec. Ce poste et celui de l'imprimante se recouvrent : l'un pris, l'autre ne l'est pas (VOISINS).
const REGARD = { fontaine: "gauche", imprimante: "droite", biblio: "droite", poubelle: "gauche" };
const VOISINS = { poubelle: "imprimante", imprimante: "poubelle" };
const POSTES_TABLEAU = ["tableau0", "tableau1", "tableau2", "tableau3"];
// 1.0.48 — les places de la réunion d'équipe : le premier rang (les postes du tableau, du centre vers les bords), puis le
// second ; et les endroits du couloir juste derrière, où le ménage ne vient pas frotter pendant qu'on s'y réunit.
const REUNION = { avant: ["tableau1", "tableau2", "tableau0", "tableau3"], arriere: ["reunion0", "reunion1"],
  calme: ["h-tab0", "h-reu0", "h-tab1", "h-tab2", "h-reu1", "h-tab3"] };
const regard = (poste) => REGARD[poste] || "haut";

/** Plus court chemin dans le réseau (Dijkstra, une quarantaine de nœuds). On ne traverse jamais une impasse. */
function itineraire(a, b) {
  const n = G.noeuds.length, dist = new Array(n).fill(Infinity), prec = new Array(n).fill(-1), vu = new Array(n).fill(false);
  dist[a] = 0;
  for (;;) {
    let u = -1;
    for (let i = 0; i < n; i++) if (!vu[i] && (u < 0 || dist[i] < dist[u])) u = i;
    if (u < 0 || dist[u] === Infinity || u === b) break;
    vu[u] = true;
    for (const v of G.noeuds[u].v) {
      if (G.noeuds[v.n].impasse && v.n !== b) continue;
      if (dist[u] + v.d < dist[v.n]) { dist[v.n] = dist[u] + v.d; prec[v.n] = u; }
    }
  }
  if (dist[b] === Infinity) return null;
  const route = [];
  for (let u = b; u >= 0; u = prec[u]) route.unshift(u);
  return route;
}

/**
 * Trajet d'un nœud à un autre : la suite de points à suivre, files de droite comprises. Chaque point porte le
 * nœud qu'il représente (n) : c'est de là que repart celui qu'on interrompt en route.
 */
function tracer(a, b) {
  const route = itineraire(a, b);
  if (!route || route.length < 2) return [];
  const troncons = [];
  for (let i = 0; i < route.length - 1; i++) {
    const A = G.noeuds[route[i]], B = G.noeuds[route[i + 1]];
    const voie = A.v.find((v) => v.n === route[i + 1]).voie;
    const h = Math.abs(B.x - A.x) >= Math.abs(B.y - A.y);    // tronçon horizontal ou vertical
    const ox = h ? 0 : -Math.sign(B.y - A.y) * voie, oy = h ? Math.sign(B.x - A.x) * voie : 0;      // la droite de celui qui marche
    troncons.push({ h, ax: A.x + ox, ay: A.y + oy, bx: B.x + ox, by: B.y + oy, n: route[i + 1] });
  }
  const pts = [{ x: troncons[0].ax, y: troncons[0].ay, n: route[0] }];
  troncons.forEach((t, i) => {
    const suite = troncons[i + 1];
    // à un angle, on tourne là où la file d'arrivée croise la file de départ (ni détour ni retour en arrière)
    if (suite && suite.h !== t.h) pts.push(t.h ? { x: suite.ax, y: t.by, n: t.n } : { x: t.bx, y: suite.ay, n: t.n });
    else pts.push({ x: t.bx, y: t.by, n: t.n });
  });
  return pts;
}

// ------------------------------------------------------------------------------------ images
const IM = {};
let chargementScene = null, chargementPlanche = null;
function image(cle, nom) {
  return new Promise((ok, ko) => {
    const i = new Image();
    i.decoding = "async";
    i.onload = () => { IM[cle] = i; ok(i); };
    i.onerror = () => ko(new Error("image introuvable : " + nom));
    i.src = url(nom);
  });
}
function chargerPlanche() {
  if (!chargementPlanche) {
    chargementPlanche = image("agents", "agents.png").then((i) => {
      // demi-taille, lissée une fois : sert quand la scène est affichée en petit (pas de scintillement)
      const c = document.createElement("canvas");
      c.width = i.naturalWidth >> 1; c.height = i.naturalHeight >> 1;
      const x = c.getContext("2d");
      x.imageSmoothingEnabled = true; x.imageSmoothingQuality = "high";
      x.drawImage(i, 0, 0, c.width, c.height);
      IM.agents2 = c;
    });
    chargementPlanche.catch(() => { chargementPlanche = null; });
  }
  return chargementPlanche;
}
function chargerScene() {
  if (!chargementScene) {
    chargementScene = Promise.all([chargerPlanche(), image("decor", "decor.png"), image("chaise", "chaise.png"),
      image("mBureaux", "masque-bureaux.png"), image("mVitres", "masque-vitres.png"), image("chat", "chat.png"),
      image("corbeille", "corbeille.png"), image("menage", "menage.png"), image("gamelles", "gamelles.png")]).then(() => { IM.pret = true; });
    chargementScene.catch(() => { chargementScene = null; });
  }
  return chargementScene;
}

/**
 * Dessine une image d'un personnage. (X, Y) = centre des pieds, en pixels d'écran ; e = pixels d'écran par pixel
 * de planche. lignes / de : on ne dessine que les lignes [de, lignes[ de la cellule (personnage assis, buste seul).
 * haut : la partie dessinée est étirée d'autant de pixels vers le haut (le buste qui respire reste soudé aux jambes).
 */
function tirer(ctx, sprite, img, X, Y, e, miroir, lignes = PL.ch, dy = 0, de = 0, haut = 0) {
  const demi = e <= 0.55 && IM.agents2;
  const src = demi ? IM.agents2 : IM.agents, m = demi ? 0.5 : 1;
  if (!src) return;
  const i = sprite * 9 + img;
  const sx = (i % PL.cols) * PL.cw, sy = Math.floor(i / PL.cols) * PL.ch;
  const l = Math.round(PL.cw * e), x = Math.round(X - PL.ax * e), y = Math.round(Y - PL.gy * e) + dy;
  const y0 = Math.round(de * e), h = Math.round(lignes * e) - y0;
  if (h <= 0) return;
  if (miroir) {
    ctx.save(); ctx.translate(x + l, 0); ctx.scale(-1, 1);
    ctx.drawImage(src, sx * m, (sy + de) * m, PL.cw * m, (lignes - de) * m, 0, y + y0 - haut, l, h + haut);
    ctx.restore();
  } else ctx.drawImage(src, sx * m, (sy + de) * m, PL.cw * m, (lignes - de) * m, x, y + y0 - haut, l, h + haut);
}

/**
 * Le canvas où dessiner. Si l'hôte n'est pas un canvas, on en crée un dedans : le rendu de la page (morph) remet
 * les attributs d'un élément à ceux du gabarit à chaque passe — il effacerait donc la taille d'un canvas réglée ici,
 * et avec elle tout le dessin. Un canvas créé à l'intérieur d'un hôte « data-fige » n'est jamais touché.
 */
function toileDe(hote) {
  if (hote instanceof HTMLCanvasElement) return hote;
  let c = hote.querySelector(":scope > canvas");
  if (!c) {
    c = document.createElement("canvas");
    c.setAttribute("aria-hidden", "true");
    c.style.cssText = "position:absolute;inset:0;width:100%;height:100%;display:block;border-radius:inherit";
    hote.appendChild(c);
  }
  return c;
}

// ------------------------------------------------------------------------------------ petits outils
const sansMouvement = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const borne = (v, a, b) => Math.max(a, Math.min(b, v));
const hasard = (a, b) => a + Math.random() * (b - a);
const auHasard = (t) => t[Math.floor(Math.random() * t.length)];
const hacher = (s) => { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
const couleurSure = (c, defaut = "#5AA9E6") => (/^#[0-9a-f]{6}$/i.test(c || "") ? c : defaut);
const melange = (c, vers, t) => {
  const a = parseInt(c.slice(1), 16), b = parseInt(vers.slice(1), 16);
  const k = (d) => Math.round(((a >> d) & 255) * (1 - t) + ((b >> d) & 255) * t);
  return `rgb(${k(16)},${k(8)},${k(0)})`;
};
const POINTS = {     // petits dessins des bulles, en « pixels » comme le reste
  "?": ["01110", "10001", "00001", "00110", "00100", "00000", "00100"],
  "!": ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
  ok: ["0000001", "0000011", "1000110", "1101100", "0111000", "0010000"],
  note: ["00111", "00101", "00100", "00100", "01100", "11100", "01000"],
  z: ["11110", "00010", "00100", "01000", "11110"],
  goutte: ["00100", "00100", "01110", "11111", "11111", "01110"],
  coeur: ["0110110", "1111111", "1111111", "0111110", "0011100", "0001000"],
};
// La goutte d'eau, quand on boit à la fontaine : en couleurs, dessinée ici pixel par pixel (1.0.39).
const GOUTTE = { tons: { a: "#4AA3DF", b: "#8FD3F6", c: "#62B8EC", w: "#F2FBFF" },
  grille: ["....a....", "...aba...", "...aba...", "..abbba..", "..abwba..", ".abwbbba.", ".abwbbba.", "abbbbbbca", "abbbbbcca", "abbbbccca", ".abbccca.", "..aaaaa.."] };
const TONS = { "?": "#C8860B", "!": "#D0343B", ok: "#2E9E57", note: "#5B6CB8", z: "#6A7390", goutte: "#2E97CC", coeur: "#E5484D", "…": "#4A4F60" };

// ------------------------------------------------------------------------------------ le monde (partagé)
// L'état de la scène vit ici, pas dans le canvas : la page « agents » de l'écran tourne avec d'autres pages,
// et à chaque retour un canvas neuf est créé. Le bureau, lui, reprend là où il en était.
// 1.0.41 — postits : les post-it des tâches collés au tableau (un par agent au plus) ; commandes : les agents dont le
// patron doit coller le post-it, dans l'ordre ; poubelle : les couleurs jetées (bornée) ; seuil : 4 ou 5, tiré à chaque
// vidage ; jets : les post-it en vol vers la poubelle ; eclats : les étincelles du ménage ; menageApres : pas de
// nouveau passage avant ; eau, croq : niveaux des distributeurs du chat (0 à 1) ; repasApres : pas de repas avant ;
// saletes : les taches au sol (bornées) ; salirApres : pas de nouvelles traces de pas avant.
// 1.0.48 — mission : la mission d'équipe telle que les données la donnent (nettoyée par lireMission, null sinon) ; grand :
// son grand post-it dans la scène (un seul à la fois, voir piloterMission) ; reunionVue : le numéro de la dernière mission
// dont l'équipe s'est réunie (une mission reprise après une question ne refait pas la réunion).
const monde = { persos: new Map(), t: 0, amorce: false, occupe: {}, postits: [], confettis: [], porte: 0,
  bloque: null, porteP: 0, contexte: { tour: "" }, envie: null, impression: -99, glouglou: -99, reglages: {}, vu: 0, flocons: null, nuit: false,
  commandes: [], poubelle: [], seuil: 5, jets: [], eclats: [], menageApres: 0,
  eau: 1, croq: 1, repasApres: 25, saletes: [], salirApres: 45, portePris: 0, mission: null, grand: null, reunionVue: -1 };
const nouveauSeuil = () => (Math.random() < 0.5 ? 4 : 5);
monde.seuil = nouveauSeuil();

// pi : où en est le post-it de sa tâche — null (aucun), "attente" (le patron doit le coller), "tableau", "main" (il le
// porte), "bureau" (collé sur son bureau). piCouleur : sa couleur, fixée quand la tâche est confiée.
// tient : ce qu'il a en main — la couleur d'un post-it, ou (1.0.48) la liste des couleurs du grand post-it d'une mission.
// missionN : le numéro de mission que porte son run (null : tâche individuelle) ; reunion : il est de la réunion en cours.
function nouveauPerso(o) {
  return { id: "", nom: "", couleur: "#5AA9E6", sprite: 0, equipe: true, bureau: -1, etat: "en_attente", etatVu: undefined, prog: 0,
    x: 0, y: 0, dir: "bas", pose: "debout", assise: 0, chemin: null, ic: 0, noeud: -1, marche: 0, allure: 1, attente: 0,
    file: [], bulle: null, saut: -99, secoue: -99, tourne: null, frappe: hasard(0, 9), prochainTour: 0, poste: null, mission: null,
    part: false, fini: false, alpha: 1, discute: 0, slot: null, tourVu: -1, cede: false, patron: false, chat: false,
    tache: "", resultat: "", etape: "", etapeDite: "", nRep: 0, repA: 0, parleA: -99,
    sur: -1, dodo: false, vol: null, haut: 0, frotte: null, cote: "droite", contentA: -99, prochain: 0, fuite: false,
    pi: null, piT0: 0, piCouleur: "#5AA9E6", tient: null, missionN: null, reunion: false, menage: false, outil: null, ie: 0, eclatA: 0, eclatT: 0, frotteA: 0, cible: null, mange: 0, visite: false, cabinet: false, sort: false, ditApres: 0, ditQuoi: 0, ...o };
}
const siegeDe = (p) => SIEGES[p.bureau];
const auSiege = (p) => p.bureau >= 0 && !p.chemin && p.noeud === G.idx["siege" + p.bureau];
/** Au travail pour de bon (1.0.41) : sa tâche est en cours ET son post-it est sur son bureau (avant, il l'attend). */
const auTravail = (p) => p.etat === "travaille" && (p.pi === "bureau" || p.pi === null);
const quitter = (p) => { if (p.poste && monde.occupe[p.poste] === p.id) delete monde.occupe[p.poste]; p.poste = null; };
const occuper = (p, nom) => { quitter(p); if (nom) { monde.occupe[nom] = p.id; p.poste = nom; } };
const libre = (nom) => !monde.occupe[nom] && !(VOISINS[nom] && monde.occupe[VOISINS[nom]]);
const poser = (p, nom) => { const n = G.noeuds[G.idx[nom]]; p.x = n.x; p.y = n.y; p.noeud = G.idx[nom]; p.chemin = null; };

/** Assis, on ne reste pas figé : un coup d'œil à l'écran (il est à droite), ou autour de soi quand on n'a rien à faire. */
function regardAssis(p, t) {
  if (p.tourne) return p.tourne;
  const u = t + p.frappe * 7.3;
  if (p.etat === "travaille") return u % 9.5 > 7.3 ? "droite" : "haut";
  if (monde.nuit || (p.etat !== "en_attente" && p.etat !== "termine")) return "haut";
  const v = u % 19;
  return v > 12.4 && v < 13.9 ? "droite" : v > 16 && v < 17.2 ? "gauche" : "haut";
}

// --- actions : chaque personnage déroule une petite file d'actions, l'une après l'autre
const A = {
  aller: (vers, allure = 1) => ({ a: "aller", vers, allure }),
  pause: (d) => ({ a: "pause", d }),
  tourner: (dir) => ({ a: "tourner", dir }),
  asseoir: () => ({ a: "pose", pose: "assis" }),
  lever: () => ({ a: "pose", pose: "debout" }),
  bulle: (icone, d = 2.4) => ({ a: "bulle", icone, d }),
  fn: (fn) => ({ a: "fn", fn }),
  sauter: (x, y, h = 30, d = 0.42) => ({ a: "saut", x, y, h, d }),      // un bond jusqu'à (x, y), hors du réseau (le chat)
  attendre: (poste, max = 12) => ({ a: "attendre", poste, max }),       // attendre qu'un poste se libère (au plus max s), puis le prendre
};
const dire = (p, icone, d = 2.4) => { p.bulle = { icone, t0: monde.t, d }; };
/** Dit une phrase : la bulle montre le texte, le temps de le lire (1.0.39 — avant, trois petits points). */
const parler = (p, phrase, d) => { if (phrase) { p.bulle = { texte: phrase, t0: monde.t, d: d ?? dureeLecture(phrase) }; p.parleA = monde.t; } };
const alea = () => Math.floor(Math.random() * 1e6);
/** Ce qui se passe au bureau en ce moment : les conversations en tiennent compte. */
function contexte() {
  const m = monde, a = ambiance(m.reglages);
  return { nuit: a.mode === "nuit", neige: a.neige, postits: m.postits.length, tour: m.contexte.tour, poubelle: m.poubelle.length, sale: m.saletes.length,
    mission: Boolean(m.grand && m.grand.etape === "tableau"),
    distants: [...m.persos.values()].filter((q) => !q.equipe && !q.patron && !q.chat && !q.menage && !q.fini && q.alpha !== 0).length };
}

function executer(p, t) {
  const act = p.file[0];
  if (!act) return;
  if (act.t0 === undefined) act.t0 = t;
  let fini = false;
  if (act.a === "aller") {
    if (!act.parti) {
      if (p.chemin) return;                                  // finit d'abord le tronçon en cours
      const but = G.idx[act.vers];
      if (p.noeud === but) fini = true;
      else { p.chemin = tracer(p.noeud, but); p.ic = 0; p.allure = act.allure; act.parti = true; if (!p.chemin.length) { p.chemin = null; fini = true; } }
    } else if (!p.chemin) fini = true;
  } else if (act.a === "pause") fini = t - act.t0 >= act.d;
  else if (act.a === "tourner") { p.dir = act.dir; fini = true; }
  else if (act.a === "pose") { p.pose = act.pose; if (act.pose === "assis") p.dir = "haut"; fini = true; }
  else if (act.a === "bulle") { dire(p, act.icone, act.d); fini = true; }
  else if (act.a === "fn") { if (act.fn(p, t) === "stop") return; fini = true; }      // "stop" : la fonction a remplacé la file
  else if (act.a === "attendre") {
    if (libre(act.poste) || monde.occupe[act.poste] === p.id) { occuper(p, act.poste); fini = true; }
    else if (t - act.t0 > act.max) fini = true;               // trop long : on y va quand même (on ne reste jamais bloqué)
  }
  else if (act.a === "saut") {
    if (!act.parti) { p.vol = { x0: p.x, y0: p.y, x1: act.x, y1: act.y, h: act.h, t0: t, d: act.d }; act.parti = true; }
    else if (!p.vol) fini = true;
  }
  if (fini) { p.file.shift(); if (p.file.length) executer(p, t); }
}

/** On laisse tomber ce qu'on faisait : le trajet en cours s'arrête au prochain point, le poste occupé est rendu. */
function interrompre(p) {
  quitter(p);
  p.file = []; p.tourne = null; p.discute = 0; p.tient = null; p.outil = null;
  if (p.bulle && p.bulle.d > 1e6) p.bulle = null;
  if (p.chemin) { p.chemin = [p.chemin[Math.min(p.ic, p.chemin.length - 1)]]; p.ic = 0; }
}

/** Retour au bureau, toutes affaires cessantes ; on s'y assoit (ou on y reste debout : assis = false). */
function rentrer(p, allure = 1, assis = true) {
  interrompre(p);
  if (!auSiege(p)) { p.pose = "debout"; p.file.push(A.aller("siege" + p.bureau, allure)); }
  if (assis) { if (p.pose !== "assis" || p.file.length) p.file.push(A.asseoir()); }
  else p.file.push(A.lever());
}

function feter(p, t) {
  p.saut = t; parler(p, PAROLES.fini(p), 3);
  const s = siegeDe(p), tons = ["#E5484D", "#E8A33D", "#7FBF8E", "#5AA9E6", "#B57BE0", "#F6D34A", couleurSure(p.couleur)];
  for (let i = 0; i < 44; i++) monde.confettis.push({ x: (s ? s.x : p.x) + hasard(-14, 14), y: p.y - 118 + hasard(-8, 8), vx: hasard(-95, 95), vy: hasard(-250, -90), c: auHasard(tons), t0: t, d: hasard(1.2, 2), l: auHasard([5, 6, 7]) });
}

// ------------------------------------------------------------------------------------ le post-it de chaque tâche (1.0.41)
const ACTIFS = ["travaille", "besoin_aide", "erreur"];
const postitDe = (id) => monde.postits.find((e) => e.id === id) || null;
const xPoste = (nom) => G.noeuds[G.idx[nom]].x;
const centrePlace = (i) => [POSTIT.places[i][0] + POSTIT.c / 2, POSTIT.places[i][1] + POSTIT.c / 2];
/** Son post-it n'est plus ni à coller ni au tableau. */
function retirerPostit(p) {
  const m = monde;
  if (m.commandes.includes(p.id)) m.commandes = m.commandes.filter((id) => id !== p.id);
  if (m.postits.some((e) => e.id === p.id)) m.postits = m.postits.filter((e) => e.id !== p.id);
}
/** Sans cérémonie (chargement, page cachée, image fixe) : le post-it est déjà où il doit être — sur le bureau de celui
 *  qui a une tâche en cours, nulle part sinon. */
function regler(p) {
  retirerPostit(p);
  p.pi = p.equipe && ACTIFS.includes(p.etat) && !enMission(p) ? "bureau" : null;
  p.piCouleur = couleurSure(p.couleur);
}
/** Une tâche vient de lui être confiée : le patron devra coller son post-it au tableau. */
function commander(p, t) {
  retirerPostit(p);
  p.pi = "attente"; p.piT0 = t; p.piCouleur = couleurSure(p.couleur);
  monde.commandes.push(p.id);
  if (monde.commandes.length > 6) monde.commandes = monde.commandes.slice(-6);
}
function jeterDans(couleur) {
  const m = monde;
  m.poubelle.push(couleurSure(couleur));
  if (m.poubelle.length > POUBELLE_MAX) m.poubelle.splice(0, m.poubelle.length - POUBELLE_MAX);
}
/** Une étincelle de propreté en (x, y) ; prof : sa profondeur (par défaut, posée au sol là où elle est). */
function eclat(x, y, t, d, prof = y) {
  monde.eclats.push({ x, y, t0: t, d, prof });
  if (monde.eclats.length > 48) monde.eclats.shift();
}
/** Une tache de plus, à un endroit encore propre de ce genre-là (rien si tout est pris, ou s'il y en a déjà trop). */
function salir(type, couleur) {
  const m = monde;
  if (m.saletes.length >= SALE.max) return false;
  const libres = SALE[type].map((e, i) => i).filter((i) => !m.saletes.some((s) => s.type === type && s.place === i));
  if (!libres.length) return false;
  const place = auHasard(libres), [noeud, dx, dy] = SALE[type][place], n = G.noeuds[G.idx[noeud]];
  m.saletes.push({ type, place, noeud, x: n.x + dx, y: n.y + dy, c: couleur ? couleurSure(couleur) : null, essais: 0 });
  return true;
}
/** Les post-it encore en vol tombent tout de suite dans la poubelle (on ne rejoue pas ce qu'on n'a pas vu). */
function atterrirTout() { for (const j of monde.jets) { if (j.rate) j.rate.cache = false; else jeterDans(j.c); } monde.jets = []; }
/** Où se tient celui qui tient un post-it (sa main), en pixels du décor. */
function main(p) {
  const s = ECHELLE * persp(p.y), cote = p.dir === "gauche" ? -1 : 1;
  return { x: p.x + cote * (p.dir === "haut" || p.dir === "bas" ? 25 : 21) * s, y: p.y - 52 * s };
}
/** Un poste libre devant le tableau, le plus proche de x (null : tous pris). */
function posteVers(x, aussi = null) {
  const libres = POSTES_TABLEAU.filter((n) => libre(n) || monde.occupe[n] === aussi);
  libres.sort((a, b) => Math.abs(xPoste(a) - x) - Math.abs(xPoste(b) - x));
  return libres[0] || null;
}
/** Où le patron va coller le prochain post-it : une place libre du tableau, et le poste libre qui en est le plus près. */
function planCollage() {
  const prises = new Set([...monde.postits.map((e) => e.place), ...placesDuGrand()]), postes = POSTES_TABLEAU.filter(libre);
  let mieux = null;
  POSTIT.places.forEach((_, place) => {
    if (prises.has(place)) return;
    const [cx, cy] = centrePlace(place);
    for (const poste of postes) {
      const cout = Math.abs(cx - xPoste(poste)) + (cy > 130 ? 30 : 0);      // de préférence en haut : on le voit mieux
      if (!mieux || cout < mieux.cout) mieux = { place, poste, cout };
    }
  });
  return mieux;
}
/** Il va au tableau prendre son post-it (il disparaît du tableau, il l'a en main). */
function chercher(p, poste) {
  return [A.lever(), A.pause(0.3), A.attendre(poste, 10), A.aller(poste, 1.3), A.tourner("haut"), A.pause(0.5),
    A.fn((q) => {
      const e = postitDe(q.id);
      if (e) { monde.postits = monde.postits.filter((x) => x !== e); q.pi = "main"; q.piCouleur = couleurSure(e.couleur); }
    }),
    A.pause(0.35), A.fn(quitter)];
}
/** Il le froisse et le lance dans la poubelle : la boule fait un petit vol en cloche. Une fois sur cinq, raté : elle
 *  tombe par terre (du papier à ramasser pour le ménage), s'il reste un endroit propre près de la poubelle. */
function lancer(q, t) {
  if (q.pi === "main") {
    const h = main(q), m = monde;
    const rate = Math.random() < 0.2 && salir("papier", q.piCouleur) ? m.saletes[m.saletes.length - 1] : null;
    if (rate) rate.cache = true;                              // elle n'est par terre qu'une fois tombée
    m.jets.push(rate ? { x0: h.x, y0: h.y, x1: rate.x, y1: rate.y - 3, t0: t, d: 0.7, c: q.piCouleur, rate }
      : { x0: h.x, y0: h.y, x1: CORBEILLE.x + hasard(-4, 4), y1: CORBEILLE.y - CORBEILLE.h * CORBEILLE.echelle + 9, t0: t, d: 0.55, c: q.piCouleur });
    if (m.jets.length > 12) { const j = m.jets.shift(); if (j.rate) j.rate.cache = false; else jeterDans(j.c); }
  }
  q.pi = null;
}
/** Il décolle son post-it, va le jeter dans la poubelle (fete : en disant ce qu'il a fait), puis rentre s'asseoir. */
function versPoubelle(p, fete) {
  return [A.fn((q) => { if (q.pi === "bureau") q.pi = "main"; }), A.attendre("poubelle", 25), A.aller("poubelle", 1.05), A.tourner(regard("poubelle")),
    A.pause(0.35), A.fn(lancer), A.pause(0.75),
    ...(fete ? [A.fn((q) => parler(q, PAROLES.postit(q))), A.pause(2.4)] : [A.pause(0.3)]),
    A.fn(quitter), A.aller("siege" + p.bureau), A.asseoir()];
}
/** Ce qu'il fait de son post-it quand sa tâche n'est plus en cours : il le jette (en allant d'abord le prendre au
 *  tableau s'il y est encore) ; s'il n'était pas encore collé, la commande est annulée. Renvoie la suite d'actions. */
function debarrasser(p, fete) {
  if (p.pi === "attente") { retirerPostit(p); p.pi = null; }
  if (p.pi === "tableau") {
    const e = postitDe(p.id);
    if (!e) { p.pi = null; return []; }
    const x = centrePlace(e.place)[0];
    const poste = posteVers(x, p.id) || [...POSTES_TABLEAU].sort((a, b) => Math.abs(xPoste(a) - x) - Math.abs(xPoste(b) - x))[0];      // pris : il attendra
    return [...chercher(p, poste), ...versPoubelle(p, fete)];
  }
  return p.pi === "bureau" || p.pi === "main" ? versPoubelle(p, fete) : [];
}

// ------------------------------------------------------------------------------------ la mission d'équipe (1.0.48)
// Une tâche confiée à plusieurs agents à la fois. Les données (contexte.mission, nettoyé par lireMission) disent où elle
// en est ; la scène, elle, mène son grand post-it (monde.grand) d'étape en étape :
//   « attente » (le patron doit le coller) → « route » (il le porte) → « tableau » (collé ; « pret » une fois annoncé).
// Au tableau : la réunion (reunion : 0 à faire, 1 en cours, 2 faite ou sautée), puis le travail ; à la fin (« fin ») :
// « fete » (mission réussie : fête d'équipe, puis le rapporteur — « preneur » — le décroche) ou « patron » (erreur,
// question, ou pas de rapporteur : le patron vient le décrocher). Chaque étape a son garde-fou : rien ne reste bloqué,
// aucun grand post-it ne reste orphelin.
const ETATS_MISSION = ["travaille", "termine", "besoin_aide", "erreur", "annulee"];
const PHASES_MISSION = ["reunion", "travail", "synthese", "fini"];
const ETATS_MEMBRE = ["attend", "travaille", "termine", "erreur"];
/** Membre d'une mission d'équipe : son run porte un numéro de mission, ou la mission en cours le compte parmi les siens.
 *  Il n'a alors aucun post-it à lui (ni commande, ni post-it sur son bureau, ni boulette à la fin). */
const enMission = (p) => Boolean(p.equipe && (p.missionN !== null || (monde.mission?.etat === "travaille" && monde.mission.ids.has(p.id))));
/** Ce que la mission dit de lui (sa part, son état), s'il en est ; null sinon. */
const membreDe = (p) => (p && monde.mission && monde.mission.etat !== "annulee" ? monde.mission.parId.get(p.id) || null : null);
/** Un membre de la mission, présent dans la scène, avec son bureau. */
const membrePresent = (p) => Boolean(p && p.equipe && !p.part && p.bureau >= 0 && membreDe(p));
const membresPresents = () => (monde.mission ? monde.mission.membres.map((mb) => monde.persos.get(mb.id)).filter(membrePresent) : []);
const couleursMission = (mi) => (mi ? mi.membres.map((mb) => mb.couleur) : []);
const reunionEnCours = () => Boolean(monde.grand && monde.grand.reunion === 1);
/** Pendant que la mission court, ce qu'elle dit de ce membre au travail (sa part) : de quoi marquer son bureau ; null sinon. */
const marqueMission = (p) => (p && p.equipe && p.etat === "travaille" && monde.mission?.etat === "travaille" ? membreDe(p) : null);

/**
 * La mission telle que les données la donnent, nettoyée — ou null si elle est mal formée. On ne fait confiance à rien :
 * numéro entier, états dans leurs listes, textes passés par propre(), couleurs par couleurSure(). Ses membres sont des
 * agents de l'équipe reçue (rangés sous « e:<id> », comme synchroniser() les range) : un inconnu est ignoré, six au plus.
 * Une mission sans aucun membre connu ne montre rien.
 */
function lireMission(v, equipe) {
  try {
    if (!v || typeof v !== "object" || Array.isArray(v)) return null;
    const n = v.n, etat = v.etat;
    if (!Number.isSafeInteger(n) || n < 0 || !ETATS_MISSION.includes(etat)) return null;
    const connus = new Map();
    objets(equipe).slice(0, 6).forEach((a, i) => { const id = cleEquipe(a, i); if (!connus.has(id)) connus.set(id, couleurSure(a.couleur)); });
    const membres = [], parId = new Map();
    for (const x of objets(Array.isArray(v.membres) ? v.membres.slice(0, 64) : [])) {
      if (typeof x.id !== "string" && !Number.isFinite(x.id)) continue;
      const id = "e:" + String(x.id).slice(0, 48);
      if (!connus.has(id) || parId.has(id)) continue;
      const mb = { id, couleur: couleurSure(x.couleur, connus.get(id)), part: propre(x.part, 120), etat: ETATS_MEMBRE.includes(x.etat) ? x.etat : "attend" };
      membres.push(mb); parId.set(id, mb);
    }
    if (!membres.length) return null;
    const r = typeof v.rapporteur === "string" || Number.isFinite(v.rapporteur) ? "e:" + String(v.rapporteur).slice(0, 48) : "";
    return { n, etat, phase: PHASES_MISSION.includes(v.phase) ? v.phase : "travail", tache: propre(v.tache, 200), resultat: propre(v.resultat, 300),
      prog: borne(Number(v.progression) || 0, 0, 100), membres, parId, ids: new Set(parId.keys()), rapporteur: parId.has(r) ? r : null };
  } catch { return null; }
}

/** Il ne garde aucun post-it individuel : à coller ou au tableau, il disparaît ; sur son bureau ou en main, il part à la poubelle. */
function sansPostit(p) {
  if (!p.pi) return;
  if (p.pi === "bureau" || p.pi === "main") jeterDans(p.piCouleur);
  retirerPostit(p); p.pi = null;
}
/** Les deux places du tableau que couvre le grand post-it, collé ou en route (aucune sinon). */
const placesDuGrand = () => { const g = monde.grand; return g && g.paire >= 0 && g.etape !== "attente" ? GRAND.paires[g.paire] : []; };
/** Deux places voisines du tableau pour le grand post-it : la première paire libre, du centre vers les bords. */
function choisirPaire() {
  const prises = new Set(monde.postits.map((e) => e.place));
  const i = GRAND.paires.findIndex((paire) => paire.every((k) => !prises.has(k)));
  return i >= 0 ? i : 0;      // dix paires, six post-it au plus : toutes prises seulement si ceux-ci alternent — jamais bloqué pour autant
}
/** Le carré du grand post-it au tableau, en pixels du décor : [x, y, côté] — centré sur sa paire de places. */
function boiteGrand(paire) {
  const [a, b] = GRAND.paires[paire] || GRAND.paires[0], [xa, ya] = POSTIT.places[a], [xb, yb] = POSTIT.places[b];
  const cx = (Math.min(xa, xb) + Math.max(xa, xb) + POSTIT.c) / 2, cy = (ya + yb + POSTIT.c) / 2;
  return [cx - GRAND.c / 2, cy - GRAND.c / 2, GRAND.c];
}
const centreGrand = (paire) => boiteGrand(paire)[0] + GRAND.c / 2;
/** Le poste du tableau le plus proche du grand post-it : un libre, sinon le plus proche quand même (il attendra). */
const posteGrand = (g, aussi) => posteVers(centreGrand(g.paire), aussi) || [...POSTES_TABLEAU].sort((a, b) => Math.abs(xPoste(a) - centreGrand(g.paire)) - Math.abs(xPoste(b) - centreGrand(g.paire)))[0];

const nouveauGrand = (mi, t) => ({ n: mi.n, couleurs: couleursMission(mi), etape: "attente", paire: -1, t0: t, t1: t, pret: false,
  reunion: monde.reunionVue === mi.n ? 2 : 0, r: null, fin: null, tFin: 0, tPatron: 0, preneur: null, patronApres: 0, redigeA: 0 });
/** Il est collé au tableau (sur une paire de places encore libre), tout de suite. */
function poserGrand(g, t) {
  if (g.paire < 0 || GRAND.paires[g.paire].some((k) => monde.postits.some((e) => e.place === k))) g.paire = choisirPaire();
  Object.assign(g, { etape: "tableau", t1: t, pret: true });
}
/** Les membres réunis devant le tableau retournent tout de suite à leur place. */
function libererReunion() {
  for (const p of monde.persos.values()) if (p.reunion) { p.reunion = false; if (p.equipe && !p.part) rentrer(p); }
  if (monde.grand && monde.grand.reunion === 1) { monde.grand.reunion = 2; monde.grand.r = null; }
}
/** Le grand post-it disparaît, sans cérémonie (mission annulée, effacée ou remplacée). */
function retirerGrand() { libererReunion(); monde.grand = null; }
/** Sans cérémonie (chargement, page cachée, image fixe, remise en place) : le grand post-it est au tableau si la mission
 *  court, nulle part sinon ; personne n'est en réunion ni n'en tient un en main. */
function reglerMission() {
  const m = monde, mi = m.mission;
  for (const p of m.persos.values()) { p.reunion = false; if (Array.isArray(p.tient)) p.tient = null; }
  if (mi && mi.etat === "travaille") {
    const g = m.grand && m.grand.n === mi.n ? m.grand : nouveauGrand(mi, m.t);
    Object.assign(g, { couleurs: couleursMission(mi), reunion: 2, r: null, fin: null, preneur: null });
    if (g.etape !== "tableau") poserGrand(g, m.t - 1); else g.pret = true;
    m.grand = g; m.reunionVue = mi.n;
  } else m.grand = null;
}

/** Il le froisse et le lance dans la poubelle (une boule de la couleur de la première bande). */
function lancerGrand(q, t) {
  if (Array.isArray(q.tient) && q.tient.length) {
    const h = main(q), m = monde;
    m.jets.push({ x0: h.x, y0: h.y, x1: CORBEILLE.x + hasard(-4, 4), y1: CORBEILLE.y - CORBEILLE.h * CORBEILLE.echelle + 9, t0: t, d: 0.55, c: couleurSure(q.tient[0]) });
    if (m.jets.length > 12) { const j = m.jets.shift(); if (j.rate) j.rate.cache = false; else jeterDans(j.c); }
  }
  q.tient = null;
}
/**
 * Le patron colle au tableau le grand post-it (comme coller() pour un post-it de tâche) : il sort, le grand post-it à la
 * main, va au poste le plus proche de sa place, le colle, l'annonce à toute l'équipe — et ce n'est qu'après (pret) que les
 * membres viennent se réunir. La mission a échoué entre-temps : il ne le colle pas, dit pourquoi et le rapporte chez lui.
 */
function collerGrand(p, g, plan) {
  const cache = p.alpha === 0;
  interrompre(p);
  p.mission = "postit";
  occuper(p, plan.poste);
  Object.assign(g, { etape: "route", paire: plan.paire, t1: monde.t });
  p.file = cache ? [A.pause(0.45), A.fn((s) => { s.alpha = 1; s.dir = "gauche"; })] : [];      // le temps que la porte s'ouvre
  p.file.push(A.fn((s) => { if (monde.grand === g) s.tient = g.couleurs.slice(); }), A.aller(plan.poste, 1.4), A.tourner("haut"), A.pause(0.45),
    A.fn((s, tt) => {
      const m = monde, mi = m.mission;
      if (m.grand !== g || !mi || mi.n !== g.n) { s.tient = null; return; }      // annulée, effacée ou remplacée en chemin
      if (mi.etat === "erreur" || mi.etat === "besoin_aide") { m.grand = null; parler(s, PAROLES.mission.retrait(mi.etat, alea()), 2.8); return; }
      s.tient = null;
      poserGrand(g, tt); g.pret = false;
      // il recule d'un pas vers l'équipe (au second rang de la réunion, encore libre) et se tourne vers elle pour
      // l'annoncer : sa bulle, plus bas, ne cache pas le grand post-it qu'il vient de coller
      const x = centreGrand(g.paire), recul = [...REUNION.arriere].sort((a, b) => Math.abs(xPoste(a) - x) - Math.abs(xPoste(b) - x)).find(libre);
      if (!recul) { s.tourne = null; s.dir = "bas"; parler(s, PAROLES.mission.annonce(mi, alea()), 2.8); return; }
      occuper(s, recul);
      s.file.splice(1, 0, A.aller(recul, 1.1), A.tourner("bas"), A.fn((q) => { if (monde.grand === g) parler(q, PAROLES.mission.annonce(monde.mission, alea()), 2.8); }));
    }),
    A.pause(2.4), A.fn((s) => { if (monde.grand === g) g.pret = true; quitter(s); }));
}
/** Le patron vient décrocher le grand post-it (erreur, question, ou réussite sans rapporteur) et le rapporte chez lui. */
function decrocherPatron(p, g, poste) {
  const cache = p.alpha === 0;
  interrompre(p);
  p.mission = "postit"; g.preneur = PATRON.id;
  occuper(p, poste);
  p.file = cache ? [A.pause(0.45), A.fn((s) => { s.alpha = 1; s.dir = "gauche"; })] : [];
  p.file.push(A.aller(poste, 1.35), A.tourner("haut"), A.pause(0.45),
    A.fn((s) => {
      const m = monde;
      if (m.grand !== g) return;
      s.tient = g.couleurs.slice(); m.grand = null;
      parler(s, PAROLES.mission.retrait(m.mission && m.mission.n === g.n ? m.mission.etat : "termine", alea()), 2.8);
    }),
    A.pause(2.4), A.fn(quitter));
}
/** Le rapporteur, la fête finie, va décrocher le grand post-it, dit la réponse de l'équipe, le jette, rentre s'asseoir. */
function decrocherAgent(p, g) {
  const poste = posteGrand(g, p.id), retour = [A.fn(quitter), A.aller("siege" + p.bureau), A.asseoir()];
  return [A.lever(), A.pause(0.3), A.attendre(poste, 12), A.aller(poste, 1.2), A.tourner("haut"), A.pause(0.5),
    A.fn((q) => {
      const m = monde;
      if (m.grand !== g) { q.file = retour; return "stop"; }      // déjà décroché (ou remplacé) : il rentre
      q.tient = g.couleurs.slice(); m.grand = null;
      parler(q, PAROLES.mission.bilan(m.mission && m.mission.n === g.n ? m.mission : null));
    }),
    A.pause(2.6), A.fn(quitter), A.attendre("poubelle", 25), A.aller("poubelle", 1.05), A.tourner(regard("poubelle")), A.pause(0.35),
    A.fn(lancerGrand), A.pause(0.75), ...retour];
}

/** Les places de la réunion pour k membres : le premier rang (ses postes libres d'abord), le second rang s'il le faut ;
 *  rangées de gauche à droite. Une place encore prise par un passant : on attendra qu'il s'en aille. */
function placesReunion(k) {
  const pool = k <= REUNION.avant.length ? REUNION.avant : [...REUNION.avant, ...REUNION.arriere];
  return [...pool.filter(libre), ...pool.filter((n) => !libre(n))].slice(0, k).sort((a, b) => xPoste(a) - xPoste(b));
}
/** La réunion : chacun se lève et va à sa place devant le tableau (ceux de gauche à gauche), tourné vers lui. */
function lancerReunion(g, t) {
  const qui = membresPresents().sort((a, b) => SIEGES[a.bureau].x - SIEGES[b.bureau].x || a.bureau - b.bureau);
  monde.reunionVue = g.n;
  if (!qui.length) { g.reunion = 2; return; }
  const places = placesReunion(qui.length);
  g.reunion = 1; g.r = { debut: t, places: {}, dits: new Set(), parle: false, prochaine: 0, depart: false };
  qui.forEach((p, k) => {
    interrompre(p); sansPostit(p);
    p.reunion = true; g.r.places[p.id] = places[k];
    p.file = [A.lever(), A.pause(0.3 + k * 0.35), A.attendre(places[k], 15), A.aller(places[k], 1.15), A.tourner("haut")];
  });
}
/** Tous là (ou 25 s passées) : chacun dit sa part, de gauche à droite ; le rapporteur lance « C'est parti ! » ; on se disperse. */
function suivreReunion(g, t) {
  const r = g.r, qui = [...monde.persos.values()].filter((p) => p.reunion);
  if (!r || !qui.length) { g.reunion = 2; g.r = null; return; }
  const la = qui.filter((p) => !p.file.length && !p.chemin && p.noeud === G.idx[r.places[p.id]]).sort((a, b) => a.x - b.x);
  if (!r.parle && (la.length === qui.length || t - r.debut > 25)) { r.parle = true; r.prochaine = t + 0.5; }
  if (r.parle && t >= r.prochaine) {
    const p = la.find((q) => !r.dits.has(q.id));
    if (p) {
      r.dits.add(p.id);
      const ph = PAROLES.mission.part(membreDe(p), alea()), d = Math.min(2.6, dureeLecture(ph));
      parler(p, ph, d); r.prochaine = t + d + 0.2;
    } else if (!r.depart && la.length) {
      // le mot de la fin : par celui qui se tient le plus loin du grand post-it (sa bulle et son nom ne le cachent pas)
      const cx = centreGrand(g.paire), q = [...la].sort((a, b) => Math.abs(b.x - cx) - Math.abs(a.x - cx))[0];
      parler(q, PAROLES.mission.depart(alea()), 2.2); r.depart = true; r.prochaine = t + 2.4;
    } else { disperser(g); return; }
  }
  if (t - r.debut > 60) disperser(g);
}
/** Fin de la réunion : chacun retourne à son bureau, l'un après l'autre. */
function disperser(g) {
  let k = 0;
  for (const p of monde.persos.values()) {
    if (!p.reunion) continue;
    const poste = p.poste;
    p.reunion = false; interrompre(p); if (poste) occuper(p, poste);
    p.file = [A.pause(0.2 + 0.35 * k++), A.fn(quitter), A.aller("siege" + p.bureau, 1.1), A.asseoir()];
  }
  g.reunion = 2; g.r = null;
}
/** Un membre saute de joie à son bureau, sous des confettis aux couleurs de l'équipe. */
function feterEnEquipe(p, t) {
  p.saut = t; parler(p, PAROLES.mission.joie(alea()), 2.6);
  if (monde.confettis.length > 260) return;
  const s = siegeDe(p), tons = [...(monde.grand?.couleurs || []), "#F6D34A", "#E5484D", couleurSure(p.couleur)];
  for (let i = 0; i < 26; i++) monde.confettis.push({ x: (s ? s.x : p.x) + hasard(-14, 14), y: p.y - 118 + hasard(-8, 8), vx: hasard(-95, 95), vy: hasard(-250, -90), c: auHasard(tons), t0: t, d: hasard(1.2, 2), l: auHasard([5, 6, 7]) });
}
/** Mission réussie : chacun debout à son bureau, face à nous, la fête ; puis le rapporteur va décrocher le grand post-it
 *  (sans rapporteur présent, c'est le patron qui viendra). */
function demarrerFete(g, t) {
  libererReunion();
  const mi = monde.mission, qui = membresPresents(), r = qui.find((p) => p.id === mi.rapporteur) || null;
  Object.assign(g, { fin: "fete", tFin: t, preneur: r ? r.id : null, patronApres: t + 4 });
  qui.forEach((p, k) => {
    rentrer(p, 1.25, false);
    p.file.push(A.tourner("bas"), A.pause(0.15 + k * 0.22), A.fn(feterEnEquipe), A.pause(2.2),
      p === r ? A.fn((q) => { q.file = monde.grand === g ? decrocherAgent(q, g) : [A.asseoir()]; return "stop"; }) : A.asseoir());
  });
}

/** Une image de la mission d'équipe : son grand post-it, d'étape en étape (voir en tête de section). */
function piloterMission(t) {
  const m = monde, mi = m.mission;
  // qui n'est plus de la réunion (elle est finie, ou il n'est plus de la mission) retourne à sa place
  for (const p of m.persos.values()) if (p.reunion && (!m.grand || m.grand.reunion !== 1 || !membrePresent(p))) { p.reunion = false; if (p.equipe && !p.part) rentrer(p); }
  let g = m.grand;
  // plus de mission (effacée, annulée, mal formée), ou une autre déjà plus en cours : il disparaît, sans cérémonie
  if (g && (!mi || mi.etat === "annulee" || (mi.n !== g.n && mi.etat !== "travaille"))) { retirerGrand(); g = null; }
  // une nouvelle mission : son grand post-it remplace l'ancien (il n'y en a jamais qu'un)
  if (mi && mi.etat === "travaille" && (!g || g.n !== mi.n)) { if (g) retirerGrand(); g = m.grand = nouveauGrand(mi, t); }
  if (!g) return;
  g.couleurs = couleursMission(mi);
  const fin = mi.etat;
  if (g.etape === "attente") {
    if (fin === "erreur" || fin === "besoin_aide") { m.grand = null; return; }      // jamais collé : rien à décrocher
    if (t - g.t0 <= 30) return;                                // le patron va venir le coller…
    poserGrand(g, t);                                          // … ou, toujours occupé ailleurs : il y est quand même
  }
  if (g.etape === "route") {
    const pat = m.persos.get(PATRON.id);
    if (pat && pat.mission === "postit" && t - g.t1 <= 40) return;      // il le porte
    poserGrand(g, t);
  }
  if (!g.pret) { if (t - g.t1 > 8) g.pret = true; else return; }      // le patron finit de l'annoncer
  if (fin === "travaille") {
    if (g.reunion === 0) lancerReunion(g, t);
    else if (g.reunion === 1) suivreReunion(g, t);
    else if (mi.phase === "synthese" && t >= g.redigeA) {      // la synthèse : le rapporteur rédige la réponse
      const r = m.persos.get(mi.rapporteur);
      if (membrePresent(r) && auSiege(r) && r.assise === 1 && !r.file.length && !r.bulle) { parler(r, PAROLES.mission.redige, 3.2); g.redigeA = t + 9; }
    }
    return;
  }
  if (fin === "termine" && !g.fin) demarrerFete(g, t);
  else if ((fin === "erreur" || fin === "besoin_aide") && g.fin !== "patron") { libererReunion(); Object.assign(g, { fin: "patron", tFin: t, tPatron: t, preneur: null }); }
  if (g.fin === "fete" && !g.preneur && t >= g.patronApres) Object.assign(g, { fin: "patron", tPatron: t });
  // garde-fous : le rapporteur n'est plus là ou n'y arrive pas, le patron a été appelé ailleurs, personne ne vient
  if (g.preneur && g.preneur !== PATRON.id && (!membrePresent(m.persos.get(g.preneur)) || t - g.tFin > 40)) Object.assign(g, { fin: "patron", tPatron: t, preneur: null });
  if (g.preneur === PATRON.id && m.persos.get(PATRON.id)?.mission !== "postit") g.preneur = null;
  if (g.fin === "patron" && t - g.tPatron > 40) m.grand = null;
}

/** Une petite occupation pour un agent qui n'a rien à faire. */
function occupation(p) {
  const m = monde, choix = [];
  if (libre("fontaine")) choix.push("fontaine", "fontaine");
  const tab = ["tableau0", "tableau1", "tableau2", "tableau3"].filter(libre);
  if (tab.length) choix.push("tableau");
  if (libre("biblio")) choix.push("biblio");
  if (libre("imprimante")) choix.push("imprimante");
  const fen = ["fenetreG", "fenetreD"].filter(libre);
  if (fen.length) choix.push("fenetre");
  const collegues = [...m.persos.values()].filter((q) => q.equipe && q !== p && !q.part && q.pose === "assis" && q.assise === 1 && !q.file.length && !q.discute
    && (q.etat === "en_attente" || q.etat === "termine") && libre("aide" + q.bureau));
  if (collegues.length) choix.push("visite", "visite");
  if (!choix.length) return;
  const quoi = auHasard(choix), retour = [A.fn(quitter), A.aller("siege" + p.bureau), A.asseoir()];
  const f = [A.lever(), A.pause(0.35)];
  if (quoi === "fontaine") {
    occuper(p, "fontaine");
    f.push(A.aller("fontaine"), A.tourner(regard("fontaine")), A.pause(0.4), A.fn((q, tt) => { m.glouglou = tt; dire(q, "goutte", 2.6); }), A.pause(3.4), A.fn(() => { if (Math.random() < 0.5) salir("flaque"); }), A.tourner("bas"), A.pause(0.8));
  } else if (quoi === "tableau") {
    const poste = auHasard(tab); occuper(p, poste);
    f.push(A.aller(poste), A.tourner("haut"), A.pause(1.2), A.fn((q) => parler(q, PAROLES.tableau(contexte(), alea()))), A.pause(3.6));
  } else if (quoi === "biblio") {
    occuper(p, "biblio");
    f.push(A.aller("biblio"), A.tourner(regard("biblio")), A.pause(1), A.bulle("note", 2.2), A.pause(3.2));
  } else if (quoi === "imprimante") {
    occuper(p, "imprimante");
    m.impression = m.t;                                     // on lance l'impression de sa place, puis on va chercher la feuille
    f.push(A.aller("imprimante"), A.tourner("haut"), A.pause(0.9), A.fn(() => { m.impression = -99; if (Math.random() < 0.25) salir("papier"); }), A.pause(0.9));
  } else if (quoi === "fenetre") {
    const poste = auHasard(fen); occuper(p, poste);
    f.push(A.aller(poste), A.tourner("haut"), A.pause(2), A.bulle("note", 2.4), A.pause(3.6));
  } else {
    const q = auHasard(collegues), poste = "aide" + q.bureau; occuper(p, poste);
    const libreDeParler = () => q.pose === "assis" && !q.file.length && !q.part && (q.etat === "en_attente" || q.etat === "termine");
    const versLui = siegeDe(q).gauche ? "gauche" : "droite", versMoi = siegeDe(q).gauche ? "droite" : "gauche";     // on se fait face
    // ce qu'ils vont se dire : quatre répliques, à tour de rôle (« v » : moi, le visiteur ; « q » : lui)
    const repliques = PAROLES.visite(p, q, contexte(), alea());
    const total = repliques.reduce((somme, [, ph]) => somme + dureeLecture(ph) + 0.45, 0);
    q.discute = m.t + 30;                                     // il m'attend : il ne part pas se promener entre-temps
    f.push(A.aller(poste), A.tourner(versLui),
      A.fn((moi, tt) => {
        if (!libreDeParler()) { rentrer(moi); return "stop"; }      // il a été appelé ailleurs : je rentre
        q.tourne = versMoi; q.discute = tt + total + 1; moi.discute = tt + total + 1;
      }));
    for (const [qui, ph] of repliques) f.push(A.fn((moi) => { if (qui === "v") parler(moi, ph); else if (q.tourne) parler(q, ph); }), A.pause(dureeLecture(ph) + 0.45));
    f.push(A.fn((moi) => { q.tourne = null; q.discute = 0; moi.discute = 0; }));
  }
  p.file = f.concat(retour);
}

function reagir(p, avant, apres, t) {
  p.nRep = 0; p.repA = 0;
  if (enMission(p)) {
    // 1.0.48 — membre d'une mission d'équipe : pas de post-it à lui, pas de fête à lui, pas d'appel au patron depuis son
    // bureau ; il retourne s'asseoir (sauf s'il est en réunion) et c'est piloterMission qui mène la suite (réunion, fête)
    sansPostit(p);
    if (!p.reunion) rentrer(p, 1.3);
    p.prochainTour = t + hasard(14, 40);
    return;
  }
  if (apres === "travaille") {
    rentrer(p, 1.35);
    // 1.0.41 — une nouvelle tâche : le patron va coller son post-it au tableau. Une tâche relancée après une erreur ou
    // une question garde le sien (il est déjà sur le bureau, ou en route) ; un post-it d'une tâche précédente qu'il
    // n'avait pas encore jeté part à la poubelle.
    const reprise = avant === "besoin_aide" || avant === "erreur";
    if (!(p.pi === "attente" || p.pi === "tableau" || (reprise && p.pi))) {
      if (p.pi === "bureau" || p.pi === "main") jeterDans(p.piCouleur);
      commander(p, t);
    }
  } else if (apres === "termine" || apres === "en_attente") {
    // Fini : debout à sa place, face à nous, la fête ; puis il jette son post-it (à la place du post-it « Fait » qu'on
    // collait au tableau avant la 1.0.41). Remise à zéro : il le jette aussi, sans fête.
    const fete = apres === "termine" && avant === "travaille";
    const suite = debarrasser(p, fete);
    rentrer(p, 1.25, !(fete || suite.length));
    if (fete) p.file.push(A.tourner("bas"), A.pause(0.15), A.fn(feter), A.pause(1.9));
    p.file.push(...suite);
    if (fete && !suite.length) p.file.push(A.asseoir());
  } else if (apres === "besoin_aide" || apres === "erreur") {
    rentrer(p, 1.3, false);
    p.file.push(A.tourner("bas"));
  } else rentrer(p);
  p.prochainTour = t + hasard(14, 40);
}

// ------------------------------------------------------------------------------------ le chat
const titulaireDe = (i) => [...monde.persos.values()].find((q) => q.equipe && !q.part && q.bureau === i) || null;
const MOTS_DOUX = ["Bon chat.", "Coucou, toi !", "Tu ronronnes ?", "Viens là, minou."];
/** Il quitte le bureau où il s'était posé : l'agent reprend son travail, le chat saute par terre. */
function descendre(p) {
  const i = p.sur, n = G.noeuds[p.noeud], q = titulaireDe(i);
  if (q) { q.tourne = null; q.discute = 0; }
  p.sur = -1; p.pose = "debout";
  return [A.sauter(n.x, n.y, 22)];
}
/**
 * Le chat du bureau. Il dort dans son panier (surtout la nuit), se promène et s'assoit dans un coin tranquille, saute
 * sur le bureau d'un agent assis pour se faire caresser, vient se frotter aux jambes de quelqu'un, puis retourne dormir.
 * Il suit les mêmes allées que tout le monde ; seuls ses bonds (panier, bureau) sortent du réseau.
 */
function piloterChat(p, t) {
  const m = monde;
  if (p.sur >= 0 && !p.vol) {                                 // sur un bureau : on s'en va si l'agent se lève ou si le patron arrive
    const q = titulaireDe(p.sur);
    if (!q || q.pose !== "assis" || q.chemin || m.bloque === p.sur) { interrompre(p); p.file = descendre(p).concat(A.fn((c, tt) => { c.prochain = tt + hasard(1, 3); })); return; }
  }
  // 1.0.41 — le balai approche : le chat file dans son panier (et n'en sort pas tant que le ménage est là)
  const balai = m.persos.get(MENAGE.id);
  if (balai && OUTILS_SOL.includes(balai.outil) && !p.dodo && p.sur < 0 && !p.vol && !p.fuite && Math.hypot(balai.x - p.x, balai.y - p.y) < (balai.outil === "aspirateur" ? 250 : 190)) {
    interrompre(p);
    if (p.frotte) { p.x = p.frotte.x0; p.y = p.frotte.y0; p.frotte = null; }
    p.pose = "debout"; p.fuite = true; p.mange = 0; quitter(p); dire(p, "!", 1.2);
    // 1.0.47 — le balai arrive à l'instant où il vient de se poser sur un bureau (pas encore installé) : il saute
    // d'abord par terre, là d'où il venait, au lieu de partir à pied à travers le plateau.
    const sol = p.noeud >= 0 ? G.noeuds[p.noeud] : null;
    const perche = sol && Math.hypot(p.x - sol.x, p.y - sol.y) > 3;
    p.file = [...(perche ? [A.sauter(sol.x, sol.y, 22)] : []), A.aller("chat-panier", 1.6), A.sauter(PANIER.x, PANIER.y - 6, 18),
      A.fn((c, tt) => { c.dodo = true; c.fuite = false; c.pose = "debout"; c.prochain = tt + hasard(20, 45); })];
    return;
  }
  if (p.file.length || p.chemin || p.vol || p.frotte || t < p.prochain) return;
  if (p.dodo) {                                               // dans son panier
    if (balai) { p.prochain = t + hasard(6, 12); return; }
    if (!m.envie && Math.random() < (m.nuit ? 0.9 : 0.4)) { p.prochain = t + hasard(12, 30); if (Math.random() < 0.5) dire(p, "z", 3); return; }
    const n = G.noeuds[G.idx["chat-panier"]];
    p.file = [A.fn((c) => { c.dodo = false; c.pose = "debout"; c.cote = "gauche"; }), A.sauter(n.x, n.y, 18), A.pause(0.5)];
    p.prochain = 0;
    return;
  }
  // 1.0.44 — interrompu en plein bond (le patron arrive à ce bureau, par exemple), il s'est posé hors des allées, sur un
  // plateau, sans y être « installé » : il redescend d'un bond là d'où il venait, au lieu de traverser le bureau à pied.
  if (p.sur < 0 && p.noeud >= 0) {
    const n = G.noeuds[p.noeud];
    if (Math.hypot(p.x - n.x, p.y - n.y) > 3) { p.pose = "debout"; p.file = [A.sauter(n.x, n.y, 22), A.pause(0.3)]; return; }
  }
  const fin = A.fn((c, tt) => { c.prochain = tt + hasard(1.5, 5); });
  const assis = [...m.persos.values()].filter((q) => q.equipe && !q.part && q.pose === "assis" && q.assise === 1 && !q.file.length && !q.discute && !q.tourne
    && q.etat !== "besoin_aide" && q.etat !== "erreur" && libre("aide" + q.bureau) && libre("patron" + q.bureau));
  const debout = [...m.persos.values()].filter((q) => !q.chat && !q.menage && q.alpha !== 0 && !q.chemin && !q.part && !q.fini && q.assise === 0 && q.noeud >= 0 && !G.noeuds[q.noeud].impasse
    && G.noeuds[q.noeud].nom !== "patron-seuil" && q.y > 260 && q.y < 790);
  const choix = ["balade", "balade", m.nuit ? "panier" : "balade", "panier"];
  if (assis.length) choix.push("bureau", "bureau", "bureau");
  if (debout.length) choix.push("frotte", "frotte");
  // 1.0.41 — il a faim ou soif : pas plus d'un repas par minute ou deux ; devant une gamelle vide, il réclame
  const repas = t >= m.repasApres && !balai ? ["eau", ...(libre("fenetreD") ? ["croq"] : [])] : [];
  if (repas.length) choix.push("repas", "repas", "repas");
  const quoi = choix.includes(m.envie) ? m.envie : auHasard(choix);      // m.envie : pour les essais (on lui souffle quoi faire)
  m.envie = null;
  if (quoi === "repas" && repas.length) {
    const quel = m.envieRepas && repas.includes(m.envieRepas) ? m.envieRepas : auHasard(repas), croq = quel === "croq";
    m.envieRepas = null;
    m.repasApres = t + hasard(60, 130);
    if (croq) occuper(p, "fenetreD");                          // sa place, à droite des croquettes : personne à la fenêtre pendant ce temps
    p.file = [A.aller(croq ? "chat-croq" : "chat-eau", 0.9), A.fn((c) => { c.pose = "debout"; c.cote = croq ? "gauche" : "droite"; }), A.pause(0.4),
      A.fn((c, tt) => {
        if (m[quel] <= 0) { parler(c, auHasard(["Miaou ?!", "Miaou… c'est vide !"]), 2.4); return; }
        c.mange = tt; parler(c, croq ? "Crounch crounch…" : "Lap lap lap…", 3.2);
      }), A.pause(3.6),
      A.fn((c) => { if (c.mange) { m[quel] = Math.max(0, Math.round((m[quel] - GAMELLES.part) * 100) / 100); c.mange = 0; } quitter(c); }), A.pause(0.5), fin];
  } else if (quoi === "bureau") {
    const q = auHasard(assis), i = q.bureau, poste = "patron" + i, [bx, by] = CHAT_BUREAU[i];
    const toujours = () => q.pose === "assis" && !q.chemin && !q.part && q.etat !== "besoin_aide" && q.etat !== "erreur" && m.bloque !== i;
    occuper(p, poste);
    p.file = [A.aller(poste, 0.95), A.pause(0.3),
      A.fn((c) => { if (!toujours()) { quitter(c); c.file = [fin]; return "stop"; } }),
      A.sauter(bx, by, 34),
      A.fn((c, tt) => { quitter(c); c.sur = i; c.pose = "assis"; c.contentA = tt + 30; q.tourne = "droite"; q.discute = tt + 12; dire(c, "coeur", 2.2); }),
      A.pause(1.6), A.fn(() => { if (toujours() && q.tourne) parler(q, auHasard(MOTS_DOUX)); }), A.pause(hasard(4.5, 7)),
      A.fn((c) => { if (c.sur >= 0) c.file = descendre(c).concat(fin); return "stop"; })];
  } else if (quoi === "frotte") {
    const q = auHasard(debout);
    p.file = [A.aller(G.noeuds[q.noeud].nom, 1),
      A.fn((c, tt) => { if (q.chemin || q.alpha === 0 || Math.hypot(q.x - c.x, q.y - c.y) > 60) return; c.frotte = { t0: tt, d: 3.2, x: q.x, y: q.y + 5, x0: c.x, y0: c.y }; c.contentA = tt + 3.2; dire(c, "coeur", 2.4); }),
      A.pause(3.4), fin];
  } else if (quoi === "panier") {
    p.file = [A.aller("chat-panier", 0.9), A.sauter(PANIER.x, PANIER.y - 6, 18),
      A.fn((c, tt) => { c.dodo = true; c.pose = "debout"; c.prochain = tt + hasard(20, 55); })];
  } else {
    const coin = auHasard(["chat-a", "chat-b", "chat-c", "chat-d", "chat-a", "chat-d", "c2", "d2"]);
    p.file = [A.aller(coin, 0.85), A.fn((c) => { c.pose = "assis"; }), A.pause(hasard(3, 7)),
      A.fn((c) => { if (Math.random() < 0.45) parler(c, auHasard(["Miaou !", "Miaou ?", "Mrrr…"]), 2.2); }), A.pause(hasard(1.5, 4)), A.fn((c) => { c.pose = "debout"; }), fin];
  }
}

/** Où le patron se tient pour aider l'agent du bureau i : à sa droite, devant le bureau. */
const posteAide = (i) => "patron" + i;

/** Le prochain agent dont le patron doit coller le post-it (null : aucun). */
function prochaineCommande() {
  const m = monde;
  m.commandes = m.commandes.filter((id) => { const q = m.persos.get(id); return Boolean(q && q.equipe && !q.part && q.pi === "attente"); });
  return m.commandes.length ? m.persos.get(m.commandes[0]) : null;
}
/**
 * Le patron colle au tableau le post-it de l'agent q (1.0.41) : il sort s'il le faut, le post-it à la main, va au poste
 * le plus proche de la place choisie, se tourne vers le tableau, le colle, dit pour qui c'est — et ce n'est qu'après
 * qu'il s'écarte (pret) que l'agent vient le chercher.
 */
function coller(p, q, plan) {
  const cache = p.alpha === 0;
  interrompre(p);
  p.mission = "postit";
  occuper(p, plan.poste);
  const couleur = q.piCouleur;
  p.file = cache ? [A.pause(0.45), A.fn((s) => { s.alpha = 1; s.dir = "gauche"; })] : [];      // le temps que la porte s'ouvre
  p.file.push(A.fn((s) => { s.tient = couleur; }), A.aller(plan.poste, 1.4), A.tourner("haut"), A.pause(0.45),
    A.fn((s, tt) => {
      const m = monde;
      s.tient = null;
      m.commandes = m.commandes.filter((id) => id !== q.id);
      if (q.pi !== "attente" || m.persos.get(q.id) !== q) return;      // entre-temps : annulée, ou déjà sur son bureau
      let place = plan.place;
      const grand = placesDuGrand();
      if (m.postits.some((e) => e.place === place) || grand.includes(place)) place = POSTIT.places.findIndex((_, i) => !m.postits.some((e) => e.place === i) && !grand.includes(i));
      if (place < 0) { q.pi = "bureau"; return; }
      m.postits.push({ id: q.id, couleur, place, t0: tt, pret: false });
      q.pi = "tableau"; q.piT0 = tt;
      parler(s, PAROLES.commande(q), 2.6);
    }),
    A.pause(1.7), A.fn((s) => { const e = postitDe(q.id); if (e) e.pret = true; quitter(s); }));
}

/**
 * Le patron (Claude). Tant que personne n'a besoin de lui, il est dans son bureau, porte fermée. Un agent est coincé :
 * la porte s'ouvre, il sort et va se tenir à sa droite ; ils se parlent, il regarde son écran. Plus personne à aider :
 * il rentre, la porte se referme. La porte, elle, suit simplement où il est et ce qu'il compte faire (voir avancer()).
 */
function piloterPatron(p, t) {
  const m = monde;
  if (p.mission === "postit" && (p.file.length || p.chemin)) return;      // il finit de coller son post-it, puis il verra
  const cible = m.bloque !== null ? posteAide(m.bloque) : null;
  if (cible) {
    if (p.mission !== cible) {                                // quelqu'un est coincé : j'y vais
      const cache = p.alpha === 0;
      interrompre(p);
      p.mission = cible;
      const visiteur = m.persos.get(m.occupe["aide" + m.bloque]);      // un collègue en visite à ce bureau : il laisse la place
      if (visiteur && visiteur.equipe) rentrer(visiteur);
      const minou = m.persos.get(CHAT.id);                    // le chat qui venait vers ce bureau : il va voir ailleurs
      if (minou && minou.poste === cible) { interrompre(minou); minou.prochain = 0; }
      p.file = cache ? [A.pause(0.45), A.fn((q) => { q.alpha = 1; q.dir = "gauche"; })] : [];      // le temps que la porte s'ouvre
      p.file.push(A.fn((q) => occuper(q, cible)), A.aller(cible, 1.35), A.tourner("gauche"));
    }
    return;                                                   // une fois à côté de lui, c'est l'agent qui mène la conversation (piloter)
  }
  // 1.0.48 — une mission d'équipe : il va coller son grand post-it au tableau (avant les post-it des tâches) ; elle a
  // échoué, ou réussi sans rapporteur : il vient le décrocher
  const g = m.grand;
  if (g && g.etape === "attente") {
    const paire = choisirPaire(), poste = posteVers(centreGrand(paire));
    if (poste) { collerGrand(p, g, { paire, poste }); return; }
  }
  if (g && g.etape === "tableau" && g.fin === "patron" && !g.preneur) {
    const poste = posteVers(centreGrand(g.paire));
    if (poste) { decrocherPatron(p, g, poste); return; }
  }
  // 1.0.41 — personne à aider, mais une tâche vient d'être confiée : il va coller son post-it au tableau, puis le suivant
  const q = prochaineCommande(), plan = q && planCollage();
  if (q && plan) { coller(p, q, plan); return; }
  if (p.mission) {                                            // plus personne à aider : retour au bureau
    p.mission = null;
    const garde = p.tient;                                    // (1.0.48) le grand post-it qu'il vient de décrocher : il le rapporte chez lui
    interrompre(p); p.tient = garde;
    p.file = [A.aller("patron-dedans", 1.1), A.fn((q) => { q.alpha = 0; q.bulle = null; q.tient = null; })];
  }
}

function piloter(p, t) {
  const m = monde;
  if (p.patron) { piloterPatron(p, t); return; }
  if (p.chat) { piloterChat(p, t); return; }
  if (p.menage) { piloterMenage(p, t); return; }
  if (p.part) return;
  if (!p.equipe) {                                            // un agent de l'appli, dans le bureau du patron : sa bulle sort de la porte
    if (p.cabinet && !p.file.length && !p.fini && !p.bulle && t >= p.ditApres && t >= m.portePris) {
      const ph = p.ditQuoi++ % 2 ? PAROLES.distant(p) : null;      // une fois « Travail en cours… », une fois ce qu'il fait
      parler(p, ph ? `${p.nom} : ${ph}` : "Travail en cours…", ph ? undefined : 3.2);
      p.ditApres = t + hasard(7, 12); m.portePris = t + (p.bulle?.d || 3.2) + 1;      // une seule bulle à la fois à la porte
    }
    return;
  }
  if (p.etat !== p.etatVu) { if (p.etatVu !== undefined) reagir(p, p.etatVu, p.etat, t); p.etatVu = p.etat; }
  // 1.0.48 — membre d'une mission d'équipe : aucun post-it à lui (il a pu en avoir un d'une tâche d'avant) ; il n'est
  // pas « coincé » seul (c'est la mission qui l'est : le patron va au tableau, pas à son bureau)
  const membre = enMission(p);
  if (membre) sansPostit(p);
  // garde-fous du post-it (1.0.41) : la scène ne reste jamais bloquée
  if (p.pi === "attente" && (t - p.piT0 > 30 || !ACTIFS.includes(p.etat))) {      // le patron n'a pas pu le coller : directement sur le bureau
    retirerPostit(p); p.pi = ACTIFS.includes(p.etat) ? "bureau" : null;
  }
  const bloque = (p.etat === "besoin_aide" || p.etat === "erreur") && !membre;
  if (p.file.length || p.chemin) return;
  if (p.reunion) return;                                      // en réunion devant le tableau : piloterMission mène
  if (p.pi === "main" && auSiege(p)) p.pi = "bureau";        // rappelé à sa place avec son post-it en main : il le colle
  if (p.pi === "tableau" && !postitDe(p.id)) p.pi = ACTIFS.includes(p.etat) ? "bureau" : null;
  if (bloque) {
    if (p.pose === "assis") { p.file.push(A.lever(), A.tourner("bas")); return; }
    const patron = m.bloque === p.bureau ? m.persos.get(PATRON.id) : null;
    const signe = p.etat === "erreur" ? "!" : "?";
    if (patron && patron.alpha !== 0 && !patron.chemin && !patron.file.length && patron.noeud === G.idx[posteAide(p.bureau)]) {
      // Le patron est là, à sa droite. Chacun son tour : l'agent dit ce qui le bloque (sa question, son erreur —
      // le texte que le démon en donne), le patron répond en regardant l'écran ; puis un silence, et on reprend.
      if (p.bulle && p.bulle.d > 1e6) p.bulle = null;
      if (!p.bulle && !patron.bulle && t >= p.repA) {
        const aMoi = p.nRep % 2 === 0, rang = p.nRep >> 1;
        const phrase = aMoi ? PAROLES.demande(p, rang) : PAROLES.conseil(p, rang);
        parler(aMoi ? p : patron, phrase, Math.min(4.6, dureeLecture(phrase)));
        p.dir = aMoi ? "droite" : "haut"; patron.dir = aMoi ? "gauche" : "haut";
        p.repA = t + Math.min(4.6, dureeLecture(phrase)) + (p.nRep % 4 === 3 ? 5 : 0.6);
        p.nRep++;
      }
    } else {                                                  // seul : on fait signe, face à nous
      p.dir = "bas";
      if (!p.bulle || p.bulle.icone !== signe) dire(p, signe, 1e7);
      if (p.etat === "erreur" && t - p.secoue > 2.4) p.secoue = t;
    }
    return;
  }
  if (p.pose !== "assis" || !auSiege(p)) { rentrer(p); return; }
  // son post-it est au tableau (et le patron a fini de le coller) : il va le prendre, revient, le colle sur son bureau
  if (p.etat === "travaille" && p.pi === "tableau") {
    const e = postitDe(p.id), x = centrePlace(e.place)[0];
    const poste = (e.pret || t - e.t0 > 20) && posteVers(x);
    if (poste) {
      interrompre(p); occuper(p, poste);
      p.file = [...chercher(p, poste), A.aller("siege" + p.bureau, 1.25), A.asseoir(), A.fn((q) => { if (q.pi === "main") q.pi = "bureau"; })];
      return;
    }
    if (t - e.t0 > 40) { retirerPostit(p); p.pi = "bureau"; }      // aucun poste ne se libère : on n'attend pas indéfiniment
  }
  // un post-it qui traîne alors qu'il n'a plus de tâche en cours : à la poubelle
  if ((p.etat === "en_attente" || p.etat === "termine") && p.pi) {
    const suite = debarrasser(p, false);
    if (suite.length) { p.file = suite; return; }
  }
  if (p.discute && t > p.discute) { p.discute = 0; p.tourne = null; }
  if ((p.etat === "en_attente" || p.etat === "termine") && t >= p.prochainTour && !p.discute) {
    const dehors = [...m.persos.values()].filter((q) => q.equipe && (q.pose !== "assis" || q.chemin) && q.etat !== "besoin_aide" && q.etat !== "erreur").length;
    p.prochainTour = t + hasard(26, 70) * (m.nuit ? 2.2 : 1);
    if (dehors < 2) occupation(p);
  }
  if (m.nuit && p.etat === "en_attente" && !p.bulle && !p.file.length && Math.random() < 0.0016) dire(p, "z", 3);
  // au travail : quand il passe à une nouvelle étape, il la dit (pas plus d'une bulle toutes les 6 secondes)
  if (auTravail(p) && p.etape !== p.etapeDite && p.assise === 1 && !p.bulle && t - p.parleA > 6) { p.etapeDite = p.etape; parler(p, PAROLES.etape(p), 3.2); }
}

// ------------------------------------------------------------------------------------ l'homme de ménage (1.0.41)
/** Les sprites que personne d'autre ne porte en ce moment (ni l'équipe, ni les agents de l'appli, ni le patron). */
function spriteLibre() {
  const pris = new Set([...monde.persos.values()].filter((q) => !q.chat && !q.menage).map((q) => q.sprite)).add(PATRON.sprite);
  return [...MENAGE.preferes, ...PERSOS.keys()].find((n) => !pris.has(n));
}
function lancerMenage() {
  const m = monde, sprite = spriteLibre();
  if (sprite === undefined || m.persos.size >= MAX_PERSOS) return;
  const p = nouveauPerso({ id: MENAGE.id, nom: MENAGE.nom, couleur: MENAGE.couleur, sprite, equipe: false, menage: true, dejaDit: {} });
  poser(p, "dehors");
  m.persos.set(p.id, p);
}
/** Faire la poussière à un poste (s'il est libre) : il y va, se tourne, agite son plumeau. */
const epousseter = (poste, dit) => () => {
  if (!libre(poste)) return null;                             // quelqu'un y est : il passe au suivant
  return [A.fn((q) => { q.outil = null; occuper(q, poste); }), A.aller(poste), A.tourner(regard(poste)), A.pause(0.3),
    A.fn((q, t) => { q.outil = "plumeau"; q.eclatT = t; if (dit) parler(q, dit, 2.4); }), A.pause(2.8), A.fn((q) => { q.outil = null; quitter(q); })];
};
/** La tache la plus proche de lui (à vol d'oiseau), parmi celles qui sont bien par terre. */
function prochaineSalete(p) {
  let mieux = null;
  const reunion = reunionEnCours();
  for (const s of monde.saletes) {
    if (s.cache || (reunion && REUNION.calme.includes(s.noeud))) continue;      // (1.0.48) pas sous les pieds de l'équipe réunie : plus tard

    const d = Math.hypot(s.x - p.x, s.y - p.y);
    if (!mieux || d < mieux.d) mieux = { s, d };
  }
  return mieux ? mieux.s : null;
}
/** Nettoyer une tache : il se place à côté, tourné vers elle, et passe la serpillière (traces, flaque), l'aspirateur
 *  (papier) ou le chiffon (vitre : il est devant la fenêtre, de dos, le chiffon sur le carreau). */
function nettoyer(s) {
  const vitre = s.type === "vitre", outil = vitre ? "chiffon" : s.type === "papier" ? "aspirateur" : "serpilliere", n = G.noeuds[G.idx[s.noeud]];
  const dit = PAROLES.menage[s.type];
  const poste = Object.prototype.hasOwnProperty.call(REGARD, s.noeud) ? [A.attendre(s.noeud, 20)] : [];      // un poste : il attend qu'il soit libre
  return [A.fn((q) => { q.outil = null; }), ...poste, A.aller(s.noeud), A.tourner(vitre ? "haut" : s.x < n.x ? "gauche" : "droite"), A.pause(0.25),
    A.fn((q, t) => { q.outil = outil; q.frotteA = t; q.cible = vitre ? s : null; if (!q.dejaDit[s.type]) { q.dejaDit[s.type] = true; parler(q, dit, 2.4); } }), A.pause(2.6),
    A.fn((q, t) => {
      q.outil = null; q.frotteA = 0; q.cible = null; quitter(q);
      monde.saletes = monde.saletes.filter((x) => x !== s);
      for (let i = 0; i < 3; i++) eclat(s.x + hasard(-14, 14), s.y + hasard(-6, 6), t + i * 0.12, 1.5, vitre ? n.y + 1 : undefined);
    }), A.pause(0.3)];
}
// Son passage, étape par étape (chaque étape rend une suite d'actions, ou null pour passer à la suivante).
const ETAPES_MENAGE = [
  // la poubelle, si elle n'est pas vide
  () => (monde.poubelle.length ? [A.aller("h-impr"), A.attendre("poubelle", 30), A.aller("poubelle"), A.tourner(regard("poubelle")), A.pause(0.5),
    A.fn((q) => { monde.poubelle = []; monde.seuil = nouveauSeuil(); parler(q, PAROLES.menage.vide, 2.6); }), A.pause(2.6), A.fn(quitter)] : null),
  // les gamelles du chat : il les remplit et les nettoie (si elles ne sont pas pleines)
  () => (monde.eau < 1 || monde.croq < 1 ? [A.aller("h-fenD"), A.attendre("fenetreD", 30), A.aller("fenetreD"), A.tourner("gauche"), A.pause(0.5),
    A.fn((q, t) => {
      monde.eau = 1; monde.croq = 1; parler(q, PAROLES.menage.gamelles, 2.6);
      for (let i = 0; i < 4; i++) eclat((GAMELLES.eau + GAMELLES.croq) / 2 + hasard(-26, 26), GAMELLES.y - hasard(4, 40), t + i * 0.25, 1.5, GAMELLES.y + 1);
    }), A.pause(2.8), A.fn(quitter)] : null),
  // les taches, une par une, de proche en proche (l'étape se rejoue tant qu'il en reste)
  (p) => {
    const s = prochaineSalete(p);
    if (!s) return null;
    if (++s.essais > 2) { monde.saletes = monde.saletes.filter((x) => x !== s); p.ie--; return [A.pause(0.1)]; }      // jamais bloqué sur une tache
    p.ie--;
    return nettoyer(s);
  },
  // un coup de plumeau
  epousseter("biblio", PAROLES.menage.poussiere),
  () => { const poste = !reunionEnCours() && POSTES_TABLEAU.find(libre); return poste ? epousseter(poste)() : null; },      // (1.0.48) pas pendant une réunion
  // puis le balai dans l'allée centrale, jusqu'à la porte
  () => [A.fn((q) => { q.outil = null; }), A.aller("h-centre"), A.fn((q) => { q.outil = "balai"; }), A.aller("c3", 0.55)],
  () => [A.fn((q) => { q.outil = null; }), A.tourner("bas"), A.fn((q) => parler(q, PAROLES.menage.propre, 2.6)), A.pause(2.6),
    A.aller("dehors"), A.fn((q) => { q.part = true; q.alpha = 0; })],
];
function piloterMenage(p, t) {
  for (let n = 0; n < ETAPES_MENAGE.length && !p.part && !p.file.length && !p.chemin && p.ie < ETAPES_MENAGE.length; n++) {
    const f = ETAPES_MENAGE[p.ie++](p, t);
    if (f) p.file = f;
  }
}

// --- synchronisation avec les vraies données
// Les listes viennent du serveur (et, pour les agents distants, d'événements extérieurs signés) : on ne fait confiance
// à rien — entrées non-objets ignorées, textes tronqués, nombres bornés, effectif plafonné. « anime » = la scène
// tourne : sinon personne ne marche (les arrivées sont posées à leur place, les départs retirés tout de suite), si
// bien que rien ne peut s'accumuler pendant que la page est cachée.
const MAX_PERSOS = 24;
const objets = (t) => (Array.isArray(t) ? t.filter((x) => x && typeof x === "object") : []);
const texte = (v, max, defaut) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : defaut);
/** L'identifiant d'un agent de l'équipe dans la scène (son rang i s'il n'en a pas). */
const cleEquipe = (a, i) => "e:" + String(a.id ?? i).slice(0, 48);

function synchroniser(equipe, distants, anime = true) {
  const m = monde, t = m.t, direct = !m.amorce || !anime;
  const vus = new Set();
  // le patron est toujours là : dans son bureau, invisible, tant que personne n'a besoin de lui
  if (!m.persos.has(PATRON.id)) {
    const patron = nouveauPerso({ id: PATRON.id, nom: PATRON.nom, couleur: PATRON.couleur, sprite: PATRON.sprite, equipe: false, patron: true, alpha: 0, dir: "gauche" });
    poser(patron, "patron-dedans");
    m.persos.set(PATRON.id, patron);
  }
  vus.add(PATRON.id);
  if (!m.persos.has(CHAT.id)) {                               // le chat : au départ, il dort dans son panier
    const minou = nouveauPerso({ id: CHAT.id, equipe: false, chat: true, dodo: true, prochain: t + hasard(4, 14) });
    poser(minou, "chat-panier"); minou.x = PANIER.x; minou.y = PANIER.y - 6;
    m.persos.set(CHAT.id, minou);
  }
  vus.add(CHAT.id);
  equipe = objets(equipe).slice(0, 6);
  distants = objets(distants).slice(0, 8);
  equipe.forEach((a, i) => {
    const id = cleEquipe(a, i);
    if (vus.has(id)) return;
    vus.add(id);
    let p = m.persos.get(id);
    const etat = ["travaille", "termine", "besoin_aide", "erreur"].includes(a.run?.etat) ? a.run.etat : "en_attente";
    // 1.0.48 — le numéro de la mission d'équipe que porte son run (absent : tâche individuelle)
    const missionN = Number.isSafeInteger(a.run?.mission) && a.run.mission >= 0 ? a.run.mission : null;
    if (!p) {
      if (m.persos.size >= MAX_PERSOS) return;
      p = nouveauPerso({ id, equipe: true, bureau: i, etat, etatVu: etat, missionN, prochainTour: t + hasard(5, 14) + i * hasard(5, 9) });
      m.persos.set(id, p);
      if (direct) {                                           // à l'ouverture : chacun déjà à sa place
        poser(p, "siege" + i);
        if ((etat === "besoin_aide" || etat === "erreur") && !enMission(p)) { p.pose = "debout"; p.dir = "bas"; } else { p.pose = "assis"; p.assise = 1; p.dir = "haut"; }
      } else { poser(p, "dehors"); p.file = [A.aller("siege" + i), A.asseoir()]; }      // une recrue : elle entre par la porte
    } else if (p.bureau !== i) { p.bureau = i; rentrer(p); }
    if (p.part) { p.part = false; p.alpha = 1; rentrer(p); }
    p.nom = texte(a.nom, 24, "Agent"); p.couleur = couleurSure(a.couleur);
    p.sprite = personnageDe(a.perso, i); p.etat = etat; p.missionN = missionN; p.prog = borne(Number(a.run?.progression) || 0, 0, 100);
    const etapes = a.run?.etapes, neuf = !p.tache && !p.etape && p.etapeDite === "";
    p.tache = propre(a.run?.tache, 200); p.resultat = propre(a.run?.resultat, 300);
    p.etape = propre(Array.isArray(etapes) && etapes.length ? etapes[etapes.length - 1] : "", 200);
    if (neuf && direct) p.etapeDite = p.etape;                // déjà au travail à l'ouverture : on n'annonce que les étapes suivantes
    // post-it (1.0.41) : à l'ouverture ou page cachée, pas de cérémonie — il est déjà sur le bureau (ou nulle part), et
    // ce changement d'état ne sera pas rejoué au retour
    if (direct) { regler(p); p.etatVu = p.etat; }
  });
  const pris = new Set([...m.persos.values()].filter((p) => p.equipe).map((p) => p.sprite)).add(PATRON.sprite);
  distants.forEach((d) => {
    const nom = texte(d.nom, 24, "Claude"), id = "d:" + nom;
    if (vus.has(id)) return;
    vus.add(id);
    let p = m.persos.get(id);
    if (!p) {
      if (d.termine || m.persos.size >= MAX_PERSOS) return;
      let sprite = hacher(id) % PERSOS.length;
      for (let k = 0; k < PERSOS.length && (pris.has(sprite) || [...m.persos.values()].some((q) => !q.equipe && q.sprite === sprite)); k++) sprite = (sprite + 7) % PERSOS.length;
      p = nouveauPerso({ id, equipe: false, sprite, visite: true });
      m.persos.set(id, p);
      if (direct) { poser(p, "patron-dedans"); p.alpha = 0; p.cabinet = true; }
      else { poser(p, "dehors"); p.file = entrerAuCabinet(); }
    }
    if (!d.termine && p.fini) {                               // il avait fini, il reprend une tâche : il retourne au bureau du patron
      const parti = p.alpha === 0 && !p.cabinet;
      interrompre(p);
      Object.assign(p, { fini: false, part: false, sort: false });
      if (direct) { poser(p, "patron-dedans"); p.alpha = 0; p.cabinet = true; }
      else if (!p.cabinet) { if (parti) poser(p, "dehors"); p.alpha = 1; p.file = entrerAuCabinet(); }
    }
    p.nom = nom; p.couleur = couleurSure(d.couleur, "#B57BE0");
    p.tache = propre(d.tache, 200); p.etape = propre(d.etape, 200);
    p.prog = borne(Number(d.progression) || 0, 0, 100);
    if (d.termine && !p.fini && !p.part) {                    // terminé : un salut, puis il repart
      interrompre(p);
      p.fini = true;
      // terminé : il ressort du bureau du patron (s'il y était), un salut, puis il repart par la porte vitrée
      p.file = [...(p.cabinet ? sortirDuCabinet() : [A.fn((q) => { q.alpha = 1; q.sort = false; })]),
        A.tourner("bas"), A.fn((q, tt) => { q.saut = tt; parler(q, PAROLES.fini(q), 2.6); }), A.pause(2.2), A.aller("dehors"), A.fn((q) => { q.part = true; q.alpha = 0; })];
    }
  });
  for (const [id, p] of m.persos) {
    if (vus.has(id)) continue;
    if (p.menage) {                                           // l'homme de ménage n'est pas dans les données : il vit sa vie
      if (!anime) { quitter(p); m.persos.delete(id); }        // page cachée : il n'est jamais passé
      else if (pris.has(p.sprite) || [...m.persos.values()].some((q) => q !== p && !q.chat && q.sprite === p.sprite)) {
        const n = spriteLibre(); if (n !== undefined) p.sprite = n;      // quelqu'un vient de prendre son personnage : il en change
      }
      continue;
    }
    if (!anime || (p.part && p.alpha === 0 && !p.file.length && !p.chemin)) { quitter(p); retirerPostit(p); m.persos.delete(id); continue; }
    if (p.part || p.fini) continue;
    interrompre(p);                                           // il s'en va par la porte
    p.part = true; p.pose = "debout"; p.bulle = null; p.mission = null; p.pi = null; retirerPostit(p);
    p.file = [...(p.cabinet ? sortirDuCabinet() : []), A.aller("dehors"), A.fn((q) => { q.alpha = 0; })];
  }
  if (!anime) for (const [id, p] of m.persos) if (!p.equipe && p.fini) { quitter(p); m.persos.delete(id); }
  // post-it et commandes : seulement ceux d'agents de l'équipe encore là ; page cachée, ceux en vol sont déjà tombés
  const present = (id) => { const q = m.persos.get(id); return Boolean(q && q.equipe && !q.part); };
  if (m.postits.some((e) => !present(e.id))) m.postits = m.postits.filter((e) => present(e.id));
  if (m.commandes.some((id) => !present(id))) m.commandes = m.commandes.filter(present);
  if (!anime) atterrirTout();
  // 1.0.48 — la mission d'équipe, sans cérémonie : son grand post-it est déjà au tableau (ou nulle part)
  if (direct) reglerMission();
  // qui est coincé ? Une erreur d'abord, sinon une question, dans l'ordre des bureaux (comme entraide()) : c'est lui
  // que le patron va aider. On part de ceux qui sont réellement là, pas de la liste reçue (1.0.48 : ni les membres d'une
  // mission d'équipe — c'est elle qui est en erreur ou en question, et le patron va au tableau).
  const coinces = [...m.persos.values()].filter((p) => p.equipe && !p.part && p.bureau >= 0 && (p.etat === "erreur" || p.etat === "besoin_aide") && !enMission(p))
    .sort((a, b) => (a.etat === "erreur" ? 0 : 1) - (b.etat === "erreur" ? 0 : 1) || a.bureau - b.bureau);
  m.bloque = coinces.length ? coinces[0].bureau : null;
  m.amorce = true;
}

/**
 * Après une longue pause (page cachée), chacun reprend sa place : on ne rejoue pas ce qui a été manqué.
 * fige : pour une image fixe (sans animation) — le patron est alors posé à côté de celui qu'il aide.
 */
function remettreEnPlace(fige = false) {
  const m = monde;
  m.occupe = {};
  for (const [id, p] of m.persos) {
    if (p.part || p.menage || (!p.equipe && p.fini)) { m.persos.delete(id); continue; }      // le ménage : il repassera
    p.file = []; p.chemin = null; p.bulle = null; p.tourne = null; p.discute = 0; p.mission = null; p.saut = -99; p.poste = null; p.attente = 0;
    p.tient = null; p.outil = null;
    if (p.chat) {                                             // dans son panier
      poser(p, "chat-panier"); p.x = PANIER.x; p.y = PANIER.y - 6;
      Object.assign(p, { dodo: true, sur: -1, vol: null, haut: 0, frotte: null, fuite: false, pose: "debout", prochain: m.t + hasard(4, 14) });
    } else if (p.patron) {                                    // dans son bureau ; s'il y a quelqu'un à aider, il en ressort
      const cible = fige === true && m.bloque !== null ? posteAide(m.bloque) : null;
      if (cible) { poser(p, cible); occuper(p, cible); p.mission = cible; p.alpha = 1; p.dir = "gauche"; }
      else { poser(p, "patron-dedans"); p.alpha = 0; }
    } else if (p.equipe) {
      poser(p, "siege" + p.bureau); p.etatVu = p.etat; regler(p);      // son post-it : sur son bureau s'il a une tâche en cours
      const bloque = (p.etat === "besoin_aide" || p.etat === "erreur") && !enMission(p);
      p.pose = bloque ? "debout" : "assis"; p.assise = bloque ? 0 : 1; p.dir = bloque ? "bas" : "haut";
      p.prochainTour = m.t + hasard(6, 30);
    } else if (p.visite) { poser(p, "patron-dedans"); p.alpha = 0; p.cabinet = true; p.sort = false; }      // dans le bureau du patron
    else if (p.slot) { poser(p, p.slot); p.dir = regard(p.slot); occuper(p, p.slot); }
  }
  m.confettis = []; m.porte = 0; m.porteP = 0;
  m.postits = []; m.commandes = []; m.eclats = []; atterrirTout();
  reglerMission();                                            // (1.0.48) le grand post-it d'une mission en cours : au tableau
}

// --- un pas de simulation
function gene(p) {
  const fx = p.dir === "droite" ? 1 : p.dir === "gauche" ? -1 : 0, fy = p.dir === "bas" ? 1 : p.dir === "haut" ? -1 : 0;
  for (const q of monde.persos.values()) {
    if (q === p || !q.chemin || q.dir !== p.dir || q.alpha === 0) continue;       // seulement derrière quelqu'un qui marche dans le même sens
    const dx = q.x - p.x, dy = q.y - p.y;
    const devant = dx * fx + dy * fy, cote = Math.abs(dx * fy - dy * fx);
    if (devant > 4 && devant < 36 && cote < 15) return true;
  }
  return false;
}

function avancer(dt) {
  const m = monde;
  m.t += dt;
  const t = m.t;
  let bouge = false;
  for (const p of m.persos.values()) {
    piloter(p, t);
    executer(p, t);
    if (p.chemin) {
      bouge = true;
      p.cede = gene(p) && p.attente < 1.3;                    // on ne double pas : on laisse un pas d'écart
      p.attente = p.cede ? p.attente + dt : Math.max(0, p.attente - dt * 2);
      let reste = p.cede ? 0 : 108 * persp(p.y) * p.allure * dt;
      while (reste > 0 && p.chemin) {
        const c = p.chemin[p.ic], dx = c.x - p.x, dy = c.y - p.y, d = Math.hypot(dx, dy);
        if (d > 5) p.dir = Math.abs(dx) >= Math.abs(dy) ? (dx > 0 ? "droite" : "gauche") : (dy > 0 ? "bas" : "haut");
        if (d <= reste) {
          p.x = c.x; p.y = c.y; reste -= d; p.marche += d;
          if (c.n !== undefined) p.noeud = c.n;
          if (++p.ic >= p.chemin.length) { p.chemin = null; p.allure = 1; p.cede = false; }
        } else { p.x += dx / d * reste; p.y += dy / d * reste; p.marche += reste; reste = 0; }
      }
    }
    if (p.vol) {                                              // un bond (le chat) : tout droit, en cloche
      const u = borne((t - p.vol.t0) / p.vol.d, 0, 1);
      p.x = p.vol.x0 + (p.vol.x1 - p.vol.x0) * u; p.y = p.vol.y0 + (p.vol.y1 - p.vol.y0) * u; p.haut = Math.sin(u * Math.PI) * p.vol.h;
      if (Math.abs(p.vol.x1 - p.vol.x0) > 6) p.cote = p.vol.x1 > p.vol.x0 ? "droite" : "gauche";
      if (u >= 1) { p.vol = null; p.haut = 0; }
      bouge = true;
    }
    if (p.frotte) {                                           // il se frotte aux jambes : des allers-retours devant quelqu'un
      const u = t - p.frotte.t0, v = Math.sin(u * 4.2);
      if (u >= p.frotte.d) { p.x = p.frotte.x0; p.y = p.frotte.y0; p.frotte = null; }
      else { p.x = p.frotte.x + v * 22; p.y = p.frotte.y; p.cote = Math.cos(u * 4.2) >= 0 ? "droite" : "gauche"; p.marche += dt * 60; }
      bouge = true;
    }
    if (p.chat && p.chemin && (p.dir === "droite" || p.dir === "gauche")) p.cote = p.dir;      // le chat se dessine de profil : son dernier côté
    const cible = p.pose === "assis" && !p.chemin ? 1 : 0;      // s'asseoir / se lever en un quart de seconde
    if (p.assise !== cible) { p.assise = borne(p.assise + Math.sign(cible - p.assise) * dt * 4.5, 0, 1); bouge = true; }
    if (p.bulle && t - p.bulle.t0 > p.bulle.d) p.bulle = null;
    if (t - p.saut < 1.1 || t - p.secoue < 0.5) bouge = true;
    if (p.menage && p.alpha !== 0) {                          // le ménage : des étincelles là où il est passé
      bouge = true;
      if (p.frotteA && t - p.eclatT > 0.5) {
        p.eclatT = t;
        const s = ECHELLE * persp(p.y), d = p.dir === "gauche" ? -1 : 1;
        if (p.outil === "chiffon" && p.cible) eclat(p.cible.x + hasard(-16, 16), p.cible.y + hasard(-12, 10), t, 1.1, p.y + 1);
        else eclat(p.x + d * 30 * s + hasard(-12, 12), p.y + 4 + hasard(-5, 6), t, 1.3);
      } else if (p.outil === "balai" && p.chemin && p.marche - p.eclatA > 17) {
        p.eclatA = p.marche;
        const s = ECHELLE * persp(p.y), d = p.dir === "gauche" ? -1 : p.dir === "droite" ? 1 : 0;
        eclat(p.x + d * 22 * s + hasard(-10, 10), p.y + (p.dir === "bas" ? 8 : p.dir === "haut" ? -6 : 0) + hasard(-5, 6), t, 1.9);
      } else if (p.outil === "plumeau" && !p.chemin && t - p.eclatT > 0.42) {
        p.eclatT = t;
        const s = ECHELLE * persp(p.y), d = p.dir === "gauche" ? -1 : p.dir === "droite" ? 1 : 0;
        eclat(p.x + d * 58 * s + hasard(-24, 24), p.y - hasard(70, 140) * s, t, 1.1, p.y + 1);
      }
    }
  }
  // 1.0.48 — la mission d'équipe : après chacun (un changement d'état vient d'être vu par piloter), son grand post-it avance
  const avantMission = m.grand && `${m.grand.etape}${m.grand.reunion}${m.grand.fin}`;
  piloterMission(t);
  if (m.grand && `${m.grand.etape}${m.grand.reunion}${m.grand.fin}` !== avantMission) bouge = true;
  // 1.0.41 — les post-it lancés tombent dans la poubelle ; les étincelles s'éteignent ; le ménage passe quand elle est pleine
  if (m.jets.length) { bouge = true; m.jets = m.jets.filter((j) => { if (t - j.t0 < j.d) return true; if (j.rate) j.rate.cache = false; else jeterDans(j.c); return false; }); }
  if (m.eclats.length) { bouge = true; m.eclats = m.eclats.filter((e) => t - e.t0 < e.d); }
  const men = m.persos.get(MENAGE.id);
  if (men && men.part && men.alpha === 0) { quitter(men); m.persos.delete(MENAGE.id); m.menageApres = t + MENAGE.pause; }
  else if (!men && m.amorce && t >= m.menageApres
    && (m.poubelle.length >= m.seuil || m.saletes.length >= SALE.seuil || m.eau <= 0 || m.croq <= 0)) lancerMenage();
  // des traces de pas ou une tache sur une vitre, de temps en temps (jamais plus de trois traces ni deux vitres à la fois,
  // et pas pendant que le ménage est là)
  if (m.amorce && t >= m.salirApres) { m.salirApres = t + hasard(55, 120); if (!men) { const n = (g) => m.saletes.filter((s) => s.type === g).length, vitre = Math.random() < 0.4; if (vitre && n("vitre") < 2) salir("vitre"); else if (n("pas") < 3) salir("pas"); } }
  // la porte s'ouvre quand quelqu'un s'en approche
  let pres = false;
  for (const p of m.persos.values()) {
    if (p.alpha === 0 || !p.chemin || Math.abs(p.x - PORTE.axe) > 70 || p.y < 690 || p.y > 1010) continue;
    if (p.y > 800 || p.chemin[p.chemin.length - 1].y > 800) pres = true;      // il sort, ou il vient d'entrer
  }
  const avant = m.porte;
  m.porte = borne(m.porte + (pres ? dt * 3.2 : -dt * 2.2), 0, 1);
  if (m.porte !== avant) bouge = true;
  // la porte du patron : ouverte quand il s'apprête à sortir de son bureau, et tant qu'il est à deux pas d'elle ; pareil pour
  // un agent de l'appli Claude qui y entre ou en sort
  const pat = m.persos.get(PATRON.id);
  const presPorte = (q) => Math.abs(q.x - PORTE_PATRON.x) < 78 && Math.abs(q.y - PORTE_PATRON.y) < 34;
  let ouverte = Boolean(pat) && (pat.alpha === 0 ? Boolean(pat.mission) : presPorte(pat));
  if (!ouverte) for (const q of m.persos.values()) if (q.visite && (q.sort || (q.alpha !== 0 && presPorte(q)))) { ouverte = true; break; }      // … et pour ses visiteurs (1.0.43)
  const avantP = m.porteP;
  m.porteP = borne(m.porteP + (ouverte ? dt * 3 : -dt * 2.4), 0, 1);
  if (m.porteP !== avantP) bouge = true;
  if (m.confettis.length) { m.confettis = m.confettis.filter((c) => t - c.t0 < c.d); bouge = true; }
  if (t - m.impression < 2 || t - m.glouglou < 3) bouge = true;
  return bouge;
}

// ------------------------------------------------------------------------------------ ambiance (jour, nuit, saison)
function ambiance(reglages) {
  const d = new Date(), h = d.getHours() + d.getMinutes() / 60;
  const theme = reglages?.theme;
  let mode = h >= 20 || h < 6.5 ? "nuit" : h < 8.5 ? "aube" : h >= 18 ? "soir" : "jour";
  if (theme === "jour") mode = "jour"; else if (theme === "nuit") mode = "nuit";
  return { mode, neige: d.getMonth() === 11 };
}

// ------------------------------------------------------------------------------------ la scène (un canvas)
// Où se trouve le décor dans la section (il garde ses proportions : il peut y avoir des marges), en variables CSS.
// La boîte de dialogue et le panneau « Équipe » s'alignent dessus (ydz.css). Rien que des nombres calculés ici.
let placeDecor = "";
/** Style à poser sur la <section class="bureaux"> : le gabarit de la page le remet tel quel à chaque rendu. */
export const styleDecor = () => placeDecor;

/**
 * Scène des bureaux dans un élément hôte (un <div data-fige>, ou directement un <canvas>).
 * maj(equipe, distants, reglages, contexte) à chaque nouvel état — contexte.tour : « ok », « warn » ou « crit », pour
 * que les conversations n'affirment rien de faux sur la tour ; contexte.mission (1.0.48) : la mission d'équipe (bloc
 * agents.mission de l'état, ou null) ; demarrer() / arreter() selon que la page est affichée ou non.
 */
export function creerScene(hote) {
  const canvas = toileDe(hote);
  const ctx = canvas.getContext("2d");
  let cam = null, fond = null, avant = null, voile = null, vitres = null, amb = { mode: "jour", neige: false }, cleFond = "";
  let raf = 0, actif = false, dernier = 0, derniereImage = 0, pret = false, detruit = false, vif = true;
  let finesse = 1, lentes = 0;                                // 1 = un pixel de canvas par pixel d'écran
  const etiquettes = new Map();
  const police = () => (typeof getComputedStyle === "function" && getComputedStyle(canvas).fontFamily) || "system-ui, sans-serif";

  // ---- mise en page : le décor entier, sans déformation, dans la place laissée par le panneau « Équipe »
  function disposer() {
    const r = canvas.getBoundingClientRect();
    if (r.width < 8 || r.height < 8) return false;
    const dpr = Math.min(2, window.devicePixelRatio || 1) * finesse;
    const W = Math.round(r.width * dpr), Ht = Math.round(r.height * dpr);
    let large = r.width;
    const pan = (hote.closest?.(".bureaux") || hote.parentElement)?.querySelector(".bureaux-equipe");
    if (pan && pan.offsetParent !== null) {
      const pr = pan.getBoundingClientRect();
      if (pr.width > 0 && pr.left > r.left + r.width * 0.45) large = Math.max(r.width * 0.45, pr.left - r.left - 14);
    }
    const k = Math.min(large / L, r.height / H) * dpr;
    const c = { k, ox: Math.round((large * dpr - L * k) / 2), oy: Math.round((Ht - H * k) / 2), W, H: Ht, dpr };
    const change = !cam || cam.W !== W || cam.H !== Ht || Math.abs(cam.k - k) > 1e-6 || cam.ox !== c.ox;
    if (canvas.width !== W) canvas.width = W;
    if (canvas.height !== Ht) canvas.height = Ht;
    cam = c;
    if (change) { fond = avant = voile = vitres = null; etiquettes.clear(); phrases.clear(); }
    const section = hote.closest?.(".bureaux");
    if (section) {
      const sr = section.getBoundingClientRect(), px = (v) => Math.round(v) + "px";
      const v = `--bur-x:${px(r.left - sr.left + c.ox / dpr)};--bur-y:${px(r.top - sr.top + c.oy / dpr)};--bur-l:${px(L * k / dpr)};--bur-h:${px(H * k / dpr)}`;
      if (v !== placeDecor || section.getAttribute("style") !== v) { placeDecor = v; section.setAttribute("style", v); }
    }
    return true;
  }
  const ex = (x) => cam.ox + x * cam.k, ey = (y) => cam.oy + y * cam.k;
  /** Rectangle plein, bords calés sur les pixels de l'écran (net). */
  function rect(c, x, y, l, h, couleur) {
    const x0 = Math.round(ex(x)), y0 = Math.round(ey(y));
    c.fillStyle = couleur;
    c.fillRect(x0, y0, Math.max(1, Math.round(ex(x + l)) - x0), Math.max(1, Math.round(ey(y + h)) - y0));
  }
  function toile(l, h) { const c = document.createElement("canvas"); c.width = Math.max(1, l); c.height = Math.max(1, h); return c; }
  function cadre(c, x, y, l, h, r) {
    c.beginPath();
    if (c.roundRect) c.roundRect(x, y, l, h, r); else c.rect(x, y, l, h);
    c.fill();
  }

  // ---- le fond : le décor de Justin, mis à l'échelle une seule fois (+ ce qui ne bouge pas : nuit dans les vitres, cadran)
  function construireFond() {
    const { k, ox, oy, W, H: Ht } = cam;
    fond = toile(W, Ht);
    const f = fond.getContext("2d");
    f.imageSmoothingEnabled = true; f.imageSmoothingQuality = "high";
    f.drawImage(IM.decor, ox, oy, L * k, H * k);
    vitres = toile(W, Math.ceil(oy + 180 * k));               // le masque des vitres, à la taille de l'écran
    const mv = vitres.getContext("2d");
    mv.imageSmoothingEnabled = true; mv.imageSmoothingQuality = "high";
    mv.drawImage(IM.mVitres, ox, oy, L * k, H * k);
    avant = toile(W, Ht);                                     // les bureaux seuls, pour repasser devant les personnages
    const a = avant.getContext("2d");
    a.imageSmoothingEnabled = true; a.imageSmoothingQuality = "high";
    a.drawImage(IM.decor, ox, oy, L * k, H * k);
    a.globalCompositeOperation = "destination-in";
    a.drawImage(IM.mBureaux, ox, oy, L * k, H * k);
    if (amb.mode !== "jour") {                                 // le dehors : nuit, aube ou soir, seulement dans les vitres
      const v = toile(W, Math.ceil(oy + 180 * k));
      const x = v.getContext("2d");
      x.imageSmoothingEnabled = true; x.imageSmoothingQuality = "high";
      x.drawImage(IM.decor, ox, oy, L * k, H * k);
      x.globalCompositeOperation = "multiply";
      const g = x.createLinearGradient(0, oy, 0, oy + 170 * k);
      if (amb.mode === "nuit") { g.addColorStop(0, "#141c46"); g.addColorStop(1, "#2a3566"); }
      else if (amb.mode === "soir") { g.addColorStop(0, "#8a6bb0"); g.addColorStop(1, "#ffab7a"); }
      else { g.addColorStop(0, "#9fb4e8"); g.addColorStop(1, "#ffcf9e"); }
      x.fillStyle = g; x.fillRect(0, 0, v.width, v.height);
      x.globalCompositeOperation = "source-over";
      if (amb.mode === "nuit") {
        x.fillStyle = "#e9ecff";
        const c = Math.max(1, Math.round(3 * k));
        for (const [sx, sy] of ETOILES) x.fillRect(Math.round(ox + sx * k), Math.round(oy + sy * k), c, c);
        x.fillStyle = "#f4f1dc"; x.beginPath(); x.arc(ox + 1302 * k, oy + 50 * k, 13 * k, 0, 7); x.fill();
        x.fillStyle = "#1b2452"; x.beginPath(); x.arc(ox + 1296 * k, oy + 46 * k, 11 * k, 0, 7); x.fill();
      }
      x.globalCompositeOperation = "destination-in";
      x.drawImage(vitres, 0, 0);
      f.drawImage(v, 0, 0);
      f.globalCompositeOperation = "multiply";                 // les deux vitres de la porte donnent aussi sur dehors
      f.fillStyle = amb.mode === "nuit" ? "#27306a" : amb.mode === "soir" ? "#f0a98c" : "#e9c9b6";
      for (const [vx, vl] of [[PORTE.x0, 94], [PORTE.x1 - 94, 94]]) {
        const X0 = Math.round(ox + vx * k), Y0 = Math.round(oy + PORTE.y0 * k);
        f.fillRect(X0, Y0, Math.round(ox + (vx + vl) * k) - X0, Math.round(oy + PORTE.y1 * k) - Y0);
      }
      f.globalCompositeOperation = "source-over";
    }
    // le cadran de l'horloge, vidé de ses aiguilles dessinées (les vraies sont tracées à chaque image)
    f.fillStyle = "#EEEEF4";
    f.beginPath(); f.ellipse(ox + (HORLOGE.x - 0.5) * k, oy + HORLOGE.y * k, (HORLOGE.rx - 3.2) * k, (HORLOGE.ry - 4.5) * k, 0, 0, 7); f.fill();
    cleFond = amb.mode;
  }

  // ---- éléments animés du décor
  function horloge() {
    const d = new Date(), k = cam.k;
    const hm = (d.getHours() % 12 + d.getMinutes() / 60) / 12 * Math.PI * 2, mn = (d.getMinutes() + d.getSeconds() / 60) / 60 * Math.PI * 2;
    ctx.save();
    ctx.translate(ex(HORLOGE.x - 0.5), ey(HORLOGE.y));
    ctx.scale((HORLOGE.rx / HORLOGE.ry) * k, k);              // le mur est vu de biais : le cadran est un cercle écrasé
    const R = HORLOGE.ry - 5;
    ctx.fillStyle = "#3a3a44";
    for (let i = 0; i < 4; i++) { const a = i * Math.PI / 2; ctx.fillRect(Math.sin(a) * (R - 2.5) - 1.6, -Math.cos(a) * (R - 2.5) - 1.6, 3.2, 3.2); }
    ctx.strokeStyle = "#1e1e26"; ctx.lineCap = "round";
    ctx.lineWidth = 3.6; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.sin(hm) * R * 0.52, -Math.cos(hm) * R * 0.52); ctx.stroke();
    ctx.lineWidth = 2.6; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.sin(mn) * R * 0.82, -Math.cos(mn) * R * 0.82); ctx.stroke();
    ctx.fillStyle = "#1e1e26"; ctx.beginPath(); ctx.arc(0, 0, 2.4, 0, 7); ctx.fill();
    ctx.restore();
  }

  function points(c, nom, cx, cy, taille, couleur) {
    const g = POINTS[nom];
    if (!g) return;
    const l = g[0].length * taille, h = g.length * taille;
    for (let r = 0; r < g.length; r++) for (let q = 0; q < g[r].length; q++) if (g[r][q] === "1") rect(c, cx - l / 2 + q * taille, cy - h / 2 + r * taille, taille, taille, couleur);
  }

  /** L'écran du bureau i, selon l'état de son agent. */
  function ecran(i, p, t) {
    const [x, y, l, h] = BUREAUX[i].ecran;
    if (!p) return;                                           // bureau libre : écran éteint, tel que dessiné
    const c = couleurSure(p.couleur), etat = p.etat, part = marqueMission(p);
    if (part?.etat === "termine") {                          // (1.0.48) mission d'équipe : sa part est faite, une coche discrète
      rect(ctx, x, y, l, h, "#0F2B1C"); points(ctx, "ok", x + l / 2, y + h / 2, 2.6, "#57D98A");
    } else if (etat === "travaille" && p.pose === "assis" && auSiege(p) && auTravail(p)) {
      rect(ctx, x, y, l, h, "#0E1626");
      const n = 5, pas = 5, u = t * 2.2 + p.frappe * 3, def = Math.floor(u);
      for (let r = 0; r < n; r++) {                            // des lignes de code qui défilent, la dernière s'écrit
        const g = hacher(p.id + (def + r)), retrait = (g % 3) * 4, lg = 12 + (g >> 3) % Math.max(4, l - 26 - retrait);
        const part = r === n - 1 ? u % 1 : 1;
        rect(ctx, x + 3 + retrait, y + 3 + r * pas, Math.max(2, lg * part * 0.5), 3, r % 2 ? "#8FA3C4" : melange(c, "#ffffff", 0.25));
        if (part === 1 && lg > 18) rect(ctx, x + 5 + retrait + lg * 0.5, y + 3 + r * pas, lg * 0.38, 3, "#55688A");
      }
      rect(ctx, x + 2, y + h - 4, l - 4, 2, "#27344F");
      rect(ctx, x + 2, y + h - 4, Math.max(2, (l - 4) * p.prog / 100), 2, c);
    } else if (etat === "travaille") {
      rect(ctx, x, y, l, h, "#0E1626"); rect(ctx, x + 3, y + 3, 14, 3, melange(c, "#ffffff", 0.25));
      if (t % 1 < 0.5) rect(ctx, x + 19, y + 3, 3, 3, "#8FA3C4");
    } else if (etat === "termine") {
      rect(ctx, x, y, l, h, "#0F2B1C"); points(ctx, "ok", x + l / 2, y + h / 2, 3.6, "#57D98A");
    } else if (etat === "besoin_aide") {
      rect(ctx, x, y, l, h, "#2B2209"); if (t % 1.2 < 0.85) points(ctx, "?", x + l / 2, y + h / 2, 3.4, "#F5B83D");
    } else if (etat === "erreur") {
      rect(ctx, x, y, l, h, t % 0.9 < 0.45 ? "#3A0D12" : "#2A0A0E"); points(ctx, "!", x + l / 2, y + h / 2, 3.4, "#FF6B6B");
    } else {                                                   // veille : un petit carré qui rebondit
      rect(ctx, x, y, l, h, "#0B0F18");
      const u = t * 9 + p.frappe * 11, bx = Math.abs((u % ((l - 10) * 2)) - (l - 10)), by = Math.abs(((u * 0.63) % ((h - 10) * 2)) - (h - 10));
      rect(ctx, x + 2 + bx, y + 2 + by, 6, 6, melange(c, "#0B0F18", 0.25));
    }
    rect(ctx, x, y, l, 1.5, "rgba(255,255,255,0.10)");        // reflet de la vitre
  }

  function chaise(i) {
    const s = SIEGES[i], e = CHAISE.echelle * persp(s.y) * cam.k;
    const l = Math.round(CHAISE.l * e), h = Math.round(CHAISE.h * e);
    ctx.drawImage(IM.chaise, Math.round(ex(s.x) - l / 2), Math.round(ey(s.y)) - h, l, h);
  }

  function ombre(p, e) {
    ctx.fillStyle = "rgba(70,52,22,0.20)";
    ctx.beginPath(); ctx.ellipse(ex(p.x), ey(p.y) - 1.5 * e, 27 * e, 7 * e, 0, 0, 7); ctx.fill();
  }

  /** Un personnage, selon sa pose : assis de dos derrière le dossier, debout, ou en marche. */
  function corps(p, t) {
    const s = ECHELLE * persp(p.y), e = s * cam.k;
    let dir = p.dir, img = IMAGE[dir], dy = 0, dx = 0, souffle = 0;
    const X = ex(p.x);
    if (p.assise > 0.02 && p.bureau >= 0 && !p.chemin) {
      // sur la chaise : on remonte un peu, et le dossier (dessiné après) cache le bas du corps
      const sg = SIEGES[p.bureau], pc = persp(sg.y);
      if (p.assise > 0.5) dir = regardAssis(p, t);
      img = IMAGE[dir];
      const yDebout = sg.y - 8, yAssis = sg.y - 27 * pc, y = yDebout + (yAssis - yDebout) * p.assise;
      const hautDossier = sg.y - CHAISE.h * CHAISE.echelle * pc;
      if (p.assise === 1) {
        const pix = Math.max(1, Math.round(1.2 * cam.k));
        if (dir !== "haut") dy = 0;
        else if (auTravail(p)) { if ((t * 1.1 + p.frappe) % 3.2 < 2.3 && Math.floor(t * 7 + p.frappe) % 2) dy = pix; }    // on tape, par rafales
        else if (Math.floor(t / 1.7 + p.frappe) % 2) dy = pix;                                                                 // on respire
      }
      const lignes = p.assise > 0.5 ? borne(PL.gy - (y - (hautDossier + 9)) / s, 30, PL.ch) : PL.ch;
      tirer(ctx, p.sprite, img, X, ey(y), e, dir === "gauche", lignes, dy);
      return;
    }
    if (p.chemin && !p.cede) {                                 // marche : pas, arrêt, pas, arrêt — le corps rebondit
      const ph = Math.floor(p.marche / 13) % 4;
      img += ph === 0 ? 1 : ph === 2 ? 2 : 0;
      if (ph % 2) dy = -Math.max(1, Math.round(2 * e));
    } else if (!p.chemin) {
      if (t - p.saut < 1.1) dy = -Math.round(Math.sin((((t - p.saut) % 0.55) / 0.55) * Math.PI) * 15 * e);
      else if (Math.floor(t / 1.5 + p.frappe) % 2) souffle = 1;  // respiration : le haut du corps monte d'un pixel
      if (t - p.secoue < 0.5) dx = Math.round(Math.sin((t - p.secoue) * 42) * 2.4 * e);
    }
    ombre(p, e);
    const Y = ey(p.y);
    if (souffle) {
      const coupe = PL.gy - PERSOS[p.sprite][1];               // seul le buste respire, les pieds restent au sol
      tirer(ctx, p.sprite, img, X + dx, Y, e, dir === "gauche", PL.ch, 0, coupe);
      tirer(ctx, p.sprite, img, X + dx, Y, e, dir === "gauche", coupe, 0, 0, souffle);
    } else tirer(ctx, p.sprite, img, X + dx, Y, e, dir === "gauche", PL.ch, dy);
  }

  // ---- les post-it (1.0.41) : comme ceux que Justin a dessinés au tableau — un carré de la couleur de l'agent, bordé
  // plus sombre, deux petites lignes. Couleurs déjà validées (couleurSure) ; les teintes sont gardées en cache (borné).
  const teintes = new Map();
  function teinte(c) {
    let v = teintes.get(c);
    if (!v) {
      const s = couleurSure(c);
      v = [melange(s, "#ffffff", 0.14), melange(s, "#000000", 0.42), melange(s, "#000000", 0.3)];
      if (teintes.size > 40) teintes.clear();
      teintes.set(c, v);
    }
    return v;
  }
  /** Un post-it de côté c (pixels du décor), coin haut-gauche en (x, y). */
  function postit(x, y, c, couleur) {
    const [clair, fonce, trait] = teinte(couleur), b = Math.max(1.2, c * 0.13);
    rect(ctx, x, y, c, c, fonce); rect(ctx, x + b, y + b, c - 2 * b, c - 2 * b, clair);
    if (c >= 8) {
      const lx = x + c * 0.27, ll = c * 0.46, lh = Math.max(1, c * 0.11);
      rect(ctx, lx, y + c * 0.32, ll, lh, trait); rect(ctx, lx, y + c * 0.57, ll, lh, trait);
    }
  }
  /**
   * 1.0.48 — le grand post-it d'une mission d'équipe, de côté c, coin haut-gauche en (x, y) : bordé sombre, une bande par
   * membre (sa couleur, dans l'ordre), deux traits d'écriture blancs par-dessus. Couleurs déjà validées (couleurSure).
   */
  function grandPostit(x, y, c, couleurs) {
    const cs = couleurs && couleurs.length ? couleurs.slice(0, 6) : [PATRON.couleur], b = Math.max(1.2, c * 0.08), h = (c - 2 * b) / cs.length;
    rect(ctx, x, y, c, c, "#2B2C36");
    cs.forEach((couleur, k) => rect(ctx, x + b, y + b + k * h, c - 2 * b, k === cs.length - 1 ? c - 2 * b - k * h : h + 0.5, teinte(couleur)[0]));
    if (c >= 14) {
      const lh = Math.max(1, c * 0.07);
      rect(ctx, x + c * 0.22, y + c * 0.36, c * 0.56, lh, "rgba(255,255,255,0.85)"); rect(ctx, x + c * 0.22, y + c * 0.58, c * 0.4, lh, "rgba(255,255,255,0.85)");
    }
  }
  /** Sur le bureau d'un membre, à la place du post-it d'une tâche : un petit grand post-it, et un badge pour sa part
   *  (une coche verte : faite ; un point rouge : en erreur). */
  function insigneMission(i, part) {
    const [x, y] = POSTIT_BUREAU.places[i], c = GRAND.bureau;
    grandPostit(x, y, c, monde.grand?.couleurs || couleursMission(monde.mission));
    if (part.etat === "termine") { rect(ctx, x + c - 6, y + c - 6, 9, 8, "#1E7F45"); points(ctx, "ok", x + c - 1.5, y + c - 2, 1.05, "#FFFFFF"); }
    else if (part.etat === "erreur") { rect(ctx, x + c - 5, y + c - 5, 7, 7, "#D0343B"); rect(ctx, x + c - 2.5, y + c - 3.5, 2, 4, "#FFFFFF"); }
  }
  /** Une boule de papier froissé (un post-it jeté), de rayon r, centrée en (cx, cy) — en pixels du décor. */
  function boule(cx, cy, r, couleur) {
    const [clair, fonce, trait] = teinte(couleur), u = r / 4;
    rect(ctx, cx - 2 * u, cy - 4 * u, 4 * u, 8 * u, trait); rect(ctx, cx - 4 * u, cy - 2 * u, 8 * u, 4 * u, trait); rect(ctx, cx - 3 * u, cy - 3 * u, 6 * u, 6 * u, trait);
    rect(ctx, cx - 2 * u, cy - 3 * u, 4 * u, 6 * u, clair); rect(ctx, cx - 3 * u, cy - 2 * u, 6 * u, 4 * u, clair);
    rect(ctx, cx - 2 * u, cy - u, 2 * u, u, fonce); rect(ctx, cx, cy + 0.5 * u, 2 * u, u, fonce); rect(ctx, cx - 0.5 * u, cy - 2.5 * u, u, 1.5 * u, fonce);      // les plis
  }
  /** Les distributeurs du chat : la bonbonne d'eau et la trémie de croquettes, au niveau où elles en sont. */
  function gamelles() {
    if (!IM.gamelles) return;
    const g = GAMELLES, l = g.cw * g.echelle, h = g.ch * g.echelle, niveau = (v) => Math.max(0, Math.min(3, Math.ceil(v * 3 - 1e-6)));
    [[g.eau, niveau(monde.eau)], [g.croq, 4 + niveau(monde.croq)]].forEach(([x, img]) => {
      ctx.drawImage(IM.gamelles, img * g.cw, 0, g.cw, g.ch, Math.round(ex(x - l / 2)), Math.round(ey(g.y - h)), Math.round(l * cam.k), Math.round(h * cam.k));
    });
  }
  /** Une tache : traces de pas boueuses, flaque d'eau, papier (boule de la couleur du post-it, ou feuille blanche), ou
   *  traces sur une vitre. */
  function salete(s) {
    if (s.cache) return;
    if (s.type === "pas") {
      for (let i = 0; i < 4; i++) {                             // quatre empreintes, gauche-droite, en biais
        const x = s.x - 18 + i * 12, y = s.y - 3 + (i % 2 ? 5 : -4);
        rect(ctx, x, y, 7, 5, "rgba(92,62,34,0.72)"); rect(ctx, x - 5, y + 0.5, 4, 4, "rgba(92,62,34,0.66)");
      }
    } else if (s.type === "vitre") {                          // des traces de doigts et de poussière sur le carreau
      rect(ctx, s.x - 11, s.y - 7, 15, 3, "rgba(255,255,255,0.55)"); rect(ctx, s.x - 6, s.y - 2, 18, 3, "rgba(255,255,255,0.46)");
      rect(ctx, s.x - 12, s.y + 3, 12, 3, "rgba(255,255,255,0.5)"); rect(ctx, s.x + 3, s.y + 7, 8, 2, "rgba(255,255,255,0.4)");
      rect(ctx, s.x + 6, s.y - 8, 3, 3, "rgba(120,108,84,0.45)"); rect(ctx, s.x - 3, s.y + 8, 3, 2, "rgba(120,108,84,0.4)"); rect(ctx, s.x - 14, s.y - 2, 2, 2, "rgba(120,108,84,0.4)");
    } else if (s.type === "flaque") {
      rect(ctx, s.x - 15, s.y - 2, 30, 6, "rgba(96,176,238,0.5)"); rect(ctx, s.x - 10, s.y - 5, 22, 11, "rgba(96,176,238,0.5)");
      rect(ctx, s.x - 6, s.y - 3, 7, 2, "rgba(255,255,255,0.75)"); rect(ctx, s.x + 16, s.y + 4, 4, 3, "rgba(96,176,238,0.55)");
    } else if (s.c) boule(s.x, s.y, 5, s.c);
    else { rect(ctx, s.x - 8, s.y - 5, 16, 11, "#8E93A3"); rect(ctx, s.x - 7, s.y - 4, 14, 9, "#FFFFFF"); rect(ctx, s.x - 5, s.y - 2, 9, 1.4, "#B9BDCB"); rect(ctx, s.x - 5, s.y + 1, 7, 1.4, "#B9BDCB"); }
  }
  /** Le post-it qu'il a en main (le patron qui va le coller, l'agent qui le rapporte ou va le jeter). */
  function enMain(p) {
    const c = p.tient || (p.equipe && p.pi === "main" ? p.piCouleur : null);
    if (!c || (p.assise > 0.5 && !p.chemin)) return;
    const h = main(p), z = (Array.isArray(c) ? GRAND.main : POSTIT_MAIN) * persp(p.y);
    if (Array.isArray(c)) grandPostit(h.x - z / 2, h.y - z / 2, z, c);      // (1.0.48) le grand post-it d'une mission
    else postit(h.x - z / 2, h.y - z / 2, z, c);
  }
  /** Une case de la planche du ménage, posée par le bas au milieu en (X, Y) pixels d'écran. */
  function caseMenage(img, X, Y, e, miroir = false) {
    if (!IM.menage) return;
    const l = Math.round(MENAGE.cw * e), h = Math.round(MENAGE.ch * e), x = Math.round(X - l / 2), y = Math.round(Y) - h;
    if (miroir) { ctx.save(); ctx.translate(x + l, 0); ctx.scale(-1, 1); ctx.drawImage(IM.menage, img * MENAGE.cw, 0, MENAGE.cw, MENAGE.ch, 0, y, l, h); ctx.restore(); }
    else ctx.drawImage(IM.menage, img * MENAGE.cw, 0, MENAGE.cw, MENAGE.ch, x, y, l, h);
  }
  /** Son outil : balai, serpillière ou aspirateur poussé devant lui (deux temps), plumeau qui s'agite au-dessus de l'épaule,
   *  ou chiffon sur la vitre. */
  function outil(p, t, devant) {
    if (!p.outil) return;
    const s = ECHELLE * persp(p.y), e = s * cam.k, I = MENAGE.img;
    if (OUTILS_SOL.includes(p.outil)) {
      const derriere = p.dir === "haut";
      if (derriere === devant) return;
      // deux temps : au rythme des pas quand il avance, tout seul quand il frotte sur place
      const pas = p.chemin ? Math.floor(p.marche / 11) % 2 : Math.floor(t * 3.4) % 2, va = (pas ? 1 : -1) * (p.chemin ? 2.5 : 5) * s;
      const gauche = p.dir === "gauche", d = gauche ? -1 : 1;
      const X = p.x + d * (p.dir === "bas" || p.dir === "haut" ? 20 : 30) * s + va, Y = p.y + (p.dir === "bas" ? 7 : p.dir === "haut" ? -5 : 2);
      caseMenage(I[p.outil + (pas ? "B" : "A")], ex(X), ey(Y), e, gauche);
    } else if (p.outil === "plumeau" && devant) {
      const v = Math.floor(t * 6) % 2, d = p.dir === "gauche" ? -1 : 1;
      caseMenage(v ? I.plumeauB : I.plumeauA, ex(p.x + d * (44 + v * 4) * s), ey(p.y - (46 + v * 3) * s), e * 0.9, d < 0);
    } else if (p.outil === "chiffon" && p.cible && devant) {
      const a = t * 5.5;                                        // le chiffon tourne sur la tache
      caseMenage(Math.floor(t * 4) % 2 ? I.chiffonB : I.chiffonA, ex(p.cible.x + Math.cos(a) * 8), ey(p.cible.y + 11 + Math.sin(a) * 5), e * 1.15);
    }
  }
  /** La poubelle (la corbeille de Justin) et ce qu'elle contient : les dernières boules de papier dépassent du bord. */
  function poubelle() {
    if (!IM.corbeille) return;
    const C = CORBEILLE, e = C.echelle, l = C.l * e, h = C.h * e, x0 = C.x - l / 2, y0 = C.y - h;
    ctx.drawImage(IM.corbeille, Math.round(ex(x0)), Math.round(ey(y0)), Math.round(l * cam.k), Math.round(h * cam.k));
    const dedans = monde.poubelle.slice(-DEPASSE.length);
    if (!dedans.length) return;
    const rebord = y0 + C.bord * e;
    ctx.save();
    ctx.beginPath(); ctx.rect(Math.round(ex(x0 - 10)), Math.round(ey(y0 - 20)), Math.round((l + 20) * cam.k), Math.round(ey(rebord)) - Math.round(ey(y0 - 20))); ctx.clip();
    dedans.forEach((couleur, i) => { const [dx, dy] = DEPASSE[i]; boule(C.x + dx, y0 + dy + 6, 5, couleur); });
    ctx.restore();
  }
  /** Une étincelle de propreté : elle naît, grandit, puis s'éteint. */
  function etincelle(e, t) {
    const u = (t - e.t0) / e.d, I = MENAGE.img;
    const img = u < 0.2 ? I.eclat1 : u < 0.55 ? I.eclat3 : I.eclat2;
    ctx.globalAlpha = borne((1 - u) / 0.3, 0, 1);
    caseMenage(img, ex(e.x), ey(e.y + 8), 0.75 * cam.k);
    ctx.globalAlpha = 1;
  }

  function perso(p, t) {
    if (p.alpha === 0) return;
    if (p.chat) { chat(p, t); return; }
    if (p.menage) { outil(p, t, false); corps(p, t); outil(p, t, true); return; }
    if (!((p.patron || p.visite) && p.x > PP.seuil)) { corps(p, t); enMain(p); return; }
    // Le patron (ou un agent de l'appli qui entre ou sort de son bureau) est encore dans l'embrasure de sa porte : on ne voit de lui que ce qui passe par l'ouverture — de
    // plus en plus à mesure qu'il avance vers la pièce — et le battant, tant qu'il glisse, passe devant lui.
    ctx.save(); tracePorte(40 * borne((PP.seuil + 30 - p.x) / 30, 0, 1)); ctx.clip();
    corps(p, t);
    ctx.restore();
    if (monde.porteP < 1) { ctx.save(); tracePorte(); ctx.clip(); battantPatron(); ctx.restore(); }
  }

  // ---- le chat et son panier
  /** Une case de la planche du chat, posée par le bas : (X, Y) = le milieu de ses pattes, en pixels d'écran. */
  function caseChat(img, X, Y, e, miroir = false) {
    if (!IM.chat) return;
    const l = Math.round(CHAT.cw * e), h = Math.round(CHAT.ch * e), x = Math.round(X - l / 2), y = Math.round(Y) - h;
    if (miroir) { ctx.save(); ctx.translate(x + l, 0); ctx.scale(-1, 1); ctx.drawImage(IM.chat, img * CHAT.cw, 0, CHAT.cw, CHAT.ch, 0, y, l, h); ctx.restore(); }
    else ctx.drawImage(IM.chat, img * CHAT.cw, 0, CHAT.cw, CHAT.ch, x, y, l, h);
  }
  function panier(t) {
    const e = CHAT.echelle * persp(PANIER.y) * cam.k, X = ex(PANIER.x), Y = ey(PANIER.y);
    caseChat(CHAT.img.panier, X, Y, e);
    const minou = monde.persos.get(CHAT.id);
    if (minou && minou.dodo && !minou.vol) {                  // il dort dedans : en boule, le bord du panier passe devant lui
      const souffle = Math.floor(t / 1.6) % 2 ? Math.max(1, Math.round(1.2 * cam.k)) : 0;
      caseChat(CHAT.img.dort, X, Y - 17 * e - souffle, e);
      caseChat(CHAT.img.panierDevant, X, Y, e);
    }
  }
  function chat(p, t) {
    if (p.dodo && !p.vol) return;                             // dans son panier : c'est le panier qui le dessine
    const e = CHAT.echelle * persp(p.y) * cam.k;
    let img = CHAT.img.debout, miroir = p.cote === "gauche";
    if (p.vol) img = CHAT.img.marcheA;
    else if (p.chemin || p.frotte) img = Math.floor(p.marche / 9) % 2 ? CHAT.img.marcheA : CHAT.img.marcheB;
    else if (p.pose === "assis") { img = t < p.contentA ? CHAT.img.content : CHAT.img.assis; miroir = false; }
    if (p.sur < 0) { ctx.fillStyle = "rgba(70,52,22,0.20)"; ctx.beginPath(); ctx.ellipse(ex(p.x), ey(p.y) - 1.5 * e, (p.pose === "assis" && !p.chemin ? 30 : 42) * e, 8 * e, 0, 0, 7); ctx.fill(); }
    const croque = p.mange && Math.floor(t * 5) % 2 ? 2 * e : 0;      // il mange, il boit : la tête qui plonge
    caseChat(img, ex(p.x), ey(p.y - p.haut) + croque, e, miroir);
  }

  /** Sommet du personnage (pour poser bulle et étiquette), en pixels du décor. */
  function sommet(p) {
    if (p.chat) return p.y - p.haut - (p.dodo ? 46 : p.pose === "assis" && !p.chemin ? 64 : 68) * CHAT.echelle * persp(p.y);
    const s = ECHELLE * persp(p.y);
    if (p.assise > 0.5 && p.bureau >= 0 && !p.chemin) { const sg = SIEGES[p.bureau]; return sg.y - 27 * persp(sg.y) - PERSOS[p.sprite][regardAssis(p, monde.t) === "haut" ? 3 : 4] * s; }
    return p.y - PERSOS[p.sprite][p.dir === "bas" ? 2 : p.dir === "haut" ? 3 : 4] * s;
  }

  /** Une phrase dans sa bulle, rendue une fois dans un petit canvas : le texte, coupé en trois lignes au plus. */
  const phrases = new Map();
  function phrase(txt) {
    const taille = Math.round(borne(17 * cam.k, 10 * cam.dpr, 16 * cam.dpr));
    const large = Math.round(borne(236 * cam.k, 112 * cam.dpr, 250 * cam.dpr));
    const cle = `${taille}|${large}|${txt}`;
    let c = phrases.get(cle);
    if (c) return c;
    const fonte = `600 ${taille}px ${police()}`;
    ctx.save(); ctx.font = fonte;
    const lignes = [];
    let ligne = "", reste = false;
    for (const mot of txt.split(" ")) {
      const essai = ligne ? ligne + " " + mot : mot;
      if (!ligne || ctx.measureText(essai).width <= large) { ligne = essai; continue; }
      if (lignes.length === 2) { reste = true; break; }        // pas de quatrième ligne
      lignes.push(ligne); ligne = mot;
    }
    lignes.push(reste ? ligne.replace(/[\s,;:.!?…-]+$/, "") + "…" : ligne);
    const lt = Math.ceil(Math.max(...lignes.map((l) => ctx.measureText(l).width)));
    ctx.restore();
    const px = Math.round(taille * 0.72), py = Math.round(taille * 0.48), il = Math.round(taille * 1.3), bord = Math.max(2, Math.round(1.6 * cam.dpr));
    c = toile(lt + (px + bord) * 2, lignes.length * il + (py + bord) * 2);
    const x = c.getContext("2d");
    x.fillStyle = "#17171d"; cadre(x, 0, 0, c.width, c.height, taille * 0.7 + bord);
    x.fillStyle = "#FDFDF8"; cadre(x, bord, bord, c.width - bord * 2, c.height - bord * 2, taille * 0.7);
    x.font = fonte; x.textBaseline = "middle"; x.fillStyle = "#20212a";
    lignes.forEach((l, i) => x.fillText(l, bord + px, bord + py + il * (i + 0.5) + 1));
    if (phrases.size > 40) phrases.clear();
    phrases.set(cle, c);
    return c;
  }
  function bulleTexte(p, b, t) {
    const c = phrase(b.texte), age = t - b.t0, k = cam.k, bord = Math.max(2, Math.round(1.6 * cam.dpr));
    const ech = age < 0.18 ? 0.6 + (age / 0.18) * 0.45 : age < 0.26 ? 1.05 - ((age - 0.18) / 0.08) * 0.05 : 1;
    const l = Math.round(c.width * ech), h = Math.round(c.height * ech), queue = Math.round(10 * k * ech);
    // la pointe : juste au-dessus de la tête de celui qui parle — ou sur la porte du patron, s'il travaille derrière (1.0.43)
    const ax = ex(p.cabinet ? BULLE_PORTE.x : p.x), ay = ey(p.cabinet ? BULLE_PORTE.y : sommet(p) - 8);
    const X0 = cam.ox + 5 * cam.dpr, X1 = cam.ox + L * k - 5 * cam.dpr;
    const x = Math.round(borne(ax - l / 2, X0, Math.max(X0, X1 - l)));
    const y = Math.round(Math.max(cam.oy + 4 * cam.dpr, ay - queue - h));
    const tx = borne(ax, x + 12 * cam.dpr, x + l - 12 * cam.dpr), demi = Math.max(4, 7 * k * ech);
    ctx.globalAlpha = b.d - age < 0.18 ? Math.max(0, (b.d - age) / 0.18) : 1;
    ctx.fillStyle = "#17171d";
    ctx.beginPath(); ctx.moveTo(tx - demi - bord, y + h - bord); ctx.lineTo(tx, y + h + queue + bord); ctx.lineTo(tx + demi + bord, y + h - bord); ctx.fill();
    ctx.drawImage(c, x, y, l, h);
    ctx.fillStyle = "#FDFDF8";
    ctx.beginPath(); ctx.moveTo(tx - demi, y + h - bord - 1); ctx.lineTo(tx, y + h + queue - bord); ctx.lineTo(tx + demi, y + h - bord - 1); ctx.fill();
    ctx.globalAlpha = 1;
  }
  /** Hauteur prise par la bulle au-dessus de la tête (pixels du décor) : le nom se pose au-dessus. */
  const hauteurBulle = (b) => (b.texte ? (phrase(b.texte).height + 10 * cam.k) / cam.k + 14 : 50);

  function bulle(p, t) {
    const b = p.bulle;
    if (!b || (p.alpha === 0 && !(p.cabinet && b.texte))) return;
    if (b.texte) { bulleTexte(p, b, t); return; }
    const age = t - b.t0, k = cam.k;
    const ech = age < 0.22 ? 0.4 + (age / 0.22) * 0.75 : age < 0.32 ? 1.15 - ((age - 0.22) / 0.1) * 0.15 : 1;
    const l = 38 * ech, h = 34 * ech, cx = p.x + 22, cy = sommet(p) - 10 + Math.sin(t * 2.6) * 1.5 - h / 2;
    ctx.globalAlpha = b.d - age < 0.18 ? Math.max(0, (b.d - age) / 0.18) : 1;
    ctx.fillStyle = "#17171d";
    cadre(ctx, ex(cx - l / 2) - 2, ey(cy - h / 2) - 2, l * k + 4, h * k + 4, 7 * k * ech + 2);
    ctx.beginPath(); ctx.moveTo(ex(cx - 11 * ech), ey(cy + h / 2 - 1)); ctx.lineTo(ex(cx - 16 * ech), ey(cy + h / 2 + 9 * ech) + 2); ctx.lineTo(ex(cx - 1 * ech) + 2, ey(cy + h / 2 - 1)); ctx.fill();
    ctx.fillStyle = "#FDFDF8";
    cadre(ctx, ex(cx - l / 2), ey(cy - h / 2), l * k, h * k, 7 * k * ech);
    ctx.beginPath(); ctx.moveTo(ex(cx - 9.5 * ech), ey(cy + h / 2 - 2)); ctx.lineTo(ex(cx - 14 * ech), ey(cy + h / 2 + 6 * ech)); ctx.lineTo(ex(cx - 3 * ech), ey(cy + h / 2 - 2)); ctx.fill();
    if (ech > 0.9) {
      if (b.icone === "…") { for (let i = 0; i < 3; i++) if ((age * 3) % 4 > i) rect(ctx, cx - 11 + i * 9, cy - 2.5, 5, 5, TONS["…"]); }
      else if (b.icone === "goutte") {                         // la goutte d'eau, en couleurs
        const g = GOUTTE.grille, pas = 2.3, gx = cx - g[0].length * pas / 2, gy = cy - g.length * pas / 2;
        for (let r = 0; r < g.length; r++) for (let q = 0; q < g[r].length; q++) if (g[r][q] !== ".") rect(ctx, gx + q * pas, gy + r * pas, pas, pas, GOUTTE.tons[g[r][q]]);
      } else points(ctx, b.icone, cx, cy, 3.3, TONS[b.icone] || "#333");
    }
    ctx.globalAlpha = 1;
  }

  /** Étiquette du nom : rendue une fois dans un petit canvas, puis recopiée. */
  function etiquette(p) {
    const taille = Math.round(borne(15.5 * cam.k, 9 * cam.dpr, 15 * cam.dpr));
    const cle = `${p.nom}|${p.couleur}|${taille}|${p.patron ? 2 : p.equipe ? 1 : 0}`;
    let c = etiquettes.get(cle);
    if (!c) {
      ctx.save(); ctx.font = `600 ${taille}px ${police()}`;
      const lt = Math.ceil(ctx.measureText(p.nom).width); ctx.restore();
      const py = Math.round(taille * 0.34), px = Math.round(taille * 0.6), pastille = Math.round(taille * 0.62), ecart = Math.round(taille * 0.45);
      c = toile(lt + px * 2 + pastille + ecart, taille + py * 2);
      const x = c.getContext("2d");
      x.fillStyle = "rgba(16,18,26,0.80)"; cadre(x, 0, 0, c.width, c.height, c.height / 2);
      x.fillStyle = p.couleur;
      if (p.patron) {                                          // le patron : un losange
        const cx = px + pastille / 2, cy = c.height / 2, r = pastille * 0.64;
        x.beginPath(); x.moveTo(cx, cy - r); x.lineTo(cx + r, cy); x.lineTo(cx, cy + r); x.lineTo(cx - r, cy); x.closePath(); x.fill();
      } else if (p.equipe) cadre(x, px, (c.height - pastille) / 2, pastille, pastille, pastille * 0.3);
      else { x.beginPath(); x.arc(px + pastille / 2, c.height / 2, pastille / 2, 0, 7); x.fill(); }
      x.font = `600 ${taille}px ${police()}`; x.textBaseline = "middle"; x.fillStyle = "#F4F5F8";
      x.fillText(p.nom, px + pastille + ecart, c.height / 2 + 1);
      if (etiquettes.size > 60) etiquettes.clear();
      etiquettes.set(cle, c);
    }
    return c;
  }
  function noms() {
    const poses = [];
    const liste = [...monde.persos.values()].filter((p) => p.alpha !== 0 && p.nom && p.y <= 1000 && !(p.patron && p.x > PP.seuil)).sort((u, v) => v.y - u.y);
    for (const p of liste) {
      const c = etiquette(p);
      const x = Math.round(ex(p.x) - c.width / 2);
      let y = Math.round(ey(sommet(p) - (p.bulle ? hauteurBulle(p.bulle) : 6))) - c.height;
      for (let essai = 0; essai < 4; essai++) {                // une étiquette déjà posée au même endroit : on monte d'un cran
        const gene = poses.find((q) => x < q.x + q.l + 2 && x + c.width + 2 > q.x && y < q.y + q.h + 1 && y + c.height + 1 > q.y);
        if (!gene) break;
        y = gene.y - c.height - 2;
      }
      poses.push({ x, y, l: c.width, h: c.height });
      ctx.drawImage(c, x, y);
      if (!p.equipe && !p.fini && !p.patron && !p.menage) {    // un agent de l'appli Claude : sa progression sous le nom
        const l = c.width - 12, h = Math.max(2, Math.round(2.5 * cam.dpr));
        ctx.fillStyle = "rgba(16,18,26,0.80)"; ctx.fillRect(x + 5, y + c.height + 1, l + 2, h + 2);
        ctx.fillStyle = p.couleur; ctx.fillRect(x + 6, y + c.height + 2, Math.round(l * p.prog / 100), h);
      }
    }
  }

  // ---- la porte vitrée : les deux battants glissent dans le mur
  function porteDessous() {
    if (monde.porte <= 0) return;
    const { x0, x1, y0, y1 } = PORTE;
    rect(ctx, x0, y0, x1 - x0, y1 - y0, SOL);
    const g = ctx.createLinearGradient(0, ey(y0), 0, ey(y0 + 46));
    g.addColorStop(0, "rgba(60,44,30,0.42)"); g.addColorStop(1, "rgba(60,44,30,0)");
    ctx.fillStyle = g; ctx.fillRect(Math.round(ex(x0)), Math.round(ey(y0)), Math.round((x1 - x0) * cam.k), Math.round(46 * cam.k));
  }
  function porteDessus() {
    if (monde.porte <= 0) return;
    const { x0, x1, y0, y1, axe } = PORTE;
    const o = monde.porte * monde.porte * (3 - 2 * monde.porte) * 88;      // ouverture en douceur
    const X0 = Math.round(ex(x0)), X1 = Math.round(ex(x1)), Y0 = Math.round(ey(y0)), Y1 = Math.round(ey(y1)), XA = Math.round(ex(axe));
    ctx.save(); ctx.beginPath(); ctx.rect(X0, Y0, X1 - X0, Y1 - Y0); ctx.clip();
    const d = Math.round(o * cam.k);
    ctx.drawImage(fond, X0, Y0, XA - X0, Y1 - Y0, X0 - d, Y0, XA - X0, Y1 - Y0);
    ctx.drawImage(fond, XA, Y0, X1 - XA, Y1 - Y0, XA + d, Y0, X1 - XA, Y1 - Y0);
    ctx.restore();
  }

  // ---- la porte du patron (mur de droite, sous l'horloge) : le battant glisse le long du mur et découvre l'embrasure
  const PP = PORTE_PATRON;
  /** Trace le panneau de la porte. elargi : son bord côté pièce reculé d'autant (pixels du décor) ; (dx, dy) : décalage en pixels d'écran. */
  function tracePorte(elargi = 0, dx = 0, dy = 0) {
    ctx.beginPath();
    PP.quad.forEach(([x, y], i) => {
      const X = ex(x - (i === 0 || i === 3 ? elargi : 0)) + dx, Y = ey(y) + dy;
      if (i) ctx.lineTo(X, Y); else ctx.moveTo(X, Y);
    });
    ctx.closePath();
  }
  const boitePorte = () => [Math.floor(ex(PP.boite[0])), Math.floor(ey(PP.boite[1])), Math.ceil((PP.boite[2] - PP.boite[0]) * cam.k), Math.ceil((PP.boite[3] - PP.boite[1]) * cam.k)];
  /** Le battant, glissé de ce qu'il faut. À dessiner dans un clip déjà posé sur le panneau. */
  function battantPatron() {
    const o = monde.porteP, g = o * o * (3 - 2 * o) * 0.94;      // ouverture en douceur ; un filet de battant reste visible
    const dx = Math.round(PP.glisse[0] * g * cam.k), dy = Math.round(PP.glisse[1] * g * cam.k);
    const [x0, y0, l, h] = boitePorte();
    ctx.save(); tracePorte(0, dx, dy); ctx.clip();
    ctx.drawImage(fond, x0, y0, l, h, x0 + dx, y0 + dy, l, h);
    ctx.restore();
  }
  function portePatron() {
    if (monde.porteP <= 0) return;
    const [x0, y0, l, h] = boitePorte();
    ctx.save(); tracePorte(); ctx.clip();
    const g = ctx.createLinearGradient(0, y0, 0, y0 + h);       // l'intérieur du bureau : sombre
    g.addColorStop(0, "#0c0908"); g.addColorStop(1, "#261b14");
    ctx.fillStyle = g; ctx.fillRect(x0, y0, l, h);
    battantPatron();
    ctx.restore();
  }

  // ---- neige de décembre, derrière les vitres
  function neige(t) {
    const m = monde;
    if (!m.flocons) m.flocons = Array.from({ length: 46 }, () => ({ v: Math.floor(Math.random() * 2), x: Math.random(), y: Math.random(), s: hasard(9, 22), d: hasard(0, 7) }));
    const k = cam.k, h = vitres.height;
    if (!voile || voile.width !== cam.W || voile.height !== h) voile = toile(cam.W, h);
    const x = voile.getContext("2d");
    x.globalCompositeOperation = "source-over"; x.clearRect(0, 0, voile.width, h);
    x.fillStyle = "rgba(255,255,255,0.92)";
    const c = Math.max(1, Math.round(3 * k));
    for (const f of m.flocons) {
      const [vx, vy, vl, vh] = VITRES[f.v];
      const fy = (f.y + t * f.s / vh) % 1, fx = f.x + Math.sin(t * 0.8 + f.d) * 0.012;
      x.fillRect(Math.round(cam.ox + (vx + fx * vl) * k), Math.round(cam.oy + (vy + fy * vh) * k), c, c);
    }
    x.globalCompositeOperation = "destination-in";
    x.drawImage(vitres, 0, 0);
    ctx.drawImage(voile, 0, 0);
  }

  // ---- une image
  function dessiner() {
    if (!cam && !disposer()) return;
    const m = monde, t = m.t, k = cam.k;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
    ctx.clearRect(0, 0, cam.W, cam.H);
    if (!pret) return;
    const a = ambiance(m.reglages);
    m.nuit = a.mode === "nuit";
    if (!fond || a.mode !== cleFond) { amb = a; construireFond(); }
    amb = a;
    const X = cam.ox, Y = cam.oy, LW = Math.round(L * k), LH = Math.round(H * k);
    ctx.save();
    ctx.beginPath(); ctx.rect(X, Y, LW, LH); ctx.clip();        // rien ne dépasse du décor (un clip droit ne coûte rien)
    ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "medium";
    ctx.drawImage(fond, 0, 0);
    if (amb.neige) neige(t);
    horloge();
    // fontaine : des bulles montent dans la bonbonne (surtout quand on se sert)
    const sert = t - m.glouglou < 3;
    for (let i = 0; i < (sert ? 5 : 1); i++) {
      const u = (t * (sert ? 0.9 : 0.22) + i * 0.37) % 1;
      if (!sert && u > 0.5) continue;
      rect(ctx, FONTAINE.x0 + 6 + ((i * 53) % (FONTAINE.x1 - FONTAINE.x0 - 12)), FONTAINE.y1 - 6 - u * (FONTAINE.y1 - FONTAINE.y0 - 12), 3, 3, "rgba(255,255,255,0.85)");
    }
    // imprimante : une feuille sort
    if (m.impression > 0 && t - m.impression < 40) {
      const u = borne((t - m.impression) / 1.6, 0, 1);
      rect(ctx, IMPRIMANTE.x - IMPRIMANTE.l / 2, IMPRIMANTE.y, IMPRIMANTE.l, 2 + u * 11, "#FFFFFF");
      rect(ctx, IMPRIMANTE.x - IMPRIMANTE.l / 2 + 4, IMPRIMANTE.y + 2 + u * 5, IMPRIMANTE.l - 8, 1.5, "#B9BDCB");
    }
    // les post-it des tâches confiées, collés au tableau par le patron (1.0.41) : de la couleur de l'agent
    for (const q of m.postits) {
      const pl = POSTIT.places[q.place];
      if (!pl) continue;
      const u = borne((t - q.t0) / 0.25, 0, 1), z = u < 1 ? 0.5 + u * 0.62 : 1, c = POSTIT.c * z, d = (POSTIT.c - c) / 2;
      postit(pl[0] + d, pl[1] + d, c, q.couleur);
    }
    // 1.0.48 — le grand post-it multicolore d'une mission d'équipe, sur sa paire de places
    if (m.grand && m.grand.etape === "tableau") {
      const [gx, gy, gc] = boiteGrand(m.grand.paire), u = borne((t - m.grand.t1) / 0.3, 0, 1), c = gc * (u < 1 ? 0.5 + u * 0.62 : 1);
      grandPostit(gx + (gc - c) / 2, gy + (gc - c) / 2, c, m.grand.couleurs);
    }
    for (const sa of m.saletes) salete(sa);                      // la saleté est au sol ou sur les vitres : tout le monde passe devant
    porteDessous();
    portePatron();
    // tout ce qui a une profondeur, trié du fond vers l'avant
    const titulaire = new Array(6).fill(null);
    for (const p of m.persos.values()) if (p.equipe && !p.part && p.bureau >= 0) titulaire[p.bureau] = p;
    const liste = [];
    BUREAUX.forEach((b, i) => liste.push({ y: b.boite[3], f: () => {
      const [x0, y0, x1, y1] = b.boite, bx = Math.floor(ex(x0)) - 1, by = Math.floor(ey(y0)) - 1, bl = Math.ceil((x1 - x0) * k) + 3, bh = Math.ceil((y1 - y0) * k) + 3;
      ctx.drawImage(avant, bx, by, bl, bh, bx, by, bl, bh);
      ecran(i, titulaire[i], t);
      const q = titulaire[i];                                   // le post-it de sa tâche, collé au cadre de l'écran
      if (q && q.pi === "bureau") postit(POSTIT_BUREAU.places[i][0], POSTIT_BUREAU.places[i][1], POSTIT_BUREAU.c, q.piCouleur);
      else if (q && marqueMission(q)) insigneMission(i, marqueMission(q));      // (1.0.48) membre d'une mission d'équipe
    } }));
    liste.push({ y: CORBEILLE.y, f: poubelle });                // la poubelle, entre la fontaine et l'imprimante
    liste.push({ y: GAMELLES.y, f: gamelles });                 // les distributeurs du chat, à droite de l'imprimante
    for (const e of m.eclats) liste.push({ y: e.prof, f: () => etincelle(e, t) });
    SIEGES.forEach((s, i) => liste.push({ y: s.y, f: () => chaise(i) }));
    for (const p of m.persos.values()) {
      // profondeur : assis, juste devant sa chaise ; le chat sur un bureau ou en plein bond, juste devant le meuble
      const prof = p.chat ? (p.sur >= 0 ? BUREAUX[p.sur].boite[3] + 0.5 : p.vol ? Math.max(p.vol.y0, p.vol.y1) + 0.5 : p.y)
        : p.assise > 0.02 && !p.chemin && p.bureau >= 0 ? SIEGES[p.bureau].y - 1 : p.y;
      liste.push({ y: prof, f: () => perso(p, t) });
    }
    liste.push({ y: PANIER.y - 0.5, f: () => panier(t) });       // le panier du chat
    liste.push({ y: PORTE.y0, f: porteDessus });               // les battants : derrière quiconque est sur le seuil ou dehors
    liste.sort((u, v) => u.y - v.y);
    for (const d of liste) d.f();
    // le linteau de la porte vitrée passe devant quiconque est dans le passage (il marche dessous, pas dessus)
    for (const p of m.persos.values()) {
      if (p.alpha === 0 || p.y <= LINTEAU[1] || p.y > LINTEAU[3] + 150 || Math.abs(p.x - PORTE.axe) > 190) continue;
      const lx = Math.floor(ex(LINTEAU[0])), ly = Math.floor(ey(LINTEAU[1])), ll = Math.ceil((LINTEAU[2] - LINTEAU[0]) * k), lh = Math.ceil((LINTEAU[3] - LINTEAU[1]) * k);
      ctx.drawImage(fond, lx, ly, ll, lh, lx, ly, ll, lh);
      break;
    }
    // les boules de papier lancées vers la poubelle : un petit vol en cloche
    for (const j of m.jets) {
      const u = borne((t - j.t0) / j.d, 0, 1);
      boule(j.x0 + (j.x1 - j.x0) * u, j.y0 + (j.y1 - j.y0) * u - Math.sin(u * Math.PI) * 26, 5, j.c);
    }
    // confettis
    for (const c of m.confettis) {
      const u = t - c.t0;
      ctx.globalAlpha = borne((c.d - u) / 0.4, 0, 1);
      rect(ctx, c.x + c.vx * u, c.y + c.vy * u + 230 * u * u, c.l, Math.floor(u * 9) % 2 ? c.l : c.l * 0.55, c.c);
    }
    ctx.globalAlpha = 1;
    // la nuit : tout s'assombrit, puis les écrans allumés éclairent autour d'eux
    if (amb.mode !== "jour") {
      ctx.globalCompositeOperation = "multiply";
      ctx.fillStyle = amb.mode === "nuit" ? "#5f6db2" : amb.mode === "soir" ? "#f3cdb0" : "#e9dcd6";
      ctx.fillRect(X, Y, LW, LH);
      ctx.globalCompositeOperation = "source-over";
      if (amb.mode === "nuit") {
        BUREAUX.forEach((b, i) => {
          const p = titulaire[i];
          if (!p) return;
          const [x, y, l, h] = b.ecran, cx = ex(x + l / 2), cy = ey(y + h / 2);
          const ton = p.etat === "erreur" ? "255,90,90" : p.etat === "besoin_aide" ? "255,190,70" : p.etat === "termine" ? "90,230,140" : "140,180,255";
          ctx.globalCompositeOperation = "lighter";
          const g = ctx.createRadialGradient(cx, cy + 14 * k, 4 * k, cx, cy + 14 * k, 120 * k);
          g.addColorStop(0, `rgba(${ton},${p.etat === "en_attente" ? 0.10 : 0.26})`); g.addColorStop(1, `rgba(${ton},0)`);
          ctx.fillStyle = g; ctx.fillRect(cx - 130 * k, cy - 110 * k, 260 * k, 250 * k);
          ctx.globalCompositeOperation = "source-over";
          ecran(i, p, t);
        });
      }
    }
    // coins arrondis : on gomme quatre petits angles plutôt que de découper toute l'image en arrondi à chaque fois
    const rc = Math.round(12 * cam.dpr);
    ctx.globalCompositeOperation = "destination-out";
    ctx.fillStyle = "#000";
    for (const [cx, cy, sx, sy] of [[X, Y, 1, 1], [X + LW, Y, -1, 1], [X, Y + LH, 1, -1], [X + LW, Y + LH, -1, -1]]) {
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + sx * rc, cy); ctx.arcTo(cx, cy, cx, cy + sy * rc, rc); ctx.closePath(); ctx.fill();
    }
    ctx.globalCompositeOperation = "source-over";
    ctx.restore();
    noms();
    for (const p of m.persos.values()) bulle(p, t);              // les bulles en dernier : rien ne passe devant ce qui se dit
  }

  // ---- boucle
  function boucle(maintenant) {
    raf = 0;
    if (!actif || detruit) return;
    raf = requestAnimationFrame(boucle);
    if (!pret) { dernier = maintenant; return; }
    if (maintenant - derniereImage < (vif ? 30 : 78)) return;   // ~30 images/s en mouvement, ~12 au calme
    derniereImage = maintenant;
    const dt = Math.min(0.1, Math.max(0.001, (maintenant - dernier) / 1000));
    // Si la machine ne tient pas la cadence en mouvement (moins de ~17 images/s sur la durée), on dessine un cran
    // moins fin plutôt que de saccader : c'est à peine visible, et les agents continuent de marcher sans à-coups.
    if (vif && maintenant - dernier < 500) { lentes = Math.max(0, lentes + (maintenant - dernier > 58 ? 1 : -0.5)); if (lentes > 45 && finesse > 0.6) { finesse = Math.max(0.6, finesse - 0.2); lentes = 0; disposer(); } }
    dernier = maintenant;
    vif = avancer(dt);
    if (!vif) for (const p of monde.persos.values()) if (p.bulle && monde.t - p.bulle.t0 < 0.4) { vif = true; break; }
    dessiner();
  }
  function fixe() {                                             // sans animation : chacun à sa place, une image
    remettreEnPlace(true);
    for (const p of monde.persos.values()) if (p.equipe && (p.etat === "besoin_aide" || p.etat === "erreur") && !enMission(p)) { dire(p, p.etat === "erreur" ? "!" : "?", 1e7); p.bulle.t0 = monde.t - 1; }
    dessiner();
  }

  if (typeof document !== "undefined") document.fonts?.ready?.then(() => { etiquettes.clear(); phrases.clear(); }).catch(() => {});
  let observateur = null;
  if (typeof ResizeObserver === "function") {
    observateur = new ResizeObserver(() => { if (disposer() && pret && (!actif || sansMouvement())) dessiner(); });
    observateur.observe(hote);
  }
  chargerScene().then(() => {
    pret = true;
    if (detruit) return;
    disposer();
    if (sansMouvement()) fixe(); else if (!actif) dessiner();
  }).catch(() => {});

  return {
    maj(equipe, distants, reglages, contexte) {
      monde.reglages = reglages || {};
      monde.contexte = { tour: ["ok", "warn", "crit"].includes(contexte?.tour) ? contexte.tour : "" };
      // 1.0.48 — contexte.mission : la mission d'équipe (bloc agents.mission de l'état), nettoyée ; mal formée, ignorée
      monde.mission = lireMission(contexte?.mission, equipe);
      synchroniser(equipe, distants, actif && !sansMouvement());
      disposer();
      if (pret && sansMouvement()) fixe();
    },
    demarrer() {
      if (actif || detruit) return;
      if (sansMouvement()) { if (pret) fixe(); return; }
      const maintenant = performance.now();
      if (monde.vu && maintenant - monde.vu > 4000) remettreEnPlace();
      actif = true; dernier = maintenant; derniereImage = 0; vif = true;
      raf = requestAnimationFrame(boucle);
    },
    arreter() {
      if (actif) monde.vu = performance.now();
      actif = false;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
    },
    /** Redessine tout de suite (utile hors animation). */
    dessiner() { if (pret) dessiner(); },
    detruire() { this.arreter(); detruit = true; observateur?.disconnect(); },
    get actif() { return actif; },
  };
}

// ------------------------------------------------------------------------------------ aperçu (éditeur d'agent)
/** Petit aperçu d'un personnage qui marche sur place et tourne sur lui-même. maj({ sprite }) pour en changer. */
export function apercuPerso(hote) {
  const canvas = toileDe(hote);
  const ctx = canvas.getContext("2d");
  let sprite = 0, raf = 0, actif = false, t0 = 0, pret = false, derniere = 0;
  function dessiner(t) {
    const r = canvas.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
    const W = Math.max(8, Math.round((r.width || 128) * dpr)), Ht = Math.max(8, Math.round((r.height || 160) * dpr));
    if (canvas.width !== W) canvas.width = W;
    if (canvas.height !== Ht) canvas.height = Ht;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = SOL; ctx.fillRect(0, 0, W, Ht);
    const pas = Math.round(Ht / 5.2), trait = Math.max(1, Math.round(dpr));       // le carrelage du bureau
    ctx.fillStyle = "rgba(196,178,128,0.55)";
    for (let x = Math.round(W / 2) % pas; x < W; x += pas) ctx.fillRect(x, 0, trait, Ht);
    for (let y = Math.round(Ht * 0.9) % pas; y < Ht; y += pas) ctx.fillRect(0, y, W, trait);
    if (!pret) return;
    const e = Math.min(Ht * 0.74 / 150, W * 0.84 / 100);
    const fige = sansMouvement();
    const dir = fige ? "bas" : ["bas", "droite", "haut", "gauche"][Math.floor(t / 2.6) % 4];
    const ph = fige ? 1 : Math.floor(t * 7.2) % 4;
    const X = W / 2, Y = Ht * 0.86;
    ctx.fillStyle = "rgba(70,52,22,0.20)";
    ctx.beginPath(); ctx.ellipse(X, Y - 1.5 * e, 27 * e, 7 * e, 0, 0, 7); ctx.fill();
    ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = "high";
    tirer(ctx, sprite, IMAGE[dir] + (ph === 0 ? 1 : ph === 2 ? 2 : 0), X, Y, e, dir === "gauche", PL.ch, !fige && ph % 2 ? -Math.max(1, Math.round(2 * e)) : 0);
  }
  function boucle(maintenant) {
    raf = 0;
    if (!actif) return;
    raf = requestAnimationFrame(boucle);
    if (maintenant - derniere < 33) return;
    derniere = maintenant;
    dessiner((maintenant - t0) / 1000);
  }
  chargerPlanche().then(() => { pret = true; if (!actif) dessiner(0); }).catch(() => {});
  return {
    maj(p) { sprite = personnageDe(p, 0); if (!actif) dessiner(0); },
    demarrer() { if (actif) return; if (sansMouvement()) { dessiner(0); return; } actif = true; t0 = performance.now(); raf = requestAnimationFrame(boucle); },
    arreter() { actif = false; if (raf) cancelAnimationFrame(raf); raf = 0; },
  };
}

/**
 * Banc d'essai — pour les tests de régression (securite/regression/1.0.38-bureaux-scene.mjs) : accès à l'état du
 * monde, avance du temps à la main, remise à zéro. L'interface ne s'en sert pas.
 */
export const _banc = {
  monde, avancer, remettreEnPlace, G, tracer, PORTE_PATRON, BUREAUX, CHAT_BUREAU, PANIER, POSTIT, POSTIT_BUREAU, CORBEILLE, MENAGE, POUBELLE_MAX, PERSOS, GAMELLES, SALE, salir,
  GRAND, REUNION, SIEGES, boiteGrand, lireMission,
  vider() {
    Object.assign(monde, { t: 0, amorce: false, occupe: {}, postits: [], confettis: [], porte: 0, porteP: 0, bloque: null, contexte: { tour: "" }, impression: -99, glouglou: -99, vu: 0,
      commandes: [], poubelle: [], seuil: nouveauSeuil(), jets: [], eclats: [], menageApres: 0,
      eau: 1, croq: 1, repasApres: 25, saletes: [], salirApres: 45, portePris: 0, envieRepas: null, mission: null, grand: null, reunionVue: -1 });
    monde.persos.clear();
  },
};

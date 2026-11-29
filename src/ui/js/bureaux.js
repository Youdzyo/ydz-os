// YDZ — « Les Bureaux de Claude » : une scène pixel-art cosy-tech, dessinée entièrement en code
// (aucun asset externe, rien de ©), sur un seul <canvas> basse résolution agrandi avec
// image-rendering: pixelated. ~10 images/s, en pause quand la page n'est pas affichée.
//
// 1.0.29 — Refonte : bureaux CLOISONNÉS (box) au lieu d'une grande pièce ; les agents ont un CORPS
// (collision : ils ne se traversent plus) et FONT LA QUEUE à la machine à café ; petits ÉVÉNEMENTS
// pour le fun (réunion, café, confettis, le chat). L'art est dessiné en code mais pensé pour qu'un
// jeu de PNG puisse le remplacer plus tard. Les agents restent pilotés par les vraies données.
//
// Perf (Pi 5) : décor fixe pré-rendu une fois dans un canvas hors écran et recopié ; chaque image de
// personnage est pré-rendue une fois par apparence. prefers-reduced-motion : la scène se fige.

const LARGEUR = 384, HAUTEUR = 216;      // résolution logique (×5 = 1920×1080)
const CELL = 12;                          // grille de déplacement : 32×18 cellules
const COLS = LARGEUR / CELL, LIGNES = HAUTEUR / CELL;
const IPS = 10;                           // images par seconde

const sansMouvement = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

// ------------------------------------------------------------------- thèmes (jour/nuit + saison)
function theme(reglages) {
  const d = new Date();
  const h = d.getHours();
  const noel = d.getMonth() === 11;                       // décembre : thème de Noël
  const nuit = h >= 20 || h < 7;
  const aube = h >= 7 && h < 9, soir = h >= 18 && h < 20;
  // palette bois chaud + mur sombre la nuit (cosy-tech)
  let sol, bois2, mur, lumiere, ambiance;
  if (nuit) { sol = "#5a3d27"; bois2 = "#4a3120"; mur = "#15171f"; lumiere = "#6e4c30"; ambiance = "#0d1430"; }
  else if (aube || soir) { sol = "#67462e"; bois2 = "#553925"; mur = "#241f2c"; lumiere = "#7a5536"; ambiance = "#38263c"; }
  else { sol = "#6e4c30"; bois2 = "#5a3e28"; mur = "#2a2432"; lumiere = "#815939"; ambiance = "#00000000"; }
  return {
    nuit, noel, sol, bois2, mur, lumiere, ambiance,
    saison: noel ? "noel" : d.getMonth() >= 9 ? "automne" : d.getMonth() >= 5 ? "ete" : d.getMonth() >= 2 ? "printemps" : "hiver",
    forcer: reglages?.theme,
  };
}

// ------------------------------------------------------------------- disposition (box, couloirs…)
// 6 bureaux max en 2 colonnes × 3 rangées, séparés par des cloisons (murets) avec des couloirs.
function disposition(nbAgents) {
  const colX = [112, 212];
  const rowY = [66, 128, 188];
  const postes = [];
  for (let r = 0; r < 3; r++) for (let c = 0; c < 2; c++) postes.push({ x: colX[c], y: rowY[r] });
  const n = Math.max(1, Math.min(6, nbAgents));
  // cloisons de box : 3 courts séparateurs verticaux entre les 2 colonnes (3 passages),
  // + un petit dossier à côté de chaque bureau pour l'effet « box ». Volontairement aéré pour
  // que les agents circulent sans se coincer.
  const cloisons = [
    { x: 157, y: 54, l: 4, h: 24 },   // séparateur vertical, rangée 1
    { x: 157, y: 116, l: 4, h: 24 },  // séparateur vertical, rangée 2
    { x: 157, y: 176, l: 4, h: 24 },  // séparateur vertical, rangée 3
    { x: 92, y: 54, l: 18, h: 4 }, { x: 214, y: 54, l: 18, h: 4 },     // petits dossiers rangée 1
    { x: 92, y: 116, l: 18, h: 4 }, { x: 214, y: 116, l: 18, h: 4 },   // petits dossiers rangée 2
  ];
  return {
    postes: postes.slice(0, n),
    cloisons,
    mur: { tache: { x: 14, y: 8, l: 58, h: 26 }, fait: { x: 300, y: 8, l: 58, h: 26 } },
    serveur: { x: 6, y: 122, l: 26, h: 82 },
    cafe: { x: 8, y: 50 },
    directeur: { bureau: { x: 300, y: 118, l: 78, h: 74 }, poste: { x: 340, y: 150 }, sortie: { x: 298, y: 150 } },
    plantes: [{ x: 272, y: 50 }, { x: 44, y: 98 }, { x: 150, y: 198 }],
    fenetre: { x: 148, y: 5, l: 88, h: 31 },
    tapis: { x: 104, y: 118, l: 112, h: 80 },
    lampe: { x: 244, y: 60 },
  };
}

// Grille des obstacles pour A*.
function grilleObstacles(disp) {
  const bloque = new Set();
  const marque = (x, y, l, h) => {
    for (let cy = Math.floor(y / CELL); cy <= Math.floor((y + h) / CELL); cy++)
      for (let cx = Math.floor(x / CELL); cx <= Math.floor((x + l) / CELL); cx++)
        bloque.add(cy * COLS + cx);
  };
  marque(0, 0, LARGEUR, 44);                               // mur du fond
  marque(disp.serveur.x, disp.serveur.y, disp.serveur.l, disp.serveur.h);
  for (const c of disp.cloisons) marque(c.x, c.y, c.l, c.h);
  // Les bureaux et le bureau vitré du directeur ne bloquent PAS le pathfinding : sinon l'agent
  // assis à son poste (ou le directeur dans son bureau) se retrouve emmuré et A* ne trouve aucun
  // chemin. Ce sont des éléments visuels ; la collision entre corps évite les chevauchements.
  return bloque;
}

// ------------------------------------------------------------------- A* (chemins précalculés)
function astar(bloque, depart, but) {
  const cle = (c) => c.y * COLS + c.x;
  const marchable = (x, y) => x >= 0 && y >= 4 && x < COLS && y < LIGNES && !bloque.has(y * COLS + x);
  if (!marchable(but.x, but.y)) {                          // but dans un obstacle : viser la case libre la plus proche
    let best = null, bd = 1e9;
    for (let y = 4; y < LIGNES; y++) for (let x = 0; x < COLS; x++) {
      if (!marchable(x, y)) continue;
      const d = Math.abs(x - but.x) + Math.abs(y - but.y);
      if (d < bd) { bd = d; best = { x, y }; }
    }
    but = best || depart;
  }
  const ouvert = [{ ...depart, g: 0, f: 0, p: null }];
  const vus = new Map();
  while (ouvert.length) {
    ouvert.sort((a, b) => a.f - b.f);
    const n = ouvert.shift();
    if (n.x === but.x && n.y === but.y) {
      const ch = []; let c = n; while (c) { ch.unshift({ x: c.x * CELL + CELL / 2, y: c.y * CELL + CELL / 2 }); c = c.p; }
      return ch;
    }
    if (vus.has(cle(n)) && vus.get(cle(n)) <= n.g) continue;
    vus.set(cle(n), n.g);
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const nx = n.x + dx, ny = n.y + dy;
      if (!marchable(nx, ny)) continue;
      const g = n.g + 1, h = Math.abs(nx - but.x) + Math.abs(ny - but.y);
      ouvert.push({ x: nx, y: ny, g, f: g + h, p: n });
    }
  }
  return [{ x: depart.x * CELL + CELL / 2, y: depart.y * CELL + CELL / 2 }];
}

const enCase = (px) => ({ x: Math.max(0, Math.min(COLS - 1, Math.floor(px.x / CELL))), y: Math.max(4, Math.min(LIGNES - 1, Math.floor(px.y / CELL))) });

// ------------------------------------------------------------------- personnages (calques + palette, cachés)
function spriteCanvas(l, h) {
  const c = document.createElement("canvas"); c.width = l; c.height = h;
  return c;
}
const L_PERSO = 14, H_PERSO = 20;

function dessinerPerso(ctx, perso, pose, pas) {
  const peau = perso?.peau || "#E8B98A", cheveux = perso?.cheveux || "#5A3A22";
  const vet = perso?.vetements || "#5AA9E6", acc = perso?.accessoire || "aucun";
  const px = (x, y, w, h, col) => { ctx.fillStyle = col; ctx.fillRect(x, y, w, h); };
  const cx = 4;
  px(cx + 1, 16, 2, 4, "#2b2f3b"); px(cx + 5, 16, 2, 4, "#2b2f3b");
  if (pose === "cote") { px(cx + 3, 16 + (pas ? 1 : 0), 2, 4 - (pas ? 1 : 0), "#2b2f3b"); }
  px(cx, 10, 8, 7, vet);
  if (pose === "assis") { px(cx - 1, 11, 2, 3 + (pas ? 1 : 0), vet); px(cx + 7, 11, 2, 3 + (pas ? 0 : 1), vet); }
  else { px(cx - 1, 11, 2, 4, vet); px(cx + 7, 11, 2, 4, vet); }
  px(cx + 1, 3, 6, 7, peau);
  px(cx + 1, 2, 6, 3, cheveux); if (pose !== "haut") px(cx + 1, 3, 1, 3, cheveux), px(cx + 6, 3, 1, 3, cheveux);
  if (pose === "bas" || pose === "assis") { px(cx + 2, 6, 1, 1, "#20222e"); px(cx + 5, 6, 1, 1, "#20222e"); }
  else if (pose === "cote") px(cx + 5, 6, 1, 1, "#20222e");
  if (acc === "lunettes" && (pose === "bas" || pose === "assis")) { px(cx + 1, 6, 2, 1, "#101018"); px(cx + 4, 6, 2, 1, "#101018"); px(cx + 3, 6, 1, 1, "#101018"); }
  if (acc === "casquette") { px(cx, 2, 8, 2, vet); px(cx + 5, 3, 4, 1, vet); }
  if (acc === "casque") { px(cx, 4, 1, 3, "#20222e"); px(cx + 7, 4, 1, 3, "#20222e"); px(cx + 1, 1, 6, 1, "#20222e"); }
}

const POSES = ["bas", "haut", "cote", "cote1", "assis", "assis1"];
function construireSprites(perso) {
  const out = {};
  for (const p of POSES) {
    const c = spriteCanvas(L_PERSO, H_PERSO), x = c.getContext("2d");
    const base = p.replace("1", "");
    dessinerPerso(x, perso, base, p.endsWith("1") ? 1 : 0);
    out[p] = c;
  }
  return out;
}

// Aperçu en direct d'un seul personnage (éditeur de personnalisation dans l'app).
export function apercuPerso(canvas) {
  const ctx = canvas.getContext("2d"); ctx.imageSmoothingEnabled = false;
  const L = 32, H = 40; canvas.width = L; canvas.height = H;
  let sprites = null, sig = "", t = 0, timer = null;
  function img() {
    if (!timer) return;
    t++;
    ctx.clearRect(0, 0, L, H);
    ctx.fillStyle = "#2a2d3a"; ctx.fillRect(0, 0, L, H);
    ctx.fillStyle = "#1d6b4f"; for (let k = 0; k < 4; k++) ctx.fillRect(6, 26 + ((Math.floor(t / 6) + k) % 7) - 2, 3 + (k * 2) % 9, 1);
    if (sprites) { const pose = Math.floor(t / 8) % 2 ? "assis1" : "assis"; ctx.drawImage(sprites[pose], (L - L_PERSO) / 2, H - H_PERSO - 2); }
    timer = requestAnimationFrame(img);
  }
  return {
    maj(perso) { const s = JSON.stringify(perso); if (s !== sig) { sprites = construireSprites(perso); sig = s; } },
    demarrer() { if (!timer) timer = requestAnimationFrame(img); },
    arreter() { if (timer) { cancelAnimationFrame(timer); timer = null; } },
  };
}

// ------------------------------------------------------------------- un agent animé (avec un corps)
class Pion {
  constructor(id, directeur = false) {
    this.id = id; this.directeur = directeur;
    this.pos = { x: directeur ? 340 : 112, y: directeur ? 150 : 66 };
    this.chemin = null; this.etape = 0; this.pose = "bas"; this.pas = 0;
    this.action = "idle";            // idle | versMur | versFait | versPoste | versCafe | boit | reunion | tape
    this.bulle = null; this.carte = false; this.minuteur = 0; this.sprites = null;
    this.apparence = ""; this.ecran = 0; this.r = 5;        // r = rayon du corps (collision)
    this.coince = 0; this.attente = 0; this.but = null;     // anti-blocage : cession de passage
    this.cafeCd = 60 + (Math.random() * 300 | 0);           // délai avant la (première) pause café
  }
  majApparence(perso) {
    const sig = JSON.stringify(perso || {}) + (this.directeur ? "D" : "");
    if (sig !== this.apparence) { this.sprites = construireSprites(this.directeur ? { peau: "#F0D0B0", cheveux: "#3a3a44", vetements: "#2b2f3b", accessoire: "lunettes" } : perso); this.apparence = sig; }
  }
  versPixel(cible, bloque) { this.but = { x: cible.x, y: cible.y }; this.chemin = astar(bloque, enCase(this.pos), enCase(cible)); this.etape = 1; }
  avancer(v = 2.0) {
    if (!this.chemin || this.etape >= this.chemin.length) { this.chemin = null; return true; }
    const c = this.chemin[this.etape];
    const dx = c.x - this.pos.x, dy = c.y - this.pos.y, d = Math.hypot(dx, dy);
    if (d <= v) { this.pos.x = c.x; this.pos.y = c.y; this.etape++; }
    else { this.pos.x += (dx / d) * v; this.pos.y += (dy / d) * v; }
    this.pose = Math.abs(dx) > Math.abs(dy) ? "cote" : dy < 0 ? "haut" : "bas";
    return this.etape >= this.chemin.length;
  }
}

// ------------------------------------------------------------------- la scène
export function creerScene(canvas) {
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  const fond = spriteCanvas(LARGEUR, HAUTEUR);
  const fctx = fond.getContext("2d");
  let disp = disposition(3), bloque = grilleObstacles(disp), thm = null, fondSig = "";
  const pions = new Map();          // id -> Pion
  let directeur = new Pion("__dir__", true);
  directeur.majApparence();   // le directeur (Claude) : apparence fixe, pour qu'il soit bien dessiné
  let flocons = [], confettis = [], fileCafe = [], chat = null, reunion = null;
  let derniereData = { equipe: [], distants: [], reglages: {} };

  // --- décor fixe (recalculé seulement si le thème ou la disposition changent) ---
  function dessinerFond() {
    const t = thm;
    // sol bois chaud + lames
    fctx.fillStyle = t.sol; fctx.fillRect(0, 0, LARGEUR, HAUTEUR);
    for (let y = 44; y < HAUTEUR; y += 1) {
      if (y % 12 === 0) { fctx.fillStyle = t.bois2; fctx.fillRect(0, y, LARGEUR, 1); }
    }
    for (let y = 44; y < HAUTEUR; y += 12) for (let x = ((y / 12) % 2) * 24; x < LARGEUR; x += 48) { fctx.fillStyle = t.bois2; fctx.fillRect(x, y, 1, 12); }
    // tapis central (coin arrondi simulé)
    const r = disp.tapis;
    fctx.fillStyle = "#7a3b2e"; fctx.fillRect(r.x + 3, r.y, r.l - 6, r.h); fctx.fillRect(r.x, r.y + 3, r.l, r.h - 6);
    fctx.fillStyle = "#8c4635"; fctx.fillRect(r.x + 6, r.y + 4, r.l - 12, r.h - 8);
    fctx.fillStyle = "#a9553f"; fctx.fillRect(r.x + 10, r.y + 7, r.l - 20, r.h - 14);
    // losange au centre du tapis
    const mx = r.x + r.l / 2, my = r.y + r.h / 2;
    fctx.fillStyle = "#c9a06a";
    for (let i = -8; i <= 8; i++) { const w = 8 - Math.abs(i); fctx.fillRect(mx - w, my + i, w * 2, 1); }
    // mur du fond
    fctx.fillStyle = t.mur; fctx.fillRect(0, 0, LARGEUR, 44);
    fctx.fillStyle = "#00000030"; fctx.fillRect(0, 42, LARGEUR, 2);
    // fenêtre (ciel de nuit / jour) + rebord
    const f = disp.fenetre;
    fctx.fillStyle = "#2a2d3a"; fctx.fillRect(f.x - 3, f.y - 2, f.l + 6, f.h + 5);          // cadre
    const grd = fctx.createLinearGradient(0, f.y, 0, f.y + f.h);
    if (t.nuit) { grd.addColorStop(0, "#0b1228"); grd.addColorStop(1, "#16254a"); }
    else { grd.addColorStop(0, "#7fb6e8"); grd.addColorStop(1, "#bfe0f2"); }
    fctx.fillStyle = grd; fctx.fillRect(f.x, f.y, f.l, f.h);
    if (t.nuit) {
      // étoiles + lune
      fctx.fillStyle = "#cfe0ff";
      const etoiles = [[8, 6], [20, 12], [30, 5], [16, 20], [52, 8], [60, 18], [70, 11], [44, 22], [12, 15]];
      for (const [ex, ey] of etoiles) fctx.fillRect(f.x + ex, f.y + ey, 1, 1);
      fctx.fillStyle = "#e8e6d8"; fctx.fillRect(f.x + 64, f.y + 6, 8, 8); fctx.fillRect(f.x + 63, f.y + 7, 10, 6); fctx.fillRect(f.x + 64, f.y + 5, 8, 10);
      fctx.fillStyle = "#cdcab8"; fctx.fillRect(f.x + 66, f.y + 7, 2, 2); fctx.fillRect(f.x + 69, f.y + 10, 1, 1);
    } else {
      fctx.fillStyle = "#ffffffaa"; fctx.fillRect(f.x + 10, f.y + 8, 14, 4); fctx.fillRect(f.x + 40, f.y + 16, 18, 4);
    }
    // croisillons de la fenêtre
    fctx.fillStyle = "#2a2d3a"; fctx.fillRect(f.x + f.l / 2 - 1, f.y, 2, f.h); fctx.fillRect(f.x, f.y + f.h / 2 - 1, f.l, 2);
    // étagère + livres colorés sous la fenêtre
    fctx.fillStyle = "#4a3422"; fctx.fillRect(f.x - 2, f.y + f.h + 2, f.l + 4, 3);
    const livres = ["#c0564e", "#d9a441", "#5a9e6a", "#4f8fd0", "#b07bd0", "#d98a4a", "#6fb0a0"];
    for (let i = 0; i < 16; i++) { fctx.fillStyle = livres[i % livres.length]; const bx = f.x + 2 + i * 5, bh = 8 + (i * 3) % 5; fctx.fillRect(bx, f.y + f.h - bh + 1, 4, bh); }
    // tableaux « Tâches » et « Fait »
    const cadre = (b, col) => { fctx.fillStyle = "#4a3a2a"; fctx.fillRect(b.x - 2, b.y - 2, b.l + 4, b.h + 4); fctx.fillStyle = col; fctx.fillRect(b.x, b.y, b.l, b.h); };
    cadre(disp.mur.tache, "#caa36b"); cadre(disp.mur.fait, "#8fae7a");
    // horloge
    fctx.fillStyle = "#e8e2d4"; fctx.fillRect(282, 10, 12, 12); fctx.fillStyle = "#2a2d3a"; fctx.fillRect(287, 12, 1, 5); fctx.fillRect(288, 15, 3, 1);
    // cloisons (murets) avec relief
    for (const c of disp.cloisons) {
      fctx.fillStyle = "#39414f"; fctx.fillRect(c.x, c.y, c.l, c.h);
      fctx.fillStyle = "#4c5767"; if (c.l > c.h) fctx.fillRect(c.x, c.y, c.l, 1); else fctx.fillRect(c.x, c.y, 1, c.h);
      fctx.fillStyle = "#23293480"; if (c.l > c.h) fctx.fillRect(c.x, c.y + c.h - 1, c.l, 1); else fctx.fillRect(c.x + c.l - 1, c.y, 1, c.h);
    }
    // bureaux + écrans
    for (const p of disp.postes) {
      fctx.fillStyle = "#6b4f34"; fctx.fillRect(p.x - 11, p.y - 2, 30, 9);
      fctx.fillStyle = "#3a2d1e"; fctx.fillRect(p.x - 11, p.y + 6, 30, 2);
      fctx.fillStyle = "#101219"; fctx.fillRect(p.x, p.y - 13, 16, 11);        // écran
      fctx.fillStyle = "#2a2d3a"; fctx.fillRect(p.x + 7, p.y - 2, 2, 2);       // pied
      fctx.fillStyle = "#15171f"; fctx.fillRect(p.x + 1, p.y - 12, 14, 9);     // dalle
    }
    // salle serveur (la tour)
    const s = disp.serveur;
    fctx.fillStyle = "#c8732e"; fctx.fillRect(s.x - 1, s.y - 4, s.l + 2, 3);    // bandeau orange
    fctx.fillStyle = "#14161e"; fctx.fillRect(s.x, s.y, s.l, s.h);
    fctx.fillStyle = "#0c0d13"; for (let y = s.y + 4; y < s.y + s.h - 4; y += 13) fctx.fillRect(s.x + 3, y, s.l - 6, 10);
    // machine à café
    const cf = disp.cafe;
    fctx.fillStyle = "#2a2d3a"; fctx.fillRect(cf.x, cf.y, 14, 18);
    fctx.fillStyle = "#15171f"; fctx.fillRect(cf.x + 2, cf.y + 4, 10, 6);
    fctx.fillStyle = "#6b4f34"; fctx.fillRect(cf.x + 4, cf.y + 12, 6, 3);
    fctx.fillStyle = "#c8732e"; fctx.fillRect(cf.x + 1, cf.y + 1, 12, 1);
    // bureau en verre du directeur (= Claude)
    const db = disp.directeur.bureau;
    fctx.fillStyle = t.nuit ? "#1c2740" : "#aee0e8"; fctx.globalAlpha = 0.3; fctx.fillRect(db.x, db.y, db.l, db.h); fctx.globalAlpha = 1;
    fctx.strokeStyle = "#8fd3dd"; fctx.lineWidth = 1; fctx.strokeRect(db.x + 0.5, db.y + 0.5, db.l - 1, db.h - 1);
    fctx.fillStyle = "#6b4f34"; fctx.fillRect(disp.directeur.poste.x - 12, disp.directeur.poste.y - 2, 24, 8);
    fctx.fillStyle = "#101219"; fctx.fillRect(disp.directeur.poste.x - 4, disp.directeur.poste.y - 13, 14, 10);
    // plaque
    fctx.fillStyle = "#c8732e"; fctx.fillRect(db.x + 6, db.y + 3, 22, 3);
    // plantes
    for (const pl of disp.plantes) {
      fctx.fillStyle = "#7a5a3a"; fctx.fillRect(pl.x, pl.y + 8, 7, 5);
      fctx.fillStyle = t.noel ? "#3a8f4a" : "#4f9e5a"; fctx.fillRect(pl.x - 1, pl.y, 9, 9);
      fctx.fillStyle = "#3f8049"; fctx.fillRect(pl.x + 1, pl.y + 1, 2, 3); fctx.fillRect(pl.x + 5, pl.y + 2, 2, 3);
      if (t.noel) { fctx.fillStyle = "#e5484d"; fctx.fillRect(pl.x + 1, pl.y + 2, 1, 1); fctx.fillStyle = "#e8c33d"; fctx.fillRect(pl.x + 5, pl.y + 4, 1, 1); }
    }
  }

  function majFond() {
    const sig = `${thm.sol}|${thm.saison}|${disp.postes.length}|${thm.nuit}`;
    if (sig !== fondSig) { dessinerFond(); fondSig = sig; }
  }

  // --- état des agents -> comportement des pions ---
  function majAgents(equipe, distants) {
    const vus = new Set();
    equipe.forEach((a, i) => {
      vus.add(a.id);
      let p = pions.get(a.id);
      if (!p) { p = new Pion(a.id); p.poste = disp.postes[i % disp.postes.length]; p.pos = { ...(p.poste || { x: 112, y: 66 }) }; pions.set(a.id, p); }
      p.poste = disp.postes[i % disp.postes.length] || p.poste;
      p.majApparence(a.perso);
      p.couleur = a.couleur; p.nom = a.nom;
      reagir(p, a.run || {});
    });
    distants.forEach((a, i) => {
      const id = "d:" + a.nom;
      vus.add(id);
      let p = pions.get(id);
      if (!p) { p = new Pion(id); p.distant = true; p.poste = disp.postes[(equipe.length + i) % disp.postes.length]; p.pos = { x: 298, y: 150 }; pions.set(id, p); }
      p.majApparence({ peau: "#F0D0B0", cheveux: "#43384f", vetements: a.couleur || "#B57BE0", accessoire: "casque" });
      p.couleur = a.couleur; p.nom = a.nom; p.distant = true;
      reagirDistant(p, a);
    });
    for (const id of [...pions.keys()]) if (!vus.has(id)) { pions.delete(id); fileCafe = fileCafe.filter((x) => x !== id); }
  }

  function reagir(p, run) {
    const e = run.etat || "en_attente";
    if (e !== p.dernierEtat) {
      p.dernierEtat = e;
      fileCafe = fileCafe.filter((x) => x !== p.id);   // tout changement d'état sort l'agent de la file café (sinon il la bloque)
      if (e === "travaille") { p.action = "versMur"; p.versPixel({ x: disp.mur.tache.x + 30, y: 40 }, bloque); p.bulle = "…"; }
      else if (e === "termine") { p.action = "versFait"; p.carte = true; p.versPixel({ x: disp.mur.fait.x + 30, y: 40 }, bloque); p.bulle = "✓"; lancerConfettis(p); }
      else if (e === "besoin_aide") { p.bulle = "?"; p.action = "tape"; }
      else if (e === "erreur") { p.bulle = "!"; p.action = "tape"; }
      else { p.bulle = null; p.carte = false; if (atPoste(p)) p.action = "idle"; else { p.action = "retour"; p.versPixel(p.poste, bloque); } }
    }
    p.progression = run.progression || 0;
  }
  function reagirDistant(p, a) {
    if (!p.poste) return;
    if (a.termine) { p.bulle = "✓"; p.action = "idle"; }
    else { p.bulle = "…"; if (p.action === "idle") { p.action = "versPoste"; p.versPixel(p.poste, bloque); } }
  }

  // --- café : vraie file d'attente (les agents se mettent en file sous la machine) ---
  function slotCafe(i) { return { x: disp.cafe.x + 10, y: disp.cafe.y + 26 + i * 14 }; }
  const atPoste = (p) => p.poste && dist(p.pos, p.poste) < 5 && !p.chemin;
  function gererCafe() {
    // purge de sécurité : on retire de la file tout pion disparu ou qui n'est plus en train d'y aller / de boire
    fileCafe = fileCafe.filter((id) => { const p = pions.get(id); return p && (p.action === "versCafe" || p.action === "boit"); });
    // un agent oisif rejoint parfois la file
    if (tic % 85 === 0 && fileCafe.length < 4) {
      const libre = [...pions.values()].find((p) => !p.distant && p.action === "idle" && p.cafeCd <= 0 && !fileCafe.includes(p.id) && atPoste(p));
      if (libre && Math.random() < 0.5) { fileCafe.push(libre.id); libre.action = "versCafe"; libre.bulle = "☕"; libre.versPixel(slotCafe(fileCafe.length - 1), bloque); }
    }
    fileCafe.forEach((id, i) => {
      const p = pions.get(id); if (!p) return;
      const slot = slotCafe(i);
      if (p.action === "versCafe") {
        const d = dist(p.pos, slot);
        if (!p.chemin && p.attente <= 0 && d > 14) p.versPixel(slot, bloque);         // re-cible seulement si vraiment loin (évite la gigue de collision) et pas en cession de passage
        if (i === 0 && d < 15) { p.action = "boit"; p.minuteur = 45; p.pose = "bas"; p.chemin = null; } // le 1er boit dès qu'il est proche ; on coupe le chemin pour qu'il ne reparte pas
      } else if (p.action === "boit") {
        p.pose = "bas";
        if (--p.minuteur <= 0) { p.action = "retour"; p.bulle = "☕"; p.carte = false; p.cafeCd = 600 + (Math.random() * 600 | 0); p.versPixel(p.poste, bloque); fileCafe = fileCafe.filter((x) => x !== id); } // délai avant de pouvoir reprendre un café
      }
    });
  }

  function lancerConfettis(p) {
    if (!timer || sansMouvement()) return;   // sans boucle d'animation, rien ne purgerait les confettis : on n'en lance pas
    for (let k = 0; k < 16; k++) confettis.push({ x: p.pos.x, y: p.pos.y - 14, vx: (Math.random() - 0.5) * 2.2, vy: -Math.random() * 2.2 - 0.5, c: ["#E5484D", "#E8A33D", "#7FBF8E", "#5AA9E6", "#B57BE0"][k % 5], vie: 28 });
    if (confettis.length > 160) confettis.splice(0, confettis.length - 160);   // plafond de sécurité
  }
  function majConfettis() {
    for (const c of confettis) { c.x += c.vx; c.y += c.vy; c.vy += 0.16; c.vie--; }
    confettis = confettis.filter((c) => c.vie > 0 && c.y < HAUTEUR);
  }

  // --- le chat (mascotte) : se balade, s'assoit parfois ---
  function majChat() {
    if (!chat) { if (tic % 300 === 0 && Math.random() < 0.6) chat = { x: 40, y: 150, cible: null, repos: 0, pas: 0 }; return; }
    if (chat.repos > 0) { chat.repos--; if (chat.repos === 0) chat.cible = null; return; }
    if (!chat.cible || dist(chat, chat.cible) < 2) {
      if (Math.random() < 0.4) { chat.repos = 60 + (Math.random() * 120 | 0); return; }
      chat.cible = { x: 30 + Math.random() * (LARGEUR - 60), y: 70 + Math.random() * (HAUTEUR - 90) };
      if (Math.random() < 0.15) { chat = null; return; }                              // il sort de scène
    }
    const dx = chat.cible.x - chat.x, dy = chat.cible.y - chat.y, d = Math.hypot(dx, dy) || 1;
    chat.x += (dx / d) * 1.1; chat.y += (dy / d) * 1.1; if (tic % 4 === 0) chat.pas ^= 1;
  }
  function dessinerChat() {
    if (!chat) return;
    const x = Math.round(chat.x), y = Math.round(chat.y);
    ctx.fillStyle = "#00000040"; ctx.fillRect(x - 3, y + 2, 8, 2);
    ctx.fillStyle = "#3a3330";
    ctx.fillRect(x - 3, y - 2, 7, 4); ctx.fillRect(x + 3, y - 4, 3, 3);       // corps + tête
    ctx.fillRect(x - 4, y - 4, 1, 2); ctx.fillRect(x - 3, y - 4, 1, 1);        // queue
    ctx.fillRect(x + 3, y - 5, 1, 1); ctx.fillRect(x + 5, y - 5, 1, 1);        // oreilles
    ctx.fillStyle = "#8fd36a"; ctx.fillRect(x + 4, y - 3, 1, 1);               // œil
    if (chat.repos === 0) { ctx.fillStyle = "#3a3330"; ctx.fillRect(x - 2, y + 2, 1, 1 + (chat.pas ? 1 : 0)); ctx.fillRect(x + 2, y + 2, 1, 2 - (chat.pas ? 1 : 0)); }
  }

  // --- réunion : de temps en temps, les oisifs se regroupent sur le tapis ---
  function gererReunion() {
    if (!reunion) {
      if (tic % 520 === 0 && Math.random() < 0.5) {
        const oisifs = [...pions.values()].filter((p) => !p.distant && p.action === "idle" && atPoste(p));
        if (oisifs.length >= 2) {
          reunion = { minuteur: 150, membres: oisifs.slice(0, 5).map((p) => p.id) };
          const cx = disp.tapis.x + disp.tapis.l / 2, cy = disp.tapis.y + disp.tapis.h / 2;
          reunion.membres.forEach((id, i, arr) => {
            const p = pions.get(id); if (!p) return;
            const ang = (i / arr.length) * Math.PI * 2;
            p.action = "reunion"; p.bulle = null; p.versPixel({ x: cx + Math.cos(ang) * 26, y: cy + Math.sin(ang) * 16 }, bloque);
          });
        }
      }
      return;
    }
    reunion.minuteur--;
    for (const id of reunion.membres) { const p = pions.get(id); if (p && !p.chemin && p.action === "reunion") p.pose = "bas"; }
    if (reunion.minuteur <= 0) {
      for (const id of reunion.membres) { const p = pions.get(id); if (p && p.action === "reunion") { p.action = "retour"; p.versPixel(p.poste, bloque); } }
      reunion = null;
    }
  }

  // --- collision : les corps ne se traversent pas ---
  function resoudreCollisions() {
    const liste = [...pions.values(), directeur];
    for (let i = 0; i < liste.length; i++) for (let j = i + 1; j < liste.length; j++) {
      const a = liste[i], b = liste[j];
      const dx = b.pos.x - a.pos.x, dy = b.pos.y - a.pos.y;
      const d = Math.hypot(dx, dy) || 0.001, min = a.r + b.r;
      if (d < min) {
        const ux = dx / d, uy = dy / d, chev = min - d;
        const aFixe = (a.pose === "assis" && !a.chemin), bFixe = (b.pose === "assis" && !b.chemin);
        if (aFixe && !bFixe) { b.pos.x += ux * chev; b.pos.y += uy * chev; }
        else if (bFixe && !aFixe) { a.pos.x -= ux * chev; a.pos.y -= uy * chev; }
        else if (!aFixe && !bFixe) { a.pos.x -= ux * chev / 2; a.pos.y -= uy * chev / 2; b.pos.x += ux * chev / 2; b.pos.y += uy * chev / 2; }
      }
    }
    for (const p of liste) { p.pos.x = Math.max(8, Math.min(LARGEUR - 8, p.pos.x)); p.pos.y = Math.max(46, Math.min(HAUTEUR - 6, p.pos.y)); }
  }

  // --- une image ---
  let tic = 0;
  function pas() {
    tic++;
    const bougeOk = !sansMouvement();
    const bloqueAgent = [...pions.values()].find((p) => !p.distant && (p.bulle === "?" || p.bulle === "!"));
    gererDirecteur(bloqueAgent, bougeOk);
    for (const p of pions.values()) {
      if (!bougeOk) { p.pas = 0; continue; }
      if (p.cafeCd > 0) p.cafeCd--;
      if (p.attente > 0) { p.attente--; p.pose = "bas"; if (p.attente === 0 && p.but) p.versPixel(p.but, bloque); continue; }
      if (p.chemin) {
        const ax = p.pos.x, ay = p.pos.y;
        const fini = p.avancer();
        if (fini) { terminerDeplacement(p); p.coince = 0; }
        else if (Math.hypot(p.pos.x - ax, p.pos.y - ay) < 0.5) { if (++p.coince > 12) { p.coince = 0; p.attente = 5 + (Math.random() * 10 | 0); p.chemin = null; } } // coincé : il cède le passage un instant
        else p.coince = 0;
        if (tic % 3 === 0) p.pas ^= 1;
      } else if (p.action === "tape" || p.action === "idle" && atPoste(p)) {
        p.pose = "assis"; if (tic % 4 === 0) { p.pas ^= 1; p.ecran = (p.ecran + 1) % 6; }
      } else if (p.action === "reunion" || p.action === "boit") {
        p.pose = "bas";
      }
    }
    if (bougeOk) { gererCafe(); gererReunion(); majChat(); resoudreCollisions(); }
    majConfettis();
    if (thm.noel && bougeOk) majFlocons();
    dessiner();
  }

  function terminerDeplacement(p) {
    if (p.action === "versMur") { p.carte = true; p.action = "versPoste"; p.versPixel(p.poste, bloque); }
    else if (p.action === "versPoste") { p.action = "tape"; }
    else if (p.action === "versFait") { p.carte = false; p.action = "versPoste"; p.versPixel(p.poste, bloque); }
    else if (p.action === "retour") { p.action = "idle"; p.bulle = null; }
    else if (p.action === "reunion") { /* reste sur place */ }
    else if (p.action === "versCafe" || p.action === "boit") { /* géré par gererCafe */ }
    else if (p.action === "idle") { /* un oisif qui finit un petit déplacement reste oisif (pas "tape") */ }
    else p.action = "tape";
  }

  function gererDirecteur(cible, bougeOk) {
    const d = directeur;
    if (!bougeOk) return;
    if (cible && d.etat !== "versAgent" && d.etat !== "parle") {
      d.etat = "versAgent"; d.cible = cible;
      d.versPixel({ x: cible.pos.x - 14, y: cible.pos.y }, bloque);
    }
    if (d.chemin) { if (d.avancer()) { if (d.etat === "versAgent") { d.etat = "parle"; d.minuteur = 40; } else if (d.etat === "retour") { d.etat = "idle"; d.pose = "assis"; } } if (tic % 3 === 0) d.pas ^= 1; return; }
    if (d.etat === "parle") { d.pose = "cote"; if (--d.minuteur <= 0 || !cible) { d.etat = "retour"; d.versPixel(disp.directeur.poste, bloque); } }
    else if (d.etat === "idle" || !d.etat) { d.pose = "assis"; }
  }

  function majFlocons() {
    if (flocons.length < 40 && tic % 2 === 0) flocons.push({ x: Math.random() * LARGEUR, y: -2, v: 0.3 + Math.random() * 0.5 });
    for (const f of flocons) { f.y += f.v; f.x += Math.sin(f.y / 18) * 0.3; }
    flocons = flocons.filter((f) => f.y < HAUTEUR);
  }

  // --- dessin d'une image ---
  function dessiner() {
    if (!thm) return;   // garde-fou : rien à dessiner tant qu'un maj() n'a pas fixé le thème
    ctx.drawImage(fond, 0, 0);
    // cartes sur les tableaux
    const enCours = derniereData.equipe.filter((a) => a.run && a.run.etat && a.run.etat !== "en_attente" && a.run.etat !== "termine");
    const faits = derniereData.equipe.filter((a) => a.run && a.run.etat === "termine");
    enCours.forEach((a, i) => carteMur(disp.mur.tache, i, a.couleur));
    faits.forEach((a, i) => carteMur(disp.mur.fait, i, a.couleur));
    // LEDs du serveur
    const s = disp.serveur;
    for (let y = s.y + 4, k = 0; y < s.y + s.h - 4; y += 13, k++) {
      ctx.fillStyle = (tic + k * 3) % 7 < 4 ? "#7FBF8E" : "#2a4a34"; ctx.fillRect(s.x + s.l - 6, y + 3, 2, 2);
      ctx.fillStyle = (tic + k) % 11 < 3 ? "#E8A33D" : "#3a3020"; ctx.fillRect(s.x + s.l - 10, y + 3, 2, 2);
    }
    // lueur chaude de la lampe
    const lp = disp.lampe;
    const g = ctx.createRadialGradient(lp.x, lp.y, 2, lp.x, lp.y, 46);
    g.addColorStop(0, "#ffd98a55"); g.addColorStop(1, "#ffd98a00");
    ctx.fillStyle = g; ctx.fillRect(lp.x - 46, lp.y - 46, 92, 92);
    ctx.fillStyle = "#3a2d1e"; ctx.fillRect(lp.x - 1, lp.y, 2, 10);
    ctx.fillStyle = "#f0c27a"; ctx.fillRect(lp.x - 4, lp.y - 5, 8, 5);
    // le chat (sous les pions pour la profondeur si plus haut)
    dessinerChat();
    // pions (triés par y : profondeur)
    const tous = [...pions.values(), directeur].sort((a, b) => a.pos.y - b.pos.y);
    for (const p of tous) dessinerPion(p);
    // confettis
    for (const c of confettis) { ctx.fillStyle = c.c; ctx.fillRect(c.x | 0, c.y | 0, 2, 2); }
    // flocons de Noël
    if (thm.noel) { ctx.fillStyle = "#eef3ff"; for (const f of flocons) ctx.fillRect(f.x | 0, f.y | 0, 1, 1); }
    // teinte d'ambiance (nuit)
    if (thm.nuit) { ctx.fillStyle = thm.ambiance; ctx.globalAlpha = 0.16; ctx.fillRect(0, 0, LARGEUR, HAUTEUR); ctx.globalAlpha = 1; }
  }

  function carteMur(r, i, couleur) {
    const cols = 4, cw = 12, ch = 9;
    const x = r.x + 3 + (i % cols) * (cw + 1), y = r.y + 5 + Math.floor(i / cols) * (ch + 2);
    if (y > r.y + r.h - ch) return;
    ctx.fillStyle = "#00000030"; ctx.fillRect(x + 1, y + 1, cw, ch);
    ctx.fillStyle = couleur || "#5AA9E6"; ctx.fillRect(x, y, cw, ch);
    ctx.fillStyle = "#ffffff55"; ctx.fillRect(x + 2, y + 2, cw - 4, 1); ctx.fillRect(x + 2, y + 4, cw - 6, 1);
  }

  function dessinerPion(p) {
    if (!p.sprites) return;
    const x = Math.round(p.pos.x - L_PERSO / 2), y = Math.round(p.pos.y - H_PERSO + 4);
    ctx.fillStyle = "#00000040"; ctx.fillRect(x + 3, y + H_PERSO - 2, 8, 2);
    if (p.pose === "assis" && p.poste && Math.hypot(p.pos.x - p.poste.x, p.pos.y - p.poste.y) < 6) {
      const sx = p.poste.x + 1, sy = p.poste.y - 11;
      ctx.fillStyle = "#1d6b4f"; for (let k = 0; k < 4; k++) ctx.fillRect(sx, sy + ((p.ecran + k) % 7), 3 + (k * 2) % 9, 1);
    }
    let pose = p.pose;
    if (pose === "cote" && p.pas) pose = "cote1";
    if (pose === "assis" && p.pas) pose = "assis1";
    ctx.drawImage(p.sprites[pose] || p.sprites.bas, x, y);
    if (p.carte) { ctx.fillStyle = p.couleur || "#5AA9E6"; ctx.fillRect(x + (pose.startsWith("cote") ? -2 : 10), y + 10, 5, 4); }
    if (p.distant) { ctx.fillStyle = "#B57BE0"; ctx.fillRect(x + 10, y + 1, 3, 3); ctx.fillStyle = "#fff"; ctx.fillRect(x + 11, y + 2, 1, 1); }
    if (p.bulle) bulle(x + 6, y - 2, p.bulle);
  }

  function bulle(x, y, txt) {
    const col = { "…": "#cfd6e6", "?": "#E8A33D", "!": "#E5484D", "✓": "#7FBF8E", "☕": "#caa36b" }[txt] || "#cfd6e6";
    ctx.fillStyle = "#1a1d27"; ctx.fillRect(x - 1, y - 9, 12, 10); ctx.fillRect(x + 3, y + 1, 2, 2);
    ctx.fillStyle = col;
    if (txt === "…") { ctx.fillRect(x + 1, y - 4, 1, 1); ctx.fillRect(x + 4, y - 4, 1, 1); ctx.fillRect(x + 7, y - 4, 1, 1); }
    else if (txt === "?") { ctx.fillRect(x + 3, y - 7, 3, 1); ctx.fillRect(x + 6, y - 6, 1, 2); ctx.fillRect(x + 4, y - 4, 2, 1); ctx.fillRect(x + 4, y - 2, 1, 1); }
    else if (txt === "!") { ctx.fillRect(x + 4, y - 7, 2, 4); ctx.fillRect(x + 4, y - 2, 2, 1); }
    else if (txt === "✓") { ctx.fillRect(x + 3, y - 4, 1, 2); ctx.fillRect(x + 4, y - 3, 1, 2); ctx.fillRect(x + 5, y - 5, 1, 2); ctx.fillRect(x + 6, y - 7, 1, 2); }
    else { ctx.fillRect(x + 2, y - 6, 5, 4); ctx.fillRect(x + 7, y - 5, 1, 2); }
  }

  // --- boucle ---
  let timer = null, dernier = 0;
  function image(ts) {
    if (!timer) return;
    if (ts - dernier >= 1000 / IPS) { dernier = ts; try { pas(); } catch { /* une image ratée n'arrête pas tout */ } }
    timer = requestAnimationFrame(image);
  }
  return {
    maj(equipe, distants, reglages) {
      // garde-fou : on borne le nombre d'agents traités (robustesse face à une donnée serveur aberrante :
      // des milliers d'agents feraient exploser la collision O(n²) et l'A*). L'écran n'a que 6 postes.
      equipe = (Array.isArray(equipe) ? equipe : []).slice(0, 12).filter((a) => a && typeof a === "object");
      distants = (Array.isArray(distants) ? distants : []).slice(0, 12).filter((a) => a && typeof a === "object");
      thm = theme(reglages); disp = disposition(equipe.length || 1); bloque = grilleObstacles(disp);
      derniereData = { equipe, distants, reglages: reglages || {} };
      majFond(); majAgents(equipe, distants);
      if (!timer) dessiner();
    },
    demarrer() { if (!timer && !sansMouvement()) { timer = requestAnimationFrame(image); } else { dessiner(); } },
    arreter() { if (timer) { cancelAnimationFrame(timer); timer = null; } },
    get actif() { return Boolean(timer); },
  };
}

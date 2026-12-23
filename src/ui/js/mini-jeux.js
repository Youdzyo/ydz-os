// Mini-jeux tactiles (1.0.72) : 2048, paires, morpion contre la tour. Tout se passe dans la page : aucune requête pendant une partie, aucun
// son, aucun minuteur au repos. Les règles (en haut) sont pures et testables ; l'affichage (en bas) sert à la page « Scène et fun » et à
// l'écran de la tour. Un jeu est une page ORDINAIRE, sans calque : alerte critique, sonnerie, message et rappel passent par-dessus.
//
// Les records sont gardés par le démon (POST /api/scene, action « record »), qui refuse ce qui est impossible. En mode Invités : on joue, rien
// n'est lu ni gardé.
import { esc, ic } from "./outils.js";
import { S, btn, rendre } from "./noyau.js";
import { agir } from "./api.js";

// ------------------------------------------------------------------------------------------------ 2048
const libres = (g) => g.map((v, i) => (v ? -1 : i)).filter((i) => i >= 0);
/** Une tuile de plus (2, ou 4 une fois sur dix) sur une case libre. */
export function semer(g, alea = Math.random) {
  const l = libres(g);
  if (l.length) g[l[Math.floor(alea() * l.length)]] = alea() < 0.9 ? 2 : 4;
  return g;
}
/** Un glissement. sens : "gauche", "droite", "haut", "bas". Renvoie { g, points, bouge } sans toucher à la grille reçue. */
export function glisser(g, sens) {
  const out = new Array(16).fill(0);
  let points = 0;
  for (let k = 0; k < 4; k++) {
    const cases = [0, 1, 2, 3].map((i) => (sens === "gauche" ? k * 4 + i : sens === "droite" ? k * 4 + 3 - i : sens === "haut" ? i * 4 + k : (3 - i) * 4 + k));
    const l = cases.map((c) => g[c]).filter(Boolean), r = [];
    for (let i = 0; i < l.length; i++) if (l[i] === l[i + 1]) { r.push(l[i] * 2); points += l[i] * 2; i++; } else r.push(l[i]);
    r.forEach((v, i) => { out[cases[i]] = v; });
  }
  return { g: out, points, bouge: out.some((v, i) => v !== g[i]) };
}
export const bloque2048 = (g) => ["gauche", "droite", "haut", "bas"].every((s) => !glisser(g, s).bouge);

// ------------------------------------------------------------------------------------------------ morpion (la tour : « O », toi : « X »)
const LIGNES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
/** « X », « O » (gagné), « = » (nul) ou "" (en cours). */
export function verdict(g) {
  for (const [a, b, c] of LIGNES) if (g[a] && g[a] === g[b] && g[a] === g[c]) return g[a];
  return g.every(Boolean) ? "=" : "";
}
export const ligneGagnante = (g) => LIGNES.find(([a, b, c]) => g[a] && g[a] === g[b] && g[a] === g[c]) || [];
function note(g, aMoi, prof) {
  const v = verdict(g);
  if (v) return v === "O" ? 10 - prof : v === "X" ? prof - 10 : 0;
  let m = aMoi ? -99 : 99;
  for (let i = 0; i < 9; i++) if (!g[i]) { g[i] = aMoi ? "O" : "X"; const n = note(g, !aMoi, prof + 1); g[i] = ""; m = aMoi ? Math.max(m, n) : Math.min(m, n); }
  return m;
}
/** Le coup de la tour. facile : elle ne regarde qu'une fois sur quatre ; normal : elle se trompe une fois sur trois ; difficile : jamais. */
export function coupTour(g, niveau, alea = Math.random) {
  const l = g.map((v, i) => (v ? -1 : i)).filter((i) => i >= 0);
  if (!l.length) return -1;
  if (alea() < ({ facile: 0.75, normal: 0.34 }[niveau] || 0)) return l[Math.floor(alea() * l.length)];
  const t = [...g];
  let mieux = [], m = -99;
  for (const i of l) { t[i] = "O"; const n = note(t, false, 1); t[i] = ""; if (n > m) { m = n; mieux = [i]; } else if (n === m) mieux.push(i); }
  return mieux[Math.floor(alea() * mieux.length)];
}

// ------------------------------------------------------------------------------------------------ paires
export const IMAGES = [["fish", "#5AA9E6"], ["leaf", "#7FBF8E"], ["heart", "#EC6FA0"], ["star", "#F6C445"], ["moon", "#8F8BEA"], ["sun", "#F08D5C"], ["music", "#4FC3C7"], ["cake", "#F6A5C0"], ["coffee", "#C8975A"], ["rocket", "#E5484D"]];
export function distribuer(paires, alea = Math.random) {
  const l = [...Array(paires).keys(), ...Array(paires).keys()];
  for (let i = l.length - 1; i > 0; i--) { const j = Math.floor(alea() * (i + 1)); [l[i], l[j]] = [l[j], l[i]]; }
  return l;
}

// ------------------------------------------------------------------------------------------------ les parties en cours (gardées tant que la page vit)
// A72-04 : la durée d'une partie est son temps de JEU. Une page de l'écran reste ouverte des jours : un silence compte pour une minute au plus.
const SILENCE_MS = 60000;
export function compter(p, t = Date.now()) { p.ms = (p.ms || 0) + Math.max(0, Math.min(SILENCE_MS, t - (p.vu || t))); p.vu = t; }
const secondes = (p) => Math.min(86400, Math.max(1, Math.ceil((p.ms || 0) / 1000)));
export const J = { ouvert: null, deux: null, mem: null, mor: null };
const nouveau2048 = () => ({ g: semer(semer(new Array(16).fill(0))), score: 0, coups: 0, ms: 0, vu: Date.now(), fini: false, record: false });
const nouvellesPaires = (paires = 8) => ({ paires, cartes: distribuer(paires), vues: [], trouvees: [], coups: 0, ms: 0, vu: 0, fin: 0, record: false });
const nouveauMorpion = (niveau = "normal", serie = 0, ms = 0, debut = "X") => ({ niveau, g: new Array(9).fill(""), serie, ms, vu: Date.now(), tour: debut, fini: "", debut, record: false });

/** L'état dit-il qu'on est chez des invités (écran sans code) ? Alors rien n'est envoyé. */
const invites = () => S.etat?.invites?.restreint === true;
let records = null;                                            // les records lus par la page (GET /api/scene), ou rendus par un envoi
export const poserRecords = (r) => { records = r && typeof r === "object" ? r : null; };
const nombre = (v) => (Number.isSafeInteger(v) && v >= 0 ? v : null);
export const recordDe = (jeu, cle) => { const x = records?.[jeu]?.[cle]; return x && typeof x === "object" ? x : null; };
async function envoyer(partie, corps) {
  if (invites()) return;
  try {
    const r = await agir("/api/scene", { action: "record", ...corps });
    poserRecords(r?.records);
    if (r?.texte) partie.record = true;
  } catch { partie.nonGarde = true; }                          // refusé, ou tour injoignable : on le dit, sans gêner la suite
  rendre();
}

/** Un coup au 2048. */
export function jouer2048(sens) {
  const p = J.deux;
  if (!p || p.fini || !["gauche", "droite", "haut", "bas"].includes(sens)) return false;
  const r = glisser(p.g, sens);
  if (!r.bouge) return false;
  const avant = r.g;
  p.g = semer([...avant]);
  p.neuve = p.g.findIndex((v, i) => v && !avant[i]);
  p.score += r.points; p.coups += 1; compter(p);
  if (bloque2048(p.g)) finir2048();
  rendre();
  return true;
}
function finir2048() {
  const p = J.deux;
  if (!p || p.fini || !p.coups) return;
  p.fini = true;
  envoyer(p, { jeu: "2048", score: p.score, tuile: Math.max(...p.g), coups: p.coups, duree_s: secondes(p) });
}
function toucherCase(i) {
  const p = J.mor;
  if (!p || p.fini || p.tour !== "X" || !(i >= 0 && i < 9) || p.g[i]) return;
  compter(p);
  p.g[i] = "X"; p.fini = verdict(p.g); p.tour = "O";
  if (p.fini) return finirMorpion();
  setTimeout(() => {                                           // la tour « réfléchit » un instant
    if (J.mor !== p || p.fini) return;
    p.g[coupTour(p.g, p.niveau)] = "O"; p.fini = verdict(p.g); p.tour = "X";
    if (p.fini) finirMorpion();
    rendre();
  }, 450);
  return undefined;
}
function finirMorpion() {
  const p = J.mor;
  if (p.fini === "X") {
    p.serie += 1;
    if (p.niveau !== "difficile" && p.serie > (nombre(recordDe("morpion", p.niveau)?.serie) || 0)) envoyer(p, { jeu: "morpion", niveau: p.niveau, serie: p.serie, duree_s: Math.max(p.serie, secondes(p)) });
  } else if (p.fini === "O") p.perdue = true;                  // un nul ne casse pas la série
}
function retourner(i) {
  const p = J.mem;
  if (!p || p.fin || p.vues.length >= 2 || p.vues.includes(i) || !(i >= 0 && i < p.cartes.length) || p.trouvees.includes(p.cartes[i])) return;
  compter(p);
  p.vues.push(i);
  if (p.vues.length < 2) return;
  p.coups += 1;
  const [a, b] = p.vues;
  if (p.cartes[a] === p.cartes[b]) {
    p.trouvees.push(p.cartes[a]); p.vues = [];
    if (p.trouvees.length === p.paires) { p.fin = secondes(p); envoyer(p, { jeu: "paires", paires: p.paires, coups: p.coups, duree_s: p.fin }); }
  } else setTimeout(() => { if (J.mem === p) { p.vues = []; rendre(); } }, 900);
}

// ------------------------------------------------------------------------------------------------ affichage
export const JEUX = [["2048", "2048", "layout-grid", "Glisse les tuiles, assemble les pareilles."], ["paires", "Paires", "layers", "Retrouve les cartes identiques."], ["morpion", "Morpion", "x", "Trois en ligne, contre la tour."]];
const pastilles = (action, l, v, nom) => `<div class="segments mj-seg" role="radiogroup" aria-label="${nom}">${l.map(([x, n]) => `<button type="button" class="${String(x) === String(v) ? "actif" : ""}" role="radio" aria-checked="${String(x) === String(v)}" data-action="${action}" data-v="${x}">${n}</button>`).join("")}</div>`;
const fin = (p, titre, action) => `<div class="mj-fin" data-cle="mj-fin" role="status"><b>${titre}</b>${p.record ? `<span class="mj-record">${ic("trophy")}Nouveau record !</span>` : p.nonGarde ? `<small>La tour n'a pas pu garder ce résultat.</small>` : ""}${btn(action, "Rejouer", { icone: "rotate-ccw", classe: "plein" })}</div>`;
const compteur = (nom, v) => `<span class="mj-compteur"><small>${nom}</small><b>${v}</b></span>`;

function vue2048() {
  const p = (J.deux ||= nouveau2048()), r = nombre(recordDe("2048", "m")?.score);
  return { compteurs: `${compteur("Score", p.score.toLocaleString("fr-FR"))}${r !== null ? compteur("Record", Math.max(r, p.record ? p.score : 0).toLocaleString("fr-FR")) : ""}`,
    outils: btn("mj-neuf", "Nouvelle partie", { icone: "rotate-ccw", classe: "discret" }),
    plateau: `<div class="mj-plateau mj-2048${p.fini ? " fini" : ""}" data-cle="mj-2048" data-glisse="1" role="application" aria-label="Grille du 2048 : glisse le doigt, ou les flèches du clavier">
      ${p.g.map((v, i) => `<span class="mj-tuile v${v > 2048 ? "plus" : v}${i === p.neuve ? " neuve" : ""}" data-cle="t${i}-${v}">${v || ""}</span>`).join("")}${p.fini ? fin(p, "Plus de coup possible", "mj-neuf") : ""}</div>`,
    aide: "Glisse le doigt sur la grille." };
}
function vuePaires() {
  const p = (J.mem ||= nouvellesPaires()), r = recordDe("paires", String(p.paires));
  return { compteurs: `${compteur("Essais", p.coups)}${r ? compteur("Record", `${Number(r.coups)} essais`) : ""}`, outils: pastilles("mj-paires", [[6, "6 paires"], [8, "8 paires"], [10, "10 paires"]], p.paires, "Nombre de paires"),
    plateau: `<div class="mj-plateau mj-paires p${p.paires}" data-cle="mj-paires">${p.cartes.map((c, i) => {
      const vue = p.vues.includes(i) || p.trouvees.includes(c), [icone, ton] = IMAGES[c];
      return `<button type="button" class="mj-carte${vue ? " vue" : ""}${p.trouvees.includes(c) ? " trouvee" : ""}" data-action="mj-carte" data-i="${i}" data-cle="c${i}" style="--c:${ton}" aria-label="${vue ? `Carte ${i + 1} : ${icone}` : `Carte ${i + 1}, cachée`}">${vue ? ic(icone) : "<i></i>"}</button>`;
    }).join("")}${p.fin ? fin(p, `${p.coups} essais, ${p.fin} s`, "mj-neuf") : ""}</div>`, aide: "" };
}
function vueMorpion() {
  const p = (J.mor ||= nouveauMorpion()), r = nombre(recordDe("morpion", p.niveau)?.serie), gagne = p.fini && p.fini !== "=" ? ligneGagnante(p.g) : [];
  return { compteurs: `${compteur("Série", p.perdue ? 0 : p.serie)}${r !== null ? compteur("Record", r) : ""}`,
    outils: pastilles("mj-niveau", [["facile", "Facile"], ["normal", "Normal"], ["difficile", "Difficile"]], p.niveau, "Niveau"),
    plateau: `<div class="mj-plateau mj-morpion" data-cle="mj-morpion">${p.g.map((v, i) => `<button type="button" class="mj-case ${v === "X" ? "x" : v === "O" ? "o" : ""}${gagne.includes(i) ? " gagne" : ""}" data-action="mj-case" data-i="${i}" data-cle="m${i}"${v || p.fini || p.tour !== "X" ? " disabled" : ""} aria-label="Case ${i + 1}${v ? ` : ${v === "X" ? "toi" : "la tour"}` : ""}">${v ? `<i></i>` : ""}</button>`).join("")}
      ${p.fini ? fin(p, p.fini === "X" ? "Gagné !" : p.fini === "O" ? "La tour gagne" : "Égalité", "mj-suite") : ""}</div>`,
    aide: p.niveau === "difficile" ? "À ce niveau, la tour ne perd jamais : vise l'égalité." : p.fini ? "" : p.tour === "X" ? "À toi de jouer." : "La tour réfléchit…" };
}
const VUES = { 2048: vue2048, paires: vuePaires, morpion: vueMorpion };

/** Le choix du jeu, puis le jeu. ecran : la version de l'écran de la tour (grande, à gauche le plateau, à droite le reste). */
export function rendreJeux(ecran = false) {
  if (!VUES[J.ouvert]) {
    return `<div class="mj-choix${ecran ? " ecran" : ""}" data-cle="mj-choix">${JEUX.map(([id, nom, icone, aide]) => `<button type="button" class="carte mj-jeu" data-action="mj-ouvrir" data-v="${id}">${ic(icone)}<b>${nom}</b><small>${aide}</small></button>`).join("")}</div>`;
  }
  const v = VUES[J.ouvert](), nom = JEUX.find(([id]) => id === J.ouvert)[1];
  return `<div class="mj-jeu-ouvert" data-cle="mj-${J.ouvert}">${v.plateau}
    <div class="mj-cote"><header>${btn("mj-fermer", "Jeux", { icone: "chevron-left", classe: "discret" })}<h2>${esc(nom)}</h2></header><div class="mj-compteurs">${v.compteurs}</div>${v.outils}<p class="mj-aide">${v.aide}</p></div></div>`;
}
export const actionsJeux = {
  "mj-ouvrir"({ v }) { if (VUES[v]) J.ouvert = v; rendre(); },
  "mj-fermer"() { if (J.ouvert === "2048") finirSiRecord(); J.ouvert = null; rendre(); },
  "mj-neuf"() { if (J.ouvert === "2048") { finirSiRecord(); J.deux = nouveau2048(); } else if (J.ouvert === "paires") J.mem = nouvellesPaires(J.mem?.paires); rendre(); },
  "mj-paires"({ v }) { if ([6, 8, 10].includes(Number(v)) && J.mem?.paires !== Number(v)) J.mem = nouvellesPaires(Number(v)); rendre(); },
  "mj-carte"({ i }) { retourner(Number(i)); rendre(); },
  "mj-case"({ i }) { toucherCase(Number(i)); rendre(); },
  "mj-niveau"({ v }) { if (["facile", "normal", "difficile"].includes(v) && J.mor?.niveau !== v) J.mor = nouveauMorpion(v); rendre(); },
  "mj-suite"() {
    const p = J.mor, debut = p.debut === "X" ? "O" : "X";      // chacun son tour de commencer
    J.mor = nouveauMorpion(p.niveau, p.perdue ? 0 : p.serie, p.perdue ? 0 : p.ms, debut);
    if (debut === "O") { const q = J.mor; setTimeout(() => { if (J.mor === q) { q.g[coupTour(q.g, q.niveau)] = "O"; q.tour = "X"; rendre(); } }, 450); }
    rendre();
  },
};
/** Une partie de 2048 abandonnée compte quand même, si elle bat le record. */
function finirSiRecord() {
  const p = J.deux;
  if (p && !p.fini && p.score > (nombre(recordDe("2048", "m")?.score) || 0)) finir2048();
}

// ------------------------------------------------------------------------------------------------ le doigt et le clavier (2048)
if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
  let d = null;
  document.addEventListener("pointerdown", (ev) => { d = ev.target?.closest?.("[data-glisse]") ? { x: ev.clientX, y: ev.clientY } : null; }, { passive: true });
  document.addEventListener("pointermove", (ev) => {           // dès 24 pixels : pas besoin de lever le doigt
    if (!d) return;
    const dx = ev.clientX - d.x, dy = ev.clientY - d.y;
    if (Math.max(Math.abs(dx), Math.abs(dy)) < 24) return;
    d = null;
    jouer2048(Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "droite" : "gauche") : dy > 0 ? "bas" : "haut");
  }, { passive: true });
  document.addEventListener("pointerup", () => { d = null; }, { passive: true });
  document.addEventListener("keydown", (ev) => {
    const s = { ArrowLeft: "gauche", ArrowRight: "droite", ArrowUp: "haut", ArrowDown: "bas" }[ev.key];
    if (s && document.querySelector("[data-glisse]") && !document.querySelector(".calque") && !ev.target?.matches?.("input, textarea, select")) { ev.preventDefault(); jouer2048(s); }
  });
}

// Régression 1.0.42 — musique de fond : les partitions et l'ordre de lecture (ui/js/musique-partitions.js).
//
//   node securite/regression/1.0.42-musique-partitions.mjs [chemin de musique-partitions.js]
//
// Partie pure (sans navigateur) : 30 morceaux distincts et déterministes, des notes dans une tessiture raisonnable,
// 2 à 3 minutes chacun, aucune valeur NaN ou infinie, des noms uniques ; la file de lecture ne répète jamais le même
// morceau deux fois de suite et les passe tous avant de recommencer. Plus une relecture statique des deux modules de
// la musique : ni réseau, ni code dynamique, ni ressource externe.
import { readFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ici = dirname(fileURLToPath(import.meta.url));
const fichier = resolve(process.argv[2] || resolve(ici, "../../src/ui/js/musique-partitions.js"));
const fichierMoteur = resolve(dirname(fichier), "musique.js");
const P = await import(pathToFileURL(fichier).href);
const { NOMS, NB_MORCEAUX, partition, creerFile, gainVolume, hasard, TESSITURES } = P;

const echecs = [];
function verifier(id, ok, texte, detail = "") {
  console.log(`${ok ? "OK   " : "ÉCHEC"} ${id.padEnd(4)} ${texte}${detail !== "" ? ` — ${detail}` : ""}`);
  if (!ok) echecs.push(id);
}

// --- M1 : une trentaine de morceaux, noms uniques
verifier("M1", NB_MORCEAUX >= 30 && NOMS.length === NB_MORCEAUX && new Set(NOMS).size === NOMS.length && NOMS.every((n) => typeof n === "string" && n.length >= 3 && n.length <= 32),
  "30 morceaux, noms courts et uniques", `${NB_MORCEAUX} morceaux, ${new Set(NOMS).size} noms distincts`);

const tous = Array.from({ length: NB_MORCEAUX }, (_, i) => partition(i));
const encore = Array.from({ length: NB_MORCEAUX }, (_, i) => partition(i));

// --- M2 : déterministe (même numéro = même partition, à la note près)
verifier("M2", tous.every((p, i) => JSON.stringify(p) === JSON.stringify(encore[i])), "deux générations donnent exactement la même partition");
// numéros hors bornes ramenés dans la liste, jamais d'exception
let horsBornes = true;
for (const x of [-1, 30, 31.7, "4", NaN, 1e9]) { try { const p = partition(x); if (!(p.numero >= 0 && p.numero < NB_MORCEAUX)) horsBornes = false; } catch { horsBornes = false; } }
verifier("M3", horsBornes, "un numéro étrange (négatif, trop grand, texte, NaN) donne quand même un morceau de la liste");

// --- M4 : tous distincts (notes ET réglages)
const signatures = new Set(tous.map((p) => JSON.stringify(p.evenements)));
const notesSeules = new Set(tous.map((p) => p.evenements.filter((e) => e.v === "acc").slice(0, 24).map((e) => e.n).join(",")));
verifier("M4", signatures.size === NB_MORCEAUX && notesSeules.size >= NB_MORCEAUX - 2, "30 partitions toutes différentes", `${signatures.size} partitions, ${notesSeules.size} débuts d'accords distincts`);
const tons = new Set(tous.map((p) => `${p.tonique}${p.mode}`)), tempos = new Set(tous.map((p) => p.bpm));
verifier("M5", tons.size >= 10 && tempos.size >= 10 && tous.some((p) => p.mode === "majeur") && tous.some((p) => p.mode === "mineur"),
  "de la variété : tonalités, modes et tempos", `${tons.size} tonalités, ${tempos.size} tempos`);

// --- M6 : tempo lent, durée de 2 à 3 minutes, structure (intro, parties, fin)
const durees = tous.map((p) => p.duree);
verifier("M6", tous.every((p) => p.bpm >= 60 && p.bpm <= 88 && p.swing >= 0.5 && p.swing <= 0.67), "tempo entre 60 et 88 bpm, léger swing");
verifier("M7", durees.every((d) => d >= 120 && d <= 180), "chaque morceau dure entre 2 et 3 minutes",
  `de ${Math.min(...durees).toFixed(0)} à ${Math.max(...durees).toFixed(0)} s`);
verifier("M8", tous.every((p) => p.sections[0].partie === "intro" && p.sections.at(-1).partie === "fin" && p.sections.some((s) => s.partie === "a") && p.sections.some((s) => s.partie === "b") && p.sections.length >= 5),
  "une vraie structure : intro, thème, mélodie, …, fin");
const voixAttendues = ["acc", "nap", "bas", "mel", "kick", "caisse", "charley", "filtre"];
verifier("M9", tous.every((p) => voixAttendues.every((v) => p.evenements.some((e) => e.v === v))), "chaque morceau a toutes ses voix (accords, nappe, basse, mélodie, batterie, filtre)");

// --- M10 : aucune valeur NaN / infinie, événements rangés et dans le morceau
let malformes = 0;
for (const p of tous) {
  for (const k of ["bpm", "swing", "duree", "temps", "secParTemps", "tonique"]) if (!Number.isFinite(p[k])) malformes++;
  for (const k of ["eclat", "reverb", "echo"]) if (!Number.isFinite(p.timbre[k])) malformes++;
  let prec = -Infinity;
  for (const e of p.evenements) {
    if (![e.t, e.d, e.n, e.g].every(Number.isFinite)) malformes++;
    if (e.t < prec || e.t < 0 || e.t > p.temps || e.d < 0 || e.g <= 0 || e.g > 1) malformes++;
    prec = e.t;
  }
}
verifier("M10", malformes === 0, "aucune valeur NaN ou infinie, événements dans l'ordre et dans la durée du morceau", `${malformes} anomalie(s)`);

// --- M11 : tessitures raisonnables (rien de strident, rien d'inaudible)
const hors = [];
for (const p of tous) for (const e of p.evenements) {
  const tes = TESSITURES[e.v];
  if (tes && (e.n < tes[0] || e.n > tes[1] || !Number.isInteger(e.n))) hors.push(`${p.numero}:${e.v}:${e.n}`);
  if (e.v === "filtre" && (e.n < 200 || e.n > 6000)) hors.push(`${p.numero}:filtre:${e.n}`);
}
const plusAigue = Math.max(...tous.flatMap((p) => p.evenements.filter((e) => e.v === "mel").map((e) => e.n)));
verifier("M11", hors.length === 0 && plusAigue <= 84, "notes dans leur tessiture (basse 33-52, accords 48-80, mélodie 62-84), filtre 200 Hz-6 kHz",
  hors.length ? hors.slice(0, 5).join(" ") : `note la plus aiguë : ${plusAigue} (≈ ${(440 * 2 ** ((plusAigue - 69) / 12)).toFixed(0)} Hz)`);
// mélodie aérée : pas de mitraillette de notes, des intervalles chantables
let mitraille = 0, sauts = 0, notesMel = 0;
for (const p of tous) {
  const mel = p.evenements.filter((e) => e.v === "mel");
  notesMel += mel.length;
  for (let i = 1; i < mel.length; i++) {
    if (mel[i].t - mel[i - 1].t < 0.24) mitraille++;
    if (Math.abs(mel[i].n - mel[i - 1].n) > 12) sauts++;
  }
}
verifier("M12", mitraille === 0 && sauts <= notesMel * 0.03, "mélodie simple et aérée (notes espacées, sauts d'octave rares)", `${notesMel} notes, ${mitraille} trop serrées, ${sauts} sauts > octave`);

// --- M13 : nombre d'événements raisonnable (le Pi planifie tout ça)
const parSeconde = Math.max(...tous.map((p) => p.evenements.length / p.duree));
verifier("M13", parSeconde < 12, "densité raisonnable pour un Raspberry Pi", `au plus ${parSeconde.toFixed(1)} événements par seconde`);

// --- M14 : file de lecture — jamais deux fois de suite, tous avant de recommencer, sur beaucoup de graines
let doublons = 0, toursIncomplets = 0;
for (let graine = 1; graine <= 300; graine++) {
  const h = hasard(graine);
  const f = creerFile(NB_MORCEAUX, h.x);
  let prec = -1;
  for (let tour = 0; tour < 6; tour++) {
    const vus = new Set();
    for (let k = 0; k < NB_MORCEAUX; k++) {
      const n = f.prochain();
      if (n === prec) doublons++;
      prec = n; vus.add(n);
    }
    if (vus.size !== NB_MORCEAUX) toursIncomplets++;
  }
}
verifier("M14", doublons === 0 && toursIncomplets === 0, "ordre mélangé : jamais le même deux fois de suite, tous passent avant de recommencer",
  `300 graines × 6 tours : ${doublons} répétition(s), ${toursIncomplets} tour(s) incomplet(s)`);
// cas limites : un morceau choisi à la main ne revient pas dans le même tour ; « Math.random » marche aussi ; n = 1 et 2
{
  const h = hasard(7), f = creerFile(NB_MORCEAUX, h.x);
  const premier = f.prochain();
  const choisi = f.restants[3];
  f.retirer(choisi);
  const reste = []; for (let k = 0; k < NB_MORCEAUX - 2; k++) reste.push(f.prochain());
  const ok1 = !reste.includes(choisi) && !reste.includes(premier) && new Set(reste).size === NB_MORCEAUX - 2 && reste[0] !== choisi;
  const f2 = creerFile(NB_MORCEAUX); const a = f2.prochain(), b = f2.prochain();
  const f1 = creerFile(1); const un = [f1.prochain(), f1.prochain()];
  const fd = creerFile(2, hasard(3).x); const deux = Array.from({ length: 10 }, () => fd.prochain());
  const ok2 = deux.every((x, i) => i === 0 || x !== deux[i - 1]);
  verifier("M15", ok1 && a !== b && un.join() === "0,0" && ok2, "morceau choisi à la main, hasard du navigateur, files de 1 et 2 morceaux");
}

// --- M16 : volume perceptif
const g = [0, 10, 30, 50, 100].map(gainVolume);
const monotone = Array.from({ length: 101 }, (_, i) => gainVolume(i)).every((x, i, l) => i === 0 || x >= l[i - 1]);
verifier("M16", g[0] === 0 && g[4] === 1 && monotone && Math.abs(20 * Math.log10(g[2]) - -20.9) < 0.2 && gainVolume(NaN) === 0 && gainVolume(-5) === 0 && gainVolume(500) === 1,
  "courbe de volume perceptive (carrée), bornée, sans NaN", `30 % → ${(20 * Math.log10(g[2])).toFixed(1)} dB, 50 % → ${(20 * Math.log10(g[3])).toFixed(1)} dB`);

// --- M17 : relecture statique — ni réseau, ni code dynamique, ni ressource externe, ni fichier audio
const sources = [fichier, fichierMoteur].map((f) => [f, readFileSync(f, "utf8")]);
const interdits = [/\bfetch\s*\(/, /XMLHttpRequest/, /WebSocket/, /EventSource/, /\beval\s*\(/, /new\s+Function\b/, /AudioWorklet/, /addModule/,
  /\bblob:/, /createObjectURL/, /["'`]data:/, /https?:\/\//, /\bimport\s*\(/, /\.mp3\b|\.ogg\b|\.wav\b/, /innerHTML/, /setTimeout\s*\(\s*["'`]/, /sessionStorage/];
const trouves = [];
for (const [f, s] of sources) {
  const sansCommentaires = s.replace(/\/\/[^\n]*/g, "");
  for (const re of interdits) if (re.test(sansCommentaires)) trouves.push(`${f.split("/").pop()}: ${re}`);
}
verifier("M17", trouves.length === 0, "musique*.js : aucun appel réseau, aucun code dynamique, aucune URL, aucun fichier audio", trouves.join(" ; "));
// les noms et le reste du texte inséré dans le HTML passent par esc() ; les nombres insérés sont bornés
const moteur = sources[1][1];
verifier("M18", /esc\(titreEnCours\(\)\)/.test(moteur) && /esc\(nom\)/.test(moteur) && /esc\(sousTitre\(\)\)/.test(moteur) && /Math\.max\(0, Math\.min\(100, Math\.round/.test(moteur),
  "textes insérés dans l'interface échappés, volume lu en mémoire borné et arrondi");
// le contexte audio n'est créé qu'à un seul endroit : dans demarrer(), appelé par un geste ou une action
const creations = moteur.split(/new AC\(/).length - 1;
verifier("M19", creations === 1 && /function demarrer\(numero\) \{\s*if \(!prisEnCharge\) return;\s*if \(!ctx\) \{\s*try \{ ctx = new AC\(/.test(moteur),
  "le contexte audio n'est créé qu'à un endroit (demarrer, appelé sur un geste)", `${creations} création(s)`);

console.log(echecs.length ? `\n${echecs.length} ÉCHEC(S) : ${echecs.join(", ")}` : "\nTout est bon.");
process.exit(echecs.length ? 1 : 0);

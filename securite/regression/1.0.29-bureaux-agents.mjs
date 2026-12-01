// OBSOLÈTE depuis la 1.0.38 (moteur réécrit, modules séparés) : remplacé par 1.0.38-bureaux-scene.mjs, qui reprend ses familles de tests.
// DEPUIS 1.0.38 : le moteur des Bureaux a été réécrit (plus de « pions », de file café ni de directeur). Ce fichier
// vise le moteur des versions 1.0.29 à 1.0.37 ; pour la scène actuelle, lancer 1.0.38-bureaux-scene.mjs.
// Tests de régression audit 1.0.29 — conteneur uniquement, aucun réseau, source lue seule
// (instrumentée EN MÉMOIRE : un getter _dbg ajouté à la copie importée). Usage : node poc.mjs <bureaux.js>
import { readFileSync } from "node:fs";
let reduit = false, rafCb = null, nbCanvas = 0;
const mkCtx = () => new Proxy({}, { get: (t, k) => k in t ? t[k] : (k === "createLinearGradient" || k === "createRadialGradient") ? () => ({ addColorStop() {} }) : () => {}, set: (t, k, v) => { t[k] = v; return true; } });
const mkCanvas = () => { nbCanvas++; const c = mkCtx(); return { width: 0, height: 0, getContext: () => c }; };
globalThis.document = { createElement: mkCanvas };
globalThis.window = { matchMedia: () => ({ matches: reduit }) };
globalThis.requestAnimationFrame = (cb) => { rafCb = cb; return 1; };
globalThis.cancelAnimationFrame = () => { rafCb = null; };
const src = readFileSync(process.argv[2], "utf8").replace("get actif()", "get _dbg() { return { pions, fileCafe, confettis, directeur }; }, get actif()");
const { creerScene } = await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
let ts = 0; const frame = (n = 1) => { for (let i = 0; i < n; i++) { ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts); } };
const ag = (id, etat, extra = {}) => ({ id, nom: id, couleur: "#5AA9E6", perso: {}, run: { etat }, ...extra });
const R = Math.random; let echecs = 0;
const verif = (nom, ok, detail) => { if (!ok) echecs++; console.log((ok ? "OK    " : "ECHEC ") + nom + (detail ? " — " + detail : "")); };

{ // T1 (APR-29-01) : un agent appelé au travail pendant qu'il est dans la file café doit en sortir
  Math.random = () => 0.1;
  const s = creerScene(mkCanvas()); const m = (ea, eb) => s.maj([ag("a", ea), ag("b", eb)], [], {});
  m("en_attente", "en_attente"); s.demarrer(); frame(86);
  const dansFile = s._dbg.fileCafe.includes("a");
  m("travaille", "en_attente"); frame(250);
  m("en_attente", "en_attente");
  // Invariant robuste (au lieu d'un instantané à une image précise, fragile car l'agent peut être
  // en pause-café pile à ce moment-là) : au cours du run, l'agent redevient bien « idle » sans bulle
  // — preuve qu'il n'est PAS bloqué en permanence (le bug APR-29-01 le laissait coincé en file/tape).
  let vuIdle = false;
  for (let i = 0; i < 900; i++) { frame(1); const pa = s._dbg.pions.get("a"); if (pa && pa.action === "idle" && !pa.bulle) vuIdle = true; }
  const d = s._dbg, a = d.pions.get("a"), b = d.pions.get("b");
  console.log(`   (a est entré dans la file: ${dansFile}) vuIdle=${vuIdle} fin: file=${JSON.stringify(d.fileCafe)} a={action:${a.action}, bulle:${a.bulle}} b={action:${b.action}, bulle:${b.bulle}, pos:${b.pos.x | 0},${b.pos.y | 0}}`);
  verif("T1a l'agent redevient idle au cours du run (jamais bloqué en file/tape)", vuIdle && !(a.action === "tape" && a.bulle === "…"));
  verif("T1b la file café ne garde pas d'entrée périmée / ne bloque pas les suivants", !(d.fileCafe[0] === "a" && a.action !== "versCafe" && a.action !== "boit"));
  Math.random = R;
}
{ // T2 (APR-29-02) : les confettis doivent être bornés même si la boucle d'animation ne tourne pas
  reduit = true; const s = creerScene(mkCanvas());
  for (let k = 0; k < 2000; k++) s.maj([ag("x" + k, "termine")], [], {});
  verif("T2 confettis bornés (reduced-motion / veille / onglet caché)", s._dbg.confettis.length <= 200, s._dbg.confettis.length + " confettis après 2000 fins de run");
  reduit = false;
}
{ // T3 : volume hostile -> borné
  for (const n of [14, 10000]) {
    nbCanvas = 0; const s = creerScene(mkCanvas());
    const eq = Array.from({ length: n }, (_, i) => ag("h" + i, "travaille", { perso: { peau: "#" + i } }));
    let t0 = performance.now(); s.maj(eq, eq.map((a) => ({ nom: a.id })), {}); const tMaj = performance.now() - t0;
    s.demarrer(); t0 = performance.now(); frame(50); const tF = (performance.now() - t0) / 50;
    verif(`T3 n=${n}`, s._dbg.pions.size <= 24 && tF < 20, `pions=${s._dbg.pions.size}, maj=${tMaj.toFixed(1)} ms, image=${tF.toFixed(2)} ms, canvas=${nbCanvas}`);
  }
}
{ // T4 : données malformées -> pas d'exception hors de maj()
  for (const [nom, eq, di] of [["null dans equipe", [null], []], ["distant null", [], [null]], ["equipe non-tableau", { length: 3 }, "abc"],
    ["champs absurdes", [{ id: {}, nom: "x".repeat(1e6), couleur: { a: 1 }, perso: "zz", run: { etat: NaN, progression: NaN, etapes: 5 } }, { id: "p", perso: { peau: 1e308, accessoire: [] }, run: "x" }], [{ nom: null, couleur: 12 }]]]) {
    const s = creerScene(mkCanvas()); let err = null;
    try { s.maj(eq, di, {}); s.demarrer(); frame(200); } catch (e) { err = e.message; }
    const nan = [...s._dbg.pions.values()].some((p) => !Number.isFinite(p.pos.x) || !Number.isFinite(p.pos.y));
    verif("T4 " + nom, !err && !nan, err || (nan ? "position NaN" : ""));
  }
}
{ // T5 : demarrer() avant maj()
  reduit = true; let err = null; try { creerScene(mkCanvas()).demarrer(); } catch (e) { err = e.message; } reduit = false;
  verif("T5 demarrer() avant maj() (reduced-motion)", !err, err);
}
{ // T6 : endurance — 30000 images avec états qui tournent ; tableaux bornés, positions finies
  const s = creerScene(mkCanvas()); const E = ["en_attente", "travaille", "termine", "besoin_aide", "erreur", "en_attente", "en_attente"]; let max = 0, tmax = 0;
  s.maj([], [], {}); s.demarrer();
  for (let k = 0; k < 7500; k++) {
    if (k % 3 === 0) s.maj(Array.from({ length: 6 }, (_, i) => ag("e" + i, E[(Math.random() * E.length) | 0])), Array.from({ length: 8 }, (_, i) => ({ nom: "d" + i, couleur: "#B57BE0", termine: Math.random() < 0.3 })), {});
    const t0 = performance.now(); frame(4); tmax = Math.max(tmax, (performance.now() - t0) / 4); max = Math.max(max, s._dbg.confettis.length);
  }
  const d = s._dbg, nan = [...d.pions.values(), d.directeur].some((p) => !Number.isFinite(p.pos.x + p.pos.y));
  verif("T6 endurance 30000 images", !nan && d.fileCafe.length <= 4 && max < 500, `confettis max=${max}, file=${d.fileCafe.length}, image max=${tmax.toFixed(2)} ms, pions=${d.pions.size}`);
}
console.log(echecs ? `\n${echecs} test(s) en échec` : "\nTout passe"); process.exit(echecs ? 1 : 0);

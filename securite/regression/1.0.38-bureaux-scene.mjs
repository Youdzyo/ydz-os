// Tests de régression 1.0.38 — scène des Bureaux réécrite (décor et personnages de Justin).
// Conteneur uniquement, aucun réseau, source lue seule. Reprend les familles de tests de l'audit 1.0.29
// (rien ne s'accumule hors animation, volume hostile borné, données malformées, endurance) et ajoute
// ceux propres au nouveau moteur (personne ne marche sur un bureau, personne ne reste coincé).
// Usage : node 1.0.38-bureaux-scene.mjs <chemin/vers/ui/js/bureaux.js>
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

let reduit = false, rafCb = null, nbCanvas = 0;
const mkCtx = () => new Proxy({}, {
  get: (t, k) => k in t ? t[k] : (k === "createLinearGradient" || k === "createRadialGradient") ? () => ({ addColorStop() {} }) : k === "measureText" ? () => ({ width: 40 }) : () => {},
  set: (t, k, v) => { t[k] = v; return true; },
});
class HTMLCanvasElement {
  constructor() { nbCanvas++; this.width = 0; this.height = 0; this._c = mkCtx(); this.style = {}; }
  getContext() { return this._c; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 1500, height: 806 }; }
  setAttribute() {}
}
globalThis.HTMLCanvasElement = HTMLCanvasElement;
globalThis.document = { createElement: () => new HTMLCanvasElement() };
globalThis.window = { matchMedia: () => ({ matches: reduit }), devicePixelRatio: 1 };
globalThis.getComputedStyle = () => ({ fontFamily: "sans-serif" });
globalThis.requestAnimationFrame = (cb) => { rafCb = cb; return 1; };
globalThis.cancelAnimationFrame = () => { rafCb = null; };
globalThis.Image = class { set src(_) { this.naturalWidth = 2160; this.naturalHeight = 1968; queueMicrotask(() => this.onload && this.onload()); } };

const { creerScene, personnageDe, entraide, PERSONNAGES, _banc } = await import(pathToFileURL(resolve(process.argv[2])).href);
const { monde, G, BUREAUX } = _banc;
await new Promise((r) => setTimeout(r, 20));          // les fausses images « chargent »
let ts = performance.now();
const images = (n = 1) => { for (let i = 0; i < n; i++) { ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts); } };
const ag = (id, etat, extra = {}) => ({ id, nom: id, couleur: "#5AA9E6", perso: {}, run: { etat }, ...extra });
const R = Math.random;
let echecs = 0;
const verif = (nom, ok, detail) => { if (!ok) echecs++; console.log((ok ? "OK    " : "ECHEC ") + nom + (detail ? " — " + detail : "")); };
const assisASaPlace = (p) => p.pose === "assis" && !p.chemin && !p.file.length && p.noeud === G.idx["siege" + p.bureau];
const surUnBureau = (p) => BUREAUX.some(({ boite: [x0, , x1, y1] }) => p.x > x0 + 4 && p.x < x1 - 4 && p.y > y1 - 62 && p.y < y1 - 0.5);
const fini = (p) => Number.isFinite(p.x) && Number.isFinite(p.y);
// 1.0.39 : le patron (caché dans son bureau) et le chat (dans son panier) sont toujours là ; les effectifs se comptent
// sans eux. Le chat a le droit de se poser sur un bureau : il n'entre pas dans le relevé « sur un bureau ».
// l'homme de ménage (1.0.41) est de passage : il ne compte pas dans l'effectif
const effectif = () => [...monde.persos.values()].filter((p) => !p.patron && !p.chat && !p.menage).length;
// une scène prête : on rend la main une fois pour que le « chargement » des fausses images aboutisse
const scene = async () => { const s = creerScene(new HTMLCanvasElement()); await new Promise((r) => setTimeout(r, 0)); return s; };

{ // T1 : un agent parti se promener est rappelé au travail -> il revient s'asseoir, il ne reste jamais coincé
  _banc.vider(); Math.random = () => 0.1;
  const s = await scene(); const m = (ea, eb) => s.maj([ag("a", ea), ag("b", eb)], [], {});
  m("en_attente", "en_attente"); s.demarrer();
  let parti = false;
  for (let i = 0; i < 400 && !parti; i++) { images(1); m("en_attente", "en_attente"); parti = [...monde.persos.values()].some((p) => p.chemin); }
  const qui = [...monde.persos.values()].find((p) => p.chemin);
  const eA = qui && qui.id === "e:a" ? "travaille" : "en_attente", eB = qui && qui.id === "e:b" ? "travaille" : "en_attente";
  for (let i = 0; i < 400; i++) { images(1); if (i % 4 === 0) m(eA, eB); }
  verif("T1a un agent est bien parti se promener", parti);
  verif("T1b rappelé au travail, il est de retour à son poste", qui && assisASaPlace(qui), qui ? `pose=${qui.pose} file=${qui.file.length} chemin=${!!qui.chemin}` : "");
  verif("T1c le poste qu'il occupait est rendu", Object.keys(monde.occupe).every((k) => monde.persos.has(monde.occupe[k])), JSON.stringify(monde.occupe));
  s.arreter(); Math.random = R;
}
{ // T2 : rien ne s'accumule quand l'animation ne tourne pas (mouvement réduit, veille, onglet caché)
  _banc.vider(); reduit = true;
  const s = await scene();
  for (let k = 0; k < 2000; k++) s.maj([ag("x" + k, k % 2 ? "termine" : "travaille"), ag("y" + (k >> 1), "erreur")], [{ nom: "d" + k }, { nom: "e" + k, termine: k % 3 === 0 }], {});
  verif("T2a personnages bornés hors animation", effectif() <= 4, effectif() + " personnages après 2000 mises à jour");
  verif("T2b ni confettis ni post-it ni postes fantômes", monde.confettis.length === 0 && monde.postits.length <= 12 && Object.keys(monde.occupe).every((k) => monde.persos.has(monde.occupe[k])),
    `confettis=${monde.confettis.length} postits=${monde.postits.length} occupe=${Object.keys(monde.occupe).length}`);
  reduit = false;
  _banc.vider();
  const s2 = await scene();                             // scène créée mais jamais démarrée (page cachée)
  for (let k = 0; k < 2000; k++) s2.maj([ag("x" + k, "termine")], Array.from({ length: 8 }, (_, i) => ({ nom: "v" + k + "-" + i })), {});
  verif("T2c idem scène arrêtée", effectif() <= 9 && monde.confettis.length === 0, effectif() + " personnages");
}
{ // T3 : volume hostile -> borné, et une image reste rapide
  for (const n of [14, 10000]) {
    _banc.vider(); nbCanvas = 0;
    const s = await scene();
    const eq = Array.from({ length: n }, (_, i) => ag("h" + i, "travaille", { perso: { sprite: i } }));
    let t0 = performance.now(); s.maj(eq, eq.map((a) => ({ nom: a.id })), {}); const tMaj = performance.now() - t0;
    s.demarrer(); t0 = performance.now(); images(50); const tI = (performance.now() - t0) / 50;
    verif(`T3 n=${n}`, effectif() <= 14 && tI < 20, `personnages=${effectif()}, maj=${tMaj.toFixed(1)} ms, image=${tI.toFixed(2)} ms, canvas=${nbCanvas}`);
    s.arreter();
  }
}
{ // T4 : données malformées -> aucune exception, aucune position non finie
  const cas = [["null dans l'équipe", [null, undefined, 3, "x"], []], ["distant null", [], [null, 0, "z"]], ["listes non-tableaux", { length: 3 }, "abc"],
    ["champs absurdes", [{ id: {}, nom: "x".repeat(1e6), couleur: { a: 1 }, perso: "zz", run: { etat: NaN, progression: NaN, etapes: 5 } },
      { id: "p".repeat(1e6), perso: { sprite: 1e308, accessoire: [] }, run: "x" }, { id: "q", perso: { sprite: -3 }, run: { etat: "constructor", progression: "100" } }],
    [{ nom: null, couleur: 12 }, { nom: { toString() { throw new Error("piège"); } }, progression: {} }]],
    ["identifiants en double", [ag("d", "travaille"), ag("d", "erreur"), ag("d", "termine")], [{ nom: "v" }, { nom: "v" }]],
    ["réglages absurdes", [ag("r", "en_attente")], [], "nuit"]];
  for (const [nom, eq, di, reg] of cas) {
    _banc.vider();
    const s = await scene(); let err = null;
    try { s.maj(eq, di, reg ?? { theme: { a: 1 } }); s.demarrer(); for (let i = 0; i < 200; i++) { images(1); if (i % 20 === 0) s.maj(eq, di, reg ?? {}); } } catch (e) { err = e.message; }
    const nan = [...monde.persos.values()].some((p) => !fini(p));
    verif("T4 " + nom, !err && !nan, err || (nan ? "position non finie" : `personnages=${monde.persos.size}`));
    s.arreter();
  }
  verif("T4 personnageDe borné", [personnageDe({ sprite: 3 }, 0) === 3, personnageDe({ sprite: 24 }, 1) < 24, personnageDe({ sprite: -1 }, 2) >= 0, personnageDe({ sprite: 2.5 }, 0) !== 2.5,
    personnageDe({ sprite: "7" }, 0) !== "7", personnageDe(null, 99999) < PERSONNAGES.length, personnageDe("zz", -4) >= 0].every(Boolean));
  let err = null; try { entraide(null); entraide("x"); entraide([null, 4, { run: null }, { nom: {}, run: { etat: "erreur" } }]); } catch (e) { err = e.message; }
  verif("T4 entraide robuste", !err, err);
}
{ // T5 : demarrer() avant maj(), et détruire deux fois
  _banc.vider(); reduit = true; let err = null;
  try { const s = await scene(); s.demarrer(); s.arreter(); s.detruire(); s.detruire(); s.demarrer(); s.maj([], [], {}); } catch (e) { err = e.message; }
  reduit = false;
  verif("T5 demarrer() avant maj(), detruire() répété", !err, err);
}
{ // T6 : endurance — 30 000 images, états qui tournent, visiteurs qui vont et viennent
  _banc.vider();
  const s = await scene();
  const E = ["en_attente", "travaille", "termine", "besoin_aide", "erreur", "en_attente", "en_attente"];
  let maxConf = 0, maxPersos = 0, tmax = 0, surBureau = 0, nonFini = 0, coince = 0;
  const immobile = new Map();
  s.maj([], [], {}); s.demarrer();
  for (let k = 0; k < 7500; k++) {
    if (k % 3 === 0) s.maj(Array.from({ length: 6 }, (_, i) => ag("e" + i, E[(Math.random() * E.length) | 0])),
      Array.from({ length: 8 }, (_, i) => ({ nom: "d" + ((i + (k >> 6)) % 11), couleur: "#B57BE0", termine: Math.random() < 0.3 })), {});
    const t0 = performance.now(); images(4); tmax = Math.max(tmax, (performance.now() - t0) / 4);
    maxConf = Math.max(maxConf, monde.confettis.length); maxPersos = Math.max(maxPersos, monde.persos.size);
    for (const p of monde.persos.values()) {
      if (!fini(p)) nonFini++;
      if (!p.chat && surUnBureau(p)) surBureau++;
      if (p.chemin) { const d = immobile.get(p.id); if (d && d.x === p.x && d.y === p.y) { if (++d.n > 40) coince++; } else immobile.set(p.id, { x: p.x, y: p.y, n: 0 }); } else immobile.delete(p.id);
    }
  }
  verif("T6a endurance 30 000 images : tout reste borné", !nonFini && maxConf < 400 && maxPersos <= 24 && monde.postits.length <= 12,
    `confettis max=${maxConf}, personnages max=${maxPersos}, post-it=${monde.postits.length}, image max=${tmax.toFixed(2)} ms`);
  verif("T6b personne ne marche sur un bureau", surBureau === 0, surBureau + " relevés sur un bureau");
  verif("T6c personne ne reste coincé en chemin", coince === 0, coince + " relevés immobiles");
  // retour au calme : tout le monde finit assis à sa place
  for (let k = 0; k < 600; k++) { if (k % 3 === 0) s.maj(Array.from({ length: 6 }, (_, i) => ag("e" + i, "travaille")), [], {}); images(4); }
  const equipe = [...monde.persos.values()].filter((p) => p.equipe);
  verif("T6d au travail, chacun est assis à son poste", equipe.length === 6 && equipe.every(assisASaPlace) && effectif() === 6,
    equipe.map((p) => `${p.id}:${p.pose}`).join(" ") + ` (${effectif()} personnages)`);
  s.arreter();
}
console.log(echecs ? `\n${echecs} test(s) en échec` : "\nTout passe");
process.exit(echecs ? 1 : 0);

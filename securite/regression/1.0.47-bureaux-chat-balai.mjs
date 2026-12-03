// Tests de régression 1.0.47 — le chat et le balai.
// Défaut présent depuis la 1.0.41 : quand le ménage arrivait avec la serpillière ou l'aspirateur à l'image précise où le
// chat venait de se poser sur un bureau (avant de s'y installer), le chat filait vers son panier À PIED, à travers le
// plateau. Il saute maintenant d'abord par terre. Conteneur uniquement, aucun réseau, source lue seule.
// Usage : node 1.0.47-bureaux-chat-balai.mjs <chemin/vers/ui/js/bureaux.js>
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

let reduit = false, rafCb = null;
const mkCtx = () => new Proxy({}, {
  get: (t, k) => k in t ? t[k] : (k === "createLinearGradient" || k === "createRadialGradient") ? () => ({ addColorStop() {} }) : k === "measureText" ? () => ({ width: 40 }) : () => {},
  set: (t, k, v) => { t[k] = v; return true; },
});
class HTMLCanvasElement {
  constructor() { this.width = 0; this.height = 0; this._c = mkCtx(); this.style = {}; }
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

const { creerScene, PATRON, _banc } = await import(pathToFileURL(resolve(process.argv[2])).href);
const { monde, G, BUREAUX, MENAGE, PORTE_PATRON } = _banc;
await new Promise((r) => setTimeout(r, 20));          // les fausses images « chargent »
let ts = performance.now();
const R = Math.random;
let echecs = 0;
const verif = (nom, ok, detail) => { if (!ok) echecs++; console.log((ok ? "OK    " : "ECHEC ") + nom + (detail ? " — " + detail : "")); };
const scene = async () => { const s = creerScene(new HTMLCanvasElement()); await new Promise((r) => setTimeout(r, 0)); return s; };
const COUL = ["#E5484D", "#2E9E57", "#5B6CB8", "#E8A33D", "#B57BE0", "#17A2B8"];
const ag = (id, etat, extra = {}) => ({ id, nom: id.toUpperCase(), couleur: COUL[id.charCodeAt(0) % 6], perso: {}, run: { etat, tache: "Tâche de " + id, etapes: ["étape 1"] }, ...extra });
const patron = () => monde.persos.get(PATRON.id);
const menage = () => monde.persos.get(MENAGE.id);
const perso = (id) => monde.persos.get("e:" + id);
const nomDe = (i) => G.noeuds[i]?.nom;
const surUnBureau = (p) => BUREAUX.some(({ boite: [x0, , x1, y1] }) => p.x > x0 + 4 && p.x < x1 - 4 && p.y > y1 - 62 && p.y < y1 - 0.5);
const assisASaPlace = (p) => p.pose === "assis" && !p.chemin && !p.file.length && p.noeud === G.idx["siege" + p.bureau];
const dansSonBureau = (p) => p.alpha === 0 && !p.chemin && !p.file.length && p.noeud === G.idx["patron-dedans"];
/** Une image (0,1 s de scène). obs(i) : appelée après chaque image ; renvoie true pour s'arrêter. */
function images(n, maj, obs) {
  for (let i = 0; i < n; i++) {
    if (maj && i % 4 === 0) maj();
    ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts);
    if (obs && obs(i)) return i;
  }
  return n;
}



const minou = () => monde.persos.get("chat");
const auNoeud = (c) => { const n = G.noeuds[c.noeud]; return Math.hypot(c.x - n.x, c.y - n.y) <= 3; };

// Générateur à graine : les mêmes tirages à chaque passage, donc les mêmes scènes.
function mulberry(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

{ // CB1 : 15 scènes de 20 000 images, tirages fixés. Avant la 1.0.47, les scènes 6, 11, 14 et 15 montraient le chat à pied
  //       sur un plateau (trois images chacune) : le balai arrivait à l'image où il venait de se poser.
  const E = ["en_attente", "en_attente", "travaille", "termine", "besoin_aide", "en_attente", "erreur", "en_attente"];
  let aPied = 0, fuites = 0, nonFini = 0; const fautives = [];
  for (let graine = 1; graine <= 15; graine++) {
    Math.random = mulberry(graine);
    _banc.vider();
    const s = await scene();
    const eq = () => Array.from({ length: 6 }, (_, i) => ag("e" + i, E[(Math.random() * E.length) | 0]));
    let equipe = eq(), ici = 0, fuyait = false;
    s.maj(equipe, [], {}, { tour: "ok" }); s.demarrer();
    for (let k = 0; k < 20000; k++) {
      if (k % 400 === 0) equipe = eq();
      if (k % 4 === 0) s.maj(equipe, [], {}, { tour: "ok" });
      ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts);
      const c = minou();
      if (!Number.isFinite(c.x) || !Number.isFinite(c.y)) nonFini++;
      if (c.chemin && surUnBureau(c)) { aPied++; ici++; }
      if (c.fuite && !fuyait) fuites++;
      fuyait = Boolean(c.fuite);
    }
    s.arreter();
    if (ici) fautives.push(graine);
  }
  Math.random = R;
  verif("CB1 le balai approche : le chat file au panier, sans jamais traverser un bureau à pied (15 scènes à tirages fixés)",
    aPied === 0 && nonFini === 0 && fuites >= 10, `à pied sur un bureau=${aPied}${fautives.length ? " (scènes " + fautives.join(", ") + ")" : ""} ; ${fuites} fuites devant le balai`);
}

console.log(echecs ? `\n${echecs} test(s) en échec` : "\nTout passe");
process.exit(echecs ? 1 : 0);

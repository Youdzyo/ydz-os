// Tests de régression 1.0.44 — le chat ne traverse plus un bureau à pied.
// Défaut de la 1.0.39 (essai C2, une fois sur huit environ) : interrompu en plein bond vers un bureau — le patron
// arrivait pour aider l'agent —, le chat se posait sur le plateau sans y être installé, puis repartait à pied à travers
// le bureau. Il redescend maintenant d'un bond. Conteneur uniquement, aucun réseau, source lue seule.
// Usage : node 1.0.44-bureaux-chat.mjs <chemin/vers/ui/js/bureaux.js>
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

{ // CH1 : le patron arrive pendant le bond du chat vers ce bureau → le chat redescend d'un bond, jamais à pied sur le plateau
  let reproduits = 0, aPied = 0, redescendus = 0, installe = 0;
  for (let essai = 0; essai < 6; essai++) {
    _banc.vider(); Math.random = () => 0.5;
    const s = await scene(); let etat = "en_attente";
    const maj = () => s.maj([ag("a", etat)], [], {});
    maj(); s.demarrer(); images(20, maj);
    monde.salirApres = 1e9; monde.repasApres = 1e9;
    const c = minou();
    c.dodo = false; c.pose = "debout"; c.noeud = G.idx["c1"]; c.x = G.noeuds[c.noeud].x; c.y = G.noeuds[c.noeud].y; c.file = []; c.chemin = null; c.vol = null;
    monde.envie = "bureau"; c.prochain = 0;
    let enVol = false;
    images(400, maj, () => { if (c.vol && c.poste) { enVol = true; return true; } return false; });      // il vient de bondir vers le bureau
    if (!enVol) { s.arreter(); continue; }
    images(essai % 3, maj);                                     // à différents instants du bond
    etat = "erreur"; maj();                                     // l'agent est coincé : le patron sort et vient à ce bureau
    let pose = false;
    images(260, maj, () => {
      if (c.chemin && surUnBureau(c)) aPied++;
      if (!c.vol && !pose) { pose = true; if (c.sur < 0 && !auNoeud(c)) reproduits++; if (c.sur >= 0) installe++; }
      return false;
    });
    if (c.sur < 0 && (auNoeud(c) || c.chemin || c.dodo || c.vol)) redescendus++;
    s.arreter();
  }
  Math.random = R;
  verif("CH1 interrompu en plein bond par l'arrivée du patron : il redescend d'un bond, jamais à pied sur un bureau",
    reproduits >= 3 && aPied === 0 && redescendus >= reproduits, `cas reproduit ${reproduits} fois ; posé sans s'installer puis redescendu ${redescendus} fois ; images à pied sur un bureau : ${aPied}`);
}
{ // CH2 : endurance — 60 000 images d'états qui tournent : jamais à pied sur un bureau, jamais coincé, toujours à sa place une fois sur un bureau
  const { CHAT_BUREAU } = _banc;
  const E = ["en_attente", "en_attente", "travaille", "termine", "besoin_aide", "en_attente", "erreur", "en_attente"];
  let aPied = 0, horsCase = 0, coince = 0, bureaux = 0, nonFini = 0, fige = null, etaitSur = -1;
  for (let tour = 0; tour < 3; tour++) {
    _banc.vider();
    const s = await scene();
    const eq = () => Array.from({ length: 6 }, (_, i) => ag("e" + i, E[(Math.random() * E.length) | 0]));
    let equipe = eq();
    s.maj(equipe, [], {}, { tour: "ok" }); s.demarrer();
    for (let k = 0; k < 20000; k++) {
      if (k % 400 === 0) equipe = eq();
      if (k % 4 === 0) s.maj(equipe, [], {}, { tour: "ok" });
      ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts);
      const c = minou();
      if (!Number.isFinite(c.x) || !Number.isFinite(c.y)) nonFini++;
      if (c.chemin && surUnBureau(c)) aPied++;
      if (c.sur >= 0 && !c.vol) { const [bx, by] = CHAT_BUREAU[c.sur]; if (Math.abs(c.x - bx) > 1 || Math.abs(c.y - by) > 1) horsCase++; }
      if (c.chemin) { if (fige && fige.x === c.x && fige.y === c.y) { if (++fige.n > 40) coince++; } else fige = { x: c.x, y: c.y, n: 0 }; } else fige = null;
      if (etaitSur < 0 && c.sur >= 0) bureaux++; etaitSur = c.sur;
    }
    s.arreter();
  }
  verif("CH2 60 000 images : jamais à pied sur un bureau, jamais coincé, bien posé quand il y est", aPied === 0 && horsCase === 0 && coince === 0 && nonFini === 0 && bureaux >= 2,   // 1.0.47 : le nombre de visites est aléatoire (4 à 12 observées) ; « >= 5 » échouait une fois sur vingt sans défaut réel
    `à pied sur un bureau=${aPied}, hors de sa place=${horsCase}, coincé=${coince} ; ${bureaux} visites de bureau`);
}
{ // CH3 : il vient toujours se frotter aux jambes de quelqu'un qui se tient debout (ici, le patron venu aider un agent)
  let frottes = 0, aPied = 0;
  for (let essai = 0; essai < 3; essai++) {
    _banc.vider(); Math.random = () => 0.5;
    const s = await scene();
    const maj = () => s.maj([ag("a", "erreur"), ag("b", "en_attente")], [], {});
    maj(); s.demarrer();
    monde.salirApres = 1e9; monde.repasApres = 1e9;
    images(400, maj, () => { const p = patron(); return p.alpha === 1 && !p.chemin && !p.file.length && p.mission; });      // le patron est à côté de l'agent
    const c = minou();
    c.dodo = false; c.pose = "debout"; c.noeud = G.idx["c2"]; c.x = G.noeuds[c.noeud].x; c.y = G.noeuds[c.noeud].y; c.file = []; c.chemin = null; c.vol = null;
    monde.envie = "frotte"; c.prochain = 0;
    let vu = false;
    images(500, maj, () => { if (c.chemin && surUnBureau(c)) aPied++; if (c.frotte) vu = true; return vu && !c.frotte; });
    if (vu) frottes++;
    s.arreter();
  }
  Math.random = R;
  verif("CH3 il se frotte toujours aux jambes de quelqu'un debout, sans passer sur un bureau", frottes === 3 && aPied === 0, `${frottes} fois sur 3`);
}
console.log(echecs ? `\n${echecs} test(s) en échec` : "\nTout passe");
process.exit(echecs ? 1 : 0);

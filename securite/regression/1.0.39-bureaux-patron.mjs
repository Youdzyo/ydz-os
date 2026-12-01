// Tests de régression 1.0.39 — le patron (Claude) sort de son bureau, par la porte sous l'horloge, pour aider
// l'agent coincé, puis y retourne. Conteneur uniquement, aucun réseau, source lue seule.
// Usage : node 1.0.39-bureaux-patron.mjs <chemin/vers/ui/js/bureaux.js>
// (Les tests 1.0.38 — volume hostile, données malformées, endurance, personne sur un bureau — restent valables
// et tournent aussi sur ce moteur : le patron y circule en permanence.)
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

const { creerScene, entraide, PATRON, PERSONNAGES, _banc } = await import(pathToFileURL(resolve(process.argv[2])).href);
const { monde, G, BUREAUX } = _banc;
await new Promise((r) => setTimeout(r, 20));          // les fausses images « chargent »
let ts = performance.now();
const ag = (id, etat, extra = {}) => ({ id, nom: id, couleur: "#5AA9E6", perso: {}, run: { etat }, ...extra });
const R = Math.random;
let echecs = 0;
const verif = (nom, ok, detail) => { if (!ok) echecs++; console.log((ok ? "OK    " : "ECHEC ") + nom + (detail ? " — " + detail : "")); };
const surUnBureau = (p) => BUREAUX.some(({ boite: [x0, , x1, y1] }) => p.x > x0 + 4 && p.x < x1 - 4 && p.y > y1 - 62 && p.y < y1 - 0.5);
const scene = async () => { const s = creerScene(new HTMLCanvasElement()); await new Promise((r) => setTimeout(r, 0)); return s; };
const patron = () => monde.persos.get(PATRON.id);
const noeud = (nom) => G.idx[nom];
const nomDe = (i) => G.noeuds[i]?.nom;
const dansSonBureau = (p) => p.alpha === 0 && !p.chemin && !p.file.length && p.noeud === noeud("patron-dedans");

// Suivi du patron image par image : ce qu'on veut pouvoir affirmer sur tout un trajet.
const suivi = () => ({ porteMax: 0, dansPorte: 0, surBureau: 0, nonFini: 0, visibleDedansPorteFermee: 0, rentre: 0 });
function images(n, maj, s = null) {
  for (let i = 0; i < n; i++) {
    if (maj && i % 4 === 0) maj();
    ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts);
    const p = patron();
    if (s && p) {
      s.porteMax = Math.max(s.porteMax, monde.porteP);
      if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) s.nonFini++;
      if (p.alpha !== 0 && surUnBureau(p)) s.surBureau++;
      if (p.alpha !== 0 && p.x > 1440) { s.dansPorte++; if (monde.porteP < 0.5) s.visibleDedansPorteFermee++; }
      if (dansSonBureau(p)) s.rentre++;
    }
  }
}

verif("P0 le patron est l'un des 24 personnages, hors des personnages par défaut", Number.isInteger(PATRON.sprite) && PATRON.sprite >= 0 && PATRON.sprite < PERSONNAGES.length
  && PATRON.nom === "Claude" && ![11, 0, 15, 6, 17, 21].includes(PATRON.sprite), `personnage ${PATRON.sprite} « ${PERSONNAGES[PATRON.sprite]?.nom} »`);

{ // P1 : un agent de la colonne de droite est coincé -> le patron sort par sa porte, se place à sa droite, puis rentre
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let etatB = "besoin_aide";
  const maj = () => s.maj([ag("a", "travaille"), ag("b", etatB), ag("c", "travaille")], [], {});
  maj();
  verif("P1a au départ, il est dans son bureau, invisible, porte fermée", patron() && patron().alpha === 0 && patron().noeud === noeud("patron-dedans") && monde.porteP === 0);
  s.demarrer();
  const aller = suivi(); images(70, maj, aller);
  const p = patron(), b = monde.persos.get("e:b");
  verif("P1b il est arrivé à droite de l'agent coincé", p.alpha === 1 && !p.chemin && p.noeud === noeud("patron1") && monde.occupe.patron1 === PATRON.id, `nœud=${nomDe(p.noeud)} alpha=${p.alpha}`);
  verif("P1c la porte s'est ouverte pour le laisser passer, puis refermée derrière lui", aller.porteMax === 1 && aller.dansPorte > 0 && aller.visibleDedansPorteFermee === 0 && monde.porteP === 0,
    `ouverture max=${aller.porteMax}, images dans l'embrasure=${aller.dansPorte}, dont porte fermée=${aller.visibleDedansPorteFermee}`);
  verif("P1d jamais sur un bureau, positions toujours finies", aller.surBureau === 0 && aller.nonFini === 0);
  let seParlent = false, bulles = new Set();
  for (let i = 0; i < 170; i++) { images(1, null); if (i % 4 === 0) maj(); if (b.dir === "droite" && p.dir === "gauche") seParlent = true; if (b.bulle) bulles.add(b.bulle.icone); if (p.bulle) bulles.add("patron:" + p.bulle.icone); }
  verif("P1e ils se font face et se parlent", seParlent && bulles.has("?") && bulles.has("patron:…"), [...bulles].join(" "));
  etatB = "en_attente";
  const retour = suivi(); images(90, maj, retour);
  verif("P1f l'agent n'a plus besoin d'aide : le patron est rentré, la porte est refermée, la place est rendue",
    dansSonBureau(patron()) && monde.porteP === 0 && !monde.occupe.patron1 && retour.porteMax === 1 && retour.surBureau === 0, `nœud=${nomDe(patron().noeud)} alpha=${patron().alpha} porte=${monde.porteP}`);
  s.arreter(); Math.random = R;
}
{ // P2 : un agent de la colonne de gauche -> par le couloir du haut et l'allée centrale, jusqu'à sa droite
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene();
  const maj = () => s.maj([ag("a", "erreur"), ag("b", "travaille"), ag("c", "travaille"), ag("d", "travaille"), ag("e", "travaille")], [], {});
  maj(); s.demarrer();
  const v = suivi(); images(160, maj, v);
  const p = patron();
  verif("P2 colonne de gauche : arrivé à droite de l'agent, sans marcher sur un bureau", p.alpha === 1 && !p.chemin && p.noeud === noeud("patron0") && v.surBureau === 0 && v.nonFini === 0, `nœud=${nomDe(p.noeud)}`);
  s.arreter(); Math.random = R;
}
{ // P3 : deux agents coincés -> l'erreur d'abord ; une fois réglée, il va voir l'autre sans repasser par son bureau
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let eD = "erreur";
  const maj = () => s.maj([ag("a", "travaille"), ag("b", "travaille"), ag("c", "besoin_aide"), ag("d", eD)], [], {});
  maj(); s.demarrer();
  images(110, maj);
  const premier = nomDe(patron().noeud);
  eD = "travaille";
  const v = suivi(); images(170, maj, v);
  verif("P3a l'erreur passe avant la question", premier === "patron3" && entraide([ag("a", "besoin_aide"), ag("b", "erreur")]).bloque === 1, "premier arrêt : " + premier);
  verif("P3b puis il va voir le second, sans repasser par son bureau", nomDe(patron().noeud) === "patron2" && patron().alpha === 1 && v.rentre === 0 && v.surBureau === 0, "second arrêt : " + nomDe(patron().noeud));
  s.arreter(); Math.random = R;
}
{ // P4 : un collègue en visite se tient à la place où le patron doit venir -> il la laisse
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let eA = "en_attente";
  const maj = () => s.maj([ag("a", eA), ag("b", "en_attente"), ag("c", "en_attente")], [], {});
  maj(); s.demarrer(); images(4, maj);
  const c = monde.persos.get("e:c");
  c.pose = "debout"; c.file = []; c.x = G.noeuds[noeud("aide0")].x; c.y = G.noeuds[noeud("aide0")].y; c.noeud = noeud("aide0"); c.poste = "aide0"; monde.occupe.aide0 = c.id;
  eA = "besoin_aide";
  images(190, maj);
  verif("P4 le collègue a laissé la place et est retourné s'asseoir, le patron est là", !monde.occupe.aide0 && monde.occupe.patron0 === PATRON.id && patron().noeud === noeud("patron0") && c.pose === "assis" && c.noeud === noeud("siege2"),
    `occupant=${monde.occupe.patron0}, « aide0 »=${monde.occupe.aide0} ; collègue=${c.pose}@${nomDe(c.noeud)}`);
  s.arreter(); Math.random = R;
}
{ // P5 : image fixe (mouvement réduit) -> le patron est posé à côté de l'agent coincé ; rien ne s'accumule
  _banc.vider(); reduit = true;
  const s = await scene();
  s.maj([ag("a", "travaille"), ag("b", "erreur")], [], {});
  const p = patron();
  const pose = p.alpha === 1 && p.noeud === noeud("patron1");
  for (let k = 0; k < 2000; k++) s.maj([ag("x" + k, k % 2 ? "besoin_aide" : "travaille"), ag("y" + (k >> 1), k % 3 ? "erreur" : "termine")], [{ nom: "d" + k }], {});
  const patrons = [...monde.persos.values()].filter((q) => q.patron).length;
  s.maj([ag("a", "travaille"), ag("b", "travaille")], [], {});
  verif("P5a image fixe : posé à côté de l'agent coincé", pose);
  verif("P5b un seul patron après 2000 mises à jour, et de retour dans son bureau quand tout va bien", patrons === 1 && monde.persos.size <= 6 && dansSonBureau(patron()),
    `patrons=${patrons}, personnages=${monde.persos.size}`);
  reduit = false;
}
{ // P6 : retour sur la page après une longue pause -> il est dans son bureau, et il en ressort s'il y a quelqu'un à aider
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene();
  const maj = () => s.maj([ag("a", "travaille"), ag("b", "besoin_aide")], [], {});
  maj(); s.demarrer(); images(60, maj);
  _banc.remettreEnPlace();
  const cache = dansSonBureau(patron()) && monde.porteP === 0 && Object.keys(monde.occupe).length === 0;
  images(60, maj);
  verif("P6 remis en place puis ressorti", cache && patron().alpha === 1 && patron().noeud === noeud("patron1"), `caché=${cache} puis nœud=${nomDe(patron().noeud)}`);
  s.arreter(); Math.random = R;
}
{ // P7 : données hostiles -> personne ne peut se faire passer pour le patron, ni le faire disparaître
  _banc.vider(); Math.random = () => 0.5; let err = null;
  const s = await scene();
  const eq = [{ id: "patron", nom: "patron", patron: true, run: { etat: "erreur" } }, { id: PATRON.id, nom: "Claude", couleur: "#000000", perso: { sprite: PATRON.sprite }, run: { etat: "besoin_aide" } }, null, 7];
  const di = [{ nom: "patron" }, { nom: "Claude", patron: true }, { nom: PATRON.id, termine: true }];
  try { s.maj(eq, di, {}); s.demarrer(); for (let i = 0; i < 300; i++) { images(1, null); if (i % 10 === 0) s.maj(i % 20 ? eq : [], i % 30 ? di : [], {}); } } catch (e) { err = e.message; }
  const patrons = [...monde.persos.values()].filter((q) => q.patron);
  verif("P7 un seul patron, intact, aucune exception", !err && patrons.length === 1 && patrons[0].id === PATRON.id && patrons[0].nom === "Claude" && patrons[0].sprite === PATRON.sprite
    && [...monde.persos.values()].every((q) => Number.isFinite(q.x) && Number.isFinite(q.y)), err || `patrons=${patrons.length}, personnages=${monde.persos.size}`);
  s.arreter(); Math.random = R;
}
{ // P8 : endurance — les états tournent sans arrêt ; le patron n'est jamais sur un bureau, jamais coincé, et finit chez lui
  _banc.vider();
  const s = await scene();
  const E = ["en_attente", "travaille", "termine", "besoin_aide", "erreur", "travaille", "en_attente"];
  let surBureau = 0, coince = 0, visibleDedansPorteFermee = 0, sorties = 0, etait = true, fige = null;
  s.maj([], [], {}); s.demarrer();
  for (let k = 0; k < 6000; k++) {
    if (k % 25 === 0) s.maj(Array.from({ length: 6 }, (_, i) => ag("e" + i, E[(Math.random() * E.length) | 0])), [], {});
    ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts);
    const p = patron();
    if (p.alpha !== 0 && surUnBureau(p)) surBureau++;
    if (p.alpha !== 0 && p.x > 1440 && monde.porteP < 0.5) visibleDedansPorteFermee++;
    if (p.chemin) { if (fige && fige.x === p.x && fige.y === p.y) { if (++fige.n > 40) coince++; } else fige = { x: p.x, y: p.y, n: 0 }; } else fige = null;
    const chezLui = p.alpha === 0; if (etait && !chezLui) sorties++; etait = chezLui;
  }
  for (let k = 0; k < 400; k++) { if (k % 4 === 0) s.maj(Array.from({ length: 6 }, (_, i) => ag("e" + i, "travaille")), [], {}); ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts); }
  verif("P8a endurance : jamais sur un bureau, jamais coincé, jamais vu à travers une porte fermée", surBureau === 0 && coince === 0 && visibleDedansPorteFermee === 0,
    `${sorties} sorties ; sur un bureau=${surBureau}, coincé=${coince}, porte fermée=${visibleDedansPorteFermee}`);
  verif("P8b tout le monde travaille : il est rentré, porte fermée", dansSonBureau(patron()) && monde.porteP === 0 && sorties >= 2,
    `sorties=${sorties}, nœud=${nomDe(patron().noeud)}, alpha=${patron().alpha}, porte=${monde.porteP}`);
  s.arreter();
}
console.log(echecs ? `\n${echecs} test(s) en échec` : "\nTout passe");
process.exit(echecs ? 1 : 0);

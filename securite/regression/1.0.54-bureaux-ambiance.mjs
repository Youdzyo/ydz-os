// Tests de régression 1.0.54 — l'ambiance des Bureaux : la vraie météo à la fenêtre, les décors de saison, la scène qui
// reflète la tour (chaleur, mise à jour en attente, sauvegarde en cours). Conteneur uniquement, aucun réseau, source lue seule.
// La scène note dans monde.dessine ce que sa dernière image a montré : c'est ce qu'on vérifie ici.
// Usage : node 1.0.54-bureaux-ambiance.mjs <chemin/vers/ui/js/bureaux.js>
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

const { creerScene, _banc } = await import(pathToFileURL(resolve(process.argv[2])).href);
const { PAROLES } = await import(pathToFileURL(resolve(process.argv[2], "../bureaux-paroles.js")).href);
const { monde, G, DECOR, LUTINS, AMPOULES, boiteLutin, ambiance, saison, lireCiel, lireSignes } = _banc;
await new Promise((r) => setTimeout(r, 20));          // les fausses images « chargent »
let ts = performance.now();
let echecs = 0;
const verif = (nom, ok, quoi, detail) => { if (!ok) echecs++; console.log((ok ? "OK    " : "ECHEC ") + nom + " — " + quoi + (!ok && detail ? " [" + detail + "]" : "")); };
const scene = async () => { const s = creerScene(new HTMLCanvasElement()); await new Promise((r) => setTimeout(r, 0)); return s; };
const ag = (id, etat) => ({ id, nom: id.toUpperCase(), couleur: "#5AA9E6", perso: {}, run: { etat, tache: "Tâche de " + id, etapes: ["étape 1"] } });
const EQ = [ag("a", "en_attente"), ag("b", "travaille"), ag("c", "en_attente"), ag("d", "termine")];
/** n images (0,1 s de scène chacune) ; obs(i) après chacune. */
function images(n, obs) { for (let i = 0; i < n; i++) { ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts); if (obs) obs(i); } }
const D = () => monde.dessine;
const METEO = { clair: "Ciel dégagé", nuages: "Couvert", brouillard: "Brouillard", pluie: "Pluie", forte: "Forte pluie", orage: "Orage", neige: "Neige" };
async function nouvelle(ctx, reglages = { theme: "jour" }) {
  _banc.vider();
  const s = await scene();
  s.maj(EQ, [], reglages, { tour: "ok", ...ctx });
  s.demarrer();
  return { s, maj: (c, r = reglages) => s.maj(EQ, [], r, { tour: "ok", ...c }) };
}
// l'ambiance d'avant la 1.0.54, recopiée telle quelle : la référence « sans météo »
function ancienne(reglages, d) {
  const h = d.getHours() + d.getMinutes() / 60, theme = reglages?.theme;
  let mode = h >= 20 || h < 6.5 ? "nuit" : h < 8.5 ? "aube" : h >= 18 ? "soir" : "jour";
  if (theme === "jour") mode = "jour"; else if (theme === "nuit") mode = "nuit";
  return { mode, neige: d.getMonth() === 11 };
}

{ // A1 : sans météo connue, l'ambiance est celle d'avant (toutes les demi-heures, décembre et juillet, thème auto/jour/nuit)
  let diff = [];
  for (const mois of [11, 6, 0]) for (const theme of [undefined, "auto", "jour", "nuit", { x: 1 }]) for (let m = 0; m < 1440; m += 30) {
    const d = new Date(2026, mois, 6, Math.floor(m / 60), m % 60), a = ambiance({ theme }, lireCiel({}), d), b = ancienne({ theme }, d);
    if (a.mode !== b.mode || a.neige !== b.neige || a.meteo !== "") diff.push(`${mois}/${m}/${theme}`);
  }
  verif("A1", !diff.length, "sans météo : jour/nuit à l'heure et neige en décembre, exactement comme avant", diff.slice(0, 4).join(" "));
}
{ // A2 : sans météo, la scène ne montre ni pluie, ni nuages, ni brouillard, ni soleil ; la neige de décembre seulement en décembre
  const { s } = await nouvelle({});
  images(30);
  const d = D(), dec = new Date().getMonth() === 11;
  verif("A2", d.meteo === "" && !d.gouttes && !d.nuages && !d.brouillard && !d.soleil && !d.eclair && d.flocons === (dec ? 46 : 0),
    "sans météo : aucun effet nouveau dans les vitres", JSON.stringify(d));
  s.detruire();
}
{ // A3 : chaque météo allume son effet, et pas les autres (de jour) ; l'orage fait des éclairs, la pluie forte non
  const attendu = { clair: { soleil: true }, nuages: { nuages: 5 }, brouillard: { brouillard: true }, pluie: { gouttes: 42, nuages: 3 },
    forte: { gouttes: 60, nuages: 4 }, orage: { gouttes: 60, nuages: 4, eclair: true }, neige: { flocons: 46, nuages: 3 } };
  const fautes = [];
  for (const [me, texte] of Object.entries(METEO)) {
    const { s } = await nouvelle({ meteo: { texte, icone: "sun", vent: 20 } });
    let eclairs = 0;
    images(450, () => { if (D().eclair) eclairs++; });       // 45 s de scène : au moins un éclair d'orage (un toutes les 7 à 16 s)
    const d = D(), e = attendu[me];
    const vu = { soleil: d.soleil, nuages: d.nuages, brouillard: d.brouillard, gouttes: d.gouttes, flocons: d.flocons, eclair: eclairs > 0 };
    const voulu = { soleil: false, nuages: 0, brouillard: false, gouttes: 0, flocons: 0, eclair: false, ...e };
    if (d.meteo !== me || JSON.stringify(vu) !== JSON.stringify(voulu)) fautes.push(`${me} : ${JSON.stringify(vu)}`);
    s.detruire();
  }
  verif("A3", !fautes.length, "chaque météo (texte d'Open-Meteo) : son effet seul", fautes.join(" | "));
}
{ // A4 : de nuit, ciel clair : lune et étoiles ; nuages : la lune seule ; pluie : ni l'une ni les autres ; jamais de soleil
  const r = [];
  for (const [me, lune, etoiles] of [["clair", true, true], ["nuages", true, false], ["pluie", false, false], ["", true, true]]) {
    const { s } = await nouvelle(me ? { meteo: { texte: METEO[me] } } : {}, { theme: "nuit" });
    images(5);
    if (D().mode !== "nuit" || D().lune !== lune || D().etoiles !== etoiles || D().soleil) r.push(`${me || "inconnue"} : ${JSON.stringify(D())}`);
    s.detruire();
  }
  verif("A4", !r.length, "la nuit : lune et étoiles selon le ciel", r.join(" | "));
}
{ // A5 : l'icône sert quand le texte est inconnu ; la neige suit la météo (pas de neige en décembre s'il fait beau, de la neige en juillet s'il neige)
  const c = (m) => lireCiel({ meteo: m }).meteo;
  const ok = c({ texte: "??", icone: "cloud-rain" }) === "pluie" && c({ icone: "cloud-lightning" }) === "orage" && c({ icone: "moon" }) === "clair"
    && c({ texte: "Brouillard givrant" }) === "brouillard" && c({ texte: "Fortes averses" }) === "forte";
  const dec = ambiance({}, lireCiel({ meteo: { texte: "Ciel dégagé" } }), new Date(2026, 11, 6, 12)), juil = ambiance({}, lireCiel({ meteo: { texte: "Neige" } }), new Date(2026, 6, 6, 12));
  verif("A5", ok && !dec.neige && juil.neige, "icône en secours du texte ; la neige pilotée par la météo connue", JSON.stringify({ dec, juil }));
}
{ // A6 : jour et nuit suivent le lever et le coucher du soleil s'ils sont donnés (sinon l'heure)
  const ciel = lireCiel({ soleil: { lever: "08:30", coucher: "17:10" } });
  const m = (h, mn) => ambiance({}, ciel, new Date(2026, 11, 6, h, mn)).mode;
  const vu = [m(7, 50), m(8, 10), m(10, 30), m(12, 0), m(16, 30), m(17, 50), m(18, 30), m(19, 0), m(23, 0)].join(",");
  const mal = ["25:00", "8h", null, 1700, "17:10"].map((v) => lireCiel({ soleil: { lever: v, coucher: "17:10" } }).lever);
  const inverse = lireCiel({ soleil: { lever: "17:10", coucher: "08:30" } });
  verif("A6", vu === "nuit,aube,jour,jour,soir,soir,nuit,nuit,nuit" && mal.slice(0, 4).every((v) => v === null) && inverse.lever === null,
    "lever 8 h 30, coucher 17 h 10 : nuit, aube, jour, soir, nuit ; heures mal formées ou inversées ignorées", vu);
}

// ---------------------------------------------------------------------------------------------------- saisons
{ // S1 : la saison suit la date ; le réglage (mode démo) la force, liste fermée
  const s = (mo, j, r) => saison(r, new Date(2026, mo, j, 12));
  const vu = [s(11, 1), s(11, 31), s(9, 14), s(9, 15), s(10, 2), s(10, 3), s(2, 19), s(2, 20), s(5, 20), s(5, 21), s(8, 22), s(8, 23), s(0, 15),
    s(6, 1, { saison: "noel" }), s(6, 1, { saison: "<script>" }), s(6, 1, { saison: ["noel"] })].join(",");
  verif("S1", vu === "noel,noel,,halloween,halloween,,,printemps,printemps,ete,ete,,,noel,ete,ete", "les dates des saisons, et le forçage", vu);
}
// le réseau des allées : chaque tronçon, avec la file de chacun (voie)
const troncons = G.noeuds.flatMap((n, i) => n.v.filter((v) => v.n > i).map((v) => [n, G.noeuds[v.n], v.voie]));
const distSeg = (px, py, [a, b]) => { const dx = b.x - a.x, dy = b.y - a.y, l = dx * dx + dy * dy, u = l ? Math.max(0, Math.min(1, ((px - a.x) * dx + (py - a.y) * dy) / l)) : 0; return Math.hypot(px - a.x - u * dx, py - a.y - u * dy); };
/** distance d'un rectangle [x0, y0, x1, y1] à un tronçon (on sonde le bord et l'intérieur du rectangle) */
function distRect(r, seg) {
  let m = Infinity;
  for (let i = 0; i <= 8; i++) for (let j = 0; j <= 8; j++) m = Math.min(m, distSeg(r[0] + (r[2] - r[0]) * i / 8, r[1] + (r[3] - r[1]) * j / 8, seg));
  // et l'inverse : les points du tronçon dans le rectangle
  for (let k = 0; k <= 40; k++) { const x = seg[0].x + (seg[1].x - seg[0].x) * k / 40, y = seg[0].y + (seg[1].y - seg[0].y) * k / 40; if (x >= r[0] && x <= r[2] && y >= r[1] && y <= r[3]) return 0; }
  return m;
}
// où l'on peut se tenir : chaque nœud et des points le long de chaque tronçon, dans les deux files
const places = [];
for (const [a, b, voie] of troncons) for (let k = 0; k <= 20; k++) for (const s of voie ? [-1, 1] : [0]) {
  const x = a.x + (b.x - a.x) * k / 20, y = a.y + (b.y - a.y) * k / 20, h = Math.abs(b.x - a.x) >= Math.abs(b.y - a.y);
  places.push([x + (h ? 0 : s * voie), y + (h ? s * voie : 0)]);
}
const corpsEn = ([x, y]) => [x - 32, y - 150, x + 32, y];       // un personnage debout (le plus grand fait ~148 px avec la perspective)
const coupe = (r, q) => r[0] < q[2] && q[0] < r[2] && r[1] < q[3] && q[1] < r[3];
{ // S2 : les accessoires de chaque saison (et le colis) sont hors des allées et ne cachent personne
  const c = DECOR.coin, g = DECOR.guirlande;
  const objets = {
    noel: [["sapin", boiteLutin("sapin", c.x, c.y), "sol"], ...g.troncons.map(([a, b], i) => ["guirlande" + i, [a - 5, g.y - 3, b + 5, g.y + g.creux + 12], "dessus"])],
    halloween: [["citrouille", boiteLutin("citrouille", c.x, c.y), "sol"]],
    ete: [["ventilo", boiteLutin("ventilo", c.x, c.y), "sol"]],
    printemps: DECOR.fleurs.map(([x, y], i) => ["fleur" + i, [x - 7, y - 7, x + 7, y + 7], "fond"]),
    maj: [["colis", boiteLutin("colis", DECOR.colis.x, DECOR.colis.y), "sol"]],
  };
  const fautes = [];
  for (const [quand, liste] of Object.entries(objets)) for (const [nom, r, ou] of liste) {
    // hors des allées : sa base (le sol qu'il occupe, ~16 px de profondeur) à plus de (file + 6 px) de chaque tronçon
    const base = ou === "sol" ? [r[0], r[3] - 16, r[2], r[3]] : r;
    if (ou !== "fond") for (const seg of troncons) { const d = distRect(base, seg); if (d <= seg[2] + 6) { fautes.push(`${quand}/${nom} sur ${seg[0].nom}–${seg[1].nom} (${d.toFixed(0)} px)`); break; } }
    // ne cache personne : dessiné devant (base plus basse que les pieds, ou par-dessus tout) ET au même endroit
    if (ou !== "fond") for (const p of places) if ((ou === "dessus" || r[3] > p[1]) && coupe(r, corpsEn(p))) { fautes.push(`${quand}/${nom} cache (${p.map(Math.round)})`); break; }
  }
  verif("S2", !fautes.length, "sapin, guirlande, citrouille, ventilateur, fleurs, colis : hors du réseau, ne cachent personne", fautes.slice(0, 5).join(" | "));
}
{ // S3 : les dessins sont bien formés (lignes de même longueur, couleurs définies)
  const fautes = [];
  for (const [nom, s] of Object.entries(LUTINS)) s.grille.forEach((l, i) => { if (l.length !== s.grille[0].length) fautes.push(`${nom} ligne ${i}`); for (const ch of l) if (ch !== "." && !s.tons[ch]) fautes.push(`${nom} « ${ch} »`); });
  verif("S3", !fautes.length, "dessins des décors bien formés", fautes.join(" | "));
}
{ // S4 : dans la scène, chaque saison pose ses accessoires, et seulement les siens
  const attendu = { noel: "sapin,guirlande", halloween: "citrouille", printemps: "fleurs", ete: "ventilo" }, fautes = [];
  for (const [sa, acc] of Object.entries(attendu)) {
    const { s } = await nouvelle({}, { theme: "jour", saison: sa });
    let pales = new Set(), allumees = new Set();
    images(40, () => { pales.add(D().pales); allumees.add(D().guirlande); });
    const d = D();
    if (d.saison !== sa || d.accessoires !== acc) fautes.push(`${sa} : ${d.accessoires}`);
    if (sa === "ete" && !(pales.has(0) && pales.has(1))) fautes.push("les pales ne tournent pas");
    if (sa !== "ete" && (pales.size !== 1 || !pales.has(-1))) fautes.push(`${sa} : des pales`);
    if (sa === "noel" && allumees.size < 2) fautes.push("la guirlande ne clignote pas");
    if (sa !== "noel" && [...allumees].some((n) => n)) fautes.push(`${sa} : une guirlande`);
    s.detruire();
  }
  verif("S4", !fautes.length, "Noël : sapin et guirlande qui clignote ; Halloween : citrouille ; printemps : fleurs ; été : ventilateur qui tourne", fautes.join(" | "));
}

// ---------------------------------------------------------------------------------------------------- la tour
{ // T1 : la tour chauffe → lueur ; elle refroidit → plus rien (avec 3 °C d'écart, comme les alertes)
  const { s, maj } = await nouvelle({ chaleur: 50 });
  const suite = [];
  for (const [c, tour] of [[50, "ok"], [80, "warn"], [73, "warn"], [70, "ok"], [null, "warn"], [null, "crit"], [null, "ok"], [76, "ok"]]) {
    s.maj(EQ, [], { theme: "jour" }, { tour, chaleur: c }); images(3); suite.push(D().lueur ? 1 : 0);
  }
  verif("T1", suite.join("") === "01101101", "lueur : 50 non, 80 oui, 73 oui, 70 non ; sans température : warn/crit oui, ok non ; 76 oui", suite.join(""));
  s.detruire();
}
{ // T2 : une réplique quand la tour chauffe — une seule, puis plus rien pendant au moins deux minutes et demie
  const { s, maj } = await nouvelle({});
  const phrases = new Set(Array.from({ length: 8 }, (_, n) => PAROLES.chaud(n)));
  let dites = [], avant = new Set();
  images(100);
  const ecoute = () => { for (const p of monde.persos.values()) { const b = p.bulle; if (b?.texte && phrases.has(b.texte) && !avant.has(b)) { avant.add(b); dites.push(monde.t); } } };
  images(300, ecoute);
  const sansChaleur = dites.length;
  s.maj(EQ, [], { theme: "jour" }, { tour: "ok", chaleur: 82 });
  const t0 = monde.t;
  images(1500, () => { ecoute(); if (monde.t - t0 < 140 && monde.t - t0 > 30 && dites.length === 0) {} });
  const premiere = dites[0] - t0, ecart = dites.length > 1 ? dites[1] - dites[0] : Infinity;
  verif("T2", sansChaleur === 0 && dites.length >= 1 && premiere < 20 && ecart >= 150, "« Il fait chaud ici… » : vite, une fois, puis pas avant 150 s",
    `sans chaleur ${sansChaleur}, ${dites.length} réplique(s) en ${(monde.t - t0).toFixed(0)} s, première à ${premiere.toFixed(1)} s, écart ${ecart.toFixed(0)} s`);
  s.maj(EQ, [], { theme: "jour" }, { tour: "ok", chaleur: 40 });
  const n = dites.length; images(3000, ecoute);
  verif("T3", dites.length === n && !D().lueur, "la tour refroidit : la lueur s'éteint, plus de réplique (5 min)", `${dites.length - n} de plus`);
  s.detruire();
}
{ // T4 : mise à jour en attente → colis ; à jour → plus de colis. Sauvegarde → le voyant clignote ; finie → éteint
  const { s, maj } = await nouvelle({});
  const vu = [];
  for (const c of [{}, { maj: true }, { maj: false }, { maj: "true" }, { maj: 1 }]) { maj(c); images(2); vu.push(D().colis ? 1 : 0); }
  let on = 0, off = 0;
  maj({ sauvegarde: true }); images(60, () => { if (D().voyant) on++; else off++; });
  maj({ sauvegarde: false }); let apres = 0; images(30, () => { if (D().voyant) apres++; });
  verif("T4", vu.join("") === "01000", "colis : seulement avec maj === true, et il disparaît une fois à jour", vu.join(""));
  verif("T5", on > 5 && off > 5 && apres === 0, "sauvegarde : le voyant clignote, puis s'éteint", `allumé ${on}, éteint ${off}, après ${apres}`);
  s.detruire();
}
{ // T6 : un seul signe par état — chaud ne pose pas de colis, une sauvegarde n'allume pas la lueur, etc.
  const { s, maj } = await nouvelle({});
  const r = [];
  for (const c of [{ chaleur: 85 }, { maj: true }, { sauvegarde: true }]) { maj(c); images(15); const d = D(); r.push(`${d.lueur ? "L" : ""}${d.colis ? "C" : ""}${d.voyant ? "V" : ""}`); }
  verif("T6", r[0] === "L" && r[1] === "C" && (r[2] === "V" || r[2] === ""), "un signe par état", r.join(" "));
  s.detruire();
}

// ---------------------------------------------------------------------------------------------------- mouvement réduit
{ // R1 : mouvement réduit : une image fixe — pas d'éclair, la guirlande toute allumée, les pales arrêtées, le voyant fixe
  reduit = true;
  const fautes = [];
  for (const [r, c] of [[{ theme: "nuit", saison: "noel" }, { meteo: { texte: "Orage" }, sauvegarde: true }], [{ theme: "jour", saison: "ete" }, { meteo: { texte: "Orage" } }]]) {
    _banc.vider();
    const s = await scene();
    monde.eclairA = 0.05; monde.t = 0.1;                         // même si un éclair était en cours
    s.maj(EQ, [], r, { tour: "ok", ...c });
    s.demarrer();
    const avant = rafCb;
    images(20);
    const d = D();
    if (avant) fautes.push("la boucle d'animation tourne");
    if (d.eclair) fautes.push("éclair");
    if (r.saison === "noel" && (d.guirlande !== AMPOULES.length || !d.voyant)) fautes.push(`guirlande ${d.guirlande}/${AMPOULES.length}, voyant ${d.voyant}`);
    if (r.saison === "ete" && d.pales !== 0) fautes.push("pales " + d.pales);
    if (d.gouttes !== 60) fautes.push("pas de pluie dessinée");
    if ([...monde.persos.values()].some((p) => p.bulle?.texte)) fautes.push("une réplique");
    s.detruire();
  }
  reduit = false;
  verif("R1", !fautes.length, "mouvement réduit : ni éclair ni clignotement ni pales qui tournent, rien qui parle", fautes.join(" | "));
}

// ---------------------------------------------------------------------------------------------------- données hostiles
{ // H1 : des données douteuses ne font jamais d'exception, et ne valent rien
  const piege = new Proxy({}, { get() { throw new Error("piège"); } });
  const geant = "Pluie".repeat(200000);
  const hostiles = [null, undefined, 42, "Pluie", [], [{ texte: "Pluie" }], piege, { texte: geant, icone: geant }, { texte: { toString: () => "Pluie" } },
    { texte: "__proto__", icone: "constructor" }, { texte: "hasOwnProperty" }, { texte: "Pluie", vent: Infinity }, { texte: "Pluie", vent: -1e308 }, { texte: "Pluie", vent: NaN },
    { texte: "Pluie", vent: "999" }, Object.create({ texte: "Orage" })];
  const soleils = [null, piege, "08:00", { lever: geant, coucher: geant }, { lever: "8:00", coucher: "17:00" }, { lever: "08:00\n", coucher: "17:00" }, { lever: 480, coucher: 1020 }];
  const chaleurs = [Infinity, -Infinity, NaN, "90", 1e309, -1e309, { valueOf: () => 90 }, piege, 9e99, [90]];
  let erreur = null, vus = new Set(), ventMax = 0, chaud = 0, maj = 0, sauv = 0;
  try {
    const { s } = await nouvelle({});
    let i = 0;
    for (const meteo of hostiles) for (const soleil of soleils) {
      const c = { meteo, soleil, chaleur: chaleurs[i % chaleurs.length], maj: ["oui", 1, {}, piege][i % 4], sauvegarde: [1, "true", [true]][i % 3] };
      i++;
      s.maj(EQ, [], { theme: "jour", saison: geant }, { tour: "ok", ...c });
      images(2);
      vus.add(monde.ciel.meteo); ventMax = Math.max(ventMax, monde.ciel.vent);
      if (monde.signes.chaud) chaud++; if (monde.signes.maj) maj++; if (monde.signes.sauvegarde) sauv++;
      if (monde.ciel.lever !== null) vus.add("lever");
    }
    s.maj(EQ, [], { theme: "jour" }, { tour: "ok", meteo: piege, soleil: piege, chaleur: piege, maj: piege, sauvegarde: piege });
    images(5);
    s.maj(null, null, null, null);
    images(5);
    s.detruire();
  } catch (e) { erreur = e.message; }
  const meteos = [...vus].filter((v) => v !== "lever").sort().join(",");
  verif("H1", !erreur && meteos === ",pluie" && ventMax === 0 && !chaud && !maj && !sauv && !vus.has("lever"),
    "météo null, chaîne géante, objet, piège, nombre infini, heures mal formées : aucune exception, rien de cru",
    erreur || `météos ${meteos} ; vent max ${ventMax} ; chaud ${chaud} ; maj ${maj} ; sauvegarde ${sauv}`);
  const sg = lireSignes({ chaleur: 80, maj: true, sauvegarde: true }), sg2 = lireSignes(piege);
  verif("H2", sg.chaud && sg.maj && sg.sauvegarde && !sg2.chaud && !sg2.maj && !sg2.sauvegarde, "lireSignes : les vraies valeurs passent, un piège ne donne rien");
}

console.log(echecs ? `\n${echecs} échec(s)` : "\nTout passe");
process.exit(echecs ? 1 : 0);

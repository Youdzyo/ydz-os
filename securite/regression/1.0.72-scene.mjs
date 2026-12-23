// Tests de régression 1.0.72 — « Scène et fun », le moteur : décors et événements datés, chat habillé et d'humeur, bureaux choisis, joueurs en
// visite, bulletin, trophées de fiabilité, règles des trois jeux, ambiances sonores, « saviez-vous », et le coût d'une image.
// Conteneur uniquement, aucun réseau, source lue seule. Hasard à graine fixe (GRAINE=<n> pour varier).
//   node 1.0.72-scene.mjs <chemin/vers/ui/js/bureaux.js> [chemin d'un bureaux.js plus ancien, pour comparer le coût]
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

let graine = Number(process.env.GRAINE) || 72;
Math.random = () => { graine = (graine * 1664525 + 1013904223) % 4294967296; return graine / 4294967296; };
let rafCb = null, reduit = false, traits = 0;
const mkCtx = () => new Proxy({}, {
  get: (t, k) => k in t ? t[k] : (k === "createLinearGradient" || k === "createRadialGradient") ? () => ({ addColorStop() {} }) : k === "measureText" ? () => ({ width: 40 }) : () => { traits++; },
  set: (t, k, v) => { t[k] = v; return true; },
});
const toiles = [], grandes = () => toiles.filter((c) => c.width >= 800).length;      // les bulles et les étiquettes sont plus petites
class HTMLCanvasElement {
  constructor() { this.width = 0; this.height = 0; this._c = mkCtx(); this.style = {}; }
  getContext() { return this._c; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 1500, height: 806 }; }
  setAttribute() {}
}
globalThis.HTMLCanvasElement = HTMLCanvasElement;
globalThis.document = { createElement: () => { const c = new HTMLCanvasElement(); toiles.push(c); return c; } };
globalThis.window = { matchMedia: () => ({ matches: reduit }), devicePixelRatio: 1 };
globalThis.getComputedStyle = () => ({ fontFamily: "sans-serif" });
globalThis.requestAnimationFrame = (cb) => { rafCb = cb; return 1; };
globalThis.cancelAnimationFrame = () => { rafCb = null; };
globalThis.Image = class { set src(_) { this.naturalWidth = 2160; this.naturalHeight = 1968; queueMicrotask(() => this.onload && this.onload()); } };

const url = (rel) => pathToFileURL(resolve(process.argv[2], rel)).href;
const B = await import(pathToFileURL(resolve(process.argv[2])).href);
const D = await import(url("../bureaux-decors.js")), T = await import(url("../bureaux-trophees.js")), A = await import(url("../bureaux-ambiances.js"));
const S = await import(url("../saviez-vous.js"));
globalThis.localStorage ??= { getItem: () => null, setItem() {}, removeItem() {} };
let MJ = null;
try { MJ = await import(url("../mini-jeux.js")); } catch (e) { console.log("(mini-jeux.js : " + e.message + ")"); }
const { creerScene, placesBureaux, _banc } = B, { monde, G, ambiance, saison, lireCiel, JOUEURS, REBORD, humeurChat } = _banc;
await new Promise((r) => setTimeout(r, 20));
let ts = performance.now(), echecs = 0, bons = 0;
const verif = (nom, ok, quoi, detail) => { if (ok) bons++; else echecs++; console.log((ok ? "OK    " : "ECHEC ") + nom + " — " + quoi + (!ok && detail !== undefined ? " [" + (typeof detail === "string" ? detail : JSON.stringify(detail)).slice(0, 900) + "]" : "")); };
const egal = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const ag = (id, etat = "en_attente", place) => ({ id, nom: id.toUpperCase(), couleur: "#5AA9E6", perso: {}, bureau: place === undefined ? {} : { place }, run: { etat, tache: "Tâche " + id, etapes: ["étape"] } });
const EQ = [ag("a"), ag("b", "travaille"), ag("c"), ag("d")];
function images(n, obs, pas = 101) { for (let i = 0; i < n; i++) { ts += pas; const cb = rafCb; rafCb = null; cb && cb(ts); if (obs) obs(i); } }
const SC = (x = {}) => ({ decor: "auto", avril: true, chat: { o: "", n: "", g: true }, niv: 3, calme: 5, ...x });
async function nouvelle(ctx = {}, equipe = EQ, reglages = { theme: "jour" }) {
  _banc.vider();
  const s = creerScene(new HTMLCanvasElement());
  await new Promise((r) => setTimeout(r, 0));
  s.maj(equipe, [], reglages, { tour: "ok", ...ctx });
  s.demarrer();
  return { s, maj: (c, e = equipe) => s.maj(e, [], reglages, { tour: "ok", ...c }) };
}
const chat = () => monde.persos.get("chat");
function auSol(nom = "chat-a") {
  const c = chat(), n = G.noeuds[G.idx[nom]];
  Object.assign(c, { dodo: false, sur: -1, vol: null, chemin: null, file: [], frotte: null, x: n.x, y: n.y, noeud: G.idx[nom], pose: "debout", prochain: 0, haut: 0, posture: null, boudeJusqua: 0, fuite: false, perche: false });
  monde.humeurApres = 0; monde.menageApres = monde.t + 999; monde.repasApres = monde.t + 999; monde.salirApres = monde.t + 999;
  return c;
}
const jour = (a, m, j, h = 12) => new Date(a, m - 1, j, h);

// ================================================================================================ décors et événements
{ // D1 : le décor et l'événement de chaque date
  const sc = D.lireScene(SC({ fete: "2024-09-14" })), dj = (d, x = sc) => { const r = D.decorDuJour(x, saison, d); return [r.saison, r.decor, r.evenement, r.nombre]; };
  const attendu = [[jour(2027, 1, 20), ["", "hiver", "", 0]], [jour(2026, 10, 5), ["", "automne", "", 0]], [jour(2026, 11, 20), ["", "automne", "", 0]], [jour(2026, 5, 3), ["printemps", "", "", 0]],
    [jour(2026, 7, 14), ["ete", "", "", 0]], [jour(2026, 12, 12), ["noel", "", "", 0]], [jour(2026, 12, 24), ["noel", "", "noel", 0]], [jour(2026, 12, 25), ["noel", "", "noel", 0]],
    [jour(2026, 12, 31), ["noel", "", "nouvel-an", 2027]], [jour(2027, 1, 1), ["", "hiver", "nouvel-an", 2027]], [jour(2027, 1, 2), ["", "hiver", "", 0]], [jour(2026, 4, 1), ["printemps", "", "avril", 0]],
    [jour(2026, 10, 31), ["halloween", "", "halloween", 0]], [jour(2026, 9, 14), ["ete", "", "anniversaire", 2]], [jour(2024, 9, 14), ["ete", "", "", 0]]];
  const faux = attendu.filter(([d, v]) => !egal(dj(d), v)).map(([d, v]) => [d.toDateString(), dj(d), v]);
  verif("D1", !faux.length, "hiver, automne, Noël, Nouvel An (année qui vient), 1er avril, Halloween, anniversaire (pas le jour même de la naissance)", faux);
}
{ // D2 : une tour née un 29 février est fêtée le 28 les années ordinaires, le 29 les bissextiles
  const sc = D.lireScene(SC({ fete: "2024-02-29" })), ev = (a, m, j) => D.decorDuJour(sc, saison, jour(a, m, j)).evenement;
  verif("D2", ev(2027, 2, 28) === "anniversaire" && ev(2027, 3, 1) === "" && ev(2028, 2, 28) === "" && ev(2028, 2, 29) === "anniversaire", "née un 29 février : une fête par an, jamais deux");
}
{ // D3 : éteint, choisi, 1er avril désactivé
  const f = (x, d) => { const r = D.decorDuJour(D.lireScene(SC(x)), saison, d); return [r.saison, r.decor, r.evenement]; };
  const eteint = [jour(2026, 12, 25), jour(2027, 1, 1), jour(2026, 4, 1), jour(2026, 10, 31)].every((d) => egal(f({ decor: "eteint" }, d), ["", "", ""]));
  const choisis = D.DECORS.slice(2).map((v) => f({ decor: v }, jour(2026, 7, 14)).filter(Boolean).join("+"));
  verif("D3", eteint && f({ avril: false }, jour(2026, 4, 1))[2] === "" && egal(choisis, ["hiver", "printemps", "ete", "automne", "halloween", "noel", "ete+nouvel-an", "ete+anniversaire"]),
    "éteint : rien, même un jour de fête ; 1er avril coupé ; un décor choisi vaut toute l'année", choisis);
}
{ // D4 : ce que l'état dit est revérifié (listes fermées), textes hostiles compris
  const h = D.lireScene({ decor: "<img>", avril: "non", fete: "2024-01-01<script>", chat: { o: "épée", n: 3, g: "oui" }, niv: -4, calme: 1e12 });
  const autres = [null, undefined, "x", 3, [], true].map(D.lireScene);
  verif("D4", egal(h, { decor: "auto", avril: true, fete: "", acc: "", panier: "", faim: null, niv: null, calme: 99999 }) && autres.every((x) => x === null) && D.lireScene({ chat: { o: "__proto__", n: "constructor" } }).acc === "",
    "bloc « scene » hostile ou absent : valeurs de départ", h);
}
{ // D5 : la scène montre le décor (image réellement dessinée), et un démon plus ancien (sans bloc) ne change rien
  const voir = async (sc) => { const { s } = await nouvelle(sc ? { scene: SC(sc) } : {}); images(5); const d = { ...monde.dessine }; s.detruire(); return d; };
  const h = await voir({ decor: "hiver" }), n = await voir({ decor: "nouvel-an" }), e = await voir({ decor: "eteint" }), sans = await voir(null);
  verif("D5", h.decor === "hiver" && n.evenement === "nouvel-an" && e.decor === "" && e.evenement === "" && e.saison === "" && sans.decor === "" && sans.evenement === "" && sans.joueurs === 0,
    "la scène dessine l'hiver et le Nouvel An choisis ; éteint ou sans bloc « scene » : rien", [h, n, e, sans]);
}
{ // D6 : le jour des fêtes, l'accessoire du chat reste dans la planche (posé une fois), aucune toile créée à chaque image
  const { s, maj } = await nouvelle({ scene: SC({ decor: "nouvel-an", chat: { o: "chapeau", n: "royal", g: true } }), joueurs: ["Pixel_31"] });
  images(60, null, 40);
  const avant = grandes(); images(500, null, 40);      // 40 ms : sans que la scène ne baisse sa finesse
  const apres = grandes(); maj({ scene: SC({ decor: "nouvel-an", chat: { o: "chapeau", n: "royal", g: true } }), joueurs: ["Pixel_31"] }); images(20, null, 40);
  verif("D6", avant >= 3 && apres === avant && grandes() === apres, "décor, chapeau et panier peints une fois : pas de toile neuve à chaque image", [avant, apres, grandes()]);
  s.detruire();
}

// ================================================================================================ le chat
{ // H1 : son humeur d'après la tour, la météo et l'heure ; aucune sans bloc « scene »
  const h = async (ctx, reg) => { const { s } = await nouvelle(ctx, EQ, reg); images(3); const v = humeurChat(); s.detruire(); return v; };
  const pluie = { meteo: { texte: "Pluie" } }, clair = { meteo: { texte: "Ciel dégagé" } };
  const r = [await h({ ...pluie, scene: SC() }), await h({ ...clair, scene: SC() }), await h({ scene: SC(), tour: "crit" }), await h({ ...pluie, scene: SC(), tour: "warn" }), await h({ scene: SC() }),
    await h({ ...pluie, scene: SC() }, { theme: "nuit" }), await h({ ...pluie, tour: "crit" })];
  verif("H1", egal(r, ["pluie", "soleil", "inquiet", "inquiet", "", "", ""]), "pluie, soleil, inquiet (l'alerte passe d'abord) ; la nuit il garde ses habitudes ; sans bloc : comme avant", r);
}
{ // H2 : il pleut : il monte sur le rebord de la fenêtre, y reste, et redescend
  const { s } = await nouvelle({ meteo: { texte: "Pluie" }, scene: SC() }, [ag("a")]);
  auSol("chat-b"); let sur = 0, assis = false, descendu = false;
  images(1500, () => { const c = chat(); if (c.perche) { if (Math.abs(c.x - REBORD.x) < 2 && Math.abs(c.y - REBORD.y) < 2) { sur++; if (c.pose === "assis") assis = true; } } else if (sur) descendu = true; else if (!c.file.length) { c.prochain = 0; monde.humeurApres = 0; } });
  verif("H2", sur > 60 && assis && descendu, "pluie : le chat s'assoit au bord de la fenêtre, puis en descend", { sur, assis, descendu });
  s.detruire();
}
{ // H3 : caressé sur le rebord cinq fois : il saute et part bouder par les allées, jamais à travers le mur
  const { s } = await nouvelle({ meteo: { texte: "Pluie" }, scene: SC() }, [ag("a")]);
  auSol("chat-b"); let k = 0, terre = false;
  images(1500, () => { const c = chat(); if (k < 5 && c.perche && c.pose === "assis") { s.toucher(c.x, c.y - c.haut - 12); k++; } else if (k === 5 && !c.perche && c.y > REBORD.y + 60 && !c.vol) terre = true; else if (!k && !c.file.length) { c.prochain = 0; monde.humeurApres = 0; } });
  const c = chat(), n = c.noeud >= 0 ? G.noeuds[c.noeud] : null;
  verif("H3", k === 5 && terre, "caressé au bord de la fenêtre : il réagit et finit par terre", { k, perche: c.perche, x: c.x, y: c.y, n: n?.nom });
  s.detruire();
}
{ // H4 : un agent coincé : le chat va s'asseoir près de LUI
  const { s } = await nouvelle({ scene: SC() }, [ag("a"), ag("b"), ag("c", "besoin_aide")]);
  auSol("chat-a"); let pres = false; const but = G.noeuds[G.idx.aide2];
  images(900, () => { const c = chat(); if (c.pose === "assis" && Math.hypot(c.x - but.x, c.y - but.y) < 6) pres = true; if (!c.file.length && !c.chemin && c.sur < 0 && !pres) { c.prochain = 0; monde.humeurApres = 0; } });
  verif("H4", pres, "un agent a besoin d'aide : le chat vient s'asseoir à côté de son bureau", { but, bloque: monde.bloque });
  s.detruire();
}

// ================================================================================================ bureaux et joueurs
{ // P1 : placesBureaux : choix, doublons, valeurs hostiles ; toujours tous différents
  const p = (...l) => placesBureaux(l.map((x) => ({ bureau: { place: x } })));
  const cas = [[p(), []], [p(undefined, undefined, undefined), [0, 1, 2]], [p(2, undefined, undefined), [2, 1, 0]], [p(5, 5, 5), [5, 1, 2]], [p("1", 9, -1, 1.5), [0, 1, 2, 3]], [p(1, 0), [1, 0]]];
  let doubles = 0;
  for (let i = 0; i < 2000; i++) { const l = Array.from({ length: 1 + Math.floor(Math.random() * 6) }, () => Math.floor(Math.random() * 9) - 1), r = p(...l); if (new Set(r).size !== r.length || r.some((x) => !(x >= 0 && x < 6))) doubles++; }
  verif("P1", cas.every(([a, b]) => egal(a, b)) && !doubles && egal(placesBureaux([null, {}, { bureau: "x" }]), [0, 1, 2]), "bureaux choisis, sinon le rang, sinon le premier libre ; 2 000 tirages sans doublon", [cas.filter(([a, b]) => !egal(a, b)), doubles]);
}
{ // P2 : dans la scène, chacun est assis au bureau choisi ; un échange se fait à pied
  const { s, maj } = await nouvelle({}, [ag("a", "en_attente", 4), ag("b")]);
  images(3); const p = (id) => [...monde.persos.values()].find((q) => q.equipe && q.nom === id), b0 = [p("A").bureau, p("B").bureau];
  maj({}, [ag("a", "en_attente", 1), ag("b", "en_attente", 4)]);
  const q = p("A"), n = G.noeuds[G.idx.siege1]; let assis = false; images(400, () => { if (q.pose === "assis" && q.assise === 1 && q.noeud === G.idx.siege1) assis = true; });
  verif("P2", egal(b0, [4, 1]) && q.bureau === 1 && p("B").bureau === 4 && assis, "bureau choisi occupé dès l'ouverture ; échange : chacun rejoint sa place", [b0, q.bureau, q.x, q.y, n]);
  s.detruire();
}
{ // J1 : quatre joueurs au plus, pseudos vérifiés, doublons retirés
  const { s } = await nouvelle({ scene: SC(), joueurs: ["Pixel_31", "Pixel_31", "<b>x</b>", "ab", "a".repeat(17), "é_accent", 3, null, "__proto__", "Alex_mine", "Sam_le_mineur", "Tourni", "Mousse"] });
  images(3); const l = [...monde.persos.values()].filter((p) => p.joueur);
  verif("J1", l.length === JOUEURS.max && egal(l.map((p) => p.nom), ["Pixel_31", "__proto__", "Alex_mine", "Sam_le_mineur"]) && new Set(l.map((p) => p.slot)).size === 4 && monde.dessine.joueurs === 4,
    "treize noms reçus : quatre visiteurs, à quatre places, aucun nom hostile", l.map((p) => [p.nom, p.slot]));
  s.detruire();
}
{ // J2 : il entre par la porte, salue, repart ; il revient sans doublon ; il ne compte ni comme agent ni pour les trophées
  const { s, maj } = await nouvelle({ scene: SC(), joueurs: [] });
  images(5); maj({ scene: SC(), joueurs: ["Alex_mine"] }); const p = monde.persos.get("j:Alex_mine"), dehors = G.noeuds[G.idx.dehors];
  const entree = p && Math.hypot(p.x - dehors.x, p.y - dehors.y) < 6; let salut = false;
  images(500, () => { if (/Salut/.test(p?.bulle?.texte || "")) salut = true; });
  const n = G.noeuds[G.idx[p.slot]], place = Math.hypot(p.x - n.x, p.y - n.y) < 4;
  maj({ scene: SC(), joueurs: [] }); images(15); maj({ scene: SC(), joueurs: ["Alex_mine"] }); images(300);
  const un = [...monde.persos.values()].filter((q) => q.joueur).length; maj({ scene: SC(), joueurs: [] }); images(500); maj({ scene: SC(), joueurs: [] });
  verif("J2", entree && salut && place && un === 1 && ![...monde.persos.values()].some((q) => q.joueur), "un joueur se connecte : il entre, salue, tient sa place ; parti, il sort", { entree, salut, place, un });
  s.detruire();
}
{ // J3 : sans joueurs (absent, null, texte) rien ne casse
  let ok = true;
  for (const j of [undefined, null, "Pixel_31", { 0: "x" }, 5]) { const { s } = await nouvelle({ scene: SC(), joueurs: j }); images(5); if ([...monde.persos.values()].some((p) => p.joueur)) ok = false; s.detruire(); }
  verif("J3", ok, "liste des joueurs absente ou d'une autre forme : personne, aucune erreur");
}

// ================================================================================================ bulletin et trophées
{ // B1 : chacun dit sa phrase, un à la fois ; les phrases d'un inconnu et les textes trop longs ne passent pas
  const { s } = await nouvelle({ scene: SC() }, [ag("a"), ag("b"), ag("c")]);
  images(10); s.bulletin([{ id: "a", texte: "Phrase numéro un" }, { id: "b", texte: "Phrase numéro deux" }, { id: "zz", texte: "Phrase inconnue" }, null, { id: "c", texte: 5 }, { id: "c", texte: "Phrase numéro trois " + "y".repeat(5000) }]);
  const dit = new Set(); let ensemble = 0, long = 0;
  images(1300, () => { let n = 0; for (const p of monde.persos.values()) { const m = /Phrase (.{8,12})/.exec(p.bulle?.texte || ""); if (m) { dit.add(m[1].slice(0, 9)); n++; long = Math.max(long, p.bulle.texte.length); } } ensemble = Math.max(ensemble, n); });
  verif("B1", dit.size === 3 && ensemble === 1 && long < 400 && !monde.annonces.length, "bulletin : trois phrases, une à la fois, bornées ; l'inconnu est laissé de côté", { dit: [...dit], ensemble, long, reste: monde.annonces.length });
  s.detruire();
}
{ // T1 : les quatre trophées de fiabilité, au bon seuil, une seule fois ; les anciens ne bougent pas
  const mem = new Map(), st = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v) }, t = T.creerTrophees({ stockage: st, maintenant: () => 1.7e12 });
  const ids = (sc) => t.observer({ agents: {}, noeuds: [], scene: sc }).map((x) => x.id);
  const r = [ids(undefined), ids({ calme: 29, sauv: 9, jours: 99, niv: 9 }), ids({ calme: "30", sauv: 1.5, jours: -3, niv: null }), ids({ calme: 30, sauv: 10, jours: 100, niv: 10 }), ids({ calme: 31, sauv: 11, jours: 101, niv: 11 })];
  const relu = T.creerTrophees({ stockage: st, maintenant: () => 1.7e12 }).liste().filter((x) => x.gagne || x.date).length;
  verif("T1", egal(r.map((x) => x.length), [0, 0, 0, 4, 0]) && egal(T.IDS.slice(0, 8), ["premiere-tache", "dix-taches", "premiere-mission", "equipe-complete", "sept-jours", "trente-jours", "a-jour", "ami-du-chat"]) && relu === 4,
    "30 jours calmes, 10 sauvegardes, 100 jours, niveau 10 : gagnés une fois, gardés ; les huit anciens à la même place", [r, relu]);
}

// ================================================================================================ mini-jeux : les règles
if (!MJ) verif("M0", false, "mini-jeux.js se charge sans navigateur");
else {
  const { glisser, bloque2048, semer, coupTour, verdict, distribuer } = MJ;
  const g = (...l) => [...l, ...Array(16 - l.length).fill(0)];
  verif("M1", egal(glisser(g(2, 2, 2, 2), "gauche"), { g: g(4, 4), points: 8, bouge: true }) && egal(glisser(g(2, 2, 4), "gauche").g, g(4, 4)) && egal(glisser(g(2, 2, 2), "droite").g, g(0, 0, 2, 4)) && !glisser(g(2, 4), "gauche").bouge
    && glisser(g(2, 0, 0, 0, 2), "haut").g[0] === 4 && glisser(g(2, 0, 0, 0, 2), "bas").g[12] === 4 && bloque2048([2, 4, 2, 4, 4, 2, 4, 2, 2, 4, 2, 4, 4, 2, 4, 2]) && !bloque2048(Array(16).fill(2)), "2048 : une fusion par tuile et par coup, points justes, grille bloquée reconnue");
  { // M2 : la somme du plateau ne change jamais par un glissement ; parties entières au hasard
    let faux = 0, finies = 0;
    for (let k = 0; k < 40; k++) { let p = semer(semer(Array(16).fill(0))); for (let i = 0; i < 5000 && !bloque2048(p); i++) { const r = glisser(p, ["gauche", "droite", "haut", "bas"][Math.floor(Math.random() * 4)]); if (r.g.reduce((a, b) => a + b, 0) !== p.reduce((a, b) => a + b, 0)) faux++; if (r.bouge) p = semer(r.g); } if (bloque2048(p)) finies++; }
    verif("M2", !faux && finies === 40, "2048 : 40 parties au hasard, la somme du plateau est toujours juste", [faux, finies]);
  }
  { // M3 : en difficile la tour ne perd jamais (toutes les parties possibles, quel que soit son choix parmi les meilleurs)
    let perdues = 0, parties = 0;
    const jouer = (p, tour) => { const v = verdict(p); if (v) { parties++; if (v === "X") perdues++; return; } if (tour) { for (const a of [0, 0.5, 0.999]) { const q = [...p]; q[coupTour(p, "difficile", () => a)] = "O"; jouer(q, false); } } else p.forEach((c, i) => { if (!c) { const q = [...p]; q[i] = "X"; jouer(q, true); } }); };
    jouer(Array(9).fill(""), false);
    let faciles = 0; for (let k = 0; k < 300; k++) { const p = Array(9).fill(""); for (let t = 0; !verdict(p); t ^= 1) p[t ? coupTour(p, "facile") : coupTour(p.map((c) => (c === "X" ? "O" : c === "O" ? "X" : "")), "difficile")] = t ? "O" : "X"; if (verdict(p) === "X") faciles++; }
    verif("M3", !perdues && parties > 500 && faciles > 150, "morpion : difficile, la tour ne perd aucune partie ; facile, on gagne souvent", { perdues, parties, faciles });
  }
  { // M5 (A72-04) : la durée est le temps de JEU : une page ouverte trois jours, dix coups joués
    const p = { vu: 1e9 }; let t = 1e9; for (let i = 0; i < 10; i++) { t += i === 5 ? 3 * 86400e3 : 4000; MJ.compter(p, t); }
    const q = { vu: 0 }; MJ.compter(q, 5e12); MJ.compter(q, 4e12); MJ.compter(q, 4e12 + 2000);
    verif("M5", p.ms === 9 * 4000 + 60000 && q.ms === 2000, "durée d'une partie : trois jours de silence comptent une minute ; une horloge qui recule ne retire rien", [p.ms, q.ms]);
  }
  verif("M4", [6, 8, 10].every((n) => { const l = distribuer(n); return l.length === 2 * n && new Set(l).size === n && [...Array(n).keys()].every((k) => l.filter((x) => x === k).length === 2); }) && MJ.IMAGES.length >= 10, "paires : deux cartes de chaque image, ni plus ni moins");
}

// ================================================================================================ ambiances sonores
{
  let contextes = 0, vivants = 0, heure = 1e12, bat = null, attendre = [];
  const noeud = () => { vivants++; let la = true; const p = { value: 0, setTargetAtTime() {}, setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {} };
    return { gain: { ...p }, frequency: { ...p }, Q: { ...p }, playbackRate: { ...p }, connect() {}, disconnect() { if (la) { la = false; vivants--; } }, start() {}, stop() {}, set onended(f) { attendre.push(f); } }; };
  class AC { constructor() { contextes++; this.state = "running"; this.currentTime = 0; this.sampleRate = 8000; this.destination = {}; } createBuffer(c, n) { const d = new Float32Array(n); return { getChannelData: () => d }; }
    createGain() { return noeud(); } createOscillator() { return noeud(); } createBiquadFilter() { return noeud(); } createBufferSource() { return noeud(); } resume() { this.state = "running"; return Promise.resolve(); } suspend() { this.state = "suspended"; return Promise.resolve(); } }
  const doc = { hidden: false }, arrets = []; let permis = true;
  const a = A.creerAmbiances({ AC, doc, maintenant: () => heure, setInterval: (f) => { bat = f; return 1; }, clearInterval: () => { bat = null; } });
  a.permettre(() => permis); a.surArret((p) => arrets.push(p));
  const temps = (s) => { for (let i = 0; i < s * 4; i++) { heure += 250; bat?.(); const l = attendre; attendre = []; l.forEach((f) => f()); } };
  verif("A1", contextes === 0 && a.active() === "" && bat === null && !a.jouer("inconnue") && !a.jouer("constructor") && contextes === 0, "rien par défaut : ni son, ni contexte audio, ni battement ; un nom inconnu est refusé");
  const tous = A.AMBIANCES.map(([v]) => { const ok = a.jouer(v, 30); temps(20); const n = a._etat(); return ok && a.active() === v && n.noeuds <= 14 && n.vivants <= 6; });
  verif("A2", tous.length === 5 && tous.every(Boolean) && contextes === 1, "cinq ambiances, un seul contexte, peu de nœuds", [tous, a._etat()]);
  a.jouer("pluie", 15); temps(14 * 60); const encore = a.active(); temps(70); verif("A3", encore === "pluie" && a.active() === "" && arrets.at(-1) === "minuteur" && bat === null, "minuteur de 15 min : elle s'arrête d'elle-même", [encore, arrets]);
  a.jouer("feu"); permis = false; temps(1); const c1 = a.active(), refus = a.jouer("feu"); permis = true; temps(5); const c2 = a.active();
  a.jouer("nuit"); doc.hidden = true; temps(1); const c3 = a.active(); doc.hidden = false; temps(5);
  verif("A4", c1 === "" && !refus && c2 === "" && c3 === "" && a.active() === "" && egal(arrets.slice(-2), ["coupee", "cachee"]), "alerte critique ou nuit, page cachée : coupée tout de suite, et jamais rallumée toute seule", [c1, refus, c2, c3, arrets]);
  a.permettre(() => { throw new Error("x"); }); verif("A5", a.jouer("feu") === false, "si on ne sait pas si c'est permis : pas de son"); a.permettre(() => true);
  a.regler(500); a.regler("x"); const v0 = a.volume(); a.regler(20); verif("A6", v0 === 50 && a.volume() === 20, "volume : 0 à 100, le reste est ignoré", [v0, a.volume()]);
  a.arreter(); await new Promise((r) => setTimeout(r, 5400)); attendre.forEach((f) => f());
  verif("A7", vivants <= 0, "tout est débranché après l'arrêt", vivants);
}

// ================================================================================================ saviez-vous
{
  const textes = S.ASTUCES.map((x) => x[1]), vues = new Set(); let suite = 0, avant = "";
  for (let i = 0; i < S.ASTUCES.length; i++) { const x = S.astuceDuJour(new Date(2026, 11, 1 + i, 12)); vues.add(x.rang); if (x.theme === avant) suite++; avant = x.theme; }
  verif("S1", textes.length >= 120 && new Set(textes).size === textes.length && textes.every((t) => t.length >= 20 && t.length <= 200 && !/<\/?[a-z]/i.test(t)) && S.ASTUCES.every(([t]) => S.THEMES[t]) && vues.size === textes.length
    && S.astuceDuJour(new Date(2026, 5, 3, 0, 1)).rang === S.astuceDuJour(new Date(2026, 5, 3, 23, 59)).rang, `${textes.length} astuces toutes différentes ; une par jour, toutes vues avant qu'une revienne`, [textes.length, vues.size, textes.filter((t) => t.length < 20 || t.length > 200)]);
}

// ================================================================================================ coût
{ // C1 : personne ne bouge : la cadence n'est pas changée : ~12 images/s au calme, ~30 en mouvement, rien quand la scène est en pause ; mouvement réduit : image fixe
  const compter = async (ctx, reg) => { const { s } = await nouvelle(ctx, EQ, reg); images(100); for (const p of monde.persos.values()) { p.file = []; p.chemin = null; p.prochain = monde.t + 999; p.prochainTour = p.ditApres = monde.t + 999; }
    Object.assign(monde, { menageApres: monde.t + 999, repasApres: monde.t + 999, salirApres: monde.t + 999, humeurApres: monde.t + 999 });
    const bouge = () => [...monde.persos.values()].some((p) => p.file.length || p.chemin || p.bulle);
    let n = 0, t = 0;      // seulement quand personne ne marche ni ne parle (12,5 images/s, contre 30 en mouvement ; marge : un geste bref)
    for (let i = 0, repos = 0; i < 6000 && t < 1200; i++) { const a = traits; images(1, null, 10); repos = bouge() ? 0 : repos + 1; if (repos > 60) { t++; if (traits - a > 50) n++; } }
    return { s, n, t }; };
  const calme = { tour: "ok" }, plein = { scene: SC({ decor: "nouvel-an", chat: { o: "chapeau", n: "royal", g: true } }), joueurs: ["Pixel_31", "Alex_mine", "Sam_mine", "Tourni"] };
  const a = await compter(calme), av = a.n; a.s.detruire(); const b = await compter(plein), bv = b.n; b.s.detruire();
  const nuits = []; for (const decor of ["nouvel-an", "halloween", "noel", "hiver"]) { const x = await compter({ ...plein, scene: SC({ decor }) }, { theme: "nuit" }); nuits.push([decor, x.n, x.t]); x.s.detruire(); }
  const reste = rafCb;
  verif("C1", a.t === 1200 && b.t === 1200 && av <= 155 && bv <= 155 && nuits.every(([, n, t]) => t === 1200 && n <= 155) && reste === null, `12 s de scène au calme : ${av} images sans rien, ${bv} avec tout (événement, quatre joueurs), ${nuits.map((x) => x[1]).join(", ")} la nuit (Nouvel An, Halloween, Noël, hiver) : la cadence ne monte pas`, [av, bv, a.t, b.t, nuits]);
  rafCb = null;
}
{ // C2 : le temps et les traits par image, avant et après
  const mesurer = async (mod, ctx, theme = "jour") => {
    graine = 72; mod._banc.vider(); const s = mod.creerScene(new HTMLCanvasElement()); await new Promise((r) => setTimeout(r, 5));
    s.maj(EQ, [], { theme }, { tour: "ok", ...ctx }); s.demarrer(); images(300);
    const tt = []; let t1 = traits; for (let k = 0; k < 20; k++) { const t0 = performance.now(); images(100); tt.push((performance.now() - t0) / 100); } t1 = (traits - t1) / 2000; s.detruire(); tt.sort((x, y) => x - y); return [tt[10], t1];
  };
  const plein = { scene: SC({ decor: "nouvel-an", chat: { o: "chapeau", n: "royal", g: true } }), joueurs: ["Pixel_31", "Alex_mine", "Sam_mine", "Tourni"] };
  const l = [];
  if (process.argv[3]) l.push(["ancien fichier", await mesurer(await import(pathToFileURL(resolve(process.argv[3])).href), {})]);
  l.push(["1.0.72 sans bloc « scene »", await mesurer(B, {})], ["1.0.72, réglages de départ", await mesurer(B, { scene: SC() })], ["1.0.72, hiver", await mesurer(B, { scene: SC({ decor: "hiver", chat: { o: "bonnet", n: "bleu", g: true } }) })], ["1.0.72, tout (Nouvel An, 4 joueurs)", await mesurer(B, plein)]);
  const nuit = [await mesurer(B, {}, "nuit"), await mesurer(B, plein, "nuit")]; l.push(["1.0.72, nuit, sans bloc « scene »", nuit[0]], ["1.0.72, nuit du Nouvel An, 4 joueurs", nuit[1]]);
  for (const [n, [ms, tr]] of l) console.log(`      ${n.padEnd(38)} ${ms.toFixed(3)} ms de calcul par image, ${tr.toFixed(0)} appels de dessin`);
  const [, ref] = l.find(([n]) => n.includes("sans bloc")), [, dep] = l.find(([n]) => n.includes("départ")), [, tout] = l.find(([n]) => n.includes("tout"));
  verif("C2", tout[0] < 3 && dep[1] < ref[1] * 1.15 && tout[1] < ref[1] * 2 && nuit[1][0] < 3 && nuit[1][1] < nuit[0][1] * 1.4, "coût d'une image : réglages de départ à moins de 15 % de plus, tout allumé à moins du double, et moins de 3 ms de calcul", l);
}
console.log(echecs ? `\n${echecs} échec(s), ${bons} réussis.` : `\nTout passe (${bons}).`);
process.exit(echecs ? 1 : 0);

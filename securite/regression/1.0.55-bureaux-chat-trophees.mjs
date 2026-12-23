// Tests de régression 1.0.55 — on touche les Bureaux : le chat qu'on caresse (chaque réaction, la bouderie, la zone d'appui),
// un agent qu'on touche, le tableau d'honneur (chaque critère, la mémoire, un stockage corrompu ou plein), les bruitages
// (éteints par défaut, jamais plus de 3, rien sans geste, page cachée, volume nul — avec un faux AudioContext).
// Conteneur uniquement, aucun réseau. Usage : node 1.0.55-bureaux-chat-trophees.mjs <chemin/vers/ui/js/bureaux.js>
//
// 1.0.72 — stabilisé. C2, C7 (et C4, plus rarement) échouaient au hasard : le chat reprend sa vie 1,5 à 5 s après une caresse, or
// ils regardaient où il était 8 à 12 s plus tard. Selon le tirage, il venait de sauter sur un autre bureau (C2, C7) ou fuyait le
// balai du ménage (C4). Ils jugent maintenant le chat à l'instant où sa réaction finit, et C4 écarte le ménage avant l'appui.
// Le hasard est tiré d'une graine fixe : même déroulé à chaque passage ; GRAINE=<n> en essaie un autre (tous doivent passer).
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

let graine = Number(process.env.GRAINE || 1055) >>> 0;
Math.random = () => {
  graine = (graine + 0x6D2B79F5) >>> 0;
  let x = Math.imul(graine ^ (graine >>> 15), graine | 1);
  x ^= x + Math.imul(x ^ (x >>> 7), x | 61);
  return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
};

let rafCb = null;
const mkCtx = () => new Proxy({}, {
  get: (t, k) => k in t ? t[k] : (k === "createLinearGradient" || k === "createRadialGradient") ? () => ({ addColorStop() {} }) : k === "measureText" ? () => ({ width: 40 }) : () => {},
  set: (t, k, v) => { t[k] = v; return true; },
});
class HTMLCanvasElement {
  constructor() { this.width = 0; this.height = 0; this._c = mkCtx(); this.style = {}; }
  getContext() { return this._c; }
  getBoundingClientRect() { return { left: 0, top: 0, width: 1536, height: 1024 }; }
  setAttribute() {}
}
globalThis.HTMLCanvasElement = HTMLCanvasElement;
globalThis.document = { createElement: () => new HTMLCanvasElement() };
globalThis.window = { matchMedia: () => ({ matches: false }), devicePixelRatio: 1 };
globalThis.getComputedStyle = () => ({ fontFamily: "sans-serif" });
globalThis.requestAnimationFrame = (cb) => { rafCb = cb; return 1; };
globalThis.cancelAnimationFrame = () => { rafCb = null; };
globalThis.Image = class { set src(_) { this.naturalWidth = 2160; this.naturalHeight = 1968; queueMicrotask(() => this.onload && this.onload()); } };

const url = (f) => pathToFileURL(resolve(process.argv[2], f)).href;
const { creerScene, _banc } = await import(pathToFileURL(resolve(process.argv[2])).href);
const { creerTrophees, TROPHEES, CLE_TROPHEES, lireMemoire } = await import(url("../bureaux-trophees.js"));
const { creerSons, CLE_SONS, MAX_SONS } = await import(url("../bureaux-sons.js"));
const { monde, G, CARESSE, HONNEUR, PANIER } = _banc;
await new Promise((r) => setTimeout(r, 20));
let ts = performance.now(), echecs = 0;
const verif = (nom, ok, quoi, detail) => { if (!ok) echecs++; console.log((ok ? "OK    " : "ECHEC ") + nom + " — " + quoi + (!ok && detail ? " [" + detail + "]" : "")); };
function images(n, obs) { for (let i = 0; i < n; i++) { ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts); if (obs) obs(i); } }
const ag = (id, etat, o = {}) => ({ id, nom: id.toUpperCase(), couleur: "#5AA9E6", perso: {}, run: { etat, tache: "Tâche de " + id, etapes: ["consulte : la tour"], ...o } });
const EQ = [ag("a", "en_attente"), ag("b", "travaille"), ag("c", "en_attente"), ag("d", "termine", { resultat: "Tout va bien." })];
async function nouvelle(o = {}) {
  _banc.vider();
  const s = creerScene(new HTMLCanvasElement(), o);
  await new Promise((r) => setTimeout(r, 0));
  s.maj(EQ, [], { theme: "jour" }, { tour: "ok" });
  s.demarrer();
  images(3);
  return s;
}
const chat = () => monde.persos.get("chat");
/** Le chat posé par terre, au repos, sur un nœud (pas dans son panier). */
function auSol(nom = "chat-a") {
  const c = chat(), n = G.noeuds[G.idx[nom]];
  Object.assign(c, { dodo: false, sur: -1, vol: null, chemin: null, file: [], frotte: null, x: n.x, y: n.y, noeud: G.idx[nom], pose: "debout", prochain: monde.t + 999, haut: 0, posture: null, boudeJusqua: 0, fuite: false });
  c.tapes.length = 0;
}
// le centre de la zone d'appui du chat (comme la scène le calcule)
const surLeChat = () => { const c = chat(); return c.dodo && !c.vol ? [PANIER.x, PANIER.y - 22] : [c.x, c.y - c.haut - 12]; };

// ------------------------------------------------------------------------------------------------ le chat
{ // C1 : il dort ; un appui : il sort du panier, s'étire, ronronne (bulle « Prrr », cœurs)
  const vus = [];
  const s = await nouvelle({ surCaresse: (r) => vus.push(r) });
  const r = s.toucher(...surLeChat());
  let etire = false, ronron = false, coeurs = 0;
  images(60, () => { if (chat().posture === "etire") etire = true; if (/Prrr/.test(chat().bulle?.texte || "")) ronron = true; coeurs = Math.max(coeurs, monde.coeurs.length); });
  verif("C1", r?.quoi === "chat" && r.reaction === "reveil" && !chat().dodo && etire && ronron && coeurs >= 3 && vus[0] === "reveil",
    "il dort : réveil, il s'étire, ronronne, des cœurs ; l'hôte est prévenu (caresse comptée)", JSON.stringify({ r, etire, ronron, coeurs, vus }));
  s.detruire();
}
{ // C2 : il se promène : un appui, il s'arrête net, miaule et se frotte ; puis il rejoint les allées et reprend sa vie
  const s = await nouvelle();
  auSol("chat-a"); const c = chat();
  c.file = [{ a: "aller", vers: "chat-d", allure: 1 }]; c.prochain = 0;
  images(8);
  const avant = [c.x, c.y], marchait = Boolean(c.chemin);
  const r = s.toucher(...surLeChat());
  let miaou = false, frotte = false;
  images(4, () => { if (/Miaou|Mrraou/.test(c.bulle?.texte || "")) miaou = true; });
  const arrete = !c.chemin && Math.hypot(c.x - avant[0], c.y - avant[1]) < 30;
  let fin = null;
  images(120, () => { if (c.frotte) frotte = true; if (!fin && !c.file.length && !c.chemin) fin = [c.x, c.y, c.noeud, c.sur]; });
  const n = fin ? G.noeuds[fin[2]] : { x: NaN, y: NaN, nom: "?" };
  verif("C2", marchait && r.reaction === "miaou" && arrete && miaou && frotte && Boolean(fin) && Math.hypot(fin[0] - n.x, fin[1] - n.y) < 4 && fin[3] < 0,
    "en promenade : il s'arrête, miaule, se frotte, puis revient sur un point des allées", JSON.stringify({ marchait, r, arrete, miaou, frotte, fin, n: n.nom }));
  s.detruire();
}
{ // C3 : deux appuis : il ronronne ; trois : il se roule sur le dos ; les caresses sont comptées
  const s = await nouvelle();
  auSol();
  const avant = monde.caresses;
  const r1 = s.toucher(...surLeChat()); images(3);
  const r2 = s.toucher(...surLeChat()); images(3);
  const r3 = s.toucher(...surLeChat());
  let dos = false;
  images(10, () => { if (chat().posture === "dos") dos = true; });
  images(80);
  verif("C3", r1.reaction === "miaou" && r2.reaction === "ronron" && r3.reaction === "dos" && dos && monde.caresses - avant === 3 && chat().posture === null,
    "1 : miaou ; 2 : ronron ; 3 : sur le dos (puis il se relève) ; 3 caresses comptées", JSON.stringify({ r1, r2, r3, dos, n: monde.caresses - avant }));
  s.detruire();
}
{ // C4 : cinq appuis en quelques secondes : vexé, il s'en va dans le coin le plus éloigné ; pendant une minute, plus rien
  const vus = [];
  const s = await nouvelle({ surCaresse: (r) => vus.push(r) });
  auSol("chat-a");
  const rs = [];
  for (let i = 0; i < 5; i++) { rs.push(s.toucher(...surLeChat()).reaction); images(4); }
  const c = chat(), t0 = monde.t;
  let hmpf = /Hmpf|suffit|Pfff/.test(c.bulle?.texte || "");
  images(150, () => { if (/Hmpf|suffit|Pfff/.test(c.bulle?.texte || "")) hmpf = true; });
  const loin = G.noeuds[c.noeud].nom;
  const pendant = [];
  for (let i = 0; i < 4; i++) { pendant.push(s.toucher(...surLeChat())?.reaction); images(30); }
  const compte = vus.length;
  while (monde.t - t0 < CARESSE.boude + 1) images(50);
  const bouderaitEncore = c.boudeJusqua > monde.t;               // la minute est vraiment passée (auSol remet ce compteur à zéro)
  auSol(G.noeuds[c.noeud].nom);
  const apres = s.toucher(...surLeChat())?.reaction;
  verif("C4", rs.slice(0, 4).every((r) => r !== "vexe") && rs[4] === "vexe" && hmpf && loin === "chat-d" && pendant.every((r) => r === "boude") && compte === 4 && !bouderaitEncore && apres === "miaou",
    "5 appuis : vexé, il part au coin le plus loin ; une minute sans réaction (rien n'est compté), puis il réagit de nouveau",
    JSON.stringify({ rs, hmpf, loin, pendant, compte, apres }));
  s.detruire();
}
{ // C5 : la zone d'appui : au moins 44 px CSS de côté même quand le chat est minuscule (téléphone) ; à côté : rien
  const s = await nouvelle();
  auSol("chat-b");
  const [x, y] = [chat().x, chat().y - 12];
  const k = 0.25, zone = CARESSE.zone / k;                        // 390 px de large : un pixel CSS = 4 pixels du décor
  const dedans = s.toucher(x + zone * 0.95, y - zone * 0.95, zone);
  chat().tapes.length = 0; chat().file = []; auSol("chat-b");
  const dehors = s.toucher(x + zone * 1.6 + 50, y, zone);
  verif("C5", CARESSE.zone * 2 >= 44 && dedans?.quoi === "chat" && (!dehors || dehors.quoi !== "chat"),
    "zone d'appui ≥ 44 px CSS (même à l'échelle d'un téléphone) ; un appui loin du chat ne le touche pas", JSON.stringify({ dedans, dehors }));
  s.detruire();
}
{ // C6 : en plein bond ou en fuite devant le balai : un appui ne fait rien (et n'est pas compté)
  const s = await nouvelle();
  auSol(); const c = chat(), avant = monde.caresses;
  c.vol = { x0: c.x, y0: c.y, x1: c.x + 40, y1: c.y, h: 20, t0: monde.t, d: 5 };
  const r1 = s.toucher(...surLeChat());
  c.vol = null; c.fuite = true;
  const r2 = s.toucher(...surLeChat());
  verif("C6", r1.reaction === "occupe" && r2.reaction === "occupe" && monde.caresses === avant, "bond, fuite : rien", JSON.stringify({ r1, r2 }));
  s.detruire();
}
{ // C7 : sur un bureau, une caresse : il ronronne, puis redescend d'un bond (jamais il ne repart à pied d'un plateau)
  const s = await nouvelle();
  const c = chat(); auSol("c1");
  const [bx, by] = _banc.CHAT_BUREAU[0], n0 = G.idx["patron0"];
  Object.assign(c, { sur: 0, x: bx, y: by, noeud: n0, pose: "assis", file: [{ a: "pause", d: 30 }] });      // posé sur le bureau de « a »
  const sur = c.sur;
  const r = sur >= 0 ? s.toucher(c.x, c.y - 12) : null;
  let bond = false, marchePerche = false, pose = null;                // pose : où il est quand sa réaction finit (il a sauté, plus rien en cours)
  images(80, () => { if (c.vol) bond = true; if (c.sur >= 0 && c.chemin) marchePerche = true; if (!pose && bond && !c.vol && !c.file.length) pose = [c.sur, c.x, c.y]; });
  const pied = G.noeuds[n0];
  verif("C7", sur >= 0 && r?.reaction === "ronron" && bond && pose?.[0] < 0 && Math.hypot(pose[1] - pied.x, pose[2] - pied.y) < 4 && !marchePerche, "perché sur un bureau : ronron, puis un bond pour redescendre", JSON.stringify({ sur, r, bond, pose }));
  s.detruire();
}
{ // A1 : un agent touché dit où il en est (son étape ; fini : son résultat ; libre : une phrase) ; à côté de tout : rien
  const s = await nouvelle();
  const b = monde.persos.get("e:b"), d = monde.persos.get("e:d"), a = monde.persos.get("e:a");
  b.bulle = null; d.bulle = null; a.bulle = null;
  const hb = s.toucher(b.x, b.y - 80), hd = s.toucher(d.x, d.y - 80), ha = s.toucher(a.x, a.y - 80);
  const vide = s.toucher(770, 600, 10);
  verif("A1", hb?.id === "e:b" && /J'en suis à : consulte : la tour/.test(b.bulle?.texte || "") && hd?.id === "e:d" && /Fini ! Tout va bien/.test(d.bulle?.texte || "")
    && ha?.dit && a.bulle?.texte && vide === null, "agent touché : sa dernière étape, son résultat, ou une phrase ; le vide : rien",
    JSON.stringify({ hb, b: b.bulle?.texte, d: d.bulle?.texte, a: a.bulle?.texte, vide }));
  s.detruire();
}
{ // A2 : le tableau d'honneur touché : l'hôte ouvre la liste ; il n'est sur aucune allée (personne ne passe devant)
  let ouvert = 0;
  const s = await nouvelle({ surTrophees: () => ouvert++ });
  const r = s.toucher(HONNEUR.x + HONNEUR.l / 2, HONNEUR.y + HONNEUR.h / 2, 10);
  const r2 = s.toucher(HONNEUR.x - 15, HONNEUR.y + 10, 120);     // un téléphone : la zone (44 px CSS) déborde du cadre
  const proche = G.noeuds.filter((n) => n.x > HONNEUR.x - 10 && n.x < HONNEUR.x + HONNEUR.l + 10 && n.y > HONNEUR.y - 40 && n.y < HONNEUR.y + HONNEUR.h + 10).map((n) => n.nom);
  verif("A2", r?.quoi === "honneur" && r2?.quoi === "honneur" && ouvert === 2 && !proche.length, "appui sur le tableau d'honneur : la liste s'ouvre ; aucune allée devant", JSON.stringify({ r, r2, ouvert, proche }));
  s.detruire();
}
{ // A3 : un trophée gagné : fête (étincelles, réplique d'un agent, carillon), un à la fois ; le tableau ne l'allume qu'à sa fête
  const bruits = [];
  const s = await nouvelle({ bruit: (n) => bruits.push(n) });
  images(30);
  for (const p of monde.persos.values()) p.bulle = null;
  s.honneur(0);
  s.trophee(0, TROPHEES[0].nom); s.trophee(7, TROPHEES[7].nom);
  s.honneur(1 | 128);
  const avantFete = monde.honneur.masque;
  images(2);
  const replique = [...monde.persos.values()].some((p) => /trophée|Bravo/.test(p.bulle?.texte || ""));
  const apres1 = monde.honneur.masque, car1 = bruits.filter((b) => b === "carillon").length;
  images(60);
  verif("A3", avantFete === 0 && apres1 === 1 && replique && car1 === 1 && monde.honneur.masque === 129 && bruits.filter((b) => b === "carillon").length === 2,
    "deux trophées : deux fêtes l'une après l'autre (carillon, réplique), chacun s'allume à la sienne", JSON.stringify({ avantFete, apres1, replique, car1, m: monde.honneur.masque }));
  s.detruire();
}
{ // A4 : les bruitages signalés par la scène : post-it, fontaine, imprimante, frappe, miaou/ronron, pluie et tonnerre
  const bruits = new Set();
  const s = await nouvelle({ bruit: (n) => bruits.add(n) });
  s.maj(EQ, [], { theme: "jour" }, { tour: "ok", meteo: { texte: "Orage" } });
  images(1500);
  s.toucher(...surLeChat()); images(40);
  const voulus = ["frappe", "pluie", "tonnerre"];   // le chat ronronne s'il dort, miaule s'il se promène (au hasard)
  verif("A4", voulus.every((n) => bruits.has(n)) && (bruits.has("ronron") || bruits.has("miaou")), "la scène signale ses bruitages (clavier, pluie, tonnerre, chat…)", [...bruits].join(","));
  s.detruire();
}

// ------------------------------------------------------------------------------------------------ trophées
const stock = (depart = {}) => { const m = new Map(Object.entries(depart)); return { m, getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)) }; };
const J = 86400;
const etat = (o = {}) => ({ agents: { equipe: o.equipe || [], mission: o.mission ?? null }, noeuds: o.noeuds || [{ nom: "forge", en_ligne: true, uptime: 3600, apps: [] }], maj_apps: o.maj ?? [] });
const ids = (l) => l.map((t) => t.id).join(",");
{ // T1 : chaque critère, avec ses données réelles
  const st = stock(), tr = creerTrophees({ stockage: st });
  const r = {};
  r.rien = ids(tr.observer(etat()));
  r.tache = ids(tr.observer(etat({ equipe: [ag("a", "termine", { fin: 1000 })] })));
  r.meme = ids(tr.observer(etat({ equipe: [ag("a", "termine", { fin: 1000 })] })));      // la même tâche, revue : pas recomptée
  for (let i = 1; i < 9; i++) tr.observer(etat({ equipe: [ag("a", "termine", { fin: 1000 + i })] }));
  r.neuf = tr._memoire().n;
  r.dix = ids(tr.observer(etat({ equipe: [ag("b", "termine", { fin: 5 })] })));
  r.missionMembre = tr._memoire().n === 10 && ids(tr.observer(etat({ equipe: [ag("c", "termine", { fin: 9, mission: 3 })] }))) === "" && tr._memoire().n === 10;
  r.mission = ids(tr.observer(etat({ mission: { n: 3, etat: "termine" } })));
  r.missionCours = ids(creerTrophees({ stockage: stock() }).observer(etat({ mission: { n: 4, etat: "travaille" } })));
  r.equipe = ids(tr.observer(etat({ equipe: ["a", "b", "c", "d", "e", "f"].map((x) => ag(x, "en_attente")) })));
  r.cinq = ids(creerTrophees({ stockage: stock() }).observer(etat({ equipe: ["a", "b", "c", "d", "e"].map((x) => ag(x, "en_attente")) })));
  r.six = ids(tr.observer(etat({ noeuds: [{ en_ligne: true, uptime: 6 * J }] })));
  r.sept = ids(tr.observer(etat({ noeuds: [{ en_ligne: false, uptime: 40 * J }, { en_ligne: true, uptime: 7 * J + 5 }] })));
  r.trente = ids(tr.observer(etat({ noeuds: [{ en_ligne: true, uptime: 30 * J }] })));
  r.sansApp = ids(tr.observer(etat({ noeuds: [{ en_ligne: true, uptime: 10, apps: [] }], maj: [] })));
  r.majAttente = ids(tr.observer(etat({ noeuds: [{ en_ligne: true, uptime: 10, apps: [{ id: "x" }] }], maj: [{ id: "x" }] })));
  r.aJour = ids(tr.observer(etat({ noeuds: [{ en_ligne: true, uptime: 10, apps: [{ id: "x" }] }], maj: [] })));
  for (let i = 0; i < 49; i++) tr.caresse();
  r.c49 = tr._memoire().g["ami-du-chat"] ? "oui" : "";
  r.chat = ids(tr.caresse());
  r.tous = tr.nombre();
  const ok = r.rien === "" && r.tache === "premiere-tache" && r.meme === "" && r.neuf === 9 && r.dix === "dix-taches" && r.missionMembre && r.mission === "premiere-mission"
    && r.missionCours === "" && r.equipe === "equipe-complete" && r.cinq === "" && r.six === "" && r.sept === "sept-jours" && r.trente === "trente-jours"
    && r.sansApp === "" && r.majAttente === "" && r.aJour === "a-jour" && r.c49 === "" && r.chat === "ami-du-chat" && r.tous === 8;
  verif("T1", ok, "les 8 critères : tâches (1, 10, sans recompter), mission accomplie, 6 agents, 7 et 30 jours (nœud en ligne), apps à jour, 50 caresses", JSON.stringify(r));
}
{ // T2 : la mémoire : relue par une autre page, dates gardées, rien d'autre ; liste et progression
  const st = stock(), tr = creerTrophees({ stockage: st, maintenant: () => 1765000000000 });
  tr.observer(etat({ equipe: [ag("a", "termine", { fin: 1 })], noeuds: [{ en_ligne: true, uptime: 3 * J }] }));
  for (let i = 0; i < 12; i++) tr.caresse();
  const tr2 = creerTrophees({ stockage: st });
  tr2.observer(etat({ noeuds: [{ en_ligne: true, uptime: 3 * J }] }));
  const l = tr2.liste(), p = (id) => l.find((t) => t.id === id);
  verif("T2", p("premiere-tache").gagne && p("premiere-tache").date === 1765000000000 && p("ami-du-chat").progres === "12 sur 50" && p("dix-taches").progres === "1 sur 10"
    && p("sept-jours").progres === "3 jours sur 7" && !p("sept-jours").gagne && tr2.masque() === 1 && JSON.parse(st.m.get(CLE_TROPHEES)).c === 12,
    "mémoire relue (date, compteurs) ; progression lisible ; masque du tableau", JSON.stringify(l.map((t) => [t.id, t.gagne, t.progres])));
}
{ // T3 : stockage corrompu, hostile, énorme ou plein : jamais d'erreur, rien de faux
  const cas = ["{pas du json", "null", "[]", "\"x\"", JSON.stringify({ g: { "premiere-tache": "hier", "dix-taches": 9e15, "trente-jours": Date.now() + 9 * J * 1000, "inconnu": 1, "__proto__": 1 }, n: -4, c: "50", k: "x", m: [1.5, -1, "2"] }),
    "x".repeat(20000), JSON.stringify({ g: {}, n: 1e300, c: 9e99, k: Array(5000).fill("y".repeat(200)), m: Array(500).fill(3) })];
  const res = cas.map((c) => { const tr = creerTrophees({ stockage: stock({ [CLE_TROPHEES]: c }) }); return [tr.nombre(), tr._memoire().n, tr._memoire().c, tr._memoire().k.length, tr._memoire().m.length]; });
  const ok1 = res.slice(0, 6).every(([n, t, c]) => n === 0 && t === 0 && c === 0) && res[6][0] === 0 && res[6][3] === 0 && res[6][4] <= 20 && res[6][1] <= 1e6;
  const plein = { getItem: () => null, setItem: () => { const e = new Error("QuotaExceededError"); e.name = "QuotaExceededError"; throw e; } };
  const trP = creerTrophees({ stockage: plein });
  const gagne = ids(trP.observer(etat({ equipe: [ag("a", "termine", { fin: 1 })] })));
  const jette = creerTrophees({ stockage: { getItem: () => { throw new Error("interdit"); }, setItem: () => { throw new Error("interdit"); } } });
  const hostile = ids(creerTrophees({ stockage: stock() }).observer({ agents: { equipe: [{ id: { x: 1 }, run: { etat: "termine", fin: 1 } }, 5, null, { id: "z", run: { etat: "termine", fin: "1" } }],
    mission: { n: "1", etat: "termine" } }, noeuds: [{ en_ligne: true, uptime: "999999999" }, { uptime: Infinity }], maj_apps: "aucune" }));
  verif("T3", ok1 && gagne === "premiere-tache" && trP._plein() && trP.nombre() === 1 && jette.nombre() === 0 && ids(jette.caresse()) === "" && hostile === "" && lireMemoire(undefined).n === 0,
    "JSON invalide, types faux, dates impossibles, mémoire énorme, stockage plein ou interdit, état hostile : aucun plantage, aucun faux trophée",
    JSON.stringify({ res, gagne, plein: trP._plein(), hostile }));
}

// ------------------------------------------------------------------------------------------------ bruitages
class FauxParam { constructor() { this.value = 0; } setValueAtTime() {} linearRampToValueAtTime() {} exponentialRampToValueAtTime() {} setTargetAtTime() {} cancelScheduledValues() {} }
let contextes = 0, sources = 0;
class FauxNoeud {
  constructor(ctx) { this.ctx = ctx; this.gain = new FauxParam(); this.frequency = new FauxParam(); this.Q = new FauxParam(); this.playbackRate = new FauxParam(); this.branche = 0; ctx.noeuds++; }
  connect() { this.branche++; } disconnect() { this.ctx.debranches++; }
  start() { sources++; this.ctx.sources.push(this); } stop() {}
}
class FauxAC {
  constructor() { contextes++; this.state = "running"; this.currentTime = 0; this.sampleRate = 8000; this.destination = {}; this.noeuds = 0; this.debranches = 0; this.sources = []; }
  createGain() { return new FauxNoeud(this); } createOscillator() { return new FauxNoeud(this); } createBiquadFilter() { return new FauxNoeud(this); } createBufferSource() { return new FauxNoeud(this); }
  createBuffer(c, n) { return { getChannelData: () => new Float32Array(n) }; }
  resume() { this.state = "running"; return Promise.resolve(); } suspend() { this.state = "suspended"; return Promise.resolve(); }
  /** toutes les sources en cours se terminent */
  finir() { const s = this.sources.splice(0); for (const x of s) x.onended && x.onended(); }
}
let dernierCtx = null;
class AC extends FauxAC { constructor(o) { super(o); dernierCtx = this; } }
{ // S1 : éteints par défaut ; rien sans geste ; allumés par le bouton (un geste) ; gardés sur l'appareil ; stockage hostile
  contextes = 0;
  const st = stock(), doc = { hidden: false };
  const sn = creerSons({ AC, stockage: st, doc });
  const r0 = sn.jouer("plop");
  sn.geste();
  const r1 = sn.jouer("plop");
  const ctx0 = contextes;
  sn.regler(true);
  const r2 = sn.jouer("plop");
  const garde = st.m.get(CLE_SONS);
  const sn2 = creerSons({ AC, stockage: st, doc });
  const r3 = sn2.jouer("plop");                                   // allumés, mais aucun geste sur cette page-là
  const ctxAvantGeste = contextes;
  sn2.geste();
  const r4 = sn2.jouer("miaou");
  const fou = creerSons({ AC, stockage: { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); } }, doc });
  const allumeQuandMeme = fou.regler(true);
  const nonGeste = creerSons({ AC, stockage: stock({ [CLE_SONS]: "1" }), doc, geste: () => false });
  nonGeste.geste();
  verif("S1", !r0 && !r1 && ctx0 === 0 && r2 && garde === "1" && !r3 && ctxAvantGeste === 1 && r4 && contextes === 3 && allumeQuandMeme && !nonGeste.jouer("plop") && !nonGeste._etat().contexte,
    "éteints par défaut ; aucun contexte audio ni son avant un geste ; allumés : gardé (« 1 ») ; stockage hostile toléré",
    JSON.stringify({ r0, r1, ctx0, r2, garde, r3, ctxAvantGeste, r4, contextes }));
}
{ // S2 : jamais plus de 3 à la fois ; les nœuds sont débranchés à la fin ; intervalle minimal par son
  let h = 0;
  const sn = creerSons({ AC, stockage: stock(), doc: { hidden: false }, horloge: () => h });
  sn.regler(true);
  const r = ["plop", "miaou", "glouglou", "imprimante", "carillon"].map((n) => sn.jouer(n));
  const vivants = sn._etat().vivants, refuses = sn._etat().refuses;
  const ctx = dernierCtx;
  ctx.finir();
  const libres = sn._etat().vivants, debranches = ctx.debranches;
  h += 1000;
  const encore = sn.jouer("plop");
  h += 100;
  const tropTot = sn.jouer("plop");
  ctx.finir();
  verif("S2", r.join() === "true,true,true,false,false" && vivants === MAX_SONS && refuses === 2 && libres === 0 && debranches > 6 && encore && !tropTot,
    "3 sons au plus (les suivants refusés) ; nœuds débranchés à la fin ; un même son pas plus d'une fois par intervalle",
    JSON.stringify({ r, vivants, refuses, libres, debranches, encore, tropTot }));
}
{ // S3 : page cachée, interdit par l'hôte (écran de la tour en mode nuit), volume nul, son inconnu : rien
  const doc = { hidden: false };
  let h = 0;
  const sn = creerSons({ AC, stockage: stock(), doc, horloge: () => (h += 10000) });
  sn.regler(true);
  doc.hidden = true; const cache = sn.jouer("plop"); sn.surVisibilite(); const suspendu = dernierCtx.state;
  doc.hidden = false; const sansGeste = sn.jouer("plop"); sn.geste(); const repris = sn.jouer("plop");
  let nuit = true; sn.permettre(() => !nuit); const interdit = sn.jouer("miaou"); nuit = false; const permis = sn.jouer("miaou");
  sn.volume(0); const muet = sn.jouer("carillon"); sn.volume(30);
  const inconnu = sn.jouer("<script>");
  sn.regler(false); const eteint = sn.jouer("ronron");
  verif("S3", !cache && suspendu === "suspended" && !sansGeste && repris && !interdit && permis && !muet && !inconnu && !eteint,
    "page cachée (contexte suspendu, repris au geste suivant), mode nuit de la tour, volume 0, son inconnu, sons coupés : silence",
    JSON.stringify({ cache, suspendu, sansGeste, repris, interdit, permis, muet, inconnu, eteint }));
}
{ // S4 : chaque son se synthétise sans erreur et sans fichier (aucune requête : le module n'a ni fetch ni Audio())
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(resolve(process.argv[2], "../bureaux-sons.js"), "utf8");
  let h = 0;
  const sn = creerSons({ AC, stockage: stock(), doc: { hidden: false }, horloge: () => (h += 100000) });
  sn.regler(true);
  const tous = ["frappe", "plop", "glouglou", "imprimante", "miaou", "ronron", "carillon", "pluie", "tonnerre"].map((n) => { const ok = sn.jouer(n); dernierCtx.finir(); return ok; });
  verif("S4", tous.every(Boolean) && !/fetch\(|new Audio\(|XMLHttpRequest|\.mp3|\.ogg|\.wav|eval\(|new Function/.test(src) && sn._etat().vivants === 0,
    "les 9 bruitages se synthétisent ; aucun fichier, aucune requête, aucun eval", tous.join(","));
}

console.log(echecs ? `\n${echecs} échec(s)` : "\nTout passe");
process.exit(echecs ? 1 : 0);

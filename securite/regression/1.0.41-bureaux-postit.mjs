// Tests de régression 1.0.41 — le post-it de chaque tâche, la poubelle, l'homme de ménage.
// Une tâche confiée : le patron colle au tableau un post-it de la couleur de l'agent ; l'agent vient le prendre, le
// colle sur son bureau, travaille ; tâche finie : il le jette dans la poubelle ; poubelle pleine : un homme de ménage
// passe, la vide, balaie, fait la poussière, s'en va. Conteneur uniquement, aucun réseau, source lue seule.
// Usage : node 1.0.41-bureaux-postit.mjs <chemin/vers/ui/js/bureaux.js>
// (Les suites 1.0.38 et 1.0.39 — volume hostile, données malformées, personne sur un bureau, le patron, le chat —
// tournent aussi sur ce moteur.)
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
const { monde, G, BUREAUX, MENAGE, POUBELLE_MAX, POSTIT, GAMELLES, SALE, salir } = _banc;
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

{ // PI1 : le cycle complet d'un post-it
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let eA = "en_attente";
  const maj = () => s.maj([ag("a", eA), ag("b", "en_attente")], [], {});
  maj(); s.demarrer(); images(20, maj);
  const a = perso("a");
  eA = "travaille"; maj(); images(1, maj);
  const commande = monde.commandes.includes("e:a") && a.pi === "attente";
  const v = { porte: false, poste: null, entree: null, phrase: "", attendAssis: true, tapeAvant: false, prisAuTableau: null, enMain: 0, surBureau: 0, sortie: false };
  images(600, maj, () => {
    const p = patron();
    if (p.alpha === 1) v.sortie = true;
    if (p.bulle?.texte?.startsWith("Pour ")) v.phrase = p.bulle.texte;
    if (!v.entree && monde.postits.length) { v.entree = { ...monde.postits[0] }; v.poste = nomDe(p.noeud); }
    if (a.pi === "attente" && (a.pose !== "assis" || a.chemin)) v.attendAssis = false;
    if (a.pi === "main" && v.prisAuTableau === null) v.prisAuTableau = nomDe(a.noeud);
    if (a.pi === "main" && a.chemin) v.enMain++;
    if ((surUnBureau(a) && a.chemin) || (p.alpha && surUnBureau(p))) v.surBureau++;
    return a.pi === "bureau" && assisASaPlace(a) && dansSonBureau(p);
  });
  verif("PI1a tâche confiée : une commande pour cet agent, il attend assis", commande && v.attendAssis);
  verif("PI1b le patron sort et colle au tableau un post-it DE LA COULEUR de l'agent, en disant pour qui",
    v.sortie && v.entree && v.entree.couleur === COUL["a".charCodeAt(0) % 6] && POSTIT.places[v.entree.place] && /^tableau[0-3]$/.test(v.poste || "") && v.phrase === "Pour A : Tâche de a",
    `poste=${v.poste} place=${v.entree?.place} couleur=${v.entree?.couleur} « ${v.phrase} »`);
  verif("PI1c l'agent le prend au tableau (il disparaît du tableau), revient en le tenant, le colle sur son bureau",
    /^tableau[0-3]$/.test(v.prisAuTableau || "") && v.enMain > 10 && a.pi === "bureau" && monde.postits.length === 0 && assisASaPlace(a),
    `pris à ${v.prisAuTableau}, ${v.enMain} images en main, pi=${a.pi}`);
  verif("PI1d le patron est rentré ; personne n'a marché sur un bureau ; postes rendus", dansSonBureau(patron()) && v.surBureau === 0
    && !Object.values(monde.occupe).some((id) => id === PATRON.id || id === "e:a"),
    JSON.stringify(monde.occupe));
  eA = "termine";
  const w = { poubelle: false, jet: false, fait: "", confettis: 0 };
  images(500, maj, () => {
    if (nomDe(a.noeud) === "poubelle") w.poubelle = true;
    if (monde.jets.length) w.jet = true;
    if (a.bulle?.texte?.startsWith("Fait : ")) w.fait = a.bulle.texte;
    w.confettis = Math.max(w.confettis, monde.confettis.length);
    return monde.poubelle.length === 1 && assisASaPlace(a) && a.pi === null;
  });
  verif("PI1e fini : confettis, il va à la poubelle, y jette son post-it (en vol), dit ce qu'il a fait, rentre s'asseoir",
    w.confettis > 0 && w.poubelle && w.jet && w.fait === "Fait : Tâche de a" && monde.poubelle.length === 1 && monde.poubelle[0] === COUL["a".charCodeAt(0) % 6] && assisASaPlace(a) && a.pi === null && !monde.occupe.poubelle,
    `poubelle=${JSON.stringify(monde.poubelle)} « ${w.fait} » pi=${a.pi}`);
  s.arreter(); Math.random = R;
}
{ // PI2 : l'entraide passe avant les post-it ; mais un post-it en route est collé d'abord
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let eA = "en_attente", eB = "besoin_aide";
  const maj = () => s.maj([ag("a", eA), ag("b", eB)], [], {});
  maj(); s.demarrer(); images(4, maj);
  eA = "travaille";
  let colleAvant = false;
  images(150, maj, () => { if (monde.postits.length) colleAvant = true; });
  const aide = nomDe(patron().noeud) === "patron1" && perso("a").pi === "attente" && !colleAvant;
  eB = "en_attente";
  images(200, maj, () => monde.postits.length > 0);
  verif("PI2a quelqu'un est coincé : le patron l'aide d'abord, la commande attend ; puis il colle le post-it", aide && monde.postits.length === 1,
    `aide=${aide}, post-it au tableau=${monde.postits.length}`);
  // il est en route pour coller ; un agent se retrouve coincé : il finit de coller, puis va l'aider
  _banc.vider();
  const s2 = await scene(); eA = "en_attente"; eB = "en_attente";
  const maj2 = () => s2.maj([ag("a", eA), ag("b", eB)], [], {});
  maj2(); s2.demarrer(); images(4, maj2);
  eA = "travaille";
  images(300, maj2, () => patron().alpha === 1 && patron().chemin && patron().mission === "postit");
  eB = "erreur";
  let ordre = [];
  images(300, maj2, () => {
    if (monde.postits.length && !ordre.includes("colle")) ordre.push("colle");
    if (nomDe(patron().noeud) === "patron1" && !patron().chemin && !ordre.includes("aide")) ordre.push("aide");
    return ordre.length === 2;
  });
  verif("PI2b déjà en route pour coller : il finit de coller, puis il va aider", ordre.join(",") === "colle,aide", ordre.join(","));
  s2.arreter(); Math.random = R;
}
{ // PI3 : garde-fou — le patron reste occupé : au bout de 30 s, le post-it est directement sur le bureau
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let eA = "en_attente";
  const maj = () => s.maj([ag("a", eA), ag("b", "erreur")], [], {});
  maj(); s.demarrer(); images(4, maj);
  eA = "travaille"; maj(); images(1, maj);
  const t0 = monde.t; let quand = null;
  images(400, maj, () => { if (perso("a").pi === "bureau" && quand === null) quand = monde.t - t0; });
  verif("PI3 au bout de 30 s sans patron : post-it directement sur le bureau, commande annulée, il travaille",
    quand !== null && quand >= 29.5 && quand < 32 && monde.commandes.length === 0 && monde.postits.length === 0 && assisASaPlace(perso("a")),
    `après ${quand?.toFixed(1)} s`);
  s.arreter(); Math.random = R;
}
{ // PI4 : la tâche se termine avant qu'il ait son post-it
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let eA = "en_attente", eB = "besoin_aide";
  const maj = () => s.maj([ag("a", eA), ag("b", eB)], [], {});
  maj(); s.demarrer(); images(4, maj);
  eA = "travaille"; images(30, maj);          // le patron est occupé à aider b : la commande attend
  eA = "termine"; images(8, maj);
  const annulee = perso("a").pi === null && monde.commandes.length === 0;
  eB = "en_attente"; images(300, maj);
  verif("PI4a pas encore au tableau : la commande est annulée, rien n'est collé, rien n'est jeté",
    // (b, lui, avait son post-it sur le bureau pendant sa question : remis en attente, il le jette — c'est attendu)
    annulee && monde.postits.length === 0 && !monde.poubelle.includes(COUL["a".charCodeAt(0) % 6]) && dansSonBureau(patron()) && perso("a").pi === null,
    `annulée=${annulee}, tableau=${monde.postits.length}, poubelle=${monde.poubelle.length}, patron=${nomDe(patron().noeud)}`);
  // déjà au tableau : il va le chercher et le porte directement à la poubelle
  _banc.vider();
  const s2 = await scene(); eA = "en_attente";
  const maj2 = () => s2.maj([ag("a", eA)], [], {});
  maj2(); s2.demarrer(); images(4, maj2);
  eA = "travaille";
  images(400, maj2, () => perso("a").pi === "tableau");
  eA = "termine";
  const v = { tableau: false, poubelle: false };
  images(600, maj2, () => {
    const a = perso("a");
    if (/^tableau/.test(nomDe(a.noeud) || "") && a.pi === "main") v.tableau = true;
    if (nomDe(a.noeud) === "poubelle") v.poubelle = true;
    return monde.poubelle.length === 1 && assisASaPlace(a);
  });
  verif("PI4b déjà au tableau : il va le prendre et le porte directement à la poubelle", v.tableau && v.poubelle && monde.poubelle.length === 1 && monde.postits.length === 0 && perso("a").pi === null,
    JSON.stringify(v));
  s2.arreter(); Math.random = R;
}
{ // PI5 : tâche réinitialisée alors que son post-it est sur le bureau -> il va le jeter, sans fête ; erreur : il reste
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let eA = "travaille";
  const maj = () => s.maj([ag("a", eA)], [], {});
  maj(); s.demarrer(); images(4, maj);
  const debut = perso("a").pi;
  eA = "erreur"; images(80, maj);
  const resteEnErreur = perso("a").pi === "bureau";
  eA = "travaille"; images(80, maj);
  const garde = perso("a").pi === "bureau" && monde.commandes.length === 0;
  eA = "en_attente";
  let fete = false, fait = false;
  images(400, maj, () => { if (monde.confettis.length) fete = true; if (perso("a").bulle?.texte?.startsWith("Fait")) fait = true; return monde.poubelle.length === 1 && assisASaPlace(perso("a")); });
  verif("PI5a erreur : le post-it reste sur le bureau ; relancée : il garde le même (pas de nouvelle commande)", debut === "bureau" && resteEnErreur && garde);
  verif("PI5b remise à zéro : il va le jeter, sans fête", monde.poubelle.length === 1 && !fete && !fait && perso("a").pi === null && assisASaPlace(perso("a")), `fête=${fete}, « Fait »=${fait}`);
  s.arreter(); Math.random = R;
}
{ // PI6 : six tâches en même temps
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let e = "en_attente";
  const ids = ["a", "b", "c", "d", "e", "f"];
  const maj = () => s.maj(ids.map((i) => ag(i, e)), [], {});
  maj(); s.demarrer(); images(4, maj);
  e = "travaille";
  let maxTableau = 0, doublon = false, surBureau = 0;
  const fin = images(2000, maj, () => {
    maxTableau = Math.max(maxTableau, monde.postits.length);
    if (new Set(monde.postits.map((x) => x.place)).size !== monde.postits.length) doublon = true;
    for (const p of monde.persos.values()) if (!p.chat && p.alpha && p.chemin && surUnBureau(p)) surBureau++;
    return ids.every((i) => perso(i).pi === "bureau" && assisASaPlace(perso(i))) && dansSonBureau(patron());
  });
  const couleurs = ids.every((i) => perso(i).piCouleur === COUL[i.charCodeAt(0) % 6]);
  verif("PI6a six tâches : six post-it, chacun de sa couleur, à des places distinctes ; tous finissent au travail, le patron rentré",
    fin < 2000 && couleurs && !doublon && maxTableau >= 2 && monde.commandes.length === 0 && monde.postits.length === 0 && surBureau === 0,
    `${(fin * 0.1).toFixed(0)} s, au plus ${maxTableau} au tableau à la fois, doublon=${doublon}, sur un bureau=${surBureau}`);
  e = "termine";
  let menageVu = false;
  images(1200, maj, () => { if (menage()) menageVu = true; return menageVu && !menage(); });
  verif("PI6b six tâches finies : six post-it jetés, la poubelle déborde, le ménage passe et la vide",
    menageVu && !menage() && monde.poubelle.length <= 2 && ids.every((i) => perso(i).pi === null), `poubelle=${monde.poubelle.length}`);
  s.arreter(); Math.random = R;
}
{ // PI7 : chargement en cours de tâche — pas de cérémonie, le post-it est déjà sur le bureau
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene();
  const eq = [ag("a", "travaille"), ag("b", "erreur"), ag("c", "besoin_aide"), ag("d", "termine"), ag("e", "en_attente")];
  s.maj(eq, [], {}); s.demarrer(); images(30, () => s.maj(eq, [], {}));
  const pis = ["a", "b", "c", "d", "e"].map((i) => perso(i).pi);
  verif("PI7 au chargement : post-it déjà sur le bureau de ceux qui ont une tâche en cours, aucune commande",
    pis.join(",") === "bureau,bureau,bureau,," && monde.commandes.length === 0 && monde.postits.length === 0, pis.join(","));
  s.arreter(); Math.random = R;
}
{ // PM1 : poubelle au seuil -> l'homme de ménage : il entre, vide, balaie, époussette, sort, disparaît
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene();
  const eq = [ag("a", "travaille", { perso: { sprite: 10 } }), ag("b", "travaille", { perso: { sprite: 3 } })];
  const maj = () => s.maj(eq, [{ nom: "Visiteur", couleur: "#B57BE0" }], {});
  maj(); s.demarrer(); images(4, maj);
  verif("PM1a seuil tiré à 4 ou 5", [4, 5].includes(monde.seuil), "seuil=" + monde.seuil);
  monde.poubelle = Array.from({ length: monde.seuil - 1 }, () => "#E5484D");
  images(30, maj);
  const pasEncore = !menage();
  monde.poubelle.push("#2E9E57");
  const v = { entre: false, vide: false, balai: 0, plumeau: 0, eclats: 0, propre: false, dit: new Set(), deux: 0, piste: [], spriteVole: 0, surBureau: 0, dehors: false, porteOuverte: false, debut: monde.t, fin: null, sprite: null };
  images(1200, maj, () => {
    const m = menage();
    if ([...monde.persos.values()].filter((q) => q.menage).length > 1) v.deux++;
    if (!m) { if (v.entre && v.fin === null) v.fin = monde.t; return v.entre && v.fin !== null; }
    if (!v.entre) { v.entre = true; v.sprite = m.sprite; v.depart = nomDe(m.noeud); }
    if (nomDe(m.noeud) === "poubelle" && monde.poubelle.length === 0) v.vide = true;
    if (m.outil === "balai" && m.chemin) v.balai++;
    if (m.outil === "plumeau") v.plumeau++;
    v.eclats = Math.max(v.eclats, monde.eclats.length);
    if (m.bulle?.texte) v.dit.add(m.bulle.texte);
    if ([...monde.persos.values()].some((q) => q !== m && !q.chat && q.alpha !== 0 && q.sprite === m.sprite)) v.spriteVole++;
    if (m.chemin && surUnBureau(m)) v.surBureau++;
    if (monde.porte > 0.5 && m.y > 800) v.porteOuverte = true;
    const n = nomDe(m.noeud); if (n && v.piste[v.piste.length - 1] !== n) v.piste.push(n);
    return false;
  });
  const duree = v.fin !== null ? v.fin - v.debut : null;
  verif("PM1b sous le seuil, personne ; au seuil, il entre par la porte vitrée (d'un personnage que personne ne porte)",
    pasEncore && v.entre && v.depart === "dehors" && v.porteOuverte && v.spriteVole === 0 && v.sprite === 9, `personnage ${v.sprite}, parti de ${v.depart}`);
  verif("PM1c il vide la poubelle (compteur à zéro), balaie (étincelles), fait la poussière, dit que c'est propre",
    v.vide && v.balai > 60 && v.plumeau > 30 && v.eclats > 3 && v.dit.has("Je vide la poubelle.") && v.dit.has("Voilà, c'est propre !"),
    `balai=${v.balai} plumeau=${v.plumeau} étincelles max=${v.eclats} ; ${[...v.dit].join(" · ")}`);
  verif("PM1d il passe par la poubelle, la bibliothèque, le tableau, l'allée centrale, ressort et disparaît ; 35 à 70 s",
    ["poubelle", "biblio", "h-centre", "c3", "dehors"].every((n) => v.piste.includes(n)) && v.piste.some((n) => /^tableau[0-3]$/.test(n)) && !menage() && duree >= 35 && duree <= 70 && v.surBureau === 0 && v.deux === 0,
    `durée ${duree?.toFixed(1)} s ; ${v.piste.join(" > ")}`);
  verif("PM1e après lui : la poubelle est vide, aucun poste gardé, pas de retour avant 40 s", monde.poubelle.length === 0 && !Object.values(monde.occupe).includes(MENAGE.id) && monde.menageApres >= monde.t + 30,
    `poubelle=${monde.poubelle.length}`);
  monde.poubelle = Array.from({ length: 6 }, () => "#E5484D");
  let revenu = null; const t0 = monde.t;
  images(600, maj, () => { if (menage() && revenu === null) revenu = monde.t - t0; return revenu !== null; });
  verif("PM1f poubelle de nouveau pleine : il ne repasse qu'après 40 s", revenu !== null && monde.t - t0 + (monde.menageApres - monde.t) >= 0 && revenu >= 25, `revenu après ${revenu?.toFixed(1)} s`);
  s.arreter(); Math.random = R;
}
{ // PM2 : le chat file dans son panier quand le balai approche
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene();
  const maj = () => s.maj([ag("a", "travaille")], [], {});
  maj(); s.demarrer(); images(4, maj);
  const c = monde.persos.get("chat");
  c.dodo = false; c.pose = "debout"; c.x = G.noeuds[G.idx["c2"]].x; c.y = G.noeuds[G.idx["c2"]].y; c.noeud = G.idx["c2"]; c.prochain = 1e9;
  monde.poubelle = ["#E5484D", "#E5484D", "#E5484D", "#E5484D", "#E5484D"];
  let fui = false;
  images(900, maj, () => { if (c.fuite) fui = true; return fui && c.dodo; });
  verif("PM2 le chat file dans son panier quand le balai approche", fui && c.dodo);
  s.arreter(); Math.random = R;
}
{ // PI8 : endurance — 20 minutes de tâches au hasard : invariants
  _banc.vider();
  const s = await scene();
  const ids = ["a", "b", "c", "d", "e", "f"];
  const E = ["en_attente", "en_attente", "travaille", "travaille", "termine", "besoin_aide", "erreur"];
  let etats = ids.map(() => "en_attente");
  const maj = () => s.maj(ids.map((i, k) => ag(i, etats[k])), [{ nom: "Visiteur" }, { nom: "Autre", termine: Math.random() < 0.01 }], {});
  maj(); s.demarrer();
  const inv = { surBureau: 0, coince: 0, deux: 0, sprite: 0, bornes: 0, menages: 0, jets: 0, nonFini: 0 };
  const fige = new Map(); let avant = false;
  images(12000, null, (i) => {
    if (i % 4 === 0) maj();
    if (i % 60 === 0) etats = etats.map((e) => (Math.random() < 0.35 ? E[(Math.random() * E.length) | 0] : e));
    const tous = [...monde.persos.values()];
    if (tous.filter((q) => q.menage).length > 1) inv.deux++;
    const m = menage(); if (m && !avant) inv.menages++; avant = Boolean(m);
    if (m && tous.some((q) => q !== m && !q.chat && q.sprite === m.sprite)) inv.sprite++;
    if (monde.poubelle.length > POUBELLE_MAX || monde.postits.length > 6 || monde.commandes.length > 6 || monde.eclats.length > 48 || monde.jets.length > 12 || monde.confettis.length > 400 || monde.persos.size > 24) inv.bornes++;
    if (monde.jets.length) inv.jets++;
    for (const p of tous) {
      if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) inv.nonFini++;
      if (!p.chat && p.alpha !== 0 && p.chemin && surUnBureau(p)) inv.surBureau++;
      if (p.chemin) { const d = fige.get(p.id); if (d && d.x === p.x && d.y === p.y) { if (++d.n > 40) inv.coince++; } else fige.set(p.id, { x: p.x, y: p.y, n: 0 }); } else fige.delete(p.id);
    }
  });
  verif("PI8a 20 minutes : personne sur un bureau, personne de coincé, listes bornées, jamais deux hommes de ménage, son personnage n'est à personne",
    !inv.surBureau && !inv.coince && !inv.deux && !inv.sprite && !inv.bornes && !inv.nonFini && inv.menages >= 1 && inv.jets > 0, JSON.stringify(inv));
  etats = ids.map(() => "en_attente");
  // le calme : tout le monde assis ET plus rien en attente (un agent sans tâche peut lancer une petite activité à tout
  // moment : on attend l'instant où aucune file n'est en cours — une file bloquée, elle, ne se viderait jamais)
  // 1.0.47 : 1800 images ne suffisaient pas toujours (jusqu'à 3700 observées sur 40 scènes à tirages fixés, sans aucune
  // file bloquée) : l'essai échouait une fois sur cinq sans défaut réel. 8000 images au plus.
  images(8000, maj, () => !menage() && ids.every((i) => assisASaPlace(perso(i))) && dansSonBureau(patron())
    && [...monde.persos.values()].every((q) => q.chat || !q.file.length));
  const fileBloquee = [...monde.persos.values()].filter((q) => !q.chat && q.file.length);
  verif("PI8b retour au calme : chacun assis à sa place sans post-it, le patron rentré, plus de ménage, aucune file en cours",
    ids.every((i) => assisASaPlace(perso(i)) && perso(i).pi === null) && dansSonBureau(patron()) && !menage() && monde.postits.length === 0 && monde.commandes.length === 0 && !fileBloquee.length,
    ids.map((i) => `${i}:${perso(i).pose}/${perso(i).pi}`).join(" ") + ` ; files=${fileBloquee.map((q) => q.id).join(",")}`);
  s.arreter();
}
{ // PI9 : page cachée — rien ne s'accumule : commandes résolues directement, poubelle plafonnée, pas de ménage
  _banc.vider();
  const s = await scene();                             // jamais démarrée
  for (let k = 0; k < 3000; k++) s.maj(["a", "b", "c", "d", "e", "f"].map((i, j) => ag(i, (k + j) % 3 === 0 ? "travaille" : (k + j) % 3 === 1 ? "termine" : "erreur")), [], {});
  const pis = [...monde.persos.values()].filter((q) => q.equipe).map((q) => `${q.etat}:${q.pi}`);
  verif("PI9 page cachée : post-it directement sur les bureaux, aucune commande, rien au tableau, poubelle bornée, pas de ménage",
    monde.commandes.length === 0 && monde.postits.length === 0 && monde.poubelle.length <= POUBELLE_MAX && !menage() && monde.jets.length === 0
    && [...monde.persos.values()].filter((q) => q.equipe).every((q) => q.pi === (q.etat === "termine" ? null : "bureau")), pis.join(" "));
}
{ // PI10 : image fixe, et remise en place au milieu de tout
  _banc.vider(); reduit = true;
  const s = await scene();
  s.maj([ag("a", "travaille"), ag("b", "erreur"), ag("c", "en_attente")], [], {});
  const fixe = perso("a").pi === "bureau" && perso("b").pi === "bureau" && perso("c").pi === null && !menage();
  reduit = false;
  _banc.vider(); Math.random = () => 0.5;
  const s2 = await scene(); let e = "en_attente";
  const maj = () => s2.maj([ag("a", e), ag("b", e), ag("c", "en_attente")], [], {});
  maj(); s2.demarrer(); images(4, maj);
  monde.poubelle = ["#E5484D", "#E5484D", "#E5484D", "#E5484D", "#E5484D"];
  e = "travaille";
  images(150, maj, () => monde.postits.length > 0 && menage());
  const pendant = monde.postits.length + monde.commandes.length > 0 && Boolean(menage());
  _banc.remettreEnPlace(true);
  verif("PI10 image fixe : post-it sur les bureaux ; remise en place : plus de ménage, rien au tableau ni en vol, chacun à sa place",
    fixe && pendant && !menage() && monde.postits.length === 0 && monde.commandes.length === 0 && monde.jets.length === 0 && monde.eclats.length === 0
    && perso("a").pi === "bureau" && perso("c").pi === null && Object.keys(monde.occupe).length === 0, `fixe=${fixe} pendant=${pendant}`);
  s2.arreter(); Math.random = R;
}
{ // PI11 : données hostiles
  _banc.vider(); let err = null;
  const s = await scene();
  const mechant = (k) => [
    { id: "a", nom: "x".repeat(1e5) + "‮\u0000", couleur: "red;background:url(javascript:alert(1))", run: { etat: k % 2 ? "travaille" : "termine", tache: { toString() { throw new Error("piège"); } } } },
    { id: "b", nom: { a: 1 }, couleur: "#12345", run: { etat: ["travaille"], tache: "<img src=x onerror=alert(1)>".repeat(50) } },
    { id: "menage", nom: "Ménage", couleur: "#000000", perso: { sprite: 9 }, run: { etat: k % 3 ? "travaille" : "en_attente" } },
    { id: "c", nom: "C", couleur: "#ABCDEF", perso: { sprite: 10 }, run: { etat: "travaille", tache: "\u0007".repeat(500) } }, null, 42];
  try {
    s.maj(mechant(0), [{ nom: "Ménage", couleur: "#FFFFFF" }, { nom: MENAGE.id }], {}); s.demarrer();
    monde.poubelle = Array.from({ length: 50 }, () => "pas une couleur");
    for (let i = 0; i < 3000; i++) { ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts); if (i % 40 === 0) s.maj(mechant(i / 40 | 0), i % 80 ? [{ nom: "Ménage" }] : [], {}); }
  } catch (e) { err = e.message; }
  const couleurs = [...monde.postits.map((e) => e.couleur), ...monde.poubelle, ...[...monde.persos.values()].map((q) => q.piCouleur)];
  const menages = [...monde.persos.values()].filter((q) => q.menage);
  verif("PI11 données hostiles : aucune exception, couleurs validées, listes bornées, l'homme de ménage n'est jamais un agent",
    !err && couleurs.every((c) => /^#[0-9a-f]{6}$/i.test(c)) && monde.poubelle.length <= POUBELLE_MAX && menages.every((q) => q.id === MENAGE.id && !q.equipe && q.bureau === -1)
    && [...monde.persos.values()].every((q) => Number.isFinite(q.x) && Number.isFinite(q.y)), err || `poubelle=${monde.poubelle.length}, couleurs=${new Set(couleurs).size}`);
  s.arreter();
}
{ // PN1 : le tableau est vide — les douze places sont dans le tableau, sans se chevaucher
  const [x0, y0, x1, y1] = [591, 62, 947, 202], c = POSTIT.c;
  const dedans = POSTIT.places.every(([x, y]) => x >= x0 + 6 && y >= y0 + 6 && x + c <= x1 - 6 && y + c <= y1 - 6);
  const separes = POSTIT.places.every(([x, y], i) => POSTIT.places.every(([u, v], j) => i === j || Math.abs(x - u) >= c + 4 || Math.abs(y - v) >= c + 4));
  verif("PN1 douze places dans le tableau vide, au-dessus des têtes, sans chevauchement", POSTIT.places.length === 12 && dedans && separes && POSTIT.places.every(([, y]) => y + c <= 140));
}
{ // PN2 : la saleté est bornée ; à trois taches le ménage vient, serpillière pour les traces et la flaque, aspirateur pour le papier
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene();
  const maj = () => s.maj([ag("a", "en_attente"), ag("b", "en_attente")], [], {});
  maj(); s.demarrer(); images(4, maj);
  monde.salirApres = 1e9; monde.repasApres = 1e9;
  for (let i = 0; i < 40; i++) { salir("pas"); salir("flaque"); salir("papier", "pas une couleur"); }
  const borne = monde.saletes.length <= SALE.max && new Set(monde.saletes.map((x) => x.type + x.place)).size === monde.saletes.length
    && monde.saletes.every((x) => Number.isFinite(x.x) && Number.isFinite(x.y) && (x.c === null || /^#[0-9a-f]{6}$/i.test(x.c)));
  verif("PN2a saleté bornée, une tache par endroit, couleurs validées", borne, `${monde.saletes.length} taches`);
  monde.saletes = []; images(30, maj);
  const calme = !menage();
  salir("pas"); salir("flaque"); images(20, maj);
  const pasEncore = !menage();
  salir("papier", "#E5484D");
  const types = monde.saletes.map((x) => x.type).sort().join(",");
  const v = { entre: false, serp: 0, aspi: 0, dit: new Set(), surBureau: 0, fin: null, outils: new Set() };
  images(1500, maj, () => {
    const m = menage();
    if (!m) { if (v.entre && v.fin === null) v.fin = monde.t; return v.entre; }
    v.entre = true;
    if (m.outil === "serpilliere" && m.frotteA) v.serp++;
    if (m.outil === "aspirateur" && m.frotteA) v.aspi++;
    if (m.outil) v.outils.add(m.outil);
    if (m.bulle?.texte) v.dit.add(m.bulle.texte);
    if (m.chemin && surUnBureau(m)) v.surBureau++;
    return false;
  });
  verif("PN2b propre : personne ; deux taches : personne ; trois : il vient", calme && pasEncore && v.entre, types);
  verif("PN2c serpillière (traces, flaque), aspirateur (papier), puis plus une tache ; jamais sur un bureau ; il repart",
    v.serp > 30 && v.aspi > 15 && monde.saletes.length === 0 && v.surBureau === 0 && v.fin !== null && !menage() && !Object.values(monde.occupe).includes(MENAGE.id),
    `serpillière=${v.serp} aspirateur=${v.aspi} ; ${[...v.dit].join(" · ")}`);
  s.arreter(); Math.random = R;
}
{ // PN5 : taches sur les vitres — il se met devant la fenêtre, de dos, et passe le chiffon dessus
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene();
  const maj = () => s.maj([ag("a", "en_attente")], [], {});
  maj(); s.demarrer(); images(4, maj);
  monde.salirApres = 1e9; monde.repasApres = 1e9;
  for (let i = 0; i < 9; i++) salir("vitre");
  const VITRES = [[160, 8, 400, 164], [980, 8, 396, 164]];
  const vitres = monde.saletes.filter((x) => x.type === "vitre");
  const surVerre = vitres.every((x) => VITRES.some(([vx, vy, l, h]) => x.x - 14 >= vx && x.x + 14 <= vx + l && x.y - 9 >= vy && x.y + 10 <= vy + h));
  const v = { entre: false, chiffon: 0, deDos: 0, postes: new Set(), dit: new Set(), fin: null };
  images(1800, maj, () => {
    const m = menage();
    if (!m) { if (v.entre && v.fin === null) v.fin = monde.t; return v.entre; }
    v.entre = true;
    if (m.outil === "chiffon" && m.cible) { v.chiffon++; if (m.dir === "haut") v.deDos++; v.postes.add(m.x < 768 ? "fenetreG" : "fenetreD"); }
    if (m.bulle?.texte) v.dit.add(m.bulle.texte);
    return false;
  });
  verif("PN5 quatre taches au plus, toutes sur le verre ; il passe le chiffon, de dos, devant chaque fenêtre ; plus une tache ; il repart",
    vitres.length === SALE.vitre.length && surVerre && v.chiffon > 60 && v.deDos === v.chiffon && v.postes.has("fenetreG") && v.postes.has("fenetreD")
    && monde.saletes.length === 0 && v.fin !== null && !menage() && [...v.dit].some((x) => /chiffon/.test(x)),
    `${vitres.length} taches ; chiffon=${v.chiffon} ; ${[...v.postes].join(", ")} ; ${[...v.dit].join(" · ")}`);
  s.arreter(); Math.random = R;
}
{ // PN3 : le chat boit et mange, les niveaux baissent ; gamelle vide : il réclame, le ménage vient la remplir
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene();
  const maj = () => s.maj([ag("a", "travaille")], [], {});
  maj(); s.demarrer(); images(4, maj);
  monde.salirApres = 1e9;
  const c = monde.persos.get("chat");
  const repas = (quel) => { monde.repasApres = 0; monde.envie = "repas"; monde.envieRepas = quel; c.dodo = false; c.pose = "debout"; c.prochain = 0; const dit = new Set(); let mange = 0;
    images(600, maj, () => { if (c.bulle?.texte) dit.add(c.bulle.texte); if (c.mange) mange++; return monde.envie === null && !c.file.length && !c.chemin && mange + dit.size > 0; }); return { dit, mange }; };
  c.x = G.noeuds[G.idx["h-tab3"]].x; c.y = G.noeuds[G.idx["h-tab3"]].y; c.noeud = G.idx["h-tab3"];
  const r1 = repas("croq");
  const apres1 = monde.croq;
  const r2 = repas("eau");
  verif("PN3a croquettes puis eau : il mange, il boit, chaque niveau baisse d'un quart ; il ne garde pas la place",
    r1.mange > 20 && apres1 === 0.75 && r2.mange > 20 && monde.eau === 0.75 && !Object.values(monde.occupe).includes("chat"), `croq=${monde.croq} eau=${monde.eau} ; ${[...r1.dit, ...r2.dit].join(" · ")}`);
  monde.croq = 0;
  const r3 = repas("croq");
  let rempli = false, dit = new Set();
  images(1500, maj, () => { const m = menage(); if (m?.bulle?.texte) dit.add(m.bulle.texte); if (monde.croq === 1 && monde.eau === 1) rempli = true; return rempli && !m; });
  verif("PN3b gamelle vide : il réclame sans manger ; le ménage vient, remplit eau et croquettes, repart",
    r3.mange === 0 && [...r3.dit].some((x) => /Miaou/.test(x)) && rempli && !menage() && [...dit].some((x) => /croquettes/.test(x)), `${[...r3.dit].join(" · ")} ; ${[...dit].join(" · ")}`);
  s.arreter(); Math.random = R;
}
{ // PN4 : endurance avec tout ce petit monde — rien ne s'accumule, niveaux et taches bornés
  _banc.vider();
  const s = await scene(); let k = 0;
  const etats = ["en_attente", "travaille", "termine", "travaille", "besoin_aide", "en_attente"];
  const maj = () => s.maj(["a", "b", "c", "d"].map((id, i) => ag(id, etats[(i + (k >> 5)) % etats.length])), [], {});
  maj(); s.demarrer(); let pire = { sal: 0, jets: 0, ecl: 0, persos: 0 }, ok = true;
  images(12000, maj, () => { k++;
    pire = { sal: Math.max(pire.sal, monde.saletes.length), jets: Math.max(pire.jets, monde.jets.length), ecl: Math.max(pire.ecl, monde.eclats.length), persos: Math.max(pire.persos, monde.persos.size) };
    if (!(monde.eau >= 0 && monde.eau <= 1 && monde.croq >= 0 && monde.croq <= 1)) ok = false;
    return false; });
  verif("PN4 vingt minutes de bureau : taches ≤ " + SALE.max + ", niveaux entre 0 et 1, rien ne s'accumule",
    ok && pire.sal <= SALE.max && pire.jets <= 12 && pire.ecl <= 48 && pire.persos <= 10 && [...monde.persos.values()].every((q) => Number.isFinite(q.x) && Number.isFinite(q.y)), JSON.stringify(pire));
  s.arreter();
}
{ // PI12 : vider() remet tout à zéro
  _banc.vider();
  const vide = monde.persos.size === 0 && monde.postits.length === 0 && monde.commandes.length === 0 && monde.poubelle.length === 0 && monde.jets.length === 0
    && monde.eclats.length === 0 && monde.menageApres === 0 && [4, 5].includes(monde.seuil) && Object.keys(monde.occupe).length === 0
    && monde.saletes.length === 0 && monde.eau === 1 && monde.croq === 1;
  verif("PI12 vider() remet tout à zéro", vide);
}
console.log(echecs ? `\n${echecs} test(s) en échec` : "\nTout passe");
process.exit(echecs ? 1 : 0);

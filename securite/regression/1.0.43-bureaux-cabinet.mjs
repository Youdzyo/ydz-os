// Tests de régression 1.0.43 — les agents de l'appli Claude (« distants ») travaillent dans le bureau du patron.
// Ils entrent par la porte vitrée, vont jusqu'à la porte du patron (qui s'ouvre), disparaissent derrière ; tant qu'ils y
// sont, une bulle sort de la porte (« Travail en cours… », puis ce qu'ils font) ; tâche finie : ils ressortent, saluent et
// repartent. Conteneur uniquement, aucun réseau, source lue seule.
// Usage : node 1.0.43-bureaux-cabinet.mjs <chemin/vers/ui/js/bureaux.js>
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


const visiteur = (nom) => monde.persos.get("d:" + nom);
const dist = (nom, extra = {}) => ({ nom, couleur: "#B57BE0", tache: "Compare deux modpacks", etape: "lecture des sources", progression: 40, termine: false, distant: true, ...extra });
const pres = (p) => Math.abs(p.x - PORTE_PATRON.x) < 78 && Math.abs(p.y - PORTE_PATRON.y) < 34;

{ // PV1 : il arrive par la porte vitrée, va au bureau du patron (la porte s'ouvre), disparaît derrière — jamais devant le tableau
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene(); let liste = [];
  const maj = () => s.maj([ag("a", "en_attente"), ag("b", "en_attente")], liste, {});
  maj(); s.demarrer(); images(20, maj);
  monde.salirApres = 1e9; monde.repasApres = 1e9;
  liste = [dist("Claude-Recherche")]; maj();
  const v = { vu: false, depart: null, porteOuverte: 0, tableau: 0, surBureau: 0, dedans: null, porteFermeeEnPassant: 0 };
  images(900, maj, (i) => {
    const p = visiteur("Claude-Recherche"); if (!p) return false;
    if (!v.vu) { v.vu = true; v.depart = nomDe(p.noeud); }
    if (p.alpha !== 0 && /^tableau/.test(nomDe(p.noeud)) && !p.chemin) v.tableau++;
    if (p.alpha !== 0 && p.chemin && surUnBureau(p)) v.surBureau++;
    if (p.alpha !== 0 && p.x > PORTE_PATRON.seuil) { if (monde.porteP > 0.9) v.porteOuverte++; else v.porteFermeeEnPassant++; }
    if (p.cabinet && v.dedans === null) v.dedans = i;
    return p.cabinet && monde.porteP === 0;
  });
  const p = visiteur("Claude-Recherche");
  verif("PV1 arrivé par la porte vitrée, il entre dans le bureau du patron par sa porte ouverte et disparaît ; la porte se referme",
    v.depart === "dehors" && v.dedans !== null && p.cabinet && p.alpha === 0 && nomDe(p.noeud) === "patron-dedans" && !p.file.length && v.porteOuverte > 3 && v.porteFermeeEnPassant === 0
    && v.tableau === 0 && v.surBureau === 0 && monde.porteP === 0 && Object.keys(monde.occupe).every((k) => monde.occupe[k] !== p.id),
    `entré après ${(v.dedans / 10).toFixed(1)} s ; porte ouverte pendant ${v.porteOuverte} images`);

  // PV2 : la bulle sort de la porte : « Travail en cours… », puis ce qu'il fait ; elle s'efface ; jamais deux à la fois
  const dits = [], ancres = new Set(); let simultanees = 0, sansBulle = 0;
  liste = [dist("Claude-Recherche"), dist("Claude-Code", { etape: "écrit les tests" })]; maj();
  images(900, maj, () => {
    const dedans = [...monde.persos.values()].filter((q) => q.visite && q.cabinet);
    const parlent = dedans.filter((q) => q.bulle);
    if (parlent.length > 1) simultanees++;
    if (!parlent.length) sansBulle++;
    for (const q of parlent) if (dits[dits.length - 1] !== q.bulle.texte) dits.push(q.bulle.texte);
    return false;
  });
  const deux = visiteur("Claude-Code");
  verif("PV2 la bulle de la porte : « Travail en cours… », et ce que chacun fait, à tour de rôle, une seule à la fois, avec des silences",
    dits.includes("Travail en cours…") && dits.some((x) => x.startsWith("Claude-Recherche : lecture des sources")) && dits.some((x) => x.startsWith("Claude-Code : écrit les tests"))
    && simultanees === 0 && sansBulle > 100 && dits.length >= 6 && deux && deux.cabinet && deux.alpha === 0,
    `${dits.length} bulles : ${[...new Set(dits)].join(" · ")}`);

  // PV3 : tâche finie : la porte s'ouvre, il ressort, salue, repart par la porte vitrée et disparaît de la scène ; l'autre reste
  liste = [dist("Claude-Recherche", { termine: true }), dist("Claude-Code", { etape: "écrit les tests" })]; maj();
  const w = { sorti: false, porte: 0, salut: "", piste: [], fermeEnPassant: 0 };
  images(900, maj, () => {
    const q = visiteur("Claude-Recherche"); if (!q) return true;
    if (q.alpha !== 0) { w.sorti = true; if (q.x > PORTE_PATRON.seuil) { if (monde.porteP > 0.9) w.porte++; else w.fermeEnPassant++; } }
    if (q.bulle?.texte) w.salut = q.bulle.texte;
    const n = nomDe(q.noeud); if (w.piste[w.piste.length - 1] !== n) w.piste.push(n);
    return q.part && q.alpha === 0 && !q.file.length;
  });
  const parti = visiteur("Claude-Recherche");
  verif("PV3 fini : il ressort par la porte du patron (ouverte), salue, repart par la porte vitrée et disparaît ; l'autre travaille toujours",
    w.sorti && w.porte > 3 && w.fermeEnPassant === 0 && w.salut.length > 0 && w.piste.includes("d0") && w.piste[w.piste.length - 1] === "dehors" && parti.part && parti.alpha === 0 && !parti.cabinet
    && visiteur("Claude-Code")?.cabinet === true, `${w.piste.join(" → ")} ; « ${w.salut} » ; porte ouverte ${w.porte}, fermée en passant ${w.fermeEnPassant}`);

  // PV3 bis : il reprend une tâche : il revient par la porte vitrée et retourne dans le bureau du patron
  liste = [dist("Claude-Recherche", { etape: "rédige la synthèse" }), dist("Claude-Code", { etape: "écrit les tests" })]; maj();
  images(900, maj, () => visiteur("Claude-Recherche")?.cabinet === true && monde.porteP === 0);
  const revenu = visiteur("Claude-Recherche");
  verif("PV3b il reprend une tâche : il revient et retourne dans le bureau du patron", revenu.cabinet && revenu.alpha === 0 && !revenu.fini && !revenu.part && nomDe(revenu.noeud) === "patron-dedans");

  // PV4 : il n'est plus dans la liste (sans « terminé ») : il ressort et s'en va quand même ; la porte se referme ; rien ne traîne
  liste = []; maj();
  images(1200, maj, () => ![...monde.persos.values()].some((q) => q.visite) && monde.porteP === 0);
  verif("PV4 retirés de la liste : ils ressortent et s'en vont ; plus aucun visiteur, porte fermée",
    ![...monde.persos.values()].some((q) => q.visite) && monde.porteP === 0);
  s.arreter(); Math.random = R;
}
{ // PV5 : affichage direct (page cachée, mouvement réduit) : il est dans le bureau du patron, invisible, sans animation
  _banc.vider(); Math.random = () => 0.5; reduit = true;
  const s = await scene();
  const maj = () => s.maj([ag("a", "en_attente")], [dist("Claude-Recherche")], {});
  maj(); s.demarrer(); images(5, maj);
  const p = visiteur("Claude-Recherche");
  verif("PV5 mouvement réduit : posé directement dans le bureau du patron, invisible", Boolean(p) && p.cabinet && p.alpha === 0 && nomDe(p.noeud) === "patron-dedans" && !p.chemin && !p.file.length);
  s.arreter(); reduit = false; Math.random = R;
}
{ // PV6 : volume et données hostiles : huit visiteurs au plus, noms et étapes nettoyés, tout le monde finit dans le bureau du patron
  _banc.vider(); Math.random = () => 0.5;
  const s = await scene();
  const hostiles = Array.from({ length: 40 }, (_, i) => dist("V" + i + "<img src=x onerror=1>".repeat(3), { etape: "x".repeat(5000), couleur: "javascript:alert(1)" }));
  const maj = () => s.maj([ag("a", "en_attente")], hostiles, {});
  maj(); s.demarrer(); let ok = true, max = 0;
  images(2400, maj, () => { const vs = [...monde.persos.values()].filter((q) => q.visite); max = Math.max(max, vs.length);
    for (const q of vs) { if (!Number.isFinite(q.x) || !Number.isFinite(q.y) || q.nom.length > 24 || !/^#[0-9a-f]{6}$/i.test(q.couleur) || (q.bulle?.texte || "").length > 120) ok = false; }
    return false; });
  const vs = [...monde.persos.values()].filter((q) => q.visite);
  verif("PV6 quarante visiteurs hostiles : huit au plus, noms ≤ 24, couleurs validées, bulles courtes, tous dans le bureau du patron",
    ok && max <= 8 && vs.length > 0 && vs.every((q) => q.cabinet && q.alpha === 0), `${max} au plus`);
  s.arreter(); Math.random = R;
}
console.log(echecs ? `\n${echecs} test(s) en échec` : "\nTout passe");
process.exit(echecs ? 1 : 0);

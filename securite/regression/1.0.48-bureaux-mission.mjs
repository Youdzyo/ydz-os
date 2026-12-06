// Tests de régression 1.0.48 — la mission d'équipe dans la scène des bureaux.
// Une tâche confiée à plusieurs agents : le patron colle au tableau un GRAND post-it multicolore (une bande par membre),
// l'annonce à toute l'équipe ; les membres se réunissent devant le tableau, disent leur part, retournent travailler (sans
// post-it à eux) ; synthèse par le rapporteur ; réussite : fête d'équipe, le rapporteur décroche le grand post-it et le
// jette ; erreur ou question : le patron vient le décrocher ; annulée ou effacée : il disparaît. Conteneur uniquement,
// aucun réseau, source lue seule.
// Usage : node 1.0.48-bureaux-mission.mjs <chemin/vers/ui/js/bureaux.js>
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

const { creerScene, PATRON, entraide, _banc } = await import(pathToFileURL(resolve(process.argv[2])).href);
const { monde, G, BUREAUX, MENAGE, POSTIT, GRAND, REUNION, POUBELLE_MAX, boiteGrand, lireMission } = _banc;
await new Promise((r) => setTimeout(r, 20));          // les fausses images « chargent »
let ts = performance.now();
const R = Math.random;
let echecs = 0;
const verif = (nom, ok, detail) => { if (!ok) echecs++; console.log((ok ? "OK    " : "ECHEC ") + nom + (detail ? " — " + detail : "")); };
const scene = async () => { const s = creerScene(new HTMLCanvasElement()); await new Promise((r) => setTimeout(r, 0)); return s; };
const COUL = ["#E5484D", "#2E9E57", "#5B6CB8", "#E8A33D", "#B57BE0", "#17A2B8"];
const couleur = (id) => COUL[id.charCodeAt(0) % 6];
const ag = (id, etat, extra = {}) => ({ id, nom: id.toUpperCase(), couleur: couleur(id), perso: {}, run: { etat, tache: "Tâche de " + id, etapes: ["étape 1"] }, ...extra });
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

// ---- la mission, telle que le service la donne (contrat 1.0.48)
/** Un agent ; n : le numéro de mission que porte son run (absent : tâche individuelle). */
const agM = (id, etat, n) => ag(id, etat, Number.isInteger(n) ? { run: { etat, tache: "Tâche de " + id, etapes: ["étape 1"], mission: n } } : {});
const mis = (n, etat, phase, ids, extra = {}) => ({ n, tache: "Audit complet de la tour", etat, phase, progression: 10,
  membres: ids.map((id) => ({ id, nom: id.toUpperCase(), couleur: couleur(id), part: "les alertes de " + id.toUpperCase(), etat: "travaille", note: "" })),
  rapporteur: ids[ids.length - 1], resultat: null, debut: 1, fin: null, ...extra });
/** Un banc : des agents (ids), une mission (M) et l'état de chacun (E[id] = [etat, n de mission ou null]). */
async function banc(ids) {
  _banc.vider();
  const s = await scene();
  const b = { s, ids, M: null, E: Object.fromEntries(ids.map((i) => [i, ["en_attente", null]])) };
  b.maj = () => s.maj(b.ids.map((i) => agM(i, ...b.E[i])), [], {}, { tour: "ok", mission: b.M });
  b.lancer = (n, membres, phase = "reunion", extra = {}) => { b.M = mis(n, "travaille", phase, membres, extra); membres.forEach((i) => { b.E[i] = ["travaille", n]; }); };
  /** Fin de mission : "termine", "erreur", "besoin_aide" (les runs gardent la mission), "annulee" ou null (les membres
   *  sont remis en attente, sans mission). */
  b.finir = (etat, extra = {}) => {
    const n = b.M.n, ids2 = b.M.membres.map((x) => x.id);
    if (etat === null || etat === "annulee") { b.M = etat ? { ...b.M, etat } : null; ids2.forEach((i) => { b.E[i] = ["en_attente", null]; }); }
    else { b.M = { ...b.M, etat, phase: "fini", progression: 100, ...extra }; ids2.forEach((i) => { b.E[i] = [etat, n]; }); }
  };
  return b;
}
const g = () => monde.grand;
/** Le calme : ces agents assis à leur place, le patron rentré, pas de ménage, aucune file en cours, plus de grand post-it. */
const calme = (ids) => ids.every((i) => assisASaPlace(perso(i))) && dansSonBureau(patron()) && !menage()
  && [...monde.persos.values()].every((q) => q.chat || !q.file.length) && !g() && ![...monde.persos.values()].some((q) => q.reunion || Array.isArray(q.tient));
const boites = (a, b) => a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[2] && b[1] < a[1] + a[2];
/** Les invariants de chaque image : personne à pied sur un bureau, personne de coincé, listes bornées, positions finies,
 *  aucun post-it individuel pour un membre, le grand post-it ne recouvre aucun post-it de tâche. */
function surveillant() {
  const v = { surBureau: 0, coince: 0, bornes: 0, nonFini: 0, piMembre: 0, recouvre: 0, deuxGrands: 0 }, fige = new Map();
  v.obs = () => {
    const tous = [...monde.persos.values()];
    if (monde.postits.length > 6 || monde.commandes.length > 6 || monde.confettis.length >= 400 || monde.jets.length > 12 || monde.poubelle.length > POUBELLE_MAX || monde.persos.size > 24) v.bornes++;
    for (const p of tous) {
      if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) v.nonFini++;
      if (!p.chat && p.alpha !== 0 && p.chemin && surUnBureau(p)) v.surBureau++;
      if (p.chemin) { const d = fige.get(p.id); if (d && d.x === p.x && d.y === p.y) { if (++d.n > 40) v.coince++; } else fige.set(p.id, { x: p.x, y: p.y, n: 0 }); } else fige.delete(p.id);
      if (p.equipe && p.missionN !== null && (p.pi || monde.commandes.includes(p.id) || monde.postits.some((e) => e.id === p.id))) v.piMembre++;
    }
    const gr = g();
    if (gr && gr.etape === "tableau") {
      const bg = boiteGrand(gr.paire);
      if (monde.postits.some((e) => boites(bg, [...POSTIT.places[e.place], POSTIT.c]))) v.recouvre++;
    }
    if (tous.filter((q) => Array.isArray(q.tient)).length + (gr && gr.etape === "tableau" ? 1 : 0) > 2) v.deuxGrands++;
  };
  v.ok = () => !v.surBureau && !v.coince && !v.bornes && !v.nonFini && !v.piMembre && !v.recouvre && !v.deuxGrands;
  v.dire = () => JSON.stringify({ surBureau: v.surBureau, coince: v.coince, bornes: v.bornes, nonFini: v.nonFini, piMembre: v.piMembre, recouvre: v.recouvre, deuxGrands: v.deuxGrands });
  return v;
}
/** Pendant la réunion : les membres arrivés (immobiles à leur place) ne se chevauchent pas, et personne d'autre ne s'y tient. */
function chevauchements() {
  const la = [...monde.persos.values()].filter((p) => p.reunion && !p.chemin && !p.file.length);
  let n = 0;
  for (const p of la) for (const q of monde.persos.values()) {
    if (q === p || q.chat || q.alpha === 0 || q.chemin) continue;
    if (Math.hypot(p.x - q.x, p.y - q.y) < (q.reunion ? 60 : 30)) n++;
  }
  return n;
}
const ANNONCE = /^(Pour toute l'équipe|Mission d'équipe|Tout le monde|Une mission pour toute l'équipe)/;
const RETRAIT = { erreur: /échoué|n'a pas marché|Échec/, besoin_aide: /précisions|info|réponse dans l'appli/, termine: /Bravo|Beau travail/ };
const PLACES = [...REUNION.avant, ...REUNION.arriere];

{ // MS1 : le cycle complet d'une mission à deux membres (b puis a : le grand post-it suit cet ordre), c non membre
  const b = await banc(["a", "b", "c"]); Math.random = () => 0.5;
  b.maj(); b.s.demarrer(); images(20, b.maj);
  b.lancer(1, ["b", "a"]);
  const surv = surveillant();
  const v = { sortie: false, enMain: 0, couleursMain: null, annonce: "", grand: null, places: new Set(), dits: new Set(), depart: "", chev: 0, dos: true, reunion: false };
  images(900, b.maj, () => {
    surv.obs();
    const p = patron(), gr = g();
    if (p.alpha === 1) v.sortie = true;
    if (Array.isArray(p.tient) && p.chemin) { v.enMain++; v.couleursMain = p.tient.join(","); }
    if (p.bulle?.texte && ANNONCE.test(p.bulle.texte)) v.annonce = p.bulle.texte;
    if (gr && gr.etape === "tableau" && !v.grand) v.grand = { ...gr, boite: boiteGrand(gr.paire) };
    if (gr?.reunion === 1) {
      v.reunion = true; v.chev += chevauchements();
      for (const id of ["a", "b"]) {
        const q = perso(id);
        if (q.reunion && !q.chemin && !q.file.length) { v.places.add(id + ":" + nomDe(q.noeud)); if (q.dir !== "haut") v.dos = false; }
        if (q.bulle?.texte) { if (/alertes de/.test(q.bulle.texte)) v.dits.add(q.bulle.texte); else if (/parti|On s'y met|Au travail/.test(q.bulle.texte)) v.depart = q.bulle.texte; }
      }
    }
    return v.reunion && gr?.reunion === 2 && ["a", "b"].every((i) => assisASaPlace(perso(i))) && dansSonBureau(p);
  });
  verif("MS1a le patron sort avec le grand post-it en main, aux couleurs des membres dans l'ordre (b puis a)",
    v.sortie && v.enMain > 10 && v.couleursMain === [couleur("b"), couleur("a")].join(","), `${v.enMain} images en main, couleurs ${v.couleursMain}`);
  const bx = v.grand?.boite;
  const autres = v.grand ? POSTIT.places.filter((_, i) => !GRAND.paires[v.grand.paire].includes(i)) : [];
  verif("MS1b collé au tableau, une fois et demie un post-it de tâche, sans recouvrir aucune autre place ; annoncé à toute l'équipe",
    v.grand && v.grand.couleurs.join(",") === [couleur("b"), couleur("a")].join(",") && bx[2] >= POSTIT.c * 1.5 && bx[0] > 597 && bx[0] + bx[2] < 941 && bx[1] > 62 && bx[1] + bx[2] < 140
    && autres.every(([x, y]) => !boites(bx, [x, y, POSTIT.c])) && ANNONCE.test(v.annonce), `boîte ${bx?.map(Math.round)} « ${v.annonce} »`);
  verif("MS1c réunion : chacun à une place distincte devant le tableau, tourné vers lui, sans chevauchement ; chacun dit sa part, puis « C'est parti ! »",
    v.places.size === 2 && [...v.places].every((x) => PLACES.includes(x.split(":")[1])) && new Set([...v.places].map((x) => x.split(":")[1])).size === 2 && v.dos && !v.chev
    && v.dits.has("Pour moi : les alertes de A.") && v.dits.has("Pour moi : les alertes de B.") && Boolean(v.depart),
    `${[...v.places].join(" ")} ; ${[...v.dits].join(" · ")} ; « ${v.depart} » ; chevauchements=${v.chev}`);
  verif("MS1d retour : les deux assis à leur bureau, le patron rentré, le grand post-it reste au tableau ; aucun post-it individuel",
    g()?.etape === "tableau" && ["a", "b"].every((i) => assisASaPlace(perso(i)) && perso(i).pi === null) && dansSonBureau(patron()) && monde.commandes.length === 0 && monde.postits.length === 0);
  b.M = { ...b.M, phase: "travail", membres: b.M.membres.map((x) => (x.id === "a" ? { ...x, etat: "termine" } : x)) };
  images(100, b.maj, surv.obs);
  const travail = ["a", "b"].every((i) => assisASaPlace(perso(i)) && perso(i).etat === "travaille" && perso(i).pi === null) && g()?.etape === "tableau" && dansSonBureau(patron());
  b.M = { ...b.M, phase: "synthese" };
  let redige = "";
  images(300, b.maj, () => { surv.obs(); if (perso("a").bulle?.texte === "Je rédige la réponse…") redige = perso("a").bulle.texte; return Boolean(redige); });
  verif("MS1e travail : chacun à son bureau, le grand post-it au tableau ; synthèse : le rapporteur dit « Je rédige la réponse… »", travail && Boolean(redige));
  b.finir("termine", { resultat: "Tout va bien sur les trois Pi." });
  const w = { conf: 0, sauts: new Set(), joie: new Set(), auTableau: false, tient: 0, bilan: "", jet: false, poubelle: 0 };
  const t0 = monde.t;
  images(3000, b.maj, () => {
    surv.obs();
    w.conf = Math.max(w.conf, monde.confettis.length);
    for (const id of ["a", "b"]) {
      const q = perso(id);
      if (monde.t - q.saut < 0.2) w.sauts.add(id);
      if (/Bravo|accomplie|réussi|Bien joué|Beau travail/.test(q.bulle?.texte || "")) w.joie.add(id);
    }
    const a = perso("a");
    if (/^tableau/.test(nomDe(a.noeud) || "") && !a.chemin) w.auTableau = true;
    if (Array.isArray(a.tient)) w.tient++;
    if (a.bulle?.texte?.startsWith("Réponse")) w.bilan = a.bulle.texte;
    if (monde.jets.length) w.jet = true;
    w.poubelle = monde.poubelle.length;
    return w.poubelle && calme(["a", "b"]);
  });
  verif("MS1f réussie : fête d'équipe (confettis, les deux sautent de joie et le disent)", w.conf > 30 && w.sauts.size === 2 && w.joie.size === 2, `confettis=${w.conf}`);
  verif("MS1g le rapporteur décroche le grand post-it, dit la réponse, le jette dans la poubelle",
    w.auTableau && w.tient > 10 && w.bilan === "Réponse : Tout va bien sur les trois Pi." && w.jet && w.poubelle === 1 && !g(), `« ${w.bilan} »`);
  verif("MS1h retour au calme : chacun assis, le patron rentré, aucune file en cours, plus de grand post-it ; invariants tenus",
    calme(["a", "b"]) && surv.ok() && monde.t - t0 < 200, `${(monde.t - t0).toFixed(0)} s ; ${surv.dire()}`);
  b.s.arreter(); Math.random = R;
}

{ // MS2 : une mission très rapide — finie pendant la pose, pendant la réunion, ou avant même que le patron sorte
  const cas = [["pendant la pose", () => g()?.etape === "route"], ["pendant la réunion", () => g()?.reunion === 1 && ["a", "b", "c"].some((i) => perso(i).chemin)],
    ["avant que le patron sorte (il aide un collègue)", () => g()?.etape === "attente" && monde.t > 3]];
  for (const [nom, quand] of cas) {
    const b = await banc(["a", "b", "c", "d"]); Math.random = () => 0.5;
    const occupe = nom.startsWith("avant");
    if (occupe) b.E.d = ["erreur", null];
    b.maj(); b.s.demarrer(); images(30, b.maj);
    b.lancer(7, ["a", "b", "c"]);
    const surv = surveillant();
    const arrive = images(600, b.maj, () => { surv.obs(); return quand(); });
    b.finir("termine");
    // (la boule du grand post-it a la couleur de sa première bande, celle de a ; d, aidé par le patron, jette aussi le sien)
    const v = { tableau: false, reunion: false, conf: 0, poubelle: 0 };
    images(4000, b.maj, (i) => {
      surv.obs();
      if (occupe && i === 350) b.E.d = ["en_attente", null];          // il a fini d'aider : il pourra rentrer
      if (g()?.etape === "tableau") v.tableau = true;
      if (g()?.reunion === 1) v.reunion = true;
      v.conf = Math.max(v.conf, monde.confettis.length); v.poubelle = monde.poubelle.filter((c) => c === couleur("a")).length;
      return i > 360 && v.poubelle && calme(["a", "b", "c", "d"]);
    });
    verif(`MS2 finie ${nom} : pose achevée, réunion ${nom.includes("réunion") ? "écourtée" : "sautée"}, fête, grand post-it décroché, retour au calme`,
      arrive < 600 && v.tableau && v.conf > 0 && v.poubelle === 1 && !v.reunion && calme(["a", "b", "c", "d"]) && surv.ok(),
      `déclenché à ${arrive} ; réunion=${v.reunion} confettis=${v.conf} poubelle=${v.poubelle} ; ${surv.dire()}`);
    b.s.arreter(); Math.random = R;
  }
}

{ // MS3 : besoin_aide, erreur, annulée, effacée — à chaque étape
  const etapes = [["attente", () => g()?.etape === "attente" && monde.t > 3], ["route", () => g()?.etape === "route"],
    ["réunion", () => g()?.reunion === 1 && [...monde.persos.values()].some((q) => q.reunion && !q.chemin && !q.file.length)],
    ["travail", () => g()?.reunion === 2 && ["a", "b"].every((i) => assisASaPlace(perso(i)))], ["synthèse", () => g()?.reunion === 2 && ["a", "b"].every((i) => assisASaPlace(perso(i)))]];
  for (const fin of ["besoin_aide", "erreur", "annulee", null]) {
    const res = [];
    for (const [etape, quand] of etapes) {
      const b = await banc(["a", "b", "c"]); Math.random = () => 0.5;
      if (etape === "attente") b.E.c = ["erreur", null];                // le patron est occupé à aider c
      b.maj(); b.s.demarrer(); images(30, b.maj);
      b.lancer(3, ["a", "b"], etape === "synthèse" ? "synthese" : "reunion");
      const surv = surveillant();
      const arrive = images(900, b.maj, () => { surv.obs(); return quand(); });
      const posee = g()?.etape === "tableau" || g()?.etape === "route";
      b.finir(fin);
      const t0 = monde.t;
      const v = { conf: false, retrait: "", tient: false, vaAuBureau: false, disparu: null, debout: false };
      images(3000, b.maj, (i) => {
        surv.obs();
        if (etape === "attente" && i === 120) b.E.c = ["en_attente", null];
        const p = patron();
        if (monde.confettis.length) v.conf = true;
        if (p.bulle?.texte && Object.values(RETRAIT).some((r) => r.test(p.bulle.texte))) v.retrait = p.bulle.texte;
        if (Array.isArray(p.tient) && monde.t > t0) v.tient = true;
        if (/^patron[0-5]$/.test(nomDe(p.noeud) || "") && ["a", "b"].some((id) => nomDe(p.noeud) === "patron" + perso(id).bureau)) v.vaAuBureau = true;
        if (["a", "b"].some((id) => perso(id).pose === "debout" && !perso(id).chemin && !perso(id).file.length && perso(id).bulle?.icone)) v.debout = true;
        if (!g() && v.disparu === null) v.disparu = monde.t - t0;
        return i > 130 && calme(["a", "b", "c"]);
      });
      const ceremonie = (fin === "erreur" || fin === "besoin_aide") && posee;
      const ok = arrive < 900 && !v.conf && !v.vaAuBureau && !v.debout && calme(["a", "b", "c"]) && surv.ok()
        && (ceremonie ? RETRAIT[fin].test(v.retrait) && v.tient : fin === "annulee" || fin === null ? v.disparu !== null && v.disparu < 0.5 && !v.retrait : true);
      if (!ok) res.push(`${etape} (déclenché à ${arrive}, posé=${posee}) : ${JSON.stringify(v)} ; ${surv.dire()}`);
      b.s.arreter(); Math.random = R;
    }
    verif(`MS3 mission ${fin === null ? "effacée" : fin} en attente, en route, en réunion, au travail, en synthèse : ${fin === "erreur" || fin === "besoin_aide" ? "le patron vient le décrocher (bulle adaptée), " : "le grand post-it disparaît aussitôt, "}pas de fête, personne ne reste debout à appeler, retour au calme`,
      !res.length, res.join(" | "));
  }
}

{ // MS4 : une nouvelle mission arrive pendant la fin de la précédente
  const b = await banc(["a", "b", "c"]); Math.random = () => 0.5;
  b.maj(); b.s.demarrer(); images(20, b.maj);
  b.lancer(1, ["a", "b"], "travail");
  const surv = surveillant();
  images(900, b.maj, () => { surv.obs(); return g()?.reunion === 2 && ["a", "b"].every((i) => assisASaPlace(perso(i))); });
  b.finir("termine");
  images(300, b.maj, () => { surv.obs(); return g()?.fin === "fete" && monde.confettis.length > 0; });
  b.lancer(2, ["b", "c"]); b.E.a = ["termine", 1];
  let remplace = null, reunion = new Set(), n2 = false;
  images(1500, b.maj, (i) => {
    surv.obs();
    if (g()?.n === 2 && remplace === null) remplace = i;
    if (g()?.n === 2) n2 = true;
    if (g()?.reunion === 1) for (const q of monde.persos.values()) if (q.reunion) reunion.add(q.id);
    return g()?.n === 2 && g()?.reunion === 2 && ["b", "c"].every((id) => assisASaPlace(perso(id)));
  });
  const couleurs2 = g()?.couleurs.join(",");
  b.finir("termine");
  images(4000, b.maj, () => { surv.obs(); return calme(["a", "b", "c"]); });
  verif("MS4 nouvelle mission pendant la fête de la précédente : son grand post-it remplace l'ancien (jamais deux), ses membres (b, c) se réunissent, tout finit au calme",
    remplace !== null && remplace <= 2 && n2 && [...reunion].sort().join(",") === "e:b,e:c" && couleurs2 === [couleur("b"), couleur("c")].join(",") && calme(["a", "b", "c"]) && surv.ok(),
    `remplacé à l'image ${remplace} ; réunion ${[...reunion].join(",")} ; ${surv.dire()}`);
  b.s.arreter(); Math.random = R;
}

{ // MS5 : les membres n'ont pas de post-it à eux, pendant que les non-membres ont le leur (au tableau en même temps que le grand)
  const b = await banc(["a", "b", "c", "d", "e", "f"]); Math.random = () => 0.5;
  b.maj(); b.s.demarrer(); images(20, b.maj);
  b.lancer(4, ["a", "b"]);
  ["c", "d", "e", "f"].forEach((i) => { b.E[i] = ["travaille", null]; });
  const surv = surveillant();
  let ensemble = 0, maxTableau = 0;
  const fin = images(3000, b.maj, () => {
    surv.obs();
    if (g()?.etape === "tableau" && monde.postits.length) ensemble++;
    maxTableau = Math.max(maxTableau, monde.postits.length);
    return g()?.reunion === 2 && ["c", "d", "e", "f"].every((i) => perso(i).pi === "bureau" && assisASaPlace(perso(i))) && ["a", "b"].every((i) => assisASaPlace(perso(i)));
  });
  verif("MS5 deux membres sans post-it, quatre non-membres avec le leur : grand post-it et post-it de tâche au tableau ensemble, sans se recouvrir",
    fin < 3000 && ensemble > 10 && maxTableau >= 2 && ["a", "b"].every((i) => perso(i).pi === null) && surv.ok(), `${(fin / 10).toFixed(0)} s ; ensemble=${ensemble} max=${maxTableau} ; ${surv.dire()}`);
  // un membre qui avait encore le post-it d'une tâche précédente sur son bureau : il disparaît (à la poubelle), sans commande
  b.finir("termine"); images(2000, b.maj, () => calme(["a", "b"]) );
  b.E.a = ["travaille", null]; images(400, b.maj, () => perso("a").pi === "bureau");
  const avant = perso("a").pi, poubelle = monde.poubelle.length;
  b.lancer(5, ["a", "b"]);
  images(40, b.maj, surv.obs);
  verif("MS5b son post-it d'une tâche précédente part à la poubelle quand il rejoint une mission ; aucune commande pour lui",
    avant === "bureau" && perso("a").pi === null && monde.poubelle.length === poubelle + 1 && !monde.commandes.includes("e:a") && surv.ok(), `avant=${avant}`);
  b.s.arreter(); Math.random = R;
}

{ // MS6 : six membres — deux rangs devant le tableau, sans chevauchement, puis chacun à son bureau
  const ids = ["a", "b", "c", "d", "e", "f"];
  const b = await banc(ids); Math.random = () => 0.5;
  b.maj(); b.s.demarrer(); images(20, b.maj);
  b.lancer(6, ids);
  const surv = surveillant();
  const v = { places: new Map(), chev: 0, dits: new Set(), tous: 0 };
  const fin = images(2000, b.maj, () => {
    surv.obs();
    if (g()?.reunion === 1) {
      v.chev += chevauchements();
      const la = ids.map(perso).filter((q) => q.reunion && !q.chemin && !q.file.length);
      if (la.length === 6) v.tous++;
      for (const q of la) v.places.set(q.id, nomDe(q.noeud));
      for (const q of ids.map(perso)) if (/alertes de/.test(q.bulle?.texte || "")) v.dits.add(q.id);
    }
    return g()?.reunion === 2 && ids.every((i) => assisASaPlace(perso(i))) && dansSonBureau(patron());
  });
  const lieux = [...v.places.values()];
  verif("MS6 six membres : six places distinctes (quatre au tableau, deux au second rang), tous réunis en même temps sans chevauchement, chacun parle, tous rentrent",
    fin < 2000 && new Set(lieux).size === 6 && lieux.every((n) => PLACES.includes(n)) && lieux.filter((n) => REUNION.arriere.includes(n)).length === 2 && v.tous > 5 && !v.chev
    && v.dits.size === 6 && g()?.couleurs.join(",") === ids.map(couleur).join(",") && surv.ok(),
    `${lieux.join(" ")} ; ensemble ${v.tous} images ; parlé : ${v.dits.size} ; chevauchements=${v.chev} ; ${surv.dire()}`);
  b.s.arreter(); Math.random = R;
}

{ // MS7 : un membre retiré de l'équipe pendant la réunion ; le rapporteur retiré pendant le travail (le patron le remplace)
  const b = await banc(["a", "b", "c"]); Math.random = () => 0.5;
  b.maj(); b.s.demarrer(); images(20, b.maj);
  b.lancer(8, ["a", "b", "c"]);
  b.M.rapporteur = "b";
  const surv = surveillant();
  images(900, b.maj, () => { surv.obs(); return g()?.reunion === 1 && perso("c").reunion && perso("c").chemin; });
  b.ids = ["a", "b"]; b.M = { ...b.M, membres: b.M.membres.filter((x) => x.id !== "c") };
  let cPart = false;
  images(1500, b.maj, () => { surv.obs(); if (perso("c")?.part) cPart = true; return g()?.reunion === 2 && ["a", "b"].every((i) => assisASaPlace(perso(i))); });
  const deux = g()?.couleurs.length === 2 && cPart && !perso("c");
  b.ids = ["a"]; b.M = { ...b.M, membres: b.M.membres.filter((x) => x.id !== "b") };
  images(200, b.maj, surv.obs);
  b.finir("termine");
  let bravo = "", conf = 0;
  images(3000, b.maj, () => { surv.obs(); conf = Math.max(conf, monde.confettis.length); if (RETRAIT.termine.test(patron().bulle?.texte || "")) bravo = patron().bulle.texte; return calme(["a"]); });
  verif("MS7 membre retiré : il s'en va, la réunion continue à deux (deux bandes) ; rapporteur retiré : fête, puis le patron décroche le grand post-it",
    deux && conf > 0 && Boolean(bravo) && calme(["a"]) && surv.ok(), `deux=${deux} « ${bravo} » ; ${surv.dire()}`);
  b.s.arreter(); Math.random = R;
}

{ // MS8 : données mal formées ou hostiles
  const eq = ["a", "b", "c"].map((i) => agM(i, "travaille", 1));
  const piege = { get n() { throw new Error("piège"); } };
  const mauvaises = [null, undefined, 5, "mission", [], [mis(1, "travaille", "reunion", ["a"])], { ...mis(1, "travaille", "reunion", ["a"]), n: 1.5 },
    { ...mis(1, "travaille", "reunion", ["a"]), n: "3" }, { ...mis(1, "travaille", "reunion", ["a"]), n: -1 }, { ...mis(1, "travaille", "reunion", ["a"]), n: NaN },
    { ...mis(1, "travaille", "reunion", ["a"]), n: Infinity }, { ...mis(1, "travaille", "reunion", ["a"]), n: 2 ** 60 }, { ...mis(1, "bof", "reunion", ["a"]) },
    { ...mis(1, "travaille", "reunion", []), membres: "abc" }, mis(1, "travaille", "reunion", ["x", "y", "z"]), piege,
    { n: 1, etat: "travaille", membres: [{ id: { toString() { throw new Error("piège"); } } }, { id: null }, 42, "a"] }];
  const rejetees = mauvaises.map((v) => { try { return lireMission(v, eq); } catch (e) { return "exception " + e.message; } });
  verif("MS8a mal formée (type, n non entier ou négatif, état inconnu, membres inconnus ou absents, piège) : ignorée sans erreur",
    rejetees.every((x) => x === null), rejetees.map((x, i) => (x === null ? "" : i + ":" + JSON.stringify(x))).filter(Boolean).join(" "));
  const grosse = { n: 9, etat: "travaille", phase: "nimporte", progression: "1e9", tache: "x".repeat(1e5) + "‮\u0000", resultat: { a: 1 }, rapporteur: { b: 2 },
    membres: [...Array.from({ length: 50 }, (_, k) => ({ id: ["a", "b", "c", "zz"][k % 4], couleur: k % 2 ? "red" : "#12345", part: "p".repeat(5000), etat: "hack" }))] };
  const m = lireMission(grosse, eq);
  verif("MS8b nettoyée : 50 membres → les trois connus une fois chacun, couleurs invalides → celle de l'agent, textes bornés, états et phase par défaut",
    m && m.membres.length === 3 && m.membres.map((x) => x.couleur).join(",") === ["a", "b", "c"].map(couleur).join(",") && m.tache.length <= 200 && !/[\u0000‮]/.test(m.tache)
    && m.membres.every((x) => x.part.length <= 120 && x.etat === "attend") && m.phase === "travail" && m.prog === 100 && m.rapporteur === null && m.resultat === "",
    m ? `${m.membres.length} membres, tâche ${m.tache.length} car.` : "null");
  _banc.vider(); let err = null;
  const s = await scene();
  const liste = [...mauvaises, grosse, mis(10, "travaille", "reunion", ["a", "b"]), { ...mis(10, "travaille", "reunion", ["a", "b"]), membres: [{ id: "a", couleur: "url(javascript:alert(1))" }, { id: "b" }] }];
  try {
    s.maj(eq, [], {}, { mission: liste[0] }); s.demarrer();
    for (let i = 0; i < 3000; i++) {
      if (i % 4 === 0) s.maj(i % 300 < 150 ? eq : ["a", "b", "c"].map((id) => agM(id, i % 3 ? "termine" : "erreur", (i >> 3) % 2 ? 1 : 1.5)), [], {}, { tour: "ok", mission: liste[(i >> 5) % liste.length] });
      ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts);
      if (monde.grand && !monde.grand.couleurs.every((c) => /^#[0-9a-f]{6}$/i.test(c))) throw new Error("couleur non validée " + monde.grand.couleurs);
      if ([...monde.persos.values()].some((q) => !Number.isFinite(q.x) || !Number.isFinite(q.y))) throw new Error("position non finie");
    }
  } catch (e) { err = e.message; }
  verif("MS8c une scène nourrie de missions hostiles pendant 5 minutes : aucune exception, couleurs validées, positions finies", !err, err);
  verif("MS8d entraide() : un agent en erreur dans une mission n'est pas « coincé » seul ; hors mission, si",
    entraide([agM("a", "erreur", 3), agM("b", "erreur")]).bloque === 1 && entraide([agM("a", "besoin_aide", 3)]).bloque === -1);
  s.arreter();
}

{ // MS9 : chargement en cours de mission, image fixe, page cachée, remise en place : directement cohérent, sans cérémonie
  const b = await banc(["a", "b", "c"]); Math.random = () => 0.5;
  b.lancer(11, ["a", "b"], "travail"); b.E.c = ["travaille", null];
  b.maj(); b.s.demarrer();
  let bouge = 0;
  images(40, b.maj, () => { if (["a", "b"].some((i) => perso(i).chemin || perso(i).file.length) || patron().alpha) bouge++; });
  verif("MS9a chargement en pleine mission : grand post-it déjà au tableau, pas de réunion, membres assis au travail, patron chez lui ; le non-membre a son post-it sur son bureau",
    g()?.etape === "tableau" && g()?.reunion === 2 && !bouge && ["a", "b"].every((i) => assisASaPlace(perso(i)) && perso(i).pi === null) && perso("c").pi === "bureau" && dansSonBureau(patron()) && !monde.commandes.length,
    `grand=${g()?.etape} bouge=${bouge}`);
  b.finir("erreur");
  _banc.vider(); const s2 = await scene();
  s2.maj(["a", "b"].map((i) => agM(i, "erreur", 11)), [], {}, { mission: b.M }); s2.demarrer(); images(30, () => s2.maj(["a", "b"].map((i) => agM(i, "erreur", 11)), [], {}, { mission: b.M }));
  verif("MS9b chargement d'une mission en erreur : pas de grand post-it, membres assis (personne debout à appeler), le patron chez lui",
    !g() && ["a", "b"].every((i) => assisASaPlace(perso(i))) && monde.bloque === null && dansSonBureau(patron()));
  s2.arreter();
  _banc.vider(); reduit = true;
  const s3 = await scene();
  s3.maj(["a", "b", "c"].map((i) => agM(i, "travaille", i === "c" ? undefined : 12)), [], {}, { mission: mis(12, "travaille", "reunion", ["a", "b"]) });
  verif("MS9c image fixe (mouvement réduit) : grand post-it au tableau, membres assis, aucune réunion", g()?.etape === "tableau" && ["a", "b"].every((i) => assisASaPlace(perso(i))) && ![...monde.persos.values()].some((q) => q.reunion));
  reduit = false;
  _banc.vider();
  const s4 = await scene();                               // jamais démarrée : page cachée
  let incoherent = 0;
  for (let k = 0; k < 2000; k++) {
    const etat = ["travaille", "termine", "erreur", "besoin_aide", "annulee"][(k >> 4) % 5], n = 20 + (k >> 6);
    s4.maj(["a", "b", "c"].map((i) => agM(i, etat === "annulee" ? "en_attente" : etat, etat === "annulee" ? undefined : n)), [], {}, { mission: k % 7 === 3 ? null : mis(n, etat, "travail", ["a", "b"]) });
    const gr = g(), voulu = k % 7 !== 3 && etat === "travaille";
    if (voulu !== Boolean(gr && gr.etape === "tableau") || [...monde.persos.values()].some((q) => q.reunion || q.file.length > 2)) incoherent++;
  }
  verif("MS9d page cachée : le grand post-it est au tableau exactement quand la mission court, personne en réunion, rien ne s'accumule", !incoherent, incoherent + " incohérences");
  // remise en place au milieu d'une réunion
  const b5 = await banc(["a", "b", "c"]); Math.random = () => 0.5;
  b5.maj(); b5.s.demarrer(); images(20, b5.maj);
  b5.lancer(13, ["a", "b", "c"]);
  images(900, b5.maj, () => g()?.reunion === 1 && [...monde.persos.values()].some((q) => q.reunion && q.chemin));
  const pendant = g()?.reunion === 1;
  _banc.remettreEnPlace();
  verif("MS9e remise en place en pleine réunion : grand post-it au tableau, réunion close, chacun assis, patron chez lui, aucun poste gardé",
    pendant && g()?.etape === "tableau" && g()?.reunion === 2 && ["a", "b", "c"].every((i) => assisASaPlace(perso(i))) && dansSonBureau(patron()) && !Object.keys(monde.occupe).length
    && ![...monde.persos.values()].some((q) => q.reunion));
  b5.s.arreter(); Math.random = R;
}

// Générateur à graine : les mêmes tirages à chaque passage, donc les mêmes scènes.
function mulberry(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

{ // MS10 : endurance — dix scènes de 20 000 images à tirages fixés : missions (2 à 6 membres, toutes les fins, à tout
  //        moment), tâches individuelles, erreurs, ménage ; puis retour au calme
  const ids = ["a", "b", "c", "d", "e", "f"];
  const E = ["en_attente", "en_attente", "travaille", "termine", "besoin_aide", "erreur"];
  const FINS = ["termine", "termine", "erreur", "besoin_aide", "annulee", null];
  const rapport = []; let missions = 0, fetes = 0, reunions = 0, calmes = 0, longues = 0;
  for (let graine = 1; graine <= 10; graine++) {
    Math.random = mulberry(graine * 7919);
    const b = await banc(ids);
    const surv = surveillant();
    b.maj(); b.s.demarrer();
    let n = 100 * graine, reunionDepuis = null, fetait = false, reunissait = false;
    for (let k = 0; k < 20000; k++) {
      if (k % 150 === 0) {
        const tirage = Math.random();
        if (b.M && b.M.etat === "travaille" && tirage < 0.35) b.finir(FINS[(Math.random() * FINS.length) | 0]);
        else if (b.M && b.M.etat === "travaille" && tirage < 0.6) b.M = { ...b.M, phase: Math.random() < 0.5 ? "synthese" : "travail", membres: b.M.membres.map((x) => ({ ...x, etat: Math.random() < 0.4 ? "termine" : x.etat })) };
        else if ((!b.M || b.M.etat !== "travaille") && tirage < 0.45) {
          const membres = ids.filter(() => Math.random() < 0.5);
          if (membres.length < 2) membres.push(...ids.filter((i) => !membres.includes(i)).slice(0, 2 - membres.length));
          for (const i of ids) if (!membres.includes(i)) b.E[i] = [E[(Math.random() * E.length) | 0], null];
          b.lancer(++n, membres, "reunion"); missions++;
        } else for (const i of ids) if (b.E[i][1] === null && Math.random() < 0.3) b.E[i] = [E[(Math.random() * E.length) | 0], null];
      }
      if (k % 4 === 0) b.maj();
      ts += 101; const cb = rafCb; rafCb = null; cb && cb(ts);
      surv.obs();
      const gr = g();
      if (gr?.reunion === 1) { if (reunionDepuis === null) reunionDepuis = monde.t; else if (monde.t - reunionDepuis > 70) longues++; if (!reunissait) reunions++; reunissait = true; } else { reunionDepuis = null; reunissait = false; }
      if (gr?.fin === "fete" && !fetait) fetes++;
      fetait = gr?.fin === "fete";
    }
    // retour au calme : plus de mission, plus de tâche
    b.M = null; ids.forEach((i) => { b.E[i] = ["en_attente", null]; });
    const fin = images(8000, b.maj, () => { surv.obs(); return calme(ids) && monde.postits.length === 0 && monde.commandes.length === 0; });
    if (fin < 8000) calmes++;
    if (!surv.ok() || fin >= 8000) rapport.push(`scène ${graine} : ${surv.dire()} ; calme ${fin < 8000 ? "en " + (fin / 10).toFixed(0) + " s" : "jamais"} — ` + ids.map((i) => `${i}:${perso(i).pose}/${perso(i).file.length}/${perso(i).pi}`).join(" ") + ` grand=${g()?.etape}`);
    b.s.arreter();
  }
  Math.random = R;
  verif("MS10 dix scènes de 20 000 images (missions, tâches, erreurs, ménage) : personne sur un bureau ni coincé, listes bornées, positions finies, jamais de post-it individuel pour un membre, puis retour au calme",
    !rapport.length && !longues && calmes === 10 && missions >= 50 && fetes >= 10 && reunions >= 20, rapport.join(" | ") || `${missions} missions, ${reunions} réunions, ${fetes} fêtes`);
}

console.log(echecs ? `\n${echecs} test(s) en échec` : "\nTout passe");
process.exit(echecs ? 1 : 0);

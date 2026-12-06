// YDZ — les bruitages des Bureaux de Claude (1.0.55). Interface seule.
//
// Tout est SYNTHÉTISÉ avec Web Audio (oscillateurs, gains, filtres, un tampon de bruit calculé) : aucun fichier son, aucun
// téléchargement, aucun AudioWorklet — la politique de sécurité (CSP) reste inchangée. Le contexte audio de la musique
// (musique.js) n'est pas exporté : ce module a le sien, petit, créé seulement quand il sert.
//
// Règles tenues :
//   - éteints par défaut ; le bouton haut-parleur de la scène les allume, et c'est gardé sur CET appareil (localStorage,
//     clé « ydz_bureaux_sons », lue et écrite dans un try/catch) ;
//   - jamais avant un geste de l'utilisateur : le contexte audio n'est créé (et repris) que pendant un geste (appui,
//     touche) ; tant qu'il n'y en a pas eu, jouer() ne fait rien ;
//   - jamais quand la page est cachée, jamais quand l'hôte l'interdit (permis() : l'écran de la tour en mode nuit) ;
//   - jamais plus de 3 sons à la fois (MAX_SONS) ; chaque son a aussi son intervalle minimal (pas de crépitement) ;
//   - très discrets, et à l'échelle du volume général (celui de la musique, 0 à 100 ; 0 : silence) ;
//   - sobriété (Raspberry Pi) : les nœuds d'un son sont créés à la demande et débranchés à sa fin (onended, avec un
//     garde-fou de durée) ; rien ne tourne entre deux sons. Page cachée : le contexte est suspendu.

export const CLE_SONS = "ydz_bureaux_sons";
export const MAX_SONS = 3;
// Les sons connus, leur durée (s) et l'intervalle minimal entre deux (s).
export const SONS = {
  frappe: { d: 0.7, entre: 6 }, plop: { d: 0.25, entre: 0.4 }, glouglou: { d: 1.1, entre: 3 }, imprimante: { d: 1.6, entre: 3 },
  miaou: { d: 0.7, entre: 0.8 }, ronron: { d: 2.2, entre: 1.5 }, carillon: { d: 1.6, entre: 1 }, pluie: { d: 6.2, entre: 7 },
  tonnerre: { d: 4.2, entre: 5 },
};

/**
 * Le module, à brancher sur un environnement (le vrai navigateur par défaut ; les essais passent un faux AudioContext,
 * un faux stockage, un faux document). env : { AC, stockage, doc, horloge, geste }.
 *   - AC : le constructeur d'AudioContext (absent : aucun son, jamais) ;
 *   - stockage : un objet getItem / setItem (localStorage) ; doc : pour document.hidden ;
 *   - geste() : vrai si un geste de l'utilisateur est en cours (navigator.userActivation.isActive) — inconnu : vrai.
 */
export function creerSons(env = {}) {
  const AC = env.AC || null;
  const stockage = env.stockage || null;
  const doc = env.doc || null;
  const horloge = env.horloge || (() => Date.now());
  const enGeste = env.geste || (() => true);
  let allumes = false;
  try { allumes = stockage?.getItem(CLE_SONS) === "1"; } catch { allumes = false; }
  let ctx = null, sortie = null, bruit = null, gesteVu = false, volume = 30, permis = () => true;
  let vivants = 0, joues = 0, refuses = 0;
  const derniers = Object.create(null);
  const vivantsListe = new Set();

  const cache = () => Boolean(doc && doc.hidden);
  /** Le contexte audio : créé seulement pendant un geste (règle des navigateurs), avec sa sortie et son tampon de bruit. */
  function assurer() {
    if (!AC || !allumes) return false;
    if (!ctx) {
      try { ctx = new AC({ latencyHint: "interactive" }); } catch { ctx = null; return false; }
      try {
        sortie = ctx.createGain();
        sortie.gain.value = niveau();
        sortie.connect(ctx.destination);
        const sr = ctx.sampleRate || 44100, n = Math.floor(sr * 1.5);
        bruit = ctx.createBuffer(1, n, sr);
        const d = bruit.getChannelData(0);
        let g = 2463534242;
        for (let i = 0; i < n; i++) { g ^= g << 13; g ^= g >>> 17; g ^= g << 5; d[i] = ((g >>> 0) / 4294967296) * 2 - 1; }
      } catch { ctx = null; sortie = null; bruit = null; return false; }
    }
    if (ctx.state === "suspended" && !cache()) { try { ctx.resume()?.catch?.(() => {}); } catch { /* sans effet */ } }
    return true;
  }
  const niveau = () => 0.9 * Math.max(0, Math.min(100, Number(volume) || 0)) / 100;

  /** À appeler pendant un geste de l'utilisateur (appui, touche) : à partir de là, les sons peuvent jouer. */
  function geste() {
    if (!enGeste()) return;
    gesteVu = true;
    if (allumes) assurer();
  }

  /** Allume ou éteint (gardé sur l'appareil). Allumer depuis un bouton : c'est un geste, le contexte est créé tout de suite. */
  function regler(oui) {
    allumes = Boolean(oui);
    try { stockage?.setItem(CLE_SONS, allumes ? "1" : "0"); } catch { /* stockage plein ou interdit : réglage pour cette page */ }
    if (allumes) geste();
    else if (ctx && ctx.state === "running") { try { ctx.suspend()?.catch?.(() => {}); } catch { /* sans effet */ } }
    return allumes;
  }

  /** Un son de plus, si tout le permet. Renvoie true s'il joue. */
  function jouer(nom, decalage = 0) {
    const s = SONS[nom];
    if (!s || !allumes || !gesteVu || !AC || cache() || niveau() <= 0) return false;
    let ok = false;
    try { ok = permis() !== false; } catch { ok = false; }
    if (!ok) return false;
    const t = horloge() / 1000;
    if (derniers[nom] !== undefined && t - derniers[nom] < s.entre) return false;
    if (vivants >= MAX_SONS) { refuses++; return false; }
    if (!ctx || ctx.state === "closed") { if (!assurer()) return false; }
    if (ctx.state !== "running") return false;              // suspendu (page revenue sans geste) : on ne force rien
    derniers[nom] = t;
    const noeuds = [];
    const n = (x) => { noeuds.push(x); return x; };
    let fin = null;
    const son = { fini: false };
    const liberer = () => {
      if (son.fini) return;
      son.fini = true; vivants--; vivantsListe.delete(son);
      for (const x of noeuds) { try { x.disconnect(); } catch { /* déjà débranché */ } }
      noeuds.length = 0;
      clearTimeout(son.garde);
    };
    try {
      const t0 = ctx.currentTime + 0.02 + Math.max(0, Math.min(3, Number(decalage) || 0));
      fin = SYNTHESE[nom](ctx, { n, bruit, sortie, t0 });
      vivants++; joues++; vivantsListe.add(son);
      if (fin) fin.onended = liberer;
      son.garde = setTimeout(liberer, (s.d + decalage + 1) * 1000);      // si onended n'arrive jamais
    } catch {
      for (const x of noeuds) { try { x.disconnect(); } catch { /* rien */ } }
      return false;
    }
    return true;
  }

  // Page cachée : le contexte se tait (et ne coûte plus rien) ; il reprendra au prochain geste.
  function surVisibilite() {
    if (!ctx) return;
    try { if (cache() && ctx.state === "running") ctx.suspend()?.catch?.(() => {}); } catch { /* sans effet */ }
  }

  return {
    geste, regler, jouer, surVisibilite,
    allumes: () => allumes,
    basculer() { return regler(!allumes); },
    /** Le volume général (0 à 100), repris de la musique : les bruitages suivent. */
    volume(v) {
      const x = Math.max(0, Math.min(100, Math.round(Number(v))));
      if (!Number.isFinite(x) || x === volume) return;
      volume = x;
      if (sortie && ctx) { try { sortie.gain.setTargetAtTime(niveau(), ctx.currentTime, 0.05); } catch { /* fermé */ } }
    },
    /** permis() : l'hôte dit si les sons sont permis en ce moment (false : l'écran de la tour en mode nuit, par exemple). */
    permettre(fn) { permis = typeof fn === "function" ? fn : () => true; },
    /** Pour les essais : ce qui joue, ce qui a été joué, refusé. */
    _etat: () => ({ allumes, gesteVu, vivants, joues, refuses, contexte: Boolean(ctx), etatContexte: ctx?.state || "" }),
  };
}

// ------------------------------------------------------------------------------------------------ la synthèse
// Chaque fonction branche ses nœuds (n(x) les compte pour les débrancher à la fin), planifie tout à partir de t0, et
// renvoie la source qui finit en dernier (son onended libère le son). Les niveaux sont bas : ce sont des bruits de fond.
const SYNTHESE = {
  /** Quelques touches de clavier : de petits clics de bruit filtré, irréguliers. */
  frappe(ctx, { n, bruit, sortie, t0 }) {
    const src = n(ctx.createBufferSource()), f = n(ctx.createBiquadFilter()), g = n(ctx.createGain());
    src.buffer = bruit; f.type = "bandpass"; f.frequency.value = 3200; f.Q.value = 1.4;
    g.gain.setValueAtTime(0, t0);
    let t = t0;
    for (let i = 0; i < 5; i++) {
      const a = 0.16 + 0.08 * ((i * 7) % 3) / 2;
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(a, t + 0.004); g.gain.exponentialRampToValueAtTime(0.001, t + 0.035);
      g.gain.setValueAtTime(0, t + 0.04);
      t += 0.075 + ((i * 37) % 5) * 0.022;
    }
    src.connect(f); f.connect(g); g.connect(sortie);
    src.start(t0); src.stop(t + 0.05);
    return src;
  },
  /** Un post-it qu'on colle : un petit « plop » qui descend. */
  plop(ctx, { n, sortie, t0 }) {
    const o = n(ctx.createOscillator()), g = n(ctx.createGain());
    o.type = "sine"; o.frequency.setValueAtTime(620, t0); o.frequency.exponentialRampToValueAtTime(170, t0 + 0.09);
    g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(0.32, t0 + 0.006); g.gain.exponentialRampToValueAtTime(0.001, t0 + 0.14);
    o.connect(g); g.connect(sortie);
    o.start(t0); o.stop(t0 + 0.16);
    return o;
  },
  /** La fontaine : trois bulles qui montent dans la bonbonne. */
  glouglou(ctx, { n, sortie, t0 }) {
    const o = n(ctx.createOscillator()), g = n(ctx.createGain()), f = n(ctx.createBiquadFilter());
    o.type = "sine"; f.type = "lowpass"; f.frequency.value = 1400;
    g.gain.setValueAtTime(0, t0);
    for (let i = 0; i < 3; i++) {
      const t = t0 + i * 0.27 + (i === 2 ? 0.08 : 0), b = 260 + i * 40;
      o.frequency.setValueAtTime(b, t); o.frequency.exponentialRampToValueAtTime(b * 2.6, t + 0.09);
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.22, t + 0.012); g.gain.exponentialRampToValueAtTime(0.001, t + 0.12);
    }
    o.connect(f); f.connect(g); g.connect(sortie);
    o.start(t0); o.stop(t0 + 1);
    return o;
  },
  /** L'imprimante : un ronronnement de moteur et le papier qui avance, par petits à-coups. */
  imprimante(ctx, { n, bruit, sortie, t0 }) {
    const src = n(ctx.createBufferSource()), f = n(ctx.createBiquadFilter()), g = n(ctx.createGain());
    src.buffer = bruit; src.loop = true; f.type = "bandpass"; f.frequency.value = 950; f.Q.value = 2.2;
    g.gain.setValueAtTime(0, t0);
    for (let i = 0; i < 9; i++) {
      const t = t0 + i * 0.15;
      g.gain.linearRampToValueAtTime(0.13, t + 0.03); g.gain.linearRampToValueAtTime(0.05, t + 0.12);
    }
    g.gain.linearRampToValueAtTime(0, t0 + 1.45);
    src.connect(f); f.connect(g); g.connect(sortie);
    src.start(t0); src.stop(t0 + 1.5);
    return src;
  },
  /** Le chat : « miaou », une voix nasillarde qui monte puis retombe. */
  miaou(ctx, { n, sortie, t0 }) {
    const o = n(ctx.createOscillator()), f = n(ctx.createBiquadFilter()), g = n(ctx.createGain());
    o.type = "sawtooth"; f.type = "bandpass"; f.Q.value = 3;
    o.frequency.setValueAtTime(520, t0); o.frequency.linearRampToValueAtTime(760, t0 + 0.16); o.frequency.linearRampToValueAtTime(480, t0 + 0.5);
    f.frequency.setValueAtTime(900, t0); f.frequency.linearRampToValueAtTime(1700, t0 + 0.18); f.frequency.linearRampToValueAtTime(800, t0 + 0.5);
    g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(0.13, t0 + 0.06); g.gain.setValueAtTime(0.13, t0 + 0.3); g.gain.linearRampToValueAtTime(0, t0 + 0.55);
    o.connect(f); f.connect(g); g.connect(sortie);
    o.start(t0); o.stop(t0 + 0.6);
    return o;
  },
  /** Le ronron : un grondement grave, haché vingt-cinq fois par seconde, sur deux respirations. */
  ronron(ctx, { n, bruit, sortie, t0 }) {
    const src = n(ctx.createBufferSource()), f = n(ctx.createBiquadFilter()), g = n(ctx.createGain()), mod = n(ctx.createGain());
    const lfo = n(ctx.createOscillator()), prof = n(ctx.createGain());
    src.buffer = bruit; src.loop = true; f.type = "lowpass"; f.frequency.value = 320; f.Q.value = 0.8;
    lfo.type = "sine"; lfo.frequency.value = 25; prof.gain.value = 0.5; mod.gain.value = 0.5;
    lfo.connect(prof); prof.connect(mod.gain);
    g.gain.setValueAtTime(0, t0);
    g.gain.linearRampToValueAtTime(0.5, t0 + 0.4); g.gain.linearRampToValueAtTime(0.2, t0 + 0.95);
    g.gain.linearRampToValueAtTime(0.45, t0 + 1.35); g.gain.linearRampToValueAtTime(0, t0 + 2);
    src.connect(f); f.connect(mod); mod.connect(g); g.connect(sortie);
    src.start(t0); lfo.start(t0); src.stop(t0 + 2.05); lfo.stop(t0 + 2.05);
    return src;
  },
  /** Un petit carillon (mission accomplie, trophée) : trois notes claires qui s'éteignent doucement. */
  carillon(ctx, { n, sortie, t0 }) {
    let der = null;
    [1046.5, 1318.5, 1568].forEach((fr, i) => {
      const o = n(ctx.createOscillator()), g = n(ctx.createGain()), t = t0 + i * 0.13;
      o.type = "sine"; o.frequency.value = fr;
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.14, t + 0.008); g.gain.exponentialRampToValueAtTime(0.001, t + 1.1);
      o.connect(g); g.connect(sortie);
      o.start(t); o.stop(t + 1.15);
      der = o;
    });
    return der;
  },
  /** La pluie douce : un souffle aigu filtré, qui monte et redescend. */
  pluie(ctx, { n, bruit, sortie, t0 }) {
    const src = n(ctx.createBufferSource()), hp = n(ctx.createBiquadFilter()), lp = n(ctx.createBiquadFilter()), g = n(ctx.createGain());
    src.buffer = bruit; src.loop = true; hp.type = "highpass"; hp.frequency.value = 1100; lp.type = "lowpass"; lp.frequency.value = 5200;
    g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(0.07, t0 + 1.5); g.gain.setValueAtTime(0.07, t0 + 4.2); g.gain.linearRampToValueAtTime(0, t0 + 6);
    src.connect(hp); hp.connect(lp); lp.connect(g); g.connect(sortie);
    src.start(t0); src.stop(t0 + 6.05);
    return src;
  },
  /** Le tonnerre, au loin : un grondement grave qui roule et s'éteint. */
  tonnerre(ctx, { n, bruit, sortie, t0 }) {
    const src = n(ctx.createBufferSource()), f = n(ctx.createBiquadFilter()), g = n(ctx.createGain());
    src.buffer = bruit; src.loop = true; src.playbackRate.value = 0.5; f.type = "lowpass"; f.frequency.value = 160; f.Q.value = 0.7;
    g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(0.7, t0 + 0.35); g.gain.linearRampToValueAtTime(0.4, t0 + 0.8);
    g.gain.linearRampToValueAtTime(0.6, t0 + 1.2); g.gain.exponentialRampToValueAtTime(0.001, t0 + 3.6);
    src.connect(f); f.connect(g); g.connect(sortie);
    src.start(t0); src.stop(t0 + 3.7);
    return src;
  },
};

// ------------------------------------------------------------------------------------------------ le module de l'appli
// Un seul pour toute l'appli : la scène des Bureaux s'en sert, le bouton haut-parleur le règle. Dans un cadre (aperçu de
// l'écran de la tour, dans les réglages) : aucun son.
const W = typeof window !== "undefined" ? window : null;
const enCadre = (() => { try { return Boolean(W) && W.self !== W.top; } catch { return true; } })();
let stockageReel = null;
try { stockageReel = W?.localStorage || null; } catch { stockageReel = null; }
export const sons = creerSons({
  AC: W && !enCadre ? (W.AudioContext || W.webkitAudioContext || null) : null,
  stockage: stockageReel,
  doc: typeof document !== "undefined" ? document : null,
  geste: () => { const ua = typeof navigator !== "undefined" ? navigator.userActivation : null; return !ua || ua.isActive !== false; },
});
if (W && typeof W.addEventListener === "function" && !enCadre) {
  // le premier geste « débloque » le son (si les bruitages sont allumés) ; appui au doigt : on attend le lever
  for (const type of ["pointerup", "touchend", "keydown"]) W.addEventListener(type, () => sons.geste(), { capture: true, passive: true });
  if (typeof document !== "undefined" && typeof document.addEventListener === "function") document.addEventListener("visibilitychange", () => sons.surVisibilite());
}

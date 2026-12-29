// YDZ — les ambiances sonores (1.0.72) : pluie, feu de cheminée, café, forêt, nuit. Interface seule.
//
// SYNTHÉTISÉES avec Web Audio, comme les bruitages (bureaux-sons.js) : un tampon de bruit calculé, des filtres, des oscillateurs. Aucun
// fichier, aucune requête. Le son sort de l'appareil où on l'allume : le téléphone, l'ordinateur, ou l'écran de la tour s'il est touché là.
//
// Règles tenues, les mêmes que pour les bruitages :
//   - éteintes par défaut, et jamais rallumées toutes seules : ni au chargement de la page, ni au retour d'une page cachée ;
//   - le contexte audio n'est créé que par l'appui sur le bouton (un geste) ;
//   - arrêtées par une alerte critique, par la nuit de l'écran ou le mode Nuit (permis(), regardé chaque seconde), par une page cachée ;
//   - un minuteur d'arrêt (30 min au départ), et un fondu à la fin ;
//   - le volume est à part, multiplié par le volume général de la musique ;
//   - sobres : une dizaine de nœuds en continu ; les petits bruits (goutte, crépitement, oiseau) sont créés à la demande, puis débranchés.

export const AMBIANCES = [["pluie", "Pluie", "cloud-rain"], ["feu", "Feu de cheminée", "zap"], ["cafe", "Café", "coffee"], ["foret", "Forêt", "leaf"], ["nuit", "Nuit", "moon"]];
export const MINUTES = [15, 30, 60, 120];
// un souffle de fond : [type de filtre, fréquence, Q, niveau, vitesse du va-et-vient (Hz), profondeur]
const FONDS = {
  pluie: [["highpass", 900, 0.5, 0.11, 0.07, 0.25], ["lowpass", 420, 0.6, 0.1, 0.05, 0.3]],
  feu: [["lowpass", 240, 0.7, 0.3, 0.13, 0.4], ["bandpass", 700, 0.6, 0.035, 0.31, 0.5]],
  cafe: [["bandpass", 420, 0.7, 0.16, 0.19, 0.35], ["bandpass", 1100, 0.9, 0.045, 0.43, 0.5]],
  foret: [["bandpass", 520, 0.4, 0.07, 0.06, 0.6], ["highpass", 2600, 0.4, 0.014, 0.09, 0.7]],
  nuit: [["lowpass", 300, 0.5, 0.1, 0.04, 0.5]],
};
// les petits bruits par-dessus : l'écart entre deux, en secondes [au moins, au plus]
const PETITS = { pluie: [0.25, 0.9], feu: [0.08, 0.6], cafe: [1.6, 5], foret: [2.2, 7], nuit: [0.9, 1.6] };

export function creerAmbiances(env = {}) {
  const AC = env.AC || null, doc = env.doc || null, alea = env.alea || Math.random, maintenant = env.maintenant || (() => Date.now());
  const poser = env.setInterval || ((f, ms) => setInterval(f, ms)), oter = env.clearInterval || ((x) => clearInterval(x));
  let ctx = null, bruit = null, sortie = null, fond = [], active = "", volume = 50, general = 30, fin = 0, battement = null, prochain = 0, vivants = 0, permis = () => true, surArret = () => {};
  const niveau = () => (volume / 100) * (general / 100) * 1.6;
  const entre = (a, b) => a + alea() * (b - a);

  function preparer() {
    if (ctx) return;
    ctx = new AC({ latencyHint: "playback" });
    const sr = ctx.sampleRate || 44100, n = Math.floor(sr * 4);
    bruit = ctx.createBuffer(1, n, sr);
    const d = bruit.getChannelData(0);
    let g = 88172645;
    for (let i = 0; i < n; i++) { g ^= g << 13; g ^= g >>> 17; g ^= g << 5; d[i] = ((g >>> 0) / 4294967296) * 2 - 1; }
  }
  function couperNoeuds(l) { for (const x of l) { try { x.stop?.(); } catch { /* déjà arrêté */ } try { x.disconnect(); } catch { /* déjà débranché */ } } }
  function installer(nom) {
    sortie = ctx.createGain(); sortie.gain.value = 0; sortie.connect(ctx.destination);
    sortie.gain.setTargetAtTime(niveau(), ctx.currentTime, 0.7);
    fond = [sortie];
    FONDS[nom].forEach(([type, f0, q, v, hz, prof], i) => {
      const s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain(), lfo = ctx.createOscillator(), p = ctx.createGain();
      s.buffer = bruit; s.loop = true; s.playbackRate.value = 1 - i * 0.17; f.type = type; f.frequency.value = f0; f.Q.value = q; g.gain.value = v;
      lfo.frequency.value = hz; p.gain.value = v * prof;
      s.connect(f); f.connect(g); g.connect(sortie); lfo.connect(p); p.connect(g.gain);
      s.start(); lfo.start();
      fond.push(s, lfo, f, g, p);
    });
  }
  /** Un petit bruit : une note (oscillateur) ou un souffle bref, avec sa montée et sa chute. */
  function note({ f0, f1 = f0, d, v, type = "sine", souffle = false, t = 0 }) {
    if (vivants >= 6) return;
    const s = souffle ? ctx.createBufferSource() : ctx.createOscillator(), g = ctx.createGain(), l = [s, g], t0 = ctx.currentTime + 0.02 + t;
    if (souffle) {
      const f = ctx.createBiquadFilter(); l.push(f);
      s.buffer = bruit; f.type = "bandpass"; f.frequency.value = f0; f.Q.value = 2.5; s.connect(f); f.connect(g);
    } else { s.type = type; s.frequency.setValueAtTime(f0, t0); s.frequency.exponentialRampToValueAtTime(f1, t0 + d); s.connect(g); }
    g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(v, t0 + Math.min(0.02, d / 4)); g.gain.exponentialRampToValueAtTime(0.0005, t0 + d);
    g.connect(sortie); vivants++;
    s.onended = () => { vivants--; for (const x of l) { try { x.disconnect(); } catch { /* rien */ } } };
    s.start(t0); s.stop(t0 + d + 0.02);
  }
  const PETIT = {
    pluie: () => note({ f0: entre(900, 2100), f1: entre(500, 800), d: 0.05, v: entre(0.02, 0.06) }),
    feu: () => note({ f0: entre(900, 3800), d: entre(0.012, 0.05), v: entre(0.05, 0.3), souffle: true }),
    cafe: () => { if (alea() < 0.6) { const f = entre(1900, 3400); note({ f0: f, d: 0.16, v: 0.02, type: "triangle" }); note({ f0: f * 1.5, d: 0.1, v: 0.012, t: 0.07 }); } else note({ f0: entre(240, 420), d: 0.3, v: 0.05, souffle: true }); },
    foret: () => { const f = entre(2100, 4200), n = 2 + Math.floor(alea() * 4); for (let i = 0; i < n; i++) note({ f0: f * entre(0.92, 1.1), f1: f * entre(0.8, 1.25), d: entre(0.06, 0.13), v: 0.028, t: i * 0.15 }); },
    nuit: () => { for (let i = 0; i < 3; i++) note({ f0: 4300, f1: 4250, d: 0.045, v: 0.02, t: i * 0.06 }); if (alea() < 0.04) { note({ f0: 390, f1: 360, d: 0.5, v: 0.05, t: 0.3 }); note({ f0: 370, f1: 330, d: 0.8, v: 0.05, t: 1 }); } },
  };
  function battre() {
    if (!active) return;
    let ok = false;
    try { ok = permis() !== false; } catch { ok = false; }
    if (!ok) { arreter("coupee"); return; }
    if (doc?.hidden) { arreter("cachee"); return; }
    if (fin && maintenant() >= fin) { arreter("minuteur"); return; }
    const t = maintenant() / 1000, [a, b] = PETITS[active];
    if (ctx.state !== "running") return;
    for (let k = 0; prochain < t + 0.25 && k < 4; k++) { if (prochain < t - 1) prochain = t; try { PETIT[active](); } catch { /* sans ce petit bruit */ } prochain += entre(a, b); }
  }
  /** Allume une ambiance, depuis un appui. minutes : 0 = sans minuteur. Renvoie vrai si elle joue. */
  function jouer(nom, minutes = 30) {
    if (!AC || !AMBIANCES.some(([v]) => v === nom) || doc?.hidden) return false;
    let ok = false;
    try { ok = permis() !== false; } catch { ok = false; }
    if (!ok) return false;
    arreter("change");
    try { preparer(); if (ctx.state === "suspended") ctx.resume()?.catch?.(() => {}); installer(nom); } catch { couperNoeuds(fond); fond = []; return false; }
    active = nom; prochain = maintenant() / 1000 + 0.5;
    fin = MINUTES.includes(minutes) ? maintenant() + minutes * 60000 : 0;
    battement = poser(battre, 250);
    return true;
  }
  function arreter(pourquoi = "bouton") {
    if (battement !== null) { oter(battement); battement = null; }
    if (!active) return;
    active = ""; fin = 0;
    const l = fond; fond = [];
    if (["minuteur", "bouton", "change"].includes(pourquoi) && sortie) {
      try { sortie.gain.setTargetAtTime(0, ctx.currentTime, pourquoi === "minuteur" ? 1.2 : 0.15); } catch { /* fermé */ }
      setTimeout(() => { couperNoeuds(l); if (!active) { try { ctx.suspend()?.catch?.(() => {}); } catch { /* sans effet */ } } }, pourquoi === "minuteur" ? 5000 : 700).unref?.();
    } else { couperNoeuds(l); try { ctx.suspend()?.catch?.(() => {}); } catch { /* sans effet */ } }      // alerte, nuit, page cachée : tout de suite
    if (pourquoi !== "change") surArret(pourquoi);
  }
  return {
    jouer, arreter: () => arreter("bouton"), battre, active: () => active,
    volume: () => volume,
    regler(v) { const x = Math.round(Number(v)); if (x >= 0 && x <= 100) { volume = x; if (active) sortie.gain.setTargetAtTime(niveau(), ctx.currentTime, 0.05); } },
    /** Le volume général (celui de la musique). */
    general(v) { const x = Math.round(Number(v)); if (x >= 0 && x <= 100 && x !== general) { general = x; if (active) sortie.gain.setTargetAtTime(niveau(), ctx.currentTime, 0.05); } },
    reste: () => (fin ? Math.max(0, Math.ceil((fin - maintenant()) / 60000)) : 0),
    permettre(f) { permis = f; }, surArret(f) { surArret = f; }, possible: () => Boolean(AC),
    _etat: () => ({ active, noeuds: fond.length, vivants, contexte: ctx?.state || "", battement: battement !== null }),
  };
}
const W = typeof window !== "undefined" ? window : null;
const enCadre = (() => { try { return Boolean(W) && W.self !== W.top; } catch { return true; } })();
export const ambiances = creerAmbiances({ AC: W && !enCadre ? (W.AudioContext || W.webkitAudioContext || null) : null, doc: typeof document !== "undefined" ? document : null });

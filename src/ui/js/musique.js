// YDZ — musique de fond « chill » (1.0.42) : le moteur Web Audio et ses commandes. Interface seule.
//
// Rien n'est téléchargé : les morceaux sont écrits par musique-partitions.js et joués ici avec les nœuds standards
// de Web Audio (oscillateurs, gains, filtres, écho, réverbération à réponse calculée, bruit calculé). Pas
// d'AudioWorklet, pas de fichier, pas de réseau : la politique de sécurité (CSP) du service reste inchangée.
//
// Règles tenues :
//   - le contexte audio n'est créé et démarré QUE pendant un geste (appui, touche) : c'est la règle des navigateurs.
//     Si la musique était allumée au dernier passage, elle reprend au premier geste sur la page ; d'ici là,
//     l'interface affiche « en attente d'un appui » au lieu de prétendre jouer ;
//   - un seul moteur pour toute l'appli (module unique) : la musique continue quand on change de page ;
//   - sobriété (Raspberry Pi) : notes planifiées avec une petite avance, chaque nœud est débranché à la fin de sa
//     note et compté ; au-delà d'un plafond, on saute des notes plutôt que d'empiler. En pause, le contexte est
//     suspendu et la minuterie arrêtée ;
//   - jamais agressif : filtres passe-bas, compresseur doux, limiteur, puis un écrêteur doux plafonné à 0,97 ;
//   - réglages (allumée, volume) gardés sur CET appareil (localStorage), toujours dans un try/catch.
//
// Une autre « station » (par ex. une radio) pourrait s'ajouter plus tard : la station chill n'est qu'une source de
// morceaux (STATION_CHILL) branchée sur le contrôleur ; le moteur, lui, ne connaît que des partitions.

import { esc, ic } from "./outils.js";
import { rendre } from "./noyau.js";
import { NOMS, NB_MORCEAUX, partition, creerFile, gainVolume } from "./musique-partitions.js";

const mtof = (n) => 440 * 2 ** ((n - 69) / 12);
export const PLAFOND_NOEUDS = 700;      // nœuds vivants au plus (le moteur saute des notes au-delà)
const CHEVAUCHEMENT = 1.5;              // secondes : le morceau suivant commence sous la fin du précédent

// ============================================================================================ moteur
// `ctx` : un AudioContext (en vrai) ou un OfflineAudioContext (essais). Le moteur ne lance aucune minuterie :
// c'est l'appelant qui appelle tic() régulièrement (setInterval en vrai, suspend/resume hors ligne en essai).
export function creerMoteur(ctx, o = {}) {
  const sr = ctx.sampleRate;
  let vivants = 0, maxVivants = 0, sautes = 0;
  const compter = (k) => { vivants += k; if (vivants > maxVivants) maxVivants = vivants; };
  const liberer = (noeuds) => {
    for (const x of noeuds) { try { x.disconnect(); } catch { /* déjà débranché */ } }
    compter(-noeuds.length);
  };

  // --- bruit blanc (caisse claire, charleston) : un tampon partagé, ce n'est pas un nœud
  const bruit = ctx.createBuffer(1, sr, sr);
  { const d = bruit.getChannelData(0); let g = 12345; for (let i = 0; i < d.length; i++) { g = (g * 1103515245 + 12345) >>> 0; d[i] = g / 2147483648 - 1; } }

  // --- chaîne de sortie : mélange -> passe-bas -> compresseur doux -> limiteur -> écrêteur doux -> volume
  const fixes = [];
  const fixe = (n) => { fixes.push(n); compter(1); return n; };
  const melange = fixe(ctx.createGain());
  melange.gain.value = 1;
  const passeBas = fixe(ctx.createBiquadFilter());
  passeBas.type = "lowpass"; passeBas.frequency.value = 6500; passeBas.Q.value = 0.4;
  const colle = fixe(ctx.createDynamicsCompressor());
  colle.threshold.value = -20; colle.knee.value = 12; colle.ratio.value = 2; colle.attack.value = 0.02; colle.release.value = 0.3;
  // Le compresseur de Web Audio ajoute de lui-même un gain de rattrapage : ce gain-ci ramène le tout au niveau
  // voulu (mesuré hors ligne : environ -19 dBFS efficaces à 100 %, crêtes sous 0,8).
  const rattrapage = fixe(ctx.createGain());
  rattrapage.gain.value = 0.85;
  const limiteur = fixe(ctx.createDynamicsCompressor());
  limiteur.threshold.value = -4; limiteur.knee.value = 2; limiteur.ratio.value = 20; limiteur.attack.value = 0.002; limiteur.release.value = 0.2;
  const ecreteur = fixe(ctx.createWaveShaper());
  {
    // linéaire jusqu'à 0,7 puis courbe douce plafonnée à 0,97 : aucune sortie ne peut dépasser 0,97
    const N = 2049, c = new Float32Array(N);
    for (let i = 0; i < N; i++) {
      const x = (i / (N - 1)) * 2 - 1, a = Math.abs(x);
      c[i] = Math.sign(x) * (a < 0.7 ? a : 0.7 + 0.27 * Math.tanh((a - 0.7) / 0.27));
    }
    ecreteur.curve = c;
  }
  const volume = fixe(ctx.createGain());
  volume.gain.value = gainVolume(o.volume ?? 30);
  melange.connect(passeBas);
  if (o.brut) passeBas.connect(volume);            // banc d'essai : niveaux sans compresseur ni limiteur
  else { passeBas.connect(colle); colle.connect(rattrapage); rattrapage.connect(limiteur); limiteur.connect(ecreteur); ecreteur.connect(volume); }
  volume.connect(ctx.destination);

  // --- réverbération : réponse impulsionnelle calculée (bruit sombre qui décroît), stéréo
  const reverb = fixe(ctx.createConvolver());
  {
    const duree = 2, n = Math.floor(sr * duree), ir = ctx.createBuffer(2, n, sr);
    let g = 987654;
    for (let ch = 0; ch < 2; ch++) {
      const d = ir.getChannelData(ch); let lp = 0;
      for (let i = 0; i < n; i++) {
        g = (g * 1664525 + 1013904223) >>> 0;
        lp += ((g / 2147483648 - 1) - lp) * 0.3;
        const t = i / sr;
        d[i] = t < 0.015 ? 0 : lp * Math.exp(-t * 2.6);
      }
    }
    reverb.buffer = ir;
  }
  const retourReverb = fixe(ctx.createGain());
  retourReverb.gain.value = 0.55;
  reverb.connect(retourReverb); retourReverb.connect(melange);

  // --- écho (croche pointée), boucle filtrée
  const echo = fixe(ctx.createDelay(2));
  const echoFiltre = fixe(ctx.createBiquadFilter());
  echoFiltre.type = "lowpass"; echoFiltre.frequency.value = 2200;
  const echoRetour = fixe(ctx.createGain());
  echoRetour.gain.value = 0.32;
  const echoSortie = fixe(ctx.createGain());
  echoSortie.gain.value = 0.7;
  echo.connect(echoFiltre); echoFiltre.connect(echoRetour); echoRetour.connect(echo); echoFiltre.connect(echoSortie); echoSortie.connect(melange);

  // --- craquement de vinyle : quelques secondes de souffle et de petits clics, en boucle, très bas
  let vinyleSource = null;
  if (o.vinyle !== false) {
    const n = Math.floor(sr * 7), b = ctx.createBuffer(1, n, sr), d = b.getChannelData(0);
    let g = 4242, lp = 0, clic = 0;
    for (let i = 0; i < n; i++) {
      g = (g * 1664525 + 1013904223) >>> 0;
      const r = g / 4294967296;
      lp += ((r * 2 - 1) - lp) * 0.15;
      if (r < 5 / sr) clic = ((r * sr / 5) * 0.5 + 0.08) * (g & 1 ? 1 : -1);   // ~5 clics par seconde
      d[i] = lp * 0.02 + clic;
      clic *= 0.6;                                                 // un clic = une impulsion de quelques échantillons
    }
    vinyleSource = fixe(ctx.createBufferSource());
    vinyleSource.buffer = b; vinyleSource.loop = true;
    const vf = fixe(ctx.createBiquadFilter());
    vf.type = "bandpass"; vf.frequency.value = 2400; vf.Q.value = 0.5;
    const vg = fixe(ctx.createGain());
    vg.gain.value = 0.2;
    vinyleSource.connect(vf); vf.connect(vg); vg.connect(melange);
    vinyleSource.start(ctx.currentTime + 0.05);
  }

  // ------------------------------------------------------------------------------------ une piste
  function creerPiste(p, debut) {
    const noeuds = [];
    const nn = (x) => { noeuds.push(x); compter(1); return x; };
    const tm = p.timbre;
    const sortie = nn(ctx.createGain());
    const envoi = nn(ctx.createGain());               // départs réverb, suivent le fondu de la piste
    const fin = debut + p.duree;
    for (const g of [sortie.gain, envoi.gain]) {
      g.setValueAtTime(0, debut);
      g.linearRampToValueAtTime(1, debut + 2);
      g.setValueAtTime(1, fin - 3);
      g.linearRampToValueAtTime(0, fin);
    }
    const filtre = nn(ctx.createBiquadFilter());
    filtre.type = "lowpass"; filtre.Q.value = 0.6; filtre.frequency.value = 3000;
    const filtreEnvoi = nn(ctx.createBiquadFilter());
    filtreEnvoi.type = "lowpass"; filtreEnvoi.Q.value = 0.5; filtreEnvoi.frequency.value = 3000;
    filtre.connect(sortie); sortie.connect(melange);
    filtreEnvoi.connect(envoi); envoi.connect(reverb);

    const bus = (coupure, niveau, rev) => {
      const g = nn(ctx.createGain()); g.gain.value = niveau;
      const f = nn(ctx.createBiquadFilter()); f.type = "lowpass"; f.frequency.value = coupure; f.Q.value = 0.5;
      g.connect(f); f.connect(filtre);
      if (rev) { const s = nn(ctx.createGain()); s.gain.value = rev; f.connect(s); s.connect(filtreEnvoi); }
      return { entree: g, sortie: f };
    };
    const b = {
      acc: bus(tm.eclat, 1, tm.reverb),
      nap: bus(1100, 1, 0.5),
      bas: bus(800, 1, 0),
      mel: bus(3200, 1, tm.reverb + 0.1),
      bat: bus(6500, 1, 0.08),
    };
    // trémolo léger du piano électrique, vibrato de la flûte (deux oscillateurs lents pour toute la piste)
    const trem = nn(ctx.createOscillator()); trem.frequency.value = 3.6;
    const tremG = nn(ctx.createGain()); tremG.gain.value = 0.08;
    trem.connect(tremG); tremG.connect(b.acc.entree.gain);
    const vib = nn(ctx.createOscillator()); vib.frequency.value = 4.8;
    const vibG = nn(ctx.createGain()); vibG.gain.value = 7;      // en cents
    vib.connect(vibG);
    trem.start(debut); vib.start(debut);
    trem.stop(fin + 4); vib.stop(fin + 4);
    // écho de la mélodie, calé sur le tempo
    const echoEnvoi = nn(ctx.createGain()); echoEnvoi.gain.value = tm.echo;
    b.mel.sortie.connect(echoEnvoi); echoEnvoi.connect(echo);
    echo.delayTime.setValueAtTime(Math.min(1.9, 0.75 * p.secParTemps), debut);
    return { p, debut, fin, i: 0, noeuds, sortie, envoi, filtre, filtreEnvoi, b, vibG, morte: Infinity };
  }

  // ------------------------------------------------------------------------------------ voix
  const osc = (type, f, t, arret, nds) => {
    const x = ctx.createOscillator(); x.type = type; x.frequency.value = f;
    x.start(t); x.stop(arret); nds.push(x); return x;
  };
  const gain = (nds) => { const g = ctx.createGain(); g.gain.value = 0; nds.push(g); return g; };
  const finir = (source, nds) => { compter(nds.length); source.onended = () => liberer(nds); };

  function jouer(pi, e, t) {
    const d = e.d * pi.p.secParTemps, nds = [];
    switch (e.v) {
      case "filtre": {
        const tau = Math.max(0.05, (e.d * pi.p.secParTemps) / 3);
        pi.filtre.frequency.setTargetAtTime(e.n, t, tau);
        pi.filtreEnvoi.frequency.setTargetAtTime(e.n, t, tau);
        return;
      }
      case "acc": {                           // piano électrique : fondamentale + « lame » brève à deux octaves
        const f = mtof(e.n), A = 0.075 * e.g, arret = t + d + 0.7;
        const g1 = gain(nds), g2 = gain(nds);
        osc("sine", f, t, arret, nds).connect(g1);
        const o2 = osc("sine", f * 4.006, t, arret, nds); o2.connect(g2);
        g1.gain.setValueAtTime(0, t); g1.gain.linearRampToValueAtTime(A, t + 0.008);
        g1.gain.setTargetAtTime(A * 0.42, t + 0.008, 0.7); g1.gain.setTargetAtTime(0, t + d, 0.12);
        g2.gain.setValueAtTime(0, t); g2.gain.linearRampToValueAtTime(A * 0.16, t + 0.004); g2.gain.setTargetAtTime(0, t + 0.004, 0.06);
        g1.connect(pi.b.acc.entree); g2.connect(pi.b.acc.entree);
        finir(o2, nds); return;
      }
      case "nap": {                           // nappe : deux triangles légèrement désaccordés, attaque lente
        const f = mtof(e.n), A = 0.05 * e.g, arret = t + d + 2.6;
        const g = gain(nds);
        const o1 = osc("triangle", f, t, arret, nds), o2 = osc("triangle", f, t, arret, nds);
        o1.detune.value = -7; o2.detune.value = 7;
        o1.connect(g); o2.connect(g);
        g.gain.setValueAtTime(0, t); g.gain.setTargetAtTime(A, t, 0.45); g.gain.setTargetAtTime(0, t + d, 0.45);
        g.connect(pi.b.nap.entree);
        finir(o2, nds); return;
      }
      case "bas": {                           // basse ronde : sinus + un peu de triangle pour les petits haut-parleurs
        const f = mtof(e.n), A = 0.078 * e.g, arret = t + d + 0.45;
        const g = gain(nds), gt = gain(nds);
        osc("sine", f, t, arret, nds).connect(g);
        const o2 = osc("triangle", f, t, arret, nds); o2.connect(gt);
        gt.gain.value = 0.35; gt.connect(g);
        g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(A, t + 0.015);
        g.gain.setTargetAtTime(A * 0.7, t + 0.015, 0.35); g.gain.setTargetAtTime(0, t + d, 0.07);
        g.connect(pi.b.bas.entree);
        finir(o2, nds); return;
      }
      case "mel": {
        const f = mtof(e.n), g = gain(nds);
        let derniere;
        if (pi.p.timbre.melodie === "cloche") {     // vibraphone doux
          const A = 0.14 * e.g, arret = t + d + 1.4;
          const g2 = gain(nds);
          osc("sine", f, t, arret, nds).connect(g);
          derniere = osc("sine", f * 3.99, t, arret, nds); derniere.connect(g2);
          g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(A, t + 0.005);
          g.gain.setTargetAtTime(A * 0.3, t + 0.005, 0.5); g.gain.setTargetAtTime(0, t + d, 0.25);
          g2.gain.setValueAtTime(0, t); g2.gain.linearRampToValueAtTime(A * 0.12, t + 0.003); g2.gain.setTargetAtTime(0, t + 0.003, 0.08);
          g2.connect(pi.b.mel.entree);
        } else {                                       // flûte feutrée
          const A = 0.1 * e.g, arret = t + d + 0.7;
          derniere = osc("triangle", f, t, arret, nds);
          pi.vibG.connect(derniere.detune);
          derniere.connect(g);
          g.gain.setValueAtTime(0, t); g.gain.setTargetAtTime(A, t, 0.04);
          g.gain.setTargetAtTime(A * 0.8, t + 0.15, 0.3); g.gain.setTargetAtTime(0, t + d, 0.12);
        }
        g.connect(pi.b.mel.entree);
        finir(derniere, nds);
        if (pi.p.timbre.melodie !== "cloche") {
          // le vibrato (commun à la piste) est branché sur cette note : on le débranche aussi à la fin
          const note = derniere;
          note.onended = () => { try { pi.vibG.disconnect(note.detune); } catch { /* déjà fait */ } liberer(nds); };
        }
        return;
      }
      case "kick": {
        const g = gain(nds), A = 0.36 * e.g;
        const o1 = osc("sine", 120, t, t + 0.5, nds);
        o1.frequency.setValueAtTime(120, t); o1.frequency.exponentialRampToValueAtTime(46, t + 0.12);
        o1.connect(g);
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(A, t + 0.006); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.45);
        g.connect(pi.b.bat.entree);
        finir(o1, nds); return;
      }
      case "caisse": {                        // caisse claire feutrée (balai) : bruit filtré + petit corps
        const src = ctx.createBufferSource(); src.buffer = bruit; nds.push(src);
        const bp = ctx.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = 1600; bp.Q.value = 0.7; nds.push(bp);
        const g = gain(nds), A = 0.34 * e.g;
        src.connect(bp); bp.connect(g);
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(A, t + 0.004); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.24);
        const o1 = osc("triangle", 185, t, t + 0.12, nds), go = gain(nds);
        o1.connect(go);
        go.gain.setValueAtTime(0.0001, t); go.gain.exponentialRampToValueAtTime(0.1 * e.g, t + 0.003); go.gain.exponentialRampToValueAtTime(0.0001, t + 0.1);
        g.connect(pi.b.bat.entree); go.connect(pi.b.bat.entree);
        src.start(t, ((t * 7.3) % 0.7)); src.stop(t + 0.26);
        finir(src, nds); return;
      }
      case "charley": {
        const src = ctx.createBufferSource(); src.buffer = bruit; nds.push(src);
        const hp = ctx.createBiquadFilter(); hp.type = "highpass"; hp.frequency.value = 3800; nds.push(hp);
        const g = gain(nds), A = 0.1 * e.g;
        src.connect(hp); hp.connect(g);
        g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(A, t + 0.002); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.05);
        g.connect(pi.b.bat.entree);
        src.start(t, ((t * 3.1) % 0.9)); src.stop(t + 0.06);
        finir(src, nds); return;
      }
      default:
    }
  }

  // ------------------------------------------------------------------------------------ déroulé
  let piste = null;
  const mourantes = [];
  let avance = o.avance ?? 0.8;

  function enterrer(pi, quand) {
    pi.i = pi.p.evenements.length;                     // plus aucune note de cette piste
    pi.morte = quand + 4;                              // ses dernières notes et sa réverb finissent d'ici là
    mourantes.push(pi);
  }

  function lancer(numero, quand) {
    const p = partition(numero);
    const pi = creerPiste(p, quand);
    piste = pi;
    o.surMorceau?.(p);
    return pi;
  }

  function tic() {
    const now = ctx.currentTime;
    // pistes terminées : on débranche leurs bus
    for (let k = mourantes.length - 1; k >= 0; k--) {
      if (mourantes[k].morte <= now) { liberer(mourantes[k].noeuds); mourantes.splice(k, 1); }
    }
    if (!piste) return;
    const horizon = now + avance;
    const ev = piste.p.evenements, spb = piste.p.secParTemps;
    while (piste.i < ev.length) {
      const e = ev[piste.i], t = piste.debut + e.t * spb;
      if (t > horizon) break;
      piste.i++;
      if (t < now - 0.03 && e.v !== "filtre") continue;          // en retard (onglet ralenti) : on saute
      if (vivants > PLAFOND_NOEUDS && e.v !== "filtre") { sautes++; continue; }
      if (o.voix && e.v !== "filtre" && !o.voix.includes(e.v)) continue;     // banc d'essai : voix isolées
      jouer(piste, e, Math.max(t, now));
    }
    // enchaînement : le suivant démarre sous la fin de celui-ci
    const depart = piste.fin - CHEVAUCHEMENT;
    if (horizon >= depart && o.prochain) {
      const ancienne = piste;
      enterrer(ancienne, ancienne.fin);
      lancer(o.prochain(), Math.max(depart, now));
      tic();
    }
  }

  return {
    demarrer(numero) { lancer(numero, ctx.currentTime + 0.1); tic(); },
    /** Coupe le morceau en cours (fondu court) et en lance un autre. */
    changer(numero) {
      const now = ctx.currentTime;
      if (piste) {
        for (const g of [piste.sortie.gain, piste.envoi.gain]) {
          g.cancelScheduledValues(now); g.setValueAtTime(g.value, now); g.linearRampToValueAtTime(0, now + 0.6);
        }
        enterrer(piste, now + 0.6);
      }
      lancer(numero, now + 0.35);
      tic();
    },
    tic,
    volume(v) { volume.gain.setTargetAtTime(gainVolume(v), ctx.currentTime, 0.06); },
    set avance(s) { avance = s; },
    get avance() { return avance; },
    get vivants() { return vivants; },
    get maxVivants() { return maxVivants; },
    get sautes() { return sautes; },
    get morceau() { return piste ? piste.p : null; },
    /** Position dans le morceau en cours, en secondes. */
    get position() { return piste ? Math.max(0, ctx.currentTime - piste.debut) : 0; },
    fermer() {
      for (const pi of [piste, ...mourantes]) if (pi) liberer(pi.noeuds);
      piste = null; mourantes.length = 0;
      try { vinyleSource?.stop(); } catch { /* déjà arrêtée */ }
      liberer(fixes);
    },
  };
}

// ============================================================================================ contrôleur
// La station chill : 30 morceaux, mélangés, chacun son tour.
export const STATION_CHILL = { id: "chill", nom: "Chill", morceaux: NOMS };

const CLE = "ydz_musique";
const AC = typeof window !== "undefined" ? (window.AudioContext || window.webkitAudioContext) : null;
const enCadre = (() => { try { return typeof window !== "undefined" && window.self !== window.top; } catch { return true; } })();
const prisEnCharge = Boolean(AC) && !enCadre;      // dans l'aperçu (cadre) de l'écran de la tour : pas de musique

const etat = { allumee: false, volume: 30, ouvert: false, numero: null };
(() => {
  try {
    const r = JSON.parse(localStorage.getItem(CLE) || "{}");
    if (typeof r.allumee === "boolean") etat.allumee = r.allumee;
    if (Number.isFinite(r.volume)) etat.volume = Math.max(0, Math.min(100, Math.round(r.volume)));
  } catch { /* stockage indisponible : réglages par défaut */ }
})();
function sauver() {
  try { localStorage.setItem(CLE, JSON.stringify({ allumee: etat.allumee, volume: etat.volume })); } catch { /* sans mémoire */ }
}

let ctx = null, moteur = null, minuterie = null;
const file = creerFile(NB_MORCEAUX);

const enMarche = () => Boolean(ctx && ctx.state === "running");
/** eteinte | attente (allumée, mais le navigateur attend un geste) | lecture */
export const phase = () => (!etat.allumee ? "eteinte" : enMarche() ? "lecture" : "attente");

function boucle(oui) {
  if (oui && !minuterie) {
    minuterie = setInterval(() => {
      if (!enMarche()) return;
      moteur.avance = typeof document !== "undefined" && document.hidden ? 2.5 : 0.8;   // onglet caché : minuteries ralenties
      moteur.tic();
    }, 200);
  } else if (!oui && minuterie) { clearInterval(minuterie); minuterie = null; }
}

// À n'appeler QUE pendant un geste de l'utilisateur.
function demarrer(numero) {
  if (!prisEnCharge) return;
  if (!ctx) {
    try { ctx = new AC({ latencyHint: "playback" }); } catch { ctx = null; return; }
    ctx.onstatechange = () => rendre();
    moteur = creerMoteur(ctx, {
      volume: etat.volume,
      prochain: () => file.prochain(),
      surMorceau: (p) => { etat.numero = p.numero; rendre(); },
    });
    const n = numero ?? file.prochain();
    if (numero != null) file.retirer(numero);
    moteur.demarrer(n);
  } else if (numero != null) {
    file.retirer(numero);
    moteur.changer(numero);
  }
  etat.allumee = true;
  sauver();
  boucle(true);
  if (ctx.state !== "running") ctx.resume().then(rendre, () => rendre());
  rendre();
}

function pause() {
  etat.allumee = false;
  sauver();
  boucle(false);
  if (ctx && ctx.state === "running") ctx.suspend().then(rendre, () => rendre());
  rendre();
}

function suivant() {
  if (!ctx) { demarrer(); return; }
  moteur.changer(file.prochain());
  if (!enMarche()) demarrer();
  rendre();
}

function reglerVolume(v) {
  etat.volume = Math.max(0, Math.min(100, Math.round(Number(v) || 0)));
  moteur?.volume(etat.volume);
}

// Premier geste sur la page : reprend la musique si elle était allumée. Un appui ailleurs ferme le mini-panneau.
function surGeste(ev) {
  if (ev.type === "pointerdown" && etat.ouvert && !ev.target?.closest?.("[data-musique]")) { etat.ouvert = false; rendre(); }
  if (ev.type === "keydown" && ev.key === "Escape") { if (etat.ouvert) { etat.ouvert = false; rendre(); } return; }
  if (!etat.allumee || enMarche()) return;
  if (ev.target?.closest?.("[data-musique-commande]")) return;          // ces boutons agissent eux-mêmes
  const ua = typeof navigator !== "undefined" ? navigator.userActivation : null;
  if (ua && !ua.isActive) return;                                        // appui au doigt : on attend le lever
  demarrer();
}
if (prisEnCharge) {
  for (const type of ["pointerdown", "pointerup", "touchend", "keydown"]) window.addEventListener(type, surGeste, { capture: true, passive: true });
  // Glissière de volume : suivie directement (lissée côté son), mémorisée au lâcher.
  document.addEventListener("input", (ev) => {
    const el = ev.target;
    if (!el?.matches?.("input[data-musique-volume]")) return;
    reglerVolume(el.value);
    el.style.setProperty("--p", `${etat.volume}%`);
    rendre();
  });
  document.addEventListener("change", (ev) => { if (ev.target?.matches?.("input[data-musique-volume]")) sauver(); });
}

// ============================================================================================ interface
const titreEnCours = () => (etat.numero == null ? "Musique chill" : NOMS[etat.numero]);
function sousTitre() {
  const ph = phase();
  if (!prisEnCharge) return "Ce navigateur ne sait pas jouer de son.";
  if (ph === "attente") return "En attente d'un appui pour démarrer";
  if (ph === "eteinte") return etat.numero == null ? `${NB_MORCEAUX} morceaux, chacun son tour` : "En pause";
  return `Morceau ${etat.numero + 1} sur ${NB_MORCEAUX}`;
}
const iconeVolume = () => (etat.volume === 0 ? "volume-x" : etat.volume < 45 ? "volume-1" : "volume-2");

function glissiereVolume() {
  return `<div class="glissiere musique-volume">${ic(iconeVolume(), "pale")}
    <input type="range" min="0" max="100" step="1" value="${etat.volume}" data-musique-volume style="--p:${etat.volume}%" aria-label="Volume de la musique">
    <b>${etat.volume} %</b></div>`;
}
function boutonsLecture(grand) {
  const joue = etat.allumee;
  return `<button type="button" class="btn rond plein musique-lecture${grand ? " grand" : ""}" data-action="musique-lecture" data-musique-commande aria-label="${joue ? "Pause" : "Lecture"}"${prisEnCharge ? "" : " disabled"}>${ic(joue ? "pause" : "play")}</button>
    <button type="button" class="btn rond musique-suivant" data-action="musique-suivant" data-musique-commande aria-label="Morceau suivant"${prisEnCharge ? "" : " disabled"}>${ic("skip-forward")}</button>`;
}

/** Petit bouton haut-parleur (en-tête des pages, ou barre de signature de l'écran de la tour). */
export function boutonMusique(lieu = "entete") {
  if (!prisEnCharge) return "";
  const ph = phase();
  const icone = ph === "attente" ? "touche" : "music";
  return `<button type="button" class="btn musique-bouton ${lieu} ${ph}${etat.ouvert ? " ouvert" : ""}" data-action="musique-panneau" data-musique data-cle="musique-bouton"
    aria-label="Musique : ${ph === "lecture" ? "en lecture" : ph === "attente" ? "en attente d'un appui" : "éteinte"}" aria-expanded="${etat.ouvert}">${ic(icone)}${ph === "lecture" ? '<i class="musique-ondes" aria-hidden="true"><em></em><em></em><em></em></i>' : ""}</button>`;
}

/** Mini-panneau flottant (lecture/pause, suivant, volume). Rendu par la coque, hors des dialogues. */
export function panneauMusique() {
  if (!prisEnCharge || !etat.ouvert) return "";
  const ph = phase();
  return `<div class="musique-panneau ${ph}" data-cle="musique-panneau" data-musique role="dialog" aria-label="Musique de fond">
    <div class="mp-tete"><span class="mp-disque">${ic("disc-3", ph === "lecture" ? "tourne-lent" : "")}</span>
      <div class="mp-titres"><b>${esc(titreEnCours())}</b><small>${esc(sousTitre())}</small></div>
      <button type="button" class="btn rond discret" data-action="musique-fermer" aria-label="Fermer">${ic("x")}</button></div>
    <div class="mp-commandes">${boutonsLecture(true)}</div>
    ${glissiereVolume()}
  </div>`;
}

/** Réglages > Musique. */
export function reglagesMusique() {
  const ph = phase();
  if (!prisEnCharge) {
    return `<p class="bandeau warn">${ic("triangle-alert")}${enCadre ? "La musique ne se règle pas depuis l'aperçu." : "Ce navigateur ne sait pas jouer de son (Web Audio absent)."}</p>`;
  }
  return `
    <p class="panneau-intro">Une petite musique douce en fond, composée par l'interface elle-même : ${NB_MORCEAUX} morceaux qui tournent chacun leur tour.</p>
    <div class="carte bloc">
      <label class="reglage en-ligne"><span class="reglage-nom">${ic("music")} Musique de fond</span>${interrupteurMusique()}
        <small>${ph === "attente" ? "Allumée : le navigateur attend un premier appui sur la page pour jouer du son." : ph === "lecture" ? "En lecture." : "Éteinte."}</small></label>
    </div>
    <div class="carte bloc musique-carte">
      <div class="mp-tete"><span class="mp-disque">${ic("disc-3", ph === "lecture" ? "tourne-lent" : "")}</span>
        <div class="mp-titres"><b>${esc(titreEnCours())}</b><small>${esc(sousTitre())}</small></div>
        <div class="mp-commandes">${boutonsLecture(false)}</div></div>
      ${glissiereVolume()}
    </div>
    <h2 class="rubrique">Les morceaux</h2>
    <div class="musique-liste">${NOMS.map((nom, i) => `<button type="button" class="musique-morceau${i === etat.numero ? " actif" : ""}" data-action="musique-choisir" data-i="${i}" data-musique-commande>
      <em>${String(i + 1).padStart(2, "0")}</em><span>${esc(nom)}</span>${i === etat.numero && ph === "lecture" ? ic("volume-2") : ""}</button>`).join("")}</div>
    <p class="panneau-note">Réglage propre à cet appareil (ce navigateur). Rien n'est téléchargé : chaque morceau est composé et joué sur place.
      Sur la tour, le son sort par la sortie choisie dans Réglages › Général › Son.</p>`;
}
function interrupteurMusique() {
  const actif = etat.allumee;
  return `<button type="button" class="inter${actif ? " actif" : ""}" role="switch" aria-checked="${actif}" data-action="musique-lecture" data-musique-commande aria-label="Musique de fond"><i></i></button>`;
}

export const actionsMusique = {
  "musique-panneau"() { etat.ouvert = !etat.ouvert; },
  "musique-fermer"() { etat.ouvert = false; },
  // allumée et en lecture -> pause ; éteinte, ou allumée mais en attente d'un geste -> lecture (ce clic EST le geste)
  "musique-lecture"() { if (etat.allumee && enMarche()) pause(); else demarrer(); },
  "musique-suivant"() { suivant(); },
  "musique-choisir"({ i }) {
    const n = Number(i);
    if (Number.isInteger(n) && n >= 0 && n < NB_MORCEAUX) demarrer(n);
  },
};

// ============================================================================================ banc d'essai
// Pour les essais automatiques (securite/regression/1.0.42-*). Ne joue rien tout seul.
export const _banc = {
  etat: () => ({
    ...etat, phase: phase(), contexte: ctx ? ctx.state : null, prisEnCharge,
    vivants: moteur ? moteur.vivants : 0, maxVivants: moteur ? moteur.maxVivants : 0, sautes: moteur ? moteur.sautes : 0,
    morceau: moteur?.morceau ? { numero: moteur.morceau.numero, nom: moteur.morceau.nom } : null,
    gain: gainVolume(etat.volume),
  }),
  /** Rendu hors ligne avec le VRAI moteur, horloge accélérée (suspend/resume toutes les `pas` secondes). */
  async rendre({ numeros = [0], secondes = 30, sr = 44100, pas = 0.2, volume = 100, vinyle = true, changerA = [], voix = null, brut = false } = {}) {
    const OAC = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    const oc = new OAC(2, Math.ceil(secondes * sr), sr);
    let k = 0;
    const suivantNum = () => numeros[k++ % numeros.length];
    const morceaux = [];
    const m = creerMoteur(oc, { volume, vinyle, voix, brut, avance: 0.6, prochain: suivantNum, surMorceau: (p) => morceaux.push({ numero: p.numero, a: oc.currentTime }) });
    const releves = [];
    const quantum = 128 / sr;
    let dernier = -1;
    for (let t = pas; t < secondes - 0.05; t += pas) {
      const q = Math.round(t / quantum) * quantum;
      if (q <= dernier) continue;
      dernier = q;
      const aChanger = changerA.some((c) => Math.abs(c - q) < pas / 2);
      oc.suspend(q).then(() => {
        if (aChanger) m.changer(suivantNum());
        m.tic();
        releves.push(m.vivants);
        oc.resume();
      });
    }
    m.demarrer(suivantNum());
    const buf = await oc.startRendering();
    return { buf, releves, maxVivants: m.maxVivants, sautes: m.sautes, morceaux, vivantsFin: m.vivants };
  },
};

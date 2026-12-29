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
// 1.0.45 — « musique de la tour » : l'écran de la tour (souvent sans tactile) joue ce que le téléphone choisit.
//   - l'écran de la tour (le démon le reconnaît à la preuve du kiosque : /api/auth -> ecran) suit l'état du démon :
//     il démarre SANS geste (kiosque lancé avec --autoplay-policy=no-user-gesture-required ; sinon « en attente d'un
//     appui » et reprise au premier geste), applique le volume, exécute chaque commande une seule fois et rapporte
//     ce qu'il joue. Ses propres boutons passent aussi par le démon. Son localStorage n'est plus la référence ;
//   - ailleurs, « Jouer sur : Cet appareil » (défaut, comportement 1.0.42) ou « L'écran de la tour » (aucun son,
//     aucun contexte audio sur cet appareil : il envoie les commandes et affiche le rapport de l'écran).
//
// 1.0.49 — « flash info » : entre deux morceaux, comme à la radio. Là où la musique joue (cet appareil, ou l'écran
//   de la tour), tous les N morceaux : la fin du morceau s'efface (son propre fondu), un court jingle (Web Audio, 2 s),
//   puis la voix du navigateur (speechSynthesis, fr-FR, aucune ressource externe) lit « Flash info. » et les titres du
//   jour, un par un ; puis le morceau suivant démarre. Les titres viennent du démon (GET /api/infos, ydz/infos.py :
//   éteint par défaut, liste fermée de sources). Pas de voix française sur l'appareil (cas probable de l'écran de la
//   tour) : même flash, mais les titres s'AFFICHENT dans un bandeau. Pause, « suivant », extinction ou changement de
//   « Jouer sur » pendant un flash : tout s'arrête net (speechSynthesis.cancel), rien ne reste bloqué ; chaque énoncé
//   a un garde-fou de durée (si `onend` n'arrive jamais, la musique reprend quand même).
//
// Une autre « station » (par ex. une radio) pourrait s'ajouter plus tard : la station chill n'est qu'une source de
// morceaux (STATION_CHILL) branchée sur le contrôleur ; le moteur, lui, ne connaît que des partitions.

import { esc, ic } from "./outils.js";
import { rendre, S, toast, interrupteur, btn, choisir } from "./noyau.js";
import { agir, lire, session } from "./api.js";
import { NOMS, NB_MORCEAUX, partition, gainVolume } from "./musique-partitions.js";
import { actionsPlaylists, blocPlaylists, charger as chargerPlaylists, choisirIci, courante, creerSource, playlists, suivre as suivrePlaylists } from "./playlists.js";   // 1.0.74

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
      // 1.0.49 : entracte (flash info) — le morceau finit seul (son fondu), le suivant attendra qu'on le relance
      if (o.entracte?.(ancienne.fin)) { piste = null; return; }
      lancer(o.prochain(), Math.max(depart, now));
      tic();
    }
  }

  // ------------------------------------------------------------------------------------ jingle (1.0.49)
  // Deux secondes « lo-fi » avant le flash info : un accord feutré (nappe) et quatre notes de vibraphone qui montent,
  // dans la réverbération des morceaux. Passe par la même chaîne de sortie (volume, limiteur, écrêteur).
  function jingle(t) {
    const nds = [];
    const jg = ctx.createGain(); jg.gain.value = 1; nds.push(jg);
    const envoiJ = ctx.createGain(); envoiJ.gain.value = 0.45; nds.push(envoiJ);
    const fj = ctx.createBiquadFilter(); fj.type = "lowpass"; fj.frequency.value = 3200; fj.Q.value = 0.5; nds.push(fj);
    fj.connect(jg); jg.connect(melange); jg.connect(envoiJ); envoiJ.connect(reverb);
    const arret = t + 2.4;
    let derniere = null;
    for (const n of [53, 57, 60, 64, 67]) {             // Fa majeur 9 : nappe douce
      const g = gain(nds), f = mtof(n);
      const o1 = osc("triangle", f, t, arret, nds), o2 = osc("triangle", f, t, arret, nds);
      o1.detune.value = -6; o2.detune.value = 6;
      o1.connect(g); o2.connect(g);
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.035, t + 0.35);
      g.gain.setValueAtTime(0.035, t + 1.3); g.gain.linearRampToValueAtTime(0, t + 2);
      g.connect(fj);
      derniere = o2;
    }
    [72, 76, 79, 84].forEach((n, k) => {                // vibraphone : do mi sol do
      const d = t + 0.08 + k * 0.24, f = mtof(n), g = gain(nds), g2 = gain(nds);
      osc("sine", f, d, arret, nds).connect(g);
      osc("sine", f * 3.99, d, arret, nds).connect(g2);
      g.gain.setValueAtTime(0, d); g.gain.linearRampToValueAtTime(0.11, d + 0.005); g.gain.setTargetAtTime(0, d + 0.005, 0.35);
      g2.gain.setValueAtTime(0, d); g2.gain.linearRampToValueAtTime(0.012, d + 0.003); g2.gain.setTargetAtTime(0, d + 0.003, 0.07);
      g.connect(fj); g2.connect(fj);
    });
    compter(nds.length);
    derniere.onended = () => liberer(nds);
    return {
      duree: 2,
      /** Coupe net (pause, « suivant » pendant le jingle) : plus rien ne sort, les nœuds finissent seuls. */
      couper() { try { jg.gain.cancelScheduledValues(ctx.currentTime); jg.gain.setValueAtTime(0, ctx.currentTime); } catch { /* fermé */ } },
    };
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
    jingle,
    /** 1.0.49 : coupe le morceau en cours (fondu court) SANS en lancer d'autre. Renvoie l'heure (contexte) de la fin. */
    couper() {
      const now = ctx.currentTime;
      if (!piste) return now;
      for (const g of [piste.sortie.gain, piste.envoi.gain]) {
        g.cancelScheduledValues(now); g.setValueAtTime(g.value, now); g.linearRampToValueAtTime(0, now + 0.6);
      }
      enterrer(piste, now + 0.6);
      piste = null;
      return now + 0.6;
    },
    /** Banc d'essai (1.0.49) : le morceau en cours finit dans `s` secondes (avec son fondu). */
    abreger(s) {
      if (!piste) return;
      const now = ctx.currentTime;
      piste.fin = now + s;
      for (const g of [piste.sortie.gain, piste.envoi.gain]) {
        g.cancelScheduledValues(now); g.setValueAtTime(g.value, now); g.linearRampToValueAtTime(0, piste.fin);
      }
    },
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
  if (roleEcran()) return;                 // 1.0.45 : sur l'écran de la tour, la référence est le démon
  try { localStorage.setItem(CLE, JSON.stringify({ allumee: etat.allumee, volume: etat.volume })); } catch { /* sans mémoire */ }
}

// ============================================================================================ musique de la tour (1.0.45)
// Le démon garde un petit état partagé (ydz/musique.py, POST /api/musique, bloc « musique » de /api/etat) :
//   - le navigateur de l'ÉCRAN DE LA TOUR (reconnu par le démon : /api/auth -> ecran) le suit : il joue, applique le
//     volume, exécute chaque commande (suivant / choisir) une seule fois, et rapporte ce qu'il joue ;
//   - un téléphone ou un PC peut « Jouer sur : l'écran de la tour » : il n'ouvre alors AUCUN contexte audio, il
//     envoie ses commandes au démon et affiche ce que l'écran rapporte. « Cet appareil » : comme en 1.0.42.
const CLE_CIBLE = "ydz_musique_cible";      // « appareil » (défaut) | « tour » — propre à chaque appareil
const CLE_SEQ = "ydz_musique_seq";          // écran : dernière commande vue {id, seq} (gardée sur l'appareil)
const MUET_APRES_S = 45;                    // sans rapport de l'écran depuis 45 s (allumée) : « ne répond pas »
const BATTEMENT_MS = 20000;                 // l'écran redit ce qu'il joue toutes les 20 s, même sans changement

let cible = "appareil";
try { if (localStorage.getItem(CLE_CIBLE) === "tour") cible = "tour"; } catch { /* stockage indisponible */ }
let tour = null;                            // dernier état « musique » du démon (validé)
let tourRecuA = 0;
let glisseJusqua = 0;                       // pendant qu'on tire la glissière, l'état reçu ne la fait pas sauter
let memoireSeq = null;
try { const m = JSON.parse(localStorage.getItem(CLE_SEQ) || "null"); if (m && typeof m.id === "string" && Number.isSafeInteger(m.seq)) memoireSeq = m; } catch { /* sans mémoire */ }

/** Ce navigateur est-il l'écran de la tour ? (le démon le dit, d'après la preuve du kiosque ; jamais en démo) */
export const roleEcran = () => Boolean(session.auth?.ecran === true && !session.demo);
/** Ce téléphone / PC pilote-t-il la musique de la tour ? */
const piloteTour = () => !roleEcran() && cible === "tour";
const visible = () => !enCadre && (prisEnCharge || piloteTour());

const entierEntre = (v, lo, hi) => Number.isInteger(v) && v >= lo && v <= hi;
function valide(m) {
  return Boolean(m) && typeof m === "object" && typeof m.allumee === "boolean" && entierEntre(m.volume, 0, 100)
    && typeof m.id === "string" && m.id.length <= 32 && Number.isSafeInteger(m.seq) && m.seq >= 0
    && (m.numero === null || entierEntre(m.numero, 0, NB_MORCEAUX - 1));
}

/** Un nouvel état « musique » (flux, réponse de la route, ou relecture). */
function recevoirTour(m) {
  if (!valide(m)) return;
  tour = "liste" in m ? m : { ...m, liste: tour?.liste ?? null };      // 1.0.74 (A74-05) : en mode Invités la tour ne la dit plus : la dernière connue vaut toujours
  tourRecuA = Date.now();
  if (roleEcran()) appliquerEcran(m);
}

// Écran : la commande (id, seq) est-elle nouvelle ? Aucune mémoire (premier passage de ce navigateur) : on adopte la
// séquence sans exécuter. La mémoire est gardée sur l'appareil : un rechargement ne rejoue jamais une vieille commande.
let executees = 0;                          // commandes exécutées par cette page (banc d'essai)
function nouvelleCommande(m) {
  const vu = memoireSeq;
  memoireSeq = { id: m.id, seq: m.seq };
  try { localStorage.setItem(CLE_SEQ, JSON.stringify(memoireSeq)); } catch { /* sans mémoire */ }
  if (!vu || !m.commande || typeof m.commande !== "object") return null;
  const nouvelle = m.id !== vu.id || m.seq > vu.seq;     // autre id : démon redémarré (ou séquence repartie à 1)
  if (!nouvelle) return null;
  const c = m.commande;
  if (c.type === "suivant" || c.type === "playlist" || c.type === "flash" || (c.type === "choisir" && entierEntre(c.morceau, 0, NB_MORCEAUX - 1))) { executees++; return c; }
  return null;
}

let repriseA = 0;
function appliquerEcran(m) {
  if (!prisEnCharge) return;
  if (m.volume !== etat.volume && Date.now() > glisseJusqua) reglerVolume(m.volume);
  const cmd = nouvelleCommande(m);
  if (cmd?.type === "flash" && cmd.seul === true) { titresSeuls(); if (m.allumee === etat.allumee) { rendre(); return; } }      // 1.0.74 : flash à heure fixe
  if (m.allumee) {
    if (cmd?.type === "choisir") demarrer(cmd.morceau);
    else if (cmd?.type === "suivant") { arreterFlash(); if (ctx) moteur.changer(file.prochain()); demarrer(); }
    else if (cmd?.type === "playlist") { arreterFlash(); file.recommencer(); if (ctx) moteur.changer(file.prochain()); demarrer(); }      // 1.0.74
    else if (cmd?.type === "flash" && !cmd.seul) flashSurEcran();      // 1.0.49 : « Écouter un flash maintenant » depuis le téléphone
    else if (!ctx || !etat.allumee) demarrer();          // sans geste : le kiosque est lancé avec l'autoplay permis
    else if (!enMarche() && Date.now() - repriseA > 10000) {
      // contexte resté suspendu (navigateur sans la permission) : on retente de temps en temps ; sinon le premier
      // appui sur l'écran le reprend (surGeste) et l'interface dit « en attente d'un appui »
      repriseA = Date.now();
      ctx.resume().then(rendre, () => rendre());
    }
  } else if (etat.allumee) pause();
  rendre();
}

// Écran : rapporte au démon ce qu'il joue, quand ça change (au plus une fois par seconde) et toutes les 20 s.
let dernierRapport = { cle: "", a: 0 };
function rapporter() {
  if (!roleEcran() || !tour) return;
  const joue = etat.allumee && enMarche();
  const numero = etat.numero ?? null;
  const voix = VOIX.cherchee ? aUneVoix() : null;          // 1.0.49 : l'écran a-t-il une voix française ?
  const cle = `${joue}:${numero}:${voix}`;
  const maintenant = Date.now();
  if (maintenant - dernierRapport.a < 1000) return;
  if (cle === dernierRapport.cle && (maintenant - dernierRapport.a < BATTEMENT_MS || !tour.allumee)) return;
  dernierRapport = { cle, a: maintenant };
  agir("/api/musique", voix === null ? { action: "rapport", joue, numero } : { action: "rapport", joue, numero, voix }).catch(() => { dernierRapport.a = 0; });
}

// Commande envoyée au démon (écran ou téléphone). La réponse est l'état à jour : appliquée tout de suite.
function envoyer(corps) {
  return agir("/api/musique", corps).then((r) => { recevoirTour(r); rendre(); return r; }, (e) => {
    if (e?.code !== "annule") toast(e?.message || "La tour n'a pas pris la commande.", "erreur");
    rendre();
  });
}

let volumeEnvoi = null;
function envoyerVolume(v) {
  clearTimeout(volumeEnvoi);
  volumeEnvoi = setTimeout(() => envoyer({ action: "regler", volume: v }), 250);
}

// Suivi : l'état « musique » arrive avec /api/etat (S.etat). Si le flux est en pause (écran en veille), l'écran
// relit /api/musique lui-même : la musique se pilote aussi quand l'écran dort.
let dernierVu = null, relectureA = 0;
if (typeof window !== "undefined" && !enCadre) {
  setInterval(() => {
    if (session.demo && !piloteTour()) return;
    const m = S.etat?.musique;
    if (m && m !== dernierVu) { dernierVu = m; recevoirTour(m); if (piloteTour()) rendre(); }
    if (roleEcran()) {
      if (Date.now() - tourRecuA > 6000 && Date.now() - relectureA > 3000) {
        relectureA = Date.now();
        lire("/api/musique").then((x) => recevoirTour(x)).catch(() => {});
      }
      rapporter();
    }
    else if (etat.allumee && !piloteTour()) suivrePlaylists();          // 1.0.74 : aucune requête tant qu'aucune playlist n'existe
  }, 1000);
}

let ctx = null, moteur = null, minuterie = null;
const file = creerSource(() => courante(roleEcran() ? tour || {} : null));      // 1.0.74 : les 30 morceaux, ou la playlist du moment

const enMarche = () => Boolean(ctx && ctx.state === "running");
/** 1.0.55 — le volume général de cet appareil (0 à 100, celui de la musique) : les bruitages des Bureaux le suivent. */
export const volumeMusique = () => etat.volume;
/** eteinte | attente (allumée, mais le navigateur attend un geste) | lecture */
export const phase = () => (!etat.allumee ? "eteinte" : enMarche() ? "lecture" : "attente");

function boucle(oui) {
  if (oui && !minuterie) {
    minuterie = setInterval(() => {
      if (!enMarche()) return;
      moteur.avance = typeof document !== "undefined" && document.hidden ? 2.5 : 0.8;   // onglet caché : minuteries ralenties
      moteur.tic();
      flashTic();                                     // 1.0.49 : fin du morceau atteinte -> jingle
    }, 200);
  } else if (!oui && minuterie) { clearInterval(minuterie); minuterie = null; }
}

// À n'appeler QUE pendant un geste de l'utilisateur.
// `sansMorceau` (1.0.49) : le prochain appel prépare le son (contexte, moteur) sans lancer de morceau — le flash
// « maintenant » joue d'abord son jingle et sa voix, le morceau vient après. (Le contexte audio reste créé à un seul
// endroit : ici, dans demarrer, pendant un geste.)
let sansMorceau = false;
function demarrer(numero) {
  if (!prisEnCharge) return;
  if (!ctx) {
    try { ctx = new AC({ latencyHint: "playback" }); } catch { ctx = null; return; }
    ctx.onstatechange = () => rendre();
    moteur = creerMoteur(ctx, {
      volume: etat.volume,
      prochain: () => file.prochain(),
      surMorceau: (p) => { etat.numero = p.numero; surNouveauMorceau(); rendre(); },
      entracte: (fin) => entracte(fin),               // 1.0.49 : flash info entre deux morceaux
    });
    if (!sansMorceau) {
      const n = numero ?? file.prochain();
      if (numero != null) file.retirer(numero);
      moteur.demarrer(n);
    }
  } else if (numero != null) {
    arreterFlash();                                   // 1.0.49 : un morceau choisi coupe le flash
    file.retirer(numero);
    moteur.changer(numero);
  } else if (!sansMorceau && !moteur.morceau && !FLASH.phase) {
    moteur.demarrer(file.prochain());                 // 1.0.49 : coupée pendant un flash, entre deux morceaux
  }
  amorcerVoix();                                      // 1.0.49 : ce geste débloque aussi la voix (Safari)
  etat.allumee = true;
  sauver();
  boucle(true);
  if (ctx.state !== "running") ctx.resume().then(rendre, () => rendre());
  rendre();
}

function pause() {
  arreterFlash();                                     // 1.0.49 : la voix se tait net
  etat.allumee = false;
  sauver();
  boucle(false);
  if (ctx && ctx.state === "running") ctx.suspend().then(rendre, () => rendre());
  rendre();
}

function suivant() {
  arreterFlash();
  if (!ctx) { demarrer(); return; }
  moteur.changer(file.prochain());
  if (!enMarche()) demarrer();
  rendre();
}

/** 1.0.74 : une playlist (null : tous les morceaux), là où la musique joue : cet appareil, ou l'écran de la tour. */
export function jouerPlaylist(id) {
  if (piloteTour() || roleEcran()) {
    if (roleEcran() && ctx && !enMarche()) ctx.resume().catch(() => {});
    return envoyer({ action: "playlist", id });
  }
  const lancer = () => {
    if (!choisirIci(id)) { toast("Cette playlist n'existe plus.", "erreur"); return; }
    file.recommencer();
    if (ctx) { arreterFlash(); moteur.changer(file.prochain()); }
    demarrer();
  };
  if (id === null || playlists().some((p) => p.id === id)) { lancer(); return undefined; }
  return chargerPlaylists().then(lancer);
}
/** 1.0.74 : ce que les favoris et la recherche savent faire de la musique : lecture, pause, suivant, volume (0 à 100). */
export function commanderMusique(quoi, v) {
  if (!commandesActives()) { toast("Ce navigateur ne sait pas jouer de son.", "erreur"); return undefined; }
  if (quoi === "suivant") return actionsMusique["musique-suivant"]();
  if (quoi === "volume") {
    if (piloteTour()) return envoyer({ action: "regler", volume: v });
    reglerVolume(v); rendre();
    if (roleEcran()) return envoyer({ action: "regler", volume: v });
    sauver();
    return undefined;
  }
  const x = vue();
  return (quoi === "lecture") === (x.allumee && x.phase !== "attente") ? undefined : actionsMusique["musique-lecture"]();
}

function reglerVolume(v) {
  etat.volume = Math.max(0, Math.min(100, Math.round(Number(v) || 0)));
  moteur?.volume(etat.volume);
}

// Premier geste sur la page : reprend la musique si elle était allumée. Un appui ailleurs ferme le mini-panneau.
function surGeste(ev) {
  if (ev.type === "pointerdown" && etat.ouvert && !ev.target?.closest?.("[data-musique]")) { etat.ouvert = false; rendre(); }
  if (ev.type === "keydown" && ev.key === "Escape") { if (etat.ouvert) { etat.ouvert = false; rendre(); } return; }
  if (piloteTour() || (roleEcran() && !tour)) return;   // 1.0.45 : ce téléphone ne joue rien ; l'écran attend le démon
  if (!etat.allumee || enMarche()) return;
  if (ev.target?.closest?.("[data-musique-commande]")) return;          // ces boutons agissent eux-mêmes
  const ua = typeof navigator !== "undefined" ? navigator.userActivation : null;
  if (ua && !ua.isActive) return;                                        // appui au doigt : on attend le lever
  demarrer();
}
if (prisEnCharge) {
  for (const type of ["pointerdown", "pointerup", "touchend", "keydown"]) window.addEventListener(type, surGeste, { capture: true, passive: true });
}
if (typeof window !== "undefined" && !enCadre) {
  // Glissière de volume : suivie directement (lissée côté son), mémorisée au lâcher.
  // 1.0.45 : en pilotant la tour (ou sur l'écran de la tour), la valeur part au démon 250 ms après le dernier mouvement.
  const volumeDe = (el) => Math.max(0, Math.min(100, Math.round(Number(el.value) || 0)));
  document.addEventListener("input", (ev) => {
    const el = ev.target;
    if (!el?.matches?.("input[data-musique-volume]")) return;
    const v = volumeDe(el);
    glisseJusqua = Date.now() + 1500;
    if (piloteTour()) { if (tour) tour = { ...tour, volume: v }; envoyerVolume(v); }
    else { reglerVolume(v); if (roleEcran()) envoyerVolume(v); }
    el.style.setProperty("--p", `${v}%`);
    rendre();
  });
  document.addEventListener("change", (ev) => {
    if (!ev.target?.matches?.("input[data-musique-volume]")) return;
    if (piloteTour() || roleEcran()) envoyerVolume(volumeDe(ev.target));
    else sauver();
  });
}

// ============================================================================================ flash info (1.0.49)
// Les titres viennent du démon (GET /api/infos) : déjà nettoyés là-bas, ils restent des DONNÉES ici — échappés par
// `esc` avant le DOM, donnés en texte brut à la voix (SpeechSynthesisUtterance.text, jamais du SSML).
const CLE_LUS = "ydz_flash_lus";                 // titres déjà lus sur CET appareil (les plus récents, bornés)
const LUS_MAX = 80;
const PAUSE_TITRES_MS = 650;                     // courte pause entre deux titres
const JINGLE_MS = 2150;
const VOLUME_VOIX_MIN = 0.4;                     // la voix suit le volume de la musique, sans descendre sous 40 %
const RELIRE_INFOS_MS = 5 * 60 * 1000;           // l'appareil qui joue redemande les titres toutes les 5 min au plus
const synthese = () => (typeof window !== "undefined" && window.speechSynthesis && typeof window.SpeechSynthesisUtterance === "function" ? window.speechSynthesis : null);

// --- la voix : meilleure voix française de l'appareil (locale d'abord) ; la liste arrive souvent après coup
const VOIX = { voix: null, cherchee: false, amorcee: false, toutes: [] };
// 1.0.74 : la voix et le débit choisis sur CET appareil (chaque appareil a les siennes)
const CLE_VOIX = "ydz_voix";
export const DEBITS = [[0.8, "Lent"], [1, "Normal"], [1.2, "Rapide"], [1.4, "Très rapide"]];
const reglageVoix = { uri: "", debit: 1 };
try { const x = JSON.parse(localStorage.getItem(CLE_VOIX) || "{}"); if (typeof x.uri === "string") reglageVoix.uri = x.uri.slice(0, 300); if (DEBITS.some(([d]) => d === x.debit)) reglageVoix.debit = x.debit; } catch { /* sans mémoire */ }
function garderVoix(plus) { Object.assign(reglageVoix, plus); try { localStorage.setItem(CLE_VOIX, JSON.stringify(reglageVoix)); } catch { /* pour cette page */ } choisirVoix(); rendre(); }
function choisirVoix() {
  const s = synthese();
  let l = [];
  try { l = s ? Array.from(s.getVoices() || []) : []; } catch { l = []; }
  const fr = l.filter((v) => v && typeof v.lang === "string" && /^fr([-_]|$)/i.test(v.lang));
  const note = (v) => (/^fr[-_]fr$/i.test(v.lang) ? 4 : 0) + (v.localService ? 2 : 0) + (v.default ? 1 : 0);
  fr.sort((a, b) => note(b) - note(a));
  const avant = VOIX.voix;
  VOIX.toutes = fr;
  VOIX.voix = fr.find((v) => v.voiceURI === reglageVoix.uri) || fr[0] || null;
  if (l.length || !s) VOIX.cherchee = true;
  if (avant !== VOIX.voix) rendre();
}
export const aUneVoix = () => Boolean(synthese() && VOIX.voix);
if (typeof window !== "undefined" && !enCadre) {
  const s = synthese();
  if (s) {
    choisirVoix();
    try { if (s.addEventListener) s.addEventListener("voiceschanged", choisirVoix); else s.onvoiceschanged = choisirVoix; } catch { /* sans événement */ }
    setTimeout(() => { choisirVoix(); VOIX.cherchee = true; rendre(); }, 2500);     // aucune voix au bout de 2,5 s : on le dit
  } else VOIX.cherchee = true;
}
/** Safari (iPhone) : la synthèse ne parle qu'après un premier énoncé lancé PENDANT un geste. Appelé dans chaque geste
 *  qui allume la musique ou le flash : un énoncé vide et muet suffit. */
function amorcerVoix() {
  const s = synthese();
  if (!s || VOIX.amorcee) return;
  try {
    const u = new window.SpeechSynthesisUtterance(" ");
    u.volume = 0; u.lang = "fr-FR";
    if (s.speaking || s.pending) s.cancel();
    s.speak(u);
    VOIX.amorcee = true;
  } catch { /* sans voix : le flash s'affichera */ }
  choisirVoix();
}
const volumeVoix = () => Math.max(VOLUME_VOIX_MIN, Math.min(1, etat.volume / 100));
/** Dit un texte. Résout « fini » (fin normale, ou garde-fou de durée écoulé : la musique ne reste jamais bloquée),
 *  ou « erreur » (pas de voix utilisable : le flash passe à l'affichage). */
function dire(texte, j) {
  const s = synthese();
  if (!s || !VOIX.voix) return Promise.resolve("erreur");
  return new Promise((resoudre) => {
    let fini = false, garde = null, relance = null;
    const fin = (r) => {
      if (fini) return;
      fini = true; clearTimeout(garde); clearInterval(relance);
      FLASH.attentes.delete(fin);
      resoudre(r);
    };
    FLASH.attentes.add(fin);                          // arreterFlash la termine, même si `onend` ne vient jamais
    let u;
    try {
      u = new window.SpeechSynthesisUtterance(String(texte));
      u.lang = "fr-FR"; u.voice = VOIX.voix; u.volume = volumeVoix(); u.rate = reglageVoix.debit; u.pitch = 1;
    } catch { resoudre("erreur"); return; }
    u.onend = () => fin("fini");
    u.onerror = (e) => fin(e?.error === "interrupted" || e?.error === "canceled" ? "fini" : "erreur");
    // garde-fou : ~1,5 s + 90 ms par caractère (20 s au plus) ; au-delà, on coupe et on passe à la suite
    garde = setTimeout(() => { if (j === FLASH.jeton) { try { s.cancel(); } catch { /* déjà muette */ } } noter("garde-fou"); fin("fini"); },
      Math.min(25000, 1500 + (90 * String(texte).length) / Math.min(1, reglageVoix.debit)));
    // file figée (Safari, Chrome) : resume() relance une synthèse restée en pause
    relance = setInterval(() => { try { if (s.paused) s.resume(); } catch { /* rien */ } }, 1000);
    try {
      if (s.speaking || s.pending) s.cancel();
      if (s.paused) s.resume();
      s.speak(u);
    } catch { fin("erreur"); }
  });
}

// --- titres lus (sur cet appareil), état du flash
let lus = [];
try { const x = JSON.parse(localStorage.getItem(CLE_LUS) || "[]"); if (Array.isArray(x)) lus = x.filter((t) => typeof t === "string" && t.length <= 300).slice(-LUS_MAX); } catch { /* sans mémoire */ }
function marquerLu(t) {
  lus = [...lus.filter((x) => x !== t), t].slice(-LUS_MAX);
  try { localStorage.setItem(CLE_LUS, JSON.stringify(lus)); } catch { /* sans mémoire */ }
}
// phase : null | attente (fin du morceau) | jingle | annonce (« Flash info. ») | titre
const FLASH = { infos: null, lueA: 0, compte: 0, phase: null, titres: [], i: -1, jeton: 0, fin: 0, attentes: new Set(), jingle: null, sansVoix: false, joues: 0, journal: [] };
const noter = (x) => { FLASH.journal.push(x); if (FLASH.journal.length > 60) FLASH.journal.shift(); };

const FIXES = { matin: "08:00", soir: "19:30" };
const RE_HM = /^([01]\d|2[0-3]):[0-5]\d$/;
// 1.0.74 (A74-02) : la nuit de l'écran à cette heure-là (calculée par la tour), et le dernier flash qui n'a pas été lu
const nuitValide = (n) => (n && RE_HM.test(n.de) && RE_HM.test(n.a) ? { de: n.de, a: n.a, soleil: n.soleil === true } : null);
const pasLuValide = (p) => (p && Number.isFinite(p.t) && typeof p.raison === "string" ? { t: p.t, raison: p.raison.slice(0, 60) } : null);
function direPasLu(p) {
  const d = new Date(p.t * 1000), jour = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(), n = Math.round((jour(new Date()) - jour(d)) / 86400000);
  return `${n === 0 ? "Aujourd'hui" : n === 1 ? "Hier" : `Le ${d.toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}`} à ${d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}, pas lu : ${p.raison}.`;
}
const notesFixe = (f) => `${f.nuit ? `<p class="flash-nuit">${ic("moon")}<span>À cette heure l'écran est en nuit (${f.nuit.de} → ${f.nuit.a}${f.nuit.soleil ? ", selon le soleil" : ""}) : le flash ne sera pas lu.</span></p>` : ""}${
  f.actif && f.pasLu ? `<p class="flash-pas-lu">${esc(direPasLu(f.pasLu))}</p>` : ""}`;
function infosValides(d) {
  if (!d || typeof d !== "object" || typeof d.actif !== "boolean") return null;
  const titres = Array.isArray(d.titres) ? d.titres.filter((t) => typeof t === "string" && t.trim()).slice(0, 20).map((t) => t.slice(0, 220)) : [];
  const sources = Array.isArray(d.sources) ? d.sources.filter((x) => x && typeof x.cle === "string" && typeof x.nom === "string").slice(0, 10) : [];
  return {
    actif: d.actif, source: typeof d.source === "string" ? d.source : "", sources, titres,
    tous_les: entierEntre(d.tous_les, 2, 10) ? d.tous_les : 3, nombre: entierEntre(d.nombre, 1, 5) ? d.nombre : 3,
    maj: Number.isFinite(d.maj) ? d.maj : null, etat: ["ok", "jamais", "echec"].includes(d.etat) ? d.etat : "jamais",
    erreur: typeof d.erreur === "string" ? d.erreur.slice(0, 120) : null, en_cours: d.en_cours === true,
    voix_ecran: typeof d.voix_ecran === "boolean" ? d.voix_ecran : null,
    entre: d.entre !== false, fixe: Object.fromEntries(Object.entries(FIXES).map(([q, h]) => { const f = d.fixe?.[q]; return [q, { actif: f?.actif === true, heure: RE_HM.test(f?.heure || "") ? f.heure : h, nuit: nuitValide(d.fixe_nuit?.[q]), pasLu: pasLuValide(d.pas_lu?.[q]) }]; })),      // 1.0.74
  };
}
function recevoirInfos(d) {
  const v = infosValides(d);
  if (v) { FLASH.infos = v; FLASH.lueA = Date.now(); }
  return FLASH.infos;
}
/** Cet appareil joue-t-il la musique (et donc le flash) ? */
const joueIci = () => prisEnCharge && !piloteTour() && etat.allumee;
let infosLecture = null;
/** Relit /api/infos. `ecoute` : cet appareil joue (seul cas où la tour va chercher des titres). */
export function chargerInfos(ecoute = joueIci()) {
  if (!(session.demo || session.auth?.connecte || session.auth?.local || roleEcran())) return Promise.resolve(FLASH.infos);
  if (infosLecture) return infosLecture;
  infosLecture = lire(`/api/infos${ecoute ? "?ecoute=1" : ""}`).then(recevoirInfos, () => FLASH.infos)
    .finally(() => { infosLecture = null; rendre(); });
  return infosLecture;
}
// Délai avant de redemander les titres : 5 min ; 20 s tant que le flash est allumé sans aucun titre (première
// récupération de la tour, qui ne part que si quelqu'un écoute).
const delaiInfos = () => (!FLASH.infos ? 0 : FLASH.infos.actif && !FLASH.infos.titres.length ? 20000 : RELIRE_INFOS_MS);
function surNouveauMorceau() {
  if (Date.now() - FLASH.lueA > delaiInfos()) chargerInfos(true).catch(() => {});
}
/** Titres à lire : les nouveaux (jamais lus ici) d'abord ; `tout` (essai « maintenant ») : sinon les plus récents. */
function aLire(inf, tout = false) {
  if (!inf) return [];
  const nouveaux = inf.titres.filter((t) => !lus.includes(t));
  return (nouveaux.length ? nouveaux : tout ? inf.titres : []).slice(0, inf.nombre);
}
// Appelé par le moteur au moment d'enchaîner : vrai = on garde l'entracte pour un flash.
function entracte(fin) {
  FLASH.compte++;
  const inf = FLASH.infos;
  if (!inf?.actif || !inf.entre || FLASH.phase || FLASH.compte < inf.tous_les) return false;
  const t = aLire(inf);
  if (!t.length) { noter("rien de nouveau"); return false; }     // rien de nouveau : pas de flash (on réessaie au prochain)
  FLASH.compte = 0;
  preparerFlash(t, fin);
  return true;
}
function preparerFlash(titres, fin) {
  FLASH.jeton++;
  FLASH.titres = titres.slice();
  FLASH.i = -1; FLASH.phase = "attente"; FLASH.fin = fin; FLASH.sansVoix = !aUneVoix(); FLASH.joues++;
  noter("attente");
  rendre();
}
// Attente annulable : arreterFlash la termine tout de suite (résultat faux), aucune promesse ne reste pendante.
const attendreMs = (ms, j) => new Promise((res) => {
  let id = null;
  const fin = (ok) => { clearTimeout(id); FLASH.attentes.delete(fin); res(ok && j === FLASH.jeton); };
  id = setTimeout(() => fin(true), ms);
  FLASH.attentes.add(fin);
});
function flashTic() {
  if (FLASH.phase === "attente" && ctx && moteur && ctx.currentTime >= FLASH.fin - 0.15) lancerJingle();
}
function lancerJingle() {
  const j = FLASH.jeton;
  FLASH.phase = "jingle";
  FLASH.jingle = moteur.jingle(ctx.currentTime + 0.05);
  noter("jingle");
  rendre();
  attendreMs(JINGLE_MS, j).then((ok) => { if (ok) lireTitres(j); });
}
const dureeAffichage = (t) => Math.min(9000, 3000 + 45 * t.length);
async function lireTitres(j) {
  FLASH.phase = "annonce";
  noter("annonce");
  rendre();
  if (!FLASH.sansVoix) {
    if ((await dire("Flash info.", j)) === "erreur" && j === FLASH.jeton) FLASH.sansVoix = true;
    if (j !== FLASH.jeton) return;
  }
  if (FLASH.sansVoix && !(await attendreMs(1500, j))) return;
  for (let k = 0; k < FLASH.titres.length; k++) {
    if (j !== FLASH.jeton) return;
    const t = FLASH.titres[k];
    FLASH.i = k; FLASH.phase = "titre";
    marquerLu(t);
    noter(`titre ${k + 1}`);
    rendre();
    if (!FLASH.sansVoix) {
      if ((await dire(t, j)) === "erreur" && j === FLASH.jeton) FLASH.sansVoix = true;
      if (j !== FLASH.jeton) return;
    }
    if (FLASH.sansVoix && !(await attendreMs(dureeAffichage(t), j))) return;
    if (!(await attendreMs(PAUSE_TITRES_MS, j))) return;
  }
  finFlash(j);
}
function finFlash(j) {
  if (j !== FLASH.jeton) return;
  FLASH.phase = null; FLASH.i = -1; FLASH.jingle = null;
  noter("fin");
  if (etat.allumee && moteur && !moteur.morceau) moteur.demarrer(file.prochain());
  rendre();
}
/** Arrêt net (pause, suivant, extinction, autre « Jouer sur ») : voix coupée, minuteries annulées, rien ne reste. */
function arreterFlash() {
  if (!FLASH.phase) return;
  FLASH.jeton++;
  for (const fin of [...FLASH.attentes]) fin(false);
  FLASH.attentes.clear();
  FLASH.jingle?.couper();
  FLASH.jingle = null; FLASH.phase = null; FLASH.i = -1;
  try { synthese()?.cancel(); } catch { /* déjà muette */ }
  noter("arret");
  rendre();
}
/** Flash tout de suite sur CET appareil (dans un geste ici ; sans geste sur l'écran de la tour). */
function flashMaintenant(titres) {
  if (!prisEnCharge || !titres?.length) return false;
  arreterFlash();
  sansMorceau = true;
  try { demarrer(); } finally { sansMorceau = false; }  // contexte prêt (dans le geste), aucun morceau lancé
  if (!ctx) return false;
  FLASH.compte = 0;
  preparerFlash(titres, moteur.couper());
  flashTic();
  return true;
}
/** 1.0.74 : les titres seuls : la voix (ou l'affichage), sans jingle, sans lancer ni couper de musique. Si elle joue, le flash ordinaire. */
function parlerSeul(titres) {
  if (!titres?.length || enCadre) return false;
  if (etat.allumee && enMarche()) return flashMaintenant(titres);
  arreterFlash();
  amorcerVoix();
  FLASH.jeton++; FLASH.titres = titres.slice(); FLASH.i = -1; FLASH.sansVoix = !aUneVoix(); FLASH.joues++; FLASH.fin = 0;
  noter("seul");
  lireTitres(FLASH.jeton);
  return true;
}
function titresSeuls() { chargerInfos(true).then((inf) => { if (inf?.actif) parlerSeul(aLire(inf, true)); }); }
/** « Lire les titres maintenant » (page, favori, recherche) : sur cet appareil, ou sur l'écran de la tour s'il est choisi. Des titres de plus
 *  d'une demi-heure sont redemandés d'abord : la même cadence que la musique. */
export async function lireLesTitres() {
  amorcerVoix();                                      // pendant le geste : sans lui, un iPhone reste muet
  if (session.demo || session.auth?.connecte || session.auth?.local || roleEcran()) await chargerInfos();
  let inf = FLASH.infos;
  if (!inf?.actif) { toast("Le flash info est éteint : allume-le dans Réglages › Musique.", "info", 6000); return; }
  if (!inf.titres.length || !inf.maj || Date.now() / 1000 - inf.maj > 1800) {
    const r = await agir("/api/infos", { action: "actualiser", lecture: true });      // A74-07 : jamais de requête forcée en économie de données
    if (r?.lance || r?.en_cours) toast("La tour va chercher les titres…");
    recevoirInfos(r);
    if (r?.eco === true) {
      if (!FLASH.infos.titres.length) { toast("Économie de données : la tour n'a encore aucun titre. « Actualiser », dans Réglages › Musique, va les chercher quand même.", "info", 7000); return; }
      toast("Économie de données : ce sont les derniers titres déjà reçus.", "info", 5000);
    }
    for (let k = 0; k < 14 && FLASH.infos.en_cours; k++) { await new Promise((f) => setTimeout(f, 1500)); await chargerInfos(); }
    inf = FLASH.infos;
  }
  if (!inf.titres.length) { toast(inf.erreur ? `Pas de titres : ${inf.erreur}` : "Aucun titre pour l'instant.", "erreur"); return; }
  if (piloteTour()) { await envoyer({ action: "flash" }); return; }
  parlerSeul(aLire(inf, true));
}
// Écran de la tour : commande « flash » reçue du démon (le téléphone a appuyé sur « Écouter un flash maintenant »).
function flashSurEcran() {
  chargerInfos(true).then((inf) => {
    const t = aLire(inf, true);
    if (inf?.actif && t.length) flashMaintenant(t);
    else demarrer();
  });
}
if (typeof window !== "undefined" && !enCadre) {
  // l'appareil qui joue garde ses titres à jour (et dit à la tour que quelqu'un écoute)
  setInterval(() => { if (joueIci() && enMarche() && Date.now() - FLASH.lueA > delaiInfos()) chargerInfos(true).catch(() => {}); }, 5000);
}

/** Bandeau « Flash info » pendant un flash (titre en cours) : sous le bouton musique, sans masquer la page ; sur
 *  l'écran de la tour, en grand, lisible de loin. Texte échappé. */
function texteFlash() {
  if (FLASH.phase === "titre" && FLASH.titres[FLASH.i]) return esc(FLASH.titres[FLASH.i]);
  if (FLASH.phase === "annonce") return "Les titres du jour";
  return "Dans un instant…";
}
function ligneFlash(classe) {
  if (!FLASH.phase) return "";
  const n = FLASH.titres.length;
  return `<div class="${classe}" data-cle="${classe}" role="status" aria-live="polite">
    <span class="fb-marque">${ic("newspaper")}Flash info${FLASH.phase === "titre" && n > 1 ? ` <em>${FLASH.i + 1}/${n}</em>` : ""}</span>
    <p class="fb-texte">${texteFlash()}</p>${S.affichage ? "" : `<button type="button" class="btn rond discret fb-stop" data-action="flash-stop" aria-label="Arrêter la lecture">${ic("x")}</button>`}</div>`;
}

// ============================================================================================ interface
// 1.0.45 : ce que montre l'interface. Sur « l'écran de la tour » (téléphone/PC qui pilote), c'est l'état du démon et
// le RAPPORT de l'écran ; sinon, le moteur de cet appareil (comme en 1.0.42).
function vue() {
  if (!piloteTour()) return { allumee: etat.allumee, volume: etat.volume, numero: etat.numero, phase: phase(), tour: false };
  const t = tour || { allumee: false, volume: 30, numero: null, joue: false, rapport_il_y_a_s: null };
  const repond = t.rapport_il_y_a_s != null && t.rapport_il_y_a_s <= MUET_APRES_S;
  const ph = !t.allumee ? "eteinte" : repond && t.joue ? "lecture" : "attente";
  return { allumee: t.allumee, volume: t.volume, numero: repond ? t.numero : null, phase: ph, tour: true, repond, recu: Boolean(tour) };
}
const commandesActives = () => (piloteTour() ? !enCadre : prisEnCharge);
const titreEnCours = (v = vue()) => (v.numero == null ? "Musique chill" : NOMS[v.numero]);
function sousTitre(v = vue()) {
  const ph = v.phase;
  if (v.tour) {
    if (!v.recu) return "Écran de la tour : en attente de son état";
    if (ph === "eteinte") return "Éteinte sur l'écran de la tour";
    if (!v.repond) return "L'écran de la tour ne répond pas";
    if (ph === "attente") return "L'écran de la tour attend un appui";
    return `Écran de la tour · ${v.numero + 1}/${NB_MORCEAUX}`;
  }
  if (!prisEnCharge) return "Ce navigateur ne sait pas jouer de son.";
  if (ph === "attente") return "En attente d'un appui pour démarrer";
  if (ph === "eteinte") return v.numero == null ? `${NB_MORCEAUX} morceaux, chacun son tour` : "En pause";
  return `Morceau ${v.numero + 1} sur ${NB_MORCEAUX}`;
}
const iconeVolume = (v) => (v === 0 ? "volume-x" : v < 45 ? "volume-1" : "volume-2");

function glissiereVolume(v = vue()) {
  return `<div class="glissiere musique-volume">${ic(iconeVolume(v.volume), "pale")}
    <input type="range" min="0" max="100" step="1" value="${v.volume}" data-musique-volume style="--p:${v.volume}%" aria-label="Volume de la musique${v.tour ? " de la tour" : ""}">
    <b>${v.volume} %</b></div>`;
}
function boutonsLecture(grand, v = vue()) {
  const joue = v.allumee;
  const off = commandesActives() ? "" : " disabled";
  return `<button type="button" class="btn rond plein musique-lecture${grand ? " grand" : ""}" data-action="musique-lecture" data-musique-commande aria-label="${joue ? "Pause" : "Lecture"}"${off}>${ic(joue ? "pause" : "play")}</button>
    <button type="button" class="btn rond musique-suivant" data-action="musique-suivant" data-musique-commande aria-label="Morceau suivant"${off}>${ic("skip-forward")}</button>`;
}
/** « Jouer sur : Cet appareil | L'écran de la tour » (téléphone / PC seulement : l'écran de la tour, lui, EST la tour). */
function choixCible() {
  if (roleEcran()) return "";
  return `<div class="segments musique-cible" role="radiogroup" aria-label="Jouer sur">
    ${[["appareil", "Cet appareil", "smartphone"], ["tour", "L'écran de la tour", "monitor"]].map(([c, nom, icone]) => `<button type="button" role="radio"
      aria-checked="${cible === c}" class="${cible === c ? "actif" : ""}" data-action="musique-cible" data-c="${c}" data-musique-commande>${ic(icone)}<span>${nom}</span></button>`).join("")}
  </div>`;
}

/** Petit bouton haut-parleur (en-tête des pages, ou barre de signature de l'écran de la tour). */
export function boutonMusique(lieu = "entete") {
  if (!visible()) return "";
  const ph = vue().phase;
  const icone = FLASH.phase ? "newspaper" : ph === "attente" ? "touche" : "music";     // 1.0.49 : flash en cours
  return `<button type="button" class="btn musique-bouton ${lieu} ${ph}${etat.ouvert ? " ouvert" : ""}" data-action="musique-panneau" data-musique data-cle="musique-bouton"
    aria-label="Musique : ${ph === "lecture" ? "en lecture" : ph === "attente" ? "en attente d'un appui" : "éteinte"}" aria-expanded="${etat.ouvert}">${ic(icone)}${ph === "lecture" ? '<i class="musique-ondes" aria-hidden="true"><em></em><em></em><em></em></i>' : ""}</button>`;
}

/** Mini-panneau flottant (lecture/pause, suivant, volume). Rendu par la coque, hors des dialogues. */
export function panneauMusique() {
  if (!visible()) return "";
  // 1.0.49 : pendant un flash, panneau fermé -> un bandeau discret ; panneau ouvert -> la ligne est dans le panneau
  if (!etat.ouvert) return FLASH.phase && !piloteTour() ? ligneFlash("flash-bandeau") : "";
  const v = vue();
  const ph = v.phase;
  return `<div class="musique-panneau ${ph}${v.tour ? " pilote" : ""}" data-cle="musique-panneau" data-musique role="dialog" aria-label="Musique de fond">
    <div class="mp-tete"><span class="mp-disque">${ic(v.tour ? "monitor" : "disc-3", ph === "lecture" && !v.tour ? "tourne-lent" : "")}</span>
      <div class="mp-titres"><b>${esc(titreEnCours())}</b><small>${esc(sousTitre())}</small></div>
      <button type="button" class="btn rond discret" data-action="musique-fermer" aria-label="Fermer">${ic("x")}</button></div>
    ${roleEcran() ? "" : `<div class="mp-cible"><small>Jouer sur</small>${choixCible()}</div>`}
    ${piloteTour() ? "" : ligneFlash("mp-flash")}
    <div class="mp-commandes">${boutonsLecture(true, v)}</div>
    ${glissiereVolume(v)}
    ${roleEcran() ? `<p class="mp-note">${ic("smartphone")}Musique de la tour : pilotable depuis ton téléphone.</p>` : ""}
  </div>`;
}

/** Réglages > Musique. */
export function reglagesMusique() {
  const v = vue();
  const ph = v.phase;
  if (!visible()) {
    return `<p class="bandeau warn">${ic("triangle-alert")}${enCadre ? "La musique ne se règle pas depuis l'aperçu." : "Ce navigateur ne sait pas jouer de son (Web Audio absent)."}</p>${choixCible()}`;
  }
  const etatTexte = v.tour
    ? (ph === "eteinte" ? "Éteinte sur l'écran de la tour." : !v.repond ? "Allumée, mais l'écran de la tour ne répond pas (est-il allumé, la page ouverte ?)."
      : ph === "attente" ? "Allumée : l'écran de la tour attend un premier appui pour jouer du son." : "En lecture sur l'écran de la tour.")
    : ph === "attente" ? "Allumée : le navigateur attend un premier appui sur la page pour jouer du son." : ph === "lecture" ? "En lecture." : "Éteinte.";
  const note = roleEcran()
    ? "Ici, c'est l'écran de la tour : sa musique se pilote aussi depuis ton téléphone ou ton PC (Réglages › Musique › Jouer sur : l'écran de la tour)."
    : v.tour ? "Ce téléphone (ou ce PC) ne joue rien : il envoie tes choix à l'écran de la tour, qui joue la musique."
      : "Réglage propre à cet appareil (ce navigateur).";
  return `
    <p class="panneau-intro">Une petite musique douce en fond, composée par l'interface elle-même : ${NB_MORCEAUX} morceaux qui tournent chacun leur tour.</p>
    ${roleEcran() ? "" : `<div class="carte bloc"><span class="reglage-nom">${ic("speaker")} Jouer sur</span>${choixCible()}</div>`}
    <div class="carte bloc">
      <label class="reglage en-ligne"><span class="reglage-nom">${ic("music")} Musique de fond</span>${interrupteurMusique(v)}
        <small>${etatTexte}</small></label>
    </div>
    <div class="carte bloc musique-carte">
      <div class="mp-tete"><span class="mp-disque">${ic(v.tour ? "monitor" : "disc-3", ph === "lecture" && !v.tour ? "tourne-lent" : "")}</span>
        <div class="mp-titres"><b>${esc(titreEnCours())}</b><small>${esc(sousTitre())}</small></div>
        <div class="mp-commandes">${boutonsLecture(false, v)}</div></div>
      ${glissiereVolume(v)}
    </div>
    ${blocListes(v)}
    ${blocFlash(v)}
    ${blocAuto()}
    <h2 class="rubrique">Les morceaux</h2>
    <div class="musique-liste">${NOMS.map((nom, i) => `<button type="button" class="musique-morceau${i === v.numero ? " actif" : ""}" data-action="musique-choisir" data-i="${i}" data-musique-commande>
      <em>${String(i + 1).padStart(2, "0")}</em><span>${esc(nom)}</span>${i === v.numero && ph === "lecture" ? ic("volume-2") : ""}</button>`).join("")}</div>
    <p class="panneau-note">${note} Rien n'est téléchargé : chaque morceau est composé et joué sur place.
      Sur la tour, le son sort par la sortie choisie dans Réglages › Général › Son.</p>`;
}
/** 1.0.74 : la playlist suivie là où la musique joue. */
function blocListes(v) {
  const l = v.tour || roleEcran() ? courante(tour || {}) : courante(null);
  return blocPlaylists(l?.cle || null, l?.plage || null, !commandesActives());
}
// 1.0.63 : Réglages › Musique › réglages automatiques de la musique de la tour (ydz/musique.py, « regler_auto »)
function blocAuto() {
  const a = S.etat?.musique?.auto;
  if (!a || typeof a !== "object") return "";
  const nv = Number.isInteger(a.nuit_volume) ? Math.max(5, Math.min(100, a.nuit_volume)) : 30;
  return `<h2 class="rubrique">Automatique (musique de la tour)</h2>
    <div class="carte bloc musique-auto" data-cle="musique-auto">
      <label class="reglage en-ligne"><span class="reglage-nom">${ic("moon")} Volume plus bas la nuit</span>${interrupteur("musique-auto-nuit", a.nuit_actif === true, {}, "Volume plus bas la nuit")}
        <small>Pendant la nuit de l'écran (ou le mode Nuit), le volume descend tout seul s'il est plus fort, puis revient au matin — sauf si tu l'as changé à la main entre-temps.${a.nuit_baisse === true ? ` En ce moment : baissé${Number.isInteger(a.volume_avant) ? ` (il reviendra à ${a.volume_avant} %)` : ""}.` : ""}</small></label>
      ${a.nuit_actif === true ? pas("musique-auto-volume", nv, 5, 100, "Volume de nuit", "%") : ""}
      <label class="reglage en-ligne"><span class="reglage-nom">${ic("octagon-alert")} Pause sur alerte critique</span>${interrupteur("musique-auto-pause", a.pause_critique === true, {}, "Pause sur alerte critique")}
        <small>Une alerte critique (surchauffe, tour en alerte…) met la musique en pause. Elle ne reprend que si tu la relances.</small></label>
      ${Number.isInteger(S.etat?.musique?.pause_alerte) && !S.etat.musique.allumee ? `<p class="note-fine">${ic("pause")}Musique mise en pause par une alerte critique à ${esc(heureTexte(S.etat.musique.pause_alerte))}.</p>` : ""}
    </div>`;
}
function envoyerAuto(corps) {
  return agir("/api/musique", { action: "regler_auto", ...corps }).then((r) => { if (S.etat && r) S.etat.musique = r; recevoirTour(r); rendre(); return r; });
}

// 1.0.49 : Réglages › Musique › Flash info
const heureTexte = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
function etatRecuperation(inf) {
  if (!inf.actif) return "";
  const derniere = inf.maj ? ` (dernière réussite à ${heureTexte(inf.maj)})` : "";
  if (inf.en_cours) return `<p class="flash-etat">${ic("loader-circle", "tourne")}Récupération des titres en cours…</p>`;
  if (inf.etat === "ok") return `<p class="flash-etat ok">${ic("circle-check")}Dernière récupération : réussie à ${heureTexte(inf.maj)} · ${inf.titres.length} titre${inf.titres.length > 1 ? "s" : ""}</p>`;
  if (inf.etat === "echec") return `<p class="flash-etat echec">${ic("triangle-alert")}Dernière récupération : échec — ${esc(inf.erreur || "erreur")}${derniere}. Essaie une autre source.</p>`;
  return `<p class="flash-etat">${ic("clock")}Dernière récupération : pas encore (elle se fait quand la musique joue).</p>`;
}
function etatVoix(inf) {
  const ici = !VOIX.cherchee ? "Recherche d'une voix française sur cet appareil…"
    : aUneVoix() ? "Cet appareil a une voix française." : "Cet appareil n'a pas de voix : les titres s'affichent.";
  const tour = inf?.voix_ecran == null ? "L'écran de la tour : voix inconnue (il le dira en jouant)."
    : inf.voix_ecran ? "L'écran de la tour : voix française." : "L'écran de la tour : pas de voix (titres affichés).";
  if (roleEcran()) return `<p class="flash-voix">${ic("mic")}${esc(ici)}</p>`;
  return `<p class="flash-voix">${ic("mic")}${esc(piloteTour() ? tour : ici)}</p>${piloteTour() ? "" : `<p class="flash-voix discret">${ic("monitor")}${esc(tour)}</p>`}`;
}
/** 1.0.74 : la voix et le débit de cet appareil, et ce qu'on entendra vraiment. */
function blocVoix(inf) {
  const voix = aUneVoix(), muet = VOIX.cherchee && !voix;
  return `${etatVoix(inf)}${muet ? `<p class="bandeau warn">${ic("volume-x")}${roleEcran() ? "Cet écran n'a pas de voix française installée : pendant un flash, les titres s'affichent en grand, sans être lus." : "Ce navigateur ne propose aucune voix française : pendant un flash, les titres s'affichent, sans être lus."}</p>` : ""}
    ${voix ? `<div class="flash-ligne"><span class="reglage-nom">Voix de cet appareil</span>${btn("flash-voix", esc(VOIX.voix.name || "Voix française"), { icone: "mic" })}</div>
    <div class="flash-ligne"><span class="reglage-nom">Débit</span><div class="segments" role="radiogroup" aria-label="Débit de la voix">${DEBITS.map(([d, nom]) => `<button type="button" role="radio" aria-checked="${d === reglageVoix.debit}" class="${d === reglageVoix.debit ? "actif" : ""}" data-action="flash-debit" data-v="${d}"><span>${nom}</span></button>`).join("")}</div></div>` : ""}
    <p class="flash-voix discret">${ic("info")}<span>La voix est celle du navigateur : les iPhone, les Android et les PC en ont une ; l'écran de la tour n'en a une que si une voix est installée sur le Pi.</span></p>`;
}
function pas(action, valeur, lo, hi, libelle, unite) {
  return `<div class="flash-ligne"><span class="reglage-nom">${libelle}</span>
    <div class="flash-pas"><button type="button" class="btn rond" data-action="${action}" data-d="-1" aria-label="Moins"${valeur <= lo ? " disabled" : ""}>${ic("minus")}</button>
    <b>${valeur}<small> ${unite}</small></b>
    <button type="button" class="btn rond" data-action="${action}" data-d="1" aria-label="Plus"${valeur >= hi ? " disabled" : ""}>${ic("plus")}</button></div></div>`;
}
function blocFlash() {
  const inf = FLASH.infos;
  const entete = `<h2 class="rubrique">Flash info</h2>`;
  if (!inf) {
    return `${entete}<div class="carte bloc flash-carte"><p class="texte">${session.demo || session.auth?.connecte || session.auth?.local || roleEcran()
      ? "Lecture des réglages du flash info…" : "Déverrouille l'appareil (code PIN) pour régler le flash info."}</p></div>`;
  }
  const off = commandesActives() ? "" : " disabled";
  return `${entete}<div class="carte bloc flash-carte">
    <label class="reglage en-ligne"><span class="reglage-nom">${ic("newspaper")} Flash info</span>
      <button type="button" class="inter${inf.actif ? " actif" : ""}" role="switch" aria-checked="${inf.actif}" data-action="flash-actif" data-musique-commande aria-label="Flash info"><i></i></button>
      <small>La tour ira chercher les titres du jour sur le site choisi, puis une voix les lit : entre deux morceaux, à heure fixe ou quand tu le demandes.</small></label>
    ${inf.actif ? `
    <div class="flash-ligne flash-source"><span class="reglage-nom">Source</span>
      <div class="segments" role="radiogroup" aria-label="Source des titres">${inf.sources.map((x) => `<button type="button" role="radio" aria-checked="${x.cle === inf.source}"
        class="${x.cle === inf.source ? "actif" : ""}" data-action="flash-source" data-s="${esc(x.cle)}"><span>${esc(x.nom)}</span></button>`).join("")}</div></div>
    <label class="reglage en-ligne"><span class="reglage-nom">${ic("music")} Entre deux morceaux</span>${interrupteur("flash-entre", inf.entre, {}, "Entre deux morceaux")}
      <small>Pendant que la musique joue, là où elle joue.</small></label>
    ${inf.entre ? pas("flash-tous", inf.tous_les, 2, 10, "Un flash tous les", "morceaux") : ""}
    <div class="flash-fixe">${[["matin", "Chaque matin", "sunrise"], ["soir", "Chaque soir", "sunset"]].map(([q, nom, i]) => `<div class="reglage en-ligne" data-cle="ff-${q}"><span class="reglage-nom">${ic(i)} ${nom}</span>
      <span class="flash-fixe-choix"><input class="champ" type="time" value="${inf.fixe[q].heure}" data-fin="flash-fixe-heure" data-q="${q}" aria-label="${nom}, heure">${interrupteur("flash-fixe", inf.fixe[q].actif, { q }, nom)}</span>${notesFixe(inf.fixe[q])}</div>`).join("")}
      <small>À cette heure, l'écran de la tour lit les titres, même sans musique (il ne la lance pas). Jamais pendant sa nuit, en mode Nuit, Absent, Cinéma, Vacances ou Invités. Un téléphone fermé ne lit rien.</small></div>
    ${pas("flash-nombre", inf.nombre, 1, 5, "Titres par flash", inf.nombre > 1 ? "titres" : "titre")}
    <div class="flash-ligne flash-recup">${etatRecuperation(inf)}
      <button type="button" class="btn discret" data-action="flash-actualiser">${ic("refresh-cw")}<span>Actualiser</span></button></div>
    ${blocVoix(inf)}
    <div class="actions"><button type="button" class="btn plein" data-action="flash-maintenant" data-musique-commande${off || (inf.titres.length ? "" : " disabled")}>${ic("play")}<span>Écouter un flash maintenant</span></button>
      ${btn("flash-lire", "Lire les titres, sans musique", { icone: "newspaper" })}</div>
    <p class="note-fine">${ic("signal")}<span>Données : un flux pèse de 20 à 200 Ko (512 Ko au plus). La tour en lit un par demi-heure au plus pendant la musique ; les deux flashs à heure fixe en ajoutent au plus deux par jour.</span></p>
    ${inf.titres.length ? "" : `<p class="panneau-note">Aucun titre pour l'instant : ils arrivent quand la musique joue (ou avec « Actualiser »).</p>`}` : ""}
  </div>`;
}
function envoyerInfos(corps) {
  return agir("/api/infos", corps).then((r) => {
    recevoirInfos(r);
    if (r?.en_cours || r?.lance) setTimeout(() => chargerInfos().catch(() => {}), 2500);
    rendre();
    return r;
  }, (e) => {
    if (e?.code !== "annule") toast(e?.message || "La tour n'a pas pris le réglage.", "erreur");
    rendre();
  });
}

function interrupteurMusique(v = vue()) {
  const actif = v.allumee;
  return `<button type="button" class="inter${actif ? " actif" : ""}" role="switch" aria-checked="${actif}" data-action="musique-lecture" data-musique-commande aria-label="Musique de fond"${commandesActives() ? "" : " disabled"}><i></i></button>`;
}

export const actionsMusique = {
  // 1.0.63 : réglages automatiques (musique de la tour)
  "musique-auto-nuit"() { return envoyerAuto({ nuit_actif: !(S.etat?.musique?.auto?.nuit_actif === true) }); },
  "musique-auto-pause"() { return envoyerAuto({ pause_critique: !(S.etat?.musique?.auto?.pause_critique === true) }); },
  "musique-auto-volume"({ d }) {
    const v = (S.etat?.musique?.auto?.nuit_volume ?? 30) + (d === "1" ? 5 : -5);
    return v >= 5 && v <= 100 ? envoyerAuto({ nuit_volume: v }) : undefined;
  },
  // 1.0.49 : flash info
  "flash-actif"() {
    if (!FLASH.infos) return undefined;
    amorcerVoix();                                    // ce geste débloque la voix (Safari)
    const actif = !FLASH.infos.actif;
    if (!actif) arreterFlash();
    return envoyerInfos({ action: "regler", actif }).then(() => { if (actif) chargerInfos().catch(() => {}); });
  },
  "flash-source"({ s }) {
    if (!FLASH.infos?.sources.some((x) => x.cle === s) || s === FLASH.infos.source) return undefined;
    return envoyerInfos({ action: "regler", source: s }).then(() => chargerInfos().catch(() => {}));
  },
  "flash-tous"({ d }) {
    const n = (FLASH.infos?.tous_les ?? 3) + (d === "1" ? 1 : -1);
    return n >= 2 && n <= 10 ? envoyerInfos({ action: "regler", tous_les: n }) : undefined;
  },
  "flash-nombre"({ d }) {
    const n = (FLASH.infos?.nombre ?? 3) + (d === "1" ? 1 : -1);
    return n >= 1 && n <= 5 ? envoyerInfos({ action: "regler", nombre: n }) : undefined;
  },
  // 1.0.74 : playlists, flash à la demande et à heure fixe, voix de cet appareil
  ...actionsPlaylists,
  "pl-jouer"({ id }) { return jouerPlaylist(id || null); },
  "flash-lire"() { return lireLesTitres(); },
  "flash-stop"() { arreterFlash(); if (etat.allumee && moteur && !moteur.morceau) moteur.demarrer(file.prochain()); },
  "flash-entre"() { return envoyerInfos({ action: "regler", entre: !(FLASH.infos?.entre) }); },
  "flash-fixe"({ q }) { return FIXES[q] ? envoyerInfos({ action: "regler", fixe: { [q]: { actif: !FLASH.infos?.fixe[q].actif } } }) : undefined; },
  "flash-fixe-heure"({ q, valeur }) { return FIXES[q] && /^([01]\d|2[0-3]):[0-5]\d$/.test(valeur || "") ? envoyerInfos({ action: "regler", fixe: { [q]: { heure: valeur } } }) : undefined; },
  "flash-debit"({ v }) { const d = Number(v); if (DEBITS.some(([x]) => x === d)) garderVoix({ debit: d }); },
  async "flash-voix"() {
    const uri = await choisir({ titre: "Quelle voix ?", valeur: VOIX.voix?.voiceURI, options: VOIX.toutes.map((x) => ({ valeur: x.voiceURI, nom: String(x.name || "Voix").slice(0, 80), aide: `${x.lang}${x.localService ? "" : " · passe par Internet"}` })) });
    if (typeof uri === "string") garderVoix({ uri });
  },
  "flash-actualiser"() {
    return envoyerInfos({ action: "actualiser" }).then((r) => {
      if (r && !r.lance && r.attente_s > 0) toast(`Patiente encore ${r.attente_s} s avant d'actualiser.`);
      else if (r && !r.actif) toast("Active d'abord le flash info.");
    });
  },
  "flash-maintenant"() {
    if (piloteTour()) return envoyer({ action: "flash" });           // l'écran de la tour le joue
    const t = aLire(FLASH.infos, true);
    if (!t.length) { toast("Aucun titre pour l'instant."); return undefined; }
    if (!flashMaintenant(t)) toast("Ce navigateur ne sait pas jouer de son.", "erreur");
    else chargerInfos(true).catch(() => {});
    return undefined;
  },
  "musique-panneau"() { etat.ouvert = !etat.ouvert; },
  "musique-fermer"() { etat.ouvert = false; },
  // 1.0.45 : choix de l'appareil qui joue. Passer sur « l'écran de la tour » coupe le son de CET appareil.
  "musique-cible"({ c }) {
    if (c !== "appareil" && c !== "tour") return;
    if (c !== cible) arreterFlash();                 // 1.0.49 : le flash de cet appareil s'arrête net
    cible = c;
    try { localStorage.setItem(CLE_CIBLE, c); } catch { /* choix non mémorisé */ }
    if (c === "tour" && etat.allumee) pause();
    if (c === "tour" && !tour) lire("/api/musique").then((x) => { recevoirTour(x); rendre(); }).catch(() => {});
  },
  // allumée et en lecture -> pause ; éteinte, ou allumée mais en attente d'un geste -> lecture (ce clic EST le geste)
  "musique-lecture"() {
    if (piloteTour()) return envoyer({ action: "regler", allumee: !(tour?.allumee) });
    if (roleEcran()) {
      // écran de la tour : le son répond tout de suite (ce clic est le geste), le démon garde la référence
      if (etat.allumee && enMarche()) { pause(); return envoyer({ action: "regler", allumee: false }); }
      demarrer();
      return envoyer({ action: "regler", allumee: true });
    }
    if (etat.allumee && enMarche()) pause();
    else { demarrer(); if (FLASH.infos?.actif) chargerInfos(true).catch(() => {}); }   // 1.0.49 : on écoute
    return undefined;
  },
  "musique-suivant"() {
    if (piloteTour() || roleEcran()) {
      if (roleEcran() && ctx && !enMarche()) ctx.resume().catch(() => {});    // profite du geste pour débloquer le son
      return envoyer({ action: "suivant" });                                  // exécuté à réception (une seule fois)
    }
    suivant();
    return undefined;
  },
  "musique-choisir"({ i }) {
    const n = Number(i);
    if (!(Number.isInteger(n) && n >= 0 && n < NB_MORCEAUX)) return undefined;
    if (piloteTour() || roleEcran()) {
      if (roleEcran() && ctx && !enMarche()) ctx.resume().catch(() => {});
      return envoyer({ action: "choisir", morceau: n });
    }
    demarrer(n);
    return undefined;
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
    cible, role: roleEcran() ? "ecran" : piloteTour() ? "pilote" : "appareil", tour, vue: vue(), memoireSeq, executees,
    // 1.0.49 : flash info
    flash: { phase: FLASH.phase, titres: FLASH.titres.slice(), i: FLASH.i, compte: FLASH.compte, joues: FLASH.joues, sansVoix: FLASH.sansVoix,
      journal: FLASH.journal.slice(), infos: FLASH.infos, lus: lus.slice(), voix: VOIX.voix ? VOIX.voix.name : null, cherchee: VOIX.cherchee,
      enPiste: Boolean(moteur?.morceau), attentes: FLASH.attentes.size },
  }),
  /** 1.0.49 : le morceau en cours finit dans `s` secondes (pour ne pas attendre trois minutes). */
  abreger(s = 2.5) { moteur?.abreger(s); },
  chargerInfos: (ecoute) => chargerInfos(ecoute),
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

// Régression 1.0.45 — musique de la tour : le téléphone choisit, l'écran de la tour joue (Playwright + Chromium).
//
//   node securite/regression/1.0.45-musique-tour.cjs [dossier des captures]
//
// L'essai copie src/ dans un dossier temporaire, y lance « ydzd --sim --sim-port 8797 », puis l'arrête à la fin.
// Deux appareils dans le même navigateur (lancé comme le kiosque : --autoplay-policy=no-user-gesture-required) :
//   - « l'écran de la tour » : il passe par le VRAI chemin du kiosque (POST /api/ecran/billet puis /?billet=…),
//     reçoit le cookie de l'écran, et le démon le reconnaît (/api/auth -> ecran) ;
//   - « le téléphone » (390 px) : en simulation 127.0.0.1 vaut « local », mais il n'a PAS la preuve de l'écran.
// Vérifie : le téléphone choisit « L'écran de la tour » et lance la lecture -> l'écran joue sans aucun geste (contexte
// audio en marche, du signal sort) et le téléphone ne crée AUCUN contexte audio ; volume, « suivant », pause pilotés
// depuis le téléphone ; rechargement de l'écran -> la musique reprend seule sans rejouer l'ancienne commande ; le
// téléphone affiche le morceau rapporté ; « Cet appareil » se comporte comme en 1.0.42 ; aucune erreur console ;
// 390 px sans débordement, cibles ≥ 44 px. Trois captures dans le dossier donné.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const PORT = 8797;
const B = `http://127.0.0.1:${PORT}`;
const SRC = path.resolve(__dirname, '../../src');
const QA = path.resolve(process.argv[2] || path.join(os.tmpdir(), 'ydz-musique-tour'));
fs.mkdirSync(QA, { recursive: true });
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
async function attendre(fn, ms = 8000, pas = 250) {
  const fin = Date.now() + ms;
  let v;
  while (Date.now() < fin) { v = await fn(); if (v) return v; await pause(pas); }
  return v;
}

// Comme 1.0.42 : compte les contextes audio créés, et pose un analyseur sur ce qui sort.
function espion() {
  window.__contextes = 0; window.__analyseurs = [];
  const AC = window.AudioContext;
  if (AC) window.AudioContext = class extends AC { constructor(...a) { super(...a); window.__contextes++; } };
  const connecter = AudioNode.prototype.connect;
  AudioNode.prototype.connect = function (dest, ...r) {
    const res = connecter.call(this, dest, ...r);
    if (dest instanceof AudioDestinationNode && !(this.context instanceof OfflineAudioContext)) {
      const an = this.context.createAnalyser(); an.fftSize = 2048; connecter.call(this, an); window.__analyseurs.push(an);
    }
    return res;
  };
  try { localStorage.setItem('ydz_assistant', 'fait'); } catch {}
}
const signal = (p) => p.evaluate(() => {
  const an = window.__analyseurs[window.__analyseurs.length - 1]; if (!an) return 0;
  const d = new Float32Array(an.fftSize); an.getFloatTimeDomainData(d);
  return Math.sqrt(d.reduce((s, x) => s + x * x, 0) / d.length);
});
const banc = (p) => p.evaluate(async () => (await import('/js/musique.js'))._banc.etat());
const contextes = (p) => p.evaluate(() => window.__contextes);
// Glissière de volume réglée comme au doigt : valeur, puis « input » et « change »
const volume = (p, v) => p.evaluate((x) => {
  const el = document.querySelector('.musique-panneau input[data-musique-volume]');
  el.value = String(x); el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true }));
}, v);

(async () => {
  let occupe = false;
  try { occupe = (await fetch(B + '/api/ping', { signal: AbortSignal.timeout(1500) })).ok; } catch { occupe = false; }
  if (occupe) { console.log(`ÉCHEC le port ${PORT} est déjà occupé : arrête l'ancien service avant l'essai`); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-musique-tour-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  const service = spawn('python3', [path.join(tmp, 'src/bin/ydzd'), '--sim', '--sim-port', String(PORT)], { stdio: 'ignore' });
  let fini = false;
  service.on('exit', () => { fini = true; });
  let pret = false;
  for (let i = 0; i < 60 && !pret && !fini; i++) { await pause(500); try { pret = (await fetch(B + '/api/ping')).ok; } catch { /* pas encore */ } }
  if (!pret || fini) { console.log('ÉCHEC le service simulé ne répond pas'); service.kill(); process.exit(1); }

  const b = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });   // comme le kiosque
  const erreurs = [];
  const suivre = (p, nom) => {
    p.on('pageerror', (x) => erreurs.push(`${nom} PAGEERROR ${x.message}`));
    p.on('console', (m) => { if (m.type() === 'error' || (m.type() === 'warning' && /AudioContext|autoplay/i.test(m.text()))) erreurs.push(`${nom} ${m.type()} ${m.text()}`); });
  };
  try {
    // veille de nuit de l'écran coupée (comme 1.0.40-bout-en-bout) : l'essai peut tourner la nuit
    await fetch(B + '/api/affichage', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ nuit_actif: false }) });
    // --- l'écran de la tour : billet du kiosque -> cookie de l'écran
    const ce =await b.newContext({ viewport: { width: 1280, height: 720 } });
    await ce.addInitScript(espion);
    const ecran = await ce.newPage(); suivre(ecran, 'écran');
    const billet = (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).json()).billet;
    await ecran.goto(`${B}/?billet=${encodeURIComponent(billet)}&affichage=1`);
    await ecran.waitForTimeout(2500);
    const authEcran = await ecran.evaluate(async () => (await (await fetch('/api/auth', { cache: 'no-store' })).json()));
    const be0 = await banc(ecran);
    verifier('T1', authEcran.ecran === true && be0.role === 'ecran' && be0.phase === 'eteinte' && (await contextes(ecran)) === 0,
      'l\'écran de la tour est reconnu par le démon (cookie du kiosque) ; musique éteinte, aucun contexte audio', JSON.stringify({ ecran: authEcran.ecran, role: be0.role }));

    // --- le téléphone (390 px)
    const ct = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    await ct.addInitScript(espion);
    const tel = await ct.newPage(); suivre(tel, 'téléphone');
    await tel.goto(B + '/'); await tel.waitForTimeout(2000);
    const authTel = await tel.evaluate(async () => (await (await fetch('/api/auth', { cache: 'no-store' })).json()));
    const bt0 = await banc(tel);
    verifier('T2', authTel.ecran === false && authTel.local === true && bt0.role === 'appareil' && bt0.cible === 'appareil',
      'le téléphone n\'est jamais l\'écran (même « local » en simulation) ; par défaut il joue sur « Cet appareil »', JSON.stringify({ ecran: authTel.ecran, cible: bt0.cible }));

    // ouvre le mini-panneau, choisit « L'écran de la tour »
    await tel.click('.musique-bouton');
    await tel.waitForSelector('.musique-panneau .musique-cible');
    await tel.click('.musique-panneau [data-action="musique-cible"][data-c="tour"]');
    await tel.waitForTimeout(500);
    const bt1 = await banc(tel);
    verifier('T3', bt1.cible === 'tour' && bt1.role === 'pilote' && (await tel.evaluate(() => localStorage.getItem('ydz_musique_cible'))) === 'tour',
      '« Jouer sur : L\'écran de la tour » choisi et mémorisé sur le téléphone');

    // lecture depuis le téléphone -> l'écran démarre SANS geste
    await tel.click('.musique-panneau .musique-lecture');
    const enMarche = await attendre(async () => (await banc(ecran)).contexte === 'running', 8000);
    await ecran.waitForTimeout(1500);
    const sig = await signal(ecran);
    verifier('T4', enMarche && sig > 0.002, 'l\'écran de la tour joue tout seul (contexte en marche, du signal sort), sans aucun appui', `signal ${sig.toFixed(4)}`);
    verifier('T5', (await contextes(tel)) === 0 && (await banc(tel)).contexte === null, 'le téléphone n\'a créé AUCUN contexte audio (aucun son ne sort de lui)');

    const rapport = await attendre(async () => { const v = (await banc(tel)).vue; return v.phase === 'lecture' && v.numero != null ? v : null; }, 8000);
    const numEcran = (await banc(ecran)).numero;
    const texteTel = await tel.textContent('.musique-panneau');
    verifier('T6', rapport && rapport.numero === numEcran && /Écran de la tour · \d+\/30/.test(texteTel),
      'le téléphone affiche le morceau que l\'écran rapporte', `${rapport && rapport.numero} / écran ${numEcran}`);
    await tel.screenshot({ path: path.join(QA, 'telephone-mini-panneau.png') });

    // volume
    await volume(tel, 70);
    const vol = await attendre(async () => (await banc(ecran)).volume === 70, 6000);
    verifier('T7', vol, 'volume réglé depuis le téléphone : appliqué sur l\'écran', (await banc(ecran)).volume);

    // suivant
    const avant = await banc(ecran);
    await tel.click('.musique-panneau .musique-suivant');
    const change = await attendre(async () => { const e = await banc(ecran); return e.executees === avant.executees + 1 && e.morceau && e.morceau.numero !== avant.morceau.numero ? e : null; }, 6000);
    await ecran.waitForTimeout(2500);
    const apres = await banc(ecran);
    verifier('T8', change && apres.executees === avant.executees + 1, '« suivant » depuis le téléphone : exécuté une seule fois par l\'écran',
      `${avant.morceau && avant.morceau.numero} -> ${apres.morceau && apres.morceau.numero}, exécutées ${apres.executees}`);

    // pause
    await tel.click('.musique-panneau .musique-lecture');
    const enPause = await attendre(async () => { const e = await banc(ecran); return e.phase === 'eteinte' && e.contexte === 'suspended'; }, 6000);
    verifier('T9', enPause, 'pause depuis le téléphone : l\'écran se tait (contexte suspendu)');

    // relance, puis rechargement de l'écran (comme la veille-version) : la musique reprend seule, sans vieille commande
    await tel.click('.musique-panneau .musique-lecture');
    await attendre(async () => (await banc(ecran)).contexte === 'running', 6000);
    const seqAvant = (await banc(ecran)).memoireSeq;
    await ecran.reload(); await ecran.waitForTimeout(500);
    const reprise = await attendre(async () => (await banc(ecran)).contexte === 'running', 8000);
    await ecran.waitForTimeout(2500);
    const br = await banc(ecran);
    verifier('T10', reprise && (await signal(ecran)) > 0.002 && br.executees === 0 && br.memoireSeq.seq === seqAvant.seq,
      'écran rechargé : la musique reprend seule et l\'ancienne commande n\'est PAS rejouée', `exécutées ${br.executees}, seq ${br.memoireSeq.seq}`);
    const suivi = await attendre(async () => { const v = (await banc(tel)).vue; return v.numero === br.numero && v.phase === 'lecture'; }, 8000);
    verifier('T11', suivi, 'après le rechargement, le téléphone affiche le morceau rapporté par l\'écran', `${(await banc(tel)).vue.numero} / ${br.numero}`);

    // 390 px : pas de débordement, cibles tactiles >= 44 px
    const mesure = await tel.evaluate(() => {
      const cibles = [...document.querySelectorAll('.musique-panneau button, .musique-panneau input')].map((el) => el.getBoundingClientRect());
      const p = document.querySelector('.musique-panneau').getBoundingClientRect();
      return { large: document.documentElement.scrollWidth, panneau: [p.left, p.right], min: Math.min(...cibles.filter((r) => r.width > 0).map((r) => Math.min(r.height, r.width > 100 ? 99 : r.width))) };
    });
    const minBoutons = await tel.evaluate(() => Math.min(...[...document.querySelectorAll('.musique-panneau button')].map((el) => Math.min(el.getBoundingClientRect().height, el.getBoundingClientRect().width))));
    const coupes = await tel.evaluate(() => [...document.querySelectorAll('.musique-cible span')].filter((s) => s.scrollWidth > s.clientWidth + 1).map((s) => s.textContent));
    verifier('T12', mesure.large <= 390 && mesure.panneau[0] >= 0 && mesure.panneau[1] <= 390 && minBoutons >= 44 && coupes.length === 0,
      'téléphone 390 px : pas de débordement, boutons ≥ 44 px, « Jouer sur » lisible en entier', JSON.stringify({ largeur: mesure.large, panneau: mesure.panneau.map(Math.round), minBoutons: Math.round(minBoutons), coupes }));

    // capture : écran de la tour en lecture pilotée (on ouvre son panneau pour la photo, en fin d'essai)
    await ecran.click('.signature .musique-bouton.lecture', { timeout: 8000 }); await ecran.waitForTimeout(800);
    const texteEcran = await ecran.textContent('.musique-panneau');
    verifier('T18', /pilotable depuis ton téléphone/.test(texteEcran) && !/Jouer sur|Cet appareil/.test(texteEcran),
      'écran de la tour : bouton « en lecture » dans la signature, panneau sans choix « Jouer sur » (il EST la tour)');
    await ecran.screenshot({ path: path.join(QA, 'ecran-tour-lecture-pilotee.png') });

    // « Cet appareil » : comme en 1.0.42 (le clic est le geste, le téléphone crée son contexte et joue)
    await tel.click('.musique-panneau [data-action="musique-cible"][data-c="appareil"]');
    await tel.waitForTimeout(300);
    await tel.click('.musique-panneau .musique-lecture');
    const local = await attendre(async () => (await banc(tel)).contexte === 'running', 6000);
    await tel.waitForTimeout(1200);
    const sigTel = await signal(tel);
    const ecranToujours = (await banc(ecran)).contexte === 'running';
    verifier('T15', local && (await contextes(tel)) === 1 && sigTel > 0.002 && ecranToujours,
      '« Cet appareil » : le téléphone joue lui-même (un contexte, sur son geste) ; la tour, elle, continue', `signal ${sigTel.toFixed(4)}`);
    await tel.click('.musique-panneau .musique-lecture');
    const telPause = await attendre(async () => (await banc(tel)).phase === 'eteinte', 4000);
    const tourEtat = await (await fetch(B + '/api/musique')).json();
    verifier('T16', telPause && tourEtat.allumee === true, 'pause sur « Cet appareil » : ne touche pas à la musique de la tour');
    // Tous les appareils de l'essai viennent de 127.0.0.1 et le démon borne les connexions par adresse (16) : le
    // téléphone est fermé avant d'ouvrir le PC (sur la vraie tour, chaque appareil a sa propre adresse).
    await ct.close();
    await pause(1500);

    // Réglages > Musique sur un PC, en pilotage de la tour
    const cp = await b.newContext({ viewport: { width: 1280, height: 900 } });
    await cp.addInitScript(espion);
    await cp.addInitScript(() => { try { localStorage.setItem('ydz_musique_cible', 'tour'); } catch {} });
    const pc = await cp.newPage(); suivre(pc, 'PC');
    await pc.goto(B + '/#/reglages/musique');
    await pc.waitForSelector('.musique-liste', { timeout: 15000 });
    await pc.waitForTimeout(2500);
    const textePc = await pc.textContent('.scene');
    verifier('T13', /Jouer sur/.test(textePc) && /L'écran de la tour/.test(textePc) && /En lecture sur l'écran de la tour/.test(textePc) && (await contextes(pc)) === 0,
      'Réglages › Musique (PC) : choix « Jouer sur », état réel de la tour, aucun son sur le PC');
    // choisir un morceau dans la liste depuis le PC
    await pc.click('.musique-liste [data-i="12"]');
    const choisi = await attendre(async () => (await banc(ecran)).numero === 12, 6000);
    verifier('T14', choisi, 'liste des morceaux (PC) : le morceau choisi joue sur l\'écran de la tour', (await banc(ecran)).numero);
    await attendre(async () => (await banc(pc)).vue.numero === 12, 6000);
    await pc.screenshot({ path: path.join(QA, 'pc-reglages-musique.png') });

    verifier('T17', erreurs.length === 0, 'aucune erreur dans la console (écran, téléphone, PC)', erreurs.slice(0, 3).join(' | '));
    console.log(`\nCaptures : ${QA}`);
  } catch (e) {
    console.log('ÉCHEC exception :', e && e.stack || e);
    echecs.push('exception');
  } finally {
    await b.close();
    service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(echecs.length ? `\n${echecs.length} ÉCHEC(S) : ${echecs.join(', ')}` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

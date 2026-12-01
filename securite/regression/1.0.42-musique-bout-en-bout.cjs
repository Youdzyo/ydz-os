// Régression 1.0.42 — musique de fond : essai de bout en bout sur le VRAI service en simulation (Playwright + Chromium).
//
//   node securite/regression/1.0.42-musique-bout-en-bout.cjs [dossier des captures et extraits audio]
//
// L'essai copie src/ dans un dossier temporaire, y lance « ydzd --sim --sim-port 8795 », puis l'arrête à la fin.
// Vérifie : rien ne joue sans geste (aucun contexte audio créé) ; la reprise au premier geste ; lecture, pause
// (contexte suspendu), suivant, morceau choisi ; volume mémorisé après rechargement ; nombre de nœuds borné sur
// plusieurs minutes d'horloge accélérée (rendu hors ligne du vrai moteur) ; mesures audio (crête, niveau, silence)
// sur 6 morceaux ; téléphone 390 px sans débordement ; écran de la tour (?affichage=1) ; pas de musique dans l'aperçu
// encadré ; aucune erreur dans la console.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const PORT = 8795;
const B = `http://127.0.0.1:${PORT}`;
const SRC = path.resolve(__dirname, '../../src');
const QA = path.resolve(process.argv[2] || path.join(os.tmpdir(), 'ydz-musique-captures'));
fs.mkdirSync(QA, { recursive: true });
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

// Branché avant tout script de la page : compte les contextes audio créés, et pose un analyseur sur ce qui sort.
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

function ecrireWav(fichier, b64, sr) {
  const pcm = Buffer.from(b64, 'base64');
  const h = Buffer.alloc(44);
  h.write('RIFF', 0); h.writeUInt32LE(36 + pcm.length, 4); h.write('WAVE', 8); h.write('fmt ', 12); h.writeUInt32LE(16, 16);
  h.writeUInt16LE(1, 20); h.writeUInt16LE(2, 22); h.writeUInt32LE(sr, 24); h.writeUInt32LE(sr * 4, 28); h.writeUInt16LE(4, 32); h.writeUInt16LE(16, 34);
  h.write('data', 36); h.writeUInt32LE(pcm.length, 40);
  fs.writeFileSync(fichier, Buffer.concat([h, pcm]));
}

(async () => {
  // --- le vrai service, en simulation, sur une copie de src/
  // Port déjà pris (un ancien service oublié) : on refuse, sinon l'essai mesurerait une autre copie de l'interface.
  let occupe = false;
  try { occupe = (await fetch(B + '/api/ping', { signal: AbortSignal.timeout(1500) })).ok; } catch { occupe = false; }
  if (occupe) { console.log(`ÉCHEC le port ${PORT} est déjà occupé : arrête l'ancien service avant l'essai`); process.exit(1); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-musique-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  const service = spawn('python3', [path.join(tmp, 'src/bin/ydzd'), '--sim', '--sim-port', String(PORT)], { stdio: 'ignore' });
  let fini = false;
  service.on('exit', () => { fini = true; });
  let pret = false;
  for (let i = 0; i < 60 && !pret && !fini; i++) { await pause(500); try { pret = (await fetch(B + '/api/ping')).ok; } catch { /* pas encore */ } }
  if (!pret || fini) { console.log('ÉCHEC le service simulé ne répond pas'); service.kill(); process.exit(1); }
  // l'interface servie est bien celle de la copie (et donc du dépôt)
  const servi = await (await fetch(B + '/js/musique.js')).text();
  if (servi !== fs.readFileSync(path.join(SRC, 'ui/js/musique.js'), 'utf8')) { console.log('ÉCHEC le service ne sert pas le musique.js du dépôt'); service.kill(); process.exit(1); }

  const b = await chromium.launch();
  const erreurs = [];
  const suivre = (p, nom) => {
    p.on('pageerror', (x) => erreurs.push(`${nom} PAGEERROR ${x.message}`));
    p.on('console', (m) => { if (m.type() === 'error' || (m.type() === 'warning' && /AudioContext|autoplay/i.test(m.text()))) erreurs.push(`${nom} ${m.type()} ${m.text()}`); });
  };
  try {
    // ============================================================== PC
    const ctxPC = await b.newContext({ viewport: { width: 1280, height: 860 } });
    await ctxPC.addInitScript(espion);
    const p = await ctxPC.newPage(); suivre(p, 'pc');
    await p.goto(B + '/#/accueil'); await p.waitForSelector('.musique-bouton'); await pause(800);
    await p.evaluate(async () => { const a = await import('/js/api.js'); try { await a.agir('/api/affichage', { nuit_actif: false }); } catch {} });
    let e = await banc(p);
    verifier('B1', e.prisEnCharge && e.phase === 'eteinte' && e.contexte === null && e.volume === 30 && (await p.evaluate(() => window.__contextes)) === 0,
      'par défaut : musique éteinte, volume 30 %, aucun contexte audio créé', `phase ${e.phase}, volume ${e.volume}`);

    // allumée au dernier passage : après rechargement, RIEN ne joue avant un geste
    await p.evaluate(() => localStorage.setItem('ydz_musique', JSON.stringify({ allumee: true, volume: 40 })));
    await p.reload(); await p.waitForSelector('.musique-bouton'); await pause(2500);
    e = await banc(p);
    const etiquette = await p.getAttribute('.musique-bouton', 'aria-label');
    verifier('B2', e.phase === 'attente' && e.contexte === null && (await p.evaluate(() => window.__contextes)) === 0 && /attente/.test(etiquette) && (await p.$('.musique-bouton.attente')) !== null,
      'allumée au dernier passage : rien ne joue sans geste, le bouton affiche « en attente d’un appui »', `phase ${e.phase}, contexte ${e.contexte}, « ${etiquette} »`);

    // premier geste n'importe où sur la page : la musique reprend
    await p.click('.accueil-tete h1'); await pause(2500);
    e = await banc(p);
    const s1 = await signal(p);
    const t1 = await p.evaluate(() => window.__analyseurs.at(-1).context.currentTime);
    verifier('B3', e.phase === 'lecture' && e.contexte === 'running' && (await p.evaluate(() => window.__contextes)) === 1 && s1 > 1e-4 && e.volume === 40,
      'au premier appui sur la page : un seul contexte, il tourne et du son sort', `signal RMS ${s1.toExponential(2)}, morceau « ${e.morceau?.nom} »`);

    // mini-panneau : pause = contexte suspendu
    await p.click('.musique-bouton'); await p.waitForSelector('.musique-panneau');
    await p.click('.musique-panneau .musique-lecture'); await pause(800);
    e = await banc(p);
    const tA = await p.evaluate(() => window.__analyseurs.at(-1).context.currentTime); await pause(700);
    const tB = await p.evaluate(() => window.__analyseurs.at(-1).context.currentTime);
    const memoire = await p.evaluate(() => JSON.parse(localStorage.getItem('ydz_musique')));
    verifier('B4', e.phase === 'eteinte' && e.contexte === 'suspended' && tA === tB && memoire.allumee === false && tA > t1,
      'pause : contexte suspendu (horloge audio arrêtée), « éteinte » mémorisée', `contexte ${e.contexte}`);

    // lecture, puis suivant
    await p.click('.musique-panneau .musique-lecture'); await pause(1200);
    const avant = (await banc(p)).morceau.numero;
    await p.click('.musique-panneau .musique-suivant'); await pause(1500);
    e = await banc(p);
    const titre = await p.textContent('.musique-panneau .mp-titres b');
    verifier('B5', e.phase === 'lecture' && e.morceau.numero !== avant && titre === e.morceau.nom && (await signal(p)) > 1e-5,
      '« suivant » change de morceau, le titre suit', `${avant} → ${e.morceau.numero} « ${titre} »`);

    // volume : glissière, lissé côté son, mémorisé après rechargement
    await p.fill('.musique-panneau input[data-musique-volume]', '55'); await pause(300);
    const g55 = (await banc(p)).gain;
    await p.reload(); await p.waitForSelector('.musique-bouton'); await pause(1200);
    e = await banc(p);
    verifier('B6', e.volume === 55 && Math.abs(g55 - 0.3025) < 1e-6 && e.phase === 'attente' && e.contexte === null,
      'volume mémorisé sur l’appareil (55 % → gain 0,30), après rechargement on attend de nouveau un geste', `volume ${e.volume}, phase ${e.phase}`);

    // Réglages > Musique : interrupteur, liste des morceaux (un clic sur un morceau est aussi le geste)
    await p.goto(B + '/#/reglages/musique'); await p.waitForSelector('.musique-liste'); await pause(600);
    await p.click('.musique-morceau[data-i="4"]'); await pause(1500);
    e = await banc(p);
    const interrupteur = await p.getAttribute('.musique-carte, .panneau .inter', 'aria-checked').catch(() => null);
    verifier('B7', e.phase === 'lecture' && e.morceau.numero === 4 && (await p.$('.musique-morceau.actif[data-i="4"]')) !== null && (await p.$('.panneau .inter.actif')) !== null,
      'Réglages › Musique : choisir un morceau le lance, l’interrupteur et la liste suivent', `« ${e.morceau.nom} » ${interrupteur ?? ''}`);
    await p.click('.musique-bouton'); await p.waitForSelector('.musique-panneau'); await pause(400);
    await p.screenshot({ path: path.join(QA, 'musique-reglages-pc.png') });
    await p.click('.musique-panneau [data-action="musique-fermer"]'); await pause(300);

    // nœuds vivants en vrai, après quelques secondes de lecture
    await pause(4000);
    e = await banc(p);
    verifier('B8', e.vivants > 20 && e.vivants < 400 && e.sautes === 0, 'en lecture réelle : nœuds vivants bornés, aucune note sautée', `${e.vivants} vivants (max ${e.maxVivants})`);

    // horloge accélérée : 7 minutes du vrai moteur hors ligne, avec enchaînements et « suivant » répétés
    const long = await p.evaluate(async () => {
      const m = await import('/js/musique.js');
      const r = await m._banc.rendre({ numeros: [2, 9, 15, 21], secondes: 420, sr: 22050, changerA: [60, 61, 62, 63, 64, 300] });
      const L = r.buf.getChannelData(0), sr = r.buf.sampleRate, W = Math.floor(sr / 2);
      let silence = 0, cur = 0, pk = 0, nan = 0;
      for (let i = 0; i + W <= L.length; i += W) {
        let s = 0; for (let j = i; j < i + W; j++) { const x = L[j]; if (!Number.isFinite(x)) nan++; s += x * x; pk = Math.max(pk, Math.abs(x)); }
        if (20 * Math.log10(Math.sqrt(s / W) + 1e-12) < -50) { cur++; silence = Math.max(silence, cur); } else cur = 0;
      }
      const rel = r.releves;
      return { max: r.maxVivants, fin: r.vivantsFin, sautes: r.sautes, morceaux: r.morceaux.map((x) => x.numero), silence: silence / 2, pk, nan,
        moitie: Math.max(...rel.slice(0, rel.length / 2)), fin2: Math.max(...rel.slice(rel.length / 2)), plafond: m.PLAFOND_NOEUDS };
    });
    verifier('B9', long.max < long.plafond && long.sautes === 0 && long.fin < 300 && long.fin2 <= long.moitie * 1.5 && long.morceaux.length >= 8 && long.silence <= 2 && long.nan === 0 && long.pk < 0.98,
      '7 min d’horloge accélérée (enchaînements + 6 « suivant ») : nœuds bornés, rien ne s’accumule, pas de trou',
      `max ${long.max} / plafond ${long.plafond}, fin ${long.fin}, 1re moitié ≤ ${long.moitie}, 2e ≤ ${long.fin2}, ${long.morceaux.length} morceaux, silence max ${long.silence} s, crête ${long.pk.toFixed(3)}`);

    // mesures audio hors ligne : 6 morceaux entiers
    const NUMS = [0, 5, 11, 17, 23, 29];
    const mesures = [];
    for (const n of NUMS) {
      mesures.push(await p.evaluate(async (n) => {
        const m = await import('/js/musique.js');
        const P = await import('/js/musique-partitions.js');
        const pa = P.partition(n);
        const r = await m._banc.rendre({ numeros: [n], secondes: pa.duree });
        const L = r.buf.getChannelData(0), R = r.buf.getChannelData(1), sr = r.buf.sampleRate, W = Math.floor(sr / 2);
        let pk = 0, s = 0, nan = 0, ws = 0; const fen = [];
        for (let i = 0; i < L.length; i++) {
          if (!Number.isFinite(L[i]) || !Number.isFinite(R[i])) { nan++; continue; }
          pk = Math.max(pk, Math.abs(L[i]), Math.abs(R[i]));
          const x = (L[i] + R[i]) / 2; s += x * x; ws += x * x;
          if ((i + 1) % W === 0) { fen.push(Math.sqrt(ws / W)); ws = 0; }
        }
        const db = (x) => 20 * Math.log10(Math.max(1e-12, x));
        let silence = 0, cur = 0;
        for (const f of fen.slice(0, -6)) { if (db(f) < -50) { cur++; silence = Math.max(silence, cur); } else cur = 0; }   // les 3 dernières s : la fin s'éteint
        const tri = fen.slice(4, -6).sort((a, b) => a - b);
        return { n, nom: pa.nom, bpm: pa.bpm, duree: pa.duree, crete: pk, rms: db(Math.sqrt(s / L.length)), p95: db(tri[Math.floor(tri.length * 0.95)]), p10: db(tri[Math.floor(tri.length * 0.1)]), silence: silence / 2, nan, max: r.maxVivants };
      }, n));
    }
    console.log('\n  n°  morceau                    bpm  durée   crête   RMS dBFS  p95 dBFS  p10 dBFS  silence  NaN  nœuds max');
    for (const x of mesures) console.log(`  ${String(x.n).padStart(2)}  ${x.nom.padEnd(26)} ${String(x.bpm).padStart(3)}  ${x.duree.toFixed(0).padStart(4)} s  ${x.crete.toFixed(3)}   ${x.rms.toFixed(1).padStart(6)}    ${x.p95.toFixed(1).padStart(6)}    ${x.p10.toFixed(1).padStart(6)}    ${x.silence.toFixed(1)} s   ${x.nan}    ${x.max}`);
    console.log('');
    const rmsL = mesures.map((x) => x.rms);
    verifier('B10', mesures.every((x) => x.crete < 0.98 && x.nan === 0 && x.silence <= 1.5), '6 morceaux entiers : aucune crête ≥ 0,98, aucun NaN, aucun silence prolongé',
      `crête max ${Math.max(...mesures.map((x) => x.crete)).toFixed(3)}`);
    verifier('B11', rmsL.every((r) => r > -26 && r < -14) && Math.max(...rmsL) - Math.min(...rmsL) <= 3, 'niveau raisonnable et comparable d’un morceau à l’autre (volume 100 %)',
      `RMS de ${Math.min(...rmsL).toFixed(1)} à ${Math.max(...rmsL).toFixed(1)} dBFS`);

    // deux extraits WAV de 30 s (au milieu d'un morceau, volume 100 %), pour écouter
    for (const n of [0, 17]) {
      const b64 = await p.evaluate(async (n) => {
        const m = await import('/js/musique.js');
        const r = await m._banc.rendre({ numeros: [n], secondes: 75 });
        const L = r.buf.getChannelData(0), R = r.buf.getChannelData(1), sr = r.buf.sampleRate;
        const a = 45 * sr, z = 75 * sr, out = new Int16Array((z - a) * 2);
        for (let i = a, k = 0; i < z; i++) {
          const f = Math.min(1, (i - a) / (sr * 0.5), (z - i) / (sr * 0.5));      // petit fondu aux bords de l'extrait
          out[k++] = Math.round(Math.max(-1, Math.min(1, L[i] * f)) * 32767); out[k++] = Math.round(Math.max(-1, Math.min(1, R[i] * f)) * 32767);
        }
        const u8 = new Uint8Array(out.buffer); let s = '';
        for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
        return btoa(s);
      }, n);
      ecrireWav(path.join(QA, `extrait-morceau-${String(n + 1).padStart(2, '0')}.wav`), b64, 44100);
    }
    await ctxPC.close();

    // ============================================================== téléphone 390 px
    const ctxTel = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    await ctxTel.addInitScript(espion);
    const t = await ctxTel.newPage(); suivre(t, 'tel');
    const debordement = () => t.evaluate(() => {
      const de = document.documentElement, sc = document.querySelector('.scene');
      return { page: de.scrollWidth - de.clientWidth, scene: sc ? sc.scrollWidth - sc.clientWidth : 0 };
    });
    let deb = [];
    for (const route of ['#/accueil', '#/reglages/musique', '#/apps', '#/reseau']) {
      await t.goto(B + '/' + route); await t.waitForSelector('.musique-bouton'); await pause(700);
      const d = await debordement(); deb.push(`${route} ${d.page}/${d.scene}`);
      if (d.page > 0 || d.scene > 0) deb.push('DÉBORDE');
    }
    await t.tap('.musique-bouton'); await t.waitForSelector('.musique-panneau'); await pause(300);
    await t.tap('.musique-panneau .musique-lecture'); await pause(1500);
    e = await banc(t);
    const boites = await t.evaluate(() => ['.musique-bouton', '.musique-panneau .musique-lecture', '.musique-panneau .musique-suivant', '.musique-panneau [data-action="musique-fermer"]', '.musique-panneau input[type=range]', '.musique-panneau']
      .map((s) => { const r = document.querySelector(s).getBoundingClientRect(); return { s, l: r.width, h: r.height, g: r.left, d: r.right }; }));
    const cibles = boites.slice(0, 5).every((x) => x.l >= 44 && x.h >= 44);
    const panneau = boites[5];
    const dPanneau = await debordement();
    verifier('B12', !deb.includes('DÉBORDE') && dPanneau.page <= 0 && panneau.g >= 0 && panneau.d <= 390 && cibles && e.phase === 'lecture',
      'téléphone 390 px : aucun débordement horizontal, mini-panneau dans l’écran, cibles ≥ 44 px, lecture au doigt',
      `${deb.join(', ')} ; panneau ${panneau.g.toFixed(0)}→${panneau.d.toFixed(0)} px ; cibles ${boites.slice(0, 5).map((x) => `${x.l.toFixed(0)}×${x.h.toFixed(0)}`).join(' ')}`);
    await t.screenshot({ path: path.join(QA, 'musique-mini-panneau-telephone.png') });
    await ctxTel.close();

    // ============================================================== écran de la tour (?affichage=1)
    const ctxAff = await b.newContext({ viewport: { width: 1280, height: 720 }, hasTouch: true });
    await ctxAff.addInitScript(espion);
    const a = await ctxAff.newPage(); suivre(a, 'affichage');
    await a.goto(B + '/?affichage=1'); await a.waitForSelector('.signature .musique-bouton', { timeout: 15000 }); await pause(800);
    const dansEntete = await a.$('.accueil-tete .musique-bouton');
    await a.tap('.signature .musique-bouton'); await a.waitForSelector('.musique-panneau'); await pause(300);
    await a.tap('.musique-panneau .musique-lecture'); await pause(1500);
    e = await banc(a);
    const sA = await signal(a);
    verifier('B13', dansEntete === null && e.phase === 'lecture' && sA > 1e-5, 'écran de la tour : le bouton est dans la signature (pas dans l’en-tête), il ouvre le panneau et lance la musique au doigt',
      `signal ${sA.toExponential(2)}`);
    await a.screenshot({ path: path.join(QA, 'musique-ecran-tour.png') });
    await ctxAff.close();

    // ============================================================== aperçu encadré : pas de second moteur
    const ctxCadre = await b.newContext({ viewport: { width: 1280, height: 860 } });
    await ctxCadre.addInitScript(espion);
    const c = await ctxCadre.newPage(); suivre(c, 'cadre');
    await c.goto(B + '/#/accueil'); await c.waitForSelector('.musique-bouton');
    await c.evaluate(() => { const f = document.createElement('iframe'); f.src = '/?affichage=1'; f.style.cssText = 'width:640px;height:360px'; f.id = 'essai-cadre'; document.body.append(f); });
    await pause(4000);
    const cadre = c.frames().find((f) => f.url().includes('affichage=1'));
    const boutonCadre = cadre ? await cadre.$('.musique-bouton') : 'pas de cadre';
    verifier('B14', cadre && boutonCadre === null && (await cadre.$('.signature')) !== null, 'aperçu de l’écran (cadre) : ni bouton ni moteur de musique en double');
    await ctxCadre.close();

    verifier('B15', erreurs.length === 0, 'aucune erreur dans la console (ni avertissement d’autoplay)', erreurs.slice(0, 5).join(' | '));
  } catch (x) {
    console.log('ÉCHEC exception', x.stack || x); echecs.push('exception');
  } finally {
    await b.close();
    service.kill('SIGTERM');
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\nCaptures et extraits : ${QA}`);
  console.log(echecs.length ? `${echecs.length} ÉCHEC(S) : ${echecs.join(', ')}` : 'Tout est bon.');
  process.exit(echecs.length ? 1 : 0);
})();

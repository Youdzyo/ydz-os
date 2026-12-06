// Régression 1.0.49 — flash info entre les morceaux (Playwright + Chromium).
//
//   node securite/regression/1.0.49-flash.cjs [dossier des captures]
//
// L'essai copie src/ dans un dossier temporaire, y lance « ydzd --sim » sur un port libre, puis l'arrête à la fin. En
// simulation, la tour ne contacte aucun site : ydz/infos.py sert des titres factices (« Titre d'essai n° 1… »).
// Chromium sans tête n'a pas de voix : window.speechSynthesis est remplacé par un FAUX qui note ce qu'on lui fait dire
// (deux variantes : avec une voix fr-FR, sans aucune voix). Le navigateur est lancé comme le kiosque
// (--autoplay-policy=no-user-gesture-required). La fin des morceaux est accélérée (_banc.abreger).
//
// Vérifie : réglages (interrupteur éteint par défaut, source, « tous les N », nombre de titres, état de la dernière
// récupération, état de la voix) ; « Écouter un flash maintenant » ; flash après N morceaux ; ordre jingle -> « Flash
// info. » -> titres -> morceau suivant ; titres non relus ; pas de flash sans nouveauté ; arrêt net sur pause, suivant,
// extinction, autre « Jouer sur » ; garde-fou quand `onend` ne vient jamais ; appareil sans voix (bandeau, titres
// échappés, musique qui reprend) ; écran de la tour piloté depuis un téléphone (deux contextes) ; titres hostiles
// jamais interprétés ; démonstration (?demo=1) ; aucune erreur de page ; 390 px sans débordement, cibles ≥ 44 px.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const net = require('net');
const path = require('path');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const QA = path.resolve(process.argv[2] || path.join(os.tmpdir(), 'ydz-flash49'));
fs.mkdirSync(QA, { recursive: true });
const echecs = [];
let nb = 0;
const verifier = (id, ok, texte, detail = '') => { nb++; console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
async function attendre(fn, ms = 8000, pas = 200) {
  const fin = Date.now() + ms;
  let v;
  while (Date.now() < fin) { v = await fn(); if (v) return v; await pause(pas); }
  return v;
}
function portLibre() {
  return new Promise((res, rej) => {
    const s = net.createServer();
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => ([8792, 8795, 8796, 8797].includes(p) ? portLibre().then(res, rej) : res(p))); });
    s.on('error', rej);
  });
}

// Faux speechSynthesis (posé avant tout script de la page). `voix` : avec une voix fr-FR ou sans aucune voix.
// window.__parle.mode : « normal » (onend après ms), « muet » (onend ne vient JAMAIS : le garde-fou doit jouer).
function fausseSynthese(voix) {
  try { localStorage.setItem('ydz_assistant', 'fait'); } catch {}
  window.__dits = []; window.__annulations = 0; window.__parle = { mode: 'normal', ms: 350 };
  const liste = voix ? [{ name: 'Fausse voix', lang: 'fr-FR', localService: true, default: true, voiceURI: 'faux' }] : [];
  const s = new EventTarget();
  let courant = null, minuterie = null;
  s.speaking = false; s.pending = false; s.paused = false;
  s.getVoices = () => (window.__voixPretes ? liste.slice() : []);
  s.speak = (u) => {
    window.__dits.push({ texte: String(u.text), volume: u.volume, lang: u.lang, voix: u.voice ? u.voice.name : null, t: Date.now() });
    if (!String(u.text).trim()) { setTimeout(() => u.onend && u.onend({}), 5); return; }
    courant = u; s.speaking = true;
    if (window.__parle.mode === 'muet') return;
    minuterie = setTimeout(() => { s.speaking = false; courant = null; u.onend && u.onend({}); }, window.__parle.ms);
  };
  s.cancel = () => {
    window.__annulations++;
    clearTimeout(minuterie);
    const u = courant; courant = null; s.speaking = false;
    if (u && window.__parle.mode !== 'muet') setTimeout(() => u.onerror && u.onerror({ error: 'interrupted' }), 0);
  };
  s.pause = () => { s.paused = true; };
  s.resume = () => { s.paused = false; };
  Object.defineProperty(window, 'speechSynthesis', { value: s, configurable: true });
  window.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; this.volume = 1; this.lang = ''; this.voice = null; this.rate = 1; this.pitch = 1; this.onend = null; this.onerror = null; } };
  // la liste des voix arrive APRÈS coup (comme sur un vrai navigateur)
  setTimeout(() => { window.__voixPretes = true; s.dispatchEvent(new Event('voiceschanged')); }, 400);
}
const banc = (p) => p.evaluate(async () => (await import('/js/musique.js'))._banc.etat());
const abreger = (p, s = 2.5) => p.evaluate(async (x) => (await import('/js/musique.js'))._banc.abreger(x), s);
const paroles = (p) => p.evaluate(() => window.__dits.map((d) => d.texte).filter((t) => t.trim()));
const flash = async (p) => (await banc(p)).flash;

(async () => {
  const PORT = await portLibre();
  const B = `http://127.0.0.1:${PORT}`;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-flash49-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  const service = spawn('python3', [path.join(tmp, 'src/bin/ydzd'), '--sim', '--sim-port', String(PORT)], { stdio: 'ignore' });
  let fini = false;
  service.on('exit', () => { fini = true; });
  let pret = false;
  for (let i = 0; i < 60 && !pret && !fini; i++) { await pause(500); try { pret = (await fetch(B + '/api/ping')).ok; } catch { /* pas encore */ } }
  if (!pret || fini) { console.log('ÉCHEC le service simulé ne répond pas'); service.kill(); process.exit(1); }
  const api = async (m, chemin, corps) => (await fetch(B + chemin, { method: m, headers: { 'Content-Type': 'application/json' }, body: corps ? JSON.stringify(corps) : undefined })).json();

  const b = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });
  const erreurs = [];
  const suivre = (p, nom) => {
    p.on('pageerror', (x) => erreurs.push(`${nom} PAGEERROR ${x.message}`));
    p.on('console', (m) => { if (m.type() === 'error') erreurs.push(`${nom} ${m.type()} ${m.text()}`); });
    p.on('dialog', (d) => { erreurs.push(`${nom} DIALOG ${d.message()}`); d.dismiss().catch(() => {}); });
  };
  try {
    await api('POST', '/api/affichage', { nuit_actif: false });          // veille de nuit coupée (essai de nuit)
    const i0 = await api('GET', '/api/infos');
    verifier('F1', i0.actif === false && i0.titres.length === 0 && i0.etat === 'jamais' && i0.source === 'franceinfo'
      && i0.sources.map((x) => x.cle).join() === 'franceinfo,lemonde,france24',
      'démon : flash info ÉTEINT par défaut, aucun titre, liste fermée de trois sources', JSON.stringify({ actif: i0.actif, etat: i0.etat }));

    // =========================================================================== A. téléphone avec une voix (390 px)
    const ct = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    await ct.addInitScript(fausseSynthese, true);
    const tel = await ct.newPage(); suivre(tel, 'téléphone');
    await tel.goto(B + '/#/reglages/musique');
    await tel.waitForSelector('.flash-carte', { timeout: 15000 });
    await tel.waitForTimeout(1200);
    let texte = await tel.textContent('.flash-carte');
    const inter = await tel.getAttribute('.flash-carte [data-action="flash-actif"]', 'aria-checked');
    verifier('F2', inter === 'false' && /La tour ira chercher les titres du jour sur le site choisi/.test(texte) && !/Écouter un flash/.test(texte),
      'Réglages › Musique : bloc « Flash info », interrupteur éteint, la phrase qui dit ce que fait la tour', inter);

    await tel.click('.flash-carte [data-action="flash-actif"]');
    await attendre(async () => (await tel.getAttribute('.flash-carte [data-action="flash-actif"]', 'aria-checked')) === 'true', 5000);
    texte = await tel.textContent('.flash-carte');
    verifier('F3', /Source/.test(texte) && /franceinfo/.test(texte) && /Le Monde/.test(texte) && /France 24/.test(texte) && /Un flash tous les/.test(texte)
      && /Titres par flash/.test(texte) && /pas encore/.test(texte),
      'interrupteur allumé : source, « un flash tous les N morceaux », nombre de titres, récupération « pas encore » (personne n\'écoute)');
    const sansEcoute = await api('GET', '/api/infos');
    verifier('F4', sansEcoute.titres.length === 0 && sansEcoute.etat === 'jamais', 'allumé mais aucune musique ne joue : la tour ne va rien chercher');

    // réglages : N 3 -> 2, nombre 3 -> 2
    await tel.click('.flash-carte [data-action="flash-tous"][data-d="-1"]');
    await attendre(async () => (await api('GET', '/api/infos')).tous_les === 2, 4000);
    await tel.click('.flash-carte [data-action="flash-nombre"][data-d="-1"]');
    const regle = await attendre(async () => { const x = await api('GET', '/api/infos'); return x.nombre === 2 && x.tous_les === 2 ? x : null; }, 4000);
    verifier('F5', Boolean(regle), 'boutons − / + : « tous les 2 morceaux », « 2 titres par flash » enregistrés par la tour');

    // musique allumée sur cet appareil -> la tour va chercher les titres (simulation : factices)
    await tel.click('.musique-carte .musique-lecture');
    const recus = await attendre(async () => { const f = await flash(tel); return f.infos && f.infos.titres.length >= 6 ? f : null; }, 12000);
    verifier('F6', recus && /Titre d'essai n° 1 \(fictif\)/.test(recus.infos.titres[0]) && recus.infos.etat === 'ok',
      'musique en lecture : la tour récupère les titres (factices en simulation) et l\'appareil les reçoit', recus && recus.infos.titres.length);
    await tel.waitForTimeout(600);
    texte = await tel.textContent('.flash-carte');
    verifier('F7', /Dernière récupération : réussie à \d\d:\d\d/.test(texte) && /Cet appareil a une voix française/.test(texte),
      'Réglages : « Dernière récupération : réussie à HH:MM » et « Cet appareil a une voix française »');
    await tel.screenshot({ path: path.join(QA, 'telephone-reglages-flash.png'), fullPage: false });
    await tel.evaluate(() => document.querySelector('.flash-carte').scrollIntoView());
    await tel.screenshot({ path: path.join(QA, 'telephone-reglages-flash-bloc.png') });

    // « Écouter un flash maintenant »
    await tel.evaluate(() => { window.__dits.length = 0; });
    await tel.click('.flash-carte [data-action="flash-maintenant"]');
    const enCours = await attendre(async () => (await flash(tel)).phase === 'jingle', 3000, 50);
    await tel.waitForTimeout(300);
    await tel.click('.musique-bouton').catch(() => {});
    await tel.waitForTimeout(200);
    const finM = await attendre(async () => { const f = await flash(tel); return !f.phase && f.enPiste ? f : null; }, 15000);
    const dits1 = await paroles(tel);
    const j1 = finM ? finM.journal.slice(finM.journal.lastIndexOf('attente')) : [];
    verifier('F8', enCours && finM && j1.join(',') === 'attente,jingle,annonce,titre 1,titre 2,fin'
      && dits1.join(' | ') === `Flash info. | ${finM.infos.titres[0]} | ${finM.infos.titres[1]}`,
      '« Écouter un flash maintenant » : jingle -> « Flash info. » -> 2 titres -> le morceau suivant démarre', `${j1.join(',')} / ${dits1.length} énoncés`);
    const vols = await tel.evaluate(() => window.__dits.filter((d) => d.texte.trim()).map((d) => [d.volume, d.lang, d.voix]));
    verifier('F9', vols.every(([v, l, n]) => v >= 0.4 && v <= 1 && l === 'fr-FR' && n === 'Fausse voix'),
      'voix : fr-FR, la voix française de l\'appareil, volume calé sur la musique avec un plancher', JSON.stringify(vols[0]));
    await tel.screenshot({ path: path.join(QA, 'telephone-mini-panneau.png') });
    await tel.click('.musique-panneau [data-action="musique-fermer"]').catch(() => {});

    // flash après N = 2 morceaux : titres 3 et 4 (1 et 2 déjà lus)
    await tel.evaluate(() => { window.__dits.length = 0; });
    await abreger(tel); await pause(3200);
    const apres1 = await flash(tel);
    await abreger(tel);
    const auto = await attendre(async () => (await flash(tel)).phase, 6000, 50);
    const finA = await attendre(async () => { const f = await flash(tel); return !f.phase && f.enPiste ? f : null; }, 15000);
    const dits2 = await paroles(tel);
    verifier('F10', !apres1.phase && apres1.enPiste && auto && finA && dits2.join(' | ') === `Flash info. | ${finA.infos.titres[2]} | ${finA.infos.titres[3]}`,
      'après 2 morceaux : flash automatique avec les titres 3 et 4 (les deux premiers ne sont pas relus), puis la musique reprend', dits2.length);

    // encore 2 morceaux : titres 5 et 6 ; encore 2 : plus rien de nouveau -> pas de flash
    await abreger(tel); await pause(3200); await abreger(tel);
    await attendre(async () => (await flash(tel)).phase, 6000, 50);
    const finB = await attendre(async () => { const f = await flash(tel); return !f.phase && f.enPiste ? f : null; }, 15000);
    const jouesAvant = finB.joues;
    await tel.evaluate(() => { window.__dits.length = 0; });
    await abreger(tel); await pause(3200); await abreger(tel); await pause(3500);
    const rien = await flash(tel);
    verifier('F11', rien.joues === jouesAvant && !rien.phase && rien.enPiste && (await paroles(tel)).length === 0 && rien.journal.includes('rien de nouveau'),
      'tous les titres déjà lus : pas de flash, la musique enchaîne normalement', JSON.stringify(rien.journal.slice(-3)));

    // arrêts nets : pause pendant la voix, « suivant » pendant le jingle, autre « Jouer sur » pendant la voix
    await tel.evaluate(() => { window.__parle.ms = 4000; });
    await tel.goto(B + '/#/reglages/musique'); await tel.waitForSelector('.flash-carte [data-action="flash-maintenant"]', { timeout: 15000 });
    await tel.waitForTimeout(800);
    // (le rechargement a éteint le son : la lecture reprend au premier geste)
    await tel.click('.flash-carte [data-action="flash-maintenant"]');
    await attendre(async () => (await flash(tel)).phase === 'titre', 9000, 50);
    const ann0 = await tel.evaluate(() => window.__annulations);
    await tel.click('.musique-carte .musique-lecture');                     // pause
    await tel.waitForTimeout(300);
    const p1 = await banc(tel);
    verifier('F12', !p1.flash.phase && p1.flash.attentes === 0 && p1.phase === 'eteinte' && (await tel.evaluate(() => window.__annulations)) > ann0,
      'pause pendant la voix : speechSynthesis.cancel(), flash arrêté net, rien ne reste en attente', JSON.stringify({ phase: p1.flash.phase, attentes: p1.flash.attentes }));
    await tel.click('.musique-carte .musique-lecture');                     // relance : un morceau repart
    const relance = await attendre(async () => { const e = await banc(tel); return e.contexte === 'running' && e.flash.enPiste; }, 5000);
    verifier('F13', relance, 'relance après une pause en plein flash : la musique repart (rien de bloqué)');

    await tel.click('.flash-carte [data-action="flash-maintenant"]');
    await attendre(async () => (await flash(tel)).phase === 'jingle', 3000, 50);
    await tel.click('.musique-carte .musique-suivant');
    await tel.waitForTimeout(400);
    const s1 = await banc(tel);
    verifier('F14', !s1.flash.phase && s1.flash.enPiste && s1.phase === 'lecture' && s1.flash.attentes === 0,
      '« suivant » pendant le jingle : flash coupé, le morceau suivant joue tout de suite');

    await tel.click('.flash-carte [data-action="flash-maintenant"]');
    await attendre(async () => (await flash(tel)).phase === 'titre', 9000, 50);
    await tel.click('.musique-carte .musique-lecture');                     // extinction (pause)…
    await tel.waitForTimeout(200);
    await tel.click('.flash-carte [data-action="flash-maintenant"]');       // … puis « Jouer sur : L'écran de la tour » en plein flash
    await attendre(async () => (await flash(tel)).phase === 'annonce' || (await flash(tel)).phase === 'titre', 9000, 50);
    await tel.click('.scene [data-action="musique-cible"][data-c="tour"]');
    await tel.waitForTimeout(400);
    const c1 = await banc(tel);
    verifier('F15', !c1.flash.phase && c1.flash.attentes === 0 && c1.phase === 'eteinte' && c1.cible === 'tour',
      '« Jouer sur : L\'écran de la tour » en plein flash : la voix de cet appareil se tait net');
    await tel.click('.scene [data-action="musique-cible"][data-c="appareil"]');
    await tel.waitForTimeout(300);

    // garde-fou : onend ne vient jamais
    await tel.evaluate(() => { window.__parle.mode = 'muet'; window.__dits.length = 0; });
    await api('POST', '/api/infos', { action: 'regler', nombre: 1 });
    await tel.evaluate(async () => (await import('/js/musique.js'))._banc.chargerInfos(true));
    await tel.click('.flash-carte [data-action="flash-maintenant"]');
    const t0 = Date.now();
    const garde = await attendre(async () => { const f = await flash(tel); return !f.phase && f.enPiste ? f : null; }, 25000, 200);
    verifier('F16', garde && garde.journal.filter((x) => x === 'garde-fou').length >= 2 && (await banc(tel)).phase === 'lecture',
      '`onend` ne vient jamais : le garde-fou de chaque énoncé passe la main, la musique reprend', `${Math.round((Date.now() - t0) / 1000)} s`);
    await tel.evaluate(() => { window.__parle.mode = 'normal'; window.__parle.ms = 350; });

    // 390 px : pas de débordement, cibles ≥ 44 px dans le bloc Flash info
    const mesure = await tel.evaluate(() => {
      // l'interrupteur (.inter, 40 px de haut) a une zone d'appui agrandie de 6 px en haut et en bas (::after) : 52 px
      const r = [...document.querySelectorAll('.flash-carte button')].map((el) => { const x = el.getBoundingClientRect(); return el.classList.contains('inter') ? { width: x.width, height: x.height + 12 } : x; }).filter((x) => x.width > 0);
      return { large: document.documentElement.scrollWidth, min: Math.min(...r.map((x) => Math.min(x.height, x.width))),
        coupes: [...document.querySelectorAll('.flash-source .segments span')].filter((s) => s.scrollWidth > s.clientWidth + 1).map((s) => s.textContent) };
    });
    verifier('F17', mesure.large <= 390 && mesure.min >= 44 && mesure.coupes.length === 0, 'téléphone 390 px : pas de débordement, cibles ≥ 44 px, sources lisibles en entier', JSON.stringify(mesure));

    await tel.click('.musique-carte .musique-lecture');                     // le téléphone se tait
    await ct.close();
    await pause(1000);

    // =========================================================================== B. appareil SANS voix + titres hostiles
    await api('POST', '/api/infos', { action: 'regler', nombre: 3 });
    const cs = await b.newContext({ viewport: { width: 1280, height: 860 } });
    await cs.addInitScript(fausseSynthese, false);
    const pc = await cs.newPage(); suivre(pc, 'PC sans voix');
    const HOSTILES = ['<img src=x onerror="window.__xss=1">Titre piégé', '<b>Gras</b> &amp; <script>window.__xss=2</script>', 'Titre normal sans balise'];
    await pc.route('**/api/infos*', async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const r = await route.fetch(); const j = await r.json();
      j.titres = HOSTILES.concat(j.titres);
      return route.fulfill({ response: r, json: j });
    });
    await pc.goto(B + '/#/reglages/musique');
    await pc.waitForSelector('.flash-carte [data-action="flash-maintenant"]', { timeout: 15000 });
    await pc.waitForTimeout(3000);
    texte = await pc.textContent('.flash-carte');
    verifier('F19', /Cet appareil n'a pas de voix : les titres s'affichent/.test(texte), 'Réglages (sans voix) : « Cet appareil n\'a pas de voix : les titres s\'affichent »');
    await pc.click('.flash-carte [data-action="flash-maintenant"]');
    const bandeau = await attendre(async () => (await flash(pc)).phase === 'titre', 9000, 100);
    await pc.waitForTimeout(150);
    const vu = await pc.evaluate(() => {
      const el = document.querySelector('.flash-bandeau');
      return el ? { texte: el.querySelector('.fb-texte').textContent, img: el.querySelectorAll('img,script,b').length, visible: el.getBoundingClientRect().height > 20 } : null;
    });
    await pc.screenshot({ path: path.join(QA, 'pc-bandeau-sans-voix.png') });
    verifier('F20', bandeau && vu && vu.visible && vu.img === 0 && vu.texte.includes('<img src=x onerror') && (await pc.evaluate(() => window.__xss)) === undefined,
      'sans voix : bandeau « Flash info » visible ; titre hostile affiché tel quel (échappé), aucune balise interprétée', vu && vu.texte.slice(0, 40));
    const finPc = await attendre(async () => { const f = await flash(pc); return !f.phase && f.enPiste ? f : null; }, 30000, 200);
    const ditsPc = await paroles(pc);
    verifier('F21', finPc && ditsPc.length === 0 && finPc.sansVoix && (await banc(pc)).phase === 'lecture' && !(await pc.$('.flash-bandeau')),
      'sans voix : rien n\'est « dit », les 3 titres s\'affichent un par un, le bandeau disparaît et la musique reprend');
    await pc.click('.musique-carte .musique-lecture');
    await cs.close();
    await pause(1000);

    // =========================================================================== C. écran de la tour (sans voix) piloté par un téléphone
    const ce = await b.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 2 });
    await ce.addInitScript(fausseSynthese, false);
    const ecran = await ce.newPage(); suivre(ecran, 'écran');
    const billet = (await api('POST', '/api/ecran/billet', {})).billet;
    await ecran.goto(`${B}/?billet=${encodeURIComponent(billet)}&affichage=1`);
    await ecran.waitForTimeout(2500);
    const ct2 = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    await ct2.addInitScript(fausseSynthese, true);
    await ct2.addInitScript(() => { try { localStorage.setItem('ydz_musique_cible', 'tour'); } catch {} });
    const tel2 = await ct2.newPage(); suivre(tel2, 'téléphone 2');
    await tel2.goto(B + '/#/reglages/musique');
    await tel2.waitForSelector('.flash-carte [data-action="flash-maintenant"]', { timeout: 15000 });
    await tel2.click('.musique-carte .musique-lecture');                    // lecture sur l'écran de la tour
    await attendre(async () => (await banc(ecran)).contexte === 'running', 8000);
    const voixEcran = await attendre(async () => (await api('GET', '/api/infos')).voix_ecran === false, 8000);
    await tel2.evaluate(async () => (await import('/js/musique.js'))._banc.chargerInfos(false));
    await tel2.waitForTimeout(500);
    texte = await tel2.textContent('.flash-carte');
    verifier('F22', voixEcran && /L'écran de la tour : pas de voix/.test(texte), 'l\'écran rapporte qu\'il n\'a pas de voix ; le téléphone affiche « L\'écran de la tour : pas de voix »');
    const telAvant = await tel2.evaluate(() => window.__dits.filter((d) => d.texte.trim()).length);
    await tel2.click('.flash-carte [data-action="flash-maintenant"]');
    const surEcran = await attendre(async () => (await flash(ecran)).phase === 'titre', 12000, 100);
    await ecran.waitForTimeout(200);
    const bandEcran = await ecran.evaluate(() => { const el = document.querySelector('.affichage .flash-bandeau'); if (!el) return null; const r = el.getBoundingClientRect(); return { h: r.height, w: r.width, fs: parseFloat(getComputedStyle(el.querySelector('.fb-texte')).fontSize) }; });
    await ecran.screenshot({ path: path.join(QA, 'ecran-tour-bandeau.png') });
    verifier('F23', surEcran && bandEcran && bandEcran.fs >= 26 && (await tel2.evaluate(() => window.__dits.filter((d) => d.texte.trim()).length)) === telAvant
      && (await banc(tel2)).contexte === null,
      '« Écouter un flash maintenant » depuis le téléphone : l\'écran de la tour fait le flash (bandeau lisible de loin) ; le téléphone ne dit rien, ne joue rien', JSON.stringify(bandEcran));
    const finE = await attendre(async () => { const f = await flash(ecran); return !f.phase && f.enPiste ? f : null; }, 30000, 200);
    verifier('F24', finE && (await banc(ecran)).contexte === 'running', 'l\'écran reprend la musique après le flash');
    // flash automatique sur l'écran après N morceaux (de nouveaux titres d'abord : « actualiser » n'est permis qu'une fois par minute)
    const ec0 = (await flash(ecran)).joues;
    await abreger(ecran); await pause(3200); await abreger(ecran);
    const autoE = await attendre(async () => { const f = await flash(ecran); return f.joues > ec0 || f.journal.slice(-1)[0] === 'rien de nouveau' ? f : null; }, 8000, 100);
    verifier('F25', autoE && (autoE.joues > ec0 ? true : autoE.journal.includes('rien de nouveau')),
      'écran de la tour : au bout de N morceaux, il fait lui-même le flash (ou s\'en passe s\'il n\'a rien de nouveau)', autoE && autoE.journal.slice(-2).join(','));
    await attendre(async () => { const f = await flash(ecran); return !f.phase; }, 30000, 200);
    // pause depuis le téléphone pendant un flash de l'écran
    await tel2.click('.flash-carte [data-action="flash-maintenant"]');
    await attendre(async () => !!(await flash(ecran)).phase, 12000, 100);
    await tel2.click('.musique-carte .musique-lecture');
    const arretE = await attendre(async () => { const e = await banc(ecran); return !e.flash.phase && e.phase === 'eteinte' && e.flash.attentes === 0; }, 8000);
    verifier('F26', arretE, 'pause depuis le téléphone pendant le flash de l\'écran : l\'écran s\'arrête net');
    // source : le choix part à la tour (clé de la liste seulement) ; les titres de l'ancienne source sont oubliés
    await tel2.click('.flash-carte [data-action="flash-source"][data-s="lemonde"]');
    const src = await attendre(async () => (await api('GET', '/api/infos')).source === 'lemonde', 4000);
    await tel2.click('.flash-carte [data-action="flash-source"][data-s="franceinfo"]');
    await attendre(async () => (await api('GET', '/api/infos')).source === 'franceinfo', 4000);
    verifier('F18', src, 'choix de la source (Le Monde) enregistré par la tour ; retour à franceinfo');
    await ct2.close(); await ce.close();
    await pause(1000);

    // =========================================================================== D. démonstration (?demo=1)
    const cd = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    await cd.addInitScript(fausseSynthese, true);
    const demo = await cd.newPage(); suivre(demo, 'démo');
    await demo.goto(B + '/?demo=1#/reglages/musique');
    await demo.waitForSelector('.flash-carte [data-action="flash-actif"]', { timeout: 15000 });
    await demo.click('.flash-carte [data-action="flash-actif"]');
    await demo.waitForSelector('.flash-carte [data-action="flash-maintenant"]:not([disabled])', { timeout: 5000 });
    await demo.click('.flash-carte [data-action="flash-maintenant"]');
    const finD = await attendre(async () => { const f = await flash(demo); return f.joues && !f.phase && f.enPiste ? f : null; }, 15000);
    const ditsD = await paroles(demo);
    verifier('F27', finD && ditsD[0] === 'Flash info.' && /\(démo\)/.test(ditsD[1] || ''), 'démonstration : titres factices et flash qui marche', ditsD.slice(0, 2).join(' | '));
    const largeD = await demo.evaluate(() => document.documentElement.scrollWidth);
    verifier('F28', largeD <= 390, 'démonstration 390 px : pas de débordement', largeD);
    await cd.close();

    verifier('F29', erreurs.length === 0, 'aucune erreur de page (téléphones, PC, écran, démo)', erreurs.slice(0, 3).join(' | '));
    console.log(`\nCaptures : ${QA}`);
  } catch (e) {
    console.log('ÉCHEC exception :', (e && e.stack) || e);
    echecs.push('exception');
  } finally {
    await b.close();
    service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${nb} vérifications`);
  console.log(echecs.length ? `${echecs.length} ÉCHEC(S) : ${echecs.join(', ')}` : 'Tout passe');
  process.exit(echecs.length ? 1 : 0);
})();

// Régression 1.0.47 — « Télécharger le modèle » des agents, avec la progression (Playwright + Chromium).
//
//   node securite/regression/1.0.47-modele.cjs [dossier des captures]
//
// L'essai copie src/ dans un dossier temporaire, y lance « ydzd --sim --sim-port <port libre> », puis l'arrête à la
// fin. En simulation, le démon ne touche pas au réseau : le téléchargement est simulé (5 % toutes les 0,4 s, une
// coupure à 40 %, puis « Modèle prêt »). L'app Ollama est d'abord installée (simulée) par l'API.
// Parcours : téléphone 390 px (page Agents) — bouton, progression qui avance, mention de la coupure, annuler, reprendre,
// « Modèle prêt » ; PC 1280 px (Réglages > Agents) — autre modèle, bouton, progression, « Modèle prêt » ; écran de la
// tour (1280 × 720, ?affichage=1) qui charge sans erreur ; rendu de l'erreur (« Réessayer », texte échappé) ; aucune
// erreur console ; pas de débordement ; cibles ≥ 44 px. Captures dans le dossier donné.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const net = require('net');
const path = require('path');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const QA = path.resolve(process.argv[2] || path.join(os.tmpdir(), 'ydz-modele47'));
fs.mkdirSync(QA, { recursive: true });
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
async function attendre(fn, ms = 8000, pas = 150) {
  const fin = Date.now() + ms;
  let v;
  while (Date.now() < fin) { v = await fn(); if (v) return v; await pause(pas); }
  return v;
}
// Un port libre, jamais ceux des autres essais (8792, 8795, 8796, 8797).
function portLibre() {
  return new Promise((res, rej) => {
    const s = net.createServer();
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => ([8792, 8795, 8796, 8797].includes(p) ? portLibre().then(res, rej) : res(p))); });
    s.on('error', rej);
  });
}
const api = (B, methode, chemin, corps) => fetch(B + chemin, { method: methode, headers: { 'Content-Type': 'application/json' }, body: corps ? JSON.stringify(corps) : undefined }).then((r) => r.json());
const init = () => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} };
// Débordement horizontal et cibles tactiles du bloc du modèle.
const mesures = (p) => p.evaluate(() => {
  const large = document.documentElement.scrollWidth > window.innerWidth + 1;
  const deborde = [...document.querySelectorAll('.mo-bloc, .mo-bloc *, .mo-pret')].filter((el) => { const r = el.getBoundingClientRect(); return r.width && (r.right > window.innerWidth + 1 || r.left < -1); }).map((el) => el.className || el.tagName);
  const petits = [...document.querySelectorAll('.mo-bloc button')].filter((el) => { const r = el.getBoundingClientRect(); return r.height < 44 || r.width < 44; }).map((el) => el.dataset.action);
  return { large, deborde: deborde.slice(0, 4), petits };
});
const pct = (p) => p.evaluate(() => { const el = document.querySelector('.mo-jauge'); return el ? Number(el.getAttribute('aria-valuenow')) : null; });

(async () => {
  const PORT = await portLibre();
  const B = `http://127.0.0.1:${PORT}`;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-modele47-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  const service = spawn('python3', [path.join(tmp, 'src/bin/ydzd'), '--sim', '--sim-port', String(PORT)], { stdio: 'ignore' });
  let fini = false;
  service.on('exit', () => { fini = true; });
  let pret = false;
  for (let i = 0; i < 60 && !pret && !fini; i++) { await pause(500); try { pret = (await fetch(B + '/api/ping')).ok; } catch { /* pas encore */ } }
  if (!pret || fini) { console.log('ÉCHEC le service simulé ne répond pas'); service.kill(); process.exit(1); }

  const b = await chromium.launch();
  const erreurs = [];
  const suivre = (p, nom) => {
    p.on('pageerror', (x) => erreurs.push(`${nom} PAGEERROR ${x.message}`));
    p.on('console', (m) => { if (m.type() === 'error') erreurs.push(`${nom} ${m.type()} ${m.text()}`); });
  };
  try {
    await api(B, 'POST', '/api/affichage', { nuit_actif: false });      // la veille de nuit ne doit pas gêner l'essai
    // --- l'app Ollama, installée (simulée) sur forge ; le démon la voit au plus tard 30 s après (cache)
    const inst = await api(B, 'POST', '/api/apps/ollama/installer', { noeud: 'forge' });
    const vu = await attendre(async () => (await api(B, 'GET', '/api/agents')).cerveau?.ollama_installe === true, 45000, 1000);
    const c0 = (await api(B, 'GET', '/api/agents')).cerveau || {};
    verifier('P0', vu && c0.modele_present === false && c0.telechargement?.etat === 'inactif',
      'Ollama installée (simulée) : modèle absent, aucun téléchargement', JSON.stringify({ inst: inst.ok ?? inst.code, present: c0.modele_present }));

    // ============================================================== téléphone 390 px — page Agents
    const ct = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    await ct.addInitScript(init);
    const tel = await ct.newPage(); suivre(tel, 'téléphone');
    await tel.goto(B + '/#/agents');
    await tel.waitForSelector('.ag-cerveau [data-action="mo-telecharger"]', { timeout: 15000 });
    const texte0 = await tel.textContent('.ag-cerveau');
    const m0 = await mesures(tel);
    verifier('T1', /n'est pas encore téléchargé/.test(texte0) && /environ 2 Go/.test(texte0) && /Télécharger le modèle/.test(texte0),
      'carte « Cerveau : Ollama (local) » : modèle absent, environ 2 Go, bouton « Télécharger le modèle »');
    verifier('T2', !m0.large && !m0.deborde.length && !m0.petits.length, '390 px : pas de débordement, bouton ≥ 44 px', JSON.stringify(m0));
    await tel.locator('.ag-cerveau').screenshot({ path: path.join(QA, 'tel-1-modele-absent.png') });

    await tel.click('.ag-cerveau [data-action="mo-telecharger"]');
    await tel.waitForSelector('.mo-jauge', { timeout: 5000 });
    const vus = [];
    const coupure = await attendre(async () => { vus.push(await pct(tel)); return tel.locator('.mo-reprise').isVisible(); }, 8000, 100);
    const texteCoupure = coupure ? await tel.textContent('.mo-reprise') : '';
    if (coupure) await tel.locator('.ag-cerveau').screenshot({ path: path.join(QA, 'tel-2-coupure.png') });
    verifier('T3', coupure && /Connexion coupée/.test(texteCoupure) && /Nouvel essai/.test(texteCoupure),
      'connexion coupée : la reprise est annoncée (« Connexion coupée… nouvel essai »)', texteCoupure.trim());
    await attendre(async () => { vus.push(await pct(tel)); return !(await tel.locator('.mo-reprise').isVisible()) && (await pct(tel)) >= 50; }, 8000, 100);
    const enCours = await tel.textContent('.mo-bloc');
    const nums = vus.filter((x) => x != null);
    const m1 = await mesures(tel);
    verifier('T4', nums.length > 3 && nums[nums.length - 1] > nums[0] && nums.every((x, i) => i === 0 || x >= nums[i - 1]) && /\d+ %/.test(enCours)
      && /Mo sur 2,0 Go|Go sur 2,0 Go/.test(enCours),
      'la progression avance (pourcentage, « … Mo/Go sur 2,0 Go »)', `${nums[0]} % → ${nums[nums.length - 1]} % ; ${(enCours.match(/[\d,]+ [MG]o sur [\d,]+ Go/) || [''])[0]}`);
    verifier('T5', !m1.large && !m1.deborde.length && !m1.petits.length, '390 px pendant le téléchargement : pas de débordement, « Annuler » ≥ 44 px', JSON.stringify(m1));
    await tel.locator('.ag-cerveau').screenshot({ path: path.join(QA, 'tel-3-progression.png') });

    await tel.click('.mo-bloc [data-action="mo-annuler"]');
    const annule = await attendre(async () => /Téléchargement annulé/.test(await tel.textContent('.ag-cerveau')) && await tel.locator('[data-action="mo-telecharger"]').isVisible(), 5000);
    const etatAnnule = (await api(B, 'GET', '/api/agents')).cerveau.telechargement;
    const texteAnnule = await tel.textContent('.ag-cerveau');
    verifier('T6', annule && etatAnnule.etat === 'annule' && /Reprendre le téléchargement/.test(texteAnnule) && /2,0 Go annoncés par Ollama/.test(texteAnnule)
      && /reprend en général/.test(texteAnnule),
      'Annuler : arrêté côté démon, « Reprendre le téléchargement », taille annoncée par Ollama affichée', etatAnnule.etat);
    await tel.locator('.ag-cerveau').screenshot({ path: path.join(QA, 'tel-4-annule.png') });

    // relancer, annuler, relancer aussitôt : refusé poliment (3 s au moins entre deux lancements), puis accepté
    await tel.click('.ag-cerveau [data-action="mo-telecharger"]');
    await tel.waitForSelector('.mo-bloc [data-action="mo-annuler"]', { timeout: 5000 });
    await tel.click('.mo-bloc [data-action="mo-annuler"]');
    await tel.waitForSelector('.ag-cerveau [data-action="mo-telecharger"]', { timeout: 5000 });
    await tel.click('.ag-cerveau [data-action="mo-telecharger"]');
    const tropVite = await attendre(async () => /Attends quelques secondes/.test(await tel.textContent('.messages')), 3000, 100);
    const resteAnnule = (await api(B, 'GET', '/api/agents')).cerveau.telechargement.etat === 'annule';
    verifier('T6b', tropVite && resteAnnule, 'relancer aussitôt après avoir annulé : message « Attends quelques secondes », rien ne démarre');
    await pause(3200);
    await tel.click('.ag-cerveau [data-action="mo-telecharger"]');
    const relance = await attendre(async () => (await pct(tel)) !== null, 4000, 100);
    const pret1 = await attendre(async () => /Modèle prêt/.test(await tel.textContent('.ag-cerveau')), 20000, 250);
    const c1 = (await api(B, 'GET', '/api/agents')).cerveau;
    verifier('T7', relance && pret1 && c1.modele_present === true && c1.telechargement.etat === 'termine' && !(await tel.locator('[data-action="mo-telecharger"]').count()),
      'reprendre : la progression repart et finit sur « Modèle prêt » (modèle présent pour le démon)', JSON.stringify({ present: c1.modele_present, etat: c1.telechargement.etat }));
    const m2 = await mesures(tel);
    verifier('T8', !m2.large && !m2.deborde.length, '390 px « Modèle prêt » : pas de débordement', JSON.stringify(m2));
    await tel.locator('.ag-cerveau').screenshot({ path: path.join(QA, 'tel-5-pret.png') });

    // le rendu de l'erreur (en simulation, rien n'échoue) : « Réessayer », texte du démon échappé
    const rendu = await tel.evaluate(async () => {
      const m = await import('/js/vues/agents.js');
      const html = m.blocModele({ mode: 'local', ollama_installe: true, modele: 'llama3.2:3b', modele_present: false,
        telechargement: { etat: 'erreur', message: '<img src=x onerror=alert(1)> La connexion a coupé 30 fois.' } });
      const enLigne = m.blocModele({ mode: 'online', ollama_installe: true, modele_present: false, telechargement: { etat: 'en_cours', modele: 'llama3.2:3b', pct: 12 } });
      const enLigneRien = m.blocModele({ mode: 'online', ollama_installe: true, modele_present: false, telechargement: { etat: 'annule' } });
      const horsBiblio = m.blocModele({ mode: 'local', ollama_installe: true, ollama_hub: true, modele: 'evil.example/x/y:tag', modele_bibliotheque: false, modele_present: false, telechargement: { etat: 'inactif' } });
      const ailleurs = m.blocModele({ mode: 'local', ollama_installe: true, ollama_hub: false, modele: 'llama3.2:3b', modele_bibliotheque: true, modele_present: null, telechargement: { etat: 'inactif' } });
      const proto = m.blocModele({ mode: 'local', ollama_installe: true, ollama_hub: true, modele_bibliotheque: true, modele: 'constructor', modele_present: false, telechargement: { etat: 'inactif' } });
      const sansOllama = m.blocModele({ mode: 'local', ollama_installe: false, modele_present: null });
      const inconnu = m.blocModele({ mode: 'local', ollama_installe: true, modele: 'qwen2.5:0.5b', modele_present: null, telechargement: { etat: 'inactif' } });
      const bizarre = m.blocModele({ mode: 'local', ollama_installe: true, modele: 'x', telechargement: { etat: 'en_cours', modele: '<b>y</b>', pct: 'abc', octets: -5, total: 1e30, message: '<i>z</i>', reprise: true, essais: '<s>' } });
      return { html, enLigne, enLigneRien, horsBiblio, ailleurs, proto, sansOllama, inconnu, bizarre };
    });
    verifier('T9', /Réessayer/.test(rendu.html) && /&lt;img/.test(rendu.html) && !/<img/.test(rendu.html) && rendu.sansOllama === '' && rendu.enLigneRien === ''
      && /Ollama ne répond pas encore/.test(rendu.inconnu) && /Télécharger le modèle/.test(rendu.inconnu)
      && !/<b>y<\/b>|<i>z<\/i>|<s>/.test(rendu.bizarre) && /aria-valuenow="0"/.test(rendu.bizarre),
      'erreur : message échappé + « Réessayer » ; rien sans Ollama ; état inconnu ; valeurs absurdes bornées et échappées');
    verifier('T10', /mo-annuler/.test(rendu.enLigne) && /12 %/.test(rendu.enLigne),
      'un téléchargement en cours reste affiché avec « Annuler », même si le cerveau est passé en ligne (A47-06)');
    verifier('T11', /bibliothèque d'Ollama/.test(rendu.horsBiblio) && !/mo-telecharger/.test(rendu.horsBiblio)
      && /autre nœud/.test(rendu.ailleurs) && !/mo-telecharger/.test(rendu.ailleurs)
      && /plusieurs Go selon le modèle/.test(rendu.proto) && !/function|undefined/.test(rendu.proto),
      'pas de bouton hors bibliothèque d\'Ollama ni si Ollama est sur un autre nœud ; « constructor » n\'est pas une taille (A47-08)');
    await ct.close();
    await pause(1000);

    // ============================================================== PC 1280 px — Réglages > Agents
    await api(B, 'POST', '/api/agents/cerveau', { modele: 'llama3.2:1b' });
    const cp = await b.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2 });
    await cp.addInitScript(init);
    const pc = await cp.newPage(); suivre(pc, 'PC');
    await pc.goto(B + '/#/reglages/agents');
    await pc.waitForSelector('[data-cle="ag-cerveau"] [data-action="mo-telecharger"]', { timeout: 15000 });
    const textePc = await pc.textContent('[data-cle="ag-cerveau"]');
    verifier('P1', /llama3\.2:1b/.test(textePc) && /environ 1,3 Go/.test(textePc) && /ollama pull llama3\.2:1b/.test(textePc),
      'Réglages > Agents : autre modèle absent, bouton, et la commande du terminal (avec le bon nom) reste indiquée');
    await pc.click('[data-cle="ag-cerveau"] [data-action="mo-telecharger"]');
    const avancePc = await attendre(async () => (await pct(pc)) > 10, 8000, 100);
    const mp = await mesures(pc);
    await pc.locator('[data-cle="ag-cerveau"]').screenshot({ path: path.join(QA, 'pc-1-progression.png') });
    verifier('P2', avancePc && !mp.large && !mp.deborde.length && !mp.petits.length, 'PC : la progression avance, mise en page correcte', JSON.stringify(mp));
    const pretPc = await attendre(async () => /Modèle prêt/.test(await pc.textContent('[data-cle="ag-cerveau"]')), 20000, 250);
    verifier('P3', pretPc, 'PC : « Modèle prêt » à la fin, sans recharger la page');
    await pc.locator('[data-cle="ag-cerveau"]').screenshot({ path: path.join(QA, 'pc-2-pret.png') });
    await pc.goto(B + '/#/agents');
    await pc.waitForSelector('.ag-cerveau .mo-pret', { timeout: 10000 });
    await pc.screenshot({ path: path.join(QA, 'pc-3-agents.png') });
    verifier('P4', /Modèle prêt : llama3\.2:1b/.test(await pc.textContent('.ag-cerveau')), 'page Agents (PC) : « Modèle prêt » dans la carte du cerveau');
    await cp.close();
    await pause(1000);

    // ============================================================== écran de la tour
    await api(B, 'POST', '/api/agents/cerveau', { modele: 'llama3.2:3b' });
    const ce = await b.newContext({ viewport: { width: 1280, height: 720 }, hasTouch: true });
    await ce.addInitScript(init);
    const ecran = await ce.newPage(); suivre(ecran, 'écran');
    await ecran.goto(B + '/#/agents');
    await ecran.waitForSelector('.ag-cerveau .mo-pret', { timeout: 15000 });
    const me = await mesures(ecran);
    await ecran.screenshot({ path: path.join(QA, 'ecran-tour-agents.png') });
    verifier('E1', !me.large && !me.deborde.length, 'écran tactile de la tour (1280 × 720), page Agents : modèle prêt, pas de débordement', JSON.stringify(me));
    await ecran.goto(B + '/?affichage=1');
    await ecran.waitForTimeout(3000);
    verifier('E2', await ecran.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'écran de la tour (?affichage=1) : charge sans débordement');
    await ce.close();

    // ============================================================== mode démonstration (?demo=1)
    const cd = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    await cd.addInitScript(init);
    const demo = await cd.newPage(); suivre(demo, 'démo');
    await demo.goto(B + '/?demo=1#/agents');
    await demo.waitForSelector('.ag-cerveau [data-action="mo-telecharger"]', { timeout: 15000 });
    await demo.click('.ag-cerveau [data-action="mo-telecharger"]');
    const coupeDemo = await attendre(async () => /Connexion coupée/.test(await demo.textContent('.ag-cerveau')), 8000, 100);
    const pretDemo = await attendre(async () => /Modèle prêt/.test(await demo.textContent('.ag-cerveau')), 15000, 200);
    const md = await mesures(demo);
    verifier('D1', coupeDemo && pretDemo && !md.large && !md.deborde.length, 'mode démo : progression, coupure annoncée, « Modèle prêt », sans débordement', JSON.stringify(md));
    await cd.close();

    // le seul refus attendu : le 429 volontaire de T6b (Chromium note toute réponse 4xx dans la console)
    const prevus = erreurs.filter((x) => /status of 429/.test(x));
    erreurs.splice(0, erreurs.length, ...erreurs.filter((x) => !/status of 429/.test(x)));
    verifier('Z0', prevus.length === 1, 'un seul refus 429 dans la console : celui provoqué par T6b', prevus.length);
    verifier('Z1', erreurs.length === 0, 'aucune erreur dans la console (téléphone, PC, écran de la tour, démo)', erreurs.slice(0, 3).join(' | '));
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

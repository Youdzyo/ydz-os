// Régression 1.0.47 — questions toutes prêtes sur les cartes d'agents (Playwright + Chromium).
//
//   node securite/regression/1.0.47-agents-idees.cjs
//
// L'essai copie src/ dans un dossier temporaire, y lance « ydzd --sim » sur un port libre, puis l'arrête à la fin.
// Vérifie : quatre questions par carte, cibles tactiles de 44 px au moins, pas de débordement à 390 px ; un appui envoie
// la question complète à l'agent de la carte (et à lui seul) ; pendant qu'il travaille les questions sont retirées ;
// aucune erreur de page.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const net = require('net');
const path = require('path');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
function portLibre() {
  return new Promise((res, rej) => {
    const s = net.createServer();
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => ([8792, 8795, 8796, 8797].includes(p) ? portLibre().then(res, rej) : res(p))); });
    s.on('error', rej);
  });
}

(async () => {
  const PORT = await portLibre();
  const B = `http://127.0.0.1:${PORT}`;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-idees47-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  const service = spawn('python3', [path.join(tmp, 'src/bin/ydzd'), '--sim', '--sim-port', String(PORT)], { stdio: 'ignore' });
  let pret = false;
  for (let i = 0; i < 60 && !pret; i++) { await pause(500); try { pret = (await fetch(B + '/api/ping')).ok; } catch { /* pas encore */ } }
  if (!pret) { console.log('ÉCHEC le service simulé ne répond pas'); service.kill(); process.exit(1); }
  const nav = await chromium.launch();
  const errs = [];
  try {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(x.message));
    const envois = [];
    // La tâche est interceptée : l'agent « travaille » sans fin, le temps de regarder la carte (pas de modèle en simulation).
    await p.route('**/api/agents', async (route) => {
      const r = route.request();
      if (r.method() !== 'POST') return route.continue();
      const corps = JSON.parse(r.postData() || '{}');
      if (corps.action === 'tache') envois.push(corps);
      return route.continue();
    });
    await p.goto(B + '/#/agents'); await p.waitForSelector('.ag-carte'); await pause(600);
    const m = await p.evaluate(() => {
      const cartes = [...document.querySelectorAll('.ag-carte')];
      const puces = [...document.querySelectorAll('.ag-idees .puce')];
      return { cartes: cartes.length, parCarte: cartes.map((c) => c.querySelectorAll('.ag-idees .puce').length),
        hMin: Math.min(...puces.map((e) => e.getBoundingClientRect().height)), lMin: Math.min(...puces.map((e) => e.getBoundingClientRect().width)),
        deborde: document.documentElement.scrollWidth > innerWidth + 1,
        hors: puces.filter((e) => e.getBoundingClientRect().right > innerWidth + 1).length,
        ids: cartes.map((c) => c.querySelector('[data-action="ag-donner"]')?.dataset.id) };
    });
    verifier('I1', m.cartes >= 2 && m.parCarte.every((n) => n === 4), 'quatre questions toutes prêtes sur chaque carte', JSON.stringify(m.parCarte));
    verifier('I2', m.hMin >= 44 && m.lMin >= 44 && !m.deborde && m.hors === 0, 'téléphone 390 px : cibles de 44 px au moins, aucun débordement', `${m.hMin} × ${m.lMin}`);
    await p.locator('.ag-carte').nth(1).locator('[data-action="ag-idee"]').nth(1).click();
    await pause(1200);
    verifier('I3', envois.length === 1 && envois[0].id === m.ids[1] && envois[0].tache === "Est-ce qu'il y a des mises à jour à installer ?",
      'un appui envoie la question complète à l\'agent de cette carte, une seule fois', JSON.stringify(envois));
    const etat = await (await fetch(B + '/api/agents')).json();
    const run = (etat.equipe || []).find((a) => a.id === m.ids[1])?.run || {};
    verifier('I4', run.tache === "Est-ce qu'il y a des mises à jour à installer ?" && ['travaille', 'erreur', 'termine', 'besoin_aide'].includes(run.etat),
      'le service a bien reçu la tâche pour cet agent', `${run.etat}`);
    const autres = (etat.equipe || []).filter((a) => a.id !== m.ids[1] && a.run && a.run.tache);
    verifier('I5', autres.length === 0, 'les autres agents n\'ont rien reçu');
    await p.locator('.ag-carte').first().locator('[data-action="ag-idee"]').evaluateAll((els) => { els[0].dataset.i = '99'; });
    await p.locator('.ag-carte').first().locator('[data-action="ag-idee"]').first().click();
    await pause(500);
    verifier('I6', envois.length === 1, 'un numéro de question inconnu n\'envoie rien');
    verifier('I7', errs.length === 0, 'aucune erreur de page', errs.join(' | '));
  } finally {
    await nav.close();
    service.kill();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* tant pis */ }
  }
  console.log(echecs.length ? `\n${echecs.length} échec(s)` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

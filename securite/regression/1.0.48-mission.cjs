// Régression 1.0.48 — la mission d'équipe sur la page Agents (Playwright + Chromium).
//
//   node securite/regression/1.0.48-mission.cjs
//
// L'essai copie src/ dans un dossier temporaire et y lance le service simulé sur des ports libres, avec un FAUX modèle
// (aucun réseau : la fonction qui interroge le modèle est remplacée par des réponses écrites ici, dont des textes
// hostiles), puis l'arrête à la fin. Parcours sur téléphone (390 px) et PC (1280 px) : le bouton « Mission d'équipe »
// et son post-it, une mission toute prête, les phases qui avancent, les notes, la réponse commune, annuler, effacer, les
// cartes des membres pendant la mission ; aucune erreur de page, aucun débordement, cibles tactiles de 44 px, textes
// hostiles affichés comme du texte. Puis le cerveau pas prêt, l'écran de la tour (?affichage=1) et le mode démo.
// Captures : /tmp/claude-0/-home-claude/8265bc49-c243-51a4-b64a-2883052e063d/scratchpad/mission48/ (ou YDZ_CAPTURES).
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const net = require('net');
const path = require('path');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.env.YDZ_CAPTURES || '/tmp/claude-0/-home-claude/8265bc49-c243-51a4-b64a-2883052e063d/scratchpad/mission48';
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const EVITER = [8787, 8788, 8789, 8792, 8795, 8796, 8797];
function portLibre() {
  return new Promise((res, rej) => {
    const s = net.createServer();
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => (EVITER.includes(p) ? portLibre().then(res, rej) : res(p))); });
    s.on('error', rej);
  });
}

// Le lanceur : le service simulé, avec un faux modèle qui répond après un court instant (les phases se voient).
const LANCEUR = String.raw`
import sys, time
BASE = sys.argv[1]
sys.path.insert(0, BASE + "/lib")
from ydz import agents as AG, sim
for nom, port in zip(("forge", "vault", "pulse"), sys.argv[3:6]):
    sim.PROFILES[nom]["port"] = int(port)

def faux(self, messages, reglages):
    systeme, demande = messages[0]["content"], messages[-1]["content"]
    time.sleep(4.0 if "rapporteur" in systeme else 1.5)     # la synthèse dure assez pour être vue (état poussé ~2 s)
    if "rapporteur" in systeme:
        return "Tout va bien sur la tour, Justin.\nLa température est de 49 °C.\n<b>gras</b> <img src=x onerror=alert(1)>"
    if "Pixel" in systeme:
        return "OUTIL: shell\nYDZ OS est à jour <script>alert(1)</script>."
    if "Scout" in systeme:
        return "RIEN"
    return "La tour va bien : 49 °C."

AG.Cerveau.interroger = faux
AG.Agents.ollama_installe = lambda self: True
sim.run(BASE, int(sys.argv[2]), False, "normal")
`;

async function mesurer(p) {
  return p.evaluate(() => {
    const hors = [...document.querySelectorAll('.agents-vue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.right > innerWidth + 1; }).length;
    return { deborde: document.documentElement.scrollWidth > innerWidth + 1 || document.querySelector('main')?.scrollWidth > innerWidth + 1, hors };
  });
}
async function cibles(p, selecteur) {
  return p.evaluate((sel) => [...document.querySelectorAll(sel)].filter((e) => e.offsetParent).map((e) => { const r = e.getBoundingClientRect(); return Math.min(r.width, r.height); }), selecteur);
}
const texteDe = (p, sel) => p.evaluate((s) => document.querySelector(s)?.textContent || '', sel);

(async () => {
  fs.mkdirSync(CAPTURES, { recursive: true });
  const [PORT, P1, P2, P3] = [await portLibre(), await portLibre(), await portLibre(), await portLibre()];
  const B = `http://127.0.0.1:${PORT}`;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-mission48-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  const lanceur = path.join(tmp, 'lanceur.py');
  fs.writeFileSync(lanceur, LANCEUR);
  const service = spawn('python3', ['-I', lanceur, path.join(tmp, 'src'), String(PORT), String(P1), String(P2), String(P3)], { stdio: 'ignore' });
  let pret = false;
  for (let i = 0; i < 60 && !pret; i++) { await pause(500); try { pret = (await fetch(B + '/api/ping')).ok; } catch { /* pas encore */ } }
  if (!pret) { console.log('ÉCHEC le service simulé ne répond pas'); service.kill(); process.exit(1); }
  const api = async (corps) => {
    const r = await fetch(B + '/api/agents', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corps) });
    const t = await r.text();
    try { return JSON.parse(t); } catch { return { statut: r.status, brut: t.slice(0, 200) }; }
  };
  const etatAgents = async () => (await fetch(B + '/api/agents')).json();
  const nav = await chromium.launch();
  const errs = [];
  const page = async (largeur, hauteur) => {
    const ctx = await nav.newContext({ viewport: { width: largeur, height: hauteur }, deviceScaleFactor: 2 });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(`${largeur}px : ${x.message}`));
    return p;
  };
  try {
    // ================================================================================= téléphone 390 px
    const p = await page(390, 844);
    await p.goto(B + '/#/agents'); await p.waitForSelector('.ag-mission-btn'); await pause(800);
    const bouton = await p.evaluate(() => {
      const b = document.querySelector('.ag-mission-btn'), r = b.getBoundingClientRect();
      return { h: r.height, w: r.width, bandes: b.querySelectorAll('.ag-postit i').length, texte: b.textContent, avantScene: Boolean(b.compareDocumentPosition(document.querySelector('.ag-scene')) & Node.DOCUMENT_POSITION_FOLLOWING), haut: r.top };
    });
    verifier('M1', bouton.h >= 44 && bouton.bandes === 3 && /Mission d'équipe/.test(bouton.texte) && bouton.avantScene,
      'bouton « Mission d\'équipe » en haut de la page, post-it à 3 bandes (une par agent)', `${Math.round(bouton.h)} px, ${bouton.bandes} bandes`);
    await p.screenshot({ path: path.join(CAPTURES, 'tel-1-bouton.png') });
    await p.click('.ag-mission-btn');
    await p.waitForSelector('.ag-mission-form textarea');
    const prets = await p.$$eval('[data-action="ag-mission-prete"]', (e) => e.map((x) => x.textContent.trim()));
    verifier('M2', prets.length === 3 && await p.isVisible('text=Qu\'est-ce que l\'équipe doit faire ?') && await p.isVisible('text=Lancer pour toute l\'équipe'),
      'un appui ouvre le champ, trois missions toutes prêtes et « Lancer pour toute l\'équipe »', prets.join(' | '));
    await p.click('[data-action="ag-mission-prete"] >> nth=0');
    await pause(300);
    const valeur = await p.inputValue('.ag-mission-form textarea');
    verifier('M3', valeur === 'Fais le point complet sur la tour.', 'une mission toute prête remplit le champ', valeur);
    const tailles = await cibles(p, '.ag-mission-lanceur button');
    const mesure1 = await mesurer(p);
    verifier('M4', Math.min(...tailles) >= 44 && !mesure1.deborde && mesure1.hors === 0, 'téléphone : cibles de 44 px au moins, aucun débordement', `${Math.min(...tailles)} px`);
    await p.screenshot({ path: path.join(CAPTURES, 'tel-2-champ.png') });
    await p.click('[data-action="ag-mission-lancer"]');
    await p.waitForSelector('.ag-mission');
    const phase1 = await texteDe(p, '.ag-mission-phase');
    verifier('M5', /Réunion devant le tableau/.test(phase1) && !(await p.$('.ag-mission-lanceur')), 'mission lancée : « Réunion devant le tableau », le bouton laisse place à la carte', phase1);
    await p.screenshot({ path: path.join(CAPTURES, 'tel-3-reunion.png'), fullPage: false });
    await p.waitForFunction(() => /Chacun fait sa part/.test(document.querySelector('.ag-mission-phase')?.textContent || ''), null, { timeout: 15000 });
    const cartes = await p.evaluate(() => [...document.querySelectorAll('.ag-carte')].map((c) => ({ mission: c.classList.contains('en-mission'), champ: Boolean(c.querySelector('.ag-tache-champ')), idees: Boolean(c.querySelector('.ag-idees')), badge: /En mission d'équipe/.test(c.textContent), retirer: Boolean(c.querySelector('[data-action="ag-supprimer"]')) })));
    verifier('M6', cartes.length === 3 && cartes.every((c) => c.mission && c.badge && !c.champ && !c.idees && !c.retirer),
      'pendant la mission : chaque carte d\'agent dit « En mission d\'équipe », sans champ de tâche ni questions ni « Retirer »', JSON.stringify(cartes[0]));
    const refus = await api({ action: 'tache', id: (await etatAgents()).equipe[0].id, tache: 'x' });
    verifier('M7', refus.code === 'mission', 'le service refuse aussi une tâche individuelle à un membre', refus.erreur);
    await p.locator('.ag-mission').screenshot({ path: path.join(CAPTURES, 'tel-4-travail.png') });
    await p.waitForFunction(() => /rédige la réponse commune/.test(document.querySelector('.ag-mission-phase')?.textContent || ''), null, { timeout: 30000 });
    const synth = await texteDe(p, '.ag-mission-phase');
    verifier('M8', /Docteur rédige la réponse commune/.test(synth), 'phase de synthèse : « Docteur rédige la réponse commune »', synth);
    await p.waitForFunction(() => /Mission accomplie/.test(document.querySelector('.ag-mission-phase')?.textContent || ''), null, { timeout: 20000 });
    await pause(400);
    const fin = await p.evaluate(() => {
      const c = document.querySelector('.ag-mission'), rep = c.querySelector('.ag-mission-reponse p');
      return { notes: [...c.querySelectorAll('.ag-membre-note')].map((x) => x.textContent), reponse: rep?.textContent || '', ws: rep ? getComputedStyle(rep).whiteSpace : '',
        lignes: rep ? Math.round(rep.getBoundingClientRect().height / parseFloat(getComputedStyle(rep).lineHeight)) : 0,
        balises: c.querySelectorAll('b img, img, script, .ag-membre-note b, .ag-mission-reponse b').length, effacer: Boolean(c.querySelector('[data-action="ag-mission-effacer"]')),
        annuler: Boolean(c.querySelector('[data-action="ag-mission-annuler"]')), etats: [...c.querySelectorAll('.ag-membre')].map((x) => x.className) };
    });
    verifier('M9', fin.notes.length === 3 && fin.notes[0] === 'La tour va bien : 49 °C.' && fin.notes[1] === '(rien à signaler)' && /YDZ OS est à jour/.test(fin.notes[2]) && !/OUTIL/.test(fin.notes[2]),
      'les notes de chacun s\'affichent (« RIEN » devient « rien à signaler », la ligne OUTIL n\'apparaît pas)', fin.notes.join(' | '));
    verifier('M10', /Tout va bien sur la tour, Justin\./.test(fin.reponse) && fin.ws === 'pre-line' && fin.lignes >= 3,
      'réponse commune mise en valeur, retours à la ligne gardés', `${fin.ws}, ${fin.lignes} lignes`);
    verifier('M11', fin.balises === 0 && /‹b›gras‹\/b›/.test(fin.reponse) && /‹script›/.test(fin.notes[2]),
      'textes hostiles du modèle : affichés comme du texte, aucune balise créée');
    verifier('M12', fin.effacer && !fin.annuler, 'après : « Effacer » (plus « Annuler »)');
    const apres = await p.evaluate(() => [...document.querySelectorAll('.ag-carte')].map((c) => ({ champ: Boolean(c.querySelector('.ag-tache-champ input')), res: c.querySelector('.ag-resultat p')?.textContent || '' })));
    verifier('M13', apres.every((c) => c.champ) && apres[0].res === 'La tour va bien : 49 °C.', 'après la mission : chaque carte montre sa note et retrouve son champ de tâche', apres[0].res);
    const m2 = await mesurer(p);
    verifier('M14', !m2.deborde && m2.hors === 0, 'téléphone : aucun débordement avec la carte de mission');
    await p.locator('.ag-mission').screenshot({ path: path.join(CAPTURES, 'tel-5-accomplie.png') });
    await p.click('[data-action="ag-mission-effacer"]');
    await p.waitForSelector('.ag-mission', { state: 'detached', timeout: 5000 });
    const apresEffacer = await etatAgents();
    verifier('M15', apresEffacer.mission === null && apresEffacer.equipe.every((a) => a.run.etat === 'en_attente' && !('mission' in a.run)) && await p.isVisible('.ag-mission-btn'),
      '« Effacer » : la carte disparaît, les agents sont en attente, le bouton revient');
    // une mission écrite à la main, puis annulée pendant le travail
    await p.click('.ag-mission-btn');
    await p.fill('.ag-mission-form textarea', 'Vérifie <img src=x onerror="window.__xss=1"> les disques');
    await p.click('[data-action="ag-mission-lancer"]');
    await p.waitForFunction(() => /Chacun fait sa part/.test(document.querySelector('.ag-mission-phase')?.textContent || ''), null, { timeout: 15000 });
    const demande = await texteDe(p, '.ag-mission-demande');
    await p.click('[data-action="ag-mission-annuler"]');
    await p.waitForFunction(() => /Annulée/.test(document.querySelector('.ag-mission .pastille')?.textContent || ''), null, { timeout: 5000 });
    const annulee = await etatAgents();
    verifier('M16', annulee.mission.etat === 'annulee' && annulee.equipe.every((a) => a.run.etat === 'en_attente' && !('mission' in a.run)) && await p.isVisible('[data-action="ag-mission-effacer"]'),
      '« Annuler la mission » : mission annulée, membres en attente, « Effacer » proposé', annulee.mission.etat);
    verifier('M17', /‹img src=x onerror=”window.__xss=1”›/.test(demande) && !(await p.evaluate(() => window.__xss)) && !(await p.$('.ag-mission img')),
      'une demande hostile est nettoyée par le service et affichée comme du texte', demande);
    await p.locator('.ag-mission').screenshot({ path: path.join(CAPTURES, 'tel-6-annulee.png') });
    await p.click('[data-action="ag-mission-effacer"]');
    await p.waitForSelector('.ag-mission', { state: 'detached', timeout: 5000 }); await p.context().close();

    // ================================================================================= PC 1280 px
    const pc = await page(1280, 860);
    await pc.goto(B + '/#/agents'); await pc.waitForSelector('.ag-mission-btn'); await pause(600);
    await pc.click('.ag-mission-btn'); await pc.click('[data-action="ag-mission-prete"] >> nth=1');
    await pause(200);
    await pc.click('[data-action="ag-mission-lancer"]');
    await pc.waitForFunction(() => /Chacun fait sa part/.test(document.querySelector('.ag-mission-phase')?.textContent || ''), null, { timeout: 15000 });
    await pc.screenshot({ path: path.join(CAPTURES, 'pc-1-travail.png') });
    // écran de la tour pendant la mission : la page d'accueil (scène) se charge sans erreur
    const tour = await page(1280, 720);
    await tour.goto(B + '/?affichage=1'); await pause(2500);
    await tour.screenshot({ path: path.join(CAPTURES, 'tour-affichage.png') }); await tour.context().close();
    verifier('P1', !errs.some((e) => e.startsWith('1280px')), 'écran de la tour (?affichage=1) pendant une mission : aucune erreur de page');
    await pc.waitForFunction(() => /Mission accomplie/.test(document.querySelector('.ag-mission-phase')?.textContent || ''), null, { timeout: 40000 });
    await pause(300);
    const mpc = await mesurer(pc);
    const colonnes = await pc.evaluate(() => getComputedStyle(document.querySelector('.ag-membres')).gridTemplateColumns.split(' ').length);
    verifier('P2', !mpc.deborde && mpc.hors === 0 && colonnes >= 2, 'PC 1280 px : membres sur plusieurs colonnes, aucun débordement', `${colonnes} colonnes`);
    await pc.screenshot({ path: path.join(CAPTURES, 'pc-2-accomplie.png') });
    await pc.locator('.ag-mission').screenshot({ path: path.join(CAPTURES, 'pc-3-carte.png') }); await pc.context().close();
    const eff = await api({ action: 'mission_effacer' }); if (!eff.ok) console.log('(effacer :', JSON.stringify(eff), ')');

    // ================================================================================= cerveau pas prêt
    const np = await page(390, 844);
    await np.route('**/api/agents', async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const r = await route.fetch(); const j = await r.json();
      j.cerveau = { ...j.cerveau, mode: 'local', online_actif: false, ollama_installe: false };
      return route.fulfill({ response: r, json: j });
    });
    await np.goto(B + '/#/agents'); await np.waitForSelector('.ag-mission-btn'); await pause(800);
    await np.click('.ag-mission-btn', { force: true }); await pause(400);
    const np1 = await np.evaluate(() => ({ dis: document.querySelector('.ag-mission-btn').getAttribute('aria-disabled'), txt: document.querySelector('.ag-mission-btn small').textContent, form: Boolean(document.querySelector('.ag-mission-form')) }));
    verifier('N1', np1.dis === 'true' && /Ollama/.test(np1.txt) && !np1.form, 'cerveau pas prêt : le bouton l\'explique (Ollama) au lieu d\'ouvrir le champ', np1.txt);
    await np.locator('.ag-mission-lanceur').screenshot({ path: path.join(CAPTURES, 'tel-7-cerveau-absent.png') }); await np.context().close();

    // ================================================================================= mode démo
    const d = await page(390, 844);
    await d.goto(B + '/?demo=1#/agents'); await d.waitForSelector('.ag-mission-btn'); await pause(900);
    await d.click('.ag-mission-btn');
    await d.fill('.ag-mission-form textarea', 'Point <img src=x onerror="window.__xss=1"> démo');
    await d.click('[data-action="ag-mission-lancer"]');
    await d.waitForSelector('.ag-mission');
    const etats = new Set();
    for (let i = 0; i < 90; i++) {
      etats.add((await texteDe(d, '.ag-mission-phase')).trim());
      if ([...etats].some((x) => /Mission accomplie/.test(x))) break;
      await pause(500);
    }
    const dm = await d.evaluate(() => ({ demande: document.querySelector('.ag-mission-demande').textContent, img: document.querySelectorAll('.ag-mission img').length, xss: window.__xss, notes: document.querySelectorAll('.ag-membre-note').length, rep: document.querySelector('.ag-mission-reponse p')?.textContent || '' }));
    const vues = [...etats].join(' → ');
    verifier('Z1', /Réunion devant le tableau/.test(vues) && /Chacun fait sa part/.test(vues) && /rédige la réponse commune/.test(vues) && /Mission accomplie/.test(vues),
      'démo : la mission simulée passe par les quatre phases', vues);
    verifier('Z2', dm.img === 0 && !dm.xss && /<img/.test(dm.demande) && dm.notes >= 2 && /Tout va bien/.test(dm.rep),
      'démo : notes, réponse commune ; une demande hostile (non nettoyée en démo) reste du texte', `${dm.notes} notes`);
    await d.locator('.ag-mission').screenshot({ path: path.join(CAPTURES, 'demo-accomplie.png') });
    // démo : moins de deux agents libres (Docteur travaille déjà en démo ; on retire Pixel) → le bouton l'explique
    await d.click('[data-action="ag-mission-effacer"]'); await pause(400);
    // 1.0.73 : retirer un agent qui a une mémoire demande un second geste (tenir le bouton 2 secondes)
    const retrait = d.evaluate(async () => { const api = await import('/js/api.js'); const eq = (await api.lire('/api/agents')).equipe; await api.agir('/api/agents', { action: 'supprimer', id: eq.find((a) => a.nom === 'Pixel').id }); });
    const tenir = await Promise.race([d.waitForSelector('[data-tenir]', { timeout: 8000 }).catch(() => null), retrait.then(() => null)]);
    if (tenir) { const b = await tenir.boundingBox(); await d.mouse.move(b.x + b.width / 2, b.y + b.height / 2); await d.mouse.down(); await pause(2300); await d.mouse.up(); }
    await retrait;
    await d.waitForFunction(() => document.querySelector('.ag-mission-btn')?.getAttribute('aria-disabled') === 'true', null, { timeout: 8000 }).catch(() => {});
    const dz = await d.evaluate(() => ({ dis: document.querySelector('.ag-mission-btn').getAttribute('aria-disabled'), txt: document.querySelector('.ag-mission-btn small').textContent }));
    verifier('Z3', dz.dis === 'true' && /deux agents libres/.test(dz.txt), 'démo : moins de deux agents libres, le bouton l\'explique', dz.txt);
    await d.locator('.ag-mission-lanceur').screenshot({ path: path.join(CAPTURES, 'demo-pas-assez.png') }); await d.context().close();
    // démo : ?mission=1 lance une mission dès l'ouverture (pour montrer la scène sans tour)
    const d2 = await page(1280, 720);
    await d2.goto(B + '/?demo=1&mission=1#/agents'); await d2.waitForSelector('.ag-mission', { timeout: 10000 });
    await pause(7500);
    const d2p = await texteDe(d2, '.ag-mission-phase');
    verifier('Z4', /Chacun fait sa part|Réunion/.test(d2p), 'démo ?mission=1 : une mission démarre toute seule', d2p);
    await d2.screenshot({ path: path.join(CAPTURES, 'demo-pc-mission.png') });

    verifier('Z5', errs.length === 0, 'aucune erreur de page (téléphone, PC, écran de la tour, démo)', errs.join(' | '));
  } finally {
    await nav.close();
    service.kill();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* tant pis */ }
  }
  console.log(echecs.length ? `\n${echecs.length} échec(s)` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

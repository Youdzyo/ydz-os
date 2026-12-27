// Régression 1.0.55 — dans un vrai navigateur : le bouton haut-parleur des Bureaux et le dialogue du tableau d'honneur.
//
//   node securite/regression/1.0.55-bureaux-sons-trophees.cjs
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.49-donnees.cjs, mode nuit coupé), jamais ydzd --sim. Un
// faux AudioContext (posé avant le chargement) compte les contextes créés : aucun avant un geste. Vérifie : bruitages
// éteints par défaut, bouton allumé / éteint et gardé sur l'appareil, aucun contexte audio sans geste, le tableau
// d'honneur s'ouvre d'un appui dans la scène (12 trophées depuis la 1.0.72), une mémoire de trophées corrompue ne casse rien, la page défile
// toujours sur la scène (touch-action), aucune erreur de page, aucune requête nouvelle.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

const SERVICE = String.raw`
import json, os, socket, subprocess, sys
sys.path.insert(0, os.path.join(sys.argv[1], "lib"))
sys.dont_write_bytecode = True
class F:
    returncode, stdout, stderr, pid = 0, b"", b"", 0
    def wait(self, *a, **k): return 0
    def communicate(self, *a, **k): return b"", b""
    def poll(self): return 0
subprocess.run = subprocess.Popen = lambda *a, **k: F()
from ydz import auth, config, majydz, paquet, sauvegarde, visiteur
from ydz.daemon import serve
from ydz.node import Node
from ydz.sim import SimSystem
t = sys.argv[2]
paquet.SAUVEGARDES, paquet.JOURNAL, majydz.DOSSIER = t + "/sv", t + "/paquets.log", t + "/maj"
sauvegarde.DOSSIER_TMP = t + "/sauvegarde-tmp"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
s = SimSystem("forge", sys.argv[1])
n = Node(s, config.Config(*config.parse_conf("noeuds=forge,vault\nrole=forge\n")), sys.argv[1])
# 1.0.50 : sans mode nuit, sinon l'écran de la tour dessine l'horloge de nuit (essais lancés la nuit)
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False))
n.local.open = False
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
sys.stdin.read()
srv.shutdown()
`;


// le point du décor (x, y) à l'écran, d'après la place du canvas (la scène garde les proportions 1536 × 1024)
const versEcran = (p, x, y) => p.evaluate(([x, y]) => {
  const c = document.querySelector('.bureaux-canvas canvas'), r = c.getBoundingClientRect();
  const k = Math.min(r.width / 1536, r.height / 1024);
  return [r.left + (r.width - 1536 * k) / 2 + x * k, r.top + (r.height - 1024 * k) / 2 + y * k];
}, [x, y]);
const FAUX_AC = () => {
  window.__contextes = 0;
  class P { constructor() { this.value = 0; } setValueAtTime() {} linearRampToValueAtTime() {} exponentialRampToValueAtTime() {} setTargetAtTime() {} }
  class N { constructor() { this.gain = new P(); this.frequency = new P(); this.Q = new P(); this.playbackRate = new P(); } connect() {} disconnect() {} start() {} stop() {} }
  window.AudioContext = class { constructor() { window.__contextes++; this.state = 'running'; this.currentTime = 0; this.sampleRate = 8000; this.destination = {}; }
    createGain() { return new N(); } createOscillator() { return new N(); } createBiquadFilter() { return new N(); } createBufferSource() { return new N(); }
    createBuffer(c, n) { return { getChannelData: () => new Float32Array(n) }; } resume() { return Promise.resolve(); } suspend() { return Promise.resolve(); } close() {} };
  window.webkitAudioContext = window.AudioContext;
};

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-sons55-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const nav = await chromium.launch();
  const errs = [], requetes = new Set();
  try {
    for (const [nom, vue] of [['pc', { width: 1280, height: 860 }], ['telephone', { width: 390, height: 844 }]]) {
      const ctx = await nav.newContext({ viewport: vue, hasTouch: nom === 'telephone', isMobile: nom === 'telephone' });
      await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
      await ctx.addInitScript(FAUX_AC);
      if (nom === 'telephone') await ctx.addInitScript(() => { try { if (!sessionStorage.getItem('t55')) { sessionStorage.setItem('t55', '1'); localStorage.setItem('ydz_bureaux_trophees', '{"g":{"premiere-tache":"<img src=x onerror=window.__xss=1>"},"c":"x'); } } catch {} });
      const p = await ctx.newPage();
      p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
      p.on('request', (r) => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/')) requetes.add(r.method() + ' ' + u.pathname); });
      const billet = (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' }, body: '{}' })).json()).billet;
      await p.goto(`${B}/?billet=${billet}&affichage=1&page=0`);
      await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
      await p.goto(B + '/#/agents');
      await p.waitForSelector('.bureaux-canvas canvas', { timeout: 15000 });
      await pause(2500);
      const tap = async (x, y) => { let [cx, cy] = await versEcran(p, x, y);
        // 1.0.56 : la page Agents est plus longue (missions programmées) : le point visé doit être dans la fenêtre
        const h = p.viewportSize().height;
        // 1.0.74 : le bas de la fenêtre du téléphone est pris par le menu (et la rangée de favoris) : on ne vise jamais dessous
        if (cy < 0 || cy > h * 0.7) { await p.evaluate((dy) => { (document.scrollingElement || document.documentElement).scrollBy(0, dy); document.querySelectorAll('main, .contenu, .page').forEach((e) => e.scrollBy && e.scrollBy(0, dy)); }, cy - h / 2); await pause(300); [cx, cy] = await versEcran(p, x, y); } if (nom === 'telephone') await p.touchscreen.tap(cx, cy); else await p.mouse.click(cx, cy); };
      if (nom === 'pc') {
        let b = await p.evaluate(() => { const e = document.querySelector('[data-action="ag-sons"]'); return { la: !!e, presse: e?.getAttribute('aria-pressed'), cle: localStorage.getItem('ydz_bureaux_sons'), ctx: window.__contextes,
          voisin: !!e && !!document.querySelector('[data-action="ag-plein"]') && Math.abs(e.getBoundingClientRect().top - document.querySelector('[data-action="ag-plein"]').getBoundingClientRect().top) < 2,
          taille: e ? Math.round(e.getBoundingClientRect().width) : 0, toucher: getComputedStyle(document.querySelector('.bureaux-canvas canvas')).touchAction }; });
        verifier('B1', b.la && b.presse === 'false' && b.cle === null && b.ctx === 0 && b.voisin && b.taille >= 44 && b.toucher === 'auto',
          'bruitages éteints par défaut, bouton de 44 px à côté du plein écran, aucun contexte audio, la scène laisse défiler la page', JSON.stringify(b));
        await p.click('[data-action="ag-sons"]');
        await pause(400);
        b = await p.evaluate(() => ({ presse: document.querySelector('[data-action="ag-sons"]').getAttribute('aria-pressed'), cle: localStorage.getItem('ydz_bureaux_sons'), ctx: window.__contextes }));
        verifier('B2', b.presse === 'true' && b.cle === '1' && b.ctx === 1, 'un appui sur le haut-parleur : allumés (pendant ce geste, un contexte audio), gardés sur l\'appareil', JSON.stringify(b));
        await p.reload();
        await p.waitForSelector('.bureaux-canvas canvas', { timeout: 15000 });
        await pause(2000);
        b = await p.evaluate(() => ({ presse: document.querySelector('[data-action="ag-sons"]').getAttribute('aria-pressed'), ctx: window.__contextes }));
        verifier('B3', b.presse === 'true' && b.ctx === 0, 'rechargée : toujours allumés, mais aucun contexte audio tant qu\'il n\'y a pas de geste', JSON.stringify(b));
        await tap(1440, 760);                                    // un appui sur le chat (dans son panier, ou à côté)
        await pause(300);
        b = await p.evaluate(() => ({ ctx: window.__contextes }));
        verifier('B4', b.ctx === 1, 'le premier geste crée le contexte audio', JSON.stringify(b));
        await p.click('[data-action="ag-sons"]');
        await pause(300);
        b = await p.evaluate(() => ({ presse: document.querySelector('[data-action="ag-sons"]').getAttribute('aria-pressed'), cle: localStorage.getItem('ydz_bureaux_sons') }));
        verifier('B5', b.presse === 'false' && b.cle === '0', 'second appui : coupés, gardé', JSON.stringify(b));
      }
      await tap(1112, 879);                                       // le tableau d'honneur
      await pause(700);
      const d = await p.evaluate(() => { const dl = document.querySelector('.dlg-trophees'); return { la: !!dl, n: dl ? dl.querySelectorAll('.trophee').length : 0, gagnes: dl ? dl.querySelectorAll('.trophee.gagne').length : -1,
        img: dl ? dl.querySelectorAll('img').length : -1, noms: dl ? [...dl.querySelectorAll('.trophee.gagne b')].map((x) => x.textContent) : [], xss: window.__xss || 0, titre: dl ? dl.querySelector('h2')?.textContent : '', large: dl ? Math.round(dl.getBoundingClientRect().width) : 0, vw: innerWidth }; });
      verifier(nom === 'pc' ? 'B6' : 'B7', d.la && d.n === 12 && !d.noms.includes('Premier coup de main') && d.noms.every((x) => ['Tout est à jour', 'Bureaux pleins'].includes(x)) && d.img === 0 && !d.xss && d.titre === "Tableau d'honneur" && d.large <= d.vw,
        `${nom} : un appui sur le tableau d'honneur ouvre la liste (12 trophées depuis la 1.0.72 ; gagnés : seulement ce que dit le hub simulé${nom === 'telephone' ? ', mémoire corrompue ignorée' : ''})`, JSON.stringify(d));
      await p.keyboard.press('Escape');
      await ctx.close();
    }
    const nouvelles = [...requetes].filter((r) => /troph|son|honneur|audio/i.test(r));
    verifier('B8', nouvelles.length === 0, 'aucune requête nouvelle (les trophées ne lisent que /api/etat)', [...requetes].join(', '));
    verifier('B9', errs.length === 0, 'aucune erreur de page', errs.join(' | '));
  } catch (ex) {
    verifier('B0', false, 'essai interrompu', ex.message);
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* tant pis */ }
  }
  console.log(echecs.length ? `\n${echecs.length} échec(s)` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

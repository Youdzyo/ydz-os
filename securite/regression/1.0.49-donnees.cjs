// Régression 1.0.49 — interface face à des données hostiles (quatrième audit : G3-01, G3-09, G3-10, G3-14).
//
//   node securite/regression/1.0.49-donnees.cjs
//
// Un hub simulé est monté en mémoire sur un port libre (comme 1.0.49-durcissement.cjs) ; l'écran de la tour passe par le
// vrai chemin du kiosque (billet, cookie). Le navigateur reçoit des réponses MODIFIÉES : météo, identifiants de nœud et de
// tâche, identifiant d'app, adresse « site officiel » en javascript:, nom de fichier de paquet. Vérifie qu'aucun élément ni
// attribut n'est créé par ces données, qu'aucun lien javascript: n'apparaît, que les vraies données s'affichent toujours,
// qu'une adresse « #/… » mal encodée ne fait plus d'erreur de page et que la démonstration n'efface plus le jeton de session.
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
const XSS = '<img src=x data-xss=1 onerror=window.__xss=1>';
const ATTR = (n) => `zz" data-xssattr=${n} x="`;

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

const SONDE = () => ({
  actifs: [...document.querySelectorAll('[data-xss],[data-xssattr],img[src="x"]')].map((e) => e.outerHTML.slice(0, 120)),
  js: [...document.querySelectorAll('[href],[src]')].filter((e) => /^\s*javascript:/i.test(e.getAttribute('href') || e.getAttribute('src') || '')).map((e) => e.outerHTML.slice(0, 120)),
  xss: window.__xss || 0,
  texte: document.body.innerText,
});

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-donnees49-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const nav = await chromium.launch();
  const errs = [];
  try {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 800 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    // --- données hostiles : flux d'événements coupé (l'interface lit /api/etat), réponses modifiées au passage
    await ctx.route('**/api/events', (r) => r.abort());
    await ctx.route('**/api/etat', async (route) => {
      const rep = await route.fetch();
      const e = await rep.json();
      e.affichage = e.affichage || {};
      e.affichage.meteo = { ville: 'Toulouse' + XSS, texte: 'Couvert', icone: 'cloud', temp: XSS, ressenti: XSS, vent: XSS, humidite: XSS, maj: 1,
        heures: [{ h: XSS, temp: XSS, icone: 'sun', pluie: XSS }], jours: [{ date: '2026-12-03', min: XSS, max: XSS, icone: 'sun' }] };
      e.noeuds.push({ nom: ATTR(1), connu: false, role: 'pulse' });
      e.taches = [{ id: ATTR(2), noeud: ATTR(3), etat: 'en_cours', titre: 'Installation témoin', journal: ['ligne'], type: 'app', debut: 1 }];
      return route.fulfill({ response: rep, json: e });
    });
    await ctx.route('**/api/apps', async (route) => {
      const rep = await route.fetch();
      const a = await rep.json();
      const autre = (a.catalogue || []).find((x) => x.id !== 'minecraft' && x.categorie !== 'Jeux'); if (autre) autre.id = ATTR(4);
      const mc = (a.catalogue || []).find((x) => x.id === 'minecraft'); if (mc) mc.details = Object.assign({}, mc.details || {}, { site: 'javascript:window.__xss=7' });
      return route.fulfill({ response: rep, json: a });
    });
    await ctx.route('**/api/apps/minecraft', async (route) => {
      const rep = await route.fetch();
      const a = await rep.json();
      a.details = Object.assign({}, a.details || {}, { site: 'javascript:window.__xss=7' });
      return route.fulfill({ response: rep, json: a });
    });
    await ctx.route('**/api/maj/**', (r) => (r.request().method() === 'GET' ? r.continue() : r.abort()));
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(x.message));
    const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' }, body: '{}' })).json()).billet;

    // 1. écran de la tour, page « maison » (météo)
    await p.goto(`${B}/?billet=${await billet()}&affichage=1&page=1`);
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    // (la page « maison » montre la carte météo, la page « tour » la mini-météo : dans les deux cas, du texte)
    await p.waitForFunction(() => document.body.innerText.includes('<img src=x data-xss'), null, { timeout: 12000 }).catch(() => {});
    await pause(500);
    let r = await p.evaluate(SONDE);
    verifier('D1', !r.actifs.length && !r.xss && r.texte.includes('<img src=x data-xss'),
      'météo hostile (température, ressenti, vent, humidité, heures, min/max, pluie) : affichée comme du texte, aucun élément créé', r.actifs.join(' | ') || r.texte.slice(0, 160).replace(/\n/g, ' '));
    // 2. interface : accueil, réseau, stockage, réglages (identifiants de nœud), activité (identifiants de tâche)
    const vues = ['/', '/#/reseau', '/#/stockage', '/#/reglages/alimentation', '/#/reglages/badges', '/#/reglages/diagnostic', '/#/apps', '/#/apps/minecraft'];
    const trouves = [];
    for (const v of vues) {
      await p.goto(B + v);
      await pause(1800);
      r = await p.evaluate(SONDE);
      if (r.actifs.length || r.js.length || r.xss) trouves.push(`${v} : ${r.actifs.concat(r.js).join(' | ')}`);
      if (v === '/') {
        await p.click('button.activite').catch(() => {});
        await pause(600);
        const d = await p.evaluate(SONDE);
        if (d.actifs.length || d.xss) trouves.push(`activité : ${d.actifs.join(' | ')}`);
        verifier('D2', d.texte.includes('Installation témoin'), 'témoin : le dialogue Activité montre la tâche');
        await p.keyboard.press('Escape');
      }
    }
    verifier('D3', trouves.length === 0, 'identifiants hostiles (nœud, tâche, app) et site en javascript: : aucun attribut, aucun lien créé', trouves.join(' || '));
    const fiche = await p.evaluate(() => ({ site: !!document.querySelector('a.lien-site'), titre: document.body.innerText.includes('Conseillé sur') }));
    verifier('D4', fiche.titre && !fiche.site, 'fiche Minecraft : affichée, sans le lien « site officiel » en javascript:', JSON.stringify(fiche));
    // 3. nom de fichier d'un paquet
    await p.goto(B + '/#/reglages/mises-a-jour');
    await pause(1500);
    const nom = 'ydz-1.0.48<img src=x data-xss=9 onerror=window.__xss=9><style>.dlg-pied .btn.plein{position:fixed;inset:0;opacity:.01}</style>.zip';
    await p.setInputFiles('input[data-fichier="paquet"]', { name: nom, mimeType: 'application/zip', buffer: Buffer.from('PK\x05\x06' + '\0'.repeat(18)) });
    await pause(800);
    r = await p.evaluate(() => ({ img: !!document.querySelector('.dialogue img'), style: !!document.querySelector('.dialogue style'), xss: window.__xss || 0,
      texte: (document.querySelector('.dialogue') || {}).innerText || '' }));
    verifier('D5', !r.img && !r.style && !r.xss && r.texte.includes('ydz-1.0.48<img'), 'nom de fichier du paquet : affiché tel quel dans le dialogue, rien d\'injecté', JSON.stringify({ img: r.img, style: r.style }));
    await p.keyboard.press('Escape');
    // 4. adresse mal encodée, démonstration et jeton
    errs.length = 0;
    await p.goto(B + '/#/apps/%E0%A4%A');
    await pause(1200);
    verifier('D6', !errs.some((x) => /URI malformed/.test(x)), 'adresse #/apps/%E0%A4%A : plus d\'erreur « URI malformed »', errs.join(' | '));
    await p.evaluate(() => sessionStorage.setItem('ydz_jeton', 'jeton-temoin'));
    await p.goto(B + '/?demo=1');
    await pause(2000);
    await p.goto(B + '/');
    await pause(800);
    const jeton = await p.evaluate(() => sessionStorage.getItem('ydz_jeton'));
    verifier('D7', jeton === 'jeton-temoin', 'une visite de ?demo=1 n\'efface plus le jeton de session', String(jeton));
    verifier('D8', errs.length === 0, 'aucune erreur de page', errs.join(' | '));
  } catch (ex) {
    verifier('D0', false, 'essai interrompu', ex.message);
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* tant pis */ }
  }
  console.log(echecs.length ? `\n${echecs.length} échec(s)` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

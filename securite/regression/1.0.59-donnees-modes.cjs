// Régression 1.0.59 — données 4G et modes en un bouton : boutons de mode, pastille, panneau des données, textes échappés,
// téléphone 390 px.
//
//   node securite/regression/1.0.59-donnees-modes.cjs
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.49-donnees.cjs : mode nuit et rapport du matin coupés),
// jamais ydzd --sim. L'écran de la tour passe par le vrai chemin du kiosque (billet, cookie). Vérifie :
//   * accueil (écran tactile, 1280 px) : quatre boutons de mode ; « Cinéma » ouvre le dialogue « ce que ça change » (texte du
//     démon), la durée choisie arrive au démon ; pastille du mode actif avec le temps restant ; « Normal » remet tout ;
//   * texte de mode hostile (réponse modifiée au passage) affiché comme du texte ;
//   * Réglages › Données 4G : compteur, forfait (dialogue, enregistré par le démon), barre, mode économie (démon compris),
//     bandeau « économie » sur les autres pages, note honnête sur le trafic local, inventaire ;
//   * palette : « Mode Nuit » ouvre le dialogue du mode ;
//   * téléphone (390 px, démonstration) : accueil et panneau des données sans débordement, boutons ≥ 44 px ;
//   * aucune erreur de page.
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

const SERVICE = String.raw`
import json, os, socket, subprocess, sys, time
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
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
n.local.open = False
n.hub.fan.hottest = 50.0
n.hub.musique.agir({"action": "regler", "allumee": True})
d = n.hub.donnees
d.mesurer()
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
import threading
def boucle():
    while True:
        try:
            n.hub.fan.hottest = 50.0
            d.mesurer()
            if n.events.listeners:
                n.events.publish("etat", n.hub.snapshot(n.status()))
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(1)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
sys.stdin.read()
srv.shutdown()
`;

const SONDE = () => ({
  actifs: [...document.querySelectorAll('[data-xss],img[src="x"]')].map((e) => e.outerHTML.slice(0, 120)),
  xss: window.__xss || 0,
  texte: document.body.innerText,
});
const DEBORDE = (largeur) => ({
  large: document.documentElement.scrollWidth,
  deborde: [...document.querySelectorAll('main *, .dialogue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > largeur + 1; })
    .map((e) => e.className && typeof e.className === 'string' ? e.className.slice(0, 40) : e.tagName).slice(0, 6),
});

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-donnees59-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const etat = async () => (await fetch(B + '/api/etat', { headers: ECRAN })).json();
  const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: ECRAN, body: '{}' })).json()).billet;
  const nav = await chromium.launch();
  const errs = [];
  try {
    // ============================================================== 1. écran tactile de la tour : accueil, modes
    let ctx = await nav.newContext({ viewport: { width: 1280, height: 800 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    let p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('tactile : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}#/accueil`);
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await p.waitForSelector('.bande-modes', { timeout: 10000 }).catch(() => {});
    let r = await p.evaluate(() => ({
      boutons: [...document.querySelectorAll('.bande-modes .bm-btn')].map((b) => b.dataset.mode),
      pastille: !!document.querySelector('.bande-modes .pastille-mode'),
      hauteurs: [...document.querySelectorAll('.bande-modes .bm-btn')].map((b) => Math.round(b.getBoundingClientRect().height)),
    }));
    verifier('M1', r.boutons.join() === 'nuit,absent,cinema,travail,vacances,normal' /* 1.0.63 : + Travail, Vacances */ && !r.pastille && r.hauteurs.every((h) => h >= 44),
      'accueil : quatre boutons de mode (Nuit, Absent, Cinéma, Normal), pas de pastille en mode normal', JSON.stringify(r));
    await p.click('[data-cle="mb-cinema"]');
    await p.waitForSelector('.dlg-mode', { timeout: 5000 }).catch(() => {});
    r = await p.evaluate(() => ({ t: document.querySelector('.dlg-mode')?.innerText || '' }));
    verifier('M2', /Notifications non critiques en attente 3 h au plus/.test(r.t) && /Ventilateur en « Silence »/.test(r.t) && /Écran éteint/.test(r.t),
      'Cinéma : le dialogue dit exactement ce que le mode change (texte du démon)', r.t.slice(0, 160).replace(/\n/g, ' | '));
    await p.click('.dlg-mode [data-action="mode-duree"][data-v="3h"]');
    await p.click('.dlg-mode [data-action="mode-activer"]');
    await pause(1500);
    let e = await etat();
    r = await p.evaluate(() => ({ pastille: document.querySelector('.bande-modes .pastille-mode')?.innerText || '', actif: document.querySelector('.bm-btn.actif')?.dataset.mode,
      change: document.querySelector('[data-cle="mode-change"]')?.innerText || '' }));
    verifier('M3', e.mode.actif === 'cinema' && e.mode.duree === '3h' && e.mode.reste_s > 3 * 3600 - 60 && e.musique.allumee === false
      && e.ventilo.mode === 'silence' && /Mode Cinéma/.test(r.pastille) && /encore 2 h 5\d|encore 3 h 00/.test(r.pastille) && r.actif === 'cinema' && /Écran éteint/.test(r.change),
      'Cinéma 3 h : démon (musique coupée, ventilateur Silence), pastille avec le temps restant, bouton actif', JSON.stringify({ pastille: r.pastille, mode: e.mode.actif }));
    await p.click('[data-cle="mb-normal"]');
    await pause(1500);
    e = await etat();
    r = await p.evaluate(() => ({ pastille: !!document.querySelector('.bande-modes .pastille-mode') }));
    verifier('M4', e.mode.actif === 'normal' && e.musique.allumee === true && e.ventilo.mode === 'equilibre' && !r.pastille,
      '« Normal » : tout revient (musique, ventilateur), la pastille disparaît');
    await ctx.close();

    // ============================================================== 2. texte hostile (réponse modifiée au passage)
    ctx = await nav.newContext({ viewport: { width: 1280, height: 800 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    await ctx.route('**/api/events', (rt) => rt.abort());
    await ctx.route('**/api/etat', async (route) => {
      const rep = await route.fetch();
      const j = await rep.json();
      j.mode = { ...j.mode, actif: 'nuit', fin: Math.floor(Date.now() / 1000) + 3000, duree: '1h', change: ['Musique ' + XSS] };
      j.donnees = { ...j.donnees, interface: 'eth0' + XSS, eco: { ...j.donnees.eco, actif: true, par: XSS }, forfait: { go: XSS, jour: 3 },
        periode: { ...j.donnees.periode, pourcent: 50 } };
      return route.fulfill({ response: rep, json: j });
    });
    await ctx.route('**/api/mode', async (route) => {          // A59-09 : textes fixes lus sur GET /api/mode
      if (route.request().method() !== 'GET') return route.continue();
      const rep = await route.fetch();
      const j = await rep.json();
      j.modes = (j.modes || []).map((m) => ({ ...m, change: ['Texte ' + XSS] }));
      return route.fulfill({ response: rep, json: j });
    });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('hostile : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}#/accueil`);
    await p.waitForSelector('.bande-modes .pastille-mode', { timeout: 10000 }).catch(() => {});
    await p.click('[data-cle="mb-absent"]').catch(() => {});
    await pause(500);
    r = await p.evaluate(SONDE);
    verifier('X1', !r.actifs.length && !r.xss && r.texte.includes('Texte <img src=x data-xss') && r.texte.includes('Musique <img src=x data-xss')
      && /Économie de données/.test(r.texte), 'textes de mode et de données hostiles : affichés comme du texte, rien d\'injecté', r.actifs.join(' | '));
    await p.keyboard.press('Escape');
    await p.goto(`${B}/#/reseau`);
    await p.waitForSelector('[data-cle="r-donnees"]', { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(SONDE);
    verifier('A59-10', !r.actifs.length && !r.xss && r.texte.includes('(<img src=x data-xss'), 'page Réseau : forfait hostile affiché comme du texte (esc)', r.actifs.join(' | '));
    await ctx.close();
    const etatBrut = await etat();
    const modeBrut = await (await fetch(B + '/api/mode', { headers: ECRAN })).json();
    verifier('A59-09', !('modes' in etatBrut.mode) && !('durees' in etatBrut.mode) && modeBrut.modes?.length === 6 /* 1.0.63 : 6 modes */,
      '/api/etat sans les listes fixes des modes ; l\'interface les lit sur GET /api/mode (dialogue M2 et X1)');

    // ============================================================== 3. Réglages › Données 4G
    ctx = await nav.newContext({ viewport: { width: 1280, height: 800 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('données : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}#/reglages/donnees`);
    await p.waitForSelector('[data-cle="dn-compteur"]', { timeout: 10000 }).catch(() => {});
    await p.waitForSelector('.dn-inv li[data-cle]', { timeout: 10000 }).catch(() => {});   // GET /api/donnees arrivé
    r = await p.evaluate(() => ({ t: document.querySelector('[data-cle="dn-compteur"]')?.innerText || '', portee: document.querySelector('[data-cle="dn-portee"]')?.innerText || '',
      inv: document.querySelectorAll('.dn-inv li').length }));
    verifier('D1', /Aujourd'hui/.test(r.t) && /Indique ton forfait/.test(r.t) && /trafic local/.test(r.portee) && /pas celui de toute la maison/.test(r.portee)
      && /eth0/.test(r.portee) && r.inv >= 10, 'panneau : compteur, invitation au forfait, note honnête (trafic local compté), inventaire', r.portee.slice(0, 90));
    await p.click('[data-action="dn-forfait"]');
    await p.waitForSelector('.dialogue [data-champ="go"]', { timeout: 5000 });
    await p.fill('.dialogue [data-champ="go"]', '100');
    await p.fill('.dialogue [data-champ="jour"]', '12');
    await p.click('.dialogue [data-action="dn-forfait-ok"]');
    await pause(1200);
    e = await etat();
    r = await p.evaluate(() => ({ f: document.querySelector('[data-cle="dn-forfait"]')?.innerText || '', barre: !!document.querySelector('[data-cle="dn-forfait"] .jauge') }));
    verifier('D2', e.donnees.forfait.go === 100 && e.donnees.forfait.jour === 12 && /sur 100 Go/.test(r.f) && r.barre,
      'forfait : enregistré par le démon (100 Go, le 12), barre affichée', r.f.replace(/\n/g, ' | ').slice(0, 120));
    await p.click('[data-cle="dn-eco"] [data-action="dn-auto80"]');
    await pause(1200);
    r = await p.evaluate(() => ({ t: document.querySelector('[data-cle="dn-eco"]')?.innerText || '', forcer: !!document.querySelector('[data-cle="dn-auto80-local"]') }));
    e = await etat();
    verifier('A59-03', e.donnees.eco.auto80 === true && e.donnees.eco.auto80_effectif === false && r.forcer && /inclut le réseau local/.test(r.t),
      'économie auto à 80 % sur eth0 : sans effet, l\'interface dit pourquoi et propose de la forcer', r.t.replace(/\n/g, ' ').slice(0, 160));
    await p.click('[data-cle="dn-eco"] [data-action="dn-auto80"]');
    await pause(800);
    await p.click('[data-cle="dn-eco"] [data-action="dn-eco"]');
    await pause(1200);
    e = await etat();
    r = await p.evaluate(() => ({ bandeau: document.querySelector('[data-cle="bandeau-eco"]')?.innerText || '', cad: document.querySelector('[data-cle="dn-cadence"]')?.innerText || '' }));
    verifier('D3', e.donnees.eco.actif === true && e.reseau_maison.controle.effectif_min === 1440 && /Économie de données/.test(r.bandeau) && /une fois par jour/.test(r.cad),
      'économie allumée : démon (contrôle une fois par jour), bandeau discret, cadence expliquée', r.cad.replace(/\n/g, ' ').slice(0, 140));
    await p.goto(`${B}/#/reseau`);
    await p.waitForSelector('[data-cle="r-donnees"]', { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(() => ({ b: !!document.querySelector('[data-cle="bandeau-eco"]'), c: document.querySelector('[data-cle="r-donnees"]')?.innerText || '' }));
    verifier('D4', r.b && /Données 4G/i.test(r.c) && /Économie/.test(r.c), 'page Réseau : bandeau « économie » et résumé des données', r.c.replace(/\n/g, ' ').slice(0, 100));
    await p.goto(`${B}/#/reglages/donnees`);
    await p.waitForSelector('[data-action="dn-cadence"][data-v="360"]', { timeout: 8000 });
    await p.click('[data-cle="dn-eco"] [data-action="dn-eco"]');
    await pause(1000);
    await p.click('[data-action="dn-cadence"][data-v="360"]');
    await pause(1000);
    e = await etat();
    verifier('D5', e.donnees.eco.actif === false && e.reseau_maison.controle.intervalle_min === 360 && e.reseau_maison.controle.effectif_min === 360,
      'économie éteinte, cadence « 6 h » enregistrée par le démon');
    // palette
    await p.keyboard.press('Control+k');
    await p.waitForSelector('.palette-champ', { timeout: 5000 });
    await p.fill('.palette-champ', 'mode nuit');
    await pause(300);
    await p.keyboard.press('Enter');
    await p.waitForSelector('.dlg-mode', { timeout: 5000 }).catch(() => {});
    r = await p.evaluate(() => document.querySelector('.dlg-mode')?.innerText || '');
    verifier('P0', /Mode Nuit/.test(r) && /Minuteurs et réveils sonnent quand même/.test(r), 'palette : « Mode Nuit » ouvre son dialogue', r.slice(0, 80).replace(/\n/g, ' | '));
    await ctx.close();

    // ============================================================== 4. téléphone (390 px, démonstration)
    ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('téléphone : ' + x.message));
    await p.goto(`${B}/?demo=1#/accueil`);
    await p.waitForSelector('.bande-modes .pastille-mode', { timeout: 15000 }).catch(() => {});
    await pause(600);
    r = await p.evaluate(() => ({ h: [...document.querySelectorAll('.bm-btn')].map((b) => Math.round(b.getBoundingClientRect().height)),
      pastille: document.querySelector('.bande-modes .pastille-mode')?.innerText || '' }));
    let o = await p.evaluate(DEBORDE, 390);
    verifier('T1', o.large <= 390 && !o.deborde.length && r.h.length === 6 /* 1.0.63 : 6 modes */ && r.h.every((x) => x >= 44) && /Mode Cinéma/.test(r.pastille),
      'accueil à 390 px (démonstration, mode Cinéma actif) : rien ne déborde, boutons ≥ 44 px, pastille', JSON.stringify({ o, r }));
    await p.goto(`${B}/?demo=1#/reglages/donnees`);
    await p.waitForSelector('[data-cle="dn-forfait"]', { timeout: 15000 }).catch(() => {});
    await pause(600);
    r = await p.evaluate(() => ({ f: document.querySelector('[data-cle="dn-forfait"]')?.innerText || '', barres: document.querySelectorAll('.dn-histo rect').length,
      cibles: [...document.querySelectorAll('[data-action="dn-cadence"], [data-action="dn-eco-debit"], .inter')].map((b) => Math.round(b.getBoundingClientRect().height)) }));
    o = await p.evaluate(DEBORDE, 390);
    verifier('T2', o.large <= 390 && !o.deborde.length && /62 %/.test(r.f) && r.barres === 30 && r.cibles.every((x) => x >= 40),
      'panneau des données à 390 px : forfait à 62 %, 30 jours, rien ne déborde', JSON.stringify({ o, f: r.f.slice(0, 60), barres: r.barres, cibles: r.cibles }));
    await ctx.close();
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
  }
  verifier('Z1', !errs.length, 'aucune erreur de page', errs.join(' | '));
  console.log(`\n${echecs.length} échec(s)`);
  process.exit(echecs.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });

// Régression 1.0.63 — vie quotidienne : rappels, lever de soleil, modes Vacances et Travail, morceau en cours.
//
//   node securite/regression/1.0.63-quotidien.cjs [dossier des captures]
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.57-horloge.cjs), jamais ydzd --sim ; nuit et rapport du
// matin coupés (pages prévisibles), assistant marqué « fait ». L'écran de la tour passe par le vrai chemin du kiosque
// (billet, cookie). Un faux AudioContext compte les contextes et les oscillateurs. Vérifie :
//   * panneau « Rappels » à 390 px et sur PC (démonstration) : liste, état vide, éditeur, rien ne déborde, cibles ≥ 44 px,
//     un rappel « une semaine sur deux » ajouté au doigt ;
//   * écran de la tour (vrai démon) : une carte de rappel apparaît à l'heure, avec sa sonnerie courte (Web Audio, une fois),
//     nom hostile affiché comme du texte ; « Fait » la retire ici et dans le démon ;
//   * lever de soleil : état de début (presque noir) et de fin (lumière claire) ; un appui l'arrête (vrai démon) ;
//   * sélecteur de modes avec Vacances (date de retour) et Travail (durées) à 390 px ;
//   * carte du morceau en cours sur l'écran de la tour, par-dessus le cadre photo ;
//   * aucune erreur de page.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.argv[2] || '';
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
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
import threading
def boucle():
    while True:
        try:
            n.hub.horloge.tick()
            n.hub.quotidien.tick()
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

const FAUX_AC = () => {
  window.__contextes = 0; window.__oscillateurs = 0;
  class P { constructor() { this.value = 0; } setValueAtTime() {} linearRampToValueAtTime() {} exponentialRampToValueAtTime() {} setTargetAtTime() {} cancelScheduledValues() {} }
  class N { constructor() { this.gain = new P(); this.frequency = new P(); this.Q = new P(); this.playbackRate = new P(); } connect() {} disconnect() {} start() {} stop() {} }
  window.AudioContext = class { constructor() { window.__contextes++; this.state = 'running'; this.sampleRate = 8000; this.destination = {}; this.t0 = performance.now(); }
    get currentTime() { return (performance.now() - this.t0) / 1000; }
    createGain() { return new N(); } createOscillator() { window.__oscillateurs++; return new N(); } createBiquadFilter() { return new N(); } createBufferSource() { return new N(); }
    createBuffer(c, n) { return { getChannelData: () => new Float32Array(n) }; } resume() { this.state = 'running'; return Promise.resolve(); } suspend() { this.state = 'suspended'; return Promise.resolve(); } close() {} };
  window.webkitAudioContext = window.AudioContext;
};

async function capture(p, nom) {
  if (!CAPTURES) return;
  fs.mkdirSync(CAPTURES, { recursive: true });
  await p.screenshot({ path: path.join(CAPTURES, nom) });
}
// Les cibles visibles d'un conteneur plus petites que 44 px (interrupteurs mis à part : leur zone fait 44 px)
const petitesCibles = (sel) => [...document.querySelectorAll(`${sel} button, ${sel} input`)].filter((e) => e.offsetParent && !e.classList.contains('inter'))
  .map((e) => { const b = e.getBoundingClientRect(); return { c: (e.className || e.type || '').toString().slice(0, 30), t: (e.textContent || '').trim().slice(0, 16), w: Math.round(b.width), h: Math.round(b.height) }; })
  .filter((x) => x.h < 44 || x.w < 44);

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-quotidien63-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const poster = async (route, corps) => (await fetch(B + route, { method: 'POST', headers: ECRAN, body: JSON.stringify(corps) })).json();
  const lireApi = async (route) => (await fetch(B + route, { headers: ECRAN })).json();
  const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: ECRAN, body: '{}' })).json()).billet;
  const nav = await chromium.launch();
  const errs = [];
  const contexte = async (o = {}) => {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, ...o });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    await ctx.addInitScript(FAUX_AC);
    return ctx;
  };
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const pret = (p) => p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
  try {
    // ============================================================== 1. panneau « Rappels » (téléphone, démonstration)
    let ctx = await contexte(TEL);
    let p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('téléphone : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal&rappels=1`);
    await pret(p);
    await p.waitForSelector('.dlg-rappels', { timeout: 8000 });
    await pause(500);
    let r = await p.evaluate((f) => {
      const dlg = document.querySelector('.dlg-rappels').getBoundingClientRect();
      return { lignes: [...document.querySelectorAll('.qr-ligne b')].map((b) => b.textContent), large: document.documentElement.scrollWidth, dlg: Math.round(dlg.width),
        deborde: [...document.querySelectorAll('.dlg-rappels *')].filter((e) => e.getBoundingClientRect().right > 391).length,
        petits: (new Function(`return (${f})`)())('.dlg-rappels'), texte: document.querySelector('.dlg-rappels').innerText };
    }, petitesCibles.toString());
    verifier('Q1', r.lignes.includes('Poubelle jaune') && r.lignes.includes('Arroser les plantes') && r.lignes.includes('Dentiste') && /une semaine sur deux/.test(r.texte)
      && /Le 31 de chaque mois/.test(r.texte) && r.large <= 390 && r.dlg <= 390 && !r.deborde && !r.petits.length,
      'téléphone (390 px) : récurrents et rendez-vous listés, descriptions lisibles, rien ne déborde, cibles ≥ 44 px', JSON.stringify({ l: r.lignes, petits: r.petits }).slice(0, 220));
    await capture(p, 'rappels-telephone.png');
    await p.tap('[data-action="qr-nouveau"]');
    await pause(300);
    await p.fill('[data-champ="ed_nom"]', 'Poubelle verte');
    await p.tap('[data-action="qr-freq"][data-v="2semaines"]');
    await pause(200);
    // le jour d'aujourd'hui est déjà coché à l'ouverture : un jeudi, toucher « jeu » le décocherait (l'essai échouait chaque jeudi)
    if (!(await p.evaluate(() => document.querySelector('[data-action="qr-jour"][data-j="jeu"]').getAttribute('aria-pressed') === 'true'))) await p.tap('[data-action="qr-jour"][data-j="jeu"]');
    await p.tap('[data-action="qr-annonce"][data-v="son"]');
    await pause(200);
    r = await p.evaluate((f) => ({ large: document.documentElement.scrollWidth, petits: (new Function(`return (${f})`)())('.qr-editeur'),
      deborde: [...document.querySelectorAll('.qr-editeur *')].filter((e) => e.getBoundingClientRect().right > 391).length }), petitesCibles.toString());
    verifier('Q2', r.large <= 390 && !r.deborde && !r.petits.length, 'éditeur à 390 px : icônes, heure, répétition, jours, annonce : rien ne déborde, cibles ≥ 44 px', JSON.stringify(r).slice(0, 200));
    await capture(p, 'rappels-telephone-editeur.png');
    await p.tap('[data-action="qr-enregistrer"]');
    await pause(700);
    r = await p.evaluate(() => [...document.querySelectorAll('.qr-ligne')].map((l) => l.innerText.replace(/\n/g, ' ')));
    verifier('Q3', r.some((t) => /Poubelle verte/.test(t) && /jeudi.*une semaine sur deux/i.test(t)), 'rappel « une semaine sur deux » ajouté au doigt', r.join(' | ').slice(0, 200));
    await ctx.close();

    // état vide
    ctx = await contexte(TEL);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('vide : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal&rappels=1&rappels_vide=1`);
    await pret(p);
    await p.waitForSelector('.dlg-rappels', { timeout: 8000 });
    r = await p.evaluate(() => ({ vide: !!document.querySelector('.qr-vide'), lignes: document.querySelectorAll('.qr-ligne').length, boutons: !!document.querySelector('[data-action="qr-nouveau"]') && !!document.querySelector('[data-action="qr-nouveau-date"]') }));
    verifier('Q4', r.vide && !r.lignes && r.boutons, 'état vide : explication et deux boutons (rappel, rendez-vous)', JSON.stringify(r));
    await ctx.close();

    // PC
    ctx = await contexte();
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('PC : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal&carte=1&rappels=1`);
    await pret(p);
    await p.waitForSelector('.dlg-rappels', { timeout: 8000 });
    await p.click('[data-action="qr-modifier"][data-id="d1a2b3c4"]');
    await pause(500);
    r = await p.evaluate(() => ({ nom: document.querySelector('[data-champ="ed_nom"]')?.value, freq: document.querySelector('.qr-freq .actif')?.textContent, jours: [...document.querySelectorAll('.qr-editeur .hz-jours .actif')].map((b) => b.getAttribute('aria-label')),
      large: document.documentElement.scrollWidth }));
    verifier('Q5', r.nom === 'Poubelle jaune' && r.freq === 'Une semaine sur deux' && r.jours.join() === 'mardi' && r.large <= 1280, 'PC : l\'éditeur reprend le rappel (nom, « une semaine sur deux », mardi)', JSON.stringify(r));
    await capture(p, 'rappels-pc.png');
    await p.click('[data-action="fermer"]');
    await pause(400);
    r = await p.evaluate(() => ({ cartes: [...document.querySelectorAll('.bande-rappels .rappel-carte b')].map((b) => b.textContent), puce: !!document.querySelector('[data-action="rappels-ouvrir"]') }));
    verifier('Q6', r.cartes.includes('Poubelle jaune') && r.puce, 'accueil (PC) : la carte en attente et la puce « Rappels »', JSON.stringify(r));
    await p.click('.bande-rappels [data-action="rappel-fait"]');
    await pause(500);
    r = await p.evaluate(() => document.querySelectorAll('.bande-rappels .rappel-carte').length);
    verifier('Q7', r === 0, 'accueil : « Fait » retire la carte', r);
    await ctx.close();

    // ============================================================== 2. écran de la tour (vrai démon) : carte, sonnerie courte, « Fait »
    ctx = await contexte({ viewport: { width: 1280, height: 720 } });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('tour : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}&affichage=1&page=0`);
    await pret(p);
    await pause(800);
    const avant = await p.evaluate(() => window.__oscillateurs);
    // rappel réglé pour la minute qui vient (le démon décide de l'heure : on vise la prochaine minute de la tour)
    const h0 = await lireApi('/api/horloge');
    const heure = new Date((h0.heure + 60) * 1000).toTimeString().slice(0, 5);
    const cree = await poster('/api/quotidien', { action: 'regler', nom: 'Arroser ' + XSS, heure, icone: 'plante', frequence: 'jour', annonce: 'son' });
    verifier('T1', cree.ok && cree.rappels?.[0]?.nom.startsWith('Arroser ‹img'), 'démon : rappel créé, nom hostile neutralisé (‹ ›), 40 caractères', cree.rappels?.[0]?.nom);
    await p.waitForSelector('.rappels-ecran .rappel-carte', { timeout: 80000 }).catch(() => {});
    await pause(1500);
    r = await p.evaluate(() => {
      const b = document.querySelector('.rappels-ecran .rc-fait');
      const box = b?.getBoundingClientRect();
      const dessus = box ? document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) : null;
      return { texte: document.querySelector('.rappels-ecran')?.innerText || '', haut: Math.round(box?.height || 0), dessus: !!dessus?.closest('.rc-fait'), xss: window.__xss || 0,
        actifs: document.querySelectorAll('[data-xss]').length, osc: window.__oscillateurs };
    });
    verifier('T2', r.texte.includes('Arroser ‹img') && !r.actifs && !r.xss && r.haut >= 56 && r.dessus, 'écran de la tour : la carte apparaît à l\'heure, nom en texte, « Fait » grand et cliquable', JSON.stringify(r).slice(0, 180));
    verifier('T3', r.osc > avant && r.osc - avant <= 6, 'sonnerie courte synthétisée une fois (quelques notes, pas une sonnerie de réveil)', `${avant} -> ${r.osc}`);
    await pause(2500);
    const osc2 = await p.evaluate(() => window.__oscillateurs);
    verifier('T4', osc2 === r.osc, 'la sonnerie courte ne se répète pas aux états suivants', `${r.osc} -> ${osc2}`);
    await p.click('.rappels-ecran .rc-fait');
    await pause(1200);
    const q = await lireApi('/api/quotidien');
    r = await p.evaluate(() => document.querySelectorAll('.rappels-ecran .rappel-carte').length);
    verifier('T5', r === 0 && Array.isArray(q.cartes) && q.cartes.length === 0, '« Fait » : la carte disparaît de l\'écran et du démon', JSON.stringify({ ecran: r, demon: q.cartes }));

    // lever de soleil réel : réveil dans 29 minutes avec 30 minutes de lumière -> en cours (tout début)
    const hr = new Date((h0.heure + 29 * 60 + 90) * 1000).toTimeString().slice(0, 5);
    await poster('/api/horloge', { action: 'reveil_regler', heure: hr, nom: 'Debout', aube: 30 });
    await p.waitForSelector('.aube', { timeout: 8000 }).catch(() => {});
    await pause(800);
    r = await p.evaluate(() => {
      const a = document.querySelector('.aube');
      if (!a) return null;
      return { chaude: Number(getComputedStyle(a, '::before').opacity), claire: Number(getComputedStyle(a, '::after').opacity), anim: getComputedStyle(a, '::before').animationName };
    });
    const hz = await lireApi('/api/horloge');
    verifier('T6', r && hz.aube && r.anim === 'aube-chaude' && r.chaude < 0.2 && r.claire === 0, 'lever de soleil réel (30 min) : voile plein écran, tout début presque noir (animation CSS, opacité seule)', JSON.stringify({ r, aube: hz.aube }));
    await p.mouse.click(640, 300);
    await pause(1200);
    const hz2 = await lireApi('/api/horloge');
    r = await p.evaluate(() => !!document.querySelector('.aube'));
    verifier('T7', !r && hz2.aube === null && hz2.reveils.some((x) => x.aube === 30 && x.actif), 'un appui arrête le lever de soleil (écran et démon) ; le réveil reste réglé', JSON.stringify({ voile: r, aube: hz2.aube }));
    await ctx.close();

    // ============================================================== 3. lever de soleil : début, mi-course, fin (démonstration, écran de la tour)
    const opacites = async (q) => {
      ctx = await contexte({ viewport: { width: 1280, height: 720 } });
      p = await ctx.newPage();
      p.on('pageerror', (x) => errs.push('aube : ' + x.message));
      await p.goto(`${B}/?demo=1&affichage=1&mode=nuit&aube=${q}`);
      await pret(p);
      await p.waitForSelector('.aube', { timeout: 8000 }).catch(() => {});
      await pause(700);
      return p.evaluate(() => {
        const a = document.querySelector('.aube');
        return a ? { chaude: Number(getComputedStyle(a, '::before').opacity), claire: Number(getComputedStyle(a, '::after').opacity), z: Number(getComputedStyle(a).zIndex),
          couvre: a.getBoundingClientRect().width >= 1280 && a.getBoundingClientRect().height >= 720 } : null;
      });
    };
    const debut = await opacites('debut');
    await ctx.close();
    const milieu = await opacites('1');
    await capture(p, 'lever-soleil-mi-course.png');
    await ctx.close();
    const fin = await opacites('fin');
    await ctx.close();
    verifier('S1', debut && debut.couvre && debut.chaude < 0.05 && debut.claire === 0, 'début : noir (rien d\'allumé)', JSON.stringify(debut));
    verifier('S2', milieu && milieu.chaude > 0.7 && milieu.claire < 0.2, 'mi-course : lumière chaude', JSON.stringify(milieu));
    verifier('S3', fin && fin.claire > 0.95 && fin.z >= 96, 'fin : lumière claire, par-dessus tout', JSON.stringify(fin));

    // ============================================================== 4. carte de rappel et morceau en cours (écran de la tour, démonstration)
    ctx = await contexte({ viewport: { width: 1280, height: 720 } });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('écran démo : ' + x.message));
    await p.goto(`${B}/?demo=1&affichage=1&mode=normal&carte=1&page=1&rotation=0`);
    await pret(p);
    await p.waitForSelector('.rappels-ecran', { timeout: 8000 }).catch(() => {});
    await pause(1200);
    r = await p.evaluate(() => ({ cartes: [...document.querySelectorAll('.rappels-ecran b')].map((b) => b.textContent) }));
    verifier('E1', r.cartes.includes('Poubelle jaune'), 'carte « Poubelle jaune » sur l\'écran de la tour', JSON.stringify(r));
    await capture(p, 'carte-rappel-ecran.png');
    await ctx.close();
    ctx = await contexte({ viewport: { width: 1280, height: 720 } });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('morceau : ' + x.message));
    await p.goto(`${B}/?demo=1&affichage=1&mode=normal&morceau=1&cadre=seul`);
    await pret(p);
    await p.waitForSelector('.morceau-ecran', { timeout: 8000 }).catch(() => {});
    await pause(1500);
    r = await p.evaluate(() => {
      const m = document.querySelector('.morceau-ecran');
      const box = m?.getBoundingClientRect();
      const dessus = box ? document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) : null;
      return { texte: m?.innerText || '', cadre: !!document.querySelector('.cadre, .page-photos, [data-cle^="p-photos"]'), dessus: !!dessus?.closest('.morceau-ecran'),
        pause: !!m?.querySelector('[data-action="musique-lecture"]'), larg: Math.round(box?.width || 0) };
    });
    verifier('E2', /Dimanche lent/.test(r.texte) && /Station Chill/.test(r.texte) && r.pause && r.dessus && r.larg <= 420, 'morceau en cours : titre, station, pause, par-dessus le cadre photo, discret', JSON.stringify(r));
    await capture(p, 'morceau-ecran.png');
    await ctx.close();

    // ============================================================== 5. modes Vacances et Travail (téléphone)
    ctx = await contexte(TEL);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('modes : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal#/accueil`);
    await pret(p);
    await p.waitForSelector('.bande-modes', { timeout: 8000 });
    await p.evaluate(() => document.querySelector('.bande-modes').scrollIntoView());
    await pause(300);
    r = await p.evaluate(() => ({ modes: [...document.querySelectorAll('.bm-btn')].map((b) => b.dataset.mode), large: document.documentElement.scrollWidth,
      deborde: [...document.querySelectorAll('.bande-modes *')].filter((e) => e.getBoundingClientRect().right > 391).length,
      haut: Math.min(...[...document.querySelectorAll('.bm-btn')].map((b) => b.getBoundingClientRect().height)) }));
    verifier('M1', ['nuit', 'absent', 'cinema', 'travail', 'vacances', 'normal'].every((m) => r.modes.includes(m)) && r.large <= 390 && !r.deborde && r.haut >= 44, 'six modes dont Travail et Vacances, à 390 px', JSON.stringify(r));
    await p.tap('[data-action="mode-ouvrir"][data-mode="travail"]');
    await p.waitForSelector('.dlg-mode', { timeout: 5000 });
    r = await p.evaluate(() => ({ durees: [...document.querySelectorAll('.dlg-mode .durees button')].map((b) => b.textContent), sans: /Sans limite/.test(document.querySelector('.dlg-mode').innerText) }));
    verifier('M2', r.durees.join('|') === '1 h|2 h|4 h|Jusqu\'à…' && !r.sans, 'Travail : 1 h, 2 h, 4 h ou « jusqu\'à » (jamais sans limite)', JSON.stringify(r));
    await p.tap('[data-action="mode-duree"][data-v="2h"]');
    await p.tap('[data-action="mode-activer"]');
    await pause(700);
    r = await p.evaluate(() => document.querySelector('.bande-modes .pastille-mode')?.innerText.replace(/\n/g, ' ') || '');
    verifier('M3', /Mode Travail/.test(r) && /encore 1 h 5\d|encore 2 h/.test(r), 'Travail activé pour 2 h : pastille visible', r);
    await p.evaluate(() => document.querySelector('.bande-modes').scrollIntoView());
    await capture(p, 'modes-telephone.png');
    await p.tap('.bm-btn[data-mode="vacances"]');
    await p.waitForSelector('.dlg-mode input[type="date"]', { timeout: 5000 });
    await pause(900);
    r = await p.evaluate(() => ({ min: document.querySelector('.dlg-mode input[type="date"]').min, max: document.querySelector('.dlg-mode input[type="date"]').max, texte: document.querySelector('.dlg-mode').innerText,
      large: document.documentElement.scrollWidth }));
    verifier('M4', /Alertes renforcées/.test(r.texte) && /raccourci Siri/.test(r.texte) && r.min && r.max && r.large <= 390, 'Vacances : date de retour (demain à 30 jours), alertes renforcées dites, pas depuis Siri', JSON.stringify({ min: r.min, max: r.max }));
    await capture(p, 'modes-vacances-telephone.png');
    await p.tap('[data-action="mode-activer"]');
    await pause(700);
    r = await p.evaluate(() => document.querySelector('.bande-modes .pastille-mode')?.innerText.replace(/\n/g, ' ') || '');
    verifier('M5', /Mode Vacances/.test(r) && /retour le/.test(r), 'Vacances activé : « retour le … » sur la pastille', r);
    await ctx.close();

    // A63-05 / A63-06 : libellé de Travail ; « jusqu'à » une heure à plus de 12 h : confirmation demandée
    ctx = await contexte(TEL);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('travail : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal#/accueil`);
    await pret(p);
    await p.waitForSelector('.bande-modes', { timeout: 8000 });
    r = await p.evaluate(() => document.querySelector('.bm-btn[data-mode="travail"] small')?.textContent);
    verifier('A63-06', r === 'Notifications en silence, sauf les critiques', 'libellé du mode Travail', r);
    await p.tap('.bm-btn[data-mode="travail"]');
    await p.waitForSelector('.dlg-mode', { timeout: 5000 });
    await p.tap('[data-action="mode-duree"][data-v="heure"]');
    await p.waitForSelector('.dlg-mode input[type="time"]', { timeout: 5000 });
    const loin = await p.evaluate(() => { const d = new Date(Date.now() + 13 * 3600 * 1000); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; });
    await p.fill('.dlg-mode input[type="time"]', loin);
    await p.tap('[data-action="mode-activer"]');
    await pause(600);
    r = await p.evaluate(() => ({ texte: [...document.querySelectorAll('.dialogue')].map((d) => d.innerText).join(' | '), mode: document.querySelector('.bande-modes .pastille-mode')?.innerText || '' }));
    const confirme = /soit 1[23] h/.test(r.texte) && /Jusqu'à (demain|aujourd'hui)/.test(r.texte);
    verifier('A63-05', confirme && !/Mode Travail/.test(r.mode), '« jusqu\'à » dans 13 h : confirmation demandée avant d\'activer', r.texte.slice(-120));
    await ctx.close();

    // vrai démon : la route refuse Vacances sans date, et Travail sans durée
    const v1 = await fetch(B + '/api/mode', { method: 'POST', headers: ECRAN, body: JSON.stringify({ mode: 'vacances' }) });
    const v2 = await fetch(B + '/api/mode', { method: 'POST', headers: ECRAN, body: JSON.stringify({ mode: 'travail' }) });
    verifier('M6', v1.status === 400 && v2.status === 400, 'démon : Vacances sans date de retour, Travail sans durée : refusés (400)', `${v1.status}, ${v2.status}`);
    verifier('Z1', errs.length === 0, 'aucune erreur de page', errs.join(' | '));
  } catch (ex) {
    verifier('Z0', false, 'essai interrompu', ex.stack || ex.message);
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* tant pis */ }
  }
  console.log(echecs.length ? `\n${echecs.length} échec(s)` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

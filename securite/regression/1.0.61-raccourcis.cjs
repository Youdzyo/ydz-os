// Régression 1.0.61 — Raccourcis Siri et « Parler à la tour », de bout en bout : panneau Réglages › Raccourcis Siri à
// 390 px et sur PC, création d'un jeton (montré une fois, avec son mode d'emploi), révocation, « Parler à la tour »
// (bande de l'accueil et palette de commandes), textes hostiles échappés, démonstration.
//
//   node securite/regression/1.0.61-raccourcis.cjs            (CAPTURES=<dossier> : captures d'écran en plus)
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (mode nuit et rapport du matin coupés), jamais ydzd --sim. Le
// téléphone et le PC passent par une session ouverte avec le code PIN (jeton dans sessionStorage, comme après le pavé).
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.env.CAPTURES || '';
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const XSS = '<img src=x data-xss=1 onerror=window.__xss=1>';
const PIN = '482915';
const RE_JETON = /ydzr_[A-Za-z0-9_-]{43}/;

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
from ydz import auth, config, majydz, paquet, photos, sauvegarde, visiteur
from ydz.daemon import serve
from ydz.node import Node
from ydz.sim import SimSystem
t = sys.argv[2]
paquet.SAUVEGARDES, paquet.JOURNAL, majydz.DOSSIER = t + "/sv", t + "/paquets.log", t + "/maj"
sauvegarde.DOSSIER_TMP = t + "/sauvegarde-tmp"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
photos.DOSSIER = t + "/srv/cadre-photo"
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
s = SimSystem("forge", sys.argv[1])
n = Node(s, config.Config(*config.parse_conf("noeuds=forge,vault\nrole=forge\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
n.local.open = False
n.hub.fan.hottest = 50.0
s.udp_broadcast = lambda *a: True
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
import threading
def boucle():
    while True:
        try:
            n.hub.fan.hottest = 50.0
            if n.events.listeners:
                n.events.publish("etat", n.hub.snapshot(n.status()))
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(1)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip(), "etat": n.state.path}), flush=True)
for ligne in sys.stdin:
    if ligne.strip() == "etat":
        print(json.dumps({"texte": s.files.get(n.state.path, "")}), flush=True)
srv.shutdown()
`;

const SONDE = () => ({ actifs: [...document.querySelectorAll('[data-xss],img[src="x"]')].map((e) => e.outerHTML.slice(0, 120)), xss: window.__xss || 0, texte: document.body.innerText });
const DEBORDE = (largeur) => ({
  large: document.documentElement.scrollWidth,
  deborde: [...document.querySelectorAll('main *, .dialogue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > largeur + 1; })
    .map((e) => (e.className && typeof e.className === 'string' ? e.className.slice(0, 40) : e.tagName)).slice(0, 6),
});

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-siri61-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  if (CAPTURES) fs.mkdirSync(CAPTURES, { recursive: true });
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const suivante = () => new Promise((res, rej) => { lignes.once('line', (l) => res(JSON.parse(l))); setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000); });
  const info = await suivante();
  const etatDisque = async () => { service.stdin.write('etat\n'); return (await suivante()).texte; };
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  await fetch(B + '/api/auth/pin', { method: 'POST', headers: ECRAN, body: JSON.stringify({ pin: PIN }) });
  const connexion = async () => (await (await fetch(B + '/api/auth/connexion', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pin: PIN }) })).json()).jeton;
  const jeton = await connexion();
  const J = { Authorization: `Bearer ${jeton}`, 'Content-Type': 'application/json' };
  const raccourci = (j, action = 'etat', corps = {}) => fetch(B + '/api/raccourci/' + action, { method: 'POST', headers: { Authorization: `Bearer ${j}`, 'Content-Type': 'application/json' }, body: JSON.stringify(corps) });
  const nav = await chromium.launch();
  const errs = [];
  const contexte = async (o, avecJeton) => {
    const c = await nav.newContext(o);
    await c.addInitScript((j) => { try { localStorage.setItem('ydz_assistant', 'fait'); if (j) sessionStorage.setItem('ydz_jeton', j); } catch {} }, avecJeton ? jeton : null);
    return c;
  };
  const capture = async (p, nom) => { if (CAPTURES) await p.screenshot({ path: path.join(CAPTURES, nom), fullPage: false }); };
  try {
    // ============================================================== 1. téléphone 390 px : panneau vide, création
    let ctx = await contexte({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 }, true);
    let p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('téléphone : ' + x.message));
    await p.goto(`${B}/#/reglages/raccourcis-siri`);
    await p.waitForSelector('[data-cle="rs-liste"]', { timeout: 15000 });
    let r = await p.evaluate(() => ({ t: document.querySelector('[data-cle="rs-liste"]')?.innerText || '', secu: document.querySelector('[data-cle="rs-securite"]')?.innerText || '',
      creer: !!document.querySelector('[data-action="rs-creer"]:not([disabled])') }));
    let o = await p.evaluate(DEBORDE, 390);
    verifier('T1', /Aucun raccourci/.test(r.t) && /0 sur 8/.test(r.t) && /en clair/.test(r.secu) && /http:\/\/forge\.local/.test(r.secu) && r.creer && o.large <= 390 && !o.deborde.length,
      'panneau vide à 390 px : état vide, 0 sur 8, avertissement « en clair » sur http://forge.local, bouton Créer, rien ne déborde', JSON.stringify(o));
    await p.click('[data-action="rs-creer"]');
    await p.waitForSelector('.dlg-raccourci .rs-cases', { timeout: 8000 });
    r = await p.evaluate(() => ({ coches: [...document.querySelectorAll('.rs-cases .choix-liberer.actif')].map((e) => e.dataset.id), indispo: [...document.querySelectorAll('.rs-cases .indispo')].map((e) => e.dataset.id),
      creer: document.querySelector('[data-action="rs-valider"]')?.disabled }));
    verifier('T2', r.coches.join() === 'etat,minuteur,parler' && r.indispo.join() === 'agents' && r.creer === true,
      'formulaire : « État, Minuteur, Parler » cochés par défaut, « Demander à l\'équipe » indisponible (pas de cerveau), nom requis', JSON.stringify(r));
    await p.fill('.dlg-raccourci input[data-champ="nom"]', 'iPhone de Justin');
    await p.click('.rs-cases [data-id="mode"]');
    await pause(150);
    await p.click('[data-action="rs-valider"]');
    await p.waitForSelector('.rs-jeton .rs-code', { timeout: 8000 });
    await pause(300);
    const tok = await p.evaluate(() => document.querySelector('.rs-code')?.innerText.trim());
    r = await p.evaluate(() => ({ t: document.querySelector('.rs-emploi')?.innerText || '', url: document.querySelector('.rs-url code')?.innerText || '' }));
    o = await p.evaluate(DEBORDE, 390);
    const marche = await raccourci(tok);
    const corpsMarche = await marche.json();
    verifier('T3', RE_JETON.test(tok || '') && tok.length === 48 && marche.status === 200 && /La tour va bien/.test(corpsMarche.texte)
      && /plus jamais/.test(r.t) && /Obtenir le contenu de l'URL/.test(r.t) && /Authorization/.test(r.t) && /Bearer/.test(r.t) && /POST/.test(r.t)
      && /Obtenir la valeur du dictionnaire/.test(r.t) && /Énoncer le texte/.test(r.t) && r.url === 'http://forge.local/api/raccourci/etat'
      && o.large <= 390 && !o.deborde.length,
      'jeton montré (ydzr_…, 48 caractères), il marche ; mode d\'emploi pas à pas (POST, Authorization: Bearer, JSON, dictionnaire « texte », Énoncer), URL exacte, rien ne déborde',
      JSON.stringify({ url: r.url, o }));
    await capture(p, '2-creation-jeton-telephone.png');
    await p.click('.rs-actions [data-v="parler"]');
    await pause(200);
    r = await p.evaluate(() => ({ t: document.querySelector('.rs-emploi')?.innerText || '', url: document.querySelector('.rs-url code')?.innerText || '' }));
    verifier('T4', /Dicter du texte/.test(r.t) && /Texte dicté/.test(r.t) && /Énoncer le texte/.test(r.t) && r.url.endsWith('/api/raccourci/parler'),
      'mode d\'emploi « Parler à la tour » : Dicter du texte → Obtenir le contenu de l\'URL → valeur « texte » → Énoncer le texte', r.url);
    await p.evaluate(() => document.querySelector('.rs-emploi')?.scrollTo(0, 400));
    await capture(p, '2b-mode-emploi-parler-telephone.png');
    await p.click('[data-action="rs-fini"]');
    await p.waitForSelector('.dialogue.etroit [data-action="valider"]', { timeout: 5000 });
    await p.click('.dialogue.etroit [data-action="valider"]');
    await pause(700);
    r = await p.evaluate((t) => ({ dans: document.documentElement.innerHTML.includes(t), dlg: !!document.querySelector('.dlg-raccourci'), n: document.querySelectorAll('.rs-ligne').length,
      puces: [...document.querySelectorAll('.rs-ligne .rs-puce')].map((e) => e.innerText.trim()) }), tok);
    const disque = await etatDisque();
    verifier('T6', !r.dans && !r.dlg && r.n === 1 && r.puces.join() === 'État,Modes,Minuteur,Parler' && !disque.includes(tok) && !disque.includes(tok.slice(5)),
      'après « J\'ai copié » : le jeton a quitté la page, la liste montre le raccourci et ses actions ; la tour n\'en garde que l\'empreinte', JSON.stringify(r));
    // un 2e raccourci (par l'API), puis capture de la liste
    await fetch(B + '/api/raccourcis', { method: 'POST', headers: J, body: JSON.stringify({ action: 'creer', nom: 'Montre', permissions: ['etat', 'minuteur'] }) });
    for (let i = 0; i < 3; i++) await raccourci(tok);
    await p.reload();
    await p.waitForFunction(() => document.querySelectorAll('.rs-ligne').length === 2, null, { timeout: 10000 }).catch(() => {});
    await pause(400);
    r = await p.evaluate(() => ({ n: document.querySelectorAll('.rs-ligne').length, t: document.querySelector('[data-cle="rs-liste"]')?.innerText || '' }));
    o = await p.evaluate(DEBORDE, 390);
    verifier('T7', r.n === 2 && /iPhone de Justin/.test(r.t) && /Montre/.test(r.t) && /utilisé à l'instant · 4 fois/.test(r.t) && /jamais utilisé/.test(r.t) && !RE_JETON.test(r.t) && o.large <= 390 && !o.deborde.length,
      'liste à 390 px : « iPhone de Justin » et « Montre », dernière utilisation et usages, aucun jeton, rien ne déborde', JSON.stringify({ n: r.n, o }));
    await capture(p, '1-panneau-liste-telephone.png');
    // nom hostile (créé par l'API, jamais sur une capture) : échappé, puis révoqué depuis le panneau
    const r2 = await (await fetch(B + '/api/raccourcis', { method: 'POST', headers: J, body: JSON.stringify({ action: 'creer', nom: `x ${XSS}`, permissions: ['etat'] }) })).json();
    await p.reload();
    await p.waitForFunction(() => document.querySelectorAll('.rs-ligne').length === 3, null, { timeout: 10000 }).catch(() => {});
    r = await p.evaluate(SONDE);
    verifier('T5', !r.actifs.length && !r.xss && /‹img/.test(r.texte), 'nom hostile : échappé dans la liste', r.actifs.join(' | '));
    const idMontre = r2.raccourci.id;
    await p.click(`[data-action="rs-revoquer"][data-id="${idMontre}"]`);
    await p.waitForSelector('.dialogue.etroit [data-action="valider"]', { timeout: 5000 });
    await p.click('.dialogue.etroit [data-action="valider"]');
    await pause(800);
    r = await p.evaluate(() => document.querySelectorAll('.rs-ligne').length);
    const apres = await raccourci(r2.jeton);
    verifier('T8', r === 2 && apres.status === 401, 'révocation depuis le panneau : la ligne disparaît, le jeton est refusé tout de suite', `${r} ligne, ${apres.status}`);
    // « Parler à la tour » : bande de l'accueil
    await p.goto(`${B}/#/accueil`);
    await p.reload();                                   // aucun message de la révocation ne traîne sur la capture
    await p.waitForSelector('[data-cle="bande-parler"]', { timeout: 10000 });
    await p.click('[data-cle="bande-parler"]');
    await p.waitForSelector('.dlg-parler input[data-champ="texte"]', { timeout: 5000 });
    await p.fill('.dlg-parler input[data-champ="texte"]', 'minuteur de 10 minutes pour les pâtes');
    await p.press('.dlg-parler input[data-champ="texte"]', 'Enter');
    await p.waitForSelector('.parler-reponse', { timeout: 8000 });
    await pause(300);
    r = await p.evaluate(() => document.querySelector('.parler-reponse p')?.innerText || '');
    const hz = await (await fetch(B + '/api/horloge', { headers: J })).json();
    o = await p.evaluate(DEBORDE, 390);
    verifier('P1', r === 'Minuteur « pâtes » de 10 minutes lancé.' && hz.minuteurs.length === 1 && hz.minuteurs[0].duree_s === 600 && o.large <= 390 && !o.deborde.length,
      '« Parler à la tour » (accueil, téléphone) : la phrase lance le minuteur, la réponse s\'affiche', r);
    await capture(p, '4-parler-reponse-telephone.png');
    await p.fill('.dlg-parler input[data-champ="texte"]', `${XSS} mode cinéma ne pas`);
    await p.press('.dlg-parler input[data-champ="texte"]', 'Enter');
    await pause(900);
    r = await p.evaluate(() => document.querySelector('.parler-reponse p')?.innerText || '');
    const mode = await (await fetch(B + '/api/mode', { headers: J })).json();
    const s2 = await p.evaluate(SONDE);
    verifier('P2', /^Je n'ai pas compris/.test(r) && mode.actif === 'normal' && !s2.actifs.length && !s2.xss,
      'phrase hostile (balisage, négation) : rien n\'est fait, rien d\'injecté', r);
    await ctx.close();

    // ============================================================== 2. PC : panneau, palette
    ctx = await contexte({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 }, true);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('PC : ' + x.message));
    await p.goto(`${B}/#/reglages/raccourcis-siri`);
    await p.waitForSelector('.rs-ligne', { timeout: 15000 });
    await pause(400);
    o = await p.evaluate(DEBORDE, 1440);
    r = await p.evaluate(() => !!document.querySelector('.section-lien.actif[href="#/reglages/raccourcis-siri"]'));
    verifier('C1', r && o.large <= 1440 && !o.deborde.length, 'panneau sur PC : section « Raccourcis Siri » dans les réglages, rien ne déborde', JSON.stringify(o));
    await capture(p, '3-panneau-pc.png');
    await p.keyboard.press('Control+k');
    await p.waitForSelector('.palette-champ', { timeout: 5000 });
    await p.fill('.palette-champ', 'mode cinéma pendant 3 heures');
    await pause(200);
    r = await p.evaluate(() => [...document.querySelectorAll('.palette-item .palette-nom')].map((e) => e.innerText));
    await p.keyboard.press('Enter');
    await p.waitForSelector('.parler-reponse', { timeout: 8000 });
    await pause(300);
    const rep = await p.evaluate(() => document.querySelector('.parler-reponse p')?.innerText || '');
    const mode2 = await (await fetch(B + '/api/mode', { headers: J })).json();
    verifier('C2', r[0] === 'Dire à la tour : « mode cinéma pendant 3 heures »' && rep === 'Mode Cinéma activé pour 3 heures.' && mode2.actif === 'cinema',
      'palette de commandes : « Dire à la tour : … » envoie la phrase, la réponse s\'affiche', JSON.stringify({ r: r[0], rep }));
    await capture(p, '4b-parler-palette-pc.png');
    await ctx.close();
    await fetch(B + '/api/mode', { method: 'POST', headers: J, body: JSON.stringify({ mode: 'normal' }) });

    // ============================================================== 3. écran de la tour : la création demande le code
    ctx = await contexte({ viewport: { width: 1280, height: 720 } }, false);
    const billet = (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: ECRAN, body: '{}' })).json()).billet;
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('écran : ' + x.message));
    await p.goto(`${B}/?billet=${billet}`);
    await p.waitForSelector('.coque, main', { timeout: 15000 }).catch(() => {});
    await p.goto(`${B}/#/reglages/raccourcis-siri`);
    await p.waitForSelector('[data-action="rs-creer"]', { timeout: 15000 });
    await p.click('[data-action="rs-creer"]');
    await p.waitForSelector('.dlg-raccourci input[data-champ="nom"]', { timeout: 5000 });
    await p.fill('.dlg-raccourci input[data-champ="nom"]', 'Depuis l\'écran');
    await p.click('[data-action="rs-valider"]');
    await p.waitForSelector('.dialogue.pin .pave', { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(() => ({ pave: !!document.querySelector('.dialogue.pin .pave'), sous: document.querySelector('.dialogue.pin .dlg-titres p')?.innerText || '' }));
    verifier('E1', r.pave && /même ici/.test(r.sous), 'écran de la tour : créer un raccourci demande le code PIN', JSON.stringify(r));
    await ctx.close();

    // ============================================================== 4. démonstration
    ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('démo : ' + x.message));
    await p.goto(`${B}/?demo=1#/reglages/raccourcis-siri`);
    await p.waitForSelector('.rs-ligne', { timeout: 15000 });
    r = await p.evaluate(() => ({ n: document.querySelectorAll('.rs-ligne').length, https: /https:\/\/forge\.tail1234\.ts\.net/.test(document.querySelector('[data-cle="rs-securite"]')?.innerText || '') }));
    verifier('M1', r.n === 2 && r.https, 'démonstration : deux raccourcis d\'exemple, adresse HTTPS recommandée', JSON.stringify(r));
    await ctx.close();

    // ============================================================== 5. A61-07 : raccourci de plus de 6 mois
    ctx = await contexte({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }, true);
    await ctx.route('**/api/raccourcis', async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const rep = await route.fetch();
      const j = await rep.json();
      j.raccourcis = j.raccourcis.map((x, i) => (i === 0 ? { ...x, cree: Math.floor(Date.now() / 1000) - 8 * 31 * 86400 } : x));
      return route.fulfill({ response: rep, json: j });
    });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('ancien : ' + x.message));
    await p.goto(`${B}/#/reglages/raccourcis-siri`);
    await p.waitForSelector('.rs-ligne', { timeout: 15000 });
    r = await p.evaluate(() => [...document.querySelectorAll('.rs-vieux')].map((e) => e.innerText));
    verifier('A61-07', r.length === 1 && /Créé il y a 8 mois : pense à le renouveler/.test(r[0]), 'raccourci de plus de 6 mois : mention « pense à le renouveler » (pas d\'expiration forcée)', JSON.stringify(r));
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

// Régression 1.0.65 — écran et cadre photo : galerie tactile, albums, vignettes, photo du jour, ciel animé, écran sans code.
//
//   node securite/regression/1.0.65-cadre.cjs [dossier des captures]
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.60-photos-rapport.cjs), jamais ydzd --sim : 20 photos
// fabriquées ici (dégradés), un album au nom hostile. L'écran de la tour passe par le vrai chemin du kiosque (billet,
// cookie). Photo du jour et ciel : en démonstration (photos dessinées, jamais une vraie image).
// Vérifie :
//   * galerie : écran de la tour (toucher, glisser, grille, 3 grandes images au plus dans la page à tout instant, lecture
//     seule, retour au diaporama après 60 s), téléphone 390 px (vrai glissement tactile), PC (flèches, clavier) ;
//   * albums au téléphone : créer, ranger, filtrer, choisir ce que le cadre joue, supprimer ; noms hostiles échappés ;
//   * photo du jour : après le rapport du matin, avec météo et date, sans cacher alerte, minuteur ni lever de soleil ;
//   * ciel : éteint par défaut, au plus 3 éléments animés (transform/opacity), en pause en veille et page cachée, immobile
//     si « mouvement réduit », texte lisible (contraste mesuré sur les pixels) dans toutes les phases et météos ;
//   * audit A65 : jamais une photo entière pour dessiner une grille (requêtes comptées), vignettes fabriquées par le téléphone
//     en tâche de fond et à l'envoi ; écran sans code : seulement ce que le cadre joue, ou rien ; toucher sous une alerte critique ;
//     page Sauvegarde sans l'option « photos ».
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
const HOSTILE = '<img src=x onerror=window.__xss=1>';
const PIN = '482915';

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
n.state.set("affichage", dict(n.state.get("affichage"), cadre_actif=True, cadre_seul=True, cadre_duree_s=300))
n.hub.fan.hottest = 50.0
import struct, zlib
def bloc(typ, d):
    return struct.pack(">I", len(d)) + typ + d + struct.pack(">I", zlib.crc32(typ + d) & 0xFFFFFFFF)
def image(k, l=640, h=400):
    lignes = b"".join(b"\x00" + bytes(v for x in range(l) for v in ((k * 23 + x // 4) % 256, (y // 2 + k * 40) % 256, 150)) for y in range(h))
    return photos.PNG_SIG + bloc(b"IHDR", struct.pack(">IIBBBBB", l, h, 8, 2, 0, 0, 0)) + bloc(b"IDAT", zlib.compress(lignes, 1)) + bloc(b"IEND", b"")
IDS = [n.hub.photos.ajouter(image(k))["id"] for k in range(20)]
n.hub.photos.regler_album({"creer": sys.argv[3], "photos": IDS[:3]})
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
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip(), "dossier": n.hub.photos.dossier, "ids": IDS}), flush=True)
sys.stdin.read()
srv.shutdown()
`;


async function capture(p, nom) {
  if (!CAPTURES) return;
  fs.mkdirSync(CAPTURES, { recursive: true });
  await p.screenshot({ path: path.join(CAPTURES, nom) });
}
const DEBORDE = (largeur) => [...document.querySelectorAll('main *, .dialogue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > largeur + 1 && !e.closest('.ga-puces') && !e.closest('.ga-piste'); })
  .map((e) => (typeof e.className === 'string' && e.className ? e.className.slice(0, 40) : e.tagName)).slice(0, 6);
/** Grandes images dans la page : les photos affichées (galerie, diaporama), pas les vignettes. */
const SURVEILLER = () => { window.__max = 0; const f = () => { window.__max = Math.max(window.__max, document.querySelectorAll('.ga-photo img, .cp-calque img').length); requestAnimationFrame(f); }; f(); };
const VUE = () => ({ ouverte: !!document.querySelector('.galerie > *'), courante: document.querySelector('.ga-photo.courante')?.dataset.photo || null,
  sous: document.querySelector('.ga-barre small')?.textContent || '', grandes: document.querySelectorAll('.ga-photo img').length, vignettes: document.querySelectorAll('.ga-vignette').length,
  petites: [...document.querySelectorAll('.ga-vignette img')].map((i) => i.naturalWidth), calques: document.querySelectorAll('.cp-calque').length });

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-cadre65-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp, HOSTILE], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 60000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: ECRAN, body: '{}' })).json()).billet;
  const LOIN = `http://forge.tail1234.ts.net:${info.port}`;      // la même tour, par une adresse d'accès à distance (résolue ici en 127.0.0.1)
  const nav = await chromium.launch({ args: ['--host-resolver-rules=MAP *.ts.net 127.0.0.1'] });
  // B65-02 : avant qu'un code PIN soit choisi, devant l'écran de la tour
  const sansCode = await (async () => {
    const p = await (await nav.newContext({ viewport: { width: 1280, height: 720 } })).newPage();
    await p.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    await p.goto(`${B}/?billet=${await billet()}`);
    await p.goto(`${B}/#/reglages/photos`);
    await p.waitForSelector('[data-cle="cp-galerie-ecran"] small', { timeout: 15000 });
    const t = await p.evaluate(() => document.querySelector('[data-cle="cp-galerie-ecran"] small').textContent);
    await p.context().close();
    return t;
  })();
  await fetch(B + '/api/auth/pin', { method: 'POST', headers: ECRAN, body: JSON.stringify({ pin: PIN }) });
  const jeton = (await (await fetch(B + '/api/auth/connexion', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pin: PIN }) })).json()).jeton;
  const J = { Authorization: `Bearer ${jeton}` };
  const errs = [];
  const ouvrir = async (nom, o = {}, avecJeton = false) => {
    const c = await nav.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 2, ...o });
    await c.addInitScript((j) => { try { localStorage.setItem('ydz_assistant', 'fait'); if (j) sessionStorage.setItem('ydz_jeton', j); } catch {} }, avecJeton ? jeton : null);
    const p = await c.newPage();
    p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
    p.on('console', (m) => { if (/Content Security Policy/i.test(m.text())) errs.push(`${nom} : ${m.text().slice(0, 160)}`); });
    return p;
  };
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
  const pret = (p) => p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
  const glisserSouris = async (p, x1, x2, y) => { await p.mouse.move(x1, y); await p.mouse.down(); for (let k = 1; k <= 6; k++) await p.mouse.move(x1 + ((x2 - x1) * k) / 6, y); await p.mouse.up(); };
  const glisserDoigt = async (p, x1, x2, y) => {
    const s = await p.context().newCDPSession(p);
    await s.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: x1, y }] });
    for (let k = 1; k <= 6; k++) await s.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x1 + ((x2 - x1) * k) / 6, y }] });
    await s.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  };
  /** Compte les photos entières, les vignettes lues et les vignettes envoyées depuis maintenant. */
  const compter = (p) => { const n = { photos: 0, vignettes: 0, envois: 0 }; p.on('request', (q) => { const u = new URL(q.url()).pathname;
    if (/\/api\/photos\/[0-9a-f]{32}$/.test(u)) n.photos += 1; else if (/\/vignette$/.test(u)) n[q.method() === 'POST' ? 'envois' : 'vignettes'] += 1; }); return n; };
  const regler = (corps) => fetch(B + '/api/affichage', { method: 'POST', headers: { ...J, 'Content-Type': 'application/json' }, body: JSON.stringify(corps) });
  const entrer = async (p) => { await p.goto(`${B}/?billet=${await billet()}&affichage=1`); await pret(p); await p.waitForSelector('.cp-calque.visible', { timeout: 15000 }); };
  const bouton = async (p) => { const b = await p.$('[data-action="valider"]'); await b.click(); };
  try {
    // ============================================================== 0. A65-05 : photos déjà là sans vignette
    let p = await ouvrir('tour sans vignettes');
    await entrer(p);
    await p.mouse.click(640, 360);
    await p.waitForSelector('.ga-photo.courante img', { timeout: 8000 });
    await pause(500);
    let nb = compter(p);
    await p.click('[data-ga="grille"]');
    await p.click('.ga-puces button:nth-child(1)');       // première page
    await pause(1500);
    let r = await p.evaluate(VUE);
    const neutres = await p.evaluate(() => [...document.querySelectorAll('.ga-vignette')].every((b) => b.querySelector('svg') && !b.querySelector('img')));
    const avantToucher = { ...nb };
    await p.click('.ga-vignette[data-i="5"]');
    await p.waitForSelector('.ga-photo.courante img', { timeout: 8000 });
    verifier('W1', r.vignettes === 8 && neutres && avantToucher.photos === 0 && avantToucher.vignettes === 0 && nb.envois === 0,
      'A65-05 : écran de la tour, vignettes manquantes : 8 carrés neutres, aucune photo entière demandée ; toucher un carré ouvre la photo', JSON.stringify(avantToucher));
    await p.context().close();
    verifier('B652', sansCode === "Aucun code PIN n'est choisi : n'importe qui devant l'écran peut changer ce réglage. Choisis un code pour le protéger.", 'B65-02 : sans code PIN choisi, l\'aide de la galerie dit que rien n\'est protégé', sansCode);
    // B65-01 : à distance, rien ne part tout seul ; un refus « plus de place » arrête tout pour cette ouverture de la page
    p = await ouvrir('téléphone, à distance', TEL, true);
    nb = compter(p);
    let refus = null;
    await p.route('**/vignette', (x) => (x.request().method() === 'POST' && refus ? x.fulfill(refus) : x.continue()));
    await p.goto(`${LOIN}/#/reglages/photos`);
    await p.waitForSelector('[data-action="vignettes-fabriquer"]', { timeout: 15000 });
    await pause(5000);
    const seul = { ...nb };
    const libelle = await p.evaluate(() => document.querySelector('[data-action="vignettes-fabriquer"]').innerText.trim());
    const debv = await p.evaluate(DEBORDE, 390);
    const arrets = [];
    for (const [statut, code] of [[507, 'disque_plein'], [409, 'quota']]) {
      refus = { status: statut, contentType: 'application/json', body: JSON.stringify({ erreur: 'x', code }) };
      nb.envois = 0;
      await p.evaluate(() => document.querySelector('[data-action="vignettes-fabriquer"]').click());
      await p.waitForSelector('.bandeau[data-cle="cp-vignettes"]', { timeout: 8000 }).catch(() => {});
      await p.evaluate(() => { const v = Date.now.bind(Date); Date.now = () => v() + 600000; });       // dix minutes plus tard
      await pause(2500);
      arrets.push([nb.envois, await p.evaluate(() => document.querySelector('.bandeau[data-cle="cp-vignettes"]')?.innerText || '')]);
      await p.evaluate(() => { location.hash = '#/accueil'; });
      await pause(1200);
      await p.evaluate(() => { location.hash = '#/reglages/photos'; });
      await p.waitForSelector('[data-action="vignettes-fabriquer"]', { timeout: 8000 });
    }
    verifier('B651', seul.photos === 0 && seul.envois === 0 && /^Fabriquer les 20 vignettes \(environ [\d,]+ Mo de données\)$/.test(libelle) && !debv.length,
      'B65-01 : page ouverte à distance : aucune photo relue toute seule ; un bouton annonce le nombre et les données', JSON.stringify([seul, libelle, debv]));
    verifier('B65s', arrets.every((x) => x[0] === 1) && /disque de la tour/.test(arrets[0][1]) && /2 Go/.test(arrets[1][1]), 'B65-01 : 507 ou « quota » : un seul envoi, un message, plus d\'essai tant que la page est ouverte', JSON.stringify(arrets));
    refus = null;
    nb.envois = 0;
    await p.evaluate(() => document.querySelector('[data-action="vignettes-fabriquer"]').click());
    for (let k = 0; k < 40 && nb.envois < 1; k++) await pause(150);
    const lance = nb.envois;
    await p.context().close();
    verifier('B65l', lance > 0, 'B65-01 : le bouton les fabrique', lance);
    p = await ouvrir('téléphone, vignettes', TEL, true);
    nb = compter(p);
    await p.goto(`${B}/#/reglages/photos`);
    await p.waitForSelector('.cp-grille .cp-case', { timeout: 15000 });
    const LISTE = async () => (await (await fetch(B + '/api/photos', { headers: J })).json()).photos;
    for (let k = 0; k < 40 && nb.envois < 4; k++) await pause(150);
    await p.evaluate(() => { location.hash = '#/accueil'; });
    await pause(700);
    const quitte = nb.envois;
    await pause(5000);
    const arrete = nb.envois === quitte && quitte < 20;
    await p.evaluate(() => { location.hash = '#/reglages/photos'; });
    for (let k = 0; k < 120 && (await LISTE()).some((x) => !x.vignette); k++) await pause(400);
    await pause(1500);
    const toutes = (await LISTE()).every((x) => x.vignette);
    const fabrique = { ...nb };
    const tailles = fs.readdirSync(info.dossier).filter((f) => f.endsWith('.v.jpg')).map((f) => fs.statSync(path.join(info.dossier, f)).size);
    await p.reload();
    nb.photos = 0; nb.vignettes = 0;
    await p.waitForSelector('.cp-grille .cp-case', { timeout: 15000 });
    await p.evaluate(() => document.querySelector('.cp-grille').scrollIntoView());      // chargées quand on les voit
    await p.waitForSelector('.cp-grille .cp-case img[src]', { timeout: 15000 });
    await pause(2000);
    r = await p.evaluate(() => [...document.querySelectorAll('.cp-grille img[src]')].map((i) => [i.naturalWidth, i.naturalHeight].join('x')));
    verifier('W2', arrete && toutes && fabrique.envois >= 12 && fabrique.envois <= 20 && fabrique.photos <= 21 && tailles.length === 20 && Math.max(...tailles) <= 60 * 1024,
      'A65-05 : page Cadre photo ouverte avec le code : les 20 vignettes se fabriquent par lots ; la page quittée, ça s\'arrête', JSON.stringify({ quitte, ...fabrique, max: Math.max(...tailles) }));
    verifier('W3', nb.photos === 0 && nb.vignettes > 0 && r.length > 0 && r.every((x) => x === '360x225'), 'A65-05 : ensuite, la grille des Réglages ne lit que des vignettes (360 px)', JSON.stringify([nb, r.length]));
    await p.context().close();

    // ============================================================== 1. galerie sur l'écran de la tour (vrai kiosque, 1280 × 720)
    p = await ouvrir('tour');
    await entrer(p);
    const vue0 = await p.evaluate(() => document.querySelector('.cp-calque').dataset.photo);
    await p.mouse.click(640, 360);
    await p.waitForSelector('.ga-photo.courante img', { timeout: 8000 });
    await pause(500);
    r = await p.evaluate(VUE);
    verifier('G1', r.ouverte && r.courante === vue0 && r.calques === 0 && r.grandes <= 3, 'écran de la tour : toucher le cadre ouvre la galerie sur la photo affichée ; le diaporama rend ses images', JSON.stringify(r));
    await p.evaluate(SURVEILLER);
    // jusqu'au début, puis on feuillette d'un doigt à l'autre bout
    for (let k = 0; k < 24 && (await p.$('.ga-fleche.gauche:not([disabled])')); k++) { await glisserSouris(p, 300, 1000, 360); await pause(330); }
    const debut = await p.evaluate(VUE);
    const suite = [debut.courante];
    for (let k = 0; k < 8; k++) { await glisserSouris(p, 1000, 420, 360); await pause(k % 2 ? 330 : 290); suite.push((await p.evaluate(VUE)).courante); }
    await glisserSouris(p, 700, 660, 360);           // trop court : la photo revient
    await pause(330);
    r = await p.evaluate(VUE);
    const max = await p.evaluate(() => window.__max);
    verifier('G2', /· 1 sur 20/.test(debut.sous) && new Set(suite).size === 9 && r.courante === suite[8] && max <= 3 && max >= 2,
      'glisser à gauche et à droite : 8 photos feuilletées, un petit geste ne change rien, jamais plus de 3 grandes images dans la page', `max ${max}, ${r.sous}`);
    await glisserSouris(p, 1000, 420, 360);
    await pause(400);
    nb = compter(p);
    await p.click('[data-ga="grille"]');
    await p.waitForFunction(() => [...document.querySelectorAll('.ga-vignette img')].filter((i) => i.naturalWidth).length === 8, null, { timeout: 15000 }).catch(() => {});
    r = await p.evaluate(VUE);
    const ro = await p.evaluate(() => ({ xss: window.__xss || 0, faux: document.querySelectorAll('img[src="x"]').length, puce: [...document.querySelectorAll('.ga-puces button')].some((b) => b.textContent.includes('<img src=x')),
      sup: [...document.querySelectorAll('button')].some((b) => /retirer|supprimer|effacer/i.test((b.getAttribute('aria-label') || '') + b.textContent)) }));
    verifier('G3', r.vignettes === 8 && r.petites.length === 8 && r.petites.every((x) => x === 360) && r.grandes === 0 && nb.photos === 0 && nb.vignettes === 8,
      'A65-05 : grille : 8 vignettes par page (360 px), 8 requêtes de vignettes, AUCUNE photo entière demandée', JSON.stringify([r.petites, nb]));
    verifier('G4', !ro.xss && !ro.faux && ro.puce && !ro.sup, 'nom d\'album hostile affiché comme du texte ; aucune commande pour retirer une photo (lecture seule)', JSON.stringify(ro));
    await p.click('.ga-puces button:has-text("<img src=x")');
    await pause(400);
    r = await p.evaluate(VUE);
    await p.click('.ga-vignette[data-i="1"]');
    await pause(500);
    const r2 = await p.evaluate(VUE);
    verifier('G5', r.vignettes === 3 && r2.courante === info.ids[1] && /2 sur 3/.test(r2.sous), 'album : ses 3 photos, dans son ordre ; toucher une vignette l\'ouvre en grand', r2.sous);
    const sup = await p.evaluate(async (id) => (await fetch('/api/photos/supprimer', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id }) })).status, info.ids[1]);
    const alb = await p.evaluate(async () => (await fetch('/api/photos/albums', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ creer: 'x' }) })).status);
    verifier('G6', sup === 401 && alb === 401, 'depuis le navigateur du kiosque, retirer une photo ou créer un album demande le code', `${sup}, ${alb}`);
    await p.evaluate(() => { const vrai = Date.now.bind(Date); window.__avance = 0; Date.now = () => vrai() + window.__avance; });
    await p.mouse.move(640, 300); await p.mouse.down(); await p.mouse.up();
    await p.evaluate(() => { window.__avance = 55000; });
    await pause(700);
    const a55 = await p.evaluate(VUE);
    await p.evaluate(() => { window.__avance = 61000; });
    await p.waitForSelector('.cp-calque', { timeout: 6000 }).catch(() => {});
    r = await p.evaluate(() => ({ galerie: !!document.querySelector('.galerie'), calque: document.querySelector('.cp-calque')?.dataset.photo }));
    verifier('G7', a55.ouverte && !r.galerie && r.calque === info.ids[1], '60 s sans toucher : retour au diaporama (encore ouverte à 55 s), sur la photo qu\'on regardait', JSON.stringify(r));
    await p.context().close();

    // ============================================================== 1 bis. A65-03 : écran sans code, le cadre joue un album
    const alb0 = (await (await fetch(B + '/api/photos', { headers: J })).json()).albums[0];
    p = await ouvrir('tour, cache');            // B65-04 : une photo vue AVANT le réglage plus strict
    const adresses = [];
    p.on('request', (q) => { if (/\/api\/photos\/[0-9a-f]{32}/.test(q.url())) adresses.push(q.url()); });
    await entrer(p);
    const src = (id) => p.evaluate(async (i) => { const m = await import('/js/photos-sources.js'); const o = []; for (const f of [m.srcPhoto, m.srcVignette]) { const u = await f(i); o.push([u, (await fetch(u)).status]); } return o; }, id);
    const v0 = await p.evaluate(async () => (await import('/js/noyau.js')).S.etat.photos.version);
    const avantStrict = await src(info.ids[9]);
    await regler({ cadre_source: `album:${alb0.id}` });
    for (let k = 0; k < 40 && (await p.evaluate(async () => (await import('/js/noyau.js')).S.etat.photos.version)) === v0; k++) await pause(200);
    const apresStrict = await src(info.ids[9]);
    verifier('B654', avantStrict.every((x) => x[1] === 200 && x[0].endsWith(`?v=${v0}`)) && apresStrict.every((x, k) => x[1] === 404 && x[0] !== avantStrict[k][0]) && adresses.length > 0 && adresses.every((u) => /\?v=\w+$/.test(u)),
      'B65-04 : écran de la tour : l\'adresse des images change avec la sélection ; une photo déjà en cache n\'est plus resservie', JSON.stringify([avantStrict, apresStrict.map((x) => x[1])]));
    await p.context().close();
    p = await ouvrir('tour, sélection');
    await entrer(p);
    const joue1 = await p.evaluate(() => document.querySelector('.cp-calque').dataset.photo);
    await p.mouse.click(640, 360);
    await p.waitForSelector('.ga-photo.courante img', { timeout: 8000 });
    await p.click('[data-ga="grille"]');
    await p.waitForFunction(() => document.querySelectorAll('.ga-vignette img').length === 3, null, { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(() => ({ puces: [...document.querySelectorAll('.ga-puces button')].map((b) => b.textContent.trim()), ids: [...document.querySelectorAll('.ga-vignette')].map((b) => b.dataset.id), titre: document.querySelector('.ga-barre b').textContent }));
    const dehors = await p.evaluate(async (ids) => { const o = []; for (const id of ids) for (const x of ['', '/vignette']) o.push((await fetch(`/api/photos/${id}${x}`)).status); return o; }, [info.ids[0], info.ids[9]]);
    verifier('E1', info.ids.slice(0, 3).includes(joue1) && r.ids.sort().join() === info.ids.slice(0, 3).sort().join() && r.titre === 'Ce que le cadre joue' && r.puces[0] === 'Ce que le cadre joue 3'
      && !r.puces.some((x) => /img|Toutes|Ce mois-ci/.test(x)) && dehors.join() === '200,200,404,404', 'A65-03 : galerie de l\'écran sans code : les 3 photos que le cadre joue, sans les albums ; une autre photo est introuvable', JSON.stringify([r.puces, dehors]));
    await p.click('.ga-fermer');
    await p.waitForSelector('.cp-calque', { timeout: 8000 });
    await p.goto(`${B}/#/reglages/photos`);
    await p.waitForSelector('[data-cle="cp-gestion"] .cp-case', { timeout: 15000 });
    r = await p.evaluate(() => ({ n: document.querySelectorAll('.cp-case').length, t: document.querySelector('[data-cle="cp-gestion"] .cp-compte').textContent, tout: !!document.querySelector('[data-action="photos-tout-retirer"]'),
      alb: !!document.querySelector('[data-cle="cp-albums"]'), choix: [...document.querySelectorAll('[data-action="galerie-ecran"]')].map((b) => b.classList.contains('actif')) }));
    await p.click('[data-action="galerie-ecran"][data-v="tout"]');
    await p.waitForSelector('.dialogue', { timeout: 6000 }).catch(() => {});
    const pave = await p.evaluate(() => /code/i.test(document.querySelector('.dialogue')?.innerText || ''));
    const reste0 = (await (await fetch(B + '/api/affichage', { headers: J })).json()).galerie_ecran;
    verifier('E2', r.n === 3 && /^3 visibles sur cet écran/.test(r.t) && !r.tout && !r.alb && r.choix.join() === 'true,false,false' && pave && reste0 === 'cadre',
      'A65-03 : Réglages sur l\'écran sans code : la même sélection, et changer le réglage demande le code', JSON.stringify(r));
    await p.context().close();
    p = await ouvrir('téléphone, réglage', TEL, true);
    await p.goto(`${B}/#/reglages/photos`);
    await p.waitForSelector('[data-action="galerie-ecran"][data-v="eteinte"]', { timeout: 15000 });
    await p.tap('[data-action="galerie-ecran"][data-v="eteinte"]');
    await pause(900);
    r = await p.evaluate(() => ({ actif: document.querySelector('[data-action="galerie-ecran"].actif')?.dataset.v, dit: document.querySelector('[data-cle="cp-galerie-ecran"] small').textContent, n: document.querySelectorAll('.cp-case').length }));
    let deb = await p.evaluate(DEBORDE, 390);
    await p.context().close();
    p = await ouvrir('tour, galerie éteinte');
    await entrer(p);
    const joue2 = await p.evaluate(() => document.querySelector('.cp-calque').dataset.photo);
    await p.mouse.click(640, 360);
    await pause(900);
    const et = await p.evaluate(VUE);
    const l0 = await p.evaluate(async () => { const x = await (await fetch('/api/photos')).json(); return [x.photos.length, x.albums.length, x.cadre.length]; });
    verifier('E3', r.actif === 'eteinte' && /n'ouvre rien/.test(r.dit) && r.n === 20 && !deb.length && info.ids.slice(0, 3).includes(joue2) && !et.ouverte && et.calques >= 1 && l0.join() === '0,0,3',
      'A65-03 : réglé « Éteinte » depuis le téléphone : le cadre joue toujours, le toucher n\'ouvre rien, la liste est vide', JSON.stringify([l0, et]));
    await regler({ galerie_ecran: 'tout' });
    await p.waitForFunction(async () => (await (await fetch('/api/photos')).json()).photos.length === 20);
    await pause(1600);
    await p.mouse.click(640, 360);
    await p.waitForSelector('.ga-photo.courante img', { timeout: 8000 }).catch(() => {});
    await p.click('[data-ga="grille"]');
    r = await p.evaluate(() => [...document.querySelectorAll('.ga-puces button')].map((b) => b.textContent.trim()));
    verifier('E4', r.includes('Toutes les photos 20') && r.some((x) => x.includes('<img')), 'A65-03 : « Toutes les photos » : l\'écran feuillette tout, sans être rechargé', JSON.stringify(r));
    await regler({ galerie_ecran: 'cadre', cadre_source: 'tout' });
    await p.context().close();

    // A65-03b, c : l'album du cadre se vide, puis est supprimé
    const album = (corps) => fetch(B + '/api/photos/albums', { method: 'POST', headers: { ...J, 'Content-Type': 'application/json' }, body: JSON.stringify(corps) }).then((x) => x.json());
    const prov = (await album({ creer: 'Provisoire', photos: info.ids.slice(4, 6) })).album;
    await regler({ cadre_source: `album:${prov}`, cadre_horloge: 'aucune' });
    p = await ouvrir('tour, album vidé');
    await entrer(p);
    await album({ album: prov, retirer: info.ids.slice(4, 6) });
    await p.waitForFunction(() => /Cet album est vide/.test(document.querySelector('.cp-vide')?.innerText || '') && !document.querySelector('.cp-calque'), null, { timeout: 8000 }).catch(() => {});
    await p.mouse.click(640, 200);
    await pause(1500);
    r = await p.evaluate(() => ({ t: document.querySelector('.cp-vide')?.innerText, heure: !!document.querySelector('.cp-heure'), calques: document.querySelectorAll('.cp-calque').length, galerie: !!document.querySelector('.galerie'), autres: !!document.querySelector('.mosaique') }));
    verifier('A65b', r.t === 'Cet album est vide.' && r.heure && !r.calques && !r.galerie && !r.autres, 'A65-03b : album vidé pendant que le cadre le joue : plus aucune photo, l\'horloge et « Cet album est vide »', JSON.stringify(r));
    await capture(p, 'cadre-album-vide-tour.png');
    await p.context().close();
    p = await ouvrir('téléphone, suppression', TEL, true);
    await p.goto(`${B}/#/reglages/photos`);
    await p.waitForSelector(`[data-action="album-supprimer"][data-id="${prov}"]`, { timeout: 15000 });
    const bandeau = await p.evaluate(() => document.querySelector('[data-cle="cp-cadre-vide"]')?.innerText || '');
    await p.evaluate((id) => document.querySelector(`[data-action="album-supprimer"][data-id="${id}"]`).click(), prov);
    await p.waitForSelector('.dialogue [data-action="valider"]');
    const dit = await p.evaluate(() => document.querySelector('.dialogue').innerText);
    await bouton(p);
    await p.waitForFunction(() => document.querySelector('[data-fin="cadre-source"]')?.value === 'tout', null, { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(() => [document.querySelector('[data-fin="cadre-source"]').value, !!document.querySelector('[data-cle="cp-cadre-vide"]')]);
    const ecrit = (await (await fetch(B + '/api/affichage', { headers: J })).json()).reglages.cadre_source;
    verifier('A65c', /Cet album est vide/.test(bandeau) && /le cadre rejouera toutes les photos/.test(dit) && r.join() === 'tout,false' && ecrit === 'tout', 'A65-03c : la confirmation le dit ; le réglage passe à « Toutes les photos », visible aussitôt', JSON.stringify([r, ecrit]));
    await p.context().close();
    await regler({ cadre_horloge: 'bas-droite' });
    p = await ouvrir('album introuvable (démonstration)', TEL);
    await p.goto(`${B}/?demo=1&mode=normal&cadre=1&joue=album:00000000#/reglages/photos`);
    await pret(p);
    await p.waitForSelector('[data-cle="cp-cadre-vide"]', { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(() => [document.querySelector('[data-cle="cp-cadre-vide"]')?.innerText || '', document.querySelector('[data-fin="cadre-source"]').selectedOptions[0].textContent, document.querySelector('[data-cle="cp-galerie-ecran"] small').textContent]);
    deb = await p.evaluate(DEBORDE, 390);
    verifier('A65d', /n'existe plus/.test(r[0]) && /introuvable/.test(r[1]) && /l'écran les voit toutes/.test(r[2]) && !deb.length, 'A65-03d : album introuvable : Réglages demande de choisir ; l\'aide de la galerie dit la règle des dates', JSON.stringify(r.slice(0, 2)));
    await p.context().close();

    // ============================================================== 2. galerie et albums au téléphone (390 px, session PIN)
    p = await ouvrir('téléphone', TEL, true);
    await p.goto(`${B}/#/reglages/photos`);
    await p.waitForSelector('.cp-grille .cp-case', { timeout: 15000 });
    await pause(500);
    deb = await p.evaluate(DEBORDE, 390);
    r = await p.evaluate(() => ({ t: document.querySelector('[data-cle="cp-albums"]').innerText, xss: window.__xss || 0, faux: document.querySelectorAll('img[src="x"]').length, large: document.documentElement.scrollWidth }));
    verifier('A1', /ne reconnaît ni les visages ni les lieux/.test(r.t) && r.t.includes('<img src=x') && !r.xss && !r.faux && r.large <= 390 && !deb.length, 'réglages à 390 px : carte « Mes albums », nom hostile échappé, rien ne déborde', JSON.stringify(deb));
    await p.tap('[data-action="album-creer"]');
    await p.fill('.dialogue input[data-champ="nom"]', 'Été à la « mer » & <b>co</b>');
    await p.tap('.dialogue [data-action="valider"]');
    await p.waitForFunction(() => document.querySelectorAll('.cp-liste-albums li').length === 2, null, { timeout: 8000 });
    await p.tap('[data-action="photos-ranger"]');
    await p.waitForSelector('.cp-choisir');
    for (const k of [0, 1, 2, 3]) await p.evaluate((i) => document.querySelectorAll('.cp-choisir')[i].click(), k);
    await pause(200);
    await p.evaluate(() => document.querySelectorAll('.cp-choisir')[3].click());
    await pause(200);
    deb = await p.evaluate(DEBORDE, 390);
    await p.evaluate(() => document.querySelector('[data-action="photos-vers-album"]').click());
    await p.waitForSelector('.liste-choix .choix');
    r = await p.evaluate(() => [...document.querySelectorAll('.choix b')].map((x) => x.textContent));
    await p.tap(`.choix:has-text("Été à la")`);
    await p.waitForFunction(() => /3 photos/.test([...document.querySelectorAll('.cp-liste-albums li')].map((x) => x.innerText).find((t) => t.includes('Été')) || ''), null, { timeout: 8000 }).catch(() => {});
    let api = await (await fetch(B + '/api/photos', { headers: J })).json();
    const ete = api.albums.find((a) => a.nom.startsWith('Été'));
    verifier('A2', ete?.nombre === 3 && ete.nom === 'Été à la « mer » & <b>co</b>' && r.length === 3 && !deb.length && !(await p.evaluate(() => document.querySelector('.cp-liste-albums b b'))),
      'créer un album, choisir 3 photos (une 4e déchoisie), les y ranger ; le nom reste du texte', JSON.stringify([ete?.nombre, r]));
    await p.selectOption('[data-fin="cp-filtre"]', `album:${ete.id}`);
    await pause(300);
    const nf = await p.evaluate(() => document.querySelectorAll('.cp-case').length);
    await p.evaluate(() => document.querySelector('[data-action="galerie-voir"]').click());
    await p.waitForSelector('.ga-photo.courante img', { timeout: 8000 });
    await pause(400);
    const av = await p.evaluate(VUE);
    await glisserDoigt(p, 320, 80, 400);
    await pause(500);
    const ap = await p.evaluate(VUE);
    deb = await p.evaluate(DEBORDE, 390);
    verifier('G8', nf === 3 && /1 sur 3/.test(av.sous) && /2 sur 3/.test(ap.sous) && av.courante !== ap.courante && ap.grandes <= 3 && !deb.length, 'téléphone : filtre par album, galerie en plein écran, glissement du doigt', ap.sous);
    await p.tap('[data-ga="grille"]');
    await p.waitForFunction(() => document.querySelectorAll('.ga-vignette img').length === 3, null, { timeout: 10000 }).catch(() => {});
    await p.tap('.ga-puces button:nth-child(1)');
    await p.waitForFunction(() => document.querySelectorAll('.ga-vignette img').length === 12, null, { timeout: 20000 }).catch(() => {});
    await glisserDoigt(p, 320, 80, 400);
    await pause(600);
    r = await p.evaluate(() => ({ page: document.querySelector('.ga-pages span').textContent, n: document.querySelectorAll('.ga-vignette').length }));
    verifier('G9', r.page === 'Page 2 sur 2' && r.n === 8, 'téléphone : grille de 12 par page, page suivante en glissant', JSON.stringify(r));
    await p.tap('[data-ga="fermer"]');
    await pause(300);
    await p.selectOption('[data-fin="cadre-source"]', `album:${ete.id}`);
    await pause(600);
    let etat = await (await fetch(B + '/api/etat', { headers: J })).json();
    await p.evaluate((id) => document.querySelector(`[data-action="album-supprimer"][data-id="${id}"]`).click(), ete.id);
    await p.waitForSelector('.dialogue [data-action="valider"]');
    await bouton(p);
    await pause(800);
    const etat2 = await (await fetch(B + '/api/etat', { headers: J })).json();
    api = await (await fetch(B + '/api/photos', { headers: J })).json();
    verifier('A3', etat.affichage.cadre_source === `album:${ete.id}` && etat2.affichage.cadre_source === 'tout' && api.albums.length === 1 && api.nombre === 20,
      'le cadre joue un album ; album supprimé : il rejoue tout, aucune photo effacée', `${etat.affichage.cadre_source} -> ${etat2.affichage.cadre_source}`);
    await p.context().close();

    // ============================================================== 3. PC : flèches, clavier, Échap
    p = await ouvrir('PC', { viewport: { width: 1440, height: 900 } }, true);
    await p.goto(`${B}/#/reglages/photos`);
    await p.waitForSelector('[data-action="galerie-voir"]', { timeout: 15000 });
    await pause(400);
    await p.click('[data-action="galerie-voir"]');
    await p.waitForSelector('.ga-photo.courante img');
    await p.evaluate(SURVEILLER);
    await p.click('[data-ga="apres"]'); await pause(320);
    await p.keyboard.press('ArrowRight'); await pause(320);
    await p.keyboard.press('ArrowRight'); await pause(320);
    await p.keyboard.press('ArrowLeft'); await pause(320);
    r = await p.evaluate(VUE);
    await p.evaluate(() => { const v = Date.now.bind(Date); Date.now = () => v() + 120000; });
    await pause(500);
    const reste = await p.evaluate(VUE);
    await p.keyboard.press('Escape');
    await pause(300);
    verifier('G10', /3 sur 20/.test(r.sous) && (await p.evaluate(() => window.__max)) <= 3 && reste.ouverte && !(await p.evaluate(VUE)).ouverte,
      'PC : flèches à l\'écran et au clavier, Échap ferme ; pas de fermeture automatique hors de l\'écran de la tour', r.sous);
    await p.context().close();

    // ============================================================== 4. photo du jour (démonstration, écran de la tour)
    p = await ouvrir('photo du jour');
    const demo = (x) => `${B}/?demo=1&affichage=1&mode=normal&${x}`;
    await p.goto(demo('matin=1&page=1&meteo=pluie'));
    await pret(p);
    await pause(700);
    const eteinte = await p.evaluate(() => !document.querySelector('.photo-jour'));
    await p.goto(demo('matin=1&photo_jour=1&page=0&meteo=pluie'));
    await pret(p);
    await p.waitForSelector('.matin', { timeout: 8000 });
    await p.goto(demo('matin=1&photo_jour=1&page=1&meteo=pluie'));
    await pret(p);
    await p.waitForSelector('.photo-jour .cp-calque.visible', { timeout: 10000 });
    await pause(1800);
    r = await p.evaluate(() => ({ t: document.querySelector('.photo-jour').innerText.replace(/\n+/g, ' | '), pages: document.querySelectorAll('.signature').length,
      min: (() => { const m = document.querySelector('.minuteur-pastille'); if (!m) return null; const b = m.getBoundingClientRect(); const x = document.elementFromPoint(b.left + 5, b.top + b.height / 2); return Number(getComputedStyle(m).zIndex) > Number(getComputedStyle(document.querySelector('.photo-jour')).zIndex) && b.height > 0; })() }));
    verifier('J1', eteinte && /Ce jour-là, il y a \d an/.test(r.t) && /\d+°/.test(r.t) && /Pluie/.test(r.t) && r.min === true,
      'photo du jour : éteinte par défaut ; après le rapport du matin, avec heure, date, « ce jour-là, il y a N ans » et météo ; le minuteur reste par-dessus', r.t);
    await capture(p, 'photo-du-jour-tour.png');
    await p.goto(demo('matin=1&photo_jour=1&page=1&alerte=crit'));
    await pret(p);
    await p.waitForSelector('.photo-jour');
    r = await p.evaluate(() => { const a = document.querySelector('.alerte-ecran'); return a && Number(getComputedStyle(a).zIndex) > Number(getComputedStyle(document.querySelector('.photo-jour')).zIndex); });
    await p.goto(demo('matin=1&photo_jour=1&page=1&aube=1'));
    await pret(p);
    await pause(600);
    const aube = await p.evaluate(() => { const x = document.elementFromPoint(640, 200); return !!x?.closest('.aube'); });
    verifier('J2', r === true && aube, 'une alerte critique et le lever de soleil passent par-dessus la photo du jour');
    await p.goto(demo('matin=1&photo_jour=1&page=1&photos=0'));
    await pret(p);
    await pause(600);
    verifier('J3', await p.evaluate(() => !document.querySelector('.photo-jour') && !!document.querySelector('.mosaique, .matin')), 'aucune photo dans le cadre : pas de page vide');
    // sans défilement : le rapport du matin et la photo du jour alternent
    r = await p.evaluate(async () => {
      const m = await import('/js/vues/accueil.js'), { S } = await import('/js/noyau.js');
      const e = { affichage: { rotation_s: 0, matin: { en_cours: true }, photo_jour: { en_cours: true, id: 'a'.repeat(32) }, cadre: { en_cours: true } }, photos: { nombre: 2 } };
      const garde = S.etat, vrai = Date.now; S.etat = e;
      const pages = m.pagesAffichees(e), vues = [];
      for (let k = 0; k < 4; k++) { Date.now = () => 45000 * k; vues.push(pages[m.pageCible()]); }
      Date.now = vrai; S.etat = garde;
      return { pages, vues };
    });
    verifier('J4', r.pages.slice(0, 2).join() === 'matin,photo-jour' && r.vues.join() === 'matin,photo-jour,matin,photo-jour', 'sans défilement : le rapport du matin et la photo alternent (45 s), le rapport n\'est pas remplacé', JSON.stringify(r));
    await p.context().close();

    // ============================================================== 5. ciel animé
    p = await ouvrir('ciel');
    await p.goto(demo('page=0'));
    await pret(p);
    await pause(400);
    const sansCiel = await p.evaluate(() => !document.querySelector('.ciel'));
    const ANIMS = () => { const l = document.getAnimations().filter((a) => a.effect?.target?.closest?.('.ciel')); return { n: l.length, etats: [...new Set(l.map((a) => a.playState))], props: [...new Set(l.flatMap((a) => a.effect.getKeyframes().flatMap((k) => Object.keys(k).filter((x) => !['offset', 'computedOffset', 'easing', 'composite'].includes(x)))))] }; };
    const comptes = {};
    const contrastes = {};
    const LUM = async (page, png) => page.evaluate(async (b64) => {
      const i = new Image(); i.src = 'data:image/png;base64,' + b64; await i.decode();
      const c = document.createElement('canvas'); c.width = i.width; c.height = i.height; const x = c.getContext('2d'); x.drawImage(i, 0, 0);
      const d = x.getImageData(0, 0, c.width, c.height).data; const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
      const l = []; for (let k = 0; k < d.length; k += 4) l.push(0.2126 * f(d[k]) + 0.7152 * f(d[k + 1]) + 0.0722 * f(d[k + 2]));
      l.sort((a, b) => a - b); return l[Math.floor(l.length * 0.99)];      // le 1 % le plus clair : un trait de pluie, une étoile
    }, png.toString('base64'));
    for (const phase of ['aube', 'jour', 'crepuscule', 'nuit']) {
      for (const meteo of ['clair', 'nuages', 'pluie', 'neige']) {
        await p.goto(demo(`page=0&fond=1&ciel=${phase}&meteo=${meteo}`));
        await pret(p);
        await p.waitForSelector('.ciel');
        await pause(900);
        const cle = `${phase}/${meteo}`;
        comptes[cle] = await p.evaluate(ANIMS);
        if (cle === 'jour/pluie') await capture(p, 'ciel-jour-pluie-tour.png');
        if (cle === 'nuit/pluie') await capture(p, 'ciel-nuit-pluie-tour.png');
        if (cle === 'jour/clair') await capture(p, 'ciel-jour-soleil-tour.png');
        // textes posés à même le ciel : couleur la moins claire, contre le fond réellement peint derrière eux
        const zones = await p.evaluate(() => {
          const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
          const lum = (s) => { const [r, g, b] = s.match(/[\d.]+/g).map(Number); return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
          const l = [...document.querySelectorAll('.salut h1, .salut p, .horloge, .signature span, .signature b, .meteo-mini b')].filter((e) => e.getBoundingClientRect().width > 0)
            .map((e) => { const b = e.getBoundingClientRect(); return { l: lum(getComputedStyle(e).color), q: e.className + e.tagName, b: { x: b.x, y: b.y, width: b.width, height: b.height } }; });
          const css = new CSSStyleSheet(); css.replaceSync('.accueil-tete > *, .signature > *, .minuteur-pastille { visibility: hidden !important; }'); document.adoptedStyleSheets = [css];
          return l;
        });
        let pire = 99, qui = '';
        for (const z of zones) { const c = (z.l + 0.05) / ((await LUM(p, await p.screenshot({ clip: z.b }))) + 0.05); if (c < pire) { pire = c; qui = z.q; } }
        contrastes[cle] = Math.round(pire * 10) / 10;
        if (pire < 4.5) console.log(`      ${cle} : ${qui} ${pire.toFixed(2)}`);
      }
    }
    const maxA = Math.max(...Object.values(comptes).map((c) => c.n));
    verifier('C1', sansCiel && maxA <= 3 && Object.values(comptes).every((c) => c.n >= 1 && c.props.every((x) => ['transform', 'opacity'].includes(x)) && c.etats.join() === 'running'),
      'ciel éteint par défaut ; allumé : 3 éléments animés au plus, transform et opacity seulement', JSON.stringify(Object.fromEntries(Object.entries(comptes).map(([k, c]) => [k, c.n]))));
    verifier('C2', Object.values(contrastes).every((c) => c >= 4.5), 'texte lisible sur le ciel : contraste d\'au moins 4,5 dans les 16 cas (mesuré sur les pixels)', JSON.stringify(contrastes));
    const pauses = await p.evaluate(async (src) => { const f = new Function(`return (${src})()`); const h = document.documentElement; const tic = () => new Promise((r) => setTimeout(r, 120));
      h.classList.add('en-veille'); await tic(); const v = f().etats; h.classList.remove('en-veille'); await tic(); const m = f().etats; h.classList.add('page-cachee'); await tic(); const c = f().etats; h.classList.remove('page-cachee'); return { v, m, c }; }, ANIMS.toString());
    verifier('C3', pauses.v.join() === 'paused' && pauses.m.join() === 'running' && pauses.c.join() === 'paused', 'en pause quand l\'écran est en veille, et quand la page est cachée', JSON.stringify(pauses));
    await p.context().close();
    p = await ouvrir('mouvement réduit', { reducedMotion: 'reduce' });
    await p.goto(demo('page=0&fond=1&ciel=nuit&meteo=pluie'));
    await pret(p);
    await p.waitForSelector('.ciel');
    r = await p.evaluate(ANIMS);
    verifier('C4', r.n === 0, 'mouvement réduit : le ciel est immobile', r.n);
    const phases = await p.evaluate(async () => { const m = await import('/js/ciel.js'); const n = { lever: '08:20', coucher: '17:20' }; return ['03:00', '08:10', '12:00', '17:50', '21:00'].map((h) => m.phaseDuCiel(n, new Date(`2026-12-21T${h}`))); });
    verifier('C5', phases.join() === 'nuit,aube,jour,crepuscule,nuit', 'phases d\'après le lever et le coucher du soleil', phases.join());
    await p.context().close();

    // ============================================================== 6. A65-01, A65-09 : sauvegarde sans l'option, alerte critique
    p = await ouvrir('sauvegarde', TEL);
    await p.goto(`${B}/?demo=1&mode=normal#/reglages/sauvegarde`);
    await pret(p);
    await p.waitForSelector('[data-cle="sv-photos"]');
    r = await p.evaluate(() => ({ t: document.querySelector('[data-cle="sv-photos"]').innerText, inter: !!document.querySelector('[data-action="sv-photos"]'), page: document.querySelector('.panneau').innerText }));
    deb = await p.evaluate(DEBORDE, 390);
    verifier('S1', /ne sont pas dans la sauvegarde/.test(r.t) && !r.inter && !/Inclure les photos/.test(r.page) && !deb.length, 'A65-01 : page Sauvegarde : plus d\'option « photos » ; elle dit qu\'elles n\'y sont pas', r.t);
    await p.evaluate(() => document.querySelector('[data-cle="sv-photos"]').scrollIntoView({ block: 'center' }));
    await pause(4500);
    await capture(p, 'sauvegarde-telephone.png');
    await p.context().close();
    p = await ouvrir('alerte critique');
    const touche = [];
    for (const q of ['cadre=seul&alerte=crit', 'cadre=seul']) {
      await p.goto(demo(q));
      await pret(p);
      await p.waitForSelector('.cp-calque.visible', { timeout: 10000 });
      await p.mouse.click(640, 300);
      await pause(900);
      touche.push(await p.evaluate(() => [!!document.querySelector('.alerte-ecran'), !!document.querySelector('.galerie')].join()));
    }
    // galerie déjà ouverte (dernier passage) : l'alerte critique arrive
    const ouverteAvant = (await p.evaluate(VUE)).ouverte;
    await p.evaluate(async () => { const { S, rendre } = await import('/js/noyau.js'); let e = S.etat; const crit = (x) => { x.tour.etat = 'crit'; x.tour.alertes = [{ niveau: 'crit', texte: 'Essai' }]; return x; };
      crit(e); Object.defineProperty(S, 'etat', { configurable: true, get: () => e, set: (x) => { e = crit(x); } }); rendre(); });
    await p.waitForFunction(() => !document.querySelector('.galerie') && document.querySelector('.alerte-ecran'), null, { timeout: 4000 }).catch(() => {});
    await p.mouse.click(640, 300);
    await pause(700);
    r = await p.evaluate(() => ({ galerie: !!document.querySelector('.galerie'), cadre: !!document.querySelector('.cadre-photo'), doigt: !!document.elementFromPoint(640, 300)?.closest('.alerte-ecran') }));
    verifier('A65e', ouverteAvant && !r.galerie && r.cadre && r.doigt, 'A65-03e : galerie ouverte quand une alerte critique arrive : elle se ferme, le toucher va à l\'alerte', JSON.stringify(r));
    verifier('A65', touche.join(' ') === 'true,false false,true', 'A65-09 : un toucher sous une alerte critique n\'ouvre pas la galerie ; sans alerte, si', touche.join(' '));
    await p.context().close();

    // ============================================================== 7. états vides et captures
    p = await ouvrir('vide', TEL);
    await p.goto(`${B}/?demo=1&mode=normal&photos=0#/reglages/photos`);
    await pret(p);
    await p.waitForSelector('[data-cle="cp-gestion"] .vide');
    r = await p.evaluate(() => document.querySelector('.panneau').innerText);
    deb = await p.evaluate(DEBORDE, 390);
    verifier('V1', /Aucune photo/.test(r) && /Aucun album pour l'instant/.test(r) && !deb.length, 'état vide (téléphone) : aucune photo, aucun album, rien ne déborde', JSON.stringify(deb));
    await p.goto(`${B}/?demo=1&mode=normal&cadre=1&x=2#/reglages/photos`);
    await pret(p);
    await p.waitForSelector('.cp-liste-albums');
    await p.evaluate(() => document.querySelector('[data-cle="cp-albums"]').scrollIntoView());
    await pause(2500);
    await capture(p, 'albums-telephone.png');
    await p.evaluate(() => document.querySelector('[data-action="photos-ranger"]').click());
    await pause(200);
    await p.evaluate(() => { const b = document.querySelectorAll('.cp-choisir'); b[0].click(); b[3].click(); document.querySelector('.cp-outils').scrollIntoView(); });
    await pause(2500);
    await capture(p, 'albums-ranger-telephone.png');
    await p.context().close();
    p = await ouvrir('captures tour');
    await p.goto(demo('cadre=seul'));
    await pret(p);
    await p.waitForSelector('.cp-calque.visible');
    await p.mouse.click(640, 360);
    await p.waitForSelector('.ga-photo.courante img');
    await pause(800);
    await capture(p, 'galerie-photo-tour.png');
    await p.click('[data-ga="grille"]');
    await p.click('.ga-puces button:nth-child(1)');
    await p.waitForFunction(() => document.querySelectorAll('.ga-vignette img').length >= 8, null, { timeout: 15000 });
    await pause(500);
    await capture(p, 'galerie-grille-tour.png');
    await p.goto(demo('cadre=seul&joue=album:a1b2c3d4&vignettes=0'));
    await pret(p);
    await p.waitForSelector('.cp-calque.visible');
    await p.mouse.click(640, 360);
    await p.waitForSelector('.ga-photo.courante img');
    await p.click('[data-ga="grille"]');
    await pause(1800);
    await capture(p, 'galerie-grille-selection-tour.png');
    await p.context().close();
    p = await ouvrir('galerie téléphone', TEL);
    await p.goto(`${B}/?demo=1&mode=normal#/reglages/photos`);
    await pret(p);
    await p.waitForSelector('[data-action="galerie-voir"]');
    await p.evaluate(() => document.querySelector('[data-action="galerie-voir"]').click());
    await p.waitForSelector('.ga-photo.courante img');
    await p.tap('[data-ga="grille"]');
    await pause(2500);
    await capture(p, 'galerie-grille-telephone.png');
    await p.tap('[data-ga="fermer"]');
    await p.goto(`${B}/?demo=1&mode=normal&cadre=1&vignettes=0&joue=album:a1b2c3d4#/reglages/photos`);
    await pret(p);
    await p.waitForSelector('[data-cle="cp-galerie-ecran"]');
    await p.evaluate(() => document.querySelector('[data-cle="cp-galerie-ecran"]').scrollIntoView({ block: 'center' }));
    await pause(1500);
    await capture(p, 'reglage-galerie-ecran-telephone.png');
    await p.context().close();
    verifier('E1', errs.length === 0, 'aucune erreur de page, aucun refus de la CSP', errs.slice(0, 3).join(' | '));
  } catch (e) {
    console.error(e);
    echecs.push('exception');
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length} échec(s)${echecs.length ? ' : ' + echecs.join(', ') : ''}`);
  process.exit(echecs.length ? 1 : 0);
})();

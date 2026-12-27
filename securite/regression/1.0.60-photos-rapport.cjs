// Régression 1.0.60 — cadre photo et rapport du mois, de bout en bout : panneau « Cadre photo » à 390 px, envoi d'une
// vraie petite image (nom et type annoncés hostiles), vignette affichée, page « Cadre photo » sur l'écran de la tour
// (photo illisible sautée), page « Rapport du mois » (téléphone et PC), textes hostiles échappés.
//
//   node securite/regression/1.0.60-photos-rapport.cjs
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.49-donnees.cjs : mode nuit et rapport du matin coupés),
// jamais ydzd --sim. L'écran de la tour passe par le vrai chemin du kiosque (billet, cookie) ; le téléphone, par une
// session ouverte avec le code PIN (jeton dans sessionStorage, comme après le pavé).
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const zlib = require('zlib');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const XSS = '<img src=x data-xss=1 onerror=window.__xss=1>';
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
n.hub.fan.hottest = 50.0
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
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip(), "dossier": n.hub.photos.dossier}), flush=True)
sys.stdin.read()
srv.shutdown()
`;

// --- une vraie petite image PNG (48 × 32, dégradé), fabriquée ici ---------------------------------------------------
const TABLE = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc32 = (b) => { let c = 0xffffffff; for (const x of b) c = TABLE[(c ^ x) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
function bloc(type, data) {
  const t = Buffer.from(type, 'ascii');
  const l = Buffer.alloc(4); l.writeUInt32BE(data.length);
  const c = Buffer.alloc(4); c.writeUInt32BE(crc32(Buffer.concat([t, data])));
  return Buffer.concat([l, t, data, c]);
}
function png(w, h) {
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  const lignes = [];
  for (let y = 0; y < h; y++) { lignes.push(Buffer.from([0])); const r = Buffer.alloc(w * 3); for (let x = 0; x < w; x++) { r[x * 3] = 40 + x * 4; r[x * 3 + 1] = 80 + y * 4; r[x * 3 + 2] = 200; } lignes.push(r); }
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), bloc('IHDR', ihdr),
    bloc('tEXt', Buffer.from('GPS\x0043.6047 N')), bloc('IDAT', zlib.deflateSync(Buffer.concat(lignes))), bloc('IEND', Buffer.alloc(0))]);
}

const SONDE = () => ({ actifs: [...document.querySelectorAll('[data-xss],img[src="x"]')].map((e) => e.outerHTML.slice(0, 120)), xss: window.__xss || 0, texte: document.body.innerText });
const DEBORDE = (largeur) => ({
  large: document.documentElement.scrollWidth,
  deborde: [...document.querySelectorAll('main *, .dialogue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > largeur + 1; })
    .map((e) => (e.className && typeof e.className === 'string' ? e.className.slice(0, 40) : e.tagName)).slice(0, 6),
});

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-photos60-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: ECRAN, body: '{}' })).json()).billet;
  await fetch(B + '/api/auth/pin', { method: 'POST', headers: ECRAN, body: JSON.stringify({ pin: PIN }) });
  const jeton = (await (await fetch(B + '/api/auth/connexion', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pin: PIN }) })).json()).jeton;
  const J = { Authorization: `Bearer ${jeton}` };
  const nav = await chromium.launch();
  const errs = [];
  const contexte = async (o, avecJeton) => {
    const c = await nav.newContext(o);
    await c.addInitScript((j) => { try { localStorage.setItem('ydz_assistant', 'fait'); if (j) sessionStorage.setItem('ydz_jeton', j); } catch {} }, avecJeton ? jeton : null);
    return c;
  };
  try {
    // ============================================================== 1. téléphone 390 px : panneau, envoi d'une vraie image
    let ctx = await contexte({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 }, true);
    let p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('téléphone : ' + x.message));
    await p.goto(`${B}/#/reglages/photos`);
    await p.waitForSelector('[data-cle="cp-gestion"]', { timeout: 15000 });
    await p.waitForSelector('[data-cle="cp-gestion"] .vide', { timeout: 8000 }).catch(() => {});
    let r = await p.evaluate(() => ({ t: document.querySelector('[data-cle="cp-gestion"]')?.innerText || '', inter: !!document.querySelector('[data-action="cadre-actif"]'),
      bouton: !!document.querySelector('input[type="file"][data-fichiers="photos-ajouter"][multiple]') }));
    let o = await p.evaluate(DEBORDE, 390);
    verifier('T1', /0 sur 500/.test(r.t) && /Aucune photo/.test(r.t) && /position GPS/.test(r.t) && r.inter && r.bouton && o.large <= 390 && !o.deborde.length,
      'panneau à 390 px : compte, bouton « Ajouter des photos » (plusieurs fichiers), note sur l\'EXIF, rien ne déborde', JSON.stringify(o));
    await p.setInputFiles('input[data-fichiers="photos-ajouter"]', { name: `../../evil${XSS}.png`, mimeType: 'text/html', buffer: png(48, 32) });
    await p.waitForSelector('.cp-grille .cp-case', { timeout: 15000 }).catch(() => {});
    await p.evaluate(() => document.querySelector('.cp-grille')?.scrollIntoView());       // vignettes chargées quand on les voit
    await p.waitForFunction(() => { const i = document.querySelector('.cp-grille img[data-photo]'); return i && i.complete && i.naturalWidth > 0; }, null, { timeout: 10000 }).catch(() => {});
    r = await p.evaluate(() => { const i = document.querySelector('.cp-grille img[data-photo]'); return { n: document.querySelectorAll('.cp-case').length, src: (i?.getAttribute('src') || '').slice(0, 21), w: i?.naturalWidth, leg: document.querySelector('.cp-legende')?.innerText || '' }; });
    const liste = await (await fetch(B + '/api/photos', { headers: ECRAN })).json();
    const fichiers = fs.readdirSync(info.dossier);
    const id = liste.photos?.[0]?.id || '';
    const servi = await fetch(B + `/api/photos/${id}`, { headers: J });
    const octets = Buffer.from(await servi.arrayBuffer());
    verifier('T2', r.n === 1 && r.src === 'data:image/jpeg;base6' && r.w === 48 && /48 × 32/.test(r.leg) && liste.nombre === 1
      && fichiers.sort().join() === [`${id}.png`, `${id}.v.jpg`, 'index.json'].sort().join() && servi.headers.get('content-type') === 'image/png'
      && servi.headers.get('x-content-type-options') === 'nosniff' && !octets.includes('43.6047'),
      'envoi d\'une vraie image (nom « ../../evil<img…>.png », annoncée text/html) : nom généré, type reconnu aux octets, texte GPS retiré, vignette affichée (data: ; depuis la 1.0.65, un petit JPEG gardé à côté de la photo)',
      JSON.stringify({ r, fichiers }));
    r = await p.evaluate(SONDE);
    verifier('T3', !r.actifs.length && !r.xss && !r.texte.includes('evil'), 'nom d\'origine hostile : nulle part dans la page', r.actifs.join(' | '));
    await p.click('[data-action="cadre-actif"]');
    await pause(900);
    o = await p.evaluate(DEBORDE, 390);
    r = await p.evaluate(() => ({ cibles: [...document.querySelectorAll('.cp-reglages .segments button, .cp-reglages .inter, .cp-retirer')].map((b) => Math.round(b.getBoundingClientRect().height)) }));
    verifier('T4', o.large <= 390 && !o.deborde.length && r.cibles.length >= 9 && r.cibles.every((x) => x >= 40),
      'cadre allumé : réglages (durée, ordre, seul, plage, horloge) à 390 px, cibles ≥ 40 px, rien ne déborde', JSON.stringify({ o, c: r.cibles }));
    await ctx.close();

    // ============================================================== 2. écran de la tour : page « Cadre photo »
    await fetch(B + '/api/affichage', { method: 'POST', headers: ECRAN, body: JSON.stringify({ cadre_actif: true, cadre_seul: true, cadre_duree_s: 10, cadre_ordre: 'date' }) });
    ctx = await contexte({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 }, false);
    await ctx.route('**/api/photos', async (route) => {            // une photo illisible en tête (la plus ancienne) : sautée
      const rep = await route.fetch();
      const j = await rep.json();
      j.photos = [{ id: 'f'.repeat(32), type: 'jpeg', octets: 10, largeur: 1, hauteur: 1, ajout: 1 }, { id: XSS, type: 'png', octets: 1, largeur: 1, hauteur: 1, ajout: 2 }, ...j.photos];
      return route.fulfill({ response: rep, json: j });
    });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('écran : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}&affichage=1`);
    await p.waitForSelector('.cadre-photo .cp-calque.visible img.cp-photo', { timeout: 15000 }).catch(() => {});
    await pause(1800);
    r = await p.evaluate(() => {
      const ph = document.querySelector('.cp-calque.visible .cp-photo');
      const z = (s) => Number(getComputedStyle(document.querySelector(s) || document.body).zIndex) || 0;
      return { photo: document.querySelector('.cp-calque.visible')?.dataset.photo, w: ph?.naturalWidth, src: (ph?.getAttribute('src') || '').replace(location.origin + '/', '').slice(0, 11), fit: ph ? getComputedStyle(ph).objectFit : '',
        heure: !!document.querySelector('.cp-heure.bas-droite'), autres: !!document.querySelector('.mosaique, .accueil-tete'), z: z('.cadre-photo') };
    });
    verifier('E1', r.photo === id && r.w === 48 && r.src === 'api/photos/' && r.fit === 'contain' && r.heure && !r.autres && r.z < 4,
      'écran de la tour : seulement le cadre, photo entière (contain) chargée par son cookie, horloge, photo illisible sautée', JSON.stringify(r));
    r = await p.evaluate(SONDE);
    verifier('E2', !r.actifs.length && !r.xss, 'identifiant hostile dans la liste : ignoré (jamais une adresse)', r.actifs.join(' | '));
    await ctx.close();
    await fetch(B + '/api/affichage', { method: 'POST', headers: ECRAN, body: JSON.stringify({ cadre_actif: false }) });

    // ============================================================== 3. rapport du mois (PC et téléphone), textes hostiles
    for (const [w, h, nom] of [[1440, 900, 'PC'], [390, 844, 'téléphone']]) {
      ctx = await contexte({ viewport: { width: w, height: h }, deviceScaleFactor: 2, ...(w < 500 ? { isMobile: true, hasTouch: true } : {}) }, true);
      p = await ctx.newPage();
      p.on('pageerror', (x) => errs.push('rapport : ' + x.message));
      await p.goto(`${B}/#/rapport`);
      await p.waitForSelector('.rm-grille .rm-tuile', { timeout: 15000 }).catch(() => {});
      r = await p.evaluate(() => ({ n: document.querySelectorAll('.rm-tuile').length, mois: document.querySelectorAll('.puce-mois').length, t: document.querySelector('.rm-tete')?.innerText || '' }));
      o = await p.evaluate(DEBORDE, w);
      verifier(nom === 'PC' ? 'R1' : 'R2', r.n === 9 && r.mois === 1 && /jusqu'ici/i.test(r.t) && o.large <= w && !o.deborde.length,
        `rapport du mois (${nom}) : mois en cours « jusqu'ici », 9 tuiles, rien ne déborde`, JSON.stringify({ r: { n: r.n, mois: r.mois }, o }));
      await ctx.close();
    }
    ctx = await contexte({ viewport: { width: 1280, height: 800 } }, true);
    await ctx.route('**/api/rapport', async (route) => {
      const rep = await route.fetch();
      const j = await rep.json();
      const faux = { ...j.courant, mois: '2026-11', nom: XSS, jusqu_ici: false, redemarrages: XSS, temp_moy: XSS, donnees: { octets: XSS, forfait_go: XSS, part_pct: XSS },
        sauvegardes: { reussies: XSS, ratees: 1, verifiees: 0 }, alertes: { crit: 2, warn: XSS, info: 1 } };
      j.mois = [faux, { ...faux, mois: XSS }];
      return route.fulfill({ response: rep, json: j });
    });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('rapport hostile : ' + x.message));
    await p.goto(`${B}/#/rapport/2026-11`);
    await p.waitForSelector('.rm-grille .rm-tuile', { timeout: 15000 }).catch(() => {});
    r = await p.evaluate(SONDE);
    const puces = await p.evaluate(() => document.querySelectorAll('.puce-mois').length);
    verifier('R3', !r.actifs.length && !r.xss && puces === 2 && /Novembre/.test(r.texte), 'rapport aux valeurs hostiles : rien d\'injecté, mois invalide écarté', r.actifs.join(' | '));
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

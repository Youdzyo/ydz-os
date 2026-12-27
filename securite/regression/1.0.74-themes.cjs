// Régression 1.0.74 — « Tableau de bord et thèmes », au navigateur.
//
//   node securite/regression/1.0.74-themes.cjs [dossier des captures]
//
// Démon simulé EN MÉMOIRE sur un port libre de 127.0.0.1 (jamais ydzd --sim) ; l'interface en démonstration est servie par le même démon, avec
// sa vraie CSP. Rien ne part vers Internet. Sections : C contrastes ; E éclair au chargement ; K couleurs en dur ; M modes clair et sombre ;
// R recherche ; F favoris ; L playlists et flash ; T titres au téléphone ; D défauts d'affichage ; Z erreurs.
const { chromium } = require('playwright');
const fs = require('fs'), os = require('os'), path = require('path'), readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src'), CAPTURES = process.argv[2] || '';
const echecs = [];
let bons = 0;
const verifier = (id, ok, texte, detail = '') => {
  console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' && !ok ? ' — ' + (typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 1500) : ''}`);
  if (ok) bons++; else echecs.push(id);
};
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const attendre = async (f, ms = 9000, pas = 80) => { const t = Date.now(); for (;;) { let r = null; try { r = await f(); } catch { r = null; } if (r) return r; if (Date.now() - t > ms) return null; await pause(pas); } };
const PIN = '482915', MECHANT = '<img src=x onerror=window.__xss=1>';
const ACCENTS = ['terracotta', 'mousse', 'lagon', 'azur', 'indigo', 'lilas', 'rose', 'ardoise'];

const SERVICE = String.raw`
import json, os, socket, subprocess, sys, threading, time
sys.path.insert(0, os.path.join(sys.argv[1], "lib"))
sys.dont_write_bytecode = True
class F:
    returncode, stdout, stderr, pid = 0, b"", b"", 0
    def wait(self, *a, **k): return 0
    def communicate(self, *a, **k): return b"", b""
    def poll(self): return 0
subprocess.run = lambda *a, **k: F()
from ydz import auth, config, majydz, mondes, paquet, photos, sauvegarde, visiteur
from ydz.daemon import serve
from ydz.node import Node
from ydz.sim import SimSystem
t = sys.argv[2]
paquet.SAUVEGARDES, paquet.JOURNAL, majydz.DOSSIER = t + "/sv", t + "/paquets.log", t + "/maj"
sauvegarde.DOSSIER_TMP, photos.DOSSIER, mondes.DOSSIER = t + "/sauvegarde-tmp", t + "/cadre-photo", t + "/mondes"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
s = SimSystem("forge", sys.argv[1])
s.resolve = lambda h: "192.168.1.20"
n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False, rotation_s=0))
M = "<img src=x onerror=window.__xss=1>"
n.state.set("routines", {"liste": [{"id": "abcdef01", "nom": "Soirée discrète", "icone": "moon", "actions": [{"type": "musique", "commande": "pause"}], "ecran": False, "jeton": False, "horaire": None},
  {"id": "abcdef02", "nom": "Café", "icone": "sun", "actions": [{"type": "musique", "commande": "pause"}], "ecran": True, "jeton": False, "horaire": None}], "autos": [], "suspendu": False})
n.local.open = False
h = n.hub
h.voisins.liste = lambda seul=False: [{"mac": "02:00:00:aa:bb:01", "ip": "192.168.1.50", "nom": M, "connu": True, "moi": False, "en_ligne": True}]
h.courses.agir({"action": "ajouter", "nom": "Fromage de chèvre"})
n.collector.refresh_docker(); n._raw = n.collector.collect()
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
def boucle():
    while True:
        try:
            h.horloge.tick(); h.ecran_vivant.tick(); h.invites.tick(); h.auth.purger()
            if n.events.listeners: n.events.publish("etat", h.snapshot(n.status()))
        except Exception as ex: print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(1)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
for l in sys.stdin:
    o = json.loads(l)
    for d in (h.favoris.debit, h.apparence.debit, h.playlists.debit, h.invites.debit): d.vus.clear()
    if "eco" in o:
        h.economie = lambda v=o["eco"]: v
        h.infos.agir({"action": "regler", "actif": o["eco"], "entre": False})
    if "plage" in o: n.state.set("affichage", dict(n.state.get("affichage"), nuit_actif=o["plage"], nuit_plage="heures", nuit_debut="19:00", nuit_fin="09:00"))
    if "nuit" in o: h.modes.agir({"mode": "nuit" if o["nuit"] else "normal"}); h.publier()
    print(json.dumps({"favoris": h.favoris.status()["favoris"], "seq": h.musique.seq, "cmd": h.musique.commande, "minuteurs": [x["duree_s"] for x in h.horloge.status()["minuteurs"]],
                      "allumee": h.musique.reglages()["allumee"], "journal": [x["nom"] for x in h.routines.journal], "fils": h.infos.fils}), flush=True)
srv.shutdown()
`;

// Contraste de chaque texte et pictogramme visible contre son fond composé (les ancêtres, la transparence, l'opacité).
const CONTRASTES = () => {
  const rgba = (c) => { const m = /^rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)$/.exec(c); if (m) return [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]]; const s = /^color\(srgb ([\d.e-]+) ([\d.e-]+) ([\d.e-]+)(?: \/ ([\d.]+))?\)$/.exec(c); return s ? [s[1] * 255, s[2] * 255, s[3] * 255, s[4] === undefined ? 1 : +s[4]] : [0, 0, 0, 0]; };
  const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const sur = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const fond = (el) => { const p = []; for (let e = el; e; e = e.parentElement) { const c = rgba(getComputedStyle(e).backgroundColor); if (c[3]) p.push(c); if (c[3] === 1) break; } let b = p.length && p[p.length - 1][3] === 1 ? p.pop() : rgba(getComputedStyle(document.documentElement).backgroundColor); while (p.length) b = sur(p.pop(), b); return b; };
  const op = (el) => { let o = 1; for (let e = el; e; e = e.parentElement) o *= +getComputedStyle(e).opacity; return o; };
  const vu = (el) => { const r = el.getBoundingClientRect(), s = getComputedStyle(el); return r.width && r.height && s.visibility !== 'hidden' && op(el) > .3 && !el.closest(':disabled, .occupe, .bag-portrait'); };
  const k = (el, coul) => { const b = fond(el), c = rgba(coul); c[3] *= op(el); const f = sur(c, b), x = lum(f), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
  const mauvais = [], w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n = 0;
  while (w.nextNode()) { const el = w.currentNode.parentElement; if (!w.currentNode.nodeValue.trim() || !el || el.closest('script,style,noscript,svg') || !vu(el)) continue; n++;
    const s = getComputedStyle(el), px = parseFloat(s.fontSize), grand = px >= 24 || (px >= 18.6 && +s.fontWeight >= 600), c = k(el, s.color);
    if (c < (grand ? 3 : 4.5) - .005) mauvais.push(`${el.tagName}.${el.className} « ${w.currentNode.nodeValue.trim().slice(0, 20)} » ${c.toFixed(2)}`); }
  for (const el of document.querySelectorAll('svg.ic')) if (vu(el)) { const c = k(el, getComputedStyle(el).color); if (c < 2.995) mauvais.push(`picto ${el.querySelector('use')?.getAttribute('href')} dans ${el.parentElement.className} ${c.toFixed(2)}`); }
  return { n, mauvais: [...new Set(mauvais)] };
};

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-th74-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const suite = () => new Promise((res, rej) => { const m = setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000); lignes.once('line', (l) => { clearTimeout(m); res(JSON.parse(l)); }); });
  const info = await suite();
  let file = Promise.resolve();
  const dire = (o = {}) => (file = file.then(async () => { const r = suite(); service.stdin.write(JSON.stringify(o) + '\n'); return r; }));
  const B = `http://127.0.0.1:${info.port}`, J = { 'Content-Type': 'application/json' }, ECRAN = { 'X-YDZ-Local': info.ecran, ...J };
  const req = async (m, route, corps, h = ECRAN) => { const r = await fetch(B + route, { method: m, headers: h, body: corps === undefined ? undefined : JSON.stringify(corps) }); return { s: r.status, j: await r.json() }; };
  await req('POST', '/api/auth/pin', { pin: PIN });
  const jeton = (await req('POST', '/api/auth/connexion', { pin: PIN }, J)).j.jeton;
  const nav = await chromium.launch(), errs = [];
  const ouvrir = async (o, nom, ls = {}, ss = {}) => {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 800 }, locale: 'fr-FR', timezoneId: 'Europe/Paris', ...o });
    await ctx.addInitScript(([a, b]) => { try { localStorage.setItem('ydz_assistant', 'fait'); if (!sessionStorage.getItem('__pret')) { for (const k in a) localStorage.setItem(k, a[k]); for (const k in b) sessionStorage.setItem(k, b[k]); sessionStorage.setItem('__pret', '1'); } } catch { } }, [ls, ss]);
    const p = await ctx.newPage(), lues = [];
    p.on('request', (r) => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/')) lues.push(`${r.method()} ${u.pathname}`); if (u.hostname !== '127.0.0.1' && !u.protocol.startsWith('data') && !u.protocol.startsWith('blob')) errs.push(`${nom} : requête vers ${u.host}`); });
    p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
    p.on('console', (m) => { if (/sans gestionnaire/.test(m.text()) || m.type() === 'error' && /Content Security/.test(m.text()) && !/7681/.test(m.text())) errs.push(`${nom} : ${m.text()}`); });
    return { ctx, p, lues };
  };
  const pret = async (p) => { await p.waitForFunction(() => document.documentElement.classList.contains('pret') && document.querySelector('#ydz > *'), null, { timeout: 30000 }); await pause(500); };
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const theme = (p) => p.evaluate(() => [document.documentElement.dataset.theme, document.documentElement.dataset.accent, getComputedStyle(document.body).backgroundColor, document.querySelector('meta[name=theme-color]').content, document.querySelector('meta[name=color-scheme]').content]);
  const capture = async (p, nom) => { if (CAPTURES) { fs.mkdirSync(CAPTURES, { recursive: true }); await p.screenshot({ path: path.join(CAPTURES, nom) }); } };
  const NOIR = 'rgb(0, 0, 0)', CLAIR = 'rgb(244, 240, 234)';
  try {
    // ============================================================================== C : contrastes des jetons, chaque teinte, clair et sombre
    const A = await ouvrir({}, 'thèmes'), p = A.p;
    await p.goto(`${B}/?demo=1#/reglages/apparence`); await pret(p);
    const proches = await p.evaluate(([accents, r]) => {
      const lab = (v) => { const d = document.createElement('i'); d.style.color = v; document.body.append(d); const m = /(\d+), (\d+), (\d+)/.exec(getComputedStyle(d).color).slice(1).map((x) => { x /= 255; return x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; }); d.remove();
        const f = (t) => (t > .008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116), [x, y, z] = [(.4124 * m[0] + .3576 * m[1] + .1805 * m[2]) / .95047, .2126 * m[0] + .7152 * m[1] + .0722 * m[2], (.0193 * m[0] + .1192 * m[1] + .9505 * m[2]) / 1.08883].map(f); return [116 * y - 16, 500 * (x - y), 200 * (y - z)]; };
      const e = document.documentElement, avant = [e.dataset.theme, e.dataset.accent], out = [];
      for (const t of ['sombre', 'clair']) for (const a of accents) { e.dataset.theme = t; e.dataset.accent = a; for (const s of ['ok', 'warn', 'crit']) { const d = Math.hypot(...lab('var(--accent)').map((v, i) => v - lab(`var(--${s})`)[i])); if (d < (a === 'terracotta' ? 18 : r)) out.push([t, a, s, d.toFixed(1)]); } }
      [e.dataset.theme, e.dataset.accent] = avant; return out; }, [ACCENTS, 24]);
    verifier('C0', !proches.length, 'A74-09 : aucune teinte ne se confond avec « tout va bien », « à surveiller » ou « critique » (ΔE 24 au moins ; Braise, celle de toujours : 18)', proches);
    const mesures = await p.evaluate((accents) => {
      const rgb = (v) => { const d = document.createElement('i'); d.style.color = v; document.body.append(d); const m = /(\d+), (\d+), (\d+)/.exec(getComputedStyle(d).color); d.remove(); return m.slice(1).map(Number); };
      const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
      const cr = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
      const mix = (f, b, a) => f.map((v, i) => v * a + b[i] * (1 - a));
      const R = document.documentElement, s = () => getComputedStyle(R), J = (n) => s().getPropertyValue(n).trim(), out = [];
      const garde = [R.dataset.theme, R.dataset.accent];
      for (const t of ['sombre', 'clair']) for (const a of accents) {
        R.dataset.theme = t; R.dataset.accent = a;
        const c = (n) => rgb(J(n)), F = ['--fond', '--surface', '--surface-2'].map(c), F3 = c('--surface-3'), al = t === 'clair' ? .1 : .14, min = (f, l) => Math.min(...l.map((x) => cr(f, x)));
        const teintes = F.map((x) => mix(c('--accent'), x, al)), r = { theme: t, accent: a };
        r.texte = min(c('--texte'), [...F, F3]); r.texte2 = min(c('--texte-2'), [...F, F3]); r.texte3 = min(c('--texte-3'), [...F, F3]);
        r.lien = min(c('--accent-clair'), [...F, F3, ...teintes]); r.bouton = cr(c('--sur-accent'), c('--accent')); r.accentTexte = min(c('--accent-texte'), teintes); r.accentGrand = min(c('--accent'), F);
        r.etats = Math.min(...['ok', 'warn', 'crit'].map((n) => min(c(`--${n}`), F))); r.etatsTeintes = Math.min(...['ok', 'warn', 'crit'].map((n) => min(c(`--${n}-texte`), F.map((x) => mix(c(`--${n}`), x, .14))))); r.danger = cr(c('--sur-crit'), c('--crit'));
        r.sens = Math.min(...['nuit', 'cinema', 'travail', 'soleil', 'pause', 'pluie', 'bleu'].map((n) => min(c(`--t-${n}`), F)));
        out.push(r);
      }
      [R.dataset.theme, R.dataset.accent] = garde;
      return out;
    }, ACCENTS);
    const seuils = { texte: 4.5, texte2: 4.5, texte3: 4.5, lien: 4.5, bouton: 4.5, accentTexte: 4.5, accentGrand: 3, etats: 4.5, etatsTeintes: 4.5, danger: 4.5, sens: 4.5 };
    const rates = mesures.flatMap((m) => Object.keys(seuils).filter((k) => m[k] < seuils[k]).map((k) => `${m.theme}/${m.accent} ${k} ${m[k].toFixed(2)}`));
    verifier('C1', mesures.length === 16 && !rates.length, 'huit teintes × clair et sombre : texte 4,5:1 au moins, grands aplats et pictogrammes 3:1', rates);
    if (CAPTURES) fs.mkdirSync(CAPTURES, { recursive: true });
    if (CAPTURES) fs.writeFileSync(path.join(CAPTURES, 'contrastes.json'), JSON.stringify(mesures.map((m) => Object.fromEntries(Object.entries(m).map(([k, v]) => [k, typeof v === 'number' ? Math.round(v * 100) / 100 : v]))), null, 1));
    const nets = await p.evaluate(() => { const R = document.documentElement, lire = () => ['ok', 'warn', 'crit'].map((n) => getComputedStyle(R).getPropertyValue(`--${n}-rvb`).split(',').map(Number)); const s = lire(); R.dataset.theme = 'clair'; const c = lire(); R.dataset.theme = 'sombre'; return [s, c].map(([o, w, k]) => o[1] > o[0] && o[1] > o[2] && k[0] > k[1] * 1.5 && k[0] > k[2] * 1.5 && w[0] > w[2] * 2 && w[1] > w[2]); });
    verifier('C2', nets[0] && nets[1], 'vert, ambre et rouge restent vert, ambre et rouge dans les deux thèmes');

    // ============================================================================== E : aucun éclair au chargement
    for (const [id, ls, attendu, fond, meta] of [['E1', { ydz_theme: 'clair', ydz_accent: 'azur' }, 'clair', CLAIR, '#f4f0ea'], ['E2', {}, 'sombre', NOIR, '#000000']]) {
      const X = await ouvrir({}, id, ls);
      await X.ctx.addInitScript(() => { window.__themes = []; const voir = () => { const t = document.documentElement?.dataset?.theme; if (t && window.__themes.at(-1) !== t) window.__themes.push(t); }; new MutationObserver(voir).observe(document, { subtree: true, attributes: true, childList: true, attributeFilter: ['data-theme'] }); });
      let lacher; const retenu = new Promise((r) => { lacher = r; });
      await X.p.route('**/js/main.js', async (r) => { await retenu; await r.continue(); });
      await X.p.goto(`${B}/?demo=1`, { waitUntil: 'commit' });
      const avant = await attendre(() => X.p.evaluate(() => { const s = document.body && getComputedStyle(document.body); return s && document.querySelector('#ydz') && getComputedStyle(document.documentElement).getPropertyValue('--fond') ? [document.documentElement.dataset.theme, s.backgroundColor, getComputedStyle(document.documentElement).backgroundColor, document.querySelector('meta[name=theme-color]').content] : null; }));
      const image = await X.p.screenshot({ clip: { x: 4, y: 4, width: 2, height: 2 } });
      lacher(); await pret(X.p);
      const themes = await X.p.evaluate(() => window.__themes), fin = await theme(X.p);
      verifier(id, avant && avant[0] === attendu && avant[1] === fond && avant[2] === fond && avant[3] === meta && themes.length === 1 && themes[0] === attendu && fin[2] === fond && image.length > 0, `${attendu} : le fond est déjà le bon avant que le programme ne charge, et ne change jamais`, { avant, themes, fin });
      if (id === 'E2') verifier('E3', fin[1] === 'terracotta' && fin[4] === 'dark', 'rien de choisi : sombre et orange, comme avant', fin);
      await X.ctx.close();
    }

    for (const [id, ancien, nouveau] of [['E4', 'ambre', 'mousse'], ['E5', 'sauge', 'lagon']]) {   // teintes d'avant la 1.0.74 qui n'existent plus
      const X = await ouvrir({}, id, { ydz_accent: ancien });
      await X.p.goto(`${B}/?demo=1`, { waitUntil: 'commit' }); await pret(X.p);
      const fin = await theme(X.p), garde = await X.p.evaluate(() => localStorage.getItem('ydz_accent'));
      verifier(id, fin[1] === nouveau && garde === nouveau, `un appareil qui avait choisi « ${ancien} » passe à « ${nouveau} », pas à la teinte par défaut`, { fin, garde });
      await X.ctx.close();
    }

    // ============================================================================== K : aucune couleur en dur oubliée
    // Permis hors de themes.css : ce qui garde ses couleurs exprès (calques toujours sombres, ciel, veilleuse, post-it, pièces des jeux, QR, portraits, impression).
    const PERMIS = /\.(nuit|voile-veille|cadre-photo|cp-|galerie|dlg-galerie|ga-|photo-jour|pj-|aube|eco-|evm-disque|ciel|ev-(calque|message|critique|wifi|veilleuse|teintes)|t-(ambre|peche|corail|rose|miel)|tb-(note|couleur|fait|compte)|mj-|bag-portrait|ag-postit|ag-apercu-canvas|ag-perso-choix|nuance|alerte-ecran|jn-lune|trophee-ok|apercu-ecran|ag-scene\.plein|mini-badge|terminal-cadre|sonnerie|scene:has\(> \.ciel\))/;
    const durs = [];
    for (const f of fs.readdirSync(path.join(SRC, 'ui/css')).filter((x) => x !== 'themes.css')) {
      const t = fs.readFileSync(path.join(SRC, 'ui/css', f), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/@media print \{[\s\S]*?\n\}/g, '');
      for (const m of t.matchAll(/([^{}]+)\{([^{}]*)\}/g)) if (/#[0-9a-f]{3,8}\b|\brgba?\(\s*\d/i.test(m[2]) && !PERMIS.test(m[1])) durs.push(`${f} ${m[1].trim().slice(0, 60)} : ${/#[0-9a-f]{3,8}\b|\brgba?\([^)]*\)/i.exec(m[2])[0]}`);
    }
    verifier('K1', !durs.length, 'feuilles de style : aucune couleur en dur hors de themes.css et des calques qui gardent les leurs', durs);
    const pages = ['accueil', 'apps', 'apps/sante', 'stockage', 'reseau', 'historique', 'labo/pi', 'labo/securite', 'agents', 'iphone', 'routines', 'routines/autos', 'ecran', 'quotidien/courses', 'quotidien/meteo', 'jeux/serveur', 'jeux/joueurs', 'scene/niveau', 'scene/jeux',
      'rapport', 'rapport/semaine', 'alertes', 'sante', 'sante/journal', 'reglages/ventilateur', 'reglages/apparence', 'reglages/musique', 'reglages/donnees', 'reglages/code-pin', 'reglages/badges', 'reglages/agents', 'reglages/visiteurs'];
    for (const [id, t] of [['K2', 'clair'], ['K3', 'sombre']]) {
      const X = await ouvrir({}, id, { ydz_theme: t }), mauvais = {}; let textes = 0;
      await X.p.goto(`${B}/?demo=1&favoris=1&playlists=1&flash=1`); await pret(X.p);
      for (const h of pages) { await X.p.evaluate((x) => { location.hash = `#/${x}`; }, h); await pause(620); const r = await X.p.evaluate(CONTRASTES); textes += r.n; if (r.mauvais.length) mauvais[h] = r.mauvais.slice(0, 5); }
      for (const [nom, js] of [['palette', "import('/js/palette.js').then((m) => m.ouvrirPalette())"], ['favoris', "import('/js/favoris.js').then((m) => m.ouvrirFavoris())"], ['minuteur', "import('/js/horloge.js').then((m) => m.ouvrirHorloge())"], ['mode', "import('/js/vues/donnees.js').then((m) => m.ouvrirMode('cinema'))"], ['trophées', "import('/js/vues/accueil.js').then((m) => m.ouvrirTrophees())"], ['messages', "import('/js/noyau.js').then((m) => { m.toast('Non', 'erreur'); m.toast('Oui', 'ok'); })"]]) {
        await X.p.evaluate(js); await pause(700); const r = await X.p.evaluate(CONTRASTES); textes += r.n; if (r.mauvais.length) mauvais[nom] = r.mauvais.slice(0, 5);
        await X.p.evaluate("import('/js/noyau.js').then((m) => { while (m.dialogues.length) m.dialogueCourant().fermer(); })"); await pause(150);
      }
      verifier(id, textes > 2000 && !Object.keys(mauvais).length, `${t} : ${textes} textes et pictogrammes de ${pages.length} pages et 6 dialogues, tous lisibles`, mauvais);
      await X.ctx.close();
      const ecr = {};
      for (let i = 0; i < 5; i++) { const Y = await ouvrir({ viewport: { width: 1024, height: 600 } }, `${id} écran`, { ydz_theme: t }); await Y.p.goto(`${B}/?demo=1&affichage=1&favoris=1&pas=1&page=${i}`); await pret(Y.p); await pause(500); const r = await Y.p.evaluate(CONTRASTES); if (r.mauvais.length) ecr[i] = r.mauvais.slice(0, 5); await Y.ctx.close(); }
      verifier(`${id}e`, !Object.keys(ecr).length, `${t} : les cinq pages de l'écran de la tour`, ecr);
    }

    // ============================================================================== M : les quatre modes, sans recharger
    await p.evaluate(() => { window.__meme = 1; });
    const lu0 = A.lues.length;
    await p.click('[data-action="ap-theme"][data-id="clair"]'); await pause(200);
    const m1 = await theme(p);
    await p.click('[data-action="ap-accent"][data-id="lagon"]'); await pause(200);
    const m2 = await theme(p);
    await p.emulateMedia({ colorScheme: 'dark' }); await p.click('[data-action="ap-theme"][data-id="appareil"]'); await pause(200); const s1 = (await theme(p))[0];
    await p.emulateMedia({ colorScheme: 'light' }); await pause(200); const s2 = (await theme(p))[0];
    verifier('M1', m1[0] === 'clair' && m1[2] === CLAIR && m1[3] === '#f4f0ea' && m1[4] === 'light' && m2[1] === 'lagon' && s1 === 'sombre' && s2 === 'clair' && await p.evaluate(() => window.__meme === 1) && A.lues.length === lu0, 'clair, teinte, « comme l\'appareil » : tout de suite, sans recharger ni rien demander', { m1, m2, s1, s2 });
    await p.click('[data-action="ap-suivre"]'); await pause(200);
    const suivi = await theme(p);
    await p.click('[data-action="ap-tour-theme"][data-id="clair"]'); await attendre(async () => (await theme(p))[0] === 'clair');
    const suivi2 = await theme(p);
    verifier('M2', suivi[0] === 'sombre' && suivi[1] === 'terracotta' && suivi2[0] === 'clair', 'sans choix ici, l\'appareil suit le défaut de la tour', [suivi, suivi2]);
    await A.ctx.close();
    for (const [id, quand, attendu] of [['M3', '2026-06-15T13:00:00+02:00', 'clair'], ['M4', '2026-06-15T23:30:00+02:00', 'sombre'], ['M5', '2026-12-15T06:30:00+01:00', 'sombre']]) {
      const X = await ouvrir({}, id, { ydz_theme: 'soleil', ydz_theme_vu: JSON.stringify({ theme: 'sombre', accent: 'terracotta', lever: quand.includes('-06-') ? '06:12' : '08:18', coucher: quand.includes('-06-') ? '21:38' : '17:18' }) });
      await X.p.clock.setFixedTime(new Date(quand)); await X.p.goto(`${B}/js/theme-tot.js`);
      const t = await X.p.evaluate(async () => { const s = document.createElement('script'); s.src = '/js/theme-tot.js'; await new Promise((r) => { s.onload = r; document.head.append(s); }); return document.documentElement.dataset.theme; });
      verifier(id, t === attendu, `selon le soleil, le ${quand.slice(0, 16)} : ${attendu}`, t);
      await X.ctx.close();
    }
    {
      // l'écran de la tour (le vrai démon) : clair, puis le mode Nuit : sombre quoi qu'il arrive, y compris au rechargement
      const X = await ouvrir({ viewport: { width: 1024, height: 600 }, extraHTTPHeaders: { 'X-YDZ-Local': info.ecran } }, 'nuit', { ydz_theme: 'clair' });
      await X.p.goto(`${B}/?affichage=1`); await pret(X.p);
      const jour = (await theme(X.p))[0];
      await dire({ nuit: true });
      const nuit = await attendre(async () => (await theme(X.p))[0] === 'sombre');
      await X.p.reload(); await pret(X.p); const recharge = (await theme(X.p))[0];
      await dire({ nuit: false });
      const retour = await attendre(async () => (await theme(X.p))[0] === 'clair');
      verifier('M6', jour === 'clair' && nuit && recharge === 'sombre' && retour, 'écran de la tour en clair : le mode Nuit le rend sombre, rechargement compris ; au matin il redevient clair', [jour, nuit, recharge, retour]);
      await X.ctx.close();
    }

    {   // A74-04 : la tour est en clair, l'écran dans sa nuit : au rechargement, jamais un instant de clair, même si l'état tarde
      await req('POST', '/api/apparence', { theme: 'clair' }); await dire({ nuit: true });
      const X = await ouvrir({ viewport: { width: 1024, height: 600 }, extraHTTPHeaders: { 'X-YDZ-Local': info.ecran } }, 'nuit', { ydz_theme_vu: JSON.stringify({ theme: 'clair', accent: 'terracotta', lever: '08:16', coucher: '17:17', nuit: true }) });
      await X.ctx.addInitScript(() => { window.__themes = []; new MutationObserver(() => { const t = document.documentElement?.dataset.theme; if (t && window.__themes.at(-1) !== t) window.__themes.push(t); }).observe(document, { subtree: true, attributes: true, childList: true, attributeFilter: ['data-theme'] }); });
      await X.ctx.route('**/api/{etat,events}*', async (r) => { await pause(1200); await r.continue().catch(() => {}); });
      await X.p.goto(`${B}/?affichage=1`); await pret(X.p); await pause(800);
      const vus = await X.p.evaluate(() => window.__themes);
      verifier('M7', vus.join() === 'sombre', 'écran dans sa nuit, tour en clair : aucun éclair clair au rechargement, même quand l\'état tarde', vus);
      await dire({ nuit: false }); await req('POST', '/api/apparence', { theme: 'sombre' }); await X.ctx.close();
    }

    // ============================================================================== R : la recherche (vrai démon)
    const T = await ouvrir(TEL, 'téléphone', {}, { ydz_jeton: jeton }), q = T.p;
    await q.goto(`${B}/`); await pret(q); await pause(1200);
    const neufs = T.lues.filter((x) => /favoris|playlists|apparence|infos|scene|sondes/.test(x));      // (/api/courses : la 1.0.73 lit au départ une liste qui existe)
    verifier('R0', !neufs.length, 'à l\'installation : la page ne demande rien de plus (ni favoris, ni playlists, ni titres)', neufs);
    const L0 = T.lues.length;
    await q.tap('[data-action="palette"]'); await q.waitForSelector('.palette-champ');
    await pause(1500);
    const ouverte = T.lues.slice(L0), n1 = ouverte.length;
    const taper = async (pg, x) => { await pg.fill('.palette-champ', x); await pg.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r))))); await pause(220); return pg.evaluate(() => [...document.querySelectorAll('.palette-liste section')].map((s) => [s.querySelector('h3').firstChild.nodeValue, [...s.querySelectorAll('.palette-ligne')].map((l) => [l.querySelector('.palette-nom').textContent, l.querySelector('.palette-cat').textContent])])); };
    const a = (g, nom) => g.some(([, l]) => l.some(([x]) => x.includes(nom)));
    const r1 = await taper(q, 'chevre'), r2 = await taper(q, 'sauvgarde'), r3 = await taper(q, 'SANTÉ du pi'), r4 = await taper(q, 'soiree'), r5 = await taper(q, 'reglage sauvegarde');
    verifier('R1', a(r1, 'Fromage de chèvre') && a(r2, 'Sauvegarde') && a(r3, 'Santé du Pi') && a(r4, 'Soirée discrète'), 'sans accent, en capitales, avec une faute : trouvé', [r1, r2, r4]);
    verifier('R2', r5.some(([, l]) => l.some(([x, c]) => x === 'Sauvegarde' && c === 'Réglages')) && r1[0][0] === 'Courses', 'groupés, avec leur chemin', r5);
    await taper(q, '192.168.1.50');
    verifier('R3', await q.evaluate((m) => document.querySelector('.palette-nom')?.textContent === m && !window.__xss && !document.querySelector('.palette-liste img'), MECHANT), 'un nom d\'appareil hostile s\'affiche en texte');
    verifier('R4', ouverte.every((x) => x.startsWith('GET ')) && n1 <= 7 && !ouverte.some((x) => /connexions|bilan|codes-invites|presence|activite/.test(x)) && T.lues.length === L0 + n1, 'elle ne lit que des routes ordinaires, à l\'ouverture, et rien en tapant', ouverte);
    const g = await taper(q, 'minuteur 3 min'); await q.keyboard.press('Enter');
    const lance = await attendre(async () => (await dire()).minuteurs.includes(180), 15000), fermee = await attendre(async () => !(await q.$('.palette')));
    verifier('R5', g[0][1][0][0] === 'Lancer un minuteur de 3 min' && lance && fermee, '« minuteur 3 min », Entrée : il est lancé', [g, lance, fermee, await dire(), T.lues.slice(-6)]);
    const Lx = T.lues.length;
    await q.tap('[data-action="palette"]'); await q.waitForSelector('.palette-champ'); await pause(500);
    const relu = T.lues.slice(Lx).filter((x) => !/horloge|events|etat/.test(x));
    verifier('R6', !relu.length, 'rouverte tout de suite : le cache court suffit', relu);
    await taper(q, 'musique'); const sel = () => q.evaluate(() => [...document.querySelectorAll('.palette-ligne')].findIndex((x) => x.classList.contains('actif')));
    const k0 = await sel(); await q.keyboard.press('ArrowDown'); await q.keyboard.press('ArrowDown'); await pause(150); const k2 = await sel(); await q.keyboard.press('ArrowUp'); await pause(150); const k1 = await sel(); await q.keyboard.press('ArrowUp'); await q.keyboard.press('ArrowUp'); await pause(150); const kf = await sel(), nb = await q.locator('.palette-ligne').count();
    await q.keyboard.press('Escape'); await pause(200);
    verifier('R7', k0 === 0 && k2 === 2 && k1 === 1 && kf === nb - 1 && !(await q.$('.palette')), 'flèches (en boucle) et Échap', [k0, k2, k1, kf, nb]);
    await q.tap('[data-action="palette"]'); await q.waitForSelector('.palette-champ'); await taper(q, 'sondes'); await q.keyboard.press('Enter'); await pause(600);
    const h1 = await q.evaluate(() => location.hash); await q.tap('[data-action="palette"]'); await q.waitForSelector('.palette-champ'); await pause(300);
    const rec = await q.evaluate(() => [document.querySelector('.palette-liste h3').textContent, document.querySelector('.palette-nom').textContent, sessionStorage.getItem('ydz_recherche_recents'), localStorage.getItem('ydz_recherche_recents')]);
    verifier('R8', h1 === '#/labo/sondes' && rec[0] === 'Récents' && /Sondes/.test(rec[1]) && rec[3] === null && JSON.stringify(JSON.parse(rec[2])[0]) === '["Pages","Sondes de disponibilité (box, NAS, site)","Labo"]' && !/minuteur 3/.test(rec[2]), 'récents : le nom et la destination, dans l\'onglet seulement, jamais les mots tapés', [h1, rec]);
    await q.keyboard.press('Escape');
    await q.tap('[data-action="palette"]'); await q.waitForSelector('.palette-champ'); await taper(q, 'stockage');
    await q.evaluate(() => { const c = document.querySelector('.palette-champ'); c.value = 'terminal'; c.dispatchEvent(new Event('input', { bubbles: true })); c.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })); });
    verifier('R8b', !!(await attendre(() => q.evaluate(() => location.hash === '#/terminal'))), 'Entrée tapée très vite : le résultat du texte écrit, pas celui d\'avant');
    {   // A74-03, A74-06, verrou tenu par la tour (1.0.73) : un second téléphone, avec sa session
      const j2 = (await req('POST', '/api/auth/connexion', { pin: PIN }, J)).j.jeton, W = await ouvrir(TEL, 'second téléphone', {}, { ydz_jeton: j2 }), w = W.p;
      await w.goto(`${B}/`); await pret(w); await w.tap('[data-action="palette"]'); await w.waitForSelector('.palette-champ'); await pause(1200);
      await taper(w, '192.168.1.50'); await w.keyboard.press('Enter'); await pause(500);
      const garde = await w.evaluate(() => JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage).filter(([k]) => k !== 'ydz_jeton')]));
      verifier('R13', garde.includes('[[\\"Appareils\\",') && !/02:00:00|aa:bb|192\.168\.1\.50/i.test(garde), 'un appareil choisi : son nom et « Réseau », ni son adresse matérielle, ni son adresse IP', garde);
      await w.tap('[data-action="palette"]'); await w.waitForSelector('.palette-champ'); await pause(300); await taper(w, 'fromage');
      const avant = await w.evaluate(() => /Fromage de chèvre/.test(document.querySelector('.palette').innerText));
      await req('POST', '/api/auth/deconnexion', {}, { Authorization: `Bearer ${j2}`, ...J });          // la tour ferme la session : la page n'a rien fait
      const ferme = await attendre(() => w.evaluate(() => document.documentElement.classList.contains('verrouille') && !document.querySelector('.palette')), 20000);
      const reste = await w.evaluate(async () => { const m = await import('/js/palette.js'); return [m.chercher('fromage').some((g) => g.l.some((c) => /Fromage/.test(c.nom))), m.chercher('')[0].titre === 'Récents', sessionStorage.getItem('ydz_recherche_recents'), document.body.innerText.includes('Fromage')]; });
      verifier('R14', avant && ferme && !reste[0] && !reste[1] && reste[2] === null && !reste[3], 'session fermée par la tour, recherche ouverte : elle se ferme et ne garde ni liste, ni récents', [avant, ferme, reste]);
      await W.ctx.close();
    }
    // l'écran sans code : seulement ce qu'il voit déjà ; jamais le code demandé
    const E = await ouvrir({ viewport: { width: 1280, height: 800 }, hasTouch: true, extraHTTPHeaders: { 'X-YDZ-Local': info.ecran } }, 'écran'), e = E.p;
    await e.goto(`${B}/`); await pret(e);
    await e.keyboard.press('Control+k'); await e.waitForSelector('.palette-champ'); await pause(1500);
    const e1 = await taper(e, 'soiree discrete'), e2 = await taper(e, 'cafe');
    verifier('R9', !a(e1, 'Soirée discrète') && a(e2, 'Café') && !(await e.$('.dialogue.pin')), 'écran sans code : la routine non marquée n\'y est pas, celle qui l\'est oui ; aucun code demandé', [e1, e2]);
    await taper(e, 'pomodoro'); await e.keyboard.press('Enter'); await pause(400);
    await e.keyboard.press('Control+k'); await e.waitForSelector('.palette-champ'); await pause(300);
    const plein = await e.evaluate(async () => { const m = await import('/js/palette.js'); return [m.chercher('fromage').length > 0, m.chercher('')[0].titre]; });
    await req('POST', '/api/invites', { duree: '2h' });
    const vide = await attendre(() => e.evaluate(async () => { if (document.querySelector('.palette')) return null; const m = await import('/js/palette.js'); return !m.chercher('fromage').some((g) => g.l.some((c) => /Fromage/.test(c.nom))) && m.chercher('')[0].titre !== 'Récents' && sessionStorage.getItem('ydz_recherche_recents') === null; }));
    verifier('R15', plein[0] && plein[1] === 'Récents' && vide, 'entrée en mode Invités, recherche ouverte : elle se ferme, sa liste et ses récents sont vidés', [plein, vide]);
    await attendre(() => e.evaluate(() => document.documentElement.classList.contains('affichage')));
    await e.keyboard.press('Control+k'); await e.evaluate(() => import('/js/palette.js').then((m) => m.ouvrirPalette())); await pause(400);
    verifier('R10', !(await e.$('.palette')), 'mode Invités : la recherche ne s\'ouvre pas');
    await req('POST', '/api/invites', { quitter: true }, { Authorization: `Bearer ${jeton}`, ...J });
    const V = await ouvrir({}, 'verrouillé'); await V.p.goto(`${B}/`); await pause(1500); await V.p.keyboard.press('Control+k'); await V.p.evaluate(() => import('/js/palette.js').then((m) => { m.ouvrirPalette(); })); await pause(400);
    verifier('R11', !(await V.p.$('.palette')), 'appareil verrouillé : pas de recherche'); await V.ctx.close();
    // vitesse, en démonstration : 135 apps au catalogue, plus de 250 possibilités, puis 500
    const P = await ouvrir({}, 'vitesse'); await P.p.goto(`${B}/?demo=1`); await pret(P.p); await pause(2500);
    const vit = await P.p.evaluate(async () => {
      const m = await import('/js/palette.js'), deux = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      const t0 = performance.now(); m.ouvrirPalette(); while (!document.querySelector('.palette-champ')) await new Promise((r) => requestAnimationFrame(r)); const ouvre = performance.now() - t0;
      await new Promise((r) => setTimeout(r, 1500));
      const base = [...Array(500)].map((_, i) => { const nom = `Élément numéro ${i} ${['jardin', 'cuisine', 'musique', 'serveur'][i % 4]}`, s = m.simple(nom); return { groupe: ['Apps', 'Appareils', 'Pages'][i % 3], nom, cle: `x${i}`, _n: s, _m: s.split(' '), _s: ['essai'] }; });
      const t1 = performance.now(); for (const x of ['j', 'jar', 'jardn', 'serveur 42', 'zzzz', 'musique', 'element', 'cuisin', 'numero 1', 'e']) m.chercher(x, base); const cherche = (performance.now() - t1) / 10;
      const c = document.querySelector('.palette-champ'), l = []; for (const x of ['m', 'mu', 'mus', 'musi', 'musique']) { const a0 = performance.now(); c.value = x; c.dispatchEvent(new Event('input', { bubbles: true })); await deux(); l.push(performance.now() - a0); }
      return { ouvre, cherche, frappe: Math.max(...l) };
    });
    verifier('R12', vit.ouvre < 150 && vit.cherche < 16 && vit.frappe < 150, `ouverte en ${Math.round(vit.ouvre)} ms ; 500 possibilités filtrées en ${vit.cherche.toFixed(1)} ms ; pire frappe affichée en ${Math.round(vit.frappe)} ms`, vit);
    await P.ctx.close();

    {   // A74-07 : économie de données ; A74-02 : la nuit dite à côté des heures (vrais réglages de la tour)
      await dire({ eco: true, plage: true });
      await q.evaluate(() => { location.hash = '#/reglages/musique'; }); await q.waitForSelector('.flash-fixe', { timeout: 9000 });
      const nuits = await q.evaluate(() => [...document.querySelectorAll('.flash-nuit')].map((x) => x.innerText.trim()));
      verifier('L6', nuits.length === 2 && nuits.every((x) => x === 'À cette heure l\'écran est en nuit (19:00 → 09:00) : le flash ne sera pas lu.'), 'flash à 8 h et 19 h 30, écran en nuit de 19 h à 9 h : la page le dit à côté de chaque heure', nuits);
      await q.evaluate(() => { import('/js/musique.js').then((m) => m.lireLesTitres()); });
      const mot = await attendre(() => q.evaluate(() => /Économie de données : la tour n'a encore aucun titre/.test(document.querySelector('.messages')?.innerText || '')));
      const f0 = (await dire()).fils; await q.evaluate(() => document.querySelector('[data-action="flash-actualiser"]').click());
      const f1 = await attendre(async () => (await dire()).fils === 1);
      verifier('L7', mot && f0 === 0 && f1, 'économie de données : « Lire les titres » ne va rien chercher et le dit ; « Actualiser » le peut encore', [mot, f0, f1]);
      await dire({ eco: false, plage: false });
    }

    // ============================================================================== F : favoris (vrai démon)
    await q.evaluate(() => { location.hash = '#/apps'; }); await pause(600);      // (la page Terminal n'a pas de barre ; 1.0.75 : l'accueil non plus, la tuile « Raccourcis » les y montre)
    const epingle = async (x) => { await q.tap('[data-action="palette"]'); await q.waitForSelector('.palette-champ'); await pause(300); await taper(q, x); const b = q.locator('.palette-ligne', { hasText: x }).locator('.favori-etoile').first(); await b.tap(); await pause(450); await q.keyboard.press('Escape'); await pause(200); };
    verifier('F0', !(await q.$('.favoris-barre')) && !(await q.$('.avec-favoris')), 'aucun favori : aucune barre');
    for (const x of ['Pomodoro', 'Soirée discrète', 'Musique suivante', 'Café']) await epingle(x);
    const f1 = (await dire()).favoris.map((f) => [f.type, f.ref]);
    const barre = await attendre(async () => { const l = await q.evaluate(() => [...document.querySelectorAll('.fb-app .favori:not(.ranger) > span')].map((s) => s.textContent)); return l.length === 4 && l; });
    verifier('F1', JSON.stringify(f1) === JSON.stringify([['page', 'quotidien/pomodoro'], ['routine', 'abcdef01'], ['action', 'musique-suivant'], ['routine', 'abcdef02']]) && barre, 'épinglés depuis la recherche ; la rangée apparaît au-dessus du menu', [f1, barre]);
    const geo = await q.evaluate(() => { const b = document.querySelector('.fb-app').getBoundingClientRect(), r = document.querySelector('.rail').getBoundingClientRect(); return [b.bottom <= r.top + 1, document.documentElement.scrollWidth <= innerWidth, Math.min(...[...document.querySelectorAll('.fb-app .favori')].map((x) => x.offsetHeight)) >= 44]; });
    verifier('F2', geo.every(Boolean), 'téléphone : rien ne déborde, cibles de 44 px au moins', geo);
    // au doigt : la première ligne glissée sous la troisième
    await q.tap('[data-action="favoris-ouvrir"]'); await q.waitForSelector('.fav-liste li'); await pause(400);
    const tactile = await T.ctx.newCDPSession(q), au = async (type, x, y) => tactile.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
    const y = await q.evaluate(() => [...document.querySelectorAll('.fav-poignee')].map((x) => { const r = x.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }));
    await au('touchStart', y[0][0], y[0][1]); for (let i = 1; i <= 10; i++) { await au('touchMove', y[0][0], y[0][1] + ((y[2][1] - y[0][1]) * i) / 10); await pause(30); } await au('touchEnd');
    const ordre = await attendre(async () => { const l = (await dire()).favoris.map((f) => f.ref); return l[2] === 'quotidien/pomodoro' && l; });
    verifier('F3', ordre && ordre.join() === 'abcdef01,musique-suivant,quotidien/pomodoro,abcdef02', 'rangés au doigt, l\'ordre est gardé par la tour', ordre || (await dire()).favoris.map((f) => f.ref));
    await q.keyboard.press('Escape'); await pause(200);
    const seq = (await dire()).seq;
    await q.locator('.fb-app .favori', { hasText: 'Soirée discrète' }).tap();
    verifier('F4', !!(await attendre(async () => (await dire()).journal.includes('Soirée discrète'))) && (await dire()).seq === seq, 'téléphone avec session : la routine épinglée se lance');
    // PC et écran tactile sans code : une colonne ; la routine non marquée est là, sans nom, et ne part pas
    await e.evaluate(() => { location.hash = '#/apps'; }); await e.reload(); await pret(e);
    const col = await attendre(() => e.evaluate(() => { const b = document.querySelector('.fb-app'), r = document.querySelector('.rail'), m = document.querySelector('main'); if (!b) return null; const [x, y, z] = [b, r, m].map((k) => k.getBoundingClientRect()); return { ok: x.left >= y.right - 1 && z.left >= x.right - 1 && x.height > 700, t: b.innerText }; }));
    const jn = (await dire()).journal.length;
    await e.locator('.fb-app .favori.non').click(); await pause(600);
    const dit = await e.evaluate(() => document.querySelector('.messages')?.innerText || '');
    verifier('F5', col?.ok && /Routine/.test(col.t) && /Code demandé/.test(col.t) && !/discrète/.test(col.t) && /Sur l'écran de la tour, sans code/.test(dit) && (await dire()).journal.length === jn && !E.lues.includes('POST /api/routines'), 'écran sans code : le bouton dit « Code demandé », ne nomme pas la routine, ne lance rien', [col, dit]);
    await e.locator('.fb-app .favori', { hasText: 'Café' }).click();
    verifier('F6', !!(await attendre(async () => (await dire()).journal.includes('Café'))), 'la routine marquée pour l\'écran, elle, part');
    await E.ctx.close();
    const G = await ouvrir({ viewport: { width: 1024, height: 600 }, extraHTTPHeaders: { 'X-YDZ-Local': info.ecran } }, 'affichage');
    await G.p.goto(`${B}/?affichage=1`); await pret(G.p);
    const ra = await attendre(() => G.p.evaluate(() => { const l = [...document.querySelectorAll('.mq-raccourcis .favori')]; return l.length === 4 && { bas: Math.max(...l.map((x) => x.getBoundingClientRect().bottom)) <= innerHeight, t: l.map((x) => x.innerText.replace(/\n/g, ' ')), vise: l.every((x) => { const r = x.getBoundingClientRect(); return x.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); }) }; }));
    verifier('F7', ra && ra.bas && ra.vise && ra.t[0] === 'Routine Code demandé', 'écran d\'affichage 1024 × 600 : la tuile « Raccourcis », touchable, entière', ra);
    // A74-05 : la playlist de l'écran, avant et pendant le mode Invités (l'état ne la dit plus)
    const AV = { Authorization: `Bearer ${jeton}`, ...J }, pl = (await req('POST', '/api/playlists', { action: 'playlist', nom: 'Repas', morceaux: [7, 8] }, AV)).j.playlists?.[0]?.id;
    await req('POST', '/api/musique', { action: 'playlist', id: pl }, AV);
    const joue = () => G.p.evaluate(() => import('/js/musique.js').then((m) => m._banc.etat().numero));
    const avantInv = await attendre(async () => [7, 8].includes(await joue()));
    // un favori posé par un autre appareil arrive tout seul sur le téléphone (flux par écarts)
    await req('POST', '/api/favoris', { action: 'epingler', type: 'page', ref: 'stockage' });
    verifier('F10', !!(await attendre(() => q.evaluate(() => [...document.querySelectorAll('.fb-app .favori')].some((x) => /Stockage/.test(x.innerText))), 12000)), 'un favori épinglé ailleurs arrive sur le téléphone sans rien toucher');
    await req('POST', '/api/invites', { duree: '2h' }); await pause(2500);
    const suivants = [];
    for (let i = 0; i < 4; i++) { await req('POST', '/api/musique', { action: 'suivant' }, AV); await pause(1300); suivants.push(await joue()); }
    verifier('L8', avantInv && new Set(suivants).size === 2 && suivants.every((n) => n === 7 || n === 8), 'mode Invités : l\'écran garde la playlist qu\'il connaissait, sans que l\'état la redise', [avantInv, suivants]);
    await req('POST', '/api/musique', { action: 'regler', allumee: false }, AV);
    verifier('F8', !(await G.p.$('.favoris-barre, .mq-raccourcis, .favori')), 'mode Invités : plus de favoris');
    await req('POST', '/api/invites', { quitter: true }, { Authorization: `Bearer ${jeton}`, ...J }); await G.ctx.close(); await T.ctx.close();
    const api = await (async () => { const X = await ouvrir({}, 'api'); await X.p.goto(`${B}/?demo=1&favoris=1`); await pret(X.p); await pause(600); const r = await X.p.evaluate(async () => { const m = await import('/js/favoris.js'), b = await import('/js/briques.js'), l = m.lire(), id = m.estEpingle('app', 'minecraft'), h = m.bouton({ ...l[0], nom: '<b>x' }); await m.basculer('app', 'minecraft'); const sans = m.estEpingle('app', 'minecraft'); await m.basculer('app', 'minecraft');
      return [l.length, !!id, sans === null, !!m.estEpingle('app', 'minecraft'), h.includes('&lt;b&gt;x') && !h.includes('<b>x'), b.tuile({ titre: '<i>', valeur: 3, lien: 'javascript:x' }).startsWith('<article') && b.tuile({ titre: '<i>' }).includes('&lt;i&gt;'), b.anneau(250).includes('--p:100.0'), b.courbe([1, NaN, 3]).includes('<path') && b.barres([1, null, 2]).split('<rect').length === 4 && b.courbe([1]) === '']; }); await X.ctx.close(); return r; })();
    verifier('F9', api[0] === 6 && api.slice(1).every(Boolean), 'l\'API de favoris.js et les briques', api);

    {   // chaque garde seule : la barre et la recherche, dans l'instant où l'état dit « invités », avant que quoi que ce soit d'autre ne réagisse
      const X = await ouvrir({}, 'gardes'); await X.p.goto(`${B}/?demo=1&favoris=1`); await pret(X.p); await pause(600);
      const r = await X.p.evaluate(async () => { const n = await import('/js/noyau.js'), f = await import('/js/favoris.js'), p = await import('/js/palette.js'), avant = f.barre() !== ''; n.S.etat = { ...n.S.etat, invites: { actif: true, restreint: true } }; return [avant, f.barre(), (await import('/js/disposition.js')).ouvrirArranger() || '', p.ouvrirPalette() === undefined]; });
      verifier('F11', r[0] && r[1] === '' && r[2] === '' && r[3], 'mode Invités : la barre et la recherche se taisent d\'elles-mêmes, sans compter sur le reste de la page', r); await X.ctx.close();
    }

    // ============================================================================== L : playlists et flash info
    const X = await ouvrir(TEL, 'musique'), m = X.p;
    await X.ctx.addInitScript(() => {
      window.__dits = [];
      const voix = [{ name: 'Voix A', lang: 'fr-FR', voiceURI: 'a', localService: true, default: true }, { name: 'Voix B', lang: 'fr-CA', voiceURI: 'b', localService: false }, { name: 'English', lang: 'en-US', voiceURI: 'c', localService: true }];
      const s = { getVoices: () => voix, speaking: false, pending: false, paused: false, cancel() { }, resume() { }, speak(u) { if (u.text.trim()) window.__dits.push([u.text, u.voice?.voiceURI, u.rate]); setTimeout(() => u.onend?.({}), u.text.trim() ? 600 : 5); }, addEventListener() { } };
      Object.defineProperty(window, 'speechSynthesis', { value: s, configurable: true });
      window.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } };
    });
    await m.goto(`${B}/?demo=1&playlists=1&flash=1#/reglages/musique`); await pret(m); await m.waitForSelector('.pl-ligne'); await pause(400);
    const inerte = await m.evaluate(() => import('/js/musique.js').then((x) => [x._banc.etat().contexte, window.__dits.length]));
    verifier('L1', inerte[0] === null && inerte[1] === 0, 'ouvrir la page ne lance ni musique ni voix', inerte);
    await m.locator('.pl-ligne', { hasText: 'Matin calme' }).locator('[data-action="pl-jouer"]').tap(); await pause(600);
    const joues = await m.evaluate(async () => { const x = await import('/js/musique.js'), l = [x._banc.etat().numero]; for (let i = 0; i < 5; i++) { await x.actionsMusique['musique-suivant'](); l.push(x._banc.etat().numero); } return l; });
    verifier('L2', joues.join() === '1,13,4,12,18,1', 'une playlist « dans l\'ordre » joue ses morceaux, dans l\'ordre, en boucle', joues);
    await m.evaluate(() => import('/js/musique.js').then((x) => x.commanderMusique('pause'))); await pause(200);
    const src = await m.evaluate(async () => { const x = await import('/js/playlists.js'); let l = { cle: 'a', morceaux: [5, 6, 7], aleatoire: true }; const s = x.creerSource(() => l), v = [...Array(9)].map(() => s.prochain()); l = null; const t = new Set([...Array(30)].map(() => s.prochain())); return [v.every((n) => [5, 6, 7].includes(n)) && [0, 3, 6].every((k) => new Set(v.slice(k, k + 3)).size >= 2), t.size, x.dansPlage('23:30', '22:00', '06:00'), x.dansPlage('12:00', '22:00', '06:00')]; });
    verifier('L3', src[0] && src[1] === 30 && src[2] && !src[3], 'mélangée : ses morceaux seulement ; sans playlist : les 30, chacun son tour', src);
    await m.tap('[data-action="flash-debit"][data-v="1.2"]'); await m.tap('[data-action="flash-voix"]'); await m.locator('.choix', { hasText: 'Voix B' }).tap(); await pause(300);
    const nbVoix = await m.evaluate(() => /Voix B/.test(document.querySelector('[data-action="flash-voix"]').innerText));
    await m.evaluate(() => { window.__vus = []; new MutationObserver(() => { const x = document.querySelector('.fb-texte')?.textContent; if (x && !window.__vus.includes(x)) window.__vus.push(x); }).observe(document.getElementById('ydz'), { subtree: true, childList: true, characterData: true }); });
    await m.tap('[data-action="flash-lire"]'); await m.waitForSelector('.flash-bandeau', { timeout: 9000 });
    await m.evaluate(() => import('/js/noyau.js').then((x) => x.toast('Un message', 'info', 1200))); await pause(400);
    const couvre = await m.evaluate(() => { const a = document.querySelector('.flash-bandeau')?.getBoundingClientRect(), b = [...document.querySelectorAll('.message')].map((x) => x.getBoundingClientRect()); return !!a && b.length > 0 && b.every((r) => r.bottom <= a.top || r.top >= a.bottom); });
    await attendre(async () => !(await m.$('.flash-bandeau')), 20000);
    const vus = await m.evaluate(() => window.__vus);
    const dits = await m.evaluate(() => window.__dits), etatM = await m.evaluate(() => import('/js/musique.js').then((x) => x._banc.etat().allumee));
    verifier('L4', nbVoix && couvre && dits.length === 4 && dits.every((d) => d[1] === 'b' && d[2] === 1.2) && [...vus].filter((t) => /Titre d'essai/.test(t)).length === 3 && etatM === false, 'lire les titres : la voix et le débit choisis, chaque titre affiché pendant qu\'il est lu, la musique reste éteinte', { couvre, dits, vus, etatM });
    await X.ctx.close();
    const S = await ouvrir(TEL, 'sans voix'); await S.p.goto(`${B}/?demo=1&flash=1#/reglages/musique`); await pret(S.p); await pause(2800);
    const muet = await S.p.evaluate(() => document.querySelector('.flash-carte').innerText);
    verifier('L5', /aucune voix française/.test(muet) && /s'affichent, sans être lus/.test(muet) && /20 à 200 Ko/.test(muet), 'sans voix : la page le dit, avec le coût en données', muet.slice(0, 200)); await S.ctx.close();

    // ============================================================================== T : titres au téléphone
    const routes = ['accueil', 'apps', 'apps/sante', 'apps/minecraft', 'stockage', 'reseau', 'historique', 'historique/forge', 'terminal', 'agents', 'iphone', 'rapport', 'rapport/semaine', 'alertes', 'sante', 'sante/agenda', 'sante/journal', 'sante/pi/vault', 'ecran', 'reglages',
      ...['courses', 'pomodoro', 'dates', 'meteo', 'soir'].map((x) => `quotidien/${x}`), ...['serveur', 'joueurs', 'mondes', 'reglages', 'journal'].map((x) => `jeux/${x}`), ...['routines', 'autos', 'presence', 'pc'].map((x) => `routines/${x}`),
      ...['chat', 'jeux', 'niveau', 'missions', 'bulletin', 'memoire', 'annee', 'decor'].map((x) => `scene/${x}`), ...['pi', 'maison', 'sondes', 'securite', 'connexions', 'invites', 'config'].map((x) => `labo/${x}`),
      ...['ventilateur', 'general', 'photos', 'apparence', 'musique', 'perso', 'iphone', 'mises-a-jour', 'donnees', 'sauvegarde', 'notifications', 'raccourcis-siri', 'agents', 'acces', 'visiteurs', 'alimentation', 'code-pin', 'badges', 'terminal', 'diagnostic', 'journal', 'a-propos'].map((x) => `reglages/${x}`)];
    const U = await ouvrir({ ...TEL, deviceScaleFactor: 1 }, 'titres'), coupes = {};
    await U.p.goto(`${B}/?demo=1`); await pret(U.p);
    for (const r of routes) {
      await U.p.evaluate((x) => { location.hash = `#/${x}`; }, r); await pause(300);
      const d = await U.p.evaluate(() => { const h = [...document.querySelectorAll('.scene h1')].filter((x) => x.offsetWidth); return { n: h.length, l: h.filter((x) => x.scrollWidth > x.clientWidth + 1 || x.getBoundingClientRect().right > innerWidth + 1).map((x) => x.innerText), large: document.documentElement.scrollWidth > innerWidth }; });
      if (!d.n || d.l.length || d.large) coupes[r] = d;
    }
    verifier('T1', routes.length > 60 && !Object.keys(coupes).length, `390 px : le titre est entier sur les ${routes.length} pages`, coupes);
    await U.ctx.close();

    // ============================================================================== D : défauts d'affichage
    const rail = {};
    for (const [w, h, plus] of [[1280, 800, ''], [1440, 900, ''], [1920, 1080, ''], [1024, 600, '&tour=1'], [1280, 720, '&tour=1'], [1280, 800, '&tour=1&favoris=12']]) {
      const Y = await ouvrir({ viewport: { width: w, height: h } }, `rail ${w}`); await Y.p.goto(`${B}/?demo=1${plus}`); await pret(Y.p);
      const d = await Y.p.evaluate(async () => {
        const R = (s) => document.querySelector(s).getBoundingClientRect(), n = R('.rail'), b = R('.rail-recherche'), t = R('.rail-recherche span'), a1 = R('.rail-lien'), menu = R('.rail-menu'), v = R('.rail-verrou');
        const pb = []; if (t.left < b.left || t.right > b.right) pb.push('texte hors du bouton'); if (b.right > n.right || b.left < n.left) pb.push('bouton hors du menu'); if (b.bottom > Math.max(a1.top, menu.top) + .5) pb.push('touche le premier onglet'); if (v.bottom > innerHeight + .5 || menu.bottom > v.top + .5) pb.push('verrou recouvert');
        const der = [...document.querySelectorAll('.rail-lien')].pop(); der.scrollIntoView({ block: 'nearest' }); await new Promise((r) => requestAnimationFrame(r)); const x = der.getBoundingClientRect(); if (x.bottom > v.top + .5 || x.height < 44) pb.push('« Réglages » inaccessible'); return pb; });
      if (d.length) rail[`${w}x${h}${plus}`] = d;
      await Y.ctx.close();
    }
    verifier('D1', !Object.keys(rail).length, '« Rechercher » tient dans le menu et ne touche plus « Accueil » ; les dix pages restent accessibles', rail);
    const meteo = {}, bas = {};
    for (const [w, h] of [[1024, 600], [1280, 800], [1920, 1080]]) for (const t of ['sombre', 'clair']) {
      const Y = await ouvrir({ viewport: { width: w, height: h } }, `écran ${w}`, { ydz_theme: t });
      // 1.0.75 : toujours vu à 12 h 30. Le soir, la démonstration n'a plus que trois rendez-vous et l'essai échouait selon l'heure du lancement.
      const midi = new Date(); midi.setHours(12, 30, 0, 0); await Y.p.clock.setFixedTime(midi);
      await Y.p.goto(`${B}/?demo=1&affichage=1&pas=1&page=1`); await pret(Y.p); await pause(400);
      const d = await Y.p.evaluate(() => { const s = document.querySelector('.carte.services'), r = s?.getBoundingClientRect(), noms = [...document.querySelectorAll('.services-nom')].filter((x) => x.offsetHeight), tete = document.querySelector('.accueil-tete').getBoundingClientRect(); return { jour: !!document.querySelector('.carte.jour'), rdv: [...document.querySelectorAll('.agenda-liste li')].filter((x) => x.getBoundingClientRect().bottom <= document.querySelector('.agenda-liste').getBoundingClientRect().bottom + 1).length, l: r?.width, dedans: r && r.right <= innerWidth && r.bottom <= innerHeight, noms: noms.length, courts: noms.filter((x) => x.clientWidth < 70).length, tete: tete.top >= -1, cartes: [...document.querySelectorAll('.maison .carte')].every((c) => { const x = c.getBoundingClientRect(); return x.width > 100 && x.right <= innerWidth + 1 && x.bottom <= innerHeight + 1; }) }; });
      if (!d.jour || d.rdv < 4 || !(d.l > 180) || !d.dedans || d.noms < 5 || d.courts || !d.tete || !d.cartes) meteo[`${w} ${t}`] = d;
      await capture(Y.p, `ecran-${w}-meteo-${t}.png`);
      await Y.p.goto(`${B}/?demo=1&affichage=1&pas=1&page=3`); await pret(Y.p); await pause(400);
      const c = await Y.p.evaluate(() => { const pst = [...document.querySelectorAll('.minuteur-pastille, .mode-ecran')].map((x) => x.getBoundingClientRect()), l = [...document.querySelectorAll('footer.signature > *')].filter((x) => x.offsetWidth).map((x) => [x.className || x.tagName, x.getBoundingClientRect()]); return { n: pst.length, l: l.length, t: l.filter(([, r]) => pst.some((z) => Math.min(z.right, r.right) - Math.max(z.left, r.left) > -4 && Math.min(z.bottom, r.bottom) - Math.max(z.top, r.top) > 0)).map(([n]) => n), hors: l.filter(([, r]) => r.bottom > innerHeight + 1).length }; });
      if (c.n < 2 || !c.l || c.t.length || c.hors) bas[`${w} ${t}`] = c;
      await Y.ctx.close();
    }
    verifier('D2', !Object.keys(meteo).length, 'page météo, un jour où « Aujourd\'hui » s\'affiche : « Services » est là, avec ses noms, et tout tient (1024 à 1920)', meteo);
    verifier('D3', !Object.keys(bas).length, 'bas de l\'écran : ni la pastille du minuteur ni celle du mode ne touchent le bandeau', bas);
    // A74-11 : page Réseau de l'écran ; A74-10 : les noms des favoris sur PC
    const net = {}, noms = {};
    for (const [w, h] of [[1024, 600], [1280, 800], [1920, 1080]]) {
      const Y = await ouvrir({ viewport: { width: w, height: h } }, `réseau ${w}`); await Y.p.goto(`${B}/?demo=1&affichage=1&pas=1&page=2`); await pret(Y.p); await pause(400);
      const pb = await Y.p.evaluate(() => {
        const c = document.querySelector('.ecran-debit'), cr = c.getBoundingClientRect(), vus = (s) => [...c.querySelectorAll(s)].filter((x) => x.getBoundingClientRect().height > 0), pb = [];
        const texte = (el) => { const r = document.createRange(); r.selectNodeContents(el); return r.getBoundingClientRect(); };
        const l = [...vus('.legende > *'), ...vus('.ecran-controle .tuile-nom'), ...vus('.debit-chiffres span'), ...vus('.debit-chiffres .chiffre')].map((el) => [el.textContent, texte(el)]);
        l.push(...vus('svg.graphe-debits, svg.graphe-controle').map((el) => [el.getAttribute('class'), el.getBoundingClientRect()]));
        for (let i = 0; i < l.length; i++) { const a = l[i][1]; if (a.bottom > cr.bottom || a.right > cr.right) pb.push(`${l[i][0]} sort de la carte`); for (let k = i + 1; k < l.length; k++) { const b = l[k][1]; if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 3) pb.push(`${l[i][0]} × ${l[k][0]}`); } }
        const ul = document.querySelector('.ecran-appareils ul'), ar = document.querySelector('.ecran-appareils').getBoundingClientRect();
        for (const li of ul.children) { const r = li.getBoundingClientRect(); if (r.height && (r.bottom > ar.bottom || [...li.children].some((x) => x.getBoundingClientRect().right > ar.right))) pb.push(`${li.innerText} sort de la carte`); }
        return pb; });
      if (pb.length) net[w] = pb;
      await Y.ctx.close();
    }
    verifier('D5', !Object.keys(net).length, 'page Réseau de l\'écran, 1024 × 600 à 1920 × 1080 : ni légende, ni chiffres, ni courbes l\'un sur l\'autre', net);
    const matin = {};
    for (const [w, h] of [[1024, 600], [1280, 800], [1920, 1080]]) {
      const Y = await ouvrir({ viewport: { width: w, height: h } }, `matin ${w}`); await Y.p.goto(`${B}/?demo=1&affichage=1&matin=1&pas=1&page=0`); await pret(Y.p); await pause(900);
      const m = await Y.p.evaluate(() => { const R = (x) => x.getBoundingClientRect(), t = document.querySelector('.matin'), s = document.querySelector('.matin-salut'); if (!t) return null; const f = document.querySelector('footer.signature'), txt = (el) => { const r = document.createRange(); r.selectNodeContents(el); return r.getBoundingClientRect(); };
        return { haut: R(t).top >= 0, bas: R(t).bottom <= R(f).top + 1 && R(f).bottom <= innerHeight, texte: [...s.querySelectorAll('h1, .ms-heure, dl')].every((x) => txt(x).right <= R(s).right && txt(x).bottom <= R(s).bottom) }; });
      if (!m || !m.haut || !m.bas || !m.texte) matin[w] = m;
      await capture(Y.p, `ecran-${w}-matin.png`); await Y.ctx.close();
    }
    verifier('D7', !Object.keys(matin).length, 'rapport du matin : entier de 1024 × 600 à 1920 × 1080, l\'heure dans sa carte', matin);
    for (const [w, h] of [[1280, 720], [1280, 800], [1440, 900], [1920, 1080]]) {
      const Y = await ouvrir({ viewport: { width: w, height: h } }, `favoris ${w}`); await Y.p.goto(`${B}/?demo=1&favoris=12#/apps`); await pret(Y.p); await pause(500);
      const c = await Y.p.evaluate(() => [...document.querySelectorAll('.fb-app .favori > :is(span, small)')].map((x) => [x.textContent, x.scrollHeight > x.clientHeight + 1 || x.scrollWidth > x.clientWidth + 1]));
      if (c.length < 12 || c.some((x) => x[1])) noms[`${w}x${h}`] = c.filter((x) => x[1]);
      await Y.ctx.close();
    }
    verifier('D6', !Object.keys(noms).length, 'PC : les noms des douze favoris sont entiers', noms);
    const dg = await req('GET', '/api/diagnostic', undefined, { Authorization: `Bearer ${jeton}`, ...J });
    verifier('D4', dg.s === 200 && Array.isArray(dg.j.controles) && dg.j.controles.length > 5, 'l\'ancien diagnostic répond toujours (masquage : voir 1.0.74-themes.py, G1)', dg.s);
    verifier('Z1', !errs.length, 'aucune erreur de script, de CSP, ni action sans gestionnaire ; aucune requête hors de la tour', [...new Set(errs)]);
  } catch (ex) {
    verifier('FIN', false, 'essai interrompu', String(ex.stack || ex) + ' ' + errs.join(' | '));
  } finally {
    await nav.close();
    service.stdin.end();
    setTimeout(() => service.kill(), 500);
    await pause(700);
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length ? `${echecs.length} échec(s) : ${echecs.join(', ')} (${bons} bons)` : `Tout est bon (${bons}).`}`);
  process.exit(echecs.length ? 1 : 0);
})();

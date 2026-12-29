// Régression 1.0.75 — « Nouvel accueil » (la mosaïque), au navigateur.
//
//   node securite/regression/1.0.75-accueil.cjs [dossier des captures]
//   YDZ_COURT=1 : trois tailles et une teinte seulement (fautes semées) ; YDZ_SRC : un autre dossier src
//
// Démon simulé EN MÉMOIRE sur un port libre de 127.0.0.1 (jamais ydzd --sim) ; l'interface en démonstration est servie par le même démon, avec sa
// vraie CSP. Rien ne part vers Internet. Sections : G la grille ; T toutes les tailles et tous les états ; C contrastes, huit teintes ; H textes
// hostiles ; P tuiles et boutons ; M « Arranger » ; D ce qui passe devant ; E écran de la tour ; V verrou ; I mode Invités ; S sobriété ; Z erreurs.
const { chromium } = require('playwright');
const fs = require('fs'), os = require('os'), path = require('path'), readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(process.env.YDZ_SRC || path.join(__dirname, '../../src')), CAPTURES = process.argv[2] || '';
const echecs = [];
let bons = 0;
const verifier = (id, ok, texte, detail = '') => {
  console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' && !ok ? ' — ' + (typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 1800) : ''}`);
  if (ok) bons++; else echecs.push(id);
};
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const attendre = async (f, ms = 9000, pas = 80) => { const t = Date.now(); for (;;) { let r = null; try { r = await f(); } catch { r = null; } if (r) return r; if (Date.now() - t > ms) return null; await pause(pas); } };
const PIN = '482915';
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
    for d in (h.favoris.debit, h.accueil.debit, h.invites.debit, h.tableau.debit): d.vus.clear()
    if "alerte" in o: a_ = o["alerte"]; n.status = (lambda a=a_: dict(type(n).status(n), etat=a["n"], alertes=[a["t"]])) if a_ else type(n).status.__get__(n)
    h.publier()
    print(json.dumps({"accueil": h.accueil.resume(), "favoris": h.favoris.status()["favoris"], "minuteurs": [x["duree_s"] for x in h.horloge.status()["minuteurs"]], "notes": len(h.tableau.status()["notes"])}), flush=True)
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


// Ce qui ne va pas dans la page, tuile par tuile : débordement, texte coupé, cible trop petite, chevauchement, animation sans fin.
const DEFAUTS = () => {
  const vis = (e) => { const r = e.getBoundingClientRect(), c = getComputedStyle(e); return r.width > 0 && r.height > 0 && c.visibility !== 'hidden'; };
  const R = (e) => e.getBoundingClientRect(), nom = (e) => `${(e.closest('.mq') || e.closest('.accueil-tete, .mq-regarder, footer') || e).className} › ${e.tagName} « ${e.textContent.trim().slice(0, 30)} »`;
  const ecran = document.documentElement.classList.contains('affichage'), tout = [...document.querySelectorAll('.accueil-tete, .accueil-tete *, .mq-regarder *, .mosaique *, .mq-fin *, .bande-rappels *')].filter((e) => vis(e) && !e.closest('svg'));
  const largeur = document.documentElement.scrollWidth - innerWidth, scene = document.querySelector('.scene');
  const hors = tout.filter((e) => R(e).right > innerWidth + 1 || R(e).left < -1).map(nom);
  const sort = [...document.querySelectorAll('.mq')].flatMap((t) => { const q = R(t); return [...t.querySelectorAll('*')].filter((e) => vis(e) && !e.closest('svg.courbe') && (!e.children.length || e.matches('button, a'))).filter((e) => R(e).bottom > q.bottom + 1.5 || R(e).right > q.right + 1.5 || R(e).left < q.left - 1.5 || R(e).top < q.top - 1.5).map(nom); });
  // un texte coupé net (ni sur deux lignes, ni « … ») ; les noms à rallonge finissent par « … », c'est voulu
  const coupe = tout.filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim())).filter((e) => { const c = getComputedStyle(e); if (c.display === 'inline') return false; const fin = c.textOverflow === 'ellipsis' || c.webkitLineClamp !== 'none'; return !fin && (e.scrollWidth > e.clientWidth + 1 && c.overflowX !== 'visible' || e.scrollHeight > e.clientHeight + 2 && c.overflowY !== 'visible'); }).map(nom);
  const petits = [...document.querySelectorAll('.accueil-tete, .mq-regarder, .mosaique, .mq-fin, footer.signature')].flatMap((z) => [...z.querySelectorAll('a, button')]).filter((e) => vis(e) && getComputedStyle(e).pointerEvents !== 'none' && (R(e).height < 43.5 || R(e).width < 43.5)).map((e) => `${nom(e)} ${Math.round(R(e).width)}×${Math.round(R(e).height)}`);
  const t = [...document.querySelectorAll('.mq')].map((e) => [e, R(e)]), mele = [];
  for (let i = 0; i < t.length; i++) for (let k = i + 1; k < t.length; k++) { const [a, b] = [t[i][1], t[k][1]]; if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) mele.push(`${t[i][0].dataset.cle} / ${t[k][0].dataset.cle}`); }
  const feuilles = [...document.querySelectorAll('.accueil-tete .salut h1, .accueil-tete .salut p, .accueil-tete .horloge, .accueil-tete .meteo-mini, .accueil-tete .etat-commun .btn')].filter(vis);
  for (let i = 0; i < feuilles.length; i++) for (let k = i + 1; k < feuilles.length; k++) { const a = R(feuilles[i]), b = R(feuilles[k]); if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) mele.push(`en-tête : ${feuilles[i].textContent} / ${feuilles[k].textContent || feuilles[k].className}`); }
  const vides = [...document.querySelectorAll('.mq')].filter((e) => !e.innerText.trim()).map((e) => e.dataset.cle);
  const bas = ecran ? [scene.scrollHeight - scene.clientHeight, Math.round(R(document.querySelector('footer.signature')).bottom) - innerHeight].filter((x) => x > 1) : [];
  const sansFin = document.getAnimations().filter((a) => a.effect?.getTiming().iterations === Infinity && a.effect.target?.closest?.('.accueil-tete, .mosaique, .mq-regarder')).map((a) => a.animationName);
  // rien de flottant sur une tuile : partout sur l'écran ; ailleurs le menu du bas passe devant ce qui défile, mais laisse voir la fin de la page
  const opaque = (e) => { const c = getComputedStyle(e); return c.position === 'fixed' && vis(e) && +c.opacity > 0 && !e.querySelector('.mosaique') && !(R(e).width >= innerWidth - 2 && R(e).height >= innerHeight - 2); };
  const fixes = [...document.querySelectorAll('#ydz *')].filter(opaque), touche = (a, b) => a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1;
  const menu = (e) => !ecran && (e.matches('nav') || !!e.querySelector('nav')), recouvre = [];
  const cible = '.mq, .mq-fin .btn, .mq-regarder', sur = (f, l) => { for (const x of l) if (touche(R(f), R(x))) recouvre.push(`${f.className} sur ${x.dataset.cle || x.className}`); };
  for (const f of fixes.filter((x) => !menu(x))) sur(f, document.querySelectorAll(cible));
  if (!ecran) { const y = scene.scrollTop; scene.scrollTop = 1e6; for (const f of fixes) sur(f, menu(f) ? document.querySelectorAll('.mq-fin .btn') : document.querySelectorAll(cible)); scene.scrollTop = y; }
  // PC : aucune bande vide de plus de 90 px dans une tuile, « Niveau » et « Données » jamais étirées
  const trous = ecran || innerWidth <= 760 ? [] : [...document.querySelectorAll('.mq')].flatMap((t) => { const q = R(t), l = [...t.querySelectorAll('*')].filter((e) => vis(e) && (e.matches('.courbe') || !e.closest('svg') && [...e.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim()))).map((e) => { const x = R(e); return e.matches('.courbe') ? [x.top + x.height * 0.2, x.bottom] : [x.top, x.bottom]; }).sort((a, b) => a[0] - b[0]); let bas = q.top, pire = 0; for (const [a, b] of l) { pire = Math.max(pire, a - bas); bas = Math.max(bas, b); } pire = Math.max(pire, q.bottom - bas); return pire > 90 || /mq-(niveau|donnees)/.test(t.className) && q.height > 182 ? [`${t.dataset.cle} : ${Math.round(pire)} px vides sur ${Math.round(q.height)}`] : []; });
  // écran : un mot de post-it n'est jamais coupé en deux ; une jauge garde sa marge ; l'état du PC se lit
  const mots = !ecran ? [] : [...document.querySelectorAll('.tb-note p')].filter(vis).flatMap((p) => { const t = p.firstChild, re = /[^\s-]+/g, out = []; let m; if (!t || t.nodeType !== 3) return []; while ((m = re.exec(t.nodeValue))) { const r = document.createRange(); r.setStart(t, m.index); r.setEnd(t, m.index + m[0].length); if (new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size > 1) out.push(m[0]); } if (p.scrollWidth > p.clientWidth + 1 && !/[^\s-]{13}/.test(t.nodeValue)) out.push('… ' + t.nodeValue); return out; });
  const jauges = !ecran ? [] : [...document.querySelectorAll('.mq .jauge')].filter((j) => vis(j) && R(j.closest('.mq')).bottom - R(j).bottom < 6).map(nom);
  const pc = document.querySelector('.mq-puce[data-cle="mq-pc"]'), sansEtat = ecran && pc && !(innerWidth >= 1200 ? /allumé|éteint|inconnu/.test(pc.querySelector('em')?.textContent) && vis(pc.querySelector('em')) : pc.querySelector('.voyant')) ? ['PC'] : [];
  const o = { mots, jauges, sansEtat, recouvre, trous, largeur: largeur > 0 ? [largeur] : [], hors, sort, coupe, petits, mele, vides, bas, sansFin };
  return Object.fromEntries(Object.entries(o).filter(([, v]) => v.length).map(([k, v]) => [k, [...new Set(v)].slice(0, 6)]));
};

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-ac75-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', ['-B', path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const suite = () => new Promise((res, rej) => { const m = setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000); lignes.once('line', (l) => { clearTimeout(m); res(JSON.parse(l)); }); });
  const info = await suite();
  let file = Promise.resolve();
  const dire = (o = {}) => (file = file.then(async () => { const r = suite(); service.stdin.write(JSON.stringify(o) + '\n'); return r; }));
  const B = `http://127.0.0.1:${info.port}`, J = { 'Content-Type': 'application/json' }, ECRAN = { 'X-YDZ-Local': info.ecran, ...J };
  const req = async (m, route, corps, h = ECRAN) => { const r = await fetch(B + route, { method: m, headers: h, body: corps === undefined ? undefined : JSON.stringify(corps) }); return { s: r.status, j: await r.json() }; };
  await req('POST', '/api/auth/pin', { pin: PIN });
  const entrer = async () => (await req('POST', '/api/auth/connexion', { pin: PIN }, J)).j.jeton;
  const nav = await chromium.launch(), errs = [];
  const ouvrir = async (o, nom, ls = {}) => {
    const ctx = await nav.newContext({ viewport: { width: 1440, height: 900 }, locale: 'fr-FR', timezoneId: 'Europe/Paris', ...o });
    await ctx.addInitScript((a) => { try { localStorage.setItem('ydz_assistant', 'fait'); if (!sessionStorage.getItem('__pret')) { for (const k in a) localStorage.setItem(k, a[k]); sessionStorage.setItem('__pret', '1'); } } catch { } }, ls);
    const p = await ctx.newPage(), lues = [];
    p.on('request', (r) => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/')) lues.push(`${r.method()} ${u.pathname}`); if (u.hostname !== '127.0.0.1' && !u.protocol.startsWith('data') && !u.protocol.startsWith('blob')) errs.push(`${nom} : requête vers ${u.host}`); });
    p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
    p.on('console', (m) => { if (/sans gestionnaire/.test(m.text()) || m.type() === 'error' && /Content Security|Uncaught/.test(m.text()) && !/7681/.test(m.text())) errs.push(`${nom} : ${m.text()}`); });
    return { ctx, p, lues };
  };
  const pret = async (p, ms = 500) => { await p.waitForFunction(() => document.documentElement.classList.contains('pret') && document.querySelector('#ydz > *'), null, { timeout: 30000 }); await p.waitForSelector('.mosaique .mq, .ev-invites, .verrou, .alerte-ecran, .nuit', { timeout: 15000 }); await pause(ms); };
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const PC = { viewport: { width: 1440, height: 900 } };
  const EC = (w, h) => ({ viewport: { width: w, height: h }, hasTouch: true });
  const capture = async (p, nom, plein = false) => { if (!CAPTURES) return; fs.mkdirSync(CAPTURES, { recursive: true }); const v = p.viewportSize(); if (plein) { const h = await p.evaluate(() => { const s = document.querySelector('.scene'); return s.scrollHeight + innerHeight - s.clientHeight; }); await p.setViewportSize({ width: v.width, height: Math.min(5000, Math.max(v.height, h)) }); await pause(350); } await p.screenshot({ path: path.join(CAPTURES, nom + '.png') }); if (plein) await p.setViewportSize(v); };
  const ids = (p) => p.evaluate(() => [...document.querySelectorAll('.mosaique > .mq')].map((e) => e.dataset.cle.slice(3)));
  const NORMAL = 'favoris=1&morceau=1&mode=cinema&majydz=0&matin=0', VIDE = 'quotidien_vide=1&rappels_vide=1&scene=vide&routines=vide&tableau=0&majydz=0&accueil=vide', DENSE = 'favoris=12&morceau=1&mode=cinema&accueil=dense&sauvegarde=retard&pomodoro=1';
  const ETATS = { normal: NORMAL, vide: VIDE, dense: DENSE, alerte: 'favoris=1&accueil=alerte&majydz=1' };
  const ECRANS = [[1024, 600], [1280, 800], [1920, 1080]];
  try {
    // ============================================================================== G : la grille, prise à part
    const A = await ouvrir(PC, 'pc');
    await A.p.goto(`${B}/?demo=1&${NORMAL}#/accueil`); await pret(A.p);
    const g = await A.p.evaluate(async () => {
      const d = await import('/js/disposition.js'), noms = Object.keys(d.TUILES), pb = [];
      let n = 0, x = 7; const alea = () => (x = (x * 1103515245 + 12345) % 2147483648) / 2147483648;
      for (let k = 0; k < 600; k++) {
        const l = noms.slice().sort(() => alea() - 0.5).map((i) => [i, ['p', 'g', 'non'][Math.floor(alea() * 3)]]);
        for (const [cols, rangs] of [[12, 999], [6, 999], [2, 999], [12, 6], [12, 7], [12, 8]]) {
          const p = d.placer(l, cols, rangs), pris = new Set(); n++;
          for (const t of p.places) { if (t.c < 0 || t.c + t.w > cols || t.r + t.h > Math.min(rangs, p.rangs)) pb.push(['hors grille', t, cols, rangs]); for (let r = t.r; r < t.r + t.h; r++) for (let c = t.c; c < t.c + t.w; c++) { const q = `${r},${c}`; if (pris.has(q)) pb.push(['superposées', t]); pris.add(q); } const [w, h] = d.mesure(t.id, t.t, cols, rangs === 7); if (t.w < w || t.h < h) pb.push(['rétrécie', t]); }
          const voulues = l.filter((y) => y[1] !== 'non').map((y) => y[0]).sort().join(), rendues = [...p.places.map((y) => y.id), ...p.hors].sort().join();
          const vide = (c, r, w, h) => { for (let y = r; y < r + h; y++) for (let z = c; z < c + w; z++) if (pris.has(`${y},${z}`)) return false; return true; };
          for (const t of p.places) if (t.c + t.w < cols && vide(t.c + t.w, t.r, 1, t.h) || t.c > 0 && vide(t.c - 1, t.r, 1, t.h) || t.r + t.h < p.rangs && vide(t.c, t.r + t.h, t.w, 1)) pb.push(['trou à côté de', t, cols]);
          if (voulues !== rendues) pb.push(['perdue', voulues, rendues]); if (rangs === 999 && p.hors.length) pb.push(['hors sans raison', p.hors]);
        }
      }
      const e1024 = d.placer(d.origine('ecran').filter(([i]) => i !== 'outils'), 12, 6), e1280 = d.placer(d.origine('ecran').filter(([i]) => i !== 'outils'), 12, 7), e1920 = d.placer(d.origine('ecran').filter(([i]) => i !== 'outils'), 12, 8), plein = (p, n2) => p.places.reduce((s, t) => s + t.w * t.h, 0) === 12 * n2;
      return { n, pb: pb.slice(0, 3), a: e1024.places.map((t) => t.id), b: e1280.places.map((t) => t.id), pleins: [plein(e1024, 6), plein(e1280, 7), plein(e1920, 8), plein(d.placer(d.origine('pc'), 12), d.placer(d.origine('pc'), 12).rangs), d.placer(d.origine('tel'), 2).places.reduce((s, t) => s + t.w * t.h, 0) === 2 * d.placer(d.origine('tel'), 2).rangs] };
    });
    verifier('G1', g.n === 3600 && !g.pb.length, '3 600 rangements au hasard : aucune tuile perdue, superposée, rétrécie ni hors de la grille ; aucun trou qu\'une voisine aurait pu combler', g.pb);
    const NEUF = ['tour', 'maintenant', 'aujourdhui', 'raccourcis', 'niveau', 'donnees', 'postit', 'minuteurs'];
    verifier('G2', JSON.stringify(g.a) === JSON.stringify(NEUF) && ['stockage', 'reseau', 'apps', 'ventilo'].every((x) => g.b.includes(x)) && NEUF.every((x) => g.b.includes(x)) && g.pleins.every(Boolean), 'dispositions d\'origine : pas une case vide ; à 1024 × 600, favoris ET minuteurs tiennent', g);

    // ============================================================================== T : toutes les tailles, tous les états
    const taille = async (nom, o, base, theme) => {
      const x = await ouvrir(o, nom);
      for (const [etat, q] of Object.entries(ETATS)) {
        await x.p.goto('about:blank'); await x.p.goto(`${B}/?demo=1&${base}${q}&apparence=${theme}#/accueil`); await pret(x.p, 1300);
        const d = await x.p.evaluate(DEFAUTS), l = await ids(x.p);
        const reg = await x.p.evaluate(() => document.querySelectorAll('.mq-regarder li').length);
        const attendu = etat === 'dense' ? reg >= 3 : etat === 'alerte' ? reg >= 2 : etat === 'vide' ? reg === 0 : true;
        const manque = base ? NEUF.filter((t) => !l.includes(t)) : [];
        verifier(`T${++nT}`, !Object.keys(d).length && attendu && l.length >= 8 && !manque.length, `${nom}, ${theme}, ${etat} : rien ne déborde, rien n'est coupé, cibles ≥ 44 px, aucune tuile vide`, { d, reg, manque, l: l.length });
        if (['clair', 'sombre'].includes(theme)) await capture(x.p, `${nom.replace(/[^a-z0-9]+/gi, '-')}-${etat}-${theme}`, !base);
      }
      await x.ctx.close();
    };
    let nT = 0;
    const COURT = process.env.YDZ_COURT === '1';
    for (const theme of COURT ? ['sombre'] : ['sombre', 'clair']) {
      await taille('tel-390', TEL, '', theme);
      await taille('pc-1440', PC, '', theme);
      for (const [w, h] of COURT ? ECRANS.slice(0, 1) : ECRANS) await taille(`ecran-${w}`, EC(w, h), 'affichage=1&page=0&', theme);
    }
    for (const [w, h] of COURT ? [] : [[360, 740], [768, 1024], [1100, 700], [1280, 720], [1280, 900]]) await taille(`fenetre-${w}`, { viewport: { width: w, height: h }, hasTouch: w < 800 }, '', 'sombre');
    if (!COURT) await taille('ecran-1366', EC(1366, 768), 'affichage=1&page=0&', 'sombre');
    if (!COURT) await taille('ecran-1280-720', EC(1280, 720), 'affichage=1&page=0&', 'sombre');
    for (const n of COURT ? [] : [1, 3, 5, 7, 8, 10]) {      // chaque nombre de favoris, au plus petit écran
      const x = await ouvrir(EC(1024, 600), `ecran ${n} favoris`);
      await x.p.goto(`${B}/?demo=1&affichage=1&page=0&favoris=12&matin=0&majydz=0#/accueil`); await pret(x.p);
      await x.p.evaluate(async (k) => { const f = await import('/js/favoris.js'); for (const y of f.lire().slice(k)) await f.retirer(y.id); }, n); await pause(500);
      const d = await x.p.evaluate(DEFAUTS), c = await x.p.evaluate(() => document.querySelectorAll('.mq-favoris .favori').length);
      verifier(`TF${n}`, !Object.keys(d).length && c === n, `écran 1024 × 600, ${n} favori${n > 1 ? 's' : ''} : tous là, entiers`, { d, c });
      await x.ctx.close();
    }

    // ============================================================================== R : le titre (alerte, ou simple rappel), les liens, ce qui flotte
    const Rg = await ouvrir(PC, 'titre'), rp = Rg.p, tetes = {};
    for (const [cas, base] of [['rappels', ''], ['rappels', 'affichage=1&page=0&'], ['alerte', ''], ['alerte', 'affichage=1&page=0&'], ['crit', '']]) {
      await rp.goto('about:blank'); await rp.goto(`${B}/?demo=1&${base}favoris=1&majydz=0&matin=0&accueil=${cas}#/accueil`); await pret(rp, 600);
      tetes[cas + (base ? ' écran' : '')] = await rp.evaluate(() => ({ t: document.querySelector('.accueil-tete h1').textContent, ton: ['ok', 'warn', 'crit'].filter((x) => document.querySelector('.salut').classList.contains(x)).join(), l: [...document.querySelectorAll('.mq-regarder li')].map((x) => x.textContent.trim()), petit: parseFloat(getComputedStyle(document.querySelector('.accueil-tete h1 small') || document.body).fontSize) < parseFloat(getComputedStyle(document.querySelector('.accueil-tete h1')).fontSize) }));
    }
    const rap = [tetes.rappels, tetes['rappels écran']], ale = [tetes.alerte, tetes['alerte écran']];
    verifier('R1', rap.every((x) => x.ton === 'ok' && x.t === `Tout va bien · ${x.l.length} à regarder` && x.l.length === 3 && x.petit && x.l.some((y) => /clé Tailscale/.test(y)) && x.l.some((y) => /Blog du club/.test(y))), 'de simples rappels (clé dans 9 jours, sonde sans alerte, mises à jour) : « Tout va bien · 3 à regarder », vert, PC et écran', rap);
    verifier('R2', ale.every((x) => x.ton === 'warn' && /91 %/.test(x.t) && !/à regarder/.test(x.t)) && tetes.crit.ton === 'crit' && /86 °C/.test(tetes.crit.t) && /91 %/.test(ale[0].l[0]) && !ale[1].l.some((y) => /91 %/.test(y)), 'une alerte prend le titre : ambre, rouge si elle est critique ; l\'écran ne la dit pas deux fois', tetes);
    const regles = await rp.evaluate(async () => {
      const { aRegarder } = await import('/js/tuiles.js'), { S } = await import('/js/noyau.js'), J = 86400;
      const nu = { ...S.etat, tour: { etat: 'ok', alertes: [] }, reseau_maison: {}, acces: {}, sauvegarde: {}, a_voir: null, maj_ydz: null, maj_apps: [], donnees: null }, t = Date.now() / 1000;
      const ton = (x) => aRegarder({ ...nu, ...x }).map((y) => y.ton).join(), cle = (j) => ({ acces: { cle: { expire: t + j * J, jours: j } } }), sonde = (al) => ({ a_voir: { sondes: 1, sonde: 'x', pis: [], alertes: al } });
      const [a, b] = nu.noeuds, ns = [a, { ...b, nom_affiche: 'Disque' }], lien = (al, l = ns) => aRegarder({ ...nu, noeuds: l, tour: { alertes: [al] } })[0].lien;
      return { rien: ton({}), cle: [9, 4, 3, 1, 0].map((j) => ton(cle(j))), inconnu: ['jamais', 'une_fois', 'chaque_jour'].map((m) => ton({ reseau_maison: { inconnus_presents: 1, alerte_inconnus: m } })), sonde: [ton(sonde([])), ton(sonde(['sonde'])), ton(sonde(['wifi_noeud']))],
        pi: [ton({ a_voir: { sondes: 0, pis: [b.nom], alertes: [] } }), ton({ a_voir: { sondes: 0, pis: [b.nom], alertes: ['wifi_noeud'] } })], sauv: [ton({ sauvegarde: { derniere: { t: t - 3600, ok: false } } }), ton({ sauvegarde: { derniere: { t: t - 3600, ok: false }, retard: { jours: 8 } } })],
        liens: [lien({ noeud: b.nom, texte: 'Disque ne répond plus' }, [a, { ...b, nom_affiche: 'Disque', en_ligne: false }]), lien({ noeud: b.nom, texte: "L'horloge de Disque est décalée de 90 s" }), lien({ noeud: a.nom, texte: 'Disque « / » plein à 96 %' }), lien({ noeud: a.nom, texte: 'Ventilateur non piloté (il tourne à 100 % par sécurité)' }), lien({ noeud: a.nom, texte: 'Mémoire presque pleine' }), lien({ noeud: '../x', texte: 'Autre chose' })], pi2: b.nom };
    });
    verifier('R3', regles.rien === '' && JSON.stringify([regles.cle, regles.inconnu, regles.sonde, regles.pi, regles.sauv]) === JSON.stringify([['info', 'info', 'warn', 'warn', 'crit'], ['info', 'warn', 'warn'], ['info', 'warn', 'info'], ['info', 'warn'], ['info', 'warn']]), 'ce qui est une alerte : clé à 3 jours ou moins, inconnu, sonde et Pi si leur alerte est allumée, sauvegarde au-delà du seuil ; le reste, un rappel', regles);
    verifier('R4', JSON.stringify(regles.liens) === JSON.stringify(['#/labo/pi', `#/sante/pi/${regles.pi2}`, '#/stockage', '#/reglages/ventilateur', '#/sante', '#/sante']), 'lien d\'une alerte : le nœud d\'abord, puis les mots sans le nom du Pi ; sinon « Santé »', regles.liens);
    await Rg.ctx.close();
    for (const [w, h] of [[1024, 600], [1280, 720], [1280, 800], [1920, 1080]]) {
      const x = await ouvrir(EC(w, h), `flottant ${w}×${h}`), vus = {};
      for (const [cas, q] of [['musique', 'morceau=1'], ['silence', 'morceau=0']]) {
        await x.p.goto('about:blank'); await x.p.goto(`${B}/?demo=1&affichage=1&page=0&favoris=1&mode=cinema&matin=0&majydz=0&${q}#/accueil`); await pret(x.p, 900);
        const lire = () => x.p.evaluate(() => ({ barre: document.querySelector('.signature .sig-morceau')?.textContent.trim() || '', pause: !!document.querySelector('.signature .sig-morceau [data-action="musique-lecture"]')?.getBoundingClientRect().width, pastilles: document.querySelectorAll('.scene > .minuteur-pastille, .scene > .mode-ecran').length }));
        vus[cas] = [await x.p.evaluate(DEFAUTS), await lire()];
        await x.p.evaluate(async () => { const { S, rendre } = await import('/js/noyau.js'); const d = await import('/js/disposition.js'); S.etat.accueil = { ecran: d.origine('ecran').map(([i, t]) => `${i}:${i === 'maintenant' ? 'non' : t}`).join(' ') }; rendre(); }); await pause(500);
        vus[cas + ', « Maintenant » masquée'] = [await x.p.evaluate(DEFAUTS), await lire()];
      }
      await x.p.goto('about:blank'); await x.p.goto(`${B}/?demo=1&affichage=1&page=0&favoris=1&mode=cinema&matin=0&majydz=0&morceau=1&accueil=perso#/accueil`); await pret(x.p, 900);
      vus.perso = [Object.assign(await x.p.evaluate(DEFAUTS), await x.p.evaluate(() => { const c = document.querySelector('.mq-tour .courbe').getBoundingClientRect(), t = document.querySelector('.mq-tour .temp-grande').getBoundingClientRect(), m = document.querySelector('.mq-tour .mesures').getBoundingClientRect(); return Math.max(c.bottom, t.bottom) > m.top + 1 || c.height < 12 ? { courbe: [c.top, c.bottom, t.bottom, m.top].map(Math.round) } : {}; }))];
      const v = Object.values(vus);
      verifier(`F${w}${h === 720 ? 'b' : ''}`, v.every(([d]) => !Object.keys(d).length) && v[0][1].barre === 'Dimanche lent' && v[0][1].pause && v[2][1].barre === '' && v[1][1].pastilles === 2 && v[1][1].pause && v[0][1].pastilles === 0, `écran ${w} × ${h}, musique en cours et arrêtée, « Maintenant » montrée et masquée, tuiles arrangées : rien de flottant ne recouvre une tuile, rien n'est coupé`, vus);
      await x.ctx.close();
    }

    // ============================================================================== C : contrastes, huit teintes, clair et sombre
    const K = await ouvrir(PC, 'contrastes'), mauvais = [];
    let lus = 0;
    for (const [w, h, base] of [[1440, 2600, ''], [1280, 800, 'affichage=1&page=0&']]) for (const theme of ['sombre', 'clair']) {
      await K.p.setViewportSize({ width: w, height: h });
      await K.p.goto('about:blank'); await K.p.goto(`${B}/?demo=1&${base}${DENSE}&apparence=${theme}#/accueil`); await pret(K.p, 900);
      for (const a of COURT ? ACCENTS.slice(0, 1) : ACCENTS) {
        await K.p.evaluate((v) => { document.documentElement.dataset.accent = v; }, a); await pause(60);
        const r = await K.p.evaluate(CONTRASTES); lus += r.n; mauvais.push(...r.mauvais.map((m) => `${w} ${theme} ${a} : ${m}`));
      }
    }
    verifier('C1', lus > (COURT ? 300 : 2000) && !mauvais.length, `${lus} textes et pictogrammes mesurés : au moins 4,5:1 (3:1 en grand et pour les pictogrammes)`, mauvais.slice(0, 12));
    await K.ctx.close();

    // ============================================================================== H : textes hostiles
    for (const [nom, o, base] of [['téléphone', TEL, ''], ['écran', EC(1280, 800), 'affichage=1&page=0&']]) {
      const x = await ouvrir(o, `hostile ${nom}`);
      await x.p.goto(`${B}/?demo=1&${base}${DENSE.replace('accueil=dense', 'accueil=hostile')}#/accueil`); await pret(x.p, 1500);
      const r = await x.p.evaluate(() => ({ xss: window.__xss, img: document.querySelectorAll('.scene img[src="x"], .mosaique b b').length, vu: document.querySelector('.scene').textContent.includes('<img src=x') }));
      verifier(nom === 'écran' ? 'H2' : 'H1', !r.xss && !r.img && r.vu, `${nom} : rendez-vous, post-it, noms d'appareils, pseudos, sondes : du texte, jamais du HTML`, r);
      await x.ctx.close();
    }

    // ============================================================================== P : tuiles et boutons, contre le vrai démon
    await req('POST', '/api/tableau', { action: 'note', texte: 'Racheter du café', couleur: 'jaune' });
    await req('POST', '/api/favoris', { action: 'epingler', type: 'page', ref: 'apps' });
    const connecte = async (o, nom) => { const x = await ouvrir(o, nom); await x.p.goto(`${B}/#/accueil`); await pret(x.p, 200); await x.p.waitForSelector('.pave'); for (const c of PIN) await x.p.click(`.touche[data-c="${c}"]`); await x.p.click('[data-action="pin-ok"]'); await x.p.waitForSelector('.mosaique .mq', { timeout: 15000 }); await pause(500); return x; };
    const T = await connecte(TEL, 'téléphone'), t = T.p;
    const liens = await t.evaluate(() => [...document.querySelectorAll('.accueil-tete a, .mq-regarder a, .mosaique a')].map((a) => a.getAttribute('href')));
    const routes = await t.evaluate(async (l) => { const pb = []; for (const h of [...new Set(l)]) { location.hash = h; await new Promise((r) => setTimeout(r, 160)); const vue = h.replace('#/', '').split('/')[0]; if (!document.querySelector(`.scene.vue-${vue}`)) pb.push(h); } location.hash = '#/accueil'; return pb; }, liens);
    verifier('P1', liens.length > 14 && !routes.length && liens.every((h) => /^#\/[a-z0-9/-]+$/.test(h)), `${new Set(liens).size} liens : chacun ouvre sa page`, routes.length ? routes : liens);
    await t.waitForSelector('.mosaique .mq');
    const avant = (await dire()).notes;
    await t.click('.mq-postit .tb-fait'); await attendre(async () => (await dire()).notes === avant - 1);
    verifier('P2', (await dire()).notes === avant - 1, 'un post-it « Fait » disparaît sur la tour');
    await t.click('.mq-minuteurs .tb-favori'); await attendre(async () => (await dire()).minuteurs.length === 1);
    const mn = await attendre(() => t.evaluate(() => { const b = document.querySelector('.mq-maintenant.vif [data-decompte]'); return b && [b.textContent, document.querySelectorAll('.minuteur-pastille').length]; }));
    const mn2 = await attendre(async () => { const x = await t.evaluate(() => document.querySelector('.mq-maintenant.vif [data-decompte]')?.textContent); return x !== mn?.[0] && x; }, 4000);
    verifier('P3', mn && mn2 && mn[0] !== mn2, 'un minuteur favori lancé : « Maintenant » le montre et le compte à rebours avance', [mn, mn2]);
    const boites = [];
    for (const [sel, dlg] of [['.mq-temp', '.dialogue .fiche'], ['[data-cle="n-forge"] [data-action="processeur"]', '.dialogue'], ['[data-cle="bh-rappels"]', '.dialogue'], ['[data-cle="bh-horloge"]', '.dlg-horloge'], ['[data-cle="bande-parler"]', '.dlg-parler'], ['[data-cle="bh-matin"]', '.dialogue'], ['.mq-maintenant .mq-premier', '.dlg-horloge'], ['.mq-raccourcis .mq-lien', '.dlg-favoris'], ['.mq-postit [data-action="tb-ouvrir"]', '.dlg-tableau'], ['.bm-btn[data-mode="cinema"]', '.dlg-mode'], ['.mq-fin .btn', '.dlg-arranger']]) {
      await t.click(sel).catch((e) => boites.push(`${sel} : ${e.message.slice(0, 60)}`));
      if (!await t.waitForSelector(dlg, { timeout: 4000 }).catch(() => null)) boites.push(sel);
      await t.evaluate(async () => { const { dialogues } = await import('/js/noyau.js'); while (dialogues.length) dialogues[dialogues.length - 1].fermer(); }); await pause(150);
    }
    verifier('P4', !boites.length, 'fiche du Pi, processeur, rappels, minuteur, parler, rapport du matin, favoris, post-it, modes, arranger : chaque bouton ouvre son panneau', boites);
    verifier('P5', await t.evaluate(() => !document.querySelector('.fb-app') && !!document.querySelector('.mq-raccourcis .favori')) && await (async () => { await t.evaluate(() => { location.hash = '#/apps'; }); const r = await attendre(() => t.evaluate(() => !!document.querySelector('.fb-app .favori'))); await t.evaluate(() => { location.hash = '#/accueil'; }); await t.waitForSelector('.mosaique'); return r; })(), 'favoris : dans la tuile sur l\'accueil, dans la barre sur les autres pages');

    // ============================================================================== M : « Arranger »
    const arr = async (p) => { await pause(500); if (!await p.$('.dlg-arranger')) await p.click('[data-action="accueil-arranger"]'); await p.waitForSelector('.dlg-arranger'); await pause(150); };
    const depart = await ids(t);
    await arr(t); T.lues.length = 0;
    const cibles = await t.evaluate(() => [...document.querySelectorAll('.dlg-arranger button')].filter((b) => b.offsetParent && (b.getBoundingClientRect().height < 43.5 || b.getBoundingClientRect().width < 43.5)).map((b) => b.textContent.trim() || b.getAttribute('aria-label')).concat([...document.querySelectorAll('.dlg-arranger *')].filter((x) => x.getBoundingClientRect().right > innerWidth + 1).map((x) => 'dépasse ' + x.className)));
    await capture(t, 'tel-arranger');
    for (let i = 0; i < 3; i++) await t.click('[data-cle="arr-postit"] [data-d="-1"]');
    await t.click('[data-cle="arr-tour"] [data-t="p"]'); await t.click('[data-cle="arr-modes"] .arr-voir');
    const m1 = await attendre(async () => { const a = (await dire()).accueil?.tel; return a && /tour:p/.test(a) && /modes:non/.test(a) && a; });
    await t.click('.dlg-arranger [data-action="fermer"].plein'); await pause(300);
    const apres = await ids(t);
    verifier('M1', !cibles.length && m1 && apres.indexOf('postit') === depart.indexOf('postit') - 3 && !apres.includes('modes') && T.lues.filter((x) => x === 'POST /api/accueil').length === 1, 'aux boutons : monter trois fois, rétrécir, masquer ; un seul envoi à la tour ; cibles ≥ 44 px', { cibles, m1, apres, posts: T.lues });
    // au doigt : de vrais points de contact
    await arr(t);
    const cdp = await T.ctx.newCDPSession(t), pg = await t.evaluate(() => { const a = document.querySelector('.arr-poignee[data-id="tour"]').getBoundingClientRect(), b = document.querySelector('[data-cle="arr-maintenant"]').getBoundingClientRect(); return [a.x + 20, a.y + 20, b.y + 6]; });
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: pg[0], y: pg[1] }] });
    for (let i = 1; i <= 12; i++) { await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: pg[0], y: pg[1] + (pg[2] - pg[1]) * i / 12 }] }); await pause(25); }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    const m2 = await attendre(async () => { const a = (await dire()).accueil?.tel; return a && a.startsWith('tour:p maintenant') && a; });
    verifier('M2', m2, 'au doigt : la poignée glissée, la tuile change de place', (await dire()).accueil);
    // une disposition par appareil ; elle revient après un rechargement ; un autre appareil ouvert la reçoit
    await t.click('[data-action="arr-appareil"][data-g="pc"]'); await t.click('[data-cle="arr-apps"] [data-d="-1"]'); await attendre(async () => (await dire()).accueil?.pc);
    const deux = (await dire()).accueil; await t.reload(); await pret(t);
    const recharge = await ids(t);
    const Q = await connecte(PC, 'pc réel'), ordrePc = await ids(Q.p);
    verifier('M3', deux.pc && deux.tel === m2 && recharge[0] === 'tour' && !recharge.includes('modes') && ordrePc.includes('modes') && ordrePc.indexOf('apps') < ordrePc.indexOf('reseau'), 'une disposition par appareil : le téléphone garde la sienne après rechargement, le PC a la sienne', { deux, recharge, ordrePc });
    await arr(Q.p); await capture(Q.p, 'pc-arranger'); await Q.p.click('[data-action="arr-origine"]'); await Q.p.click('[data-action="valider"]');
    const m4 = await attendre(async () => { const a = (await dire()).accueil; return a && !a.pc && a.tel; });
    verifier('M4', m4 && (await dire()).favoris.length === 1, '« Remettre d\'origine » : confirmé, pour cet appareil seulement ; les favoris ne bougent pas', (await dire()).accueil);
    await Q.p.evaluate(async () => { const { dialogues } = await import('/js/noyau.js'); while (dialogues.length) dialogues[dialogues.length - 1].fermer(); });
    const clavier = await Q.p.evaluate(async () => { document.querySelector('[data-action="accueil-arranger"]').click(); await new Promise((r) => setTimeout(r, 300)); const b = [...document.querySelectorAll('.arr-liste button')]; return b.every((x) => x.tabIndex >= 0 && (x.textContent.trim() || x.getAttribute('aria-label'))) && b.length; });
    verifier('M5', clavier >= 5 * 17, 'chaque commande est un vrai bouton nommé (clavier, lecteur d\'écran)', clavier);
    await Q.p.keyboard.press('Escape');

    // --- A75-02 : au clavier ; A75-07, A75-08 : l'envoi, l'échec, l'oubli
    const kb = Q.p, focus = () => kb.evaluate(() => { const a = document.activeElement; return [a?.dataset.action, a?.dataset.id, a?.dataset.d || a?.dataset.t || ''].join(' '); }), rang = (i) => kb.evaluate(async (x) => (await import('/js/disposition.js')).disposition('pc').findIndex(([y]) => y === x), i);
    await arr(kb); await kb.click('.arr-appareils [data-g="pc"]'); await pause(200);
    const r0 = await rang('postit'), foc = [];
    await kb.focus('[data-cle="arr-postit"] [data-d="-1"]');
    for (let k = 0; k < 3; k++) { await kb.keyboard.press('Enter'); await pause(150); foc.push(await focus()); }
    const r1 = await rang('postit'); await kb.focus('[data-cle="arr-postit"] [data-d="1"]');
    for (let k = 0; k < 3; k++) { await kb.keyboard.press('Enter'); await pause(150); foc.push(await focus()); }
    const r2 = await rang('postit'); await kb.focus('[data-cle="arr-postit"] [data-t="p"]'); await kb.keyboard.press('Enter'); await pause(150); foc.push(await focus());
    await kb.focus('[data-cle="arr-postit"] .arr-voir'); await kb.keyboard.press('Enter'); await pause(150); foc.push(await focus());
    verifier('K1', r1 === r0 - 3 && r2 === r0 && JSON.stringify(foc) === JSON.stringify([...Array(3).fill('arr-bouger postit -1'), ...Array(3).fill('arr-bouger postit 1'), 'arr-taille postit p', 'arr-voir postit ']), 'clavier : trois « Entrée » sur Monter, trois rangs ; le focus reste sur le bouton (Monter, Descendre, taille, masquer)', { r0, r1, r2, foc });
    await kb.click('[data-cle="arr-maintenant"] .arr-voir'); await pause(200);
    const dit = await kb.evaluate(() => document.querySelector('[data-cle="arr-maintenant"] small').textContent);
    await kb.click('.dlg-arranger [data-action="fermer"].plein');       // tout de suite : moins d'une demi-seconde après
    const n1 = await attendre(async () => /maintenant:non/.test((await dire()).accueil?.pc || ''), 4000);
    verifier('N1', n1 && /minuteur en cours n'y sera plus/.test(dit) && /sonnerie passe toujours/.test(dit), '« Maintenant » masquée : le dialogue dit ce qu\'on perd ; « Terminé » aussitôt après un appui : gardé', { n1, dit });
    let libre = null; const tenu = new Promise((r) => { libre = r; }); let vu = 0;
    await kb.route('**/api/accueil', async (ro) => { if (ro.request().method() === 'POST' && !vu++) await tenu; await ro.continue(); });
    await arr(kb); await kb.click('.arr-appareils [data-g="pc"]'); await kb.click('[data-cle="arr-stockage"] .arr-voir'); await attendre(async () => vu === 1); await kb.click('[data-cle="arr-reseau"] .arr-voir'); await pause(100); libre();
    const n2 = await attendre(async () => { const a = (await dire()).accueil?.pc || ''; return /stockage:non/.test(a) && /reseau:non/.test(a); }, 5000);
    verifier('N2', n2, 'un changement fait pendant l\'envoi du précédent part aussi', (await dire()).accueil);
    await pause(900); await kb.unroute('**/api/accueil'); await kb.route('**/api/accueil', (ro) => ro.fulfill({ status: 500, contentType: 'application/json', body: '{"erreur":"Panne d\'essai","code":"essai"}' }));
    await kb.click('[data-cle="arr-apps"] .arr-voir');
    const n3 = await attendre(() => kb.evaluate(() => /Panne d'essai|pas été gardée/.test(document.body.innerText) && !/apps:non/.test(document.querySelector('.mosaique').innerHTML)), 5000);
    verifier('N3', n3 && !/apps:non/.test((await dire()).accueil?.pc || ''), 'un envoi refusé se dit', await kb.evaluate(() => document.querySelector('.toasts, .toast')?.textContent));
    await kb.unroute('**/api/accueil');
    const neuve = await kb.evaluate(async () => { const d = await import('/js/disposition.js'), l = d.disposition('pc', { accueil: { pc: 'postit:p tour:g' } }); return [l.length, Object.keys(d.TUILES).length, l[0][0], l[1][0], d.disposition('pc', { accueil: { pc: 'postit:p tour:g' } }).some(([i, t]) => i === 'apps' && t !== 'non')]; });
    verifier('N4', neuve[0] === neuve[1] && neuve[2] === 'postit' && neuve[3] === 'tour' && neuve[4], 'une tuile que la disposition gardée ne nomme pas (version plus récente) apparaît quand même', neuve);
    await kb.evaluate(async () => { const { dialogues } = await import('/js/noyau.js'); while (dialogues.length) dialogues[dialogues.length - 1].fermer(); });
    await req('POST', '/api/accueil', { appareil: 'pc', origine: true }, { ...J, Authorization: `Bearer ${await entrer()}` });
    const O = await ouvrir(EC(1024, 600), 'oubli'); await O.p.clock.install(); await O.p.goto(`${B}/?demo=1&affichage=1&page=0&favoris=1&matin=0&majydz=0`);
    await attendre(async () => { await O.p.clock.runFor(300); return O.p.evaluate(() => !!document.querySelector('.sig-arranger')); }, 20000);
    await O.p.evaluate(async () => (await import('/js/disposition.js')).ouvrirArranger()); await O.p.clock.runFor(1000);
    const oub = [await O.p.evaluate(() => document.querySelectorAll('.dlg-arranger').length)]; await O.p.clock.runFor(90000); oub.push(await O.p.evaluate(() => document.querySelectorAll('.dlg-arranger').length)); await O.p.clock.runFor(45000); oub.push(await O.p.evaluate(() => document.querySelectorAll('.dlg-arranger').length));
    verifier('N5', oub.join() === '1,1,0', 'écran de la tour : « Arranger » oublié se referme après deux minutes, pas avant', oub);
    await O.ctx.close();

    // ============================================================================== D : ce qui passe devant, même tout masqué
    const TOUT = await t.evaluate(async () => Object.keys((await import('/js/disposition.js')).TUILES));
    for (const a of ['tel', 'ecran']) await req('POST', '/api/accueil', { appareil: a, tuiles: TOUT.map((x) => [x, 'non']) }, { ...J, Authorization: `Bearer ${await entrer()}` });
    await dire({ alerte: { n: 'warn', t: 'Disque système plein à 91 %' } });
    await req('POST', '/api/quotidien', { action: 'regler', nom: 'Poubelles', heure: new Date(Date.now() + 60000).toTimeString().slice(0, 5), frequence: 'jour' });
    const d1 = await attendre(() => t.evaluate(() => { const r = document.querySelector('.mq-regarder a'), h = document.querySelector('a.salut'); return !document.querySelector('.mosaique > .mq') && /91 %/.test(r?.textContent) && r.getAttribute('href') === '#/stockage' && /91 %/.test(h?.textContent) && h.getAttribute('href') === '#/stockage' && !!document.querySelector('.mq-fin .btn') && /masquées/.test(document.querySelector('.mosaique').textContent); }));
    verifier('D1', d1, 'toutes les tuiles masquées : l\'alerte est dans l\'en-tête et dans « À regarder », cliquable ; « Arranger » reste là', await t.evaluate(() => document.querySelector('.scene').innerText.slice(0, 300)));
    const X = await ouvrir(EC(1024, 600), 'écran réel'); await X.ctx.setExtraHTTPHeaders({ 'X-YDZ-Local': info.ecran });
    await X.p.goto(`${B}/?affichage=1`); await X.p.waitForSelector('.mosaique'); await pause(600);
    const d2 = await X.p.evaluate(() => [/91 %/.test(document.querySelector('.accueil-tete h1')?.textContent), !!document.querySelector('.minuteur-pastille'), !!document.querySelector('.sig-arranger')]);
    verifier('D2', d2.every(Boolean), 'écran, tout masqué : l\'alerte reste, le minuteur en cours revient en pastille, « Arranger » aussi', d2);
    await req('POST', '/api/ecran-vivant', { action: 'message', texte: 'À table' }); const msg = await attendre(() => X.p.evaluate(() => document.querySelector('.ev-message')?.textContent.includes('À table')));
    await req('POST', '/api/horloge', { action: 'minuteur', duree_s: 1, nom: 'Riz' }); const son = await attendre(() => X.p.evaluate(() => !!document.querySelector('.sonnerie')));
    const sonTel = await attendre(() => t.evaluate(() => !!document.querySelector('.sonnerie')));
    verifier('D3', msg && son && sonTel, 'tout masqué : un message et une sonnerie prennent l\'écran ; la sonnerie, le téléphone aussi', [msg, son, sonTel]);
    await req('POST', '/api/horloge', { action: 'arreter' }); for (const m of (await req('GET', '/api/ecran-vivant')).j.message ? [(await req('GET', '/api/ecran-vivant')).j.message] : []) await req('POST', '/api/ecran-vivant', { action: 'message_fermer', id: m.id });
    await dire({ alerte: { n: 'crit', t: 'Pi One surchauffe : 86 °C' } });
    const crit = await attendre(async () => await X.p.evaluate(() => /86 °C/.test(document.querySelector('.alerte-ecran')?.textContent || '')) && await t.evaluate(() => document.querySelector('.salut.crit')?.textContent.includes('86 °C')));
    verifier('D4', crit, 'alerte critique : tout l\'écran de la tour, et le titre du téléphone');
    await dire({ alerte: null });

    // ============================================================================== E : écran de la tour, sans code
    await req('POST', '/api/accueil', { appareil: 'ecran', origine: true });
    await X.p.waitForSelector('.mq-raccourcis'); await pause(400);
    const mt = (await dire()).minuteurs.length;
    const [bx, by] = await X.p.evaluate(() => { const r = document.querySelector('.mq-minuteurs .tb-favori').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; });
    await X.p.touchscreen.tap(bx, by); const e1 = await attendre(async () => (await dire()).minuteurs.length === mt + 1);
    verifier('E1', e1 && await X.p.evaluate(() => !document.querySelector('.minuteur-pastille') && !!document.querySelector('.mq-maintenant.vif')), 'écran : un minuteur lancé du doigt ; il est dans « Maintenant », pas deux fois');
    await X.p.tap('.sig-arranger'); await X.p.waitForSelector('.dlg-arranger'); await pause(250);
    const e2 = await X.p.evaluate(() => ({ choix: !!document.querySelector('.arr-appareils'), hors: [...document.querySelectorAll('.arr-liste li')].filter((l) => /Ne tient pas/.test(l.textContent)).map((l) => l.dataset.cle.slice(4)), bas: document.querySelector('.dlg-arranger').getBoundingClientRect().bottom <= innerHeight }));
    await capture(X.p, 'ecran-1024-arranger');
    await X.p.tap('[data-cle="arr-niveau"] .arr-voir'); const e2b = await attendre(async () => /niveau:non/.test((await dire()).accueil?.ecran || ''));
    verifier('E2', !e2.choix && e2.hors.includes('stockage') && !e2.hors.includes('minuteurs') && e2.bas && e2b, 'l\'écran arrange SA disposition sans code, et dit ce qui ne tient pas chez lui', { e2, e2b, posts: X.lues.filter((x) => x.startsWith('POST')) });
    await X.p.tap('.dlg-arranger [data-action="fermer"].plein'); await req('POST', '/api/accueil', { appareil: 'ecran', origine: true });
    await X.p.tap('.mq-raccourcis .favori').catch(() => {}); await pause(300);
    const pages = [];
    for (const [sel, page] of [['[data-cle="jn-p-courses"]', '.jn-e-courses'], ['[data-cle="jn-p-pomodoro"]', '.jn-e-pomodoro'], ['[data-cle="jn-p-jouer"]', '.sc-ecran']]) { await X.p.waitForSelector(sel); await X.p.tap(sel); pages.push(!!await X.p.waitForSelector(page, { timeout: 4000 }).catch(() => null)); await X.p.tap('.jn-ecran header .btn'); await X.p.waitForSelector('.mosaique'); }
    verifier('E3', pages.every(Boolean), 'écran : Courses, Pomodoro et Jouer ouvrent leur page, et on en revient', pages);
    // A75-01 : sans code, aucun chemin au doigt vers le dialogue « Favoris » (il vaut pour tous les appareils)
    const favs = (await dire()).favoris.length, chemins = [];
    for (const page of ['tour', 'courses', 'pomodoro']) {
      if (page !== 'tour') await X.p.tap(`[data-cle="jn-p-${page}"]`).catch(() => {}); await pause(400);
      const n = await X.p.evaluate(() => [...document.querySelectorAll('[data-action]')].filter((b) => /favoris-ouvrir|fav-retirer|fav-bouger|favori-basculer/.test(b.dataset.action)).length); if (n) chemins.push([page, n]);
      if (page !== 'tour') { await X.p.tap('.jn-ecran header .btn').catch(() => {}); await X.p.waitForSelector('.mosaique'); }
    }
    for (const b of await X.p.$$('.mq-raccourcis button')) { await b.tap().catch(() => {}); await pause(250); if (await X.p.$('.dlg-favoris')) chemins.push('appui'); }
    await X.p.evaluate(async () => (await import('/js/favoris.js')).ouvrirFavoris()); await pause(200);
    verifier('E5', !chemins.length && !await X.p.$('.dlg-favoris') && favs >= 1 && (await dire()).favoris.length === favs, 'écran d\'affichage sans code : rien ne mène au dialogue « Favoris », les favoris de tous restent', chemins);
    await X.p.evaluate(async () => { const { dialogues, S } = await import('/js/noyau.js'); while (dialogues.length) dialogues[dialogues.length - 1].fermer(); });
    const S0 = await ouvrir(EC(1024, 600), 'écran sans favori'); await S0.p.goto(`${B}/?demo=1&affichage=1&page=0&matin=0&majydz=0`); await pret(S0.p);
    const prets = await S0.p.evaluate(() => [...document.querySelectorAll('.mq-raccourcis .favori')].map((b) => b.textContent.trim())); await S0.p.tap('[data-a="veilleuse"]');
    verifier('E4', prets.length === 4 && await S0.p.waitForSelector('.ev-veilleuse', { timeout: 4000 }).catch(() => null), 'écran sans favori : quatre raccourcis tout prêts, qui marchent', prets);
    await S0.ctx.close();

    // ============================================================================== V : session verrouillée
    await t.evaluate(async () => { const v = await import('/js/verrou.js'); v.verrouiller('essai'); (await import('/js/noyau.js')).rendre(); });
    const v = await attendre(() => t.evaluate(() => !!document.querySelector('.coque.verrou') && { reste: document.querySelectorAll('.mosaique, .mq, .mq-regarder, .accueil-tete, .calques .dialogue').length, texte: document.body.innerText }));
    verifier('V1', v && v.reste === 0 && !/Racheter|Fromage|La tour\b.*sur|Raccourcis/i.test(v.texte), 'verrouillé : aucune tuile, aucun texte de l\'accueil ne reste dans la page', v);

    // ============================================================================== I : mode Invités
    await req('POST', '/api/tableau', { action: 'note', texte: 'Code du coffre chez Zoé', couleur: 'rose' }); X.lues.length = 0;
    await req('POST', '/api/invites', { duree: '6h' });
    const i = await attendre(() => X.p.evaluate(() => !!document.querySelector('.ev-invites') && { mq: document.querySelectorAll('.mosaique, .mq, .mq-regarder, .sig-arranger').length, t: document.body.innerText }));
    X.lues.length = 0; await pause(3000);
    verifier('I1', i && i.mq === 0 && !/Zoé|coffre|Racheter|192\.168|Fromage|FORGE/i.test(i.t) && !X.lues.some((x) => /accueil|favoris|tableau|courses|sondes/.test(x)), 'mode Invités : l\'accueil réduit reste réduit, rien de la mosaïque, rien de privé, rien de relu', { i, lues: X.lues });
    await X.p.evaluate(async () => (await import('/js/disposition.js')).ouvrirArranger()); await pause(200);
    verifier('I2', !await X.p.$('.dlg-arranger'), 'mode Invités : « Arranger » ne s\'ouvre pas, même appelé à la main');

    // ============================================================================== S : sobriété
    await Q.p.evaluate(() => { location.hash = '#/accueil'; }); await Q.p.waitForSelector('.mosaique .mq'); await pause(2500); Q.lues.length = 0; await pause(12000);
    verifier('S1', Q.lues.length <= 1 && Q.lues.every((x) => /auth|apps/.test(x)), 'accueil ouvert 12 s : aucune requête périodique', Q.lues);
    const immobile = await ouvrir({ ...PC, reducedMotion: 'reduce' }, 'sans mouvement'); await immobile.p.goto(`${B}/?demo=1&${NORMAL}#/accueil`); await immobile.p.waitForSelector('.mosaique .mq');
    const an = await immobile.p.evaluate(() => [...document.querySelectorAll('.mq')].some((e) => getComputedStyle(e).animationName !== 'none')); const flou = await A.p.evaluate(() => [...document.querySelectorAll('.scene *')].some((e) => { const c = getComputedStyle(e); return c.filter.includes('blur') || (c.backdropFilter || '').includes('blur'); }));
    verifier('S2', !an && !flou, '« réduire les animations » : les tuiles n\'arrivent plus en glissant ; aucun flou', [an, flou]);
    verifier('Z1', !errs.length, 'aucune erreur, aucun bouton sans effet, aucune requête hors de la machine', errs.slice(0, 5));
  } catch (e) { verifier('FIN', false, 'l\'essai va au bout', e.stack); }
  await nav.close(); service.stdin.end(); setTimeout(() => service.kill(), 500);
  console.log(`\n${bons} contrôles bons, ${echecs.length} en échec${echecs.length ? ' : ' + echecs.join(', ') : '. Tout est bon.'}`);
  fs.rmSync(tmp, { recursive: true, force: true });
  setTimeout(() => process.exit(echecs.length ? 1 : 0), 700);
})();

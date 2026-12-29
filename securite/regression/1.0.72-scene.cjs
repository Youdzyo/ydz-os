// Régression 1.0.72 — « Scène et fun », au navigateur.
//
//   node securite/regression/1.0.72-scene.cjs [dossier des captures]
//
// Hub simulé EN MÉMOIRE sur un port libre, jamais ydzd --sim ; nuit et rapport du matin coupés, assistant marqué « fait ». Vérifie : le chat, les
// trois jeux au doigt et leurs records, les missions à échéance, la mémoire, le bulletin, l'année, les décors, l'ambiance sonore (rien sans un
// appui), l'apparence d'un agent ; l'écran de la tour (une alerte critique, un message ou une sonnerie passent par-dessus un jeu) et le mode
// Invités ; le nombre de lectures ; puis, en démonstration, que rien ne déborde du téléphone à l'écran 1920 × 1080.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.argv[2] || '';
const echecs = [];
let bons = 0;
const verifier = (id, ok, texte, detail = '') => {
  console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' && !ok ? ' — ' + (typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 1200) : ''}`);
  if (ok) bons++; else echecs.push(id);
};
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const PIN = '482915';

const SERVICE = String.raw`
import json, os, socket, subprocess, sys, threading, time
sys.path.insert(0, os.path.join(sys.argv[1], "lib"))
sys.dont_write_bytecode = True
class F:
    returncode, stdout, stderr, pid = 0, b"", b"", 0
    def wait(self, *a, **k): return 0
    def communicate(self, *a, **k): return b"", b""
    def poll(self): return 0
subprocess.run = subprocess.Popen = lambda *a, **k: F()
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
n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False, rotation_s=0))
n.local.open = False
h = n.hub
now = int(time.time())
with h.scene.lock:
    h.scene.d["chat"].update(a=50.0, max=50, t=now)
r = h.rapport
r.d["courant"].update(debut=now - 20 * 86400 if time.localtime(now).tm_mday > 20 else r.d["courant"]["debut"], vu_s=9 * 86400, sauvegardes_ok=9, maj_ydz=1, temp_max=61.0)
etat_mc = {"en_ligne": True, "joueurs": 2, "max": 10, "noms": ["Pixel_31", "Alex_mine"], "version": "1.21", "motd": "x", "noeud": "forge", "maj": now}
crit = [False]
ag = h.agents
ids = [a["id"] for a in ag.roster()]
ag.memoriser(ids[0], "Est-ce que tout va bien ?", "Oui : 49 degrés, <img src=x onerror=window.__xss=1> rien à signaler.", "termine")
ag.memoriser(ids[1], "Y a-t-il des mises à jour ?", "Une app attend une nouvelle version.", "termine")
ag.memoriser(None, "Fais le point complet", "Tout est en ordre dans la maison.", "termine")
n.collector.refresh_docker(); n._raw = n.collector.collect()
ns = n.status
def statut():
    st = ns(); st["temp"] = 45.0; st["etat"], st["alertes"] = ("crit", ["Température critique : 84 °C"]) if crit[0] else ("ok", [])
    return st
n.status = statut
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
def boucle():
    while True:
        try:
            h.minecraft.etat = etat_mc; h.horloge.tick(); h.ecran_vivant.tick(); h.invites.tick(); h.scene.tick()
            if n.events.listeners:
                n.events.publish("etat", h.snapshot(n.status()))
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(1)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
for l in sys.stdin:
    o = json.loads(l)
    for d in (h.scene.debit, h.invites.debit, h.ecran_vivant.debit): d.vus.clear()
    if "crit" in o: crit[0] = o["crit"]
    if "faim" in o:
        with h.scene.lock: h.scene.d["chat"]["soin"].update(g=0, gt=0)
    if "retard" in o:
        with h.scene.lock: h.scene.d["echeances"][0]["date"] = time.strftime("%Y-%m-%d", time.localtime(now - 2 * 86400))
    print(json.dumps({"scene": h.scene.d, "agents": ag.roster(), "memoire": ag.memoire_status(), "types": h.notifs.reglages()["types"].get("echeance"), "octets": len(json.dumps(h.scene.resume(), ensure_ascii=False, separators=(",", ":")).encode())}), flush=True)
srv.shutdown()
`;

async function capture(p, nom) { if (!CAPTURES) return; fs.mkdirSync(CAPTURES, { recursive: true });
  await p.evaluate(() => { const w = document.createTreeWalker(document.body, 4); while (w.nextNode()) if (/Justin/.test(w.currentNode.nodeValue)) w.currentNode.nodeValue = w.currentNode.nodeValue.replaceAll('Justin', 'Alex'); });      // aucun vrai prénom
  await p.screenshot({ path: path.join(CAPTURES, nom) }); }
const attendre = async (f, ms = 7000, pas = 80) => { const t = Date.now(); for (;;) { let r = null; try { r = await f(); } catch { r = null; } if (r) return r; if (Date.now() - t > ms) return null; await pause(pas); } };

const DEFAUTS = (racine) => {
  const vu = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  const dans = [...document.querySelectorAll(`${racine} *`)].filter((e) => vu(e) && !e.closest('.sc-onglets') && !e.closest('.bandeau-pin'));      // (les onglets défilent de côté, exprès)
  const boites = dans.filter((e) => e.tagName === 'BUTTON');
  const chevauche = [];
  for (let i = 0; i < boites.length; i++) for (let j = i + 1; j < boites.length; j++) {
    const a = boites[i], b = boites[j];
    if (a.contains(b) || b.contains(a) || a.closest('.etat-commun') || b.closest('.etat-commun')) continue;
    const x = a.getBoundingClientRect(), y = b.getBoundingClientRect();
    if (Math.min(x.right, y.right) - Math.max(x.left, y.left) > 2 && Math.min(x.bottom, y.bottom) - Math.max(x.top, y.top) > 2 && !a.closest('.dlg-corps') !== !b.closest('.dlg-pied')) chevauche.push(`${a.textContent.trim().slice(0, 16)}/${b.textContent.trim().slice(0, 16)}`);
  }
  return {
    vus: dans.length,
    large: document.documentElement.scrollWidth > innerWidth ? document.documentElement.scrollWidth : 0,
    hors: dans.filter((e) => !e.closest('svg') && (e.getBoundingClientRect().right > innerWidth + 1 || e.getBoundingClientRect().left < -1)).map((e) => e.className || e.tagName).slice(0, 6),
    coupes: dans.filter((e) => e.children.length === 0 && e.textContent.trim() && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0 && getComputedStyle(e).display !== 'inline' && getComputedStyle(e).textOverflow !== 'ellipsis' && !e.classList.contains('visuel-cache')).map((e) => `${e.parentElement.className}>${e.className || e.tagName}:${e.textContent.slice(0, 20)}`).slice(0, 6),
    boutons: boites.filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.trim().slice(0, 24)).slice(0, 6),
    petits: innerWidth > 500 ? [] : boites.filter((e) => !e.classList.contains('inter') && (e.offsetHeight < 43 || e.offsetWidth < 43)).map((e) => `${e.textContent.trim().slice(0, 20)} ${e.offsetWidth}x${e.offsetHeight}`).slice(0, 6),
    chevauche: chevauche.slice(0, 6),
  };
};
const propre = (d) => d.vus > 0 && !d.large && !d.hors.length && !d.coupes.length && !d.boutons.length && !d.petits.length && !d.chevauche.length;

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-scene72-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const suite = () => new Promise((res, rej) => { lignes.once('line', (l) => res(JSON.parse(l))); setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000).unref(); });
  const info = await suite();
  let file = Promise.resolve();
  const dire = (o = {}) => (file = file.then(async () => { const r = suite(); service.stdin.write(JSON.stringify(o) + '\n'); return r; }));
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const req = async (methode, route, corps, h = ECRAN) => { const r = await fetch(B + route, { method: methode, headers: h, body: corps === undefined ? undefined : JSON.stringify(corps) }); return { s: r.status, j: await r.json() }; };
  await req('POST', '/api/auth/pin', { pin: PIN });
  const jeton = (await req('POST', '/api/auth/connexion', { pin: PIN }, { 'Content-Type': 'application/json' })).j.jeton;
  const nav = await chromium.launch();
  const errs = [];
  const ouvrir = async (o, nom) => {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 800 }, ...o });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {}
      window.__sons = 0;                                  // combien de contextes audio la page a créés
      for (const k of ['AudioContext', 'webkitAudioContext']) if (window[k]) { const A = window[k]; window[k] = class extends A { constructor(...a) { super(...a); window.__sons++; } }; } });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
    p.on('console', (m) => { if (m.type() === 'warning' && /sans gestionnaire/.test(m.text()) || m.type() === 'error' && /Content Security/.test(m.text())) errs.push(`${nom} : ${m.text()}`); });
    return { ctx, p };
  };
  const pret = (p) => p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 20000 });
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const aller = async (p, o) => { await p.evaluate((x) => { location.hash = x; }, `#/scene/${o}`); await p.waitForSelector(`.jn-onglets a.actif[href="#/scene/${o}"]`); await pause(350); };
  const texte = (p, s = '.scene') => p.evaluate((x) => document.querySelector(x)?.innerText || '', s);
  const D = '.calque.dessus ';
  const jeu = (p, f, a) => p.evaluate(`import('/js/mini-jeux.js').then((m) => (${f})(m, ${JSON.stringify(a ?? null)}))`);
  const jour = (k) => { const d = new Date(); d.setDate(d.getDate() + k); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  try {
    const T = await ouvrir(TEL, 'téléphone'), q = T.p;
    const lectures = [];
    q.on('request', (r) => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/')) lectures.push(r.method() + ' ' + u.pathname); });
    await T.ctx.addInitScript((j) => sessionStorage.setItem('ydz_jeton', j), jeton);
    await q.goto(`${B}/#/accueil`); await pret(q);
    await q.waitForSelector('.sc-bande .sc-niveau'); await q.waitForSelector('.sc-astuce', { timeout: 8000 });
    let e = await dire();
    verifier('F1', /Niveau \d/.test(await texte(q, '.sc-bande')) && /Le saviez-vous/.test(await texte(q, '.sc-bande')) && e.octets <= 300 && !lectures.some((l) => l.startsWith('GET /api/scene')), `accueil : niveau, série, astuce, sans lecture de plus ; bloc « scene » : ${e.octets} octets`, [await texte(q, '.sc-bande'), lectures]);

    // --- le chat
    await q.tap('.sc-liens a[href="#/scene/chat"]'); await q.waitForSelector('[data-action="sc-remplir"]:not([disabled])');
    await q.tap('[data-action="sc-remplir"]'); await q.waitForSelector('[data-action="sc-remplir"][disabled]');
    e = await dire();
    const verrouille = await q.evaluate(() => document.querySelector('[data-action="sc-habiller"][data-v="couronne"]').disabled);
    await q.tap('[data-action="sc-habiller"][data-v="bandana"]'); await q.waitForSelector('[data-v="bandana"].actif');
    await q.tap('[data-action="sc-habiller"][data-v="etoiles"]'); await q.waitForSelector('[data-v="etoiles"].actif');
    const h1 = await dire();
    verifier('F2', e.scene.chat.a >= 52.5 && e.scene.chat.soin.g === 1 && verrouille && h1.scene.chat.acc === 'bandana' && h1.scene.chat.panier === 'etoiles', 'gamelle remplie, bandana et panier choisis ; la couronne attend 80 d\'affection', [e.scene.chat, verrouille, h1.scene.chat]);

    // --- les jeux, au doigt
    await aller(q, 'jeux'); await q.waitForSelector('[data-action="mj-ouvrir"]');
    await q.tap('[data-action="mj-ouvrir"][data-v="2048"]'); await q.waitForSelector('.mj-2048');
    await jeu(q, '(m) => { m.J.deux.g = [2,2,0,0, 0,0,0,0, 0,0,0,0, 0,0,0,0]; m.J.deux.score = 0; }');
    const boite = await q.locator('.mj-2048').boundingBox();
    const cdp = await T.ctx.newCDPSession(q);
    const glisse = async (dx, dy) => { const x = boite.x + boite.width / 2, y = boite.y + boite.height / 2; await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] }); for (let i = 1; i <= 5; i++) await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x + dx * i / 5, y: y + dy * i / 5 }] }); await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); await pause(120); };
    await glisse(-90, 0);
    const p1 = await jeu(q, '(m) => ({ g: m.J.deux.g, s: m.J.deux.score, c: m.J.deux.coups, y: scrollY })');
    await jeu(q, '(m) => { Object.assign(m.J.deux, { g: [2,4,2,4, 4,2,4,2, 2,4,2,4, 4,2,8,8].map((v, i) => (i === 0 ? 512 : v)), score: 4600, coups: 300, ms: 200000 }); }');
    await glisse(-90, 0);
    await jeu(q, '(m) => { m.J.deux.g = [512,4,2,4, 4,2,4,2, 2,4,2,4, 4,2,16,16]; }'); await glisse(-90, 0);
    for (let i = 0; i < 30 && !(await jeu(q, '(m) => m.J.deux.fini')); i++) { await jeu(q, '(m) => { m.J.deux.g = [512,4,2,4, 4,2,4,2, 2,4,2,4, 0,2,4,64]; }'); await glisse(-90, 0); }
    const r48 = await attendre(async () => (await dire()).scene.records['2048']?.m);
    verifier('F3', p1.g[0] === 4 && p1.s === 4 && p1.c === 1 && p1.y === 0 && r48?.score >= 4600 && r48.tuile === 512, '2048 : le doigt glisse, les tuiles s\'assemblent, la page ne défile pas ; partie finie : record gardé par la tour', [p1, r48]);
    await capture(q, 'tel-jeu-2048-fini.png');
    await q.tap('.mj-fin [data-action="mj-neuf"]'); await q.tap('[data-action="mj-fermer"]');
    await q.tap('[data-action="mj-ouvrir"][data-v="paires"]'); await q.waitForSelector('.mj-carte');
    await q.tap('[data-action="mj-paires"][data-v="6"]'); await pause(150);
    const cartes = await jeu(q, '(m) => m.J.mem.cartes');
    const deux = [0, cartes.findIndex((c, i) => i > 0 && c !== cartes[0])];
    for (const i of deux) await q.tap(`.mj-carte[data-i="${i}"]`);
    await pause(200);
    const montrees = await q.evaluate(() => document.querySelectorAll('.mj-carte.vue').length); await pause(1100);
    const cachees = await q.evaluate(() => document.querySelectorAll('.mj-carte.vue').length);
    for (let c = 0; c < 6; c++) for (const i of cartes.map((v, k) => (v === c ? k : -1)).filter((k) => k >= 0)) { await q.tap(`.mj-carte[data-i="${i}"]`); await pause(320); }
    const rm = await attendre(async () => (await dire()).scene.records.paires?.['6']);
    verifier('F4', montrees === 2 && cachees === 0 && rm?.coups === 7 && await q.evaluate(() => Boolean(document.querySelector('.mj-fin'))), 'paires : deux cartes retournées puis cachées, six paires trouvées en 7 essais, record gardé', [montrees, cachees, rm]);
    await q.tap('[data-action="mj-fermer"]'); await q.tap('[data-action="mj-ouvrir"][data-v="morpion"]'); await q.waitForSelector('.mj-case');
    await q.tap('.mj-case[data-i="4"]');
    const rep = await attendre(() => jeu(q, "(m) => (m.J.mor.g.filter((v) => v === 'O').length === 1 && m.J.mor.tour === 'X' ? m.J.mor.g : null)"));
    await jeu(q, "(m) => { Object.assign(m.J.mor, { g: ['X','X','', 'O','O','', '','',''], tour: 'X', ms: 9000 }); }");
    await q.evaluate(() => window.dispatchEvent(new Event('resize'))); await q.waitForSelector('.mj-case[data-i="2"]:not([disabled])'); await q.tap('.mj-case[data-i="2"]');
    const rmo = await attendre(async () => (await dire()).scene.records.morpion?.normal);
    await q.waitForSelector('.mj-fin', { timeout: 6000 }).catch(() => {});
    verifier('F5', Boolean(rep) && rmo?.serie === 1 && /Gagné/.test(await texte(q, '.mj-fin')), 'morpion : la tour répond ; une partie gagnée, une série de 1', [rep, rmo]);
    await q.tap('[data-action="mj-suite"]');
    const commence = await attendre(() => jeu(q, "(m) => (m.J.mor.g.filter(Boolean).length === 1 ? m.J.mor.serie : null)"));
    verifier('F6', commence === 1, 'la suivante : la tour commence, la série continue', commence);

    // --- missions à échéance
    await aller(q, 'missions'); await q.waitForSelector('[data-champ="msTache"]');
    await q.fill('[data-champ="msTache"]', 'Trier <img src=x onerror=window.__xss=1> les photos'); await q.fill('[data-champ="msDate"]', jour(3));
    await q.tap('[data-action="sc-ajouter"]'); await q.waitForSelector('.sc-mission');
    e = await dire();
    const t1 = await texte(q, '.sc-mission');
    await dire({ retard: 1 }); await q.evaluate(() => { location.hash = '#/scene/chat'; }); await aller(q, 'missions'); await q.waitForSelector('.sc-mission.retard');
    const t2 = await texte(q, '.sc-mission.retard small');
    await q.tap('[data-action="sc-rappels"]'); await q.waitForSelector('[data-action="sc-rappels"].actif');
    const avecRappel = (await dire()).types;
    await q.tap('.sc-coche'); await q.waitForSelector('.sc-mission.faite');
    verifier('F7', e.scene.echeances.length === 1 && e.types === false && /dans 3 jours/.test(t1) && /En retard de 2 jours, ça arrive/.test(t2) && avecRappel === true && (await dire()).scene.echeances[0].faite > 0 && !(await q.evaluate(() => window.__xss)), 'mission : ajoutée, « en retard, ça arrive », cochée ; rappels éteints au départ ; texte hostile affiché tel quel', [e.scene.echeances, t1, t2, avecRappel]);

    // --- mémoire des agents
    await aller(q, 'memoire'); await q.waitForSelector('.sc-souvenirs li');
    const n1 = await q.evaluate(() => document.querySelectorAll('.sc-souvenirs li').length);
    await q.fill('[data-champ="meCherche"]', 'MISES a jour'); await q.waitForFunction(() => document.querySelectorAll('.sc-souvenirs li').length === 1);
    await q.fill('[data-champ="meCherche"]', ''); await q.waitForFunction(() => document.querySelectorAll('.sc-souvenirs li').length === 3);
    await q.tap('[data-action="sc-tri"][data-v="agent"]'); await pause(150);
    const ordre = await q.evaluate(() => [...document.querySelectorAll('.sc-souvenirs header b')].map((b) => b.innerText));
    await q.tap('[data-action="sc-qui"][data-v="equipe"]'); await q.waitForFunction(() => document.querySelectorAll('.sc-souvenirs li').length === 1);
    await q.tap('[data-action="sc-oublier"]'); await q.waitForFunction(() => !document.querySelector('.sc-souvenirs li'));
    e = await dire();
    await q.tap('[data-action="sc-qui"][data-v=""]'); await q.tap('[data-action="sc-tout-oublier"]'); await q.waitForSelector(D + '[data-action="valider"]'); await pause(200); await q.tap(D + '[data-action="valider"]');
    await q.waitForSelector('[data-tenir]'); await pause(200); { const c = await (await q.$('[data-tenir]')).boundingBox(); await q.mouse.move(c.x + c.width / 2, c.y + c.height / 2); await q.mouse.down(); await pause(2300); await q.mouse.up(); }      // 1.0.73 : second geste
    const videe = await attendre(async () => { const m = (await dire()).memoire; return !m.equipe && !Object.keys(m.agents).length; });
    verifier('F8', n1 === 3 && ordre.join() === [...ordre].sort((a, b) => a.localeCompare(b, 'fr')).join() && e.memoire.equipe === 0 && Object.keys(e.memoire.agents).length === 2 && videe && !(await q.evaluate(() => window.__xss)), 'mémoire : recherche sans accents, tri, filtre ; un souvenir effacé, puis tout', [n1, ordre, e.memoire]);

    // --- bulletin, année, niveau
    await aller(q, 'bulletin'); await q.waitForSelector('.sc-bulletin li');
    const bu = await q.evaluate(() => [...document.querySelectorAll('.sc-bulletin p')].map((x) => x.innerText));
    const notifAvant = (await dire()).scene.reglages.bulletin_notifier;
    await q.tap('[data-action="sc-bulletin-notif"]'); await q.waitForSelector('[data-action="sc-bulletin-notif"].actif');
    verifier('F9', bu.length === 3 && bu.every((x) => x.length > 8) && notifAvant === false && (await dire()).scene.reglages.bulletin_notifier === true, 'bulletin : une phrase par agent ; la notification est éteinte tant qu\'on ne l\'allume pas', bu);
    await aller(q, 'annee'); await q.waitForSelector('.sc-heros'); const an = await texte(q, '.sc-annee');
    await aller(q, 'niveau'); await q.waitForSelector('.sc-series'); const niv = await texte(q);
    verifier('F10', /La tour compte depuis/.test(an) && /Rien n'est envoyé nulle part/.test(an) && /9\s*sauvegardes réussies/.test(an) && /sauvegardes? réussies? d'affilée/.test(niv) && /points/.test(niv), 'année : chiffres et ce qui manque ; niveau : séries et points', [an.slice(0, 300), niv.slice(0, 300)]);

    // --- décors, ambiance
    const avant = await q.evaluate(() => window.__sons);
    await aller(q, 'decor'); await q.waitForSelector('[data-action="sc-decor"]'); await q.tap('[data-action="sc-decor"][data-v="automne"]'); await q.waitForSelector('[data-v="automne"].actif');
    await q.tap('[data-action="sc-ambiance"][data-v="pluie"]'); await q.waitForSelector('[data-action="sc-silence"]');
    const joue = await q.evaluate(() => window.__sons);
    await dire({ crit: true });
    const coupee = await attendre(() => q.evaluate(() => !document.querySelector('[data-action="sc-silence"]')));
    await q.tap('[data-action="sc-ambiance"][data-v="feu"]'); await pause(300);
    const refusee = await q.evaluate(() => !document.querySelector('[data-action="sc-silence"]')); await dire({ crit: false });
    verifier('F11', avant === 0 && joue === 1 && coupee && refusee && (await dire()).scene.reglages.decor === 'automne', 'décor choisi ; aucun son avant l\'appui ; une alerte critique coupe l\'ambiance et empêche d\'en lancer une', [avant, joue, coupee, refusee]);

    // --- peu de lectures (le flux et /api/etat, comme sur toutes les pages, mis à part)
    await aller(q, 'chat'); await pause(400); lectures.length = 0; await pause(12000);
    const sc = lectures.filter((l) => !/\/api\/(events|apps|ping|etat)/.test(l));
    verifier('F12', !sc.length, 'page laissée ouverte 12 s : aucune lecture de plus', sc);

    // --- apparence d'un agent
    await q.evaluate(() => { location.hash = '#/agents'; }); await q.waitForSelector('[data-action="ag-perso"]'); await pause(500);
    await q.tap('[data-action="ag-perso"]'); await q.waitForSelector(D + '[data-champ="nomPerso"]');
    await q.fill(D + '[data-champ="nomPerso"]', 'Tournesol'); await q.tap(D + '[data-action="ag-place"][data-v="1"]'); await q.tap(D + '[data-action="ag-couleur"][data-v="#F6C445"]'); await q.tap(D + '[data-action="ag-enregistrer"]');
    e = await attendre(async () => { const x = await dire(); return x.agents[0].nom === 'Tournesol' ? x : null; });
    await q.waitForFunction(() => !document.querySelector('.calque')); await pause(400);
    await q.tap('[data-action="ag-perso"]'); await q.waitForSelector(D + '[data-action="ag-origine"]'); await q.tap(D + '[data-action="ag-origine"]'); await q.waitForSelector(D + '[data-action="valider"]'); await pause(200); await q.tap(D + '[data-action="valider"]');
    const o = await attendre(async () => { const x = await dire(); return x.agents[0].nom === 'Docteur' ? x : null; });
    verifier('F13', e && e.agents[0].couleur === '#F6C445' && e.agents[0].bureau.place === 1 && e.agents[1].bureau.place === 0 && o && o.agents[0].couleur === '#E5484D' && o.agents[0].bureau.place === 0, 'agent : nom, couleur, bureau échangé ; puis remis d\'origine', [e?.agents, o?.agents]);
    await T.ctx.close();

    // ================================================================================ écran de la tour, sans code
    const E = await ouvrir({ viewport: { width: 1024, height: 600 }, hasTouch: true }, 'écran'), p = E.p;
    const luesE = []; p.on('request', (r) => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/scene')) luesE.push(r.method() + ' ' + u.pathname); });
    const billet = (await req('POST', '/api/ecran/billet', {})).j.billet;
    await p.goto(`${B}/?affichage=1&billet=${billet}`); await pret(p);
    await p.waitForSelector('[data-action="sc-ecran-jeux"]', { timeout: 15000 }); await p.tap('[data-action="sc-ecran-jeux"]');
    await p.waitForSelector('.sc-ecran [data-action="mj-ouvrir"]'); await p.tap('[data-action="mj-ouvrir"][data-v="2048"]'); await p.waitForSelector('.sc-ecran .mj-2048');
    /** Qu'est-ce qui est au-dessus, au milieu du plateau ? */
    const dessus = () => p.evaluate(() => { const r = document.querySelector('.mj-plateau')?.getBoundingClientRect(); const e = r && document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return e ? (e.closest('.mj-plateau') ? 'jeu' : e.closest('.alerte-ecran') ? 'alerte' : e.closest('.ev-message') ? 'message' : e.closest('.sonnerie') ? 'sonnerie' : e.className) : 'rien'; });
    const vu = { jeu: await dessus() };
    await dire({ crit: true }); vu.alerte = await attendre(async () => (await dessus()) === 'alerte'); await pause(900); await capture(p, 'ecran-1024-jeu-alerte.png'); await dire({ crit: false });
    await attendre(async () => (await dessus()) === 'jeu');
    await req('POST', '/api/ecran-vivant', { action: 'message', texte: 'À table !', minutes: 1 }); vu.message = await attendre(async () => (await dessus()) === 'message');
    await p.tap('.ev-message'); vu.retour = await attendre(async () => (await dessus()) === 'jeu');
    await req('POST', '/api/horloge', { action: 'minuteur', duree_s: 1, nom: 'Pâtes' }); vu.sonnerie = await attendre(async () => (await dessus()) === 'sonnerie', 9000);
    await req('POST', '/api/horloge', { action: 'arreter' }); await attendre(async () => (await dessus()) === 'jeu');
    verifier('F14', vu.jeu === 'jeu' && vu.alerte && vu.message && vu.retour && vu.sonnerie, 'un jeu en cours sur l\'écran : alerte critique, message et sonnerie passent par-dessus, puis le jeu est toujours là', vu);
    // --- A72-09 : un dialogue oublié (le tableau d'honneur) ne cache ni l'alerte critique, ni un message
    const oublier = () => p.evaluate(() => import('/js/vues/accueil.js').then((m) => m.ouvrirTrophees())).then(() => p.waitForSelector('.calque .dlg-trophees, .calque.dlg-trophees, .calque .trophees-liste'));
    const milieu = () => p.evaluate(() => { const e = document.elementFromPoint(innerWidth / 2, innerHeight / 2); return e?.closest('.alerte-ecran') ? 'alerte' : e?.closest('.ev-message') ? 'message' : e?.closest('.calque') ? 'dialogue' : 'page'; });
    await oublier(); const c0 = await milieu(); await dire({ crit: true }); const c1 = await attendre(async () => (await milieu()) === 'alerte'); await pause(700); await capture(p, 'ecran-1024-dialogue-alerte.png');
    // ouvert PENDANT l'alerte (le code pour agir) : il reste, sous la bande rouge ; une minute sans toucher, il se ferme
    await p.touchscreen.tap(3, 597); await oublier(); await pause(2500); const c2 = await milieu(), bande = await p.evaluate(() => { const e = document.querySelector('.ev-critique'); return Boolean(e) && /84/.test(e.textContent) && document.elementsFromPoint(innerWidth / 2, 20).length > 0 && Number(getComputedStyle(e).zIndex) > 85; });
    await p.evaluate(() => { const v = Date.now; window.__v = v; Date.now = () => v() + 61000; }); const c3 = await attendre(async () => (await milieu()) === 'alerte'); await p.evaluate(() => { Date.now = window.__v; });
    await dire({ crit: false }); await attendre(async () => (await milieu()) === 'page');
    verifier('F19', c0 === 'dialogue' && c1 && c2 === 'dialogue' && bande && c3, 'dialogue resté ouvert, puis alerte critique : l\'alerte est devant ; ouvert pendant l\'alerte, il reste sous la bande rouge, une minute au plus sans toucher', [c0, c1, c2, bande, c3]);
    await oublier(); const m0 = await milieu(); await dire(); await req('POST', '/api/ecran-vivant', { action: 'message', texte: 'À table !', minutes: 1 }); const m1 = await attendre(async () => (await milieu()) === 'message'); await pause(700); await capture(p, 'ecran-1024-dialogue-message.png');
    await p.tap('.ev-message'); const m2 = await attendre(async () => (await dessus()) === 'jeu');
    verifier('F20', m0 === 'dialogue' && m1 && m2 && !(await p.$('.calque')), 'dialogue resté ouvert, puis message : le message est devant ; touché, le jeu est toujours là', [m0, m1, m2]);
    // --- fusion : les pages de la 1.0.70 (« Comment rejoindre ») et de la 1.0.71 (routines), avec un dialogue oublié dessus
    const fusion = {};
    for (const [page, sel] of [['jeux', '.ju-ecran'], ['routines', '.rt-ecran']]) {
      const aller2 = () => p.evaluate((x) => import('/js/ecran.js').then((m) => m.visiter(x)), page);
      await p.touchscreen.tap(3, 597); await aller2(); await p.waitForSelector(sel, { timeout: 9000 }); await pause(300); const l = fusion[page] = [];
      l.push(await milieu() === 'page'); await oublier(); l.push(await milieu() === 'dialogue');
      await dire({ crit: true }); l.push(Boolean(await attendre(async () => (await milieu()) === 'alerte'))); await dire({ crit: false }); l.push(Boolean(await attendre(async () => (await milieu()) === 'page')));
      await p.touchscreen.tap(3, 597); await aller2(); await p.waitForSelector(sel, { timeout: 9000 }); await oublier(); await req('POST', '/api/ecran-vivant', { action: 'message', texte: 'À table !', minutes: 1 }); l.push(Boolean(await attendre(async () => (await milieu()) === 'message')));
      await p.tap('.ev-message'); l.push(Boolean(await attendre(async () => (await milieu()) === 'page')));
    }
    verifier('F25', Object.values(fusion).every((l) => l.length === 6 && l.every(Boolean)), 'pages « Comment rejoindre » et « Routines » de l\'écran : l\'alerte critique et le message passent devant la page et le dialogue oublié', fusion);
    const jo = await p.evaluate(() => import('/js/scene-tour.js').then(({ joueurs: f }) => { const m = (x) => ({ hub: 'forge', minecraft: { en_ligne: true, noeud: 'forge', noms: ['Pixel_31'], ...x } }); return [m({}), m({ noeud: 'atlas' }), m({ noeud: undefined }), m({ en_ligne: false }), m({ noms: 'x' }), { hub: 'forge', minecraft: null }].map((e) => f(e).length).join(); }));
    verifier('F26', jo === '1,0,0,0,0,0', 'joueurs en visite : seulement ceux du serveur de la tour, jamais ceux qu\'un autre Pi annonce', jo);
    // --- A72-12 : « Arrêter » visible sans défiler, quel que soit le nom
    const boutons = {};
    for (const nom of ['Pâtes', 'Gratin dauphinois au four 200°', 'W'.repeat(30)]) {
      await dire(); await req('POST', '/api/horloge', { action: 'minuteur', duree_s: 1, nom }); await p.waitForSelector('.sonnerie-arreter', { timeout: 9000 }); await pause(500);
      boutons[nom.slice(0, 6)] = await p.evaluate(() => { const b = document.querySelector('.sonnerie-arreter').getBoundingClientRect(), t = document.elementFromPoint(b.left + b.width / 2, b.bottom - 4), n = document.querySelector('.sonnerie-nom').getBoundingClientRect(); return { haut: Math.round(b.top), bas: Math.round(b.bottom), vu: Boolean(t?.closest('.sonnerie-arreter')), nom: n.bottom <= b.top + 1 && n.right <= innerWidth && n.left >= 0 }; });
      if (nom[0] === 'W') await capture(p, 'ecran-1024-sonnerie-nom-large.png');
      await p.tap('.sonnerie-arreter'); await p.waitForFunction(() => !document.querySelector('.sonnerie'));
    }
    verifier('F21', Object.values(boutons).every((b) => b.haut >= 0 && b.bas <= 600 && b.vu && b.nom), 'sonnerie à 1024 × 600 : « Arrêter » entier et touchable sans défiler, même avec le nom le plus large', boutons);
    await dire(); const sansCode = await req('POST', '/api/scene', { action: 'records_effacer' });
    const session = { 'Content-Type': 'application/json', Authorization: 'Bearer ' + jeton };
    const effacer = async () => { const a = await req('POST', '/api/scene', { action: 'records_effacer' }, session); const reste = Object.keys((await dire()).scene.records).length; return a.s === 428 && reste ? req('POST', '/api/scene', { action: 'records_effacer' }, { ...session, 'X-YDZ-Bon': a.j.bon }) : { s: `un seul geste (${a.s})` }; };      // 1.0.73 : la première demande est refusée et n'efface rien
    verifier('F22', sansCode.s === 401 && (await dire()).scene.records['2048']?.m && jeton && (await effacer()).s === 200 && !Object.keys((await dire()).scene.records).length, 'effacer les records : refusé à l\'écran sans code, permis avec une session', sansCode);
    // --- mode Invités
    await req('POST', '/api/invites', { duree: '2h' }); await attendre(async () => (await req('GET', '/api/etat')).j.scene?.invites === true);
    const et = (await req('GET', '/api/etat')).j; luesE.length = 0;
    const refus = [(await req('GET', '/api/scene')).s, (await req('GET', '/api/scene/bulletin')).s, (await req('GET', '/api/scene/annee')).s, (await req('POST', '/api/scene', { action: 'gamelle' })).s, (await req('GET', '/api/agents')).s];
    await p.waitForSelector('[data-action="sc-ecran-jeux"], .sc-ecran', { timeout: 9000 });
    if (await p.$('.ev-invites [data-action="sc-ecran-jeux"]')) await p.tap('.ev-invites [data-action="sc-ecran-jeux"]');
    await p.waitForSelector('.sc-ecran'); await jeu(p, "(m) => { m.J.ouvert = 'morpion'; m.J.mor = null; }"); await p.waitForSelector('.sc-ecran .mj-case', { timeout: 9000 }).catch(() => {});
    await jeu(p, "(m) => { Object.assign(m.J.mor, { g: ['X','X','', 'O','O','', '','',''], tour: 'X', ms: 9000 }); }"); await pause(1500); await p.tap('.mj-case[data-i="2"]'); await pause(700);
    verifier('F15', refus.every((x) => x === 403) && Object.keys(et.scene).sort().join() === 'avril,chat,decor,invites' && et.minecraft === null && !luesE.length && /Gagné/.test(await texte(p, '.mj-fin')), 'mode Invités : décor et chat seulement, routes refusées ; on peut jouer, rien n\'est lu ni enregistré', [refus, et.scene, luesE]);
    await E.ctx.close();

    // ================================================================================ démonstration : mise en page, captures
    const D1 = await ouvrir(TEL, 'démo téléphone'), d = D1.p, pages = {}, OC = ['chat', 'jeux', 'niveau', 'missions', 'bulletin', 'memoire', 'annee', 'decor'];
    const entier = async (p, nom, l) => { if (!CAPTURES) return; const h = await p.evaluate(() => { const s = document.querySelector('.scene'); return s.scrollHeight; }); await p.setViewportSize({ width: l, height: Math.min(3400, h + 90) }); await pause(250); await capture(p, nom); };
    await d.goto(`${B}/?demo=1#/scene/chat`); await pret(d); await d.waitForSelector('.sc-jauge');
    for (const o2 of OC) {
      await aller(d, o2); await d.waitForSelector('.scene .carte'); await pause(400); pages[o2] = await d.evaluate(DEFAUTS, '.scene');
      await entier(d, `tel-${o2}.png`, 390); await d.setViewportSize({ width: 390, height: 844 });
    }
    await aller(d, 'jeux');
    for (const g of ['2048', 'paires', 'morpion']) {
      await d.tap(`[data-action="mj-ouvrir"][data-v="${g}"]`); await pause(250);
      if (g === '2048') await jeu(d, '(m) => { Object.assign(m.J.deux, { g: [2,4,8,16, 128,64,32,2, 256,512,4,0, 1024,2,0,0], score: 11812 }); m.jouer2048("bas"); }');
      if (g === 'paires') await jeu(d, '(m) => { Object.assign(m.J.mem, { trouvees: [0, 3, 5], vues: [m.J.mem.cartes.indexOf(1)], coups: 6 }); }');
      if (g === 'morpion') await jeu(d, "(m) => { Object.assign(m.J.mor, { g: ['X','','O','','X','','','','O'], serie: 2 }); }");
      await d.evaluate(() => import('/js/noyau.js').then((m) => m.rendre())); await pause(250);
      pages[`jeu ${g}`] = await d.evaluate(DEFAUTS, '.scene'); await capture(d, `tel-jeu-${g}.png`); await d.tap('[data-action="mj-fermer"]');
    }
    await d.evaluate(() => { location.hash = '#/accueil'; }); await d.waitForSelector('.sc-bande'); await pause(500); pages.accueil = await d.evaluate(DEFAUTS, '.sc-bande');
    await d.evaluate(() => document.querySelector('.sc-bande').scrollIntoView({ block: 'center' })); await pause(200); await capture(d, 'tel-accueil-niveau.png');
    await d.evaluate(() => { location.hash = '#/agents'; }); await d.waitForSelector('[data-action="ag-perso"]'); await pause(900); await d.tap('[data-action="ag-perso"]'); await d.waitForSelector(D + '.sc-bureaux'); await pause(400);
    await d.evaluate(() => document.querySelector('.sc-bureaux').scrollIntoView({ block: 'center' })); pages.editeur = await d.evaluate(DEFAUTS, D.trim() + ' .sc-bureaux'); await capture(d, 'tel-agent-apparence.png');
    await D1.ctx.close();
    const D2 = await ouvrir({ viewport: { width: 1440, height: 900 } }, 'démo PC'), c = D2.p;
    await c.goto(`${B}/?demo=1#/scene/chat`); await pret(c); await c.waitForSelector('.sc-jauge');
    for (const o2 of OC) { await aller(c, o2); await c.waitForSelector('.scene .carte'); await pause(400); pages[`PC ${o2}`] = await c.evaluate(DEFAUTS, '.scene'); await capture(c, `pc-${o2}.png`); }
    await c.goto(`${B}/?demo=1&scene=vide#/scene/missions`); await c.reload(); await pret(c); await c.waitForSelector('.qr-vide'); await pause(300);
    for (const o2 of ['missions', 'chat', 'niveau']) { await aller(c, o2); pages[`PC vide ${o2}`] = await c.evaluate(DEFAUTS, '.scene'); }
    await D2.ctx.close();
    // --- A72-11 : la mémoire au téléphone, avec le nom le plus large
    const D3 = await ouvrir(TEL, 'mémoire'), g3 = D3.p; await g3.goto(`${B}/?demo=1#/scene/memoire`); await pret(g3); await g3.waitForSelector('.sc-souvenirs li');
    await g3.evaluate(() => import('/js/vues/scene.js').then(() => { for (const x of document.querySelectorAll('.sc-souvenirs header b span')) x.textContent = 'W'.repeat(16); })); await pause(200);
    const large = await g3.evaluate(() => [...document.querySelectorAll('.sc-souvenirs header')].map((h) => { const r = h.querySelector('.btn').getBoundingClientRect(), t = h.querySelector('small').getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right), Math.round(t.height)]; }));
    await capture(g3, 'tel-memoire-nom-large.png'); await D3.ctx.close();
    verifier('F23', large.length > 1 && large.every(([a, b, h]) => a >= 0 && b <= 390 && h < 30), 'mémoire à 390 px : « effacer » reste à l\'écran, la date sur une ligne, même avec seize W', large);
    // les onglets défilent de côté sur téléphone : ceux qui dépassent sont voulus
    const rates = Object.entries(pages).filter(([, x]) => !propre(x));
    verifier('F16', !rates.length, `téléphone 390 px et PC : rien ne déborde, ne se coupe ni ne se chevauche (${Object.keys(pages).length} vues)`, rates);
    const ecrans = {};
    for (const [w, h] of [[1024, 600], [1280, 800], [1920, 1080]]) {
      const X = await ouvrir({ viewport: { width: w, height: h }, hasTouch: true }, `écran ${w}`), x = X.p;
      await x.goto(`${B}/?demo=1&affichage=1&rotation=0`); await pret(x); await x.waitForSelector('[data-action="sc-ecran-jeux"]', { timeout: 15000 }); await pause(500);
      const accueil = await x.evaluate(DEFAUTS, '.tableau-ecran'); await capture(x, `ecran-${w}-accueil.png`);
      await x.tap('[data-action="sc-ecran-jeux"]'); await x.waitForSelector('.sc-ecran [data-action="mj-ouvrir"]'); await pause(300); await capture(x, `ecran-${w}-jeux.png`);
      ecrans[w] = [accueil, await x.evaluate(DEFAUTS, '.sc-ecran')];
      for (const g of ['2048', 'paires', 'morpion']) {
        await x.tap(`[data-action="mj-ouvrir"][data-v="${g}"]`); await pause(250);
        if (g === '2048') await jeu(x, '(m) => { Object.assign(m.J.deux, { g: [2,4,8,16, 128,64,32,2, 256,512,4,0, 1024,2,0,0], score: 11812 }); m.jouer2048("bas"); }');
        if (g === 'paires') await jeu(x, '(m) => { Object.assign(m.J.mem, { trouvees: [0, 3, 5], vues: [m.J.mem.cartes.indexOf(1)], coups: 6 }); }');
        if (g === 'morpion') await jeu(x, "(m) => { Object.assign(m.J.mor, { g: ['X','','O','','X','','','','O'], serie: 2 }); }");
        await x.evaluate(() => import('/js/noyau.js').then((m) => m.rendre())); await pause(250);
        const v = await x.evaluate(DEFAUTS, '.sc-ecran'), bas = await x.evaluate(() => document.querySelector('.mj-plateau').getBoundingClientRect().bottom <= innerHeight);
        if (!bas) v.large = 'plateau trop bas'; ecrans[w].push(v); await capture(x, `ecran-${w}-jeu-${g}.png`); await x.tap('[data-action="mj-fermer"]');
      }
      await X.ctx.close();
    }
    const mauvais = Object.entries(ecrans).filter(([, l]) => l.some((v) => !propre(v)));
    verifier('F17', !mauvais.length, 'écran de la tour 1024 × 600, 1280 × 800, 1920 × 1080 : jeux entiers, sans défilement', mauvais.map(([w, l]) => [w, l.map((v, i) => [i, propre(v) ? 'ok' : v])]));
    // --- A72-10 : la plaque du niveau n'est plus sous la boîte de dialogue des Bureaux
    const plaques = {};
    for (const [w, h] of [[1024, 600], [1280, 800], [1920, 1080]]) {
      const X = await ouvrir({ viewport: { width: w, height: h }, hasTouch: true }, `bureaux ${w}`), x = X.p;
      await x.goto(`${B}/?demo=1&affichage=1&tele=scene`); await pret(x); await x.waitForSelector('.bureaux-dialogue'); await pause(2500);
      plaques[w] = await x.evaluate(() => import('/js/bureaux.js').then((m) => { const s = document.querySelector('.bureaux'), v = (n) => parseFloat(getComputedStyle(s).getPropertyValue(n)), o = s.getBoundingClientRect(), k = v('--bur-l') / 1536, P = m._banc.PLAQUE, b = document.querySelector('.bureaux-dialogue').getBoundingClientRect(), y = o.top + v('--bur-y') + P.y * k;
        return { haut: Math.round(y), bas: Math.round(y + P.h * k), boite: Math.round(b.top), niveau: m._banc.monde.scene?.niv, dans: y > o.top }; }));
      await X.ctx.close();
    }
    verifier('F24', Object.values(plaques).every((x) => x.niveau > 0 && x.dans && x.bas < x.boite), 'Bureaux à 1024, 1280 et 1920 : la plaque du niveau est au-dessus de la boîte de dialogue', plaques);
    verifier('F18', !errs.length, 'aucune erreur de script, de CSP ni action sans gestionnaire', errs);
  } catch (ex) {
    verifier('FIN', false, 'essai interrompu', String(ex.stack || ex) + ' ' + errs.join(' | '));
  } finally {
    await nav.close();
    service.stdin.end();
    setTimeout(() => service.kill(), 500);
    await pause(700);
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length ? `${echecs.length} échec(s) : ${echecs.join(', ')}` : `Tout est bon (${bons}).`}`);
  process.exit(echecs.length ? 1 : 0);
})();

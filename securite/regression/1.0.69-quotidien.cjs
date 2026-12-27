// Régression 1.0.69 — page « Quotidien » et pages « Courses », « Pomodoro » de l'écran de la tour, au navigateur.
//
//   node securite/regression/1.0.69-quotidien.cjs [dossier des captures]
//
// Hub simulé EN MÉMOIRE sur un port libre (comme 1.0.68-ecran.cjs), jamais ydzd --sim ; nuit et rapport du matin coupés, assistant
// marqué « fait ». Vérifie : courses du téléphone à l'écran (texte hostile, cocher sur l'écran), Pomodoro (mode Travail, retour, phase
// suivante), dates (éditeur, âge, .ics), météo 7 jours et alertes, luminosité, résumé du soir, mode Invités ; puis, en démonstration,
// que rien ne déborde à 390, 1366, 1024 × 600, 1280 × 800 et 1920 × 1080, et qu'aucune page ne lève d'erreur.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.argv[2] || '';
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + (typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 900) : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const XSS = '<img src=x onerror=window.__xss=1>';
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
from ydz import auth, config, majydz, paquet, photos, sauvegarde, visiteur
from ydz.daemon import serve
from ydz.node import Node
from ydz.sim import SimSystem
t = sys.argv[2]
paquet.SAUVEGARDES, paquet.JOURNAL, majydz.DOSSIER = t + "/sv", t + "/paquets.log", t + "/maj"
sauvegarde.DOSSIER_TMP, photos.DOSSIER = t + "/sauvegarde-tmp", t + "/cadre-photo"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
s = SimSystem("forge", sys.argv[1])
n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False, rotation_s=0))
n.local.open = False
def jour(k): return time.strftime("%Y-%m-%d", time.localtime(s.now() + 86400 * k))
n.hub.maison.meteo = {"ville": "Toulouse", "temp": 6, "ressenti": 3, "texte": "Couvert", "icone": "cloud", "vent": 12, "humidite": 80, "maj": int(s.now()),
    "heures": [{"h": "%02dh" % (9 + k), "temp": 5 + k, "icone": "cloud", "pluie": 20} for k in range(8)],
    "jours": [{"date": jour(k), "min": k - 2, "max": 8 + k, "icone": "sun", "texte": "Ciel dégagé", "pluie": 10 * k, "mm": 0.5} for k in range(7)]}
crit = [False]
ns = n.status
def statut():
    st = ns()
    st["temp"] = 45.0
    st["etat"], st["alertes"] = ("crit", ["Pi One surchauffe : 86 °C"]) if crit[0] else ("ok", [])
    return st
n.status = statut
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
def boucle():
    while True:
        try:
            n.hub.horloge.tick(); n.hub.quotidien.tick(); n.hub.ecran_vivant.tick(); n.hub.invites.tick(); n.hub.pomodoro.tick(); n.hub.ciel.tick(); n.hub.resume_soir.tick()
            if n.events.listeners:
                n.events.publish("etat", n.hub.snapshot(n.status()))
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(2)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
for l in sys.stdin:
    o = json.loads(l)
    if "crit" in o: crit[0] = o["crit"]
    if "phase" in o and n.hub.pomodoro.seance:   # la phase en cours finit dans o["phase"] secondes
        n.hub.pomodoro.seance["fin"] = s.monotonic() + o["phase"]
    if "alerte" in o: n.hub.alerte("app", "warn", o["alerte"])
    n.hub.publier()
    print("{}", flush=True)
srv.shutdown()
`;

async function capture(p, nom) { if (!CAPTURES) return; fs.mkdirSync(CAPTURES, { recursive: true }); await p.screenshot({ path: path.join(CAPTURES, nom) }); }
const attendre = async (f, ms = 6000, pas = 60) => { const t = Date.now(); for (;;) { let r = null; try { r = await f(); } catch { r = null; } if (r) return { r, ms: Date.now() - t }; if (Date.now() - t > ms) return { r: null, ms: Date.now() - t }; await pause(pas); } };

// Ce qui déborde ou se chevauche : éléments hors de la page, textes coupés sans points de suspension, cibles trop petites
const DEFAUTS = (racine) => {
  const vu = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  const dans = [...document.querySelectorAll(`${racine} *`)].filter(vu);
  return {
    vus: dans.length,
    large: document.documentElement.scrollWidth > innerWidth ? document.documentElement.scrollWidth : 0,
    hors: dans.filter((e) => !e.closest('svg') && (e.getBoundingClientRect().right > innerWidth + 1 || e.getBoundingClientRect().left < -1)).map((e) => e.className || e.tagName).slice(0, 6),
    coupes: dans.filter((e) => e.children.length === 0 && e.textContent.trim() && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0 && getComputedStyle(e).display !== 'inline' && getComputedStyle(e).textOverflow !== 'ellipsis' && !e.classList.contains('visuel-cache')).map((e) => `${e.parentElement.className}>${e.className || e.tagName}:${e.textContent.trim().slice(0, 24)}`).slice(0, 6),
    boutons: dans.filter((e) => e.tagName === 'BUTTON' && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.trim().slice(0, 24)).slice(0, 6),
    petits: innerWidth > 500 ? [] : dans.filter((e) => e.tagName === 'BUTTON' && !e.classList.contains('inter') && (e.offsetHeight < 43 || e.offsetWidth < 43)).map((e) => `${e.textContent.trim().slice(0, 20)} ${e.offsetWidth}x${e.offsetHeight}`).slice(0, 6),
  };
};
const propre = (d) => d.vus > 0 && !d.large && !d.hors.length && !d.coupes.length && !d.boutons.length && !d.petits.length;

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-quot69-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const suite = () => new Promise((res, rej) => { lignes.once('line', (l) => res(JSON.parse(l))); setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000); });
  const info = await suite();
  const dire = async (o) => { const r = suite(); service.stdin.write(JSON.stringify(o) + '\n'); await r; };
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const req = async (methode, route, corps, h = ECRAN) => { const r = await fetch(B + route, { method: methode, headers: h, body: corps === undefined ? undefined : JSON.stringify(corps) }); return { s: r.status, j: await r.json() }; };
  await req('POST', '/api/auth/pin', { pin: PIN });
  const jeton = (await req('POST', '/api/auth/connexion', { pin: PIN }, { 'Content-Type': 'application/json' })).j.jeton;
  const J = { 'Content-Type': 'application/json', Authorization: `Bearer ${jeton}` };
  const nav = await chromium.launch();
  const errs = [];
  const ouvrir = async (o, nom) => {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 800 }, acceptDownloads: true, ...o });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
    p.on('console', (m) => { if (m.type() === 'warning' && /sans gestionnaire/.test(m.text())) errs.push(`${nom} : ${m.text()}`); });
    return { ctx, p };
  };
  const pret = (p) => p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 20000 });
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  try {
    const E = await ouvrir({}, 'écran'), p = E.p;
    await p.goto(`${B}/?billet=${(await req('POST', '/api/ecran/billet', {})).j.billet}&affichage=1`);
    await pret(p);
    const T = await ouvrir(TEL, 'téléphone'), q = T.p;
    await T.ctx.addInitScript((j) => sessionStorage.setItem('ydz_jeton', j), jeton);
    await q.goto(`${B}/#/quotidien/courses`);
    await pret(q);
    await q.waitForSelector('.jn-saisie');

    // =================================================================================== courses
    await q.fill('[data-champ="crNom"]', `${XSS} Lait`);
    await q.fill('[data-champ="crQte"]', '2 litres');
    await q.tap('[data-action="jn-article-ok"]');
    await q.waitForSelector('.jn-article');
    await q.fill('[data-champ="crNom"]', 'Pain');
    await q.keyboard.press('Enter');
    let r = await attendre(() => q.evaluate(() => document.querySelectorAll('.jn-article').length === 2));
    const vide = await q.evaluate(() => document.querySelector('[data-champ="crNom"]').value);
    const xss = await q.evaluate(() => [document.querySelectorAll('.jn-liste img').length, window.__xss]);
    verifier('Q1', r.r && vide === '' && !xss[0] && !xss[1], 'deux articles ajoutés du téléphone (bouton, Entrée) ; texte hostile échappé', { vide, xss });
    r = await attendre(() => p.evaluate(() => document.querySelector('[data-action="jn-ecran"][data-p="courses"] b')?.textContent === '2'));
    await p.click('[data-action="jn-ecran"][data-p="courses"]');
    const pg = await attendre(() => p.evaluate(() => document.querySelectorAll('.jn-e-courses .jn-article').length === 2), 3000);
    await p.click('.jn-e-courses .jn-article:nth-child(2) .jn-cocher');
    const coche = await attendre(() => q.evaluate(() => /Pain/.test(document.querySelector('.jn-article.coche')?.textContent || '')));
    verifier('Q2', r.r && pg.r && coche.r, "la puce de l'écran ouvre la liste ; cocher sur l'écran se voit sur le téléphone", [r.ms, pg.ms, coche.ms]);
    await q.tap('.jn-article:not(.coche) [data-action="jn-article-modifier"]');
    await attendre(() => q.evaluate(() => document.querySelector('[data-champ="crQte"]').value === '2 litres'));
    await q.fill('[data-champ="crNom"]', 'Lait entier');
    await q.tap('[data-action="jn-article-ok"]');
    await q.waitForFunction(() => /Lait entier/.test(document.querySelector('.jn-liste').textContent));
    await q.tap('[data-action="jn-vider"]');
    r = await attendre(async () => { const l = (await req('GET', '/api/courses')).j.articles; return l.length === 1 && l[0].nom === 'Lait entier'; });
    verifier('Q3', r.r, 'modifier un article, vider les cochés');
    await p.click('[data-action="jn-ecran-retour"]');
    r = await attendre(() => p.evaluate(() => Boolean(document.querySelector('.scene .mosaique'))), 3000);
    verifier('Q4', r.r, "« Accueil » ramène l'écran à ses pages");
    await req('POST', '/api/ecran-vivant', { action: 'tele', commande: 'page', page: 'courses' }, J);
    r = await attendre(() => p.evaluate(() => Boolean(document.querySelector('.jn-e-courses'))), 4000);
    await req('POST', '/api/ecran-vivant', { action: 'tele', commande: 'auto' }, J);
    verifier('Q5', r.r, 'la télécommande montre la liste');

    // =================================================================================== Pomodoro
    await q.goto(`${B}/#/quotidien/pomodoro`);
    await q.waitForSelector('.jn-cadran.arret');
    await q.tap('[data-action="jn-pomo-regler"][data-k="travail"][data-v="30"]');
    await attendre(() => q.evaluate(() => document.querySelector('.jn-cadran b').textContent === '30:00'));
    await q.tap('[data-action="jn-pomo"][data-a="demarrer"]');
    r = await attendre(() => q.evaluate(() => document.querySelector('.jn-cadran.travail b')?.textContent));
    await pause(2300);
    const apres = await q.evaluate(() => document.querySelector('.jn-cadran b').textContent);
    const mode1 = (await req('GET', '/api/mode')).j.actif;
    const past = await attendre(() => p.evaluate(() => { const m = document.querySelector('.mq-maintenant'); return !document.querySelector('.mode-ecran .pastille-mode, .mq-maintenant .pastille-mode') && (m?.textContent.match(/travail/gi) || []).length === 1 && /29:|30:/.test(m.textContent);      /* 1.0.75 : dans « Maintenant » */ }), 5000);
    verifier('Q6', /^(30:0[01]|29:5\d)$/.test(r.r || '') && /^29:5\d$/.test(apres) && mode1 === 'travail' && past.r, "démarrer : le temps descend, mode Normal remplacé par Travail, une seule pastille sur l'écran", { a: r.r, apres, mode1 });
    await p.click('.mq-maintenant [data-action="jn-ecran"]');
    const page = await attendre(() => p.evaluate(() => Boolean(document.querySelector('.jn-e-pomodoro .jn-cadran.travail'))), 3000);
    await dire({ phase: 0 });
    const ph = await attendre(() => p.evaluate(() => Boolean(document.querySelector('.jn-e-pomodoro .jn-cadran.pause'))), 6000);
    verifier('Q7', page.r && ph.r && (await req('GET', '/api/pomodoro')).j.jour.n === 1, "la pastille ouvre le Pomodoro ; la pause arrive toute seule, la phase est comptée");
    await p.click('.jn-e-pomodoro [data-a="arreter"]');
    r = await attendre(() => q.evaluate(() => Boolean(document.querySelector('.jn-cadran.arret'))));
    verifier('Q8', r.r && (await req('GET', '/api/mode')).j.actif === 'normal', "arrêté sur l'écran : retour au mode Normal");
    // A69-03 : pendant un film, la séance compte sans toucher au mode, et la page le dit
    await req('POST', '/api/mode', { mode: 'cinema', duree: '3h' }, J);
    await q.tap('[data-action="jn-pomo"][data-a="demarrer"]');
    r = await attendre(() => q.evaluate(() => Boolean(document.querySelector('.jn-cadran.travail')) && /La tour garde son mode/.test(document.querySelector('.scene').innerText)));
    const film = (await req('GET', '/api/mode')).j.actif;
    await q.tap('[data-action="jn-pomo"][data-a="arreter"]');
    await attendre(() => q.evaluate(() => Boolean(document.querySelector('.jn-cadran.arret'))));
    verifier('Q8b', r.r && film === 'cinema' && (await req('GET', '/api/mode')).j.actif === 'cinema', 'A69-03 : pendant Cinéma, le mode ne bouge ni au départ ni à la fin ; la page le dit', film);
    await req('POST', '/api/mode', { mode: 'normal' }, J);

    // =================================================================================== dates, .ics
    await q.goto(`${B}/#/quotidien/dates`);
    await q.tap('[data-action="jn-date-nouvelle"]');
    await q.fill('[data-champ="daNom"]', `Léa ${XSS}`);
    const auj = new Date();
    await q.fill('[data-champ="daJour"]', String(auj.getDate()));
    await q.fill('[data-champ="daAnnee"]', String(auj.getFullYear() - 20));
    await q.tap('[data-action="jn-avance"][data-v="3"]');
    await q.tap('[data-action="jn-date-ok"]');
    r = await attendre(() => q.evaluate(() => document.querySelector('.qr-ligne')?.innerText));
    await p.click('[data-action="jn-ecran-retour"]');
    const fete = await attendre(() => p.evaluate(() => document.querySelector('.mq-aujourdhui .jour-j')?.innerText), 5000);
    verifier('Q9', /20 ans/.test(r.r || '') && /3 j avant/.test(r.r || '') && /Aujourd['’]hui/i.test(r.r || '') && /Léa/.test(fete.r || '') && !(await q.evaluate(() => window.__xss)), "un anniversaire : âge, rappel avant, et le jour J sur l'écran", [r.r, fete.r]);
    await q.tap('.qr-corps');
    await q.tap('[data-action="jn-mois"]');
    await q.waitForSelector('.liste-choix');
    await q.tap('.liste-choix .choix:nth-child(2)');
    await q.fill('[data-champ="daJour"]', '30');
    await q.tap('[data-action="jn-date-ok"]');
    r = await attendre(() => q.evaluate(() => /n'existe pas/.test(document.querySelector('.messages').textContent) && Boolean(document.querySelector('.qr-editeur'))));
    await q.tap('[data-action="jn-date-annuler"]');
    verifier('Q10', r.r, "le 30 février est refusé avec une phrase, le formulaire reste ouvert");
    const [dl] = await Promise.all([q.waitForEvent('download', { timeout: 8000 }), q.tap('[data-action="jn-ics"]')]);
    const ics = fs.readFileSync(await dl.path(), 'utf8');
    verifier('Q11', dl.suggestedFilename() === 'ydz-rappels.ics' && /^BEGIN:VCALENDAR\r\n/.test(ics) && /SUMMARY:Anniversaire de Léa/.test(ics) && !ics.includes(String(auj.getFullYear() - 20)) && /RRULE:FREQ=YEARLY/.test(ics), 'le fichier .ics se télécharge', ics.slice(0, 60));

    // =================================================================================== météo, luminosité, soir
    await q.goto(`${B}/#/quotidien/meteo`);
    await q.waitForSelector('.jn-jours7');
    let x = await q.evaluate(() => ({ jours: document.querySelectorAll('.jn-jours7 li').length, lune: document.querySelector('.jn-lune-rang b').textContent, lever: document.querySelector('.jn-soleil dd').textContent, lum: Boolean(document.querySelector('[data-action="jn-lum"]')), actifs: document.querySelectorAll('.jn-alerte .inter.actif').length }));
    verifier('Q12', x.jours === 7 && /lune|quartier|croissant/i.test(x.lune) && /^\d\d:\d\d$/.test(x.lever) && x.actifs === 0, "sept jours, soleil et lune ; aucune alerte allumée au départ", x);
    await q.tap('[data-action="jn-alerte"][data-k="gel"]');
    await q.waitForSelector('[data-action="jn-seuil"][data-k="gel"][data-v="-2"]');
    await q.tap('[data-action="jn-seuil"][data-k="gel"][data-v="-2"]');
    await q.waitForSelector('[data-action="jn-lum"]', { timeout: 6000 });
    await q.tap('[data-action="jn-lum"]');
    r = await attendre(async () => { const c = (await req('GET', '/api/ciel')).j; return c.alertes.gel.actif && c.alertes.gel.seuil === -2 && !c.alertes.pluie.actif && c.luminosite.actif; });
    verifier('Q13', r.r, 'allumer le gel, choisir −2°, allumer la luminosité du soir');
    await dire({ alerte: `App en panne ${XSS}` });
    await q.goto(`${B}/#/quotidien/soir`);
    r = await attendre(() => q.evaluate(() => /1 alerte aujourd'hui/.test(document.querySelector('.jn-apercu')?.textContent || '')), 8000);
    x = await q.evaluate(() => [document.querySelector('[data-action="jn-soir"]').getAttribute('aria-checked'), document.querySelectorAll('.jn-apercu img').length]);
    await q.tap('[data-action="jn-soir"]');
    await q.waitForSelector('[data-action="jn-soir-heure"]');
    await q.tap('[data-action="jn-soir-heure"][data-v="20:00"]');
    const s2 = await attendre(async () => { const c = (await req('GET', '/api/resume-soir')).j; return c.actif && c.heure === '20:00'; });
    verifier('Q14', r.r && x[0] === 'false' && x[1] === 0 && s2.r, 'résumé du soir : éteint au départ, aperçu échappé, heure choisie', x);

    // A69-13 : une page ouverte ne relit une route que si sa révision change
    await q.goto(`${B}/#/quotidien/courses`); await q.waitForSelector('.jn-article'); await pause(2500);
    const lues = []; q.on('request', (z) => { if (z.method() === 'GET') lues.push(new URL(z.url()).pathname); });
    await pause(6500);
    const calme = lues.filter((z) => /courses|pomodoro|ciel|resume-soir|quotidien/.test(z)).length;
    await req('POST', '/api/courses', { action: 'ajouter', nom: 'Beurre' });
    r = await attendre(() => q.evaluate(() => /Beurre/.test(document.querySelector('.jn-liste').textContent)));
    const relu = lues.filter((z) => /courses|pomodoro|ciel|resume-soir|quotidien/.test(z));
    verifier('Q16', calme === 0 && r.r && relu.length === 1 && relu[0] === '/api/courses', 'A69-13 : rien relu pendant trois états ; un article ajouté ailleurs : la seule liste de courses, une fois', { calme, relu });

    // =================================================================================== mode Invités
    await req('POST', '/api/invites', { duree: '2h' });
    r = await attendre(() => p.evaluate(() => Boolean(document.querySelector('.ev-invites'))), 6000);
    const cache = await p.evaluate(() => /Lait entier|Léa|Pomodoro/.test(document.body.innerText));
    verifier('Q15', r.r && !cache, "mode Invités : ni courses, ni date, ni Pomodoro sur l'écran");
    await req('POST', '/api/invites', { quitter: true }, J);
    await E.ctx.close(); await T.ctx.close();

    // =================================================================================== mise en page, en démonstration
    const D = await ouvrir(TEL, 'démo téléphone');
    const voir = async (page, url, id, nom, racine, fichier) => {
      await page.goto('about:blank');
      await page.goto(`${B}/${url}`);
      await pret(page); await pause(900);
      const d = await page.evaluate(new Function('r', `return (${DEFAUTS.toString()})(r)`), racine);
      await capture(page, fichier);
      verifier(id, propre(d), nom, propre(d) ? '' : d);
    };
    const nue = async (page, f) => { if (!CAPTURES) return; const h = await page.evaluate(() => document.querySelector('.scene').scrollHeight); const v = page.viewportSize(); await page.setViewportSize({ width: v.width, height: Math.min(3000, h + 90) }); await pause(300); await page.screenshot({ path: path.join(CAPTURES, f) }); await page.setViewportSize(v); };
    for (const [o, f] of [['courses', 'courses'], ['pomodoro', 'pomodoro'], ['dates', 'anniversaires'], ['meteo', 'meteo'], ['soir', 'resume-soir']]) {
      await voir(D.p, `?demo=1${o === 'pomodoro' ? '&pomodoro=1' : ''}#/quotidien/${o}`, `D-${o}`, `téléphone 390 px : ${o}`, '.scene', `telephone-${f}.png`);
      await nue(D.p, `telephone-${f}-entier.png`);
    }
    await voir(D.p, '?demo=1&fete=2#/quotidien/dates', 'D-deux', 'téléphone : deux fêtes le même jour', '.scene', 'telephone-anniversaires-deux.png');
    const jj = await D.p.evaluate(() => [...document.querySelectorAll('.qr-ligne')].slice(0, 2).map((e) => { const n = e.querySelector('b'), z = n.getBoundingClientRect(); return { nom: n.textContent, l: Math.round(z.width), h: Math.round(e.getBoundingClientRect().height), entier: n.scrollWidth <= n.clientWidth + 1 }; }));
    verifier('D-jj', jj.length === 2 && jj.every((z) => z.entier && z.l >= 30 && z.h < 150), "A69-14 : la ligne d'une date du jour garde son nom lisible", jj);
    await D.p.goto('about:blank'); await D.p.goto(`${B}/?demo=1#/quotidien/dates`); await pret(D.p);
    await D.p.tap('[data-action="jn-date-nouvelle"]'); await pause(400);
    let d = await D.p.evaluate(new Function('r', `return (${DEFAUTS.toString()})(r)`), '.jn-deux');
    await capture(D.p, 'telephone-anniversaire-editeur.png');
    verifier('D-ed', propre(d), "téléphone : l'éditeur d'une date", propre(d) ? '' : d);
    await voir(D.p, '?demo=1#/accueil', 'D-acc', "téléphone : les tuiles de l'accueil", '.mq-aujourdhui', 'telephone-accueil.png');
    const coupe = () => D.p.evaluate(() => [...document.querySelectorAll('.mq-aujourdhui *')].filter((e) => e.children.length === 0 && e.textContent.trim() && getComputedStyle(e).display !== 'inline' && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent));
    d = await coupe();
    verifier('D-tui', !d.length, "A69-14 : aucun texte coupé sur les tuiles, l'âge compris", d);
    const O = await ouvrir({ viewport: { width: 1366, height: 768 } }, 'démo PC');
    for (const o of ['courses', 'pomodoro', 'dates', 'meteo', 'soir']) await voir(O.p, `?demo=1${o === 'pomodoro' ? '&pomodoro=pause' : ''}#/quotidien/${o}`, `O-${o}`, `PC 1366 : ${o}`, '.jn-onglets, .scene > .jn-une, .scene > .jn-deux', `pc-${o}.png`);
    await voir(O.p, '?demo=1#/accueil', 'O-acc', 'PC : accueil', '.mq-aujourdhui', 'pc-accueil.png');
    for (const [w, h] of [[1024, 600], [1280, 800], [1920, 1080]]) {
      const Z = await ouvrir({ viewport: { width: w, height: h } }, `démo écran ${w}`);
      for (const [u, f] of [['tele=courses', 'courses'], ['tele=pomodoro&pomodoro=1', 'pomodoro'], ['page=0&fete=1&pomodoro=1', 'accueil'], ['page=0&fete=1', 'accueil-repos'], ['page=0&fete=2', 'accueil-deux'], ['page=1&fete=2', 'meteo']]) {
        await voir(Z.p, `?demo=1&affichage=1&${u}`, `Z${w}-${f}`, `écran ${w} × ${h} : ${f}`, f === 'meteo' ? '.carte.meteo' : f.startsWith('accueil') ? '.mosaique' : '.jn-ecran', `ecran-${w}-${f}.png`);
        if (f.startsWith('accueil')) verifier(`Z${w}-${f}2`, await Z.p.evaluate(() => { const s = document.querySelector('.mq-aujourdhui .jour-j b'); return document.querySelectorAll('.mq-aujourdhui .jour-j').length === 1 && /^Léa( et Tom et Nina)?$/.test(s?.textContent) && s.scrollWidth <= s.clientWidth; }), 'les prénoms fêtés se lisent en entier');
        if (f === 'meteo') { const c = await Z.p.evaluate(() => [...document.querySelectorAll('.scene .fete .agenda-t, .scene .carte.meteo *')].filter((e) => e.children.length === 0 && e.textContent.trim() && getComputedStyle(e).display !== 'inline' && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent)); const n = await Z.p.evaluate(() => document.querySelectorAll('.scene .jour.fete').length); verifier(`Z${w}-${f}2`, n === 2 && !c.length, 'A69-15 : fête du jour et météo se lisent en entier', { n, c }); }
        if (f === 'courses' || f === 'pomodoro') {
          const bas = await Z.p.evaluate(() => { const b = (q) => document.querySelector(q)?.getBoundingClientRect(); const s = b('.jn-ecran'), l = [...document.querySelectorAll('.jn-ecran button, .jn-cadran')].map((e) => e.getBoundingClientRect().bottom); return { l: Math.max(...l), h: innerHeight, s: s.bottom }; });
          verifier(`Z${w}-${f}2`, bas.l <= bas.h, 'tout tient dans la hauteur', bas);
        }
      }
      await Z.ctx.close();
    }
    verifier('ERR', !errs.length, 'aucune erreur de page, aucune action sans gestionnaire', errs);
  } catch (ex) { verifier('EXC', false, 'essai interrompu', String(ex.stack || ex)); } finally {
    await nav.close();
    service.stdin.end(); service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length} échec(s)${echecs.length ? ' : ' + echecs.join(', ') : ''}`);
  process.exit(echecs.length ? 1 : 0);
})();

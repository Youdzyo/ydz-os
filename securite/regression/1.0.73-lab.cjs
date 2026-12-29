// Régression 1.0.73 — « Home lab et sécurité », au navigateur.
//
//   node securite/regression/1.0.73-lab.cjs [dossier des captures]
//
// Hub simulé EN MÉMOIRE sur un port libre de 127.0.0.1, jamais ydzd --sim ; nuit et rapport du matin coupés, assistant marqué « fait » ; les
// sondes sont fabriquées, rien ne part vers Internet. Vérifie : le flux d'événements d'un téléphone, les sept onglets du Labo, le second geste
// (tenir, relâcher, clavier, annuler, retaper le nom), le code d'invité de sa création à son retrait, l'export et l'import, la page d'état ;
// l'écran de la tour sans code ; les noms hostiles ; puis, en démonstration, que rien ne déborde du téléphone à l'écran 1920 × 1080.
const { chromium } = require('playwright');
const fs = require('fs');
const http = require('http');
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
const PIN = '482915', PHRASE = 'cheval orange fenêtre 12', MECHANT = '<img src=x onerror=window.__xss=1>';

const SERVICE = String.raw`
import json, os, socket, subprocess, sys, threading, time
sys.path.insert(0, os.path.join(sys.argv[1], "lib"))
sys.dont_write_bytecode = True
class F:
    returncode, stdout, stderr, pid = 0, b"", b"", 0
    def wait(self, *a, **k): return 0
    def communicate(self, *a, **k): return b"", b""
    def poll(self): return 0
vrai = subprocess.run      # openssl seulement : le fichier de configuration est vraiment chiffré
subprocess.run = lambda *a, **k: vrai(*a, **k) if a and a[0] and a[0][0] == "openssl" else F()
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
s.resolve = lambda h: "192.168.1.30"
s.sonde = lambda ip, p, w, d: None if p == 81 else (0 if w is None else 200, 12)
n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False, rotation_s=0))
n.local.open = False
h = n.hub
h.sondes.reel, h.sondes.depart = True, -1000.0
h.voisins.liste = lambda: [{"mac": "02:00:00:aa:bb:01", "ip": "192.168.1.50", "nom": "<img src=x onerror=window.__xss=1>", "connu": True, "moi": False, "en_ligne": True},
                            {"mac": "02:00:00:aa:bb:02", "ip": "192.168.1.51", "nom": "Enceinte de la grande chambre du premier", "connu": True, "moi": False, "en_ligne": True}]
n.collector.refresh_docker(); n._raw = n.collector.collect()
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
def boucle():
    while True:
        try:
            for m in (h.horloge, h.ecran_vivant, h.invites, h.codes_invites, h.connexions, h.sondes): m.tick()
            h.auth.purger()
            if n.events.listeners:
                n.events.publish("etat", h.snapshot(n.status()))
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(1)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
for l in sys.stdin:
    o = json.loads(l)
    if "dire" in o: n.events.publish("notification", {"niveau": "info", "texte": o["dire"]})
    for d in (h.pieces.debit, h.transfert.debit, h.invites.debit, h.codes_invites.debit, h.sondes.debit): d.vus.clear()
    if "verrouille" in o:
        with h.auth.lock:
            for e in h.auth.sessions.values(): e["vu"] -= 3600
    if "routine" in o: n.state.set("routines", {"liste": [{"id": "abcdef01", "nom": "Soir", "icone": "moon", "actions": [{"type": "musique", "commande": "pause"}], "ecran": True, "jeton": True, "horaire": None}], "autos": [], "suspendu": False})
    print(json.dumps({"flux": n.events.listeners, "notes": [x["texte"] for x in h.tableau._lire()["notes"]], "journal": h.connexions.journal(), "sessions": len(h.auth.sessions), "invites": len(h.codes_invites.sessions), "codes": h.codes_invites.status()["codes"],
                      "volume": h.musique.status()["volume"], "minuteurs": [x["nom"] for x in h.horloge.status()["minuteurs"]], "cibles": h.sondes.cibles(), "page": visiteur.page_reglages(n.state), "types": h.notifs.reglages()["types"], "confirmations": n.state.get("double_confirmation"),
                      "routines": h.routines.liste(), "message": str(h.ecran_vivant.status()) if hasattr(h.ecran_vivant, "status") else "", "sonnerie": h.horloge.sonnerie}, default=str), flush=True)
srv.shutdown()
`;

const attendre = async (f, ms = 7000, pas = 80) => { const t = Date.now(); for (;;) { let r = null; try { r = await f(); } catch { r = null; } if (r) return r; if (Date.now() - t > ms) return null; await pause(pas); } };
async function capture(p, nom) { if (!CAPTURES) return; fs.mkdirSync(CAPTURES, { recursive: true });
  await p.evaluate(() => { const w = document.createTreeWalker(document.body, 4); while (w.nextNode()) if (/Justin/.test(w.currentNode.nodeValue)) w.currentNode.nodeValue = w.currentNode.nodeValue.replaceAll('Justin', 'Alex'); });      // aucun vrai prénom
  await p.screenshot({ path: path.join(CAPTURES, nom) }); }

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
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-lab73-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const suite = () => new Promise((res, rej) => { lignes.once('line', (l) => res(JSON.parse(l))); setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000).unref(); });
  const info = await suite();
  let file = Promise.resolve();
  const dire = (o = {}) => (file = file.then(async () => { const r = suite(); service.stdin.write(JSON.stringify(o) + '\n'); return r; }));
  const B = `http://127.0.0.1:${info.port}`, J = { 'Content-Type': 'application/json' };
  const ECRAN = { 'X-YDZ-Local': info.ecran, ...J };
  const req = async (methode, route, corps, h = ECRAN) => { const r = await fetch(B + route, { method: methode, headers: h, body: corps === undefined ? undefined : JSON.stringify(corps) }); return { s: r.status, j: await r.json() }; };
  await req('POST', '/api/auth/pin', { pin: PIN });
  const jeton = (await req('POST', '/api/auth/connexion', { pin: PIN }, J)).j.jeton, SESSION = { Authorization: `Bearer ${jeton}`, ...J };
  const nav = await chromium.launch();
  const errs = [];
  const ouvrir = async (o, nom) => {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 800 }, locale: 'fr-FR', timezoneId: 'Europe/Paris', acceptDownloads: true, ...o });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
    p.on('console', (m) => { if (m.type() === 'warning' && /sans gestionnaire/.test(m.text()) || m.type() === 'error' && /Content Security/.test(m.text())) errs.push(`${nom} : ${m.text()}`); });
    return { ctx, p };
  };
  const pret = (p) => p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 20000 });
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const aller = async (p, o) => { await p.evaluate((x) => { location.hash = x; }, `#/labo/${o}`); await p.waitForSelector(`.lb-onglets a.actif[href="#/labo/${o}"]`); await pause(500); };
  const texte = (p, s = '.lb-page') => p.evaluate((x) => document.querySelector(x)?.innerText || '', s);
  const taper = async (p, code) => { for (const c of code) await p.tap(`[data-action="pin-chiffre"][data-c="${c}"]`); await p.tap('[data-action="pin-ok"]'); };
  const tenir = async (p, ms) => { const b = await (await p.waitForSelector('[data-tenir]')).boundingBox(); await p.mouse.move(b.x + b.width / 2, b.y + b.height / 2); await p.mouse.down(); await pause(ms); await p.mouse.up(); };
  try {
    // ================================================================================ le flux d'événements d'un téléphone avec session
    const T = await ouvrir(TEL, 'téléphone'), q = T.p;
    const rep = [];
    q.on('response', (r) => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/')) rep.push([u.pathname, r.status(), u.search]); });
    await T.ctx.addInitScript((j) => { if (!sessionStorage.getItem('ydz_vu')) { sessionStorage.setItem('ydz_jeton', j); sessionStorage.setItem('ydz_vu', '1'); } }, jeton);
    await q.goto(`${B}/#/accueil`); await pret(q);
    const flux = await attendre(async () => (await dire()).flux > 0);
    await pause(4500);
    await dire({ dire: 'Bonjour du flux' });
    const vuFlux = await attendre(() => q.evaluate(() => document.body.innerText.includes('Bonjour du flux')));
    const ev = rep.filter(([u]) => u === '/api/events'), relus = rep.filter(([u]) => u === '/api/etat').length;
    verifier('A1', flux && vuFlux && ev.length === 1 && ev[0][1] === 200, 'un téléphone déverrouillé ouvre le flux (200, plus jamais 401) et reçoit une notification', ev);
    verifier('A2', relus <= 2 && ev.every((x) => !x[2]), `l'état n'est plus relu en boucle (${relus} lecture(s) en 5 s) ; le jeton n'est jamais dans l'adresse`, ev);

    // le flux par écarts : la page a exactement l'état de la tour
    for (let i = 0; i < 6; i++) { await req('POST', '/api/tableau', { action: 'note', texte: `Mot ${i} ${MECHANT}`, couleur: 'jaune' }, SESSION); await pause(300); }
    const ecarts = async () => { const v = (await req('GET', '/api/etat', undefined, SESSION)).j, p = await q.evaluate(() => import('/js/noyau.js').then((m) => m.S.etat)); const net = (x) => JSON.stringify(trie(x)), trie = (x) => Array.isArray(x) ? x.map(trie) : x && typeof x === 'object' ? Object.fromEntries(Object.keys(x).sort().filter((k) => !['heure', 'reste_s'].includes(k)).map((k) => [k, trie(x[k])])) : x;
      return [...['tableau', 'quotidien', 'musique', 'auth', 'visiteur', 'courses', 'labo', 'ventilo'].filter((k) => net(p[k]) !== net(v[k])).map((k) => [k, net(p[k]).slice(0, 300), net(v[k]).slice(0, 300)]), ...(p.tableau.notes.length === 6 ? [] : ['notes'])]; };
    let differe = null; const memes = await attendre(async () => { differe = await ecarts(); return !differe.length; }, 9000);
    const ouverts = rep.filter(([u]) => u === '/api/events').length;
    verifier('A3', memes && ouverts === 1, 'après six changements reçus par écarts, la page a exactement l\'état de la tour, sans rouvrir le flux', [differe, ouverts]);
    for (const n of (await req('GET', '/api/etat', undefined, SESSION)).j.tableau.notes) await req('POST', '/api/tableau', { action: 'note_faite', id: n.id }, SESSION);

    // ================================================================================ les onglets
    rep.length = 0;
    await aller(q, 'pi');
    verifier('B1', /Pi One/.test(await texte(q)) && /Température/.test(await texte(q)), 'tous les Pi : la tour est là, avec ses mesures', (await texte(q)).slice(0, 200));
    await pause(2500);
    verifier('B2', rep.filter(([u]) => u === '/api/labo').length <= 1, 'la page ne se relit pas en boucle', rep.map((x) => x[0]));
    await q.tap('[data-action="lb-type"]');
    verifier('B3', !!(await attendre(async () => (await dire()).types.wifi_noeud === true)), 'alerte « un Pi décroche » : allumée d\'un geste');
    await aller(q, 'maison');
    await q.tap('[data-action="lb-piece"]'); await q.waitForSelector('.dialogue'); await q.fill('.dialogue [data-champ="nom"]', MECHANT.slice(0, 24)); await q.tap('.dialogue [data-action="lb-ok"]');
    await q.waitForSelector('.lb-piece [data-action="lb-ranger"]'); await pause(300);
    const xss = await q.evaluate(() => [window.__xss, document.querySelectorAll('.lb-page img').length, document.querySelector('.lb-page').innerText.includes('<img src=x')]);
    verifier('B4', xss[0] === undefined && xss[1] === 0 && xss[2], 'nom de pièce et nom d\'appareil hostiles : affichés comme du texte', xss);
    await q.evaluate(() => [...document.querySelectorAll('[data-action="lb-ranger"]')].find((b) => b.dataset.ref.startsWith('mac:')).click());
    await q.waitForSelector('.dialogue .liste-choix .choix'); await q.tap('.dialogue .liste-choix .choix');
    verifier('B5', !!(await attendre(() => q.evaluate(() => [...document.querySelectorAll('.lb-piece:not(.lb-reste) [data-ref]')].some((b) => b.dataset.ref.startsWith('mac:'))))), 'un appareil se range dans une pièce en deux touches');
    // A73-17 : un nom de 40 caractères reste dans sa carte, sur les trois écrans
    const piece = (await req('GET', '/api/pieces', undefined, SESSION)).j.pieces[0].id;
    await req('POST', '/api/pieces', { action: 'ranger', ref: 'mac:02:00:00:aa:bb:02', piece }, SESSION); await req('POST', '/api/pieces', { action: 'piece', nom: 'Chambre d\'amis du fond' }, SESSION);
    const larges = {};
    for (const [w, h] of [[390, 844], [1024, 600], [1280, 800]]) {
      await q.setViewportSize({ width: w, height: h }); await aller(q, 'pi'); await aller(q, 'maison'); await q.waitForFunction(() => document.querySelectorAll('.lb-piece').length >= 3);
      larges[w] = await q.evaluate(() => { const l = [...document.querySelectorAll('.lb-piece')].map((c) => { const b = c.getBoundingClientRect(); return [...c.querySelectorAll('li, li *, header *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && (r.right > b.right + 1 || r.left < b.left - 1 || r.right > innerWidth + 1); }).length; });
        return { dehors: l.reduce((a, b) => a + b, 0), etats: [...document.querySelectorAll('.lb-piece li small')].every((e) => e.getBoundingClientRect().width > 8), nom: document.body.innerText.includes('Enceinte de la') }; });
      if (w === 390) await capture(q, 'tel-maison-noms-longs.png');
    }
    await q.setViewportSize(TEL.viewport);
    verifier('B10', Object.values(larges).every((x) => !x.dehors && x.etats && x.nom), 'un nom de 40 caractères : rien ne sort de sa carte à 390, 1024 et 1280 ; « là » et « absent » restent visibles', larges);
    await aller(q, 'sondes');
    const ajouter = async (o) => { await q.tap('.lb-barre [data-action="lb-cible"]'); await q.waitForSelector('.dialogue'); await q.fill('.dialogue [data-champ="nom"]', o.nom); if (o.port) await q.tap('.dialogue [data-t="tcp"]'); await q.fill('.dialogue [data-champ="adresse"]', o.adresse); if (o.port) await q.fill('.dialogue [data-champ="port"]', String(o.port)); await q.tap('.dialogue [data-action="lb-ok"]'); };
    await ajouter({ nom: 'Mauvaise', adresse: 'file:///etc/passwd' });
    const refuse = await attendre(async () => /commence par http/.test(await texte(q, 'body')) && !!(await q.$('.dialogue')) && (await dire()).cibles.length === 0);
    await q.tap('.dialogue [data-action="fermer"]'); await pause(300);
    await ajouter({ nom: 'NAS', adresse: 'nas.local', port: 445 }); await q.waitForSelector('.lb-sonde');
    verifier('B6', refuse && (await dire()).cibles[0].port === 445, 'une cible : ajoutée depuis le téléphone ; une adresse interdite : refusée, le dialogue reste');
    verifier('B7', !!(await attendre(async () => (await req('GET', '/api/sondes', undefined, SESSION)).j.cibles[0].etat === 'ok', 9000)), 'elle est sondée dans les secondes qui suivent');
    await aller(q, 'securite');
    const b = await texte(q);
    verifier('B8', /\/ 100/.test(b) && /7681/.test(b) && /non vérifié/.test(b), 'bilan : une note, le rappel des ports 80 et 7681, et ce qui n\'est pas vérifié', b.slice(0, 300));
    await q.tap('[data-action="lb-confirmer"][data-id="alimentation"]');
    verifier('B9', !!(await attendre(async () => (await dire()).confirmations?.alimentation === true)), 'double confirmation d\'une action : réglable ici');

    // ================================================================================ le second geste
    await aller(q, 'connexions'); await q.waitForSelector('.lb-journal li');
    const avant = (await dire()).journal.length;
    await q.tap('[data-action="lb-effacer"]'); await tenir(q, 900); await pause(300);
    const apres1 = (await dire()).journal.length, encore = !!(await q.$('[data-tenir]'));
    verifier('C1', apres1 >= avant && encore, 'relâché trop tôt : rien n\'est effacé, la question reste', [avant, apres1]);
    await q.tap('.dialogue [data-action="fermer"]'); await pause(400);
    verifier('C2', (await dire()).journal.length >= avant && !(await q.$('.dialogue')), 'annuler : rien n\'est effacé');
    await q.tap('[data-action="lb-effacer"]'); await tenir(q, 2300);
    verifier('C3', !!(await attendre(async () => { const j = (await dire()).journal; return j.length === 1 && j[0].quoi === 'efface'; })), 'tenu deux secondes : le journal est effacé');
    await pause(500);
    await q.tap('[data-action="lb-effacer"]').catch(() => {}); await q.waitForSelector('[data-tenir]'); await q.focus('[data-tenir]'); await q.keyboard.down('Enter'); await pause(2300); await q.keyboard.up('Enter');
    verifier('C4', !!(await attendre(async () => !(await q.$('[data-tenir]')))), 'au clavier : Entrée tenue deux secondes');
    const nomme = q.evaluate(() => import('/js/noyau.js').then((m) => m.demanderConfirmation({ donnees: { quoi: 'Désinstaller une app et effacer ses données', nom: 'Jellyfin', efface: true, expire_s: 60 } })));
    await q.waitForSelector('.dialogue [data-champ="saisi"]');
    await q.fill('.dialogue [data-champ="saisi"]', 'Jelly'); await pause(150);
    const court = await q.evaluate(() => document.querySelector('.dialogue [data-action="retape"]').disabled);
    await q.fill('.dialogue [data-champ="saisi"]', 'jellyfin'); await pause(150); await capture(q, 'tel-retaper-le-nom.png'); await q.tap('.dialogue [data-action="retape"]');
    verifier('C5', court && (await nomme) === true, 'données d\'une app : son nom à retaper, en entier');

    // ================================================================================ un code d'invité, de bout en bout
    await aller(q, 'invites'); await q.tap('[data-action="lb-inviter"]'); await q.waitForSelector('.dialogue'); await q.fill('.dialogue [data-champ="nom"]', 'Sam');
    for (const d of ['musique', 'minuteur', 'message']) await q.tap(`.dialogue [data-action="lb-droit"][data-id="${d}"]`);
    await q.tap('.dialogue [data-action="lb-ok"]'); await q.waitForSelector('.lb-gros-code');
    const code = (await q.textContent('.lb-gros-code')).replace(/\D/g, '');
    await q.tap('.dialogue .dlg-pied [data-action="fermer"]'); await pause(300);
    verifier('D1', /^\d{8}$/.test(code) && !(await q.evaluate((c) => document.documentElement.outerHTML.replace(/\s/g, '').includes(c), code)), 'le code est montré une fois, puis il n\'est plus dans la page', code.length);
    const G = await ouvrir(TEL, 'invité'), g = G.p, lus = [];
    g.on('request', (r) => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/')) lus.push(u.pathname); });
    await g.goto(`${B}/`); await g.waitForSelector('[data-action="invite-ouvrir"]', { timeout: 20000 }); await pause(400); await capture(g, 'tel-verrou.png');
    await g.tap('[data-action="invite-ouvrir"]'); await g.waitForSelector('[data-action="iv-retour"]'); await pause(500); await capture(g, 'tel-invite-code.png');
    await taper(g, '87651234'); const faux = await attendre(async () => /incorrect/i.test(await texte(g, 'body')));
    lus.length = 0;
    await taper(g, code); await g.waitForSelector('.iv-page'); await pause(400);
    const page = await texte(g, '.iv-page');
    verifier('D2', faux && /Salut Sam/.test(page) && /musique/i.test(page) && /minuteur/i.test(page) && !/rejoindre le jeu/i.test(page), 'l\'invité entre avec son code et ne voit que ce qui est coché', page.slice(0, 300));
    await capture(g, 'tel-invite-page.png');
    await g.fill('.iv-page [data-champ="texte"]', MECHANT); await pause(150); await g.tap('[data-action="iv-envoyer"]');
    await g.tap('[data-action="iv-minutes"][data-n="3"]'); await g.tap('[data-action="iv-lancer"]');
    const fait = await attendre(async () => { const e = await dire(); return e.minuteurs.includes('Invité') && e.message.includes('Invité : ') && e; });
    verifier('D3', !!fait, 'il lance un minuteur et envoie un mot, signé « Invité »', fait);
    await g.waitForSelector('[data-action="iv-arreter"]'); await g.tap('[data-action="iv-arreter"]');
    verifier('D4', !!(await attendre(async () => (await dire()).minuteurs.length === 0)), 'et il arrête son minuteur');
    const dg = await g.evaluate(DEFAUTS, '.iv-page');
    verifier('D5', propre(dg) && lus.every((u) => u.startsWith('/api/invite/')) && !(await g.$('.rail, .scene')), 'sa page tient dans l\'écran, ne lit que /api/invite/ et ne contient rien de l\'interface', [dg, lus]);
    await g.reload(); await g.waitForSelector('.iv-page', { timeout: 10000 });
    await aller(q, 'connexions'); await aller(q, 'invites'); await q.waitForSelector('[data-action="lb-retirer"]'); await q.tap('[data-action="lb-retirer"]'); await q.waitForSelector('.dialogue');
    await q.evaluate(() => [...document.querySelectorAll('.dialogue button')].find((x) => x.textContent.trim() === 'Retirer').click());
    const dehors = await attendre(async () => !(await g.$('.iv-page')) && (await g.$('.verrou-ecran')), 14000);
    verifier('D6', !!dehors && (await dire()).invites === 0, 'recharger la page le garde ; retiré par l\'hôte, sa page se ferme toute seule');
    await G.ctx.close();

    // ================================================================================ emporter et reprendre
    await req('POST', '/api/tableau', { action: 'note', texte: 'Rendre le livre', couleur: 'jaune' }, SESSION);
    await dire({ routine: true });
    await aller(q, 'config');
    const force = []; for (const t of ['court', 'azertyuiopqsdf', 'vélo citron lampe', 'vélo citron lampe orage']) { await q.fill('[data-champ="phrase"]', t); await pause(120); force.push(await texte(q, '.lb-solidite')); }
    verifier('E0', /Encore/.test(force[0]) && /Faible/.test(force[1]) && /Correcte/.test(force[2]) && /Solide/.test(force[3]), 'la phrase : sa solidité est dite pendant qu\'on tape', force);
    await q.fill('[data-champ="phrase"]', PHRASE); await pause(200);
    const [tel] = await Promise.all([q.waitForEvent('download', { timeout: 15000 }), q.tap('[data-action="lb-exporter"]')]);
    const fichier = path.join(tmp, 'config.json'); await tel.saveAs(fichier);
    const brut = fs.readFileSync(fichier, 'utf8');
    verifier('E1', /^configuration-ydz-\d{4}-\d\d-\d\d\.json$/.test(tel.suggestedFilename()) && !brut.includes('livre') && JSON.parse(brut).ydz === 'configuration' && !!(await attendre(async () => (await q.inputValue('[data-champ="phrase"]')) === '')), 'le fichier se télécharge, chiffré ; la phrase s\'efface de la page', brut.slice(0, 200));
    const e0 = await dire(), id = (await req('GET', '/api/tableau', undefined, SESSION)).j;
    await req('POST', '/api/tableau', { action: 'note', texte: 'Une autre', couleur: 'bleu' }, SESSION);
    const lire = async (phrase) => { await q.setInputFiles('[data-fichier="lb-fichier"]', fichier); await q.waitForSelector('.dialogue [data-champ="phrase"]'); await q.fill('.dialogue [data-champ="phrase"]', phrase); await q.tap('.dialogue [data-action="lb-ok"]'); };
    await lire('une autre phrase 99'); const fausse = await attendre(async () => /incorrecte/.test(await texte(q, 'body')));
    await q.tap('.dialogue [data-action="fermer"]'); await pause(300);
    await lire(PHRASE); await q.waitForSelector('.lb-apercu', { timeout: 15000 });
    const coches = await q.evaluate(() => document.querySelectorAll('.lb-apercu [aria-checked="true"]').length);
    await q.tap('.lb-apercu [data-action="lb-voir"][data-id="tableau"]'); await pause(200);
    const ap = await texte(q, '.lb-apercu');
    verifier('E2', fausse && coches === 0 && /Une autre/.test(ap) && (await dire()).notes.length === 2, 'mauvaise phrase : dite ; l\'aperçu montre ce qui part, rien n\'est coché ni changé', [ap.slice(0, 300), coches]);
    await q.tap('.lb-apercu [data-action="lb-choix"][data-id="tableau"]'); await q.tap('.lb-apercu [data-action="lb-choix"][data-id="routines"]'); await q.tap('[data-action="lb-importer"]'); await tenir(q, 2300);
    const imp = await attendre(async () => { const e = await dire(); return e.notes.length === 1 && e; });
    verifier('E3', !!imp && imp.notes[0] === 'Rendre le livre' && imp.routines[0].ecran === false && imp.routines[0].jeton === false, 'import après le second geste ; la routine n\'est plus « lançable sans code »', [e0.routines, imp?.routines, id && '']);
    await q.waitForSelector('[data-action="lb-annuler"]'); await q.tap('[data-action="lb-annuler"]'); await tenir(q, 2300);
    const ann = await attendre(async () => { const e = await dire(); return e.notes.length === 2 && e; });
    verifier('E4', !!ann && ann.routines[0].ecran === true && !!(await attendre(async () => !(await q.$('[data-action="lb-annuler"]')))), 'annuler : tout revient, et le bouton disparaît');

    // ================================================================================ la page d'état et le verrou « jamais »
    await q.evaluate(() => { location.hash = '#/reglages/visiteurs'; }); await q.waitForSelector('[data-action="pe-case"][data-k="actif"]');
    await q.tap('[data-action="pe-case"][data-k="actif"]'); await q.waitForSelector('[data-action="pe-case"][data-k="tour"]'); await q.tap('[data-action="pe-case"][data-k="tour"]'); await pause(300);
    await q.fill('[data-champ="peMessage"]', MECHANT); await q.tap('[data-action="pe-message"]');
    const pe = await attendre(async () => { const x = (await dire()).page; return x.message && x; });
    await pause(400);
    verifier('F1', pe?.actif && pe.tour && !pe.jeu && (await q.evaluate(() => window.__xss === undefined && document.querySelector('.lb-vitrine').innerText.includes('img src=x'))), 'page d\'état : composée case par case, avec son aperçu', pe);
    await q.evaluate(() => { location.hash = '#/reglages/code-pin'; }); await pause(700);
    await q.tap('[data-action="verrou-inactivite"]'); await q.waitForSelector('.dialogue .liste-choix'); const choix = await texte(q, '.dialogue'); await q.tap('.dialogue [data-action="fermer"]'); await pause(300);
    verifier('F2', /Jamais/.test(choix), 'verrouillage automatique : « Jamais » est proposé');

    // ================================================================================ le verrou coupe le flux
    const f0 = (await dire()).flux;
    await dire({ verrouille: true });
    const verrou = await attendre(async () => !!(await q.$('.verrou-ecran')), 15000);
    await dire({ dire: 'Message après verrou' }); await pause(600);
    verifier('F3', f0 === 1 && verrou && (await dire()).flux === 0 && !(await texte(q, 'body')).includes('après verrou'), 'session finie côté tour : le téléphone se verrouille et ne reçoit plus rien', [f0, !!verrou]);
    await capture(q, 'tel-reverrouille.png');
    await taper(q, PIN);
    const rouvert = await attendre(async () => !(await q.$('.verrou-ecran')) && (await dire()).flux === 1);
    await q.evaluate(() => import('/js/verrou.js').then((m) => m.verrouiller('fond')));
    const ferme = await attendre(async () => !!(await q.$('.verrou-ecran')) && (await dire()).flux === 0);
    await q.reload(); await pause(1500);
    verifier('F4', !!rouvert && !!ferme && !!(await q.$('.verrou-ecran')) && (await req('GET', '/api/connexions', undefined, SESSION)).s === 401, 'le code rouvre la page et son flux ; reverrouillée, la recharger ne la rouvre pas', [!!rouvert, !!ferme]);
    // A73-16 : cachée trop longtemps PUIS rechargée (ce que fait un téléphone qui a jeté la page)
    await taper(q, PIN); await attendre(async () => !(await q.$('.verrou-ecran')));
    const ouverte = () => q.evaluate(() => sessionStorage.getItem('ydz_jeton'));
    const cacher = (min) => q.evaluate((m) => sessionStorage.setItem('ydz_cachee', String(Date.now() - m * 60000)), min);
    await q.addInitScript(() => { const v = sessionStorage.getItem('ydz_essai_cachee'); if (v) { sessionStorage.setItem('ydz_cachee', v); sessionStorage.removeItem('ydz_essai_cachee'); } });      // (le pagehide du rechargement écrirait l'heure de maintenant)
    const recharger = async (min) => { await q.evaluate((m) => sessionStorage.setItem('ydz_essai_cachee', String(Date.now() - m * 60000)), min); await q.reload(); await pause(1800); return !!(await q.$('.verrou-ecran')); };
    const j1 = await ouverte(), r1 = await recharger(1), r6 = await recharger(6);
    const morte = (await req('GET', '/api/etat', undefined, { Authorization: `Bearer ${j1}`, ...J })).s;
    verifier('F5', !!j1 && !r1 && r6 && morte === 401, 'cachée 1 minute puis rechargée : ouverte ; 6 minutes : verrouillée avant tout affichage, et la session est fermée sur la tour', [!!j1, r1, r6, morte]);
    await taper(q, PIN); await attendre(async () => !(await q.$('.verrou-ecran')));
    await cacher(6); await q.evaluate(() => document.dispatchEvent(new Event('visibilitychange'))); await pause(800);
    verifier('F6', !!(await q.$('.verrou-ecran')), 'de retour sur la page après 6 minutes : verrouillée');
    // une page à l'écran qui ne demande rien dit qu'elle est là
    await taper(q, PIN); await attendre(async () => !(await q.$('.verrou-ecran')));
    await req('POST', '/api/auth/verrou', { fond_min: 1 }); await q.reload(); await pret(q); await pause(1500);
    rep.length = 0; await pause(33000);
    const signes = rep.filter(([u]) => u === '/api/auth').length;
    verifier('F7', signes >= 1 && signes <= 2 && !(await q.$('.verrou-ecran')) && (await dire()).flux === 1, `page à l'écran sans un geste : ${signes} signe(s) de vie en 33 s, elle reste ouverte`, [signes, rep.map((x) => x[0])]);
    // la session finit et c'est une LECTURE ordinaire qui l'apprend : l'écran de verrouillage, jamais un dialogue « Code PIN » posé sur les données
    const barre = () => q.evaluate(() => document.documentElement.classList.contains('verrouille') && !!document.querySelector('.verrou-ecran') && !document.querySelector('.dialogue'));
    await q.evaluate(() => { window.__lire = () => import('/js/api.js').then((m) => m.lire('/api/apps')).then(() => 'lu', (e) => e.code); });
    await dire({ verrouille: true }); const code8 = await q.evaluate(() => window.__lire()); await pause(150);
    verifier('F8', code8 === 'annule' && await barre(), 'session finie, apprise par une lecture : écran de verrouillage tout de suite, aucun dialogue par-dessus les données', [code8]);
    await q.evaluate(() => { const o = new MutationObserver(async () => { if (document.documentElement.classList.contains('verrouille')) return; o.disconnect(); window.__ouvrait = !!document.querySelector('.verrou-ecran');
      await fetch('/api/auth/deconnexion', { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${sessionStorage.getItem('ydz_jeton')}` }, body: '{}' }); await window.__lire(); window.__fait = true; }); o.observe(document.documentElement, { attributes: true }); });
    await taper(q, PIN); await attendre(() => q.evaluate(() => window.__fait)); await pause(900);
    const ouvrait = await q.evaluate(() => window.__ouvrait === true && window.__fait === true);
    verifier('F9', ouvrait && await barre(), 'session finie pendant l\'animation d\'ouverture : verrouillée, et elle le reste', [ouvrait]);
    await T.ctx.close();

    // ================================================================================ l'écran de la tour, sans code
    const E = await ouvrir({ viewport: { width: 1024, height: 600 }, hasTouch: true }, 'écran'), p = E.p, luesE = [];
    p.on('response', (r) => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/')) luesE.push([u.pathname, r.status()]); });
    const billet = (await req('POST', '/api/ecran/billet', {})).j.billet;
    await p.goto(`${B}/?billet=${billet}`); await pret(p); await pause(1500);
    await p.evaluate(() => { location.hash = '#/labo/pi'; }); await p.waitForSelector('.lb-pi');
    for (const o of ['securite', 'connexions', 'invites']) { await aller(p, o); }
    const sousCode = /code est demandé/.test(await texte(p));
    verifier('G1', sousCode && !luesE.some(([u, c]) => /bilan|connexions|codes-invites/.test(u) || c === 401), 'écran sans code : bilan, connexions et invités attendent le code, sans rien demander tout seuls', luesE.filter(([, c]) => c !== 200));
    // A73-11, A73-20 : ni adresse de cible, ni lien secret
    await req('POST', '/api/sondes', { action: 'cible', nom: 'Webhook', type: 'http', adresse: 'https://nas.local:5001/JETONSECRET' }, { Authorization: `Bearer ${(await req('POST', '/api/auth/connexion', { pin: PIN }, J)).j.jeton}`, ...J });
    await aller(p, 'pi'); await aller(p, 'sondes'); await attendre(async () => /Webhook/.test(await texte(p)));
    const cachee = await texte(p); await p.mouse.click(500, 300); await pause(700); await capture(p, 'ecran-1024-sondes.png');
    await p.evaluate(() => { location.hash = '#/reglages/visiteurs'; }); await attendre(async () => /Voir avec le code/.test(await texte(p, '.scene')));
    verifier('G5', /Webhook/.test(cachee) && /adresse cachée/.test(cachee) && !/JETONSECRET|nas\.local/.test(await p.content()) && /Voir avec le code/.test(await texte(p, '.scene')) && !(await p.$('[data-action="pe-case"]')), 'écran sans code : le nom et l\'état des cibles, pas leur adresse ; ni lien secret, ni composition de la page d\'état', cachee.slice(0, 200));
    verifier('G2', luesE.some(([u, c]) => u === '/api/events' && c === 200), 'l\'écran garde son flux d\'événements');
    await dire({ verrouille: true });
    await req('POST', '/api/horloge', { action: 'minuteur', duree_s: 1, nom: 'Pâtes' });
    await p.waitForSelector('.sonnerie', { timeout: 12000 });
    await p.evaluate(() => [...document.querySelectorAll('.sonnerie button')].find((x) => /Arrêter/.test(x.textContent)).click());
    verifier('G3', !!(await attendre(async () => (await dire()).sonnerie === null)) && !(await p.$('.verrou-ecran')), 'toutes les sessions verrouillées : l\'écran vit, et « Arrêter » marche sans code');
    await req('POST', '/api/confirmations', { id: 'alimentation', actif: true });
    const x428 = await req('POST', '/api/tour/redemarrer', {});
    verifier('G4', x428.s === 428, 'éteindre depuis l\'écran, réglage allumé : la tour demande le second geste', x428.s);
    await E.ctx.close();

    // ================================================================================ en démonstration : rien ne déborde
    const PAGES = ['pi', 'maison', 'sondes', 'securite', 'connexions', 'invites', 'config'];
    const mauvais = {};
    for (const [nom, w, h, plus] of [['téléphone', 390, 844, ''], ['petit téléphone', 360, 640, ''], ['pc', 1440, 900, ''], ['écran', 1024, 600, '&ecran_tour=1'], ['écran', 1280, 800, '&ecran_tour=1'], ['écran', 1920, 1080, '&ecran_tour=1']]) {
      const X = await ouvrir(w < 500 ? { ...TEL, viewport: { width: w, height: h } } : { viewport: { width: w, height: h }, hasTouch: !!plus }, `démo ${w}`), x = X.p;
      await x.goto(`${B}/?demo=1${plus}#/labo/pi`); await pret(x);
      for (const o of PAGES) { await aller(x, o); await pause(250); const d = await x.evaluate(DEFAUTS, '.lb-page'); if (!propre(d)) mauvais[`${nom} ${w} ${o}`] = d;
        const centre = await x.evaluate(() => { const a = document.querySelector('.lb-onglets .actif').getBoundingClientRect(); return a.left >= -1 && a.right <= innerWidth + 1; }); if (!centre) mauvais[`onglet ${w} ${o}`] = 'hors de la barre'; }
      await X.ctx.close();
    }
    verifier('H1', !Object.keys(mauvais).length, 'les sept onglets, de 360 px à 1920 × 1080 : rien ne déborde, n\'est coupé ni ne se chevauche ; boutons de 44 px ; l\'onglet choisi est visible', mauvais);
    // la page d'état des visiteurs, servie telle quelle
    const vis = http.createServer((a, r) => { const f = path.join(SRC, 'ui-visiteur', path.basename(new URL(a.url, 'http://x').pathname)); fs.readFile(f, (er, d) => { r.writeHead(er ? 404 : 200, { 'Content-Type': f.endsWith('.js') ? 'text/javascript' : f.endsWith('.css') ? 'text/css' : 'text/html', 'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; font-src 'self'" }); r.end(d || ''); }); });
    await new Promise((r) => vis.listen(0, '127.0.0.1', r));
    const V = await ouvrir(TEL, 'visiteur');
    await V.p.goto(`http://127.0.0.1:${vis.address().port}/etat.html?demo=1`); await V.p.waitForFunction(() => /Tout va bien/.test(document.body.innerText)); await pause(300);
    const dv = await V.p.evaluate(DEFAUTS, 'body');
    await capture(V.p, 'tel-visiteurs-page-etat.png');
    verifier('H2', dv.vus > 0 && !dv.large && !dv.hors.length && /mc\.exemple\.fr/.test(await texte(V.p, 'body')), 'page d\'état des visiteurs : lisible à 390 px, sans script extérieur', dv);
    await V.ctx.close(); vis.close();
    verifier('H3', !errs.length, 'aucune erreur de script, de CSP ni action sans gestionnaire', errs);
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

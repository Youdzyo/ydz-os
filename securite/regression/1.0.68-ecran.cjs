// Régression 1.0.68 — écran vivant, au navigateur.
//
//   node securite/regression/1.0.68-ecran.cjs [dossier des captures]
//
// Hub simulé EN MÉMOIRE sur un port libre (comme 1.0.63-quotidien.cjs), jamais ydzd --sim ; nuit et rapport du matin coupés,
// assistant marqué « fait ». L'écran de la tour passe par le vrai chemin du kiosque (billet, cookie) ; le téléphone, par une
// session PIN sur l'adresse du réseau (en-tête de relais absent, jeton de session). Vérifie :
//   message (texte hostile, toucher), télécommande téléphone -> écran en moins de 2 s, carrousel (avance, pause au toucher,
//   s'efface), veilleuse, tableau, favoris, trois économiseurs (toucher avalé, pause en veille, mouvement réduit), carte Wi-Fi,
//   mode Invités, ordre des calques, écran tactile (vitrine), 390 px, aucune erreur de page.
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
            n.hub.horloge.tick(); n.hub.quotidien.tick(); n.hub.ecran_vivant.tick(); n.hub.invites.tick()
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
    if "critmsg" in o: n.hub.ecran_vivant.critique = o["critmsg"]
    if "carrousel_s" in o:                      # essai seulement : une durée plus courte que les 30 s permises
        from ydz import ecran_vivant as EV
        EV.CARROUSEL_S = (1, 600)
    if "debit" in o: n.hub.ecran_vivant.debit.vus.clear()      # l'essai va plus vite qu'une personne
    n.hub.publier()
    print("{}", flush=True)
srv.shutdown()
`;

async function capture(p, nom) { if (!CAPTURES) return; fs.mkdirSync(CAPTURES, { recursive: true }); await p.screenshot({ path: path.join(CAPTURES, nom) }); }
const attendre = async (f, ms = 6000, pas = 60) => { const t = Date.now(); for (;;) { let r = null; try { r = await f(); } catch { r = null; } if (r) return { r, ms: Date.now() - t }; if (Date.now() - t > ms) return { r: null, ms: Date.now() - t }; await pause(pas); } };

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-ecran68-'));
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
  const jeton = async () => (await req('POST', '/api/auth/connexion', { pin: PIN }, { 'Content-Type': 'application/json' })).j.jeton;
  const J = { 'Content-Type': 'application/json', Authorization: `Bearer ${await jeton()}` };
  const vivre = async (c, h = J) => { const x = await req('POST', '/api/ecran-vivant', c, h); if (x.s === 429) echecs.push('débit'); return x; };
  const billet = async () => (await req('POST', '/api/ecran/billet', {})).j.billet;
  const nav = await chromium.launch();
  const errs = [];
  const ouvrir = async (o, nom) => {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 2, ...o });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
    return { ctx, p };
  };
  const pret = (p) => p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
  const ecran = async (affichage = true, o = {}) => { const x = await ouvrir(o, affichage ? 'écran' : 'tactile'); await x.p.goto(`${B}/?billet=${await billet()}${affichage ? '&affichage=1' : ''}`); await pret(x.p); await pause(700); return x; };
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
  try {
    const E = await ecran();
    const p = E.p;
    // le téléphone : session PIN (le jeton de l'onglet), sans confiance locale
    const T = await ouvrir(TEL, 'téléphone');
    await T.ctx.addInitScript((j) => sessionStorage.setItem('ydz_jeton', j), J.Authorization.slice(7));
    await T.p.goto(`${B}/#/ecran`);
    await pret(T.p);
    await T.p.waitForSelector('.ev-tele', { timeout: 8000 });
    await pause(500);

    // =================================================================================== message
    await T.p.fill('[data-champ="evTexte"]', `${XSS} À table !`);
    await pause(200);
    await T.p.tap('[data-action="ec-envoyer"]');
    let r = await attendre(() => p.evaluate(() => document.querySelector('.ev-message .ev-texte')?.textContent));
    let x = await p.evaluate(() => ({ img: document.querySelectorAll('.ev-message img').length, xss: window.__xss, plein: document.querySelector('.ev-message').getBoundingClientRect().height === innerHeight, sur: document.elementFromPoint(640, 300).closest('.ev-message') !== null }));
    const tel = await T.p.evaluate(() => ({ calque: document.querySelectorAll('.ev-message').length, liste: document.querySelector('.ev-file')?.innerText }));
    verifier('E1', /À table !$/.test(r.r || '') && r.ms < 2000 && !x.img && !x.xss && x.plein && x.sur && !tel.calque && /À l'écran/.test(tel.liste), 'message envoyé du téléphone : en grand sur l\'écran en moins de 2 s, texte hostile échappé ; pas de calque sur le téléphone', { t: r.r, ms: r.ms, ...x });
    await p.mouse.click(640, 300);
    r = await attendre(() => p.evaluate(() => !document.querySelector('.ev-message')), 1500);
    const plus = await attendre(async () => (await req('GET', '/api/ecran-vivant')).j.message === null, 1500);
    verifier('E2', r.r && plus.r, 'un toucher le ferme, sur l\'écran et dans la tour', r.ms);

    // =================================================================================== télécommande
    const pages = {};
    for (const [cle, sel] of [['agenda', '.ev-agenda'], ['musique', '.ev-musique'], ['scene', '.bureaux'], ['accueil', '.noeuds']]) {
      await T.p.tap(`[data-action="ec-page"][data-p="${cle}"]`);
      r = await attendre(() => p.evaluate((q) => Boolean(document.querySelector(`.scene ${q}`)), sel), 4000);
      pages[cle] = r.r ? r.ms : -1;
    }
    verifier('E3', Object.values(pages).every((v) => v >= 0 && v < 2000), 'télécommande : agenda, musique, Bureaux, accueil, chacun en moins de 2 s', pages);
    await T.p.tap('[data-action="ec-cmd"][data-c="auto"]');
    await pause(500);
    const avant = await p.evaluate(() => document.querySelector('.scene > section')?.dataset.cle);
    await T.p.tap('[data-action="ec-cmd"][data-c="suivante"]');
    r = await attendre(() => p.evaluate((a) => document.querySelector('.scene > section')?.dataset.cle !== a, avant), 3000);
    verifier('E4', r.r && r.ms < 2000, 'page suivante', { avant, ms: r.ms });
    await T.p.tap('[data-action="ec-cmd"][data-c="veille"]');
    r = await attendre(() => p.evaluate(() => document.documentElement.classList.contains('en-veille') && Boolean(document.querySelector('.voile-veille'))), 4000);
    const m1 = r.ms;
    await pause(1500);
    await T.p.tap('[data-action="ec-cmd"][data-c="allumer"]');
    const r2 = await attendre(() => p.evaluate(() => !document.documentElement.classList.contains('en-veille')), 4000);
    verifier('E5', r.r && r2.r && m1 < 2000 && r2.ms < 2000, 'mise en veille puis réveil par la télécommande, chacun en moins de 2 s', [m1, r2.ms]);
    const large = await T.p.evaluate(() => ({ l: document.documentElement.scrollWidth, d: [...document.querySelectorAll('.scene *')].filter((e) => e.getBoundingClientRect().right > 391 && e.offsetParent).length,
      petits: [...document.querySelectorAll('.ev-bloc button')].filter((e) => !e.classList.contains('inter') && (e.offsetHeight < 44 || e.offsetWidth < 44)).map((e) => e.textContent.trim().slice(0, 20)) }));
    verifier('E6', large.l <= 390 && !large.d && !large.petits.length, 'page « Écran » à 390 px : rien ne déborde, cibles de 44 px au moins', large);

    // =================================================================================== carrousel
    await vivre({ action: 'tele', commande: 'auto' });
    await dire({ carrousel_s: 1 });
    await vivre({ action: 'regler', carrousel: { actif: true, pages: ['accueil', 'agenda', 'scene'], duree_s: 30 } });
    const cle = () => p.evaluate(() => document.querySelector('.scene > section')?.dataset.cle);
    // 30 s par page : on avance l'horloge du navigateur au lieu d'attendre
    const saut = (ms) => p.evaluate((n) => { const d = Date.now; const base = (window.__saut ||= { o: d.bind(Date), v: 0 }); base.v += n; Date.now = () => base.o() + base.v; }, ms);
    await saut(130000);                                  // le toucher d'avant est loin
    await pause(700);
    const c0 = await cle();
    await saut(31000);
    r = await attendre(async () => (await cle()) !== c0, 3000);
    const c1 = await cle();
    await p.mouse.click(5, 5);
    await saut(100000);
    await pause(900);
    const c2 = await cle();
    await saut(25000); await pause(400); await saut(31000);
    const rep = await attendre(async () => (await cle()) !== c1, 3000);
    verifier('E7', r.r && c1 === c2 && rep.r, 'carrousel : avance, un toucher le met en pause 2 minutes, puis il reprend', [c0, c1, c2, await cle()]);
    await saut(130000); await pause(500);
    const c3 = await cle();
    await dire({ crit: true });
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.alerte-ecran'))), 4000);
    await saut(62000); await pause(700); await saut(62000); await pause(700);
    const pendant = await p.evaluate(() => ({ a: Boolean(document.querySelector('.alerte-ecran')), dessus: document.elementFromPoint(640, 330)?.closest('.alerte-ecran') !== null }));
    await dire({ crit: false });
    await attendre(() => p.evaluate(() => !document.querySelector('.alerte-ecran')), 4000);
    const c4 = await cle();
    verifier('E8', pendant.a && pendant.dessus && c3 === c4, 'une alerte critique passe devant : le carrousel attend', { pendant, c3, c4 });
    await vivre({ action: 'regler', carrousel: { actif: false } });

    // =================================================================================== veilleuse
    await vivre({ action: 'veilleuse', teinte: 'corail', intensite: 'forte', minutes: 15 });
    r = await attendre(() => p.evaluate(() => { const v = document.querySelector('.ev-veilleuse'); return v && { c: v.className, i: v.querySelectorAll('i').length, n: v.getAnimations({ subtree: true }).filter((a) => a.effect.getTiming().iterations === Infinity).length }; }), 3000);
    await p.mouse.click(640, 300);
    const off = await attendre(() => p.evaluate(() => !document.querySelector('.ev-veilleuse')), 1500);
    verifier('E9', r.r && /t-corail i-forte/.test(r.r.c) && r.r.n === 0 && r.r.i === 1 && off.r && (await req('GET', '/api/ecran-vivant')).j.veilleuse === null, 'veilleuse : teinte, un seul calque, aucune animation en continu, un toucher l\'éteint', r.r);

    // =================================================================================== tableau et favoris
    const iso = (n) => { const d = new Date(Date.now() + n * 864e5); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
    await T.p.goto(`${B}/#/accueil`);
    await T.p.waitForSelector('.bande-tableau', { timeout: 6000 });
    await T.p.tap('.bande-tableau [data-action="tb-ouvrir"]');
    await T.p.waitForSelector('.dlg-tableau [data-champ="tbTexte"]');
    await T.p.fill('[data-champ="tbTexte"]', `Racheter du café ${XSS}`);
    await T.p.tap('.tb-couleur.vert');
    await T.p.tap('[data-action="tb-enregistrer"]');
    await req('POST', '/api/tableau', { action: 'compte', nom: 'Vacances', date: iso(12), icone: 'vacances' }, J);
    await req('POST', '/api/tableau', { action: 'compte', nom: XSS.slice(0, 38), date: iso(0) }, J);
    await vivre({ action: 'tele', commande: 'page', page: 'accueil' });
    r = await attendre(() => p.evaluate(() => { const n = document.querySelector('.tableau-ecran .tb-note'); const c = [...document.querySelectorAll('.tableau-ecran .tb-compte')].map((e) => e.innerText.replace(/\s+/g, ' ')); return n && c.length === 2 && { n: n.innerText, vert: n.classList.contains('vert'), c, img: document.querySelectorAll('.tableau-ecran img').length, xss: window.__xss, j: document.querySelectorAll('.tb-compte.jour-j').length, deb: document.querySelector('.scene').scrollHeight - innerHeight }; }), 5000);
    verifier('E10', r.r && /Racheter du café/.test(r.r.n) && r.r.vert && r.r.c.some((t) => /Vacances J-12/.test(t)) && r.r.j === 1 && !r.r.img && !r.r.xss && r.r.deb <= 0, 'post-it et comptes à rebours sur l\'écran : J-12, jour J, textes échappés, rien ne déborde à 1280×720', r.r);
    await p.click('.tableau-ecran .tb-fait');
    r = await attendre(async () => (await req('GET', '/api/tableau')).j.notes.length === 0, 2500);
    await p.click('.tableau-ecran .tb-favori:first-child');
    const h = await attendre(async () => (await req('GET', '/api/horloge')).j.minuteurs.find((m) => m.nom === 'Pâtes' && m.duree_s === 600), 2500);
    await req('POST', '/api/horloge', { action: 'minuteur', duree_s: 500 }); await req('POST', '/api/horloge', { action: 'minuteur', duree_s: 500 });
    const plein = await attendre(() => p.evaluate(() => [...document.querySelectorAll('.tb-favori')].every((b) => b.disabled)), 4000);
    verifier('E11', r.r && h.r && plein.r, '« Fait » retire la note ; un favori lance son minuteur ; à trois, les favoris attendent', [r.ms, h.ms, plein.ms]);
    for (const m of (await req('GET', '/api/horloge')).j.minuteurs) await req('POST', '/api/horloge', { action: 'minuteur_annuler', id: m.id });

    // =================================================================================== économiseurs
    const ecos = {};
    for (const [type, max] of [['volets', 1], ['etoiles', 6], ['aquarium', 11]]) {
      await vivre({ action: 'regler', economiseur: { type, minutes: 1 } });
      await pause(400);
      await saut(61000);
      r = await attendre(() => p.evaluate((t) => { const e = document.querySelector(`.eco-${t}`); if (!e) return null; const a = e.getAnimations({ subtree: true }).filter((q) => q.effect.getTiming().iterations === Infinity); return { n: a.length, props: [...new Set(a.flatMap((q) => q.effect.getKeyframes().flatMap((k) => Object.keys(k))))].filter((k) => !['offset', 'easing', 'composite', 'computedOffset'].includes(k)), canvas: e.querySelectorAll('canvas').length }; }, type), 4000);
      ecos[type] = r.r;
      if (type === 'aquarium') {                       // un toucher ferme, sans rien déclencher dessous (un favori est dessous)
        const b = await p.evaluate(() => { const q = document.querySelector('.tb-favori').getBoundingClientRect(); return [q.x + 30, q.y + 20]; });
        await p.mouse.click(...b);
        await pause(500);
        ecos.ferme = await p.evaluate(() => !document.querySelector('.ev-eco'));
        ecos.minuteurs = (await req('GET', '/api/horloge')).j.minuteurs.length;
      } else await p.mouse.click(640, 400);
      await pause(800);
    }
    verifier('E12', ['volets', 'etoiles', 'aquarium'].every((t) => ecos[t] && ecos[t].props.every((q) => ['transform', 'opacity'].includes(q)) && !ecos[t].canvas) && ecos.volets.n === 1 && ecos.etoiles.n === 6 && ecos.aquarium.n === 11,
      'trois économiseurs : transform et opacity seulement, aucun canvas, 1, 6 et 11 éléments animés', ecos);
    verifier('E13', ecos.ferme && ecos.minuteurs === 0, 'un toucher ferme l\'économiseur sans lancer le minuteur qui est dessous');
    await saut(61000);
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.ev-eco'))), 3000);
    const figees = await p.evaluate(() => { document.documentElement.classList.add('en-veille'); const a = document.querySelector('.ev-eco').getAnimations({ subtree: true }).every((q) => q.playState === 'paused'); document.documentElement.classList.remove('en-veille'); return a; });
    await vivre({ action: 'message', texte: 'Devant' });
    r = await attendre(() => p.evaluate(() => Boolean(document.querySelector('.ev-message')) && !document.querySelector('.ev-eco')), 3000);
    await p.mouse.click(640, 300);
    await vivre({ action: 'tele', commande: 'veille' });
    await attendre(() => p.evaluate(() => document.documentElement.classList.contains('en-veille')), 3000);
    await pause(1200);
    const enVeille = await p.evaluate(() => document.querySelectorAll('.ev-eco').length);
    await vivre({ action: 'tele', commande: 'allumer' });
    await attendre(() => p.evaluate(() => !document.documentElement.classList.contains('en-veille')), 3000);
    verifier('E14', figees && r.r && enVeille === 0, 'économiseur en pause en veille, puis retiré ; il s\'efface devant un message', { figees, enVeille });
    const D = await ouvrir({ reducedMotion: 'reduce' }, 'mouvement réduit');
    const immobiles = {};
    for (const q of ['eco=volets', 'eco=etoiles', 'eco=aquarium', 'veilleuse=rose', 'message=1']) {
      await D.p.goto(`${B}/?demo=1&affichage=1&mode=normal&rotation=0&${q}`); await pret(D.p);
      const v = await attendre(() => D.p.evaluate(() => { const e = document.querySelector('.ev-calque'); return e && { n: e.getAnimations({ subtree: true }).length }; }), 4000);
      immobiles[q] = v.r ? v.r.n : -1;
    }
    await D.ctx.close();
    verifier('E15', Object.values(immobiles).every((v) => v === 0), 'mouvement réduit : tout est là, rien ne bouge', immobiles);
    await vivre({ action: 'regler', economiseur: { type: 'aucun' } });

    // =================================================================================== carte Wi-Fi
    await req('POST', '/api/wifi-invite', { ssid: 'Maison-Invités', securite: 'WPA', mdp: 'bienvenue2027' }, J);
    await req('POST', '/api/wifi-invite', { action: 'montrer' }, J);
    r = await attendre(() => p.evaluate(() => document.querySelector('.ev-wifi')?.innerText), 4000);
    const sansMdp = r.r && !/bienvenue2027/.test(await p.evaluate(() => document.documentElement.outerHTML));
    await p.mouse.click(1100, 650);
    const parti = await attendre(() => p.evaluate(() => !document.querySelector('.ev-wifi')), 1500);
    await pause(400);
    const ferme = (await req('GET', '/api/wifi-invite/qr')).s;
    await req('POST', '/api/wifi-invite', { action: 'montrer', clair: true }, J);
    const clair = await attendre(() => p.evaluate(() => document.querySelector('.ev-mdp code')?.textContent), 5000);
    verifier('E16', /Maison-Invités/.test(r.r || '') && sansMdp && parti.r && ferme === 404 && clair.r === 'bienvenue2027', 'carte Wi-Fi : QR et réseau, le mot de passe seulement si coché ; un toucher la ferme', { ferme, c: clair.r });
    await req('POST', '/api/wifi-invite', { action: 'cacher' }, J);

    // =================================================================================== ordre des calques
    await req('POST', '/api/horloge', { action: 'minuteur', duree_s: 1, nom: 'Pâtes' });
    await vivre({ action: 'veilleuse' }); await vivre({ action: 'message', texte: 'Dessous', minutes: 5 });
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.sonnerie') && document.querySelector('.ev-message') && document.querySelector('.ev-veilleuse'))), 6000);
    const haut = () => p.evaluate(() => { const e = document.elementFromPoint(640, 420); return ['sonnerie', 'alerte-ecran', 'ev-message', 'ev-veilleuse', 'ev-eco', 'scene'].find((c) => e?.closest(`.${c}`)); });
    const ordre = [await haut()];
    await dire({ crit: true });
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.ev-critique'))), 4000);
    ordre.push(await haut(), await p.evaluate(() => { const b = document.querySelector('.ev-critique').getBoundingClientRect(), z = (s) => Number(getComputedStyle(document.querySelector(s)).zIndex); return b.top === 0 && b.height > 30 && z('.ev-critique') > z('.sonnerie') && /surchauffe/.test(document.querySelector('.ev-critique').innerText); }));
    await p.click('.sonnerie-arreter');
    await attendre(() => p.evaluate(() => !document.querySelector('.sonnerie')), 3000);
    ordre.push(await haut());
    await dire({ crit: false });
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.ev-message'))), 4000);
    ordre.push(await haut());
    await p.mouse.click(640, 420);
    await attendre(() => p.evaluate(() => !document.querySelector('.ev-message')), 2000);
    await pause(200);
    ordre.push(await haut());
    const z = await p.evaluate(() => { const d = document.createElement('ul'); d.className = 'rappels-ecran'; document.body.append(d); const g = (s) => Number(getComputedStyle(document.querySelector(s)).zIndex); const v = [g('.ev-veilleuse'), g('.rappels-ecran')]; d.remove(); return v; });
    await dire({ debit: 0 });
    // A68-02 : une vraie carte de rappel, seule puis pendant une alerte critique
    await vivre({ action: 'veilleuse_arreter' });
    const dansUnMoment = async () => { const h0 = (await req('GET', '/api/horloge')).j.heure; return new Date((h0 + 60) * 1000).toTimeString().slice(0, 5); };
    await req('POST', '/api/quotidien', { action: 'regler', nom: 'Médicament', heure: await dansUnMoment(), icone: 'plante', frequence: 'jour', annonce: 'visuel' }, J);
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.rappels-ecran .rappel-carte'))), 70000, 300);
    await pause(700);
    const surFait = () => p.evaluate(() => { const b = document.querySelector('.rappels-ecran .rc-fait'); if (!b) return 'absent'; const q = b.getBoundingClientRect(); const e = document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2); return b.contains(e) ? 'touchable' : 'couvert'; });
    const rappel = [await surFait()];
    await dire({ crit: true });
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.alerte-ecran'))), 4000);
    await pause(400);
    rappel.push(await surFait(), await haut());
    await capture(p, 'ecran-alerte-rappel.png');
    await p.click('.rappels-ecran .rc-fait');
    rappel.push((await attendre(async () => (await req('GET', '/api/quotidien')).j.cartes.length === 0, 3000)).r);
    await dire({ crit: false });
    await attendre(() => p.evaluate(() => !document.querySelector('.alerte-ecran')), 4000);
    verifier('A02', JSON.stringify(rappel) === JSON.stringify(['touchable', 'touchable', 'alerte-ecran', true]), 'carte de rappel pendant une alerte critique : visible, « Fait » touchable et suivi d\'effet', rappel);
    // A68-07 : la carte Wi-Fi passe devant un message, qui revient ensuite ; la réponse le dit
    await vivre({ action: 'message', texte: 'Reste affiché', minutes: null });
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.ev-message'))), 4000);
    const mo = (await req('POST', '/api/wifi-invite', { action: 'montrer' }, J)).j;
    const w1 = await attendre(() => p.evaluate(() => document.elementFromPoint(640, 300)?.closest('.ev-wifi') !== null && Boolean(document.querySelector('.ev-wifi'))), 4000);
    await p.mouse.click(1100, 650);
    const w2 = await attendre(() => p.evaluate(() => Boolean(document.querySelector('.ev-message')) && !document.querySelector('.ev-wifi')), 3000);
    await p.mouse.click(640, 300);
    verifier('A07', mo.affichee === true && w1.r && w2.r, 'carte Wi-Fi demandée pendant un message : affichée devant, le message revient après', [mo.affichee, w1.ms, w2.ms]);
    // A68-01 : veille de la télécommande : un message de Justin rallume ; un toucher aussi
    await vivre({ action: 'tele', commande: 'veille' });
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.voile-veille'))), 3000);
    await pause(500);
    await vivre({ action: 'message', texte: 'Debout' });
    const v1 = await attendre(() => p.evaluate(() => /Debout/.test(document.querySelector('.ev-message')?.textContent || '') && !document.querySelector('.voile-veille')), 4000);
    await p.mouse.click(640, 300); await pause(600);
    await vivre({ action: 'tele', commande: 'veille' });
    await attendre(() => p.evaluate(() => Boolean(document.querySelector('.voile-veille'))), 3000);
    await pause(700);
    await p.mouse.click(640, 300);
    const v2 = await attendre(() => p.evaluate(() => !document.querySelector('.voile-veille')), 3000);
    await pause(1500);
    verifier('A01', v1.r && v2.r && !(await req('GET', '/api/ecran-vivant')).j.ecran.en_veille, 'écran en veille par la télécommande : calque noir, qu\'un message ou un toucher enlève', [v1.ms, v2.ms]);
    verifier('E17', JSON.stringify(ordre) === JSON.stringify(['sonnerie', 'sonnerie', true, 'alerte-ecran', 'ev-message', 'ev-veilleuse']) && z[1] > z[0] && z[1] < 78,
      'ordre : alerte critique (bande au-dessus, « Arrêter » reste touchable) > sonnerie > message > rappel > veilleuse', { ordre, z });
    await vivre({ action: 'veilleuse_arreter' });

    // =================================================================================== mode Invités
    await req('POST', '/api/tableau', { action: 'note', texte: 'Secret-post-it' }, J);
    await req('POST', '/api/rappels', { action: 'ajouter', texte: 'Secret-rappel' }, J);
    await vivre({ action: 'tele', commande: 'page', page: 'accueil' });
    await attendre(() => p.evaluate(() => /Secret-post-it/.test(document.body.innerText)), 4000);
    await req('POST', '/api/invites', { duree: '2h' }, J);
    r = await attendre(() => p.evaluate(() => { const i = document.querySelector('.ev-invites'); return i && { t: document.documentElement.innerHTML, past: document.querySelector('.ev-pastille')?.innerText, b: [...document.querySelectorAll('.ev-invites button')].map((q) => q.innerText.replace(/\s+/g, ' ')) }; }), 4000);
    verifier('E18', r.r && !/Secret-|192\.168\./.test(r.r.t) && /Invités/.test(r.r.past) && r.r.b.some((t) => /Veilleuse/.test(t)) && r.r.b.some((t) => /Quitter/.test(t)), 'mode Invités : accueil réduit, rien de privé dans la page, pastille', r.r && { past: r.r.past, b: r.r.b });
    await p.click('.ev-invites [data-action="ev-veilleuse"]');
    const vl = await attendre(() => p.evaluate(() => Boolean(document.querySelector('.ev-veilleuse'))), 3000);
    await p.mouse.click(640, 300);
    await pause(900);
    await p.click('[data-action="ev-invites-quitter"]');
    const pave = await attendre(() => p.evaluate(() => { const d = document.querySelector('.calques .pave'); return d && document.elementFromPoint(640, 400)?.closest('.dialogue') !== null; }), 4000);
    for (const c of PIN) await p.click(`.touche[data-c="${c}"]`);
    await p.click('.touche.ok');
    const sorti = await attendre(() => p.evaluate(() => !document.querySelector('.ev-invites') && /Secret-post-it/.test(document.body.innerText)), 6000);
    verifier('E19', vl.r && pave.r && sorti.r && !(await req('GET', '/api/invites')).j.actif, 'la veilleuse marche ; « Quitter » demande le code sur l\'écran, puis tout revient', [vl.ms, pave.ms, sorti.ms]);
    await E.ctx.close();

    // =================================================================================== écran tactile (interface complète)
    await vivre({ action: 'tele', commande: 'auto' });
    await dire({ debit: 0 });
    const F = await ecran(false);
    const f = F.p;
    const complet = await f.evaluate(() => Boolean(document.querySelector('.rail')));
    await vivre({ action: 'tele', commande: 'page', page: 'agenda' });
    r = await attendre(() => f.evaluate(() => Boolean(document.querySelector('.affichage .ev-agenda')) && !document.querySelector('.rail')), 4000);
    await f.mouse.click(300, 150);
    const retour = await attendre(() => f.evaluate(() => Boolean(document.querySelector('.rail')) && !document.documentElement.classList.contains('affichage') && location.hash.replace('#/', '')), 3000);
    await pause(800);
    verifier('E20', complet && r.r && r.ms < 2000 && ['', 'accueil'].includes(retour.r === true ? '' : retour.r || 'accueil') && (await req('GET', '/api/ecran-vivant')).j.tele.page === null, 'écran tactile : la télécommande ouvre la vitrine, un toucher rend l\'interface sans rien déclencher', [r.ms, retour.ms]);
    await f.goto(`${B}/#/reseau`); await pause(600);
    await req('POST', '/api/invites', { duree: 'code' }, J);
    r = await attendre(() => f.evaluate(() => Boolean(document.querySelector('.ev-invites')) && !document.querySelector('.rail') && !/192\.168\.|Secret-/.test(document.documentElement.innerHTML)), 4000);
    await f.mouse.click(700, 200); await pause(500);
    const tient = await f.evaluate(() => Boolean(document.querySelector('.ev-invites')) && !document.querySelector('.rail'));
    verifier('E21', r.r && tient, 'écran tactile en mode Invités : l\'interface complète disparaît, un toucher n\'en fait pas sortir', r.r ? r.ms : await f.evaluate(() => [Boolean(document.querySelector('.ev-invites')), Boolean(document.querySelector('.rail')), (document.documentElement.innerHTML.match(/.{60}(192\.168\.|Secret-).{40}/) || [''])[0]]));
    const past = await attendre(() => T.p.evaluate(() => document.querySelector('.ev-ligne-invites')?.innerText), 5000);
    verifier('E22', /Invités/.test(past.r || ''), 'le téléphone signale le mode Invités', past.r);
    await F.ctx.close();
    await T.ctx.close();

    // =================================================================================== A68-09, 11, 12, 14, 15
    const K = await ouvrir({}, 'constats');
    const demo = async (q, w = 1280) => { await K.p.setViewportSize({ width: w, height: 800 }); await K.p.goto('about:blank'); await K.p.goto(`${B}/?demo=1&mode=normal&rotation=0&${q}`); await pret(K.p); await pause(900); };
    await demo('wifi_note=1#/ecran');
    const note = await K.p.evaluate(() => document.querySelector('.ev-note')?.innerText);
    await K.p.click('[data-action="ec-wi-note"]');
    const lue = await attendre(() => K.p.evaluate(() => !document.querySelector('.ev-note')), 3000);
    verifier('A09', /QR permanent/.test(note || '') && /code PIN/.test(note) && lue.r, 'ancien Wi-Fi invités : la page dit ce qui a changé, jusqu\'à « Compris »', note);
    const phrases = await K.p.evaluate(async () => {
      const { S, dialogues } = await import('./js/noyau.js'); const { choisirInvites, pagesVivantes } = await import('./js/ecran.js');
      const t = []; for (const code of [true, false]) { S.etat = { ...S.etat, invites: { actif: false, code } }; choisirInvites(); const d = dialogues[dialogues.length - 1]; t.push(d.rendu(d)); d.fermer(); }
      const e = { ...S.etat, invites: { actif: false }, photos: { nombre: 3 }, affichage: { ...S.etat.affichage, page_fixe: 'reseau' }, ecran_vivant: { ...S.etat.ecran_vivant, carrousel: { actif: true, pages: ['accueil', 'scene'], duree_s: 60 } } };
      return { t, l: pagesVivantes(['matin', 'photo-jour', 'tour', 'maison', 'reseau', 'agents'], e) };
    });
    verifier('A11', /il faut ton code/.test(phrases.t[0]) && !/il faut ton code/.test(phrases.t[1]) && /Aucun code PIN/.test(phrases.t[1]), 'mode Invités sans code choisi : le texte le dit');
    verifier('A12', JSON.stringify(phrases.l) === JSON.stringify(['matin', 'photo-jour', 'reseau', 'tour', 'agents']), 'carrousel : rapport du matin, photo du jour et page épinglée gardent leur tour', phrases.l);
    await demo('affichage=1&veilleuse=bougie');
    const pas = await K.p.evaluate(async () => { const i = () => document.querySelector('.ev-veilleuse i').style.transform; const a = i(); const d = Date.now; Date.now = () => d() + 60000; await new Promise((f) => setTimeout(f, 2600)); return [a, i(), document.querySelector('.ev-veilleuse').getAnimations({ subtree: true }).filter((q) => q.effect.getTiming().iterations === Infinity).length]; });
    verifier('A14', pas[0] !== pas[1] && pas[2] === 0, 'veilleuse : un cran par minute, aucune animation entre deux', pas);
    const loin = {};
    for (const w of [1024, 1280, 1366, 1440, 1536, 1920]) { await demo('', w); loin[w] = await K.p.evaluate(() => { const h = document.querySelector('.accueil-tete .horloge'); if (h) h.textContent = '20:08'; const e = document.querySelector('.appareils-ts'), n = e.querySelector('.ts-n'); return [n.textContent, n.offsetWidth > 4 && parseFloat(getComputedStyle(n).fontSize) >= 14, e.closest('.appareils').scrollWidth <= e.closest('.appareils').clientWidth + 1]; }); }
    await K.ctx.close();
    verifier('A15', Object.values(loin).every((v) => /^\d+$/.test(v[0]) && v[1] && v[2]), '« N à distance » : le chiffre se lit à toutes les largeurs sur PC et écran tactile', loin);

    // =================================================================================== mise en page : le haut de l'accueil
    const G = await ouvrir({}, 'mise en page');
    const tete = {};
    for (const [w, h2, q] of [[1280, 720, '&affichage=1'], [1920, 1080, '&affichage=1'], [1024, 600, '&affichage=1'], [1024, 720, ''], [1280, 720, ''], [1920, 1080, '']]) {
      await G.p.setViewportSize({ width: w, height: h2 });
      await G.p.goto(`${B}/?demo=1&mode=normal&rotation=0&tele=accueil${q}`); await pret(G.p); await pause(700);
      tete[`${w}${q ? 'a' : ''}`] = await G.p.evaluate(() => { const h = document.querySelector('.accueil-tete .horloge'); if (h) h.textContent = '20:08'; const l = [...document.querySelectorAll('.accueil-tete > *')].filter((e) => e.offsetWidth).map((e) => e.getBoundingClientRect()); const c = []; l.forEach((a, i) => l.slice(i + 1).forEach((b) => { if (a.right > b.left + 1 && b.right > a.left + 1 && a.bottom > b.top + 1 && b.bottom > a.top + 1) c.push([Math.round(a.right), Math.round(b.left)]); })); document.querySelectorAll('.accueil-tete .appareils, .accueil-tete .etat-commun, .accueil-tete .agenda-prochain').forEach((e) => { if (e.offsetWidth && e.scrollWidth > e.clientWidth + 1) c.push([e.className, e.scrollWidth, e.clientWidth]); }); return { chevauche: c, h1: document.querySelector('h1').getClientRects().length === 1 && document.querySelector('h1').offsetHeight < 60, entier: document.querySelector('h1').scrollWidth <= document.querySelector('h1').clientWidth + 1 }; });
    }
    await G.ctx.close();
    verifier('E23', Object.values(tete).every((t) => !t.chevauche.length && t.h1) && tete['1024a'].entier && tete['1280a'].entier, 'haut de l\'accueil : le titre ne chevauche plus rien (1024, 1280 et 1920) et se lit en entier sur l\'écran d\'affichage', tete);
    verifier('E24', !errs.length, 'aucune erreur de page', errs.slice(0, 4));

    // =================================================================================== captures
    if (CAPTURES) {
      const cap = async (nom, o, url, fn) => { const c = await ouvrir(o, nom); await c.p.goto(`${B}/?demo=1&mode=normal&rotation=0&${url}`); await pret(c.p); await pause(2600); if (fn) await fn(c.p); await capture(c.p, `${nom}.png`); await c.ctx.close(); };
      const A = 'affichage=1&', G2 = { viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 };
      for (const [n, u] of [['message', 'message=1'], ['veilleuse', 'veilleuse=bougie'], ['tableau', 'tele=accueil'], ['eco-volets', 'eco=volets'], ['eco-etoiles', 'eco=etoiles'], ['eco-aquarium', 'eco=aquarium'], ['wifi', 'wifi=1'], ['wifi-clair', 'wifi=clair'], ['invites', 'invites=1'], ['invites-bureaux', 'invites=1&tele=scene'], ['agenda', 'tele=agenda']]) {
        await cap(`ecran-${n}`, {}, A + u);
        if (['tableau', 'invites', 'message'].includes(n)) await cap(`ecran-${n}-1920`, G2, A + u);
      }
      const vers = (sel) => async (q) => { await q.evaluate((s) => document.querySelector(s)?.scrollIntoView({ block: 'start' }), sel); await pause(400); };
      await cap('telephone-telecommande', TEL, '#/ecran', vers('[data-cle="ec-tele"]'));
      await cap('telephone-message', TEL, '#/ecran');
      await cap('telephone-wifi', TEL, '#/ecran', async (q) => { await q.tap('[data-action="ec-wi-modifier"]'); await vers('[data-cle="ec-wifi"]')(q); });
      await cap('telephone-wifi-note', TEL, 'wifi_note=1#/ecran', vers('[data-cle="ec-wifi"]'));
      await cap('telephone-tableau', TEL, '', vers('.bande-tableau'));
      await cap('telephone-post-it', TEL, '', async (q) => { await q.evaluate(() => document.querySelector('[data-action="tb-ouvrir"]').click()); await pause(700); });
      await cap('pc-ecran', { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 }, '#/ecran');
      await cap('tactile-accueil', {}, 'tour=1');
    }
  } catch (ex) { verifier('FIN', false, 'essai interrompu', String(ex.stack || ex).slice(-900)); } finally {
    await nav.close();
    service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length} échec(s)${echecs.length ? ' : ' + echecs.join(', ') : ''}`);
  process.exit(echecs.length ? 1 : 0);
})();

// Régression 1.0.57 — minuteur et réveil (sonnerie par-dessus tout), panneau à 390 px, rapport du matin.
//
//   node securite/regression/1.0.57-horloge.cjs
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.49-donnees.cjs, mode nuit coupé), jamais ydzd --sim.
// L'écran de la tour passe par le vrai chemin du kiosque (billet, cookie). Un faux AudioContext (posé avant le chargement)
// compte les contextes et les oscillateurs. Vérifie :
//   * écran de la tour : un minuteur au nom hostile sonne ; la sonnerie couvre tout (même un dialogue ouvert), son nom
//     est du texte, le son est synthétisé sans geste ; « Arrêter » la fait taire ici et dans le démon ; la pastille du
//     minuteur sur les pages en rotation ;
//   * téléphone (390 px, démonstration) : panneau sans débordement, cibles d'au moins 44 px, minuteur rapide, réveil
//     ajouté ; sonnerie affichée mais AUCUN contexte audio sans geste ;
//   * rapport du matin : blocs présents ou absents selon l'état, données hostiles affichées comme du texte ;
//   * aucune erreur de page.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const XSS = '<img src=x data-xss=1 onerror=window.__xss=1>';

const SERVICE = String.raw`
import json, os, socket, subprocess, sys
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
# sans mode nuit (sinon l'écran de la tour dessine l'horloge de nuit), sans rapport du matin (pages prévisibles)
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
n.local.open = False
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
# la boucle du hub, réduite à l'horloge (toutes les secondes) et à la publication de l'état, comme Node.tick
import threading, time
def boucle():
    while True:
        try:
            n.hub.horloge.tick()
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

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-horloge57-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const horloge = async (corps) => (await fetch(B + '/api/horloge', { method: 'POST', headers: ECRAN, body: JSON.stringify(corps) })).json();
  const etatHorloge = async () => (await fetch(B + '/api/horloge', { headers: ECRAN })).json();
  const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: ECRAN, body: '{}' })).json()).billet;
  const nav = await chromium.launch();
  const errs = [];
  try {
    // ============================================================== 1. écran de la tour (mode affichage)
    let ctx = await nav.newContext({ viewport: { width: 1280, height: 720 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    await ctx.addInitScript(FAUX_AC);
    let p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('tour : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}&affichage=1&page=0`);
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await horloge({ action: 'minuteur', duree_s: 600, nom: 'Lessive' });
    // 1.0.75 : sur l'accueil de l'écran, le minuteur est dans la tuile « Maintenant » ; sur les autres pages (l'écran tourne ici), la pastille reste
    await p.waitForSelector('.minuteur-pastille, .mq-maintenant .mq-premier', { timeout: 8000 }).catch(() => {});
    const past = await p.evaluate(() => { const el = document.querySelector('.minuteur-pastille, .mq-maintenant .mq-premier'); return el ? { t: el.innerText, h: el.getBoundingClientRect().height } : null; });
    verifier('T1', past && /(09|10):\d\d/.test(past.t) && past.t.includes('Lessive') && past.h >= 56, 'minuteur sur la page en rotation (gros chiffres, nom)', JSON.stringify(past));
    const av = await p.evaluate(() => document.querySelector('.minuteur-pastille b, .mq-maintenant [data-decompte]')?.textContent);
    await pause(2200);
    const ap = await p.evaluate(() => document.querySelector('.minuteur-pastille b, .mq-maintenant [data-decompte]')?.textContent);
    verifier('T2', av && ap && av !== ap, 'le décompte avance tout seul (seconde par seconde)', `${av} -> ${ap}`);
    const contextesAvant = await p.evaluate(() => window.__contextes);
    const nom = 'Pâtes ' + XSS;
    await horloge({ action: 'minuteur', duree_s: 2, nom });
    await p.waitForSelector('.sonnerie', { timeout: 10000 }).catch(() => {});
    await pause(1500);
    let r = await p.evaluate(() => {
      const s = document.querySelector('.sonnerie');
      const b = document.querySelector('.sonnerie-arreter');
      const box = b?.getBoundingClientRect();
      const dessus = box ? document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) : null;
      return { la: !!s, texte: s?.innerText || '', haut: box?.height || 0, dessus: !!dessus?.closest('.sonnerie-arreter'), xss: window.__xss || 0,
        actifs: document.querySelectorAll('[data-xss]').length, repeter: !!document.querySelector('.sonnerie-repeter'),
        osc: window.__oscillateurs, ctx: window.__contextes, z: s ? getComputedStyle(s).zIndex : '' };
    });
    verifier('T3', r.la && r.dessus && r.haut >= 64 && r.repeter === false, 'la sonnerie couvre l\'écran : « Arrêter » est dessus (gros bouton), pas de « Répéter » pour un minuteur', JSON.stringify({ dessus: r.dessus, haut: r.haut, z: r.z }));
    verifier('T4', r.texte.includes('Pâtes ‹img src=x data-xss=1') && !r.actifs && !r.xss, 'nom hostile (déjà neutralisé par le démon) affiché comme du texte, aucun élément créé', r.texte.slice(0, 90).replace(/\n/g, ' | '));
    verifier('T5', r.ctx === contextesAvant + 1 && r.osc > 0, 'écran de la tour : sonnerie synthétisée (Web Audio) sans geste', `contextes ${r.ctx}, oscillateurs ${r.osc}`);
    await p.click('.sonnerie-arreter');
    await pause(400);
    const oscArret = await p.evaluate(() => window.__oscillateurs);
    await pause(2500);
    r = await p.evaluate(() => ({ la: !!document.querySelector('.sonnerie'), osc: window.__oscillateurs }));
    const demon = await etatHorloge();
    verifier('T6', !r.la && demon.sonnerie === null && r.osc === oscArret, '« Arrêter » : la sonnerie disparaît, le démon se tait, plus aucune note', JSON.stringify({ la: r.la, d: demon.sonnerie, osc: [oscArret, r.osc] }));
    await ctx.close();

    // ============================================================== 2. écran tactile (interface complète) : par-dessus un dialogue
    ctx = await nav.newContext({ viewport: { width: 1280, height: 720 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    await ctx.addInitScript(FAUX_AC);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('tactile : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}`);
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await pause(800);
    await p.click('[data-action="horloge-ouvrir"]');
    await p.waitForSelector('.dlg-horloge', { timeout: 5000 });
    // réveil réglé pour la minute qui vient (le démon décide de l'heure : on vise la prochaine minute de la tour)
    const st = await etatHorloge();
    await horloge({ action: 'reveil_regler', heure: new Date((st.heure + 60) * 1000).toTimeString().slice(0, 5), nom: 'Réveil <b>gras</b>' });
    await p.waitForSelector('.sonnerie', { timeout: 75000 }).catch(() => {});
    await pause(800);
    r = await p.evaluate(() => {
      const b = document.querySelector('.sonnerie-repeter');
      const box = b?.getBoundingClientRect();
      const dessus = box ? document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2) : null;
      return { dialogue: !!document.querySelector('.dlg-horloge'), dessus: !!dessus?.closest('.sonnerie-repeter'), texte: document.querySelector('.sonnerie')?.innerText || '', gras: !!document.querySelector('.sonnerie b') };
    });
    verifier('T7', r.dialogue && r.dessus && r.texte.includes('Réveil ‹b›gras‹/b›') && !r.gras, 'réveil : la sonnerie passe par-dessus le dialogue ouvert, « Répéter dans 9 min » est cliquable, nom en texte', JSON.stringify(r).slice(0, 160));
    await p.click('.sonnerie-repeter');
    await pause(1200);
    const d2 = await etatHorloge();
    r = await p.evaluate(() => ({ la: !!document.querySelector('.sonnerie'), bandeau: document.querySelector('.dlg-horloge')?.innerText || '' }));
    verifier('T8', !r.la && d2.sonnerie === null && d2.repetition && d2.repetition.fin - d2.heure > 530 && /Réveil répété/.test(r.bandeau), '« Répéter » : silence, répétition dans 9 min, annoncée dans le panneau', JSON.stringify(d2.repetition));
    await ctx.close();

    // ============================================================== 3. téléphone (390 px, démonstration)
    ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    await ctx.addInitScript(FAUX_AC);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('téléphone : ' + x.message));
    await p.goto(`${B}/?demo=1&sonnerie=1`);
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await p.waitForSelector('.sonnerie', { timeout: 6000 }).catch(() => {});
    await pause(1500);
    r = await p.evaluate(() => ({ la: !!document.querySelector('.sonnerie'), ctx: window.__contextes, large: document.documentElement.scrollWidth,
      boutons: [...document.querySelectorAll('.sonnerie .btn')].map((b) => Math.round(b.getBoundingClientRect().height)) }));
    verifier('T9', r.la && r.ctx === 0 && r.large <= 390 && r.boutons.every((h) => h >= 64), 'téléphone : sonnerie affichée, aucun contexte audio sans geste, rien ne déborde', JSON.stringify(r));
    await p.tap('.sonnerie-arreter');
    await pause(600);
    await p.goto(`${B}/?demo=1&horloge=1`);
    await p.waitForSelector('.dlg-horloge', { timeout: 8000 });
    await pause(600);
    r = await p.evaluate(() => {
      const petits = [...document.querySelectorAll('.dlg-horloge button, .dlg-horloge input')].filter((e) => e.offsetParent)
        .map((e) => { const b = e.getBoundingClientRect(); return { c: e.className || e.type, w: Math.round(b.width), h: Math.round(b.height) }; })
        .filter((x) => (x.h < 44 || x.w < 44) && !/inter/.test(x.c));
      const dlg = document.querySelector('.dlg-horloge').getBoundingClientRect();
      return { petits, large: document.documentElement.scrollWidth, dlg: Math.round(dlg.width),
        deborde: [...document.querySelectorAll('.dlg-horloge *')].filter((e) => e.getBoundingClientRect().right > 391).length };
    });
    verifier('T10', r.large <= 390 && r.dlg <= 390 && !r.deborde && !r.petits.length, 'panneau à 390 px : rien ne déborde, toutes les cibles font au moins 44 px', JSON.stringify(r).slice(0, 220));
    const avantM = await p.evaluate(() => document.querySelectorAll('.hz-minuteur').length);
    await p.tap('.hz-rapide[data-s="300"]');
    await pause(900);
    const apresM = await p.evaluate(() => document.querySelectorAll('.hz-minuteur').length);
    await p.tap('[data-action="hz-nouveau"]');
    await pause(300);
    await p.tap('[data-action="hz-jour"][data-j="sam"]');
    await p.tap('[data-action="hz-pas"][data-u="h"][data-n="1"]');
    await p.tap('[data-action="hz-enregistrer"]');
    await pause(900);
    r = await p.evaluate(() => ({ reveils: document.querySelectorAll('.hz-reveil').length, txt: [...document.querySelectorAll('.hz-reveil small')].map((x) => x.textContent) }));
    verifier('T11', apresM === avantM + 1 && r.reveils === 3 && r.txt.some((t) => /samedi/.test(t)), 'téléphone : minuteur rapide lancé, réveil ajouté (samedi) au doigt', JSON.stringify({ avantM, apresM, ...r }));
    await ctx.close();

    // ============================================================== 4. rapport du matin (écran de la tour, état modifié)
    ctx = await nav.newContext({ viewport: { width: 1280, height: 720 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    await ctx.addInitScript(FAUX_AC);
    let mode = 'plein';
    await ctx.route('**/api/events', (rt) => rt.abort());
    await ctx.route('**/api/activite**', async (rt) => {
      const now = Math.floor(Date.now() / 1000);
      return rt.fulfill({ json: { filtre: 'auto', entrees: mode !== 'vide' ? [
        { t: now - 3600, type: 'auto', texte: 'PULSE ne répond plus ' + XSS, origine: 'auto', qui: 'YDZ', ok: false, categorie: 'noeud', niveau: 'warn' },
        { t: now - 3500, type: 'auto', texte: 'Nouvel appareil', origine: 'auto', qui: 'YDZ', ok: true, categorie: 'nouvel_appareil', niveau: 'warn' },
        { t: now - 5 * 86400, type: 'auto', texte: 'Très vieille alerte', origine: 'auto', qui: 'YDZ', ok: false, categorie: 'noeud', niveau: 'crit' },
      ] : [] } });
    });
    await ctx.route('**/api/etat', async (rt) => {
      const rep = await rt.fetch();
      const e = await rep.json();
      const now = Math.floor(Date.now() / 1000);
      const minuit = new Date(); minuit.setHours(0, 1, 0, 0);
      e.affichage.matin = { actif: true, debut: '06:30', fin: '10:00', en_cours: true, detail: mode !== 'masque' };
      e.affichage.rotation_s = 0;
      e.horloge = { minuteurs: [], reveils: [], sonnerie: null, repetition: null, notifier: false, heure: now };
      if (mode === 'plein' || mode === 'masque') {
        e.affichage.meteo = { ville: 'Toulouse', temp: 9, ressenti: 7, texte: 'Pluie ' + XSS, icone: 'cloud-rain', vent: 10, humidite: 80, maj: now,
          heures: [{ h: '08h', temp: 9, icone: 'cloud-rain', pluie: 70 }], jours: [{ date: '2026-12-06', min: 4, max: 12, icone: 'cloud-rain' }] };
        e.agenda = { actif: true, aujourdhui: [{ heure: '09:15', titre: 'Dentiste ' + XSS, lieu: 'Cabinet ' + XSS }], prochain: null };
        e.maj_ydz = Object.assign({}, e.maj_ydz || {}, { en_cours: false, disponibles: [{ version: '1.0.58' + XSS, prete: true }],
          progression: { etat: 'fini', origine: 'nuit', fin: now - 60, installees: ['1.0.57' + XSS] } });
        e.maj_apps = [{ id: 'jellyfin', noeud: 'forge', nom: 'Jellyfin ' + XSS }];
        e.sauvegarde = Object.assign({}, e.sauvegarde || {}, { derniere: mode === 'masque' ? { t: now - 120, ok: false, erreur: 'Mot de passe refusé par PC-JUSTIN' } : { t: now - 120, ok: true, taille: 3000000 } });
        e.reseau_maison = Object.assign({}, e.reseau_maison || {}, { recents: [{ nom: 'Tablette ' + XSS, ip: '192.168.1.80', en_ligne: true, premiere_vue: now - 600 }] });
        e.agents = Object.assign({}, e.agents || {}, { programmes: [{ id: 'a1b2c3d4', heure: '07:00', tache: 'x', jours: [], actif: true, passages: [{ quand: Math.floor(minuit.getTime() / 1000), etat: 'termine', resultat: 'Résultat de la mission ' + XSS }] }] });
      } else {
        e.affichage.meteo = null;
        e.agenda = { actif: false, aujourdhui: [] };
        e.maj_ydz = Object.assign({}, e.maj_ydz || {}, { disponibles: [], progression: null });
        e.maj_apps = [];
        e.sauvegarde = Object.assign({}, e.sauvegarde || {}, { derniere: null });
        e.reseau_maison = Object.assign({}, e.reseau_maison || {}, { recents: [] });
        e.agents = Object.assign({}, e.agents || {}, { programmes: [] });
      }
      return rt.fulfill({ response: rep, json: e });
    });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('matin : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}&affichage=1&page=0`);
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await p.waitForSelector('.matin', { timeout: 8000 }).catch(() => {});
    await p.waitForFunction(() => document.body.innerText.includes('PULSE ne répond plus'), null, { timeout: 8000 }).catch(() => {});
    await pause(600);
    const blocs = () => p.evaluate(() => ({ blocs: [...document.querySelectorAll('.matin-bloc')].map((b) => b.dataset.cle), meteo: !!document.querySelector('.ms-meteo'),
      texte: document.querySelector('.matin')?.innerText || '', actifs: document.querySelectorAll('[data-xss]').length, xss: window.__xss || 0,
      deborde: document.documentElement.scrollWidth > 1280 }));
    r = await blocs();
    const tous = ['mb-matin-tour', 'mb-matin-agenda', 'mb-matin-nuit', 'mb-matin-maj', 'mb-matin-mission'];
    verifier('T12', tous.every((c) => r.blocs.includes(c)) && r.meteo && /Bonjour|Bonsoir|Bonne nuit/.test(r.texte), 'rapport du matin, état complet : salut, météo et les cinq blocs', r.blocs.join(','));
    verifier('T13', r.texte.includes('installé à') && r.texte.includes('Sauvegarde faite') && r.texte.includes('Tablette ') && r.texte.includes('PULSE ne répond plus')
      && !r.texte.includes('Très vieille alerte') && !r.texte.includes('Nouvel appareil'), 'cette nuit : mise à jour, sauvegarde, appareil nouveau, alerte de la nuit (ni les vieilles, ni les doublons)', r.texte.slice(0, 120).replace(/\n/g, ' | '));
    verifier('T14', !r.actifs && !r.xss && r.texte.includes('<img src=x data-xss') && !r.deborde, 'données hostiles (météo, agenda, versions, apps, appareil, alerte, mission) : du texte, rien d\'injecté');
    // A57-03 : sur l'écran de la tour, sans « matin_detail » : ni résultat de mission, ni texte d'alerte, ni erreur de sauvegarde
    mode = 'masque';
    await p.reload();
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await p.waitForSelector('.matin', { timeout: 8000 }).catch(() => {});
    await p.waitForFunction(() => /alerte cette nuit/.test(document.body.innerText), null, { timeout: 8000 }).catch(() => {});
    await pause(600);
    r = await blocs();
    verifier('A57-03', r.blocs.includes('mb-matin-mission') && /terminée/.test(r.texte) && !r.texte.includes('Résultat de la mission')
      && r.texte.includes('1 alerte cette nuit') && !r.texte.includes('PULSE ne répond plus') && r.texte.includes('Sauvegarde : échec')
      && !r.texte.includes('Mot de passe'), 'rapport en rotation sans « détail » : « Mission … terminée », « 1 alerte cette nuit », « Sauvegarde : échec », aucun texte détaillé', r.texte.slice(0, 160).replace(/\n/g, ' | '));
    mode = 'vide';
    await p.reload();
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await p.waitForSelector('.matin', { timeout: 8000 }).catch(() => {});
    await pause(1500);
    r = await blocs();
    verifier('T15', r.blocs.join(',') === 'mb-matin-tour' && !r.meteo, 'état sans rien à dire : seul le bloc « La tour » reste (blocs vides absents)', r.blocs.join(','));
    await ctx.close();
    verifier('T16', errs.length === 0, 'aucune erreur de page', errs.join(' | '));
  } catch (ex) {
    verifier('T0', false, 'essai interrompu', ex.message);
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* tant pis */ }
  }
  console.log(echecs.length ? `\n${echecs.length} échec(s)` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

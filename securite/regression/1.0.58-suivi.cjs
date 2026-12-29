// Régression 1.0.58 — suivi : page Réseau (inconnus en haut, texte échappé), panneaux Accès à distance et Sauvegarde,
// accueil, téléphone 390 px.
//
//   node securite/regression/1.0.58-suivi.cjs
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.49-donnees.cjs, mode nuit coupé), jamais ydzd --sim.
// L'écran de la tour passe par le vrai chemin du kiosque (billet, cookie). Vérifie :
//   * page Réseau : la carte « Inconnus » est en haut, avant tout le reste ; l'inconnu y est, les appareils reconnus sont
//     dans « De la maison » ; nom d'appareil hostile (réponse modifiée au passage) affiché comme du texte ; « C'est à moi »
//     le fait passer dans « De la maison » (démon compris) ; le réglage de l'alerte arrive au démon ;
//   * code PIN choisi : « C'est à moi » demande le code (pavé ouvert, rien n'a changé) ;
//   * fiche d'un appareil : « Préviens-moi » et le texte sur le suivi des personnes ;
//   * Réglages › Accès à distance : « expire dans 9 jours », lien fixe vers la console ; Sauvegarde : « vérifiée » ;
//   * accueil : pastille « inconnu » et bande de suivi ;
//   * téléphone (390 px, démonstration) : rien ne déborde sur la page Réseau, l'accueil et les deux panneaux, cibles ≥ 44 px ;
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
import json, os, socket, subprocess, sys, time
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
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
n.local.open = False
# appareils : la box et le PC (reconnus), un téléphone inconnu ; une sauvegarde vérifiée ; une clé qui expire dans 9 jours
v = n.hub.voisins
noms = {"192.168.1.1": "Livebox", "192.168.1.40": "PC de Justin", "192.168.1.77": "Galaxy S23"}
v.chercher_nom = lambda ip: noms.get(ip, "")
v.integrer({"a4:3e:51:8c:02:01": "192.168.1.1", "2c:f0:5d:a1:b2:40": "192.168.1.40"})
v.tout_reconnaitre()
v.integrer({"a4:3e:51:8c:02:01": "192.168.1.1", "2c:f0:5d:a1:b2:40": "192.168.1.40", "02:7d:c4:19:e8:77": "192.168.1.77"})
now = int(time.time())
n.state.set("sauvegarde_etat", {"derniere": {"t": now - 5 * 3600, "ok": True, "taille": 3480000, "erreur": None,
    "fichier": "ydz-forge-20270301-0400.tar.gz.enc", "sha256": "0" * 64, "taille_envoi": 3480100, "verifiee": "oui",
    "verifiee_le": now - 5 * 3600 + 90, "verif_raison": None}, "dernier_ok": now - 5 * 3600})
# tailscale simulé : la clé de la tour expire dans 9 jours (lue par l'appel habituel, tailscale status --json)
from ydz.sysapi import Res
vrai_run = s.run
def run(argv, input=None, timeout=30, env=None):
    if list(argv[:2]) == ["tailscale", "status"]:
        return Res(0, json.dumps({"BackendState": "Running", "Self": {"DNSName": "forge.tail1234.ts.net.",
            "KeyExpiry": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 9 * 86400 + 3600))},
            "CurrentTailnet": {"MagicDNSEnabled": True}, "CertDomains": ["forge.tail1234.ts.net"]}), "")
    return vrai_run(argv, input, timeout, env)
s.run = run
n.hub.acces.lire(forcer=True)
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
import threading
def boucle():
    while True:
        try:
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

const SONDE = () => ({
  actifs: [...document.querySelectorAll('[data-xss],img[src="x"]')].map((e) => e.outerHTML.slice(0, 120)),
  xss: window.__xss || 0,
  texte: document.body.innerText,
});
const DEBORDE = (largeur) => ({
  large: document.documentElement.scrollWidth,
  deborde: [...document.querySelectorAll('main *, .dialogue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > largeur + 1; })
    .map((e) => e.className && typeof e.className === 'string' ? e.className.slice(0, 40) : e.tagName).slice(0, 6),
});

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-suivi58-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const appareils = async () => (await fetch(B + '/api/appareils', { headers: ECRAN })).json();
  const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: ECRAN, body: '{}' })).json()).billet;
  const nav = await chromium.launch();
  const errs = [];
  try {
    // ============================================================== 1. écran tactile, page Réseau (1280 px)
    let ctx = await nav.newContext({ viewport: { width: 1280, height: 800 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    // nom hostile : l'inconnu s'appelle XSS (réponse modifiée au passage, comme le ferait une box qui ment)
    await ctx.route('**/api/appareils', async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const rep = await route.fetch();
      const j = await rep.json();
      for (const a of j.appareils || []) if (a.mac === '02:7d:c4:19:e8:77') { a.nom = 'Galaxy ' + XSS; a.nom_auto = 'Galaxy ' + XSS; }
      return route.fulfill({ response: rep, json: j });
    });
    await ctx.route('**/api/etat', async (route) => {
      const rep = await route.fetch();
      const e = await rep.json();
      if (e.reseau_maison?.inconnus?.length) e.reseau_maison.inconnus[0].nom = 'Galaxy ' + XSS;
      return route.fulfill({ response: rep, json: e });
    });
    let p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('tactile : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}#/reseau`);
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await p.waitForSelector('.reseau-inconnus .appareil', { timeout: 10000 }).catch(() => {});
    let r = await p.evaluate(() => {
      const inc = document.querySelector('.reseau-inconnus');
      const autres = [...document.querySelectorAll('main .carte')].filter((c) => c !== inc);
      const haut = inc ? inc.getBoundingClientRect().top : 1e9;
      return {
        inc: !!inc, enHaut: autres.every((c) => c.getBoundingClientRect().top >= haut - 1),
        incMacs: [...(inc?.querySelectorAll('.appareil') || [])].map((li) => li.dataset.cle),
        maisonMacs: [...document.querySelectorAll('.reseau-appareils .appareil')].map((li) => li.dataset.cle),
        titre: document.querySelector('.reseau-appareils .bloc-titre')?.innerText || '',
      };
    });
    verifier('R1', r.inc && r.enHaut && r.incMacs.join() === 'ap-02:7d:c4:19:e8:77' && r.maisonMacs.includes('ap-2c:f0:5d:a1:b2:40')
      && !r.maisonMacs.includes('ap-02:7d:c4:19:e8:77') && /De la maison/i.test(r.titre),
      'page Réseau : « Inconnus » en haut (avant toute autre carte), l\'inconnu y est seul ; les reconnus dans « De la maison »', JSON.stringify(r));
    r = await p.evaluate(SONDE);
    verifier('R2', !r.actifs.length && !r.xss && r.texte.includes('Galaxy <img src=x data-xss'), 'nom d\'appareil hostile : affiché comme du texte, rien d\'injecté', r.actifs.join(' | '));
    // fiche : « Préviens-moi » indisponible pour un inconnu, texte sur le suivi des personnes
    await p.click('.reseau-inconnus [data-action="renommer"]');
    await p.waitForSelector('.dialogue [data-cle="ap-prevenir"]', { timeout: 5000 }).catch(() => {});
    r = await p.evaluate(() => {
      const d = document.querySelector('.dialogue');
      return { texte: d?.innerText || '', prevOff: !!d?.querySelector('[data-cle="ap-prevenir"] button[disabled]'), img: !!d?.querySelector('img'), titre: d?.querySelector('.dlg-titres h2')?.innerText || '' };
    });
    verifier('R3', r.prevOff && /c'est suivre la personne qui le porte/.test(r.texte) && /accord de la personne/.test(r.texte) && !r.img && r.titre.includes('<img'),
      'fiche d\'un inconnu : « Préviens-moi » indisponible, texte sur le suivi des personnes, titre en texte', JSON.stringify({ prevOff: r.prevOff, titre: r.titre.slice(0, 40) }));
    await p.keyboard.press('Escape');
    await pause(300);
    // « C'est à moi »
    await p.click('.reseau-inconnus [data-action="reconnaitre"]');
    await pause(1200);
    const ap = await appareils();
    r = await p.evaluate(() => ({ inc: !!document.querySelector('.reseau-inconnus'), maison: [...document.querySelectorAll('.reseau-appareils .appareil')].map((li) => li.dataset.cle) }));
    verifier('R4', ap.appareils.find((a) => a.mac === '02:7d:c4:19:e8:77')?.connu === true && !r.inc && r.maison.includes('ap-02:7d:c4:19:e8:77'),
      '« C\'est à moi » : reconnu par le démon, la carte « Inconnus » disparaît, l\'appareil passe dans « De la maison »', JSON.stringify(r));
    // le téléphone devient suivi depuis sa fiche
    await p.click('.reseau-appareils [data-cle="ap-02:7d:c4:19:e8:77"] [data-action="renommer"]');
    await p.waitForSelector('.dialogue [data-action="prevenir"]', { timeout: 5000 }).catch(() => {});
    await p.click('.dialogue [data-action="prevenir"]');
    await pause(1000);
    const ap2 = await appareils();
    verifier('R5', ap2.appareils.find((a) => a.mac === '02:7d:c4:19:e8:77')?.prevenir === true && ap2.suivi.suivis === 1, '« Préviens-moi » activé depuis la fiche (démon compris)');
    await p.keyboard.press('Escape');
    await pause(300);
    await p.click('[data-action="alerte-inconnus"][data-mode="une_fois"]');
    await pause(800);
    verifier('R6', (await appareils()).suivi.alerte_inconnus === 'une_fois', 'réglage « Prévenir pour un inconnu : une fois » : enregistré par le démon');
    // panneaux
    await p.goto(`${B}/#/reglages/acces`);
    await p.waitForSelector('[data-cle="ac-cle"]', { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(() => { const c = document.querySelector('[data-cle="ac-cle"]'); return { t: c?.innerText || '', liens: [...(c?.querySelectorAll('a') || [])].map((a) => a.getAttribute('href')), warn: c?.classList.contains('warn') }; });
    verifier('R7', /expire dans 9 jours, le \d+ \S+/.test(r.t) && r.liens.length === 1 && r.liens[0] === 'https://login.tailscale.com/admin/machines' && r.warn && /Disable key expiry/.test(r.t),
      'Accès à distance : « expire dans 9 jours, le … », marche à suivre, un seul lien (fixe) vers la console', JSON.stringify(r).slice(0, 200));
    await p.goto(`${B}/#/reglages/sauvegarde`);
    await p.waitForSelector('[data-cle="sv-etat"]', { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(() => ({ t: document.querySelector('[data-cle="sv-etat"]')?.innerText || '', btn: !!document.querySelector('[data-action="sv-verifier"]') }));
    verifier('R8', /Dernière sauvegarde : (aujourd'hui|hier) à \d\d:\d\d, vérifiée/.test(r.t)   /* la démo date la sauvegarde de 5 h plus tôt : « hier » entre minuit et 5 h */ && /Vérification\s+vérifiée/.test(r.t) && r.btn,
      'Sauvegarde : « Dernière sauvegarde : aujourd\'hui à …, vérifiée », bouton « Vérifier maintenant »', r.t.slice(0, 120).replace(/\n/g, ' '));
    // accueil : bande de suivi (sauvegarde) ; l'inconnu a été reconnu : plus de pastille
    await p.goto(`${B}/#/`);
    // 1.0.75 : la bande de suivi est devenue la tuile « À regarder » ; la sauvegarde qui va bien est dans « Stockage »
    await p.waitForSelector('.mq-regarder', { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(() => ({ bande: `${document.querySelector('[data-cle="st-sauv"]')?.innerText || ''} | ${document.querySelector('.mq-regarder')?.innerText || ''}`, pastille: !!document.querySelector('[data-cle="bs-inconnus"]') }));
    verifier('R9', /vérifiée/.test(r.bande) && /expire dans 9 jours/.test(r.bande) && !r.pastille, 'accueil : bande de suivi (sauvegarde vérifiée, clé), pas de pastille sans inconnu', r.bande.replace(/\n/g, ' | '));
    // code PIN choisi : « C'est à moi » le demande
    await fetch(B + '/api/appareils/02:7d:c4:19:e8:77', { method: 'POST', headers: ECRAN, body: JSON.stringify({ connu: false }) });
    await fetch(B + '/api/auth/pin', { method: 'POST', headers: ECRAN, body: JSON.stringify({ pin: '482915' }) });
    await p.goto(`${B}/#/reseau`);
    await p.waitForSelector('.reseau-inconnus [data-action="reconnaitre"]', { timeout: 8000 }).catch(() => {});
    r = await p.evaluate(() => ({ pastille: document.querySelector('[data-cle="bs-inconnus"]')?.innerText || '' }));
    await p.click('.reseau-inconnus [data-action="reconnaitre"]');
    await pause(1200);
    const pave = await p.evaluate(() => !!document.querySelector('.dialogue [data-action="chiffre"], .dialogue .pave, .dialogue [data-champ="pin"], .dialogue .pin'));
    const ap3 = await appareils();
    verifier('R10', pave && ap3.appareils.find((a) => a.mac === '02:7d:c4:19:e8:77')?.connu === false,
      'code PIN choisi : « C\'est à moi » ouvre le pavé du code, rien n\'a changé dans le démon', JSON.stringify({ pave }));
    await ctx.close();

    // ============================================================== 1 bis. constats de l'audit (A58)
    ctx = await nav.newContext({ viewport: { width: 1280, height: 800 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    await ctx.route('**/api/events', (rt) => rt.abort());          // l'état passe par /api/etat (modifié au passage)
    await ctx.route('**/api/etat', async (route) => {
      const rep = await route.fetch();
      const e = await rep.json();
      if (e.sauvegarde?.derniere) Object.assign(e.sauvegarde.derniere, { verifiee: 'annulee', verif_raison: null });
      return route.fulfill({ response: rep, json: e });
    });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('A58 : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}#/reglages/sauvegarde`);
    await p.waitForSelector('[data-cle="sv-verif"]', { timeout: 10000 }).catch(() => {});
    r = await p.evaluate(() => ({ t: document.querySelector('[data-cle="sv-etat"]')?.innerText || '', btn: !!document.querySelector('[data-action="sv-verifier"]') }));
    verifier('A58-02', /vérification annulée/.test(r.t) && /annulée : touche « Vérifier maintenant »/.test(r.t) && r.btn,
      'vérification annulée : affichée comme telle, « Vérifier maintenant » proposé (pas de relance automatique)', r.t.slice(0, 160).replace(/\n/g, ' '));
    const etatBrut = await (await fetch(B + '/api/etat', { headers: ECRAN })).json();
    const rmj = JSON.stringify(etatBrut.reseau_maison || {});
    await p.goto(`${B}/#/reseau`);
    await p.waitForSelector('.reseau-appareils', { timeout: 10000 }).catch(() => {});
    r = await p.evaluate(() => document.querySelector('.reseau-appareils')?.innerText || '');
    verifier('A58-11', /copie l'adresse matérielle d'un appareil connu passe pour lui/.test(r) && !rmj.includes('192.168.1.77') && !rmj.includes('02:7d:c4'),
      '/api/etat sans nom ni adresse d\'inconnu ; page Réseau : la limite « un appareil qui copie une adresse connue passe pour lui » est écrite');
    await ctx.close();

    // ============================================================== 2. téléphone (390 px, démonstration)
    ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('téléphone : ' + x.message));
    await p.goto(`${B}/?demo=1#/reseau`);
    await p.waitForSelector('.reseau-inconnus .appareil', { timeout: 15000 }).catch(() => {});
    await pause(600);
    r = await p.evaluate(() => {
      const b = document.querySelector('.reseau-inconnus [data-action="reconnaitre"]')?.getBoundingClientRect();
      const segs = [...document.querySelectorAll('[data-action="alerte-inconnus"]')].map((x) => Math.round(x.getBoundingClientRect().height));
      return { b: b ? Math.round(b.height) : 0, segs };
    });
    let o = await p.evaluate(DEBORDE, 390);
    verifier('P1', o.large <= 390 && !o.deborde.length && r.b >= 44 && r.segs.length === 3 && r.segs.every((h) => h >= 44),
      'Réseau à 390 px : rien ne déborde, « C\'est à moi » et le réglage d\'alerte font au moins 44 px', JSON.stringify({ o, r }));
    await p.click('.reseau-inconnus [data-action="renommer"]');
    await pause(500);
    o = await p.evaluate(DEBORDE, 390);
    verifier('P2', o.large <= 390 && !o.deborde.length, 'fiche d\'un appareil à 390 px : rien ne déborde', JSON.stringify(o));
    await p.keyboard.press('Escape');
    for (const [id, voie, sel, motif] of [['P3', '#/', '[data-cle="bs-inconnus"]', /Un appareil inconnu/], ['P4', '#/reglages/acces', '[data-cle="ac-cle"]', /expire dans 9 jours/],
      ['P5', '#/reglages/sauvegarde', '[data-cle="sv-etat"]', /vérifiée/]]) {
      await p.goto(`${B}/?demo=1${voie}`);
      await p.waitForSelector(sel, { timeout: 10000 }).catch(() => {});
      await pause(500);
      o = await p.evaluate(DEBORDE, 390);
      const t = await p.evaluate((s) => document.querySelector(s)?.innerText || '', sel);
      verifier(id, o.large <= 390 && !o.deborde.length && motif.test(t), `démonstration ${voie} à 390 px : ${motif} affiché, rien ne déborde`, JSON.stringify(o));
    }
    verifier('P6', errs.length === 0, 'aucune erreur de page', errs.join(' | '));
  } catch (ex) {
    verifier('X', false, 'exception', ex.stack);
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length} échec(s)`);
  process.exit(echecs.length ? 1 : 0);
})();

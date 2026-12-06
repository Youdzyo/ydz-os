// Régression 1.0.53 — page Terminal quand le terminal web (ttyd) ne répond pas.
//
//   node securite/regression/1.0.53-terminal.cjs
//
// Un hub simulé est monté en mémoire sur un port libre ; l'écran de la tour passe par le vrai chemin du kiosque
// (billet, cookie). Vérifie : terminal en panne → une carte claire et le bouton « Relancer le terminal » à la place du
// cadre blanc ; le message du démon est affiché comme du texte (rien d'injecté) ; après la relance, le cadre apparaît ;
// terminal absent → bouton « Installer le terminal » (code PIN exigé) ; la page tient sur un téléphone (390 px).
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

// Le service lit sur son entrée un scénario par ligne (« absent », « en_panne »…, ou « etat » pour seulement relire).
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
n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False))
n.local.open = False
s.terminal_scenario("en_panne")
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
for ligne in sys.stdin:
    ligne = ligne.strip()
    if ligne == "fin":
        break
    if ligne:
        if ligne != "etat":
            s.terminal_scenario(ligne)
            n.hub.terminal.oublier()
        print(json.dumps({"scenario": ligne, "unite": s.exists("/etc/systemd/system/ydz-terminal.service")}), flush=True)
srv.shutdown()
`;

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-terminal53-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const suivante = () => new Promise((res, rej) => {
    lignes.once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const scenario = async (nom) => { service.stdin.write(nom + '\n'); return suivante(); };
  const info = await suivante();
  const B = `http://127.0.0.1:${info.port}`;
  const nav = await chromium.launch();
  const errs = [];
  try {
    const ctx = await nav.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    let hostile = true;
    await ctx.route('**/api/terminal', async (route) => {
      const rep = await route.fetch();
      const e = await rep.json();
      if (hostile && !e.ecoute) e.message = 'Panne ' + XSS + ' fin';
      return route.fulfill({ response: rep, json: e });
    });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(x.message));
    const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' }, body: '{}' })).json()).billet;

    // 1. terminal en panne : la carte, pas le cadre blanc
    await p.goto(`${B}/?billet=${await billet()}`);
    await p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await p.goto(`${B}/#/terminal`);
    await p.waitForSelector('.term-panne', { timeout: 12000 }).catch(() => {});
    let r = await p.evaluate(() => ({
      carte: !!document.querySelector('.term-panne'), cadre: !!document.querySelector('iframe.terminal-cadre'),
      relancer: !!document.querySelector('.term-panne button[data-action="relancer"]'),
      installer: !!document.querySelector('.term-panne button[data-action="installer"]'),
      journal: !!document.querySelector('.term-panne button[data-action="journal"]'),
      titre: (document.querySelector('.term-panne h2') || {}).innerText || '',
      message: (document.querySelector('.term-message') || {}).innerText || '',
      xss: window.__xss || 0, injecte: !!document.querySelector('[data-xss], img[src="x"]'),
      largeur: document.documentElement.scrollWidth,
    }));
    verifier('T1', r.carte && !r.cadre && r.titre === 'Le terminal ne répond pas', 'en panne : carte « Le terminal ne répond pas » à la place du cadre', JSON.stringify({ carte: r.carte, cadre: r.cadre, titre: r.titre }));
    verifier('T2', r.relancer && !r.installer && r.journal, 'unité présente : boutons « Relancer le terminal » et « Voir le journal »', JSON.stringify(r));
    verifier('T3', r.message.includes('<img src=x data-xss=1') && !r.injecte && !r.xss, 'message du démon affiché comme du texte, rien d\'injecté', r.message);
    verifier('T4', r.largeur <= 390, 'téléphone 390 px : pas de défilement horizontal', r.largeur);

    // 2. journal (avant le premier code PIN : refusé proprement, dans le dialogue)
    await p.click('.term-panne button[data-action="journal"]');
    await pause(900);
    r = await p.evaluate(() => ({ dlg: (document.querySelector('.dialogue') || {}).innerText || '' }));
    verifier('T5', /Journal du terminal/.test(r.dlg) && /code PIN/i.test(r.dlg), 'journal : dialogue ouvert, code PIN demandé (aucun code choisi)', r.dlg.slice(0, 160).replace(/\n/g, ' '));
    await p.keyboard.press('Escape');
    await p.evaluate(() => document.querySelector('.dialogue [data-action="fermer"]')?.click());
    await pause(300);

    // 3. relance : le cadre apparaît
    hostile = false;
    await p.click('.term-panne button[data-action="relancer"]');
    await p.waitForSelector('iframe.terminal-cadre', { timeout: 10000 }).catch(() => {});
    r = await p.evaluate(() => ({ carte: !!document.querySelector('.term-panne'), cadre: !!document.querySelector('iframe.terminal-cadre'),
      src: document.querySelector('iframe.terminal-cadre')?.getAttribute('src') || '', texte: document.body.innerText }));
    verifier('T6', r.cadre && !r.carte && /:7681\/$/.test(r.src), 'après « Relancer le terminal » : le cadre du terminal s\'affiche', JSON.stringify({ carte: r.carte, src: r.src }));
    verifier('T7', r.texte.includes('Terminal relancé'), 'message « Terminal relancé »');

    // 4. terminal absent : « Installer le terminal », code PIN exigé même sur l'écran
    const etat = await scenario('absent');
    hostile = true;
    await p.goto(`${B}/#/accueil`);
    await pause(400);
    await p.goto(`${B}/#/terminal`);
    await p.waitForSelector('.term-panne', { timeout: 12000 }).catch(() => {});
    r = await p.evaluate(() => ({
      installer: !!document.querySelector('.term-panne button[data-action="installer"]'),
      relancer: !!document.querySelector('.term-panne button[data-action="relancer"]'),
      journal: !!document.querySelector('.term-panne button[data-action="journal"]'),
      titre: (document.querySelector('.term-panne h2') || {}).innerText || '',
    }));
    verifier('T8', !etat.unite && r.installer && !r.relancer && !r.journal && r.titre === 'Le terminal n\'est pas installé',
      'absent : bouton « Installer le terminal » seul', JSON.stringify(r));
    await p.click('.term-panne button[data-action="installer"]');
    await pause(900);
    r = await p.evaluate(() => ({ texte: (document.querySelector('.messages') || {}).innerText || '', cadre: !!document.querySelector('iframe.terminal-cadre') }));
    verifier('T9', /code PIN/i.test(r.texte) && !r.cadre, 'installer sans code PIN : refusé, avec un message clair', r.texte.replace(/\n/g, ' '));
    const apres = await scenario('etat');
    verifier('T10', !apres.unite, '… et aucune unité n\'a été créée');

    // 5. PC : la carte tient aussi en grand
    await p.setViewportSize({ width: 1280, height: 800 });
    await pause(400);
    r = await p.evaluate(() => ({ largeur: document.documentElement.scrollWidth, carte: !!document.querySelector('.term-panne') }));
    verifier('T11', r.carte && r.largeur <= 1280, 'PC 1280 px : carte affichée, sans débordement', r.largeur);
    verifier('T12', errs.length === 0, 'aucune erreur de page', errs.join(' | '));
  } catch (ex) {
    verifier('T0', false, 'essai interrompu', ex.message);
  } finally {
    await nav.close();
    try { service.stdin.write('fin\n'); service.stdin.end(); } catch { /* déjà fermé */ }
    service.kill();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* tant pis */ }
  }
  console.log(echecs.length ? `\n${echecs.length} échec(s)` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

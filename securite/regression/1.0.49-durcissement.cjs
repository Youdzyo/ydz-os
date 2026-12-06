// Régression 1.0.49 — interface après le durcissement (routes passées en « lecture », en-têtes, verrou par canal).
//
//   node securite/regression/1.0.49-durcissement.cjs
//
// L'essai copie src/ dans un dossier temporaire et y monte UN hub simulé en mémoire (pas de « ydzd --sim » : ses nœuds
// simulés prennent des ports fixes), sur un port libre, sans le mode « ouvert » : l'écran de la tour passe par le vrai
// chemin du kiosque (billet puis cookie), un appareil du réseau n'a rien. Vérifie, sans erreur de page :
//   - l'écran de la tour (sans code PIN encore) : l'interface se charge, l'assistant de premier démarrage s'ouvre ;
//   - l'écran de la tour en affichage (?affichage=1) : chargé, jamais verrouillé, aucune réponse 401 ;
//   - un téléphone : écran de verrouillage, saisie du code, interface chargée ; le journal ne garde qu'une ligne
//     agrégée pour ses codes faux ;
//   - en-têtes Cross-Origin-Resource-Policy / Permissions-Policy présents, et le cadre de l'aperçu (même origine) marche.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const PIN = '482915';
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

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
# 1.0.50 : sans mode nuit, sinon l'écran de la tour dessine l'horloge de nuit (essais lancés la nuit)
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False))
n.local.open = False
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip(),
                  "racine": s.files[auth.LocalToken.FILE].strip()}), flush=True)
sys.stdin.read()
srv.shutdown()
`;

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-dur49-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const nav = await chromium.launch();
  const errs = [];
  try {
    // ------------------------------------------------------------------ 1. écran de la tour, avant tout code PIN
    const ecran = await nav.newContext({ viewport: { width: 1280, height: 800 } });
    const pe = await ecran.newPage();
    pe.on('pageerror', (x) => errs.push('écran : ' + x.message));
    const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' }, body: '{}' })).json()).billet;
    await pe.goto(`${B}/?billet=${await billet()}`);
    await pe.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await pause(1500);
    const e1 = await pe.evaluate(() => ({ local: document.documentElement.classList.contains('local'), verrou: document.documentElement.classList.contains('verrouille'), assistant: Boolean(document.querySelector('.assistant')) }));
    verifier('U1', e1.local && !e1.verrou && e1.assistant, 'écran de la tour sans code : interface chargée, assistant de premier démarrage ouvert', JSON.stringify(e1));
    const vent = await pe.evaluate(async () => { const a = await import('/js/api.js'); try { const r = await a.agir('/api/ventilo/test', { secondes: 1 }); return r.ok; } catch (e) { return e.code; } });
    verifier('U2', vent === true, 'l\'assistant teste toujours le ventilateur depuis l\'écran', String(vent));
    // code PIN choisi par la CLI root
    const r = await fetch(B + '/api/auth/pin', { method: 'POST', headers: { 'X-YDZ-Local': info.racine, 'Content-Type': 'application/json' }, body: JSON.stringify({ pin: PIN }) });
    verifier('U3', r.status === 200, 'code PIN choisi (sudo ydz pin)', r.status);

    // ------------------------------------------------------------------ 2. écran de la tour en affichage
    const refus = [];
    pe.on('response', (x) => { if (x.url().includes('/api/') && [401, 403].includes(x.status())) refus.push(`${x.status()} ${new URL(x.url()).pathname}`); });
    await pe.goto(`${B}/?billet=${await billet()}&affichage=1`);
    await pe.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
    await pause(4000);
    const e2 = await pe.evaluate(() => ({ affichage: document.documentElement.classList.contains('affichage'), verrou: document.documentElement.classList.contains('verrouille'), texte: document.body.innerText.length }));
    verifier('U4', e2.affichage && !e2.verrou && e2.texte > 50 && refus.length === 0, 'écran de la tour (?affichage=1) : chargé, jamais verrouillé, aucune réponse 401/403', `${JSON.stringify(e2)} ${refus.join(', ')}`);

    // ------------------------------------------------------------------ 3. téléphone : verrouillage puis code
    const tel = await nav.newContext({ viewport: { width: 390, height: 844 } });
    await tel.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    const pt = await tel.newPage();
    pt.on('pageerror', (x) => errs.push('téléphone : ' + x.message));
    const entetes = {};
    pt.on('response', (x) => { if (new URL(x.url()).pathname === '/') Object.assign(entetes, x.headers()); });
    await pt.goto(B + '/');
    await pt.waitForFunction(() => document.documentElement.classList.contains('verrouille'), null, { timeout: 15000 });
    const a0 = await pt.evaluate(async () => (await (await fetch('api/auth')).json()));
    verifier('U5', a0.pin_defini === true && a0.pin_court === false && a0.local === false, 'téléphone : écran de verrouillage ; /api/auth répond sans « pin_court »', JSON.stringify({ pin_defini: a0.pin_defini, pin_court: a0.pin_court }));
    for (const code of ['000000', '111111', PIN]) {
      for (const c of code) await pt.keyboard.press(c);
      await pt.keyboard.press('Enter');
      await pause(900);
    }
    await pt.waitForFunction(() => !document.documentElement.classList.contains('verrouille'), null, { timeout: 10000 }).catch(() => {});
    await pause(1500);
    const e3 = await pt.evaluate(async () => { const a = await import('/js/api.js'); return { verrou: document.documentElement.classList.contains('verrouille'), connecte: a.session.auth.connecte, texte: document.body.innerText.length }; });
    verifier('U6', !e3.verrou && e3.connecte && e3.texte > 50, 'téléphone : deux codes faux puis le bon -> déverrouillé, interface chargée', JSON.stringify(e3));
    const journal = await pt.evaluate(async () => (await (await fetch('api/activite', { headers: { Authorization: 'Bearer ' + sessionStorage.getItem('ydz_jeton') } })).json()).entrees || []);
    const faux = journal.filter((x) => x.agrege);
    verifier('U7', faux.length === 1 && faux[0].n === 2 && journal.some((x) => x.texte === 'Connexion avec le code PIN'), 'journal : une ligne agrégée « Code PIN refusé (2 fois) », puis la connexion', JSON.stringify(faux.map((x) => x.texte)));
    verifier('U8', entetes['cross-origin-resource-policy'] === 'same-origin' && /camera=\(\)/.test(entetes['permissions-policy'] || '') && !/clipboard/.test(entetes['permissions-policy'] || ''),
      'en-têtes Cross-Origin-Resource-Policy et Permissions-Policy sur la page', `${entetes['cross-origin-resource-policy']} | ${entetes['permissions-policy']}`);
    // aperçu de l'écran de la tour : cadre même origine, toujours permis
    const cadre = await pt.evaluate(() => new Promise((res) => { const f = document.createElement('iframe'); f.src = '/?affichage=1'; f.onload = () => { try { res(Boolean(f.contentDocument && f.contentDocument.body)); } catch { res(false); } }; document.body.appendChild(f); setTimeout(() => res(false), 8000); }));
    verifier('U9', cadre, 'aperçu « Voir l\'écran de la tour » (cadre même origine) : se charge toujours');
    verifier('U10', errs.length === 0, 'aucune erreur de page', errs.join(' | '));
  } catch (ex) {
    verifier('U0', false, 'essai interrompu', ex.message);
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* tant pis */ }
  }
  console.log(echecs.length ? `\n${echecs.length} échec(s)` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

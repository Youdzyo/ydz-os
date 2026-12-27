// Régression 1.0.56 — missions programmées et mémoire des agents sur la page Agents (Playwright + Chromium).
//
//   node securite/regression/1.0.56-programmes-memoire.cjs
//
// L'essai copie src/ dans un dossier temporaire et y lance le démon simulé EN MÉMOIRE sur un port libre (jamais
// « ydzd --sim »), sans mode nuit, avec un cerveau « API en ligne » factice (aucun réseau : rien n'interroge le modèle
// ici) et une mémoire et un programme déjà en place. Parcours sur téléphone (390 px) puis PC (1280 px) : la section
// « Missions programmées » sous la mission d'équipe, l'avertissement de coût, le dernier passage et l'historique, le
// dialogue d'ajout (missions toutes prêtes, heure, jours, alerte), la mise en pause, la modification refusée (moins
// d'une heure d'écart), la suppression ; la mémoire d'un agent et de l'équipe (dialogue, effacement) ; le réglage
// général dans Réglages > Agents ; textes hostiles injectés dans les réponses du démon affichés comme du texte ;
// aucun débordement, cibles de 44 px ; l'écran de la tour et le mode démo.
// Captures : /tmp/claude-0/-home-claude/8265bc49-c243-51a4-b64a-2883052e063d/scratchpad/prog56/ (ou YDZ_CAPTURES).
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.env.YDZ_CAPTURES || '/tmp/claude-0/-home-claude/8265bc49-c243-51a4-b64a-2883052e063d/scratchpad/prog56';
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const XSS = '<img src=x data-xss=1 onerror=window.__xss=1>';
const ATTR = 'zz" data-xssattr=1 x="';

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
from ydz import agents as AG, majydz, paquet, sauvegarde, visiteur
from ydz import config
from ydz.daemon import serve
from ydz.node import Node
from ydz.sim import SimSystem
t = sys.argv[2]
paquet.SAUVEGARDES, paquet.JOURNAL, majydz.DOSSIER = t + "/sv", t + "/paquets.log", t + "/maj"
sauvegarde.DOSSIER_TMP = t + "/sauvegarde-tmp"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
AG.Cerveau.interroger = lambda self, m, r: "La tour va bien : 49 °C."
AG.Agents.ollama_installe = lambda self: True
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
s = SimSystem("forge", sys.argv[1])
n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False))   # sans mode nuit
n.local.open = True                        # simulation : 127.0.0.1 est l'écran (aucun code PIN choisi)
n.state.set("agents_cerveau", {"mode": "online", "modele": "gpt-4o-mini", "online_base": "https://api.exemple.com/v1",
                               "online_cle": "sk-factice-0123456789", "online_actif": True})
ag = n.hub.agents
ids = [a["id"] for a in ag.roster()]
maintenant = time.time()
p = ag.regler_programme({"tache": "Fais le point complet sur la tour.", "heure": "08:00", "notifier": True})["programme"]
with ag.verrou_memoire:
    suivi = ag._suivis()
    suivi[p["id"]] = {"jour": "", "passages": [
        {"quand": int(maintenant - 2 * 86400), "etat": "termine", "resultat": "Tout va bien : 52 °C, aucune alerte."},
        {"quand": int(maintenant - 86400), "etat": "sautee", "resultat": "sautée : une mission était déjà en cours"},
        {"quand": int(maintenant - 3600), "etat": "termine", "resultat": "Tout va bien sur la tour, Justin : 49 °C, processeur à 14 %, aucune alerte. YDZ OS est à jour."}]}
    ag._sale.add("agents_programmes_suivi")
ag.ecrire_differe()
s_t = s.now
for i, (tache, res) in enumerate((("Est-ce que tout va bien sur la tour ?", "Oui : 61 °C, processeur à 35 %."),
                                  ("Vérifie la température.", "La tour est à 49 °C, 12 °C de moins qu'hier soir."))):
    ag.memoriser(ids[0], tache, res, "termine")
ag.memoriser(None, "Fais le point complet sur la tour.", "Tout va bien sur la tour, Justin : 49 °C.", "termine")
ag.ecrire_differe()
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
print(json.dumps({"port": port}), flush=True)
sys.stdin.read()
srv.shutdown()
`;

async function mesurer(p) {
  return p.evaluate(() => {
    const hors = [...document.querySelectorAll('.agents-vue *, .dialogue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.right > innerWidth + 1; }).map((e) => e.className || e.tagName).slice(0, 4);
    return { deborde: document.documentElement.scrollWidth > innerWidth + 1, hors };
  });
}
const cibles = (p, sel) => p.evaluate((s) => [...document.querySelectorAll(s)].filter((e) => e.offsetParent).map((e) => { const r = e.getBoundingClientRect(); return Math.round(Math.min(r.width, r.height)); }), sel);
const SONDE = () => ({ actifs: document.querySelectorAll('[data-xss],[data-xssattr],img[src="x"]').length, xss: window.__xss || 0 });

(async () => {
  fs.mkdirSync(CAPTURES, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-prog56-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const etatAgents = async () => (await fetch(B + '/api/agents')).json();
  const nav = await chromium.launch();
  const errs = [];
  const page = async (largeur, hauteur) => {
    const ctx = await nav.newContext({ viewport: { width: largeur, height: hauteur }, deviceScaleFactor: 2 });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(`${largeur}px : ${x.message}`));
    return p;
  };
  try {
    // ================================================================================= téléphone 390 px
    const p = await page(390, 844);
    await p.goto(B + '/#/agents'); await p.waitForSelector('.ag-progs'); await pause(800);
    const sec = await p.evaluate(() => {
      const s = document.querySelector('.ag-progs');
      const avant = (sel) => { const e = document.querySelector(sel); return e ? Boolean(e.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING) : null; };
      return { titre: s.querySelector('.bloc-titre').textContent, n: s.querySelectorAll('.ag-prog').length, heure: s.querySelector('.ag-prog-heure')?.textContent.trim(),
        jours: s.querySelector('.ag-prog-jours')?.textContent, cout: s.querySelector('.ag-progs-cout')?.textContent || '', apresLanceur: avant('.ag-mission-lanceur'),
        avantScene: Boolean(s.compareDocumentPosition(document.querySelector('.ag-scene')) & Node.DOCUMENT_POSITION_FOLLOWING),
        dernier: s.querySelector('.ag-prog-dernier')?.textContent.replace(/\s+/g, ' ') || '', historique: s.querySelector('[data-action="ag-prog-historique"]')?.textContent.trim() || '',
        alerte: Boolean(s.querySelector('.ag-prog-alerte')), prochain: s.querySelector('.ag-prog-meta')?.textContent || '', equipe: s.querySelector('[data-action="ag-memoire"]')?.textContent.trim() || '' };
    });
    verifier('T1', /Missions programmées/.test(sec.titre) && sec.n === 1 && sec.heure === '08:00' && sec.jours === 'Tous les jours' && sec.apresLanceur && sec.avantScene,
      'section « Missions programmées » sous la mission d\'équipe, avant la scène : heure, jours', JSON.stringify([sec.heure, sec.jours]));
    verifier('T2', /appels payants/.test(sec.cout) && /4/.test(sec.cout), 'cerveau en ligne : chaque passage consomme des appels payants (nombre dit)', sec.cout.trim());
    verifier('T3', /Dernier passage/.test(sec.dernier) && /Terminée/.test(sec.dernier) && /49 °C/.test(sec.dernier) && /Les 3 derniers passages/.test(sec.historique) && sec.alerte && /Prochain passage/.test(sec.prochain),
      'dernier passage (état, date, début du résultat), historique, alerte, prochain passage', sec.dernier.slice(0, 90));
    verifier('T4', /L'équipe se souvient de 1 mission/.test(sec.equipe), 'mémoire de l\'équipe annoncée dans la section', sec.equipe);
    const m1 = await mesurer(p);
    const t1 = await cibles(p, '.ag-progs button:not(.inter)');   // l'interrupteur : 66 × 40 px, zone d'appui agrandie de 6 px (::after)
    verifier('T5', !m1.deborde && m1.hors.length === 0 && Math.min(...t1) >= 44, 'téléphone : aucun débordement, cibles de 44 px au moins', `${Math.min(...t1)} px ${m1.hors.join(',')}`);
    await p.locator('.ag-progs').screenshot({ path: path.join(CAPTURES, 'tel-1-section.png') });
    // historique
    await p.click('[data-action="ag-prog-historique"]');
    await p.waitForSelector('.ag-memoire-dlg');
    const hist = await p.$$eval('.ag-memoire-liste li', (l) => l.map((x) => x.querySelector('.pastille')?.textContent.trim()));
    verifier('T6', hist.join(',') === 'Terminée,Sautée,Terminée', 'les derniers passages, le plus récent d\'abord (sautée comprise)', hist.join(','));
    await p.locator('.dialogue').screenshot({ path: path.join(CAPTURES, 'tel-2-historique.png') });
    await p.click('.dialogue [data-action="fermer"] >> nth=-1'); await pause(300);
    // ajout
    await p.click('[data-action="ag-prog-ajouter"]');
    await p.waitForSelector('.ag-prog-corps');
    const dlg = await p.evaluate(() => ({ prets: document.querySelectorAll('[data-action="ag-prog-prete"]').length, jours: document.querySelectorAll('.ag-jour.actif').length,
      heure: document.querySelector('.ag-prog-corps input[type=time]')?.value, cout: /appels payants/.test(document.querySelector('.ag-prog-corps').textContent) }));
    verifier('T7', dlg.prets === 3 && dlg.jours === 7 && dlg.heure === '08:00' && dlg.cout, 'dialogue d\'ajout : 3 missions toutes prêtes, 7 jours, heure, avertissement de coût', JSON.stringify(dlg));
    await p.click('[data-action="ag-prog-prete"] >> nth=2');
    await p.fill('.ag-prog-corps input[type=time]', '19:30');
    await p.click('[data-action="ag-prog-jour"][data-v="sam"]'); await p.click('[data-action="ag-prog-jour"][data-v="dim"]');
    await p.click('.ag-prog-corps [data-action="ag-prog-notifier"]');
    await pause(200);
    const jt = await p.textContent('.ag-jours-texte');
    const tj = await cibles(p, '.ag-jour, .ag-prog-corps .puce, .dlg-pied .btn');
    const md = await mesurer(p);
    verifier('T8', jt === 'En semaine' && Math.min(...tj) >= 44 && !md.deborde && md.hors.length === 0, 'jours : samedi et dimanche retirés = « En semaine » ; cibles de 44 px, rien ne déborde', `${jt}, ${Math.min(...tj)} px ${md.hors.join(',')}`);
    await p.locator('.dialogue').screenshot({ path: path.join(CAPTURES, 'tel-3-dialogue-ajout.png') });
    await p.click('[data-action="ag-prog-enregistrer"]');
    await p.waitForSelector('.ag-prog-corps', { state: 'detached' }); await pause(400);
    let st = await etatAgents();
    const neuf = st.programmes.find((x) => x.heure === '19:30');
    verifier('T9', st.programmes.length === 2 && neuf && neuf.tache === 'Prépare un résumé de la journée.' && neuf.jours.join(',') === 'lun,mar,mer,jeu,ven' && neuf.notifier === true && neuf.actif === true
      && (await p.$$('.ag-prog')).length === 2, 'enregistré : 19:30 en semaine, alerte, actif ; la liste montre 2 programmes', JSON.stringify(neuf && [neuf.heure, neuf.jours]));
    // modification refusée : moins d'une heure d'écart
    await p.click(`[data-action="ag-prog-modifier"][data-id="${neuf.id}"]`);
    await p.waitForSelector('.ag-prog-corps');
    await p.fill('.ag-prog-corps input[type=time]', '08:30');
    await p.click('[data-action="ag-prog-enregistrer"]'); await pause(600);
    const toastTxt = await p.evaluate(() => document.body.innerText);
    verifier('T10', /au moins une heure/.test(toastTxt) && await p.isVisible('.ag-prog-corps'), '08:30 près de 08:00 : refusé, message clair, le dialogue reste ouvert');
    await p.click('.dialogue [data-action="fermer"] >> nth=0'); await pause(300);
    // pause
    await p.click(`[data-action="ag-prog-actif"][data-id="${neuf.id}"]`); await pause(600);
    st = await etatAgents();
    const pause1 = await p.evaluate((id) => document.querySelector(`[data-cle="ag-prog-${id}"]`)?.textContent || '', neuf.id);
    verifier('T11', st.programmes.find((x) => x.id === neuf.id).actif === false && /En pause/.test(pause1), 'interrupteur : en pause (le service aussi)');
    // suppression
    await p.click(`[data-action="ag-prog-supprimer"][data-id="${neuf.id}"]`);
    await p.waitForSelector('.dialogue [data-action="valider"]'); await p.click('.dialogue [data-action="valider"]'); await pause(700);
    st = await etatAgents();
    verifier('T12', st.programmes.length === 1 && (await p.$$('.ag-prog')).length === 1, 'suppression confirmée : un seul programme');
    // mémoire d'un agent
    const lien = await p.textContent('.ag-carte [data-action="ag-memoire"]');
    verifier('T13', /Se souvient de 2 tâches/.test(lien) && (await p.$$('.ag-carte [data-action="ag-memoire"]')).length === 1, 'carte d\'agent : « Se souvient de 2 tâches » (seulement pour celui qui a des souvenirs)', lien.trim());
    await p.click('.ag-carte [data-action="ag-memoire"]');
    await p.waitForSelector('.ag-memoire-liste');
    const mem = await p.$$eval('.ag-memoire-liste li', (l) => l.map((x) => x.querySelector('.ag-memoire-tache')?.textContent.trim()));
    verifier('T14', mem.length === 2 && mem[0] === 'Vérifie la température.', 'dialogue de la mémoire : les 2 tâches, la plus récente d\'abord', mem.join(' | '));
    await p.locator('.dialogue').screenshot({ path: path.join(CAPTURES, 'tel-4-memoire-agent.png') });
    await p.click('[data-action="ag-memoire-effacer"]');
    // 1.0.73 : deux gestes : la tour refuse le premier (rien n'est effacé), puis le bouton se tient 2 secondes
    const tenir = await (await p.waitForSelector('[data-tenir]')).boundingBox(), garde = Object.keys((await etatAgents()).memoire.agents).length;
    await p.mouse.move(tenir.x + tenir.width / 2, tenir.y + tenir.height / 2); await p.mouse.down(); await pause(2300); await p.mouse.up(); await pause(700);
    st = await etatAgents();
    verifier('T15', garde === 1 && Object.keys(st.memoire.agents).length === 0 && !(await p.$('.ag-carte [data-action="ag-memoire"]')), '« Effacer la mémoire » : vidée (service et carte)');
    await p.screenshot({ path: path.join(CAPTURES, 'tel-5-page.png'), fullPage: true });
    await p.context().close();

    // ================================================================================= textes hostiles (réponses du démon modifiées)
    const h = await page(390, 844);
    const hostile = (j) => {
      for (const pr of j.programmes || []) { pr.tache = XSS + ATTR; pr.heure = '<b>08:00</b>'; pr.jours = [XSS]; pr.passages = [{ quand: 1, etat: XSS, resultat: XSS + ATTR }, { quand: 2, etat: 'termine', resultat: XSS }]; }
      const id = j.equipe?.[0]?.id;
      if (j.memoire && id) { j.memoire.agents = { [id]: [{ quand: 3, tache: XSS + ATTR, resultat: XSS, etat: XSS }] }; j.memoire.equipe = Array.isArray(j.memoire.equipe) ? [{ quand: 4, tache: XSS, resultat: ATTR, etat: 'termine' }] : 1; }
      return j;
    };
    await h.route('**/api/agents', async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const r = await route.fetch(); return route.fulfill({ response: r, json: hostile(await r.json()) });
    });
    await h.route('**/api/etat', async (route) => {
      const r = await route.fetch(); const j = await r.json(); if (j.agents) hostile(j.agents); return route.fulfill({ response: r, json: j });
    });
    await h.goto(B + '/#/agents'); await h.waitForSelector('.ag-prog'); await pause(800);
    await h.click('[data-action="ag-prog-historique"]').catch(() => {}); await pause(300);
    const s1 = await h.evaluate(SONDE);
    await h.click('.dialogue [data-action="fermer"] >> nth=-1').catch(() => {}); await pause(200);
    await h.click('.ag-carte [data-action="ag-memoire"]'); await h.waitForSelector('.ag-memoire-liste'); await pause(200);
    const s2 = await h.evaluate(SONDE);
    const visible = await h.evaluate(() => document.querySelector('.ag-memoire-liste').textContent);
    await h.click('.dialogue [data-action="fermer"] >> nth=-1'); await pause(200);
    await h.click(`[data-action="ag-prog-modifier"]`); await h.waitForSelector('.ag-prog-corps'); await pause(200);
    const s3 = await h.evaluate(SONDE);
    const heureDlg = await h.inputValue('.ag-prog-corps input[type=time]');
    verifier('X1', s1.actifs === 0 && s2.actifs === 0 && s3.actifs === 0 && !s1.xss && !s2.xss && !s3.xss && visible.includes('<img src=x') && heureDlg === '08:00',
      'textes hostiles (tâche, heure, jours, états, résultats, mémoire) : affichés comme du texte, aucune balise ni attribut créés', JSON.stringify([s1, s2, s3, heureDlg]));
    await h.context().close();

    // ================================================================================= PC 1280 px
    const pc = await page(1280, 900);
    await fetch(B + '/api/agents', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'programme_regler', tache: 'Y a-t-il quelque chose à corriger ou à mettre à jour ?', heure: '21:15', jours: ['lun', 'mer', 'ven'] }) });
    await pc.goto(B + '/#/agents'); await pc.waitForSelector('.ag-progs'); await pause(800);
    const mpc = await mesurer(pc);
    const col = await pc.evaluate(() => getComputedStyle(document.querySelector('.ag-progs-liste')).gridTemplateColumns.split(' ').length);
    verifier('C1', !mpc.deborde && mpc.hors.length === 0 && col >= 2, 'PC 1280 px : programmes sur plusieurs colonnes, aucun débordement', `${col} colonnes`);
    await pc.locator('.ag-progs').screenshot({ path: path.join(CAPTURES, 'pc-1-section.png') });
    await pc.click('[data-action="ag-prog-ajouter"]'); await pc.waitForSelector('.ag-prog-corps'); await pause(300);
    await pc.screenshot({ path: path.join(CAPTURES, 'pc-2-dialogue-ajout.png') });
    await pc.click('.dialogue [data-action="fermer"] >> nth=0'); await pause(200);
    await pc.click('.ag-progs [data-action="ag-memoire"]'); await pc.waitForSelector('.ag-memoire-liste'); await pause(200);
    await pc.screenshot({ path: path.join(CAPTURES, 'pc-3-memoire-equipe.png') });
    await pc.click('.dialogue [data-action="fermer"] >> nth=-1'); await pause(200);
    // réglage général : Réglages > Agents
    await pc.goto(B + '/#/reglages/agents'); await pc.waitForSelector('[data-cle="ag-memoire-reg"]'); await pause(500);
    const reg1 = await pc.textContent('[data-cle="ag-memoire-reg"]');
    await pc.click('[data-action="me-actif"]'); await pause(700);
    st = await etatAgents();
    const reg2 = await pc.textContent('[data-cle="ag-memoire-reg"]');
    verifier('C2', /Mémoire des agents/.test(reg1) && /1 souvenir/.test(reg1) && st.memoire.actif === false && /Coupée/.test(reg2),
      'Réglages > Agents : « Mémoire des agents » (activée par défaut), l\'interrupteur la coupe', reg2.replace(/\s+/g, ' ').slice(0, 80));
    await pc.locator('[data-cle="ag-memoire-reg"]').screenshot({ path: path.join(CAPTURES, 'pc-4-reglage-memoire.png') });
    await pc.click('[data-action="me-actif"]'); await pause(500);
    await pc.context().close();

    // ================================================================================= écran de la tour
    const tour = await page(1280, 720);
    await tour.goto(B + '/?affichage=1#/agents'); await pause(2500);
    await tour.screenshot({ path: path.join(CAPTURES, 'tour-agents.png') });
    verifier('E1', !errs.some((e) => e.startsWith('1280px')), 'écran de la tour (?affichage=1) : aucune erreur de page');
    await tour.context().close();

    // ================================================================================= mode démo
    const d = await page(390, 844);
    await d.goto(B + '/?demo=1#/agents'); await d.waitForSelector('.ag-progs'); await pause(900);
    const dm = await d.evaluate(() => ({ n: document.querySelectorAll('.ag-prog').length, txt: document.querySelector('.ag-prog')?.textContent || '', mem: document.querySelector('.ag-carte [data-action="ag-memoire"]')?.textContent || '' }));
    verifier('Z1', dm.n === 1 && /Fais le point complet/.test(dm.txt) && /Se souvient de 2 tâches/.test(dm.mem), 'démo : une mission programmée d\'exemple et une mémoire d\'exemple', dm.mem.trim());
    await d.click('[data-action="ag-prog-ajouter"]'); await d.waitForSelector('.ag-prog-corps');
    await d.fill('.ag-prog-corps textarea', 'Point du soir'); await d.fill('.ag-prog-corps input[type=time]', '20:00');
    await d.click('[data-action="ag-prog-enregistrer"]'); await pause(800);
    verifier('Z2', (await d.$$('.ag-prog')).length === 2, 'démo : on peut en programmer une autre');
    await d.locator('.ag-progs').screenshot({ path: path.join(CAPTURES, 'demo-section.png') });
    await d.context().close();

    verifier('Z3', errs.length === 0, 'aucune erreur de page (téléphone, PC, écran de la tour, démo)', errs.join(' | '));
  } finally {
    await nav.close();
    service.kill();
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch { /* tant pis */ }
  }
  console.log(echecs.length ? `\n${echecs.length} échec(s)` : '\nTout passe');
  process.exit(echecs.length ? 1 : 0);
})();

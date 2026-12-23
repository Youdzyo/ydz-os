// Régression 1.0.64 — rapports et historique : graphiques sur 12 mois, rapport de la semaine, vue d'impression, CSV,
// journal des alertes.
//
//   node securite/regression/1.0.64-rapports.cjs [dossier des captures]
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.63-quotidien.cjs), jamais ydzd --sim ; nuit et rapport
// du matin coupés, assistant marqué « fait ». L'écran de la tour passe par le vrai chemin du kiosque (billet, cookie).
// Vérifie :
//   * page Rapports (démonstration) à 390 px et sur PC : 5 graphiques SVG, titre, légende, valeur au toucher, tableau de
//     repli, comparaison avec le même mois de l'an dernier, rien ne déborde ; état vide honnête (moins de 2 mois) ;
//   * rapport de la semaine (390 px) et son aperçu du lundi dans le rapport du matin ;
//   * vue d'impression (media « print ») : fond clair, ni menu ni bouton, en-tête d'impression, graphiques gardés ;
//   * « Enregistrer en PDF » absent sur l'écran de la tour (vrai kiosque, et démonstration ?ecran_tour=1) ;
//   * CSV : contenu (en-tête, séparateur, lignes) et neutralisation des formules ;
//   * journal des alertes (vrai démon) : filtres gravité, type, période, recherche, pagination, texte hostile échappé ;
//   * aucune erreur de page.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.argv[2] || '';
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
h = n.hub
for i in range(40):
    h.alerte("temperature", "warn", "Pi One chauffe : %d °C" % (75 + i % 4), ui=False)
for i in range(6):
    h.alerte("temperature", "crit", "Pi One chauffe : 8%d °C" % i, ui=False)
h.alerte("app", "warn", "Appareil " + sys.argv[3], ui=False)
h.alerte("sauvegarde", "info", "Sauvegarde vers le PC réussie", ui=False)
# A64-08 : une alerte de 60 jours (période « 90 jours » seulement) ; le type « reseau » n'est pas réglable : « Autre »
h.journal_alertes.relayer({"type": "disque", "niveau": "warn", "texte": "Il y a 60 jours", "heure": int(s.now()) - 60 * 86400})
h.alerte("reseau", "crit", "Internet est coupé.", ui=False)
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
sys.stdin.read()
srv.shutdown()
`;

async function capture(p, nom, o = {}) {
  if (!CAPTURES) return;
  fs.mkdirSync(CAPTURES, { recursive: true });
  await p.screenshot({ path: path.join(CAPTURES, nom), ...o });
}
/** Capture de toute la page : la scène défile en interne, la fenêtre est agrandie à sa hauteur le temps de la capture. */
async function captureLongue(p, nom, largeur) {
  if (!CAPTURES) return;
  const h = await p.evaluate(() => { const s = document.querySelector('.scene'); return Math.min(6000, (s?.scrollHeight || 900) + 120); });
  const avant = p.viewportSize();
  await p.setViewportSize({ width: largeur, height: h });
  await pause(300);
  await capture(p, nom);
  await p.setViewportSize(avant);
}
const deborde = (larg) => [...document.querySelectorAll('.scene *')].filter((e) => { const b = e.getBoundingClientRect(); return b.width && b.right > larg + 1 && !e.closest('.visuel-cache') && !e.closest('.rm-mois'); }).map((e) => e.className?.baseVal ?? e.className).slice(0, 5);

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-rapports64-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp, XSS], { stdio: ['pipe', 'pipe', 'inherit'] });
  const info = await new Promise((res, rej) => {
    readline.createInterface({ input: service.stdout }).once('line', (l) => res(JSON.parse(l)));
    setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000);
  });
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const billet = async () => (await (await fetch(B + '/api/ecran/billet', { method: 'POST', headers: ECRAN, body: '{}' })).json()).billet;
  const nav = await chromium.launch();
  const errs = [];
  const contexte = async (o = {}) => {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, acceptDownloads: true, ...o });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    return ctx;
  };
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const pret = (p) => p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 15000 });
  try {
    // ============================================================== 1. graphiques à 390 px (démonstration)
    let ctx = await contexte(TEL);
    let p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('téléphone : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal#/rapport`);
    await pret(p);
    await p.waitForSelector('.rg-grille .rg', { timeout: 10000 });
    await pause(400);
    let r = await p.evaluate((f) => ({
      graphes: [...document.querySelectorAll('.rg')].map((g) => g.dataset.graphe),
      titres: [...document.querySelectorAll('.rg svg[role="img"]')].every((s) => { const id = s.getAttribute('aria-labelledby'); return id && document.getElementById(id)?.textContent.trim(); }),
      tables: [...document.querySelectorAll('.rg table.visuel-cache tbody tr')].length,
      ref: !!document.querySelector('[data-graphe="donnees"] .rg-reference'),
      large: document.documentElement.scrollWidth, deb: (new Function(`return (${f})`)())(390),
      an: [...document.querySelectorAll('.rm-cmp-an')].map((x) => x.textContent.trim()).slice(0, 2),
      pdf: !!document.querySelector('[data-action="rm-imprimer"]'), csv: !!document.querySelector('[data-action="rm-csv"]'),
      anime: [...document.querySelectorAll('.rg, .rg *')].some((e) => { const c = getComputedStyle(e); return c.animationName !== 'none' && c.animationIterationCount === 'infinite'; }),
    }), deborde.toString());
    verifier('G1', r.graphes.join() === 'temp,donnees,fonctionnement,sauvegardes,alertes' && r.titres && r.tables === 5 * 13 && r.ref,
      'téléphone : 5 graphiques (température, 4G avec ligne du forfait, fonctionnement, sauvegardes, alertes), titrés, tableau de repli (13 mois)', JSON.stringify({ g: r.graphes, t: r.tables }));
    verifier('G2', r.large <= 390 && !r.deb.length && !r.anime, 'téléphone : rien ne déborde, aucune animation continue', JSON.stringify(r.deb));
    verifier('G3', r.an.length > 0 && r.an.every((t) => /\d{4}/.test(t)) && r.pdf && r.csv,
      'comparaison avec le même mois de l\'an dernier affichée ; boutons « Enregistrer en PDF » et CSV', JSON.stringify(r.an));
    await p.evaluate(() => document.querySelector('.rm-section')?.scrollIntoView());
    await pause(200);
    await capture(p, 'graphiques-telephone.png');
    const avant = await p.textContent('[data-graphe="donnees"] .rg-lecture');
    await p.tap('[data-graphe="donnees"] .rg-cible[data-i="2"]');
    await pause(300);
    r = await p.evaluate(() => ({ l: document.querySelector('[data-graphe="donnees"] .rg-lecture').textContent, actif: document.querySelector('[data-graphe="donnees"] .rg-cible.actif')?.dataset.i,
      title: document.querySelector('[data-graphe="donnees"] .rg-cible[data-i="2"]').getAttribute('title') }));
    verifier('G4', r.l !== avant && /Go/.test(r.l) && r.actif === '2' && r.title === r.l, 'toucher une colonne : sa valeur est lue sous le graphique (et en info-bulle au survol)', r.l);
    await captureLongue(p, 'rapport-mois-telephone-complet.png', 390);
    await ctx.close();

    // ============================================================== 2. PC
    ctx = await contexte();
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('PC : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal#/rapport`);
    await pret(p);
    await p.waitForSelector('.rg-grille .rg', { timeout: 10000 });
    await pause(300);
    r = await p.evaluate(() => { const g = [...document.querySelectorAll('.rg')].map((x) => x.getBoundingClientRect()); return { cols: new Set(g.map((b) => Math.round(b.left))).size, large: document.documentElement.scrollWidth }; });
    verifier('G5', r.cols === 2 && r.large <= 1280, 'PC : graphiques sur deux colonnes', JSON.stringify(r));
    await p.evaluate(() => document.querySelector('.rm-section')?.scrollIntoView());
    await pause(200);
    await capture(p, 'graphiques-pc.png');

    // CSV
    const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 8000 }), p.click('[data-action="rm-csv"]')]);
    const csv = fs.readFileSync(await dl.path(), 'utf8');
    const lignes = csv.replace(/^﻿/, '').trim().split('\r\n');
    verifier('C1', csv.charCodeAt(0) === 0xfeff && /^Mois;En cours;Fonctionnement \(%\)/.test(lignes[0]) && lignes.length === 14 && /\.csv$/.test(dl.suggestedFilename())
      && lignes[13].split(';')[1] === 'oui' && /,/.test(lignes[1]),
      'CSV : en-tête, séparateur « ; », virgule décimale, 13 mois (le dernier « en cours »)', `${lignes.length} lignes, ${dl.suggestedFilename()}`);
    r = await p.evaluate(async () => {
      const m = await import('/js/graphes-rapport.js');
      return ['=1+1', '+33 6', '-2+3', '@SOMME(A1)', '\t=x', 'a;b', 'x"y', 'normal', 12.5, null].map(m.celluleCsv);
    });
    const n5 = await p.evaluate(async () => (await import('/js/graphes-rapport.js')).ligneCsv(['-5', '-2,5', -5, -2.5, '-5+1', '-', '-5;=A1', '-5 °C']));
    verifier('A64-12', n5 === '-5;-2,5;-5;-2,5;\'-5+1;\'-;"\'-5;=A1";\'-5 °C', 'CSV : un nombre négatif reste un nombre ; tout le reste qui commence par « - » est toujours neutralisé', n5);
    verifier('C2', JSON.stringify(r) === JSON.stringify(["'=1+1", "'+33 6", "'-2+3", "'@SOMME(A1)", "'\t=x", '"a;b"', '"x""y"', 'normal', '12,5', '']),
      'CSV : cellules commençant par = + - @ (ou tabulation) neutralisées, guillemets et « ; » protégés', JSON.stringify(r));

    // ============================================================== 3. impression (A4)
    await p.setViewportSize({ width: 794, height: 1123 });
    await p.emulateMedia({ media: 'print' });
    await pause(300);
    r = await p.evaluate(() => {
      const vis = (s) => { const e = document.querySelector(s); return !!e && getComputedStyle(e).display !== 'none' && e.getBoundingClientRect().height > 0; };
      return { rail: vis('.rail'), entete: vis('.scene > .entete'), actions: vis('.rm-actions'), puces: vis('.rm-mois'), tete: vis('.rm-impr-tete'), graphes: document.querySelectorAll('.rg svg').length && vis('.rg svg'),
        fond: getComputedStyle(document.body).backgroundColor, texte: getComputedStyle(document.querySelector('.rm-tete h2')).color };
    });
    verifier('P1', !r.rail && !r.entete && !r.actions && !r.puces && r.tete && r.graphes && r.fond === 'rgb(255, 255, 255)' && r.texte !== 'rgb(245, 239, 232)',
      'impression : fond blanc, texte foncé, ni menu, ni en-tête, ni boutons, en-tête d\'impression et graphiques gardés', JSON.stringify(r));
    await capture(p, 'impression-a4.png', { fullPage: true });
    const pdf = await p.pdf({ format: 'A4', printBackground: true });
    const pages = (pdf.toString('latin1').match(/\/Type\s*\/Page[^s]/g) || []).length;
    verifier('P2', pdf.length > 10000 && pages >= 1 && pages <= 4, 'PDF A4 produit par le navigateur (1 à 4 pages)', `${pages} page(s), ${pdf.length} octets`);
    if (CAPTURES) fs.writeFileSync(path.join(CAPTURES, 'rapport-mois.pdf'), pdf);
    await p.emulateMedia({ media: 'screen' });
    await ctx.close();

    // état vide
    ctx = await contexte(TEL);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('vide : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal&rapport_vide=1#/rapport`);
    await pret(p);
    await p.waitForSelector('.rm-grille', { timeout: 10000 });
    r = await p.evaluate(() => ({ vide: document.querySelector('.rg-vide')?.textContent || '', g: document.querySelectorAll('.rg').length, an: document.querySelectorAll('.rm-cmp-an').length }));
    verifier('G6', /se rempliront au fil des mois/.test(r.vide) && r.g === 0 && r.an === 0, 'moins de 2 mois : état vide honnête, aucune comparaison inventée', JSON.stringify(r));
    await ctx.close();

    // ============================================================== 4. rapport de la semaine (390 px), aperçu du lundi
    ctx = await contexte(TEL);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('semaine : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal#/rapport/semaine`);
    await pret(p);
    await p.waitForSelector('[data-cle="rm-grille-semaine"] .rm-tuile', { timeout: 10000 });
    await p.tap('.rm-mois .puce-mois:nth-child(2)');
    await pause(300);
    r = await p.evaluate((f) => ({ n: document.querySelectorAll('.rm-tuile').length, rappels: !!document.querySelector('[data-cle="rm-rappels"]'), titre: document.querySelector('.rm-tete h2')?.textContent,
      cmp: document.querySelectorAll('.rm-cmp').length, large: document.documentElement.scrollWidth, deb: (new Function(`return (${f})`)())(390),
      onglet: document.querySelector('.rm-onglets .segments a.actif')?.textContent }), deborde.toString());
    verifier('S1', r.n === 7 && r.rappels && /^Semaine du \d/.test(r.titre) && r.cmp >= 5 && r.large <= 390 && !r.deb.length && r.onglet === 'Semaine',
      'semaine (390 px) : 7 tuiles (rappels compris), comparées à la semaine d\'avant, rien ne déborde', JSON.stringify(r));
    await capture(p, 'rapport-semaine-telephone.png');
    await ctx.close();
    ctx = await contexte(TEL);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('matin : ' + x.message));
    await p.goto(`${B}/?demo=1&mode=normal&matin=1&semaine=1`);
    await pret(p);
    await p.waitForSelector('.dlg-matin', { timeout: 8000 });
    r = await p.evaluate(() => document.querySelector('[data-cle="mb-matin-semaine"]')?.innerText || '');
    verifier('S2', /Rapport de la semaine/.test(r) && /Fonctionnement/.test(r) && /Voir le rapport de la semaine/.test(r), 'rapport du matin du lundi : aperçu de la semaine', r.slice(0, 120).replace(/\n/g, ' | '));
    await ctx.close();

    // ============================================================== 5. écran de la tour : pas de PDF
    ctx = await contexte({ viewport: { width: 1280, height: 720 } });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('tour : ' + x.message));
    await p.goto(`${B}/?billet=${await billet()}#/rapport`);
    await pret(p);
    await p.waitForSelector('.rm-actions', { timeout: 10000 });
    r = await p.evaluate(() => ({ pdf: !!document.querySelector('[data-action="rm-imprimer"]'), csv: !!document.querySelector('[data-action="rm-csv"]'), vide: !!document.querySelector('.rg-vide') }));
    const ctx2 = await contexte(TEL);
    const p2 = await ctx2.newPage();
    await p2.goto(`${B}/?demo=1&mode=normal&ecran_tour=1#/rapport`);
    await pret(p2);
    await p2.waitForSelector('.rm-actions', { timeout: 10000 });
    const r2 = await p2.evaluate(() => !!document.querySelector('[data-action="rm-imprimer"]'));
    verifier('T1', !r.pdf && r.csv && r.vide && !r2, 'écran de la tour (vrai kiosque, et démonstration) : pas de bouton « Enregistrer en PDF » ; CSV présent ; vrai démon neuf : état vide', JSON.stringify(r));
    await ctx2.close();

    // ============================================================== 6. journal des alertes (vrai démon, texte hostile)
    await p.goto(`${B}/#/alertes`);
    await p.waitForSelector('.al-liste .al-ligne', { timeout: 10000 });
    await pause(300);
    r = await p.evaluate(() => ({ n: document.querySelectorAll('.al-ligne').length, compte: document.querySelector('.al-compte').textContent, pages: !!document.querySelector('.al-pages'),
      xss: !!window.__xss || !!document.querySelector('[data-xss]'), texte: [...document.querySelectorAll('.al-texte')].map((x) => x.textContent).find((t) => t.includes('<img')) || '' }));
    verifier('J1', r.n === 25 && /^49 alertes$/.test(r.compte) && r.pages && !r.xss && r.texte.includes('onerror'),
      'journal (vrai démon) : 25 par page sur 49, texte hostile affiché comme du texte, rien d\'injecté', JSON.stringify(r).slice(0, 200));
    await p.click('[data-action="al-gravite"][data-v="crit"]');
    await pause(700);
    r = await p.evaluate(() => ({ n: document.querySelectorAll('.al-ligne').length, crit: document.querySelectorAll('.al-ligne.crit').length, pages: !!document.querySelector('.al-pages') }));
    verifier('J2', r.n === 7 && r.crit === 7 && !r.pages, 'filtre « Critiques » : les 7 critiques, sans pagination', JSON.stringify(r));
    await p.click('[data-action="al-gravite"][data-v="tout"]');
    await pause(500);
    await p.click('[data-action="al-page"][data-p="1"]');
    await pause(700);
    r = await p.evaluate(() => ({ n: document.querySelectorAll('.al-ligne').length, txt: document.querySelector('.al-pages > span')?.textContent }));
    verifier('J3', r.n === 24 && r.txt === '26–49 sur 49', 'pagination : page 2 (26 à 49)', JSON.stringify(r));
    await p.fill('[data-champ="q"]', 'temperature 82');
    await pause(150);
    await p.fill('[data-champ="q"]', 'chauffe : 82');
    await pause(900);
    r = await p.evaluate(() => [...document.querySelectorAll('.al-texte')].map((x) => x.textContent));
    verifier('J4', r.length === 1 && r[0] === 'Pi One chauffe : 82 °C', 'recherche de texte (sous-chaîne, page remise à 1)', JSON.stringify(r));
    await p.fill('[data-champ="q"]', '');
    await pause(700);
    await p.selectOption('[data-fin="al-type"]', 'sauvegarde');
    await pause(700);
    r = await p.evaluate(() => [...document.querySelectorAll('.al-texte')].map((x) => x.textContent));
    verifier('J5', r.length === 1 && /Sauvegarde/.test(r[0]), 'filtre par type (liste tirée de notifs.TYPES)', JSON.stringify(r));
    await p.click('[data-action="al-periode"][data-v="jour"]');
    await pause(600);
    r = await p.evaluate(() => document.querySelectorAll('.al-ligne').length);
    verifier('J6', r === 1, 'période « Aujourd\'hui »', r);
    await ctx.close();

    // A64-08 : la tour ne répond plus pendant une recherche : une tentative, puis un message et « Réessayer »
    ctx = await contexte({ viewport: { width: 1280, height: 720 } });
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('panne : ' + x.message));
    let panne = false, demandes = 0;
    await p.route('**/api/alertes?*', (route) => { demandes += 1; return panne ? route.abort() : route.continue(); });
    await p.goto(`${B}/?billet=${await billet()}#/alertes`);
    await pret(p);
    await p.waitForSelector('.al-liste .al-ligne', { timeout: 10000 });
    panne = true; demandes = 0;
    await p.fill('[data-champ="q"]', 'chauffe : 82');
    await pause(8000);                                    // la relecture générale (toutes les 5 s) passe aussi par là
    const pendant = demandes;
    r = await p.evaluate(() => ({ msg: document.querySelector('.al-erreur')?.innerText || '', btn: !!document.querySelector('[data-action="al-reessayer"]'), liste: !!document.querySelector('.al-liste'), q: document.querySelector('[data-champ="q"]').value }));
    await p.click('[data-action="al-reessayer"]');
    await pause(1200);
    const apresClic = demandes;
    panne = false;
    await p.click('[data-action="al-reessayer"]');
    await p.waitForSelector('.al-liste .al-ligne', { timeout: 8000 });
    const t8 = await p.evaluate(() => ({ l: [...document.querySelectorAll('.al-texte')].map((x) => x.textContent), err: !!document.querySelector('.al-erreur') }));
    verifier('A64-08', pendant === 1 && apresClic === 2 && r.btn && !r.liste && /indisponible/.test(r.msg) && /Réessayer/.test(r.msg) && r.q === 'chauffe : 82'
      && t8.l.length === 1 && t8.l[0] === 'Pi One chauffe : 82 °C' && !t8.err,
      'tour injoignable 8 s avec une recherche tapée : UNE requête, message et bouton ; « Réessayer » : une seule de plus ; tour revenue : la recherche aboutit', JSON.stringify({ pendant, apresClic, ...r }));
    await p.fill('[data-champ="q"]', '');
    await pause(700);
    await p.selectOption('[data-fin="al-type"]', 'autre');
    await pause(700);
    const autres = await p.evaluate(() => [...document.querySelectorAll('.al-texte')].map((x) => x.textContent));
    await p.selectOption('[data-fin="al-type"]', 'tout');
    await p.click('[data-action="al-periode"][data-v="tout"]');
    await pause(700);
    const longue = await p.evaluate(() => [...document.querySelectorAll('.al-texte')].map((x) => x.textContent).includes('Il y a 60 jours')
      || document.querySelector('.al-compte').textContent);
    verifier('A64-08b', autres.length === 1 && autres[0] === 'Internet est coupé.' && longue === '50 alertes',
      'filtre « Autre » (Internet, agenda…) et période « 90 jours » : l\'alerte de 60 jours est comptée', JSON.stringify({ autres, longue }));
    await ctx.close();

    // captures du journal filtré (démonstration : données d'exemple propres)
    for (const [nom, o, larg] of [['journal-alertes-telephone.png', TEL, 390], ['journal-alertes-pc.png', {}, 1280]]) {
      ctx = await contexte(o);
      p = await ctx.newPage();
      p.on('pageerror', (x) => errs.push('journal démo : ' + x.message));
      await p.goto(`${B}/?demo=1&mode=normal#/alertes`);
      await pret(p);
      await p.waitForSelector('.al-liste .al-ligne', { timeout: 10000 });
      await p.click('[data-action="al-gravite"][data-v="warn"]');
      await pause(700);
      r = await p.evaluate((f) => ({ large: document.documentElement.scrollWidth, deb: (new Function(`return (${f})`)())(innerWidth), n: document.querySelectorAll('.al-ligne.warn').length, autres: document.querySelectorAll('.al-ligne:not(.warn)').length }), deborde.toString());
      await p.evaluate(() => document.querySelector('.scene')?.scrollTo(0, 0));
      await pause(200);
      verifier(larg === 390 ? 'J7' : 'J8', r.large <= larg && !r.deb.length && r.n > 0 && !r.autres, `journal filtré (« Attention ») à ${larg} px : rien ne déborde`, JSON.stringify(r));
      await capture(p, nom);
      await ctx.close();
    }
    verifier('E1', errs.length === 0, 'aucune erreur de page', errs.slice(0, 3).join(' | '));
  } catch (e) {
    console.error(e);
    echecs.push('exception');
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length} échec(s)${echecs.length ? ' : ' + echecs.join(', ') : ''}`);
  process.exit(echecs.length ? 1 : 0);
})();

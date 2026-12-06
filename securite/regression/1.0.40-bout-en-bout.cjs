// Régression 1.0.40 — essai de bout en bout : le VRAI service en simulation, la vraie interface (Playwright + Chromium).
//
//   1. copier src/ dans un dossier temporaire (l'essai modifie le fichier VERSION de la COPIE, jamais celui du dépôt) :
//        cp -r src /tmp/ydz-sim && echo 1.0.40 > /tmp/ydz-sim/VERSION
//   2. lancer le service simulé :   python3 /tmp/ydz-sim/bin/ydzd --sim --sim-port 8792 &
//   3. lancer l'essai :             node securite/regression/1.0.40-bout-en-bout.cjs /tmp/ydz-sim/VERSION [dossier des captures]
//
// Vérifie : le personnage de chaque agent (API et sélecteur de l'interface), les valeurs refusées, un nom avec
// demi-codet isolé, et l'écran de la tour qui se recharge tout seul quand la version change — jamais sans ping réussi.
const { chromium } = require('playwright');
const fs = require('fs');
const B = 'http://127.0.0.1:8792';
const VERSION = process.argv[2];                         // le fichier VERSION de la copie
const QA = (process.argv[3] || require('os').tmpdir()).replace(/\/?$/, '/');
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const res = []; let echec = false;
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echec = true; };
(async () => {
  const b = await chromium.launch(); const errs = [];
  const ctx = await b.newContext({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2 });
  await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
  const p = await ctx.newPage();
  p.on('pageerror', (x) => errs.push('PAGEERROR ' + x.message)); p.on('console', (m) => { if (m.type() === 'error' && !/status of (409|400)/.test(m.text())) errs.push(m.text()); });
  await p.goto(B + '/'); await p.waitForTimeout(1500);
  const local = await p.evaluate(async () => { const a = await import('/js/api.js'); try { await a.agir('/api/affichage', { nuit_actif: false }); } catch {} return a.session.auth.local === true && !a.session.demo; });
  verifier('R0', local, 'vrai service (pas la démonstration), session locale');

  // --- API : personnage de chaque agent ---
  const api = (corps) => p.evaluate(async (c) => { const a = await import('/js/api.js'); try { return await a.agir('/api/agents', c); } catch (e) { return { erreur: e.message, statut: e.statut }; } }, corps);
  const lire = () => p.evaluate(async () => { const a = await import('/js/api.js'); return a.lire('/api/agents'); });
  let eq = (await lire()).equipe;
  verifier('R1', eq.length >= 3 && eq.every((a) => Number.isInteger(a.perso?.sprite) && a.perso.sprite !== 20) && new Set(eq.map((a) => a.perso.sprite)).size === eq.length,
    'chaque agent a son personnage, tous différents', eq.map((a) => `${a.nom}:${a.perso?.sprite}`).join(' '));
  const id = eq[1].id;
  await api({ action: 'configurer', id, perso: { sprite: 5 } });
  const apres5 = (await lire()).equipe[1].perso.sprite;
  for (const m of [20, true, 5.5, '7', 24, -1, null]) await api({ action: 'configurer', id, perso: { sprite: m } });
  const apresMauvais = (await lire()).equipe[1].perso.sprite;
  verifier('R2', apres5 === 5 && apresMauvais === 5, 'le personnage choisi est enregistré ; celui du patron et les valeurs fausses sont refusés', `${apres5}, puis ${apresMauvais}`);
  // un nom avec un demi-codet UTF-16 isolé, envoyé sous sa forme échappée dans le JSON (corps écrit à la main) :
  // refusé à l'entrée (400) ; un JSON démesurément imbriqué aussi ; et /api/etat répond toujours
  const brut = await p.evaluate(async (ident) => {
    const bs = String.fromCharCode(92);
    const corps = '{"action":"configurer","id":"' + ident + '","nom":"Lu' + bs + 'ud800na"}';
    const r = await fetch('/api/agents', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: corps });
    const profond = await fetch('/api/agents', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '['.repeat(30000) });
    const bon = await fetch('/api/agents', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'configurer', id: ident, nom: 'Luna' }) });
    const e = await fetch('/api/etat', { cache: 'no-store' }); const etat = await e.json();
    return { demiCodet: r.status, profond: profond.status, bon: bon.status, etat: e.status, noms: etat.agents.equipe.map((a) => a.nom) };
  }, id);
  verifier('R3', brut.demiCodet === 400 && brut.profond === 400 && brut.bon === 200 && brut.etat === 200 && brut.noms.includes('Luna'), 'demi-codet isolé ou JSON trop imbriqué : refusés (400) ; le service et /api/etat répondent toujours', JSON.stringify(brut));
  let n = 0; for (let i = 0; i < 6; i++) { const r = await api({ action: 'creer', nom: 'Agent' }); if (r.agent) n++; }
  eq = (await lire()).equipe;
  verifier('R4', eq.length === 6 && new Set(eq.map((a) => a.perso.sprite)).size === 6 && !eq.some((a) => a.perso.sprite === 20), 'six agents au plus, six personnages différents, jamais celui du patron', eq.map((a) => a.perso.sprite).join(' '));

  // --- interface : le sélecteur de personnage ---
  await p.evaluate(async () => { const a = await import('/js/api.js'); try { await a.agir('/api/agents', { action: 'bureaux', theme: 'jour' }); } catch {} });
  await p.goto(B + '/#/agents'); await p.waitForTimeout(2500);
  const boutons = await p.$$('[data-action="ag-perso"]'); await boutons[2].click(); await p.waitForTimeout(1500);
  const choix = await p.$$('.ag-perso-choix');
  const titres = await p.$$eval('.ag-perso-choix', (els) => els.map((e) => e.getAttribute('title')));
  verifier('R5', choix.length === 23 && !titres.includes('Chapeau'), 'le sélecteur propose 23 personnages (le patron n\'y est pas)', String(choix.length));
  await p.screenshot({ path: QA + 'r40_selecteur.png' });
  await p.click('.ag-perso-choix[title="Rousse"]'); await p.waitForTimeout(600);
  await p.screenshot({ path: QA + 'r40_selecteur_choisi.png' });
  await p.click('[data-action="ag-enregistrer"]'); await p.waitForTimeout(1500);
  eq = (await lire()).equipe;
  const rousse = await p.evaluate(async () => { const m = await import('/js/bureaux.js'); return m.PERSONNAGES.find((x) => x.nom === 'Rousse').id; });
  verifier('R6', eq[2].perso.sprite === rousse, 'choisir « Rousse » dans l\'interface l\'enregistre dans le service', `${eq[2].nom} : ${eq[2].perso.sprite}`);
  await p.screenshot({ path: QA + 'r40_agents.png' });

  // --- la scène des Bureaux en haut de la page Agents : une seule, animée, agrandie puis réduite sans être recréée ---
  await p.waitForTimeout(2500);
  const mesure = () => p.evaluate(() => { const s = document.querySelector('.ag-scene'), r = s?.getBoundingClientRect(); return { nb: document.querySelectorAll('.ag-scene canvas').length, l: Math.round(r?.width || 0), h: Math.round(r?.height || 0), plein: !!s?.classList.contains('plein'), deborde: document.documentElement.scrollWidth - innerWidth }; });
  const empreinte = () => p.evaluate(() => { const c = document.querySelector('.ag-scene canvas'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let h = 0; for (let i = 0; i < d.length; i += 97) h = (h * 31 + d[i]) >>> 0; return h; });
  const s0 = await mesure(); const e1 = await empreinte(); await p.waitForTimeout(4000); const e2 = await empreinte();
  await p.evaluate(() => { window.__toile = document.querySelector('.ag-scene canvas'); });
  await p.click('[data-action="ag-plein"]'); await p.waitForTimeout(900); const s1 = await mesure();
  await p.screenshot({ path: QA + 'r40_scene_plein.png' });
  await p.keyboard.press('Escape'); await p.waitForTimeout(900); const s2 = await mesure();
  await p.click('[data-action="ag-plein"]'); await p.waitForTimeout(400);
  await p.evaluate(() => { location.hash = '#/apps'; }); await p.waitForTimeout(900);
  const hors = await p.evaluate(() => document.querySelectorAll('.ag-scene, .bureaux-canvas').length);
  await p.evaluate(() => { location.hash = '#/agents'; }); await p.waitForTimeout(1800); const s3 = await mesure();
  const memeToile = await p.evaluate(() => window.__toile === document.querySelector('.ag-scene canvas'));
  verifier('RD', s0.nb === 1 && Math.abs(s0.l / s0.h - 1.5) < 0.02 && s0.deborde <= 0 && e1 !== e2, 'page Agents : la scène des Bureaux est là, aux proportions du décor, et elle bouge', `${s0.l}×${s0.h}`);
  verifier('RE', s1.plein && s1.l === 1280 && s1.h === 860 && s1.nb === 1 && !s2.plein && s2.l === s0.l && hors === 0 && !s3.plein && s3.nb === 1 && !memeToile, 'agrandie à tout l\'écran, réduite par Échap ; quitter la page l\'enlève, y revenir la recrée, réduite', `plein ${s1.l}×${s1.h}, ailleurs ${hors}`);
  await p.screenshot({ path: QA + 'r40_agents_scene.png' });

  // --- l'écran de la tour : il montre le personnage choisi, et se recharge quand la version change ---
  // 1.0.58 : le matin (06:30-10:00), le rapport du matin prend la première page de l'écran : on le coupe pour cet essai
  await p.evaluate(async () => { const a = await import('/js/api.js'); try { await a.agir('/api/affichage', { matin_actif: false }); } catch (e) { /* démon plus ancien */ } });
  const k = await ctx.newPage(); await k.setViewportSize({ width: 1920, height: 1080 });
  k.on('pageerror', (x) => errs.push('kiosque PAGEERROR ' + x.message)); k.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource|net::ERR/.test(m.text())) errs.push('kiosque ' + m.text()); });
  let chargements = 0; k.on('load', () => { chargements++; });
  await k.goto(B + '/?affichage=1&page=3'); await k.waitForTimeout(9000);
  const monde = await k.evaluate(async () => { const m = await import('/js/bureaux.js'); return [...m._banc.monde.persos.values()].filter((q) => q.equipe).map((q) => q.nom + ':' + q.sprite); });
  verifier('R7', monde.some((x) => x.endsWith(':' + rousse)) && monde.some((x) => x.endsWith(':5')) && chargements === 1, 'l\'écran de la tour montre les personnages choisis', monde.join(' '));
  await k.screenshot({ path: QA + 'r40_kiosque.png' });

  const v0 = fs.readFileSync(VERSION, 'utf8').trim();
  const attendre = async (cond, max) => { const t0 = Date.now(); while (Date.now() - t0 < max) { if (cond()) return Date.now() - t0; await pause(250); } return -1; };
  const suivante = (v, n) => { const p = v.split('.').map(Number); p[p.length - 1] += n; return p.join('.'); };
  const v1 = suivante(v0, 1), v2 = suivante(v0, 2);                // deux versions « à venir », quelle que soit celle de la copie
  fs.writeFileSync(VERSION, v1 + '\n');
  const d1 = await attendre(() => chargements === 2, 40000);
  await k.waitForTimeout(3000);
  const note = await k.evaluate(() => [sessionStorage.getItem('ydz_rechargee_pour'), JSON.parse(sessionStorage.getItem('ydz_rechargements') || '[]').length, document.querySelector('.signature b')?.textContent || '']);
  verifier('R8', d1 >= 11000 && d1 < 30000 && note[0] === v1 && note[1] === 1, 'la version change : l\'écran se recharge tout seul, une fois, après le délai de prudence', `${(d1 / 1000).toFixed(1)} s ; noté : ${note.join(', ')}`);
  await k.waitForTimeout(40000);
  verifier('R9', chargements === 2, 'ensuite, plus aucun rechargement (40 s d\'attente)', `chargements : ${chargements}`);
  // le service ne répond pas au ping : on ne recharge PAS
  await k.route('**/api/ping', (r) => r.abort());
  fs.writeFileSync(VERSION, v2 + '\n');
  await k.waitForTimeout(32000);
  const pendant = chargements;
  await k.unroute('**/api/ping');
  const d2 = await attendre(() => chargements === 3, 20000);
  verifier('RA', pendant === 2 && d2 >= 0, 'ping en échec (service indisponible) : pas de rechargement ; dès qu\'il répond, l\'écran se recharge', `pendant la panne : ${pendant} chargements ; puis rechargé en ${(d2 / 1000).toFixed(1)} s`);
  await k.waitForTimeout(4000);
  const monde2 = await k.evaluate(async () => { const m = await import('/js/bureaux.js'); return [...m._banc.monde.persos.values()].filter((q) => q.equipe).length; });
  verifier('RB', monde2 === 6, 'après rechargement, l\'écran affiche de nouveau la scène', `${monde2} agents`);
  fs.writeFileSync(VERSION, v0 + '\n');
  // une page du réseau (ici : la même adresse, mais pas en mode affichage et avec un geste récent) n'est pas rechargée de force
  const errsUtiles = [...new Set(errs)];
  verifier('RC', errsUtiles.length === 0, 'aucune erreur dans la console du navigateur', errsUtiles.slice(0, 4).join(' | '));
  await b.close();
  console.log(echec ? '\nÉCHECS' : '\nTout passe');
  process.exit(echec ? 1 : 0);
})().catch((e) => { console.error('ERREUR', e); process.exit(2); });

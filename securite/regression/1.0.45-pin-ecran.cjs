// Régression 1.0.45 — interface : sur l'écran de la tour, les actions qui touchent au code root demandent le PIN
// proprement (dialogue existant), et le reste ne change pas. Le VRAI service en simulation, la vraie interface.
//
//   1. copier src/ dans un dossier temporaire :   cp -r src /tmp/ydz-sim
//   2. lancer le service simulé :                 python3 /tmp/ydz-sim/bin/ydzd --sim --sim-port 8792 &
//      (en simulation, 127.0.0.1 vaut « écran de la tour » ; les sauvegardes de paquets sont vides : un retour
//       arrière ACCEPTÉ répond « aucune sauvegarde » (409) sans rien toucher)
//   3. lancer l'essai :                           node securite/regression/1.0.45-pin-ecran.cjs
//
// Vérifie : le dialogue PIN s'ouvre (avec l'explication « même ici ») pour « Annuler ce paquet » ; une fois le code
// saisi, l'action passe la porte (409 et plus 401) et la session est refermée aussitôt ; annuler le dialogue
// n'empêche pas les actions ordinaires de l'écran (pas de demande de code ensuite) ; un paquet demande le code
// AVANT tout envoi (aucune requête vers /api/maj/paquet si le code n'est pas saisi).
const { chromium } = require('playwright');
const B = 'http://127.0.0.1:8792';
const PIN = '482915';
let echec = false;
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echec = true; };
(async () => {
  const b = await chromium.launch(); const errs = [];
  const ctx = await b.newContext({ viewport: { width: 1280, height: 800 } });
  await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
  const p = await ctx.newPage();
  const paquets = [];
  p.on('request', (r) => { if (r.url().includes('/api/maj/paquet')) paquets.push(r.method()); });
  p.on('pageerror', (x) => errs.push('PAGEERROR ' + x.message));
  await p.goto(B + '/'); await p.waitForTimeout(1500);
  const depart = await p.evaluate(async (pin) => {
    const a = await import('/js/api.js');
    await a.rafraichirAuth();
    if (!a.session.auth.pin_defini) await a.changerPin(pin);
    return { local: a.session.auth.local, demo: a.session.demo, pin: a.session.auth.pin_defini };
  }, PIN);
  verifier('E0', depart.local && !depart.demo && depart.pin, 'vrai service, écran local, code PIN défini', JSON.stringify(depart));

  // 1. « Annuler ce paquet » : le dialogue PIN s'ouvre, avec l'explication
  const action = p.evaluate(async () => { const a = await import('/js/api.js'); try { return { r: await a.agir('/api/maj/annuler', {}) }; } catch (e) { return { code: e.code, statut: e.statut }; } });
  await p.waitForSelector('.dlg.pin, .pin', { timeout: 5000 }).catch(() => {});
  await p.waitForTimeout(300);
  const texte = await p.evaluate(() => document.body.innerText);
  verifier('E1', /Code PIN/.test(texte) && /même ici/.test(texte), 'écran de la tour : le dialogue PIN s\'ouvre et explique pourquoi', (texte.match(/Cette action[^\n]*/) || [''])[0]);
  for (const c of PIN) await p.keyboard.press(c);
  await p.keyboard.press('Enter');
  const res = await action;
  verifier('E2', res.code !== 'pin_requis' && res.statut === 409, 'code saisi : l\'action passe la porte (ici « aucune sauvegarde », 409)', JSON.stringify(res));
  await p.waitForTimeout(600);
  const apres = await p.evaluate(async () => { const a = await import('/js/api.js'); await a.rafraichirAuth(); return { jeton: a.session.jeton, session: a.session.auth.session_pin, connecte: a.session.auth.connecte }; });
  verifier('E3', !apres.jeton && apres.session === false && apres.connecte === true, 'la session PIN est refermée aussitôt ; l\'écran reste « connecté »', JSON.stringify(apres));

  // 2. dialogue annulé : les actions ordinaires ne demandent toujours pas de code
  const action2 = p.evaluate(async () => { const a = await import('/js/api.js'); try { await a.agir('/api/maj/annuler', {}); return 'passe'; } catch (e) { return e.code; } });
  await p.waitForTimeout(800);
  await p.keyboard.press('Escape');
  const r2 = await action2;
  const ventilo = await p.evaluate(async () => { const a = await import('/js/api.js'); try { const r = await a.agir('/api/ventilo', { mode: 'equilibre' }); return r.ok === true; } catch (e) { return e.code; } });
  const dialogue = await p.evaluate(() => /Code PIN/.test(document.body.innerText));
  verifier('E4', r2 === 'annule' && ventilo === true && !dialogue, 'code refusé (Échap) : action annulée ; le ventilateur se règle ensuite sans code', `${r2}, ${ventilo}, dialogue=${dialogue}`);

  // 3. paquet : le code est demandé AVANT l'envoi
  const envoi = p.evaluate(async () => { const a = await import('/js/api.js'); try { await a.envoyerPaquet(new Blob([new Uint8Array(2048)], { type: 'application/zip' })); return 'envoye'; } catch (e) { return e.code; } });
  await p.waitForTimeout(800);
  const t3 = await p.evaluate(() => document.body.innerText);
  await p.keyboard.press('Escape');
  const r3 = await envoi;
  verifier('E5', /même ici/.test(t3) && r3 === 'annule' && paquets.length === 0, 'paquet : le code est demandé avant tout envoi ; refusé = rien n\'est envoyé', `${r3}, requêtes=${paquets.length}`);

  verifier('E6', errs.length === 0, 'aucune erreur de page', errs.join(' | '));
  await b.close();
  console.log(echec ? '\nÉCHEC' : '\nTout passe');
  process.exit(echec ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });

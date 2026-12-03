// Fabrique YDZ-OS-1.0.48.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.48/note.cjs   (demande Playwright + Chromium)
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const dir = __dirname;
const img = (nom) => 'data:image/jpeg;base64,' + fs.readFileSync(path.join(dir, 'img', nom)).toString('base64');

const html = `<!doctype html><html lang="fr"><head><meta charset="utf8"><style>
  @page { size: A4; margin: 14mm 15mm; }
  *{box-sizing:border-box} body{font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#241a12;margin:0}
  header{border-bottom:3px solid #d9713f;padding-bottom:10px;margin-bottom:14px}
  .kicker{font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#a05a2c;font-weight:700}
  h1{font-size:22px;margin:4px 0 2px} .sous{color:#6b5a4c;font-size:13px;margin:0}
  h2{font-size:13.5px;text-transform:uppercase;letter-spacing:.8px;color:#c8592b;margin:14px 0 6px;border-left:4px solid #d9713f;padding-left:8px;break-after:avoid}
  ul{margin:6px 0;padding-left:18px} li{margin:5px 0;font-size:12.5px;line-height:1.5}
  ol{margin:6px 0;padding-left:20px} ol li{margin:4px 0}
  p{font-size:12.5px;line-height:1.5;margin:6px 0}
  img{width:100%;border:1px solid #e0d2c2;border-radius:10px;display:block}
  figure{margin:0;break-inside:avoid}
  figcaption{font-size:11px;color:#6b5a4c;margin-top:5px;text-align:center}
  .grand{margin:8px auto 6px;width:80%}
  .pctel{display:grid;grid-template-columns:2.54fr 1fr;gap:12px;margin:8px auto 4px;width:92%;align-items:start}
  .pctel2{display:grid;grid-template-columns:2.9fr 1fr;gap:12px;margin:8px auto 4px;width:78%;align-items:start}
  .trio{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;margin:8px 0 4px}
  .cote{display:grid;grid-template-columns:1fr 1.15fr;gap:18px;align-items:center}
  .badge{display:inline-block;background:#f3e3d6;color:#a84d22;border-radius:20px;padding:2px 10px;font-size:11px;font-weight:600;margin-left:8px;vertical-align:middle}
  .secu{background:#f6efe8;border:1px solid #e6d6c6;border-radius:8px;padding:10px 14px;font-size:11.5px;line-height:1.5;color:#4a3a2c;margin-top:10px;break-inside:avoid}
  .suite{background:#fdf6ec;border:1px solid #ecd9b8;border-radius:8px;padding:8px 14px;margin-top:10px;break-inside:avoid}
  .suite p{font-size:12px}
  section{break-inside:avoid}
  footer{margin-top:10px;border-top:1px solid #e6d6c6;padding-top:8px;font-size:10px;color:#9a8575;display:flex;justify-content:space-between}
</style></head><body>
  <header><div class="kicker">YDZ OS · Note de mise à jour</div>
  <h1>1.0.48 — Correctif de sécurité : réglages des apps <span class="badge">Service</span></h1>
  <p class="sous">Tu m'as demandé un audit complet de YDZ OS. Le premier des quatre auditeurs a trouvé une faille sérieuse et ancienne. Cette version la corrige : installe-la dès que tu peux.</p></header>

  <h2>Ce qui n'allait pas</h2>
  <ul>
    <li>Quand tu installes ou règles une app, YDZ OS écrit ses réglages dans un petit fichier que Docker relit. Avec un caractère spécial bien placé dans un réglage (un mot de passe, par exemple), on pouvait faire relire ce fichier de travers et <b>changer un autre réglage de la même app</b>, y compris le dossier qu'elle a le droit d'utiliser.</li>
    <li>Une app ordinaire, installable d'un appui <b>sans code PIN</b> depuis l'écran de la tour, pouvait ainsi recevoir un accès à tout le disque de la tour. C'est ce que le code PIN de la 1.0.45 devait empêcher.</li>
    <li>Il fallait déjà avoir la main sur l'écran de la tour, ou une session ouverte avec ton code. Rien n'indique que ça ait été utilisé chez toi. La faille datait de l'arrivée des réglages d'apps ; les audits précédents l'avaient manquée.</li>
  </ul>

  <section>
  <h2>Ce qui change</h2>
  <ul>
    <li>Un réglage d'app ne peut plus contenir d'<b>apostrophe</b>, de <b>barre oblique inverse</b> (« \\ »), de tabulation ni de retour à la ligne. Le message d'erreur le dit clairement.</li>
    <li>Deuxième verrou : au moment d'écrire le fichier, YDZ OS vérifie chaque ligne et <b>n'écrit rien</b> si une valeur pouvait être mal relue, d'où qu'elle vienne.</li>
    <li><b>Pour toi</b> : si le mot de passe d'une de tes apps contient une barre oblique inverse, YDZ OS te demandera de le changer la prochaine fois que tu modifieras les réglages de cette app. Tes apps déjà installées continuent de tourner sans rien faire.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Constat de gravité critique de l'audit complet, prouvé par l'auditeur en simulation, sur une copie, sans toucher à ta tour. Sa preuve a été rejouée contre le code corrigé : l'installation piégée est refusée et rien n'est écrit. Un nouvel essai relit le fichier produit avec la même règle que Docker, pour le cas trouvé, pour 20 000 jeux de réglages tirés au hasard et pour les 135 apps du catalogue. Les trois autres auditeurs travaillent encore ; leurs constats seront corrigés dans les versions suivantes.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.48 · 2026-12-03</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.48.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.48 écrit');
})();

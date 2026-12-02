// Fabrique YDZ-OS-1.0.44.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.44/note.cjs   (demande Playwright + Chromium)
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
  .grand{margin:8px auto 6px;width:70%}
  .pctel{display:grid;grid-template-columns:2.54fr 1fr;gap:12px;margin:8px auto 4px;width:92%;align-items:start}
  .duo{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:8px auto 4px;width:70%}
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
  <h1>1.0.44 — Le chat ne traverse plus les bureaux <span class="badge">Interface</span></h1>
  <p class="sous">Une petite correction dans les Bureaux de Claude.</p></header>

  <h2>Corrigé</h2>
  <figure class="grand"><img src="${img('scene.jpg')}">
    <figcaption>Les Bureaux de Claude.</figcaption></figure>
  <ul>
    <li><b>Le chat marchait parfois à travers un bureau.</b> Cela arrivait quand le patron venait aider un agent au moment précis où le chat sautait sur le bureau de cet agent : le chat se posait sur le plateau, puis repartait à pied en passant à travers le meuble.</li>
    <li>Il <b>redescend maintenant d'un bond</b>, comme il est monté. Le défaut datait de la 1.0.39 ; il se voyait rarement.</li>
  </ul>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Seule l'interface change. Le paquet reprend aussi les fichiers du service de la 1.0.40, inchangés : le service de la tour <b>redémarre quelques secondes</b> pendant l'installation, c'est normal.</li>
    <li><b>Écran de la tour</b> : il se recharge tout seul. <b>Téléphone, PC</b> : recharge la page.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Interface seule : quelques lignes dans le dessin de la scène, aucun fichier du service de la tour modifié, aucun nouveau point d'entrée, aucun appel réseau. Auto-audit ; le défaut est reproduit par un essai automatique (qui échoue sur la version précédente), puis 60 000 images d'endurance.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.44 · 2026-12-02</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.44.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.44 écrit');
})();

// Fabrique YDZ-OS-1.0.47.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.47/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.47 — Des questions toutes prêtes pour les agents <span class="badge">Service + interface</span></h1>
  <p class="sous">Une petite version : une nouveauté pour les agents, et trois corrections.</p></header>

  <div class="cote" style="grid-template-columns:1fr 1.7fr;align-items:start">
    <figure><img src="${img('idees.jpg')}"><figcaption>Quatre questions à envoyer d'un appui, sous le champ de la tâche</figcaption></figure>
    <div>
    <h2 style="margin-top:0">Nouveau</h2>
    <ul>
      <li><b>Questions toutes prêtes</b> : « Tout va bien ? », « Des mises à jour ? », « Quelles apps ? », « Des alertes ? ». Un appui envoie la question complète à l'agent de la carte. Un petit modèle local répond bien mieux à une question précise ; chacune correspond à quelque chose que l'agent sait consulter.</li>
      <li>Une carte montre maintenant ses <b>cinq dernières étapes</b> (au lieu de trois).</li>
    </ul>
    <h2>Corrigé</h2>
    <ul>
      <li><b>Le chat et le balai</b> : quand le ménage arrivait à l'instant précis où le chat venait de se poser sur un bureau, le chat filait vers son panier à pied, à travers le plateau. Il saute maintenant d'abord par terre. Défaut rare, présent depuis la 1.0.41.</li>
      <li><b>Grosse app, connexion lente</b> : le téléchargement était arrêté au bout de 30 minutes. Il a maintenant <b>deux heures</b> ; s'il est quand même trop long, le message le dit et il suffit de relancer, ce qui est déjà téléchargé est gardé.</li>
      <li><b>SFTPGo et Nginx Proxy Manager</b> prenaient un port dont la tour se sert elle-même : l'un des deux ne pouvait pas démarrer. SFTPGo passe sur <b>8091</b>, Nginx Proxy Manager (HTTPS) sur <b>8843</b>.</li>
    </ul>
    </div>
  </div>

  <section>
  <h2>Pas dans cette version</h2>
  <ul>
    <li>Le bouton <b>« Télécharger le modèle »</b> (Ollama, avec progression et reprise après coupure) est prêt et audité, mais pas publié : il n'a pas pu être essayé contre un vrai Ollama. Il attend un essai sur ta tour.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran de la tour se recharge tout seul ; sur téléphone et PC, recharge la page.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Auto-audit : aucun nouveau point d'entrée, aucun droit nouveau. Côté service, seuls un délai (30 minutes → 2 heures) et un message changent. Les questions toutes prêtes sont des textes fixes de l'interface, envoyés par le chemin existant des tâches. Le défaut du chat est couvert par un essai rejouable (15 scènes à tirages fixés) qui échoue sur la version précédente.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.47 · 2026-12-03</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.47.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.47 écrit');
})();

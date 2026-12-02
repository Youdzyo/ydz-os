// Fabrique YDZ-OS-1.0.43.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.43/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.43 — Dans le bureau du patron <span class="badge">Interface</span></h1>
  <p class="sous">Les agents de l'appli Claude ne restent plus devant le tableau : ils travaillent dans le bureau du patron, et une bulle sort de sa porte.</p></header>

  <h2>Ce qui change</h2>
  <figure class="grand"><img src="${img('scene.jpg')}">
    <figcaption>Plus personne devant le tableau : l'agent de l'appli Claude est derrière la porte du patron, à droite, sous l'horloge.</figcaption></figure>
  <ul>
    <li><b>Un agent de l'appli Claude</b> (ceux qui travaillent pour toi à distance, par le Canal Claude) entre par la porte vitrée et va <b>dans le bureau du patron</b> : la porte s'ouvre, il entre, elle se referme. Avant, il restait debout devant le tableau pendant toute sa tâche.</li>
    <li><b>Une bulle sort de la porte</b> tant qu'il y travaille : « Travail en cours… », puis son nom et ce qu'il est en train de faire. S'ils sont plusieurs, chacun son tour, une seule bulle à la fois.</li>
    <li><b>La tâche finie</b>, la porte se rouvre : il ressort, salue et repart par la porte vitrée.</li>
  </ul>

  <section>
  <div class="duo">
    <figure><img src="${img('porte1.jpg')}"><figcaption>« Travail en cours… »</figcaption></figure>
    <figure><img src="${img('porte2.jpg')}"><figcaption>Puis ce qu'il fait</figcaption></figure>
  </div>
  </section>

  <section>
  <h2>À savoir</h2>
  <ul>
    <li>Dans la démonstration et dans les vidéos, « Claude-Recherche » est un agent d'exemple dont la tâche ne finit jamais. Sur ta tour, il n'y a quelqu'un dans le bureau du patron que si le Canal Claude est actif et qu'un agent de l'appli travaille vraiment.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Seule l'interface change. Le paquet reprend aussi les fichiers du service de la 1.0.40, inchangés : le service de la tour <b>redémarre quelques secondes</b> pendant l'installation, c'est normal.</li>
    <li><b>Écran de la tour</b> : il se recharge tout seul. <b>Téléphone, PC</b> : recharge la page.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Interface seule : aucun fichier du service de la tour n'est modifié, aucun nouveau point d'entrée, aucun appel réseau. Les noms, étapes et couleurs des agents de l'appli, qui viennent de l'extérieur, sont nettoyés et bornés avant d'être dessinés, comme avant. Auto-audit et essais automatiques (entrée, bulle, sortie, retour, quarante visiteurs hostiles).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.43 · 2026-12-02</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.43.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.43 écrit');
})();

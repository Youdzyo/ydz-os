// Fabrique YDZ-OS-1.0.41.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.41/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.41 — Les Bureaux s'animent <span class="badge">Interface</span></h1>
  <p class="sous">Post-it collés par le patron, boules de papier, saleté et homme de ménage, gamelles du chat — et ton chat, plus gros.</p></header>

  <h2>Le tableau est vide : c'est le patron qui le remplit</h2>
  <figure class="grand"><img src="${img('scene.jpg')}">
    <figcaption>Tu donnes une tâche : le patron sort coller au tableau un post-it de la couleur de l'agent.</figcaption></figure>
  <ul>
    <li>Quand tu donnes une tâche à un agent, <b>Claude sort de son bureau</b> et colle au tableau un post-it <b>de la couleur de cet agent</b>, en disant pour qui c'est.</li>
    <li>L'agent se lève, vient le prendre, le pose contre son écran et <b>se met au travail</b>.</li>
    <li>La tâche finie, il le froisse et le lance dans la <b>poubelle</b>, entre la fontaine à eau et l'imprimante : ce sont des <b>boules de papier</b> qui s'y entassent. Une fois sur cinq, il rate.</li>
  </ul>

  <section>
  <h2>La saleté et l'homme de ménage</h2>
  <div class="trio">
    <figure><img src="${img('tableau.jpg')}"><figcaption>Le post-it au tableau</figcaption></figure>
    <figure><img src="${img('menage.jpg')}"><figcaption>L'aspirateur près de la poubelle</figcaption></figure>
    <figure><img src="${img('chat.jpg')}"><figcaption>Le chat à ses gamelles</figcaption></figure>
  </div>
  <ul>
    <li>De temps en temps, le bureau se salit : <b>traces de pas</b>, <b>flaque</b> devant la fontaine à eau, <b>papier</b> par terre, <b>taches sur les vitres</b>.</li>
    <li>L'<b>homme de ménage</b> entre par la porte vitrée quand la poubelle est pleine (4 ou 5 boules), quand il y a trois taches, ou quand une gamelle du chat est vide.</li>
    <li>Il vide la poubelle, passe la <b>serpillière</b> sur les traces et les flaques, l'<b>aspirateur</b> sur le papier, un coup de <b>chiffon</b> sur les vitres, un coup de <b>plumeau</b>, balaie l'allée et repart. Le chat se sauve devant l'aspirateur.</li>
  </ul>
  </section>

  <section>
  <h2>Le chat : ses gamelles, et ton dessin</h2>
  <ul>
    <li>Un <b>distributeur d'eau</b> et un <b>distributeur de croquettes</b>, à droite de l'imprimante. Le chat y boit et y mange, les niveaux baissent ; devant une gamelle vide, il réclame. L'homme de ménage les remplit.</li>
    <li><b>Ton chat</b> : la planche que tu as retouchée remplace la mienne. Il est plus gros en marche, debout et endormi (à la taille du chat assis), et son panier est agrandi.</li>
  </ul>
  </section>

  <section>
  <h2>À savoir</h2>
  <ul>
    <li>Le tableau vidé est la <b>seule retouche de ton décor</b> : le cadre et les plantes sont intacts, tout le reste est identique au pixel près.</li>
    <li>L'homme de ménage est l'un de tes personnages, celui qu'aucun agent ne porte à ce moment-là. Balai, plumeau, serpillière, aspirateur, chiffon et gamelles ne sont pas tes dessins : si tu dessines les tiens, ils prendront leur place.</li>
    <li>Près de la fontaine et de la poubelle, le sol libre est une bande étroite : flaque et papiers y sont en partie cachés par le dos des bureaux.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Seule l'interface change. Le paquet reprend aussi les fichiers du service de la 1.0.40, inchangés : le service de la tour <b>redémarre quelques secondes</b> pendant l'installation, c'est normal.</li>
    <li><b>Écran de la tour</b> : il se recharge tout seul. <b>Téléphone, PC</b> : recharge la page.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Interface seule, tout se passe dans le dessin de la scène : aucun fichier du service de la tour n'est modifié, aucun nouveau point d'entrée, aucun appel réseau. Les couleurs reçues du service sont validées avant d'être dessinées ; tout ce qui s'accumule est borné (post-it, boules, taches, personnages) ; rien ne tourne quand la page est cachée. Auto-audit et essais automatiques (post-it, poubelle, ménage, saleté, gamelles, vingt minutes d'endurance).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.41 · 2026-12-02</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.41.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.41 écrit');
})();

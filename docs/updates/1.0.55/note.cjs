// Fabrique YDZ-OS-1.0.55.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.55/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.55 — Le chat, les bruitages, les trophées <span class="badge">Nouveauté</span></h1>
  <p class="sous">Trois autres ajouts de ta liste, toujours dans la scène des bureaux.</p></header>

  <section>
  <h2>Le chat se laisse caresser</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr"><figure><img src="${img('chat-ronronne.jpg')}"><figcaption>Un appui sur le chat : il ronronne.</figcaption></figure><figure><img src="${img('chat-sur-le-dos.jpg')}"><figcaption>Trois caresses : il se roule sur le dos.</figcaption></figure></div>
  <ul>
    <li>Appuie sur le chat : s'il dort, il se réveille, s'étire et ronronne ; s'il se promène, il s'arrête, miaule et se frotte.</li>
    <li>Trois caresses de suite : il se roule sur le dos. Cinq appuis en quelques secondes : il s'en va, vexé, et boude une minute.</li>
    <li>Appuie sur un <b>agent</b> : une bulle dit ce qu'il fait (sa dernière étape, sa question, sa part de mission).</li>
  </ul>
  </section>

  <section>
  <h2>Les bruitages (éteints par défaut)</h2>
  <ul>
    <li>Un bouton <b>haut-parleur</b> sur la scène, à côté du plein écran, les allume sur l'appareil où tu appuies.</li>
    <li>Clavier de temps en temps, « plop » d'un post-it, fontaine à eau, imprimante, miaulement et ronron, carillon de mission accomplie, pluie douce et tonnerre au loin quand il pleut vraiment.</li>
    <li>Tout est fabriqué par le navigateur, sans aucun fichier son. Très discrets, trois sons au plus à la fois, au volume de la musique. Sur l'écran de la tour, ils restent éteints.</li>
    <li>Je n'ai pas pu les écouter depuis mon bac à sable : dis-moi s'ils sont trop forts, trop faibles ou agaçants.</li>
  </ul>
  </section>

  <section>
  <h2>Le tableau d'honneur</h2>
  <div class="cote" style="grid-template-columns:0.6fr 1.4fr"><figure><img src="${img('dialogue-trophees-telephone.jpg')}"><figcaption>Appuie sur le tableau : la liste des trophées.</figcaption></figure>
    <div>
    <p>Un cadre de trophées au mur de la scène. Huit trophées, gagnés par des faits réels :</p>
    <ul>
      <li><b>Premier coup de main</b> : une tâche d'agent terminée.</li>
      <li><b>Équipe rodée</b> : 10 tâches terminées.</li>
      <li><b>Esprit d'équipe</b> : une mission d'équipe accomplie.</li>
      <li><b>Bureaux pleins</b> : six agents dans l'équipe.</li>
      <li><b>Une semaine sans pause</b> et <b>Increvable</b> : la tour allumée depuis 7 puis 30 jours.</li>
      <li><b>Tout est à jour</b> : aucune mise à jour d'app en attente.</li>
      <li><b>Ami du chat</b> : 50 caresses.</li>
    </ul>
    <p>Un trophée gagné : étincelles, un agent le fait remarquer, et un carillon si les sons sont allumés. Les trophées sont retenus <b>par appareil</b> (ton téléphone et ton PC ont chacun leur tableau).</p>
    </div>
  </div>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Version d'affichage seulement : rien ne change dans le service de la tour. Audit par relecture : aucune nouvelle requête, aucun fichier téléchargé, textes échappés ; ce qui est gardé dans le navigateur (trophées, réglage des sons) est relu comme une donnée douteuse, et un essai le corrompt exprès sans rien casser.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.55 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.55.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.55 écrit');
})();

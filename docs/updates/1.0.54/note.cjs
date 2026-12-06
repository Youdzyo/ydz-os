// Fabrique YDZ-OS-1.0.54.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.54/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.54 — La scène vit avec la maison <span class="badge">Nouveauté</span></h1>
  <p class="sous">Trois des vingt ajouts que tu as validés : la vraie météo aux fenêtres, les décors de saison, et la scène qui reflète l'état de la tour.</p></header>

  <section>
  <h2>La vraie météo aux fenêtres</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr"><figure><img src="${img('orage-nuit.jpg')}"><figcaption>Orage de nuit : pluie dense et un éclair de temps en temps.</figcaption></figure><figure><img src="${img('neige.jpg')}"><figcaption>Il neige dehors : il neige aux fenêtres.</figcaption></figure></div>
  <ul>
    <li>Les vitres montrent le temps qu'il fait chez toi, d'après la météo déjà affichée sur l'écran : pluie, forte pluie, orage, neige, brouillard, nuages, ciel clair.</li>
    <li>Le jour et la nuit suivent le <b>lever et le coucher du soleil</b>. Sans météo connue, rien ne change.</li>
  </ul>
  </section>

  <section>
  <h2>Les décors de saison</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr"><figure><img src="${img('decembre.jpg')}"><figcaption>Décembre : un sapin et une guirlande qui clignote doucement.</figcaption></figure><figure><img src="${img('ete.jpg')}"><figcaption>Été : un ventilateur sur pied.</figcaption></figure></div>
  <ul><li>Décembre : sapin et guirlande. Autour d'Halloween : une citrouille. Printemps : les plantes fleurissent. Été : un ventilateur qui tourne.</li></ul>
  </section>

  <section>
  <h2>La scène reflète la tour</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr"><figure><img src="${img('tour-chaude.jpg')}"><figcaption>La tour chauffe : lueur orangée, et un agent le fait remarquer.</figcaption></figure><figure><img src="${img('colis-maj.jpg')}"><figcaption>Une mise à jour attend : un colis près de la porte.</figcaption></figure></div>
  <ul>
    <li><b>La tour chauffe</b> (75 °C ou plus) : lueur légèrement orangée et une réplique de temps en temps.</li>
    <li><b>Une mise à jour attend</b> (YDZ OS ou une app) : un colis près de la porte, qui disparaît une fois à jour.</li>
    <li><b>Sauvegarde en cours</b> : le voyant de l'imprimante clignote.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Version d'affichage seulement : rien ne change dans le service de la tour, la scène lit l'état déjà publié. Audit par relecture : aucune nouvelle requête, aucune insertion HTML, tout est dessiné sur le canvas ; les données de météo sont vérifiées (listes fermées, nombres finis) et un essai les remplace par des valeurs piégées sans rien casser. Non mesuré sur un vrai Pi : les effets sont bornés (60 gouttes, 46 flocons, 5 nuages).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.54 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.54.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.54 écrit');
})();

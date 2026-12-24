// Fabrique YDZ-OS-1.0.65.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.65/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.65 — Écran et cadre photo <span class="badge">Nouveauté</span></h1>
  <p class="sous">Le quatrième lot de ta liste d'idées : albums, galerie tactile, photo du jour, ciel animé.</p></header>

  <section>
  <h2>Albums et galerie tactile</h2>
  <figure class="grand" style="width:70%"><img src="${img('galerie.jpg')}"><figcaption>La galerie sur l'écran de la tour (images d'exemple).</figcaption></figure>
  <div class="cote"><figure style="text-align:center"><img style="width:55%" src="${img('albums.jpg')}"><figcaption>Les albums, sur téléphone.</figcaption></figure>
  <div><ul>
    <li><b>Albums automatiques</b> par mois et par année. Seul le jour de prise de vue est gardé, dans la tour ; la date, l'heure et la position restent retirées du fichier.</li>
    <li><b>Tes albums</b> (20 au plus) : tu ranges toi-même, par personne ou par lieu. La tour ne reconnaît ni visages ni lieux.</li>
    <li>Le cadre joue toutes les photos, un album, un mois, une année, ou « ce mois-ci, les années passées ».</li>
    <li><b>Galerie</b> : touche le cadre, glisse pour feuilleter, ou passe par la grille.</li>
    <li><b>Vraies vignettes</b> : la grille ne charge plus les photos entières, ce qui épargne la 4G. Pour les photos déjà là, elles se fabriquent quand tu ouvres Réglages → Cadre photo chez toi ; à distance, un bouton annonce le volume de données.</li>
  </ul></div></div>
  </section>

  <section>
  <h2>Vie privée, photo du jour, ciel animé</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:55%" src="${img('reglage.jpg')}"><figcaption>Le réglage de la galerie de l’écran.</figcaption></figure>
  <div><ul>
    <li><b>Vie privée</b> : sur l'écran de la tour, sans code, la galerie ne montre que <b>ce que le cadre joue</b>. Les autres photos et les noms des autres albums restent invisibles sans ton code. Réglable.</li>
    <li><b>Photo du jour</b> (option, éteinte par défaut) : le matin, une photo en plein écran avec la date et la météo, de préférence « ce jour-là, il y a N ans ».</li>
    <li><b>Ciel animé</b> (option, éteint par défaut) : un ciel qui suit l'heure et la météo sur l'écran de la tour.</li>
    <li><b>Reporté</b> : la sauvegarde des photos vers le PC. Telle que construite, elle pouvait empêcher la sauvegarde de ta configuration ; elle reviendra en archive séparée. D'ici là, garde tes originaux.</li>
  </ul>
  <figure><img src="${img('jour.jpg')}"><figcaption>La photo du jour.</figcaption></figure>
  <figure><img src="${img('ciel.jpg')}"><figcaption>Le ciel animé, un jour de pluie.</figcaption></figure>
  </div></div>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication puis contre-vérification des corrections, en simulation, sans toucher à ta tour : rien de sérieux en sécurité ni en vie privée dans ce qui est livré. L'audit a d'abord montré que la sauvegarde des photos, telle que construite, pouvait empêcher la sauvegarde de ta configuration et user la carte : elle a été retirée de cette version. Il a aussi montré que la galerie de l'écran laissait voir toutes les photos sans code : c'est maintenant la tour elle-même qui ne donne à l'écran que ce que le cadre joue (vérifié sur toutes les voies d'accès essayées). Le jour de prise de vue est gardé dans la tour seulement ; le fichier servi ne contient ni date ni position (octets vérifiés). Limites connues : sans code PIN choisi, n'importe qui devant l'écran peut changer ces réglages ; rien n'a été mesuré sur le vrai Pi (fluidité de la galerie et du ciel animé) ni essayé sur Safari.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.65 · 2026-12-23</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.65.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.65 écrit');
})();

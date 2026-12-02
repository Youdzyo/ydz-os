// Fabrique YDZ-OS-1.0.42.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.42/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.42 — Une petite musique chill en fond <span class="badge">Interface</span></h1>
  <p class="sous">30 morceaux doux qui passent chacun leur tour, avec lecture/pause, morceau suivant et réglage du volume.</p></header>

  <h2>La musique</h2>
  <figure class="grand"><img src="${img('reglages.jpg')}">
    <figcaption>Réglages → Musique : les commandes et la liste des 30 morceaux. En haut à droite, le bouton musique et son petit panneau.</figcaption></figure>
  <ul>
    <li><b>30 morceaux chill</b>, façon lo-fi, de 2 à 3 minutes chacun. Ils passent <b>chacun leur tour</b>, dans un ordre mélangé, sans répétition tant que tous ne sont pas passés.</li>
    <li><b>Le bouton musique</b> est toujours accessible : en haut des pages sur PC et téléphone, en bas de l'écran de la tour. Il ouvre un petit panneau : <b>lecture/pause</b>, <b>morceau suivant</b>, <b>volume</b>.</li>
    <li><b>Éteinte par défaut</b>, volume à 30 %. L'état et le volume sont retenus <b>sur chaque appareil</b> séparément.</li>
  </ul>

  <section>
  <div class="pctel2">
    <figure><img src="${img('tour.jpg')}"><figcaption>Sur l'écran de la tour : le bouton est en bas à droite</figcaption></figure>
    <figure><img src="${img('telephone.jpg')}"><figcaption>Sur téléphone</figcaption></figure>
  </div>
  </section>

  <section>
  <h2>À savoir</h2>
  <ul>
    <li>Ce ne sont pas des chansons du commerce : les morceaux sont <b>composés et joués par l'interface elle-même</b>. Aucun fichier audio, aucune connexion Internet.</li>
    <li>Un navigateur ne joue aucun son tant qu'on n'a pas touché la page : après un rechargement, la musique <b>reprend au premier appui</b> sur l'écran (le bouton l'indique).</li>
    <li><b>Sur la tour</b>, il faut une sortie son : un écran HDMI avec haut-parleurs, ou une enceinte USB ou Bluetooth. Le Raspberry Pi 5 n'a pas de prise casque.</li>
    <li>Non vérifié de mon côté : le son réel sur ta tour, la charge sur le Pi 5 en lecture, et Safari sur iPhone.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Seule l'interface change. Le paquet reprend aussi les fichiers du service de la 1.0.40, inchangés : le service de la tour <b>redémarre quelques secondes</b> pendant l'installation, c'est normal.</li>
    <li><b>Écran de la tour</b> : il se recharge tout seul. <b>Téléphone, PC</b> : recharge la page.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Interface seule : aucun fichier du service de la tour n'est modifié, aucun nouveau point d'entrée, aucun appel réseau, aucune ressource venue d'ailleurs. Le son est produit par le navigateur lui-même. Rien ne joue sans un geste ; en pause, le moteur audio est suspendu ; le nombre de sons en cours est borné. Auto-audit et essais automatiques sur PC, téléphone et écran de la tour.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.42 · 2026-12-02</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.42.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.42 écrit');
})();

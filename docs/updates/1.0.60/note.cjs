// Fabrique YDZ-OS-1.0.60.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.60/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.60 — Cadre photo, rapport du mois, alerte code PIN <span class="badge">Nouveauté</span></h1>
  <p class="sous">Deux ajouts de ta liste, et une alerte qui manquait.</p></header>

  <section>
  <h2>Cadre photo</h2>
  <figure class="grand" style="width:62%"><img src="${img('cadre.jpg')}"><figcaption>L'écran de la tour en cadre photo (image d'exemple) : l'horloge, un minuteur et le mode restent visibles.</figcaption></figure>
  <ul>
    <li>Dans <b>Réglages → Cadre photo</b>, ajoute tes photos depuis ton téléphone ou ton PC (JPEG, PNG, WebP ; 12 Mo et 24 mégapixels au plus par photo, 500 photos et 2 Go en tout). L'iPhone convertit tout seul ses photos au bon format.</li>
    <li>Durée de chaque photo (10 secondes à 5 minutes), ordre aléatoire ou par date, plage horaire facultative, horloge dans le coin de ton choix.</li>
    <li><b>Éteint par défaut</b> : rien ne change sur l'écran tant que tu n'allumes pas « Montrer les photos ».</li>
    <li><b>Vie privée</b> : à l'ajout, la tour retire les informations cachées du fichier (position GPS, appareil, date de prise de vue) et ne garde que l'orientation ; l'image n'est pas retouchée. Les photos sont visibles seulement avec ton code ou sur l'écran de la tour, jamais dans l'espace visiteurs, et les apps n'y ont pas accès.</li>
    <li><b>À savoir</b> : les photos du cadre ne sont pas dans la sauvegarde vers le PC. Garde tes originaux.</li>
  </ul>
  <figure class="grand" style="width:70%"><img src="${img('panneau.jpg')}"><figcaption>Réglages → Cadre photo, sur PC.</figcaption></figure>
  </section>

  <section>
  <h2>Rapport du mois</h2>
  <div class="cote" style="grid-template-columns:0.6fr 1.4fr"><figure><img src="${img('rapport.jpg')}"><figcaption>La page Rapport, sur téléphone (chiffres d'exemple).</figcaption></figure>
    <div>
    <ul>
      <li>Pour chaque mois : temps de fonctionnement, redémarrages, température moyenne et pic, données 4G rapportées à ton forfait, sauvegardes réussies, ratées et vérifiées, alertes, mises à jour, apps installées ou retirées, travail des agents, appareils inconnus.</li>
      <li>Chaque chiffre est comparé au mois d'avant ; douze mois sont gardés.</li>
      <li>Le 1er du mois à partir de 09:00 : une notification « Le rapport du mois est prêt », et un aperçu dans le rapport du matin.</li>
      <li>Le compte commence à l'installation de cette version : décembre sera partiel, sauf les données 4G, comptées depuis la 1.0.59.</li>
    </ul>
    <h2>Alerte « Code PIN »</h2>
    <ul>
      <li>Quand le code PIN est verrouillé après des essais ratés, tu reçois maintenant une alerte sur ton téléphone (avant, c'était seulement écrit dans le journal). Si les verrouillages se répètent, elle devient critique. Elle passe aussi pendant le mode Cinéma.</li>
    </ul>
    <h2>Installation</h2>
    <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
    </div>
  </div>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, puis contre-vérification des corrections, en simulation, sans toucher à ta tour : aucune faille d'accès à distance ni d'exécution. Dix-sept constats corrigés avant publication. Les trois qui comptent : les photos étaient rangées dans un dossier que les apps peuvent lire (elles sont maintenant dans l'espace réservé au système, fermé aux apps, et un réglage d'app qui y mènerait est refusé) ; un fichier piégé à la place d'une photo pouvait figer l'interface (chaque fichier est maintenant revérifié avant d'être servi, et ce qui est servi est exactement ce qui a été contrôlé) ; la nouvelle alerte « Code PIN » pouvait taire le verrouillage de tout un accès (il est toujours annoncé, avec un budget d'alertes par accès). Limite connue : le contrôle des dossiers donnés aux apps se fait à l'installation et au changement de réglages, pas à chaque démarrage de l'app.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.60 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.60.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.60 écrit');
})();

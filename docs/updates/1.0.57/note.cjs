// Fabrique YDZ-OS-1.0.57.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.57/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.57 — Minuteur, réveil, rapport du matin <span class="badge">Nouveauté</span></h1>
  <p class="sous">Deux ajouts de ta liste pour l'écran de la tour.</p></header>

  <section>
  <h2>Minuteur et réveil</h2>
  <div class="cote" style="grid-template-columns:1.25fr 0.75fr"><figure><img src="${img('sonnerie-tour.jpg')}"><figcaption>L'écran de la tour sonne et se rallume, même la nuit.</figcaption></figure><figure><img src="${img('panneau-telephone.jpg')}"><figcaption>Le panneau, depuis le téléphone.</figcaption></figure></div>
  <ul>
    <li>Lance un <b>minuteur</b> (1, 3, 5, 10, 15, 30 min ou une durée libre, avec un nom) ou règle un <b>réveil</b> (heure, jours) depuis ton téléphone, ton PC ou l'écran tactile. Trois minuteurs et cinq réveils au plus.</li>
    <li>À l'heure, <b>l'écran de la tour sonne</b> et affiche le nom en grand, avec « Arrêter » et, pour un réveil, « Répéter dans 9 min ». Il se rallume même en veille ou en mode nuit, et s'arrête seul après 3 minutes.</li>
    <li>Un minuteur en cours se voit en bas de l'écran de la tour. Il survit à un redémarrage du service.</li>
    <li>Sur un téléphone, la sonnerie ne joue que si la page est ouverte. Option : recevoir aussi une <b>notification</b>.</li>
    <li>Tu ouvres le panneau depuis l'accueil, la recherche, ou les réglages de l'écran.</li>
  </ul>
  </section>

  <section>
  <h2>Rapport du matin</h2>
  <figure><img src="${img('matin-tour.jpg')}"><figcaption>Le rapport du matin sur l'écran de la tour.</figcaption></figure>
  <ul>
    <li>Le matin (de 06:30 à 10:00, réglable), l'écran de la tour affiche en premier : la date, la météo du jour, tes rendez-vous, l'état de la tour, ce qui s'est passé cette nuit (mise à jour, sauvegarde, alertes, appareil nouveau), les mises à jour en attente, et le résultat de ta mission programmée du matin.</li>
    <li>Un bloc qui n'a rien à dire disparaît. Tu peux aussi l'ouvrir à tout moment depuis l'accueil.</li>
    <li>La page qui tourne sur l'écran ne montre que le <b>résumé</b> des alertes de la nuit et de la mission : quelqu'un qui passe devant ne lit pas le détail. Le détail s'ouvre depuis l'accueil ; un réglage le remet à l'écran.</li>
    <li>Réglage dans Réglages → Général (allumé par défaut).</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li>
  <li>Je n'ai pas pu entendre la sonnerie ni voir ton vrai écran se rallumer : dis-moi si le son est trop fort ou trop faible, et si l'écran se rallume bien la nuit.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucune injection, aucun contournement d'accès. Huit constats corrigés avant publication. Les sonneries ont leur propre quota de notifications (six par heure) : elles ne peuvent plus empêcher une alerte critique de partir. La nuit, une sonnerie rallume l'écran quatre fois par heure au plus. Le minuteur ne dépend plus de l'heure de la tour (un changement d'heure ne le fausse pas). Et la page du matin qui tourne sur l'écran ne montre que le résumé des alertes et de la mission : le détail s'ouvre d'un appui, ou se remet à l'écran par un réglage.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.57 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.57.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.57 écrit');
})();

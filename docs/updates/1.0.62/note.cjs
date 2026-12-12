// Fabrique YDZ-OS-1.0.62.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.62/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.62 — Fiabilité <span class="badge">Nouveauté</span></h1>
  <p class="sous">Le premier lot de ta liste d'idées : tout ce qui rend la tour plus sûre d'elle.</p></header>

  <section>
  <h2>Qui utilise le processeur</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('processeur.jpg')}"><figcaption>Touche « Processeur » sur l’accueil (données d’exemple).</figcaption></figure>
  <div><ul>
    <li>La tour dit en clair qui occupe le processeur : une app, l'écran de la tour ou le service YDZ, avec la part de chacun et les 8 programmes les plus gourmands. Calculé seulement quand le panneau est ouvert.</li>
    <li><b>Interface plus légère</b> : la liste des apps n'est plus relue toutes les 5 secondes sur toutes les pages ; les animations et la scène s'arrêtent quand l'écran est en veille ou la page cachée. Si ton processeur était à 100 % à cause de l'écran, ça devrait baisser ; sinon, le panneau te dira qui c'est.</li>
  </ul>
  <h2>Mises à jour et données</h2>
  <ul>
    <li><b>Place vérifiée avant</b> chaque mise à jour de YDZ OS ou d'une app : pas assez de place, la tour refuse avant de commencer et dit combien il manque.</li>
    <li><b>Mesure de débit seulement quand la tour est au calme</b> : repoussée pendant une sauvegarde, une mise à jour ou quand le réseau est occupé (au plus 24 h).</li>
    <li><b>Dossiers des apps</b> vérifiés avant chaque démarrage : seule une app dont un dossier mène dans l'espace réservé au système est arrêtée. Une app déjà installée ailleurs continue de tourner.</li>
  </ul></div></div>
  </section>

  <section>
  <h2>Sauvegarde</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('controles.jpg')}"><figcaption>Le compte rendu de chaque contrôle.</figcaption></figure><figure style="text-align:center"><img style="width:62%" src="${img('bandeau.jpg')}"><figcaption>Le bandeau sur l’accueil.</figcaption></figure></div>
  <ul>
    <li><b>Alerte si aucune sauvegarde n'a réussi depuis 7 jours</b> (réglable), avec un bandeau sur l'accueil. Si c'est juste que le PC est éteint, elle le dit.</li>
    <li><b>Compte rendu de chaque contrôle</b> : date, durée, taille, fichiers, ce qui a été relu, et la raison en clair quand il n'a pas pu se faire.</li>
    <li><b>Disque du PC plein</b> : la tour le reconnaît, arrête d'insister, prévient et fait le ménage avant de réessayer. La dernière sauvegarde vérifiée n'est jamais effacée tant qu'une plus récente n'a pas été vérifiée.</li>
  </ul>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication puis contre-vérification des corrections, en simulation, sans toucher à ta tour : aucune faille exploitable à distance. Quinze constats corrigés avant publication. Le principal : le nouveau contrôle des dossiers aurait arrêté de force une app dont tu avais rangé le dossier ailleurs que dans /srv/ydz ; désormais une app déjà installée n'est arrêtée que si son dossier mène dans l'espace réservé au système (vérifié sur les 135 apps du catalogue : aucune n'est arrêtée). Aussi : « Tout mettre à jour » n'est plus refusé à tort faute de place ; le mode « disque du PC plein » ne peut plus rester bloqué ; un lien posé à la place du dossier de données d'une app est maintenant vu. Limite connue : le contrôle regarde le chemin des dossiers, pas ce que Docker a réellement monté ; une app malveillante garde une courte fenêtre pour tricher. Rien n'a été essayé sur un vrai Docker ni un vrai PC Windows.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.62 · 2026-12-12</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.62.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.62 écrit');
})();

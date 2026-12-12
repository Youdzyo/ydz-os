// Fabrique YDZ-OS-1.0.61.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.61/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.61 — Raccourcis Siri et parler à la tour <span class="badge">Nouveauté</span></h1>
  <p class="sous">« Dis Siri, mode cinéma » : la tour obéit à ton iPhone, sans le code PIN, pour une liste fermée d'actions simples.</p></header>

  <section>
  <h2>Raccourcis Siri</h2>
  <figure class="grand" style="width:72%"><img src="${img('panneau.jpg')}"><figcaption>Réglages → Raccourcis Siri, sur PC.</figcaption></figure>
  <ul>
    <li>Crée un raccourci (il faut ton code PIN) : un nom, et les cases de ce qu'il a le droit de faire. La tour montre alors un <b>jeton</b>, une seule fois : copie-le dans l'app Raccourcis de l'iPhone en suivant le mode d'emploi affiché.</li>
    <li><b>Liste fermée d'actions</b> : état de la tour, modes, minuteur, musique, réveil du PC, parler à la tour. Jamais éteindre, redémarrer, les apps, le stockage, le Wi-Fi, le terminal ni les réglages.</li>
    <li>8 raccourcis au plus ; chacun se révoque d'un appui, et tu vois quand il a servi pour la dernière fois.</li>
    <li>Des jetons faux tapés plusieurs fois bloquent l'appareil qui essaie (pas ton code PIN) et t'envoient une alerte.</li>
  </ul>
  </section>

  <section>
  <h2>Parler à la tour</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('emploi.jpg')}"><figcaption>Le mode d'emploi pour l'app Raccourcis, pas à pas.</figcaption></figure>
  <figure style="text-align:center"><img style="width:62%" src="${img('parler.jpg')}"><figcaption>« Parler à la tour » dans l'interface.</figcaption></figure></div>
  <ul>
    <li>Une phrase simple en français, dictée à Siri ou tapée : « mode cinéma pendant 3 heures », « minuteur de 10 minutes pour les pâtes », « comment va la tour », « combien de données », « réveille mon PC ». La tour répond par une phrase, que Siri lit à voix haute.</li>
    <li>Dans l'interface : une bande « Parler à la tour » sur l'accueil et dans la recherche. Pas de micro dans le navigateur : sur le téléphone, utilise le micro du clavier.</li>
    <li><b>Une phrase que la tour ne comprend pas ne fait rien</b>, de même qu'une question ou un refus. Une seule demande à la fois.</li>
    <li>En option (décochée par défaut) : « demande à l'équipe … » pose une question à tes agents ; la réponse arrive en notification.</li>
  </ul>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucun moyen trouvé d'agir sans jeton valide, ni de sortir de la liste d'actions d'un jeton. Huit constats corrigés avant publication. Le principal : « parler à la tour » agissait sur des questions et des refus (« est-ce que le mode absent est activé ? » activait le mode) ; désormais, au moindre doute, la tour ne fait rien. Aussi : un vrai jeton n'est plus bloqué par les essais ratés d'un autre appareil ; l'état ne dit plus si la maison est en mode Absent sans la permission « Modes » ; un raccourci ne peut ni couper ton réveil ni annuler tes minuteurs. Limites connues : sur http://forge.local le jeton passe en clair sur le Wi-Fi (préfère l'adresse HTTPS de l'accès à distance) ; un jeton n'expire pas tout seul (révoque-le si tu changes de téléphone).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.61 · 2026-12-12</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.61.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.61 écrit');
})();

// Fabrique YDZ-OS-1.0.46.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.46/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.46 — Les agents vont au bout de leur réponse <span class="badge">Service + interface</span></h1>
  <p class="sous">Avec un petit modèle local, les agents abandonnaient ou demandaient de l'aide sans avoir rien regardé. La cause est corrigée, avec des garde-fous en plus.</p></header>

  <div class="cote" style="grid-template-columns:1fr 1.7fr;align-items:start">
    <figure><img src="${img('agents.jpg')}"><figcaption>Deux questions de cette nuit, rejouées en simulation : les agents consultent, puis répondent</figcaption></figure>
    <div>
    <h2 style="margin-top:0">Corrigé</h2>
    <ul>
      <li><b>La cause principale</b> : la tour retirait les retours à la ligne de tout ce qu'elle échangeait avec le modèle. Une réponse « Je regarde. » suivie, à la ligne, d'une demande de consultation n'était plus reconnue : elle était prise pour la réponse finale. Et les listes lues par l'agent lui arrivaient collées.</li>
      <li><b>« N'a pas abouti »</b> : sur les 4 tours d'un agent, le dernier est maintenant <b>réservé à la réponse</b>.</li>
      <li><b>Demande d'aide trop rapide</b> : s'il n'a rien consulté, l'agent est d'abord renvoyé vers ses outils, une fois.</li>
      <li><b>Réponse vide</b> : plus acceptée. Le modèle est relancé, et l'agent te prévient s'il n'obtient rien.</li>
      <li>La même consultation demandée deux fois n'est faite qu'une fois.</li>
      <li><b>« Modèle pas téléchargé »</b> : le message donne la commande qui marche sur la tour.</li>
    </ul>
    <h2>Nouveau</h2>
    <ul>
      <li><b>Capacité « mises à jour »</b>, en lecture seule : version installée, mise à jour disponible, apps à mettre à jour. L'agent ne vérifie rien lui-même et n'installe rien.</li>
      <li>Les réponses <b>gardent leurs lignes</b> à l'affichage.</li>
      <li>Une tâche a 4 minutes au plus (au lieu de 1 min 30) : un petit modèle écrit lentement sur le Pi 5.</li>
    </ul>
    </div>
  </div>

  <section>
  <h2>À savoir</h2>
  <ul>
    <li>Un modèle de cette taille reste limité : pose des questions précises (« Est-ce que tout va bien sur la tour ? », « Y a-t-il des mises à jour ? », « Quelles apps sont installées ? »).</li>
    <li>Non vérifié de mon côté : ton vrai modèle sur ta tour. Les essais utilisent un faux modèle qui rejoue les réponses qui posaient problème.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran de la tour se recharge tout seul ; sur téléphone et PC, recharge la page.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Auto-audit : aucun nouveau point d'entrée, aucun droit nouveau. Les agents restent en lecture seule, avec la même liste fermée de capacités (une de plus, qui lit un état déjà en mémoire). Une demande hors liste est toujours refusée, y compris au dernier tour. Tout texte venant du modèle reste nettoyé et borné, ligne par ligne.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.46 · 2026-12-02</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.46.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.46 écrit');
})();

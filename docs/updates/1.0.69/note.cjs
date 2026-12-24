// Fabrique YDZ-OS-1.0.69.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.69/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.69 — Quotidien <span class="badge">Nouveauté</span></h1>
  <p class="sous">Une nouvelle page Quotidien et deux pages de plus sur l'écran. Tout ce qui notifie ou change la luminosité est éteint au départ.</p></header>

  <section>
  <h2>Courses, Pomodoro, dates, météo</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr 1fr 1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('courses.jpg')}"><figcaption>Liste de courses.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('pomodoro.jpg')}"><figcaption>Pomodoro.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('dates.jpg')}"><figcaption>Anniversaires et dates.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('meteo.jpg')}"><figcaption>Météo sur 7 jours.</figcaption></figure></div>
  <ul>
    <li><b>Liste de courses</b> partagée entre le téléphone, le PC et l'écran. Par Siri (permission « courses », décochée) : « ajoute lait, pain et œufs à la liste de courses » crée trois articles ; le raccourci ne peut qu'ajouter et lire, et une phrase douteuse n'ajoute rien.</li>
    <li><b>Anniversaires et dates</b> : rappel le jour même et, au choix, quelques jours avant ; visibles sur l'accueil et l'écran le jour J.</li>
    <li><b>Pomodoro</b> : cycles travail / pause. Il met la tour en mode Travail puis revient au mode d'avant ; il ne remplace que le mode Normal. La séance se perd si la tour redémarre.</li>
    <li><b>Météo</b> sur 7 jours, soleil et lune. <b>Alertes</b> gel, pluie, canicule (éteintes au départ), une par jour et par type au plus.</li>
  </ul>
  </section>

  <section>
  <h2>Sur l'écran de la tour</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr"><figure style="text-align:center"><img style="width:100%" src="${img('ecran-courses.jpg')}"><figcaption>La liste de courses sur l’écran : on coche, on vide.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('ecran-pomodoro.jpg')}"><figcaption>Le Pomodoro sur l’écran.</figcaption></figure></div>
  <h2>Aussi dans cette version</h2>
  <ul>
    <li><b>Luminosité selon le soleil</b> (éteinte au départ) : l'écran baisse au coucher du soleil. Elle ne fait que baisser.</li>
    <li><b>Calendrier</b> : un fichier <code>.ics</code> avec tes rappels, tes réveils qui se répètent et tes dates, sans les années de naissance.</li>
    <li><b>Résumé du soir</b> (éteint au départ) : un seul message résume les alertes de la journée, parmi les types cochés. Tes alertes continuent d'arriver tout de suite.</li>
    <li><b>Calculs par la voix</b> : « combien font 12 fois 7 », « 250 g en onces », « 20 % de 85 ». Une écriture ambiguë n'est pas comprise plutôt que mal calculée.</li>
    <li>Le service de la tour <b>redémarre quelques secondes</b> à l'installation.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : rien de grave. Aucune route nouvelle ne s'ouvre aux visiteurs, au mode Invités, aux autres Pi ni aux raccourcis (le raccourci « courses » ajoute et lit la liste, rien d'autre) ; les calculs n'exécutent rien ; le fichier de calendrier est sain. Vérifié sur 48 heures simulées : une tour qui ne règle rien se comporte comme en 1.0.68 (mêmes notifications, même mode, même luminosité, mêmes requêtes réseau). Seize constats corrigés. Les principaux : le résumé du soir reprenait le texte d'alertes dont le type était décoché ; l'état envoyé aux pages toutes les 2 secondes grossissait d'environ 5 Ko en usage courant (ramené à moins de 0,2 Ko, les listes ne sont relues que quand elles changent) ; sur téléphone, la ligne d'un anniversaire du jour était illisible ; l'option du coucher du soleil pouvait éclaircir l'écran. Une contre-vérification indépendante, après ces corrections et après la fusion avec la 1.0.68, a conclu que rien n'avait été ouvert ni cassé et relevé six points mineurs, corrigés eux aussi (une phrase douteuse créait un article de courses ; le raccourci « courses » pouvait décocher un article) ; ces dernières corrections ont été testées, sans troisième audit. Limites connues : rien n'a été essayé sur ta tour (rétroéclairage, vraie notification) ni sur un vrai iPhone (dictée Siri, import du calendrier) ; le coût de la météo est calculé, pas mesuré (même requête et même rythme qu'avant).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.69 · 2026-12-23</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.69.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.69 écrit');
})();

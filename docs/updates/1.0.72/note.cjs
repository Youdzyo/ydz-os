// Fabrique YDZ-OS-1.0.72.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.72/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.72 — Scène et fun <span class="badge">Nouveauté</span></h1>
  <p class="sous">Une nouvelle page La scène et des Bureaux plus vivants. Aucun son ni notification au départ.</p></header>

  <section>
  <h2>La scène et les jeux</h2>
  <div class="cote" style="grid-template-columns:1.25fr 1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('scene.jpg')}"><figcaption>Les Bureaux en hiver : niveau, joueurs en visite, nouvelle affiche.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('jeux.jpg')}"><figcaption>Les mini-jeux sur l’écran de la tour.</figcaption></figure></div>
  <ul>
    <li><b>Sans rien régler</b> : décor de la saison et événements datés, niveau de la tour, joueurs Minecraft en visite, astuce du jour, bulletin dit dans la scène après 19 h.</li>
    <li><b>Mini-jeux</b> : 2048, Paires et Morpion, au doigt, avec records. Une sonnerie, une alerte critique ou un message passent toujours devant.</li>
    <li><b>Agents à ton goût</b> : nom, couleur, place du bureau. <b>Ambiances sonores</b> (pluie, feu, café, forêt, nuit) : éteintes au départ.</li>
    <li>L'affiche du mur de gauche est remplacée par une affiche originale ; les prénoms des données d'exemple sont tous inventés.</li>
  </ul>
  </section>

  <section>
  <h2>Le chat, le niveau, le bulletin, l'année</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr 1fr 1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('chat.jpg')}"><figcaption>Le chat.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('niveau.jpg')}"><figcaption>Niveau et séries.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('bulletin.jpg')}"><figcaption>Bulletin des agents.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('annee.jpg')}"><figcaption>Ton année.</figcaption></figure></div>
  <ul>
    <li><b>Le chat</b> : son affection monte avec les caresses, la gamelle et les jours calmes ; des paliers débloquent accessoires et paniers. Il réagit à la météo, à l'heure et aux alertes.</li>
    <li><b>Niveau et séries</b>, quatre <b>trophées de fiabilité</b> ; rien n'enlève de points.</li>
    <li><b>Missions avec date limite</b> (rappel éteint au départ), <b>mémoire des agents</b> consultable.</li>
    <li><b>Bulletin</b> : une phrase par agent chaque jour, écrite sur la tour, sans requête ni service d'IA. <b>Ton année avec la tour</b> : calculée sur la tour, rien n'est envoyé.</li>
    <li>Le service de la tour <b>redémarre quelques secondes</b> à l'installation.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Relecture indépendante avant publication, en simulation, sans toucher à ta tour : rien de grave. Visiteurs, mode Invités, raccourcis et autres Pi n'obtiennent rien de nouveau. Vérifié sur 48 heures simulées : l'installation ne change que du décor (mêmes écritures qu'en 1.0.71, aucune notification, aucun son, aucune requête). La scène ne fuit pas sur 30 minutes simulées et garde sa cadence au calme. Quatorze constats corrigés, dont deux plus anciens que cette version : sur l'écran, un dialogue resté ouvert cachait une alerte critique et un message ; le décor d'origine contenait une affiche reprise d'une œuvre connue, remplacée par une affiche originale. Les 130 faits du « saviez-vous » ont été relus : dix reformulés, un retiré. Ces corrections et la fusion avec la 1.0.71 ont été testées, sans second audit. Limites connues : rien n'a été essayé sur un vrai Pi, un vrai écran tactile ni un vrai haut-parleur ; le coût de la scène est mesuré dans un navigateur sans carte graphique, pas sur le Pi ; l'écran de la tour, sans code, peut lire le texte des missions, le bulletin et le bilan de l'année, comme il lisait déjà la mémoire des agents.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.72 · 2026-12-24</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.72.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.72 écrit');
})();

// Fabrique YDZ-OS-1.0.74.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.74/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.74 — Tableau de bord et thèmes <span class="badge">Nouveauté</span></h1>
  <p class="sous">Un thème clair, une recherche, des favoris et des playlists. Tant que tu ne choisis rien, la tour reste sombre et orange.</p></header>

  <section>
  <h2>Thèmes et favoris</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('clair.jpg')}"><figcaption>Le thème clair, sur PC.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('favoris.jpg')}"><figcaption>Les favoris, en colonne à côté du menu.</figcaption></figure></div>
  <ul>
    <li><b>Thème clair</b> et <b>huit teintes</b> : Braise, Mousse, Lagon, Océan, Indigo, Lilas, Rose, Ardoise. <b>Quatre modes par appareil</b> : sombre, clair, comme l'appareil, selon le soleil.</li>
    <li><b>Deux teintes changent</b> : Ambre et Sauge se confondaient avec les couleurs d'alerte. Un appareil qui les avait choisies passe à Mousse et à Lagon.</li>
    <li><b>Favoris</b> : douze au plus (page, app, routine, minuteur, playlist, action), épinglés avec l'étoile de la recherche. Un favori ne donne aucun droit.</li>
    <li>Titres de page, menu de gauche, page météo et rapport du matin de l'écran : <b>cinq défauts d'affichage corrigés</b>.</li>
  </ul>
  </section>

  <section>
  <h2>Recherche, playlists, flash info</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr 1fr 1fr 2.1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('tel.jpg')}"><figcaption>Accueil en clair.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('recherche.jpg')}"><figcaption>Recherche.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('playlist.jpg')}"><figcaption>Une playlist.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('flash.jpg')}"><figcaption>Flash à heure fixe.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('accents.jpg')}"><figcaption>Les huit teintes, en sombre et en clair.</figcaption></figure></div>
  <ul>
    <li><b>Recherche</b> : pages, réglages, apps, routines, morceaux, et des phrases comme « minuteur 10 min ». Elle oublie tout au verrouillage et quand des invités arrivent.</li>
    <li><b>Playlists</b> : huit au plus ; une du matin et une du soir (éteintes au départ) qui ne lancent jamais la musique ; une action dans les routines.</li>
    <li><b>Flash info</b> : « Lire les titres » sans musique, flash à heure fixe (éteint au départ). La page dit si l'heure tombe dans la nuit de l'écran : la tour ne lit jamais la nuit.</li>
    <li>Favoris, playlists et thème entrent dans <b>l'export des réglages</b>. Le service de la tour <b>redémarre quelques secondes</b> à l'installation.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Relecture indépendante avant publication, en simulation, sans toucher à ta tour : rien de grave. Sur plus de 16 000 mesures d'accès, aucun droit n'a baissé : visiteurs, mode Invités, invité temporaire, raccourcis et autres Pi n'obtiennent rien de nouveau, et la recherche ne montre à chacun que ce qu'il pouvait déjà lire. Vérifié sur 48 heures simulées : l'installation ne lance ni musique, ni lecture, ni notification, ni requête de plus. Treize constats, dont onze corrigés : un flash à heure fixe qui tombait pendant la nuit de l'écran n'était pas lu sans que rien ne le dise ; la recherche oublie maintenant tout au verrouillage et quand des invités arrivent ; l'écran de la tour, sans code, ne voit plus où partent tes notifications ; deux teintes trop proches des couleurs d'alerte sont remplacées. Un constat était une fausse alerte, un autre est laissé (voir les limites). Ces corrections et la fusion avec la 1.0.73 ont été testées, et l'ajout à l'export des réglages relu ligne à ligne, sans second audit. Limites connues : rien n'a été essayé sur un vrai Pi, son écran ni un iPhone, et la voix est simulée ; la première fois qu'un appareil ouvre la page alors que la tour est réglée sur un autre thème que sombre, un bref éclair sombre peut passer, une seule fois ; la trace d'un flash non lu se perd si le service redémarre ; en mode Invités, l'écran rechargé joue toute la bibliothèque plutôt que la playlist en cours.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.74 · 2026-12-27</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.74.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.74 écrit');
})();

// Fabrique YDZ-OS-1.0.75.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.75/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.75 — Nouvel accueil <span class="badge">Nouveauté</span></h1>
  <p class="sous">L'accueil est refait en mosaïque. Tes favoris, post-it, minuteurs, routines et ton thème n'ont pas bougé.</p></header>

  <section>
  <h2>La mosaïque</h2>
  <div class="cote" style="grid-template-columns:2.2fr 1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('pc.jpg')}"><figcaption>Sur PC : ce qui cloche en premier, puis maintenant, la tour, ta journée, tes raccourcis.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('tel.jpg')}"><figcaption>Sur téléphone.</figcaption></figure></div>
  <ul>
    <li><b>L'en-tête</b> dit l'état de la maison en une phrase : « Tout va bien » tant qu'aucune alerte n'est en cours. Les simples rappels vont dans « À regarder ».</li>
    <li><b>Maintenant</b> (ce qui est en cours, et seulement cela), <b>La tour</b>, <b>Aujourd'hui</b>, <b>Raccourcis</b>, Niveau, Données 4G, Post-it, et tout ce que l'accueil avait déjà.</li>
    <li>Rien de l'ancien accueil n'a disparu. Trois animations sans fin sont retirées : l'accueil demande moins de travail au Pi.</li>
  </ul>
  </section>

  <section>
  <h2>Sur l'écran de la tour, et « Arranger »</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('ecran.jpg')}"><figcaption>L’écran de la tour, 1024 × 600.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('arranger.jpg')}"><figcaption>Arranger : tuiles, ordre, taille.</figcaption></figure></div>
  <ul>
    <li><b>Arranger l'accueil</b> : les tuiles affichées, leur ordre, leur taille, au doigt ou avec les boutons. « Remettre d'origine » annule tout.</li>
    <li><b>Une disposition par appareil</b> : téléphone, PC, écran de la tour. Depuis l'écran, sans code, on n'arrange que l'écran.</li>
    <li>Une tuile masquée ne cache jamais une alerte, un rappel, une sonnerie ni un message.</li>
    <li>Corrigé : à 1024 × 600, favoris et minuteurs tiennent ensemble ; sur la page Apps, la barre de favoris lance de nouveau. Le service de la tour <b>redémarre quelques secondes</b> à l'installation.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Relecture indépendante avant publication, en simulation, sans toucher à ta tour : rien de grave. Sur plus de 16 000 mesures d'accès, aucun droit n'a baissé : visiteurs, mode Invités, invité temporaire, raccourcis et autres Pi ne voient ni n'arrangent rien, et l'écran de la tour, sans code, n'arrange que sa propre disposition. Aucune tuile ne montre à quelqu'un ce qu'il ne pouvait pas déjà lire ; derrière l'écran de verrouillage, rien de l'accueil ne reste dans la page. Toutes les tuiles masquées, une alerte critique, une sonnerie, un rappel, un message et une mise à jour prête restent visibles, et « Arrêter » marche toujours au doigt. Vérifié sur 48 heures simulées : mêmes écritures, mêmes requêtes et mêmes notifications qu'en 1.0.74 ; la page ouverte ne coûte pas un octet de plus. Huit constats, dont un moyen : sur l'écran de la tour, sans code, un nouveau bouton permettait de retirer un favori de tous les appareils ; il n'y est plus. Les corrections ont été testées et relues, sans second audit ; les 48 heures simulées n'ont pas été rejouées après elles. Limites connues : rien n'a été essayé sur un vrai Pi, son écran tactile ni un iPhone ; si deux appareils arrangent l'accueil dans la même demi-seconde, un des deux changements est perdu ; le bandeau d'un flash info passe par-dessus les tuiles le temps du flash ; sur téléphone, la page d'origine est longue (masque ce qui ne te sert pas).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.75 · 2026-12-27</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.75.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.75 écrit');
})();

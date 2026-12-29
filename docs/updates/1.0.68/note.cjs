// Fabrique YDZ-OS-1.0.68.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.68/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.68 — Écran vivant <span class="badge">Nouveauté</span></h1>
  <p class="sous">L'écran de la tour devient un tableau de la maison que tu pilotes depuis ton téléphone, dans la nouvelle page Écran.</p></header>

  <section>
  <h2>Message, télécommande, tableau</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr"><figure style="text-align:center"><img style="width:100%" src="${img('message.jpg')}"><figcaption>Un message envoyé depuis le téléphone.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('tableau.jpg')}"><figcaption>Post-it, comptes à rebours et minuteurs favoris sur l’écran.</figcaption></figure></div>
  <ul>
    <li><b>Message sur l'écran</b> : depuis le téléphone, le PC ou Siri (permission « message », décochée). La nuit ou pendant une alerte critique, il attend ; « Réveiller l'écran » demande ton code.</li>
    <li><b>Télécommande</b> : choisir la page affichée, précédente / suivante, veille, rallumer, luminosité si l'écran la permet. Une alerte critique, une sonnerie ou un message lèvent la veille.</li>
    <li><b>Carrousel</b> : l'écran fait défiler les pages que tu choisis.</li>
    <li><b>Veilleuse</b> : l'écran devient une lumière douce (6 teintes, de 15 minutes à 8 heures), aussi par Siri (permission « écran », décochée). <b>Économiseurs</b> : volets, étoiles, aquarium.</li>
    <li><b>Tableau</b> : post-it avec « Fait », comptes à rebours (« Vacances J-12 »), minuteurs favoris en un appui.</li>
    <li><b>Parler à la tour</b> : commence par « affiche le message » ou « écris sur l'écran », puis un texte court. Avec une virgule, un « et », une heure ou un jour, mets deux-points devant. Un message avec « ? », « ne », « pas » ou « plus » ne s'affiche pas.</li>
  </ul>
  </section>

  <section>
  <h2>Invités</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr"><figure style="text-align:center"><img style="width:100%" src="${img('wifi.jpg')}"><figcaption>La carte Wi-Fi, 5 minutes sur l’écran.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('invites.jpg')}"><figcaption>Le mode Invités : l’heure, la météo, les minuteurs.</figcaption></figure></div>
  <ul>
    <li><b>Carte Wi-Fi</b> : un QR sur l'écran pendant 5 minutes, à ta demande et avec ton code ; les invités visent le code, sans rien taper.</li>
    <li><b>Mode Invités</b> : agenda, rappels, post-it, appareils, apps et alertes détaillées sont cachés. Il faut ton code pour en sortir (si tu en as choisi un).</li>
  </ul>
  <h2>Ce qui change sans que tu ne règles rien</h2>
  <ul>
    <li><b>Wi-Fi invités</b> : ton réseau est gardé, mais le QR permanent n'existe plus, le QR ne s'affiche plus sur ton téléphone, et ton code PIN est demandé pour enregistrer le réseau ou montrer la carte. Une note le dit une fois dans la page.</li>
    <li>Le mot de passe du Wi-Fi invités doit faire 8 à 63 caractères simples (sans accent ni émoji).</li>
    <li>Le service de la tour <b>redémarre quelques secondes</b> à l'installation.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucune faille grave. Le mot de passe du Wi-Fi invités ne sort que par un seul chemin (la carte, sur l'écran de la tour, pendant 5 minutes) ; le mode Invités ne se quitte pas sans ton code ; les deux nouvelles permissions Siri sont séparées et décochées. Quinze constats corrigés. Les principaux : un écran mis en veille par la télécommande pouvait rester noir pendant une alerte critique ; une carte de rappel passait sous une alerte critique ; en mode Invités, l'écran pouvait lire toute la bibliothèque de photos ; « parler à la tour » affichait des phrases rapportées ou à retardement ; un raccourci pouvait rallumer l'écran la nuit sans borne ou remplir la file de messages. Une contre-vérification indépendante des corrections a conclu « publiable » et relevé six points mineurs, corrigés eux aussi (veilleuse par raccourci bornée par nuit, veille que seul un toucher, une alerte, une sonnerie ou un message lèvent, alerte d'un autre Pi mal identifié) ; ces dernières corrections ont été testées, sans troisième audit. Limites connues : rien n'a été essayé sur ton vrai écran (la veille par la télécommande est un calque noir, la dalle reste alimentée ; le coût de la veilleuse et des économiseurs sur le Pi n'est pas mesuré) ; le QR n'a pas été lu par un vrai téléphone ; la façon dont Siri transcrit « deux-points » n'a pas été vérifiée ; sous la formule « affiche le message », un texte ambigu s'affiche quand même.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.68 · 2026-12-23</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.68.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.68 écrit');
})();

// Fabrique YDZ-OS-1.0.63.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.63/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.63 — Vie quotidienne <span class="badge">Nouveauté</span></h1>
  <p class="sous">Le deuxième lot de ta liste d'idées : rappels, lever de soleil, modes Vacances et Travail, musique.</p></header>

  <section>
  <h2>Rappels</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('rappels.jpg')}"><figcaption>Les rappels, sur téléphone (exemples).</figcaption></figure>
  <div><ul>
    <li><b>Rappels récurrents</b> : chaque jour, certains jours, une semaine sur deux, chaque mois. À l'heure dite, une carte s'affiche sur l'écran de la tour et sur l'accueil, jusqu'à « Fait ». En option : une sonnerie courte et une notification sur ton téléphone.</li>
    <li><b>Rendez-vous</b> : une date, une heure, une fois ; ils apparaissent aussi dans le rapport du matin. Un rendez-vous saisi sur la tour n'est jamais envoyé ailleurs.</li>
    <li>20 rappels au plus. La nuit, pas de son : la carte attend le matin.</li>
  </ul>
  <h2>Réveil « lever de soleil »</h2>
  <figure><img src="${img('aube.jpg')}"><figcaption>L'écran de la tour à mi-course.</figcaption></figure>
  <ul><li>Option par réveil : pendant les 10, 20 ou 30 minutes d'avant, l'écran passe doucement du noir à une lumière chaude. Toucher l'écran éteint la lumière ; <b>le réveil sonne quand même à l'heure</b>.</li></ul>
  </div></div>
  </section>

  <section>
  <h2>Modes Vacances et Travail</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('vacances.jpg')}"><figcaption>Le mode Vacances.</figcaption></figure>
  <div><ul>
    <li><b>Vacances</b> (jusqu'à une date de retour, 30 jours au plus) : écran éteint, musique coupée, économie de données, réveils et rappels muets, <b>alertes renforcées</b>. Le jour du retour à midi, la tour passe en mode Absent et te prévient : rien ne se rallume tant que tu n'es pas revenu au mode Normal. Jamais par un raccourci Siri.</li>
    <li><b>Travail</b> (1 h, 2 h, 4 h ou jusqu'à une heure) : notifications en silence, sauf les critiques, la chaleur, le disque et un Pi qui ne répond plus ; un résumé à la fin. « Dis Siri, mode travail » marche.</li>
  </ul>
  <h2>Musique</h2>
  <ul>
    <li><b>Pause automatique</b> quand une alerte critique de la tour arrive (reprise à la main).</li>
    <li><b>Volume de nuit</b> : baisse la nuit, revient le matin. <b>Désactivé par défaut</b> : Réglages → Musique.</li>
    <li><b>Morceau en cours</b> sur l'écran de la tour, avec un bouton pause.</li>
  </ul>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </div></div>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucune faille d'accès, aucune alerte de sécurité perdue. Treize constats corrigés avant publication. Les principaux : un raccourci Siri (« bonne nuit ») pouvait défaire le mode Vacances sans rien dire (un raccourci ne change plus de mode pendant Vacances) ; avec trois réveils rapprochés et le lever de soleil, le troisième sonnait écran éteint (un réveil rallume toujours l'écran) ; à la fin des Vacances, la musique repartait et l'écran se rallumait même maison vide (la tour passe en mode Absent et te prévient) ; une horloge un instant en avance rendait rappels et réveils muets (corrigé aussi pour les réveils existants). Ces corrections ont été testées et les preuves de l'auditeur rejouées, sans second audit. Rien n'a été essayé sur la vraie tour : dis-moi si la lumière du lever de soleil ou une carte de rappel ne s'affiche pas comme sur les images.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.63 · 2026-12-12</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.63.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.63 écrit');
})();

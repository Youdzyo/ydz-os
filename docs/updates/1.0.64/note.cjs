// Fabrique YDZ-OS-1.0.64.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.64/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.64 — Rapports et historique <span class="badge">Nouveauté</span></h1>
  <p class="sous">Le troisième lot de ta liste d'idées : rapport de la semaine, graphiques, export, journal des alertes.</p></header>

  <section>
  <h2>Graphiques sur 12 mois et rapport de la semaine</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('graphiques.jpg')}"><figcaption>Les graphiques de la page Rapport (chiffres d’exemple).</figcaption></figure>
  <div><ul>
    <li><b>Graphiques</b> : température (moyenne et pic), données 4G avec la ligne de ton forfait, temps de fonctionnement, sauvegardes, alertes. Touche une colonne pour lire sa valeur. Ils se remplissent au fil des mois.</li>
    <li><b>Comparaison avec le même mois de l'an dernier</b> quand il existe (13 mois gardés).</li>
    <li><b>Rapport de la semaine</b> chaque lundi matin dès 08:00 : plus court que celui du mois, comparé à la semaine d'avant. Une notification te prévient, un aperçu s'affiche dans le rapport du matin. Si la tour était éteinte le lundi, il est annoncé au rallumage, jusqu'au mercredi.</li>
  </ul>
  <figure style="text-align:center"><img style="width:48%" src="${img('semaine.jpg')}"><figcaption>Le rapport de la semaine.</figcaption></figure>
  </div></div>
  </section>

  <section>
  <h2>Journal des alertes et export</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('journal.jpg')}"><figcaption>Le journal des alertes, filtré.</figcaption></figure>
  <div><ul>
    <li><b>Journal des alertes</b> : les alertes des 90 derniers jours (500 au plus), filtrées par type, gravité, période, avec une recherche. Une alerte retenue par un mode y figure à sa vraie heure.</li>
    <li><b>Enregistrer en PDF</b> : une mise en page A4 claire ; sur téléphone et PC, c'est l'impression du navigateur qui fait le PDF.</li>
    <li><b>Exporter les chiffres (CSV)</b> pour un tableur.</li>
  </ul>
  <figure style="text-align:center"><img style="width:55%" src="${img('pdf.jpg')}"><figcaption>La page imprimée.</figcaption></figure>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </div></div>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucune faille d'accès, aucune alerte perdue ou retardée, et le rapport du mois donne les mêmes chiffres qu'avant. Douze constats corrigés. Les principaux : l'annonce « le rapport de la semaine est prêt » pouvait se répéter après une coupure de courant ; le nouveau journal des alertes pouvait se vider si la tour démarrait avec une horloge fausse ; une alerte au texte abîmé pouvait bloquer l'écriture du journal. Le journal ne garde ni adresses, ni noms d'appareils, ni titres de rendez-vous. Ces corrections ont été testées et les preuves de l'auditeur rejouées, sans second audit. Limites connues : un recul bref de l'horloge peut ranger quelques compteurs dans la semaine d'avant ; rien n'a été essayé sur la vraie tour, et l'impression en PDF dépend du navigateur de ton téléphone ou de ton PC.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.64 · 2026-12-23</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.64.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.64 écrit');
})();

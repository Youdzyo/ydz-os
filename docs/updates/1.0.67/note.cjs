// Fabrique YDZ-OS-1.0.67.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.67/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.67 — Apps maîtrisées <span class="badge">Nouveauté</span></h1>
  <p class="sous">De quoi tenir tes apps en laisse sans taper une commande. Rien ne change tant que tu ne règles rien.</p></header>

  <section>
  <h2>Limites, horaires, suspension, santé</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('limites.jpg')}"><figcaption>La fiche d’une app : suspendre, limites.</figcaption></figure><figure style="text-align:center"><img style="width:62%" src="${img('sante.jpg')}"><figcaption>L’onglet Santé des apps (exemple).</figcaption></figure></div>
  <ul>
    <li><b>Limites par app</b> (avec ton code) : processeur et mémoire, l'usage réel à côté. Si l'app ne tient pas, la tour retire la limite, relance l'app et te prévient.</li>
    <li><b>Mémoire sur Raspberry Pi OS</b> : la limite de mémoire demande une option du noyau, sans doute absente chez toi ; la tour le détecte et affiche quoi ajouter. La limite de processeur marche sans rien changer.</li>
    <li><b>Heures d'ouverture</b> (avec ton code) : « arrêter à 23:00, démarrer à 07:30 ». Un arrêt ou un démarrage à la main est respecté.</li>
    <li><b>Suspendre / Reprendre</b> : gèle une app gourmande en un appui, depuis sa fiche ou le panneau « Qui utilise le processeur ».</li>
    <li><b>Santé des apps</b> : état, processeur, mémoire, redémarrages, temps de réponse ; alerte douce quand une app redémarre en boucle.</li>
  </ul>
  </section>

  <section>
  <h2>Données, journal, mises à jour, permissions</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('donnees.jpg')}"><figcaption>Données par app.</figcaption></figure><figure style="text-align:center"><img style="width:62%" src="${img('permission.jpg')}"><figcaption>Quand une mise à jour demande un nouvel accès.</figcaption></figure></div>
  <ul>
    <li><b>Données par app</b> : quelles apps consomment, aujourd'hui, 7 jours, ce mois (réseau de la maison compris).</li>
    <li><b>Journal de chaque app</b> (avec ton code) : 200 dernières lignes, mots de passe masqués, « Copier pour l'assistant ». Relis avant de partager.</li>
    <li><b>Mise à jour groupée</b> : coche plusieurs apps, une seule action.</li>
    <li><b>Permissions</b> : la fiche d'une app dit en clair ce qu'elle a le droit de faire sur la tour. Si une mise à jour lui donne un nouvel accès, tu choisis : mettre à jour sans, ou accepter (avec ton code).</li>
    <li><b>Pas construit</b> : le « démarrage en douceur » après une coupure ; il aurait laissé tes apps à terre si YDZ tombait.</li>
  </ul>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucune faille d'accès. Le point essentiel est vérifié contre le vrai code de la version précédente : sans rien régler, cette version lance exactement les mêmes commandes sur les 135 apps du catalogue ; elle n'arrête, ne suspend ni ne limite aucune app déjà installée. Douze constats corrigés. Les principaux : le contrôle d'une limite la retirait à tort (pour trois apps, aucune limite ne pouvait tenir) ; le lecteur de permissions ne voyait pas deux façons d'écrire un accès sensible ; refuser un nouvel accès bloquait aussi les correctifs de l'app. Ces corrections ont été testées et les preuves de l'auditeur rejouées, sans second audit. Limites connues : rien n'a été essayé avec un vrai Docker ni sur un vrai Pi (suspension, limites réellement appliquées) ; une limite protège la tour, ce n'est pas une barrière de sécurité ; le masquage du journal d'une app est incomplet, relis-le avant de le partager ; le lecteur de permissions a été vérifié contre Docker Compose 5.7, celui de ta tour peut lire certaines écritures autrement.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.67 · 2026-12-23</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.67.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.67 écrit');
})();

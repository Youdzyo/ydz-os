// Fabrique YDZ-OS-1.0.66.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.66/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.66 — Diagnostic et santé du Pi <span class="badge">Nouveauté</span></h1>
  <p class="sous">Une nouvelle page Santé, sept nouveautés : le premier lot de mes 58 idées.</p></header>

  <section>
  <h2>Tout vérifier</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('diagnostic.jpg')}"><figcaption>La page Santé après « Tout vérifier » (exemple).</figcaption></figure>
  <div><ul>
    <li><b>Tout vérifier</b> : une vingtaine de contrôles (heure, réseau, place, mémoire, température, alimentation, disques, Docker, services, sauvegarde, mises à jour, apps, processeur…), chacun vert, à surveiller ou en problème, avec une phrase en clair et un conseil.</li>
    <li><b>Le fichier de diagnostic</b> (avec ton code) : un fichier texte à m'envoyer quand quelque chose cloche. Ni code, ni mot de passe, ni jeton, ni adresse, ni nom d'appareil.</li>
  </ul>
  <figure><img src="${img('fichier.jpg')}"><figcaption>Le début du fichier de diagnostic.</figcaption></figure>
  <ul>
    <li><b>Journal du service</b> : les dernières lignes des journaux de YDZ, avec ton code. Jetons, mots de passe et adresses masqués ; relis-le avant de le partager.</li>
    <li><b>Intégrité</b> : une fois par jour, la tour vérifie que ses propres fichiers n'ont pas changé. Si c'est toi, un bouton l'accepte (avec ton code).</li>
  </ul>
  </div></div>
  </section>

  <section>
  <h2>Alimentation, disques, fiche du Pi, agenda</h2>
  <div class="cote"><figure style="text-align:center"><img style="width:62%" src="${img('sante.jpg')}"><figcaption>Alimentation, santé des disques, fiche du Pi.</figcaption></figure><figure style="text-align:center"><img style="width:62%" src="${img('agenda.jpg')}"><figcaption>L’agenda de la tour.</figcaption></figure></div>
  <ul>
    <li><b>Alimentation</b> : la tour dit si le Pi manque de courant, s'il en a manqué depuis le démarrage, s'il est bridé par la chaleur, avec la tension à l'entrée. Une alerte part quand un manque est vu en direct.</li>
    <li><b>Santé des disques</b> : usure, erreurs, lecture seule, température ; essai de vitesse d'écriture à la demande.</li>
    <li><b>Fiche du Pi</b> et <b>mises à jour du système en attente</b>, comptées sans Internet. La tour ne les installe pas : elle montre la commande.</li>
    <li><b>Agenda de la tour</b> : ce qu'elle va faire et quand, « cette nuit » en avant.</li>
  </ul>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucune faille d'accès, et le fichier de diagnostic ne laisse sortir aucun secret (liste blanche, vérifiée avec dix-neuf secrets posés exprès). Seize constats corrigés. Les principaux étaient de fausses alertes qui seraient parties sur une tour saine : « a manqué de courant » à chaque redémarrage, alerte critique pour un disque monté exprès en lecture seule, alerte d'intégrité pour un geste légitime. Désormais, sur une tour où rien de nouveau ne se passe, cette mise à jour ne déclenche aucune alerte. Ces corrections ont été testées et les preuves de l'auditeur rejouées, sans second audit. Limites connues : rien n'a été vérifié sur un vrai Pi (lecture de la tension, de l'usure des disques, du micrologiciel : dis-moi si une valeur te paraît fausse) ; le masquage du journal est un filet, relis-le avant de le partager ; le contrôle d'intégrité ne protège pas contre quelqu'un qui aurait déjà tous les droits sur la tour.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.66 · 2026-12-23</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.66.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.66 écrit');
})();

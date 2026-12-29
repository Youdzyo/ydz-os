// Fabrique YDZ-OS-1.0.73.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.73/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.73 — Home lab et sécurité <span class="badge">Nouveauté</span></h1>
  <p class="sous">Une nouvelle page Labo, et un verrouillage qui marche vraiment. Aucune alerte ni sonde au départ.</p></header>

  <section>
  <h2>Ce qui change sans rien régler</h2>
  <div class="cote" style="grid-template-columns:1.6fr 1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('pi.jpg')}"><figcaption>Labo › Les Pi : tous tes Pi côte à côte.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('maison.jpg')}"><figcaption>Labo › Maison, sur l’écran de la tour.</figcaption></figure></div>
  <ul>
    <li><b>Le verrouillage automatique marche vraiment</b> : la tour compte elle-même. Un téléphone ou un PC resté sans rien faire plus longtemps que ton réglage (15 minutes si tu n'y as jamais touché) redemande le code. <b>Tu taperas ton code plus souvent qu'avant.</b> L'écran de la tour n'est pas concerné.</li>
    <li><b>Un second geste avant ce qui efface</b> (14 actions) : tenir 2 secondes, ou retaper le nom de l'app.</li>
    <li><b>Les changements arrivent en direct</b> sur téléphone et PC, pour moins de 1 Mo par heure contre 15 environ avant. Sur téléphone, processeur et température bougent toutes les 6 secondes au lieu de 3.</li>
    <li>Le lien secret des visiteurs ne s'affiche plus sur l'écran de la tour sans le code.</li>
  </ul>
  </section>

  <section>
  <h2>Labo</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr 1fr 1fr 1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('bilan.jpg')}"><figcaption>Bilan de sécurité.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('sondes.jpg')}"><figcaption>Sondes.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('invite.jpg')}"><figcaption>Ce que voit un invité.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('apercu.jpg')}"><figcaption>Aperçu d’un import.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('verrou.jpg')}"><figcaption>Tour verrouillée.</figcaption></figure></div>
  <ul>
    <li><b>Les Pi</b> côte à côte, <b>Maison</b> par pièce, alerte « un Pi décroche souvent » (éteinte au départ).</li>
    <li><b>Sondes</b> : la tour vérifie qu'une adresse répond ; historique sur 30 jours, coût 4G affiché ; alerte éteinte au départ.</li>
    <li><b>Sécurité</b> : un bilan noté sur 100 en 19 points, sans rien balayer. <b>Connexions</b> : qui, d'où, quand, et « déconnecter ».</li>
    <li><b>Invités</b> : un code à 8 chiffres, de 1 heure à 7 jours, avec seulement ce que tu coches. Changer ton code PIN les retire.</li>
    <li><b>Emporter</b> : export chiffré par une phrase, import avec aperçu et annulation. Phrase perdue, fichier perdu.</li>
    <li><b>Page d'état pour les visiteurs</b>, éteinte au départ. Le service de la tour <b>redémarre quelques secondes</b> à l'installation.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit de sécurité indépendant avant publication, en simulation, sans toucher à ta tour : rien de grave. Sur près de 12 000 mesures d'accès, aucun droit n'a baissé : visiteurs, mode Invités, raccourcis et autres Pi n'obtiennent rien de nouveau. Vérifié sur 48 heures simulées : sans rien régler, aucune sonde, aucune notification, aucune commande. Vingt constats corrigés, dont : le verrouillage est maintenant tenu par la tour elle-même, plus seulement par la page ; l'aperçu d'un import montre la vraie différence et rien d'autre ne peut être écrit ; les faux codes d'invité ne bloquent jamais ton code PIN ; les sondes refusent les adresses de la tour et de Docker ; l'écran de la tour, sans code, ne montre plus les adresses des cibles ni le lien secret des visiteurs. Une contre-vérification indépendante des corrections et de la fusion avec la 1.0.72 a conclu « publiable » : aucun droit en baisse sur les mêmes mesures, 60 fichiers d'import piégés sans aucun changement muet ; ses trois remarques mineures sont corrigées (une connexion coupée sans bruit est vue en 30 secondes au plus, un flux en erreur rend sa place, aucune lecture ne repousse plus le verrou). Limites connues : rien n'a été essayé sur un vrai Pi ; le flux en direct est essayé dans Chromium, pas dans Safari sur iPhone ; le coût 4G des sondes est un ordre de grandeur ; le chiffrement de l'export tient à ta phrase : phrase perdue, fichier perdu.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.73 · 2026-12-27</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.73.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.73 écrit');
})();

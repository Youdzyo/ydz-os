// Fabrique YDZ-OS-1.0.38.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.38/note.cjs   (demande Playwright + Chromium)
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
  h1{font-size:23px;margin:4px 0 2px} .sous{color:#6b5a4c;font-size:13px;margin:0}
  h2{font-size:13.5px;text-transform:uppercase;letter-spacing:.8px;color:#c8592b;margin:13px 0 6px;border-left:4px solid #d9713f;padding-left:8px;break-after:avoid}
  ul{margin:6px 0;padding-left:18px} li{margin:5px 0;font-size:12.5px;line-height:1.5}
  p{font-size:12.5px;line-height:1.5;margin:6px 0}
  img{width:100%;border:1px solid #e0d2c2;border-radius:10px;display:block}
  figure{margin:0;break-inside:avoid}
  figcaption{font-size:11px;color:#6b5a4c;margin-top:5px;text-align:center}
  .grand{margin:4px auto 6px;width:88%}
  .trio{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:10px 0 4px}
  .duo{display:grid;grid-template-columns:1.5fr 1fr;gap:16px;align-items:start;margin-top:8px}
  .editeur{width:52%;margin-top:6px}
  .badge{display:inline-block;background:#f3e3d6;color:#a84d22;border-radius:20px;padding:2px 10px;font-size:11px;font-weight:600;margin-left:8px;vertical-align:middle}
  .secu{background:#f6efe8;border:1px solid #e6d6c6;border-radius:8px;padding:10px 14px;font-size:11.5px;line-height:1.5;color:#4a3a2c;margin-top:8px;break-inside:avoid}
  .suite{background:#fdf6ec;border:1px solid #ecd9b8;border-radius:8px;padding:8px 14px;margin-top:10px;break-inside:avoid}
  .suite p{font-size:12px}
  .nuit{display:grid;grid-template-columns:1.3fr 1fr;gap:16px;align-items:center}
  section{break-inside:avoid}
  footer{margin-top:8px;border-top:1px solid #e6d6c6;padding-top:8px;font-size:10px;color:#9a8575;display:flex;justify-content:space-between}
</style></head><body>
  <header><div class="kicker">YDZ OS · Note de mise à jour</div>
  <h1>1.0.38 — Les Bureaux de Claude sur tes dessins <span class="badge">Interface</span></h1>
  <p class="sous">Ton décor au pixel près, tes 24 personnages détourés et animés : l'écran « Agents » est refait de zéro.</p></header>

  <figure class="grand"><img src="${img('ecran-jour.jpg')}">
    <figcaption>L'écran de la tour : Scout a une question, Pixel est venu l'aider ; Docteur travaille, un agent de l'appli Claude est au tableau</figcaption></figure>

  <h2>Ce qui change à l'écran</h2>
  <ul>
    <li><b>Ton décor, tel quel</b> : affiché sans aucune retouche, net sur tous les écrans, sans déformation.</li>
    <li><b>Tes 24 personnages, animés</b> : découpe refaite (contour net, plus de halo), marche dans les quatre directions. Seules les jambes bougent ; le reste du dessin est intact.</li>
    <li><b>Assis à leur écran</b> : chaque agent a son bureau et sa chaise, de dos, face à son écran. L'écran vit : code qui défile, ✓ quand c'est fini, ? ou ! quand il est bloqué.</li>
    <li><b>Ils ne traversent plus les bureaux</b> : ils marchent dans les allées, tiennent leur droite, et passent derrière les meubles.</li>
    <li><b>Une vie de bureau</b> : fontaine à eau, tableau à post-it, bibliothèque, imprimante, fenêtres, visite à un collègue.</li>
    <li><b>La boîte de dialogue dit vrai</b> : c'est l'agent qui se lève pour aider qui parle (avant, toujours « Docteur »).</li>
  </ul>

  <div class="trio">
    <figure><img src="${img('entraide.jpg')}"><figcaption>Un agent bloqué fait signe : un collègue libre vient l'aider</figcaption></figure>
    <figure><img src="${img('tache-terminee.jpg')}"><figcaption>Tâche finie : confettis, puis un post-it au tableau</figcaption></figure>
    <figure><img src="${img('porte.jpg')}"><figcaption>Recrues et agents de l'appli Claude entrent par la porte vitrée</figcaption></figure>
  </div>

  <section>
  <h2>Ambiance</h2>
  <div class="nuit">
    <div>
      <p>L'horloge murale est <b>à l'heure</b>.</p>
      <p>La <b>nuit</b>, l'<b>aube</b> et le <b>soir</b> se voient par les fenêtres ; la nuit, les écrans allumés éclairent la pièce.</p>
      <p>En décembre, il <b>neige</b> dehors.</p>
      <p>Le réglage « Ambiance » (Auto, Jour, Nuit) de la page Agents est conservé.</p>
    </div>
    <figure><img src="${img('scene-nuit.jpg')}"><figcaption>La nuit : ciel étoilé, lueur des écrans</figcaption></figure>
  </div>
  </section>

  <section>
  <h2>Un portrait par agent</h2>
  <div class="duo">
    <div>
      <ul>
        <li>Le panneau « Équipe d'agents » de l'écran et les cartes de la page <b>Agents</b> montrent le <b>portrait</b> de chacun.</li>
        <li>Dans <b>Agents</b>, l'icône <b>palette</b> d'une carte montre son personnage <b>animé</b>, avec son nom, sa couleur et sa personnalité.</li>
        <li>Fonctionne au doigt comme à la souris (téléphone et PC).</li>
      </ul>
      <figure class="editeur"><img src="${img('editeur.jpg')}"><figcaption>La fiche d'un agent, avec son personnage animé</figcaption></figure>
    </div>
    <figure><img src="${img('personnages.jpg')}"><figcaption>Tes 24 personnages, découpés (face, dos, profil)</figcaption></figure>
  </div>
  <div class="suite"><p><b>Pour la 1.0.39 — choisir le personnage de chaque agent.</b> Ce choix doit être enregistré par le service de la tour : cette partie sort après son audit de sécurité indépendant. D'ici là, chaque agent a le personnage de son bureau ; le choix parmi les 24 apparaîtra tout seul dans la fiche de l'agent.</p></div>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li><b>Téléphone, PC</b> : recharge la page.</li>
    <li><b>Écran de la tour</b> : il garde l'ancienne interface tant qu'il n'est pas relancé. Sans clavier : <b>Réglages → Écran → « Afficher le curseur de la souris »</b>, bascule-le puis remets-le (l'écran se recharge à chaque fois). Ou redémarre la tour. La 1.0.39 le fera toute seule.</li>
    <li>Le service de la tour ne redémarre pas. Ce paquet contient aussi tout ce qui est sorti depuis la 1.0.31 (palette, raccourcis, couleur d'accent, Historique au menu, favoris d'apps).</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Interface uniquement : aucun fichier du service de la tour dans ce paquet, aucun nouveau point d'entrée, aucun port. Ce que la scène reçoit (noms, couleurs, états, tâches) est vérifié et borné avant d'être dessiné : noms coupés, couleurs au format #RRGGBB, états inconnus ignorés, nombre d'agents plafonné. Rien n'est inséré dans la page comme du HTML ; rien ne s'accumule quand l'écran n'est pas visible. Auto-audit rigoureux et tests de régression au vert. Le choix du personnage touche le service de la tour : il n'est pas dans ce paquet et attend son audit indépendant (1.0.39).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.38 · 2026-12-01</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.38.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.38 écrit');
})();

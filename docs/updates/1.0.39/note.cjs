// Fabrique YDZ-OS-1.0.39.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.39/note.cjs   (demande Playwright + Chromium)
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
  h2{font-size:13.5px;text-transform:uppercase;letter-spacing:.8px;color:#c8592b;margin:14px 0 6px;border-left:4px solid #d9713f;padding-left:8px;break-after:avoid}
  ul{margin:6px 0;padding-left:18px} li{margin:5px 0;font-size:12.5px;line-height:1.5}
  p{font-size:12.5px;line-height:1.5;margin:6px 0}
  img{width:100%;border:1px solid #e0d2c2;border-radius:10px;display:block}
  figure{margin:0;break-inside:avoid}
  figcaption{font-size:11px;color:#6b5a4c;margin-top:5px;text-align:center}
  .grand{margin:4px auto 6px;width:84%}
  .trio{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:8px 0 4px}
  .duo{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:8px 0 4px}
  .cote{display:grid;grid-template-columns:1.25fr 1fr;gap:16px;align-items:center}
  .badge{display:inline-block;background:#f3e3d6;color:#a84d22;border-radius:20px;padding:2px 10px;font-size:11px;font-weight:600;margin-left:8px;vertical-align:middle}
  .secu{background:#f6efe8;border:1px solid #e6d6c6;border-radius:8px;padding:10px 14px;font-size:11.5px;line-height:1.5;color:#4a3a2c;margin-top:10px;break-inside:avoid}
  .suite{background:#fdf6ec;border:1px solid #ecd9b8;border-radius:8px;padding:8px 14px;margin-top:10px;break-inside:avoid}
  .suite p{font-size:12px}
  section{break-inside:avoid}
  footer{margin-top:10px;border-top:1px solid #e6d6c6;padding-top:8px;font-size:10px;color:#9a8575;display:flex;justify-content:space-between}
</style></head><body>
  <header><div class="kicker">YDZ OS · Note de mise à jour</div>
  <h1>1.0.39 — Le patron, le chat et des bulles qui parlent <span class="badge">Interface</span></h1>
  <p class="sous">Les Bureaux de Claude prennent vie : le patron sort de son bureau pour aider, on lit ce que chacun dit, et un chat se promène.</p></header>

  <figure class="grand"><img src="${img('ecran.jpg')}">
    <figcaption>Scout a une question : le patron est sorti de son bureau et lui répond. Le panier du chat est dans le coin, en bas à droite.</figcaption></figure>

  <h2>Le patron, c'est Claude</h2>
  <ul>
    <li>C'est ton <b>personnage au chapeau noir</b>. Son bureau est derrière la <b>porte du mur de droite, sous l'horloge</b>.</li>
    <li>Un agent est coincé (une erreur, une question) : il se lève et fait signe ; la porte s'ouvre, Claude sort, vient se tenir à côté de lui, puis retourne dans son bureau.</li>
    <li>Deux agents coincés : il commence par celui qui a une erreur, puis va voir l'autre. Avant, c'était un collègue libre qui se levait.</li>
  </ul>

  <h2>Les bulles disent de quoi ils parlent</h2>
  <div class="trio">
    <figure><img src="${img('patron-porte.jpg')}"><figcaption>La porte s'ouvre, le patron sort</figcaption></figure>
    <figure><img src="${img('question.jpg')}"><figcaption>L'agent pose sa vraie question…</figcaption></figure>
    <figure><img src="${img('reponse.jpg')}"><figcaption>…et le patron répond</figcaption></figure>
  </div>
  <ul>
    <li>Plus de petits points : celui qui <b>travaille</b> dit son étape en cours, celui qui a <b>fini</b> dit « Terminé ! », puis « Fait : … » en collant son post-it.</li>
    <li>Les agents de l'appli Claude disent ce qu'ils font ; deux collègues sans tâche <b>papotent</b>. À la fontaine, la <b>goutte d'eau</b> est en couleurs.</li>
  </ul>

  <section>
  <h2>Le chat du bureau</h2>
  <div class="cote">
    <div class="duo">
      <figure><img src="${img('chat-bureau.jpg')}"><figcaption>Il saute sur un bureau se faire caresser</figcaption></figure>
      <figure><img src="${img('chat-panier.jpg')}"><figcaption>Il dort dans son panier</figcaption></figure>
    </div>
    <ul>
      <li>Son <b>panier</b> est dans le coin en bas à droite : il y dort, surtout la nuit.</li>
      <li>Il se <b>promène</b>, s'assoit dans un coin tranquille, miaule.</li>
      <li>Il saute sur le bureau d'un agent pour se faire <b>caresser</b>, et vient se <b>frotter aux jambes</b>.</li>
      <li>Ce chat-là, je l'ai dessiné : il n'y en avait pas dans tes planches. Dessine le tien, je le mets à sa place.</li>
    </ul>
  </div>
  </section>

  <section>
  <h2>Corrigé, et l'affiche</h2>
  <div class="trio" style="grid-template-columns:repeat(4,1fr)">
    <figure><img src="${img('porte.jpg')}"><figcaption>On passe <b>sous</b> le cadre de la porte</figcaption></figure>
    <figure><img src="${img('vitre-plante.jpg')}"><figcaption>La nuit : la vitre derrière la plante…</figcaption></figure>
    <figure><img src="${img('vitre-bonbonne.jpg')}"><figcaption>…et autour de la bonbonne</figcaption></figure>
    <figure><img src="${img('affiche.jpg')}"><figcaption>« HPL » sur l'affiche du mur</figcaption></figure>
  </div>
  <ul>
    <li><b>Porte vitrée</b> : ceux qui entrent ou sortent passent sous le cadre (avant, ils marchaient dessus).</li>
    <li><b>Vitres, le soir et la nuit</b> : deux morceaux restaient « de jour », derrière la plante de l'étagère et autour de la bonbonne.</li>
    <li><b>Affiche du mur de gauche</b> : les initiales <b>HPL</b> (Home Pi Lab) remplacent la Poké Ball, dans la perspective du mur.</li>
  </ul>
  </section>

  <div class="suite"><p><b>Pas encore — le choix du personnage de chaque agent, et l'écran de la tour qui se recharge tout seul.</b> Ces deux points touchent le service de la tour : ils sortiront après leur audit de sécurité indépendant. Le personnage au chapeau est désormais réservé au patron.</p></div>

  <section>
  <h2>Installation</h2>
  <ul>
    <li><b>Téléphone, PC</b> : recharge la page.</li>
    <li><b>Écran de la tour</b> : il garde l'ancienne interface tant qu'il n'est pas relancé. Sans clavier : <b>Réglages → Écran → « Afficher le curseur de la souris »</b>, bascule-le puis remets-le. Ou redémarre la tour.</li>
    <li>Le service de la tour ne redémarre pas. Ce paquet contient aussi tout ce qui est sorti depuis la 1.0.31.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Interface uniquement : aucun fichier du service de la tour dans ce paquet, aucun nouveau point d'entrée, aucun port. Les textes des bulles (tâche, étape, résultat, question d'un agent) viennent du service de la tour : ils sont nettoyés, raccourcis à 70 caractères et dessinés sur le canvas de la scène, jamais insérés dans la page. Le patron et le chat sont créés par la scène : aucune donnée reçue ne peut se faire passer pour eux. Auto-audit rigoureux et tests de régression au vert (patron, paroles, chat, données hostiles, endurance).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.39 · 2026-12-01</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.39.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.39 écrit');
})();

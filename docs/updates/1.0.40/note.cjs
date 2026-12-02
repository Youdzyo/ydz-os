// Fabrique YDZ-OS-1.0.40.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.40/note.cjs   (demande Playwright + Chromium)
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
  .grand{margin:8px auto 6px;width:88%}
  .pctel{display:grid;grid-template-columns:2.54fr 1fr;gap:12px;margin:8px auto 4px;width:92%;align-items:start}
  .cote{display:grid;grid-template-columns:1fr 1.15fr;gap:18px;align-items:center}
  .badge{display:inline-block;background:#f3e3d6;color:#a84d22;border-radius:20px;padding:2px 10px;font-size:11px;font-weight:600;margin-left:8px;vertical-align:middle}
  .secu{background:#f6efe8;border:1px solid #e6d6c6;border-radius:8px;padding:10px 14px;font-size:11.5px;line-height:1.5;color:#4a3a2c;margin-top:10px;break-inside:avoid}
  .suite{background:#fdf6ec;border:1px solid #ecd9b8;border-radius:8px;padding:8px 14px;margin-top:10px;break-inside:avoid}
  .suite p{font-size:12px}
  section{break-inside:avoid}
  footer{margin-top:10px;border-top:1px solid #e6d6c6;padding-top:8px;font-size:10px;color:#9a8575;display:flex;justify-content:space-between}
</style></head><body>
  <header><div class="kicker">YDZ OS · Note de mise à jour</div>
  <h1>1.0.40 — À chaque agent son personnage <span class="badge">Service de la tour + interface</span></h1>
  <p class="sous">Tu choisis le personnage de chacun de tes agents, tu vois les bureaux en direct sur la page Agents, et l'écran de la tour se recharge tout seul après une mise à jour.</p></header>

  <h2>À chaque agent son personnage</h2>
  <div class="cote">
    <figure><img src="${img('selecteur.jpg')}"><figcaption>Page Agents, bouton palette : la ligne « Personnage »</figcaption></figure>
    <div>
      <ol>
        <li>Ouvre la page <b>Agents</b>.</li>
        <li>Touche la <b>palette</b> en haut à droite de la carte d'un agent.</li>
        <li>Choisis un de tes dessins dans la ligne <b>« Personnage »</b> : l'aperçu à gauche le montre en train de marcher.</li>
        <li><b>Enregistrer</b>.</li>
      </ol>
      <ul>
        <li>Tes <b>23 dessins</b> sont proposés. Le <b>chapeau noir</b> n'y est pas : c'est le patron, Claude.</li>
        <li>Le choix est gardé <b>sur la tour</b> : téléphone, PC et écran montrent tous le même personnage.</li>
        <li>Un <b>nouvel agent</b> reçoit d'office un personnage que personne n'a encore.</li>
      </ul>
    </div>
  </div>

  <section>
  <h2>Les Bureaux en direct sur la page Agents</h2>
  <div class="pctel">
    <figure><img src="${img('agents-pc.jpg')}"><figcaption>Sur PC — Pixel est devenue la rousse, on la retrouve à son bureau</figcaption></figure>
    <figure><img src="${img('agents-tel.jpg')}"><figcaption>Sur téléphone</figcaption></figure>
  </div>
  <ul>
    <li>Tu touches <b>Agents</b> dans le menu : la carte des bureaux est en haut de la page, <b>en direct</b>. Tu vois tes agents à leur poste, se lever, aller au tableau, le patron sortir, le chat se promener.</li>
    <li>Le bouton en haut à droite de la carte l'<b>agrandit à tout l'écran</b> ; le même bouton (ou Échap) la réduit. Sur téléphone, couche-le pour la voir en grand.</li>
    <li>Tu donnes une tâche juste en dessous, et tu regardes l'agent s'y mettre.</li>
  </ul>
  </section>

  <section>
  <h2>L'écran de la tour se recharge tout seul</h2>
  <ul>
    <li>Après une mise à jour, l'écran de la tour <b>attend quelques secondes</b>, vérifie que le service répond bien avec la nouvelle version, puis <b>se recharge une fois</b>. Plus de curseur de souris à basculer dans Réglages.</li>
    <li>Il ne te coupe pas : si une fenêtre est ouverte ou si tu viens de toucher l'écran, il attend que tu aies fini (dix minutes au plus).</li>
    <li>Téléphone et PC ne se rechargent pas d'eux-mêmes : c'est toi qui recharges la page.</li>
  </ul>
  </section>

  <section>
  <h2>Corrigé</h2>
  <ul>
    <li><b>Personnaliser un agent</b> (nom, couleur, personnalité, phrases) : les changements pouvaient se perdre au redémarrage suivant du service. Ils sont écrits sur le disque tout de suite.</li>
    <li><b>Deux modifications de l'équipe au même moment</b> (téléphone et écran, par exemple) ne s'effacent plus l'une l'autre.</li>
    <li><b>Un caractère invalide dans un nom</b> pouvait empêcher la tour d'enregistrer ses réglages et couper l'affichage jusqu'au redémarrage du service.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Le service de la tour <b>redémarre</b> pendant l'installation : quelques secondes sans réponse, c'est normal.</li>
    <li><b>Écran de la tour</b> : rien à faire. Cette fois, la mise à jour le relance elle-même, une trentaine de secondes après l'installation (écran noir un instant). Ensuite, il se rechargera seul à chaque mise à jour.</li>
    <li><b>Téléphone, PC</b> : recharge la page. Ce paquet contient aussi tout ce qui est sorti depuis la 1.0.31.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Cette version touche le service de la tour : elle a passé un <b>audit indépendant</b> (lecture seule sur une copie, essais d'attaque dans un bac à sable, jamais sur la tour). Verdict : feu vert sous réserve de cinq corrections, toutes faites et rejouées par des tests. Le service n'accepte comme personnage qu'un numéro de 0 à 23, jamais celui du patron. Les caractères invisibles ou invalides sont retirés des noms. Un fichier de réglages abîmé n'empêche plus le service de démarrer. L'écran ne se recharge que sur la tour, quatre fois par heure au plus, jamais en boucle. Le petit script lancé après l'installation ne fait qu'une chose : demander la relance de l'écran. La carte des bureaux de la page Agents ne fait que lire l'état déjà affiché ailleurs. Aucun nouveau point d'entrée, aucun port ouvert.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.40 · 2026-12-01</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.40.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.40 écrit');
})();

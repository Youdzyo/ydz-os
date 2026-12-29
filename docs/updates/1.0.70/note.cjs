// Fabrique YDZ-OS-1.0.70.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.70/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.70 — Jeux et Minecraft <span class="badge">Nouveauté</span></h1>
  <p class="sous">Une nouvelle page Jeux et une page « Comment rejoindre » sur l'écran. Tout ce qui agit sur le serveur ou notifie est éteint au départ.</p></header>

  <section>
  <h2>Serveur, joueurs, mondes</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr 1fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('serveur.jpg')}"><figcaption>Le serveur et comment le rejoindre.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('joueurs.jpg')}"><figcaption>Joueurs, temps de jeu, liste blanche.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('mondes.jpg')}"><figcaption>Archives de mondes.</figcaption></figure></div>
  <ul>
    <li><b>Comment rejoindre</b> : l'adresse à taper, la version, un bouton copier, et « Montrer sur l'écran ».</li>
    <li><b>Dans le jeu</b> (Minecraft Java) : dire un message, voir qui joue, enregistrer le monde ; heure, météo, expulser (avec ton code). Pas de commande libre.</li>
    <li><b>Liste blanche</b>, <b>temps de jeu et classement</b>, <b>journal du serveur</b>.</li>
    <li><b>Archives de mondes</b> à la demande ou programmées, 3 à 14 gardées ; archive avant de mettre à jour Minecraft. Pas de bouton pour remettre un monde en place ; les archives restent sur la tour.</li>
  </ul>
  </section>

  <section>
  <h2>Arrêt quand c'est vide, réveil, redémarrage</h2>
  <div class="cote" style="grid-template-columns:1fr 1.9fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('reglages.jpg')}"><figcaption>Les réglages, éteints au départ.</figcaption></figure><div><figure style="text-align:center"><img style="width:100%" src="${img('ecran.jpg')}"><figcaption>« Comment rejoindre » sur l’écran de la tour.</figcaption></figure>
  <ul>
    <li><b>Arrêter le serveur quand personne ne joue</b> : dans le doute, il reste allumé.</li>
    <li><b>Une connexion le réveille</b> : 6 réveils par jour au plus ; sans la case « Aussi depuis Internet », seuls le réseau de la tour et Tailscale le peuvent (un tunnel compte comme Internet). Le pseudo qui réveille est déclaré, pas prouvé.</li>
    <li><b>Redémarrer à heure fixe</b> : annoncé 5 minutes puis 1 minute avant ; sauté si les annonces n'ont pas pu être faites.</li>
    <li><b>Minecraft réglé sur LATEST</b> : chaque démarrage peut convertir le monde, sans retour. Pour allumer le réveil ou le redémarrage, fige la version ou fais archiver le monde avant chaque démarrage automatique.</li>
    <li><b>Alertes</b> de plantage et de lenteur, éteintes au départ.</li>
    <li>Le service de la tour <b>redémarre quelques secondes</b> à l'installation.</li>
  </ul></div></div>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucun constat grave. Les commandes vers le serveur passent toujours par une liste fermée (150 000 messages hostiles essayés, aucune injection) ; les archives ne suivent aucun lien ; visiteurs, mode Invités et autres Pi n'ont rien de plus ; le raccourci « jeux » ne peut que démarrer le serveur. Vérifié sur 48 heures simulées : une tour qui ne règle rien se comporte comme en 1.0.69. Le point le plus sensible, l'écoute du port du jeu par la tour pendant que le serveur dort, a été gardé sous conditions : rien n'écoute tant que tu n'as pas allumé les deux options, le réveil n'est accepté par défaut que depuis le réseau de la tour et Tailscale (la tour regarde par où la connexion arrive, pas seulement l'adresse annoncée), et il est plafonné à 6 par jour. Vingt-deux constats, dont six moyens, corrigés : l'arrêt automatique pouvait arrêter un serveur où quelqu'un jouait quand le nombre de joueurs n'était pas lisible ; un redémarrage programmé pouvait partir sans que les joueurs aient été prévenus ; après une archive, l'enregistrement automatique du monde pouvait rester coupé sans alerte ; un inconnu pouvait faire démarrer le serveur 20 fois par jour. Une contre-vérification indépendante, après ces corrections et la fusion avec la 1.0.69, a confirmé qu'elles tiennent et relevé un point de plus, corrigé : l'origine d'un réveil était jugée sur la seule adresse du joueur, ce qui ne suffit pas sur une tour en 4G ; ces dernières corrections ont été testées, sans troisième audit. Limites connues : rien n'a été essayé avec un vrai Docker, un vrai serveur ni un vrai client Minecraft, ni en IPv6, ni avec une vraie connexion 4G ou un vrai Tailscale (le classement des origines est vérifié avec de fausses tables réseau) ; le pseudo qui réveille le serveur est déclaré, pas prouvé ; l'écoute du port tourne dans le service principal de la tour (la sortir dans un petit service sans droits reste à faire).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.70 · 2026-12-23</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.70.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.70 écrit');
})();

// Fabrique YDZ-OS-1.0.59.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.59/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.59 — Données 4G et modes en un bouton <span class="badge">Nouveauté</span></h1>
  <p class="sous">Deux ajouts de ta liste : savoir ce que la tour consomme sur ton forfait et le réduire, et changer plusieurs réglages d'un seul geste.</p></header>

  <section>
  <h2>Ce que j'ai trouvé en comptant : 420 Mo par jour</h2>
  <p>En faisant l'inventaire de ce que la tour télécharge toute seule, un poste écrase tous les autres : la <b>mesure du débit Internet</b>. Le contrôle de chaque heure et le test complet de la nuit consomment environ <b>420 Mo par jour, soit près de 13 Go par mois</b> de ton forfait 4G. Je n'ai pas changé ce réglage à ta place : tu peux maintenant le passer à « toutes les 6 h » (60 Mo par jour), « une fois par jour » (15 Mo) ou « jamais », dans <b>Réglages → Données 4G</b>. Je te conseille de le faire.</p>
  </section>

  <section>
  <h2>Données 4G</h2>
  <div class="cote" style="grid-template-columns:0.6fr 1.4fr"><figure><img src="${img('donnees.jpg')}"><figcaption>Réglages → Données 4G.</figcaption></figure>
    <div>
    <ul>
      <li><b>Compteur</b> : ce que la tour envoie et reçoit, aujourd'hui, ce mois-ci, et jour par jour sur 30 jours.</li>
      <li><b>Forfait</b> (facultatif) : indique tes Go par mois et le jour de remise à zéro ; une barre montre où tu en es, avec une <b>alerte à 80 % et à 100 %</b>.</li>
      <li><b>Économie de données</b> (un interrupteur) : débit mesuré une fois par jour, mises à jour vérifiées une fois par jour et téléchargées seulement quand tu le demandes, flash info suspendu, météo et agenda toutes les 3 h.</li>
      <li>L'économie ne touche jamais aux alertes, à la sauvegarde ni à l'accès à distance. Si une mise à jour de YDZ OS attend depuis plus de 3 jours, tu es prévenu, puis tous les 3 jours ; au-delà de 14 jours elle s'installe quand même à 04:00 si l'installation de nuit est allumée.</li>
      <li>L'économie <b>automatique à 80 %</b> est sans effet tant que le compteur inclut le réseau local ; tu peux la forcer en connaissance de cause.</li>
      <li><b>Limite à connaître</b> : c'est le trafic de la tour, pas de toute la maison, et il inclut ce qu'elle échange avec ton PC et tes autres Pi (la sauvegarde, par exemple). Le compteur de ta box 4G fait foi.</li>
    </ul>
    </div>
  </div>
  </section>

  <section>
  <h2>Modes en un bouton</h2>
  <div class="cote" style="grid-template-columns:0.6fr 1.4fr"><figure><img src="${img('modes.jpg')}"><figcaption>Sur l'accueil : le mode actif et ce qu'il change.</figcaption></figure>
    <div>
    <ul>
      <li><b>Nuit</b> : écran en nuit tout de suite, musique de la tour coupée. Les minuteurs et réveils sonnent quand même.</li>
      <li><b>Absent</b> : écran éteint, musique coupée, économie de données, alerte à chaque appareil inconnu.</li>
      <li><b>Cinéma</b> : écran éteint, musique coupée, notifications non critiques retenues 3 h au plus (les critiques et les alertes de sécurité passent), ventilateur discret tant que la tour reste sous 70 °C.</li>
      <li><b>Normal</b> : tout revient comme avant. Un réglage que tu as changé à la main entre-temps n'est pas écrasé.</li>
      <li>Durée au choix (1 h, 3 h, jusqu'à 7 h du matin) ; sur l'accueil, l'écran tactile et la recherche.</li>
    </ul>
    </div>
  </div>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucune faille d'accès, d'exécution ni d'injection. Onze constats corrigés avant publication. Les trois qui comptent : l'alerte « mise à jour en attente » pouvait se perdre (elle revient maintenant tous les 3 jours, traverse le mode Cinéma, et au-delà de 14 jours la mise à jour s'installe quand même à 04:00 si l'installation de nuit est allumée) ; le mode Cinéma retenait des alertes de sécurité (appareil inconnu, sauvegarde ratée, clé Tailscale : elles passent toujours) ; l'économie automatique à 80 % se rallumait toute seule et pouvait être déclenchée par le trafic vers ton PC (elle ne s'active plus qu'une fois par période, et reste éteinte par défaut tant que le compteur inclut le réseau local).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.59 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.59.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.59 écrit');
})();

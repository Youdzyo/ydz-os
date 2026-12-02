// Fabrique YDZ-OS-1.0.45.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.45/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.45 — Le code PIN protège la tour, la musique se pilote du téléphone <span class="badge">Service + interface</span></h1>
  <p class="sous">La musique de la tour se commande à distance, le code PIN protège ce qui compte même sur l'écran de la tour, et les adresses HTTPS ne gênent plus le démarrage des apps.</p></header>

  <h2>La musique de la tour, depuis le téléphone</h2>
  <div class="pctel2">
    <figure><img src="${img('reglages.jpg')}"><figcaption>Réglages → Musique, sur PC : « Jouer sur : L'écran de la tour »</figcaption></figure>
    <figure><img src="${img('telephone.jpg')}"><figcaption>Le même choix sur téléphone</figcaption></figure>
  </div>
  <ul>
    <li>Un nouveau choix <b>« Jouer sur »</b> : <b>Cet appareil</b> ou <b>L'écran de la tour</b>. Il est dans le panneau musique (bouton en haut des pages) et dans Réglages → Musique.</li>
    <li>Avec « L'écran de la tour », le téléphone ou le PC devient la <b>télécommande</b> : lecture/pause, morceau suivant, choix d'un morceau, volume. Le son sort de la tour.</li>
    <li>L'écran de la tour <b>démarre la musique tout seul</b>, sans qu'on le touche : c'est ce qui manquait avec un écran non tactile.</li>
    <li>Allumée ou non, et le volume : la tour s'en souvient après un redémarrage.</li>
  </ul>
  <section>
  <figure class="grand" style="width:62%"><img src="${img('tour.jpg')}"><figcaption>Sur l'écran de la tour : la musique joue, pilotée depuis le téléphone</figcaption></figure>
  </section>

  <section>
  <h2>Le code PIN, même sur l'écran de la tour</h2>
  <div class="cote">
    <figure><img src="${img('pin.jpg')}"><figcaption>Le code est demandé « même ici »</figcaption></figure>
    <div>
    <p>Jusqu'ici, l'écran de la tour pouvait tout faire sans code. <b>Cinq actions demandent maintenant le code PIN partout</b> :</p>
    <ul>
      <li>envoyer un paquet à la main ;</li>
      <li>revenir à une ancienne version ;</li>
      <li>changer le code PIN (l'ancien est demandé) ;</li>
      <li>installer ou régler une app qui a des droits sur la tour elle-même ;</li>
      <li>changer la destination des sauvegardes, ou afficher « Préparer le PC ».</li>
    </ul>
    </div>
  </div>
  <ul>
    <li><b>Apps concernées</b> : Portainer, Dockge, Dozzle, Netdata, Node Exporter, PhotoPrism, WG-Easy, Home Assistant, Music Assistant, Zigbee2MQTT, Z-Wave JS UI.</li>
    <li><b>Ce qui ne change pas</b> : les mises à jour officielles s'installent toujours d'un appui (ou à 04:00) sans code, les autres apps aussi.</li>
    <li>Code oublié : sur la tour, <b>sudo ydz pin</b> permet toujours d'en choisir un nouveau.</li>
  </ul>
  </section>

  <section>
  <h2>Corrigé : les adresses HTTPS des apps</h2>
  <ul>
    <li>Avec « Adresses HTTPS » activé, Tailscale réservait le port de chaque app : au redémarrage de la tour, certaines apps ne pouvaient plus démarrer.</li>
    <li>Chaque app a maintenant <b>son propre port HTTPS, à part</b>, entre 18400 et 18799. <b>Les adresses changent</b> : les nouvelles sont dans Réglages → Accès à distance.</li>
    <li>Les anciennes règles sont retirées toutes seules, une seule fois ; un message te prévient.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Le service de la tour <b>redémarre quelques secondes</b>.</li>
    <li><b>L'écran de la tour se relance une fois</b> (écran noir quelques secondes) : il reçoit sa nouvelle clé, séparée de celle de l'administrateur.</li>
    <li><b>Téléphone, PC</b> : recharge la page.</li>
    <li>Non vérifié de mon côté : le son réel sur ta tour, et le comportement de Tailscale au redémarrage (testé en simulation seulement).</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, sur une copie, avec essais d'attaque en simulation uniquement. Verdict : publiable après une correction, faite et testée (la liste des apps qui demandent le code ne dépend plus de deux étiquettes, mais de ce que l'app peut réellement atteindre sur la tour). L'écran de la tour ne détient plus la clé de l'administrateur, seulement une clé dérivée. Les commandes de musique n'acceptent que des valeurs bornées. Les adresses HTTPS ne visent que la tour elle-même, jamais Internet. Limite connue : le premier code PIN se choisit sur l'écran, sans code précédent — choisis-le toi-même si ce n'est pas déjà fait.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.45 · 2026-12-02</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.45.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.45 écrit');
})();

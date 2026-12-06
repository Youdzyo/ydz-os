// Fabrique YDZ-OS-1.0.49.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.49/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.49 — Durcissement après l'audit complet <span class="badge">Sécurité</span></h1>
  <p class="sous">Les quatre auditeurs ont rendu leurs constats. La 1.0.48 a corrigé le plus grave ; cette version corrige tous ceux qui pouvaient l'être sans rien te demander. Un cinquième auditeur, indépendant, a ensuite relu l'ensemble : ce qu'il a trouvé est corrigé ici aussi.</p></header>

  <section>
  <h2>Le code PIN est demandé à plus d'endroits</h2>
  <div class="cote">
    <figure><img src="${img('pin-app.jpg')}"><figcaption>Installer une app depuis l'écran de la tour : le code est demandé, quelle que soit l'app.</figcaption></figure>
    <div>
    <p>L'écran de la tour n'a pas ton code : n'importe qui passant devant peut le toucher. Depuis l'écran, ces actions demandent maintenant ton <b>code PIN</b> :</p>
    <ul>
      <li><b>installer ou régler n'importe quelle app</b> (avant : seulement celles qui touchent à la tour) ;</li>
      <li><b>désinstaller une app en effaçant ses données</b> ;</li>
      <li><b>lire le journal d'une app</b> ;</li>
      <li><b>formater un disque</b> et changer le <b>mot de passe des partages</b> ;</li>
      <li><b>accepter un nouveau Pi</b> dans le labo ;</li>
      <li>ajouter les <b>données des apps à la sauvegarde</b> ;</li>
      <li>changer la <b>destination des notifications</b> ;</li>
      <li>activer ou couper les <b>adresses HTTPS</b> ;</li>
      <li>ouvrir l'<b>espace visiteurs</b> ou changer ce qu'il affiche ;</li>
      <li>régler l'<b>API en ligne des agents</b>. Changer l'adresse efface la clé enregistrée.</li>
    </ul>
    </div>
  </div>
  <p><b>Rien ne change pour le reste</b> : ouvrir, démarrer, arrêter, redémarrer et mettre à jour une app, la musique, le réveil du PC, les mises à jour de 04:00 et les sauvegardes programmées ne demandent toujours aucun code.</p>
  <p><b>À savoir</b> : sur l'écran de la tour, le mot de passe généré pour une app ne s'affiche plus. Pour le lire, ouvre l'app YDZ sur ton téléphone ou ton PC, avec ton code.</p>
  </section>

  <section>
  <h2>Code PIN et connexions</h2>
  <ul>
    <li>Les essais ratés sont comptés <b>séparément</b> pour l'écran de la tour, pour le réseau et pour l'accès à distance : quelqu'un qui se trompe exprès depuis le réseau ne bloque plus ton écran, et inversement.</li>
    <li>Un appareil ne peut plus garder des connexions ouvertes sans rien envoyer, ni en ouvrir des dizaines à la fois. L'écran de la tour et les commandes locales gardent toujours leur place.</li>
    <li>Par l'accès HTTPS (Tailscale), les demandes de deux appareils ne peuvent plus se mélanger sur une même connexion. Même chose pour la page de l'espace visiteurs ouverte sur Internet.</li>
    <li>Les mots de passe enregistrés dans les réglages d'une app ne sont affichés qu'après le code PIN, y compris pour une app qui n'est plus au catalogue.</li>
    <li>L'adresse complète de tes calendriers (qui vaut mot de passe) n'est plus renvoyée sans le code PIN.</li>
  </ul>
  </section>

  <section>
  <h2>Données venues de l'extérieur</h2>
  <ul>
    <li><b>Météo, agenda, serveur Minecraft, Bluetooth, notes de version</b> : ce qui arrive d'Internet ou d'un autre appareil est borné et vérifié avant d'être affiché. Une valeur absente s'affiche « – ».</li>
    <li><b>Appareils du réseau</b> : la liste est plafonnée à 512 ; un appareil que tu n'as pas nommé est oublié après 90 jours sans être vu. Ceux que tu as nommés ne sont jamais oubliés.</li>
    <li><b>Agenda</b> : bien plus rapide avec de gros calendriers. Une série commencée il y a plus de deux ans, qui disparaissait, réapparaît.</li>
    <li><b>Serveur des notifications et du Canal Claude</b> : seule une adresse publique (ou un Pi du labo) est acceptée.</li>
  </ul>
  </section>

  <section>
  <h2>Corrigé</h2>
  <ul>
    <li><b>Agents</b> : la capacité « état de la tour » répondait toujours « indisponible ». Les agents décrivent de nouveau le processeur, la mémoire et la température.</li>
    <li>Ouvrir une page avec <code>?demo=1</code> ne te déconnecte plus.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul>
    <li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li>
  </ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Corrections issues de l'audit complet (accès, données, apps), puis audit indépendant de cette version, en simulation et sur une copie, sans toucher à ta tour. L'auditeur indépendant a confirmé que les nouveaux verrous tiennent et a trouvé cinq défauts (un élevé, deux moyens, deux faibles), tous corrigés avant publication ; ses preuves ont été rejouées contre le code corrigé. Une contre-vérification derrière un vrai relais du même type que Tailscale a confirmé les corrections et trouvé deux derniers points, corrigés eux aussi. Six nouveaux essais rejouent les cas trouvés. <b>Restent à décider avec toi</b> : les actions les plus sensibles réservées à l'écran ou à l'adresse HTTPS, l'appairage des Pi, la signature des paquets de mise à jour, le code PIN pour changer de Wi-Fi depuis l'écran. Viendront ensuite les apps fermées au réseau par défaut.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.49 · 2026-12-03</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.49.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.49 écrit');
})();

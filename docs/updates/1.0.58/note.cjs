// Fabrique YDZ-OS-1.0.58.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.58/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.58 — Suivi : appareils, clé Tailscale, sauvegarde vérifiée <span class="badge">Nouveauté</span></h1>
  <p class="sous">Trois ajouts de ta liste : savoir qui est sur ton réseau, ne pas perdre l'accès à distance par surprise, et être sûr que la sauvegarde est bonne.</p></header>

  <section>
  <h2>Appareils connus, alerte pour les inconnus</h2>
  <div class="cote" style="grid-template-columns:0.62fr 1.38fr"><figure><img src="${img('reseau-telephone.jpg')}"><figcaption>Page Réseau : les inconnus en haut.</figcaption></figure>
    <div>
    <ul>
      <li>La page Réseau sépare les <b>inconnus</b> (en haut) des appareils <b>de la maison</b>. Touche « C'est à moi » pour reconnaître un appareil, ou « tout reconnaître » pour ceux qui sont là maintenant. Ces gestes demandent ton <b>code PIN</b>.</li>
      <li>Après la mise à jour, les appareils que tu avais déjà nommés sont reconnus ; les autres apparaissent en inconnus : fais le tri une fois.</li>
      <li><b>Alerte</b> quand un inconnu arrive, puis au plus une fois par jour tant qu'il reste (réglable : jamais, une fois, chaque jour). Une pastille le signale sur l'accueil.</li>
      <li><b>Préviens-moi</b> : pour cinq appareils au plus, une alerte quand il arrive ou qu'il part (parti = absent depuis 10 minutes). Éteint par défaut. À n'utiliser que pour tes propres appareils, ou avec l'accord de la personne.</li>
      <li>Limite : un téléphone récent change parfois d'adresse matérielle ; il réapparaît alors comme inconnu.</li>
    </ul>
    </div>
  </div>
  </section>

  <section>
  <h2>La clé Tailscale ne te lâche plus par surprise</h2>
  <ul>
    <li>La clé Tailscale de la tour expire (180 jours par défaut) ; ce jour-là l'accès à distance tombe. Le panneau <b>Accès à distance</b> affiche maintenant la date et ce qu'il faut faire.</li>
    <li><b>Alertes</b> à 14 jours, 3 jours, et le jour même. Un bloc apparaît aussi dans le rapport du matin.</li>
  </ul>
  </section>

  <section>
  <h2>Sauvegarde vérifiée</h2>
  <ul>
    <li>Après chaque sauvegarde, la tour <b>relit le fichier</b> sur ton PC, compare son empreinte à celle calculée pendant l'envoi, et vérifie qu'il se déchiffre et se lit jusqu'au bout. Rien n'est extrait.</li>
    <li>Le panneau <b>Sauvegarde</b> affiche « vérifiée » ou la raison de l'échec, avec un bouton <b>Vérifier maintenant</b>. Une alerte part si la vérification échoue.</li>
    <li>Si ton PC est éteint, la vérification est remise à plus tard.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li>
  <li>Je n'ai pas pu essayer avec ton vrai Tailscale ni ton vrai PC : dis-moi ce qu'affichent les panneaux Accès à distance et Sauvegarde après la prochaine sauvegarde.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant puis contre-vérification avant publication, en simulation, sans toucher à ta tour ni à ton PC : pas d'exécution de code, pas de fuite de la phrase de chiffrement, chaque route au bon niveau. Seize constats corrigés avant publication, dont trois importants : un PC compromis pouvait remplir le disque de la tour pendant la relecture (la taille est maintenant bloquée par le système) ; une vérification annulée repartait toute seule ; « oublier » un appareil reconnu passait sans code. L'archive relue est traitée comme un fichier hostile : lecture bornée en taille, en durée et en mémoire, rien n'est extrait. Limite : un appareil qui copie l'adresse matérielle d'un appareil connu passe pour lui.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.58 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.58.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.58 écrit');
})();

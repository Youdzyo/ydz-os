// Fabrique YDZ-OS-1.0.53.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.53/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.53 — Le terminal se répare depuis l'appli <span class="badge">Nouveauté</span></h1>
  <p class="sous">Chez toi la page Terminal était blanche, et sans ton PC tu ne pouvais rien y faire. Maintenant elle dit ce qui ne va pas et propose de réparer, depuis ton téléphone.</p></header>

  <section>
  <h2>Ce que fait la page Terminal</h2>
  <div class="cote" style="grid-template-columns:0.62fr 1.38fr">
    <figure><img src="${img('tel.jpg')}"><figcaption>Terminal en panne : la page l'explique et propose de le relancer.</figcaption></figure>
    <div>
    <ul>
      <li>Si le terminal répond : rien ne change, il s'affiche comme avant.</li>
      <li>S'il ne répond pas : une carte dit pourquoi (service arrêté, en échec, pas installé) à la place de la page blanche.</li>
      <li><b>Relancer le terminal</b> redémarre le service, avec ton code PIN.</li>
      <li><b>Installer le terminal</b> apparaît seulement s'il manque sur la tour : YDZ OS installe le programme (ttyd, depuis les dépôts de Raspberry Pi OS) et son service. Un terminal déjà en place n'est jamais remplacé.</li>
      <li><b>Voir le journal</b> montre ses dernières lignes, avec ton code PIN.</li>
    </ul>
    <p><b>À faire chez toi après la mise à jour</b> : ouvre la page Terminal sur ton téléphone. Si elle affiche « ne répond pas », appuie sur Relancer. Si ça retombe, envoie-moi une capture du journal.</p>
    <p>Je n'ai pas pu essayer sur ta vraie tour : tout a été vérifié en simulation.</p>
    </div>
  </div>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li>
  <li>Le terminal reste <b>réservé au réseau de la maison</b> : il n'est jamais ouvert sur Internet.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucune valeur envoyée par un appareil n'atteint une commande, et chaque action est au bon niveau de code. L'auditeur a relevé un piège, corrigé avant publication : le paquet ttyd de Raspberry Pi OS lance son propre service sur le même port, ce qui aurait rendu le terminal installé injoignable depuis le téléphone tout en l'affichant en état de marche. Autres corrections : une relance à la fois, journal nettoyé. À savoir : le terminal écoute sur le réseau de la maison et sur Tailscale si tu l'utilises ; son seul verrou est ton mot de passe Linux, comme avant.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.53 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.53.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.53 écrit');
})();

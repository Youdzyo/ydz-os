// Fabrique YDZ-OS-1.0.50.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.50/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.50 — Code PIN pour le Wi-Fi <span class="badge">Sécurité</span></h1>
  <p class="sous">Petite version de sécurité, comme convenu après la 1.0.50.</p></header>

  <section>
  <h2>Le code PIN est demandé pour le Wi-Fi</h2>
  <p>Depuis l'écran de la tour (ou une page ouverte sans ton code), ces actions demandent maintenant ton <b>code PIN</b> :</p>
  <ul>
    <li><b>changer de réseau Wi-Fi</b> ;</li>
    <li><b>oublier un réseau</b> enregistré ;</li>
    <li><b>couper le Wi-Fi</b> ;</li>
    <li><b>renommer la tour sur le réseau</b> (son adresse .local).</li>
  </ul>
  <p>Chercher les réseaux et rallumer le Wi-Fi restent libres. Au <b>premier démarrage</b>, tant qu'aucun code n'est choisi, le Wi-Fi se règle sans code : sinon on ne pourrait même pas relier la tour pour choisir le code depuis un téléphone.</p>
  </section>

  <section>
  <h2>Alertes et Canal Claude</h2>
  <ul>
    <li>Changer le <b>serveur du Canal Claude</b> demande le code PIN, comme celui des alertes depuis la 1.0.50.</li>
    <li>L'adresse du serveur des alertes et du Canal est <b>revérifiée à chaque envoi</b> : si son nom se met à mener vers le réseau de la maison, rien n'est envoyé et l'erreur s'affiche dans les réglages.</li>
    <li>Un serveur ntfy installé sur un Pi du labo n'est accepté que si ce Pi a prouvé qu'il fait partie du labo.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Suite de l'audit de la 1.0.50 (constat A49-06) et ta décision pour le Wi-Fi. Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucun contournement trouvé, et ses deux constats faibles sont corrigés. Un nouvel essai rejoue ces cas à chaque version.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.50 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.50.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.50 écrit');
})();

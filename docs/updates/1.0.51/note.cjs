// Fabrique YDZ-OS-1.0.51.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.51/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.51 — Mission d'équipe <span class="badge">Nouveauté</span></h1>
  <p class="sous">Le post-it multicolore que tu as demandé : une seule demande pour toute l'équipe d'agents, qui se partage le travail et te rend une réponse commune.</p></header>

  <section>
  <h2>Un bouton « Mission d'équipe » sur la page Agents</h2>
  <div class="cote">
    <figure><img src="${img('page-pc.jpg')}"><figcaption>La carte de la mission : la part de chacun, sa note, puis la réponse commune.</figcaption></figure>
    <div>
    <ul>
      <li>Tu écris <b>une demande</b> ; les agents libres (2 à 6) sont enrôlés. Chacun reçoit une <b>part</b> : état de la tour, alertes, apps, réseau, mises à jour, rendez-vous…</li>
      <li>Chacun consulte sa part et rend une <b>note courte</b>. Le premier, le <b>rapporteur</b>, rédige la <b>réponse commune</b>.</li>
      <li>Tu peux <b>annuler</b> à tout moment, puis <b>effacer</b> la mission terminée.</li>
      <li>Comme pour une tâche, les agents ne font que <b>lire</b> : ils ne changent rien sur la tour.</li>
      <li>Une mission dure <b>une dizaine de minutes au plus</b>. Si le modèle ne répond pas, la carte te dit pourquoi.</li>
    </ul>
    </div>
  </div>
  </section>

  <section>
  <h2>Dans la scène des bureaux</h2>
  <div class="cote">
    <figure><img src="${img('scene-annonce.jpg')}"><figcaption>Le patron accroche le grand post-it multicolore au tableau.</figcaption></figure>
    <figure><img src="${img('scene-reunion.jpg')}"><figcaption>L'équipe se réunit ; chacun annonce sa part.</figcaption></figure>
  </div>
  <div class="cote" style="margin-top:12px">
    <figure><img src="${img('scene-fete.jpg')}"><figcaption>Mission accomplie : toute l'équipe fête ça.</figcaption></figure>
    <div><p>Le grand post-it porte <b>une bande de couleur par agent</b>. Pendant le travail, chaque écran affiche une coche quand la note est rendue. À la fin, le rapporteur va décrocher le post-it. Si la mission échoue, c'est le patron qui revient le chercher.</p>
    <p>Sur téléphone, la carte et la scène tiennent sur une colonne.</p></div>
  </div>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li>
  <li>Il faut un <b>cerveau réglé</b> (Ollama sur la tour, ou une API en ligne) et <b>au moins deux agents</b>.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : rien de bloquant dans la mission. L'auditeur a aussi trouvé un défaut plus ancien, corrigé ici : en lançant puis annulant une tâche en boucle, on pouvait faire travailler le modèle plusieurs fois en même temps (et faire grimper la facture d'une API en ligne). Désormais un agent n'a qu'une tâche vivante à la fois, et une tâche annulée n'écrit plus rien.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.51 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.51.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.51 écrit');
})();

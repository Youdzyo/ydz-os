// Fabrique YDZ-OS-1.0.56.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.56/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.56 — Missions programmées, mémoire des agents <span class="badge">Nouveauté</span></h1>
  <p class="sous">Deux ajouts de ta liste, côté agents : l'équipe travaille toute seule à heure fixe, et se souvient de ce qu'elle a déjà répondu.</p></header>

  <section>
  <h2>Missions programmées</h2>
  <div class="cote" style="grid-template-columns:0.62fr 1.38fr"><figure><img src="${img('tel-1-section.jpg')}"><figcaption>Page Agents : une mission tous les matins à 8 h.</figcaption></figure>
    <div>
    <ul>
      <li>Sur la page Agents, sous la mission d'équipe : <b>Programmer une mission</b>. Tu choisis la demande, l'heure, les jours, et si tu veux une <b>alerte</b> avec le résultat.</li>
      <li>Trois programmes au plus, <b>une mission programmée par heure</b> au plus. Si l'équipe est déjà occupée à l'heure dite, le passage est sauté ce jour-là, jamais rattrapé.</li>
      <li>Chaque programme garde ses <b>5 derniers passages</b>.</li>
      <li>Créer, modifier ou supprimer un programme demande ton <b>code PIN</b>.</li>
      <li><b>Cerveau en ligne</b> : chaque passage consomme des appels payants à ton API ; la page le rappelle. Avec Ollama sur la tour, c'est gratuit.</li>
    </ul>
    </div>
  </div>
  </section>

  <section>
  <h2>Mémoire des agents</h2>
  <div class="cote" style="grid-template-columns:0.62fr 1.38fr"><figure><img src="${img('tel-4-memoire-agent.jpg')}"><figcaption>Ce dont un agent se souvient.</figcaption></figure>
    <div>
    <ul>
      <li>Chaque agent retient ses <b>5 dernières tâches</b>, et l'équipe ses 5 dernières missions. Un court rappel est donné au modèle : il peut comparer (« 49 °C hier, 61 °C aujourd'hui »).</li>
      <li>La carte d'un agent indique « Se souvient de N tâches » ; un appui montre la liste, avec un bouton <b>Effacer la mémoire</b>.</li>
      <li>Tu peux tout couper dans <b>Réglages → Agents → Mémoire des agents</b>.</li>
      <li>La mémoire reste sur la tour. Avec un cerveau en ligne, le rappel part avec la demande, comme le reste.</li>
    </ul>
    </div>
  </div>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour : aucun moyen de créer ou modifier un programme sans ton code, aucune action possible pour un agent en dehors de la lecture. Dix constats corrigés avant publication, dont trois importants : un lien cliquable pouvait survivre dans l'alerte du résultat ; une heure mal formée était acceptée ; et si le disque refusait d'écrire, une mission pouvait repartir à chaque redémarrage du service (désormais, sans trace sur le disque, elle ne part pas). En plus : les souvenirs s'effacent après 7 jours, le détail du résultat ne part que dans l'alerte, et changer le modèle d'une API en ligne demande le code PIN.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.56 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.56.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.56 écrit');
})();

// Fabrique YDZ-OS-1.0.71.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.71/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.71 — Routines et automatisations <span class="badge">Nouveauté</span></h1>
  <p class="sous">Une nouvelle page Routines. Tout est éteint ou vide au départ : rien ne change tant que tu ne règles rien.</p></header>

  <section>
  <h2>Routines et « si… alors… »</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr 1.9fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('routines.jpg')}"><figcaption>Les routines.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('sialors.jpg')}"><figcaption>Une automatisation.</figcaption></figure><div><figure style="text-align:center"><img style="width:100%" src="${img('ecran.jpg')}"><figcaption>Les routines marquées, sur l’écran de la tour.</figcaption></figure>
  <ul>
    <li><b>Routine</b> : un nom et une suite d'actions en liste fermée (mode, minuteur, musique, écran, veilleuse, message, réveiller le PC, démarrer ou arrêter une app, notification, attendre). Quatre modèles fournis.</li>
    <li>Lancée d'un appui, à heure fixe, depuis l'écran ou par Siri (permission décochée), seulement si tu l'as marquée pour ça. Créer ou modifier demande ton code.</li>
    <li><b>Si… alors…</b> : une heure, le soleil, un mode, ton téléphone, le PC, une alerte, un joueur Minecraft, le Pi trop chaud. Pas de boucle, budgets, « Tout suspendre ».</li>
    <li>Déclencheur que quelqu'un d'autre peut provoquer : une action forte n'est faite que si tu coches « Permettre quand même », avec ton code. Une alerte de sécurité ne peut qu'envoyer une notification.</li>
  </ul></div></div>
  </section>

  <section>
  <h2>Présence, PC, photos</h2>
  <div class="cote" style="grid-template-columns:1fr 1fr 1.9fr;align-items:start"><figure style="text-align:center"><img style="width:100%" src="${img('presence.jpg')}"><figcaption>Présence du téléphone.</figcaption></figure><figure style="text-align:center"><img style="width:100%" src="${img('pc.jpg')}"><figcaption>Le PC.</figcaption></figure><div>
  <ul>
    <li><b>Mode Absent tout seul</b> : quand ton téléphone part, la tour passe en Absent (depuis Normal seulement) ; à ton retour elle reprend le mode d'avant (aussi si tu as mis Absent toi-même dans les 30 minutes avant de partir). C'est un indice, pas une preuve, et un appareil de ton réseau peut se faire passer pour ton téléphone : jamais ta sécurité là-dessus.</li>
    <li><b>Historique de présence</b> : 30 jours, lisible avec ton code, effaçable d'un appui.</li>
    <li><b>Sauvegarde de la nuit</b> : la tour réveille le PC, sauvegarde, puis le rééteint seulement si c'est elle qui l'a réveillé, que personne ne l'a demandé allumé et qu'il est libre.</li>
    <li><b>Occupé, il reste allumé</b> : un programme ouvert dans une session Windows, une mise à jour, une sauvegarde, ou un autre appareil connecté. Dans le doute, il reste allumé. La tour ne voit ni un téléchargement ni un serveur sans session.</li>
    <li><b>Réveil et extinction du PC à heure fixe.</b></li>
    <li><b>Photos du cadre</b> : archive chiffrée à part, après la sauvegarde de la configuration, seulement si elles ont changé. Son échec ne touche pas la sauvegarde.</li>
    <li>Le service de la tour <b>redémarre quelques secondes</b> à l'installation.</li>
  </ul></div></div>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans toucher à ta tour ni à ton PC : aucun constat grave. Le tableau de qui peut lancer quoi a été essayé case par case (154 cases) : rien ne se crée ni ne se modifie sans ton code, et un raccourci ne lance que les routines que tu as marquées. Vérifié sur 48 heures simulées : une tour qui ne règle rien se comporte comme en 1.0.70, et la présence allumée ne fait aucun relevé réseau de plus. L'archive des photos ne laisse aucun fichier en clair et son échec ne touche pas la sauvegarde de la configuration. Vingt et un constats, dont six moyens, corrigés : la tour pouvait rester coincée en mode Absent à ton retour ; la sauvegarde de la nuit pouvait rééteindre un PC que tu venais de demander allumé ; une automatisation pouvait servir de relais à quelqu'un qui n'a pas ton code ; les allées et venues restaient dans le journal des routines après « Effacer » ; un PC utilisé sans session Windows ouverte était éteint. Une contre-vérification indépendante, après ces corrections et la fusion avec la 1.0.70, a confirmé qu'elles tiennent et relevé deux points de plus, corrigés : les départs et retours du téléphone restaient datés dans le journal d'activité même historique éteint, et une session Windows sans l'explorateur passait pour un PC libre ; une douzaine de points mineurs ont été corrigés aussi. Ces dernières corrections ont été testées, sans troisième audit. Limites connues : rien n'a été essayé sur un vrai PC Windows, un vrai iPhone ni ta tour ; la présence du téléphone est un indice, pas une preuve, et se copie depuis ton réseau ; avant d'éteindre le PC, la tour ne voit ni un téléchargement ni un serveur qui tourne sans session ; sur certains PC, un programme du pilote graphique pourrait le faire passer pour toujours occupé (il ne serait alors jamais éteint, et la tour le signalerait au bout de trois nuits).</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.71 · 2026-12-23</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.71.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.71 écrit');
})();

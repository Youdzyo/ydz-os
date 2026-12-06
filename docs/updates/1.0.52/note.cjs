// Fabrique YDZ-OS-1.0.52.pdf (note de mise à jour) à partir des images de ./img.
// Usage, depuis la racine du dépôt : node docs/updates/1.0.52/note.cjs   (demande Playwright + Chromium)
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
  <h1>1.0.52 — Flash info entre les musiques <span class="badge">Nouveauté</span></h1>
  <p class="sous">Ce que tu as demandé : une voix qui lit les titres du jour entre deux morceaux, comme à la radio.</p></header>

  <section>
  <h2>Comment ça marche</h2>
  <div class="cote" style="grid-template-columns:0.7fr 1.3fr">
    <figure><img src="${img('reglages.jpg')}"><figcaption>Réglages → Musique → Flash info entre les morceaux.</figcaption></figure>
    <div>
    <ul>
      <li>C'est <b>éteint par défaut</b>. Tu l'allumes dans <b>Réglages → Musique</b>.</li>
      <li>Tu choisis la <b>source</b> (franceinfo, Le Monde ou France 24), un flash <b>tous les 2 à 10 morceaux</b>, et <b>1 à 5 titres</b> par flash.</li>
      <li>Entre deux morceaux : un petit jingle, la musique se tait, une <b>voix lit les titres</b>, puis la musique reprend.</li>
      <li>La voix est celle de <b>l'appareil qui joue</b> (ton téléphone, ton PC). Si l'appareil n'a pas de voix française, les titres <b>s'affichent</b> dans un bandeau à la place.</li>
      <li>Le bouton <b>« Écouter un flash maintenant »</b> permet d'essayer tout de suite.</li>
    </ul>
    <p><b>À vérifier chez toi</b> : je n'ai pas pu tester les trois adresses depuis mon bac à sable. L'écran des réglages affiche « Dernière récupération : réussie » ou l'erreur. Si une source ne marche pas, dis-le-moi et je corrige son adresse. Sur l'écran de la tour, la voix dépend de ce que son navigateur sait faire : sans voix, c'est le bandeau.</p>
    </div>
  </div>
  </section>

  <section>
  <h2>Ce que la tour fait (et ne fait pas)</h2>
  <ul>
    <li>Elle va chercher <b>seulement les titres</b>, sur une <b>liste fermée</b> de trois sites, au plus <b>une fois toutes les 30 minutes</b>, et seulement quand quelqu'un écoute la musique.</li>
    <li>Rien n'est enregistré sur le disque : les titres restent en mémoire et sont oubliés quand tu éteins le flash.</li>
    <li>Données 4G : un flux pèse quelques dizaines de kilo-octets, soit quelques mégaoctets par jour au plus si la musique tourne toute la journée.</li>
  </ul>
  </section>

  <section>
  <h2>Installation</h2>
  <ul><li>Le service de la tour <b>redémarre quelques secondes</b>. L'écran se recharge tout seul ; sur téléphone et PC, recharge la page.</li></ul>
  </section>

  <div class="secu"><b>Sécurité</b> — Audit indépendant avant publication, en simulation, sans contacter les sites ni toucher à ta tour : la tour ne peut contacter que les trois sites de la liste, un flux piégé est refusé ou sans effet, et un titre piégé s'affiche comme du texte. Un défaut corrigé avant publication : quand un site était en panne, la tour le relançait chaque minute au lieu de toutes les cinq minutes. La cadence est maintenant tenue site par site, et la lecture d'un flux est limitée à 30 secondes.</div>
  <footer><span>YDZ OS — Home Pi Lab · Youdzyo/ydz-os</span><span>1.0.52 · 2026-12-06</span></footer>
</body></html>`;

(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: path.join(dir, 'YDZ-OS-1.0.52.pdf'), format: 'A4', printBackground: true });
  await b.close();
  console.log('PDF 1.0.52 écrit');
})();

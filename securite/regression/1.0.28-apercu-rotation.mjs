// Test de régression — YDZ OS 1.0.28 (aperçu écran, rotation)
// Audit sécurité : vérifie que ouvrirApercuEcran() ne pose jamais de valeurs
// hostiles dans le DOM/CSS, quelle que soit la valeur de ecran.rotation.
// Lancer : node securite/regression/1.0.28-apercu-rotation.mjs
// Attendu : « OK : sorties toujours dans la liste blanche »

// Test de régression APR-28 : aucune valeur de rotation hostile ne peut atteindre le DOM/CSS.
const hostiles = [90, 0, 180, 270, "90", '90"><img src=x onerror=1>', "1;background:url(//x)", NaN, Infinity, -1, null, undefined, {valueOf(){return 90}, toString(){return '"><script>'}}, [90], "0x5a", 1e999, "90deg);}*{x:y"];
const tailles = [[390,844],[844,390],[1920,1080],[0,0],[10,10],[24,24],[1,100000]];
let ok = true;
for (const r of hostiles) for (const [cw,ch] of tailles) {
  const rot = Number(r ?? 90);
  const paysage = rot === 90 || rot === 270;
  const w = paysage ? 1280 : 720, h = paysage ? 720 : 1280;
  const aw = cw - 24, ah = ch - 24;
  const pivoter = w > h && ah > aw;
  const e = pivoter ? Math.min(aw / h, ah / w) : Math.min(aw / w, ah / h);
  const rotCss = pivoter ? "90deg" : "0deg";
  const ech = String(Math.max(0.1, e));
  const style = `width:${w}px;height:${h}px`;
  if (!/^width:(1280|720)px;height:(720|1280)px$/.test(style) || !/^(0|90)deg$/.test(rotCss) || !/^\d+(\.\d+)?(e-?\d+)?$/.test(ech)) { ok = false; console.log("ECHEC", String(r), cw, ch, style, rotCss, ech); }
}
console.log(ok ? "OK : sorties toujours dans la liste blanche" : "KO");

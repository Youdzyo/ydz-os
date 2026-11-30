// YDZ — Raccourcis clavier de navigation. Séquence « g » puis une lettre pour changer de page,
// « ? » pour l'aide, « / » pour la palette. 100 % interface. Jamais actif dans un champ de saisie,
// dans un dialogue ouvert, sur l'écran kiosque ou quand l'appareil est verrouillé (géré par main.js).

import { ouvrir } from "./noyau.js";
import { ic } from "./outils.js";
import { ouvrirPalette } from "./palette.js";

// touche -> [id de vue, libellé]
const PAGES = {
  a: ["accueil", "Accueil"],
  p: ["apps", "Apps"],
  s: ["stockage", "Stockage"],
  r: ["reseau", "Réseau"],
  c: ["agents", "Agents"],
  i: ["iphone", "iPhone"],
  t: ["terminal", "Terminal"],
  h: ["historique", "Historique"],
  o: ["reglages", "Réglages"],
};

let gEnAttente = 0;   // horodatage de l'appui sur « g » (séquence à deux touches)

// Renvoie true si la touche a été consommée (main.js fait alors `return`).
export function raccourcisClavier(ev) {
  const k = ev.key;
  const maintenant = Date.now();
  if (gEnAttente && maintenant - gEnAttente < 1400) {
    gEnAttente = 0;
    const cible = PAGES[k.toLowerCase()];
    if (cible) { ev.preventDefault(); location.hash = "#/" + cible[0]; return true; }
    return false;
  }
  if (k === "g") { gEnAttente = maintenant; return true; }   // on attend la 2e touche
  if (k === "?" || (k === "/" && ev.shiftKey)) { ev.preventDefault(); ouvrirAideRaccourcis(); return true; }
  if (k === "/") { ev.preventDefault(); ouvrirPalette(); return true; }
  return false;
}

export function ouvrirAideRaccourcis() {
  const ligne = (touches, texte) => `<div class="raccourci-ligne"><span class="raccourci-texte">${texte}</span><span class="raccourci-touches">${touches.map((t) => `<kbd>${t}</kbd>`).join('<i>puis</i>')}</span></div>`;
  ouvrir({
    classe: "etroit raccourcis-aide",
    rendu: () => `
      <header class="dlg-tete"><span class="dlg-icone">${ic("keyboard")}</span><div class="dlg-titres"><h2>Raccourcis clavier</h2></div>
        <button type="button" class="btn rond discret" data-action="fermer" aria-label="Fermer">${ic("x")}</button></header>
      <div class="raccourcis-corps">
        ${ligne(["Ctrl", "K"], "Palette de commandes")}
        ${ligne(["/"], "Palette de commandes")}
        ${ligne(["?"], "Cette aide")}
        <div class="raccourci-titre">Aller à…</div>
        ${Object.entries(PAGES).map(([t, [, nom]]) => ligne(["g", t], nom)).join("")}
      </div>`,
  });
}

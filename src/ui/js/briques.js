// YDZ — briques réutilisables (1.0.74), pour la refonte de l'accueil. Des fonctions pures : elles rendent du HTML, ne lisent aucun état et
// n'ont pas d'action. Tout texte passe par esc(). Styles : css/briques.css.
//   tuile({ titre, icone, valeur, unite, pied, corps, ton, lien, action, d, cle })   corps : du HTML déjà sûr (une autre brique)
//   anneau(pct, { texte, taille, ton })
//   courbe(valeurs, { min, max })  et  barres(valeurs, { max })                      nombres ; null : un trou
import { esc, ic, trace } from "./outils.js";

const nombre = (v) => typeof v === "number" && Number.isFinite(v);
const TONS = ["ok", "warn", "crit"];
const ton = (t) => (TONS.includes(t) ? ` ${t}` : "");

export function tuile(o) {
  const donnees = Object.entries(o.d || {}).map(([k, v]) => ` data-${esc(k)}="${esc(v)}"`).join("");
  const [debut, fin] = o.lien && /^#\//.test(o.lien) ? [`a href="${esc(o.lien)}"`, "a"] : o.action ? [`button type="button" data-action="${esc(o.action)}"${donnees}`, "button"] : ["article", "article"];
  return `<${debut} class="br-tuile${ton(o.ton)}"${o.cle ? ` data-cle="${esc(o.cle)}"` : ""}><header>${o.icone ? ic(o.icone) : ""}<span>${esc(o.titre)}</span></header>
    ${o.valeur == null ? "" : `<b class="br-valeur">${esc(o.valeur)}${o.unite ? `<small>${esc(o.unite)}</small>` : ""}</b>`}${o.corps || ""}${o.pied ? `<footer>${esc(o.pied)}</footer>` : ""}</${fin}>`;
}
export function anneau(pct, o = {}) {
  const p = nombre(pct) ? Math.max(0, Math.min(100, pct)) : 0;
  return `<span class="br-anneau${ton(o.ton)}" style="--p:${p.toFixed(1)}${nombre(o.taille) ? `;--br-taille:${Math.round(o.taille)}px` : ""}" role="img" aria-label="${esc(o.texte || `${Math.round(p)} %`)}"><b>${esc(o.texte || `${Math.round(p)}`)}</b></span>`;
}
export function courbe(valeurs, o = {}) {
  const v = (valeurs || []).filter(nombre);
  if (v.length < 2) return "";
  const d = trace(v, 200, 44, o.min, o.max);
  return `<svg class="br-graphe" viewBox="0 0 200 48" preserveAspectRatio="none" aria-hidden="true"><path class="aire" d="${d} L200 48 L0 48 Z"/><path class="trait" d="${d}"/></svg>`;
}
export function barres(valeurs, o = {}) {
  const v = (valeurs || []).slice(-40), haut = Math.max(nombre(o.max) ? o.max : 0, ...v.filter(nombre), 1e-9), pas = 200 / Math.max(1, v.length);
  return v.length ? `<svg class="br-graphe" viewBox="0 0 200 48" preserveAspectRatio="none" aria-hidden="true">${v.map((x, i) => { const h = nombre(x) ? Math.max(2, (Math.max(0, x) / haut) * 48) : 2; return `<rect${nombre(x) ? "" : ' class="pale"'} x="${(i * pas).toFixed(1)}" y="${(48 - h).toFixed(1)}" width="${(pas * 0.7).toFixed(1)}" height="${h.toFixed(1)}" rx="1"/>`; }).join("")}</svg>` : "";
}

// Fond animé de l'accueil (1.0.65) : un ciel qui suit l'heure (aube, jour, crépuscule, nuit) et la météo déjà connue de la
// tour (affichage.meteo : aucune requête de plus). Éteint par défaut (Réglages › Général).
//
// Tout est en CSS (voir ydz.css, « 1.0.65 — ciel ») : ici, seulement le choix des classes. Trois éléments animés au plus,
// en transform/opacity (le processeur graphique du Pi déplace des calques déjà peints, rien n'est repeint) ; aucun canvas,
// aucune boucle. En pause quand l'écran est en veille ou la page cachée ; immobile si « mouvement réduit » est demandé.
import { session } from "./api.js";

const TRANSITION_MIN = 45;        // l'aube et le crépuscule : 45 min avant et après le lever ou le coucher
const minutes = (hm, defaut) => { const m = /^(\d\d):(\d\d)$/.exec(hm || ""); return m ? Number(m[1]) * 60 + Number(m[2]) : defaut; };

/** « aube », « jour », « crepuscule » ou « nuit », d'après le lever et le coucher du soleil calculés par la tour. */
export function phaseDuCiel(nuit, d = new Date()) {
  const lever = minutes(nuit?.lever, 7 * 60 + 30), coucher = minutes(nuit?.coucher, 19 * 60 + 30);
  const t = d.getHours() * 60 + d.getMinutes();
  if (Math.abs(t - lever) <= TRANSITION_MIN) return "aube";
  if (Math.abs(t - coucher) <= TRANSITION_MIN) return "crepuscule";
  return t > lever && t < coucher ? "jour" : "nuit";
}
/** L'effet léger, d'après l'icône de la météo (liste fermée du démon) : "pluie", "neige", "nuages", "clair" ou "". */
export function effetDuCiel(meteo) {
  const i = meteo?.icone;
  if (["cloud-rain", "cloud-drizzle", "cloud-lightning"].includes(i)) return "pluie";
  if (i === "cloud-snow") return "neige";
  if (["cloud", "cloud-sun", "cloud-moon", "cloud-fog"].includes(i)) return "nuages";
  return i === "sun" || i === "moon" ? "clair" : "";
}
/** Le calque de fond (HTML), ou "" si l'option est éteinte. Trois <i> : ce sont les seuls éléments animés. */
export function ciel(e) {
  const a = e?.affichage;
  if (a?.fond_anime !== true) return "";
  const force = session.demo ? new URLSearchParams(location.search).get("ciel") : null;    // démonstration : ?ciel=nuit
  const phase = ["aube", "jour", "crepuscule", "nuit"].includes(force) ? force : phaseDuCiel(a.nuit);
  const effet = effetDuCiel(a.meteo);
  // classes préfixées : « nuit », « jour » et « aube » existent déjà (nuit de l'écran, carte du jour, lever de soleil)
  return `<div class="ciel ph-${phase}${effet ? ` fx-${effet}` : ""}" data-cle="ciel" aria-hidden="true"><i></i><i></i><i></i></div>`;
}
if (typeof document !== "undefined") {
  const marquer = () => document.documentElement.classList.toggle("page-cachee", document.hidden);
  document.addEventListener("visibilitychange", marquer);
  marquer();
}

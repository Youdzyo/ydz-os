// YDZ — Thème clair ou sombre et teinte d'accent, propres à chaque appareil (localStorage), avec un défaut réglé sur la tour (1.0.74).
//
// Les règles (quel thème, à quelle heure) sont dans theme-tot.js, exécuté avant le premier affichage ; ici, la suite : suivre l'état de la
// tour, l'heure et l'appareil pendant que la page vit. Changer de thème ne fait que poser deux attributs sur <html> : les couleurs sont
// des variables (css/themes.css), rien n'est rechargé ni redessiné. Aucune requête : le défaut de la tour, le soleil et la nuit de
// l'écran arrivent avec l'état ordinaire.
const T = () => window.YDZ_THEME;

/** Les teintes (mêmes identifiants que css/themes.css et ydz/apparence.py). `pastille` : la couleur montrée dans le choix. */
export const ACCENTS = [
  { id: "terracotta", nom: "Braise" }, { id: "mousse", nom: "Mousse" }, { id: "lagon", nom: "Lagon" },
  { id: "azur", nom: "Océan" }, { id: "indigo", nom: "Indigo" }, { id: "lilas", nom: "Lilas" }, { id: "rose", nom: "Rose" }, { id: "ardoise", nom: "Ardoise" },
];
export const THEMES = [
  { id: "sombre", nom: "Toujours sombre", icone: "moon", aide: "Comme depuis le début." },
  { id: "clair", nom: "Toujours clair", icone: "sun", aide: "Fond clair, texte foncé." },
  { id: "appareil", nom: "Comme l'appareil", icone: "smartphone", aide: "Suit le réglage clair ou sombre du téléphone ou du PC." },
  { id: "soleil", nom: "Selon le soleil", icone: "sunrise", aide: "Clair le jour, sombre du coucher au lever." },
];
const VU = "ydz_theme_vu";
let surChangement = () => {};
let nuitEcran = null, theme = null;             // null : aucun état reçu encore (A74-04) : la nuit gardée par theme-tot.js vaut toujours

const ecrire = (cle, v) => { try { if (v === null) localStorage.removeItem(cle); else localStorage.setItem(cle, v); } catch { essai[cle] = v; } };
const essai = {};                              // stockage indisponible (navigation privée stricte) : le choix vaut pour cette page
const lire = (cle) => (cle in essai ? essai[cle] : T().lire(cle));

/** Le choix de cet appareil, ou null : il suit la tour. */
export const themeChoisi = () => (T().MODES.includes(lire("ydz_theme")) ? lire("ydz_theme") : null);
export const accentChoisi = () => (T().ACCENTS.includes(lire("ydz_accent")) ? lire("ydz_accent") : null);
/** Le défaut de la tour, tel qu'elle l'a dit la dernière fois. */
export const defautTour = () => { const v = T().vu(); return { theme: v.theme, accent: v.accent }; };
export const accentActuel = () => accentChoisi() || defautTour().accent;
/** « clair » ou « sombre » : ce qui est affiché en ce moment. */
export const themeAffiche = () => document.documentElement.getAttribute("data-theme") || "sombre";

export function appliquer() {
  const plus = nuitEcran === null ? {} : { nuit: nuitEcran };
  if ("ydz_theme" in essai && essai.ydz_theme) plus.mode = essai.ydz_theme;
  if ("ydz_accent" in essai && essai.ydz_accent) plus.accent = essai.ydz_accent;
  const t = T().appliquer(plus);
  if (theme !== null && t !== theme) surChangement(t);
  theme = t;
}
/** null : suivre la tour. */
export function choisirTheme(id) { if (id === null || T().MODES.includes(id)) { ecrire("ydz_theme", id); appliquer(); } }
export function choisirAccent(id) { if (id === null || T().ACCENTS.includes(id)) { ecrire("ydz_accent", id); appliquer(); } }

/** main.js, à chaque état reçu. `ecran` : cette page est l'écran de la tour : pendant sa nuit (heures, soleil ou mode Nuit), il reste sombre.
    Ce qui change est gardé pour le prochain chargement : une écriture quand le défaut, le soleil (un par jour) ou la nuit changent. */
export function suivreEtat(e, ecran = false) {
  const v = T().vu(), a = e?.apparence && typeof e.apparence === "object" ? e.apparence : null, n = e?.affichage?.nuit || {};
  nuitEcran = Boolean(ecran && (n.en_cours === true || e?.mode?.actif === "nuit"));
  const neuf = {
    theme: a && T().MODES.includes(a.theme) ? a.theme : v.theme, accent: a && T().ACCENTS.includes(a.accent) ? a.accent : v.accent,
    lever: typeof n.lever === "string" ? n.lever.slice(0, 5) : v.lever, coucher: typeof n.coucher === "string" ? n.coucher.slice(0, 5) : v.coucher, nuit: nuitEcran,
  };
  if (Object.keys(neuf).some((k) => neuf[k] !== v[k])) ecrire(VU, JSON.stringify(neuf));
  appliquer();
}

/** Une fois, au démarrage : l'heure (selon le soleil) et le réglage de l'appareil (prefers-color-scheme) sont suivis sans rien demander. */
export function demarrer(fn) {
  surChangement = fn || surChangement;
  appliquer();
  setInterval(appliquer, 30000);
  try { window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", appliquer); } catch { /* ancien navigateur : au prochain passage */ }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) appliquer(); });
  window.addEventListener("storage", (ev) => { if (ev.key === null || String(ev.key).startsWith("ydz_theme") || ev.key === "ydz_accent") appliquer(); });   // un autre onglet
}

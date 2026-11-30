// YDZ — Couleur d'accent de l'interface, propre à chaque appareil (localStorage). On ne fait que
// redéfinir quelques variables CSS d'accent sur :root ; par défaut « terracotta » = les valeurs
// d'origine (aucun changement). L'écran de la tour (kiosque) garde sa couleur par défaut.

export const ACCENTS = [
  { id: "terracotta", nom: "Terracotta", accent: "#d9713f", clair: "#f08d5c", fond: "rgba(217,113,63,0.14)", sur: "#1b0c04" },
  { id: "ambre", nom: "Ambre", accent: "#e0a33d", clair: "#f3bd5f", fond: "rgba(224,163,61,0.14)", sur: "#241a06" },
  { id: "sauge", nom: "Sauge", accent: "#6aa877", clair: "#8cc79a", fond: "rgba(106,168,119,0.14)", sur: "#0a1810" },
  { id: "azur", nom: "Azur", accent: "#4f90d0", clair: "#74b0e8", fond: "rgba(79,144,208,0.14)", sur: "#06131f" },
  { id: "lilas", nom: "Lilas", accent: "#a87fd0", clair: "#c4a0e8", fond: "rgba(168,127,208,0.14)", sur: "#140a1f" },
  { id: "rose", nom: "Rose", accent: "#d06a8e", clair: "#e890b0", fond: "rgba(208,106,142,0.14)", sur: "#1f0a12" },
];

const DEFAUT = "terracotta";
const CLE = "ydz_accent";

function lireChoix() {
  try { return localStorage.getItem(CLE) || DEFAUT; } catch { return DEFAUT; }
}

export function accentActuel() {
  const id = lireChoix();
  return ACCENTS.some((a) => a.id === id) ? id : DEFAUT;
}

function appliquer(id) {
  const a = ACCENTS.find((x) => x.id === id) || ACCENTS[0];
  const r = document.documentElement.style;
  r.setProperty("--accent", a.accent);
  r.setProperty("--accent-clair", a.clair);
  r.setProperty("--accent-fond", a.fond);
  r.setProperty("--sur-accent", a.sur);
}

// Choix de l'utilisateur : on enregistre puis on applique.
export function choisirAccent(id) {
  if (!ACCENTS.some((a) => a.id === id)) return;
  try { localStorage.setItem(CLE, id); } catch { /* stockage indispo : on applique quand même pour la session */ }
  appliquer(id);
}

// Au démarrage : applique le choix enregistré (appelé tôt dans main.js pour éviter tout clignotement).
export function appliquerSauvegarde() { appliquer(accentActuel()); }

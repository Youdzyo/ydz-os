// Routines (1.0.71) : les phrases d'une action et d'un déclencheur, les boutons de l'écran de la tour. Contrat : ydz/routines.py,
// automatismes.py. Tout ce qui vient du démon (noms, textes) passe par esc(). Le démon revérifie tout ce qu'il reçoit.
import { esc, ic } from "./outils.js";
import { S, btn, toast, rendre } from "./noyau.js";
import { agir, lire } from "./api.js";
import { NOMS as MORCEAUX } from "./musique-partitions.js";
import { visiter } from "./ecran.js";

export const ICONES = ["moon", "door-open", "clapperboard", "sun", "music", "lightbulb", "laptop", "gamepad-2", "house", "bell", "timer", "sparkles"];
export const liste = (v) => (Array.isArray(v) ? v : []);
export const objet = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
export const icone = (v) => (ICONES.includes(v) ? v : "sparkles");
export const JOURS = [["lun", "L", "lundi"], ["mar", "M", "mardi"], ["mer", "M", "mercredi"], ["jeu", "J", "jeudi"], ["ven", "V", "vendredi"], ["sam", "S", "samedi"], ["dim", "D", "dimanche"]];
export const DUREES = { "1h": "1\u00a0heure", "2h": "2\u00a0heures", "3h": "3\u00a0heures", "4h": "4\u00a0heures", "7h": "Jusqu'à 7\u00a0h" };
export const PAGES = { accueil: "Accueil", cadre: "Cadre photo", scene: "Bureaux", agenda: "Agenda", musique: "Musique", courses: "Courses", pomodoro: "Pomodoro", jeux: "Serveurs de jeu", routines: "Routines" };
export const TEINTES = { bougie: "Bougie", ambre: "Ambre", peche: "Pêche", corail: "Corail", rose: "Rose", miel: "Miel" };
export const INTENSITES = { faible: "Faible", moyenne: "Moyenne", forte: "Forte" };
/** type -> [nom, icône, réglages de départ] */
export const TYPES = {
  mode: ["Changer de mode", "layers", { mode: "nuit", duree: null }], minuteur: ["Lancer un minuteur", "timer", {}], musique: ["Musique de la tour", "music", { commande: "lecture" }],
  veilleuse: ["Veilleuse", "lightbulb", { teinte: "bougie", intensite: "faible", minutes: 30 }], ecran: ["Écran de la tour", "tv", { commande: "page", page: "accueil" }],
  message: ["Message sur l'écran", "message-square", { texte: "", minutes: 5 }], pc: ["Réveiller le PC", "laptop", { cible: "pc" }], app: ["Démarrer ou arrêter une app", "layout-grid", { sens: "demarrer" }],
  notification: ["M'envoyer une notification", "bell", { texte: "" }], attendre: ["Attendre", "hourglass", { minutes: 10 }],
};
export const minutes = (m) => (m < 60 ? `${m}\u00a0min` : `${Math.floor(m / 60)}\u00a0h${m % 60 ? `\u00a0${String(m % 60).padStart(2, "0")}` : ""}`);
const nomDe = (l, id, defaut) => liste(l).find((x) => x?.id === id)?.nom || defaut;

/** Une action en une phrase (texte brut : à passer par esc). */
export function phrase(a, o = {}) {
  switch (a?.type) {
    case "mode": return `Mode ${nomDe(o.modes, a.mode, a.mode)}${a.duree && DUREES[a.duree] ? `, ${DUREES[a.duree].toLowerCase()}` : ""}`;
    case "minuteur": return `Minuteur « ${nomDe(o.favoris, a.favori, "disparu")} »`;
    case "musique": return a.commande === "volume" ? `Volume de la musique à ${a.valeur} %` : a.commande === "morceau" ? `Musique : « ${MORCEAUX[a.valeur] || "?"} »` : a.commande === "playlist" ? `Playlist « ${nomDe(o.playlists, a.valeur, "disparue")} »` : { lecture: "Lancer la musique", pause: "Couper la musique", suivant: "Morceau suivant" }[a.commande] || "Musique";
    case "veilleuse": return a.eteindre ? "Éteindre la veilleuse" : `Veilleuse ${(TEINTES[a.teinte] || "").toLowerCase()}, ${(INTENSITES[a.intensite] || "").toLowerCase()}, ${minutes(a.minutes)}`;
    case "ecran": return a.commande === "page" ? `Écran : page ${PAGES[a.page] || a.page}` : { auto: "Écran : reprendre ses pages", allumer: "Rallumer l'écran", veille: "Mettre l'écran en veille" }[a.commande] || "Écran";
    case "message": return `Afficher « ${a.texte} » ${minutes(a.minutes)}`;
    case "pc": return `Réveiller ${nomDe(o.pcs, a.cible, "le PC")}`;
    case "app": return `${a.sens === "arreter" ? "Arrêter" : "Démarrer"} ${nomDe(o.apps, a.app, a.app || "une app")}`;
    case "notification": return `Me notifier « ${a.texte} »`;
    case "attendre": return `Attendre ${minutes(a.minutes)}`;
    default: return "Action inconnue";
  }
}
export function jours(l) {
  const n = liste(l);
  if (n.length === 7) return "tous les jours";
  if (n.join() === "lun,mar,mer,jeu,ven") return "en semaine";
  if (n.join() === "sam,dim") return "le week-end";
  return JOURS.filter(([id]) => n.includes(id)).map((j) => j[2]).join(", ");
}
/** Un déclencheur en une phrase (texte brut). */
export function phraseSi(d, o = {}) {
  switch (d?.type) {
    case "heure": return `il est ${d.heure}, ${jours(d.jours)}`;
    case "soleil": return `le soleil se ${d.quand === "lever" ? "lève" : "couche"}${d.decalage ? ` (${Math.abs(d.decalage)} min ${d.decalage < 0 ? "avant" : "après"})` : ""}, ${jours(d.jours)}`;
    case "mode": return `la tour passe en mode ${nomDe(o.modes, d.mode, d.mode)}`;
    case "telephone": return d.sens === "arrivee" ? "mon téléphone arrive à la maison" : "mon téléphone quitte la maison";
    case "pc": return d.sens === "allume" ? "le PC s'allume" : "le PC s'éteint";
    case "alerte": return `une alerte « ${nomDe(o.alertes, d.alerte, d.alerte)} » arrive`;
    case "joueur": return "un joueur rejoint le serveur Minecraft";
    case "temperature": return `le Pi atteint ${d.seuil} °C`;
    default: return "déclencheur inconnu";
  }
}

// ------------------------------------------------------------------------------------------------ écran de la tour
let lu = null, lecture = false, apres = 0;                  // dernière réponse ; lecture en cours ; pas de relecture avant
/** Les routines marquées pour l'écran, revérifiées. L'état ne porte qu'une révision : la liste est relue seulement quand elle change. */
export function boutons(e = S.etat) {
  const r = e?.routines?.r;
  if (typeof r !== "string") { lu = null; return []; }
  if (lu?.revision !== r && !lecture && Date.now() >= apres) {
    lecture = true;
    apres = Date.now() + 2000;
    lire("/api/routines?boutons=1").then((x) => { if (S.etat?.routines) lu = x; }, () => { apres = Date.now() + 10000; }).finally(() => { lecture = false; rendre(); });
  }
  return propres(lu?.ecran);
}
const propres = (l) => liste(l).filter((r) => r && /^[0-9a-f]{8}$/.test(r.id || "")).slice(0, 20)
  .map((r) => ({ id: r.id, nom: String(r.nom || "").slice(0, 30), icone: icone(r.icone), en_cours: r.en_cours === true }));
export const bouton = (r) => `<button type="button" class="rt-bouton${r.en_cours ? " cours" : ""}" data-action="rt-ecran" data-id="${r.id}" data-c="${r.en_cours ? 1 : 0}" data-cle="rt-b-${r.id}">${ic(r.icone)}<span>${esc(r.nom)}</span>${r.en_cours ? `<small>En cours, toucher pour arrêter</small>` : ""}</button>`;
export function pageRoutines(e) {
  const l = boutons(e);
  return `<section class="jn-ecran rt-ecran" data-cle="p-routines"><header>${btn("rt-retour", "Accueil", { icone: "chevron-left", classe: "discret" })}<h1>Routines</h1></header>
    ${l.length ? `<div class="rt-boutons n${l.length > 12 ? "20" : l.length}">${l.map(bouton).join("")}</div>` : `<div class="jn-vide">${ic("workflow")}<p><b>Aucune routine pour cet écran.</b><br>Dans une routine, allume « Sur l'écran de la tour, sans code ».</p></div>`}</section>`;
}
/** Le bouton de l'accueil de l'écran : seulement s'il y a quelque chose à montrer. */
export const boutonEcran = (e = S.etat) => (boutons(e).length ? `<button type="button" class="jn-bouton rt-ouvre" aria-label="Routines" data-action="rt-ouvrir-ecran" data-cle="jn-p-routines">${ic("workflow")}<span>Routines</span></button>` : "");
/** La bande de l'accueil du téléphone et du PC : les mêmes boutons, ou un simple lien tant qu'aucune routine n'est marquée. */
export function bandeRoutines(e = S.etat) {
  const l = boutons(e);
  return l.length ? `<section class="rt-bande" data-cle="rt-bande" aria-label="Routines"><header><h2 class="intertitre">Routines</h2><a href="#/routines">Tout voir</a></header><div class="rt-puces">${l.slice(0, 8).map((r) => `<button type="button" class="rt-puce${r.en_cours ? " cours" : ""}" data-action="rt-ecran" data-id="${r.id}" data-c="${r.en_cours ? 1 : 0}" data-cle="rt-p-${r.id}">${ic(r.en_cours ? "square" : r.icone)}<span>${esc(r.nom)}</span></button>`).join("")}</div></section>` : `<a class="ju-lien" href="#/routines" data-cle="rt-lien">${ic("workflow")}<span><b>Routines et automatisations</b><small>Plusieurs actions d'un appui, « si… alors… », mode Absent, PC la nuit</small></span>${ic("chevron-right")}</a>`;
}
export const actionsRoutines = {
  async "rt-ecran"({ id, c }) {
    if (!/^[0-9a-f]{8}$/.test(id || "")) return;
    const r = await agir("/api/routines", { action: c === "1" ? "arreter" : "lancer", id });
    toast(typeof r.texte === "string" ? r.texte.slice(0, 200) : "C'est fait.", "ok");
    rendre();
  },
  "rt-ouvrir-ecran"() { visiter("routines"); },
  "rt-retour"() { visiter(null); },
};

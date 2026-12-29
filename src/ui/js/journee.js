// Quotidien, suite (1.0.69) : liste de courses, Pomodoro, anniversaires, soleil et lune, résumé du soir. Ce fichier lit l'état et
// porte ce qui s'affiche hors de la page « Quotidien » (vues/journee.js) : la bande de l'accueil et les pages de l'écran de la tour.
//
// Contrat : ydz/journee.py. L'état envoyé toutes les 2 s ne porte qu'une révision par bloc (bloc « journee ») ; `suivre` lit la route du
// bloc (/api/courses, /api/quotidien, /api/pomodoro, /api/ciel, /api/resume-soir) à l'ouverture, puis seulement quand sa révision
// change. En mode Invités, l'état n'a pas ce bloc : rien n'est lu et ce qui l'était est oublié. Tout texte venu du démon est coupé puis échappé (esc) ; les
// choix sont revérifiés dans des listes fermées. Le compte à rebours avance par horloge.js ([data-decompte], [data-avance]) :
// aucun rendu complet par seconde.
import { esc, ic, val } from "./outils.js";
import { S, btn, rendre, toast } from "./noyau.js";
import { agir, lire } from "./api.js";
import { decompte, maintenantTour } from "./horloge.js";
import { roleEcran } from "./musique.js";
import { carillon } from "./quotidien.js";
import { invites, visiter } from "./ecran.js";

const RE_ID = /^[0-9a-f]{8}$/;
const RE_DATE = /^\d{4}-\d{2}-\d{2}$/;
const RE_HEURE = /^([01]\d|2[0-3]):[0-5]\d$/;
const entier = (v) => Number.isSafeInteger(v);
const texte = (v, n) => (typeof v === "string" ? v.slice(0, n) : "");
const objet = (v) => (v && typeof v === "object" ? v : {});
export const MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
// Les listes FERMÉES du démon (il les revérifie) : ici plutôt que dans l'état, envoyé toutes les 2 secondes.
export const CHOIX = {
  travail: [15, 20, 25, 30, 45, 50], pause: [3, 5, 10, 15], longue: [10, 15, 20, 30], cycles: [1, 2, 3, 4, 6, 8],
  gel: [3, 2, 1, 0, -2, -5], pluie: [50, 60, 70, 80, 90], canicule: [30, 32, 34, 35, 36, 38, 40], soir: [10, 20, 30, 40, 50, 60],
  heures: ["18:00", "19:00", "20:00", "21:00", "22:00", "23:00"],
};
export const PHASES = { travail: ["Travail", "laptop"], pause: ["Pause", "coffee"], longue: ["Pause longue", "coffee"] };

// ------------------------------------------------------------------------------------------------ blocs, relus quand ils changent
const ROUTES = { courses: "/api/courses", dates: "/api/quotidien", pomodoro: "/api/pomodoro", ciel: "/api/ciel", soir: "/api/resume-soir" };
const V = { courses: null, dates: null, pomodoro: null, ciel: null, soir: null };       // bloc -> dernière réponse de sa route
const lecture = {}, essai = {};                 // bloc -> lecture en cours ; instant du dernier échec
/** Une réponse de route (lecture ou action) : c'est la nouvelle valeur du bloc. */
export function retenir(bloc, r) { if (r && typeof r === "object") V[bloc] = r; }
export const soir = () => objet(V.soir);
function suivre(e) {
  const j = e?.journee;
  if (!j || invites(e).restreint) { for (const b of Object.keys(V)) V[b] = null; return; }
  for (const [b, route] of Object.entries(ROUTES)) {
    const r = j[b]?.r;
    if (typeof r !== "string" || V[b]?.revision === r || lecture[b] || Date.now() - (essai[b] || 0) < 10000) continue;
    lecture[b] = true;
    lire(route).then((x) => { if (S.etat?.journee) retenir(b, x); }, () => { essai[b] = Date.now(); }).finally(() => { lecture[b] = false; rendre(); });
  }
}

// ------------------------------------------------------------------------------------------------ état reçu
export function courses() {
  const l = (Array.isArray(V.courses?.articles) ? V.courses.articles : []).filter((x) => x && RE_ID.test(x.id)).slice(0, 60)
    .map((x) => ({ id: x.id, nom: texte(x.nom, 60), quantite: texte(x.quantite, 20), coche: x.coche === true }));
  return { articles: l, restants: l.filter((x) => !x.coche), coches: l.filter((x) => x.coche) };
}
export function pomodoro(e = S.etat) {
  const p = objet(V.pomodoro), live = objet(e?.journee?.pomodoro).fin, r = objet(p.reglages), j = objet(p.jour);
  const actif = p.actif === true && Boolean(PHASES[p.phase]) && entier(p.fin) && entier(p.duree_s) && p.duree_s > 0;
  const fin = entier(live) ? live : p.fin;                    // l'état porte la fin à l'heure de la tour
  const nombre = (v, defaut) => (entier(v) ? v : defaut);
  return {
    actif, phase: actif ? p.phase : null, cycle: nombre(p.cycle, 1), cycles: nombre(p.cycles, 4), fin: actif ? fin : null, duree_s: actif ? p.duree_s : null,
    suivante: actif && PHASES[p.suivante?.phase] ? { phase: p.suivante.phase, minutes: nombre(p.suivante.minutes, 0) } : null,
    num: nombre(p.num, 0), mode_pose: p.mode_pose === true, jour: { n: nombre(j.n, 0), minutes: nombre(j.minutes, 0) },
    reglages: { travail: nombre(r.travail, 25), pause: nombre(r.pause, 5), longue: nombre(r.longue, 15), cycles: nombre(r.cycles, 4), son: r.son === true },
  };
}
export function anniversaires() {
  return (Array.isArray(V.dates?.anniversaires) ? V.dates.anniversaires : []).filter((a) => a && RE_ID.test(a.id) && entier(a.jour) && a.jour >= 1 && a.jour <= 31 && MOIS[a.mois - 1] && entier(a.jours)).slice(0, 40)
    .map((a) => ({
      id: a.id, genre: a.genre === "date" ? "date" : "anniversaire", nom: texte(a.nom, 40), jour: a.jour, mois: a.mois, annee: entier(a.annee) ? a.annee : null, avance: entier(a.avance) ? a.avance : 0,
      heure: RE_HEURE.test(a.heure) ? a.heure : "09:00", annonce: a.annonce === "son" ? "son" : "visuel", notifier: a.notifier === true, actif: a.actif === true,
      jours: a.jours, age: entier(a.age) ? a.age : null, prochain: RE_DATE.test(a.prochain || "") ? a.prochain : null,
    }));
}
export const iconeDate = (a) => (a.genre === "anniversaire" ? "cake" : "calendar");
export const ans = (n) => `${n} an${n > 1 ? "s" : ""}`;

/** Le bloc « ciel » (soleil, lune, alertes, luminosité), ou null tant que la tour ne l'a pas donné. */
export const ciel = () => V.ciel;
/** Les jours de la météo (7 au plus). Les nombres sont revérifiés : ils servent aussi à placer les barres. */
export function joursMeteo(e = S.etat) {
  const n = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  return (Array.isArray(V.ciel?.meteo?.jours) ? V.ciel.meteo.jours : Array.isArray(e?.affichage?.meteo?.jours) ? e.affichage.meteo.jours : []).filter((j) => j && RE_DATE.test(j.date || "")).slice(0, 7)
    .map((j) => ({ date: j.date, min: n(j.min), max: n(j.max), pluie: n(j.pluie), mm: n(j.mm), icone: texte(j.icone, 24), texte: texte(j.texte, 40) }));
}
const dureeMin = (m) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${String(m % 60).padStart(2, "0")}` : ""}`);
export const phraseDuJour = (p) => (p.jour.n ? `${p.jour.n} phase${p.jour.n > 1 ? "s" : ""} de travail aujourd'hui · ${dureeMin(p.jour.minutes)}` : "Aucune phase de travail finie aujourd'hui");

// ------------------------------------------------------------------------------------------------ morceaux partagés
const envoi = new Map();                      // article touché ici : coché tout de suite, la tour confirme
export const estCoche = (x) => (envoi.has(x.id) ? envoi.get(x.id) : x.coche);
/** Une ligne de la liste : toute la ligne se touche. `simple` : sans les boutons de modification (écran de la tour). */
export function ligneArticle(x, simple = false) {
  const c = estCoche(x);
  return `<li class="jn-article${c ? " coche" : ""}" data-cle="jn-a-${x.id}">
    <button type="button" class="jn-cocher" role="checkbox" aria-checked="${c}" data-action="jn-cocher" data-id="${x.id}">${ic(c ? "circle-check" : "circle-dashed")}<span>${esc(x.nom)}</span>${x.quantite ? `<b>${esc(x.quantite)}</b>` : ""}</button>
    ${simple ? "" : `${btn("jn-article-modifier", "", { icone: "pencil", classe: "rond discret", d: { id: x.id }, titre: `Modifier ${x.nom}` })}${btn("jn-article-retirer", "", { icone: "x", classe: "rond discret", d: { id: x.id }, titre: `Retirer ${x.nom}` })}`}</li>`;
}
/** Le cadran : l'anneau se remplit, le temps restant au milieu. */
export function cadran(p) {
  const [nom, icone] = p.actif ? PHASES[p.phase] : ["Prêt", "timer"];
  const reste = p.actif ? Math.max(0, Math.ceil(p.fin - maintenantTour())) : p.reglages.travail * 60;
  const part = p.actif ? (100 - (reste / p.duree_s) * 100).toFixed(1) : 0;
  return `<div class="jn-cadran ${p.actif ? p.phase : "arret"}" data-cle="jn-cadran" role="timer" aria-label="${nom}"${p.actif ? ` data-avance="${p.fin}:${p.duree_s}"` : ""} style="--p:${part}%">
    <div><small>${ic(icone)}${nom}</small><b${p.actif ? ` data-decompte="${p.fin}"` : ""}>${decompte(reste)}</b>
      <span class="jn-points" aria-label="Phase ${p.cycle} sur ${p.cycles}">${Array.from({ length: Math.min(8, p.actif ? p.cycles : p.reglages.cycles) }, (_, i) => `<i class="${p.actif && (i + 1 < p.cycle || (i + 1 === p.cycle && p.phase !== "travail")) ? "fait" : p.actif && i + 1 === p.cycle ? "ici" : ""}"></i>`).join("")}</span></div></div>`;
}
export function suitePomodoro(p) {
  if (!p.actif) return `${p.reglages.cycles} × ${p.reglages.travail} min, pauses de ${p.reglages.pause} min`;
  return p.suivante ? `Ensuite : ${PHASES[p.suivante.phase][0].toLowerCase()}, ${p.suivante.minutes} min` : "Dernière phase de la séance";
}

// ------------------------------------------------------------------------------------------------ accueil (téléphone, PC, tactile)
/** Quatre tuiles : courses, Pomodoro, prochaine date, météo de demain. */
export function bandeJournee(e = S.etat) {
  const c = courses(), p = pomodoro(e), a = anniversaires().filter((x) => x.actif)[0], j = joursMeteo(e)[1];
  const tuile = (o, icone, titre, sous, vif = false) => `<a class="jn-tuile${vif ? " vif" : ""}" href="#/quotidien/${o}" data-cle="jn-t-${o}">${ic(icone)}<span><b>${titre}</b><small>${sous}</small></span></a>`;
  return `<nav class="bande-journee" data-cle="bande-journee" aria-label="Quotidien">
    ${tuile("courses", "shopping-basket", "Courses", c.restants.length ? `${c.restants.length} à acheter` : "Rien à acheter")}
    ${p.actif ? tuile("pomodoro", PHASES[p.phase][1], PHASES[p.phase][0], `<span data-decompte="${p.fin}">${decompte(Math.max(0, Math.ceil(p.fin - maintenantTour())))}</span>`, true) : tuile("pomodoro", "timer", "Pomodoro", p.jour.n ? `${p.jour.n} aujourd'hui` : `${p.reglages.travail} min de travail`)}
    ${a ? tuile("dates", iconeDate(a), esc(a.nom), a.jours <= 1 ? (a.jours ? "Demain" : "Auj.") + (a.age ? ` · ${ans(a.age)}` : "") : `dans ${a.jours} jours`, a.jours === 0) : tuile("dates", "cake", "Anniversaires", "Ajoute une date")}
    ${j ? tuile("meteo", j.icone || "cloud", "Demain", `${val(j.min)}° / ${val(j.max)}°${j.pluie ? ` · ${j.pluie} %` : ""}`) : tuile("meteo", "cloud-sun", "Météo", "7 jours, soleil et lune")}
  </nav>`;
}

// ------------------------------------------------------------------------------------------------ écran de la tour
/** Les fêtes du jour en une seule puce : « Léa 19 ans », « Léa et Tom », « Léa, Tom et 2 autres ». */
function puceFetes(l) {
  if (!l.length) return [];
  const [a, b] = l, reste = l.length - 2;
  const noms = l.length === 1 ? a.nom : reste > 0 ? `${a.nom}, ${b.nom} et ${reste} autre${reste > 1 ? "s" : ""}` : `${a.nom} et ${b.nom}`;
  return [`<li class="tb-compte jour-j" data-cle="jn-fetes" title="${esc(noms)}">${ic(l.some((x) => x.genre === "anniversaire") ? "cake" : "calendar")}<span>${esc(noms)}</span>${l.length === 1 && a.age ? `<b>${ans(a.age)}</b>` : ""}</li>`];
}
/** Pour la bande « Tableau » de l'écran : les fêtes du jour (avec les comptes à rebours), et deux boutons à côté des minuteurs. */
export function bandeEcran(e = S.etat) {
  if (invites(e).restreint) return {};
  const c = courses();
  const bouton = (p, icone, nom, b = "") => `<button type="button" class="jn-bouton" data-action="jn-ecran" data-p="${p}" data-cle="jn-p-${p}">${ic(icone)}<span>${nom}</span>${b}</button>`;
  return {
    fetes: puceFetes(anniversaires().filter((a) => a.actif && a.jours === 0)),
    boutons: `${c.articles.length ? bouton("courses", "shopping-basket", "Courses", `<b>${c.restants.length}</b>`) : ""}${pomodoro(e).actif ? "" : bouton("pomodoro", "timer", "Pomodoro")}`,
  };
}
/** Une séance en cours, en bas de toutes les pages de l'écran (elle remplace la pastille du mode Travail qu'elle a posé). */
export function pastillePomodoro(e, page) {
  const p = pomodoro(e);
  if (!p.actif || page === "pomodoro" || invites(e).restreint) return "";
  return `<button type="button" class="pastille-mode jn-pastille ${p.phase}" data-action="jn-ecran" data-p="pomodoro" data-cle="jn-pastille" aria-label="Pomodoro">${ic(PHASES[p.phase][1])}<b>${PHASES[p.phase][0]}</b><em data-decompte="${p.fin}">${decompte(Math.max(0, Math.ceil(p.fin - maintenantTour())))}</em></button>`;
}
const retour = () => btn("jn-ecran-retour", "Accueil", { icone: "chevron-left", classe: "discret" });
const PAR_PAGE = 24;
export function pageCourses(e) {
  const c = courses(), l = [...c.restants, ...c.coches], reste = l.length - PAR_PAGE;
  return `<section class="jn-ecran jn-e-courses" data-cle="p-courses">
    <header>${retour()}<h1>Liste de courses</h1><p>${c.restants.length ? `${c.restants.length} à acheter` : c.articles.length ? "Tout est pris" : ""}</p>${c.coches.length ? btn("jn-vider", `Vider les cochés (${c.coches.length})`, { icone: "trash-2" }) : ""}</header>
    ${l.length ? `<ul class="jn-liste">${l.slice(0, PAR_PAGE).map((x) => ligneArticle(x, true)).join("")}</ul>${reste > 0 ? `<p class="jn-plus">+ ${reste} autre${reste > 1 ? "s" : ""} sur ton téléphone</p>` : ""}`
    : `<div class="jn-vide">${ic("shopping-basket")}<p><b>La liste est vide.</b><br>Ajoute un article depuis ton téléphone (Accueil › Courses).</p></div>`}
  </section>`;
}
export function boutonsPomodoro(p) {
  return p.actif ? `${btn("jn-pomo", p.phase === "travail" ? "Passer à la pause" : "Reprendre le travail", { icone: "skip-forward", d: { a: "passer" }, off: false })}${btn("jn-pomo", "Arrêter", { icone: "x", d: { a: "arreter" } })}`
    : btn("jn-pomo", "Démarrer", { icone: "play", classe: "plein", d: { a: "demarrer" } });
}
export function pagePomodoro(e) {
  const p = pomodoro(e);
  return `<section class="jn-ecran jn-e-pomodoro" data-cle="p-pomodoro"><header>${retour()}<h1>Pomodoro</h1></header>
    <div class="jn-e-corps">${cadran(p)}<div class="jn-e-cote"><h2>${p.actif ? (p.phase === "travail" ? `Phase ${p.cycle} sur ${p.cycles}` : "Fais une pause") : "Prêt quand tu veux"}</h2>
      <p>${suitePomodoro(p)}</p><p>${phraseDuJour(p)}</p>${p.mode_pose ? `<p class="jn-e-mode">${ic("laptop")}Mode Travail jusqu'à la fin</p>` : ""}<div class="jn-e-boutons">${boutonsPomodoro(p)}</div></div></div>
  </section>`;
}

/** À chaque état reçu : la petite sonnerie d'un changement de phase, sur l'écran de la tour seulement, si elle est allumée. */
let numVu = null;
export function etatJournee(e) {
  suivre(e);
  const p = pomodoro(e);
  if (numVu !== null && p.num > numVu && p.reglages.son && roleEcran() && e?.affichage?.nuit?.en_cours !== true) carillon();
  numVu = p.num;
}

// ------------------------------------------------------------------------------------------------ actions (toutes les pages)
async function envoyer(route, cle, corps) {
  const r = await agir(route, corps);
  retenir(cle, r);
  rendre();
  return r;
}
export const envoyerCourses = (corps) => envoyer("/api/courses", "courses", corps);
export const envoyerPomodoro = (corps) => envoyer("/api/pomodoro", "pomodoro", corps);
export const envoyerCiel = (corps) => envoyer("/api/ciel", "ciel", corps);
export const actionsJournee = {
  async "jn-cocher"({ id }) {
    const x = courses().articles.find((y) => y.id === id);
    if (!x) return;
    const coche = !estCoche(x);
    envoi.set(id, coche);
    rendre();
    try { await envoyerCourses({ action: "cocher", id, coche }); } finally { envoi.delete(id); }
  },
  async "jn-vider"() {
    const n = courses().coches.length;
    await envoyerCourses({ action: "vider_coches" });
    toast(`${n} article${n > 1 ? "s" : ""} retiré${n > 1 ? "s" : ""} de la liste.`, "ok");
  },
  async "jn-pomo"({ a }) { if (["demarrer", "passer", "arreter"].includes(a)) await envoyerPomodoro({ action: a }); },
  "jn-ecran"({ p }) { if (p === "courses" || p === "pomodoro") visiter(p); },
  "jn-ecran-retour"() { visiter(null); },
};

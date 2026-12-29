// 1.0.69 : page « Quotidien » en démonstration. Même contrat que ydz/courses.py, ydz/pomodoro.py, ydz/ciel.py, ydz/resume_soir.py et
// les anniversaires de ydz/quotidien.py. Rien ne sort de la page, rien n'est gardé.
//   ?pomodoro=1 (ou pause)  une séance en cours      ?quotidien_vide=1  ni article ni date      ?fete=0  personne aujourd'hui (sinon : Léa)      ?fete=2  deux fêtes le même jour
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const t = () => Math.floor(Date.now() / 1000);
const deux = (n) => String(n).padStart(2, "0");
const iso = (d) => `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`;
const dans = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d; };
const id8 = () => Math.floor(Math.random() * 0xffffffff).toString(16).padStart(8, "0");
const ok = (json = {}) => ({ statut: 200, json: { ok: true, ...json } });
const err = (statut, code, erreur) => ({ statut, json: { erreur, code } });
const RE_SALE = /[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb]/g;
const net = (v, n) => String(v ?? "").replace(RE_SALE, "").replace(/[<>"'`\\]/g, (c) => ({ "<": "‹", ">": "›", '"': "”", "'": "’", "`": "ˋ", "\\": "/" }[c])).replace(/\s+/g, " ").trim().slice(0, n);
const VIDE = Q.get("quotidien_vide") === "1";

// Comme ydz/journee.py : l'état ne porte qu'une révision par bloc, chaque route rend la sienne.
const empreinte = (x) => { const s = JSON.stringify(x); let h = 5381; for (let i = 0; i < s.length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0; return h.toString(16).padStart(8, "0"); };
const avecRev = (x) => ({ ...x, revision: empreinte({ ...x, fin: 0 }) });
export function journeeDemo() {
  const c = coursesDemo(), p = pomodoroDemo();
  return { courses: { r: c.revision, restants: c.restants, total: c.articles.length }, dates: { r: datesDemo().revision }, pomodoro: { r: p.revision, fin: p.fin }, ciel: { r: cielDemo().revision }, soir: { r: soirDemo().revision } };
}

// --- courses
let ARTICLES = VIDE ? [] : [["Lait", "2 litres"], ["Pain de mie", ""], ["Œufs", "12"], ["Farine de sarrasin complète", "12,5 kilogrammes"], ["Filtres à café", ""], ["Beurre", "", 1], ["Pâtes", "3 paquets", 1]]
  .map(([nom, quantite, c], i) => ({ id: `c0c0a00${i}`, nom, quantite, coche: Boolean(c) }));
export const coursesDemo = () => avecRev({ articles: ARTICLES.map((x) => ({ ...x })), restants: ARTICLES.filter((x) => !x.coche).length, bornes: { articles: 60, nom: 60, quantite: 20 } });
export function coursesAgir(b, noter = () => {}) {
  const x = ARTICLES.find((y) => y.id === b?.id);
  if (["cocher", "supprimer", "modifier"].includes(b?.action) && !x) return err(404, "inconnu_id", "Cet article n'est plus dans la liste.");
  let deja = false;
  if (b?.action === "ajouter" || b?.action === "modifier") {
    const nom = net(b.nom, 60), quantite = net(b.quantite, 20);
    if (!nom) return err(400, "nom", "Écris un texte.");
    const meme = ARTICLES.find((y) => y.nom.toLowerCase() === nom.toLowerCase() && y !== x);
    if (x) Object.assign(x, { nom, quantite });
    else if (meme) { deja = !meme.coche; Object.assign(meme, { coche: false, quantite: quantite || meme.quantite }); }
    else if (ARTICLES.length >= 60) return err(409, "plein", "La liste est pleine (60 articles).");
    else ARTICLES.push({ id: id8(), nom, quantite, coche: false });
    noter("Liste de courses modifiée");
  } else if (b?.action === "cocher") x.coche = b.coche === true;
  else if (b?.action === "supprimer") ARTICLES = ARTICLES.filter((y) => y !== x);
  else if (b?.action === "vider_coches") ARTICLES = ARTICLES.filter((y) => !y.coche);
  else return err(400, "action", "Action inconnue.");
  return ok({ ...coursesDemo(), deja });
}

// --- Pomodoro
const CHOIX = { travail: [15, 20, 25, 30, 45, 50], pause: [3, 5, 10, 15], longue: [10, 15, 20, 30], cycles: [1, 2, 3, 4, 6, 8] };
const P = { r: { travail: 25, pause: 5, longue: 15, cycles: 4, son: false }, i: -1, fin: 0, num: 0, n: 3 };
const phases = () => Array.from({ length: P.r.cycles }, (_, k) => k + 1).flatMap((n) => [["travail", n, P.r.travail], ...(n < P.r.cycles ? [[n % 4 ? "pause" : "longue", n, n % 4 ? P.r.pause : P.r.longue]] : [])]);
if (Q.get("pomodoro")) { P.i = Q.get("pomodoro") === "pause" ? 1 : 2; P.fin = t() + phases()[P.i][2] * 60 - (P.i === 1 ? 70 : 432); }
function suivante() { P.i += 1; P.num += 1; if (P.i >= phases().length) P.i = -1; else P.fin = t() + phases()[P.i][2] * 60; }
export const pomodoroEnCours = () => P.i >= 0;
export function pomodoroDemo() {
  if (P.i >= 0 && t() >= P.fin) { if (phases()[P.i][0] === "travail") P.n += 1; suivante(); }
  const l = phases(), x = l[P.i], s = l[P.i + 1];
  return avecRev({ actif: Boolean(x), phase: x ? x[0] : null, cycle: x ? x[1] : null, cycles: P.r.cycles, fin: x ? P.fin : null, duree_s: x ? x[2] * 60 : null, suivante: x && s ? { phase: s[0], minutes: s[2] } : null,
    num: P.num, mode_pose: Boolean(x), reglages: { ...P.r }, jour: { n: P.n, minutes: P.n * 25 } });
}
export function pomodoroAgir(b) {
  if (b?.action === "demarrer") { if (P.i >= 0) return err(409, "en_cours", "Une séance est déjà en cours."); suivante(); }
  else if (b?.action === "passer" && P.i >= 0) suivante();
  else if (b?.action === "arreter" && P.i >= 0) { P.i = -1; P.num += 1; }
  else if (b?.action === "regler") { for (const k of Object.keys(CHOIX)) if (CHOIX[k].includes(b[k])) P.r[k] = b[k]; if (typeof b.son === "boolean") P.r.son = b.son; }
  else return err(409, "pas_de_seance", "Aucune séance en cours.");
  return ok(pomodoroDemo());
}

// --- anniversaires
const date = (n, o) => { const d = dans(n); return { id: id8(), genre: "anniversaire", jour: d.getDate(), mois: d.getMonth() + 1, annee: null, avance: 0, heure: "09:00", annonce: "visuel", notifier: false, actif: true, ...o }; };
const DATES = VIDE ? [] : [date(Q.get("fete") === "0" ? 4 : 0, { nom: "Léa", annee: dans(4).getFullYear() - 19, avance: 3 }), ...(Q.get("fete") === "2" ? [date(0, { nom: "Tom et Manon", annee: 2001 })] : []), date(23, { nom: "Maman", avance: 7, notifier: true }), date(61, { genre: "date", nom: "Contrôle technique" }), date(140, { nom: "Hugo", annee: 2001 })];
export function datesDemo() {
  const auj = new Date(); auj.setHours(12, 0, 0, 0);
  return avecRev({ anniversaires: DATES.map((a) => {
    const d = new Date(auj.getFullYear(), a.mois - 1, a.jour, 12); if (d < auj) d.setFullYear(d.getFullYear() + 1);
    return { ...a, prochain: iso(d), jours: Math.round((d - auj) / 86400000), age: a.annee && d.getFullYear() > a.annee ? d.getFullYear() - a.annee : null };
  }).sort((x, y) => x.jours - y.jours) });
}
/** Ce que le démon met dans l'agenda du jour : « Anniversaire : Léa (19 ans) ». */
export const fetesDuJour = () => datesDemo().anniversaires.filter((a) => a.actif && a.jours === 0).map((a) => `${a.genre === "anniversaire" ? "Anniversaire : " : ""}${a.nom}${a.age ? ` (${a.age} ans)` : ""}`);
/** L'action si elle concerne une date ; null sinon (demo-quotidien.js la prend). */
export function datesAgir(b, rappels, noter = () => {}) {
  const i = DATES.findIndex((a) => a.id === b?.id);
  if (b?.action === "supprimer" && i >= 0) DATES.splice(i, 1);
  else if (b?.action !== "anniversaire") return null;
  else {
    const a = i >= 0 ? DATES[i] : date(0, { nom: "" });
    if ("nom" in b && !net(b.nom, 40)) return err(400, "nom", "Donne un prénom ou un nom (40 caractères au plus).");
    if ("jour" in b && b.jour > [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][(b.mois || a.mois) - 1]) return err(400, "jour", "Ce jour n'existe pas dans ce mois.");
    for (const k of ["genre", "jour", "mois", "annee", "avance", "heure", "annonce", "notifier", "actif"]) if (k in b) a[k] = b[k];
    if ("nom" in b) a.nom = net(b.nom, 40);
    if (i < 0) DATES.push(a);
  }
  noter("Anniversaire modifié");
  return ok({ ...rappels(), ...datesDemo() });
}
export const icsDemo = () => ({ statut: 200, json: { nom: "ydz-rappels.ics", texte: "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//YDZ OS//Demonstration//FR\r\nEND:VCALENDAR\r\n" } });

// --- soleil, lune, alertes, luminosité ; météo sur 7 jours
const a69 = { gel: { actif: true, seuil: 0 }, pluie: { actif: false, seuil: 70, quand: "heure" }, canicule: { actif: false, seuil: 35 } };
const DEBUT = t();
const L = { actif: false, soir: 30 };
const a = (h, m) => { const d = new Date(); d.setHours(h, m, 0, 0); return Math.floor(d / 1000); };
export const cielDemo = () => avecRev({
  soleil: { lever: a(8, 21), coucher: a(17, 18), lever_h: "08:21", coucher_h: "17:18", duree_s: 32220, ecart_s: 75 },
  lune: { nom: "Lune gibbeuse croissante", forme: "gibbeuse", angle: 128, eclairee: 81, pleine: DEBUT + 4 * 86400, nouvelle: DEBUT + 19 * 86400 },
  alertes: JSON.parse(JSON.stringify(a69)), luminosite: { ...L, possible: true, baissee: false, a_la_main: false }, meteo: { jours: jours7Demo(), maj: DEBUT, fuseau: true },
});
export function cielAgir(b) {
  if (b?.action === "luminosite") { if ("actif" in b) L.actif = b.actif === true; if (Number.isInteger(b.soir)) L.soir = b.soir; }
  else if (b?.action === "alertes") for (const k of Object.keys(a69)) Object.assign(a69[k], b[k] || {});
  else return err(400, "action", "Action inconnue.");
  return ok(cielDemo());
}
export const jours7Demo = () => [[8, 16, "cloud-sun", 10, 0, "Partiellement nuageux"], [9, 14, "cloud-rain", 85, 6.2, "Pluie"], [6, 13, "sun", 5, 0, "Ciel dégagé"], [2, 11, "sun", 0, 0, "Ciel dégagé"], [-1, 8, "cloud-fog", 10, 0, "Brouillard"], [0, 6, "cloud-snow", 60, 3.1, "Neige faible"], [3, 10, "cloud", 25, 0.4, "Couvert"]]
  .map(([min, max, icone, pluie, mm, texte], i) => ({ date: iso(dans(i)), min, max, icone, pluie, mm, texte }));

// --- résumé du soir
const R = { actif: false, heure: "21:00", heures: ["18:00", "19:00", "20:00", "21:00", "22:00", "23:00"], canal: true };
export const soirDemo = () => avecRev({ ...R });
export const soirLireDemo = () => ({ ...soirDemo(), apercu: "3 alertes aujourd'hui : 1 avertissement, 2 informations. Allées et venues (2), Sauvegarde.\n- Sauvegarde ratée : le PC ne répond pas" });
export function soirAgir(b) { if (typeof b?.actif === "boolean") R.actif = b.actif; if (R.heures.includes(b?.heure)) R.heure = b.heure; return ok(soirDemo()); }

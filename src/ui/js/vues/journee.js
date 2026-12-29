// Page « Quotidien » (1.0.69) : courses, Pomodoro, dates qui reviennent, météo (7 jours, soleil, lune, alertes), résumé du soir.
// Pensée pour le téléphone d'abord. L'état et les morceaux partagés avec l'écran de la tour sont dans ../journee.js ; ici, les
// formulaires. Tout est revérifié par le démon.
import { esc, ic, val, ilYA } from "../outils.js";
import { S, btn, champ, interrupteur, toast, rendre, confirmer, choisir } from "../noyau.js";
import { entete } from "../cadre.js";
import { agir, lire } from "../api.js";
import { telecharger } from "../graphes-rapport.js";
import {
  courses, pomodoro, anniversaires, ciel, joursMeteo, ligneArticle, cadran, suitePomodoro, boutonsPomodoro, phraseDuJour, iconeDate, ans, MOIS, CHOIX,
  envoyerCourses, envoyerPomodoro, envoyerCiel, retenir, soir,
} from "../journee.js";

const ONGLETS = [["courses", "Courses", "shopping-basket"], ["pomodoro", "Pomodoro", "timer"], ["dates", "Dates", "cake"], ["meteo", "Météo", "cloud-sun"], ["soir", "Soir", "bell"]];
const RE_HEURE = /^([01]\d|2[0-3]):[0-5]\d$/;
const AVANCES = [[0, "Jour J"], [1, "+ la veille"], [2, "+ 2 j avant"], [3, "+ 3 j avant"], [7, "+ 1 sem."], [14, "+ 2 sem."]];
const fini = (v) => typeof v === "number" && Number.isFinite(v);
const heureDe = (t) => (fini(t) ? new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : "–");
const bloc = (cle, icone, titre, corps, droite = "") => `<section class="carte bloc" data-cle="jn-${cle}"><header class="jn-tete"><h2 class="bloc-titre">${ic(icone)}${titre}</h2>${droite}</header>${corps}</section>`;
const segments = (action, liste, v, label, d = "", classe = "") => `<div class="segments jn-seg${classe}" role="radiogroup" aria-label="${label}">${liste.map(([x, nom]) => `<button type="button" class="${String(x) === String(v) ? "actif" : ""}" role="radio" aria-checked="${String(x) === String(v)}" data-action="${action}" data-v="${x}"${d}>${nom}</button>`).join("")}</div>`;
const option = (titre, aide, inter) => `<label class="reglage en-ligne"><span class="reglage-nom">${titre}</span>${inter}${aide ? `<small>${aide}</small>` : ""}</label>`;

// ------------------------------------------------------------------------------------------------ courses
function ongletCourses(vue) {
  const c = courses(), d = vue.donnees, ed = d.crId && c.articles.find((x) => x.id === d.crId);
  return `<div class="jn-une">${bloc("courses", "shopping-basket", "Liste de courses", `
    <div class="jn-saisie">${champ("crNom", d.crNom || "", { placeholder: "Lait, pain…", max: 60, label: "Article", entree: "jn-article-ok" })}${champ("crQte", d.crQte || "", { placeholder: "Qté", max: 20, label: "Quantité (facultative)", entree: "jn-article-ok" })}
      ${btn("jn-article-ok", "", { icone: ed ? "check" : "plus", classe: "plein rond", titre: ed ? "Enregistrer l'article" : "Ajouter l'article" })}${ed ? btn("jn-article-annuler", "", { icone: "x", classe: "rond discret", titre: "Annuler" }) : ""}</div>
    ${c.articles.length ? `<ul class="jn-liste">${[...c.restants, ...c.coches].map((x) => ligneArticle(x)).join("")}</ul>` : `<div class="qr-vide"><span class="rc-ic">${ic("shopping-basket")}</span><p><b>La liste est vide.</b><br>La même liste sur ton téléphone, ton PC et l'écran de la tour.</p></div>`}
    ${c.coches.length ? `<div class="actions">${btn("jn-vider", `Vider les cochés (${c.coches.length})`, { icone: "trash-2" })}</div>` : ""}
    <p class="note-fine">${ic("mic")}Avec Siri : « ajoute du lait à la liste de courses ». Coche « Liste de courses » dans un raccourci (<a href="#/reglages/raccourcis-siri">Réglages › Raccourcis Siri</a>).</p>`,
  c.articles.length ? `<span class="jn-compte">${c.restants.length ? `${c.restants.length} à acheter` : "Tout est pris"}</span>` : "")}</div>`;
}

// ------------------------------------------------------------------------------------------------ Pomodoro
function ongletPomodoro() {
  const p = pomodoro(), r = p.reglages, m = S.etat?.mode, garde = Boolean(m?.actif) && m.actif !== "normal";
  const reglage = (k, nom, unite) => `<div class="jn-reglage"><p>${nom}${unite}</p>${segments("jn-pomo-regler", CHOIX[k].map((x) => [x, x]), r[k], nom, ` data-k="${k}"`)}</div>`;
  return `<div class="jn-deux">${bloc("pomodoro", "timer", "Pomodoro", `
    ${cadran(p)}<p class="jn-suite">${suitePomodoro(p)}</p><div class="actions jn-centre">${boutonsPomodoro(p)}</div>
    <p class="jn-suite pale">${phraseDuJour(p)}</p>
    <p class="note-fine">${ic("laptop")}${p.actif ? (p.mode_pose ? "Mode Travail jusqu'à la fin de la séance, puis retour au mode Normal." : "La tour garde son mode : la séance ne fait que compter.")
      : garde ? `La tour est en mode ${esc(m.nom)} : elle y reste, notifications et écran compris. Le Pomodoro ne fait que compter.` : "Pendant la séance, la tour passe en mode Travail (les notifications courantes attendent), puis revient au mode Normal."}</p>`)}
    ${bloc("pomodoro-reglages", "sliders-horizontal", "Durées", `${reglage("travail", "Travail", " (minutes)")}${reglage("pause", "Pause", " (minutes)")}${reglage("longue", "Pause longue, toutes les 4 phases", " (minutes)")}${reglage("cycles", "Phases de travail par séance", "")}
    ${option("Petite sonnerie", "Trois notes sur l'écran de la tour à chaque changement de phase, jamais la nuit.", interrupteur("jn-pomo-son", r.son, {}, "Petite sonnerie"))}
    ${p.actif ? `<p class="note-fine">${ic("info")}Les nouvelles durées valent pour la prochaine séance.</p>` : ""}`)}</div>`;
}

// ------------------------------------------------------------------------------------------------ dates
function editeurDate(d) {
  const ed = d.ed;
  return `<div class="qr-editeur carte" data-cle="jn-date-ed">
    ${segments("jn-genre", [["anniversaire", "Anniversaire"], ["date", "Autre date"]], ed.genre, "Sorte de date")}
    ${champ("daNom", d.daNom, { placeholder: ed.genre === "date" ? "Contrôle technique, assurance…" : "Prénom", max: 40, label: ed.genre === "date" ? "Nom de la date" : "Prénom" })}
    <div class="jn-date-rang"><label class="qr-heure"><span>Jour</span><input class="champ" type="number" min="1" max="31" inputmode="numeric" value="${esc(d.daJour)}" data-champ="daJour" aria-label="Jour"></label>
      <div class="qr-heure"><span>Mois</span><button type="button" class="champ jn-mois" data-action="jn-mois" aria-label="Mois : ${MOIS[ed.mois - 1]}">${MOIS[ed.mois - 1]}${ic("chevron-down", "pale")}</button></div>
      <label class="qr-heure"><span>Année <em>facultative</em></span><input class="champ" type="number" min="1900" max="2100" inputmode="numeric" value="${esc(d.daAnnee)}" data-champ="daAnnee" placeholder="pour l'âge" aria-label="Année (facultative)"></label></div>
    <h4 class="qr-sous">Rappel</h4>
    ${segments("jn-avance", AVANCES, ed.avance, "Rappel", "", " trois")}
    <label class="qr-heure"><span>À</span><input class="champ" type="time" value="${esc(d.daHeure)}" data-champ="daHeure" aria-label="Heure du rappel"></label>
    ${option("Sonnerie courte sur la tour", "", interrupteur("jn-date-son", ed.annonce === "son", {}, "Sonnerie courte sur la tour"))}
    ${option("Notification téléphone", "Discord ou ntfy, en plus de la carte sur l'écran.", interrupteur("jn-date-notifier", ed.notifier, {}, "Notification téléphone"))}
    <div class="hz-editeur-pied">${ed.id ? btn("jn-date-supprimer", "Supprimer", { icone: "trash-2", classe: "discret danger-texte" }) : ""}<span class="hz-vide"></span>${btn("jn-date-annuler", "Annuler", { classe: "discret" })}${btn("jn-date-ok", ed.id ? "Enregistrer" : "Ajouter", { icone: "check", classe: "plein" })}</div></div>`;
}
function ligneDate(a) {
  const quand = `${a.jour === 1 ? "1er" : a.jour} ${MOIS[a.mois - 1]}`;
  return `<li class="qr-ligne${a.actif ? "" : " eteint"}" data-cle="jn-d-${a.id}"><button type="button" class="qr-corps" data-action="jn-date-modifier" data-id="${a.id}" aria-label="Modifier ${esc(a.nom)}">
    <span class="rc-ic">${ic(iconeDate(a))}</span><span class="qr-txt"><b>${esc(a.nom)}</b><small>${a.jours === 0 ? '<b class="jn-jourj">Aujourd\'hui</b> · ' : ""}${quand}${a.age ? ` · ${a.genre === "anniversaire" ? ans(a.age) : `${ans(a.age)} déjà`}` : ""}${a.avance ? ` · rappel ${a.avance} j avant` : ""}</small></span>
    ${a.jours === 0 ? "" : `<span class="jn-jours">${a.jours === 1 ? "Demain" : `${a.jours} j`}</span>`}</button>${interrupteur("jn-date-basculer", a.actif, { id: a.id }, `Rappel ${a.nom}`)}</li>`;
}
function ongletDates(vue) {
  const l = anniversaires(), d = vue.donnees;
  return `<div class="jn-deux">${bloc("dates", "cake", "Anniversaires et dates", `
    ${d.ed ? editeurDate(d) : ""}
    ${l.length ? `<ul class="qr-liste">${l.map(ligneDate).join("")}</ul>` : d.ed ? "" : `<div class="qr-vide"><span class="rc-ic">${ic("cake")}</span><p><b>Aucune date pour l'instant.</b><br>Un prénom, un jour, un mois : la tour affiche une carte le jour J, et avant si tu veux.</p></div>`}
    ${d.ed ? "" : l.length >= 40 ? `<p class="note-fine">${ic("info")}Quarante dates au plus.</p>` : `<div class="actions">${btn("jn-date-nouvelle", "Ajouter une date", { icone: "plus", classe: "plein" })}</div>`}`)}
    ${bloc("ics", "calendar", "Vers ton calendrier", `<p class="texte">Un fichier .ics avec tes rappels, tes réveils qui se répètent et ces dates, à ouvrir avec le calendrier de ton téléphone ou de ton PC.</p>
    <div class="actions">${btn("jn-ics", "Télécharger le fichier", { icone: "download" })}</div>
    <p class="note-fine">${ic("info")}C'est une copie : ce que tu changes ensuite sur la tour n'y arrive pas tout seul.</p>`)}</div>`;
}

// ------------------------------------------------------------------------------------------------ météo, soleil, lune
function carte7jours() {
  const m = S.etat?.affichage?.meteo, l = joursMeteo();
  if (!m || !l.length) return bloc("meteo7", "cloud-sun", "Météo", `<p class="texte">La météo arrive quelques minutes après l'allumage de la tour.</p>`);
  const v = l.flatMap((j) => [j.min, j.max]).filter(fini), lo = Math.min(...v), hi = Math.max(...v), e = Math.max(1, hi - lo);
  const nom = (j, i) => (i ? new Date(`${j.date}T12:00:00`).toLocaleDateString("fr-FR", { weekday: "short" }).replace(".", "") : "Auj.");
  return bloc("meteo7", "map-pin", esc(m.ville), `
    <div class="jn-maint">${ic(m.icone)}<b>${val(m.temp)}°</b><p>${esc(m.texte)}<br><small>ressenti ${val(m.ressenti)}° · vent ${val(m.vent)} km/h</small></p></div>
    <ul class="jn-jours7">${l.map((j, i) => `<li data-cle="jn-j-${j.date}" title="${esc(j.texte)}"><span class="jn-j-nom">${esc(nom(j, i))}</span>${ic(j.icone || "cloud")}
      <span class="jn-j-pluie">${j.pluie ? `${ic("droplets")}${j.pluie} %` : ""}</span><small>${val(j.min)}°</small>
      <span class="jn-barre">${fini(j.min) && fini(j.max) ? `<i style="left:${(((j.min - lo) / e) * 100).toFixed(1)}%;right:${(((hi - j.max) / e) * 100).toFixed(1)}%"></i>` : ""}</span><b>${val(j.max)}°</b></li>`).join("")}</ul>
    <p class="note-fine">${ic("clock")}Relevé ${esc(ilYA(m.maj, S.etat.heure))}, chez Open-Meteo.</p>`);
}
/** La lune, dessinée d'après son angle : le bord éclairé est une demi-ellipse. Que des nombres. */
function dessinLune(angle) {
  const a = ((angle % 360) + 360) % 360, r = 44, k = Math.cos((a * Math.PI) / 180), rx = (Math.abs(k) * r).toFixed(1), droite = a < 180;
  const bord = droite ? (k > 0 ? 0 : 1) : (k > 0 ? 1 : 0);
  return `<svg class="jn-lune" viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="${r}"/><path d="M50 ${50 - r}A${r} ${r} 0 0 ${droite ? 1 : 0} 50 ${50 + r}A${rx} ${r} 0 0 ${bord} 50 ${50 - r}z"/></svg>`;
}
function carteSoleil(c) {
  const s = c.soleil, l = c.lune || {}, t = S.etat?.heure || 0;
  const jourDe = (x) => (fini(x) ? new Date(x * 1000).toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "long" }) : "–");
  const part = s && fini(s.lever) && s.coucher > s.lever ? Math.min(1, Math.max(0, (t - s.lever) / (s.coucher - s.lever))) : 0;
  const x = 100 - 84 * Math.cos(Math.PI * part), y = 92 - 76 * Math.sin(Math.PI * part), leve = s && t >= s.lever && t <= s.coucher;
  const d = s ? Math.round(s.duree_s / 60) : 0, ec = s && fini(s.ecart_s) ? Math.round(s.ecart_s / 60) : 0;
  return bloc("soleil", "sunrise", "Soleil et lune", `${s ? `
    <svg class="jn-arc" viewBox="0 0 200 104" aria-hidden="true"><path d="M16 92A84 76 0 0 1 184 92"/><path class="sol" d="M4 92H196"/>${leve ? `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="8"/>` : ""}</svg>
    <dl class="jn-soleil"><div><dt>${ic("sunrise")}Lever</dt><dd>${heureDe(s.lever)}</dd></div><div><dt>${ic("sun")}Jour</dt><dd>${Math.floor(d / 60)} h ${String(d % 60).padStart(2, "0")}</dd></div><div><dt>${ic("sunset")}Coucher</dt><dd>${heureDe(s.coucher)}</dd></div></dl>
    <p class="jn-suite pale">${ec ? `${Math.abs(ec)} min de ${ec > 0 ? "plus" : "moins"} qu'hier` : "Autant de jour qu'hier"}</p>` : `<p class="texte">Ici, le soleil ne se lève ou ne se couche pas aujourd'hui.</p>`}
    <div class="jn-lune-rang">${dessinLune(fini(l.angle) ? l.angle : 0)}<div><b>${esc(l.nom || "–")}</b><p>${val(l.eclairee)} % éclairée</p><small>Pleine lune ${jourDe(l.pleine)}<br>Nouvelle lune ${jourDe(l.nouvelle)}</small></div></div>`);
}
function carteAlertes(c) {
  const a = c.alertes || {}, l = (k) => CHOIX[k], signe = (v) => String(v).replace("-", "−");
  const une = (k, titre, aide, plus = "") => { const r = a[k] || {}; return `<div class="jn-alerte" data-cle="jn-al-${k}">${option(titre, aide, interrupteur("jn-alerte", r.actif === true, { k }, titre))}${r.actif ? plus : ""}</div>`; };
  return bloc("alertes", "umbrella", "Alertes météo", `
    ${une("gel", "Gel la nuit prochaine", "Dite en fin d'après-midi.", segments("jn-seuil", l("gel").map((v) => [v, `${signe(v)}°`]), a.gel?.seuil, "Seuil du gel", ' data-k="gel"'))}
    ${une("pluie", "Pluie", "Dans l'heure, ou la veille au soir pour le lendemain.", `${segments("jn-quand", [["heure", "Dans l'heure"], ["demain", "Demain"]], a.pluie?.quand, "Quand")}${segments("jn-seuil", l("pluie").map((v) => [v, `${v} %`]), a.pluie?.seuil, "Probabilité de pluie", ' data-k="pluie"')}`)}
    ${une("canicule", "Forte chaleur", "Le matin pour la journée, le soir pour le lendemain.", segments("jn-seuil", l("canicule").map((v) => [v, `${v}°`]), a.canicule?.seuil, "Seuil de chaleur", ' data-k="canicule"'))}
    <p class="note-fine">${ic("signal")}Une notification par jour et par alerte au plus. Elles lisent la météo déjà relevée : pas une requête 4G de plus.</p>
    ${c.meteo && c.meteo.fuseau !== true ? `<p class="bandeau warn">${ic("clock")}<span>L'heure de ta ville n'est pas encore connue : ni gel la nuit prochaine, ni pluie dans l'heure tant que le service météo ne l'a pas donnée.</span></p>` : ""}`);
}
function carteLuminosite(c) {
  const l = c.luminosite || {};
  return bloc("lum", "sun", "Écran et soleil", l.possible !== true ? `<p class="texte">L'écran de la tour ne laisse pas régler sa luminosité : cette option n'a rien à changer.</p>` : `
    ${option("Baisser la luminosité au coucher du soleil", "Doucement, en une demi-heure ; elle remonte au lever. Si tu la règles toi-même, ton réglage tient jusqu'au lever suivant.", interrupteur("jn-lum", l.actif === true, {}, "Baisser la luminosité au coucher du soleil"))}
    ${l.actif ? segments("jn-lum-soir", CHOIX.soir.map((v) => [v, `${v} %`]), l.soir, "Luminosité du soir") : ""}
    ${l.a_la_main ? `<p class="note-fine">${ic("info")}Tu as réglé la luminosité à la main : rien ne change avant le prochain lever du soleil.</p>` : l.baissee ? `<p class="note-fine">${ic("moon")}Baissée en ce moment.</p>` : ""}`);
}
function ongletMeteo() {
  const c = ciel();
  return `<div class="jn-deux">${carte7jours()}${c ? `${carteSoleil(c)}${carteAlertes(c)}${carteLuminosite(c)}` : ""}</div>`;
}

// ------------------------------------------------------------------------------------------------ résumé du soir
function ongletSoir(vue) {
  const r = soir();
  return `<div class="jn-une">${bloc("soir", "bell", "Résumé du soir", `
    ${option("Un message par soir", "Il compte les alertes de la journée, parmi les types cochés dans Notifications. Rien à dire : rien n'est envoyé.", interrupteur("jn-soir", r.actif === true, {}, "Résumé du soir"))}
    ${r.actif ? segments("jn-soir-heure", CHOIX.heures.map((x) => [x, x.replace(":00", " h")]), r.heure, "Heure du résumé") : ""}
    ${r.canal === false ? `<p class="bandeau warn">${ic("triangle-alert")}<span>Aucune notification n'est réglée : <a href="#/reglages/notifications">choisis Discord ou ntfy</a> pour le recevoir.</span></p>` : ""}
    <div class="jn-apercu"><p class="qr-sous">Ce qu'il dirait maintenant</p>${vue.apercu === undefined ? `<p>${ic("loader-circle", "tourne")}</p>` : vue.apercu ? `<p>${esc(vue.apercu)}</p>` : `<p>Aucune alerte aujourd'hui : pas de message.</p>`}</div>
    <p class="note-fine">${ic("shield-check")}Tes alertes continuent d'arriver tout de suite, comme avant : le résumé s'ajoute, il n'en retient aucune.</p>
    <a class="lien-texte" href="#/alertes">Voir le journal des alertes</a>`)}</div>`;
}

const RENDUS = { courses: ongletCourses, pomodoro: ongletPomodoro, dates: ongletDates, meteo: ongletMeteo, soir: ongletSoir };
export default {
  donnees: {},
  apercu: undefined,
  rendu(args) {
    const o = RENDUS[args[0]] ? args[0] : "courses";
    return `${entete("Quotidien", { retour: "#/accueil" })}
      <nav class="jn-onglets" aria-label="Quotidien">${ONGLETS.map(([id, nom, icone]) => `<a href="#/quotidien/${id}" class="${id === o ? "actif" : ""}"${id === o ? ' aria-current="page"' : ""}>${ic(icone)}<span>${nom}</span></a>`).join("")}</nav>
      ${RENDUS[o](this)}`;
  },
  async charger(args) {
    if (args[0] !== "soir") return;
    const r = await lire("/api/resume-soir");
    this.apercu = typeof r.apercu === "string" ? r.apercu.slice(0, 600) : null;
  },
  sortir() { this.donnees = {}; this.apercu = undefined; },
  actions: {
    // --- courses
    async "jn-article-ok"() {
      const d = this.donnees, nom = String(d.crNom || "").trim(), quantite = String(d.crQte || "").trim();
      if (!nom) { toast("Écris le nom de l'article.", "erreur"); return; }
      const r = await envoyerCourses(d.crId ? { action: "modifier", id: d.crId, nom, quantite } : { action: "ajouter", nom, ...(quantite ? { quantite } : {}) });
      d.crNom = d.crQte = ""; d.crId = null;
      if (r?.deja) toast("Il était déjà dans la liste.");
      if (!S.clavier) requestAnimationFrame(() => { const c = document.querySelector('.jn-saisie input[data-champ="crNom"]'); if (c) { c.value = ""; c.focus(); } });
    },
    "jn-article-modifier"({ id }) { const x = courses().articles.find((y) => y.id === id); if (x) Object.assign(this.donnees, { crId: id, crNom: x.nom, crQte: x.quantite }); },
    "jn-article-annuler"() { Object.assign(this.donnees, { crId: null, crNom: "", crQte: "" }); },
    async "jn-article-retirer"({ id }) { await envoyerCourses({ action: "supprimer", id }); },
    // --- Pomodoro
    async "jn-pomo-regler"({ k, v }) { if (CHOIX[k]?.includes(Number(v))) await envoyerPomodoro({ action: "regler", [k]: Number(v) }); },
    async "jn-pomo-son"() { await envoyerPomodoro({ action: "regler", son: !pomodoro().reglages.son }); },
    // --- dates
    "jn-date-nouvelle"() {
      const j = new Date();
      Object.assign(this.donnees, { ed: { id: null, genre: "anniversaire", mois: j.getMonth() + 1, avance: 0, annonce: "visuel", notifier: false }, daNom: "", daJour: String(j.getDate()), daAnnee: "", daHeure: "09:00" });
    },
    "jn-date-modifier"({ id }) {
      const a = anniversaires().find((x) => x.id === id);
      if (a) Object.assign(this.donnees, { ed: { id, genre: a.genre, mois: a.mois, avance: a.avance, annonce: a.annonce, notifier: a.notifier }, daNom: a.nom, daJour: String(a.jour), daAnnee: a.annee ? String(a.annee) : "", daHeure: a.heure });
    },
    "jn-date-annuler"() { this.donnees.ed = null; },
    "jn-genre"({ v }) { if (this.donnees.ed && (v === "date" || v === "anniversaire")) this.donnees.ed.genre = v; },
    "jn-avance"({ v }) { if (this.donnees.ed && AVANCES.some(([x]) => x === Number(v))) this.donnees.ed.avance = Number(v); },
    "jn-date-son"() { const ed = this.donnees.ed; if (ed) ed.annonce = ed.annonce === "son" ? "visuel" : "son"; },
    "jn-date-notifier"() { const ed = this.donnees.ed; if (ed) ed.notifier = !ed.notifier; },
    async "jn-mois"() {
      const ed = this.donnees.ed;
      if (!ed) return;
      const m = await choisir({ titre: "Mois", options: MOIS.map((nom, i) => ({ valeur: i + 1, nom })), valeur: ed.mois });
      if (m) ed.mois = m;
    },
    async "jn-date-basculer"({ id }) { const a = anniversaires().find((x) => x.id === id); if (a) await quotidien({ action: "anniversaire", id, actif: !a.actif }); },
    async "jn-date-ok"() {
      const d = this.donnees, ed = d.ed;
      if (!ed) return;
      const nom = String(d.daNom || "").trim(), jour = Number(d.daJour), annee = String(d.daAnnee || "").trim();
      if (!nom) { toast(ed.genre === "date" ? "Donne un nom à cette date." : "Écris le prénom.", "erreur"); return; }
      if (!Number.isInteger(jour) || jour < 1 || jour > 31) { toast("Jour : de 1 à 31.", "erreur"); return; }
      if (annee && !/^\d{4}$/.test(annee)) { toast("Année : quatre chiffres, ou rien.", "erreur"); return; }
      if (!RE_HEURE.test(d.daHeure || "")) { toast("Indique l'heure du rappel.", "erreur"); return; }
      await quotidien({ action: "anniversaire", ...(ed.id ? { id: ed.id } : {}), genre: ed.genre, nom, jour, mois: ed.mois, annee: annee ? Number(annee) : null, avance: ed.avance, heure: d.daHeure, annonce: ed.annonce, notifier: ed.notifier });
      d.ed = null;
      toast(ed.id ? "Date enregistrée." : "Date ajoutée.", "ok");
    },
    async "jn-date-supprimer"() {
      const ed = this.donnees.ed;
      if (!ed?.id || !(await confirmer({ titre: "Supprimer cette date ?", texte: esc(String(this.donnees.daNom)), libelle: "Supprimer", danger: true }))) return;
      await quotidien({ action: "supprimer", id: ed.id });
      this.donnees.ed = null;
    },
    async "jn-ics"() {
      const f = await lire("/api/quotidien/ics");
      telecharger("ydz-rappels.ics", String(f?.texte || ""), "text/calendar;charset=utf-8");
      toast("Fichier prêt : ouvre-le avec ton calendrier.", "ok");
    },
    // --- météo
    async "jn-alerte"({ k }) { const a = ciel()?.alertes?.[k]; if (a) await envoyerCiel({ action: "alertes", [k]: { actif: !a.actif } }); },
    async "jn-seuil"({ k, v }) { if (CHOIX[k]?.includes(Number(v))) await envoyerCiel({ action: "alertes", [k]: { seuil: Number(v) } }); },
    async "jn-quand"({ v }) { await envoyerCiel({ action: "alertes", pluie: { quand: v } }); },
    async "jn-lum"() { await envoyerCiel({ action: "luminosite", actif: ciel()?.luminosite?.actif !== true }); },
    async "jn-lum-soir"({ v }) { await envoyerCiel({ action: "luminosite", soir: Number(v) }); },
    // --- soir
    async "jn-soir"() { retenir("soir", await agir("/api/resume-soir", { actif: soir().actif !== true })); },
    async "jn-soir-heure"({ v }) { retenir("soir", await agir("/api/resume-soir", { heure: v })); },
  },
};
async function quotidien(corps) {
  const r = await agir("/api/quotidien", corps);
  retenir("dates", r);
  rendre();
}

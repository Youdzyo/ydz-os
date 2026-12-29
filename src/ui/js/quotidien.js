// Vie quotidienne (1.0.63) : rappels (récurrents et datés), lever de soleil, morceau en cours sur l'écran de la tour.
//
// Contrat : ydz/quotidien.py (bloc « quotidien » de /api/etat, GET/POST /api/quotidien) et ydz/horloge.py (bloc
// « horloge » : `aube`, réveil en cours de lever de soleil). Ici :
//   - le panneau « Rappels » (dialogue) : liste, éditeur (nom, heure, icône dans une liste fermée, répétition, annonce,
//     notification téléphone) ; états vides ; marche à 390 px, sur PC et sur l'écran tactile de la tour ;
//   - les cartes de rappel : bande de l'accueil (interface complète) et pile sur l'écran de la tour (mode affichage),
//     jusqu'à ce qu'on touche « Fait ». La nuit, l'écran de la tour ne les montre pas : elles attendent le matin ;
//   - la sonnerie courte d'une carte (Web Audio, quelques notes), jouée par l'écran de la tour seulement, une fois ;
//   - le lever de soleil : un voile plein écran qui passe du noir à une lumière chaude puis claire. Deux calques dont
//     seule l'OPACITÉ est animée en CSS (composition seule, rien n'est redessiné, aucune boucle JS) ; la position dans
//     l'animation vient d'un délai négatif calculé une fois. Un appui l'arrête ;
//   - la carte du morceau en cours (écran de la tour : accueil et cadre photo) : titre, station, pause.
// Tout texte venu du démon passe par esc() et est coupé ; les valeurs envoyées viennent de listes fermées (le démon
// revérifie tout).
import { esc, ic } from "./outils.js";
import { S, btn, ouvrir, enteteDialogue, toast, rendre, interrupteur, dialogues, champ } from "./noyau.js";
import { agir, session } from "./api.js";
import { roleEcran } from "./musique.js";
import { NOMS as MORCEAUX } from "./musique-partitions.js";

const JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"];
const JOURS_LETTRE = { lun: "L", mar: "M", mer: "M", jeu: "J", ven: "V", sam: "S", dim: "D" };
const JOURS_NOM = { lun: "lundi", mar: "mardi", mer: "mercredi", jeu: "jeudi", ven: "vendredi", sam: "samedi", dim: "dimanche" };
// Liste FERMÉE (la même que le démon) : identifiant -> [libellé, icône de l'interface]
export const ICONES = {
  poubelle: ["Poubelle", "trash-2"], plante: ["Plante", "leaf"], courses: ["Courses", "shopping-basket"],
  "rendez-vous": ["Rendez-vous", "calendar"], sport: ["Sport", "activity"], autre: ["Autre", "bell"],
};
const FREQUENCES = [
  ["jour", "Chaque jour"], ["semaine", "Chaque semaine"], ["2semaines", "Une semaine sur deux"],
  ["mois", "Chaque mois"], ["date", "Une seule fois"],
];
const RE_ID = /^[0-9a-f]{8}$/;
const RE_HEURE = /^([01]\d|2[0-3]):[0-5]\d$/;
const RE_DATE = /^\d{4}-\d{2}-\d{2}$/;
const MAX = 20;

const deux = (n) => String(n).padStart(2, "0");
const texte = (v, n = 40) => (typeof v === "string" ? v.slice(0, n) : "");
const entier = (v) => Number.isSafeInteger(v);
const iconeDe = (id) => (ICONES[id] || ICONES.autre)[1];
const dateIso = (d) => `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`;
const dateLisible = (s, o = { weekday: "long", day: "numeric", month: "long" }) => (RE_DATE.test(s || "") ? new Date(`${s}T12:00:00`).toLocaleDateString("fr-FR", o) : "");

// ------------------------------------------------------------------------------------------------ état reçu
/** 1.0.69 : la carte d'un anniversaire (ou d'une date qui revient) : son icône et sa phrase, d'après les nombres du démon. */
function fete(a) {
  if (!a || !entier(a.jours)) return null;
  const n = a.jours, quand = n === 0 ? "C'est aujourd'hui" : n === 1 ? "C'est demain" : n > 1 ? `Dans ${n} jours` : n === -1 ? "C'était hier" : `C'était il y a ${-n} jours`;
  return { icone: a.genre === "date" ? "calendar" : "cake", nom: a.genre === "date" ? "Date" : "Anniversaire", phrase: `${quand}${entier(a.age) ? ` · ${a.age} an${a.age > 1 ? "s" : ""}` : ""}` };
}
/** Le bloc « quotidien » de l'état, revérifié (formes inattendues : ignorées). */
export function quotidien(e = S.etat) {
  const q = e?.quotidien;
  if (!q || typeof q !== "object") return null;
  const rappels = (Array.isArray(q.rappels) ? q.rappels : []).filter((r) => r && RE_ID.test(r.id) && RE_HEURE.test(r.heure)).slice(0, MAX)
    .map((r) => ({
      id: r.id, nom: texte(r.nom), heure: r.heure, icone: ICONES[r.icone] ? r.icone : "autre",
      frequence: FREQUENCES.some(([f]) => f === r.frequence) ? r.frequence : "jour",
      jours: JOURS.filter((j) => Array.isArray(r.jours) && r.jours.includes(j)),
      jour_mois: entier(r.jour_mois) ? r.jour_mois : null, date: RE_DATE.test(r.date || "") ? r.date : null,
      depart: RE_DATE.test(r.depart || "") ? r.depart : null, annonce: r.annonce === "son" ? "son" : "visuel",
      notifier: r.notifier === true, actif: r.actif === true, prochain: entier(r.prochain) ? r.prochain : null, passe: r.passe === true,
    }));
  const cartes = (Array.isArray(q.cartes) ? q.cartes : []).filter((c) => c && RE_ID.test(c.id) && entier(c.depuis)).slice(0, MAX)
    .map((c) => ({ id: c.id, nom: texte(c.nom), icone: ICONES[c.icone] ? c.icone : "autre", heure: RE_HEURE.test(c.heure) ? c.heure : "", depuis: c.depuis, son: c.son === true, fete: fete(c.anniversaire) }));
  return { rappels, cartes, muet: typeof q.muet === "string" ? texte(q.muet, 30) : null };
}

/** « Le mardi, une semaine sur deux · 19:30 » */
export function descriptionRappel(r) {
  const j = r.jours.map((x) => JOURS_NOM[x]);
  const liste = j.length === 7 ? "tous les jours" : j.length > 1 ? `${j.slice(0, -1).join(", ")} et ${j[j.length - 1]}` : j[0] || "";
  const quand = r.frequence === "jour" ? "Chaque jour"
    : r.frequence === "semaine" ? (j.length === 1 ? `Chaque ${liste}` : `Chaque semaine : ${liste}`)
    : r.frequence === "2semaines" ? `${j.length === 1 ? `Le ${liste}` : `Les ${liste}`}, une semaine sur deux`
    : r.frequence === "mois" ? `Le ${r.jour_mois === 1 ? "1er" : r.jour_mois} de chaque mois`
    : dateLisible(r.date, { weekday: "short", day: "numeric", month: "short" }) || "Une seule fois";
  return `${quand} · ${r.heure}`;
}
function quandProchain(t) {
  if (!t) return "";
  const d = new Date(t * 1000), auj = new Date();
  const demain = new Date(auj); demain.setDate(auj.getDate() + 1);
  const meme = (a, b) => a.toDateString() === b.toDateString();
  return meme(d, auj) ? "aujourd'hui" : meme(d, demain) ? "demain" : d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "short" });
}

// ------------------------------------------------------------------------------------------------ cartes
// « Fait » touché ici : la carte disparaît tout de suite (le démon confirme au prochain état).
const faites = new Set();
const cartesVisibles = (e = S.etat) => (quotidien(e)?.cartes || []).filter((c) => !faites.has(`${c.id}:${c.depuis}`));

function carte(c, grand) {
  return `<li class="rappel-carte${grand ? " grand" : ""}" data-cle="rc-${esc(c.id)}">
    <span class="rc-ic">${ic(c.fete ? c.fete.icone : iconeDe(c.icone))}</span>
    <span class="rc-txt"><b>${esc(c.nom || ICONES[c.icone][0])}</b><small>${c.fete ? `${c.fete.nom} · ${c.fete.phrase}` : esc(c.heure)}${c.fete ? "" : `${c.heure ? " · " : ""}${esc(ICONES[c.icone][0])}`}</small></span>
    <button type="button" class="btn plein rc-fait" data-action="rappel-fait" data-id="${esc(c.id)}" data-depuis="${esc(c.depuis)}" aria-label="Fait : ${esc(c.nom)}">${ic("check")}<span>Fait</span></button>
  </li>`;
}

/** Accueil (interface complète) : les cartes en attente, s'il y en a. */
export function bandeRappels(e = S.etat) {
  const l = cartesVisibles(e);
  if (!l.length) return "";
  return `<section class="bande-rappels" data-cle="bande-rappels" aria-label="Rappels">
    <ul class="rappels-cartes">${l.map((c) => carte(c, false)).join("")}</ul>
  </section>`;
}

const deNuit = (e = S.etat) => e?.affichage?.nuit?.en_cours === true;

/** Écran de la tour (mode affichage) : la pile des cartes, par-dessus la page et le cadre photo ; jamais la nuit. */
function pileEcran(e) {
  if (!S.affichage || deNuit(e)) return "";
  const l = cartesVisibles(e);
  if (!l.length) return "";
  return `<ul class="rappels-ecran${e?.horloge?.minuteurs?.length ? " avec-minuteur" : ""}" data-cle="rappels-ecran" aria-label="Rappels">
    ${l.slice(0, 3).map((c) => carte(c, true)).join("")}${l.length > 3 ? `<li class="re-plus">+ ${l.length - 3} autre${l.length > 4 ? "s" : ""}</li>` : ""}</ul>`;
}

// --- sonnerie courte (écran de la tour seulement, une fois par carte) ---------------------------------------------
const AC = typeof window !== "undefined" ? (window.AudioContext || window.webkitAudioContext) : null;
const jouees = new Set();
let ctxSon = null;
export function carillon() {
  try {
    if (!ctxSon) ctxSon = new AC({ latencyHint: "interactive" });
    if (ctxSon.state !== "running") ctxSon.resume().catch(() => {});
    const t0 = ctxSon.currentTime + 0.05;
    [784, 988, 1175].forEach((f, i) => {
      const o = ctxSon.createOscillator(), g = ctxSon.createGain();
      o.type = "sine";
      o.frequency.setValueAtTime(f, t0 + i * 0.22);
      g.gain.setValueAtTime(0.0001, t0 + i * 0.22);
      g.gain.exponentialRampToValueAtTime(0.22, t0 + i * 0.22 + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + i * 0.22 + 1.2);
      o.connect(g); g.connect(ctxSon.destination);
      o.start(t0 + i * 0.22); o.stop(t0 + i * 0.22 + 1.3);
    });
  } catch { /* sans son : la carte suffit */ }
}
function sonsCartes(e) {
  if (!AC || !roleEcran() || deNuit(e)) return;
  for (const c of quotidien(e)?.cartes || []) {
    const k = `${c.id}:${c.depuis}`;
    if (c.son && !jouees.has(k)) { jouees.add(k); carillon(); }
    if (jouees.size > 60) jouees.clear();
  }
}

// --- lever de soleil -------------------------------------------------------------------------------------------
let aubeCache = { cle: "", style: "" };
function aube(e) {
  const a = e?.horloge?.aube;
  if (!a || !RE_ID.test(a.id) || !entier(a.debut) || !entier(a.fin) || a.fin <= a.debut) return null;
  return { id: a.id, debut: a.debut, fin: a.fin, nom: texte(a.nom, 30) };
}
const tourOuDemo = () => roleEcran() || (session.demo && S.affichage);
function voileAube(e) {
  const a = aube(e);
  if (!a || !tourOuDemo()) return "";
  const cle = `${a.id}:${a.debut}`;
  if (aubeCache.cle !== cle) {
    // position dans l'animation : calculée UNE fois (un délai négatif), puis le navigateur avance seul
    const duree = a.fin - a.debut;
    const ecoule = Math.min(duree, Math.max(0, (Number(e.heure) || Date.now() / 1000) - a.debut));
    aubeCache = { cle, style: `--aube-duree:${duree}s;--aube-delai:-${ecoule.toFixed(0)}s` };
  }
  const hm = new Date(a.fin * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  return `<div class="aube" data-cle="aube-${esc(cle)}" style="${aubeCache.style}" role="button" tabindex="0" data-aube="${esc(a.id)}" aria-label="Lever de soleil avant le réveil de ${esc(hm)} : toucher pour l'arrêter">
    <p class="aube-texte">${ic("sunrise")}<span>Réveil à ${esc(hm)}${a.nom ? ` · ${esc(a.nom)}` : ""}</span><small>Toucher l'écran pour éteindre la lumière</small></p>
  </div>`;
}
async function arreterAube(id) {
  if (S.etat?.horloge) S.etat.horloge = { ...S.etat.horloge, aube: null };
  rendre();
  if (session.demo) return;
  try { await agir("/api/horloge", { action: "aube_arreter", id }); } catch (e) {
    if (e?.code !== "pas_d_aube" && e?.code !== "autre_aube") toast(e?.message || "La tour n'a pas pris l'appui.", "erreur");
  }
}
// Un appui n'importe où sur le voile l'arrête, même pendant la veille de l'écran (où les clics sont avalés).
if (typeof document !== "undefined") {
  document.addEventListener("pointerdown", (ev) => {
    const el = ev.target?.closest?.(".aube");
    if (!el || ev.isTrusted === false) return;
    ev.preventDefault();
    arreterAube(el.dataset.aube);
  }, true);
  document.addEventListener("keydown", (ev) => {
    const el = document.activeElement?.closest?.(".aube");
    if (el && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); arreterAube(el.dataset.aube); }
  });
}

// --- morceau en cours (écran de la tour) -------------------------------------------------------------------------
function morceau(e) {
  const m = e?.musique;
  if (!S.affichage || deNuit(e) || !m || m.joue !== true || !Number.isInteger(m.numero) || m.numero < 0 || m.numero >= MORCEAUX.length) return "";
  return texte(MORCEAUX[m.numero], 60);                // texte traité comme hostile : coupé, puis échappé
}
const pauseMorceau = () => `<button type="button" class="btn rond me-pause" data-action="musique-lecture" aria-label="Mettre la musique en pause">${ic("pause")}</button>`;
/** 1.0.75 : sur l'accueil de l'écran, le morceau vit dans la barre du bas (la bulle flottante recouvrait des tuiles ; accueil.css la retire alors). */
export function puceMorceau(e) {
  const titre = morceau(e);
  return titre ? `<span class="sig-morceau" data-cle="sig-morceau" aria-label="Morceau en cours"><b>${esc(titre)}</b>${pauseMorceau()}</span>` : "";
}
function carteMorceau(e) {
  const titre = morceau(e);
  if (!titre) return "";
  const avecMode = e?.mode?.actif && e.mode.actif !== "normal";
  return `<div class="morceau-ecran${avecMode ? " avec-mode" : ""}" data-cle="morceau-ecran" aria-label="Morceau en cours">
    <span class="me-disque">${ic("music")}</span>
    <span class="me-txt"><b>${esc(titre)}</b><small>Station Chill · composée par la tour</small></span>
    ${pauseMorceau()}
  </div>`;
}

/** Par-dessus tout (rendu par la coque) : lever de soleil, cartes de rappel et morceau en cours sur l'écran de la tour. */
export function voileQuotidien() {
  const e = S.etat;
  if (!e) return "";
  sonsCartes(e);
  const a = voileAube(e);
  return a || `${pileEcran(e)}${carteMorceau(e)}`;
}

// ------------------------------------------------------------------------------------------------ actions
async function envoyer(corps) {
  const r = await agir("/api/quotidien", corps);
  if (S.etat && r) S.etat.quotidien = r;
  rendre();
  return r;
}

export const actionsQuotidien = {
  "rappels-ouvrir"() { ouvrirRappels(); },
  async "rappel-fait"({ id, depuis }) {
    if (!RE_ID.test(id || "")) return;
    const k = `${id}:${depuis}`;
    faites.add(k);
    rendre();
    try { await envoyer({ action: "fait", id }); } catch (e) {
      if (e?.code !== "inconnu_id") { faites.delete(k); throw e; }
    }
  },
};

// ------------------------------------------------------------------------------------------------ panneau
function ligne(r) {
  const etat = r.frequence === "date" && r.passe ? "passé" : r.actif && r.prochain ? quandProchain(r.prochain) : r.actif ? "" : "en pause";
  return `<li class="qr-ligne${r.actif && !r.passe ? "" : " eteint"}" data-cle="qr-${r.id}">
    <button type="button" class="qr-corps" data-action="qr-modifier" data-id="${r.id}" aria-label="Modifier le rappel ${esc(r.nom)}">
      <span class="rc-ic">${ic(iconeDe(r.icone))}</span>
      <span class="qr-txt"><b>${esc(r.nom)}</b><small>${esc(descriptionRappel(r))}${etat ? ` · ${esc(etat)}` : ""}</small></span>
      ${r.annonce === "son" || r.notifier ? `<span class="qr-marques">${r.annonce === "son" ? ic("bell-ring") : ""}${r.notifier ? ic("smartphone") : ""}</span>` : ""}
    </button>
    ${interrupteur("qr-basculer", r.actif, { id: r.id }, `Rappel ${r.nom}`)}
  </li>`;
}

function editeur(d) {
  const ed = d.ed;
  const f = ed.frequence;
  return `<div class="qr-editeur carte" data-cle="qr-editeur">
    ${champ("ed_nom", d.ed_nom, { placeholder: "Nom : Poubelle jaune, Arroser les plantes…", max: 40, label: "Nom du rappel" })}
    <div class="qr-icones" role="radiogroup" aria-label="Icône">${Object.entries(ICONES).map(([id, [nom, icone]]) => `<button type="button" class="${ed.icone === id ? "actif" : ""}" role="radio" aria-checked="${ed.icone === id}" data-action="qr-icone" data-v="${id}">${ic(icone)}<span>${nom}</span></button>`).join("")}</div>
    <div class="qr-rangee">
      <label class="qr-heure"><span>Heure</span><input class="champ" type="time" value="${esc(d.ed_heure)}" data-champ="ed_heure" aria-label="Heure du rappel"></label>
      ${f === "date" ? `<label class="qr-heure"><span>Date</span><input class="champ" type="date" value="${esc(d.ed_date)}" min="${esc(dateIso(new Date()))}" data-champ="ed_date" aria-label="Date du rendez-vous"></label>` : ""}
      ${f === "mois" ? `<label class="qr-heure"><span>Jour du mois</span><input class="champ" type="number" min="1" max="31" step="1" inputmode="numeric" value="${esc(d.ed_jour)}" data-champ="ed_jour" aria-label="Jour du mois"></label>` : ""}
    </div>
    <h4 class="qr-sous">Répéter</h4>
    <div class="segments qr-freq" role="radiogroup" aria-label="Répétition">${FREQUENCES.map(([v, nom]) => `<button type="button" class="${f === v ? "actif" : ""}" role="radio" aria-checked="${f === v}" data-action="qr-freq" data-v="${v}">${nom}</button>`).join("")}</div>
    ${f === "semaine" || f === "2semaines" ? `<div class="hz-jours" role="group" aria-label="Jours">${JOURS.map((j) => `<button type="button" class="${ed.jours.includes(j) ? "actif" : ""}" data-action="qr-jour" data-j="${j}" aria-pressed="${ed.jours.includes(j)}" aria-label="${JOURS_NOM[j]}">${JOURS_LETTRE[j]}</button>`).join("")}</div>` : ""}
    ${f === "2semaines" ? `<label class="qr-heure large"><span>Une semaine « oui » : celle du</span><input class="champ" type="date" value="${esc(d.ed_depart)}" data-champ="ed_depart" aria-label="Une semaine où le rappel tombe"></label>` : ""}
    ${f === "mois" ? `<p class="note-fine">${ic("info")}Un mois plus court (le 31 en avril, le 30 en février…) : le rappel tombe son dernier jour.</p>` : ""}
    ${f === "date" ? `<p class="note-fine">${ic("calendar")}Un rendez-vous s'affiche aussi dans « Aujourd'hui » et dans le rapport du matin, le jour même.</p>` : ""}
    <h4 class="qr-sous">Annonce</h4>
    <div class="segments qr-annonce" role="radiogroup" aria-label="Annonce">
      <button type="button" class="${ed.annonce === "visuel" ? "actif" : ""}" role="radio" aria-checked="${ed.annonce === "visuel"}" data-action="qr-annonce" data-v="visuel">${ic("bell-off")}Carte seule</button>
      <button type="button" class="${ed.annonce === "son" ? "actif" : ""}" role="radio" aria-checked="${ed.annonce === "son"}" data-action="qr-annonce" data-v="son">${ic("bell-ring")}Carte et sonnerie courte</button>
    </div>
    <div class="hz-notifier qr-notifier">
      <span><b>Notification téléphone</b><small>Discord ou ntfy, comme les autres alertes. Elle part même en mode Vacances.</small></span>
      ${interrupteur("qr-notifier", ed.notifier, {}, "Notification téléphone")}
    </div>
    <div class="hz-editeur-pied">
      ${ed.id ? btn("qr-supprimer", "Supprimer", { icone: "trash-2", classe: "discret danger-texte", d: { id: ed.id } }) : ""}
      <span class="hz-vide"></span>
      ${btn("qr-annuler", "Annuler", { classe: "discret" })}
      ${btn("qr-enregistrer", ed.id ? "Enregistrer" : "Ajouter", { icone: "check", classe: "plein" })}
    </div>
  </div>`;
}

function vide() {
  return `<div class="qr-vide" data-cle="qr-vide">
    <span class="rc-ic">${ic("list-todo")}</span>
    <p><b>Aucun rappel pour l'instant.</b><br>Les poubelles un mardi sur deux, l'arrosage des plantes, un rendez-vous : la tour affiche une carte à l'heure dite, jusqu'à ce que tu touches « Fait ».</p>
  </div>`;
}

export function ouvrirRappels() {
  if (dialogues.some((d) => d.rappels)) return;
  ouvrir({
    rappels: true,
    classe: "large haut dlg-rappels",
    donnees: { ed: null, ed_nom: "", ed_heure: "", ed_date: "", ed_jour: "", ed_depart: "" },
    rendu(d) {
      const q = quotidien() || { rappels: [], cartes: [], muet: null };
      const recurrents = q.rappels.filter((r) => r.frequence !== "date");
      const dates = q.rappels.filter((r) => r.frequence === "date").sort((a, b) => (a.date + a.heure).localeCompare(b.date + b.heure));
      const plein = q.rappels.length >= MAX;
      return `${enteteDialogue("Rappels", { icone: "list-todo", sous: "Une carte sur l'écran de la tour à l'heure dite, jusqu'à « Fait »." })}
      <div class="dlg-corps qr">
        ${q.muet && q.rappels.length ? `<p class="note-fine" data-cle="qr-muet">${ic("bell-off")}Sonneries muettes pour l'instant (${esc(q.muet)}) : les cartes s'affichent quand même${q.muet === "nuit" ? " — la nuit, elles attendent le matin" : ""}.</p>` : ""}
        ${d.donnees.ed ? editeur(d.donnees) : ""}
        ${!q.rappels.length && !d.donnees.ed ? vide() : ""}
        ${recurrents.length ? `<h3 class="intertitre">${ic("rotate-cw")}Récurrents</h3><ul class="qr-liste">${recurrents.map(ligne).join("")}</ul>` : ""}
        ${dates.length ? `<h3 class="intertitre">${ic("calendar")}Rendez-vous</h3><ul class="qr-liste">${dates.map(ligne).join("")}</ul>` : ""}
        ${d.donnees.ed ? "" : plein ? `<p class="note-fine">${ic("info")}Vingt rappels au plus : supprime-en un pour en ajouter un autre.</p>`
          : `<div class="actions">${btn("qr-nouveau", "Ajouter un rappel", { icone: "plus", classe: "plein" })}${btn("qr-nouveau-date", "Ajouter un rendez-vous", { icone: "calendar" })}</div>`}
      </div>`;
    },
    actions: {
      "qr-nouveau"() { this.donnees.ed = nouvelEditeur(this.donnees, "semaine"); },
      "qr-nouveau-date"() { this.donnees.ed = nouvelEditeur(this.donnees, "date"); },
      "qr-modifier"({ id }) {
        const r = quotidien()?.rappels.find((x) => x.id === id);
        if (!r) return;
        const dd = this.donnees;
        dd.ed = { id: r.id, icone: r.icone, frequence: r.frequence, jours: [...r.jours], annonce: r.annonce, notifier: r.notifier };
        dd.ed_nom = r.nom; dd.ed_heure = r.heure; dd.ed_date = r.date || dateIso(new Date());
        dd.ed_jour = String(r.jour_mois || new Date().getDate()); dd.ed_depart = r.depart || dateIso(new Date());
      },
      "qr-annuler"() { this.donnees.ed = null; },
      "qr-icone"({ v }) { if (this.donnees.ed && ICONES[v]) this.donnees.ed.icone = v; },
      "qr-freq"({ v }) {
        const ed = this.donnees.ed;
        if (!ed || !FREQUENCES.some(([f]) => f === v)) return;
        ed.frequence = v;
        if ((v === "semaine" || v === "2semaines") && !ed.jours.length) ed.jours = [JOURS[(new Date().getDay() + 6) % 7]];
      },
      "qr-jour"({ j }) {
        const ed = this.donnees.ed;
        if (!ed || !JOURS.includes(j)) return;
        ed.jours = ed.jours.includes(j) ? ed.jours.filter((x) => x !== j) : JOURS.filter((x) => x === j || ed.jours.includes(x));
      },
      "qr-annonce"({ v }) { if (this.donnees.ed && (v === "son" || v === "visuel")) this.donnees.ed.annonce = v; },
      "qr-notifier"() { if (this.donnees.ed) this.donnees.ed.notifier = !this.donnees.ed.notifier; },
      async "qr-basculer"({ id }) {
        const r = quotidien()?.rappels.find((x) => x.id === id);
        if (r) await envoyer({ action: "regler", id, actif: !r.actif });
      },
      async "qr-enregistrer"() {
        const dd = this.donnees, ed = dd.ed;
        if (!ed) return;
        const nom = String(dd.ed_nom || "").trim();
        if (!nom) { toast("Donne un nom au rappel.", "erreur"); return; }
        if (!RE_HEURE.test(dd.ed_heure || "")) { toast("Indique l'heure (de la forme 07:30).", "erreur"); return; }
        const corps = { action: "regler", nom, heure: dd.ed_heure, icone: ed.icone, frequence: ed.frequence, annonce: ed.annonce, notifier: ed.notifier };
        if (ed.frequence === "semaine" || ed.frequence === "2semaines") {
          if (!ed.jours.length) { toast("Choisis au moins un jour.", "erreur"); return; }
          corps.jours = ed.jours;
        }
        if (ed.frequence === "2semaines" && RE_DATE.test(dd.ed_depart || "")) corps.depart = dd.ed_depart;
        if (ed.frequence === "mois") {
          const n = Number(dd.ed_jour);
          if (!(Number.isInteger(n) && n >= 1 && n <= 31)) { toast("Jour du mois : de 1 à 31.", "erreur"); return; }
          corps.jour_mois = n;
        }
        if (ed.frequence === "date") {
          if (!RE_DATE.test(dd.ed_date || "")) { toast("Indique la date du rendez-vous.", "erreur"); return; }
          corps.date = dd.ed_date;
        }
        if (ed.id) corps.id = ed.id; else corps.actif = true;
        await envoyer(corps);
        dd.ed = null;
        toast(ed.id ? "Rappel enregistré." : `Rappel ajouté : ${nom}.`, "ok");
      },
      async "qr-supprimer"({ id }) {
        await envoyer({ action: "supprimer", id });
        this.donnees.ed = null;
      },
    },
  });
}

function nouvelEditeur(dd, frequence) {
  const t = new Date(Date.now() + 3600 * 1000);
  dd.ed_nom = ""; dd.ed_heure = `${deux(t.getHours())}:00`; dd.ed_date = dateIso(new Date());
  dd.ed_jour = String(new Date().getDate()); dd.ed_depart = dateIso(new Date());
  return { id: null, icone: frequence === "date" ? "rendez-vous" : "poubelle", frequence, jours: frequence === "date" ? [] : [JOURS[(new Date().getDay() + 6) % 7]], annonce: "visuel", notifier: false };
}

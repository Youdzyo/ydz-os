// Minuteur et réveil (1.0.57) : le téléphone (ou l'écran tactile) règle, l'écran de la tour sonne.
//
// Le démon (ydz/horloge.py) garde les minuteurs, les réveils et dit QUAND ça sonne (bloc « horloge » de /api/etat,
// POST /api/horloge). Ici :
//   - la sonnerie s'affiche en grand PAR-DESSUS TOUT (calques, veille, mode nuit) sur toute page ouverte : nom, heure,
//     « Arrêter » et, pour un réveil, « Répéter dans 9 min » ;
//   - le son est SYNTHÉTISÉ (Web Audio, aucun fichier) : doux d'abord, plus présent ensuite. Il sort de l'écran de la
//     tour (le kiosque a le droit de jouer sans geste) ; sur un téléphone ou un PC, seulement si la page est ouverte
//     ET qu'un geste y a déjà eu lieu (règle des navigateurs : jamais de son imposé) ;
//   - le panneau « Minuteur et réveil » (dialogue) : durées rapides, durée libre, nom facultatif ; réveils avec
//     interrupteur, heure et jours ;
//   - la pastille d'un minuteur en cours (écran de la tour, accueil), dont seul le texte avance chaque seconde ;
//   - 1.0.63 : option « lever de soleil » d'un réveil (10, 20 ou 30 min de lumière avant la sonnerie ; le voile est
//     dans quotidien.js) et puce « Rappels » de l'accueil.
// Tout texte venu du démon (noms) passe par esc().
import { esc, ic } from "./outils.js";
import { S, btn, ouvrir, enteteDialogue, toast, rendre, interrupteur, dialogues, champ } from "./noyau.js";
import { agir, session } from "./api.js";
import { roleEcran } from "./musique.js";

const JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"];
const JOURS_LETTRE = { lun: "L", mar: "M", mer: "M", jeu: "J", ven: "V", sam: "S", dim: "D" };
const JOURS_NOM = { lun: "lundi", mar: "mardi", mer: "mercredi", jeu: "jeudi", ven: "vendredi", sam: "samedi", dim: "dimanche" };
const RAPIDES = [1, 3, 5, 10, 15, 30];
const AUBES = [[0, "Sans"], [10, "10 min"], [20, "20 min"], [30, "30 min"]];     // 1.0.63 : lever de soleil
const RE_ID = /^[0-9a-f]{8}$/;
const RE_HEURE = /^([01]\d|2[0-3]):[0-5]\d$/;

// ------------------------------------------------------------------------------------------------ état reçu
const entier = (v) => Number.isSafeInteger(v);
const texte = (v) => (typeof v === "string" ? v.slice(0, 60) : "");
/** Le bloc « horloge » de l'état, revérifié (formes inattendues : ignorées). */
export function horloge(e = S.etat) {
  const h = e?.horloge;
  if (!h || typeof h !== "object") return null;
  const mins = (Array.isArray(h.minuteurs) ? h.minuteurs : []).filter((m) => m && RE_ID.test(m.id) && entier(m.fin) && entier(m.duree_s)).slice(0, 3)
    .map((m) => ({ id: m.id, nom: texte(m.nom), fin: m.fin, duree_s: m.duree_s }));
  const revs = (Array.isArray(h.reveils) ? h.reveils : []).filter((r) => r && RE_ID.test(r.id) && RE_HEURE.test(r.heure) && Array.isArray(r.jours)).slice(0, 5)
    .map((r) => ({ id: r.id, heure: r.heure, jours: JOURS.filter((j) => r.jours.includes(j)), nom: texte(r.nom), actif: r.actif === true, prochain: entier(r.prochain) ? r.prochain : null, aube: [10, 20, 30].includes(r.aube) ? r.aube : 0 }));
  const s = h.sonnerie;
  const sonnerie = s && RE_ID.test(s.id) && (s.type === "minuteur" || s.type === "reveil") && entier(s.depuis)
    ? { id: s.id, type: s.type, nom: texte(s.nom), depuis: s.depuis } : null;
  const rep = h.repetition && entier(h.repetition.fin) ? { nom: texte(h.repetition.nom), fin: h.repetition.fin } : null;
  return { minuteurs: mins, reveils: revs, sonnerie, repetition: rep, notifier: h.notifier === true };
}

// Heure de la tour : l'écart avec l'horloge de cet appareil est mesuré à chaque état reçu (`heure`), et n'est changé
// que s'il bouge de plus de 2 s (sinon le décompte sautillerait d'une seconde d'un état à l'autre).
// 1.0.73 : une heure déjà vue ne se mesure pas deux fois : la page remplace parfois l'état par une copie, où l'heure a quelques secondes.
let decalage = 0, heureVue = null;
function suivreHeure() {
  if (S.etat && S.etat.heure !== heureVue) {
    heureVue = S.etat.heure;
    if (entier(S.etat.heure)) {
      const d = S.etat.heure - Date.now() / 1000;
      if (Math.abs(d - decalage) > 2) decalage = d;
    }
  }
}
export const maintenantTour = () => Date.now() / 1000 + decalage;
export const reste = (m) => Math.max(0, Math.ceil(m.fin - maintenantTour()));
const deux = (n) => String(n).padStart(2, "0");
/** 754 -> « 12:34 » ; 3725 -> « 1:02:05 ». */
export function decompte(s) {
  s = Math.max(0, Math.floor(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return h ? `${h}:${deux(m)}:${deux(x)}` : `${deux(m)}:${deux(x)}`;
}
const dureeTexte = (s) => (s % 3600 === 0 ? `${s / 3600} h` : s >= 3600 ? `${Math.floor(s / 3600)} h ${deux(Math.floor((s % 3600) / 60))}` : s % 60 === 0 ? `${s / 60} min` : s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${deux(s % 60)}`);
const hm = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
export function joursTexte(j) {
  if (!j.length) return "Une seule fois";
  if (j.length === 7) return "Tous les jours";
  if (j.length === 5 && !j.includes("sam") && !j.includes("dim")) return "En semaine";
  if (j.length === 2 && j.includes("sam") && j.includes("dim")) return "Le week-end";
  return j.length === 1 ? `Le ${JOURS_NOM[j[0]]}` : j.join(", ");
}
function quandProchain(t) {
  if (!t) return "";
  const d = new Date(t * 1000), auj = new Date(maintenantTour() * 1000);
  const demain = new Date(auj); demain.setDate(auj.getDate() + 1);
  const meme = (a, b) => a.toDateString() === b.toDateString();
  const s = Math.max(0, t - maintenantTour());
  const dans = s < 3600 ? `dans ${Math.max(1, Math.round(s / 60))} min` : s < 86400 ? `dans ${Math.floor(s / 3600)} h ${deux(Math.floor((s % 3600) / 60))}` : "";
  const jourTxt = meme(d, auj) ? "aujourd'hui" : meme(d, demain) ? "demain" : d.toLocaleDateString("fr-FR", { weekday: "long" });
  return `${jourTxt}${dans ? ` · ${dans}` : ""}`;
}

// Décompte en direct : seuls les nœuds de texte [data-fin] changent, chaque seconde (jamais un rendu complet).
function tic() {
  suivreHeure();
  for (const el of document.querySelectorAll("[data-decompte]")) {
    const fin = Number(el.dataset.decompte);
    if (!Number.isFinite(fin)) continue;
    const t = decompte(Math.max(0, Math.ceil(fin - maintenantTour())));
    if (el.textContent !== t) el.textContent = t;
  }
  for (const el of document.querySelectorAll("[data-avance]")) {
    const [fin, duree] = el.dataset.avance.split(":").map(Number);
    if (!(duree > 0)) continue;
    const p = Math.min(100, Math.max(0, 100 - ((fin - maintenantTour()) / duree) * 100));
    el.style.setProperty("--p", `${p.toFixed(1)}%`);
  }
  majSon();
}
const enCadre = (() => { try { return typeof window !== "undefined" && window.self !== window.top; } catch { return true; } })();
if (typeof window !== "undefined") setInterval(tic, 1000);

// ------------------------------------------------------------------------------------------------ pastilles
/** Pastille de l'écran de la tour : le minuteur qui finit le plus tôt (+ n), gros chiffres. */
export function pastilleMinuteur(e = S.etat) {
  const h = horloge(e);
  if (!h?.minuteurs.length) return "";
  const l = h.minuteurs.slice().sort((a, b) => a.fin - b.fin);
  const m = l[0];
  return `<div class="minuteur-pastille" data-cle="minuteur-pastille" role="timer" aria-label="Minuteur en cours">
    <span class="mp-anneau" data-avance="${m.fin}:${m.duree_s}" style="--p:${(100 - (reste(m) / m.duree_s) * 100).toFixed(1)}%">${ic("timer")}</span>
    <b data-decompte="${m.fin}">${decompte(reste(m))}</b>
    ${m.nom ? `<span class="mp-nom">${esc(m.nom)}</span>` : ""}${l.length > 1 ? `<em>+${l.length - 1}</em>` : ""}
  </div>`;
}

/** Accueil (interface complète) : les raccourcis et les minuteurs en cours. */
export function bandeHorloge(e = S.etat) {
  const h = horloge(e);
  const mins = h ? h.minuteurs.slice().sort((a, b) => a.fin - b.fin) : [];
  const rev = h ? h.reveils.filter((r) => r.actif && r.prochain).sort((a, b) => a.prochain - b.prochain)[0] : null;
  return `<section class="bande-horloge" data-cle="bande-horloge">
    <button type="button" class="puce-horloge" data-action="horloge-ouvrir">${ic("timer")}<span>Minuteur<span class="large-seul"> et réveil</span></span></button>
    <button type="button" class="puce-horloge" data-action="rappels-ouvrir" data-cle="bh-rappels">${ic("list-todo")}<span>Rappels</span></button>
    <a class="puce-horloge" href="#/ecran" data-cle="bh-ecran">${ic("tv")}<span>Écran<span class="large-seul"> de la tour</span></span></a>
    <button type="button" class="puce-horloge" data-action="matin-ouvrir">${ic("sunrise")}<span><span class="large-seul">Rapport du matin</span><span class="etroit-seul">Matin</span></span></button>
    <a class="puce-horloge" href="#/rapport" data-cle="bh-rapport">${ic("chart-column")}<span><span class="large-seul">Rapport du mois</span><span class="etroit-seul">Mois</span></span></a>
    <a class="puce-horloge" href="#/sante" data-cle="bh-sante">${ic("heart-pulse")}<span>Santé</span></a>
    <a class="puce-horloge" href="#/sante/agenda" data-cle="bh-agenda-tour">${ic("calendar")}<span>Agenda<span class="large-seul"> de la tour</span></span></a>
    ${mins.map((m) => `<button type="button" class="puce-horloge en-cours" data-action="horloge-ouvrir" data-cle="bh-${m.id}" aria-label="Minuteur ${esc(m.nom)}">
      <span class="mp-anneau" data-avance="${m.fin}:${m.duree_s}" style="--p:${(100 - (reste(m) / m.duree_s) * 100).toFixed(1)}%">${ic("timer")}</span>
      <b data-decompte="${m.fin}">${decompte(reste(m))}</b>${m.nom ? `<span>${esc(m.nom)}</span>` : ""}</button>`).join("")}
    ${rev ? `<span class="puce-horloge info" data-cle="bh-rev">${ic("bell-ring")}<span>Réveil ${esc(rev.heure)}${rev.nom ? ` · ${esc(rev.nom)}` : ""}</span></span>` : ""}
  </section>`;
}

// ------------------------------------------------------------------------------------------------ sonnerie
// Arrêt demandé depuis cet appareil : la sonnerie disparaît tout de suite (le démon confirme au prochain état).
let tue = null;           // id de la sonnerie qu'on vient d'arrêter ici
export function sonnerieEnCours(e = S.etat) {
  const s = horloge(e)?.sonnerie;
  if (!s) { tue = null; return null; }
  return s.id === tue ? null : s;
}

/** Le grand écran de sonnerie, par-dessus tout. */
export function voileSonnerie() {
  const s = sonnerieEnCours();
  if (!s) return "";
  const reveil = s.type === "reveil";
  const r = reveil ? horloge()?.reveils.find((x) => x.id === s.id) : null;
  const titre = s.nom || (reveil ? "C'est l'heure" : "Le temps est écoulé");
  return `<div class="sonnerie ${reveil ? "reveil" : "minuteur"}" data-cle="sonnerie-${esc(s.id)}" role="alertdialog" aria-modal="true" aria-labelledby="sonnerie-titre" aria-describedby="sonnerie-quoi">
    <div class="sonnerie-corps">
      <span class="sonnerie-icone" aria-hidden="true">${ic(reveil ? "bell-ring" : "timer")}</span>
      <p class="sonnerie-quoi" id="sonnerie-quoi">${reveil ? `Réveil${r ? ` de ${esc(r.heure)}` : ""}` : "Minuteur terminé"}</p>
      <h1 class="sonnerie-nom" id="sonnerie-titre">${esc(titre)}</h1>
      <time class="sonnerie-heure">${hm(maintenantTour())}</time>
      <div class="sonnerie-actions">
        ${reveil ? `<button type="button" class="btn grand sonnerie-repeter" data-action="sonnerie-repeter" data-id="${esc(s.id)}">${ic("timer-reset")}<span>Répéter dans 9 min</span></button>` : ""}
        <button type="button" class="btn plein grand sonnerie-arreter" data-action="sonnerie-arreter" data-id="${esc(s.id)}">${ic("bell-off")}<span>Arrêter</span></button>
      </div>
    </div>
  </div>`;
}

// --- le son ---------------------------------------------------------------------------------------------------
// Une petite cloche (fondamentale + partiel inharmonique, attaque brève, longue chute) en arpège montant. Le volume
// général part bas et monte en 45 s ; ensuite les arpèges se rapprochent. Programmation à l'avance (le son ne dépend
// pas de la régularité des minuteries), arrêt net en 150 ms.
const AC = typeof window !== "undefined" ? (window.AudioContext || window.webkitAudioContext) : null;
const SON = { ctx: null, maitre: null, prochain: 0, debut: 0, id: null, minuterie: null, notes: 0 };
const ARPEGE = [659.25, 830.61, 987.77, 1318.51];     // mi, sol#, si, mi : un accord clair, jamais agressif
const MONTEE_S = 45;

function cloche(t, f, fort) {
  const c = SON.ctx;
  for (const [mult, part] of [[1, 1], [2.76, 0.32], [5.4, 0.1]]) {
    const o = c.createOscillator(), g = c.createGain();
    o.type = "sine";
    o.frequency.setValueAtTime(f * mult, t);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(Math.max(0.0002, 0.32 * part * fort), t + 0.008);
    g.gain.exponentialRampToValueAtTime(0.0001, t + (mult === 1 ? 1.6 : 0.7));
    o.connect(g); g.connect(SON.maitre);
    o.start(t); o.stop(t + 1.7);
    SON.notes++;
  }
}
function programmer() {
  const c = SON.ctx;
  if (!c || c.state !== "running") return;
  while (SON.prochain < c.currentTime + 0.8) {
    const ecoule = SON.prochain - SON.debut;
    const fort = Math.min(1, 0.35 + ecoule / MONTEE_S);
    ARPEGE.forEach((f, i) => cloche(SON.prochain + i * 0.16, f, fort * (i === 3 ? 1 : 0.8)));
    SON.prochain += ecoule < MONTEE_S ? 2.6 : 1.7;
  }
}
function contexte() {
  if (!SON.ctx) {
    try { SON.ctx = new AC({ latencyHint: "interactive" }); } catch { SON.ctx = null; return null; }
    SON.maitre = SON.ctx.createGain();
    SON.maitre.gain.value = 0;
    SON.maitre.connect(SON.ctx.destination);
  }
  return SON.ctx;
}
function demarrerSon(id) {
  const c = contexte();
  if (!c) return;
  if (c.state !== "running") c.resume().catch(() => {});
  SON.id = id;
  SON.debut = SON.prochain = c.currentTime + 0.05;
  const g = SON.maitre.gain;
  g.cancelScheduledValues(c.currentTime);
  g.setValueAtTime(0.0001, c.currentTime);
  g.exponentialRampToValueAtTime(0.25, c.currentTime + 3);
  g.linearRampToValueAtTime(0.9, c.currentTime + MONTEE_S);
  programmer();
  clearInterval(SON.minuterie);
  SON.minuterie = setInterval(programmer, 200);
}
function arreterSon() {
  if (SON.id === null) return;
  SON.id = null;
  clearInterval(SON.minuterie); SON.minuterie = null;
  const c = SON.ctx;
  if (!c) return;
  const g = SON.maitre.gain;
  g.cancelScheduledValues(c.currentTime);
  g.setValueAtTime(g.value || 0.0001, c.currentTime);
  g.linearRampToValueAtTime(0, c.currentTime + 0.15);
  setTimeout(() => { if (SON.id === null && c.state === "running") c.suspend().catch(() => {}); }, 400);
}
/** Ce navigateur peut-il sonner ? L'écran de la tour : oui. Ailleurs : page visible ET un geste déjà fait ici. */
function peutSonner() {
  if (!AC || enCadre) return false;
  if (roleEcran()) return true;
  if (typeof document !== "undefined" && document.hidden) return false;
  return geste;
}
function majSon() {
  const s = sonnerieEnCours();
  if (s && peutSonner()) { if (SON.id !== s.id) demarrerSon(s.id); else if (SON.ctx?.state === "suspended") SON.ctx.resume().catch(() => {}); }
  else if (!s || !peutSonner()) arreterSon();
}
// Premier geste (téléphone, Safari) : le contexte audio de la sonnerie est créé PENDANT le geste s'il y a quelque chose
// qui pourra sonner (un minuteur ou un réveil actif) ; il reste suspendu, sans un bruit, jusqu'à la sonnerie.
// (Un vrai geste VU sur cette page : navigator.userActivation peut se dire « actif » dès l'ouverture dans certains
// navigateurs, on ne s'y fie pas.)
let geste = false;
function surGeste(ev) {
  if (ev && ev.isTrusted === false) return;
  geste = true;
  if (SON.ctx || !AC || enCadre || roleEcran()) return;
  const h = horloge();
  if (!h || !(h.minuteurs.length || h.reveils.some((r) => r.actif) || h.repetition || h.sonnerie)) return;
  const c = contexte();
  if (c && !sonnerieEnCours()) c.suspend?.().catch(() => {});
  majSon();
}
if (typeof window !== "undefined" && AC && !enCadre) {
  for (const type of ["pointerup", "keydown"]) window.addEventListener(type, surGeste, { capture: true, passive: true });
}

// ------------------------------------------------------------------------------------------------ actions
async function envoyer(corps) {
  const r = await agir("/api/horloge", corps);
  if (S.etat && r) S.etat.horloge = r;
  rendre();
  return r;
}

export const actionsHorloge = {
  "horloge-ouvrir"() { ouvrirHorloge(); },
  async "sonnerie-arreter"({ id }) {
    tue = id;
    arreterSon();
    rendre();
    try { await envoyer({ action: "arreter", id }); } catch (e) {
      if (e?.code !== "silence" && e?.code !== "autre_sonnerie") { tue = null; throw e; }
    }
  },
  async "sonnerie-repeter"({ id }) {
    tue = id;
    arreterSon();
    rendre();
    try { await envoyer({ action: "repeter", id }); toast("Le réveil sonnera de nouveau dans 9 minutes.", "ok"); } catch (e) {
      if (e?.code !== "silence" && e?.code !== "autre_sonnerie") { tue = null; throw e; }
    }
  },
};

// ------------------------------------------------------------------------------------------------ panneau
function ligneMinuteur(m) {
  return `<li class="hz-minuteur" data-cle="hm-${m.id}">
    <span class="mp-anneau grand" data-avance="${m.fin}:${m.duree_s}" style="--p:${(100 - (reste(m) / m.duree_s) * 100).toFixed(1)}%">${ic("timer")}</span>
    <span class="hz-txt"><b data-decompte="${m.fin}">${decompte(reste(m))}</b><small>${m.nom ? `${esc(m.nom)} · ` : ""}${dureeTexte(m.duree_s)}</small></span>
    ${btn("hz-annuler", "", { icone: "x", classe: "rond discret", d: { id: m.id }, titre: `Annuler le minuteur ${m.nom || ""}` })}
  </li>`;
}
function ligneReveil(r) {
  return `<li class="hz-reveil${r.actif ? "" : " eteint"}" data-cle="hr-${r.id}">
    <button type="button" class="hz-reveil-corps" data-action="hz-modifier" data-id="${r.id}" aria-label="Modifier le réveil de ${esc(r.heure)}">
      <b>${esc(r.heure)}</b><span><em>${esc(r.nom || "Réveil")}</em><small>${joursTexte(r.jours)}${r.aube ? ` · ${ic("sunrise")}${r.aube} min` : ""}${r.actif && r.prochain ? ` · ${quandProchain(r.prochain)}` : ""}</small></span>
    </button>
    ${interrupteur("hz-basculer", r.actif, { id: r.id }, `Réveil de ${r.heure}`)}
  </li>`;
}
function editeur(ed) {
  const [h, m] = ed.heure.split(":");
  return `<div class="hz-editeur carte" data-cle="hz-editeur">
    <div class="hz-heure">
      <div class="hz-pas">${btn("hz-pas", "", { icone: "minus", classe: "rond", d: { u: "h", n: -1 }, titre: "Une heure de moins" })}<span>heure</span>${btn("hz-pas", "", { icone: "plus", classe: "rond", d: { u: "h", n: 1 }, titre: "Une heure de plus" })}</div>
      <input class="champ hz-heure-champ" type="time" value="${esc(ed.heure)}" data-champ="ed_heure" data-fin="hz-heure" aria-label="Heure du réveil">
      <div class="hz-pas">${btn("hz-pas", "", { icone: "minus", classe: "rond", d: { u: "m", n: -5 }, titre: "Cinq minutes de moins" })}<span>min</span>${btn("hz-pas", "", { icone: "plus", classe: "rond", d: { u: "m", n: 5 }, titre: "Cinq minutes de plus" })}</div>
    </div>
    <p class="hz-aide" aria-live="polite">${deux(h)}:${deux(m)} · ${joursTexte(ed.jours)}</p>
    <div class="hz-jours" role="group" aria-label="Jours">${JOURS.map((j) => `<button type="button" class="${ed.jours.includes(j) ? "actif" : ""}" data-action="hz-jour" data-j="${j}" aria-pressed="${ed.jours.includes(j)}" aria-label="${JOURS_NOM[j]}">${JOURS_LETTRE[j]}</button>`).join("")}</div>
    ${champ("ed_nom", ed.nom, { placeholder: "Nom (facultatif)", max: 30, label: "Nom du réveil" })}
    <div class="hz-aube"><span>${ic("sunrise")}<b>Lever de soleil</b><small>L'écran de la tour s'éclaire doucement avant la sonnerie (même en mode Nuit ; jamais en Absent ni Vacances).</small></span>
      <div class="segments" role="radiogroup" aria-label="Lever de soleil">${AUBES.map(([v, nom]) => `<button type="button" class="${(ed.aube || 0) === v ? "actif" : ""}" role="radio" aria-checked="${(ed.aube || 0) === v}" data-action="hz-aube" data-v="${v}">${nom}</button>`).join("")}</div></div>
    <div class="hz-editeur-pied">
      ${ed.id ? btn("hz-supprimer", "Supprimer", { icone: "trash-2", classe: "discret danger-texte", d: { id: ed.id } }) : ""}
      <span class="hz-vide"></span>
      ${btn("hz-editer-annuler", "Annuler", { classe: "discret" })}
      ${btn("hz-enregistrer", ed.id ? "Enregistrer" : "Ajouter", { icone: "check", classe: "plein" })}
    </div>
  </div>`;
}

export function ouvrirHorloge() {
  if (dialogues.some((d) => d.horloge)) return;
  ouvrir({
    horloge: true,
    classe: "large haut dlg-horloge",
    donnees: { nom: "", minutes: "", ed: null, ed_heure: "", ed_nom: "" },
    rendu(d) {
      const h = horloge() || { minuteurs: [], reveils: [], repetition: null, notifier: false };
      const plein = h.minuteurs.length >= 3;
      const ed = d.donnees.ed;
      return `${enteteDialogue("Minuteur et réveil", { icone: "timer", sous: "L'écran de la tour sonne, même la nuit." })}
      <div class="dlg-corps hz">
        <h3 class="intertitre">${ic("timer")}Minuteur</h3>
        ${h.minuteurs.length ? `<ul class="hz-liste">${h.minuteurs.slice().sort((a, b) => a.fin - b.fin).map(ligneMinuteur).join("")}</ul>` : ""}
        ${plein ? `<p class="note-fine">${ic("info")}Trois minuteurs en cours : c'est le maximum. Annule-en un pour en lancer un autre.</p>` : `
        <div class="hz-rapides" role="group" aria-label="Durées rapides">${RAPIDES.map((n) => `<button type="button" class="hz-rapide" data-action="hz-lancer" data-s="${n * 60}"><b>${n}</b><small>min</small></button>`).join("")}</div>
        <div class="hz-libre">
          <label class="hz-min"><input class="champ" type="number" min="1" max="1440" step="1" inputmode="numeric" data-champ="minutes" value="${esc(d.donnees.minutes)}" placeholder="12" aria-label="Durée en minutes"><span>min</span></label>
          ${champ("nom", d.donnees.nom, { placeholder: "Nom (facultatif) : pâtes, lessive…", max: 30, label: "Nom du minuteur" })}
          ${btn("hz-lancer-libre", "Lancer", { icone: "play", classe: "plein" })}
        </div>`}
        <h3 class="intertitre">${ic("bell-ring")}Réveils</h3>
        ${h.repetition ? `<p class="bandeau">${ic("timer-reset")}Réveil répété${h.repetition.nom ? ` (${esc(h.repetition.nom)})` : ""} : il sonnera à ${hm(h.repetition.fin)}.</p>` : ""}
        ${h.reveils.length ? `<ul class="hz-liste">${h.reveils.map(ligneReveil).join("")}</ul>` : ed ? "" : `<p class="note-fine">Aucun réveil pour l'instant.</p>`}
        ${ed ? editeur(ed) : h.reveils.length < 5 ? `<div class="actions">${btn("hz-nouveau", "Ajouter un réveil", { icone: "plus" })}</div>` : `<p class="note-fine">${ic("info")}Cinq réveils au plus.</p>`}
        <div class="hz-notifier">
          <span><b>Prévenir aussi par notification</b><small>Discord ou ntfy, comme les autres alertes (Réglages › Notifications).</small></span>
          ${interrupteur("hz-notifier", h.notifier, {}, "Prévenir aussi par notification")}
        </div>
      </div>`;
    },
    actions: {
      async "hz-lancer"({ s }) {
        const nom = (this.donnees.nom || "").trim();
        await envoyer(nom ? { action: "minuteur", duree_s: Number(s), nom } : { action: "minuteur", duree_s: Number(s) });
        this.donnees.nom = "";
        toast(`Minuteur lancé : ${dureeTexte(Number(s))}.`, "ok");
      },
      async "hz-lancer-libre"() {
        const n = Number(String(this.donnees.minutes || "").replace(",", "."));
        if (!(n > 0 && n <= 1440)) { toast("Indique une durée de 1 à 1440 minutes (24 h).", "erreur"); return; }
        const s = Math.max(1, Math.round(n * 60));
        await this.actions["hz-lancer"].call(this, { s });
        this.donnees.minutes = "";
      },
      async "hz-annuler"({ id }) { await envoyer({ action: "minuteur_annuler", id }); },
      async "hz-basculer"({ id }) {
        const r = horloge()?.reveils.find((x) => x.id === id);
        if (r) await envoyer({ action: "reveil_regler", id, actif: !r.actif });
      },
      async "hz-notifier"() { await envoyer({ action: "regler", notifier: !horloge()?.notifier }); },
      "hz-nouveau"() {
        const t = new Date((maintenantTour() + 3600) * 1000);
        this.donnees.ed = { id: null, heure: `${deux(t.getHours())}:00`, jours: [], nom: "", aube: 0 };
        this.donnees.ed_heure = this.donnees.ed.heure; this.donnees.ed_nom = "";
      },
      "hz-modifier"({ id }) {
        const r = horloge()?.reveils.find((x) => x.id === id);
        if (!r) return;
        this.donnees.ed = { id: r.id, heure: r.heure, jours: [...r.jours], nom: r.nom, aube: r.aube };
        this.donnees.ed_heure = r.heure; this.donnees.ed_nom = r.nom;
      },
      "hz-editer-annuler"() { this.donnees.ed = null; },
      "hz-aube"({ v }) { const n = Number(v); if (this.donnees.ed && AUBES.some(([x]) => x === n)) this.donnees.ed.aube = n; },
      "hz-heure"({ valeur }) { if (this.donnees.ed && RE_HEURE.test(valeur || "")) this.donnees.ed.heure = valeur; },
      "hz-pas"({ u, n }) {
        const ed = this.donnees.ed;
        if (!ed) return;
        if (RE_HEURE.test(this.donnees.ed_heure || "")) ed.heure = this.donnees.ed_heure;
        let [h, m] = ed.heure.split(":").map(Number);
        let total = h * 60 + m + (u === "h" ? Number(n) * 60 : Number(n));
        if (u === "m") total = Math.round(total / 5) * 5;
        total = ((total % 1440) + 1440) % 1440;
        h = Math.floor(total / 60); m = total % 60;
        ed.heure = `${deux(h)}:${deux(m)}`;
        this.donnees.ed_heure = ed.heure;
      },
      "hz-jour"({ j }) {
        const ed = this.donnees.ed;
        if (!ed || !JOURS.includes(j)) return;
        ed.jours = ed.jours.includes(j) ? ed.jours.filter((x) => x !== j) : JOURS.filter((x) => x === j || ed.jours.includes(x));
      },
      async "hz-enregistrer"() {
        const ed = this.donnees.ed;
        if (!ed) return;
        const heure = RE_HEURE.test(this.donnees.ed_heure || "") ? this.donnees.ed_heure : ed.heure;
        const corps = { action: "reveil_regler", heure, jours: ed.jours, nom: (this.donnees.ed_nom ?? ed.nom ?? "").trim(), aube: ed.aube || 0 };
        if (ed.id) corps.id = ed.id; else corps.actif = true;
        await envoyer(corps);
        this.donnees.ed = null;
        toast(`Réveil réglé à ${heure}.`, "ok");
      },
      async "hz-supprimer"({ id }) {
        await envoyer({ action: "reveil_supprimer", id });
        this.donnees.ed = null;
      },
    },
  });
}

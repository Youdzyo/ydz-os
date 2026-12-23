// Cadre photo (1.0.60) : les photos de Justin sur l'écran de la tour, et leur gestion (Réglages › Cadre photo).
//
// Les photos viennent de GET /api/photos (liste : identifiant, type, taille, dimensions, dates, albums) et de
// GET /api/photos/<id> (le fichier) : voir photos-sources.js. En démonstration, elles sont DESSINÉES (aucune vraie photo).
//
// Le cadre : deux calques superposés ; la photo suivante est préchargée (et décodée) avant le fondu, une photo qui ne
// se charge pas est sautée. Photo entière visible (object-fit: contain) sur un fond flou de la même photo. Mouvement
// réduit : changement net, sans fondu. 1.0.65 : le cadre joue la source choisie (toutes les photos, un album, « ce mois-ci
// les années passées »…) ; le toucher ouvre la galerie ; photo du jour du matin. Une sonnerie ou une alerte critique passe toujours par-dessus (z-index).
import { esc, ic } from "../outils.js";
import { S, btn, interrupteur, confirmer, toast, rendre, jauge, vide, ouvrir, enteteDialogue, champ, choisir } from "../noyau.js";
import { lire, agir, session, envoyerPhotos } from "../api.js";
import { srcPhoto, oublierPhoto, srcVignette, oublierVignette, fabriquerVignette, RE_ID } from "../photos-sources.js";
import { photosDe, sources, nomSource, jourLong } from "../albums.js";              // 1.0.65 : albums
import { ouvrirGalerie, galerieOuverte, galerieEteinte, hoteGalerie } from "../galerie.js";           // 1.0.65 : galerie tactile
import { meteoDuJour } from "./matin.js";                                             // 1.0.65 : photo du jour

const sansMouvement = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const deux = (n) => String(n).padStart(2, "0");
const nf = (v, d = 0) => Number(v).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
export const octetsCourts = (o) => (!Number.isFinite(o) ? "–" : o >= 1e9 ? `${nf(o / 1e9, 1)} Go` : o >= 1e6 ? `${nf(o / 1e6, 1)} Mo` : `${Math.max(1, Math.round(o / 1e3))} Ko`);

// ------------------------------------------------------------------------------------------ cadre (écran)
/** Réglages du cadre, avec ce qu'il joue (affichage.cadre_source, 1.0.65). */
const reglagesCadre = (e) => ({ ...(e?.affichage?.cadre || {}), source: e?.affichage?.cadre_source || "tout" });
const cadre = { liste: null, albums: [], source: null, forcer: null, version: null, lecture: false, ordre: [], i: -1, prochaineA: 0, enCours: false, rate: new Set(), ordreVu: null };

function melanger(l) {
  const a = l.slice();
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}
function preparerOrdre(c) {
  // 1.0.65 : la source choisie ; une source par date vide (aucun souvenir ce mois-ci) : toutes les photos ; un album vide ou
  // introuvable : rien, jamais le reste (A65-03b ; même règle que photos.py)
  const choisies = cadre.restreinte ? cadre.liste : photosDe(c.source, cadre.liste, cadre.albums);
  const l = (choisies.length || String(c.source).startsWith("album:") ? choisies : cadre.liste || []).filter((p) => !cadre.rate.has(p.id));
  cadre.ordre = c.ordre === "date" ? l.slice().sort((a, b) => a.ajout - b.ajout || (a.id < b.id ? -1 : 1)).map((p) => p.id) : melanger(l.map((p) => p.id));
  cadre.ordreVu = c.ordre;
  cadre.source = c.source;
}
async function relireListe() {
  if (cadre.lecture || Date.now() < (cadre.erreurA || 0)) return;
  cadre.lecture = true;
  try {
    const r = await lire("/api/photos");
    // 1.0.65 (A65-03) : sans code, la tour ne donne à l'écran que ce que le cadre joue (r.restreinte) ; galerie éteinte :
    // seulement les identifiants à jouer (r.cadre), par date d'ajout
    const recues = Array.isArray(r?.cadre) ? r.cadre.map((id, k) => ({ id, ajout: k })) : Array.isArray(r?.photos) ? r.photos : [];
    cadre.liste = recues.filter((p) => p && RE_ID.test(p.id));
    cadre.restreinte = r?.restreinte === true;
    cadre.albums = (Array.isArray(r?.albums) ? r.albums : []).filter((a) => a && Array.isArray(a.photos));
    cadre.version = r?.version ?? null;
    cadre.rate.clear();
    cadre.i = -1;
    cadre.ordre = [];
    cadre.erreurA = 0;
  } catch {
    // 1.0.62 : liste illisible (dossier des photos refusé, tour qui redémarre) : nouvel essai dans 30 s, pas à chaque tour
    // de 500 ms (avant : deux requêtes par seconde au démon, sans fin, tant que l'erreur durait)
    cadre.erreurA = Date.now() + 30000;
  }
  cadre.lecture = false;
}
function charger(url) {
  return new Promise((ok, ko) => {
    const img = new Image();
    img.decoding = "async";
    img.onload = () => (img.decode ? img.decode().then(() => ok(img), () => ok(img)) : ok(img));
    img.onerror = () => ko(new Error("image"));
    img.src = url;
  });
}
function calque(url) {
  const d = document.createElement("div");
  d.className = "cp-calque";
  const fond = document.createElement("img");
  fond.className = "cp-fond";
  fond.alt = "";
  fond.src = url;
  const photo = document.createElement("img");
  photo.className = "cp-photo";
  photo.alt = "";
  photo.src = url;
  d.append(fond, photo);
  return d;
}
/** Passe à la photo suivante qui se charge (au plus 6 essais : une photo illisible est sautée, et oubliée). */
async function suivante(scene, c) {
  if (cadre.enCours) return;
  cadre.enCours = true;
  try {
    for (let essai = 0; essai < 6; essai++) {
      if (!cadre.ordre.length || cadre.i + 1 >= cadre.ordre.length || cadre.ordreVu !== c.ordre || cadre.source !== c.source) { preparerOrdre(c); cadre.i = -1; }
      if (!cadre.ordre.length) return;
      cadre.i += 1;
      if (cadre.forcer) {                    // 1.0.65 : au retour de la galerie, la photo qu'on regardait
        const k = cadre.ordre.indexOf(cadre.forcer);
        cadre.forcer = null;
        if (k >= 0) cadre.i = k;
      }
      const id = cadre.ordre[cadre.i];
      let img;
      try { img = await charger(await srcPhoto(id)); } catch { cadre.rate.add(id); continue; }
      if (!scene.isConnected || galerieOuverte()) return;
      const nouveau = calque(img.src);
      const anciens = [...scene.querySelectorAll(".cp-calque")];
      scene.append(nouveau);
      nouveau.dataset.photo = id;            // sur le calque : le rendu ne touche pas l'intérieur de la scène
      if (sansMouvement()) {
        nouveau.classList.add("visible");
        anciens.forEach((a) => a.remove());
      } else {
        requestAnimationFrame(() => requestAnimationFrame(() => nouveau.classList.add("visible")));
        setTimeout(() => anciens.forEach((a) => a.remove()), 1700);
      }
      // la suivante est déjà demandée au navigateur (préchargement : elle sera dans son cache au moment du fondu)
      const apres = cadre.ordre[cadre.i + 1];
      if (apres) srcPhoto(apres).then((u) => { const p = new Image(); p.decoding = "async"; p.src = u; }).catch(() => {});
      return;
    }
  } finally {
    cadre.enCours = false;
    cadre.prochaineA = Date.now() + Math.max(10, Number(c.duree_s) || 30) * 1000;
  }
}
function tourDeCadre() {
  photoDuJour();
  const scene = document.querySelector('[data-cle="cp-scene"]');
  if (!scene || !S.etat) return;
  // 1.0.65 : galerie ouverte : le diaporama s'arrête et rend ses images (3 grandes images au plus dans la page)
  if (galerieOuverte()) { if (scene.firstChild) scene.replaceChildren(); return; }
  if (S.etat.affichage?.cadre_vide) { if (scene.firstChild) scene.replaceChildren(); return; }     // A65-03b : rien, tout de suite
  if (S.veille || document.hidden) return;
  const c = reglagesCadre(S.etat);
  const version = S.etat.photos?.version ?? null;
  if (cadre.liste === null || (version !== null && version !== cadre.version)) { relireListe(); if (cadre.liste === null) return; }
  if (!cadre.liste.length) return;
  if (!scene.querySelector(".cp-calque") || Date.now() >= cadre.prochaineA) suivante(scene, c);
}
if (typeof window !== "undefined") setInterval(tourDeCadre, 500);

// ------------------------------------------------------------------------------------ photo du jour (1.0.65)
// Choisie par la tour (affichage.photo_jour : la même toute la journée), montrée dans la fenêtre du rapport du matin : une
// page de plus juste après lui, jamais à sa place. Tout est écrit en haut : le bas reste aux minuteurs, aux rappels et au
// mode ; alerte critique, sonnerie et lever de soleil passent par-dessus (z-index), comme pour le cadre.
const jourRate = new Set();
export function photoDuJourVisible(e) {
  const p = e?.affichage?.photo_jour;
  return p?.en_cours === true && RE_ID.test(p.id || "") && !jourRate.has(p.id);
}
let jourEnCours = null;
function photoDuJour() {
  const scene = document.querySelector('[data-pj]');
  if (!scene || scene.firstChild || jourEnCours === scene.dataset.pj || S.veille) return;
  const id = scene.dataset.pj;
  jourEnCours = id;
  srcPhoto(id).then(charger).then((img) => {
    if (!scene.isConnected) return;
    const c = calque(img.src);
    scene.append(c);
    requestAnimationFrame(() => requestAnimationFrame(() => c.classList.add("visible")));
  }).catch(() => { jourRate.add(id); rendre(); }).finally(() => { jourEnCours = null; });
}
export function pagePhotoJour(e) {
  const p = e.affichage.photo_jour, m = meteoDuJour(e), d = new Date();
  const ans = Number.isInteger(p.annees) && p.annees > 0 ? p.annees : null;
  const nb = (v) => (Number.isFinite(v) ? Math.round(v) : "–");
  return `<section class="photo-jour" data-cle="p-photo-jour">
    <div class="cp-scene" data-cle="pj-${esc(p.id)}" data-pj="${esc(p.id)}" data-fige role="img" aria-label="Photo du jour"></div>
    <header class="pj-tete">
      <div><time class="pj-heure">${deux(d.getHours())}:${deux(d.getMinutes())}</time>
        <p class="pj-date">${esc(d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }).replace(/^./, (c) => c.toUpperCase()))}</p>
        <p class="pj-quoi">${ic("image")}<span>${ans ? `Ce jour-là, il y a ${ans} an${ans > 1 ? "s" : ""}` : "Photo du jour"}</span></p></div>
      ${m ? `<div class="pj-meteo" data-cle="pj-meteo">${ic(m.icone)}<div><b>${nb(m.temp)}°</b><p>${esc(m.texte || "")}</p>
        <small>${m.min != null || m.max != null ? `${nb(m.min)}° · ${nb(m.max)}°` : ""}${m.pluie >= 30 ? ` · pluie ${nb(m.pluie)} %` : ""}</small></div></div>` : ""}
    </header>
  </section>`;
}

const VIDE_ECRAN = { vide: "Cet album est vide.", supprime: "Choisis ce que le cadre joue (Réglages › Cadre photo)." };
/** La page « Cadre photo » de l'écran de la tour (en rotation, ou seule). */
export function pagePhotos(e) {
  const c = e?.affichage?.cadre || {};
  const muet = VIDE_ECRAN[e?.affichage?.cadre_vide];           // 1.0.65 : son album est vide ou introuvable : il ne joue rien
  const pos = muet && c.horloge === "aucune" ? "bas-droite" : ["bas-droite", "bas-gauche", "haut-droite", "haut-gauche"].includes(c.horloge) ? c.horloge : null;
  const d = new Date();
  const vide_ = Boolean(muet) || !(e?.photos?.nombre > 0);
  // la pastille du mode (en bas à droite) et celle du minuteur (en bas à gauche) restent visibles : l'horloge monte
  const decale = (pos === "bas-droite" && e?.mode?.actif && e.mode.actif !== "normal")
    || (pos === "bas-gauche" && e?.horloge?.minuteurs?.length > 0);
  if (galerieOuverte()) {
    return `<section class="cadre-photo" data-cle="p-photos"><div class="cp-scene" data-cle="cp-scene" data-fige></div>${hoteGalerie()}</section>`;
  }
  return `<section class="cadre-photo" data-cle="p-photos"${vide_ || galerieEteinte() ? "" : ' data-action="galerie-ouvrir"'}>
    <div class="cp-scene" data-cle="cp-scene" data-fige role="img" aria-label="Cadre photo"></div>
    ${vide_ ? `<p class="cp-vide">${ic("images")}<span>${muet || "Aucune photo pour l'instant : ajoute-les depuis ton téléphone (Réglages › Cadre photo)."}</span></p>` : ""}
    ${pos ? `<time class="cp-heure ${pos}${decale ? " decale" : ""}" data-cle="cp-heure"><b>${deux(d.getHours())}:${deux(d.getMinutes())}</b><span>${esc(d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }))}</span></time>` : ""}
  </section>`;
}

// ------------------------------------------------------------------------------------ gestion (Réglages)
const PAR_PAGE = 60;
const DUREES = [[10, "10 s"], [30, "30 s"], [60, "1 min"], [120, "2 min"], [300, "5 min"]];
const HORLOGES = [["bas-droite", "En bas à droite"], ["bas-gauche", "En bas à gauche"], ["haut-droite", "En haut à droite"], ["haut-gauche", "En haut à gauche"], ["aucune", "Pas d'horloge"]];

// Vignettes : un <img data-photo> dans un hôte « data-fige » (le rendu ne le touche plus) ; son adresse est posée ici,
// pour celles qui sont à l'écran seulement, trois à la fois.
let actives = 0;
function hydrater() {
  const imgs = [...document.querySelectorAll("img[data-photo]:not([data-charge])")];
  const h = window.innerHeight;
  for (const img of imgs) {
    if (actives >= 3) break;
    const r = img.getBoundingClientRect();
    if (!r.width || r.bottom < -200 || r.top > h + 400) continue;
    img.dataset.charge = "1";
    actives += 1;
    img.onerror = () => img.removeAttribute("src");
    srcVignette(img.dataset.photo).then((u) => { img.src = u; }, () => {})       // jamais la photo entière (A65-05)
      .finally(() => { actives -= 1; });
  }
}
if (typeof window !== "undefined") setInterval(() => { if (document.querySelector("img[data-photo]:not([data-charge])")) hydrater(); }, 350);

function vignette(p, choix) {
  const date = jourLong(p.date, { day: "numeric", month: "short", year: "numeric" });
  const choisie = choix?.has(p.id);
  return `<li class="cp-case${choisie ? " choisie" : ""}" data-cle="cp-${esc(p.id)}">
    <button type="button" class="cp-vignette" data-action="photo-voir" data-id="${esc(p.id)}" aria-label="Voir la photo ${p.date_source === "prise" ? "prise" : "ajoutée"} le ${esc(date)}">${ic("image")}${p.vignette === true
      ? `<span data-cle="vg-${esc(p.id)}" data-fige><img data-photo="${esc(p.id)}" alt=""></span>` : ""}</button>
    <span class="cp-legende">${date ? `${esc(date)}<br>` : ""}${nf(p.largeur)} × ${nf(p.hauteur)} · ${esc(octetsCourts(p.octets))}</span>
    ${choix ? `<button type="button" class="cp-choisir" data-action="photo-choisir" data-id="${esc(p.id)}" aria-pressed="${choisie}" aria-label="Choisir cette photo"><i>${choisie ? ic("check") : ""}</i></button>`
    : `<button type="button" class="cp-retirer" data-action="photo-retirer" data-id="${esc(p.id)}" aria-label="Retirer cette photo">${ic("trash-2")}</button>`}
  </li>`;
}

// 1.0.65 : les albums. Une liste déroulante groupée (toutes, ce mois-ci, mes albums, par année, par mois).
function optionsSources(l, actuelle) {
  const tout = sources(l?.photos, l?.albums);
  if (!tout.some((s) => s.source === actuelle)) tout.push({ source: actuelle, nom: actuelle.startsWith("album:") ? "Album introuvable" : nomSource(actuelle, l?.photos, l?.albums), nombre: 0, groupe: "" });
  const option = (s) => `<option value="${esc(s.source)}"${s.source === actuelle ? " selected" : ""}>${esc(s.nom)} (${nf(s.nombre)})</option>`;
  return tout.filter((s) => !s.groupe).map(option).join("") + ["Mes albums", "Par année", "Par mois"].map((g) => {
    const x = tout.filter((s) => s.groupe === g);
    return x.length ? `<optgroup label="${g}">${x.map(option).join("")}</optgroup>` : "";
  }).join("");
}
function carteAlbums(l) {
  const albums = l?.albums || [];
  return `<div class="carte bloc cp-albums" data-cle="cp-albums">
    <div class="cp-tete"><div><h2 class="bloc-titre">${ic("book-marked")}Mes albums</h2>
      <p class="cp-compte"><b>${nf(albums.length)}</b> sur ${nf(l?.max_albums || 20)}</p></div>
      ${btn("album-creer", "Nouvel album", { icone: "plus", off: albums.length >= (l?.max_albums || 20) })}</div>
    ${albums.length ? `<ul class="cp-liste-albums">${albums.map((a) => `<li data-cle="alb-${esc(a.id)}">
      <button type="button" class="cp-album" data-action="album-voir" data-id="${esc(a.id)}">${ic("images")}<span><b>${esc(a.nom)}</b><small>${a.nombre ? `${nf(a.nombre)} photo${a.nombre > 1 ? "s" : ""}` : "vide"}</small></span></button>
      <button type="button" class="btn rond discret" data-action="album-renommer" data-id="${esc(a.id)}" aria-label="Renommer l'album">${ic("pencil")}</button>
      <button type="button" class="btn rond discret" data-action="album-supprimer" data-id="${esc(a.id)}" aria-label="Supprimer l'album">${ic("trash-2")}</button></li>`).join("")}</ul>`
    : `<p class="note-fine">Aucun album pour l'instant. Crée-en un (une personne, un lieu, des vacances…), puis range tes photos dedans avec « Ranger ».</p>`}
    <p class="note-fine">${ic("info")}C'est toi qui ranges : la tour ne reconnaît ni les visages ni les lieux. Les albums par mois et par année se font tout seuls, d'après la date de prise de vue (ou celle de l'ajout si la photo n'en avait pas).</p>
  </div>`;
}

// 1.0.65 (A65-05) : photos déjà là sans vignette : la page Réglages › Cadre photo, ouverte avec une session PIN, les fabrique
// en tâche de fond : une photo à la fois, par lots de 4 séparés d'une pause ; elle s'arrête dès que la page est quittée ou
// cachée, qu'un envoi commence, ou que la tour refuse. Jamais sur l'écran de la tour (le Pi a mieux à faire).
// B65-01 : chaque vignette manquante fait relire une photo ENTIÈRE à la tour. Hors du réseau de la maison, elle sortirait par
// le forfait 4G : rien ne part tout seul, un bouton annonce les données et ne vaut que pour les photos comptées. Plus de place
// (« quota », 507) : arrêt jusqu'à la prochaine ouverture de la page.
const LOT = 4, PAUSE_LOT_MS = 3000;
const fond = { vue: null, encours: false, apresA: 0, ratees: new Set(), demandees: new Set(), arret: "" };
/** Page ouverte par une adresse du réseau de la maison ? Dans le doute (nom court, autre adresse) : non, le bouton. */
function alaMaison() {
  const h = location.hostname;
  if (session.demo) return new URLSearchParams(location.search).get("loin") !== "1";      // démonstration : ?loin=1
  return h === "localhost" || h.endsWith(".local") || /^(127|10|192\.168|172\.(1[6-9]|2\d|3[01]))(\.\d{1,3}){2,3}$/.test(h);
}
const sansVignette = () => (fond.vue?.photos?.photos || []).filter((p) => p.vignette === false && !fond.ratees.has(p.id));
function blocVignettes() {
  if (fond.arret) return `<p class="bandeau warn" data-cle="cp-vignettes">${ic("triangle-alert")}<span>Vignettes arrêtées : ${esc(fond.arret)} Rouvre cette page quand c'est réglé.</span></p>`;
  if (alaMaison() || session.auth?.local && !session.demo) return "";
  const l = sansVignette(), reste = l.filter((p) => fond.demandees.has(p.id)).length;
  if (!l.length) return "";
  if (reste) return `<p class="note-fine" data-cle="cp-vignettes">${ic("loader-circle", "tourne")}Vignettes en cours : encore ${nf(reste)}. Garde cette page ouverte.</p>`;
  return `<div class="cp-vignettes" data-cle="cp-vignettes">${btn("vignettes-fabriquer", `Fabriquer ${l.length > 1 ? `les ${nf(l.length)} vignettes` : "la vignette"} (environ ${octetsCourts(l.reduce((t, p) => t + p.octets, 0))} de données)`, { icone: "images" })}
    <p class="note-fine">${ic("info")}Tu n'es pas sur le réseau de la maison : ces données passeraient par sa connexion. Chez toi, ça se fait tout seul en ouvrant cette page.</p></div>`;
}
const fondPermis = () => Boolean(fond.vue && document.querySelector('[data-cle="cp-gestion"]')) && !document.hidden && !S.veille && !fond.vue.envoiPhotos
  && (session.demo || Boolean(session.jeton && session.auth?.session_pin && !session.auth?.local)) && !galerieOuverte() && !fond.arret;
async function completerVignettes() {
  if (!document.querySelector('[data-cle="cp-gestion"]')) { fond.arret = ""; fond.demandees.clear(); fond.ratees.clear(); return; }    // page quittée
  if (fond.encours || Date.now() < fond.apresA || !fondPermis()) return;
  const libre = alaMaison(), lot = sansVignette().filter((p) => libre || fond.demandees.has(p.id)).slice(0, LOT);
  if (!lot.length) return;
  fond.encours = true;
  let attente = PAUSE_LOT_MS;
  try {
    for (const p of lot) {
      if (!fondPermis()) break;
      try {
        await fabriquerVignette(p.id);
        const x = fond.vue.photos?.photos?.find((y) => y.id === p.id);       // la liste a pu être relue entre-temps
        if (x) x.vignette = true;
      } catch (e) {
        if (e?.statut === 507 || e?.code === "quota") {
          fond.arret = e.code === "quota" ? "les 2 Go réservés aux photos sont pleins." : "le disque de la tour est presque plein.";
          break;
        }
        if ([401, 403, 429].includes(e?.statut) || e?.code === "reseau") { attente = 60000; break; }
        fond.ratees.add(p.id);                // illisible ici : pas redemandée tant que la page est ouverte
      }
    }
  } finally {
    fond.encours = false;
    fond.apresA = Date.now() + attente;
  }
  if (document.querySelector('[data-cle="cp-gestion"]')) rendre();
}
if (typeof window !== "undefined") setInterval(completerVignettes, 700);

const GALERIES = [["cadre", "Ce que le cadre joue"], ["tout", "Toutes les photos"], ["eteinte", "Éteinte"]];
const GALERIE_DIT = {
  cadre: "Sans ton code, l'écran ne reçoit que les photos que le cadre joue : ni les autres, ni leurs dates, ni le nom de tes autres albums. Un album vide : rien. Un mois ou une année sans photo : le cadre joue toutes les photos, et l'écran les voit toutes (sans le nom de tes albums).",
  tout: "N'importe qui devant l'écran peut feuilleter toutes les photos et lire le nom de tes albums, sans code.",
  eteinte: "Toucher le cadre n'ouvre rien. Le diaporama continue.",
};

const SANS_CODE = "Aucun code PIN n'est choisi : n'importe qui devant l'écran peut changer ce réglage. Choisis un code pour le protéger.";

export function panneauPhotos(vue) {
  fond.vue = vue;
  const a = S.etat?.affichage || {};
  const c = a.cadre || { actif: false, duree_s: 30, ordre: "aleatoire", plage: false, debut: "08:00", fin: "22:00", seul: false, horloge: "bas-droite" };
  const joue = reglagesCadre(S.etat).source;
  const l = vue.photos;
  const ecran = Boolean(session.auth?.local) && !session.demo;
  const envoi = vue.envoiPhotos;
  const filtre = vue.donnees.cpFiltre || "tout";
  const toutes = l?.photos || [];
  const liste = filtre === "tout" ? toutes : photosDe(filtre, toutes, l?.albums);
  const choix = vue.cpChoix || null;                       // 1.0.65 : « Ranger » : photos choisies (Set), ou null
  const album = filtre.startsWith("album:") ? (l?.albums || []).find((x) => `album:${x.id}` === filtre) : null;
  const pj = a.photo_jour || {};
  const borne = l?.restreinte === true;                      // écran de la tour sans code : liste réduite par la tour (A65-03)
  const code = session.auth?.pin_defini === true;           // B65-02 : sans code choisi, ce réglage ne protège rien : le dire
  const galerie = GALERIE_DIT[a.galerie_ecran] ? a.galerie_ecran : "cadre";
  const montrees = liste.slice(0, vue.donnees.cpMax || PAR_PAGE);
  const pctPlace = l ? (100 * l.octets) / l.max_octets : 0;
  return `
  <div class="carte bloc cp-reglages" data-cle="cp-reglages">
    <label class="reglage en-ligne"><span class="reglage-nom">${ic("images")}Montrer les photos sur l'écran de la tour</span>${interrupteur("cadre-actif", c.actif === true, {}, "Cadre photo sur l'écran de la tour")}
      <small>${c.actif ? (c.seul ? "L'écran ne montre plus que les photos." : "Une page de plus dans le défilement de l'écran.") + (c.en_cours === false ? " Hors de la plage horaire en ce moment." : "") : "Éteint : l'écran garde ses pages habituelles."}</small></label>
    ${c.actif ? `
    <div class="sous-reglage"><span class="libelle-champ">${ic("book-marked")}Le cadre joue</span>
      ${borne && code ? `<p class="note-fine">Ta sélection. Pour la changer : ton téléphone ou ton PC, avec ton code.</p>` : `<select class="champ" data-fin="cadre-source" aria-label="Ce que le cadre joue">${optionsSources(l, joue)}</select>`}
      ${a.cadre_vide ? `<p class="bandeau warn" data-cle="cp-cadre-vide">${ic("triangle-alert")}${a.cadre_vide === "supprime" ? "L'album choisi n'existe plus : le cadre ne montre rien. Choisis ce qu'il joue." : "Cet album est vide : le cadre ne montre rien. Mets-y des photos, ou choisis autre chose."}</p>` : ""}
      ${l && !borne && joue !== "tout" && !joue.startsWith("album:") && !photosDe(joue, toutes, l.albums).length ? `<small class="note-fine">Aucune photo ici pour l'instant : le cadre joue toutes les photos.</small>` : ""}</div>
    <div class="sous-reglage"><span class="libelle-champ">${ic("timer")}Chaque photo reste</span>
      <div class="segments">${DUREES.map(([v, nom]) => `<button type="button" class="${c.duree_s === v ? "actif" : ""}" data-action="cadre-duree" data-v="${v}">${nom}</button>`).join("")}</div></div>
    <div class="sous-reglage"><span class="libelle-champ">${ic("layers")}Ordre</span>
      <div class="segments">${[["aleatoire", "Au hasard"], ["date", "Par date d'ajout"]].map(([v, nom]) => `<button type="button" class="${c.ordre === v ? "actif" : ""}" data-action="cadre-ordre" data-v="${v}">${nom}</button>`).join("")}</div></div>
    <label class="reglage en-ligne cadre"><span class="reglage-nom">Seulement le cadre photo</span>${interrupteur("cadre-seul", c.seul === true, {}, "Seulement le cadre photo")}
      <small>${c.seul ? "Les autres pages sont mises de côté. Une sonnerie ou une alerte critique s'affiche quand même." : "Le cadre prend sa place dans le défilement, entre les autres pages."}</small></label>
    <label class="reglage en-ligne cadre"><span class="reglage-nom">Seulement à certaines heures</span>${interrupteur("cadre-plage", c.plage === true, {}, "Plage horaire du cadre photo")}</label>
    ${c.plage ? `<div class="plage-nuit">De <input type="time" class="champ" value="${esc(c.debut)}" data-fin="cadre-heure" data-cle-heure="cadre_debut" aria-label="Début du cadre photo">
      à <input type="time" class="champ" value="${esc(c.fin)}" data-fin="cadre-heure" data-cle-heure="cadre_fin" aria-label="Fin du cadre photo"></div>` : ""}
    <div class="sous-reglage"><span class="libelle-champ">${ic("clock")}Horloge</span>
      <select class="champ" data-fin="cadre-horloge" aria-label="Place de l'horloge sur le cadre">${HORLOGES.map(([v, nom]) => `<option value="${v}"${c.horloge === v ? " selected" : ""}>${nom}</option>`).join("")}</select></div>
    <p class="note-fine">${ic("info")}La nuit (Réglages › Général) passe avant le cadre. Touche le cadre sur l'écran de la tour pour ouvrir la galerie ; elle se referme après 60 s sans toucher.</p>` : ""}
    <div class="sous-reglage" data-cle="cp-galerie-ecran"><span class="libelle-champ">${ic("shield-check")}Galerie sur l'écran de la tour</span>
      <div class="segments cp-trois">${GALERIES.map(([v, nom]) => `<button type="button" class="${galerie === v ? "actif" : ""}" data-action="galerie-ecran" data-v="${v}">${nom}</button>`).join("")}</div>
      <small class="note-fine">${code ? GALERIE_DIT[galerie] : SANS_CODE}</small></div>
    <label class="reglage en-ligne"><span class="reglage-nom">${ic("sunrise")}Photo du jour, le matin</span>${interrupteur("photo-jour", pj.actif === true, {}, "Photo du jour, le matin")}
      <small>${pj.actif ? (a.matin?.actif === false ? "Le rapport du matin est éteint : allume-le dans Réglages › Général pour voir la photo du jour." : `Avec le rapport du matin, de ${esc(a.matin?.debut || "06:30")} à ${esc(a.matin?.fin || "10:00")} : une photo en plein écran, la date et la météo.`) : "Chaque matin, une photo en plein écran avec la date et la météo : de préférence prise ce jour-là, une année passée."}</small></label>
  </div>
  ${borne ? "" : carteAlbums(l)}

  <div class="carte bloc cp-gestion" data-cle="cp-gestion">
    <div class="cp-tete">
      <div><h2 class="bloc-titre">${ic("images")}Photos</h2>
        <p class="cp-compte">${borne ? `<b>${nf(l.nombre)}</b> visible${l.nombre > 1 ? "s" : ""} sur cet écran${code ? " sans ton code" : ""}` : l ? `<b>${nf(l.nombre)}</b> sur ${nf(l.max_photos)} · ${esc(octetsCourts(l.octets))} sur ${esc(octetsCourts(l.max_octets))}` : "…"}</p></div>
      ${ecran ? "" : `<label class="btn plein cp-ajouter${envoi ? " occupe" : ""}">${envoi ? ic("loader-circle", "tourne") : ic("plus")}<span>${envoi ? `Envoi ${envoi.i + 1} sur ${envoi.n}…` : "Ajouter des photos"}</span>
        <input type="file" accept="image/jpeg,image/png,image/webp" multiple data-fichiers="photos-ajouter" hidden${envoi ? " disabled" : ""}></label>`}
    </div>
    ${l && !borne ? jauge(pctPlace) : ""}
    ${blocVignettes()}
    ${toutes.length && !borne ? `<div class="cp-outils">
      <select class="champ" data-fin="cp-filtre" aria-label="Photos à montrer">${optionsSources(l, filtre)}</select>
      ${btn("galerie-voir", "Galerie", { icone: "agrandir", off: !liste.length })}
      ${btn("photos-ranger", choix ? "Terminer" : "Ranger", { icone: choix ? "check" : "book-marked", classe: choix ? "plein" : "" })}</div>` : ""}
    ${choix ? `<div class="cp-choix" data-cle="cp-choix"><p><b>${nf(choix.size)}</b> choisie${choix.size > 1 ? "s" : ""}<small>Touche les photos à ranger.</small></p>
      ${btn("photos-vers-album", "Mettre dans…", { icone: "plus", classe: "plein", off: !choix.size })}
      ${album ? btn("photos-hors-album", "Sortir de l'album", { icone: "minus", off: !choix.size }) : ""}</div>` : ""}
    ${ecran ? `<p class="note-fine">${ic("smartphone")}Ajoute des photos depuis ton téléphone ou ton PC : Réglages › Cadre photo.</p>` : ""}
    ${!l ? `<div class="attente">${ic("loader-circle", "tourne")}</div>`
      : toutes.length && !liste.length ? vide("images", "Rien ici", album ? "Cet album est vide : reviens à « Toutes les photos », touche « Ranger » et choisis des photos." : "Aucune photo prise ce mois-ci les années passées.")
      : !liste.length && borne ? vide("images", "Galerie éteinte", "Les photos ne se feuillettent pas sur l'écran de la tour.")
      : !liste.length ? vide("images", "Aucune photo", ecran ? "Le cadre attend ses premières photos." : "JPEG, PNG ou WebP, 12 Mo au plus chacune. Choisis-en plusieurs d'un coup.")
      : `<ul class="cp-grille">${montrees.map((p) => vignette(p, choix)).join("")}</ul>
        ${liste.length > montrees.length ? `<div class="actions">${btn("photos-plus", `Voir les ${nf(liste.length - montrees.length)} suivantes`, { icone: "chevron-down", classe: "discret" })}</div>` : ""}
        ${borne ? "" : `<div class="actions">${btn("photos-tout-retirer", "Tout retirer", { icone: "trash-2", classe: "discret danger-texte" })}</div>`}`}
    <p class="note-fine">${ic("shield-check")}Les photos restent sur la tour (dans /var/lib/ydz/cadre-photo, hors de portée des apps), visibles seulement avec ton code ou sur l'écran de la tour, jamais dans l'espace visiteurs. À l'ajout, la tour retire les informations cachées du fichier (position GPS, appareil, date de prise de vue) ; elle garde l'orientation et, à part, dans sa liste, le jour de la prise de vue (ni l'heure, ni le lieu). L'image elle-même n'est pas retouchée.</p>
    <p class="note-fine">${ic("info")}Les photos du cadre ne sont pas dans la sauvegarde vers le PC : garde tes originaux. Une photo de plus de 24 mégapixels est refusée : une très grande photo ralentirait l'écran de la tour (envoie-la en taille normale, 12 mégapixels suffisent).</p>
  </div>`;
}

export async function chargerPhotos(vue) {
  // 1.0.65 : la liste (avec les albums) n'est relue que si elle a changé (la version arrive avec l'état)
  if (vue.photos && vue.photos.version === S.etat?.photos?.version) return;
  vue.photos = await lire("/api/photos").catch(() => vue.photos);
}

async function regler(corps) {
  const r = await agir("/api/affichage", corps);
  Object.assign(S.etat.affichage, r);
  return r;
}

// --- albums (1.0.65) : chaque geste est une seule demande à la tour
async function agirAlbum(vue, corps) {
  const r = await agir("/api/photos/albums", corps);
  if (vue.photos) vue.photos = { ...vue.photos, albums: r.albums, version: null };
  return r;
}
function demanderNom(titre, valeur = "") {
  return new Promise((resoudre) => {
    ouvrir({
      classe: "etroit", donnees: { nom: valeur }, surFermer: (v) => resoudre(typeof v === "string" ? v : null),
      rendu: (d) => `${enteteDialogue(esc(titre), { icone: "book-marked", sansCroix: true })}
        <div class="dlg-corps">${champ("nom", d.donnees.nom, { max: 40, placeholder: "Vacances, Jardin, Mamie…", entree: "valider", label: "Nom de l'album", rendre: true })}</div>
        <footer class="dlg-pied">${btn("fermer", "Annuler", { classe: "discret" })}${btn("valider", "Enregistrer", { classe: "plein", off: !d.donnees.nom.trim() })}</footer>`,
      actions: { valider() { const n = this.donnees.nom.trim(); if (n) this.fermer(n); } },
    });
  });
}

/** Actions valables sur toutes les pages (main.js) : toucher le cadre de l'écran de la tour ouvre la galerie. */
export const actionsGalerie = {
  "galerie-ouvrir"() {
    // A65-09 : une alerte critique couvre l'écran : le toucher la traverse, il ne doit pas ouvrir la galerie dessous
    if (S.affichage && S.etat?.tour?.etat === "crit") return;
    const c = reglagesCadre(S.etat);
    const vue = [...document.querySelectorAll(".cadre-photo .cp-calque")].pop()?.dataset.photo;
    if (S.etat?.affichage?.cadre_vide) return;
    const source = photosDe(c.source, cadre.liste, cadre.albums).length ? c.source : "tout";
    ouvrirGalerie({ id: vue, source: source || "tout", surFin: (id) => { cadre.forcer = id; cadre.prochaineA = 0; } });
  },
};

export const actionsPhotos = {
  async "photo-jour"() { const r = await regler({ photo_jour: !(S.etat.affichage?.photo_jour?.actif === true) }); toast(r.photo_jour?.actif ? "Photo du jour allumée, avec le rapport du matin." : "Photo du jour éteinte.", r.photo_jour?.actif ? "ok" : undefined); },
  async "cadre-source"({ valeur }) { await regler({ cadre_source: String(valeur) }); toast("Le cadre joue maintenant ta sélection.", "ok"); },
  "cp-filtre"({ valeur }) { this.donnees.cpFiltre = String(valeur); this.donnees.cpMax = PAR_PAGE; this.cpChoix = this.cpChoix ? new Set() : null; },
  async "galerie-ecran"({ v }) {
    if (!GALERIE_DIT[v] || v === S.etat.affichage?.galerie_ecran) return;
    await regler({ galerie_ecran: v });
    toast({ cadre: "L'écran de la tour ne montre que ce que le cadre joue.", tout: "L'écran de la tour montre toutes les photos.", eteinte: "Galerie éteinte sur l'écran de la tour." }[v], "ok");
  },
  "vignettes-fabriquer"() { for (const p of sansVignette()) fond.demandees.add(p.id); fond.apresA = 0; },
  "photo-voir"({ id }) { if (RE_ID.test(id || "")) ouvrirGalerie({ id, source: this.donnees.cpFiltre || "tout" }); },
  "galerie-voir"() { ouvrirGalerie({ source: this.donnees.cpFiltre || "tout" }); },
  "photos-ranger"() { this.cpChoix = this.cpChoix ? null : new Set(); },
  "photo-choisir"({ id }) { if (!this.cpChoix || !RE_ID.test(id || "")) return; if (!this.cpChoix.delete(id)) this.cpChoix.add(id); },
  async "photos-vers-album"() {
    const ids = [...(this.cpChoix || [])], albums = this.photos?.albums || [];
    if (!ids.length) return;
    const options = [...albums.map((a) => ({ valeur: a.id, nom: a.nom, aide: `${a.nombre} photo${a.nombre > 1 ? "s" : ""}` })), ...(albums.length < 20 ? [{ valeur: "nouveau", nom: "Nouvel album…" }] : [])];
    const v = await choisir({ titre: "Mettre dans quel album ?", options });
    if (!v) return;
    let r;
    if (v === "nouveau") { const nom = await demanderNom("Nouvel album"); if (!nom) return; r = await agirAlbum(this, { creer: nom, photos: ids }); }
    else r = await agirAlbum(this, { album: v, ajouter: ids });
    const a = r.albums.find((x) => x.id === r.album);
    this.cpChoix = null;
    toast(`${ids.length} photo${ids.length > 1 ? "s" : ""} dans « ${a?.nom || "l'album"} ».`, "ok");
  },
  async "photos-hors-album"() {
    const ids = [...(this.cpChoix || [])], id = String(this.donnees.cpFiltre || "").slice(6);
    if (!ids.length) return;
    await agirAlbum(this, { album: id, retirer: ids });
    this.cpChoix = null;
    toast("Sorties de l'album (elles restent dans le cadre).", "ok");
  },
  async "album-creer"() {
    const nom = await demanderNom("Nouvel album");
    if (!nom) return;
    await agirAlbum(this, { creer: nom });
    toast("Album créé : touche « Ranger » pour y mettre des photos.", "ok");
  },
  "album-voir"({ id }) { this.donnees.cpFiltre = `album:${id}`; this.donnees.cpMax = PAR_PAGE; document.querySelector('[data-cle="cp-gestion"]')?.scrollIntoView({ block: "start" }); },
  async "album-renommer"({ id }) {
    const a = this.photos?.albums?.find((x) => x.id === id);
    const nom = a && await demanderNom("Renommer l'album", a.nom);
    if (nom && nom !== a.nom) { await agirAlbum(this, { album: id, nom }); toast("Album renommé.", "ok"); }
  },
  async "album-supprimer"({ id }) {
    const a = this.photos?.albums?.find((x) => x.id === id);
    if (!a || !(await confirmer({ titre: "Supprimer cet album ?", texte: `« ${esc(a.nom)} » disparaît. Ses photos restent sur la tour.${S.etat?.affichage?.cadre_source === `album:${id}` ? " Le cadre le joue en ce moment : le cadre rejouera toutes les photos." : ""}`, libelle: "Supprimer", danger: true, icone: "trash-2" }))) return;
    const r = await agirAlbum(this, { album: id, supprimer: true });
    if (r.cadre_source && S.etat?.affichage) Object.assign(S.etat.affichage, { cadre_source: r.cadre_source, cadre_vide: null });
    if (this.donnees.cpFiltre === `album:${id}`) this.donnees.cpFiltre = "tout";
    toast("Album supprimé.", "ok");
  },
  async "cadre-actif"() { const r = await regler({ cadre_actif: !(S.etat.affichage?.cadre?.actif === true) }); toast(r.cadre?.actif ? "Cadre photo allumé sur l'écran de la tour." : "Cadre photo éteint.", r.cadre?.actif ? "ok" : undefined); },
  async "cadre-seul"() { await regler({ cadre_seul: !(S.etat.affichage?.cadre?.seul === true) }); },
  async "cadre-plage"() { await regler({ cadre_plage: !(S.etat.affichage?.cadre?.plage === true) }); },
  async "cadre-duree"({ v }) { await regler({ cadre_duree_s: Number(v) }); },
  async "cadre-ordre"({ v }) { if (["aleatoire", "date"].includes(v)) await regler({ cadre_ordre: v }); },
  async "cadre-horloge"({ valeur }) { if (HORLOGES.some((h) => h[0] === valeur)) await regler({ cadre_horloge: valeur }); },
  async "cadre-heure"({ valeur, cleHeure }) {
    if (!/^\d\d:\d\d$/.test(valeur || "") || !["cadre_debut", "cadre_fin"].includes(cleHeure)) return;
    await regler({ [cleHeure]: valeur });
    toast("Plage horaire du cadre enregistrée.", "ok");
  },
  "photos-plus"() { this.donnees.cpMax = (this.donnees.cpMax || PAR_PAGE) + PAR_PAGE; },
  async "photos-ajouter"({ fichiers }) {
    const l = [...(fichiers || [])].slice(0, 200);
    if (!l.length || this.envoiPhotos) return;
    const trop = l.filter((f) => f.size > 12 * 1024 * 1024);
    const bons = l.filter((f) => f.size <= 12 * 1024 * 1024);
    if (!bons.length) { toast("Chaque photo fait 12 Mo au plus.", "erreur"); return; }
    this.envoiPhotos = { i: 0, n: bons.length };
    rendre();
    let r;
    try {
      r = await envoyerPhotos(bons, (i) => { this.envoiPhotos = { i, n: bons.length }; rendre(); },
        async (f, p) => { if (p.vignette !== true) await fabriquerVignette(p.id, f); });       // 1.0.65 : la vignette, juste après
    } finally {
      this.envoiPhotos = null;
    }
    this.photos = await lire("/api/photos").catch(() => this.photos);
    const refus = r.refusees.length + trop.length;
    const premier = r.refusees[0]?.message || (trop.length ? "Photo de plus de 12 Mo." : "");
    if (r.ajoutees) toast(`${r.ajoutees} photo${r.ajoutees > 1 ? "s" : ""} ajoutée${r.ajoutees > 1 ? "s" : ""}${r.deja ? `, ${r.deja} déjà là` : ""}${refus ? `, ${refus} refusée${refus > 1 ? "s" : ""}` : ""}.`, refus ? "info" : "ok", refus ? 9000 : 4000);
    else if (r.deja && !refus) toast(r.deja > 1 ? "Ces photos sont déjà dans le cadre." : "Cette photo est déjà dans le cadre.");
    if (refus) toast(`Refusée : ${premier}`, "erreur", 9000);
  },
  async "photo-retirer"({ id }) {
    if (!RE_ID.test(id || "")) return;
    if (!(await confirmer({ titre: "Retirer cette photo ?", texte: "Elle est effacée de la tour (pas de ton téléphone).", libelle: "Retirer", danger: true, icone: "trash-2" }))) return;
    await agir("/api/photos/supprimer", { id });
    oublierPhoto(id);
    oublierVignette(id);
    this.photos = await lire("/api/photos").catch(() => this.photos);
    toast("Photo retirée.", "ok");
  },
  async "photos-tout-retirer"() {
    const n = this.photos?.nombre || 0;
    if (!(await confirmer({ titre: `Retirer les ${n} photos ?`, texte: "Toutes les photos du cadre sont effacées de la tour. Tes originaux (téléphone, PC) ne sont pas touchés.", libelle: "Tout retirer", danger: true, icone: "trash-2" }))) return;
    const r = await agir("/api/photos/supprimer", { tout: true });
    oublierPhoto();
    oublierVignette();
    this.photos = await lire("/api/photos").catch(() => this.photos);
    toast(`${r.retirees} photo${r.retirees > 1 ? "s" : ""} retirée${r.retirees > 1 ? "s" : ""}.`, "ok");
  },
};

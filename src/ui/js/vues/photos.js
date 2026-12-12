// Cadre photo (1.0.60) : les photos de Justin sur l'écran de la tour, et leur gestion (Réglages › Cadre photo).
//
// Les photos viennent de GET /api/photos (liste : identifiant, type, taille, dimensions, date d'ajout) et de
// GET /api/photos/<id> (le fichier). Sur l'écran de la tour, le navigateur du kiosque a son cookie : l'image se charge
// directement depuis la même origine (la CSP « img-src 'self' data: » ne change pas). Ailleurs (téléphone, PC), la
// session PIN est un en-tête : l'image est lue par fetch puis montrée en « data: » (jamais de blob:, que la CSP refuse).
// En démonstration, les photos sont DESSINÉES ici (dégradés et motifs sur un canvas : aucune vraie photo).
//
// Le cadre : deux calques superposés ; la photo suivante est préchargée (et décodée) avant le fondu, une photo qui ne
// se charge pas est sautée. Photo entière visible (object-fit: contain) sur un fond flou de la même photo. Mouvement
// réduit : changement net, sans fondu. Une sonnerie ou une alerte critique passe toujours par-dessus (z-index).
import { esc, ic } from "../outils.js";
import { S, btn, interrupteur, confirmer, toast, rendre, jauge, vide } from "../noyau.js";
import { lire, agir, session, lirePhoto, envoyerPhotos } from "../api.js";
import { dessinerPhotoDemo, photosDemoAjoutees } from "../demo-photos.js";

const RE_ID = /^[0-9a-f]{32}$/;
const sansMouvement = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const deux = (n) => String(n).padStart(2, "0");
const nf = (v, d = 0) => Number(v).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
export const octetsCourts = (o) => (!Number.isFinite(o) ? "–" : o >= 1e9 ? `${nf(o / 1e9, 1)} Go` : o >= 1e6 ? `${nf(o / 1e6, 1)} Mo` : `${Math.max(1, Math.round(o / 1e3))} Ko`);

// ------------------------------------------------------------------------------------- adresse d'une photo
// Cache des images lues par fetch (data:) : 40 au plus, la plus ancienne part la première.
const cache = new Map();
function garder(id, url) {
  cache.delete(id);
  cache.set(id, url);
  while (cache.size > 40) cache.delete(cache.keys().next().value);
  return url;
}
function versData(blob) {
  return new Promise((ok, ko) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result));
    r.onerror = () => ko(new Error("lecture"));
    r.readAsDataURL(blob);
  });
}
/** Adresse affichable d'une photo (Promise<string>). Identifiant revérifié : jamais un chemin venu d'ailleurs. */
export async function srcPhoto(id) {
  if (!RE_ID.test(String(id))) throw new Error("identifiant");
  if (session.demo) return photosDemoAjoutees.get(id) || dessinerPhotoDemo(id);
  if (session.auth?.local) return `api/photos/${id}`;            // l'écran de la tour : son cookie suffit
  if (cache.has(id)) return garder(id, cache.get(id));
  const blob = await lirePhoto(id);
  if (!/^image\/(jpeg|png|webp)$/.test(blob.type)) throw new Error("type");
  return garder(id, await versData(blob));
}

// ------------------------------------------------------------------------------------------ cadre (écran)
const cadre = { liste: null, version: null, lecture: false, ordre: [], i: -1, prochaineA: 0, enCours: false, rate: new Set(), ordreVu: null };

function melanger(l) {
  const a = l.slice();
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}
function preparerOrdre(c) {
  const l = (cadre.liste || []).filter((p) => !cadre.rate.has(p.id));
  cadre.ordre = c.ordre === "date" ? l.slice().sort((a, b) => a.ajout - b.ajout || (a.id < b.id ? -1 : 1)).map((p) => p.id) : melanger(l.map((p) => p.id));
  cadre.ordreVu = c.ordre;
}
async function relireListe() {
  if (cadre.lecture || Date.now() < (cadre.erreurA || 0)) return;
  cadre.lecture = true;
  try {
    const r = await lire("/api/photos");
    cadre.liste = (Array.isArray(r?.photos) ? r.photos : []).filter((p) => p && RE_ID.test(p.id));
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
      if (!cadre.ordre.length || cadre.i + 1 >= cadre.ordre.length || cadre.ordreVu !== c.ordre) { preparerOrdre(c); cadre.i = -1; }
      if (!cadre.ordre.length) return;
      cadre.i += 1;
      const id = cadre.ordre[cadre.i];
      let img;
      try { img = await charger(await srcPhoto(id)); } catch { cadre.rate.add(id); continue; }
      if (!scene.isConnected) return;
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
  const scene = document.querySelector('[data-cle="cp-scene"]');
  if (!scene || !S.etat) return;
  const c = S.etat.affichage?.cadre || {};
  const version = S.etat.photos?.version ?? null;
  if (cadre.liste === null || (version !== null && version !== cadre.version)) { relireListe(); if (cadre.liste === null) return; }
  if (!cadre.liste.length) return;
  if (!scene.querySelector(".cp-calque") || Date.now() >= cadre.prochaineA) suivante(scene, c);
}
if (typeof window !== "undefined") setInterval(tourDeCadre, 500);

/** La page « Cadre photo » de l'écran de la tour (en rotation, ou seule). */
export function pagePhotos(e) {
  const c = e?.affichage?.cadre || {};
  const pos = ["bas-droite", "bas-gauche", "haut-droite", "haut-gauche"].includes(c.horloge) ? c.horloge : null;
  const d = new Date();
  const vide_ = !(e?.photos?.nombre > 0);
  // la pastille du mode (en bas à droite) et celle du minuteur (en bas à gauche) restent visibles : l'horloge monte
  const decale = (pos === "bas-droite" && e?.mode?.actif && e.mode.actif !== "normal")
    || (pos === "bas-gauche" && e?.horloge?.minuteurs?.length > 0);
  return `<section class="cadre-photo" data-cle="p-photos">
    <div class="cp-scene" data-cle="cp-scene" data-fige role="img" aria-label="Cadre photo"></div>
    ${vide_ ? `<p class="cp-vide">${ic("images")}<span>Aucune photo pour l'instant : ajoute-les depuis ton téléphone (Réglages › Cadre photo).</span></p>` : ""}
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
    srcPhoto(img.dataset.photo).then((u) => { img.src = u; }, () => { img.closest(".cp-vignette")?.classList.add("rate"); })
      .finally(() => { actives -= 1; });
  }
}
if (typeof window !== "undefined") setInterval(() => { if (document.querySelector("img[data-photo]:not([data-charge])")) hydrater(); }, 350);

function vignette(p, peutRetirer) {
  const date = new Date(p.ajout * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
  return `<li class="cp-case" data-cle="cp-${esc(p.id)}">
    <span class="cp-vignette" data-fige><img data-photo="${esc(p.id)}" alt="Photo ajoutée le ${esc(date)}"></span>
    <span class="cp-legende">${nf(p.largeur)} × ${nf(p.hauteur)} · ${esc(octetsCourts(p.octets))}</span>
    ${peutRetirer ? `<button type="button" class="cp-retirer" data-action="photo-retirer" data-id="${esc(p.id)}" aria-label="Retirer cette photo">${ic("trash-2")}</button>` : ""}
  </li>`;
}

export function panneauPhotos(vue) {
  const a = S.etat?.affichage || {};
  const c = a.cadre || { actif: false, duree_s: 30, ordre: "aleatoire", plage: false, debut: "08:00", fin: "22:00", seul: false, horloge: "bas-droite" };
  const l = vue.photos;
  const ecran = Boolean(session.auth?.local) && !session.demo;
  const envoi = vue.envoiPhotos;
  const liste = l?.photos || [];
  const montrees = liste.slice(0, vue.donnees.cpMax || PAR_PAGE);
  const pctPlace = l ? (100 * l.octets) / l.max_octets : 0;
  return `
  <div class="carte bloc cp-reglages" data-cle="cp-reglages">
    <label class="reglage en-ligne"><span class="reglage-nom">${ic("images")}Montrer les photos sur l'écran de la tour</span>${interrupteur("cadre-actif", c.actif === true, {}, "Cadre photo sur l'écran de la tour")}
      <small>${c.actif ? (c.seul ? "L'écran ne montre plus que les photos." : "Une page de plus dans le défilement de l'écran.") + (c.en_cours === false ? " Hors de la plage horaire en ce moment." : "") : "Éteint : l'écran garde ses pages habituelles."}</small></label>
    ${c.actif ? `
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
    <p class="note-fine">${ic("info")}La nuit (Réglages › Général) passe avant le cadre.</p>` : ""}
  </div>

  <div class="carte bloc cp-gestion" data-cle="cp-gestion">
    <div class="cp-tete">
      <div><h2 class="bloc-titre">${ic("images")}Photos</h2>
        <p class="cp-compte">${l ? `<b>${nf(l.nombre)}</b> sur ${nf(l.max_photos)} · ${esc(octetsCourts(l.octets))} sur ${esc(octetsCourts(l.max_octets))}` : "…"}</p></div>
      ${ecran ? "" : `<label class="btn plein cp-ajouter${envoi ? " occupe" : ""}">${envoi ? ic("loader-circle", "tourne") : ic("plus")}<span>${envoi ? `Envoi ${envoi.i + 1} sur ${envoi.n}…` : "Ajouter des photos"}</span>
        <input type="file" accept="image/jpeg,image/png,image/webp" multiple data-fichiers="photos-ajouter" hidden${envoi ? " disabled" : ""}></label>`}
    </div>
    ${l ? jauge(pctPlace) : ""}
    ${ecran ? `<p class="note-fine">${ic("smartphone")}Ajoute des photos depuis ton téléphone ou ton PC : Réglages › Cadre photo.</p>` : ""}
    ${!l ? `<div class="attente">${ic("loader-circle", "tourne")}</div>`
      : !liste.length ? vide("images", "Aucune photo", ecran ? "Le cadre attend ses premières photos." : "JPEG, PNG ou WebP, 12 Mo au plus chacune. Choisis-en plusieurs d'un coup.")
      : `<ul class="cp-grille">${montrees.map((p) => vignette(p, true)).join("")}</ul>
        ${liste.length > montrees.length ? `<div class="actions">${btn("photos-plus", `Voir les ${nf(liste.length - montrees.length)} suivantes`, { icone: "chevron-down", classe: "discret" })}</div>` : ""}
        <div class="actions">${btn("photos-tout-retirer", "Tout retirer", { icone: "trash-2", classe: "discret danger-texte" })}</div>`}
    <p class="note-fine">${ic("shield-check")}Les photos restent sur la tour (dans /var/lib/ydz/cadre-photo, hors de portée des apps), visibles seulement avec ton code ou sur l'écran de la tour, jamais dans l'espace visiteurs. À l'ajout, la tour retire les informations cachées du fichier (position GPS, appareil, date de prise de vue) ; elle garde seulement l'orientation. L'image elle-même n'est pas retouchée.</p>
    <p class="note-fine">${ic("info")}Les photos du cadre ne sont pas dans la sauvegarde vers le PC : garde tes originaux. Une photo de plus de 24 mégapixels est refusée : une très grande photo ralentirait l'écran de la tour (envoie-la en taille normale, 12 mégapixels suffisent).</p>
  </div>`;
}

export async function chargerPhotos(vue) {
  vue.photos = await lire("/api/photos").catch(() => vue.photos);
}

async function regler(corps) {
  const r = await agir("/api/affichage", corps);
  Object.assign(S.etat.affichage, r);
  return r;
}

export const actionsPhotos = {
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
      r = await envoyerPhotos(bons, (i) => { this.envoiPhotos = { i, n: bons.length }; rendre(); });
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
    cache.delete(id);
    this.photos = await lire("/api/photos").catch(() => this.photos);
    toast("Photo retirée.", "ok");
  },
  async "photos-tout-retirer"() {
    const n = this.photos?.nombre || 0;
    if (!(await confirmer({ titre: `Retirer les ${n} photos ?`, texte: "Toutes les photos du cadre sont effacées de la tour. Tes originaux (téléphone, PC) ne sont pas touchés.", libelle: "Tout retirer", danger: true, icone: "trash-2" }))) return;
    const r = await agir("/api/photos/supprimer", { tout: true });
    cache.clear();
    this.photos = await lire("/api/photos").catch(() => this.photos);
    toast(`${r.retirees} photo${r.retirees > 1 ? "s" : ""} retirée${r.retirees > 1 ? "s" : ""}.`, "ok");
  },
};

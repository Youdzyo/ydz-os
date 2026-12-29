// Galerie tactile des photos du cadre (1.0.65) : toucher le cadre l'ouvre sur l'écran de la tour ; sur un téléphone ou un
// PC, elle s'ouvre depuis Réglages › Cadre photo (ou la recherche), en plein écran.
//
// Lecture seule partout : ni suppression, ni rangement ici (Réglages, avec le code). Après 60 s sans toucher, l'écran de la
// tour revient au diaporama.
//
// Légère pour le Pi : trois grandes images au plus dans la page (la précédente, celle qu'on voit, la suivante), déplacées
// par transform ; les autres sortent du DOM. La grille ne charge que des vignettes (quelques dizaines de Ko, gardées par la
// tour : photos-sources.js), JAMAIS une photo entière : pas encore de vignette, un carré neutre ; le toucher ouvre la photo.
// Elle va par pages de 8 (12 sur téléphone et PC).
//
// Sur l'écran de la tour sans code, la liste reçue est déjà réduite par la tour à ce que le réglage « Galerie sur l'écran de
// la tour » permet (r.restreinte) : ici, on ne fait que le dire. « Éteinte » : la galerie ne s'ouvre pas.
// Le contenu est géré ici à la main, dans un hôte « data-fige » que le rendu général ne touche pas.
import { esc, ic } from "./outils.js";
import { S, ouvrir, dialogues, rendre, toast } from "./noyau.js";
import { lire, session } from "./api.js";
import { srcPhoto, srcVignette, RE_ID } from "./photos-sources.js";
import { photosDe, sources, jourLong, dateDe } from "./albums.js";

const RETOUR_S = 60;
const G = { ouverte: false, dialogue: null, mode: "photo", source: "tout", liste: null, albums: [], restreinte: false, photos: [], i: 0, page: 0,
  geste: 0, hote: null, erreur: false, depart: null, surFin: null, tour: 0, nue: false };
const installes = new WeakSet();    // hôtes déjà écoutés (pas un attribut : le rendu général l'enlèverait)

const sansMouvement = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const parPage = () => (window.innerWidth > 760 && (S.affichage || session.auth?.local) ? 8 : 12);
export const galerieOuverte = () => G.ouverte;
/** Écran de la tour sans code, galerie éteinte dans les réglages : elle ne s'ouvre pas (et la tour ne donnerait rien). */
export const galerieEteinte = () => S.etat?.affichage?.galerie_ecran === "eteinte" && Boolean(S.affichage || session.auth?.local) && !session.jeton;
/** Durée sans toucher avant le retour au diaporama (démonstration et essais : ?galerie_s=3). */
function retourMs() {
  const q = session.demo ? Number(new URLSearchParams(location.search).get("galerie_s")) : 0;
  return (q > 0 ? q : RETOUR_S) * 1000;
}

/** Hôte de la galerie sur l'écran de la tour (à l'intérieur de la page « Cadre photo »). */
export const hoteGalerie = () => `<div class="galerie${G.nue ? " nue" : ""}" data-cle="galerie" data-fige role="region" aria-label="Galerie de photos"></div>`;

/** Ouvre la galerie : dans la page du cadre (écran de la tour), sinon en plein écran. `id` : la photo de départ. */
export function ouvrirGalerie({ id = null, source = "tout", surFin = null } = {}) {
  if (G.ouverte) return;
  if (galerieEteinte()) { if (!S.affichage) toast("La galerie est éteinte sur l'écran de la tour (Réglages › Cadre photo)."); return; }
  Object.assign(G, { ouverte: true, mode: "photo", source, liste: null, albums: [], photos: [], i: 0, page: 0, geste: Date.now(),
    hote: null, erreur: false, depart: id, surFin, nue: false, tour: G.tour + 1 });
  if (!S.affichage) {
    if (dialogues.some((d) => d.galerie)) return;
    G.dialogue = ouvrir({ galerie: true, classe: "dlg-galerie", rendu: hoteGalerie, surFermer: () => { G.dialogue = null; terminer(); },
      surTouche(ev) { if (ev.key === "ArrowRight") avancer(1); else if (ev.key === "ArrowLeft") avancer(-1); } });
  }
  const tour = G.tour;
  lire("/api/photos").then((r) => {
    if (tour !== G.tour || !G.ouverte) return;
    G.liste = (Array.isArray(r?.photos) ? r.photos : []).filter((p) => p && RE_ID.test(p.id));
    G.albums = (Array.isArray(r?.albums) ? r.albums : []).filter((a) => a && typeof a.nom === "string" && Array.isArray(a.photos));
    G.restreinte = r?.restreinte === true;
    choisirSource(G.restreinte ? "tout" : G.source, G.depart);
  }).catch(() => { if (tour === G.tour) { G.erreur = true; G.liste = []; dessiner(); } });
}
function terminer() {
  if (!G.ouverte) return;
  const id = G.photos[G.i]?.id || null;
  Object.assign(G, { ouverte: false, liste: null, photos: [], hote: null, tour: G.tour + 1 });
  document.querySelectorAll('[data-cle="galerie"]').forEach((h) => h.replaceChildren());
  G.surFin?.(id);
  rendre();
}
export function fermerGalerie() {
  if (G.dialogue) G.dialogue.fermer(); else terminer();
}
function choisirSource(source, id = null) {
  G.source = source;
  G.photos = photosDe(source, G.liste, G.albums);
  if (!G.photos.length && source !== "tout" && !G.hote?.querySelector(".ga-puces")) { G.source = "tout"; G.photos = photosDe("tout", G.liste, G.albums); }
  const i = id ? G.photos.findIndex((p) => p.id === id) : -1;
  G.i = i >= 0 ? i : 0;
  G.page = Math.floor(G.i / parPage());
  dessiner();
}

// ------------------------------------------------------------------------------------------------ dessin
/** Reconstruit le contenu de l'hôte (changement de mode, d'album ou de page : jamais pendant un glissement). */
function dessiner() {
  const h = G.hote;
  if (!h) return;
  if (!G.liste) { h.innerHTML = `<div class="ga-centre">${ic("loader-circle", "tourne")}</div>`; return; }
  if (!G.liste.length) {
    h.innerHTML = `${barre("Galerie", "")}<div class="ga-centre"><p>${ic("images")}<span>${G.erreur ? "Les photos ne se chargent pas : réessaie dans un instant." : "Aucune photo pour l'instant : ajoute-les depuis ton téléphone (Réglages › Cadre photo)."}</span></p></div>`;
    return;
  }
  if (G.mode === "grille") dessinerGrille(h); else dessinerPhoto(h);
}
const barre = (titre, sous, bouton = "") => `<header class="ga-barre"><div><b>${esc(titre)}</b><small>${esc(sous)}</small></div>
  ${bouton}<button type="button" class="btn rond ga-fermer" data-ga="fermer" aria-label="Fermer la galerie">${ic("x")}</button></header>`;
function legende(p) {
  const d = dateDe(p);
  return !d ? "" : p.date_source === "prise" ? `Prise le ${jourLong(d)}` : `Ajoutée le ${jourLong(d)}`;
}
/** Les albums proposés. Liste réduite par la tour : « tout » veut dire « ce que le cadre joue », rangé par année et par mois. */
const choixAlbums = () => sources(G.liste, G.albums).filter((s) => !G.restreinte || (s.source !== "ce-mois" && s.groupe !== "Mes albums"))
  .map((s) => (G.restreinte && s.source === "tout" ? { ...s, nom: "Ce que le cadre joue" } : s));
const nomDeSource = () => choixAlbums().find((s) => s.source === G.source)?.nom || "Toutes les photos";

function dessinerPhoto(h) {
  h.innerHTML = `<div class="ga-scene"><div class="ga-piste"></div></div>
    ${barre("", "", `<button type="button" class="btn ga-voir" data-ga="grille">${ic("layout-grid")}<span>Grille</span></button>`)}
    <button type="button" class="btn rond ga-fleche gauche" data-ga="avant" aria-label="Photo précédente">${ic("chevron-left")}</button>
    <button type="button" class="btn rond ga-fleche droite" data-ga="apres" aria-label="Photo suivante">${ic("chevron-right")}</button>`;
  placerImages();
}
/** Trois images au plus : i-1, i, i+1 ; ce qui n'est plus voisin sort du DOM. */
function placerImages() {
  const piste = G.hote?.querySelector(".ga-piste");
  if (!piste) return;
  const voulus = new Map();
  for (const k of [G.i, G.i + 1, G.i - 1]) if (G.photos[k]) voulus.set(G.photos[k].id, k);
  for (const f of [...piste.children]) if (!voulus.has(f.dataset.photo)) f.remove();
  for (const [id, k] of voulus) {
    let f = [...piste.children].find((x) => x.dataset.photo === id);
    if (!f) {
      f = document.createElement("figure");
      f.className = "ga-photo";
      f.dataset.photo = id;
      piste.append(f);
      const tour = G.tour;
      srcPhoto(id).then((u) => {
        if (tour !== G.tour || !f.isConnected) return;
        const img = document.createElement("img");
        img.decoding = "async";
        img.alt = legende(G.photos[k]) || "Photo du cadre";
        img.draggable = false;
        img.onerror = () => { img.remove(); f.classList.add("rate"); };
        img.src = u;
        f.append(img);
      }).catch(() => f.classList.add("rate"));
    }
    f.style.transform = `translate3d(${(k - G.i) * 100}%,0,0)`;
    f.classList.toggle("courante", k === G.i);
  }
  const p = G.photos[G.i];
  const t = G.hote.querySelector(".ga-barre div");
  if (t) { t.querySelector("b").textContent = legende(p) || nomDeSource(); t.querySelector("small").textContent = `${nomDeSource()} · ${G.i + 1} sur ${G.photos.length}`; }
  G.hote.querySelector(".ga-fleche.gauche").disabled = G.i <= 0;
  G.hote.querySelector(".ga-fleche.droite").disabled = G.i >= G.photos.length - 1;
}
let finir = null;                   // un glissement se termine : l'appeler le finit tout de suite (geste suivant)
function avancer(pas) {
  if (!G.ouverte || !G.liste?.length) return;
  finir?.();
  if (G.mode === "grille") {
    const max = Math.max(0, Math.ceil(G.photos.length / parPage()) - 1);
    const p = Math.min(max, Math.max(0, G.page + pas));
    if (p !== G.page) { G.page = p; dessiner(); }
    return;
  }
  const j = G.i + pas;
  const piste = G.hote?.querySelector(".ga-piste");
  if (!piste) return;
  if (j < 0 || j >= G.photos.length) { poser(piste, 0, true); return; }
  let minuterie = 0;
  const fin = () => { clearTimeout(minuterie); if (finir === fin) finir = null; piste.classList.remove("anime"); piste.style.transform = ""; if (G.ouverte && G.mode === "photo") { G.i = j; placerImages(); } };
  if (sansMouvement()) { fin(); return; }
  finir = fin;
  poser(piste, -pas * 100, true);
  minuterie = setTimeout(fin, 270);             // durée de la transition (ydz.css) : une minuterie, toujours tenue même page cachée
}
function poser(piste, pct, anime, px = 0) {
  piste.classList.toggle("anime", anime);
  piste.style.transform = `translate3d(calc(${pct}% + ${px}px),0,0)`;
}

function dessinerGrille(h) {
  const n = parPage(), pages = Math.max(1, Math.ceil(G.photos.length / n));
  G.page = Math.min(G.page, pages - 1);
  const lot = G.photos.slice(G.page * n, (G.page + 1) * n);
  const defile = h.querySelector(".ga-puces")?.scrollLeft || 0;
  h.innerHTML = `${barre(nomDeSource(), `${G.photos.length} photo${G.photos.length > 1 ? "s" : ""}`)}
    <nav class="ga-puces" aria-label="Albums">${choixAlbums().filter((s) => s.nombre || s.source === "tout" || s.source === G.source).map((s) => `<button type="button" class="${s.source === G.source ? "actif" : ""}" data-ga="source" data-source="${esc(s.source)}">${esc(s.nom)} <em>${s.nombre}</em></button>`).join("")}</nav>
    ${lot.length ? `<ul class="ga-grille">${lot.map((p, k) => `<li><button type="button" class="ga-vignette" data-ga="photo" data-i="${G.page * n + k}" data-id="${esc(p.id)}"${p.vignette === true ? "" : ' data-fait="1"'} aria-label="${esc(legende(p) || "Photo")}">${ic("image")}</button></li>`).join("")}</ul>`
      : `<div class="ga-centre"><p>${ic("images")}<span>Aucune photo dans cet album.</span></p></div>`}
    <footer class="ga-pages"><button type="button" class="btn rond" data-ga="avant" aria-label="Page précédente"${G.page ? "" : " disabled"}>${ic("chevron-left")}</button>
      <span>Page ${G.page + 1} sur ${pages}</span>
      <button type="button" class="btn rond" data-ga="apres" aria-label="Page suivante"${G.page < pages - 1 ? "" : " disabled"}>${ic("chevron-right")}</button></footer>`;
  h.querySelector(".ga-puces").scrollLeft = defile;
  hydrater();
}
/** Charge les vignettes de la page affichée, l'une après l'autre. Une photo sans vignette garde son carré neutre. */
let fabrique = false;
async function hydrater() {
  if (fabrique) return;
  fabrique = true;
  try {
    for (;;) {
      const b = G.ouverte && G.mode === "grille" && !S.veille && !document.hidden
        ? [...(G.hote?.querySelectorAll(".ga-vignette:not([data-fait])") || [])][0] : null;
      if (!b) return;
      b.dataset.fait = "1";
      const id = b.dataset.id;
      let u;
      try { u = await srcVignette(id); } catch { continue; }
      if (!b.isConnected) continue;
      const img = document.createElement("img");
      img.alt = "";
      img.draggable = false;
      img.onerror = () => img.remove();         // effacée entre-temps : le carré neutre, dessous
      img.src = u;
      b.append(img);
    }
  } finally { fabrique = false; }
}

// ------------------------------------------------------------------------------------------------ gestes
let doigt = null;                   // { id, x, y, t, dx, sens }
let prevu = 0;
function installer(h) {
  G.hote = h;
  if (!installes.has(h)) {
    installes.add(h);
    h.addEventListener("pointerdown", (ev) => {
      G.geste = Date.now();
      dernierGlisse = 0;
      if (!doigt) finir?.();
      if (doigt || (ev.pointerType === "mouse" && ev.button !== 0) || ev.target.closest(".ga-puces")) return;
      doigt = { id: ev.pointerId, x: ev.clientX, y: ev.clientY, t: performance.now(), dx: 0, sens: null };
    });
    h.addEventListener("pointermove", (ev) => {
      if (!doigt || ev.pointerId !== doigt.id) return;
      G.geste = Date.now();
      const dx = ev.clientX - doigt.x, dy = ev.clientY - doigt.y;
      if (!doigt.sens && Math.hypot(dx, dy) > 10) {
        doigt.sens = Math.abs(dx) >= Math.abs(dy) ? "x" : "y";
        if (doigt.sens === "x") { try { h.setPointerCapture(ev.pointerId); } catch { /* doigt déjà levé */ } }
      }
      if (doigt.sens !== "x") return;
      doigt.dx = dx;
      if (G.mode !== "photo" || prevu) return;
      prevu = requestAnimationFrame(() => {
        prevu = 0;
        const piste = G.hote?.querySelector(".ga-piste");
        if (!doigt || !piste) return;
        const bout = (doigt.dx > 0 && G.i <= 0) || (doigt.dx < 0 && G.i >= G.photos.length - 1);
        poser(piste, 0, false, bout ? doigt.dx / 4 : doigt.dx);
      });
    });
    const lever = (ev) => {
      if (!doigt || ev.pointerId !== doigt.id) return;
      const { dx, t, sens } = doigt;
      doigt = null;
      if (sens !== "x") return;
      dernierGlisse = Date.now();
      const large = G.hote?.clientWidth || 1, vite = Math.abs(dx) / Math.max(1, performance.now() - t) > 0.45 && Math.abs(dx) > 30;
      if (ev.type === "pointerup" && (Math.abs(dx) > large * 0.18 || vite)) avancer(dx < 0 ? 1 : -1);
      else { const piste = G.hote?.querySelector(".ga-piste"); if (piste) poser(piste, 0, true); }
    };
    h.addEventListener("pointerup", lever);
    h.addEventListener("pointercancel", lever);
    h.addEventListener("click", (ev) => {
      if (S.veille) return;
      ev.stopPropagation();         // rien ne remonte : ni la page du cadre (qui rouvrirait la galerie), ni le dialogue
      G.geste = Date.now();
      if (Date.now() - dernierGlisse < 350) return;       // la fin d'un glissement n'est pas un appui
      const b = ev.target.closest("[data-ga]");
      if (!b) { if (G.mode === "photo" && ev.target.closest(".ga-scene")) { G.nue = !G.nue; G.hote.classList.toggle("nue", G.nue); } return; }
      if (b.disabled) return;
      const a = b.dataset.ga;
      if (a === "fermer") fermerGalerie();
      else if (a === "avant") avancer(-1);
      else if (a === "apres") avancer(1);
      else if (a === "grille") { finir?.(); G.nue = false; G.mode = "grille"; G.page = Math.floor(G.i / parPage()); dessiner(); }
      else if (a === "source") { G.page = 0; choisirSource(b.dataset.source); }
      else if (a === "photo") { G.i = Math.min(G.photos.length - 1, Math.max(0, Number(b.dataset.i) || 0)); G.mode = "photo"; dessiner(); }
    });
  }
  dessiner();
}
let dernierGlisse = 0;

/** Toutes les 150 ms, galerie ouverte seulement (sinon : un simple test) : trouve son hôte, et rend l'écran de la tour au diaporama. */
function battre() {
  if (!G.ouverte) return;
  if (galerieEteinte()) { fermerGalerie(); return; }      // éteinte depuis un téléphone pendant qu'elle est ouverte
  // A65-03e : une alerte critique arrive : retour au cadre, dessous ; le toucher va à l'alerte (ydz.css), jamais aux photos
  if (S.affichage && S.etat?.tour?.etat === "crit") { fermerGalerie(); return; }
  const h = document.querySelector('[data-cle="galerie"]');
  if (h && h !== G.hote) installer(h);
  else if (!h && G.hote) { fermerGalerie(); return; }     // la page du cadre n'est plus là (nuit, plage horaire finie)
  if (G.mode === "grille") hydrater();
  const tour = S.affichage || session.auth?.local;
  if (tour && !doigt && Date.now() - G.geste > retourMs()) fermerGalerie();
}
if (typeof window !== "undefined") setInterval(battre, 150);

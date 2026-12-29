// Disposition de l'accueil (1.0.75) : quelles tuiles, dans quel ordre, à quelle taille ; une par genre d'appareil. Contrat : ydz/accueil.py
// (bloc « accueil » de l'état, POST /api/accueil). Les tuiles elles-mêmes sont dessinées par tuiles.js.
//
//   genre()                     cet appareil : « tel », « pc » ou « ecran » (l'écran de la tour, kiosque ou tactile)
//   disposition(genre)          [[tuile, taille], …] : toutes les tuiles, dans l'ordre ; taille « p », « g » ou « non » (masquée)
//   placer(liste, cols, rangs)  range les tuiles sur une grille, sans trou ; rend { places, hors, rangs }
//   ouvrirArranger()            le dialogue
//
// PAS DE REQUÊTE DE PLUS : la disposition arrive avec l'état. Une suite de changements part en une fois, une demi-seconde après le dernier.
import { esc, ic } from "./outils.js";
import { S, btn, confirmer, dialogues, enteteDialogue, ouvrir, rendre, toast } from "./noyau.js";
import { agir, session } from "./api.js";
import { invites } from "./ecran.js";

export const APPAREILS = [["tel", "Téléphone", "smartphone"], ["pc", "PC", "monitor"], ["ecran", "Écran", "tv"]];
/** tuile -> [nom, icône, ce qu'elle montre]. Les mêmes que le démon (accueil.py). */
export const TUILES = {
  maintenant: ["Maintenant", "play", "Minuteur, Pomodoro, mode, musique, routine, joueurs"], tour: ["La tour", "server", "Température, processeur, mémoire, disque, autres Pi, PC"],
  aujourdhui: ["Aujourd'hui", "calendar", "Rendez-vous, rappels, courses, dates"], raccourcis: ["Raccourcis", "star", "Tes favoris"],
  niveau: ["Niveau", "trophy", "Ton niveau et ta série sans alerte"], donnees: ["Données 4G", "signal", "Ce qui reste du forfait"],
  postit: ["Post-it", "sticky-note", "Mots et comptes à rebours"], minuteurs: ["Minuteurs", "timer", "Tes minuteurs favoris"],
  modes: ["Modes", "moon", "Nuit, Absent, Cinéma, Travail, Vacances"], routines: ["Routines", "workflow", "Celles que tu as marquées"],
  outils: ["Outils", "layout-grid", "Rappels, rapports, santé, parler à la tour, jeux…"], stockage: ["Stockage", "hard-drive", "Place libre, dernière sauvegarde"],
  reseau: ["Réseau", "network", "Débit et appareils présents"], apps: ["Apps", "layout-grid", "Apps en marche, serveur de jeu"],
  ventilo: ["Ventilateur", "fan", "Vitesse et mode"], pi: ["Les Pi", "server", "Chaque Pi en détail"], astuce: ["À savoir", "lightbulb", "Le saviez-vous, bilan de l'année"],
};
export const SANS_ECRAN = ["outils"];        // l'écran d'affichage n'ouvre pas les pages de l'interface : cette tuile n'y est pas dessinée
const ORIGINE = {
  tel: "maintenant:g tour:g aujourdhui:g raccourcis:g niveau:p donnees:p postit:g minuteurs:g outils:g modes:g routines:g stockage:p reseau:p apps:p ventilo:p astuce:g pi:non",
  pc: "tour:g maintenant:g aujourdhui:p raccourcis:g niveau:g donnees:g postit:g minuteurs:g routines:g outils:g modes:g stockage:p reseau:p apps:p ventilo:p astuce:g pi:non",
  ecran: "tour:g maintenant:g aujourdhui:p raccourcis:g niveau:p donnees:p postit:g minuteurs:g stockage:p reseau:p apps:p ventilo:p outils:g modes:g routines:g astuce:g pi:non",
};
/** tuile -> [largeur, hauteur] en petite, puis en large, sur douze colonnes. */
const MESURES = {
  maintenant: [[3, 2], [4, 2]], tour: [[4, 3], [5, 4]], aujourdhui: [[3, 2], [4, 3]], raccourcis: [[4, 2], [7, 2]], niveau: [[2, 1], [4, 1]], donnees: [[3, 1], [5, 1]], postit: [[4, 1], [7, 1]],
  minuteurs: [[6, 1], [12, 1]], modes: [[6, 2], [12, 2]], routines: [[4, 1], [12, 1]], outils: [[6, 2], [12, 2]], stockage: [[3, 2], [4, 2]], reseau: [[3, 2], [4, 2]], apps: [[3, 2], [4, 2]], ventilo: [[3, 2], [4, 2]],
  pi: [[6, 2], [12, 2]], astuce: [[6, 1], [12, 1]],
};
const BASSES = ["stockage", "reseau", "apps", "ventilo"];      // écran de hauteur moyenne (1280 × 800) : petites, elles tiennent sur un rang
const ETROITES = ["niveau", "donnees", "stockage", "reseau", "apps", "ventilo"];      // au téléphone, deux petites tiennent côte à côte

export const genre = () => (S.affichage || session.auth?.ecran === true ? "ecran" : window.innerWidth <= 760 ? "tel" : "pc");
/** Les tuiles à dessiner ici, dans l'ordre. `absentes` : celles qui n'ont rien à montrer (tuiles.js). */
export const visibles = (g = genre(), absentes = []) => disposition(g).filter(([id, t]) => t !== "non" && !absentes.includes(id) && !(S.affichage && SANS_ECRAN.includes(id)));

// ------------------------------------------------------------------------------------------------ la liste
const lireListe = (s) => String(s || "").split(" ").map((x) => x.split(":"));
export const origine = (g) => lireListe(ORIGINE[g]);
const brouillon = {};                        // appareil -> liste pas encore confirmée par la tour
/** Une liste reçue, revérifiée ; une tuile qu'elle ne nomme pas (plus récente) prend sa place d'origine, à la fin. */
function propre(l, g) {
  const vues = new Set(), base = origine(g);
  const out = l.filter(([id, t]) => Object.hasOwn(TUILES, id) && ["p", "g", "non"].includes(t) && !vues.has(id) && vues.add(id));
  return [...out, ...base.filter(([id]) => !vues.has(id))];
}
export function disposition(g = genre(), e = S.etat) {
  if (brouillon[g]) return brouillon[g];
  const s = e?.accueil?.[g];
  return typeof s === "string" ? propre(lireListe(s), g) : origine(g);
}
const texteDe = (l) => l.map((x) => x.join(":")).join(" ");
const pareilles = (a, b) => texteDe(a) === texteDe(b);

// ------------------------------------------------------------------------------------------------ la grille
export function mesure(id, taille, cols, bas = false, defile = false) {
  if (cols === 2) return [taille === "p" && ETROITES.includes(id) ? 1 : 2, 1];
  const [w, h0] = MESURES[id][taille === "p" ? 0 : 1], h = bas && taille === "p" && BASSES.includes(id) ? 1 : h0;
  if (defile && cols === 12 && id === "postit" && taille === "g") return [12, h];      // PC : sa hauteur varie trop pour des voisines
  return cols === 12 ? [w, h] : [w <= 2 ? 2 : w <= 4 ? 3 : cols, h];
}
/** Chaque tuile à la première place libre, dans l'ordre ; puis les trous sont comblés : une tuile s'élargit, ou descend. `rangs` : la hauteur
    à ne pas dépasser (écran de la tour) ; ce qui n'y tient pas est rendu dans `hors`. */
export function placer(liste, cols, rangs = 999) {
  const bas = rangs === 7;
  const pris = [], places = [], hors = [];
  const libre = (c, r, w, h) => { for (let y = r; y < r + h; y++) for (let x = c; x < c + w; x++) if (pris[y]?.[x]) return false; return true; };
  const occuper = (c, r, w, h) => { for (let y = r; y < r + h; y++) { pris[y] ||= []; for (let x = c; x < c + w; x++) pris[y][x] = true; } };
  for (const [id, t] of liste) {
    if (t === "non") continue;
    const [w, h] = mesure(id, t, cols, bas, rangs === 999);
    let ou = null;
    for (let r = 0; r + h <= rangs && r < 200 && !ou; r++) for (let c = 0; c + w <= cols && !ou; c++) if (libre(c, r, w, h)) ou = [c, r];
    if (!ou) { hors.push(id); continue; }
    occuper(...ou, w, h);
    places.push({ id, t, c: ou[0], r: ou[1], w, h });
  }
  const fin = Math.max(0, ...places.map((p) => p.r + p.h));
  for (const p of places) while (p.c + p.w < cols && libre(p.c + p.w, p.r, 1, p.h)) { occuper(p.c + p.w, p.r, 1, p.h); p.w += 1; }
  for (const p of places) while (p.c > 0 && libre(p.c - 1, p.r, 1, p.h)) { p.c -= 1; occuper(p.c, p.r, 1, p.h); p.w += 1; }
  for (const p of places) while (p.r + p.h < fin && libre(p.c, p.r + p.h, p.w, 1)) { occuper(p.c, p.r + p.h, p.w, 1); p.h += 1; }
  return { places, hors, rangs: fin };
}
export const rangsEcran = (haut = window.innerHeight) => (haut <= 640 ? 6 : haut <= 860 ? 7 : 8);

// ------------------------------------------------------------------------------------------------ garder
let minuterie = null;
const aEnvoyer = new Set();
function changer(g, l) {
  brouillon[g] = l;
  aEnvoyer.add(g);
  clearTimeout(minuterie);
  minuterie = setTimeout(envoyer, 600);
  rendre();
}
async function envoyer() {
  clearTimeout(minuterie);
  for (const g of [...aEnvoyer]) {
    aEnvoyer.delete(g);
    const l = brouillon[g];
    if (!l) continue;
    try {
      const r = await agir("/api/accueil", pareilles(l, origine(g)) ? { appareil: g, origine: true } : { appareil: g, tuiles: l });
      if (S.etat && r && "accueil" in r) S.etat.accueil = r.accueil;
    } catch (e) { if (e?.code !== "annule") toast(e?.message || "La disposition n'a pas été gardée.", "erreur"); }
    if (brouillon[g] === l) delete brouillon[g];
    rendre();
  }
}

// ------------------------------------------------------------------------------------------------ le dialogue
const OUBLI_MS = 120000;                     // sur l'écran de la tour, un dialogue oublié se referme
export function ouvrirArranger() {
  if (dialogues.some((d) => d.arranger) || invites().restreint) return;
  let glisse = null, touche = Date.now();
  const d = { g: genre() };
  const choix = !(session.auth?.ecran === true || S.affichage);      // l'écran de la tour n'arrange que lui
  const lignes = () => [...document.querySelectorAll(".arr-liste > li")];
  const liste = () => glisse?.l || disposition(d.g);
  const prendre = (ev) => {
    touche = Date.now();
    const p = ev.target.closest?.(".arr-poignee");
    if (!p || glisse) return;
    ev.preventDefault();
    glisse = { id: p.dataset.id, l: disposition(d.g).slice(), doigt: ev.pointerId };
    rendre();
  };
  const bouger = (ev) => {
    if (!glisse || ev.pointerId !== glisse.doigt) return;
    ev.preventDefault();
    const l = lignes(), k = l.findIndex((x) => ev.clientY < x.getBoundingClientRect().bottom), vers = k < 0 ? l.length - 1 : k, de = glisse.l.findIndex(([i]) => i === glisse.id);
    if (vers !== de && de >= 0) { const [x] = glisse.l.splice(de, 1); glisse.l.splice(vers, 0, x); rendre(); }
  };
  const lacher = (ev) => {
    if (!glisse || ev.pointerId !== glisse.doigt) return;
    const l = glisse.l;
    glisse = null;
    if (ev.type === "pointerup" && !pareilles(l, disposition(d.g))) changer(d.g, l);
    rendre();
  };
  const ecoutes = [["pointerdown", prendre], ["pointermove", bouger], ["pointerup", lacher], ["pointercancel", lacher]];
  ecoutes.forEach(([t, f]) => document.addEventListener(t, f, { capture: true, passive: false }));
  const garde = setInterval(() => { if (S.affichage && Date.now() - touche > OUBLI_MS) dlg.fermer(); }, 5000);
  /** A75-02 : une ligne déplacée perd le focus ; on le rend au même bouton (à l'autre sens si celui-ci vient de se griser). */
  const garderFocus = (action, id, plus = "") => requestAnimationFrame(() => setTimeout(() => {
    const b = (p) => document.querySelector(`.dlg-arranger [data-action="${action}"][data-id="${id}"]${p}`), x = b(plus);
    (x && !x.disabled ? x : b(":not(:disabled)"))?.focus({ preventScroll: false });
  }, 0));
  const dlg = ouvrir({
    arranger: true, classe: "dlg-arranger haut",
    surFermer: () => { clearInterval(garde); ecoutes.forEach(([t, f]) => document.removeEventListener(t, f, { capture: true })); if (aEnvoyer.size) envoyer(); },
    rendu: () => {
      const l = liste(), hors = d.g === "ecran" && S.affichage ? placer(visibles(d.g), 12, rangsEcran()).hors.concat(SANS_ECRAN) : [];
      const nom = APPAREILS.find(([a]) => a === d.g)[1].toLowerCase();
      return `${enteteDialogue("Arranger l'accueil", { icone: "layout-dashboard", sous: d.g === "ecran" ? "L'écran de la tour." : `Cette disposition vaut pour le ${esc(d.g === "pc" ? "PC" : nom)}.` })}
      <div class="dlg-corps">
        ${choix ? `<div class="segments arr-appareils" role="radiogroup" aria-label="Appareil">${APPAREILS.map(([a, n, i]) => `<button type="button" role="radio" aria-checked="${a === d.g}" class="${a === d.g ? "actif" : ""}" data-action="arr-appareil" data-g="${a}">${ic(i)}<span>${n}</span></button>`).join("")}</div>` : ""}
        <ul class="arr-liste${glisse ? " en-main" : ""}">${l.map(([id, t], k) => { const [n, i, quoi] = TUILES[id], non = t === "non"; return `<li class="${glisse?.id === id ? "pris" : ""}${non ? " masquee" : ""}" data-cle="arr-${id}">
          <span class="arr-poignee" data-id="${id}" aria-hidden="true">${ic("poignee")}</span>${ic(i)}<span class="arr-txt"><b>${esc(n)}</b><small>${non && id === "maintenant" && d.g !== "ecran" ? "Un minuteur en cours n'y sera plus affiché ; sa sonnerie passe toujours." : non || !hors.includes(id) ? esc(quoi) : SANS_ECRAN.includes(id) ? "Seulement dans l'interface complète." : "Ne tient pas ici : monte-la, ou masque une autre tuile."}</small></span>
          <span class="arr-boutons"><span class="arr-taille" role="group" aria-label="Taille de ${esc(n)}">${[["p", "Petite"], ["g", "Large"]].map(([v, x]) => `<button type="button" class="${t === v ? "actif" : ""}" aria-pressed="${t === v}" data-action="arr-taille" data-id="${id}" data-t="${v}"${non ? " disabled" : ""}>${x}</button>`).join("")}</span>
          <button type="button" class="btn rond discret" data-action="arr-bouger" data-id="${id}" data-d="-1" aria-label="Monter ${esc(n)}"${k ? "" : " disabled"}>${ic("arrow-up")}</button>
          <button type="button" class="btn rond discret" data-action="arr-bouger" data-id="${id}" data-d="1" aria-label="Descendre ${esc(n)}"${k < l.length - 1 ? "" : " disabled"}>${ic("arrow-down")}</button>
          <button type="button" class="btn rond discret arr-voir" data-action="arr-voir" data-id="${id}" aria-pressed="${!non}" aria-label="${non ? "Afficher" : "Masquer"} ${esc(n)}">${ic(non ? "eye-off" : "eye")}</button></span></li>`; }).join("")}</ul>
        <p class="note-fine">${ic("info")}Les alertes, « À regarder », les rappels, les sonneries et les messages passent toujours devant, même si tu masques tout.</p>
      </div>
      <footer class="dlg-pied">${btn("arr-origine", "Remettre d'origine", { icone: "rotate-ccw", classe: "discret", off: pareilles(l, origine(d.g)) })}${btn("fermer", "Terminé", { classe: "plein" })}</footer>`;
    },
    actions: {
      "arr-appareil"({ g }) { if (ORIGINE[g]) d.g = g; },
      "arr-bouger"({ id, d: sens }) { const l = disposition(d.g).slice(), k = l.findIndex(([i]) => i === id), v = k + Number(sens); if (k < 0 || v < 0 || v >= l.length) return; const [x] = l.splice(k, 1); l.splice(v, 0, x); changer(d.g, l); garderFocus("arr-bouger", id, `[data-d="${Number(sens)}"]`); },
      "arr-taille"({ id, t }) { if (t === "p" || t === "g") changer(d.g, disposition(d.g).map((x) => (x[0] === id && x[1] !== "non" ? [id, t] : x))); garderFocus("arr-taille", id, `[data-t="${t}"]`); },
      "arr-voir"({ id }) { changer(d.g, disposition(d.g).map((x) => (x[0] !== id ? x : [id, x[1] !== "non" ? "non" : (origine(d.g).find(([i]) => i === id)[1].replace("non", "g"))]))); garderFocus("arr-voir", id); },
      async "arr-origine"() {
        if (await confirmer({ titre: "Remettre d'origine ?", texte: "Les tuiles reprennent leur place, leur taille et leur ordre du départ. Tes favoris, post-it et minuteurs ne changent pas.", libelle: "Remettre", icone: "rotate-ccw" })) changer(d.g, origine(d.g));
      },
    },
  });
}
export const actionsDisposition = { "accueil-arranger"() { ouvrirArranger(); } };

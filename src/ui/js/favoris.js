// Favoris épinglés (1.0.74) : lire, épingler, ranger, dessiner un bouton, le rejouer. Contrat : ydz/favoris.py (GET/POST /api/favoris).
//
// ---------------------------------------------------------------------------------------------------------------- L'API, pour la suite
//   lire()                       les favoris connus, dans l'ordre : [{ id, type, ref, nom, icone, permis, absent, raison, court }] (copie)
//   charger()                    les relit sur la tour ; suivreEtat(e) le fait tout seul quand la révision de l'état change
//   estEpingle(type, ref)        l'identifiant du favori, ou null
//   epingler(type, ref)          Promise ; retirer(id) Promise ; basculer(type, ref) Promise : l'un ou l'autre
//   ordonner(ids)                Promise : le nouvel ordre, tous les identifiants
//   lancer(id)                   rejoue l'action, par sa route ordinaire
//   bouton(f, { classe })        le HTML d'un bouton (à mettre dans une page rendue : ses actions sont globales)
//   etoile(type, ref, nom)       le HTML d'une étoile « épingler / retirer »
//   barre()                      la barre de favoris des pages (colonne sur PC, rangée sur téléphone) ; "" sans favori ou devant des invités. Sur l'accueil,
//                                c'est la tuile « Raccourcis » (tuiles.js)
//   ouvrirFavoris()              le dialogue où on les range et les retire
//   PAGES, ACTIONS, MAX          les listes fermées (les mêmes que le démon)
// Types : page, app, routine, minuteur, playlist, action. Tout texte venu de la tour est échappé ici ; un favori n'a jamais d'adresse à lui.
//
// UN FAVORI NE DONNE AUCUN DROIT : il fait ce que ferait le bouton d'origine, avec le niveau de celui qui appuie. Un téléphone verrouillé se
// voit demander le code ; l'écran de la tour sans code ne lance pas une routine qui n'est pas marquée pour lui, et le bouton le dit.
import { esc, ic } from "./outils.js";
import { S, btn, dialogues, enteteDialogue, ouvrir, rendre, toast } from "./noyau.js";
import { agir, lireMuet, session } from "./api.js";
import { invites, visiter } from "./ecran.js";
import { actionsTableau } from "./tableau.js";
import { commanderMusique, jouerPlaylist, lireLesTitres } from "./musique.js";
import { ouvrirMode } from "./vues/donnees.js";

export const MAX = 12;
/** référence -> [nom, icône, page de l'écran de la tour (rien : elle ne s'ouvre pas sur lui)] */
export const PAGES = {
  accueil: ["Accueil", "house", ""], apps: ["Apps", "layout-grid"], "apps/sante": ["Santé des apps", "heart-pulse"], stockage: ["Stockage", "hard-drive"], reseau: ["Réseau", "network"],
  historique: ["Historique", "activity"], "labo/pi": ["Labo", "server"], "labo/maison": ["Carte de la maison", "house"], "labo/sondes": ["Sondes", "radio-tower"], "labo/securite": ["Bilan de sécurité", "shield-check"],
  agents: ["Agents", "bot"], iphone: ["iPhone", "smartphone"], terminal: ["Terminal", "terminal"], routines: ["Routines", "workflow", "routines"], ecran: ["Écran de la tour", "tv"],
  "quotidien/courses": ["Courses", "shopping-basket", "courses"], "quotidien/pomodoro": ["Pomodoro", "timer", "pomodoro"], "quotidien/dates": ["Dates", "cake"], "quotidien/meteo": ["Météo", "cloud-sun"],
  "jeux/serveur": ["Serveurs de jeu", "gamepad-2", "jeux"], "scene/chat": ["Le chat", "heart"], "scene/missions": ["Missions", "clipboard-list"], "scene/jeux": ["Mini-jeux", "joystick", "detente"],
  rapport: ["Rapport du mois", "chart-column"], alertes: ["Alertes", "bell"], sante: ["Santé du Pi", "heart-pulse"], "sante/agenda": ["Agenda de la tour", "calendar"], reglages: ["Réglages", "settings"],
  "reglages/musique": ["Musique", "music"], "reglages/apparence": ["Apparence", "palette"], "reglages/sauvegarde": ["Sauvegarde", "hard-drive-upload"], "reglages/donnees": ["Données 4G", "signal"],
};
const veilleuse = async (corps) => { const r = await agir("/api/ecran-vivant", corps); if (S.etat && r) S.etat.ecran_vivant = r; };
/** référence -> [nom, icône, ce que ça fait] */
export const ACTIONS = {
  "musique-lecture": ["Lancer la musique", "play", () => commanderMusique("lecture")], "musique-pause": ["Couper la musique", "pause", () => commanderMusique("pause")],
  "musique-suivant": ["Morceau suivant", "skip-forward", () => commanderMusique("suivant")], flash: ["Lire les titres", "newspaper", () => lireLesTitres()],
  veilleuse: ["Veilleuse", "lightbulb", () => veilleuse({ action: "veilleuse" })], "veilleuse-eteindre": ["Éteindre la veilleuse", "moon", () => veilleuse({ action: "veilleuse_arreter" })],
  "mode-normal": ["Mode normal", "sun", () => ouvrirMode("normal")], "mode-nuit": ["Mode Nuit", "moon", () => ouvrirMode("nuit")], "mode-absent": ["Mode Absent", "door-open", () => ouvrirMode("absent")],
  "mode-cinema": ["Mode Cinéma", "clapperboard", () => ouvrirMode("cinema")], "mode-travail": ["Mode Travail", "laptop", () => ouvrirMode("travail")],
};
export const NOMS_TYPES = { page: "Page", app: "App", routine: "Routine", minuteur: "Minuteur", playlist: "Playlist", action: "Action" };
const RE_ID = /^[0-9a-f]{8}$/, RE_REF = /^[a-z0-9/-]{1,40}$/;

// ------------------------------------------------------------------------------------------------ données
const F = { l: [], rev: null, enCours: null };
function recevoir(r) {
  if (!r || !Array.isArray(r.favoris)) return;
  const vus = new Set();
  F.l = r.favoris.filter((f) => f && RE_ID.test(f.id) && !vus.has(f.id) && vus.add(f.id) && NOMS_TYPES[f.type] && (RE_REF.test(f.ref || "") || (f.ref === "" && f.type === "routine" && f.permis === false)) && (f.type !== "page" || Object.hasOwn(PAGES, f.ref)) && (f.type !== "action" || Object.hasOwn(ACTIONS, f.ref))).slice(0, MAX);
  F.rev = typeof r.rev === "string" ? r.rev : null;
}
const permisLire = () => !invites().restreint && (session.demo || session.auth?.connecte || session.auth?.local);
export function charger() {
  if (!permisLire()) return Promise.resolve();
  F.enCours ||= lireMuet("/api/favoris").then(recevoir, () => {}).finally(() => { F.enCours = null; rendre(); });
  return F.enCours;
}
/** main.js, à chaque état : `e.favoris` est une révision (null : aucun favori, rien à lire). */
export function suivreEtat(e) {
  if (e?.invites?.restreint) { F.l = []; F.rev = null; return; }
  if (e?.favoris === undefined) return;
  if (e.favoris === null) { F.l = []; F.rev = null; } else if (e.favoris !== F.rev && !F.enCours) charger();
}
/** Ce que le bouton montre, vu d'ici : le nom, l'icône, et si on peut l'appuyer. */
function vuIci(f) {
  const [nom, icone] = f.type === "page" ? PAGES[f.ref] : f.type === "action" ? ACTIONS[f.ref] : [String(f.nom || "Disparu").slice(0, 60), String(f.icone || "star").slice(0, 40)];
  const x = { id: f.id, type: f.type, ref: f.ref, nom, icone: /^[a-z0-9-]+$/.test(icone) ? icone : "star", permis: f.permis === true, absent: f.absent === true, raison: String(f.raison || "").slice(0, 160), court: "" };
  if (x.absent) x.court = "Disparu";
  else if (!x.permis) x.court = "Code demandé";
  else if (S.affichage && (f.type === "app" || (f.type === "page" && PAGES[f.ref][2] === undefined) || /^mode-(?!normal)/.test(f.type === "action" ? f.ref : ""))) {
    x.permis = false; x.court = "Téléphone"; x.raison = "Ce favori ne s'ouvre pas sur cet écran.";
  }
  return x;
}
export const lire = () => F.l.map(vuIci);
export const estEpingle = (type, ref) => F.l.find((f) => f.type === type && f.ref === ref)?.id || null;
async function envoyer(corps) { const r = await agir("/api/favoris", corps); recevoir(r); rendre(); return r; }
export async function epingler(type, ref) { await envoyer({ action: "epingler", type, ref }); }
export async function retirer(id) { try { await envoyer({ action: "retirer", id }); } catch (e) { if (e?.code !== "inconnu_id") throw e; await charger(); } }
export async function basculer(type, ref) {
  const id = estEpingle(type, ref);
  if (id) { await retirer(id); toast("Retiré des favoris."); } else { await epingler(type, ref); toast("Épinglé dans les favoris.", "ok"); }
}
export async function ordonner(ids) {
  const avant = F.l;
  F.l = ids.map((i) => avant.find((f) => f.id === i)).filter(Boolean);      // tout de suite sous le doigt ; la tour confirme
  try { await envoyer({ action: "ordonner", ids }); } catch (e) { F.l = avant; charger(); throw e; }
}

// ------------------------------------------------------------------------------------------------ rejouer
function adresseApp(id) {
  for (const n of S.etat?.noeuds || []) for (const a of n.apps || []) if (a?.id === id) { const u = a.url_https || a.url || ""; if (/^https?:\/\//i.test(u)) return u; }
  return null;
}
export async function lancer(id) {
  const f = lire().find((x) => x.id === id);
  if (!f) return;
  if (!f.permis) { toast(f.raison, "info", 6000); return; }
  if (f.type === "page") {
    if (S.affichage) { if (PAGES[f.ref][2] !== undefined) visiter(PAGES[f.ref][2] || null); } else location.hash = `#/${f.ref}`;
  } else if (f.type === "app") {
    const u = adresseApp(f.ref);
    if (u) window.open(u, "_blank", "noopener"); else location.hash = `#/apps/${f.ref}`;
  } else if (f.type === "routine") {
    const cours = (S.etat?.routines?.ecran || []).some((r) => r?.id === f.ref && r.en_cours === true);
    const r = await agir("/api/routines", { action: cours ? "arreter" : "lancer", id: f.ref });
    toast(typeof r.texte === "string" ? r.texte.slice(0, 200) : "C'est fait.", "ok");
  } else if (f.type === "minuteur") await actionsTableau["tb-lancer"]({ id: f.ref });
  else if (f.type === "playlist") await jouerPlaylist(f.ref);
  else await ACTIONS[f.ref][2]();
}

// ------------------------------------------------------------------------------------------------ dessin
export const bouton = (f, { classe = "" } = {}) => `<button type="button" class="favori ${classe}${f.permis ? "" : " non"}" data-action="favori-lancer" data-id="${f.id}" data-cle="fav-${f.id}" title="${esc(f.permis ? f.nom : f.raison)}"${f.permis ? "" : ` aria-label="${esc(`${f.nom} : ${f.raison}`)}"`}>
  ${ic(f.icone)}<span>${esc(f.nom)}</span>${f.court ? `<small>${esc(f.court)}</small>` : ""}</button>`;
export function etoile(type, ref, nom) {
  const oui = Boolean(estEpingle(type, ref));
  return `<button type="button" class="favori-etoile${oui ? " actif" : ""}" data-action="favori-basculer" data-t="${esc(type)}" data-r="${esc(ref)}" aria-pressed="${oui}" aria-label="${oui ? "Retirer" : "Épingler"} ${esc(nom)}" title="${oui ? "Retirer des favoris" : "Épingler dans les favoris"}">${ic("star")}</button>`;
}
export function barre() {
  const l = invites().restreint ? [] : lire();
  if (!l.length) return "";
  return `<nav class="favoris-barre fb-app n${l.length}" data-cle="favoris-app" aria-label="Favoris">${l.map((f) => bouton(f)).join("")}
    <button type="button" class="favori ranger" data-action="favoris-ouvrir" data-cle="fav-ranger" aria-label="Ranger les favoris" title="Ranger les favoris">${ic("sliders-horizontal")}<span>Ranger</span></button></nav>`;
}

/** Ranger : glisser la poignée, au doigt ou à la souris ; les flèches font pareil au clavier. */
export function ouvrirFavoris() {
  if (S.affichage) return;                   // A75-01 : l'écran de la tour, sans code, ne touche pas aux favoris de tous les appareils
  if (dialogues.some((d) => d.favoris)) return;
  let glisse = null;
  const ordre = () => (glisse ? glisse.ids : F.l.map((f) => f.id));
  const lignes = () => [...document.querySelectorAll(".fav-liste > li")];
  const prendre = (ev) => {
    const p = ev.target.closest?.(".fav-poignee");
    if (!p || glisse) return;
    ev.preventDefault();
    glisse = { id: p.dataset.id, ids: F.l.map((f) => f.id), doigt: ev.pointerId };
    rendre();
  };
  const bouger = (ev) => {
    if (!glisse || ev.pointerId !== glisse.doigt) return;
    ev.preventDefault();
    const l = lignes(), k = l.findIndex((x) => { const r = x.getBoundingClientRect(); return ev.clientY < r.bottom; }), vers = k < 0 ? l.length - 1 : k, de = glisse.ids.indexOf(glisse.id);
    if (vers !== de && de >= 0) { glisse.ids.splice(de, 1); glisse.ids.splice(vers, 0, glisse.id); rendre(); }
  };
  const lacher = (ev) => {
    if (!glisse || (ev.pointerId !== undefined && ev.pointerId !== glisse.doigt)) return;
    const ids = glisse.ids, change = ev.type === "pointerup" && ids.join() !== F.l.map((f) => f.id).join();
    glisse = null;
    if (change) ordonner(ids).catch((e) => toast(e?.message || "L'ordre n'a pas été gardé.", "erreur"));
    rendre();
  };
  const ecoutes = [["pointerdown", prendre], ["pointermove", bouger], ["pointerup", lacher], ["pointercancel", lacher]];
  ecoutes.forEach(([t, f]) => document.addEventListener(t, f, { capture: true, passive: false }));
  ouvrir({
    favoris: true, classe: "dlg-favoris",
    surFermer: () => ecoutes.forEach(([t, f]) => document.removeEventListener(t, f, { capture: true })),
    rendu: () => {
      const l = lire(), par = Object.fromEntries(l.map((f) => [f.id, f])), ids = ordre().filter((i) => par[i]);
      return `${enteteDialogue("Favoris", { icone: "star", sous: `${l.length} sur ${MAX}, les mêmes sur tous tes appareils.` })}
      <div class="dlg-corps">${ids.length ? `<ul class="fav-liste${glisse ? " en-main" : ""}">${ids.map((i, k) => { const f = par[i]; return `<li class="${glisse?.id === i ? "pris" : ""}" data-cle="fl-${i}">
          <span class="fav-poignee" data-id="${i}" aria-hidden="true">${ic("poignee")}</span>${ic(f.icone)}<span class="fav-txt"><b>${esc(f.nom)}</b><small>${esc(NOMS_TYPES[f.type])}${f.permis ? "" : ` · ${esc(f.raison)}`}</small></span>
          <button type="button" class="btn rond discret" data-action="fav-bouger" data-id="${i}" data-d="-1" aria-label="Monter ${esc(f.nom)}"${k ? "" : " disabled"}>${ic("arrow-up")}</button>
          <button type="button" class="btn rond discret" data-action="fav-bouger" data-id="${i}" data-d="1" aria-label="Descendre ${esc(f.nom)}"${k < ids.length - 1 ? "" : " disabled"}>${ic("arrow-down")}</button>
          <button type="button" class="btn rond discret" data-action="fav-retirer" data-id="${i}" aria-label="Retirer ${esc(f.nom)}">${ic("x")}</button></li>`; }).join("")}</ul>`
        : `<div class="vide">${ic("star")}<h3>Aucun favori</h3><p>Ouvre la recherche et touche l'étoile d'une page, d'une app, d'une routine, d'un minuteur ou d'une action.</p></div>`}</div>
      <footer class="dlg-pied">${btn("fav-chercher", "Ajouter depuis la recherche", { icone: "search", classe: "discret" })}${btn("fermer", "Terminé", { classe: "plein" })}</footer>`;
    },
    actions: {
      "fav-bouger"({ id, d }) { const ids = ordre().slice(), k = ids.indexOf(id), v = k + Number(d); if (k < 0 || v < 0 || v >= ids.length) return undefined; ids.splice(k, 1); ids.splice(v, 0, id); return ordonner(ids); },
      "fav-retirer"({ id }) { return retirer(id); },
      async "fav-chercher"() { this.fermer(); (await import("./palette.js")).ouvrirPalette(); },
    },
  });
}
export const actionsFavoris = {
  "favori-lancer"({ id }) { return lancer(id); },      // 1.0.75 : « favori » était aussi l'étoile du catalogue : sur la page Apps, la barre ne lançait rien
  "favori-basculer"({ t, r }) { return NOMS_TYPES[t] && RE_REF.test(r || "") ? basculer(t, r) : undefined; },
  "favoris-ouvrir"() { ouvrirFavoris(); },
};

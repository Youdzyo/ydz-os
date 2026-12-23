// La page d'un invité (1.0.73) : seulement les droits que son code lui donne (ydz/codes_invites.py). Elle vit À LA PLACE de l'écran de verrouillage :
// ni l'interface, ni ses données ne sont chargées. Son jeton n'ouvre que /api/invite/*.
import { esc, ic, duree } from "./outils.js";
import { btn, champ, pave, rendre, toast } from "./noyau.js";

const CLE = "ydz_invite", CHIFFRES = 8;
const fini = (v) => typeof v === "number" && Number.isFinite(v);
export const donnees = { pin: "", erreur: "", secoue: 0, attente: 0, texte: "", minutes: 10, volume: undefined };
const I = { mode: null, jeton: null, etat: null, rythme: null };      // mode : null (page fermée), « code » (le pavé), « page »

const memoire = { lire() { try { return sessionStorage.getItem(CLE); } catch { return null; } }, poser(v) { try { if (v) sessionStorage.setItem(CLE, v); else sessionStorage.removeItem(CLE); } catch { /* sans stockage */ } } };
export const actif = () => I.mode !== null;

async function demander(methode, chemin, corps) {
  const entetes = { "Content-Type": "application/json" };
  if (I.jeton) entetes.Authorization = `Bearer ${I.jeton}`;
  let rep, j;
  try {
    rep = await fetch(`api/invite/${chemin}`, { method: methode, headers: entetes, cache: "no-store", body: corps ? JSON.stringify(corps) : undefined });
    j = await rep.json();
  } catch { throw Object.assign(new Error("La tour ne répond pas."), { code: "reseau" }); }
  if (!rep.ok) throw Object.assign(new Error(j.erreur || "Erreur."), { code: j.code, attente: j.attente_s });
  return j;
}
function finir(message) {
  clearInterval(I.rythme);
  Object.assign(I, { mode: null, jeton: null, etat: null });
  Object.assign(donnees, { pin: "", erreur: "", texte: "", volume: undefined });
  memoire.poser(null);
  if (message) toast(message, "info");
  rendre();
}
async function relire() {
  if (I.mode !== "page" || document.hidden) return;
  try { I.etat = await demander("GET", "etat"); } catch (e) { if (e.code === "invite_requis") { finir("Ton accès est terminé."); return; } }
  rendre();
}
async function ouvrirPage(jeton) {
  I.jeton = jeton;
  I.etat = await demander("GET", "etat");
  I.mode = "page";
  memoire.poser(jeton);
  clearInterval(I.rythme);
  I.rythme = setInterval(relire, 10000);
}

export function ouvrir() { I.mode = "code"; Object.assign(donnees, { pin: "", erreur: "", attente: 0 }); }
/** Au chargement : l'invité avait déjà donné son code dans cet onglet. */
export function reprendre() { const j = memoire.lire(); if (j) ouvrirPage(j).catch(() => finir()).finally(rendre); }

async function valider(code) {
  try {
    const r = await demander("POST", "connexion", { code });
    await ouvrirPage(r.jeton);
    donnees.pin = "";
  } catch (e) {
    Object.assign(donnees, { pin: "", secoue: Date.now(), erreur: e.message, attente: Math.ceil(e.attente || 0) });
    if (donnees.attente) { const t = setInterval(() => { donnees.attente--; if (donnees.attente <= 0) { clearInterval(t); donnees.erreur = ""; } rendre(); }, 1000); }
  }
  rendre();
}
async function agir(corps) {
  try { const r = await demander("POST", "action", corps); I.etat = r; toast(r.texte, "ok"); return true; }
  catch (e) { if (e.code === "invite_requis") finir("Ton accès est terminé."); else toast(e.message, "erreur"); return false; }
}

const carte = (cle, icone, titre, corps) => `<section class="carte bloc" data-cle="iv-${cle}"><h2 class="bloc-titre">${ic(icone)}${titre}</h2>${corps}</section>`;
function page() {
  const e = I.etat || {}, reste = fini(e.fin) ? e.fin - Date.now() / 1000 : 0, blocs = [];
  if (e.accueil) {
    const m = e.accueil.meteo;
    blocs.push(`<section class="carte bloc iv-accueil" data-cle="iv-accueil"><time>${new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}</time>
      ${m ? `<p>${ic(m.icone || "cloud")}<b>${fini(m.temp) ? `${Math.round(m.temp)}°` : ""}</b><span>${esc(m.texte)}</span></p>` : ""}<p><i class="lb-point ${e.accueil.tout_va_bien ? "ok" : "warn"}"></i><span>${e.accueil.tout_va_bien ? "La tour va bien" : "La tour a un souci"}</span></p></section>`);
  }
  if (e.musique) {
    const v = donnees.volume ?? Math.min(e.musique.volume, e.musique.volume_max);
    blocs.push(carte("musique", "music", "Musique", `<div class="iv-musique">${btn("iv-musique", e.musique.allumee ? "Pause" : "Lecture", { icone: e.musique.allumee ? "pause" : "play", classe: "plein", d: { c: e.musique.allumee ? "pause" : "lecture" } })}${btn("iv-musique", "Suivant", { icone: "skip-forward", d: { c: "suivant" } })}</div>
      <div class="glissiere">${ic("volume-1", "pale")}<input type="range" min="0" max="${e.musique.volume_max}" step="5" value="${v}" data-champ="volume" data-rendre data-fin="iv-volume" style="--p:${Math.round((100 * v) / e.musique.volume_max)}%" aria-label="Volume"><b>${v}</b></div>
      ${e.musique.ecran ? "" : `<p class="note-fine">${ic("info")}L'écran de la tour est éteint : rien ne joue pour l'instant.</p>`}`));
  }
  if (Array.isArray(e.bornes_minuteur)) {
    const m = e.minuteur, r = m ? Math.max(0, Math.round(m.fin - Date.now() / 1000)) : 0;
    blocs.push(carte("minuteur", "timer", "Minuteur", m ? `<div class="iv-compte"><b>${Math.floor(r / 60)}:${String(r % 60).padStart(2, "0")}</b>${btn("iv-arreter", "Arrêter", { icone: "x" })}</div>`
      : `<div class="rt-choix">${[3, 5, 10, 15, 30, 60].map((n) => `<button type="button" class="${n === donnees.minutes ? "actif" : ""}" data-action="iv-minutes" data-n="${n}">${n} min</button>`).join("")}</div><div class="actions">${btn("iv-lancer", "Lancer", { icone: "play", classe: "plein" })}</div>`));
  }
  if (e.message) {
    blocs.push(carte("message", "message-square", "Un mot sur l'écran", `<div class="iv-mot">${champ("texte", donnees.texte, { placeholder: "Salut tout le monde !", max: e.message.max, label: "Message", entree: "iv-envoyer", rendre: true })}${btn("iv-envoyer", "Envoyer", { icone: "send", classe: "plein", off: !donnees.texte.trim() || e.message.attente_s > 0 })}</div>${e.message.attente_s > 0 ? `<p class="note-fine">${ic("clock")}Le prochain dans moins d'une minute.</p>` : ""}`));
  }
  if (Array.isArray(e.jeux)) {
    blocs.push(carte("jeu", "gamepad-2", "Rejoindre le jeu", e.jeux.length ? e.jeux.map((j) => `<div class="iv-jeu"><p><b>${esc(j.nom)}</b><span class="pastille ${j.en_ligne ? "ok" : "off"}"><i></i>${j.en_ligne ? `En marche${fini(j.joueurs) && fini(j.max) ? ` · ${j.joueurs} sur ${j.max}` : ""}` : "Éteint"}</span></p>${j.adresse ? `<code>${esc(j.adresse)}</code>` : `<small>Demande l'adresse à ton hôte.</small>`}</div>`).join("") : `<p class="texte">Aucun serveur de jeu ici.</p>`));
  }
  return `<div class="iv-page" data-cle="iv-page"><header><div><h1>Salut ${esc(e.nom || "")}</h1><p>${ic("clock")}Encore ${duree(Math.max(0, reste))}</p></div>${btn("iv-partir", "Partir", { icone: "door-open", classe: "discret" })}</header>${blocs.join("")}</div>`;
}
export function rendu() {
  if (I.mode === "page") return page();
  return `<div class="verrou-ecran" data-cle="verrou"><div class="verrou-fond" aria-hidden="true"></div><section class="verrou-carte" role="dialog" aria-modal="true" aria-label="Code d'invité">
    <div class="verrou-logo">${ic("users")}</div><h1>Code d'invité</h1><p class="verrou-sous">Les ${CHIFFRES} chiffres que ton hôte t'a donnés.</p>
    ${pave(donnees.pin, { erreur: donnees.attente > 0 ? `Trop d'essais. Réessaie dans ${donnees.attente} s.` : donnees.erreur, secoue: donnees.secoue, attente: donnees.attente > 0 ? donnees.attente : 0, minOk: CHIFFRES })}
    <button type="button" class="lien-texte iv-lien" data-action="iv-retour">J'ai le code de la tour</button></section></div>`;
}
export const actions = {
  "pin-chiffre"({ c }) { if (donnees.pin.length < CHIFFRES) { donnees.pin += c; donnees.erreur = ""; donnees.secoue = 0; } },
  "pin-effacer": () => { donnees.pin = donnees.pin.slice(0, -1); },
  "pin-ok": () => valider(donnees.pin),
  "iv-retour": () => finir(),
  async "iv-partir"() { await demander("POST", "deconnexion", {}).catch(() => {}); finir("À bientôt !"); },
  "iv-musique": ({ c }) => agir({ action: "musique", commande: c }),
  async "iv-volume"({ valeur }) { await agir({ action: "musique", volume: Number(valeur) }); donnees.volume = undefined; },
  "iv-minutes"({ n }) { donnees.minutes = Number(n); },
  "iv-lancer": () => agir({ action: "minuteur", minutes: donnees.minutes }),
  "iv-arreter": () => agir({ action: "minuteur_arreter" }),
  async "iv-envoyer"() { if (donnees.texte.trim() && await agir({ action: "message", texte: donnees.texte })) donnees.texte = ""; },
};
export function surTouche(ev) {
  if (I.mode !== "code" || donnees.attente > 0) return;
  if (/^\d$/.test(ev.key)) actions["pin-chiffre"]({ c: ev.key });
  else if (ev.key === "Backspace") actions["pin-effacer"]();
  else if (ev.key === "Enter" && donnees.pin.length === CHIFFRES) valider(donnees.pin);
  rendre();
}

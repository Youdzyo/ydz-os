// YDZ Shell — écran de verrouillage (1.0.15).
// Sur un téléphone ou un ordinateur (jamais l'écran de la tour), rien n'est affiché ni chargé tant que le code
// n'est pas saisi : le serveur refuse /api/etat avant déverrouillage (ce n'est pas qu'un flou CSS). L'écran se
// reverrouille après un temps d'inactivité (réglable, 15 min par défaut) et quand l'app reste cachée trop longtemps.
import { esc, ic } from "./outils.js";
import { S, rendre, pave, actionsPave } from "./noyau.js";
import { session, connexion, deconnexion, rafraichirAuth, noterCachee, cacheeTropLongtemps } from "./api.js";
import * as invite from "./invite.js";      // 1.0.73 : la page d'un invité (elle remplace le pavé, jamais l'interface)

const V = {
  actif: false,          // l'écran de verrouillage est-il montré ?
  pin: "",
  erreur: "",
  secoue: 0,
  attente: 0,
  ouverture: false,      // animation d'ouverture (flou -> net) en cours
  surSucces: null,       // appelé une fois déverrouillé (recharge l'état)
  surFermeture: null,    // 1.0.73 : appelé quand l'appareil se reverrouille (coupe le flux)
};

let rythme = null;
let dernierSignal = Date.now();

export const estVerrouille = () => V.actif;

// Réglages du verrou (minutes). Repris de /api/auth tant que l'état complet n'est pas chargé.
function minutesInactivite() { return (session.auth?.verrou?.inactivite_min ?? S.etat?.auth?.verrou?.inactivite_min ?? 15); }
function minutesFond() { return (session.auth?.verrou?.fond_min ?? S.etat?.auth?.verrou?.fond_min ?? 5); }

export function verrouiller(raison) {
  if ((V.actif && !V.ouverture) || session.auth?.local || session.demo && !window.YDZ_VERROU_DEMO) return;
  clearTimeout(V.minuteur);            // 1.0.73 : la session peut finir pendant l'animation d'ouverture
  V.actif = true;
  // 1.0.73 : `session.verrouille` ne repassait jamais à vrai après un premier déverrouillage : l'écran de verrouillage n'était pas dessiné quand la
  // page se reverrouillait. Et la session se ferme aussi sur la tour : recharger la page ne la rouvre plus.
  session.verrouille = true;
  if (raison !== "demarrage") { V.surFermeture?.(); deconnexion().then(rendre); }
  V.pin = "";
  V.erreur = "";
  V.ouverture = false;
  S.etat = null;                       // aucune donnée privée ne reste à l'écran
  document.documentElement.classList.add("verrouille");
  if (raison === "demarrage") invite.reprendre();
  if (rythme) clearInterval(rythme);
  rythme = setInterval(() => { if (V.attente > 0) { V.attente--; rendre(); } }, 1000);
  rafraichirAuth().then(() => { V.attente = session.auth.attente_s || 0; rendre(); }).catch(() => {});
  rendre();
}

export function definirSurDeverrouillage(fn) { V.surSucces = fn; }
export function definirSurVerrouillage(fn) { V.surFermeture = fn; }

function deverrouille() {
  V.ouverture = true;                  // flou -> net
  document.documentElement.classList.remove("verrouille");
  rendre();
  V.minuteur = setTimeout(() => {
    V.actif = false;
    V.ouverture = false;
    if (rythme) { clearInterval(rythme); rythme = null; }
    if (V.surSucces) V.surSucces();
    rendre();
  }, 420);
}

// Rendu plein écran : fond flouté + pavé PIN flottant au centre (mobile d'abord).
export function rendu() {
  if (invite.actif()) return invite.rendu();
  const pinDefini = session.auth?.pin_defini !== false;
  const titre = pinDefini ? "Tour verrouillée" : "Aucun code PIN";
  const sous = pinDefini
    ? "Entre le code pour voir et piloter la tour."
    : "Choisis d'abord un code sur l'écran de la tour (Réglages, Code PIN).";
  return `<div class="verrou-ecran${V.ouverture ? " ouvre" : ""}" data-cle="verrou">
    <div class="verrou-fond" aria-hidden="true"></div>
    <section class="verrou-carte" role="dialog" aria-modal="true" aria-label="Déverrouiller la tour">
      <div class="verrou-logo">${ic("lock")}</div>
      <h1>${titre}</h1>
      <p class="verrou-sous">${esc(sous)}</p>
      ${pinDefini ? pave(V.pin, {
        erreur: V.attente ? `Trop d'essais. Réessaie dans ${V.attente} s.` : V.erreur,
        secoue: V.secoue, attente: V.attente, minOk: 4,
      }) + `<button type="button" class="lien-texte iv-lien" data-action="invite-ouvrir">J'ai un code d'invité</button>` : `<p class="verrou-aide">${ic("info")}L'interface s'ouvrira dès qu'un code existera.</p>`}
    </section>
  </div>`;
}

async function valider(pin) {
  try {
    await connexion(pin);
    deverrouille();
  } catch (e) {
    V.pin = "";
    V.secoue = Date.now();
    if (navigator.vibrate) { try { navigator.vibrate(60); } catch { /* sans vibreur */ } }
    if (e.donnees?.attente_s) V.attente = Math.ceil(e.donnees.attente_s);
    V.erreur = e.code === "pin_incorrect" ? "Code incorrect." : e.code === "pin_non_defini" ? "Aucun code n'est défini." : e.message;
    rendre();
  }
}

export const actions = {
  ...actionsPave,
  "pin-chiffre"({ c }) { if (V.pin.length < 8) { V.pin += c; V.erreur = ""; V.secoue = 0; } },
  "pin-effacer"() { V.pin = V.pin.slice(0, -1); },
  "pin-ok"() { return valider(V.pin); },
};

// Cet objet est fourni au noyau comme « source » d'actions quand l'écran est actif : donnees = V (pour le pavé), ou celles de la page d'invité.
export const source = {
  get donnees() { return invite.actif() ? invite.donnees : V; },
  get actions() { return invite.actif() ? invite.actions : { ...actions, "invite-ouvrir": invite.ouvrir }; },
  valider,
};

// Touches physiques (clavier d'ordinateur) pendant l'écran de verrouillage.
export function surTouche(ev) {
  if (invite.actif()) { invite.surTouche(ev); return; }
  if (/^\d$/.test(ev.key) && V.pin.length < 8) { V.pin += ev.key; V.erreur = ""; V.secoue = 0; rendre(); }
  else if (ev.key === "Backspace") { V.pin = V.pin.slice(0, -1); rendre(); }
  else if (ev.key === "Enter" && V.pin.length >= 4) valider(V.pin);
}

// --- reverrouillage automatique --------------------------------------------------------------------------
// Toute action de l'utilisateur repousse l'inactivité ; sans action pendant N minutes, on reverrouille.
export function signalerActivite() { dernierSignal = Date.now(); }

export function demarrerSurveillance() {
  setInterval(() => {
    if (V.actif || session.auth?.local || (session.demo && !window.YDZ_VERROU_DEMO)) return;
    if (!session.auth?.connecte) return;
    if (minutesInactivite() && Date.now() - dernierSignal > minutesInactivite() * 60000) verrouiller("inactivite");      // 1.0.73 : 0 = jamais
  }, 15000);
  const revenir = () => {
    if (cacheeTropLongtemps() && !session.auth?.local && !(session.demo && !window.YDZ_VERROU_DEMO)) verrouiller("fond");
    noterCachee(false);
  };
  document.addEventListener("visibilitychange", () => (document.hidden ? noterCachee(true) : revenir()));
  window.addEventListener("pagehide", () => noterCachee(true));
  window.addEventListener("pageshow", (ev) => { if (ev.persisted) revenir(); });
  // A73-16 : la tour ferme une session dont la page se tait plus longtemps que le réglage « app cachée ». Une page à l'écran qui n'a rien demandé
  // depuis un moment dit donc qu'elle est là (300 octets), et apprend du même coup si sa session est finie.
  setInterval(() => {
    if (document.hidden || V.actif || session.demo || session.auth?.local || !session.jeton) return;
    if (Date.now() - session.appelA < Math.min(60, minutesFond() * 20) * 1000) return;
    rafraichirAuth().then((a) => { if (!a.connecte) verrouiller("session"); }).catch(() => {});
  }, 10000);
}

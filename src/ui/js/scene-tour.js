// Scène et fun (1.0.72) : ce que l'accueil, l'écran de la tour et les Bureaux partagent. La page elle-même (vues/scene.js), les mini-jeux et
// les astuces ne sont chargés que si on s'en sert. Contrat : ydz/scene.py (bloc « scene » de l'état, routes /api/scene…). Tout texte venu du
// démon est coupé puis échappé (esc), ou dessiné (fillText).
import { esc, ic } from "./outils.js";
import { S, btn, toast, rendre } from "./noyau.js";
import { agir, lire, session } from "./api.js";
import { invites, visiter } from "./ecran.js";

const entier = (v, max = 1e9) => (Number.isSafeInteger(v) && v >= 0 ? Math.min(v, max) : 0);
const pluriel = (n, mot) => `${n} ${mot}${n > 1 ? "s" : ""}`;
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");

/** Le bloc « scene » de l'état, revérifié ; null : démon plus ancien, ou rien à montrer. */
export function laScene(e = S.etat) {
  const v = e?.scene;
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  const c = v.chat && typeof v.chat === "object" ? v.chat : {}, ech = Array.isArray(v.ech) ? v.ech : [];
  return { reduite: v.invites === true, affection: entier(c.a, 100), gamelle: c.g === true, caresses: entier(c.c, 20), niveau: entier(v.niv, 99), pct: entier(v.pc, 100), calme: entier(v.calme, 99999),
    sauvegardes: entier(v.sauv, 99999), edition: /^\d{4}-\d{2}-\d{2}$/.test(v.ed || "") ? v.ed : "", astuce: v.astuce === true, ouvertes: entier(ech[0], 99), retard: entier(ech[1], 99) };
}
/** Les pseudos des joueurs connectés au serveur de la TOUR (1.0.70 : un autre Pi pourrait annoncer n'importe quels noms), tels que l'état les donne (la scène les revérifie, et n'en garde que quatre). */
export const joueurs = (e = S.etat) => (e?.minecraft?.en_ligne === true && e.minecraft.noeud === e.hub && Array.isArray(e.minecraft.noms) ? e.minecraft.noms : []);

// ------------------------------------------------------------------------------------------------ le chat : les caresses
// La scène compte chaque appui ; la tour n'en retient que quatre par jour : on les lui envoie groupées, et plus du tout ensuite.
let enAttente = 0, minuterie = null;
export function caresse() {
  const s = laScene();
  if (!s || s.reduite || invites().restreint || enAttente >= s.caresses) return;
  enAttente += 1;
  if (minuterie) return;
  minuterie = setTimeout(async () => {
    const n = enAttente;
    minuterie = null;
    try {
      const r = await agir("/api/scene", { action: "caresse", n });
      const c = r?.chat;
      if (c && S.etat?.scene) S.etat.scene = { ...S.etat.scene, chat: { ...S.etat.scene.chat, a: c.affection, c: c.caresses_reste } };
    } catch { /* pas de session, ou tour injoignable : le chat ronronne quand même */ }
    enAttente = 0;
  }, 4000);
}

// ------------------------------------------------------------------------------------------------ le bulletin, dit par la scène
const CLE_DIT = "ydz_bulletin_dit";
let dit = null, enCours = false;
/** Une seule lecture par édition et par appareil : la première fois que les Bureaux sont affichés après sa parution. */
export async function direBulletin(scene) {
  const s = laScene();
  if (!s || !s.edition || s.reduite || enCours || !scene?.actif) return;
  if (dit === null) { try { dit = localStorage.getItem(CLE_DIT) || ""; } catch { dit = ""; } if (session.demo) dit = Q.get("bulletin") === "1" ? "" : s.edition; }
  if (dit >= s.edition) return;
  enCours = true;
  dit = s.edition;
  try { if (!session.demo) localStorage.setItem(CLE_DIT, dit); } catch { /* gardé pour la page */ }
  try { const b = await lire("/api/scene/bulletin"); scene.bulletin(b?.phrases); } catch { /* la page « Bulletin » le montrera */ }
  enCours = false;
}

// ------------------------------------------------------------------------------------------------ le saviez-vous
let astuces = null, demande = false;
/** L'astuce du jour { theme, texte }, ou null (réglage éteint, mode Invités : rien de personnel, elle reste ; pas encore chargée). */
export function astuce(e = S.etat) {
  if (!laScene(e)?.astuce) return null;
  if (!astuces) {
    if (!demande) { demande = true; import("./saviez-vous.js").then((m) => { astuces = m; rendre(); }).catch(() => { demande = false; }); }
    return null;
  }
  const a = astuces.astuceDuJour();
  return { ...a, nom: astuces.THEMES[a.theme][0], icone: astuces.THEMES[a.theme][1] };
}
/** La boîte de dialogue des Bureaux, quand il n'y a rien de plus urgent : l'astuce une demi-minute sur deux. */
export function phraseAstuce(e) {
  const a = Math.floor(Date.now() / 30000) % 2 ? astuce(e) : null;
  return a ? ["Le saviez-vous", a.texte] : null;
}

// ------------------------------------------------------------------------------------------------ accueil
/** Fin décembre et début janvier : le récap de l'année est mis en avant. */
export function saisonDuRecap(d = new Date()) {
  const md = (d.getMonth() + 1) * 100 + d.getDate();
  return md >= 1220 ? d.getFullYear() : md <= 106 ? d.getFullYear() - 1 : null;
}
export function bandeScene(e = S.etat) {
  const s = laScene(e);
  if (!s || s.reduite) return "";
  const a = astuce(e), an = saisonDuRecap();
  return `<section class="sc-bande" data-cle="sc-bande" aria-label="Scène et fun">
    <a class="sc-niveau" href="#/scene/niveau" data-cle="sc-niveau"><b class="sc-rond" style="--p:${s.pct}%"><span>${s.niveau}</span></b><span><b>Niveau ${s.niveau}</b><small>${s.calme ? `${pluriel(s.calme, "jour")} sans alerte critique` : "Les séries reprennent demain"}</small></span></a>
    <nav class="sc-liens"><a href="#/scene/chat" data-cle="sc-l-chat">${ic("heart")}<span>Le chat</span>${s.gamelle ? `<i class="sc-point" title="Sa gamelle est vide"></i>` : ""}</a><a href="#/scene/jeux" data-cle="sc-l-jeux">${ic("joystick")}<span>Jeux</span></a>
      <a href="#/scene/missions" data-cle="sc-l-missions">${ic("clipboard-list")}<span>Missions</span>${s.ouvertes ? `<em>${s.ouvertes}</em>` : ""}</a><a href="#/scene/bulletin" data-cle="sc-l-bulletin">${ic("newspaper")}<span>Bulletin</span></a></nav>
    ${an ? `<a class="sc-recap" href="#/scene/annee/${an}" data-cle="sc-recap">${ic("sparkles")}<span><b>Ton année ${an} avec la tour</b><small>Le bilan est prêt.</small></span>${ic("chevron-right")}</a>` : ""}
    ${a ? `<p class="sc-astuce" data-cle="sc-astuce">${ic(a.icone)}<span><b>Le saviez-vous ?</b> ${esc(a.texte)}</span></p>` : ""}
  </section>`;
}

// ------------------------------------------------------------------------------------------------ écran de la tour : les mini-jeux
let jeux = null;
const chargerJeux = () => { if (!jeux) import("./mini-jeux.js").then((m) => { jeux = m; if (!invites().restreint) lire("/api/scene").then((r) => { m.poserRecords(r?.records); rendre(); }).catch(() => {}); rendre(); }).catch(() => {}); return jeux; };
export const boutonJeux = (e = S.etat) => (laScene(e) ? `<button type="button" class="jn-bouton sc-ouvre" aria-label="Mini-jeux" data-action="sc-ecran-jeux" data-cle="jn-p-jouer">${ic("joystick")}<span>Jouer</span></button>` : "");
export function pageDetente() {
  const m = chargerJeux();
  return `<section class="jn-ecran sc-ecran" data-cle="p-detente"><header>${btn("sc-ecran-retour", "Accueil", { icone: "chevron-left", classe: "discret" })}<h1>Mini-jeux</h1></header>${m ? m.rendreJeux(true) : `<p class="jn-vide">${ic("loader-circle", "tourne")}</p>`}</section>`;
}
export const actionsScene = {
  "sc-ecran-jeux"() { chargerJeux(); visiter("detente"); },
  "sc-ecran-retour"() { visiter(null); },
  async "sc-gamelle"() {
    const r = await agir("/api/scene", { action: "gamelle" });
    toast(r?.texte || "Gamelle remplie.", "ok");
  },
};
for (const a of ["mj-ouvrir", "mj-fermer", "mj-neuf", "mj-paires", "mj-carte", "mj-case", "mj-niveau", "mj-suite"]) actionsScene[a] = (d) => jeux?.actionsJeux[a](d);

// ------------------------------------------------------------------------------------------------ la page, chargée à la demande
let page = null, attente = null;
const ouvrirPage = (args) => (attente ||= import("./vues/scene.js").then((m) => { page = m.default; chargerJeux(); page.entrer(args); rendre(); }).catch(() => { attente = null; }));
export const vueScene = {
  get actions() { return page?.actions || {}; },
  get donnees() { return page?.donnees || {}; },
  rendu(args) { return page ? page.rendu(args) : `<p class="vide">${ic("loader-circle", "tourne")}</p>`; },
  entrer(args) { if (page) page.entrer(args); else ouvrirPage(args); },
  charger(args) { return page?.charger(args); },
  sortir() { page?.sortir(); },
  jeux: () => jeux,
};

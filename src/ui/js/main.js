// YDZ Shell : démarrage, coque (barre de navigation, calques), routage, événements en direct, veille.
import { esc, ic, morph, textesAnimes } from "./outils.js";
import * as api from "./api.js";
import { session } from "./api.js";
import {
  S, NOM, definirRendu, rendre, definirSources, executer, dialogues, dialogueCourant, rendreDialogues, messages,
  porteeChamps, toast, demanderPin, demanderConfirmation, confirmer, informer, ouvrir, enteteDialogue, btn,
} from "./noyau.js";
import { installerClavier } from "./clavier.js";
import { suivreTaches, tacheRecue, definirFinTache, ouvrirActivite } from "./cadre.js";
import accueil, { pageCible } from "./vues/accueil.js";
import { ouvrirAppairage } from "./vues/general.js";
import apps from "./vues/apps.js";
import stockage from "./vues/stockage.js";
import reseau from "./vues/reseau.js";
import reglages from "./vues/reglages.js";
import terminal from "./vues/terminal.js";
import historique from "./vues/historique.js";
import alertes from "./vues/alertes.js";                                  // 1.0.64 : journal des alertes
import agents from "./vues/agents.js";
import iphone from "./vues/iphone.js";
import rapport from "./vues/rapport.js";                                    // 1.0.60 : rapport du mois
import ecran from "./vues/ecran.js";                                        // 1.0.68 : télécommande de l'écran de la tour
import { calquesEcran, etatEcran, actionsEcran, pastilleInvites, invites, ordreRecent, ecranTour } from "./ecran.js";   // 1.0.68
import { actionsTableau } from "./tableau.js";                              // 1.0.68 : post-it, comptes à rebours, favoris
import journee from "./vues/journee.js";                                    // 1.0.69 : page « Quotidien »
import { actionsJournee, etatJournee } from "./journee.js";                 // 1.0.69 : courses, Pomodoro (écran de la tour, accueil)
import jeux from "./vues/jeux.js";                                          // 1.0.70 : page « Serveurs de jeu »
import routines from "./vues/routines.js";                                  // 1.0.71 : page « Routines »
import { actionsRoutines } from "./routines.js";                            // 1.0.71 : boutons (écran de la tour, accueil)
import { vueScene, actionsScene } from "./scene-tour.js";                     // 1.0.72 : page « Scène et fun », mini-jeux de l'écran
import labo from "./vues/labo.js";                                          // 1.0.73 : home lab et sécurité
import sante from "./vues/sante.js";                                        // 1.0.66 : santé du Pi, agenda de la tour, journal
import { ouvrirAssistant } from "./vues/assistant.js";
import { ouvrirPalette, oublier as oublierRecherche } from "./palette.js";
import { barre as barreFavoris, actionsFavoris, suivreEtat as suivreFavoris } from "./favoris.js";      // 1.0.74
import { actionsDisposition } from "./disposition.js";                     // 1.0.75 : « Arranger l'accueil »
import { montree } from "./tuiles.js";
import { raccourcisClavier } from "./raccourcis.js";
import * as apparence from "./apparence.js";                                // 1.0.74 : thème clair ou sombre, accent
import * as verrou from "./verrou.js";
import { creerVeilleVersion } from "./veille-version.js";
import { panneauMusique, actionsMusique } from "./musique.js";   // 1.0.42 : musique de fond (interface seule)
import { voileSonnerie, actionsHorloge, ouvrirHorloge } from "./horloge.js";   // 1.0.57 : minuteur et réveil
import { voileQuotidien, actionsQuotidien, ouvrirRappels } from "./quotidien.js";   // 1.0.63 : rappels, lever de soleil
import { ouvrirMatin } from "./vues/matin.js";                                // 1.0.57 : rapport du matin
import { bandeauEco, actionsModes } from "./vues/donnees.js";                   // 1.0.59 : économie de données, modes
import { actionsGalerie } from "./vues/photos.js";                              // 1.0.65 : galerie du cadre photo
import { actionsParler } from "./vues/parler.js";                                 // 1.0.61 : « Parler à la tour »

const VUES = { accueil, apps, stockage, reseau, terminal, reglages, historique, agents, iphone, rapport, alertes, sante, ecran, quotidien: journee, jeux, routines, scene: vueScene, labo };   // 1.0.64 : alertes (hors menu)   // 1.0.60 : rapport (hors menu) // historique : dans le menu depuis 1.0.36
// Sur téléphone, la barre du bas n'affiche que ce set principal (1.0.37) ; les autres pages restent
// accessibles par la recherche/palette (icône loupe) et les raccourcis. Sur PC, tout le menu s'affiche.
const RAIL_PHONE = new Set(["accueil", "apps", "stockage", "reseau", "reglages"]);
const MENU = [
  ["accueil", "Accueil", "house"],
  ["apps", "Apps", "layout-grid"],
  ["stockage", "Stockage", "hard-drive"],
  ["reseau", "Réseau", "network"],
  ["historique", "Historique", "activity"],   // 1.0.36 : courbes 24 h / 7 jours, désormais dans le menu
  ["labo", "Labo", "server"],                 // 1.0.73
  ["agents", "Agents", "bot"],
  ["iphone", "iPhone", "smartphone"],   // 1.0.20 : notifications iOS + musique (BLE, affichage seul)
  ["terminal", "Terminal", "terminal"],
  ["reglages", "Réglages", "settings"],
];
const racine = document.getElementById("ydz");
apparence.demarrer(() => rendre());   // 1.0.74 : le thème est déjà posé (theme-tot.js) ; ici, il suit l'heure et l'appareil
const vueCourante = () => VUES[S.route.vue] || accueil;

// --------------------------------------------------------------------------------------- coque
function bandeauPin() {
  // 1.0.15 : code à 4 chiffres encore actif -> on invite Justin à passer à 6 chiffres ou plus.
  if (!S.etat?.auth?.pin_court || !(session.auth.local || session.auth.connecte)) return "";
  return `<div class="bandeau-pin" data-cle="bpin">${ic("shield-alert")}
    <p>Ton code PIN ne fait que 4 chiffres. Les codes font maintenant <b>6 chiffres ou plus</b> : change-le pour mieux protéger la tour.</p>
    <a class="btn plein" href="#/reglages/code-pin">${ic("lock")}<span>Changer</span></a></div>`;
}

function cadenas() {
  const a = session.auth;
  if (a.local) return { icone: "monitor", texte: "Écran local", ton: "" };
  if (a.connecte) return { icone: "lock-open", texte: "Déverrouillé", ton: "ok" };
  return { icone: "lock", texte: "Verrouillé", ton: "" };
}

function coque() {
  if (session.verrouille && verrou.estVerrouille()) {
    return `<div class="coque verrou">${verrou.rendu()}</div>`;
  }
  const v = vueCourante();
  const ver = cadenas();
  const alerte = S.etat?.tour.etat;
  if (S.affichage) {
    // Écran d'affichage (kiosque sans souris ni tactile) : le tableau de bord seul, sans menu.
    const anim = `${S.sortie ? " page-sortie" : ""}${S.entree ? " page-entree" : ""}`;
    return `<div class="coque"><main class="scene vue-accueil${anim}" data-cle="vue-affichage">${S.etat ? VUES.accueil.rendu([]) : ""}</main></div>
      ${invites().restreint || dialogues.length ? `<div class="calques">${rendreDialogues()}</div>` : ""}${panneauMusique()}${voileQuotidien()}${calquesEcran()}${S.veille ? '<div class="voile-veille" data-cle="veille"></div>' : ""}${voileSonnerie()}`;
  }
  // 1.0.74 : à côté du menu sur PC, au-dessus de lui sur téléphone ; 1.0.75 : pas sur l'accueil, où la tuile « Raccourcis » les montre
  const favoris = v === terminal || (v === accueil && montree("raccourcis")) ? "" : barreFavoris();
  return `
  <div class="coque${favoris ? " avec-favoris" : ""}">
    <nav class="rail" aria-label="Navigation">
      <a class="logo" href="#/accueil" aria-label="YDZ OS">YDZ</a>
      <button type="button" class="rail-recherche" data-action="palette" aria-label="Recherche rapide (Ctrl+K)" title="Recherche rapide (Ctrl+K)">${ic("search")}<span>Rechercher</span><kbd>⌘K</kbd></button>
      <div class="rail-menu">
        ${MENU.map(([id, nom, icone]) => `<a class="rail-lien${S.route.vue === id ? " actif" : ""}${RAIL_PHONE.has(id) ? "" : " rail-secondaire"}" href="#/${id}"${S.route.vue === id ? ' aria-current="page"' : ""}>
          ${ic(icone)}<span>${nom}</span>${id === "accueil" && alerte && alerte !== "ok" ? `<i class="point ${alerte}"></i>` : ""}</a>`).join("")}
      </div>
      <button type="button" class="rail-verrou ${ver.ton}" data-action="verrou">${ic(ver.icone)}<span>${ver.texte}</span></button>
    </nav>${favoris}
    <main class="scene vue-${S.route.vue}" data-cle="vue-${S.route.vue}-${esc(S.route.args.join("-"))}">${bandeauPin()}${bandeauEco()}${invites().actif && S.route.vue !== "ecran" ? `<a class="ev-ligne-invites" href="#/ecran" data-cle="ev-ligne">${pastilleInvites()}<span>L'écran de la tour cache ce qui est privé.</span>${ic("chevron-right", "pale")}</a>` : ""}${S.etat ? v.rendu(S.route.args) : ""}</main>
  </div>
  <div class="calques">${rendreDialogues()}</div>
  <div class="messages" aria-live="polite">${messages.map((m) => `<div class="message ${m.niveau}" data-cle="m${m.id}" data-action="fermer-message" data-id="${m.id}">
    ${ic(m.niveau === "erreur" ? "circle-x" : m.niveau === "ok" ? "circle-check" : "info")}<span>${esc(m.texte)}</span></div>`).join("")}</div>
  ${panneauMusique()}
  ${S.veille ? '<div class="voile-veille" data-cle="veille"></div>' : ""}
  ${voileQuotidien()}
  ${calquesEcran()}
  ${voileSonnerie()}`;
}

definirRendu(() => {
  morph(racine, coque());
  document.documentElement.classList.toggle("dialogue-ouvert", dialogues.length > 0);
  // 1.0.62 : écran de la tour en veille : toutes les animations sont mises en pause (voir ydz.css, « fiabilité »)
  document.documentElement.classList.toggle("en-veille", Boolean(S.veille));
});

const globales = {
  actions: {
    ...actionsMusique,   // 1.0.42 : mini-panneau et commandes de la musique, valables sur toutes les pages
    ...actionsHorloge,   // 1.0.57 : panneau « Minuteur et réveil », Arrêter / Répéter la sonnerie (toutes les pages)
    ...actionsModes,     // 1.0.59 : boutons de mode (accueil, écran de la tour, pastille, palette)
    ...actionsParler,    // 1.0.61 : « Parler à la tour » (bande de l'accueil)
    ...actionsQuotidien, // 1.0.63 : rappels (panneau, « Fait »)
    ...actionsEcran,     // 1.0.68 : message, veilleuse, carte Wi-Fi, mode Invités (écran de la tour)
    ...actionsTableau,   // 1.0.68 : post-it, minuteurs favoris
    ...actionsJournee,   // 1.0.69 : cocher un article, Pomodoro, pages « Courses » et « Pomodoro » de l'écran
    ...actionsRoutines,  // 1.0.71 : lancer ou arrêter une routine marquée pour l'écran
    ...actionsFavoris,   // 1.0.74 : favoris épinglés
    ...actionsDisposition,   // 1.0.75
    ...actionsScene,     // 1.0.72 : mini-jeux, gamelle
    ...actionsGalerie,   // 1.0.65 : toucher le cadre photo de l'écran de la tour
    "matin-ouvrir"() { ouvrirMatin(); },
    activite: ouvrirActivite,
    palette() { ouvrirPalette(); },
    "fermer-message"({ id }) { const i = messages.findIndex((m) => m.id === Number(id)); if (i >= 0) messages.splice(i, 1); },
    async verrou() {
      const a = session.auth;
      if (a.local) {
        return informer({ titre: "Écran de la tour", icone: "monitor", texte: "<p>Tu es sur l'écran de la tour : tout est permis sans code.</p><p>Depuis un téléphone ou un ordinateur, les actions demandent le code PIN (Réglages, Code PIN).</p>" });
      }
      if (a.connecte) {
        if (await confirmer({ titre: "Verrouiller cet appareil ?", texte: "Le code PIN sera redemandé à la prochaine action.", libelle: "Verrouiller", icone: "lock" })) {
          await api.deconnexion();
          toast("Appareil verrouillé.");
        }
        return undefined;
      }
      if (!a.pin_defini) {
        return informer({ titre: "Aucun code PIN", icone: "lock", texte: "<p>Depuis cet appareil, tu peux tout voir. Pour agir, choisis d'abord un code PIN sur l'écran de la tour : Réglages, Code PIN.</p>" });
      }
      return demanderPin();
    },
  },
};
definirSources(() => (session.verrouille && verrou.estVerrouille()
  ? [verrou.source]
  : [dialogueCourant(), vueCourante(), globales]).filter(Boolean));

// ------------------------------------------------------------------------------------- routage
// 1.0.49 (G3-14) : un « % » mal formé dans l'adresse (#/apps/%E0%A4%A) faisait planter le routage (URI malformed).
function decoder(x) { try { return decodeURIComponent(x); } catch { return x; } }
function lireRoute() {
  let [vue = "accueil", ...args] = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decoder);
  if (S.affichage) { vue = "accueil"; args = []; }
  // 1.0.13 : « Écran » est devenu « Général » (les anciens liens et raccourcis continuent de marcher)
  if (vue === "reglages" && args[0] === "ecran") { args[0] = "general"; history.replaceState(null, "", "#/reglages/general"); }
  const precedente = S.route;
  S.route = { vue: VUES[vue] ? vue : "accueil", args };
  if (precedente.vue !== S.route.vue) VUES[precedente.vue]?.sortir?.();
  vueCourante().entrer?.(args);
  charger();
  rendre();
}
window.addEventListener("resize", () => { if (S.etat && vueCourante() === accueil) rendre(); });      // 1.0.75 : la mosaïque change de colonnes
window.addEventListener("hashchange", () => {
  while (dialogues.length) dialogueCourant().fermer();
  lireRoute();
  document.querySelector(".scene")?.scrollTo(0, 0);
});

// Données hors flux (catalogue, disques, cibles de réveil…) : relues régulièrement et après chaque tâche.
let chargement = false;
// 1.0.62 : le catalogue des apps (/api/apps, ≈ 220 Ko avec 135 apps) n'est plus relu toutes les 5 s sur toutes les
// pages : toutes les 5 s sur la page Apps, après chaque fin de tâche, sinon une fois par minute. L'écran de la tour
// (accueil affiché en permanence) ne fait plus fabriquer, envoyer et relire 220 Ko par le Pi toutes les 5 s.
let appsLuesA = 0;
let appsARelire = false;   // A62-07 : relecture forcée demandée pendant un chargement en vol : faite juste après
const APPS_CALME_MS = 60000;
async function charger(force = false) {
  if (force === true) appsARelire = true;
  if (chargement || S.veille || document.hidden || session.verrouille || invites().restreint) return;       // 1.0.68 : mode Invités : rien de plus à lire
  chargement = true;
  try {
    const v = vueCourante();
    const apps = appsARelire || !S.apps || S.route.vue === "apps" || Date.now() - appsLuesA > APPS_CALME_MS;
    if (apps) appsARelire = false;
    await Promise.all([
      apps ? api.lire("/api/apps").then((a) => { S.apps = a; appsLuesA = Date.now(); }) : null,
      v.charger ? v.charger(S.route.args) : null,
    ]);
  } catch { /* le bandeau « Connexion perdue » suffit */ }
  chargement = false;
  rendre();
  if (appsARelire) charger();          // A62-07 : une fin de tâche est arrivée pendant ce chargement
}
definirFinTache(() => setTimeout(() => charger(true), 150));
setInterval(charger, 5000);
setInterval(() => { if (!S.veille) rendre(); }, 15000); // l'horloge avance même sans événement
// écran du Pi : change de page à l'heure dite (rotation réglée dans Réglages > Général > Écran).
// 1.0.13 : transition animée. Les cartes de l'ancienne page partent à gauche (250 ms), puis la nouvelle page
// arrive de la droite en cascade et ses chiffres montent jusqu'à leur valeur. Seul un changement de page
// anime : les rendus ordinaires (toutes les 2 s) gardent les mêmes nœuds et les mêmes classes.
const sansMouvement = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
let enTransition = false;
function changerPage(cible) {
  if (sansMouvement() || ordreRecent() || S.etat?.affichage?.nuit?.en_cours || S.etat?.tour?.etat === "crit" || S.pageAff == null) {
    S.pageAff = cible;
    rendre();
    return;
  }
  enTransition = true;
  S.sortie = true;
  rendre();
  setTimeout(() => {
    S.sortie = false;
    S.entree = true;
    S.pageAff = cible;
    rendre();
    requestAnimationFrame(() => requestAnimationFrame(compterChiffres));
    setTimeout(() => { S.entree = false; enTransition = false; rendre(); }, 1100);
  }, 260);
}
setInterval(() => {
  if (!S.affichage || !S.etat || S.veille || (enTransition && !ordreRecent())) return;
  const p = pageCible();
  if (p !== S.pageAff) changerPage(p);
}, 250);

// Chiffres de la page qui arrive : de 0 à leur valeur en 600 ms (une seule fois, à l'entrée de la page).
const RE_NOMBRE = /^(\s*)(\d{1,3}(?:[\u202f\u00a0 ]\d{3})*|\d+)(?:,(\d+))?(\s*)$/;
function compterChiffres() {
  const scene = document.querySelector(".scene.page-entree");
  if (!scene) return;
  const cibles = [];
  scene.querySelectorAll(".chiffre, .temp-grande, .meteo-temp").forEach((el) => {
    const t = el.firstChild;
    if (!t || t.nodeType !== 3) return;
    const m = RE_NOMBRE.exec(t.nodeValue);
    if (!m) return;
    const decimales = m[3] ? m[3].length : 0;
    const valeur = Number(m[2].replace(/[\u202f\u00a0 ]/g, "") + (m[3] ? `.${m[3]}` : ""));
    if (!(valeur > 0)) return;
    textesAnimes.set(t, t.nodeValue);
    cibles.push({ t, valeur, decimales, avant: m[1], apres: m[4] });
  });
  if (!cibles.length) return;
  const debut = performance.now(), duree = 600;
  const fmt = (v, d) => v.toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
  const pas = (now) => {
    const x = Math.min(1, (now - debut) / duree);
    const k = 1 - (1 - x) ** 3;
    for (const c of cibles) {
      if (x >= 1) { c.t.nodeValue = textesAnimes.get(c.t); textesAnimes.delete(c.t); continue; }
      c.t.nodeValue = c.avant + fmt(c.valeur * k, c.decimales) + c.apres;
    }
    if (x < 1) requestAnimationFrame(pas);
  };
  requestAnimationFrame(pas);
}

// ---------------------------------------------------------------------------------- événements
function historiser(e) {
  for (const n of e.noeuds) {
    if (!n.en_ligne) continue;
    const h = (S.hist[n.nom] ||= { temp: [], cpu: [], rx: [], tx: [] });
    h.temp.push(n.temp ?? 0); h.cpu.push(n.cpu ?? 0); h.rx.push(n.reseau?.rx_bps ?? 0); h.tx.push(n.reseau?.tx_bps ?? 0);
    for (const k of Object.keys(h)) if (h[k].length > 45) h[k].shift();
  }
}
// Un nœud neuf demande à rejoindre la tour : sur l'écran de la tour, un dialogue Accepter / Refuser.
const demandesVues = new Map(); // "nom|ip" -> expire_s de la dernière demande montrée (une demande renouvelée repart plus haut)
function demandesAppairage(e) {
  if (!session.auth.local || session.demo) return;
  for (const d of e.appairage || []) {
    const cle = `${d.nom}|${d.ip}`;
    if (demandesVues.has(cle) && d.expire_s <= demandesVues.get(cle) + 5) { demandesVues.set(cle, Math.min(demandesVues.get(cle), d.expire_s)); continue; }
    demandesVues.set(cle, d.expire_s);
    // 1.0.15 (F-08) : le dialogue ne s'ouvre tout seul que pour un nom ATTENDU (listé dans « noeuds ») ; pour un
    // nom inconnu (un appareil qui s'annonce « pulse » par surprise), une simple bulle, pas de dialogue d'accord.
    if (d.attendu) ouvrirAppairage(d);
    else toast(`${NOM(d.nom)} (${esc(d.ip)}) demande à rejoindre la tour. Réglages → Général pour accepter si c'est bien ton Pi.`, "info", 8000);
  }
}
// 1.0.40 : l'écran de la tour se recharge tout seul quand l'interface installée a changé (voir veille-version.js).
// Seulement sur l'écran de la tour (session locale), jamais en démonstration. En mode « affichage » personne ne
// touche l'écran : on recharge dès que le service est prêt. Sur l'écran tactile, on attend qu'il soit au repos.
let dernierGeste = 0;
async function pingService() {
  const ctl = new AbortController();
  const minuterie = setTimeout(() => ctl.abort(), 4000);
  try {
    const rep = await fetch("api/ping", { cache: "no-store", signal: ctl.signal });
    if (!rep.ok) return null;
    const donnees = await rep.json();
    // l'interface elle-même doit être servie : une page rechargée dont un fichier manque resterait vide (audit A40-04)
    const page = await fetch("js/main.js", { cache: "no-store", signal: ctl.signal });
    return page.ok ? donnees : null;
  } finally { clearTimeout(minuterie); }
}
const veilleVersion = creerVeilleVersion({
  ping: pingService,
  recharger: () => location.reload(),
  stockage: { getItem: (k) => window.sessionStorage.getItem(k), setItem: (k, v) => window.sessionStorage.setItem(k, v) },
  libre: () => Boolean(S.affichage) || (dialogues.length === 0 && Date.now() - dernierGeste > 30000),
});
const suivreVersion = (e) => { if (session.auth.local && !session.demo) veilleVersion.etat(e); };

let premierEtat = true, devantInvites = false;
/** 1.0.74 (A74-06) : la maison passe en mode Invités : la recherche se ferme et oublie ce qu'elle a lu. */
function suivreInvites(e) { const r = e?.invites?.restreint === true; if (r && !devantInvites) oublierRecherche(); devantInvites = r; }
function etatRecu(e) {
  S.etat = e;
  suivreInvites(e);
  suivreVersion(e);
  apparence.suivreEtat(e, ecranTour());               // 1.0.74 : défaut de la tour, soleil, nuit de l'écran
  if (e.labo?.nom && document.title !== e.labo.nom) document.title = e.labo.nom;   // 1.0.13 : « Home Pi Lab »
  // écran HDMI : curseur de la souris visible si Réglages > Écran le demande (1.0.12)
  document.documentElement.classList.toggle("affichage-curseur", Boolean(S.affichage && e.affichage?.curseur));
  suivreFavoris(e);                                  // 1.0.74
  demandesAppairage(e);
  historiser(e);
  suivreTaches(e.taches, premierEtat);
  premierEtat = false;
  // 1.0.57 : une sonnerie rallume l'écran ; 1.0.63 : un lever de soleil, une carte de rappel qui sonne aussi
  const reveille = e.horloge?.sonnerie || e.horloge?.aube || e.horloge?.rappel_son;
  if (S.veille && reveille) sortirVeille();
  etatJournee(e);                                    // 1.0.69 : sonnerie d'un changement de phase du Pomodoro
  etatEcran(e);                                      // 1.0.68 : télécommande, économiseur, mode Invités
  if (session.auth.local && !session.demo && e.ecran?.en_veille && !S.veille && !reveille) {
    // L'écran dort : on arrête les mises à jour, un voile attend le prochain appui.
    S.veille = true;
    canal.suspendre();
  }
  if (!session.auth.local && e.auth && session.auth.pin_defini !== e.auth.pin_defini) api.rafraichirAuth().then(rendre).catch(() => {});
  rendre();
}
const canal = api.flux({
  surEtat: etatRecu,
  surTache: tacheRecue,
  surNotification: (n) => toast(n.texte, n.niveau === "info" ? "info" : "erreur"),
  surLien: (ok) => { if (S.lien !== ok) { S.lien = ok; rendre(); if (ok) api.rafraichirAuth().then(rendre).catch(() => {}); } },
  surVerrou: sessionFinie,
});
function sessionFinie() { session.auth.connecte = false; canal.suspendre(); verrou.verrouiller("session"); }

// Déverrouillage réussi : on recharge l'état et on relance le flux en direct.
verrou.definirSurVerrouillage(() => { canal.suspendre(); oublierRecherche(); });      // 1.0.73
verrou.definirSurDeverrouillage(async () => {
  session.verrouille = false;
  try { S.etat = await api.lire("/api/etat"); premierEtat = true; historiser(S.etat); } catch { /* reparti */ }
  if (session.verrouille) return;             // la session a fini entre-temps : l'écran de verrouillage est revenu
  await api.rafraichirAuth().catch(() => {});
  canal.demarrer();
  charger();
  rendre();
});

// 1.0.57 : pendant la veille, le flux est coupé : l'écran de la tour relit /api/horloge toutes les 3 s (une petite
// lecture locale). Une sonnerie le sort de la veille (le démon a déjà rallumé le rétroéclairage et la sortie HDMI).
function sortirVeille() {
  if (!S.veille) return;
  S.veille = false;
  canal.demarrer();
  charger();
  rendre();
}
setInterval(() => {
  if (!S.veille || !session.auth.local || session.demo) return;
  api.lire("/api/horloge").then((h) => {
    // 1.0.68 : `ecran_veille` faux : la tour a rallumé l'écran (télécommande, message, veilleuse)
    if ((h?.sonnerie || h?.aube || h?.rappel_son || h?.ecran_veille === false) && S.etat) { S.etat = { ...S.etat, horloge: h }; sortirVeille(); }
  }).catch(() => {});
}, 1500);                                            // 1.0.68 : 1,5 s (3 s avant) : un ordre de la télécommande suit en moins de 2 s

document.addEventListener("visibilitychange", () => {
  if (document.hidden) canal.suspendre();
  else if (!S.veille && !session.verrouille) { canal.demarrer(); charger(); }
});

// Activité de l'écran local : réveille le rétroéclairage et repousse la veille (au plus un appel toutes les 10 s).
let dernierSignal = 0;
function signalerActivite(force) {
  if (!session.auth.local || session.demo) return Promise.resolve({});
  if (!force && Date.now() - dernierSignal < 10000) return Promise.resolve({});
  dernierSignal = Date.now();
  return api.agir("/api/ecran/activite").catch(() => ({}));
}
document.addEventListener("pointerdown", (ev) => {
  verrou.signalerActivite();
  dernierGeste = Date.now();
  S.appui = ev.target;
  if (S.veille) {
    // Premier appui pendant la veille : il réveille l'écran et ne va pas plus loin.
    ev.preventDefault();
    ev.stopPropagation();
    const debut = Date.now();
    signalerActivite(true).then(() => {
      setTimeout(() => { S.veille = false; canal.demarrer(); charger(); rendre(); }, Math.max(0, 450 - (Date.now() - debut)));
    });
    return;
  }
  signalerActivite(false);
}, true);

// ------------------------------------------------------------------------------------- saisie
document.addEventListener("click", (ev) => {
  if (S.veille) { ev.preventDefault(); ev.stopPropagation(); return; }
  const el = ev.target.closest("[data-action]");
  if (!el || el.disabled) return;
  const action = el.dataset.action;
  if (!action) return;
  const { action: _a, ...donnees } = el.dataset;
  executer(action, donnees, el, ev);
});
document.addEventListener("input", (ev) => {
  const el = ev.target;
  if (!el.dataset || el.dataset.champ === undefined) return;
  if (el.dataset.majuscules !== undefined && el.value !== el.value.toUpperCase()) {
    const p = el.selectionStart;
    el.value = el.value.toUpperCase();
    try { el.setSelectionRange(p, p); } catch { /* sans sélection */ }
  }
  const portee = porteeChamps();
  portee[el.dataset.champ] = el.type === "checkbox" ? el.checked : el.value;
  if (el.type === "range" && el.dataset.suivi) executer(el.dataset.suivi, { valeur: el.value }, el, ev);
  if (el.dataset.rendre !== undefined) rendre();
});
document.addEventListener("change", (ev) => {
  const el = ev.target;
  if ((el.type === "range" || el.type === "time" || el.tagName === "SELECT") && el.dataset.fin) executer(el.dataset.fin, { valeur: el.value, ...el.dataset }, el, ev);
  if (el.type === "file" && el.dataset.fichiers && el.files?.length) {      // 1.0.60 : plusieurs fichiers (photos)
    const fichiers = [...el.files];
    el.value = "";
    executer(el.dataset.fichiers, { fichiers }, el, ev);
  }
  if (el.type === "file" && el.dataset.fichier && el.files?.length) {
    const fichier = el.files[0];
    el.value = "";
    executer(el.dataset.fichier, { fichier }, el, ev);
  }
});
function entree(ev) {
  const el = ev.target;
  if (el.dataset?.entree) { el.blur(); executer(el.dataset.entree, {}, el, ev); }
}
document.addEventListener("ydz-entree", entree);
document.addEventListener("keydown", (ev) => {
  verrou.signalerActivite();
  dernierGeste = Date.now();
  if (session.verrouille && verrou.estVerrouille()) { if (!ev.target.matches?.("input, textarea")) verrou.surTouche(ev); return; }
  if ((ev.ctrlKey || ev.metaKey) && (ev.key === "k" || ev.key === "K")) { if (!S.affichage) { ev.preventDefault(); ouvrirPalette(); } return; }
  if (!S.affichage && !dialogueCourant() && !ev.ctrlKey && !ev.metaKey && !ev.altKey && !ev.target.matches?.("input, textarea, select, [contenteditable='true']")) {
    if (raccourcisClavier(ev)) return;
  }
  const d = dialogueCourant();
  if (ev.key === "Enter" && ev.target.matches?.("input[data-entree]")) { ev.preventDefault(); entree(ev); return; }
  if (ev.key === "Escape" && d && d.fermable !== false) { d.fermer(); return; }
  if (d?.surTouche && !ev.target.matches?.("input, textarea")) d.surTouche(ev);
});

// ---------------------------------------------------------------------------------- démarrage
async function icones() {
  if (document.getElementById("ydz-icones")) return;
  try {
    const svg = await (await fetch("img/icones.svg")).text();
    const hote = document.createElement("div");
    hote.innerHTML = svg;
    hote.firstElementChild.id = "ydz-icones";
    hote.firstElementChild.setAttribute("aria-hidden", "true");
    document.body.prepend(hote.firstElementChild);
  } catch { /* sans icônes, l'interface reste utilisable */ }
}

async function lancer() {
  const params = new URLSearchParams(location.search);
  S.affichage = params.get("affichage") === "1";
  document.documentElement.classList.toggle("affichage", S.affichage);
  const [premier] = await Promise.all([api.demarrer(), icones()]);
  api.definirDemandePin(demanderPin);
  api.definirSessionFinie(sessionFinie);
  api.definirConfirmation(demanderConfirmation);
  if (session.verrouille) {
    oublierRecherche();
    // Appareil du réseau non déverrouillé : on montre l'écran de verrouillage, rien d'autre n'est chargé.
    document.documentElement.classList.add("pret");
    verrou.verrouiller("demarrage");
    verrou.demarrerSurveillance();
    rendre();
    return;
  }
  S.etat = premier;
  apparence.suivreEtat(premier, ecranTour());
  suivreFavoris(premier);
  suivreInvites(premier);
  etatJournee(premier);
  suivreVersion(premier);     // la version annoncée au chargement : c'est celle de cette page
  document.documentElement.classList.toggle("affichage-curseur", Boolean(S.affichage && premier.affichage?.curseur));
  historiser(premier);
  etatEcran(premier);
  const etroit = Math.min(window.innerWidth, window.innerHeight) < 600;
  S.clavier = !S.affichage && (params.has("clavier") ? params.get("clavier") === "1" : session.auth.local && !(session.demo && etroit));
  if (S.clavier) installerClavier();
  document.documentElement.classList.toggle("local", Boolean(session.auth.local));
  document.documentElement.classList.add("pret");
  lireRoute();
  canal.demarrer();
  if (!S.affichage) verrou.demarrerSurveillance();

  let fait = false;
  try { fait = localStorage.getItem("ydz_assistant") === "fait"; } catch { /* stockage indisponible */ }
  const voulu = params.get("assistant");
  if (!S.affichage && (voulu === "1" || (voulu !== "0" && session.auth.local && !session.demo && !premier.auth?.pin_defini && !fait))) ouvrirAssistant();

  // 1.0.57 : démonstration du rapport du matin (?demo=1&matin=1) et de la sonnerie (?demo=1&sonnerie=1 : dans l'état)
  if (session.demo && params.get("matin") === "1" && !S.affichage) ouvrirMatin();
  if (session.demo && params.get("horloge") === "1" && !S.affichage) ouvrirHorloge();
  if (session.demo && params.get("rappels") === "1" && !S.affichage) ouvrirRappels();     // 1.0.63

  if (session.demo && !session.demoForcee) {
    toast("La tour ne répond pas : l'interface montre des données de démonstration.", "info", 8000);
    setInterval(async () => { if (await api.tourRevenue()) location.reload(); }, 10000);
  }
}
lancer().catch((e) => {
  console.error(e);
  racine.innerHTML = `<div class="panne"><h1>YDZ</h1><p>L'interface n'a pas pu démarrer. Recharge la page ; si cela continue, lance <code>sudo ydz diagnostic</code> sur le Pi.</p></div>`;
});

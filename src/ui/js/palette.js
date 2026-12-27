// YDZ — Recherche globale (⌘K, Ctrl+K, « / », la loupe) : refaite en 1.0.74.
//
// Elle cherche dans les pages et les réglages (avec leur chemin), les apps, les routines et automatisations, les rappels et dates, les
// courses, les missions, les agents, les serveurs de jeu, les appareils connus, les sondes, les playlists, et sait quelques actions
// (« minuteur 10 min », « volume 30 », « musique suivante »).
//
// Ce qu'on y voit : ce que CET appelant voit déjà ailleurs. Rien n'est cherché sur la tour : la palette lit, quand elle s'ouvre, les routes
// ordinaires avec la session de l'appelant (lireMuet : un refus laisse la rubrique vide, sans jamais demander le code), les garde 30 s en
// mémoire et filtre ici. Choisir un résultat fait ce que ferait le bouton d'origine, par sa route ordinaire. Devant des invités, elle ne
// s'ouvre pas ; un appareil verrouillé ou un invité temporaire n'a pas la palette (main.js).
// Les derniers choix restent dans l'onglet (nom et destination seulement), jamais les mots tapés ; tout s'oublie au verrouillage, à la
// déconnexion et en mode Invités. Tout nom venu de la tour passe par esc().

import { ouvrirGalerie } from "./galerie.js";   // 1.0.65
import { S, ouvrir, appCatalogue, dialogues, rendre, toast } from "./noyau.js";
import { esc, ic } from "./outils.js";
import { agir, lireMuet, session } from "./api.js";
import { ouvrirHorloge } from "./horloge.js";       // 1.0.57
import { dureeCourte, ouvrirTableau, tableau } from "./tableau.js";       // 1.0.68
import { ouvrirRappels } from "./quotidien.js";
import { ouvrirMatin } from "./vues/matin.js";      // 1.0.57
import { MODES_UI, ouvrirMode } from "./vues/donnees.js";   // 1.0.59 : modes en un bouton
import { ouvrirParler } from "./vues/parler.js";              // 1.0.61 : « Parler à la tour »
import { invites } from "./ecran.js";
import { NOMS as MORCEAUX } from "./musique-partitions.js";
import { commanderMusique, jouerPlaylist, lireLesTitres } from "./musique.js";
import { ouvrirArranger } from "./disposition.js";
import { ACTIONS as ACTIONS_FAV, PAGES as PAGES_FAV, etoile, ouvrirFavoris } from "./favoris.js";
import { actionsScene } from "./scene-tour.js";

// ------------------------------------------------------------------------------------------------ recherche
export const simple = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/œ/g, "oe").replace(/[’']/g, " ");
/** Une faute d'une lettre : une de trop, une oubliée, une changée, ou deux voisines échangées. */
export function uneFaute(a, b) {
  if (a === b) return true;
  const la = a.length, lb = b.length;
  if (Math.abs(la - lb) > 1) return false;
  let i = 0;
  while (i < la && i < lb && a[i] === b[i]) i++;
  if (la === lb) return a.slice(i + 1) === b.slice(i + 1) || (a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2));
  return la > lb ? a.slice(i + 1) === b.slice(i) : a.slice(i) === b.slice(i + 1);
}
const VIDES = new Set(["de", "du", "des", "la", "le", "les", "l", "un", "une", "d", "a", "au", "et", "en", "mon", "ma", "mes"]);
/** Un résultat est préparé une fois : ses mots, sans accent ni majuscule. */
function preparer(c) {
  const nom = simple(c.nom);
  return Object.assign(c, { _n: nom, _m: nom.split(/[^a-z0-9]+/).filter(Boolean), _s: simple(`${c.chemin || ""} ${c.mots || ""}`).split(/[^a-z0-9]+/).filter(Boolean) });
}
function note(c, mots, phrase) {
  let total = c._n === phrase ? 60 : c._n.startsWith(phrase) ? 40 : c._n.includes(phrase) ? 15 : 0;
  for (const m of mots) {
    let n = 0;
    for (const w of c._m) { const x = w === m ? 100 : w.startsWith(m) ? 85 : m.length > 2 && w.includes(m) ? 55 : m.length > 3 && (uneFaute(m, w) || (w.length > m.length && uneFaute(m, w.slice(0, m.length)))) ? 35 : 0; if (x > n) n = x; }
    if (n < 45) for (const w of c._s) { const x = w === m ? 45 : w.startsWith(m) ? 38 : m.length > 3 && uneFaute(m, w) ? 18 : 0; if (x > n) n = x; }
    if (!n) return 0;
    total += n;
  }
  return total / mots.length + total / 1000;
}

// ------------------------------------------------------------------------------------------------ ce qu'on peut trouver
const aller = (h) => () => { location.hash = h; };
const plusTard = (fn) => () => setTimeout(fn, 0);                    // un dialogue s'ouvre après la fermeture de la palette
const RE_ID = /^[0-9a-f]{8}$/;
const l = (v, n) => (Array.isArray(v) ? v : []).filter((x) => x && typeof x === "object").slice(0, n);
const t = (v, n = 80) => (typeof v === "string" ? v.slice(0, n) : "");
const page = (chemin, nom, icone, h, mots = "") => ({ groupe: "Pages", chemin, nom, icone, mots, aller: aller(`#/${h}`), cle: `p:${h}:${nom}`, fav: Object.hasOwn(PAGES_FAV, h) ? ["page", h] : null });

// (id de section, libellé, mots) — les sections de vues/reglages.js
const REGLAGES = [
  ["general", "Général", "écran luminosité nuit heure son wifi bluetooth veille rotation nom"], ["photos", "Cadre photo", "photos de l'écran albums"], ["apparence", "Apparence", "thème clair sombre couleur accent teinte"],
  ["musique", "Musique", "flash info playlist voix volume morceaux titres"], ["perso", "Perso", "agenda calendrier rappels du jour"], ["iphone", "iPhone"], ["mises-a-jour", "Mises à jour", "version paquet"], ["donnees", "Données 4G", "forfait consommation"],
  ["sauvegarde", "Sauvegarde", "copie pc"], ["notifications", "Notifications", "discord ntfy alertes"], ["raccourcis-siri", "Raccourcis Siri", "jeton"], ["agents", "Agents", "cerveau canal claude"], ["acces", "Accès à distance", "tailscale https"],
  ["visiteurs", "Espace visiteurs", "lien amis"], ["ventilateur", "Ventilateur", "vitesse silence"], ["alimentation", "Redémarrer, éteindre", "arrêt reboot"],
  ["code-pin", "Code PIN", "mot de passe sécurité verrou"], ["badges", "Badges"], ["terminal", "Terminal"], ["diagnostic", "Diagnostic", "contrôles panne"], ["journal", "Journal d'activité", "historique actions"],
  ["a-propos", "À propos", "version licence"],
];
function fixes() {
  const c = [];
  const P = (...a) => c.push(page(...a));
  P("Menu", "Accueil", "house", "accueil"); P("Menu", "Apps", "layout-grid", "apps", "catalogue installer docker"); P("Menu", "Stockage", "hard-drive", "stockage", "disque place usb"); P("Menu", "Réseau", "network", "reseau", "wifi débit appareils pc réveil");
  P("Menu", "Agents", "bot", "agents", "bureaux équipe"); P("Menu", "Historique", "activity", "historique", "courbes température"); P("Menu", "iPhone", "smartphone", "iphone"); P("Menu", "Terminal", "terminal", "terminal", "ssh commande"); P("Menu", "Réglages", "settings", "reglages");
  for (const [nom, icone, mots] of [["Écran de la tour (télécommande)", "tv", ""], ["Message sur l'écran", "message-square", ""], ["Veilleuse", "lightbulb", "teinte lumière"], ["Mode Invités", "users", ""], ["Carte Wi-Fi invités", "qr-code", ""], ["Carrousel et économiseur d'écran", "layers", ""]]) P("Écran de la tour", nom, icone, "ecran", mots);
  for (const [nom, icone, o] of [["Liste de courses", "shopping-basket", "courses"], ["Pomodoro", "timer", "pomodoro"], ["Anniversaires et dates", "cake", "dates"], ["Météo sur 7 jours, soleil et lune", "cloud-sun", "meteo"], ["Alertes gel, pluie, canicule", "umbrella", "meteo"], ["Résumé du soir", "bell", "soir"], ["Exporter les rappels (.ics)", "calendar", "dates"]]) P("Quotidien", nom, icone, `quotidien/${o}`);
  if (S.etat?.jeux) for (const [nom, icone, o] of [["Serveurs de jeu", "gamepad-2", "serveur"], ["Joueurs, liste blanche, temps de jeu", "users", "joueurs"], ["Archives des mondes Minecraft", "archive", "mondes"], ["Arrêt automatique et réveil du serveur", "moon", "reglages"]]) P("Serveurs de jeu", nom, icone, `jeux/${o}`);
  for (const [nom, icone, o] of [["Scène et fun", "sparkles", "chat"], ["Le chat : gamelle, accessoires", "heart", "chat"], ["Mini-jeux (2048, paires, morpion)", "joystick", "jeux"], ["Niveau de la tour et séries", "trophy", "niveau"], ["Missions avec une date limite", "clipboard-list", "missions"],
    ["Bulletin des agents", "newspaper", "bulletin"], ["Mémoire des agents", "brain", "memoire"], ["Mon année avec la tour", "calendar", "annee"], ["Décors et événements, ambiance sonore, astuce du jour", "palette", "decor"]]) P("Scène et fun", nom, icone, `scene/${o}`);
  for (const [nom, icone, o] of [["Tous les Pi côte à côte", "server", "pi"], ["Carte de la maison, pièces", "house", "maison"], ["Sondes de disponibilité (box, NAS, site)", "radio-tower", "sondes"], ["Bilan de sécurité, ports ouverts, double confirmation", "shield-check", "securite"],
    ["Journal des connexions, sessions ouvertes", "key-round", "connexions"], ["Code d'invité temporaire", "users", "invites"], ["Exporter, importer la configuration (changer de Pi)", "archive", "config"]]) P("Labo", nom, icone, `labo/${o}`);
  P("Menu", "Routines", "workflow", "routines");
  for (const [nom, icone, o] of [["Automatisations (si… alors…)", "zap", "autos"], ["Présence de mon téléphone, mode Absent automatique", "smartphone", "presence"], ["Sauvegarde de la nuit", "moon", "pc"], ["Réveiller ou éteindre le PC à heure fixe", "laptop", "pc"], ["Archive des photos du cadre", "images", "pc"]]) P("Routines", nom, icone, `routines/${o}`);
  P("Rapports", "Rapport du mois", "chart-column", "rapport"); P("Rapports", "Rapport de la semaine", "calendar", "rapport/semaine"); P("Rapports", "Journal des alertes", "bell", "alertes"); P("Apps", "Santé des apps", "heart-pulse", "apps/sante", "mémoire limites horaires");
  P("Santé", "Santé du Pi (tout vérifier)", "heart-pulse", "sante", "diagnostic"); P("Santé", "Ce que la tour va faire (agenda)", "calendar", "sante/agenda", "prévu"); P("Santé", "Journal du service", "scroll-text", "sante/journal");
  for (const [id, nom, mots] of REGLAGES) c.push({ groupe: "Réglages", chemin: "Réglages", nom, mots, icone: "settings", aller: aller(`#/reglages/${id}`), cle: `r:${id}`, fav: Object.hasOwn(PAGES_FAV, `reglages/${id}`) ? ["page", `reglages/${id}`] : null });
  for (const [nom, mots, id] of [["Économie de données", "4g forfait", "donnees"], ["Thème clair ou sombre", "apparence jour nuit automatique", "apparence"], ["Playlists du matin et du soir", "musique", "musique"], ["Flash info : source, voix, heures", "titres actualités", "musique"], ["Photos de l'écran (cadre photo)", "", "photos"], ["Verrouillage automatique", "session inactivité", "code-pin"]]) c.push({ groupe: "Réglages", chemin: `Réglages › ${REGLAGES.find((r) => r[0] === id)[1]}`, nom, mots, icone: "settings", aller: aller(`#/reglages/${id}`), cle: `r:${id}:${nom}` });
  // --- ce qu'on fait souvent
  const A = (nom, icone, faire, mots = "", fav = null) => c.push({ groupe: "Actions", chemin: "Action", nom, icone, mots, aller: faire, cle: `a:${nom}`, fav });
  for (const [id, nom, icone] of MODES_UI) A(id === "normal" ? "Mode normal" : `Mode ${nom}`, icone, plusTard(() => ouvrirMode(id)), "", ACTIONS_FAV[`mode-${id}`] ? ["action", `mode-${id}`] : null);
  A("Lancer la musique", "play", () => commanderMusique("lecture"), "lecture chanson son", ["action", "musique-lecture"]); A("Couper la musique", "pause", () => commanderMusique("pause"), "pause arrêter silence stop", ["action", "musique-pause"]);
  A("Musique suivante", "skip-forward", () => commanderMusique("suivant"), "morceau suivant chanson", ["action", "musique-suivant"]); A("Lire les titres maintenant", "newspaper", () => lireLesTitres(), "flash info actualités nouvelles", ["action", "flash"]);
  A("Allumer la veilleuse", "lightbulb", ACTIONS_FAV.veilleuse[2], "lumière nuit", ["action", "veilleuse"]); A("Éteindre la veilleuse", "moon", ACTIONS_FAV["veilleuse-eteindre"][2], "lumière", ["action", "veilleuse-eteindre"]);
  A("Minuteur et réveil", "timer", plusTard(ouvrirHorloge), "alarme sonnerie"); A("Rappels", "list-todo", plusTard(ouvrirRappels), "ajouter rendez-vous"); A("Post-it et comptes à rebours", "sticky-note", plusTard(() => ouvrirTableau()), "tableau note"); A("Rapport du matin", "sunrise", plusTard(ouvrirMatin));
  A("Galerie de photos", "images", plusTard(() => ouvrirGalerie())); A("Parler à la tour", "message-circle", plusTard(() => ouvrirParler()), "commande phrase"); A("Arranger l'accueil", "layout-dashboard", plusTard(() => { location.hash = "#/accueil"; setTimeout(ouvrirArranger, 0); }), "tuiles disposition widgets ordre taille masquer"); A("Ranger les favoris", "star", plusTard(ouvrirFavoris), "épingler raccourcis");
  if (typeof actionsScene["sc-gamelle"] === "function") A("Remplir la gamelle du chat", "heart", () => actionsScene["sc-gamelle"]({}), "croquettes");
  return c;
}

// Les rubriques qui se lisent : [route, à lire ?, ce qu'on en fait]. Une route refusée à cet appelant ne donne rien, sans un mot.
const SOURCES = [
  ["/api/routines", () => true, (r) => [
    ...l(r.routines || r.ecran, 20).filter((x) => RE_ID.test(x.id)).map((x) => ({ groupe: "Routines", chemin: "Lancer la routine", nom: t(x.nom, 30), icone: "workflow", cle: `rt:${x.id}`, fav: ["routine", x.id], aller: () => lancerRoutine(x.id) })),
    ...l(r.autos, 20).map((x) => ({ groupe: "Automatisations", chemin: `Routines › Si… alors…${x.actif === false ? " · éteinte" : ""}`, nom: t(x.nom, 40), icone: "zap", cle: `au:${t(x.id, 8)}`, aller: aller("#/routines/autos") }))]],
  ["/api/quotidien", () => true, (r) => [
    ...l(r.rappels, 60).filter((x) => x.frequence !== "annee").map((x) => ({ groupe: "Rappels et dates", chemin: `Rappel · ${t(x.heure, 5)}`, nom: t(x.nom, 60), icone: "list-todo", cle: `ra:${t(x.id, 8)}`, aller: plusTard(ouvrirRappels) })),
    ...l(r.anniversaires, 60).map((x) => ({ groupe: "Rappels et dates", chemin: `Dates · ${x.jours === 0 ? "aujourd'hui" : `dans ${Number(x.jours) || 0} jours`}`, nom: t(x.nom, 60), icone: "cake", mots: "anniversaire fête", cle: `an:${t(x.id, 8)}`, aller: aller("#/quotidien/dates") }))]],
  ["/api/courses", () => true, (r) => l(r.articles, 100).map((x) => ({ groupe: "Courses", chemin: x.coche ? "Liste de courses · coché" : "Liste de courses", nom: `${t(x.nom, 60)}${x.quantite ? ` (${t(x.quantite, 20)})` : ""}`, icone: "shopping-basket", cle: `co:${t(x.id, 8)}`, aller: aller("#/quotidien/courses") }))],
  ["/api/scene", () => true, (r) => l(r.echeances, 40).map((x) => ({ groupe: "Missions", chemin: `Mission · ${x.faite ? "faite" : `pour le ${t(x.date, 10).split("-").reverse().slice(0, 2).join("/")}`}`, nom: t(x.tache, 90), icone: "clipboard-list", cle: `mi:${t(x.id, 8)}`, aller: aller("#/scene/missions") }))],
  ["/api/appareils", () => true, (r) => l(r.appareils, 200).map((x) => ({ groupe: "Appareils", chemin: `Réseau · ${x.en_ligne ? "en ligne" : "absent"}${x.ip ? ` · ${t(x.ip, 40)}` : ""}`, nom: t(x.nom_perso || x.nom || x.nom_auto || x.fabricant, 60) || "Appareil inconnu", mots: `${t(x.ip, 40)} ${t(x.mac, 17)} ${t(x.fabricant, 40)}`, icone: "wifi", cle: `ap:${t(x.mac, 17)}`, aller: aller("#/reseau") }))],
  ["/api/sondes", () => true, (r) => l(r.cibles, 40).map((x) => ({ groupe: "Sondes", chemin: `Labo › Sondes · ${{ ok: "répond", ko: "ne répond pas", arretee: "arrêtée" }[x.etat] || "en attente"}`, nom: t(x.nom, 60), icone: "radio-tower", cle: `so:${t(x.id, 8)}`, aller: aller("#/labo/sondes") }))],
  ["/api/playlists", () => Boolean(S.etat?.musique?.pl), (r) => l(r.playlists, 8).filter((x) => RE_ID.test(x.id)).map((x) => ({ groupe: "Musique", chemin: `Playlist · ${l(x.morceaux, 0).length || (x.morceaux || []).length} morceaux`, nom: t(x.nom, 30), mots: "playlist écouter", icone: "disc-3", cle: `pl:${x.id}`, fav: ["playlist", x.id], aller: () => jouerPlaylist(x.id) }))],
];
async function lancerRoutine(id) {
  const r = await agir("/api/routines", { action: "lancer", id });
  toast(typeof r.texte === "string" ? r.texte.slice(0, 200) : "C'est fait.", "ok");
}
/** Ce que l'état et le catalogue, déjà chargés, contiennent. */
function dEtat() {
  const c = [], e = S.etat || {}, vus = new Set();
  for (const n of e.noeuds || []) for (const a of n.apps || []) {
    if (!a?.id || vus.has(a.id)) continue;
    vus.add(a.id);
    const brut = a.url_https || a.url || "", url = /^https?:\/\//i.test(brut) ? brut : null;      // on n'ouvre qu'une vraie URL http(s)
    c.push({ groupe: "Apps", chemin: url ? "Ouvrir l'app installée" : "App installée", nom: t(appCatalogue(a.id)?.nom || a.id, 60), icone: "layout-grid", cle: `app:${a.id}`, fav: ["app", a.id], aller: url ? () => window.open(url, "_blank", "noopener") : aller(`#/apps/${encodeURIComponent(a.id)}`) });
  }
  for (const a of S.apps?.catalogue || []) if (a?.id && !vus.has(a.id)) c.push({ groupe: "Catalogue", chemin: "Apps › Catalogue", nom: t(a.nom, 60), mots: `${t(a.categorie, 40)} ${t(a.resume || a.description, 120)}`, icone: "layout-grid", cle: `cat:${a.id}`, fav: ["app", a.id], aller: aller(`#/apps/${encodeURIComponent(a.id)}`) });
  for (const f of tableau(e).favoris) c.push({ groupe: "Actions", chemin: "Minuteur favori", nom: `Minuteur ${f.nom} (${dureeCourte(f.duree_s)})`, icone: "timer", cle: `mn:${f.id}`, fav: ["minuteur", f.id], aller: () => lancerMinuteur(f.duree_s, f.nom) });
  for (const a of l(e.agents?.equipe, 6)) c.push({ groupe: "Agents", chemin: "Agents › Équipe", nom: t(a.nom, 40), mots: t(a.role, 60), icone: "bot", cle: `ag:${t(a.id, 12)}`, aller: aller("#/agents") });
  if (e.agents?.mission?.tache) c.push({ groupe: "Missions", chemin: "Mission de l'équipe", nom: t(e.agents.mission.tache, 90), icone: "clipboard-list", cle: "mi:equipe", aller: aller("#/agents") });
  for (const s of l(e.jeux?.serveurs, 6)) c.push({ groupe: "Serveurs de jeu", chemin: `Serveur · ${s.en_ligne ? `${Number(s.joueurs) || 0} joueur${s.joueurs > 1 ? "s" : ""}` : "à l'arrêt"}`, nom: t(s.nom, 60), mots: "minecraft jeu", icone: "gamepad-2", cle: `je:${t(s.id, 40)}`, aller: aller("#/jeux/serveur") });
  MORCEAUX.forEach((nom, i) => c.push({ groupe: "Musique", chemin: "Écouter ce morceau", nom, mots: "morceau musique", icone: "music", cle: `mo:${i}`, aller: () => import("./musique.js").then((m) => m.actionsMusique["musique-choisir"]({ i })) }));
  return c;
}
async function lancerMinuteur(duree_s, nom = "") {
  const r = await agir("/api/horloge", { action: "minuteur", duree_s, ...(nom ? { nom } : {}) });
  if (S.etat && r) S.etat.horloge = r;
  toast(`Minuteur de ${dureeCourte(duree_s)} lancé.`, "ok");
}
/** « minuteur 10 min », « timer 1 h 30 », « 45 s », « volume 30 » : une action faite sur mesure. */
export function surMesure(q) {
  const s = simple(q).trim();
  let m = /^(?:lance[r]? )?(?:un )?(?:(?:minuteur|minuterie|timer|compte a rebours) )?(?:de )?(?:(\d{1,2}) ?h(?:eures?)?(?: ?(\d{1,2}))?|(\d{1,4}) ?(min(?:utes?)?|mn|s|sec(?:ondes?)?))$/.exec(s);
  if (!m && /^(?:lance[r]? )?(?:un )?(?:minuteur|timer) (?:de )?\d{1,3}$/.test(s)) m = [0, 0, 0, /(\d+)$/.exec(s)[1], "min"];
  if (m) {
    const d = m[1] ? Number(m[1]) * 3600 + Number(m[2] || 0) * 60 : Number(m[3]) * (/^s/.test(m[4]) ? 1 : 60);
    if (d >= 10 && d <= 86400) return { groupe: "Actions", chemin: "Action", nom: `Lancer un minuteur de ${dureeCourte(d)}`, icone: "timer", aller: () => lancerMinuteur(d) };
  }
  m = /^(?:volume|son|musique)(?: a| de la musique a?)? ?(\d{1,3}) ?%?$/.exec(s);
  if (m && Number(m[1]) <= 100) return { groupe: "Actions", chemin: "Action", nom: `Volume de la musique à ${Number(m[1])} %`, icone: "volume-2", aller: () => commanderMusique("volume", Number(m[1])) };
  return null;
}

// ------------------------------------------------------------------------------------------------ données lues, récents
const CACHE_MS = 30000;
const K = { a: 0, qui: "", lus: [], fixes: null, tout: null, enCours: null, tour: 0 };
const quiSuisJe = () => `${session.demo}|${session.jeton || ""}|${session.auth?.local}|${session.auth?.connecte}|${session.auth?.session_pin}`;
function vider() { K.a = 0; K.lus = []; K.tout = null; }
/** Verrouillage, déconnexion, mode Invités (main.js) : la fenêtre se ferme, et rien de ce qui a été lu ou choisi ne reste (A74-03, A74-06). */
export function oublier() {
  vider(); K.qui = ""; K.tour += 1;
  dialogues.find((d) => d.palette)?.fermer();
  try { sessionStorage.removeItem(CLE_RECENTS); } catch { /* sans mémoire */ }
}
window.addEventListener("ydz-deconnexion", oublier);
function charger() {
  const qui = quiSuisJe();
  if (qui !== K.qui) { vider(); K.qui = qui; }
  if (Date.now() - K.a < CACHE_MS || K.enCours) return;
  K.a = Date.now();
  let reste = SOURCES.length;
  const neufs = [], tour = K.tour;
  K.enCours = Promise.all(SOURCES.map(([route, lireQuand, faire], i) => (lireQuand() ? lireMuet(route).then((r) => { neufs[i] = faire(r || {}); }) : Promise.resolve()).catch(() => { neufs[i] = []; }).finally(() => {
    reste -= 1;
    if (K.qui !== qui || K.tour !== tour) return;             // oubliée entre-temps : une réponse en retard ne remplit rien
    K.lus = neufs.flat().filter((c) => c && c.nom);
    K.tout = null;
    if (!reste || reste % 3 === 0) rendre();
  }))).finally(() => { K.enCours = null; rendre(); });
}
function tout() {
  K.tout ||= [...fixes(), ...dEtat(), ...K.lus].map(preparer);
  return K.tout;
}
const CLE_RECENTS = "ydz_recherche_recents";
try { localStorage.removeItem(CLE_RECENTS); } catch { /* une version d'essai de la 1.0.74 les gardait là, avec des identifiants */ }
// Un récent : [rubrique, nom, destination]. Ni identifiant, ni adresse, ni ce qui a été tapé ; dans la mémoire de l'onglet seulement (A74-03).
const empreinte = (c) => [c.groupe, c.nom, c.chemin.replace(/ ·.*$/, "")];
const recents = () => { try { const r = JSON.parse(sessionStorage.getItem(CLE_RECENTS) || "[]"); return Array.isArray(r) ? r.filter((x) => Array.isArray(x) && x.length === 3 && x.every((y) => typeof y === "string")).slice(0, 6) : []; } catch { return []; } };
function retenir(c) {
  if (!c.cle) return;
  const e = empreinte(c), k = e.join("|");
  try { sessionStorage.setItem(CLE_RECENTS, JSON.stringify([e, ...recents().filter((x) => x.join("|") !== k)].slice(0, 6))); } catch { /* sans mémoire */ }
}

const GROUPES = ["Actions", "Pages", "Réglages", "Apps", "Routines", "Musique", "Rappels et dates", "Courses", "Missions", "Agents", "Serveurs de jeu", "Appareils", "Sondes", "Automatisations", "Catalogue"];
const PAR_GROUPE = 5, EN_TOUT = 40;
/** [{ titre, l: [résultats], plus }] pour une recherche ; le groupe du meilleur résultat passe devant. */
export function chercher(q, liste = tout()) {
  const phrase = simple(q).trim().replace(/\s+/g, " ");
  if (!phrase) {
    const par = new Map(liste.filter((c) => c.cle).map((c) => [empreinte(c).join("|"), c])), r = recents().map((e) => par.get(e.join("|"))).filter(Boolean);
    return [...(r.length ? [{ titre: "Récents", l: r, plus: 0 }] : []), { titre: "Pages", l: liste.filter((c) => c.chemin === "Menu").slice(0, 8), plus: 0 },
      { titre: "Actions", l: liste.filter((c) => c.groupe === "Actions" && c.chemin === "Action").slice(0, 7), plus: 0 }];
  }
  const tous = phrase.split(/[^a-z0-9]+/).filter(Boolean), utiles = tous.filter((m) => !VIDES.has(m)), mots = utiles.length ? utiles : tous;
  const groupes = new Map();
  if (mots.length) for (const c of liste) {
    const n = note(c, mots, phrase);
    if (n < 15) continue;
    if (!groupes.has(c.groupe)) groupes.set(c.groupe, []);
    groupes.get(c.groupe).push([n, c]);
  }
  const out = [...groupes].map(([titre, x]) => { x.sort((a, b) => b[0] - a[0]); return { titre, note: x[0][0], l: x.slice(0, PAR_GROUPE).map((y) => y[1]), plus: Math.max(0, x.length - PAR_GROUPE) }; })
    .sort((a, b) => Math.round((b.note - a.note) / 12) || GROUPES.indexOf(a.titre) - GROUPES.indexOf(b.titre));
  const m = surMesure(q);
  if (m) { const a = out.find((g) => g.titre === "Actions"); if (a) { out.splice(out.indexOf(a), 1); a.l = [m, ...a.l].slice(0, PAR_GROUPE); out.unshift(a); } else out.unshift({ titre: "Actions", l: [m], plus: 0 }); }
  let place = EN_TOUT;
  const r = out.map((g) => { const x = { ...g, l: g.l.slice(0, Math.max(0, place)) }; place -= x.l.length; return x; }).filter((g) => g.l.length);
  // 1.0.61 : une phrase (au moins deux mots) peut être dite à la tour, en dernière proposition (ou seule) : jamais envoyée sans ce choix
  const dite = String(q || "").trim();
  if (dite.split(/\s+/).length >= 2 && dite.length <= 200) r.push({ titre: "Parler", l: [{ chemin: "Parler à la tour", nom: `Dire à la tour : « ${dite} »`, icone: "message-circle", aller: plusTard(() => ouvrirParler(dite)) }], plus: 0 });
  return r;
}

// ------------------------------------------------------------------------------------------------ la fenêtre
export function ouvrirPalette() {
  if (S.affichage || invites().restreint || session.verrouille || dialogues.some((d) => d.palette)) return undefined;      // écran sans clavier, invités, appareil verrouillé
  K.tout = null;
  charger();
  const d = ouvrir({
    palette: true, classe: "palette",
    donnees: { q: "", sel: 0 },
    surFermer: () => { document.removeEventListener("keydown", surTouche, true); },
    rendu: (dlg) => {
      const q = dlg.donnees.q;
      if (q !== dlg._q) { dlg.donnees.sel = 0; dlg._q = q; dlg._haut = true; }
      if (dlg._calcul !== q || dlg._liste !== K.tout) { dlg._groupes = chercher(q); dlg._calcul = q; dlg._liste = K.tout; }
      const res = dlg._res = dlg._groupes.flatMap((g) => g.l);
      dlg.donnees.sel = Math.min(dlg.donnees.sel, Math.max(0, res.length - 1));
      let i = -1;
      return `
        <div class="palette-tete">${ic("search")}<input type="text" class="palette-champ" data-cle="palette-champ" data-champ="q" data-rendre placeholder="Chercher partout : page, app, routine, réglage…" aria-label="Rechercher" role="combobox" aria-expanded="true" aria-controls="palette-liste" aria-activedescendant="palette-${dlg.donnees.sel}" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="200" inputmode="${S.clavier ? "none" : "search"}" enterkeyhint="go">
          <button type="button" class="btn rond discret" data-action="fermer" aria-label="Fermer">${ic("x")}</button></div>
        <div class="palette-liste" id="palette-liste" data-cle="palette-liste" role="listbox" aria-label="Résultats">
          ${res.length ? dlg._groupes.map((g) => `<section data-cle="pg-${esc(g.titre)}"><h3>${esc(g.titre)}${g.plus ? `<small>${g.plus} de plus : précise</small>` : ""}</h3>
            ${g.l.map((c) => { i += 1; return `<div class="palette-ligne${i === dlg.donnees.sel ? " actif" : ""}" data-cle="pi-${esc(c.cle || c.nom)}" id="palette-${i}" role="option" aria-selected="${i === dlg.donnees.sel}"><button type="button" class="palette-item${i === dlg.donnees.sel ? " actif" : ""}" data-action="aller-palette" data-i="${i}" tabindex="-1">
              ${ic(c.icone)}<span class="palette-textes"><span class="palette-nom">${esc(c.nom)}</span><span class="palette-cat">${esc(c.chemin)}</span></span></button>${c.fav ? etoile(c.fav[0], c.fav[1], c.nom) : ""}</div>`; }).join("")}</section>`).join("") : `<p class="palette-vide">${K.enCours ? "Recherche…" : "Aucun résultat. Essaie un mot plus court."}</p>`}
        </div>
        <div class="palette-pied">${ic("corner-down-left")}<span>ouvrir · ↑↓ choisir · Échap fermer · l'étoile épingle dans les favoris</span></div>`;
    },
    actions: { "aller-palette"({ i }) { return activer(d, Number(i)); } },
  });
  function surTouche(ev) {
    if (dialogues[dialogues.length - 1] !== d || ev.isComposing) return;
    const n = (d._res || []).length, bouge = { ArrowDown: 1, ArrowUp: -1, PageDown: 5, PageUp: -5 }[ev.key];
    if (bouge) {
      ev.preventDefault(); ev.stopPropagation();
      if (n) d.donnees.sel = Math.abs(bouge) === 1 ? (d.donnees.sel + bouge + n) % n : Math.max(0, Math.min(n - 1, d.donnees.sel + bouge));
      rendre();
      requestAnimationFrame(() => requestAnimationFrame(() => document.getElementById(`palette-${d.donnees.sel}`)?.scrollIntoView({ block: "nearest" })));
    } else if (ev.key === "Enter" && !ev.target.closest?.(".favori-etoile, .palette-tete .btn")) {
      ev.preventDefault(); ev.stopPropagation();
      // Entrée tapée avant le dessin de la dernière lettre : c'est ce qui est écrit qui compte, jamais l'ancienne liste
      const q = document.querySelector(".palette-champ")?.value ?? d._calcul;
      if (q !== d._calcul) { d._res = chercher(q).flatMap((g) => g.l); d.donnees.sel = 0; }
      activer(d, d.donnees.sel);
    }
  }
  document.addEventListener("keydown", surTouche, true);
  requestAnimationFrame(() => { try { document.querySelector(".palette-champ")?.focus(); } catch { /* le focus peut échouer, sans gravité */ } });
  return d;
}

async function activer(d, i) {
  const c = (d._res || [])[i];
  if (!c) return;
  retenir(c);
  d.fermer();
  try { await c.aller(); } catch (e) { if (e?.code !== "annule") toast(e?.message || "Ça n'a pas marché.", "erreur"); }
}

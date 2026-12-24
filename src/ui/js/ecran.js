// Écran vivant (1.0.68) : ce que l'écran de la tour montre par-dessus ses pages, et quelle page il montre.
//
// Contrat : ydz/ecran_vivant.py (bloc « ecran_vivant » de l'état, POST /api/ecran-vivant), ydz/invites.py (bloc « invites »),
// ydz/agenda.py WifiInvite (bloc « wifi_invite » : `carte`, puis GET /api/wifi-invite/qr, servi au seul écran).
//
// Ordre des calques (ydz.css, « 1.0.68 — ordre des calques ») :
//   alerte critique > sonnerie et lever de soleil > carte Wi-Fi > message > carte de rappel > veilleuse > économiseur >
//   carrousel. Exception (A68-02) : pendant une alerte critique, la carte de rappel et son « Fait » restent devant. Une alerte critique ne laisse commencer ni message ni économiseur ; par-dessus une sonnerie ou une veilleuse, elle
//   tient en une bande en haut, qui ne prend pas le toucher (« Arrêter » reste sous le doigt).
//
// Léger pour le Pi : rien n'est animé en JS. Les calques sont des éléments CSS (transform et opacity seulement), en pause quand
// l'écran est en veille ou la page cachée, immobiles si « mouvement réduit » est demandé. Un seul minuteur, une fois par
// seconde, décide de l'économiseur et de la vitrine.
//
// L'écran tactile en interface complète n'a pas de pages qui tournent : pour le cadre, la scène, l'agenda ou le carrousel, il
// passe en « vitrine » (la même vue que l'écran d'affichage), qu'un toucher referme. En mode Invités, il y reste.
import { esc, ic } from "./outils.js";
import { S, btn, rendre, toast, dialogues, enteteDialogue, ouvrir } from "./noyau.js";
import { agir, lire, session } from "./api.js";
import { maintenantTour, sonnerieEnCours } from "./horloge.js";
import { quotidien } from "./quotidien.js";
import { galerieOuverte } from "./galerie.js";

const RE_ID = /^[0-9a-f]{8}$/;
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
export const PAGES = [                        // télécommande : liste FERMÉE (la même que le démon)
  ["accueil", "Accueil", "house"], ["cadre", "Cadre photo", "images"], ["scene", "Bureaux", "bot"],
  ["agenda", "Agenda", "calendar"], ["musique", "Musique", "music"], ["veilleuse", "Veilleuse", "lightbulb"],
  ["courses", "Courses", "shopping-basket"], ["pomodoro", "Pomodoro", "timer"],                                     // 1.0.69
  ["routines", "Routines", "workflow"],                                                                             // 1.0.71
  ["jeux", "Serveurs de jeu", "gamepad-2"],                                                                         // 1.0.70
];
export const PRIVEES = ["agenda", "courses", "pomodoro", "jeux", "routines"];      // jamais en mode Invités (le démon refuse aussi)
export const PAGES_CARROUSEL = [["accueil", "Accueil"], ["cadre", "Cadre photo"], ["scene", "Bureaux"], ["agenda", "Agenda"], ["meteo", "Météo et maison"], ["courses", "Courses"]];
export const TEINTES = [["bougie", "Bougie"], ["ambre", "Ambre"], ["peche", "Pêche"], ["corail", "Corail"], ["rose", "Rose"], ["miel", "Miel"]];
export const INTENSITES = [["faible", "Faible"], ["moyenne", "Moyenne"], ["forte", "Forte"]];
export const ECONOMISEURS = [["aucun", "Rien", "circle-slash"], ["volets", "Horloge à volets", "clock"], ["etoiles", "Ciel étoilé", "sparkles"], ["aquarium", "Aquarium", "fish"]];
const NOM_PAGE = { accueil: "tour", cadre: "photos", scene: "agents", agenda: "jour", musique: "musique", meteo: "maison", courses: "courses", pomodoro: "pomodoro", jeux: "jeux", routines: "routines" };
const PAUSE_MS = 120000;                      // un toucher met le carrousel en pause 2 minutes

const texte = (v, n) => (typeof v === "string" ? v.slice(0, n) : "");
const entier = (v) => Number.isSafeInteger(v);
const dans = (v, liste, defaut) => (liste.some(([x]) => x === v) ? v : defaut);

// ------------------------------------------------------------------------------------------------ état reçu
/** Le bloc « ecran_vivant », revérifié (formes inattendues : ignorées). */
export function vivant(e = S.etat) {
  const v = e?.ecran_vivant && typeof e.ecran_vivant === "object" ? e.ecran_vivant : {};
  const m = v.message, l = v.veilleuse, c = v.carrousel || {}, k = v.economiseur || {}, t = v.tele || {};
  return {
    message: m && RE_ID.test(m.id) && texte(m.texte, 200) ? { id: m.id, texte: texte(m.texte, 200), depuis: entier(m.depuis) ? m.depuis : 0, fin: entier(m.fin) ? m.fin : null, par: m.par === "siri" ? "siri" : "interface" } : null,
    attente: entier(v.attente) ? v.attente : 0,
    file: (Array.isArray(v.file) ? v.file : []).filter((x) => x && RE_ID.test(x.id)).slice(0, 5).map((x) => ({ id: x.id, texte: texte(x.texte, 200) })),
    tele: { n: entier(t.n) ? t.n : 0, page: dans(t.page, PAGES, null), decal: entier(t.decal) ? t.decal : 0 },
    veilleuse: l && RE_ID.test(l.id) ? { id: l.id, teinte: dans(l.teinte, TEINTES, "bougie"), intensite: dans(l.intensite, INTENSITES, "moyenne"), fin: entier(l.fin) ? l.fin : null } : null,
    non_montres: (Array.isArray(v.non_montres) ? v.non_montres : []).filter((x) => x && RE_ID.test(x.id)).slice(0, 5).map((x) => ({ id: x.id, texte: texte(x.texte, 200), quand: entier(x.quand) ? x.quand : 0 })),
    eveil: v.eveil === true,
    carrousel: { actif: c.actif === true, pages: PAGES_CARROUSEL.map(([x]) => x).filter((x) => Array.isArray(c.pages) && c.pages.includes(x)), duree_s: entier(c.duree_s) ? Math.min(600, Math.max(30, c.duree_s)) : 60 },
    economiseur: { type: dans(k.type, ECONOMISEURS, "aucun"), minutes: entier(k.minutes) ? k.minutes : 5 },
    ecran: { present: v.ecran?.present === true, en_veille: v.ecran?.en_veille === true, nuit: v.ecran?.nuit === true, luminosite: entier(v.ecran?.luminosite) ? v.ecran.luminosite : null },
  };
}
/** Mode Invités : `actif` partout ; `restreint` : cet état a été réduit par la tour (écran sans code). */
export const invites = (e = S.etat) => ({ actif: e?.invites?.actif === true, restreint: e?.invites?.restreint === true, fin: entier(e?.invites?.fin) ? e.invites.fin : null, code: e?.invites?.code === true });

/** Cette page est-elle l'écran de la tour (ou son aperçu) ? Un téléphone ne montre ni message, ni veilleuse, ni économiseur. */
export const ecranTour = () => Boolean(S.affichage || (session.auth?.local && (!session.demo || Q.get("tour") === "1")));
/** La nuit de l'écran, sauf s'il a été rallumé (message, télécommande). */
export const deNuit = (e = S.etat) => e?.affichage?.nuit?.en_cours === true && !vivant(e).eveil;
const critique = (e = S.etat) => e?.tour?.etat === "crit";

// ------------------------------------------------------------------------------------------------ calques
const fermes = new Set();                     // messages et veilleuses fermés ici : ils partent tout de suite
const messageVisible = (e) => { const m = vivant(e).message; return m && !fermes.has(m.id) && !critique(e) && !deNuit(e) ? m : null; };
const veilleuseVisible = (e) => { const v = vivant(e).veilleuse; return v && !fermes.has(v.id) ? v : null; };
const rappelsVisibles = (e) => S.affichage && e?.affichage?.nuit?.en_cours !== true && Boolean(quotidien(e)?.cartes.length);

// --- carte Wi-Fi : la matrice est lue à part, seulement pendant la fenêtre ; elle n'est gardée que le temps de l'affichage
const W = { fin: null, clair: null, carte: null, enCours: false, fermee: null };
function suivreWifi(e) {
  const c = e?.wifi_invite?.carte;
  const fin = c && entier(c.fin) && c.fin > maintenantTour() ? c.fin : null;
  if (fin === null) { W.fin = W.carte = W.fermee = null; return; }
  if ((Math.abs((W.fin ?? 0) - fin) <= 3 && W.clair === c.clair) || W.enCours || !ecranTour() || !session.auth?.local) return;
  W.enCours = true;
  lire("/api/wifi-invite/qr").then((r) => {
    // A68-08 : sans matrice (réglage trop long pour un QR), la carte reste, en texte
    const m = Array.isArray(r?.matrice) && r.matrice.length === 0 ? [] : Array.isArray(r?.matrice) && r.matrice.length >= 21 && r.matrice.length <= 177 && r.matrice.every((l) => typeof l === "string" && l.length === r.matrice.length && /^[01]+$/.test(l)) ? r.matrice : null;
    W.fin = fin; W.clair = c.clair;
    W.carte = m ? { matrice: m, ssid: texte(r.ssid, 32), mdp: texte(r.mdp, 63), ouvert: r.securite === "nopass" } : null;
  }).catch(() => { W.fin = fin; W.clair = c.clair; W.carte = null; }).finally(() => { W.enCours = false; rendre(); });
}
const wifiVisible = (e) => (W.carte && W.fin > maintenantTour() && W.fermee !== W.fin && !critique(e) && !deNuit(e) ? W.carte : null);
/** Un QR code en SVG, fait ici d'une matrice vérifiée (des 0 et des 1). */
function qrSvg(m) {
  const n = m.length + 8;
  let d = "";
  m.forEach((l, y) => { for (const x of l.matchAll(/1+/g)) d += `M${x.index + 4} ${y + 4}h${x[0].length}v1h-${x[0].length}z`; });
  return `<svg class="ev-qr" viewBox="0 0 ${n} ${n}" shape-rendering="crispEdges" role="img" aria-label="QR code du Wi-Fi invités"><rect width="${n}" height="${n}" fill="#fff"/><path d="${d}" fill="#000"/></svg>`;
}
function carteWifi(c) {
  return `<div class="ev-calque ev-wifi" data-cle="ev-wifi" role="dialog" aria-label="Wi-Fi invités" data-action="ev-wifi-fermer">
    ${c.matrice.length ? `<div class="ev-wifi-code">${qrSvg(c.matrice)}</div>` : ""}
    <div class="ev-wifi-txt"><p class="ev-sur">${ic("wifi")}Wi-Fi invités</p><h1>${esc(c.ssid)}</h1>
      ${c.mdp ? `<p class="ev-mdp"><small>Mot de passe</small><code>${esc(c.mdp)}</code></p>` : ""}
      <p class="ev-aide">${c.matrice.length ? `Ouvre l'appareil photo de ton téléphone et vise le code${c.ouvert ? "" : " : pas de mot de passe à taper"}.` : `Choisis ce réseau dans les réglages Wi-Fi de ton téléphone${c.mdp || c.ouvert ? "" : " ; le mot de passe est à demander"}.`}</p>
      <p class="ev-pied">Se ferme à ${heureDe(W.fin)}, ou d'un toucher</p></div>
  </div>`;
}

const heureDe = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
function calqueMessage(m, attente) {
  const n = [...m.texte].length;
  return `<div class="ev-calque ev-message ${n <= 18 ? "court" : n <= 60 ? "moyen" : "long"}" data-cle="ev-m-${m.id}" role="alertdialog" aria-label="Message" data-action="ev-message-fermer" data-id="${m.id}">
    <p class="ev-sur">${ic("message-square")}${m.par === "siri" ? "Dicté à Siri" : m.par === "invite" ? "D'un invité" : "Message"} · ${heureDe(m.depuis)}</p>
    <p class="ev-texte">${esc(m.texte)}</p>
    <p class="ev-pied">${ic("touche")}Touche l'écran pour fermer${attente ? ` · ${attente} autre${attente > 1 ? "s" : ""} ensuite` : ""}</p>
  </div>`;
}
function calqueVeilleuse(v) {
  // A68-14 : un seul calque et AUCUNE animation : la lumière se décale d'un cran par minute (moins de 2 %), pour ne pas marquer
  // la dalle ; entre deux crans, le navigateur n'a rien à redessiner. Boucles de 37 et 53 minutes : jamais la même place.
  const k = Math.floor(maintenantTour() / 60) * 2 * Math.PI, x = (9 * Math.sin(k / 37)).toFixed(1), y = (8 * Math.sin(k / 53)).toFixed(1);
  return `<div class="ev-calque ev-veilleuse t-${v.teinte} i-${v.intensite}" data-cle="ev-v-${v.id}" role="button" aria-label="Veilleuse : toucher pour éteindre" data-action="ev-veilleuse-fermer" data-id="${v.id}">
    <i style="transform:translate(${x}%,${y}%)"></i><p class="ev-pied">${ic("touche")}Touche l'écran pour éteindre</p></div>`;
}
/** La bande d'alerte critique, au-dessus de tout le reste (l'alerte elle-même garde son grand écran quand rien ne la couvre). */
function bandeCritique(e) {
  const l = e.tour?.alertes || [], a = l.find((x) => x.niveau === "crit") || l[0];
  return `<div class="ev-critique" data-cle="ev-critique" role="alert">${ic("octagon-alert")}<b>Attention requise</b><span>${esc(texte(a?.texte, 160))}</span></div>`;
}

// --- économiseurs : du CSS, peu d'éléments (nombre d'éléments animés en continu : 1, 6 et 11)
const deux = (n) => String(n).padStart(2, "0");
function volets(d) {
  // chaque chiffre a une clé qui change avec lui : seul le chiffre nouveau tombe, une fois
  const chiffres = `${deux(d.getHours())}${deux(d.getMinutes())}`;
  return `<div class="eco-derive"><div class="eco-volets">${[...chiffres].map((c, i) => `${i === 2 ? '<b class="eco-pts"></b>' : ""}<span class="eco-volet"><span data-cle="v${i}-${c}" class="eco-chiffre" data-c="${c}"><i>${c}</i></span></span>`).join("")}</div>
    <p>${esc(jourLong(d))}</p></div>`;
}
const POISSON = '<svg viewBox="0 0 64 36"><path class="q" d="M46 18 62 5c-3 9-3 17 0 26z"/><path class="c" d="M2 19C10 4 32 1 50 18 32 35 10 33 2 19z"/><path class="n" d="M24 8c5-6 12-6 15-1l-4 5z"/><circle cx="13" cy="16" r="2.4"/></svg>';
function economiseur(type) {
  const d = new Date(maintenantTour() * 1000);
  const petite = `<time class="eco-heure">${deux(d.getHours())}:${deux(d.getMinutes())}</time>`;
  const corps = type === "volets" ? volets(d)
    : type === "etoiles" ? `<i class="eco-et a"></i><i class="eco-et b"></i><i class="eco-et c"></i><i class="eco-lueur"></i><i class="eco-filante"></i>${petite}`
      : `<i class="eco-algue a"></i><i class="eco-algue b"></i>${["a", "b", "c", "d"].map((x) => `<i class="eco-poisson ${x}">${POISSON}</i>`).join("")}${["a", "b", "c", "d"].map((x) => `<i class="eco-bulle ${x}"></i>`).join("")}${petite}`;
  return `<div class="ev-calque ev-eco eco-${type}" data-cle="ev-eco-${type}" aria-hidden="true">${corps}</div>`;
}

/** Tout ce qui se pose par-dessus la page de l'écran de la tour (rendu par la coque, main.js). */
export function calquesEcran() {
  const e = S.etat;
  if (!e || !ecranTour()) return "";
  // A68-07 : la carte Wi-Fi, demandée avec le code, passe devant le message (dont le temps s'arrête pendant ce temps-là)
  const w = wifiVisible(e), m = w ? null : messageVisible(e), v = veilleuseVisible(e);
  const sonne = sonnerieEnCours(e) || e.horloge?.aube;
  const couvert = sonne || dialogues.length || deNuit(e) && v || !S.affichage && (m || w || v || E.eco);      // sinon l'alerte a son grand écran, au-dessus
  return `${E.eco && !m && !w && !v ? economiseur(E.eco) : ""}${v ? calqueVeilleuse(v) : ""}${w ? carteWifi(w) : ""}${m ? calqueMessage(m, vivant(e).attente) : ""}
    ${critique(e) && couvert ? bandeCritique(e) : ""}`;
}

// ------------------------------------------------------------------------------------------------ quelle page
/** Les pages de l'écran, à partir de la liste ordinaire : carrousel, télécommande, mode Invités. */
export function pagesVivantes(base, e) {
  const v = vivant(e), seul = invites(e).restreint;
  const photos = e?.photos?.nombre > 0;
  const permise = (p) => (p === "photos" ? photos : !seul || ["invites", "agents", "musique", "detente"].includes(p))      /* 1.0.72 : detente : les mini-jeux */;
  const nom = (p) => (seul && p === "accueil" ? "invites" : NOM_PAGE[p]);
  let l = base;
  if (v.carrousel.actif) {
    const choisies = v.carrousel.pages.map(nom).filter(permise);
    // A68-12 : le rapport du matin, la photo du jour et la page épinglée gardent leur tour
    const fixe = e?.affichage?.page_fixe;
    if (choisies.length) l = [...new Set([...base.filter((p) => p === "matin" || p === "photo-jour" || p === fixe), ...choisies])];
  }
  if (seul) l = [...new Set(["invites", ...l.filter((p) => p !== "invites" && permise(p))])];
  const voulue = v.tele.page && nom(v.tele.page);
  if (voulue && permise(voulue) && !l.includes(voulue)) l = [...l, voulue];
  if (enVisite() && permise(E.visite) && !l.includes(E.visite)) l = [...l, E.visite];
  return l;
}
const C = { i: 0, depuis: 0 };
const modulo = (a, n) => ((a % n) + n) % n;
/** Rang de la page que la télécommande ou le carrousel impose, ou null. `defaut` : rang sans eux. */
export function rangVivant(liste, e, defaut) {
  const v = vivant(e);
  if (enVisite() && liste.includes(E.visite)) return liste.indexOf(E.visite);      // 1.0.69 : ouverte d'un toucher, sur cet écran
  const p = v.tele.page && (invites(e).restreint && v.tele.page === "accueil" ? "invites" : NOM_PAGE[v.tele.page]);
  if (p && liste.includes(p)) return liste.indexOf(p);
  if (galerieOuverte() && liste.includes("photos")) return liste.indexOf("photos");
  if (v.carrousel.actif && liste.length > 1) {
    const t = Date.now();
    if (!C.depuis || S.veille || efface(e) || t - E.geste < PAUSE_MS) C.depuis = t;       // en pause : la page garde tout son temps
    else if (t - C.depuis >= dureePage(v) * 1000) { C.i += 1; C.depuis = t; }
    return modulo(C.i + v.tele.decal, liste.length);
  }
  return modulo(defaut + v.tele.decal, liste.length);
}
const dureePage = (v) => (session.demo && Number(Q.get("carrousel_s"))) || v.carrousel.duree_s;
/** Quelque chose passe devant le carrousel : il attend. */
const efface = (e) => Boolean(critique(e) || sonnerieEnCours(e) || e?.horloge?.aube || messageVisible(e) || wifiVisible(e) || rappelsVisibles(e) || veilleuseVisible(e) || E.eco);

// ------------------------------------------------------------------------------------------------ une fois par seconde
/** Un ordre de la télécommande vient d'arriver : la page change tout de suite, sans attendre une transition. */
export const ordreRecent = () => Date.now() - E.ordre < 1500;
/** 1.0.69 : « Courses » ou « Pomodoro » touché sur l'écran : sa page reste tant qu'on la touche, puis l'écran reprend sa place après
    2 minutes. Rien n'est envoyé à la tour. */
const enVisite = () => Boolean(E.visite) && Date.now() - E.geste < PAUSE_MS;
export function visiter(page) {
  E.visite = page;
  E.ordre = Date.now();                       // sans transition, comme un ordre de la télécommande
  if (!page && vivant().tele.page) agir("/api/ecran-vivant", { action: "tele", commande: "auto" }).catch(() => {});
  rendre();
}
const E = { annonce: "", visite: null, ordre: 0, geste: 0, eco: null, avale: 0, n: null, kiosque: null, refus: null, restreint: false };
const sansToucher = () => Date.now() - Math.max(E.geste, E.debut || 0);
function economiseurVoulu(e) {
  if (!ecranTour() || S.veille || deNuit(e) || document.hidden) return null;
  const k = vivant(e).economiseur, force = session.demo ? Q.get("eco") : null;
  const type = dans(force, ECONOMISEURS, k.type);
  if (type === "aucun" || critique(e) || sonnerieEnCours(e) || e.horloge?.aube || messageVisible(e) || wifiVisible(e) || rappelsVisibles(e) || veilleuseVisible(e) || galerieOuverte()) return null;
  return sansToucher() >= (force ? 0 : k.minutes * 60000) && (!force || !E.geste) ? type : null;
}
function vitrineVoulue(e) {
  if (E.kiosque || !session.auth?.local || (session.demo && Q.get("tour") !== "1")) return false;
  if (invites(e).restreint) return true;
  if (S.veille || deNuit(e) || dialogues.length || galerieOuverte() && !S.affichage) return false;
  const v = vivant(e);
  if (v.tele.page && v.tele.page !== "accueil" && v.tele.page !== "veilleuse" && E.refus !== v.tele.n) return true;
  return v.carrousel.actif && sansToucher() >= PAUSE_MS;
}
function vitrine(oui) {
  if (Boolean(S.affichage) === oui) return;
  S.affichage = oui;
  S.pageAff = null;
  document.documentElement.classList.toggle("affichage", oui);
  document.documentElement.classList.toggle("vitrine", oui);
  rendre();
}
function battre() {
  const e = S.etat;
  if (!e || E.kiosque === null || session.verrouille) return;
  suivreWifi(e);
  if (!E.kiosque) vitrine(vitrineVoulue(e));
  fermerOublies(e);
  const eco = economiseurVoulu(e);
  if (eco !== E.eco) { E.eco = eco; rendre(); }
}
if (typeof window !== "undefined") setInterval(battre, 1000);

/** A72-09 : une alerte critique ou un message arrive, et un dialogue est resté ouvert sur l'écran de la tour : on le ferme, sinon il les
    cacherait (dialogues 85, alerte 80, message 76). Ouvert PENDANT l'alerte (le code, pour agir), il reste tant qu'on touche l'écran ;
    une minute sans toucher, et il se ferme aussi. La bande rouge, elle, est toujours au-dessus. */
const OUBLI_MS = 60000;
function fermerOublies(e) {
  if (!S.affichage || !ecranTour()) { E.annonce = ""; return; }      // dans l'application, message et bande passent déjà au-dessus
  const quoi = critique(e) ? "crit" : messageVisible(e) ? `m${messageVisible(e).id}` : "", neuf = quoi && quoi !== E.annonce;
  E.annonce = quoi;
  if (quoi && dialogues.length && (neuf || sansToucher() > OUBLI_MS)) while (dialogues.length) dialogues[dialogues.length - 1].fermer();
}

/** main.js : à chaque état reçu. Un ordre de la télécommande s'applique tout de suite. */
export function etatEcran(e) {
  if (E.kiosque === null) { E.kiosque = Boolean(S.affichage); E.debut = Date.now(); E.n = vivant(e).tele.n; }
  const v = vivant(e), i = invites(e);
  if (fermes.size > 40) fermes.clear();
  if (i.restreint && !E.restreint) {           // des invités arrivent : plus rien de privé dans la page
    while (dialogues.length) dialogues[dialogues.length - 1].fermer();
    S.apps = null; S.hist = {};
  }
  E.restreint = i.restreint;
  fermerOublies(e);
  if (v.tele.n !== E.n) {
    E.n = v.tele.n;
    E.visite = null;
    C.depuis = E.ordre = Date.now();
    if (ecranTour()) {
      E.eco = null; E.geste = 0; E.debut = Date.now();       // un ordre vaut un toucher pour l'économiseur, pas pour le carrousel
      if (!E.kiosque && v.tele.page === "accueil" && !i.restreint) { while (dialogues.length) dialogues[dialogues.length - 1].fermer(); location.hash = "#/accueil"; }
    }
  }
  battre();
}

// Toucher : ferme l'économiseur ou la vitrine, sans rien déclencher dessous (le clic qui suit est avalé).
if (typeof document !== "undefined") {
  const avaler = (ev) => { ev.preventDefault(); ev.stopPropagation(); E.avale = Date.now() + 700; };
  document.addEventListener("pointerdown", (ev) => {
    if (ev.isTrusted === false) return;
    const surCalque = ev.target?.closest?.(".jn-ecran, .ev-message, .ev-wifi, .ev-veilleuse, .sonnerie, .aube, .rappels-ecran, .calques");
    E.geste = Date.now();
    if (E.eco) { E.eco = null; avaler(ev); rendre(); return; }
    if (S.affichage && E.kiosque === false && !surCalque && !invites().restreint && !S.veille) {
      const t = vivant().tele;
      E.refus = t.n;
      if (t.page) agir("/api/ecran-vivant", { action: "tele", commande: "auto" }).catch(() => {});
      avaler(ev);
      vitrine(false);
    }
  }, true);
  document.addEventListener("click", (ev) => { if (Date.now() < E.avale) { E.avale = 0; ev.preventDefault(); ev.stopPropagation(); } }, true);
  document.addEventListener("keydown", () => { E.geste = Date.now(); if (E.eco) { E.eco = null; rendre(); } }, true);
}

// ------------------------------------------------------------------------------------------------ pages en plus
const jourLong = (d) => d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }).replace(/^./, (c) => c.toUpperCase());
/** Page « Agenda » de l'écran : le jour en grand, les rendez-vous, les choses à faire. */
export function pageAgenda(e, comptes = "") {
  const ag = e.agenda || {}, auj = Array.isArray(ag.aujourdhui) ? ag.aujourdhui : [];
  const faire = (e.rappels?.rappels || []).filter((r) => !r.fait);
  return `<section class="ev-agenda" data-cle="p-agenda">
    <article class="carte eva-jour" data-cle="eva-jour"><p>${esc(jourLong(new Date()))}</p><time>${heureDe(Date.now() / 1000)}</time>${comptes}</article>
    <article class="carte eva-liste" data-cle="eva-rdv"><span class="tuile-nom">${ic("calendar")}Aujourd'hui</span>
      ${auj.length ? `<ul>${auj.slice(0, 6).map((x) => `<li><b>${x.journee_entiere ? "Journée" : esc(texte(x.heure, 5))}</b><span>${esc(texte(x.titre, 90))}${x.lieu ? `<small>${esc(texte(x.lieu, 60))}</small>` : ""}</span></li>`).join("")}</ul>${auj.length > 6 ? `<p class="eva-plus">+ ${auj.length - 6} autre${auj.length > 7 ? "s" : ""}</p>` : ""}`
    : `<p class="eva-vide">${ic("sun")}Rien de prévu aujourd'hui.</p>`}</article>
    ${faire.length ? `<article class="carte eva-liste eva-faire" data-cle="eva-faire"><span class="tuile-nom">${ic("list-todo")}À faire</span><ul>${faire.slice(0, 6).map((r) => `<li>${ic("square")}<span>${esc(texte(r.texte, 90))}</span></li>`).join("")}</ul></article>` : ""}
  </section>`;
}
/** Page « Musique » de l'écran : le morceau, lecture ou pause, suivant. */
export function pageMusique(e, morceaux) {
  const m = e.musique || {}, joue = m.joue === true;
  const titre = joue && entier(m.numero) ? texte(morceaux[m.numero], 60) : "";
  return `<section class="ev-musique${joue ? " joue" : ""}" data-cle="p-musique">
    <span class="evm-disque">${ic("music")}</span>
    <p class="ev-sur">Station Chill</p><h1>${esc(titre || "Musique en pause")}</h1>
    <div class="evm-boutons">${invites(e).restreint && !joue ? "" : btn("musique-lecture", "", { icone: joue ? "pause" : "play", classe: "plein rond", titre: joue ? "Mettre en pause" : "Lancer la musique" })}
      ${invites(e).restreint ? "" : btn("musique-suivant", "", { icone: "skip-forward", classe: "rond", titre: "Morceau suivant" })}</div>
  </section>`;
}
/** Accueil du mode Invités : l'heure, la météo, et ce que tout le monde peut toucher. */
export function pageInvites(e, favoris, plus = "") {      // 1.0.72 : plus : « Jouer »
  const m = e.affichage?.meteo, i = invites(e), d = new Date(maintenantTour() * 1000);
  return `<section class="ev-invites" data-cle="p-invites">
    <div class="evi-haut"><div><p class="evi-jour">${esc(jourLong(d))}</p><time>${deux(d.getHours())}:${deux(d.getMinutes())}</time></div>
      ${m && m.temp != null ? `<div class="evi-meteo">${ic(m.icone)}<b>${esc(m.temp)}°</b><span>${esc(texte(m.texte, 40))}</span></div>` : ""}</div>
    <div class="evi-actions"><h2>Minuteurs</h2>${favoris}</div>
    <div class="evi-boutons">${btn("ev-veilleuse", "Veilleuse", { icone: "lightbulb" })}${plus}${e.musique?.joue === true ? btn("ev-musique-pause", "Pause musique", { icone: "pause" }) : ""}
      <span class="evi-vide"></span><span class="ev-pastille">${ic("users")}Invités${i.fin ? ` jusqu'à ${heureDe(i.fin)}` : ""}</span>${btn("ev-invites-quitter", "Quitter", { icone: "lock", classe: "discret" })}</div>
  </section>`;
}
export const pastilleInvites = (e = S.etat) => (invites(e).actif ? `<span class="ev-pastille" data-cle="ev-pastille" title="Mode Invités">${ic("users")}Invités${invites(e).fin ? `<small>jusqu'à ${heureDe(invites(e).fin)}</small>` : ""}</span>` : "");

// ------------------------------------------------------------------------------------------------ actions (toutes les pages)
async function fermer(id, corps) {
  fermes.add(id);
  rendre();
  try { const r = await agir("/api/ecran-vivant", corps); if (S.etat && r) S.etat.ecran_vivant = r; } catch (x) {
    if (x?.code !== "inconnu_id") { fermes.delete(id); throw x; }
  }
}
export const actionsEcran = {
  "ev-message-fermer"({ id }) { return RE_ID.test(id || "") ? fermer(id, { action: "message_fermer", id }) : undefined; },
  "ev-veilleuse-fermer"({ id }) { return RE_ID.test(id || "") ? fermer(id, { action: "veilleuse_arreter" }) : undefined; },
  async "ev-wifi-fermer"() { W.fermee = W.fin; rendre(); await agir("/api/wifi-invite", { action: "cacher" }); },
  async "ev-veilleuse"() { const r = await agir("/api/ecran-vivant", { action: "veilleuse" }); if (S.etat) S.etat.ecran_vivant = r; },
  async "ev-musique-pause"() { const r = await agir("/api/musique", { action: "regler", allumee: false }); if (S.etat) S.etat.musique = r; },
  async "ev-invites-quitter"() {
    const r = await agir("/api/invites", { quitter: true });
    if (S.etat) S.etat = { ...S.etat, invites: { ...r, restreint: false } };
    S.etat = await lire("/api/etat");                       // tout revient sans attendre le prochain état
    E.restreint = false;
    battre();
    toast("Mode Invités terminé.", "ok");
  },
  "ev-invites-ouvrir"() { choisirInvites(); },
};
export const DUREES_INVITES = [["2h", "2 heures"], ["6h", "6 heures"], ["demain", "Jusqu'à demain 7 h"], ["code", "Jusqu'à mon code"]];
export async function allumerInvites(duree) {
  const r = await agir("/api/invites", { duree });
  S.etat = await lire("/api/etat").catch(() => ({ ...S.etat, invites: r }));
  etatEcran(S.etat);
  if (!invites().restreint) toast("Mode Invités allumé sur l'écran de la tour.", "ok");
}
export function choisirInvites() {
  ouvrir({
    classe: "etroit",
    rendu: () => `${enteteDialogue("Mode Invités", { icone: "users", sous: "L'écran cache ce qui est privé." })}
      <div class="dlg-corps"><p class="texte">Plus de rendez-vous, de rappels, de post-it, d'appareils ni d'adresses sur l'écran de la tour. Restent l'heure, la météo, les minuteurs, la veilleuse et la pause de la musique. ${invites().code ? "Pour le quitter avant l'heure, il faut ton code." : "Aucun code PIN n'est choisi : n'importe qui pourra le quitter depuis l'écran."}</p>
        <div class="ev-durees">${DUREES_INVITES.map(([v, n]) => btn("evi-duree", n, { d: { v } })).join("")}</div></div>`,
    actions: { async "evi-duree"({ v }) { await allumerInvites(v); this.fermer(); } },
  });
}

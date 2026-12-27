// 1.0.68 : écran vivant en démonstration. Même contrat que ydz/ecran_vivant.py, ydz/tableau.py, ydz/invites.py et la carte Wi-Fi
// de ydz/agenda.py. Rien ne sort de la page, rien n'est gardé.
//   ?message=1 (ou un texte)      un message à l'écran           ?veilleuse=bougie|ambre|peche|corail|rose|miel
//   ?eco=volets|etoiles|aquarium  l'économiseur tout de suite     ?carrousel=1 (et ?carrousel_s=4 : secondes par page)
//   ?tele=agenda|musique|cadre|scene                              ?invites=1       ?wifi=1 (ou clair) : la carte à l'écran
//   ?tableau=0  tout vide         ?jourj=1  les vacances, c'est aujourd'hui
//   ?tour=1     cette page est l'écran tactile de la tour (calques, vitrine), pas un téléphone

import { sceneDemo } from "./demo-scene.js";      // 1.0.72
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const t = () => Math.floor(Date.now() / 1000);
const deux = (n) => String(n).padStart(2, "0");
const iso = (d) => `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`;
const dans = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d); };
const id8 = () => Math.floor(Math.random() * 0xffffffff).toString(16).padStart(8, "0");
const ok = (json = {}) => ({ statut: 200, json: { ok: true, ...json } });
const err = (statut, code, erreur) => ({ statut, json: { erreur, code } });
const RE_SALE = /[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb]/g;
const nettoyer = (v) => String(v ?? "").replace(/[\t\n\r]+/g, " ").replace(RE_SALE, "").replace(/[<>"'`\\]/g, (c) => ({ "<": "‹", ">": "›", '"': "”", "'": "’", "`": "ˋ", "\\": "/" }[c])).replace(/\s+/g, " ").trim();

const V = {
  file: [], tele: { n: 0, page: Q.get("tele") || null, decal: 0 }, veilleuse: null, veille: false, luminosite: 80,
  carrousel: { actif: Q.get("carrousel") === "1", pages: ["accueil", "scene", "agenda"], duree_s: 60 },
  economiseur: { type: "aucun", minutes: 5 },
};
const m0 = Q.get("message");
if (m0) V.file.push({ id: "a0b1c2d3", texte: nettoyer(m0 === "1" ? "À table !" : m0).slice(0, 120), minutes: 5, depuis: t(), par: "interface" });
if (Q.get("veilleuse")) V.veilleuse = { id: "b1c2d3e4", teinte: Q.get("veilleuse"), intensite: Q.get("intensite") || "moyenne", fin: t() + 1800 };
let INV = Q.get("invites") === "1" ? { actif: true, duree: "6h", depuis: t(), fin: t() + 6 * 3600 } : { actif: false, duree: null, depuis: null, fin: null };
const surTour = () => Q.get("affichage") === "1" || Q.get("tour") === "1";

export function vivantDemo() {
  V.file = V.file.filter((m) => !m.minutes || t() - m.depuis < m.minutes * 60);
  if (V.veilleuse && V.veilleuse.fin <= t()) V.veilleuse = null;
  const m = V.file[0];
  return { message: m ? { id: m.id, texte: m.texte, depuis: m.depuis, fin: m.minutes ? m.depuis + m.minutes * 60 : null, par: m.par } : null,
    file: V.file.slice(1).map(({ id, texte, minutes }) => ({ id, texte, minutes })), attente: Math.max(0, V.file.length - 1), non_montres: [], tele: { ...V.tele }, eveil: false,
    veilleuse: V.veilleuse ? { ...V.veilleuse } : null, carrousel: { ...V.carrousel, pages: [...V.carrousel.pages] }, economiseur: { ...V.economiseur },
    ecran: { present: true, en_veille: V.veille, nuit: false, luminosite: V.luminosite }, bornes: { texte: 120, messages: 5 } };
}
export function vivantAgir(b) {
  const a = b?.action;
  let plus = {};
  if (a === "message") {
    const x = nettoyer(b.texte);
    if (!x || x.length > 120) return err(400, "texte", x ? "Trop long : 120 caractères au plus." : "Écris un texte.");
    if (V.file.length >= 5) return err(409, "plein", "Déjà 5 messages en attente : attends qu'ils passent.");
    const m = { id: id8(), texte: x, minutes: b.minutes === undefined ? 5 : b.minutes, depuis: t(), par: "interface" };
    V.file.push(m);
    plus = { message_id: m.id, affiche: V.file[0] === m, attente_raison: V.file[0] === m ? null : "file", ecran_absent: false };
  } else if (a === "message_fermer") {
    if (!V.file.some((m) => m.id === b.id)) return err(404, "inconnu_id", "Ce message n'est plus affiché.");
    V.file = V.file.filter((m) => m.id !== b.id);
    if (V.file[0]) V.file[0].depuis = t();
  } else if (a === "veilleuse") {
    V.veilleuse = { id: id8(), teinte: b.teinte || "bougie", intensite: b.intensite || "moyenne", fin: t() + (b.minutes || 30) * 60 };
  } else if (a === "veilleuse_arreter") V.veilleuse = null;
  else if (a === "tele") {
    V.tele.n += 1; V.veille = false;
    if (b.commande === "page") { if (b.page === "veilleuse") V.veilleuse = { id: id8(), teinte: "bougie", intensite: "moyenne", fin: t() + 1800 }; else { V.veilleuse = null; V.tele.page = b.page; } }
    else if (b.commande === "suivante" || b.commande === "precedente") { V.tele.page = null; V.tele.decal += b.commande === "suivante" ? 1 : -1; }
    else if (b.commande === "auto") Object.assign(V.tele, { page: null, decal: 0 });
    else if (b.commande === "veille") { V.veille = true; V.veilleuse = null; }
    else if (b.commande === "luminosite") V.luminosite = b.valeur;
    else if (b.commande !== "allumer") return err(400, "commande", "Commande inconnue.");
  } else if (a === "regler") { Object.assign(V.carrousel, b.carrousel || {}); Object.assign(V.economiseur, b.economiseur || {}); }
  else return err(400, "action", "Action inconnue.");
  return ok({ ...vivantDemo(), ...plus });
}

// --- tableau ----------------------------------------------------------------------------------------------------
const plein = Q.get("tableau") !== "0";
const T = {
  notes: plein ? [{ id: "11aa22bb", texte: "Racheter du café", couleur: "jaune" }, { id: "33cc44dd", texte: "Rendre la perceuse au voisin", couleur: "bleu" }] : [],
  comptes: plein ? [{ id: "55ee66ff", nom: "Vacances", date: Q.get("jourj") === "1" ? dans(0) : dans(12), icone: "vacances", annuel: false }, { id: "77aa88bb", nom: "Anniversaire de Léa", date: dans(38), icone: "anniversaire", annuel: true }] : [],
  favoris: plein ? [{ id: "fa000001", nom: "Pâtes", duree_s: 600, icone: "pates" }, { id: "fa000002", nom: "Thé", duree_s: 240, icone: "the" }, { id: "fa000003", nom: "Lessive", duree_s: 5400, icone: "lessive" }, { id: "fa000004", nom: "Pause", duree_s: 900, icone: "pause" }] : [],
};
export function tableauDemo() {
  const auj = new Date(`${dans(0)}T12:00:00`);
  const comptes = T.comptes.map((c) => {
    let j = new Date(`${c.date}T12:00:00`);
    while (c.annuel && j < auj) j = new Date(j.getFullYear() + (j.getFullYear() < auj.getFullYear() ? auj.getFullYear() - j.getFullYear() : 1), j.getMonth(), j.getDate(), 12);
    return { ...c, jour: iso(j), jours: Math.round((j - auj) / 86400000) };
  }).filter((c) => c.jours >= 0).sort((a, b) => a.jours - b.jours);
  return { notes: T.notes.map((n) => ({ ...n })), comptes, favoris: T.favoris.map((f) => ({ ...f })), bornes: { notes: 10, note: 140, comptes: 10, favoris: 8 } };
}
export function tableauAgir(b, noter = () => {}) {
  const cles = { note: ["notes", 10, ["texte", "couleur"]], compte: ["comptes", 10, ["nom", "date", "icone", "annuel"]], favori: ["favoris", 8, ["nom", "duree_s", "icone"]] };
  const suppr = { note_faite: "notes", compte_supprimer: "comptes", favori_supprimer: "favoris" }[b?.action];
  if (suppr) {
    if (!T[suppr].some((x) => x.id === b.id)) return err(404, "inconnu_id", "Il n'est plus là.");
    T[suppr] = T[suppr].filter((x) => x.id !== b.id);
    noter("Tableau modifié");
    return ok(tableauDemo());
  }
  const d = cles[b?.action];
  if (!d) return err(400, "action", "Action inconnue.");
  const [cle, maxi, champs] = d;
  let x = b.id ? T[cle].find((y) => y.id === b.id) : null;
  if (b.id && !x) return err(404, "inconnu_id", "Il n'est plus là.");
  const texte = nettoyer(b.texte ?? b.nom ?? x?.texte ?? x?.nom);
  if (!texte) return err(400, "texte", "Écris un texte.");
  if (!x) {
    if (T[cle].length >= maxi) return err(409, "plein", `Déjà ${maxi} : retires-en d'abord.`);
    x = { id: id8() };
    T[cle].push(x);
  }
  for (const k of champs) if (k in b) x[k] = b[k];
  if (cle === "notes") x.texte = texte; else x.nom = texte;
  noter("Tableau modifié");
  return ok(tableauDemo());
}

// --- mode Invités -------------------------------------------------------------------------------------------------
export function invitesDemo() {
  if (INV.actif && INV.fin && INV.fin <= t()) INV = { actif: false, duree: null, depuis: null, fin: null };
  return { ...INV, code: true, ...(INV.actif && surTour() ? { restreint: true } : {}) };
}
export function invitesAgir(b, noter = () => {}) {
  if (b?.quitter === true) INV = { actif: false, duree: null, depuis: null, fin: null };
  else if (["2h", "6h", "demain", "code"].includes(b?.duree)) {
    const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(7, 0, 0, 0);
    INV = { actif: true, duree: b.duree, depuis: t(), fin: b.duree === "code" ? null : b.duree === "demain" ? Math.floor(d / 1000) : t() + Number(b.duree[0]) * 3600 };
    if (V.tele.page === "agenda") V.tele.page = null;
  } else return err(400, "champ", "Indique une durée.");
  noter(INV.actif ? "Mode Invités allumé" : "Mode Invités quitté");
  return ok(invitesDemo());
}
/** L'état de l'écran pendant le mode Invités, réduit comme le fait la tour. */
export function reduireDemo(e) {
  if (!invitesDemo().restreint) return e;
  const crit = e.tour.etat === "crit";
  return { ...e, tour: { ...e.tour, alertes: crit ? [{ noeud: "tour", niveau: "crit", texte: "Une alerte demande ton attention : ouvre l'appli sur ton téléphone." }] : [] }, noeuds: [], taches: [], appairage: [], maj_apps: [],
    minecraft: null, reseau_maison: null, pihole: null, sauvegarde: null, acces: null, visiteur: null, agenda: null, rappels: null, iphone: null, quotidien: null, maj_ydz: null, donnees: null, rapport: null, rapport_semaine: null,
    affichage: { ...e.affichage, page_fixe: "", matin: { actif: false, en_cours: false }, photo_jour: { actif: false, en_cours: false, id: null, annees: null }, services: [], pc: null, conso: null, meteo_ville: "" },
    horloge: { ...e.horloge, reveils: [], repetition: null }, agents: { equipe: (e.agents?.equipe || []).map(({ id, nom, couleur, perso, bureau }) => ({ id, nom, couleur, perso, bureau })), distants: [], mission: null, bureaux: e.agents?.bureaux },
    tableau: { ...e.tableau, notes: [], comptes: [] }, accueil: null, a_voir: null, favoris: null, scene: sceneDemo(true), ecran_vivant: { ...e.ecran_vivant, file: [] }, labo: { nom: "", noms: {} } };
}

// --- carte Wi-Fi invités ---------------------------------------------------------------------------------------------
const W = { ssid: "Maison-Invités", mdp: "bienvenue2027", securite: "WPA", fin: Q.get("wifi") ? t() + 300 : null, clair: Q.get("wifi") === "clair", note: Q.get("wifi_note") === "1" };
export function wifiDemo() {
  if (W.fin && W.fin <= t()) W.fin = null;
  return { ssid: W.ssid || null, securite: W.securite, defini: Boolean(W.ssid && (W.mdp || W.securite === "nopass")), mdp_defini: Boolean(W.mdp), note: W.note === true, carte: W.fin ? { fin: W.fin, clair: W.clair } : null };
}
// QR code de démonstration, calculé par ydz/qr.py pour « WIFI:T:WPA;S:Maison-Invités;P:bienvenue2027;; » : il se lit vraiment
const QR_DEMO = "fe37f83fc103e4506ead19ebb7585325dbad163aec17ce7107faaaaafe01824e00be65c23e2e5d04e067c66a17c8a441fbe3a41344ab62fc6d305979537d59bd7fdfde90d24976a5782b44c470944717ef38d82d69f1a726ab0f2abc5eb205517a0d0dae6342fd80740fc47f81ab6bd057c3d15ba8d34fcdd7ac7e36eaa842010425fe3cfe9412b90";
export function wifiQrDemo() {
  if (!wifiDemo().carte) return err(404, "carte_fermee", "La carte Wi-Fi n'est pas affichée.");
  const n = Math.sqrt(QR_DEMO.length * 4) | 0, bits = [...QR_DEMO].map((c) => parseInt(c, 16).toString(2).padStart(4, "0")).join("");
  return { statut: 200, json: { ssid: W.ssid, securite: W.securite, matrice: Array.from({ length: n }, (_, y) => bits.slice(y * n, (y + 1) * n)), ...(W.clair && W.mdp ? { mdp: W.mdp } : {}) } };
}
export function wifiAgir(b, noter = () => {}) {
  if (b?.action === "montrer") { if (!wifiDemo().defini) return err(409, "non_defini", "Renseigne d'abord le nom du réseau et le mot de passe."); W.fin = t() + 300; W.clair = b.clair === true; }
  else if (b?.action === "cacher") W.fin = null;
  else if (b?.action === "note_vue") W.note = false;
  else if (b?.ssid === "") Object.assign(W, { ssid: "", mdp: "", fin: null });
  else {
    if (typeof b?.ssid !== "string" || b.ssid.length > 32) return err(400, "ssid", "Nom de réseau invalide.");
    if (b.mdp && !/^[\x20-\x7e]{8,63}$/.test(b.mdp)) return err(400, "mdp", "Mot de passe Wi-Fi : de 8 à 63 caractères, sans accent ni émoji (c'est la règle du Wi-Fi).");
    Object.assign(W, { ssid: b.ssid, securite: b.securite || W.securite, fin: null });
    W.mdp = W.securite === "nopass" ? "" : b.mdp || W.mdp;
  }
  noter("Wi-Fi invités");
  return ok({ ...wifiDemo(), ecran_absent: false, affichee: Boolean(W.fin) });
}

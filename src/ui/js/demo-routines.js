// Démonstration 1.0.71 : routines, automatisations, présence, PC. Mêmes formes de JSON que ydz/routines.py, automatismes.py, presence.py
// et pc_auto.py ; rien ne sort de la page. Noms, adresses et horaires inventés.
//   ?routines=vide  : une tour qui n'a rien réglé
//   ?routines=plein : vingt routines marquées pour l'écran, une longue erreur, des photos illisibles
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const T0 = Math.floor(Date.now() / 1000), VIDE = Q.get("routines") === "vide", PLEIN = Q.get("routines") === "plein";
const J7 = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"];
const copie = (x) => JSON.parse(JSON.stringify(x));
const err = (statut, code, erreur) => ({ statut, json: { erreur, code } });
const aHeure = (hm, decalage = 0) => { const d = new Date(); d.setDate(d.getDate() + decalage); d.setHours(Number(hm.slice(0, 2)), Number(hm.slice(3)), 0, 0); return Math.floor(d / 1000); };
const prochain = (h) => { for (let k = 0; k < 8; k++) { const t = aHeure(h.heure, k), j = J7[(new Date(t * 1000).getDay() + 6) % 7]; if (t > Date.now() / 1000 && h.jours.includes(j)) return t; } return null; };
let n = 0x10;
const id = () => (0xde000000 + n++).toString(16);
const MODELES = [
  { nom: "Bonne nuit", icone: "moon", actions: [{ type: "musique", commande: "pause" }, { type: "veilleuse", teinte: "bougie", intensite: "faible", minutes: 30 }, { type: "attendre", minutes: 30 }, { type: "mode", mode: "nuit", duree: "7h" }] },
  { nom: "Je pars", icone: "door-open", actions: [{ type: "musique", commande: "pause" }, { type: "mode", mode: "absent", duree: null }] },
  { nom: "Soirée film", icone: "clapperboard", actions: [{ type: "message", texte: "Bon film !", minutes: 1 }, { type: "attendre", minutes: 1 }, { type: "mode", mode: "cinema", duree: "3h" }] },
  { nom: "Réveil en douceur", icone: "sun", actions: [{ type: "veilleuse", teinte: "miel", intensite: "faible", minutes: 15 }, { type: "attendre", minutes: 10 }, { type: "mode", mode: "normal", duree: null }, { type: "musique", commande: "volume", valeur: 20 }, { type: "musique", commande: "lecture" }, { type: "ecran", commande: "page", page: "accueil" }] },
];
const R = VIDE ? [] : [
  { id: id(), ...copie(MODELES[0]), ecran: true, jeton: true, horaire: null },
  { id: id(), ...copie(MODELES[2]), ecran: true, jeton: false, horaire: null },
  { id: id(), ...copie(MODELES[3]), ecran: true, jeton: false, horaire: { actif: true, heure: "06:45", jours: J7.slice(0, 5) } },
  { id: id(), nom: "Partie avec Alex et Sam", icone: "gamepad-2", ecran: true, jeton: false, horaire: null, actions: [{ type: "pc", cible: "pc" }, { type: "app", app: "minecraft", sens: "demarrer" }, { type: "ecran", commande: "page", page: "jeux" }, { type: "notification", texte: "Le serveur démarre" }] },
];
if (PLEIN) for (let k = 5; k <= 20; k++) R.push({ id: id(), nom: k % 3 ? `Routine ${k}` : `Une routine au long nom, n° ${k}`, icone: "sparkles", ecran: true, jeton: false, horaire: null, actions: [{ type: "musique", commande: "pause" }] });
const A = VIDE ? [] : [
  { id: id(), nom: "Lumière du soir", actif: true, declencheur: { type: "soleil", quand: "coucher", decalage: 15, jours: J7 }, quoi: { action: { type: "veilleuse", teinte: "ambre", intensite: "moyenne", minutes: 120 } }, delai_min: 60, vacances: false, absent: false, pause: null, echecs: 0 },
  { id: id(), nom: "Quelqu'un joue", actif: true, declencheur: { type: "joueur" }, quoi: { action: { type: "message", texte: "Un joueur est arrivé sur le serveur", minutes: 5 } }, delai_min: 30, vacances: false, absent: true, pause: null, echecs: 0 },
  { id: id(), nom: "PC allumé, jeu prêt", actif: true, declencheur: { type: "pc", sens: "allume" }, quoi: { routine: R[3].id }, delai_min: 60, vacances: false, absent: true, tiers: true, pause: { raison: "echecs", t: T0 - 5400 }, echecs: 0 },
];
let suspendu = false;
let JOURNAL = VIDE ? [] : [["Réveil en douceur", "à l'heure dite", true, "Terminée.", 5 * 3600], ["PC allumé, jeu prêt", "automatisation", false, "3 échecs de suite : cette automatisation est en pause.", 5400], ["Bonne nuit", "par un raccourci", true, "Terminée.", 14 * 3600], ["Lumière du soir", "par une automatisation", true, "Terminée.", 20 * 3600]]
  .map(([nom, par, ok, texte, s]) => ({ t: T0 - s, nom, par, ok, texte })).sort((a, b) => b.t - a.t);
const encours = {};
const etape = (r) => { const e = encours[r.id]; if (!e) return null; const i = Math.floor((Date.now() - e) / 4000); if (i >= r.actions.length) { delete encours[r.id]; JOURNAL.unshift({ t: Math.floor(Date.now() / 1000), nom: r.nom, par: "à la main", ok: true, texte: "Terminée." }); return null; } return { etape: i + 1, sur: r.actions.length, depuis: Math.floor(e / 1000) }; };
const OPTIONS = {
  modes: [["normal", "Normal", []], ["nuit", "Nuit", ["1h", "3h", "7h"]], ["absent", "Absent", ["1h", "3h", "7h"]], ["cinema", "Cinéma", ["1h", "3h", "7h"]], ["travail", "Travail", ["1h", "2h", "4h"]]].map(([i, nom, durees]) => ({ id: i, nom, durees })),
  pages: ["accueil", "cadre", "scene", "agenda", "musique", "courses", "pomodoro", "jeux", "routines"], teintes: ["bougie", "ambre", "peche", "corail", "rose", "miel"], intensites: ["faible", "moyenne", "forte"], icones: [], morceaux: 30,
  favoris: [["fa000001", "Pâtes"], ["fa000002", "Thé"], ["fa000003", "Lessive"], ["fa000004", "Pause"]].map(([i, nom]) => ({ id: i, nom })), pcs: [{ id: "pc", nom: "PC du bureau" }],
  apps: [{ id: "minecraft", nom: "Minecraft" }, { id: "pihole", nom: "Pi-hole" }], bornes: { routines: 20, actions: 12, attente: 120, nom: 30, texte: 120 },
};
const ALERTES = [["temperature", "Température"], ["disque", "Disque presque plein"], ["app", "Application en panne"], ["sauvegarde", "Sauvegarde"], ["nouvel_appareil", "Appareil inconnu"], ["pin", "Code PIN"], ["meteo", "Météo"], ["donnees", "Données 4G"]];

const boutonsDemo = () => { const l = R.filter((r) => r.ecran); return l.length ? { ecran: l.map((r) => ({ id: r.id, nom: r.nom, icone: r.icone, en_cours: Boolean(etape(r)) })) } : null; };
const revision = (b) => (b ? b.ecran.map((r) => r.id + r.nom + r.icone + r.en_cours).join() : null);
export const routinesDemo = () => { const b = boutonsDemo(); return b && { r: revision(b) }; };
export function routinesLire(q) {
  if (q?.get("boutons") === "1" || Q.get("affichage") === "1" || Q.get("tour") === "1") { const b = boutonsDemo(); return { ...(b || { ecran: [] }), reduit: true, suspendu, revision: revision(b) }; }
  return {
    routines: R.map((r) => ({ ...copie(r), actions: r.actions.map((a) => ({ ...a, ok: true })), prochaine: r.horaire?.actif && !suspendu ? prochain(r.horaire) : null, en_cours: etape(r) })), suspendu, journal: copie(JOURNAL), options: OPTIONS, modeles: MODELES,
    autos: A.map((a) => ({ ...copie(a), prochaine: a.actif && !a.pause && !suspendu ? (a.declencheur.type === "heure" ? prochain(a.declencheur) : a.declencheur.type === "soleil" ? prochain({ heure: a.declencheur.quand === "lever" ? "08:20" : "17:36", jours: a.declencheur.jours }) : null) : null })),
    options_autos: { delais: [1, 5, 15, 30, 60, 180], decalages: [-60, -45, -30, -15, 0, 15, 30, 45, 60], seuils: [60, 65, 70, 75, 80], max: 20, alertes: ALERTES.map(([i, nom]) => ({ id: i, nom })), modes: [...OPTIONS.modes.map(({ id: i, nom }) => ({ id: i, nom })), { id: "vacances", nom: "Vacances" }], par_heure: 6, par_jour: 24, fortes: ["pc", "app"], securite: ["pin", "raccourci", "integrite", "nouvel_appareil", "cle_tailscale"],
      qui: { telephone: "n'importe quel appareil de ton réseau (l'adresse d'un téléphone se copie)", pc: "n'importe quel appareil de ton réseau (il peut réveiller le PC ou se faire passer pour lui)", joueur: "tout joueur qui peut entrer sur ton serveur Minecraft", temperature: "tout ce qui fait travailler la tour, une app ou un joueur compris", alerte: "quelqu'un d'autre que toi (une alerte se provoque, parfois depuis le réseau)" }, telephone: P.actif },
  };
}
export function routinesAgir(b, noter) {
  const ok = (texte, trace) => { if (trace) noter(trace); return { statut: 200, json: { ...routinesLire(), ok: true, texte } }; };
  const poser = (l, defaut) => { const x = l.find((y) => y.id === b.id), { action, id: _, ...reste } = b; if (x) Object.assign(x, copie(reste), l === A ? { pause: null } : {}); else l.push({ id: id(), ...defaut, ...copie(reste) }); };
  const r = R.find((x) => x.id === b.id);
  switch (b.action) {
    case "lancer": if (!r) return err(404, "inconnu_id", "Cette routine n'existe plus."); if (encours[r.id]) return err(409, "en_cours", "Elle est déjà en cours."); encours[r.id] = Date.now(); return ok("Routine lancée.", "Routine lancée");
    case "arreter": delete encours[b.id]; if (r) JOURNAL.unshift({ t: Math.floor(Date.now() / 1000), nom: r.nom, par: "à la main", ok: true, texte: "Arrêtée en route." }); return ok("Routine arrêtée : les étapes déjà faites le restent.", "Routine arrêtée");
    case "suspendre": suspendu = b.actif === true; return ok(suspendu ? "Tout est suspendu : plus rien ne se lance tout seul." : "Les automatisations reprennent.", suspendu ? "Automatisations suspendues" : "Automatisations reprises");
    case "routine": if (!r && !String(b.nom || "").trim()) return err(400, "nom", "Écris un texte."); if (R.some((x) => x.nom === b.nom && x.id !== b.id)) return err(409, "nom_pris", "Une routine porte déjà ce nom."); poser(R, { ecran: false, jeton: false, horaire: null }); return ok("Routine enregistrée.", r ? "Routine modifiée" : "Routine créée");
    case "routine_supprimer": if (A.some((a) => a.quoi.routine === b.id)) return err(409, "utilisee", "Une automatisation lance cette routine : supprime-la ou change-la d'abord."); R.splice(R.indexOf(r), 1); return ok("Routine supprimée.", "Routine supprimée");
    case "auto": if (!b.id && !String(b.nom || "").trim()) return err(400, "nom", "Écris un texte."); poser(A, { actif: true, pause: null, echecs: 0 }); return ok("Automatisation enregistrée.", b.id ? "Automatisation modifiée" : "Automatisation créée");
    case "auto_supprimer": A.splice(A.findIndex((a) => a.id === b.id), 1); return ok("Automatisation supprimée.", "Automatisation supprimée");
    case "auto_reprendre": Object.assign(A.find((a) => a.id === b.id) || {}, { pause: null }); return ok("L'automatisation reprend.", "Automatisation relancée");
    case "journal_effacer": JOURNAL = []; return ok("Journal effacé.", "Journal des routines effacé");
    default: return err(400, "action", "Action inconnue.");
  }
}

// ------------------------------------------------------------------------------------------------ présence
const TEL = [["02:00:00:00:00:11", "Téléphone d'Alex", true], ["02:00:00:00:00:12", "Tablette de Sam", false], ["02:00:00:00:00:13", "Télé du salon", true]];
const P = { actif: !VIDE, mac: VIDE ? null : TEL[0][0], absent_auto: !VIDE, historique: !VIDE, minutes: 15, nuit_debut: "22:00", nuit_fin: "08:00" };
let HIST = VIDE ? [] : [[0, "12:05", true], [0, "08:20", false], [-1, "18:40", true], [-1, "08:15", false], [-2, "19:10", true], [-2, "13:35", false], [-3, "12:20", true], [-3, "08:30", false]].map(([j, h, present]) => ({ t: aHeure(h, j), present })).filter((x) => x.t < T0);
export function presenceLire() {
  const t = TEL.find((x) => x[0] === P.mac);
  return { reglages: { ...P }, minutes: [10, 15, 20, 30, 45, 60], appareils: TEL.map(([mac, nom, en_ligne]) => ({ mac, nom, en_ligne })), telephone: t ? { nom: t[1], derniere_vue: T0 - 140 } : null,
    etat: P.actif && HIST[0] ? { present: HIST[0].present, depuis: HIST[0].t } : null, historique: copie(HIST), jours: 30, mode_pose: false };
}
export function presenceAgir(b, noter) {
  const { action, ...reste } = b;
  if (action === "effacer") HIST = [];
  else { if (reste.actif && !P.mac) return err(400, "mac", "Désigne d'abord ton téléphone."); Object.assign(P, reste); }
  noter(action === "effacer" ? "Suivi du téléphone : historique effacé" : "Suivi du téléphone : réglages");
  return { statut: 200, json: { ...presenceLire(), ok: true } };
}

// ------------------------------------------------------------------------------------------------ PC
const PC = {
  sauvegarde: { actif: !VIDE, heure: "03:00", jours: J7, vacances: false, reeteindre: !VIDE, dernier: VIDE ? null : { t: aHeure("03:09", new Date().getHours() < 4 ? -1 : 0), ok: true, texte: "Sauvegarde faite, PC rééteint." } },
  reveil: { actif: !VIDE, heure: "07:30", jours: J7.slice(0, 5), vacances: false, dernier: null },
  extinction: { actif: !VIDE, heure: "23:30", jours: J7, dernier: VIDE ? null : { t: aHeure("23:31", -1), ok: true, texte: "Le PC reste allumé : une session Windows est ouverte." } },
};
const PHOTOS = { actif: !VIDE, garder: 2, choix: [1, 2, 3, 5], en_cours: false, etape: null, derniere: VIDE ? null : { t: aHeure("03:07", -4), fichier: "", taille: 412e6, nombre: 86 }, erreur: null, nombre: 86, a_jour: !VIDE, dossier: "C:\\YDZ-Sauvegardes",
  ouvrir: "openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in ARCHIVE.tar.enc -out photos.tar  puis  tar -xf photos.tar" };
if (PLEIN) {
  PC.sauvegarde.dernier = { t: aHeure("03:09", -1), ok: false, texte: `la sauvegarde a échoué (${"NT_STATUS_".repeat(14)}). Le PC est rééteint.` };
  Object.assign(PHOTOS, { derniere: { ...PHOTOS.derniere, nombre: 83, illisibles: 3, noms: ["2026-08-14_a1b2c3d4.jpg", "2026-08-15_0f9e8d7c.jpg", "2026-08-15_55aa66bb.png"] }, erreur: { t: T0 - 90000, texte: "x".repeat(300) } });
}
export const pcAutoLire = () => ({ ...Object.fromEntries(Object.entries(PC).map(([k, v]) => [k, { ...copie(v), prochaine: v.actif && !suspendu ? prochain(v) : null }])), pc: "PC du bureau", en_cours: null, etape: null, suspendu, extinction_possible: true, sauvegarde_configuree: true, photos: { ...PHOTOS } });
export function pcAutoAgir(b, noter) {
  if (b.action === "photos_lancer") { Object.assign(PHOTOS, { derniere: { ...PHOTOS.derniere, t: Math.floor(Date.now() / 1000), taille: 412e6, nombre: 86 }, a_jour: true }); noter("Archive des photos lancée"); }
  else { for (const [k, v] of Object.entries(b)) if (k !== "action") Object.assign(k === "photos" ? PHOTOS : PC[k] || {}, v); noter("Réveil, extinction et sauvegarde du PC : réglages"); }
  return { statut: 200, json: { ...pcAutoLire(), ok: true, texte: "Réglage enregistré." } };
}

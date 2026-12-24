// Démonstration (1.0.61) : Raccourcis Siri et « Parler à la tour », sans tour. Deux raccourcis d'exemple ; les jetons
// créés ici sont tirés au hasard dans la page (crypto.getRandomValues) et ne servent à rien ailleurs. Les phrases sont
// reconnues par quelques mots-clés seulement (la vraie reconnaissance est dans ydz/raccourcis.py).
const maintenant = () => Math.floor(Date.now() / 1000);
const ok = (json = {}) => ({ statut: 200, json: { ok: true, ...json } });
const lu = (json) => ({ statut: 200, json });
const err = (statut, code, erreur) => ({ statut, json: { erreur, code } });

const PERMISSIONS = [
  ["etat", "État de la tour", "Une phrase : température, Pi en ligne, alertes, mode, données 4G du mois.", true],
  ["mode", "Modes", "Nuit, Absent, Cinéma, Normal (avec une durée).", false],
  ["minuteur", "Minuteur", "Lancer un minuteur, l'arrêter (ou arrêter la sonnerie).", true],
  ["musique", "Musique de la tour", "Lecture, pause, morceau suivant.", false],
  ["reveiller_pc", "Réveiller le PC", "Le réveil à distance du PC (Wake-on-LAN).", false],
  ["message", "Message sur l'écran", "« Affiche le message : à table » : un texte en grand sur l'écran de la tour, sans jamais le rallumer.", false],
  ["ecran", "Veilleuse de l'écran", "Allumer ou éteindre la veilleuse, même la nuit. Rien d'autre sur l'écran.", false],
  ["courses", "Liste de courses", "« Ajoute du lait à la liste de courses » : ajouter des articles, écouter la liste. Jamais cocher, changer ni retirer.", false],
  ["jeux", "Serveur Minecraft", "« Démarre le serveur Minecraft » : le démarrer, rien d'autre. Jamais l'arrêter ni lui donner une commande.", false],
  ["routines", "Routines", "Lancer une de tes routines, si elle est marquée « par un raccourci ». Jamais en créer ni en changer.", false],
  ["parler", "Parler à la tour", "Une phrase dictée à Siri ; chaque phrase n'agit que si sa case est cochée ici.", true],
  ["agents", "Demander à l'équipe", "« Demande à l'équipe … » : une question aux agents, réponse en notification.", false],
];
const ACTIONS = [["etat", "etat", "État de la tour", {}], ["mode", "mode", "Changer de mode", { mode: "cinema", duree: "3h" }],
  ["minuteur", "minuteur", "Lancer un minuteur", { minutes: 10, nom: "Pâtes" }], ["minuteur_arreter", "minuteur", "Arrêter le minuteur", {}],
  ["musique", "musique", "Musique de la tour", { commande: "pause" }], ["reveiller_pc", "reveiller_pc", "Réveiller le PC", {}],
  ["message", "message", "Message sur l'écran", { texte: "À table !", minutes: 5 }], ["veilleuse", "ecran", "Veilleuse de l'écran", { minutes: 30 }],
  ["courses", "courses", "Ajouter à la liste de courses", { article: "Lait", quantite: "2 litres" }],
  ["jeu_demarrer", "jeux", "Démarrer le serveur Minecraft", {}],
  ["routine", "routines", "Lancer une routine", { nom: "Bonne nuit" }],
  ["parler", "parler", "Parler à la tour", { texte: "mode cinéma pendant 3 heures" }]];
const IDS = PERMISSIONS.map((p) => p[0]);
const t0 = maintenant();
const LISTE = [
  { id: "5e1a07c2", nom: "iPhone de Justin", permissions: ["etat", "mode", "minuteur", "musique", "parler"], cree: t0 - 12 * 86400, dernier: t0 - 3 * 3600, usages: 47 },
  { id: "b3f09d18", nom: "Montre", permissions: ["etat", "minuteur"], cree: t0 - 3 * 86400, dernier: null, usages: 0 },
];
const id8 = () => Math.random().toString(16).slice(2, 10).padEnd(8, "0");
function jeton() {
  const a = new Uint8Array(32);
  crypto.getRandomValues(a);
  return "ydzr_" + btoa(String.fromCharCode(...a)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function raccourcisDemo() {
  return lu({ raccourcis: LISTE.map((r) => ({ ...r, permissions: [...r.permissions] })), max: 8,
    permissions: PERMISSIONS.map(([id, nom, aide, defaut]) => ({ id, nom, aide, defaut, disponible: id !== "agents", raison: id === "agents" ? "Les agents n'ont pas de cerveau : Réglages › Agents." : null })),
    actions: ACTIONS.map(([id, permission, nom, exemple]) => ({ id, permission, nom, exemple })),
    adresses: { locale: "http://forge.local", https: "https://forge.tail1234.ts.net" }, pin_defini: true,
    exemples_phrases: ["mode cinéma pendant 3 heures", "minuteur de 10 minutes pour les pâtes", "arrête le minuteur", "comment va la tour", "combien de données", "mets la musique"] });
}

export function raccourcisAgir(b, noter) {
  if (b?.action === "creer") {
    const nom = String(b.nom ?? "").replace(/[\u0000-\u001f\u007f-\u009f​-‏‪-‮⁦-⁩]/g, "").replace(/[<>]/g, "").replace(/\s+/g, " ").trim().slice(0, 30);
    if (!nom) return err(400, "nom", "Donne un nom au raccourci (30 caractères au plus).");
    const p = Array.isArray(b.permissions) ? b.permissions : [];
    if (!p.length || p.some((x) => !IDS.includes(x)) || new Set(p).size !== p.length) return err(400, "permissions", "Coche au moins une action permise.");
    if (p.includes("agents")) return err(409, "agents", "Les agents n'ont pas encore de cerveau (Réglages › Agents) : décoche « Demander à l'équipe ».");
    if (LISTE.length >= 8) return err(409, "plein", "Déjà 8 raccourcis : révoques-en un d'abord.");
    if (LISTE.some((r) => r.nom.toLowerCase() === nom.toLowerCase())) return err(409, "nom_pris", "Un raccourci porte déjà ce nom.");
    const r = { id: id8(), nom, permissions: IDS.filter((x) => p.includes(x)), cree: maintenant(), dernier: null, usages: 0 };
    LISTE.push(r);
    noter(`Raccourci Siri créé : « ${nom} »`);
    return ok({ jeton: jeton(), raccourci: { ...r } });
  }
  if (b?.action === "revoquer") {
    const i = LISTE.findIndex((r) => r.id === b.id);
    if (i < 0) return err(404, "inconnu_id", "Ce raccourci n'existe plus.");
    const [r] = LISTE.splice(i, 1);
    noter(`Raccourci Siri révoqué : « ${r.nom} »`);
    return ok({ revoque: { id: r.id, nom: r.nom } });
  }
  return err(400, "action", "Action inconnue (creer, revoquer).");
}

const norm = (t) => String(t).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
const NOMBRES = { un: 1, une: 1, deux: 2, trois: 3, quatre: 4, cinq: 5, dix: 10, quinze: 15, vingt: 20, trente: 30 };

/** « Parler à la tour » en démonstration : `agir` = { mode(b), minuteur(duree_s, nom), etat() } fournis par demo.js. */
export function parlerDemo(b, agir) {
  const t = b?.texte;
  const rep = (texte, okv = true) => ok({ ok: okv, texte, compris: okv, intention: null });
  if (typeof t !== "string" || !t.trim()) return rep("Dis-moi quelque chose, par exemple « mode cinéma pendant 3 heures ».", false);
  if (t.length > 200) return rep("C'est trop long : 200 caractères au plus. Rien n'a été fait.", false);
  const m = norm(t), mots = m.split(" ");
  if (mots.some((w) => ["ne", "n", "pas", "jamais"].includes(w))) return rep("Je n'ai pas compris. Essaie par exemple « mode cinéma pendant 3 heures » ou « minuteur de 10 minutes pour les pâtes ».", false);
  const mode = m.match(/\bmode (cinema|nuit|absent|normal)\b/);
  if (mode) {
    const duree = /\b(3|trois) heures?\b/.test(m) ? "3h" : /\b(1|une) heure\b/.test(m) ? "1h" : /jusqu a (7|sept|demain)/.test(m) ? "7h" : undefined;
    const r = agir.mode(mode[1] === "normal" ? { mode: "normal" } : { mode: mode[1], ...(duree ? { duree } : {}) });
    if (r.statut >= 400) return rep(r.json.erreur, false);
    const noms = { cinema: "Cinéma", nuit: "Nuit", absent: "Absent" };
    return rep(mode[1] === "normal" ? "Retour au mode normal." : `Mode ${noms[mode[1]]} activé${duree === "3h" ? " pour 3 heures" : duree === "1h" ? " pour 1 heure" : duree === "7h" ? " jusqu'à 7 heures" : ""}.`);
  }
  if (/\b(minuteur|minuterie)\b/.test(m) && /\b(arrete|stop|annule|coupe)\b/.test(m)) return rep("Minuteur arrêté.");
  if (/\b(minuteur|minuterie)\b/.test(m)) {
    const x = m.match(/\b(\d{1,4}|un|une|deux|trois|quatre|cinq|dix|quinze|vingt|trente) (minutes?|min|heures?|secondes?)\b/);
    if (!x) return rep("Combien de temps ? Dis par exemple « minuteur de 10 minutes ». Rien n'a été fait.", false);
    const n = /^\d+$/.test(x[1]) ? Number(x[1]) : NOMBRES[x[1]];
    const s = n * (x[2].startsWith("h") ? 3600 : x[2].startsWith("s") ? 1 : 60);
    if (s < 1 || s > 86400) return rep("Durée impossible : de 1 seconde à 24 heures. Rien n'a été fait.", false);
    const nom = (t.match(/pour\s+(?:les?\s+|la\s+|l['’]\s*)?([\p{L}\p{N} '’-]{1,30})$/u) || [])[1] || "";
    const r = agir.minuteur(s, nom);
    if (r.statut >= 400) return rep(r.json.erreur, false);
    const dit = s % 3600 === 0 ? `${s / 3600} heure${s > 3600 ? "s" : ""}` : s % 60 === 0 ? `${s / 60} minute${s > 60 ? "s" : ""}` : `${s} seconde${s > 1 ? "s" : ""}`;
    return rep(`Minuteur${nom ? ` « ${nom.trim()} »` : ""} de ${dit} lancé.`);
  }
  if (/\b(donnees|forfait|4g)\b/.test(m)) return rep("Données 4G : 23,4 Go sur 100 Go ce mois-ci, soit 23 %.");
  if (/comment va|etat|ca va la tour|temperature/.test(m)) return rep(agir.etat());
  if (/\bmusique\b/.test(m)) return rep(/pause|arrete|coupe/.test(m) ? "Musique en pause." : /suivant/.test(m) ? "Morceau suivant." : "Musique lancée sur la tour.");
  if (/\b(pc|ordi|ordinateur)\b/.test(m) && /reveille|allume/.test(m)) return rep("Signal de réveil envoyé à PC de Justin.");
  if (/quelle heure/.test(m)) { const d = new Date(); return rep(`Il est ${d.getHours()} h ${String(d.getMinutes()).padStart(2, "0")}.`); }
  if (/quel temps|meteo/.test(m)) return rep("À Toulouse : 14 degrés, ciel dégagé.");
  return rep("Je n'ai pas compris. Essaie par exemple « mode cinéma pendant 3 heures » ou « minuteur de 10 minutes pour les pâtes ».", false);
}

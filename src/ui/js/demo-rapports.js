// 1.0.64 : rapports et historique en démonstration. Même contrat que ydz/rapport.py (GET /api/rapport/semaine, bloc
// « rapport_semaine » de /api/etat) et ydz/journal_alertes.py (GET /api/alertes : filtres, bornes, pagination).
// Données d'exemple plausibles, rien ne sort de la page, rien n'est gardé.
//   ?semaine=1          le bloc « Rapport de la semaine » est prêt (comme un lundi à 8 h) dans le rapport du matin
//   ?alertes_vide=1     aucune alerte gardée (état vide)
//   ?rapport_vide=1     un seul mois (état vide des graphiques ; voir demo-photos.js)
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const NOMS_TYPES = [["noeud", "Nœud hors ligne"], ["temperature", "Température"], ["tour", "Tour en alerte"], ["app", "Application en panne"],
  ["disque", "Disque presque plein"], ["nouvel_appareil", "Appareil inconnu"], ["presence", "Allées et venues"], ["sauvegarde", "Sauvegarde"],
  ["cle_tailscale", "Clé Tailscale"], ["debit", "Test de débit"], ["minecraft", "Joueurs Minecraft"], ["maj_apps", "Mises à jour des apps"],
  ["maj_ydz", "Mises à jour de YDZ OS"], ["agents", "Missions programmées"], ["horloge", "Minuteur et réveil"], ["donnees", "Données 4G"],
  ["pin", "Code PIN"], ["rapport", "Rapport du mois"], ["raccourci", "Raccourcis Siri"], ["rappel", "Rappels"], ["rapport_semaine", "Rapport de la semaine"],
  ["alimentation", "Alimentation du Pi"], ["stockage", "Santé des disques"], ["integrite", "Fichiers de YDZ OS modifiés"]];
const IDS = new Set(NOMS_TYPES.map((t) => t[0]));
const deux = (n) => String(n).padStart(2, "0");
const iso = (d) => `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`;
const alea = (i, k) => Math.abs(Math.sin(i * 12.9898 + k * 78.233) * 43758.5453) % 1;

function lundi(d) { const x = new Date(d); x.setHours(0, 0, 0, 0); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; }
function cleSemaine(l) {
  const j = new Date(l); j.setDate(j.getDate() + 3);                     // le jeudi décide de l'année ISO
  const a = j.getFullYear(), p = new Date(a, 0, 4);
  const w = 1 + Math.round((lundi(j) - lundi(p)) / (7 * 86400000));
  return `${a}-W${deux(w)}`;
}

function uneSemaine(l, i, jusquIci) {
  const fin = new Date(l); fin.setDate(fin.getDate() + 6);
  const debut = l.getTime() / 1000;
  const sec = Math.max(1, (jusquIci ? Date.now() / 1000 : debut + 7 * 86400) - debut);
  const k = jusquIci ? sec / (7 * 86400) : 1;
  const pct = i === 2 ? 97.4 : 99.2 + alea(i, 1) * 0.8;
  const go = k * (3.2 + alea(i, 2) * 4);
  const aff = Math.round(k * (6 + alea(i, 3) * 4));
  const manques = i === 2 ? 2 : Math.round(alea(i, 4) * 1.3);
  return {
    semaine: cleSemaine(l), lundi: iso(l), dimanche: iso(fin), jusqu_ici: jusquIci, debut: Math.floor(debut), secondes: Math.round(sec),
    fonctionnement_s: Math.round((sec * pct) / 100), fonctionnement_pct: Math.round(pct * 10) / 10, redemarrages: i === 2 ? 1 : 0,
    temp_moy: Math.round((49 + alea(i, 5) * 5) * 10) / 10, temp_max: Math.round((60 + alea(i, 6) * 11) * 10) / 10,
    sauvegardes: { reussies: Math.round(k * 7) - (i === 2 ? 2 : 0), ratees: i === 2 ? 2 : 0, verifiees: Math.max(0, Math.round(k * 7) - 1) },
    maj_ydz: i === 1 ? 1 : 0, alertes: { crit: i === 2 ? 1 : 0, warn: Math.round(k * (1 + alea(i, 7) * 4)), info: Math.round(k * (4 + alea(i, 8) * 8)) },
    apps: { installees: i === 3 ? 1 : 0, retirees: 0 }, missions: Math.round(k * (1 + alea(i, 9) * 2)), taches_agents: Math.round(k * (4 + alea(i, 10) * 6)),
    inconnus: i === 4 ? 1 : 0, donnees: { octets: Math.round(go * 1e9) },
    rappels: { affiches: aff, faits: Math.max(0, aff - manques), manques: Math.min(aff, manques) },
    jeux: i > 4 ? [] : [["Tibo", 9], ["Justin", 7.5], ["Pixel_31", 2.4]].map(([nom, h], n) => ({ nom, s: Math.round(k * h * 3600 * (0.6 + alea(i, 11 + n))) })),   // 1.0.70
  };
}

export function rapportSemaineDemo() {
  const l0 = lundi(new Date());
  const semaines = [];
  for (let i = 1; i <= 8; i++) { const l = new Date(l0); l.setDate(l.getDate() - 7 * i); semaines.push(uneSemaine(l, i, false)); }
  return { courante: uneSemaine(l0, 0, true), semaines, genere: Math.floor(Date.now() / 1000), garde_semaines: 8 };
}

export function rapportSemaineResumeDemo() {
  const r = rapportSemaineDemo();
  const pret = Q.get("semaine") === "1" || (new Date().getDay() === 1 && new Date().getHours() >= 8);
  return pret ? { pret: true, semaine: r.semaines[0].semaine, apercu: r.semaines[0], avant: r.semaines[1] } : { pret: false, semaine: r.semaines[0].semaine };
}

// ------------------------------------------------------------------------------------------------ journal des alertes
const MODELES = [
  ["temperature", "warn", "Pi One chauffe : 76 °C"], ["temperature", "crit", "Pi One chauffe : 81 °C"], ["noeud", "warn", "VAULT ne répond plus"],
  ["noeud", "ok", "VAULT est de nouveau en ligne"], ["sauvegarde", "info", "Sauvegarde vers le PC réussie et vérifiée"],
  ["sauvegarde", "warn", "Sauvegarde ratée : Le PC est injoignable."], ["nouvel_appareil", "warn", "Appareil inconnu sur le réseau"],
  ["presence", "info", "Appareil suivi : arrivé sur le réseau"], ["presence", "info", "Appareil suivi : parti du réseau"],
  ["maj_apps", "info", "Jellyfin : nouvelle version disponible"], ["maj_ydz", "info", "YDZ OS 1.0.64 est prête à installer"],
  ["app", "warn", "VAULT : jellyfin s'est arrêtée"], ["disque", "warn", "VAULT : disque « donnees » se remplit à 86 %"],
  ["donnees", "warn", "Forfait 4G : 80 % utilisés (40 Go sur 50)"], ["debit", "warn", "Le test de débit Internet a échoué"],
  ["rappel", "info", "Rappel"], ["minecraft", "info", "Un joueur a rejoint le serveur Minecraft"], ["pin", "warn", "Code PIN verrouillé (réseau local) après 5 essais"],
  ["autre", "crit", "Internet est coupé."], ["autre", "ok", "Internet est rétabli (coupure de 4 min)."], ["autre", "info", "Rendez-vous bientôt"],
];
let ALERTES = null;
function alertes() {
  if (ALERTES) return ALERTES;
  if (Q.get("alertes_vide") === "1") { ALERTES = []; return ALERTES; }
  const now = Math.floor(Date.now() / 1000);
  const out = [];
  let t = now - 20 * 60;
  for (let i = 0; i < 400; i++) {                                         // environ 60 jours : la période « 90 jours » se voit
    const m = MODELES[Math.floor(alea(i, 11) * MODELES.length)];
    const e = { t, type: m[0], niveau: m[1], texte: m[2] };
    if (i === 3 || i === 4) e.mode = "cinema";                            // deux alertes retenues par le mode Cinéma
    out.push(e);
    t -= Math.round(1800 + alea(i, 12) * 6 * 3600);
  }
  ALERTES = out;
  return ALERTES;
}
const plier = (t) => String(t || "").normalize("NFKD").toLowerCase().replace(/[̀-ͯ]/g, "");
const borne = (v, lo, hi, d) => (/^\d{1,6}$/.test(v || "") ? Math.max(lo, Math.min(hi, Number(v))) : d);

export function alertesDemo(requete) {
  const q = new URLSearchParams(requete || "");
  const type = IDS.has(q.get("type")) || q.get("type") === "autre" ? q.get("type") : "tout";
  const gravite = ["crit", "warn", "info"].includes(q.get("gravite")) ? q.get("gravite") : "tout";
  const periode = ["jour", "7j", "30j", "tout"].includes(q.get("periode")) ? q.get("periode") : "30j";
  const cherche = plier(q.get("q")).trim().slice(0, 60);
  const limite = borne(q.get("limite"), 1, 100, 25), decalage = borne(q.get("decalage"), 0, 500, 0);
  const now = Date.now() / 1000;
  const minuit = new Date(); minuit.setHours(0, 0, 0, 0);
  const depuis = periode === "jour" ? minuit.getTime() / 1000 : periode === "7j" ? now - 7 * 86400 : now - (periode === "30j" ? 30 : 90) * 86400;
  const l = alertes().filter((e) => e.t >= depuis && (type === "tout" || e.type === type)
    && (gravite === "tout" || e.niveau === gravite || (gravite === "info" && e.niveau === "ok")) && (!cherche || plier(e.texte).includes(cherche)));
  return { entrees: l.slice(decalage, decalage + limite).map((e) => ({ ...e })), total: l.length, limite, decalage,
    filtres: { type, gravite, periode, q: cherche }, types: NOMS_TYPES.map(([id, nom]) => ({ id, nom })), garde: { entrees: 500, jours: 90 } };
}

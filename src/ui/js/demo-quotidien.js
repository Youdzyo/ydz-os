// 1.0.63 : vie quotidienne en démonstration. Même contrat que ydz/quotidien.py (GET/POST /api/quotidien, bloc
// « quotidien » de /api/etat). Données d'exemple : « Poubelle jaune » (un mardi sur deux), « Arroser les plantes »,
// « Dentiste » (rendez-vous). Rien ne sort de la page, rien n'est gardé.
//   ?rappels_vide=1    aucun rappel (état vide)
//   ?carte=1           la carte « Poubelle jaune » est affichée (écran de la tour, accueil)
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"];
const ICONES = ["poubelle", "plante", "courses", "rendez-vous", "sport", "autre"];
const FREQ = ["jour", "semaine", "2semaines", "mois", "date"];
const maintenant = () => Math.floor(Date.now() / 1000);
const deux = (n) => String(n).padStart(2, "0");
const iso = (d) => `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`;
const dans = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d); };
const id8 = () => Math.random().toString(16).slice(2, 10).padEnd(8, "0");
const ok = (json = {}) => ({ statut: 200, json: { ok: true, ...json } });
const err = (statut, code, erreur) => ({ statut, json: { erreur, code } });
const RE_SALE = /[\u0000-\u001f\u007f-\u009f\u00ad\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb]/g;
const nettoyer = (v) => String(v ?? "").replace(RE_SALE, "").replace(/[<>"'`\\]/g, (c) => ({ "<": "‹", ">": "›", '"': "”", "'": "’", "`": "ˋ", "\\": "/" }[c])).replace(/\s+/g, " ").trim().slice(0, 40);

const R = Q.get("rappels_vide") === "1" ? [] : [
  { id: "d1a2b3c4", nom: "Poubelle jaune", heure: "19:30", icone: "poubelle", frequence: "2semaines", jours: ["mar"], jour_mois: null, date: null, depart: dans(0), annonce: "son", notifier: true, actif: true },
  { id: "e5f6a7b8", nom: "Arroser les plantes", heure: "18:00", icone: "plante", frequence: "semaine", jours: ["mer", "sam"], jour_mois: null, date: null, depart: null, annonce: "visuel", notifier: false, actif: true },
  { id: "c9d0e1f2", nom: "Dentiste", heure: "16:30", icone: "rendez-vous", frequence: "date", jours: [], jour_mois: null, date: dans(0), depart: null, annonce: "son", notifier: true, actif: true },
  { id: "a3b4c5d6", nom: "Payer le loyer", heure: "09:00", icone: "autre", frequence: "mois", jours: [], jour_mois: 31, date: null, depart: null, annonce: "visuel", notifier: true, actif: true },
];
let CARTES = Q.get("carte") === "1" && R.length ? [{ id: R[0].id, depuis: maintenant() - 120, son: false }] : [];

function tombe(r, d) {
  if (r.frequence === "jour") return true;
  if (r.frequence === "date") return r.date === iso(d);
  if (r.frequence === "mois") { const der = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate(); return d.getDate() === Math.min(r.jour_mois, der); }
  if (!r.jours.includes(JOURS[(d.getDay() + 6) % 7])) return false;
  if (r.frequence === "semaine") return true;
  const lundi = (x) => { const y = new Date(x); y.setHours(12, 0, 0, 0); y.setDate(y.getDate() - ((y.getDay() + 6) % 7)); return y; };
  const dep = new Date(`${r.depart}T12:00:00`);
  return Math.round((lundi(d) - lundi(dep)) / (7 * 86400000)) % 2 === 0;
}
function prochain(r) {
  if (!r.actif) return null;
  for (let k = 0; k < 63; k++) {
    const d = new Date(); d.setDate(d.getDate() + k);
    if (!tombe(r, d)) continue;
    d.setHours(Number(r.heure.slice(0, 2)), Number(r.heure.slice(3)), 0, 0);
    if (d.getTime() / 1000 > maintenant()) return Math.floor(d.getTime() / 1000);
  }
  return null;
}

export function quotidienDemo() {
  const auj = iso(new Date());
  return {
    rappels: R.map((r) => ({ ...r, jours: [...r.jours], prochain: prochain(r), passe: r.frequence === "date" && r.date < auj })),
    cartes: CARTES.map((c) => { const r = R.find((x) => x.id === c.id); return { id: c.id, nom: r.nom, icone: r.icone, heure: r.heure, depuis: c.depuis, son: false, date: r.date }; }).filter((c) => c.nom),
    attente_matin: false, muet: null, heure: maintenant(), bornes: { rappels: 20, nom: 40, rattrapage_h: 12, date_jours: 366 },
  };
}

/** Rendez-vous du jour, pour l'agenda de démonstration (comme agenda.py avec quotidien.rendez_vous). */
export function rendezVousDuJour() {
  const auj = iso(new Date());
  return R.filter((r) => r.frequence === "date" && r.actif && r.date === auj).map((r) => {
    const d = new Date(); d.setHours(Number(r.heure.slice(0, 2)), Number(r.heure.slice(3)), 0, 0);
    return { debut: Math.floor(d.getTime() / 1000), heure: r.heure, titre: r.nom, lieu: null, journee_entiere: false, local: true };
  });
}

export function quotidienAgir(b, noter = () => {}) {
  const permis = { regler: ["id", "nom", "heure", "icone", "frequence", "jours", "jour_mois", "date", "depart", "annonce", "notifier", "actif"], supprimer: ["id"], fait: ["id"] }[b?.action];
  if (!permis) return err(400, "action", "Action inconnue (regler, supprimer, fait).");
  if (Object.keys(b).some((k) => k !== "action" && !permis.includes(k))) return err(400, "champ", "Champ non permis.");
  if ("id" in b && !/^[0-9a-f]{8}$/.test(b.id || "")) return err(400, "id", "« id » invalide.");
  if (b.action === "fait") {
    if (!CARTES.some((c) => c.id === b.id)) return err(404, "inconnu_id", "Cette carte n'est plus affichée.");
    CARTES = CARTES.filter((c) => c.id !== b.id);
    noter("Rappel fait");
    return ok(quotidienDemo());
  }
  if (b.action === "supprimer") {
    if (!R.some((r) => r.id === b.id)) return err(404, "inconnu_id", "Ce rappel n'existe pas.");
    R.splice(R.findIndex((r) => r.id === b.id), 1);
    CARTES = CARTES.filter((c) => c.id !== b.id);
    noter("Rappel supprimé");
    return ok(quotidienDemo());
  }
  if ("heure" in b && !/^([01]\d|2[0-3]):[0-5]\d$/.test(b.heure || "")) return err(400, "heure", "« heure » : de la forme 07:30.");
  if ("icone" in b && !ICONES.includes(b.icone)) return err(400, "icone", "Icône inconnue.");
  if ("frequence" in b && !FREQ.includes(b.frequence)) return err(400, "frequence", "Fréquence inconnue.");
  if ("jours" in b && (!Array.isArray(b.jours) || b.jours.some((j) => !JOURS.includes(j)))) return err(400, "jours", "Jours invalides.");
  if ("nom" in b && (typeof b.nom !== "string" || b.nom.length > 200 || !nettoyer(b.nom))) return err(400, "nom", "Donne un nom au rappel.");
  let r = b.id ? R.find((x) => x.id === b.id) : null;
  if (b.id && !r) return err(404, "inconnu_id", "Ce rappel n'existe pas.");
  if (!r) {
    if (!("nom" in b) || !("heure" in b) || !("frequence" in b)) return err(400, "champ", "Indique le nom, l'heure et la fréquence.");
    if (R.length >= 20) return err(409, "plein", "Déjà 20 rappels : supprime-en un d'abord.");
    r = { id: id8(), nom: "", heure: "08:00", icone: "autre", frequence: "jour", jours: [], jour_mois: null, date: null, depart: null, annonce: "visuel", notifier: false, actif: true };
    R.push(r);
  }
  for (const k of ["heure", "icone", "frequence", "annonce", "notifier", "actif", "jour_mois", "date", "depart"]) if (k in b) r[k] = b[k];
  if ("nom" in b) r.nom = nettoyer(b.nom);
  if ("jours" in b) r.jours = JOURS.filter((j) => b.jours.includes(j));
  if (r.frequence === "2semaines" && !r.depart) r.depart = dans(0);
  noter(b.id ? "Rappel modifié" : "Rappel ajouté");
  return ok(quotidienDemo());
}

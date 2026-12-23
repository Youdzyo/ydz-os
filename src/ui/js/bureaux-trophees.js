// YDZ — le tableau d'honneur des Bureaux de Claude (1.0.55). Interface seule, sans DOM : testable tel quel.
//
// Douze trophées (huit jusqu'à la 1.0.71 ; les quatre derniers, de fiabilité, en 1.0.72 : ajoutés à la fin, l'ordre et la mémoire des
// autres ne changent pas), gagnés selon des faits RÉELS lus dans l'état que le démon publie déjà (/api/etat, S.etat) — aucune requête
// nouvelle — et retenus par ce navigateur seulement (localStorage, clé « ydz_bureaux_trophees », par appareil). Ce qui est
// compté (tâches finies, missions accomplies, caresses au chat) l'est quand cet appareil le voit.
//
// Champs de l'état lus (chacun revérifié ici : types, bornes, tailles) :
//   agents.equipe[].id, agents.equipe[].run.{etat, fin, mission}   tâches d'agents terminées, équipe complète ;
//   agents.mission.{n, etat}                                         mission d'équipe accomplie ;
//   noeuds[].{en_ligne, uptime, apps}                                durée de fonctionnement, apps installées ;
//   scene.{calme, sauv, jours, niv}                                  séries et niveau de la tour (1.0.72, ydz/scene.py) ;
//   maj_apps                                                         mises à jour d'apps en attente.
// La mémoire est traitée comme douteuse : JSON invalide, trop gros, mal formé ou stockage plein — on repart de ce qui est
// sûr, sans jamais planter ; une écriture refusée (stockage plein, navigation privée) garde les trophées pour la page.

export const CLE_TROPHEES = "ydz_bureaux_trophees";
const JOUR = 86400;
const MAX_TEXTE = 16384;                  // une mémoire plus grosse est ignorée (elle ne peut venir que d'ailleurs)
const MAX_VUES = 60, MAX_MISSIONS = 20, MAX_COMPTE = 1e6;

/**
 * Les trophées, dans l'ordre du tableau. quoi : ce qu'il faut faire (montré grisé tant qu'il n'est pas gagné) ; dessin : le
 * petit dessin du tableau d'honneur dans la scène ; ton : sa couleur ; icone : celle du dialogue.
 */
export const TROPHEES = [
  { id: "premiere-tache", nom: "Premier coup de main", quoi: "Un agent termine une tâche que tu lui as confiée.", dessin: "medaille", ton: "#7FBF8E", icone: "circle-check" },
  { id: "dix-taches", nom: "Équipe rodée", quoi: "10 tâches d'agents terminées (vues sur cet appareil).", dessin: "coupe", ton: "#F6C445", icone: "badge-check", but: 10 },
  { id: "premiere-mission", nom: "Esprit d'équipe", quoi: "Une mission d'équipe accomplie.", dessin: "coupe", ton: "#E8A33D", icone: "users" },
  { id: "equipe-complete", nom: "Bureaux pleins", quoi: "Six agents dans l'équipe : un à chaque bureau.", dessin: "etoile", ton: "#5AA9E6", icone: "layout-grid" },
  { id: "sept-jours", nom: "Une semaine sans pause", quoi: "La tour allumée depuis 7 jours sans redémarrer.", dessin: "horloge", ton: "#B57BE0", icone: "clock", jours: 7 },
  { id: "trente-jours", nom: "Increvable", quoi: "La tour allumée depuis 30 jours sans redémarrer.", dessin: "horloge", ton: "#E5484D", icone: "timer", jours: 30 },
  { id: "a-jour", nom: "Tout est à jour", quoi: "Des apps installées, et aucune mise à jour d'app en attente.", dessin: "bouclier", ton: "#4FC3C7", icone: "shield-check" },
  { id: "ami-du-chat", nom: "Ami du chat", quoi: "50 caresses au chat (touche-le dans la scène).", dessin: "patte", ton: "#EC6FA0", icone: "heart", but: 50 },
  // 1.0.72 — fiabilité
  { id: "mois-calme", nom: "Un mois tranquille", quoi: "30 jours de suite sans alerte critique.", dessin: "bouclier", ton: "#7FBF8E", icone: "shield-check", champ: "calme", but: 30 },
  { id: "dix-sauvegardes", nom: "Toujours à l'abri", quoi: "10 sauvegardes réussies d'affilée.", dessin: "medaille", ton: "#5AA9E6", icone: "hard-drive-upload", champ: "sauv", but: 10 },
  { id: "cent-jours", nom: "Cent jours", quoi: "100 jours d'allumage en tout.", dessin: "horloge", ton: "#F6C445", icone: "power", champ: "jours", but: 100 },
  { id: "niveau-dix", nom: "Grande tour", quoi: "La tour atteint le niveau 10.", dessin: "etoile", ton: "#E8A33D", icone: "star", champ: "niv", but: 10 },
];
export const IDS = TROPHEES.map((t) => t.id);

const vide = () => ({ v: 1, g: {}, n: 0, k: [], m: [], c: 0 });
const entier = (v, max = MAX_COMPTE) => (Number.isSafeInteger(v) && v >= 0 ? Math.min(v, max) : 0);

/** La mémoire relue, nettoyée : rien d'inconnu ne passe. */
export function lireMemoire(texte, maintenant = Date.now()) {
  const m = vide();
  try {
    if (typeof texte !== "string" || !texte || texte.length > MAX_TEXTE) return m;
    const r = JSON.parse(texte);
    if (!r || typeof r !== "object" || Array.isArray(r)) return m;
    const g = r.g && typeof r.g === "object" && !Array.isArray(r.g) ? r.g : {};
    for (const id of IDS) {
      const d = Object.prototype.hasOwnProperty.call(g, id) ? g[id] : null;
      // une date plausible : après 2020, pas dans le futur (à un jour près)
      if (Number.isSafeInteger(d) && d > 1577836800000 && d < maintenant + JOUR * 1000) m.g[id] = d;
    }
    m.n = entier(r.n); m.c = entier(r.c);
    if (Array.isArray(r.k)) m.k = r.k.slice(-MAX_VUES).filter((x) => typeof x === "string" && x.length <= 80);
    if (Array.isArray(r.m)) m.m = r.m.slice(-MAX_MISSIONS).filter((x) => Number.isSafeInteger(x) && x >= 0);
  } catch { return vide(); }
  return m;
}

/** La durée de fonctionnement de la tour (s) : celle du nœud en ligne allumé depuis le plus longtemps ; null : inconnue. */
export function dureeTour(e) {
  const noeuds = Array.isArray(e?.noeuds) ? e.noeuds.slice(0, 16) : [];
  let max = null;
  for (const n of noeuds) {
    if (!n || typeof n !== "object" || n.en_ligne === false) continue;
    const u = n.uptime;
    if (typeof u === "number" && Number.isFinite(u) && u >= 0 && u < 20 * 365 * JOUR) max = max === null ? u : Math.max(max, u);
  }
  return max;
}
/** Combien d'apps sont installées (sur tous les nœuds) ; et les mises à jour d'apps en attente sont-elles toutes faites ? */
function appsAJour(e) {
  const noeuds = Array.isArray(e?.noeuds) ? e.noeuds.slice(0, 16) : [];
  let apps = 0;
  for (const n of noeuds) if (n && typeof n === "object" && Array.isArray(n.apps)) apps += Math.min(n.apps.length, 200);
  return apps > 0 && Array.isArray(e?.maj_apps) && e.maj_apps.length === 0;
}

/**
 * Le tableau d'honneur. env : { stockage (getItem / setItem), maintenant () => ms, cle }.
 *   observer(etat) : lit l'état publié, compte ce qui est nouveau, renvoie les trophées gagnés à l'instant (dans l'ordre) ;
 *   caresse() : une caresse de plus au chat (renvoie les trophées gagnés à l'instant) ;
 *   liste() : chaque trophée, gagné ou non, avec sa date et sa progression.
 */
export function creerTrophees(env = {}) {
  const stockage = env.stockage || null;
  const maintenant = env.maintenant || (() => Date.now());
  const cle = env.cle || CLE_TROPHEES;
  let mem;
  try { mem = lireMemoire(stockage?.getItem(cle), maintenant()); } catch { mem = vide(); }
  let duree = null, plein = false;
  const vu = { equipe: false, aJour: false, scene: {} };

  function ecrire() {
    try { stockage?.setItem(cle, JSON.stringify(mem)); plein = false; } catch { plein = true; }      // plein ou interdit : gardé pour la page
  }
  /** Ce que valent les critères, d'après ce qui est compté et le dernier état vu. */
  function critere(t) {
    if (t.champ) return entier(vu.scene[t.champ]) >= t.but;      // (1.0.72)
    switch (t.id) {
      case "premiere-tache": return mem.n >= 1;
      case "dix-taches": return mem.n >= 10;
      case "premiere-mission": return mem.m.length > 0;
      case "equipe-complete": return vu.equipe;
      case "sept-jours": case "trente-jours": return duree !== null && duree >= t.jours * JOUR;
      case "a-jour": return vu.aJour;
      case "ami-du-chat": return mem.c >= 50;
      default: return false;
    }
  }
  function evaluer(change) {
    const nouveaux = [];
    for (const t of TROPHEES) if (!mem.g[t.id] && critere(t)) { mem.g[t.id] = maintenant(); nouveaux.push(t); }
    if (nouveaux.length || change) ecrire();
    return nouveaux;
  }

  return {
    observer(e) {
      if (!e || typeof e !== "object") return [];
      let change = false;
      try {
        const ag = e.agents && typeof e.agents === "object" ? e.agents : {};
        const equipe = (Array.isArray(ag.equipe) ? ag.equipe.slice(0, 6) : []).filter((a) => a && typeof a === "object");
        for (const a of equipe) {
          const r = a.run;
          if (!r || typeof r !== "object" || r.etat !== "termine" || r.mission != null) continue;      // les missions comptent à part
          if (!Number.isSafeInteger(r.fin) || (typeof a.id !== "string" && !Number.isSafeInteger(a.id))) continue;
          const k = String(a.id).slice(0, 48) + ":" + r.fin;
          if (mem.k.includes(k)) continue;
          mem.k.push(k); if (mem.k.length > MAX_VUES) mem.k.splice(0, mem.k.length - MAX_VUES);
          mem.n = Math.min(MAX_COMPTE, mem.n + 1); change = true;
        }
        const mi = ag.mission;
        if (mi && typeof mi === "object" && mi.etat === "termine" && Number.isSafeInteger(mi.n) && mi.n >= 0 && !mem.m.includes(mi.n)) {
          mem.m.push(mi.n); if (mem.m.length > MAX_MISSIONS) mem.m.splice(0, mem.m.length - MAX_MISSIONS);
          change = true;
        }
        vu.equipe = equipe.length >= 6;
        vu.aJour = appsAJour(e);
        duree = dureeTour(e);
        vu.scene = e.scene && typeof e.scene === "object" && !Array.isArray(e.scene) ? e.scene : {};
      } catch { return []; }
      return evaluer(change);
    },
    caresse() {
      mem.c = Math.min(MAX_COMPTE, mem.c + 1);
      return evaluer(true);
    },
    liste() {
      return TROPHEES.map((t, rang) => {
        let progres = "";
        if (!mem.g[t.id]) {
          if (t.id === "dix-taches") progres = `${Math.min(mem.n, 10)} sur 10`;
          else if (t.id === "ami-du-chat") progres = `${Math.min(mem.c, 50)} sur 50`;
          else if (t.champ) progres = `${Math.min(entier(vu.scene[t.champ]), t.but)} sur ${t.but}`;
          else if (t.jours && duree !== null) progres = `${Math.min(t.jours, Math.floor(duree / JOUR))} jour${Math.floor(duree / JOUR) > 1 ? "s" : ""} sur ${t.jours}`;
        }
        return { ...t, rang, gagne: Boolean(mem.g[t.id]), date: mem.g[t.id] || null, progres };
      });
    },
    /** Le masque des trophées gagnés (bit i : le trophée i), pour le dessin de la scène. */
    masque() { return TROPHEES.reduce((m, t, i) => (mem.g[t.id] ? m | (1 << i) : m), 0); },
    nombre() { return TROPHEES.filter((t) => mem.g[t.id]).length; },
    /** Mode démo : un trophée gagné tout de suite (et seulement en démo : l'appelant s'en assure). */
    accorder(id) { if (!IDS.includes(id) || mem.g[id]) return []; mem.g[id] = maintenant(); ecrire(); return TROPHEES.filter((t) => t.id === id); },
    /** Pour les essais et le mode démo. */
    _memoire: () => mem,
    _plein: () => plein,
  };
}

// Démonstration 1.0.72 : scène et fun. Mêmes formes de JSON que ydz/scene.py ; rien ne sort de la page, rien n'est gardé. Noms inventés.
//   ?scene=vide : une tour toute neuve   ?decor=hiver… : un décor choisi   ?bulletin=1 : les agents disent leur bulletin en arrivant
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const VIDE = Q.get("scene") === "vide", J = 86400, T0 = Math.floor(Date.now() / 1000);
const err = (statut, code, erreur) => ({ statut, json: { erreur, code } });
const iso = (k = 0) => { const d = new Date(); d.setDate(d.getDate() + k); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const ACC = { grelot: 10, noeud: 20, bandana: 30, bonnet: 45, chapeau: 60, couronne: 80 }, PAN = { bleu: 15, etoiles: 40, royal: 70 };
const DECORS = ["auto", "eteint", "hiver", "printemps", "ete", "automne", "halloween", "noel", "nouvel-an", "anniversaire"];
const C = VIDE ? { a: 0, max: 0, acc: "", panier: "", c: 0, g: 0, gt: 0 } : { a: 64, max: 71, acc: "chapeau", panier: "etoiles", c: 1, g: 1, gt: T0 - 5 * 3600 };
const R = { decor: DECORS.includes(Q.get("decor")) ? Q.get("decor") : "auto", avril: true, astuce: true, fete: null, bulletin_notifier: false };
let REC = VIDE ? {} : { 2048: { m: { score: 12404, tuile: 1024, coups: 702, duree_s: 611, t: T0 - 3 * J } }, paires: { 8: { coups: 13, duree_s: 41, t: T0 - J } }, morpion: { normal: { serie: 4, t: T0 - 2 * J } } };
let rappels = false, n = 0x50;
let ECH = VIDE ? [] : [{ id: "5c000001", tache: "Faire de la place sur le disque avant les vacances", date: iso(3), faite: null, resultat: "" }, { id: "5c000002", tache: "Relire les règles du serveur Minecraft avec Sam", date: iso(-2), faite: null, resultat: "" },
  { id: "5c000003", tache: "Préparer le bilan du mois", date: iso(-1), faite: T0 - 20 * 3600, resultat: "Mois calme : aucune alerte critique, 29 sauvegardes réussies." }];
const PROG = VIDE ? { points: 3, niveau: 1, dans: 3, large: 50, calme: 0, calme_depuis: false, sauvegardes: 1, jours: 1, mois: { calmes: 0, allumes: 1, sauvegardes: 1, maj: 0, missions: 0, taches: 0, points: 3 } }
  : { points: 1137, niveau: 7, dans: 87, large: 350, calme: 23, calme_depuis: true, sauvegardes: 41, jours: 196, mois: { calmes: 20, allumes: 22, sauvegardes: 21, maj: 3, missions: 6, taches: 9, points: 155 } };
const edition = () => iso(new Date().getHours() >= 19 ? 0 : -1);
const faim = () => C.g < 2 && Date.now() / 1000 - C.gt >= 4 * 3600;
const chat = () => ({ affection: C.a, max: C.max, palier: [20, 40, 60, 80].filter((p) => C.a >= p).length, accessoire: C.acc, panier: C.panier, caresses_reste: 4 - C.c, gamelle: faim(), gamelle_a: C.g < 2 && !faim() ? C.gt + 4 * 3600 : null,
  accessoires: Object.entries(ACC).map(([id, a]) => ({ id, a, ouvert: C.max >= a })), paniers: Object.entries(PAN).map(([id, a]) => ({ id, a, ouvert: C.max >= a })) });
const naissance = () => ({ date: R.fete || `${new Date().getFullYear() - 1}-09-14`, estimee: !R.fete });
export const sceneDemo = (invites = false) => (invites ? { chat: { o: C.acc, n: C.panier }, decor: R.decor, avril: R.avril, invites: true }
  : { chat: { a: C.a, o: C.acc, n: C.panier, g: faim(), c: 4 - C.c }, decor: R.decor, avril: R.avril, fete: naissance().date, astuce: R.astuce, niv: PROG.niveau, pc: Math.floor(100 * PROG.dans / PROG.large), calme: PROG.calme, sauv: PROG.sauvegardes, jours: PROG.jours,
    ed: edition(), ech: [ECH.filter((e) => !e.faite).length, ECH.filter((e) => !e.faite && e.date < iso()).length] });
export function sceneLire() {
  return { chat: chat(), reglages: { ...R, anniversaire: naissance() }, records: JSON.parse(JSON.stringify(REC)), progression: PROG,
    echeances: [...ECH].sort((a, b) => Boolean(a.faite) - Boolean(b.faite) || a.date.localeCompare(b.date)).map((e) => ({ ...e, jours: Math.round((new Date(`${e.date}T12:00:00`) - new Date(`${iso()}T12:00:00`)) / 864e5) })),
    rappels, edition: edition(), heure: Math.floor(Date.now() / 1000), bornes: { echeances: 20, tache: 160, decors: DECORS, paires: [6, 8, 10] } };
}
export const sceneRappels = (types) => { if (typeof types?.echeance === "boolean") rappels = types.echeance; };
export function bulletinDemo(equipe, jour) {
  const der = edition(), k = jour === der || !jour ? 0 : 1;
  const l = VIDE ? ["Pas une alerte de la journée. J'ai fait ma ronde pour rien, et c'est tant mieux.", "De mon côté, journée tranquille.", "J'ai tenu compagnie au chat."]
    : [["Journée sans alerte : la tour ronronne.", "La sauvegarde est bien arrivée sur le PC.", "2 joueurs sur le serveur Minecraft ; le plus assidu : Pixel_31, 1 h 20.", "2 missions à finir bientôt. On s'y met ?", "La tour a consommé 312 Mo de données.", "J'ai tenu compagnie au chat."],
      ["Rien de critique, mais 1 avertissement à lire quand tu as le temps.", "Sauvegarde faite : tes réglages sont à l'abri.", "Rien à ajouter : tout roule.", "De mon côté, journée tranquille.", "148 Mo sont passés par la connexion de la tour.", "J'ai rangé mon bureau et arrosé la plante."]][k];
  return { jour: jour || der, phrases: equipe.map((a, i) => ({ id: a.id, nom: a.nom, couleur: a.couleur, sujet: "calme", texte: l[i % l.length] })), jours: VIDE ? [der] : Array.from({ length: 7 }, (_, i) => iso((new Date().getHours() >= 19 ? 0 : -1) - i)), notifier: R.bulletin_notifier, heure_edition: 19 };
}
export function anneeDemo() {
  const a = new Date().getFullYear(), m = new Date().getMonth() + 1, d = Math.max(1, m - 6);
  return { annee: a, annees: [a], mois: m - d + 1, jours: PROG.jours, compteurs: { redemarrages: 9, sauvegardes_ok: 188, sauvegardes_ratees: 4, sauvegardes_verifiees: 26, maj_ydz: 24, alertes_crit: 3, alertes_warn: 41, alertes_info: 212, apps_installees: 11, apps_retirees: 3, missions: 38, taches_agents: 71, inconnus: 5 },
    octets: 148e9, temp_max: 71.4, joueurs: [{ nom: "Pixel_31", s: 151200 }, { nom: "Alex_mine", s: 98400 }, { nom: "Sam_42", s: 20700 }], secondes_jeu: 270300, calme: PROG.calme, niveau: PROG.niveau, points: PROG.points, echeances: 6,
    manque: [`La tour compte depuis le 11 ${["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"][d - 1]} ${a} : ce qui s'est passé avant n'est pas dans ce bilan.`,
      "Le temps de jeu est le total depuis que la tour le compte, pas seulement celui de cette année.", "Les trophées sont gardés par chaque appareil : ceux-ci sont ceux de l'appareil que tu regardes."],
    par_mois: Array.from({ length: m - d + 1 }, (_, i) => ({ mois: `${a}-${String(d + i).padStart(2, "0")}`, jours: [20.6, 30.8, 28.2, 30, 31, 26.4, 22][i % 7], alertes: 6 })) };
}
export function sceneAgir(b, noter) {
  const ok = (texte = null) => ({ statut: 200, json: { ...sceneLire(), ok: true, texte } }), e = ECH.find((x) => x.id === b.id);
  switch (b.action) {
    case "caresse": { const k = Math.min(b.n || 1, 4 - C.c); C.c += k; C.a = Math.min(100, C.a + k); C.max = Math.max(C.max, C.a); return ok(); }
    case "gamelle": if (!faim()) return err(409, "plus_faim", "Il n'a plus faim pour l'instant."); C.g++; C.gt = Date.now() / 1000; C.a = Math.min(100, C.a + 3); C.max = Math.max(C.max, C.a); return ok("Gamelle remplie.");
    case "chat": if (b.accessoire !== undefined) C.acc = b.accessoire; if (b.panier !== undefined) C.panier = b.panier; return ok();
    case "regler": { const { action, ...r } = b; Object.assign(R, r); noter("Scène et fun : réglages"); return ok("Réglage enregistré."); }
    case "record": { const cle = b.jeu === "2048" ? "m" : b.jeu === "paires" ? b.paires : b.niveau, a = REC[b.jeu]?.[cle], mieux = !a || (b.jeu === "2048" ? b.score > a.score : b.jeu === "paires" ? b.coups < a.coups : b.serie > a.serie);
      if (mieux) (REC[b.jeu] ||= {})[cle] = { ...b, t: T0 }; return ok(mieux ? "Nouveau record !" : null); }
    case "records_effacer": REC = {}; return ok("Records effacés.");
    case "echeance": if (e) Object.assign(e, { tache: b.tache, date: b.date || e.date }); else ECH.push({ id: `5c0000${(n++).toString(16)}`, tache: b.tache, date: b.date, faite: null, resultat: "" }); noter("Mission à échéance ajoutée"); return ok("Mission enregistrée.");
    case "echeance_faite": if (e) e.faite = b.faite ? Math.floor(Date.now() / 1000) : null; return ok(b.faite ? "Mission faite." : "Mission rouverte.");
    case "echeance_supprimer": ECH = ECH.filter((x) => x !== e); return ok("Mission supprimée.");
    default: return err(400, "action", "Action inconnue.");
  }
}

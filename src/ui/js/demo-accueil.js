// Démonstration 1.0.75 : l'accueil dans ses cas extrêmes, pour l'essai 1.0.75-accueil.cjs et les captures. Noms et textes inventés.
//   ?accueil=vide     une tour qui vient de naître : un seul Pi, rien de réglé (à combiner avec quotidien_vide, rappels_vide, scene, routines, tableau)
//   ?accueil=dense    tout à la fois : noms très longs, trois minuteurs, huit minuteurs favoris, dix post-it, un Pi hors ligne, alertes
//   ?accueil=rappels  aucune alerte : la clé qui expire dans 9 jours, une sonde dont l'alerte est éteinte, des mises à jour
//   ?accueil=alerte   plusieurs avertissements ;  ?accueil=crit   une alerte critique ;  ?accueil=hostile   du balisage dans chaque texte
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const CAS = Q.get("accueil"), T0 = Math.floor(Date.now() / 1000), H = 3600;
const LONG = "Anticonstitutionnellement-vôtre de la grande maison du bout du chemin";
const BALISE = '<img src=x onerror="window.__xss=1"><b>x</b>';
const id = (n) => (0xac750000 + n).toString(16);
const hm = (t) => new Date(t * 1000).toTimeString().slice(0, 5);
const rdv = (dans, titre, lieu) => ({ debut: T0 + dans, heure: hm(T0 + dans), titre, lieu, journee_entiere: false });

function vide(e) {
  return { ...e, noeuds: e.noeuds.slice(0, 1).map((n) => ({ ...n, disques: n.disques.slice(0, 1), apps: [] })), tour: { ...e.tour, etat: "ok", alertes: [] }, agenda: { actif: false, prochain: null, aujourdhui: [], jours_suivants_n: 0 }, rappels: { rappels: [] },
    horloge: { ...e.horloge, minuteurs: [], reveils: [], sonnerie: null }, mode: { ...e.mode, actif: "normal", fin: null, change: [] }, minecraft: null, maj_apps: [], maj_ydz: { ...e.maj_ydz, disponibles: [], en_cours: false }, sauvegarde: { ...e.sauvegarde, derniere: null, retard: null },
    reseau_maison: { ...e.reseau_maison, inconnus_presents: 0, tailscale: 0 }, acces: { ...e.acces, cle: null }, affichage: { ...e.affichage, meteo: null, pc: null }, donnees: { ...e.donnees, forfait: { go: null, jour: 1 }, periode: { ...e.donnees.periode, pourcent: null } } };
}
function chargee(e, nom, long) {
  const noeuds = e.noeuds.map((n, i) => ({ ...n, nom_affiche: i ? long.slice(0, 40) : "La tour du salon et du garage", role_nom: long.slice(0, 30), ...(i === 2 ? { en_ligne: false, vu_il_y_a: 5400 } : {}) }));
  return { ...e, noeuds, labo: { ...e.labo, noms: Object.fromEntries(noeuds.map((n) => [n.nom, n.nom_affiche])) },
    tour: { ...e.tour, etat: "warn", alertes: [{ noeud: "forge", niveau: "warn", texte: `Disque système plein à 91 % (${nom})` }, { noeud: noeuds[2]?.nom || "pulse", niveau: "warn", texte: `${noeuds[2]?.nom_affiche || "Un Pi"} ne répond plus` }] },
    horloge: { ...e.horloge, minuteurs: [[7, 754, 900], [8, 3725, 5400], [9, 9000, 10800]].map(([k, r, d]) => ({ id: id(k), nom: k === 7 ? long.slice(0, 60) : `Minuteur ${k}`, fin: T0 + r, duree_s: d })), reveils: [{ id: id(6), heure: "06:45", jours: ["lun"], nom: long.slice(0, 60), actif: true, prochain: T0 + 9 * H, aube: 0 }] },
    agenda: { actif: true, prochain: null, jours_suivants_n: 3, aujourdhui: [rdv(-1200, long, long), rdv(1500, `Rendez-vous ${nom}`, null), ...[2, 3, 4, 5].map((k) => rdv(k * H, `Rendez-vous numéro ${k}`, "Salle des fêtes"))] },
    rappels: { rappels: [1, 2, 3].map((k) => ({ id: id(20 + k), texte: `${long} ${k}`, fait: false })) },
    tableau: { ...e.tableau, notes: Array.from({ length: 10 }, (_, k) => ({ id: id(30 + k), texte: k % 2 ? `${long}, et ne pas oublier de refermer derrière soi en partant le soir. ${nom}`.slice(0, 140) : "Racheter du café", couleur: ["jaune", "rose", "vert", "bleu", "orange"][k % 5] })),
      comptes: Array.from({ length: 10 }, (_, k) => ({ id: id(50 + k), nom: k ? `Événement ${k}` : long.slice(0, 40), date: "2027-06-01", jour: "2027-06-01", jours: 9 + 40 * k, icone: "autre", annuel: false })),
      favoris: Array.from({ length: 8 }, (_, k) => ({ id: id(70 + k), nom: k ? ["Thé", "Lessive", "Pause", "Four à pain", "Sieste", "Étude", "Gâteau"][k - 1] : long.slice(0, 30), duree_s: 300 * (k + 1), icone: "autre" })) },
    minecraft: { ...(e.minecraft || {}), en_ligne: true, joueurs: 9, max: 20, noeud: "forge", noms: ["Alex_mine", "Pixel_31", "Renard_des_bois", "Cactus_volant", nom.slice(0, 20)] },
    affichage: { ...e.affichage, pc: { ...(e.affichage.pc || {}), nom: long.slice(0, 40), en_ligne: true, depuis: T0 - 8000 } },
    a_voir: { sondes: 1, sonde: nom.slice(0, 40), pis: ["vault"], alertes: ["sonde", "wifi_noeud"] }, reseau_maison: { ...e.reseau_maison, inconnus_presents: 3 } };
}
/** L'état de la démonstration, habillé selon ?accueil= ; inchangé sans lui. */
export function habiller(e) {
  if (e.invites?.restreint) return e;
  if (CAS === "vide") return vide(e);
  if (CAS === "dense") return chargee(e, LONG, LONG);
  if (CAS === "hostile") return chargee(e, BALISE, `${BALISE} ${LONG}`);
  if (CAS === "alerte") return { ...e, tour: { ...e.tour, etat: "warn", alertes: [{ noeud: "forge", niveau: "warn", texte: "Disque système plein à 91 %" }] }, a_voir: { sondes: 2, sonde: "Blog du club", pis: [] } };
  if (CAS === "rappels") return { ...e, tour: { ...e.tour, etat: "ok", alertes: [] }, reseau_maison: { ...e.reseau_maison, inconnus_presents: 0 }, a_voir: { sondes: 1, sonde: "Blog du club", pis: [], alertes: [] } };
  if (CAS === "crit") return { ...e, tour: { ...e.tour, etat: "crit", alertes: [{ noeud: "forge", niveau: "crit", texte: "Pi One surchauffe : 86 °C" }, { noeud: "forge", niveau: "warn", texte: "Disque système plein à 94 %" }] } };
  return e;
}

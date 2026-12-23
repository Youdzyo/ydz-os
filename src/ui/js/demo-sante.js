// Démonstration 1.0.66 (« Santé ») : mêmes formes de JSON que ydz/sante.py, agenda_tour.py et journal_service.py. Rien ne
// sort de la page.
//   ?sante=souci : une app qui redémarre en boucle (problème) et des manques de courant (à surveiller)
const maintenant = () => Math.floor(Date.now() / 1000);
const DEBUT = maintenant();
const J = 86400;
const Q = typeof location !== "undefined" ? new URLSearchParams(location.search) : new URLSearchParams();
const souci = () => Q.get("sante") === "souci";
const err = (statut, code, erreur, plus = {}) => ({ statut, json: { erreur, code, ...plus } });
const lu = (json) => ({ statut: 200, json });

const PI = {
  forge: { modele: "Raspberry Pi 5 Model B Rev 1.1", memoire: 17179869184, revision: "d04171", serie: "••••3f7a", disque: ["sda", "usb", "Disque USB", "Système", "Samsung T7", 500107862016, 4, 38] },
  vault: { modele: "Raspberry Pi 5 Model B Rev 1.0", memoire: 8589934592, revision: "d04170", serie: "••••91c2", disque: ["mmcblk0", "sd", "Carte SD", "Système", "SD64G", 63864569856, null, null] },
  pulse: { modele: "Raspberry Pi 5 Model B Rev 1.0", memoire: 4294967296, revision: "c04170", serie: "••••be04", disque: ["mmcblk0", "sd", "Carte SD", "Système", "SC32G", 31914983424, 30, null] },
};
const diags = {}, essais = {};

const alim = (n) => (souci() && n === "forge"
  ? { connu: true, sous_tension: false, deja_sous_tension: true, chaleur: false, deja_chaleur: false, episodes: 2, dernier: DEBUT - 5400, boot: "demo", tension: 4.93 }
  : { connu: true, sous_tension: false, deja_sous_tension: false, chaleur: false, deja_chaleur: false, episodes: 0, dernier: null, boot: "demo", tension: 5.11 });

function resultats(n) {
  const hub = n === "forge", s = souci() && hub;
  const r = [
    ["processeur", "Processeur", "ok", "Le processeur est occupé à 34 %."], ["temperature", "Température", "ok", "Le Pi est à 52 °C."],
    s ? ["alimentation", "Alimentation", "surveiller", "Le Pi a manqué de courant depuis son démarrage (2 épisodes vus).", "Vérifie l'alimentation 5 V 5 A et son câble : court, assez gros, bien serré aux deux bouts. Débranche les disques USB gourmands pour essayer."]
      : ["alimentation", "Alimentation", "ok", "Le courant est suffisant (5,11 V à l'entrée)."],
    ["memoire", "Mémoire", "ok", "La mémoire est utilisée à 38 %."], ["disque", "Place sur les disques", "ok", "Il reste 171 Go sur le disque du système (rempli à 27 %)."],
    ["stockage", "Santé des disques", "ok", "Les disques vont bien (usure la plus forte : 4 % estimés)."], ["heure", "Heure", "ok", "L'heure est synchronisée avec Internet."],
    ["passerelle", "Routeur", "ok", "Le routeur répond."], ["dns", "Noms de sites (DNS)", "ok", "Les noms de sites sont bien trouvés."], ["internet", "Internet", "ok", "Internet répond."],
    ["docker", "Docker", "ok", "Docker répond : 6 conteneurs en marche sur 7."],
    s ? ["apps", "Apps", "probleme", "Redémarre en boucle : FreshRSS.", "Une app qui redémarre en boucle occupe beaucoup le processeur. Arrête-la (page Apps), puis regarde son journal."] : ["apps", "Apps", "ok", "7 apps installées, tout tourne."],
    ["services", "Services", "ok", "Les services de la tour tournent."],
    ...(hub ? [["acces", "Accès à distance", "ok", "L'accès à distance est connecté."], ["sauvegarde", "Sauvegarde", "ok", "La dernière sauvegarde a réussi."], ["maj_ydz", "Mises à jour de YDZ OS", "ok", "YDZ OS est à jour."]] : []),
    ["paquets", "Mises à jour du système", "info", "12 mises à jour du système en attente (rien d'urgent)."],
    ["demarrage", "Dernier démarrage", "ok", "Allumé depuis 4 j 2 h. Arrêt normal avant ce démarrage."],
    ["integrite", "Fichiers de YDZ OS", "ok", "Les 540 fichiers de YDZ OS sont intacts."], ["materiel", "Matériel et réglages", "ok", "Écran, ventilateur, badge et réglages de démarrage : rien à signaler."],
  ];
  return r.map(([id, nom, etat, phrase, conseil = null]) => ({ id, nom, etat, phrase, conseil, faits: {} }));
}
function diagnostic(n) {
  const d = diags[n];
  if (!d) return { noeud: n, en_cours: false, etape: null, faits: 0, sur: 20, debut: null, fin: null, bilan: {}, resultats: [], attente_s: 0 };
  const tous = resultats(n), faits = Math.min(tous.length, Math.floor((Date.now() - d) / 220)), fini = faits >= tous.length;
  return { noeud: n, en_cours: !fini, etape: fini ? null : tous[faits].nom, faits, sur: tous.length, debut: Math.floor(d / 1000), fin: fini ? Math.floor(d / 1000) + 5 : null,
    bilan: { total: faits }, resultats: tous.slice(0, faits), attente_s: Math.max(0, 60 - Math.floor((Date.now() - d) / 1000)) };
}

function etat(n) {
  const p = PI[n], [id, genre, genre_nom, nom, modele, taille, usure_pct, temp] = p.disque;
  const e = essais[n];
  return { noeud: n, heure: maintenant(), alimentation: alim(n), demarrage: { cause: "propre", texte: "Arrêt normal avant ce démarrage." },
    materiel: { modele: p.modele, memoire: p.memoire, revision: p.revision, serie: p.serie, firmware_version: "a5f3c1d2", firmware_date: DEBUT - 150 * J, systeme: "Debian GNU/Linux 13 (trixie)",
      debian: "13.2", image: "2026-10-02", noyau: "6.12.47+rpt-rpi-2712", alim_annoncee_ma: souci() && n === "forge" ? 3000 : 5000, allume_s: 4 * J + 7000, redemarrage_requis: false },
    stockage: { t: DEBUT - 1200, erreurs_lues: true, prochain: DEBUT + 2400, essai: e ? { t: e, ...(genre === "sd" ? { mo_s: 27.4, niveau: "ok", texte: "correct pour une carte SD" } : { mo_s: 182.6, niveau: "ok", texte: "correct pour un SSD USB" }) } : null,
      essai_attente_s: e ? Math.max(0, 3600 - (maintenant() - e)) : 0,
      disques: [{ id, genre, genre_nom, systeme: true, nom, modele, taille, usure_pct, usure_estimee: genre === "usb", usure_note: usure_pct === null ? "non disponible sur ce disque" : null, sain: true, secteurs: 0, temp, erreurs: 0, lecture_seule: false }] },
    paquets: { t: DEBUT - 6 * 3600, nb: 12, securite: 0, noms: ["bluez", "curl", "firefox-esr", "libcurl4t64", "libssh2-1t64", "linux-image-rpi-2712", "nano", "openssh-client", "raspi-config", "rpi-eeprom", "tzdata", "vim-common"],
      listes: DEBUT - 5 * J, commande: "sudo apt update && sudo apt full-upgrade", prochain: DEBUT + 18 * 3600 },
    integrite: { etat: "ok", nb: 0, unites: 0, sig: null, t: DEBUT - 9 * 3600 }, diagnostic: {} };
}

function agenda() {
  const a = (jours, h, m = 0) => { const d = new Date(); d.setDate(d.getDate() + jours); d.setHours(h, m, 0, 0); return Math.floor(d / 1000); };
  const now = maintenant(), prochain = (h, m = 0) => (a(0, h, m) > now ? a(0, h, m) : a(1, h, m));
  const matin = a(0, 8) > now, debut = matin ? now : Math.max(now, a(0, 22)), fin = matin ? a(0, 8) : a(1, 8);
  const lundi = (() => { for (let k = 0; k < 8; k++) { const t = a(k, 8); if (new Date(t * 1000).getDay() === 1 && t > now) return t; } return a(7, 8); })();
  const premier = (() => { const d = new Date(); d.setMonth(d.getMonth() + 1, 1); d.setHours(9, 0, 0, 0); return Math.floor(d / 1000); })();
  const l = [["sauvegarde", "Sauvegarde vers le PC", "si le PC répond à cette heure-là", "reglages/sauvegarde", prochain(3)], ["debit", "Test de débit complet", "chaque nuit", "reseau", prochain(3, 30)],
    ["installation", "Installation de YDZ OS 1.0.67", "la tour ne répond pas pendant une à deux minutes", "reglages/mises-a-jour", prochain(4)], ["recherche", "Recherche de nouvelles versions des apps", "entre 5 h et 6 h", "apps", prochain(5)],
    ["reveil", "Réveil « Lycée »", "avec lever de soleil", null, prochain(6, 45)], ["rappel", "Sortir les poubelles", "", null, prochain(19, 30)], ["stockage", "Contrôle de la santé du stockage", "toutes les heures", "sante", now + 2400],
    ["integrite", "Vérification des fichiers de YDZ OS", "une fois par jour", "sante", now + 15 * 3600], ["mission", "Mission des agents", "programmée", "agents", prochain(18)],
    ["rapport", "Rapport de la semaine", "", "rapport/semaine", lundi], ["rapport", "Rapport du mois", "", "rapport", premier]]
    .map(([genre, nom, detail, page, quand]) => ({ genre, nom, detail, page, quand, nuit: quand >= debut && quand < fin })).sort((x, y) => x.quand - y.quand);
  return { heure: now, nuit: { debut, fin }, taches: l, sans_heure: [{ genre: "verification", nom: "Vérification de la dernière sauvegarde", detail: "dès que le PC sera allumé", page: "reglages/sauvegarde" }], illisibles: [] };
}

function journal(service, gravite) {
  const now = maintenant();
  const L = {
    ydzd: [[-7300, "info", "Started ydzd.service - YDZ OS : agent du nœud (ydzd)."], [-7298, "info", "ydzd 1.0.66 : nœud forge, rôle forge (hub)"], [-5400, "attention", "ydzd : sauvegarde : le PC ne répond pas encore, nouvel essai dans 10 min"],
      [-4000, "erreur", "ydzd : santé : TimeoutError('smartctl')"], [-600, "info", "ydzd : Tailscale : jeton •••• renouvelé pour [adresse publique]"]],
    ecran: [[-7290, "info", "Started ydz-kiosk.service - YDZ OS : écran de la tour."], [-7280, "attention", "chromium[1290]: Fontconfig warning: ignoring unknown element"]],
    terminal: [[-7290, "info", "Started ydz-terminal.service - YDZ OS : terminal web."], [-7290, "info", "N: ttyd 1.7.7 (libwebsockets 4.3.3)"]],
    maj: [[-90000, "info", "chaîne de mises à jour (nuit) : 1.0.66"], [-89950, "info", "paquet « YDZ OS 1.0.66 » : 41 fichier(s) remplacé(s), 9 nouveau(x)"]],
  }[service] || [];
  const garde = { tout: () => true, attention: (n) => n !== "info", erreurs: (n) => n === "erreur" }[gravite] || (() => true);
  return { service, gravite, lignes: L.filter((x) => garde(x[1])).map(([d, niveau, texte]) => ({ t: now + d, niveau, texte })), coupe: false, note: null, lu: now, services: [], gravites: [],
    demarrages: [{ debut: DEBUT - 4 * J - 7000, fin: now, actuel: true }, { debut: DEBUT - 19 * J, fin: DEBUT - 4 * J - 7060, actuel: false }] };
}

function fichier(n, json) {
  const d = diagnostic(n);
  if (!d.fin) return err(409, "aucun", "Lance d'abord « Tout vérifier », puis télécharge le fichier.");
  const mots = { ok: "OK", surveiller: "À SURVEILLER", probleme: "PROBLÈME", info: "info", non_verifie: "non vérifié" };
  const texte = json ? JSON.stringify({ format: 1, demonstration: true, controles: d.resultats.map(({ id, etat: e }) => ({ id, etat: e })) }, null, 1)
    : ["DIAGNOSTIC YDZ OS (démonstration)", "", "Ce fichier ne contient ni code, ni mot de passe, ni jeton, ni adresse, ni nom d'appareil.", "", "CONTRÔLES", ...d.resultats.map((r) => `[${mots[r.etat]}] ${r.nom}`)].join("\n");
  return lu({ texte, nom: `diagnostic-ydz-20261223-1200.${json ? "json" : "txt"}` });
}

/** Toutes les routes /api/sante… de la démonstration. `tache(type, titre, noeud, ms, fin)` : une tâche longue simulée. */
export function santeDemo(G, voie, q, corps, horsLigne, tache) {
  const n = (G ? q.get("noeud") : corps?.noeud) || "forge";
  if (!Object.hasOwn(PI, n)) return err(404, "noeud", "Nœud inconnu.");
  if (horsLigne[n]) return err(503, "hors_ligne", "Ce Pi est hors ligne.");
  const r = voie.slice("/api/sante".length);
  if (G && r === "") return lu(etat(n));
  if (G && r === "/agenda") return lu(agenda());
  if (G && r === "/journal") return lu(journal(q.get("service") || "ydzd", q.get("gravite") || "tout"));
  if (G && r === "/diagnostic") return lu(diagnostic(n));
  if (G && r === "/fichier") return fichier(n, q.get("format") === "json");
  if (G && r === "/integrite") return lu({ noeud: n, etat: "ok", nb: 0, unites: 0, sig: null, t: DEBUT, version: "1.0.66", fichiers: 540, modifies: [], ajoutes: [], disparus: [] });
  if (!G && r === "/diagnostic") {
    const d = diagnostic(n);
    if (d.en_cours) return err(409, "occupe", "Un diagnostic est déjà en cours.");
    if (d.attente_s) return err(429, "trop_vite", `Un diagnostic par minute au plus : réessaie dans ${d.attente_s} s.`);
    diags[n] = Date.now();
    return lu({ ok: true, ...diagnostic(n) });
  }
  if (!G && r === "/essai-ecriture") return lu({ ok: true, tache: tache("essai_ecriture", "Essai de vitesse d'écriture", n, 2500, () => { essais[n] = maintenant(); return "Essai fini."; }) });
  if (!G && r === "/paquets") return lu({ ok: true, tache: tache("paquets", "Compte des mises à jour du système", n, 2500, () => "12 mises à jour du système en attente.") });
  if (!G && r === "/integrite/accepter") return lu({ ok: true, noeud: n, etat: "reference", nb: 0, unites: 0, sig: null });
  return err(404, "inconnu", "Route inconnue.");
}

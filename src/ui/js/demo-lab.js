// Démonstration 1.0.73 : la page « Labo ». Mêmes formes de JSON que ydz/lab.py, sondes.py, bilan.py, connexions.py, bons.py, codes_invites.py et
// transfert.py ; rien ne sort de la page. Noms, adresses et horaires inventés.
//   ?labo=vide : une tour qui n'a rien réglé
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const VIDE = Q.get("labo") === "vide", T0 = Math.floor(Date.now() / 1000), H = 3600, J = 86400;
const err = (statut, code, erreur, plus = {}) => ({ statut, json: { erreur, code, ...plus } });
const lu = (json) => ({ statut: 200, json });
let n = 0x7a000001;
const id = () => (n++).toString(16);
const types = { wifi_noeud: false, sonde: false };

// ------------------------------------------------------------------------------------------------ les Pi (d'après l'état de la démonstration)
const RANG = { crit: 0, hors_ligne: 1, warn: 2, ok: 4 };
function lesPi(e) {
  const l = e.noeuds.filter((x) => x.connu !== false).map((x, i) => {
    const ligne = x.en_ligne !== false, hub = x.nom === e.hub, retard = !VIDE && i === 2;
    const alertes = ligne ? [...(x.alertes || [])] : ["Ne répond plus."];
    if (!VIDE && i === 1 && ligne) alertes.push("Disque « donnees » rempli à 87 %");
    return { nom: x.nom, affiche: e.labo?.noms?.[x.nom] || x.nom, hub, etat: !ligne ? "hors_ligne" : alertes.length ? "warn" : "ok", en_ligne: ligne, vu_s: ligne ? 0 : 5400, temp: ligne ? x.temp : null, cpu: ligne ? x.cpu : null, ram: ligne ? x.ram?.pct ?? 40 : null,
      ram_total: x.ram?.total, disque: ligne ? (i === 1 ? 87 : x.disk ?? 34) : null, version: retard ? "1.0.71" : e.version, retard, lien: ligne ? (i === 2 ? "wifi" : "cable") : null, uptime: ligne ? x.uptime ?? 93784 : null,
      apps: (x.apps || []).length, apps_actives: ligne ? (x.apps || []).filter((a) => a.etat === "actif").length : null, alertes, pertes: i === 2 && !VIDE ? 2 : 0 };
  });
  l.sort((a, b) => RANG[a.etat] + (a.etat === "ok" && !a.retard ? 1 : 0) - RANG[b.etat] - (b.etat === "ok" && !b.retard ? 1 : 0) || (b.temp || 0) - (a.temp || 0));
  return { pis: l, version: e.version, alerte_wifi: types.wifi_noeud };
}

// ------------------------------------------------------------------------------------------------ la maison
const ICONES = ["house", "tv", "chef-hat", "moon", "droplets", "laptop", "gamepad-2", "washing-machine", "wrench", "leaf", "door-open", "book-open"];
const APPAREILS = { "pi:forge": ["Pi One", "pi", "la"], "pi:vault": ["Pi Two", "pi", "la"], "pi:pulse": ["Pi Three", "pi", "la"], "pc:pc": ["PC du bureau", "pc", "absent"], "mac:02:00:00:00:00:11": ["Téléphone d'Alex", "appareil", "la"],
  "mac:02:00:00:00:00:12": ["Tablette du salon", "appareil", "la"], "mac:02:00:00:00:00:13": ["Télé", "appareil", "absent"], "mac:02:00:00:00:00:14": ["Imprimante", "appareil", "la"], "mac:02:00:00:00:00:15": ["Enceinte cuisine", "appareil", "la"] };
let PIECES = VIDE ? [] : [{ id: id(), nom: "Salon", icone: "tv", refs: ["pi:forge", "mac:02:00:00:00:00:12", "mac:02:00:00:00:00:13"] }, { id: id(), nom: "Bureau", icone: "laptop", refs: ["pc:pc", "pi:vault", "mac:02:00:00:00:00:14"] },
  { id: id(), nom: "Cuisine", icone: "chef-hat", refs: ["mac:02:00:00:00:00:15"] }, { id: id(), nom: "Chambre", icone: "moon", refs: [] }];
const app = (r) => ({ ref: r, nom: APPAREILS[r][0], genre: APPAREILS[r][1], etat: APPAREILS[r][2] });
const pieces = () => ({ pieces: PIECES.map((p) => ({ id: p.id, nom: p.nom, icone: p.icone, appareils: p.refs.map(app) })), a_ranger: Object.keys(APPAREILS).filter((r) => !PIECES.some((p) => p.refs.includes(r))).map(app), icones: ICONES,
  bornes: { pieces: 12, par_piece: 20, nom: 24 }, maj: Math.floor(Date.now() / 1000) - 130 });
function piecesAgir(c) {
  const p = PIECES.find((x) => x.id === c.id);
  if (c.action === "piece") {
    const nom = String(c.nom || "").trim().slice(0, 24);
    if (!nom) return err(400, "nom", "Écris un texte.");
    if (PIECES.some((x) => x !== p && x.nom.toLowerCase() === nom.toLowerCase())) return err(409, "nom_pris", "Une pièce porte déjà ce nom.");
    if (p) Object.assign(p, { nom, icone: c.icone || p.icone }); else PIECES.push({ id: id(), nom, icone: c.icone || "house", refs: [] });
  } else if (c.action === "piece_supprimer") PIECES = PIECES.filter((x) => x !== p);
  else if (c.action === "ordre") PIECES.sort((a, b) => c.ids.indexOf(a.id) - c.ids.indexOf(b.id));
  else { PIECES.forEach((x) => { x.refs = x.refs.filter((r) => r !== c.ref); }); PIECES.find((x) => x.id === c.piece)?.refs.push(c.ref); }
  return lu({ ...pieces(), ok: true });
}

// ------------------------------------------------------------------------------------------------ les sondes
const jour = (pannes = {}, ms = 12) => Array.from({ length: 24 }, (_, h) => { const f = pannes[h] || 0; return [12 - f, 12, f === 12 ? null : ms]; });
let CIBLES = VIDE ? [] : [
  { id: id(), nom: "Ma box", type: "tcp", adresse: "192.168.1.1", port: 80, intervalle_min: 5, actif: true, etat: "ok", ms: 4, heures: jour({}, 4), b: [100, 99.98, 99.96, 4], internet: false },
  { id: id(), nom: "Mon site", type: "http", adresse: "https://exemple.fr/", port: null, intervalle_min: 15, actif: true, etat: "ok", code: 200, ms: 182, heures: jour({ 6: 3, 7: 1 }, 182), b: [98.6, 99.71, 99.83, 182], internet: true },
  { id: id(), nom: "NAS", type: "tcp", adresse: "nas.local", port: 445, intervalle_min: 10, actif: true, etat: "ko", ms: null, raison: "ne répond pas", heures: jour({ 22: 6, 23: 12 }, 9), b: [93.8, 98.9, 99.4, 9], internet: false }];
const cible = ({ b, ...c }) => ({ code: null, ms: null, raison: null, t: T0 - 90, ...c, intervalle_reel_min: c.intervalle_min, cout_jour: c.internet ? Math.floor(1440 / c.intervalle_min) * 7500 : 0,
  bilans: b ? { j1: { n: 288, pct: b[0], ms: b[3] }, j7: { n: 2016, pct: b[1], ms: b[3] }, j30: { n: 8640, pct: b[2], ms: b[3] } } : { j1: { n: 0, pct: null, ms: null }, j7: { pct: null }, j30: { pct: null } }, heures: c.heures || Array(24).fill(null) });
const sondes = () => { const l = CIBLES.map(cible); return { cibles: l, alerte: types.sonde, cout_jour: l.reduce((s, c) => s + (c.actif ? c.cout_jour : 0), 0), economie: false, intervalles: [5, 10, 15, 30, 60], bornes: { cibles: 12, nom: 30, ports: [1, 49151] } }; };
function sondesAgir(c) {
  if (c.action === "supprimer") { CIBLES = CIBLES.filter((x) => x.id !== c.id); return lu({ ...sondes(), ok: true }); }
  if (!String(c.nom || "").trim()) return err(400, "nom", "Écris un texte.");
  if (c.type === "http" && !/^https?:\/\/[a-z0-9.-]+(:\d{1,5})?(\/[^\s?#]*)?$/i.test(c.adresse || "")) return err(400, "adresse", "Une adresse web qui commence par http:// ou https://, sans mot de passe ni « ? ».");
  if (c.type === "tcp" && !(c.port >= 1 && c.port <= 49151)) return err(400, "port", "Un port de 1 à 49151.");
  const p = CIBLES.find((x) => x.id === c.id), neuf = { nom: String(c.nom).trim(), type: c.type, adresse: c.adresse, port: c.port ?? null, intervalle_min: c.intervalle_min, actif: c.actif !== false, internet: !/^(https?:\/\/)?(192\.168\.|10\.|[^/]*\.local)/.test(c.adresse) };
  if (p) Object.assign(p, neuf, { etat: neuf.actif ? (p.adresse === neuf.adresse ? p.etat : "attente") : "arretee" }); else CIBLES.push({ id: id(), ...neuf, etat: "attente" });
  return lu({ ...sondes(), ok: true });
}

// ------------------------------------------------------------------------------------------------ bilan, confirmations
const pt = (i, nom, etat, poids, texte, conseil = null, lien = null, details = []) => ({ id: i, nom, etat, poids, texte, conseil, lien, details });
const bilan = () => ({ note: VIDE ? 41 : 82, non_verifies: 1, sur: 14, t: Math.floor(Date.now() / 1000), points: [
  pt("pin", "Code PIN", "ok", 4, "Un code protège les actions depuis le réseau et les réglages importants."), pt("pin_long", "Longueur du code", "ok", 2, "Ton code a au moins 6 chiffres."),
  pt("verrou", "Verrouillage automatique", "ok", 2, "Un appareil se reverrouille après 15 minutes sans rien faire."),
  pt("ecran", "Écran de la tour", "info", 0, "L'écran de la tour agit sans code : musique, minuteurs, modes, démarrer ou arrêter une app, éteindre la tour. En deux gestes, il peut aussi effacer la mémoire des agents et libérer de la place. Installer une app et régler la sécurité y demandent le code.", "Quand il y a du monde, allume le mode Invités.", "ecran"),
  pt("https", "Accès à distance", "ok", 1, "De loin, la tour s'ouvre par Tailscale, en HTTPS."), pt("cle", "Clé Tailscale", "ok", 1, "La clé de la tour est bonne encore 112 jours."),
  pt("ports", "Ports ouverts", "revoir", 3, "6 ports ouverts sur le réseau de la maison, dont 1 que YDZ ne reconnaît pas.", "Si un programme de la liste ne te dit rien, cherche qui l'a installé avant de le garder.", null, ["Port 9000 : python3", "Port 22 : Connexion SSH, ouvert à toute la maison : le mot de passe du système suffit pour entrer", "Port 7681 : Terminal, ouvert à toute la maison : le mot de passe du système suffit pour entrer"]),
  pt("box", "Ce que ta box laisse entrer", "info", 0, "La tour ne sait pas ce que ta box laisse entrer : ce point n'est pas noté. Les ports 80 (interface) et 7681 (terminal) ne doivent jamais être ouverts à Internet.", "Dans les réglages de ta box, vérifie qu'aucune redirection de port ne mène à la tour. Pour y accéder de loin, passe par Tailscale.", "reglages/acces"),
  pt("apps", "Apps aux accès forts", "revoir", 2, "1 app peut prendre la main sur la tour.", "Garde-les si tu leur fais confiance et qu'elles te servent. Sinon, désinstalle-les.", "apps", ["Portainer : Accès à la prise Docker : contrôle total de la tour"]),
  pt("maj", "YDZ OS à jour", "ok", 2, "YDZ OS est à jour."), pt("paquets", "Système à jour", "non_verifie", 2, "Les mises à jour du système n'ont pas encore été comptées.", "Page Santé, « Recompter ».", "sante"),
  pt("sauvegarde", "Sauvegarde", "ok", 3, "Dernière sauvegarde réussie : aujourd'hui."), pt("integrite", "Fichiers de YDZ OS", "ok", 2, "Les fichiers de YDZ OS sont ceux de l'installation."),
  pt("alertes", "Être prévenu", "ok", 1, "Ton téléphone est prévenu si quelqu'un essaie de deviner ton code."), pt("jetons", "Raccourcis Siri", "ok", 1, "2 raccourcis actifs.", null, null, ["iPhone d'Alex : état de la tour, changer de mode", "Montre : minuteur"]),
  pt("routines", "Routines sans code", "info", 0, "3 routines se lancent sans code.", "Retire la marque de celles qui n'en ont pas besoin.", "routines", ["Bonne nuit : l'écran et un raccourci Siri", "Soirée film : l'écran", "Réveil en douceur : l'écran"]),
  pt("invites", "Codes d'invité", "info", 0, CODES.length ? `${CODES.length} code d'invité en cours.` : "Aucun code d'invité en cours."), pt("visiteurs", "Espace visiteurs", "info", 0, "L'espace visiteurs est fermé."),
  pt("confirmation", "Double confirmation", "info", 0, "14 actions qui effacent un journal, un historique, une mémoire ou des données d'app demandent toujours deux gestes ; retirer un post-it ou un rappel, un seul. Éteindre, désinstaller ou revenir en arrière : 4 n'en demandent qu'un.")],
ports: [[22, "partout", "systeme", "Connexion SSH"], [80, "partout", "ydz", "Interface de la tour"], [443, "tailscale", "ydz", "Accès à distance (Tailscale)"], [631, "tour", "systeme", "Impression (CUPS)"], [7681, "partout", "ydz", "Terminal"], [8787, "partout", "ydz", "Échanges entre les Pi"],
  [8790, "tour", "ydz", "Accès à distance (relais)"], [9000, "partout", "autre", "python3"], [25565, "partout", "app", "Minecraft"]].map(([port, portee, qui, nom]) => ({ port, portee, qui, nom, programme: null })) });
const ACTIONS = [["app_donnees", "Désinstaller une app et effacer ses données", 1], ["photos_tout", "Effacer toutes les photos du cadre", 1], ["memoire_agents", "Effacer la mémoire d'un agent, de l'équipe ou de tous", 1], ["agent_memoire", "Retirer un agent et tout ce dont il se souvient", 1], ["journal_routines", "Effacer le journal des routines", 1], ["presence", "Effacer l'historique de présence", 1],
  ["records", "Effacer les records des mini-jeux", 1], ["archives_mondes", "Garder moins d'archives de mondes (les plus vieilles sont effacées)", 1], ["liberer", "Libérer de la place : journaux et sauvegardes effacés", 1],
  ["sonde_historique", "Effacer l'historique d'une cible", 1], ["iphone_notifs", "Effacer les notifications reçues de l'iPhone", 1], ["journal_connexions", "Effacer le journal des connexions", 1], ["config_importer", "Importer une configuration", 1], ["config_annuler", "Annuler un import de configuration", 1], ["alimentation", "Éteindre ou redémarrer la tour ou un Pi", 0],
  ["app_retirer", "Désinstaller une app en gardant ses données", 0], ["pc_eteindre", "Éteindre un PC", 0], ["version_avant", "Revenir à la version précédente de YDZ OS", 0]];
const allumees = {};
const confirmations = () => ({ actions: ACTIONS.map(([i, nom, e]) => ({ id: i, nom, efface: Boolean(e), actif: Boolean(e) || allumees[i] === true, reglable: !e })), duree_s: 60 });
const TESTS = { app_donnees: (v, c) => /^\/api\/apps\/[a-z0-9-]+\/desinstaller$/.test(v) && c.supprimer_donnees === true, photos_tout: (v, c) => v === "/api/photos/supprimer" && c.tout === true, memoire_agents: (v, c) => v === "/api/agents" && c.action === "memoire_effacer" && c.quand === undefined, agent_memoire: (v, c) => v === "/api/agents" && c.action === "supprimer",
  archives_mondes: (v, c) => v === "/api/jeux" && c.action === "regler" && c.mondes?.garder < 5, liberer: (v, c) => v === "/api/stockage/liberer" && (c.postes || []).some((x) => ["journaux", "sauvegardes"].includes(x)),
  sonde_historique: (v, c) => v === "/api/sondes" && c.action === "supprimer", iphone_notifs: (v, c) => v === "/api/iphone" && c.effacer === true,
  journal_routines: (v, c) => v === "/api/routines" && c.action === "journal_effacer", presence: (v, c) => v === "/api/presence" && c.action === "effacer", records: (v, c) => v === "/api/scene" && c.action === "records_effacer", journal_connexions: (v, c) => v === "/api/connexions" && c.action === "effacer",
  config_importer: (v, c) => v === "/api/configuration" && c.action === "importer", config_annuler: (v, c) => v === "/api/configuration" && c.action === "annuler", alimentation: (v) => /^\/api\/(tour\/|noeuds\/[a-z0-9-]+\/)?(redemarrer|eteindre)$/.test(v),
  app_retirer: (v, c) => /^\/api\/apps\/[a-z0-9-]+\/desinstaller$/.test(v) && c.supprimer_donnees !== true, pc_eteindre: (v) => /^\/api\/wol\/[a-z0-9]+\/eteindre$/.test(v), version_avant: (v) => v === "/api/maj/annuler" };
/** Comme ydz/bons.py : 428 avec un bon à la première demande. `nomApp` : le nom à retaper. */
export function bonDemo(methode, voie, corps, bon, nomApp) {
  if (methode !== "POST" || bon) return null;
  const a = ACTIONS.find(([i, , e]) => (e || allumees[i]) && TESTS[i](voie, corps || {}));
  if (!a) return null;
  const m = a[0] === "app_donnees" ? /apps\/([a-z0-9-]+)\//.exec(voie) : null;
  return err(428, "confirmation", `Confirme : ${a[1]}.`, { bon: "demonstration-demonstration-1234", expire_s: 60, quoi: a[1], efface: Boolean(a[2]), nom: m ? nomApp(m[1]) : null });
}

// ------------------------------------------------------------------------------------------------ connexions, invités
const E = (dt, quoi, appareil, o, ip, plus = {}) => ({ t: T0 - dt, depuis: T0 - dt - (plus.n > 1 ? 2400 : 0), quoi, appareil, ou: o, ip, nom: null, n: 1, raison: null, ...plus });
let JOURNAL = VIDE ? [] : [E(240, "ouverture", "iPhone", "local", "192.168.1.31"), E(2 * H, "jeton_usage", "Raccourci Siri", "local", "192.168.1.31", { nom: "iPhone d'Alex", n: 6 }), E(3 * H, "fin", "Mac", "tailscale", "100.101.102.103", { raison: "inactivite" }),
  E(3.4 * H, "ouverture", "Mac", "tailscale", "100.101.102.103"), E(9 * H, "invite_ouverture", "Android", "local", "192.168.1.44", { nom: "Sam" }), E(9.1 * H, "invite_cree", "iPhone", "local", "192.168.1.31", { nom: "Sam" }), E(J + 2 * H, "echec", "Windows", "local", "192.168.1.35", { n: 3 }),
  E(J + 2.1 * H, "ouverture", "Windows", "local", "192.168.1.35"), E(2 * J, "jeton_cree", "iPhone", "local", "192.168.1.31", { nom: "Montre" })];
let SESSIONS = [{ id: "a1000001", debut: T0 - 240, vu_s: 3, infos: { appareil: "iPhone", ou: "local", ip: "192.168.1.31" }, invite: null, moi: true }, ...(VIDE ? [] : [{ id: "a1000002", debut: T0 - 40 * 60, vu_s: 300, infos: { appareil: "Windows", ou: "local", ip: "192.168.1.35" }, invite: null, moi: false },
  { id: "a1000003", debut: T0 - 9 * H, vu_s: 60, infos: { appareil: "Android", ou: "local", ip: "192.168.1.44" }, invite: "Sam", moi: false }])];
const DROITS = [["accueil", "Voir l'accueil réduit", "L'heure, la météo, et si la tour va bien. Aucun détail."], ["musique", "Piloter la musique", "Lecture, pause, morceau suivant, volume jusqu'à 70."], ["minuteur", "Lancer un minuteur", "Un à la fois. Il sonne sur l'écran de la tour, sans le rallumer la nuit."],
  ["message", "Afficher un message à l'écran", "Un par minute, deux en attente au plus, signé « Invité ». Il ne rallume pas l'écran."], ["jeu", "Voir comment rejoindre le jeu", "S'il est en marche, et l'adresse que tu donnes déjà à tes visiteurs."]].map(([i, nom, aide]) => ({ id: i, nom, aide }));
const S = { "1h": H, "3h": 3 * H, "6h": 6 * H, "1j": J, "3j": 3 * J, "7j": 7 * J };
let CODES = VIDE ? [] : [{ id: id(), nom: "Sam", droits: ["accueil", "musique", "message", "jeu"], cree: T0 - 9 * H, duree: "3j", fin: T0 - 9 * H + 3 * J, sessions: 1 }];
const codes = () => ({ codes: CODES, droits: DROITS, durees: Object.keys(S), max: 3, nom_max: 24 });
function codesAgir(c) {
  if (c.action === "revoquer") { const x = CODES.find((y) => y.id === c.id); CODES = CODES.filter((y) => y !== x); SESSIONS = SESSIONS.filter((y) => y.invite !== x?.nom); return lu({ ...codes(), ok: true }); }
  if (!String(c.nom || "").trim()) return err(400, "nom", "Écris un texte.");
  CODES.push({ id: id(), nom: String(c.nom).trim(), droits: c.droits, cree: T0, duree: c.duree, fin: Math.floor(Date.now() / 1000) + S[c.duree], sessions: 0 });
  return lu({ ...codes(), ok: true, code: "40718265" });
}

// ------------------------------------------------------------------------------------------------ configuration
const SECTIONS = [["tableau", "Post-it, comptes à rebours, minuteurs favoris"], ["rappels", "Rappels, anniversaires et dates"], ["reveils", "Réveils"], ["courses", "Liste de courses"], ["ecran", "Écran de la tour et cadre photo", "Ce que l'écran sans code voit des photos ne change pas."],
  ["habitudes", "Pomodoro, résumé du soir, météo, musique la nuit"], ["donnees", "Forfait 4G"], ["pcs", "PC à réveiller"], ["routines", "Routines et automatisations", "Aucune n'arrive « lançable sans code » ni « Permettre quand même » : remets les marques à la main."], ["pieces", "Pièces de la maison", "Seuls les appareils que cette tour connaît déjà y sont rangés."],
  ["playlists", "Playlists, matin et soir"], ["sondes", "Sondes de disponibilité", "Elles arrivent éteintes : allume celles que tu veux."], ["alertes", "Alertes cochées", "Seulement les cases : pas l'adresse où les alertes partent."],
  ["favoris", "Favoris épinglés", "Un favori vers une routine, un minuteur, une playlist ou une app que cette tour n'a pas est laissé de côté."], ["apparence", "Thème et teinte par défaut", "Le choix fait sur un appareil reste sur cet appareil."]].map(([i, nom, note = null]) => ({ id: i, nom, note }));
let annulable = null;
const config = () => ({ sections: SECTIONS, phrase_min: 12, annulable, non_emporte: ["Le code PIN et les codes d'invité", "Les raccourcis Siri (leurs jetons)", "Les clés des autres Pi et la clé qui éteint le PC", "Les mots de passe : Wi-Fi, Wi-Fi invités, partages, sauvegarde, API des agents",
  "Les adresses de tes notifications (ntfy, Discord) et de tes calendriers", "Le téléphone suivi et ses allées et venues", "Les appareils reconnus du réseau", "L'espace visiteurs et l'accès à distance", "Les photos, les journaux, les rapports, le chat et ses records", "Les apps et leurs données", "Le mode en cours et la musique qui joue"] });
function configAgir(c) {
  if (c.action === "exporter") return lu({ ok: true, nom: "configuration-ydz-2026-12-24.json", fichier: JSON.stringify({ ydz: "configuration", demonstration: true }) });
  if (c.action === "apercu") {
    const ch = { tableau: [["Ajouté : Post-it « Rendre le livre à Sam » : texte : Rendre le livre à Sam, couleur : jaune", "Ajouté : Compte à rebours « Vacances » : date : 2027-02-13, icône : autre", "Retiré : Minuteur favori « Lessive »"], []], routines: [["Changé : Routine « Bonne nuit » › actions : Changer de mode (mode : nuit) ; Musique (ordre : pause), au lieu de Musique (ordre : pause)", "Changé : Routine « Bonne nuit » › lançable par Siri : non, au lieu de oui", "Changé : Automatisation « Il fait nuit » › déclencheur : type : heure, heure : 22:00, jours : lun ; mar, au lieu de type : soleil, au : coucher, minutes de décalage : 0, jours : lun ; mar"], ["Partie du soir : Cette app n'est pas installée sur la tour.", "Retour maison : arrive éteinte. Ouvre-la et coche « Permettre quand même » si c'est voulu."]],
      ecran: [["Changé : Début de la nuit : 23:30, au lieu de 00:00", "Changé : Cadre photo : oui, au lieu de non"], []], sondes: [["Changé : Cible « NAS » › port : 446, au lieu de 445", "Changé : Cible « NAS » › allumé : non, au lieu de oui"], []] };
    return lu({ ok: true, apercu: "0123456789abcdef", t: T0 - 3 * J, expire_s: 600, sections: SECTIONS.map((s) => ({ ...s, nb: ch[s.id]?.[0].length || 0, changements: ch[s.id]?.[0] || [], refuses: ch[s.id]?.[1] || [], nb_refuses: ch[s.id]?.[1].length || 0 })) });
  }
  if (c.action === "importer") { annulable = { t: Math.floor(Date.now() / 1000), sections: c.sections }; return lu({ ok: true, importees: c.sections, refuses: {} }); }
  const r = annulable?.sections || []; annulable = null;
  return lu({ ok: true, remises: r });
}

/** Les routes de la page « Labo ». `etat` : l'état courant de la démonstration (fonction). null : pas une route d'ici. */
export function laboDemo73(methode, voie, corps, etat) {
  const G = methode === "GET", c = corps || {};
  switch (voie) {
    case "/api/labo": return lu(lesPi(etat()));
    case "/api/pieces": return G ? lu(pieces()) : piecesAgir(c);
    case "/api/sondes": return G ? lu(sondes()) : sondesAgir(c);
    case "/api/bilan": return lu(bilan());
    case "/api/confirmations": if (!G) allumees[c.id] = c.actif === true; return lu({ ...confirmations(), ok: true });
    case "/api/connexions":
      if (G) return lu({ sessions: SESSIONS, journal: JOURNAL, jours: 30, verrou: { inactivite_min: 15, fond_min: 5 } });
      if (c.action === "effacer") JOURNAL = [E(0, "efface", "iPhone", "local", "192.168.1.31")]; else SESSIONS = SESSIONS.filter((x) => x.id !== c.id);
      return lu({ ok: true });
    case "/api/codes-invites": return G ? lu(codes()) : codesAgir(c);
    case "/api/configuration": return G ? lu(config()) : configAgir(c);
    default: return null;
  }
}
export function typesLabDemo(t) { for (const k of Object.keys(types)) if (typeof t?.[k] === "boolean") types[k] = t[k]; }
/** La page d'état des visiteurs, dans /api/visiteur. */
const PAGE = { actif: !VIDE && Q.get("page") !== "0", tour: true, jeu: true, adresse: true, message: "Serveur ouvert ce week-end, venez !" };
export function pageDemo(corps, lien) {
  Object.assign(PAGE, corps || {});
  return { ...PAGE, lien: lien ? `${lien}/etat.html` : null, message_max: 160, apercu: PAGE.actif ? { maj: T0, ...(PAGE.tour ? { tout_va_bien: true } : {}), ...(PAGE.jeu ? { jeux: [{ nom: "Minecraft", en_ligne: true, ...(PAGE.adresse ? { adresse: "mc.exemple.fr" } : {}) }] } : {}), ...(PAGE.message ? { message: PAGE.message } : {}) } : null };
}

// Démonstration 1.0.70 : serveurs de jeu. Mêmes formes de JSON que ydz/jeux.py ; rien ne sort de la page.
//   ?jeu=veille : le serveur dort et attend une connexion ;  ?jeu=refus : une mise à jour a été refusée faute d'archive
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const T0 = Math.floor(Date.now() / 1000), JOURS = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"];
const err = (statut, code, erreur, plus = {}) => ({ statut, json: { erreur, code, ...plus } });
const h = (n) => Math.round(n * 3600);
const SERVEURS = { minecraft: ["java", 25565, "tcp"], "minecraft-bedrock": ["bedrock", 19132, "udp"], crafty: ["crafty", 25500, "tcp"], luanti: ["luanti", 30000, "udp"] };
const veille = Q.get("jeu") === "veille";
const R = { arret_vide: { actif: veille, minutes: 30 }, reveil: { actif: veille, liste_blanche: true }, redemarrage: { actif: false, heure: "05:00", jours: [...JOURS] },
  mondes: { actif: true, frequence: "jour", heure: "04:30", jour: "lun", garder: 5, avant_maj: true }, alertes: { lenteur: false, plantage: false } };
const LB = { active: true, noms: ["Justin", "Pixel_31", "Tibo"] };
const TEMPS = [["Tibo", 1.2, 11.4, 31, 124], ["Justin", 1.9, 9.6, 27.5, 210], ["Pixel_31", 0, 3.1, 8.2, 22], ["Le_Vrai_Creeper", 0, 0.75, 2.5, 6]].map(([nom, a, b, c, d], i) => ({ nom, aujourdhui: h(a), j7: h(b), mois: h(c), total: h(d), vu: T0 - [20, 20, 90000, 260000][i] }));
const aHeure = (jours, hm) => { const d = new Date(); d.setDate(d.getDate() + jours); d.setHours(Number(hm.slice(0, 2)), Number(hm.slice(3)), 0, 0); return Math.floor(d / 1000); };
let ARCHIVES = [[0, "04:30", "auto", 1.42e9], [-1, "18:12", "maj", 1.41e9], [-1, "04:30", "auto", 1.39e9], [-2, "04:30", "auto", 1.36e9]].map(([j, t, raison, octets]) => ({ nom: `monde-${j}`, t: aHeure(j, t), octets, raison })).filter((a) => a.t < T0);
let refus = Q.get("jeu") === "refus" ? { t: T0 - 7200, ok: false, texte: "Mise à jour refusée : le monde n'a pas pu être archivé avant. Pas assez de place : le monde fait 1,6 Go, il faut garder 2 Go libres, et il reste 1,1 Go. Rien n'a été fait." } : null;
let derniere = { t: ARCHIVES[0].t, ok: true, texte: "Monde archivé (1,4 Go)." };

/** `inst` : apps installées par nœud ; `mc` : bloc « minecraft » de l'état ; `app` : fiche du catalogue. */
function serveurs(inst, mc, app, horsLigne) {
  return Object.keys(inst).filter((n) => !horsLigne[n]).flatMap((n) => Object.entries(inst[n]).filter(([id]) => SERVEURS[id]).map(([id, i]) => {
    const [genre, port, proto] = SERVEURS[id], a = app(id), suite = genre === "java" ? "" : `:${port}`, ip = { forge: "192.168.1.20", vault: "192.168.1.21", pulse: "192.168.1.22" }[n];
    const adresses = [["maison", ip], ["nom", `${n}.local`], ...(n === "forge" ? [["tailscale", "100.101.102.103"]] : []), ...(id === "minecraft" ? [["internet", "mc.exemple.fr"]] : [])].map(([g, x]) => ({ genre: g, adresse: g === "internet" ? x : x + suite }));
    const m = id === "minecraft" && mc ? mc : {}, etat = veille && id === "minecraft" ? "arrete" : i.etat;
    return { id, nom: a.nom, icone: a.icone, genre, noeud: n, local: n === "forge", etat, port, proto, fermee: false, adresses, type: id === "minecraft" ? "NeoForge" : null,
      version: m.version ?? null, en_ligne: etat === "actif" ? m.en_ligne ?? null : id === "minecraft" ? false : null, joueurs: etat === "actif" ? m.joueurs ?? null : 0, max: m.max ?? null, noms: etat === "actif" ? m.noms || [] : [], motd: m.motd ?? null };
  }));
}
export function jeuxDemo(...a) {
  const l = serveurs(...a);
  return l.length ? { serveurs: l, veille, ecoute: veille, classement: TEMPS } : null;
}
export function jeuxLire(...a) {
  const prochain = (actif, hm) => (actif ? (aHeure(0, hm) > Date.now() / 1000 ? aHeure(0, hm) : aHeure(1, hm)) : null);
  return { serveurs: serveurs(...a), local: Boolean(a[0].forge?.minecraft), reglages: structuredClone(R), choix: { minutes: [10, 15, 30, 60, 120], garder: [3, 5, 7, 14], jours: JOURS, message: 120 },
    liste_blanche: { active: LB.active, noms: [...LB.noms] }, arret_auto: veille ? T0 - 5400 : null, ecoute: { active: veille, erreur: null }, redemarrage_prochain: prochain(R.redemarrage.actif, R.redemarrage.heure),
    mondes: { archives: ARCHIVES.slice(0, R.mondes.garder), dossier: "/var/lib/ydz/mondes/minecraft", derniere, en_cours: false, maj_refusee: refus, prochaine: prochain(R.mondes.actif, R.mondes.heure) },
    temps: TEMPS, heure: Math.floor(Date.now() / 1000) };
}
export function jeuxAgir(b, noter, ...a) {
  const ok = (texte) => ({ statut: 200, json: { ...jeuxLire(...a), ok: true, texte } });
  const j = b.joueur, bon = /^[A-Za-z0-9_]{3,16}$/.test(j || "");
  if (b.action === "regler") {
    for (const [k, v] of Object.entries(b)) if (k !== "action") { if (!R[k]) return err(400, "champ", "Réglage inconnu."); Object.assign(R[k], v); }
    noter("Serveurs de jeu : réglages");
    return ok("Réglage enregistré.");
  }
  if (b.action === "dire") { if (!String(b.texte || "").trim()) return err(400, "texte", "Écris le message à afficher dans le jeu."); noter("Message envoyé dans le jeu"); return ok("Message affiché dans le jeu."); }
  if (b.action === "joueurs") return ok("2 joueurs sur 10 : Justin, Tibo.");
  if (b.action === "sauver") return ok("Le serveur enregistre le monde.");
  if (b.action === "heure") return ok("Heure du jeu changée.");
  if (b.action === "meteo") return ok("Météo du jeu changée.");
  if (["expulser", "liste_ajouter", "liste_retirer"].includes(b.action) && !bon) return err(400, "joueur", "Pseudo Minecraft Java : 3 à 16 lettres, chiffres ou « _ ».");
  if (b.action === "expulser") return ok(`Joueur expulsé : ${j}.`);
  if (b.action === "liste_ajouter") { if (!LB.noms.includes(j)) LB.noms = [...LB.noms, j].sort((x, y) => x.localeCompare(y)); return ok(`${j} est dans la liste blanche.`); }
  if (b.action === "liste_retirer") { LB.noms = LB.noms.filter((x) => x !== j); return ok(`${j} n'est plus dans la liste blanche.`); }
  if (b.action === "liste_activer") { LB.active = b.actif === true; return ok(b.actif ? "Liste blanche allumée : seuls ses joueurs entrent." : "Liste blanche éteinte."); }
  if (b.action === "monde_archiver") { const t = Math.floor(Date.now() / 1000); ARCHIVES = [{ nom: `monde-${t}`, t, octets: 1.43e9, raison: "main" }, ...ARCHIVES]; derniere = { t, ok: true, texte: "Monde archivé (1,4 Go)." }; refus = null; return ok("Archive du monde lancée."); }
  return err(400, "action", "Action inconnue.");
}

// Démonstration 1.0.62 (« Fiabilité ») : mêmes formes de JSON que ydz/processus.py (GET /api/processus) et que les
// ajouts de ydz/sauvegarde.py (comptes rendus des contrôles, mode dégradé « disque du PC plein », retard) et de
// ydz/reseau.py (mesure du débit « seulement au calme »). Rien ne sort de la page.
//   ?sauvegarde=plein   : le disque du PC est plein (mode dégradé) et aucune sauvegarde n'a réussi depuis 8 jours
//   ?sauvegarde=retard  : aucune sauvegarde réussie depuis 8 jours (PC éteint)
const H = 3600;
const maintenant = () => Math.floor(Date.now() / 1000);
const Q = typeof location !== "undefined" ? new URLSearchParams(location.search) : new URLSearchParams();

// ------------------------------------------------------------------------------------------- qui utilise le processeur
const PROFILS = {
  forge: [
    ["java", "app", "minecraft", "Minecraft", "ydz-minecraft-minecraft-1", 41],
    ["chromium", "ecran", null, null, null, 17],
    ["chromium", "ecran", null, null, null, 6.5],
    ["python3", "ydz", null, null, null, 3.1],
    ["dockerd", "systeme", null, null, null, 1.6],
    ["node", "app", "portainer", "Portainer", "ydz-portainer-portainer-1", 1.2],
    ["labwc", "ecran", null, null, null, 0.9],
    ["kworker/u8:2", "systeme", null, null, null, 0.4],
  ],
  vault: [
    ["ffmpeg", "app", "jellyfin", "Jellyfin", "ydz-jellyfin-jellyfin-1", 22],
    ["jellyfin", "app", "jellyfin", "Jellyfin", "ydz-jellyfin-jellyfin-1", 4.2],
    ["php-fpm82", "app", "freshrss", "FreshRSS", "ydz-freshrss-freshrss-1", 1.1],
    ["python3", "ydz", null, null, null, 0.8],
    ["smbd", "systeme", null, null, null, 0.5],
  ],
  pulse: [
    ["pihole-FTL", "app", "pihole", "Pi-hole", "ydz-pihole-pihole-1", 2.4],
    ["python3", "ydz", null, null, null, 0.7],
    ["wg-crypt-wg0", "systeme", null, null, null, 0.3],
  ],
};
const NOMS_GROUPES = { ecran: "Écran de la tour", ydz: "Service YDZ", systeme: "Système" };

export function processusDemo(nom) {
  const profil = PROFILS[nom] || PROFILS.pulse;
  const bruit = () => 1 + (Math.random() - 0.5) * 0.12;
  const procs = profil.map(([n, genre, app, appNom, cont, p]) => ({ nom: n, pct: Math.round(p * bruit() * 10) / 10, genre, app, app_nom: appNom, conteneur: cont }))
    .sort((a, b) => b.pct - a.pct);
  const groupes = new Map(), conteneurs = new Map();
  for (const p of procs) {
    const cle = p.genre === "app" ? `app:${p.app}` : p.genre;
    const g = groupes.get(cle) || { genre: p.genre, app: p.app, nom: p.genre === "app" ? p.app_nom : NOMS_GROUPES[p.genre], pct: 0 };
    g.pct += p.pct; groupes.set(cle, g);
    if (p.conteneur) { const c = conteneurs.get(p.conteneur) || { conteneur: p.conteneur, app: p.app, app_nom: p.app_nom, pct: 0 }; c.pct += p.pct; conteneurs.set(p.conteneur, c); }
  }
  const arrondi = (o) => ({ ...o, pct: Math.round(o.pct * 10) / 10 });
  const parts = [...groupes.values()].map(arrondi).sort((a, b) => b.pct - a.pct);
  const total = Math.min(100, procs.reduce((s, p) => s + p.pct, 0) + 1.5);
  const p = parts[0];
  const phrase = total < 15 ? "Le processeur est presque au repos en ce moment."
    : p.genre === "app" ? `C'est l'app « ${p.nom} » qui occupe le processeur (${Math.round(p.pct)} % de la machine).`
    : p.genre === "ecran" ? `C'est l'écran de la tour (le navigateur qui affiche l'interface) qui occupe le processeur (${Math.round(p.pct)} %). Une page animée ou une vidéo en est souvent la cause.`
    : p.genre === "ydz" ? `C'est le service YDZ lui-même qui occupe le processeur (${Math.round(p.pct)} %).`
    : `C'est le système (Linux et ses services) qui occupe le processeur (${Math.round(p.pct)} %).`;
  return { t: maintenant(), noeud: nom, processus: procs.slice(0, 8), conteneurs: [...conteneurs.values()].map(arrondi).sort((a, b) => b.pct - a.pct),
    parts, total_pct: Math.round(total * 10) / 10, coeurs: 4, phrase, complet: true, intervalle_s: 3 };
}

// ------------------------------------------------------------------------------------------- sauvegarde
const ETAPES = ["Fichier relu sur le PC", "Taille comparée", "Empreinte SHA-256 comparée", "Archive déchiffrée", "Contenu listé (sans rien extraire)"];
export function controlesDemo(debut) {
  const l = [];
  const plein = Q.get("sauvegarde") === "plein";
  for (let i = 0; i < 10; i++) {
    const t = debut - 5 * H - i * 22 * H + 95;
    let c = { t, duree_s: 70 + ((i * 37) % 50), taille: 3_480_000 - i * 21_000, fichiers: 412 - i * 3, resultat: "oui", relu: ETAPES, raison: null, sauvegarde_t: t - 95, manuel: i === 4 };
    if (i === 2) c = { ...c, resultat: "impossible", relu: [], fichiers: null, duree_s: 4, raison: "Le PC ne répond plus (rendormi ?) : la vérification se fera quand il sera allumé." };
    if (i === 6) c = { ...c, resultat: "non", relu: ETAPES.slice(0, 2), fichiers: null, raison: "Le fichier relu sur le PC n'est pas celui qui a été envoyé (empreinte différente)." };
    l.push(c);
  }
  return plein ? l.map((c) => ({ ...c, t: c.t - 8 * 24 * H, sauvegarde_t: c.sauvegarde_t - 8 * 24 * H })) : l;
}
export function sauvegardeFiabilite(sauv, debut) {
  const plein = Q.get("sauvegarde") === "plein", retard = plein || Q.get("sauvegarde") === "retard";
  const seuil = Number.isInteger(sauv.alerte_jours) ? sauv.alerte_jours : 7;
  const jours = 8;
  return {
    alerte_jours: seuil, seuils_alerte: [3, 7, 14, 30, 0], configuree: sauv.actif,
    retard: retard && seuil && jours >= seuil && sauv.actif ? { jours, depuis: debut - jours * 24 * H - 5 * H, seuil, pc_plein: plein } : null,
    degrade: plein ? { raison: "pc_plein", depuis: debut - 6 * 24 * H, besoin: 52_200_000, libre_pc: 12_000_000, sonde_le: debut - 2 * H,
      texte: "Le disque du PC est plein : les sauvegardes automatiques sont en pause.",
      quoi_faire: ["Libère de la place sur le disque du PC (Corbeille, Téléchargements, vieux fichiers).",
        "Ou garde moins de sauvegardes sur le PC (« Garder sur le PC », plus bas).",
        "La tour regarde toute seule la place libre quand le PC est allumé (toutes les 6 h au plus) et reprend dès qu'il y a de quoi ; « Sauvegarder maintenant » essaie tout de suite."] } : null,
  };
}

// ------------------------------------------------------------------------------------------- débit au calme
export const CALME = { actif: true };
export function calmeDemo(debut) {
  return { calme: CALME.actif, repousse: null,
    derniere_repousse: CALME.actif ? { quoi: "controle", raison: "une sauvegarde est en cours", depuis: debut - 3 * H - 600, t: debut - 3 * H, limite: debut + 21 * H - 600, faite: debut - 3 * H + 300, forcee: false } : null };
}

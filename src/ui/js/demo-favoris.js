// Démonstration 1.0.74 : favoris, thème par défaut, playlists. Mêmes formes de JSON que ydz/favoris.py et ydz/playlists.py ; rien ne sort de
// la page. Noms inventés.
//   ?favoris=1       des favoris épinglés (?favoris=12 : la barre pleine) ; sans lui : aucun, comme sur une vraie tour
//   ?playlists=1     deux playlists, celle du soir allumée
//   ?accueil=perso   (1.0.75) un accueil arrangé sur les trois appareils ; ?a_voir=1 : une sonde en panne et un Pi qui décroche
//   ?apparence=clair le défaut de la tour (sombre, clair, appareil, soleil), à combiner avec &teinte=azur
import { routinesLire } from "./demo-routines.js";
const Q = new URLSearchParams(typeof location !== "undefined" ? location.search : "");
const ok = (json) => ({ statut: 200, json: { ok: true, ...json } }), lu = (json) => ({ statut: 200, json });
const err = (statut, code, erreur) => ({ statut, json: { erreur, code } });
const copie = (x) => JSON.parse(JSON.stringify(x));
let n = 0x70;
const id = () => (0xfa740000 + n++).toString(16);

const dans = (l, v, d) => (l.includes(v) ? v : d);
const THEMES = ["sombre", "clair", "appareil", "soleil"], TEINTES = ["terracotta", "mousse", "lagon", "azur", "indigo", "lilas", "rose", "ardoise"];
const AP = { theme: dans(THEMES, Q.get("apparence"), "sombre"), accent: dans(TEINTES, Q.get("teinte"), "terracotta") };
export const apparenceDemo = () => ({ ...AP });

const L = Q.get("playlists") === "1" ? [
  { id: id(), nom: "Matin calme", morceaux: [1, 13, 4, 12, 18], aleatoire: false },
  { id: id(), nom: "Fin de journée", morceaux: [0, 8, 11, 19, 24, 27, 29], aleatoire: true },
] : [];
const PL = { matin: { actif: false, de: "07:00", a: "10:00", playlist: null }, soir: { actif: L.length > 0, de: "19:00", a: "23:00", playlist: L[1]?.id || null } };
let choix = null;
let rev = L.length ? 1 : 0;
const hm = () => new Date().toTimeString().slice(0, 5);
function enCours() {
  const q = ["matin", "soir"].find((x) => PL[x].actif && PL[x].de < PL[x].a && hm() >= PL[x].de && hm() < PL[x].a), p = L.find((x) => x.id === (q ? PL[q].playlist : choix));
  return p ? { id: p.id, morceaux: p.morceaux, aleatoire: p.aleatoire, plage: q || null } : null;
}
export const playlistsEtat = () => ({ liste: enCours(), pl: L.length ? rev : 0 });
export function playlistChoisir(i) { if (i !== null && !L.some((p) => p.id === i)) return false; choix = i; return true; }
const lirePlaylists = () => ({ playlists: copie(L), plages: copie(PL), choix, en_cours: enCours()?.id || null, plage: enCours()?.plage || null, rev: L.length ? rev : 0, bornes: { playlists: 8, nom: 30, morceaux: 30 } });
function agirPlaylists(b) {
  if (b.action === "playlist") {
    let p = L.find((x) => x.id === b.id);
    if (!p && L.length >= 8) return err(409, "plein", "Déjà 8 playlists : supprimes-en une d'abord.");
    if (L.some((x) => x !== p && x.nom.toLowerCase() === String(b.nom).toLowerCase())) return err(409, "nom", "Une playlist porte déjà ce nom.");
    if (!p) L.push(p = { id: id() });
    Object.assign(p, { nom: b.nom, morceaux: b.morceaux.slice(), aleatoire: b.aleatoire === true });
  } else if (b.action === "supprimer") {
    const k = L.findIndex((x) => x.id === b.id);
    if (k < 0) return err(404, "inconnu_id", "Cette playlist n'existe plus.");
    L.splice(k, 1);
    for (const p of Object.values(PL)) if (p.playlist === b.id) Object.assign(p, { playlist: null, actif: false });
    if (choix === b.id) choix = null;
  } else if (b.action === "plage" && PL[b.quand]) {
    const p = PL[b.quand], { action, quand, ...plus } = b;
    if (plus.actif && !(plus.playlist || p.playlist)) return err(400, "playlist", "Choisis d'abord la playlist de cette plage.");
    Object.assign(p, plus);
  } else return err(400, "action", "Action inconnue.");
  rev += 1;
  return ok(lirePlaylists());
}

// 1.0.75 : disposition de l'accueil (ydz/accueil.py)
let AC = Q.get("accueil") === "perso" ? { tel: "postit:g raccourcis:g tour:p maintenant:non", pc: "raccourcis:p postit:p tour:p modes:p pi:p", ecran: "raccourcis:g tour:p postit:p maintenant:non" } : null;
export const accueilDemo = () => (AC ? { ...AC } : null);
export const aVoirDemo = () => (Q.get("a_voir") === "1" ? { sondes: 1, sonde: "Blog du club", pis: ["vault"] } : null);
function agirAccueil(b) {
  if (!["tel", "pc", "ecran"].includes(b.appareil) || !(b.origine === true || Array.isArray(b.tuiles))) return err(400, "champ", "Indique « appareil », puis « tuiles » ou « origine ».");
  const d = { ...(AC || {}) };
  if (b.origine) delete d[b.appareil]; else d[b.appareil] = b.tuiles.map((x) => x.join(":")).join(" ");
  AC = Object.keys(d).length ? d : null;
  return ok({ accueil: accueilDemo() });
}

const routine = (nom) => (routinesLire().routines || routinesLire().ecran || []).find((r) => r.nom === nom);
const DEPART = [["page", "quotidien/courses"], ["minuteur", "fa000001"], ["routine", routine("Soirée film")?.id], ["action", "musique-suivant"], ["action", "flash"], ["app", "minecraft"],
  ["page", "quotidien/meteo"], ["action", "mode-nuit"], ["action", "veilleuse"], ["minuteur", "fa000002"], ["page", "reglages/musique"], ["routine", routine("Bonne nuit")?.id]];
const F = Q.get("favoris") ? DEPART.slice(0, Q.get("favoris") === "12" ? 12 : 6).filter(([, r]) => r).map(([type, ref]) => ({ id: id(), type, ref })) : [];
let frev = 1;
export const favorisRev = () => (F.length ? `d${frev}` : null);
function lireFavoris(nomDe) {
  return { max: 12, rev: favorisRev(), favoris: F.map((f) => { const x = nomDe(f.type, f.ref); return { ...f, nom: x?.[0] || "", icone: x?.[1] || "", absent: !x, permis: Boolean(x), raison: x ? "" : "N'existe plus : retire-le de tes favoris." }; }) };
}
/** Les routes de la 1.0.74, ou null. `nomDe(type, ref)` : [nom, icône] d'une chose qui existe. */
export function favorisRoutes(methode, voie, b, noter, nomDe) {
  const P = methode === "POST";
  if (voie === "/api/apparence") { if (P) for (const k of ["theme", "accent"]) if (k in b) AP[k] = b[k]; return P ? ok({ ...AP }) : lu({ ...AP }); }
  if (voie === "/api/playlists") return P ? agirPlaylists(b) : lu(lirePlaylists());
  if (voie === "/api/accueil") return P ? agirAccueil(b) : lu({ accueil: accueilDemo() });
  if (voie !== "/api/favoris") return null;
  if (!P) return lu(lireFavoris(nomDe));
  if (b.action === "epingler") {
    if (!nomDe(b.type, b.ref)) return err(400, "ref", "Ce favori n'existe pas.");
    if (F.length >= 12) return err(409, "plein", "Déjà 12 favoris : retires-en un d'abord.");
    if (!F.some((f) => f.type === b.type && f.ref === b.ref)) F.push({ id: id(), type: b.type, ref: b.ref });
  } else if (b.action === "retirer") { const k = F.findIndex((f) => f.id === b.id); if (k < 0) return err(404, "inconnu_id", "Il n'est plus là."); F.splice(k, 1); }
  else if (b.action === "ordonner") { if (b.ids?.length !== F.length) return err(409, "ordre", "La liste a changé entre-temps : recommence."); F.sort((x, y) => b.ids.indexOf(x.id) - b.ids.indexOf(y.id)); }
  else return err(400, "action", "Action inconnue.");
  frev += 1;
  noter("Favoris");
  return ok(lireFavoris(nomDe));
}
/** Pour demo.js : le nom d'une routine ou d'une playlist. */
export const nomEpingle = (type, ref) => {
  if (type === "routine") { const r = (routinesLire().routines || routinesLire().ecran || []).find((x) => x.id === ref); return r ? [r.nom, r.icone] : null; }
  if (type === "playlist") { const p = L.find((x) => x.id === ref); return p ? [p.nom, "disc-3"] : null; }
  return ["", ""];
};

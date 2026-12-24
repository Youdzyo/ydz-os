// Playlists de la musique de fond (1.0.74) : ce qui se joue maintenant, et leur réglage (Réglages › Musique).
//
// Contrat : ydz/playlists.py (GET/POST /api/playlists), commande « playlist » de /api/musique. Une playlist n'est qu'une liste de numéros de
// morceaux (0 à 29) ; son nom vient de Justin, il passe par esc().
//   - l'ÉCRAN DE LA TOUR suit le bloc « musique.liste » de l'état : la tour a déjà choisi entre la playlist lancée et celle du matin ou du soir ;
//   - « Cet appareil » a son propre choix (gardé dans ce navigateur), et suit les plages du matin et du soir de la tour.
// Une plage ne lance jamais la musique, ne la coupe pas et ne touche pas au volume : elle change seulement d'où vient le morceau SUIVANT.
import { esc, ic } from "./outils.js";
import { S, btn, champ, choisir, confirmer, enteteDialogue, interrupteur, ouvrir, rendre, toast } from "./noyau.js";
import { agir, lireMuet, session } from "./api.js";
import { NOMS, NB_MORCEAUX, creerFile } from "./musique-partitions.js";

const RE_ID = /^[0-9a-f]{8}$/, RE_HEURE = /^([01]\d|2[0-3]):[0-5]\d$/;
const CLE = "ydz_playlist";                     // { id, morceaux, aleatoire } : la playlist choisie sur CET appareil
export const QUAND = { matin: ["Le matin", "sunrise"], soir: ["Le soir", "sunset"] };

const morceauxValides = (l) => Array.isArray(l) && l.length > 0 && l.length <= NB_MORCEAUX && l.every((n) => Number.isInteger(n) && n >= 0 && n < NB_MORCEAUX);
function lireChoix() {
  try { const c = JSON.parse(localStorage.getItem(CLE) || "null"); return c && RE_ID.test(c.id) && morceauxValides(c.morceaux) ? { id: c.id, morceaux: c.morceaux, aleatoire: c.aleatoire === true } : null; } catch { return null; }
}
let choix = lireChoix(), outre = null;          // outre : la plage pendant laquelle on a choisi autre chose ici
function garder(c) { choix = c; try { if (c) localStorage.setItem(CLE, JSON.stringify(c)); else localStorage.removeItem(CLE); } catch { /* pour cette page seulement */ } }

// ------------------------------------------------------------------------------------------------ données
const D = { d: null, enCours: null };
function recevoir(r) {
  if (!r || !Array.isArray(r.playlists)) return D.d;
  const l = r.playlists.filter((p) => p && RE_ID.test(p.id) && typeof p.nom === "string" && morceauxValides(p.morceaux)).slice(0, 8)
    .map((p) => ({ id: p.id, nom: p.nom.slice(0, 30), morceaux: p.morceaux, aleatoire: p.aleatoire === true }));
  const plage = (q, de, a) => { const p = r.plages?.[q] || {}; return { actif: p.actif === true, de: RE_HEURE.test(p.de) ? p.de : de, a: RE_HEURE.test(p.a) ? p.a : a, playlist: l.some((x) => x.id === p.playlist) ? p.playlist : null }; };
  D.d = { playlists: l, plages: { matin: plage("matin", "07:00", "10:00"), soir: plage("soir", "19:00", "23:00") }, en_cours: RE_ID.test(r.en_cours || "") ? r.en_cours : null, rev: r.rev };
  if (choix) { const p = l.find((x) => x.id === choix.id); if (!p) garder(null); else if (JSON.stringify([p.morceaux, p.aleatoire]) !== JSON.stringify([choix.morceaux, choix.aleatoire])) garder({ id: p.id, morceaux: p.morceaux, aleatoire: p.aleatoire }); }
  return D.d;
}
/** Relit les playlists (jamais le code PIN pour ça : un refus laisse ce qu'on avait). */
export function charger() {
  D.enCours ||= lireMuet("/api/playlists").then(recevoir, () => D.d).finally(() => { D.enCours = null; rendre(); });
  return D.enCours;
}
export const playlists = () => D.d?.playlists || [];
const permis = () => session.demo || session.auth?.connecte || session.auth?.local;
/** Une fois par seconde pendant que CET appareil joue : ne relit que si la tour annonce une autre révision. Sans playlist : aucune requête. */
export function suivre() {
  const rev = S.etat?.musique?.pl;
  if (rev && permis() && !D.enCours && D.d?.rev !== rev) charger();
  else if (rev === 0 && D.d?.playlists.length) recevoir({ playlists: [], plages: {}, rev: 0 });
}

const hm = (d = new Date()) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
export const dansPlage = (t, de, a) => (de < a ? t >= de && t < a : de > a ? t >= de || t < a : false);
/** La liste que suit cet appareil : { cle, morceaux, aleatoire, plage }, ou null (les 30 morceaux). `tour` : cette page est l'écran de la tour. */
export function courante(tour) {
  if (tour) {
    const l = tour.liste;
    return l && RE_ID.test(l.id) && morceauxValides(l.morceaux) ? { cle: l.id, morceaux: l.morceaux, aleatoire: l.aleatoire === true, plage: l.plage || null } : null;
  }
  const q = ["matin", "soir"].find((x) => { const p = D.d?.plages[x]; return p?.actif && p.playlist && dansPlage(hm(), p.de, p.a); }) || null;
  if (q !== outre) outre = null;
  const p = q && !outre ? playlists().find((x) => x.id === D.d.plages[q].playlist) : null;
  if (p) return { cle: p.id, morceaux: p.morceaux, aleatoire: p.aleatoire, plage: q };
  return choix ? { cle: choix.id, morceaux: choix.morceaux, aleatoire: choix.aleatoire, plage: null } : null;
}
/** Choix fait sur cet appareil (null : tous les morceaux). Rend faux si la playlist n'existe plus. */
export function choisirIci(id) {
  const p = id === null ? null : playlists().find((x) => x.id === id);
  if (id !== null && !p) return false;
  outre = ["matin", "soir"].find((x) => { const y = D.d?.plages[x]; return y?.actif && dansPlage(hm(), y.de, y.a); }) || null;
  garder(p ? { id: p.id, morceaux: p.morceaux, aleatoire: p.aleatoire } : null);
  return true;
}
/** La file du contrôleur de musique : les 30 morceaux mélangés, ou la playlist du moment, mélangée ou dans l'ordre. */
export function creerSource(liste, alea = Math.random) {
  const tous = creerFile(NB_MORCEAUX, alea);
  let cle = null, sac = null, i = 0, dernier = -1;
  const caler = () => {
    const l = liste(), c = l ? `${l.cle}|${l.aleatoire}|${l.morceaux.join()}` : null;
    if (c !== cle) { cle = c; i = 0; sac = l?.aleatoire ? creerFile(l.morceaux.length, alea) : null; }
    return l;
  };
  return {
    prochain() {
      const l = caler();
      if (!l) return (dernier = tous.prochain());
      if (sac) { let n = l.morceaux[sac.prochain()]; if (n === dernier && l.morceaux.length > 1) n = l.morceaux[sac.prochain()]; return (dernier = n); }
      const n = l.morceaux[i % l.morceaux.length];
      i += 1;
      return (dernier = n);
    },
    /** Un morceau choisi à la main : il compte comme joué ; dans une playlist en ordre, la suite reprend après lui. */
    retirer(n) {
      dernier = n;
      const l = caler();
      if (!l) { tous.retirer(n); return; }
      const k = l.morceaux.indexOf(n);
      if (k >= 0 && sac) sac.retirer(k); else if (k >= 0) i = k + 1;
    },
    /** La playlist vient d'être lancée : elle part de son début. */
    recommencer() { cle = undefined; },
    get restants() { return tous.restants; },
  };
}

// ------------------------------------------------------------------------------------------------ réglages
const sous = (p) => `${p.morceaux.length} morceau${p.morceaux.length > 1 ? "x" : ""}, ${p.aleatoire ? "mélangés" : "dans l'ordre"}`;
/** Réglages › Musique. `actif` : l'identifiant de la playlist suivie là où la musique joue. */
export function blocPlaylists(actif, plage, off) {
  if (!D.d) return `<h2 class="rubrique">Playlists</h2><div class="carte bloc" data-cle="pl"><p class="texte">${permis() ? "Lecture des playlists…" : "Déverrouille l'appareil (code PIN) pour voir les playlists."}</p></div>`;
  const l = playlists();
  const ligne = (id, nom, detail, i) => `<li class="pl-ligne${actif === id ? " actif" : ""}" data-cle="pl-${id || "tous"}">
    <button type="button" class="btn rond${actif === id ? " plein" : ""}" data-action="pl-jouer" data-id="${id || ""}" data-musique-commande aria-label="Écouter ${esc(nom)}"${off ? " disabled" : ""}>${ic("play")}</button>
    <span class="pl-textes"><b>${esc(nom)}</b><small>${actif === id && plage ? `${QUAND[plage]?.[0] || ""} · ` : ""}${detail}</small></span>
    ${id ? `<button type="button" class="btn rond discret" data-action="pl-modifier" data-id="${id}" aria-label="Modifier ${esc(nom)}">${ic("pencil")}</button>` : ""}</li>`;
  return `<h2 class="rubrique">Playlists</h2>
    <div class="carte bloc" data-cle="pl">
      <ul class="pl-liste">${ligne(null, "Tous les morceaux", `Les ${NB_MORCEAUX}, mélangés, chacun son tour`)}${l.map((p) => ligne(p.id, p.nom, sous(p))).join("")}</ul>
      <div class="actions">${btn("pl-nouvelle", "Nouvelle playlist", { icone: "plus", off: l.length >= 8 })}</div>
      ${l.length >= 8 ? `<p class="note-fine">${ic("info")}Huit playlists au plus.</p>` : ""}
    </div>
    ${l.length ? `<h2 class="rubrique">Playlists du matin et du soir</h2>
    <div class="carte bloc" data-cle="pl-plages"><p class="texte">Si la musique joue, elle prend cette playlist au morceau suivant. Elle ne démarre jamais toute seule, et le volume ne change pas.</p>
      ${Object.keys(QUAND).map((q) => { const p = D.d.plages[q], x = l.find((y) => y.id === p.playlist); return `<div class="pl-plage" data-cle="pl-q-${q}">
        <div class="reglage en-ligne"><span class="reglage-nom">${ic(QUAND[q][1])} ${QUAND[q][0]}</span>${interrupteur("pl-plage-actif", p.actif, { q }, `Playlist : ${QUAND[q][0].toLowerCase()}`)}</div>
        <div class="pl-plage-choix">${btn("pl-plage-liste", esc(x ? x.nom : "Choisir une playlist"), { icone: "music", d: { q } })}
          <label>de <input class="champ" type="time" value="${p.de}" data-fin="pl-plage-heure" data-q="${q}" data-k="de" aria-label="${QUAND[q][0]}, début"></label>
          <label>à <input class="champ" type="time" value="${p.a}" data-fin="pl-plage-heure" data-q="${q}" data-k="a" aria-label="${QUAND[q][0]}, fin"></label></div></div>`; }).join("")}
    </div>` : ""}`;
}
async function envoyer(corps) { const r = await agir("/api/playlists", corps); recevoir(r); rendre(); return r; }

function editer(p) {
  ouvrir({
    classe: "large haut dlg-playlist", l: p ? p.morceaux.slice() : [], al: p ? p.aleatoire : false, donnees: { plNom: p?.nom || "" },
    rendu(d) {
      return `${enteteDialogue(p ? "Modifier la playlist" : "Nouvelle playlist", { icone: "music", sous: d.l.length ? `${d.l.length} morceau${d.l.length > 1 ? "x" : ""}` : "Touche les morceaux dans l'ordre voulu." })}
      <div class="dlg-corps">
        <div class="jn-reglage"><p>Nom</p>${champ("plNom", d.donnees.plNom, { max: 30, placeholder: "Matin calme", label: "Nom de la playlist" })}</div>
        <label class="reglage en-ligne"><span class="reglage-nom">${ic("rotate-cw")} Mélanger</span>${interrupteur("pl-al", d.al, {}, "Mélanger")}<small>Éteint : les morceaux passent dans l'ordre des numéros.</small></label>
        <div class="musique-liste pl-choix">${NOMS.map((nom, n) => { const k = d.l.indexOf(n); return `<button type="button" class="musique-morceau${k >= 0 ? " actif" : ""}" data-action="pl-morceau" data-n="${n}" aria-pressed="${k >= 0}"><em>${k >= 0 ? k + 1 : ""}</em><span>${esc(nom)}</span>${k >= 0 ? ic("check") : ""}</button>`; }).join("")}</div>
      </div>
      <footer class="dlg-pied">${p ? btn("pl-supprimer", "Supprimer", { icone: "trash-2", classe: "discret danger-texte" }) : btn("fermer", "Annuler", { classe: "discret" })}${btn("pl-ok", "Enregistrer", { icone: "check", classe: "plein" })}</footer>`;
    },
    actions: {
      "pl-al"() { this.al = !this.al; },
      "pl-morceau"({ n }) { const x = Number(n), k = this.l.indexOf(x); if (k >= 0) this.l.splice(k, 1); else if (Number.isInteger(x) && x >= 0 && x < NB_MORCEAUX) this.l.push(x); },
      async "pl-ok"() {
        const nom = String(this.donnees.plNom || "").trim();
        if (!nom) { toast("Donne un nom à la playlist.", "erreur"); return; }
        if (!this.l.length) { toast("Choisis au moins un morceau.", "erreur"); return; }
        await envoyer({ action: "playlist", ...(p ? { id: p.id } : {}), nom, morceaux: this.l, aleatoire: this.al });
        this.fermer();
        toast("Playlist enregistrée.", "ok");
      },
      async "pl-supprimer"() {
        if (!(await confirmer({ titre: "Supprimer cette playlist ?", texte: `« ${esc(p.nom)} » disparaît de tous tes appareils. Les morceaux, eux, restent.`, libelle: "Supprimer", danger: true }))) return;
        await envoyer({ action: "supprimer", id: p.id });
        this.fermer();
      },
    },
  });
}
/** Toutes les actions sauf « pl-jouer », qui est au contrôleur de musique (musique.js). */
export const actionsPlaylists = {
  "pl-nouvelle"() { editer(null); },
  "pl-modifier"({ id }) { const p = playlists().find((x) => x.id === id); if (p) editer(p); },
  async "pl-plage-actif"({ q }) {
    if (!QUAND[q]) return;
    const p = D.d.plages[q];
    if (!p.actif && !p.playlist) { if (await choisirListe(q)) await envoyer({ action: "plage", quand: q, actif: true }); return; }
    await envoyer({ action: "plage", quand: q, actif: !p.actif });
  },
  async "pl-plage-liste"({ q }) { if (QUAND[q]) await choisirListe(q); },
  async "pl-plage-heure"({ q, k, valeur }) { if (QUAND[q] && ["de", "a"].includes(k) && RE_HEURE.test(valeur || "")) await envoyer({ action: "plage", quand: q, [k]: valeur }); },
};
async function choisirListe(q) {
  const id = await choisir({ titre: `${QUAND[q][0]}, quelle playlist ?`, valeur: D.d.plages[q].playlist, options: playlists().map((p) => ({ valeur: p.id, nom: p.nom, aide: sous(p) })) });
  if (!id) return false;
  await envoyer({ action: "plage", quand: q, playlist: id });
  return true;
}

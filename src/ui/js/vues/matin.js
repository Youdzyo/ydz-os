// Rapport du matin (1.0.57) : le résumé de la nuit et de la journée, sur l'écran de la tour (une page de plus dans la
// rotation, seulement dans la plage horaire réglée : affichage.matin) et à tout moment depuis l'accueil (dialogue).
//
// UNIQUEMENT à partir de ce que la tour publie déjà : l'état (/api/etat : météo, agenda, tour, mises à jour,
// sauvegarde, appareils, missions programmées) et le journal d'activité existant (GET /api/activite, filtre « auto »)
// pour les alertes de la nuit. Aucune requête vers l'extérieur, aucun appel au modèle. Chaque bloc disparaît s'il n'a
// rien à dire. Tout texte venu du démon passe par esc().
import { esc, ic, val } from "../outils.js";
import { S, NOM, ouvrir, enteteDialogue, dialogues, btn, rendre } from "../noyau.js";
import { lire, session } from "../api.js";

const H = 3600;
const RAYON_MATIN_H = 12;                 // une mission « du matin » : lancée avant midi
const ECARTEES = new Set(["nouvel_appareil", "sauvegarde", "maj_ydz", "horloge", "agents", "minecraft", "maj_apps"]);
const nombre = (v) => typeof v === "number" && Number.isFinite(v);
const hm = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
const coupe = (t, n) => { const s = String(t ?? "").replace(/\s+/g, " ").trim(); return s.length > n ? `${s.slice(0, n - 1).trimEnd()}…` : s; };

/** Début de « cette nuit » : hier à 20:00 (heure de cet appareil, qui est celle de la tour sur son écran). */
export function debutNuit(maintenant = Date.now()) {
  const d = new Date(maintenant);
  d.setDate(d.getDate() - 1);
  d.setHours(20, 0, 0, 0);
  return d.getTime() / 1000;
}

// --- journal d'activité : les alertes automatiques de la nuit (relu au plus toutes les 5 minutes) -------------------
let journal = null, journalA = 0, journalEnCours = false;
export function relireJournal(force = false) {
  if (journalEnCours || (!force && Date.now() - journalA < 5 * 60 * 1000)) return;
  if (!(session.auth?.local || session.auth?.connecte || session.demo)) return;
  journalEnCours = true;
  lire("/api/activite?limite=200&filtre=auto").then((r) => { journal = Array.isArray(r?.entrees) ? r.entrees : []; journalA = Date.now(); })
    .catch(() => { journalA = Date.now(); }).finally(() => { journalEnCours = false; rendre(); });
}

/** Ce qui s'est passé cette nuit : une liste de lignes { icone, ton, texte } (texte NON échappé : esc au rendu). */
// 1.0.57 (A57-03) : `detail` faux (page en rotation sur l'écran de la tour, vue par quiconque passe devant) : ni le texte
// des alertes (seulement leur nombre et leur gravité), ni le texte d'erreur de la sauvegarde.
export function lignesNuit(e, entrees = journal, maintenant = Date.now(), detail = true) {
  const depuis = debutNuit(maintenant);
  const out = [];
  const p = e?.maj_ydz?.progression;
  if (p && p.etat === "fini" && nombre(p.fin) && p.fin >= depuis && Array.isArray(p.installees) && p.installees.length) {
    out.push({ icone: "download", ton: "ok", texte: `YDZ OS ${p.installees.filter((v) => typeof v === "string").slice(-3).join(", ")} installé à ${hm(p.fin)}` });
  } else if (p && (p.etat === "echec" || p.etat === "interrompue") && nombre(p.fin) && p.fin >= depuis) {
    out.push({ icone: "triangle-alert", ton: "warn", texte: `Mise à jour de YDZ OS arrêtée à ${hm(p.fin)}` });
  }
  const sv = e?.sauvegarde?.derniere;
  if (sv && nombre(sv.t) && sv.t >= depuis) {
    out.push(sv.ok === true ? { icone: "hard-drive-upload", ton: "ok", texte: `Sauvegarde faite à ${hm(sv.t)}` }
      : !detail ? { icone: "triangle-alert", ton: "warn", texte: "Sauvegarde : échec" }
      : { icone: "triangle-alert", ton: "warn", texte: `Sauvegarde ratée à ${hm(sv.t)}${sv.erreur ? ` : ${coupe(sv.erreur, 90)}` : ""}` });
  }
  const neufs = (Array.isArray(e?.reseau_maison?.recents) ? e.reseau_maison.recents : []).filter((a) => a && nombre(a.premiere_vue) && a.premiere_vue >= depuis);
  if (neufs.length) {
    out.push({ icone: "wifi", ton: "warn", texte: `${neufs.length === 1 ? "Un appareil nouveau" : `${neufs.length} appareils nouveaux`} sur le réseau : ${neufs.slice(0, 3).map((a) => coupe(a.nom || "appareil inconnu", 30)).join(", ")}${neufs.length > 3 ? "…" : ""}` });
  }
  const alertes = (Array.isArray(entrees) ? entrees : []).filter((x) => x && x.type === "auto" && nombre(x.t) && x.t >= depuis
    && (x.niveau === "warn" || x.niveau === "crit") && !ECARTEES.has(x.categorie) && typeof x.texte === "string");
  if (!detail) {
    if (alertes.length) {
      const crit = alertes.filter((a) => a.niveau === "crit").length;
      out.push({ icone: crit ? "octagon-alert" : "triangle-alert", ton: crit ? "crit" : "warn",
        texte: `${alertes.length === 1 ? "1 alerte" : `${alertes.length} alertes`} cette nuit${crit ? ` (dont ${crit} critique${crit > 1 ? "s" : ""})` : ""}` });
    }
    return out;
  }
  for (const a of alertes.slice(0, 3)) out.push({ icone: a.niveau === "crit" ? "octagon-alert" : "triangle-alert", ton: a.niveau, texte: `${hm(a.t)} · ${coupe(a.texte, 110)}` });
  if (alertes.length > 3) out.push({ icone: "scroll-text", ton: "", texte: `et ${alertes.length - 3} autre${alertes.length > 4 ? "s" : ""} alerte${alertes.length > 4 ? "s" : ""} (journal d'activité)` });
  return out;
}

/** La dernière mission programmée du matin (aujourd'hui, avant midi), finie : { heure, etat, texte } ou null. */
export function missionDuMatin(e, maintenant = Date.now()) {
  const minuit = new Date(maintenant); minuit.setHours(0, 0, 0, 0);
  const t0 = minuit.getTime() / 1000;
  let meilleure = null;
  for (const p of Array.isArray(e?.agents?.programmes) ? e.agents.programmes : []) {
    for (const x of Array.isArray(p?.passages) ? p.passages : []) {
      if (!x || !nombre(x.quand) || x.quand < t0 || x.quand >= t0 + RAYON_MATIN_H * H) continue;
      if (!["termine", "besoin_aide", "erreur"].includes(x.etat) || typeof x.resultat !== "string" || !x.resultat.trim()) continue;
      if (!meilleure || x.quand > meilleure.quand) meilleure = { quand: x.quand, etat: x.etat, texte: coupe(x.resultat, 240), heure: typeof p.heure === "string" ? p.heure : hm(x.quand) };
    }
  }
  return meilleure;
}

function tourBloc(e) {
  const t = e?.tour || {};
  const horsLigne = (e?.noeuds || []).filter((n) => n.connu && !n.en_ligne);
  if (t.etat === "ok" && !t.alertes?.length && !horsLigne.length) {
    const n = (e?.noeuds || []).filter((x) => x.en_ligne).length;
    return { ton: "ok", titre: "Tout va bien", lignes: [`${n} Pi en ligne${e?.ventilo?.temp ? ` · ${Math.round(e.ventilo.temp)} °C` : ""}`] };
  }
  // lignes déjà échappées (NOM échappe le nom d'affichage)
  const l = (t.alertes || []).map((a) => esc(coupe(a.texte, 110)));
  if (!l.length && horsLigne.length) l.push(`${horsLigne.map((n) => NOM(n.nom)).join(", ")} hors ligne`);
  return { ton: t.etat === "crit" ? "crit" : "warn", titre: t.etat === "crit" ? "Attention requise" : "À surveiller", lignes: l.slice(0, 3) };
}

function majsEnAttente(e) {
  const os = (e?.maj_ydz?.disponibles || []).filter((d) => d && typeof d.version === "string");
  const apps = (e?.maj_apps || []).filter((a) => a && typeof a.nom === "string");
  const l = [];
  if (os.length && !e.maj_ydz.en_cours) l.push(`YDZ OS ${os[os.length - 1].version}${os.some((d) => d.prete) ? " (prête à installer)" : ""}`);
  if (apps.length) l.push(apps.length === 1 ? `Application : ${apps[0].nom}` : `${apps.length} applications : ${apps.slice(0, 3).map((a) => a.nom).join(", ")}${apps.length > 3 ? "…" : ""}`);
  return l;
}

const bloc = (cle, icone, titre, corps, ton = "") => `<article class="carte matin-bloc ${cle}${ton ? ` ${ton}` : ""}" data-cle="mb-${cle}">
  <span class="tuile-nom">${ic(icone)}${titre}</span>${corps}</article>`;

/** Les blocs du rapport, dans l'ordre (chaque bloc absent s'il n'a rien à dire). */
const ETAT_MISSION = { termine: "terminée", besoin_aide: "l'équipe a besoin de toi", erreur: "échec" };
export function blocsMatin(e, entrees = journal, maintenant = Date.now(), detail = true) {
  const out = [];
  const tb = tourBloc(e);
  out.push(bloc("matin-tour", tb.ton === "ok" ? "circle-check" : "triangle-alert", "La tour",
    `<p class="mb-grand ${tb.ton}">${tb.titre}</p>${tb.lignes.length ? `<ul class="mb-lignes">${tb.lignes.map((x) => `<li>${x}</li>`).join("")}</ul>` : ""}`, tb.ton));
  const auj = Array.isArray(e?.agenda?.aujourdhui) ? e.agenda.aujourdhui.filter((x) => x && typeof x.titre === "string") : [];
  if (auj.length) {
    out.push(bloc("matin-agenda", "calendar", "Aujourd'hui", `<ul class="mb-agenda">${auj.slice(0, 4).map((ev) => `<li><b>${ev.journee_entiere ? "journée" : val(ev.heure)}</b><span>${esc(coupe(ev.titre, 60))}${ev.lieu ? `<small>${ic("map-pin")}${esc(coupe(ev.lieu, 40))}</small>` : ""}</span></li>`).join("")}</ul>${auj.length > 4 ? `<p class="mb-plus">+ ${auj.length - 4} autre${auj.length > 5 ? "s" : ""}</p>` : ""}`));
  }
  const nuit = lignesNuit(e, entrees, maintenant, detail);
  if (nuit.length) {
    out.push(bloc("matin-nuit", "moon", "Cette nuit", `<ul class="mb-nuit">${nuit.map((l) => `<li class="${l.ton}">${ic(l.icone)}<span>${esc(l.texte)}</span></li>`).join("")}</ul>`));
  }
  const majs = majsEnAttente(e);
  if (majs.length) out.push(bloc("matin-maj", "download", "Mises à jour en attente", `<ul class="mb-lignes">${majs.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`));
  const mi = missionDuMatin(e, maintenant);
  if (mi) {
    out.push(bloc("matin-mission", "bot", `Mission de ${esc(mi.heure)}`, detail ? `<p class="mb-mission">${esc(mi.texte)}</p>`
      : `<p class="mb-grand ${mi.etat === "termine" ? "ok" : "warn"}">${ETAT_MISSION[mi.etat] || "finie"}</p><p class="mb-plus">Le détail : sur l'accueil, « Rapport du matin ».</p>`, mi.etat === "termine" ? "" : "warn"));
  }
  return out;
}

/** Météo du jour : { icone, temp, texte, min, max, pluie } ou null. */
export function meteoDuJour(e) {
  const m = e?.affichage?.meteo;
  if (!m || typeof m !== "object") return null;
  const j = Array.isArray(m.jours) ? m.jours[0] : null;
  const pluies = (Array.isArray(m.heures) ? m.heures : []).map((h) => h?.pluie).filter(nombre);
  return { icone: typeof m.icone === "string" ? m.icone : "cloud", temp: m.temp, texte: m.texte, ville: m.ville,
    min: j?.min, max: j?.max, pluie: pluies.length ? Math.max(...pluies) : null };
}

function salut(e) {
  const d = new Date();
  const h = d.getHours();
  const mot = h < 5 ? "Bonne nuit" : h < 18 ? "Bonjour" : "Bonsoir";
  const date = d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  const m = meteoDuJour(e);
  return `<header class="carte matin-salut" data-cle="matin-salut">
    <p class="ms-date">${esc(date.replace(/^./, (c) => c.toUpperCase()))}</p>
    <h1>${mot}</h1>
    <time class="ms-heure">${d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}</time>
    ${m ? `<div class="ms-meteo" data-cle="matin-meteo">
      <span class="ms-meteo-icone">${ic(m.icone)}</span>
      <div><b class="ms-temp">${val(m.temp)}°</b><p>${esc(m.texte || "")}</p></div>
      <dl>
        ${m.min != null || m.max != null ? `<div><dt>Min · max</dt><dd>${val(m.min)}° · ${val(m.max)}°</dd></div>` : ""}
        <div><dt>Pluie</dt><dd>${m.pluie == null ? "–" : m.pluie >= 30 ? `${ic("umbrella")}${val(m.pluie)} %` : "peu probable"}</dd></div>
      </dl>
    </div>` : ""}
  </header>`;
}

/** La page de l'écran de la tour : sans détail, sauf si Justin l'a demandé (affichage.matin.detail). */
export function pageMatin(e) {
  relireJournal();
  const detail = e?.affichage?.matin?.detail === true;
  return `<section class="matin" data-cle="p-matin">${salut(e)}<div class="matin-blocs">${blocsMatin(e, journal, Date.now(), detail).join("")}</div></section>`;
}

/** Depuis l'accueil (ou la recherche) : le même rapport, dans un dialogue. */
export function ouvrirMatin() {
  if (dialogues.some((d) => d.matin)) return;
  relireJournal(true);
  ouvrir({
    matin: true,
    classe: "large haut dlg-matin",
    rendu: () => `${enteteDialogue("Rapport du matin", { icone: "sunrise", sous: "La nuit et la journée, d'un coup d'œil" })}
      <div class="dlg-corps"><section class="matin compact" data-cle="d-matin">${S.etat ? `${salut(S.etat)}<div class="matin-blocs">${blocsMatin(S.etat).join("")}</div>` : ""}</section></div>
      <footer class="dlg-pied">${btn("fermer", "Fermer", { classe: "plein" })}</footer>`,
  });
}

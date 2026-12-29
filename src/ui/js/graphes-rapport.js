// Graphiques du rapport (1.0.64) : 12 mois en SVG fait maison, sans bibliothèque ni animation.
//
// Un graphique = une figure : titre, légende (deux séries ou plus), graduations, colonnes (barres simples ou empilées)
// ou lignes (une coupure quand une valeur manque : jamais de zéro inventé), repère du mois choisi, ligne de référence
// (forfait 4G). Lecture : chaque colonne est un bouton transparent (survol : info-bulle native ; toucher ou clic : la
// ligne « lecture » sous le graphique dit les valeurs, annoncée aux lecteurs d'écran). Repli : un tableau des valeurs,
// caché à l'œil mais lu par les lecteurs d'écran. Tout texte venu du démon passe par esc().
//
// Le même module fabrique l'export CSV (côté client) : séparateur « ; » et virgule décimale (tableurs en français),
// et chaque cellule qui commence par = + - @ (ou tabulation, retour chariot) est préfixée d'une apostrophe : un
// tableur ne l'exécutera jamais comme une formule.
import { esc, ic } from "./outils.js";

const fini = (v) => typeof v === "number" && Number.isFinite(v);
const nf = (v, d = 0) => (fini(v) ? v.toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d }) : "–");
const NOMS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
const RE_MOIS = /^\d{4}-(0[1-9]|1[0-2])$/;
const COL = 40, H = 120;          // une colonne = 40 unités ; hauteur en unités = pixels (CSS : 120 px)

export const nomMois = (cle, annee = true) => (RE_MOIS.test(cle || "") ? `${NOMS[Number(cle.slice(5)) - 1]}${annee ? ` ${cle.slice(0, 4)}` : ""}` : "");
const COURTS = ["jan", "fév", "mar", "avr", "mai", "juin", "juil", "aoû", "sep", "oct", "nov", "déc"];
const court = (cle) => (RE_MOIS.test(cle || "") ? COURTS[Number(cle.slice(5)) - 1] : "");

/** Graduations « rondes » de lo à hi (3 ou 4 valeurs). */
function graduations(lo, hi) {
  const brut = (hi - lo) / 3;
  const p = 10 ** Math.floor(Math.log10(brut || 1));
  const pas = [1, 2, 2.5, 5, 10].map((k) => k * p).find((k) => k >= brut) || brut;
  const debut = Math.ceil(lo / pas) * pas;
  const out = [];
  for (let v = debut; v <= hi + 1e-9 && out.length < 6; v += pas) out.push(Math.round(v * 1000) / 1000);
  return out;
}

/**
 * o = { id, titre, icone, unite, d (décimales), cols: [{ cle, encours }], series: [{ nom, classe, valeurs, trait }],
 *       forme: "barres" | "lignes", lo, hi, reference: { valeur, nom } | null, choisi (index), note }
 */
export function graphe(o) {
  const n = o.cols.length;
  const W = n * COL;
  const tous = o.forme === "barres"
    ? o.cols.map((_, i) => o.series.reduce((s, x) => s + (fini(x.valeurs[i]) ? x.valeurs[i] : 0), 0))
    : o.series.flatMap((x) => x.valeurs.filter(fini));
  if (o.reference && fini(o.reference.valeur)) tous.push(o.reference.valeur);
  let lo = fini(o.lo) ? o.lo : Math.min(...tous);
  let hi = fini(o.hi) ? o.hi : Math.max(...tous);
  if (!(hi > lo)) hi = lo + 1;
  const grad = graduations(lo, hi);
  const pas = grad.length > 1 ? grad[1] - grad[0] : 0;
  if (pas && grad[grad.length - 1] < hi - 1e-9) grad.push(Math.round((grad[grad.length - 1] + pas) * 1000) / 1000);   // le haut est gradué
  hi = Math.max(hi, grad[grad.length - 1] ?? hi);
  const y = (v) => H - 4 - ((v - lo) / (hi - lo)) * (H - 10);
  const cx = (i) => i * COL + COL / 2;
  const fmt = (v) => `${nf(v, o.d || 0)}${o.unite}`;
  const lecture = (i) => {
    const c = o.cols[i];
    const vals = o.series.map((s) => `${s.nom} ${fini(s.valeurs[i]) ? fmt(s.valeurs[i]) : "inconnu"}`).join(", ");
    return `${nomMois(c.cle)}${c.encours ? " (en cours)" : ""} : ${vals}`;
  };
  const choisi = Number.isInteger(o.choisi) && o.choisi >= 0 && o.choisi < n ? o.choisi : n - 1;
  let marques = "";
  if (o.forme === "barres") {
    const larg = COL * 0.56;
    for (let i = 0; i < n; i++) {
      let base = lo;
      o.series.forEach((s, k) => {
        const v = s.valeurs[i];
        if (!fini(v) || v <= 0) return;
        const y1 = y(base), y2 = y(base + v);
        const h = Math.max(1.5, y1 - y2 - (k > 0 ? 2 : 0));       // 2 px de fond entre deux segments empilés
        marques += `<rect class="${s.classe}${o.cols[i].encours ? " encours" : ""}" x="${(i * COL + (COL - larg) / 2).toFixed(1)}" y="${(y1 - h - (k > 0 ? 2 : 0)).toFixed(1)}" width="${larg.toFixed(1)}" height="${h.toFixed(1)}"/>`;
        base += v;
      });
    }
  } else {
    for (const s of o.series) {
      let d = "", pts = "", prec = false;
      s.valeurs.forEach((v, i) => {
        if (!fini(v)) { prec = false; return; }
        d += `${prec ? "L" : "M"}${cx(i)} ${y(v).toFixed(1)}`;
        pts += `M${cx(i)} ${y(v).toFixed(1)}h0`;
        prec = true;
      });
      marques += `<path class="rg-ligne ${s.classe}${s.trait ? " pointille" : ""}" d="${d}" vector-effect="non-scaling-stroke"/><path class="rg-points ${s.classe}" d="${pts}" vector-effect="non-scaling-stroke"/>`;
    }
  }
  const ref = o.reference && fini(o.reference.valeur) ? o.reference : null;
  const pctY = (v) => ((y(v) / H) * 100).toFixed(2);
  const idT = `rg-${o.id}-t`;
  const legende = o.series.length > 1 || ref
    ? `<ul class="rg-legende">${o.series.map((s) => `<li><i class="rg-pastille ${s.classe}${s.trait ? " pointille" : ""}${o.forme === "lignes" ? " trait" : ""}"></i>${esc(s.nom)}</li>`).join("")}${ref ? `<li><i class="rg-pastille reference trait pointille"></i>${esc(ref.nom)}</li>` : ""}</ul>` : "";
  return `<figure class="rg" data-cle="rg-${esc(o.id)}" data-graphe="${esc(o.id)}">
    <figcaption id="${idT}"><span class="rg-titre">${ic(o.icone)}${esc(o.titre)}</span>${legende}</figcaption>
    <div class="rg-corps">
      <div class="rg-axe" aria-hidden="true">${grad.map((g) => `<span style="top:${pctY(g)}%">${esc(nf(g, g % 1 ? 1 : 0))}</span>`).join("")}</div>
      <div class="rg-zone">
        <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-labelledby="${idT}" focusable="false">
          ${grad.map((g) => `<line class="rg-grille" x1="0" x2="${W}" y1="${y(g).toFixed(1)}" y2="${y(g).toFixed(1)}" vector-effect="non-scaling-stroke"/>`).join("")}
          <rect class="rg-repere" x="${choisi * COL}" y="0" width="${COL}" height="${H}"/>
          ${marques}
          ${ref ? `<line class="rg-reference" x1="0" x2="${W}" y1="${y(ref.valeur).toFixed(1)}" y2="${y(ref.valeur).toFixed(1)}" vector-effect="non-scaling-stroke"/>` : ""}
        </svg>
        <div class="rg-cibles">${o.cols.map((c, i) => `<button type="button" class="rg-cible${i === choisi ? " actif" : ""}" data-action="rg-point" data-g="${esc(o.id)}" data-i="${i}" title="${esc(lecture(i))}" aria-label="${esc(lecture(i))}"></button>`).join("")}</div>
      </div>
    </div>
    <div class="rg-mois" aria-hidden="true">${o.cols.map((c, i) => `<span class="${i === choisi ? "choisi" : ""}${i % 2 ? " impair" : ""}">${esc(court(c.cle))}</span>`).join("")}</div>
    <p class="rg-lecture" aria-live="polite">${esc(lecture(choisi))}</p>
    ${o.note ? `<p class="rg-note">${esc(o.note)}</p>` : ""}
    <table class="visuel-cache"><caption>${esc(o.titre)}${o.unite ? ` (${esc(o.unite.trim())})` : ""}</caption>
      <thead><tr><th scope="col">Mois</th>${o.series.map((s) => `<th scope="col">${esc(s.nom)}</th>`).join("")}</tr></thead>
      <tbody>${o.cols.map((c, i) => `<tr><th scope="row">${esc(nomMois(c.cle))}${c.encours ? " (en cours)" : ""}</th>${o.series.map((s) => `<td>${fini(s.valeurs[i]) ? esc(fmt(s.valeurs[i])) : "inconnu"}</td>`).join("")}</tr>`).join("")}</tbody>
    </table>
  </figure>`;
}

/** Les cinq graphiques sur 12 mois. `liste` : du plus récent au plus ancien (le mois en cours d'abord). */
export function graphesMois(liste, points = {}, choisiCle = null) {
  const l = liste.filter((m) => m && RE_MOIS.test(m.mois)).slice(0, 13).reverse();
  if (l.length < 2) {
    return `<section class="rg-vide carte" data-cle="rg-vide">${ic("chart-line")}<div><b>Graphiques sur 12 mois</b><p>Les graphiques se rempliront au fil des mois : il en faut au moins deux pour tracer une évolution.</p></div></section>`;
  }
  const cols = l.map((m) => ({ cle: m.mois, encours: m.jusqu_ici === true }));
  const def = Math.max(0, l.findIndex((m) => m.mois === choisiCle));
  const pt = (id) => (Number.isInteger(points[id]) ? points[id] : def);
  const v = (f) => l.map((m) => { const x = f(m); return fini(x) ? x : null; });
  const forfait = l.map((m) => m.donnees?.forfait_go).filter(fini).pop();
  const temps = v((m) => m.temp_max).concat(v((m) => m.temp_moy)).filter(fini);
  const fct = v((m) => m.fonctionnement_pct).filter(fini);
  const g = [
    graphe({ id: "temp", titre: "Température du Pi le plus chaud", icone: "thermometer", unite: " °C", d: 1, cols, forme: "lignes", choisi: pt("temp"),
      lo: temps.length ? Math.floor((Math.min(...temps) - 3) / 5) * 5 : 0, hi: temps.length ? Math.ceil((Math.max(...temps) + 3) / 5) * 5 : 1,
      series: [{ nom: "moyenne", classe: "s-accent", valeurs: v((m) => m.temp_moy) }, { nom: "pic", classe: "s-neutre", trait: true, valeurs: v((m) => m.temp_max) }] }),
    graphe({ id: "donnees", titre: "Données 4G", icone: "signal", unite: " Go", d: 1, cols, forme: "barres", choisi: pt("donnees"), lo: 0,
      series: [{ nom: "données", classe: "s-accent", valeurs: v((m) => (fini(m.donnees?.octets) ? m.donnees.octets / 1e9 : null)) }],
      reference: fini(forfait) ? { valeur: forfait, nom: `forfait ${nf(forfait)} Go` } : null,
      note: l[l.length - 1].jusqu_ici ? "Le dernier mois est en cours : sa barre, plus pâle, grandit jusqu'à la fin du mois." : "" }),
    graphe({ id: "fonctionnement", titre: "Temps de fonctionnement", icone: "power", unite: " %", d: 1, cols, forme: "lignes", choisi: pt("fonctionnement"),
      lo: fct.length ? Math.min(95, Math.floor((Math.min(...fct) - 1) / 5) * 5) : 0, hi: 100,
      series: [{ nom: "temps allumée", classe: "s-accent", valeurs: v((m) => m.fonctionnement_pct) }] }),
    graphe({ id: "sauvegardes", titre: "Sauvegardes", icone: "hard-drive-upload", unite: "", cols, forme: "barres", choisi: pt("sauvegardes"), lo: 0,
      series: [{ nom: "réussies", classe: "s-ok", valeurs: v((m) => m.sauvegardes?.reussies) }, { nom: "ratées", classe: "s-crit", valeurs: v((m) => m.sauvegardes?.ratees) }] }),
    graphe({ id: "alertes", titre: "Alertes", icone: "bell", unite: "", cols, forme: "barres", choisi: pt("alertes"), lo: 0,
      series: [{ nom: "critiques", classe: "s-crit", valeurs: v((m) => m.alertes?.crit) }, { nom: "attention", classe: "s-warn", valeurs: v((m) => m.alertes?.warn) },
        { nom: "info", classe: "s-neutre", valeurs: v((m) => m.alertes?.info) }] }),
  ];
  return `<section class="rg-grille" data-cle="rg-grille" aria-label="Graphiques sur 12 mois">${g.join("")}</section>`;
}

// ------------------------------------------------------------------------------------------------- export CSV
const RE_NOMBRE = /^-?\d+(?:[.,]\d+)?$/;
/** Une cellule sûre : jamais interprétée comme une formule, guillemets doublés, entourée si besoin.
 *  A64-12 : si TOUTE la cellule est un nombre (« -5 », « -2,5 »), elle reste un nombre, sans apostrophe. */
export function celluleCsv(v) {
  let t = v == null ? "" : typeof v === "number" ? (Number.isFinite(v) ? String(v).replace(".", ",") : "") : String(v);
  t = t.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, "");
  if (/^[=+\-@\t\r]/.test(t) && !RE_NOMBRE.test(t)) t = `'${t}`;
  return /[;"\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
}
export const ligneCsv = (cells) => cells.map(celluleCsv).join(";");

const COLONNES = [
  ["Fonctionnement (%)", (m) => m.fonctionnement_pct],
  ["Heures allumée", (m) => (fini(m.fonctionnement_s) ? Math.round(m.fonctionnement_s / 360) / 10 : null)],
  ["Redémarrages", (m) => m.redemarrages],
  ["Température moyenne (°C)", (m) => m.temp_moy],
  ["Température pic (°C)", (m) => m.temp_max],
  ["Données 4G (Go)", (m) => (fini(m.donnees?.octets) ? Math.round(m.donnees.octets / 1e7) / 100 : null)],
  ["Sauvegardes réussies", (m) => m.sauvegardes?.reussies],
  ["Sauvegardes ratées", (m) => m.sauvegardes?.ratees],
  ["Sauvegardes vérifiées", (m) => m.sauvegardes?.verifiees],
  ["Alertes critiques", (m) => m.alertes?.crit],
  ["Alertes attention", (m) => m.alertes?.warn],
  ["Alertes info", (m) => m.alertes?.info],
  ["Mises à jour de YDZ OS", (m) => m.maj_ydz],
];

/** CSV des mois (du plus ancien au plus récent). */
export function csvMois(liste) {
  const l = liste.filter((m) => m && RE_MOIS.test(m.mois)).slice().reverse();
  const tete = ["Mois", "En cours", ...COLONNES.map((c) => c[0]), "Forfait (Go)", "Apps installées", "Apps retirées", "Missions", "Tâches d'agents", "Appareils inconnus"];
  const lignes = l.map((m) => [nomMois(m.mois), m.jusqu_ici ? "oui" : "non", ...COLONNES.map((c) => c[1](m)), m.donnees?.forfait_go,
    m.apps?.installees, m.apps?.retirees, m.missions, m.taches_agents, m.inconnus]);
  return `﻿${[tete, ...lignes].map(ligneCsv).join("\r\n")}\r\n`;
}

/** CSV des semaines (du plus ancien au plus récent). */
export function csvSemaines(liste, libelle) {
  const l = liste.filter((s) => s && /^\d{4}-W\d{2}$/.test(s.semaine)).slice().reverse();
  const tete = ["Semaine", "Du", "Au", "En cours", ...COLONNES.map((c) => c[0]), "Rappels affichés", "Rappels faits", "Rappels manqués"];
  const lignes = l.map((s) => [libelle(s), s.lundi, s.dimanche, s.jusqu_ici ? "oui" : "non", ...COLONNES.map((c) => c[1](s)),
    s.rappels?.affiches, s.rappels?.faits, s.rappels?.manques]);
  return `﻿${[tete, ...lignes].map(ligneCsv).join("\r\n")}\r\n`;
}

/** Fait télécharger un texte (aucune requête : un Blob local). */
export function telecharger(nom, texte, type = "text/csv;charset=utf-8") {
  const url = URL.createObjectURL(new Blob([texte], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = nom;
  a.rel = "noopener";
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

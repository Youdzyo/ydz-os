// Rapport du mois (1.0.60) : le bilan d'un mois de la tour, et la comparaison simple avec le mois d'avant.
// Ouvert depuis l'accueil (bande du haut), la recherche (Ctrl+K), l'historique et le rapport du matin du 1er.
//
// Tout vient de GET /api/rapport : des NOMBRES et des libellés fixes calculés par le démon (aucun texte venu d'ailleurs).
// Chaque valeur est revérifiée ici (nombre fini, sinon « – ») ; le seul texte affiché du démon, le nom du mois, est échappé.
import { esc, ic } from "../outils.js";
import { vide, rendre } from "../noyau.js";
import { entete } from "../cadre.js";
import { lire } from "../api.js";

const fini = (v) => typeof v === "number" && Number.isFinite(v);
const nf = (v, d = 0) => (fini(v) ? v.toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d }) : "–");
const go = (o) => (!fini(o) ? "–" : o >= 1e9 ? `${nf(o / 1e9, 1)} Go` : `${nf(o / 1e6)} Mo`);
const RE_MOIS = /^\d{4}-(0[1-9]|1[0-2])$/;
const NOMS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
const nomCourt = (cle) => (RE_MOIS.test(cle || "") ? NOMS[Number(cle.slice(5)) - 1] : "");
const majuscule = (t) => String(t || "").replace(/^./, (c) => c.toUpperCase());

function dureeTexte(s) {
  if (!fini(s)) return "–";
  const j = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600);
  return j ? `${j} j ${h} h` : `${h} h ${Math.floor((s % 3600) / 60)} min`;
}
const pluriel = (n, un, plusieurs) => `${nf(n)} ${n > 1 ? plusieurs : un}`;

// Les tuiles : valeur principale, détail, et la valeur qu'on compare au mois d'avant (avec le sens « mieux »).
const TUILES = [
  { cle: "fonctionnement", icone: "power", nom: "Fonctionnement",
    val: (m) => (fini(m.fonctionnement_pct) ? `${nf(m.fonctionnement_pct, 1)} %` : dureeTexte(m.fonctionnement_s)),
    detail: (m) => `${dureeTexte(m.fonctionnement_s)} allumée · ${m.redemarrages ? pluriel(m.redemarrages, "redémarrage", "redémarrages") : "aucun redémarrage"}`,
    cmp: (m) => m.fonctionnement_pct, unite: " %", d: 1, mieux: "haut" },
  { cle: "temperature", icone: "thermometer", nom: "Température",
    val: (m) => (fini(m.temp_moy) ? `${nf(m.temp_moy, 1)} °C` : "–"),
    detail: (m) => `moyenne du Pi le plus chaud · pic ${fini(m.temp_max) ? `${nf(m.temp_max, 1)} °C` : "–"}`,
    cmp: (m) => m.temp_moy, unite: " °C", d: 1, mieux: "bas" },
  { cle: "donnees", icone: "signal", nom: "Données 4G",
    val: (m) => go(m.donnees?.octets),
    detail: (m) => (fini(m.donnees?.part_pct) ? `≈ ${nf(m.donnees.part_pct, 1)} % d'un forfait de ${nf(m.donnees.forfait_go)} Go` : "reçues et envoyées par la tour"),
    cmp: (m) => (fini(m.donnees?.octets) ? m.donnees.octets / 1e9 : null), unite: " Go", d: 1, mieux: "bas" },
  { cle: "sauvegardes", icone: "hard-drive-upload", nom: "Sauvegardes",
    val: (m) => nf(m.sauvegardes?.reussies),
    detail: (m) => `réussie${m.sauvegardes?.reussies > 1 ? "s" : ""} · ${pluriel(m.sauvegardes?.ratees || 0, "ratée", "ratées")} · ${pluriel(m.sauvegardes?.verifiees || 0, "vérifiée", "vérifiées")}`,
    ton: (m) => (m.sauvegardes?.ratees > 0 ? "warn" : ""), cmp: (m) => m.sauvegardes?.ratees, nomCmp: "ratées", mieux: "bas" },
  { cle: "alertes", icone: "bell", nom: "Alertes",
    val: (m) => nf((m.alertes?.crit || 0) + (m.alertes?.warn || 0) + (m.alertes?.info || 0)),
    detail: (m) => `${pluriel(m.alertes?.crit || 0, "critique", "critiques")} · ${nf(m.alertes?.warn)} attention · ${nf(m.alertes?.info)} info`,
    ton: (m) => (m.alertes?.crit > 0 ? "crit" : ""), cmp: (m) => (fini(m.alertes?.crit) ? m.alertes.crit + m.alertes.warn : null), nomCmp: "critiques et attention", mieux: "bas" },
  { cle: "maj", icone: "download", nom: "Mises à jour",
    val: (m) => nf(m.maj_ydz), detail: (m) => `de YDZ OS installée${m.maj_ydz > 1 ? "s" : ""}`, cmp: (m) => m.maj_ydz, mieux: null },
  { cle: "apps", icone: "layout-grid", nom: "Apps",
    val: (m) => `+${nf(m.apps?.installees)} · −${nf(m.apps?.retirees)}`, detail: () => "installées · retirées", cmp: (m) => m.apps?.installees, nomCmp: "installées", mieux: null },
  { cle: "agents", icone: "bot", nom: "Agents",
    val: (m) => nf(m.missions), detail: (m) => `mission${m.missions > 1 ? "s" : ""} d'équipe · ${pluriel(m.taches_agents || 0, "tâche", "tâches")}`, cmp: (m) => m.missions, nomCmp: "missions", mieux: null },
  { cle: "inconnus", icone: "shield-alert", nom: "Appareils inconnus",
    val: (m) => nf(m.inconnus), detail: (m) => `vu${m.inconnus > 1 ? "s" : ""} pour la première fois sur le réseau`,
    ton: (m) => (m.inconnus > 0 ? "warn" : ""), cmp: (m) => m.inconnus, mieux: "bas" },
];

/** « ▲ 3 de plus qu'en octobre » (mois finis) ; « octobre : 27 » (mois en cours : les totaux ne se comparent pas encore). */
function comparaison(t, m, avant) {
  if (!avant) return "";
  const a = t.cmp(avant), b = t.cmp(m);
  if (!fini(a)) return "";
  const nom = nomCourt(avant.mois);
  const qui = t.nomCmp ? ` ${t.nomCmp}` : "";
  if (m.jusqu_ici || !fini(b)) return `<p class="rm-cmp">${esc(majuscule(nom))} : ${nf(a, t.d || 0)}${t.unite || qui}</p>`;
  const ecart = Math.round((b - a) * 10 ** (t.d || 0)) / 10 ** (t.d || 0);
  if (ecart === 0) return `<p class="rm-cmp egal">${ic("minus")}<span>Comme en ${esc(nom)}</span></p>`;
  const bien = t.mieux === null ? "" : (ecart > 0) === (t.mieux === "haut") ? " mieux" : " moins-bien";
  return `<p class="rm-cmp${bien}">${ic(ecart > 0 ? "arrow-up" : "arrow-down")}<span>${nf(Math.abs(ecart), t.d || 0)}${t.unite || qui} de ${ecart > 0 ? "plus" : "moins"} qu'en ${esc(nom)}</span></p>`;
}

function tuile(t, m, avant) {
  const ton = t.ton ? t.ton(m) : "";
  return `<article class="carte rm-tuile${ton ? ` ${ton}` : ""}" data-cle="rm-${t.cle}">
    <span class="tuile-nom">${ic(t.icone)}${t.nom}</span>
    <b class="rm-valeur">${esc(t.val(m))}</b>
    <p class="rm-detail">${esc(t.detail(m))}</p>
    ${comparaison(t, m, avant)}
  </article>`;
}

function barresDonnees(liste, choisi) {
  const l = liste.slice().reverse().slice(-13);
  const vals = l.map((m) => (fini(m.donnees?.octets) ? m.donnees.octets : 0));
  if (!vals.some((v) => v > 0)) return "";
  const max = Math.max(1, ...vals);
  const W = 390, H = 96, pas = W / l.length, larg = Math.min(22, pas * 0.62);
  return `<figure class="rm-barres" data-cle="rm-barres">
    <figcaption>${ic("signal")}<span>Données 4G, mois par mois</span></figcaption>
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Données 4G des ${l.length} derniers mois">${l.map((m, i) => {
      const h = Math.max(1.5, (vals[i] / max) * (H - 6));
      return `<rect class="${m.mois === choisi ? "choisi" : ""}${m.jusqu_ici ? " encours" : ""}" x="${(i * pas + (pas - larg) / 2).toFixed(1)}" y="${(H - h).toFixed(1)}" width="${larg.toFixed(1)}" height="${h.toFixed(1)}" rx="3"><title>${esc(m.nom)} : ${esc(go(vals[i]))}</title></rect>`;
    }).join("")}</svg>
    <div class="rm-barres-axe">${l.map((m) => `<span class="${m.mois === choisi ? "choisi" : ""}">${esc(nomCourt(m.mois).slice(0, 3))}</span>`).join("")}</div>
  </figure>`;
}

const vue = {
  donnees: {},
  r: null,
  erreur: null,
  entrer(args) { if (RE_MOIS.test(args?.[0] || "")) this.donnees.mois = args[0]; },
  async charger() {
    try { this.r = await lire("/api/rapport"); this.erreur = null; } catch (e) { this.erreur = e.message; }
  },
  rendu() {
    const r = this.r;
    const tete = entete('<span class="large-seul">Rapport du mois</span><span class="etroit-seul">Rapport</span>', { retour: "#/accueil", retourEtroit: true, sous: "Le bilan de la tour, mois par mois" });
    if (!r) return `${tete}${this.erreur ? vide("chart-column", "Rapport indisponible", esc(this.erreur)) : `<div class="attente">${ic("loader-circle", "tourne")}</div>`}`;
    const liste = [r.courant, ...(Array.isArray(r.mois) ? r.mois : [])].filter((m) => m && RE_MOIS.test(m.mois));
    // par défaut : le mois en cours, sauf les premiers jours (le mois qui vient de finir est plus parlant)
    const defaut = new Date().getDate() <= 3 && liste[1] ? liste[1].mois : liste[0]?.mois;
    const choisi = liste.find((m) => m.mois === this.donnees.mois) || liste.find((m) => m.mois === defaut) || liste[0];
    const i = liste.indexOf(choisi);
    const avant = liste[i + 1] || null;
    if (!choisi) return `${tete}${vide("chart-column", "Pas encore de rapport", "Le premier bilan se remplit au fil des jours.")}`;
    const titre = majuscule(choisi.nom);
    const sous = choisi.jusqu_ici ? `jusqu'ici · ${dureeTexte(choisi.secondes)} depuis le 1er` : "mois complet";
    return `${tete}
    <nav class="rm-mois" aria-label="Choisir le mois" data-cle="rm-mois">${liste.map((m) => `<button type="button" class="puce-mois${m.mois === choisi.mois ? " actif" : ""}" data-action="rm-mois" data-mois="${esc(m.mois)}"${m.mois === choisi.mois ? ' aria-current="true"' : ""}>${m.jusqu_ici ? "Ce mois-ci" : esc(majuscule(nomCourt(m.mois)))}${!m.jusqu_ici && m.mois.slice(0, 4) !== String(new Date().getFullYear()) ? ` <small>${esc(m.mois.slice(0, 4))}</small>` : ""}</button>`).join("")}</nav>
    <section class="rm-tete carte" data-cle="rm-tete">
      <div><p class="rm-sur">${ic("chart-column")}${esc(sous)}</p><h2>${esc(titre)}</h2></div>
      <p class="rm-phrase">${fini(choisi.fonctionnement_pct) ? `La tour a tourné <b>${nf(choisi.fonctionnement_pct, 1)} %</b> du temps` : "La tour vient de commencer ce mois"}${choisi.alertes?.crit ? `, avec <b>${pluriel(choisi.alertes.crit, "alerte critique", "alertes critiques")}</b>` : ", sans alerte critique"}.${avant ? ` Comparé à ${esc(nomCourt(avant.mois))}${avant.mois.slice(0, 4) !== choisi.mois.slice(0, 4) ? ` ${esc(avant.mois.slice(0, 4))}` : ""}.` : ""}</p>
    </section>
    <section class="rm-grille" data-cle="rm-grille">${TUILES.map((t) => tuile(t, choisi, avant)).join("")}</section>
    ${barresDonnees(liste, choisi.mois)}
    <p class="note-fine rm-note">${ic("info")}Compté par la tour elle-même, au fil du mois : 12 mois gardés. Fonctionnement : le temps où YDZ tournait. Données 4G : ce qui passe par la tour (réseau local compris s'il passe par la même interface) ; la part du forfait est approchée quand ta période ne commence pas le 1er.</p>`;
  },
  actions: {
    "rm-mois"({ mois }) { if (RE_MOIS.test(mois || "")) { this.donnees.mois = mois; rendre(); } },
  },
};
export default vue;

/** Le bloc du rapport du matin le 1er du mois (aperçu porté par /api/etat). Lignes non échappées : esc au rendu. */
export function lignesRapportMatin(e) {
  const r = e?.rapport;
  const m = r?.apercu;
  if (!r?.pret || !m || !RE_MOIS.test(m.mois)) return null;
  const l = [];
  if (fini(m.fonctionnement_pct)) l.push(`Fonctionnement : ${nf(m.fonctionnement_pct, 1)} %${m.redemarrages ? ` · ${pluriel(m.redemarrages, "redémarrage", "redémarrages")}` : ""}`);
  if (fini(m.sauvegardes?.reussies)) l.push(`Sauvegardes : ${nf(m.sauvegardes.reussies)} réussie${m.sauvegardes.reussies > 1 ? "s" : ""}${m.sauvegardes.ratees ? `, ${nf(m.sauvegardes.ratees)} ratée${m.sauvegardes.ratees > 1 ? "s" : ""}` : ""}`);
  if (fini(m.alertes?.crit)) l.push(`Alertes : ${nf(m.alertes.crit)} critique${m.alertes.crit > 1 ? "s" : ""}, ${nf(m.alertes.warn)} attention`);
  if (fini(m.donnees?.octets)) l.push(`Données 4G : ${go(m.donnees.octets)}${fini(m.donnees.part_pct) ? ` (≈ ${nf(m.donnees.part_pct, 1)} % du forfait)` : ""}`);
  return { titre: `Rapport de ${nomCourt(m.mois)}`, lignes: l, mois: m.mois };
}

// Rapports (1.0.60, 1.0.64) : le bilan de la tour, mois par mois et semaine par semaine.
// Ouvert depuis l'accueil (bande du haut), la recherche (Ctrl+K), l'historique et le rapport du matin (1er du mois, lundi).
//
//   #/rapport                 le mois (par défaut le mois en cours, le mois fini les 3 premiers jours)
//   #/rapport/AAAA-MM         un mois choisi
//   #/rapport/semaine         la semaine (par défaut la semaine en cours ; le lundi et le mardi, la semaine finie)
//   #/rapport/semaine/AAAA-Www
//
// Tout vient de GET /api/rapport et GET /api/rapport/semaine : des NOMBRES et des libellés fixes calculés par le démon
// (aucun texte venu d'ailleurs). Chaque valeur est revérifiée ici (nombre fini, sinon « – ») ; les seuls textes affichés
// venus du démon (nom du mois, clés) sont échappés.
//
// 1.0.64 : comparaison avec le même mois de l'an dernier (seulement s'il est gardé : jamais de zéro trompeur),
// graphiques sur 12 mois (graphes-rapport.js), vue d'impression A4 (« Enregistrer en PDF » : l'impression du
// navigateur ; pas sur l'écran de la tour, qui n'a pas d'imprimante), export CSV fait ici, sans requête.
import { esc, ic } from "../outils.js";
import { S, vide, rendre, toast } from "../noyau.js";
import { entete } from "../cadre.js";
import { lire, session } from "../api.js";
import { temps, dureeJeu } from "../jeux.js";                                   // 1.0.70
import { graphesMois, csvMois, csvSemaines, telecharger, nomMois } from "../graphes-rapport.js";

const fini = (v) => typeof v === "number" && Number.isFinite(v);
const nf = (v, d = 0) => (fini(v) ? v.toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d }) : "–");
const go = (o) => (!fini(o) ? "–" : o >= 1e9 ? `${nf(o / 1e9, 1)} Go` : `${nf(o / 1e6)} Mo`);
const RE_MOIS = /^\d{4}-(0[1-9]|1[0-2])$/;
const RE_SEMAINE = /^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$/;
const RE_DATE = /^\d{4}-\d{2}-\d{2}$/;
const NOMS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
const nomCourt = (cle) => (RE_MOIS.test(cle || "") ? NOMS[Number(cle.slice(5)) - 1] : "");
const majuscule = (t) => String(t || "").replace(/^./, (c) => c.toUpperCase());
const RELIRE_MS = 60000;

function dureeTexte(s) {
  if (!fini(s)) return "–";
  const j = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600);
  return j ? `${j} j ${h} h` : `${h} h ${Math.floor((s % 3600) / 60)} min`;
}
/** 1.0.70 : qui a joué cette semaine sur le serveur Minecraft (rien si personne). */
function jeuSemaine(l) {
  const j = temps((Array.isArray(l) ? l : []).map((x) => ({ nom: x?.nom, j7: x?.s }))).filter((x) => x.j7 > 0);
  return j.length ? `<section class="carte bloc" data-cle="rm-jeux"><h2 class="bloc-titre">${ic("gamepad-2")}Sur le serveur Minecraft</h2><ul class="ju-noms">${j.map((x) => `<li><b>${esc(x.nom)}</b><span>${dureeJeu(x.j7)}</span></li>`).join("")}</ul></section>` : "";
}
const pluriel = (n, un, plusieurs) => `${nf(n)} ${n > 1 ? plusieurs : un}`;

/** « 7 décembre » depuis « 2026-12-07 ». */
function jourTexte(iso, annee = false) {
  if (!RE_DATE.test(iso || "")) return "";
  const [a, m, j] = iso.split("-").map(Number);
  return `${j === 1 ? "1er" : j} ${NOMS[m - 1]}${annee ? ` ${a}` : ""}`;
}
/** « du 7 au 13 décembre 2026 », « du 28 décembre 2026 au 3 janvier 2027 ». */
export function libelleSemaine(s) {
  if (!s || !RE_DATE.test(s.lundi || "") || !RE_DATE.test(s.dimanche || "")) return "";
  const [a1, m1] = s.lundi.split("-"), [a2, m2] = s.dimanche.split("-");
  if (a1 !== a2) return `du ${jourTexte(s.lundi, true)} au ${jourTexte(s.dimanche, true)}`;
  if (m1 !== m2) return `du ${jourTexte(s.lundi)} au ${jourTexte(s.dimanche, true)}`;
  return `du ${Number(s.lundi.slice(8)) === 1 ? "1er" : Number(s.lundi.slice(8))} au ${jourTexte(s.dimanche, true)}`;
}

/** L'écran de la tour (kiosque sans imprimante) : pas de bouton « Enregistrer en PDF ». */
function surLaTour() {
  if (S.affichage) return true;
  if (session.demo) return new URLSearchParams(location.search).get("ecran_tour") === "1";
  return Boolean(session.auth?.local);
}

// Les tuiles : valeur principale, détail, et la valeur qu'on compare (avec le sens « mieux »).
const T_FCT = { cle: "fonctionnement", icone: "power", nom: "Fonctionnement",
  val: (m) => (fini(m.fonctionnement_pct) ? `${nf(m.fonctionnement_pct, 1)} %` : dureeTexte(m.fonctionnement_s)),
  detail: (m) => `${dureeTexte(m.fonctionnement_s)} allumée · ${m.redemarrages ? pluriel(m.redemarrages, "redémarrage", "redémarrages") : "aucun redémarrage"}`,
  cmp: (m) => m.fonctionnement_pct, unite: " %", d: 1, mieux: "haut" };
const T_TEMP = { cle: "temperature", icone: "thermometer", nom: "Température",
  val: (m) => (fini(m.temp_moy) ? `${nf(m.temp_moy, 1)} °C` : "–"),
  detail: (m) => `moyenne du Pi le plus chaud · pic ${fini(m.temp_max) ? `${nf(m.temp_max, 1)} °C` : "–"}`,
  cmp: (m) => m.temp_moy, unite: " °C", d: 1, mieux: "bas" };
const T_DONNEES = { cle: "donnees", icone: "signal", nom: "Données 4G",
  val: (m) => go(m.donnees?.octets),
  detail: (m) => (fini(m.donnees?.part_pct) ? `≈ ${nf(m.donnees.part_pct, 1)} % d'un forfait de ${nf(m.donnees.forfait_go)} Go` : "reçues et envoyées par la tour"),
  cmp: (m) => (fini(m.donnees?.octets) ? m.donnees.octets / 1e9 : null), unite: " Go", d: 1, mieux: "bas" };
const T_SAUV = { cle: "sauvegardes", icone: "hard-drive-upload", nom: "Sauvegardes",
  val: (m) => nf(m.sauvegardes?.reussies),
  detail: (m) => `réussie${m.sauvegardes?.reussies > 1 ? "s" : ""} · ${pluriel(m.sauvegardes?.ratees || 0, "ratée", "ratées")} · ${pluriel(m.sauvegardes?.verifiees || 0, "vérifiée", "vérifiées")}`,
  ton: (m) => (m.sauvegardes?.ratees > 0 ? "warn" : ""), cmp: (m) => m.sauvegardes?.ratees, nomCmp: "ratées", mieux: "bas" };
const T_ALERTES = { cle: "alertes", icone: "bell", nom: "Alertes",
  val: (m) => nf((m.alertes?.crit || 0) + (m.alertes?.warn || 0) + (m.alertes?.info || 0)),
  detail: (m) => `${pluriel(m.alertes?.crit || 0, "critique", "critiques")} · ${nf(m.alertes?.warn)} attention · ${nf(m.alertes?.info)} info`,
  ton: (m) => (m.alertes?.crit > 0 ? "crit" : ""), cmp: (m) => (fini(m.alertes?.crit) ? m.alertes.crit + m.alertes.warn : null), nomCmp: "critiques et attention", mieux: "bas" };
const T_MAJ = { cle: "maj", icone: "download", nom: "Mises à jour",
  val: (m) => nf(m.maj_ydz), detail: (m) => `de YDZ OS installée${m.maj_ydz > 1 ? "s" : ""}`, cmp: (m) => m.maj_ydz, mieux: null };
const TUILES = [T_FCT, T_TEMP, T_DONNEES, T_SAUV, T_ALERTES, T_MAJ,
  { cle: "apps", icone: "layout-grid", nom: "Apps",
    val: (m) => `+${nf(m.apps?.installees)} · −${nf(m.apps?.retirees)}`, detail: () => "installées · retirées", cmp: (m) => m.apps?.installees, nomCmp: "installées", mieux: null },
  { cle: "agents", icone: "bot", nom: "Agents",
    val: (m) => nf(m.missions), detail: (m) => `mission${m.missions > 1 ? "s" : ""} d'équipe · ${pluriel(m.taches_agents || 0, "tâche", "tâches")}`, cmp: (m) => m.missions, nomCmp: "missions", mieux: null },
  { cle: "inconnus", icone: "shield-alert", nom: "Appareils inconnus",
    val: (m) => nf(m.inconnus), detail: (m) => `vu${m.inconnus > 1 ? "s" : ""} pour la première fois sur le réseau`,
    ton: (m) => (m.inconnus > 0 ? "warn" : ""), cmp: (m) => m.inconnus, mieux: "bas" },
];
// 1.0.64 : rapport de la semaine (plus court) ; données 4G sans part du forfait (le forfait est mensuel)
const TUILES_SEMAINE = [T_FCT, T_TEMP,
  { ...T_DONNEES, detail: () => "reçues et envoyées par la tour cette semaine" },
  T_SAUV, T_ALERTES, T_MAJ,
  { cle: "rappels", icone: "list-todo", nom: "Rappels",
    val: (m) => `${nf(m.rappels?.faits)} / ${nf(m.rappels?.affiches)}`,
    detail: (m) => `faits · ${pluriel(m.rappels?.manques || 0, "manqué", "manqués")}`,
    ton: (m) => (m.rappels?.manques > 0 ? "warn" : ""), cmp: (m) => m.rappels?.manques, nomCmp: "manqués", mieux: "bas" },
];

/** Une ligne de comparaison avec une période `avant` nommée `nom` (« octobre », « décembre 2025 », « la semaine d'avant »).
 *  Période en cours : les totaux ne se comparent pas encore, on montre la valeur d'avant. */
function ligneCmp(t, m, avant, nom, prefixe = "") {
  if (!avant) return "";
  const a = t.cmp(avant), b = t.cmp(m);
  if (!fini(a)) return "";
  const qui = (n) => (t.nomCmp ? ` ${n > 1 ? t.nomCmp : t.nomCmp.replace(/s\b/g, "")}` : "");   // « 1 ratée », « 2 ratées »
  const c = prefixe ? ` rm-cmp-an` : "";
  if (m.jusqu_ici || !fini(b)) return `<p class="rm-cmp${c}">${prefixe ? ic("history") : ""}<span>${esc(majuscule(nom))} : ${nf(a, t.d || 0)}${t.unite || qui(a)}</span></p>`;
  const ecart = Math.round((b - a) * 10 ** (t.d || 0)) / 10 ** (t.d || 0);
  if (ecart === 0) return `<p class="rm-cmp egal${c}">${ic("minus")}<span>Comme ${esc(nom.startsWith("la ") ? nom : `en ${nom}`)}</span></p>`;
  const bien = t.mieux === null ? "" : (ecart > 0) === (t.mieux === "haut") ? " mieux" : " moins-bien";
  return `<p class="rm-cmp${bien}${c}">${ic(ecart > 0 ? "arrow-up" : "arrow-down")}<span>${nf(Math.abs(ecart), t.d || 0)}${t.unite || qui(Math.abs(ecart))} de ${ecart > 0 ? "plus" : "moins"} ${esc(nom.startsWith("la ") ? `que ${nom}` : `qu'en ${nom}`)}</span></p>`;
}

function tuile(t, m, comparaisons) {
  const ton = t.ton ? t.ton(m) : "";
  return `<article class="carte rm-tuile${ton ? ` ${ton}` : ""}" data-cle="rm-${t.cle}">
    <span class="tuile-nom">${ic(t.icone)}${t.nom}</span>
    <b class="rm-valeur">${esc(t.val(m))}</b>
    <p class="rm-detail">${esc(t.detail(m))}</p>
    ${comparaisons.map(([avant, nom, an]) => ligneCmp(t, m, avant, nom, an ? "an" : "")).join("")}
  </article>`;
}

const teteImpression = (titre) => `<header class="rm-impr-tete" aria-hidden="true"><b>YDZ OS · ${esc(S.etat?.labo?.nom || "Home Pi Lab")}</b><span>${esc(titre)}</span><small>Imprimé le ${esc(new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }))}</small></header>`;

const vue = {
  donnees: { onglet: "mois", points: {} },
  r: null, rs: null, erreur: null, luM: 0, luS: 0,
  entrer(args) {
    if (args?.[0] === "semaine") {
      this.donnees.onglet = "semaine";
      if (RE_SEMAINE.test(args[1] || "")) this.donnees.semaine = args[1];
    } else {
      this.donnees.onglet = "mois";
      if (RE_MOIS.test(args?.[0] || "")) this.donnees.mois = args[0];
    }
  },
  async charger() {
    // relu au plus une fois par minute : les cumuls ne bougent qu'une fois par minute dans le démon
    try {
      if (this.donnees.onglet === "semaine") {
        if (!this.rs || Date.now() - this.luS > RELIRE_MS) { this.rs = await lire("/api/rapport/semaine"); this.luS = Date.now(); }
      } else if (!this.r || Date.now() - this.luM > RELIRE_MS) { this.r = await lire("/api/rapport"); this.luM = Date.now(); }
      this.erreur = null;
    } catch (e) { this.erreur = e.message; }
  },
  barreActions() {
    return `<div class="rm-actions" data-cle="rm-actions">
      ${surLaTour() ? "" : `<button type="button" class="btn" data-action="rm-imprimer" aria-label="Enregistrer en PDF">${ic("printer")}<span class="large-seul">Enregistrer en PDF</span><span class="etroit-seul">PDF</span></button>`}
      <button type="button" class="btn" data-action="rm-csv" aria-label="Exporter les chiffres (CSV)">${ic("file-text")}<span class="large-seul">Exporter les chiffres (CSV)</span><span class="etroit-seul">CSV</span></button>
    </div>`;
  },
  onglets() {
    const o = this.donnees.onglet;
    return `<div class="rm-onglets" data-cle="rm-onglets">
      <div class="segments" role="tablist" aria-label="Période du rapport">
        <a role="tab" class="${o === "mois" ? "actif" : ""}" href="#/rapport"${o === "mois" ? ' aria-selected="true"' : ""}>Mois</a>
        <a role="tab" class="${o === "semaine" ? "actif" : ""}" href="#/rapport/semaine"${o === "semaine" ? ' aria-selected="true"' : ""}>Semaine</a>
      </div>
      <a class="btn discret" href="#/alertes" data-cle="rm-alertes" aria-label="Journal des alertes">${ic("bell")}<span class="large-seul">Journal des alertes</span><span class="etroit-seul">Alertes</span></a>
    </div>`;
  },
  rendu() {
    const sem = this.donnees.onglet === "semaine";
    const tete = entete('<span class="large-seul">Rapports</span><span class="etroit-seul">Rapports</span>', { retour: "#/accueil", retourEtroit: true,
      sous: sem ? "Le bilan de la tour, semaine par semaine" : "Le bilan de la tour, mois par mois" });
    const r = sem ? this.rs : this.r;
    if (!r) return `${tete}${this.onglets()}${this.erreur ? vide("chart-column", "Rapport indisponible", esc(this.erreur)) : `<div class="attente">${ic("loader-circle", "tourne")}</div>`}`;
    return `${tete}${this.onglets()}${sem ? this.renduSemaine(r) : this.renduMois(r)}`;
  },
  listeMois() {
    const r = this.r;
    return [r.courant, ...(Array.isArray(r.mois) ? r.mois : [])].filter((m) => m && RE_MOIS.test(m.mois));
  },
  renduMois(r) {
    const liste = this.listeMois();
    // par défaut : le mois en cours, sauf les premiers jours (le mois qui vient de finir est plus parlant)
    const defaut = new Date().getDate() <= 3 && liste[1] ? liste[1].mois : liste[0]?.mois;
    const choisi = liste.find((m) => m.mois === this.donnees.mois) || liste.find((m) => m.mois === defaut) || liste[0];
    if (!choisi) return vide("chart-column", "Pas encore de rapport", "Le premier bilan se remplit au fil des jours.");
    const i = liste.indexOf(choisi);
    const avant = liste[i + 1] || null;
    const an = choisi.an_dernier && RE_MOIS.test(choisi.an_dernier.mois) ? choisi.an_dernier : null;
    const nomAvant = avant ? `${nomCourt(avant.mois)}${avant.mois.slice(0, 4) !== choisi.mois.slice(0, 4) ? ` ${avant.mois.slice(0, 4)}` : ""}` : "";
    const nomAn = an ? nomMois(an.mois) : "";
    const titre = majuscule(choisi.nom);
    const sous = choisi.jusqu_ici ? `jusqu'ici · ${dureeTexte(choisi.secondes)} depuis le 1er` : "mois complet";
    const cmp = [[avant, nomAvant, false], [an, nomAn, true]];
    return `
    <nav class="rm-mois" aria-label="Choisir le mois" data-cle="rm-mois">${liste.map((m) => `<button type="button" class="puce-mois${m.mois === choisi.mois ? " actif" : ""}" data-action="rm-mois" data-mois="${esc(m.mois)}"${m.mois === choisi.mois ? ' aria-current="true"' : ""}>${m.jusqu_ici ? "Ce mois-ci" : esc(majuscule(nomCourt(m.mois)))}${!m.jusqu_ici && m.mois.slice(0, 4) !== String(new Date().getFullYear()) ? ` <small>${esc(m.mois.slice(0, 4))}</small>` : ""}</button>`).join("")}</nav>
    ${this.barreActions()}
    <div class="rm-imprimable" data-cle="rm-imprimable-mois">
      ${teteImpression(`Rapport de ${titre}`)}
      <section class="rm-tete carte" data-cle="rm-tete">
        <div><p class="rm-sur">${ic("chart-column")}${esc(sous)}</p><h2>${esc(titre)}</h2></div>
        <p class="rm-phrase">${fini(choisi.fonctionnement_pct) ? `La tour a tourné <b>${nf(choisi.fonctionnement_pct, 1)} %</b> du temps` : "La tour vient de commencer ce mois"}${choisi.alertes?.crit ? `, avec <b>${pluriel(choisi.alertes.crit, "alerte critique", "alertes critiques")}</b>` : ", sans alerte critique"}.${avant ? ` Comparé à ${esc(nomAvant)}${an ? ` et à ${esc(nomAn)}` : ""}.` : an ? ` Comparé à ${esc(nomAn)}.` : ""}</p>
      </section>
      <section class="rm-grille" data-cle="rm-grille">${TUILES.map((t) => tuile(t, choisi, cmp)).join("")}</section>
      <h3 class="rm-section">${ic("chart-line")}Sur 12 mois</h3>
      ${graphesMois(liste, this.donnees.points, choisi.mois)}
      <p class="note-fine rm-note">${ic("info")}Compté par la tour elle-même, au fil du mois : 13 mois gardés (le 13e sert à comparer avec le même mois de l'an dernier, quand il existe). Fonctionnement : le temps où YDZ tournait. Données 4G : ce qui passe par la tour (réseau local compris s'il passe par la même interface) ; la part du forfait est approchée quand ta période ne commence pas le 1er.</p>
    </div>`;
  },
  renduSemaine(r) {
    const liste = [r.courante, ...(Array.isArray(r.semaines) ? r.semaines : [])].filter((s) => s && RE_SEMAINE.test(s.semaine));
    const jour = new Date().getDay();
    const defaut = (jour === 1 || jour === 2) && liste[1] ? liste[1].semaine : liste[0]?.semaine;
    const choisi = liste.find((s) => s.semaine === this.donnees.semaine) || liste.find((s) => s.semaine === defaut) || liste[0];
    if (!choisi) return vide("chart-column", "Pas encore de rapport", "Le premier bilan de la semaine se remplit au fil des jours.");
    const i = liste.indexOf(choisi);
    const avant = liste[i + 1] || null;
    const lib = libelleSemaine(choisi);
    const titre = choisi.jusqu_ici ? "Cette semaine" : `Semaine du ${jourTexte(choisi.lundi)}`;
    const sous = choisi.jusqu_ici ? `jusqu'ici · ${dureeTexte(choisi.secondes)} depuis lundi` : "semaine complète";
    return `
    <nav class="rm-mois" aria-label="Choisir la semaine" data-cle="rm-semaines">${liste.map((s) => `<button type="button" class="puce-mois${s.semaine === choisi.semaine ? " actif" : ""}" data-action="rm-semaine" data-semaine="${esc(s.semaine)}"${s.semaine === choisi.semaine ? ' aria-current="true"' : ""}>${s.jusqu_ici ? "Cette semaine" : esc(jourTexte(s.lundi))}</button>`).join("")}</nav>
    ${this.barreActions()}
    <div class="rm-imprimable" data-cle="rm-imprimable-semaine">
      ${teteImpression(`Rapport de la semaine ${lib}`)}
      <section class="rm-tete carte" data-cle="rm-tete-semaine">
        <div><p class="rm-sur">${ic("calendar")}${esc(sous)}</p><h2>${esc(titre)}</h2><p class="rm-dates">${esc(majuscule(lib))}</p></div>
        <p class="rm-phrase">${fini(choisi.fonctionnement_pct) ? `La tour a tourné <b>${nf(choisi.fonctionnement_pct, 1)} %</b> du temps` : "La semaine vient de commencer"}${choisi.alertes?.crit ? `, avec <b>${pluriel(choisi.alertes.crit, "alerte critique", "alertes critiques")}</b>` : ", sans alerte critique"}.${avant ? " Comparé à la semaine d'avant." : ""}</p>
      </section>
      <section class="rm-grille" data-cle="rm-grille-semaine">${TUILES_SEMAINE.map((t) => tuile(t, choisi, [[avant, "la semaine d'avant", false]])).join("")}</section>
      ${jeuSemaine(choisi.jeux)}
      <p class="note-fine rm-note">${ic("info")}Semaine du lundi 00:00 au dimanche 23:59, à l'heure de la tour : 8 semaines gardées. Le rapport de la semaine finie est prêt le lundi à 8 h. Rappels : affichés, touchés « Fait », ou manqués (affichés, puis remplacés par l'échéance suivante sans « Fait »). Un rappel passé pendant que la tour était éteinte n'est pas compté.</p>
    </div>`;
  },
  actions: {
    "rm-mois"({ mois }) { if (RE_MOIS.test(mois || "")) { this.donnees.mois = mois; this.donnees.points = {}; rendre(); } },
    "rm-semaine"({ semaine }) { if (RE_SEMAINE.test(semaine || "")) { this.donnees.semaine = semaine; rendre(); } },
    "rg-point"({ g, i }) {
      if (!/^[a-z]{1,20}$/.test(g || "") || !/^\d{1,2}$/.test(i || "")) return;
      this.donnees.points = { ...this.donnees.points, [g]: Number(i) };
      rendre();
    },
    "rm-imprimer"() {
      if (surLaTour()) return;
      window.print();
    },
    "rm-csv"() {
      const auj = new Date().toISOString().slice(0, 10);
      if (this.donnees.onglet === "semaine") {
        if (!this.rs) return;
        const l = [this.rs.courante, ...(this.rs.semaines || [])].filter(Boolean);
        telecharger(`ydz-rapport-semaines-${auj}.csv`, csvSemaines(l, libelleSemaine));
      } else {
        if (!this.r) return;
        telecharger(`ydz-rapport-mois-${auj}.csv`, csvMois(this.listeMois()));
      }
      toast("Chiffres exportés (fichier CSV).", "ok");
    },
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

/** 1.0.64 : le bloc du rapport du matin le lundi (semaine écoulée, comparée à celle d'avant). Lignes non échappées. */
export function lignesSemaineMatin(e) {
  const r = e?.rapport_semaine;
  const m = r?.apercu;
  if (!r?.pret || !m || !RE_SEMAINE.test(m.semaine || "")) return null;
  const a = r.avant && RE_SEMAINE.test(r.avant.semaine || "") ? r.avant : null;
  const ecart = (b, x, d = 0, u = "") => {
    if (!a || !fini(b) || !fini(x)) return "";
    const v = Math.round((b - x) * 10 ** d) / 10 ** d;
    return v === 0 ? " (comme la semaine d'avant)" : ` (${v > 0 ? "+" : "−"}${nf(Math.abs(v), d)}${u})`;
  };
  const l = [];
  if (fini(m.fonctionnement_pct)) l.push(`Fonctionnement : ${nf(m.fonctionnement_pct, 1)} %${ecart(m.fonctionnement_pct, a?.fonctionnement_pct, 1, " pt")}`);
  if (fini(m.temp_moy)) l.push(`Température : ${nf(m.temp_moy, 1)} °C en moyenne, pic ${nf(m.temp_max, 1)} °C`);
  if (fini(m.sauvegardes?.reussies)) l.push(`Sauvegardes : ${nf(m.sauvegardes.reussies)} réussie${m.sauvegardes.reussies > 1 ? "s" : ""}${m.sauvegardes.ratees ? `, ${nf(m.sauvegardes.ratees)} ratée${m.sauvegardes.ratees > 1 ? "s" : ""}` : ""}`);
  if (fini(m.alertes?.crit)) l.push(`Alertes : ${nf(m.alertes.crit)} critique${m.alertes.crit > 1 ? "s" : ""}, ${nf(m.alertes.warn)} attention${ecart(m.alertes.crit + m.alertes.warn, a ? a.alertes?.crit + a.alertes?.warn : null)}`);
  if (fini(m.donnees?.octets)) l.push(`Données 4G : ${go(m.donnees.octets)}`);
  if (fini(m.rappels?.affiches) && m.rappels.affiches > 0) l.push(`Rappels : ${nf(m.rappels.faits)} faits sur ${nf(m.rappels.affiches)}${m.rappels.manques ? `, ${nf(m.rappels.manques)} manqué${m.rappels.manques > 1 ? "s" : ""}` : ""}`);
  return { titre: "Rapport de la semaine", sous: libelleSemaine(m), lignes: l, semaine: m.semaine };
}

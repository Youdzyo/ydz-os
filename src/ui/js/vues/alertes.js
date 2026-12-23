// Journal des alertes (1.0.64) : les alertes passées de la tour, filtrables, page par page.
// Ouvert depuis l'Historique, les Rapports et la recherche (Ctrl+K). Route : #/alertes.
//
// Tout le filtrage est fait par le démon (GET /api/alertes, niveau « lecture ») : type (liste tirée de notifs.TYPES),
// gravité, période, recherche de texte (sous-chaîne, jamais une expression régulière), limite et décalage bornés.
// Chaque texte venu du démon est échappé ici (esc) : une alerte au texte hostile s'affiche comme du texte.
import { esc, ic } from "../outils.js";
import { vide, rendre, champ } from "../noyau.js";
import { entete } from "../cadre.js";
import { lire } from "../api.js";

const PAR_PAGE = 25;
const RELIRE_MS = 30000;
const GRAVITES = [["tout", "Toutes"], ["crit", "Critiques"], ["warn", "Attention"], ["info", "Info"]];
const PERIODES = [["jour", "Aujourd'hui"], ["7j", "7 jours"], ["30j", "30 jours"], ["tout", "90 jours"]];   // « tout » : 90 jours gardés
const NIVEAU = { crit: ["octagon-alert", "critique"], warn: ["triangle-alert", "attention"], info: ["info", "info"], ok: ["circle-check", "retour à la normale"] };
const MODES = { cinema: "Cinéma", travail: "Travail" };
const RE_ID = /^[a-z_]{1,24}$/;

function quand(t) {
  const d = new Date(t * 1000), auj = new Date();
  const hier = new Date(); hier.setDate(hier.getDate() - 1);
  const h = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === auj.toDateString()) return `Aujourd'hui ${h}`;
  if (d.toDateString() === hier.toDateString()) return `Hier ${h}`;
  return `${d.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" })} ${h}`;
}

const vue = {
  donnees: { type: "tout", gravite: "tout", periode: "7j", q: "", page: 0 },
  r: null, erreur: null, cle: null, cleErreur: null, enVol: null, lu: 0, minuterie: null, qLu: "",
  requete() {
    const d = this.donnees;
    const q = String(d.q || "").slice(0, 60);
    return `/api/alertes?type=${encodeURIComponent(d.type)}&gravite=${encodeURIComponent(d.gravite)}&periode=${encodeURIComponent(d.periode)}`
      + `&q=${encodeURIComponent(q)}&limite=${PAR_PAGE}&decalage=${d.page * PAR_PAGE}`;
  },
  /** main.js appelle charger(arguments de la route) toutes les 5 s : seul `true` force la relecture. */
  async charger(force) {
    const cle = this.requete();
    const qDemande = String(this.donnees.q || "");
    // `cleErreur` : la dernière requête ratée. Elle n'est pas refaite avant 30 s (sauf bouton « Réessayer » ou filtre changé)
    if (force !== true && Date.now() - this.lu < RELIRE_MS && ((this.cle === cle && this.r) || this.cleErreur === cle)) return;
    if (this.enVol === cle) return;                  // la même demande est déjà partie : sa réponse servira
    this.enVol = cle;
    try {
      const r = await lire(cle);
      if (cle !== this.requete()) return;            // un filtre a changé pendant la lecture : la suivante compte
      this.r = r; this.cle = cle; this.cleErreur = null; this.lu = Date.now(); this.erreur = null; this.qLu = qDemande;
    } catch (e) {
      if (cle !== this.requete()) return;
      // A64-08 : une recherche ratée est notée comme essayée (qLu) : rendu() ne la relance pas en boucle
      this.erreur = e.message; this.cle = null; this.cleErreur = cle; this.lu = Date.now(); this.qLu = qDemande;
    } finally { if (this.enVol === cle) this.enVol = null; }
  },
  relire() {
    clearTimeout(this.minuterie);
    this.minuterie = setTimeout(() => { this.minuterie = null; this.charger(true).then(rendre); }, 250);
  },
  rendu() {
    const d = this.donnees;
    // la recherche est relue un quart de seconde après la dernière touche
    if ((this.r || this.erreur) && String(d.q || "") !== String(this.qLu ?? "") && !this.minuterie && this.enVol !== this.requete()) {
      this.donnees.page = 0;
      this.relire();
    }
    const r = this.r;
    const types = Array.isArray(r?.types) ? r.types.filter((t) => t && RE_ID.test(t.id || "")) : [];
    const nomType = (id) => types.find((t) => t.id === id)?.nom || "Autre";
    const tete = entete("Journal des alertes", { retour: "#/historique", sous: "Les alertes passées de la tour (500 gardées, 90 jours)",
      droite: `<a class="btn discret hg-rapport" href="#/rapport" data-cle="al-rapport">${ic("chart-column")}<span>Rapports</span></a>` });
    const filtres = `<section class="al-filtres carte" data-cle="al-filtres" aria-label="Filtres">
      <div class="al-recherche">${ic("search")}${champ("q", d.q || "", { placeholder: "Chercher dans les alertes…", label: "Chercher dans le texte des alertes", rendre: true, max: 60 })}</div>
      <label class="al-type"><span>Type</span><select class="champ" data-fin="al-type" aria-label="Type d'alerte">
        <option value="tout"${d.type === "tout" ? " selected" : ""}>Tous les types</option>
        ${types.map((t) => `<option value="${esc(t.id)}"${d.type === t.id ? " selected" : ""}>${esc(t.nom)}</option>`).join("")}
        <option value="autre"${d.type === "autre" ? " selected" : ""}>Autre (Internet, agenda, modes…)</option>
      </select></label>
      <div class="segments al-seg" role="group" aria-label="Gravité">${GRAVITES.map(([v, n]) => `<button type="button" class="${d.gravite === v ? "actif" : ""}" data-action="al-gravite" data-v="${v}" aria-pressed="${d.gravite === v}">${n}</button>`).join("")}</div>
      <div class="segments al-seg" role="group" aria-label="Période">${PERIODES.map(([v, n]) => `<button type="button" class="${d.periode === v ? "actif" : ""}" data-action="al-periode" data-v="${v}" aria-pressed="${d.periode === v}">${n}</button>`).join("")}</div>
    </section>`;
    // lecture ratée : le message et « Réessayer » à la place de la liste (l'ancienne ne correspond plus aux filtres)
    if (this.erreur) return `${tete}${filtres}<section class="al-erreur" role="alert" data-cle="al-erreur">${vide("bell", "Journal indisponible", esc(this.erreur))}
      <button type="button" class="btn" data-action="al-reessayer">${ic("refresh-cw")}<span>Réessayer</span></button></section>`;
    if (!r) return `${tete}${filtres}<div class="attente">${ic("loader-circle", "tourne")}</div>`;
    const l = Array.isArray(r.entrees) ? r.entrees : [];
    const total = Number.isInteger(r.total) ? r.total : l.length;
    const debut = Number.isInteger(r.decalage) ? r.decalage : 0;
    const filtre = d.type !== "tout" || d.gravite !== "tout" || d.q;
    const liste = l.length ? `<ol class="al-liste carte" data-cle="al-liste">${l.map((e) => {
      const n = NIVEAU[e.niveau] || NIVEAU.info;
      return `<li class="al-ligne ${esc(e.niveau)}">
        <span class="al-icone" aria-hidden="true">${ic(n[0])}</span>
        <div class="al-corps">
          <p class="al-texte">${esc(e.texte)}</p>
          <p class="al-meta"><time>${esc(quand(e.t))}</time><span class="al-puce">${esc(nomType(e.type))}</span><span class="visuel-cache">gravité ${esc(n[1])}</span>${MODES[e.mode] ? `<span class="al-mode">${ic("moon")}mise en attente (${esc(MODES[e.mode])})</span>` : ""}</p>
        </div>
      </li>`;
    }).join("")}</ol>` : vide("bell-off", filtre ? "Rien ne correspond" : "Aucune alerte", filtre ? "Change la recherche ou les filtres pour voir d'autres alertes." : "Aucune alerte sur cette période : tout est calme.");
    const pages = total > PAR_PAGE ? `<nav class="al-pages" aria-label="Pages" data-cle="al-pages">
      <button type="button" class="btn" data-action="al-page" data-p="-1"${debut === 0 ? " disabled" : ""}>${ic("chevron-left")}<span>Plus récentes</span></button>
      <span>${debut + 1}–${Math.min(total, debut + l.length)} sur ${total}</span>
      <button type="button" class="btn" data-action="al-page" data-p="1"${debut + PAR_PAGE >= total || debut + PAR_PAGE > 500 ? " disabled" : ""}><span>Plus anciennes</span>${ic("chevron-right")}</button>
    </nav>` : "";
    return `${tete}${filtres}
      <p class="al-compte" aria-live="polite" data-cle="al-compte">${total === 0 ? "Aucune alerte" : `${total} alerte${total > 1 ? "s" : ""}`}</p>
      ${liste}${pages}
      <p class="note-fine">${ic("info")}Gardé par le Pi principal dans un fichier à part (500 alertes, 90 jours), écrit au plus une fois par minute. Une alerte retenue par le mode Cinéma ou Travail y figure à sa vraie heure.</p>`;
  },
  actions: {
    "al-gravite"({ v }) { if (GRAVITES.some((g) => g[0] === v)) { this.donnees.gravite = v; this.donnees.page = 0; this.relire(); rendre(); } },
    "al-periode"({ v }) { if (PERIODES.some((p) => p[0] === v)) { this.donnees.periode = v; this.donnees.page = 0; this.relire(); rendre(); } },
    "al-type"({ valeur }) { if (valeur === "tout" || RE_ID.test(valeur || "")) { this.donnees.type = valeur; this.donnees.page = 0; this.relire(); } },
    "al-reessayer"() { this.relire(); },
    "al-page"({ p }) {
      const n = Math.max(0, Math.min(20, this.donnees.page + (p === "1" ? 1 : -1)));
      if (n !== this.donnees.page) { this.donnees.page = n; this.relire(); }
    },
  },
};
export default vue;

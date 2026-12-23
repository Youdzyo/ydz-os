// Santé (1.0.66) : « Tout vérifier », alimentation, disques, fiche matériel, agenda de la tour, journal du service.
// Ouvert depuis l'accueil (bande du haut, fiche d'un Pi), les réglages et la recherche (Ctrl+K).
//
//   #/sante            le Pi principal     #/sante/pi/<nom>   un autre Pi
//   #/sante/agenda     « Ce que la tour va faire »
//   #/sante/journal    le journal du service (code demandé)
//
// Tout ce qui vient du démon (phrases, noms d'apps, lignes de journal, noms de rappels) passe par esc() ; les nombres sont
// revérifiés, les états et les genres pris dans des tables fermées. Le journal n'est lu que sur demande, jamais en continu.
import { esc, ic, octets, memoire, duree } from "../outils.js";
import { S, NOM, btn, vide, rendre, toast, tenter, ouvrir, confirmer, enteteDialogue, jauge } from "../noyau.js";
import { entete, tachesEnCours } from "../cadre.js";
import { lire, agir, session } from "../api.js";
import { telecharger } from "../graphes-rapport.js";

const RELIRE_MS = 15000;
const OUBLI_MS = 120000;      // écran de la tour : ce qui a demandé le code disparaît après 2 minutes sans toucher (A66-14)
const fini = (v) => typeof v === "number" && Number.isFinite(v);
const nf = (v, d = 0) => (fini(v) ? v.toLocaleString("fr-FR", { maximumFractionDigits: d }) : "–");
const dans = (table, cle, defaut) => (typeof cle === "string" && Object.hasOwn(table, cle) ? table[cle] : defaut);
const liste = (v) => (Array.isArray(v) ? v : []);
const objet = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
const RE_NOEUD = /^[a-z0-9-]{1,32}$/;
const pl = (n, un, plusieurs) => `${nf(n)} ${n > 1 ? plusieurs : un}`;

const ETATS = { probleme: ["circle-x", "crit", "problème"], surveiller: ["triangle-alert", "warn", "à surveiller"], non_verifie: ["circle-help", "", "non vérifié"],
  info: ["info", "", "pour info"], ok: ["circle-check", "ok", "bon"] };
const ORDRE = ["probleme", "surveiller", "non_verifie", "info", "ok"];
const GENRES = { sauvegarde: "hard-drive-upload", verification: "shield-check", installation: "download", recherche: "refresh-cw", debit: "gauge", rapport: "chart-column",
  reveil: "bell-ring", minuteur: "timer", rappel: "list-todo", mission: "bot", mode: "moon", anniversaire: "cake", resume: "bell", donnees: "signal", stockage: "hard-drive", integrite: "shield-check", paquets: "package", jeu: "gamepad-2", routine: "workflow", pc: "laptop" };
const PAGES = /^(sante|apps|reseau|agents|quotidien(\/[a-z]{1,12})?|jeux(\/[a-z]{1,12})?|routines(\/[a-z]{1,12})?|rapport(\/semaine)?|reglages\/[a-z-]{1,24})$/;

function quand(t, avecJour = true) {
  if (!fini(t) || t <= 0) return "–";
  const d = new Date(t * 1000), auj = new Date();
  const h = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  const ecart = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date(auj).setHours(0, 0, 0, 0)) / 86400000);
  if (!avecJour || ecart === 0) return avecJour ? `aujourd'hui ${h}` : h;
  if (ecart === -1) return `hier ${h}`;
  if (ecart === 1) return `demain ${h}`;
  return `${d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" })} ${h}`;
}
const dateCourte = (t) => (fini(t) && t > 0 ? new Date(t * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }) : null);
const ligne = (k, v) => (v == null || v === "" ? "" : `<div><dt>${k}</dt><dd>${v}</dd></div>`);
const surLaTour = () => Boolean(session.auth?.local) && !(session.demo && new URLSearchParams(location.search).get("ecran_tour") !== "1");

/** Sur l'écran de la tour seulement : `fn` après 2 minutes sans toucher. Rend de quoi l'annuler. */
function apresOubli(fn) {
  if (!session.auth?.local) return () => {};
  let t = null;
  const arreter = () => { clearTimeout(t); document.removeEventListener("pointerdown", relancer, true); document.removeEventListener("keydown", relancer, true); };
  const relancer = () => { clearTimeout(t); t = setTimeout(() => { arreter(); fn(); }, OUBLI_MS); };
  document.addEventListener("pointerdown", relancer, true);
  document.addEventListener("keydown", relancer, true);
  relancer();
  return arreter;
}
/** Un dialogue qui se ferme tout seul sur l'écran de la tour. */
export function ouvrirPrive(d) {
  let arreter = () => {};
  const dlg = ouvrir({ ...d, surFermer: () => arreter() });
  arreter = apresOubli(() => dlg.fermer());
  return dlg;
}

// ------------------------------------------------------------------------------------------------ diagnostic
function ligneControle(r) {
  const e = dans(ETATS, r.etat, ETATS.non_verifie);
  return `<li class="${e[1]}" data-cle="sc-${esc(r.id)}" data-etat="${esc(r.etat)}">${ic(e[0])}<div>
    <b>${esc(r.nom)}</b><span class="visuel-cache">, ${e[2]}</span>
    <small>${esc(r.phrase)}</small>
    ${r.conseil ? `<p>${esc(r.conseil)}</p>` : ""}
    ${liste(r.details).length > 1 ? `<ul class="sa-details">${liste(r.details).map((d) => `<li>${esc(d?.nom)} : ${esc(d?.detail)}</li>`).join("")}</ul>` : ""}
  </div></li>`;
}

function blocDiagnostic(vue) {
  const d = vue.diag;
  const enCours = Boolean(d?.en_cours);
  const res = liste(d?.resultats).filter((r) => r && typeof r === "object");
  const n = (e) => res.filter((r) => r.etat === e).length;
  const tries = ORDRE.flatMap((e) => res.filter((r) => r.etat === e));
  const aVoir = tries.filter((r) => r.etat !== "ok");
  const bons = tries.filter((r) => r.etat === "ok");
  const pb = n("probleme"), sv = n("surveiller");
  const pret = !enCours && d?.fin && res.length > 0;
  const ton = pb ? "crit" : sv ? "warn" : "ok";
  const titre = enCours ? "Vérification en cours…" : !pret ? "Tout vérifier d'un coup" : pb ? pl(pb, "problème trouvé", "problèmes trouvés") : sv ? pl(sv, "point à surveiller", "points à surveiller") : "Tout va bien";
  const sous = enCours ? (d.etape ? `${esc(d.etape)} (${nf(liste(d.resultats).length + 1)} sur ${nf(d.sur)})` : "Démarrage…")
    : pret ? `Vérifié ${esc(quand(d.fin))} · ${pl(bons.length, "point bon", "points bons")}${sv && pb ? ` · ${nf(sv)} à surveiller` : ""}${n("non_verifie") ? ` · ${pl(n("non_verifie"), "non vérifié", "non vérifiés")}` : ""}`
      : "Heure, Internet, disques, courant, température, apps, sauvegarde… Une vingtaine de points, moins d'une minute.";
  return `<section class="carte bloc sa-diag ${pret ? ton : ""}" data-cle="sa-diag">
    <div class="sa-diag-tete">
      <span class="grand-icone ${pret ? ton : ""}">${enCours ? ic("loader-circle", "tourne") : ic(pret ? (pb ? "circle-x" : sv ? "triangle-alert" : "circle-check") : "heart-pulse")}</span>
      <div class="sa-diag-textes" aria-live="polite"><h2>${titre}</h2><p>${sous}</p></div>
      <div class="actions">
        ${btn("sa-lancer", enCours ? "En cours" : pret ? "Revérifier" : "Tout vérifier", { icone: "heart-pulse", classe: "plein", off: enCours })}
        ${pret ? btn("sa-fichier", "Télécharger le fichier de diagnostic", { icone: "download" }) : ""}
      </div>
    </div>
    ${enCours && vue.suiviRate ? `<div class="bandeau warn sa-rate" data-cle="sa-rate">${ic("triangle-alert")}<span>Le Pi ne répond plus : ${esc(vue.suiviRate)}</span>${btn("sa-reessayer", "Réessayer", { icone: "refresh-cw" })}</div>` : ""}
    ${enCours ? jauge(d.sur ? (liste(d.resultats).length / d.sur) * 100 : 0, "accent") : ""}
    ${aVoir.length && !enCours ? `<ul class="controles" data-cle="sa-avoir">${aVoir.map(ligneControle).join("")}</ul>` : ""}
    ${bons.length && !enCours ? `<button type="button" class="sa-plier" data-action="sa-bons" aria-expanded="${vue.donnees.bons}">${ic("circle-check")}<span>${pl(bons.length, "point bon", "points bons")}</span>${ic(vue.donnees.bons ? "chevron-down" : "chevron-right", "pale")}</button>
      ${vue.donnees.bons ? `<ul class="controles" data-cle="sa-bons">${bons.map(ligneControle).join("")}</ul>` : ""}` : ""}
  </section>`;
}

// ------------------------------------------------------------------------------------------------ cartes
function carteAlimentation(a) {
  a = objet(a);
  if (a.connu !== true) return `<section class="carte bloc" data-cle="sa-alim"><h3 class="bloc-titre">${ic("zap")}Alimentation</h3><p class="note-fine">${ic("info")}Ce Pi ne donne pas l'état de son alimentation.</p></section>`;
  const [ton, icone, texte] = a.sous_tension ? ["crit", "zap", "Manque de courant en ce moment"] : a.deja_sous_tension ? ["warn", "triangle-alert", "A manqué de courant depuis le démarrage"]
    : a.chaleur ? ["warn", "thermometer", "Bridé par la chaleur"] : ["ok", "circle-check", "Le courant est suffisant"];
  return `<section class="carte bloc" data-cle="sa-alim"><h3 class="bloc-titre">${ic("zap")}Alimentation</h3>
    <p class="sa-verdict ${ton}">${ic(icone)}<span>${texte}</span></p>
    <dl class="fiche compacte">
      ${ligne("Épisodes vus", a.episodes ? `<b>${nf(a.episodes)}</b>` : a.deja_sous_tension ? "aucun : c'était à un moment inconnu" : "aucun")}
      ${ligne("Dernier épisode", a.dernier ? esc(quand(a.dernier)) : null)}
      ${ligne("Tension à l'entrée", fini(a.tension) ? `${a.tension.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} V` : null)}
      ${ligne("Chaleur", a.chaleur ? "ralentit en ce moment" : a.deja_chaleur ? "a ralenti depuis le démarrage" : "aucun ralentissement")}
    </dl>
    ${a.sous_tension || a.deja_sous_tension ? `<p class="bandeau warn">${ic("lightbulb")}Vérifie l'alimentation 5 V 5 A et son câble : court, assez gros, bien serré. Un disque USB gourmand peut aussi suffire à faire baisser le courant.</p>` : ""}
  </section>`;
}

function unDisque(d) {
  const u = fini(d.usure_pct) ? d.usure_pct : null;
  const souci = d.lecture_seule ? ["crit", "en lecture seule"] : d.sain === false ? ["crit", "annonce une panne"] : d.erreurs > 0 ? ["warn", pl(d.erreurs, "erreur en 24 h", "erreurs en 24 h")]
    : u >= 80 ? ["warn", "très usé"] : ["ok", "en bon état"];
  const infos = [d.genre_nom, d.modele && d.modele !== d.nom ? d.modele : null, fini(d.taille) ? octets(d.taille) : null, fini(d.temp) ? `${nf(d.temp)} °C` : null].filter(Boolean).map(esc).join(" · ");
  return `<li class="sa-disque" data-cle="sa-dq-${esc(d.id)}">
    <div class="sa-disque-tete"><b>${esc(d.nom)}</b><span class="pastille ${souci[0]}"><i></i>${souci[1]}</span></div>
    <small>${infos}</small>
    <div class="sa-usure"><span>Usure${u != null && d.usure_estimee ? " estimée" : ""}</span>${u == null ? `<em>${esc(d.usure_note || "non disponible")}</em>` : `${jauge(u, u >= 95 ? "crit" : u >= 80 ? "warn" : "ok")}<b>${nf(u)} %</b>`}</div>
  </li>`;
}

function carteStockage(st, n) {
  st = objet(st);
  const ds = liste(st.disques).filter((d) => d && typeof d === "object").slice(0, 12);
  const e = objet(st.essai), enCours = tachesEnCours().some((t) => t.type === "essai_ecriture" && t.noeud === n);
  const attente = fini(st.essai_attente_s) ? st.essai_attente_s : 0;
  return `<section class="carte bloc" data-cle="sa-stockage"><h3 class="bloc-titre">${ic("hard-drive")}Santé des disques</h3>
    ${ds.length ? `<ul class="sa-disques">${ds.map(unDisque).join("")}</ul>` : `<p class="note-fine">${ic("info")}Pas encore contrôlés : la tour regarde ses disques quelques minutes après son démarrage, puis chaque heure.</p>`}
    ${ds.length && st.erreurs_lues === false ? `<p class="note-fine">${ic("info")}Le journal du système n'a pas pu être lu : les erreurs ne sont pas comptées.</p>` : ""}
    <div class="sa-essai">
      <div><b>Vitesse d'écriture</b><small>${fini(e.mo_s) ? `<span class="sa-${dans({ ok: "ok", warn: "warn", err: "crit" }, e.niveau, "")}">${nf(e.mo_s, 1)} Mo/s</span> : ${esc(e.texte)} (${esc(quand(e.t))})` : "Écrit 16 Mo sur le disque du système, puis les efface."}</small></div>
      ${btn("sa-essai", enCours ? "Essai…" : "Essayer", { icone: "gauge", off: enCours || attente > 0, titre: "Essayer la vitesse d'écriture" })}
    </div>
    ${attente > 0 && !enCours ? `<p class="note-fine">${ic("clock")}Un essai par heure au plus : prochain possible dans ${nf(Math.max(1, Math.ceil(attente / 60)))} min.</p>` : ""}
  </section>`;
}

function cartePaquets(p, m, n) {
  p = objet(p); m = objet(m);
  const enCours = tachesEnCours().some((t) => t.type === "paquets" && t.noeud === n);
  const vieilles = fini(p.listes) && Date.now() / 1000 - p.listes > 14 * 86400;
  return `<section class="carte bloc" data-cle="sa-paquets"><h3 class="bloc-titre">${ic("package")}Mises à jour du système</h3>
    ${fini(p.nb) ? `<p class="sa-verdict ${p.securite ? "warn" : "ok"}">${ic(p.nb ? "package" : "circle-check")}<span>${p.nb ? `${pl(p.nb, "mise à jour en attente", "mises à jour en attente")}${p.securite ? `, dont ${nf(p.securite)} de sécurité` : ""}` : "Rien en attente"}</span></p>`
      : `<p class="note-fine">${ic("info")}Pas encore comptées : une fois par jour, sans Internet.</p>`}
    ${m.redemarrage_requis ? `<p class="bandeau warn">${ic("rotate-cw")}Un redémarrage est nécessaire pour finir une mise à jour.</p>` : ""}
    <dl class="fiche compacte">${ligne("Compté", p.t ? esc(quand(p.t)) : null)}${ligne("D'après les listes du", p.listes ? esc(dateCourte(p.listes)) : null)}</dl>
    ${vieilles ? `<p class="note-fine">${ic("info")}Ces listes ont plus de deux semaines : il y a peut-être d'autres mises à jour.</p>` : ""}
    ${p.nb && liste(p.noms).length ? `<button type="button" class="sa-plier" data-action="sa-noms" aria-expanded="${vue.donnees.noms}">${ic("list-todo")}<span>Voir les noms</span>${ic(vue.donnees.noms ? "chevron-down" : "chevron-right", "pale")}</button>${vue.donnees.noms ? `<p class="sa-noms">${liste(p.noms).slice(0, 40).map(esc).join(", ")}${p.nb > liste(p.noms).length ? "…" : ""}</p>` : ""}` : ""}
    ${p.nb ? `<div class="sa-commande"><small>Pour les installer toi-même, dans le Terminal :</small><code>${esc(p.commande)}</code></div>` : ""}
    <div class="actions">${btn("sa-paquets", enCours ? "Compte en cours…" : "Recompter", { icone: "refresh-cw", off: enCours })}</div>
  </section>`;
}

function carteMateriel(m, dem, integ) {
  m = objet(m); dem = objet(dem); integ = objet(integ);
  const fw = [m.firmware_date ? esc(dateCourte(m.firmware_date)) : null, m.firmware_version ? `<small class="fin">${esc(m.firmware_version)}</small>` : null].filter(Boolean).join(" ");
  const fic = { ok: ["ok", "intacts"], modifie: ["crit", `${pl(integ.nb, "changé", "changés")} depuis l'installation`], unites: ["warn", `${pl(integ.unites, "réglage de service changé", "réglages de service changés")}`], reference: ["ok", "notés, à comparer demain"], refaite: ["warn", "liste de référence refaite"] };
  const f = dans(fic, integ.etat, null);
  return `<section class="carte bloc" data-cle="sa-materiel"><h3 class="bloc-titre">${ic("cpu")}Fiche du Pi</h3>
    <dl class="fiche compacte">
      ${ligne("Modèle", esc(m.modele || "–"))}
      ${ligne("Mémoire", memoire(m.memoire))}
      ${ligne("Révision", m.revision ? `<span class="fin">${esc(m.revision)}</span>` : null)}
      ${ligne("Numéro de série", m.serie ? esc(m.serie) : null)}
      ${ligne("Système", esc(m.systeme || "–"))}
      ${ligne("Image d'origine", m.image ? esc(m.image) : null)}
      ${ligne("Noyau", esc(m.noyau || "–"))}
      ${ligne("Micrologiciel", fw || null)}
      ${ligne("Bloc d'alimentation", fini(m.alim_annoncee_ma) ? `annonce ${nf(m.alim_annoncee_ma / 1000, 1)} A` : null)}
      ${ligne("Allumé depuis", duree(m.allume_s))}
      ${ligne("Fichiers de YDZ OS", f ? `<span class="sa-${f[0]}">${f[1]}</span>` : "contrôle à venir")}
    </dl>
    ${dem.texte ? `<p class="note-fine">${ic("power")}${esc(dem.texte)}</p>` : ""}
    ${integ.etat === "modifie" || integ.etat === "unites" ? `<p class="bandeau ${integ.etat === "modifie" ? "crit" : "warn"}">${ic("file-search")}${integ.etat === "modifie" ? "Des fichiers du système ont changé depuis l'installation." : "Un réglage de service a changé depuis l'installation."} Si c'est toi, dis-le depuis la liste.</p>
      <div class="actions">${btn("sa-integrite", "Voir la liste", { icone: "file-search" })}</div>` : ""}
  </section>`;
}

// ------------------------------------------------------------------------------------------------ agenda
function uneTache(t, avecDate) {
  const page = typeof t.page === "string" && PAGES.test(t.page) ? t.page : null;
  const corps = `<span class="sa-ag-heure">${t.quand ? esc(quand(t.quand, false)) : ic("circle-dashed")}</span>
    <span class="sa-ag-icone">${ic(dans(GENRES, t.genre, "clock"))}</span>
    <span class="sa-ag-textes"><b>${esc(t.nom)}</b><small>${[avecDate, t.detail].filter(Boolean).map(esc).join(" · ")}</small></span>${page ? ic("chevron-right", "pale") : ""}`;
  return `<li>${page ? `<a class="sa-ag-ligne" href="#/${page}">${corps}</a>` : `<div class="sa-ag-ligne">${corps}</div>`}</li>`;
}

function pageAgenda(a, erreur) {
  if (!a) return erreur ? vide("calendar", "Agenda indisponible", esc(erreur)) : `<div class="attente">${ic("loader-circle", "tourne")}</div>`;
  const l = liste(a.taches).filter((t) => t && fini(t.quand)).slice(0, 60);
  const nuit = l.filter((t) => t.nuit), autres = l.filter((t) => !t.nuit);
  const groupes = [];
  for (const t of autres) {
    const d = new Date(t.quand * 1000);
    const cle = d.toDateString();
    const nom = cle === new Date().toDateString() ? "Aujourd'hui" : cle === new Date(Date.now() + 86400000).toDateString() ? "Demain" : d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
    let g = groupes.find((x) => x.cle === cle);
    if (!g) groupes.push(g = { cle, nom, l: [] });
    g.l.push(t);
  }
  const sans = liste(a.sans_heure).filter((t) => t && typeof t === "object");
  const n = objet(a.nuit);
  return `
    <section class="carte bloc sa-nuit" data-cle="sa-nuit"><h3 class="bloc-titre">${ic("moon")}Cette nuit</h3>
      ${nuit.length ? `<ol class="sa-agenda">${nuit.map((t) => uneTache(t)).join("")}</ol>` : `<p class="note-fine">${ic("moon")}Rien de prévu cette nuit : la tour se repose.</p>`}
      ${fini(n.debut) ? `<p class="note-fine">${ic("info")}De ${esc(quand(n.debut, false))} à ${esc(quand(n.fin, false))}, à l'heure de la tour.</p>` : ""}
    </section>
    ${sans.length ? `<section class="carte bloc" data-cle="sa-sans"><h3 class="bloc-titre">${ic("circle-dashed")}Sans heure fixe</h3><ol class="sa-agenda">${sans.map((t) => uneTache({ ...t, quand: null })).join("")}</ol></section>` : ""}
    ${groupes.map((g) => `<section class="carte bloc" data-cle="sa-j-${esc(g.cle)}"><h3 class="bloc-titre">${ic("calendar")}${esc(g.nom)}</h3><ol class="sa-agenda">${g.l.map((t) => uneTache(t)).join("")}</ol></section>`).join("")}
    ${!l.length && !sans.length ? vide("calendar", "Rien de prévu", "Aucune tâche automatique n'est planifiée pour l'instant.") : ""}
    ${liste(a.illisibles).length ? `<p class="note-fine">${ic("triangle-alert")}Une partie de l'agenda n'a pas pu être lue.</p>` : ""}`;
}

// ------------------------------------------------------------------------------------------------ journal
const SERVICES = [["ydzd", "Service principal"], ["ecran", "Écran"], ["terminal", "Terminal"], ["maj", "Mises à jour"]];
const GRAVITES = [["tout", "Tout"], ["attention", "Attention"], ["erreurs", "Erreurs"]];
function pageJournal(vue) {
  const d = vue.donnees, r = vue.journal;
  const lignes = liste(r?.lignes).filter((l) => l && typeof l.texte === "string").slice(-300);
  const boots = liste(r?.demarrages).filter((b) => b && fini(b.debut)).slice(0, 10);
  const change = r && (r.service !== d.service || r.gravite !== d.gravite);
  return `<section class="carte bloc" data-cle="sa-jr-filtres">
      <div class="sa-filtres"><div class="segments" role="group" aria-label="Service">${SERVICES.map(([v, n]) => `<button type="button" class="${d.service === v ? "actif" : ""}" data-action="sa-service" data-v="${v}" aria-pressed="${d.service === v}">${n}</button>`).join("")}</div>
      <div class="segments" role="group" aria-label="Gravité">${GRAVITES.map(([v, n]) => `<button type="button" class="${d.gravite === v ? "actif" : ""}" data-action="sa-gravite" data-v="${v}" aria-pressed="${d.gravite === v}">${n}</button>`).join("")}</div>
      ${btn("sa-lire", r && !change ? "Relire" : "Lire le journal", { icone: r ? "refresh-cw" : "scroll-text", classe: "plein" })}</div>
      <p class="note-fine">${ic("lock")}Le code PIN est demandé : un journal peut contenir des choses privées. Les secrets reconnus sont masqués, mais ce masquage n'est qu'un filet : relis le journal avant de le partager.</p>
    </section>
    ${!r ? vide("scroll-text", "Le journal est fermé", "Choisis un service, puis « Lire le journal ».") : `
      <section class="carte bloc${change ? " sa-perime" : ""}" data-cle="sa-jr"><h3 class="bloc-titre">${ic("scroll-text")}${esc(SERVICES.find((s) => s[0] === r.service)?.[1] || "Journal")}<small>lu ${esc(quand(r.lu))}</small></h3>
      ${r.note ? `<p class="bandeau">${ic("info")}${esc(r.note)}</p>` : ""}
      ${lignes.length ? `<ol class="sa-journal" data-cle="sa-journal" tabindex="0" aria-label="Lignes du journal">${lignes.map((l) => `<li class="${dans({ erreur: "crit", attention: "warn" }, l.niveau, "")}"><time>${l.t ? esc(new Date(l.t * 1000).toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" })) : ""}</time><span>${esc(l.texte)}</span></li>`).join("")}</ol>` : r.note ? "" : `<p class="note-fine">${ic("circle-check")}Aucune ligne de cette gravité.</p>`}
      ${r.coupe ? `<p class="note-fine">${ic("info")}Seules les lignes les plus récentes sont montrées (300 au plus).</p>` : ""}</section>
      ${boots.length ? `<section class="carte bloc" data-cle="sa-boots"><h3 class="bloc-titre">${ic("power")}Derniers démarrages</h3><ol class="sa-boots">${boots.map((b) => `<li><span>${esc(quand(b.debut))}</span><small>${b.actuel ? "en cours" : `jusqu'à ${esc(quand(b.fin))} (${esc(duree(b.fin - b.debut))})`}</small></li>`).join("")}</ol></section>` : ""}`}`;
}

// ------------------------------------------------------------------------------------------------ dialogues
function montrerFichier(f, noeud) {
  const tour = surLaTour();
  ouvrirPrive({
    classe: "large",
    rendu: () => `${enteteDialogue("Fichier de diagnostic", { icone: "file-text", sous: tour ? "Pour l'envoyer, ouvre cette page sur ton téléphone ou ton PC." : "Téléchargé. Envoie-le à ton assistant : voici exactement ce qu'il contient." })}
      <div class="dlg-corps"><pre class="journal sa-fichier" data-cle="sa-fichier" tabindex="0">${esc(f.texte)}</pre></div>
      <footer class="dlg-pied">${tour ? "" : btn("sa-json", "Version JSON", { icone: "code", classe: "discret" })}${btn("fermer", "Fermer", { classe: "plein" })}</footer>`,
    actions: {
      async "sa-json"() {
        const j = await tenter(() => lire(`/api/sante/fichier?noeud=${encodeURIComponent(noeud)}&format=json`));
        if (j?.texte) telecharger(nomFichier(j.nom, "json"), j.texte, "application/json;charset=utf-8");
      },
    },
  });
}
const nomFichier = (nom, ext) => (/^diagnostic-ydz-[0-9-]{8,16}\.(txt|json)$/.test(nom || "") ? nom : `diagnostic-ydz.${ext}`);

function montrerIntegrite(r, noeud, apres) {
  const bloc = (titre, l) => (liste(l).length ? `<h3 class="intertitre">${titre} (${nf(l.length)})</h3><ul class="sa-fichiers">${l.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "");
  const nb = (r.nb || 0) + (r.unites || 0);
  const d = ouvrirPrive({
    classe: "large",
    rendu: () => `${enteteDialogue("Fichiers de YDZ OS", { icone: "file-search", sous: `${pl(nb, "différence", "différences")} depuis l'installation de la version ${esc(r.version || "en place")}` })}
      <div class="dlg-corps">${bloc("Modifiés", r.modifies)}${bloc("Ajoutés", r.ajoutes)}${bloc("Disparus", r.disparus)}
        ${nb ? "" : `<p class="bandeau ok">${ic("circle-check")}Plus aucune différence.</p>`}
        <p class="note-fine sa-aide">${ic("info")}${r.unites ? "« systemd: » : un réglage de service. " : ""}Si tu reconnais ces changements, « J'ai fait ce changement » les note comme normaux. Sinon, installer la prochaine version remet les bons fichiers.</p></div>
      <footer class="dlg-pied">${nb && r.sig ? btn("sa-accepter", "J'ai fait ce changement", { icone: "check" }) : ""}${btn("fermer", "Fermer", { classe: "plein" })}</footer>`,
    actions: {
      async "sa-accepter"() {
        if (!(await confirmer({ titre: "Ces changements viennent de toi ?", texte: "Les fichiers de la liste seront considérés comme normaux. Le code PIN est demandé, et l'action est notée au journal d'activité.", libelle: "Oui, c'est moi" }))) return;
        if (!(await tenter(() => agir("/api/sante/integrite/accepter", { noeud, sig: r.sig })))) return;
        d.fermer();
        toast("C'est noté : ces fichiers sont la nouvelle référence.", "ok");
        apres();
      },
    },
  });
}

// ------------------------------------------------------------------------------------------------ la vue
const vue = {
  donnees: { onglet: "sante", noeud: null, bons: false, noms: false, service: "ydzd", gravite: "tout" },
  s: null, diag: null, agenda: null, journal: null, erreur: null, lu: 0, luAg: 0, minuterie: null, suiviRate: null, finOubli: null,
  noeud() { return this.donnees.noeud || S.etat?.hub || "forge"; },
  entrer(args) {
    const o = args?.[0];
    this.donnees.onglet = o === "agenda" || o === "journal" ? o : "sante";
    const n = o === "pi" && RE_NOEUD.test(args[1] || "") ? args[1] : null;
    if (this.donnees.onglet === "sante" && n !== this.donnees.noeud) { this.donnees.noeud = n; this.oublier(); }
    this.lu = this.luAg = 0;
  },
  oublier() { this.s = this.diag = this.erreur = this.suiviRate = null; this.lu = 0; clearTimeout(this.minuterie); this.minuterie = null; },
  sortir() { clearTimeout(this.minuterie); this.minuterie = null; this.oublierJournal(); },      // le journal ne reste pas en mémoire
  oublierJournal() { this.finOubli?.(); this.finOubli = null; this.journal = null; },
  async charger() {
    const o = this.donnees.onglet;
    if (o === "journal") return;
    if (o === "agenda") {
      if (this.agenda && Date.now() - this.luAg < RELIRE_MS) return;
      try { this.agenda = await lire("/api/sante/agenda"); this.luAg = Date.now(); this.erreur = null; } catch (e) { this.erreur = e.message; }
      return;
    }
    if (this.s && Date.now() - this.lu < RELIRE_MS) return;
    if (this.suiviRate) return;                        // le Pi ne répondait plus : on attend « Réessayer »
    const n = this.noeud(), q = `?noeud=${encodeURIComponent(n)}`;
    try {
      const [s, d] = await Promise.all([lire(`/api/sante${q}`), lire(`/api/sante/diagnostic${q}`)]);
      if (n !== this.noeud()) return;
      this.s = s; this.diag = d; this.lu = Date.now(); this.erreur = null;
      if (d.en_cours) this.suivre();
    } catch (e) { if (n === this.noeud()) this.erreur = e.message; }
  },
  /** Pendant un diagnostic : relu chaque seconde, puis la page entière une fois fini. Un échec arrête tout : message et
   *  « Réessayer » (jamais une relecture sans fin d'un Pi éteint). */
  suivre() {
    if (this.minuterie) return;
    const n = this.noeud();
    this.minuterie = setTimeout(async () => {
      this.minuterie = null;
      if (S.route.vue !== "sante" || n !== this.noeud()) return;
      try { this.diag = await lire(`/api/sante/diagnostic?noeud=${encodeURIComponent(n)}`); } catch (e) { this.suiviRate = e.message || "pas de réponse"; rendre(); return; }
      if (this.diag?.en_cours) this.suivre(); else { this.lu = 0; await this.charger(); }
      rendre();
    }, 1000);
  },
  onglets() {
    const o = this.donnees.onglet;
    return `<div class="rm-onglets sa-onglets" data-cle="sa-onglets"><div class="segments" role="tablist" aria-label="Santé">
      ${[["sante", "#/sante", "Santé"], ["agenda", "#/sante/agenda", "Agenda"], ["journal", "#/sante/journal", "Journal"]].map(([id, h, n]) => `<a role="tab" class="${o === id ? "actif" : ""}" href="${h}"${o === id ? ' aria-selected="true"' : ""}>${n}</a>`).join("")}
    </div></div>`;
  },
  rendu() {
    const o = this.donnees.onglet;
    const tete = entete(o === "agenda" ? '<span class="large-seul">Ce que la tour va faire</span><span class="etroit-seul">Agenda</span>' : o === "journal" ? '<span class="large-seul">Journal du service</span><span class="etroit-seul">Journal</span>' : "Santé", { retour: "#/accueil", retourEtroit: true,
      sous: o === "agenda" ? "Ses prochaines tâches automatiques" : o === "journal" ? "Ce que YDZ OS a noté récemment" : "Tout vérifier, le courant, les disques, le matériel" });
    if (o === "agenda") return `${tete}${this.onglets()}<div class="sa-colonne" data-cle="sa-page-agenda">${pageAgenda(this.agenda, this.erreur)}</div>`;
    if (o === "journal") return `${tete}${this.onglets()}<div class="sa-colonne" data-cle="sa-page-journal">${pageJournal(this)}</div>`;
    const n = this.noeud();
    const pis = (S.etat?.noeuds || []).filter((x) => x.connu);
    const choix = pis.length > 1 ? `<nav class="rm-mois" aria-label="Choisir le Pi" data-cle="sa-pis">${pis.map((x) => `<a class="puce-mois${x.nom === n ? " actif" : ""}" href="${x.nom === S.etat.hub ? "#/sante" : `#/sante/pi/${esc(x.nom)}`}"${x.nom === n ? ' aria-current="true"' : ""}>${NOM(x.nom)}</a>`).join("")}</nav>` : "";
    const s = this.s;
    if (!s) return `${tete}${this.onglets()}${choix}${this.erreur ? vide("heart-pulse", "Santé indisponible", esc(this.erreur)) : `<div class="attente">${ic("loader-circle", "tourne")}</div>`}`;
    return `${tete}${this.onglets()}${choix}${blocDiagnostic(this)}
      <div class="sa-grille" data-cle="sa-grille"><div class="sa-col">${carteAlimentation(s.alimentation)}${carteStockage(s.stockage, n)}</div><div class="sa-col">${carteMateriel(s.materiel, s.demarrage, s.integrite)}${cartePaquets(s.paquets, s.materiel, n)}</div></div>`;
  },
  async lireJournal() {
    const r = await tenter(() => lire(`/api/sante/journal?service=${encodeURIComponent(this.donnees.service)}&gravite=${encodeURIComponent(this.donnees.gravite)}`));
    if (!r) return;
    this.oublierJournal();
    this.journal = r;
    this.finOubli = apresOubli(() => { this.oublierJournal(); rendre(); });
    rendre();
    requestAnimationFrame(() => requestAnimationFrame(() => { const l = document.querySelector(".sa-journal"); if (l) l.scrollTop = l.scrollHeight; }));
  },
  actions: {
    async "sa-lancer"() {
      const r = await tenter(() => agir("/api/sante/diagnostic", { noeud: this.noeud() }));
      if (r) { this.suiviRate = null; this.diag = r; this.suivre(); }
    },
    async "sa-reessayer"() { this.suiviRate = null; this.lu = 0; await this.charger(); if (this.erreur) { this.suiviRate = this.erreur; this.erreur = null; } },
    "sa-bons"() { this.donnees.bons = !this.donnees.bons; },
    "sa-noms"() { this.donnees.noms = !this.donnees.noms; },
    async "sa-fichier"() {
      const n = this.noeud();
      const f = await tenter(() => lire(`/api/sante/fichier?noeud=${encodeURIComponent(n)}`));
      if (!f?.texte) return;
      if (!surLaTour()) telecharger(nomFichier(f.nom, "txt"), f.texte, "text/plain;charset=utf-8");
      montrerFichier(f, n);
    },
    async "sa-essai"() { if (await tenter(() => agir("/api/sante/essai-ecriture", { noeud: this.noeud() }))) { this.lu = 0; toast("Essai lancé : quelques secondes."); } },
    async "sa-paquets"() {
      const r = await tenter(() => agir("/api/sante/paquets", { noeud: this.noeud() }));
      if (r?.cache) toast("Compté il y a moins d'une heure : le nombre affiché est à jour.");
      if (r) this.lu = 0;
    },
    async "sa-integrite"() { const r = await tenter(() => lire(`/api/sante/integrite?noeud=${encodeURIComponent(this.noeud())}`)); if (r) montrerIntegrite(r, this.noeud(), () => { this.lu = 0; this.charger().then(rendre); }); },
    "sa-service"({ v }) { return this.filtrer("service", SERVICES, v); },
    "sa-gravite"({ v }) { return this.filtrer("gravite", GRAVITES, v); },
    "sa-lire"() { return this.lireJournal(); },
  },
  /** Changer de filtre relit tout seul si une session par code est déjà ouverte (jamais sur l'écran de la tour). */
  filtrer(cle, table, v) {
    if (!table.some((x) => x[0] === v) || this.donnees[cle] === v) return undefined;
    this.donnees[cle] = v;
    return this.journal && !session.auth?.local ? this.lireJournal() : undefined;
  },
};
// les actions sont appelées avec la vue pour `this` (noyau.executer)
export default vue;

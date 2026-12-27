// Les tuiles de l'accueil « Mosaïque » (1.0.75). Ce fichier LIT l'état et dessine ; il ne demande rien à la tour et n'a aucun minuteur : les
// comptes à rebours avancent par horloge.js ([data-decompte], [data-avance]), le reste au rythme de l'état.
//
//   aRegarder(e)              ce qui cloche, le plus grave d'abord : [{ ton, icone, texte, sous, lien, cle }] ; [] : rien
//   tuileRegarder(l, ecran)   la tuile du même nom : elle n'existe que s'il y a quelque chose, et rien ne la masque
//   mosaique(e, o)            la grille : { html, montrees }
//
// Tout texte venu d'ailleurs (rendez-vous, noms, post-it, pseudos) passe par esc() : du texte, jamais du HTML.
import { debitCourt, duree, esc, ic, ilYA, octets, pct, trace, val } from "./outils.js";
import { S, NOM, appCatalogue, btn, jauge } from "./noyau.js";
import { decompte, horloge, maintenantTour, prochainReveil, quandProchain, reste } from "./horloge.js";
import { quotidien } from "./quotidien.js";
import { caches, favorisHtml, postit, tableau, dureeCourte } from "./tableau.js";
import { PHASES, ans, anniversaires, boutonsEcran, courses, fetesDuJour, iconeDate, joursMeteo, pomodoro } from "./journee.js";
import { bandeRoutines, boutonEcran, boutons as routinesMarquees } from "./routines.js";
import { aSavoir, boutonJeux, laScene, niveau } from "./scene-tour.js";
import { bandeModes, forfaitBas, pastilleMode, resteMode, volume, MODES_UI } from "./vues/donnees.js";
import { etatCle, etatSauvegarde } from "./vues/matin.js";
import { ACTIONS, bouton as boutonFavori, lire as lireFavoris } from "./favoris.js";
import { NOMS as MORCEAUX } from "./musique-partitions.js";
import { TUILES, genre, mesure, placer, rangsEcran, visibles } from "./disposition.js";

const texte = (v, n) => (typeof v === "string" ? v.slice(0, n) : "");
const pluriel = (n, mot, fin = "s") => `${n} ${mot}${n > 1 ? fin : ""}`;
const fini = (v) => typeof v === "number" && Number.isFinite(v);
const hm = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
const laTour = (e) => e.noeuds.find((n) => n.nom === e.hub) || e.noeuds[0] || null;
const autres = (e) => e.noeuds.filter((n) => n !== laTour(e));

// ================================================================================================ à regarder
/** Où se règle une alerte de la tour. Elle ne porte que { noeud, niveau, texte } : le nœud d'abord (hors ligne : la page des Pi), puis, faute de
    type, les mots du démon, sans le nom du Pi (il peut s'appeler « Disque »). Tout le reste : Santé. */
function lienAlerte(e, a) {
  const n = e.noeuds.find((x) => x.nom === a.noeud), nom = n?.nom_affiche || n?.nom;
  if (n && !n.en_ligne) return "#/labo/pi";
  const t = nom ? texte(a.texte, 200).replaceAll(nom, "") : texte(a.texte, 200);
  if (/^ventilateur/i.test(t)) return "#/reglages/ventilateur";
  if (/^disque/i.test(t)) return "#/stockage";
  if (/ydz appairer/i.test(t)) return "#/labo/pi";
  return n && n.nom !== e.hub && /^[a-z0-9-]{1,40}$/i.test(n.nom) ? `#/sante/pi/${n.nom}` : "#/sante";
}
/* Le ton dit la règle : « crit » et « warn » pour ce que la tour traite comme une ALERTE (l'en-tête quitte alors « Tout va bien »), « info » pour
   un rappel ou une nouvelle, qui reste ici. */
export function aRegarder(e) {
  const l = [], plus = (ton, icone, t, lien, cle, sous = "") => l.push({ ton, icone, texte: t, sous, lien, cle });
  for (const [i, a] of (e.tour.alertes || []).entries()) if (a?.texte) plus(a.niveau === "crit" ? "crit" : "warn", a.niveau === "crit" ? "octagon-alert" : "triangle-alert", texte(a.texte, 200), lienAlerte(e, a), `rg-a${i}`);
  for (const n of e.noeuds) if (n.connu && !n.en_ligne && !(e.tour.alertes || []).some((a) => a.noeud === n.nom)) plus("warn", "wifi-off", `${n.nom_affiche || n.nom} hors ligne`, "#/labo/pi", `rg-n-${n.nom}`);
  const r = e.sauvegarde?.retard, sv = etatSauvegarde(e.sauvegarde?.derniere);
  if (r && Number.isInteger(r.jours) && r.jours >= 1) {
    plus("warn", "hard-drive-upload", `Aucune sauvegarde réussie depuis ${pluriel(r.jours, "jour")}`, "#/reglages/sauvegarde", "bandeau-retard-sauvegarde",
      r.pc_plein ? "Le disque du PC est plein : libère de la place sur le PC pour que la sauvegarde reparte." : "Allume ton PC pour que la sauvegarde parte (elle part toute seule dans les minutes qui suivent).");
  } else if (sv && ["warn", "crit"].includes(sv.ton)) plus("info", sv.icone, sv.texte, "#/reglages/sauvegarde", "bs-sauvegarde");
  const n = e.reseau_maison?.inconnus_presents;
  if (Number.isInteger(n) && n > 0) plus(e.reseau_maison.alerte_inconnus === "jamais" ? "info" : "warn", "shield-alert", `${n === 1 ? "Un appareil inconnu" : `${n} appareils inconnus`} sur le réseau`, "#/reseau", "bs-inconnus");
  const cle = etatCle(e.acces?.cle);
  if (cle && cle.jours !== null && cle.jours < 14) plus(cle.jours <= 3 ? cle.ton : "info", "key-round", cle.texte, "#/reglages/acces", "bs-cle");
  const f = forfaitBas(e);
  if (f) plus(f.ton, "signal", f.texte, "#/reglages/donnees", "bs-forfait");
  const v = e.a_voir && typeof e.a_voir === "object" ? e.a_voir : {}, prevenu = (type) => (Array.isArray(v.alertes) && v.alertes.includes(type) ? "warn" : "info");
  if (Number.isInteger(v.sondes) && v.sondes > 0) plus(prevenu("sonde"), "radio-tower", v.sondes === 1 ? `« ${texte(v.sonde, 40)} » ne répond plus` : `${v.sondes} sondes en panne`, "#/labo/sondes", "rg-sondes");
  for (const x of Array.isArray(v.pis) ? v.pis.slice(0, 4) : []) { const p = e.noeuds.find((y) => y.nom === x); if (p) plus(prevenu("wifi_noeud"), "router", `${p.nom_affiche || p.nom} perd souvent le contact`, "#/labo/pi", `rg-d-${p.nom}`); }
  const m = e.maj_ydz, prete = m && !m.en_cours ? (m.disponibles || []).filter((d) => d.prete).pop() : null;
  if (prete) plus("info", "download", `YDZ OS ${texte(prete.version, 12)} est prêt à installer`, "#/reglages/mises-a-jour", "rg-maj");
  const ma = e.maj_apps || [];
  if (ma.length) plus("info", "download", ma.length === 1 ? `Mise à jour disponible : ${texte(ma[0].nom, 40)}` : `${ma.length} mises à jour d'apps`, "#/apps", "rg-apps");
  const rang = { crit: 0, warn: 1, info: 2 };
  return l.map((x, i) => [x, i]).sort((a, b) => rang[a[0].ton] - rang[b[0].ton] || a[1] - b[1]).map(([x]) => x);
}
export function tuileRegarder(l, ecran) {
  if (ecran) {                                 // une ligne, sans celle que le titre dit déjà : les trois premières, et le nombre des autres
    if (l[0]?.ton !== "info") l = l.slice(1);
    if (!l.length) return "";
    return `<section class="mq-regarder ligne" data-cle="mq-regarder" aria-label="À regarder"><ul>${l.slice(0, 3).map((x) => `<li class="${x.ton}" data-cle="${esc(x.cle)}">${ic(x.icone)}<span>${esc(x.texte)}</span></li>`).join("")}</ul>${l.length > 3 ? `<b>+ ${l.length - 3}</b>` : ""}</section>`;
  }
  if (!l.length) return "";
  return `<section class="carte mq-regarder ${l[0].ton}" data-cle="mq-regarder" aria-label="À regarder"><h2 class="mq-nom">À regarder</h2>
    <ul>${l.map((x) => `<li><a class="${x.ton}" href="${esc(x.lien)}" data-cle="${esc(x.cle)}">${ic(x.icone)}<span><b>${esc(x.texte)}</b>${x.sous ? `<small>${esc(x.sous)}</small>` : ""}</span>${ic("chevron-right", "pale")}</a></li>`).join("")}</ul></section>`;
}

// ================================================================================================ la tour
/** Température des dernières minutes : échelle d'au moins 12 °C pour ne pas grossir le bruit du capteur ; la ligne reste en haut, l'aire dessous. */
function courbeTemp(nom) {
  const t = S.hist[nom]?.temp || [];
  if (t.length < 2) return '<svg class="courbe" viewBox="0 0 200 80" preserveAspectRatio="none" aria-hidden="true"></svg>';
  const lo = Math.min(...t), hi = Math.max(...t), marge = Math.max(0, 12 - (hi - lo)) / 2 + 1, d = trace(t, 200, 72, lo - marge * 1.6, hi + marge * 0.4);
  return `<svg class="courbe" viewBox="0 0 200 80" preserveAspectRatio="none" aria-hidden="true"><path class="aire" d="${d} L200 76 L0 76 Z" transform="translate(0 4)"/><path d="${d}" transform="translate(0 4)"/></svg>`;
}
function mesureHtml(icone, nom, p, noeud = null) {
  const v = pct(p);
  // 1.0.62 : « Processeur » se touche : « Qui utilise le processeur »
  return noeud ? `<button type="button" class="mesure mesure-btn" data-action="processeur" data-nom="${esc(noeud)}" aria-label="${nom} ${v} : qui l'utilise ?"><span class="mesure-nom">${ic(icone)}<span>${nom}</span></span><b>${v}</b>${jauge(p)}</button>`
    : `<div class="mesure"><span class="mesure-nom">${ic(icone)}<span>${nom}</span></span><b>${v}</b>${jauge(p)}</div>`;
}
const chaud = (t) => (t >= 80 ? "crit" : t >= 70 ? "warn" : "");
function pucePi(n) {
  if (!n.connu) return `<span class="mq-puce pale" data-cle="n-${esc(n.nom)}" title="Ce Pi n'a pas encore rejoint le labo.">${ic("circle-dashed")}<span>${NOM(n.nom)}</span><em>libre</em></span>`;
  const ton = n.en_ligne ? { ok: "ok", warn: "warn", crit: "crit" }[n.etat] || "ok" : "off";
  return `<button type="button" class="mq-puce" data-action="noeud" data-nom="${esc(n.nom)}" data-cle="n-${esc(n.nom)}"><i class="voyant ${ton}"></i><span>${NOM(n.nom)}</span><em class="${n.en_ligne ? chaud(n.temp) : "warn"}">${n.en_ligne ? (n.temp == null ? "–" : `${Math.round(n.temp)}°`) : n.etat === "halt" ? "arrêté" : "hors ligne"}</em></button>`;
}
function pucePC(p) {
  if (!p) return "";
  const etroit = S.affichage && window.innerWidth < 1200, la = p.en_ligne, depuis = p.depuis ? ` depuis ${duree(Math.max(60, maintenantTour() - p.depuis))}` : "";
  return `<span class="mq-puce${la ? "" : " pale"}" data-cle="mq-pc" title="${esc(`${p.nom || "PC"} : ${la ? "allumé" : la === false ? "éteint" : "adresse IP à régler"}${la == null ? "" : depuis}`)}">${ic(la ? "monitor" : "monitor-off")}<span>${etroit ? "PC" : esc(texte(p.nom, 40) || "PC")}</span>${etroit ? `<i class="voyant ${la ? "ok" : "off"}"></i>` : `<em>${la ? "allumé" : la === false ? "éteint" : "inconnu"}</em>`}</span>`;
}
function tour(e) {
  const n = laTour(e);
  if (!n) return `<h2 class="mq-nom">La tour</h2><p class="mq-calme">Ses mesures arrivent.</p>`;
  const connus = e.noeuds.filter((x) => x.connu), la = connus.filter((x) => x.en_ligne).length, tete = `<i class="voyant ${la < connus.length ? "warn" : "ok"}"></i>${la} sur ${connus.length}`;
  return `<header><h2 class="mq-nom">La tour · ${NOM(n.nom)}</h2>${S.affichage ? `<span class="mq-puce">${tete}</span>` : `<a class="mq-puce" href="#/labo/pi" aria-label="${la} Pi en ligne sur ${connus.length}">${tete}</a>`}</header>
    <div class="mq-releve" data-cle="n-${esc(n.nom)}">
      <button type="button" class="mq-temp ${chaud(n.temp)}" data-action="noeud" data-nom="${esc(n.nom)}" aria-label="${NOM(n.nom)} : ${n.temp == null ? "température inconnue" : `${Math.round(n.temp)} degrés`}, ouvrir sa fiche"><span class="temp-grande">${n.temp == null ? "–" : Math.round(n.temp)}<sup>°C</sup></span>${courbeTemp(n.nom)}</button>
      <div class="mesures">${mesureHtml("cpu", "Processeur", n.cpu, n.nom)}${mesureHtml("memory-stick", "Mémoire", n.ram?.pct)}${mesureHtml("hard-drive", "Disque", n.disk)}</div>
    </div>
    <div class="mq-puces">${autres(e).map(pucePi).join("")}${pucePC(e.affichage?.pc)}</div>`;
}
function lesPi(e) {
  return `<h2 class="mq-nom">Les Pi</h2><ul class="mq-liste-pi">${e.noeuds.map((n) => {
    const actives = (n.apps || []).filter((a) => a.etat === "actif").length;
    return !n.connu ? `<li class="pale" data-cle="lp-${esc(n.nom)}"><b>${NOM(n.nom)}</b><small>N'a pas encore rejoint le labo.</small></li>`
      : `<li data-cle="lp-${esc(n.nom)}"><button type="button" data-action="noeud" data-nom="${esc(n.nom)}"><span class="mq-pi-nom"><b>${NOM(n.nom)}</b><small>${esc(n.role_nom || n.role || "")}${n.en_ligne ? ` · ${esc(n.ip || n.adresse || "–")} · ${pluriel(actives, "app")}` : ` · vu ${ilYA(Date.now() / 1000 - (n.vu_il_y_a || 0))}`}</small></span>
        ${n.en_ligne ? `<em class="${chaud(n.temp)}">${n.temp == null ? "–" : `${Math.round(n.temp)}°`}</em><span class="mq-pi-m">${[["cpu", "Processeur", n.cpu], ["memory-stick", "Mémoire", n.ram?.pct], ["hard-drive", "Disque", n.disk]].map(([i, nom, v]) => `<span title="${nom}" aria-label="${nom} ${pct(v)}">${ic(i)}${pct(v)}</span>`).join("")}</span>` : `<em class="warn">hors ligne</em>`}</button></li>`;
  }).join("")}</ul>`;
}

// ================================================================================================ maintenant
/** Ce qui est en cours, le plus pressant d'abord : { cle, gros, sous, anneau, puce }. `gros` et `puce` : du HTML déjà sûr. */
export function enCours(e) {
  const l = [], ecran = S.affichage, h = horloge(e);
  const puce = (icone, t, o = {}) => (o.lien && !ecran ? `<a class="mq-puce ${o.classe || ""}" href="${o.lien}" data-cle="${o.cle}">${ic(icone)}${t}</a>`
    : o.action ? `<button type="button" class="mq-puce ${o.classe || ""}" data-action="${o.action}"${Object.entries(o.d || {}).map(([k, v]) => ` data-${k}="${esc(v)}"`).join("")} data-cle="${o.cle}"${o.titre ? ` aria-label="${esc(o.titre)}"` : ""}>${ic(icone)}${t}</button>`
      : `<span class="mq-puce ${o.classe || ""}" data-cle="${o.cle}">${ic(icone)}${t}</span>`);
  for (const m of (h?.minuteurs || []).slice().sort((a, b) => a.fin - b.fin)) {
    const t = `<b data-decompte="${m.fin}">${decompte(reste(m))}</b>`;
    l.push({ cle: `mn-${m.id}`, icone: "timer", avance: [m.fin, m.duree_s], gros: t, sous: esc(m.nom || "Minuteur"), puce: puce("timer", `${t}${m.nom ? `<span>${esc(m.nom)}</span>` : ""}`, { classe: "chaude", cle: `mn-${m.id}`, titre: `Minuteur ${m.nom}`, action: ecran ? "" : "horloge-ouvrir" }) });
  }
  const p = pomodoro(e);
  if (p.actif) {
    const t = `<b data-decompte="${p.fin}">${decompte(Math.max(0, Math.ceil(p.fin - maintenantTour())))}</b>`, [nom, icone] = PHASES[p.phase];
    l.push({ cle: "mn-pomo", icone, avance: [p.fin, p.duree_s], gros: t, sous: `Pomodoro · ${nom.toLowerCase()} ${p.cycle} sur ${p.cycles}`, puce: puce(icone, `${t}<span>${nom}</span>`, { classe: "chaude", cle: "mn-pomo", titre: "Pomodoro", lien: "#/quotidien/pomodoro", action: ecran ? "jn-ecran" : "", d: { p: "pomodoro" } }) });
  }
  const m = e.maj_ydz;
  if (m?.en_cours) l.push({ cle: "mn-maj", icone: "download", gros: "Mise à jour", sous: `YDZ OS ${esc(texte(m.progression?.version, 12))} s'installe`, puce: puce("download", "<span>Mise à jour de YDZ OS</span>", { cle: "mn-maj", lien: "#/reglages/mises-a-jour" }) });
  if (e.sauvegarde?.en_cours === true) l.push({ cle: "mn-sauv", icone: "hard-drive-upload", gros: "Sauvegarde", sous: "La sauvegarde vers le PC est en cours", puce: puce("hard-drive-upload", "<span>Sauvegarde en cours</span>", { cle: "mn-sauv", lien: "#/reglages/sauvegarde" }) });
  for (const r of routinesMarquees(e).filter((x) => x.en_cours)) l.push({ cle: `mn-r-${r.id}`, icone: r.icone, gros: esc(r.nom), sous: "Routine en cours", puce: puce(r.icone, `<span>${esc(r.nom)}</span>${ic("square")}`, { classe: "chaude", cle: `mn-r-${r.id}`, action: "rt-ecran", d: { id: r.id, c: 1 }, titre: `Arrêter la routine ${r.nom}` }) });
  const md = MODES_UI.find(([id]) => id === e.mode?.actif);
  if (md && md[0] !== "normal" && !p.mode_pose) l.push({ cle: "mn-mode", icone: md[2], gros: `Mode ${md[1]}`, sous: esc(resteMode(e.mode)) || "sans limite", puce: pastilleMode(e, { bouton: !ecran }) });
  const mc = e.minecraft;
  if (mc?.en_ligne && mc.joueurs > 0) {
    const noms = (Array.isArray(mc.noms) ? mc.noms : []).map((x) => texte(x, 20)).join(", ");
    l.push({ cle: "mn-jeu", icone: "gamepad-2", gros: pluriel(Number(mc.joueurs) || 0, "joueur"), sous: esc(noms) || "sur le serveur Minecraft", puce: puce("gamepad-2", `<span>${pluriel(Number(mc.joueurs) || 0, "joueur")}${noms ? ` · ${esc(noms)}` : ""}</span>`, { cle: "mn-jeu", lien: "#/jeux/serveur" }) });
  }
  const mu = e.musique;
  if (mu?.joue === true) {
    const t = Number.isSafeInteger(mu.numero) ? texte(MORCEAUX[mu.numero], 60) : "";
    l.push({ cle: "mn-mus", icone: "music", gros: esc(t) || "Musique", sous: "Station Chill, sur la tour", puce: puce("music", `<span>${esc(t) || "Musique de la tour"}</span>`, { cle: "mn-mus", action: "musique-panneau", titre: `Musique : ${t || "en lecture"}` }) });
  }
  return l;
}
function maintenant(e, o) {
  const l = enCours(e), nom = `<h2 class="mq-nom">Maintenant</h2>`;
  if (!l.length) {
    const r = prochainReveil(e), f = tableau(e).favoris[0];
    return `${nom}<div class="mq-repos"><p><b>Tout est calme.</b><span>${r ? `Prochain réveil ${esc(quandProchain(r.prochain))} à ${esc(r.heure)}.` : "Rien ne tourne en ce moment."}</span></p>
      ${f ? btn("tb-lancer", `${esc(f.nom)}, ${dureeCourte(f.duree_s)}`, { icone: "timer", d: { id: f.id }, titre: `Lancer ${f.nom}` }) : S.affichage ? "" : btn("horloge-ouvrir", "Lancer un minuteur", { icone: "timer" })}</div>`;
  }
  const [a, ...suite] = l, anneau = a.avance
    ? `<span class="mp-anneau" data-avance="${a.avance.join(":")}" style="--p:${(100 - (Math.max(0, a.avance[0] - maintenantTour()) / a.avance[1]) * 100).toFixed(1)}%">${ic(a.icone)}</span>` : `<span class="mq-rond">${ic(a.icone)}</span>`;
  const corps = `${anneau}<span class="mq-gros${a.avance ? " chiffres" : ""}"><strong>${a.gros}</strong><small>${a.sous}</small></span>`;
  const cle = `gros-${a.cle}`, quoi = { mn: "horloge-ouvrir" };
  const gros = a.avance && a.cle !== "mn-pomo" && !S.affichage ? `<button type="button" class="mq-premier" data-action="${quoi.mn}" data-cle="${cle}">${corps}</button>`
    : a.cle === "mn-mode" && !S.affichage ? `<button type="button" class="mq-premier" data-action="mode-ouvrir" data-mode="${esc(e.mode.actif)}" data-cle="${cle}">${corps}</button>`
      : a.cle === "mn-mus" ? `<button type="button" class="mq-premier" data-action="musique-panneau" data-musique data-cle="${cle}">${corps}</button>`
        : a.cle === "mn-pomo" ? (S.affichage ? `<button type="button" class="mq-premier" data-action="jn-ecran" data-p="pomodoro" data-cle="${cle}">${corps}</button>` : `<a class="mq-premier" href="#/quotidien/pomodoro" data-cle="${cle}">${corps}</a>`)
          : `<div class="mq-premier" data-cle="${cle}">${corps}</div>`;
  const n = S.affichage ? Math.max(1, Math.floor((o.w * Math.min(window.innerWidth, 1760)) / 12 / 262)) : suite.length, cachees = suite.length - n;      // l'écran ne défile pas : le reste se compte
  return `${nom}${gros}${suite.length ? `<div class="mq-puces">${suite.slice(0, n).map((x) => x.puce).join("")}${cachees > 0 ? `<em class="mq-plus">+ ${cachees}</em>` : ""}</div>` : ""}`;
}

// ================================================================================================ aujourd'hui
const minuitTour = () => { const d = new Date(maintenantTour() * 1000); d.setHours(24, 0, 0, 0); return d.getTime() / 1000; };
/** Les lignes de la journée, dans l'ordre où elles pressent : { icone, titre, sous, lien, vif, cle }. */
export function lignesJour(e) {
  const l = [], t = maintenantTour(), fin = minuitTour(), f = fetesDuJour(), ag = e.agenda || {}, vus = [];
  if (f) l.push({ icone: f.icone, titre: f.nom, sous: f.age ? `aujourd'hui · ${f.age}` : "aujourd'hui", lien: "#/quotidien/dates", vif: true, cle: "aj-fete" });
  const rdv = (Array.isArray(ag.aujourdhui) ? ag.aujourdhui : []).filter((x) => x && !(x.fete === true && f) && (x.journee_entiere || !fini(x.debut) || x.debut > t - 3600));
  for (const [i, x] of rdv.entries()) {
    const dans = fini(x.debut) ? Math.floor((x.debut - t) / 60) : null, lieu = texte(x.lieu, 60);
    l.push({ icone: x.fete === true ? "cake" : "calendar", titre: texte(x.titre, 90), sous: `${x.journee_entiere ? (x.fete === true ? "aujourd'hui" : "toute la journée") : dans !== null && dans < 0 ? `en cours, depuis ${texte(x.heure, 5)}` : dans !== null && dans < 90 ? (dans < 1 ? "maintenant" : `dans ${dans} min`) : `à ${texte(x.heure, 5)}`}${lieu ? ` · ${lieu}` : ""}`, lien: "#/reglages/perso", cle: `aj-r${i}` });
    vus.push(`${texte(x.titre, 60)}|${texte(x.heure, 5)}`);
  }
  for (const r of (quotidien(e)?.rappels || []).filter((x) => x.actif && x.prochain && x.prochain >= t && x.prochain < fin && !vus.includes(`${x.nom}|${x.heure}`)).sort((a, b) => a.prochain - b.prochain)) {
    l.push({ icone: "bell", titre: r.nom || "Rappel", sous: `rappel à ${r.heure}`, action: "rappels-ouvrir", cle: `aj-q-${r.id}` });
  }
  const s = laScene(e);
  if (s?.retard) l.push({ icone: "clipboard-list", titre: "Missions", sous: `${s.retard} en retard`, lien: "#/scene/missions", cle: "aj-miss" });
  const faire = (e.rappels?.rappels || []).filter((r) => r && !r.fait);
  if (faire.length) l.push({ icone: "list-todo", titre: faire.length === 1 ? texte(faire[0].texte, 90) : "À faire", sous: faire.length === 1 ? "à faire" : `${faire.length} choses · ${texte(faire[0].texte, 60)}`, lien: "#/reglages/perso", cle: "aj-faire" });
  const c = courses();
  if (c.restants.length) l.push({ icone: "shopping-basket", titre: "Courses", sous: pluriel(c.restants.length, "article"), lien: "#/quotidien/courses", cle: "aj-courses" });
  const a = anniversaires().find((x) => x.actif && x.jours > 0 && x.jours <= 45);
  if (a) l.push({ icone: iconeDate(a), titre: a.nom, sous: `${a.genre === "anniversaire" ? "anniversaire " : ""}${a.jours === 1 ? "demain" : `dans ${a.jours} jours`}${a.age ? ` · ${ans(a.age)}` : ""}`, lien: "#/quotidien/dates", cle: "aj-date" });
  if (s?.ouvertes && !s.retard) l.push({ icone: "clipboard-list", titre: "Missions", sous: `${s.ouvertes} en cours`, lien: "#/scene/missions", cle: "aj-miss" });
  const r = prochainReveil(e);
  if (r) l.push({ icone: "bell-ring", titre: `Réveil ${r.heure}`, sous: `${quandProchain(r.prochain)}${r.nom ? ` · ${r.nom}` : ""}`, action: "horloge-ouvrir", cle: "aj-rev" });
  const j = joursMeteo(e)[1];
  if (j) l.push({ icone: j.icone || "cloud", titre: "Météo de demain", sous: `${val(j.min)}° / ${val(j.max)}°${j.pluie ? ` · pluie ${j.pluie} %` : ""}`, html: true, lien: "#/quotidien/meteo", cle: "aj-meteo" });
  return l;
}
let deplie = false, toutPostit = false;     // « Encore 3 » touché : tout montrer, le temps de la page
const suiteHtml = (quoi, tout, n) => `<button type="button" class="mq-lien mq-suite" data-action="accueil-suite" data-q="${quoi}" data-cle="suite-${quoi}" aria-expanded="${tout}">${tout ? "Voir moins" : `Encore ${n}`}${ic(tout ? "minus" : "plus")}</button>`;
function aujourdhui(e, o) {
  const l = lignesJour(e), haut = o.lignes, tout = !S.affichage && deplie && l.length > haut, montre = l.length > haut && !tout ? l.slice(0, Math.max(1, haut - (S.affichage ? 0 : 1))) : l, suite = l.length - montre.length;
  const corps = (x) => `${ic(x.icone)}<span><b>${esc(x.titre)}</b><small>${x.html ? x.sous : esc(x.sous)}</small></span>`;
  const vide = !l.some((x) => !["aj-rev", "aj-meteo", "aj-date"].includes(x.cle));
  return `<header><h2 class="mq-nom">Aujourd'hui</h2>${suite && S.affichage ? `<em class="mq-plus">+ ${suite}</em>` : ""}</header>
    ${vide ? `<p class="mq-calme">Rien de prévu aujourd'hui.</p>` : ""}
    <ul class="mq-lignes">${montre.slice(0, vide && S.affichage ? Math.max(0, haut - 1) : undefined).map((x) => `<li class="${x.vif ? "jour-j" : ""}" data-cle="${esc(x.cle)}">${S.affichage ? `<div>${corps(x)}</div>` : x.action ? `<button type="button" data-action="${x.action}">${corps(x)}</button>` : `<a href="${x.lien}">${corps(x)}</a>`}</li>`).join("")}</ul>
    ${!S.affichage && (suite || tout) ? suiteHtml("jour", tout, suite) : ""}`;
}

// ================================================================================================ raccourcis, tableau, outils
const TOUT_PRETS = ["veilleuse", "musique-lecture", "musique-suivant", "flash"];       // écran de la tour sans favori : des actions qui existent déjà
function raccourcis() {
  const l = lireFavoris();
  return `<header><h2 class="mq-nom">Raccourcis</h2>${l.length && !S.affichage ? `<button type="button" class="mq-lien" data-action="favoris-ouvrir">${ic("pencil")}Arranger</button>` : ""}</header>
    ${l.length ? `<div class="mq-favoris n${l.length}">${l.map((f) => boutonFavori(f)).join("")}${S.affichage || l.length >= 12 ? "" : `<button type="button" class="favori ajouter" data-action="palette" aria-label="Ajouter un raccourci">${ic("plus")}</button>`}</div>`
    : S.affichage ? `<div class="mq-favoris n4">${TOUT_PRETS.map((x) => `<button type="button" class="favori" data-action="accueil-pret" data-a="${x}" data-cle="rp-${x}">${ic(ACTIONS[x][1])}<span>${ACTIONS[x][0]}</span></button>`).join("")}</div>`
      : `<div class="mq-repos"><p><b>Aucun raccourci.</b><span>Dans la recherche, touche l'étoile d'une page, d'une app, d'une routine ou d'un minuteur.</span></p>${btn("palette", "Choisir", { icone: "star" })}</div>`}`;
}
function tuilePostit(e, o) {
  // écran : autant de mots que la largeur en porte sans les couper ; très étroite, un seul, sans compte à rebours
  const px = (o.w * Math.min(window.innerWidth, 1760)) / 12, un = window.innerWidth >= 1600 ? 250 : 190, tiennent = px < 380 ? 1 : Math.max(2, Math.floor((px - (tableau(e).notes.length >= Math.floor(px / un) ? 48 : 0)) / un));
  const n = S.affichage ? Math.min(4, tiennent) : toutPostit ? 10 : 4, corps = postit(e, S.affichage, n), reste = S.affichage ? 0 : caches(e, 4);
  if (S.affichage) return corps || `<p class="mq-calme">${ic("sticky-note")}Aucun post-it : ajoute-en un depuis ton téléphone.</p>`;
  return `<div class="bande-tableau"><header><h2 class="mq-nom">Post-it</h2>${btn("tb-ouvrir", "Ajouter", { icone: "plus", classe: "discret", d: { o: "notes", n: 1 } })}${btn("tb-ouvrir", "", { icone: "pencil", classe: "rond discret", d: { o: "notes" }, titre: "Modifier le tableau" })}</header>
    ${corps || `<p class="mq-calme">Un mot pour la maison, une date à attendre : ils s'affichent ici et sur l'écran de la tour.</p>`}${reste ? suiteHtml("postit", toutPostit, reste) : ""}</div>`;
}
function minuteurs(e) {
  if (S.affichage) return favorisHtml(e, boutonsEcran(e) + boutonEcran(e) + boutonJeux(e));
  return `<header><h2 class="mq-nom">Minuteurs</h2><button type="button" class="mq-lien" data-action="tb-ouvrir" data-o="favoris">${ic("pencil")}Modifier</button></header>${favorisHtml(e) || `<p class="mq-calme">Les durées que tu lances souvent, à un appui.</p>`}`;
}
function outils(e) {
  const s = laScene(e), p = pomodoro(e);
  const b = (icone, nom, o) => (o.lien ? `<a href="${o.lien}" data-cle="${o.cle}">${ic(icone)}<span>${nom}</span>${o.plus || ""}</a>` : `<button type="button" data-action="${o.action}" data-cle="${o.cle}">${ic(icone)}<span>${nom}</span></button>`);
  return `<h2 class="mq-nom">Outils</h2><nav class="mq-acces" aria-label="Outils">
    ${b("timer", "Minuteur et réveil", { action: "horloge-ouvrir", cle: "bh-horloge" })}${b("list-todo", "Rappels", { action: "rappels-ouvrir", cle: "bh-rappels" })}${b("message-circle", "Parler à la tour", { action: "parler-ouvrir", cle: "bande-parler" })}
    ${b("tv", "Écran de la tour", { lien: "#/ecran", cle: "bh-ecran" })}${b("shopping-basket", "Courses", { lien: "#/quotidien/courses", cle: "bh-courses" })}${b("coffee", "Pomodoro", { lien: "#/quotidien/pomodoro", cle: "bh-pomodoro", plus: p.jour.n ? `<em title="Phases de travail aujourd'hui">${p.jour.n}</em>` : "" })}
    ${b("cake", "Dates", { lien: "#/quotidien/dates", cle: "bh-dates" })}${b("cloud-sun", "Météo", { lien: "#/quotidien/meteo", cle: "bh-meteo" })}${b("workflow", "Routines", { lien: "#/routines", cle: "bh-routines" })}${b("sunrise", "Rapport du matin", { action: "matin-ouvrir", cle: "bh-matin" })}
    ${b("chart-column", "Rapport du mois", { lien: "#/rapport", cle: "bh-rapport" })}${b("heart-pulse", "Santé du Pi", { lien: "#/sante", cle: "bh-sante" })}${b("calendar", "Agenda de la tour", { lien: "#/sante/agenda", cle: "bh-agenda-tour" })}
    ${s && !s.reduite ? `${b("heart", "Le chat", { lien: "#/scene/chat", cle: "sc-l-chat", plus: s.gamelle ? `<i class="sc-point" title="Sa gamelle est vide"></i>` : "" })}${b("joystick", "Jeux", { lien: "#/scene/jeux", cle: "sc-l-jeux" })}${b("clipboard-list", "Missions", { lien: "#/scene/missions", cle: "sc-l-missions", plus: s.ouvertes ? `<em>${s.ouvertes}</em>` : "" })}${b("newspaper", "Bulletin", { lien: "#/scene/bulletin", cle: "sc-l-bulletin" })}` : ""}</nav>`;
}

// ================================================================================================ petites tuiles
/** Une tuile entière qui se touche : un lien, sauf sur l'écran d'affichage. */
const entiere = (lien, corps) => (S.affichage ? `<div class="mq-corps">${corps}</div>` : `<a class="mq-corps" href="${lien}">${corps}</a>`);
function donnees(e) {
  const d = e.donnees, p = d?.periode, go = d?.forfait?.go;
  if (!d || d.disponible === false || !p || !fini(p.octets)) return entiere("#/reglages/donnees", `<h2 class="mq-nom">Données 4G</h2><p class="mq-calme">Pas encore mesurées.</p>`);
  const [v, u] = volume(p.octets).split(" "), reste = fini(p.jours_restants) ? `reste ${pluriel(p.jours_restants, "jour")}` : "";
  return entiere("#/reglages/donnees", `<header><h2 class="mq-nom">Données 4G</h2><small>${esc(reste)}</small></header>
    <p class="mq-valeur"><b class="chiffre">${esc(v.replace(/,0$/, ""))}</b><span>${esc(u || "")}${go ? ` sur ${esc(go)} Go` : " ce mois-ci"}</span></p>${go ? jauge(p.pourcent, p.pourcent >= 100 ? "crit" : p.pourcent >= 80 ? "warn" : "accent") : ""}`);
}
function stockage(e) {
  const l = e.noeuds.filter((n) => n.en_ligne).flatMap((n) => (n.disques || []).filter((d) => d.point !== "/")), total = l.reduce((s, d) => s + d.total, 0), utilise = l.reduce((s, d) => s + d.utilise, 0);
  const p = total ? (utilise / total) * 100 : 0, sv = etatSauvegarde(e.sauvegarde?.derniere), [v, u] = octets(total - utilise).split(" ");
  return entiere("#/stockage", `<h2 class="mq-nom">Stockage</h2>${l.length ? `<p class="mq-valeur"><b class="chiffre">${v}</b><span>${u} libres sur ${octets(total)}</span></p>${jauge(p)}` : `<p class="mq-calme">Aucun disque de données pour l'instant.</p>`}
    ${sv ? `<p class="mq-pied ${sv.ton === "ok" ? "ok" : ""}" data-cle="st-sauv">${ic(sv.icone)}<span>${esc(sv.texte.replace(/^Dernière sauvegarde : /, "Sauvegardé "))}</span></p>` : ""}`);
}
function reseau(e) {
  const enLigne = e.noeuds.filter((n) => n.en_ligne && n.reseau), somme = (k) => enLigne.reduce((s, n) => s + (n.reseau[k] || 0), 0), r = debitCourt(somme("rx_bps")), t = debitCourt(somme("tx_bps")), m = e.reseau_maison || {};
  const hists = Object.values(S.hist), long = Math.max(0, ...hists.map((h) => h.rx.length)), serie = (k) => Array.from({ length: long }, (_, i) => hists.reduce((s, h) => s + (h[k][h[k].length - long + i] || 0), 0)), sr = serie("rx"), st = serie("tx"), max = Math.max(1, ...sr, ...st);
  return entiere("#/reseau", `<h2 class="mq-nom">Réseau</h2><p class="mq-debits"><span>${ic("arrow-down")}<b>${r.v}</b> ${r.u}</span><span>${ic("arrow-up")}<b>${t.v}</b> ${t.u}</span></p>
    <svg class="courbe double" viewBox="0 0 240 46" preserveAspectRatio="none" aria-hidden="true">${long > 1 ? `<path class="tx" d="${trace(st, 240, 42, 0, max)}" transform="translate(0 2)"/><path d="${trace(sr, 240, 42, 0, max)}" transform="translate(0 2)"/>` : ""}</svg>
    ${m.appareils ? `<p class="mq-pied">${ic("wifi")}<span>${pluriel(m.appareils, "appareil")} à la maison${m.tailscale ? ` · ${m.tailscale} à distance` : ""}</span></p>` : ""}`);
}
export function texteMinecraft(m) {
  if (!m) return "";
  if (!m.en_ligne) return "Minecraft : serveur hors ligne";
  return `Minecraft : ${m.joueurs}/${m.max} joueur${m.joueurs > 1 ? "s" : ""}${m.noms?.length ? ` · ${m.noms.join(", ")}` : ""}`;
}
function apps(e) {
  const toutes = e.noeuds.flatMap((n) => (n.apps || []).map((a) => ({ ...a, la: n.en_ligne }))), actives = toutes.filter((a) => a.la && a.etat === "actif"), arret = toutes.filter((a) => a.etat !== "actif" && a.etat !== "suspendue").length, susp = toutes.filter((a) => a.etat === "suspendue").length;
  const nom = (a) => appCatalogue(a.id)?.nom || a.id;
  return entiere("#/apps", `<h2 class="mq-nom">Apps</h2><p class="mq-valeur"><b class="chiffre">${actives.length}</b><span>en marche${arret ? ` · ${arret} à l'arrêt` : ""}${susp ? ` · ${pluriel(susp, "suspendue")}` : ""}</span></p>
    ${actives.length ? `<p class="mq-icones">${actives.slice(0, 4).map((a) => `<span class="app-icone mini" title="${esc(nom(a))}">${ic(appCatalogue(a.id)?.icone || "container")}</span>`).join("")}${actives.length > 4 ? `<span class="app-icone mini plus">+${actives.length - 4}</span>` : ""}</p>` : ""}
    <p class="mq-pied">${e.minecraft ? `${ic("pickaxe")}<span>${esc(texteMinecraft(e.minecraft))}</span>` : `<span>${actives.length ? esc(actives.slice(0, 3).map(nom).join(" · ")) : "Installe ta première app."}</span>`}</p>`);
}
function ventilo(e) {
  const v = e.ventilo || {};
  return entiere("#/reglages/ventilateur", `<h2 class="mq-nom">Ventilateur</h2><p class="mq-valeur"><b class="chiffre">${fini(v.vitesse) ? v.vitesse : 0}</b><span>% · ${v.pwm === false ? "non piloté, à fond" : v.test ? "test en cours" : esc(v.mode_nom)}</span></p>${jauge(v.vitesse, "accent")}
    <p class="mq-pied">${ic("thermometer")}<span>${v.noeud && fini(v.temp) ? `${NOM(v.noeud)} à ${Math.round(v.temp)} °C` : "Température inconnue"}</span></p>`);
}

const DESSINS = {
  tour, maintenant, aujourdhui, raccourcis, minuteurs, outils, stockage, reseau, apps, ventilo, donnees, pi: lesPi, postit: tuilePostit,
  niveau: (e) => entiere("#/scene/niveau", niveau(e) || `<p class="mq-calme">Ton niveau arrive demain.</p>`),
  modes: (e) => `<h2 class="mq-nom">Modes</h2>${bandeModes(e) || `<p class="mq-calme">Les modes ne sont pas disponibles.</p>`}`,
  routines: (e) => `<header><h2 class="mq-nom">Routines</h2>${S.affichage ? "" : `<a class="mq-lien" href="#/routines">Tout voir</a>`}</header>${bandeRoutines(e)}`,
  astuce: (e) => `<h2 class="mq-nom">À savoir</h2>${aSavoir(e, !S.affichage)}`,
};
const SANS_CADRE = ["minuteurs", "postit"];         // sur l'écran : leurs boutons sont déjà des tuiles

/** La grille. Rend aussi la liste des tuiles montrées (main.js et accueil.js en tirent ce qui doit rester ailleurs). */
export function plan(e) {
  const g = genre(), absentes = aSavoir(e, !S.affichage) ? [] : ["astuce"], l = visibles(g, absentes);
  const large = window.innerWidth, cols = S.affichage ? 12 : large <= 760 ? 2 : large < 1200 ? 6 : 12;
  return { ...placer(l, cols, S.affichage ? rangsEcran() : 999), cols };
}
export function mosaique(e, ligne = false) {
  const p = plan(e), px = S.affichage ? (window.innerHeight - (window.innerHeight <= 640 ? 130 : window.innerHeight <= 860 ? 160 : 190) - (ligne ? 54 : 0)) / Math.max(1, p.rangs) : 0;
  const html = p.places.map((x, i) => {
    const o = { ...x, lignes: S.affichage ? Math.max(1, Math.floor((x.h * px - 46) / (window.innerHeight <= 860 ? 36 : 56))) : x.t === "g" ? 7 : 4 };
    const nue = S.affichage && SANS_CADRE.includes(x.id);
    return `<article class="${nue ? "mq nue" : "carte mq"} mq-${x.id}${x.id === "maintenant" && enCours(e).length ? " vif" : ""} t-${x.t}" data-cle="mq-${x.id}" aria-label="${esc(TUILES[x.id][0])}" style="--i:${i};grid-area:${x.r + 1}/${x.c + 1}/span ${x.h}/span ${x.w}">${DESSINS[x.id](e, o)}</article>`;
  }).join("");
  return { html: `<section class="mosaique c${p.cols}" data-cle="mosaique" style="--rangs:${p.rangs}">${html || `<p class="mq-calme">Toutes les tuiles sont masquées. Touche « Arranger » pour en remettre.</p>`}</section>`, montrees: p.places.map((x) => x.id) };
}
export const montree = (id, e = S.etat) => Boolean(e) && plan(e).places.some((x) => x.id === id);
export const actionsTuiles = { "accueil-suite"({ q }) { if (q === "postit") toutPostit = !toutPostit; else deplie = !deplie; }, "accueil-pret"({ a }) { return TOUT_PRETS.includes(a) ? ACTIONS[a][2]() : undefined; } };

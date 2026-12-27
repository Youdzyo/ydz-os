// Page « Labo » (1.0.73) : tous les Pi côte à côte, la maison en pièces, les sondes, le bilan de sécurité, les connexions, les codes d'invité, la
// configuration à emporter. Pensée pour le téléphone d'abord.
//
// Rien n'est lu en continu : l'onglet ouvert relit sa route toutes les 15 s (les Pi, la maison, les sondes), ou à l'ouverture seulement (le reste).
// Tout ce qui vient de la tour passe par esc() ; états et genres sont pris dans des tables fermées. Les droits sont vérifiés par la tour.
import { esc, ic, octets, duree, ilYA } from "../outils.js";
import { S, btn, champ, interrupteur, toast, rendre, confirmer, choisir, ouvrir, enteteDialogue, jauge, vide } from "../noyau.js";
import { entete } from "../cadre.js";
import { agir, lire, rafraichirAuth, session } from "../api.js";
import { telecharger } from "../graphes-rapport.js";
import { ouvrirPrive } from "./sante.js";

const ONGLETS = [["pi", "Les Pi", "server"], ["maison", "Maison", "house"], ["sondes", "Sondes", "radio-tower"], ["securite", "Sécurité", "shield-check"], ["connexions", "Connexions", "key-round"],
  ["invites", "Invités", "users"], ["config", "Emporter", "archive"]];
const ROUTES = { pi: "/api/labo", maison: "/api/pieces", sondes: "/api/sondes", securite: "/api/bilan", connexions: "/api/connexions", invites: "/api/codes-invites", config: "/api/configuration" };
const VIVANTS = ["pi", "maison", "sondes"];                  // relus tant que l'onglet est ouvert
const SOUS_CODE = ["securite", "connexions", "invites"];     // sur l'écran de la tour : lus sur demande, oubliés ensuite

const liste = (v) => (Array.isArray(v) ? v : []);
const objet = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
const fini = (v) => typeof v === "number" && Number.isFinite(v);
const dans = (table, cle, defaut) => (typeof cle === "string" && Object.hasOwn(table, cle) ? table[cle] : defaut);
const s = (n) => (n > 1 ? "s" : "");
const nf = (v, d = 0) => (fini(v) ? v.toLocaleString("fr-FR", { maximumFractionDigits: d }) : "–");
const heure = (t) => (fini(t) && t > 0 ? new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : "–");
const quand = (t) => (fini(t) && t > 0 ? new Date(t * 1000).toLocaleString("fr-FR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–");
const bloc = (cle, icone, titre, corps, droite = "") => `<section class="carte bloc" data-cle="lb-${cle}"><header class="jn-tete"><h2 class="bloc-titre">${ic(icone)}${titre}</h2>${droite}</header>${corps}</section>`;
const note = (texte, icone = "info") => `<p class="note-fine">${ic(icone)}<span>${texte}</span></p>`;
const attendre = `<p class="note-fine">${ic("loader-circle", "tourne")}Un instant…</p>`;
const ETATS_PI = { ok: ["ok", "Tout va bien"], warn: ["warn", "À surveiller"], crit: ["crit", "Critique"], hors_ligne: ["crit", "Hors ligne"] };

const V = { d: {}, lu: {}, erreur: {}, tri: "etat", donnees: {} };
const surLaTour = () => Boolean(session.auth?.local) && !(session.demo && new URLSearchParams(location.search).get("ecran_tour") !== "1");

async function relire(o, force = false) {
  if (!force && V.d[o] && (!VIVANTS.includes(o) || Date.now() - V.lu[o] < 14000)) return;
  V.lu[o] = Date.now();
  try { V.d[o] = await lire(ROUTES[o]); V.erreur[o] = null; } catch (e) { V.erreur[o] = e.message; if (force && e.code !== "annule") throw e; }
  rendre();
}
async function envoyer(o, corps) {
  const r = await agir(ROUTES[o], corps);
  V.d[o] = { ...V.d[o], ...r };
  V.lu[o] = Date.now();
  rendre();
  return r;
}

// ------------------------------------------------------------------------------------------------ tous les Pi
const TRIS = { etat: ["Ce qui cloche", null], temp: ["Température", "temp"], cpu: ["Processeur", "cpu"], ram: ["Mémoire", "ram"], disque: ["Disque", "disque"], nom: ["Nom", null] };
function trier(l) {
  const [, cle] = TRIS[V.tri];
  if (V.tri === "nom") return [...l].sort((a, b) => String(a.affiche).localeCompare(String(b.affiche), "fr", { numeric: true }));
  return cle ? [...l].sort((a, b) => (fini(b[cle]) ? b[cle] : -1) - (fini(a[cle]) ? a[cle] : -1)) : l;
}
function unPi(p) {
  const e = dans(ETATS_PI, p.etat, ETATS_PI.warn);
  const mesure = (nom, v, unite, ton) => `<div class="lb-mesure"><dt>${nom}</dt><dd>${fini(v) ? `${nf(v)}${unite}` : "–"}</dd>${jauge(fini(v) ? v : 0, ton)}</div>`;
  const tonT = p.temp >= 80 ? "crit" : p.temp >= 70 ? "warn" : "accent";
  const lien = dans({ wifi: ["wifi", "Wi-Fi"], cable: ["cable", "Câble"] }, p.lien, null);
  return `<article class="carte lb-pi ${e[0]}" data-cle="lb-pi-${esc(p.nom)}" data-pi="${esc(p.nom)}">
    <header><div><h2>${esc(p.affiche)}</h2><small>${p.hub ? "Pi principal" : esc(p.nom)}</small></div><span class="pastille ${e[0]}"><i></i>${e[1]}</span></header>
    ${liste(p.alertes).length ? `<ul class="lb-alertes">${liste(p.alertes).slice(0, 3).map((a) => `<li>${ic("triangle-alert")}<span>${esc(a)}</span></li>`).join("")}</ul>` : ""}
    <dl class="lb-mesures">${mesure("Température", p.temp, " °C", tonT)}${mesure("Processeur", p.cpu, " %", "accent")}${mesure("Mémoire", p.ram, " %", p.ram >= 92 ? "crit" : "accent")}${mesure("Disque", p.disque, " %", p.disque >= 95 ? "crit" : p.disque >= 85 ? "warn" : "accent")}</dl>
    <footer>
      <span class="${p.retard ? "warn" : ""}">${ic(p.retard ? "download" : "badge-check")}YDZ OS ${esc(p.version || "?")}${p.retard ? ", en retard" : ""}</span>
      <span>${ic("layout-grid")}${fini(p.apps_actives) ? `${nf(p.apps_actives)} sur ${nf(p.apps)} app${s(p.apps)}` : `${nf(p.apps)} app${s(p.apps)}`}</span>
      ${lien ? `<span>${ic(lien[0])}${lien[1]}${p.pertes ? `, ${nf(p.pertes)} coupure${s(p.pertes)} en 1 h` : ""}</span>` : ""}
      <span>${ic("clock")}${p.en_ligne ? `allumé depuis ${duree(p.uptime)}` : fini(p.vu_s) ? `vu il y a ${duree(p.vu_s)}` : "jamais vu"}</span>
    </footer></article>`;
}
function ongletPi() {
  const d = V.d.pi;
  if (!d) return attendre;
  const l = trier(liste(d.pis)), mal = l.filter((p) => p.etat !== "ok").length;
  return `<div class="lb-barre"><p class="lb-resume">${mal ? `${ic("triangle-alert", "warn")}<b>${mal} Pi à regarder</b>` : `${ic("circle-check", "ok")}<b>${l.length > 1 ? `Les ${l.length} Pi vont bien` : "Ton Pi va bien"}</b>`}</p>
      ${l.length > 1 ? btn("lb-trier", `Trier : ${TRIS[V.tri][0].toLowerCase()}`, { icone: "sliders-horizontal", classe: "discret" }) : ""}</div>
    <div class="lb-pis">${l.map(unPi).join("")}</div>
    <label class="reglage en-ligne cadre"><span class="reglage-nom">Me prévenir si un Pi décroche souvent</span>${interrupteur("lb-type", d.alerte_wifi === true, { t: "wifi_noeud", o: "pi" }, "Prévenir si un Pi décroche souvent")}
      <small>4 pertes de contact en une heure : son Wi-Fi est peut-être instable. Un message par jour et par Pi au plus.</small></label>`;
}

// ------------------------------------------------------------------------------------------------ la maison
const GENRES_APP = { pi: "cpu", pc: "monitor", appareil: "smartphone" };
const ETATS_APP = { la: ["ok", "là"], absent: ["off", "absent"], inconnu: ["off", "?"] };
function unAppareil(a, piece) {
  const e = dans(ETATS_APP, a.etat, ETATS_APP.inconnu);
  return `<li><button type="button" data-action="lb-ranger" data-ref="${esc(a.ref)}" data-piece="${esc(piece || "")}" data-nom="${esc(a.nom)}">${ic(dans(GENRES_APP, a.genre, "smartphone"))}<span>${esc(a.nom)}</span><i class="lb-point ${e[0]}"></i><small>${e[1]}</small></button></li>`;
}
function ongletMaison() {
  const d = V.d.maison;
  if (!d) return attendre;
  const l = liste(d.pieces), r = liste(d.a_ranger);
  return `<div class="lb-barre"><p class="lb-resume">${ic("house")}<b>${l.length ? `${l.length} pièce${s(l.length)}` : "Ta maison, pièce par pièce"}</b></p>
      ${btn("lb-piece", "Ajouter une pièce", { icone: "plus", classe: l.length ? "discret" : "plein", off: l.length >= (objet(d.bornes).pieces || 12) })}</div>
    ${l.length ? `<div class="lb-pieces">${l.map((p, i) => { const la = liste(p.appareils).filter((a) => a.etat === "la").length; return `<section class="carte lb-piece" data-cle="lb-pc-${esc(p.id)}">
        <header>${ic(liste(d.icones).includes(p.icone) ? p.icone : "house")}<h2>${esc(p.nom)}</h2><small>${la ? `${la} là` : ""}</small>${btn("lb-piece-menu", "", { icone: "pencil", classe: "rond discret", titre: `Modifier ${p.nom}`, d: { id: p.id, i } })}</header>
        ${liste(p.appareils).length ? `<ul>${p.appareils.map((a) => unAppareil(a, p.id)).join("")}</ul>` : `<p class="lb-vide">Rien ici pour l'instant.</p>`}</section>`; }).join("")}</div>`
    : vide("house", "Aucune pièce", "Ajoute le salon, le bureau, ta chambre… puis ranges-y tes appareils.")}
    ${r.length ? `<section class="carte lb-piece lb-reste" data-cle="lb-reste"><header>${ic("circle-dashed")}<h2>À ranger</h2><small>${r.length}</small></header><ul>${r.map((a) => unAppareil(a)).join("")}</ul></section>` : ""}
    ${note(`Seuls tes Pi, tes PC et les appareils que tu as <a class="lien-texte" href="#/reseau">reconnus dans Réseau</a> sont proposés.${d.maj ? ` Présence relevée ${esc(ilYA(d.maj))}.` : ""}`)}`;
}
function editerPiece(p) {
  const d = V.d.maison, icones = liste(d?.icones);
  const dlg = ouvrir({
    classe: "etroit", donnees: { nom: p?.nom || "", icone: p?.icone || "house" },
    rendu: (x) => `${enteteDialogue(p ? "Modifier la pièce" : "Nouvelle pièce", { icone: "house" })}<div class="dlg-corps rt-corps">
      ${champ("nom", x.donnees.nom, { placeholder: "Salon", max: 24, label: "Nom de la pièce", entree: "lb-ok" })}
      <div class="rt-icones" role="radiogroup" aria-label="Icône">${icones.map((i) => `<button type="button" class="${i === x.donnees.icone ? "actif" : ""}" role="radio" aria-checked="${i === x.donnees.icone}" data-action="lb-icone" data-i="${esc(i)}" aria-label="${esc(i)}">${ic(i)}</button>`).join("")}</div></div>
      <footer class="dlg-pied">${p ? btn("lb-suppr", "Supprimer", { icone: "trash-2", classe: "danger-texte discret" }) : btn("fermer", "Annuler", { classe: "discret" })}${btn("lb-ok", "Enregistrer", { icone: "check", classe: "plein" })}</footer>`,
    actions: {
      "lb-icone"({ i }) { dlg.donnees.icone = i; },
      async "lb-ok"() { await envoyer("maison", { action: "piece", ...(p ? { id: p.id } : {}), nom: dlg.donnees.nom, icone: dlg.donnees.icone }); dlg.fermer(); },
      async "lb-suppr"() { if (await confirmer({ titre: `Supprimer « ${p.nom} » ?`, texte: "Ses appareils redeviennent « à ranger ».", libelle: "Supprimer" })) { await envoyer("maison", { action: "piece_supprimer", id: p.id }); dlg.fermer(); } },
    },
  });
}

// ------------------------------------------------------------------------------------------------ les sondes
const ETATS_SONDE = { ok: ["ok", "Répond"], ko: ["crit", "Ne répond pas"], attente: ["", "En attente"], arretee: ["off", "Éteinte"] };
const taux = (b) => (b && fini(b.pct) ? `${nf(b.pct, b.pct > 99 && b.pct < 100 ? 2 : 1)} %` : "–");
function uneSonde(c) {
  const e = dans(ETATS_SONDE, c.etat, ETATS_SONDE.attente), b = objet(c.bilans), h = liste(c.heures);
  const pannes = h.filter((x) => x && x[0] < x[1]).length;
  return `<article class="carte lb-sonde" data-cle="lb-so-${esc(c.id)}">
    <header><button type="button" class="lb-titre" data-action="lb-cible" data-id="${esc(c.id)}"><b>${esc(c.nom)}</b><small>${c.adresse === undefined ? "adresse cachée sur cet écran" : esc(c.adresse)}${c.port ? ` · port ${nf(c.port).replace(/\s/g, "")}` : ""}</small></button><span class="pastille ${e[0]}"><i></i>${e[1]}</span></header>
    <div class="lb-heures" role="img" aria-label="24 dernières heures : ${pannes ? `${pannes} heure${s(pannes)} avec une panne` : h.some(Boolean) ? "aucune panne" : "pas encore de sonde"}">${h.map((x) => `<i class="${!x ? "" : x[0] === x[1] ? "ok" : x[0] ? "warn" : "crit"}"></i>`).join("")}</div>
    <p class="lb-heures-aide"><span>il y a 24 h</span><span>maintenant</span></p>
    <dl class="lb-taux"><div><dt>24 h</dt><dd>${taux(b.j1)}</dd></div><div><dt>7 jours</dt><dd>${taux(b.j7)}</dd></div><div><dt>30 jours</dt><dd>${taux(b.j30)}</dd></div><div><dt>Réponse</dt><dd>${fini(b.j1?.ms) ? `${nf(b.j1.ms)} ms` : "–"}</dd></div></dl>
    ${c.etat === "ko" && c.raison ? `<p class="lb-raison">${ic("circle-x")}${esc(c.raison.charAt(0).toUpperCase() + c.raison.slice(1))}${c.t ? `, ${esc(ilYA(c.t))}` : ""}</p>` : ""}
    <p class="lb-pied">Toutes les ${nf(c.intervalle_reel_min)} min${c.code ? ` · code ${nf(c.code)}` : ""}${c.internet && c.cout_jour ? ` · ≈ ${octets(c.cout_jour)} par jour` : c.internet ? "" : " · à la maison, sans 4G"}</p>
  </article>`;
}
function ongletSondes() {
  const d = V.d.sondes;
  if (!d) return attendre;
  const l = liste(d.cibles);
  return `<div class="lb-barre"><p class="lb-resume">${ic("radio-tower")}<b>${l.length ? `${l.length} cible${s(l.length)} sur ${nf(objet(d.bornes).cibles)}` : "Aucune cible"}</b></p>${btn("lb-cible", "Ajouter une cible", { icone: "plus", classe: l.length ? "discret" : "plein", off: l.length >= (objet(d.bornes).cibles || 12) })}</div>
    ${l.length ? `<div class="lb-sondes">${l.map(uneSonde).join("")}</div>` : vide("radio-tower", "Ta box, ton NAS, un site", "La tour vérifie de temps en temps qu'ils répondent, et garde l'historique. Rien n'est contacté tant que tu n'ajoutes pas de cible.")}
    ${l.length ? `<label class="reglage en-ligne cadre"><span class="reglage-nom">Me prévenir quand une cible tombe ou revient</span>${interrupteur("lb-type", d.alerte === true, { t: "sonde", o: "sondes" }, "Prévenir quand une cible tombe")}<small>Après deux échecs de suite. Si plusieurs tombent ensemble : un seul message. Une cible instable (3 changements en une heure) : un message, puis 6 heures de silence.</small></label>` : ""}
    ${note(d.cout_jour ? `Tes cibles sur Internet coûtent environ <b>${octets(d.cout_jour)} par jour</b> de 4G, soit ${octets(d.cout_jour * 30)} par mois.${d.economie ? " Économie de données allumée : une sonde par heure pour celles-là." : ""} Le compteur de <a class="lien-texte" href="#/reglages/donnees">Données 4G</a> les compte.` : "Une cible de la maison ne coûte pas de 4G.", "signal")}`;
}
function editerCible(c) {
  const d = V.d.sondes;
  const dlg = ouvrir({
    classe: "etroit", donnees: { nom: c?.nom || "", type: c?.type || "http", adresse: c?.adresse || "", port: c?.port ? String(c.port) : "", min: c?.intervalle_min || 5, actif: c ? c.actif : true },
    rendu: ({ donnees: x }) => `${enteteDialogue(c ? "Modifier la cible" : "Nouvelle cible", { icone: "radio-tower" })}<div class="dlg-corps rt-corps">
      <div class="jn-reglage"><p>Nom</p>${champ("nom", x.nom, { placeholder: "Ma box", max: 30, label: "Nom" })}</div>
      <div class="jn-reglage"><p>Comment vérifier</p><div class="segments"><button type="button" class="${x.type === "http" ? "actif" : ""}" data-action="lb-type-sonde" data-t="http" aria-pressed="${x.type === "http"}">Une page web</button><button type="button" class="${x.type === "tcp" ? "actif" : ""}" data-action="lb-type-sonde" data-t="tcp" aria-pressed="${x.type === "tcp"}">Un port</button></div></div>
      <div class="jn-reglage"><p>${x.type === "http" ? "Adresse de la page" : "Adresse et port"}</p><div class="${x.type === "tcp" ? "lb-deux" : ""}">${champ("adresse", x.adresse, { placeholder: x.type === "http" ? "https://exemple.fr" : "192.168.1.1", max: 300, label: "Adresse" })}${x.type === "tcp" ? champ("port", x.port, { placeholder: "443", max: 5, chiffres: true, label: "Port" }) : ""}</div>
        ${note(x.type === "http" ? "La tour demande seulement « es-tu là ? » : ni la page, ni ses redirections ne sont lues. En https, elle ne vérifie pas que c'est le bon serveur." : "La tour ouvre une connexion et la referme aussitôt.")}${note(`Pour une app de la tour, regarde <a class="lien-texte" href="#/apps/sante">Santé des apps</a> : la tour ne se sonde pas elle-même.`, "layout-grid")}</div>
      <div class="jn-reglage"><p>Toutes les</p><div class="rt-choix">${liste(d?.intervalles).map((m) => `<button type="button" class="${m === x.min ? "actif" : ""}" data-action="lb-min" data-m="${nf(m)}">${m === 60 ? "1 h" : `${nf(m)} min`}</button>`).join("")}</div></div>
      ${c ? `<label class="reglage en-ligne"><span class="reglage-nom">Allumée</span>${interrupteur("lb-actif", x.actif, {}, "Allumée")}</label>` : ""}</div>
      <footer class="dlg-pied">${c ? btn("lb-suppr", "Retirer", { icone: "trash-2", classe: "danger-texte discret" }) : btn("fermer", "Annuler", { classe: "discret" })}${btn("lb-ok", "Enregistrer", { icone: "check", classe: "plein" })}</footer>`,
    actions: {
      "lb-type-sonde"({ t }) { dlg.donnees.type = t === "tcp" ? "tcp" : "http"; dlg.donnees.adresse = ""; },
      "lb-min"({ m }) { dlg.donnees.min = Number(m); },
      "lb-actif"() { dlg.donnees.actif = !dlg.donnees.actif; },
      async "lb-ok"() {
        const x = dlg.donnees;
        await envoyer("sondes", { action: "cible", ...(c ? { id: c.id } : {}), nom: x.nom, type: x.type, adresse: x.adresse.trim(), port: x.type === "tcp" ? Number(x.port) || 0 : null, intervalle_min: x.min, actif: x.actif });
        dlg.fermer();
      },
      async "lb-suppr"() { if (await confirmer({ titre: `Retirer « ${c.nom} » ?`, texte: "Son historique est effacé.", libelle: "Retirer" })) { await envoyer("sondes", { action: "supprimer", id: c.id }); dlg.fermer(); } },
    },
  });
}

// ------------------------------------------------------------------------------------------------ le bilan de sécurité
const ETATS_POINT = { mauvais: ["circle-x", "crit", "à corriger"], revoir: ["triangle-alert", "warn", "à revoir"], non_verifie: ["circle-help", "", "non vérifié"], info: ["info", "", "pour info"], ok: ["circle-check", "ok", "bon"] };
const ORDRE_POINTS = ["mauvais", "revoir", "non_verifie", "info", "ok"];
const LIENS = /^(sante|terminal|apps|ecran|routines|labo\/[a-z]{1,12}|reglages\/[a-z-]{1,24})$/;
const PORTEES = { partout: "ouvert à toute la maison", reseau: "ouvert sur une adresse de la maison", tailscale: "Tailscale seulement", tour: "la tour seulement" };
function unPoint(p) {
  const e = dans(ETATS_POINT, p.etat, ETATS_POINT.non_verifie), ouvert = V.donnees[`pt-${p.id}`];
  return `<li class="${e[1]}" data-cle="lb-pt-${esc(p.id)}" data-etat="${esc(p.etat)}">${ic(e[0])}<div><b>${esc(p.nom)}</b><em>${e[2]}</em><small>${esc(p.texte)}</small>${p.conseil ? `<p>${esc(p.conseil)}</p>` : ""}
    ${liste(p.details).length ? `<button type="button" class="lien-texte" data-action="lb-plier" data-k="pt-${esc(p.id)}" aria-expanded="${Boolean(ouvert)}">${ouvert ? "Replier" : `Voir le détail (${p.details.length})`}</button>${ouvert ? `<ul class="sa-details">${p.details.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}` : ""}
    ${p.lien && LIENS.test(p.lien) && p.etat !== "ok" ? `<a class="lien-texte" href="#/${p.lien}">Ouvrir le réglage</a>` : ""}</div></li>`;
}
function ongletSecurite() {
  const d = V.d.securite;
  if (!d) return sousCode("securite", "shield-check", "Bilan de sécurité", "Il dit où sont les points faibles : le code est demandé.");
  const pts = ORDRE_POINTS.flatMap((e) => liste(d.points).filter((p) => p.etat === e)), aVoir = pts.filter((p) => !["ok", "info"].includes(p.etat)), infos = pts.filter((p) => p.etat === "info"), bons = pts.filter((p) => p.etat === "ok");
  const n = fini(d.note) ? d.note : 0, ton = n >= 80 ? "ok" : n >= 50 ? "warn" : "crit";
  const c = V.d.confirmations;
  return `<section class="carte bloc lb-note ${ton}" data-cle="lb-note"><b class="lb-chiffre">${nf(n)}<small>/ 100</small></b><div><h2>${n >= 80 ? "Ta tour est bien protégée" : n >= 50 ? "Quelques points à revoir" : "Un point important à corriger"}</h2>
      <p class="texte">${nf(d.sur)} points regardés${d.non_verifies ? `, dont <b>${nf(d.non_verifies)} non vérifié${s(d.non_verifies)}</b> : ${d.non_verifies > 1 ? "ils ne rapportent" : "il ne rapporte"} rien` : ""}. Relevé ${esc(ilYA(d.t))}.</p></div>${btn("lb-relire", "Refaire", { icone: "refresh-cw", classe: "discret", d: { o: "securite" } })}</section>
    <div class="jn-deux"><div class="jn-col">
      ${aVoir.length ? bloc("avoir", "triangle-alert", "À regarder", `<ul class="controles lb-points">${aVoir.map(unPoint).join("")}</ul>`) : ""}
      ${bloc("bons", "circle-check", `Bon (${bons.length})`, `<ul class="controles lb-points">${bons.map(unPoint).join("")}</ul>`)}</div>
    <div class="jn-col">
      ${bloc("infos", "info", "Bon à savoir", `<ul class="controles lb-points">${infos.map(unPoint).join("")}</ul>`)}
      ${bloc("ports", "network", "Ports ouverts sur la tour", d.ports ? `<ul class="lb-ports">${liste(d.ports).map((p) => `<li class="${p.qui === "autre" && p.portee !== "tour" ? "warn" : ""}"><b>${esc(p.port)}</b><span>${esc(p.nom)}<small>${dans(PORTEES, p.portee, "")}</small></span></li>`).join("")}</ul>${note("Lus sur la tour elle-même : aucun balayage du réseau ni d'Internet.")}` : note("La tour n'a pas pu lire cette liste : non vérifié.", "circle-help"))}
      ${bloc("confirmations", "shield-alert", "Double confirmation", c ? `<p class="texte">Ce qui efface un journal, un historique, une mémoire ou des données d'app demande toujours un second geste, que la tour vérifie. Pour le reste, choisis :</p>
        ${liste(c.actions).filter((a) => a.reglable).map((a) => `<label class="reglage en-ligne"><span class="reglage-nom">${esc(a.nom)}</span>${interrupteur("lb-confirmer", a.actif, { id: a.id }, a.nom)}</label>`).join("")}
        <details class="rt-ouvrir"><summary>Toujours confirmé (${liste(c.actions).filter((a) => !a.reglable).length})</summary><ul class="rt-puces-texte">${liste(c.actions).filter((a) => !a.reglable).map((a) => `<li>${esc(a.nom)}</li>`).join("")}<li>Formater un disque (une phrase à retaper)</li></ul></details>` : attendre)}</div></div>`;
}
/** Sur l'écran de la tour, ce qui demande le code n'est pas lu tout seul. */
const sousCode = (o, icone, titre, texte) => (V.erreur[o] || surLaTour() ? vide(icone, titre, esc(V.erreur[o] && !surLaTour() ? V.erreur[o] : texte), btn("lb-relire", "Ouvrir avec le code", { icone: "lock-open", classe: "plein", d: { o } })) : attendre);

// ------------------------------------------------------------------------------------------------ les connexions
const QUOI = { ouverture: ["lock-open", "Session ouverte", "ok"], echec: ["circle-x", "Code refusé", "crit"], bloque: ["shield-ban", "Essai bloqué", "crit"], fin: ["lock", "Session finie", ""], invite_cree: ["users", "Code d'invité créé", ""],
  invite_ouverture: ["users", "Invité entré", "ok"], invite_echec: ["circle-x", "Code d'invité refusé", "crit"], invite_fin: ["users", "Invité parti", ""], invite_revoque: ["users", "Code d'invité retiré", ""], jeton_cree: ["mic", "Raccourci Siri créé", ""],
  jeton_usage: ["mic", "Raccourci Siri utilisé", ""], jeton_revoque: ["mic", "Raccourci Siri retiré", ""], efface: ["trash-2", "Journal effacé", ""] };
const RAISONS = { inactivite: "sans activité", cachee: "app cachée", duree: "au bout de 12 h", deconnexion: "verrouillée à la main", partout: "déconnectée partout", code: "code changé", fermee: "fermée d'ici", place: "remplacée", revoque: "code retiré", expire: "code terminé" };
const ICONES_APP = { iPhone: "smartphone", iPad: "tablet", Android: "smartphone", Mac: "laptop", Windows: "monitor", Linux: "monitor", "Raccourci Siri": "mic", "Écran de la tour": "tv", "Commande de la tour": "terminal", Autre: "globe" };
const ou = (i) => (i.ou === "ecran" ? "sur place" : i.ou === "distance" ? "par l'accès à distance" : `${i.ou === "tailscale" ? "Tailscale" : "maison"}${i.ip ? ` · ${esc(i.ip)}` : ""}`);
function ongletConnexions() {
  const d = V.d.connexions;
  if (!d) return sousCode("connexions", "key-round", "Journal des connexions", "Qui est entré, d'où et quand : le code est demandé.");
  const l = liste(d.sessions), j = liste(d.journal), n = V.donnees.lignes || 40, m = objet(d.verrou).inactivite_min;
  return `<div class="jn-deux"><div class="jn-col">${bloc("sessions", "lock-open", "Ouvertes en ce moment", l.length ? `<ul class="lb-sessions">${l.map((x) => { const i = objet(x.infos); return `<li>${ic(dans(ICONES_APP, i.appareil, "globe"))}<span><b>${esc(i.appareil || "Autre")}${x.invite ? ` <em class="pastille accent">Invité : ${esc(x.invite)}</em>` : x.moi ? ` <em class="pastille ok">cet appareil</em>` : ""}</b><small>${ou(i)} · depuis ${duree(Math.max(0, Date.now() / 1000 - x.debut))}</small></span>${x.moi ? "" : btn("lb-fermer", "Fermer", { classe: "petit discret", d: { id: x.id } })}</li>`; }).join("")}</ul>` : note("Aucune session ouverte."))}
      <a class="carte bloc sa-lien" href="#/reglages/code-pin">${ic("timer-reset")}<span><b>Verrouillage automatique</b><small>${m ? `Un appareil se reverrouille après ${nf(m)} minutes sans rien faire` : "Jamais tout seul (12 heures au plus)"}</small></span>${ic("chevron-right", "pale")}</a></div>
    ${bloc("journal", "scroll-text", "30 derniers jours", j.length ? `<ol class="lb-journal">${j.slice(0, n).map((e) => { const q = dans(QUOI, e.quoi, ["info", "Autre", ""]); return `<li class="${q[2]}">${ic(q[0])}<span><b>${q[1]}${e.nom ? ` : ${esc(e.nom)}` : ""}${e.n > 1 ? ` <em>${nf(e.n)} fois</em>` : ""}</b><small>${e.plusieurs ? "Plusieurs adresses" : `${esc(e.appareil)}, ${ou(e)}`}${e.n > 1 && e.depuis < e.t ? ` · de ${heure(e.depuis)} à ${heure(e.t)}` : ""}${e.raison ? ` · ${dans(RAISONS, e.raison, "")}` : ""}</small></span><time>${esc(quand(e.t))}</time></li>`; }).join("")}</ol>
      ${j.length > n ? `<div class="actions">${btn("lb-plus", "Voir plus", { classe: "discret" })}</div>` : ""}` : note("Rien pour l'instant."), j.length ? btn("lb-effacer", "", { icone: "trash-2", classe: "rond discret", titre: "Effacer le journal" }) : "")}</div>
    ${note("Jamais un code, même faux. Le genre d'appareil est celui que le navigateur annonce : une indication, pas une preuve. Un même appareil fait une ligne par jour.", "shield-check")}`;
}

// ------------------------------------------------------------------------------------------------ les codes d'invité
const DUREES = { "1h": "1 heure", "3h": "3 heures", "6h": "6 heures", "1j": "1 jour", "3j": "3 jours", "7j": "7 jours" };
const ICONES_DROIT = { accueil: "house", musique: "music", minuteur: "timer", message: "message-square", jeu: "gamepad-2" };
function ongletInvites() {
  const d = V.d.invites;
  if (!d) return sousCode("invites", "users", "Codes d'invité", "Donner un accès à quelqu'un : le code est demandé.");
  const l = liste(d.codes);
  return `<div class="lb-barre"><p class="lb-resume">${ic("users")}<b>${l.length ? `${l.length} code${s(l.length)} en cours` : "Aucun code en cours"}</b></p>${btn("lb-inviter", "Inviter quelqu'un", { icone: "plus", classe: l.length ? "discret" : "plein", off: l.length >= (d.max || 3) })}</div>
    ${l.length ? `<div class="lb-codes">${l.map((c) => `<article class="carte bloc" data-cle="lb-ci-${esc(c.id)}"><header class="jn-tete"><h2 class="bloc-titre">${ic("users")}${esc(c.nom)}</h2><span class="pastille accent">${c.sessions ? `${nf(c.sessions)} connecté${s(c.sessions)}` : "pas encore utilisé"}</span></header>
      <ul class="lb-droits">${liste(d.droits).filter((x) => liste(c.droits).includes(x.id)).map((x) => `<li>${ic(dans(ICONES_DROIT, x.id, "check"))}${esc(x.nom)}</li>`).join("")}</ul>
      <p class="lb-pied">Jusqu'au ${esc(quand(c.fin))}</p><div class="actions">${btn("lb-retirer", "Retirer maintenant", { icone: "circle-x", classe: "discret danger-texte", d: { id: c.id, nom: c.nom } })}</div></article>`).join("")}</div>`
    : vide("users", "Un code pour un ami", "Il ouvre une petite page sur son téléphone, avec seulement ce que tu coches, pour la durée que tu choisis.")}
    ${note("Un invité n'a jamais tes réglages, tes apps, tes fichiers, tes journaux, ni le terminal. Son code ne marche pas à la place du tien.", "shield-check")}`;
}
function inviter() {
  const d = V.d.invites;
  const dlg = ouvrir({
    classe: "etroit", donnees: { nom: "", duree: "3h", droits: { accueil: true } },
    rendu: ({ donnees: x }) => `${enteteDialogue("Inviter quelqu'un", { icone: "users" })}<div class="dlg-corps rt-corps">
      <div class="jn-reglage"><p>Pour qui ?</p>${champ("nom", x.nom, { placeholder: "Sam", max: 24, label: "Nom de l'invité" })}</div>
      <div class="jn-reglage"><p>Pendant</p><div class="rt-choix">${liste(d.durees).map((v) => `<button type="button" class="${v === x.duree ? "actif" : ""}" data-action="lb-duree" data-v="${esc(v)}">${dans(DUREES, v, esc(v))}</button>`).join("")}</div></div>
      <div class="jn-reglage"><p>Il pourra</p>${liste(d.droits).map((p) => `<label class="reglage en-ligne"><span class="reglage-nom">${esc(p.nom)}</span>${interrupteur("lb-droit", x.droits[p.id] === true, { id: p.id }, p.nom)}<small>${esc(p.aide)}</small></label>`).join("")}</div></div>
      <footer class="dlg-pied">${btn("fermer", "Annuler", { classe: "discret" })}${btn("lb-ok", "Créer le code", { icone: "key-round", classe: "plein", off: !Object.values(x.droits).some(Boolean) })}</footer>`,
    actions: {
      "lb-duree"({ v }) { dlg.donnees.duree = v; },
      "lb-droit"({ id }) { dlg.donnees.droits[id] = !dlg.donnees.droits[id]; },
      async "lb-ok"() {
        const x = dlg.donnees;
        const r = await agir("/api/codes-invites", { action: "creer", nom: x.nom, duree: x.duree, droits: Object.keys(x.droits).filter((k) => x.droits[k]) });
        V.d.invites = { ...r, code: undefined };
        dlg.fermer();
        montrerCode(String(r.code || ""), x.nom);
      },
    },
  });
}
function montrerCode(code, nom) {
  ouvrirPrive({
    classe: "etroit",
    rendu: () => `${enteteDialogue(`Le code de ${esc(nom)}`, { icone: "key-round", sous: "Il n'est montré qu'une fois." })}<div class="dlg-corps lb-code"><p class="lb-gros-code" data-code>${esc(code.replace(/^(\d{4})/, "$1 "))}</p>
      <ol class="rt-puces-texte"><li>Son téléphone est sur ton Wi-Fi.</li><li>Il ouvre <b>${esc(location.host)}</b>.</li><li>Il touche <b>« J'ai un code d'invité »</b> et tape ce code.</li></ol></div>
      <footer class="dlg-pied">${btn("fermer", "C'est noté", { classe: "plein" })}</footer>`,
  });
}

// ------------------------------------------------------------------------------------------------ la configuration
/** Une indication, pendant qu'on tape ; c'est la tour qui accepte ou refuse (mots courants, suites de clavier, répétitions, noms de la maison). */
function solidite(t, min) {
  if (!t) return "";
  const mots = new Set((t.toLowerCase().match(/\p{L}{3,}/gu) || []).map((x) => x.replace(/^(.+?)\1+$/, "$1"))), n = t.length < min ? 0 : Math.min(3, mots.size - 1);
  const [ton, dit] = n >= 3 ? ["ok", "Solide"] : n === 2 ? ["ok", "Correcte. Un mot de plus la rend solide"] : ["warn", t.length < min ? `Encore ${min - t.length} caractère${s(min - t.length)}` : "Faible : prends au moins trois mots sans rapport"];
  return `<p class="lb-solidite ${ton}" data-n="${Math.max(0, n)}" role="status"><i></i><i></i><i></i><span>${dit}</span></p>`;
}
function ongletConfig() {
  const d = V.d.config;
  if (!d) return attendre;
  const a = d.annulable, nom = (i) => liste(d.sections).find((x) => x.id === i)?.nom || i;
  return `<div class="jn-deux"><div class="jn-col">
    ${bloc("exporter", "hard-drive-download", "Emporter mes réglages", `<p class="texte">Un fichier chiffré avec une phrase que tu choisis, pour les retrouver sur un autre Pi.</p>
      <div class="jn-reglage"><p>Ta phrase</p>${champ("phrase", V.donnees.phrase, { type: "secret", placeholder: "Quelques mots sans rapport entre eux", max: 200, label: "Phrase de chiffrement", rendre: true })}</div>
      ${solidite(V.donnees.phrase || "", d.phrase_min)}
      ${note(`${nf(d.phrase_min)} caractères au moins. Sans elle, le fichier est illisible : la tour ne la garde pas.`, "key-round")}
      <div class="actions">${btn("lb-exporter", "Créer le fichier", { icone: "download", classe: "plein", off: (V.donnees.phrase || "").length < d.phrase_min })}</div>`)}
    ${bloc("importer", "hard-drive-upload", "Reprendre un fichier", `<p class="texte">Tu vois d'abord tout ce qui changerait. Rien n'est appliqué sans ton accord.</p><div class="actions"><label class="btn">${ic("folder")}<span>Choisir le fichier</span><input type="file" accept=".json,application/json" data-fichier="lb-fichier" class="visuel-cache"></label></div>`)}
    ${a ? bloc("annuler", "undo-2", "Dernier import", `<p class="texte">${esc(quand(a.t))} : ${liste(a.sections).map((i) => esc(nom(i))).join(", ")}.</p>${note("Annuler remet ces réglages comme ils étaient juste avant. Possible une seule fois.")}<div class="actions">${btn("lb-annuler", "Annuler cet import", { icone: "undo-2" })}</div>`) : ""}</div>
    <div class="jn-col">${bloc("dedans", "circle-check", "Dans le fichier", `<ul class="lb-coches">${liste(d.sections).map((x) => `<li>${ic("check")}<span>${esc(x.nom)}${x.note ? `<small>${esc(x.note)}</small>` : ""}</span></li>`).join("")}</ul>`)}
    ${bloc("dehors", "circle-slash", "Jamais dans le fichier", `<ul class="lb-coches non">${liste(d.non_emporte).map((x) => `<li>${ic("x")}<span>${esc(x)}</span></li>`).join("")}</ul>${note("Ce n'est pas une sauvegarde complète : garde aussi la sauvegarde vers ton PC.")}`)}</div></div>`;
}
function demanderPhrase(texte) {
  const dlg = ouvrir({
    classe: "etroit", donnees: { phrase: "" },
    rendu: ({ donnees: x }) => `${enteteDialogue("La phrase de ce fichier", { icone: "key-round" })}<div class="dlg-corps rt-corps">${champ("phrase", x.phrase, { type: "secret", max: 200, label: "Phrase", entree: "lb-ok", placeholder: "Celle choisie à la création" })}</div>
      <footer class="dlg-pied">${btn("fermer", "Annuler", { classe: "discret" })}${btn("lb-ok", "Lire le fichier", { icone: "lock-open", classe: "plein" })}</footer>`,
    actions: { async "lb-ok"() { const r = await agir("/api/configuration", { action: "apercu", fichier: texte, phrase: dlg.donnees.phrase }); dlg.fermer(); montrerApercu(r); } },
  });
}
function montrerApercu(r) {
  const l = liste(r.sections), utiles = l.filter((x) => x.nb > 0);
  const dlg = ouvrir({
    classe: "large", donnees: { choix: Object.fromEntries(utiles.map((x) => [x.id, false])), ouvert: {} },
    rendu: ({ donnees: x }) => { const n = Object.values(x.choix).filter(Boolean).length; return `${enteteDialogue("Ce qui changerait", { icone: "file-search", sous: r.t ? `Fichier créé le ${esc(quand(r.t))}` : "" })}<div class="dlg-corps lb-apercu">
      ${utiles.length ? `<p class="texte">Coche ce que tu veux reprendre. Chaque section cochée <b>remplace</b> la tienne.</p>` : `<p class="bandeau ok">${ic("circle-check")}Tout est déjà pareil sur cette tour.</p>`}
      ${l.map((p) => `<section data-cle="lb-ap-${esc(p.id)}" class="${p.nb ? "" : "pareil"}"><header>${p.nb ? interrupteur("lb-choix", x.choix[p.id], { id: p.id }, p.nom) : ic("check", "pale")}<div><b>${esc(p.nom)}</b><small>${p.nb ? `${nf(p.nb)} changement${s(p.nb)}` : "Rien ne change"}${p.nb_refuses ? ` · ${nf(p.nb_refuses)} ligne${s(p.nb_refuses)} refusée${s(p.nb_refuses)}` : ""}</small></div>
        ${p.nb || p.nb_refuses ? btn("lb-voir", x.ouvert[p.id] ? "Replier" : "Voir", { classe: "petit discret", d: { id: p.id } }) : ""}</header>
        ${x.ouvert[p.id] ? `<ul>${liste(p.changements).map((c) => `<li class="${/^Retiré/.test(c) ? "moins" : /^Ajouté/.test(c) ? "plus" : ""}">${esc(c)}</li>`).join("")}${p.nb > liste(p.changements).length ? "<li>…</li>" : ""}${liste(p.refuses).map((c) => `<li class="refus">Refusé : ${esc(c)}</li>`).join("")}</ul>${p.note ? note(esc(p.note)) : ""}` : ""}</section>`).join("")}</div>
      <footer class="dlg-pied">${btn("fermer", "Fermer", { classe: "discret" })}${utiles.length ? btn("lb-importer", n ? `Importer ${n} section${s(n)}` : "Importer", { icone: "check", classe: "plein", off: !n }) : ""}</footer>`; },
    actions: {
      "lb-choix"({ id }) { dlg.donnees.choix[id] = !dlg.donnees.choix[id]; },
      "lb-voir"({ id }) { dlg.donnees.ouvert[id] = !dlg.donnees.ouvert[id]; },
      async "lb-importer"() {
        try {
          await agir("/api/configuration", { action: "importer", apercu: r.apercu, sections: Object.keys(dlg.donnees.choix).filter((k) => dlg.donnees.choix[k]) });
        } catch (e) {
          if (e.code !== "apercu_change" || !e.donnees?.apercu) throw e;      // rien n'a été importé : la tour rend un aperçu refait
          dlg.fermer();
          toast(e.message, "erreur");
          montrerApercu(e.donnees.apercu);
          return;
        }
        dlg.fermer();
        toast("Réglages repris. Tu peux encore annuler.", "ok");
        await relire("config", true);
      },
    },
  });
}

// ------------------------------------------------------------------------------------------------ la page d'état des visiteurs (Réglages › Espace visiteurs)
export function cartePageEtat(vue) {
  const p = vue.visiteur?.page;
  if (!p) return vue.visiteur?.lien_cache ? `<div class="carte bloc" data-cle="vi-page"><h2 class="bloc-titre">${ic("lock")}Lien secret et page d'état</h2><p class="texte">Cachés sur cet écran : le code est demandé.</p><div class="actions">${btn("pe-ouvrir", "Voir avec le code", { icone: "lock-open" })}</div></div>` : "";
  const a = objet(p.apercu), m = vue.donnees.peMessage ?? p.message ?? "";
  const ligne = (k, nom, aide, off = false) => `<label class="reglage en-ligne"><span class="reglage-nom">${nom}</span>${interrupteur("pe-case", p[k] === true && !off, { k }, nom)}<small>${aide}</small></label>`;
  return `<div class="carte bloc" data-cle="vi-page"><h2 class="bloc-titre">${ic("activity")}Page d'état</h2>
    <p class="texte">Une seconde page, toute simple, avec seulement ce que tu coches. Éteinte, elle est introuvable.</p>
    ${ligne("actif", "Montrer la page d'état", vue.visiteur.actif ? "Elle vit dans l'espace visiteurs, avec le même lien secret." : "Elle ne sera visible que quand l'espace visiteurs sera ouvert.")}
    ${p.actif ? `${ligne("tour", "« Tout va bien » ou « Souci en cours »", "Sans dire quoi, ni où.")}${ligne("jeu", "Serveur de jeu en marche ou non", "Son nom, et s'il tourne.")}${p.jeu ? ligne("adresse", "… et comment le rejoindre", "L'adresse que tu as choisie dans « Adresse Minecraft », et aucune autre.") : ""}
    <div class="jn-reglage"><p>Un message de toi</p><div class="ligne-champ"><input class="champ" type="text" value="${esc(m)}" data-champ="peMessage" data-entree="pe-message" placeholder="Serveur ouvert ce week-end" maxlength="${nf(p.message_max)}" aria-label="Message de la page d'état">${btn("pe-message", "Enregistrer", { icone: "check" })}</div></div>
    <div class="lb-vitrine" data-cle="pe-vitrine"><small>Ce qu'ils verront</small>${typeof a.tout_va_bien === "boolean" ? `<p><i class="lb-point ${a.tout_va_bien ? "ok" : "warn"}"></i><b>${a.tout_va_bien ? "Tout va bien" : "Souci en cours"}</b></p>` : ""}${a.message ? `<p>${esc(a.message)}</p>` : ""}${liste(a.jeux).map((j) => `<p>${ic("gamepad-2")}<span>${esc(j.nom)} : ${j.en_ligne ? "en marche" : "éteint"}${j.adresse ? ` · ${esc(j.adresse)}` : ""}</span></p>`).join("")}${Object.keys(a).length < 2 ? "<p>Rien pour l'instant : coche au moins une ligne.</p>" : ""}</div>
    ${p.lien ? `<div class="lien-visiteur"><code>${esc(p.lien)}</code></div><div class="actions">${btn("vi-copier", "Copier le lien", { icone: "copy", d: { url: p.lien } })}</div>` : ""}` : ""}</div>`;
}
export const actionsPageEtat = {
  async "pe-ouvrir"() { this.visiteur = await lire("/api/visiteur?complet=1"); },
  async "pe-case"({ k }) { this.visiteur = await agir("/api/visiteur", { page: { [k]: !(this.visiteur?.page?.[k] === true) } }); },
  async "pe-message"() { this.visiteur = await agir("/api/visiteur", { page: { message: this.donnees.peMessage ?? "" } }); this.donnees.peMessage = undefined; toast("Message enregistré.", "ok"); },
};

// ------------------------------------------------------------------------------------------------ la vue
const PAGES = { pi: ongletPi, maison: ongletMaison, sondes: ongletSondes, securite: ongletSecurite, connexions: ongletConnexions, invites: ongletInvites, config: ongletConfig };
const vue = {
  donnees: V.donnees, onglet: "pi", oubli: null,
  entrer(args) {
    const o = Object.hasOwn(PAGES, args?.[0] || "") ? args[0] : "pi";
    this.onglet = o;
    if (SOUS_CODE.includes(o) || o === "config") V.d[o] = null;      // relu à chaque visite
    setTimeout(() => {      // la page est posée : l'onglet choisi vient au milieu de la barre
      const barre = document.querySelector(".lb-onglets"), a = barre?.querySelector(".actif");
      if (a) barre.scrollLeft = a.offsetLeft - barre.offsetLeft - (barre.clientWidth - a.offsetWidth) / 2;
    }, 60);
  },
  sortir() { for (const o of SOUS_CODE) V.d[o] = null; V.d.confirmations = null; delete V.donnees.phrase; clearTimeout(this.oubli); },
  async charger() {
    const o = this.onglet;
    if (SOUS_CODE.includes(o) && (surLaTour() || V.erreur[o] && !V.d[o])) return;
    await relire(o);
    if (o === "securite" && !V.d.confirmations) { V.d.confirmations = await lire("/api/confirmations").catch(() => null); rendre(); }
  },
  rendu() {
    return `${entete("Labo")}<nav class="jn-onglets sc-onglets lb-onglets" aria-label="Labo">${ONGLETS.map(([id, nom, icone]) => `<a href="#/labo/${id}" class="${this.onglet === id ? "actif" : ""}"${this.onglet === id ? ' aria-current="page"' : ""}>${ic(icone)}<span>${nom}</span></a>`).join("")}</nav>
      <div class="lb-page" data-cle="lb-o-${this.onglet}">${PAGES[this.onglet]()}</div>`;
  },
  actions: {
    async "lb-trier"() { const v = await choisir({ titre: "Trier par", valeur: V.tri, options: Object.entries(TRIS).map(([valeur, [nom]]) => ({ valeur, nom })) }); if (v) V.tri = v; },
    async "lb-type"({ t, o }) { const cle = o === "pi" ? "alerte_wifi" : "alerte", oui = V.d[o]?.[cle] !== true; await agir("/api/notifications", { types: { [t]: oui } }); if (V.d[o]) V.d[o][cle] = oui; toast(oui ? "Tu seras prévenu." : "Plus de message.", "ok"); },
    "lb-piece"() { editerPiece(null); },
    async "lb-piece-menu"({ id, i }) {
      const p = liste(V.d.maison?.pieces), n = Number(i), une = p.find((x) => x.id === id);
      if (!une) return;
      const v = p.length < 2 ? "modifier" : await choisir({ titre: une.nom, options: [{ nom: "Renommer, changer l'icône, supprimer", valeur: "modifier" }, ...(n > 0 ? [{ nom: "Avancer", valeur: "avant" }] : []), ...(n < p.length - 1 ? [{ nom: "Reculer", valeur: "apres" }] : [])] });
      if (v === "modifier") editerPiece(une);
      else if (v) { const ids = p.map((x) => x.id), k = v === "avant" ? n - 1 : n + 1; [ids[n], ids[k]] = [ids[k], ids[n]]; await envoyer("maison", { action: "ordre", ids }); }
    },
    async "lb-ranger"({ ref, piece, nom }) {
      const p = liste(V.d.maison?.pieces);
      if (!p.length) { editerPiece(null); return; }
      const v = await choisir({ titre: `Où est « ${nom} » ?`, valeur: piece, options: [...p.map((x) => ({ nom: x.nom, valeur: x.id })), ...(piece ? [{ nom: "Nulle part (à ranger)", valeur: "" }] : [])] });
      if (v !== undefined && v !== piece) await envoyer("maison", { action: "ranger", ref, piece: v || null });
    },
    async "lb-cible"({ id }) {
      if (id && V.d.sondes?.sans_adresses) {      // A73-11 : l'écran sans code n'a pas les adresses : le code est demandé, puis oublié après 2 minutes
        V.d.sondes = await lire("/api/sondes?complet=1");
        clearTimeout(vue.oubli); vue.oubli = setTimeout(() => { V.d.sondes = null; relire("sondes", true).catch(() => {}); }, 120000);
      }
      editerCible(id ? liste(V.d.sondes?.cibles).find((c) => c.id === id) : null);
    },
    async "lb-relire"({ o }) {
      if (!Object.hasOwn(ROUTES, o)) return;
      await relire(o, true);
      if (o === "securite") V.d.confirmations = await lire("/api/confirmations").catch(() => null);
      if (surLaTour()) { clearTimeout(vue.oubli); vue.oubli = setTimeout(() => { V.d[o] = null; rendre(); }, 120000); }      // sur l'écran : oublié après 2 minutes
    },
    "lb-plier"({ k }) { V.donnees[k] = !V.donnees[k]; },
    async "lb-confirmer"({ id }) { const a = liste(V.d.confirmations?.actions).find((x) => x.id === id); if (a) V.d.confirmations = await agir("/api/confirmations", { id, actif: !a.actif }); },
    async "lb-fermer"({ id }) { await agir("/api/connexions", { action: "fermer", id }); toast("Session fermée.", "ok"); await relire("connexions", true); },
    "lb-plus"() { V.donnees.lignes = (V.donnees.lignes || 40) + 60; },
    async "lb-effacer"() { await agir("/api/connexions", { action: "effacer" }); toast("Journal effacé.", "ok"); await relire("connexions", true); },
    "lb-inviter"() { inviter(); },
    async "lb-retirer"({ id, nom }) { if (await confirmer({ titre: `Retirer le code de ${nom} ?`, texte: "Sa page se ferme tout de suite.", libelle: "Retirer", icone: "users" })) await envoyer("invites", { action: "revoquer", id }); },
    async "lb-exporter"() {
      const r = await agir("/api/configuration", { action: "exporter", phrase: V.donnees.phrase || "" });
      delete V.donnees.phrase;
      telecharger(/^configuration-ydz-[0-9-]{10}\.json$/.test(r.nom || "") ? r.nom : "configuration-ydz.json", r.fichier, "application/json;charset=utf-8");
      toast("Fichier créé. Garde la phrase à part.", "ok");
    },
    async "lb-fichier"({ fichier }) {
      if (fichier.size > 400 * 1024) { toast("Ce fichier est trop gros pour une configuration.", "erreur"); return; }
      demanderPhrase(await fichier.text());
    },
    async "lb-annuler"() { await agir("/api/configuration", { action: "annuler" }); toast("Les réglages d'avant sont revenus.", "ok"); await relire("config", true); },
  },
};
export default vue;

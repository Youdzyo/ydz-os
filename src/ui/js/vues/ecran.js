// Page « Écran de la tour » (1.0.68) : message, télécommande, veilleuse, mode Invités, carte Wi-Fi, carrousel, économiseur.
// Pensée pour le téléphone d'abord. Tout passe par la tour (POST /api/ecran-vivant, /api/invites, /api/wifi-invite) : ici, des
// boutons ; les textes et les valeurs sont revérifiés par le démon.
import { esc, ic } from "../outils.js";
import { S, btn, champ, interrupteur, toast, rendre, confirmer } from "../noyau.js";
import { entete } from "../cadre.js";
import { agir, session } from "../api.js";
import { vivant, invites, PRIVEES, PAGES, PAGES_CARROUSEL, TEINTES, INTENSITES, ECONOMISEURS, DUREES_INVITES, allumerInvites } from "../ecran.js";

const DUREES_MESSAGE = [[1, "1 min"], [5, "5 min"], [15, "15 min"], [60, "1 h"], [0, "Jusqu'au toucher"]];
const DUREES_VEILLEUSE = [[15, "15 min"], [30, "30 min"], [60, "1 h"], [120, "2 h"], [480, "8 h"]];
const DUREES_CARROUSEL = [[30, "30 s"], [60, "1 min"], [120, "2 min"], [300, "5 min"], [600, "10 min"]];
const DUREES_ECO = [[1, "1 min"], [3, "3 min"], [5, "5 min"], [10, "10 min"], [30, "30 min"]];
const heureDe = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
const segments = (action, liste, v, label) => `<div class="segments ev-seg" role="radiogroup" aria-label="${label}">${liste.map(([x, nom]) => `<button type="button" class="${String(x) === String(v) ? "actif" : ""}" role="radio" aria-checked="${String(x) === String(v)}" data-action="${action}" data-v="${x}">${nom}</button>`).join("")}</div>`;
const bloc = (cle, icone, titre, corps, droite = "") => `<section class="carte bloc ev-bloc" data-cle="ec-${cle}"><header class="ev-bloc-tete"><h2 class="bloc-titre">${ic(icone)}${titre}</h2>${droite}</header>${corps}</section>`;

/** Où en est l'écran, en une phrase. */
function etatPhrase(v, i) {
  if (!v.ecran.present) return ["off", "L'écran de la tour ne répond pas : il suivra dès qu'il sera de retour."];
  if (v.veilleuse) return ["ok", `Veilleuse allumée${v.veilleuse.fin ? ` jusqu'à ${heureDe(v.veilleuse.fin)}` : ""}.`];
  if (v.ecran.en_veille) return ["off", "L'écran est en veille."];
  if (v.ecran.nuit && !v.eveil) return ["off", "L'écran est dans sa nuit : « Rallumer » le réveille 10 minutes."];
  const page = v.tele.page && PAGES.find(([p]) => p === v.tele.page);
  if (page) return ["ok", `L'écran montre : ${page[1]}.`];
  return ["ok", v.carrousel.actif ? "L'écran fait défiler son carrousel." : i.actif ? "L'écran montre l'accueil des invités." : "L'écran suit ses réglages habituels."];
}

function blocMessage(vue, v) {
  const t = vue.donnees.evTexte || "", n = [...t].length, d = vue.donnees.evMinutes ?? 5;
  return bloc("message", "message-square", "Message", `
    ${champ("evTexte", t, { placeholder: "À table !", max: 120, label: "Message à afficher", entree: "ec-envoyer", rendre: true })}
    <p class="ev-compte">${n}/120</p>
    ${segments("ec-minutes", DUREES_MESSAGE, d, "Durée d'affichage")}
    <label class="reglage en-ligne"><span class="reglage-nom">Réveiller l'écran s'il dort</span>${interrupteur("ec-reveiller", vue.donnees.evReveil === true, {}, "Réveiller l'écran")}<small>Sinon le message attend que l'écran soit allumé. La nuit : quatre réveils par heure au plus.</small></label>
    <div class="actions">${btn("ec-envoyer", "Afficher sur l'écran", { icone: "send", classe: "plein", off: !t.trim() })}</div>
    ${v.message ? `<ul class="ev-file"><li data-cle="ecm-${v.message.id}"><span><b>${esc(v.message.texte)}</b><small>À l'écran${v.message.fin ? ` jusqu'à ${heureDe(v.message.fin)}` : ", jusqu'au toucher"}</small></span>${btn("ec-retirer", "", { icone: "x", classe: "rond discret", d: { id: v.message.id }, titre: "Retirer le message" })}</li></ul>` : ""}
    ${v.non_montres.length ? `<ul class="ev-file">${v.non_montres.map((m) => `<li data-cle="ecp-${m.id}"><span><b>${esc(m.texte)}</b><small>Jamais montré : l'écran est resté éteint ou occupé 12 heures (envoyé ${new Date(m.quand * 1000).toLocaleDateString("fr-FR", { weekday: "long" })} à ${heureDe(m.quand)}).</small></span>${btn("ec-vu", "Compris", { classe: "discret", d: { id: m.id } })}</li>`).join("")}</ul>` : ""}
    ${v.file.length ? `<ul class="ev-file">${v.file.map((m) => `<li data-cle="ecm-${m.id}"><span><b>${esc(m.texte)}</b><small>En attente</small></span>${btn("ec-retirer", "", { icone: "x", classe: "rond discret", d: { id: m.id }, titre: "Retirer le message" })}</li>`).join("")}</ul>` : ""}`);
}

function blocTele(v, i) {
  const l = v.ecran.luminosite;
  return bloc("tele", "tv", "Télécommande", `
    <div class="ev-tele" role="group" aria-label="Page à montrer">${PAGES.map(([p, nom, icone]) => {
      const actif = p === "veilleuse" ? Boolean(v.veilleuse) : v.tele.page === p;
      const non = (p === "cadre" && !(S.etat.photos?.nombre > 0)) || (PRIVEES.includes(p) && i.actif);
      return `<button type="button" class="${actif ? "actif" : ""}" aria-pressed="${actif}" data-action="ec-page" data-p="${p}"${non ? " disabled" : ""}>${ic(icone)}<span>${nom}</span></button>`;
    }).join("")}</div>
    <div class="ev-tele-rang">${btn("ec-cmd", "", { icone: "chevron-left", classe: "rond", d: { c: "precedente" }, titre: "Page précédente" })}
      ${btn("ec-cmd", "Revenir à la normale", { icone: "rotate-ccw", d: { c: "auto" }, off: !v.tele.page && !v.tele.decal })}
      ${btn("ec-cmd", "", { icone: "chevron-right", classe: "rond", d: { c: "suivante" }, titre: "Page suivante" })}</div>
    <div class="ev-tele-rang deux">${btn("ec-cmd", "Mettre en veille", { icone: "moon", d: { c: "veille" } })}${btn("ec-cmd", "Rallumer", { icone: "sun", d: { c: "allumer" } })}</div>
    ${l === null ? "" : `<label class="ev-lum"><span>${ic("sun")}Luminosité</span><input type="range" min="5" max="100" step="5" value="${l}" data-fin="ec-lum" aria-label="Luminosité de l'écran"><b>${l} %</b></label>`}${Number.isInteger(S.etat.ecran?.soleil) ? `<p class="note-fine">${ic("sunset")}Baissée à ${S.etat.ecran.soleil} % par le coucher du soleil.</p>` : ""}`);
}

function blocVeilleuse(vue, v) {
  const d = vue.donnees, t = d.vlTeinte || v.veilleuse?.teinte || "bougie", i = d.vlIntensite || v.veilleuse?.intensite || "moyenne";
  return bloc("veilleuse", "lightbulb", "Veilleuse", `
    <p class="texte">L'écran devient une lumière douce, même pendant sa nuit. Un toucher l'éteint.</p>
    <div class="ev-teintes" role="radiogroup" aria-label="Teinte">${TEINTES.map(([x, nom]) => `<button type="button" class="t-${x}${x === t ? " actif" : ""}" role="radio" aria-checked="${x === t}" data-action="ec-vl" data-k="vlTeinte" data-v="${x}"><i></i><span>${nom}</span></button>`).join("")}</div>
    ${segments("ec-vli", INTENSITES, i, "Intensité")}
    ${segments("ec-vlm", DUREES_VEILLEUSE, d.vlMinutes || 30, "Extinction")}
    <div class="actions">${btn("ec-veilleuse", v.veilleuse ? "Changer" : "Allumer", { icone: "lightbulb", classe: "plein" })}${v.veilleuse ? btn("ec-veilleuse-off", "Éteindre", { icone: "power" }) : ""}</div>`);
}

function blocInvites(i) {
  return bloc("invites", "users", "Mode Invités", i.actif ? `
    <p class="texte">L'écran cache ce qui est privé${i.fin ? ` jusqu'au ${new Date(i.fin * 1000).toLocaleDateString("fr-FR", { weekday: "long" })} ${heureDe(i.fin)}` : " jusqu'à ton code"}. ${i.code ? "Sur l'écran, il faut ton code pour en sortir." : "Aucun code PIN n'est choisi : n'importe qui peut en sortir."}</p>
    <div class="actions">${btn("ec-invites-non", "Quitter le mode Invités", { icone: "lock-open", classe: "plein" })}</div>` : `
    <p class="texte">Du monde à la maison ? L'écran cache rendez-vous, rappels, post-it, appareils et adresses. Restent l'heure, la météo, les minuteurs, la veilleuse et la pause de la musique.</p>
    <div class="ev-durees">${DUREES_INVITES.map(([x, nom]) => btn("ec-invites", nom, { d: { v: x } })).join("")}</div>`, i.actif ? `<span class="ev-pastille">${ic("users")}Allumé</span>` : "");
}

export function blocWifi(vue) {
  const w = S.etat.wifi_invite || {}, d = vue.donnees, ouvert = (d.wiSecu || w.securite) === "nopass", edite = d.wiEdite || !w.defini;
  return bloc("wifi", "qr-code", "Carte Wi-Fi", `
    <p class="texte">Le Wi-Fi à donner à tes invités : ils visent le code affiché sur l'écran, sans rien taper. Ce n'est pas forcément celui de la tour.</p>
    ${w.note ? `<div class="ev-note" data-cle="ec-wi-note"><p>${esc(NOTE_WIFI)}</p>${btn("ec-wi-note", "Compris")}</div>` : ""}
    ${edite ? `<div class="ev-champs">
      <label><span>Réseau</span><input class="champ" type="text" value="${esc(d.wiSsid ?? (w.ssid || ""))}" data-champ="wiSsid" placeholder="Nom du réseau" maxlength="32" autocomplete="off" autocapitalize="off" spellcheck="false"></label>
      ${segments("ec-wi-secu", [["WPA", "Avec mot de passe"], ["nopass", "Réseau ouvert"]], ouvert ? "nopass" : "WPA", "Sécurité")}
      ${ouvert ? "" : `<label><span>Mot de passe</span>${champ("wiMdp", d.wiMdp ?? "", { type: "secret", placeholder: w.mdp_defini ? "Enregistré : vide pour le garder" : "8 à 63 caractères, sans accent", label: "Mot de passe du Wi-Fi", max: 63 })}</label>`}</div>
      <div class="actions">${btn("ec-wi-enregistrer", "Enregistrer", { icone: "check", classe: "plein" })}${w.defini ? btn("ec-wi-annuler", "Annuler", { classe: "discret" }) : ""}</div>`
    : `<div class="ev-wifi-ligne">${ic("wifi")}<b>${esc(w.ssid)}</b><small>${w.mdp_defini ? "avec mot de passe" : "réseau ouvert"}</small>${btn("ec-wi-modifier", "", { icone: "pencil", classe: "rond discret", titre: "Modifier le réseau" })}${btn("ec-wi-effacer", "", { icone: "trash-2", classe: "rond discret danger-texte", titre: "Effacer" })}</div>
      ${w.mdp_defini ? `<label class="reglage en-ligne"><span class="reglage-nom">Montrer aussi le mot de passe</span>${interrupteur("ec-wi-clair", d.wiClair === true, {}, "Montrer aussi le mot de passe")}<small>En toutes lettres, pour un appareil sans appareil photo.</small></label>` : ""}
      <div class="actions">${w.carte ? btn("ec-wi-cacher", w.carte.fin ? `Cacher la carte (jusqu'à ${heureDe(w.carte.fin)})` : "Annuler la carte (elle attend l'écran)", { icone: "eye-off", classe: "plein" }) : btn("ec-wi-montrer", "Montrer la carte 5 minutes", { icone: "qr-code", classe: "plein" })}</div>`}
    <p class="note-fine">${ic("lock")}Il faut ton code pour l'enregistrer et pour montrer la carte. Le mot de passe reste sur la tour : aucune page ne le réaffiche.</p>`);
}

function blocCarrousel(v) {
  const c = v.carrousel, veille = S.etat.ecran?.present ? S.etat.ecran.veille_min : 0;
  return bloc("carrousel", "layers", "Carrousel", `
    <p class="texte">L'écran passe tout seul d'une page à l'autre. Un toucher le met en pause 2 minutes.</p>
    <div class="ev-pages" role="group" aria-label="Pages du carrousel">${PAGES_CARROUSEL.map(([p, nom]) => `<button type="button" class="${c.pages.includes(p) ? "actif" : ""}" aria-pressed="${c.pages.includes(p)}" data-action="ec-cp" data-p="${p}">${ic(c.pages.includes(p) ? "check" : "plus")}<span>${nom}</span></button>`).join("")}</div>
    ${segments("ec-cd", DUREES_CARROUSEL, c.duree_s, "Durée de chaque page")}
    ${c.pages.includes("cadre") && !(S.etat.photos?.nombre > 0) ? `<p class="note-fine">${ic("info")}Le cadre photo attend sa première photo : il est sauté.</p>` : ""}
    ${c.actif && veille > 0 && veille * 60 < c.duree_s * c.pages.length ? `<p class="note-fine">${ic("info")}L'écran se met en veille après ${veille} min sans toucher : il ne fera pas le tour de toutes les pages (Réglages › Général).</p>` : ""}`,
  interrupteur("ec-ca", c.actif, {}, "Carrousel"));
}
function blocEconomiseur(v) {
  const k = v.economiseur, veille = S.etat.ecran?.present ? S.etat.ecran.veille_min : 0;
  return bloc("eco", "sparkles", "Économiseur d'écran", `
    <div class="ev-ecos" role="radiogroup" aria-label="Économiseur">${ECONOMISEURS.map(([x, nom, icone]) => `<button type="button" class="${k.type === x ? "actif" : ""}" role="radio" aria-checked="${k.type === x}" data-action="ec-eco" data-v="${x}">${ic(icone)}<span>${nom}</span></button>`).join("")}</div>
    ${k.type === "aucun" ? "" : `<p class="ev-sous">Après, sans toucher</p>${segments("ec-ecom", DUREES_ECO, k.minutes, "Délai de l'économiseur")}
    ${veille > 0 && k.minutes >= veille ? `<p class="bandeau warn">${ic("triangle-alert")}L'écran se met en veille après ${veille} min : l'économiseur n'aura pas le temps d'apparaître.</p>` : ""}`}`);
}

// A68-09 : montrée une fois à qui avait enregistré un Wi-Fi invités avec une version d'avant
const NOTE_WIFI = "Le Wi-Fi invités a changé. Ton réseau est gardé, mais le QR permanent n'existe plus : la carte se montre sur l'écran 5 minutes, quand tu le demandes. Le QR ne s'affiche plus sur ton téléphone. Et il faut maintenant ton code PIN pour enregistrer le réseau ou montrer la carte.";
const RAISONS_CARTE = {
  absent: "L'écran de la tour ne répond pas : la carte s'y montrera s'il revient dans les 10 minutes.", nuit: "L'écran est dans sa nuit : la carte attend 10 minutes au plus. Rallume-le avec la télécommande.",
  veille: "L'écran est en veille : la carte attend 10 minutes au plus.", alerte: "Une alerte critique occupe l'écran : la carte attend 10 minutes au plus.",
};
async function vivre(corps) {
  const r = await agir("/api/ecran-vivant", corps);
  if (S.etat) S.etat.ecran_vivant = r;
  rendre();
  return r;
}
const absent = () => { if (!vivant().ecran.present && !session.demo) toast("C'est noté, mais l'écran de la tour ne répond pas pour l'instant.", "info", 6000); };
const RAISONS = {
  file: "Un autre message est affiché : le tien passe ensuite.", carte: "La carte Wi-Fi est à l'écran : ton message passe ensuite.", alerte: "Une alerte critique occupe l'écran : ton message attend.", nuit: "L'écran est dans sa nuit : ton message attend qu'il se rallume.",
  veille: "L'écran est en veille : ton message attend qu'il se rallume.", rallumages: "Déjà quatre réveils cette heure-ci : ton message attend que l'écran se rallume.",
};
async function wifi(corps) { const r = await agir("/api/wifi-invite", corps); if (S.etat) S.etat.wifi_invite = r; return r; }

export default {
  donnees: {},
  rendu() {
    const v = vivant(), i = invites(), [ton, phrase] = etatPhrase(v, i);
    return `${entete(`Écran<span class="large-seul"> de la tour</span>`, { retour: "#/accueil" })}
      <p class="ev-etat ${ton}" data-cle="ec-etat"><i class="voyant ${ton}"></i><span>${phrase}</span></p>
      <div class="ev-grille">
        <div class="ev-col">${blocMessage(this, v)}${blocInvites(i)}${blocWifi(this)}</div>
        <div class="ev-col">${blocTele(v, i)}${blocVeilleuse(this, v)}${blocCarrousel(v)}${blocEconomiseur(v)}</div>
      </div>`;
  },
  sortir() { delete this.donnees.wiMdp; this.donnees.wiEdite = false; },
  actions: {
    "ec-minutes"({ v }) { this.donnees.evMinutes = Number(v); },
    "ec-reveiller"() { this.donnees.evReveil = !this.donnees.evReveil; },
    async "ec-envoyer"() {
      const d = this.donnees, texte = String(d.evTexte || "").trim();
      if (!texte) return;
      const m = d.evMinutes ?? 5;
      const r = await vivre({ action: "message", texte, minutes: m || null, ...(d.evReveil ? { reveiller: true } : {}) });
      d.evTexte = "";
      if (r.ecran_absent && !session.demo) absent();
      else toast(r.affiche ? "C'est affiché." : RAISONS[r.attente_raison] || "Ton message attend.", r.affiche ? "ok" : "info");
    },
    async "ec-vu"({ id }) { await vivre({ action: "message_vu", id }); },
    async "ec-wi-note"() { await wifi({ action: "note_vue" }); },
    async "ec-retirer"({ id }) { await vivre({ action: "message_fermer", id }); },
    async "ec-page"({ p }) { if (PAGES.some(([x]) => x === p)) { await vivre({ action: "tele", commande: "page", page: p }); absent(); } },
    async "ec-cmd"({ c }) { await vivre({ action: "tele", commande: c }); absent(); },
    async "ec-lum"({ valeur }) { await vivre({ action: "tele", commande: "luminosite", valeur: Number(valeur) }); },
    "ec-vl"({ k, v }) { if (k === "vlTeinte") this.donnees.vlTeinte = v; },
    "ec-vli"({ v }) { this.donnees.vlIntensite = v; },
    "ec-vlm"({ v }) { this.donnees.vlMinutes = Number(v); },
    async "ec-veilleuse"() {
      const d = this.donnees, l = vivant().veilleuse;
      await vivre({ action: "veilleuse", teinte: d.vlTeinte || l?.teinte || "bougie", intensite: d.vlIntensite || l?.intensite || "moyenne", minutes: d.vlMinutes || 30 });
      absent();
    },
    async "ec-veilleuse-off"() { await vivre({ action: "veilleuse_arreter" }); },
    async "ec-invites"({ v }) { await allumerInvites(v); },
    async "ec-invites-non"() { S.etat.invites = await agir("/api/invites", { quitter: true }); toast("Mode Invités terminé.", "ok"); },
    async "ec-ca"() {
      const c = vivant().carrousel;
      if (!c.actif && c.pages.length < 2) { toast("Choisis au moins deux pages.", "erreur"); return; }
      await vivre({ action: "regler", carrousel: { actif: !c.actif } });
    },
    async "ec-cp"({ p }) {
      const c = vivant().carrousel, pages = c.pages.includes(p) ? c.pages.filter((x) => x !== p) : [...c.pages, p];
      if (!pages.length || (c.actif && pages.length < 2)) { toast("Garde au moins deux pages.", "erreur"); return; }
      await vivre({ action: "regler", carrousel: { pages } });
    },
    async "ec-cd"({ v }) { await vivre({ action: "regler", carrousel: { duree_s: Number(v) } }); },
    async "ec-eco"({ v }) { await vivre({ action: "regler", economiseur: { type: v } }); },
    async "ec-ecom"({ v }) { await vivre({ action: "regler", economiseur: { minutes: Number(v) } }); },
    // --- carte Wi-Fi
    "ec-wi-modifier"() { this.donnees.wiEdite = true; this.donnees.wiSsid = undefined; },
    "ec-wi-annuler"() { this.donnees.wiEdite = false; this.donnees.wiSsid = this.donnees.wiSecu = undefined; this.donnees.wiMdp = ""; },
    "ec-wi-secu"({ v }) { this.donnees.wiSecu = v; },
    "ec-wi-clair"() { this.donnees.wiClair = !this.donnees.wiClair; },
    async "ec-wi-enregistrer"() {
      const d = this.donnees, w = S.etat.wifi_invite || {}, ssid = String(d.wiSsid ?? (w.ssid || "")).trim(), securite = d.wiSecu || w.securite || "WPA";
      if (!ssid) { toast("Entre le nom du réseau.", "erreur"); return; }
      if (securite === "WPA" && !d.wiMdp && !(w.mdp_defini && ssid === w.ssid)) { toast("Entre le mot de passe du réseau.", "erreur"); return; }
      if (d.wiMdp && securite === "WPA" && !/^[\x20-\x7e]{8,63}$/.test(d.wiMdp)) { toast("Mot de passe Wi-Fi : de 8 à 63 caractères, sans accent ni émoji.", "erreur"); return; }
      await wifi({ ssid, securite, ...(d.wiMdp && securite === "WPA" ? { mdp: d.wiMdp } : {}) });
      d.wiMdp = ""; d.wiEdite = false; d.wiSsid = d.wiSecu = undefined;
      toast("Wi-Fi invités enregistré.", "ok");
    },
    async "ec-wi-montrer"() {
      const r = await wifi({ action: "montrer", clair: this.donnees.wiClair === true });
      if (r.affichee) toast("La carte est affichée sur l'écran pour 5 minutes.", "ok");
      else toast(RAISONS_CARTE[r.attente_raison] || "La carte attend que l'écran puisse la montrer.", "info", 7000);
    },
    async "ec-wi-cacher"() { await wifi({ action: "cacher" }); },
    async "ec-wi-effacer"() {
      if (!(await confirmer({ titre: "Effacer ce Wi-Fi ?", texte: "Le réseau et son mot de passe sont effacés de la tour.", libelle: "Effacer", danger: true }))) return;
      await wifi({ ssid: "" });
      toast("Wi-Fi invités effacé.");
    },
  },
};

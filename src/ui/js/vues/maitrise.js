// Apps maîtrisées (1.0.67) : limites, heures d'ouverture, suspension, permissions, santé des apps, données par app, mise à
// jour groupée. Contrat : ydz/maitrise.py, ydz/appsmesures.py, ydz/permissions.py.
//
// Tout ce qui vient de la tour (noms, phrases, permissions, journaux) passe par esc() ; les nombres sont revérifiés avant
// d'être dessinés ; ce qu'on envoie est pris dans des listes fermées, que le démon revérifie.
import { esc, ic, memoire as memoireBrute, duree as dureeBrute } from "../outils.js";
import { S, NOM, btn, pastille, jauge, interrupteur, vide, ouvrir, enteteDialogue, rendre, toast, appCatalogue } from "../noyau.js";
import { entete, tachePour } from "../cadre.js";
import { lire, agir } from "../api.js";

const fini = (v) => typeof v === "number" && Number.isFinite(v);
const liste = (v) => (Array.isArray(v) ? v : []);
const objet = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
const nf = (v, d = 0) => Number(v).toLocaleString("fr-FR", { maximumFractionDigits: d });
const pl = (n, un, plusieurs) => `${nf(n)} ${n > 1 ? plusieurs : un}`;
const JOURS = [["lun", "L", "lundi"], ["mar", "M", "mardi"], ["mer", "M", "mercredi"], ["jeu", "J", "jeudi"], ["ven", "V", "vendredi"], ["sam", "S", "samedi"], ["dim", "D", "dimanche"]];
const RE_HEURE = /^([01]\d|2[0-3]):[0-5]\d$/;

export const ETATS_APP = { actif: ["ok", "Active"], arrete: ["off", "Arrêtée"], partiel: ["warn", "Partielle"], erreur: ["crit", "En erreur"], suspendue: ["warn", "Suspendue"] };
export const etatApp = (e) => (typeof e === "string" && Object.hasOwn(ETATS_APP, e) ? ETATS_APP[e] : ETATS_APP.erreur);

// ------------------------------------------------------------------------------------------------ formats
const duree = (s) => dureeBrute(s).replace(/ /g, "\u00a0");
const memoire = (n) => memoireBrute(n).replace(" ", "\u00a0");      // un nombre et son unité ne se séparent pas en fin de ligne
export const coeurs = (v) => (fini(v) ? `${nf(v, v < 0.1 ? 2 : 1)}\u00a0cœur${v >= 2 ? "s" : ""}` : "–");
export const mo = (v) => (!fini(v) ? "–" : v >= 1024 ? `${nf(v / 1024, 1)}\u00a0Go` : `${nf(v)}\u00a0Mo`);
/** Octets comme les opérateurs : « 1,2 Go », « 840 Mo », « 12 Ko ». */
export function volume(n) {
  if (!fini(n) || n < 0) return "–";
  if (n >= 1e9) return `${nf(n / 1e9, n < 1e11 ? 1 : 0)}\u00a0Go`;
  if (n >= 1e6) return `${nf(n / 1e6, n < 1e7 ? 1 : 0)}\u00a0Mo`;
  return `${nf(Math.ceil(n / 1e3))}\u00a0Ko`;
}
const hm = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
function quand(t) {
  if (!fini(t) || t <= 0) return "–";
  const d = new Date(t * 1000), ecart = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86400000);
  return ecart === 0 ? `aujourd'hui à ${hm(t)}` : ecart === 1 ? `demain à ${hm(t)}` : `${d.toLocaleDateString("fr-FR", { weekday: "long" })} à ${hm(t)}`;
}
function joursTxt(j) {
  const l = JOURS.filter(([id]) => liste(j).includes(id));
  if (l.length === 7) return "tous les jours";
  if (l.length === 5 && !liste(j).includes("sam") && !liste(j).includes("dim")) return "en semaine";
  if (l.length === 2 && liste(j).includes("sam") && liste(j).includes("dim")) return "le week-end";
  return l.map((x) => x[2].slice(0, 3)).join(", ");
}
const horaireValide = (h) => h && typeof h === "object" && RE_HEURE.test(h.arret) && RE_HEURE.test(h.demarrage);
const limitesTxt = (m) => [fini(m.cpu) ? coeurs(m.cpu) : "", fini(m.memoire) ? mo(m.memoire) : ""].filter(Boolean).join(" · ") || "Sans limite";
const horaireTxt = (h) => (horaireValide(h) && h.actif ? `Fermée de ${h.arret} à ${h.demarrage}, ${joursTxt(h.jours)}` : "Toujours ouverte");

function noterTaches(r) {
  for (const x of r?.noeuds || (r ? [r] : [])) if (x.tache && S.etat && !S.etat.taches.some((t) => t.id === x.tache.id)) S.etat.taches.unshift(x.tache);
}

// ------------------------------------------------------------------------------------------------ relevé « santé des apps »
const RELIRE_MS = 10000;
export async function chargerSuivi(vue, force = false) {
  if (!force && vue.suiviLu && Date.now() - vue.suiviLu < RELIRE_MS) return;
  vue.suiviLu = Date.now();
  try {
    vue.suivi = await lire("/api/apps-suivi");
    vue.suiviErreur = null;
  } catch (e) { vue.suiviErreur = e.message || "Lecture impossible."; }
}
const lignesSuivi = (vue) => liste(vue.suivi?.noeuds).flatMap((n) => liste(n?.apps).filter((a) => a && typeof a === "object").map((a) => ({ ...a, noeud: n.noeud, coeurs: fini(n.coeurs) ? n.coeurs : 4 })));
const suiviDe = (vue, id, noeud) => lignesSuivi(vue).find((a) => a.id === id && a.noeud === noeud);

// ------------------------------------------------------------------------------------------------ permissions
const GENRES = { docker: "boxes", privilegie: "shield-alert", hote: "network", peripherique: "usb", dossier: "folder", capacite: "key-round", securite: "shield-ban",
  noyau: "settings", option: "circle-help", illisible: "circle-help", port: "radio-tower", choisi: "folder", protection: "shield-check" };
const iconePerm = (g) => (typeof g === "string" && Object.hasOwn(GENRES, g) ? GENRES[g] : "circle-help");
const permsDe = (l) => liste(l).filter((p) => p && typeof p.titre === "string").slice(0, 40);
const sensible = (p) => !["port", "choisi", "protection"].includes(p.genre);

const lignePerm = (p) => `<li class="am-perm ${p.niveau === "crit" ? "crit" : p.niveau === "warn" ? "warn" : ""}">${ic(iconePerm(p.genre))}<div><b>${esc(p.titre)}</b>${p.detail ? `<small>${esc(p.detail)}</small>` : ""}</div></li>`;

/** Ce que l'app demande à la tour. Ouvert avant l'installation, replié ensuite. */
export function blocPermissions(vue, a, installee) {
  if (!Array.isArray(a.permissions)) return "";
  const l = permsDe(a.permissions), fortes = l.filter(sensible), autres = l.filter((p) => !sensible(p));
  const grave = fortes.some((p) => p.niveau === "crit");
  const ouvert = vue.donnees.pli_perms ?? !installee;
  const resume = !fortes.length ? "Rien de sensible : elle reste chez elle" : grave ? "Elle peut agir sur toute la tour" : pl(fortes.length, "accès particulier", "accès particuliers");
  return `<section class="carte am-perms ${grave ? "crit" : fortes.length ? "warn" : ""}" data-cle="am-perms">
    ${pli("am-perms", ouvert, grave ? "shield-alert" : fortes.length ? "shield" : "shield-check", "Ce qu'elle demande à la tour", resume)}
    ${ouvert ? `<div class="am-corps">
      ${fortes.length ? `<ul class="am-perms-liste">${fortes.map(lignePerm).join("")}</ul>` : `<p class="texte">Elle ne voit que ses propres données : ni la prise Docker, ni le réseau de la tour, ni ses dossiers.</p>`}
      ${autres.length ? `<ul class="am-perms-liste fines">${autres.map(lignePerm).join("")}</ul>` : ""}
      <p class="note-fine">${ic("info")}Lu dans le fichier d'installation livré avec YDZ. Si une nouvelle version demande un accès sensible de plus, la mise à jour te laisse choisir : sans lui, ou avec, sous code.</p>
    </div>` : ""}</section>`;
}

/** Une nouvelle version demande des accès de plus. Deux choix : mettre l'image à jour sans eux (`sans`, comme une mise à jour
 *  ordinaire), ou les accepter (`refaire`, la tour demande le code). */
export function dialoguePermissions(a, e, refaire, sans = null) {
  const l = permsDe(e?.donnees?.ajoutees), sig = String(e?.donnees?.sig || ""), illisible = e?.donnees?.illisible === true;
  ouvrir({
    classe: "etroit am-dlg-perms",
    rendu: () => `${enteteDialogue(`${esc(a.nom)} demande plus`, { icone: "shield-alert", ton: "danger", sous: "La nouvelle version veut des accès qu'elle n'avait pas. Rien n'a encore changé." })}
      <div class="dlg-corps"><ul class="am-perms-liste">${l.map(lignePerm).join("")}</ul>
        ${sans ? `<p class="note-fine">${ic("info")}<b>Sans ce nouvel accès</b> : l'app reçoit sa nouvelle version et ses correctifs, mais garde ses accès d'aujourd'hui. Si la nouvelle version en a vraiment besoin, elle peut mal marcher : tu pourras accepter ensuite.</p>` : ""}
        ${illisible ? "" : `<p class="note-fine">${ic("info")}<b>Accepter</b> remplace le fichier d'installation de l'app par celui de YDZ : si tu l'avais retouché à la main, tes changements sont perdus. Tes réglages et tes données restent.</p>`}</div>
      <footer class="dlg-pied">${sans ? btn("am-sans", "Mettre à jour sans ce nouvel accès", { icone: "download", classe: "plein" }) : btn("fermer", "Annuler", { classe: "discret" })}${illisible ? "" : btn("am-accepter", "Accepter ce nouvel accès", { icone: "shield-alert", classe: "danger" })}</footer>`,
    actions: {
      async "am-sans"() { await sans(); this.fermer(); },
      async "am-accepter"() {
        if (!/^[0-9a-f]{12}$/.test(sig)) return;
        await refaire(sig);
        this.fermer();
      },
    },
  });
}

// ------------------------------------------------------------------------------------------------ sections repliées de la fiche
function pli(action, ouvert, icone, titre, resume, d = {}, ton = "") {
  const attrs = Object.entries(d).map(([k, v]) => ` data-${k}="${esc(v)}"`).join("");
  return `<button type="button" class="am-pli ${ton}" data-action="${action}"${attrs} aria-expanded="${ouvert}">${ic(icone)}<span><b>${titre}</b><small>${esc(resume)}</small></span>${ic(ouvert ? "chevron-down" : "chevron-right", "pale")}</button>`;
}
const segment = (action, noeud, cle, v, actif, nom) => `<button type="button" class="${actif ? "actif" : ""}" aria-pressed="${actif}" data-action="${action}" data-noeud="${esc(noeud)}" data-k="${cle}" data-v="${v}">${nom}</button>`;

function corpsLimites(vue, a, i, m, off) {
  const s = suiviDe(vue, a.id, i.noeud), o = objet(s?.options), br = vue.donnees.lim || {};
  const usage = s ? [fini(s.cpu) ? coeurs(s.cpu) : null, fini(s.memoire) ? memoire(s.memoire) : null].filter(Boolean).join(" et ") : "";
  const cpus = liste(o.cpu).filter(fini), mems = liste(o.memoire).filter(fini);
  if (m.memoire && !mems.includes(m.memoire)) mems.unshift(m.memoire);
  const change = br.cpu !== (m.cpu ?? null) || br.memoire !== (m.memoire ?? null);
  return `<div class="am-corps" data-cle="am-lim-corps">
    ${!s ? `<div class="attente">${ic("loader-circle", "tourne")}</div>` : `
    ${sansEffet(m)}
    <p class="am-usage">${ic("activity")}<span>${usage ? `En ce moment : <b>${esc(usage)}</b>` : "L'app ne tourne pas, ou n'est pas encore mesurée."}</span></p>
    <div class="reglage"><span class="reglage-nom">Processeur</span><div class="segments">${segment("am-lim", i.noeud, "cpu", "", br.cpu == null, "Sans limite")}${cpus.map((c) => segment("am-lim", i.noeud, "cpu", c, br.cpu === c, coeurs(c))).join("")}</div>
      <small>Ce Pi a ${pl(fini(o.coeurs) ? o.coeurs : 4, "cœur", "cœurs")}.</small></div>
    <div class="reglage"><span class="reglage-nom">Mémoire</span>${o.noyau_memoire === false
      ? `<p class="bandeau">${ic("info")}Le système de ce Pi ne sait pas limiter la mémoire d'une app : la limite serait ignorée. Pour l'activer : ajoute <code>cgroup_enable=memory</code> à la fin de l'unique ligne de <code>/boot/firmware/cmdline.txt</code>, puis redémarre le Pi.</p>
        <div class="segments">${segment("am-lim", i.noeud, "memoire", "", br.memoire == null, "Sans limite")}${m.memoire ? segment("am-lim", i.noeud, "memoire", m.memoire, br.memoire === m.memoire, mo(m.memoire)) : ""}</div>`
      : `<div class="segments">${segment("am-lim", i.noeud, "memoire", "", br.memoire == null, "Sans limite")}${mems.map((c) => segment("am-lim", i.noeud, "memoire", c, br.memoire === c, mo(c))).join("")}</div>
      <small>${mems.length ? "Pas moins : " : "Aucune limite possible : "}${esc(o.raison || "")}.</small>`}</div>
    ${o.services > 1 ? `<p class="note-fine">${ic("boxes")}Cette app a ${nf(o.services)} conteneurs : la limite vaut pour chacun. Au total, elle peut prendre plus.</p>` : ""}
    <p class="note-fine">${ic("info")}L'app redémarre pour l'appliquer. Si elle ne tient pas, la tour retire la limite, la relance et te prévient.</p>
    <p class="note-fine">${ic("shield")}Une limite protège la tour, elle ne retient pas l'app de force : si l'app manque de mémoire, sa limite est retirée. Ce n'est pas une barrière de sécurité.</p>
    <div class="actions">${btn("am-lim-ok", "Appliquer", { icone: "check", classe: "plein", d: { noeud: i.noeud }, off: off || !change })}</div>`}
  </div>`;
}

/** La limite est réglée, mais Docker ne l'applique pas : on le dit, avec la raison. */
function sansEffet(m) {
  if (m.sans_effet !== "noyau" && m.sans_effet !== "ecart") return "";
  return `<p class="bandeau warn" data-cle="am-sans-effet">${ic("triangle-alert")}<b>Réglée mais sans effet</b> : ${m.sans_effet === "noyau" ? "le système de ce Pi ne sait pas limiter la mémoire d'une app." : "l'app tourne sans cette limite. Redémarre l'app avec « Arrêter » puis « Démarrer » pour l'appliquer."}</p>`;
}

function corpsHoraire(vue, i, h, off) {
  const d = vue.donnees, b = d.hor || {};
  const pret = RE_HEURE.test(d.hor_arret || "") && RE_HEURE.test(d.hor_demarrage || "") && d.hor_arret !== d.hor_demarrage && liste(b.jours).length;
  return `<div class="am-corps" data-cle="am-hor-corps">
    <label class="reglage en-ligne"><span class="reglage-nom">Fermer cette app à heures fixes</span>${interrupteur("am-hor-actif", Boolean(b.actif), {}, "Fermer cette app à heures fixes")}</label>
    <div class="am-heures"><label><span>Arrêter à</span><input class="champ" type="time" value="${esc(d.hor_arret)}" data-champ="hor_arret" data-rendre aria-label="Heure d'arrêt"></label>
      <label><span>Démarrer à</span><input class="champ" type="time" value="${esc(d.hor_demarrage)}" data-champ="hor_demarrage" data-rendre aria-label="Heure de démarrage"></label></div>
    <div class="reglage"><span class="reglage-nom">Les jours où elle s'arrête</span>
      <div class="hz-jours" role="group" aria-label="Jours">${JOURS.map(([id, l, nom]) => `<button type="button" class="${liste(b.jours).includes(id) ? "actif" : ""}" aria-pressed="${liste(b.jours).includes(id)}" aria-label="${nom}" data-action="am-hor-jour" data-j="${id}">${l}</button>`).join("")}</div></div>
    ${h?.actif && fini(h.fermee ? h.prochain_demarrage : h.prochain_arret) ? `<p class="am-usage">${ic("clock")}<span>${h.fermee ? `Fermée. Elle démarre <b>${esc(quand(h.prochain_demarrage))}</b>` : `Prochain arrêt <b>${esc(quand(h.prochain_arret))}</b>`}</span></p>` : ""}
    <p class="note-fine">${ic("info")}Si tu la démarres à la main pendant la fermeture, elle reste ouverte jusqu'à la fermeture suivante. Si tu l'arrêtes à la main, l'horaire ne la rallume pas.</p>
    <div class="actions">${btn("am-hor-ok", "Enregistrer", { icone: "check", classe: "plein", d: { noeud: i.noeud }, off: off || !pret })}</div>
  </div>`;
}

/** Les deux sections repliées d'une app installée : limites et heures d'ouverture. */
export function sectionsMaitrise(vue, a, i) {
  const m = objet(i.maitrise), h = horaireValide(m.horaire) ? m.horaire : null, off = Boolean(tachePour(a.id, i.noeud));
  const ou = vue.donnees.pli === `lim|${i.noeud}` ? "lim" : vue.donnees.pli === `hor|${i.noeud}` ? "hor" : "";
  return `<div class="am-sections" data-cle="am-sections">
    ${pli("am-pli", ou === "lim", "gauge", "Limites", m.sans_effet ? `${limitesTxt(m)} : réglée mais sans effet` : limitesTxt(m), { quoi: "lim", noeud: i.noeud })}${ou === "lim" ? corpsLimites(vue, a, i, m, off) : ""}
    ${pli("am-pli", ou === "hor", "clock", "Heures d'ouverture", h?.fermee ? `Fermée jusqu'à ${h.demarrage}` : horaireTxt(h), { quoi: "hor", noeud: i.noeud })}${ou === "hor" ? corpsHoraire(vue, i, h, off) : ""}
  </div>`;
}

/** Bandeau d'une app suspendue, fermée par son horaire, ou qui attend un accord. */
export function bandeauxMaitrise(i) {
  const m = objet(i.maitrise), out = [];
  if (i.etat === "suspendue") out.push(`<p class="bandeau" data-cle="am-suspendue">${ic("pause")}Suspendue${fini(m.suspendue) ? ` depuis ${esc(duree(Math.max(60, Date.now() / 1000 - m.suspendue)))}` : ""} : elle ne travaille plus, mais garde sa mémoire. Reprends-la quand tu veux.</p>`);
  if (horaireValide(m.horaire) && m.horaire.fermee) out.push(`<p class="bandeau" data-cle="am-fermee">${ic("clock")}Fermée par son horaire : elle redémarre ${esc(fini(m.horaire.prochain_demarrage) ? quand(m.horaire.prochain_demarrage) : `à ${m.horaire.demarrage}`)}.</p>`);
  if (m.permissions_ajoutees) out.push(`<p class="bandeau warn" data-cle="am-ajout">${ic("shield-alert")}La nouvelle version demande des accès de plus. « Mettre à jour » te les montre et te laisse choisir : sans eux, ou avec.</p>`);
  return out.join("");
}

const installationDe = (vue, noeud) => {
  const a = vue.app();
  const l = (vue.detail?.id === a?.id ? vue.detail.installations : a?.installations) || [];
  return l.find((x) => x.noeud === noeud);
};
/** Relit la fiche et la liste tout de suite après un réglage. */
async function relire(vue) {
  vue.suiviLu = 0;
  await vue.charger([vue.idCourant]);
  const r = await lire("/api/apps").catch(() => null);
  if (r) S.apps = r;
}

export const actionsMaitrise = {                    // `this` : la vue Apps
  "am-perms"() { const a = this.app(); this.donnees.pli_perms = !(this.donnees.pli_perms ?? !a?.installations?.length); },
  "am-pli"({ quoi, noeud }) {
    const cle = `${quoi}|${noeud}`;
    if (this.donnees.pli === cle) { this.donnees.pli = ""; return; }
    this.donnees.pli = cle;
    const m = objet(installationDe(this, noeud)?.maitrise);
    if (quoi === "lim") this.donnees.lim = { cpu: m.cpu ?? null, memoire: m.memoire ?? null };
    else {
      const h = horaireValide(m.horaire) ? m.horaire : { actif: true, arret: "23:00", demarrage: "07:00", jours: JOURS.map((x) => x[0]) };
      this.donnees.hor = { actif: h.actif, jours: [...liste(h.jours)] };
      this.donnees.hor_arret = h.arret;
      this.donnees.hor_demarrage = h.demarrage;
    }
  },
  "am-lim"({ k, v }) { if (k === "cpu" || k === "memoire") this.donnees.lim = { ...this.donnees.lim, [k]: v === "" ? null : Number(v) }; },
  async "am-lim-ok"({ noeud }) {
    const { cpu, memoire: m } = this.donnees.lim || {};
    noterTaches(await agir(`/api/apps/${this.app().id}/limites`, { noeud, cpu: cpu ?? null, memoire: m ?? null }));
    this.donnees.pli = "";
    this.suiviLu = 0;
    toast("L'app redémarre avec cette limite, puis la tour vérifie qu'elle tient.");
  },
  "am-hor-actif"() { this.donnees.hor = { ...this.donnees.hor, actif: !this.donnees.hor?.actif }; },
  "am-hor-jour"({ j }) {
    const l = liste(this.donnees.hor?.jours);
    this.donnees.hor = { ...this.donnees.hor, jours: l.includes(j) ? l.filter((x) => x !== j) : JOURS.map((x) => x[0]).filter((x) => x === j || l.includes(x)) };
  },
  async "am-hor-ok"({ noeud }) {
    const d = this.donnees;
    await agir(`/api/apps/${this.app().id}/horaire`, { noeud, actif: Boolean(d.hor.actif), arret: d.hor_arret, demarrage: d.hor_demarrage, jours: d.hor.jours });
    d.pli = "";
    await relire(this);
    toast(d.hor.actif ? "Horaire enregistré." : "Horaire enregistré, mais éteint.", "ok");
  },
  async "am-relire"() { await chargerSuivi(this, true); },
};

// ------------------------------------------------------------------------------------------------ mise à jour groupée
/** Les apps qui ont une nouvelle version, cochées : décoche celles qui attendront. */
export function ouvrirSelection() {
  const dispo = liste(S.apps?.catalogue).flatMap((a) => liste(a.installations).filter((i) => i.maj?.maj_disponible).map((i) => ({ a, i, cle: `${a.id}|${i.noeud}`, plus: Boolean(i.maitrise?.permissions_ajoutees) })));
  if (!dispo.length) { toast("Aucune mise à jour en attente."); return; }
  const plusieurs = new Set(dispo.map((x) => x.i.noeud)).size > 1;
  const d = ouvrir({
    classe: "etroit am-dlg-maj",
    donnees: { choix: dispo.map((x) => x.cle) },
    rendu: () => {
      const c = d.donnees.choix, n = c.length;
      return `${enteteDialogue("Choisir les mises à jour", { icone: "download", sous: "Une par une. Si l'une échoue, les autres continuent." })}
      <div class="dlg-corps"><ul class="am-choix">${dispo.map((x) => `<li><button type="button" role="checkbox" aria-checked="${c.includes(x.cle)}" data-action="am-cocher" data-k="${esc(x.cle)}" data-cle="mc-${esc(x.cle)}">
          <span class="am-case">${c.includes(x.cle) ? ic("check") : ""}</span><span class="app-icone mini">${ic(x.a.icone)}</span>
          <span class="am-choix-nom"><b>${esc(x.a.nom)}</b><small>${x.plus ? "Sans son nouvel accès, à lire dans sa fiche" : x.i.maitrise?.horaire?.fermee ? "Fermée : mise à jour sans la rallumer" : plusieurs ? NOM(x.i.noeud) : "Réglages et données gardés"}</small></span></button></li>`).join("")}</ul></div>
      <footer class="dlg-pied">${btn("fermer", "Annuler", { classe: "discret" })}${btn("am-maj-ok", n ? `Mettre à jour la sélection (${n})` : "Mettre à jour la sélection", { icone: "download", classe: "plein", off: !n })}</footer>`;
    },
    actions: {
      "am-cocher"({ k }) { const c = d.donnees.choix; d.donnees.choix = c.includes(k) ? c.filter((x) => x !== k) : [...c, k]; },
      async "am-maj-ok"() {
        const apps = dispo.filter((x) => d.donnees.choix.includes(x.cle)).map((x) => ({ id: x.a.id, noeud: x.i.noeud }));
        const r = await agir("/api/apps/maj/selection", { apps });
        noterTaches(r);
        d.fermer();
        const rate = liste(r.noeuds).find((x) => !x.ok);
        if (rate) toast(`${NOM(rate.noeud)} : ${rate.erreur || "échec"}`, "erreur");
        else toast("Mise à jour lancée : chaque app redémarre à son tour.");
      },
    },
  });
}

// ------------------------------------------------------------------------------------------------ page « Santé des apps »
export const ongletsApps = (o) => `<div class="rm-onglets am-onglets" data-cle="am-onglets"><div class="segments" role="tablist" aria-label="Applications">
  ${[["catalogue", "#/apps", "Catalogue"], ["sante", "#/apps/sante", "Santé des apps"]].map(([id, h, n]) => `<a role="tab" class="${o === id ? "actif" : ""}" href="${h}"${o === id ? ' aria-selected="true"' : ""}>${n}</a>`).join("")}</div></div>`;

function reponseTxt(a) {
  if (!a.web) return ["–", "pas de page web"];
  if (a.etat !== "actif") return ["–", "app arrêtée"];
  const r = a.reponse;
  if (!r || typeof r !== "object") return ["…", "mesure en cours"];
  if (!fini(r.ms)) return ["Muette", `ne répond pas${fini(r.t) ? ` (${hm(r.t)})` : ""}`, "crit"];
  return [`${nf(r.ms)} ms`, `mesuré à ${hm(r.t)}${r.code >= 500 ? `, erreur ${nf(r.code)}` : ""}`, r.code >= 500 || r.ms > 2000 ? "warn" : ""];
}
const mesureApp = (icone, nom, valeur, sous, ton = "", plus = "") => `<div class="am-mesure ${ton}"><dt>${ic(icone)}${nom}</dt><dd><b>${valeur}</b>${sous ? `<small>${sous}</small>` : ""}${plus}</dd></div>`;

function carteSante(a, plusieurs) {
  const [ton, nom] = etatApp(a.etat), marche = a.etat === "actif" || a.etat === "partiel";
  const [rv, rs, rt] = reponseTxt(a);
  const maxCpu = fini(a.cpu_limite) ? a.cpu_limite * Math.max(1, fini(a.conteneurs) ? a.conteneurs : 1) : a.coeurs;
  const maxMem = fini(a.memoire_limite) ? a.memoire_limite * 2 ** 20 * Math.max(1, fini(a.conteneurs) ? a.conteneurs : 1) : null;
  const h = horaireValide(a.horaire) && a.horaire.actif ? a.horaire : null;
  const r7 = fini(a.redemarrages_7j) ? a.redemarrages_7j : 0;
  return `<article class="carte am-app" data-cle="as-${esc(a.noeud)}-${esc(a.id)}">
    <header><span class="app-icone">${ic(a.icone || "container")}</span><div><h3><a href="#/apps/${esc(a.id)}">${esc(a.nom)}</a></h3><small>${plusieurs ? `${NOM(a.noeud)} · ` : ""}${marche && fini(a.depuis) ? `en marche depuis ${esc(duree(Math.max(60, Date.now() / 1000 - a.depuis)))}` : a.etat === "suspendue" ? "gelée, mémoire gardée" : h?.fermee ? `rouvre à ${esc(h.demarrage)}` : "à l'arrêt"}</small></div>${pastille(ton, nom)}</header>
    ${a.boucle ? `<p class="bandeau warn">${ic("triangle-alert")}Elle redémarre en boucle : regarde son journal, ou arrête-la.</p>` : ""}
    <dl class="am-mesures">
      ${mesureApp("cpu", "Processeur", marche ? coeurs(a.cpu) : "–", a.mesure === false ? "mesure indisponible sur ce système" : fini(a.cpu_limite) ? `limite ${coeurs(a.cpu_limite)}${a.sans_effet === "ecart" ? ", sans effet" : ""}` : "sans limite", a.sans_effet === "ecart" ? "warn" : "", marche && fini(a.cpu) ? jauge((a.cpu / maxCpu) * 100) : "")}
      ${mesureApp("memory-stick", "Mémoire", fini(a.memoire) ? memoire(a.memoire) : "–", a.mesure === false ? "mesure indisponible sur ce système" : maxMem ? `limite ${mo(a.memoire_limite)}${a.sans_effet ? ", sans effet" : ""}` : a.options?.noyau_memoire === false ? "non mesurable sur ce Pi" : "sans limite", "", fini(a.memoire) && maxMem ? jauge((a.memoire / maxMem) * 100) : "")}
      ${mesureApp("globe", "Page web", rv, rs, rt)}
      ${mesureApp("rotate-cw", "Redémarrages", nf(r7), `en 7 jours${fini(a.redemarrages) ? ` (Docker\u00a0: ${nf(a.redemarrages)})` : ""}`, r7 >= 3 ? "warn" : "")}
      ${mesureApp("signal", "Données du jour", a.donnees ? volume((a.donnees.rx || 0) + (a.donnees.tx || 0)) : "–", a.donnees ? `↓ ${volume(a.donnees.rx)} · ↑ ${volume(a.donnees.tx)}` : "réseau de la tour : non mesurable")}
      ${mesureApp("clock", "Horaire", h ? `${esc(h.arret)} → ${esc(h.demarrage)}` : "Aucun", h ? `fermée, ${esc(joursTxt(h.jours))}` : "toujours ouverte")}
    </dl></article>`;
}

export function pageSante(vue) {
  const tete = `${entete('<span class="large-seul">Santé des apps</span><span class="etroit-seul">Santé</span>', { retour: "#/apps", sous: "Processeur, mémoire, réponse, redémarrages et données de chaque app" })}${ongletsApps("sante")}`;
  if (!vue.suivi) return `${tete}${vue.suiviErreur ? vide("heart-pulse", "Santé indisponible", esc(vue.suiviErreur)) : `<div class="attente">${ic("loader-circle", "tourne")}</div>`}`;
  const l = lignesSuivi(vue), plusieurs = new Set(l.map((a) => a.noeud)).size > 1;
  const rang = (a) => (a.etat === "erreur" || a.boucle ? 0 : a.etat === "actif" || a.etat === "partiel" ? 1 : 2);
  l.sort((x, y) => rang(x) - rang(y) || (y.cpu || 0) - (x.cpu || 0) || String(x.nom).localeCompare(String(y.nom), "fr"));
  const erreurs = liste(vue.suivi.noeuds).filter((n) => typeof n?.erreur === "string");
  return `${tete}
    ${erreurs.map((n) => `<p class="bandeau warn">${ic("triangle-alert")}${NOM(n.noeud)} : ${esc(n.erreur)}</p>`).join("")}
    ${l.length ? `<div class="am-grille" data-cle="am-grille">${l.map((a) => carteSante(a, plusieurs)).join("")}</div>
      <p class="note-fine">${ic("info")}Relu toutes les 10 s ; le temps de réponse, toutes les 5 minutes au plus, mesuré depuis la tour elle-même. Redémarrages : après un plantage, pas ceux que tu demandes ; entre parenthèses, le compteur de Docker depuis le dernier démarrage.</p>`
    : vide("layout-grid", "Aucune app installée", "Installe une app : sa santé s'affichera ici.", `<a class="btn plein" href="#/apps">${ic("layout-grid")}<span>Voir le catalogue</span></a>`)}`;
}

// ------------------------------------------------------------------------------------------------ données par app (page Données 4G)
const PERIODES = [["aujourdhui", "Aujourd'hui"], ["j7", "7 jours"], ["mois", "Ce mois"]];
const somme = (p) => (Array.isArray(p) ? (Number(p[0]) || 0) + (Number(p[1]) || 0) : 0);

export function blocDonneesApps(vue) {
  const per = PERIODES.some((p) => p[0] === vue.dnaPeriode) ? vue.dnaPeriode : "aujourdhui";
  const noeuds = liste(vue.dna?.noeuds).filter((n) => n && typeof n === "object");
  const l = noeuds.flatMap((n) => liste(n.apps).filter((a) => a && typeof a.nom === "string").map((a) => ({ ...a, noeud: n.noeud }))).filter((a) => somme(a[per]) > 0).sort((x, y) => somme(y[per]) - somme(x[per])).slice(0, 24);
  const max = Math.max(1, ...l.map((a) => somme(a[per]))), hote = [...new Set(noeuds.flatMap((n) => liste(n.reseau_hote)))].filter((x) => typeof x === "string").slice(0, 8);
  const plusieurs = new Set(noeuds.filter((n) => liste(n.apps).length).map((n) => n.noeud)).size > 1;
  return `<div class="carte bloc" data-cle="dn-apps">
    <h2 class="bloc-titre">${ic("layout-grid")}Données par app</h2>
    <div class="segments am-periodes">${PERIODES.map(([v, nom]) => `<button type="button" class="${per === v ? "actif" : ""}" data-action="dn-apps-periode" data-v="${v}">${nom}</button>`).join("")}</div>
    ${!vue.dna ? `<div class="attente">${ic("loader-circle", "tourne")}</div>` : l.length ? `<ul class="am-donnees">${l.map((a) => `<li data-cle="da-${esc(a.noeud)}-${esc(a.id)}"><span class="app-icone mini">${ic(appCatalogue(a.id)?.icone || "container")}</span>
      <div><div class="am-donnees-l"><b>${esc(a.nom)}</b>${a.installee === false ? "<em>désinstallée</em>" : plusieurs ? `<em>${NOM(a.noeud)}</em>` : ""}<span>${volume(somme(a[per]))}</span></div>${jauge((somme(a[per]) / max) * 100, "accent")}<small>↓ ${volume(a[per][0])} reçus · ↑ ${volume(a[per][1])} envoyés</small></div></li>`).join("")}</ul>`
      : `<p class="note-fine">${ic("info")}Rien de compté sur cette période. La tour relève les apps chaque minute.</p>`}
    <p class="note-fine">${ic("info")}C'est le trafic total de chaque app, <b>réseau de la maison compris</b> : un film regardé sur la télé compte, sans toucher à ta 4G. Quand une app a plusieurs conteneurs, ce qu'ils se disent entre eux est compté des deux côtés. Les téléchargements des installations et des mises à jour ne sont attribués à aucune app.${hote.length ? ` Non mesurable, car branchée sur le réseau de la tour : ${esc(hote.join(", "))}.` : ""}</p>
  </div>`;
}
export async function chargerDonneesApps(vue) { vue.dna = await lire("/api/apps-donnees").catch(() => vue.dna || { noeuds: [] }); }

// ------------------------------------------------------------------------------------------------ panneau « Qui utilise le processeur »
const appsDuNoeud = (nom) => liste(S.etat?.noeuds?.find((n) => n.nom === nom)?.apps);
/** Bouton « Suspendre » d'une app qui tourne sur ce Pi ("" sinon). */
export function boutonSuspendre(nom, id) {
  const i = appsDuNoeud(nom).find((x) => x.id === id);
  return i?.etat === "actif" && appCatalogue(id) !== null ? btn("am-suspendre", "Suspendre", { icone: "pause", classe: "am-mini", d: { id, noeud: nom }, off: Boolean(tachePour(id, nom)), titre: `Suspendre ${appCatalogue(id)?.nom || id}` }) : "";
}
export function suspenduesDuNoeud(nom) {
  const l = appsDuNoeud(nom).filter((x) => x.etat === "suspendue");
  return l.length ? `<ul class="am-suspendues" data-cle="am-suspendues">${l.map((x) => `<li>${ic("pause")}<span><b>${esc(appCatalogue(x.id)?.nom || x.id)}</b> est suspendue</span>${btn("am-reprendre", "Reprendre", { icone: "play", classe: "am-mini", d: { id: x.id, noeud: nom }, off: Boolean(tachePour(x.id, nom)) })}</li>`).join("")}</ul>` : "";
}
async function basculer(verbe, { id, noeud }) {
  noterTaches(await agir(`/api/apps/${encodeURIComponent(id)}/${verbe}`, { noeud }));
  toast(verbe === "suspendre" ? "Suspendue : elle ne travaille plus, sa mémoire est gardée." : "L'app reprend.");
  rendre();
}
export const actionsProcesseur = { "am-suspendre": (d) => basculer("suspendre", d), "am-reprendre": (d) => basculer("reprendre", d) };

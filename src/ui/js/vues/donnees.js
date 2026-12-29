// 1.0.59 : données 4G et modes en un bouton.
//   - panneau Réglages › Données 4G : compteur de la tour (aujourd'hui, ce mois, 30 jours), forfait et sa barre, mode
//     économie de données, cadence de la mesure du débit, ce que la tour consomme toute seule ;
//   - boutons de mode (accueil sur téléphone, PC et écran tactile de la tour), pastille du mode actif et temps restant ;
//   - bandeau discret « économie de données active » (toutes les pages).
// Contrat : ydz/donnees.py et ydz/modes.py. Les textes venus du démon passent par esc() ; les noms de mode, durées et
// réglages envoyés sont pris dans des listes fermées (le démon revérifie tout).
import { esc, ic, octets } from "../outils.js";
import { S, btn, interrupteur, ouvrir, enteteDialogue, choisir, toast, rendre, champ, confirmer } from "../noyau.js";
import { lire, agir } from "../api.js";
import { blocDonneesApps, chargerDonneesApps } from "./maitrise.js";      // 1.0.67 : données par app

// ------------------------------------------------------------------------------------------------ formats
const GO = 1e9;
const nf = (v, d = 0) => Number(v).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
/** Octets lisibles : « 1,2 Go », « 840 Mo » (puissances de 10, comme les opérateurs). */
export function volume(n) {
  if (!Number.isFinite(n) || n < 0) return "–";
  if (n >= GO) return `${nf(n / GO, n < 100 * GO ? 1 : 0)} Go`;
  return octets(n);
}
const unites = (n) => { const [v, u] = volume(n).split(" "); return `${esc(v)}<small>${esc(u || "")}</small>`; };
const DATE_COURTE = { day: "numeric", month: "short" };
const dateIso = (s) => (typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s) ? new Date(`${s}T12:00:00`) : null);
const jourCourt = (s) => dateIso(s)?.toLocaleDateString("fr-FR", DATE_COURTE) || "–";
const hm = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });

// ------------------------------------------------------------------------------------------------ modes
// Liste FERMÉE, dans l'ordre d'affichage. Le texte détaillé (ce que le mode change, mot pour mot) vient du démon.
export const MODES_UI = [
  ["nuit", "Nuit", "moon", "Écran en nuit, musique coupée"],
  ["absent", "Absent", "door-open", "Écran éteint, économie, alerte aux inconnus"],
  ["cinema", "Cinéma", "clapperboard", "Ne pas déranger 3 h, ventilateur discret"],
  ["travail", "Travail", "laptop", "Notifications en silence, sauf les critiques"],      // 1.0.63 (A63-06)
  ["vacances", "Vacances", "umbrella", "Écran éteint, alertes renforcées"],               // 1.0.63
  ["normal", "Normal", "sun", "Tout revient comme avant"],
];
const MODE = Object.fromEntries(MODES_UI.map(([id, nom, icone, court]) => [id, { id, nom, icone, court }]));
const DUREES = [["", "Sans limite"], ["1h", "1 h"], ["3h", "3 h"], ["7h", "Jusqu'à 7 h"]];
// 1.0.63 : Travail a toujours une fin (1 h, 2 h, 4 h ou jusqu'à une heure choisie) ; Vacances, une date de retour.
const DUREES_TRAVAIL = [["1h", "1 h"], ["2h", "2 h"], ["4h", "4 h"], ["heure", "Jusqu'à…"]];
const dureesDe = (id) => (id === "travail" ? DUREES_TRAVAIL : DUREES);
const deux = (n) => String(n).padStart(2, "0");
const isoJour = (d) => `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`;
const dansJours = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return isoJour(d); };

function etatMode(e = S.etat) {
  const m = e?.mode;
  return m && MODE[m.actif] ? m : null;
}

/** « encore 1 h 47 », « jusqu'à 07:00 », « sans limite ». */
export function resteMode(m) {
  if (!m || m.actif === "normal") return "";
  if (Number.isFinite(m.fin)) {
    const s = Math.max(0, m.fin - Date.now() / 1000);
    if (m.duree === "7h" || m.duree === "heure") return `jusqu'à ${hm(m.fin)}`;
    if (m.duree === "retour") return `retour le ${new Date(m.fin * 1000).toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" })}`;
    const h = Math.floor(s / 3600), mn = Math.floor((s % 3600) / 60);
    return h ? `encore ${h} h ${String(mn).padStart(2, "0")}` : `encore ${Math.max(1, mn)} min`;
  }
  return "sans limite";
}

// A59-09 : les textes fixes de chaque mode ne sont plus dans chaque /api/etat : lus une fois sur GET /api/mode.
let TEXTES_MODES = null;
async function chargerTextesModes() {
  if (TEXTES_MODES) return;
  const r = await lire("/api/mode").catch(() => null);
  if (Array.isArray(r?.modes)) TEXTES_MODES = r.modes;
}
function changeDe(id, e = S.etat) {
  const propre = (l) => (Array.isArray(l) ? l.filter((t) => typeof t === "string").slice(0, 8) : []);
  if (e?.mode?.actif === id && Array.isArray(e.mode.change) && e.mode.change.length) return propre(e.mode.change);
  const m = (TEXTES_MODES || e?.mode?.modes || []).find((x) => x?.id === id);
  return propre(m?.change);
}

/** Pastille du mode actif (nom et temps restant). */
export function pastilleMode(e = S.etat, o = {}) {
  const m = etatMode(e);
  if (!m || m.actif === "normal") return "";
  const d = MODE[m.actif];
  const attente = Number.isInteger(m.notifs_en_attente) && m.notifs_en_attente > 0
    ? `<span class="pm-attente">${ic("bell-off")}${m.notifs_en_attente}</span>` : "";
  const corps = `${ic(d.icone)}<b>Mode ${esc(d.nom)}</b><em>${esc(resteMode(m))}</em>${attente}`;
  return o.bouton
    ? `<button type="button" class="pastille-mode pm-${esc(m.actif)}" data-action="mode-ouvrir" data-mode="${esc(m.actif)}" data-cle="pastille-mode" aria-label="Mode ${esc(d.nom)} : ${esc(resteMode(m))}">${corps}</button>`
    : `<span class="pastille-mode pm-${esc(m.actif)}" data-cle="pastille-mode">${corps}</span>`;
}

/** Les quatre gros boutons de mode (accueil). */
export function bandeModes(e = S.etat) {
  const m = etatMode(e);
  if (!m) return "";
  const actif = m.actif;
  const change = actif !== "normal" ? changeDe(actif, e) : [];
  return `<section class="bande-modes${actif !== "normal" ? " avec-mode" : ""}" data-cle="modes" aria-label="Modes">
    <div class="bm-tete"><h2 class="intertitre">Modes</h2>${actif !== "normal" ? pastilleMode(e, { bouton: true }) : `<span class="bm-aide">Un bouton change plusieurs réglages ; « Normal » remet tout.</span>`}</div>
    <div class="bm-grille">${MODES_UI.map(([id, nom, icone, court]) => `<button type="button" class="bm-btn bm-${id}${actif === id ? " actif" : ""}" data-action="mode-ouvrir" data-mode="${id}" data-cle="mb-${id}" aria-pressed="${actif === id}">
      <span class="bm-ic">${ic(icone)}</span><span class="bm-txt"><b>${nom}</b><small>${esc(court)}</small></span></button>`).join("")}</div>
    ${change.length ? `<ul class="mode-change" data-cle="mode-change">${change.map((t) => `<li>${ic("check")}<span>${esc(t)}</span></li>`).join("")}</ul>` : ""}
    ${m.ventilo_rendu ? `<p class="note-fine">${ic("thermometer")}La tour a chauffé : le ventilateur a repris son mode habituel.</p>` : ""}
  </section>`;
}

async function changerMode(mode, duree, plus = {}) {
  const corps = { mode, ...plus };
  if (duree) corps.duree = duree;
  const r = await agir("/api/mode", corps);
  if (S.etat && r && MODE[r.actif]) { S.etat.mode = r; rendre(); }
  return r;
}

/** Dialogue d'un mode : ce qu'il change, mot pour mot, la durée, puis « Activer ». Normal s'applique tout de suite. */
export async function ouvrirMode(id) {
  if (!MODE[id]) return;
  const m = etatMode();
  if (id === "normal") {
    if (!m || m.actif === "normal") { toast("Tu es déjà en mode normal."); return; }
    await changerMode("normal");
    toast("Retour au mode normal : les réglages sont revenus.", "ok");
    return;
  }
  await chargerTextesModes();
  const d = MODE[id];
  const actif = m?.actif === id;
  ouvrir({
    classe: "etroit dlg-mode",
    donnees: { duree: actif ? (m.duree || "") : id === "travail" ? "2h" : "", jusqua: "18:00", retour: dansJours(7) },
    rendu: (dlg) => {
      const change = changeDe(id);
      return `${enteteDialogue(`Mode ${esc(d.nom)}`, { icone: d.icone, sous: actif ? `Actif · ${esc(resteMode(m))}` : esc(d.court) })}
      <div class="dlg-corps">
        <h3 class="intertitre">Ce que ça change</h3>
        <ul class="mode-change dans-dialogue">${(change.length ? change : [d.court]).map((t) => `<li>${ic("check")}<span>${esc(t)}</span></li>`).join("")}</ul>
        <p class="note-fine">${ic("rotate-ccw")}« Normal » remet chaque réglage comme avant, sauf ceux que tu changes à la main entre-temps.</p>
        ${id === "vacances" ? `<h3 class="intertitre">Retour le</h3>
        <label class="mode-retour"><input class="champ" type="date" value="${esc(dlg.donnees.retour)}" min="${esc(dansJours(1))}" max="${esc(dansJours(30))}" data-champ="retour" aria-label="Date de retour"><small>Ce jour-là à midi, la tour passe en mode Absent (rien ne se rallume) jusqu'à ce que tu reviennes au mode Normal ; 30 jours au plus. Seulement depuis l'interface : un raccourci Siri ne peut ni le lancer ni le quitter.</small></label>`
        : `<h3 class="intertitre">Pendant</h3>
        <div class="segments durees" role="radiogroup" aria-label="Durée">${dureesDe(id).map(([v, nom]) => `<button type="button" class="${dlg.donnees.duree === v ? "actif" : ""}" role="radio" aria-checked="${dlg.donnees.duree === v}" data-action="mode-duree" data-v="${v}">${nom}</button>`).join("")}</div>
        ${id === "travail" && dlg.donnees.duree === "heure" ? `<label class="mode-retour"><input class="champ" type="time" value="${esc(dlg.donnees.jusqua)}" data-champ="jusqua" aria-label="Jusqu'à quelle heure"><small>La prochaine fois qu'il sera cette heure-là (24 h au plus).</small></label>` : ""}`}
      </div>
      <footer class="dlg-pied">
        ${actif ? btn("mode-normal-dlg", "Revenir au mode normal", { icone: "sun", classe: "discret" }) : btn("fermer", "Annuler", { classe: "discret" })}
        ${btn("mode-activer", actif ? "Changer la durée" : `Activer ${esc(d.nom)}`, { icone: d.icone, classe: "plein" })}
      </footer>`;
    },
    actions: {
      "mode-duree"({ v }) { if (dureesDe(id).some((x) => x[0] === v)) { this.donnees.duree = v; rendre(); } },
      fermer() { this.fermer(); },
      async "mode-activer"() {
        const dd = this.donnees;
        if (id === "vacances") {
          if (!/^\d{4}-\d{2}-\d{2}$/.test(dd.retour || "")) { toast("Choisis la date de retour.", "erreur"); return; }
          await changerMode(id, undefined, { retour: dd.retour });
          this.fermer();
          toast(`Mode Vacances activé : ${resteMode(S.etat?.mode)}.`, "ok");
          return;
        }
        if (id === "travail" && dd.duree === "heure" && !/^([01]\d|2[0-3]):[0-5]\d$/.test(dd.jusqua || "")) { toast("Indique l'heure de fin.", "erreur"); return; }
        if (id === "travail" && dd.duree === "heure") {
          // A63-05 : une heure tout juste passée (moins de 2 min) ou une fin à plus de 12 h : on demande confirmation
          const maintenant = new Date();
          const fin = new Date(maintenant); fin.setHours(Number(dd.jusqua.slice(0, 2)), Number(dd.jusqua.slice(3)), 0, 0);
          const juste = maintenant - fin >= 0 && maintenant - fin < 120000;
          if (fin <= maintenant) fin.setDate(fin.getDate() + 1);
          const s = (fin - maintenant) / 1000;
          if (juste || s > 12 * 3600) {
            const h = Math.floor(s / 3600), mn = Math.floor((s % 3600) / 60);
            const jour = fin.toDateString() === maintenant.toDateString() ? "aujourd'hui" : "demain";
            const oui = await confirmer({ titre: "Mode Travail aussi longtemps ?", icone: "laptop", libelle: "Oui, activer",
              texte: `Jusqu'à ${jour} ${dd.jusqua}, soit ${h} h ${String(mn).padStart(2, "0")} ?` });
            if (!oui) return;
          }
        }
        await changerMode(id, dd.duree || undefined, id === "travail" && dd.duree === "heure" ? { jusqua: dd.jusqua } : {});
        this.fermer();
        toast(`Mode ${d.nom} activé${dd.duree ? ` (${dd.duree === "heure" ? `jusqu'à ${dd.jusqua}` : dureesDe(id).find((x) => x[0] === dd.duree)[1].toLowerCase()})` : ""}.`, "ok");
      },
      async "mode-normal-dlg"() {
        await changerMode("normal");
        this.fermer();
        toast("Retour au mode normal : les réglages sont revenus.", "ok");
      },
    },
  });
}

/** Actions valables partout (accueil, écran de la tour, pastille, palette). */
export const actionsModes = {
  "mode-ouvrir"({ mode }) { return ouvrirMode(mode); },
  async "mode-normal"() {
    await changerMode("normal");
    toast("Retour au mode normal.", "ok");
  },
};

// ------------------------------------------------------------------------------------------------ bandeau
/** Bandeau discret, sur toutes les pages, tant que le mode économie de données est allumé. */
export function bandeauEco(e = S.etat) {
  const eco = e?.donnees?.eco;
  if (!eco?.actif) return "";
  const par = eco.par === "auto80" ? " · activée à 80 % du forfait" : eco.par === "mode" ? " · mode Absent" : "";
  return `<a class="bandeau-eco" href="#/reglages/donnees" data-cle="bandeau-eco">${ic("leaf")}<span><b>Économie de données</b><span class="large-seul"> : relevés espacés, mises à jour à la main</span>${esc(par)}</span>${ic("chevron-right")}</a>`;
}

/** Puce de la bande de suivi de l'accueil quand le forfait passe 80 %. */
export function puceForfait(e = S.etat) {
  const p = e?.donnees?.periode;
  const go = e?.donnees?.forfait?.go;
  if (!go || !Number.isFinite(p?.pourcent) || p.pourcent < 80) return "";
  const ton = p.pourcent >= 100 ? "crit" : "warn";
  return `<a class="puce-suivi ${ton}" href="#/reglages/donnees" data-cle="bs-forfait">${ic("signal")}<span>Forfait 4G : ${nf(Math.floor(p.pourcent))} % (${esc(volume(p.octets))} sur ${nf(go)} Go)</span></a>`;
}

// ------------------------------------------------------------------------------------------------ panneau
export async function chargerDonnees(vue) {
  [vue.dn] = await Promise.all([lire("/api/donnees").catch(() => vue.dn || null), chargerDonneesApps(vue)]);
}

function histogramme(jours) {
  const l = Array.isArray(jours) ? jours.slice(-30) : [];
  if (!l.length) return `<p class="note-fine">${ic("info")}L'historique se remplit jour après jour (relevé toutes les minutes).</p>`;
  const totaux = l.map((j) => (Number(j.rx) || 0) + (Number(j.tx) || 0));
  const max = Math.max(1, ...totaux);
  const W = 300, H = 92, pas = W / 30, larg = Math.max(2, pas * 0.68);
  const decal = (30 - l.length) * pas;
  const barres = l.map((j, i) => {
    const h = Math.max(1.5, (totaux[i] / max) * (H - 4));
    const x = decal + i * pas + (pas - larg) / 2;
    return `<rect class="${i === l.length - 1 ? "auj" : ""}" x="${x.toFixed(1)}" y="${(H - h).toFixed(1)}" width="${larg.toFixed(1)}" height="${h.toFixed(1)}" rx="1.5"><title>${esc(jourCourt(j.date))} : ${esc(volume(totaux[i]))}</title></rect>`;
  }).join("");
  const moy = totaux.reduce((a, b) => a + b, 0) / totaux.length;
  return `<figure class="dn-histo" data-cle="dn-histo">
    <figcaption><span>${l.length} dernier${l.length > 1 ? "s" : ""} jour${l.length > 1 ? "s" : ""}</span><span>moyenne ${esc(volume(moy))} par jour · pic ${esc(volume(max))}</span></figcaption>
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Données par jour, ${l.length} derniers jours">${barres}</svg>
    <div class="dn-histo-axe"><span>${esc(jourCourt(l[0].date))}</span><span>aujourd'hui</span></div>
  </figure>`;
}

function blocForfait(d) {
  const go = d.forfait?.go;
  const p = d.periode || {};
  if (!go) {
    return `<div class="dn-forfait vide-forfait">
      <p class="texte">Indique ton forfait pour voir où tu en es : une barre, et une alerte à 80 % puis à 100 %.</p>
      ${btn("dn-forfait", "Indiquer mon forfait", { icone: "signal", classe: "plein" })}</div>`;
  }
  const pc = Number.isFinite(p.pourcent) ? p.pourcent : 0;
  const ton = pc >= 100 ? "crit" : pc >= 80 ? "warn" : "";
  return `<div class="dn-forfait ${ton}" data-cle="dn-forfait">
    <div class="dn-forfait-l"><b>${esc(volume(p.octets || 0))}</b><span>sur ${nf(go)} Go</span><em>${nf(Math.floor(pc))} %</em></div>
    <span class="jauge ${ton || "accent"}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(Math.min(100, pc))}" aria-label="Forfait consommé"><i style="width:${Math.min(100, pc).toFixed(1)}%"></i><b class="dn-repere" style="left:80%"></b></span>
    <div class="dn-forfait-pied"><span>du ${esc(jourCourt(p.debut))} au ${esc(jourCourt(p.fin))}</span><span>${Number.isInteger(p.jours_restants) ? `${p.jours_restants} jour${p.jours_restants > 1 ? "s" : ""} restant${p.jours_restants > 1 ? "s" : ""}` : ""}</span></div>
    <button type="button" class="reglage-ligne" data-action="dn-forfait"><span>${ic("signal")}Forfait</span><b>${nf(go)} Go · remise le ${nf(d.forfait.jour)}${ic("chevron-right")}</b></button>
  </div>`;
}

function noteHonnete(d) {
  if (!d.disponible) {
    return `<p class="bandeau warn">${ic("triangle-alert")}Compteur indisponible : YDZ ne trouve pas l'interface réseau de la tour (ou ses compteurs).</p>`;
  }
  const i = `<b class="mono">${esc(d.interface || "?")}</b>`;
  return d.portee === "internet"
    ? `<p class="note-fine" data-cle="dn-portee">${ic("info")}Compté sur ${i}, le modem 4G de la tour : seul son trafic Internet passe par là. C'est le trafic de la <b>tour</b> (ses apps comprises), pas celui de toute la maison.</p>`
    : `<p class="note-fine" data-cle="dn-portee">${ic("info")}C'est le trafic de la <b>tour</b> (ses apps comprises), pas celui de toute la maison. Il est compté sur ${i}, qui porte aussi le <b>trafic local</b> (sauvegarde vers le PC, autres Pi, appareils qui affichent cette page) : YDZ ne sait pas le séparer d'Internet sans outil réservé à l'administrateur. Le compteur de ta box 4G fait foi.</p>`;
}

const CADENCES = [[60, "1 h"], [360, "6 h"], [1440, "1 jour"], [0, "Jamais"]];

// 1.0.62 : « seulement quand la tour est au calme » et pourquoi la dernière mesure a été repoussée
const heureJour = (t) => (Number.isFinite(t) ? new Date(t * 1000).toLocaleString("fr-FR", { weekday: "short", hour: "2-digit", minute: "2-digit" }) : "–");
function blocCalme(c) {
  const rp = c.repousse && typeof c.repousse === "object" ? c.repousse : null;
  const dr = c.derniere_repousse && typeof c.derniere_repousse === "object" ? c.derniere_repousse : null;
  const quoi = (x) => (x?.quoi === "nuit" ? "Le test complet de la nuit" : "La mesure");
  let etat = "";
  if (rp && typeof rp.raison === "string") {
    etat = `<p class="bandeau" data-cle="dn-repousse">${ic("clock")}${quoi(rp)} attend : ${esc(rp.raison)}. Nouvel essai toutes les 5 minutes${Number.isFinite(rp.limite) && rp.quoi !== "nuit" ? ` ; au plus tard ${esc(heureJour(rp.limite))}, elle partira quand même` : ""}.</p>`;
  } else if (dr && typeof dr.raison === "string") {
    const fin = dr.sautee ? "sauté cette nuit-là (il partira la nuit suivante quoi qu'il arrive)"
      : dr.forcee ? `faite quand même ${esc(heureJour(dr.faite))}, au bout de 24 h d'attente`
      : `faite ${esc(heureJour(dr.faite))}, une fois la tour au calme`;
    etat = `<p class="note-fine" data-cle="dn-derniere-repousse">${ic("clock")}Dernière mesure repoussée ${esc(heureJour(dr.depuis))} parce que ${esc(dr.raison)} : ${fin}.</p>`;
  }
  return `<label class="reglage en-ligne cadre dn-calme" data-cle="dn-calme"><span class="reglage-nom">Seulement quand la tour est au calme</span>${interrupteur("dn-calme", c.calme !== false, {}, "Seulement quand la tour est au calme")}
      <small>La mesure attend que le processeur se repose, qu'aucune sauvegarde, mise à jour ou téléchargement d'app ne tourne et que le réseau soit tranquille : sinon elle fausserait le résultat et chargerait la 4G deux fois. Jamais plus de 24 h de retard ; la cadence choisie ne change pas.</small></label>
    ${etat}`;
}

export function panneauDonnees(vue) {
  const d = vue.dn || S.etat?.donnees;
  if (!d) return `<div class="attente">${ic("loader-circle", "tourne")}</div>`;
  const eco = d.eco || {};
  const c = vue.dn?.controle || null;
  const aujourdhui = (d.aujourdhui?.rx || 0) + (d.aujourdhui?.tx || 0);
  const mois = (d.mois?.rx || 0) + (d.mois?.tx || 0);
  const inv = Array.isArray(vue.dn?.inventaire) ? vue.dn.inventaire.slice(0, 20) : [];
  const effets = Array.isArray(vue.dn?.effets_eco) ? vue.dn.effets_eco.slice(0, 10) : [];
  const mo = (v) => (v == null ? "variable" : v === 0 ? "0" : v < 1 ? `< 1 Mo` : `${nf(v)} Mo`);
  return `
  <div class="carte bloc donnees-compteur" data-cle="dn-compteur">
    <div class="dn-chiffres">
      <div><span>${ic("calendar")}Aujourd'hui</span><b class="chiffre">${unites(aujourdhui)}</b><em>↓ ${esc(volume(d.aujourdhui?.rx || 0))} · ↑ ${esc(volume(d.aujourdhui?.tx || 0))}</em></div>
      <div><span>${ic("history")}Ce mois-ci</span><b class="chiffre">${unites(mois)}</b><em>↓ ${esc(volume(d.mois?.rx || 0))} · ↑ ${esc(volume(d.mois?.tx || 0))}</em></div>
    </div>
    ${blocForfait(d)}
    ${histogramme(vue.dn?.jours)}
    ${noteHonnete(d)}
  </div>

  ${blocDonneesApps(vue)}

  <div class="carte bloc donnees-eco${eco.actif ? " actif" : ""}" data-cle="dn-eco">
    <label class="reglage en-ligne"><span class="reglage-nom">${ic("leaf")}Économie de données</span>${interrupteur("dn-eco", Boolean(eco.actif), {}, "Économie de données")}
      <small>${eco.actif ? `Allumée${eco.par === "auto80" ? " toute seule à 80 % du forfait" : eco.par === "mode" ? " par le mode Absent" : ""}${Number.isFinite(eco.depuis) ? ` depuis ${esc(new Date(eco.depuis * 1000).toLocaleString("fr-FR", { weekday: "short", hour: "2-digit", minute: "2-digit" }))}` : ""}.` : "Éteinte : la tour garde ses cadences habituelles."}</small></label>
    ${effets.length ? `<ul class="dn-effets">${effets.map((t, i) => `<li class="${i === effets.length - 1 ? "jamais" : ""}">${ic(i === effets.length - 1 ? "shield-check" : "minus")}<span>${esc(t)}</span></li>`).join("")}</ul>` : ""}
    <label class="reglage en-ligne cadre${d.forfait?.go ? "" : " eteint"}"><span class="reglage-nom">L'activer tout seul à 80 % du forfait</span>${interrupteur("dn-auto80", Boolean(eco.auto80), {}, "Activer tout seul à 80 % du forfait")}
      <small>${!d.forfait?.go ? "Indique d'abord ton forfait." : d.portee === "internet" ? "Une fois par période au plus ; si tu l'éteins, elle reste éteinte jusqu'à la période suivante."
        : eco.auto80_effectif ? "Forcée malgré le réseau local : une fois par période au plus ; si tu l'éteins, elle reste éteinte jusqu'à la période suivante."
        : "Sans effet pour l'instant : le compteur inclut le réseau local de la tour (sauvegarde, autres Pi), il surestime ce qui passe par la 4G et déclencherait trop tôt."}</small></label>
    ${d.forfait?.go && eco.auto80 && d.portee !== "internet" ? `<label class="reglage en-ligne cadre" data-cle="dn-auto80-local"><span class="reglage-nom">L'activer quand même, réseau local compris</span>${interrupteur("dn-auto80-local", Boolean(eco.auto80_local), {}, "Activer quand même, réseau local compris")}
      <small>En connaissance de cause : le compteur de la tour compte aussi le trafic vers le PC et les autres Pi.</small></label>` : ""}
    <div class="sous-reglage"><span class="libelle-champ">${ic("gauge")}Mesure du débit pendant l'économie</span>
      <div class="segments">${[["jour", "1 fois par jour", "15 Mo"], ["jamais", "Jamais", "0 Mo"]].map(([v, nom, em]) => `<button type="button" class="${eco.debit === v ? "actif" : ""}" data-action="dn-eco-debit" data-v="${v}">${nom}<em>${em}</em></button>`).join("")}</div></div>
  </div>

  <div class="carte bloc donnees-cadence" data-cle="dn-cadence">
    <h2 class="bloc-titre">${ic("gauge")}Mesure du débit</h2>
    <p class="texte">Le contrôle léger de la connexion (≈ 15 Mo à chaque fois) et, s'il est fréquent, le test complet de la nuit (≈ 60 Mo).</p>
    <div class="segments dn-cadences">${CADENCES.map(([v, nom]) => {
      const est = c?.choix?.find((x) => x.intervalle_min === v);
      return `<button type="button" class="${c?.intervalle_min === v ? "actif" : ""}" data-action="dn-cadence" data-v="${v}">${nom}<em>${est ? `${nf(est.mo_jour)} Mo/j` : ""}</em></button>`;
    }).join("")}</div>
    ${c ? `<p class="note-fine">${ic("info")}${c.eco ? `Économie de données : ${c.effectif_min ? "une fois par jour" : "jamais"} en ce moment, soit <b>≈ ${nf(c.mo_jour)} Mo par jour</b>. Ta cadence revient quand l'économie s'éteint.`
      : `En ce moment : <b>≈ ${nf(c.mo_jour)} Mo par jour</b>${c.test_nuit ? ", test complet de la nuit compris" : ", sans test complet la nuit"}. « Lancer un test » (page Réseau) reste toujours possible.`}</p>` : ""}
    ${c ? blocCalme(c) : ""}
  </div>

  ${inv.length ? `<div class="carte bloc donnees-inventaire" data-cle="dn-inventaire">
    <h2 class="bloc-titre">${ic("chart-column")}Ce qu'elle consomme seule</h2>
    <p class="texte">Tout ce que la tour envoie ou télécharge sur Internet sans que tu le demandes.</p>
    <ul class="dn-inv">
      <li class="dn-inv-tete" aria-hidden="true"><span>Quoi</span><span>Normal</span><span>Économie</span></li>
      ${inv.map((x) => `<li data-cle="inv-${esc(x.cle)}"><span><b>${esc(x.nom)}</b><small>${esc(x.cadence)}</small></span><span>${esc(mo(x.normal_mo))}<small>par jour</small></span><span>${esc(mo(x.eco_mo))}<small>${esc(x.eco)}</small></span></li>`).join("")}
    </ul>
    <p class="note-fine">${ic("info")}Ordres de grandeur. Ce que tu lances toi-même (mises à jour, installations d'apps, test de débit) n'y est pas ; les apps (Minecraft, Jellyfin…) consomment selon leur usage.</p>
  </div>` : ""}`;
}

async function enregistrer(vue, corps, message) {
  const r = await agir("/api/donnees", corps);
  if (r) {
    vue.dn = { ...(vue.dn || {}), ...r };
    if (S.etat) S.etat.donnees = { ...(S.etat.donnees || {}), ...r };
  }
  rendre();
  if (message) toast(message, "ok");
  return r;
}

function ouvrirForfait(vue) {
  const f = (vue.dn || S.etat?.donnees)?.forfait || {};
  ouvrir({
    classe: "etroit",
    donnees: { go: f.go ? String(f.go) : "", jour: String(f.jour || 1), erreur: "" },
    rendu: (dlg) => `${enteteDialogue("Mon forfait 4G", { icone: "signal", sous: "Pour la barre de consommation et les alertes à 80 % et 100 %." })}
      <div class="dlg-corps">
        <label class="reglage"><span class="reglage-nom">Données par mois (Go)</span>${champ("go", dlg.donnees.go, { chiffres: true, max: 4, placeholder: "par exemple 100", label: "Go par mois" })}</label>
        <label class="reglage"><span class="reglage-nom">Remis à zéro le (jour du mois, 1 à 28)</span>${champ("jour", dlg.donnees.jour, { chiffres: true, max: 2, label: "Jour de remise à zéro" })}</label>
        ${dlg.donnees.erreur ? `<p class="bandeau warn">${ic("triangle-alert")}${esc(dlg.donnees.erreur)}</p>` : ""}
      </div>
      <footer class="dlg-pied">${f.go ? btn("dn-sans-forfait", "Pas de forfait", { classe: "discret" }) : btn("fermer", "Annuler", { classe: "discret" })}${btn("dn-forfait-ok", "Enregistrer", { icone: "check", classe: "plein" })}</footer>`,
    actions: {
      fermer() { this.fermer(); },
      async "dn-forfait-ok"() {
        const go = Number(String(this.donnees.go).trim()), jour = Number(String(this.donnees.jour).trim());
        if (!Number.isInteger(go) || go < 1 || go > 1000) { this.donnees.erreur = "Un nombre entier de Go, de 1 à 1000."; rendre(); return; }
        if (!Number.isInteger(jour) || jour < 1 || jour > 28) { this.donnees.erreur = "Le jour de remise à zéro va de 1 à 28."; rendre(); return; }
        await enregistrer(vue, { forfait_go: go, jour }, "Forfait enregistré.");
        this.fermer();
      },
      async "dn-sans-forfait"() {
        await enregistrer(vue, { forfait_go: null, eco_auto80: false }, "Forfait retiré.");
        this.fermer();
      },
    },
  });
}

export const actionsDonnees = {
  "dn-apps-periode"({ v }) { this.dnaPeriode = v; rendre(); },
  "dn-forfait"() { ouvrirForfait(this); },
  async "dn-eco"() {
    const v = !((this.dn || S.etat?.donnees)?.eco?.actif);
    await enregistrer(this, { eco: v }, v ? "Économie de données allumée." : "Économie de données éteinte.");
    await chargerDonnees(this);
    rendre();
  },
  async "dn-auto80"() {
    const d = this.dn || S.etat?.donnees;
    if (!d?.forfait?.go) { toast("Indique d'abord ton forfait."); return; }
    await enregistrer(this, { eco_auto80: !d.eco?.auto80 });
  },
  async "dn-auto80-local"() {
    const d = this.dn || S.etat?.donnees;
    await enregistrer(this, { eco_auto80_local: !d?.eco?.auto80_local });
  },
  async "dn-eco-debit"({ v }) {
    if (v !== "jour" && v !== "jamais") return;
    await enregistrer(this, { eco_debit: v });
    await chargerDonnees(this);
    rendre();
  },
  async "dn-calme"() {                            // 1.0.62
    const c = this.dn?.controle;
    const calme = !(c?.calme !== false);
    await agir("/api/reseau/controle", { calme });
    await chargerDonnees(this);
    rendre();
    toast(calme ? "La mesure du débit attendra que la tour soit au calme." : "La mesure du débit part à l'heure, même si la tour est occupée.", "ok");
  },
  async "dn-cadence"({ v }) {
    const n = Number(v);
    if (!CADENCES.some((x) => x[0] === n)) return;
    await agir("/api/reseau/controle", { intervalle_min: n });
    await chargerDonnees(this);
    rendre();
    toast("Cadence de la mesure du débit enregistrée.", "ok");
  },
};

// ------------------------------------------------------------------------------------------------ choix d'une cadence (page Réseau)
export async function choisirCadence(valeur) {
  return choisir({
    titre: "Fréquence du contrôle", valeur,
    options: [{ nom: "Toutes les 30 minutes", valeur: 30, aide: "≈ 780 Mo par jour avec le test de la nuit" },
              { nom: "Toutes les heures", valeur: 60, aide: "≈ 420 Mo par jour avec le test de la nuit" },
              { nom: "Toutes les 3 heures", valeur: 180, aide: "≈ 180 Mo par jour avec le test de la nuit" },
              { nom: "Toutes les 6 heures", valeur: 360, aide: "≈ 60 Mo par jour, sans test la nuit" },
              { nom: "Une fois par jour", valeur: 1440, aide: "≈ 15 Mo par jour, sans test la nuit" },
              { nom: "Jamais", valeur: 0, aide: "désactive le contrôle et le test de la nuit" }],
  });
}

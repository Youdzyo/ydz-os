// Tableau (1.0.68) : post-it, comptes à rebours et minuteurs favoris, sur l'accueil et sur l'écran de la tour.
//
// Contrat : ydz/tableau.py (bloc « tableau » de l'état, GET/POST /api/tableau). Lancer un favori passe par /api/horloge
// (mêmes limites qu'un minuteur ordinaire). Tout texte venu du démon est coupé puis échappé.
import { esc, ic } from "./outils.js";
import { S, btn, ouvrir, enteteDialogue, toast, rendre, interrupteur, dialogues, champ, confirmer } from "./noyau.js";
import { agir } from "./api.js";
import { invites } from "./ecran.js";

const RE_ID = /^[0-9a-f]{8}$/;
const RE_DATE = /^\d{4}-\d{2}-\d{2}$/;
export const COULEURS = [["jaune", "Jaune"], ["rose", "Rose"], ["vert", "Vert"], ["bleu", "Bleu"], ["orange", "Orange"]];
const ICONES_COMPTE = {
  vacances: ["Vacances", "umbrella"], voyage: ["Voyage", "plane"], anniversaire: ["Anniversaire", "cake"], fete: ["Fête", "sparkles"], concert: ["Concert", "music"],
  sport: ["Sport", "trophy"], examen: ["Examen", "graduation-cap"], travail: ["Travail", "laptop"], maison: ["Maison", "house"], autre: ["Autre", "calendar"],
};
const ICONES_FAVORI = {
  pates: ["Pâtes", "chef-hat"], the: ["Thé, café", "coffee"], lessive: ["Lessive", "washing-machine"], pause: ["Pause", "pause"], four: ["Four", "cloche"],
  sport: ["Sport", "activity"], etude: ["Étude", "book-open"], sieste: ["Sieste", "moon"], autre: ["Autre", "timer"],
};
const MAX = { notes: 10, comptes: 10, favoris: 8 };
const texte = (v, n) => (typeof v === "string" ? v.slice(0, n) : "");
const deuxC = (n) => String(n).padStart(2, "0");
const iso = (d) => `${d.getFullYear()}-${deuxC(d.getMonth() + 1)}-${deuxC(d.getDate())}`;
const dateLisible = (s) => (RE_DATE.test(s || "") ? new Date(`${s}T12:00:00`).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: s.slice(0, 4) === String(new Date().getFullYear()) ? undefined : "numeric" }) : "");
/** 600 -> « 10 min », 5400 -> « 1 h 30 » */
export const dureeCourte = (s) => (s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min${s % 60 ? ` ${deuxC(s % 60)}` : ""}` : `${Math.floor(s / 3600)} h${s % 3600 ? ` ${deuxC(Math.floor((s % 3600) / 60))}` : ""}`);

export function tableau(e = S.etat) {
  const t = e?.tableau && typeof e.tableau === "object" ? e.tableau : {};
  const l = (cle) => (Array.isArray(t[cle]) ? t[cle] : []).filter((x) => x && RE_ID.test(x.id)).slice(0, MAX[cle]);
  return {
    notes: l("notes").map((n) => ({ id: n.id, texte: texte(n.texte, 140), couleur: COULEURS.some(([c]) => c === n.couleur) ? n.couleur : "jaune" })),
    comptes: l("comptes").filter((c) => Number.isSafeInteger(c.jours) && c.jours >= 0).map((c) => ({ id: c.id, nom: texte(c.nom, 40), date: RE_DATE.test(c.date) ? c.date : "", jour: RE_DATE.test(c.jour) ? c.jour : "", jours: c.jours, annuel: c.annuel === true, icone: ICONES_COMPTE[c.icone] ? c.icone : "autre" })),
    favoris: l("favoris").filter((f) => Number.isSafeInteger(f.duree_s) && f.duree_s > 0).map((f) => ({ id: f.id, nom: texte(f.nom, 30), duree_s: f.duree_s, icone: ICONES_FAVORI[f.icone] ? f.icone : "autre" })),
  };
}

// ------------------------------------------------------------------------------------------------ morceaux
const faites = new Set();
const compteHtml = (c) => `<li class="tb-compte${c.jours === 0 ? " jour-j" : ""}" data-cle="tc-${c.id}" title="${esc(dateLisible(c.jour))}">${ic(ICONES_COMPTE[c.icone][1])}<span>${esc(c.nom)}</span><b>${c.jours === 0 ? "Aujourd'hui" : `J-${c.jours}`}</b></li>`;
const noteHtml = (n) => `<li class="tb-note ${n.couleur}" data-cle="tn-${n.id}"><p>${esc(n.texte)}</p>
  <button type="button" class="tb-fait" data-action="tb-note-faite" data-id="${n.id}" aria-label="Fait : ${esc(n.texte)}">${ic("check")}<span>Fait</span></button></li>`;
export const comptesHtml = (e = S.etat, n = 3, avant = "") => { const l = tableau(e).comptes.slice(0, n); return l.length || avant ? `<ul class="tb-comptes">${avant}${l.map(compteHtml).join("")}</ul>` : ""; };
/** Les minuteurs favoris : un appui lance (trois minuteurs en cours au plus, comme partout). */
export function favorisHtml(e = S.etat, plus = "") {      // 1.0.69 : `plus` : boutons « Courses » et « Pomodoro » de l'écran
  const l = tableau(e).favoris, plein = (e?.horloge?.minuteurs?.length || 0) >= 3;
  return l.length || plus ? `<div class="tb-favoris" role="group" aria-label="Minuteurs favoris">${l.map((f) => `<button type="button" class="tb-favori" data-action="tb-lancer" data-id="${f.id}" data-cle="tf-${f.id}"${plein ? " disabled" : ""} aria-label="Lancer ${esc(f.nom)}, ${dureeCourte(f.duree_s)}">${ic(ICONES_FAVORI[f.icone][1])}<span>${esc(f.nom)}</span><b>${dureeCourte(f.duree_s)}</b></button>`).join("")}${plus}</div>
    ${plein && S.affichage ? "" : plein ? `<p class="note-fine">${ic("info")}Trois minuteurs tournent déjà : c'est le maximum.</p>` : ""}` : "";
}

/** Bande de l'accueil. `ecran` : la version compacte de l'écran d'affichage. */
export function bandeTableau(e = S.etat, ecran = false, { fetes = [], boutons = "" } = {}) {      // 1.0.69 : fêtes du jour, boutons (journee.js)
  const t = tableau(e), notes = t.notes.filter((n) => !faites.has(n.id));
  if (ecran) {
    const place = 4 - Math.min(2, Math.ceil((t.comptes.length + fetes.length) / 2));
    if (!notes.length && !t.comptes.length && !t.favoris.length && !fetes.length && !boutons) return "";
    return `<section class="tableau-ecran" data-cle="tableau-ecran" aria-label="Tableau">
      ${notes.length || t.comptes.length || fetes.length ? `<div class="tbe-haut">${comptesHtml(e, fetes.length ? 2 - fetes.length : 3, fetes.join(""))}${notes.length ? `<ul class="tb-notes">${notes.slice(0, place).map(noteHtml).join("")}${notes.length > place ? `<li class="tb-plus">+ ${notes.length - place}</li>` : ""}</ul>` : ""}</div>` : ""}
      ${favorisHtml(e, boutons)}</section>`;
  }
  return `<section class="bande-tableau" data-cle="bande-tableau" aria-label="Tableau">
    <header><h2>Tableau</h2>${btn("tb-ouvrir", "Post-it", { icone: "plus", classe: "discret", d: { o: "notes", n: 1 } })}${btn("tb-ouvrir", "", { icone: "pencil", classe: "rond discret", d: { o: "notes" }, titre: "Modifier le tableau" })}</header>
    ${notes.length ? `<ul class="tb-notes">${notes.map(noteHtml).join("")}</ul>` : ""}
    ${comptesHtml(e, 10)}
    ${!notes.length && !t.comptes.length ? `<p class="tb-vide">Un mot pour la maison, une date à attendre : ils s'affichent ici et sur l'écran de la tour.</p>` : ""}
    ${favorisHtml(e)}
  </section>`;
}

// ------------------------------------------------------------------------------------------------ actions
async function envoyer(corps) {
  const r = await agir("/api/tableau", corps);
  if (S.etat && r) S.etat.tableau = r;
  rendre();
  return r;
}
export const actionsTableau = {
  async "tb-note-faite"({ id }) {
    if (!RE_ID.test(id || "")) return;
    faites.add(id);
    rendre();
    try { await envoyer({ action: "note_faite", id }); } catch (x) { if (x?.code !== "inconnu_id") { faites.delete(id); throw x; } }
  },
  async "tb-lancer"({ id }) {
    const f = tableau().favoris.find((x) => x.id === id);
    if (!f) return;
    const r = await agir("/api/horloge", { action: "minuteur", duree_s: f.duree_s, nom: f.nom });
    if (S.etat && r) S.etat.horloge = r;
    toast(`${f.nom} : ${dureeCourte(f.duree_s)}, c'est parti.`, "ok");
  },
  "tb-ouvrir"({ o, n }) { if (!invites().restreint) ouvrirTableau(o, Boolean(n)); },
};

// ------------------------------------------------------------------------------------------------ dialogue
const ONGLETS = [["notes", "Post-it"], ["comptes", "Comptes à rebours"], ["favoris", "Minuteurs"]];
const iconesHtml = (liste, v) => `<div class="qr-icones tb-icones" role="radiogroup" aria-label="Icône">${Object.entries(liste).map(([id, [nom, i]]) => `<button type="button" class="${v === id ? "actif" : ""}" role="radio" aria-checked="${v === id}" data-action="tb-icone" data-v="${id}">${ic(i)}<span>${nom}</span></button>`).join("")}</div>`;
const pied = (ed) => `<div class="hz-editeur-pied">${ed.id ? btn("tb-supprimer", "Supprimer", { icone: "trash-2", classe: "discret danger-texte" }) : ""}<span class="hz-vide"></span>${btn("tb-annuler", "Annuler", { classe: "discret" })}${btn("tb-enregistrer", ed.id ? "Enregistrer" : "Ajouter", { icone: "check", classe: "plein" })}</div>`;
function editeur(o, ed, dd) {
  if (o === "notes") {
    return `<div class="qr-editeur carte" data-cle="tb-ed">${champ("tbTexte", dd.tbTexte, { placeholder: "Racheter du café…", max: 140, label: "Texte du post-it", entree: "tb-enregistrer" })}
      <div class="tb-couleurs" role="radiogroup" aria-label="Couleur">${COULEURS.map(([c, nom]) => `<button type="button" class="tb-couleur ${c}${ed.couleur === c ? " actif" : ""}" role="radio" aria-checked="${ed.couleur === c}" aria-label="${nom}" data-action="tb-couleur" data-v="${c}">${ed.couleur === c ? ic("check") : ""}</button>`).join("")}</div>${pied(ed)}</div>`;
  }
  if (o === "comptes") {
    return `<div class="qr-editeur carte" data-cle="tb-ed">${champ("tbTexte", dd.tbTexte, { placeholder: "Vacances, anniversaire de Léa…", max: 40, label: "Nom de l'événement" })}
      <div class="qr-rangee"><label class="qr-heure"><span>Date</span><input class="champ" type="date" value="${esc(dd.tbDate)}" data-champ="tbDate" aria-label="Date de l'événement"></label></div>
      ${iconesHtml(ICONES_COMPTE, ed.icone)}
      <div class="hz-notifier"><span><b>Chaque année</b><small>Un anniversaire peut porter sa vraie date.</small></span>${interrupteur("tb-annuel", ed.annuel, {}, "Chaque année")}</div>${pied(ed)}</div>`;
  }
  return `<div class="qr-editeur carte" data-cle="tb-ed">${champ("tbTexte", dd.tbTexte, { placeholder: "Pâtes, Thé, Lessive…", max: 30, label: "Nom du minuteur" })}
    <div class="qr-rangee"><label class="qr-heure"><span>Heures</span><input class="champ" type="number" min="0" max="23" inputmode="numeric" value="${esc(dd.tbH)}" data-champ="tbH" aria-label="Heures"></label>
      <label class="qr-heure"><span>Minutes</span><input class="champ" type="number" min="0" max="59" inputmode="numeric" value="${esc(dd.tbM)}" data-champ="tbM" aria-label="Minutes"></label></div>
    ${iconesHtml(ICONES_FAVORI, ed.icone)}${pied(ed)}</div>`;
}
const VIDES = {
  notes: ["sticky-note", "Aucun post-it.", "« Racheter du café », « Clé chez la voisine » : il reste affiché jusqu'à « Fait »."],
  comptes: ["hourglass", "Aucun compte à rebours.", "Les vacances, un anniversaire, un concert : la tour compte les jours."],
  favoris: ["timer", "Aucun minuteur favori.", "Les durées que tu lances souvent, à un appui."],
};
function ligne(o, x) {
  const [titre, sous, i] = o === "notes" ? [x.texte, "", null] : o === "comptes" ? [x.nom, `${x.jours ? `J-${x.jours}` : "Aujourd'hui"} · ${dateLisible(x.jour)}${x.annuel ? " · chaque année" : ""}`, ICONES_COMPTE[x.icone][1]] : [x.nom, dureeCourte(x.duree_s), ICONES_FAVORI[x.icone][1]];
  return `<li class="qr-ligne" data-cle="tl-${x.id}"><button type="button" class="qr-corps" data-action="tb-modifier" data-id="${x.id}" aria-label="Modifier ${esc(titre)}">
    ${i ? `<span class="rc-ic">${ic(i)}</span>` : `<span class="tb-couleur ${x.couleur}"></span>`}<span class="qr-txt"><b>${esc(titre)}</b>${sous ? `<small>${esc(sous)}</small>` : ""}</span>${ic("chevron-right", "pale")}</button></li>`;
}
export function ouvrirTableau(onglet = "notes", nouveau = false) {
  if (dialogues.some((d) => d.tableau)) return;
  const o0 = VIDES[onglet] ? onglet : "notes";
  const d = ouvrir({
    tableau: true, classe: "large haut dlg-tableau",
    donnees: { o: o0, ed: null, tbTexte: "", tbDate: "", tbH: "0", tbM: "10" },
    rendu(dlg) {
      const dd = dlg.donnees, l = tableau()[dd.o], [i, t, s] = VIDES[dd.o];
      return `${enteteDialogue("Tableau", { icone: "sticky-note", sous: "Sur ton accueil et sur l'écran de la tour." })}
      <div class="dlg-corps qr">
        <div class="segments tb-onglets" role="tablist">${ONGLETS.map(([v, nom]) => `<button type="button" role="tab" aria-selected="${dd.o === v}" class="${dd.o === v ? "actif" : ""}" data-action="tb-onglet" data-v="${v}">${nom}</button>`).join("")}</div>
        ${dd.ed ? editeur(dd.o, dd.ed, dd) : ""}
        ${l.length ? `<ul class="qr-liste">${l.map((x) => ligne(dd.o, x)).join("")}</ul>` : dd.ed ? "" : `<div class="qr-vide"><span class="rc-ic">${ic(i)}</span><p><b>${t}</b><br>${s}</p></div>`}
        ${dd.ed ? "" : l.length >= MAX[dd.o] ? `<p class="note-fine">${ic("info")}${MAX[dd.o]} au plus : retires-en un pour en ajouter un autre.</p>` : `<div class="actions">${btn("tb-nouveau", "Ajouter", { icone: "plus", classe: "plein" })}</div>`}
      </div>`;
    },
    actions: {
      "tb-onglet"({ v }) { if (VIDES[v]) { this.donnees.o = v; this.donnees.ed = null; } },
      "tb-nouveau"() {
        const dd = this.donnees, j = new Date(); j.setDate(j.getDate() + 7);
        dd.ed = { id: null, couleur: "jaune", icone: dd.o === "comptes" ? "vacances" : "autre", annuel: false };
        dd.tbTexte = ""; dd.tbDate = iso(j); dd.tbH = "0"; dd.tbM = "10";
      },
      "tb-modifier"({ id }) {
        const dd = this.donnees, x = tableau()[dd.o].find((y) => y.id === id);
        if (!x) return;
        dd.ed = { id, couleur: x.couleur, icone: x.icone, annuel: x.annuel };
        dd.tbTexte = x.texte ?? x.nom; dd.tbDate = x.date || "";
        dd.tbH = String(Math.floor((x.duree_s || 0) / 3600)); dd.tbM = String(Math.floor(((x.duree_s || 0) % 3600) / 60)); dd.s0 = (x.duree_s || 0) % 60;
      },
      "tb-annuler"() { this.donnees.ed = null; },
      "tb-couleur"({ v }) { if (this.donnees.ed && COULEURS.some(([c]) => c === v)) this.donnees.ed.couleur = v; },
      "tb-icone"({ v }) { if (this.donnees.ed && (this.donnees.o === "comptes" ? ICONES_COMPTE : ICONES_FAVORI)[v]) this.donnees.ed.icone = v; },
      "tb-annuel"() { if (this.donnees.ed) this.donnees.ed.annuel = !this.donnees.ed.annuel; },
      async "tb-enregistrer"() {
        const dd = this.donnees, ed = dd.ed, t = String(dd.tbTexte || "").trim();
        if (!ed) return;
        if (!t) { toast(dd.o === "notes" ? "Écris le post-it." : "Donne un nom.", "erreur"); return; }
        const id = ed.id ? { id: ed.id } : {};
        if (dd.o === "notes") await envoyer({ action: "note", ...id, texte: t, couleur: ed.couleur });
        else if (dd.o === "comptes") {
          if (!RE_DATE.test(dd.tbDate || "")) { toast("Choisis la date.", "erreur"); return; }
          await envoyer({ action: "compte", ...id, nom: t, date: dd.tbDate, icone: ed.icone, annuel: ed.annuel });
        } else {
          const h = Number(dd.tbH || 0), m = Number(dd.tbM || 0), s = h * 3600 + m * 60;
          if (!Number.isInteger(h) || !Number.isInteger(m) || h < 0 || m < 0 || s < 60 || s > 86400) { toast("Une durée d'une minute à 24 heures.", "erreur"); return; }
          await envoyer({ action: "favori", ...id, nom: t, duree_s: s, icone: ed.icone });
        }
        dd.ed = null;
        toast(ed.id ? "Enregistré." : "Ajouté.", "ok");
      },
      async "tb-supprimer"() {
        const dd = this.donnees, ed = dd.ed;
        if (!ed?.id || !(await confirmer({ titre: "Supprimer ?", texte: esc(String(dd.tbTexte)), libelle: "Supprimer", danger: true }))) return;
        await envoyer({ action: { notes: "note_faite", comptes: "compte_supprimer", favoris: "favori_supprimer" }[dd.o], id: ed.id });
        dd.ed = null;
      },
    },
  });
  if (nouveau) d.actions["tb-nouveau"].call(d);
}

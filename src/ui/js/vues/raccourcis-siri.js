// Réglages › Raccourcis Siri (1.0.61) : les jetons des raccourcis de l'iPhone, et leur mode d'emploi.
//
// À ne pas confondre avec ../raccourcis.js (raccourcis CLAVIER de l'interface).
// GET /api/raccourcis : la liste (nom, actions permises, dates, usages), jamais un jeton. Créer demande la preuve forte
// (code PIN, même sur l'écran de la tour) : agir() ouvre le pavé si besoin. Le jeton n'est montré qu'une fois, dans le
// dialogue de création ; il n'est gardé ni dans la page (il disparaît à la fermeture) ni par la tour (empreinte seule).
import { esc, ic, ilYA } from "../outils.js";
import { btn, champ, ouvrir, enteteDialogue, confirmer, toast, rendre, vide } from "../noyau.js";
import { lire, agir } from "../api.js";
import { ouvrirParler } from "./parler.js";

const RE_ID = /^[0-9a-f]{8}$/;
const RE_JETON = /^ydzr_[A-Za-z0-9_-]{43}$/;
const ICONES = { etat: "activity", mode: "clapperboard", minuteur: "timer", musique: "music", reveiller_pc: "laptop", parler: "message-circle", agents: "bot", message: "message-square", ecran: "lightbulb", courses: "shopping-basket", jeux: "gamepad-2", routines: "workflow" };
const COURTS = { etat: "État", mode: "Modes", minuteur: "Minuteur", musique: "Musique", reveiller_pc: "Réveil du PC", parler: "Parler", agents: "Équipe", message: "Message", ecran: "Veilleuse", courses: "Courses", jeux: "Minecraft", routines: "Routines" };
const PHRASE_SIRI = { etat: "Comment va la tour", mode: "Mode cinéma", minuteur: "Minuteur pâtes", minuteur_arreter: "Arrête le minuteur", musique: "Pause musique", reveiller_pc: "Réveille mon PC", message: "Affiche à table", veilleuse: "Veilleuse", courses: "Ajoute du lait", jeu_demarrer: "Démarre Minecraft", parler: "Parler à la tour" };
const dateCourte = (t) => new Date(t * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });

// Copie dans le presse-papiers, y compris en http simple (iPhone compris) : navigator.clipboard n'existe qu'en HTTPS.
export async function copier(texte, message) {
  let ok = false;
  try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(texte); ok = true; } } catch { /* http simple */ }
  if (!ok) {
    const t = document.createElement("textarea");
    t.value = texte; t.setAttribute("readonly", "");
    t.style.cssText = "position:fixed;top:0;left:-9999px;opacity:0";
    document.body.appendChild(t);
    t.select(); t.setSelectionRange(0, texte.length);
    try { ok = document.execCommand("copy"); } catch { /* navigateur ancien */ }
    t.remove();
  }
  toast(ok ? message : "Sélectionne le texte et copie-le à la main.", ok ? "ok" : undefined);
}

function puces(perms, info) {
  return `<span class="rs-puces">${(perms || []).filter((p) => COURTS[p]).map((p) => `<span class="rs-puce" title="${esc(info?.[p] || "")}">${ic(ICONES[p])}${esc(COURTS[p])}</span>`).join("")}</span>`;
}

function ligne(r, info) {
  const usage = r.dernier ? `utilisé ${ilYA(r.dernier)} · ${r.usages} fois` : "jamais utilisé";
  return `<li class="rs-ligne" data-cle="rs-${esc(r.id)}">
    <div class="rs-tete"><span class="rs-ic">${ic("key-round")}</span><div class="rs-noms"><b>${esc(r.nom)}</b><small>Créé le ${esc(dateCourte(r.cree))} · ${esc(usage)}</small></div>
      ${btn("rs-revoquer", "Révoquer", { icone: "trash-2", classe: "discret danger-texte", d: { id: r.id } })}</div>
    ${puces(r.permissions, info)}
    ${(() => { const mois = Math.floor((Date.now() / 1000 - r.cree) / (30.44 * 86400)); return mois >= 6 ? `<p class="note-fine rs-vieux">${ic("history")}Créé il y a ${mois} mois : pense à le renouveler (crée-en un neuf, puis révoque celui-ci).</p>` : ""; })()}
  </li>`;
}

export function panneauRaccourcisSiri(vue) {
  const st = vue.raccourcisSiri;
  if (!st) return `<div class="attente">${ic("loader-circle", "tourne")}</div>`;
  const liste = st.raccourcis || [];
  const info = Object.fromEntries((st.permissions || []).map((p) => [p.id, p.nom]));
  const plein = liste.length >= st.max;
  const https = st.adresses?.https;
  return `
  <div class="carte bloc rs-intro" data-cle="rs-intro">
    <div class="bloc-tete"><h2 class="bloc-titre">${ic("mic")}Siri et l'app Raccourcis</h2>
      ${btn("rs-creer", "Créer un raccourci", { icone: "plus", classe: "plein", off: plein || !st.pin_defini })}</div>
    <p class="texte">« Dis Siri, mode cinéma » : un raccourci de l'iPhone appelle la tour avec son propre <b>jeton</b>, sans le code PIN. Chaque jeton ne peut faire que ce que tu as coché, et tu le révoques quand tu veux.</p>
    ${st.pin_defini ? "" : `<p class="bandeau warn">${ic("lock")}Choisis d'abord un code PIN (Réglages › Code PIN) : il est demandé pour créer un raccourci.</p>`}
    ${plein ? `<p class="bandeau">${ic("info")}${st.max} raccourcis au plus : révoques-en un pour en créer un autre.</p>` : ""}
  </div>

  <div class="carte bloc" data-cle="rs-liste">
    <h2 class="bloc-titre">${ic("key-round")}Tes raccourcis<span class="bloc-compte">${liste.length} sur ${st.max}</span></h2>
    ${liste.length ? `<ul class="rs-liste">${liste.map((r) => ligne(r, info)).join("")}</ul>`
      : vide("mic", "Aucun raccourci", "Crée un raccourci, puis ajoute-le dans l'app Raccourcis de l'iPhone : la tour te dit comment, pas à pas.")}
  </div>

  <div class="carte bloc" data-cle="rs-securite">
    <h2 class="bloc-titre">${ic("shield-check")}Sécurité</h2>
    ${https ? `<p class="bandeau ok">${ic("globe-lock")}<span>Utilise l'adresse HTTPS de l'accès à distance : <b class="mono">${esc(https)}</b>. Le jeton y voyage chiffré, et le raccourci marche aussi hors de la maison (iPhone relié à Tailscale).</span></p>`
      : `<p class="bandeau warn">${ic("triangle-alert")}<span>Sur <b class="mono">${esc(st.adresses?.locale || "http://forge.local")}</b>, le jeton voyage <b>en clair</b> sur le Wi-Fi de la maison. Mieux : active l'accès à distance HTTPS (<a href="#/reglages/acces">Réglages › Accès à distance</a>), puis utilise son adresse.</span></p>`}
    <ul class="rs-regles">
      <li>${ic("check")}<span>Liste fermée : état, modes, minuteur, musique, réveil du PC, « Parler à la tour ». Jamais éteindre, redémarrer, les apps, le stockage, le Wi-Fi, le terminal ni les réglages.</span></li>
      <li>${ic("check")}<span>Le jeton n'ouvre aucune session et ne sert à rien d'autre. La tour n'en garde qu'une empreinte : perdu, il faut en créer un nouveau.</span></li>
      <li>${ic("check")}<span>Un jeton faux tapé plusieurs fois bloque l'appareil qui essaie (pas ton code PIN) et t'envoie une alerte.</span></li>
    </ul>
  </div>

  <div class="carte bloc" data-cle="rs-parler">
    <div class="bloc-tete"><h2 class="bloc-titre">${ic("message-circle")}Parler à la tour</h2>${btn("rs-parler", "Essayer ici", { icone: "message-circle" })}</div>
    <p class="texte">Avec la permission « Parler à la tour », un seul raccourci comprend des phrases : <i>${(st.exemples_phrases || []).slice(0, 4).map((x) => `« ${esc(x)} »`).join(", ")}</i>… Chaque phrase n'agit que si sa case est cochée.</p>
  </div>`;
}

export async function chargerRaccourcisSiri(vue) {
  vue.raccourcisSiri = await lire("/api/raccourcis").catch(() => vue.raccourcisSiri);
}

// --------------------------------------------------------------------------------------- création
function formulaire(dlg, st) {
  const x = dlg.donnees;
  return `${enteteDialogue("Nouveau raccourci", { icone: "key-round", sous: "Un jeton par raccourci, avec ses seules actions" })}
    <div class="dlg-corps">
      <label class="rs-champ"><span class="libelle-champ">Nom</span>${champ("nom", x.nom, { placeholder: "iPhone de Justin", max: 30, label: "Nom du raccourci" })}</label>
      <p class="rs-sous">Ce que ce jeton a le droit de faire</p>
      <ul class="liste-liberer rs-cases">${(st.permissions || []).map((p) => {
        const actif = x.perms.includes(p.id);
        return `<li class="choix-liberer${actif ? " actif" : ""}${p.disponible ? "" : " indispo"}" data-action="rs-case" data-id="${esc(p.id)}" role="checkbox" aria-checked="${actif}" aria-disabled="${!p.disponible}" tabindex="0">
          <span class="case">${actif ? ic("check") : ""}</span><span class="rs-case-ic">${ic(ICONES[p.id] || "check")}</span>
          <span class="choix-textes"><b>${esc(p.nom)}</b><small>${esc(p.disponible ? p.aide : p.raison || p.aide)}</small></span></li>`;
      }).join("")}</ul>
      ${x.erreur ? `<p class="bandeau warn">${ic("triangle-alert")}${esc(x.erreur)}</p>` : ""}
    </div>
    <footer class="dlg-pied">${btn("fermer", "Annuler", { classe: "discret" })}${btn("rs-valider", "Créer le jeton", { icone: "key-round", classe: "plein", off: !x.nom.trim() || !x.perms.length })}</footer>`;
}

function corpsExemple(action, st) {
  const ex = (st.actions || []).find((a) => a.id === action)?.exemple || {};
  return Object.entries(ex);
}

function modeEmploi(dlg, st) {
  const x = dlg.donnees;
  const actions = (st.actions || []).filter((a) => x.perms.includes(a.permission));
  const action = actions.some((a) => a.id === x.action) ? x.action : actions[0]?.id;
  const base = (x.adresse === "https" && st.adresses?.https) ? st.adresses.https : st.adresses?.locale || "http://forge.local";
  const url = `${base}/api/raccourci/${action}`;
  const champs = corpsExemple(action, st);
  const parler = action === "parler";
  const valeur = (v) => (typeof v === "number" ? `${v} (Nombre)` : `${v} (Texte)`);
  const etapesCommunes = `
        <li>Touche <b>Afficher plus</b> : <b>Méthode</b> POST.</li>
        <li><b>En-têtes</b> : ajoute <b>Authorization</b>, valeur <b>Bearer</b>, une espace, puis le jeton. ${btn("rs-copier", "Copier la valeur", { icone: "copy", classe: "discret petit", d: { quoi: "entete" } })}</li>`;
  return `${enteteDialogue(`Raccourci « ${esc(x.cree?.nom || "")} »`, { icone: "circle-check", ton: "ok", sous: "Jeton créé", sansCroix: true })}
    <div class="dlg-corps rs-emploi">
      <div class="rs-jeton" data-cle="rs-jeton">
        <p class="bandeau warn">${ic("eye")}<span><b>Copie-le maintenant :</b> la tour ne le montrera plus jamais (elle n'en garde qu'une empreinte).</span></p>
        <div class="sujet-ntfy"><small>Jeton</small><code class="rs-code" data-cle="rs-code">${esc(x.jeton)}</code>${btn("rs-copier", "", { icone: "copy", classe: "rond discret", titre: "Copier le jeton", d: { quoi: "jeton" } })}</div>
      </div>
      ${st.adresses?.https ? `<div class="rs-adresse"><span class="libelle-champ">Adresse</span><div class="segments">
        <button type="button" class="${x.adresse === "https" ? "actif" : ""}" data-action="rs-adresse" data-v="https">HTTPS (Tailscale)</button>
        <button type="button" class="${x.adresse !== "https" ? "actif" : ""}" data-action="rs-adresse" data-v="locale">Maison (http)</button></div></div>` : ""}
      ${actions.length > 1 ? `<div class="rs-adresse"><span class="libelle-champ">Mode d'emploi pour</span><div class="segments rs-actions">${actions.map((a) => `<button type="button" class="${a.id === action ? "actif" : ""}" data-action="rs-action" data-v="${esc(a.id)}">${esc(a.nom)}</button>`).join("")}</div></div>` : ""}
      <div class="sujet-ntfy rs-url"><small>URL</small><code>${esc(url)}</code>${btn("rs-copier", "", { icone: "copy", classe: "rond discret", titre: "Copier l'URL", d: { quoi: "url", url } })}</div>
      ${x.adresse !== "https" || !st.adresses?.https ? `<p class="note-fine">${ic("triangle-alert")}En http, le jeton passe en clair sur le Wi-Fi de la maison${st.adresses?.https ? "" : " : l'accès à distance HTTPS (Réglages › Accès à distance) est plus sûr"}.</p>` : ""}
      <h3 class="rs-h3">${ic("smartphone")}Dans l'app Raccourcis de l'iPhone</h3>
      <ol class="etapes">
        <li>Touche <b>+</b> (nouveau raccourci) et nomme-le <b>« ${esc(PHRASE_SIRI[action] || "Tour")} »</b> : c'est la phrase à dire à Siri.</li>
        ${parler ? `<li>Ajoute l'action <b>Dicter du texte</b> (langue : Français).</li>` : ""}
        <li>Ajoute <b>Obtenir le contenu de l'URL</b> et colle l'URL ci-dessus.</li>
        ${etapesCommunes}
        <li><b>Corps de la requête</b> : JSON. ${parler ? `Ajoute le champ <b>texte</b> (Texte) et mets-y la variable <b>Texte dicté</b>.`
          : champs.length ? `Ajoute ${champs.map(([k, v]) => `<b>${esc(k)}</b> = ${esc(valeur(v))}`).join(", ")}.` : "Laisse-le vide."}</li>
        <li>Ajoute <b>Obtenir la valeur du dictionnaire</b> : clé <b>texte</b>.</li>
        <li>Ajoute <b>Énoncer le texte</b> (avec la valeur du dictionnaire) : Siri lira la réponse de la tour.</li>
        <li>Dis <b>« Dis Siri, ${esc((PHRASE_SIRI[action] || "Tour").toLowerCase())} »</b>${parler ? ", puis ta phrase : « mode cinéma pendant 3 heures »." : "."}</li>
      </ol>
      ${!parler && champs.length ? `<p class="note-fine">${ic("info")}Exemple de corps : <code class="mono">${esc(JSON.stringify(Object.fromEntries(champs)))}</code>${action === "mode" ? " — modes : normal, nuit, absent, cinema (durée : 1h, 3h ou 7h, jusqu'à 7 h), travail (durée obligatoire : 1h, 2h ou 4h) ; jamais vacances (seulement depuis l'interface)." : action === "musique" ? " — commandes : lecture, pause, suivant." : ""}</p>` : ""}
      <p class="note-fine">${ic("shield-check")}Ne mets jamais le jeton dans l'URL : la tour refuse. Il va seulement dans l'en-tête Authorization.</p>
    </div>
    <footer class="dlg-pied">${btn("rs-fini", "J'ai copié le jeton", { icone: "check", classe: "plein" })}</footer>`;
}

function ouvrirCreation(vue) {
  const st = vue.raccourcisSiri;
  if (!st) return;
  const defaut = (st.permissions || []).filter((p) => p.defaut && p.disponible).map((p) => p.id);
  const d = ouvrir({
    classe: "dlg-raccourci",
    donnees: { nom: "", perms: defaut, erreur: "", jeton: null, cree: null, action: null, adresse: st.adresses?.https ? "https" : "locale" },
    surFermer: () => { d.donnees.jeton = null; },          // le jeton ne survit pas au dialogue
    rendu: (dlg) => (dlg.donnees.jeton ? modeEmploi(dlg, vue.raccourcisSiri || st) : formulaire(dlg, st)),
    actions: {
      "rs-case"({ id }) {
        const p = (st.permissions || []).find((x) => x.id === id);
        if (!p || !p.disponible) return;
        const l = this.donnees.perms;
        this.donnees.perms = l.includes(id) ? l.filter((x) => x !== id) : [...l, id];
        if (id === "agents" && this.donnees.perms.includes("agents") && !this.donnees.perms.includes("parler")) this.donnees.perms.push("parler");
        if (id === "parler" && !this.donnees.perms.includes("parler")) this.donnees.perms = this.donnees.perms.filter((x) => x !== "agents");
      },
      async "rs-valider"() {
        const nom = (this.donnees.nom || "").trim();
        if (!nom || !this.donnees.perms.length) return;
        try {
          const r = await agir("/api/raccourcis", { action: "creer", nom, permissions: this.donnees.perms });
          if (!RE_JETON.test(String(r?.jeton || ""))) throw new Error("jeton");
          Object.assign(this.donnees, { jeton: r.jeton, cree: r.raccourci, perms: r.raccourci.permissions, erreur: "" });
          this.fermable = false;                          // on ne perd pas le jeton d'un appui à côté
          setTimeout(() => document.querySelector(".dlg-raccourci .dlg-corps")?.scrollTo(0, 0), 60);   // le jeton d'abord
          chargerRaccourcisSiri(vue).then(rendre);
        } catch (e) {
          if (e.code !== "annule") this.donnees.erreur = e.message || "La tour a refusé.";
        }
      },
      "rs-copier"({ quoi, url }) {
        const j = this.donnees.jeton;
        if (!j) return undefined;
        if (quoi === "jeton") return copier(j, "Jeton copié.");
        if (quoi === "entete") return copier(`Bearer ${j}`, "Valeur de l'en-tête copiée.");
        if (quoi === "url" && /^https?:\/\/[^\s"'<>]+\/api\/raccourci\/[a-z_]+$/.test(url || "")) return copier(url, "URL copiée.");
        return undefined;
      },
      "rs-adresse"({ v }) { if (v === "https" || v === "locale") this.donnees.adresse = v; },
      "rs-action"({ v }) { this.donnees.action = v; },
      async "rs-fini"() {
        if (!(await confirmer({ titre: "Fermer ?", texte: "Le jeton ne sera plus jamais affiché. Tu l'as bien copié dans l'app Raccourcis ?", libelle: "Oui, fermer", icone: "key-round" }))) return;
        this.donnees.jeton = null;
        this.fermer();
      },
    },
  });
  return d;
}

export const actionsRaccourcisSiri = {
  async "rs-creer"() {
    if (!this.raccourcisSiri) await chargerRaccourcisSiri(this);
    ouvrirCreation(this);
  },
  "rs-parler"() { ouvrirParler(); },
  async "rs-revoquer"({ id }) {
    if (!RE_ID.test(id || "")) return;
    const r = (this.raccourcisSiri?.raccourcis || []).find((x) => x.id === id);
    if (!(await confirmer({ titre: `Révoquer « ${r?.nom || "ce raccourci"} » ?`, texte: "Son jeton cesse de marcher tout de suite. Le raccourci de l'iPhone répondra « jeton refusé » : supprime-le aussi là-bas.", libelle: "Révoquer", danger: true, icone: "trash-2" }))) return;
    await agir("/api/raccourcis", { action: "revoquer", id });
    await chargerRaccourcisSiri(this);
    toast("Raccourci révoqué.", "ok");
  },
};

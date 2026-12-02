// Vue « Agents » : l'équipe de mini-Claude, les tâches, et l'éditeur de personnalisation des Bureaux
// (aperçu en direct). Le cerveau (Ollama local / API en ligne) et le Canal Claude se règlent dans Réglages.
import { esc, ic, octets } from "../outils.js";
import { S, NOM, btn, champ, interrupteur, pastille, vide, jauge, ouvrir, enteteDialogue, confirmer, toast, rendre } from "../noyau.js";
import { entete } from "../cadre.js";
import { lire, agir, session } from "../api.js";
import { apercuPerso, personnageDe, PERSONNAGES, PATRON, styleDecor } from "../bureaux.js";

const ETAT = { en_attente: ["En attente", ""], travaille: ["Travaille", "cours"], besoin_aide: ["Besoin d'aide", "warn"], erreur: ["Erreur", "crit"], termine: ["Terminé", "ok"] };
const COULEURS = ["#E5484D", "#E8A33D", "#7FBF8E", "#5AA9E6", "#B57BE0", "#4FC3C7", "#EC6FA0", "#8FBF3F"];

function barre(prog, couleur) {
  return `<span class="ag-barre"><i style="width:${Math.max(0, Math.min(100, prog || 0))}%;background:${esc(couleur || "#5AA9E6")}"></i></span>`;
}

// Portrait d'un personnage (planche img/bureaux/portraits.png : 6 colonnes × 4 rangées).
const portrait = (n) => `--pc:${n % 6};--pl:${Math.floor(n / 6)}`;

// 1.0.47 : des questions toutes prêtes. Un petit modèle local répond bien mieux à une question précise ; un appui
// envoie la question telle quelle. Elles correspondent chacune à une capacité que l'agent sait consulter.
const IDEES = [
  ["Tout va bien ?", "Est-ce que tout va bien sur la tour ?"],
  ["Des mises à jour ?", "Est-ce qu'il y a des mises à jour à installer ?"],
  ["Quelles apps ?", "Quelles applications sont installées, et sont-elles toutes en marche ?"],
  ["Des alertes ?", "Y a-t-il des alertes ou des notifications récentes à regarder ?"],
];

function carteAgent(a, rang) {
  const run = a.run || {};
  const [nom, ton] = ETAT[run.etat] || ETAT.en_attente;
  const occupe = run.etat === "travaille";
  return `<article class="carte ag-carte" data-cle="ag-${esc(a.id)}">
    <header class="ag-tete">
      <span class="ag-avatar" style="${portrait(personnageDe(a.perso, rang))};--c:${esc(a.couleur || "#5AA9E6")}" role="img" aria-label="${esc(PERSONNAGES[personnageDe(a.perso, rang)].nom)}"></span>
      <div class="ag-titres"><h2>${esc(a.nom)}</h2><p class="pastille ${ton}">${occupe ? ic("loader-circle", "tourne") : "<i></i>"}${nom}${run.progression ? ` · ${run.progression}%` : ""}</p></div>
      ${btn("ag-perso", "", { icone: "palette", classe: "rond discret", d: { id: a.id }, titre: "Personnaliser" })}
    </header>
    ${occupe ? barre(run.progression, a.couleur) : ""}
    ${run.tache ? `<p class="ag-tache">${ic("clipboard-list")}${esc(run.tache)}</p>` : ""}
    ${run.etapes?.length ? `<ul class="ag-etapes">${run.etapes.slice(-5).map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
    ${run.resultat ? `<div class="ag-resultat ${ton}">${ic(run.etat === "termine" ? "circle-check" : run.etat === "erreur" ? "circle-x" : "circle-help")}<p>${esc(run.resultat)}</p></div>` : ""}
    <div class="ligne-champ ag-tache-champ">
      ${champ("tache_" + a.id, "", { placeholder: "Donner une tâche à " + a.nom + "…", max: 600, entree: "ag-donner", label: "Tâche" })}
      ${btn("ag-donner", "", { icone: "send", classe: "rond", d: { id: a.id }, off: occupe, titre: "Lancer" })}
    </div>
    ${occupe ? "" : `<div class="puces ag-idees" role="group" aria-label="Questions toutes prêtes">${IDEES.map(([court], i) => `<button type="button" class="puce mini" data-action="ag-idee" data-id="${esc(a.id)}" data-i="${i}">${esc(court)}</button>`).join("")}</div>`}
    <footer class="ag-pied">
      ${run.etat && run.etat !== "en_attente" ? btn("ag-annuler", "Réinitialiser", { icone: "rotate-ccw", classe: "discret petit", d: { id: a.id } }) : ""}
      ${btn("ag-supprimer", "Retirer", { icone: "trash-2", classe: "discret petit danger-texte", d: { id: a.id } })}
    </footer>
  </article>`;
}

// --- le modèle local : présent ? sinon, le télécharger avec la progression (1.0.47) ---
// Partagé avec Réglages > Agents. L'état du téléchargement vient de /api/etat (flux d'événements) : il vit dans le
// démon, en mémoire. Après un redémarrage du service il repart à « inactif » et le bouton revient (Ollama reprend en
// général où il en était). Tout texte venu du démon passe par esc.
const TAILLES = { "llama3.2:3b": "environ 2 Go", "llama3.2:1b": "environ 1,3 Go", "llama3.2": "environ 2 Go" };
const REPRISE = "Ollama reprend en général où il en était.";

// Le cerveau tel qu'on le montre : les réglages (de /api/agents) complétés par l'état en direct (/api/etat).
export function cerveauDirect(c) {
  const vif = S.etat?.agents?.cerveau || {};
  const out = { ...(c || {}) };
  for (const k of ["ollama_installe", "ollama_hub", "modele_bibliotheque", "modele_present", "telechargement"]) if (k in vif) out[k] = vif[k];
  return out;
}

// Taille du modèle : celle qu'Ollama a annoncée si on la connaît, sinon une estimation pour les modèles courants.
function tailleModele(c, t) {
  if (t.modele === c.modele && Number(t.total) > 0) return `${octets(Number(t.total))} annoncés par Ollama`;
  return Object.hasOwn(TAILLES, c.modele || "") ? TAILLES[c.modele] : "plusieurs Go selon le modèle";
}

export function blocModele(c) {
  if (!c) return "";
  const t = c.telechargement || {};
  // Un téléchargement en cours reste TOUJOURS visible (avec « Annuler »), même si le cerveau vient de changer.
  if (t.etat === "en_cours") {
    const pct = Math.max(0, Math.min(100, Math.round(Number(t.pct) || 0)));
    const total = Number(t.total) || 0;
    const detail = total > 0 ? `${octets(Math.min(Math.max(0, Number(t.octets) || 0), total))} sur ${octets(total)}` : "Préparation…";
    const essais = Number(t.essais) || 0;
    return `<div class="mo-bloc" data-cle="mo-bloc">
      <div class="mo-tete"><span>${ic("download")}<span>Téléchargement de <b>${esc(t.modele || c.modele)}</b></span></span><b class="mo-pct">${pct} %</b></div>
      <div class="mo-jauge" role="progressbar" aria-label="Téléchargement du modèle" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}">${jauge(pct, "accent")}</div>
      <p class="mo-detail">${detail}${t.message && !t.reprise ? ` · ${esc(t.message)}` : ""}</p>
      ${t.reprise ? `<p class="mo-reprise">${ic("wifi-off")}<span>${esc(t.message || "Connexion coupée, nouvel essai…")}${essais > 1 ? ` (${essais} essais de suite sans progrès, ${Number(t.essais_max) || 30} au plus)` : ""}</span></p>` : ""}
      ${t.modele && t.modele !== c.modele ? `<p class="note-fine">${ic("info")}Les réglages du cerveau ont changé : ce téléchargement continue tant que tu ne l'annules pas.</p>` : ""}
      <div class="actions">${btn("mo-annuler", "Annuler", { icone: "x", classe: "discret" })}</div>
    </div>`;
  }
  if (c.mode !== "local" || !c.ollama_installe) return "";
  const nom = esc(c.modele || "llama3.2:3b");
  if (c.ollama_hub === false) {
    return `<p class="note-fine mo-note" data-cle="mo-bloc">${ic("info")}Ollama est installée sur un autre nœud : le téléchargement depuis ce bouton n'est possible que sur la tour principale. Utilise le terminal du nœud qui porte Ollama.</p>`;
  }
  if (c.modele_present === true) {
    return `<p class="bandeau ok mo-pret" data-cle="mo-bloc">${ic("circle-check")}Modèle prêt : <b>${nom}</b>.</p>`;
  }
  if (c.modele_bibliotheque === false) {
    return `<p class="note-fine mo-note" data-cle="mo-bloc">${ic("info")}Le modèle <b>${nom}</b> ne vient pas de la bibliothèque d'Ollama : ce bouton ne télécharge que depuis elle. Pour celui-ci, utilise la commande du terminal (dans Réglages > Agents).</p>`;
  }
  if (t.etat === "erreur") {
    return `<div class="mo-bloc" data-cle="mo-bloc">
      <p class="bandeau crit">${ic("circle-x")}${esc(t.message || "Le téléchargement a échoué.")}</p>
      <div class="actions">${btn("mo-telecharger", "Réessayer", { icone: "rotate-ccw", classe: "plein" })}</div>
      <p class="note-fine">${ic("info")}${REPRISE}</p>
    </div>`;
  }
  const taille = tailleModele(c, t);
  const phrase = c.modele_present === false
    ? `Le modèle <b>${nom}</b> n'est pas encore téléchargé (${esc(taille)}).`
    : `Impossible de savoir pour l'instant si le modèle <b>${nom}</b> est téléchargé (Ollama ne répond pas encore).`;
  const annule = t.etat === "annule" ? ` ${esc(t.message || "Téléchargement annulé.")} ${REPRISE}` : "";
  return `<div class="mo-bloc" data-cle="mo-bloc">
    <p class="texte">${ic("hard-drive-download")}<span>${phrase}${annule}</span></p>
    <div class="actions">${btn("mo-telecharger", t.etat === "annule" ? "Reprendre le téléchargement" : "Télécharger le modèle", { icone: "download", classe: c.modele_present === false ? "plein" : "" })}</div>
  </div>`;
}

export const actionsModele = {
  async "mo-telecharger"() { await agirModele("telecharger"); },
  async "mo-annuler"() { await agirModele("annuler"); },
};
async function agirModele(action) {
  const r = await agir("/api/agents/modele", { action });
  const c = S.etat?.agents?.cerveau;
  if (c && r.telechargement) {             // sans attendre le prochain instantané
    c.telechargement = r.telechargement;
    if ("modele_present" in r) c.modele_present = r.modele_present;
  }
  rendre();
}

function banniereCerveau(d) {
  const c = cerveauDirect(d.cerveau);
  if (c.mode === "online" && c.online_actif) {
    return `<div class="carte bloc ag-cerveau en-ligne"><h2 class="bloc-titre">${ic("cloud")}Cerveau : API en ligne</h2>
      <p class="texte">Les agents réfléchissent via une API externe (modèle ${esc(c.modele || "?")}). Les données de tes questions sortent vers ce fournisseur.</p>
      ${blocModele(c)}
      <a class="btn discret" href="#/reglages/agents">${ic("settings")}<span>Changer dans Réglages</span></a></div>`;
  }
  const ok = c.ollama_installe;
  return `<div class="carte bloc ag-cerveau ${ok ? "" : "attention"}"><h2 class="bloc-titre">${ic("brain")}Cerveau : Ollama (local)</h2>
    <p class="texte">${ok ? `Modèle local <b>${esc(c.modele || "llama3.2:3b")}</b>. Tout reste sur ta tour, rien ne part chez un fournisseur.`
      : "Pour faire réfléchir les agents en local, installe l'app <b>Ollama</b> depuis le catalogue, puis télécharge un petit modèle (par ex. llama3.2:3b). Sinon, active une API en ligne dans Réglages."}</p>
    ${blocModele(c)}
    <div class="actions">${ok ? "" : `<a class="btn plein" href="#/apps/ollama">${ic("download")}<span>Installer Ollama</span></a>`}
      <a class="btn discret" href="#/reglages/agents">${ic("settings")}<span>Réglages du cerveau</span></a></div></div>`;
}

// --- éditeur de personnalisation (aperçu en direct) ---
function nuancier(action, cle, valeurs, actuel, id) {
  return `<div class="nuancier">${valeurs.map((v) => `<button type="button" class="nuance${v.toLowerCase() === String(actuel || "").toLowerCase() ? " actif" : ""}" style="--c:${v}" data-action="${action}" data-cle="${cle}" data-v="${v}" data-id="${id}" aria-label="${v}"></button>`).join("")}</div>`;
}

let apercu = null;
function ouvrirPerso(agent) {
  const brouillon = JSON.parse(JSON.stringify(agent));
  const equipe = vue.agents?.equipe || S.etat.agents?.equipe || [];
  const rang = Math.max(0, equipe.findIndex((x) => x.id === agent.id));
  // Le choix du personnage n'apparaît que si le démon sait l'enregistrer : il renvoie alors « perso.sprite » pour
  // chaque agent. Sinon (démon plus ancien que l'interface), chacun garde le personnage de son bureau.
  const choixPossible = equipe.some((x) => Number.isInteger(x.perso?.sprite));
  const d = ouvrir({
    classe: "large ag-editeur",
    donnees: { nomPerso: agent.nom, perso: brouillon.perso || {}, sprite: personnageDe(brouillon.perso, rang), phrasesTexte: (agent.phrases || []).join("\n"), personnalite: agent.personnalite || "", couleur: agent.couleur },
    surFermer: () => { if (apercu) { apercu.arreter(); apercu = null; } },
    rendu: () => {
      const choisi = d.donnees.sprite;
      return `${enteteDialogue("Personnaliser " + esc(agent.nom), { icone: "palette" })}
      <div class="dlg-corps ag-editeur-corps">
        <div class="ag-apercu"><div class="ag-apercu-canvas" data-cle="ag-apercu" data-fige role="img" aria-label="Aperçu du personnage"></div><span>${esc(PERSONNAGES[choisi].nom)}</span></div>
        <div class="ag-reglages-perso">
          <label class="ligne-champ"><span class="libelle-champ">Nom</span>${champ("nomPerso", d.donnees.nomPerso, { max: 24, label: "Nom" })}</label>
          ${choixPossible ? `<div class="reglage-groupe"><span class="libelle-champ">Personnage</span>
            <div class="ag-persos" role="radiogroup" aria-label="Personnage">${PERSONNAGES.filter((x) => x.id !== PATRON.sprite).map((x) => `<button type="button" class="ag-perso-choix${x.id === choisi ? " actif" : ""}" style="${portrait(x.id)}" data-action="ag-sprite" data-v="${x.id}" role="radio" aria-checked="${x.id === choisi}" aria-label="${esc(x.nom)}" title="${esc(x.nom)}"></button>`).join("")}</div></div>` : ""}
          <div class="reglage-groupe"><span class="libelle-champ">Couleur de l'agent</span>${nuancier("ag-couleur", "couleur", COULEURS, d.donnees.couleur, agent.id)}</div>
          <label class="reglage-groupe"><span class="libelle-champ">Personnalité (quelques mots)</span>${champ("personnalite", d.donnees.personnalite, { max: 280, placeholder: "ex. curieux, taquin, va droit au but" })}</label>
          <label class="reglage-groupe"><span class="libelle-champ">Phrases fétiches (une par ligne)</span>
            <textarea class="champ zone" data-champ="phrasesTexte" rows="3" maxlength="400" placeholder="Au boulot !">${esc(d.donnees.phrasesTexte)}</textarea></label>
        </div>
      </div>
      <footer class="dlg-pied">${btn("fermer", "Annuler", { classe: "discret" })}${btn("ag-enregistrer", "Enregistrer", { classe: "plein", icone: "check" })}</footer>`;
    },
    actions: {
      "ag-sprite"({ v }) { const n = Number(v); if (PERSONNAGES[n] && n !== PATRON.sprite) { d.donnees.sprite = n; majApercu(d); } },      // le personnage au chapeau est celui du patron
      "ag-couleur"({ v }) { d.donnees.couleur = v; },
      async "ag-enregistrer"() {
        const phrases = d.donnees.phrasesTexte.split("\n").map((x) => x.trim()).filter(Boolean).slice(0, 8);
        await agir("/api/agents", { action: "configurer", id: agent.id, nom: d.donnees.nomPerso, couleur: d.donnees.couleur, perso: choixPossible ? { ...d.donnees.perso, sprite: d.donnees.sprite } : d.donnees.perso, personnalite: d.donnees.personnalite, phrases });
        toast("Agent personnalisé.", "ok");
        d.fermer();
        vue.charger();
      },
    },
  });
  setTimeout(() => majApercu(d, true), 30);
}
function majApercu(d, demarrer) {
  const canvas = document.querySelector(".ag-apercu-canvas");
  if (!canvas) return;
  if (!apercu || demarrer) { if (apercu) apercu.arreter(); apercu = apercuPerso(canvas); apercu.demarrer(); }
  apercu.maj({ sprite: d.donnees.sprite });
}

// --- la scène des Bureaux, en direct, en haut de la page (1.0.40) ---
// Même scène que sur l'écran de la tour : l'hôte « bureaux-canvas » est pris en charge par le cycle de vie unique de
// vues/accueil.js (créée quand l'hôte apparaît, arrêtée quand il disparaît ou que la page est cachée). Ici, pas de
// panneau « Équipe » ni de boîte de dialogue : les cartes sont juste en dessous. Le bouton l'agrandit à tout l'écran.
function sceneBureaux() {
  const place = styleDecor();
  return `<section class="bureaux ag-scene${vue.plein ? " plein" : ""}" data-cle="ag-scene"${place ? ` style="${esc(place)}"` : ""}>
    <div class="bureaux-canvas" data-cle="bureaux-canvas" data-fige role="img" aria-label="Les bureaux de Claude : les agents à leur poste"></div>
    ${btn("ag-plein", "", { icone: vue.plein ? "reduire" : "agrandir", classe: "rond ag-scene-bouton", titre: vue.plein ? "Réduire les bureaux" : "Agrandir les bureaux" })}
  </section>`;
}

// --- réglages des bureaux (thème, dialogue, panneau) ---
function reglagesBureaux(d) {
  const b = d?.bureaux || S.etat?.agents?.bureaux || {};
  return `<div class="carte bloc ag-bureaux-reg"><h2 class="bloc-titre">${ic("sliders-horizontal")}Les bureaux à l'écran</h2>
    <div class="reglage-groupe"><span class="libelle-champ">Ambiance</span>
      <div class="segments">${[["auto", "Auto (jour/nuit)"], ["jour", "Jour"], ["nuit", "Nuit"]].map(([v, n]) => `<button type="button" class="${(b.theme || "auto") === v ? "actif" : ""}" data-action="bu-theme" data-v="${v}">${esc(n)}</button>`).join("")}</div></div>
    <div class="reglage-ligne-sw"><span>${ic("panel-right")}Panneau « Équipe d'agents »</span>${interrupteur("bu-panneau", b.panneau !== false, {}, "Panneau")}</div>
    <div class="reglage-ligne-sw"><span>${ic("message-square")}Boîte de dialogue</span>${interrupteur("bu-boite", b.boite !== false, {}, "Boîte de dialogue")}</div>
    <div class="reglage-groupe"><span class="libelle-champ">Vitesse du texte : ${b.dialogue_vitesse || 45} car/s</span>
      <input type="range" min="10" max="100" step="5" value="${b.dialogue_vitesse || 45}" data-fin="bu-vitesse" aria-label="Vitesse du texte"></div>
    <div class="reglage-groupe"><span class="libelle-champ">Taille du texte : ${b.dialogue_taille || 20} px</span>
      <input type="range" min="14" max="36" step="2" value="${b.dialogue_taille || 20}" data-fin="bu-taille" aria-label="Taille du texte"></div>
    <p class="note-fine">${ic("info")}Les Bureaux de Claude s'affichent en haut de cette page et sur l'écran de la tour (page qui tourne avec les autres).</p>
  </div>`;
}

const vue = {
  donnees: {},
  agents: null,
  plein: false,                      // la scène des bureaux agrandie à tout l'écran
  async charger() {
    this.agents = await lire("/api/agents").catch(() => this.agents);
    rendre();
  },
  rendu() {
    const d = this.agents;
    const ag = S.etat.agents || { equipe: [] };
    const equipe = d?.equipe || ag.equipe || [];
    const distants = (d?.distants || ag.distants || []);
    return `${entete("Agents", { sous: "Une petite équipe de mini-Claude à qui confier une tâche.", droite: `<a class="btn discret etroit-cache" href="#/reglages/agents">${ic("settings")}<span>Réglages</span></a>` })}
    <div class="agents-vue">
      ${sceneBureaux()}
      ${banniereCerveau(d || ag)}
      <div class="ag-grille">${equipe.map((a, i) => carteAgent(a, i)).join("")}
        ${equipe.length < 6 ? `<button type="button" class="carte ag-ajouter" data-action="ag-ajouter">${ic("plus")}<span>Ajouter un agent</span></button>` : ""}</div>
      ${distants.length ? `<div class="carte bloc ag-distants"><h2 class="bloc-titre">${ic("sparkles")}Depuis l'appli Claude</h2>
        <ul class="ag-distants-liste">${distants.map((x) => `<li><span class="bag-pastille" style="--c:${esc(x.couleur || "#B57BE0")}"></span><b>${esc(x.nom)}</b><small>${esc(x.etape || x.tache || "")}</small>${x.termine ? pastille("ok", "terminé", "circle-check") : pastille("cours", `${x.progression || 0}%`)}</li>`).join("")}</ul>
        <p class="note-fine">${ic("shield-check")}Ces agents sont animés à titre indicatif (événements signés) : rien n'est exécuté sur la tour.</p></div>` : ""}
      ${reglagesBureaux(d)}
    </div>`;
  },
  actions: {
    ...actionsModele,
    async "ag-donner"({ id }) {
      const tache = (this.donnees["tache_" + id] || "").trim();
      if (!tache) { toast("Écris une tâche pour l'agent.", "erreur"); return; }
      this.donnees["tache_" + id] = "";
      try { await agir("/api/agents", { action: "tache", id, tache }); }
      catch (e) { toast(e.message, "erreur"); }
      await this.charger();
    },
    async "ag-idee"({ id, i }) {
      const idee = IDEES[Number(i)];
      if (!idee) return;
      try { await agir("/api/agents", { action: "tache", id, tache: idee[1] }); }
      catch (e) { toast(e.message, "erreur"); }
      await this.charger();
    },
    async "ag-annuler"({ id }) { await agir("/api/agents", { action: "annuler", id }); await this.charger(); },
    async "ag-ajouter"() {
      const r = await agir("/api/agents", { action: "creer", nom: "Agent" });
      await this.charger();
      if (r.agent) ouvrirPerso(r.agent);
    },
    async "ag-supprimer"({ id }) {
      const a = (this.agents?.equipe || []).find((x) => x.id === id);
      if (!(await confirmer({ titre: `Retirer ${a?.nom || "cet agent"} ?`, texte: "Il disparaît de l'équipe et des bureaux.", libelle: "Retirer", danger: true, icone: "trash-2" }))) return;
      await agir("/api/agents", { action: "supprimer", id });
      await this.charger();
    },
    "ag-plein"() { this.plein = !this.plein; rendre(); },
    "ag-perso"({ id }) { const a = (this.agents?.equipe || []).find((x) => x.id === id) || (S.etat.agents?.equipe || []).find((x) => x.id === id); if (a) ouvrirPerso(a); },
    async "bu-theme"({ v }) { await this.bureaux({ theme: v }); },
    async "bu-panneau"() { await this.bureaux({ panneau: !(this.bur()?.panneau !== false) }); },
    async "bu-boite"() { await this.bureaux({ boite: !(this.bur()?.boite !== false) }); },
    async "bu-vitesse"({ valeur }) { await this.bureaux({ dialogue_vitesse: Number(valeur) }); },
    async "bu-taille"({ valeur }) { await this.bureaux({ dialogue_taille: Number(valeur) }); },
  },
  bur() { return this.agents?.bureaux || S.etat.agents?.bureaux || {}; },
  async bureaux(champs) {
    const r = await agir("/api/agents", { action: "bureaux", ...champs });
    if (this.agents) this.agents.bureaux = r.bureaux;
    if (S.etat.agents) S.etat.agents.bureaux = r.bureaux;
    rendre();
  },
};

// La scène agrandie ne survit ni à un changement de page ni à la touche Échap.
if (typeof window !== "undefined") {
  window.addEventListener("hashchange", () => { vue.plein = false; });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && vue.plein) { vue.plein = false; rendre(); } });
}

export default vue;

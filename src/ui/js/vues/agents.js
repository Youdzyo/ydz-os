// Vue « Agents » : l'équipe de mini-Claude, les tâches, et l'éditeur de personnalisation des Bureaux
// (aperçu en direct). Le cerveau (Ollama local / API en ligne) et le Canal Claude se règlent dans Réglages.
import { esc, ic } from "../outils.js";
import { S, NOM, btn, champ, interrupteur, pastille, vide, ouvrir, enteteDialogue, confirmer, toast, rendre } from "../noyau.js";
import { entete } from "../cadre.js";
import { lire, agir, session } from "../api.js";
import { apercuPerso, personnageDe, PERSONNAGES, PATRON, styleDecor } from "../bureaux.js";
import { sons } from "../bureaux-sons.js";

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
  // 1.0.48 : un agent enrôlé dans la mission d'équipe en cours n'accepte ni tâche ni question (le démon refuse aussi)
  const enMission = run.mission != null && occupe;
  const deMission = run.mission != null;
  return `<article class="carte ag-carte${enMission ? " en-mission" : ""}" data-cle="ag-${esc(a.id)}">
    <header class="ag-tete">
      <span class="ag-avatar" style="${portrait(personnageDe(a.perso, rang))};--c:${esc(a.couleur || "#5AA9E6")}" role="img" aria-label="${esc(PERSONNAGES[personnageDe(a.perso, rang)].nom)}"></span>
      <div class="ag-titres"><h2>${esc(a.nom)}</h2><p class="pastille ${ton}">${occupe ? ic("loader-circle", "tourne") : "<i></i>"}${enMission ? "En mission d'équipe" : nom}${run.progression ? ` · ${Number(run.progression) || 0}%` : ""}</p></div>
      ${btn("ag-perso", "", { icone: "palette", classe: "rond discret", d: { id: a.id }, titre: "Personnaliser" })}
    </header>
    ${occupe ? barre(run.progression, a.couleur) : ""}
    ${run.tache ? `<p class="ag-tache">${ic(deMission ? "users" : "clipboard-list")}<span>${deMission ? "<b>Mission d'équipe :</b> " : ""}${esc(run.tache)}</span></p>` : ""}
    ${run.etapes?.length ? `<ul class="ag-etapes">${run.etapes.slice(-5).map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
    ${run.resultat ? `<div class="ag-resultat ${ton}">${ic(run.etat === "termine" ? "circle-check" : run.etat === "erreur" ? "circle-x" : "circle-help")}<p>${esc(run.resultat)}</p></div>` : ""}
    ${enMission ? `<p class="note-fine ag-en-mission">${ic("users")}Il travaille avec l'équipe : suis la mission en haut de la page.</p>` : `<div class="ligne-champ ag-tache-champ">
      ${champ("tache_" + a.id, "", { placeholder: "Donner une tâche à " + a.nom + "…", max: 600, entree: "ag-donner", label: "Tâche" })}
      ${btn("ag-donner", "", { icone: "send", classe: "rond", d: { id: a.id }, off: occupe, titre: "Lancer" })}
    </div>`}
    ${occupe ? "" : `<div class="puces ag-idees" role="group" aria-label="Questions toutes prêtes">${IDEES.map(([court], i) => `<button type="button" class="puce mini" data-action="ag-idee" data-id="${esc(a.id)}" data-i="${i}">${esc(court)}</button>`).join("")}</div>`}
    ${enMission ? "" : `<footer class="ag-pied">
      ${run.etat && run.etat !== "en_attente" ? btn("ag-annuler", "Réinitialiser", { icone: "rotate-ccw", classe: "discret petit", d: { id: a.id } }) : ""}
      ${btn("ag-supprimer", "Retirer", { icone: "trash-2", classe: "discret petit danger-texte", d: { id: a.id } })}
    </footer>`}
  </article>`;
}

// --- mission d'équipe (1.0.48) : une demande pour toute l'équipe, « déposée » comme un post-it multicolore ---
// Contrat de données : S.etat.agents.mission et GET /api/agents → mission (voir ydz/agents.py, mission_publique).
const MISSIONS_PRETES = [
  ["Point complet", "Fais le point complet sur la tour."],
  ["À corriger ?", "Y a-t-il quelque chose à corriger ou à mettre à jour ?"],
  ["Résumé du jour", "Prépare un résumé de la journée."],
];
const ETAT_MISSION = { travaille: ["En cours", "cours"], termine: ["Terminée", "ok"], besoin_aide: ["Besoin d'aide", "warn"], erreur: ["Échec", "crit"], annulee: ["Annulée", ""] };
const ETAT_MEMBRE = { attend: ["Attend son tour", ""], travaille: ["Fait sa part", "cours"], termine: ["Note rendue", "ok"], erreur: ["Erreur", "crit"] };
const PALETTE_DEF = ["#E5484D", "#E8A33D", "#7FBF8E", "#5AA9E6", "#B57BE0", "#4FC3C7"];
// Une couleur venue du démon n'entre dans un style que si c'est exactement « #RRGGBB » (sinon une couleur par défaut).
const coul = (c, i = 0) => (/^#[0-9A-Fa-f]{6}$/.test(c || "") ? c : PALETTE_DEF[i % PALETTE_DEF.length]);

// Le petit post-it : une bande par agent, à ses couleurs (6 au plus), dessiné en CSS.
function postit(couleurs, classe = "") {
  const c = (couleurs.length ? couleurs : PALETTE_DEF).slice(0, 6);
  return `<span class="ag-postit ${classe}" aria-hidden="true">${c.map((x, i) => `<i style="--c:${coul(x, i)}"></i>`).join("")}</span>`;
}

function phaseMission(m, membres) {
  const FIN = { termine: "Mission accomplie", besoin_aide: "L'équipe a besoin de toi", erreur: "La mission a échoué", annulee: "Mission annulée" };
  if (m.etat !== "travaille") return [FIN[m.etat] || "Mission finie", m.etat === "termine" ? "circle-check" : m.etat === "annulee" ? "circle-slash" : m.etat === "erreur" ? "circle-x" : "circle-help"];
  if (m.phase === "reunion") return ["Réunion devant le tableau", "users"];
  if (m.phase === "synthese") return [`${membres.find((x) => x.id === m.rapporteur)?.nom || "Le rapporteur"} rédige la réponse commune`, "pen-tool"];
  return ["Chacun fait sa part", "workflow"];
}

// Bouton « Mission d'équipe » (+ champ quand il est ouvert). Explique pourquoi il ne peut pas servir, au lieu d'échouer.
function lanceurMission(equipe, cerveau, mission) {
  const libres = equipe.filter((a) => a.run?.etat !== "travaille").length;
  const enLigne = cerveau.mode === "online" && (cerveau.online_actif || cerveau.en_ligne_actif);
  const pret = enLigne || cerveau.ollama_installe;
  const raison = equipe.length < 2 ? "Il faut au moins deux agents dans l'équipe : ajoute un agent plus bas."
    : libres < 2 ? "Il faut au moins deux agents libres : attends que les autres aient fini leur tâche."
    : !pret ? "Le cerveau des agents n'est pas prêt : installe l'app Ollama (ou active une API en ligne dans Réglages)."
    : "";
  if (mission && mission.etat === "travaille") return "";
  const ouvert = vue.missionOuverte && !raison;
  const texte = vue.donnees.mission_texte || "";
  return `<section class="carte ag-mission-lanceur${ouvert ? " ouvert" : ""}" data-cle="ag-mission-lanceur">
    <button type="button" class="ag-mission-btn" data-action="ag-mission-ouvrir" aria-expanded="${ouvert}"${raison ? ' aria-disabled="true"' : ""}>
      ${postit(equipe.map((a) => a.couleur))}
      <span class="ag-mission-btn-txt"><b>Mission d'équipe</b><small>${raison ? esc(raison) : `Une demande pour toute l'équipe (${Math.min(libres, 6)} agents) : ils se partagent le travail.`}</small></span>
      ${ic(ouvert ? "chevron-down" : "chevron-right")}
    </button>
    ${ouvert ? `<div class="ag-mission-form">
      <label class="libelle-champ" for="ag-mission-texte">Qu'est-ce que l'équipe doit faire ?</label>
      <textarea id="ag-mission-texte" class="champ zone" data-champ="mission_texte" rows="2" maxlength="600" placeholder="ex. Fais le point complet sur la tour." value="${esc(texte)}">${esc(texte)}</textarea>
      <div class="puces ag-idees" role="group" aria-label="Missions toutes prêtes">${MISSIONS_PRETES.map(([court, long], i) => `<button type="button" class="puce mini${texte === long ? " actif" : ""}" data-action="ag-mission-prete" data-i="${i}">${esc(court)}</button>`).join("")}</div>
      <div class="actions">${btn("ag-mission-lancer", "Lancer pour toute l'équipe", { icone: "users", classe: "plein" })}${btn("ag-mission-fermer", "Fermer", { classe: "discret" })}</div>
    </div>` : ""}
  </section>`;
}

function carteMission(m, equipe) {
  const membres = Array.isArray(m.membres) ? m.membres : [];
  const [etatNom, etatTon] = ETAT_MISSION[m.etat] || ETAT_MISSION.travaille;
  const [phase, phaseIc] = phaseMission(m, membres);
  const enCours = m.etat === "travaille";
  const prog = Math.max(0, Math.min(100, Number(m.progression) || 0));
  return `<article class="carte ag-mission ${esc(m.etat || "")}" data-cle="ag-mission">
    <div class="ag-mission-bandes" aria-hidden="true">${membres.map((x, i) => `<i style="--c:${coul(x.couleur, i)}"></i>`).join("")}</div>
    <header class="ag-mission-tete">
      ${postit(membres.map((x) => x.couleur), "petit")}
      <div class="ag-titres"><h2>Mission d'équipe</h2><p class="pastille ${etatTon}">${enCours ? ic("loader-circle", "tourne") : "<i></i>"}${etatNom}${enCours ? ` · ${prog}%` : ""}</p></div>
    </header>
    <p class="ag-mission-demande">${esc(m.tache || "")}</p>
    <p class="ag-mission-phase ${enCours ? "cours" : etatTon}">${ic(phaseIc)}<span>${esc(phase)}</span></p>
    ${enCours ? barre(prog, "#E8A33D") : ""}
    <ul class="ag-membres">${membres.map((x, i) => {
      const [en, et] = ETAT_MEMBRE[x.etat] || ETAT_MEMBRE.attend;
      const a = equipe.find((y) => y.id === x.id);
      const rang = Math.max(0, equipe.indexOf(a));
      const avatar = a ? `<span class="ag-avatar petit" style="${portrait(personnageDe(a.perso, rang))};--c:${coul(x.couleur, i)}" aria-hidden="true"></span>` : `<span class="ag-membre-pastille" style="--c:${coul(x.couleur, i)}" aria-hidden="true"></span>`;
      return `<li class="ag-membre ${esc(x.etat || "")}">
        ${avatar}
        <div class="ag-membre-txt">
          <p class="ag-membre-nom"><b>${esc(x.nom)}</b>${x.id === m.rapporteur ? `<small class="ag-rapporteur">rapporteur</small>` : ""}<span class="pastille ${et}">${x.etat === "travaille" && enCours ? ic("loader-circle", "tourne") : "<i></i>"}${en}</span></p>
          ${x.part ? `<p class="ag-membre-part">${ic("file-search")}<span>${esc(x.part)}</span></p>` : ""}
          ${x.note ? `<p class="ag-membre-note">${esc(x.note)}</p>` : ""}
        </div>
      </li>`;
    }).join("")}</ul>
    ${m.resultat ? `<div class="ag-mission-reponse ${etatTon}"><h3>${ic(m.etat === "termine" ? "sparkles" : m.etat === "erreur" ? "circle-x" : "circle-help")}${m.etat === "termine" ? "Réponse commune" : "Message de l'équipe"}</h3><p>${esc(m.resultat)}</p></div>` : ""}
    <footer class="ag-pied">
      ${enCours ? btn("ag-mission-annuler", "Annuler la mission", { icone: "x", classe: "discret" }) : btn("ag-mission-effacer", "Effacer", { icone: "trash-2", classe: "discret" })}
    </footer>
  </article>`;
}

function banniereCerveau(d) {
  const c = d.cerveau || {};
  if (c.mode === "online" && c.online_actif) {
    return `<div class="carte bloc ag-cerveau en-ligne"><h2 class="bloc-titre">${ic("cloud")}Cerveau : API en ligne</h2>
      <p class="texte">Les agents réfléchissent via une API externe (modèle ${esc(c.modele || "?")}). Les données de tes questions sortent vers ce fournisseur.</p>
      <a class="btn discret" href="#/reglages/agents">${ic("settings")}<span>Changer dans Réglages</span></a></div>`;
  }
  const ok = c.ollama_installe;
  return `<div class="carte bloc ag-cerveau ${ok ? "" : "attention"}"><h2 class="bloc-titre">${ic("brain")}Cerveau : Ollama (local)</h2>
    <p class="texte">${ok ? `Modèle local <b>${esc(c.modele || "llama3.2:3b")}</b>. Tout reste sur ta tour, rien ne part chez un fournisseur.`
      : "Pour faire réfléchir les agents en local, installe l'app <b>Ollama</b> depuis le catalogue, puis télécharge un petit modèle (par ex. llama3.2:3b). Sinon, active une API en ligne dans Réglages."}</p>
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
// 1.0.55 : à côté, le bouton haut-parleur allume ou coupe les bruitages de la scène (gardé sur cet appareil).
function sceneBureaux() {
  const place = styleDecor(), son = sons.allumes();
  return `<section class="bureaux ag-scene${vue.plein ? " plein" : ""}" data-cle="ag-scene"${place ? ` style="${esc(place)}"` : ""}>
    <div class="bureaux-canvas" data-cle="bureaux-canvas" data-fige role="img" aria-label="Les bureaux de Claude : les agents à leur poste"></div>
    <button type="button" class="btn rond ag-scene-bouton ag-scene-sons${son ? " actif" : ""}" data-action="ag-sons" aria-pressed="${son}" aria-label="Bruitages des bureaux" title="${son ? "Couper les bruitages" : "Allumer les bruitages"}">${ic(son ? "volume-2" : "volume-x")}</button>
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
  missionOuverte: false,             // 1.0.48 : le champ de la mission d'équipe est déplié
  tAgents: 0,                        // moment du dernier GET /api/agents
  tEtat: 0,                          // moment où le dernier /api/etat a été vu
  etatVu: null,
  async charger() {
    const r = await lire("/api/agents").catch(() => null);
    if (r) { this.agents = r; this.tAgents = Date.now(); }
    rendre();
  },
  // 1.0.48 : l'équipe et la mission viennent de la source la plus récente (/api/agents juste après une action,
  // /api/etat entre deux, poussé toutes les 2 s) : les phases de la mission avancent à l'écran sans attendre.
  frais() {
    const ag = S.etat?.agents;
    if (S.etat !== this.etatVu) { this.etatVu = S.etat; this.tEtat = Date.now(); }
    const d = this.agents;
    if (d && (!ag?.equipe || this.tAgents >= this.tEtat)) return d;
    return ag?.equipe ? ag : (d || { equipe: [] });
  },
  rendu() {
    const d = this.agents;
    const ag = S.etat.agents || { equipe: [] };
    const f = this.frais();
    const equipe = f.equipe || d?.equipe || ag.equipe || [];
    const mission = f.mission && typeof f.mission === "object" ? f.mission : null;
    const distants = (d?.distants || ag.distants || []);
    return `${entete("Agents", { sous: "Une petite équipe de mini-Claude à qui confier une tâche.", droite: `<a class="btn discret etroit-cache" href="#/reglages/agents">${ic("settings")}<span>Réglages</span></a>` })}
    <div class="agents-vue">
      ${lanceurMission(equipe, (d || ag).cerveau || {}, mission)}
      ${mission ? carteMission(mission, equipe) : ""}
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
    // --- mission d'équipe (1.0.48) ---
    "ag-mission-ouvrir"(_d, el) {
      if (el?.getAttribute?.("aria-disabled") === "true") { toast(el.querySelector("small")?.textContent || "Mission d'équipe indisponible.", "erreur"); return; }
      this.missionOuverte = !this.missionOuverte; rendre();
    },
    "ag-mission-fermer"() { this.missionOuverte = false; rendre(); },
    "ag-mission-prete"({ i }) {
      const m = MISSIONS_PRETES[Number(i)];
      if (!m) return;
      this.donnees.mission_texte = m[1]; rendre();
    },
    async "ag-mission-lancer"() {
      const tache = (this.donnees.mission_texte || "").trim();
      if (!tache) { toast("Écris ce que l'équipe doit faire, ou choisis une mission toute prête.", "erreur"); return; }
      try {
        await agir("/api/agents", { action: "mission", tache });
        this.donnees.mission_texte = ""; this.missionOuverte = false;
        toast("Mission confiée à toute l'équipe.", "ok");
      } catch (e) { toast(e.message, "erreur"); }
      await this.charger();
    },
    async "ag-mission-annuler"() {
      try { await agir("/api/agents", { action: "mission_annuler" }); } catch (e) { toast(e.message, "erreur"); }
      await this.charger();
    },
    async "ag-mission-effacer"() {
      try { await agir("/api/agents", { action: "mission_effacer" }); } catch (e) { toast(e.message, "erreur"); }
      await this.charger();
    },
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
    "ag-sons"() { toast(sons.basculer() ? "Bruitages des bureaux allumés." : "Bruitages des bureaux coupés."); rendre(); },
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

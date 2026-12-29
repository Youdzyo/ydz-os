// Page « Scène et fun » (1.0.72) : le chat, les mini-jeux, le niveau et les séries, les missions à échéance, le bulletin des agents, leur
// mémoire, l'année avec la tour, les décors et les sons. Pensée pour le téléphone d'abord. Tout est revérifié par le démon.
//
// Peu de données : /api/scene est lu en entrant dans la page et après une action, puis une fois par minute au plus ; le bulletin, la mémoire
// et l'année, seulement quand leur onglet s'ouvre.
import { esc, ic, octets, ilYA } from "../outils.js";
import { S, btn, champ, interrupteur, toast, rendre, confirmer } from "../noyau.js";
import { entete } from "../cadre.js";
import { agir, lire } from "../api.js";
import { laScene, saisonDuRecap, astuce, vueScene } from "../scene-tour.js";
import { ambiances, AMBIANCES, MINUTES } from "../bureaux-ambiances.js";
import { volumeMusique } from "../musique.js";
import { lesTrophees, ouvrirTrophees } from "./accueil.js";

const ONGLETS = [["chat", "Le chat", "heart"], ["jeux", "Jeux", "joystick"], ["niveau", "Niveau", "trophy"], ["missions", "Missions", "clipboard-list"], ["bulletin", "Bulletin", "newspaper"],
  ["memoire", "Mémoire", "brain"], ["annee", "Année", "calendar"], ["decor", "Décors et sons", "palette"]];
const NOMS_ACC = { "": ["Rien", ""], grelot: ["Collier à grelot", "bell"], noeud: ["Nœud papillon", "sparkles"], bandana: ["Bandana", "umbrella"], bonnet: ["Bonnet de laine", "cloud-snow"], chapeau: ["Haut-de-forme", "star"], couronne: ["Couronne de fleurs", "leaf"] };
const NOMS_PANIER = { "": "Coussin rouge", bleu: "Coussin bleu", etoiles: "Ciel étoilé", royal: "Velours royal" };
const HUMEURS = ["Il te regarde de loin.", "Il devient curieux.", "Il t'aime bien.", "Il te suit partout.", "Vous êtes inséparables."];
const DECORS = [["auto", "Automatique", "Suit la date : saisons et fêtes."], ["eteint", "Aucun", "Les Bureaux tout simples."], ["hiver", "Hiver", ""], ["printemps", "Printemps", ""], ["ete", "Été", ""], ["automne", "Automne", ""], ["halloween", "Halloween", ""], ["noel", "Noël", ""],
  ["nouvel-an", "Nouvel An", ""], ["anniversaire", "Anniversaire", ""]];
const n0 = (v) => (Number.isFinite(v) ? Math.max(0, Math.floor(v)) : 0);
const s = (n) => (n > 1 ? "s" : "");
const texte = (v, n) => (typeof v === "string" ? v.slice(0, n) : "");
const liste = (v) => (Array.isArray(v) ? v : []);
const objet = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
const RE_JOUR = /^\d{4}-\d{2}-\d{2}$/;
const jourLong = (j, o = {}) => (RE_JOUR.test(j || "") ? new Date(`${j}T12:00:00`).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", ...o }) : "");
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const duree = (sec) => { const m = Math.floor(n0(sec) / 60); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${String(m % 60).padStart(2, "0")}` : ""}`; };
const couleur = (c) => (/^#[0-9A-Fa-f]{6}$/.test(c || "") ? c : "#5AA9E6");
const bloc = (cle, icone, titre, corps, droite = "") => `<section class="carte bloc" data-cle="sc-${cle}"><header class="jn-tete"><h2 class="bloc-titre">${ic(icone)}${titre}</h2>${droite}</header>${corps}</section>`;
const option = (titre, aide, inter) => `<label class="reglage en-ligne"><span class="reglage-nom">${titre}</span>${inter}${aide ? `<small>${aide}</small>` : ""}</label>`;
const attendre = `<p class="note-fine">${ic("loader-circle", "tourne")}Un instant…</p>`;

// ce que la page a lu
const V = { d: null, lu: 0, bulletin: null, jour: null, memoire: null, annee: null, voulue: null, donnees: {}, tri: "date", agent: "" };
async function relire(force = false) {
  if (!force && V.d && Date.now() - V.lu < 60000) return;
  V.lu = Date.now();
  V.d = await lire("/api/scene");
  vueScene.jeux()?.poserRecords(V.d?.records);
  rendre();
}
async function envoyer(corps, dire = true) {
  const r = await agir("/api/scene", corps);
  V.d = r; V.lu = Date.now();
  if (dire && r?.texte) toast(texte(r.texte, 200), "ok");
  rendre();
  return r;
}

// ------------------------------------------------------------------------------------------------ le chat
function ongletChat() {
  const c = objet(V.d?.chat);
  if (!V.d) return attendre;
  const a = n0(c.affection), palier = Math.min(4, n0(c.palier));
  const choix = (cle, l, actuel, nom) => [{ id: "", a: 0, ouvert: true }, ...liste(l)].map((x) => `<button type="button" class="sc-choix${x.id === actuel ? " actif" : ""}" role="radio" aria-checked="${x.id === actuel}" data-action="sc-habiller" data-k="${cle}" data-v="${esc(x.id)}"${x.ouvert ? "" : " disabled"}>
    <b>${esc(nom(x.id))}</b><small>${x.ouvert ? (x.id === actuel ? "Porté" : "Choisir") : `${ic("lock")}à ${n0(x.a)}`}</small></button>`).join("");
  return `<div class="jn-deux">${bloc("affection", "heart", "Son affection", `
      <div class="sc-jauge" role="img" aria-label="Affection : ${a} sur 100"><i style="width:${a}%"></i></div>
      <p class="sc-humeur"><b>${a} / 100</b><span>${HUMEURS[palier]}</span></p>
      <div class="actions">${btn("sc-remplir", c.gamelle ? "Remplir sa gamelle" : "Il a mangé", { icone: "fish", classe: "plein", off: !c.gamelle })}</div>
      ${!c.gamelle && c.gamelle_a ? `<p class="note-fine">${ic("clock")}Il aura de nouveau faim vers ${esc(new Date(c.gamelle_a * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }))}.</p>` : ""}
      <p class="note-fine">${ic("info")}Touche-le dans les Bureaux pour le caresser (${n0(c.caresses_reste)} caresse${s(n0(c.caresses_reste))} compte${n0(c.caresses_reste) > 1 ? "nt" : ""} encore aujourd'hui). Une gamelle, un jour sans alerte critique : il t'aime un peu plus. Sans nouvelles, il s'éloigne doucement, mais garde ce qu'il a gagné.</p>
      <a class="lien-texte" href="#/agents">Le voir dans les Bureaux</a>`)}
    ${bloc("accessoires", "star", "Ses accessoires", `<div class="sc-grille" role="radiogroup" aria-label="Accessoire">${choix("accessoire", c.accessoires, c.accessoire, (i) => NOMS_ACC[i]?.[0] || i)}</div>
      <h3 class="qr-sous">Son panier</h3><div class="sc-grille" role="radiogroup" aria-label="Panier">${choix("panier", c.paniers, c.panier, (i) => NOMS_PANIER[i] || i)}</div>`)}</div>`;
}

// ------------------------------------------------------------------------------------------------ jeux
function ongletJeux() {
  const m = vueScene.jeux();
  return `<div class="sc-jeux">${m ? m.rendreJeux() : attendre}</div>${m && !m.J.ouvert && Object.keys(objet(V.d?.records)).length ? `<div class="sc-records"><p class="note-fine">${ic("trophy")}Les records sont gardés sur la tour.</p>${btn("sc-records", "Effacer les records", { icone: "trash-2", classe: "discret" })}</div>` : ""}`;
}

// ------------------------------------------------------------------------------------------------ niveau et séries
function ongletNiveau() {
  const p = objet(V.d?.progression), m = objet(p.mois);
  if (!V.d) return attendre;
  const serie = (icone, n, un, plusieurs, aide) => `<li>${ic(icone)}<b>${n0(n)}</b><span>${n0(n) > 1 ? plusieurs : un}<small>${aide}</small></span></li>`;
  const t = lesTrophees().liste(), gagnes = t.filter((x) => x.gagne);
  const gain = (n, mot, pts) => (n0(n) ? `<li><span>${n0(n)} ${mot}</span><b>+${pts}</b></li>` : "");
  return `<div class="jn-deux">${bloc("niveau", "trophy", "Niveau de la tour", `<div class="sc-gros-niveau"><b class="sc-rond grand" style="--p:${Math.round(100 * n0(p.dans) / Math.max(1, n0(p.large)))}%"><span>${n0(p.niveau)}</span></b>
        <p><b>${n0(p.points).toLocaleString("fr-FR")} points</b><span>Encore ${Math.max(0, n0(p.large) - n0(p.dans))} pour le niveau ${n0(p.niveau) + 1}.</span></p></div>
      <h3 class="qr-sous">Gagnés ce mois-ci : ${n0(m.points)}</h3><ul class="sc-gains">${gain(m.allumes, `jour${s(m.allumes)} allumée`, n0(m.allumes))}${gain(m.calmes, `jour${s(m.calmes)} sans alerte critique`, 2 * n0(m.calmes))}${gain(m.sauvegardes, `sauvegarde${s(m.sauvegardes)} réussie${s(m.sauvegardes)}`, 2 * n0(m.sauvegardes))}${gain(m.maj, `mise${s(m.maj)} à jour de YDZ OS`, 10 * n0(m.maj))}${gain(m.missions, `mission${s(m.missions)} d'équipe`, 2 * Math.min(30, n0(m.missions)))}${gain(m.taches, `tâche${s(m.taches)} d'agent`, Math.min(30, n0(m.taches)))}</ul>
      <p class="note-fine">${ic("info")}Rien n'enlève de points : une mauvaise journée n'en donne pas, c'est tout.</p>`)}
    <div class="jn-col">${bloc("series", "activity", "Séries en cours", `<ul class="sc-series">${serie("shield-check", p.calme, "jour sans alerte critique", "jours sans alerte critique", p.calme_depuis ? "depuis la dernière" : "depuis que la tour compte")}${serie("hard-drive-upload", p.sauvegardes, "sauvegarde réussie d'affilée", "sauvegardes réussies d'affilée", "au moins")}${serie("power", p.jours, "jour d'allumage", "jours d'allumage", "en tout")}</ul>`)}
    ${bloc("trophees", "star", "Trophées", `<p class="texte">${gagnes.length} sur ${t.length}${gagnes.length ? ` : ${gagnes.slice(-3).map((x) => esc(x.nom)).join(", ")}${gagnes.length > 3 ? "…" : ""}` : "."}</p><div class="actions">${btn("sc-trophees", "Tableau d'honneur", { icone: "trophy" })}</div>`)}</div></div>`;
}

// ------------------------------------------------------------------------------------------------ missions à échéance
const echeanceTexte = (e) => (e.jours < 0 ? `En retard de ${-e.jours} jour${s(-e.jours)}, ça arrive` : e.jours === 0 ? "Aujourd'hui" : e.jours === 1 ? "Demain" : e.jours < 7 ? `${jourLong(e.date, { day: undefined, month: undefined })}, dans ${e.jours} jours` : `Le ${jourLong(e.date, { weekday: undefined })}`);
function ligneMission(e) {
  const lancee = S.etat?.agents?.mission?.etat === "travaille";
  return `<li class="sc-mission${e.faite ? " faite" : e.jours < 0 ? " retard" : ""}" data-cle="sc-m-${esc(e.id)}">
    <button type="button" class="sc-coche" data-action="sc-faite" data-id="${esc(e.id)}" data-v="${e.faite ? 0 : 1}" aria-label="${e.faite ? "Rouvrir" : "Marquer comme faite"} : ${esc(e.tache)}">${ic(e.faite ? "circle-check" : "square")}</button>
    <div><b>${esc(texte(e.tache, 160))}</b><small>${e.faite ? `Faite ${esc(ilYA(e.faite))}` : esc(echeanceTexte(e))}</small>${e.resultat ? `<p>${esc(texte(e.resultat, 300))}</p>` : ""}
      ${e.faite ? "" : `<div class="sc-m-actions">${btn("sc-lancer", "Confier à l'équipe", { icone: "users", classe: "petit", d: { id: e.id }, off: lancee })}${btn("sc-modifier", "", { icone: "pencil", classe: "rond discret", d: { id: e.id }, titre: "Modifier" })}${btn("sc-supprimer", "", { icone: "trash-2", classe: "rond discret", d: { id: e.id }, titre: "Supprimer" })}</div>`}</div></li>`;
}
function ongletMissions() {
  if (!V.d) return attendre;
  const l = liste(V.d.echeances).filter((e) => e && /^[0-9a-f]{8}$/.test(e.id || "") && Number.isInteger(e.jours)), a = l.filter((e) => !e.faite), f = l.filter((e) => e.faite), d = V.donnees;
  return `<div class="jn-une">${bloc("missions", "clipboard-list", "Avec une date limite", `
    <div class="sc-saisie">${champ("msTache", d.msTache || "", { placeholder: "Vérifier l'espace libre avant les vacances…", max: 160, label: "Mission", entree: "sc-ajouter" })}
      <label class="qr-heure"><span>Avant le</span><input class="champ" type="date" min="${iso(new Date())}" value="${esc(d.msDate || "")}" data-champ="msDate" aria-label="Date limite"></label>
      <div class="actions">${btn("sc-ajouter", d.msId ? "Enregistrer" : "Ajouter", { icone: d.msId ? "check" : "plus", classe: "plein" })}${d.msId ? btn("sc-annuler", "Annuler", { classe: "discret" }) : ""}</div></div>
    ${a.length ? `<ul class="sc-missions">${a.map(ligneMission).join("")}</ul>` : `<div class="qr-vide"><span class="rc-ic">${ic("clipboard-list")}</span><p><b>Rien à finir.</b><br>Note une mission et sa date : tu la coches quand elle est faite, ou l'équipe d'agents s'en charge.</p></div>`}
    ${option("Me le rappeler", "Une notification la veille à 18 h et le jour même à 9 h.", interrupteur("sc-rappels", V.d.rappels === true, {}, "Rappels des missions"))}
    ${f.length ? `<h3 class="qr-sous">Faites</h3><ul class="sc-missions">${f.slice(0, 10).map(ligneMission).join("")}</ul>` : ""}
    <p class="note-fine">${ic("info")}Les agents ne font que lire l'état de la tour et répondre : ils ne changent rien. Une mission réussie se coche toute seule.</p>`, a.length ? `<span class="jn-compte">${a.length} à finir</span>` : "")}</div>`;
}

// ------------------------------------------------------------------------------------------------ bulletin
function ongletBulletin() {
  const b = V.bulletin;
  if (!b) return attendre;
  const jours = liste(b.jours).filter((j) => RE_JOUR.test(j));
  return `<div class="jn-une">${bloc("bulletin", "newspaper", "Bulletin", `<p class="sc-date">${esc(jourLong(b.jour).replace(/^./, (x) => x.toUpperCase()))}</p>
    <ul class="sc-bulletin">${liste(b.phrases).slice(0, 6).map((p) => `<li data-cle="sc-b-${esc(texte(p.id, 48))}" style="--c:${couleur(p.couleur)}"><b>${esc(texte(p.nom, 24))}</b><p>${esc(texte(p.texte, 200))}</p></li>`).join("")}</ul>
    ${jours.length > 1 ? `<div class="puces" role="group" aria-label="Autres jours">${jours.map((j, i) => `<button type="button" class="puce mini${j === b.jour ? " actif" : ""}" data-action="sc-jour" data-v="${j}">${i === 0 ? "Dernier" : esc(new Date(`${j}T12:00:00`).toLocaleDateString("fr-FR", { weekday: "short", day: "numeric" }))}</button>`).join("")}</div>` : ""}
    ${option("Me l'envoyer le soir", "Une notification à 19 h, quand il paraît.", interrupteur("sc-bulletin-notif", b.notifier === true, {}, "Envoyer le bulletin"))}
    <p class="note-fine">${ic("shield-check")}Écrit sur la tour, à partir de ce qu'elle a noté dans la journée : aucun service d'IA, aucune requête. Dans les Bureaux, chacun dit sa phrase après 19 h.</p>`)}</div>`;
}

// ------------------------------------------------------------------------------------------------ mémoire des agents
const ETATS = { termine: ["Terminée", "ok"], besoin_aide: ["Besoin d'aide", "warn"], erreur: ["Échec", "crit"] };
const plier = (t) => String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
/** Les souvenirs, à plat : de qui, quand, quoi. */
export function souvenirs(ag, { cherche = "", agent = "", tri = "date" } = {}) {
  const noms = new Map(liste(ag?.equipe).map((a) => [a.id, a])), m = objet(ag?.memoire), out = [];
  for (const [id, l] of Object.entries(objet(m.agents))) if (noms.has(id)) for (const e of liste(l)) out.push({ ...e, id, nom: texte(noms.get(id).nom, 24), couleur: couleur(noms.get(id).couleur) });
  for (const e of liste(m.equipe)) out.push({ ...e, id: "", nom: "L'équipe", couleur: "#D9713F" });
  const q = plier(cherche).trim();
  return out.filter((e) => Number.isSafeInteger(e.quand) && (agent === "" || (agent === "equipe" ? e.id === "" : e.id === agent)) && (!q || plier(`${e.tache} ${e.resultat} ${e.nom}`).includes(q)))
    .sort((a, b) => (tri === "agent" ? a.nom.localeCompare(b.nom, "fr") : tri === "ancien" ? a.quand - b.quand : 0) || b.quand - a.quand);
}
function ongletMemoire() {
  const ag = V.memoire;
  if (!ag) return attendre;
  const l = souvenirs(ag, { cherche: V.donnees.meCherche, agent: V.agent, tri: V.tri }), tout = souvenirs(ag).length, actif = ag.memoire?.actif !== false;
  const puce = (v, nom) => `<button type="button" class="puce mini${V.agent === v ? " actif" : ""}" data-action="sc-qui" data-v="${esc(v)}">${esc(nom)}</button>`;
  return `<div class="jn-une">${bloc("memoire", "brain", "Leurs souvenirs", `
    ${champ("meCherche", V.donnees.meCherche || "", { placeholder: "Chercher un mot…", max: 60, label: "Chercher dans la mémoire", rendre: true })}
    <div class="puces" role="group" aria-label="Agent">${puce("", "Tous")}${liste(ag.equipe).slice(0, 6).map((a) => puce(a.id, texte(a.nom, 24))).join("")}${puce("equipe", "L'équipe")}</div>
    <div class="segments jn-seg" role="radiogroup" aria-label="Tri">${[["date", "Récents"], ["ancien", "Anciens"], ["agent", "Par agent"]].map(([v, n]) => `<button type="button" class="${V.tri === v ? "actif" : ""}" role="radio" aria-checked="${V.tri === v}" data-action="sc-tri" data-v="${v}">${n}</button>`).join("")}</div>
    ${l.length ? `<ol class="sc-souvenirs">${l.map((e) => { const [nom, ton] = ETATS[e.etat] || ["", ""]; return `<li data-cle="sc-s-${esc(e.id)}-${e.quand}" style="--c:${e.couleur}"><header><b><span>${esc(e.nom)}</span></b><small>${esc(ilYA(e.quand))}</small>${nom && ton !== "ok" ? `<span class="pastille ${ton}"><i></i>${nom}</span>` : ""}${btn("sc-oublier", "", { icone: "x", classe: "rond discret", d: { id: e.id, q: e.quand }, titre: "Effacer ce souvenir" })}</header>
      <p class="sc-s-tache">${esc(texte(e.tache, 120))}</p>${e.resultat ? `<p>${esc(texte(e.resultat, 300))}</p>` : ""}</li>`; }).join("")}</ol>`
    : `<div class="qr-vide"><span class="rc-ic">${ic("brain")}</span><p><b>${tout ? "Rien ne correspond." : "Rien en mémoire."}</b><br>${tout ? "Change de mot ou d'agent." : actif ? "Chaque agent retient ses cinq dernières tâches, pendant sept jours." : "La mémoire des agents est coupée (Réglages › Agents)."}</p></div>`}
    ${tout ? `<div class="actions">${btn("sc-tout-oublier", "Tout effacer", { icone: "trash-2", classe: "discret danger-texte" })}</div>` : ""}`, tout ? `<span class="jn-compte">${l.length === tout ? tout : `${l.length} sur ${tout}`}</span>` : "")}</div>`;
}

// ------------------------------------------------------------------------------------------------ l'année avec la tour
function ongletAnnee() {
  const a = V.annee;
  if (!a) return attendre;
  const c = objet(a.compteurs), t = lesTrophees().liste().filter((x) => x.gagne && new Date(x.date).getFullYear() === a.annee), carte = (icone, v, nom, aide = "") => `<li>${ic(icone)}<b>${v}</b><span>${nom}</span>${aide ? `<small>${aide}</small>` : ""}</li>`;
  const mois = liste(a.par_mois).slice(-12), haut = 31;
  const joueurs = liste(a.joueurs).slice(0, 5);
  return `<div class="sc-annee">${liste(a.annees).length > 1 ? `<div class="segments jn-seg">${liste(a.annees).map((y) => `<button type="button" class="${y === a.annee ? "actif" : ""}" data-action="sc-an" data-v="${n0(y)}">${n0(y)}</button>`).join("")}</div>` : ""}
    <section class="carte bloc sc-heros" data-cle="sc-heros"><p>Ton année ${n0(a.annee)} avec la tour</p><h2><b>${n0(a.jours)}</b> jour${s(a.jours)} allumée</h2><p>Niveau ${n0(a.niveau)}, et ${n0(a.calme)} jour${s(a.calme)} sans alerte critique en ce moment.</p>
      ${mois.length ? `<div class="sc-mois" role="img" aria-label="Jours allumés, mois par mois">${mois.map((m) => `<i data-cle="sc-mo-${esc(m.mois)}"><b style="height:${Math.min(100, Math.round(100 * (Number(m.jours) || 0) / haut))}%"></b><small>${esc(new Date(`${m.mois}-15T12:00:00`).toLocaleDateString("fr-FR", { month: "narrow" }))}</small></i>`).join("")}</div>` : ""}</section>
    <ul class="sc-chiffres">
      ${carte("hard-drive-upload", n0(c.sauvegardes_ok), `sauvegarde${s(c.sauvegardes_ok)} réussie${s(c.sauvegardes_ok)}`, c.sauvegardes_ratees ? `${n0(c.sauvegardes_ratees)} ratée${s(c.sauvegardes_ratees)}` : "")}
      ${carte("bell", n0(c.alertes_crit) + n0(c.alertes_warn), `alerte${s(n0(c.alertes_crit) + n0(c.alertes_warn))}`, `dont ${n0(c.alertes_crit)} critique${s(c.alertes_crit)}`)}
      ${carte("cloud-download", n0(c.maj_ydz), `mise${s(c.maj_ydz)} à jour de YDZ OS`)}
      ${a.octets != null ? carte("signal", esc(octets(a.octets)), "de données") : ""}
      ${carte("layout-grid", n0(c.apps_installees), `app${s(c.apps_installees)} installée${s(c.apps_installees)}`)}
      ${carte("users", n0(c.missions) + n0(c.taches_agents), "missions et tâches d'agents")}
      ${a.temp_max != null ? carte("thermometer", `${esc(String(a.temp_max).replace(".", ","))} °C`, "au plus chaud") : ""}
      ${a.secondes_jeu ? carte("pickaxe", duree(a.secondes_jeu), "de Minecraft") : ""}
      ${carte("clipboard-list", n0(a.echeances), `mission${s(a.echeances)} à échéance finie${s(a.echeances)}`)}
      ${carte("trophy", t.length, `trophée${s(t.length)} gagné${s(t.length)}`)}</ul>
    ${joueurs.length ? bloc("an-joueurs", "pickaxe", "Les plus assidus", `<ol class="sc-joueurs">${joueurs.map((j) => `<li><b>${esc(texte(j.nom, 16))}</b><span>${duree(j.s)}</span></li>`).join("")}</ol>`) : ""}
    ${bloc("an-manque", "info", "Ce qui manque", `<ul class="sc-manque">${liste(a.manque).slice(0, 8).map((m) => `<li>${esc(texte(m, 240))}</li>`).join("")}</ul><p class="note-fine">${ic("lock")}Tout est calculé sur la tour. Rien n'est envoyé nulle part.</p>`)}</div>`;
}

// ------------------------------------------------------------------------------------------------ décors et sons
function ongletDecor() {
  const r = objet(V.d?.reglages), an = objet(r.anniversaire), jouee = ambiances.active(), a = astuce();
  if (!V.d) return attendre;
  return `<div class="jn-deux">${bloc("decor", "palette", "Décors et événements", `
      <div class="sc-grille" role="radiogroup" aria-label="Décor">${DECORS.map(([v, nom, aide]) => `<button type="button" class="sc-choix${r.decor === v ? " actif" : ""}" role="radio" aria-checked="${r.decor === v}" data-action="sc-decor" data-v="${v}"><b>${nom}</b>${aide ? `<small>${aide}</small>` : ""}</button>`).join("")}</div>
      ${option("Blague du 1er avril", "Discrète, dans les Bureaux, une seule journée.", interrupteur("sc-avril", r.avril !== false, {}, "Blague du 1er avril"))}
      <label class="qr-heure"><span>Anniversaire de la tour</span><input class="champ" type="date" max="${iso(new Date())}" value="${esc(RE_JOUR.test(an.date || "") ? an.date : "")}" data-champ="fete" aria-label="Date de naissance de la tour"></label>
      <div class="actions">${btn("sc-fete", "Enregistrer la date", { icone: "cake" })}</div>
      <p class="note-fine">${ic("info")}${an.estimee === false ? "La date que tu as choisie." : an.date ? "Date d'installation du système, devinée par la tour : corrige-la si besoin." : "La tour ne connaît pas sa date d'installation : donne-la-lui."}</p>`)}
    <div class="jn-col">${bloc("ambiance", "volume-2", "Ambiance sonore", `
      <div class="sc-grille" role="group" aria-label="Ambiance">${AMBIANCES.map(([v, nom, icone]) => `<button type="button" class="sc-choix${jouee === v ? " actif" : ""}" aria-pressed="${jouee === v}" data-action="sc-ambiance" data-v="${v}">${ic(icone)}<b>${nom}</b></button>`).join("")}</div>
      ${jouee ? `<div class="actions">${btn("sc-silence", "Arrêter", { icone: "square", classe: "plein" })}${ambiances.reste() ? `<span class="sc-reste">${ic("timer")}encore ${ambiances.reste()} min</span>` : ""}</div>` : ""}
      <label class="sc-volume"><span>Volume</span><input type="range" min="0" max="100" step="5" value="${ambiances.volume()}" data-suivi="sc-volume" aria-label="Volume de l'ambiance"></label>
      <div class="jn-reglage"><p>S'arrête après</p><div class="segments jn-seg" role="radiogroup" aria-label="Durée">${MINUTES.map((m) => `<button type="button" class="${V.minutes === m ? "actif" : ""}" role="radio" aria-checked="${V.minutes === m}" data-action="sc-minutes" data-v="${m}">${m < 60 ? `${m} min` : `${m / 60} h`}</button>`).join("")}</div></div>
      <p class="note-fine">${ic("speaker")}Le son sort de l'appareil que tu tiens, pas de la tour : allume-le sur son écran pour l'entendre là-bas. Fabriqué par le navigateur, sans rien télécharger. Une alerte critique, la nuit de l'écran ou une page cachée le coupent.</p>`)}
    ${bloc("astuce", "lightbulb", "Le saviez-vous", `${option("Une astuce par jour", "Sur l'accueil et dans la boîte de dialogue des Bureaux.", interrupteur("sc-astuce", r.astuce !== false, {}, "Une astuce par jour"))}${a ? `<p class="sc-astuce">${ic(a.icone)}<span><b>${esc(a.nom)}.</b> ${esc(a.texte)}</span></p>` : ""}`)}</div></div>`;
}
V.minutes = 30;
// les mêmes règles que les bruitages, plus l'alerte critique ; la page se met à jour quand le son s'arrête tout seul
ambiances.permettre(() => !S.veille && S.etat?.tour?.etat !== "crit" && S.etat?.mode?.actif !== "nuit" && S.etat?.affichage?.nuit?.en_cours !== true);
ambiances.surArret((q) => { if (q === "coupee") toast("Ambiance sonore coupée."); rendre(); });

const RENDUS = { chat: ongletChat, jeux: ongletJeux, niveau: ongletNiveau, missions: ongletMissions, bulletin: ongletBulletin, memoire: ongletMemoire, annee: ongletAnnee, decor: ongletDecor };
const onglet = (args) => (RENDUS[args[0]] ? args[0] : "chat");
export default {
  donnees: V.donnees,
  rendu(args) {
    const o = onglet(args);
    return `${entete("La scène", { retour: "#/accueil" })}
      <nav class="jn-onglets sc-onglets" aria-label="Scène et fun">${ONGLETS.map(([id, nom, icone]) => `<a href="#/scene/${id}" class="${id === o ? "actif" : ""}"${id === o ? ' aria-current="page"' : ""}>${ic(icone)}<span>${nom}</span></a>`).join("")}</nav>
      ${laScene() ? RENDUS[o]() : `<p class="note-fine">${ic("info")}La tour n'a pas encore cette fonction.</p>`}`;
  },
  entrer(args) {
    V.lu = 0; V.bulletin = V.memoire = V.annee = null;
    V.voulue = /^\d{4}$/.test(args[1] || "") ? args[1] : saisonDuRecap() && new Date().getMonth() === 0 ? String(saisonDuRecap()) : null;
    this.charger(args);
    setTimeout(() => { const a = document.querySelector(".sc-onglets .actif"); if (a) a.parentElement.scrollLeft = a.offsetLeft - a.parentElement.offsetLeft - (a.parentElement.clientWidth - a.offsetWidth) / 2; }, 80);
  },
  async charger(args) {
    if (!laScene()) return;
    const o = onglet(args);
    if (jouant()) ambiances.general(volumeMusique());
    try {
      await relire();
      if (o === "bulletin" && !V.bulletin) V.bulletin = await lire(`/api/scene/bulletin${V.jour ? `?jour=${V.jour}` : ""}`);
      if (o === "memoire" && !V.memoire) V.memoire = await lire("/api/agents");
      if (o === "annee" && !V.annee) V.annee = await lire(`/api/scene/annee${V.voulue ? `?annee=${V.voulue}` : ""}`).catch(() => lire("/api/scene/annee"));
    } catch (e) { V.lu = 0; throw e; }
    rendre();
  },
  sortir() { V.jour = null; for (const k of Object.keys(V.donnees)) delete V.donnees[k]; },
  actions: {
    async "sc-remplir"() { await envoyer({ action: "gamelle" }); },
    async "sc-habiller"({ k, v }) { if (k === "accessoire" || k === "panier") await envoyer({ action: "chat", [k]: v }); },
    async "sc-records"() { if (await confirmer({ titre: "Effacer les records ?", texte: "2048, paires et morpion repartent de zéro.", libelle: "Effacer", danger: true })) await envoyer({ action: "records_effacer" }); },
    "sc-trophees"() { ouvrirTrophees(); },
    async "sc-ajouter"() {
      const d = V.donnees, tache = String(d.msTache || "").trim();
      if (!tache) { toast("Écris la mission.", "erreur"); return; }
      if (!RE_JOUR.test(d.msDate || "")) { toast("Choisis la date limite.", "erreur"); return; }
      const e = d.msId && liste(V.d?.echeances).find((x) => x.id === d.msId);
      await envoyer(e ? { action: "echeance", id: e.id, tache, ...(e.date === d.msDate ? {} : { date: d.msDate }) } : { action: "echeance", tache, date: d.msDate });
      Object.assign(d, { msTache: "", msDate: "", msId: null });
    },
    "sc-modifier"({ id }) { const e = liste(V.d?.echeances).find((x) => x.id === id); if (e) Object.assign(V.donnees, { msId: id, msTache: e.tache, msDate: e.date }); document.querySelector(".sc-saisie")?.scrollIntoView?.({ block: "center" }); },
    "sc-annuler"() { Object.assign(V.donnees, { msTache: "", msDate: "", msId: null }); },
    async "sc-faite"({ id, v }) { await envoyer({ action: "echeance_faite", id, faite: v === "1" }); },
    async "sc-supprimer"({ id }) { const e = liste(V.d?.echeances).find((x) => x.id === id); if (e && await confirmer({ titre: "Supprimer cette mission ?", texte: esc(texte(e.tache, 160)), libelle: "Supprimer", danger: true })) await envoyer({ action: "echeance_supprimer", id }); },
    async "sc-lancer"({ id }) { await envoyer({ action: "echeance_lancer", id }); },
    async "sc-rappels"() { await agir("/api/notifications", { types: { echeance: V.d?.rappels !== true } }); await relire(true); },
    async "sc-jour"({ v }) { if (RE_JOUR.test(v)) { V.jour = v; V.bulletin = await lire(`/api/scene/bulletin?jour=${v}`); } },
    async "sc-bulletin-notif"() { const oui = V.bulletin?.notifier !== true; await envoyer({ action: "regler", bulletin_notifier: oui }); if (V.bulletin) V.bulletin.notifier = oui; },
    "sc-qui"({ v }) { V.agent = v; }, "sc-tri"({ v }) { V.tri = v; },
    async "sc-oublier"({ id, q }) { await oublier({ ...(id ? { id } : { equipe: true }), quand: Number(q) }); },
    async "sc-tout-oublier"() { if (await confirmer({ titre: "Effacer toute la mémoire ?", texte: "Les agents oublient leurs dernières tâches et missions.", libelle: "Tout effacer", danger: true })) await oublier({ tout: true }); },
    async "sc-an"({ v }) { V.voulue = v; V.annee = null; V.annee = await lire(`/api/scene/annee?annee=${n0(Number(v))}`); },
    async "sc-decor"({ v }) { await envoyer({ action: "regler", decor: v }, false); },
    async "sc-avril"() { await envoyer({ action: "regler", avril: V.d?.reglages?.avril === false }, false); },
    async "sc-astuce"() { await envoyer({ action: "regler", astuce: V.d?.reglages?.astuce === false }, false); },
    async "sc-fete"() { const f = V.donnees.fete; if (!RE_JOUR.test(f || "")) { toast("Choisis une date.", "erreur"); return; } await envoyer({ action: "regler", fete: f }); },
    "sc-ambiance"({ v }) {
      if (ambiances.active() === v) { ambiances.arreter(); return; }
      ambiances.general(volumeMusique());
      if (!ambiances.jouer(v, V.minutes)) toast(ambiances.possible() ? "Pas maintenant : c'est la nuit, ou une alerte critique est en cours." : "Ce navigateur ne sait pas jouer de son ici.", "erreur");
    },
    "sc-silence"() { ambiances.arreter(); },
    "sc-minutes"({ v }) { V.minutes = MINUTES.includes(Number(v)) ? Number(v) : 30; const a = ambiances.active(); if (a) ambiances.jouer(a, V.minutes); },
    "sc-volume"({ valeur }) { ambiances.regler(valeur); },
  },
};
const jouant = () => Boolean(ambiances.active());
async function oublier(corps) {
  const r = await agir("/api/agents", { action: "memoire_effacer", ...corps });
  if (V.memoire && r?.memoire) V.memoire.memoire = r.memoire;
  toast("Oublié.", "ok");
  rendre();
}

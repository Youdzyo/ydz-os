// Page « Serveurs de jeu » (1.0.70) : état et adresses, commandes, joueurs, liste blanche, temps de jeu, archives des mondes, réglages,
// journal. Contrat : ydz/jeux.py. Pensée pour le téléphone d'abord. Les listes de choix sont celles du démon, qui revérifie tout.
//
// Données 4G : la page relit GET /api/jeux toutes les 15 s, seulement tant qu'elle est ouverte. Le journal ne se relit tout seul que si
// « Suivre » est allumé : 80 lignes toutes les 15 s, 5 minutes au plus, page visible.
import { esc, ic, octets, ilYA } from "../outils.js";
import { S, NOM, btn, champ, interrupteur, toast, rendre, confirmer, vide } from "../noyau.js";
import { entete, tachePour } from "../cadre.js";
import { agir, lire, session } from "../api.js";
import { copier } from "./raccourcis-siri.js";
import { serveur, temps, jeuDe, versionJeu, phraseJoueurs, classement, dureeJeu, adresse, pseudos, pseudoValide, entier, liste, ETATS, GENRES_ADRESSE } from "../jeux.js";

const ONGLETS = [["serveur", "Serveur", "gamepad-2"], ["joueurs", "Joueurs", "users"], ["mondes", "Mondes", "archive"], ["reglages", "Réglages", "sliders-horizontal"], ["journal", "Journal", "scroll-text"]];
const JOURS = [["lun", "L", "lundi"], ["mar", "M", "mardi"], ["mer", "M", "mercredi"], ["jeu", "J", "jeudi"], ["ven", "V", "vendredi"], ["sam", "S", "samedi"], ["dim", "D", "dimanche"]];
const HEURES = [["jour", "Jour"], ["midi", "Midi"], ["nuit", "Nuit"], ["minuit", "Minuit"]];
const METEOS = [["clair", "Beau temps"], ["pluie", "Pluie"], ["orage", "Orage"]];
const PERIODES = [["aujourdhui", "Jour"], ["j7", "7 jours"], ["mois", "Mois"], ["total", "Total"]];
const RAISONS = { auto: "programmée", main: "à la demande", maj: "avant une mise à jour", version: "avant un changement de version", demar: "avant un démarrage automatique" };
const RE_HEURE = /^([01]\d|2[0-3]):[0-5]\d$/;
const RELIRE_MS = 15000, SUIVRE_MS = 300000;
const objet = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
const bloc = (cle, icone, titre, corps, droite = "") => `<section class="carte bloc" data-cle="ju-${cle}"><header class="jn-tete"><h2 class="bloc-titre">${ic(icone)}${titre}</h2>${droite}</header>${corps}</section>`;
const option = (titre, aide, inter) => `<label class="reglage en-ligne"><span class="reglage-nom">${titre}</span>${inter}${aide ? `<small>${aide}</small>` : ""}</label>`;
const segments = (action, l, v, label, d = "", off = false) => `<div class="segments jn-seg" role="radiogroup" aria-label="${label}">${l.map(([x, nom]) => `<button type="button" class="${String(x) === String(v) ? "actif" : ""}" role="radio" aria-checked="${String(x) === String(v)}" data-action="${action}" data-v="${x}"${d}${off ? " disabled" : ""}>${nom}</button>`).join("")}</div>`;
const minutes = (m) => (m < 60 ? `${m} min` : `${m / 60} h`);
const quand = (t) => {
  if (!entier(t)) return "–";
  const d = new Date(t * 1000), h = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  const j = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86400000);
  return `${j === 0 ? "aujourd'hui" : j === 1 ? "demain" : j === -1 ? "hier" : d.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" })} à ${h}`;
};

// ------------------------------------------------------------------------------------------------ serveur
function rejoindre(s) {
  const [a, ...plus] = s.adresses;
  if (!a) return "";
  const ligne = (x) => `<li data-cle="ju-a-${x.genre}">${ic(GENRES_ADRESSE[x.genre][1])}<span><small>${GENRES_ADRESSE[x.genre][0]}</small>${adresse(x.adresse)}</span>${btn("ju-copier", "", { icone: "copy", classe: "rond discret", d: { a: x.adresse }, titre: `Copier ${x.adresse}` })}</li>`;
  return `<div class="ju-rejoindre"><h3>Comment rejoindre</h3>
    <div class="ju-adresse"><span><small>${GENRES_ADRESSE[a.genre][0]}</small>${adresse(a.adresse)}</span>${btn("ju-copier", "Copier", { icone: "copy", classe: "plein", d: { a: a.adresse } })}</div>
    ${plus.length ? `<ul class="ju-adresses">${plus.map(ligne).join("")}</ul>` : ""}
    <p class="note-fine">${ic("info")}${s.genre === "java" ? "Dans Minecraft Java : Multijoueur, Ajouter un serveur, puis cette adresse. " : s.genre === "bedrock" ? "Dans Minecraft Bedrock, l'adresse et le port se tapent dans deux cases. " : s.genre === "crafty" ? "Chaque serveur créé dans Crafty a son port, de 25500 à 25509. " : ""}${versionJeu(s) ? `Il faut la même version : <b>${esc(versionJeu(s))}</b>.` : ""}</p></div>`;
}
function carteServeur(vue, s) {
  const veille = s.id === "minecraft" && s.local && vue.d.arret_auto && s.etat === "arrete", t = tachePour(s.id, s.noeud);
  const marche = s.etat === "actif" || s.etat === "partiel", d = { id: s.id, noeud: s.noeud };
  const [ton, nom] = veille ? ["off", "En veille"] : ETATS[s.etat];
  return `<section class="carte bloc ju-serveur" data-cle="ju-s-${s.id}-${esc(s.noeud)}">
    <header><span class="app-icone">${ic(s.icone)}</span><div><h2>${esc(s.nom)}</h2><small>${[NOM(s.noeud), esc(phraseJoueurs(s))].filter(Boolean).join(" · ")}</small></div>
      ${t ? `<span class="pastille cours">${ic("loader-circle", "tourne")}En cours</span>` : `<span class="pastille ${ton}"><i></i>${nom}</span>`}</header>
    ${veille ? `<p class="bandeau">${ic("moon")}Arrêté par la tour ${esc(quand(vue.d.arret_auto))}, car personne ne jouait.${vue.d.ecoute?.active ? " Le premier qui se connecte le réveille." : ""}</p>` : ""}
    ${s.id === "minecraft" && s.local ? phraseRefus(vue) : ""}
    ${s.fermee ? `<p class="bandeau">${ic("clock")}Fermé par son horaire (fiche de l'app, Heures d'ouverture).</p>` : ""}
    ${s.motd && s.en_ligne ? `<p class="ju-motd">« ${esc(s.motd)} »</p>` : ""}
    ${rejoindre(s)}
    <div class="actions">${marche ? btn("ju-app", "Arrêter", { icone: "square", d: { ...d, v: "arreter" }, off: Boolean(t) }) : s.etat === "suspendue" ? btn("ju-app", "Reprendre", { icone: "play", classe: "plein", d: { ...d, v: "reprendre" }, off: Boolean(t) }) : btn("ju-app", "Démarrer", { icone: "play", classe: "plein", d: { ...d, v: "demarrer" }, off: Boolean(t) })}
      ${marche ? btn("ju-app", "Redémarrer", { icone: "rotate-cw", d: { ...d, v: "redemarrer" }, off: Boolean(t) }) : ""}
      ${btn("ju-montrer", "Montrer sur l'écran", { icone: "tv" })}<a class="btn discret" href="#/apps/${esc(s.id)}">${ic("layout-grid")}<span>Fiche de l'app</span></a></div></section>`;
}
function commandes(vue, s) {
  const off = s.etat !== "actif", n = String(vue.donnees.juMessage || "").length;
  return bloc("commandes", "send", "Dans le jeu", `
    ${off ? `<p class="bandeau">${ic("info")}Le serveur ne tourne pas : ces boutons attendent qu'il soit démarré.</p>` : ""}
    <div class="ju-saisie">${champ("juMessage", vue.donnees.juMessage || "", { placeholder: "À table !", max: 120, label: "Message à afficher dans le jeu", entree: "ju-dire" })}${btn("ju-dire", "", { icone: "send", classe: "plein rond", titre: "Envoyer le message", off })}</div>
    <p class="ju-aide">Tous les joueurs connectés le voient, signé « [Tour] ».${n > 90 ? ` ${n}/120` : ""}</p>
    <div class="actions">${btn("ju-simple", "Qui joue ?", { icone: "users", d: { a: "joueurs" }, off })}${btn("ju-simple", "Enregistrer le monde", { icone: "hard-drive", d: { a: "sauver" }, off })}</div>
    <div class="jn-reglage"><p>Heure du jeu</p><div class="ju-boutons quatre">${HEURES.map(([v, nom]) => btn("ju-jeu", nom, { d: { a: "heure", v }, off })).join("")}</div></div>
    <div class="jn-reglage"><p>Météo du jeu</p><div class="ju-boutons">${METEOS.map(([v, nom]) => btn("ju-jeu", nom, { d: { a: "meteo", v }, off })).join("")}</div></div>
    <p class="note-fine">${ic("lock")}L'heure et la météo changent la partie de tout le monde : elles demandent ton code.</p>`);
}
function ongletServeur(vue, l) {
  const mc = l.find((s) => s.id === "minecraft" && s.local);
  return `<div class="jn-deux"><div class="ju-col">${l.map((s) => carteServeur(vue, s)).join("")}</div><div class="ju-col">${mc ? commandes(vue, mc) : ailleurs(l)}</div></div>`;
}
function ailleurs(l) {
  const loin = l.find((s) => s.id === "minecraft");
  return `<section class="carte bloc" data-cle="ju-ailleurs"><h2 class="bloc-titre">${ic("info")}Ce qui marche ici</h2>
    <p class="texte">${loin ? `Ton serveur Minecraft est sur ${NOM(loin.noeud)}. D'ici, tu vois ses joueurs et son adresse, et tu peux le démarrer, l'arrêter et lire son journal.` : "Les commandes, la liste blanche, le temps de jeu, les archives et l'arrêt automatique sont faits pour l'app Minecraft Java."}</p>
    <p class="texte">${loin ? "Les commandes dans le jeu, la liste blanche, le temps de jeu, les archives et l'arrêt automatique demandent qu'il soit installé sur la tour elle-même." : "Les autres serveurs se règlent dans leur propre page ou leur fiche."}</p></section>`;
}

// ------------------------------------------------------------------------------------------------ joueurs
function ongletJoueurs(vue, mc) {
  const lb = objet(vue.d.liste_blanche), noms = pseudos(lb.noms), off = !mc?.local || mc.etat !== "actif", per = PERIODES.some(([p]) => p === vue.donnees.juPeriode) ? vue.donnees.juPeriode : "j7";
  const l = temps(vue.d.temps), top = classement(l, per);
  return `<div class="jn-deux"><div class="ju-col">
    ${mc ? bloc("connectes", "users", "Connectés", mc.noms.length ? `<ul class="ju-noms">${mc.noms.map((n) => `<li data-cle="ju-c-${n}"><i class="voyant ok"></i><b>${esc(n)}</b>${mc.local ? btn("ju-expulser", "Expulser", { classe: "discret danger-texte", d: { j: n }, off }) : ""}</li>`).join("")}</ul>`
      : `<p class="texte">${mc.en_ligne && mc.joueurs ? "Le serveur ne donne pas leurs noms." : phraseJoueurs(mc) || "Le serveur est arrêté."}</p>`, mc.en_ligne ? `<span class="jn-compte">${mc.joueurs}/${mc.max}</span>` : "") : ""}
    ${bloc("temps", "trophy", "Temps de jeu", `${segments("ju-periode", PERIODES, per, "Période")}
      ${top || `<p class="texte">${mc && !mc.local ? "Compté seulement pour un serveur installé sur la tour." : l.length ? "Personne n'a joué sur cette période." : "Le temps de jeu se compte tout seul, dès que quelqu'un se connecte."}</p>`}
      ${l.length ? `<p class="note-fine">${ic("clock")}Dernière connexion : ${l.slice().sort((a, b) => b.vu - a.vu).slice(0, 3).map((x) => `<b>${esc(x.nom)}</b> ${esc(ilYA(x.vu, vue.d.heure))}`).join(", ")}.</p>` : ""}
      <p class="note-fine">${ic("info")}Compté à la minute près. Au-delà de 12 joueurs en même temps, le serveur n'en nomme que 12.</p>`)}</div>
    <div class="ju-col">${mc?.local ? bloc("liste", "shield-check", "Liste blanche", `
      ${option("Seuls ces joueurs peuvent entrer", lb.active ? "Allumée : les autres sont refusés." : "Éteinte : toute personne qui a l'adresse peut entrer.", interrupteur("ju-liste-activer", lb.active === true, {}, "Seuls ces joueurs peuvent entrer"))}
      <div class="ju-saisie">${champ("juJoueur", vue.donnees.juJoueur || "", { placeholder: "Pseudo Minecraft", max: 16, label: "Pseudo à ajouter", entree: "ju-liste-ajouter" })}${btn("ju-liste-ajouter", "", { icone: "plus", classe: "plein rond", titre: "Ajouter à la liste blanche", off })}</div>
      ${noms.length ? `<ul class="ju-noms">${noms.map((n) => `<li data-cle="ju-l-${n}">${ic("shield-check")}<b>${esc(n)}</b>${btn("ju-liste-retirer", "", { icone: "x", classe: "rond discret", d: { j: n }, titre: `Retirer ${n}`, off })}</li>`).join("")}</ul>` : `<p class="texte">Personne pour l'instant. Ajoute tes amis avant de l'allumer.</p>`}
      <p class="note-fine">${ic("lock")}${off ? "Démarre le serveur pour la modifier : c'est lui qui la tient." : "Chaque changement demande ton code."}</p>`, `<span class="jn-compte">${noms.length}</span>`) : ailleurs(mc ? [mc] : [])}</div></div>`;
}

// ------------------------------------------------------------------------------------------------ mondes
function ongletMondes(vue, mc) {
  if (!mc?.local) return `<div class="jn-une">${ailleurs(mc ? [mc] : [])}</div>`;
  const m = objet(vue.d.mondes), r = objet(vue.d.reglages?.mondes), l = liste(m.archives).filter((a) => a && typeof a.nom === "string"), c = objet(vue.d.choix), t = m.en_cours === true || Boolean(tachePour("minecraft", mc.noeud));
  const der = m.derniere, ref = m.maj_refusee;
  return `<div class="jn-deux"><div class="ju-col">${ref ? `<section class="bandeau warn" data-cle="ju-refus">${ic("triangle-alert")}${esc(ref.texte)}<div class="actions">${btn("ju-passer", ref.reglages ? "Changer quand même, sans archive" : "Mettre à jour sans archive", { icone: "download", off: t })}</div></section>` : ""}
    ${bloc("archives", "archive", "Archives", `
      <div class="actions">${btn("ju-archiver", t ? "En cours…" : "Archiver maintenant", { icone: t ? "loader-circle" : "archive", classe: "plein", off: t })}</div>
      ${m.save_off === true ? `<p class="bandeau warn">${ic("triangle-alert")}Le serveur n'enregistre plus le monde tout seul : la tour essaie de remettre l'enregistrement automatique. Si ça dure, redémarre le serveur.</p>` : ""}
      ${der ? `<p class="ju-aide ${der.ok ? "" : "rate"}">Dernière, ${esc(quand(der.t))} : ${esc(der.texte)}</p>` : ""}
      ${l.length ? `<ul class="ju-archives">${l.slice(0, 20).map((a) => `<li data-cle="ju-m-${entier(a.t)}">${ic("package")}<span><b>${esc(quand(a.t))}</b><small>${RAISONS[a.raison] || ""}</small></span><em>${octets(a.octets)}</em></li>`).join("")}</ul>` : `<p class="texte">Aucune archive pour l'instant.</p>`}
      <p class="note-fine">${ic("info")}Pendant l'archive, on peut continuer à jouer. La tour vérifie d'abord qu'il y a la place.</p>`, l.length ? `<span class="jn-compte">${octets(l.reduce((n, a) => n + entier(a.octets), 0))}</span>` : "")}</div>
    <div class="ju-col">${bloc("programme", "clock", "Toutes seules", `
      ${option("Archiver le monde régulièrement", m.prochaine ? `Prochaine : ${esc(quand(m.prochaine))}.` : "", interrupteur("ju-basculer", r.actif === true, { b: "mondes", k: "actif" }, "Archiver le monde régulièrement"))}
      ${r.actif ? `${segments("ju-choix", [["jour", "Chaque jour"], ["semaine", "Chaque semaine"]], r.frequence, "Fréquence", ' data-b="mondes" data-k="frequence"')}
        ${r.frequence === "semaine" ? joursHtml("ju-jour-monde", [r.jour], "Jour de l'archive") : ""}${heureHtml(vue, "mondes", r.heure, "Heure de l'archive")}` : ""}
      <div class="jn-reglage"><p>Archives gardées</p>${segments("ju-choix", liste(c.garder).map((x) => [entier(x), entier(x)]), r.garder, "Archives gardées", ' data-b="mondes" data-k="garder"')}</div>
      ${r.actif ? option("Archiver avant de mettre à jour Minecraft", "Si l'archive échoue, la mise à jour attend.", interrupteur("ju-basculer", r.avant_maj === true, { b: "mondes", k: "avant_maj" }, "Archiver avant de mettre à jour Minecraft")) : ""}`)}
    ${bloc("ou", "folder", "Où sont-elles ?", `<p class="texte">Sur la tour, dans <code class="ju-chemin">${esc(String(m.dossier || ""))}</code></p>
      <p class="texte">Ce sont des fichiers .tar.gz ordinaires. Il n'y a pas de bouton pour en remettre une en place : cela effacerait le monde actuel. Pour le faire à la main, arrête d'abord le serveur.</p>
      <p class="note-fine">${ic("triangle-alert")}Elles restent sur la tour, et la sauvegarde vers le PC ne les prend pas : pour une copie ailleurs, coche « données des apps » dans <a href="#/reglages/sauvegarde">Réglages › Sauvegarde</a>.</p>`)}</div></div>`;
}

// ------------------------------------------------------------------------------------------------ réglages
const joursHtml = (action, actifs, label) => `<div class="hz-jours" role="group" aria-label="${label}">${JOURS.map(([id, l, nom]) => `<button type="button" class="${actifs.includes(id) ? "actif" : ""}" aria-pressed="${actifs.includes(id)}" aria-label="${nom}" data-action="${action}" data-j="${id}">${l}</button>`).join("")}</div>`;
function heureHtml(vue, b, v, label) {
  const cle = `juHeure_${b}`, x = vue.donnees[cle] ?? v;
  return `<div class="ju-heure"><label class="qr-heure"><span>À</span><input class="champ" type="time" value="${esc(x)}" data-champ="${cle}" data-rendre aria-label="${label}"></label>${x !== v && RE_HEURE.test(x) ? btn("ju-heure", "Enregistrer", { icone: "check", classe: "plein", d: { b } }) : ""}</div>`;
}
/** L'arrêt automatique est allumé mais ne peut pas agir : dit sur les onglets Serveur et Réglages. */
const phraseRefus = (vue) => (typeof vue.d.arret_refus?.texte === "string" ? `<p class="bandeau" data-cle="ju-refus-arret">${ic("info")}<span><b>L'arrêt automatique n'agit pas</b> depuis ${esc(quand(vue.d.arret_refus.t).replace(/^aujourd'hui à /, ""))}. ${esc(vue.d.arret_refus.texte)}</span></p>` : "");
function carteVersion(vue, m) {
  const v = objet(vue.d.version), reglee = String(v.reglee || "LATEST"), actuelle = /^\d{1,2}(\.\d{1,3}){1,2}$/.test(v.actuelle || "") ? v.actuelle : "", t = Boolean(tachePour("minecraft", vue.d.serveurs?.find((s) => s?.id === "minecraft" && s.local)?.noeud));
  return bloc("version", "tag", "Version de Minecraft", `
    ${v.figee ? `<p class="texte">Figée sur <b>${esc(reglee)}</b> : elle ne change que si tu la changes dans la <a href="#/apps/minecraft">fiche de l'app</a>. Le monde est archivé avant.</p>`
      : `<p class="bandeau warn">${ic("triangle-alert")}Minecraft est réglé sur ${esc(reglee)} : à chaque démarrage, le serveur peut passer à une version plus récente et convertir le monde, sans retour possible.</p>
      <p class="texte">Le réveil et le redémarrage à heure fixe ajoutent des démarrages. Pour les allumer, fige la version, ou fais archiver le monde avant chacun.</p>
      <div class="actions">${btn("ju-figer", actuelle ? `Figer sur ${actuelle}` : "Figer la version", { icone: "lock", classe: "plein", d: { v: actuelle }, off: !actuelle || t })}</div>
      ${actuelle ? "" : `<p class="ju-aide">${vue.d.serveurs?.some((s) => s?.id === "minecraft" && s.local && s.en_ligne) ? "Le serveur n'annonce pas un numéro de version clair" : "Démarre le serveur pour lire sa version, ou"} ${vue.d.serveurs?.some((s) => s?.id === "minecraft" && s.local && s.en_ligne) ? ": " : ""}choisis-la toi-même dans les <a href="#/apps/minecraft">réglages de l'app</a>.</p>`}`}
    ${option("Archiver le monde avant chaque démarrage automatique", "Avant un réveil ou un redémarrage à heure fixe. Si l'archive échoue, il n'a pas lieu. Chaque réveil fait alors une archive complète du monde : 6 par jour au plus.", interrupteur("ju-basculer", m.avant_demarrage === true, { b: "mondes", k: "avant_demarrage" }, "Archiver le monde avant chaque démarrage automatique"))}`);
}
function ongletReglages(vue, mc) {
  const r = objet(vue.d.reglages), a = objet(r.arret_vide), v = objet(r.reveil), d = objet(r.redemarrage), al = objet(r.alertes), ec = objet(vue.d.ecoute), c = objet(vue.d.choix);
  const alertes = bloc("alertes", "bell", "Alertes", `
    ${option("Le serveur plante ou redémarre en boucle", "Remplace l'alerte ordinaire « Application en panne » pour les serveurs de jeu.", interrupteur("ju-basculer", al.plantage === true, { b: "alertes", k: "plantage" }, "Le serveur plante ou redémarre en boucle"))}
    ${mc?.local ? option("Le serveur rame", "Quand il écrit lui-même qu'il n'arrive plus à suivre. Une par heure au plus.", interrupteur("ju-basculer", al.lenteur === true, { b: "alertes", k: "lenteur" }, "Le serveur rame")) : ""}
    <p class="note-fine">${ic("info")}Vers ton téléphone si Discord ou ntfy est réglé (<a href="#/reglages/notifications">Notifications</a>).</p>`);
  if (!mc?.local) return `<div class="jn-deux">${ailleurs(mc ? [mc] : [])}${alertes}</div>`;
  const re = objet(vue.d.reveils), saute = vue.d.redem_saute;
  return `<div class="jn-deux"><div class="ju-col">${bloc("vide", "moon", "Arrêt quand c'est vide", `
      ${option("Arrêter le serveur quand personne ne joue", "Il libère le processeur et la mémoire de la tour. Le monde est enregistré avant.", interrupteur("ju-basculer", a.actif === true, { b: "arret_vide", k: "actif" }, "Arrêter le serveur quand personne ne joue"))}
      ${phraseRefus(vue)}
      ${a.actif ? `<div class="jn-reglage"><p>Après</p>${segments("ju-choix", liste(c.minutes).map((x) => [entier(x), minutes(entier(x))]), a.minutes, "Durée sans joueur", ' data-b="arret_vide" data-k="minutes"')}</div>` : ""}`)}
    ${bloc("reveil", "zap", "Réveil", `
      ${option("Une connexion le réveille", "La tour garde la porte pendant que le serveur dort. Le joueur lit « Serveur en veille », attend une minute ou deux, puis revient.", interrupteur("ju-basculer", v.actif === true, { b: "reveil", k: "actif" }, "Une connexion le réveille"))}
      ${v.actif ? option("Seulement les joueurs de la liste blanche", "Le pseudo qui réveille est déclaré, pas prouvé : ça filtre les curieux, pas quelqu'un de décidé qui donne un pseudo de la liste. Pour entrer dans le jeu, le vrai serveur vérifie ensuite le compte.", interrupteur("ju-basculer", v.liste_blanche === true, { b: "reveil", k: "liste_blanche" }, "Seulement les joueurs de la liste blanche")) : ""}
      ${v.actif ? option("Aussi depuis Internet", "Sans cette case, seuls les appareils du même réseau que la tour et Tailscale peuvent le réveiller. Un tunnel installé sur la tour (cloudflared, WireGuard…) compte comme Internet.", interrupteur("ju-basculer", v.internet === true, { b: "reveil", k: "internet" }, "Aussi depuis Internet")) : ""}
      ${v.actif && v.internet ? `<p class="bandeau warn">${ic("triangle-alert")}N'importe qui sur Internet peut réveiller ton serveur, ${entier(re.max)} fois par jour au plus, par ta box ou par un tunnel.</p>` : ""}
      ${v.actif ? `<p class="ju-aide">Réveils des dernières 24 heures : ${entier(re.n)} sur ${entier(re.max)}.${entier(re.pause_fin) ? ` En pause jusqu'à ${esc(quand(re.pause_fin))} : personne n'est entré après ${entier(re.rien) > 1 ? `les ${entier(re.rien)} derniers réveils` : "le dernier réveil"}.` : ""}</p>` : ""}
      ${v.actif && v.liste_blanche && !pseudos(vue.d.liste_blanche?.noms).length ? `<p class="bandeau warn">${ic("triangle-alert")}La liste blanche est vide : personne ne peut le réveiller. <a href="#/jeux/joueurs">Ajoute un joueur</a>.</p>` : ""}
      ${v.actif && !a.actif ? `<p class="bandeau">${ic("info")}Il ne sert qu'après un arrêt « quand c'est vide » : allume-le aussi.</p>` : ""}
      ${typeof ec.erreur === "string" ? `<p class="bandeau warn">${ic("triangle-alert")}${esc(ec.erreur)}</p>` : ""}
      <p class="note-fine">${ic("info")}Jamais après un arrêt à la main, ni pendant ses heures de fermeture. Pendant qu'il dort, démarre-le depuis YDZ, pas depuis un autre outil Docker.</p>
      <p class="note-fine">${ic("mic")}Avec Siri : « démarre le serveur Minecraft », si tu coches « Serveur Minecraft » dans un <a href="#/reglages/raccourcis-siri">raccourci</a>.</p>`)}</div>
    <div class="ju-col">${carteVersion(vue, objet(r.mondes))}${bloc("redemarrage", "rotate-cw", "Redémarrage", `
      ${option("Redémarrer à heure fixe", vue.d.redemarrage_prochain ? `Prochain : ${esc(quand(vue.d.redemarrage_prochain))}.` : "Un serveur moddé se porte mieux avec un redémarrage par jour.", interrupteur("ju-basculer", d.actif === true, { b: "redemarrage", k: "actif" }, "Redémarrer à heure fixe"))}
      ${d.actif ? `${heureHtml(vue, "redemarrage", d.heure, "Heure du redémarrage")}${joursHtml("ju-jour", liste(d.jours), "Jours du redémarrage")}` : ""}
      ${d.actif && typeof saute?.texte === "string" ? `<p class="bandeau">${ic("info")}${esc(saute.texte)}</p>` : ""}
      <p class="note-fine">${ic("info")}Annoncé dans le jeu 5 minutes puis 1 minute avant, monde enregistré, puis redémarré, même si quelqu'un joue. Sauté si les annonces n'ont pas pu être faites, ou si le serveur vient de démarrer. S'il est arrêté, il le reste.</p>`)}${alertes}</div></div>`;
}

// ------------------------------------------------------------------------------------------------ journal
const RE_JOUEURS = /\bjoined the game\b|\bleft the game\b|\blogged in with entity id\b|\blost connection\b|\bissued server command\b|: (?:\[Not Secure\] )?<[A-Za-z0-9_]{1,16}> /;
const RE_ERREURS = /\b(?:WARN|ERROR|FATAL|SEVERE)\b|\bException\b|Can't keep up/;
export const filtrer = (l, f) => liste(l).filter((x) => typeof x === "string" && (f === "joueurs" ? RE_JOUEURS.test(x) : f === "erreurs" ? RE_ERREURS.test(x) : true));
function ongletJournal(vue, l) {
  const d = vue.donnees, s = l.find((x) => x.id === d.juJournalDe) || l.find((x) => x.id === "minecraft") || l[0], f = d.juFiltre || "tout", lu = filtrer(vue.lignes, f);
  return `<div class="jn-une ju-large">${bloc("journal", "scroll-text", `Journal de ${esc(s.nom)}`, `
    ${l.length > 1 ? `<div class="ju-qui">${segments("ju-journal-de", l.map((x) => [x.id, esc(x.nom)]), s.id, "Serveur")}</div>` : ""}
    ${segments("ju-filtre", [["tout", "Tout"], ["joueurs", "Joueurs"], ["erreurs", "Erreurs"]], f, "Filtre")}
    ${!vue.lignes ? `<div class="qr-vide"><span class="rc-ic">${ic("scroll-text")}</span><p><b>${vue.journalErreur ? esc(vue.journalErreur) : "Le journal demande ton code."}</b><br>Il peut contenir des adresses et des conversations.</p></div>`
      : lu.length ? `<pre class="journal ju-journal" id="ju-journal" tabindex="0">${lu.map((x) => `<span class="${RE_ERREURS.test(x) ? "e" : RE_JOUEURS.test(x) ? "j" : ""}">${esc(x)}</span>`).join("\n")}</pre>` : `<p class="texte">Rien de ce genre dans les dernières lignes.</p>`}
    <div class="actions">${btn("ju-lire", vue.lignes ? "Relire" : "Lire le journal", { icone: vue.lignes ? "refresh-cw" : "lock-open", classe: vue.lignes ? "" : "plein" })}</div>
    ${vue.lignes && !session.auth.local ? option("Suivre pendant 5 minutes", "Relu toutes les 15 secondes, pour ménager la 4G.", interrupteur("ju-suivre", vue.suivre > Date.now(), {}, "Suivre pendant 5 minutes")) : ""}`)}</div>`;
}

const RENDUS = { serveur: ongletServeur, joueurs: (v, l) => ongletJoueurs(v, l.find((s) => s.id === "minecraft")), mondes: (v, l) => ongletMondes(v, l.find((s) => s.id === "minecraft")), reglages: (v, l) => ongletReglages(v, l.find((s) => s.id === "minecraft")), journal: ongletJournal };
let minuterie = null;
const vue = {
  donnees: {}, d: null, luA: 0, erreur: "", lignes: null, journalErreur: "", suivre: 0,
  rendu(args) {
    const o = RENDUS[args[0]] ? args[0] : "serveur", l = liste(this.d?.serveurs).map(serveur).filter(Boolean);
    const tete = entete('<span class="large-seul">Serveurs de jeu</span><span class="etroit-seul">Jeux</span>', { retour: "#/apps" });
    if (!this.d) return `${tete}${this.erreur ? vide("gamepad-2", "Page indisponible", esc(this.erreur)) : `<div class="attente">${ic("loader-circle", "tourne")}</div>`}`;
    if (!l.length) return `${tete}${vide("gamepad-2", "Aucun serveur de jeu", "Installe Minecraft, Crafty ou Luanti : ses joueurs, son adresse et ses réglages s'afficheront ici.", `<a class="btn plein" href="#/apps">${ic("layout-grid")}<span>Voir le catalogue</span></a>`)}`;
    return `${tete}<nav class="jn-onglets" aria-label="Serveurs de jeu">${ONGLETS.map(([id, nom, icone]) => `<a href="#/jeux/${id}" class="${id === o ? "actif" : ""}"${id === o ? ' aria-current="page"' : ""}>${ic(icone)}<span>${nom}</span></a>`).join("")}</nav>${RENDUS[o](this, l)}`;
  },
  async charger() {
    if (this.d && Date.now() - this.luA < RELIRE_MS) return;
    this.luA = Date.now();
    try { this.d = await lire("/api/jeux"); this.erreur = ""; } catch (e) { this.erreur = e.message || "Lecture impossible."; }
  },
  sortir() { Object.assign(this, { donnees: {}, d: null, luA: 0, lignes: null, journalErreur: "", suivre: 0 }); clearTimeout(minuterie); },
  async envoyer(corps) {
    const r = await agir("/api/jeux", corps);
    this.d = r; this.luA = Date.now();
    if (corps.action !== "regler") toast(typeof r.texte === "string" ? r.texte.slice(0, 400) : "C'est fait.", "ok");
    rendre();
    return r;
  },
  regler(b, k, v) { return this.envoyer({ action: "regler", [b]: { [k]: v } }); },
  async lireJournal(n) {
    const l = liste(this.d?.serveurs).map(serveur).filter(Boolean), s = l.find((x) => x.id === this.donnees.juJournalDe) || l.find((x) => x.id === "minecraft") || l[0];
    if (!s) return;
    const r = await lire(`/api/apps/${s.id}/journal?noeud=${encodeURIComponent(s.noeud)}&lignes=${n}`);
    this.lignes = liste(r.lignes).slice(-200);
    this.journalErreur = "";
    const p = document.getElementById("ju-journal"), enBas = !p || p.scrollTop + p.clientHeight >= p.scrollHeight - 40;
    rendre();
    if (enBas) setTimeout(() => { const q = document.getElementById("ju-journal"); if (q) q.scrollTop = q.scrollHeight; }, 40);
  },
  actions: {
    "ju-copier"({ a }) { return copier(a, "Adresse copiée."); },
    async "ju-montrer"() { await agir("/api/ecran-vivant", { action: "tele", commande: "page", page: "jeux" }); toast("L'écran de la tour montre comment rejoindre.", "ok"); },
    async "ju-app"({ id, noeud, v }) {
      if (!["demarrer", "arreter", "redemarrer", "reprendre"].includes(v)) return;
      const s = liste(this.d?.serveurs).map(serveur).find((x) => x?.id === id && x.noeud === noeud);
      if (v !== "demarrer" && v !== "reprendre" && s?.joueurs && !(await confirmer({ titre: `${v === "arreter" ? "Arrêter" : "Redémarrer"} ${s.nom} ?`, texte: `${s.joueurs} joueur${s.joueurs > 1 ? "s seront déconnectés" : " sera déconnecté"}. Le monde est enregistré avant.`, libelle: v === "arreter" ? "Arrêter" : "Redémarrer" }))) return;
      const r = await agir(`/api/apps/${encodeURIComponent(id)}/${v}`, { noeud });
      if (r.tache && S.etat && !S.etat.taches.some((t) => t.id === r.tache.id)) S.etat.taches.unshift(r.tache);
      this.luA = 0;
    },
    async "ju-dire"() {
      const t = String(this.donnees.juMessage || "").trim();
      if (!t) { toast("Écris le message à envoyer.", "erreur"); return; }
      await this.envoyer({ action: "dire", texte: t });
      this.donnees.juMessage = "";
    },
    async "ju-simple"({ a }) { if (a === "joueurs" || a === "sauver") await this.envoyer({ action: a }); },
    async "ju-jeu"({ a, v }) { if ((a === "heure" ? HEURES : METEOS).some(([x]) => x === v)) await this.envoyer({ action: a === "heure" ? "heure" : "meteo", valeur: v }); },
    async "ju-expulser"({ j }) {
      if (await confirmer({ titre: `Expulser ${j} ?`, texte: `La déconnexion est immédiate.${this.d?.liste_blanche?.active ? "" : " Sans liste blanche, rien n'empêche de revenir."}`, libelle: "Expulser", danger: true })) { await this.envoyer({ action: "expulser", joueur: j }); this.luA = 0; }
    },
    async "ju-liste-ajouter"() {
      const j = String(this.donnees.juJoueur || "").trim();
      if (!pseudoValide(j)) { toast("Un pseudo Minecraft a 3 à 16 lettres, chiffres ou « _ ».", "erreur"); return; }
      await this.envoyer({ action: "liste_ajouter", joueur: j });
      this.donnees.juJoueur = "";
      this.luA = 0;
    },
    async "ju-liste-retirer"({ j }) { if (await confirmer({ titre: `Retirer ${j} ?`, texte: "Quand la liste est allumée, ce pseudo ne pourra plus entrer.", libelle: "Retirer" })) { await this.envoyer({ action: "liste_retirer", joueur: j }); this.luA = 0; } },
    async "ju-liste-activer"() { await this.envoyer({ action: "liste_activer", actif: this.d?.liste_blanche?.active !== true }); this.luA = 0; },
    "ju-periode"({ v }) { this.donnees.juPeriode = v; },
    async "ju-archiver"() { await this.envoyer({ action: "monde_archiver" }); this.luA = 0; },
    async "ju-passer"() {
      const s = liste(this.d?.serveurs).find((x) => x?.id === "minecraft" && x.local);
      const reglages = this.d?.mondes?.maj_refusee?.reglages;
      if (s && reglages) {
        if (!(await confirmer({ titre: "Changer sans archive ?", texte: `Minecraft passera à ${Object.values(reglages).join(", ")}. Le monde peut être converti : sans archive, pas de retour possible.`, libelle: "Changer quand même", danger: true }))) return;
        await agir("/api/apps/minecraft/reglages", { noeud: s.noeud, reglages, sans_archive: true });
        toast("Changement lancé, sans archive du monde.");
        this.luA = 0;
        return;
      }
      if (!s || !(await confirmer({ titre: "Mettre à jour sans archive ?", texte: "Une nouvelle version peut convertir le monde : sans archive, pas de retour possible.", libelle: "Mettre à jour quand même", danger: true }))) return;
      await agir("/api/apps/minecraft/mettre-a-jour", { noeud: s.noeud, sans_archive: true });
      toast("Mise à jour lancée, sans archive du monde.");
      this.luA = 0;
    },
    async "ju-figer"({ v }) {
      if (!v || !(await confirmer({ titre: `Figer sur ${v} ?`, texte: "Le monde est archivé, puis le serveur redémarre avec ce réglage : les joueurs connectés seront déconnectés un moment.", libelle: "Figer" }))) return;
      await this.envoyer({ action: "figer", version: v });
      this.luA = 0;
    },
    async "ju-basculer"({ b, k }) {
      if (b === "reveil" && k === "internet" && this.d?.reglages?.reveil?.internet !== true
        && !(await confirmer({ titre: "Réveil depuis Internet ?", texte: "N'importe qui pourra alors réveiller ton serveur depuis Internet : le pseudo annoncé n'est pas vérifié à ce moment-là.", libelle: "Autoriser", danger: true }))) return;
      await this.regler(b, k, this.d?.reglages?.[b]?.[k] !== true);
    },
    async "ju-choix"({ b, k, v }) { await this.regler(b, k, k === "frequence" ? v : Number(v)); },
    async "ju-heure"({ b }) { const h = this.donnees[`juHeure_${b}`]; if (RE_HEURE.test(h || "")) { await this.regler(b, "heure", h); delete this.donnees[`juHeure_${b}`]; } },
    async "ju-jour"({ j }) {
      const l = liste(this.d?.reglages?.redemarrage?.jours), n = l.includes(j) ? l.filter((x) => x !== j) : JOURS.map((x) => x[0]).filter((x) => x === j || l.includes(x));
      if (!n.length) { toast("Garde au moins un jour, ou éteins le redémarrage.", "erreur"); return; }
      await this.regler("redemarrage", "jours", n);
    },
    async "ju-jour-monde"({ j }) { await this.regler("mondes", "jour", j); },
    "ju-journal-de"({ v }) { this.donnees.juJournalDe = v; this.lignes = null; this.suivre = 0; },
    "ju-filtre"({ v }) { this.donnees.juFiltre = v; },
    async "ju-lire"() { try { await this.lireJournal(200); } catch (e) { if (e.code !== "annule") this.journalErreur = e.message; } },
    "ju-suivre"() {
      this.suivre = this.suivre > Date.now() ? 0 : Date.now() + SUIVRE_MS;
      const encore = async () => {
        clearTimeout(minuterie);
        if (this.suivre < Date.now() || S.route.vue !== "jeux" || S.route.args[0] !== "journal" || !session.auth.connecte && !session.demo) { this.suivre = 0; rendre(); return; }
        if (!document.hidden) { try { await this.lireJournal(80); } catch (e) { this.suivre = 0; toast(e.message, "erreur"); rendre(); return; } }
        minuterie = setTimeout(encore, RELIRE_MS);
      };
      if (this.suivre) minuterie = setTimeout(encore, RELIRE_MS); else clearTimeout(minuterie);
    },
  },
};
export default vue;

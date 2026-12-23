// Serveurs de jeu (1.0.70) : l'état reçu, revérifié, et la page « Serveurs de jeu » de l'écran de la tour.
//
// Contrat : ydz/jeux.py. L'état envoyé toutes les 2 s ne porte qu'une révision et les identifiants des serveurs (bloc « jeux ») ; la page de
// l'écran lit GET /api/jeux quand elle s'affiche, puis seulement quand la révision change. Pseudos, version et message d'accueil viennent du jeu : ils
// sont HOSTILES. Le démon les nettoie ; ici, tout passe par esc(), et un pseudo qui n'en a pas la forme n'est pas montré.
import { esc, ic } from "./outils.js";
import { S, btn, rendre } from "./noyau.js";
import { lire } from "./api.js";

const RE_PSEUDO = /^[A-Za-z0-9_]{3,16}$/;
const RE_ADRESSE = /^[A-Za-z0-9.-]{1,120}(:\d{1,5})?$/;
export const ETATS = { actif: ["ok", "En marche"], partiel: ["warn", "Partiel"], arrete: ["off", "Arrêté"], suspendue: ["warn", "Suspendu"], erreur: ["crit", "En erreur"] };
export const GENRES_ADRESSE = { maison: ["À la maison", "house"], nom: ["À la maison, par son nom", "network"], tailscale: ["De partout, avec Tailscale", "shield-check"], internet: ["Par Internet", "globe"] };
const JEU = { java: "Minecraft Java", bedrock: "Minecraft Bedrock", crafty: "Crafty", luanti: "Luanti" };

export const entier = (v) => (Number.isSafeInteger(v) && v >= 0 ? v : 0);
export const liste = (v) => (Array.isArray(v) ? v : []);
export const pseudos = (l) => liste(l).filter((x) => typeof x === "string" && RE_PSEUDO.test(x)).slice(0, 100);
export const pseudoValide = (v) => RE_PSEUDO.test(v);
const texte = (v, n) => (typeof v === "string" ? v.slice(0, n) : "");

/** Un serveur, revérifié champ par champ. */
export function serveur(x) {
  if (!x || typeof x !== "object" || !/^[a-z0-9-]{1,31}$/.test(x.id || "")) return null;
  return {
    id: x.id, nom: texte(x.nom, 40) || x.id, icone: /^[a-z0-9-]{1,30}$/.test(x.icone || "") ? x.icone : "gamepad-2", genre: Object.hasOwn(JEU, x.genre) ? x.genre : "java",
    noeud: texte(x.noeud, 32), local: x.local === true, etat: Object.hasOwn(ETATS, x.etat) ? x.etat : "erreur", fermee: x.fermee === true,
    type: texte(x.type, 20), version: texte(x.version, 40), motd: texte(x.motd, 120), en_ligne: x.en_ligne === true, compte: x.en_ligne !== null && x.en_ligne !== undefined,
    joueurs: entier(x.joueurs), max: entier(x.max), noms: pseudos(x.noms),
    adresses: liste(x.adresses).filter((a) => a && Object.hasOwn(GENRES_ADRESSE, a.genre) && RE_ADRESSE.test(a.adresse || "")).slice(0, 5),
  };
}
/** Une adresse à taper : sa taille suit sa longueur, pour tenir en entier sur une ligne tant que c'est lisible. */
export const adresse = (a) => `<code class="ju-taper" style="--n:${a.length}">${esc(a)}</code>`;
export const jeuDe = (s) => JEU[s.genre];
export const temps = (l) => liste(l).filter((x) => x && RE_PSEUDO.test(x.nom || "")).slice(0, 64)
  .map((x) => ({ nom: x.nom, aujourdhui: entier(x.aujourdhui), j7: entier(x.j7), mois: entier(x.mois), total: entier(x.total), vu: entier(x.vu) }));

let lu = null, lecture = false, apres = 0;                  // dernière réponse de /api/jeux ; lecture en cours ; pas de relecture avant
/** Ce que montre la page de l'écran : null sans serveur de jeu (ou en mode Invités), false tant que rien n'est lu. */
export function jeux(e = S.etat) {
  const r = e?.jeux?.r;
  if (typeof r !== "string") { lu = null; return null; }
  if (lu?.revision !== r && !lecture && Date.now() >= apres) {
    lecture = true;
    apres = Date.now() + 2000;                              // la réponse peut être en avance sur l'état : jamais en boucle
    lire("/api/jeux").then((x) => { if (S.etat?.jeux) lu = x; }, () => { apres = Date.now() + 10000; }).finally(() => { lecture = false; rendre(); });
  }
  if (!lu) return false;
  const l = liste(lu.serveurs).map(serveur).filter(Boolean);
  return l.length ? { serveurs: l, veille: Boolean(lu.arret_auto), ecoute: lu.ecoute?.active === true, classement: temps(lu.temps) } : null;
}

/** « 3 h 20 », « 45 min », « moins d'une minute ». */
export function dureeJeu(s) {
  const m = Math.floor(s / 60);
  return m < 1 ? "< 1 min" : m < 60 ? `${m} min` : `${Math.floor(m / 60).toLocaleString("fr-FR")} h${m % 60 ? ` ${String(m % 60).padStart(2, "0")}` : ""}`;
}
/** Version et type : « NeoForge 1.21.1 » (le serveur dit souvent déjà son type). */
export function versionJeu(s) {
  if (!s.version) return s.type || "";
  return s.type && !s.version.toLowerCase().includes(s.type.toLowerCase()) && !/[a-z]/i.test(s.version) ? `${s.type} ${s.version}` : s.version;
}
export function phraseJoueurs(s) {
  if (!["actif", "partiel"].includes(s.etat)) return "";
  if (!s.compte) return "";
  return s.en_ligne ? (s.joueurs ? `${s.joueurs} joueur${s.joueurs > 1 ? "s" : ""} sur ${s.max}` : "Personne pour l'instant") : "Il démarre…";
}
/** Le classement : une barre par joueur, sur la durée du premier. */
export function classement(l, periode, max = 64) {
  const t = l.filter((x) => x[periode] > 0).sort((a, b) => b[periode] - a[periode]).slice(0, max), haut = Math.max(1, t[0]?.[periode] || 0);
  return t.length ? `<ol class="ju-temps">${t.map((x, i) => `<li data-cle="ju-t-${x.nom}"><span class="ju-rang${i < 3 ? ` r${i + 1}` : ""}">${i + 1}</span><b>${esc(x.nom)}</b><em>${dureeJeu(x[periode])}</em><i style="width:${((x[periode] / haut) * 100).toFixed(1)}%"></i></li>`).join("")}</ol>` : "";
}

// ------------------------------------------------------------------------------------------------ écran de la tour
/** Page « Serveurs de jeu » de l'écran : comment rejoindre, qui joue, le classement de la semaine. */
export function pageJeux(e) {
  const j = jeux(e);
  const tete = (droite = "") => `<header>${btn("jn-ecran-retour", "Accueil", { icone: "chevron-left", classe: "discret" })}<h1>${j && j.serveurs.length === 1 ? "Comment rejoindre" : "Serveurs de jeu"}</h1>${droite}</header>`;
  if (j === false) return `<section class="jn-ecran ju-ecran" data-cle="p-jeux">${tete()}<div class="attente">${ic("loader-circle", "tourne")}</div></section>`;
  if (!j) return `<section class="jn-ecran ju-ecran" data-cle="p-jeux">${tete()}<div class="jn-vide">${ic("gamepad-2")}<p><b>Aucun serveur de jeu.</b><br>Installe Minecraft depuis la page Apps.</p></div></section>`;
  const [s, ...autres] = [...j.serveurs].sort((a, b) => (b.id === "minecraft") - (a.id === "minecraft")), [a, ...plus] = s.adresses;
  const [ton, nom] = s.id === "minecraft" && j.veille && s.etat === "arrete" ? ["off", j.ecoute ? "En veille : connecte-toi pour le réveiller" : "En veille"] : ETATS[s.etat];
  const top = classement(j.classement, "j7", 6);
  return `<section class="jn-ecran ju-ecran" data-cle="p-jeux">${tete(`<p></p><span class="pastille ${ton}"><i></i>${nom}</span>`)}
    <div class="ju-e-corps${top ? "" : " seul"}">
      <article class="carte ju-e-rejoindre"><p class="ju-e-jeu">${ic(s.icone)}<b>${jeuDe(s)}</b><span>${esc(versionJeu(s))}</span></p>
        ${a ? `<div class="ju-e-adresse"><small>Adresse à taper dans le jeu</small>${adresse(a.adresse)}</div>` : ""}
        ${plus.length ? `<dl class="ju-e-plus">${plus.slice(0, 3).map((x) => `<div><dt>${GENRES_ADRESSE[x.genre][0]}</dt><dd>${esc(x.adresse)}</dd></div>`).join("")}</dl>` : ""}
        <p class="ju-e-joueurs">${ic("users")}<span>${phraseJoueurs(s) || nom}${s.noms.length ? `<small>${s.noms.slice(0, 8).map(esc).join(", ")}${s.noms.length > 8 ? "…" : ""}</small>` : ""}</span></p>
        ${autres.length ? `<ul class="ju-e-autres">${autres.slice(0, 2).map((x) => `<li>${ic(x.icone)}<b>${esc(x.nom)}</b><span>${esc(x.adresses[0]?.adresse || "")}</span><em class="${ETATS[x.etat][0]}">${ETATS[x.etat][1]}</em></li>`).join("")}</ul>` : ""}
      </article>
      ${top ? `<article class="carte ju-e-top"><h2>${ic("trophy")}7 derniers jours</h2>${top}</article>` : ""}
    </div></section>`;
}

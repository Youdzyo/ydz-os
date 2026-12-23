// « Qui utilise le processeur » (1.0.62) : toucher « Processeur » sur la carte d'un Pi ouvre ce panneau.
//
// Contrat : GET /api/processus?noeud=<nom> (niveau « lecture » : écran de la tour, session PIN ; jamais l'espace visiteurs).
// Le démon ne calcule la liste QUE quand on la demande : ce panneau la relit toutes les 3 s tant qu'il est ouvert, puis
// s'arrête (fermeture, page cachée, veille de l'écran). Les noms viennent de la tour (nom court du programme, jamais sa
// ligne de commande) : tous passent par esc(). Les nombres sont revérifiés (fini, borné) avant d'être dessinés.
import { esc, ic } from "../outils.js";
import { S, NOM, noeud, ouvrir, enteteDialogue, btn, rendre } from "../noyau.js";
import { lire } from "../api.js";
import { boutonSuspendre, suspenduesDuNoeud, actionsProcesseur } from "./maitrise.js";      // 1.0.67

const RYTHME_MS = 3000;
const fini = (v) => typeof v === "number" && Number.isFinite(v);
const pctTxt = (v) => (fini(v) ? `${v < 10 ? v.toLocaleString("fr-FR", { maximumFractionDigits: 1 }) : Math.round(v)} %` : "–");
const largeur = (v) => (fini(v) ? Math.max(0, Math.min(100, v)) : 0);
const GENRES = {
  app: ["layout-grid", "App"],
  conteneur: ["box", "Conteneur"],
  ecran: ["monitor", "Écran de la tour"],
  ydz: ["server", "Service YDZ"],
  systeme: ["cpu", "Système"],
};
// A62-10 : « genre » vient d'un nœud : jamais une clé héritée d'Object (constructor, __proto__, toString…)
const genre = (g) => (typeof g === "string" && Object.hasOwn(GENRES, g) ? GENRES[g] : GENRES.systeme);

function barre(v, ton = "") {
  return `<span class="jauge ${ton}"><i style="width:${largeur(v).toFixed(1)}%"></i></span>`;
}

/** Une ligne de processus : nom court, à qui il appartient, sa part de la machine. */
function ligneProcessus(p) {
  const [icone, libelle] = genre(p.genre);
  const a_qui = p.genre === "app" && p.app_nom ? `App « ${esc(p.app_nom)} »` : p.genre === "conteneur" && p.conteneur ? `Conteneur ${esc(p.conteneur)}` : libelle;
  return `<li class="pr-ligne" data-genre="${esc(p.genre)}">
    <span class="pr-nom"><b>${esc(p.nom)}</b><small>${ic(icone)}${a_qui}</small></span>
    <span class="pr-val">${pctTxt(p.pct)}</span>
    ${barre(p.pct, p.pct >= 50 ? "warn" : "accent")}
  </li>`;
}

function rendu(d) {
  const n = noeud(d.nom);
  const r = d.r;
  const titre = `Qui utilise le processeur`;
  const sous = `${NOM(d.nom)} · relu toutes les 3 s`;
  let corps;
  if (d.erreur && !r) corps = `<p class="bandeau warn">${ic("triangle-alert")}${esc(d.erreur)}</p>`;
  else if (!r) corps = `<div class="attente">${ic("loader-circle", "tourne")}<p class="note-fine">Deux relevés à une demi-seconde d'écart…</p></div>`;
  else {
    const procs = Array.isArray(r.processus) ? r.processus.filter((p) => p && typeof p.nom === "string").slice(0, 8) : [];
    const cont = Array.isArray(r.conteneurs) ? r.conteneurs.filter((c) => c && typeof c.conteneur === "string" && fini(c.pct)).slice(0, 12) : [];
    const parts = Array.isArray(r.parts) ? r.parts.filter((p) => p && typeof p.nom === "string" && fini(p.pct)).slice(0, 6) : [];
    corps = `<section class="carte bloc pr-resume" data-cle="pr-resume">
        <div class="pr-total"><span class="pr-chiffre">${pctTxt(r.total_pct)}</span><span class="pr-sur">de la machine<small>${fini(r.coeurs) ? `${r.coeurs} cœurs` : ""}</small></span></div>
        <p class="pr-phrase" data-cle="pr-phrase">${esc(r.phrase || "")}</p>
        ${parts.length ? `<ul class="pr-parts" aria-label="Par origine">${parts.map((p) => `<li><span>${ic(genre(p.genre)[0])}${esc(p.nom)}</span><b>${pctTxt(p.pct)}</b>${p.genre === "app" && typeof p.app === "string" ? boutonSuspendre(d.nom, p.app) : ""}</li>`).join("")}</ul>` : ""}
        ${suspenduesDuNoeud(d.nom)}
      </section>
      <h3 class="intertitre">Les ${procs.length || 8} programmes les plus gourmands</h3>
      ${procs.length ? `<ul class="pr-liste" data-cle="pr-liste">${procs.map(ligneProcessus).join("")}</ul>` : `<p class="note-fine">Aucun programme n'a travaillé pendant la mesure.</p>`}
      ${cont.length ? `<h3 class="intertitre">Par conteneur</h3>
      <ul class="pr-liste pr-conteneurs" data-cle="pr-conteneurs">${cont.map((c) => `<li class="pr-ligne"><span class="pr-nom"><b>${esc(c.app_nom || c.conteneur)}</b><small>${ic("box")}${esc(c.conteneur)}</small></span><span class="pr-val">${pctTxt(c.pct)}</span>${barre(c.pct, "accent")}</li>`).join("")}</ul>` : ""}
      <p class="note-fine">${ic("info")}100 % = tous les cœurs du Pi occupés. Mesuré seulement pendant que ce panneau est ouvert (toutes les 3 s), sur une demi-seconde. Seul le nom court de chaque programme est lu, jamais ses options.${d.erreur ? ` <span class="warn-texte">Dernière relecture ratée : ${esc(d.erreur)}</span>` : ""}</p>`;
  }
  return `${enteteDialogue(titre, { icone: "cpu", sous })}
    <div class="dlg-corps dlg-processeur">${corps}</div>
    <footer class="dlg-pied">${btn("fermer", "Fermer", { classe: "plein" })}</footer>`;
}

/** Ouvre le panneau pour le Pi `nom` et le relit toutes les 3 s tant qu'il est ouvert et visible. */
export function ouvrirProcesseur(nom) {
  let minuterie = null, ferme = false;
  const d = ouvrir({
    classe: "dlg-processeur-boite",
    donnees: {},
    nom,
    r: null,
    erreur: null,
    rendu,
    actions: actionsProcesseur,
    surFermer: () => { ferme = true; clearTimeout(minuterie); },
  });
  const tour = async () => {
    if (ferme) return;
    if (!document.hidden && !S.veille) {
      try {
        d.r = await lire(`/api/processus?noeud=${encodeURIComponent(nom)}`);
        d.erreur = null;
      } catch (e) { d.erreur = e.message || "Lecture impossible."; }
      if (!ferme) rendre();
    }
    if (!ferme) minuterie = setTimeout(tour, RYTHME_MS);
  };
  tour();
  return d;
}

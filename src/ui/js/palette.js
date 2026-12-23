// YDZ — Palette de commandes (Ctrl/Cmd + K) : recherche instantanée pour sauter vers une page,
// une app installée ou un réglage. 100 % côté interface, lit l'état déjà chargé. Toutes les données
// externes (noms d'apps) passent par esc().

import { ouvrirGalerie } from "./galerie.js";   // 1.0.65
import { S, ouvrir, appCatalogue, rendre } from "./noyau.js";
import { esc, ic } from "./outils.js";
import { ouvrirHorloge } from "./horloge.js";       // 1.0.57
import { ouvrirTableau } from "./tableau.js";       // 1.0.68
import { ouvrirMatin } from "./vues/matin.js";      // 1.0.57
import { MODES_UI, ouvrirMode } from "./vues/donnees.js";   // 1.0.59 : modes en un bouton
import { ouvrirParler } from "./vues/parler.js";              // 1.0.61 : « Parler à la tour »

const PAGES = [
  ["accueil", "Accueil", "house"], ["apps", "Apps", "layout-grid"], ["stockage", "Stockage", "hard-drive"],
  ["reseau", "Réseau", "network"], ["agents", "Agents", "bot"], ["routines", "Routines", "workflow"], ["iphone", "iPhone", "smartphone"],
  ["terminal", "Terminal", "terminal"], ["historique", "Historique", "activity"], ["reglages", "Réglages", "settings"],
];
// (id de section, libellé) — doit rester aligné avec SECTIONS de vues/reglages.js
const REGLAGES = [
  ["general", "Général"], ["photos", "Cadre photo"], ["perso", "Perso"], ["iphone", "iPhone"], ["mises-a-jour", "Mises à jour"], ["donnees", "Données 4G"],
  ["sauvegarde", "Sauvegarde"], ["notifications", "Notifications"], ["raccourcis-siri", "Raccourcis Siri"], ["agents", "Agents"], ["acces", "Accès à distance"],
  ["visiteurs", "Espace visiteurs"], ["ventilateur", "Ventilateur"], ["alimentation", "Redémarrer, éteindre"],
  ["code-pin", "Code PIN"], ["badges", "Badges"], ["diagnostic", "Diagnostic"], ["journal", "Journal d'activité"],
  ["a-propos", "À propos"],
];

const sansAccent = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

function cibles() {
  const t = [];
  for (const [id, nom, icone] of PAGES) t.push({ cat: "Page", nom, icone, aller: () => { location.hash = "#/" + id; } });
  // 1.0.57 : ouverts dans un dialogue (après la fermeture de la palette)
  t.push({ cat: "Outil", nom: "Minuteur et réveil", icone: "timer", aller: () => setTimeout(ouvrirHorloge, 0) });
  t.push({ cat: "Outil", nom: "Rapport du matin", icone: "sunrise", aller: () => setTimeout(ouvrirMatin, 0) });
  // 1.0.68 : la page « Écran de la tour » et ce qu'on y cherche
  for (const [nom, icone] of [["Écran de la tour (télécommande)", "tv"], ["Message sur l'écran", "message-square"], ["Veilleuse", "lightbulb"], ["Mode Invités", "users"], ["Carte Wi-Fi invités", "qr-code"], ["Carrousel et économiseur d'écran", "layers"]]) t.push({ cat: "Écran", nom, icone, aller: () => { location.hash = "#/ecran"; } });
  t.push({ cat: "Outil", nom: "Post-it et comptes à rebours", icone: "sticky-note", aller: () => setTimeout(() => ouvrirTableau(), 0) });
  // 1.0.69 : la page « Quotidien »
  for (const [nom, icone, o] of [["Liste de courses", "shopping-basket", "courses"], ["Pomodoro", "timer", "pomodoro"], ["Anniversaires et dates", "cake", "dates"], ["Météo sur 7 jours, soleil et lune", "cloud-sun", "meteo"], ["Alertes gel, pluie, canicule", "umbrella", "meteo"], ["Résumé du soir", "bell", "soir"], ["Exporter les rappels (.ics)", "calendar", "dates"]]) t.push({ cat: "Page", nom, icone, aller: () => { location.hash = `#/quotidien/${o}`; } });
  // 1.0.70 : la page « Serveurs de jeu », s'il y en a un
  if (S.etat?.jeux) for (const [nom, icone, o] of [["Serveurs de jeu", "gamepad-2", "serveur"], ["Joueurs, liste blanche, temps de jeu", "users", "joueurs"], ["Archives des mondes Minecraft", "archive", "mondes"], ["Arrêt automatique et réveil du serveur", "moon", "reglages"]]) t.push({ cat: "Jeu", nom, icone, aller: () => { location.hash = `#/jeux/${o}`; } });
  // 1.0.72 : la page « Scène et fun »
  for (const [nom, icone, o] of [["Scène et fun", "sparkles", "chat"], ["Le chat : gamelle, accessoires", "heart", "chat"], ["Mini-jeux (2048, paires, morpion)", "joystick", "jeux"], ["Niveau de la tour et séries", "trophy", "niveau"], ["Missions avec une date limite", "clipboard-list", "missions"],
    ["Bulletin des agents", "newspaper", "bulletin"], ["Mémoire des agents", "brain", "memoire"], ["Mon année avec la tour", "calendar", "annee"], ["Décors et événements, ambiance sonore, astuce du jour", "palette", "decor"]]) t.push({ cat: "Scène", nom, icone, aller: () => { location.hash = `#/scene/${o}`; } });
  // 1.0.73 : la page « Labo »
  for (const [nom, icone, o] of [["Tous les Pi côte à côte", "server", "pi"], ["Carte de la maison, pièces", "house", "maison"], ["Sondes de disponibilité (box, NAS, site)", "radio-tower", "sondes"], ["Bilan de sécurité, ports ouverts, double confirmation", "shield-check", "securite"],
    ["Journal des connexions, sessions ouvertes", "key-round", "connexions"], ["Code d'invité temporaire", "users", "invites"], ["Exporter, importer la configuration (changer de Pi)", "archive", "config"]]) t.push({ cat: "Labo", nom, icone, aller: () => { location.hash = `#/labo/${o}`; } });
  // 1.0.71 : la page « Routines »
  for (const [nom, icone, o] of [["Automatisations (si… alors…)", "zap", "autos"], ["Présence de mon téléphone, mode Absent automatique", "smartphone", "presence"], ["Sauvegarde de la nuit", "moon", "pc"], ["Réveiller ou éteindre le PC à heure fixe", "laptop", "pc"], ["Archive des photos du cadre", "images", "pc"]]) t.push({ cat: "Page", nom, icone, aller: () => { location.hash = `#/routines/${o}`; } });
  t.push({ cat: "Outil", nom: "Parler à la tour", icone: "message-circle", aller: () => setTimeout(() => ouvrirParler(), 0) });   // 1.0.61
  t.push({ cat: "Page", nom: "Rapport du mois", icone: "chart-column", aller: () => { location.hash = "#/rapport"; } });   // 1.0.60
  t.push({ cat: "Page", nom: "Rapport de la semaine", icone: "calendar", aller: () => { location.hash = "#/rapport/semaine"; } });   // 1.0.64
  t.push({ cat: "Page", nom: "Journal des alertes", icone: "bell", aller: () => { location.hash = "#/alertes"; } });   // 1.0.64
  t.push({ cat: "Page", nom: "Santé des apps", icone: "layout-grid", aller: () => { location.hash = "#/apps/sante"; } });   // 1.0.67
  t.push({ cat: "Page", nom: "Santé du Pi (tout vérifier)", icone: "heart-pulse", aller: () => { location.hash = "#/sante"; } });   // 1.0.66
  t.push({ cat: "Page", nom: "Ce que la tour va faire (agenda)", icone: "calendar", aller: () => { location.hash = "#/sante/agenda"; } });
  t.push({ cat: "Page", nom: "Journal du service", icone: "scroll-text", aller: () => { location.hash = "#/sante/journal"; } });
  t.push({ cat: "Outil", nom: "Galerie de photos", icone: "images", aller: () => setTimeout(() => ouvrirGalerie(), 0) });   // 1.0.65
  t.push({ cat: "Réglage", nom: "Photos de l'écran (cadre photo)", icone: "images", aller: () => { location.hash = "#/reglages/photos"; } });
  // 1.0.59 : modes en un bouton (dialogue « ce que ça change », ou retour immédiat pour Normal)
  for (const [id, nom, icone] of MODES_UI) t.push({ cat: "Mode", nom: id === "normal" ? "Mode normal" : `Mode ${nom}`, icone, aller: () => setTimeout(() => ouvrirMode(id), 0) });
  t.push({ cat: "Réglage", nom: "Économie de données", icone: "leaf", aller: () => { location.hash = "#/reglages/donnees"; } });
  for (const [id, nom] of REGLAGES) t.push({ cat: "Réglage", nom, icone: "settings", aller: () => { location.hash = "#/reglages/" + id; } });
  const vus = new Set();
  for (const n of (S.etat?.noeuds || [])) for (const a of (n.apps || [])) {
    if (!a || !a.id || vus.has(a.id)) continue;
    vus.add(a.id);
    const nom = appCatalogue(a.id)?.nom || a.id;
    const brut = a.url_https || a.url || "";
    const url = /^https?:\/\//i.test(brut) ? brut : null;   // on n'ouvre qu'une vraie URL http(s)
    t.push({ cat: "App", nom, icone: "layout-grid", aller: url ? () => window.open(url, "_blank", "noopener") : () => { location.hash = "#/apps"; } });
  }
  return t;
}

function filtrer(q) {
  const toutes = cibles();
  const n = sansAccent(q).trim();
  if (!n) return toutes.slice(0, 8);
  const res = toutes
    .map((c) => ({ c, s: sansAccent(c.nom) }))
    .filter((x) => x.s.includes(n))
    .sort((a, b) => (b.s.startsWith(n) ? 1 : 0) - (a.s.startsWith(n) ? 1 : 0))
    .slice(0, 8)
    .map((x) => x.c);
  // 1.0.61 : une phrase (au moins deux mots) peut être dite à la tour, en dernière proposition (ou seule, si rien ne
  // correspond) : jamais envoyée sans que l'on choisisse cette ligne.
  const phrase = String(q || "").trim();
  if (phrase.split(/\s+/).length >= 2 && phrase.length <= 200) {
    const dire = { cat: "Parler", nom: `Dire à la tour : « ${phrase} »`, icone: "message-circle", aller: () => setTimeout(() => ouvrirParler(phrase), 0) };
    return res.length ? [...res.slice(0, 7), dire] : [dire];
  }
  return res;
}

export function ouvrirPalette() {
  if (S.affichage) return;              // pas de palette sur l'écran kiosque (sans clavier)
  const d = ouvrir({
    classe: "palette",
    donnees: { q: "", sel: 0 },
    surFermer: () => { if (d._retirer) d._retirer(); },
    rendu: (dlg) => {
      if (dlg.donnees.q !== dlg._lastQ) { dlg.donnees.sel = 0; dlg._lastQ = dlg.donnees.q; }
      const res = filtrer(dlg.donnees.q);
      dlg._res = res;
      if (dlg.donnees.sel >= res.length) dlg.donnees.sel = Math.max(0, res.length - 1);
      return `
        <div class="palette-tete">${ic("search")}<input type="text" class="palette-champ" data-cle="palette-champ" data-champ="q" data-rendre placeholder="Aller à une page, une app, un réglage…" aria-label="Rechercher" autocomplete="off" spellcheck="false"></div>
        <div class="palette-liste" data-cle="palette-liste">
          ${res.length ? res.map((c, i) => `
            <button type="button" class="palette-item${i === dlg.donnees.sel ? " actif" : ""}" data-action="aller-palette" data-i="${i}">
              ${ic(c.icone)}<span class="palette-nom">${esc(c.nom)}</span><span class="palette-cat">${esc(c.cat)}</span>
            </button>`).join("") : `<p class="palette-vide">Aucun résultat</p>`}
        </div>
        <div class="palette-pied">${ic("corner-down-left")}<span>ouvrir · ↑↓ naviguer · Échap fermer</span></div>`;
    },
    actions: {
      "aller-palette"({ i }) { activer(d, Number(i)); },
    },
  });
  requestAnimationFrame(() => {
    const champ = document.querySelector(".palette-champ");
    if (!champ) return;
    try { champ.focus(); } catch { /* le focus peut échouer, sans gravité */ }
    const surTouche = (ev) => {
      const n = (d._res || []).length;
      if (ev.key === "ArrowDown") { ev.preventDefault(); d.donnees.sel = n ? (d.donnees.sel + 1) % n : 0; rendre(); }
      else if (ev.key === "ArrowUp") { ev.preventDefault(); d.donnees.sel = n ? (d.donnees.sel - 1 + n) % n : 0; rendre(); }
      else if (ev.key === "Enter") { ev.preventDefault(); activer(d, d.donnees.sel); }
    };
    champ.addEventListener("keydown", surTouche);
    d._retirer = () => champ.removeEventListener("keydown", surTouche);
  });
  return d;
}

function activer(d, i) {
  const c = (d._res || [])[i];
  d.fermer();
  if (c && c.aller) c.aller();
}

// YDZ — thème posé AVANT le premier affichage (1.0.74). Script ordinaire (pas un module), chargé dans <head> avant les feuilles de
// style : le navigateur l'exécute avant de peindre quoi que ce soit, donc ni éclair blanc ni éclair noir. Aucun réseau, aucune donnée
// de la tour : seulement ce que CET appareil a gardé (localStorage) et l'heure. Les règles sont ici et nulle part ailleurs :
// js/apparence.js (la suite, quand la page vit) appelle les mêmes fonctions par window.YDZ_THEME.
//
//   ydz_theme     le choix de cet appareil : sombre | clair | appareil | soleil ; absent : le défaut de la tour
//   ydz_accent    la teinte d'accent de cet appareil ; absente : celle de la tour
//   ydz_theme_vu  ce que la tour a dit la dernière fois (son défaut, le soleil, la nuit de l'écran), pour le chargement suivant
(function () {
  "use strict";
  var MODES = ["sombre", "clair", "appareil", "soleil"];
  var ACCENTS = ["terracotta", "mousse", "lagon", "azur", "indigo", "lilas", "rose", "ardoise"];
  var LEVER = 450, COUCHER = 1170;                    // 7 h 30 et 19 h 30 : sans météo réglée, la tour ne connaît pas le soleil
  var FONDS = { sombre: "#000000", clair: "#f4f0ea" };  // --fond de css/themes.css : la barre du navigateur

  // Deux teintes proposées jusqu'à la 1.0.73 n'existent plus (elles se confondaient avec l'ambre d'alerte et le vert « tout va bien »).
  // L'appareil qui en avait choisi une garde la teinte la plus proche, au lieu de retomber sans rien dire sur celle par défaut.
  try {
    var ancienne = window.localStorage.getItem("ydz_accent");
    if (ancienne === "ambre") window.localStorage.setItem("ydz_accent", "mousse");
    if (ancienne === "sauge") window.localStorage.setItem("ydz_accent", "lagon");
  } catch (e) { /* stockage fermé : la teinte de la tour */ }

  function lire(cle) { try { return window.localStorage.getItem(cle); } catch (e) { return null; } }
  function dans(liste, v, defaut) { return liste.indexOf(v) >= 0 ? v : defaut; }
  function minutes(hm, defaut) { var m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(hm || ""); return m ? Number(m[1]) * 60 + Number(m[2]) : defaut; }
  function vu() {
    var v = null;
    try { v = JSON.parse(lire("ydz_theme_vu") || "null"); } catch (e) { v = null; }
    v = v && typeof v === "object" ? v : {};
    return { theme: dans(MODES, v.theme, "sombre"), accent: dans(ACCENTS, v.accent, "terracotta"), lever: String(v.lever || ""), coucher: String(v.coucher || ""), nuit: v.nuit === true };
  }
  function clairDehors(lever, coucher, d) {
    var t = d.getHours() * 60 + d.getMinutes(), a = minutes(lever, LEVER), b = minutes(coucher, COUCHER);
    return a < b ? t >= a && t < b : t >= LEVER && t < COUCHER;
  }
  /** Le thème à montrer maintenant. `nuit` : l'écran de la tour est dans sa nuit : sombre, quel que soit le choix. */
  function calculer(o) {
    if (o.nuit) return "sombre";
    if (o.mode === "clair") return "clair";
    if (o.mode === "appareil") return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "clair" : "sombre";
    if (o.mode === "soleil") return clairDehors(o.lever, o.coucher, o.date || new Date()) ? "clair" : "sombre";
    return "sombre";
  }
  function meta(nom, valeur) { var m = document.querySelector('meta[name="' + nom + '"]'); if (m && m.getAttribute("content") !== valeur) m.setAttribute("content", valeur); }
  function poser(theme, accent) {
    var r = document.documentElement;
    if (r.getAttribute("data-theme") !== theme) r.setAttribute("data-theme", theme);
    if (r.getAttribute("data-accent") !== accent) r.setAttribute("data-accent", accent);
    meta("theme-color", FONDS[theme]);
    meta("color-scheme", theme === "clair" ? "light" : "dark");
  }
  function appliquer(plus) {
    var v = vu(), o = { mode: dans(MODES, lire("ydz_theme"), v.theme), lever: v.lever, coucher: v.coucher, nuit: v.nuit };
    for (var k in plus || {}) o[k] = plus[k];
    var theme = calculer(o);
    poser(theme, dans(ACCENTS, o.accent || lire("ydz_accent"), v.accent));
    return theme;
  }
  window.YDZ_THEME = { MODES: MODES, ACCENTS: ACCENTS, FONDS: FONDS, lire: lire, vu: vu, calculer: calculer, appliquer: appliquer };
  appliquer();
})();

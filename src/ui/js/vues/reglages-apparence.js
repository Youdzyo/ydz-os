// YDZ — Réglages › Apparence (1.0.34, refait en 1.0.74) : thème clair ou sombre et teinte d'accent de CET appareil, puis le défaut de la
// tour (son écran, et les appareils qui n'ont rien choisi).
import { esc, ic } from "../outils.js";
import { S, btn, rendre, toast } from "../noyau.js";
import { agir } from "../api.js";
import { ACCENTS, THEMES, accentChoisi, themeChoisi, defautTour, choisirAccent, choisirTheme, suivreEtat, themeAffiche } from "../apparence.js";
import { ecranTour } from "../ecran.js";

const nomTheme = (id) => THEMES.find((t) => t.id === id)?.nom || THEMES[0].nom;
const nomAccent = (id) => ACCENTS.find((a) => a.id === id)?.nom || ACCENTS[0].nom;
const themes = (actuel, action) => `<div class="themes-grille" role="radiogroup" aria-label="Thème">
  ${THEMES.map((t) => `<button type="button" role="radio" class="theme-choix${t.id === actuel ? " actif" : ""}" data-action="${action}" data-id="${t.id}" data-cle="${action}-${t.id}" aria-checked="${t.id === actuel}">
    <span class="theme-apercu ta-${t.id}" aria-hidden="true"><i></i><i></i></span><span class="theme-textes"><b>${ic(t.icone)}${t.nom}</b><small>${t.aide}</small></span></button>`).join("")}</div>`;
const accents = (actuel, action) => `<div class="accents-grille" role="radiogroup" aria-label="Teinte d'accent">
  ${ACCENTS.map((a) => `<button type="button" role="radio" class="accent-choix${a.id === actuel ? " actif" : ""}" data-action="${action}" data-id="${a.id}" data-accent="${a.id}" data-cle="${action}-${a.id}" aria-checked="${a.id === actuel}">
    <span class="accent-rond">${a.id === actuel ? ic("check") : ""}</span><span class="accent-nom">${a.nom}</span></button>`).join("")}</div>`;
function heuresSoleil() {
  const n = S.etat?.affichage?.nuit || {};
  return /^\d\d:\d\d$/.test(n.lever || "") && /^\d\d:\d\d$/.test(n.coucher || "") ? `Aujourd'hui : clair de ${n.lever} à ${n.coucher}.` : "La tour ne connaît pas encore le soleil d'ici (météo non réglée) : clair de 7 h 30 à 19 h 30.";
}

export function panneauApparence() {
  const t = themeChoisi(), a = accentChoisi(), d = defautTour(), ecran = ecranTour();
  return `
    <p class="panneau-intro">Les couleurs de l'interface. Le changement est immédiat, rien n'est rechargé.</p>
    <h2 class="rubrique">Cet appareil</h2>
    <div class="carte bloc" data-cle="ap-theme">
      ${themes(t || d.theme, "ap-theme")}
      <p class="note-fine">${ic("info")}${esc(t ? `Choix gardé dans ce navigateur. En ce moment : ${themeAffiche()}.` : `Rien de choisi ici : cet appareil suit la tour (${nomTheme(d.theme).toLowerCase()}).`)}${(t || d.theme) === "soleil" ? ` ${esc(heuresSoleil())}` : ""}${ecran ? " La nuit de l'écran reste sombre, quel que soit ton choix." : ""}</p>
      ${accents(a || d.accent, "ap-accent")}
      ${t || a ? `<div class="actions">${btn("ap-suivre", "Suivre la tour", { icone: "refresh-cw", classe: "discret" })}</div>` : ""}
    </div>
    <h2 class="rubrique">Défaut de la tour</h2>
    <div class="carte bloc" data-cle="ap-tour">
      <p class="texte">Pour son écran, et pour les appareils qui n'ont rien choisi eux-mêmes.</p>
      ${themes(d.theme, "ap-tour-theme")}
      ${accents(d.accent, "ap-tour-accent")}
    </div>`;
}

async function regler(corps) {
  const r = await agir("/api/apparence", corps);
  if (S.etat && r) { S.etat = { ...S.etat, apparence: { theme: r.theme, accent: r.accent } }; suivreEtat(S.etat, ecranTour()); }
}
export const actionsApparence = {
  "ap-theme"({ id }) { choisirTheme(id); rendre(); },
  "ap-accent"({ id }) { choisirAccent(id); rendre(); toast(`Teinte « ${nomAccent(id)} ».`, "ok"); },
  "ap-suivre"() { choisirTheme(null); choisirAccent(null); toast("Cet appareil suit la tour.", "ok"); },
  async "ap-tour-theme"({ id }) { await regler({ theme: id }); toast(`Tour : ${nomTheme(id).toLowerCase()}.`, "ok"); },
  async "ap-tour-accent"({ id }) { await regler({ accent: id }); toast(`Tour : teinte « ${nomAccent(id)} ».`, "ok"); },
};

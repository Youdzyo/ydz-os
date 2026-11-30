// YDZ — Panneau de réglages « Apparence » : choix de la couleur d'accent de l'interface.
// Suit le modèle des modules de réglages séparés (panneau + actions importés dans reglages.js).

import { ic } from "../outils.js";
import { rendre, toast } from "../noyau.js";
import { ACCENTS, accentActuel, choisirAccent } from "../apparence.js";

export function panneauApparence() {
  const actuel = accentActuel();
  return `
    <p class="panneau-intro">Choisis la couleur d'accent de l'interface. ${ic("info", "pale")}</p>
    <div class="accents-grille">
      ${ACCENTS.map((a) => `
        <button type="button" class="accent-choix${a.id === actuel ? " actif" : ""}" data-action="choisir-accent" data-id="${a.id}" style="--pastille:${a.accent}" aria-label="${a.nom}" title="${a.nom}" aria-pressed="${a.id === actuel}">
          <span class="accent-rond">${a.id === actuel ? ic("check") : ""}</span><span class="accent-nom">${a.nom}</span>
        </button>`).join("")}
    </div>
    <p class="panneau-note">Ce choix est enregistré sur cet appareil (ce navigateur). L'écran de la tour garde sa couleur par défaut.</p>`;
}

export const actionsApparence = {
  "choisir-accent"({ id }) {
    choisirAccent(id);
    rendre();
    const nom = ACCENTS.find((a) => a.id === id)?.nom;
    if (nom) toast(`Accent « ${nom} ».`, "ok");
  },
};

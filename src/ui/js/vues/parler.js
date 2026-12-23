// « Parler à la tour » (1.0.61) : une phrase en français, comprise par la tour (POST /api/parler, niveau « action »).
//
// Même règles et mêmes réponses que le raccourci Siri « Parler à la tour » (ydz/raccourcis.py) : la tour reconnaît un
// petit ensemble de phrases (modes, minuteur, état, données, musique, réveil du PC, heure, météo) ; une phrase qu'elle ne
// comprend pas n'exécute RIEN. Pas de micro dans le navigateur : sur http://forge.local le navigateur refuse le micro
// (contexte non sûr). La dictée du clavier du téléphone (le micro du clavier) marche, elle, dans le champ.
// La phrase tapée n'est gardée qu'ici, en mémoire de la page (les 6 derniers échanges), et toujours échappée.
import { esc, ic } from "../outils.js";
import { S, btn, champ, ouvrir, enteteDialogue, rendre } from "../noyau.js";
import { agir } from "../api.js";

const MAX = 200;
export const EXEMPLES_PARLER = ["mode cinéma pendant 3 heures", "minuteur de 10 minutes pour les pâtes", "comment va la tour",
  "combien de données", "ajoute du lait à la liste de courses", "combien font 12 fois 7", "250 grammes en onces"];
const echanges = [];      // [{ dit, rep, ok }] — le plus récent en premier

async function envoyer(dlg, texte) {
  const t = String(texte || "").trim();
  if (!t) return;
  if (t.length > MAX) { echanges.unshift({ dit: t.slice(0, 60) + "…", rep: `C'est trop long : ${MAX} caractères au plus.`, ok: false }); rendre(); return; }
  dlg.donnees.envoi = true;
  rendre();
  try {
    const r = await agir("/api/parler", { texte: t });
    echanges.unshift({ dit: t, rep: String(r?.texte || ""), ok: r?.ok === true });
  } catch (e) {
    if (e.code !== "annule") echanges.unshift({ dit: t, rep: e.message || "La tour n'a pas répondu.", ok: false });
  } finally {
    dlg.donnees.envoi = false;
    echanges.splice(6);
    dlg.donnees.texte = "";
    rendre();
  }
}

/** Dialogue « Parler à la tour ». `texte` : une phrase à envoyer tout de suite (palette de commandes). */
export function ouvrirParler(texte) {
  const d = ouvrir({
    classe: "etroit dlg-parler",
    donnees: { texte: "", envoi: false },
    rendu: (dlg) => {
      const dernier = echanges[0];
      return `${enteteDialogue("Parler à la tour", { icone: "message-circle", sous: "Une phrase simple, en français" })}
      <div class="dlg-corps">
        <div class="parler-saisie">
          ${champ("texte", dlg.donnees.texte, { placeholder: "Ex. : mode cinéma", max: MAX, entree: "parler-envoyer", label: "Ce que tu dis à la tour" })}
          ${btn("parler-envoyer", "", { icone: "send", classe: "plein rond", titre: "Envoyer à la tour", off: dlg.donnees.envoi })}
        </div>
        ${dernier ? `<div class="parler-reponse ${dernier.ok ? "ok" : "rate"}" data-cle="parler-rep" aria-live="polite">${ic(dernier.ok ? "circle-check" : "circle-help")}<div><small>« ${esc(dernier.dit)} »</small><p>${esc(dernier.rep)}</p></div></div>` : ""}
        ${echanges.length > 1 ? `<ul class="parler-historique">${echanges.slice(1).map((x) => `<li class="${x.ok ? "ok" : "rate"}"><small>« ${esc(x.dit)} »</small><span>${esc(x.rep)}</span></li>`).join("")}</ul>` : ""}
        <p class="parler-titre">Essaie</p>
        <div class="parler-exemples">${EXEMPLES_PARLER.map((x, i) => `<button type="button" class="parler-exemple" data-action="parler-exemple" data-i="${i}">${esc(x)}</button>`).join("")}</div>
        <p class="note-fine">${ic("mic")}Pas de micro dans le navigateur ici : sur ton téléphone, touche le micro du clavier pour dicter. Avec Siri, c'est le raccourci « Parler à la tour » (Réglages › Raccourcis Siri).</p>
        <p class="note-fine">${ic("shield-check")}Une phrase que la tour ne comprend pas ne fait rien. Une seule demande à la fois.</p>
      </div>`;
    },
    actions: {
      "parler-envoyer"() { return envoyer(this, this.donnees.texte); },
      "parler-exemple"({ i }) { const t = EXEMPLES_PARLER[Number(i)]; if (t) return envoyer(this, t); return undefined; },
    },
  });
  if (texte) envoyer(d, texte);
  else requestAnimationFrame(() => { const c = document.querySelector(".dlg-parler input[data-champ='texte']"); if (c && !S.clavier) { try { c.focus(); } catch { /* sans gravité */ } } });
  return d;
}

/** Petite bande de l'accueil (pas sur l'écran de la tour en mode affichage). */
export function bandeParler() {
  if (S.affichage) return "";
  return `<button type="button" class="bande-parler" data-action="parler-ouvrir" data-cle="bande-parler">
    <span class="bp-ic">${ic("message-circle")}</span><span class="bp-txt"><b>Parler à la tour</b><small>« ${esc(EXEMPLES_PARLER[0])} »</small></span>${ic("chevron-right", "pale")}</button>`;
}

export const actionsParler = {
  "parler-ouvrir"() { ouvrirParler(); },
};

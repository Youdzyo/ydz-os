// Terminal : le terminal web (ttyd, port 7681) du Pi, avec ses statistiques au-dessus.
// 1.0.53 : la page lit d'abord l'état du service (/api/terminal). S'il ne répond pas, une carte dit pourquoi et
// propose de le relancer (ou de l'installer s'il manque), au lieu d'un cadre blanc. Tout texte du démon passe par esc().
import { esc, ic } from "../outils.js";
import { S, NOM, btn, toast, ouvrir, enteteDialogue, rendre, vide, pastille } from "../noyau.js";
import { entete, tachePour } from "../cadre.js";
import { lire, lireProtege, agir } from "../api.js";

const PORT = 7681;
const pct = (v) => (v == null ? "–" : `${Math.round(v)} %`);
const ETATS = { active: "actif", inactive: "arrêté", failed: "en échec", activating: "démarre", deactivating: "s'arrête", reloading: "se recharge", unknown: "inconnu" };

function puce(icone, nom, valeur) {
  return `<div class="term-stat">${ic(icone)}<span>${nom}</span><b>${valeur}</b></div>`;
}

const adresse = () => `${location.protocol}//${location.hostname}:${PORT}/`;

function cadre() {
  return `<iframe class="terminal-cadre" src="${esc(adresse())}" title="Terminal" allow="clipboard-read; clipboard-write"></iframe>
      <p class="note-fine">${ic("info")}Écran vide : clique dans le terminal puis Entrée. Réservé au réseau local, n'ouvre jamais le port ${PORT} sur Internet.</p>`;
}

// Carte affichée à la place du cadre quand le terminal ne répond pas.
function carte(t) {
  const installe = tachePour("terminal") || t.installation;
  const actif = String(t.actif || "");
  const diag = [
    pastille(t.unite ? "ok" : "crit", t.unite ? "Service installé" : "Service absent"),
    pastille(t.ttyd ? "ok" : "crit", t.ttyd ? "ttyd présent" : "ttyd absent"),
    t.unite ? pastille(actif === "active" ? "ok" : actif === "failed" ? "crit" : "warn", `État : ${ETATS[actif] || actif || "inconnu"}`) : "",
    t.unite ? pastille(t.active_au_demarrage ? "ok" : "off", t.active_au_demarrage ? "Lancé au démarrage" : "Pas lancé au démarrage") : "",
  ].join("");
  const principal = t.unite
    ? btn("relancer", "Relancer le terminal", { icone: "rotate-ccw", classe: "plein" })
    : btn("installer", "Installer le terminal", { icone: "download", classe: "plein", off: Boolean(installe) });
  return `<div class="term-panne" data-cle="term-panne">
      <div class="term-panne-tete">
        <span class="term-panne-icone ${t.etat === "absent" ? "warn" : "crit"}">${ic(t.etat === "absent" ? "download" : "terminal")}</span>
        <div class="term-panne-textes">
          <h2>${t.etat === "absent" ? "Le terminal n'est pas installé" : "Le terminal ne répond pas"}</h2>
          <p class="term-message">${esc(t.message || "")}</p>
        </div>
      </div>
      <div class="term-diag">${diag}</div>
      ${installe ? `<p class="bandeau accent">${ic("loader-circle", "tourne")}<span>Installation en cours : téléchargement de ttyd puis démarrage du service. Le terminal s'affichera ici.</span></p>` : ""}
      <div class="actions term-actions">
        ${principal}
        ${t.unite ? btn("journal", "Voir le journal", { icone: "scroll-text", classe: "discret" }) : ""}
        ${btn("verifier", "Vérifier", { icone: "refresh-cw", classe: "discret" })}
      </div>
      <p class="note-fine">${ic("info")}${t.unite
        ? "Le terminal web est le service ydz-terminal (ttyd, port 7681). Le relancer ne coupe rien d'autre sur la tour."
        : "Installer crée le service ydz-terminal (ttyd, port 7681), qui demande ton nom d'utilisateur et ton mot de passe Linux. Le code PIN est demandé."}
        Réservé au réseau local : n'ouvre jamais le port ${PORT} sur Internet.</p>
    </div>`;
}

function ouvrirJournal() {
  const d = ouvrir({
    classe: "large haut",
    donnees: { lignes: null, erreur: "" },
    rendu: () => `${enteteDialogue("Journal du terminal", { icone: "scroll-text", sous: "Service ydz-terminal · 20 dernières lignes" })}
      <div class="dlg-corps sans-marge">${d.donnees.lignes
        ? d.donnees.lignes.length ? `<pre class="journal" id="journal-terminal">${d.donnees.lignes.map(esc).join("\n")}</pre>` : vide("scroll-text", "Journal vide", "Le service n'a encore rien écrit.")
        : d.donnees.erreur ? vide("circle-x", "Journal indisponible", esc(d.donnees.erreur)) : `<div class="attente">${ic("loader-circle", "tourne")}</div>`}</div>
      <footer class="dlg-pied">${btn("actualiser", "Actualiser", { icone: "refresh-cw", classe: "discret" })}${btn("fermer", "Fermer", { classe: "plein" })}</footer>`,
    actions: { actualiser: () => relire() },
  });
  async function relire() {
    try {
      const r = await lireProtege("/api/terminal/journal");
      d.donnees.lignes = Array.isArray(r.lignes) ? r.lignes.map(String) : [];
      d.donnees.erreur = "";
    } catch (e) {
      d.donnees.erreur = e.message;
      if (e.code === "annule") d.fermer();
    }
    rendre();
    setTimeout(() => { const p = document.getElementById("journal-terminal"); if (p) p.scrollTop = p.scrollHeight; }, 40);
  }
  relire();
}

const vue = {
  t: null,          // dernier /api/terminal
  ancien: false,    // démon sans /api/terminal (ou lecture impossible) : le cadre, comme avant
  entrer() { this.t = null; this.ancien = false; },
  // Relu à l'ouverture, puis toutes les 5 s tant que le terminal ne répond pas (fin d'une installation…).
  async charger(_args, forcer) {
    if (!forcer && (this.ancien || this.t?.etat === "ok")) return;
    try {
      this.t = await lire("/api/terminal");
    } catch (e) {
      if (e.code === "annule" || e.code === "pin_requis" || e.code === "reseau") return;
      this.ancien = true;
    }
  },
  rendu() {
    const n = S.etat.noeuds.find((x) => x.nom === S.etat.hub) || S.etat.noeuds[0] || {};
    const t = this.t;
    const corps = this.ancien || t?.etat === "ok" ? cadre() : t ? carte(t) : `<div class="attente">${ic("loader-circle", "tourne")}</div>`;
    return `${entete("Terminal", { sous: `Connecte-toi avec ton compte Linux · ${esc(location.hostname)}` })}
    <section class="carte bloc terminal-bloc">
      <div class="term-stats">
        ${puce("server", "Nœud", esc(NOM(n.nom || "forge")))}
        ${puce("thermometer", "Température", n.temp == null ? "–" : `${n.temp.toFixed(1)} °C`)}
        ${puce("cpu", "Processeur", pct(n.cpu))}
        ${puce("memory-stick", "Mémoire", pct(n.ram?.pct))}
        ${puce("fan", "Ventilateur", S.etat.ventilo?.vitesse == null ? "–" : pct(S.etat.ventilo.vitesse))}
        ${this.ancien || t?.etat === "ok" ? `<a class="btn discret" href="${esc(adresse())}" target="_blank" rel="noopener">${ic("external-link")}<span>Plein écran</span></a>` : ""}
      </div>
      ${corps}
    </section>`;
  },
  actions: {
    async relancer() {
      const r = await agir("/api/terminal/relancer", {});
      this.t = r;
      if (r.etat === "ok") toast("Terminal relancé.", "ok");
      else toast(r.message || "Le terminal ne répond toujours pas.", "erreur");
    },
    async installer() {
      await agir("/api/terminal/installer", {});
      toast("Installation du terminal lancée.", "info");
      await this.charger(null, true);
    },
    journal() { ouvrirJournal(); },
    async verifier() {
      await this.charger(null, true);
      if (this.t && this.t.etat !== "ok") toast("Le terminal ne répond toujours pas.", "info");
    },
  },
};
export default vue;

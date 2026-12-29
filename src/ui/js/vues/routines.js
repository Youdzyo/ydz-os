// Page « Routines » (1.0.71) : routines, « si… alors… », présence du téléphone, PC (sauvegarde de la nuit, réveil, extinction, photos).
// Contrats : /api/routines, /api/presence, /api/pc-auto. Tout se règle sous code ; les listes de choix viennent du démon.
// Données 4G : relu toutes les 15 s, seulement page ouverte.
import { esc, ic, octets, ilYA } from "../outils.js";
import { btn, champ, interrupteur, toast, rendre, confirmer, choisir, ouvrir, enteteDialogue, vide } from "../noyau.js";
import { entete } from "../cadre.js";
import { agir, lire, session } from "../api.js";
import { NOMS as MORCEAUX } from "../musique-partitions.js";
import { ICONES, TYPES, JOURS, DUREES, PAGES, TEINTES, INTENSITES, phrase, phraseSi, minutes, liste, objet, icone, boutons, bouton, actionsRoutines } from "../routines.js";

const ONGLETS = [["routines", "Routines", "workflow"], ["autos", "Si… alors…", "zap"], ["presence", "Présence", "smartphone"], ["pc", "PC", "laptop"]];
const RELIRE_MS = 15000;
const RE_HEURE = /^([01]\d|2[0-3]):[0-5]\d$/;
const bloc = (cle, icone_, titre, corps, droite = "") => `<section class="carte bloc" data-cle="rt-${cle}"><header class="jn-tete"><h2 class="bloc-titre">${ic(icone_)}${titre}</h2>${droite}</header>${corps}</section>`;
const option = (titre, aide, inter) => `<label class="reglage en-ligne"><span class="reglage-nom">${titre}</span>${inter}${aide ? `<small>${aide}</small>` : ""}</label>`;
const puces = (action, l, v, label, d = "") => `<div class="rt-choix" role="radiogroup" aria-label="${esc(label)}">${l.map(([x, nom, i]) => `<button type="button" class="${String(x) === String(v ?? "") ? "actif" : ""}" role="radio" aria-checked="${String(x) === String(v ?? "")}" data-action="${action}" data-v="${esc(x)}"${d}>${i ? ic(i) : ""}<span>${esc(nom)}</span></button>`).join("")}</div>`;
const groupe = (titre, corps) => `<div class="jn-reglage"><p>${titre}</p>${corps}</div>`;
const joursHtml = (action, l, d = "") => `<div class="hz-jours" role="group" aria-label="Jours">${JOURS.map(([id, court, nom]) => `<button type="button" class="${liste(l).includes(id) ? "actif" : ""}" aria-pressed="${liste(l).includes(id)}" aria-label="${nom}" data-action="${action}" data-j="${id}"${d}>${court}</button>`).join("")}</div>`;
const bascule = (l, j) => JOURS.map((x) => x[0]).filter((x) => (x === j) !== liste(l).includes(x));
const quand = (t) => {
  const d = new Date(t * 1000), n = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86400000);
  return `${n === 0 ? "aujourd'hui" : n === 1 ? "demain" : n === -1 ? "hier" : d.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" })} à ${d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}`;
};
const copie = (x) => JSON.parse(JSON.stringify(x));

// ================================================================================================ éditeur d'une action
function champsAction(d, o) {
  const a = d.a, table = (t) => Object.entries(t), mode = liste(o.modes).find((m) => m.id === a.mode);
  const p = (k, l, titre) => groupe(titre, puces("a-set", l, a[k], titre, ` data-k="${k}"`));
  const texte = (label, aide) => `<div class="jn-reglage"><p>${label}</p>${champ("aTexte", d.donnees.aTexte ?? a.texte ?? "", { max: 120, label })}<small class="rt-aide">${aide}</small></div>`;
  switch (a.type) {
    case "mode": return p("mode", liste(o.modes).map((m) => [m.id, m.nom]), "Mode")
      + (mode?.durees.length ? p("duree", [...(a.mode === "travail" ? [] : [["", "Sans fin"]]), ...mode.durees.map((x) => [x, DUREES[x] || x])], "Pendant") : "")
      + `<p class="note-fine">${ic("info")}Le mode Vacances a une date de retour : il se choisit à la main.</p>`;
    case "minuteur": return liste(o.favoris).length ? p("favori", liste(o.favoris).map((f) => [f.id, f.nom]), "Minuteur favori") : `<p class="texte">Aucun minuteur favori : ajoute-en un dans le Tableau de l'accueil.</p>`;
    case "musique": return p("commande", [["lecture", "Lancer"], ["pause", "Couper"], ["suivant", "Suivant"], ["volume", "Volume"], ["morceau", "Un morceau"], ...(liste(o.playlists).length ? [["playlist", "Une playlist"]] : [])], "Que faire")
      + (a.commande === "volume" ? p("valeur", [5, 10, 20, 30, 40, 50, 70, 100].map((v) => [v, `${v} %`]), "Volume") : a.commande === "morceau" ? groupe("Morceau", btn("a-morceau", esc(MORCEAUX[a.valeur] || "Choisir"), { icone: "music" })) : a.commande === "playlist" ? p("valeur", liste(o.playlists).map((x) => [x.id, x.nom]), "Playlist") : "");
    case "veilleuse": return groupe("Que faire", puces("a-veilleuse", [["1", "Allumer"], ["0", "Éteindre"]], a.eteindre ? "0" : "1", "Que faire"))
      + (a.eteindre ? "" : p("teinte", table(TEINTES), "Teinte") + p("intensite", table(INTENSITES), "Intensité") + p("minutes", [15, 30, 60, 120, 240, 480].map((m) => [m, minutes(m)]), "Pendant"));
    case "ecran": return p("commande", [["page", "Montrer une page"], ["auto", "Reprendre ses pages"], ["allumer", "Rallumer"], ["veille", "Mettre en veille"]], "Que faire")
      + (a.commande === "page" ? p("page", liste(o.pages).map((x) => [x, PAGES[x] || x]), "Page") : "");
    case "message": return texte("Texte à afficher", "120 caractères au plus. Un message ne rallume jamais l'écran : la nuit, il attend.") + p("minutes", [1, 5, 10, 30, 60].map((m) => [m, minutes(m)]), "Pendant");
    case "pc": return p("cible", liste(o.pcs).map((x) => [x.id, x.nom]), "Lequel");
    case "app": return liste(o.apps).length ? p("sens", [["demarrer", "Démarrer"], ["arreter", "Arrêter"]], "Que faire") + p("app", liste(o.apps).map((x) => [x.id, x.nom]), "App installée sur la tour") + (a.app === "minecraft" ? `<p class="note-fine">${ic("info")}Lancée toute seule (heure fixe, automatisation), la tour ne démarre pas Minecraft si tu l'as arrêté à la main, si son horaire le ferme, ou si sa version est « LATEST » sans archive du monde avant. Elle ne l'arrête que si elle est sûre que personne ne joue.</p>` : "") : `<p class="texte">Aucune app n'est installée sur la tour.</p>`;
    case "notification": return texte("Texte de la notification", "Envoyée par Discord ou ntfy, si l'un des deux est réglé (Réglages › Notifications).");
    case "attendre": return p("minutes", [1, 2, 5, 10, 15, 20, 30, 45, 60].map((m) => [m, minutes(m)]), "Avant l'étape suivante");
    default: return "";
  }
}
/** Les champs qui vont avec le choix fait, et rien d'autre (le démon refuse un champ en trop). */
function propre(a, o) {
  const b = { ...a };
  if (b.type === "mode") { const l = liste(o.modes).find((m) => m.id === b.mode)?.durees || []; b.duree = l.includes(b.duree) ? b.duree : b.mode === "travail" ? "2h" : null; }
  if (b.type === "musique") {
    if (b.commande === "volume") b.valeur = Number.isInteger(b.valeur) ? b.valeur : 30;
    else if (b.commande === "morceau") b.valeur = Number.isInteger(b.valeur) && b.valeur < MORCEAUX.length ? b.valeur : 0;
    else if (b.commande === "playlist") b.valeur = liste(o.playlists).some((x) => x.id === b.valeur) ? b.valeur : liste(o.playlists)[0]?.id;      // 1.0.74
    else delete b.valeur;
  }
  if (b.type === "ecran") { if (b.commande === "page") b.page ||= "accueil"; else delete b.page; }
  if (b.type === "minuteur") b.favori ??= liste(o.favoris)[0]?.id;
  if (b.type === "app") b.app ??= liste(o.apps)[0]?.id;
  if (b.type === "pc" && !liste(o.pcs).some((x) => x.id === b.cible)) b.cible = liste(o.pcs)[0]?.id;
  delete b.ok; delete b.raison;
  return b;
}
/** Dialogue : choisir ou régler une action. Rend l'action, ou undefined. */
function editerAction(a, o, sansAttendre = false) {
  return new Promise((fini) => {
    ouvrir({
      classe: "rt-dlg", a: a ? propre(copie(a), o) : null, surFermer: (v) => fini(v || undefined),
      rendu(d) {
        if (!d.a) return `${enteteDialogue("Quelle action ?", { icone: "plus", sous: "Une routine ne sait rien faire d'autre que cette liste." })}<div class="dlg-corps"><div class="rt-types">${Object.entries(TYPES).filter(([t]) => t !== "attendre" || !sansAttendre).map(([t, [nom, i]]) => `<button type="button" data-action="a-type" data-t="${t}">${ic(i)}<span>${nom}</span></button>`).join("")}</div></div>`;
        const [nom, i] = TYPES[d.a.type] || ["Action", "zap"];
        return `${enteteDialogue(nom, { icone: i })}<div class="dlg-corps rt-corps">${champsAction(d, o)}</div><footer class="dlg-pied">${a ? "" : btn("a-retour", "Autre action", { icone: "chevron-left", classe: "discret" })}${btn("a-ok", "Garder", { icone: "check", classe: "plein" })}</footer>`;
      },
      actions: {
        "a-type"({ t }) { if (TYPES[t]) this.a = propre({ type: t, ...copie(TYPES[t][2]) }, o); },
        "a-retour"() { this.a = null; delete this.donnees.aTexte; },
        "a-set"({ k, v }) { this.a[k] = k === "minutes" || k === "valeur" && this.a.commande !== "playlist" ? Number(v) : k === "duree" && !v ? null : v; this.a = propre(this.a, o); },
        "a-veilleuse"({ v }) { this.a = v === "0" ? { type: "veilleuse", eteindre: true } : { type: "veilleuse", ...copie(TYPES.veilleuse[2]) }; },
        async "a-morceau"() { const v = await choisir({ titre: "Quel morceau ?", valeur: this.a.valeur, options: MORCEAUX.map((nom, valeur) => ({ valeur, nom })) }); if (Number.isInteger(v)) this.a.valeur = v; },
        "a-ok"() {
          if (["message", "notification"].includes(this.a.type)) {
            this.a.texte = String(this.donnees.aTexte ?? this.a.texte ?? "").trim();
            if (!this.a.texte) { toast("Écris d'abord un texte.", "erreur"); return; }
          }
          this.fermer(this.a.type === "minuteur" && !this.a.favori || this.a.type === "app" && !this.a.app ? undefined : this.a);
        },
      },
    });
  });
}

// ================================================================================================ éditeur d'une routine
function etapesHtml(l, o) {
  if (!l.length) return `<p class="texte">Aucune étape pour l'instant.</p>`;
  return `<ol class="rt-etapes">${l.map((a, i) => `<li data-cle="re-${i}-${a.type}" class="${a.ok === false ? "rate" : ""}">
    <button type="button" class="rt-etape" data-action="r-modifier" data-i="${i}"><b>${i + 1}</b>${ic(TYPES[a.type]?.[1] || "zap")}<span>${esc(phrase(a, o))}${a.ok === false ? `<small>${esc(a.raison)}</small>` : ""}</span></button>
    <button type="button" class="btn rond discret" data-action="r-monter" data-i="${i}" aria-label="Monter l'étape ${i + 1}"${i ? "" : " disabled"}>${ic("arrow-up")}</button>
    <button type="button" class="btn rond discret" data-action="r-oter" data-i="${i}" aria-label="Retirer l'étape ${i + 1}">${ic("x")}</button></li>`).join("")}</ol>`;
}
function editerRoutine(vue, r) {
  const o = objet(vue.d.options), neuf = !r.id, max = o.bornes?.actions || 12;
  ouvrir({
    classe: "large rt-dlg", r: { nom: "", icone: "sparkles", actions: [], ecran: false, jeton: false, horaire: null, ...copie(r) }, donnees: { rNom: r.nom || "", rHeure: r.horaire?.heure || "07:30" },
    rendu(d) {
      const x = d.r, h = x.horaire, attente = x.actions.reduce((n, a) => n + (a.type === "attendre" ? a.minutes : 0), 0);
      return `${enteteDialogue(neuf ? "Nouvelle routine" : "Modifier la routine", { icone: icone(x.icone) })}<div class="dlg-corps rt-corps">
        <div class="jn-reglage"><p>Nom</p>${champ("rNom", d.donnees.rNom, { max: 30, placeholder: "Bonne nuit", label: "Nom de la routine" })}</div>
        <div class="rt-icones" role="radiogroup" aria-label="Icône">${ICONES.map((i) => `<button type="button" class="${i === x.icone ? "actif" : ""}" role="radio" aria-checked="${i === x.icone}" aria-label="${i}" data-action="r-icone" data-i="${i}">${ic(i)}</button>`).join("")}</div>
        <div class="jn-reglage"><p>Étapes, dans l'ordre${attente ? ` (${minutes(attente)} d'attente)` : ""}</p>${etapesHtml(x.actions, o)}
          ${x.actions.length < max ? btn("r-ajouter", "Ajouter une étape", { icone: "plus" }) : `<p class="note-fine">${ic("info")}${max} étapes : c'est le maximum.</p>`}</div>
        ${option("À heure fixe", h?.actif ? "" : "Elle se lance toute seule, sauf en mode Vacances.", interrupteur("r-horaire", h?.actif === true, {}, "À heure fixe"))}
        ${h?.actif ? `<label class="qr-heure"><span>À</span><input class="champ" type="time" value="${esc(d.donnees.rHeure)}" data-champ="rHeure" aria-label="Heure de la routine"></label>${joursHtml("r-jour", h.jours)}` : ""}
        ${option("Sur l'écran de la tour, sans code", "Toute personne devant l'écran pourra la lancer, avec toutes ses étapes.", interrupteur("r-marque", x.ecran, { k: "ecran" }, "Sur l'écran de la tour, sans code"))}
        ${option("Par un raccourci Siri", `Le raccourci doit aussi avoir la permission « Routines » (<a href="#/reglages/raccourcis-siri">Raccourcis Siri</a>).`, interrupteur("r-marque", x.jeton, { k: "jeton" }, "Par un raccourci Siri"))}
        ${neuf ? "" : `<div class="actions">${btn("r-supprimer", "Supprimer la routine", { icone: "trash-2", classe: "discret danger-texte" })}</div>`}
      </div><footer class="dlg-pied">${btn("fermer", "Annuler", { classe: "discret" })}${btn("r-ok", "Enregistrer", { icone: "check", classe: "plein", off: !x.actions.length })}</footer>`;
    },
    actions: {
      "r-icone"({ i }) { this.r.icone = icone(i); },
      async "r-ajouter"() { const a = await editerAction(null, o); if (a) this.r.actions.push(a); },
      async "r-modifier"({ i }) { const a = await editerAction(this.r.actions[Number(i)], o); if (a) this.r.actions[Number(i)] = a; },
      "r-monter"({ i }) { const n = Number(i), l = this.r.actions; if (n > 0) [l[n - 1], l[n]] = [l[n], l[n - 1]]; },
      "r-oter"({ i }) { this.r.actions.splice(Number(i), 1); },
      "r-horaire"() { const h = this.r.horaire; this.r.horaire = h ? { ...h, actif: !h.actif } : { actif: true, heure: this.donnees.rHeure, jours: JOURS.map((j) => j[0]) }; },
      "r-jour"({ j }) { const l = bascule(this.r.horaire.jours, j); if (l.length) this.r.horaire.jours = l; else toast("Garde au moins un jour.", "erreur"); },
      "r-marque"({ k }) { if (k === "ecran" || k === "jeton") this.r[k] = !this.r[k]; },
      async "r-supprimer"() {
        if (!(await confirmer({ titre: `Supprimer « ${r.nom} » ?`, texte: "Les raccourcis Siri qui la lancent ne marcheront plus.", libelle: "Supprimer", danger: true }))) return;
        await vue.envoyer({ action: "routine_supprimer", id: r.id });
        this.fermer();
      },
      async "r-ok"() {
        const x = this.r, h = x.horaire ? { ...x.horaire, heure: this.donnees.rHeure } : null;
        if (h && !RE_HEURE.test(h.heure || "")) { toast("Choisis une heure.", "erreur"); return; }
        await vue.envoyer({ action: "routine", ...(neuf ? {} : { id: r.id }), nom: String(this.donnees.rNom || "").trim(), icone: x.icone, actions: x.actions.map((a) => propre(a, o)), ecran: x.ecran, jeton: x.jeton, horaire: h });
        this.fermer();
      },
    },
  });
}

// ================================================================================================ éditeur « si… alors… »
const COPIE = "Un appareil de ton réseau peut se faire passer pour ton téléphone : n'accroche rien d'important à ses allées et venues, et jamais ta sécurité.";
/** Les actions fortes (PC, app) qu'un autre que Justin pourrait provoquer, et la phrase qui le dit (la même que celle du démon). */
function risque(x, vue, o) {
  const s = x.declencheur, q = x.quoi, l = q?.action ? [q.action] : liste(liste(vue.d.routines).find((r) => r.id === q?.routine)?.actions);
  const t = l.map((a) => a.type).filter((y) => liste(o.fortes).includes(y)), qui = objet(o.qui)[s?.type];
  if (!t.length || !qui || liste(o.securite).includes(s.alerte)) return "";
  return `Attention : ${qui} peut déclencher cette automatisation sans ton code. Elle pourra alors ${[["pc", "réveiller un PC"], ["app", "démarrer ou arrêter une app"]].filter(([k]) => t.includes(k)).map((y) => y[1]).join(" et ")}.`;
}
const SI = { heure: ["Une heure", "clock"], soleil: ["Le soleil", "sunset"], mode: ["Un mode", "layers"], telephone: ["Mon téléphone", "smartphone"], pc: ["Le PC", "laptop"], alerte: ["Une alerte", "bell"], joueur: ["Un joueur Minecraft", "gamepad-2"], temperature: ["Pi trop chaud", "thermometer"] };
const TOUS = () => JOURS.map((j) => j[0]);
const departSi = (t, o) => ({ heure: { type: "heure", heure: "07:30", jours: TOUS() }, soleil: { type: "soleil", quand: "coucher", decalage: 0, jours: TOUS() }, mode: { type: "mode", mode: "nuit" }, telephone: { type: "telephone", sens: "arrivee" },
  pc: { type: "pc", sens: "allume" }, alerte: { type: "alerte", alerte: liste(o.alertes)[0]?.id }, joueur: { type: "joueur" }, temperature: { type: "temperature", seuil: 75 } })[t];
function champsSi(d, o) {
  const s = d.x.declencheur, p = (k, l, titre) => groupe(titre, puces("s-set", l, s[k], titre, ` data-k="${k}"`));
  switch (s.type) {
    case "heure": return `<label class="qr-heure"><span>À</span><input class="champ" type="time" value="${esc(d.donnees.sHeure)}" data-champ="sHeure" data-rendre aria-label="Heure"></label>${joursHtml("s-jour", s.jours)}`;
    case "soleil": return p("quand", [["lever", "Lever", "sunrise"], ["coucher", "Coucher", "sunset"]], "Moment") + p("decalage", liste(o.decalages).map((m) => [m, m ? `${m > 0 ? "+" : "−"}${Math.abs(m)} min` : "Pile"]), "Décalage") + joursHtml("s-jour", s.jours);
    case "mode": return p("mode", liste(o.modes).map((m) => [m.id, m.nom]), "La tour passe en mode") + `<p class="note-fine">${ic("info")}Si ce mode vient d'un raccourci Siri ou du départ de ton téléphone, elle ne fait que ce que ce lanceur a le droit de faire ; le reste est sauté, et le journal le dit.</p>`;
    case "telephone": return p("sens", [["arrivee", "Il arrive"], ["depart", "Il part"]], "Quand") + `<p class="note-fine">${ic("info")}${COPIE}</p>` + (o.telephone ? "" : `<p class="bandeau warn">${ic("triangle-alert")}Le suivi du téléphone est éteint : rien ne partira. <a href="#/routines/presence">Le régler</a></p>`);
    case "pc": return p("sens", [["allume", "Il s'allume"], ["eteint", "Il s'éteint"]], "Quand") + `<p class="note-fine">${ic("info")}Si un raccourci Siri l'a réveillé, elle ne fait que ce que ce raccourci a le droit de faire.</p>`;
    case "alerte": return p("alerte", liste(o.alertes).map((a) => [a.id, a.nom]), "Type d'alerte") + (liste(o.securite).includes(s.alerte) ? `<p class="note-fine">${ic("shield-check")}Alerte de sécurité : elle ne peut que t'envoyer une notification, car n'importe qui peut la provoquer.</p>` : "");
    case "temperature": return p("seuil", liste(o.seuils).map((t) => [t, `${t} °C`]), "À partir de") + `<p class="note-fine">${ic("info")}Elle ne repart qu'une fois le Pi redescendu de 5 °C.</p>`;
    default: return `<p class="texte">Quand quelqu'un se connecte au serveur Minecraft.</p>`;
  }
}
function editerAuto(vue, a) {
  const oa = objet(vue.d.options), o = { ...oa, ...objet(vue.d.options_autos) }, neuf = !a;
  const x = a ? copie(a) : { nom: "", declencheur: null, quoi: null, delai_min: 5, vacances: false, absent: true, tiers: false };
  ouvrir({
    classe: "large rt-dlg", x, donnees: { sNom: x.nom, sHeure: x.declencheur?.heure || "07:30" },
    rendu(d) {
      const s = d.x.declencheur, q = d.x.quoi, r = q?.routine && liste(vue.d.routines).find((y) => y.id === q.routine), danger = risque(d.x, vue, o);
      return `${enteteDialogue(neuf ? "Nouvelle automatisation" : "Modifier l'automatisation", { icone: "zap" })}<div class="dlg-corps rt-corps">
        <div class="jn-reglage"><p>Nom</p>${champ("sNom", d.donnees.sNom, { max: 30, placeholder: "Lumière du soir", label: "Nom de l'automatisation" })}</div>
        <h3 class="rt-si"><em>Si</em><span>${s ? esc(phraseSi(s.type === "heure" ? { ...s, heure: d.donnees.sHeure } : s, o)) : "…"}</span></h3>
        ${puces("s-type", Object.entries(SI).map(([t, [nom, i]]) => [t, nom, i]), s?.type, "Déclencheur")}
        ${s ? champsSi(d, o) : ""}
        <h3 class="rt-si"><em>Alors</em><span>${r ? `lancer « ${esc(r.nom)} »` : q?.action ? esc(phrase(q.action, oa)) : "…"}</span></h3>
        ${liste(vue.d.routines).length ? groupe("Une routine", puces("s-routine", vue.d.routines.map((y) => [y.id, y.nom, icone(y.icone)]), q?.routine, "Routine")) : ""}
        <div class="actions">${btn("s-action", q?.action ? "Changer l'action" : "Une seule action", { icone: q?.action ? "pencil" : "plus" })}</div>
        ${danger ? `<div class="rt-danger"><p class="bandeau warn">${ic("triangle-alert")}${esc(danger)}</p>${option("Permettre quand même", "Sans ça, elle ne peut pas être enregistrée.", interrupteur("s-marque", d.x.tiers, { k: "tiers" }, "Permettre quand même"))}</div>` : ""}
        ${groupe("Pas deux fois en moins de", puces("s-delai", liste(o.delais).map((m) => [m, minutes(m)]), d.x.delai_min, "Délai minimal"))}
        ${option("Aussi en mode Absent", "", interrupteur("s-marque", d.x.absent, { k: "absent" }, "Aussi en mode Absent"))}
        ${option("Aussi en mode Vacances", "", interrupteur("s-marque", d.x.vacances, { k: "vacances" }, "Aussi en mode Vacances"))}
        ${neuf ? "" : `<div class="actions">${btn("s-supprimer", "Supprimer", { icone: "trash-2", classe: "discret danger-texte" })}</div>`}
      </div><footer class="dlg-pied">${btn("fermer", "Annuler", { classe: "discret" })}${btn("s-ok", "Enregistrer", { icone: "check", classe: "plein", off: !s || !q || Boolean(danger) && !d.x.tiers })}</footer>`;
    },
    actions: {
      "s-type"({ v }) { if (SI[v] && this.x.declencheur?.type !== v) { this.x.declencheur = departSi(v, o); this.x.tiers = false; } },
      "s-set"({ k, v }) { this.x.tiers = false; this.x.declencheur[k] = ["decalage", "seuil"].includes(k) ? Number(v) : v; },
      "s-jour"({ j }) { const l = bascule(this.x.declencheur.jours, j); if (l.length) this.x.declencheur.jours = l; else toast("Garde au moins un jour.", "erreur"); },
      "s-routine"({ v }) { this.x.quoi = { routine: v }; this.x.tiers = false; },
      async "s-action"() { const b = await editerAction(this.x.quoi?.action || null, oa, true); if (b) { this.x.quoi = { action: b }; this.x.tiers = false; } },
      "s-delai"({ v }) { this.x.delai_min = Number(v); },
      "s-marque"({ k }) { if (["absent", "vacances", "tiers"].includes(k)) this.x[k] = !this.x[k]; },
      async "s-supprimer"() {
        if (!(await confirmer({ titre: `Supprimer « ${a.nom} » ?`, texte: "La routine qu'elle lance, elle, reste.", libelle: "Supprimer", danger: true }))) return;
        await vue.envoyer({ action: "auto_supprimer", id: a.id });
        this.fermer();
      },
      async "s-ok"() {
        const y = this.x, s = y.declencheur.type === "heure" ? { ...y.declencheur, heure: this.donnees.sHeure } : y.declencheur;
        if (s.type === "heure" && !RE_HEURE.test(s.heure || "")) { toast("Choisis une heure.", "erreur"); return; }
        await vue.envoyer({ action: "auto", ...(neuf ? {} : { id: a.id }), nom: String(this.donnees.sNom || "").trim(), declencheur: s, quoi: y.quoi.action ? { action: propre(y.quoi.action, oa) } : { routine: y.quoi.routine }, delai_min: y.delai_min, vacances: y.vacances, absent: y.absent, tiers: Boolean(risque(y, vue, o)) && y.tiers });
        this.fermer();
      },
    },
  });
}

// ================================================================================================ onglets
function carteRoutine(r, o) {
  const c = r.en_cours, l = liste(r.actions), rate = l.find((a) => a.ok === false);
  return `<li class="carte rt-routine${c ? " cours" : ""}" data-cle="rt-r-${r.id}"><button type="button" class="rt-lancer" data-action="${c ? "rt-arreter" : "rt-lancer"}" data-id="${r.id}" aria-label="${c ? "Arrêter" : "Lancer"} ${esc(r.nom)}">${ic(c ? "square" : icone(r.icone))}</button>
    <button type="button" class="rt-corps-carte" data-action="rt-modifier" data-id="${r.id}"><b>${esc(r.nom)}</b><small>${c ? `Étape ${Number(c.etape)} sur ${Number(c.sur)} : ${esc(phrase(l[c.etape - 1], o))}` : l.map((a) => esc(phrase(a, o))).join(" · ")}</small>
      <span class="rt-marques">${r.prochaine ? `<i>${ic("clock")}${esc(quand(r.prochaine))}</i>` : ""}${r.ecran ? `<i>${ic("tv")}Écran</i>` : ""}${r.jeton ? `<i>${ic("mic")}Siri</i>` : ""}${rate ? `<i class="rate">${ic("triangle-alert")}${esc(rate.raison)}</i>` : ""}</span></button>${ic("chevron-right", "pale")}</li>`;
}
function ongletRoutines(vue) {
  const l = liste(vue.d.routines), o = objet(vue.d.options), j = liste(vue.d.journal), noms = l.map((r) => r.nom), m = liste(vue.d.modeles).filter((x) => !noms.includes(x.nom));
  return `<div class="jn-deux"><div class="rt-col">
    ${l.length ? `<ul class="rt-liste">${l.map((r) => carteRoutine(r, o)).join("")}</ul>` : bloc("vide", "workflow", "Un appui, plusieurs choses", `<p class="texte">Une routine fait plusieurs actions dans l'ordre : couper la musique, allumer la veilleuse, attendre, passer en mode Nuit. Pars d'un modèle, ou crée la tienne.</p>`)}
    <div class="actions">${btn("rt-creer", "Nouvelle routine", { icone: "plus", classe: "plein", off: l.length >= (o.bornes?.routines || 20) })}</div></div>
    <div class="rt-col">${m.length ? bloc("modeles", "sparkles", "Modèles", `<div class="rt-modeles">${m.map((x) => `<button type="button" data-action="rt-modele" data-nom="${esc(x.nom)}">${ic(icone(x.icone))}<span><b>${esc(x.nom)}</b><small>${liste(x.actions).map((a) => esc(phrase(a, o))).join(" · ")}</small></span>${ic("plus")}</button>`).join("")}</div>`) : ""}
    ${bloc("journal", "history", "Dernières exécutions", j.length ? `<ul class="rt-journal">${j.slice(0, vue.donnees.rtTout ? 100 : 8).map((x, i) => `<li data-cle="rj-${Number(x.t)}-${i}" class="${x.ok ? "" : "rate"}">${ic(x.ok ? "circle-check" : "triangle-alert")}<span><b>${esc(x.nom)}</b> <em>${esc(x.par)}</em><small>${esc(x.texte)}</small></span><time>${esc(ilYA(x.t))}</time></li>`).join("")}</ul>
      <div class="actions">${j.length > 8 ? btn("rt-tout", vue.donnees.rtTout ? "Réduire" : "Tout voir", { classe: "discret" }) : ""}${btn("rt-effacer", "Effacer", { icone: "trash-2", classe: "discret" })}</div>` : `<p class="texte">Rien encore.</p>`)}</div></div>`;
}
function carteAuto(vue, a, o, oa) {
  const q = objet(a.quoi), quoi = q.routine ? `lancer « ${liste(vue.d.routines).find((r) => r.id === q.routine)?.nom || "routine disparue"} »` : phrase(q.action, oa);
  return `<li class="carte rt-auto${a.actif && !a.pause ? "" : " off"}" data-cle="rt-a-${a.id}"><button type="button" class="rt-corps-carte" data-action="rt-auto" data-id="${a.id}"><b>${esc(a.nom)}</b>
      <span class="rt-ligne"><em>Si</em><span>${esc(phraseSi(a.declencheur, o))}</span></span><span class="rt-ligne"><em>Alors</em><span>${esc(quoi)}</span></span>${liste(a.sautees).length ? `<span class="rt-marques"><i class="rate">${ic("triangle-alert")}Sautera : ${esc(a.sautees.map((t) => (TYPES[t]?.[0] || t).toLowerCase()).join(", "))}. Ouvre-la pour le permettre.</i></span>` : a.tiers ? `<span class="rt-marques"><i class="rate">${ic("users")}D'autres que toi peuvent la déclencher</i></span>` : ""}${a.prochaine ? `<span class="rt-marques"><i>${ic("clock")}${esc(quand(a.prochaine))}</i></span>` : ""}</button>${interrupteur("rt-auto-actif", a.actif, { id: a.id }, `Activer ${a.nom}`)}
      ${a.pause ? `<div class="bandeau warn">${ic("triangle-alert")}En pause${a.pause.t ? `, ${esc(ilYA(a.pause.t))}` : ""} : ${a.pause.raison === "boucle" ? "elle se relançait elle-même, ou rallumait le PC dès qu'il s'éteint." : "3 échecs de suite."}<div class="actions">${btn("rt-reprendre", "Relancer", { icone: "play", d: { id: a.id } })}</div></div>` : ""}</li>`;
}
function ongletAutos(vue) {
  const oa = objet(vue.d.options), o = { ...oa, ...objet(vue.d.options_autos) }, l = liste(vue.d.autos);
  return `<div class="jn-deux"><div class="rt-col">${l.length ? `<ul class="rt-liste">${l.map((a) => carteAuto(vue, a, o, oa)).join("")}</ul>`
    : bloc("a-vide", "zap", "La tour réagit seule", `<p class="texte">Par exemple : si le soleil se couche, allumer la veilleuse. Si mon téléphone arrive, lancer « Je rentre ».</p>`)}
    <div class="actions">${btn("rt-auto-creer", "Nouvelle automatisation", { icone: "plus", classe: "plein", off: l.length >= (o.max || 20) })}</div></div>
    <div class="rt-col">${bloc("suspendre", "pause", "Tout suspendre", `<p class="texte">Plus rien de cette page ne se lance tout seul : automatisations, routines à heure fixe, mode Absent automatique, sauvegarde de la nuit, réveil et extinction du PC. Les boutons, eux, marchent toujours.</p>
      <div class="actions">${vue.d.suspendu ? btn("rt-suspendre", "Tout reprendre", { icone: "play", classe: "plein", d: { v: 0 } }) : btn("rt-suspendre", "Tout suspendre", { icone: "pause", d: { v: 1 } })}</div>`)}
    ${bloc("garde", "shield-check", "Garde-fous", `<ul class="rt-puces-texte"><li>Rien ne part au démarrage de la tour. Ce qui a été manqué est perdu, sauf une heure passée depuis moins de 5 minutes.</li><li>Une automatisation qui se relancerait elle-même est coupée. Deux peuvent s'enchaîner, pas trois.</li><li>Au plus ${Number(o.par_heure)} départs par heure et ${Number(o.par_jour)} par jour pour chacune.</li><li>Réveiller un PC, démarrer ou arrêter une app : si quelqu'un d'autre que toi peut provoquer le déclencheur, il faut le permettre à part. Une alerte de sécurité ne peut que te prévenir.</li><li>Un message ou une veilleuse que tu n'as pas lancé toi-même compte comme un raccourci Siri : 15 minutes pour un message, 60 pour la veilleuse, en nombre limité.</li><li>Après 3 échecs de suite, elle se met en pause.</li></ul>`)}</div></div>`;
}
function ongletPresence(vue) {
  const p = vue.p;
  if (!p) return `<div class="jn-une"><section class="carte bloc" data-cle="rt-p-code"><div class="qr-vide"><span class="rc-ic">${ic("smartphone")}</span><p><b>${esc(vue.pErreur || "Les allées et venues demandent ton code.")}</b><br>L'écran de la tour ne les montre jamais.</p></div><div class="actions">${btn("rt-p-lire", "Ouvrir", { icone: "lock-open", classe: "plein" })}</div></section></div>`;
  const r = objet(p.reglages), l = liste(p.appareils), h = liste(p.historique), e = p.etat, d = vue.donnees;
  const heure = (k, nom) => `<label class="qr-heure"><span>${nom}</span><input class="champ" type="time" value="${esc(d[k] ?? r[k])}" data-champ="${k}" data-rendre aria-label="${nom}"></label>`;
  const change = (d.nuit_debut ?? r.nuit_debut) !== r.nuit_debut || (d.nuit_fin ?? r.nuit_fin) !== r.nuit_fin;
  return `<div class="jn-deux"><div class="rt-col">${bloc("tel", "smartphone", "Mon téléphone", `
      <button type="button" class="rt-choisir" data-action="rt-p-choisir">${ic("smartphone")}<span><b>${p.telephone ? esc(p.telephone.nom) : "Désigner mon téléphone"}</b><small>${p.telephone ? `vu ${esc(ilYA(p.telephone.derniere_vue))}` : l.length ? "parmi les appareils de la maison" : "reconnais-le d'abord dans Réseau"}</small></span>${ic("chevron-right")}</button>
      ${option("Suivre ses arrivées et départs", r.actif ? (e ? `${e.present ? "À la maison" : "Parti"}${e.depuis ? ` : ${esc(quand(e.depuis))}` : ""}.` : "Pas encore vu depuis que le suivi est allumé.") : "D'après le relevé du réseau que la tour fait déjà toutes les 5 minutes.", interrupteur("rt-p", r.actif, { k: "actif" }, "Suivre ses arrivées et départs"))}
      <p class="note-fine">${ic("info")}C'est un indice, pas une preuve : un iPhone en veille ne répond pas toujours. Sur l'iPhone, mets l'adresse Wi-Fi privée de ce réseau sur « Fixe », sinon il aura l'air parti.</p>
      <p class="note-fine">${ic("shield-check")}${COPIE}</p>`)}
    ${bloc("absent", "door-open", "Mode Absent tout seul", `
      ${option("Passer en mode Absent quand il part", "Seulement depuis le mode Normal. À son retour, la tour reprend le mode d'avant, sauf si tu en as choisi un entre-temps. Si tu mets Absent toi-même (bouton, Siri, « Je pars ») dans les 30 minutes avant de partir, il finit aussi à ton retour ; mis plus tôt, il reste.", interrupteur("rt-p", r.absent_auto, { k: "absent_auto" }, "Passer en mode Absent quand il part"))}
      ${groupe("Parti depuis", puces("rt-p-minutes", liste(p.minutes).map((m) => [m, minutes(m)]), r.minutes, "Parti depuis"))}
      ${groupe("Jamais entre", `<div class="rt-heures">${heure("nuit_debut", "De")}${heure("nuit_fin", "à")}</div>${change ? btn("rt-p-nuit", "Enregistrer", { icone: "check", classe: "plein" }) : ""}<small class="rt-aide">La nuit, le téléphone dort et ne répond plus : il n'est pas parti.</small>`)}
      <p class="note-fine">${ic("users")}La tour ne suit que ce téléphone : s'il part et que quelqu'un d'autre reste, l'écran et la musique s'éteignent quand même.</p>`)}</div>
    <div class="rt-col">${bloc("hist", "history", "Historique", `
      ${option("Garder les arrivées et départs", `Sur la tour seulement, ${Number(p.jours)} jours au plus. Jamais sur l'écran, ni dans un rapport, ni dans la sauvegarde. ${r.historique ? "Éteindre cette case efface aussi ce qui a été gardé." : "Historique éteint : les actions que tes allées et venues déclenchent laissent quand même leur heure dans le journal d'activité, sans dire pourquoi, jusqu'à « Effacer » (30 jours au plus)."}`, interrupteur("rt-p", r.historique, { k: "historique" }, "Garder les arrivées et départs"))}
      ${h.length ? `<ul class="rt-journal">${h.slice(0, d.rtHist ? 400 : 12).map((x) => `<li data-cle="ph-${Number(x.t)}">${ic(x.present ? "house" : "door-open")}<span><b>${x.present ? "Arrivé" : "Parti"}</b></span><time>${esc(quand(x.t))}</time></li>`).join("")}</ul><div class="actions">${h.length > 12 ? btn("rt-hist", d.rtHist ? "Réduire" : "Tout voir", { classe: "discret" }) : ""}${btn("rt-p-effacer", "Effacer l'historique", { icone: "trash-2", classe: "discret danger-texte" })}</div>` : `<p class="texte">Rien d'enregistré.</p>${r.historique ? "" : `<div class="actions">${btn("rt-p-effacer", "Effacer", { icone: "trash-2", classe: "discret danger-texte" })}</div>`}`}`)}</div></div>`;
}
function blocPhotos(vue, ph, cle) {
  const s = ph.nombre > 1 ? "s" : "";
  return bloc("q-photos", "images", "Photos du cadre", `
      ${cle("photos", "actif", "Les archiver sur le PC", "Dans une archive à part, après une sauvegarde de la configuration réussie, et seulement si les photos ont changé.")}
      ${groupe("Archives gardées sur le PC", puces("rt-q-garder", liste(ph.choix).map((n) => [n, String(n)]), ph.garder, "Archives gardées"))}
      ${ph.en_cours ? `<p class="bandeau accent">${ic("loader-circle", "tourne")}En cours : ${esc(ph.etape || "")}</p>` : ""}
      ${ph.derniere ? `<p class="rt-aide">${ic("circle-check")}<span>${esc(quand(ph.derniere.t))} : ${Number(ph.derniere.nombre)} photo${ph.derniere.nombre > 1 ? "s" : ""}, ${octets(ph.derniere.taille)}${ph.a_jour ? `, à jour${ph.derniere.illisibles ? `, sauf ${Number(ph.derniere.illisibles)} photo${ph.derniere.illisibles > 1 ? "s" : ""} illisible${ph.derniere.illisibles > 1 ? "s" : ""}` : ""}.` : ". Des photos ont changé depuis."}</span></p>` : `<p class="rt-aide">${ic("images")}<span>${Number(ph.nombre)} photo${s} dans le cadre, jamais archivée${s}.</span></p>`}
      ${ph.derniere?.illisibles ? `<p class="bandeau warn">${ic("triangle-alert")}Illisible${ph.derniere.illisibles > 1 ? "s" : ""} sur la tour : ${liste(ph.derniere.noms).map(esc).join(", ")}${ph.derniere.illisibles > liste(ph.derniere.noms).length ? "…" : ""}. Le disque fatigue peut-être. Aucune archive plus ancienne n'a été retirée du PC ce jour-là.</p>` : ""}
      ${ph.erreur ? `<p class="bandeau warn">${ic("triangle-alert")}${esc(quand(ph.erreur.t))} : ${esc(ph.erreur.texte)} La sauvegarde de la configuration n'est pas touchée.</p>` : ""}
      <div class="actions">${btn("rt-q-photos", "Archiver maintenant", { icone: "archive", off: ph.en_cours || !ph.nombre })}</div>
      ${btn("rt-q-ou", vue.donnees.rtOu ? "Fermer" : "Où sont-elles, comment les ouvrir ?", { icone: "circle-help", classe: "discret" })}
      ${vue.donnees.rtOu ? `<p class="texte">Sur le PC, dans <code class="ju-chemin">${esc(ph.dossier || "")}</code>, sous un nom qui commence par « ydz-photos ». Elles sont chiffrées avec la même phrase que la sauvegarde. Il n'y a pas de bouton pour les remettre en place.</p><code class="rt-commande">${esc(ph.ouvrir || "")}</code>` : ""}`);
}
const OCCUPE = "Occupé, il reste allumé : un programme ouvert dans une session Windows (même verrouillée), une mise à jour, une sauvegarde, ou un autre appareil connecté à ses fichiers, en SSH ou en bureau à distance (IPv4 et IPv6). Si le PC ne répond pas clairement, il reste allumé aussi. La tour ne voit ni un téléchargement ni un serveur qui tourne sans session : dans ces cas, n'allume pas cette option.";
function ongletPc(vue) {
  const q = vue.q;
  if (!q) return `<div class="attente">${ic("loader-circle", "tourne")}</div>`;
  const s = objet(q.sauvegarde), d = vue.donnees, nom = esc(q.pc || "le PC");
  const suite = (x) => `${x.actif && x.prochaine ? `<p class="rt-aide">${ic("clock")}<span>Prochaine fois : ${esc(quand(x.prochaine))}</span></p>` : ""}${x.dernier ? `<p class="rt-aide ${x.dernier.ok ? "" : "rate"}">${ic(x.dernier.ok ? "circle-check" : "triangle-alert")}<span>${esc(quand(x.dernier.t))} : ${esc(x.dernier.texte)}</span></p>` : ""}`;
  const horaire = (b, x) => { const k = `pcHeure_${b}`, v = d[k] ?? x.heure; return `<div class="ju-heure"><label class="qr-heure"><span>À</span><input class="champ" type="time" value="${esc(v)}" data-champ="${k}" data-rendre aria-label="Heure"></label>${v !== x.heure && RE_HEURE.test(v) ? btn("rt-q-heure", "Enregistrer", { icone: "check", classe: "plein", d: { b } }) : ""}</div>${joursHtml("rt-q-jour", x.jours, ` data-b="${b}"`)}`; };
  const cle = (b, k, titre, aide) => option(titre, aide, interrupteur("rt-q", objet(q[b])[k] === true, { b, k }, titre));
  const manque = q.extinction_possible ? "" : `<p class="note-fine">${ic("info")}L'extinction à distance n'est pas configurée : <a href="#/reseau">Réseau</a>, sur la carte du PC.</p>`;
  return `<div class="jn-deux"><div class="rt-col">${bloc("q-nuit", "moon", "Sauvegarde de la nuit", `
      ${q.sauvegarde_configuree ? "" : `<p class="bandeau">${ic("info")}Allume d'abord la sauvegarde vers le PC : <a href="#/reglages/sauvegarde">Réglages › Sauvegarde</a>.</p>`}
      ${cle("sauvegarde", "actif", "Réveiller le PC pour la faire", "La tour le réveille s'il est éteint, attend 5 minutes au plus, puis fait la sauvegarde habituelle et sa vérification. Une sauvegarde de moins de 12 heures suffit : celle de la nuit, ou celle de ton horaire habituel, saute alors son tour.")}
      ${s.actif ? `${horaire("sauvegarde", s)}${cle("sauvegarde", "reeteindre", "Le rééteindre après", `Seulement si la tour l'a réveillé elle-même, si personne ne l'a demandé allumé, et s'il est libre. ${OCCUPE}`)}${cle("sauvegarde", "vacances", "Aussi en mode Vacances", "")}` : ""}
      ${q.en_cours === "sauvegarde" ? `<p class="bandeau accent">${ic("loader-circle", "tourne")}En cours : ${esc(q.etape || "")}</p>` : ""}${suite(s)}`)}
    ${blocPhotos(vue, objet(q.photos), cle)}</div>
    <div class="rt-col">${bloc("q-reveil", "sunrise", `Réveiller ${nom}`, `${cle("reveil", "actif", "À heure fixe", "")}${objet(q.reveil).actif ? `${horaire("reveil", q.reveil)}${cle("reveil", "vacances", "Aussi en mode Vacances", "")}` : ""}${suite(objet(q.reveil))}`)}
    ${bloc("q-off", "power", `Éteindre ${nom}`, `${cle("extinction", "actif", "À heure fixe, s'il est libre", `${OCCUPE} Tu liras ici pourquoi.`)}${objet(q.extinction).actif ? horaire("extinction", q.extinction) : ""}${manque}${suite(objet(q.extinction))}`)}</div></div>`;
}
const RENDUS = { routines: ongletRoutines, autos: ongletAutos, presence: ongletPresence, pc: ongletPc };

const vue = {
  donnees: {}, d: null, p: null, q: null, luA: 0, luDe: "", erreur: "", pErreur: "",
  rendu(args) {
    const o = RENDUS[args[0]] ? args[0] : "routines", tete = entete("Routines");
    if (!this.d) return `${tete}${this.erreur ? vide("workflow", "Page indisponible", esc(this.erreur)) : `<div class="attente">${ic("loader-circle", "tourne")}</div>`}`;
    if (this.d.reduit) return `${tete}${boutons().length ? `<div class="rt-boutons">${boutons().map(bouton).join("")}</div>` : ""}
      ${bloc("reduit", "lock", "Les régler", `<p class="texte">Cet écran ne montre que les routines marquées pour lui. Les autres, et tous les réglages, se voient et se changent depuis ton téléphone ou ton PC, avec ton code.</p>`)}`;
    const nav = `<nav class="jn-onglets rt-onglets" aria-label="Routines">${ONGLETS.map(([id, nom, i]) => `<a href="#/routines/${id}" class="${id === o ? "actif" : ""}"${id === o ? ' aria-current="page"' : ""}>${ic(i)}<span>${nom}</span></a>`).join("")}</nav>`;
    return `${tete}${nav}${this.d.suspendu ? `<p class="bandeau warn" data-cle="rt-susp">${ic("pause")}Tout est suspendu : rien ne se lance tout seul.${o === "autos" ? "" : ` <a href="#/routines/autos">Reprendre</a>`}</p>` : ""}${RENDUS[o](this)}`;
  },
  async charger(args) {
    const o = args[0] || "routines";
    if (this.d && this.luDe === o && Date.now() - this.luA < RELIRE_MS) return;
    this.luA = Date.now(); this.luDe = o;
    try {
      this.d = await lire("/api/routines"); this.erreur = "";
      if (this.d.reduit) return;
      if (o === "presence" && (session.auth.connecte || session.demo)) this.p = await lire("/api/presence");
      if (o === "pc") this.q = await lire("/api/pc-auto");
    } catch (e) { if (!this.d) this.erreur = e.message || "Lecture impossible."; }
  },
  sortir() { Object.assign(this, { donnees: {}, d: null, p: null, q: null, luA: 0, luDe: "", pErreur: "" }); },
  async envoyer(corps) {
    this.d = await agir("/api/routines", corps);
    this.luA = Date.now();
    toast(typeof this.d.texte === "string" ? this.d.texte.slice(0, 300) : "C'est fait.", "ok");
    rendre();
  },
  async presence(corps) { this.p = await agir("/api/presence", { action: "regler", ...corps }); this.luA = Date.now(); rendre(); },
  async pc(corps) { this.q = await agir("/api/pc-auto", corps); this.luA = Date.now(); rendre(); },
  actions: {
    ...actionsRoutines,
    "rt-creer"() { editerRoutine(this, {}); },
    "rt-modele"({ nom }) { const m = liste(this.d.modeles).find((x) => x.nom === nom); if (m) editerRoutine(this, m); },
    "rt-modifier"({ id }) { const r = liste(this.d.routines).find((x) => x.id === id); if (r) editerRoutine(this, r); },
    async "rt-lancer"({ id }) { try { await this.envoyer({ action: "lancer", id }); } catch (e) { this.luA = 0; throw e; } },
    async "rt-arreter"({ id }) { await this.envoyer({ action: "arreter", id }); },
    "rt-tout"() { this.donnees.rtTout = !this.donnees.rtTout; },
    "rt-hist"() { this.donnees.rtHist = !this.donnees.rtHist; },
    "rt-q-ou"() { this.donnees.rtOu = !this.donnees.rtOu; },
    async "rt-effacer"() { if (await confirmer({ titre: "Effacer ce journal ?", texte: "Les routines ne changent pas.", libelle: "Effacer" })) await this.envoyer({ action: "journal_effacer" }); },
    "rt-auto-creer"() { editerAuto(this, null); },
    "rt-auto"({ id }) { const a = liste(this.d.autos).find((x) => x.id === id); if (a) editerAuto(this, a); },
    async "rt-auto-actif"({ id }) { const a = liste(this.d.autos).find((x) => x.id === id); if (a) await this.envoyer({ action: "auto", id, actif: !a.actif }); },
    async "rt-reprendre"({ id }) { await this.envoyer({ action: "auto_reprendre", id }); },
    async "rt-suspendre"({ v }) { await this.envoyer({ action: "suspendre", actif: v === "1" }); },
    async "rt-p-lire"() { try { this.p = await lire("/api/presence"); this.pErreur = ""; } catch (e) { if (e.code !== "annule") this.pErreur = e.message; } },
    async "rt-p-choisir"() {
      const l = liste(this.p.appareils);
      if (!l.length) { toast("Reconnais d'abord ton téléphone dans Réseau.", "erreur"); return; }
      const mac = await choisir({ titre: "Quel est ton téléphone ?", valeur: this.p.reglages.mac, options: l.map((a) => ({ valeur: a.mac, nom: a.nom, aide: `${a.en_ligne ? "Présent" : "Absent"} · ${a.mac.toUpperCase()}` })) });
      if (mac) await this.presence({ mac });
    },
    async "rt-p"({ k }) { if (["actif", "absent_auto", "historique"].includes(k)) await this.presence({ [k]: !this.p.reglages[k] }); },
    async "rt-p-minutes"({ v }) { await this.presence({ minutes: Number(v) }); },
    async "rt-p-nuit"() { const r = this.p.reglages, d = this.donnees; await this.presence({ nuit_debut: d.nuit_debut ?? r.nuit_debut, nuit_fin: d.nuit_fin ?? r.nuit_fin }); delete d.nuit_debut; delete d.nuit_fin; },
    async "rt-p-effacer"() {
      if (!(await confirmer({ titre: "Effacer les traces de tes allées et venues ?", texte: "Partent aussi les lignes que tes allées et venues ont laissées ailleurs : journal des routines, journal d'activité, alertes, tâches. Il n'en existe aucune autre copie.", libelle: "Effacer", danger: true }))) return;
      this.p = await agir("/api/presence", { action: "effacer" });
      toast("Effacé.", "ok");
    },
    async "rt-q"({ b, k }) { await this.pc({ action: "regler", [b]: { [k]: objet(this.q[b])[k] !== true } }); },
    async "rt-q-heure"({ b }) { const k = `pcHeure_${b}`; if (RE_HEURE.test(this.donnees[k] || "")) { await this.pc({ action: "regler", [b]: { heure: this.donnees[k] } }); delete this.donnees[k]; } },
    async "rt-q-jour"({ b, j }) { const l = bascule(objet(this.q[b]).jours, j); if (l.length) await this.pc({ action: "regler", [b]: { jours: l } }); else toast("Garde au moins un jour.", "erreur"); },
    async "rt-q-garder"({ v }) { await this.pc({ action: "regler", photos: { garder: Number(v) } }); },
    async "rt-q-photos"() { await this.pc({ action: "photos_lancer" }); toast("Archive des photos lancée.", "ok"); this.luA = 0; },
  },
};
export default vue;

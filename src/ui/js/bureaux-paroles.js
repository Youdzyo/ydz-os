// YDZ — « Les Bureaux de Claude » : ce que disent les personnages (1.0.39).
//
// Les bulles montrent du texte. Quand l'agent a quelque chose de précis à dire, c'est ce que le démon en sait
// (/api/etat) : sa tâche, son étape en cours, son résultat, sa question ou son erreur. Sinon, une petite phrase de
// bureau — qui ne prétend rien sur l'état de la tour, sauf si la scène le lui a donné (contexte.tour).
//
// Tout texte venu des données passe par propre() / court() : une chaîne seulement, sans caractères de contrôle, de
// longueur bornée. Il n'est jamais inséré dans la page : la scène le dessine sur son canvas (fillText).

// caractères de contrôle, retours à la ligne, marques invisibles et marques de sens d'écriture
// (construit à partir des numéros des caractères : aucun caractère invisible n'est écrit dans ce fichier)
const INVISIBLES = new RegExp("[" + [[0x00, 0x1F], [0x7F, 0x9F], [0x200B, 0x200F], [0x2028, 0x202E], [0x2060, 0x2069], [0xFEFF, 0xFEFF]]
  .map(([de, a]) => String.fromCharCode(de) + "-" + String.fromCharCode(a)).join("") + "]+", "g");

/** Texte sûr à afficher : une chaîne (sinon ""), sans caractères de contrôle, espaces resserrés, max caractères. */
export function propre(v, max = 160) {
  if (typeof v !== "string") return "";
  const s = v.slice(0, 600).replace(INVISIBLES, " ").replace(/\s+/g, " ").trim();
  return s.length > max ? s.slice(0, max).trim() : s;
}

/** Version « à dire » : max caractères au plus, coupée sur un mot et suivie de « … » ; un mot interminable est coupé. */
export function court(v, max = 66) {
  let s = propre(v, 400).replace(/\S{19,}/g, (mot) => mot.match(/.{1,16}/g).join(" "));
  if (s.length <= max) return s;
  s = s.slice(0, Math.max(1, max - 1));
  const i = s.lastIndexOf(" ");
  return (i > max * 0.55 ? s.slice(0, i) : s).replace(/[\s,;:.!?…-]+$/, "") + "…";
}

/** Le temps de lire une phrase, en secondes. */
export const dureeLecture = (phrase) => Math.max(2.2, Math.min(5.2, 1.5 + String(phrase).length * 0.055));

const au = (liste, n) => liste[Math.abs(Math.trunc(n) || 0) % liste.length];
const point = (s) => (/[.…!?]$/.test(s) ? s : s + ".");

// Petites conversations entre deux collègues qui n'ont rien de précis à se dire : quatre répliques, le visiteur
// commence. Rien ici n'affirme quoi que ce soit sur la tour.
const PAPOTAGES = [
  ["Rien à faire de ton côté ?", "Non, j'attends une tâche.", "Pareil. Ça ne va pas tarder.", "J'espère !"],
  ["Un tour à la fontaine ?", "Tout à l'heure, merci.", "Comme tu veux !", "À plus tard."],
  ["Tu saurais relancer un service ?", "Bien sûr, demande-moi.", "Noté, merci !", "De rien."],
  ["J'ai rangé mes notes.", "Moi, mon bureau.", "Prêts pour la suite.", "Toujours prêts !"],
  ["C'est calme, aujourd'hui.", "Profitons-en.", "Tu fais quoi ?", "Je relis mes dernières tâches."],
  ["Le patron est dans son bureau ?", "Oui, porte fermée.", "Il sort dès qu'on a un souci.", "Bon à savoir !"],
  ["Tu préfères quelle tâche, toi ?", "Vérifier que tout va bien.", "Moi, chercher ce qui cloche.", "On se complète !"],
];

export const PAROLES = {
  /** La tâche est finie : il se lève, confettis. */
  fini: () => "Terminé !",

  /** En jetant son post-it dans la poubelle (1.0.41 ; avant, en le collant au tableau) : la tâche qu'il vient de finir. */
  postit: (p) => (p.tache ? "Fait : " + court(p.tache, 54) : "Et une tâche de plus !"),

  /** Le patron, en collant au tableau le post-it d'une tâche qu'on vient de confier (1.0.41). */
  commande: (p) => "Pour " + (court(p.nom, 20) || "toi") + " : " + (court(p.tache, 48) || "une nouvelle tâche."),

  /** 1.0.54 — la tour chauffe (la température réelle du nœud le plus chaud, ou l'état de la tour) : une réplique, rare. */
  chaud: (n) => au(["Il fait chaud ici…", "Ouf, la tour chauffe…", "On ouvrirait bien une fenêtre.", "Quelqu'un a vu le ventilateur ?"], n),

  /**
   * 1.0.55 — on touche un agent dans la scène : il dit où il en est. mb : sa part dans la mission d'équipe en cours, s'il en
   * est. Tout ce qui vient des données (étape, tâche, résultat, part) passe par court().
   */
  clic(p, mb, n) {
    const etape = court(p.etape, 52), tache = court(p.tache, 50), dit = court(p.resultat, 56), part = court(mb?.part, 46);
    if (p.etat === "travaille") {
      if (part) return "Ma part : " + point(part);
      return etape ? "J'en suis à : " + (/[.…!?]$/.test(etape) ? etape : etape + "…") : tache ? "Je travaille sur : " + point(tache) : "Je suis dessus !";
    }
    if (p.etat === "termine") return dit ? "Fini ! " + point(dit) : tache ? "Fini : " + point(tache) : "Tâche terminée !";
    if (p.etat === "besoin_aide") return dit ? court("Ma question : " + dit, 70) : "J'attends ta réponse dans l'appli.";
    if (p.etat === "erreur") return dit ? court("Ça a échoué : " + dit, 70) : "Ma tâche a échoué : regarde dans l'appli.";
    return au(["Rien à faire pour l'instant.", "Prêt pour une tâche !", "Confie-moi une tâche dans l'appli."], n);
  },

  /** 1.0.55 — un trophée gagné : un agent le fait remarquer (nom : un nom de la liste fermée des trophées). */
  trophee: (nom, n) => { const t = court(nom, 36); return t ? au([`Nouveau trophée : ${t} !`, `Un trophée de plus : ${t} !`, `Bravo ! ${t} !`], n) : "Un nouveau trophée !"; },

  /** L'homme de ménage (1.0.41). */
  menage: { vide: "Je vide la poubelle.", poussiere: "Un peu de poussière…", propre: "Voilà, c'est propre !",
    gamelles: "De l'eau fraîche et des croquettes !", pas: "Des traces de pas… serpillière !", flaque: "Une flaque ! Je passe la serpillière.", papier: "Du papier par terre… aspirateur !",
    vitre: "Des traces sur la vitre… un coup de chiffon !" },

  /** En plein travail, à voix haute : l'étape en cours. */
  etape: (p) => { const e = court(p.etape, 58); return e && !/[.…!?]$/.test(e) ? e + "…" : e; },

  /** Un agent de l'appli Claude, debout près du tableau : ce qu'il est en train de faire. */
  distant: (p) => { const e = court(p.etape || p.tache, 58); return e && !/[.…!?]$/.test(e) ? e + "…" : e; },

  /** Devant le tableau des tâches (1.0.41 : y sont collées les tâches confiées, pas encore prises ; 1.0.48 : et le grand
   *  post-it multicolore d'une mission d'équipe, une fois sur deux on en parle). */
  tableau: (ctx, n) => (ctx.mission && n % 2 ? au(["La mission d'équipe avance.", "Toute l'équipe est sur le coup.", "Le grand post-it, c'est pour l'équipe."], n >> 1)
    : ctx.postits > 0 ? au([ctx.postits > 1 ? `${ctx.postits} tâches à prendre.` : "Une tâche à prendre.", "Le patron a collé du travail.", "Qui prend celle-là ?"], n)
    : au(["Rien à prendre pour l'instant.", "Le tableau est à jour.", "Pas de nouvelle tâche."], n)),

  /**
   * 1.0.48 — la mission d'équipe : une tâche confiée à plusieurs agents à la fois. Le patron colle au tableau un grand
   * post-it multicolore (une bande par membre), les membres se réunissent devant, chacun dit sa part, puis ils travaillent.
   * Tout ce qui vient des données (tâche, part de chacun, résultat) passe par court().
   */
  mission: {
    /** Le patron, en collant le grand post-it au tableau. */
    annonce(m, n) {
      const t = court(m?.tache, 44);
      return t ? au([`Pour toute l'équipe : ${t}`, `Mission d'équipe : ${t}`, `Tout le monde : ${t}`], n)
        : au(["Pour toute l'équipe !", "Une mission pour toute l'équipe !", "Tout le monde au tableau !"], n);
    },
    /** En réunion devant le tableau : la part de chacun (membres[].part), sinon de quoi dire qu'on en est. */
    part(mb, n) {
      const p = court(mb?.part, 40).replace(/[.!]+$/, "");
      return p ? point(au(["Je prends : ", "Moi : ", "Pour moi : "], n) + p) : au(["Je m'en occupe !", "Compte sur moi.", "Je prends ma part.", "J'en suis !"], n);
    },
    /** La réunion finie, avant de retourner chacun à son bureau. */
    depart: (n) => au(["C'est parti !", "On s'y met !", "Au travail, l'équipe !"], n),
    /** Le rapporteur, pendant la synthèse. */
    redige: "Je rédige la réponse…",
    /** La fête d'équipe, quand la mission est réussie. */
    joie: (n) => au(["Bravo l'équipe !", "Mission accomplie !", "On a réussi !", "Bien joué, tout le monde !", "Beau travail d'équipe !"], n),
    /** Le rapporteur, en décrochant le grand post-it : la réponse de l'équipe. */
    bilan: (m) => { const r = court(m?.resultat, 56); return r ? "Réponse : " + r : "Réponse envoyée !"; },
    /** Le patron, en décrochant le grand post-it : selon la fin de la mission. */
    retrait(etat, n) {
      if (etat === "erreur") return au(["La mission a échoué. Je reprends la main.", "Ça n'a pas marché : on regarde ça.", "Échec de la mission, je m'en occupe."], n);
      if (etat === "besoin_aide") return au(["L'équipe a besoin de précisions.", "Il nous manque une info : à voir dans l'appli.", "On attend ta réponse dans l'appli."], n);
      return au(["Bravo l'équipe !", "Beau travail, tout le monde !"], n);
    },
  },

  /** L'agent coincé, quand le patron est à côté de lui : sa question ou son erreur, puis de quoi relancer. k : 0, 1, 2… */
  demande(p, k) {
    const dit = court(p.resultat, 70);
    if (p.etat === "erreur") return k % 3 === 0 ? (dit ? court("Aïe : " + dit, 70) : "Aïe, ça a planté…") : au(["Je ne comprends pas l'erreur.", "Je réessaie ?"], k);
    return k % 3 === 0 ? (dit || "J'ai une question sur ma tâche.") : au(["Tu ferais quoi, toi ?", "Je ne veux pas me tromper."], k);
  },

  /** Le patron lui répond. */
  conseil: (p, k) => (p.etat === "erreur" ? au(["Voyons cette erreur.", "Ça arrive. On va trouver.", "Relance la tâche depuis l'appli."], k)
    : au(["Voyons ça ensemble.", "Bonne question.", "On attend des précisions, dans l'appli."], k)),

  /**
   * Une visite entre collègues : quatre répliques [qui, phrase] — « v » le visiteur, « q » celui qui reçoit.
   * S'il y a une tâche finie, on en parle (la tâche, puis son résultat) ; sinon on papote, selon ce qui se passe.
   */
  visite(v, q, ctx, n) {
    const a4 = ([a, b, c, d]) => [["v", a], ["q", b], ["v", c], ["q", d]];
    if (v.etat === "termine" && v.tache) return a4([point("J'ai fini : " + court(v.tache, 48)), "Et ça donne quoi ?", court(v.resultat, 70) || "Tout est en ordre.", "Bien joué !"]);
    if (q.etat === "termine" && q.tache) return a4(["Alors, " + court(q.tache, 46).replace(/[.!…]+$/, "") + " ?", court(q.resultat, 70) || "C'est fait, tout est en ordre.", "Bien joué !", "Merci !"]);
    const choix = [...PAPOTAGES];
    const plus = (t) => choix.push(t, t);                     // ce qui se passe vraiment a deux fois plus de chances
    if (ctx.tour === "ok") plus(["La tour tourne bien, aujourd'hui.", "Oui, pas une alerte.", "Pourvu que ça dure.", "Touchons du bois."]);
    if (ctx.tour === "warn" || ctx.tour === "crit") plus(["Tu as vu l'alerte sur la tour ?", "Oui, il faut regarder ça.", "C'est affiché dans l'appli.", "Espérons que ce soit vite réglé."]);
    if (ctx.nuit) plus(["Il se fait tard…", "La tour ne dort jamais.", "Nous non plus !", "Courage."]);
    if (ctx.neige) plus(["Tu as vu ? Il neige !", "J'adore décembre.", "On est mieux au chaud.", "Près des serveurs !"]);
    // 1.0.54 — la vraie météo, quand l'état la donne (ctx.meteo : une valeur d'une liste fermée, rien qui vienne des données)
    if (ctx.meteo === "pluie" || ctx.meteo === "forte") plus(["Il pleut, dehors.", "Pas un temps à sortir.", "On est bien, ici.", "Au sec, avec la tour !"]);
    if (ctx.meteo === "orage") plus(["Tu as entendu le tonnerre ?", "Oui, quel orage !", "Pourvu que le courant tienne.", "La tour a un onduleur ?"]);
    if (ctx.meteo === "brouillard") plus(["On n'y voit rien, dehors.", "Quel brouillard !", "Heureusement, le réseau passe.", "Toujours !"]);
    if (ctx.meteo === "clair" && !ctx.nuit) plus(["Beau temps, aujourd'hui.", "Oui, grand soleil.", "Une pause au soleil ?", "Après cette tâche !"]);
    if (ctx.chaud) plus(["Il fait chaud, non ?", "C'est la tour qui chauffe.", "C'est affiché dans l'appli.", "Espérons que ça redescende."]);
    if (ctx.postits > 0) plus(["Tu as vu le tableau ?", "Oui, il y a du travail.", ctx.postits > 1 ? `${ctx.postits} tâches à prendre.` : "Une tâche à prendre.", "Ça ne va pas traîner !"]);
    if (ctx.poubelle >= 3) plus(["La poubelle déborde de boules de papier.", "On a bien travaillé !", "Le ménage va passer.", "Tant mieux."]);
    if (ctx.sale >= 2) plus(["C'est sale par terre, non ?", "Oui, il y a des traces.", "Le ménage va passer.", "Vivement !"]);
    if (ctx.mission) plus(["Tu as vu le grand post-it ?", "Oui, une mission d'équipe.", "Ils sont plusieurs dessus.", "Ça va aller vite !"]);
    if (ctx.distants > 0) plus(["Un agent de l'appli est là.", "Il travaille près du tableau.", "Du renfort, c'est bien.", "Toujours !"]);
    return a4(au(choix, n));
  },
};

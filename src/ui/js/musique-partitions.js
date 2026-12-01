// YDZ — musique de fond « chill » (1.0.42) : les partitions. Partie PURE, sans navigateur : aucun son ici.
//
// Chaque morceau est écrit par le programme à partir de son numéro (la « graine ») : tonalité, tempo, grille
// d'accords jazzy, basse, batterie feutrée, mélodie, nappe, et l'ouverture du filtre au fil des parties. Même
// numéro = même morceau, à la note près. Le moteur (musique.js) se contente de jouer la liste d'événements.
//
// Aucun fichier audio, aucune musique du commerce : tout est composé ici et synthétisé dans le navigateur.
// Testé seul : securite/regression/1.0.42-musique-partitions.mjs.

export const NOMS = [
  "Pluie sur la vitre", "Café du matin", "Brume sur le canal", "Dimanche lent", "Lumière de quatre heures",
  "Chat sur le radiateur", "Thé à la menthe", "Toits de briques", "Velours", "Carnet de croquis",
  "Après l'averse", "Néons doux", "Fenêtre ouverte", "Petit déjeuner tardif", "Bibliothèque endormie",
  "Sieste au soleil", "Nuages en coton", "Ruelle tranquille", "Plaid et chocolat", "Lampe de chevet",
  "Marée basse", "Quai de gare", "Retour à vélo", "Vapeur d'été", "Ciel de craie",
  "Ombre des platanes", "Pas feutrés", "Minuit et demi", "Jardin d'hiver", "Écharpe grise",
];
export const NB_MORCEAUX = NOMS.length;

// Générateur pseudo-aléatoire à graine (mulberry32) : rapide, déterministe, assez varié pour la musique.
export function hasard(graine) {
  let a = graine >>> 0;
  const suivant = () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return {
    x: suivant,
    entre: (a0, b0) => a0 + (b0 - a0) * suivant(),
    entier: (a0, b0) => a0 + Math.floor(suivant() * (b0 - a0 + 1)),   // bornes comprises
    choix: (liste) => liste[Math.floor(suivant() * liste.length)],
    oui: (p) => suivant() < p,
  };
}

// ------------------------------------------------------------------------------------- harmonie
// Accords « sans fondamentale » (la basse la joue) : intervalles empilés vers le haut, en demi-tons.
const QUALITES = {
  maj7: [4, 7, 11, 16], maj9: [4, 7, 11, 14], "6/9": [4, 9, 14, 19],
  m7: [3, 7, 10, 15], m9: [3, 7, 10, 14], m11: [3, 10, 14, 17],
  9: [4, 10, 14, 19], 13: [10, 14, 16, 21], "9sus": [5, 10, 14, 19], m7b5: [3, 6, 10, 15],
};
// Grilles de quatre mesures (degré en demi-tons depuis la tonique, qualité).
const GRILLES = {
  majeur: [
    [[2, "m9"], [7, "9"], [0, "maj9"], [9, "m7"]],          // II-V-I-VI
    [[0, "maj7"], [9, "m9"], [2, "m7"], [7, "9sus"]],       // I-VI-II-V
    [[5, "maj9"], [4, "m7"], [2, "m9"], [0, "maj9"]],       // IV-III-II-I
    [[0, "maj9"], [5, "maj9"], [0, "maj9"], [5, "6/9"]],    // balancement I-IV
    [[9, "m9"], [2, "m9"], [7, "13"], [0, "maj7"]],         // VI-II-V-I
    [[5, "maj9"], [7, "9sus"], [4, "m7"], [9, "m9"]],
    [[2, "m9"], [7, "13"], [4, "m7"], [9, "m9"]],           // II-V-III-VI
    [[0, "6/9"], [4, "m7"], [5, "maj9"], [7, "9sus"]],
  ],
  mineur: [
    [[0, "m9"], [5, "m9"], [10, "9"], [3, "maj7"]],          // I-IV-VII-III
    [[0, "m9"], [8, "maj7"], [2, "m7b5"], [7, "9sus"]],
    [[0, "m9"], [5, "9"], [0, "m9"], [5, "9"]],              // balancement dorien
    [[0, "m9"], [10, "9sus"], [8, "maj9"], [7, "m7"]],
    [[5, "m9"], [10, "9"], [3, "maj9"], [8, "maj7"]],
    [[0, "m11"], [3, "maj7"], [5, "m9"], [7, "m7"]],
  ],
};
const GAMMES = { majeur: [0, 2, 4, 7, 9], mineur: [0, 3, 5, 7, 10] };   // pentatoniques : jamais de fausse note

export const TESSITURES = { acc: [48, 80], nap: [48, 80], bas: [33, 52], mel: [62, 84] };

// Voix des accords : parmi les renversements, celui qui bouge le moins depuis l'accord précédent.
function voicing(racine, qualite, precedent) {
  const iv = QUALITES[qualite];
  let meilleur = null, cout = Infinity;
  for (let r = 0; r < iv.length; r++) {
    const pile = [];
    for (let k = 0; k < iv.length; k++) {
      const x = iv[(r + k) % iv.length] + (r + k >= iv.length ? 12 : 0);
      pile.push(x);
    }
    for (let bas = 50; bas <= 62; bas++) {
      const decal = bas - (racine + pile[0]);
      if (((decal % 12) + 12) % 12 !== 0) continue;
      const notes = pile.map((x) => racine + x + decal);
      if (notes[notes.length - 1] > 76) continue;
      const c = precedent
        ? notes.reduce((s, n, i) => s + Math.abs(n - precedent[i]), 0)
        : Math.abs(notes.reduce((s, n) => s + n, 0) / notes.length - 62) * 4;
      if (c < cout) { cout = c; meilleur = notes; }
    }
  }
  return meilleur;
}

// ------------------------------------------------------------------------------------- morceau
// Un événement : { v: voix, t: temps (en temps du morceau), d: durée (temps), n: note MIDI (ou fréquence pour
// « filtre »), g: intensité 0..1 }. Voix : acc (piano électrique), nap (nappe), bas, mel, kick, caisse, charley, filtre.

const PARTIES = { intro: "Intro", a: "Thème", b: "Mélodie", pause: "Respiration", fin: "Fin" };

export function partition(numero) {
  const entier = Math.floor(Number(numero));
  const num = Number.isFinite(entier) ? ((entier % NB_MORCEAUX) + NB_MORCEAUX) % NB_MORCEAUX : 0;
  const graine = 0x9e3779b1 ^ Math.imul(num + 1, 2654435761);
  const h = hasard(graine);

  const mode = h.oui(0.55) ? "majeur" : "mineur";
  const tonique = h.entier(0, 11);                       // 0 = do
  const bpm = h.entier(60, 88);
  const swing = h.entre(0.56, 0.64);                     // position du « et » (0,5 = droit)
  const grilleA = h.choix(GRILLES[mode]);
  let grilleB = h.choix(GRILLES[mode]);
  if (grilleB === grilleA) grilleB = GRILLES[mode][(GRILLES[mode].indexOf(grilleA) + 1) % GRILLES[mode].length];
  const timbre = {
    melodie: h.oui(0.5) ? "cloche" : "flute",
    eclat: h.entre(1700, 2900),                          // fréquence de coupure du piano
    reverb: h.entre(0.18, 0.32),
    echo: h.entre(0.12, 0.24),
  };
  const kicks = h.choix([[0, 2.5], [0, 1.75, 2.5], [0, 2.75], [0, 2.5, 3.75], [0, 1.5, 2.5]]);
  const densiteCharley = h.entre(0.72, 1);
  const motifsAcc = [
    [[0, 3.6, 1]],                                       // tenu
    [[0, 1.6, 1], [2.5, 1.3, 0.8]],                     // syncopé
    [[0, 0.9, 1], [1.5, 0.6, 0.7], [3, 0.9, 0.85]],
    [[0, 2.2, 1], [3.5, 0.45, 0.7]],                    // anticipation
  ];
  const motifA = h.choix(motifsAcc), motifB = h.choix(motifsAcc);

  // Longueur : 2 min 15 à 2 min 45 environ, en parties de 4 ou 8 mesures.
  const secMesure = (4 * 60) / bpm;
  const cible = h.entre(132, 160);
  let corps = Math.round(cible / secMesure) - 8;          // moins l'intro (4) et la fin (4)
  corps = Math.max(24, Math.round(corps / 4) * 4);
  const plan = [["intro", 4]];
  const ordre = ["a", "b", "a", "pause", "b", "a", "b", "pause", "b", "a", "b"];
  let reste = corps, i = 0;
  while (reste > 0) {
    const nom = ordre[i % ordre.length];
    const longueur = nom === "pause" ? 4 : Math.min(8, reste);
    if (reste - longueur < 4 && reste - longueur > 0) { plan.push([nom, reste]); reste = 0; break; }
    plan.push([nom, longueur]);
    reste -= longueur; i++;
  }
  plan.push(["fin", 4]);

  const ev = [];
  const swingue = (t) => {                               // déplace les croches « faibles » vers le swing
    const f = t - Math.floor(t);
    return Math.abs(f - 0.5) < 1e-6 ? Math.floor(t) + swing : t;
  };
  const humain = (amp) => h.entre(-amp, amp);
  const pousser = (v, t, d, n, g) => ev.push({ v, t: Math.max(0, t), d, n, g: Math.max(0.05, Math.min(1, g)) });

  let mesure = 0, prec = null, noteMel = 72;
  const sections = [];
  let compteurB = 0;
  for (const [nom, nb] of plan) {
    const debut = mesure * 4;
    sections.push({ nom: PARTIES[nom], partie: nom, debut, mesures: nb });
    const grille = nom === "b" ? grilleB : grilleA;
    const motif = nom === "b" ? motifB : motifA;
    const pleine = nom === "a" || nom === "b";
    // Filtre : l'intro s'ouvre doucement, la respiration se referme un peu, la fin s'éteint.
    if (nom === "intro") { pousser("filtre", debut, 0, 420, 1); pousser("filtre", debut + 1, 4 * nb - 2, 2600, 1); }
    else if (nom === "pause") pousser("filtre", debut, 3, 950, 1);
    else if (nom === "fin") pousser("filtre", debut, 4 * nb + 4, 380, 1);
    else pousser("filtre", debut, 2, nom === "b" ? 4200 : 3400, 1);

    // Mélodie de la partie : un motif rythmique de deux mesures, repris et varié.
    const rythmes = [];
    const nouveauRythme = () => {
      const r = [];
      for (let p = 0; p < 7; p += 0.5) {
        const fort = p % 2 === 0, temps = p % 1 === 0;
        if (h.oui(fort ? 0.5 : temps ? 0.32 : 0.16)) r.push(p);
      }
      if (r.length < 3) r.splice(0, r.length, 0, 1.5, 4);
      return r.slice(0, 6);
    };
    if (nom === "b" || (nom === "a" && compteurB > 0) || nom === "pause") { rythmes.push(nouveauRythme(), nouveauRythme()); }

    for (let m = 0; m < nb; m++) {
      const t0 = (mesure + m) * 4;
      const [deg, qual] = grille[m % grille.length];
      const racine = (tonique + deg) % 12;
      const notes = voicing(racine, qual, prec);
      prec = notes;
      const finale = nom === "fin" && m === nb - 1;
      const dyn = nom === "intro" ? 0.55 + 0.1 * m : nom === "fin" ? 0.7 - 0.1 * m : nom === "pause" ? 0.6 : 0.8;

      // Accords (léger arpège des doigts)
      const motifM = finale ? [[0, 7.5, 1]] : nom === "intro" || nom === "pause" ? [[0, 3.6, 1]] : motif;
      for (const [p, d, f] of motifM) {
        const g = dyn * f * h.entre(0.85, 1);
        notes.forEach((n, k) => pousser("acc", swingue(t0 + p) + k * 0.035 + humain(0.012), d, n, g * (k === notes.length - 1 ? 0.85 : 1)));
      }
      // Nappe : intro, respiration, fin, et en fond des parties mélodiques
      if (nom !== "a") {
        const gN = nom === "b" ? 0.35 : 0.6;
        for (const n of notes.slice(0, 3)) pousser("nap", t0, finale ? 8 : 4.05, n, gN * dyn);
      }
      // Basse
      if (pleine || (nom === "pause" && m >= nb - 2) || (nom === "fin" && m < 2)) {
        let b = 36 + ((racine - 36) % 12 + 12) % 12;
        if (b > 46) b -= 12;
        pousser("bas", t0 + humain(0.01), 1.6, b, 0.85 * dyn / 0.8);
        if (!finale) {
          const deuxieme = h.choix([b, b + 7, b + 12, b]);
          pousser("bas", swingue(t0 + 2.5), 0.9, deuxieme > 52 ? deuxieme - 12 : deuxieme, 0.65);
          if (h.oui(0.35) && m % grille.length !== grille.length - 1) {
            const x = b + h.choix([10, 12, 7]);
            pousser("bas", swingue(t0 + 3.5), 0.4, x > 52 ? x - 12 : x, 0.45);
          }
        }
      }
      // Batterie (feutrée), seulement dans le thème et la mélodie
      if (pleine) {
        for (const k of kicks) pousser("kick", swingue(t0 + k) + humain(0.008), 0.5, 0, (k === 0 ? 0.95 : 0.7) * h.entre(0.9, 1));
        pousser("caisse", t0 + 1 + humain(0.012), 0.3, 0, h.entre(0.7, 0.85));
        pousser("caisse", t0 + 3 + humain(0.012), 0.3, 0, h.entre(0.75, 0.9));
        for (let p = 0; p < 4; p += 0.5) {
          if (!h.oui(densiteCharley)) continue;
          pousser("charley", swingue(t0 + p) + humain(0.01), 0.1, 0, (p % 1 === 0 ? 0.62 : 0.36) * h.entre(0.85, 1.1));
        }
        if (m === nb - 1) {            // petite relance en fin de partie
          pousser("caisse", swingue(t0 + 3.5), 0.2, 0, 0.3);
          pousser("caisse", t0 + 3.75, 0.2, 0, 0.22);
        }
      } else if (nom === "pause" && m === nb - 1) {
        for (let p = 0; p < 4; p += 0.5) pousser("charley", swingue(t0 + p), 0.1, 0, 0.3 + 0.05 * p);
      }
      // Mélodie
      if (rythmes.length && !(nom === "pause" && m < 2)) {
        const phrase = Math.floor(m / 2) % 4;                 // A A' B A''
        const r = rythmes[phrase === 2 ? 1 : 0];
        const demi = (m % 2) * 4;
        const accSuiv = voicing((tonique + grille[(m + 1) % grille.length][0]) % 12, grille[(m + 1) % grille.length][1], notes);
        const tons = new Set(notes.map((n) => n % 12));
        const gamme = GAMMES[mode].map((x) => (x + tonique) % 12);
        const poids = nom === "pause" ? 0.75 : 1;
        const onsets = r.filter((p) => p >= demi && p < demi + 4);
        onsets.forEach((p, j) => {
          const suivant = j + 1 < onsets.length ? onsets[j + 1] : (demi === 4 ? 8 : (r.find((x) => x >= 4) ?? 8));
          let d = Math.min(2.5, Math.max(0.4, suivant - p)) * 0.92;
          const fort = p % 2 === 0;
          const cand = [];
          for (let n = TESSITURES.mel[0]; n <= 81; n++) {
            const pc = n % 12;
            if (fort ? tons.has(pc) : gamme.includes(pc)) cand.push(n);
          }
          const proches = cand.filter((n) => Math.abs(n - noteMel) <= (fort ? 5 : 3) && n !== noteMel);
          let n = proches.length ? h.choix(proches) : cand.reduce((x, y) => (Math.abs(y - noteMel) < Math.abs(x - noteMel) ? y : x), cand[0]);
          if (phrase === 3 && j === onsets.length - 1 && demi === 4) {         // fin de phrase : on se pose
            n = accSuiv.reduce((x, y) => (Math.abs(y + 12 - noteMel) < Math.abs(x - noteMel) ? y + 12 : x), n);
            d = Math.max(d, 1.5);
          }
          n = Math.max(TESSITURES.mel[0] + 2, Math.min(81, n));
          noteMel = n;
          pousser("mel", swingue(t0 + p - demi) + humain(0.015), d, n, poids * h.entre(0.6, 0.85));
        });
      }
    }
    if (nom === "b") compteurB++;
    mesure += nb;
  }

  ev.sort((a, b) => a.t - b.t || (a.v < b.v ? -1 : a.v > b.v ? 1 : 0) || a.n - b.n);
  const temps = mesure * 4 + 6;                         // la dernière note sonne encore un peu
  return {
    numero: num, nom: NOMS[num], graine, mode, tonique, bpm, swing, timbre,
    secParTemps: 60 / bpm, temps, duree: temps * (60 / bpm), sections, evenements: ev,
  };
}

// ------------------------------------------------------------------------------------- ordre de lecture
// File mélangée : tous les morceaux passent avant qu'un seul revienne, et jamais deux fois de suite le même
// (même au passage d'un tour à l'autre). `alea` : une fonction () => [0, 1[ (Math.random en vrai, une graine en essai).
export function creerFile(n, alea = Math.random) {
  let restants = [];
  let dernier = -1;
  const melanger = () => {
    const l = Array.from({ length: n }, (_, i) => i);
    for (let i = n - 1; i > 0; i--) { const j = Math.floor(alea() * (i + 1)); [l[i], l[j]] = [l[j], l[i]]; }
    if (n > 1 && l[0] === dernier) { const j = 1 + Math.floor(alea() * (n - 1)); [l[0], l[j]] = [l[j], l[0]]; }
    return l;
  };
  return {
    prochain() {
      if (!restants.length) restants = melanger();
      dernier = restants.shift();
      return dernier;
    },
    /** Morceau choisi à la main : il compte comme joué pour ce tour. */
    retirer(i) { restants = restants.filter((x) => x !== i); dernier = i; },
    get restants() { return restants.slice(); },
  };
}

// Volume perceptif : la glissière (0..100) suit l'oreille, pas une droite. 30 % ≈ -21 dB.
export const gainVolume = (v) => {
  const x = Math.max(0, Math.min(100, Number(v) || 0)) / 100;
  return x * x;
};

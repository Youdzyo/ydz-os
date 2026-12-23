// YDZ — les décors et les événements des Bureaux de Claude, les accessoires du chat (1.0.72). Interface seule, sans DOM : testable tel quel.
//
// Quel décor aujourd'hui ? Un calcul local, à la date de l'appareil : aucune requête. Le réglage vient du démon (bloc « scene » de l'état :
// decor, avril, fete), revérifié ici dans des listes fermées. Les dessins sont originaux, en pixel art, lettre par lettre (« . » : vide),
// comme les LUTINS de bureaux.js ; ils sont rendus une fois à la taille de l'écran, ou peints dans le fond (une fois aussi).

export const DECORS = ["auto", "eteint", "hiver", "printemps", "ete", "automne", "halloween", "noel", "nouvel-an", "anniversaire"];
const SAISONS_1054 = ["noel", "halloween", "printemps", "ete"];
export const ACCESSOIRES_CHAT = ["grelot", "noeud", "bandana", "bonnet", "chapeau", "couronne"];
export const PANIERS_CHAT = ["bleu", "etoiles", "royal"];
const RE_JOUR = /^(\d{4})-(\d{2})-(\d{2})$/;
const parmi = (v, l, defaut = "") => (typeof v === "string" && l.includes(v) ? v : defaut);

/** Ce que l'état dit de la scène, nettoyé ; null si le démon ne dit rien (plus ancien) : la scène fait alors exactement comme avant. */
export function lireScene(v) {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  const c = v.chat && typeof v.chat === "object" ? v.chat : {}, n = (x, max) => (Number.isSafeInteger(x) && x >= 0 ? Math.min(x, max) : null);
  return { decor: parmi(v.decor, DECORS, "auto"), avril: v.avril !== false, fete: typeof v.fete === "string" && RE_JOUR.test(v.fete) ? v.fete : "",
    acc: parmi(c.o, ACCESSOIRES_CHAT), panier: parmi(c.n, PANIERS_CHAT), faim: typeof c.g === "boolean" ? c.g : null, niv: n(v.niv, 99), calme: n(v.calme, 99999) };
}

/**
 * Le décor du jour : { saison (celles de la 1.0.54, ou ""), decor ("hiver", "automne" ou ""), evenement, nombre }. saisonDe : la règle de la 1.0.54.
 * Événements : anniversaire de la tour (nombre : ses années), Nouvel An (31 décembre et 1er janvier ; nombre : l'année qui commence), 1er avril,
 * Halloween (31 octobre), Noël (24 et 25 décembre).
 */
export function decorDuJour(sc, saisonDe, d = new Date()) {
  const rien = { saison: "", decor: "", evenement: "", nombre: 0 };
  if (sc.decor === "eteint") return rien;
  const mo = d.getMonth() + 1, j = d.getDate(), md = mo * 100 + j, an = d.getFullYear();
  const suivant = mo === 12 ? an + 1 : an;
  const ne = RE_JOUR.exec(sc.fete || ""), ans = ne ? an - Number(ne[1]) : 0;
  const parDate = () => {
    const saison = saisonDe({}, d);
    return { ...rien, saison, decor: saison ? "" : md >= 923 && md <= 1130 ? "automne" : "hiver" };
  };
  if (sc.decor === "nouvel-an") return { ...parDate(), evenement: "nouvel-an", nombre: suivant };
  if (sc.decor === "anniversaire") return { ...parDate(), evenement: "anniversaire", nombre: Math.max(0, ans) };
  if (sc.decor !== "auto") return SAISONS_1054.includes(sc.decor) ? { ...rien, saison: sc.decor } : { ...rien, decor: sc.decor };
  const x = parDate();
  // né un 29 février : fêté le 28 les années ordinaires
  const fevrier = ne && ne[2] === "02" && ne[3] === "29" && new Date(an, 1, 29).getMonth() !== 1;
  if (ne && ans >= 1 && md === Number(ne[2] + ne[3]) - (fevrier ? 1 : 0)) return { ...x, evenement: "anniversaire", nombre: ans };
  if (md === 1231 || md === 101) return { ...x, evenement: "nouvel-an", nombre: suivant };
  if (md === 401 && sc.avril) return { ...x, evenement: "avril" };
  if (md === 1031) return { ...x, evenement: "halloween" };
  if (md === 1224 || md === 1225) return { ...x, evenement: "noel" };
  return x;
}

// Posés par le milieu de leur base, comme les LUTINS de la 1.0.54 (px : la taille d'un « pixel » du dessin).
export const LUTINS_72 = {
  // un poêle de fonte (l'hiver, dans le coin) ; la flamme, elle, est dessinée à part (deux images)
  poele: { px: 4, tons: { k: "#1E1C22", g: "#3B3842", h: "#5B5766", o: "#2A1410", m: "#8A8494" },
    grille: ["......kkk......", "......kgk......", "......kgk......", "......kgk......", "......kgk......", "....kkkkkkk....", "..kkhhhhhhhkk..", ".kgggggggggggk.", ".kgkkkkkkkkkgk.",
      ".kgkoooooookgk.", ".kgkoooooookgk.", ".kgkoooooookgk.", ".kgkoooooookgk.", ".kgkkkkkkkkkgk.", ".kgggmmmmmgggk.", ".kgggggggggggk.", "..kkkkkkkkkkk..", "..kk.......kk..", "..kk.......kk.."] },
  // un tas de feuilles et sa citrouille
  feuilles: { px: 4, tons: { r: "#B4472A", o: "#D9812E", j: "#E9B23C", b: "#7A4A24", k: "#5A3418", O: "#E98A2B", d: "#B8560F", s: "#4E7A2E" },
    grille: ["............s...", "...........ss...", ".........kkkkk..", "....j...kOdOdOk.", "...joj..kOdOdOk.", "..rjoorjkOdOdOk.", ".rojbrojokkkkko.", "jorojjorbojrojor", "robjorojrorbjoro", ".bkbkbbkbkbbkbk."] },
  gateau: { px: 3, tons: { k: "#5A2A3A", p: "#F6A5C0", w: "#FFF6EE", b: "#B5713C", r: "#E5484D", c: "#5AA9E6", v: "#7FBF8E", s: "#C9CED6" },
    grille: ["...c...r...v...", "...c...r...v...", "..kkkkkkkkkkk..", ".kwwpwwwpwwwpk.", ".kpppwpppwpppk.", ".kbbbbbbbbbbbk.", ".kwwwwwwwwwwwk.", ".kbbbbbbbbbbbk.", "..kkkkkkkkkkk..", "sssssssssssssss"] },
  cadeaux: { px: 4, tons: { k: "#4A1A1E", r: "#D0343B", j: "#F6D34A", b: "#3F7FC4", w: "#EAF2FF", n: "#1E3557" },
    grille: ["..jj.jj.......", "...jjj........", "kkkkjkkkk.w.w.", "krrrjrrrk..w..", "krrrjrrrknnwnn", "kjjjjjjjknbwbn", "krrrjrrrknwwwn", "krrrjrrrknbwbn", "kkkkkkkkknnnnn"] },
};
export const FLAMMES = [["..j..", ".jo..", ".ojo.", "roojr"], ["...j.", "..oj.", ".ojo.", "rjoor"]];
export const TONS_FLAMME = { j: "#FFE08A", o: "#FF9F43", r: "#E5532D" };
export const POISSON = ["..kkk..k", ".kwwwkkk", "kwkwwwwk", ".kwwwkkk", "..kkk..k"];

/** Le givre de l'hiver, dans le bas et aux coins des vitres (peint une fois, sur un calque découpé aux vitres). */
export function givre(p, vitres) {
  for (const [vx, vy, vl, vh] of vitres) {
    p(vx, vy + vh - 10, vl, 10, "rgba(240,248,255,0.5)");
    for (let i = 0; i < 26; i++) p(vx + (i * 37) % vl, vy + vh - 12 - ((i * 13) % 14), 10 + (i * 7) % 14, 4, "rgba(240,248,255,0.45)");
    for (let i = 0; i < 14; i++) { const u = 58 - i * 4; p(vx + 18, vy + vh - 14 - i * 4, u, 4, "rgba(240,248,255,0.5)"); p(vx + vl - 26 - u, vy + vh - 14 - i * 4, u, 4, "rgba(240,248,255,0.5)"); }
  }
}
/** Ce qui se peint une seule fois dans le fond. p(x, y, l, h, couleur) : un carré, en pixels du décor. */
export function peindreFond(p, dj) {
  if (dj.decor === "automne") {                         // des feuilles mortes entrées avec le vent, le long des murs
    const tons = ["#B4472A", "#D9812E", "#E9B23C", "#8A4B24"];
    [[196, 262], [414, 268], [640, 258], [884, 262], [1000, 270], [1150, 276], [1420, 318], [112, 640], [96, 588], [600, 786], [952, 788], [1390, 780], [1440, 742], [700, 962], [872, 978], [330, 962], [1100, 972]]
      .forEach(([x, y], i) => { const c = tons[i % 4]; p(x, y, 8, 4, c); p(x + 4, y - 4, 4, 4, c); p(x + 8, y + 3, 3, 2, "#6B3E1C"); });
  }
  if (dj.evenement === "halloween") {                          // une toile d'araignée, dans le coin en haut à gauche
    const c = "rgba(245,245,250,0.6)";
    for (let i = 0; i < 24; i++) { p(108 + i * 3, 14 + i * 3, 2, 2, c); p(108, 14 + i * 3.2, 2, 3, c); p(108 + i * 3.2, 14, 3, 2, c); }
    for (const r of [24, 44, 66]) for (let i = 0; i <= r; i += 3) p(108 + i, 14 + r - i, 2, 2, c);
  }
}

// ------------------------------------------------------------------------------------ les accessoires du chat
// La planche du chat (cases de 128 × 80, « pixels » de 4) est recopiée une fois avec l'accessoire peint sur chaque pose : rien de plus à
// dessiner ensuite. tete : le milieu du haut du crâne ; cou : le milieu du collier ; de face ou de profil. (rang de la pose : voir CHAT.img)
const POSES = { 0: { tete: [84, 20], cou: [76, 48], profil: true }, 1: { tete: [84, 20], cou: [76, 48], profil: true }, 7: { tete: [84, 20], cou: [76, 48], profil: true },
  2: { tete: [56, 28], cou: [56, 48] }, 3: { tete: [56, 28], cou: [56, 48] }, 4: { tete: [84, 36] }, 8: { tete: [92, 40], cou: [84, 60], profil: true } };
const TETES = {
  bonnet: { t: { w: "#FFF6EE", r: "#C8434A", R: "#A5323A" }, g: ["..ww..", ".rrrr.", "rRrRrR", "wwwwww"] },
  chapeau: { t: { k: "#17171D", h: "#34343F", r: "#D0343B" }, g: [".kkkk.", ".khkk.", ".rrrr.", "kkkkkk"] },
  couronne: { t: { p: "#F28DB2", w: "#FFF4F8", j: "#F6D34A", v: "#4FA85E" }, g: ["p.w.j.p", "vpvwvjv"] },
};
const COUS = {
  grelot: { t: { r: "#D0343B", j: "#F6D34A", J: "#B98A1E" }, face: ["rrrrrrr", "...j...", "...J..."], profil: ["rrr", ".rj", "..J"] },
  noeud: { t: { b: "#3F7FC4", B: "#28578C" }, face: ["b...b", "bbBbb", "b...b"], profil: ["b.b", "bBb", "b.b"] },
  bandana: { t: { v: "#2E9E57", w: "#F4F5F8", V: "#1F6E3C" }, face: ["vvvvvvv", ".vwvwv.", "..vVv..", "...v..."], profil: ["vvvv", ".vwv", "..vv", "...v"] },
};
export const PANIERS = { bleu: ["#D94545", "#4A86C8"], etoiles: ["#D94545", "#26335E"], royal: ["#D94545", "#7A46B0"] };

/** Peint les accessoires sur une copie de la planche. c : le contexte de la copie (déjà recopiée) ; elle est modifiée sur place. */
export function habillerChat(c, acc, panier) {
  const x = TETES[acc], y = COUS[acc];
  for (const [rang, pose] of Object.entries(POSES)) {
    const poser = (g, tons, cx, bas) => g.forEach((l, r) => [...l].forEach((ch, q) => {
      if (tons[ch]) { c.fillStyle = tons[ch]; c.fillRect(rang * 128 + Math.round((cx - l.length * 2) / 4) * 4 + q * 4, bas + r * 4, 4, 4); }
    }));
    if (x) poser(x.g, x.t, pose.tete[0], pose.tete[1] - x.g.length * 4 + 4);
    if (y && pose.cou) poser(pose.profil ? y.profil : y.face, y.t, pose.cou[0], pose.cou[1]);
  }
  if (!PANIERS[panier]) return;
  try {                                                        // le coussin (les pixels rouges des cases 5 et 6) change de couleur
    const im = c.getImageData(5 * 128, 0, 256, 80), d = im.data, v = parseInt(PANIERS[panier][1].slice(1), 16);
    for (let i = 0; i < d.length; i += 4) {
      const px = (i / 4) % 256, py = Math.floor(i / 1024);
      if (d[i + 3] > 200 && d[i] > 150 && d[i + 1] < 95 && d[i + 2] < 95) {
        const s = d[i] / 217, or = panier !== "bleu" && Math.floor(px / 4) % 6 === (Math.floor(py / 4) % 2 ? 1 : 4) && Math.floor(py / 4) % 2 === 0;
        d[i] = or ? 246 : Math.min(255, ((v >> 16) & 255) * s); d[i + 1] = or ? 211 : Math.min(255, ((v >> 8) & 255) * s); d[i + 2] = or ? 74 : Math.min(255, (v & 255) * s);
      }
    }
    c.putImageData(im, 5 * 128, 0);
  } catch { /* sans lecture des pixels : le coussin reste rouge */ }
}

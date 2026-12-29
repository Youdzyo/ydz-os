// Démonstration (1.0.60) : photos du cadre et rapport du mois.
//
// Les photos d'exemple sont DESSINÉES dans la page (dégradés, collines, vagues, motifs, bulles de lumière sur un canvas) :
// aucune vraie photo, aucune image d'une œuvre existante. Une photo « ajoutée » en démonstration est gardée dans la page
// (data:), le temps de la visite.

const W = 1280, H = 800;
export const photosDemoAjoutees = new Map();
const dessinees = new Map();

// identifiants (32 hex) des photos d'exemple, et leur « scène »
const SCENES = ["coucher", "vagues", "foret", "aurore", "bulles", "dunes", "lac", "ville", "prairie"];
export const PHOTOS_DEMO = SCENES.map((scene, i) => ({
  id: (`${(0x5a17c0de + i * 0x1f3a9).toString(16)}`.padEnd(8, "0") + "c0ffee".repeat(5)).slice(0, 32).replace(/[^0-9a-f]/g, "0"),
  type: i % 3 === 2 ? "png" : "jpeg", octets: 1_900_000 + i * 287_000, largeur: i === 4 ? 1080 : 4032, hauteur: i === 4 ? 1350 : 3024,
  ajout: Math.floor(Date.now() / 1000) - (i + 1) * 86400 * 3 - i * 3600, scene, ...dateDemo(i),
}));
// 1.0.65 : dates de prise de vue (inventées) : deux photos « ce jour-là » et une « ce mois-ci » d'années passées, d'autres
// mois de l'an dernier, et une photo sans date (celle de l'ajout). Et deux albums rangés à la main.
function dateDemo(i) {
  const d = new Date(), iso = (x) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
  if (i === 4) return { date: iso(new Date(Date.now() - (i + 1) * 86400e3 * 3)), date_source: "ajout" };
  const [ans, mois, jour] = [[3, 0, 0], [2, 5, 3], [1, 4, -2], [1, 0, 0], null, [2, 5, 4], [2, 5, 6], [1, 9, 1], [4, 0, 2]][i];
  return { date: iso(new Date(d.getFullYear() - ans, d.getMonth() - mois, Math.min(28, Math.max(1, d.getDate() + jour)), 12)), date_source: "prise" };
}
export const ALBUMS_DEMO = [
  { id: "a1b2c3d4", nom: "Vacances à la mer", photos: [1, 5, 6].map((i) => PHOTOS_DEMO[i].id) },
  { id: "b2c3d4e5", nom: "Le jardin", photos: [2, 8].map((i) => PHOTOS_DEMO[i].id) },
];

function graine(id) {
  let h = 2166136261;
  for (const c of String(id)) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => { h = Math.imul(h ^ (h >>> 15), 2246822507); h = Math.imul(h ^ (h >>> 13), 3266489909); return ((h ^= h >>> 16) >>> 0) / 4294967296; };
}
function degrade(x, stops, x0 = 0, y0 = 0, x1 = 0, y1 = H) {
  const g = x.createLinearGradient(x0, y0, x1, y1);
  stops.forEach(([p, c]) => g.addColorStop(p, c));
  return g;
}
function collines(x, alea, base, amp, couleur, n = 6) {
  x.fillStyle = couleur;
  x.beginPath();
  x.moveTo(0, H);
  for (let i = 0; i <= n; i++) {
    const px = (i / n) * W;
    x.lineTo(px, base - amp * (0.4 + 0.6 * alea()) * Math.sin((i / n) * Math.PI * (1 + alea())));
  }
  x.lineTo(W, H);
  x.closePath();
  x.fill();
}
function soleil(x, cx, cy, r, c1, c2) {
  const g = x.createRadialGradient(cx, cy, 0, cx, cy, r * 3);
  g.addColorStop(0, c1); g.addColorStop(0.3, c2); g.addColorStop(1, "rgba(0,0,0,0)");
  x.fillStyle = g; x.fillRect(0, 0, W, H);
  x.fillStyle = c1; x.beginPath(); x.arc(cx, cy, r, 0, Math.PI * 2); x.fill();
}

const PEINDRE = {
  coucher(x, a) {
    x.fillStyle = degrade(x, [[0, "#1d1b4a"], [0.45, "#c2546a"], [0.75, "#f3a25b"], [1, "#f7d08a"]]); x.fillRect(0, 0, W, H);
    soleil(x, W * 0.62, H * 0.62, 70, "#ffe7b0", "rgba(255,170,90,0.55)");
    collines(x, a, H * 0.72, 90, "#5b2a4e", 7); collines(x, a, H * 0.84, 70, "#2f1735", 5);
  },
  vagues(x, a) {
    x.fillStyle = degrade(x, [[0, "#8fd3f4"], [0.5, "#e6f4f1"], [0.52, "#2f8fb3"], [1, "#0b3954"]]); x.fillRect(0, 0, W, H);
    for (let k = 0; k < 14; k++) {
      x.strokeStyle = `rgba(255,255,255,${0.08 + 0.05 * (k % 3)})`; x.lineWidth = 3 + k * 0.6; x.beginPath();
      const y0 = H * 0.55 + k * 22;
      for (let px = 0; px <= W; px += 16) x.lineTo(px, y0 + 8 * Math.sin(px / (60 + k * 4) + k + a() * 2));
      x.stroke();
    }
  },
  foret(x, a) {
    x.fillStyle = degrade(x, [[0, "#d7e8c3"], [1, "#2c4a2e"]]); x.fillRect(0, 0, W, H);
    for (let r = 0; r < 4; r++) {
      x.fillStyle = ["#7fa36b", "#58804d", "#3b6138", "#223f24"][r];
      for (let i = 0; i < 26; i++) {
        const px = a() * W, base = H * (0.55 + r * 0.13), h = 140 + a() * 160;
        x.beginPath(); x.moveTo(px, base - h); x.lineTo(px - h * 0.28, base); x.lineTo(px + h * 0.28, base); x.closePath(); x.fill();
      }
      x.fillRect(0, H * (0.55 + r * 0.13), W, H);
    }
  },
  aurore(x, a) {
    x.fillStyle = degrade(x, [[0, "#04121f"], [1, "#0d2b3e"]]); x.fillRect(0, 0, W, H);
    for (let i = 0; i < 220; i++) { x.fillStyle = `rgba(255,255,255,${0.3 + a() * 0.6})`; x.fillRect(a() * W, a() * H * 0.6, 2, 2); }
    for (let k = 0; k < 5; k++) {
      x.fillStyle = degrade(x, [[0, "rgba(70,255,170,0)"], [0.5, `rgba(${80 + k * 30},255,${170 + k * 15},0.22)`], [1, "rgba(70,255,170,0)"]], 0, H * 0.1, 0, H * 0.6);
      x.beginPath(); x.moveTo(0, H * 0.3);
      for (let px = 0; px <= W; px += 40) x.lineTo(px, H * (0.25 + 0.08 * Math.sin(px / 180 + k)) + k * 12);
      x.lineTo(W, H * 0.6); x.lineTo(0, H * 0.6); x.fill();
    }
    collines(x, a, H * 0.86, 60, "#06131c", 9);
  },
  bulles(x, a) {
    x.fillStyle = degrade(x, [[0, "#2b1640"], [1, "#0f1a3a"]], 0, 0, W, H); x.fillRect(0, 0, W, H);
    for (let i = 0; i < 46; i++) {
      const r = 20 + a() * 90, cx = a() * W, cy = a() * H;
      const g = x.createRadialGradient(cx, cy, 0, cx, cy, r);
      const c = [[255, 190, 120], [255, 120, 170], [140, 180, 255], [255, 230, 160]][i % 4];
      g.addColorStop(0, `rgba(${c.join(",")},0.55)`);
      g.addColorStop(1, "rgba(0,0,0,0)");
      x.fillStyle = g; x.beginPath(); x.arc(cx, cy, r, 0, Math.PI * 2); x.fill();
    }
  },
  dunes(x, a) {
    x.fillStyle = degrade(x, [[0, "#f6d6a8"], [0.5, "#f0b27a"], [1, "#c97b4a"]]); x.fillRect(0, 0, W, H);
    soleil(x, W * 0.22, H * 0.28, 46, "#fff4d6", "rgba(255,220,160,0.35)");
    for (let k = 0; k < 5; k++) collines(x, a, H * (0.6 + k * 0.08), 60 - k * 6, ["#e39a5f", "#d4874f", "#bf7442", "#a96237", "#8e512e"][k], 4);
  },
  lac(x, a) {
    x.fillStyle = degrade(x, [[0, "#9ec5e8"], [0.5, "#f1e6d8"]], 0, 0, 0, H / 2); x.fillRect(0, 0, W, H / 2);
    collines(x, a, H * 0.5, 160, "#6b7f99", 5);
    x.save(); x.translate(0, H); x.scale(1, -1); x.globalAlpha = 0.45;
    x.fillStyle = degrade(x, [[0, "#9ec5e8"], [0.5, "#f1e6d8"]], 0, 0, 0, H / 2); x.fillRect(0, 0, W, H / 2);
    collines(x, graine("reflet"), H * 0.5, 160, "#6b7f99", 5); x.restore();
    x.fillStyle = "rgba(40,70,110,0.35)"; x.fillRect(0, H / 2, W, H / 2);
  },
  ville(x, a) {
    x.fillStyle = degrade(x, [[0, "#141b33"], [0.6, "#3c2f5c"], [1, "#e0795b"]]); x.fillRect(0, 0, W, H);
    for (let i = 0; i < 34; i++) {
      const w = 30 + a() * 60, h = 120 + a() * 360, px = (i / 34) * W + a() * 10;
      x.fillStyle = "#0b0f1f"; x.fillRect(px, H - h, w, h);
      for (let f = 0; f < 18; f++) if (a() > 0.55) { x.fillStyle = "rgba(255,214,130,0.85)"; x.fillRect(px + 6 + (f % 3) * (w / 3.2), H - h + 14 + Math.floor(f / 3) * 22, 6, 9); }
    }
  },
  prairie(x, a) {
    x.fillStyle = degrade(x, [[0, "#bfe3ff"], [0.55, "#eaf6ff"], [0.56, "#9fcf6b"], [1, "#4f8a3a"]]); x.fillRect(0, 0, W, H);
    for (let i = 0; i < 160; i++) {
      x.fillStyle = ["#ffd166", "#ef476f", "#ffffff", "#c77dff"][i % 4];
      x.beginPath(); x.arc(a() * W, H * 0.6 + a() * H * 0.4, 3 + a() * 4, 0, Math.PI * 2); x.fill();
    }
    x.fillStyle = "rgba(255,255,255,0.8)";
    for (let k = 0; k < 4; k++) { const cx = 150 + k * 300 + a() * 60, cy = 110 + a() * 80; [0, 40, 80].forEach((d) => { x.beginPath(); x.arc(cx + d, cy + (d === 40 ? -18 : 0), 36, 0, Math.PI * 2); x.fill(); }); }
  },
};

/** Une photo d'exemple dessinée (data: JPEG), toujours la même pour un identifiant donné. */
export function dessinerPhotoDemo(id) {
  if (dessinees.has(id)) return dessinees.get(id);
  const p = PHOTOS_DEMO.find((x) => x.id === id);
  const scene = p?.scene || SCENES[parseInt(String(id).slice(0, 2), 16) % SCENES.length];
  const portrait = p && p.hauteur > p.largeur;
  const c = document.createElement("canvas");
  c.width = portrait ? H : W;
  c.height = portrait ? W : H;
  const x = c.getContext("2d");
  if (portrait) { x.translate(H, 0); x.rotate(Math.PI / 2); }
  (PEINDRE[scene] || PEINDRE.coucher)(x, graine(id));
  const url = c.toDataURL("image/jpeg", 0.86);
  dessinees.set(id, url);
  return url;
}

// --------------------------------------------------------------------------------------- rapport du mois
const NOMS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
function moisCle(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; }
function unMois(d, i, jusquIci) {
  const a = (k) => Math.abs(Math.sin(i * 12.9898 + k * 78.233) * 43758.5453) % 1;
  const debut = new Date(d.getFullYear(), d.getMonth(), 1).getTime() / 1000;
  const fin = jusquIci ? Date.now() / 1000 : new Date(d.getFullYear(), d.getMonth() + 1, 1).getTime() / 1000;
  const sec = Math.max(1, fin - debut);
  const pct = jusquIci ? 100 : i === 3 ? 96.2 : 99.1 + a(1) * 0.9;
  const go = (jusquIci ? 0.25 : 1) * (14 + a(2) * 16);
  return {
    mois: moisCle(d), nom: `${NOMS[d.getMonth()]} ${d.getFullYear()}`, jusqu_ici: jusquIci, debut, secondes: Math.round(sec),
    fonctionnement_s: Math.round((sec * pct) / 100), fonctionnement_pct: Math.round(pct * 10) / 10,
    redemarrages: i === 3 ? 3 : Math.round(a(3) * 2), temp_moy: Math.round((48 + a(4) * 6 - (i % 12 < 6 ? 0 : 2)) * 10) / 10,
    temp_max: Math.round((61 + a(5) * 12) * 10) / 10,
    donnees: { octets: Math.round(go * 1e9), forfait_go: 50, part_pct: Math.round((go / 50) * 1000) / 10 },
    sauvegardes: { reussies: jusquIci ? 5 : 26 + Math.round(a(6) * 4), ratees: i === 3 ? 4 : Math.round(a(7) * 1.4), verifiees: jusquIci ? 5 : 24 + Math.round(a(8) * 5) },
    maj_ydz: jusquIci ? 1 : 1 + Math.round(a(9) * 2),
    alertes: { crit: i === 3 ? 2 : Math.round(a(10) * 0.7), warn: 2 + Math.round(a(11) * 9), info: 14 + Math.round(a(12) * 30) },
    apps: { installees: Math.round(a(13) * 2.2), retirees: Math.round(a(14) * 1.2) },
    missions: 4 + Math.round(a(15) * 8), taches_agents: 18 + Math.round(a(16) * 30), inconnus: Math.round(a(17) * 4),
  };
}
export function rapportDemo() {
  // 1.0.64 : 13 mois gardés (le 13e sert à la comparaison « par rapport à décembre de l'an dernier ») ;
  // ?rapport_vide=1 : seulement le mois en cours (état vide des graphiques)
  const auj = new Date();
  const vide = typeof location !== "undefined" && new URLSearchParams(location.search).get("rapport_vide") === "1";
  const tous = [];
  for (let i = 1; i <= (vide ? 0 : 13); i++) tous.push(unMois(new Date(auj.getFullYear(), auj.getMonth() - i, 1), i, false));
  const parCle = Object.fromEntries(tous.map((m) => [m.mois, m]));
  const an = (m) => { const c = `${Number(m.mois.slice(0, 4)) - 1}-${m.mois.slice(5)}`; return parCle[c] ? { ...parCle[c] } : null; };
  const courant = unMois(new Date(auj.getFullYear(), auj.getMonth(), 1), 0, true);
  return { courant: { ...courant, an_dernier: an(courant) }, mois: tous.slice(0, 12).map((m) => ({ ...m, an_dernier: an(m) })),
    genere: Math.floor(Date.now() / 1000), garde_mois: 13 };
}
export function rapportResumeDemo(force) {
  const r = rapportDemo();
  const p = r.mois[0];
  if (!p) return { pret: false, mois: null, nom: null };
  const pret = force || new Date().getDate() === 1;
  return { pret, mois: p.mois, nom: NOMS[Number(p.mois.slice(5)) - 1], ...(pret ? { apercu: p } : {}) };
}

// Albums du cadre photo (1.0.65) : ce que « jouer un album » veut dire, au même endroit pour le cadre, la galerie et les
// Réglages.
//
// Une « source » est un texte de forme fixe, le même que le réglage cadre_source du démon : "tout", "ce-mois" (les photos
// PRISES ce mois-ci, une année passée), "mois:AAAA-MM", "annee:AAAA", "album:<id>". Les albums par mois et par année se
// déduisent de la date de chaque photo (celle de la prise de vue si le fichier la portait, sinon celle de l'ajout) ; les
// autres sont ceux que Justin range lui-même : la tour ne reconnaît ni les visages ni les lieux.
const RE_JOUR = /^\d{4}-\d{2}-\d{2}$/;
const deux = (n) => String(n).padStart(2, "0");
export const dateDe = (p) => (RE_JOUR.test(p?.date || "") ? p.date : null);
/** « 14 juillet 2023 » (midi : aucun décalage de fuseau ne change le jour). */
export const jourLong = (d, o = { day: "numeric", month: "long", year: "numeric" }) => (RE_JOUR.test(d || "") ? new Date(`${d}T12:00`).toLocaleDateString("fr-FR", o) : "");
export const nomMois = (m) => jourLong(`${m}-01`, { month: "long", year: "numeric" }).replace(/^./, (c) => c.toUpperCase());

/** Les photos d'une source, de la plus ancienne à la plus récente (un album de Justin garde son ordre). */
export function photosDe(source, liste, albums, maintenant = new Date()) {
  const l = (Array.isArray(liste) ? liste : []).slice().sort((a, b) => ((a.date || "") < (b.date || "") ? -1 : (a.date || "") > (b.date || "") ? 1 : a.ajout - b.ajout || (a.id < b.id ? -1 : 1)));
  const [genre, valeur] = String(source || "tout").split(/:(.*)/);
  if (genre === "ce-mois") {
    const mois = deux(maintenant.getMonth() + 1), an = String(maintenant.getFullYear());
    return l.filter((p) => p.date_source === "prise" && dateDe(p) && p.date.slice(5, 7) === mois && p.date.slice(0, 4) < an);
  }
  if (genre === "mois" || genre === "annee") return l.filter((p) => dateDe(p) && p.date.startsWith(`${valeur}-`));
  if (genre === "album") {
    const a = (Array.isArray(albums) ? albums : []).find((x) => x?.id === valeur);
    const par = new Map(l.map((p) => [p.id, p]));
    return a ? a.photos.map((id) => par.get(id)).filter(Boolean) : [];
  }
  return l;
}

/** Toutes les sources qui ont un sens pour ces photos : [{ source, nom, nombre, groupe }] (noms NON échappés). */
export function sources(liste, albums, maintenant = new Date()) {
  const l = Array.isArray(liste) ? liste : [];
  const out = [{ source: "tout", nom: "Toutes les photos", nombre: l.length, groupe: "" },
    { source: "ce-mois", nom: "Ce mois-ci, les années passées", nombre: photosDe("ce-mois", l, albums, maintenant).length, groupe: "" }];
  for (const a of Array.isArray(albums) ? albums : []) out.push({ source: `album:${a.id}`, nom: a.nom, nombre: a.photos.length, groupe: "Mes albums" });
  const mois = new Map(), ans = new Map();
  for (const p of l) {
    const d = dateDe(p);
    if (!d) continue;
    mois.set(d.slice(0, 7), (mois.get(d.slice(0, 7)) || 0) + 1);
    ans.set(d.slice(0, 4), (ans.get(d.slice(0, 4)) || 0) + 1);
  }
  for (const [a, n] of [...ans].sort().reverse()) out.push({ source: `annee:${a}`, nom: a, nombre: n, groupe: "Par année" });
  for (const [m, n] of [...mois].sort().reverse()) out.push({ source: `mois:${m}`, nom: nomMois(m), nombre: n, groupe: "Par mois" });
  return out;
}
export const nomSource = (source, liste, albums) => sources(liste, albums).find((s) => s.source === source)?.nom || (source?.startsWith("mois:") ? nomMois(source.slice(5)) : source?.startsWith("annee:") ? source.slice(6) : "Toutes les photos");

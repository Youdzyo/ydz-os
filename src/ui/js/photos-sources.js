// Adresse affichable d'une photo du cadre (sorti de vues/photos.js en 1.0.65 : la galerie s'en sert aussi).
//
// Sur l'écran de la tour, le navigateur du kiosque a son cookie : l'image se charge directement (même origine, la CSP
// « img-src 'self' data: » ne change pas). Ailleurs (téléphone, PC), la session PIN est un en-tête : l'image est lue par
// fetch puis montrée en « data: » (jamais de blob:, que la CSP refuse). En démonstration, les photos sont dessinées.
import { S } from "./noyau.js";
import { session, lirePhoto, envoyerVignette } from "./api.js";
import { dessinerPhotoDemo, photosDemoAjoutees } from "./demo-photos.js";

export const RE_ID = /^[0-9a-f]{32}$/;
// Cache des images lues par fetch (data:) : 40 et 60 Mo de texte au plus, la plus ancienne part la première.
const CACHE_N = 40, CACHE_O = 60e6;
const cache = new Map();
let poids = 0;
export function oublierPhoto(id) {
  if (id === undefined) { cache.clear(); poids = 0; return; }
  poids -= cache.get(id)?.length || 0;
  cache.delete(id);
}
function garder(id, url) {
  oublierPhoto(id);
  cache.set(id, url);
  poids += url.length;
  while (cache.size > 1 && (cache.size > CACHE_N || poids > CACHE_O)) oublierPhoto(cache.keys().next().value);
  return url;
}
function versData(blob) {
  return new Promise((ok, ko) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result));
    r.onerror = () => ko(new Error("lecture"));
    r.readAsDataURL(blob);
  });
}
/** L'écran de la tour sans code : une balise image suffit. Avec une session PIN (en-tête), l'image passe par fetch : sans
 *  l'en-tête, la tour ne donnerait que ce que l'écran seul peut voir (1.0.65, A65-03). */
const parCookie = () => Boolean(session.auth?.local) && !session.jeton;
/** B65-04 : la version de la sélection dans l'adresse (la tour l'ignore) : un réglage plus strict change l'adresse, le cache du
 *  navigateur de la tour ne ressert donc pas ce qu'il a montré avant. */
const versionVue = () => `?v=${encodeURIComponent(String(S.etat?.photos?.version ?? ""))}`;
/** Adresse affichable d'une photo (Promise<string>). Identifiant revérifié : jamais un chemin venu d'ailleurs. */
export async function srcPhoto(id, o = {}) {
  if (!RE_ID.test(String(id))) throw new Error("identifiant");
  if (session.demo) return photosDemoAjoutees.get(id) || dessinerPhotoDemo(id);
  if (parCookie()) return `api/photos/${id}${versionVue()}`;                    // l'écran de la tour : son cookie suffit
  if (cache.has(id)) return garder(id, cache.get(id));
  const blob = await lirePhoto(id);
  if (!/^image\/(jpeg|png|webp)$/.test(blob.type)) throw new Error("type");
  const url = await versData(blob);
  return o.garder === false ? url : garder(id, url);
}

// ------------------------------------------------------------------------------------------ vignettes (1.0.65, A65-05)
// Fabriquées ICI, par le navigateur, une fois par photo (la tour ne décode aucune image), envoyées à la tour qui les vérifie
// et les garde : une grille ne charge plus jamais les photos entières.
const COTE = 360, POIDS = 60 * 1024, VIGNETTES_MAX = 160;
const vignettes = new Map();        // id -> data: (téléphone, PC, démonstration)
export function oublierVignette(id) { if (id === undefined) vignettes.clear(); else vignettes.delete(id); }

/** Petite image (JPEG, 360 px de grand côté, 60 Ko au plus) dessinée d'après une adresse d'image. Promise<Blob|null>. */
async function reduire(url) {
  const img = new Image();
  img.decoding = "async";
  img.src = url;
  await img.decode();
  const k = Math.min(1, COTE / Math.max(img.naturalWidth, img.naturalHeight));
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(img.naturalWidth * k));
  c.height = Math.max(1, Math.round(img.naturalHeight * k));
  const x = c.getContext("2d");
  x.imageSmoothingQuality = "high";
  x.drawImage(img, 0, 0, c.width, c.height);
  img.removeAttribute("src");       // la grande image est rendue tout de suite
  for (const q of [0.8, 0.65, 0.5, 0.3]) {
    const b = await new Promise((ok) => c.toBlob(ok, "image/jpeg", q));
    if (b && b.type === "image/jpeg" && b.size <= POIDS) return b;
  }
  return null;
}
/** Fabrique et envoie la vignette d'une photo : d'après le fichier choisi s'il est là, sinon d'après la photo de la tour. */
export async function fabriquerVignette(id, fichier = null) {
  // type annoncé fixe : le navigateur reconnaît l'image à ses octets, comme la tour
  const b = await reduire(fichier ? await versData(fichier.slice(0, fichier.size, "image/jpeg")) : await srcPhoto(id, { garder: false }));
  if (!b) throw new Error("vignette");
  return envoyerVignette(id, b);
}
/** Adresse affichable d'une vignette (Promise<string>). */
export async function srcVignette(id) {
  if (!RE_ID.test(String(id))) throw new Error("identifiant");
  if (!session.demo && parCookie()) return `api/photos/${id}/vignette${versionVue()}`;
  if (vignettes.has(id)) return vignettes.get(id);
  const blob = session.demo ? await reduire(await srcPhoto(id)) : await lirePhoto(id, true);
  if (blob?.type !== "image/jpeg") throw new Error("type");
  const u = await versData(blob);
  vignettes.set(id, u);
  while (vignettes.size > VIGNETTES_MAX) vignettes.delete(vignettes.keys().next().value);
  return u;
}

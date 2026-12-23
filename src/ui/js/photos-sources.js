// Adresse affichable d'une photo du cadre (sorti de vues/photos.js en 1.0.65 : la galerie s'en sert aussi).
//
// Sur l'écran de la tour, le navigateur du kiosque a son cookie : l'image se charge directement (même origine, la CSP
// « img-src 'self' data: » ne change pas). Ailleurs (téléphone, PC), la session PIN est un en-tête : l'image est lue par
// fetch puis montrée en « data: » (jamais de blob:, que la CSP refuse). En démonstration, les photos sont dessinées.
import { session, lirePhoto } from "./api.js";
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
/** Adresse affichable d'une photo (Promise<string>). Identifiant revérifié : jamais un chemin venu d'ailleurs. */
export async function srcPhoto(id, o = {}) {
  if (!RE_ID.test(String(id))) throw new Error("identifiant");
  if (session.demo) return photosDemoAjoutees.get(id) || dessinerPhotoDemo(id);
  if (session.auth?.local) return `api/photos/${id}`;            // l'écran de la tour : son cookie suffit
  if (cache.has(id)) return garder(id, cache.get(id));
  const blob = await lirePhoto(id);
  if (!/^image\/(jpeg|png|webp)$/.test(blob.type)) throw new Error("type");
  const url = await versData(blob);
  return o.garder === false ? url : garder(id, url);
}

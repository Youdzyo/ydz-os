// YDZ Shell : accès à l'API du hub (TECHNIQUE.md §3), session PIN, flux d'événements, bascule en démonstration.

export class ErreurApi extends Error {
  constructor(message, code, statut, donnees) {
    super(message);
    this.code = code;
    this.statut = statut;
    this.donnees = donnees || {};
  }
}

const MESSAGE_RESEAU = "La tour ne répond pas. Vérifie qu'elle est allumée et reliée au réseau.";
const CLE_JETON = "ydz_jeton";

export const session = {
  demo: false,
  demoForcee: false,
  verrouille: false,          // 1.0.15 : un appareil du réseau non déverrouillé (écran de verrouillage)
  jeton: null,
  auth: { pin_defini: false, local: false, connecte: false, attente_s: 0 },
  appelA: 0,                  // 1.0.73 : heure de la dernière réponse de la tour (verrou.js : la tour sait ainsi que la page est à l'écran)
};

let simulateur = null; // module demo.js, chargé seulement si besoin
let surPinRequis = null; // posé par l'interface : () => Promise<bool>
let surSessionFinie = null; // 1.0.73 : posé par l'interface : la tour ne connaît plus la session de cet appareil (écran de verrouillage)
let surConfirmation = null; // 1.0.73 : posé par l'interface : (erreur 428) => Promise<bool> (le second geste)

try { session.jeton = sessionStorage.getItem(CLE_JETON); } catch { /* stockage indisponible */ }

// 1.0.73 (A73-16) : l'heure où la page s'est cachée survit à un rechargement (un téléphone jette les pages cachées, puis les recharge). Écrite par
// verrou.js ; lue ici, AVANT le premier appel. La tour compte aussi de son côté (auth.py) : ceci évite seulement de montrer l'interface pour rien.
const CLE_CACHEE = "ydz_cachee", CLE_FOND = "ydz_fond_min";
export function noterCachee(oui) {
  try { if (oui) { if (!sessionStorage.getItem(CLE_CACHEE)) sessionStorage.setItem(CLE_CACHEE, String(Date.now())); } else sessionStorage.removeItem(CLE_CACHEE); } catch { /* sans stockage, pas de jeton gardé non plus */ }
}
/** La page est-elle restée cachée plus longtemps que le réglage ? Une horloge reculée compte pour « oui ». */
export function cacheeTropLongtemps() {
  try {
    const t = Number(sessionStorage.getItem(CLE_CACHEE)), min = Number(sessionStorage.getItem(CLE_FOND)) || 5;
    return t > 0 && (Date.now() < t - 60000 || Date.now() - t >= min * 60000);
  } catch { return false; }
}

export function definirDemandePin(fn) { surPinRequis = fn; }
export function definirSessionFinie(fn) { surSessionFinie = fn; }
export function definirConfirmation(fn) { surConfirmation = fn; }

function memoriserJeton(j) {
  session.jeton = j;
  try {
    if (j) sessionStorage.setItem(CLE_JETON, j);
    else sessionStorage.removeItem(CLE_JETON);
  } catch { /* sans importance */ }
}

async function brut(methode, chemin, corps, delai = 20000, bon = null) {
  if (session.demo) {
    const r = await simulateur.requete(methode, chemin, corps, bon);
    if (r.statut >= 400) throw new ErreurApi(r.json.erreur, r.json.code, r.statut, r.json);
    return r.json;
  }
  const entetes = {};
  if (session.jeton) entetes.Authorization = `Bearer ${session.jeton}`;
  if (bon) entetes["X-YDZ-Bon"] = bon;
  const fichier = typeof Blob !== "undefined" && corps instanceof Blob;
  // 1.0.60 : une photo du cadre part en octets bruts ; la tour reconnaît son type à ses octets (jamais à ce qu'on annonce)
  if (fichier) { entetes["Content-Type"] = chemin.startsWith("/api/photos") ? "application/octet-stream" : "application/zip"; delai = Math.max(delai, 180000); }
  else if (corps !== undefined) entetes["Content-Type"] = "application/json";
  const ctl = new AbortController();
  const minuterie = setTimeout(() => ctl.abort(), delai);
  let rep, json;
  try {
    rep = await fetch(chemin.replace(/^\//, ""), {
      method: methode, headers: entetes, signal: ctl.signal, cache: "no-store",
      body: corps === undefined ? undefined : fichier ? corps : JSON.stringify(corps),
    });
    // 1.0.66 : une pièce jointe (fichier de diagnostic) est rendue telle quelle : son texte et son nom
    const piece = rep.ok ? /^attachment; filename="([\w.-]{1,80})"$/.exec(rep.headers.get("Content-Disposition") || "") : null;
    json = piece ? { texte: await rep.text(), nom: piece[1] } : await rep.json();
  } catch {
    throw new ErreurApi(MESSAGE_RESEAU, "reseau", 0);
  } finally {
    clearTimeout(minuterie);
  }
  session.appelA = Date.now();
  if (!rep.ok) throw new ErreurApi(json.erreur || `Erreur ${rep.status}.`, json.code || "erreur", rep.status, json);
  return json;
}

// 1.0.73 : une action lourde se demande en deux requêtes (ydz/bons.py). La tour répond 428 avec un bon ; après le second geste de Justin, la
// MÊME requête repart avec ce bon (une seule fois, une minute).
async function avecBon(methode, chemin, corps) {
  try {
    return await brut(methode, chemin, corps);
  } catch (e) {
    if (e.code !== "confirmation" || !surConfirmation || typeof e.donnees?.bon !== "string") throw e;
    if (!(await surConfirmation(e))) throw new ErreurApi("Action annulée.", "annule", 0);
    return brut(methode, chemin, corps, 20000, e.donnees.bon);
  }
}

// Lecture ou action. Sur 401 « pin_requis », l'interface demande le code puis l'appel est rejoué une fois.
async function appel(methode, chemin, corps, protege) {
  // Depuis le réseau, on demande le code avant d'envoyer une action : pas d'aller-retour refusé pour rien.
  if (protege && !session.demo && !session.auth.connecte && chemin !== "/api/ecran/activite") {
    if (!session.auth.pin_defini) {
      throw new ErreurApi("Aucun code PIN n'est défini. Choisis-le d'abord sur l'écran de la tour : Réglages, Code PIN.", "pin_non_defini", 403);
    }
    if (surPinRequis && !(await surPinRequis())) throw new ErreurApi("Action annulée : code PIN non saisi.", "annule", 0);
  }
  const jeton = session.jeton;
  try {
    return await avecBon(methode, chemin, corps);
  } catch (e) {
    // 1.0.73 (A73-16) : la tour a fermé la session de ce téléphone. Un simple dialogue « Code PIN » laissait les données à l'écran derrière lui, et
    // « Annuler » les gardait : l'appareil se reverrouille. (Une nouvelle session ouverte entre-temps n'est pas touchée.)
    if (e.code === "pin_requis" && jeton && !session.auth.local && surSessionFinie) {
      if (session.jeton === jeton) { memoriserJeton(null); session.auth.connecte = false; surSessionFinie(); }
      throw new ErreurApi("La session de cet appareil est finie.", "annule", 0);
    }
    if (e.code === "pin_requis" && surPinRequis) {
      memoriserJeton(null);
      // 1.0.45 : sur l'écran de la tour, « pin_requis » ne veut pas dire que l'écran est déconnecté, seulement que
      // CETTE action demande la preuve forte : on ne le marque pas « non connecté » (sinon chaque action suivante
      // redemanderait le code).
      if (!session.auth.local) session.auth.connecte = false;
      if (await surPinRequis(e)) return finEleve(e, () => avecBon(methode, chemin, corps));
      throw new ErreurApi("Action annulée : code PIN non saisi.", "annule", 0);
    }
    if (e.code === "pin_non_defini") {
      e.message = "Aucun code PIN n'est défini. Choisis-le d'abord sur l'écran de la tour : Réglages, Code PIN.";
    }
    throw e;
  }
}

// 1.0.45 (P-01) : sur l'écran de la tour, une session PIN ouverte pour UNE action protégée (paquet, retour arrière,
// app qui pilote Docker…) est refermée dès l'action faite : elle ne traîne pas dans le navigateur de l'écran.
async function finEleve(e, fn) {
  try {
    return await fn();
  } finally {
    if (session.auth.local && e?.donnees?.preuve_forte) {
      memoriserJeton(null);
      brut("POST", "/api/auth/deconnexion", {}).catch(() => {}).finally(() => rafraichirAuth().catch(() => {}));
    }
  }
}

export const lire = (chemin) => appel("GET", chemin);
export const lireMuet = (chemin) => brut("GET", chemin);         // 1.0.74 : une lecture de fond : refusée, elle ne demande jamais le code
export const lireProtege = (chemin) => appel("GET", chemin, undefined, true); // journal, diagnostic
export const agir = (chemin, corps) => appel("POST", chemin, corps === undefined ? {} : corps, true);

// Paquet de mise à jour YDZ (.zip) : envoyé brut, protégé par le code PIN.
// 1.0.45 : le code est demandé AVANT l'envoi (même sur l'écran de la tour) : la tour refuse un paquet sans
// session PIN avant d'en lire le corps et ferme la connexion ; sur un fichier de plusieurs Mo, le navigateur ne
// verrait alors qu'une coupure (« la tour ne répond pas ») au lieu de la demande de code.
export async function envoyerPaquet(fichier) {
  if (!session.demo) {
    await rafraichirAuth().catch(() => {});
    if (!session.auth.session_pin) {
      const e = new ErreurApi("Code PIN demandé pour installer un paquet.", "pin_requis", 401, { preuve_forte: true });
      if (!session.auth.pin_defini) {
        throw new ErreurApi("Aucun code PIN n'est défini. Choisis-le d'abord : Réglages, Code PIN. Il est demandé pour installer un paquet.", "pin_non_defini", 403);
      }
      memoriserJeton(null);
      if (!surPinRequis || !(await surPinRequis(e))) throw new ErreurApi("Action annulée : code PIN non saisi.", "annule", 0);
      return finEleve(e, () => brut("POST", "/api/maj/paquet", fichier));
    }
  }
  return appel("POST", "/api/maj/paquet", fichier, true);
}

// 1.0.60 : cadre photo. Une photo (le fichier) : session PIN en en-tête (pas de cookie hors de l'écran de la tour).
// 1.0.65 : `vignette` : sa petite image (JPEG de 360 px au plus).
export async function lirePhoto(id, vignette = false) {
  if (!/^[0-9a-f]{32}$/.test(String(id))) throw new ErreurApi("Photo introuvable.", "photo", 404);
  const entetes = {};
  if (session.jeton) entetes.Authorization = `Bearer ${session.jeton}`;
  const rep = await fetch(`api/photos/${id}${vignette ? "/vignette" : ""}`, { headers: entetes });
  if (!rep.ok) throw new ErreurApi("Photo illisible.", "photo", rep.status);
  return rep.blob();
}

// 1.0.65 : la vignette d'une photo, fabriquée ici (photos-sources.js). Appel direct : en tâche de fond, il ne demande jamais
// le code ; un refus revient à l'appelant.
export const envoyerVignette = (id, blob) => brut("POST", `/api/photos/${id}/vignette`, blob);

// Envoi de plusieurs photos, une par requête. Écrire des fichiers sur la tour demande la preuve forte dès qu'un code est
// choisi (même sur l'écran) : le code est demandé UNE fois avant le premier envoi (la tour refuse le corps sans lui) ;
// sur l'écran de la tour, la session ouverte pour l'occasion est refermée à la fin. 429 (trop vite) : on attend, puis on
// reprend ; une tour pleine arrête l'envoi.
const attendre = (ms) => new Promise((r) => setTimeout(r, ms));
// 1.0.65 : `apres(fichier, reponse)` : suite de chaque photo reçue (sa vignette) ; un raté n'arrête pas l'envoi.
export async function envoyerPhotos(fichiers, surProgres, apres) {
  const res = { ajoutees: 0, deja: 0, refusees: [] };
  let eleve = null;
  if (!session.demo) {
    await rafraichirAuth().catch(() => {});
    if (session.auth.pin_defini && !session.auth.session_pin) {
      eleve = new ErreurApi("Code PIN demandé pour ajouter des photos sur la tour.", "pin_requis", 401, { preuve_forte: true });
      memoriserJeton(null);
      if (!surPinRequis || !(await surPinRequis(eleve))) throw new ErreurApi("Action annulée : code PIN non saisi.", "annule", 0);
    } else if (!session.auth.pin_defini && !session.auth.local) {
      throw new ErreurApi("Aucun code PIN n'est défini. Choisis-le d'abord sur l'écran de la tour : Réglages, Code PIN.", "pin_non_defini", 403);
    }
  }
  try {
    for (let i = 0; i < fichiers.length; i++) {
      surProgres?.(i, fichiers.length);
      for (let essai = 0; ; essai++) {
        try {
          const r = await brut("POST", "/api/photos", fichiers[i]);
          if (r.deja) res.deja += 1; else res.ajoutees += 1;
          await apres?.(fichiers[i], r).catch(() => {});
          break;
        } catch (e) {
          if ((e.statut === 429 || e.code === "occupe") && essai < 4) { await attendre(e.statut === 429 ? 20000 : 1500); continue; }
          if (e.code === "pin_requis" || e.code === "reseau") throw e;
          res.refusees.push({ message: e.message, code: e.code });
          if (["plein", "quota", "disque_plein", "dossier_photos"].includes(e.code)) return res;
          break;
        }
      }
    }
  } finally {
    if (eleve && session.auth.local) {
      memoriserJeton(null);
      brut("POST", "/api/auth/deconnexion", {}).catch(() => {}).finally(() => rafraichirAuth().catch(() => {}));
    }
  }
  return res;
}

export async function rafraichirAuth() {
  session.auth = await brut("GET", "/api/auth");
  try { if (session.auth.verrou?.fond_min) sessionStorage.setItem(CLE_FOND, String(session.auth.verrou.fond_min)); } catch { /* sans stockage */ }
  return session.auth;
}

export async function connexion(pin) {
  const r = await brut("POST", "/api/auth/connexion", { pin });
  memoriserJeton(r.jeton);
  await rafraichirAuth();
  return r;
}

export async function deconnexion() {
  window.dispatchEvent(new Event("ydz-deconnexion"));      // 1.0.74 : la recherche oublie ses récents (palette.js)
  try { await brut("POST", "/api/auth/deconnexion", {}); } catch { /* la session tombera seule */ }
  memoriserJeton(null);
  await rafraichirAuth().catch(() => {});
}

export async function changerPin(pin, ancien) {
  const r = await brut("POST", "/api/auth/pin", ancien ? { pin, ancien } : { pin });
  memoriserJeton(null); // toutes les sessions sont fermées par le hub
  await rafraichirAuth();
  return r;
}

// ---------------------------------------------------------------------------------------------
// Démarrage : API réelle si elle répond, démonstration sinon (ou si elle est demandée).
export async function demarrer() {
  const p = new URLSearchParams(location.search);
  session.demoForcee = Boolean(window.YDZ_DEMO) || p.get("demo") === "1";
  if (session.jeton && !session.demoForcee && cacheeTropLongtemps()) await deconnexion();      // le premier appel ferme la session ; l'écran de verrouillage suit
  noterCachee(false);
  if (!session.demoForcee) {
    try {
      const e = await brut("GET", "/api/etat", undefined, 3500);
      if (e && Array.isArray(e.noeuds)) {
        await rafraichirAuth();
        return e;
      }
    } catch (err) {
      // 1.0.15 : la tour répond mais exige le code (ou aucun code n'est défini) -> écran de verrouillage,
      // JAMAIS la démonstration (les données privées ne sont pas chargées avant déverrouillage).
      if (["pin_requis", "pin_non_defini", "verrouille"].includes(err.code)) {
        session.verrouille = true;
        await rafraichirAuth().catch(() => {});
        return { verrouille: true };
      }
      /* sinon : tour injoignable -> démonstration */
    }
  }
  simulateur = await import("./demo.js");
  session.demo = true;
  // 1.0.49 (G3-14) : la démonstration n'utilise pas le jeton, mais ne l'EFFACE plus du stockage de l'onglet (une simple
  // visite en démonstration fermait la session PIN ouverte sur la vraie tour).
  session.jeton = null;
  await rafraichirAuth();
  // démonstration : écran de verrouillage seulement si on le force (captures d'écran)
  if (window.YDZ_VERROU_DEMO) { session.verrouille = true; return { verrouille: true }; }
  return brut("GET", "/api/etat");
}

// En démonstration « subie » (API injoignable au chargement), on guette le retour de la vraie tour.
export async function tourRevenue() {
  if (!session.demo || session.demoForcee) return false;
  try {
    const rep = await fetch("api/ping", { cache: "no-store" });
    const j = await rep.json();
    return j.ydz === 1;
  } catch { return false; }
}

// ---------------------------------------------------------------------------------------------
// Flux d'événements. Se met en pause (veille de l'écran, onglet caché) et reprend tout seul.
export function flux({ surEtat, surTache, surNotification, surLien, surVerrou }) {
  let source = null, secours = null, reprise = null, actif = false, arretDemo = null;

  const lien = (ok) => surLien && surLien(ok);

  function sonder() {
    if (secours) return;
    const tour = async () => {
      try { surEtat(await brut("GET", "/api/etat", undefined, 5000)); lien(true); }
      // 1.0.15 : la session a expiré côté serveur -> on reverrouille au lieu d'afficher « connexion perdue »
      catch (e) { if (["pin_requis", "pin_non_defini"].includes(e.code) && surVerrou) surVerrou(); else lien(false); }
    };
    secours = setInterval(tour, 3000);
    if (session.jeton) tour();                                // une session fermée se voit tout de suite
  }
  function finSonde() { clearInterval(secours); secours = null; }

  function ouvrir() {
    if (!actif) return;
    if (session.demo) {
      arretDemo = simulateur.abonner({ surEtat, surTache, surNotification });
      lien(true);
      return;
    }
    // 1.0.73 : EventSource n'envoie pas d'en-tête : la tour ne voyait pas la session d'un téléphone et répondait 401 à chaque essai (il relisait
    // alors tout l'état toutes les 3 s, sans jamais recevoir une notification). Avec une session, le flux est lu par fetch, qui la présente.
    if (session.jeton) { ouvrirAvecSession(); return; }
    source = new EventSource("api/events");
    source.addEventListener("etat", (ev) => { finSonde(); lien(true); surEtat(JSON.parse(ev.data)); });
    source.addEventListener("tache", (ev) => surTache && surTache(JSON.parse(ev.data)));
    source.addEventListener("notification", (ev) => surNotification && surNotification(JSON.parse(ev.data)));
    source.onerror = () => {
      // Trop de clients (503) ou hub en cours de redémarrage : on lit /api/etat en attendant.
      if (source && source.readyState === EventSource.CLOSED) {
        source = null;
        sonder();
        clearTimeout(reprise);
        reprise = setTimeout(ouvrir, 10000);
      } else {
        lien(false);
      }
    };
  }
  // 1.0.73 : le flux n'envoie l'état qu'une fois, puis ce qui change (ydz/ecarts.py). [0] enlève, [1, valeur] remplace, [2, écart] descend. Rien n'est
  // modifié sur place : la page garde ses anciens objets tant qu'elle les dessine.
  function appliquer(a, d) {
    const out = Array.isArray(a) ? [...a] : { ...a };
    for (const [k, v] of Object.entries(d)) { if (v[0] === 0) delete out[k]; else out[k] = v[0] === 1 ? v[1] : appliquer(out[k], v[1]); }
    return out;
  }
  function ouvrirAvecSession() {
    let etat = null, entendu = Date.now();
    const ctl = new AbortController(), jeton = session.jeton;
    const moi = { close: () => ctl.abort() };
    source = moi;
    const recevoir = (bloc) => {
      let type = "message", donnees = "";
      for (const l of bloc.split("\n")) { if (l.startsWith("event: ")) type = l.slice(7); else if (l.startsWith("data: ")) donnees += l.slice(6); }
      if (!donnees) return;                                   // « : ping »
      const d = JSON.parse(donnees);
      if (type === "etat" || type === "ecart") { etat = type === "etat" ? d : appliquer(etat, d); finSonde(); lien(true); surEtat(structuredClone(etat)); /* la page écrit parfois dans l'état : jamais dans celui-ci */ } else if (type === "tache") surTache?.(d); else if (type === "notification") surNotification?.(d);
    };
    // la tour bat au moins toutes les 15 s : 25 s de silence, c'est une connexion morte (téléphone qui change de réseau).
    // B73-01 : regardé toutes les 5 s, pour qu'une sonnerie ou une alerte ne reste pas plus de 30 s sans arriver.
    const garde = setInterval(() => { if (Date.now() - entendu > 25000) ctl.abort(); }, 5000);
    (async () => {
      const rep = await fetch("api/events", { headers: { Authorization: `Bearer ${jeton}`, "X-YDZ-Flux": "ecarts" }, signal: ctl.signal, cache: "no-store" });
      if (!rep.ok || !rep.body) throw new Error(String(rep.status));
      const lecteur = rep.body.pipeThrough(new TextDecoderStream()).getReader();
      for (let reste = ""; ;) {
        const { value, done } = await lecteur.read();
        entendu = Date.now();
        if (done || source !== moi) return;
        reste += value;
        const blocs = reste.split("\n\n");
        reste = blocs.pop();
        blocs.forEach(recevoir);
      }
    })().catch(() => {}).finally(() => {
      clearInterval(garde);
      ctl.abort();                                            // B73-02 : sorti sur une erreur de lecture ou de rendu : la place est rendue à la tour
      if (source !== moi) return;                             // fermé par nous
      // coupé : session finie (la relecture le dira et reverrouillera), tour qui redémarre, trop de pages ouvertes
      source = null;
      if (!actif) return;
      sonder();
      clearTimeout(reprise);
      reprise = setTimeout(ouvrir, 10000);
    });
  }
  function fermer() {
    if (source) { const s = source; source = null; s.close(); }
    if (arretDemo) { arretDemo(); arretDemo = null; }
    finSonde();
    clearTimeout(reprise);
  }
  return {
    demarrer() { if (!actif) { actif = true; ouvrir(); } },
    suspendre() { if (actif) { actif = false; fermer(); } },
    get actif() { return actif; },
  };
}

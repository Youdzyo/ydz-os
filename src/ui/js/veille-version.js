// YDZ — l'écran de la tour se recharge tout seul quand l'interface installée a changé (1.0.40).
//
// Après une mise à jour, les fichiers de l'interface changent sur la tour, mais la page déjà ouverte sur son écran
// continue de tourner avec l'ancien code : il fallait relancer l'écran à la main. Ici, la page compare la version
// que le service annonce (dans chaque état reçu) à celle qu'il annonçait quand elle a été chargée. Si elle change :
//   1. on attend un peu : la copie des fichiers se termine, le service redémarre s'il le faut ;
//   2. on interroge /api/ping : il doit répondre, et annoncer cette même version ;
//   3. alors seulement on recharge la page.
//
// Les garde-fous :
//   - pas de ping réussi, pas de rechargement. Une page rechargée pendant que le service est arrêté resterait sur une
//     page d'erreur du navigateur, sans personne pour la relancer ;
//   - une seule fois par version : la version pour laquelle on a rechargé est notée (mémoire de l'onglet) ; la page
//     suivante ne rechargera pas une seconde fois pour elle ;
//   - jamais en boucle : au plus RECHARGEMENTS_MAX rechargements par heure, quoi qu'il arrive ; et si la mémoire de
//     l'onglet est indisponible, aucun rechargement automatique ;
//   - on ne coupe pas quelqu'un : tant que « libre() » répond non (un dialogue ouvert, un geste récent sur l'écran
//     tactile), on attend.
//
// Tout ce qui touche au navigateur est injecté (ping, recharger, stockage, minuteries, horloge) : la logique se
// teste seule (securite/regression/1.0.40-veille-version.mjs).

const RE_VERSION = /^\d{1,4}\.\d{1,4}\.\d{1,4}$/;
export const CLE_VERSION = "ydz_rechargee_pour";
export const CLE_JOURNAL = "ydz_rechargements";
export const ATTENTE_MS = 12000;        // entre « la version a changé » et le premier ping
export const REESSAI_MS = 5000;         // entre deux essais
export const ESSAIS_MAX = 60;           // pings sans réponse valable avant d'abandonner (5 minutes)
export const RECHARGEMENTS_MAX = 4;     // rechargements automatiques par heure, au plus
const HEURE_MS = 3600000;

export function creerVeilleVersion({ ping, recharger, stockage, libre = () => true, apres = (fn, ms) => setTimeout(fn, ms), maintenant = () => Date.now() }) {
  let chargee = null;     // la version annoncée quand la page a été chargée
  let visee = null;       // la version pour laquelle un rechargement se prépare
  let fait = false;       // cette page a déjà demandé son rechargement
  let arret = false;      // garde-fou atteint (trop de rechargements, mémoire indisponible) : cette page ne recharge plus

  const lireCle = (cle) => { try { const v = stockage.getItem(cle); return typeof v === "string" ? v : null; } catch { return null; } };
  const ecrireCle = (cle, v) => { try { stockage.setItem(cle, v); return stockage.getItem(cle) === v; } catch { return false; } };

  /** Les rechargements automatiques de l'heure écoulée (dates en ms), d'après la mémoire de l'onglet. */
  function journal() {
    let liste = [];
    try { liste = JSON.parse(lireCle(CLE_JOURNAL) || "[]"); } catch { liste = []; }
    const t = maintenant();
    return (Array.isArray(liste) ? liste : []).filter((x) => Number.isFinite(x) && x <= t && t - x < HEURE_MS).slice(-RECHARGEMENTS_MAX);
  }

  async function essayer(v, essai) {
    if (fait || arret || visee !== v) return;
    let rep = null;
    try { rep = await ping(); } catch { rep = null; }
    if (fait || arret || visee !== v) return;
    const pret = Boolean(rep) && rep.ydz === 1 && rep.version === v;
    if (pret && libre()) {
      const recents = journal();
      // trop de rechargements dans l'heure, ou mémoire de l'onglet indisponible : on s'arrête là (jamais de boucle)
      if (recents.length >= RECHARGEMENTS_MAX || !ecrireCle(CLE_JOURNAL, JSON.stringify([...recents, maintenant()])) || !ecrireCle(CLE_VERSION, v)) { visee = null; arret = true; return; }
      fait = true;
      recharger();
      return;
    }
    // le service répond et tout est prêt, mais quelqu'un se sert de l'écran : on attend sans compter l'essai
    const suivant = pret ? essai : essai + 1;
    if (suivant >= ESSAIS_MAX) { visee = null; return; }
    apres(() => essayer(v, suivant), REESSAI_MS);
  }

  return {
    /** À appeler pour chaque état reçu du service (le premier fixe la version « chargée »). */
    etat(e) {
      const v = e && e.version;
      if (typeof v !== "string" || !RE_VERSION.test(v)) return;
      if (chargee === null) { chargee = v; return; }
      if (fait || arret) return;
      if (v === chargee) { visee = null; return; }   // revenue à la version de la page (paquet annulé) : plus rien à faire
      if (v === visee) return;
      if (lireCle(CLE_VERSION) === v) return;        // on a déjà rechargé une fois pour cette version : on n'insiste pas
      visee = v;
      apres(() => essayer(v, 0), ATTENTE_MS);
    },
    get chargee() { return chargee; },
    get visee() { return visee; },
    get fait() { return fait; },
    get arret() { return arret; },
  };
}

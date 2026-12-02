// Régression 1.0.40 — l'écran de la tour se recharge tout seul quand la version change (ui/js/veille-version.js).
//
//   node securite/regression/1.0.40-veille-version.mjs [chemin de veille-version.js] [chemin de main.js]
//
// Le module ne touche pas au navigateur : le ping, le rechargement, la mémoire de l'onglet, les minuteries et
// l'horloge sont fournis ici. On vérifie surtout ce qui ne doit JAMAIS arriver : recharger sans ping réussi, recharger
// deux fois pour la même version, recharger en boucle.
import { readFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const ici = dirname(fileURLToPath(import.meta.url));
const fichier = resolve(process.argv[2] || resolve(ici, "../../src/ui/js/veille-version.js"));
const fichierMain = resolve(process.argv[3] || resolve(dirname(fichier), "main.js"));
const { creerVeilleVersion, CLE_VERSION, CLE_JOURNAL, ATTENTE_MS, REESSAI_MS, ESSAIS_MAX, RECHARGEMENTS_MAX, PATIENCE_MS } = await import(pathToFileURL(fichier).href);

const echecs = [];
function verifier(id, ok, texte, detail = "") {
  console.log(`${ok ? "OK   " : "ÉCHEC"} ${id.padEnd(4)} ${texte}${detail !== "" ? ` — ${detail}` : ""}`);
  if (!ok) echecs.push(id);
}

const HEURE = 3600000;
/** Un banc d'essai : horloge et minuteries factices, mémoire d'onglet en mémoire, pings scriptés. */
function banc(o = {}) {
  let t = o.t ?? 1_800_000_000_000;
  const file = [];
  const mem = o.mem ?? new Map();
  const stockage = o.stockage ?? { getItem: (k) => (mem.has(k) ? mem.get(k) : null), setItem: (k, v) => { mem.set(k, String(v)); } };
  const reponses = [...(o.reponses ?? [])];
  let rechargements = 0, pings = 0, dernierPing = null;
  const ping = async () => {
    pings++; dernierPing = t;
    const r = reponses.length > 1 ? reponses.shift() : reponses[0];
    const v = typeof r === "function" ? r(t) : r;
    if (v instanceof Error) throw v;
    return v;
  };
  const veille = creerVeilleVersion({
    ping, recharger: () => { rechargements++; }, stockage, libre: o.libre ? () => o.libre(t) : undefined,
    apres: (fn, ms) => { file.push({ a: t + ms, fn }); }, maintenant: () => t,
  });
  async function avancer(ms) {
    const fin = t + ms;
    for (;;) {
      file.sort((x, y) => x.a - y.a);
      if (!file.length || file[0].a > fin) break;
      const e = file.shift();
      t = e.a;
      e.fn();
      for (let i = 0; i < 30; i++) await Promise.resolve();
    }
    t = fin;
  }
  return {
    veille, avancer, mem, etat: (v) => veille.etat({ version: v }),
    get t() { return t; }, get rechargements() { return rechargements; }, get pings() { return pings; },
    get dernierPing() { return dernierPing; }, get enAttente() { return file.length; },
  };
}
const bon = (v) => ({ ydz: 1, nom: "forge", role: "forge", hub: true, version: v });

// --- rien à faire -----------------------------------------------------------------------------------------------
{
  const b = banc({ reponses: [bon("1.0.40")] });
  b.etat("1.0.40");
  for (let i = 0; i < 200; i++) b.etat("1.0.40");
  await b.avancer(10 * 60000);
  verifier("V1", b.veille.chargee === "1.0.40" && b.pings === 0 && b.rechargements === 0 && b.enAttente === 0, "version inchangée : aucun ping, aucun rechargement, aucune minuterie");
}

// --- le cas normal ----------------------------------------------------------------------------------------------
{
  const b = banc({ reponses: [bon("1.0.41")] });
  b.etat("1.0.40"); b.etat("1.0.41");
  await b.avancer(ATTENTE_MS - 1);
  const avant = [b.pings, b.rechargements];
  await b.avancer(1);
  verifier("V2", avant.join() === "0,0" && b.pings === 1 && b.rechargements === 1, `la version change : rien pendant ${ATTENTE_MS / 1000} s, puis un ping, puis un rechargement`, `pings ${b.pings}, rechargements ${b.rechargements}`);
  for (let i = 0; i < 50; i++) b.etat(i % 2 ? "1.0.41" : "1.0.42");
  await b.avancer(10 * 60000);
  verifier("V3", b.rechargements === 1 && b.pings === 1 && b.veille.fait, "une page ne demande son rechargement qu'une fois, quoi qu'il arrive ensuite");
  const journal = JSON.parse(b.mem.get(CLE_JOURNAL));
  verifier("V4", b.mem.get(CLE_VERSION) === "1.0.41" && Array.isArray(journal) && journal.length === 1, "la version et l'heure du rechargement sont notées dans la mémoire de l'onglet");
}

// --- jamais sans ping réussi ------------------------------------------------------------------------------------
{
  const b = banc({ reponses: [new Error("refus"), new Error("refus"), null, new Error("refus"), new Error("refus"), bon("1.0.41")] });
  b.etat("1.0.40"); b.etat("1.0.41");
  await b.avancer(ATTENTE_MS + 4 * REESSAI_MS);
  const avant = b.rechargements;
  await b.avancer(REESSAI_MS);
  verifier("V5", avant === 0 && b.rechargements === 1 && b.pings === 6, "le service ne répond pas (il redémarre) : on attend, et on ne recharge qu'au premier ping réussi", `pings ${b.pings}`);
}
{
  const mauvais = [null, undefined, {}, [], "ok", 1, { ydz: 1 }, { version: "1.0.41" }, { ydz: "1", version: "1.0.41" }, { ydz: 1, version: 1.041 }, { ydz: 1, version: "1.0.41 " }, { ydz: 1, version: ["1.0.41"] }, { ydz: 0, version: "1.0.41" }, bon("1.0.40"), bon("1.0.42")];
  let pire = 0, pings = 0;
  for (const r of mauvais) {
    const b = banc({ reponses: [r] });
    b.etat("1.0.40"); b.etat("1.0.41");
    await b.avancer(20 * 60000);
    pire = Math.max(pire, b.rechargements); pings = b.pings;
  }
  verifier("V6", pire === 0, "réponse du ping vide, mal formée ou annonçant une autre version : jamais de rechargement", `${mauvais.length} réponses essayées`);
  verifier("V7", pings === ESSAIS_MAX, `après ${ESSAIS_MAX} essais sans bonne réponse, on arrête de demander`, `pings ${pings}`);
}
{
  const b = banc({ reponses: [bon("1.0.40")] });       // le service annonce toujours l'ancienne version au ping
  b.etat("1.0.40"); b.etat("1.0.41");
  await b.avancer(20 * 60000);
  const p1 = b.pings;
  b.etat("1.0.41");                                     // l'état l'annonce encore : on se remet à surveiller
  await b.avancer(ATTENTE_MS);
  verifier("V8", b.veille.visee === "1.0.41" && b.pings === p1 + 1 && b.rechargements === 0, "abandon après les essais, puis reprise si la nouvelle version est toujours annoncée");
}

// --- ce qui n'est pas une version est ignoré --------------------------------------------------------------------
{
  const b = banc({ reponses: [(t) => bon("1.0.41")] });
  b.etat("1.0.40");
  for (const v of ["", "abc", 1.041, null, undefined, "1.0.41<script>", "1.0", "1.0.41.2.3", " 1.0.41", "1.0.41\n", "99999.0.1", "1.0.x", {}, ["1.0.41"], true]) b.veille.etat({ version: v });
  for (const e of [null, undefined, 0, "1.0.41", [], { v: "1.0.41" }]) b.veille.etat(e);
  await b.avancer(10 * 60000);
  verifier("V9", b.pings === 0 && b.rechargements === 0 && b.veille.visee === null, "versions mal formées, états vides : ignorés (aucun ping)");
  const c = banc({ reponses: [bon("1.0.41")] });
  c.veille.etat({ version: "n'importe quoi" }); c.veille.etat(null);
  c.etat("1.0.41");
  await c.avancer(10 * 60000);
  verifier("VA", c.veille.chargee === "1.0.41" && c.rechargements === 0, "la version « chargée » est la première version valable reçue");
}

// --- une seule fois par version ---------------------------------------------------------------------------------
{
  const mem = new Map([[CLE_VERSION, "1.0.41"]]);
  const b = banc({ mem, reponses: [bon("1.0.41")] });
  b.etat("1.0.40"); b.etat("1.0.41");
  await b.avancer(10 * 60000);
  verifier("VB", b.pings === 0 && b.rechargements === 0, "déjà rechargée une fois pour cette version (page précédente) : on ne recharge pas une seconde fois");
  b.etat("1.0.42");
  const c = banc({ mem, reponses: [bon("1.0.42")] });
  c.etat("1.0.41"); c.etat("1.0.42");
  await c.avancer(ATTENTE_MS);
  verifier("VC", c.rechargements === 1 && mem.get(CLE_VERSION) === "1.0.42", "une version suivante recharge de nouveau, une fois");
}

// --- mémoire de l'onglet indisponible : aucun rechargement automatique ------------------------------------------
{
  const cas = {
    "lecture et écriture refusées": { getItem() { throw new Error("refus"); }, setItem() { throw new Error("refus"); } },
    "écriture refusée": { getItem: () => null, setItem() { throw new Error("quota"); } },
    "écriture sans effet": { getItem: () => null, setItem() {} },
    "valeurs qui ne sont pas du texte": { getItem: () => ({ toString: () => "1.0.41" }), setItem() {} },
  };
  const res = [];
  for (const [nom, stockage] of Object.entries(cas)) {
    const b = banc({ stockage, reponses: [bon("1.0.41")] });
    b.etat("1.0.40"); b.etat("1.0.41");
    await b.avancer(ATTENTE_MS);
    const p = b.pings;
    for (let i = 0; i < 20; i++) { b.etat("1.0.41"); await b.avancer(60000); }
    res.push(`${nom} : ${b.rechargements} rechargement, ${b.pings - p} ping de plus, arrêt ${b.veille.arret}`);
    if (b.rechargements !== 0 || b.pings !== p || !b.veille.arret) echecs.push("VD");
  }
  verifier("VD", !echecs.includes("VD"), "mémoire de l'onglet indisponible ou menteuse : pas de rechargement, et la page arrête d'essayer", res.join(" ; "));
}

// --- jamais en boucle : au plus N rechargements par heure -------------------------------------------------------
{
  const t = 1_800_000_000_000;
  const mem = new Map([[CLE_JOURNAL, JSON.stringify(Array.from({ length: RECHARGEMENTS_MAX }, (_, i) => t - i * 60000))]]);
  const b = banc({ t, mem, reponses: [bon("1.0.41")] });
  b.etat("1.0.40"); b.etat("1.0.41");
  await b.avancer(50 * 60000);
  const pendant = b.rechargements;
  await b.avancer(15 * 60000);
  verifier("VE", pendant === 0 && b.rechargements === 1 && !b.veille.arret, `déjà ${RECHARGEMENTS_MAX} rechargements dans l'heure : on attend que l'heure soit passée, puis on recharge (pas d'arrêt définitif)`, `pings ${b.pings}`);
  const vieux = new Map([[CLE_JOURNAL, JSON.stringify(Array.from({ length: 9 }, (_, i) => t - HEURE - 1 - i * 1000))]]);
  const c = banc({ t, mem: vieux, reponses: [bon("1.0.41")] });
  c.etat("1.0.40"); c.etat("1.0.41");
  await c.avancer(ATTENTE_MS);
  verifier("VF", c.rechargements === 1 && JSON.parse(vieux.get(CLE_JOURNAL)).length === 1, "les rechargements de plus d'une heure ne comptent plus (et sont oubliés)");
  let ok = true;
  for (const brut of ["pas du json", "{}", "null", "[1,\"x\",null,{}]", "[" + (t + 5 * HEURE) + "]", ""]) {
    const m = new Map([[CLE_JOURNAL, brut]]);
    const d = banc({ t, mem: m, reponses: [bon("1.0.41")] });
    d.etat("1.0.40"); d.etat("1.0.41");
    await d.avancer(ATTENTE_MS);
    ok &&= d.rechargements === 1 && JSON.parse(m.get(CLE_JOURNAL)).length === 1;
  }
  verifier("VG", ok, "journal abîmé (pas du JSON, dates dans le futur, valeurs fausses) : repart de zéro, sans erreur");
}
{
  // Le pire cas : la version annoncée alterne sans fin entre deux valeurs, et chaque page voit l'autre.
  const mem = new Map();
  let t = 1_800_000_000_000, total = 0, pages = 0, dansLHeure = 0;
  const versions = ["1.0.40", "1.0.41"];
  for (let k = 0; k < 400; k++) {
    const de = versions[k % 2], vers = versions[(k + 1) % 2];
    const b = banc({ t, mem, reponses: [bon(vers)] });
    b.etat(de); b.etat(vers);
    await b.avancer(ATTENTE_MS + 1000);
    t = b.t; pages++; total += b.rechargements;
    if (k < 100) dansLHeure += b.rechargements;      // les 100 premières pages tiennent en moins d'une heure
  }
  const duree = (t - 1_800_000_000_000) / HEURE;
  verifier("VH", dansLHeure <= RECHARGEMENTS_MAX && total <= Math.ceil(duree + 1) * RECHARGEMENTS_MAX,
    "version qui alterne sans fin : le nombre de rechargements reste borné", `${pages} pages en ${duree.toFixed(1)} h : ${total} rechargements (dont ${dansLHeure} la première heure, plafond ${RECHARGEMENTS_MAX} par heure)`);
}

// --- on ne coupe personne ---------------------------------------------------------------------------------------
{
  const t0 = 1_800_000_000_000;
  const b = banc({ t: t0, reponses: [bon("1.0.41")], libre: (t) => t - t0 > 4 * 60000 });      // quelqu'un se sert de l'écran pendant 4 minutes
  b.etat("1.0.40"); b.etat("1.0.41");
  await b.avancer(4 * 60000);
  const avant = b.rechargements;
  await b.avancer(REESSAI_MS + 1);
  verifier("VI", avant === 0 && b.rechargements === 1, "écran utilisé : on attend, puis on recharge dès qu'il est libre", `pings ${b.pings}`);
  const c = banc({ t: t0, reponses: [bon("1.0.41")], libre: () => false });                     // un dialogue oublié : l'écran n'est jamais « libre »
  c.etat("1.0.40"); c.etat("1.0.41");
  await c.avancer(PATIENCE_MS - 5000);
  const tot = c.rechargements;
  await c.avancer(ATTENTE_MS + 4 * REESSAI_MS);
  verifier("VS", tot === 0 && c.rechargements === 1, `écran jamais libre : on patiente ${PATIENCE_MS / 60000} minutes, puis on recharge quand même (audit A40-03)`, `pings ${c.pings}`);
}

// --- paquet annulé, mises à jour enchaînées ---------------------------------------------------------------------
{
  const b = banc({ reponses: [(t) => bon("1.0.40")] });
  b.etat("1.0.40"); b.etat("1.0.41");
  await b.avancer(3000);
  b.etat("1.0.40");                                     // le paquet est annulé avant le premier ping
  await b.avancer(10 * 60000);
  verifier("VJ", b.rechargements === 0 && b.veille.visee === null && b.pings <= 1, "la version revient à celle de la page avant le ping : plus rien à faire", `pings ${b.pings}`);
}
{
  const b = banc({ reponses: [bon("1.0.42")] });
  b.etat("1.0.40"); b.etat("1.0.41");
  await b.avancer(3000);
  b.etat("1.0.42");
  await b.avancer(10 * 60000);
  verifier("VK", b.rechargements === 1 && b.mem.get(CLE_VERSION) === "1.0.42" && b.pings === 1, "deux versions installées coup sur coup : un seul rechargement, pour la dernière", `pings ${b.pings}`);
}
{
  const b = banc({ reponses: [bon("1.0.41")] });
  b.etat("1.0.40"); b.etat("1.0.41");
  await b.avancer(1000); b.etat("1.0.42");
  await b.avancer(1000); b.etat("1.0.41");              // deux préparations en cours pour la même version
  await b.avancer(10 * 60000);
  verifier("VL", b.rechargements === 1, "plusieurs préparations en cours pour la même version : un seul rechargement");
}

// --- correctifs à quatre nombres (audit A40-02) -------------------------------------------------------------------
{
  const b = banc({ reponses: [bon("1.0.40.1")] });
  b.etat("1.0.40"); b.etat("1.0.40.1");
  await b.avancer(ATTENTE_MS);
  const c = banc({ reponses: [bon("1.0.41")] });
  c.etat("1.0.40.1"); c.etat("1.0.41");
  await c.avancer(ATTENTE_MS);
  verifier("VT", b.rechargements === 1 && b.mem.get(CLE_VERSION) === "1.0.40.1" && c.veille.chargee === "1.0.40.1" && c.rechargements === 1,
    "une version de correctif à quatre nombres (1.0.40.1) recharge l'écran comme les autres, dans les deux sens");
}

// --- la page d'après --------------------------------------------------------------------------------------------
{
  const mem = new Map();
  const a = banc({ mem, reponses: [bon("1.0.41")] });
  a.etat("1.0.40"); a.etat("1.0.41");
  await a.avancer(ATTENTE_MS);
  const b = banc({ t: a.t + 2000, mem, reponses: [bon("1.0.41")] });
  b.etat("1.0.41");
  for (let i = 0; i < 100; i++) b.etat("1.0.41");
  await b.avancer(30 * 60000);
  const c = banc({ t: a.t + 2000, mem, reponses: [bon("1.0.41")] });      // variante : le premier état reçu annonce encore l'ancienne version
  c.etat("1.0.40"); c.etat("1.0.41");
  await c.avancer(30 * 60000);
  verifier("VM", a.rechargements === 1 && b.rechargements === 0 && b.pings === 0 && c.rechargements === 0, "la page rechargée ne recharge pas à son tour, même si son premier état annonçait encore l'ancienne version");
}

// --- réglages et branchement dans l'interface -------------------------------------------------------------------
verifier("VN", ATTENTE_MS >= 8000 && REESSAI_MS >= 2000 && RECHARGEMENTS_MAX >= 1 && RECHARGEMENTS_MAX <= 6 && ESSAIS_MAX >= 12,
  "délais prudents : assez d'attente pour que la copie soit finie, peu de rechargements permis par heure", `${ATTENTE_MS} ms, ${REESSAI_MS} ms, ${RECHARGEMENTS_MAX}/h`);
const source = readFileSync(fichier, "utf8");
verifier("VO", !/\b(document|window|location|fetch|localStorage|sessionStorage|navigator|eval|Function)\b/.test(source.replace(/\/\/.*$/gm, "")),
  "le module ne touche à rien du navigateur lui-même (tout lui est fourni)");
const main = readFileSync(fichierMain, "utf8");
const sansCommentaires = main.replace(/\/\/.*$/gm, "");
verifier("VP", /const suivreVersion = \(e\) => \{ if \(session\.auth\.local && !session\.demo\) veilleVersion\.etat\(e\); \};/.test(main),
  "la veille n'est nourrie que sur l'écran de la tour (session locale), jamais en démonstration");
verifier("VQ", (sansCommentaires.match(/location\.reload\(\)/g) || []).length === 2 && /recharger: \(\) => location\.reload\(\)/.test(main) && /tourRevenue\(\)\) location\.reload\(\)/.test(main),
  "main.js ne recharge la page qu'à deux endroits : cette veille, et le retour de la tour après une démonstration subie");
verifier("VU", /fetch\("js\/main\.js", \{ cache: "no-store", signal: ctl\.signal \}\)/.test(main), "avant de recharger, on vérifie aussi que l'interface elle-même est servie (audit A40-04)");
verifier("VR", /fetch\("api\/ping", \{ cache: "no-store", signal: ctl\.signal \}\)/.test(main) && /window\.sessionStorage/.test(main) && !/localStorage\.setItem\("ydz_recharg/.test(main),
  "ping sur la même origine, sans cache et avec délai ; mémoire de l'onglet (effacée quand le navigateur de l'écran redémarre)");

console.log("");
if (echecs.length) { console.log("ÉCHECS : " + [...new Set(echecs)].join(", ")); process.exit(1); }
console.log("Tout passe");

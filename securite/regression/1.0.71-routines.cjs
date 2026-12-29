// Régression 1.0.71 — page « Routines », au navigateur.
//
//   node securite/regression/1.0.71-routines.cjs [dossier des captures]
//
// Hub simulé EN MÉMOIRE sur un port libre, jamais ydzd --sim ; nuit et rapport du matin coupés, assistant marqué « fait ». Vérifie : créer
// depuis un modèle et de zéro, étapes, marques, lancer et arrêter, « si… alors… », tout suspendre, présence, PC, textes hostiles ; l'écran
// de la tour sans code et le mode Invités ; puis, en démonstration, que rien ne déborde du téléphone à l'écran 1920 × 1080.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.argv[2] || '';
const echecs = [];
let bons = 0;
const verifier = (id, ok, texte, detail = '') => {
  console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' && !ok ? ' — ' + (typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 1200) : ''}`);
  if (ok) bons++; else echecs.push(id);
};
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const PIN = '482915';

const SERVICE = String.raw`
import json, os, socket, subprocess, sys, threading, time
sys.path.insert(0, os.path.join(sys.argv[1], "lib"))
sys.dont_write_bytecode = True
class F:
    returncode, stdout, stderr, pid = 0, b"", b"", 0
    def wait(self, *a, **k): return 0
    def communicate(self, *a, **k): return b"", b""
    def poll(self): return 0
subprocess.run = subprocess.Popen = lambda *a, **k: F()
from ydz import auth, config, majydz, mondes, paquet, photos, sauvegarde, visiteur
from ydz.daemon import serve
from ydz.node import Node
from ydz.sim import SimSystem
t = sys.argv[2]
paquet.SAUVEGARDES, paquet.JOURNAL, majydz.DOSSIER = t + "/sv", t + "/paquets.log", t + "/maj"
sauvegarde.DOSSIER_TMP, photos.DOSSIER, mondes.DOSSIER = t + "/sauvegarde-tmp", t + "/cadre-photo", t + "/mondes"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
s = SimSystem("forge", sys.argv[1])
n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False, rotation_s=0))
n.local.open = False
h = n.hub
h.sauvegarde.regler({"actif": True})
s.files[h.wol.CLE] = "x"
v = h.voisins
v.moi = "02:00:00:00:00:99"
for m, nom in (("02:00:00:00:00:11", "Téléphone d'Alex <img src=x onerror=window.__xss=1>"), ("02:00:00:00:00:12", "Tablette de Sam")):
    v.connus[m] = {"nom_perso": nom, "connu": True, "prevenir": False, "ip": "192.168.1.9", "nom_auto": "", "premiere_vue": 1, "derniere_vue": int(time.time()) - 60}
n.collector.refresh_docker(); n._raw = n.collector.collect()
ns = n.status
def statut():
    st = ns(); st["temp"] = 45.0; st["etat"], st["alertes"] = "ok", []
    return st
n.status = statut
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
def boucle():
    while True:
        try:
            h.ecran_vivant.tick(); h.invites.tick(); h.presence.tick(); h.routines.tick(); h.automatismes.tick(45.0)
            if n.events.listeners:
                n.events.publish("etat", h.snapshot(n.status()))
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(1)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
for l in sys.stdin:
    o = json.loads(l)
    for d in (h.routines.debit, h.presence.debit, h.pc_auto.debit, h.invites.debit, h.ecran_vivant.debit): d.vus.clear()
    if "historique" in o:
        for x in (True, False): h.presence._noter(x, int(time.time()) - (90 if x else 30))
    if "pause" in o:
        h.routines.noter_etat("pauses", h.automatismes.liste()[0]["id"], {"raison": "boucle", "t": int(time.time())})
    print(json.dumps({"routines": h.routines.liste(), "autos": h.automatismes.liste(), "suspendu": h.routines.suspendu(), "mode": h.modes.actif(), "encours": len(h.routines.courantes), "musique": h.musique.reglages(),
                      "presence": h.presence.reglages(), "hist": len(h.presence.status()["historique"]), "pc": h.pc_auto.reglages(), "photos": h.archive_photos.reglages(), "pauses": h.routines.etat()["pauses"], "tele": h.ecran_vivant.tele["page"]}), flush=True)
srv.shutdown()
`;

async function capture(p, nom) { if (!CAPTURES) return; fs.mkdirSync(CAPTURES, { recursive: true }); await p.screenshot({ path: path.join(CAPTURES, nom) }); }
const attendre = async (f, ms = 7000, pas = 80) => { const t = Date.now(); for (;;) { let r = null; try { r = await f(); } catch { r = null; } if (r) return r; if (Date.now() - t > ms) return null; await pause(pas); } };

const DEFAUTS = (racine) => {
  const vu = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  const dans = [...document.querySelectorAll(`${racine} *`)].filter(vu);
  const boites = dans.filter((e) => e.tagName === 'BUTTON');
  const chevauche = [];
  for (let i = 0; i < boites.length; i++) for (let j = i + 1; j < boites.length; j++) {
    const a = boites[i], b = boites[j];
    if (a.contains(b) || b.contains(a) || a.closest('.etat-commun') || b.closest('.etat-commun')) continue;
    const x = a.getBoundingClientRect(), y = b.getBoundingClientRect();
    if (Math.min(x.right, y.right) - Math.max(x.left, y.left) > 2 && Math.min(x.bottom, y.bottom) - Math.max(x.top, y.top) > 2 && !a.closest('.dlg-corps') !== !b.closest('.dlg-pied')) chevauche.push(`${a.textContent.trim().slice(0, 16)}/${b.textContent.trim().slice(0, 16)}`);
  }
  return {
    vus: dans.length,
    large: document.documentElement.scrollWidth > innerWidth ? document.documentElement.scrollWidth : 0,
    hors: dans.filter((e) => !e.closest('svg') && (e.getBoundingClientRect().right > innerWidth + 1 || e.getBoundingClientRect().left < -1)).map((e) => e.className || e.tagName).slice(0, 6),
    coupes: dans.filter((e) => e.children.length === 0 && e.textContent.trim() && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0 && getComputedStyle(e).display !== 'inline' && getComputedStyle(e).textOverflow !== 'ellipsis' && !e.classList.contains('visuel-cache')).map((e) => `${e.parentElement.className}>${e.className || e.tagName}:${e.textContent.slice(0, 20)}`).slice(0, 6),
    boutons: boites.filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.trim().slice(0, 24)).slice(0, 6),
    petits: innerWidth > 500 ? [] : boites.filter((e) => !e.classList.contains('inter') && (e.offsetHeight < 43 || e.offsetWidth < 43)).map((e) => `${e.textContent.trim().slice(0, 20)} ${e.offsetWidth}x${e.offsetHeight}`).slice(0, 6),
    chevauche: chevauche.slice(0, 6),
  };
};
const propre = (d) => d.vus > 0 && !d.large && !d.hors.length && !d.coupes.length && !d.boutons.length && !d.petits.length && !d.chevauche.length;

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-rout71-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const suite = () => new Promise((res, rej) => { lignes.once('line', (l) => res(JSON.parse(l))); setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000).unref(); });
  const info = await suite();
  let file = Promise.resolve();
  const dire = (o = {}) => (file = file.then(async () => { const r = suite(); service.stdin.write(JSON.stringify(o) + '\n'); return r; }));
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const req = async (methode, route, corps, h = ECRAN) => { const r = await fetch(B + route, { method: methode, headers: h, body: corps === undefined ? undefined : JSON.stringify(corps) }); return { s: r.status, j: await r.json() }; };
  await req('POST', '/api/auth/pin', { pin: PIN });
  const jeton = (await req('POST', '/api/auth/connexion', { pin: PIN }, { 'Content-Type': 'application/json' })).j.jeton;
  const nav = await chromium.launch();
  const errs = [];
  const ouvrir = async (o, nom) => {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 800 }, ...o });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
    p.on('console', (m) => { if (m.type() === 'warning' && /sans gestionnaire/.test(m.text()) || m.type() === 'error' && /Content Security/.test(m.text())) errs.push(`${nom} : ${m.text()}`); });
    return { ctx, p };
  };
  const pret = (p) => p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 20000 });
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const aller = async (p, o) => { await p.evaluate((x) => { location.hash = x; }, `#/routines/${o}`); await p.waitForSelector(`.jn-onglets a.actif[href="#/routines/${o}"]`); await pause(300); };
  const texte = (p, s = '.scene') => p.evaluate((x) => document.querySelector(x)?.innerText || '', s);
  const D = '.calque.dessus ';
  try {
    const T = await ouvrir(TEL, 'téléphone'), q = T.p;
    await T.ctx.addInitScript((j) => sessionStorage.setItem('ydz_jeton', j), jeton);
    await q.goto(`${B}/#/routines`);
    await pret(q);
    await q.waitForSelector('[data-action="rt-modele"]');
    await q.evaluate(() => { location.hash = '#/accueil'; });
    const lien = await attendre(() => q.evaluate(() => Boolean(document.querySelector('a[data-cle="rt-lien"]'))));
    await capture(q, 'tel-accueil-lien.png');
    await q.tap('a[data-cle="rt-lien"]');
    await q.waitForSelector('[data-action="rt-modele"]');
    verifier('Q1', lien && await q.evaluate(() => document.querySelectorAll('.rt-routine').length === 0 && document.querySelectorAll('[data-action="rt-modele"]').length === 4), "au départ : un lien sur l'accueil, aucune routine, quatre modèles");
    await q.tap('[data-action="rt-modele"][data-nom="Bonne nuit"]');
    await q.waitForSelector(D + '.rt-etapes li');
    await q.tap(D + '[data-action="r-marque"][data-k="ecran"]');
    await q.tap(D + '[data-action="r-ok"]');
    let r = await attendre(async () => (await dire()).routines[0]);
    verifier('Q2', r?.nom === 'Bonne nuit' && r.actions.length === 4 && r.ecran && !r.jeton && r.horaire === null, 'un modèle, enregistré avec sa marque « écran »', r);
    await q.waitForSelector('[data-action="rt-creer"]');
    await q.tap('[data-action="rt-creer"]');
    await q.fill(D + '[data-champ="rNom"]', 'Test <b>Sam</b>');
    const ajouter = async (type, faire) => { await q.tap(D + '[data-action="r-ajouter"]'); await q.tap(D + `[data-action="a-type"][data-t="${type}"]`); if (faire) await faire(); await q.tap(D + '[data-action="a-ok"]'); await q.waitForSelector(D + '[data-action="r-ajouter"]'); };
    await ajouter('musique', async () => { await q.tap(D + '[data-k="commande"][data-v="volume"]'); await q.tap(D + '[data-k="valeur"][data-v="40"]'); });
    await ajouter('attendre', async () => { await q.tap(D + '[data-k="minutes"][data-v="5"]'); });
    await ajouter('message', async () => { await q.fill(D + '[data-champ="aTexte"]', '<img src=x onerror=window.__xss=1>'); });
    await ajouter('mode', async () => { await q.tap(D + '[data-k="mode"][data-v="cinema"]'); await q.tap(D + '[data-k="duree"][data-v="3h"]'); });
    await q.tap(D + '[data-action="r-monter"][data-i="1"]');
    await q.tap(D + '[data-action="r-horaire"]');
    await q.tap(D + '[data-action="r-jour"][data-j="dim"]');
    await q.fill(D + '[data-champ="rHeure"]', '06:45');
    const edite = await q.evaluate(DEFAUTS, D.trim() + ' .dialogue');
    await q.tap(D + '[data-action="r-ok"]');
    r = await attendre(async () => (await dire()).routines[1]);
    verifier('Q3', r && r.actions.map((a) => a.type).join() === 'attendre,musique,message,mode' && r.actions[1].valeur === 40 && r.actions[3].duree === '3h' && r.horaire.heure === '06:45' && r.horaire.jours.join() === 'lun,mar,mer,jeu,ven,sam', 'une routine de zéro : étapes réglées, déplacées, horaire', r);
    verifier('Q4', propre(edite), "l'éditeur tient sur le téléphone", edite);
    await q.waitForFunction(() => document.querySelectorAll('.rt-routine').length === 2);
    verifier('Q5', await q.evaluate(() => !window.__xss && !document.querySelector('.scene img') && document.querySelector('.scene').innerText.includes('onerror=')), 'noms et textes hostiles : affichés comme du texte');
    await q.tap(`[data-action="rt-lancer"][data-id="${r.id}"]`);
    let e = await attendre(async () => { const d = await dire(); return d.encours === 1 && d; });
    const vuEtape = await attendre(() => q.evaluate(() => document.querySelector('.rt-routine.cours small')?.innerText.includes('Étape 1 sur 4')));
    await q.tap(`[data-action="rt-arreter"][data-id="${r.id}"]`);
    const fini = await attendre(async () => (await dire()).encours === 0);
    verifier('Q6', e && vuEtape && fini && (await dire()).mode === 'normal' && (await attendre(() => q.evaluate(() => document.querySelector('.rt-journal')?.innerText.includes('Arrêtée')))), 'lancer, voir l\'étape, arrêter ; le journal le dit');

    // ================================================================================ si… alors…
    await aller(q, 'autos');
    await q.tap('[data-action="rt-auto-creer"]');
    await q.fill(D + '[data-champ="sNom"]', 'Soir');
    await q.tap(D + '[data-action="s-type"][data-v="soleil"]');
    await q.tap(D + '[data-action="s-set"][data-k="decalage"][data-v="-30"]');
    await q.tap(D + '[data-action="s-action"]');
    const sansAttendre = await q.evaluate((d) => !document.querySelector(d + '[data-t="attendre"]'), D);
    await q.tap(D + '[data-action="a-type"][data-t="veilleuse"]');
    await q.tap(D + '[data-action="a-ok"]');
    await q.waitForSelector(D + '[data-action="s-ok"]:not([disabled])');
    const edite2 = await q.evaluate(DEFAUTS, D.trim() + ' .dialogue');
    await q.tap(D + '[data-action="s-ok"]');
    e = await attendre(async () => (await dire()).autos[0]);
    verifier('Q7', e?.declencheur.decalage === -30 && e.declencheur.quand === 'coucher' && e.quoi.action.type === 'veilleuse' && e.absent && !e.vacances && sansAttendre && propre(edite2), '« si le soleil se couche, alors veilleuse »', [e, edite2]);
    await q.waitForSelector('[data-action="rt-auto"]');
    await q.tap('[data-action="rt-auto"]');
    await q.tap(D + '[data-action="s-type"][data-v="telephone"]');
    await q.waitForSelector(D + '.bandeau.warn');
    await q.tap(D + `[data-action="s-routine"][data-v="${r.id}"]`);
    await q.tap(D + '[data-action="s-ok"]');
    e = await attendre(async () => { const a = (await dire()).autos[0]; return a.quoi.routine && a; });
    verifier('Q8', e?.declencheur.type === 'telephone' && e.quoi.routine === r.id, 'modifiée : téléphone, vers une routine ; prévient que le suivi est éteint', e);
    await dire({ pause: true });
    await q.reload(); await pret(q);
    await q.waitForSelector('[data-action="rt-reprendre"]');
    await q.tap('[data-action="rt-reprendre"]');
    const rep = await attendre(async () => !Object.keys((await dire()).pauses).length);
    await q.tap('[data-action="rt-suspendre"][data-v="1"]');
    const sus = await attendre(async () => (await dire()).suspendu);
    await q.waitForSelector('[data-cle="rt-susp"]');
    await q.tap('[data-action="rt-suspendre"][data-v="0"]');
    verifier('Q9', rep && sus && (await attendre(async () => !(await dire()).suspendu)), 'relancer une automatisation en pause ; tout suspendre, tout reprendre');

    // ================================================================================ A71-15 : un déclencheur que d'autres peuvent provoquer
    await q.tap('[data-action="rt-auto-creer"]');
    await q.fill(D + '[data-champ="sNom"]', 'Partie');
    await q.tap(D + '[data-action="s-type"][data-v="joueur"]');
    await q.tap(D + '[data-action="s-action"]'); await q.tap(D + '[data-action="a-type"][data-t="pc"]'); await q.tap(D + '[data-action="a-ok"]');
    await q.waitForSelector(D + '.rt-danger');
    const avert = await q.evaluate((x) => [document.querySelector(x + '.rt-danger .bandeau').innerText.trim(), document.querySelector(x + '[data-action="s-ok"]').disabled], D);
    const refus = await req('POST', '/api/routines', { action: 'auto', nom: 'Directe', declencheur: { type: 'joueur' }, quoi: { action: { type: 'pc', cible: 'pc' } } }, { Authorization: `Bearer ${jeton}`, 'Content-Type': 'application/json' });
    const dlgDanger = await q.evaluate(DEFAUTS, D.trim() + ' .dialogue');
    await q.tap(D + '[data-action="s-marque"][data-k="tiers"]');
    await q.waitForSelector(D + '[data-action="s-ok"]:not([disabled])');
    await q.tap(D + '[data-action="s-ok"]');
    const forte = await attendre(async () => (await dire()).autos.find((a) => a.nom === 'Partie'));
    verifier('Q17', /tout joueur.*sans ton code.*réveiller un PC/.test(avert[0]) && avert[1] && refus.s === 400 && refus.j.code === 'tiers' && refus.j.erreur.startsWith(avert[0]) && forte?.tiers?.join() === 'pc:pc::' && propre(dlgDanger), "joueur → réveiller le PC : l'avertissement du démon, et rien sans l'accepter", [avert, refus, forte, dlgDanger]);
    await attendre(() => q.evaluate(() => document.querySelectorAll('.rt-auto').length === 2));

    // ================================================================================ présence, PC
    await aller(q, 'presence');
    await q.waitForSelector('[data-action="rt-p-choisir"]');
    const eteint = await q.evaluate(() => [...document.querySelectorAll('.vue-routines .inter')].every((i) => i.getAttribute('aria-checked') === 'false'));
    await q.tap('[data-action="rt-p-choisir"]');
    await q.tap(D + '.choix');
    await attendre(async () => (await dire()).presence.mac);
    for (const k of ['actif', 'absent_auto', 'historique']) { await q.tap(`[data-action="rt-p"][data-k="${k}"]`); await q.waitForSelector(`[data-action="rt-p"][data-k="${k}"][aria-checked="true"]`); }
    await q.tap('[data-action="rt-p-minutes"][data-v="30"]');
    await q.fill('[data-champ="nuit_fin"]', '09:00');
    await q.tap('[data-action="rt-p-nuit"]');
    e = await attendre(async () => { const p = (await dire()).presence; return p.nuit_fin === '09:00' && p; });
    verifier('Q10', eteint && e?.actif && e.absent_auto && e.historique && e.minutes === 30 && await q.evaluate(() => !window.__xss), 'présence : tout éteint au départ, puis réglée', e);
    await dire({ historique: true });
    await q.reload(); await pret(q);
    await q.waitForSelector('[data-action="rt-p-effacer"]');
    await q.tap('[data-action="rt-p-effacer"]'); await q.tap(D + '[data-action="valider"]');
    // 1.0.73 : ce qui efface se demande en deux gestes : la tour refuse le premier (rien n'est effacé), puis le bouton se tient 2 secondes
    const deuxGestes = async () => { const avant = (await dire()).hist, b = await (await q.waitForSelector('[data-tenir]')).boundingBox(); await q.mouse.move(b.x + b.width / 2, b.y + b.height / 2); await q.mouse.down(); await pause(2300); await q.mouse.up(); return avant; };
    const garde = await deuxGestes();
    verifier('Q11', garde > 0 && await attendre(async () => (await dire()).hist === 0), 'historique effacé, après confirmation');
    // B71-01, B71-10 : ce que la page dit, historique éteint, et « Effacer » toujours là
    await q.tap('[data-action="rt-p"][data-k="historique"]');
    await deuxGestes();
    await q.waitForSelector('[data-action="rt-p"][data-k="historique"][aria-checked="false"]');
    const dit = await texte(q);
    await q.tap('[data-action="rt-p-effacer"]'); await q.tap(D + '[data-action="valider"]'); await deuxGestes();
    verifier('Q22', /laissent quand même leur heure dans le journal d'activité, sans dire pourquoi, jusqu'à « Effacer »/.test(dit) && /dans les 30 minutes avant de partir, il finit aussi à ton retour/.test(dit) && await attendre(() => q.evaluate(() => !document.querySelector('.calque .dialogue'))), 'historique éteint : la page dit ce qui reste, et « Effacer » marche', dit);
    await aller(q, 'pc');
    await q.waitForSelector('[data-action="rt-q"]');
    await q.tap('[data-action="rt-q"][data-b="sauvegarde"][data-k="actif"]');
    await q.waitForSelector('[data-action="rt-q"][data-k="reeteindre"]');
    await q.tap('[data-action="rt-q"][data-k="reeteindre"]');
    await q.fill('[data-champ="pcHeure_sauvegarde"]', '02:15');
    await q.tap('[data-action="rt-q-heure"][data-b="sauvegarde"]');
    await q.tap('[data-action="rt-q"][data-b="extinction"][data-k="actif"]');
    await q.waitForSelector('[data-action="rt-q-jour"][data-b="extinction"][data-j="sam"]');
    await q.tap('[data-action="rt-q-jour"][data-b="extinction"][data-j="sam"]');
    await q.tap('[data-action="rt-q"][data-b="photos"]');
    await q.tap('[data-action="rt-q-garder"][data-v="3"]');
    e = await attendre(async () => { const d = await dire(); return d.photos.garder === 3 && d.photos.actif && d.pc.extinction.jours.length === 6 && d; });
    verifier('Q12', e?.pc.sauvegarde.actif && e.pc.sauvegarde.reeteindre && e.pc.sauvegarde.heure === '02:15' && e.pc.extinction.actif && !e.pc.reveil.actif, 'sauvegarde de la nuit, extinction, photos : réglées', e?.pc);
    await q.evaluate(() => { location.hash = '#/accueil'; });
    verifier('Q13', await attendre(() => q.evaluate(() => document.querySelector('.rt-bande')?.innerText.includes('Bonne nuit'))), "l'accueil montre les routines marquées");
    await T.ctx.close();

    // ================================================================================ écran de la tour, sans code
    const E = await ouvrir({ viewport: { width: 1024, height: 600 }, hasTouch: true }, 'écran'), p = E.p;
    const billet = (await req('POST', '/api/ecran/billet', {})).j.billet;
    await p.goto(`${B}/?affichage=1&billet=${billet}`);
    await pret(p);
    await p.waitForSelector('[data-action="rt-ouvrir-ecran"]', { timeout: 15000 });
    await p.tap('[data-action="rt-ouvrir-ecran"]');
    await p.waitForSelector('.rt-ecran .rt-bouton');
    const vus = await p.evaluate(() => [...document.querySelectorAll('.rt-ecran .rt-bouton span')].map((x) => x.innerText));
    await p.tap('.rt-ecran .rt-bouton');
    e = await attendre(async () => (await dire()).encours === 1);
    const marque = await attendre(() => p.evaluate(() => Boolean(document.querySelector('.rt-bouton.cours'))));
    await p.tap('.ev-veilleuse');                      // la routine allume la veilleuse : elle couvre l'écran, un toucher la ferme
    await p.waitForFunction(() => !document.querySelector('.ev-veilleuse'));
    await p.tap('.rt-ecran .rt-bouton');
    verifier('Q14', vus.join() === 'Bonne nuit' && e && marque && (await attendre(async () => (await dire()).encours === 0)), "écran sans code : seulement la routine marquée ; la lancer, l'arrêter", vus);
    await req('POST', '/api/ecran-vivant', { action: 'tele', commande: 'page', page: 'routines' });
    await req('POST', '/api/invites', { duree: '2h' });
    verifier('Q15', await attendre(() => p.evaluate(() => !document.querySelector('.rt-ecran') && !document.body.innerText.includes('Bonne nuit'))), "mode Invités : les routines disparaissent de l'écran");
    await E.ctx.close();

    // ================================================================================ démonstration : mise en page, captures
    const D1 = await ouvrir(TEL, 'démo téléphone'), d = D1.p;
    const pages = {};
    await d.goto(`${B}/?demo=1#/routines`); await pret(d); await d.waitForSelector('.rt-routine');
    for (const o of ['routines', 'autos', 'presence', 'pc']) {
      await aller(d, o); await d.waitForSelector('.scene .carte'); await pause(400);
      pages[o] = await d.evaluate(DEFAUTS, '.scene');
      await capture(d, `tel-${o}.png`);
      if (CAPTURES) { await d.setViewportSize({ width: 390, height: 2900 }); await pause(200); await capture(d, `tel-${o}-entier.png`); await d.setViewportSize({ width: 390, height: 844 }); }
    }
    if (CAPTURES) { await aller(d, 'pc'); await d.evaluate(() => document.querySelector('[data-cle="rt-q-photos"]').scrollIntoView()); await pause(200); await capture(d, 'tel-archive-photos.png'); }
    await aller(d, 'routines'); await d.tap('.rt-routine .rt-corps-carte'); await d.waitForSelector(D + '.rt-etapes'); await pause(400);
    pages.editeur = await d.evaluate(DEFAUTS, D.trim() + ' .dialogue'); await capture(d, 'tel-editeur-routine.png');
    await d.tap(D + '[data-action="r-ajouter"]'); await pause(400); pages.types = await d.evaluate(DEFAUTS, D.trim() + ' .dialogue'); await capture(d, 'tel-choix-action.png');
    for (const t of ['mode', 'minuteur', 'musique', 'veilleuse', 'ecran', 'message', 'pc', 'app', 'notification', 'attendre']) {
      await d.tap(D + `[data-action="a-type"][data-t="${t}"]`); await pause(120);
      pages[`action ${t}`] = await d.evaluate(DEFAUTS, D.trim() + ' .dialogue');
      if (t === 'veilleuse') await capture(d, 'tel-action-veilleuse.png');
      await d.tap(D + '[data-action="a-retour"]');
    }
    await d.tap(D + '[data-action="fermer"]'); await d.tap(D + '.dlg-pied [data-action="fermer"]');
    await aller(d, 'autos'); await d.tap('.rt-auto .rt-corps-carte'); await d.waitForSelector(D + '.rt-si'); await pause(400);
    pages.si = await d.evaluate(DEFAUTS, D.trim() + ' .dialogue'); await capture(d, 'tel-editeur-si-alors.png');
    for (const t of ['heure', 'soleil', 'mode', 'telephone', 'pc', 'alerte', 'joueur', 'temperature']) { await d.tap(D + `[data-action="s-type"][data-v="${t}"]`); await pause(100); pages[`si ${t}`] = await d.evaluate(DEFAUTS, D.trim() + ' .dialogue'); }
    // A71-15, A71-17 : la marque dans l'éditeur, l'erreur longue, les photos illisibles, le lien de l'accueil
    await d.tap(D + '[data-action="s-type"][data-v="joueur"]'); await d.tap(D + '[data-action="s-routine"]:nth-child(4)'); await d.waitForSelector(D + '.rt-danger');
    await d.evaluate((x) => document.querySelector(x + '.rt-danger').scrollIntoView({ block: 'center' }), D); await pause(300);
    pages['si tiers'] = await d.evaluate(DEFAUTS, D.trim() + ' .dialogue'); await capture(d, 'tel-editeur-tiers.png');
    await d.goto(`${B}/?demo=1&routines=plein#/routines/pc`); await d.reload(); await pret(d); await d.waitForSelector('[data-cle="rt-q-photos"] .bandeau.warn');
    pages['PC plein'] = await d.evaluate(DEFAUTS, '.scene');
    const photosDites = await texte(d, '[data-cle="rt-q-photos"]');
    if (CAPTURES) { await d.setViewportSize({ width: 390, height: 3200 }); await pause(200); await capture(d, 'tel-pc-erreurs.png'); await d.setViewportSize({ width: 390, height: 844 }); }
    await d.goto(`${B}/?demo=1&routines=vide#/accueil`); await d.reload(); await pret(d); await d.waitForSelector('a[data-cle="rt-lien"]'); await pause(300);
    const lienA = await d.evaluate(() => { const b = document.querySelector('a[data-cle="rt-lien"]').getBoundingClientRect(); const nav = [...document.querySelectorAll('nav')].map((x) => x.getBoundingClientRect()).filter((x) => x.height > 0 && x.bottom > innerHeight - 40 && x.top > innerHeight / 2).map((x) => x.top); return [b.bottom, Math.min(innerHeight, ...nav), !!document.querySelector('.mq-routines a[href="#/routines"]') && !!document.querySelector('.mq-outils a[href="#/routines"]')]; });      // 1.0.75 : la mosaïque met d'abord ce qui se passe ; le lien a sa tuile, et une entrée dans « Outils »
    await capture(d, 'tel-accueil-lien-demo.png');
    // 1.0.75 : le lien de l'accueil a changé de place, et c'est voulu. L'ancien bandeau a disparu ; la page Routines a maintenant sa tuile
    // (« Tout voir »), « Outils », la recherche et les favoris.
    verifier('Q18', lienA[2] && /sauf 3 photos illisibles/.test(photosDites) && photosDites.includes('2026-08-14_a1b2c3d4.jpg'), "le lien « Routines et automatisations » est sur l'accueil, dans sa tuile et dans « Outils » ; photos illisibles comptées et nommées", [lienA, photosDites]);
    await D1.ctx.close();
    const D2 = await ouvrir({ viewport: { width: 1440, height: 900 } }, 'démo PC'), c = D2.p;
    await c.goto(`${B}/?demo=1#/routines`); await pret(c); await c.waitForSelector('.rt-routine');
    for (const o of ['routines', 'autos', 'presence', 'pc']) { await aller(c, o); await c.waitForSelector('.scene .carte'); await pause(900); pages[`PC ${o}`] = await c.evaluate(DEFAUTS, '.scene'); await capture(c, `pc-${o}.png`); }
    await c.goto(`${B}/?demo=1&routines=vide#/routines`); await c.reload(); await pret(c); await c.waitForSelector('[data-action="rt-modele"]'); await pause(300);
    pages['PC vide'] = await c.evaluate(DEFAUTS, '.scene'); await capture(c, 'pc-vide.png');
    await D2.ctx.close();
    const rates = Object.entries(pages).filter(([, x]) => !propre(x));
    verifier('Q16', !rates.length, `téléphone 390 px et PC : rien ne déborde, ne se coupe ni ne se chevauche (${Object.keys(pages).length} vues)`, rates);
    const ecrans = {}, plein = {};
    for (const [w, h] of [[1024, 600], [1280, 800], [1920, 1080]]) {
      const X = await ouvrir({ viewport: { width: w, height: h }, hasTouch: true }, `écran ${w}`), x = X.p;
      await x.goto(`${B}/?demo=1&affichage=1&rotation=0`); await pret(x); await x.waitForSelector('[data-action="rt-ouvrir-ecran"]', { timeout: 15000 });
      await pause(500);
      const accueil = await x.evaluate(DEFAUTS, '.mosaique'); await capture(x, `ecran-${w}-accueil.png`);
      await x.tap('[data-action="rt-ouvrir-ecran"]'); await x.waitForSelector('.rt-ecran .rt-bouton'); await pause(500);
      const bas = await x.evaluate(() => Math.max(...[...document.querySelectorAll('.rt-ecran .rt-bouton')].map((b) => b.getBoundingClientRect().bottom)) <= innerHeight);
      ecrans[w] = [accueil, await x.evaluate(DEFAUTS, '.rt-ecran'), bas]; await capture(x, `ecran-${w}-routines.png`);
      await x.goto(`${B}/?demo=1&affichage=1&rotation=0&routines=plein`); await pret(x); await x.waitForSelector('[data-action="rt-ouvrir-ecran"]', { timeout: 15000 });
      const nom = await x.evaluate(() => { const e = document.querySelector('.rt-ouvre span'); return e && e.getBoundingClientRect().width > 30 ? e.innerText : ''; });
      await x.tap('[data-action="rt-ouvrir-ecran"]'); await x.waitForFunction(() => document.querySelectorAll('.rt-ecran .rt-bouton').length === 20); await pause(400);
      const tous = await x.evaluate(() => [...document.querySelectorAll('.rt-ecran .rt-bouton')].every((b) => { const k = b.getBoundingClientRect(); return k.bottom <= innerHeight && k.right <= innerWidth && k.height >= 70; }));
      plein[w] = [nom, tous, await x.evaluate(DEFAUTS, '.rt-ecran')]; await capture(x, `ecran-${w}-20-routines.png`);
      await X.ctx.close();
    }
    const malPlein = Object.entries(plein).filter(([, [nom, tous, def]]) => nom !== 'Routines' || !tous || !propre(def));
    verifier('Q19', !malPlein.length, "écran de la tour : le bouton dit « Routines » ; vingt routines marquées, toutes atteignables", malPlein);
    const mauvais = Object.entries(ecrans).filter(([, [a, b, bas]]) => !propre(a) || !propre(b) || !bas);
    verifier('Q20', !mauvais.length, "écran de la tour 1024 × 600, 1280 × 800, 1920 × 1080 : boutons entiers, sans défilement", mauvais);
    verifier('Q21', !errs.length, 'aucune erreur de script, de CSP ni action sans gestionnaire', errs);
  } catch (ex) {
    verifier('FIN', false, 'essai interrompu', String(ex.stack || ex) + ' ' + errs.join(' | '));
  } finally {
    await nav.close();
    service.stdin.end();
    setTimeout(() => service.kill(), 500);
    await pause(700);
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length ? `${echecs.length} échec(s) : ${echecs.join(', ')}` : `Tout est bon (${bons}).`}`);
  process.exit(echecs.length ? 1 : 0);
})();

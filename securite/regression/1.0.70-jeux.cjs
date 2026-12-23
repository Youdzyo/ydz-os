// Régression 1.0.70 — page « Serveurs de jeu » et sa page sur l'écran de la tour, au navigateur.
//
//   node securite/regression/1.0.70-jeux.cjs [dossier des captures]
//
// Hub simulé EN MÉMOIRE sur un port libre, faux Docker et faux serveur Minecraft, jamais ydzd --sim ; nuit et rapport du matin coupés,
// assistant marqué « fait ». Vérifie : adresse et copie, message, commandes sous code, liste blanche, classement, archives, réglages,
// journal (texte hostile, filtres, code), écran de la tour, mode Invités ; puis, en démonstration, que rien ne déborde.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.argv[2] || '';
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' && !ok ? ' — ' + (typeof detail === 'string' ? detail : JSON.stringify(detail)).slice(0, 1200) : ''}`); if (!ok) echecs.push(id); };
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
from ydz.sysapi import Res
t = sys.argv[2]
paquet.SAUVEGARDES, paquet.JOURNAL, majydz.DOSSIER = t + "/sv", t + "/paquets.log", t + "/maj"
sauvegarde.DOSSIER_TMP, photos.DOSSIER, mondes.DOSSIER = t + "/sauvegarde-tmp", t + "/cadre-photo", t + "/mondes"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
s = SimSystem("forge", sys.argv[1])
donnees = sys.argv[1] + "/essai/minecraft"
os.makedirs(donnees + "/data/world")
open(donnees + "/data/world/level.dat", "w").write("x" * 1000)
props = [False]
def ecrire(noms):
    open(donnees + "/data/server.properties", "w").write("white-list=%s\nrcon.password=SecretRcon\n" % ("true" if props[0] else "false"))
    open(donnees + "/data/whitelist.json", "w").write(json.dumps([{"name": x} for x in noms]))
liste = ["Tibo"]
ecrire(liste)
joueurs, rcon = ["Tibo", "Pixel_31"], []
JOURNAL = ["[12:00:00] [Server thread/INFO]: Tibo joined the game", "[12:00:01] [Server thread/INFO]: <Tibo> <img src=x onerror=window.__xss=1>",
           "[12:00:02] [Server thread/WARN]: Can't keep up! Is the server overloaded? Running 2034ms or 40 ticks behind", "[12:00:03] [Server thread/INFO]: Preparing spawn area: 84%"]
vrai = s._cmd_docker
def docker(argv, entree):
    if argv[1] == "exec":
        c = argv[-1]; rcon.append(c)
        m = c.split(" ")
        if c.startswith("whitelist add"): liste.append(m[2])
        if c.startswith("whitelist remove"): liste.remove(m[2])
        if c in ("whitelist on", "whitelist off"): props[0] = c.endswith("on")
        ecrire(liste)
        if c.startswith("kick"): joueurs.remove(m[1])
        return "There are %d of a max of 10 players online: %s" % (len(joueurs), ", ".join(joueurs)) if c == "list" else "Automatic saving is now enabled" if c == "save-on" else "ok"
    if argv[1] == "ps":
        return "".join(json.dumps(dict(json.loads(l), ID="%064x" % (i + 1))) + "\n" for i, l in enumerate(vrai(argv, entree).splitlines()))
    if argv[1] == "compose" and "logs" in argv:
        return "".join("minecraft-1  | 2026-12-23T11:00:0%d.1Z %s\n" % (i, l) for i, l in enumerate(JOURNAL))
    return vrai(argv, entree)
s._cmd_docker = docker
st = json.loads(s.files["/var/lib/ydz/etat.json"])
st["apps"]["minecraft"].update(donnees=donnees, reglages={"TYPE": "PAPER", "VERSION": "LATEST"})
s.files["/var/lib/ydz/etat.json"] = json.dumps(st)
n = Node(s, config.Config(*config.parse_conf("noeuds=forge\nrole=forge\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False, rotation_s=0))
n.local.open = False
def mesurer():
    if n.apps.maitrise.tourne("minecraft"):
        n.hub.minecraft.mesurer(lambda ip, port: {"players": {"online": len(joueurs), "max": 10, "sample": [{"name": x} for x in joueurs]}, "version": {"name": "Paper 1.21.1"},
                                                  "description": "Bienvenue <img src=x onerror=window.__xss=1>"})
    else:
        n.hub.minecraft.mesurer()
n.collector.refresh_docker(); n._raw = n.collector.collect()
mesurer()
n.hub.jeux.temps._dernier -= 100000
for k in range(90): n.hub.jeux.temps._dernier -= 60; n.hub.jeux.temps.noter(["Tibo"] if k > 30 else ["Tibo", "Pixel_31"])
ns = n.status
def statut():
    st = ns(); st["temp"] = 45.0; st["etat"], st["alertes"] = "ok", []
    return st
n.status = statut
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
def boucle():
    while True:
        try:
            n.collector.refresh_docker(); n._raw = n.collector.collect(); mesurer()
            n.hub.ecran_vivant.tick(); n.hub.invites.tick(); n.hub.jeux.tick()
            if n.events.listeners:
                n.events.publish("etat", n.hub.snapshot(n.status()))
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(1)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
for l in sys.stdin:
    o = json.loads(l)
    if "debits" in o:
        for d in (n.hub.jeux.debit, n.hub.jeux.debit_console, n.hub.jeux.debit_total, n.hub.jeux.debit_sauver): d.vus.clear()
        n.apps.maitrise._lectures = []
    if "refus" in o: n.hub.jeux._noter(maj_refusee={"t": int(s.now()), "texte": o["refus"]})
    if "save_off" in o: n.hub.jeux._reparer = lambda: None; n.hub.jeux._noter(save_off=True, redem_saute={"t": 1, "texte": "Redémarrage prévu de Minecraft sauté : essai <b>."}); n.hub.jeux._arret_empeche = lambda r: "Le serveur ne dit pas <b>combien</b>."
    print(json.dumps({"rcon": rcon, "etat": n.apps.maitrise._etats("minecraft"), "reglages": n.hub.jeux.reglages(), "version": n.state.get("apps")["minecraft"]["reglages"].get("VERSION"), "archives": len(mondes.lister(t + "/mondes/minecraft"))}), flush=True)
srv.shutdown()
`;

async function capture(p, nom) { if (!CAPTURES) return; fs.mkdirSync(CAPTURES, { recursive: true }); await p.screenshot({ path: path.join(CAPTURES, nom) }); }
const attendre = async (f, ms = 6000, pas = 60) => { const t = Date.now(); for (;;) { let r = null; try { r = await f(); } catch { r = null; } if (r) return { r, ms: Date.now() - t }; if (Date.now() - t > ms) return { r: null, ms: Date.now() - t }; await pause(pas); } };

// Ce qui déborde ou se chevauche : éléments hors de la page, textes coupés sans points de suspension, cibles trop petites
const DEFAUTS = (racine) => {
  const vu = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  const dans = [...document.querySelectorAll(`${racine} *`)].filter(vu);
  return {
    vus: dans.length,
    colles: dans.filter((e) => e.classList.contains('carte') && e.nextElementSibling?.classList.contains('carte') && e.nextElementSibling.getBoundingClientRect().top >= e.getBoundingClientRect().bottom - 1 && e.nextElementSibling.getBoundingClientRect().top - e.getBoundingClientRect().bottom < 8).map((e) => e.dataset.cle).slice(0, 6),
    large: document.documentElement.scrollWidth > innerWidth ? document.documentElement.scrollWidth : 0,
    hors: dans.filter((e) => !e.closest('svg') && (e.getBoundingClientRect().right > innerWidth + 1 || e.getBoundingClientRect().left < -1)).map((e) => e.className || e.tagName).slice(0, 6),
    coupes: dans.filter((e) => e.children.length === 0 && e.textContent.trim() && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0 && getComputedStyle(e).display !== 'inline' && getComputedStyle(e).textOverflow !== 'ellipsis' && !e.classList.contains('visuel-cache')).map((e) => `${e.parentElement.className}>${e.className || e.tagName}:${e.textContent.trim().slice(0, 24)}`).slice(0, 6),
    boutons: dans.filter((e) => e.tagName === 'BUTTON' && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.trim().slice(0, 24)).slice(0, 6),
    petits: innerWidth > 500 ? [] : dans.filter((e) => e.tagName === 'BUTTON' && !e.classList.contains('inter') && (e.offsetHeight < 43 || e.offsetWidth < 43)).map((e) => `${e.textContent.trim().slice(0, 20)} ${e.offsetWidth}x${e.offsetHeight}`).slice(0, 6),
  };
};
const propre = (d) => d.vus > 0 && !d.colles.length && !d.large && !d.hors.length && !d.coupes.length && !d.boutons.length && !d.petits.length;

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-jeux70-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const suite = () => new Promise((res, rej) => { lignes.once('line', (l) => res(JSON.parse(l))); setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000); });
  const info = await suite();
  const dire = async (o = {}) => { const r = suite(); service.stdin.write(JSON.stringify(o) + '\n'); return r; };
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  const req = async (methode, route, corps, h = ECRAN) => { const r = await fetch(B + route, { method: methode, headers: h, body: corps === undefined ? undefined : JSON.stringify(corps) }); return { s: r.status, j: await r.json() }; };
  await req('POST', '/api/auth/pin', { pin: PIN });
  const jeton = (await req('POST', '/api/auth/connexion', { pin: PIN }, { 'Content-Type': 'application/json' })).j.jeton;
  const J = { 'Content-Type': 'application/json', Authorization: `Bearer ${jeton}` };
  const nav = await chromium.launch();
  const errs = [];
  const ouvrir = async (o, nom) => {
    const ctx = await nav.newContext({ viewport: { width: 1280, height: 800 }, ...o });
    await ctx.addInitScript(() => { try { localStorage.setItem('ydz_assistant', 'fait'); } catch {} });
    const p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(`${nom} : ${x.message}`));
    p.on('console', (m) => { if (m.type() === 'warning' && /sans gestionnaire/.test(m.text())) errs.push(`${nom} : ${m.text()}`); });
    return { ctx, p };
  };
  const pret = (p) => p.waitForFunction(() => document.documentElement.classList.contains('pret'), null, { timeout: 20000 });
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const aller = async (p, o) => { await p.evaluate((x) => { location.hash = x; }, `#/jeux/${o}`); await p.waitForSelector(`.jn-onglets a.actif[href="#/jeux/${o}"]`); await pause(250); };
  const texte = (p, s = '.scene') => p.evaluate((x) => document.querySelector(x)?.innerText || '', s);
  const valider = async (p) => { await p.waitForSelector('.dialogue [data-action="valider"]'); await p.tap('.dialogue [data-action="valider"]'); };
  try {
    const T = await ouvrir(TEL, 'téléphone'), q = T.p;
    await T.ctx.addInitScript((j) => sessionStorage.setItem('ydz_jeton', j), jeton);
    await q.goto(`${B}/#/jeux`);
    await pret(q);
    await q.waitForSelector('.ju-adresse');
    let t = await texte(q);
    verifier('Q1', t.includes('192.168.1.20') && t.includes('forge.local') && t.includes('2 joueurs sur 10') && t.includes('Paper 1.21.1'), "adresse, nom .local, joueurs et version", t);
    verifier('Q2', await q.evaluate(() => !window.__xss && !document.querySelector('.scene img')), "message d'accueil hostile du serveur : affiché comme du texte");
    await q.evaluate(() => { document.execCommand = (c) => { window.__copie = document.activeElement.value; return c === 'copy'; }; });
    await q.tap('.ju-adresse [data-action="ju-copier"]');
    verifier('Q3', (await attendre(() => q.evaluate(() => window.__copie))).r === '192.168.1.20', 'copier : la bonne adresse');
    await q.fill('[data-champ="juMessage"]', 'À table <b> tous !');
    await q.tap('[data-action="ju-dire"]');
    let r = await attendre(async () => (await dire()).rcon.find((c) => c.startsWith('tellraw')));
    verifier('Q4', r.r === 'tellraw @a [{"text":"[Tour] ","color":"gold"},{"text":"À table <b> tous !"}]' && (await attendre(() => q.evaluate(() => document.querySelector('[data-champ="juMessage"]').value === ''))).r, 'message envoyé tel quel, champ vidé', r.r);
    await q.tap('[data-action="ju-jeu"][data-v="nuit"]');
    await q.tap('[data-action="ju-jeu"][data-v="pluie"]');
    r = await attendre(async () => { const l = (await dire()).rcon; return l.includes('time set night') && l.includes('weather rain'); });
    verifier('Q5', r.r, 'heure et météo du jeu');

    // ================================================================================ joueurs
    await aller(q, 'joueurs');
    t = await texte(q);
    verifier('Q6', /Tibo\s*\d+ h/.test(t.replace(/\n/g, ' ')) && t.includes('Pixel_31') && await q.evaluate(() => document.querySelector('.ju-temps li b').textContent) === 'Tibo', 'classement : le plus présent en tête', t);
    await q.fill('[data-champ="juJoueur"]', 'x y');
    await q.tap('[data-action="ju-liste-ajouter"]');
    await pause(300);
    const avant = (await dire()).rcon.length;
    await q.fill('[data-champ="juJoueur"]', 'Creeper_9');
    await q.tap('[data-action="ju-liste-ajouter"]');
    r = await attendre(() => q.evaluate(() => [...document.querySelectorAll('[data-cle="ju-liste"] .ju-noms b')].some((b) => b.textContent === 'Creeper_9')));
    verifier('Q7', r.r && !(await dire()).rcon.slice(0, avant).some((c) => c.startsWith('whitelist')), 'liste blanche : pseudo impossible refusé ici, bon pseudo ajouté');
    await q.tap('[data-action="ju-liste-activer"]');
    r = await attendre(() => q.evaluate(() => document.querySelector('[data-action="ju-liste-activer"]').getAttribute('aria-checked') === 'true'));
    await q.tap('[data-action="ju-liste-retirer"][data-j="Creeper_9"]'); await valider(q);
    const r2 = await attendre(() => q.evaluate(() => !document.querySelector('[data-action="ju-liste-retirer"][data-j="Creeper_9"]')));
    verifier('Q8', r.r && r2.r, 'liste allumée, joueur retiré après confirmation');
    await q.tap('[data-action="ju-expulser"][data-j="Pixel_31"]'); await valider(q);
    r = await attendre(async () => (await dire()).rcon.includes('kick Pixel_31'));
    verifier('Q9', r.r, 'expulser, après confirmation');
    await dire({ debits: true });

    // ================================================================================ mondes, réglages
    await aller(q, 'mondes');
    await q.tap('[data-action="ju-archiver"]');
    r = await attendre(async () => { const d = await dire(); return d.archives === 1 && d.rcon.slice(-3).join() === 'save-off,save-all flush,save-on'; });
    verifier('Q10', r.r && (await attendre(() => q.evaluate(() => document.querySelectorAll('.ju-archives li').length === 1), 9000)).r, 'archive à la demande, listée');
    await q.tap('[data-action="ju-basculer"][data-b="mondes"][data-k="actif"]');
    await q.waitForSelector('[data-action="ju-choix"][data-k="frequence"][data-v="semaine"]');
    await q.tap('[data-action="ju-choix"][data-k="frequence"][data-v="semaine"]');
    await q.waitForSelector('[data-action="ju-jour-monde"][data-j="dim"]');
    await q.tap('[data-action="ju-jour-monde"][data-j="dim"]');
    await q.tap('[data-action="ju-choix"][data-k="garder"][data-v="7"]');
    r = await attendre(async () => { const m = (await dire()).reglages.mondes; return m.actif && m.frequence === 'semaine' && m.jour === 'dim' && m.garder === 7; });
    verifier('Q11', r.r, 'programme des archives enregistré', (await dire()).reglages.mondes);
    await dire({ refus: 'Mise à jour refusée : <img src=x onerror=window.__xss=1> pas de place.' });
    await q.reload(); await pret(q);
    r = await attendre(() => q.evaluate(() => document.querySelector('[data-cle="ju-refus"]')?.innerText));
    verifier('Q12', r.r?.includes('<img src=x') && await q.evaluate(() => !window.__xss) && await q.evaluate(() => Boolean(document.querySelector('[data-action="ju-passer"]'))), 'mise à jour refusée : dite, avec le moyen de passer outre', r.r);
    await aller(q, 'reglages');
    verifier('Q13', await q.evaluate(() => [...document.querySelectorAll('.vue-jeux .inter')].every((i) => i.getAttribute('aria-checked') === 'false')), 'arrêt, réveil, redémarrage, alertes : tout est éteint au départ');
    await q.tap('[data-action="ju-basculer"][data-b="arret_vide"]');
    await q.waitForSelector('[data-action="ju-choix"][data-k="minutes"][data-v="60"]');
    await q.tap('[data-action="ju-choix"][data-k="minutes"][data-v="60"]');
    // LATEST : l'avertissement est là, le redémarrage est refusé, puis la version se fige d'un bouton
    t = await texte(q);
    await q.tap('[data-action="ju-basculer"][data-b="redemarrage"]');
    r = await attendre(() => q.evaluate(() => document.body.innerText.includes('Fige d\'abord la version')));
    const refuse = !(await dire()).reglages.redemarrage.actif;
    await q.tap('[data-action="ju-figer"][data-v="1.21.1"]'); await valider(q);
    const r3 = await attendre(async () => (await dire()).version === '1.21.1');
    const r4 = await attendre(() => q.evaluate(() => document.querySelector('[data-cle="ju-version"]')?.innerText.includes('Figée sur 1.21.1')), 20000);
    verifier('Q20', t.includes('convertir le monde, sans retour possible') && r.r && refuse && r3.r && r4.r, 'version LATEST : avertie, redémarrage programmé refusé, figée après confirmation', { r: r.r, refuse, r3: r3.r, r4: r4.r });
    await attendre(async () => (await dire({ debits: true })).etat.includes('running'));
    await q.tap('[data-action="ju-basculer"][data-b="reveil"][data-k="actif"]');
    await q.waitForSelector('[data-action="ju-basculer"][data-k="internet"]');
    t = await texte(q);
    await q.tap('[data-action="ju-basculer"][data-k="internet"]');
    await q.waitForSelector('.dialogue [data-action="valider"]');
    const avantOui = (await dire()).reglages.reveil.internet;
    await valider(q);
    r = await attendre(async () => (await dire()).reglages.reveil.internet === true);
    const r5 = await attendre(() => q.evaluate(() => document.querySelector('[data-cle="ju-reveil"]').innerText.includes("N'importe qui sur Internet peut réveiller")));
    verifier('Q21', t.includes('déclaré, pas prouvé') && t.includes('Réveils des dernières 24 heures : 0 sur 6') && avantOui === false && r.r && r5.r && t.includes('Un tunnel installé sur la tour (cloudflared, WireGuard…) compte comme Internet') && t.includes('6 par jour au plus'), 'réveil : pseudo « déclaré, pas prouvé », compte affiché ; Internet : une case à part, confirmée, avec son avertissement', { t, avantOui });
    await q.tap('[data-action="ju-basculer"][data-b="reveil"][data-k="actif"]');
    await attendre(async () => (await dire()).reglages.reveil.actif === false);
    await q.tap('[data-action="ju-basculer"][data-b="redemarrage"]');
    await q.waitForSelector('[data-action="ju-jour"][data-j="lun"]');
    await q.tap('[data-action="ju-jour"][data-j="lun"]');
    await q.fill('[data-champ="juHeure_redemarrage"]', '06:15');
    await q.waitForSelector('[data-action="ju-heure"]');
    await q.tap('[data-action="ju-heure"]');
    r = await attendre(async () => { const g = (await dire()).reglages; return g.arret_vide.actif && g.arret_vide.minutes === 60 && g.redemarrage.heure === '06:15' && g.redemarrage.jours.length === 6 && !g.reveil.actif; });
    verifier('Q14', r.r, 'arrêt après 1 h, redémarrage à 06:15 sauf le lundi', (await dire()).reglages);
    await dire({ debits: true });

    await dire({ save_off: true });
    await q.reload(); await pret(q);
    await aller(q, 'reglages');
    t = await texte(q);
    await aller(q, 'mondes');
    const tm = await texte(q);
    await aller(q, 'serveur');
    const ts = await texte(q);
    verifier('Q23', [t, ts].every((x) => x.includes("L'arrêt automatique n'agit pas depuis") && x.includes('ne dit pas <b>combien</b>.')), "arrêt automatique empêché : dit sur les onglets Serveur et Réglages", ts);
    verifier('Q22', t.includes('sauté : essai <b>.') && tm.includes("Le serveur n'enregistre plus le monde tout seul"), 'redémarrage sauté et enregistrement coupé : dits sur la page', t);

    // ================================================================================ journal
    await aller(q, 'journal');
    verifier('Q15', !(await texte(q)).includes('joined the game'), 'journal : rien avant de le demander');
    await q.tap('[data-action="ju-lire"]');
    await q.waitForSelector('#ju-journal');
    t = await texte(q, '#ju-journal');
    await q.tap('[data-action="ju-filtre"][data-v="erreurs"]'); await pause(200);
    const te = await texte(q, '#ju-journal');
    await q.tap('[data-action="ju-filtre"][data-v="joueurs"]'); await pause(200);
    const tj = await texte(q, '#ju-journal');
    verifier('Q16', t.includes('<img src=x') && t.split('\n').length === 4 && te.split('\n').length === 1 && te.includes("Can't keep up") && tj.split('\n').length === 2 && await q.evaluate(() => !window.__xss && !document.querySelector('#ju-journal img')), 'lignes hostiles en texte ; filtres « erreurs » et « joueurs »', { t, te, tj });
    await T.ctx.close();

    // ================================================================================ écran de la tour
    const E = await ouvrir({ viewport: { width: 1024, height: 600 } }, 'écran'), p = E.p;
    await p.goto(`${B}/?billet=${(await req('POST', '/api/ecran/billet', {})).j.billet}&affichage=1`);
    await pret(p);
    await req('POST', '/api/ecran-vivant', { action: 'tele', commande: 'page', page: 'jeux' }, J);
    r = await attendre(() => p.evaluate(() => { const x = document.querySelector('.ju-ecran')?.innerText || ''; return x.includes('derniers jours') && x; }));
    verifier('Q17', r.r?.includes('192.168.1.20') && r.r.includes('Tibo') && r.r.includes('7 derniers jours') && !r.r.includes('SecretRcon'), "écran de la tour : l'adresse en grand et le classement, demandés depuis le téléphone", r.r);
    await req('POST', '/api/invites', { duree: '2h' });
    r = await attendre(() => p.evaluate(() => !document.querySelector('.ju-ecran') && Boolean(document.querySelector('.ev-invites'))));
    verifier('Q18', r.r && !(await p.evaluate(() => /Tibo|192\.168/.test(document.body.innerText))), 'mode Invités : plus ni pseudo ni adresse');
    await req('POST', '/api/invites', { quitter: true }, J);
    await E.ctx.close();
    // l'écran tactile, sans session : le code est demandé pour changer le jeu
    const K = await ouvrir({}, 'tactile'), k = K.p;
    await k.goto(`${B}/?billet=${(await req('POST', '/api/ecran/billet', {})).j.billet}`);
    await pret(k);
    await aller(k, 'serveur');
    const n0 = (await dire({ debits: true })).rcon.length;
    await k.waitForSelector('[data-action="ju-jeu"][data-v="orage"]');
    await k.click('[data-action="ju-jeu"][data-v="orage"]');
    r = await attendre(() => k.evaluate(() => Boolean(document.querySelector('.dialogue'))));
    verifier('Q19', r.r && (await dire()).rcon.length === n0, "écran de la tour : changer la météo du jeu demande le code, rien n'est fait avant");
    await K.ctx.close();

    // ================================================================================ mise en page, en démonstration
    const voir = async (page, url, id, nom, racine, fichier) => {
      await page.goto('about:blank');
      await page.goto(`${B}/${url}`);
      await pret(page); await pause(900);
      const d = await page.evaluate(new Function('r', `return (${DEFAUTS.toString()})(r)`), racine);
      await capture(page, fichier);
      verifier(id, propre(d), nom, d);
    };
    const nue = async (page, f) => { if (!CAPTURES) return; const h = await page.evaluate(() => document.querySelector('.scene').scrollHeight); const v = page.viewportSize(); await page.setViewportSize({ width: v.width, height: Math.min(3200, h + 90) }); await pause(250); await capture(page, f); await page.setViewportSize(v); };
    const D = await ouvrir(TEL, 'démo téléphone'), O = await ouvrir({ viewport: { width: 1366, height: 768 } }, 'démo PC');
    for (const o of ['serveur', 'joueurs', 'mondes', 'reglages', 'journal']) {
      const u = `?demo=1${o === 'mondes' ? '&jeu=refus' : ''}#/jeux/${o}`;
      await voir(D.p, u, `D-${o}`, `téléphone 390 px : ${o}`, '.scene', `telephone-${o}.png`);
      await nue(D.p, `telephone-${o}-entier.png`);
      await voir(O.p, u, `O-${o}`, `PC 1366 : ${o}`, '.jn-onglets, .scene > .jn-une, .scene > .jn-deux', `pc-${o}.png`);
    }
    await voir(D.p, '?demo=1&jeu=veille#/jeux/reglages', 'D-veille', 'téléphone : arrêt et réveil allumés', '.scene', 'telephone-arret-auto.png');
    await nue(D.p, 'telephone-arret-auto-entier.png');
    await voir(D.p, '?demo=1&jeu=veille#/jeux', 'D-dort', 'téléphone : serveur en veille', '.scene', 'telephone-veille.png');
    await voir(D.p, '?demo=1#/apps', 'D-apps', 'téléphone : lien depuis la page Apps', '.ju-lien', 'telephone-apps.png');
    await voir(D.p, '?demo=1#/rapport/semaine', 'D-rap', 'téléphone : rapport de la semaine', '[data-cle="rm-jeux"]', 'telephone-rapport.png');
    await voir(D.p, '?demo=1&jeu=latest#/jeux/reglages', 'D-latest', 'téléphone : version non figée', '.scene', 'telephone-latest.png');
    await nue(D.p, 'telephone-latest-entier.png');
    for (const o of ['serveur', 'reglages']) { await voir(D.p, `?demo=1&jeu=empeche#/jeux/${o}`, `D-emp-${o[0]}`, `téléphone : arrêt automatique empêché (${o})`, '.scene', `telephone-empeche-${o}.png`); await nue(D.p, `telephone-empeche-${o}-entier.png`); }
    // adresses longues et quatre serveurs : tout se lit en entier, aucun bouton hors de l'écran
    const ENTIERES = () => [...document.querySelectorAll('.ju-taper, .ju-e-plus dd, .ju-e-autres span')].filter((c) => c.getBoundingClientRect().width > 0).map((c) => {
      const g = document.createRange(); g.selectNodeContents(c);
      const r = g.getBoundingClientRect(), b = (c.classList.contains('ju-taper') ? c.parentElement : c).getBoundingClientRect(), l = new Set([...g.getClientRects()].map((x) => Math.round(x.top))).size;
      return { t: c.textContent, ok: r.left >= b.left - 1 && r.right <= b.right + 1 && r.right <= innerWidth && r.bottom <= innerHeight * (document.querySelector('.ju-ecran') ? 1 : 99), l, px: parseFloat(getComputedStyle(c).fontSize) };
    });
    for (const [page, id, url, racine, court] of [[D.p, 'D-long', '?demo=1&jeu=long#/jeux', '.scene', 21], [O.p, 'O-long', '?demo=1&jeu=long#/jeux', '.jn-onglets, .scene > .jn-deux', 21], [D.p, 'D-longj', '?demo=1&jeu=long#/jeux/journal', '.scene', 21]]) {
      await voir(page, url, id, `adresses longues, quatre serveurs : ${id}`, racine, `long-${id}.png`);
      const a = await page.evaluate(ENTIERES);
      if (id !== 'D-longj') verifier(`${id}2`, a.length >= 12 && a.every((x) => x.ok && (x.t.length > court || x.l === 1)), 'adresses en entier ; une adresse IP avec son port tient sur une ligne', a);
    }
    for (const [w, h] of [[1024, 600], [1280, 800], [1920, 1080]]) {
      const Z = await ouvrir({ viewport: { width: w, height: h } }, `écran long ${w}`);
      await voir(Z.p, '?demo=1&affichage=1&tele=jeux&jeu=long', `Z${w}-long`, `écran ${w} × ${h} : adresses longues`, '.ju-ecran', `ecran-${w}-long.png`);
      const a = await Z.p.evaluate(ENTIERES), c = await Z.p.evaluate(() => [...document.querySelectorAll('.ju-e-corps > .carte')].map((x) => x.scrollHeight - x.clientHeight));
      verifier(`Z${w}-long2`, a.length >= 4 && a[0].l === 1 && a[0].px >= 26 && a.every((x) => x.ok) && c.every((x) => x <= 1), "l'adresse à taper se lit en entier, sur une ligne", { a, c });
      await Z.ctx.close();
    }
    const R = await ouvrir({ viewport: { width: 1024, height: 600 } }, 'démo tactile');
    for (const o of ['serveur', 'joueurs', 'mondes', 'reglages']) await voir(R.p, `?demo=1#/jeux/${o}`, `R-${o}`, `écran tactile 1024 × 600 : ${o}`, '.scene', `tactile-${o}.png`);
    for (const [w, h] of [[1024, 600], [1280, 800], [1920, 1080]]) {
      const Z = await ouvrir({ viewport: { width: w, height: h } }, `démo écran ${w}`);
      for (const [u, f] of [['tele=jeux', 'jeux'], ['tele=jeux&jeu=veille', 'jeux-veille']]) {
        await voir(Z.p, `?demo=1&affichage=1&${u}`, `Z${w}-${f}`, `écran ${w} × ${h} : ${f}`, '.ju-ecran', `ecran-${w}-${f}.png`);
        const bas = await Z.p.evaluate(() => { const c = [...document.querySelectorAll('.ju-e-corps > .carte')]; return { bas: c.map((x) => x.getBoundingClientRect().bottom), h: innerHeight, coupe: c.map((x) => x.scrollHeight - x.clientHeight) }; });
        verifier(`Z${w}-${f}2`, bas.bas.every((b) => b <= bas.h) && bas.coupe.every((x) => x <= 1), 'tout tient dans la hauteur, rien de coupé', bas);
      }
      await Z.ctx.close();
    }
    verifier('ERR', !errs.length, 'aucune erreur de page, aucune action sans gestionnaire', errs);
  } catch (ex) { verifier('EXC', false, 'essai interrompu', String(ex.stack || ex)); } finally {
    await nav.close();
    service.stdin.end(); service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length} échec(s)${echecs.length ? ' : ' + echecs.join(', ') : ''}`);
  process.exit(echecs.length ? 1 : 0);
})();

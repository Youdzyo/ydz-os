// Régression 1.0.67 — « Apps maîtrisées », de bout en bout dans un vrai navigateur (téléphone 390 px, PC, écran de la tour) :
// fiche d'une app (limites, horaire, permissions, journal sous code), santé des apps, données par app, mise à jour groupée,
// « Suspendre » depuis le panneau Processeur, textes hostiles échappés, démonstration.
//
//   node securite/regression/1.0.67-apps.cjs [dossier des captures]
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre, avec le faux Docker de 1.0.67-apps.py ; jamais ydzd --sim.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.argv[2] || '';
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${!ok && detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const PIN = '482915';
const DECALAGE = Date.parse('2026-12-23T18:42:00+01:00') - Date.now();     // la scène se passe toujours un mercredi à 18:42

const SERVICE = String.raw`
import json, os, re, socket, subprocess, sys, threading, time
os.environ["TZ"] = "Europe/Paris"; time.tzset()
sys.path.insert(0, os.path.join(sys.argv[1], "lib"))
sys.dont_write_bytecode = True
class F:
    returncode, stdout, stderr, pid = 0, b"", b"", 0
    def wait(self, *a, **k): return 0
    def communicate(self, *a, **k): return b"", b""
    def poll(self): return 0
subprocess.run = subprocess.Popen = lambda *a, **k: F()
from ydz import auth, config, majydz, paquet, photos, sauvegarde, visiteur
from ydz import maitrise
from ydz import permissions as PM
from ydz.daemon import serve
from ydz.node import Node
from ydz.sim import SimSystem
from ydz.sysapi import Res
maitrise.EPREUVE_CALME_S = 0.3                 # l'épreuve d'une limite, en accéléré
essai = open(sys.argv[4], encoding="utf-8").read()
exec(essai[essai.index("class Docker:"):essai.index("def nouveau(")])
t = sys.argv[2]
paquet.SAUVEGARDES, majydz.DOSSIER = t + "/sv", t + "/maj"
os.makedirs(majydz.DOSSIER, exist_ok=True)
sauvegarde.DOSSIER_TMP = t + "/sauvegarde-tmp"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
photos.DOSSIER = t + "/srv/cadre-photo"
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
DEC = float(sys.argv[3])
class T(SimSystem):                             # l'heure de la scène ; « t » sert au faux Docker
    t = property(lambda self: time.time() + DEC, lambda self, v: None)
    now = lambda self: time.time() + DEC
s = T("forge", sys.argv[1])
s.sleep = lambda x: time.sleep(min(x, 0.05))
CONF = "noeuds=forge\nrole=forge\n"
s.files["/etc/ydz/ydz.conf"] = CONF
s.files["/sys/fs/cgroup/cgroup.controllers"] = "cpu io memory pids\n"
d = Docker(s)
s._cmd_docker = d
now, J = int(s.now()), 86400
APPS = {"minecraft": {"MEMOIRE": "2G"}, "jellyfin": {}, "freshrss": {}, "homeassistant": {}, "vaultwarden": {}}
st = {"apps": {}}
s.containers.clear()
for a, regl in APPS.items():
    st["apps"][a] = {"reglages": regl, "donnees": "/var/lib/ydz/donnees/" + a, "installe_le": now - 40 * J}
    x = open("%s/apps/%s/compose.yml" % (sys.argv[1], a)).read()
    s.files["/var/lib/ydz/apps/%s/compose.yml" % a], s.files["/var/lib/ydz/apps/%s/.env" % a] = x, ""
    for k in PM.services(x):
        d.cree(a, k)["debut"] -= 3 * J + 7 * 3600 + len(a) * 5000
d.reseau["homeassistant"] = "host"
PART = {"minecraft": (1.62, 2740, 38, 412), "jellyfin": (0.71, 612, 21, 890), "freshrss": (0.04, 96, 61, 7), "homeassistant": (0.12, 418, 0, 0), "vaultwarden": (0.01, 52, 2, 3)}
T0 = time.time() - 60
for a, (cpu, mem, rx, tx) in PART.items():
    c = d.app(a)[0]
    c["mem"] = mem * 2 ** 20
def vivant():
    e = time.time() - T0
    for a, (cpu, mem, rx, tx) in PART.items():
        for c in d.app(a):
            c["us"] = int(cpu * 1e6 * e)
vivant()
jour = lambda k: time.strftime("%Y-%m-%d", time.localtime(now - k * J))
s.files["/var/lib/ydz/apps-mesures.json"] = json.dumps({"v": 1, "t": now, "jours": {jour(k): {a: [int(p[2] * 1e6 * (1 + (k * 7 % 5) / 3)), int(p[3] * 1e6 * (1 + (k * 3 % 7) / 4))] for a, p in PART.items() if p[2]} for k in range(30)},
    "redemarrages": {jour(2): {"freshrss": 2}}, "conteneurs": {}})
REP = {8096: (200, 64), json.load(open(sys.argv[1] + "/apps/freshrss/app.json"))["web"]["port"]: (200, 131), 8123: (200, 38)}
s.chrono_http = lambda port, https=False, chemin="/", delai=3: REP.get(port, (200, 22))
d.logs = "".join("%s-1  | %s.0Z %s\n" % ("freshrss", time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - (60 - i) * 97)), m) for i, m in enumerate((
    ["[freshrss] Actualisation des flux", "GET /i/?a=normal HTTP/1.1 200", "Flux lu : 12 nouveaux articles", "GET /api/greader.php HTTP/1.1 200", "[cron] prochaine actualisation dans 20 minutes"] * 11)
    + ["Connexion refusée : password=Soleil-de-mai-42", "Avertissement : un flux ne répond pas (exemple.org), nouvel essai plus tard", "GET /i/ HTTP/1.1 200 depuis 82.64.12.99", "Actualisation terminée en 4,2 s"]))
ids = lambda a: d.app(a)[0]["id"]
P0 = {"812": ("java", 162, "app", "minecraft"), "901": ("jellyfin", 71, "app", "jellyfin"), "1290": ("chromium", 38, "ydz-kiosk.service", None), "640": ("python3", 9, "ydzd.service", None), "455": ("dockerd", 5, "docker.service", None), "77": ("kworker/u8:2", 2, "", None)}
for pid, (nom, part, g, a) in P0.items():
    s.files["/proc/%s/stat" % pid] = lambda pid=pid, nom=nom, part=part, a=a: "%s (%s) S 1 1 1 0 -1 4 1 0 0 0 %d 0 0 0 20 0 1 0 100 1 1\n" % (pid, nom, 5000 + (0 if a and d.app(a)[0]["etat"] != "running" else part) * (time.time() - T0))
    s.files["/proc/%s/cgroup" % pid] = "0::/system.slice/docker-%s.scope\n" % ids(a) if a else "0::/system.slice/%s\n" % g
s.files["/proc/stat"] = lambda: "cpu  %d 0 0 %d 0 0 0 0 0 0\n" % (9000 + 290 * (time.time() - T0), 90000 + 110 * (time.time() - T0))
s.files["/var/lib/ydz/etat.json"] = json.dumps(st)
n = Node(s, config.Config(*config.parse_conf(CONF)), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
n.state.set("apps_maj", {a: {"maj_disponible": True, "verifie_le": now - 5 * 3600, "empreinte": "sha256:" + "0" * 64} for a in ("jellyfin", "freshrss", "vaultwarden", "homeassistant")})
n.state.set("maj_apps_vues", {"forge:" + a: "sha256:" + "0" * 64 for a in APPS})
n.apps.maj.planifier = lambda: False
n.local.open = False
n.hub.fan.hottest = 50.0
n.apps.maitrise.regler_horaire("minecraft", {"actif": True, "arret": "23:00", "demarrage": "07:30", "jours": ["lun", "mar", "mer", "jeu", "dim"]})
n.apps.maitrise._poser("jellyfin", cpu=2.0, memoire=2048)
n.collector.refresh_docker(); n.tick()
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
def boucle():
    while True:
        try:
            vivant()
            n.collector.refresh_docker()
            n.tick()
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(0.7)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
MAL = '<img src=x onerror="window.PIEGE=1">'
for ligne in sys.stdin:
    c = ligne.strip()
    if c == "verbes":
        print(json.dumps({"v": d.verbes()}), flush=True); d.cmds.clear(); continue
    if c == "casse":
        d.casse["vaultwarden"] = "oom"
    if c in ("sans_effet", "avec_effet"):
        s.files["/sys/fs/cgroup/cgroup.controllers"] = "cpu io pids\n" if c == "sans_effet" else "cpu io memory pids\n"
    if c == "ajout":
        p = sys.argv[1] + "/apps/vaultwarden/compose.yml"
        d.casse.clear()
        x = open(p).read().replace("    restart: unless-stopped\n", "    restart: unless-stopped\n    privileged: true\n    volumes_from:\n      - \"" + MAL.replace('"', "'") + "\"\n", 1)
        open(p, "w").write(x)
    if c == "hostile":
        n.apps.catalog["freshrss"]["nom"] = "FreshRSS" + MAL
        n.apps.catalog["freshrss"]["permissions"] = [{"cle": "x" + MAL, "genre": "constructor", "niveau": MAL, "titre": "Accès " + MAL, "detail": MAL}]
        d.logs = "x  | 2026-12-23T10:00:00Z " + MAL + "\n"
        n.apps.maitrise._lectures.clear()
    print(json.dumps({"ok": c}), flush=True)
srv.shutdown()
`;

const DEBORDE = (l) => ({ large: document.documentElement.scrollWidth, deborde: [...document.querySelectorAll('main *, .dialogue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > l + 1 && !e.closest('.puces, .journal'); })
  .map((e) => (typeof e.className === 'string' ? e.className.slice(0, 40) : e.tagName)).slice(0, 6) });

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-apps67-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp, String(DECALAGE / 1000), path.join(__dirname, '1.0.67-apps.py')], { stdio: ['pipe', 'pipe', 'inherit'] });
  const attente = [];
  readline.createInterface({ input: service.stdout }).on('line', (l) => { if (!l.startsWith('{')) return; const f = attente.shift(); if (f) f(JSON.parse(l)); });
  const ligne = () => new Promise((res, rej) => { attente.push(res); setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000); });
  const info = await ligne();
  const commande = async (c) => { service.stdin.write(c + '\n'); return ligne(); };
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  await fetch(B + '/api/auth/pin', { method: 'POST', headers: ECRAN, body: JSON.stringify({ pin: PIN }) });
  const jeton = (await (await fetch(B + '/api/auth/connexion', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pin: PIN }) })).json()).jeton;
  const nav = await chromium.launch({ args: ['--lang=fr-FR'], env: { ...process.env, LANGUAGE: 'fr_FR', LANG: 'fr_FR.UTF-8' } });
  const errs = [];
  // `haut` : page agrandie le temps de la capture (le contenu défile dans la page, pas dans la fenêtre), sans messages passagers
  const capture = async (p, nom, haut = 0) => {
    if (!CAPTURES) return;
    fs.mkdirSync(CAPTURES, { recursive: true });
    const v = p.viewportSize(), st = await p.addStyleTag({ content: '.messages, .message, .toast { visibility: hidden !important; }' });
    if (haut) { await p.setViewportSize({ width: v.width, height: haut }); await pause(500); }
    await p.screenshot({ path: path.join(CAPTURES, nom) });
    await st.evaluate((x) => x.remove());
    if (haut) await p.setViewportSize(v);
  };
  const ouvrir = async (o, sessionOuverte = true, entetes) => {
    const c = await nav.newContext({ ...o, timezoneId: 'Europe/Paris', locale: 'fr-FR', ...(entetes ? { extraHTTPHeaders: entetes } : {}) });
    await c.addInitScript(([j, dec]) => {
      try { localStorage.setItem('ydz_assistant', 'fait'); if (j) sessionStorage.setItem('ydz_jeton', j); } catch { /* rien */ }
      const V = Date; const D = class extends V { constructor(...a) { if (a.length) super(...a); else super(V.now() + dec); } static now() { return V.now() + dec; } }; window.Date = D;
    }, [sessionOuverte ? jeton : '', DECALAGE]);
    const p = await c.newPage();
    p.on('pageerror', (x) => errs.push(x.message));
    return [c, p];
  };
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const PC = { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 };
  const texte = (p, sel) => p.evaluate((x) => document.querySelector(x)?.innerText.replace(/\s+/g, ' ') || '', sel);
  const finTaches = async (p) => { for (let k = 0; k < 60; k++) { const r = await (await fetch(B + '/api/taches', { headers: ECRAN })).json(); if (!r.taches.some((t) => t.etat === 'en_cours')) break; await pause(150); } await pause(1300); };
  try {
    // ============================================================== 1. fiche d'une app (téléphone)
    let [ctx, p] = await ouvrir(TEL);
    await p.goto(`${B}/#/apps/jellyfin`);
    await p.waitForSelector('[data-cle="am-sections"]', { timeout: 15000 });
    await pause(1200);
    let r = { s: await texte(p, '[data-cle="am-sections"]'), perms: await texte(p, '[data-cle="am-perms"]') };
    let o = await p.evaluate(DEBORDE, 390);
    verifier('F1', /Limites 2 cœurs · 2 Go/.test(r.s) && /Toujours ouverte/.test(r.s) && /Rien de sensible/.test(r.perms) && o.large <= 390 && !o.deborde.length, 'fiche à 390 px : sections repliées avec leur résumé, rien ne déborde', JSON.stringify({ r, o }));
    await p.click('[data-action="am-pli"][data-quoi="lim"]');
    await p.waitForSelector('[data-action="am-lim"]');
    r = await texte(p, '[data-cle="am-lim-corps"]');
    verifier('F2', /En ce moment : 0,[4-9] cœur et 612/.test(r) && /Sans limite 0,5 cœur 1 cœur 2 cœurs 3 cœurs/.test(r) && /retire la limite/.test(r) && /pas une barrière de sécurité/.test(r) && !/256 Mo 512/.test(r), 'limites : usage réel, liste fermée, mémoire sous le besoin de l\'app jamais proposée', r);
    await p.click('[data-action="am-lim"][data-k="cpu"][data-v="1"]');
    await commande('verbes');
    await p.click('[data-action="am-lim-ok"]');
    await finTaches(p);
    let v = await commande('verbes');
    r = await texte(p, '[data-cle="am-sections"]');
    verifier('F3', v.v.join('|') === 'up -d --remove-orphans' && /Limites 1 cœur · 2 Go/.test(r), 'limite appliquée depuis la fiche (session PIN)', JSON.stringify({ v, r }));
    // horaire
    await p.click('[data-action="am-pli"][data-quoi="hor"]');
    await p.waitForSelector('[data-champ="hor_arret"]');
    await p.fill('[data-champ="hor_arret"]', '23:00');
    await p.fill('[data-champ="hor_demarrage"]', '07:00');
    await p.click('[data-action="am-hor-jour"][data-j="sam"]');
    o = await p.evaluate(DEBORDE, 390);
    await p.click('[data-action="am-hor-ok"]');
    await pause(1500);
    r = await texte(p, '[data-cle="am-sections"]');
    verifier('F4', /Fermée de 23:00 à 07:00, lun, mar, mer, jeu, ven, dim/.test(r) && !o.deborde.length, 'horaire enregistré, dit en clair', JSON.stringify({ r, o }));
    await p.goto(`${B}/#/apps/minecraft`);
    await p.waitForSelector('[data-action="am-pli"][data-quoi="hor"]');
    await pause(900);
    await p.click('[data-action="am-pli"][data-quoi="lim"]');
    await p.waitForSelector('[data-action="am-lim"]');
    if (CAPTURES) {
      await p.click('[data-action="am-lim"][data-k="cpu"][data-v="2"]');
      await capture(p, '01-fiche-limites-telephone.png', 2500);
      await p.click('[data-action="am-pli"][data-quoi="hor"]');
      await p.waitForSelector('[data-cle="am-hor-corps"]');
      await pause(300);
      await capture(p, '02-fiche-horaire-telephone.png', 2500);
    }
    // avant l'installation : permissions ouvertes, au-dessus du bouton
    await p.goto(`${B}/#/apps/portainer`);
    await p.waitForSelector('[data-cle="am-perms"]');
    await pause(500);
    r = await p.evaluate(() => { const a = document.querySelector('[data-cle="am-perms"]'), b = document.querySelector('[data-action="installer"]'); return { t: a.innerText.replace(/\s+/g, ' '), avant: a.getBoundingClientRect().top < b.getBoundingClientRect().top, crit: a.classList.contains('crit') }; });
    o = await p.evaluate(DEBORDE, 390);
    verifier('P1', /Elle peut agir sur toute la tour/.test(r.t) && /Accès à la prise Docker : contrôle total de la tour/.test(r.t) && /Port 9443/.test(r.t) && r.avant && r.crit && !o.deborde.length, 'avant l\'installation : ce qu\'elle demande, en clair, au-dessus du bouton Installer', JSON.stringify({ r, o }));
    await capture(p, '03-permissions-avant-installation-telephone.png', 2000);
    // ============================================================== 2. santé des apps
    await p.goto(`${B}/#/apps/sante`);
    await p.waitForSelector('[data-cle="am-grille"] .am-app', { timeout: 15000 });
    await pause(800);
    r = await p.evaluate(() => [...document.querySelectorAll('.am-app')].map((x) => x.innerText.replace(/\s+/g, ' ')));
    o = await p.evaluate(DEBORDE, 390);
    const ha = r.find((x) => /Home Assistant/.test(x)) || '', mc = r.find((x) => /^Minecraft/.test(x)) || '', fr = r.find((x) => /FreshRSS/.test(x)) || '';
    verifier('S1', r.length === 5 && /^Minecraft/.test(r[0]) && /1,[3-9] cœur/.test(mc) && /pas de page web/.test(mc) && /23:00 → 07:30/.test(mc) && /non mesurable/.test(ha) && /131 ms/.test(fr) && /Redémarrages 2/.test(fr) && !o.deborde.length,
      'santé des apps à 390 px : processeur, mémoire, réponse, redémarrages, données, horaire', JSON.stringify({ r, o }));
    await capture(p, '04-sante-des-apps-telephone.png', 2300);
    // ============================================================== 3. mise à jour groupée
    await p.goto(`${B}/#/apps`);
    await p.waitForSelector('[data-action="maj-choisir"]', { timeout: 15000 });
    o = await p.evaluate(DEBORDE, 390);
    await p.click('[data-action="maj-choisir"]');
    await p.waitForSelector('.am-choix');
    await p.click('[data-action="am-cocher"][data-k="homeassistant|forge"]');
    await pause(300);
    r = await texte(p, '.am-dlg-maj');
    const o2 = await p.evaluate(DEBORDE, 390);
    await capture(p, '05-mise-a-jour-groupee-telephone.png');
    await commande('verbes');
    await p.click('[data-action="am-maj-ok"]');
    await finTaches(p);
    v = await commande('verbes');
    verifier('G1', /Mettre à jour la sélection \(3\)/.test(r) && v.v.filter((x) => x === 'pull').length === 3 && !o.deborde.length && !o2.deborde.length, 'cocher, décocher, mettre à jour la sélection : 3 apps sur 4, une par une', JSON.stringify({ r, v, o, o2 }));
    // ============================================================== 4. données par app
    await p.goto(`${B}/#/reglages/donnees`);
    await p.waitForSelector('[data-cle="dn-apps"] .am-donnees li', { timeout: 15000 });
    await p.click('[data-action="dn-apps-periode"][data-v="j7"]');
    await pause(400);
    r = await texte(p, '[data-cle="dn-apps"]');
    o = await p.evaluate(DEBORDE, 390);
    verifier('D1', /Données par app/i.test(r) && r.indexOf('Jellyfin') < r.indexOf('Minecraft') && /réseau de la maison compris/.test(r) && /compté des deux côtés/.test(r) && /attribués à aucune app/.test(r) && /branchée sur le réseau de la tour : Home Assistant/.test(r) && !o.deborde.length, 'données par app : classées, limites dites en clair', JSON.stringify({ r, o }));
    if (CAPTURES) { await p.evaluate(() => { const b = document.querySelector('[data-cle="dn-apps"]'); b.scrollIntoView({ block: 'start' }); }); await pause(200); await (await p.$('[data-cle="dn-apps"]')).screenshot({ path: path.join(CAPTURES, '06-donnees-par-app-telephone.png') }); }
    // ============================================================== 5. panneau Processeur : suspendre, reprendre
    await p.goto(`${B}/#/accueil`);
    await p.waitForSelector('[data-cle="n-forge"] [data-action="processeur"]', { timeout: 15000 });
    await p.click('[data-cle="n-forge"] [data-action="processeur"]');
    await p.waitForSelector('[data-action="am-suspendre"][data-id="minecraft"]', { timeout: 15000 });
    await pause(500);
    o = await p.evaluate(DEBORDE, 390);
    await capture(p, '07-processeur-suspendre-telephone.png');
    await commande('verbes');
    await p.click('[data-action="am-suspendre"][data-id="minecraft"]');
    await p.waitForSelector('[data-action="am-reprendre"][data-id="minecraft"]', { timeout: 15000 });
    v = await commande('verbes');
    r = await texte(p, '[data-cle="am-suspendues"]');
    await capture(p, '08-processeur-suspendue-telephone.png');
    const st = await (await fetch(B + '/api/etat', { headers: ECRAN })).json();
    await p.click('[data-action="am-reprendre"][data-id="minecraft"]');
    await p.waitForSelector('[data-action="am-reprendre"]', { state: 'detached', timeout: 15000 });
    const v2 = await commande('verbes');
    verifier('X1', v.v.join() === 'pause' && v2.v.join() === 'unpause' && /Minecraft est suspendue/.test(r) && st.noeuds[0].apps.find((a) => a.id === 'minecraft').etat === 'suspendue' && !o.deborde.length, 'panneau Processeur : suspendre l\'app gourmande, puis la reprendre', JSON.stringify({ v, v2, r, o }));
    await ctx.close();
    // ============================================================== 6. PC : fiche, santé, journal
    [ctx, p] = await ouvrir(PC);
    await p.goto(`${B}/#/apps/sante`);
    await p.waitForSelector('[data-cle="am-grille"] .am-app', { timeout: 15000 });
    await pause(900);
    o = await p.evaluate(DEBORDE, 1440);
    r = await p.evaluate(() => new Set([...document.querySelectorAll('.am-app')].map((x) => Math.round(x.getBoundingClientRect().left))).size);
    verifier('S2', r >= 2 && !o.deborde.length, 'santé des apps sur PC : en colonnes', JSON.stringify({ r, o }));
    await capture(p, '09-sante-des-apps-pc.png');
    await p.goto(`${B}/#/apps/freshrss`);
    await p.waitForSelector('[data-action="journal"]');
    await pause(500);
    await p.click('[data-action="journal"]');
    await p.waitForSelector('#journal-app', { timeout: 10000 });
    await pause(400);
    r = await texte(p, '.am-dlg-journal');
    verifier('J1', /password=••••/.test(r) && !/Soleil-de-mai/.test(r) && !/82\.64/.test(r) && /Copier pour l'assistant/.test(r) && /Relis avant de partager : le masquage n.est pas complet/.test(r), 'journal sur PC : masqué, bouton « Copier pour l\'assistant »', r.slice(-600));
    await capture(p, '10-journal-pc.png');
    await p.evaluate(() => { window.COPIE = ''; document.addEventListener('copy', () => { window.COPIE = document.activeElement?.value || ''; }, true); try { Object.defineProperty(navigator, 'clipboard', { value: undefined }); } catch { /* rien */ } });
    await p.click('[data-action="copier-assistant"]');
    await pause(400);
    r = await p.evaluate(() => window.COPIE);
    verifier('J2', /journal de l'app « FreshRSS »/.test(r) && /Actualisation terminée/.test(r) && !/Soleil/.test(r), 'copié : une question prête, avec les lignes masquées', r.slice(0, 300));
    await p.click('.am-dlg-journal [data-action="fermer"]');
    // A67-07 : limite réglée que Docker n'applique pas
    await commande('sans_effet');
    await p.goto(`${B}/#/apps/jellyfin`);
    await p.waitForFunction(() => /réglée mais sans effet/.test(document.querySelector('[data-cle="am-sections"]')?.innerText || ''), null, { timeout: 15000 }).catch(() => {});
    await p.click('[data-action="am-pli"][data-quoi="lim"]');
    await p.waitForSelector('[data-cle="am-sans-effet"]', { timeout: 12000 }).catch(() => {});
    r = await texte(p, '[data-cle="am-lim-corps"]');
    const libre = await p.evaluate(() => { const b = document.querySelector('[data-action="am-lim"][data-k="memoire"][data-v=""]'); return Boolean(b) && !b.disabled; });
    verifier('L2', /Réglée mais sans effet : le système de ce Pi/.test(r) && libre, 'limite sans effet : dite, avec la raison ; « Sans limite » reste cliquable', JSON.stringify({ r, libre }));
    await capture(p, '13-limite-sans-effet-pc.png', 1300);
    await commande('avec_effet');
    // une limite que l'app ne tient pas
    await commande('casse');
    await p.goto(`${B}/#/apps/vaultwarden`);
    await p.waitForSelector('[data-action="am-pli"][data-quoi="lim"]');
    await pause(900);
    await p.click('[data-action="am-pli"][data-quoi="lim"]');
    await p.click('[data-action="am-lim"][data-k="memoire"][data-v="256"]');
    await p.click('[data-action="am-lim-ok"]');
    await finTaches(p);
    r = await texte(p, '[data-cle="am-sections"]');
    const al = await (await fetch(B + '/api/alertes', { headers: ECRAN })).json();
    verifier('L1', /Limites Sans limite/.test(r) && JSON.stringify(al).includes('la limite a été retirée'), 'limite intenable : retirée toute seule, l\'alerte l\'explique', JSON.stringify({ r }));
    // permission ajoutée par une nouvelle version
    await commande('ajout');
    await pause(1500);
    await p.reload();
    await p.waitForSelector('[data-cle="am-ajout"]', { timeout: 15000 });
    await commande('verbes');
    await p.click('[data-action="mettre-a-jour"]');
    await p.waitForSelector('.am-dlg-perms');
    r = await texte(p, '.am-dlg-perms');
    await capture(p, '11-nouvelle-permission-pc.png');
    await p.setViewportSize({ width: 390, height: 844 });
    await pause(400);
    await capture(p, '14-nouvelle-permission-telephone.png');
    await p.setViewportSize({ width: 1440, height: 900 });
    v = await commande('verbes');
    // A67-03 : d'abord sans ce nouvel accès (image seule), puis on accepte
    await p.click('[data-action="am-sans"]');
    await finTaches(p);
    const v0 = await commande('verbes');
    const reste = Boolean(await p.$('[data-cle="am-ajout"]'));
    await p.click('[data-action="mettre-a-jour"]');
    await p.waitForSelector('.am-dlg-perms');
    await p.click('[data-action="am-accepter"]');
    await finTaches(p);
    const v3 = await commande('verbes');
    verifier('P2', /Mode privilégié : plus aucune barrière/.test(r) && !v.v.length && v0.v.join('|') === 'pull|up -d --remove-orphans' && reste && v3.v.join('|') === 'pull|up -d --remove-orphans' && !(await p.$('.am-dlg-perms')), 'nouvelle permission : deux choix, « sans ce nouvel accès » ou « accepter » ; rien ne bouge avant', JSON.stringify({ r, v, v0, reste, v3 }));
    // textes hostiles
    await commande('hostile');
    for (const h of ['#/apps/freshrss', '#/apps/sante', '#/apps', '#/reglages/donnees', '#/apps/freshrss']) { await p.goto(`${B}/${h}`); await p.reload(); await pause(900); }
    await p.click('[data-action="am-perms"]').catch(() => {});
    await p.click('[data-action="journal"]');
    await p.waitForSelector('#journal-app', { timeout: 10000 });
    await pause(500);
    r = await p.evaluate(() => ({ piege: window.PIEGE, img: document.querySelectorAll('img[src="x"]').length, vu: document.body.innerText.includes('<img src=x') }));
    verifier('H1', !r.piege && !r.img && r.vu, 'noms, permissions et journal hostiles : affichés comme du texte', JSON.stringify(r));
    await ctx.close();
    // ============================================================== 7. écran de la tour (1280 × 720), sans code
    [ctx, p] = await ouvrir({ viewport: { width: 1280, height: 720 }, hasTouch: true, deviceScaleFactor: 2 }, false, { 'X-YDZ-Local': info.ecran });
    await p.goto(`${B}/#/apps/jellyfin`);
    await p.waitForSelector('[data-action="suspendre"]', { timeout: 15000 });
    await pause(900);
    o = await p.evaluate(DEBORDE, 1280);
    await commande('verbes');
    await p.click('[data-action="suspendre"]');
    await p.waitForSelector('[data-cle="am-suspendue"]', { timeout: 15000 });
    v = await commande('verbes');
    await capture(p, '12-app-suspendue-ecran-tour.png');
    await p.click('[data-action="reprendre"]');
    await p.waitForSelector('[data-action="suspendre"]', { timeout: 15000 });
    await pause(1500);
    await p.click('[data-action="am-pli"][data-quoi="lim"]');
    await p.waitForSelector('[data-action="am-lim"]');
    await p.click('[data-action="am-lim"][data-k="cpu"][data-v="3"]');
    await p.click('[data-action="am-lim-ok"]');
    await p.waitForSelector('.dialogue.pin, .pin', { timeout: 8000 }).catch(() => {});
    const pinLim = Boolean(await p.$('.pin'));
    await p.keyboard.press('Escape');
    await p.click('.pin [data-action="fermer"]').catch(() => {});
    await pause(300);
    await p.click('[data-action="journal"]');
    await p.waitForSelector('.pin', { timeout: 8000 }).catch(() => {});
    verifier('T1', v.v.join() === 'pause' && pinLim && Boolean(await p.$('.pin')) && !o.deborde.length, 'écran de la tour : suspendre sans code ; limites et journal demandent le code', JSON.stringify({ v, pinLim, o }));
    await ctx.close();
    // ============================================================== 8. démonstration
    [ctx, p] = await ouvrir(TEL, false);
    const demo = [];
    for (const [h, sel] of [['#/apps/sante', '.am-app'], ['#/apps/minecraft', '[data-cle="am-sections"]'], ['#/reglages/donnees', '.am-donnees li'], ['#/apps', '[data-action="maj-choisir"]']]) {
      await p.goto(`${B}/?demo=1${h}`);
      await p.reload();
      demo.push(Boolean(await p.waitForSelector(sel, { timeout: 10000 }).catch(() => null)));
      await pause(400);
      demo.push(!(await p.evaluate(DEBORDE, 390)).deborde.length);
    }
    await p.goto(`${B}/?demo=1#/apps/freshrss`);
    await p.reload();
    await p.waitForSelector('[data-cle="am-ajout"]');
    await p.click('[data-action="mettre-a-jour"]');
    demo.push(Boolean(await p.waitForSelector('.am-dlg-perms', { timeout: 5000 }).catch(() => null)));
    verifier('M1', demo.every(Boolean), 'démonstration : santé, fiche, données, sélection, nouvelle permission', JSON.stringify(demo));
    await ctx.close();
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  verifier('Z1', !errs.length, 'aucune erreur de page', errs.join(' | '));
  console.log(`\n${echecs.length} échec(s)`);
  process.exit(echecs.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });

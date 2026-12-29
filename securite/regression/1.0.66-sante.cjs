// Régression 1.0.66 — « Diagnostic et santé du Pi », de bout en bout dans un vrai navigateur : page Santé (téléphone 390 px,
// PC, écran de la tour 1280 × 720), diagnostic lancé et affiché, fichier téléchargé, alimentation, disques, fiche matériel,
// agenda de la tour, journal du service (code demandé), textes hostiles échappés.
//
//   node securite/regression/1.0.66-sante.cjs [dossier des captures]
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.62-fiabilite.cjs : mode nuit et rapport du matin coupés),
// jamais ydzd --sim.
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
const DECALAGE = Date.parse('2026-12-23T21:12:00+01:00') - Date.now();     // même heure pour le démon simulé et le navigateur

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
from ydz import auth, config, majydz, materiel, paquet, photos, sauvegarde, visiteur
from ydz.daemon import serve
from ydz.node import Node
from ydz.sim import SimSystem
from ydz.sysapi import Res
t = sys.argv[2]
paquet.SAUVEGARDES, majydz.DOSSIER = t + "/sv", t + "/maj"
os.makedirs(majydz.DOSSIER, exist_ok=True)
sauvegarde.DOSSIER_TMP = t + "/sauvegarde-tmp"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
photos.DOSSIER = t + "/srv/cadre-photo"
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
DECALAGE = float(sys.argv[3])                 # la scène se passe toujours un mercredi à 21:12 (agenda, « cette nuit »)
now = int(time.time() + DECALAGE)
J = 86400
s = SimSystem("forge", sys.argv[1])
f = s.files
s.now = lambda: time.time() + DECALAGE
f["/proc/uptime"] = lambda: "%d.0 0\n" % (4 * J + 7000)
f["/etc/ydz/ydz.conf"] = "noeuds=forge\nrole=forge\nwol_ip=192.168.1.23\n"
f["/etc/os-release"] = 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\n'
f["/etc/debian_version"] = "13.2\n"
f["/etc/rpi-issue"] = "Raspberry Pi reference 2026-10-02\n"
f["/proc/sys/kernel/osrelease"] = "6.12.47+rpt-rpi-2712\n"
f["/proc/cpuinfo"] = "".join("processor\t: %d\n" % i for i in range(4)) + "Revision\t: d04171\n"
f[materiel.DT + "/serial-number"] = "10000000c0de3f7a\0"
f[materiel.DT + "/chosen/bootloader/version"] = "a5f3c1d290e1\0"
f[materiel.DT + "/chosen/bootloader/build-timestamp"] = (now - 150 * J).to_bytes(4, "big")
f[materiel.DT + "/chosen/power/max_current"] = (3000).to_bytes(4, "big")
f["/proc/mounts"] = "/dev/sda2 / ext4 rw,noatime 0 0\n/dev/sda1 /boot/firmware vfat rw 0 0\n"
s.disks[:] = [{"name": "sda", "path": "/dev/sda", "type": "disk", "size": 500107862016, "model": "Samsung T7", "serial": "S6XNNS0T", "tran": "usb", "rota": False, "rm": False,
  "fstype": None, "label": None, "uuid": None, "mountpoints": [], "children": [
  {"name": "sda1", "path": "/dev/sda1", "type": "part", "size": 536870912, "fstype": "vfat", "label": "bootfs", "uuid": "a", "mountpoints": ["/boot/firmware"]},
  {"name": "sda2", "path": "/dev/sda2", "type": "part", "size": 499570991104, "fstype": "ext4", "label": "rootfs", "uuid": "b", "mountpoints": ["/"]}]}]
s._cmd_smartctl = lambda a, i: json.dumps({"smart_status": {"passed": True}, "temperature": {"current": 38}, "power_on_time": {"hours": 4213},
  "ata_smart_attributes": {"table": [{"id": 5, "raw": {"value": 0}}, {"id": 177, "name": "Wear_Leveling_Count", "value": 96, "raw": {"value": 21}}]}})
s._cmd_vcgencmd = lambda a, i: "     EXT5V_V volt(24)=4.93120000V\n" if a[1].startswith("pmic") else "throttled=0x50000\n" if a[1] == "get_throttled" else Res(1)
PAQ = ["bluez", "curl", "libcurl4t64", "libssh2-1t64", "linux-image-rpi-2712", "nano", "openssh-client", "raspi-config", "rpi-eeprom", "tzdata", "vim-common", "wpasupplicant"]
s._cmd_apt_get = lambda a, i: (time.sleep(0.3), "".join("Inst %s [1.0] (1.1 Debian:13.2/stable [arm64])\n" % p for p in PAQ))[1]
T0 = time.time()
for pid, (nom, part, cg) in {"812": ("java", 96, "docker-" + "3f" * 32 + ".scope"), "1290": ("chromium", 41, "ydz-kiosk.service"), "640": ("python3", 9, "ydzd.service")}.items():
    f["/proc/%s/stat" % pid] = lambda pid=pid, nom=nom, part=part: "%s (%s) S 1 1 1 0 -1 4 1 0 0 0 %d 0 0 0 20 0 1 0 100 1 1\n" % (pid, nom, 5000 + part * (time.time() - T0))
    f["/proc/%s/cgroup" % pid] = "0::/system.slice/%s\n" % cg
f["/proc/stat"] = lambda: "cpu  %d 0 0 %d 0 0 0 0 0 0\n" % (9000 + 160 * (time.time() - T0), 90000 + 240 * (time.time() - T0))
f["@date:" + materiel.LISTES_APT] = now - 5 * J
HOSTILE = [False]
def journalctl(a, i):
    if "--list-boots" in a:
        return json.dumps([{"index": -1, "first_entry": (now - 19 * J) * 10**6, "last_entry": (now - 4 * J - 7060) * 10**6}, {"index": 0, "first_entry": (now - 4 * J - 7000) * 10**6, "last_entry": now * 10**6}])
    if "-k" in a:
        return ""
    L = [(-7300, 6, "Started ydzd.service - YDZ OS : agent du nœud (ydzd)."), (-7298, 6, "ydzd 1.0.66 : nœud forge, rôle forge (hub)"),
         (-7100, 6, "ydzd : Tailscale : adresses HTTPS réappliquées"), (-5400, 4, "ydzd : sauvegarde : le PC ne répond pas encore, nouvel essai dans 10 min"),
         (-5380, 6, "ydzd : connexion depuis 82.64.12.99 avec Authorization: Bearer abcdef0123456789"),
         (-4000, 3, "ydzd : apps : freshrss redémarre en boucle (code 137)"), (-3990, 6, "ydzd : raccourci appelé avec ydzr_AbCdEf0123456789"),
         (-1800, 4, "ydzd : port 80 : 3 connexions refusées en une minute"), (-600, 6, "ydzd : contrôle du stockage : 1 disque, 0 erreur")]
    if HOSTILE[0]:
        L.append((-5, 3, "<img src=x onerror=\"window.PIEGE=1\"><script>window.PIEGE=1</script>"))
    if "-p" in a:
        L = [x for x in L if x[1] <= (4 if a[-1] == "warning" else 3)]
    return "\n".join(json.dumps({"MESSAGE": m, "PRIORITY": str(p), "__REALTIME_TIMESTAMP": str((now + d) * 10**6)}) for d, p, m in L)
s._cmd_journalctl = journalctl
s.tcp_ouvert = lambda ip, p, d=0.5: True
s.resolve = lambda h: "140.82.121.3"
s.passerelle = lambda: "192.168.1.1"
s.containers["ydz-freshrss-freshrss-1"] = {"image": "freshrss/freshrss:latest", "state": "restarting", "project": "ydz-freshrss"}
CONF = "noeuds=forge\nrole=forge\nwol_ip=192.168.1.23\n"
n = Node(s, config.Config(*config.parse_conf(CONF)), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
n.state.set("apps", dict(n.state.get("apps") or {}, freshrss={"reglages": {}, "donnees": "/var/lib/ydz/donnees/freshrss", "installe_le": now - 9 * J}))
n.local.open = False
n.hub.fan.hottest = 50.0
n.hub.acces.installe, n.hub.acces.st = True, {"etat": "Running", "nom_dns": "tour.exemple.ts.net", "ip": "100.64.0.7", "magicdns": True, "certificats": ["tour.exemple.ts.net"]}
n.hub.acces.lire = lambda forcer=False: n.hub.acces.st
n.hub.sauvegarde.pc_allume = lambda r: False
n.state.set("sauvegarde", dict(sauvegarde.DEFAUTS, actif=True, hote="192.168.1.23", heure="03:00", mode="heure"))
n.state.set("sauvegarde_etat", {"dernier_ok": now - 9 * 3600, "suivi_depuis": now - 9 * J, "derniere": {"t": now - 9 * 3600, "ok": True, "taille": 3480000, "erreur": None, "fichier": "x", "sha256": "0" * 64,
  "taille_envoi": 3480064, "verifiee": "oui", "verifiee_le": now - 9 * 3600 + 95, "verif_raison": None}})
n.state.set("demarrage", {"boot": n.sante.demarrage.boot, "cause": "propre", "propre": False})
n.state.set("alimentation", {"boot": n.sante.alimentation.boot, "episodes": 2, "dernier": now - 5400})
n.sante.alimentation.__init__(s, n.state)
n.sante.demarrage.noter()
n.hub.reseau._prochain_controle = s.monotonic() + 2400
n.hub.majydz.prochaine = s.monotonic() + 9000
n.hub.horloge.agir({"action": "reveil_regler", "heure": "06:45", "jours": ["lun", "mar", "mer", "jeu", "ven"], "nom": "Lycée", "actif": True})
n.hub.quotidien.agir({"action": "regler", "nom": "Sortir les poubelles", "heure": "19:30", "frequence": "semaine", "jours": ["jeu"]})
n.tick()
n.sante.fond()
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
def boucle():
    while True:
        try:
            n.tick()
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(1)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
for ligne in sys.stdin:
    c = ligne.strip()
    if c == "hostile":
        HOSTILE[0] = True
        n.hub.journal_service._lectures = []
        n.sante.diagnostic._lance = None
        MAL = '<img src=x onerror="window.PIEGE=1">'
        n.hub.agenda_tour._rappels = lambda now: [(now + 60, MAL, MAL, MAL, "javascript:alert(1)"), (now + 120, "constructor", "x", "", "__proto__")]
        n.sante.materiel._fixe = dict(n.sante.materiel.fiche(), modele=MAL, systeme=MAL, noyau=MAL, revision=MAL, serie=MAL)
        n.sante.stockage.disques = [dict(n.sante.stockage.disques[0], id=MAL, nom=MAL, modele=MAL, usure_pct=None, usure_note=MAL)]
        n.sante.paquets._dernier = None
        n.state.set("paquets_attente", {"t": now, "nb": 2, "securite": 1, "noms": [MAL, "curl"], "listes": now - 30 * J})
        n.sante.integrite.resultat = {"etat": "modifie", "nb": 1, "unites": 0, "sig": "0123456789ab", "t": now, "version": "1.0.66", "fichiers": 5, "modifies": [], "ajoutes": ["ui/" + MAL], "disparus": []}
        n.sante.diagnostic.resultats = [{"id": MAL, "nom": MAL, "etat": "constructor", "phrase": MAL, "conseil": MAL, "faits": {}, "details": [{"nom": MAL, "etat": "err", "detail": MAL}] * 2}]
    elif c == "change":
        open(os.path.join(sys.argv[1], "ui", "note-perso.txt"), "w").write("x")
        n.sante.integrite.verifier()
    elif c == "encore":
        n.sante.diagnostic._lance = None
        n.hub.journal_service._lectures = []
    elif c == "vide":
        n.sante.diagnostic.resultats, n.sante.diagnostic.fin = [], None
        n.sante.stockage.disques, n.sante.stockage.t = [], None
        n.sante.integrite.resultat = None
        n.sante.paquets._dernier = None
        n.state.delete("paquets_attente")
        n.collector._slow["throttle"] = None
        n.collector._t_thr = s.monotonic() + 10**6
        n.sante.alimentation.observer(None)
        n._raw["throttle"] = None
    print(json.dumps({"ok": c}), flush=True)
srv.shutdown()
`;

const DEBORDE = (largeur) => ({
  large: document.documentElement.scrollWidth,
  deborde: [...document.querySelectorAll('main *, .dialogue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > largeur + 1 && !e.closest('.rm-mois'); })
    .map((e) => (e.className && typeof e.className === 'string' ? e.className.slice(0, 40) : e.tagName)).slice(0, 6),
});

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-sante66-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp, String(DECALAGE / 1000)], { stdio: ['pipe', 'pipe', 'inherit'], env: { ...process.env, TZ: 'Europe/Paris' } });
  const attente = [];
  readline.createInterface({ input: service.stdout }).on('line', (l) => { if (l.startsWith('{')) attente.shift()?.(JSON.parse(l)); });
  const ligne = () => new Promise((res, rej) => { attente.push(res); setTimeout(() => rej(new Error('le service simulé ne répond pas')), 40000); });
  const info = await ligne();
  const commande = async (c) => { service.stdin.write(c + '\n'); return ligne(); };
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  await fetch(B + '/api/auth/pin', { method: 'POST', headers: ECRAN, body: JSON.stringify({ pin: PIN }) });
  const jeton = (await (await fetch(B + '/api/auth/connexion', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pin: PIN }) })).json()).jeton;
  const nav = await chromium.launch();
  const errs = [];
  const capture = async (p, nom, o = {}) => { if (CAPTURES) { fs.mkdirSync(CAPTURES, { recursive: true }); await p.screenshot({ path: path.join(CAPTURES, nom), ...o }); } };
  const contexte = async (o, tour = false) => {
    const c = await nav.newContext({ acceptDownloads: true, timezoneId: 'Europe/Paris', locale: 'fr-FR', ...o, ...(tour ? { extraHTTPHeaders: { 'X-YDZ-Local': info.ecran } } : {}) });
    await c.addInitScript((j) => { try { localStorage.setItem('ydz_assistant', 'fait'); if (j) sessionStorage.setItem('ydz_jeton', j); } catch {} }, tour ? null : jeton);
    await c.addInitScript((d) => { const V = Date; window.Date = class extends V { constructor(...a) { if (a.length) super(...a); else super(V.now() + d); } static now() { return V.now() + d; } }; }, DECALAGE);
    const p = await c.newPage();
    p.on('pageerror', (x) => errs.push(x.message));
    p.on('console', (m) => { if (m.type() === 'error' && !/401|409|429/.test(m.text())) errs.push(m.text()); });
    return [c, p];
  };
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const PC = { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 };
  const TOUR = { viewport: { width: 1280, height: 720 }, hasTouch: true };
  const lancer = async (p) => { await p.click('[data-action="sa-lancer"]'); await p.waitForSelector('.sa-diag .jauge'); await p.waitForSelector('[data-action="sa-fichier"]', { timeout: 60000 }); await pause(500); };
  const enHaut = async (p) => { await p.evaluate(() => document.querySelector('.scene').scrollTo(0, 0)); await pause(5000); };
  const versCarte = async (p, cle) => { await p.evaluate((c) => { const s = document.querySelector('.scene'), e = document.querySelector(`[data-cle="${c}"]`); s.scrollTo(0, s.scrollTop + e.getBoundingClientRect().top - 12); }, cle); await pause(350); };
  try {
    // ============================================================== 1. téléphone
    let [ctx, p] = await contexte(TEL);
    await p.goto(`${B}/#/accueil`);
    await p.waitForSelector('[data-cle="bh-sante"]', { timeout: 15000 });
    let o = await p.evaluate(DEBORDE, 390);
    verifier('A1', o.large <= 390 && await p.locator('[data-cle="bh-agenda-tour"]').count() === 1, 'accueil : boutons Santé et Agenda, rien ne déborde', JSON.stringify(o));
    await p.click('[data-cle="bh-sante"]');
    await p.waitForSelector('.sa-grille', { timeout: 15000 });
    const avant = await p.evaluate(() => ({ fichier: !!document.querySelector('[data-action="sa-fichier"]'), t: document.querySelector('.sa-diag-textes h2').innerText }));
    // 1.0.74 : l'état « pendant » est relevé par la page elle-même, à chaque changement, et on attend de l'avoir vu. Avant, l'essai prenait la
    // première roue venue (celle du bouton pendant l'envoi, avant que le titre change) : raté quand la machine était lente.
    await p.evaluate(() => {
      window.__pendant = null;
      const voir = () => { const t = document.querySelector('.sa-diag-textes h2')?.innerText || '', off = document.querySelector('[data-action="sa-lancer"]')?.disabled === true; if (/en cours/.test(t) && !window.__pendant) window.__pendant = { t, off, roue: !!document.querySelector('.sa-diag .tourne') }; };
      new MutationObserver(voir).observe(document.getElementById('ydz'), { subtree: true, childList: true, characterData: true, attributes: true });
    });
    await p.click('[data-action="sa-lancer"]');
    const pendant = await (await p.waitForFunction(() => window.__pendant, null, { timeout: 60000 })).jsonValue();
    await p.waitForSelector('[data-action="sa-fichier"]', { timeout: 60000 });
    await pause(700);
    let r = await p.evaluate(() => ({ t: document.querySelector('.sa-diag-textes h2').innerText, etats: [...document.querySelectorAll('[data-cle="sa-avoir"] > li')].map((l) => [l.dataset.cle, l.dataset.etat]), txt: document.querySelector('.sa-diag').innerText }));
    o = await p.evaluate(DEBORDE, 390);
    verifier('S1', !avant.fichier && /Tout vérifier/.test(avant.t) && /en cours/.test(pendant.t) && pendant.off && pendant.roue, 'avant : pas de fichier à télécharger ; pendant : avancement, bouton éteint', JSON.stringify({ avant, pendant }));
    verifier('S2', /1 problème trouvé/.test(r.t) && r.etats[0][0] === 'sc-apps' && r.etats.filter((e) => e[1] === 'probleme').length === 1 && r.etats.filter((e) => e[1] === 'surveiller').length === 1
      && /FreshRSS/.test(r.txt) && /5 V 5 A/.test(r.txt) && o.large <= 390 && !o.deborde.length, 'diagnostic : le problème d\'abord (FreshRSS en boucle), puis le courant, conseils, rien ne déborde à 390 px', JSON.stringify({ r, o }));
    if (CAPTURES) { await p.setViewportSize({ width: 390, height: 1120 }); await enHaut(p); }
    await capture(p, '01-diagnostic-telephone.png');
    await p.setViewportSize({ width: 390, height: 844 });
    await p.click('[data-action="sa-bons"]');
    await pause(300);
    r = await p.evaluate(() => document.querySelectorAll('[data-cle="sa-bons"] > li').length);
    verifier('S3', r >= 14, 'les points bons se déplient', r);
    await p.click('[data-action="sa-bons"]');
    const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 15000 }), p.click('[data-action="sa-fichier"]')]);
    const texte = fs.readFileSync(await dl.path(), 'utf8');
    await p.waitForSelector('.sa-fichier');
    await pause(400);
    r = await p.evaluate(() => document.querySelector('.sa-fichier').innerText);
    o = await p.evaluate(DEBORDE, 390);
    verifier('S4', /^diagnostic-ydz-\d{8}-\d{4}\.txt$/.test(dl.suggestedFilename()) && texte.startsWith('DIAGNOSTIC YDZ OS') && /\[PROBLÈME\] Apps/.test(texte) && r.trim() === texte.trim() && !o.deborde.length,
      'fichier téléchargé (texte lisible) et montré tel quel', JSON.stringify({ n: dl.suggestedFilename(), o }));
    verifier('S5', !/3f7a|c0de|192\.168|82\.64|Bearer|ydzr_|exemple\.ts|S6XNNS0T|Samsung|2c:cf/.test(texte), 'fichier : ni série, ni adresse, ni nom de disque ou de domaine', texte.slice(0, 300));
    const [dj] = await Promise.all([p.waitForEvent('download', { timeout: 15000 }), p.click('[data-action="sa-json"]')]);
    verifier('S6', JSON.parse(fs.readFileSync(await dj.path(), 'utf8')).format === 1 && /\.json$/.test(dj.suggestedFilename()), 'version JSON', dj.suggestedFilename());
    await p.click('.dlg-pied [data-action="fermer"]');
    // cartes
    r = await p.evaluate(() => Object.fromEntries(['sa-alim', 'sa-stockage', 'sa-materiel', 'sa-paquets'].map((c) => [c, document.querySelector(`[data-cle="${c}"]`)?.innerText || ''])));
    verifier('S7', /A manqué de courant/.test(r['sa-alim']) && /4,93 V/.test(r['sa-alim']) && /5 V 5 A/.test(r['sa-alim']) && /Disque USB/.test(r['sa-stockage']) && /Usure estimée/.test(r['sa-stockage']) && /4 %/.test(r['sa-stockage'])
      && /••••3f7a/.test(r['sa-materiel']) && /trixie/.test(r['sa-materiel']) && /annonce 3 A/.test(r['sa-materiel']) && /12 mises à jour/.test(r['sa-paquets']) && /sudo apt update && sudo apt full-upgrade/.test(r['sa-paquets']),
      'alimentation, disques, fiche du Pi (série masquée), mises à jour en attente avec la commande', JSON.stringify(r));
    await p.click('[data-action="sa-essai"]');
    await p.waitForFunction(() => /Mo\/s/.test(document.querySelector('.sa-essai').innerText), null, { timeout: 30000 }).catch(() => {});
    r = await p.evaluate(() => ({ t: document.querySelector('.sa-essai').innerText, off: document.querySelector('[data-action="sa-essai"]').disabled }));
    verifier('S8', /Mo\/s : correct pour un SSD USB/.test(r.t) && r.off, 'essai de vitesse : résultat en clair, bouton éteint pour une heure', JSON.stringify(r));
    if (CAPTURES) {
      // une seule image longue : le téléphone, avec une page assez haute pour montrer les quatre cartes
      await p.setViewportSize({ width: 390, height: 2300 });
      await versCarte(p, 'sa-grille');
      await pause(9000);                       // les messages en bas ont disparu
      await capture(p, '03-materiel-alimentation-stockage-telephone.png');
      await p.setViewportSize({ width: 390, height: 844 });
    }
    // agenda
    await p.goto(`${B}/#/sante/agenda`);
    await p.waitForSelector('.sa-agenda', { timeout: 15000 });
    await pause(500);
    r = await p.evaluate(() => ({ nuit: document.querySelector('.sa-nuit').innerText, tout: document.querySelector('.scene').innerText, heures: [...document.querySelectorAll('.sa-nuit .sa-ag-heure')].map((x) => x.innerText.trim()) }));
    o = await p.evaluate(DEBORDE, 390);
    verifier('G1', /Sauvegarde vers le PC/.test(r.nuit) && r.heures.includes('03:00') && /Sortir les poubelles/.test(r.tout) && /Rapport du mois/.test(r.tout) && !o.deborde.length && o.large <= 390,
      'agenda : « cette nuit » avec la sauvegarde de 03:00, rappels, rapports, rien ne déborde', JSON.stringify({ r, o }));
    await p.setViewportSize({ width: 390, height: 1300 });
    await pause(300);
    await capture(p, '04-agenda-telephone.png');
    await ctx.close();

    // ============================================================== 2. PC
    await commande('encore');
    [ctx, p] = await contexte(PC);
    await p.goto(`${B}/#/sante`);
    await p.waitForSelector('.sa-grille', { timeout: 15000 });
    await lancer(p);
    o = await p.evaluate(DEBORDE, 1440);
    r = await p.evaluate(() => ({ cols: getComputedStyle(document.querySelector('.sa-grille')).gridTemplateColumns.split(' ').length, t: document.querySelector('.sa-diag-textes h2').innerText }));
    verifier('P1', r.cols === 2 && /1 problème/.test(r.t) && !o.deborde.length, 'PC : deux colonnes, diagnostic affiché', JSON.stringify({ r, o }));
    if (CAPTURES) await enHaut(p);
    await capture(p, '02-diagnostic-pc.png');
    await p.goto(`${B}/#/sante/journal`);
    await p.waitForSelector('[data-action="sa-lire"]');
    const ferme = await p.locator('.sa-journal').count();
    await p.click('[data-action="sa-lire"]');
    await p.waitForSelector('.sa-journal li', { timeout: 15000 });
    await pause(400);
    r = await p.evaluate(() => ({ n: document.querySelectorAll('.sa-journal li').length, t: document.querySelector('.sa-journal').innerText, b: document.querySelectorAll('.sa-boots li').length }));
    verifier('J1', ferme === 0 && r.n === 9 && r.b === 2 && /\[adresse publique\]/.test(r.t) && !/82\.64|AbCdEf|abcdef0123/.test(r.t), 'journal : lu seulement sur demande, secrets masqués, derniers démarrages', JSON.stringify(r));
    await capture(p, '05-journal-pc.png');
    await p.click('[data-action="sa-gravite"][data-v="erreurs"]');
    await p.waitForFunction(() => document.querySelectorAll('.sa-journal li').length === 1, null, { timeout: 8000 }).catch(() => {});
    verifier('J2', await p.locator('.sa-journal li').count() === 1, 'filtre par gravité');
    await p.goto(`${B}/#/accueil`);
    await pause(500);
    await p.goto(`${B}/#/sante/journal`);
    await pause(400);
    verifier('J3', await p.locator('.sa-journal').count() === 0, 'en quittant la page, le journal est oublié');
    await p.keyboard.press('Control+k');
    await p.waitForSelector('.palette-champ');
    await p.fill('.palette-champ', 'santé');
    await pause(300);
    verifier('P2', /Santé du Pi/.test(await p.locator('.palette-liste').innerText()), 'la recherche trouve la page Santé');
    await ctx.close();

    // ============================================================== 3. écran de la tour (1280 × 720) : code demandé
    await commande('encore');
    [ctx, p] = await contexte(TOUR, true);
    await p.goto(`${B}/#/sante`);
    await p.waitForSelector('.sa-grille', { timeout: 15000 });
    await lancer(p);
    o = await p.evaluate(DEBORDE, 1280);
    verifier('T1', await p.locator('.dialogue.pin').count() === 0 && !o.deborde.length, 'écran de la tour : le diagnostic se lance sans code, rien ne déborde', JSON.stringify(o));
    if (CAPTURES) await enHaut(p);
    await capture(p, '06-diagnostic-ecran-tour.png');
    await p.click('[data-action="sa-fichier"]');
    await p.waitForSelector('.dialogue.pin', { timeout: 8000 });
    const montre = await p.locator('.sa-fichier').count();
    for (const c of PIN) await p.click(`.dialogue.pin [data-c="${c}"]`);
    await p.click('.dialogue.pin [data-action="pin-ok"]');
    await p.waitForSelector('.sa-fichier', { timeout: 8000 });
    r = await p.evaluate(() => document.querySelector('.dialogue').innerText);
    verifier('T2', montre === 0 && /téléphone ou ton PC/.test(r) && /DIAGNOSTIC YDZ OS/.test(r), 'fichier : code demandé, puis montré (à télécharger depuis le téléphone)');
    await p.click('.dlg-pied [data-action="fermer"]');
    await p.goto(`${B}/#/sante/journal`);
    await p.click('[data-action="sa-lire"]');
    await p.waitForSelector('.dialogue.pin', { timeout: 8000 });
    verifier('T3', await p.locator('.sa-journal').count() === 0, 'journal : code demandé à nouveau, même sur l\'écran');
    await ctx.close();

    // ============================================================== A66 : « J'ai fait ce changement », oubli, Pi muet
    await commande('change');
    [ctx, p] = await contexte(PC);
    await p.goto(`${B}/#/sante`);
    await p.waitForSelector('[data-action="sa-integrite"]', { timeout: 15000 });
    await p.click('[data-action="sa-integrite"]');
    await p.waitForSelector('[data-action="sa-accepter"]');
    await pause(400);
    r = await p.evaluate(() => document.querySelector('.dialogue').innerText);
    await capture(p, '08-fichiers-changes-pc.png');
    await p.click('[data-action="sa-accepter"]');
    await p.click('[data-action="valider"]');
    await p.waitForSelector('[data-action="sa-integrite"]', { state: 'detached', timeout: 15000 });
    verifier('A66-03', /ui\/note-perso\.txt/.test(r) && !/change ton code/i.test(r) && /notés/.test(await p.locator('[data-cle="sa-materiel"]').innerText()), 'liste des fichiers changés, « J\'ai fait ce changement » : l\'état redevient normal', r);
    // le Pi ne répond plus pendant un diagnostic : une tentative, message, « Réessayer »
    await commande('encore');
    let appels = 0, coupe = true;
    await p.route('**/api/sante/diagnostic?**', (route) => { appels += 1; return coupe ? route.abort() : route.continue(); });
    await p.click('[data-action="sa-lancer"]');
    await p.waitForSelector('[data-action="sa-reessayer"]', { timeout: 15000 });
    const n1 = appels;
    await pause(7000);
    const n2 = appels;
    coupe = false;
    await p.click('[data-action="sa-reessayer"]');
    await p.waitForSelector('[data-action="sa-fichier"]', { timeout: 60000 });
    verifier('A66-14', n1 === 1 && n2 === 1 && await p.locator('.sa-rate').count() === 0, 'Pi muet pendant un diagnostic : une seule tentative, « Réessayer » reprend', JSON.stringify({ n1, n2 }));
    errs.splice(0, errs.length, ...errs.filter((x) => !/ERR_FAILED/.test(x)));
    await ctx.close();
    // écran de la tour : le journal et le fichier disparaissent après 2 minutes sans toucher
    await commande('encore');
    ctx = await nav.newContext({ ...TOUR, timezoneId: 'Europe/Paris', locale: 'fr-FR', extraHTTPHeaders: { 'X-YDZ-Local': info.ecran } });
    await ctx.addInitScript(() => localStorage.setItem('ydz_assistant', 'fait'));
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push(x.message));
    await p.clock.install();
    const code = async () => { await p.waitForSelector('.dialogue.pin', { timeout: 8000 }); for (const c of PIN) await p.click(`.dialogue.pin [data-c="${c}"]`); await p.click('.dialogue.pin [data-action="pin-ok"]'); };
    await p.goto(`${B}/#/sante/journal`);
    await p.click('[data-action="sa-lire"]');
    await code();
    await p.waitForSelector('.sa-journal li', { timeout: 15000 });
    await p.clock.runFor(100000);
    const la = await p.locator('.sa-journal').count();
    await p.mouse.click(700, 60);
    await p.clock.runFor(100000);
    const encore = await p.locator('.sa-journal').count();
    await p.clock.runFor(30000);
    const parti = await p.locator('.sa-journal').count();
    await p.goto(`${B}/#/sante`);
    await p.click('[data-action="sa-fichier"]');
    await code();
    await p.waitForSelector('.sa-fichier', { timeout: 15000 });
    await p.clock.runFor(125000);
    await pause(300);
    verifier('A66-14b', la === 1 && encore === 1 && parti === 0 && await p.locator('.sa-fichier').count() === 0, 'écran de la tour : journal et fichier disparaissent après 2 minutes sans toucher (un appui repousse)', JSON.stringify({ la, encore, parti }));
    await ctx.close();

    // ============================================================== 4. textes hostiles, états vides
    await commande('hostile');
    [ctx, p] = await contexte(TEL);
    const pieges = async () => p.evaluate(() => ({ piege: window.PIEGE || 0, img: document.querySelectorAll('main img, .dialogue img, main script').length, js: [...document.querySelectorAll('main a')].filter((a) => /javascript:/i.test(a.getAttribute('href'))).length }));
    await p.goto(`${B}/#/sante`);
    await p.waitForSelector('.sa-grille', { timeout: 15000 });
    await pause(400);
    if (await p.locator('[data-action="sa-noms"]').count()) await p.click('[data-action="sa-noms"]');
    await pause(200);
    o = await p.evaluate(DEBORDE, 390);
    const h1 = await pieges();
    const vus = await p.evaluate(() => document.querySelector('.scene').innerText.split('<img src=x').length - 1);
    await p.click('[data-action="sa-integrite"]');
    await p.waitForSelector('.sa-fichiers li');
    const h2 = await pieges();
    await p.click('.dlg-pied [data-action="fermer"]');
    await p.goto(`${B}/#/sante/agenda`);
    await p.waitForSelector('.sa-agenda');
    await pause(300);
    const h3 = await pieges();
    await p.goto(`${B}/#/sante/journal`);
    await p.click('[data-action="sa-lire"]');
    await p.waitForSelector('.sa-journal li');
    await pause(300);
    const h4 = await pieges();
    verifier('H1', [h1, h2, h3, h4].every((x) => !x.piege && !x.img && !x.js) && vus >= 8 && !o.deborde.length, 'textes hostiles (diagnostic, matériel, disques, paquets, fichiers, agenda, journal) affichés comme du texte',
      JSON.stringify({ h1, h2, h3, h4, vus, o }));
    await commande('vide');
    await p.goto('about:blank');
    await p.goto(`${B}/#/sante`);
    await p.waitForSelector('.sa-grille', { timeout: 15000 });
    r = await p.evaluate(() => document.querySelector('.scene').innerText);
    verifier('V1', /Tout vérifier d'un coup/.test(r) && /Pas encore contrôlés/.test(r) && /Pas encore comptées/.test(r) && /ne donne pas l'état de son alimentation/.test(r) && !/undefined|NaN|null/.test(r), 'états vides en clair', r.slice(0, 500));
    await ctx.close();
    const anon = [];
    for (const u of ['/api/sante', '/api/sante/agenda', '/api/sante/journal', '/api/sante/fichier']) anon.push((await fetch(B + u)).status);
    verifier('R1', anon.every((c) => c === 401), 'sans session : 401 partout', anon.join());
    if (CAPTURES) {
      // le fichier de diagnostic, en image
      const c = await nav.newContext({ viewport: { width: 760, height: 1180 }, deviceScaleFactor: 2 });
      const q = await c.newPage();
      await q.setContent(`<body style="margin:0;background:#0d0c0b;color:#e8e0d6;font:14px/1.5 'DejaVu Sans Mono',monospace;padding:28px;white-space:pre-wrap">${texte.replace(/&/g, '&amp;').replace(/</g, '&lt;')}</body>`);
      await capture(q, '07-fichier-de-diagnostic.png', { fullPage: true });
      await c.close();
    }
    verifier('Z1', errs.length === 0, 'aucune erreur dans les pages', errs.join(' | '));
  } catch (e) {
    verifier('ERR', false, 'exception', e.stack);
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${echecs.length} échec(s)${echecs.length ? ' : ' + echecs.join(', ') : ' — Tout passe'}`);
  process.exit(echecs.length ? 1 : 0);
})();

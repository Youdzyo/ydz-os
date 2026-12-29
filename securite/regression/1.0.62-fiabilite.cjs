// Régression 1.0.62 — « Fiabilité », de bout en bout dans un vrai navigateur : bandeau « aucune sauvegarde depuis N jours »
// sur l'accueil, panneau « Qui utilise le processeur » (téléphone 390 px et PC), panneau Sauvegarde (mode dégradé, seuil,
// comptes rendus), mesure du débit « au calme » (panneau Données 4G), refus d'une mise à jour faute de place.
//
//   node securite/regression/1.0.62-fiabilite.cjs [dossier des captures]
//
// Un hub simulé est monté EN MÉMOIRE sur un port libre (comme 1.0.60-photos-rapport.cjs : mode nuit et rapport du matin
// coupés), jamais ydzd --sim. Les processus de /proc, l'état de la sauvegarde et le disque sont posés par le service
// d'essai (commandes sur son entrée standard). Le téléphone passe par une session ouverte avec le code PIN.
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn } = require('child_process');

const SRC = path.resolve(__dirname, '../../src');
const CAPTURES = process.argv[2] || '';
const echecs = [];
const verifier = (id, ok, texte, detail = '') => { console.log(`${ok ? 'OK   ' : 'ÉCHEC'} ${id.padEnd(4)} ${texte}${detail !== '' ? ' — ' + detail : ''}`); if (!ok) echecs.push(id); };
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const PIN = '482915';

const SERVICE = String.raw`
import hashlib, json, os, socket, subprocess, sys, time
sys.path.insert(0, os.path.join(sys.argv[1], "lib"))
sys.dont_write_bytecode = True
class F:
    returncode, stdout, stderr, pid = 0, b"", b"", 0
    def wait(self, *a, **k): return 0
    def communicate(self, *a, **k): return b"", b""
    def poll(self): return 0
subprocess.run = subprocess.Popen = lambda *a, **k: F()
from ydz import auth, config, majydz, paquet, photos, sauvegarde, visiteur
from ydz.daemon import serve
from ydz.node import Node
from ydz.sim import SimSystem
t = sys.argv[2]
paquet.SAUVEGARDES, paquet.JOURNAL, majydz.DOSSIER = t + "/sv", t + "/paquets.log", t + "/maj"
os.makedirs(majydz.DOSSIER, exist_ok=True)
sauvegarde.DOSSIER_TMP = t + "/sauvegarde-tmp"
visiteur.DOSSIER_PUBLIC = t + "/public"
visiteur.FICHIER_ETAT, visiteur.FICHIER_CONFIG = t + "/public/etat.json", t + "/public/config.json"
photos.DOSSIER = t + "/srv/cadre-photo"
with socket.socket() as k:
    k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
s = SimSystem("forge", sys.argv[1])
s.files["/etc/ydz/ydz.conf"] = "noeuds=forge,vault\nrole=forge\nwol_ip=192.168.1.23\n"
n = Node(s, config.Config(*config.parse_conf("noeuds=forge,vault\nrole=forge\nwol_ip=192.168.1.23\n")), sys.argv[1])
n.state.set("affichage", dict(n.state.get("affichage", {}) or {}, nuit_actif=False, matin_actif=False))
n.local.open = False
n.hub.fan.hottest = 50.0
n.hub.sauvegarde.pc_allume = lambda r: False
n._raw = dict(n._raw, cpu=74.0)          # la carte du Pi montre ce que le panneau va expliquer

# --- processus de la tour (ce que /proc montrerait) : débits en tics par seconde sur 4 cœurs (400 tics/s en tout)
ID_MC = "3f" * 32
n.collector.ids = {ID_MC: {"nom": "ydz-minecraft-minecraft-1", "app": "minecraft"}}
PROCS = {"812": ("java", 166, "0::/system.slice/docker-%s.scope" % ID_MC),
         "1290": ("chromium", 70, "0::/system.slice/ydz-kiosk.service"),
         "1324": ("chromium", 26, "0::/system.slice/ydz-kiosk.service"),
         "640": ("python3", 12, "0::/system.slice/ydzd.service"),
         "455": ("dockerd", 6, "0::/system.slice/docker.service"),
         "1188": ("labwc", 4, "0::/system.slice/ydz-kiosk.service"),
         "77": ("kworker/u8:2", 2, "0::/"),
         "530": ("avahi-daemon", 1, "0::/system.slice/avahi-daemon.service"),
         "901": ("containerd-shim", 0.6, "0::/system.slice/containerd.service")}
T0 = time.time()
def tics(rate):
    return int(5000 + rate * (time.time() - T0) * 1.0)
for pid, (nom, rate, cg) in PROCS.items():
    s.files["/proc/%s/stat" % pid] = (lambda nom=nom, rate=rate, pid=pid: "%s (%s) S 1 1 1 0 -1 4194304 1 0 0 0 %d %d 0 0 20 0 1 0 100 1 1\n" % (pid, nom, tics(rate * 0.8), tics(rate * 0.2)))
    s.files["/proc/%s/cgroup" % pid] = cg + "\n"
s.files["/proc/stat"] = lambda: "cpu  %d 0 %d %d 0 0 0 0 0 0\n" % (tics(250), tics(40), tics(110))

# --- sauvegarde : configurée, PC éteint depuis 8 jours, 10 contrôles
now = int(time.time())
J = 86400
ETAPES = list(sauvegarde.ETAPES_CONTROLE)
def controles(decalage):
    l = []
    for i in range(10):
        tt = now - decalage - i * 22 * 3600
        c = {"t": tt, "duree_s": 70 + (i * 37) % 50, "taille": 3480000 - i * 21000, "fichiers": 412 - i * 3, "resultat": "oui",
             "relu": ETAPES, "raison": None, "sauvegarde_t": tt - 95, "manuel": i == 4}
        if i == 3:
            c.update(resultat="impossible", relu=[], fichiers=None, duree_s=4, raison=sauvegarde.RAISONS["pc_injoignable"])
        if i == 6:
            c.update(resultat="non", relu=ETAPES[:2], fichiers=None, raison=sauvegarde.RAISONS["empreinte"])
        l.append(c)
    return list(reversed(l))
n.state.set("sauvegarde", dict(sauvegarde.DEFAUTS, actif=True, hote="192.168.1.23"))
n.hub.sauvegarde.reglages()
def normal():
    t8 = now - 8 * J - 5 * 3600
    n.state.set("sauvegarde_etat", {"dernier_ok": t8, "suivi_depuis": t8, "controles": controles(8 * J + 5 * 3600 - 95),
        "derniere": {"t": t8, "ok": True, "taille": 3480000, "erreur": None, "fichier": "ydz-forge-20261204-0400.tar.gz.enc",
                     "sha256": "0" * 64, "taille_envoi": 3480064, "verifiee": "oui", "verifiee_le": t8 + 95, "verif_raison": None}})
def plein():
    normal()
    e = dict(n.state.get("sauvegarde_etat"))
    e["derniere"] = {"t": now - 6 * J, "ok": False, "taille": 3480000, "erreur": "Le disque du PC est plein.", "fichier": None}
    e["pc_plein"] = {"depuis": now - 6 * J, "besoin": 52200000, "sonde_le": now - 2 * 3600, "libre": 12000000}
    n.state.set("sauvegarde_etat", e)
normal()
# --- mesure du débit repoussée (une sauvegarde occupait la tour)
n.hub.reseau.repousse = {"quoi": "controle", "raison": "une sauvegarde est en cours", "depuis": now - 1500, "t": now - 120,
                         "limite": now + J - 1500}
# --- une version de YDZ OS prête (4 Mo)
brut = b"PK" + b"\0" * (4 * 10**6 - 2)
open(majydz.DOSSIER + "/ydz-9.9.1.zip", "wb").write(brut)
json.dump({"version": "9.9.1", "taille": len(brut), "sha256": hashlib.sha256(brut).hexdigest(), "notes": ""}, open(majydz.DOSSIER + "/ydz-9.9.1.json", "w"))
n.hub.majydz._regler(releases=[{"version": "9.9.1", "nom": "Fiabilité", "fichier": "paquets/ydz-9.9.1.zip", "taille": len(brut),
                                "sha256": hashlib.sha256(brut).hexdigest(), "notes": "Sauvegardes et mises à jour plus sûres."}])
srv = serve(n, port, os.path.join(sys.argv[1], "ui"), host="127.0.0.1", tries=1)
import threading
def boucle():
    while True:
        try:
            n.hub.fan.hottest = 50.0
            if n.events.listeners:
                n.events.publish("etat", n.hub.snapshot(n.status()))
        except Exception as ex:
            print("boucle : %r" % ex, file=sys.stderr, flush=True)
        time.sleep(1)
threading.Thread(target=boucle, daemon=True).start()
print(json.dumps({"port": port, "ecran": s.files[auth.LocalToken.KIOSK_FILE].strip()}), flush=True)
for ligne in sys.stdin:
    c = ligne.strip()
    if c == "plein": plein()
    elif c == "normal": normal()
    elif c == "peu_de_place": s.vfs["/"] = (235 * 10**9, 90 * 10**6)
    elif c == "releves": print(json.dumps({"releves": n.processeur.releves}), flush=True); continue
    print(json.dumps({"ok": c}), flush=True)
srv.shutdown()
`;

const DEBORDE = (largeur) => ({
  large: document.documentElement.scrollWidth,
  deborde: [...document.querySelectorAll('main *, .dialogue *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > largeur + 1; })
    .map((e) => (e.className && typeof e.className === 'string' ? e.className.slice(0, 40) : e.tagName)).slice(0, 6),
});

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ydz-fiab62-'));
  fs.cpSync(SRC, path.join(tmp, 'src'), { recursive: true });
  fs.writeFileSync(path.join(tmp, 'service.py'), SERVICE);
  const service = spawn('python3', [path.join(tmp, 'service.py'), path.join(tmp, 'src'), tmp], { stdio: ['pipe', 'pipe', 'inherit'] });
  const lignes = readline.createInterface({ input: service.stdout });
  const attente = [];
  lignes.on('line', (l) => { const f = attente.shift(); if (f) f(JSON.parse(l)); });
  const ligne = () => new Promise((res, rej) => { attente.push(res); setTimeout(() => rej(new Error('le service simulé ne répond pas')), 30000); });
  const info = await ligne();
  const commande = async (c) => { service.stdin.write(c + '\n'); return ligne(); };
  const B = `http://127.0.0.1:${info.port}`;
  const ECRAN = { 'X-YDZ-Local': info.ecran, 'Content-Type': 'application/json' };
  await fetch(B + '/api/auth/pin', { method: 'POST', headers: ECRAN, body: JSON.stringify({ pin: PIN }) });
  const jeton = (await (await fetch(B + '/api/auth/connexion', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pin: PIN }) })).json()).jeton;
  const nav = await chromium.launch();
  const errs = [];
  const capture = async (p, nom, o = {}) => { if (CAPTURES) { fs.mkdirSync(CAPTURES, { recursive: true }); await p.screenshot({ path: path.join(CAPTURES, nom), ...o }); } };
  const contexte = async (o) => {
    const c = await nav.newContext(o);
    await c.addInitScript((j) => { try { localStorage.setItem('ydz_assistant', 'fait'); sessionStorage.setItem('ydz_jeton', j); } catch {} }, jeton);
    return c;
  };
  const TEL = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 };
  const PC = { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 };
  try {
    // ============================================================== 1. accueil (téléphone) : bandeau et « Processeur »
    let ctx = await contexte(TEL);
    let p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('accueil : ' + x.message));
    const demandes = [];
    p.on('request', (r) => { if (r.url().includes('/api/processus')) demandes.push(Date.now()); });
    await p.goto(`${B}/#/accueil`);
    await p.waitForSelector('[data-cle="bandeau-retard-sauvegarde"]', { timeout: 15000 }).catch(() => {});
    let r = await p.evaluate(() => { const b = document.querySelector('[data-cle="bandeau-retard-sauvegarde"]'); return { t: b?.innerText || '', href: b?.getAttribute('href'), haut: b ? b.getBoundingClientRect().top : -1 }; });
    let o = await p.evaluate(DEBORDE, 390);
    verifier('A1', /Aucune sauvegarde réussie depuis 8 jours/.test(r.t) && /allume ton PC/i.test(r.t) && r.href === '#/reglages/sauvegarde' && o.large <= 390 && !o.deborde.length,
      'accueil à 390 px : bandeau « aucune sauvegarde réussie depuis 8 jours », allume ton PC, lien vers Sauvegarde, rien ne déborde', JSON.stringify({ t: r.t, o }));
    await capture(p, 'accueil-bandeau-sauvegarde-telephone.png');
    const avant = demandes.length;
    await p.click('[data-cle="n-forge"] [data-action="processeur"]');
    await p.waitForSelector('[data-cle="pr-liste"] .pr-ligne', { timeout: 15000 }).catch(() => {});
    await pause(7200);
    r = await p.evaluate(() => ({ phrase: document.querySelector('[data-cle="pr-phrase"]')?.innerText || '', n: document.querySelectorAll('[data-cle="pr-liste"] .pr-ligne').length,
      premier: document.querySelector('[data-cle="pr-liste"] .pr-ligne .pr-nom b')?.innerText, conteneurs: document.querySelectorAll('[data-cle="pr-conteneurs"] .pr-ligne').length,
      fiche: !!document.querySelector('.dlg-processeur') }));
    o = await p.evaluate(DEBORDE, 390);
    const pendant = demandes.length - avant;
    verifier('P1', r.fiche && /C'est l'app « Minecraft » qui occupe le processeur/.test(r.phrase) && r.n === 8 && r.premier === 'java' && r.conteneurs === 1 && o.large <= 390 && !o.deborde.length,
      'toucher « Processeur » : panneau, phrase en clair (Minecraft), 8 programmes, part du conteneur, rien ne déborde à 390 px', JSON.stringify({ r, o }));
    await capture(p, 'processeur-telephone.png');
    await p.click('.dlg-processeur-boite [data-action="fermer"]');
    const fermeA = demandes.length;
    await pause(4500);
    verifier('P2', pendant >= 2 && pendant <= 4 && demandes.length === fermeA,
      'relu toutes les 3 s tant que le panneau est ouvert, plus rien une fois fermé', JSON.stringify({ pendant, apres: demandes.length - fermeA }));
    await ctx.close();
    // ============================================================== 2. PC : même panneau
    ctx = await contexte(PC);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('PC : ' + x.message));
    await p.goto(`${B}/#/accueil`);
    await p.waitForSelector('[data-cle="n-forge"] [data-action="processeur"]', { timeout: 15000 });
    await p.click('[data-cle="n-forge"] [data-action="processeur"]');
    await p.waitForSelector('[data-cle="pr-liste"] .pr-ligne', { timeout: 15000 }).catch(() => {});
    await pause(600);
    r = await p.evaluate(() => ({ n: document.querySelectorAll('[data-cle="pr-liste"] .pr-ligne').length, w: document.querySelector('.dlg-processeur-boite')?.getBoundingClientRect().width || 0,
      parts: [...document.querySelectorAll('.pr-parts li')].map((x) => x.innerText.replace(/\s+/g, ' ')) }));
    o = await p.evaluate(DEBORDE, 1440);
    verifier('P3', r.n === 8 && r.w > 400 && r.w <= 640 && r.parts.some((x) => /Écran de la tour/.test(x)) && r.parts.some((x) => /Service YDZ/.test(x)) && !o.deborde.length,
      'PC : panneau large de 640 px au plus, parts par origine (app, écran de la tour, service YDZ, système)', JSON.stringify(r));
    await capture(p, 'processeur-pc.png');
    // voyant « tout va bien » : halo composité (pas d'ombre animée)
    r = await p.evaluate(() => { const v = document.querySelector('.voyant.ok'); if (!v) return null; return { a: getComputedStyle(v).animationName, apres: getComputedStyle(v, '::after').animationName }; });
    verifier('P4', r && r.a === 'none' && r.apres === 'souffle-halo', 'voyant « tout va bien » : plus d\'ombre animée repeinte sans fin, un halo composité', JSON.stringify(r));
    await ctx.close();
    // anonyme : refusé
    const anon = await fetch(B + '/api/processus');
    verifier('P5', anon.status === 401, 'GET /api/processus sans session : 401', anon.status);

    // ============================================================== 3. panneau Sauvegarde (téléphone) : dégradé, comptes rendus
    await commande('plein');
    ctx = await contexte(TEL);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('sauvegarde : ' + x.message));
    await p.goto(`${B}/#/reglages/sauvegarde`);
    await p.waitForSelector('[data-cle="sv-controles"] .sv-cr', { timeout: 15000 }).catch(() => {});
    await pause(500);
    r = await p.evaluate(() => ({ dg: document.querySelector('[data-cle="sv-degrade"]')?.innerText || '', cr: document.querySelectorAll('[data-cle="sv-controles"] .sv-cr').length,
      raisons: [...document.querySelectorAll('.sv-cr-raison')].map((x) => x.innerText), seuils: [...document.querySelectorAll('[data-cle="sv-seuils"] button')].map((b) => b.innerText),
      actif: document.querySelector('[data-cle="sv-seuils"] button.actif')?.innerText }));
    o = await p.evaluate(DEBORDE, 390);
    verifier('S1', /Mode dégradé/.test(r.dg) && /disque du PC est plein/.test(r.dg) && /Libère de la place/.test(r.dg) && r.cr === 10
      && r.raisons.some((x) => /empreinte différente/.test(x)) && r.seuils.join('|') === '3 jours|7 jours|14 jours|30 jours|Jamais' && r.actif === '7 jours'
      && o.large <= 390 && !o.deborde.length,
      'panneau Sauvegarde à 390 px : état dégradé et quoi faire, 10 comptes rendus (raison en clair), seuil 7 jours, rien ne déborde', JSON.stringify({ ...r, o }));
    await capture(p, 'sauvegarde-degrade-telephone.png', { fullPage: true });
    await p.evaluate(() => document.querySelector('[data-cle="sv-controles"]')?.scrollIntoView({ block: 'start' }));
    await pause(300);
    await capture(p, 'sauvegarde-comptes-rendus-telephone.png');
    await p.evaluate(() => document.querySelector('[data-cle="sv-degrade"]')?.scrollIntoView({ block: 'start' }));
    await p.click('[data-cle="sv-seuils"] [data-j="14"]');
    await pause(700);
    const sv = await (await fetch(B + '/api/sauvegarde', { headers: { 'X-YDZ-Local': info.ecran } })).json();
    verifier('S2', sv.alerte_jours === 14 && Array.isArray(sv.controles) && sv.controles.length === 10 && !('mot_de_passe' in sv),
      'seuil réglé depuis le panneau (14 jours) ; GET /api/sauvegarde : comptes rendus, jamais le mot de passe', sv.alerte_jours);
    await ctx.close();
    await commande('normal');

    // ============================================================== 4. Données 4G : mesure repoussée
    ctx = await contexte(TEL);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('données : ' + x.message));
    await p.goto(`${B}/#/reglages/donnees`);
    await p.waitForSelector('[data-cle="dn-calme"]', { timeout: 15000 }).catch(() => {});
    r = await p.evaluate(() => ({ calme: document.querySelector('[data-cle="dn-calme"] [role="switch"]')?.getAttribute('aria-checked'), rp: document.querySelector('[data-cle="dn-repousse"]')?.innerText || '' }));
    o = await p.evaluate(DEBORDE, 390);
    verifier('C1', r.calme === 'true' && /La mesure attend : une sauvegarde est en cours/.test(r.rp) && o.large <= 390 && !o.deborde.length,
      'Données 4G : « seulement quand la tour est au calme » allumé, raison de la mesure repoussée affichée', JSON.stringify(r));
    const bloc = await p.$('[data-cle="dn-cadence"]');
    if (bloc && CAPTURES) await bloc.screenshot({ path: path.join(CAPTURES, 'donnees-debit-au-calme-telephone.png') });
    await ctx.close();

    // ============================================================== 5. mise à jour refusée faute de place
    await commande('peu_de_place');
    ctx = await contexte(TEL);
    p = await ctx.newPage();
    p.on('pageerror', (x) => errs.push('mise à jour : ' + x.message));
    await p.goto(`${B}/#/reglages/mises-a-jour`);
    await p.waitForSelector('[data-action="ydz-installer"]', { timeout: 15000 });
    await p.click('[data-action="ydz-installer"]');
    await p.waitForSelector('.dialogue [data-action="valider"]', { timeout: 8000 });
    await p.click('.dialogue [data-action="valider"]');
    await p.waitForSelector('.dlg-place', { timeout: 8000 }).catch(() => {});
    await pause(400);
    r = await p.evaluate(() => ({ t: document.querySelector('.dlg-place')?.innerText || '', lien: document.querySelector('.dlg-place a[href="#/stockage"]') !== null }));
    o = await p.evaluate(DEBORDE, 390);
    const chaine = fs.existsSync(path.join(tmp, 'maj', 'chaine.json'));
    verifier('M1', /Pas assez de place/.test(r.t) && /rien n'a été touché/i.test(r.t) && /À libérer/.test(r.t) && /Libère au moins/.test(r.t) && r.lien && !chaine && o.large <= 390 && !o.deborde.length,
      'Installer YDZ OS sans la place : dialogue clair (ce qu\'il faut, ce qu\'il y a, à libérer, lien vers Stockage), aucune installation lancée', JSON.stringify({ t: r.t.slice(0, 200), chaine }));
    await capture(p, 'maj-refus-place-telephone.png');
    await ctx.close();
    const rel = await commande('releves');
    verifier('Z2', rel.releves >= 3, 'les relevés de /proc ne viennent que des demandes du panneau', rel.releves);
  } finally {
    await nav.close();
    service.stdin.end();
    service.kill();
  }
  verifier('Z1', !errs.length, 'aucune erreur de page', errs.join(' | '));
  console.log(`\n${echecs.length} échec(s)`);
  process.exit(echecs.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });

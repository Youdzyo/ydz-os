"""Masquage de ce qui ne doit pas quitter la tour (1.0.66) : jetons, clés, mots de passe, adresses publiques, adresses MAC.

Utilisé par le journal du service (affiché sous code) et, en dernier filet, par le fichier de diagnostic (qui ne contient
déjà que des champs de sa liste blanche, voir sante.py). Un masquage par motifs n'est JAMAIS complet : un secret qui
ressemble à un mot ordinaire passe. C'est pour cela que le journal demande en plus le code PIN, et que le fichier de
diagnostic ne reprend aucune ligne de journal.
"""
import ipaddress
import re

M = "••••"
RE_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[@-_]")
RE_CONTROLE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")

# Mots qui annoncent un secret : la valeur qui suit « = », « : » ou un espace après « -- » est masquée.
MOTS = (r"(?:mot[ _-]?de[ _-]?passe|mdp|pass(?:word|wd|phrase)|secret|token|jeton|api[ _-]?key|private[ _-]?key|auth[ _-]?key|"
        r"authorization|credential[s]?|(?<![a-zà-ÿ])(?:pass|pwd|phrase|billet|cl[eé](?:[ _-][a-z]+)?|cookie|set-cookie|psk|pin|"
        r"code[ _-]?pin|signature|x-ydz-[a-z]+|sujet|topic))")
LIGNE_MAX = 1000                       # rien n'est cherché au-delà : le coût reste proportionnel à la longueur (A66-11)
MOTIFS = (
    (re.compile(r"-----BEGIN [^-]{0,40}-----.*", re.S), M),
    (re.compile(r"\bydzr_[A-Za-z0-9_-]+"), "ydzr_" + M),
    (re.compile(r"(?i)\b(bearer|basic|digest)\s+[A-Za-z0-9+/=._~-]{4,}"), r"\1 " + M),
    (re.compile(r"\b(?:tskey|sk|ghp|gho|ghs|github_pat|xox[abp]|glpat|AKIA)[-_A-Za-z0-9]{8,}"), M),
    (re.compile(r"(?i)\bbot\d{5,12}:[A-Za-z0-9_-]{20,}"), "bot" + M),
    (re.compile(r"(?i)((?:token|jeton|key|pass\w*|secret)%3D)[^\s&%]+"), r"\1" + M),
    # 1.0.67 (A67-09) : premier compte annoncé par une app, « password is X », empreintes htpasswd, sujet ntfy dans une adresse
    (re.compile(r"(?i)(\b(?:initial|default|generated|temporary|first)\s+(?:admin\w*|root|user|account|login|credentials?)\b[^\n:=]{0,40}[:=]\s*).+"), r"\1" + M),
    (re.compile(r"(?i)(\b(?:password|passwd|passphrase|mot de passe|mdp)\s+(?:is|est|set to|for [\w.@-]{1,40}(?: is)?)\s*[:=]?\s+).+"), r"\1" + M),
    (re.compile(r"\$(?:apr1|2[abxy]?|1|5|6|y|7|argon2(?:id?|d))\$[^\s:\"']+"), M),
    (re.compile(r"\{S?SHA(?:256|512)?\}[A-Za-z0-9+/=]+"), M),
    (re.compile(r"(?i)(\bntfy\.[a-z0-9.-]{2,40}(?::\d{1,5})?/)[A-Za-z0-9_-]+"), r"\1" + M),
    # 1.0.74 (A74-08) : le chemin d'une adresse de notification vaut mot de passe, quel que soit le serveur : ntfy ou gotify installés à la
    # maison, crochets (« webhooks »), et toute adresse qui suit de près le mot ntfy, webhook ou notification
    (re.compile(r"(?i)((?:\b|%2F)ntfy\.[a-z0-9.-]{2,40}(?::\d{1,5})?(?:/|%2F))[^\s\"'?&]+"), r"\1" + M),
    (re.compile(r"(?i)(\bhttps?://[^\s/]{0,80}(?:ntfy|gotify|hook|notif|push)[^\s/]{0,80}/)[^\s\"']+"), r"\1" + M),
    (re.compile(r"(?i)(\bhttps?://[^\s/]{1,120}/(?:api/)?(?:web)?hooks?/)[^\s\"']+"), r"\1" + M),
    (re.compile(r"(?i)(\b(?:ntfy|gotify|webhook|notification)s?\b[^\n]{0,80}?\bhttps?://[^\s/]{1,120}/)[^\s\"']+"), r"\1" + M),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{6,}(?:\.[A-Za-z0-9_-]*){0,2}"), M),                        # JWT
    (re.compile(r"(?i)\b(https?://[^\s/]*discord(?:app)?\.com/api/webhooks/)\S+"), r"\1" + M),
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]{1,12}://)[^\s/@]+@"), r"\1" + M + "@"),               # identifiants dans une adresse
    (re.compile(r"(?i)(\b[a-z][a-z0-9+.-]{1,12}://[^\s?#]+)\?\S+"), r"\1?" + M),                # paramètres d'une adresse
    (re.compile(r"\bydz-[a-z]{12,}\b"), "ydz-" + M),                                              # sujet ntfy tiré au hasard
    # mot de passe, phrase : la valeur peut contenir des espaces, on masque jusqu'à la fin de la ligne
    (re.compile(r"(?i)(\b(?:mot[ _-]?de[ _-]?passe|pass(?:word|wd|phrase)|phrase|psk)[\"']?\s*[=:]\s*).+"), r"\1" + M),
    # identifiants sans schéma (nom:secret@hôte), puis outils en ligne de commande
    (re.compile(r"(?<![\w.:@/-])([\w.+-]{1,64}):([^\s:@/]{1,128})@(?=[\w.-])"), r"\1:" + M + "@"),
    (re.compile(r"(?i)(\bsshpass\b[^\n]{0,40}?\s-p\s*)(\"[^\"]*\"?|'[^']*'?|\S+)"), r"\1" + M),
    (re.compile(r"(?i)(\bcurl\b[^\n]{0,200}?\s(?:-u|--user)[\s=]*)(\"[^\"]*\"?|'[^']*'?|\S+)"), r"\1" + M),
    (re.compile(r"(?i)(\b(?:password|passwd|passphrase|mdp)\s+)(\"[^\"]*\"?|'[^']*'?|\S+)"), r"\1" + M),
    (re.compile(r"(\b[A-Za-z][A-Za-z0-9_]{0,60}_(?:PW|PASS|PASSWORD|PASSWD|SECRET|TOKEN|KEY)\s*[=:]\s*)(\"[^\"]*\"?|'[^']*'?|\S+)", re.I),
     r"\1" + M),
    # valeur entre guillemets, puis valeur nue (jusqu'à la prochaine séparation)
    (re.compile(r"(?i)(\b[\w.-]{0,30}" + MOTS + r"[\w.-]{0,20}[\"']?\s*[=:]\s*)(\"[^\"]*\"?|'[^']*'?)"), r"\1" + M),
    (re.compile(r"(?i)(\b[\w.-]{0,30}" + MOTS + r"[\w.-]{0,20}[\"']?\s*[=:]\s*)(?!" + M + r")[^\s,;)}\]\"']+"), r"\1" + M),
    (re.compile(r"(?i)(--?[\w-]{0,20}" + MOTS + r"[\w-]{0,20}\s+)(?!" + M + r")\S+"), r"\1" + M),
)
RE_MAC = re.compile(r"(?i)(?<![0-9a-f:-])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![0-9a-f:-])")
RE_IP4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\d|\.\d)")
RE_VERSION_AVANT = re.compile(r"(?i)(?:\bydzd|\bydz[ _-]?os|\bversions?|\bpaquet|\bydz-)[ :«]{0,3}$")      # « YDZ OS 1.0.16.1 » : une version (A66-09)
RE_COURRIEL = re.compile(r"(?i)(?<![\w.+-])[\w.+-]{1,64}@[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63}){1,6}")
RE_TAILNET = re.compile(r"(?i)(?<![\w.-])(?:[a-z0-9-]{1,63}\.){1,5}ts\.net\b")
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
RE_IP6 = re.compile(r"(?i)(?<![0-9a-z:.])(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?:%\w+)?(?![0-9a-z:])")
# Longue suite sans espace mêlant lettres et chiffres (ou hexadécimale) : clé, jeton, empreinte, identifiant
RE_LONG = re.compile(r"(?<![A-Za-z0-9_+/=-])[A-Za-z0-9_+=-]{20,}(?![A-Za-z0-9_+=-])")
RE_BASE64 = re.compile(r"(?<![A-Za-z0-9+/=._-])[A-Za-z0-9+/]{40,}={0,2}(?![A-Za-z0-9+/=])")


def ip_publique(texte):
    try:
        ip = ipaddress.ip_address(texte.split("%")[0])
    except ValueError:
        return False
    v4 = getattr(ip, "ipv4_mapped", None)
    return (v4 or ip).is_global


def _ip(m):
    if "." in m.group(0) and ":" not in m.group(0):
        if RE_VERSION_AVANT.search(m.string[max(0, m.start() - 14):m.start()]):
            return m.group(0)
        try:
            if ipaddress.ip_address(m.group(0)) in TAILSCALE:
                return "[adresse Tailscale]"
        except ValueError:
            pass
    return "[adresse publique]" if ip_publique(m.group(0)) else m.group(0)


def _long(m):
    v = m.group(0)
    return M if re.search(r"\d", v) and re.search(r"[A-Za-z]", v) else v


def masquer(texte):
    """`texte` sans caractère de contrôle, les secrets reconnaissables remplacés par « •••• »."""
    t = "\n".join(l[:LIGNE_MAX] for l in str(texte or "")[:64 * LIGNE_MAX].split("\n")[:400])
    t = RE_CONTROLE.sub(" ", RE_ANSI.sub("", t))
    for rx, par in MOTIFS:
        t = rx.sub(par, t)
    t = RE_TAILNET.sub("[nom Tailscale]", RE_COURRIEL.sub("[adresse courriel]", t))
    t = RE_MAC.sub("[adresse MAC]", t)
    t = RE_IP4.sub(_ip, t)
    t = RE_IP6.sub(_ip, t)
    t = RE_BASE64.sub(M, t)
    return RE_LONG.sub(_long, t)


def propre(texte, n=300):
    """Texte court affichable (nom, phrase) : sans caractère de contrôle, une ligne, `n` caractères au plus."""
    return RE_CONTROLE.sub("", RE_ANSI.sub("", str(texte or ""))).replace("\n", " ").replace("\t", " ").strip()[:n]

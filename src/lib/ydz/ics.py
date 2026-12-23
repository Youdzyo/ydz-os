"""Export des rappels en fichier .ics (1.0.69), à importer dans un calendrier (RFC 5545). Rien ne part sur le réseau.

Y vont : les rappels et rendez-vous actifs, les réveils qui se répètent, les anniversaires. Pas les minuteurs, ni un réveil d'une
seule fois, ni ce qui est en pause ou passé. Heures « flottantes » (sans fuseau) : 7 h reste 7 h.
Chaque nom passe par `texte` : contrôles retirés, barre oblique inverse, point-virgule, virgule et saut de ligne échappés ; les
lignes sont ensuite pliées à 75 octets. Un nom ne peut donc ni finir sa propriété, ni en ouvrir une autre.
"""
import datetime as _dt
import re
import time

from .horloge import JOURS
from .quotidien import jour_local, prochaine_fete, titre_fete, tombe_le

NOM = "ydz-rappels.ics"
BYDAY = dict(zip(JOURS, ("MO", "TU", "WE", "TH", "FR", "SA", "SU")))
RE_CTRL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029]")
HORIZON_J = 800                            # recherche de la première échéance (un 29 février peut être loin : `prochaine_fete`)


def texte(v):
    """Une valeur TEXT (RFC 5545, 3.3.11)."""
    t = RE_CTRL.sub("", str(v).replace("\r\n", "\n").replace("\r", "\n"))
    t = t.encode("utf-8", "ignore").decode("utf-8")
    return t.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def plier(ligne):
    """Une ligne de contenu, coupée à 75 octets (3.1), jamais au milieu d'un caractère."""
    out, cur, n = [], [], 0
    for c in ligne:
        k = len(c.encode("utf-8"))
        if n + k > 75:
            out.append("".join(cur))
            cur, n = [" "], 1
        cur.append(c)
        n += k
    out.append("".join(cur))
    return "\r\n".join(out)


def _titre(r):
    """« Anniversaire de Léa », « Anniversaire d'Alice » ; ni l'âge, ni l'année de naissance (A69-16) : le fichier se partage."""
    nom = r["nom"]
    if titre_fete(r, nom) == nom:
        return nom
    return "Anniversaire %s%s" % ("d'" if nom[:1].lower() in tuple("aeiouyàâäéèêëîïôöùûüœæ") else "de ", nom)


def _quand(j, heure):
    return "%s%02d%02dT%s00" % (j.year, j.month, j.day, heure.replace(":", ""))


def _repetition(r):
    f = r["frequence"]
    if f == "jour":
        return "FREQ=DAILY"
    if f in ("semaine", "2semaines"):
        return "FREQ=WEEKLY;%sWKST=MO;BYDAY=%s" % ("INTERVAL=2;" if f == "2semaines" else "", ",".join(BYDAY[j] for j in r["jours"]))
    if f == "mois":
        n = r["jour_mois"]                 # le 31 : le dernier jour des mois plus courts, comme sur la tour
        return "FREQ=MONTHLY;BYMONTHDAY=%s" % (n if n <= 28 else ",".join(map(str, range(28, n + 1))) + ";BYSETPOS=-1")
    return None


def _evenement(uid, tampon, debut, resume, rrule=None, duree="PT15M", alarmes=("PT0S",)):
    l = ["BEGIN:VEVENT", "UID:%s@ydz-os" % uid, "DTSTAMP:%s" % tampon, debut, "SUMMARY:%s" % texte(resume), "TRANSP:TRANSPARENT"]
    if duree:
        l.append("DURATION:%s" % duree)
    if rrule:
        l.append("RRULE:%s" % rrule)
    for a in alarmes:
        l += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:%s" % texte(resume), "TRIGGER:%s" % a, "END:VALARM"]
    return l + ["END:VEVENT"]


def composer(rappels, reveils, now):
    """Le contenu du fichier. `rappels` : Quotidien._lire()["rappels"] ; `reveils` : Horloge.status()["reveils"]."""
    tampon = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    auj = jour_local(now)
    hm = time.strftime("%H:%M", time.localtime(now))
    l = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//YDZ OS//Rappels//FR", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
         "X-WR-CALNAME:%s" % texte("Rappels de la tour")]
    for r in rappels:
        if not r["actif"]:
            continue
        if r["frequence"] == "annee":
            j = prochaine_fete(r, auj)
            regle = "FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=-1" if (r["mois"], r["jour"]) == (2, 29) else \
                "FREQ=YEARLY;BYMONTH=%d;BYMONTHDAY=%d" % (r["mois"], r["jour"])
            h, m = int(r["heure"][:2]), int(r["heure"][3:])
            alarmes = ["PT%dH%dM" % (h, m)] + (["-PT%dM" % (r["avance"] * 1440 - h * 60 - m)] if r["avance"] else [])
            l += _evenement(r["id"], tampon, "DTSTART;VALUE=DATE:%s" % _quand(j, "00:00")[:8], _titre(r), regle, "P1D", alarmes)
            continue
        j = next((d for d in (auj + _dt.timedelta(days=k) for k in range(HORIZON_J)) if tombe_le(r, d)
                  and (d > auj or r["heure"] > hm)), None)
        if j is not None:
            l += _evenement(r["id"], tampon, "DTSTART:%s" % _quand(j, r["heure"]), r["nom"] or "Rappel", _repetition(r))
    for r in reveils:
        if r["actif"] and r["jours"]:
            j = next(d for d in (auj + _dt.timedelta(days=k) for k in range(8)) if JOURS[d.weekday()] in r["jours"]
                     and (d > auj or r["heure"] > hm))
            l += _evenement(r["id"], tampon, "DTSTART:%s" % _quand(j, r["heure"]), "Réveil : %s" % r["nom"] if r["nom"] else "Réveil",
                            "FREQ=WEEKLY;WKST=MO;BYDAY=%s" % ",".join(BYDAY[x] for x in r["jours"]), "PT5M")
    l.append("END:VCALENDAR")
    return ("\r\n".join(plier(x) for x in l) + "\r\n").encode("utf-8")


def fichier(hub):
    with hub.quotidien.lock:
        rappels = hub.quotidien._lire()["rappels"]
    return composer(rappels, hub.horloge.status()["reveils"], hub.sys.now())

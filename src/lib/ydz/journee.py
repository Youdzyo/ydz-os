"""Ce que l'état envoyé toutes les 2 secondes dit de la page « Quotidien » (1.0.69, A69-13) : des compteurs et une révision par bloc.

Les listes (articles, dates, réglages, sept jours de météo) n'y sont jamais : une page les lit une fois sur la route du bloc, puis
seulement quand la révision change. Une révision est l'empreinte (CRC-32) de ce que la route répond : rien à tenir à jour, et elle
reste juste après un redémarrage du démon. Ce n'est pas une protection : juste « quelque chose a changé ».

  courses   GET /api/courses       restants, total
  dates     GET /api/quotidien     (les révisions ne regardent que les dates ; les rappels sont déjà dans l'état)
  pomodoro  GET /api/pomodoro      fin de la phase en cours (elle suit l'heure de la tour)
  ciel      GET /api/ciel          soleil, lune, alertes, luminosité, météo sur 7 jours
  soir      GET /api/resume-soir
"""
import json
import zlib


def empreinte(d):
    return "%08x" % zlib.crc32(json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace"))


def avec_revision(d, stable=None):
    """La réponse d'une route, avec sa révision. `stable` : ce qui compte, si une partie bouge toute seule."""
    return dict(d, revision=empreinte(d if stable is None else stable))


def courses(hub):
    return avec_revision(hub.courses.status())


def dates(hub):
    return avec_revision({"anniversaires": hub.quotidien.dates()})


def pomodoro(hub):
    s = hub.pomodoro.status()
    return avec_revision(s, {k: v for k, v in s.items() if k != "fin"})      # l'état porte la fin, qui suit l'horloge


def ciel(hub):
    """B69-01 : l'heure du relevé (toutes les 15 min) ne compte pas : la page la lit dans l'état, qui la porte déjà."""
    s = hub.ciel.status()
    return avec_revision(s, dict(s, meteo=s["meteo"] and {k: v for k, v in s["meteo"].items() if k != "maj"}))


def soir(hub):
    return avec_revision(hub.resume_soir.status())


def etat(hub):
    c, p = courses(hub), pomodoro(hub)
    return {"courses": {"r": c["revision"], "restants": c["restants"], "total": len(c["articles"])},
            "dates": {"r": dates(hub)["revision"]}, "pomodoro": {"r": p["revision"], "fin": p["fin"]},
            "ciel": {"r": ciel(hub)["revision"]}, "soir": {"r": soir(hub)["revision"]}}

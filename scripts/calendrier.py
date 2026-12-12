"""Dates du scrutin et période de réserve sur les sondages.

La loi interdit de publier ou diffuser un nouveau sondage électoral la veille et le jour de
chaque tour. Pendant ces deux jours, le site ne récupère aucun nouveau sondage et affiche un
bandeau d'information.

Dates fixées en Conseil des ministres le 1er juillet 2026 (décret de convocation à paraître) :
https://lcp.fr/actualites/presidentielle-2027-les-dates-du-premier-et-du-second-tour-fixees-438582
"""

from datetime import date, timedelta

TOURS = {
    "premier tour": date(2027, 4, 18),
    "second tour": date(2027, 5, 2),
}
SOURCE_DATES = "https://lcp.fr/actualites/presidentielle-2027-les-dates-du-premier-et-du-second-tour-fixees-438582"


def periode_de_reserve(jour: date | None = None):
    """Renvoie le nom du tour si `jour` est la veille ou le jour d'un tour, sinon None."""
    jour = jour or date.today()
    for nom, d in TOURS.items():
        if d - timedelta(days=1) <= jour <= d:
            return nom
    return None


def prochain_tour(jour: date | None = None):
    """(nom, date) du prochain tour à venir, ou None après l'élection."""
    jour = jour or date.today()
    for nom, d in TOURS.items():
        if d >= jour:
            return nom, d
    return None

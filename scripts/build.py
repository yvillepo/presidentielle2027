"""Génère le site statique dans site/ à partir de data/sondages.json et data/candidats.json."""

import json
import re
import shutil
import unicodedata
from datetime import date
from html import escape
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
SITE = RACINE / "site"
STATIQUE = RACINE / "statique"

FENETRE_MOYENNE = 30   # jours pris en compte pour la moyenne des sondages
HISTORIQUE_GRAPHE = 365  # jours affichés sur le graphique
SEUIL_GRAPHE = 2.0     # % minimum (moyenne actuelle) pour avoir une courbe

PARTIS = {
    "LO": ("Lutte ouvrière", "#8b0000"),
    "NPA": ("Nouveau Parti anticapitaliste", "#a30000"),
    "LFI": ("La France insoumise", "#cc2443"),
    "PCF": ("Parti communiste français", "#dd0000"),
    "PS": ("Parti socialiste", "#ff8080"),
    "PP": ("Place publique", "#e8547e"),
    "LE": ("Les Écologistes", "#00a651"),
    "RE": ("Renaissance", "#ffb400"),
    "HOR": ("Horizons", "#2f7dd1"),
    "MoDem": ("Mouvement démocrate", "#ff9900"),
    "LFH": ("La France humaniste", "#7e57c2"),
    "LR": ("Les Républicains", "#0066cc"),
    "NE": ("Nouvelle Énergie", "#00a0b0"),
    "DLF": ("Debout la France", "#8040c0"),
    "RN": ("Rassemblement national", "#0d2a5c"),
    "REC": ("Reconquête", "#404040"),
}
COULEUR_DEFAUT = "#888888"

MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
           "août", "septembre", "octobre", "novembre", "décembre"]
MOIS_COURTS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.",
               "août", "sept.", "oct.", "nov.", "déc."]


def slug(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


def date_fr(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MOIS_FR[d.month - 1]} {d.year}"


def nombre_fr(x: float) -> str:
    return f"{x:.1f}".replace(".", ",").replace(",0", "")


def couleur(parti: str) -> str:
    return PARTIS.get(parti, ("", COULEUR_DEFAUT))[1]


# --------------------------------------------------------------------------
# Calculs
# --------------------------------------------------------------------------

def jour(iso: str) -> int:
    return date.fromisoformat(iso).toordinal()


def moyenne_au(sondages, nom: str, fin: int, fenetre: int = FENETRE_MOYENNE):
    """Moyenne des scores d'un candidat (1re hypothèse de chaque sondage) sur la fenêtre."""
    valeurs = [s["hypotheses"][0][nom] for s in sondages
               if fin - fenetre < jour(s["date"]) <= fin and nom in s["hypotheses"][0]]
    return sum(valeurs) / len(valeurs) if valeurs else None


# --------------------------------------------------------------------------
# Graphique SVG
# --------------------------------------------------------------------------

def graphique(sondages, candidats, largeur=900, hauteur=420, noms=None):
    marge_g, marge_d, marge_h, marge_b = 40, 150, 15, 30
    fin = jour(sondages[0]["date"])
    debut = fin - HISTORIQUE_GRAPHE
    visibles = [s for s in sondages if jour(s["date"]) >= debut]
    if noms is None:
        noms = [c["nom"] for c in candidats
                if (moyenne_au(sondages, c["nom"], fin) or 0) >= SEUIL_GRAPHE]
    parti = {c["nom"]: c["parti"] for c in candidats}

    vmax = max([s["hypotheses"][0].get(n, 0) for s in visibles for n in noms] + [10])
    ymax = (int(vmax / 5) + 1) * 5
    l_utile, h_utile = largeur - marge_g - marge_d, hauteur - marge_h - marge_b

    def X(j):
        return marge_g + (j - debut) / (fin - debut) * l_utile

    def Y(v):
        return marge_h + h_utile - v / ymax * h_utile

    svg = [f'<svg viewBox="0 0 {largeur} {hauteur}" class="graphe" role="img" '
           f'aria-label="Évolution des intentions de vote au premier tour">']
    for v in range(0, ymax + 1, 5):
        svg.append(f'<line x1="{marge_g}" x2="{largeur - marge_d}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" class="grille"/>'
                   f'<text x="{marge_g - 6}" y="{Y(v) + 4:.1f}" class="axe" text-anchor="end">{v}%</text>')
    # repères de mois
    d = date.fromordinal(debut).replace(day=1)
    while d.toordinal() <= fin:
        if d.toordinal() >= debut:
            x = X(d.toordinal())
            etiquette = MOIS_COURTS[d.month - 1] + (f" {d.year}" if d.month == 1 else "")
            svg.append(f'<text x="{x:.1f}" y="{hauteur - 8}" class="axe" text-anchor="middle">{etiquette}</text>')
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)

    etiquettes = []
    for nom in noms:
        c = couleur(parti.get(nom, ""))
        points = [(jour(s["date"]), s["hypotheses"][0][nom]) for s in visibles if nom in s["hypotheses"][0]]
        for j, v in points:
            svg.append(f'<circle cx="{X(j):.1f}" cy="{Y(v):.1f}" r="2.5" fill="{c}" opacity=".3"/>')
        jours = sorted({j for j, _ in points})
        ligne = []
        for j in jours:
            m = moyenne_au(sondages, nom, j)
            if m is not None:
                ligne.append(f"{X(j):.1f},{Y(m):.1f}")
        if len(ligne) > 1:
            svg.append(f'<polyline points="{" ".join(ligne)}" fill="none" stroke="{c}" stroke-width="2.5"/>')
        actuelle = moyenne_au(sondages, nom, fin)
        if actuelle is not None:
            etiquettes.append([Y(actuelle), nom, actuelle, c])

    # écarter les étiquettes qui se chevauchent
    etiquettes.sort()
    for i in range(1, len(etiquettes)):
        etiquettes[i][0] = max(etiquettes[i][0], etiquettes[i - 1][0] + 14)
    bas = hauteur - marge_b - 4
    if etiquettes and etiquettes[-1][0] > bas:  # remonter si ça déborde en bas
        etiquettes[-1][0] = bas
        for i in range(len(etiquettes) - 2, -1, -1):
            etiquettes[i][0] = min(etiquettes[i][0], etiquettes[i + 1][0] - 14)
    for y, nom, v, c in etiquettes:
        svg.append(f'<text x="{largeur - marge_d + 8}" y="{y + 4:.1f}" class="etiquette" fill="{c}">'
                   f'{escape(nom)} {nombre_fr(v)}%</text>')
    svg.append("</svg>")
    return "\n".join(svg)


def barres(scores, parti):
    """Barres horizontales triées : [(nom, valeur)]."""
    vmax = max([v for _, v in scores] + [1])
    lignes = []
    for nom, v in scores:
        lignes.append(
            f'<div class="barre"><span class="nom"><a href="candidats/{slug(nom)}.html">{escape(nom)}</a></span>'
            f'<span class="piste"><span class="rempli" style="width:{v / vmax * 100:.1f}%;'
            f'background:{couleur(parti.get(nom, ""))}"></span></span>'
            f'<span class="valeur">{nombre_fr(v)}%</span></div>')
    return "\n".join(lignes)


# --------------------------------------------------------------------------
# Gabarit commun
# --------------------------------------------------------------------------

def page(titre, contenu, meta, profondeur=0):
    racine = "../" * profondeur
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(titre)} · Présidentielle 2027</title>
<link rel="stylesheet" href="{racine}style.css">
</head>
<body>
<header>
  <a class="logo" href="{racine}index.html">Présidentielle <strong>2027</strong></a>
  <nav>
    <a href="{racine}index.html">Accueil</a>
    <a href="{racine}candidats.html">Candidats</a>
    <a href="{racine}sondages.html">Sondages</a>
    <a href="{racine}programmes.html">Programmes</a>
    <a href="{racine}methodologie.html">Méthode</a>
  </nav>
</header>
<main>
{contenu}
</main>
<footer>
  <p>Mis à jour le {date_fr(meta["mise_a_jour"])}. Site indépendant, sans affiliation politique.</p>
  <p>Données : <a href="https://fr.wikipedia.org/wiki/{escape(meta["source"].replace(" ", "_"))}">Wikipédia</a>
  (licence <a href="https://creativecommons.org/licenses/by-sa/4.0/deed.fr">CC BY-SA 4.0</a>).
  Les sondages sont des estimations à un instant donné, pas des prédictions.</p>
</footer>
</body>
</html>
"""


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

def page_accueil(sondages, candidats, meta):
    fin = jour(sondages[0]["date"])
    parti = {c["nom"]: c["parti"] for c in candidats}
    moyennes = [(c["nom"], moyenne_au(sondages, c["nom"], fin)) for c in candidats]
    moyennes = sorted([(n, m) for n, m in moyennes if m is not None], key=lambda x: -x[1])
    n_recents = sum(1 for s in sondages if jour(s["date"]) > fin - FENETRE_MOYENNE)
    dernier = sondages[0]
    dernier_scores = sorted(dernier["hypotheses"][0].items(), key=lambda x: -x[1])

    contenu = f"""
<section class="intro">
  <h1>Élection présidentielle 2027</h1>
  <p>Candidats, sondages et programmes, mis à jour automatiquement chaque jour.</p>
</section>

<section class="carte">
  <h2>Moyenne des sondages <small>premier tour</small></h2>
  <p class="note">Moyenne des {n_recents} sondages publiés sur les {FENETRE_MOYENNE} derniers jours
  (hypothèse principale de chaque sondage). <a href="methodologie.html">Méthode</a></p>
  {barres(moyennes, parti)}
</section>

<section class="carte">
  <h2>Évolution sur un an</h2>
  {graphique(sondages, candidats)}
  <p><a href="sondages.html">Voir tous les sondages →</a></p>
</section>

<section class="carte">
  <h2>Dernier sondage publié</h2>
  <p class="note">{escape(dernier["institut"])}{" pour " + escape(dernier["commanditaire"]) if dernier["commanditaire"] else ""},
  terrain du {escape(dernier["date_texte"])}, {dernier["echantillon"] or "?"} personnes interrogées.</p>
  {barres(dernier_scores, parti)}
</section>
"""
    return page("Accueil", contenu, meta)


def page_sondages(sondages, candidats, meta):
    noms = sorted({n for s in sondages[:40] for n in s["hypotheses"][0]},
                  key=lambda n: -(moyenne_au(sondages, n, jour(sondages[0]["date"])) or 0))
    entete = "".join(f"<th>{escape(n)}</th>" for n in noms)
    lignes = []
    for s in sondages:
        h = s["hypotheses"][0]
        cases = "".join(f"<td>{nombre_fr(h[n]) if n in h else '–'}</td>" for n in noms)
        autres = f' <span class="badge">+{len(s["hypotheses"]) - 1} hyp.</span>' if len(s["hypotheses"]) > 1 else ""
        lignes.append(
            f'<tr><td class="gauche"><strong>{escape(s["institut"])}</strong>{autres}<br>'
            f'<small>{escape(s["commanditaire"])}</small></td>'
            f'<td class="gauche">{escape(s["date_texte"])}</td>'
            f'<td>{s["echantillon"] or "?"}</td>{cases}</tr>')

    contenu = f"""
<h1>Sondages du premier tour</h1>
<section class="carte">
  {graphique(sondages, candidats)}
  <p class="note">Points : sondages individuels. Courbes : moyenne glissante sur {FENETRE_MOYENNE} jours.</p>
</section>

<section class="carte">
  <h2>Tous les sondages ({len(sondages)})</h2>
  <p class="note">Hypothèse principale de chaque sondage, en %. Beaucoup de sondages testent plusieurs
  hypothèses (« +n hyp. ») avec des listes de candidats différentes : voir la source pour le détail.</p>
  <div class="tableau-defilant">
  <table>
    <thead><tr><th class="gauche">Institut</th><th class="gauche">Terrain</th><th>Échantillon</th>{entete}</tr></thead>
    <tbody>
    {"".join(lignes[:150])}
    </tbody>
  </table>
  </div>
</section>

<section class="carte avertissement">
  <h2>À savoir</h2>
  <p>Un sondage n'est pas une prédiction. Chaque sondage a une marge d'erreur, de l'ordre de 2 à 3 points
  pour un échantillon d'environ 1 000 personnes. La notice complète de chaque sondage (méthode, marge
  d'erreur, questions posées) est consultable auprès de la
  <a href="https://www.commission-des-sondages.fr/">Commission des sondages</a>.</p>
</section>
"""
    return page("Sondages", contenu, meta)


def page_candidats(sondages, candidats, meta):
    fin = jour(sondages[0]["date"])
    cartes = []
    for c in sorted(candidats, key=lambda c: c["nom"]):  # ordre alphabétique : neutralité
        nom_complet = c.get("titre_wiki") or c["nom"]
        m = moyenne_au(sondages, c["nom"], fin)
        photo = f'<img src="{escape(c["photo"])}" alt="" loading="lazy">' if c.get("photo") else '<div class="sans-photo"></div>'
        cartes.append(f"""
<a class="candidat" href="candidats/{slug(c['nom'])}.html" style="--couleur:{couleur(c['parti'])}">
  {photo}
  <span class="nom">{escape(nom_complet)}</span>
  <span class="parti">{escape(PARTIS.get(c['parti'], (c['parti'],))[0])}</span>
  <span class="moyenne">{nombre_fr(m) + " %" if m is not None else "pas de sondage récent"}</span>
</a>""")
    contenu = f"""
<h1>Les candidats</h1>
<p class="note">Personnalités testées dans les sondages des trois derniers mois, par ordre alphabétique.
Toutes ne sont pas officiellement candidates : la liste officielle sera publiée par le Conseil
constitutionnel après la validation des parrainages.</p>
<div class="grille-candidats">{"".join(cartes)}</div>
"""
    return page("Candidats", contenu, meta)


def domaine(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).split("/")[0]


def liste_propositions(propositions):
    items = []
    for p in propositions:
        date_txt = f", {escape(p['date'])}" if p.get("date") else ""
        items.append(f'<li>{escape(p["texte"])} <a class="source" href="{escape(p["source_url"])}" '
                     f'title="{escape(p.get("source_titre", ""))}">{escape(domaine(p["source_url"]))}{date_txt}</a></li>')
    return f'<ul class="propositions">{"".join(items)}</ul>'


AVERTISSEMENT_IA = ("Résumé rédigé par une IA (Claude) à partir des pages citées, qui sont toutes vérifiées "
                    "comme réellement consultées. Une IA peut se tromper : vérifiez toujours la source.")


def section_programme(fiche):
    if not fiche:
        return """<section class="carte">
  <h2>Programme</h2>
  <p class="note">Le résumé des propositions de cette personnalité n'est pas encore disponible.</p>
</section>"""
    blocs, vides = [], []
    for theme, props in fiche["themes"].items():
        if props:
            blocs.append(f"<h3>{escape(theme)}</h3>{liste_propositions(props)}")
        else:
            vides.append(theme)
    officiel = (f'<p><a href="{escape(fiche["programme_officiel_url"])}">Programme officiel →</a></p>'
                if fiche.get("programme_officiel_url") else "")
    statut = ""
    if fiche.get("statut", "inconnu") != "inconnu":
        libelle = {"candidat déclaré": "candidature déclarée", "a renoncé": "candidature retirée"}.get(fiche["statut"], fiche["statut"])
        statut = (f'<p class="statut">Statut : <strong>{escape(libelle)}</strong> '
                  f'(<a href="{escape(fiche["statut_source_url"])}">source</a>)</p>')
    if fiche.get("note"):
        statut += f'<p class="note-statut">{escape(fiche["note"])}</p>'
    sans = (f'<p class="note">Aucune proposition sourcée trouvée pour : {escape(", ".join(vides))}.</p>'
            if vides else "")
    return f"""<section class="carte">
  <h2>Propositions par thème</h2>
  {statut}{officiel}
  {"".join(blocs) or '<p>Aucune proposition sourcée trouvée pour le moment.</p>'}
  {sans}
  <p class="note avertissement-ia">{AVERTISSEMENT_IA} Mis à jour le {date_fr(fiche["mis_a_jour"])}.</p>
</section>"""


def page_programmes(candidats, programmes, meta):
    tries = sorted(candidats, key=lambda c: c["nom"])  # ordre alphabétique : neutralité
    disponibles = [c for c in tries if c["nom"] in programmes]
    if not disponibles:
        contenu = """<h1>Programmes</h1>
<section class="carte"><p>Les résumés des programmes ne sont pas encore disponibles.</p></section>"""
        return page("Programmes", contenu, meta)
    themes = list(programmes[disponibles[0]["nom"]]["themes"])
    sections = []
    for i, theme in enumerate(themes):
        lignes = []
        for c in disponibles:
            props = programmes[c["nom"]]["themes"].get(theme, [])
            corps = liste_propositions(props) if props else '<p class="note">Aucune proposition sourcée trouvée.</p>'
            lignes.append(f'<div class="ligne-programme" style="--couleur:{couleur(c["parti"])}">'
                          f'<h3><a href="candidats/{slug(c["nom"])}.html">{escape(c.get("titre_wiki") or c["nom"])}</a></h3>'
                          f'{corps}</div>')
        sections.append(f'<details class="carte theme"{" open" if i == 0 else ""}>'
                        f'<summary><h2>{escape(theme)}</h2></summary>{"".join(lignes)}</details>')
    manquants = [c.get("titre_wiki") or c["nom"] for c in tries if c["nom"] not in programmes]
    note_manquants = (f'<p class="note">Résumés pas encore disponibles : {escape(", ".join(manquants))}.</p>'
                      if manquants else "")
    contenu = f"""
<h1>Programmes par thème</h1>
<p class="note">Les propositions de chaque personnalité, thème par thème, par ordre alphabétique.
Cliquez sur un thème pour l'ouvrir.</p>
{note_manquants}
{"".join(sections)}
<p class="note avertissement-ia">{AVERTISSEMENT_IA}</p>
"""
    return page("Programmes", contenu, meta)


def page_candidat(c, sondages, candidats, meta, fiche=None):
    fin = jour(sondages[0]["date"])
    nom_complet = c.get("titre_wiki") or c["nom"]
    nom_parti = PARTIS.get(c["parti"], (c["parti"],))[0]
    m = moyenne_au(sondages, c["nom"], fin)
    photo = f'<img class="portrait" src="{escape(c["photo"])}" alt="{escape(nom_complet)}">' if c.get("photo") else ""
    source_wiki = f'<a href="{escape(c["url_wiki"])}">Wikipédia</a>' if c.get("url_wiki") else "Wikipédia"
    contenu = f"""
<section class="fiche" style="--couleur:{couleur(c['parti'])}">
  {photo}
  <div>
    <h1>{escape(nom_complet)}</h1>
    <p class="parti">{escape(nom_parti)} ({escape(c['parti'])})</p>
    <p class="chiffre">{nombre_fr(m) + " %" if m is not None else "–"}
      <small>moyenne des sondages sur {FENETRE_MOYENNE} jours</small></p>
  </div>
</section>

<section class="carte">
  <h2>Présentation</h2>
  <p>{escape(c.get("resume") or "Présentation à venir.")}</p>
  <p class="note">Source : {source_wiki} (CC BY-SA 4.0).</p>
</section>

<section class="carte">
  <h2>Dans les sondages</h2>
  {graphique(sondages, candidats, noms=[c["nom"]], largeur=700, hauteur=280)}
</section>

{section_programme(fiche)}
"""
    return page(nom_complet, contenu, meta, profondeur=1)


def page_methodologie(meta):
    contenu = f"""
<h1>Méthode</h1>
<section class="carte">
  <h2>D'où viennent les données ?</h2>
  <p>Chaque jour, un script récupère la
  <a href="https://fr.wikipedia.org/wiki/{escape(meta["source"].replace(" ", "_"))}">liste des sondages sur Wikipédia</a>,
  qui recense les sondages publiés par les instituts (Ifop, Elabe, Harris Interactive, OpinionWay,
  Odoxa, Toluna…). Les présentations des candidats viennent aussi de Wikipédia.</p>
  <p>Aucun chiffre n'est produit par une intelligence artificielle.</p>
</section>
<section class="carte">
  <h2>Comment les programmes sont-ils résumés ?</h2>
  <p>Une IA (Claude, d'Anthropic) cherche sur le web les propositions de chaque personnalité : programme
  officiel, site de campagne, entretiens, discours. Elle les classe par thème en phrases courtes et neutres,
  avec la page d'où vient chaque proposition.</p>
  <p>Chaque proposition est vérifiée : elle doit figurer sur une page réellement lue (presse nationale ou site
  officiel du candidat), et la page est citée. Les sites de synthèse non officiels ne sont pas utilisés. Quand un
  article ne peut pas être lu, ses informations ne sont pas reprises. Les mêmes consignes s'appliquent à tous
  les candidats, et une fiche peut donc être plus courte qu'une autre si moins d'informations vérifiables existent.</p>
  <p>Une IA peut malgré tout mal résumer une page : en cas de doute, la source fait foi.</p>
</section>
<section class="carte">
  <h2>Comment la moyenne est-elle calculée ?</h2>
  <p>Pour chaque candidat, on fait la moyenne simple de ses scores dans l'hypothèse principale
  (la première listée) de chaque sondage publié sur les {FENETRE_MOYENNE} derniers jours. Les sondages
  où le candidat n'est pas testé ne comptent pas. Les scores « moins de 1 % » sont comptés 0,5 %.</p>
  <p>Cette méthode est volontairement simple : elle ne pondère ni par la taille de l'échantillon,
  ni par l'institut.</p>
</section>
<section class="carte">
  <h2>Neutralité</h2>
  <p>Tous les candidats sont présentés de la même manière, dans l'ordre alphabétique sur la page des
  candidats. Le site n'exprime aucune préférence politique.</p>
</section>
"""
    return page("Méthode", contenu, meta)


def main():
    sd = json.loads((DATA / "sondages.json").read_text("utf-8"))
    cd = json.loads((DATA / "candidats.json").read_text("utf-8"))
    sondages, candidats, meta = sd["sondages"], cd["candidats"], sd["meta"]
    fichier_prog = DATA / "programmes.json"
    programmes = json.loads(fichier_prog.read_text("utf-8"))["candidats"] if fichier_prog.exists() else {}

    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "candidats").mkdir(parents=True)
    shutil.copy(STATIQUE / "style.css", SITE / "style.css")

    (SITE / "index.html").write_text(page_accueil(sondages, candidats, meta), "utf-8")
    (SITE / "sondages.html").write_text(page_sondages(sondages, candidats, meta), "utf-8")
    (SITE / "candidats.html").write_text(page_candidats(sondages, candidats, meta), "utf-8")
    (SITE / "methodologie.html").write_text(page_methodologie(meta), "utf-8")
    (SITE / "programmes.html").write_text(page_programmes(candidats, programmes, meta), "utf-8")
    for c in candidats:
        (SITE / "candidats" / f"{slug(c['nom'])}.html").write_text(
            page_candidat(c, sondages, candidats, meta, programmes.get(c["nom"])), "utf-8")
    print(f"Site généré dans {SITE} ({len(candidats)} fiches candidats).")


if __name__ == "__main__":
    main()

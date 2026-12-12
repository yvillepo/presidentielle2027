"""Récupère les sondages du 1er tour et les fiches des candidats depuis Wikipédia.

Sorties :
  data/sondages.json  : un objet par sondage (institut, date, échantillon, hypothèses)
  data/candidats.json : nom, parti, lien Wikipédia, résumé et photo de chaque candidat

Bibliothèque standard uniquement (pas de pip install nécessaire).
"""

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

from calendrier import periode_de_reserve

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"

PAGE_SONDAGES = "Liste de sondages sur l'élection présidentielle française de 2027"
API = "https://fr.wikipedia.org/w/api.php"
API_RESUME = "https://fr.wikipedia.org/api/rest_v1/page/summary/"
USER_AGENT = "presidentielle2027-site/0.1 (projet personnel)"

MOIS = {
    "janvier": 1, "janv": 1, "février": 2, "fevrier": 2, "févr": 2, "fév": 2,
    "mars": 3, "avril": 4, "avr": 4, "mai": 5, "juin": 6, "juillet": 7, "juil": 7,
    "août": 8, "aout": 8, "septembre": 9, "sept": 9, "octobre": 10, "oct": 10,
    "novembre": 11, "nov": 11, "décembre": 12, "decembre": 12, "déc": 12, "dec": 12,
}


def telecharger(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as rep:
        return rep.read()


def html_page(titre: str) -> str:
    params = urllib.parse.urlencode({
        "action": "parse", "page": titre, "prop": "text",
        "format": "json", "formatversion": 2,
    })
    return json.loads(telecharger(f"{API}?{params}"))["parse"]["text"]


# --------------------------------------------------------------------------
# Lecture des tableaux HTML
# --------------------------------------------------------------------------

class Cellule:
    def __init__(self, entete: bool, rowspan: int, colspan: int):
        self.entete = entete
        self.rowspan = rowspan
        self.colspan = colspan
        self.texte = ""
        self.lien = None  # premier lien interne /wiki/...


class LecteurTableaux(HTMLParser):
    """Extrait les tableaux de la page, avec le titre de section (h2/h3) où ils se trouvent."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tableaux = []      # [{"h2", "h3", "lignes": [[Cellule]]}]
        self.h2 = self.h3 = ""
        self._titre = None      # "h2"/"h3" pendant la lecture d'un titre
        self._texte_titre = ""
        self._profondeur = 0    # tableaux imbriqués
        self._cellule = None
        self._ignorer = 0       # <sup>, <style> : notes et CSS à ignorer

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("h2", "h3"):
            self._titre, self._texte_titre = tag, ""
        elif tag in ("sup", "style", "script"):
            self._ignorer += 1
        elif tag == "table":
            self._profondeur += 1
            if self._profondeur == 1:
                self.tableaux.append({"h2": self.h2, "h3": self.h3, "lignes": []})
        elif self._profondeur == 1 and tag == "tr":
            self.tableaux[-1]["lignes"].append([])
        elif self._profondeur == 1 and tag in ("td", "th"):
            def nombre(cle):
                m = re.match(r"\d+", a.get(cle) or "1")
                return int(m.group()) if m else 1
            self._cellule = Cellule(tag == "th", nombre("rowspan"), nombre("colspan"))
            if self.tableaux[-1]["lignes"]:
                self.tableaux[-1]["lignes"][-1].append(self._cellule)
        elif tag == "br" and self._cellule is not None:
            self._cellule.texte += " "
        elif tag == "a" and self._cellule is not None and self._cellule.lien is None:
            href = a.get("href") or ""
            if href.startswith("/wiki/") and ":" not in href[6:]:
                self._cellule.lien = urllib.parse.unquote(href[6:])

    def handle_endtag(self, tag):
        if tag == self._titre:
            texte = re.sub(r"\s+", " ", self._texte_titre).strip()
            if tag == "h2":
                self.h2, self.h3 = texte, ""
            else:
                self.h3 = texte
            self._titre = None
        elif tag in ("sup", "style", "script"):
            self._ignorer = max(0, self._ignorer - 1)
        elif tag == "table":
            self._profondeur -= 1
        elif tag in ("td", "th") and self._profondeur == 1:
            self._cellule = None

    def handle_data(self, data):
        if self._ignorer:
            return
        if self._titre:
            self._texte_titre += data
        elif self._cellule is not None:
            self._cellule.texte += data


def nettoyer(texte: str) -> str:
    return re.sub(r"\s+", " ", unescape(texte).replace("\xa0", " ")).strip()


def en_grille(lignes):
    """Développe les rowspan/colspan : renvoie des lignes de (Cellule, est_origine)."""
    grille, en_cours = [], {}  # en_cours : colonne -> [cellule, lignes restantes]
    for ligne in lignes:
        if not ligne:
            continue
        sortie, col, cellules = [], 0, list(ligne)
        while cellules or any(c >= col for c in en_cours):
            if col in en_cours:
                cell, reste = en_cours[col]
                sortie.append((cell, False))
                if reste <= 1:
                    del en_cours[col]
                else:
                    en_cours[col][1] = reste - 1
                col += 1
                continue
            if not cellules:
                col += 1
                if col > 200:
                    break
                continue
            cell = cellules.pop(0)
            for i in range(cell.colspan):
                sortie.append((cell, i == 0))
                if cell.rowspan > 1:
                    en_cours[col] = [cell, cell.rowspan - 1]
                col += 1
        grille.append(sortie)
    return grille


# --------------------------------------------------------------------------
# Interprétation des sondages
# --------------------------------------------------------------------------

def lire_date(texte: str, annee: int):
    """'28 novembre-2 décembre' -> date de fin de terrain (2 décembre)."""
    t = texte.lower()
    jours = re.findall(r"(\d{1,2})(?:er)?\b", t)
    mois = [MOIS[m] for m in re.findall(r"[a-zéûô]+", t) if m in MOIS]
    if not jours or not mois:
        return None
    try:
        return date(annee, mois[-1], int(jours[-1])).isoformat()
    except ValueError:
        return None


def lire_score(texte: str):
    t = texte.replace(",", ".").replace(" ", "")
    if t.startswith("<"):
        return 0.5  # "<1 %" : on retient 0,5 pour les calculs
    m = re.match(r"^\d+(\.\d+)?", t)
    return float(m.group()) if m else None


def lire_entete_candidat(texte: str):
    """'Mélenchon (LFI)' -> ('Mélenchon', 'LFI')."""
    m = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", texte)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return texte.strip(), ""


def extraire_sondages(html: str):
    lecteur = LecteurTableaux()
    lecteur.feed(html)
    sondages, candidats = [], {}

    for tab in lecteur.tableaux:
        if "premier tour" not in tab["h2"].lower():
            continue
        m = re.match(r"Année (\d{4})", tab["h3"])
        if not m:
            continue
        annee = int(m.group(1))
        colonnes, sondage = None, None

        for ligne in en_grille(tab["lignes"]):
            cellules = [(nettoyer(c.texte), c, origine) for c, origine in ligne]
            if not any(t for t, _, _ in cellules):
                continue  # ligne de couleurs des partis

            # Ligne d'en-tête : elle (re)définit les colonnes
            if sum(c.entete for _, c, _ in cellules) > len(cellules) / 2:
                noms = [t for t, _, _ in cellules]
                if "Date" not in noms:
                    colonnes = None
                    continue
                colonnes = {"date": noms.index("Date"), "candidats": {}}
                for i, (t, c, _) in enumerate(cellules):
                    if t.startswith(("Sondeur", "Institut")):
                        colonnes["sondeur"] = i
                    elif t.startswith("Échantillon"):
                        colonnes["echantillon"] = i
                    elif i > colonnes["date"] and t and not t.startswith(("Autres", "Échantillon")):
                        nom, parti = lire_entete_candidat(t)
                        colonnes["candidats"][i] = nom
                        candidats.setdefault(nom, {"nom": nom, "parti": parti, "wiki": c.lien})
                continue
            if not colonnes or "sondeur" not in colonnes:
                continue

            i_sondeur = colonnes["sondeur"]
            if i_sondeur >= len(cellules):
                continue
            texte_sondeur, _, nouveau = cellules[i_sondeur]
            if nouveau:  # premier rang d'un nouveau sondage
                institut, _, commanditaire = texte_sondeur.partition(" pour ")
                texte_date = cellules[colonnes["date"]][0]
                ech = re.sub(r"\D", "", cellules[colonnes.get("echantillon", 0)][0]) if "echantillon" in colonnes else ""
                sondage = {
                    "institut": institut.strip(),
                    "commanditaire": commanditaire.strip(),
                    "date_texte": f"{texte_date} {annee}",
                    "date": lire_date(texte_date, annee),
                    "echantillon": int(ech) if ech else None,
                    "hypotheses": [],
                }
                sondages.append(sondage)
            if sondage is None:
                continue

            scores = {}
            for i, nom in colonnes["candidats"].items():
                if i < len(cellules):
                    s = lire_score(cellules[i][0])
                    if s is not None:
                        scores[nom] = s
            if scores:
                sondage["hypotheses"].append(scores)

    # Un même sondage peut être listé une fois par média commanditaire : on fusionne les doublons
    uniques = {}
    for s in sondages:
        if not (s["date"] and s["hypotheses"]):
            continue
        cle = (s["institut"], s["date"], json.dumps(s["hypotheses"][0], sort_keys=True))
        if cle in uniques:
            dejà = uniques[cle]
            if s["commanditaire"] and s["commanditaire"] not in dejà["commanditaire"]:
                dejà["commanditaire"] = f'{dejà["commanditaire"]}, {s["commanditaire"]}'.strip(", ")
        else:
            uniques[cle] = s
    sondages = sorted(uniques.values(), key=lambda s: s["date"], reverse=True)
    return sondages, candidats


# --------------------------------------------------------------------------
# Fiches candidats (résumé Wikipédia)
# --------------------------------------------------------------------------

def fiche_wikipedia(titre: str):
    try:
        url = API_RESUME + urllib.parse.quote(titre.replace(" ", "_"), safe="")
        d = json.loads(telecharger(url))
    except Exception as e:  # une fiche manquante ne doit pas bloquer la mise à jour
        print(f"  ! fiche introuvable pour {titre} : {e}", file=sys.stderr)
        return {}
    return {
        "titre_wiki": d.get("title"),
        "description": d.get("description", ""),
        "resume": d.get("extract", ""),
        "photo": (d.get("thumbnail") or {}).get("source"),
        "url_wiki": (d.get("content_urls") or {}).get("desktop", {}).get("page"),
    }


def main():
    DATA.mkdir(exist_ok=True)
    tour = periode_de_reserve()
    if tour:
        # Loi du 19 juillet 1977 : aucun nouveau sondage la veille et le jour du scrutin.
        print(f"Période de réserve ({tour}) : aucun nouveau sondage récupéré, données inchangées.")
        return
    print("Téléchargement de la page des sondages…")
    sondages, candidats = extraire_sondages(html_page(PAGE_SONDAGES))
    if not sondages:
        sys.exit("Aucun sondage trouvé : la structure de la page Wikipédia a peut-être changé.")
    print(f"  {len(sondages)} sondages, du {sondages[-1]['date']} au {sondages[0]['date']}")

    # Candidats testés dans les sondages des 90 derniers jours
    recents = sondages[0]["date"]
    limite = date.fromisoformat(recents).toordinal() - 90
    actifs = {nom for s in sondages if date.fromisoformat(s["date"]).toordinal() >= limite
              for h in s["hypotheses"] for nom in h}

    print(f"Fiches Wikipédia de {len(actifs)} candidats…")
    fiches = []
    for nom in sorted(actifs):
        c = dict(candidats[nom])
        if c.get("wiki"):
            c.update(fiche_wikipedia(c["wiki"]))
            time.sleep(0.2)  # rester poli avec l'API
        fiches.append(c)

    meta = {"mise_a_jour": date.today().isoformat(), "source": PAGE_SONDAGES}
    (DATA / "sondages.json").write_text(
        json.dumps({"meta": meta, "sondages": sondages}, ensure_ascii=False, indent=1), "utf-8")
    (DATA / "candidats.json").write_text(
        json.dumps({"meta": meta, "candidats": fiches}, ensure_ascii=False, indent=1), "utf-8")
    print("Données enregistrées dans data/.")


if __name__ == "__main__":
    main()

"""Résume les propositions de chaque candidat par thème, avec Claude et la recherche web.

Règle de base : chaque proposition doit citer une page que Claude a réellement consultée
pendant sa recherche. Les propositions dont la source n'est pas dans les résultats de
recherche sont supprimées avant l'enregistrement.

Pour limiter le coût, seuls les candidats dont le résumé date de plus de --age jours sont
mis à jour, et au plus --max par lancement (les plus anciens d'abord).

  python3 scripts/programmes.py                      # 2 candidats au plus
  python3 scripts/programmes.py --max 20 --age 0     # tout le monde, tout de suite
  python3 scripts/programmes.py --candidat Lisnard   # un seul candidat

Identifiants : variable ANTHROPIC_API_KEY (ou `ant auth login` en local).
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import anthropic

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
FICHIER = DATA / "programmes.json"

MODELE = "claude-opus-5-5"

THEMES = [
    "Économie et emploi",
    "Pouvoir d'achat et fiscalité",
    "Retraites et protection sociale",
    "Santé",
    "Éducation et jeunesse",
    "Écologie et énergie",
    "Sécurité et justice",
    "Immigration",
    "Europe et international",
    "Institutions et démocratie",
]

SYSTEME = f"""Tu prépares, pour un site d'information neutre sur l'élection présidentielle française de 2027, \
la fiche des propositions d'une personnalité politique.

Méthode :
- Cherche sur le web les positions et propositions que cette personne a exprimées elle-même : programme officiel, \
site de campagne, entretiens, discours, tribunes. Privilégie le site officiel et la presse nationale reconnue.
- Si un programme officiel pour 2027 existe, lis-le en priorité.
- Ne retiens que des positions clairement attribuées à cette personne. N'attribue jamais la ligne d'un parti \
à la personne si elle ne l'a pas reprise elle-même. Préfère les déclarations récentes (2025 et après).

Règles de rédaction (le site doit traiter tous les candidats de la même façon) :
- Une proposition = une phrase factuelle et neutre, 200 caractères au plus, qui commence par un verbe \
(« Propose de… », « Veut… », « S'oppose à… »).
- Aucun jugement, aucun adjectif valorisant ou péjoratif, aucune comparaison avec d'autres candidats.
- 0 à 4 propositions par thème, les plus importantes. Si tu n'as rien trouvé de sourcé sur un thème, \
laisse la liste vide : ne déduis rien.
- Chaque proposition cite l'URL exacte de la page où tu l'as lue (une page obtenue par ta recherche), \
le titre de cette page et sa date (AAAA-MM-JJ, AAAA-MM, ou "" si inconnue).

Thèmes : {", ".join(THEMES)}.

Quand ta recherche est terminée, appelle l'outil enregistrer_programme une seule fois avec le résultat."""

PROPOSITION = {
    "type": "object",
    "properties": {
        "texte": {"type": "string"},
        "source_url": {"type": "string"},
        "source_titre": {"type": "string"},
        "date": {"type": "string"},
    },
    "required": ["texte", "source_url", "source_titre", "date"],
    "additionalProperties": False,
}

OUTIL_ENREGISTRER = {
    "name": "enregistrer_programme",
    "description": "Enregistre la fiche des propositions du candidat, une fois la recherche terminée.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "statut": {
                "type": "string",
                "enum": ["candidat déclaré", "candidature envisagée", "a renoncé", "inconnu"],
                "description": "Situation vis-à-vis de la présidentielle 2027, d'après les sources les plus récentes.",
            },
            "statut_source_url": {"type": "string", "description": "Page qui justifie le statut, ou \"\"."},
            "programme_officiel_url": {"type": "string", "description": "URL du programme officiel 2027, ou \"\"."},
            "themes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "theme": {"type": "string", "enum": THEMES},
                        "propositions": {"type": "array", "items": PROPOSITION},
                    },
                    "required": ["theme", "propositions"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["statut", "statut_source_url", "programme_officiel_url", "themes"],
        "additionalProperties": False,
    },
}

OUTILS = [
    {"type": "web_search_20260318", "name": "web_search", "max_uses": 8,
     "user_location": {"type": "approximate", "country": "FR"}},
    {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 4},
    OUTIL_ENREGISTRER,
]


# --------------------------------------------------------------------------
# Vérification des sources
# --------------------------------------------------------------------------

def normaliser(url: str) -> str:
    """Compare les URL sans le protocole, le www, le fragment, les paramètres de pistage ni le / final."""
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return ""
    hote = p.netloc.lower().removeprefix("www.")
    requete = urlencode([(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "xtor"))])
    return urlunsplit(("", hote, p.path.rstrip("/"), requete, ""))


def sources_consultees(blocs) -> set[str]:
    """URL des pages renvoyées par la recherche web et des pages lues."""
    urls = set()
    for b in blocs:
        if b.type == "web_search_tool_result" and isinstance(b.content, list):
            urls.update(normaliser(r.url) for r in b.content if getattr(r, "url", None))
        elif b.type == "web_fetch_tool_result" and getattr(b.content, "url", None):
            urls.add(normaliser(b.content.url))
    return urls


def filtrer(fiche: dict, consultees: set[str]):
    """Retire toute proposition dont la source n'a pas été consultée. Renvoie (fiche, nb_retirees)."""
    retirees = 0
    themes = {t: [] for t in THEMES}
    for bloc in fiche["themes"]:
        for p in bloc["propositions"]:
            if normaliser(p["source_url"]) in consultees and p["texte"].strip():
                themes[bloc["theme"]].append(p)
            else:
                retirees += 1
    for cle in ("statut_source_url", "programme_officiel_url"):
        if fiche[cle] and normaliser(fiche[cle]) not in consultees:
            fiche[cle] = ""
    if not fiche["statut_source_url"]:
        fiche["statut"] = "inconnu"
    return {**fiche, "themes": themes}, retirees


# --------------------------------------------------------------------------
# Appel à Claude
# --------------------------------------------------------------------------

class Compteur:
    def __init__(self):
        self.entree = self.sortie = self.recherches = 0

    def ajouter(self, usage):
        self.entree += (usage.input_tokens or 0) + (usage.cache_creation_input_tokens or 0) \
            + (usage.cache_read_input_tokens or 0)
        self.sortie += usage.output_tokens or 0
        if usage.server_tool_use:
            self.recherches += usage.server_tool_use.web_search_requests or 0

    def cout(self) -> float:
        # Estimation : 4 $ / M jetons en entrée, 20 $ / M en sortie, 10 $ / 1000 recherches
        return self.entree * 4e-6 + self.sortie * 20e-6 + self.recherches * 0.01


def rechercher(client, candidat: dict, compteur: Compteur):
    nom = candidat.get("titre_wiki") or candidat["nom"]
    messages = [{"role": "user", "content":
                 f"Personnalité : {nom} ({candidat.get('parti', '')}).\n"
                 f"Date du jour : {date.today().isoformat()}.\n"
                 "Prépare sa fiche de propositions pour la présidentielle 2027."}]
    tous_les_blocs, conteneur, relance = [], None, False

    for _ in range(12):  # garde-fou : nombre maximum d'allers-retours
        options = {"container": conteneur} if conteneur else {}
        rep = client.beta.messages.create(
            model=MODELE,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "high"},
            system=SYSTEME,
            tools=OUTILS,
            messages=messages,
            **options,
        )
        compteur.ajouter(rep.usage)
        tous_les_blocs.extend(rep.content)
        if getattr(rep, "container", None):
            conteneur = rep.container.id

        if rep.stop_reason == "refusal":
            raise RuntimeError("Claude a refusé la demande")
        if rep.stop_reason == "pause_turn":  # recherche longue : on relance tel quel
            messages.append({"role": "assistant", "content": rep.content})
            continue

        appel = next((b for b in rep.content
                      if b.type == "tool_use" and b.name == "enregistrer_programme"), None)
        if appel:
            return appel.input, sources_consultees(tous_les_blocs)
        if rep.stop_reason == "max_tokens" or relance:
            break
        # Claude a répondu en texte : on lui demande une fois d'enregistrer le résultat
        messages.append({"role": "assistant", "content": rep.content})
        messages.append({"role": "user", "content": "Appelle maintenant l'outil enregistrer_programme avec ta fiche."})
        relance = True
    raise RuntimeError("aucune fiche enregistrée")


# --------------------------------------------------------------------------

def main():
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--max", type=int, default=2, help="nombre maximum de candidats à mettre à jour")
    args.add_argument("--age", type=int, default=7, help="âge minimum (en jours) d'un résumé à refaire")
    args.add_argument("--candidat", help="nom d'un candidat précis (ex. Lisnard)")
    a = args.parse_args()

    candidats = json.loads((DATA / "candidats.json").read_text("utf-8"))["candidats"]
    base = json.loads(FICHIER.read_text("utf-8")) if FICHIER.exists() else {"candidats": {}}
    fiches = base["candidats"]

    if a.candidat:
        choix = [c for c in candidats if c["nom"].lower() == a.candidat.lower()]
        if not choix:
            sys.exit(f"Candidat inconnu : {a.candidat}")
    else:
        aujourd_hui = date.today().toordinal()
        def age(c):
            d = fiches.get(c["nom"], {}).get("mis_a_jour")
            return aujourd_hui - date.fromisoformat(d).toordinal() if d else 10**6
        choix = sorted([c for c in candidats if age(c) >= a.age], key=age, reverse=True)[:a.max]

    if not choix:
        print("Tous les résumés sont à jour.")
        return

    client = anthropic.Anthropic()
    compteur = Compteur()
    for c in choix:
        print(f"→ {c['nom']}…", flush=True)
        try:
            brut, consultees = rechercher(client, c, compteur)
        except anthropic.AuthenticationError:
            sys.exit("Clé API refusée : vérifiez ANTHROPIC_API_KEY.")
        except TypeError as e:  # le SDK lève TypeError quand aucun identifiant n'est trouvé
            if "authentication" in str(e):
                sys.exit("Aucun identifiant Anthropic : lancez `ant auth login` ou définissez ANTHROPIC_API_KEY.")
            raise
        except (anthropic.APIError, RuntimeError) as e:
            print(f"  ! échec : {e}", file=sys.stderr)
            continue
        fiche, retirees = filtrer(brut, consultees)
        n = sum(len(v) for v in fiche["themes"].values())
        print(f"  {n} propositions gardées, {retirees} retirées (source non consultée), statut : {fiche['statut']}")
        fiches[c["nom"]] = {**fiche, "mis_a_jour": date.today().isoformat(), "modele": MODELE}
        # enregistrer après chaque candidat : rien n'est perdu si la suite échoue
        FICHIER.write_text(json.dumps(base, ensure_ascii=False, indent=1), "utf-8")

    print(f"Coût estimé : {compteur.cout():.2f} $ "
          f"({compteur.entree} jetons en entrée, {compteur.sortie} en sortie, {compteur.recherches} recherches)")


if __name__ == "__main__":
    main()

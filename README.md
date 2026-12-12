# Présidentielle 2027

Site statique sur l'élection présidentielle française de 2027 : candidats, sondages du premier tour
et, à terme, résumés des programmes. Il se met à jour automatiquement chaque jour.

## Lancer le projet

Python 3.10 ou plus récent, sans aucune dépendance à installer.

```bash
python3 scripts/fetch.py   # télécharge les sondages et les fiches candidats -> data/
python3 scripts/build.py   # génère le site -> site/
open site/index.html       # (Windows : start site\index.html)
```

## Organisation

| Dossier | Rôle |
|---|---|
| `scripts/fetch.py` | Lit les tableaux de la page Wikipédia des sondages et les résumés des candidats |
| `scripts/programmes.py` | Résume les propositions de chaque candidat par thème avec Claude (recherche web, sources vérifiées) |
| `scripts/calendrier.py` | Dates des deux tours et période de réserve (pas de nouveau sondage la veille et le jour du vote) |
| `scripts/build.py` | Calcule les moyennes, dessine les graphiques (SVG) et écrit les pages HTML |
| `statique/style.css` | Style du site (thème clair et sombre automatique) |
| `data/` | Données téléchargées (JSON) |
| `.github/workflows/` | Mise à jour quotidienne et publication sur GitHub Pages |

## Résumés des programmes (IA)

```bash
pip install -r requirements.txt
ant auth login                 # ou : export ANTHROPIC_API_KEY=...
python3 scripts/programmes.py  # met à jour les 2 fiches les plus anciennes (plus de 7 jours)
```

Claude cherche les propositions de chaque candidat sur le web et doit citer une page pour chacune.
Le script supprime toute proposition dont la page citée ne fait pas partie des résultats réellement
consultés. Le coût estimé de chaque lancement est affiché à la fin.

Sur GitHub, ajoutez la clé dans **Settings → Secrets and variables → Actions** sous le nom
`ANTHROPIC_API_KEY` : la tâche quotidienne mettra alors à jour 2 candidats par jour.

## Principes

- **Aucun chiffre n'est produit par une IA.** Les sondages viennent de données sourcées ; l'IA ne fait que résumer des textes.
- **Neutralité** : même présentation pour chaque candidat, ordre alphabétique sur la page des candidats.
- **Période de réserve** : la veille et le jour de chaque tour (17-18 avril et 1er-2 mai 2027), aucun nouveau sondage n'est récupéré, comme l'exige la loi.
- **Sources citées** : Wikipédia (CC BY-SA 4.0), avec un renvoi vers la Commission des sondages.

## Prochaines étapes

- [x] Résumés des programmes par thème, avec une source vérifiée pour chaque point
- [ ] Résumé quotidien de l'actualité de la campagne
- [ ] Sondages du second tour
- [ ] Statut des candidatures (pressenti, déclaré, officiel)

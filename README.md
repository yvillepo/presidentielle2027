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
| `scripts/build.py` | Calcule les moyennes, dessine les graphiques (SVG) et écrit les pages HTML |
| `statique/style.css` | Style du site (thème clair et sombre automatique) |
| `data/` | Données téléchargées (JSON) |
| `.github/workflows/` | Mise à jour quotidienne et publication sur GitHub Pages |

## Principes

- **Aucun chiffre n'est produit par une IA.** Les sondages viennent de données sourcées.
- **Neutralité** : même présentation pour chaque candidat, ordre alphabétique sur la page des candidats.
- **Sources citées** : Wikipédia (CC BY-SA 4.0), avec un renvoi vers la Commission des sondages.

## Prochaines étapes

- [ ] Résumés des programmes par thème, générés par IA à partir des programmes officiels, avec source pour chaque point
- [ ] Résumé quotidien de l'actualité de la campagne
- [ ] Sondages du second tour
- [ ] Statut des candidatures (pressenti, déclaré, officiel)

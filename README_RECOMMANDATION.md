# Recommandation personnalisée et rendu scolaire

## Ce qui est implémenté

- **Explorer** : critères explicites, filtrage strict et classement par popularité du catalogue.
- **Mes goûts** : trois films distincts, profil de contenu, jusqu’à cinq nouvelles propositions expliquées.
- Un notebook à exécuter dans `notebooks/02_recommandation_personnalisee.ipynb` : méthode initiale, améliorations et comparaison.

Le moteur est local, utilise la bibliothèque standard Python et ouvre le catalogue final en lecture seule. Les dépendances pandas et Matplotlib servent au notebook, pas au serveur.

## Calcul du score

L’index contient seulement les **10 000 films**. Les séries conservent leur place dans Explorer.

Chaque film possède quatre blocs : genres (45 %), mots-clés (35 %), réalisateurs (10 %) et les dix premiers acteurs au générique (10 %). Les mots-clés et personnes utilisent leurs identifiants TMDB afin d’éviter les confusions de noms. Le moteur conserve les noms pour expliquer les résultats.

Pour les mots-clés et personnes : `IDF = 1 + log((1 + N) / (1 + df))`, où `N` est le nombre de films et `df` le nombre de films qui possèdent la caractéristique. Les genres sont binaires. Chaque bloc est normalisé en norme L2 et multiplié par la racine de son poids ; le vecteur complet est ensuite normalisé. Les blocs absents restent absents. Aucun synopsis ni classification d’ambiance estimée ne participe à cette version.

Le profil est la moyenne des vecteurs des films aimés, normalisée. La **similarité cosinus** d’un candidat est le produit scalaire de ce profil et du vecteur unitaire du candidat.

La qualité pondérée est `Q = (vR + 500C)/(v + 500)` : `R` est la note sur 10, `v` le nombre de votes, `C` la moyenne des notes des films ayant au moins 100 votes. Le score de base vaut `0,9 × similarité + 0,1 × Q/10`.

Les candidats doivent avoir une note renseignée, au moins 100 votes, au moins un genre en commun avec l’un des films aimés et être différents des références. Pour limiter la répétition, le moteur choisit cinq films dans les 100 premiers avec une sélection gloutonne : `0,85 × score − 0,15 × proximité maximale avec les films déjà retenus`.

Ces pondérations sont des choix initiaux explicites, pas des valeurs optimisées sur un historique utilisateur. La proximité affichée décrit des métadonnées communes ; ce n’est pas une probabilité que le film plaise. Les raisons proviennent des caractéristiques partagées. Elles peuvent reprendre les mots-clés anglais de TMDB.

## Méthodes comparables dans Python

```python
from plateforme import CatalogueRepository
from plateforme.discovery import DiscoveryService
from plateforme.recommendation import RecommendationEngine

moteur = RecommendationEngine(DiscoveryService(CatalogueRepository()))

# Référence du sujet : trois films les mieux notés, 100 votes minimum.
reference = moteur.recommend(["movie:157336"], method="baseline", limit=3)

# Personnalisation à partir de trois films.
resultat = moteur.recommend(["movie:157336", "movie:27205", "movie:329865"])
for film in resultat["items"]:
    print(film["titre"], film["reasons"])
```

Méthodes : `baseline` (note brute, une référence), `weighted_rating` (qualité pondérée), `genre` (Jaccard moyen des genres), `content` (profil enrichi), `popularity` (rang du catalogue). `limit`, `min_votes` et `diversify` permettent les expériences. Toutes les méthodes utilisent la même population admissible pour un même ensemble de références et un même seuil ; la diversité n’est appliquée qu’à `content`.

## Ouvrir et réexécuter le notebook

```powershell
uv sync --locked --group notebook
```

Dans VS Code, ouvrir `notebooks/02_recommandation_personnalisee.ipynb`, choisir le noyau `.venv`, puis **Tout exécuter**. Les sorties sont générées localement ; elles sont retirées de la version Git conformément aux règles de contribution. Pour réexécuter en terminal :

```powershell
uv run --locked --group notebook python -m nbconvert --to notebook --execute --inplace --ExecutePreprocessor.timeout=180 notebooks/02_recommandation_personnalisee.ipynb
```

Le script `scripts/generer_notebook_recommandation.py` régénère la version source du notebook et efface ses sorties ; ne le lancer que pour reconstruire sa structure, puis réexécuter le notebook.

| Consigne | Réalisation |
|---|---|
| Méthode initiale | Une référence, genres communs, exclusion par ID, au moins 100 votes, trois meilleures notes ; vérification indépendante par SQL |
| Piste 3 | Note moyenne pondérée par les votes, comparaison des classements |
| Piste 4 | Similarité de Jaccard par genres, comparaison avant/après |
| Piste 11 | Profil commun aux trois films et recommandations par contenu |
| Piste 12 | Comparaison popularité / genres / contenu, même population admissible pour chaque profil |
| Pistes 1 et 2 | Nombre de résultats et seuil de votes paramétrables, essais à 50, 100 et 500 votes |

Les graphiques sont intégrés au notebook. Des copies PNG et un reçu des paramètres et mesures sont produits sous `artifacts/`. Le notebook vérifie aussi que la base conserve son empreinte SHA-256.

## Interpréter l’évaluation

Les trois profils d’exemple sont fixes et choisis pour la démonstration, sans représentativité statistique. La proximité par genres, la qualité pondérée et la diversité sont des **diagnostics internes**. Plusieurs de ces caractéristiques interviennent déjà dans le classement : une amélioration de leur valeur n’est pas une validation indépendante de la satisfaction.

Sans jugements humains ou historique utilisateur, aucune précision@5 réelle ni supériorité générale n’est revendiquée. Le prochain test de pertinence serait de faire évaluer les listes par des utilisateurs, idéalement sans leur indiquer la méthode.

Le sujet présente le CSV Kaggle de 5 000 films. Ce projet utilise notre collecte TMDB enrichie de 10 000 films, et une interface Flask. Ces adaptations sont indiquées dans le notebook ; la méthode de départ est reproduite sur nos données. Le travail ne prétend pas utiliser le CSV d’origine.

Sources : `systeme_recommandation_films.pdf` (pages 1–4), [filtrage par contenu](https://developers.google.com/machine-learning/recommendation/content-based/basics), [cosinus](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.pairwise.cosine_similarity.html).

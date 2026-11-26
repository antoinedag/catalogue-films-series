# Consulter le catalogue depuis Python

La couche `CatalogueRepository` du package `plateforme` fournit l’accès aux données : recherche de titres, lecture d’une fiche, exploration et liste des genres. Cette couche utilise uniquement la bibliothèque standard Python.

La copie personnelle propose maintenant aussi **Mauve**, une interface web et un serveur Flask local, décrits dans [README_MAUVE.md](README_MAUVE.md). Le mode Explorer classe les titres filtrés par popularité ; le mode Mes goûts utilise un [moteur de recommandation par contenu et son notebook de comparaison](README_RECOMMANDATION.md). Aucun compte utilisateur ni entraînement supervisé n’est ajouté.

## Installation et exemple exécutable

Dans PowerShell :

```powershell
Set-Location 'C:\Users\antoi\school\python\appp\catalogue_films_series'
uv sync
uv run python examples/consulter_catalogue.py
```

L'exemple affiche une recherche d'Avatar, un extrait de sa fiche, une page de films de science-fiction et les genres disponibles. Il mesure aussi chaque opération : premier passage et médiane des passages suivants. Pour changer le nombre de répétitions ou utiliser une copie du catalogue :

```powershell
uv run python examples/consulter_catalogue.py --repetitions 10
uv run python examples/consulter_catalogue.py --db 'C:\chemin\catalogue_tmdb_20000.sqlite3'
```

L'exemple abrège volontairement la fiche affichée ; `get_title()` fournit bien tous les champs de la fiche.

## Utilisation dans un programme

Depuis la racine du projet, lancer `uv run python`, puis coller ces instructions :

```python
from plateforme import CatalogueRepository

catalogue = CatalogueRepository()

page = catalogue.search_titles('Avatar', type='film', limit=5)
for film in page['items']:
    print(film['id'], film['titre'], film['annee'])

fiche = catalogue.get_title('movie:19995')
if fiche is not None:
    print(fiche['titres'])
    print(fiche['genres'])

exploration = catalogue.list_titles(
    type='film', genre_id=878, year_min=2000, year_max=2026, limit=20
)
print(exploration['items'])

if exploration['has_more']:
    suite = catalogue.list_titles(
        type='film', genre_id=878, year_min=2000, year_max=2026,
        limit=20, offset=20
    )
    print(suite['items'])

print(catalogue.list_genres(type='serie'))
```

`CatalogueRepository(db_path)` accepte aussi un chemin personnalisé. Le chemin par défaut est calculé depuis l'emplacement du package, indépendamment du répertoire courant :

```text
C:\Users\antoi\school\python\appp\catalogue_films_series\data_tmdb\output\catalogue_tmdb_20000.sqlite3
```

Il s'agit de la base finale. Le package ne consulte pas `data_tmdb/work/collecte.sqlite3`, n'ouvre pas le gros JSON et n'appelle pas l'API TMDB.

## Contrat des méthodes

| Méthode | Résultat |
|---|---|
| `search_titles(query, type=None, limit=20, offset=0)` | Page de titres et alias correspondant aux termes saisis |
| `get_title(title_id)` | Dictionnaire JSON complet de la fiche, ou `None` si l'identifiant valide est absent |
| `list_titles(type=None, genre_id=None, year_min=None, year_max=None, limit=20, offset=0)` | Page d'œuvres correspondant à tous les filtres fournis |
| `list_genres(type=None)` | Liste dédupliquée de dictionnaires `{'id': ..., 'nom': ...}` |

Les pages sont des dictionnaires avec cette structure :

```python
{
    'items': [
        {
            'id': 'movie:19995',
            'type': 'film',
            'titre': 'Avatar',
            'annee': 2009,
            'note': 7.61,
            'votes': 34733,
            'poster_url': 'https://image.tmdb.org/t/p/w500/7N8L80OaG8EBTDdRBjGqT8PBzCM.jpg'
        }
    ],
    'limit': 20,
    'offset': 0,
    'has_more': True
}
```

Ce fragment illustre la structure d'une page : il ne représente pas une réponse complète. Les valeurs de la fiche proviennent du catalogue collecté le 27 septembre 2026.

Les listes ne lisent pas `payload_json`. Elles sélectionnent uniquement les colonnes nécessaires et un résultat supplémentaire pour calculer `has_more`, sans comptage global. `get_title()` lit et décode seulement la fiche demandée.

### Recherche et titres

- Les recherches utilisent FTS5 sur les titres français, anglais, originaux et les titres alternatifs. Le synopsis ne peut pas provoquer une correspondance.
- Tous les mots sont requis ; le dernier est un préfixe. Par exemple, `Dark Knig` retrouve `The Dark Knight`. L'ordre des mots n'est pas imposé.
- La recherche ignore la casse et les accents grâce à l'index existant. Les accents Unicode décomposés sont normalisés avant la recherche.
- La ponctuation sépare les termes. Les guillemets, `OR`, `NOT`, `NEAR`, les noms de colonnes ou les astérisques saisis ne sont pas exécutés comme des opérateurs FTS5. Les mots comme `OR` restent des termes littéraux obligatoires.
- Une chaîne vide, composée d'espaces ou uniquement de ponctuation renvoie une page vide. Les fautes de frappe ne sont pas corrigées à cette étape.
- Les résultats sont triés par pertinence FTS5, puis par identifiant en cas d'égalité. Une correspondance exacte n'est pas automatiquement première.
- Le titre affiché est le premier titre non vide dans l'ordre français, anglais, original. Si les trois manquent, l'identifiant est affiché. Les champs d'origine de la fiche ne sont pas réécrits.
- Les homonymes restent des œuvres distinctes. Leur identifiant est la clé de sélection ; l'année et le type servent à les distinguer visuellement.

### Filtres et pagination

- `type` vaut `None`, `'film'` ou `'serie'`. `None` conserve les deux types.
- `genre_id` est un identifiant de genre positif. Les catégories des films et des séries restent celles du catalogue, sans fusion implicite.
- Les bornes d'années sont inclusives, entières et comprises entre 1 et 9999. Une œuvre sans année est exclue si une borne est fournie.
- Les résultats d'exploration sont triés par rang de popularité, puis par identifiant. Ce rang est interne à chaque type : sans filtre de type, les deux classements sont mélangés par rang, sans recalcul d'un classement global.
- `limit` est un entier de 1 à 100 ; `offset` est un entier positif ou nul compatible avec SQLite. Les booléens ne sont pas acceptés comme entiers.
- Une page hors résultats renvoie `items=[]` et `has_more=False`. Conserver les mêmes filtres lors du passage à la page suivante.

### Erreurs et lecture seule

```python
from plateforme import CatalogueDatabaseError, CatalogueRepository

try:
    catalogue = CatalogueRepository()
    fiche = catalogue.get_title('movie:19995')
except FileNotFoundError as erreur:
    print('Le catalogue final est absent :', erreur)
except CatalogueDatabaseError as erreur:
    print('Le catalogue est incompatible ou illisible :', erreur)
except ValueError as erreur:
    print('Un paramètre est invalide :', erreur)
```

Le constructeur contrôle les tables, les colonnes utilisées et la présence d'une table virtuelle FTS5. Un identifiant doit respecter `movie:<entier positif>` ou `tv:<entier positif>`, sans zéros initiaux.

Chaque opération ouvre une connexion avec `mode=ro` et `query_only=ON`, puis la ferme, y compris après une erreur. Le fichier et ses index ne sont jamais modifiés ; un chemin absent ne crée aucun fichier. Un JSON de fiche invalide est signalé par `CatalogueDatabaseError`.

La vérification du schéma n'est pas une nouvelle validation complète du contenu ni un renouvellement des données. Pour le contrôle complet, conserver la commande de validation du collecteur documentée dans `README_TMDB.md`.

## Tests et mesures

```powershell
uv run python -m unittest discover -s tests -p test_plateforme_catalogue.py -v
uv run python -m unittest discover -s tests -q
```

Les 22 tests du package utilisent une petite base temporaire avec le véritable schéma du catalogue : titres de repli, homonymes, alias, accents, préfixes, caractères spéciaux, filtres, pagination, erreurs de fichier et de schéma, lecture seule et fermeture des connexions. La suite complète comprend aussi les 12 tests existants des collecteurs.

Mesures observées sur le catalogue local de 20 000 fiches avec `--repetitions 10` :

| Opération | Premier passage | Médiane des 10 passages suivants |
|---|---:|---:|
| Recherche Avatar, films, 5 résultats | 3,306 ms | 0,807 ms |
| Fiche complète d'Avatar | 1,251 ms | 0,835 ms |
| Exploration science-fiction, films depuis 2000, 5 résultats | 42,074 ms | 32,596 ms |
| Liste des genres des films | 122,324 ms | 60,123 ms |

Ces durées incluent l'ouverture et la fermeture de la connexion à chaque appel, mais pas l'affichage des résultats. Elles dépendent de la machine et des caches, sans réseau ni charge simultanée. Le premier passage n'est pas une mesure garantie à cache disque vide ; aucun seuil de performance n'est imposé aux tests.

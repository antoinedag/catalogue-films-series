# Catalogue TMDB de 20 000 films et séries

Ce programme crée un JSON portable et une base SQLite interrogeable à partir de TMDB. Il ne lit ni ne modifie les 103 Go Wikidata et ne développe pas encore de site ni de moteur de recommandation.

Pour rechercher des titres, consulter une fiche et explorer la base finale depuis Python, utiliser le package `plateforme` décrit dans [README_PLATEFORME.md](README_PLATEFORME.md). Il ouvre le catalogue en lecture seule.

## Lancer et suivre

Dans PowerShell, depuis `C:\Users\antoi\school\python\appp\catalogue_films_series` :

```powershell
uv sync
uv run python -m catalogue_tmdb run
```

Le jeton est lu dans `.env` (`TMDB_READ_TOKEN=...`) ou dans la variable d'environnement du même nom. Ne pas le mettre dans le code, le JSON ou Drive. Le travail est repris automatiquement au niveau de chaque fiche après interruption. Pour suivre la progression depuis un autre terminal :

```powershell
uv run python -m catalogue_tmdb status
```

Pour tester sur un dossier indépendant, puis contrôler les fichiers finaux :

```powershell
uv run python -m catalogue_tmdb --data-dir data_tmdb\essai run --target-per-type 20
uv run python -m catalogue_tmdb validate
uv run python -m catalogue_tmdb manifest
```

Le dossier `data_tmdb` est distinct de `data` et ignoré par Git, à l'exception des deux catalogues finaux déjà suivis avec Git LFS : `data_tmdb/output/catalogue_tmdb_20000.json` et `data_tmdb/output/catalogue_tmdb_20000.sqlite3`. Après clonage, `git lfs pull` récupère ces fichiers ; voir le [guide d'équipe](docs/DEMARRAGE_EQUIPE.md). `data_tmdb/work/collecte.sqlite3` conserve la progression et reste local. `run` choisit le dernier jour pour lequel les trois [exports TMDB](https://developer.themoviedb.org/docs/daily-id-exports) existent, lit les fichiers gzip ligne par ligne, et fige cette date dans la base de travail. Il retient jusqu'à 30 000 candidats par type dans l'ordre du score de popularité, en excluant les films adultes ou vidéo et les séries présentes dans l'export adulte. Si un candidat n'a plus de fiche API ou est signalé adulte, le suivant le remplace. Une sortie incomplète est refusée.

## Données livrées

Le JSON est un objet `{ "metadata": ..., "titres": [...] }` en UTF-8. La base SQLite contient exactement les mêmes fiches dans `title.payload_json`, plus des index pour les filtres (type, année, genres, personnes, mots-clés, pays et plateformes, moments, époque, vêtements, musique) et un index FTS5 pour les titres et synopsis. Chaque fiche possède l'identifiant `movie:<id>` ou `tv:<id>`, ses titres et synopsis en français, anglais et langue originale lorsqu'ils sont disponibles, les métadonnées TMDB utiles, les provenances et des dates d'expiration. Les listes sont des tableaux et les champs absents sont `null` ; les montants sans devise fournie gardent `devise: null`.

Les génériques TMDB peuvent être très longs : le catalogue conserve les 100 premiers membres de la distribution et jusqu'à 200 membres clés de l'équipe. Il conserve jusqu'à 100 titres alternatifs, les traductions français/anglais/original, les bandes-annonces YouTube et les disponibilités de plateformes par pays. Les autres informations de saison/épisode restent agrégées au niveau de la série : aucune fiche d'épisode n'est créée.

Le champ `popularite_tmdb.score` provient de l'export à la date du classement. TMDB explique que son [score de popularité](https://developer.themoviedb.org/docs/popularity-and-trending) combine différents signaux ; ce n'est pas un nombre de visionnages. `note` et `votes` proviennent de l'API TMDB. Les disponibilités par pays proviennent de TMDB/JustWatch et portent leur date de collecte.

`affiche.chemin_tmdb` permet de construire une URL du [CDN TMDB](https://developer.themoviedb.org/docs/image-basics). Le futur site peut afficher `affiche.url` dans une balise `<img loading="lazy">` ; aucune clé API n'est nécessaire pour charger cette image et aucun ZIP d'affiches n'est généré. Prévoir une image de remplacement lorsque `affiche` vaut `null`. Le JSON entier ne doit pas être téléchargé dans chaque navigateur : le futur serveur interrogera SQLite ou importera les données dans sa propre base.

## Classifications suggérées

Les quatre champs ci-dessous sont **estimés**, et non des faits observés. Chaque valeur comporte `source: "estimé"`, `methode`, `indices` et `confiance`.

- `moments_conseilles` : horreur/thriller/crime/mystère → soir et nuit ; animation/famille → matin et après-midi ; aventure/comédie/documentaire → après-midi et soir ; sinon soir.
- `epoque_representee` : priorité aux mots-clés et synopsis évoquant explicitement une période ou une année ; sinon fantastique → imaginaire, science-fiction → futur, puis contemporain par défaut.
- `esthetique_vestimentaire_suggeree` : priorité aux indices explicites tels que western, médiéval, cyberpunk, militaire et rétro ; sinon déduction très incertaine de l'époque, puis contemporain.
- `ambiance_musicale_suggeree` : priorité aux indices explicites tels que jazz, rock, hip-hop ou musique classique ; sinon règle prudente par genre, puis instrumental. Ce champ ne décrit **pas** la bande originale réellement utilisée.

Les valeurs de repli ont une confiance faible et servent seulement à ce qu'aucune fiche ne manque de catégorie. Le futur site devrait permettre à l'utilisateur de limiter les résultats aux classifications de confiance moyenne ou forte.

## Renouvellement et Drive

Les données TMDB et les URL d'images doivent être renouvelées avant six mois selon les [conditions TMDB](https://www.themoviedb.org/api-terms-of-use). Le catalogue marque une échéance à 150 jours ; `validate` refuse une fiche expirée. Pour repartir d'un nouveau classement quotidien et actualiser toutes les fiches :

```powershell
uv run python -m catalogue_tmdb refresh
uv run python -m catalogue_tmdb validate
uv run python -m catalogue_tmdb manifest
```

La livraison Drive est effectuée après validation dans le dossier `Catalogue Films et Séries` (`1GOrpgweB3t_crETXA2K7d-YLs4UFUCZ3`). Les deux fichiers sont envoyés sous un nom daté, puis leurs tailles et empreintes sont relues. Seules les anciennes versions de **ce nouveau catalogue** pourront être retirées après vérification ; l'ancien catalogue Wikidata reste intact. Drive est une copie de livraison, pas une base de données à interroger depuis le site.

Le connecteur Drive utilisé ici limite chaque transfert à 100 Mio. `uv run python -m catalogue_tmdb package` crée donc deux copies `.gz`, les découpe en parties de 90 Mio et écrit un manifeste contenant les SHA-256 des originaux, archives et parties. Les originaux JSON et SQLite restent inchangés. Télécharger les six parties et le manifeste dans un même dossier, puis reconstituer et contrôler les deux fichiers avec :

```powershell
uv run python -m catalogue_tmdb restore --manifest "C:\chemin\telechargement\catalogue_tmdb_20000_drive_manifest.json" --output-dir "C:\chemin\catalogue_reconstitue"
```

La commande contrôle les tailles, MD5 et SHA-256 de toutes les parties, puis les SHA-256 des deux fichiers décompressés. Elle refuse d'écraser un original déjà présent dans le dossier de destination.

Pour un usage personnel sans revenus, afficher l'attribution et le logo TMDB ainsi que l'attribution JustWatch lorsque les plateformes sont montrées. Revérifier les droits avant toute mise en ligne publique, exploitation commerciale ou utilisation avec un système d'IA/ML. Voir les [conditions TMDB](https://www.themoviedb.org/api-terms-of-use) et la [documentation JustWatch/TMDB](https://developer.themoviedb.org/reference/movie-watch-providers).

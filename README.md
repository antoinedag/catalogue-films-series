# Catalogue JSON de films et séries

> **Travail en équipe :** commencer par [DEMARRAGE_EQUIPE.md](docs/DEMARRAGE_EQUIPE.md), puis consulter les [règles de contribution](CONTRIBUTING.md), le [guide Colab / VS Code](docs/COLAB_VSCODE.md) et le [backlog](docs/BACKLOG.md). Le notebook de démarrage est dans `notebooks/01_demarrage_catalogue.ipynb`. GitHub conserve le code et les catalogues finaux JSON/SQLite avec Git LFS ; Drive reste une copie de livraison et sert au parcours Colab.

> Le nouveau catalogue léger (10 000 films + 10 000 séries, JSON et SQLite) est documenté dans [README_TMDB.md](README_TMDB.md). Le programme décrit ci-dessous est l'ancien parcours Wikidata ; ses données restent conservées à part.

> La consultation du catalogue final depuis Python (recherche, fiches, exploration) est documentée dans [README_PLATEFORME.md](README_PLATEFORME.md).

> Une démo locale de suggestions à partir d'une expression visible est décrite plus bas. Elle demande une photo de façon facultative, traite l'image sur le serveur local et laisse l'utilisateur confirmer la suggestion.

## Démo locale : expressions et suggestions

Cette démo ajoute une petite interface Streamlit avec une bulle d'assistant en bas à droite. L'utilisateur peut choisir une ambiance manuellement ou prendre volontairement une photo. OpenCV recadre le visage, puis un modèle Transformers/PyTorch classe l'expression visible. Pandas regroupe les candidats du catalogue par popularité et genres associés.

Les expressions ne permettent pas de savoir de façon certaine ce qu'une personne ressent. La démo affiche donc la prédiction comme une piste à confirmer. Elle n'identifie pas les personnes. La photo est envoyée au serveur Streamlit local pour l'analyse en mémoire et n'est pas enregistrée par le code de la démo. Au premier lancement, le modèle (environ 343 Mo) est téléchargé depuis Hugging Face ; les photos ne sont pas envoyées à Hugging Face.

Depuis PowerShell, à la racine du projet :

```powershell
python -m venv .venv-demo
.\.venv-demo\Scripts\python.exe -m pip install --upgrade pip
.\.venv-demo\Scripts\python.exe -m pip install -e '.[demo-expression]'
.\.venv-demo\Scripts\python.exe -m streamlit run demo_expression.py
```

Dans VS Code, vérifie que le terminal est bien dans le dossier `catalogue-films-series` (celui qui contient `pyproject.toml`). Si le terminal est dans le dossier parent `projet_py` et que `.venv-demo` y a déjà été créé, réutilise-le ainsi :

```powershell
Set-Location .\catalogue-films-series
..\.venv-demo\Scripts\python.exe -m pip install -e '.[demo-expression]'
..\.venv-demo\Scripts\python.exe -m streamlit run demo_expression.py
```

Streamlit ouvre la démo dans le navigateur. Choisir une ambiance ne nécessite pas de caméra. Pour l'analyse par photo, autoriser la caméra, prendre une image, cliquer sur **Analyser cette photo**, puis sur **Utiliser cette piste** si la suggestion convient. Le catalogue de recommandations est `data_tmdb/output/catalogue_tmdb_20000.sqlite3` ; s'il n'existe pas encore, suivre d'abord le démarrage dans [README_TMDB.md](README_TMDB.md). La démo ne lance pas une caméra en continu.

Pour une utilisation ultérieure, les dépendances de la démo sont optionnelles et séparées des dépendances de collecte. Le modèle utilisé est [`trpakov/vit-face-expression`](https://huggingface.co/trpakov/vit-face-expression), sous licence Apache 2.0, avec une révision fixée dans le code. Les associations expression/genres sont des règles pédagogiques, pas une évaluation scientifique des recommandations.

L'ancien parcours Wikidata décrit ci-dessous construit **un seul JSON UTF-8** à partir du dump complet Wikidata, du fichier officiel de notes IMDb, de l'API TMDB et des introductions Wikipédia analysées avec Beautiful Soup. Seules les fiches ayant une affiche téléchargée sont publiées. Les épisodes et saisons ne forment pas de fiches distinctes. Ce collecteur historique ne contient pas le moteur de recommandations de la démo locale décrite plus haut.

## État et prérequis

- Python 3.12 ou plus récent et `uv` ; sous Windows, lancer les commandes dans PowerShell depuis `C:\Users\antoi\school\python\appp\catalogue_films_series`.
- Environ 103 Go pour le dump Wikidata compressé, puis de l'espace pour SQLite, les affiches et les sorties. Le dump est lu progressivement ; les deux passages sur Wikidata et l'enrichissement de nombreuses fiches peuvent prendre plusieurs jours. Une interruption conserve le téléchargement partiel et les étapes déjà enregistrées. Les deux passages reprennent leurs écritures au dernier point de contrôle (50 000 entités), après avoir relu le préfixe compressé. Le dump du 14 septembre 2026 est fixé à une URL datée et vérifié par son MD5 officiel avant indexation ; une taille correcte seule ne prouve pas son intégrité.
- Un **nouveau** jeton de lecture TMDB dans le fichier local `.env`, à la racine de ce projet : remplacer la ligne vide par `TMDB_READ_TOKEN=nouveau_jeton`. Révoquer celui partagé précédemment. Le fichier `.env` est ignoré par Git et ne doit pas être envoyé sur Drive. Le programme accepte aussi une variable d'environnement du même nom ; elle a priorité sur `.env`.
- Pour l'envoi automatisé : [rclone](https://rclone.org/drive/) configuré avec un accès Google Drive personnel. En 2026, sa configuration Drive doit utiliser un identifiant client OAuth personnel selon sa [documentation](https://rclone.org/drive/#making-your-own-client-id). Le dossier Drive destiné au catalogue existe déjà : `Catalogue Films et Séries` (`1GOrpgweB3t_crETXA2K7d-YLs4UFUCZ3`). Le paramètre `root_folder_id` de rclone cible précisément ce dossier. On peut aussi envoyer les fichiers finaux via le connecteur Drive de Codex.

Installer les dépendances :

```powershell
uv sync
```

## Exécution

Étapes séparées, utiles pour suivre la progression et relancer après interruption :

```powershell
uv run python -m catalogue download
uv run python -m catalogue index
uv run python -m catalogue enrich
uv run python -m catalogue wikipedia
uv run python -m catalogue resolve
uv run python -m catalogue export
uv run python -m catalogue validate
uv run python -m catalogue manifest
uv run python -m catalogue status
uv run python -m catalogue upload-drive --remote "gdrive,root_folder_id=1GOrpgweB3t_crETXA2K7d-YLs4UFUCZ3:"
```

`download` et `index` ne nécessitent pas TMDB. `enrich` exige `TMDB_READ_TOKEN`. Le nom `gdrive:` est un exemple : il doit correspondre au remote créé par `rclone config`. La commande `upload-drive` valide d'abord le JSON et toutes les affiches dans les ZIP, puis compare la taille et le MD5 de **chaque** fichier local à ceux relus sur Drive. Après vérification, elle supprime de ce dossier dédié les anciennes archives `affiches_0001.zip` qui ne sont plus référencées. Elle conserve `data/output/drive_upload_receipt.json` localement. Les fichiers sources locaux ne sont pas effacés automatiquement ; supprimer seulement le dump compressé après vérification de l'envoi, en conservant SQLite et les affiches locales pour les renouvellements.

`status` indique `entites_lues_classes` et `entites_lues_titres`, les compteurs conservés aux points de contrôle. `fiches_indexees` reste à zéro pendant la première lecture des classes.

Pour tout exécuter d'un coup une fois le jeton et rclone disponibles :

```powershell
uv run python -m catalogue run --drive-remote "gdrive,root_folder_id=1GOrpgweB3t_crETXA2K7d-YLs4UFUCZ3:"
```

Essai limité sur un dump local :

```powershell
uv run python -m catalogue index --dump "C:\chemin\echantillon.json.bz2" --ratings "C:\chemin\title.ratings.tsv.gz" --max-entities 100000
uv run python -m catalogue enrich --limit 20
uv run python -m catalogue wikipedia --limit 20 --max-pages 40
uv run python -m catalogue export
uv run python -m catalogue validate
```

Un index limité est un **échantillon**, pas le catalogue complet. Utiliser un dossier de données séparé avec `--data-dir` placé avant la sous-commande pour éviter de mélanger cet essai avec la collecte complète.

## Fichiers et format

- `data/output/catalogue_films_series.json` : objet racine avec `metadata` puis tableau `titres` ; codage UTF-8, nombres JSON, valeurs absentes à `null` et listes à `[]`.
- `data/output/affiches_0001.zip`, etc. : 5 000 affiches au maximum par archive. Chaque fiche fournit `affiche.archive` et `affiche.chemin`. Après envoi, l'archive est dans le dossier Drive indiqué.
- `data/work/catalogue.sqlite3` : base de travail et points de reprise, non destinée à être publiée.
- `data/raw/wikidata-all.json.bz2` : source temporaire volumineuse, non envoyée sur Drive.

Chaque fiche contient l'identifiant Wikidata, les titres, alias et descriptions courtes dans toutes les langues présentes dans le dump, ainsi que les détails supplémentaires disponibles. Les résumés Wikipédia enrichissent jusqu'à 10 000 fiches prioritaires avec tous leurs liens Wikipédia accessibles : le JSON porte pour chaque texte l'URL de la page, son numéro de révision, l'URL de cette révision et la licence du wiki. L'équipe, les genres et autres liens conservent une source ; les champs financiers gardent un montant numérique et une devise Wikidata lorsqu'elle est explicitement déclarée. Si TMDB fournit un montant sans code de devise, `devise` reste `null` : aucune conversion ou devise n'est inventée.

`plateformes_par_pays` reprend les disponibilités par pays de TMDB/JustWatch à `plateformes_date`. Elles peuvent changer. Les [données JustWatch via TMDB exigent une attribution](https://developer.themoviedb.org/reference/movie-watch-providers), incluse dans les métadonnées. `top_3_pays_visionnage` reste `null` avec la raison `données de visionnage indisponibles`.

`populaire_dans_categorie.valeur` vaut vrai si le titre est dans les 10 % des plus grands nombres de votes **IMDb** parmi les fiches publiées du même type et d'au moins un genre commun ; il vaut `null` si votes ou genre manquent. Les genres TMDB sont utilisés lorsqu'ils existent, sinon ceux de Wikidata. Les clés de catégorie portent leur source (`tmdb:18` ou `wikidata:Q…`). C'est un indicateur de popularité, pas un nombre de visionnages. Un groupe non vide retient au moins un titre ; les égalités sont départagées par identifiant Wikidata.

## Règles estimées

Ces champs sont des aides de filtrage, pas des faits observés :

- `moments_conseilles` : animation/famille → matin ou après-midi ; aventure/comédie/documentaire → après-midi ; drame/action/romance/science-fiction → soir ; horreur/thriller/crime/mystère → soir ou nuit. Plusieurs moments peuvent coexister ; sans genre reconnu, la liste est vide.
- `esthetique_vestimentaire` : mots-clés explicites dans les courts résumés disponibles, tels que `western`, `cyberpunk`, `médiéval`, `vintage`. Chaque valeur porte `source: "estimé"`. Aucune description de costume réellement observé n'est déduite d'un simple genre.
- `style_musical` : uniquement si une bande originale Wikidata est liée et possède un genre musical identifié. La source est alors Wikidata ; sans cet indice, `null`. Une future estimation aurait à porter explicitement `estimé`.

## Renouvellement et droits

Les métadonnées TMDB et les affiches sont datées dans chaque fiche avec `tmdb_collecte_le`, `tmdb_expire_le` et `affiche.expiration`. Le délai interne est de **150 jours** afin de rester avant la limite de six mois des [conditions TMDB](https://www.themoviedb.org/api-terms-of-use). Avant cette échéance :

```powershell
uv run python -m catalogue refresh --drive-remote "gdrive,root_folder_id=1GOrpgweB3t_crETXA2K7d-YLs4UFUCZ3:"
```

Cette commande actualise les fiches arrivées à échéance, reconstruit le JSON et les ZIP, valide les sorties puis les remplace sur Drive avec contrôle MD5. Un fichier expiré ne passe pas `validate` ou `upload-drive`. Si les conditions d'utilisation changent ou si le projet devient commercial/public, revérifier les droits avant réutilisation. Les [données IMDb](https://www.imdb.com/interfaces/) utilisées ici proviennent uniquement du jeu officiel `title.ratings.tsv.gz` et sont destinées à cet usage personnel non commercial. Les données Wikidata du dump sont [CC0](https://www.wikidata.org/wiki/Wikidata:Data_access) ; les textes Wikipédia exigent l'[attribution et le respect de leur licence](https://www.mediawiki.org/wiki/Wikimedia_APIs/Content_reuse). Les images et métadonnées TMDB gardent leur attribution TMDB. Les [disponibilités de plateformes](https://developer.themoviedb.org/reference/movie-watch-providers) gardent l'attribution JustWatch.

## Vérification du programme

```powershell
uv run python -m unittest discover -s tests -v
```

Le test de bout en bout utilise un petit dump et des réponses TMDB fictives ; il contrôle le format final et les références d'affiches. `validate` parcourt progressivement le JSON complet et contrôle les identifiants uniques, les dates, les notes, les montants, les sources et la présence effective de chaque affiche dans son archive ZIP.

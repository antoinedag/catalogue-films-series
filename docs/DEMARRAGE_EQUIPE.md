# Démarrer avec l'équipe

## Outils et équipe

- GitHub : code, notebooks, catalogues finaux avec Git LFS, issues et relectures.
- VS Code : développement sur chaque ordinateur.
- Drive : copie du catalogue complet, archives de livraison et accès Colab.
- Colab : exécution facultative des notebooks et calculs lourds.

| Membre | Compte GitHub | Rôle initial |
|---|---|---|
| 1 | antoinedag | Administration du dépôt et coordination |
| 2 | Abischai32 | Contributeur ; tâches à choisir |
| 3 | tresorkoula17-stack | Contributeur ; tâches à choisir |
| 4 | willinoob | Contributeur ; tâches à choisir |

Les domaines de développement seront répartis ensemble, sans présumer des compétences de chacun. Chaque personne prend une issue, avec une autre personne pour la relecture.

## Première installation

Installer [Git](https://git-scm.com/downloads), [Git LFS](https://git-lfs.com/), [VS Code](https://code.visualstudio.com/) et [uv](https://docs.astral.sh/uv/getting-started/installation/). Git LFS est généralement inclus dans Git pour Windows ; vérifier avec `git lfs version`. Accepter l'invitation au dépôt privé, puis dans PowerShell :

```powershell
git lfs install
git clone https://github.com/antoinedag/catalogue-films-series.git
cd catalogue-films-series
git lfs pull
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
code .
```

`uv` peut installer une version compatible de Python si nécessaire. Dans VS Code, accepter les recommandations d'extensions et sélectionner l'interpréteur `.venv`.

Chacun configure sa propre identité Git si elle n'existe pas : `git config user.name "Votre nom"` et `git config user.email "Votre adresse GitHub ou noreply"`. Ne pas utiliser l'identité d'un autre membre.

## Récupérer les données

Avec Git LFS installé, le clonage télécharge les deux fichiers de référence dans `data_tmdb/output/` : `catalogue_tmdb_20000.sqlite3` (environ 1,56 Go) et `catalogue_tmdb_20000.json` (environ 780 Mo). `git lfs pull` termine le téléchargement si nécessaire. Vérifier ensuite l'accès au catalogue :

```powershell
uv run --locked python examples/consulter_catalogue.py
```

Pour une copie du dépôt déjà présente :

```powershell
git lfs install
git pull --ff-only
git lfs pull
```

Conserver le catalogue de référence en lecture seule. Les sources Wikidata de 103 Go, bases de collecte, archives, `.env` et `.venv` restent hors du dépôt. Git LFS conserve chaque version complète des gros fichiers ; éviter de modifier les catalogues pour une simple expérience. Les téléchargements consomment le quota LFS du propriétaire du dépôt.

### Autre possibilité : restauration depuis Drive

Si les deux catalogues ont déjà été téléchargés avec Git LFS, aucune restauration n'est nécessaire. Drive reste disponible pour Colab ou comme autre source des mêmes données.

Ouvrir directement la [livraison Drive partagée du catalogue](https://drive.google.com/drive/folders/1KlFOrEIeMe_ixCd7V11_Ep85r-ecK9FO). Ce sous-dossier est déjà partagé par lien avec modification autorisée. Le dossier parent est privé : utiliser ce lien direct et conserver les fichiers de référence pour l'équipe.

La livraison de référence est `catalogue_tmdb_20000_2026-09-27` (données du 27 septembre 2026). Télécharger le manifeste `catalogue_tmdb_20000_drive_manifest.json` et toutes les parties dans le même dossier : deux parties JSON et quatre parties SQLite. Pour la procédure commune ci-dessous, conserver l'ensemble de la livraison.

Reconstruire et vérifier les fichiers, en adaptant le chemin de téléchargement :

```powershell
uv run --locked python -m catalogue_tmdb restore --manifest "C:\chemin\telechargement\catalogue_tmdb_20000_drive_manifest.json" --output-dir "data_tmdb/output"
uv run --locked python examples/consulter_catalogue.py
```

La restauration contrôle tailles et empreintes ; ne pas utiliser une partie compressée comme une base SQLite. Prévoir plusieurs Go libres pour les archives et les fichiers reconstruits. Ne pas relancer la collecte TMDB pour simplement consulter le catalogue.

## Notebook en local

```powershell
uv sync --locked --group notebook
```

Ouvrir `notebooks/01_demarrage_catalogue.ipynb`, choisir le noyau Python de `.venv`, puis **Tout exécuter**. La base est ouverte en lecture seule. Aucun GPU ni jeton TMDB n'est nécessaire.

Pour Colab, suivre [COLAB_VSCODE.md](COLAB_VSCODE.md). Pour contribuer, suivre [CONTRIBUTING.md](../CONTRIBUTING.md).

## Organisation hebdomadaire

Au début d'une séance : dix minutes pour choisir les tâches, identifier les dépendances et les fichiers communs. Pendant la séance : une issue par tâche, un responsable et un relecteur. En fin de séance : pousser les branches, noter les blocages dans les issues et mettre à jour l'état des travaux.

Utiliser les états **À faire → En cours → À relire → Terminé**. Commencer avec les issues et leurs labels ; un tableau GitHub Projects est facultatif. Le [backlog initial](BACKLOG.md) fournit les premiers travaux proposés.

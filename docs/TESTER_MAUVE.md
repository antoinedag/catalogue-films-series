# Tester Mauve sur son PC

Cette version se trouve sur la branche `test-mauve`. Elle ajoute l’interface locale **Explorer / Mes goûts**, le moteur de recommandation et son notebook. La branche `main` reste la version principale pendant les essais.

## Récupérer la version de test

Prérequis : accès au dépôt privé de l’équipe, Git, Git LFS et uv, comme dans [le guide de démarrage](DEMARRAGE_EQUIPE.md).

Pour une copie du dépôt déjà présente, ouvrir PowerShell dans son dossier et vérifier avec `git status` qu’aucune modification locale n’est en attente. Si nécessaire, enregistrer son travail sur sa propre branche avant de changer de branche.

```powershell
git fetch origin
git switch --track origin/test-mauve
git lfs pull
uv sync --locked
uv run --locked python -m plateforme.web --port 8000
```

Si la branche locale `test-mauve` existe déjà, remplacer la commande `git switch --track origin/test-mauve` par `git switch test-mauve`, puis `git pull --ff-only`.

Pour une première installation :

```powershell
git lfs install
git clone --branch test-mauve https://github.com/antoinedag/catalogue-films-series.git
cd catalogue-films-series
git lfs pull
uv sync --locked
uv run --locked python -m plateforme.web --port 8000
```

Attendre le message **Mauve est prête**, puis ouvrir [http://localhost:8000](http://localhost:8000). Le premier démarrage construit les index en mémoire. Arrêter le serveur avec **Ctrl+C**. Si le port est occupé, choisir `--port 8001`, puis ouvrir [http://localhost:8001](http://localhost:8001).

L’application utilise `data_tmdb/output/catalogue_tmdb_20000.sqlite3`, le même catalogue de référence que la version principale, en lecture seule. Aucun jeton TMDB, fichier `.env`, compte dans l’application ou outil Node.js n’est nécessaire pour l’utiliser. Les affiches nécessitent Internet ; un visuel de remplacement est affiché si elles sont indisponibles.

Ne pas copier les dossiers `.venv` ou les sources Wikidata depuis un autre PC : uv crée l’environnement local et Git LFS récupère les catalogues finaux. Si le téléchargement LFS échoue, utiliser [la restauration depuis Drive](DEMARRAGE_EQUIPE.md#autre-possibilité--restauration-depuis-drive). Il n’est pas nécessaire de relancer la collecte.

## Essayer les deux modes

- **Explorer** : choisir Film ou Série, un genre et éventuellement des plateformes ; continuer les filtres, ouvrir une fiche, revenir en arrière et recharger la page pour vérifier la reprise.
- **Mes goûts** : sélectionner trois films distincts, demander les cinq propositions expliquées, ouvrir une fiche et changer l’un des films.
- Vérifier que les choix des deux modes sont conservés séparément.

Pour signaler un problème, noter les étapes, le résultat attendu et obtenu, le navigateur et son système. Joindre le message du terminal ou de la console du navigateur si disponible.

Le [guide complet de Mauve](../README_MAUVE.md) décrit les filtres, les limites et les vérifications.

## Notebook de recommandation

```powershell
uv sync --locked --group notebook
```

Dans VS Code, ouvrir `notebooks/02_recommandation_personnalisee.ipynb`, choisir l’interpréteur `.venv/Scripts/python.exe` sous Windows, puis **Tout exécuter**. Chaque PC utilise son propre environnement virtuel. Les graphiques et les sorties sont produits localement. Voir [la méthode de recommandation](../README_RECOMMANDATION.md).

## Revenir à la version principale

Arrêter le serveur et enregistrer ses éventuelles modifications sur sa branche avant de revenir à `main` :

```powershell
git switch main
uv sync --locked
```

Pour conserver l’environnement notebook sur `main`, ajouter `--group notebook` à la dernière commande. Les essais ne sont pas intégrés automatiquement à la version principale.

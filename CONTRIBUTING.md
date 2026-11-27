# Travailler ensemble

Lire d'abord [le démarrage équipe](docs/DEMARRAGE_EQUIPE.md).

## Une tâche, une branche, une pull request

1. Créer ou prendre une issue. Préciser son responsable et ses critères de réussite.
2. Partir d'un `main` à jour, sans modifications locales en attente :

   ```powershell
   git switch main
   git pull --ff-only
   git switch -c feature/numero-description
   ```

3. Développer une modification limitée. Signaler les fichiers partagés dans l'issue.
4. Vérifier : `uv run --locked python -m unittest discover -s tests -v`.
5. Examiner `git diff` et `git status`, puis ajouter les fichiers voulus :

   ```powershell
   git add chemin/du/fichier.py
   git commit -m "Ajoute une recherche par genre"
   git push -u origin feature/numero-description
   ```

6. Ouvrir une pull request vers `main`, lier l'issue avec `Closes #numero` et demander une relecture.
7. Après une relecture et des tests réussis, fusionner puis supprimer la branche distante devenue inutile.

`main` doit rester utilisable. Pas de push forcé sur `main`. Utiliser `fix/...` pour les corrections et `docs/...` pour la documentation. Une branche correspond à un travail, pas à une personne.

## Si un autre changement a été intégré entre-temps

Après avoir enregistré ou commité son travail :

```powershell
git fetch origin
git merge origin/main
```

Résoudre les éventuels conflits dans VS Code, relancer les tests, commiter la résolution si nécessaire et pousser. Ne pas supprimer le travail d'un autre membre pour faire disparaître un conflit.

## Notebooks et dépendances

- La version commune des notebooks est dans `notebooks/` sur GitHub.
- Éviter les modifications simultanées du même notebook ; déplacer la logique réutilisable dans des modules `.py`.
- Tout exécuter avant une pull request. Dans VS Code, effacer les sorties, enregistrer puis commiter pour éviter les gros diffs.
- Pour ajouter une dépendance : `uv add nom-du-paquet`. Commiter ensemble `pyproject.toml` et `uv.lock`.
- Pour une dépendance réservée aux notebooks : `uv add --group notebook nom-du-paquet`.
- Les notebooks ne doivent contenir ni jetons, ni sorties personnelles, ni copies complètes des fiches du catalogue.

## Données et clés

Les deux catalogues finaux `data_tmdb/output/catalogue_tmdb_20000.json` et `data_tmdb/output/catalogue_tmdb_20000.sqlite3` sont suivis avec Git LFS. Chaque personne les récupère avec `git lfs pull`, ou restaure la même livraison depuis Drive. Ne pas commiter `.env`, `.venv`, les bases de collecte, autres bases SQLite, archives ou modèles volumineux. Le catalogue de référence reste en lecture seule ; les expériences écrivent dans `artifacts/`, ignoré par Git. Toute actualisation des catalogues doit passer par Git LFS et être coordonnée avec l'équipe, car chaque version complète consomme du stockage LFS.

Le fichier `.env.example` peut être copié en `.env` uniquement si une collecte TMDB est nécessaire. Ne jamais remplacer un `.env` existant sans en vérifier l'utilité.

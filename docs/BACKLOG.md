# Backlog initial proposé

Le catalogue et son accès Python existent. Le serveur, le moteur de recommandation et l'interface restent à développer. Les tâches ci-dessous sont des propositions à prendre et à affecter lors de la première séance.

| Priorité | Tâche | Résultat attendu | Dépendance |
|---|---|---|---|
| P0 | Vérifier le démarrage des quatre membres | Chacun accepte l'invitation, lance les tests et recherche un titre | Accès GitHub et Drive |
| P0 | Définir la première démonstration | Un parcours utilisateur et ses critères de réussite sont écrits | Discussion équipe |
| P1 | Définir le contrat API | Routes de recherche, fiche, genres et exploration ; exemples JSON et erreurs | Première démonstration |
| P1 | Construire le serveur local | API utilisant `CatalogueRepository`, documentation de lancement et tests | Contrat API |
| P1 | Prototyper une recommandation simple | Méthode expliquée, résultats déterministes et limites documentées | Première démonstration |
| P1 | Définir comment évaluer les recommandations | Cas d'essai, critères et comparaison à une méthode simple | Prototype |
| P1 | Créer l'interface de recherche et de fiche | Recherche, résultats, fiche et états vide/erreur | Contrat API |
| P2 | Assembler et préparer la démonstration | Installation reproductible et scénario complet testé | API, interface et recommandation |

Ne pas attribuer les tâches selon le numéro du membre. Choisir ensemble un responsable et un relecteur par issue. Avant d'entraîner un modèle ou de publier le produit, traiter les questions d'usage des données déjà signalées dans `README_TMDB.md`.

# Mauve — interface locale de découverte

> La branche `version-finale` ajoute les modes **Image** et **Humeur**. Suivre
> [le guide de la version intégrée](README_INTEGRATION.md) pour les quatre modes,
> les dépendances IA et leurs limites. Le parcours ci-dessous décrit la base Mauve.

Mauve propose deux façons de choisir une histoire : **Explorer**, par cartes et filtres, et **Mes goûts**, à partir de trois films aimés. La branche `test-mauve` permet à l’équipe de tester cette version sur chaque PC avant son intégration dans `main`. Pour récupérer la branche et les données, suivre [le guide de test en équipe](docs/TESTER_MAUVE.md).

## Démarrer sous Windows

Depuis un terminal PowerShell ouvert dans ce dossier :

```powershell
uv sync --locked
uv run --locked python -m plateforme.web --port 8000
```

Attendre le message `Mauve est prête`, puis ouvrir **http://localhost:8000** dans Chrome, Edge ou Firefox. Le premier démarrage prépare un petit index en mémoire à partir des 20 000 fiches : quelques secondes sur le PC de développement. L’application ne demande ni compte ni jeton TMDB. Les affiches sont chargées depuis le CDN TMDB et demandent une connexion Internet ; si elles ne chargent pas, un visuel de remplacement apparaît.

Arrêter le serveur avec **Ctrl+C**. Si le port 8000 est occupé, utiliser `--port 8001` et ouvrir http://localhost:8001. Pour utiliser une autre copie du catalogue final :

```powershell
uv run --locked python -m plateforme.web --port 8000 --db 'C:\chemin\catalogue_tmdb_20000.sqlite3'
```

Le serveur écoute uniquement sur `127.0.0.1`. Ne pas ouvrir directement le fichier HTML avec `file://` : l’interface a besoin de l’API locale.

## Choisir un mode

L’accueil demande si tu pars de zéro ou si tu as déjà des films en tête. Le sélecteur **Explorer / Mes goûts**, en haut de page, permet ensuite de changer de mode. Le parcours Explorer et les trois films personnels sont conservés séparément, y compris après rechargement. **Recommencer** réinitialise seulement le mode actif ; le logo revient à l’accueil.

Liens directs : http://localhost:8000/#explorer et http://localhost:8000/#mes-gouts.

Dans **Mes goûts**, chercher et sélectionner trois films distincts avec leur affiche et leur année, puis cliquer sur **Trouver mes 5 films**. La recherche porte sur les titres et alias ; si elle ne trouve rien, elle peut proposer une orthographe proche, signalée comme telle. Les résultats excluent les trois films choisis, concernent uniquement les films et expliquent les thèmes, genres ou personnes en commun. Cliquer sur un résultat ouvre sa fiche. Changer un film efface les anciennes propositions ; elles ne sont pas présentées comme correspondant aux nouveaux choix.

Le fonctionnement mathématique et le notebook de comparaison sont décrits dans [README_RECOMMANDATION.md](README_RECOMMANDATION.md).

## Utiliser le parcours Explorer

- Avec deux cartes, cliquer ou glisser horizontalement, puis relâcher. Pendant le geste, les cartes restent fixes : la carte visée s’illumine avec une coche, l’autre s’atténue avec une croix. Le petit slider, à **10 % d’opacité**, montre la position du geste. Ses **20 % centraux (40 à 60 sur 100, bornes comprises)** sont neutres : revenir dans cette zone enlève les marques et permet de continuer à réfléchir ; relâcher au centre ne choisit rien, même après un grand mouvement. Le slider peut aussi être manipulé directement. Sur le slider au clavier, les flèches visent et **Entrée** valide ; hors du slider, les touches **gauche / droite** sélectionnent directement les cartes.
- Dès qu’un critère propose plus de deux valeurs, **tous les choix précis sont affichés en cercle**, sur plusieurs couronnes si nécessaire. Il n’y a plus de familles ou de sous-groupes à parcourir. La flèche de l’arc central suit la souris ; maintenir sur l’arc, viser une carte et relâcher dessus sélectionne cette carte. Un clic direct fonctionne également. Au clavier, les flèches déplacent le focus et **Entrée / Espace** sélectionne la carte.
- Les longues listes proposent une recherche instantanée, insensible aux accents, qui ne crée pas de nouvelle étape. Sur un petit écran ou pour une liste volumineuse, le plateau reste défilable pour garder les cartes lisibles. Aucune option n’est supprimée ni déplacée vers une autre page.
- Choisir **Film / Série**, puis directement le genre souhaité. Les **cinq genres les plus représentés** dans ce format sont affichés en gras et un peu plus gros. Les effectifs peuvent se chevaucher si une œuvre possède plusieurs genres.
- Ajouter une ou plusieurs plateformes, puis choisir **Continuer avec mes plateformes**. Les titres doivent être disponibles sur au moins l’une d’elles. On peut aussi passer entièrement ce critère.
- Seules les **dix plateformes qui couvrent le plus de programmes compatibles** sont proposées. Les égalités sont départagées par leur nom. La sélection est calculée avant de retirer les plateformes déjà choisies : elle ne se remplit pas avec une onzième plateforme après chaque ajout. Les fiches peuvent toujours mentionner leurs autres disponibilités.
- Continuer par langue originale, période de sortie, durée, note minimale, statut des séries, moment, époque, esthétique et musique. **Peu importe** passe un critère. **Voir ma sélection** termine immédiatement avec les filtres déjà choisis.
- Le carrousel apparaît dès le genre sélectionné et suit les affinages. Cliquer sur une affiche ouvre sa fiche ; **Échap** la ferme.
- **Dès qu’un seul programme reste**, le parcours s’arrête automatiquement et affiche son affiche, son titre et un bouton vers sa fiche en résultat final. Cette règle vaut pour les films et les séries, y compris après l’ajout d’une plateforme. Aucun filtre supplémentaire n’est demandé ; **Retour** et les pastilles permettent toujours de revoir les choix précédents.
- **Retour** annule la dernière sélection. Cliquer sur une pastille permet de reprendre à ce critère et efface les choix suivants. **Recommencer** revient au début. Les anciens parcours sont repris sans leurs embranchements intermédiaires.
- Le navigateur conserve ce parcours sur cette origine dans son stockage local. Un rechargement le restaure ; rien n’est envoyé à un compte ou enregistré dans le catalogue.

## Signification des résultats

Dans **Explorer**, les cinq premières œuvres sont les plus populaires **dans l’instantané du catalogue du 27 septembre 2026**, parmi celles qui satisfont les critères. Le tri utilise `rang_popularite`, puis l’identifiant pour les égalités. Il ne s’agit pas d’une popularité en direct. La note minimale est un filtre indépendant ; aucun minimum de votes supplémentaire n’est imposé dans ce mode.

Dans **Mes goûts**, le classement utilise un profil de contenu calculé à partir des trois films. Il impose au moins 100 votes par candidat et combine proximité, qualité pondérée et réordonnancement pour limiter la répétition. Il s’agit d’un système déterministe fondé sur le contenu, sans entraînement supervisé ni API d’IA générative. Les pourcentages de proximité ne sont pas des probabilités de satisfaction.

La plateforme utilise les offres françaises `flatrate`, `free` et `ads` : abonnement, gratuit et gratuit avec publicité. Les offres d’achat/location sont exclues. Netflix avec/sans publicité, Prime Video avec/sans publicité et les variantes Paramount+ correspondantes sont regroupées. Les chaînes Amazon supplémentaires restent distinctes de Prime Video. Les liens de fiche permettent de vérifier les disponibilités sur TMDB ; aucune disponibilité actuelle n’est garantie par cet instantané.

La durée est celle du film ou la médiane des durées d’épisodes renseignées. Un titre de durée inconnue est exclu lorsqu’une durée est choisie, mais reste disponible si ce filtre est passé. Les plages sont :

| Format | Plages |
|---|---|
| Film | Moins de 90 min ; 90–119 ; 120–149 ; 150 et plus |
| Épisode | 30 min ou moins ; 31–45 ; 46–60 ; plus de 60 |

L’année filtre la sortie ou la première diffusion. **L’époque représentée** décrit le monde de l’histoire. Les quatre critères d’ambiance sont estimés par les règles du catalogue, y compris leurs valeurs de faible confiance ; la confiance est indiquée dans les fiches. L’ambiance musicale n’est pas une description attestée de la bande originale.

Les filtres sont stricts. Mauve affiche moins de cinq titres si nécessaire et ne remplace pas les résultats manquants par des titres incompatibles. Les branches sans résultat sont masquées ; si une combinaison restaurée ne donne rien, les préférences restent visibles et modifiables.

## Architecture et API

```text
Navigateur : HTML / CSS / JavaScript, parcours dans localStorage
    → serveur Flask local, même origine
    → DiscoveryService : index compact en mémoire, filtres et choix
    → RecommendationEngine : vecteurs de contenu et profil de trois films
    → CatalogueRepository : fiche complète à la demande
    → data_tmdb/output/catalogue_tmdb_20000.sqlite3, lecture seule
```

La base finale reste ouverte avec `mode=ro` et `query_only=ON`. L’index compact est construit une fois par démarrage avec les colonnes et les seules métadonnées supplémentaires utiles. Aucun gros fichier JSON n’est chargé dans le navigateur ni décodé intégralement en mémoire. Les bases de collecte ne sont pas utilisées.

| Route | Usage |
|---|---|
| `GET /` | Interface |
| `GET /api/config` | Marque, étapes et date du catalogue |
| `POST /api/discover` | Options suivantes, effectifs, pastilles et jusqu’à cinq résultats |
| `GET /api/titles/movie:19995` | Fiche d’une œuvre |
| `GET /api/search?q=Interstellar` | Recherche de films pour les trois références |
| `POST /api/recommend` | Cinq films proches de trois identifiants distincts |

Exemple de corps de découverte :

```json
{
  "answers": {"type": "film", "genre": "878", "platform": ["8", "119"]},
  "branch": [],
  "platforms": [],
  "finished": false
}
```

`answers` contient les réponses consécutives : valeur textuelle, liste de plateformes ou `null` pour un critère passé. `branch` reste vide dans la nouvelle interface ; il est accepté pour la compatibilité des anciens clients, mais ne masque plus les autres choix. `platforms` contient les plateformes ajoutées mais pas encore validées. `finished` permet d’arrêter après le genre. La réponse `selection_mode` vaut `radial` au-delà de deux options, `binary` pour une ou deux options, ou `final` lorsque le parcours est terminé. Chaque option correspond à une seule valeur précise ; `featured` signale les cinq genres à mettre en valeur. Un résultat unique renvoie `complete: true`, `completion_reason: "single_candidate"`, `final_result` avec le programme et `step: null`. Une requête invalide retourne une erreur JSON HTTP 400. L’API ne modifie aucune donnée.

Exemple pour `POST /api/recommend` :

```json
{"title_ids": ["movie:157336", "movie:27205", "movie:329865"]}
```

L’API exige exactement trois films distincts connus. La réponse contient `items`, `seeds`, `eligible_count`, la date du catalogue et une éventuelle notice si moins de cinq candidats existent. Chaque proposition porte ses raisons et ses proximités aux références. Le code Python permet aussi de travailler avec une seule référence pour reproduire la méthode du sujet dans le notebook.

## Vérifier et modifier

```powershell
uv run --locked python -m unittest discover -s tests -q
node --check plateforme/web_assets/app.js
```

Les tests utilisent de petites bases temporaires et ne demandent ni catalogue complet ni accès réseau. Le nom, les étapes et les libellés sont centralisés dans `plateforme/discovery.py`. Les fichiers graphiques sont dans `plateforme/web_assets/`. Pour voir un changement CSS/JavaScript, enregistrer puis recharger la page ; après un changement Python, arrêter et relancer le serveur. Dans le navigateur, **F12 → Console / Réseau** permet de vérifier les erreurs et les appels `/api/discover`.

Un test d’intégration JavaScript facultatif simule le DOM et déclenche les vrais événements de l’application contre le serveur local. Il demande Node.js et `jsdom` uniquement pour le test, sans dépendance Node pour utiliser Mauve :

```powershell
npm install --prefix artifacts/dom-check --no-package-lock --no-audit --no-fund jsdom@31.0.1
# Laisser le serveur Mauve lancé dans un autre terminal.
node tests/test_web_ui.cjs
```

Cette simulation vérifie les cartes fixes et leurs marques de sélection, la géométrie sans chevauchement des couronnes, la visée et le relâchement de l’arc, la recherche, le choix des plateformes, le retour, la restauration, les fiches et les parcours. Elle ne vérifie pas le rendu CSS ni les gestes d’un vrai écran tactile.

Elle teste également l’accueil, le sélecteur de modes, les trois recherches de films, le formulaire, les cinq résultats expliqués et les sauvegardes séparées. Pour tester sur un autre port : `$env:MAUVE_TEST_URL='http://localhost:8001'` avant la commande Node.

Scénario manuel : sur Film / Série, glisser puis inverser la direction et vérifier que seule la lumière et les marques changent ; annuler un geste court ; choisir Film. Au genre, vérifier que toutes les options sont présentes ; viser depuis l’arc et relâcher sur un genre ; vérifier qu’on passe directement aux plateformes. Ajouter deux plateformes ; vérifier l’évolution du carrousel ; rechercher une langue ; passer ou choisir les critères suivants ; ouvrir et fermer une fiche ; utiliser Retour ; modifier une pastille ; recharger ; recommencer. Refaire le parcours avec Série pour vérifier les durées d’épisodes et le statut. Contrôler aussi une largeur de 320 px, le défilement du plateau, les gestes tactiles et la navigation clavier.

Le rendu et les gestes nécessitent une vérification dans un vrai navigateur. Les tests automatisés de filtrage ne constituent pas une validation visuelle.

# Sources version_light dans Mauve

Les quatre modes **Explorer, Mes goûts, Image et Humeur** de `version-finale` sont
conservés. Aucun HTML, CSS ou JavaScript de `version_light` n'a été importé.
L'intégration initiale des sources conservait le front tel quel ; une mise à jour
du front Mauve raccorde désormais la caméra aux 15 captures, avec progression animée.

## Sources identiques

Trois fichiers à la racine sont copiés **octet pour octet** depuis
`origin/version_light`, commit `e2d8a88a9b700ee27dc04d9d9c493d051acf5b12` :

| Fichier | Fonction réellement appelée par Mauve |
|---|---|
| `recognition.py` | `identify_movie` : modèle CLIP, FAISS, regroupement et scores |
| `emotion_record.py` | `analyser_frame_emotion` : visage, recadrage, CLAHE, classifieur et scores |
| `emotion_recommandation.py` | `recommander_films_fr` : requête SQL et sélection aléatoire |

Les empreintes SHA256 figurent dans `docs/version_light_sources.json` et sont
contrôlées par les tests. Les espaces de fin de ligne du fichier original sont
volontairement conservés pour respecter l'identité des sources.

Ces scripts bruts conservent aussi leurs imports immédiats et leur ancien chemin
par défaut. **Les lancer directement ne charge pas la configuration de Mauve.**
Le serveur de démonstration FastAPI `backend.py` et son front `static/` ne sont
pas utilisés : Mauve conserve son serveur Flask et ses routes.

## Configuration sur chaque PC

Ajouter cette variable au `.env` existant, sans effacer ses autres paramètres :

```dotenv
TMDB_DB_PATH=data_tmdb/output/catalogue_tmdb_20000.sqlite3
```

Le chemin relatif est résolu depuis la racine du projet, même si le serveur est
lancé depuis un autre répertoire. Un chemin absolu est également accepté :

```dotenv
TMDB_DB_PATH=D:/MesDonnees/catalogue_tmdb_20000.sqlite3
```

Chaque membre de l'équipe renseigne son propre **fichier SQLite**, pas seulement
un dossier. `.env` est ignoré par Git ; `.env.example` est le modèle partagé.
Utiliser le catalogue final, pas la base de collecte `data_tmdb/work/collecte.sqlite3`.
Une base absente provoque une erreur explicite, sans création de fichier vide.

Priorité : argument explicite `--db`, puis variable d'environnement du processus,
puis `.env`, puis emplacement habituel du catalogue final. Redémarrer le serveur
après un changement du `.env`. Le paramètre facultatif `MAUVE_MODEL_DIR` peut
désigner les poids locaux ; il accepte aussi les chemins relatifs au projet.

## Lancer

Depuis la racine du projet, avec le catalogue final et les embeddings présents :

```powershell
uv sync --locked --extra ai --python 3.12
uv run --locked --extra ai python scripts/preparer_modeles.py
uv run --locked --extra ai python -m plateforme.web --port 8001
```

Ouvrir <http://127.0.0.1:8001>. Arrêter avec `Ctrl+C`. Le premier chargement des
modèles est plus lent ; les modèles préparés dans `artifacts/models/` sont réutilisés.
`requirements.txt` continue à installer le projet avec ses dépendances IA ; les
versions compatibles, dont OpenCV inférieur à 5, restent définies par `pyproject.toml`
et `uv.lock`. Le paquet `pathlib` n'est pas ajouté : il fait partie de Python.

Pour Explorer, Mes goûts et l'humeur manuelle sans dépendances IA :

```powershell
uv sync --locked --python 3.12
uv run --locked python -m plateforme.web --port 8001
```

Pandas est désormais une dépendance de base, car la recommandation manuelle
exécute la fonction SQL originale. Elle n'importe pas les modèles d'émotion.

Sur le PC de développement, un environnement Python 3.12 déjà vérifié existe
également dans `artifacts/integration-venv/` :

```powershell
.\artifacts\integration-venv\Scripts\python.exe -m plateforme.web --port 8001
```

## Raccordement sans réécriture des sources

`plateforme/light_backend.py` charge les fichiers originaux dans des espaces de
noms distincts. Les adaptations sont explicites et limitées au raccordement :

- résolution des embeddings depuis leur dossier, sans changer le répertoire de travail ;
- utilisation des mêmes poids locaux préparés, sans changer les modèles ni les paramètres de la source ;
- import différé du script d'émotion pour ne pas charger un modèle lors d'un choix manuel ;
- remplacement du raccordement SQLite du module chargé par le fichier configuré,
  avec `mode=ro`, `query_only=ON` et fermeture des connexions même en cas d'erreur ;
- désactivation des trois créations d'index du script original, pour conserver la base intacte ;
- ajout de l'identifiant du film à la projection finale de la requête, pour ouvrir
  la bonne fiche en cas d'homonymes. Filtres, classement, scores et tirage SQL restent ceux de la source.

Ces adaptations ne réécrivent aucun des trois fichiers copiés, n'installent aucun
remplacement global dans `sys.modules` et ne modifient pas les fichiers de données.

`plateforme/vision.py` adapte les appels aux formats attendus par l'interface.
`plateforme/mood.py` transforme les résultats SQL en cartes et fiches Mauve.
`plateforme/config.py` gère les chemins propres à chaque PC.

## API et captures successives

Les routes existantes restent disponibles :

| Route | Fonction |
|---|---|
| `POST /api/identify` | Image multipart, champ `image`, reconnaissance des groupes indexés |
| `POST /api/emotion` | Portrait multipart, champ `image`, expression proposée |
| `POST /api/mood` | JSON `{"emotion":"happy"}`, films correspondant à l'humeur |
| `POST /api/analyze-frame` | Nouvelle API : accumulation de 15 captures valides |

Dans **Humeur**, cliquer sur **Ouvrir la caméra**, puis **Lancer les 15 captures**.
Un balayage discret accompagne l'aperçu et quinze repères numérotés s'allument un
par un, avec un compteur de **0 / 15 à 15 / 15**. La progression dépend uniquement
du nombre de captures validées par le serveur ; elle n'est pas simulée par un timer.
En l'absence de visage, le compteur reste inchangé et un message demande de se
replacer. Une seule requête est envoyée à la fois.

À la quinzième capture valide, la caméra se ferme et la dernière image est gardée
en mémoire comme aperçu. L'utilisateur confirme ou corrige l'humeur proposée avant
de demander ses films. **Arrêter l'analyse** permet d'interrompre la capture ;
quitter le mode, masquer la page ou réinitialiser ferme aussi la caméra et annule
les réponses devenues périmées. Un arrêt conserve le compteur partiel, et une
nouvelle analyse redémarre à zéro. Les animations respectent la préférence de
réduction des mouvements. Le portrait importé reste analysé sur une seule image,
et le choix manuel d'humeur reste disponible.

Les changements d'interface sont dans `plateforme/web_assets/index.html`,
`vision.css` et `vision.js` ; les trois sources Python du collègue restent identiques.

Pour la première capture, envoyer une image JPEG/PNG/WebP encodée en base64 :

```json
{"image_base64":"data:image/jpeg;base64,...", "reset":true}
```

Réutiliser ensuite le `session_id` reçu dans chaque requête suivante. La réponse
contient `status` (`no_face`, `collecting`, `done`), `captures_valides` et `cible`.
Après 15 captures valides, elle contient l'émotion et `films` au format des fiches
Mauve. Les scores sont accumulés avec le facteur neutral 0,12 du code original.
Les sessions sont isolées, expirent après 180 secondes d'inactivité et sont
limitées à 32. Un scan terminé est supprimé. Les images ne sont pas stockées.

Les limites des sources restent présentes : quatre groupes de films seulement
dans l'index image ; reconnaissance d'expression, pas mesure fiable de l'humeur ;
sortie du classifieur filtrée comme dans le script original, sans ajout de labels.

## Vérifications

```powershell
uv run --locked python -m unittest discover -s tests -q
uv build --wheel
# Serveur déjà lancé sur le port 8001 :
$env:MAUVE_TEST_URL='http://127.0.0.1:8001'
node tests/test_web_ui.cjs
node tests/test_vision_ui.cjs
```

Les suites DOM utilisent `artifacts/dom-check/node_modules/jsdom`, comme avant.
Elles vérifient les événements et les réponses API ; elles ne constituent pas une
validation visuelle ni un essai de webcam physique.
La suite `test_vision_ui.cjs` contrôle aussi les quinze pas de progression, l'attente
sans visage, la sérialisation des requêtes, les réponses tardives, l'arrêt manuel,
la possibilité de relancer et le rétablissement des commandes après erreur. La
caméra et les réponses du scanner sont simulées dans cette suite.

Pour rejouer le contrôle avec les vrais modèles et les images de test locales
`artifacts/vision-check/inception.jpg` et `portrait.jpg` :

```powershell
uv run --locked --extra ai python scripts/verifier_integration_light.py --url http://127.0.0.1:8001
```

Contrôles effectués le 29 novembre 2026 sous Windows / Python 3.12 : **82 tests
Python réussis**, deux suites DOM réussies, wheel construit. L'API réelle a
renvoyé cinq propositions pour Mes goûts, dix films distincts pour chacune des
quatre humeurs, Inception en première correspondance d'image et une expression
pour le portrait de test. Une séquence de 15 captures du portrait a abouti à dix
films. Les trois sources ont leurs empreintes attendues et le SHA256 du catalogue
avant/après est identique. Rapport local : `artifacts/light-integration-report.json`.
L'accueil des quatre modes a été chargé dans Chrome. Aucune caméra physique n'a
été ouverte.

## État Git

Les milliers de fichiers locaux de `artifacts/`, `data/` et `data_tmdb/` restent
ignorés sur `version-finale`. La correction OpenCV faite localement sur
`version_light` est conservée dans le stash nommé
`Sauvegarde correction OpenCV avant integration version-finale`.
Le fichier `.vscode/settings.json`, modifié localement par VS Code, ne fait pas
partie de cette intégration. Aucune publication distante n'est effectuée.

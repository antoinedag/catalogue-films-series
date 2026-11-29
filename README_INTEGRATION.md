# Version finale : Mauve, image et humeur

> **Mise à jour : sources `version_light` reprises sans modification.**
> Le fonctionnement actuel, le `.env`, les fichiers repris et les vérifications
> sont décrits dans [le guide d'intégration version_light](docs/INTEGRATION_VERSION_LIGHT.md).
> Les sections ci-dessous documentent la première intégration ; les anciens
> appels directs à `emotion_recommandation.py` ne configurent pas le `.env`.
> Utiliser l'application Mauve et les commandes du nouveau guide.

La branche `version-finale` conserve les trois historiques : `test-mauve`
(`927b90c`), `reco_image` (`a410473`) et `emotion-reco` (`833f840`). Les deux
dernières ont été fusionnées avec `--allow-unrelated-histories`, puis leurs scripts
adaptés pour partager le catalogue et les services de Mauve.

## Installer et lancer

Depuis la racine du dépôt, dans PowerShell, après avoir enregistré ses changements
sur sa branche :

```powershell
git fetch origin
git switch version-finale
git pull --ff-only
git lfs pull
uv sync --locked --extra ai --python 3.12
uv run --locked --extra ai python scripts/preparer_modeles.py
uv run --locked --extra ai python -m plateforme.web --port 8000
```

Si la branche n’existe pas localement, utiliser
`git switch --track origin/version-finale` à la place de `git switch version-finale`.
Ouvrir <http://localhost:8000>. L’inférence utilise le CPU et ne nécessite ni carte
NVIDIA ni clé d’API. Les modèles sont chargés une fois, lors de leur première
utilisation, et restent en mémoire. Le premier appel est donc plus lent.

La préparation télécharge environ **950 Mo** de poids, en plus des bibliothèques,
et vérifie les quatre fichiers par SHA256. Elle utilise les adresses officielles
`huggingface.co`, puis `hf.co` en cas de coupure. Les fichiers sont placés dans
`artifacts/models/`, ignoré par Git. Une relance conserve les fichiers valides et
recommence les fichiers interrompus. `MAUVE_MODEL_DIR` permet de choisir un autre
dossier, utilisé aussi par l’application. Sans préparation, les bibliothèques
essaient leur téléchargement habituel au premier appel.

Pour Explorer, Mes goûts et le **choix manuel** d’humeur sans les bibliothèques IA :

```powershell
uv sync --locked
uv run --locked python -m plateforme.web --port 8000
```

Pour les notebooks, ajouter `--group notebook` aux commandes `uv sync` et `uv run`.
Garder également `--extra ai` lorsque les modèles sont nécessaires.

## Les quatre modes

- **Explorer** : parcours de filtres de Mauve, films et séries.
- **Mes goûts** : trois films de référence, cinq propositions expliquées.
- **Image** : importer un JPEG, PNG ou WebP, puis ouvrir les fiches correspondantes.
  L’index contient 18 379 vecteurs de dimension 512, pour **Dragon Ball, Dune,
  Inception et Interstellar**. Il ne reconnaît pas les 20 000 titres du catalogue.
  Une image hors de ces groupes peut quand même produire un voisin proche : les
  scores ne sont pas des probabilités et aucun seuil de rejet n’est calibré.
  Les deux *Dune* sont présentés séparément. Dragon Ball reste un groupe sans
  fiche exacte ; aucun identifiant TMDB n’est inventé.
- **Humeur** : choix manuel ou suggestion à partir d’un portrait importé ou pris
  dans le navigateur. Le visage principal est détecté, puis les quatre catégories
  d’origine sont conservées : happy, sad, angry, neutral. Le facteur neutral de
  0,12 est conservé : il favorise les trois autres catégories et constitue une
  heuristique, pas une mesure fiable de l’humeur. L’utilisateur confirme ou corrige
  la suggestion avant de demander ses films. Les règles de genres et d’exclusion
  restent celles d’origine : au moins 50 votes, titre français renseigné, tirage
  sans doublons dans les 50 meilleurs candidats par genres communs puis popularité.

La photo reste en mémoire sur le serveur local et n’est pas enregistrée. La caméra
s’ouvre sur action explicite, sans microphone, et s’arrête après la capture,
lorsqu’on quitte le mode ou masque la page. Utiliser localhost ou HTTPS pour la
caméra ; l’import et le choix manuel restent disponibles si elle est refusée.
L’absence de visage donne une erreur explicite. Images limitées à 8 Mo et
16 millions de pixels. Le catalogue SQLite reste en lecture seule, sans création
d’index. Une dépendance ou un poids manquant donne une erreur JSON 503 dans le mode
concerné ; les autres modes restent utilisables.

## API et compatibilité

| Route | Corps | Résultat |
|---|---|---|
| `POST /api/identify` | multipart, champ `image` | Groupes proches, scores, fiches et ambiguïtés |
| `POST /api/emotion` | multipart, champ `image` | Expression suggérée et scores bruts des quatre catégories |
| `POST /api/mood` | JSON `{"emotion":"happy"}` | Jusqu’à dix films selon les règles de genres |

Les anciennes routes et les points d’entrée sont conservés :

```powershell
uv run --locked --extra ai python src/recognition.py chemin/scene.jpg
uv run --locked --extra ai python emotion_recommandation.py --emotion happy
uv run --locked --extra ai python emotion_recommandation.py --webcam
```

Le dernier ouvre volontairement une fenêtre OpenCV. Sans `--webcam`, aucune caméra
n’est ouverte. La boucle webcam a un délai et libère le périphérique en cas
d’erreur ; un chargement initial du modèle peut dépasser le délai de capture.
`requirements.txt` installe le projet avec l’extra `ai`, mais `uv` et son fichier
verrouillé restent le parcours recommandé.

## Vérification

```powershell
uv run --locked python -m unittest discover -s tests -q
node --check plateforme/web_assets/vision.js
npm install --prefix artifacts/dom-check --no-package-lock --no-audit --no-fund jsdom@31.0.1
# Avec le serveur lancé ; adapter MAUVE_TEST_URL si le port est différent.
node tests/test_web_ui.cjs
node tests/test_vision_ui.cjs
```

Les tests Python vérifient les API, les règles d’humeur, les ambiguïtés, les uploads
invalides et surdimensionnés, les erreurs de modèle, la conservation du catalogue
et le chargement différé. Ils n’exigent aucun poids. Le test DOM des nouveaux modes
utilise des réponses de modèle simulées ; il contrôle aussi l’API réelle d’humeur,
l’annulation des résultats périmés et la fermeture d’une caméra autorisée tardivement.
Il ne remplace pas un essai de caméra physique ni une évaluation de précision.

Vérifications effectuées le 29 novembre 2026 : 74 tests Python sous Windows avec
Python 3.12, ainsi que les deux suites DOM. Les deux modèles ont été exécutés sur
CPU avec leurs poids locaux vérifiés, y compris via l’API et dans un vrai navigateur.
L’affiche d’Inception retourne Inception en première correspondance, avec ouverture
de sa fiche. Un portrait de test retourne une expression puis dix recommandations
après confirmation. Chaque humeur retourne dix films distincts et le mode Mes goûts
retourne cinq films. Le SHA256 de la base complète est identique avant et après ces
appels. Aucun accès à la caméra physique de l’utilisateur n’a été effectué.

Les notebooks et les données d’origine sont conservés. La modification locale
préexistante de `.vscode/settings.json` est exclue des commits d’intégration.

## Sources des modèles

- [OpenCLIP et son exemple ViT-B-32](https://github.com/mlfoundations/open_clip).
- [Poids CLIP et SHA256 officiel](https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K/blob/main/open_clip_model.safetensors).
- [Classifieur d’expression et configurations](https://huggingface.co/trpakov/vit-face-expression/tree/main).
- [Poids d’expression et SHA256 officiel](https://huggingface.co/trpakov/vit-face-expression/blob/main/model.safetensors).

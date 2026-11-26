"""Generate the teaching notebook; execute it separately with nbclient/nbconvert."""
from pathlib import Path
from textwrap import dedent

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
cells = []


def md(source):
    cells.append(nbf.v4.new_markdown_cell(dedent(source).strip()))


def code(source):
    cells.append(nbf.v4.new_code_cell(dedent(source).strip()))


md(r"""
# Mauve : du genre aux goûts personnels

Ce notebook reproduit la **méthode initiale du sujet**, puis implémente et compare
les pistes **3 (note et votes), 4 (similarité par genres), 11 (plusieurs films aimés)
et 12 (évaluation)**. Les paramètres de nombre et de seuil de votes couvrent aussi les pistes 1 et 2.

Les calculs utilisent le même moteur Python que l'application. Le catalogue final est ouvert
en lecture seule. Les classements décrivent l'instantané TMDB du **27 septembre 2026**.
L'évaluation est descriptive : aucune note individuelle d'utilisateur n'est disponible.

**Adaptation du sujet :** nous utilisons les 10 000 films de notre catalogue TMDB,
et non le CSV Kaggle de 5 000 films. La méthode initiale garde les genres communs,
le seuil de 100 votes, l'exclusion du film de référence et les trois meilleures notes.
Les séries restent réservées au mode Explorer.

Sources : [sujet, pages 1–4](../systeme_recommandation_films.pdf),
[filtrage par contenu](https://developers.google.com/machine-learning/recommendation/content-based/basics),
[similarité cosinus](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.pairwise.cosine_similarity.html).
""")
md(r"""
## 1. Préparer l'environnement
Dans PowerShell : `uv sync --locked --group notebook`, puis choisir le noyau `.venv`.
Le notebook se lance depuis la racine ou le dossier `notebooks`. Aucun jeton, GPU ou appel externe n'est nécessaire.
Les poids sont des choix de conception initiaux, pas des paramètres optimisés sur des utilisateurs.
""")
code("""
from pathlib import Path
from contextlib import closing
from itertools import combinations
import hashlib, json, math, sqlite3, sys, time
import pandas as pd
import matplotlib.pyplot as plt
from IPython.display import display, Markdown

RACINE = next(p for p in (Path.cwd(), *Path.cwd().parents)
              if (p / 'plateforme' / 'recommendation.py').is_file())
sys.path.insert(0, str(RACINE))
from plateforme import CatalogueRepository
from plateforme.discovery import DiscoveryService
from plateforme.recommendation import RecommendationEngine, WEIGHTS, jaccard

BASE = RACINE / 'data_tmdb/output/catalogue_tmdb_20000.sqlite3'
FIGURES = RACINE / 'artifacts/recommendation_figures'
FIGURES.mkdir(parents=True, exist_ok=True)
def empreinte(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()
empreinte_avant = empreinte(BASE)
plt.rcParams.update({'figure.figsize': (9, 4.5), 'font.size': 11,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.titleweight': 'bold', 'figure.dpi': 120})
""")
md(r"""
## 2. Charger et vérifier les données
L'index conserve les colonnes utiles, pas les fiches complètes. Le moteur ajoute les genres,
mots-clés, réalisateurs et les dix premiers acteurs au générique. Les informations absentes restent absentes.
Les quatre classifications d'ambiance estimées ne participent pas à ce premier score personnel.
""")
code("""
debut = time.perf_counter()
catalogue = CatalogueRepository(BASE)
decouverte = DiscoveryService(catalogue)
moteur = RecommendationEngine(decouverte)
temps_preparation = time.perf_counter() - debut
print('Instantané :', decouverte.metadata.get('classement_du'))
print('Films utilisés :', len(moteur.films))
print('Préparation locale :', round(temps_preparation, 2), 's (dépend de la machine et des caches)')
couverture = pd.DataFrame([
    {'Caractéristique': bloc, 'Films renseignés': sum(bool(v[bloc]) for v in moteur.features.values())}
    for bloc in WEIGHTS
])
couverture['Couverture (%)'] = (100 * couverture['Films renseignés'] / len(moteur.films)).round(1)
display(couverture)
""")
md(r"""
### Observer les genres disponibles
Une œuvre peut appartenir à plusieurs genres : les effectifs ne s'additionnent pas au nombre de films.
""")
code("""
from collections import Counter
effectifs_genres = Counter(g for film in moteur.films.values() for g in film['genre'])
genres_table = pd.DataFrame([{'Genre': decouverte.label('genre', g), 'Films': n}
                             for g, n in effectifs_genres.most_common()])
fig, ax = plt.subplots(figsize=(9, 6))
ax.barh(genres_table['Genre'][::-1], genres_table['Films'][::-1], color='#8854b8')
ax.set(title='Genres des 10 000 films — catalogue du 27/09/2026', xlabel='Nombre de films')
fig.tight_layout(); fig.savefig(FIGURES / 'genres.png', bbox_inches='tight'); plt.show()
""")
md(r"""
## 3. Paramètres et références
Les identifiants évitent de confondre les homonymes. Les trois profils sont des exemples choisis
pour l'expérience, pas un échantillon représentatif des goûts de tous les utilisateurs.
""")
code("""
FILM_REFERENCE = 'movie:157336'  # Interstellar
NOMBRE = 5
SEUIL_VOTES = 100
PROFILS = {
    'Science-fiction': ['movie:157336', 'movie:27205', 'movie:329865'],
    'Animation': ['movie:862', 'movie:12', 'movie:2062'],
    'Thrillers': ['movie:550', 'movie:807', 'movie:11324'],
}
for ids in PROFILS.values():
    assert all(i in moteur.films for i in ids)
display(pd.DataFrame([{'Profil': nom, 'Films aimés': ' · '.join(moteur.films[i]['titre'] for i in ids)}
                      for nom, ids in PROFILS.items()]))

def tableau(resultat):
    return pd.DataFrame([{'Film': x['titre'], 'Année': x['annee'], 'Note /10': x['note'],
                          'Votes': x['votes'], 'Score': x['score'],
                          'Proximité de contenu': x['similarity']} for x in resultat['items']])
""")
md(r"""
## 4. Méthode initiale du PDF
Un film choisi → au moins un genre en commun → au moins 100 votes → exclusion du film choisi
→ tri par note → trois résultats. En cas d'égalité, on utilise les votes puis l'identifiant.
L'exclusion par identifiant préserve les autres œuvres homonymes.
""")
code("""
def recommander_initial(film_id, nombre=3, seuil_votes=100):
    return moteur.recommend([film_id], method='baseline', limit=nombre,
                            min_votes=seuil_votes, diversify=False)

initial = recommander_initial(FILM_REFERENCE)
display(tableau(initial))
""")
md('### Vérification indépendante avec SQL\nCette requête recalcule la référence sans utiliser le classement du moteur Python.')
code("""
requete_reference = '''
SELECT t.id FROM title t
WHERE t.type='film' AND t.id<>? AND t.votes>=100 AND t.note IS NOT NULL
AND EXISTS (
    SELECT 1 FROM title_genre candidat JOIN title_genre origine
    ON candidat.genre_id=origine.genre_id
    WHERE candidat.title_id=t.id AND origine.title_id=?
)
ORDER BY t.note DESC,t.votes DESC,t.id LIMIT 3
'''
with closing(sqlite3.connect(BASE.resolve().as_uri()+'?mode=ro', uri=True)) as db:
    ids_sql = [r[0] for r in db.execute(requete_reference, (FILM_REFERENCE, FILM_REFERENCE))]
assert ids_sql == [r['id'] for r in initial['items']]
print('Le classement initial Python correspond à la requête SQL indépendante.')
""")
md(r"""
## 5. Amélioration 3 : combiner note et votes
Le score de qualité est une moyenne pondérée :

\(Q = (vR + mC)/(v+m)\), avec \(R\) la note, \(v\) les votes, \(m=500\)
et \(C\) la note moyenne des films ayant au moins 100 votes dans ce catalogue.
Un petit nombre de votes rapproche davantage le score de la moyenne du catalogue.
Le choix de 500 est explicite, sans prétendre être optimal.
""")
code("""
print('Moyenne de référence C :', round(moteur.mean_rating, 3), '/10')
note_ponderee = moteur.recommend([FILM_REFERENCE], method='weighted_rating', limit=NOMBRE,
                                 min_votes=SEUIL_VOTES, diversify=False)
display(tableau(note_ponderee))
""")
md(r"""
## 6. Amélioration 4 : compter la proximité des genres
La similarité de Jaccard vaut le nombre de genres communs divisé par le nombre de genres
distincts de l'union. Elle est comprise entre 0 et 1. Pour plusieurs références, on prend la moyenne.
Ce classement récompense la proximité, alors que la méthode initiale utilise le genre comme simple filtre.
""")
code("""
par_genres = moteur.recommend([FILM_REFERENCE], method='genre', limit=NOMBRE,
                              min_votes=SEUIL_VOTES, diversify=False)
comparaison_un_film = pd.DataFrame({
    'Note brute': [r['titre'] for r in recommander_initial(FILM_REFERENCE, NOMBRE)['items']],
    'Note pondérée': [r['titre'] for r in note_ponderee['items']],
    'Similarité des genres': [r['titre'] for r in par_genres['items']],
}, index=range(1, NOMBRE+1))
display(comparaison_un_film)
display(Markdown('**Observation calculée :** ' + str(sum(comparaison_un_film['Note brute'] != comparaison_un_film['Similarité des genres']))
                 + ' positions sur ' + str(NOMBRE) + ' diffèrent entre le tri par note et le tri par genres.'))
""")
md('### Tester les paramètres — pistes 1 et 2\nOn modifie le nombre retourné et le seuil de votes, sans inventer de résultats si les candidats manquent.')
code("""
essais_seuils = pd.DataFrame([
    {'Minimum de votes': seuil, 'Candidats': (r := recommander_initial(FILM_REFERENCE, NOMBRE, seuil))['eligible_count'],
     'Films proposés': ' · '.join(x['titre'] for x in r['items'])}
    for seuil in [50, 100, 500]
])
display(essais_seuils)
assert len(recommander_initial(FILM_REFERENCE, 1)['items']) == 1
""")
md(r"""
## 7. Amélioration 11 : le profil de trois films aimés
Chaque bloc de caractéristiques est normalisé. Les mots-clés et personnes reçoivent
un poids IDF \(1+\log((1+N)/(1+df))\) : une caractéristique rare pèse davantage.
Les genres restent binaires. Les blocs ont les poids ci-dessous, puis le vecteur complet est normalisé.

Le profil est la moyenne des trois vecteurs, normalisée à son tour.
Le produit scalaire de deux vecteurs unitaires est leur similarité cosinus.
Le score final vaut **0,9 × similarité + 0,1 × qualité pondérée /10**.
La proximité n'est pas une probabilité de satisfaction.

Tous les candidats ont au moins un genre en commun avec l'ensemble des références et respectent
le même seuil de votes. Les trois références sont exclues. Les synopsis et les catégories d'ambiance
estimées ne sont pas utilisés dans cette version.
""")
code("""
display(pd.DataFrame([{'Bloc': b, 'Poids (%)': 100*w} for b, w in WEIGHTS.items()]))
ids_aimes = PROFILS['Science-fiction']
profil = moteur.profile(ids_aimes)
assert math.isclose(sum(v*v for v in profil.values()), 1., abs_tol=1e-10)
print('Nombre de caractéristiques du profil :', len(profil))
principales = sorted(profil.items(), key=lambda x: x[1], reverse=True)[:10]
display(pd.DataFrame([{'Caractéristique': moteur.names.get(k, k), 'Poids normalisé': round(v, 4)} for k, v in principales]))

personnalise = moteur.recommend(ids_aimes, limit=NOMBRE, min_votes=SEUIL_VOTES)
display(tableau(personnalise))
""")
md('### Expliquer les propositions\nLes raisons proviennent des caractéristiques effectivement communes, pas d’un texte inventé par une IA générative.')
code("""
display(pd.DataFrame([{'Film proposé': r['titre'], 'Raisons': ' ; '.join(r['reasons'])}
                      for r in personnalise['items']]))
""")
md(r"""
### Diversifier les cinq résultats
Parmi les 100 premiers candidats, une sélection gloutonne utilise
**0,85 × score − 0,15 × similarité maximale avec un film déjà retenu**.
Elle limite la répétition des mêmes caractéristiques. Ces coefficients sont des choix de conception.
Le classement affiché peut donc ne pas suivre exactement l'ordre des proximités individuelles.
""")
code("""
def diversite(items):
    paires = list(combinations(items, 2))
    return 1-sum(jaccard(moteur.films[a['id']]['genre'], moteur.films[b['id']]['genre'])
                 for a,b in paires)/len(paires) if paires else 0.

sans_diversite = moteur.recommend(ids_aimes, limit=NOMBRE, diversify=False)
display(pd.DataFrame([
    {'Sélection': 'Sans réordonnancement', 'Diversité des genres (0–1)': diversite(sans_diversite['items'])},
    {'Sélection': 'Avec réordonnancement', 'Diversité des genres (0–1)': diversite(personnalise['items'])}
]))
""")
md(r"""
## 8. Amélioration 12 : comparer les méthodes
Pour chacun des trois profils, les méthodes utilisent **la même population admissible** :
films distincts des références, note présente, 100 votes minimum et au moins un genre commun.
On compare popularité, Jaccard des genres et contenu enrichi.

Les métriques mesurent la proximité par genres, la note pondérée et la diversité des résultats.
Elles sont **des diagnostics internes**, en partie liés aux critères utilisés pour classer.
Sans jugements d'utilisateurs, on ne peut pas calculer une précision@5 réelle ni prouver que
le moteur personnalisé plaît davantage.
""")
code("""
libelles = {'popularity': 'Popularité', 'genre': 'Genres', 'content': 'Contenu'}
mesures = []
for nom, ids in PROFILS.items():
    effectifs = []
    for methode, label in libelles.items():
        resultat = moteur.recommend(ids, method=methode, limit=NOMBRE, min_votes=SEUIL_VOTES)
        effectifs.append(resultat['eligible_count'])
        items = resultat['items']
        mesures.append({'Profil': nom, 'Méthode': label, 'Candidats': resultat['eligible_count'],
            'Proximité genres': sum(r['genre_similarity'] for r in items)/len(items),
            'Qualité /10': 10*sum(r['quality'] for r in items)/len(items),
            'Diversité genres': diversite(items)})
    assert len(set(effectifs)) == 1
evaluation = pd.DataFrame(mesures)
display(evaluation.round(3))
""")
code("""
moyennes = evaluation.groupby('Méthode')[['Proximité genres', 'Qualité /10', 'Diversité genres']].mean().reindex(libelles.values())
couleurs = ['#77717e', '#b58acb', '#7841a1']
fig, axes = plt.subplots(1, 3, figsize=(12, 4.3))
for ax, colonne, maximum in zip(axes, moyennes.columns, [1, 10, 1]):
    valeurs = moyennes[colonne]
    ax.bar(valeurs.index, valeurs, color=couleurs)
    ax.set(title=colonne, ylim=(0, maximum), ylabel='Moyenne sur 3 profils')
    for i, v in enumerate(valeurs):
        ax.text(i, v + maximum*.025, f'{v:.2f}', ha='center', fontsize=10)
fig.suptitle('Diagnostics internes des cinq propositions — catalogue du 27/09/2026', fontsize=13)
fig.tight_layout(); fig.savefig(FIGURES/'comparaison_methodes.png', bbox_inches='tight'); plt.show()
""")
md('### Interpréter les mesures observées')
code("""
for methode, valeurs in moyennes.iterrows():
    print(f"{methode} : proximité des genres {valeurs['Proximité genres']:.3f}, "
          f"qualité pondérée {valeurs['Qualité /10']:.2f}/10, diversité {valeurs['Diversité genres']:.3f}.")
display(Markdown('Ces écarts décrivent les **trois profils choisis**. Un score interne plus élevé ne démontre pas '
                 'une meilleure satisfaction. La prochaine évaluation consiste à faire juger les propositions '
                 'par des utilisateurs, en masquant si possible la méthode qui les a produites.'))
""")
md(r"""
## 9. Vérifier les invariants et les cas limites
Les tests contrôlent le fonctionnement ; ils ne constituent pas une mesure de pertinence humaine.
""")
code("""
for methode in ['baseline', 'weighted_rating', 'genre', 'content', 'popularity']:
    references = [FILM_REFERENCE] if methode == 'baseline' else ids_aimes
    resultat = moteur.recommend(references, method=methode, limit=NOMBRE)
    ids = [r['id'] for r in resultat['items']]
    assert len(ids) == len(set(ids)) and not set(ids) & set(references)
    assert all(r['type']=='film' and r['votes']>=100 for r in resultat['items'])
    assert all(0<=r['similarity']<=1 for r in resultat['items'])
assert [r['id'] for r in moteur.recommend(ids_aimes)['items']] == [r['id'] for r in personnalise['items']]
print('Recherche approchée :', [r['titre'] for r in moteur.search('Interstelar')['items'][:3]])
try:
    moteur.recommend(['movie:999999999'])
except ValueError as erreur:
    print('Film inexistant correctement signalé :', erreur)
aucun = moteur.recommend(ids_aimes, min_votes=1000000)
assert not aucun['items'] and aucun['notice']
assert empreinte(BASE) == empreinte_avant
print('Invariants vérifiés ; base source inchangée (SHA-256).')

recu = {'catalogue_date': decouverte.metadata.get('classement_du'), 'database_sha256': empreinte_avant,
        'weights': WEIGHTS, 'min_votes': SEUIL_VOTES, 'profiles': PROFILS,
        'evaluation': evaluation.to_dict(orient='records'), 'human_relevance_evaluated': False}
(RACINE/'artifacts/recommandation_evaluation.json').write_text(json.dumps(recu, ensure_ascii=False, indent=2), encoding='utf-8')
""")
md(r"""
## 10. Bilan et limites

- La méthode initiale est reproduite et contrôlée indépendamment par SQL.
- Les pistes 3, 4, 11 et 12 sont exécutées, avec tableaux avant/après et graphiques.
- Le mode **Explorer** filtre des préférences et classe par popularité ; **Mes goûts** construit
  un profil de contenu et propose au maximum cinq films différents de ceux aimés.
- La qualité dépend des métadonnées et de leurs valeurs absentes. Les mots-clés peuvent être en anglais.
- Les poids et le réordonnancement sont explicites et ajustables dans le module Python ; aucun entraînement
  supervisé ni retour individuel d'utilisateur n'a été réalisé.
- L'utilisation du catalogue TMDB enrichi et de Flask est une adaptation documentée au support Kaggle.
  Pour un rendu exigeant exactement le CSV d'origine, il faudrait aussi fournir ce jeu de comparaison.

Pour lancer l'application : `uv run --locked python -m plateforme.web --port 8000`.
Le moteur utilisé ici est dans `plateforme/recommendation.py` ; il ne modifie pas le catalogue.
""")

notebook = nbf.v4.new_notebook(cells=cells)
notebook.metadata.update({"kernelspec": {"display_name": "Python (.venv)", "language": "python", "name": "python3"},
                          "language_info": {"name": "python", "version": "3.12"}})
nbf.validate(notebook)
destination = ROOT / "notebooks/02_recommandation_personnalisee.ipynb"
nbf.write(notebook, destination)
print(destination)

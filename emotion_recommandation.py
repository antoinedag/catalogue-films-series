import os
import sqlite3
from emotion_record import detecter_humeur_webcam
import pandas as pd
from pathlib import Path

pd.set_option("display.max_columns", None)
pd.set_option("display.max_colwidth", 60)
pd.set_option("display.width", 1000)

MOOD_GENRE_MAP = {
    "happy": [
        35,     # Comédie
        12,     # Aventure
        10751,  # Familial
        16,     # Animation
        10402,  # Musique
        10759,  # Action & Adventure
        10762,  # Kids
    ],
    "sad": [
        18,     # Drame
        10749,  # Romance
        10751,  # Familial
        16,     # Animation
        10402,  # Musique
        10770,  # Téléfilm
    ],
    "angry": [
        28,     # Action
        53,     # Thriller
        80,     # Crime
        10752,  # Guerre
        10759,  # Action & Adventure
        10768,  # War & Politics
    ],
    "neutral": [
        99,     # Documentaire
        36,     # Histoire
        37,     # Western
        18,     # Drame
        9648,   # Mystère
    ],
}

MOOD_EXCLUDE_MAP = {
    "happy": [27, 10752, 80],   # Exclut Horreur, Guerre, Crime
    "sad": [27, 53, 10752],     # Exclut Horreur, Thriller, Guerre
    "angry": [10749, 10762],    # Exclut Romance, Kids
    "neutral": [27],            # Exclut Horreur
}


from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

def trouver_base_sqlite(MOVIE_RECO : str | Path = BASE_DIR) -> str:
    dossier = Path(MOVIE_RECO)
    if not dossier.is_dir():
        raise FileNotFoundError(f"Dossier introuvable : {dossier}")

    for fichier in dossier.iterdir():
        if fichier.suffix.lower() in {".sqlite3", ".db", ".sqlite"}:
            return str(fichier)

    raise FileNotFoundError(f"Aucune base SQLite (.sqlite3 / .db) trouvée dans {dossier}")


def preparer_index(conn: sqlite3.Connection):
  """Crée les index SQLite une seule fois pour rendre les recherches instantanées."""
  conn.execute(
      "CREATE INDEX IF NOT EXISTS idx_tg_genre_title ON title_genre(genre_id,"
      " title_id);"
  )
  conn.execute(
      "CREATE INDEX IF NOT EXISTS idx_tg_title_genre ON title_genre(title_id,"
      " genre_id);"
  )
  conn.execute(
      "CREATE INDEX IF NOT EXISTS idx_title_votes_pop ON title(votes,"
      " score_popularite DESC);"
  )
  conn.commit()


def recommander_films_fr(
    emotion: str,
    dossier_db: str = r"C:\movies_db",
    limite: int = 10,
    pool_candidats: int = 50,
) -> pd.DataFrame:
  chemin_db = trouver_base_sqlite(dossier_db)
  conn = sqlite3.connect(chemin_db)

  # 1. Création des index (instantané dès le 2e lancement)
  preparer_index(conn)

  genre_ids = MOOD_GENRE_MAP.get(emotion, MOOD_GENRE_MAP["neutral"])
  exclude_ids = MOOD_EXCLUDE_MAP.get(emotion, [])

  placeholders_in = ",".join(["?"] * len(genre_ids))

  # Remplace 'NOT IN' par 'NOT EXISTS' (beaucoup plus rapide avec l'index idx_tg_title_genre)
  clause_exclusion = ""
  if exclude_ids:
    placeholders_out = ",".join(["?"] * len(exclude_ids))
    clause_exclusion = f"""
        AND NOT EXISTS (
            SELECT 1 
            FROM title_genre tg_ex 
            WHERE tg_ex.title_id = t.id 
              AND tg_ex.genre_id IN ({placeholders_out})
        )
        """

  # 2. Requête ultra-rapide :
  # - Étape A (CTE 'candidats') : filtre et trie uniquement sur les index numériques sans toucher aux textes lourds
  # - Étape B (SELECT final) : pioche 10 films et ne joint 'title_fts' (synopsis) que sur ces 10 lignes
  query = f"""
    WITH candidats AS (
        SELECT 
            t.id,
            t.titre_fr,
            t.annee,
            t.note,
            t.score_popularite,
            GROUP_CONCAT(tg.name, ', ') AS Genres_Humeur,
            COUNT(tg.genre_id) AS Score_Humeur
        FROM title t
        JOIN title_genre tg ON t.id = tg.title_id
        WHERE t.id LIKE 'movie:%'
          AND t.votes >= 50
          AND t.titre_fr IS NOT NULL 
          AND TRIM(t.titre_fr) != ''
          AND tg.genre_id IN ({placeholders_in})
          {clause_exclusion}
        GROUP BY t.id
        ORDER BY Score_Humeur DESC, t.score_popularite DESC
        LIMIT ?
    ),
    selection AS (
        SELECT * FROM candidats
        ORDER BY RANDOM()
        LIMIT ?
    )
    SELECT 
        s.titre_fr AS Titre,
        s.annee AS Annee,
        ROUND(s.note, 1) AS Note,
        s.Genres_Humeur,
        s.Score_Humeur,
        fts.synopsis_fr AS Synopsis
    FROM selection s
    LEFT JOIN title_fts fts ON s.id = fts.id;
    """

  params = genre_ids + exclude_ids + [pool_candidats, limite]
  df_reco = pd.read_sql_query(query, conn, params=params)
  conn.close()
  return df_reco


if __name__ == "__main__":
  emotion_detectee = detecter_humeur_webcam(
      nb_captures=15, facteur_neutral=0.12
  )
  print(f"\n>>> Émotion détectée : {emotion_detectee.upper()}")

  films_recommandes = recommander_films_fr(
      emotion=emotion_detectee, limite=10, pool_candidats=50
  )
  print("\n=== FILMS RECOMMANDÉS POUR TOI (VF) ===")
  print(films_recommandes.to_string(index=False))
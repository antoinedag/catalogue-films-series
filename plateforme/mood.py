"""Mood-to-genre rules from emotion-reco, using Mauve's read-only catalogue."""
from __future__ import annotations

from .light_backend import mood_rules, recommend_original

MOOD_GENRE_MAP = mood_rules()["MOOD_GENRE_MAP"]
MOOD_EXCLUDE_MAP = mood_rules()["MOOD_EXCLUDE_MAP"]
MOOD_LABELS = {"happy": "Joyeuse", "sad": "Triste", "angry": "Énervée", "neutral": "Neutre"}


class MoodRecommender:
    def __init__(self, discovery):
        self.discovery = discovery

    def recommend(self, emotion: str, limit: int = 10, pool_size: int = 50) -> dict:
        if not isinstance(emotion, str) or emotion not in MOOD_GENRE_MAP:
            raise ValueError("Choisis une humeur : happy, sad, angry ou neutral.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            raise ValueError("Le nombre de films doit être compris entre 1 et 20.")
        if isinstance(pool_size, bool) or not isinstance(pool_size, int) or not limit <= pool_size <= 200:
            raise ValueError("Le nombre de candidats doit être compris entre la limite et 200.")
        wanted = {str(key) for key in MOOD_GENRE_MAP[emotion]}
        excluded = {str(key) for key in MOOD_EXCLUDE_MAP[emotion]}
        # Same eligibility and matching-genre priority as the original SQL query.
        with self.discovery.repository._connect() as db:
            french = {r[0] for r in db.execute("SELECT id FROM title WHERE titre_fr IS NOT NULL AND TRIM(titre_fr) != ''")}
        candidates = [row for row in self.discovery.rows if row["type"] == "film" and row["id"] in french
                      and (row["votes"] or 0) >= 50 and row["genre"] & wanted and not row["genre"] & excluded]
        # Ranking, genre filtering, exclusions and RANDOM() are executed by the
        # colleague's unchanged SQL source. Preserve ids for homonymous titles.
        frame = recommend_original(self.discovery.repository.db_path, emotion, limit, pool_size)
        rows_by_id = {row["id"]: row for row in self.discovery.rows}
        selected = [(rows_by_id[result["_mauve_id"]], result) for result in frame.to_dict(orient="records")]
        return {"emotion": emotion, "label": MOOD_LABELS[emotion], "eligible_count": len(candidates),
                "items": [{**self.discovery.summary(row), "mood_genres": (result["Genres_Humeur"].split(", ")
                           if isinstance(result["Genres_Humeur"], str) else []),
                           "mood_score": int(result["Score_Humeur"])} for row, result in selected],
                "catalogue_date": self.discovery.metadata.get("classement_du"),
                "notice": "Ces propositions suivent une association entre humeur et genres ; tu peux changer d’humeur librement."}

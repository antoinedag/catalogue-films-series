"""Mood-to-genre rules from emotion-reco, using Mauve's read-only catalogue."""
from __future__ import annotations

import random

MOOD_GENRE_MAP = {
    "happy": [35, 12, 10751, 16, 10402, 10759, 10762],
    "sad": [18, 10749, 10751, 16, 10402, 10770],
    "angry": [28, 53, 80, 10752, 10759, 10768],
    "neutral": [99, 36, 37, 18, 9648],
}
MOOD_EXCLUDE_MAP = {
    "happy": [27, 10752, 80], "sad": [27, 53, 10752],
    "angry": [10749, 10762], "neutral": [27],
}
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
        # Discovery rows are already sorted by popularity, then id.
        candidates.sort(key=lambda row: -len(row["genre"] & wanted))
        pool = candidates[:pool_size]
        selected = random.sample(pool, min(limit, len(pool)))
        return {"emotion": emotion, "label": MOOD_LABELS[emotion], "eligible_count": len(candidates),
                "items": [{**self.discovery.summary(row), "mood_genres": [self.discovery.names["genre"].get(g, g)
                           for g in sorted(row["genre"] & wanted)], "mood_score": len(row["genre"] & wanted)} for row in selected],
                "catalogue_date": self.discovery.metadata.get("classement_du"),
                "notice": "Ces propositions suivent une association entre humeur et genres ; tu peux changer d’humeur librement."}

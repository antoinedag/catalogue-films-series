from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from catalogue_tmdb.output import OUTPUT_SCHEMA
from plateforme.recommendation import dot, jaccard
from plateforme.web import create_app


class RecommendationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "catalogue.sqlite3"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(OUTPUT_SCHEMA)
            db.execute("INSERT INTO metadata VALUES ('metadata',?)", (json.dumps({"classement_du": "2026-09-27"}),))
            rows = [
                (1, "Space Origin", [28], [10], 1, list(range(1, 12)), 8.5, 10000),
                (2, "Dream Origin", [28, 878], [10, 11], 1, [2], 8., 5000),
                (3, "Language Origin", [18], [12], 2, [3], 7.5, 1000),
                (4, "Space Twin", [28], [10], 1, list(range(1, 11)), 8.8, 10000),
                (5, "Language Twin", [18], [12], 2, [3], 7.8, 1000),
                (6, "Popular Other", [28], [13], 3, [4], 9.3, 100),
                (7, "Low Votes", [28], [10], 1, [1], 9.9, 5),
                (8, "Unknown Rating", [28], [10], 1, [1], None, 1000),
                (9, "No Genres", [], [], None, [], 9.8, 1000),
                (10, "Time Story", [878], [11], 3, [2], 7.5, 500),
                (11, "Language Story", [18], [12], 2, [3], 7.4, 800),
            ]
            for n, name, genres, keywords, director, cast, rating, votes in rows:
                key = f"movie:{n}"
                payload = {"id": key, "titres": {"fr": name}, "synopsis": {"fr": "Test"},
                           "genres": [{"id": g, "nom": f"Genre {g}"} for g in genres],
                           "distribution": [{"id": actor, "nom": f"Actor {actor}"} for actor in cast]}
                db.execute("INSERT INTO title VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    key, "film", n, name, name, name, 2000+n, 100-n, n, rating, votes,
                    "contemporain", "contemporain", "instrumental", None, json.dumps(payload)))
                db.executemany("INSERT INTO title_genre VALUES (?,?,?)", [(key, g, f"Genre {g}") for g in genres])
                db.executemany("INSERT INTO title_keyword VALUES (?,?,?)", [(key, k, f"Keyword {k}") for k in keywords])
                if director:
                    db.execute("INSERT INTO title_person VALUES (?,?,?,?)", (key, director, f"Director {director}", "Director"))
                db.execute("INSERT INTO title_fts VALUES (?,?,?,?,?,?,?,?)", (key, name, name, name, None, None, None, ""))
            db.execute("INSERT INTO title VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                "tv:1", "serie", 1, "Space Series", None, None, 2020, 200., 1, 9., 1000,
                "contemporain", "contemporain", "instrumental", None, json.dumps({"id": "tv:1"})))
            db.execute("INSERT INTO title_fts VALUES (?,?,?,?,?,?,?,?)", ("tv:1", "Space Series", None, None, None, None, None, ""))
        self.digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.app = create_app(self.path)
        self.client = self.app.test_client()
        self.engine = self.app.extensions["recommender"]

    def test_baseline_exact_note_votes_and_exclusion(self):
        result = self.engine.recommend(["movie:1"], method="baseline", limit=3)
        self.assertEqual([r["id"] for r in result["items"]], ["movie:6", "movie:4", "movie:2"])
        self.assertTrue(all(r["votes"] >= 100 and r["note"] is not None for r in result["items"]))

    def test_weighted_quality_reduces_small_sample_rating(self):
        result = self.engine.recommend(["movie:1"], method="weighted_rating")
        self.assertEqual(result["items"][0]["id"], "movie:4")
        self.assertGreater(self.engine.quality(self.engine.films["movie:4"]), self.engine.quality(self.engine.films["movie:6"]))

    def test_vectors_are_normalized_and_top_ten_cast_only(self):
        for vector in self.engine.vectors.values():
            if vector:
                self.assertAlmostEqual(sum(v*v for v in vector.values()), 1.)
        self.assertNotIn("11", self.engine.features["movie:1"]["cast"])
        self.assertAlmostEqual(dot(self.engine.vectors["movie:1"], self.engine.vectors["movie:4"]), 1.)
        self.assertEqual(jaccard({1, 2}, {2, 3}), 1/3)

    def test_profile_combines_three_seeds(self):
        profile = self.engine.profile(["movie:1", "movie:2", "movie:3"])
        self.assertIn("genre:18", profile)
        self.assertIn("genre:878", profile)
        self.assertIn("keyword:12", profile)
        self.assertAlmostEqual(sum(v*v for v in profile.values()), 1.)

    def test_recommendations_deterministic_explained_and_distinct(self):
        seeds = ["movie:1", "movie:2", "movie:3"]
        result = self.engine.recommend(seeds)
        self.assertEqual(result, self.engine.recommend(seeds))
        self.assertEqual(len(result["items"]), 5)
        ids = [r["id"] for r in result["items"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & set(seeds))
        for row in result["items"]:
            self.assertEqual(row["type"], "film")
            self.assertTrue(row["reasons"])
            self.assertTrue(0 <= row["similarity"] <= 1)
            self.assertEqual(len(row["sources"]), 3)
        twin = next(r for r in result["items"] if r["id"] == "movie:4")
        self.assertTrue(any("Keyword 10" in reason for reason in twin["reasons"]))

    def test_all_methods_use_identical_eligible_population(self):
        sizes = [self.engine.recommend(["movie:1"], method=method)["eligible_count"]
                 for method in ["baseline", "weighted_rating", "genre", "content", "popularity"]]
        self.assertEqual(len(set(sizes)), 1)

    def test_search_is_films_only_and_handles_typos(self):
        result = self.engine.search("Space")
        self.assertTrue(result["items"])
        self.assertTrue(all(r["type"] == "film" for r in result["items"]))
        approximate = self.engine.search("Spce Origin")
        self.assertTrue(approximate["approximate"])
        self.assertIn("movie:1", [r["id"] for r in approximate["items"]])
        self.assertEqual(self.engine.search(" ")["items"], [])

    def test_missing_metadata_and_no_candidates_are_explicit(self):
        result = self.engine.recommend(["movie:9"])
        self.assertEqual(result["items"], [])
        self.assertIsNotNone(result["notice"])
        self.assertEqual(self.engine.recommend(["movie:1"], min_votes=1000000)["items"], [])

    def test_header_search_includes_series_without_changing_film_search(self):
        result = self.client.get("/api/search?scope=all&q=Space").get_json()
        self.assertIn("tv:1", [item["id"] for item in result["items"]])
        self.assertTrue(any(item["type"] == "film" for item in result["items"]))
        self.assertNotIn("tv:1", [item["id"] for item in self.client.get("/api/search?q=Space").get_json()["items"]])
        self.assertEqual(self.client.get("/api/search?scope=all&q=x").get_json()["items"], [])
        self.assertEqual(self.client.get("/api/search?scope=all&q=Absent").get_json()["items"], [])
        self.assertEqual(self.client.get("/api/search?scope=all&q=" + "x" * 121).status_code, 400)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.digest)

    def test_invalid_inputs(self):
        for seeds in [[], ["movie:1", "movie:1"], ["movie:999"], ["tv:1"], [True], "movie:1", ["movie:1"]*4]:
            with self.subTest(seeds=seeds), self.assertRaises(ValueError):
                self.engine.recommend(seeds)
        for kwargs in [{"limit": True}, {"limit": 0}, {"min_votes": -1}, {"method": "bad"}, {"diversify": "yes"}]:
            with self.assertRaises(ValueError):
                self.engine.recommend(["movie:1"], **kwargs)

    def test_api_requires_three_films_and_never_mutates_source(self):
        response = self.client.post("/api/recommend", json={"title_ids": ["movie:1", "movie:2", "movie:3"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.get_json()["items"]), 5)
        for body in [{}, [], {"title_ids": ["movie:1"]}, {"title_ids": ["movie:1", "movie:1", "movie:3"]}, {"title_ids": ["movie:1", "movie:2", "tv:1"]}]:
            self.assertEqual(self.client.post("/api/recommend", json=body).status_code, 400)
        self.assertEqual(self.client.get("/api/search?q=Space").status_code, 200)
        self.assertEqual(self.client.get("/api/search?q=" + "x"*121).status_code, 400)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.digest)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from catalogue_tmdb.output import OUTPUT_SCHEMA
from plateforme.discovery import duration_bucket
from plateforme.web import create_app


class DiscoveryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "catalogue # é.sqlite3"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(OUTPUT_SCHEMA)
            db.execute("INSERT INTO metadata VALUES ('metadata',?)", (json.dumps({"classement_du": "2026-09-27"}),))
            for n, kind, rank, year, length, language, score, genre in [
                (1, "film", 2, 2024, 95, "en", 8.0, 28),
                (2, "film", 1, 2001, 130, "fr", 7.5, 28),
                (3, "film", 2, 2022, None, "en", None, 28),
                (4, "film", 3, 1975, 80, "fr", 6.0, 18),
                (5, "serie", 1, 2020, [20, 40, 50], "en", 9.0, 10759),
                (6, "serie", 2, 2015, [], "ja", 8.0, 16),
            ]:
                title_id = f"{'movie' if kind == 'film' else 'tv'}:{n}"
                payload = {"id": title_id, "type": kind, "titres": {"fr": f"Titre {n}"},
                           "genres": [{"id": genre, "nom": "Action" if genre == 28 else "Autre"}],
                           "synopsis": {"fr": "Un synopsis de test."},
                           "duree_minutes": length if kind == "film" else None,
                           "durees_episode_minutes": length if kind == "serie" else [],
                           "langue_originale": language, "serie": {"statut": "Ended"} if kind == "serie" else None,
                           "plateformes_par_pays": {"FR": {"collecte_le": "2026-09-27T12:00:00+00:00", "offres": {"flatrate": [{"id": 8, "nom": "Netflix"}]}}},
                           "moments_conseilles": {"valeur": ["soir"], "confiance": "moyenne"}}
                db.execute("INSERT INTO title VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (title_id, kind, n, f"Titre {n}", None, f"Original {n}", year, 100., rank, score, 300, "futur", "futuriste", "orchestral", None, json.dumps(payload)))
                db.execute("INSERT INTO title_genre VALUES (?,?,?)", (title_id, genre, "Action" if genre == 28 else "Autre"))
                db.execute("INSERT INTO title_moment VALUES (?,?)", (title_id, "soir"))
                db.execute("INSERT INTO title_fts VALUES (?,?,?,?,?,?,?,?)", (title_id, f"Titre {n}", None, None, None, None, None, None))
            for n, provider, name, offer, country in [(1, 8, "Netflix", "flatrate", "FR"), (1, 1796, "Netflix with ads", "flatrate", "FR"), (2, 119, "Amazon Prime Video", "flatrate", "FR"), (3, 337, "Disney Plus", "rent", "FR"), (3, 8, "Netflix", "flatrate", "US"), (4, 35, "Rakuten TV", "ads", "FR"), (1, 531, "Paramount Plus", "flatrate", "FR"), (5, 8, "Netflix", "flatrate", "FR")]:
                title_id = f"{'tv' if n == 5 else 'movie'}:{n}"
                db.execute("INSERT INTO title_provider VALUES (?,?,?,?,?,?)", (title_id, country, offer, provider, name, "2026-09-27"))
        self.digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.app = create_app(self.path)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.service = self.app.extensions["discovery"]

    def discover(self, answers=None, **kwargs):
        response = self.client.post("/api/discover", json={"answers": answers or {}, **kwargs})
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def test_initial_choices_and_no_premature_results(self):
        data = self.discover()
        self.assertEqual([o["values"] for o in data["options"]], [["film"], ["serie"]])
        self.assertEqual(data["total"], 6)
        self.assertFalse(data["show_results"])
        self.assertEqual(data["results"], [])

    def test_genres_respect_type_and_order_is_stable(self):
        film = self.discover({"type": "film"})
        self.assertEqual({v for o in film["options"] for v in o["values"]}, {"28", "18"})
        series = self.discover({"type": "serie"})
        self.assertEqual({v for o in series["options"] for v in o["values"]}, {"10759", "16"})
        result = self.discover({"type": "film", "genre": "28"})
        self.assertEqual([r["id"] for r in result["results"]], ["movie:2", "movie:1", "movie:3"])

    def test_provider_offers_and_variants(self):
        data = self.discover({"type": "film", "genre": "28"})
        values = {v for o in data["options"] for v in o["values"]}
        self.assertEqual(values, {"8", "119", "531"})
        self.assertEqual(self.service.names["platform"]["8"], "Netflix")
        free = self.discover({"type": "film", "genre": "18"})
        self.assertTrue(free["complete"])
        self.assertEqual(free["final_result"]["id"], "movie:4")

    def test_multiple_platforms_are_or_and_can_add_nonoverlapping(self):
        data = self.discover({"type": "film", "genre": "28"}, platforms=["8"])
        self.assertEqual(data["total"], 1)
        self.assertTrue(data["complete"])
        self.assertEqual(data["final_result"]["id"], "movie:1")
        data = self.discover({"type": "film", "genre": "28", "platform": ["8", "119"]})
        self.assertEqual(data["total"], 2)
        self.assertEqual({r["id"] for r in data["results"]}, {"movie:1", "movie:2"})

    def test_legacy_branch_does_not_hide_direct_choices(self):
        data = self.discover({"type": "film", "genre": "28"}, branch=["8", "531"])
        self.assertEqual(data["total"], 3)
        self.assertEqual({v for o in data["options"] for v in o["values"]}, {"8", "119", "531"})
        self.assertEqual(data["selection_mode"], "radial")
        for option in data["options"]:
            self.assertGreater(option["count"], 0)
            self.assertTrue(option["leaf"])
            self.assertEqual(len(option["values"]), 1)

    def test_many_genres_are_all_selectable_in_one_action(self):
        for number in range(100, 119):
            value = str(number)
            self.service.rows[0]["genre"].add(value)
            self.service.allowed["genre"].add(value)
            self.service.names["genre"][value] = f"Genre {number}"
        data = self.discover({"type": "film"})
        self.assertEqual(len(data["options"]), 21)
        self.assertEqual(data["selection_mode"], "radial")
        self.assertTrue(all(len(option["values"]) == 1 for option in data["options"]))
        data = self.discover({"type": "film", "genre": "118"})
        self.assertIsNone(data["step"])
        self.assertEqual(data["completion_reason"], "single_candidate")
        self.assertEqual(data["total"], 1)

    def test_practical_filters_and_unknown_durations(self):
        answers = {"type": "film", "genre": "28", "platform": None, "language": "en", "year": None}
        data = self.discover(answers)
        self.assertEqual(data["step"]["missing_duration"], 1)
        data = self.discover({**answers, "duration": "medium", "rating": "8"})
        self.assertEqual([r["id"] for r in data["results"]], ["movie:1"])
        self.assertIsNone(data["step"])
        self.assertEqual(data["final_result"]["id"], "movie:1")

    def test_series_duration_median_and_status(self):
        self.service.by_id["tv:6"]["genre"].add("10759")
        answers = {"type": "serie", "genre": "10759", "platform": None, "language": None, "year": None, "duration": "medium", "rating": None}
        data = self.discover(answers)
        self.assertTrue(data["complete"])
        self.assertEqual(data["results"][0]["duration_minutes"], 40)
        data = self.discover({**answers, "duration": None})
        self.assertEqual(data["step"]["key"], "status")
        self.assertEqual(data["options"][0]["values"], ["ended"])

    def test_single_result_stops_immediately_and_zero_or_two_do_not(self):
        one = self.discover({"type": "film", "genre": "18"})
        self.assertTrue(one["complete"])
        self.assertEqual(one["completion_reason"], "single_candidate")
        self.assertEqual(one["selection_mode"], "final")
        self.assertIsNone(one["step"])
        self.assertEqual(one["options"], [])
        self.assertEqual(one["results"], [one["final_result"]])
        two = self.discover({"type": "film", "genre": "28", "platform": ["8", "119"]})
        self.assertFalse(two["complete"])
        self.assertIsNone(two["final_result"])
        self.assertEqual(two["total"], 2)
        zero = self.discover({"type": "film", "genre": "28", "platform": ["35"]})
        self.assertFalse(zero["complete"])
        self.assertIsNone(zero["final_result"])

    def test_single_result_also_finishes_before_genre_selection(self):
        self.service.rows = [self.service.by_id["movie:4"]]
        data = self.discover()
        self.assertTrue(data["complete"])
        self.assertTrue(data["show_results"])
        self.assertEqual(data["final_result"]["id"], "movie:4")
        self.assertIsNone(data["step"])

    def test_platforms_are_fixed_top_ten_and_do_not_refill(self):
        for number in range(100, 115):
            value = str(number)
            self.service.names["platform"][value] = f"Provider {number}"
            self.service.allowed["platform"].add(value)
            for row in [r for r in self.service.rows if r["type"] == "film"][:2]:
                row["platform"].add(value)
        initial = self.discover({"type": "film", "genre": "28"})
        self.assertEqual(len(initial["options"]), 10)
        values = [o["values"][0] for o in initial["options"]]
        self.assertEqual([o["count"] for o in initial["options"]], [2] * 10)
        after = self.discover({"type": "film", "genre": "28"}, platforms=[values[0]])
        self.assertEqual(len(after["options"]), 9)
        self.assertEqual([o["values"][0] for o in after["options"]], values[1:])

    def test_five_most_represented_genres_are_featured(self):
        for number in range(100, 110):
            value = str(number)
            self.service.rows[0]["genre"].add(value)
            self.service.allowed["genre"].add(value)
            self.service.names["genre"][value] = f"Genre {number}"
        data = self.discover({"type": "film"})
        self.assertEqual(sum(o["featured"] for o in data["options"]), 5)
        self.assertTrue(all(o["featured"] for o in data["options"][:5]))
        self.assertEqual(data["options"][0]["values"], ["28"])

    def test_duration_boundaries(self):
        for value, kind, expected in [(89, "film", "short"), (90, "film", "medium"), (120, "film", "long"), (150, "film", "epic"), (30, "serie", "short"), (31, "serie", "medium"), (45, "serie", "medium"), (46, "serie", "long"), (61, "serie", "epic"), (None, "serie", None)]:
            self.assertEqual(duration_bucket(value, kind), expected)

    def test_ambience_and_finish_do_not_silently_relax_filters(self):
        answers = {"type": "film", "genre": "28", "platform": None, "language": None, "year": None, "duration": None, "rating": None, "moment": "soir", "era": "futur", "clothing": "futuriste", "music": "orchestral"}
        data = self.discover(answers)
        self.assertTrue(data["complete"])
        self.assertEqual(data["total"], 3)
        self.assertTrue(self.discover({"type": "film", "genre": "28"}, finished=True)["complete"])
        answers["rating"] = "9"
        self.assertEqual(self.discover(answers)["results"], [])

    def test_bad_requests(self):
        for state in [[], {"answers": {"unknown": "value"}}, {"answers": {"type": "invalid"}}, {"answers": {"type": None}}, {"answers": {"genre": "28"}}, {"answers": {}, "branch": ["DROP TABLE"]}, {"answers": {}, "finished": True}, {"answers": {}, "platforms": ["8"]}, {"answers": {}, "branch": [1]}, {"answers": {"type": "film", "status": "ended"}}]:
            with self.subTest(state=state):
                self.assertEqual(self.client.post("/api/discover", json=state).status_code, 400)
        self.assertEqual(self.client.post("/api/discover", data="bad", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post("/api/discover", json={"extra": "x" * 40000}).status_code, 413)

    def test_details_and_static_isolation(self):
        response = self.client.get("/api/titles/movie:1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["synopsis"], "Un synopsis de test.")
        self.assertEqual(response.get_json()["estimates"][0]["confidence"], "moyenne")
        self.assertEqual(self.client.get("/api/titles/movie:999").status_code, 404)
        self.assertEqual(self.client.get("/api/titles/bad-id").status_code, 400)
        for path in ["/", "/assets/style.css", "/assets/selection.css", "/assets/selection-layout.js", "/assets/modes.css", "/assets/modes.js", "/assets/app.js", "/assets/mark.svg", "/api/config"]:
            with self.client.get(path) as static_response:
                self.assertEqual(static_response.status_code, 200)
        for path in ["/.env", "/pyproject.toml", "/data_tmdb/output/catalogue_tmdb_20000.sqlite3", "/assets/../web.py"]:
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])

    def test_database_unchanged_and_missing_database_not_created(self):
        self.discover({"type": "film", "genre": "28"})
        self.client.get("/api/titles/movie:1")
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.digest)
        missing = self.path.parent / "missing.sqlite3"
        with self.assertRaises(FileNotFoundError):
            create_app(missing)
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()

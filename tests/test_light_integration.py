import base64
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing
from unittest.mock import Mock, patch

import test_discovery as fixtures
from test_vision_mood import png
from plateforme.config import ROOT, database_path
from plateforme.light_backend import recommend_original
from plateforme.mood import MoodRecommender
from plateforme.discovery import DiscoveryService


class LightConfigurationTest(unittest.TestCase):
    def test_copied_sources_are_byte_identical_to_recorded_commit(self):
        manifest = json.loads((ROOT / "docs/version_light_sources.json").read_text())
        self.assertEqual(len(manifest["source_commit"]), 40)
        for name, expected in manifest["files"].items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), expected, name)

    def test_two_computers_and_explicit_path_override(self):
        with patch("plateforme.config.load_dotenv"), tempfile.TemporaryDirectory() as folder:
            first, second = Path(folder) / "ordinateur A.sqlite3", Path(folder) / "ordinateur B.sqlite3"
            with patch.dict(os.environ, {"TMDB_DB_PATH": str(first)}):
                self.assertEqual(database_path(), first.resolve())
                self.assertEqual(database_path(second), second.resolve())
            with patch.dict(os.environ, {"TMDB_DB_PATH": str(second)}):
                self.assertEqual(database_path(), second.resolve())

    def test_dotenv_and_relative_path_work_from_another_working_directory(self):
        from dotenv import load_dotenv
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".env").write_text("TMDB_DB_PATH=donnees/catalogue.sqlite3\n")
            with patch("plateforme.config.ROOT", root), patch.dict(os.environ):
                os.environ.pop("TMDB_DB_PATH", None)
                # Windows runners may expose TEMP using an 8.3 alias such as
                # RUNNER~1; production paths are deliberately canonicalized.
                self.assertEqual(database_path(), (root / "donnees/catalogue.sqlite3").resolve())
                self.assertTrue(load_dotenv(root / ".env"))


class LightBackendTest(unittest.TestCase):
    def setUp(self):
        fixtures.DiscoveryTest.setUp(self)

    def test_original_sql_keeps_ids_for_homonymous_films_and_never_writes(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE title SET titre_fr='Même titre', annee=2000 WHERE id IN ('movie:1','movie:2')")
            db.execute("INSERT INTO title_genre VALUES ('movie:1',35,'Comedy')")
            db.execute("INSERT INTO title_genre VALUES ('movie:2',35,'Comedy')")
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        source = recommend_original(self.path, "happy", 10, 50)
        self.assertEqual(set(source["_mauve_id"]), {"movie:1", "movie:2"})
        result = MoodRecommender(DiscoveryService(self.service.repository)).recommend("happy")
        self.assertEqual({row["id"] for row in result["items"]}, {"movie:1", "movie:2"})
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)

    def test_sql_connection_is_read_only_and_closed_on_failure(self):
        connections = []

        def fail(query, db, **kwargs):
            connections.append(db)
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM title")
            raise RuntimeError("échec SQL simulé")

        with patch("pandas.read_sql_query", side_effect=fail):
            with self.assertRaisesRegex(RuntimeError, "échec SQL simulé"):
                recommend_original(self.path, "happy", 10, 50)
        with self.assertRaises(sqlite3.ProgrammingError):
            connections[0].execute("SELECT 1")

    def test_missing_database_is_never_created(self):
        missing = self.path.parent / "absente.sqlite3"
        with self.assertRaises(sqlite3.OperationalError):
            recommend_original(missing, "happy", 10, 50)
        self.assertFalse(missing.exists())

    def scan(self, token=None, **extra):
        return self.client.post("/api/analyze-frame", json={
            "image_base64": base64.b64encode(png()).decode(), "session_id": token, **extra})

    def test_fifteen_frames_accumulate_and_scans_are_isolated(self):
        detector = Mock()

        def detect(image, scores, factor):
            scores["happy"] += 20
            scores["neutral"] += 80
            return "happy"  # 80 * .12 < 20, matching the source's rule.

        detector.analyze_frame.side_effect = detect
        self.app.extensions["emotion_detector"] = detector
        first = self.scan(reset=True).get_json()
        other = self.scan(reset=True).get_json()
        self.assertNotEqual(first["session_id"], other["session_id"])
        token = first["session_id"]
        for count in range(2, 16):
            response = self.scan(token)
            self.assertEqual(response.status_code, 200, response.get_json())
            result = response.get_json()
            self.assertEqual(result["captures_valides"], count)
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["emotion"], "happy")
        self.assertIn("films", result)
        self.assertEqual(self.scan(token).status_code, 400)
        self.assertEqual(self.scan(other["session_id"]).get_json()["captures_valides"], 2)

    def test_no_face_does_not_advance_scan_and_invalid_payload_is_rejected(self):
        detector = Mock()
        detector.analyze_frame.return_value = None
        self.app.extensions["emotion_detector"] = detector
        result = self.scan(reset=True).get_json()
        self.assertEqual((result["status"], result["captures_valides"]), ("no_face", 0))
        for data in ({}, [], {"image_base64": "!!!"}, {"image_base64": 123}):
            self.assertEqual(self.client.post("/api/analyze-frame", json=data).status_code, 400)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import unittest
from io import BytesIO
from contextlib import closing
from unittest.mock import Mock

from PIL import Image

import test_discovery as fixtures
from plateforme.image_catalogue import ImageCatalogue
from plateforme.vision import ModelUnavailable, aggregate_matches, read_image


def png():
    data = BytesIO()
    Image.new("RGB", (100, 100), "white").save(data, format="PNG")
    return data.getvalue()


class VisionMoodTest(unittest.TestCase):
    def setUp(self):
        fixtures.DiscoveryTest.setUp(self)

    def upload(self, path, data=None):
        return self.client.post(path, data={"image": (BytesIO(png() if data is None else data), "test.png")})

    def test_imports_do_not_load_models_or_camera(self):
        # The three root scripts are exact upstream sources with eager imports.
        # Mauve and its adapter must still defer those imports until requested.
        code = "import plateforme.web, src.recognition, plateforme.light_backend, sys; assert not any(m in sys.modules for m in ['torch','cv2','transformers','open_clip','faiss'])"
        subprocess.run([sys.executable, "-B", "-c", code], check=True, capture_output=True)

    def test_upload_validation(self):
        for endpoint in ["/api/identify", "/api/emotion"]:
            self.assertEqual(self.client.post(endpoint).status_code, 400)
            self.assertEqual(self.upload(endpoint, b"not an image").status_code, 400)
            self.assertEqual(self.upload(endpoint, b"x" * (8 * 1024 * 1024 + 1)).status_code, 400)
            self.assertEqual(self.upload(endpoint, b"x" * (10 * 1024 * 1024)).status_code, 413)
        with self.assertRaisesRegex(ValueError, "16 millions"):
            data = BytesIO()
            Image.new("1", (4001, 4000)).save(data, format="PNG")
            read_image(data.getvalue())

    def test_match_aggregation_preserves_original_scoring(self):
        matches = aggregate_matches([{"movie": "dune"}, {"movie": "dune"}, {"movie": "inception"}],
                                    [.9, .5, .8, 99], [0, 1, 2, -1])
        self.assertEqual(matches, [{"movie": "dune", "score": .84}, {"movie": "inception", "score": .8}])

    def test_large_portrait_upload_remains_in_memory(self):
        from flask import request
        with self.app.test_request_context("/api/emotion", method="POST",
                data={"image": (BytesIO(b"x" * 600_000), "portrait.png")}):
            self.app.preprocess_request()
            stream = request.files["image"].stream
            self.assertIsInstance(stream, BytesIO)
            self.assertEqual(len(stream.read()), 600_000)

    def test_identify_api_resolves_catalogue_and_detail(self):
        recognizer = Mock()
        recognizer.identify.return_value = [{"movie": "Original 1", "score": .9}]
        self.app.extensions["image_recognizer"] = recognizer
        response = self.upload("/api/identify")
        self.assertEqual(response.status_code, 200)
        match = response.get_json()["matches"][0]
        self.assertEqual(match["items"][0]["id"], "movie:1")
        self.assertFalse(match["ambiguous"])
        self.assertEqual(self.client.get("/api/titles/movie:1").status_code, 200)
        self.assertEqual(recognizer.identify.call_args.args[0].mode, "RGB")

    def test_homonyms_and_missing_titles_are_explicit(self):
        with self.service.repository._connect() as db:
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
        # Use a fixture-local connection to create a homonym before rebuilding the lookup.
        import sqlite3
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE title SET titre_en='Original 1' WHERE id='movie:2'")
        catalogue = ImageCatalogue(self.service)
        result = catalogue.resolve([{"movie": "Original 1", "score": .8}, {"movie": "Dragon Ball", "score": .7}])
        self.assertTrue(result["matches"][0]["ambiguous"])
        self.assertEqual(len(result["matches"][0]["items"]), 2)
        self.assertEqual(result["matches"][1]["items"], [])
        self.assertIsNotNone(result["matches"][1]["notice"])

    def test_model_unavailable_does_not_break_other_modes(self):
        for key, endpoint, method in [("image_recognizer", "/api/identify", "identify"), ("emotion_detector", "/api/emotion", "detect")]:
            model = Mock()
            getattr(model, method).side_effect = ModelUnavailable("Modèle indisponible")
            self.app.extensions[key] = model
            self.assertEqual(self.upload(endpoint).status_code, 503)
        self.assertEqual(self.client.post("/api/mood", json={"emotion": "neutral"}).status_code, 200)
        self.assertEqual(self.client.post("/api/discover", json={}).status_code, 200)

    def test_emotion_suggestion_and_no_face(self):
        detector = Mock()
        detector.detect.return_value = {"emotion": "sad", "scores": {"sad": .8}, "neutral_factor": .12}
        self.app.extensions["emotion_detector"] = detector
        self.assertEqual(self.upload("/api/emotion").get_json()["emotion"], "sad")
        detector.detect.side_effect = ValueError("Aucun visage détecté")
        self.assertEqual(self.upload("/api/emotion").status_code, 400)

    def test_mood_rules_and_read_only_database(self):
        import sqlite3
        from plateforme.discovery import DiscoveryService
        from plateforme.mood import MoodRecommender
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO title_genre VALUES ('movie:1',35,'Comedy')")
            db.execute("INSERT INTO title_genre VALUES ('movie:2',35,'Comedy')")
            db.execute("INSERT INTO title_genre VALUES ('movie:2',27,'Horror')")
            db.execute("INSERT INTO title_genre VALUES ('movie:3',35,'Comedy')")
            db.execute("UPDATE title SET votes=10 WHERE id='movie:3'")
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        mood = MoodRecommender(DiscoveryService(self.service.repository))
        result = mood.recommend("happy")
        self.assertEqual([r["id"] for r in result["items"]], ["movie:1"])
        for emotion in ["sad", "angry", "neutral"]:
            result = mood.recommend(emotion)
            self.assertEqual(len({r["id"] for r in result["items"]}), len(result["items"]))
            self.assertTrue(all(r["type"] == "film" for r in result["items"]))
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)

    def test_mood_validation_and_headers(self):
        for value in [None, [], {}, {"emotion": "fear"}, {"emotion": []}]:
            response = self.client.post("/api/mood", data=json.dumps(value), content_type="application/json")
            self.assertEqual(response.status_code, 400)
        response = self.client.post("/api/mood", json={"emotion": "sad"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertIn("camera=(self)", response.headers["Permissions-Policy"])
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), self.digest)


if __name__ == "__main__":
    unittest.main()

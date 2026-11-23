from __future__ import annotations

import gzip
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import requests

from catalogue_tmdb.api import ApiClient, details
from catalogue_tmdb.classify import classify
from catalogue_tmdb.config import Paths
from catalogue_tmdb.output import build_outputs, validate
from catalogue_tmdb.package import package_for_drive, restore_package
from catalogue_tmdb.source import candidates
from catalogue_tmdb.work import connect, get_meta, set_meta


class CatalogueTmdbTest(unittest.TestCase):
    def test_ranked_candidates_exclude_adult_and_video(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data = {
                "movie": [{"id": 1, "popularity": 5, "adult": False, "video": False},
                          {"id": 2, "popularity": 99, "adult": True, "video": False},
                          {"id": 3, "popularity": 80, "adult": False, "video": True},
                          {"id": 4, "popularity": 5, "adult": False, "video": False}],
                "tv": [{"id": 10, "popularity": 4}, {"id": 11, "popularity": 100}],
                "adult_tv": [{"id": 11}],
            }
            paths = {}
            for name, rows in data.items():
                paths[name] = root / f"{name}.gz"
                with gzip.open(paths[name], "wt", encoding="utf-8") as file:
                    for row in rows:
                        file.write(json.dumps(row) + "\n")
            ranked = candidates(paths, maximum=10)
            self.assertEqual([item[0] for item in ranked["movie"]], [1, 4])
            self.assertEqual([item[0] for item in ranked["tv"]], [10])

    def test_classifications_are_sourced_even_without_clues(self):
        inferred = classify([], [], {"original": "Unknown"}, {"original": None})
        self.assertEqual(inferred["epoque_representee"]["valeur"], "contemporain")
        self.assertEqual(inferred["ambiance_musicale_suggeree"]["valeur"], "instrumental")
        self.assertTrue(all(item["source"] == "estimé" and item["confiance"] == "faible"
                            for item in inferred.values()))
        explicit = classify([], [{"nom": "jazz"}, {"nom": "western"}], {}, {})
        self.assertEqual(explicit["ambiance_musicale_suggeree"]["valeur"], "jazz")
        self.assertEqual(explicit["esthetique_vestimentaire_suggeree"]["valeur"], "western")

    def test_api_retries_http_429_and_connection_error(self):
        class Response:
            def __init__(self, status):
                self.status_code = status
                self.headers = {"Retry-After": "0"}

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise requests.HTTPError(str(self.status_code))

            def json(self):
                return {"id": 1}

            def close(self):
                pass

        class Session:
            def __init__(self):
                self.calls = 0

            def get(self, *_args, **_kwargs):
                self.calls += 1
                if self.calls == 1:
                    raise requests.ConnectionError("réseau")
                return Response(429 if self.calls == 2 else 200)

        client = ApiClient("test")
        session = Session()
        client._session = lambda: session
        client._pace = lambda: None
        with patch("catalogue_tmdb.api.time.sleep"):
            self.assertEqual(client.get_json("/movie/1"), {"id": 1})
        self.assertEqual(session.calls, 3)

    def test_large_detail_response_falls_back_to_sections(self):
        class Client:
            def get_json(self, path, params=None, *, max_attempts=8):
                if params and "append_to_response" in params:
                    raise requests.ConnectionError("réponse trop lourde")
                if path == "/tv/42":
                    return {"id": 42, "name": "Exemple"}
                if path.endswith("/aggregate_credits"):
                    return {"cast": [{"id": 7, "name": "Acteur"}], "crew": []}
                if path.endswith("/translations"):
                    raise requests.ConnectionError("complément indisponible")
                return {"results": {}}

        result = details(Client(), "tv", 42)
        self.assertEqual(result["aggregate_credits"]["cast"][0]["id"], 7)
        self.assertEqual(result["_missing_appends"], ["translations"])

    def test_json_and_sqlite_share_exact_fiches(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = Paths(Path(temporary))
            paths.prepare()
            db = connect(paths.db)
            try:
                set_meta(db, "snapshot_date", "2026-09-27")
                now = datetime.now(timezone.utc).isoformat()
                for kind, tmdb_id in (("movie", 1), ("tv", 2)):
                    details = {"id": tmdb_id, "original_language": "en",
                               "original_title": "Film" if kind == "movie" else None,
                               "original_name": "Serie" if kind == "tv" else None,
                               "genres": [{"id": 18, "name": "Drame"}], "vote_average": 7.5,
                               "vote_count": 100, "poster_path": "/poster.jpg",
                               "release_date": "2020-01-01" if kind == "movie" else None,
                               "first_air_date": "2021-01-01" if kind == "tv" else None,
                               "translations": {"translations": [{"iso_639_1": "en", "iso_3166_1": "US",
                                                                  "data": {"title": "Film", "name": "Serie",
                                                                           "overview": "A story"}}]},
                               "watch/providers": {"results": {}}, "external_ids": {}}
                    db.execute("INSERT INTO candidate(kind,tmdb_id,rank,popularity,status,details_json,collected_at) "
                               "VALUES (?,?,?,?,?,?,?)",
                               (kind, tmdb_id, 1, 12.0, "done", json.dumps(details), now))
                db.commit()
                build_outputs(db, paths, 1)
                self.assertEqual(validate(paths)["fiches"], 2)
                self.assertEqual(get_meta(db, "snapshot_date"), "2026-09-27")
            finally:
                db.close()

    def test_drive_parts_restore_exact_originals(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = Paths(root / "catalogue")
            paths.prepare()
            paths.json.write_bytes(b'{"titres": []}\n')
            paths.sqlite.write_bytes(b"SQLite test contents" * 100)
            specification = package_for_drive(paths)
            downloads = root / "downloads"
            downloads.mkdir()
            manifest = paths.json.with_name("catalogue_tmdb_20000_drive_manifest.json")
            shutil.copy2(manifest, downloads / manifest.name)
            for archive in specification["archives"]:
                for part in archive["parties"]:
                    shutil.copy2(paths.output / part["nom"], downloads / part["nom"])
            restored = restore_package(downloads / manifest.name, root / "restored")
            self.assertEqual([path.read_bytes() for path in restored],
                             [paths.json.read_bytes(), paths.sqlite.read_bytes()])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from catalogue_tmdb.output import OUTPUT_SCHEMA
from plateforme import CatalogueDatabaseError, CatalogueRepository
from plateforme.catalogue import DEFAULT_DATABASE


class CatalogueRepositoryTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "catalogue # é.sqlite3"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(OUTPUT_SCHEMA)
        self.add_title("movie:1", None, "Avatar", "Avatar", 2009, 2,
                       genres=((878, "Science-Fiction"), (28, "Action")),
                       aliases="Projet Pandora", synopsis="SecretSynopsisUnique")
        self.add_title("movie:2", "Amélie", "Amelie", "Amélie", 2001, 3,
                       genres=((35, "Comédie"), (18, "Drame")))
        self.add_title("movie:3", "Robin Hood", "Robin Hood", "Robin Hood", 2010, 5,
                       genres=((28, "Action"),))
        self.add_title("movie:4", "Robin Hood", "Robin Hood", "Robin Hood", 1973, 5,
                       genres=((28, "Action"),))
        self.add_title("tv:1", "Avatar, le dernier maître de l'air", None,
                       "Avatar: The Last Airbender", 2005, 1,
                       genres=((10759, "Action & Adventure"),))
        self.add_title("movie:5", "\t ", " \n", "Original Only", None, 6)
        self.add_title("movie:6", "Titre français", "English Title", "Original", 2020, 7,
                       genres=((18, "Drame"),))
        self.repo = CatalogueRepository(self.path)

    def add_title(self, title_id, fr, en, original, year, rank, *, genres=(), aliases="", synopsis=None):
        kind, number = title_id.split(":")
        payload = {
            "id": title_id, "type": "film" if kind == "movie" else "serie",
            "titres": {"fr": fr, "en": en, "original": original},
            "genres": [{"id": genre_id, "nom": name} for genre_id, name in genres],
            "synopsis": {"fr": synopsis}, "detail": {"liste": ["é", None, 123]},
        }
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO title VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                title_id, payload["type"], int(number), fr, en, original, year,
                10.0, rank, 7.5, 150, "contemporain", "contemporain", "instrumental",
                None, json.dumps(payload, ensure_ascii=False),
            ))
            db.executemany("INSERT INTO title_genre VALUES (?,?,?)",
                           ((title_id, genre_id, name) for genre_id, name in genres))
            db.execute("INSERT INTO title_fts VALUES (?,?,?,?,?,?,?,?)",
                       (title_id, fr, en, original, synopsis, None, None, aliases))

    def test_default_path_targets_final_catalogue(self):
        self.assertEqual(DEFAULT_DATABASE.parts[-3:],
                         ("data_tmdb", "output", "catalogue_tmdb_20000.sqlite3"))
        with patch("plateforme.catalogue.DEFAULT_DATABASE", self.path), \
             patch("plateforme.config.load_dotenv"), \
             patch.dict("os.environ", {"TMDB_DB_PATH": ""}):
            self.assertEqual(CatalogueRepository().db_path, self.path.resolve())

    def test_title_fallbacks_and_lightweight_fields(self):
        page = self.repo.list_titles()
        titles = {item["id"]: item["titre"] for item in page["items"]}
        self.assertEqual(titles["movie:1"], "Avatar")
        self.assertEqual(titles["movie:5"], "Original Only")
        self.assertEqual(titles["movie:6"], "Titre français")
        for item in page["items"]:
            self.assertEqual(set(item), {"id", "type", "titre", "annee", "note", "votes", "poster_url"})

    def test_homonyms_are_separate_and_stable(self):
        items = self.repo.search_titles("Robin Hood")["items"]
        self.assertEqual([item["id"] for item in items], ["movie:3", "movie:4"])
        self.assertEqual([item["annee"] for item in items], [2010, 1973])

    def test_search_accents_case_prefixes_and_aliases(self):
        for query, expected in (("aMeLiE", "movie:2"), ("Ame\u0301lie", "movie:2"),
                                ("Projet Pand", "movie:1"), ("Origina", "movie:5"),
                                ("  AVAT  ", "movie:1")):
            with self.subTest(query=query):
                self.assertIn(expected, [item["id"] for item in self.repo.search_titles(query)["items"]])

    def test_only_last_search_word_is_a_prefix(self):
        self.assertEqual(self.repo.search_titles("Pro Pand")["items"], [])
        self.assertEqual(self.repo.search_titles("Projet Pand")["items"][0]["id"], "movie:1")

    def test_search_does_not_match_synopses(self):
        self.assertEqual(self.repo.search_titles("SecretSynopsisUnique")["items"], [])

    def test_search_type_filter(self):
        self.assertEqual([item["id"] for item in self.repo.search_titles("Avatar", type="film")["items"]],
                         ["movie:1"])
        self.assertEqual([item["id"] for item in self.repo.search_titles("Avatar", type="serie")["items"]],
                         ["tv:1"])

    def test_empty_search_and_no_results(self):
        for query in ("", " \t\n", '"*():_-', "IntrouvableDansCeCatalogue"):
            with self.subTest(query=query):
                self.assertEqual(self.repo.search_titles(query, limit=2, offset=3),
                                 {"items": [], "limit": 2, "offset": 3, "has_more": False})

    def test_special_characters_are_not_fts_or_sql_operators(self):
        for query in ('"Avatar"*', "Avatar; --", "(Avatar)"):
            with self.subTest(query=query):
                self.assertEqual(self.repo.search_titles(query, type="film")["items"][0]["id"], "movie:1")
        for query in ("Avatar OR Amelie", "NEAR(Avatar)", "titre_fr:Avatar", "' OR 1=1 --",
                      "Avatar'; DROP TABLE title; --"):
            with self.subTest(query=query):
                self.assertEqual(self.repo.search_titles(query)["items"], [])
        self.assertIsNotNone(self.repo.get_title("movie:1"))

    def test_pagination_and_exact_last_page(self):
        first = self.repo.list_titles(limit=3)
        second = self.repo.list_titles(limit=3, offset=3)
        third = self.repo.list_titles(limit=3, offset=6)
        self.assertTrue(first["has_more"])
        self.assertTrue(second["has_more"])
        self.assertFalse(third["has_more"])
        ids = [item["id"] for page in (first, second, third) for item in page["items"]]
        self.assertEqual(ids, ["tv:1", "movie:1", "movie:2", "movie:3", "movie:4", "movie:5", "movie:6"])
        self.assertFalse(self.repo.list_titles(type="film", limit=3, offset=3)["has_more"])
        self.assertEqual(self.repo.list_titles(offset=100)["items"], [])

    def test_search_pagination(self):
        first = self.repo.search_titles("Robin", limit=1)
        second = self.repo.search_titles("Robin", limit=1, offset=1)
        self.assertTrue(first["has_more"])
        self.assertFalse(second["has_more"])
        self.assertEqual(first["items"][0]["id"], "movie:3")
        self.assertEqual(second["items"][0]["id"], "movie:4")

    def test_combined_filters_and_inclusive_year_bounds(self):
        items = self.repo.list_titles(type="film", genre_id=28, year_min=2009, year_max=2010)["items"]
        self.assertEqual([item["id"] for item in items], ["movie:1", "movie:3"])
        self.assertEqual(self.repo.list_titles(type="serie", genre_id=28)["items"], [])
        self.assertEqual(self.repo.list_titles(genre_id=999)["items"], [])
        self.assertEqual(self.repo.list_titles(year_max=1973)["items"][0]["id"], "movie:4")
        self.assertNotIn("movie:5", [item["id"] for item in self.repo.list_titles(year_min=1)["items"]])

    def test_genres_are_unique_and_filtered_by_type(self):
        all_genres = self.repo.list_genres()
        self.assertEqual(len(all_genres), 5)
        self.assertEqual(len({genre["id"] for genre in all_genres}), 5)
        self.assertEqual(self.repo.list_genres(type="serie"), [{"id": 10759, "nom": "Action & Adventure"}])
        self.assertNotIn(10759, [genre["id"] for genre in self.repo.list_genres(type="film")])

    def test_detail_returns_original_payload_and_missing_returns_none(self):
        payload = self.repo.get_title("movie:1")
        self.assertEqual(payload["detail"], {"liste": ["é", None, 123]})
        self.assertIsNone(payload["titres"]["fr"])
        self.assertIsNone(self.repo.get_title("movie:999999"))

    def test_lists_never_load_payload_json(self):
        statements = []
        original_connect = sqlite3.connect

        def traced_connect(*args, **kwargs):
            db = original_connect(*args, **kwargs)
            db.set_trace_callback(statements.append)
            return db

        with patch("plateforme.catalogue.sqlite3.connect", side_effect=traced_connect), \
                patch("plateforme.catalogue.json.loads", side_effect=AssertionError("JSON décodé")):
            self.repo.search_titles("Avatar")
            self.repo.list_titles()
            self.repo.list_genres()
        self.assertTrue(statements)
        self.assertFalse(any("payload_json" in statement for statement in statements))

    def test_invalid_parameters(self):
        for method in (self.repo.search_titles, self.repo.list_titles):
            args = ("Avatar",) if method.__name__ == "search_titles" else ()
            for kwargs in ({"type": "movie"}, {"limit": 0}, {"limit": 101}, {"limit": True},
                           {"limit": 1.5}, {"limit": "10"}, {"offset": -1}, {"offset": False},
                           {"offset": 1.5}, {"offset": 2**63}):
                with self.subTest(method=method.__name__, kwargs=kwargs), self.assertRaises(ValueError):
                    method(*args, **kwargs)
        for kwargs in ({"genre_id": 0}, {"genre_id": True}, {"genre_id": 2**63},
                       {"year_min": 2020, "year_max": 2000}, {"year_min": "2000"},
                       {"year_max": True}, {"year_min": 0}, {"year_max": 10000}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.repo.list_titles(**kwargs)
        with self.assertRaises(ValueError):
            self.repo.search_titles(None)
        with self.assertRaises(ValueError):
            self.repo.list_genres(type="movie")
        for title_id in (None, "", "Avatar", "movie:0", "movie:01", "movie:-1", "movie:1 OR 1=1"):
            with self.subTest(title_id=title_id), self.assertRaises(ValueError):
                self.repo.get_title(title_id)

    def test_read_only_mode_and_unchanged_file(self):
        before = hashlib.sha256(self.path.read_bytes()).digest()
        with self.repo._connect() as db:
            db.execute("PRAGMA query_only=OFF")
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM title")
        self.repo.search_titles("Avatar")
        self.repo.get_title("movie:1")
        self.repo.list_titles()
        self.repo.list_genres()
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).digest(), before)

    def test_connections_are_closed_even_after_errors(self):
        connections = []
        original_connect = sqlite3.connect

        def tracked_connect(*args, **kwargs):
            db = original_connect(*args, **kwargs)
            connections.append(db)
            return db

        with patch("plateforme.catalogue.sqlite3.connect", side_effect=tracked_connect):
            repo = CatalogueRepository(self.path)
            repo.search_titles("Avatar")
            repo.get_title("movie:1")
            repo.list_titles()
            repo.list_genres()
            with self.assertRaises(CatalogueDatabaseError):
                with repo._connect() as db:
                    db.execute("SELECT * FROM table_absente")
        self.assertEqual(len(connections), 6)
        for db in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")

    def test_missing_database_is_not_created(self):
        path = self.path.parent / "absent" / "catalogue.sqlite3"
        with self.assertRaisesRegex(FileNotFoundError, "introuvable"):
            CatalogueRepository(path)
        self.assertFalse(path.exists())
        self.assertFalse(path.parent.exists())

    def test_invalid_file_and_incompatible_schema(self):
        bad_file = self.path.parent / "texte.sqlite3"
        bad_file.write_text("Ce fichier n'est pas SQLite", encoding="utf-8")
        with self.assertRaises(CatalogueDatabaseError):
            CatalogueRepository(bad_file)
        empty_db = self.path.parent / "vide.sqlite3"
        with closing(sqlite3.connect(empty_db)):
            pass
        with self.assertRaisesRegex(CatalogueDatabaseError, "incompatible"):
            CatalogueRepository(empty_db)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("ALTER TABLE title RENAME COLUMN poster_url TO affiche")
        with self.assertRaisesRegex(CatalogueDatabaseError, "poster_url"):
            CatalogueRepository(self.path)

    def test_fts_table_is_required(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE title_fts")
            db.execute("CREATE TABLE title_fts (id, titre_fr, titre_en, titre_original, aliases)")
        with self.assertRaisesRegex(CatalogueDatabaseError, "FTS5"):
            CatalogueRepository(self.path)

    def test_invalid_detail_json_is_reported(self):
        for payload in ("{", "[]", "null"):
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("UPDATE title SET payload_json=? WHERE id='movie:1'", (payload,))
            with self.subTest(payload=payload), self.assertRaisesRegex(CatalogueDatabaseError, "movie:1"):
                self.repo.get_title("movie:1")


if __name__ == "__main__":
    unittest.main()

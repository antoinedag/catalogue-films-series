from __future__ import annotations

import bz2
import gzip
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import requests

from catalogue.config import Paths
from catalogue.drive import verify_remote
from catalogue.export import compute_popularity, export_json, package_posters
from catalogue.imdb import import_ratings
from catalogue.net import HttpClient, download_resumable
from catalogue.store import connect
from catalogue.tmdb import verify_identity
from catalogue.validate import validate_json
from catalogue.wikidata import build_classes, import_titles
from catalogue.wikipedia import extract_lead


def statement(value, value_type="wikibase-entityid"):
    return {"rank": "normal", "mainsnak": {"snaktype": "value", "datavalue": {
        "type": value_type, "value": value}}}


def q(qid):
    return {"entity-type": "item", "numeric-id": int(qid[1:]), "id": qid}


def entity(qid, *, classes=(), parent=(), title=None, imdb=None, tmdb=None, kind="film"):
    claims = {}
    if classes:
        claims["P31"] = [statement(q(v)) for v in classes]
    if parent:
        claims["P279"] = [statement(q(v)) for v in parent]
    if imdb:
        claims["P345"] = [statement(imdb, "string")]
    if tmdb:
        claims["P4983" if kind == "serie" else "P4947"] = [statement(str(tmdb), "string")]
    return {"id": qid, "type": "item", "claims": claims,
            "labels": {"fr": {"language": "fr", "value": title or qid},
                       "ja": {"language": "ja", "value": "テスト"}},
            "descriptions": {"fr": {"language": "fr", "value": "Œuvre de test"}},
            "aliases": {}, "sitelinks": {"frwiki": {"site": "frwiki", "title": title or qid}}}


class PipelineTest(unittest.TestCase):
    def test_download_resumes_after_stream_disconnect(self):
        class Response:
            status_code = 206

            def __init__(self, start):
                self.headers = {"Content-Range": f"bytes {start}-5/6"}
                self.start = start

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def iter_content(self, chunk_size):
                if self.start == 0:
                    yield b"abc"
                    raise requests.exceptions.ChunkedEncodingError("connexion interrompue")
                yield b"def"

        class Client:
            class Session:
                @staticmethod
                def head(*_, **__):
                    class Head:
                        headers = {"Content-Length": "6", "ETag": '"v1"'}

                        def raise_for_status(self):
                            pass

                    return Head()

            session = Session()

            def get(self, url, *, headers, **_):
                start = int(headers["Range"].split("=", 1)[1].split("-", 1)[0])
                return Response(start)

        with tempfile.TemporaryDirectory() as temp, patch("catalogue.net.time.sleep"):
            target = Path(temp) / "data.bin"
            download_resumable(Client(), "https://example.org/data", target,
                               expected_md5="e80b5017098950fc58aad83c8c14978e")
            self.assertEqual(target.read_bytes(), b"abcdef")
            self.assertTrue(target.with_name(target.name + ".verified.json").is_file())
            target.write_bytes(b"abcdeg")
            with self.assertRaises(ValueError):
                download_resumable(Client(), "https://example.org/data", target,
                                   expected_md5="e80b5017098950fc58aad83c8c14978e")

    def test_mediawiki_maxlag_is_retried(self):
        class Response:
            headers = {}

            def __init__(self, data):
                self.data = data

            def json(self):
                return self.data

            def close(self):
                pass

        client = HttpClient()
        answers = iter([Response({"error": {"code": "maxlag"}}), Response({"ok": True})])
        with patch.object(client, "get", side_effect=lambda *args, **kwargs: next(answers)), \
             patch("catalogue.net.time.sleep") as sleep:
            self.assertEqual(client.json("https://www.wikidata.org/w/api.php"), {"ok": True})
            sleep.assert_called_once()

    def test_drive_readback_rejects_wrong_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            local = Path(temp) / "catalogue.json"
            local.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                verify_remote(local, {"Size": 2, "Hashes": {"MD5": "incorrect"}}, "real")

    def test_tmdb_identity_rejects_conflicting_ids(self):
        wikidata = {"id": "Q25188", "type": "film", "titres": {"en": "Inception"},
                    "alias": {}, "faits": {"dates_sortie": []}}
        self.assertFalse(verify_identity(wikidata, {"title": "Inception", "external_ids": {
            "wikidata_id": "Q999"}}, "tt1375666"))
        self.assertTrue(verify_identity(wikidata, {"title": "Inception", "external_ids": {
            "wikidata_id": "Q25188", "imdb_id": "tt1375666"}}, "tt1375666"))

    def test_small_catalogue_from_dump_to_valid_json(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = Paths(Path(temp))
            paths.prepare()
            entities = [
                entity("Q11424"), entity("Q5398426"),
                entity("Q1000", parent=["Q11424"]),
                entity("Q2000", parent=["Q5398426"]),
                entity("Q3000", classes=["Q1000"], title="Film test", imdb="tt0000001", tmdb=101),
                entity("Q4000", classes=["Q2000"], title="Série test", imdb="tt0000002", tmdb=202, kind="serie"),
                entity("Q5000", classes=["Q1"], title="Autre œuvre"),
                entity("Q6000", classes=["Q11424", "Q21191270"], title="Épisode à exclure"),
            ]
            with bz2.open(paths.wikidata, "wb") as file:
                file.write(b"[\n")
                for index, item in enumerate(entities):
                    file.write(json.dumps(item, ensure_ascii=False).encode() + (b",\n" if index < len(entities)-1 else b"\n"))
                file.write(b"]\n")
            with gzip.open(paths.imdb_ratings, "wt", encoding="utf-8") as file:
                file.write("tconst\taverageRating\tnumVotes\n")
                file.write("tt0000001\t8.5\t1000\n")
                file.write("tt0000002\t7.5\t500\n")
            db = connect(paths.db)
            try:
                build_classes(db, paths.wikidata, max_entities=3)
                self.assertGreaterEqual(build_classes(db, paths.wikidata), 4)
                self.assertEqual(import_titles(db, paths.wikidata, max_entities=5), 1)
                self.assertEqual(import_titles(db, paths.wikidata), 2)
                self.assertEqual(import_ratings(db, paths.imdb_ratings), 2)
                now = datetime.now(timezone.utc).isoformat()
                for qid, tmdb_id, kind in (("Q3000", 101, "film"), ("Q4000", 202, "serie")):
                    poster = qid + ".jpg"
                    (paths.posters / poster).write_bytes(b"fake jpeg fixture")
                    details = {"id": tmdb_id, "poster_path": "/poster.jpg", "genres": [{"id": 18, "name": "Drame"}],
                               "release_date": "2020-01-01" if kind == "film" else None,
                               "first_air_date": "2020-01-01" if kind == "serie" else None,
                               "runtime": 100 if kind == "film" else None,
                               "budget": 1000 if kind == "film" else None,
                               "number_of_seasons": 2 if kind == "serie" else None,
                               "number_of_episodes": 12 if kind == "serie" else None,
                               "external_ids": {"wikidata_id": qid}, "credits": {"cast": [], "crew": []}}
                    db.execute("UPDATE title SET tmdb_id=?,tmdb_json=?,tmdb_at=?,poster_file=? WHERE id=?",
                               (tmdb_id, json.dumps(details), now, poster, qid))
                db.commit()
                package_posters(db, paths)
                compute_popularity(db)
                output = export_json(db, paths)
                self.assertEqual(validate_json(output, paths.output)["fiches"], 2)
                data = json.loads(output.read_text("utf-8"))
                self.assertEqual({v["id"] for v in data["titres"]}, {"Q3000", "Q4000"})
                self.assertEqual(data["titres"][0]["titres"]["ja"], "テスト")
                self.assertTrue(all(v["affiche"]["archive"] == "affiches_0001.zip" for v in data["titres"]))
                movie = next(v for v in data["titres"] if v["type"] == "film")
                self.assertEqual(movie["budget"]["montant"], 1000)
                self.assertIsNone(movie["budget"]["devise"])
            finally:
                db.close()

    def test_lead_excludes_infobox_and_references(self):
        html = ('<div class="mw-parser-output"><table class="infobox"><tr><td>Ignorez cette phrase longue.'
                '</td></tr></table><p>Un film raconte une longue histoire documentée, avec plusieurs personnages.'
                '<sup class="reference">[1]</sup></p></div>')
        self.assertEqual(extract_lead(html),
                         "Un film raconte une longue histoire documentée, avec plusieurs personnages.")


if __name__ == "__main__":
    unittest.main()

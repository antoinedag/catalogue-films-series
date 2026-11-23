from __future__ import annotations

import json
import logging
import os
import sqlite3
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from .config import TMDB_TTL_DAYS
from .net import HttpClient
from .store import dump_json

LOG = logging.getLogger(__name__)
API = "https://api.themoviedb.org/3"
IMAGES = "https://image.tmdb.org/t/p/w500"


def client_from_env() -> HttpClient:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    token = os.environ.get("TMDB_READ_TOKEN")
    if not token and os.name == "nt":
        # Une variable utilisateur créée pendant que Codex est ouvert n'est pas
        # propagée à son processus parent ; la lire directement dans le registre.
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                token = winreg.QueryValueEx(key, "TMDB_READ_TOKEN")[0]
        except (OSError, ImportError):
            pass
    if not token:
        raise RuntimeError("Renseigner TMDB_READ_TOKEN dans le fichier .env du projet ou dans l'environnement.")
    return HttpClient(min_interval=0.15, token=token)


def _tmdb_kind(kind: str) -> str:
    return "tv" if kind == "serie" else "movie"


def _year(wikidata: dict[str, Any]) -> int | None:
    for value in wikidata["faits"]["dates_sortie"]:
        if isinstance(value, dict):
            try:
                return int(value["valeur"][1:5])
            except (KeyError, ValueError):
                pass
    return None


def _candidate_matches(wikidata: dict[str, Any], candidate: dict[str, Any]) -> bool:
    expected = _year(wikidata)
    date = candidate.get("first_air_date") or candidate.get("release_date") or ""
    if expected and date:
        try:
            if abs(expected - int(date[:4])) > 1:
                return False
        except ValueError:
            return False
    return True


def find_id(client: HttpClient, wikidata: dict[str, Any], imdb_id: str | None) -> int | None:
    kind = _tmdb_kind(wikidata["type"])
    for external_id, source in ((wikidata["id"], "wikidata_id"), (imdb_id, "imdb_id")):
        if not external_id:
            continue
        result = client.json(f"{API}/find/{external_id}", params={"external_source": source})
        candidates = result.get(f"{kind}_results", [])
        matching = [v for v in candidates if _candidate_matches(wikidata, v)]
        if len(matching) == 1:
            return int(matching[0]["id"])
    return None


def fetch_details(client: HttpClient, kind: str, tmdb_id: int) -> dict[str, Any]:
    section = _tmdb_kind(kind)
    appends = ("aggregate_credits,keywords,content_ratings,watch/providers,videos,external_ids"
               if section == "tv" else
               "credits,keywords,release_dates,watch/providers,videos,external_ids")
    return client.json(f"{API}/{section}/{tmdb_id}", params={
        "language": "fr-FR", "append_to_response": appends,
    })


def verify_identity(wikidata: dict[str, Any], details: dict[str, Any], imdb_id: str | None) -> bool:
    external = details.get("external_ids") or {}
    if external.get("wikidata_id") and external["wikidata_id"] != wikidata["id"]:
        return False
    if imdb_id and external.get("imdb_id") and external["imdb_id"] != imdb_id:
        return False
    if not _candidate_matches(wikidata, details):
        return False
    if external.get("wikidata_id") == wikidata["id"] or imdb_id and external.get("imdb_id") == imdb_id:
        return True
    def normalize(value: str) -> str:
        return "".join(c for c in unicodedata.normalize("NFKD", value).casefold()
                       if c.isalnum())
    known = {normalize(v) for v in wikidata["titres"].values()}
    known.update(normalize(v) for aliases in wikidata["alias"].values() for v in aliases)
    actual = {normalize(v) for v in (details.get("title"), details.get("name"),
                                     details.get("original_title"), details.get("original_name")) if v}
    return bool(known.intersection(actual))


def download_poster(client: HttpClient, qid: str, poster_path: str, directory: Path,
                    *, force: bool = False) -> str:
    # Les posters TMDB ont habituellement une extension .jpg ou .png.
    extension = Path(poster_path).suffix.lower()
    if extension not in (".jpg", ".jpeg", ".png", ".webp"):
        extension = ".jpg"
    filename = qid + extension
    destination = directory / filename
    if not force and destination.exists() and destination.stat().st_size > 0:
        return filename
    temp = destination.with_suffix(destination.suffix + ".part")
    try:
        with client.get(IMAGES + poster_path, stream=True) as response:
            if not response.headers.get("Content-Type", "").startswith("image/"):
                raise ValueError(f"Affiche non-image pour {qid}")
            with temp.open("wb") as file:
                total = 0
                for chunk in response.iter_content(1024 * 1024):
                    total += len(chunk)
                    if total > 15 * 1024 * 1024:
                        raise ValueError(f"Affiche de taille excessive pour {qid}")
                    file.write(chunk)
        if temp.stat().st_size == 0:
            raise ValueError(f"Affiche vide pour {qid}")
        with temp.open("rb") as file:
            signature = file.read(12)
        if not (signature.startswith(b"\xff\xd8\xff") or signature.startswith(b"\x89PNG\r\n\x1a\n")
                or signature.startswith(b"RIFF") and signature[8:12] == b"WEBP"):
            raise ValueError(f"Format d'affiche non reconnu pour {qid}")
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)
    return filename


def enrich_titles(db: sqlite3.Connection, client: HttpClient, posters: Path,
                  *, limit: int | None = None, refresh: bool = False) -> dict[str, int]:
    posters.mkdir(parents=True, exist_ok=True)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=TMDB_TTL_DAYS)).isoformat()
    query = "SELECT id,kind,wikidata_json,imdb_id,tmdb_id,tmdb_at,poster_file FROM title"
    if refresh:
        query += " WHERE tmdb_at IS NULL OR tmdb_at < ?"
        args: tuple[Any, ...] = (cutoff,)
    else:
        query += " WHERE tmdb_at IS NULL"
        args = ()
    query += " ORDER BY sitelinks_count DESC, id LIMIT 100"
    counts = {"processed": 0, "with_poster": 0, "unmatched": 0}
    while limit is None or counts["processed"] < limit:
        rows = db.execute(query, args).fetchall()
        if not rows:
            break
        for qid, kind, wikidata_json, imdb_id, tmdb_id, _, old_poster in rows:
            if limit is not None and counts["processed"] >= limit:
                break
            wikidata = json.loads(wikidata_json)
            candidate_field = "tmdb_series" if kind == "serie" else "tmdb_films"
            candidates = [tmdb_id] if tmdb_id else []
            for raw in wikidata["faits"][candidate_field]:
                try:
                    candidate_id = int(raw)
                except (TypeError, ValueError):
                    continue
                if candidate_id not in candidates:
                    candidates.append(candidate_id)
            matches: list[tuple[int, dict[str, Any]]] = []
            for candidate_id in candidates:
                try:
                    result = fetch_details(client, kind, candidate_id)
                except requests.HTTPError as error:
                    if error.response is None or error.response.status_code != 404:
                        raise
                    continue
                if verify_identity(wikidata, result, imdb_id):
                    matches.append((candidate_id, result))
            if not matches:
                found_id = find_id(client, wikidata, imdb_id)
                if found_id and found_id not in candidates:
                    try:
                        result = fetch_details(client, kind, found_id)
                    except requests.HTTPError as error:
                        if error.response is None or error.response.status_code != 404:
                            raise
                    else:
                        if verify_identity(wikidata, result, imdb_id):
                            matches.append((found_id, result))
            status = "matched" if len(matches) == 1 else "unmatched"
            tmdb_id, details = matches[0] if status == "matched" else (None, None)
            filename = None
            if status == "matched" and details.get("poster_path"):
                try:
                    filename = download_poster(client, qid, details["poster_path"], posters, force=refresh)
                except (requests.RequestException, ValueError) as error:
                    LOG.warning("Affiche indisponible pour %s : %s", qid, error)
            if status == "matched" and filename:
                counts["with_poster"] += 1
            if status == "unmatched":
                counts["unmatched"] += 1
            now = datetime.now(timezone.utc).isoformat()
            resolved_imdb = imdb_id or ((details.get("external_ids") or {}).get("imdb_id") if status == "matched" else None)
            db.execute("""UPDATE title SET tmdb_id=?,tmdb_json=?,tmdb_at=?,poster_file=?,match_status=?,
                          imdb_id=? WHERE id=?""", (tmdb_id, dump_json(details) if status == "matched" else None,
                                                 now, filename, status, resolved_imdb, qid))
            db.commit()
            if old_poster and old_poster != filename and Path(old_poster).name == old_poster:
                (posters / old_poster).unlink(missing_ok=True)
            counts["processed"] += 1
            if counts["processed"] % 100 == 0:
                LOG.info("TMDB : %s traités, %s affiches", counts["processed"], counts["with_poster"])
    return counts

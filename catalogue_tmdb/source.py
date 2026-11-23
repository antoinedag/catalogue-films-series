from __future__ import annotations

import gzip
import heapq
import json
import logging
import math
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

import requests

from .api import USER_AGENT
from .config import EXPORTS, MAX_CANDIDATES, Paths


LOG = logging.getLogger(__name__)


def export_names(day: date) -> dict[str, str]:
    suffix = day.strftime("%m_%d_%Y")
    return {"movie": f"movie_ids_{suffix}.json.gz",
            "tv": f"tv_series_ids_{suffix}.json.gz",
            "adult_tv": f"adult_tv_series_ids_{suffix}.json.gz"}


def latest_common_date(session: requests.Session, *, now: datetime | None = None) -> date:
    now = now or datetime.now(timezone.utc)
    newest = now.date() if now.hour >= 8 else now.date() - timedelta(days=1)
    for days_back in range(8):
        day = newest - timedelta(days=days_back)
        names = export_names(day)
        responses = [session.head(f"{EXPORTS}/{name}", timeout=(15, 45)) for name in names.values()]
        if all(r.status_code == 200 and int(r.headers.get("Content-Length", "0")) > 0 for r in responses):
            return day
    raise RuntimeError("Aucune date commune disponible pour les trois exports TMDB récents.")


def download_exports(paths: Paths, day: date, session: requests.Session) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for kind, name in export_names(day).items():
        destination = paths.raw / name
        url = f"{EXPORTS}/{name}"
        for attempt in range(5):
            head = session.head(url, timeout=(15, 45))
            head.raise_for_status()
            expected = int(head.headers["Content-Length"])
            if destination.is_file() and destination.stat().st_size == expected:
                files[kind] = destination
                break
            partial = destination.with_name(destination.name + ".part")
            try:
                with session.get(url, stream=True, timeout=(20, 90)) as response:
                    response.raise_for_status()
                    with partial.open("wb") as output:
                        for chunk in response.iter_content(1024 * 1024):
                            if chunk:
                                output.write(chunk)
                if partial.stat().st_size != expected:
                    raise ValueError(f"Export TMDB incomplet : {name}")
                os.replace(partial, destination)
                files[kind] = destination
                LOG.info("Export téléchargé : %s (%s octets)", name, expected)
                break
            except (requests.RequestException, OSError, ValueError):
                partial.unlink(missing_ok=True)
                if attempt == 4:
                    raise
                time.sleep(min(2 ** attempt, 15))
        else:
            raise RuntimeError(f"Téléchargement impossible : {name}")
    return files


def iter_export(path: Path) -> Iterator[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as source:
        for line in source:
            if line.strip():
                item = json.loads(line)
                if isinstance(item, dict):
                    yield item


def candidates(files: dict[str, Path], maximum: int = MAX_CANDIDATES) -> dict[str, list[tuple[int, float]]]:
    adult_tv = {int(item["id"]) for item in iter_export(files["adult_tv"]) if item.get("id") is not None}
    result: dict[str, list[tuple[int, float]]] = {}
    for kind in ("movie", "tv"):
        heap: list[tuple[float, int, int]] = []
        eligible = 0
        for item in iter_export(files[kind]):
            try:
                tmdb_id = int(item["id"])
                popularity = float(item["popularity"])
            except (KeyError, TypeError, ValueError):
                continue
            if tmdb_id <= 0 or not math.isfinite(popularity):
                continue
            if kind == "movie" and (item.get("adult") or item.get("video")):
                continue
            if kind == "tv" and tmdb_id in adult_tv:
                continue
            eligible += 1
            key = (popularity, -tmdb_id, tmdb_id)
            if len(heap) < maximum:
                heapq.heappush(heap, key)
            elif key > heap[0]:
                heapq.heapreplace(heap, key)
        ordered = sorted(heap, key=lambda entry: (-entry[0], entry[2]))
        result[kind] = [(tmdb_id, popularity) for popularity, _, tmdb_id in ordered]
        LOG.info("%s : %s candidats retenus sur %s titres admissibles", kind, len(ordered), eligible)
    return result


def public_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session

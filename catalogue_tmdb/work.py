from __future__ import annotations

import json
import logging
import sqlite3
import gzip
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path

from .api import ApiClient, details, read_token
from .compact import compact_details
from .config import DEFAULT_TARGET, Paths
from .source import candidates, download_exports, latest_common_date, public_session


LOG = logging.getLogger(__name__)
SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS candidate (
    kind TEXT NOT NULL CHECK(kind IN ('movie','tv')),
    tmdb_id INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    popularity REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','done','skipped')),
    details_json TEXT,
    collected_at TEXT,
    skip_reason TEXT,
    PRIMARY KEY(kind,tmdb_id),
    UNIQUE(kind,rank)
);
CREATE INDEX IF NOT EXISTS candidate_rank ON candidate(kind,rank);
CREATE INDEX IF NOT EXISTS candidate_status ON candidate(kind,status,rank);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.executescript(SCHEMA)
    db.execute("PRAGMA busy_timeout=30000")
    return db


def get_meta(db: sqlite3.Connection, key: str) -> str | None:
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def set_meta(db: sqlite3.Connection, key: str, value: str) -> None:
    db.execute("INSERT INTO meta(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, value))
    db.commit()


def setup_snapshot(db: sqlite3.Connection, paths: Paths, *, refresh: bool = False) -> date:
    previous = get_meta(db, "snapshot_date")
    session = public_session()
    day = latest_common_date(session) if refresh or not previous else date.fromisoformat(previous)
    if previous == day.isoformat() and not refresh and db.execute("SELECT 1 FROM candidate LIMIT 1").fetchone():
        return day
    files = download_exports(paths, day, session)
    try:
        ranked = candidates(files)
    except (OSError, EOFError, gzip.BadGzipFile, json.JSONDecodeError):
        LOG.warning("Export TMDB local illisible ; nouveau téléchargement du petit jeu d'identifiants")
        for path in files.values():
            path.unlink(missing_ok=True)
        ranked = candidates(download_exports(paths, day, session))
    if any(len(items) < DEFAULT_TARGET for items in ranked.values()):
        raise RuntimeError("Les exports ne contiennent pas assez de candidats pour 10 000 titres par type.")
    db.execute("BEGIN")
    try:
        db.execute("DELETE FROM candidate")
        for kind, items in ranked.items():
            db.executemany("INSERT INTO candidate(kind,tmdb_id,rank,popularity) VALUES (?,?,?,?)",
                           ((kind, tmdb_id, rank, popularity)
                            for rank, (tmdb_id, popularity) in enumerate(items, 1)))
        db.execute("INSERT INTO meta(key,value) VALUES ('snapshot_date',?) "
                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (day.isoformat(),))
        db.execute("DELETE FROM meta WHERE key='validated_at'")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return day


def _fetch_one(client: ApiClient, kind: str, tmdb_id: int) -> tuple[str, dict | None, str | None]:
    data = details(client, kind, tmdb_id)
    if data is None:
        return "skipped", None, "404"
    if int(data.get("id", -1)) != tmdb_id:
        raise ValueError(f"Identifiant TMDB incohérent pour {kind}:{tmdb_id}")
    if data.get("adult") or kind == "movie" and data.get("video"):
        return "skipped", None, "adulte_ou_video"
    return "done", compact_details(data, kind), None


def collect(db: sqlite3.Connection, paths: Paths, *, target_per_type: int = DEFAULT_TARGET,
            refresh: bool = False, workers: int = 8) -> date:
    if target_per_type < 1 or target_per_type > DEFAULT_TARGET:
        raise ValueError("target_per_type doit être compris entre 1 et 10000")
    day = setup_snapshot(db, paths, refresh=refresh)
    set_meta(db, "target_per_type", str(target_per_type))
    client = ApiClient(read_token())
    for kind in ("movie", "tv"):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while True:
                done = db.execute("SELECT COUNT(*) FROM candidate WHERE kind=? AND status='done'", (kind,)).fetchone()[0]
                if done >= target_per_type:
                    break
                batch_size = min(100, target_per_type - done)
                pending = db.execute("SELECT tmdb_id FROM candidate WHERE kind=? AND status='pending' "
                                     "ORDER BY rank LIMIT ?", (kind, batch_size)).fetchall()
                if not pending:
                    raise RuntimeError(f"Candidats {kind} épuisés : {done}/{target_per_type} fiches valides")
                futures = {pool.submit(_fetch_one, client, kind, row[0]): row[0] for row in pending}
                for future in as_completed(futures):
                    tmdb_id = futures[future]
                    status, data, reason = future.result()
                    db.execute("UPDATE candidate SET status=?,details_json=?,collected_at=?,skip_reason=? "
                               "WHERE kind=? AND tmdb_id=?",
                               (status, json.dumps(data, ensure_ascii=False, separators=(",", ":")) if data else None,
                                datetime.now(timezone.utc).isoformat(), reason, kind, tmdb_id))
                    db.commit()
                counts = db.execute("SELECT status,COUNT(*) FROM candidate WHERE kind=? GROUP BY status",
                                    (kind,)).fetchall()
                LOG.info("%s : %s", kind, dict(counts))
    return day


def status(paths: Paths) -> dict:
    if not paths.db.is_file():
        return {"phase": "non_demarre", "fichiers": {"json": paths.json.is_file(),
                                                   "sqlite": paths.sqlite.is_file()}}
    db = connect(paths.db)
    try:
        counts = {kind: {status: count for status, count in db.execute(
            "SELECT status,COUNT(*) FROM candidate WHERE kind=? GROUP BY status", (kind,))}
                  for kind in ("movie", "tv")}
        target = int(get_meta(db, "target_per_type") or DEFAULT_TARGET)
        completed = min(target, counts["movie"].get("done", 0)) + \
            min(target, counts["tv"].get("done", 0))
        return {"snapshot_date": get_meta(db, "snapshot_date"), "candidats": counts,
                "progression": {"fiches_collectees": completed, "objectif": 2 * target,
                                "pourcentage": round(100 * completed / (2 * target), 2)},
                "fichiers": {"json": paths.json.is_file(), "sqlite": paths.sqlite.is_file()},
                "sortie_validee_le": get_meta(db, "validated_at")}
    finally:
        db.close()

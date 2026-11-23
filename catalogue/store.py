from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS class_edge (
    child TEXT NOT NULL, parent TEXT NOT NULL, PRIMARY KEY (child, parent)
);
CREATE INDEX IF NOT EXISTS class_edge_parent ON class_edge(parent);
CREATE TABLE IF NOT EXISTS class_kind (
    id TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY (id, kind)
);
CREATE TABLE IF NOT EXISTS title (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    wikidata_json TEXT NOT NULL,
    sitelinks_count INTEGER NOT NULL,
    imdb_id TEXT,
    tmdb_id INTEGER,
    tmdb_json TEXT,
    tmdb_at TEXT,
    poster_file TEXT,
    wiki_json TEXT,
    wiki_at TEXT,
    match_status TEXT
);
CREATE INDEX IF NOT EXISTS title_imdb ON title(imdb_id);
CREATE INDEX IF NOT EXISTS title_priority ON title(sitelinks_count DESC);
CREATE TABLE IF NOT EXISTS rating (
    imdb_id TEXT PRIMARY KEY, score REAL NOT NULL, votes INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS entity_ref (id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS entity_label (
    id TEXT PRIMARY KEY, fr TEXT, en TEXT
);
CREATE TABLE IF NOT EXISTS soundtrack_genre (
    soundtrack_id TEXT NOT NULL, genre_id TEXT NOT NULL,
    PRIMARY KEY(soundtrack_id,genre_id)
);
CREATE TABLE IF NOT EXISTS soundtrack_checked (id TEXT PRIMARY KEY);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    db.execute("PRAGMA busy_timeout=30000")
    return db


def get_meta(db: sqlite3.Connection, key: str) -> str | None:
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def set_meta(db: sqlite3.Connection, key: str, value: str) -> None:
    db.execute("INSERT INTO meta(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    db.commit()


def dump_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Literal, TypedDict

from .config import database_path


TitleType = Literal["film", "serie"]
DEFAULT_DATABASE = (
    Path(__file__).resolve().parents[1]
    / "data_tmdb" / "output" / "catalogue_tmdb_20000.sqlite3"
)


class TitleSummary(TypedDict):
    id: str
    type: TitleType
    titre: str
    annee: int | None
    note: float | None
    votes: int | None
    poster_url: str | None


class TitlePage(TypedDict):
    items: list[TitleSummary]
    limit: int
    offset: int
    has_more: bool


class Genre(TypedDict):
    id: int
    nom: str


class CatalogueDatabaseError(RuntimeError):
    pass


_SUMMARY_COLUMNS = """
    t.id, t.type, t.titre_fr, t.titre_en, t.titre_original,
    t.annee, t.note, t.votes, t.poster_url
"""
_REQUIRED_COLUMNS = {
    "title": {
        "id", "type", "titre_fr", "titre_en", "titre_original", "annee",
        "note", "votes", "poster_url", "rang_popularite", "payload_json",
    },
    "title_genre": {"title_id", "genre_id", "name"},
    "title_fts": {"id", "titre_fr", "titre_en", "titre_original", "aliases"},
}


def _validate_type(value: TitleType | None) -> None:
    if value is not None and value not in ("film", "serie"):
        raise ValueError("type doit être 'film', 'serie' ou None")


def _integer(value: int, name: str, minimum: int, maximum: int | None = None) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} doit être un entier supérieur ou égal à {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} doit être inférieur ou égal à {maximum}")


def _validate_page(limit: int, offset: int) -> None:
    _integer(limit, "limit", 1, 100)
    _integer(offset, "offset", 0)
    if offset > 2**63 - 1:
        raise ValueError("offset dépasse la capacité des entiers SQLite")


def _page(rows: list[sqlite3.Row], limit: int, offset: int) -> TitlePage:
    items: list[TitleSummary] = []
    for row in rows[:limit]:
        title = next(
            (row[key].strip() for key in ("titre_fr", "titre_en", "titre_original")
             if row[key] and row[key].strip()),
            row["id"],
        )
        items.append({
            "id": row["id"], "type": row["type"], "titre": title,
            "annee": row["annee"], "note": row["note"], "votes": row["votes"],
            "poster_url": row["poster_url"],
        })
    return {"items": items, "limit": limit, "offset": offset, "has_more": len(rows) > limit}


class CatalogueRepository:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = database_path(db_path, default=DEFAULT_DATABASE)
        with self._connect() as db:
            self._validate_schema(db)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if not self.db_path.is_file():
            raise FileNotFoundError(f"Catalogue SQLite introuvable : {self.db_path}")
        db = None
        try:
            db = sqlite3.connect(self.db_path.as_uri() + "?mode=ro", uri=True)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            yield db
        except sqlite3.Error as error:
            raise CatalogueDatabaseError(
                f"Impossible de lire le catalogue SQLite {self.db_path} : {error}"
            ) from error
        finally:
            if db is not None:
                db.close()

    @staticmethod
    def _validate_schema(db: sqlite3.Connection) -> None:
        for table, required in _REQUIRED_COLUMNS.items():
            found = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            missing = required - found
            if missing:
                raise CatalogueDatabaseError(
                    f"Catalogue SQLite incompatible : {table}, colonnes absentes : "
                    + ", ".join(sorted(missing))
                )
        row = db.execute("SELECT sql FROM sqlite_master WHERE name='title_fts'").fetchone()
        if row is None or not re.search(r"\bUSING\s+fts5\s*\(", row["sql"] or "", re.I):
            raise CatalogueDatabaseError("Catalogue SQLite incompatible : index title_fts FTS5 requis")

    def search_titles(
        self, query: str, type: TitleType | None = None, limit: int = 20, offset: int = 0,
    ) -> TitlePage:
        _validate_type(type)
        _validate_page(limit, offset)
        if not isinstance(query, str):
            raise ValueError("query doit être une chaîne de caractères")
        tokens = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", query))
        if not tokens:
            return _page([], limit, offset)
        terms = " AND ".join('"' + token + '"' for token in tokens)
        expression = "{titre_fr titre_en titre_original aliases}: (" + terms + "*)"
        condition = " AND t.type=?" if type is not None else ""
        parameters: list[Any] = [expression]
        if type is not None:
            parameters.append(type)
        parameters.extend((limit + 1, offset))
        with self._connect() as db:
            rows = db.execute(
                f"SELECT {_SUMMARY_COLUMNS} FROM title_fts "
                "JOIN title t ON t.id=title_fts.id WHERE title_fts MATCH ?"
                + condition + " ORDER BY title_fts.rank, t.id LIMIT ? OFFSET ?",
                parameters,
            ).fetchall()
        return _page(rows, limit, offset)

    def get_title(self, title_id: str) -> dict[str, Any] | None:
        if not isinstance(title_id, str) or not re.fullmatch(r"(?:movie|tv):[1-9][0-9]*", title_id):
            raise ValueError("title_id doit être un identifiant 'movie:<id>' ou 'tv:<id>' positif")
        with self._connect() as db:
            row = db.execute("SELECT payload_json FROM title WHERE id=?", (title_id,)).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(row["payload_json"])
        except (ValueError, TypeError) as error:
            raise CatalogueDatabaseError(f"Fiche JSON invalide pour {title_id}") from error
        if not isinstance(payload, dict):
            raise CatalogueDatabaseError(f"Fiche JSON invalide pour {title_id} : objet attendu")
        return payload

    def list_titles(
        self, type: TitleType | None = None, genre_id: int | None = None,
        year_min: int | None = None, year_max: int | None = None,
        limit: int = 20, offset: int = 0,
    ) -> TitlePage:
        _validate_type(type)
        _validate_page(limit, offset)
        if genre_id is not None:
            _integer(genre_id, "genre_id", 1, 2**63 - 1)
        for name, year in (("year_min", year_min), ("year_max", year_max)):
            if year is not None:
                _integer(year, name, 1, 9999)
        if year_min is not None and year_max is not None and year_min > year_max:
            raise ValueError("year_min doit être inférieur ou égal à year_max")
        conditions = []
        parameters: list[Any] = []
        for clause, value in (
            ("t.type=?", type),
            ("EXISTS (SELECT 1 FROM title_genre g WHERE g.title_id=t.id AND g.genre_id=?)", genre_id),
            ("t.annee>=?", year_min), ("t.annee<=?", year_max),
        ):
            if value is not None:
                conditions.append(clause)
                parameters.append(value)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        parameters.extend((limit + 1, offset))
        with self._connect() as db:
            rows = db.execute(
                f"SELECT {_SUMMARY_COLUMNS} FROM title t" + where
                + " ORDER BY t.rang_popularite, t.id LIMIT ? OFFSET ?",
                parameters,
            ).fetchall()
        return _page(rows, limit, offset)

    def list_genres(self, type: TitleType | None = None) -> list[Genre]:
        _validate_type(type)
        where = " WHERE t.type=?" if type is not None else ""
        with self._connect() as db:
            rows = db.execute(
                "SELECT g.genre_id, MIN(NULLIF(TRIM(g.name), '')) AS nom "
                "FROM title_genre g JOIN title t ON t.id=g.title_id" + where
                + " GROUP BY g.genre_id ORDER BY nom COLLATE NOCASE, g.genre_id",
                (type,) if type is not None else (),
            ).fetchall()
        return [{"id": row["genre_id"], "nom": row["nom"] or f"Genre {row['genre_id']}"}
                for row in rows]

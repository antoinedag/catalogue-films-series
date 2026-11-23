from __future__ import annotations

import csv
import gzip
import logging
import sqlite3
from pathlib import Path

from .store import get_meta, set_meta

LOG = logging.getLogger(__name__)


def import_ratings(db: sqlite3.Connection, path: Path) -> int:
    if get_meta(db, "ratings_complete") == "1":
        return db.execute("SELECT COUNT(*) FROM rating").fetchone()[0]
    db.execute("DELETE FROM rating")
    n = 0
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            db.execute("INSERT INTO rating(imdb_id,score,votes) VALUES (?,?,?)",
                       (row["tconst"], float(row["averageRating"]), int(row["numVotes"])))
            n += 1
            if n % 50_000 == 0:
                db.commit()
                LOG.info("IMDb : %s notes importées", n)
    db.commit()
    set_meta(db, "ratings_complete", "1")
    return n

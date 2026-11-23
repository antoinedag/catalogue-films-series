from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


API = "https://api.themoviedb.org/3"
EXPORTS = "https://files.tmdb.org/p/exports"
IMAGE_BASE = "https://image.tmdb.org/t/p/w500"
DEFAULT_TARGET = 10_000
MAX_CANDIDATES = 30_000
TTL_DAYS = 150
DRIVE_FOLDER_ID = "1GOrpgweB3t_crETXA2K7d-YLs4UFUCZ3"
SCHEMA_VERSION = "2.0.0"


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def work(self) -> Path:
        return self.root / "work"

    @property
    def output(self) -> Path:
        return self.root / "output"

    @property
    def db(self) -> Path:
        return self.work / "collecte.sqlite3"

    @property
    def json(self) -> Path:
        return self.output / "catalogue_tmdb_20000.json"

    @property
    def sqlite(self) -> Path:
        return self.output / "catalogue_tmdb_20000.sqlite3"

    def prepare(self) -> None:
        for directory in (self.root, self.raw, self.work, self.output):
            directory.mkdir(parents=True, exist_ok=True)

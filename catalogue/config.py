from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


WIKIDATA_DUMP_URL = "https://dumps.wikimedia.org/wikidatawiki/entities/20260914/wikidata-20260914-all.json.bz2"
WIKIDATA_DUMP_MD5 = "81344dd513efdd9422fa11f38b373e34"
IMDB_RATINGS_URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
DRIVE_FOLDER_ID = "1GOrpgweB3t_crETXA2K7d-YLs4UFUCZ3"
FILM_CLASS = "Q11424"
SERIES_CLASS = "Q5398426"
EXCLUDED_CLASSES = ("Q21191270", "Q3464665", "Q24856")  # épisode, saison, franchise de films
POSTERS_PER_ARCHIVE = 5_000
TMDB_TTL_DAYS = 150  # Renouveler avant la limite de conservation de six mois.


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
    def wikidata(self) -> Path:
        return self.raw / "wikidata-all.json.bz2"

    @property
    def imdb_ratings(self) -> Path:
        return self.raw / "title.ratings.tsv.gz"

    @property
    def db(self) -> Path:
        return self.work / "catalogue.sqlite3"

    @property
    def posters(self) -> Path:
        return self.work / "posters"

    @property
    def json(self) -> Path:
        return self.output / "catalogue_films_series.json"

    def prepare(self) -> None:
        for path in (self.raw, self.work, self.output, self.posters):
            path.mkdir(parents=True, exist_ok=True)

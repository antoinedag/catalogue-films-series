from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Callable

from plateforme import CatalogueRepository


def measure(operation: Callable, repetitions: int) -> tuple[object, dict]:
    timings = []
    result = None
    for _ in range(repetitions + 1):
        start = perf_counter()
        result = operation()
        timings.append((perf_counter() - start) * 1000)
    return result, {
        "premier_passage_ms": round(timings[0], 3),
        "mediane_passages_suivants_ms": round(median(timings[1:]), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Consulter le catalogue SQLite en lecture seule")
    parser.add_argument("--db", type=Path, help="Chemin d'un catalogue final compatible")
    parser.add_argument("--repetitions", type=int, default=5)
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error("--repetitions doit être au moins 1")
    try:
        repo = CatalogueRepository(args.db)
        operations = {
            "recherche_avatar": lambda: repo.search_titles("Avatar", type="film", limit=5),
            "fiche_avatar": lambda: repo.get_title("movie:19995"),
            "exploration": lambda: repo.list_titles(type="film", genre_id=878, year_min=2000, limit=5),
            "genres_films": lambda: repo.list_genres(type="film"),
        }
        timings = {}
        results = {}
        for name, operation in operations.items():
            results[name], timings[name] = measure(operation, args.repetitions)
        detail = results["fiche_avatar"]
        if detail is not None:
            results["fiche_avatar"] = {key: detail.get(key) for key in ("id", "titres", "annee", "genres")}
        print(json.dumps({"base": str(repo.db_path), "resultats": results,
                          "temps_locaux_ms": timings}, ensure_ascii=True, indent=2))
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"Erreur : {error}\n")


if __name__ == "__main__":
    main()

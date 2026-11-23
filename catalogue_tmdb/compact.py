from __future__ import annotations

from typing import Any


KEEP = {
    "id", "adult", "video", "original_language", "original_title", "original_name",
    "title", "name", "overview", "genres", "keywords", "translations",
    "alternative_titles", "credits", "aggregate_credits", "created_by",
    "release_dates", "content_ratings", "videos", "watch/providers", "poster_path",
    "budget", "revenue", "release_date", "first_air_date", "last_air_date",
    "production_countries", "origin_country", "episode_run_time", "number_of_seasons",
    "number_of_episodes", "status", "networks", "production_companies",
    "spoken_languages", "vote_average", "vote_count", "external_ids",
    "runtime", "belongs_to_collection",
    "_missing_appends",
}


def compact_details(details: dict[str, Any], kind: str) -> dict[str, Any]:
    """Garder les champs publiés, avec une distribution principale plutôt que tous les figurants."""
    value = {key: item for key, item in details.items() if key in KEEP}
    original_language = details.get("original_language")
    translations = (details.get("translations") or {}).get("translations") or []
    value["translations"] = {"translations": [entry for entry in translations
                                             if entry.get("iso_639_1") in {"fr", "en", original_language}]}
    credit_key = "credits" if kind == "movie" else "aggregate_credits"
    credits = details.get(credit_key) or {}
    cast = sorted(credits.get("cast") or [], key=lambda item: item.get("order") or 0)[:100]
    crew = credits.get("crew") or []
    priority_departments = {"Directing", "Writing", "Production", "Sound"}
    priority_jobs = {"Director", "Writer", "Screenplay", "Creator", "Producer",
                     "Executive Producer", "Original Music Composer"}

    def crew_priority(person: dict) -> int:
        jobs = {job.get("job") for job in person.get("jobs") or []}
        if person.get("job") in priority_jobs or jobs & priority_jobs:
            return 0
        return 1 if person.get("department") in priority_departments else 2

    value[credit_key] = {"cast": cast, "crew": sorted(crew, key=crew_priority)[:200]}
    alternatives = details.get("alternative_titles") or {}
    alternative_key = "titles" if kind == "movie" else "results"
    value["alternative_titles"] = {alternative_key: (alternatives.get(alternative_key) or [])[:100]}
    videos = (details.get("videos") or {}).get("results") or []
    value["videos"] = {"results": [item for item in videos
                                 if item.get("type") == "Trailer" and item.get("site") == "YouTube"][:20]}
    return value

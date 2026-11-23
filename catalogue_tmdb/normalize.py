from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from .classify import classify
from .config import IMAGE_BASE, TTL_DAYS


def _translations(details: dict, kind: str) -> tuple[dict[str, str | None], dict[str, str | None]]:
    entries = (details.get("translations") or {}).get("translations") or []
    title_key = "title" if kind == "movie" else "name"

    def pick(language: str, region: str | None = None) -> dict:
        preferred = next((item for item in entries if item.get("iso_639_1") == language
                          and item.get("iso_3166_1") == region), None)
        return (preferred or next((item for item in entries if item.get("iso_639_1") == language), None)
                or {}).get("data") or {}

    fr = pick("fr", "FR")
    en = pick("en", "US")
    original_lang = details.get("original_language")
    original = pick(original_lang) if original_lang else {}
    original_title = details.get("original_title") if kind == "movie" else details.get("original_name")
    return ({"fr": fr.get(title_key) or (original_title if original_lang == "fr" else None),
             "en": en.get(title_key) or (original_title if original_lang == "en" else None),
             "original": original_title or original.get(title_key) or None},
            {"fr": fr.get("overview") or (original.get("overview") if original_lang == "fr" else None),
             "en": en.get("overview") or (original.get("overview") if original_lang == "en" else None),
             "original": original.get("overview") or None})


def _alternative_titles(details: dict, kind: str) -> list[dict]:
    value = details.get("alternative_titles") or {}
    entries = value.get("titles" if kind == "movie" else "results") or []
    result = []
    seen = set()
    for item in entries:
        title = item.get("title")
        country = item.get("iso_3166_1")
        if not title or (title, country) in seen:
            continue
        seen.add((title, country))
        result.append({"titre": title, "pays": country, "type": item.get("type") or None})
    return result


def _people(details: dict, kind: str) -> tuple[list[dict], list[dict]]:
    credits = details.get("credits" if kind == "movie" else "aggregate_credits") or {}
    cast = []
    for person in credits.get("cast") or []:
        roles = person.get("roles") or []
        cast.append({"id": person.get("id"), "nom": person.get("name"),
                     "personnage": person.get("character") or None,
                     "roles": [{"personnage": role.get("character"), "episodes": role.get("episode_count")}
                               for role in roles],
                     "ordre": person.get("order")})
    crew = []
    for person in credits.get("crew") or []:
        jobs = person.get("jobs") or []
        crew.append({"id": person.get("id"), "nom": person.get("name"),
                     "departement": person.get("department") or None,
                     "fonction": person.get("job") or None,
                     "fonctions": [{"fonction": job.get("job"), "episodes": job.get("episode_count")}
                                   for job in jobs]})
    for person in details.get("created_by") or []:
        if kind == "tv" and not any(p.get("id") == person.get("id") and p.get("fonction") == "Creator"
                                    for p in crew):
            crew.append({"id": person.get("id"), "nom": person.get("name"),
                         "departement": "Writing", "fonction": "Creator", "fonctions": []})
    return cast, crew


def _certifications(details: dict, kind: str) -> list[dict]:
    result = []
    if kind == "movie":
        for country in (details.get("release_dates") or {}).get("results") or []:
            for release in country.get("release_dates") or []:
                if release.get("certification"):
                    result.append({"pays": country.get("iso_3166_1"),
                                   "classification": release["certification"],
                                   "date": release.get("release_date"), "type_sortie": release.get("type")})
    else:
        for item in (details.get("content_ratings") or {}).get("results") or []:
            if item.get("rating"):
                result.append({"pays": item.get("iso_3166_1"),
                               "classification": item["rating"], "date": None, "type_sortie": None})
    return result


def _trailer(details: dict) -> dict | None:
    videos = (details.get("videos") or {}).get("results") or []
    videos = sorted(videos, key=lambda v: (v.get("type") != "Trailer", not bool(v.get("official")),
                                             v.get("iso_639_1") != "fr", v.get("iso_639_1") != "en"))
    for item in videos:
        key = item.get("key") or ""
        if item.get("type") == "Trailer" and item.get("site") == "YouTube" and \
                re.fullmatch(r"[A-Za-z0-9_-]+", key):
            return {"url": f"https://www.youtube.com/watch?v={key}", "site": "YouTube",
                    "langue": item.get("iso_639_1"), "officielle": bool(item.get("official")),
                    "source": "TMDB"}
    return None


def _providers(details: dict, collected_at: str) -> dict | None:
    countries = (details.get("watch/providers") or {}).get("results") or {}
    if not countries:
        return None
    return {country: {"lien": data.get("link"),
                      "offres": {key: [{"id": provider.get("provider_id"),
                                        "nom": provider.get("provider_name"),
                                        "logo_path": provider.get("logo_path")}
                                       for provider in data.get(key) or []]
                                 for key in ("flatrate", "free", "ads", "rent", "buy")},
                      "collecte_le": collected_at, "source": "TMDB / JustWatch"}
            for country, data in countries.items()}


def normalize(kind: str, tmdb_id: int, rank: int, popularity: float,
              snapshot_date: str, collected_at: str, details: dict) -> dict[str, Any]:
    titles, synopses = _translations(details, kind)
    genres = [{"id": item.get("id"), "nom": item.get("name")}
              for item in details.get("genres") or [] if item.get("id") is not None]
    raw_keywords = details.get("keywords") or {}
    keywords = [{"id": item.get("id"), "nom": item.get("name")}
                for item in raw_keywords.get("keywords" if kind == "movie" else "results") or []
                if item.get("id") is not None]
    cast, crew = _people(details, kind)
    poster_path = details.get("poster_path")
    poster_url = IMAGE_BASE + poster_path if isinstance(poster_path, str) and poster_path.startswith("/") else None
    budget = details.get("budget") if kind == "movie" else None
    revenue = details.get("revenue") if kind == "movie" else None
    providers = _providers(details, collected_at)
    expiration = (datetime.fromisoformat(collected_at) + timedelta(days=TTL_DAYS)).isoformat()
    movie_date = details.get("release_date") if kind == "movie" else None
    tv_date = details.get("first_air_date") if kind == "tv" else None
    start_date = movie_date or tv_date or None
    year = int(start_date[:4]) if start_date and re.match(r"^\d{4}-", start_date) else None
    collection = details.get("belongs_to_collection") if kind == "movie" else None
    origin_countries = [item.get("iso_3166_1") for item in details.get("production_countries") or []]
    if not origin_countries:
        origin_countries = details.get("origin_country") or []
    classification = classify(genres, keywords, titles, synopses)
    score = details.get("vote_average")
    votes = details.get("vote_count")
    return {
        "id": f"{kind}:{tmdb_id}", "type": "film" if kind == "movie" else "serie",
        "tmdb_id": tmdb_id,
        "identifiants_externes": details.get("external_ids") or None,
        "titres": titles, "titres_alternatifs": _alternative_titles(details, kind),
        "synopsis": synopses, "genres": genres, "mots_cles": keywords,
        "dates": {"sortie": movie_date, "premiere_diffusion": tv_date,
                  "derniere_diffusion": details.get("last_air_date") if kind == "tv" else None},
        "annee": year, "duree_minutes": details.get("runtime") if kind == "movie" else None,
        "durees_episode_minutes": details.get("episode_run_time") or [] if kind == "tv" else [],
        "serie": ({"nombre_saisons": details.get("number_of_seasons"),
                   "nombre_episodes": details.get("number_of_episodes"),
                   "statut": details.get("status"),
                   "reseaux": [{"id": item.get("id"), "nom": item.get("name")}
                               for item in details.get("networks") or []]} if kind == "tv" else None),
        "distribution": cast, "equipe": crew,
        "societes_production": [{"id": item.get("id"), "nom": item.get("name"),
                                 "pays": item.get("origin_country")}
                                for item in details.get("production_companies") or []],
        "pays_origine": sorted({code for code in origin_countries if code}),
        "langue_originale": details.get("original_language") or None,
        "langues_parlees": [{"code": item.get("iso_639_1"), "nom": item.get("name")}
                            for item in details.get("spoken_languages") or []],
        "classifications_age": _certifications(details, kind),
        "plateformes_par_pays": providers, "plateformes_date": collected_at if providers else None,
        "budget": {"montant": budget, "devise": None, "source": "TMDB"} if isinstance(budget, (int, float))
                  and budget > 0 else None,
        "recettes": {"montant": revenue, "devise": None, "source": "TMDB"} if isinstance(revenue, (int, float))
                    and revenue > 0 else None,
        "note": {"valeur": score, "votes": votes, "source": "TMDB", "collecte_le": collected_at},
        "popularite_tmdb": {"score": popularity, "rang_dans_type": rank,
                             "classement_du": snapshot_date, "source": "TMDB export quotidien",
                             "definition": "score de popularité TMDB, pas un nombre de visionnages"},
        "bande_annonce": _trailer(details),
        "collection": ({"id": collection.get("id"), "nom": collection.get("name")}
                       if collection else None),
        "affiche": {"chemin_tmdb": poster_path, "url": poster_url, "source": "TMDB"} if poster_url else None,
        **classification,
        "collecte_le": collected_at, "expire_le": expiration,
        "provenance": {"metadata": "TMDB", "plateformes": "TMDB / JustWatch",
                       "classifications_estimees": "règles locales documentées",
                       "complements_indisponibles": details.get("_missing_appends") or []},
    }

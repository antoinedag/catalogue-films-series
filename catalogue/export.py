from __future__ import annotations

import json
import math
import os
import sqlite3
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import orjson

from .config import DRIVE_FOLDER_ID, IMDB_RATINGS_URL, POSTERS_PER_ARCHIVE, TMDB_TTL_DAYS, WIKIDATA_DUMP_URL, Paths
from .net import sha256_file


def archive_name(index: int) -> str:
    return f"affiches_{index // POSTERS_PER_ARCHIVE + 1:04d}.zip"


def package_posters(db: sqlite3.Connection, paths: Paths) -> list[Path]:
    rows = db.execute("""SELECT id,poster_file FROM title WHERE poster_file IS NOT NULL
                         ORDER BY id""").fetchall()
    archives: list[Path] = []
    for start in range(0, len(rows), POSTERS_PER_ARCHIVE):
        group = rows[start:start + POSTERS_PER_ARCHIVE]
        archive = paths.output / archive_name(start)
        expected = {f"posters/{filename}" for _, filename in group}
        if archive.exists():
            with zipfile.ZipFile(archive) as zipped:
                if (set(zipped.namelist()) == expected and zipped.testzip() is None
                        and all((paths.posters / filename).stat().st_mtime <= archive.stat().st_mtime
                                for _, filename in group)):
                    archives.append(archive)
                    continue
        temp = archive.with_suffix(".zip.part")
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zipped:
            for _, filename in group:
                source = paths.posters / filename
                if not source.is_file() or source.stat().st_size == 0:
                    raise FileNotFoundError(f"Affiche introuvable : {source}")
                zipped.write(source, arcname=f"posters/{filename}")
        os.replace(temp, archive)
        archives.append(archive)
    expected_archives = {path.name for path in archives}
    for old in paths.output.glob("affiches_*.zip"):
        if old.name not in expected_archives:
            old.unlink()
    return archives


def _factual_name(db: sqlite3.Connection):
    @lru_cache(maxsize=100_000)
    def name(qid: str) -> str:
        row = db.execute("SELECT fr,en FROM entity_label WHERE id=?", (qid,)).fetchone()
        return (row[0] or row[1]) if row and (row[0] or row[1]) else qid
    return name


def _names(facts: dict[str, Any], key: str, lookup) -> list[dict[str, str]]:
    return [{"id": qid, "nom": lookup(qid), "source": "Wikidata"}
            for qid in facts.get(key, []) if isinstance(qid, str) and qid.startswith("Q")]


def _first_quantity(facts: dict[str, Any], key: str) -> dict[str, Any] | None:
    for item in facts.get(key, []):
        if isinstance(item, dict) and isinstance(item.get("valeur"), (int, float)):
            unit = item.get("unite")
            currency_id = unit.rsplit("/", 1)[-1] if isinstance(unit, str) and "/Q" in unit else None
            return {"montant": item["valeur"], "devise": currency_id,
                    "devise_source": "unité de la déclaration Wikidata" if currency_id else None,
                    "source": "Wikidata"}
    return None


def _money(tmdb: dict[str, Any], facts: dict[str, Any], wikidata_key: str,
           tmdb_key: str) -> dict[str, Any] | None:
    wikidata = _first_quantity(facts, wikidata_key)
    if wikidata and wikidata["devise"]:
        return wikidata
    amount = tmdb.get(tmdb_key)
    if isinstance(amount, (int, float)) and amount > 0:
        # L'API TMDB renvoie un nombre sans code de devise dans cette réponse.
        return {"montant": amount, "devise": None, "devise_source": None, "source": "TMDB"}
    return wikidata


def _first_count(facts: dict[str, Any], key: str) -> int | None:
    value = _first_quantity(facts, key)
    return int(value["montant"]) if value and value["montant"] >= 0 else None


def _countries(tmdb: dict[str, Any], facts: dict[str, Any], lookup) -> list[dict[str, Any]]:
    countries = [{"code": entry["iso_3166_1"], "nom": entry.get("name"), "source": "TMDB"}
                 for entry in tmdb.get("production_countries", []) if entry.get("iso_3166_1")]
    if countries:
        return countries
    if tmdb.get("origin_country"):
        return [{"code": code, "nom": None, "source": "TMDB"} for code in tmdb["origin_country"]]
    return [{"wikidata_id": item["id"], "nom": item["nom"], "source": "Wikidata"}
            for item in _names(facts, "pays_origine", lookup)]


def _date_and_year(wikidata: dict[str, Any], tmdb: dict[str, Any]) -> tuple[str | None, int | None]:
    value = tmdb.get("release_date") or tmdb.get("first_air_date")
    if value:
        try:
            parsed = date.fromisoformat(value)
            return value, parsed.year
        except ValueError:
            pass
    for entry in wikidata["faits"]["dates_sortie"]:
        if isinstance(entry, dict) and "valeur" in entry:
            raw = entry["valeur"]
            try:
                year = int(raw[1:5])
                if entry.get("precision", 0) >= 11:
                    candidate = raw[1:11]
                    try:
                        date.fromisoformat(candidate)
                        return candidate, year
                    except ValueError:
                        pass
                return None, year
            except ValueError:
                continue
    return None, None


def _people(tmdb: dict[str, Any], kind: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    credits = tmdb.get("aggregate_credits" if kind == "serie" else "credits") or {}
    return credits.get("cast") or [], credits.get("crew") or []


def _crew(crew: list[dict[str, Any]], jobs: set[str]) -> list[dict[str, Any]]:
    result = []
    seen = set()
    for item in crew:
        roles = {item.get("job")}
        roles.update(role.get("job") for role in item.get("jobs", []))
        if not roles.intersection(jobs) or item.get("id") in seen:
            continue
        result.append({"tmdb_id": item.get("id"), "nom": item.get("name"), "source": "TMDB"})
        seen.add(item.get("id"))
    return result


def _age_ratings(tmdb: dict[str, Any], kind: str) -> dict[str, list[str]]:
    field = "content_ratings" if kind == "serie" else "release_dates"
    output: dict[str, list[str]] = {}
    for entry in (tmdb.get(field) or {}).get("results", []):
        country = entry.get("iso_3166_1")
        if not country:
            continue
        values = ([entry.get("rating")] if kind == "serie" else
                  [v.get("certification") for v in entry.get("release_dates", [])])
        clean = sorted({v for v in values if v})
        if clean:
            output[country] = clean
    return output


def _trailer(tmdb: dict[str, Any]) -> dict[str, str] | None:
    videos = (tmdb.get("videos") or {}).get("results") or []
    matching = [v for v in videos if v.get("type") == "Trailer" and v.get("official")
                and v.get("site") in ("YouTube", "Vimeo") and v.get("key")]
    if not matching:
        return None
    matching.sort(key=lambda v: (v.get("iso_639_1") != "fr", v.get("iso_639_1") != "en"))
    video = matching[0]
    url = ("https://www.youtube.com/watch?v=" + video["key"] if video["site"] == "YouTube"
           else "https://vimeo.com/" + video["key"])
    return {"url": url, "source": "TMDB", "hebergeur": video["site"]}


def _estimated_tags(tmdb: dict[str, Any], wikidata: dict[str, Any]) -> dict[str, Any]:
    genre_ids = {g["id"] for g in tmdb.get("genres", []) if "id" in g}
    moments: list[str] = []
    if genre_ids.intersection({16, 10751}):
        moments.extend(["matin", "apres_midi"])
    if genre_ids.intersection({12, 35, 99}):
        moments.append("apres_midi")
    if genre_ids.intersection({18, 28, 35, 878, 10749, 10759, 10765}):
        moments.append("soir")
    if genre_ids.intersection({27, 53, 80, 9648}):
        moments.extend(["soir", "nuit"])
    order = ("matin", "apres_midi", "soir", "nuit")
    moments = [v for v in order if v in moments]

    # Esthétique suggérée, sans prétendre décrire des costumes réellement vus.
    text = " ".join([tmdb.get("overview") or "",
                     wikidata["descriptions_courtes"].get("fr", ""),
                     wikidata["descriptions_courtes"].get("en", "")]).lower()
    cues = {
        "futuriste": ("future", "futur", "cyberpunk", "science fiction", "science-fiction"),
        "historique": ("historical", "historique", "period drama", "medieval", "médiéval"),
        "western": ("western", "cowboy"),
        "fantastique": ("fantasy", "fantastique", "magical", "magique"),
        "rétro": ("retro", "rétro", "vintage"),
    }
    fashion = [label for label, words in cues.items() if any(word in text for word in words)]
    return {
        "moments_conseilles": [{"valeur": v, "source": "estimé", "methode": "genres_tmdb_v1"}
                               for v in moments],
        "esthetique_vestimentaire": [{"valeur": v, "source": "estimé", "methode": "mots_cles_resume_v1"}
                                      for v in fashion],
    }


def compute_popularity(db: sqlite3.Connection) -> None:
    db.execute("DROP TABLE IF EXISTS popularity_badge")
    db.execute("CREATE TABLE popularity_badge(id TEXT NOT NULL, genre TEXT NOT NULL, PRIMARY KEY(id,genre))")
    db.execute("DROP TABLE IF EXISTS popularity_candidates")
    db.execute("""CREATE TABLE popularity_candidates(
        id TEXT NOT NULL, kind TEXT NOT NULL, genre TEXT NOT NULL, votes INTEGER NOT NULL,
        PRIMARY KEY(id,genre))""")
    for qid, kind, raw, wd_raw, votes in db.execute("""SELECT t.id,t.kind,t.tmdb_json,t.wikidata_json,r.votes FROM title t
                                            JOIN rating r ON r.imdb_id=t.imdb_id
                                            WHERE t.poster_file IS NOT NULL AND t.tmdb_json IS NOT NULL"""):
        tmdb = json.loads(raw)
        wikidata = json.loads(wd_raw)
        genres = (["tmdb:" + str(genre["id"]) for genre in tmdb.get("genres", []) if "id" in genre]
                  or ["wikidata:" + genre for genre in wikidata["faits"]["genres"]
                      if isinstance(genre, str) and genre.startswith("Q")])
        for genre in genres:
            db.execute("INSERT OR IGNORE INTO popularity_candidates VALUES (?,?,?,?)",
                       (qid, kind, genre, votes))
    db.commit()
    groups = db.execute("SELECT kind,genre,COUNT(*) FROM popularity_candidates GROUP BY kind,genre").fetchall()
    for kind, genre, total in groups:
        take = max(1, math.ceil(total * 0.1))
        rows = db.execute("""SELECT id FROM popularity_candidates
                             WHERE kind=? AND genre=? ORDER BY votes DESC,id LIMIT ?""",
                          (kind, genre, take)).fetchall()
        db.executemany("INSERT INTO popularity_badge VALUES (?,?)", ((qid, genre) for (qid,) in rows))
    db.commit()
    db.execute("DROP TABLE popularity_candidates")
    db.commit()


def _record(db: sqlite3.Connection, row: tuple[Any, ...], poster_index: int, lookup) -> dict[str, Any]:
    qid, kind, wd_raw, tmdb_raw, wiki_raw, imdb_id, tmdb_id, score, votes, poster_file, tmdb_at = row
    wd = json.loads(wd_raw)
    tmdb = json.loads(tmdb_raw)
    wiki = json.loads(wiki_raw) if wiki_raw else {}
    facts = wd["faits"]
    release_date, year = _date_and_year(wd, tmdb)
    cast, crew = _people(tmdb, kind)
    tmdb_genres = [{"id": v["id"], "nom": v["name"], "source": "TMDB"} for v in tmdb.get("genres", [])]
    wd_genres = _names(facts, "genres", lookup)
    tmdb_names = {v["nom"].lower() for v in tmdb_genres}
    subgenres = [dict(v, source="Wikidata") for v in wd_genres if v["nom"].lower() not in tmdb_names]
    badge = [r[0] for r in db.execute("SELECT genre FROM popularity_badge WHERE id=?", (qid,))]
    all_genres = tmdb_genres or [dict(v, source="Wikidata") for v in wd_genres]
    popularity_known = votes is not None and bool(all_genres)
    music_genres = []
    for soundtrack in facts["bandes_originales"]:
        for (genre,) in db.execute("SELECT genre_id FROM soundtrack_genre WHERE soundtrack_id=?", (soundtrack,)):
            name = lookup(genre)
            if name != genre and name not in music_genres:
                music_genres.append(name)
    date_added = datetime.now(timezone.utc).isoformat()
    expiry = (datetime.fromisoformat(tmdb_at) + timedelta(days=TMDB_TTL_DAYS)).isoformat()
    keywords = (tmdb.get("keywords") or {}).get("keywords") or (tmdb.get("keywords") or {}).get("results") or []
    companies = tmdb.get("production_companies") or []
    collection = tmdb.get("belongs_to_collection")
    tmdb_url = f"https://www.themoviedb.org/{'tv' if kind == 'serie' else 'movie'}/{tmdb_id}"
    record = {
        "id": qid,
        "ids_externes": {"imdb": imdb_id or (tmdb.get("external_ids") or {}).get("imdb_id"), "tmdb": tmdb_id},
        "titre": wd["titres"].get("fr") or wd["titres"].get("en") or tmdb.get("title") or tmdb.get("name"),
        "titre_original": tmdb.get("original_title") or tmdb.get("original_name") or
                          (facts["titres_originaux"][0]["texte"] if facts["titres_originaux"] else None),
        "titres": wd["titres"], "alias": wd["alias"], "type": kind,
        "genres": all_genres, "sous_genres": subgenres,
        "synopsis": wiki or None,
        "synopsis_tmdb": ({"texte": tmdb["overview"], "langue_demandee": "fr-FR",
                            "langue_confirmee": None, "source": tmdb_url}
                           if tmdb.get("overview") else None),
        "description_courte": wd["descriptions_courtes"],
        "date_sortie": release_date, "annee_sortie": year,
        "duree_minutes": tmdb.get("runtime") or (tmdb.get("episode_run_time") or [None])[0],
        "durees_wikidata": facts["durees"],
        "nombre_saisons": (tmdb.get("number_of_seasons") or _first_count(facts, "nombres_saisons")) if kind == "serie" else None,
        "nombre_episodes": (tmdb.get("number_of_episodes") or _first_count(facts, "nombres_episodes")) if kind == "serie" else None,
        "statut": tmdb.get("status"),
        "date_fin_serie": tmdb.get("last_air_date") if kind == "serie" else None,
        "en_production": tmdb.get("in_production") if kind == "serie" else None,
        "reseaux_diffusion": [{"tmdb_id": v.get("id"), "nom": v.get("name"),
                               "pays_code": v.get("origin_country"), "source": "TMDB"}
                              for v in tmdb.get("networks") or []] if kind == "serie" else [],
        "realisateurs": _crew(crew, {"Director"}) or _names(facts, "realisateurs", lookup),
        "scenaristes": _crew(crew, {"Writer", "Screenplay", "Story"}) or _names(facts, "scenaristes", lookup),
        "producteurs": _crew(crew, {"Producer", "Executive Producer"}) or _names(facts, "producteurs", lookup),
        "createurs": [{"tmdb_id": v.get("id"), "nom": v.get("name"), "source": "TMDB"}
                     for v in tmdb.get("created_by") or []] or _names(facts, "createurs", lookup),
        "acteur_principal": ({"tmdb_id": cast[0].get("id"), "nom": cast[0].get("name"), "source": "TMDB"}
                              if cast else (next(iter(_names(facts, "acteurs", lookup)), None))),
        "acteurs": [{"tmdb_id": v.get("id"), "nom": v.get("name"), "source": "TMDB",
                      "personnage": v.get("character") or (v.get("roles") or [{}])[0].get("character")}
                     for v in cast] or _names(facts, "acteurs", lookup),
        "pays_origine": _countries(tmdb, facts, lookup),
        "langue_originale": tmdb.get("original_language") or None,
        "langues_originales_wikidata": _names(facts, "langues_originales", lookup),
        "classification_age": _age_ratings(tmdb, kind) or None,
        "plateformes_par_pays": (tmdb.get("watch/providers") or {}).get("results") or None,
        "plateformes_date": tmdb_at[:10],
        "budget": _money(tmdb, facts, "budgets", "budget"),
        "recettes": _money(tmdb, facts, "recettes", "revenue"),
        "note": {"valeur": score, "sur": 10, "source": "IMDb", "votes": votes} if score is not None else None,
        "nombre_votes": votes,
        "affiche": {"archive": archive_name(poster_index), "chemin": f"posters/{poster_file}",
                     "dossier_drive_id": DRIVE_FOLDER_ID, "source": "TMDB",
                     "chemin_source": tmdb.get("poster_path"), "expiration": expiry},
        "bande_annonce": _trailer(tmdb),
        "date_ajout": date_added,
        "mots_cles": [{"tmdb_id": v.get("id"), "nom": v.get("name"), "source": "TMDB"}
                       for v in keywords],
        "sujets_wikidata": _names(facts, "sujets", lookup),
        "societes_production": ([{"tmdb_id": v.get("id"), "nom": v.get("name"),
                                  "pays_code": v.get("origin_country"), "source": "TMDB"}
                                 for v in companies] or _names(facts, "societes_production", lookup)),
        "franchises": _names(facts, "franchises", lookup) +
                      ([{"tmdb_id": collection.get("id"), "nom": collection.get("name"), "source": "TMDB"}]
                       if isinstance(collection, dict) else []),
        "prix": _names(facts, "prix", lookup),
        "bandes_originales": _names(facts, "bandes_originales", lookup),
        "style_musical": ({"genres": music_genres, "source": "Wikidata: genre de la bande originale",
                            "estime": False} if music_genres else None),
        "populaire_dans_categorie": {"valeur": bool(badge) if popularity_known else None,
                                        "genres": badge,
                                        "raison_indisponible": None if popularity_known else "votes IMDb ou genres absents",
                                        "methode": "top_10_pourcent_votes_imdb_par_type_et_genre"},
        "top_3_pays_visionnage": None,
        "top_3_pays_visionnage_raison": "données de visionnage indisponibles",
        "sources": {"wikidata": f"https://www.wikidata.org/wiki/{qid}",
                    "tmdb": tmdb_url,
                    "imdb": f"https://www.imdb.com/title/{imdb_id}/" if imdb_id else None},
        "tmdb_collecte_le": tmdb_at, "tmdb_expire_le": expiry,
        "provenance_champs": {
            "titres_alias_descriptions": "Wikidata", "synopsis": "Wikipédia : source, révision et licence par langue",
            "synopsis_tmdb": "TMDB ; langue demandée fr-FR, langue du texte non garantie",
            "note_votes": "IMDb title.ratings.tsv.gz", "genre_equipe_affiche_bande_annonce": "TMDB ou Wikidata selon les objets",
            "plateformes_par_pays": "TMDB / JustWatch", "plateformes_date": "date de collecte TMDB",
            "moments_conseilles_esthetique_vestimentaire": "estimé ; règles dans README.md",
            "style_musical": "genre de la bande originale Wikidata, si présent",
        },
    }
    record.update(_estimated_tags(tmdb, wd))
    return record


def export_json(db: sqlite3.Connection, paths: Paths) -> Path:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='popularity_badge'").fetchone():
        compute_popularity(db)
    count = db.execute("SELECT COUNT(*) FROM title WHERE poster_file IS NOT NULL AND tmdb_json IS NOT NULL").fetchone()[0]
    lookup = _factual_name(db)
    temporary = paths.json.with_suffix(".json.part")

    def source_info(path: Path, url: str) -> dict[str, Any]:
        marker = path.with_name(path.name + ".source.json")
        info = json.loads(marker.read_text("utf-8")) if marker.is_file() else {"url": url}
        info["taille_octets"] = path.stat().st_size if path.is_file() else None
        return info

    with temporary.open("wb") as file:
        metadata = {"schema_version": "1.0.0", "genere_le": datetime.now(timezone.utc).isoformat(),
                    "nombre_fiches": count, "usage": "personnel_non_commercial",
                    "dossier_drive": {"id": DRIVE_FOLDER_ID,
                                      "url": "https://drive.google.com/drive/folders/" + DRIVE_FOLDER_ID},
                    "sources": {"Wikidata": "CC0", "Wikipédia": "licence par page",
                                "IMDb": "jeu de données personnel non commercial", "TMDB": "API; renouvellement sous 150 jours"},
                    "fichiers_sources": {"wikidata": source_info(paths.wikidata, WIKIDATA_DUMP_URL),
                                        "imdb_notes": source_info(paths.imdb_ratings, IMDB_RATINGS_URL)},
                    "attribution_imdb": "Information courtesy of IMDb (https://www.imdb.com). Used with permission.",
                    "attribution_tmdb": "This product uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.",
                    "attribution_justwatch": "Données de disponibilité fournies par JustWatch via TMDB."}
        file.write(b'{"metadata":')
        file.write(orjson.dumps(metadata))
        file.write(b',"titres":[\n')
        query = """SELECT t.id,t.kind,t.wikidata_json,t.tmdb_json,t.wiki_json,t.imdb_id,t.tmdb_id,
                          r.score,r.votes,t.poster_file,t.tmdb_at FROM title t
                   LEFT JOIN rating r ON r.imdb_id=t.imdb_id
                   WHERE t.poster_file IS NOT NULL AND t.tmdb_json IS NOT NULL ORDER BY t.id"""
        for index, row in enumerate(db.execute(query)):
            if index:
                file.write(b',\n')
            file.write(orjson.dumps(_record(db, row, index, lookup), option=orjson.OPT_NON_STR_KEYS))
        file.write(b'\n]}')
    os.replace(temporary, paths.json)
    return paths.json


def output_manifest(paths: Paths) -> dict[str, Any]:
    files = sorted(paths.output.glob("affiches_*.zip")) + [paths.json]
    return {"fichiers": [{"nom": file.name, "taille": file.stat().st_size,
                          "sha256": sha256_file(file)} for file in files]}

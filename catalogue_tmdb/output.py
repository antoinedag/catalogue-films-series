from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import ijson
import orjson

from .config import IMAGE_BASE, SCHEMA_VERSION, Paths
from .normalize import normalize
from .work import get_meta


OUTPUT_SCHEMA = """
PRAGMA journal_mode=DELETE;
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE title (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL CHECK(type IN ('film','serie')),
    tmdb_id INTEGER NOT NULL,
    titre_fr TEXT,
    titre_en TEXT,
    titre_original TEXT,
    annee INTEGER,
    score_popularite REAL NOT NULL,
    rang_popularite INTEGER NOT NULL,
    note REAL,
    votes INTEGER,
    epoque TEXT NOT NULL,
    style_vestimentaire TEXT NOT NULL,
    ambiance_musicale TEXT NOT NULL,
    poster_url TEXT,
    payload_json TEXT NOT NULL,
    UNIQUE(type,tmdb_id)
);
CREATE INDEX title_type_year ON title(type,annee);
CREATE INDEX title_popularity ON title(type,rang_popularite);
CREATE INDEX title_votes ON title(type,votes);
CREATE INDEX title_era ON title(epoque);
CREATE INDEX title_clothing ON title(style_vestimentaire);
CREATE INDEX title_music ON title(ambiance_musicale);
CREATE TABLE title_genre (title_id TEXT NOT NULL REFERENCES title(id), genre_id INTEGER NOT NULL,
    name TEXT, PRIMARY KEY(title_id,genre_id));
CREATE INDEX title_genre_lookup ON title_genre(genre_id,title_id);
CREATE TABLE title_keyword (title_id TEXT NOT NULL REFERENCES title(id), keyword_id INTEGER NOT NULL,
    name TEXT, PRIMARY KEY(title_id,keyword_id));
CREATE INDEX title_keyword_lookup ON title_keyword(keyword_id,title_id);
CREATE TABLE title_person (title_id TEXT NOT NULL REFERENCES title(id), person_id INTEGER NOT NULL,
    name TEXT, role TEXT NOT NULL, PRIMARY KEY(title_id,person_id,role));
CREATE INDEX title_person_lookup ON title_person(person_id,title_id);
CREATE TABLE title_provider (title_id TEXT NOT NULL REFERENCES title(id), country TEXT NOT NULL,
    offer TEXT NOT NULL, provider_id INTEGER NOT NULL, provider_name TEXT,
    collected_at TEXT NOT NULL, PRIMARY KEY(title_id,country,offer,provider_id));
CREATE INDEX title_provider_lookup ON title_provider(country,offer,provider_id,title_id);
CREATE TABLE title_moment (title_id TEXT NOT NULL REFERENCES title(id), moment TEXT NOT NULL,
    PRIMARY KEY(title_id,moment));
CREATE INDEX title_moment_lookup ON title_moment(moment,title_id);
CREATE VIRTUAL TABLE title_fts USING fts5(
    id UNINDEXED, titre_fr, titre_en, titre_original,
    synopsis_fr, synopsis_en, synopsis_original, aliases,
    tokenize='unicode61 remove_diacritics 2'
);
"""


def _insert(db: sqlite3.Connection, item: dict, payload: bytes) -> None:
    titles = item["titres"]
    synopses = item["synopsis"]
    title_id = item["id"]
    db.execute("INSERT INTO title VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (title_id, item["type"], item["tmdb_id"], titles["fr"], titles["en"],
                titles["original"], item["annee"], item["popularite_tmdb"]["score"],
                item["popularite_tmdb"]["rang_dans_type"], item["note"]["valeur"],
                item["note"]["votes"], item["epoque_representee"]["valeur"],
                item["esthetique_vestimentaire_suggeree"]["valeur"],
                item["ambiance_musicale_suggeree"]["valeur"],
                (item["affiche"] or {}).get("url"), payload.decode("utf-8")))
    db.executemany("INSERT OR IGNORE INTO title_genre VALUES (?,?,?)",
                   ((title_id, genre["id"], genre["nom"]) for genre in item["genres"]
                    if isinstance(genre["id"], int)))
    db.executemany("INSERT OR IGNORE INTO title_keyword VALUES (?,?,?)",
                   ((title_id, keyword["id"], keyword["nom"]) for keyword in item["mots_cles"]
                    if isinstance(keyword["id"], int)))
    people = []
    for person in item["distribution"]:
        if isinstance(person["id"], int):
            people.append((title_id, person["id"], person["nom"], "acteur"))
    for person in item["equipe"]:
        if not isinstance(person["id"], int):
            continue
        jobs = [person["fonction"]] if person["fonction"] else []
        jobs += [job["fonction"] for job in person["fonctions"] if job.get("fonction")]
        for job in jobs:
            people.append((title_id, person["id"], person["nom"], job))
    db.executemany("INSERT OR IGNORE INTO title_person VALUES (?,?,?,?)", people)
    providers = []
    for country, data in (item["plateformes_par_pays"] or {}).items():
        for offer, entries in data["offres"].items():
            for provider in entries:
                if isinstance(provider["id"], int):
                    providers.append((title_id, country, offer, provider["id"],
                                      provider["nom"], data["collecte_le"]))
    db.executemany("INSERT OR IGNORE INTO title_provider VALUES (?,?,?,?,?,?)", providers)
    db.executemany("INSERT INTO title_moment VALUES (?,?)",
                   ((title_id, moment) for moment in item["moments_conseilles"]["valeur"]))
    db.execute("INSERT INTO title_fts VALUES (?,?,?,?,?,?,?,?)",
               (title_id, titles["fr"], titles["en"], titles["original"],
                synopses["fr"], synopses["en"], synopses["original"],
                " ".join(alias["titre"] for alias in item["titres_alternatifs"])))


def build_outputs(work_db: sqlite3.Connection, paths: Paths, target_per_type: int) -> dict:
    snapshot_date = get_meta(work_db, "snapshot_date")
    if not snapshot_date:
        raise RuntimeError("Aucun classement TMDB préparé")
    for kind in ("movie", "tv"):
        count = work_db.execute("SELECT COUNT(*) FROM candidate WHERE kind=? AND status='done'",
                                (kind,)).fetchone()[0]
        if count < target_per_type:
            raise RuntimeError(f"{kind} : {count}/{target_per_type} fiches collectées")
    generated_at = datetime.now(timezone.utc).isoformat()
    metadata: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "genere_le": generated_at,
        "classement_du": snapshot_date, "nombre_fiches": 2 * target_per_type,
        "repartition": {"films": target_per_type, "series": target_per_type},
        "expire_le": None,
        "sources": {"catalogue": "TMDB exports quotidiens et API v3",
                    "plateformes": "TMDB / JustWatch",
                    "classifications_suggerees": "règles déterministes locales, valeurs estimées"},
        "attribution_tmdb": "Ce catalogue utilise TMDB et les API TMDB, sans approbation ni certification de TMDB.",
        "attribution_justwatch": "Les disponibilités des plateformes proviennent de JustWatch via TMDB.",
        "images": {"mode": "URL CDN TMDB", "base": IMAGE_BASE},
    }
    json_temp = paths.json.with_name(paths.json.name + ".part")
    db_temp = paths.sqlite.with_name(paths.sqlite.name + ".part")
    json_temp.unlink(missing_ok=True)
    db_temp.unlink(missing_ok=True)
    out_db = sqlite3.connect(db_temp)
    try:
        out_db.executescript(OUTPUT_SCHEMA)
        first = True
        processed = 0
        earliest_expiration = None
        with json_temp.open("wb") as output:
            output.write(b'{"metadata":')
            # L'échéance racine est fixée après la lecture des fiches ; écrire un espace réservé,
            # puis reconstruire seulement le préfixe lors de la finalisation.
            output.write(orjson.dumps(metadata, option=orjson.OPT_NON_STR_KEYS))
            output.write(b',"titres":[')
            for kind in ("movie", "tv"):
                rows = work_db.execute("SELECT tmdb_id,rank,popularity,details_json,collected_at "
                                       "FROM candidate WHERE kind=? AND status='done' ORDER BY rank LIMIT ?",
                                       (kind, target_per_type))
                for tmdb_id, rank, popularity, raw, collected_at in rows:
                    item = normalize(kind, tmdb_id, rank, popularity,
                                     snapshot_date, collected_at, json.loads(raw))
                    payload = orjson.dumps(item)
                    if not first:
                        output.write(b",")
                    first = False
                    output.write(payload)
                    _insert(out_db, item, payload)
                    processed += 1
                    if processed % 500 == 0:
                        out_db.commit()
                    if earliest_expiration is None or item["expire_le"] < earliest_expiration:
                        earliest_expiration = item["expire_le"]
            output.write(b"]}")
            output.flush()
            os.fsync(output.fileno())
        metadata["expire_le"] = earliest_expiration
        # Écrire une nouvelle tête dans un fichier temporaire sans retenir les titres en RAM.
        adjusted = json_temp.with_name(json_temp.name + ".header")
        with json_temp.open("rb") as source, adjusted.open("wb") as destination:
            source.read(len(b'{"metadata":'))
            original_metadata = orjson.dumps({**metadata, "expire_le": None}, option=orjson.OPT_NON_STR_KEYS)
            source.read(len(original_metadata))
            destination.write(b'{"metadata":' + orjson.dumps(metadata) )
            for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
                destination.write(block)
        os.replace(adjusted, json_temp)
        out_db.execute("INSERT INTO metadata(key,value) VALUES (?,?)",
                       ("metadata", json.dumps(metadata, ensure_ascii=False, separators=(",", ":"))))
        out_db.commit()
    finally:
        out_db.close()
    validate_pair(json_temp, db_temp, expected_per_type=target_per_type)
    os.replace(json_temp, paths.json)
    os.replace(db_temp, paths.sqlite)
    return metadata


def validate_pair(json_path: Path, sqlite_path: Path, *, expected_per_type: int | None = None) -> dict:
    with json_path.open("rb") as source:
        metadata = next(ijson.items(source, "metadata", use_float=True))
    target = expected_per_type or int(metadata["repartition"]["films"])
    if metadata["nombre_fiches"] != 2 * target or metadata["repartition"] != {"films": target, "series": target}:
        raise ValueError("Métadonnées de nombre de fiches incohérentes")
    db = sqlite3.connect(f"file:{sqlite_path.as_posix()}?mode=ro", uri=True)
    try:
        db_counts = dict(db.execute("SELECT type,COUNT(*) FROM title GROUP BY type"))
        if db_counts != {"film": target, "serie": target}:
            raise ValueError(f"Répartition SQLite incorrecte : {db_counts}")
        fts_count = db.execute("SELECT COUNT(*) FROM title_fts").fetchone()[0]
        if fts_count != 2 * target:
            raise ValueError("Index FTS5 incomplet")
        counts = {"film": 0, "serie": 0}
        seen = set()
        with json_path.open("rb") as source:
            for item in ijson.items(source, "titres.item", use_float=True):
                title_id = item.get("id")
                kind = item.get("type")
                if kind not in counts or title_id in seen:
                    raise ValueError(f"Type ou identifiant invalide : {title_id}")
                seen.add(title_id)
                counts[kind] += 1
                if title_id != f"{'movie' if kind == 'film' else 'tv'}:{item.get('tmdb_id')}":
                    raise ValueError(f"Identifiant TMDB incohérent : {title_id}")
                popularity = item["popularite_tmdb"]
                score = popularity["score"]
                if not isinstance(score, (int, float)) or isinstance(score, bool) or \
                        not math.isfinite(score) or score < 0 or popularity["source"] != "TMDB export quotidien":
                    raise ValueError(f"Popularité invalide : {title_id}")
                note = item["note"]
                if note["source"] != "TMDB" or not isinstance(note["votes"], int) or \
                        isinstance(note["votes"], bool) or note["votes"] < 0 or \
                        (note["valeur"] is not None and (
                            not isinstance(note["valeur"], (int, float)) or
                            not math.isfinite(note["valeur"]) or not 0 <= note["valeur"] <= 10)):
                    raise ValueError(f"Note ou votes invalides : {title_id}")
                for field in ("budget", "recettes"):
                    money = item[field]
                    if money is not None and (not isinstance(money["montant"], (int, float)) or
                                              isinstance(money["montant"], bool) or
                                              not math.isfinite(money["montant"]) or
                                              money["montant"] <= 0 or money["source"] != "TMDB"):
                        raise ValueError(f"Montant invalide : {title_id}/{field}")
                runtime = item["duree_minutes"]
                if runtime is not None and (not isinstance(runtime, int) or runtime < 0):
                    raise ValueError(f"Durée invalide : {title_id}")
                for field in ("sortie", "premiere_diffusion", "derniere_diffusion"):
                    raw_date = item["dates"][field]
                    if raw_date:
                        try:
                            date.fromisoformat(raw_date)
                        except (TypeError, ValueError) as error:
                            raise ValueError(f"Date invalide : {title_id}/{field}") from error
                if item["provenance"]["metadata"] != "TMDB" or \
                        item["plateformes_par_pays"] and any(
                            value["source"] != "TMDB / JustWatch" for value in
                            item["plateformes_par_pays"].values()):
                    raise ValueError(f"Provenance invalide : {title_id}")
                if item["affiche"] is not None and not item["affiche"]["url"].startswith(IMAGE_BASE + "/"):
                    raise ValueError(f"URL d'affiche invalide : {title_id}")
                for field in ("moments_conseilles", "epoque_representee",
                              "esthetique_vestimentaire_suggeree", "ambiance_musicale_suggeree"):
                    derived = item[field]
                    if not derived["valeur"] or derived["source"] != "estimé" or \
                            derived["confiance"] not in ("faible", "moyenne", "forte"):
                        raise ValueError(f"Classification non sourcée : {title_id}/{field}")
                if datetime.fromisoformat(item["expire_le"]) <= datetime.now(timezone.utc):
                    raise ValueError(f"Données TMDB expirées : {title_id}")
                row = db.execute("SELECT payload_json FROM title WHERE id=?", (title_id,)).fetchone()
                if row is None or json.loads(row[0]) != item:
                    raise ValueError(f"Fiche SQLite différente du JSON : {title_id}")
        if counts != {"film": target, "serie": target}:
            raise ValueError(f"Répartition JSON incorrecte : {counts}")
        return {"valide": True, "fiches": len(seen), "repartition": counts,
                "classement_du": metadata["classement_du"], "expire_le": metadata["expire_le"]}
    finally:
        db.close()


def validate(paths: Paths) -> dict:
    return validate_pair(paths.json, paths.sqlite)


def manifest(paths: Paths) -> dict:
    files = []
    for path in (paths.json, paths.sqlite):
        if not path.is_file():
            raise FileNotFoundError(path)
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(4 * 1024 * 1024), b""):
                digest.update(chunk)
        files.append({"nom": path.name, "octets": path.stat().st_size, "sha256": digest.hexdigest()})
    return {"fichiers": files}

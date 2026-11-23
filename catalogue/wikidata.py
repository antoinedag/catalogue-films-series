from __future__ import annotations

import bz2
import json
import logging
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import orjson

from .config import EXCLUDED_CLASSES, FILM_CLASS, SERIES_CLASS
from .net import HttpClient
from .store import dump_json, get_meta, set_meta

LOG = logging.getLogger(__name__)

# Propriétés utiles à la recherche. Les identifiants sont conservés jusqu'à
# résolution afin d'éviter de confondre des personnes portant le même nom.
PROPERTIES = {
    "P136": "genres",
    "P577": "dates_sortie",
    "P2047": "durees",
    "P495": "pays_origine",
    "P364": "langues_originales",
    "P57": "realisateurs",
    "P58": "scenaristes",
    "P162": "producteurs",
    "P161": "acteurs",
    "P170": "createurs",
    "P272": "societes_production",
    "P1113": "nombres_episodes",
    "P2437": "nombres_saisons",
    "P2142": "recettes",
    "P2130": "budgets",
    "P3383": "affiches_commons",
    "P10": "videos_commons",
    "P406": "bandes_originales",
    "P1476": "titres_originaux",
    "P166": "prix",
    "P921": "sujets",
    "P179": "franchises",
    "P18": "images",
    "P345": "imdb_ids",
    "P4947": "tmdb_films",
    "P4983": "tmdb_series",
}


def iter_entities(path: Path) -> Iterator[dict[str, Any]]:
    """Le dump Wikidata est un tableau JSON avec une entité par ligne."""
    with bz2.open(path, "rb") as file:
        for line in file:
            raw = line.strip().rstrip(b",")
            if not raw or raw in (b"[", b"]"):
                continue
            entity = orjson.loads(raw)
            if isinstance(entity, dict) and str(entity.get("id", "")).startswith("Q"):
                yield entity


def _claims(entity: dict[str, Any], prop: str) -> Iterator[Any]:
    for statement in entity.get("claims", {}).get(prop, []):
        if statement.get("rank") == "deprecated":
            continue
        snak = statement.get("mainsnak", {})
        if snak.get("snaktype") != "value":
            continue
        value = snak.get("datavalue", {}).get("value")
        if value is not None:
            yield value


def entity_ids(entity: dict[str, Any], prop: str) -> list[str]:
    values: list[str] = []
    for value in _claims(entity, prop):
        if isinstance(value, dict) and value.get("entity-type") == "item":
            qid = value.get("id")
            if qid and qid not in values:
                values.append(qid)
    return values


def simplify(value: Any) -> Any:
    if isinstance(value, dict):
        if value.get("entity-type") == "item":
            return value.get("id")
        if "amount" in value:
            amount = value["amount"]
            try:
                number = int(amount)
            except ValueError:
                number = float(amount)
            return {"valeur": number, "unite": value.get("unit")}
        if "time" in value:
            return {"valeur": value["time"], "precision": value.get("precision")}
        if "text" in value and "language" in value:
            return {"texte": value["text"], "langue": value["language"]}
    return value


def extract_title(entity: dict[str, Any], kind: str) -> dict[str, Any]:
    labels = {lang: item["value"] for lang, item in entity.get("labels", {}).items()}
    descriptions = {lang: item["value"] for lang, item in entity.get("descriptions", {}).items()}
    aliases = {lang: [v["value"] for v in items] for lang, items in entity.get("aliases", {}).items()}
    sitelinks = {
        site: item["title"] for site, item in entity.get("sitelinks", {}).items()
        if site.endswith("wiki") and site not in ("commonswiki", "wikidatawiki")
    }
    facts = {name: [simplify(v) for v in _claims(entity, prop)] for prop, name in PROPERTIES.items()}
    return {"id": entity["id"], "type": kind, "titres": labels,
            "descriptions_courtes": descriptions, "alias": aliases,
            "pages_wikipedia": sitelinks, "faits": facts}


def build_classes(db: sqlite3.Connection, dump: Path, *, max_entities: int | None = None) -> int:
    if get_meta(db, "classes_complete") == "1" and max_entities is None:
        return db.execute("SELECT COUNT(*) FROM class_kind").fetchone()[0]
    progress = int(get_meta(db, "classes_entities_read") or 0)
    if not progress:
        db.execute("DELETE FROM class_edge")
        db.execute("DELETE FROM class_kind")
    n = 0
    for entity in iter_entities(dump):
        n += 1
        if n <= progress:
            continue
        parents = entity_ids(entity, "P279")
        if parents:
            db.executemany("INSERT OR IGNORE INTO class_edge(child,parent) VALUES (?,?)",
                           ((entity["id"], parent) for parent in parents))
        if n % 50_000 == 0:
            set_meta(db, "classes_entities_read", str(n))
            LOG.info("Classes : %s entités lues", n)
        if max_entities and n >= max_entities:
            break
    set_meta(db, "classes_entities_read", str(n))
    db.execute("""
        INSERT OR IGNORE INTO class_kind(id,kind)
        WITH RECURSIVE c(id,kind) AS (
          SELECT ?, 'film' UNION SELECT ?, 'serie'
          UNION SELECT ?, 'excluded' UNION SELECT ?, 'excluded' UNION SELECT ?, 'excluded'
          UNION SELECT e.child, c.kind FROM class_edge e JOIN c ON e.parent=c.id
        ) SELECT id,kind FROM c
    """, (FILM_CLASS, SERIES_CLASS, *EXCLUDED_CLASSES))
    db.commit()
    if max_entities is None:
        set_meta(db, "classes_complete", "1")
    count = db.execute("SELECT COUNT(*) FROM class_kind").fetchone()[0]
    LOG.info("%s classes de films/séries identifiées", count)
    return count


def import_titles(db: sqlite3.Connection, dump: Path, *, max_entities: int | None = None) -> int:
    if get_meta(db, "titles_complete") == "1" and max_entities is None:
        return db.execute("SELECT COUNT(*) FROM title").fetchone()[0]
    kinds: dict[str, set[str]] = {}
    for qid, kind in db.execute("SELECT id,kind FROM class_kind"):
        kinds.setdefault(qid, set()).add(kind)
    n = 0
    selected = 0
    progress = int(get_meta(db, "titles_entities_read") or 0)
    for entity in iter_entities(dump):
        n += 1
        if n <= progress:
            continue
        memberships = set().union(*(kinds.get(qid, set()) for qid in entity_ids(entity, "P31")))
        if memberships and "excluded" not in memberships:
            kind = "serie" if "serie" in memberships else "film"
            extracted = extract_title(entity, kind)
            facts = extracted["faits"]
            imdb = next((v for v in facts["imdb_ids"] if isinstance(v, str)), None)
            tmdb_field = "tmdb_series" if kind == "serie" else "tmdb_films"
            try:
                tmdb_id = int(facts[tmdb_field][0])
            except (IndexError, TypeError, ValueError):
                tmdb_id = None
            db.execute("""INSERT INTO title(id,kind,wikidata_json,sitelinks_count,imdb_id,tmdb_id)
                          VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                          kind=excluded.kind,wikidata_json=excluded.wikidata_json,
                          sitelinks_count=excluded.sitelinks_count,imdb_id=excluded.imdb_id,
                          tmdb_id=COALESCE(title.tmdb_id,excluded.tmdb_id)""",
                       (entity["id"], kind, dump_json(extracted),
                        len(extracted["pages_wikipedia"]), imdb, tmdb_id))
            selected += 1
            for values in facts.values():
                for value in values:
                    if isinstance(value, str) and value.startswith("Q") and value[1:].isdigit():
                        db.execute("INSERT OR IGNORE INTO entity_ref(id) VALUES (?)", (value,))
        if n % 50_000 == 0:
            set_meta(db, "titles_entities_read", str(n))
            LOG.info("Titres : %s entités lues, %s fiches", n, selected)
        if max_entities and n >= max_entities:
            break
    set_meta(db, "titles_entities_read", str(n))
    if max_entities is None:
        set_meta(db, "titles_complete", "1")
    return db.execute("SELECT COUNT(*) FROM title").fetchone()[0]


def resolve_labels(db: sqlite3.Connection, client: HttpClient, *, max_batches: int | None = None) -> int:
    total = 0
    while True:
        ids = [row[0] for row in db.execute("""
            SELECT r.id FROM entity_ref r LEFT JOIN entity_label l ON l.id=r.id
            WHERE l.id IS NULL ORDER BY r.id LIMIT 50
        """)]
        if not ids:
            break
        data = client.json("https://www.wikidata.org/w/api.php", params={
            "action": "wbgetentities", "ids": "|".join(ids), "props": "labels",
            "languages": "fr|en", "format": "json", "maxlag": 15,
        })
        if "error" in data:
            raise RuntimeError(f"Wikidata : {data['error']}")
        entities = data.get("entities", {})
        for qid in ids:
            labels = entities.get(qid, {}).get("labels", {})
            db.execute("INSERT OR REPLACE INTO entity_label(id,fr,en) VALUES (?,?,?)",
                       (qid, labels.get("fr", {}).get("value"), labels.get("en", {}).get("value")))
        db.commit()
        total += len(ids)
        if max_batches and total >= max_batches * 50:
            break
    return total


def resolve_soundtrack_genres(db: sqlite3.Connection, client: HttpClient,
                             *, max_batches: int | None = None) -> int:
    soundtracks: set[str] = set()
    for (raw,) in db.execute("SELECT wikidata_json FROM title WHERE poster_file IS NOT NULL"):
        soundtracks.update(json.loads(raw)["faits"]["bandes_originales"])
    pending = [qid for qid in sorted(soundtracks) if not db.execute(
        "SELECT 1 FROM soundtrack_checked WHERE id=?", (qid,)).fetchone()]
    total = 0
    for offset in range(0, len(pending), 50):
        if max_batches is not None and offset // 50 >= max_batches:
            break
        ids = pending[offset:offset + 50]
        data = client.json("https://www.wikidata.org/w/api.php", params={
            "action": "wbgetentities", "ids": "|".join(ids), "props": "claims",
            "format": "json", "maxlag": 15,
        })
        if "error" in data:
            raise RuntimeError(f"Wikidata : {data['error']}")
        for qid in ids:
            soundtrack = data.get("entities", {}).get(qid, {})
            for genre in entity_ids(soundtrack, "P136"):
                db.execute("INSERT OR IGNORE INTO soundtrack_genre VALUES (?,?)", (qid, genre))
                db.execute("INSERT OR IGNORE INTO entity_ref VALUES (?)", (genre,))
            db.execute("INSERT OR IGNORE INTO soundtrack_checked VALUES (?)", (qid,))
        db.commit()
        total += len(ids)
    return total

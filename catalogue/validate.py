from __future__ import annotations

import json
import sqlite3
import zipfile
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import ijson

from .config import DRIVE_FOLDER_ID


def validate_json(path: Path, archive_dir: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(path)
    with path.open("rb") as file:
        metadata = next(ijson.items(file, "metadata"))
    if metadata.get("schema_version") != "1.0.0" or not metadata.get("sources"):
        raise ValueError("Métadonnées du catalogue incomplètes")
    if (metadata.get("dossier_drive") or {}).get("id") != DRIVE_FOLDER_ID:
        raise ValueError("Référence du dossier Drive incorrecte")
    archive_names: dict[str, set[str]] = {}
    count = 0
    with closing(sqlite3.connect(":memory:")) as ids, path.open("rb") as file:
        ids.execute("CREATE TABLE id(qid TEXT PRIMARY KEY)")
        for item in ijson.items(file, "titres.item"):
            qid = item.get("id")
            if not qid or item.get("type") not in ("film", "serie"):
                raise ValueError(f"Fiche mal formée : {qid}")
            try:
                ids.execute("INSERT INTO id VALUES (?)", (qid,))
            except sqlite3.IntegrityError as error:
                raise ValueError(f"Identifiant dupliqué : {qid}") from error
            poster = item.get("affiche")
            if not isinstance(poster, dict):
                raise ValueError(f"Affiche manquante : {qid}")
            archive = poster.get("archive")
            internal = poster.get("chemin")
            if not isinstance(archive, str) or not isinstance(internal, str):
                raise ValueError(f"Référence d'affiche invalide : {qid}")
            if archive not in archive_names:
                archive_path = archive_dir / archive
                if not archive_path.is_file():
                    raise FileNotFoundError(archive_path)
                with zipfile.ZipFile(archive_path) as zipped:
                    bad = zipped.testzip()
                    if bad:
                        raise ValueError(f"Archive corrompue : {archive}/{bad}")
                    archive_names[archive] = set(zipped.namelist())
            if internal not in archive_names[archive]:
                raise ValueError(f"Affiche absente de l'archive : {archive}/{internal}")
            if (poster.get("source") != "TMDB" or not poster.get("expiration")
                    or poster.get("dossier_drive_id") != DRIVE_FOLDER_ID):
                raise ValueError(f"Provenance de l'affiche absente : {qid}")
            expires = datetime.fromisoformat(item["tmdb_expire_le"])
            if expires <= datetime.now(timezone.utc):
                raise ValueError(f"Données TMDB à renouveler : {qid}")
            for summary in (item.get("synopsis") or {}).values():
                if not all(summary.get(key) for key in ("texte", "source", "revision", "source_revision", "licence")):
                    raise ValueError(f"Attribution Wikipédia incomplète : {qid}")
            for money_field in ("budget", "recettes"):
                money = item.get(money_field)
                if money and (not isinstance(money.get("montant"), (int, float, Decimal))
                              or money["montant"] < 0 or not money.get("source")):
                    raise ValueError(f"Montant ou source invalide : {qid}/{money_field}")
            if not item.get("provenance_champs"):
                raise ValueError(f"Provenance des champs manquante : {qid}")
            rating = item.get("note")
            if rating and not (0 <= rating["valeur"] <= 10 and rating["votes"] >= 0):
                raise ValueError(f"Note invalide : {qid}")
            year = item.get("annee_sortie")
            if year is not None and not (-9999 <= year <= 9999):
                raise ValueError(f"Année invalide : {qid}")
            if item.get("date_sortie"):
                parsed = date.fromisoformat(item["date_sortie"])
                if year != parsed.year:
                    raise ValueError(f"Date et année contradictoires : {qid}")
            if item.get("top_3_pays_visionnage") is not None:
                raise ValueError(f"Pays de visionnage non vérifiés : {qid}")
            count += 1
    if count != metadata.get("nombre_fiches"):
        raise ValueError(f"Nombre de fiches incorrect : {count} != {metadata.get('nombre_fiches')}")
    if count == 0:
        raise ValueError("Catalogue vide : aucune fiche avec affiche")
    return {"fiches": count, "archives": len(archive_names), "schema_version": metadata.get("schema_version")}

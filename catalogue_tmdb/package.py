from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path

from .config import Paths
from .output import manifest


PART_BYTES = 90 * 1024 * 1024


def _manifest_path(paths: Paths) -> Path:
    return paths.json.with_name("catalogue_tmdb_20000_drive_manifest.json")


def split_for_drive(paths: Paths) -> dict:
    """Découper les gzip sous la limite de 100 Mio du connecteur Drive."""
    manifest_path = _manifest_path(paths)
    result = json.loads(manifest_path.read_text(encoding="utf-8"))
    for archive in result["archives"]:
        source = manifest_path.parent / archive["nom"]
        parts = []
        whole_hash = hashlib.sha256()
        with source.open("rb") as input_file:
            for index, block in enumerate(iter(lambda: input_file.read(PART_BYTES), b""), 1):
                name = f"{source.name}.part{index:03d}"
                destination = source.with_name(name)
                temporary = destination.with_name(name + ".tmp")
                try:
                    with temporary.open("wb") as output_file:
                        output_file.write(block)
                        output_file.flush()
                        os.fsync(output_file.fileno())
                    os.replace(temporary, destination)
                finally:
                    temporary.unlink(missing_ok=True)
                whole_hash.update(block)
                parts.append({"nom": name, "octets": len(block),
                              "sha256": hashlib.sha256(block).hexdigest(),
                              "md5": hashlib.md5(block).hexdigest()})
        if whole_hash.hexdigest() != archive["sha256"]:
            raise ValueError(f"Archive modifiée pendant le découpage : {source.name}")
        archive["parties"] = parts
    temporary_manifest = manifest_path.with_name(manifest_path.name + ".tmp")
    temporary_manifest.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    os.replace(temporary_manifest, manifest_path)
    return result


def package_for_drive(paths: Paths) -> dict:
    """Créer des copies gzip pour les canaux qui limitent la taille par fichier."""
    original = manifest(paths)
    archives = []
    for record, source in zip(original["fichiers"], (paths.json, paths.sqlite), strict=True):
        destination = source.with_name(source.name + ".gz")
        temporary = destination.with_name(destination.name + ".part")
        raw_hash = hashlib.sha256()
        try:
            with source.open("rb") as input_file, temporary.open("wb") as output_file:
                with gzip.GzipFile(filename="", mode="wb", fileobj=output_file,
                                   compresslevel=6, mtime=0) as packed:
                    for block in iter(lambda: input_file.read(4 * 1024 * 1024), b""):
                        raw_hash.update(block)
                        packed.write(block)
                output_file.flush()
                os.fsync(output_file.fileno())
            if raw_hash.hexdigest() != record["sha256"]:
                raise ValueError(f"Source modifiée pendant la compression : {source.name}")
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
        packed_hash = hashlib.sha256()
        packed_md5 = hashlib.md5()
        with destination.open("rb") as input_file:
            for block in iter(lambda: input_file.read(4 * 1024 * 1024), b""):
                packed_hash.update(block)
                packed_md5.update(block)
        archives.append({"nom": destination.name, "octets": destination.stat().st_size,
                         "sha256": packed_hash.hexdigest(), "md5": packed_md5.hexdigest(),
                         "contenu": record})
    result = {"format": "gzip", "archives": archives}
    manifest_path = _manifest_path(paths)
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return split_for_drive(paths)


def restore_package(manifest_path: Path, output_dir: Path) -> list[Path]:
    """Reconstruire et contrôler les originaux depuis les parties téléchargées."""
    specification = json.loads(manifest_path.read_text(encoding="utf-8"))
    output_dir.mkdir(parents=True, exist_ok=True)
    restored = []
    for archive in specification["archives"]:
        original = archive["contenu"]
        for name in (archive["nom"], original["nom"], *(part["nom"] for part in archive["parties"])):
            if Path(name).name != name:
                raise ValueError(f"Nom de fichier non sûr dans le manifeste : {name}")
        destination = output_dir / original["nom"]
        if destination.exists():
            raise FileExistsError(f"Le fichier existe déjà : {destination}")
        joined = output_dir / (archive["nom"] + ".rebuild.part")
        raw_temp = output_dir / (original["nom"] + ".rebuild.part")
        try:
            archive_hash = hashlib.sha256()
            archive_bytes = 0
            with joined.open("wb") as combined:
                for part in archive["parties"]:
                    part_hash = hashlib.sha256()
                    part_md5 = hashlib.md5()
                    part_bytes = 0
                    with (manifest_path.parent / part["nom"]).open("rb") as input_file:
                        for block in iter(lambda: input_file.read(4 * 1024 * 1024), b""):
                            combined.write(block)
                            archive_hash.update(block)
                            part_hash.update(block)
                            part_md5.update(block)
                            archive_bytes += len(block)
                            part_bytes += len(block)
                    if part_bytes != part["octets"] or part_hash.hexdigest() != part["sha256"] or \
                            part_md5.hexdigest() != part["md5"]:
                        raise ValueError(f"Partie endommagée : {part['nom']}")
            if archive_bytes != archive["octets"] or archive_hash.hexdigest() != archive["sha256"]:
                raise ValueError(f"Archive reconstruite incorrecte : {archive['nom']}")
            raw_hash = hashlib.sha256()
            raw_bytes = 0
            with gzip.open(joined, "rb") as packed, raw_temp.open("wb") as output_file:
                for block in iter(lambda: packed.read(4 * 1024 * 1024), b""):
                    output_file.write(block)
                    raw_hash.update(block)
                    raw_bytes += len(block)
            if raw_bytes != original["octets"] or raw_hash.hexdigest() != original["sha256"]:
                raise ValueError(f"Original reconstruit incorrect : {original['nom']}")
            os.replace(raw_temp, destination)
            restored.append(destination)
        finally:
            joined.unlink(missing_ok=True)
            raw_temp.unlink(missing_ok=True)
    return restored

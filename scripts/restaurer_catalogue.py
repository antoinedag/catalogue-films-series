from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import tempfile
from pathlib import Path


def empreintes(path: Path) -> dict:
    sha = hashlib.sha256()
    md5 = hashlib.md5()
    size = 0
    with path.open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            sha.update(block)
            md5.update(block)
            size += len(block)
    return {"octets": size, "sha256": sha.hexdigest(), "md5": md5.hexdigest()}


def verifier(path: Path, spec: dict) -> None:
    actual = empreintes(path)
    for key in ("octets", "sha256", "md5"):
        if key in spec and actual[key] != spec[key]:
            raise ValueError(f"Fichier non conforme ({key}) : {path.name}")


def restaurer(manifest: str | Path, destination: str | Path, format: str = "all") -> list[Path]:
    manifest = Path(manifest).resolve()
    destination = Path(destination).resolve()
    if format not in ("all", "json", "sqlite"):
        raise ValueError("Format attendu : all, json ou sqlite")
    specification = json.loads(manifest.read_text(encoding="utf-8"))
    if specification.get("format") != "gzip":
        raise ValueError("Format de manifeste incompatible")
    selected = [a for a in specification["archives"] if format == "all" or
                a["contenu"]["nom"].endswith(".json" if format == "json" else ".sqlite3")]
    if not selected:
        raise ValueError("Aucune archive correspondant au format demandé")
    for archive in selected:
        for name in (archive["nom"], archive["contenu"]["nom"],
                     *(part["nom"] for part in archive["parties"])):
            if not name or Path(name).name != name or "/" in name or "\\" in name or name in (".", ".."):
                raise ValueError(f"Nom de fichier non sûr : {name}")
        for part in archive["parties"]:
            verifier(manifest.parent / part["nom"], part)
    destination.mkdir(parents=True, exist_ok=True)
    restored = []
    for archive in selected:
        original = archive["contenu"]
        target = destination / original["nom"]
        if target.exists():
            verifier(target, original)
            print(f"Déjà présent et vérifié : {target.name}", flush=True)
            restored.append(target)
            continue
        with tempfile.TemporaryDirectory(prefix=".restauration_", dir=destination) as temporary:
            temporary = Path(temporary)
            joined = temporary / "archive.gz"
            with joined.open("wb") as output:
                for part in archive["parties"]:
                    with (manifest.parent / part["nom"]).open("rb") as source:
                        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
                            output.write(block)
            verifier(joined, archive)
            raw = temporary / "catalogue"
            with gzip.open(joined, "rb") as source, raw.open("wb") as output:
                for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
                    output.write(block)
            verifier(raw, original)
            # Une création concurrente ne doit jamais être écrasée.
            os.link(raw, target)
        restored.append(target)
        print(f"Reconstruit et vérifié : {target.name}", flush=True)
    return restored


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Reconstituer le catalogue avec contrôle SHA-256 et MD5")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--format", choices=("all", "json", "sqlite"), default="all")
    args = parser.parse_args()
    restaurer(args.manifest, args.output_dir, args.format)

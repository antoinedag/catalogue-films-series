from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DRIVE_FOLDER_ID, Paths
from .validate import validate_json


def md5_file(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_remote(local: Path, metadata: dict[str, Any], md5: str) -> None:
    if metadata.get("IsDir") or metadata.get("Size") != local.stat().st_size:
        raise ValueError(f"Taille distante incorrecte : {local.name}")
    hashes = metadata.get("Hashes") or {}
    if hashes.get("MD5", "").lower() != md5.lower():
        raise ValueError(f"MD5 distant incorrect ou absent : {local.name}")


def upload_drive(paths: Paths, remote: str) -> dict[str, Any]:
    """Envoie le JSON et les ZIP à un dossier Drive configuré dans rclone."""
    if not shutil.which("rclone"):
        raise RuntimeError("rclone introuvable ; installer et configurer un remote Google Drive.")
    if ":" not in remote or f"root_folder_id={DRIVE_FOLDER_ID}:" not in remote:
        raise ValueError(f"Le remote doit cibler le dossier dédié : gdrive,root_folder_id={DRIVE_FOLDER_ID}:")
    if not paths.json.is_file():
        raise FileNotFoundError(paths.json)
    validate_json(paths.json, paths.output)
    files = sorted(paths.output.glob("affiches_*.zip")) + [paths.json]
    receipt: dict[str, Any] = {"verifie_le": datetime.now(timezone.utc).isoformat(),
                               "destination": remote, "fichiers": [], "anciennes_archives_supprimees": []}

    def target_for(filename: str) -> str:
        return remote + filename if remote.endswith(":") else remote.rstrip("/") + "/" + filename

    for local in files:
        target = target_for(local.name)
        subprocess.run(["rclone", "copyto", str(local), target, "--retries", "5"], check=True)
        result = subprocess.run(["rclone", "lsjson", "--stat", "--hash", target],
                                check=True, capture_output=True, text=True)
        metadata = json.loads(result.stdout)
        md5 = md5_file(local)
        verify_remote(local, metadata, md5)
        receipt["fichiers"].append({"nom": local.name, "taille": local.stat().st_size,
                                     "md5": md5, "drive_id": metadata.get("ID")})
    listing = subprocess.run(["rclone", "lsjson", remote], check=True,
                             capture_output=True, text=True)
    expected = {local.name for local in files}
    for item in json.loads(listing.stdout):
        name = item.get("Name", "")
        if (not item.get("IsDir") and re.fullmatch(r"affiches_\d{4}\.zip", name)
                and name not in expected):
            subprocess.run(["rclone", "deletefile", target_for(name)], check=True)
            receipt["anciennes_archives_supprimees"].append(name)
    destination = paths.output / "drive_upload_receipt.json"
    destination.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return receipt

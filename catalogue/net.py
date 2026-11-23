from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import requests

LOG = logging.getLogger(__name__)
USER_AGENT = "CatalogueFilmsSeries/0.1 (personal research; https://www.wikidata.org/wiki/Wikidata:Data_access) requests/2"
DOWNLOAD_SEGMENT_BYTES = 512 * 1024 * 1024


class HttpClient:
    def __init__(self, min_interval: float = 0.0, token: str | None = None) -> None:
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"
        self.min_interval = min_interval
        self.last_request = 0.0

    def get(self, url: str, *, params: dict[str, Any] | None = None,
            headers: dict[str, str] | None = None,
            stream: bool = False, timeout: tuple[int, int] = (15, 90)) -> requests.Response:
        for attempt in range(8):
            pause = self.min_interval - (time.monotonic() - self.last_request)
            if pause > 0:
                time.sleep(pause)
            self.last_request = time.monotonic()
            try:
                response = self.session.get(url, params=params, headers=headers,
                                            stream=stream, timeout=timeout)
            except (requests.Timeout, requests.ConnectionError):
                if attempt == 7:
                    raise
                time.sleep(min(2 ** attempt, 60))
                continue
            if response.status_code in (429, 500, 502, 503, 504):
                if attempt == 7:
                    response.raise_for_status()
                wait = response.headers.get("Retry-After")
                response.close()
                time.sleep(int(wait) if wait and wait.isdigit() else min(2 ** attempt, 60))
                continue
            response.raise_for_status()
            return response
        raise RuntimeError("Nombre maximal de tentatives HTTP atteint")

    def json(self, url: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        for attempt in range(10):
            response = self.get(url, params=params)
            try:
                data = response.json()
                retry_after = response.headers.get("Retry-After")
            finally:
                response.close()
            # MediaWiki peut répondre HTTP 200 avec une erreur maxlag dans le JSON.
            if isinstance(data, dict) and data.get("error", {}).get("code") == "maxlag":
                if attempt == 9:
                    raise RuntimeError(f"MediaWiki maxlag persistant : {url}")
                delay = int(retry_after) if retry_after and retry_after.isdigit() else min(5 * 2 ** attempt, 60)
                LOG.warning("MediaWiki maxlag (%s) ; nouvelle tentative dans %s s", url, delay)
                time.sleep(delay)
                continue
            return data
        raise RuntimeError("Nombre maximal de tentatives JSON atteint")


def _verify_md5(path: Path, expected: str) -> None:
    marker = path.with_name(path.name + ".verified.json")
    identity = {"size": path.stat().st_size, "mtime_ns": path.stat().st_mtime_ns,
                "md5": expected.lower()}
    if marker.is_file() and json.loads(marker.read_text("utf-8")) == identity:
        return
    digest = hashlib.md5()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(4 * 1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected.lower():
        raise ValueError(f"Empreinte MD5 incorrecte pour {path} : fichier incomplet ou corrompu")
    marker.write_text(json.dumps(identity, indent=2), encoding="utf-8")


def download_resumable(client: HttpClient, url: str, destination: Path,
                       *, expected_md5: str | None = None) -> None:
    """Télécharge par HTTP Range dans un .part et reprend après interruption."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    part = destination.with_name(destination.name + ".part")
    meta_path = part.with_name(part.name + ".meta.json")
    if destination.exists():
        if expected_md5:
            _verify_md5(destination, expected_md5)
        LOG.info("Déjà présent : %s", destination)
        return
    head = client.session.head(url, allow_redirects=True, timeout=(15, 60))
    head.raise_for_status()
    total = int(head.headers["Content-Length"])
    marker = {"url": url, "length": total, "etag": head.headers.get("ETag"),
              "last_modified": head.headers.get("Last-Modified")}
    if part.exists():
        if not meta_path.exists() or json.loads(meta_path.read_text("utf-8")) != marker:
            raise RuntimeError(f"Téléchargement partiel incompatible avec la source actuelle : {part}")
    else:
        meta_path.write_text(json.dumps(marker, indent=2), encoding="utf-8")
    failures = 0
    while (offset := part.stat().st_size if part.exists() else 0) < total:
        end = min(offset + DOWNLOAD_SEGMENT_BYTES - 1, total - 1)
        headers = {"Range": f"bytes={offset}-{end}",
                   "If-Range": marker["etag"] or marker["last_modified"]}
        try:
            with client.get(url, headers=headers, stream=True, timeout=(20, 120)) as response:
                expected_range = f"bytes {offset}-{end}/{total}"
                if response.status_code != 206 or response.headers.get("Content-Range") != expected_range:
                    raise RuntimeError("Le serveur n'a pas respecté HTTP Range ; reprise refusée")
                with part.open("ab") as file:
                    for chunk in response.iter_content(chunk_size=4 * 1024 * 1024):
                        if chunk:
                            file.write(chunk)
        except (requests.RequestException, OSError) as error:
            # Une longue connexion peut tomber ; les octets déjà écrits restent valides.
            failures = 0 if part.is_file() and part.stat().st_size > offset else failures + 1
            if failures >= 10:
                raise RuntimeError("Téléchargement interrompu après 10 échecs sans progrès") from error
            delay = min(2 ** failures, 60)
            LOG.warning("Connexion interrompue à %.1f%% ; reprise dans %s s : %s",
                        100 * part.stat().st_size / total, delay, error)
            time.sleep(delay)
            continue
        failures = 0
        LOG.info("Téléchargement %s : %.1f%%", destination.name, 100 * part.stat().st_size / total)
    if part.stat().st_size != total:
        raise RuntimeError("Taille du téléchargement incorrecte")
    if expected_md5:
        _verify_md5(part, expected_md5)
    os.replace(part, destination)
    if expected_md5:
        part_marker = part.with_name(part.name + ".verified.json")
        destination_marker = destination.with_name(destination.name + ".verified.json")
        os.replace(part_marker, destination_marker)
    source_path = destination.with_name(destination.name + ".source.json")
    source_path.write_text(json.dumps(marker, indent=2), encoding="utf-8")
    meta_path.unlink(missing_ok=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

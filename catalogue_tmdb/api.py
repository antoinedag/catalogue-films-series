from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from .config import API


LOG = logging.getLogger(__name__)
USER_AGENT = "CatalogueFilmsSeriesTMDB/1.0 (personal noncommercial dataset)"


def read_token() -> str:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
    token = os.environ.get("TMDB_READ_TOKEN")
    if not token and os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                token = winreg.QueryValueEx(key, "TMDB_READ_TOKEN")[0]
        except (OSError, ImportError):
            pass
    if not token:
        raise RuntimeError("Définir TMDB_READ_TOKEN dans .env ou l'environnement.")
    return token.strip()


class ApiClient:
    """Sessions propres à chaque thread, débit global limité et reprises HTTP."""

    def __init__(self, token: str, requests_per_second: float = 8.0) -> None:
        self.token = token
        self.spacing = 1.0 / requests_per_second
        self.lock = threading.Lock()
        self.next_request = 0.0
        self.local = threading.local()

    def _session(self) -> requests.Session:
        session = getattr(self.local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update({"Authorization": f"Bearer {self.token}",
                                    "User-Agent": USER_AGENT, "Accept": "application/json"})
            self.local.session = session
        return session

    def _pace(self) -> None:
        with self.lock:
            now = time.monotonic()
            pause = max(0.0, self.next_request - now)
            self.next_request = max(now, self.next_request) + self.spacing
        if pause:
            time.sleep(pause)

    def get_json(self, path: str, params: dict[str, Any] | None = None,
                 *, max_attempts: int = 8) -> dict[str, Any] | None:
        url = API + path
        for attempt in range(max_attempts):
            self._pace()
            try:
                response = self._session().get(url, params=params, timeout=(15, 90))
            except (requests.Timeout, requests.ConnectionError) as error:
                if attempt == max_attempts - 1:
                    raise
                LOG.warning("Connexion TMDB interrompue (%s) : %s", path, error)
                time.sleep(min(2 ** attempt, 30))
                continue
            try:
                if response.status_code == 404:
                    return None
                if response.status_code in (429, 500, 502, 503, 504):
                    if attempt == max_attempts - 1:
                        response.raise_for_status()
                    retry = response.headers.get("Retry-After", "")
                    pause = int(retry) if retry.isdigit() else min(2 ** attempt, 45)
                    LOG.warning("TMDB HTTP %s sur %s ; reprise dans %s s", response.status_code, path, pause)
                    time.sleep(pause)
                    continue
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError(f"Réponse TMDB inattendue pour {path}")
                return data
            finally:
                response.close()
        raise RuntimeError(f"Nombre maximal de tentatives TMDB atteint pour {path}")


def details(client: ApiClient, kind: str, tmdb_id: int) -> dict[str, Any] | None:
    components = (["credits", "keywords", "release_dates", "watch/providers", "videos",
                   "external_ids", "translations", "alternative_titles"] if kind == "movie" else
                  ["aggregate_credits", "keywords", "content_ratings", "watch/providers",
                   "videos", "external_ids", "translations", "alternative_titles"])
    path = f"/{kind}/{tmdb_id}"
    try:
        return client.get_json(path, {"language": "fr-FR",
                                      "append_to_response": ",".join(components)}, max_attempts=3)
    except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as error:
        if isinstance(error, requests.HTTPError) and error.response is not None and \
                error.response.status_code not in (429, 500, 502, 503, 504):
            raise
        LOG.warning("Réponse TMDB détaillée indisponible pour %s ; récupération par sections", path)
    data = client.get_json(path, {"language": "fr-FR"})
    if data is None:
        return None
    missing = []
    for component in components:
        try:
            value = client.get_json(f"{path}/{component}", {"language": "fr-FR"}, max_attempts=2)
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as error:
            if isinstance(error, requests.HTTPError) and error.response is not None and \
                    error.response.status_code not in (429, 500, 502, 503, 504):
                raise
            LOG.warning("Complément TMDB indisponible : %s/%s", path, component)
            missing.append(component)
            continue
        if value is None:
            missing.append(component)
        else:
            data[component] = value
    data["_missing_appends"] = missing
    return data

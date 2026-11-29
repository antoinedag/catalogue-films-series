"""Check real models/API, source fidelity and catalogue integrity on localhost."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from plateforme.config import database_path


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    args = parser.parse_args()
    client = requests.Session()
    report = {"source_files": {}, "moods": {}}
    manifest = json.loads((ROOT / "docs/version_light_sources.json").read_text())
    for name, expected in manifest["files"].items():
        actual = digest(ROOT / name)
        assert actual == expected, f"Source modifiée : {name}"
        report["source_files"][name] = actual
    before = digest(database_path())

    def post(path, **kwargs):
        response = client.post(args.url + path, timeout=180, **kwargs)
        response.raise_for_status()
        return response.json()

    report["config"] = client.get(args.url + "/api/config", timeout=30).json()
    assert report["config"]["total"] == 20000
    assert post("/api/discover", json={})["step"]
    taste = post("/api/recommend", json={"title_ids": ["movie:157336", "movie:27205", "movie:329865"]})
    assert len(taste["items"]) == 5
    report["taste_count"] = len(taste["items"])
    for emotion in ("happy", "sad", "angry", "neutral"):
        items = post("/api/mood", json={"emotion": emotion})["items"]
        assert len(items) == len({item["id"] for item in items}) == 10
        report["moods"][emotion] = [item["id"] for item in items]
    fixture = ROOT / "artifacts/vision-check"
    image = post("/api/identify", files={"image": ("scene.jpg", (fixture / "inception.jpg").read_bytes(), "image/jpeg")})
    assert image["matches"][0]["movie"].lower() == "inception"
    report["image_top_match"] = image["matches"][0]
    portrait = (fixture / "portrait.jpg").read_bytes()
    report["portrait"] = post("/api/emotion", files={"image": ("portrait.jpg", portrait, "image/jpeg")})
    token = None
    encoded = base64.b64encode(portrait).decode()
    for count in range(1, 16):
        scan = post("/api/analyze-frame", json={"image_base64": encoded, "session_id": token, "reset": count == 1})
        token = scan["session_id"]
        assert scan["captures_valides"] == count, scan
        assert scan["status"] == ("done" if count == 15 else "collecting"), scan
    assert len(scan["films"]) == 10
    report["scan"] = {key: value for key, value in scan.items() if key not in {"films", "session_id"}}
    after = digest(database_path())
    assert before == after, "La base a été modifiée."
    report.update(database_sha256=after, database_unchanged=True)
    output = ROOT / "artifacts/light-integration-report.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Vérifié : sources identiques, quatre modes, vrais modèles, 15 frames, base inchangée.")
    print(output)


if __name__ == "__main__":
    main()

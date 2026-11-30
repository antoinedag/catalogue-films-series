"""Download official inference files with SHA256 checks and bounded retries."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
# Official files and checksum sources are linked in README_INTEGRATION.md.
FILES = [
    ("image", "laion/CLIP-ViT-B-32-laion2B-s34B-b79K", "open_clip_model.safetensors", "clip",
     "ac4f8c4b88af6d963118cbf40ad93176d092abbedfcb752601ae1866352656e6"),
    ("emotion", "trpakov/vit-face-expression", "config.json", "emotion",
     "41a4c8a0f7408831d2d815e1ca99d4613ce81047532b2b421ea7c47f401e4b60"),
    ("emotion", "trpakov/vit-face-expression", "preprocessor_config.json", "emotion",
     "af4eb4d79cf61b47010fc0bc9352ee967579c417423b4917188d809b7e048948"),
    ("emotion", "trpakov/vit-face-expression", "model.safetensors", "emotion",
     "48acf03b1fd90ea45c5e91eb3be2f364cee1c1342639962bd4eae1eac2ad2f93"),
]


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(repo: str, filename: str, destination: Path, expected: str):
    if destination.is_file() and sha256(destination) == expected:
        print(f"Déjà vérifié : {destination}", flush=True)
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".part")
    last_error = None
    for host in ("https://huggingface.co", "https://hf.co", "https://huggingface.co", "https://hf.co"):
        try:
            print(f"Téléchargement : {filename} depuis {host}", flush=True)
            with requests.get(f"{host}/{repo}/resolve/main/{filename}", stream=True, timeout=(15, 45)) as response:
                response.raise_for_status()
                digest = hashlib.sha256()
                with partial.open("wb") as stream:
                    for chunk in response.iter_content(64 * 1024):
                        stream.write(chunk)
                        digest.update(chunk)
            if digest.hexdigest() != expected:
                raise ValueError(f"Empreinte SHA256 inattendue pour {filename}.")
            partial.replace(destination)
            print(f"Téléchargé et vérifié : {destination}", flush=True)
            return
        except (requests.RequestException, ValueError) as error:
            last_error = error
            print(f"Nouvel essai nécessaire : {type(error).__name__}", flush=True)
    raise RuntimeError(f"Impossible de préparer {filename}. Vérifie la connexion puis relance la commande.") from last_error


def main():
    parser = argparse.ArgumentParser(description="Préparer les modèles IA de MovieCard (environ 950 Mo)")
    parser.add_argument("--model", choices=("all", "image", "emotion"), default="all")
    parser.add_argument("--directory", type=Path, default=Path(os.environ.get("MAUVE_MODEL_DIR", ROOT / "artifacts" / "models")))
    args = parser.parse_args()
    for kind, repo, name, folder, expected in FILES:
        if args.model in ("all", kind):
            download(repo, name, args.directory / folder / name, expected)


if __name__ == "__main__":
    main()

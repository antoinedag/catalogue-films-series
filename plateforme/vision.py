"""Lazy, local image inference. No camera, model or network is opened on import."""
from __future__ import annotations

import logging
import os
import threading
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger(__name__)


def model_directory() -> Path:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    path = Path(os.environ.get("MAUVE_MODEL_DIR", ROOT / "artifacts" / "models")).expanduser()
    return path if path.is_absolute() else ROOT / path


class ModelUnavailable(RuntimeError):
    pass


def read_image(data: bytes) -> Image.Image:
    if not data or len(data) > 8 * 1024 * 1024:
        raise ValueError("Choisis une image de moins de 8 Mo.")
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Formats acceptés : JPEG, PNG ou WebP.")
            if image.width * image.height > 16_000_000:
                raise ValueError("L’image dépasse 16 millions de pixels.")
            image.load()
            return ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("Cette image est illisible. Choisis un fichier JPEG, PNG ou WebP.") from error


def model_error(error: Exception) -> ModelUnavailable:
    log.warning("Modèle local indisponible", exc_info=True)
    return ModelUnavailable(
        "Le modèle local est indisponible. Installe les dépendances avec "
        "uv sync --locked --extra ai, puis réessaie. Internet est nécessaire "
        "au premier chargement des modèles. Tu peux aussi lancer "
        "uv run --locked python scripts/preparer_modeles.py avant de démarrer MovieCard."
    )


def aggregate_matches(metadata, distances, indices):
    scores = defaultdict(list)
    for score, index in zip(distances, indices):
        if index >= 0:
            scores[metadata[index]["movie"]].append(float(score))
    results = [{"movie": movie, "score": round(.7 * max(values) + .3 * sum(values) / len(values), 4)}
               for movie, values in scores.items()]
    return sorted(results, key=lambda item: (-item["score"], item["movie"]))


class ImageRecognizer:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or ROOT / 'embeddings'
        self.lock = threading.Lock()

    def identify(self, image: Image.Image, top_k: int = 10) -> list[dict]:
        if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= 100:
            raise ValueError('top_k doit être compris entre 1 et 100.')
        from .light_backend import load_recognizer
        with self.lock:
            try:
                return load_recognizer(self.directory).identify_movie(image, top_k)
            except Exception as error:
                raise model_error(error) from error


class EmotionDetector:
    def __init__(self):
        self.lock = threading.Lock()

    def analyze_frame(self, image: Image.Image, scores: dict, facteur_neutral: float = .12):
        if not 0 < facteur_neutral <= 1:
            raise ValueError('Le facteur neutral doit être compris entre 0 et 1.')
        from .light_backend import load_emotion
        with self.lock:
            try:
                import cv2
                import numpy as np
                source = load_emotion()
                frame = cv2.cvtColor(np.asarray(image.convert('RGB')), cv2.COLOR_RGB2BGR)
                return source.analyser_frame_emotion(frame, scores, facteur_neutral)
            except Exception as error:
                raise model_error(error) from error

    def detect(self, image: Image.Image, facteur_neutral: float = .12) -> dict:
        scores = dict.fromkeys(('happy', 'sad', 'angry', 'neutral'), 0.)
        emotion = self.analyze_frame(image, scores, facteur_neutral)
        if emotion is None:
            raise ValueError('Aucun visage détecté. Essaie une photo de face mieux éclairée, ou choisis ton humeur.')
        return {'emotion': emotion, 'scores': {key: value / 100 for key, value in scores.items()},
                'neutral_factor': facteur_neutral}


@lru_cache(maxsize=1)
def image_recognizer() -> ImageRecognizer:
    return ImageRecognizer()


@lru_cache(maxsize=1)
def emotion_detector() -> EmotionDetector:
    return EmotionDetector()

"""Lazy, local image inference. No camera, model or network is opened on import."""
from __future__ import annotations

import json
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
    return Path(os.environ.get("MAUVE_MODEL_DIR", ROOT / "artifacts" / "models"))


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
        "uv run --locked python scripts/preparer_modeles.py avant de démarrer Mauve."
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
        self.directory = directory or ROOT / "embeddings"
        self.lock = threading.Lock()
        self.model = None

    def _load(self):
        if self.model is not None:
            return
        import faiss
        import numpy as np
        import open_clip
        import torch

        embeddings = np.load(self.directory / "embeddings.npy", allow_pickle=False).astype("float32")
        metadata = json.loads((self.directory / "metadata.json").read_text(encoding="utf-8"))
        if embeddings.ndim != 2 or embeddings.shape != (len(metadata), 512) or not len(metadata):
            raise ValueError("Index d’images incompatible avec ViT-B-32.")
        if not np.isfinite(embeddings).all() or any(not isinstance(row.get("movie"), str) for row in metadata):
            raise ValueError("Index d’images endommagé.")
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        if (norms <= 0).any():
            raise ValueError("Vecteur d’image nul.")
        embeddings /= norms
        index = faiss.IndexFlatIP(embeddings.shape[1])
        index.add(embeddings)
        weights = model_directory() / "clip" / "open_clip_model.safetensors"
        cfg = open_clip.get_pretrained_cfg("ViT-B-32", "laion2b_s34b_b79k")
        model, _, preprocess = open_clip.create_model_and_transforms(
            "ViT-B-32", pretrained=str(weights) if weights.is_file() else "laion2b_s34b_b79k", device="cpu",
            image_mean=cfg.get("mean"), image_std=cfg.get("std"),
            image_interpolation=cfg.get("interpolation", "bicubic"), image_resize_mode=cfg.get("resize_mode", "shortest"),
        )
        model.eval()
        self.index, self.metadata, self.preprocess = index, metadata, preprocess
        self.torch = torch
        self.model = model

    def identify(self, image: Image.Image, top_k: int = 10) -> list[dict]:
        if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= 100:
            raise ValueError("top_k doit être compris entre 1 et 100.")
        with self.lock:
            try:
                self._load()
                with self.torch.inference_mode():
                    vector = self.model.encode_image(self.preprocess(image).unsqueeze(0))
                    vector /= vector.norm(dim=-1, keepdim=True).clamp_min(1e-12)
                distances, indices = self.index.search(vector.cpu().numpy().astype("float32"), min(top_k, len(self.metadata)))
            except Exception as error:
                raise model_error(error) from error
        return aggregate_matches(self.metadata, distances[0], indices[0])


class EmotionDetector:
    def __init__(self):
        self.lock = threading.Lock()
        self.classifier = None

    def detect(self, image: Image.Image, facteur_neutral: float = .12) -> dict:
        if not 0 < facteur_neutral <= 1:
            raise ValueError("Le facteur neutral doit être compris entre 0 et 1.")
        with self.lock:
            try:
                import cv2
                import numpy as np

                face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
                rgb = np.asarray(image)
                # Bound face detection cost for uploaded photos.
                scale = min(1., 1000 / max(image.size))
                if scale < 1:
                    rgb = cv2.resize(rgb, None, fx=scale, fy=scale)
                faces = face_cascade.detectMultiScale(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY),
                                                      scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
            except Exception as error:
                raise model_error(error) from error
            if not len(faces):
                raise ValueError("Aucun visage détecté. Essaie une photo de face mieux éclairée, ou choisis ton humeur.")
            x, y, w, h = max(faces, key=lambda box: box[2] * box[3])
            mx, my = int(w * .25), int(h * .25)
            crop = rgb[max(0, y-my):min(rgb.shape[0], y+h+my), max(0, x-mx):min(rgb.shape[1], x+w+mx)]
            lab = cv2.cvtColor(crop, cv2.COLOR_RGB2LAB)
            light, a, b = cv2.split(lab)
            light = cv2.createCLAHE(clipLimit=2., tileGridSize=(8, 8)).apply(light)
            face = Image.fromarray(cv2.cvtColor(cv2.merge((light, a, b)), cv2.COLOR_LAB2RGB))
            try:
                if self.classifier is None:
                    from transformers import AutoImageProcessor, pipeline
                    local = model_directory() / "emotion"
                    complete = all((local / name).is_file() for name in ("config.json", "preprocessor_config.json", "model.safetensors"))
                    source = str(local) if complete else "trpakov/vit-face-expression"
                    processor = AutoImageProcessor.from_pretrained(source, use_fast=False)
                    self.classifier = pipeline("image-classification", model=source, image_processor=processor, device=-1)
                # Explicitly request all seven labels: this pipeline treats None as its default top five.
                predictions = self.classifier(face, top_k=7)
            except Exception as error:
                raise model_error(error) from error
        scores = {p["label"].lower(): float(p["score"]) for p in predictions
                  if p["label"].lower() in {"happy", "sad", "angry", "neutral"}}
        if len(scores) != 4:
            raise ModelUnavailable("Le modèle d’expression ne renvoie pas les quatre catégories attendues.")
        emotion = max(scores, key=lambda key: scores[key] * (facteur_neutral if key == "neutral" else 1))
        return {"emotion": emotion, "scores": scores, "neutral_factor": facteur_neutral}


@lru_cache(maxsize=1)
def image_recognizer() -> ImageRecognizer:
    return ImageRecognizer()


@lru_cache(maxsize=1)
def emotion_detector() -> EmotionDetector:
    return EmotionDetector()

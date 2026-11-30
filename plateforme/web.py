"""Run MovieCard locally: uv run --locked python -m plateforme.web."""
from __future__ import annotations

import argparse
import base64
import binascii
from io import BytesIO
from pathlib import Path

from flask import Flask, Request, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .catalogue import CatalogueDatabaseError, CatalogueRepository
from .discovery import BRAND, DiscoveryService
from .recommendation import RecommendationEngine
from .image_catalogue import ImageCatalogue
from .mood import MoodRecommender
from .vision import ModelUnavailable, emotion_detector, image_recognizer, read_image
from .emotion_scan import EmotionScans


class MemoryUploadRequest(Request):
    """Keep bounded image uploads in RAM instead of Werkzeug's temporary files."""
    def _get_file_stream(self, total_content_length, content_type, filename=None, content_length=None):
        return BytesIO()


def create_app(db_path: str | Path | None = None) -> Flask:
    app = Flask(__name__, static_folder="web_assets", static_url_path="/assets")
    app.request_class = MemoryUploadRequest
    app.config["MAX_CONTENT_LENGTH"] = 32 * 1024
    app.config["MAX_FORM_PARTS"] = 4
    app.json.ensure_ascii = False
    service = DiscoveryService(CatalogueRepository(db_path))
    app.extensions["discovery"] = service
    recommender = RecommendationEngine(service)
    app.extensions["recommender"] = recommender
    app.extensions["mood"] = MoodRecommender(service)
    app.extensions["image_catalogue"] = ImageCatalogue(service)
    app.extensions["image_recognizer"] = image_recognizer()
    app.extensions["emotion_detector"] = emotion_detector()
    app.extensions["emotion_scans"] = EmotionScans()

    @app.before_request
    def upload_limit():
        if request.endpoint in {"identify", "emotion"}:
            request.max_content_length = 9 * 1024 * 1024
        elif request.endpoint == "analyze_frame":
            request.max_content_length = 12 * 1024 * 1024

    def uploaded_image():
        if "image" not in request.files:
            raise ValueError("Ajoute une image dans le champ image.")
        return read_image(request.files["image"].read(8 * 1024 * 1024 + 1))

    @app.post("/api/identify")
    def identify():
        matches = app.extensions["image_recognizer"].identify(uploaded_image())
        return jsonify(app.extensions["image_catalogue"].resolve(matches))

    @app.post("/api/emotion")
    def emotion():
        return jsonify(app.extensions["emotion_detector"].detect(uploaded_image()))

    @app.post("/api/analyze-frame")
    def analyze_frame():
        data = request.get_json()
        if not isinstance(data, dict) or not isinstance(data.get("image_base64"), str):
            raise ValueError("Une image_base64 est attendue.")
        try:
            encoded = data["image_base64"].split(",", 1)[-1]
            image = read_image(base64.b64decode(encoded, validate=True))
        except (binascii.Error, ValueError) as error:
            raise ValueError("Image base64 invalide ou non prise en charge.") from error
        result = app.extensions["emotion_scans"].analyze(
            image, app.extensions["emotion_detector"], data.get("session_id"), data.get("reset", False))
        if result["status"] == "done":
            result["films"] = app.extensions["mood"].recommend(result["emotion"])["items"]
        return jsonify(result)

    @app.post("/api/mood")
    def mood():
        data = request.get_json()
        if not isinstance(data, dict):
            raise ValueError("Une humeur est attendue.")
        return jsonify(app.extensions["mood"].recommend(data.get("emotion")))

    @app.errorhandler(ModelUnavailable)
    def unavailable(error):
        return jsonify(error=str(error)), 503

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/api/config")
    def config():
        return jsonify(service.config())

    @app.post("/api/discover")
    def discover():
        return jsonify(service.discover(request.get_json()))

    @app.get("/api/titles/<title_id>")
    def title(title_id):
        item = service.detail(title_id)
        if item is None:
            return jsonify(error="Ce titre est introuvable."), 404

        item["recommendations"] = recommender.detail_sections(title_id)
        return jsonify(item)

    @app.get("/api/search")
    def search():
        query = request.args.get("q", "")
        if request.args.get("scope") == "all":
            if len(query) > 120:
                raise ValueError("La recherche doit contenir au maximum 120 caractères.")
            if len(query.strip()) < 2:
                return jsonify(items=[], has_more=False)
            return jsonify(service.repository.search_titles(query, limit=8))
        return jsonify(recommender.search(query))

    @app.post("/api/recommend")
    def recommend():
        data = request.get_json()
        if not isinstance(data, dict) or not isinstance(data.get("title_ids"), list) or len(data["title_ids"]) != 3:
            raise ValueError("Sélectionne exactement trois films différents.")
        return jsonify(recommender.recommend(data["title_ids"]))

    @app.errorhandler(ValueError)
    def bad_request(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(CatalogueDatabaseError)
    def database_error(error):
        app.logger.error("Catalogue indisponible: %s", error)
        return jsonify(error="Le catalogue est momentanément indisponible."), 503

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error="Requête invalide." if error.code == 400 else error.description), error.code

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=()"
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' https://image.tmdb.org data: blob:; media-src 'self' blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app


def main():
    parser = argparse.ArgumentParser(description=f"{BRAND}, découverte locale de films et séries")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", type=Path)
    args = parser.parse_args()
    print("Préparation du catalogue en lecture seule…", flush=True)
    try:
        app = create_app(args.db)
    except (FileNotFoundError, CatalogueDatabaseError) as error:
        parser.exit(1, f"Impossible de démarrer : {error}\n")
    print(f"{BRAND} est prête : http://localhost:{args.port} (Ctrl+C pour arrêter)", flush=True)
    app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()

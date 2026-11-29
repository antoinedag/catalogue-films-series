"""Compatibility CLI using the same mood rules and catalogue as Mauve."""
from pathlib import Path
from plateforme.catalogue import CatalogueRepository, DEFAULT_DATABASE
from plateforme.discovery import DiscoveryService
from plateforme.mood import MOOD_GENRE_MAP, MOOD_EXCLUDE_MAP, MoodRecommender


def trouver_base_sqlite(dossier_db=None):
    if dossier_db is None:
        return str(DEFAULT_DATABASE)
    path = Path(dossier_db).expanduser()
    if path.is_file():
        return str(path)
    files = [p for p in path.iterdir() if p.is_file() and p.suffix in {".db", ".sqlite", ".sqlite3"} and p.stat().st_size > 0]
    if not files:
        raise FileNotFoundError(f"Aucune base SQLite dans {path}")
    return str(max(files, key=lambda p: p.stat().st_size))


def recommander_films_fr(emotion, dossier_db=None, limite=10, pool_candidats=50):
    import pandas as pd
    repository = CatalogueRepository(trouver_base_sqlite(dossier_db))
    service = DiscoveryService(repository)
    result = MoodRecommender(service).recommend(emotion, limite, pool_candidats)
    rows = []
    for item in result["items"]:
        detail = repository.get_title(item["id"]) or {}
        rows.append({"Titre": item["titre"], "Annee": item["annee"], "Note": item["note"],
                     "Genres_Humeur": ", ".join(item["mood_genres"]), "Score_Humeur": item["mood_score"],
                     "Synopsis": (detail.get("synopsis") or {}).get("fr")})
    return pd.DataFrame(rows, columns=["Titre", "Annee", "Note", "Genres_Humeur", "Score_Humeur", "Synopsis"])


if __name__ == "__main__":
    import argparse
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Recommandation selon une humeur choisie ou une webcam")
    parser.add_argument("--emotion", choices=sorted(MOOD_GENRE_MAP), default="neutral")
    parser.add_argument("--webcam", action="store_true")
    parser.add_argument("--db", type=Path)
    args = parser.parse_args()
    if args.webcam:
        from emotion_record import detecter_humeur_webcam
        args.emotion = detecter_humeur_webcam()
    print(recommander_films_fr(args.emotion, args.db).to_string(index=False, max_colwidth=100))

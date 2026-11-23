from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from .config import IMDB_RATINGS_URL, WIKIDATA_DUMP_MD5, WIKIDATA_DUMP_URL, Paths
from .drive import upload_drive
from .export import compute_popularity, export_json, output_manifest, package_posters
from .imdb import import_ratings
from .net import HttpClient, download_resumable
from .store import connect, get_meta
from .tmdb import client_from_env, enrich_titles
from .validate import validate_json
from .wikidata import build_classes, import_titles, resolve_labels, resolve_soundtrack_genres
from .wikipedia import enrich_synopses

LOG = logging.getLogger(__name__)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Construire un catalogue JSON de films et séries.")
    parser.add_argument("--data-dir", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("download", help="Télécharger Wikidata et IMDb avec reprise HTTP")
    indexing = sub.add_parser("index", help="Indexer le dump Wikidata et les notes IMDb")
    indexing.add_argument("--dump", type=Path, help="Dump Wikidata local (pour essai)")
    indexing.add_argument("--ratings", type=Path, help="title.ratings.tsv.gz local (pour essai)")
    indexing.add_argument("--max-entities", type=int, help="Limiter un essai du parseur")
    enrich = sub.add_parser("enrich", help="Compléter les titres avec TMDB et télécharger les affiches")
    enrich.add_argument("--limit", type=int, help="Nombre maximal de fiches pour un essai")
    wiki = sub.add_parser("wikipedia", help="Extraire les résumés multilingues avec Beautiful Soup")
    wiki.add_argument("--limit", type=int, default=10_000, help="Nombre de fiches prioritaires")
    wiki.add_argument("--max-pages", type=int, help="Nombre maximal de pages pour un essai")
    sub.add_parser("resolve", help="Résoudre les noms Wikidata liés aux fiches")
    sub.add_parser("export", help="Construire les ZIP, calculer la popularité et écrire le JSON")
    sub.add_parser("validate", help="Valider le JSON et toutes les affiches")
    sub.add_parser("manifest", help="Afficher tailles et empreintes SHA-256 à vérifier sur Drive")
    sub.add_parser("status", help="Afficher la progression du téléchargement et des étapes")
    upload = sub.add_parser("upload-drive", help="Envoyer et vérifier JSON/ZIP sur Drive avec rclone")
    upload.add_argument("--remote", required=True, help="Dossier rclone, par exemple gdrive:Catalogue Films et Séries")
    refresh = sub.add_parser("refresh", help="Renouveler les données TMDB arrivées à échéance")
    refresh.add_argument("--limit", type=int)
    refresh.add_argument("--drive-remote", help="Dossier rclone pour republier après validation")
    run = sub.add_parser("run", help="Exécuter tout le pipeline (nécessite TMDB_READ_TOKEN)")
    run.add_argument("--drive-remote", help="Dossier rclone pour envoyer après validation")
    return parser


def main() -> None:
    args = _parser().parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    paths = Paths(args.data_dir.resolve())
    paths.prepare()
    if args.command == "upload-drive":
        print(json.dumps(upload_drive(paths, args.remote), ensure_ascii=False, indent=2))
        return
    if args.command in ("download", "run"):
        client = HttpClient()
        download_resumable(client, WIKIDATA_DUMP_URL, paths.wikidata,
                           expected_md5=WIKIDATA_DUMP_MD5)
        download_resumable(client, IMDB_RATINGS_URL, paths.imdb_ratings)
        if args.command == "download":
            return
    db = connect(paths.db)
    try:
        if args.command == "status":
            partial = paths.wikidata.with_name(paths.wikidata.name + ".part")
            marker = partial.with_name(partial.name + ".meta.json")
            total = json.loads(marker.read_text("utf-8")).get("length") if marker.is_file() else None
            print(json.dumps({
                "wikidata": {"termine": paths.wikidata.is_file(),
                             "octets_telecharges": paths.wikidata.stat().st_size if paths.wikidata.is_file()
                             else partial.stat().st_size if partial.is_file() else 0,
                             "octets_attendus": total},
                "etapes": {key: get_meta(db, key) == "1" for key in
                           ("classes_complete", "titles_complete", "ratings_complete")},
                "relations_de_classes_indexees": db.execute("SELECT COUNT(*) FROM class_edge").fetchone()[0],
                "entites_lues_classes": int(get_meta(db, "classes_entities_read") or 0),
                "entites_lues_titres": int(get_meta(db, "titles_entities_read") or 0),
                "fiches_indexees": db.execute("SELECT COUNT(*) FROM title").fetchone()[0],
                "affiches_obtenues": db.execute("SELECT COUNT(*) FROM title WHERE poster_file IS NOT NULL").fetchone()[0],
                "json_produit": paths.json.is_file(),
            }, ensure_ascii=False, indent=2))
            return
        if args.command in ("index", "run"):
            dump = args.dump if args.command == "index" and args.dump else paths.wikidata
            ratings = args.ratings if args.command == "index" and args.ratings else paths.imdb_ratings
            build_classes(db, dump, max_entities=getattr(args, "max_entities", None))
            count = import_titles(db, dump, max_entities=getattr(args, "max_entities", None))
            LOG.info("%s titres indexés", count)
            import_ratings(db, ratings)
            if args.command == "index":
                return
        if args.command in ("enrich", "run", "refresh"):
            result = enrich_titles(db, client_from_env(), paths.posters,
                                   limit=getattr(args, "limit", None), refresh=args.command == "refresh")
            LOG.info("TMDB : %s", result)
            if args.command == "enrich":
                return
        if args.command in ("wikipedia", "run"):
            result = enrich_synopses(db, HttpClient(min_interval=0.5),
                                     limit=getattr(args, "limit", 10_000),
                                     max_pages=getattr(args, "max_pages", None))
            LOG.info("Wikipédia : %s", result)
            if args.command == "wikipedia":
                return
        if args.command in ("resolve", "run"):
            client = HttpClient(min_interval=0.5)
            LOG.info("Bandes originales : %s", resolve_soundtrack_genres(db, client))
            LOG.info("Noms : %s", resolve_labels(db, client))
            if args.command == "resolve":
                return
        if args.command in ("export", "run", "refresh"):
            archives = package_posters(db, paths)
            compute_popularity(db)
            output = export_json(db, paths)
            LOG.info("JSON : %s ; %s archives", output, len(archives))
            if args.command == "export":
                return
        if args.command in ("validate", "run", "refresh"):
            print(json.dumps(validate_json(paths.json, paths.output), ensure_ascii=False, indent=2))
            if args.command in ("run", "refresh") and args.drive_remote:
                print(json.dumps(upload_drive(paths, args.drive_remote), ensure_ascii=False, indent=2))
        elif args.command == "manifest":
            print(json.dumps(output_manifest(paths), ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()

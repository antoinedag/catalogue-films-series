from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from .config import DEFAULT_TARGET, Paths
from .output import build_outputs, manifest, validate
from .package import package_for_drive, restore_package, split_for_drive
from .work import collect, connect, set_meta, status


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(description="Catalogue TMDB limité aux films et séries populaires")
    command.add_argument("--data-dir", type=Path,
                         default=Path(__file__).resolve().parents[1] / "data_tmdb")
    sub = command.add_subparsers(dest="command", required=True)
    for name in ("run", "refresh"):
        item = sub.add_parser(name, help="Construire ou renouveler le JSON et SQLite")
        item.add_argument("--target-per-type", type=int, default=DEFAULT_TARGET)
        item.add_argument("--workers", type=int, default=8)
    sub.add_parser("status", help="Afficher l'avancement et les fichiers produits")
    sub.add_parser("validate", help="Vérifier les 2 formats par lecture progressive")
    sub.add_parser("manifest", help="Afficher les tailles et SHA-256 des 2 fichiers")
    sub.add_parser("package", help="Créer des copies gzip et un manifeste pour Drive")
    sub.add_parser("split", help="Découper les archives existantes sous 100 Mio pour Drive")
    restore = sub.add_parser("restore", help="Reconstituer JSON et SQLite depuis les morceaux Drive")
    restore.add_argument("--manifest", type=Path, required=True)
    restore.add_argument("--output-dir", type=Path, required=True)
    return command


def main() -> None:
    args = parser().parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.command == "restore":
        files = restore_package(args.manifest.resolve(), args.output_dir.resolve())
        print(json.dumps({"fichiers_reconstitues": [str(path) for path in files]},
                         ensure_ascii=False, indent=2))
        return
    paths = Paths(args.data_dir.resolve())
    if args.command == "status":
        print(json.dumps(status(paths), ensure_ascii=False, indent=2))
        return
    if args.command in ("validate", "manifest", "package", "split"):
        result = (validate(paths) if args.command == "validate" else
                  manifest(paths) if args.command == "manifest" else
                  package_for_drive(paths) if args.command == "package" else split_for_drive(paths))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if args.workers < 1 or args.workers > 16:
        raise ValueError("--workers doit être entre 1 et 16")
    paths.prepare()
    db = connect(paths.db)
    try:
        day = collect(db, paths, target_per_type=args.target_per_type,
                      refresh=args.command == "refresh", workers=args.workers)
        metadata = build_outputs(db, paths, args.target_per_type)
        result = validate(paths)
        set_meta(db, "validated_at", datetime.now(timezone.utc).isoformat())
        print(json.dumps({"classement_du": day.isoformat(), "metadata": metadata,
                          "validation": result, "json": str(paths.json),
                          "sqlite": str(paths.sqlite)}, ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()

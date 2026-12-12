"""Command-line entry point: python -m retrieval import-jsonl ..."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .ingest import import_jsonl
from .store import PageStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m retrieval", description="Local page indexing tools")
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("import-jsonl", help="Atomically import crawler pages")
    ingest.add_argument("source", type=Path, help="Crawler schema-1 UTF-8 JSONL file")
    ingest.add_argument("--database", type=Path, required=True, help="SQLite database path")
    args = parser.parse_args(argv)

    try:
        if str(args.database) == ":memory:":
            raise ValueError("An on-disk database path is required for this command")
        # Also catch hard links: an empty source must never become its own DB.
        if args.source.resolve() == args.database.resolve() or (
            args.database.exists() and args.source.samefile(args.database)
        ):
            raise ValueError("Source and database must be different files")
        if not args.source.is_file():
            raise ValueError(f"Source is not a file: {args.source}")
        with PageStore(args.database) as store:
            imported = import_jsonl(store, args.source)
            report = {"records_imported": imported, "total_pages": store.count()}
    except (OSError, sqlite3.Error, ValueError, TypeError) as error:
        print(f"Import failed: {error}", file=sys.stderr)
        return 1

    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

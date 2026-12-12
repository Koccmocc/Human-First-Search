"""Command-line entry point for local import and keyword search."""

import argparse
from dataclasses import asdict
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
    search = commands.add_parser("search-keyword", help="Find Top-K pages with BM25")
    search.add_argument("query", help="Ordinary words; FTS operators are treated as words")
    search.add_argument("--database", type=Path, required=True, help="Existing SQLite database")
    search.add_argument("--top-k", type=int, default=10, help="Maximum results, 0 to 1000 (default 10)")
    args = parser.parse_args(argv)

    try:
        if str(args.database) == ":memory:":
            raise ValueError("An on-disk database path is required for this command")
        if args.command == "import-jsonl":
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
        else:
            if not args.database.is_file():
                raise ValueError(f"Database is not a file: {args.database}")
            with PageStore(args.database) as store:
                report = {"mode": "keyword", "results": [asdict(page) for page in
                          store.search_keyword(args.query, top_k=args.top_k)]}
    except (OSError, sqlite3.Error, ValueError, TypeError) as error:
        operation = "Import" if args.command == "import-jsonl" else "Search"
        print(f"{operation} failed: {error}", file=sys.stderr)
        return 1

    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

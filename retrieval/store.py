"""Durable schema-1 page storage; search indexes are added in later increments."""

from collections.abc import Iterable, Mapping
from contextlib import contextmanager
import hashlib
import json
from os import PathLike
import sqlite3


_APPLICATION_ID = 0x48465352  # HFSR: do not adopt an unrelated SQLite database.
_SCHEMA_VERSION = 1
_CORE_FIELDS = ("page_id", "url", "title", "text", "text_hash")


def _encode_page(record: Mapping[str, object]) -> tuple[str, ...]:
    if not isinstance(record, Mapping):
        raise TypeError("A page must be a mapping")
    page = dict(record)
    if type(page.get("schema_version")) is not int or page["schema_version"] != 1:
        raise ValueError("Expected integer corpus schema_version 1")
    for field in _CORE_FIELDS:
        if not isinstance(page.get(field), str):
            raise TypeError(f"{field} must be a string")
    if not page["url"].strip() or not page["text"].strip():
        raise ValueError("url and text must not be blank")
    # Verify exact UTF-8 bytes; normalization belongs to the crawler.
    for field, source in (("page_id", "url"), ("text_hash", "text")):
        expected = "sha256:" + hashlib.sha256(page[source].encode("utf-8")).hexdigest()
        if page[field] != expected:
            raise ValueError(f"{field} does not match exact {source} bytes")
    if any(not isinstance(key, str) for key in page):
        raise TypeError("Page field names must be strings")
    metadata = {key: value for key, value in page.items() if key not in _CORE_FIELDS}
    encoded = json.dumps(metadata, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return tuple(page[field] for field in _CORE_FIELDS) + (encoded,)


class PageStore:
    """One SQLite connection, used and closed by its creating thread.

    Each write call commits independently; the context manager only closes the
    connection. Use upsert_many for an all-or-nothing batch. Parent directories
    must already exist. Passing ':memory:' creates a nonpersistent test store.
    """

    def __init__(self, path: str | PathLike[str]):
        self._connection = sqlite3.connect(path, isolation_level=None)
        # Python 3.11 uses isolation_level=None; newer versions also expose this
        # switch. SQL BEGIN/COMMIT/ROLLBACK below own every transaction explicitly.
        if hasattr(self._connection, "autocommit"):
            self._connection.autocommit = True
        self._connection.row_factory = sqlite3.Row
        try:
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._initialize()
        except BaseException:
            self.close()
            raise

    @contextmanager
    def _transaction(self):
        self._connection.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._connection.execute("COMMIT")
        except BaseException:
            if self._connection.in_transaction:
                self._connection.execute("ROLLBACK")
            raise

    def _initialize(self) -> None:
        with self._transaction():
            application_id = self._connection.execute("PRAGMA application_id").fetchone()[0]
            version = self._connection.execute("PRAGMA user_version").fetchone()[0]
            if application_id == _APPLICATION_ID and version == _SCHEMA_VERSION:
                return
            objects = self._connection.execute(
                "SELECT name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"
            ).fetchall()
            if application_id != 0 or version != 0 or objects:
                raise ValueError("Unrelated database or unsupported retrieval schema version")
            self._connection.execute("""
                CREATE TABLE pages (
                    page_id TEXT PRIMARY KEY NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    text TEXT NOT NULL,
                    text_hash TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                )
            """)
            self._connection.execute(f"PRAGMA application_id = {_APPLICATION_ID}")
            self._connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    def upsert(self, record: Mapping[str, object]) -> None:
        """Insert a page or replace all of its content and metadata by page_id."""
        self.upsert_many((record,))

    def upsert_many(self, records: Iterable[Mapping[str, object]]) -> int:
        """Atomically save a finite batch; return input count, including repeats.

        A later record with the same page_id wins. Validation, iteration and SQL
        failures roll back every write in this call. Unmentioned pages remain.
        """
        count = 0
        with self._transaction():
            for record in records:
                self._connection.execute("""
                    INSERT INTO pages (page_id, url, title, text, text_hash, metadata_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(page_id) DO UPDATE SET
                        url = excluded.url, title = excluded.title,
                        text = excluded.text, text_hash = excluded.text_hash,
                        metadata_json = excluded.metadata_json
                """, _encode_page(record))
                count += 1
        return count

    def get(self, page_id: str) -> dict[str, object] | None:
        """Return a detached schema-1 record, or None when it is absent."""
        row = self._connection.execute(
            "SELECT * FROM pages WHERE page_id = ?", (page_id,)
        ).fetchone()
        if row is None:
            return None
        page = json.loads(row["metadata_json"])
        page.update({field: row[field] for field in _CORE_FIELDS})
        return page

    def delete(self, page_id: str) -> bool:
        """Delete one page; report whether it existed. Repeated deletion is safe."""
        with self._transaction():
            cursor = self._connection.execute("DELETE FROM pages WHERE page_id = ?", (page_id,))
        return cursor.rowcount == 1

    def count(self) -> int:
        return self._connection.execute("SELECT count(*) FROM pages").fetchone()[0]

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "PageStore":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

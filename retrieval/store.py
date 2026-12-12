"""Durable schema-1 corpus pages with a synchronized BM25 search index."""

from collections.abc import Iterable, Mapping
from contextlib import contextmanager
import hashlib
import json
from os import PathLike
import sqlite3

from .keyword import KeywordPage, keyword_expression
from .schema import initialize_schema
from .semantic import SemanticPage, search_semantic
from .vectors import prepare_embeddings, write_embeddings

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
    def _transaction(self, *, write: bool = True):
        self._connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self._connection.execute("COMMIT")
        except BaseException:
            if self._connection.in_transaction:
                self._connection.execute("ROLLBACK")
            raise

    def _initialize(self) -> None:
        with self._transaction():
            initialize_schema(self._connection)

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
                self._upsert_encoded(_encode_page(record))
                count += 1
        return count

    def _upsert_encoded(self, record: tuple) -> None:
        self._connection.execute("""
            INSERT INTO pages (page_id, url, title, text, text_hash, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(page_id) DO UPDATE SET
                url = excluded.url, title = excluded.title,
                text = excluded.text, text_hash = excluded.text_hash,
                metadata_json = excluded.metadata_json
        """, record)

    def upsert_indexed(self, record: Mapping, profile: Mapping, chunks, vectors) -> str:
        """Commit page, FTS and precomputed embeddings together; return fingerprint."""
        encoded = _encode_page(record)
        prepared = prepare_embeddings(profile, chunks, vectors, encoded[3])
        with self._transaction():
            self._upsert_encoded(encoded)
            return write_embeddings(self._connection, encoded[0], encoded[4], prepared)

    def save_embeddings(self, page_id: str, text_hash: str, profile: Mapping, chunks, vectors) -> str:
        """Backfill an existing page; reject results for a changed/deleted source."""
        page = self.get(page_id)
        if page is None:
            raise KeyError(page_id)
        if page["text_hash"] != text_hash:
            raise ValueError("Page text differs from the embedding source")
        prepared = prepare_embeddings(profile, chunks, vectors, page["text"])
        with self._transaction():
            return write_embeddings(self._connection, page_id, text_hash, prepared)

    def embedding_count(self, page_id: str, fingerprint: str) -> int | None:
        """Return chunk count, including zero, or None when this profile is not ready."""
        row = self._connection.execute("""
            SELECT count(c.chunk_index) AS chunks FROM semantic_pages AS s
            JOIN pages AS p ON p.id = s.page_id AND p.text_hash = s.text_hash
            LEFT JOIN semantic_chunks AS c ON c.page_id = s.page_id AND c.fingerprint = s.fingerprint
            WHERE p.page_id = ? AND s.fingerprint = ? GROUP BY s.page_id, s.fingerprint
        """, (page_id, fingerprint)).fetchone()
        return None if row is None else row["chunks"]

    def search_semantic(self, query_vector, fingerprint: str, *, top_k: int = 10) -> list[SemanticPage]:
        """Return distinct pages by maximum chunk cosine, in one read snapshot."""
        if isinstance(top_k, bool) or not isinstance(top_k, int):
            raise TypeError("top_k must be an integer")
        if not 0 <= top_k <= 1000:
            raise ValueError("top_k must be between 0 and 1000")
        with self._transaction(write=False):
            return search_semantic(self._connection, query_vector, fingerprint, top_k)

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

    def search_keyword(self, query: str, *, top_k: int = 10) -> list[KeywordPage]:
        """Return best-first BM25 matches for any literal query word.

        Titles have weight 2, bodies weight 1. Excerpts are plain body text,
        approximately 32 tokens, without inserted HTML. Ties use page_id.
        """
        if isinstance(top_k, bool) or not isinstance(top_k, int):
            raise TypeError("top_k must be an integer")
        if not 0 <= top_k <= 1000:
            raise ValueError("top_k must be between 0 and 1000")
        expression = keyword_expression(query)
        if not expression or top_k == 0:
            return []
        rows = self._connection.execute("""
            SELECT p.page_id, p.url, p.title,
                   snippet(pages_fts, 1, '', '', ' ... ', 32) AS excerpt,
                   bm25(pages_fts, 2.0, 1.0) AS cost
            FROM pages_fts JOIN pages AS p ON p.id = pages_fts.rowid
            WHERE pages_fts MATCH ?
            ORDER BY cost ASC, p.page_id ASC LIMIT ?
        """, (expression, top_k)).fetchall()
        # SQLite's BM25 cost has the reverse sign of a higher-is-better score.
        return [KeywordPage(row["page_id"], row["url"], row["title"],
                            row["excerpt"], -row["cost"]) for row in rows]

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> "PageStore":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

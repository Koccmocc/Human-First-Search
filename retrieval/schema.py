"""Storage schema and atomic upgrades; corpus schema remains version 1."""

import sqlite3


_APPLICATION_ID = 0x48465352  # HFSR
_VERSION = 3
_CREATE_PAGES = """
    CREATE TABLE pages (
        id INTEGER PRIMARY KEY,
        page_id TEXT UNIQUE NOT NULL,
        url TEXT NOT NULL,
        title TEXT NOT NULL,
        text TEXT NOT NULL,
        text_hash TEXT NOT NULL,
        metadata_json TEXT NOT NULL
    )
"""


def initialize_schema(connection: sqlite3.Connection) -> None:
    """Called inside the store's write transaction; never commit independently."""
    application_id = connection.execute("PRAGMA application_id").fetchone()[0]
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if application_id == _APPLICATION_ID and version == _VERSION:
        return
    if application_id == _APPLICATION_ID and version == 2:
        _add_semantic_tables(connection)
        connection.execute(f"PRAGMA user_version = {_VERSION}")
        return
    if application_id == _APPLICATION_ID and version == 1:
        # An explicit INTEGER PRIMARY KEY keeps FTS row IDs stable across VACUUM.
        connection.execute("ALTER TABLE pages RENAME TO pages_v1")
        connection.execute(_CREATE_PAGES)
        connection.execute("""
            INSERT INTO pages (page_id, url, title, text, text_hash, metadata_json)
            SELECT page_id, url, title, text, text_hash, metadata_json FROM pages_v1
        """)
        connection.execute("DROP TABLE pages_v1")
    else:
        objects = connection.execute(
            "SELECT name FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'"
        ).fetchall()
        if application_id != 0 or version != 0 or objects:
            raise ValueError("Unrelated database or unsupported retrieval schema version")
        connection.execute(_CREATE_PAGES)
        connection.execute(f"PRAGMA application_id = {_APPLICATION_ID}")

    # External content avoids keeping another copy of every title/body in FTS.
    connection.execute("""
        CREATE VIRTUAL TABLE pages_fts USING fts5(
            title, text, content='pages', content_rowid='id',
            tokenize='unicode61 remove_diacritics 2'
        )
    """)
    connection.execute("""
        CREATE TRIGGER pages_fts_insert AFTER INSERT ON pages BEGIN
            INSERT INTO pages_fts(rowid, title, text) VALUES (new.id, new.title, new.text);
        END
    """)
    connection.execute("""
        CREATE TRIGGER pages_fts_delete AFTER DELETE ON pages BEGIN
            INSERT INTO pages_fts(pages_fts, rowid, title, text)
            VALUES ('delete', old.id, old.title, old.text);
        END
    """)
    connection.execute("""
        CREATE TRIGGER pages_fts_update AFTER UPDATE OF title, text ON pages
        WHEN old.title IS NOT new.title OR old.text IS NOT new.text BEGIN
            INSERT INTO pages_fts(pages_fts, rowid, title, text)
            VALUES ('delete', old.id, old.title, old.text);
            INSERT INTO pages_fts(rowid, title, text) VALUES (new.id, new.title, new.text);
        END
    """)
    # Triggers cover future writes; existing v1 pages also need backfilling.
    connection.execute("INSERT INTO pages_fts(pages_fts) VALUES ('rebuild')")
    _add_semantic_tables(connection)
    connection.execute(f"PRAGMA user_version = {_VERSION}")


def _add_semantic_tables(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE embedding_profiles (
            fingerprint TEXT PRIMARY KEY NOT NULL,
            dimension INTEGER NOT NULL CHECK(dimension > 0),
            profile_json TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE semantic_pages (
            page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
            fingerprint TEXT NOT NULL REFERENCES embedding_profiles(fingerprint),
            text_hash TEXT NOT NULL,
            PRIMARY KEY (page_id, fingerprint)
        )
    """)
    connection.execute("""
        CREATE TABLE semantic_chunks (
            page_id INTEGER NOT NULL,
            fingerprint TEXT NOT NULL,
            chunk_index INTEGER NOT NULL CHECK(chunk_index >= 0),
            start_char INTEGER NOT NULL CHECK(start_char >= 0),
            end_char INTEGER NOT NULL CHECK(end_char > start_char),
            token_count INTEGER NOT NULL CHECK(token_count > 0),
            vector BLOB NOT NULL,
            PRIMARY KEY (page_id, fingerprint, chunk_index),
            FOREIGN KEY (page_id, fingerprint)
                REFERENCES semantic_pages(page_id, fingerprint) ON DELETE CASCADE
        )
    """)
    connection.execute("CREATE INDEX semantic_chunks_profile ON semantic_chunks(fingerprint)")
    connection.execute("""
        CREATE TRIGGER semantic_body_changed AFTER UPDATE OF text, text_hash ON pages
        WHEN old.text IS NOT new.text OR old.text_hash IS NOT new.text_hash BEGIN
            DELETE FROM semantic_pages WHERE page_id = old.id;
        END
    """)

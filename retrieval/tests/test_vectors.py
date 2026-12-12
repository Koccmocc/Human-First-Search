"""Storage/lifecycle tests use explicit unit vectors, not synthetic semantic claims."""

from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import struct
import tempfile
import unittest

from retrieval import PageStore, TextChunk
from test_store import make_page


PROFILE = {"artifacts": {"dimension": 2, "max_tokens": 512},
           "normalization": "L2", "model": "unit-geometry-v1"}


def whole(record):
    text = record["text"]
    return [TextChunk(0, 0, len(text), text, 2)]


def strip_to_v2(path):
    """The known v2 layout is unchanged pages/FTS, without these semantic additions."""
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DROP TRIGGER semantic_body_changed")
        connection.execute("DROP TABLE semantic_chunks")
        connection.execute("DROP TABLE semantic_pages")
        connection.execute("DROP TABLE embedding_profiles")
        connection.execute("PRAGMA user_version = 2")


class VectorStoreTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "pages.sqlite3"

    def test_roundtrip_uses_portable_float32_and_preserves_page(self):
        record = make_page()
        with PageStore(self.path) as store:
            fingerprint = store.upsert_indexed(record, PROFILE, whole(record), [[0.6, 0.8]])
        with PageStore(self.path) as store:
            self.assertEqual(store.get(record["page_id"]), record)
            self.assertEqual(store.embedding_count(record["page_id"], fingerprint), 1)
        with closing(sqlite3.connect(self.path)) as connection:
            packed = connection.execute("SELECT vector FROM semantic_chunks").fetchone()[0]
            self.assertEqual(packed, struct.pack("<2f", 0.6, 0.8))

    def test_replacement_drops_old_chunks_and_profiles_are_separate(self):
        record = make_page(text="abcd")
        chunks = [TextChunk(0, 0, 2, "ab", 2), TextChunk(1, 2, 4, "cd", 2)]
        other_profile = {**PROFILE, "model": "unit-geometry-v2"}
        with PageStore(self.path) as store:
            first = store.upsert_indexed(record, PROFILE, chunks, [[1, 0], [0, 1]])
            second = store.save_embeddings(record["page_id"], record["text_hash"],
                                           other_profile, whole(record), [[0, 1]])
            store.save_embeddings(record["page_id"], record["text_hash"], PROFILE, whole(record), [[1, 0]])
            self.assertNotEqual(first, second)
            self.assertEqual(store.embedding_count(record["page_id"], first), 1)
            self.assertEqual(store.embedding_count(record["page_id"], second), 1)

    def test_metadata_update_reuses_vectors_body_update_invalidates_all_profiles(self):
        record = make_page(text="oldbody")
        with PageStore(self.path) as store:
            first = store.upsert_indexed(record, PROFILE, whole(record), [[1, 0]])
            second = store.save_embeddings(record["page_id"], record["text_hash"],
                                           {**PROFILE, "model": "other"}, whole(record), [[0, 1]])
            store.upsert({**record, "title": "newtitle", "fetched_at": "2026-12-12T10:00:00Z"})
            self.assertEqual(store.embedding_count(record["page_id"], first), 1)
            self.assertEqual(store.search_keyword("newtitle")[0].page_id, record["page_id"])
            store.upsert(make_page(text="newbody"))
            self.assertIsNone(store.embedding_count(record["page_id"], first))
            self.assertIsNone(store.embedding_count(record["page_id"], second))
            self.assertEqual(store.search_keyword("oldbody"), [])

    def test_delete_cascades_and_empty_completion_differs_from_unindexed(self):
        record = make_page()
        with PageStore(self.path) as store:
            fingerprint = store.upsert_indexed(record, PROFILE, [], [])
            self.assertEqual(store.embedding_count(record["page_id"], fingerprint), 0)
            self.assertIsNone(store.embedding_count(record["page_id"], "unknown"))
            store.save_embeddings(record["page_id"], record["text_hash"], PROFILE, whole(record), [[1, 0]])
            store.delete(record["page_id"])
            self.assertIsNone(store.embedding_count(record["page_id"], fingerprint))
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM semantic_chunks").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT count(*) FROM semantic_pages").fetchone()[0], 0)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_bad_vectors_do_not_replace_existing_page_or_embeddings(self):
        original = make_page(text="oldbody")
        updated = make_page(text="newbody")
        with PageStore(self.path) as store:
            fingerprint = store.upsert_indexed(original, PROFILE, whole(original), [[1, 0]])
            for vector in ([1], [float("nan"), 0], [float("inf"), 0], [0, 0],
                           [2, 0], [True, 0], ["1", 0], [1e100, 0]):
                with self.subTest(vector=vector), self.assertRaises((ValueError, TypeError)):
                    store.upsert_indexed(updated, PROFILE, whole(updated), [vector])
                self.assertEqual(store.get(original["page_id"]), original)
                self.assertEqual(store.embedding_count(original["page_id"], fingerprint), 1)

    def test_bad_chunk_spans_counts_and_vector_counts_are_rejected(self):
        record = make_page(text="abcd")
        chunk = whole(record)[0]
        bad_chunks = [[replace(chunk, text="wrong")], [replace(chunk, start_char=1)],
                      [replace(chunk, end_char=3, text="abc")], [replace(chunk, index=2)],
                      [replace(chunk, token_count=513)], [replace(chunk, index=True)]]
        with PageStore(self.path) as store:
            for chunks in bad_chunks:
                with self.subTest(chunks=chunks), self.assertRaises((ValueError, TypeError)):
                    store.upsert_indexed(record, PROFILE, chunks, [[1, 0]])
                self.assertEqual(store.count(), 0)
            for vectors in ([], [[1, 0], [0, 1]]):
                with self.assertRaises(ValueError):
                    store.upsert_indexed(record, PROFILE, whole(record), vectors)

    def test_sql_failure_rolls_back_page_fts_and_all_vectors(self):
        original = make_page(text="oldbody")
        updated = make_page(text="newbody")
        with PageStore(self.path) as store:
            fingerprint = store.upsert_indexed(original, PROFILE, whole(original), [[1, 0]])
            with closing(sqlite3.connect(self.path)) as connection, connection:
                connection.execute("""
                    CREATE TRIGGER reject_vectors BEFORE INSERT ON semantic_chunks
                    BEGIN SELECT RAISE(ABORT, 'simulated vector failure'); END
                """)
            with self.assertRaises(sqlite3.IntegrityError):
                store.upsert_indexed(updated, PROFILE, whole(updated), [[0, 1]])
            self.assertEqual(store.get(original["page_id"]), original)
            self.assertEqual(store.embedding_count(original["page_id"], fingerprint), 1)
            self.assertEqual(store.search_keyword("newbody"), [])
            self.assertEqual(len(store.search_keyword("oldbody")), 1)

    def test_backfill_rejects_missing_stale_and_concurrently_changed_sources(self):
        original = make_page(text="oldbody")
        updated = make_page(text="newbody")
        with PageStore(self.path) as store:
            with self.assertRaises(KeyError):
                store.save_embeddings(original["page_id"], original["text_hash"], PROFILE, [], [])
            store.upsert(original)
            with self.assertRaises(ValueError):
                store.save_embeddings(original["page_id"], "wrong hash", PROFILE, whole(original), [[1, 0]])

            def source_changed():
                with PageStore(self.path) as other:
                    other.upsert(updated)
                yield [1, 0]

            with self.assertRaisesRegex(ValueError, "changed"):
                store.save_embeddings(original["page_id"], original["text_hash"],
                                      PROFILE, whole(original), source_changed())
            self.assertEqual(store.get(original["page_id"]), updated)

    def test_v2_upgrade_preserves_pages_and_keyword_index(self):
        record = make_page(text="legacy searchable")
        with PageStore(self.path) as store:
            store.upsert(record)
        strip_to_v2(self.path)
        with PageStore(self.path) as store:
            self.assertEqual(store.get(record["page_id"]), record)
            self.assertEqual(store.search_keyword("legacy")[0].page_id, record["page_id"])
            fingerprint = store.save_embeddings(record["page_id"], record["text_hash"],
                                                PROFILE, whole(record), [[1, 0]])
            self.assertEqual(store.embedding_count(record["page_id"], fingerprint), 1)

    def test_failed_upgrade_leaves_original_database_intact(self):
        with PageStore(self.path) as store:
            store.upsert(make_page())
        strip_to_v2(self.path)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TABLE semantic_chunks (conflict TEXT)")
        before = self.path.read_bytes()
        with self.assertRaises(sqlite3.OperationalError):
            PageStore(self.path)
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

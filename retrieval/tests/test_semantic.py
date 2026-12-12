"""Exact geometric ranking and snapshot consistency, without embedding a model."""

from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from retrieval import PageStore, TextChunk
from test_store import make_page
from test_vectors import PROFILE, whole


class SemanticSearchTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "pages.sqlite3"

    def test_exact_cosine_max_chunk_aggregation_and_provenance(self):
        first = make_page(text="abcd")
        second = make_page(url="https://example.com/b", text="other")
        negative = make_page(url="https://example.com/c", text="negative")
        chunks = [TextChunk(0, 0, 2, "ab", 2), TextChunk(1, 2, 4, "cd", 2)]
        with PageStore(self.path) as store:
            fingerprint = store.upsert_indexed(first, PROFILE, chunks, [[1, 0], [0, 1]])
            store.upsert_indexed(second, PROFILE, whole(second), [[0.6, 0.8]])
            store.upsert_indexed(negative, PROFILE, whole(negative), [[0, -1]])
        with PageStore(self.path) as store:
            hits = store.search_semantic([0, 1], fingerprint)
            self.assertEqual([hit.page_id for hit in hits],
                             [first["page_id"], second["page_id"], negative["page_id"]])
            self.assertEqual([hit.score for hit in hits][::2], [1, -1])
            self.assertAlmostEqual(hits[1].score, 0.8, places=6)
            self.assertEqual((hits[0].chunk_index, hits[0].start_char, hits[0].end_char), (1, 2, 4))
            self.assertEqual(hits[0].excerpt, "cd")
            self.assertEqual(hits[0].url, first["url"])
            self.assertEqual(len(store.search_semantic([0, 1], fingerprint, top_k=2)), 2)

    def test_ties_use_page_id_then_earliest_chunk_and_never_pad(self):
        first = make_page(text="abcd")
        second = make_page(url="https://example.com/b", text="abcd")
        chunks = [TextChunk(0, 0, 2, "ab", 2), TextChunk(1, 2, 4, "cd", 2)]
        with PageStore(self.path) as store:
            fingerprint = store.upsert_indexed(second, PROFILE, chunks, [[1, 0], [1, 0]])
            store.upsert_indexed(first, PROFILE, chunks, [[1, 0], [1, 0]])
            hits = store.search_semantic([1, 0], fingerprint, top_k=100)
            self.assertEqual([hit.page_id for hit in hits], sorted([first["page_id"], second["page_id"]]))
            self.assertTrue(all(hit.chunk_index == 0 for hit in hits))
            self.assertEqual(store.search_semantic([1, 0], fingerprint, top_k=0), [])

    def test_unknown_profile_dimensions_and_invalid_vectors_are_rejected(self):
        record = make_page()
        with PageStore(self.path) as store:
            fingerprint = store.upsert_indexed(record, PROFILE, whole(record), [[1, 0]])
            with self.assertRaisesRegex(ValueError, "Unknown"):
                store.search_semantic([1, 0], "unknown")
            for query in ([1], [float("nan"), 0], [0, 0], [2, 0]):
                with self.subTest(query=query), self.assertRaises(ValueError):
                    store.search_semantic(query, fingerprint)
            for limit in (True, 1.5, -1, 1001):
                with self.subTest(limit=limit), self.assertRaises((ValueError, TypeError)):
                    store.search_semantic([1, 0], fingerprint, top_k=limit)

    def test_profile_isolation_and_body_update_delete_remove_results(self):
        record = make_page()
        with PageStore(self.path) as store:
            first = store.upsert_indexed(record, PROFILE, whole(record), [[1, 0]])
            other = store.save_embeddings(record["page_id"], record["text_hash"],
                                          {**PROFILE, "model": "other"}, whole(record), [[0, 1]])
            self.assertEqual(store.search_semantic([1, 0], first)[0].score, 1)
            self.assertEqual(store.search_semantic([1, 0], other)[0].score, 0)
            store.upsert({**record, "title": "updated"})
            self.assertEqual(store.search_semantic([1, 0], first)[0].title, "updated")
            store.upsert(make_page(text="changed body"))
            self.assertEqual(store.search_semantic([1, 0], first), [])
            store.upsert_indexed(record, PROFILE, whole(record), [[1, 0]])
            store.delete(record["page_id"])
            self.assertEqual(store.search_semantic([1, 0], first), [])

    def test_read_snapshot_survives_another_connection_updating_the_page(self):
        record = make_page(text="original")
        with PageStore(self.path) as store:
            fingerprint = store.upsert_indexed(record, PROFILE, whole(record), [[1, 0]])
        # WAL allows a writer to commit while the reader retains its old snapshot.
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("PRAGMA journal_mode = WAL")

        def query_during_update():
            with PageStore(self.path) as writer:
                writer.upsert(make_page(text="changed"))
            yield 1
            yield 0

        with PageStore(self.path) as store:
            hits = store.search_semantic(query_during_update(), fingerprint)
            self.assertEqual(hits[0].excerpt, "original")
            self.assertEqual(store.search_semantic([1, 0], fingerprint), [])

    def test_excerpt_is_plain_and_bounded(self):
        record = make_page(text="x" * 500)
        with PageStore(self.path) as store:
            fingerprint = store.upsert_indexed(record, PROFILE, whole(record), [[1, 0]])
            hit = store.search_semantic([1, 0], fingerprint)[0]
            self.assertEqual(hit.excerpt, "x" * 400 + " ... ")
            self.assertEqual(hit.end_char, 500)


if __name__ == "__main__":
    unittest.main()

"""Explicit real-model tests; require a prepared local model and semantic venv."""

import os
import hashlib
from pathlib import Path
import tempfile
import unittest

import numpy as np

from retrieval import E5Encoder, PageStore, download_e5


class E5EncoderIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = Path(os.environ["HFS_E5_MODEL_DIR"])
        cls.encoder = E5Encoder(cls.directory)

    def test_actual_vectors_are_float32_finite_and_normalized(self):
        vectors = self.encoder.encode_passages(["A database stores information.", "A distant star."],
                                               batch_size=2)
        query = self.encoder.encode_query("How is data stored?")
        self.assertEqual(vectors.shape, (2, 384))
        self.assertEqual(query.shape, (384,))
        self.assertEqual(vectors.dtype, np.dtype("float32"))
        self.assertTrue(np.isfinite(vectors).all())
        np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)
        np.testing.assert_allclose(np.linalg.norm(query), 1, atol=1e-5)
        self.assertEqual(self.encoder.encode_passages([]).shape, (0, 384))

    def test_small_semantic_contrast_ranks_the_database_passage_first(self):
        vectors = self.encoder.encode_passages([
            "A rollback reverses uncommitted database modifications.",
            "A telescope observes distant galaxies.",
            "Bread dough rises because yeast produces gas.",
        ])
        query = self.encoder.encode_query("How can I undo changes in a transaction?")
        self.assertEqual(int(np.argmax(vectors @ query)), 0)

    def test_query_and_passage_prefixes_produce_different_vectors(self):
        text = "A transaction changes data."
        query = self.encoder.encode_query(text)
        passage = self.encoder.encode_passages([text])[0]
        self.assertFalse(np.allclose(query, passage))

    def test_oversized_inputs_are_rejected_and_split_passages_fit(self):
        text = "transaction " * 600
        with self.assertRaisesRegex(ValueError, "512"):
            self.encoder.encode_query(text)
        with self.assertRaisesRegex(ValueError, "512"):
            self.encoder.encode_passages([text])
        chunks = self.encoder.split(text + "한국어 번역")
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(chunk.token_count <= 512 for chunk in chunks))
        self.assertEqual(self.encoder.encode_passages([c.text for c in chunks]).shape,
                         (len(chunks), 384))

    def test_invalid_inputs_and_batch_size(self):
        for value in ("", " \n", None):
            with self.subTest(value=value), self.assertRaises((ValueError, TypeError)):
                self.encoder.encode_query(value)
        with self.assertRaises(TypeError):
            self.encoder.encode_passages("bare string")
        for batch_size in (True, 1.5, 0):
            with self.subTest(batch_size=batch_size), self.assertRaises((TypeError, ValueError)):
                self.encoder.encode_passages(["passage"], batch_size=batch_size)

    def test_profile_is_detached_and_chunking_changes_fingerprint(self):
        profile = self.encoder.profile
        profile["overlap_tokens"] = -1
        self.assertEqual(self.encoder.profile["overlap_tokens"], 64)
        other = E5Encoder(self.directory, overlap_tokens=32)
        self.assertNotEqual(other.fingerprint, self.encoder.fingerprint)
        np.testing.assert_allclose(other.encode_query("query"),
                                   self.encoder.encode_query("query"), atol=1e-5)

    def test_prepared_model_is_reused_with_network_disabled(self):
        self.assertEqual(download_e5(self.directory), self.directory)

    def test_real_embeddings_survive_restart_and_follow_page_lifecycle(self):
        text = "A rollback reverses uncommitted database modifications."
        url = "https://example.com/transaction"
        record = {"schema_version": 1, "url": url, "title": "Transactions", "text": text,
                  "page_id": "sha256:" + hashlib.sha256(url.encode()).hexdigest(),
                  "text_hash": "sha256:" + hashlib.sha256(text.encode()).hexdigest()}
        chunks = self.encoder.split(text)
        vectors = self.encoder.encode_passages([chunk.text for chunk in chunks])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pages.sqlite3"
            with PageStore(path) as store:
                fingerprint = store.upsert_indexed(record, self.encoder.profile, chunks, vectors)
                self.assertEqual(fingerprint, self.encoder.fingerprint)
            with PageStore(path) as store:
                self.assertEqual(store.embedding_count(record["page_id"], fingerprint), len(chunks))
                store.upsert({**record, "title": "New title"})
                self.assertEqual(store.embedding_count(record["page_id"], fingerprint), len(chunks))
                changed = "A commit makes transaction updates durable."
                store.upsert({**record, "text": changed,
                              "text_hash": "sha256:" + hashlib.sha256(changed.encode()).hexdigest()})
                self.assertIsNone(store.embedding_count(record["page_id"], fingerprint))
                store.upsert_indexed(record, self.encoder.profile, chunks, vectors)
                store.delete(record["page_id"])
                self.assertIsNone(store.embedding_count(record["page_id"], fingerprint))

    def test_persisted_semantic_search_ranks_real_passages_after_reopen(self):
        bodies = ["A rollback reverses uncommitted database modifications.",
                  "A telescope observes distant galaxies.",
                  "Bread dough rises because yeast produces gas."]
        vectors = self.encoder.encode_passages(bodies)
        records = []
        for i, body in enumerate(bodies):
            url = f"https://example.com/doc/{i}"
            records.append({"schema_version": 1, "url": url, "title": f"Document {i}",
                            "text": body, "page_id": "sha256:" + hashlib.sha256(url.encode()).hexdigest(),
                            "text_hash": "sha256:" + hashlib.sha256(body.encode()).hexdigest()})
        query = self.encoder.encode_query("How can I undo changes in a transaction?")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pages.sqlite3"
            with PageStore(path) as store:
                for record, vector in zip(records, vectors):
                    store.upsert_indexed(record, self.encoder.profile,
                                         self.encoder.split(record["text"]), [vector])
            with PageStore(path) as store:
                hits = store.search_semantic(query, self.encoder.fingerprint, top_k=2)
                self.assertEqual(len(hits), 2)
                self.assertEqual(hits[0].page_id, records[0]["page_id"])
                self.assertIn("rollback", hits[0].excerpt)
                store.delete(records[0]["page_id"])
                self.assertNotIn(records[0]["page_id"], [hit.page_id for hit in
                                 store.search_semantic(query, self.encoder.fingerprint)])


if __name__ == "__main__":
    unittest.main()

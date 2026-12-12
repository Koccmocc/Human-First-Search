"""Exercise persisted state and failures using fresh temporary databases."""

from copy import deepcopy
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest

from retrieval import PageStore


def make_page(url="https://example.com/a", text="A useful page. Привіт!", **metadata):
    return {
        "schema_version": 1,
        "page_id": "sha256:" + hashlib.sha256(url.encode("utf-8")).hexdigest(),
        "url": url,
        "title": "Example",
        "text": text,
        "text_hash": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "extractor_version": "semantic-text-v6",
        "language": "en",
        "language_percent": 95,
        "fetched_at": None,
        "requested_urls": [url],
        **metadata,
    }


class PageStoreTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "pages.sqlite3"

    def test_round_trip_after_close_and_reopen(self):
        page = make_page(title="", extra={"labels": ["c++", "українська"], "score": None})
        with PageStore(self.path) as store:
            self.assertEqual(store.count(), 0)
            store.upsert(page)
        with PageStore(self.path) as store:
            self.assertEqual(store.count(), 1)
            self.assertEqual(store.get(page["page_id"]), page)

    def test_updates_replace_content_and_metadata_without_duplicate_rows(self):
        original = make_page(obsolete="remove me")
        updated = make_page(text="Changed exact body.\n", title="New title")
        with PageStore(self.path) as store:
            store.upsert(original)
            store.upsert(original)
            store.upsert(updated)
            self.assertEqual(store.count(), 1)
            self.assertEqual(store.get(original["page_id"]), updated)
            metadata_only = {**updated, "fetched_at": "2026-12-12T10:00:00Z"}
            store.upsert(metadata_only)
            self.assertEqual(store.get(original["page_id"]), metadata_only)

    def test_duplicate_text_on_different_urls_is_not_silently_discarded(self):
        first = make_page()
        second = make_page(url="https://example.com/b")
        with PageStore(self.path) as store:
            self.assertEqual(store.upsert_many([first, second]), 2)
            self.assertEqual(store.count(), 2)
            self.assertEqual(store.get(second["page_id"]), second)

    def test_batch_is_last_record_wins_and_preserves_unmentioned_pages(self):
        first = make_page()
        absent = make_page(url="https://example.com/unmentioned")
        updated = make_page(text="Updated")
        with PageStore(self.path) as store:
            store.upsert(absent)
            self.assertEqual(store.upsert_many(iter([first, updated])), 2)
            self.assertEqual(store.get(first["page_id"]), updated)
            self.assertEqual(store.get(absent["page_id"]), absent)
            self.assertEqual(store.upsert_many([]), 0)
            self.assertEqual(store.count(), 2)

    def test_validation_failure_rolls_back_both_replacements_and_new_rows(self):
        original = make_page()
        updated = make_page(text="New content")
        added = make_page(url="https://example.com/new")
        with PageStore(self.path) as store:
            store.upsert(original)
            with self.assertRaises(ValueError):
                store.upsert_many([updated, added, {**original, "text_hash": "bad"}])
            self.assertEqual(store.get(original["page_id"]), original)
            self.assertIsNone(store.get(added["page_id"]))
            # The failed transaction must not poison subsequent writes.
            store.upsert(updated)
        with PageStore(self.path) as store:
            self.assertEqual(store.get(original["page_id"]), updated)
            self.assertEqual(store.count(), 1)

    def test_generator_failure_rolls_back_batch(self):
        def broken_source():
            yield make_page()
            raise RuntimeError("Input read failed")

        with PageStore(self.path) as store:
            with self.assertRaisesRegex(RuntimeError, "Input read failed"):
                store.upsert_many(broken_source())
            self.assertEqual(store.count(), 0)

    def test_sql_failure_rolls_back_batch(self):
        first = make_page()
        rejected = make_page(url="https://example.com/b", title="reject")
        with PageStore(self.path) as store:
            with closing(sqlite3.connect(self.path)) as connection, connection:
                connection.execute("""
                    CREATE TRIGGER reject_test_page BEFORE INSERT ON pages
                    WHEN NEW.title = 'reject'
                    BEGIN SELECT RAISE(ABORT, 'simulated index failure'); END
                """)
            with self.assertRaises(sqlite3.IntegrityError):
                store.upsert_many([first, rejected])
            self.assertEqual(store.count(), 0)
            store.upsert(first)
            self.assertEqual(store.get(first["page_id"]), first)

    def test_delete_is_idempotent_and_persistent(self):
        page = make_page()
        survivor = make_page(url="https://example.com/b")
        with PageStore(self.path) as store:
            store.upsert_many([page, survivor])
            self.assertTrue(store.delete(page["page_id"]))
            self.assertFalse(store.delete(page["page_id"]))
        with PageStore(self.path) as store:
            self.assertIsNone(store.get(page["page_id"]))
            self.assertEqual(store.get(survivor["page_id"]), survivor)

    def test_returned_metadata_is_detached_and_input_is_not_modified(self):
        page = make_page(extra={"labels": ["original"]})
        before = deepcopy(page)
        with PageStore(self.path) as store:
            store.upsert(page)
            result = store.get(page["page_id"])
            result["extra"]["labels"].append("local change")
            self.assertEqual(store.get(page["page_id"]), before)
            self.assertEqual(page, before)

    def test_invalid_records_leave_the_store_unchanged(self):
        original = make_page()
        invalid_changes = [
            {"schema_version": True}, {"schema_version": 2}, {"schema_version": 1.0},
            {"url": None}, {"title": 7}, {"text": " "}, {"text": "changed"},
            {"page_id": original["page_id"].upper()}, {"text_hash": None},
            {"extra": float("nan")}, {"extra": object()},
            {"title": "\ud800"}, {"extra": "\ud800"},
        ]
        with PageStore(self.path) as store:
            store.upsert(original)
            for changes in invalid_changes:
                with self.subTest(changes=changes), self.assertRaises((ValueError, TypeError)):
                    store.upsert({**original, **changes})
                self.assertEqual(store.get(original["page_id"]), original)
            for value in (None, [], "page", {}):
                with self.subTest(value=value), self.assertRaises((TypeError, ValueError)):
                    store.upsert(value)

    def test_sql_metacharacters_are_stored_as_values(self):
        page = make_page(text="Robert'); DROP TABLE pages;--", title="quote ' and \";")
        with PageStore(self.path) as store:
            store.upsert(page)
            self.assertEqual(store.get(page["page_id"]), page)
            self.assertIsNone(store.get("' OR 1=1 --"))
            self.assertFalse(store.delete("' OR 1=1 --"))
            self.assertEqual(store.count(), 1)

    def test_unrelated_or_future_database_is_rejected_without_rewriting_it(self):
        for kind in ("unrelated", "future"):
            path = self.path.with_name(kind + ".sqlite3")
            with self.subTest(kind=kind):
                if kind == "future":
                    with PageStore(path) as store:
                        store.upsert(make_page())
                    with closing(sqlite3.connect(path)) as connection, connection:
                        connection.execute("PRAGMA user_version = 999")
                else:
                    with closing(sqlite3.connect(path)) as connection, connection:
                        connection.execute("CREATE TABLE private_data (value TEXT)")
                        connection.execute("INSERT INTO private_data VALUES ('keep')")
                before = path.read_bytes()
                with self.assertRaises(ValueError):
                    PageStore(path)
                self.assertEqual(path.read_bytes(), before)

    def test_context_closes_connection_even_on_error_and_close_is_idempotent(self):
        page = make_page()
        with self.assertRaisesRegex(RuntimeError, "caller error"):
            with PageStore(self.path) as store:
                store.upsert(page)
                raise RuntimeError("caller error")
        store.close()
        with self.assertRaises(sqlite3.ProgrammingError):
            store.count()
        # The context manages connection lifetime, not a transaction around callers.
        with PageStore(self.path) as reopened:
            self.assertEqual(reopened.get(page["page_id"]), page)


if __name__ == "__main__":
    unittest.main()

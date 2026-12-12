"""Check real BM25 ordering, index consistency, upgrades and CLI behavior."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from retrieval import CorpusImportError, PageStore, import_jsonl
from test_store import make_page


ROOT = Path(__file__).resolve().parents[2]


def create_v1(path, record):
    """Frozen layout from the previous release, without any FTS index."""
    fields = ("page_id", "url", "title", "text", "text_hash")
    metadata = {key: value for key, value in record.items() if key not in fields}
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("PRAGMA application_id = 0x48465352")
        connection.execute("PRAGMA user_version = 1")
        connection.execute("""
            CREATE TABLE pages (
                page_id TEXT PRIMARY KEY NOT NULL, url TEXT NOT NULL,
                title TEXT NOT NULL, text TEXT NOT NULL, text_hash TEXT NOT NULL,
                metadata_json TEXT NOT NULL
            )
        """)
        connection.execute("INSERT INTO pages VALUES (?, ?, ?, ?, ?, ?)",
                           tuple(record[key] for key in fields) + (json.dumps(metadata),))


class KeywordSearchTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.database = self.directory / "pages.sqlite3"

    def cli(self, query, *extra):
        return subprocess.run(
            [sys.executable, "-B", "-m", "retrieval", "search-keyword", query,
             "--database", str(self.database), *extra], cwd=ROOT, capture_output=True,
            encoding="utf-8", errors="replace", timeout=10,
        )

    def test_bm25_prefers_both_query_terms_and_omits_nonmatches(self):
        both = make_page(text="galaxy telescope observatory")
        one = make_page(url="https://example.com/b", text="galaxy distant observatory")
        noise = [make_page(url=f"https://example.com/{i}", text="ordinary unrelated content")
                 for i in range(3)]
        with PageStore(self.database) as store:
            store.upsert_many([both, one, *noise])
            results = store.search_keyword("galaxy telescope")
            self.assertEqual([hit.page_id for hit in results], [both["page_id"], one["page_id"]])
            self.assertGreater(results[0].score, results[1].score)
            self.assertGreater(results[1].score, 0)
            self.assertEqual(results[0].url, both["url"])
            self.assertEqual(results[0].title, both["title"])

    def test_title_match_has_more_weight_than_an_equivalent_body_match(self):
        title = make_page(title="galaxy", text="neutral text")
        body = make_page(url="https://example.com/b", title="neutral", text="galaxy text")
        with PageStore(self.database) as store:
            store.upsert_many([body, title])
            self.assertEqual(store.search_keyword("galaxy")[0].page_id, title["page_id"])

    def test_ties_use_page_id_and_top_k_never_pads(self):
        pages = [make_page(url=f"https://example.com/{i}", text="identical content")
                 for i in range(4)]
        expected = sorted(record["page_id"] for record in pages)
        with PageStore(self.database) as store:
            store.upsert_many(reversed(pages))
            self.assertEqual([hit.page_id for hit in store.search_keyword("content", top_k=2)],
                             expected[:2])
            self.assertEqual(len(store.search_keyword("content", top_k=100)), 4)
            self.assertEqual(store.search_keyword("content", top_k=0), [])
        with PageStore(self.database) as store:
            self.assertEqual([hit.page_id for hit in store.search_keyword("content")], expected)

    def test_update_delete_and_reopen_remove_stale_matches(self):
        original = make_page(title="oldtitle", text="oldbody")
        updated = make_page(title="newtitle", text="newbody")
        with PageStore(self.database) as store:
            store.upsert(original)
            self.assertEqual(len(store.search_keyword("oldtitle oldbody")), 1)
            store.upsert(updated)
            self.assertEqual(store.search_keyword("oldtitle oldbody"), [])
            self.assertEqual(len(store.search_keyword("newtitle newbody")), 1)
            store.upsert({**updated, "fetched_at": "2026-12-12T10:00:00Z"})
        with PageStore(self.database) as store:
            self.assertEqual(len(store.search_keyword("newbody")), 1)
            self.assertTrue(store.delete(original["page_id"]))
            self.assertFalse(store.delete(original["page_id"]))
            self.assertEqual(store.search_keyword("newtitle newbody"), [])
            # Reinsert after deletion must not leave duplicate postings.
            store.upsert(original)
            self.assertEqual(len(store.search_keyword("oldbody")), 1)

    def test_failed_import_rolls_back_page_data_and_fts_postings(self):
        original = make_page(text="oldbody")
        source = self.directory / "broken.jsonl"
        records = [make_page(text="newbody"), make_page(url="https://example.com/b", text="added")]
        source.write_text("".join(json.dumps(record) + "\n" for record in records) + "invalid\n",
                          encoding="utf-8")
        with PageStore(self.database) as store:
            store.upsert(original)
            with self.assertRaises(CorpusImportError):
                import_jsonl(store, source)
            self.assertEqual(store.get(original["page_id"]), original)
            self.assertEqual(store.search_keyword("newbody added"), [])
            self.assertEqual(len(store.search_keyword("oldbody")), 1)

    def test_unicode_case_accents_and_decomposed_input(self):
        record = make_page(title="Café", text="Привіт universe")
        with PageStore(self.database) as store:
            store.upsert(record)
            for query in ("CAFÉ", "cafe", "cafe\u0301", "ПРИВІТ"):
                with self.subTest(query=query):
                    self.assertEqual(store.search_keyword(query)[0].page_id, record["page_id"])

    def test_fts_operators_quotes_and_sql_are_literal_input(self):
        record = make_page(text="alpha")
        with PageStore(self.database) as store:
            store.upsert(record)
            for query in ('alpha" OR "notpresent', "title:alpha", "NEAR(alpha, 10)", "alpha*"):
                with self.subTest(query=query):
                    self.assertEqual(store.search_keyword(query)[0].page_id, record["page_id"])
            self.assertEqual(store.search_keyword("' OR 1=1; DROP TABLE pages;--"), [])
            self.assertEqual(store.count(), 1)

    def test_empty_punctuation_and_unmatched_queries_return_no_results(self):
        with PageStore(self.database) as store:
            self.assertEqual(store.search_keyword("anything"), [])
            store.upsert(make_page())
            for query in ("", " \t\n", '"*+_():', "nonexistentterm"):
                with self.subTest(query=query):
                    self.assertEqual(store.search_keyword(query), [])

    def test_invalid_queries_and_limits_are_rejected(self):
        with PageStore(self.database) as store:
            for query in (None, 42):
                with self.subTest(query=query), self.assertRaises(TypeError):
                    store.search_keyword(query)
            for query in ("x" * 4097, " ".join(f"word{i}" for i in range(65))):
                with self.assertRaises(ValueError):
                    store.search_keyword(query)
            for top_k in (True, 1.5, None):
                with self.subTest(top_k=top_k), self.assertRaises(TypeError):
                    store.search_keyword("word", top_k=top_k)
            for top_k in (-1, 1001):
                with self.subTest(top_k=top_k), self.assertRaises(ValueError):
                    store.search_keyword("word", top_k=top_k)

    def test_excerpt_contains_late_match_without_inserted_markup(self):
        record = make_page(text="introduction " * 100 + "quasar discovery " + "ending " * 100)
        with PageStore(self.database) as store:
            store.upsert(record)
            excerpt = store.search_keyword("quasar")[0].excerpt
            self.assertIn("quasar", excerpt)
            self.assertLess(len(excerpt), len(record["text"]))
            self.assertNotIn("<b>", excerpt)

    def test_v1_database_is_upgraded_and_existing_pages_are_searchable(self):
        record = make_page(text="legacy content", extra={"keep": [1, None]})
        create_v1(self.database, record)
        with PageStore(self.database) as store:
            self.assertEqual(store.get(record["page_id"]), record)
            self.assertEqual(store.search_keyword("legacy")[0].page_id, record["page_id"])
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 2)
        with PageStore(self.database) as store:
            self.assertEqual(len(store.search_keyword("legacy")), 1)
            store.upsert(make_page(text="replacement"))
            self.assertEqual(store.search_keyword("legacy"), [])
            self.assertEqual(len(store.search_keyword("replacement")), 1)

    def test_failed_migration_rolls_back_original_schema_and_data(self):
        record = make_page()
        create_v1(self.database, record)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("CREATE TABLE pages_fts (conflict TEXT)")
        before = self.database.read_bytes()
        with self.assertRaises(sqlite3.OperationalError):
            PageStore(self.database)
        self.assertEqual(self.database.read_bytes(), before)

    def test_vacuum_keeps_search_links_correct_after_deletion(self):
        records = [make_page(url=f"https://example.com/{word}", text=word)
                   for word in ("alpha", "beta", "gamma")]
        with PageStore(self.database) as store:
            store.upsert_many(records)
            store.delete(records[0]["page_id"])
        with closing(sqlite3.connect(self.database)) as connection:
            connection.execute("VACUUM")
        with PageStore(self.database) as store:
            for record in records[1:]:
                self.assertEqual(store.search_keyword(record["text"])[0].page_id, record["page_id"])

    def test_cli_returns_keyword_results_and_handles_bad_limits(self):
        record = make_page(text="searchable")
        with PageStore(self.database) as store:
            store.upsert(record)
        result = self.cli("searchable", "--top-k", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["mode"], "keyword")
        self.assertEqual(len(report["results"]), 1)
        self.assertEqual(report["results"][0]["page_id"], record["page_id"])
        bad = self.cli("searchable", "--top-k", "-1")
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(bad.stdout, "")
        self.assertNotIn("Traceback", bad.stderr)

    def test_cli_missing_database_does_not_create_one(self):
        result = self.cli("anything")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.database.exists())

    def test_unrelated_table_resembling_internal_prefix_is_not_adopted(self):
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("CREATE TABLE sqliteExtra (keep TEXT)")
        before = self.database.read_bytes()
        with self.assertRaises(ValueError):
            PageStore(self.database)
        self.assertEqual(self.database.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

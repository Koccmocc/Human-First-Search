"""Validate file boundaries and the real CLI against on-disk databases."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from retrieval import CorpusImportError, PageStore, import_jsonl


ROOT = Path(__file__).resolve().parents[2]


def page(url="https://example.com/a", text="Useful text. Привіт!\n", **metadata):
    return {
        "schema_version": 1,
        "page_id": "sha256:" + hashlib.sha256(url.encode("utf-8")).hexdigest(),
        "url": url, "title": "Example", "text": text,
        "text_hash": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
        **metadata,
    }


def line(record):
    return json.dumps(record, ensure_ascii=False).encode("utf-8") + b"\n"


class JsonlImportTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.source = self.directory / "corpus.jsonl"
        self.database = self.directory / "pages.sqlite3"

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m", "retrieval", *map(str, args)],
            cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace", timeout=10,
        )

    def test_roundtrip_unknown_metadata_and_repeat_import(self):
        records = [page(extra={"tags": ["c++", "привіт"], "value": None}),
                   page(url="https://example.com/b", text="Quotes: \"x\"; tabs:\tend")]
        raw = b"".join(map(line, records))
        self.source.write_bytes(raw)
        with PageStore(self.database) as store:
            self.assertEqual(import_jsonl(store, self.source), 2)
        with PageStore(self.database) as store:
            self.assertEqual(import_jsonl(store, self.source), 2)
            self.assertEqual(store.count(), 2)
            for record in records:
                self.assertEqual(store.get(record["page_id"]), record)
        self.assertEqual(self.source.read_bytes(), raw)

    def test_invalid_last_record_rolls_back_replacement_and_insert(self):
        original = page()
        updated = page(text="Updated")
        added = page(url="https://example.com/b")
        invalid = {**original, "text_hash": "bad"}
        self.source.write_bytes(b"".join(map(line, [updated, added, invalid])))
        with PageStore(self.database) as store:
            store.upsert(original)
            with self.assertRaises(CorpusImportError) as raised:
                import_jsonl(store, self.source)
            self.assertEqual(raised.exception.line_number, 3)
            self.assertEqual(raised.exception.source, self.source)
            self.assertIn("text_hash", str(raised.exception))
        with PageStore(self.database) as store:
            self.assertEqual(store.count(), 1)
            self.assertEqual(store.get(original["page_id"]), original)

    def test_malformed_record_types_and_json_roll_back_with_correct_line(self):
        malformed = [
            b"not json\n", b"\n", b"[]\n", b"null\n", b"7\n",
            b'{"schema_version":1,"schema_version":2}\n',
            b'{"extra":{"key":1,"key":2}}\n',
            b'{"extra":NaN}\n', b'{"extra":Infinity}\n',
            line({**page(), "schema_version": True}),
            line({**page(), "text": "changed"}),
            line({**page(), "extra": float("inf")}),
        ]
        with PageStore(self.database) as store:
            for bad in malformed:
                with self.subTest(bad=bad):
                    self.source.write_bytes(line(page()) + bad)
                    with self.assertRaises(CorpusImportError) as raised:
                        import_jsonl(store, self.source)
                    self.assertEqual(raised.exception.line_number, 2)
                    self.assertEqual(store.count(), 0)

    def test_bad_utf8_reports_physical_line_instead_of_decoder_read_ahead(self):
        self.source.write_bytes(line(page()) + line(page(text="Second")) + b"\xff\n")
        with PageStore(self.database) as store:
            with self.assertRaises(CorpusImportError) as raised:
                import_jsonl(store, self.source)
            self.assertEqual(raised.exception.line_number, 3)
            self.assertEqual(store.count(), 0)

    def test_bom_is_rejected(self):
        self.source.write_bytes(b"\xef\xbb\xbf" + line(page()))
        with PageStore(self.database) as store:
            with self.assertRaises(CorpusImportError) as raised:
                import_jsonl(store, self.source)
            self.assertEqual(raised.exception.line_number, 1)
            self.assertEqual(store.count(), 0)

    def test_crlf_and_unterminated_final_line_are_accepted(self):
        first, second = page(), page(url="https://example.com/b")
        self.source.write_bytes(line(first).rstrip(b"\n") + b"\r\n" + line(second).rstrip(b"\n"))
        with PageStore(self.database) as store:
            self.assertEqual(import_jsonl(store, self.source), 2)
            self.assertEqual(store.get(second["page_id"]), second)

    def test_repeated_ids_replace_and_absence_never_deletes(self):
        first, updated = page(), page(text="Replacement")
        absent = page(url="https://example.com/absent")
        self.source.write_bytes(line(first) + line(updated))
        with PageStore(self.database) as store:
            store.upsert(absent)
            self.assertEqual(import_jsonl(store, self.source), 2)
            self.assertEqual(store.count(), 2)
            self.assertEqual(store.get(first["page_id"]), updated)
            self.assertEqual(store.get(absent["page_id"]), absent)

    def test_empty_file_is_a_no_op(self):
        original = page()
        self.source.write_bytes(b"")
        with PageStore(self.database) as store:
            store.upsert(original)
            self.assertEqual(import_jsonl(store, self.source), 0)
            self.assertEqual(store.get(original["page_id"]), original)

    def test_cli_success_report_matches_persisted_state(self):
        self.source.write_bytes(line(page()))
        for _ in range(2):
            result = self.cli("import-jsonl", self.source, "--database", self.database)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"records_imported": 1, "total_pages": 1})
            self.assertEqual(result.stderr, "")
        with PageStore(self.database) as store:
            self.assertEqual(store.get(page()["page_id"]), page())

    def test_cli_failure_has_line_number_no_success_report_and_no_partial_writes(self):
        original = page()
        with PageStore(self.database) as store:
            store.upsert(original)
        self.source.write_bytes(line(page(text="Updated")) + b"invalid\n")
        result = self.cli("import-jsonl", self.source, "--database", self.database)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn(f"{self.source}:2:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        with PageStore(self.database) as store:
            self.assertEqual(store.get(original["page_id"]), original)

    def test_cli_rejects_missing_input_without_creating_database(self):
        result = self.cli("import-jsonl", self.source, "--database", self.database)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.database.exists())

    def test_cli_rejects_source_as_database_without_modifying_even_empty_source(self):
        for raw in (b"", line(page())):
            with self.subTest(raw=raw):
                self.source.write_bytes(raw)
                result = self.cli("import-jsonl", self.source, "--database", self.source)
                self.assertEqual(result.returncode, 1)
                self.assertIn("different files", result.stderr)
                self.assertEqual(self.source.read_bytes(), raw)

    def test_cli_rejects_hard_link_to_source(self):
        raw = line(page())
        self.source.write_bytes(raw)
        self.database.hardlink_to(self.source)
        result = self.cli("import-jsonl", self.source, "--database", self.database)
        self.assertEqual(result.returncode, 1)
        self.assertIn("different files", result.stderr)
        self.assertEqual(self.source.read_bytes(), raw)

    def test_cli_rejects_ephemeral_database(self):
        self.source.write_bytes(line(page()))
        result = self.cli("import-jsonl", self.source, "--database", ":memory:")
        self.assertEqual(result.returncode, 1)
        self.assertIn("on-disk", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_cli_help_and_missing_arguments(self):
        help_result = self.cli("--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("import-jsonl", help_result.stdout)
        self.assertEqual(self.cli("import-jsonl", self.source).returncode, 2)


if __name__ == "__main__":
    unittest.main()

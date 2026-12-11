"""Check benchmark accounting and failures, without timing-based pass thresholds."""

import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BENCHMARK = sys.argv.pop(1)
TEXT = (
    "The public library welcomes readers of all ages. Visitors borrow books and study local history. "
    "Staff members help students find reliable information and explain how to use the catalogue. "
    "The reading room offers a quiet place to think, learn, and discover new ideas."
)
HTML = ('<meta charset="utf-8"><title>Library</title><nav><a href="/">Home</a></nav>'
        f'<main><p>{TEXT}</p></main>').encode()


class BenchmarkSmoke(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.input = Path(self.directory.name) / "article.html"
        self.input.write_bytes(HTML)

    def run_benchmark(self, *arguments):
        return subprocess.run([BENCHMARK, *map(str, arguments)], capture_output=True,
                              text=True, encoding="utf-8", timeout=10)

    def report(self, *arguments):
        result = self.run_benchmark(self.input, *arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_exact_bytes_and_stable_results_across_iteration_counts(self):
        first, second = self.report(1), self.report(3)
        self.assertEqual(first["result"], second["result"])
        self.assertEqual(second["input"], {"bytes": len(HTML),
            "sha256": "sha256:" + hashlib.sha256(HTML).hexdigest()})
        self.assertEqual(second["result"]["text_bytes"], len(TEXT.encode()))
        self.assertEqual(second["result"]["text_hash"], "sha256:" + hashlib.sha256(TEXT.encode()).hexdigest())
        self.assertEqual(second["result"]["link_candidates"], 1)
        self.assertGreater(second["result"]["jsonl_bytes"], len(TEXT.encode()))
        self.assertEqual(second["iterations"], 3)
        self.assertEqual(second["warmup_iterations"], 5)
        self.assertEqual(second["schema_version"], 1)
        self.assertEqual(second["benchmark"], "offline-extraction-v1")
        stages = second["stages_ms"]
        self.assertEqual(set(stages), {"validate", "parse", "extract", "links", "language", "identity", "jsonl", "destroy_dom"})
        for value in [*stages.values(), second["elapsed_ms"], second["ms_per_iteration"],
                      second["iterations_per_second"], second["input_mib_per_second"]]:
            self.assertTrue(math.isfinite(value) and value >= 0)
        self.assertGreater(second["elapsed_ms"], 0)
        # Stage and total timers accumulate independently; allow float roundoff.
        stage_total = math.fsum(stages.values())
        elapsed = second["elapsed_ms"]
        self.assertTrue(stage_total <= elapsed or math.isclose(stage_total, elapsed, rel_tol=1e-12, abs_tol=0.0),
                        (stage_total, elapsed))
        self.assertAlmostEqual(second["ms_per_iteration"], second["elapsed_ms"] / 3)
        if sys.platform in ("win32", "linux", "darwin"):
            self.assertIsInstance(second["peak_process_memory_bytes"], int)
            self.assertGreater(second["peak_process_memory_bytes"], 0)
            self.assertEqual(second["memory_metric"], "peak_working_set" if sys.platform == "win32" else "peak_rss")

    def test_bom_is_not_extracted_text(self):
        self.input.write_bytes(b"\xef\xbb\xbf" + HTML)
        report = self.report(1)
        self.assertEqual(report["result"]["text_hash"], "sha256:" + hashlib.sha256(TEXT.encode()).hexdigest())
        self.assertEqual(report["input"]["bytes"], len(HTML) + 3)

    def test_default_iteration_count(self):
        self.assertEqual(self.report()["iterations"], 1000)

    def test_invalid_arguments_have_no_success_report(self):
        for arguments in [(), (self.input, 0), (self.input, -1), (self.input, 100001),
                          (self.input, "2x"), (self.input, ""), (self.input, "9" * 40),
                          (self.input, 1, "unexpected")]:
            with self.subTest(arguments=arguments):
                result = self.run_benchmark(*arguments)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertTrue(result.stderr)

    def test_missing_oversized_invalid_and_empty_text_inputs_fail(self):
        result = self.run_benchmark(self.input.with_name("missing.html"), 1)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        for data in (b"x" * (2 * 1024 * 1024 + 1), b"<p>\xff", b"<p>\0", b"<main></main>"):
            with self.subTest(size=len(data)):
                self.input.write_bytes(data)
                result = self.run_benchmark(self.input, 1)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertTrue(result.stderr)


if __name__ == "__main__":
    unittest.main()

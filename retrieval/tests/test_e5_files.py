"""Model preflight checks must work without optional ML packages or downloads."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from retrieval import E5Encoder
from retrieval.e5 import model_manifest, verify_model_files


class E5FilesTest(unittest.TestCase):
    def test_missing_model_fails_before_loading_optional_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                E5Encoder(directory)

    def test_corrupted_artifact_is_rejected_before_weights_are_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            name = next(iter(model_manifest()["files"]))
            path = Path(directory) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"corrupted artifact")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                verify_model_files(directory)
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                E5Encoder(directory)

    def test_package_import_does_not_import_ml_runtimes(self):
        code = ("import retrieval,sys,json; "
                "print(json.dumps([name for name in "
                "['torch','numpy','sentence_transformers','transformers','tokenizers'] "
                "if name in sys.modules]))")
        result = subprocess.run([sys.executable, "-B", "-c", code],
                                cwd=Path(__file__).resolve().parents[2],
                                capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [])


if __name__ == "__main__":
    unittest.main()

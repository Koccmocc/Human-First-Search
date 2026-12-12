"""Optional, local CPU E5 encoder; importing this module never loads a model."""

from __future__ import annotations

from collections.abc import Sequence
import hashlib
import importlib.metadata
import json
from pathlib import Path
from typing import TYPE_CHECKING

from .chunking import TextChunk, split_text

if TYPE_CHECKING:
    import numpy as np


def model_manifest() -> dict:
    return json.loads(Path(__file__).with_name("e5_model.json").read_text(encoding="utf-8"))


def verify_model_files(directory: str | Path) -> dict:
    """Reject absent/corrupted/mismatched artifacts before loading any weights."""
    manifest = model_manifest()
    for name, expected in manifest["files"].items():
        path = Path(directory) / name
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"E5 artifact checksum mismatch: {name}")
    return manifest


def download_e5(directory: str | Path) -> Path:
    """Explicitly download pinned artifacts; an already verified local copy is reused."""
    try:
        verify_model_files(directory)
    except FileNotFoundError:
        try:
            from huggingface_hub import snapshot_download
        except ImportError as error:
            raise RuntimeError("Install retrieval/requirements-semantic.txt using standard CPython") from error
        manifest = model_manifest()
        snapshot_download(repo_id=manifest["model_id"], revision=manifest["revision"],
                          allow_patterns=list(manifest["files"]), local_dir=str(directory))
        verify_model_files(directory)
    return Path(directory)


class E5Encoder:
    """Encode English queries/passages as normalized float32 vectors on CPU.

    The constructor requires verified local files and never downloads them.
    Passage encoding accepts already split text; oversized inputs raise errors.
    """

    def __init__(self, directory: str | Path, *, overlap_tokens: int = 64):
        manifest = verify_model_files(directory)
        try:
            import numpy as np
            from sentence_transformers import SentenceTransformer
            from tokenizers import Tokenizer
        except ImportError as error:
            raise RuntimeError("Install retrieval/requirements-semantic.txt using standard CPython") from error
        self._np = np
        self._manifest = manifest
        self._overlap = overlap_tokens
        self._tokenizer = Tokenizer.from_file(str(Path(directory) / "tokenizer.json"))
        self._tokenizer.no_truncation()
        self._tokenizer.no_padding()
        # Validate prefix/overlap even when the first body is empty.
        self.split("")
        self._model = SentenceTransformer(str(Path(directory)), device="cpu",
                                          local_files_only=True, trust_remote_code=False,
                                          model_kwargs={"use_safetensors": True, "dtype": "float32"})
        if (self._model.get_embedding_dimension() != manifest["dimension"]
                or self._model.max_seq_length != manifest["max_tokens"]):
            raise RuntimeError("Loaded E5 dimensions/input budget differ from the pinned profile")
        profile = {"artifacts": manifest, "backend": "sentence-transformers-cpu-float32",
                   "pooling": "mean-including-prefix", "normalization": "L2",
                   "chunking": "source-span-groups-v2", "overlap_tokens": overlap_tokens,
                   "packages": {name: importlib.metadata.version(name) for name in (
                       "torch", "sentence-transformers", "transformers", "tokenizers",
                       "numpy", "safetensors")}}
        self._profile_json = json.dumps(profile, sort_keys=True, separators=(",", ":"))
        self._fingerprint = "sha256:" + hashlib.sha256(self._profile_json.encode()).hexdigest()

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    @property
    def profile(self) -> dict:
        """Detached configuration for future persistent vector-cache validation."""
        return json.loads(self._profile_json)

    def split(self, text: str) -> list[TextChunk]:
        return split_text(text, self._tokenizer, max_tokens=self._manifest["max_tokens"],
                          overlap_tokens=self._overlap, prefix=self._manifest["passage_prefix"])

    def _encode(self, texts: Sequence[str], prefix: str, batch_size: int) -> np.ndarray:
        if isinstance(texts, (str, bytes)):
            raise TypeError("Pass a sequence of texts, not a bare string")
        if isinstance(batch_size, bool) or not isinstance(batch_size, int):
            raise TypeError("batch_size must be an integer")
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        inputs = []
        for text in texts:
            if not isinstance(text, str):
                raise TypeError("Encoder inputs must be strings")
            if not text.strip():
                raise ValueError("Encoder inputs must not be blank")
            inputs.append(prefix + text)
        if not inputs:
            return self._np.empty((0, self._manifest["dimension"]), dtype=self._np.float32)
        # Check the model's actual tokenizer, without truncation, before encode().
        ids = self._model.tokenizer(inputs, truncation=False, padding=False)["input_ids"]
        if any(len(row) > self._manifest["max_tokens"] for row in ids):
            raise ValueError("E5 input exceeds 512 tokens; split passages or shorten the query")
        vectors = self._model.encode(inputs, batch_size=batch_size, prompt="",
                                     normalize_embeddings=True, convert_to_numpy=True,
                                     show_progress_bar=False)
        vectors = self._np.asarray(vectors, dtype=self._np.float32)
        if (vectors.shape != (len(inputs), self._manifest["dimension"])
                or not self._np.isfinite(vectors).all()):
            raise RuntimeError("E5 returned invalid vectors")
        if not self._np.allclose(self._np.linalg.norm(vectors, axis=1), 1, rtol=1e-5, atol=1e-5):
            raise RuntimeError("E5 returned invalid or unnormalized vectors")
        return vectors

    def encode_query(self, query: str) -> np.ndarray:
        return self._encode([query], self._manifest["query_prefix"], 1)[0]

    def encode_passages(self, texts: Sequence[str], *, batch_size: int = 16) -> np.ndarray:
        return self._encode(texts, self._manifest["passage_prefix"], batch_size)

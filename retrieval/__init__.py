"""Search primitives shared by the future indexer and API adapter."""

from .chunking import TextChunk, split_text
from .fusion import FusedPage, reciprocal_rank_fusion
from .ingest import CorpusImportError, import_jsonl
from .keyword import KeywordPage
from .store import PageStore

__all__ = ["CorpusImportError", "FusedPage", "KeywordPage", "PageStore", "TextChunk",
           "import_jsonl", "reciprocal_rank_fusion", "split_text"]

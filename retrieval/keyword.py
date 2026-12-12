"""Result contract and literal word queries for the SQLite BM25 retriever."""

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True, slots=True)
class KeywordPage:
    """One matched page; larger scores are better, not probabilities."""

    page_id: str
    url: str
    title: str
    excerpt: str
    score: float


def keyword_expression(query: str) -> str:
    if not isinstance(query, str):
        raise TypeError("query must be a string")
    if len(query) > 4096:
        raise ValueError("query must contain at most 4096 characters")
    # NFC keeps decomposed accents together before splitting on punctuation.
    words = list(dict.fromkeys(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", query))))
    if len(words) > 64:
        raise ValueError("query must contain at most 64 distinct words")
    # SQL binding alone does not neutralize FTS syntax. Quote every literal word.
    return " OR ".join('"' + word + '"' for word in words)

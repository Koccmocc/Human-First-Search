"""Split original text into overlapping spans that fit a real tokenizer budget."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


class Encoding(Protocol):
    ids: Sequence[int]
    offsets: Sequence[tuple[int, int]]


class OffsetTokenizer(Protocol):
    """Requires character offsets, with padding and truncation disabled."""

    def encode(self, text: str, *, add_special_tokens: bool = True) -> Encoding: ...


@dataclass(frozen=True, slots=True)
class TextChunk:
    """An exact source slice; end_char is exclusive, token_count includes prefix."""

    index: int
    start_char: int
    end_char: int
    text: str
    token_count: int


def split_text(
    text: str,
    tokenizer: OffsetTokenizer,
    *,
    max_tokens: int = 512,
    overlap_tokens: int = 64,
    prefix: str = "passage: ",
) -> list[TextChunk]:
    """Cover source token spans while validating every final encoder input.

    Keep source text rather than decoding token IDs, which can normalize it.
    Overlap is measured in the original body's tokens. At window boundaries,
    a WordPiece continuation can tokenize differently as a standalone slice;
    shrink that window if needed instead of silently truncating the encoder input.
    Whitespace-only or tokenizer-empty bodies produce no chunks.
    """
    if not isinstance(text, str) or not isinstance(prefix, str):
        raise TypeError("text and prefix must be strings")
    for name, value in (("max_tokens", max_tokens), ("overlap_tokens", overlap_tokens)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{name} must be an integer")
    if max_tokens < 1 or overlap_tokens < 0:
        raise ValueError("max_tokens must be positive and overlap_tokens nonnegative")
    overhead = len(tokenizer.encode(prefix).ids)
    budget = max_tokens - overhead
    if budget < 1 or overlap_tokens >= budget:
        raise ValueError("Prefix/special tokens must leave a body budget larger than overlap")
    if not text.strip():
        return []

    encoded = tokenizer.encode(text, add_special_tokens=False)
    offsets = encoded.offsets
    if len(offsets) != len(encoded.ids):
        raise ValueError("Tokenizer must supply one character span per body token")
    previous_end = 0
    for start_char, end_char in offsets:
        if not previous_end <= start_char < end_char <= len(text):
            raise ValueError("Tokenizer offsets must be ordered nonoverlapping character spans")
        previous_end = end_char

    chunks: list[TextChunk] = []
    start = 0
    while start < len(offsets):
        end = min(start + budget, len(offsets))
        start_char = 0 if start == 0 else offsets[start][0]
        while end > start:
            # Include gaps between tokens, and trailing whitespace on the final span.
            end_char = offsets[end][0] if end < len(offsets) else len(text)
            content = text[start_char:end_char]
            token_count = len(tokenizer.encode(prefix + content).ids)
            if token_count <= max_tokens:
                break
            end -= 1
        else:
            raise ValueError("A source token span cannot fit the encoder input budget")
        chunks.append(TextChunk(len(chunks), start_char, end_char, content, token_count))
        if end == len(offsets):
            break
        # A shrunken window can be shorter than the requested overlap: still advance.
        start = max(start + 1, end - overlap_tokens)
    return chunks

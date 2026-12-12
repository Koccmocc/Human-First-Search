"""Split original text into overlapping spans that fit a real tokenizer budget."""

from collections.abc import Sequence
from bisect import bisect_right
from dataclasses import dataclass
from typing import Protocol


class Encoding(Protocol):
    ids: Sequence[int]
    offsets: Sequence[tuple[int, int]]


class OffsetTokenizer(Protocol):
    """Requires ordered character offsets, with padding and truncation disabled."""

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
    spans: list[tuple[int, int]] = []
    token_starts: list[int] = []
    token_ends: list[int] = []
    previous_start = previous_end = 0
    for i, (start_char, end_char) in enumerate(offsets):
        if not (previous_start <= start_char < end_char <= len(text)
                and previous_end <= end_char):
            raise ValueError("Tokenizer offsets must be ordered character spans")
        # Unicode normalization can expand one character into several tokens
        # (e.g. Hangul syllables). Keep overlapping source spans together.
        if spans and start_char < spans[-1][1]:
            spans[-1] = (spans[-1][0], end_char)
            token_ends[-1] = i + 1
        else:
            spans.append((start_char, end_char))
            token_starts.append(i)
            token_ends.append(i + 1)
        previous_start, previous_end = start_char, end_char

    chunks: list[TextChunk] = []
    start = covered = 0
    while start < len(spans):
        end = max(start + 1, bisect_right(token_ends, token_starts[start] + budget))
        start_char = 0 if start == 0 else spans[start][0]
        while end > start:
            # Include gaps between tokens, and trailing whitespace on the final span.
            end_char = spans[end][0] if end < len(spans) else len(text)
            content = text[start_char:end_char]
            token_count = len(tokenizer.encode(prefix + content).ids)
            if token_count <= max_tokens:
                break
            end -= 1
        else:
            raise ValueError("A source token span cannot fit the encoder input budget")
        if end <= covered:
            # Rounded overlap may produce a span fully covered by the last chunk.
            start += 1
            continue
        chunks.append(TextChunk(len(chunks), start_char, end_char, content, token_count))
        covered = end
        if end == len(spans):
            break
        # Round overlap to a whole source-span group, while always advancing.
        start = max(start + 1, bisect_right(token_starts, token_ends[end - 1] - overlap_tokens) - 1)
    return chunks

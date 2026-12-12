"""Portable float32 storage and atomic page/profile embedding replacement."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
from itertools import zip_longest
import json
import math
from numbers import Real
import sqlite3
import struct

from .chunking import TextChunk


@dataclass(frozen=True, slots=True)
class PreparedEmbeddings:
    fingerprint: str
    dimension: int
    profile_json: str
    rows: tuple[tuple, ...]


def pack_vector(vector: Sequence[float], dimension: int) -> bytes:
    """Store little-endian float32, checking the rounded values actually saved."""
    values = tuple(vector)
    if len(values) != dimension:
        raise ValueError("Vector dimension differs from the embedding profile")
    if any(isinstance(v, bool) or not isinstance(v, Real) for v in values):
        raise TypeError("Vector components must be real numbers")
    if not all(math.isfinite(v) for v in values):
        raise ValueError("Vector components must be finite")
    try:
        packed = struct.pack(f"<{dimension}f", *values)
    except (OverflowError, struct.error) as error:
        raise ValueError("Vector cannot be represented as float32") from error
    unpack_vector(packed, dimension)
    return packed


def unpack_vector(packed: bytes, dimension: int) -> tuple[float, ...]:
    if len(packed) != dimension * 4:
        raise ValueError("Stored vector byte length differs from its profile")
    values = struct.unpack(f"<{dimension}f", packed)
    if (not all(math.isfinite(v) for v in values)
            or not math.isclose(math.fsum(v * v for v in values), 1, abs_tol=1e-4)):
        raise ValueError("Vectors must be finite and L2-normalized")
    return values


def prepare_embeddings(profile: Mapping, chunks: Sequence[TextChunk], vectors,
                       text: str) -> PreparedEmbeddings:
    dimension = profile["artifacts"]["dimension"]
    if isinstance(dimension, bool) or not isinstance(dimension, int) or dimension < 1:
        raise ValueError("Profile dimension must be a positive integer")
    if profile.get("normalization") != "L2":
        raise ValueError("Embedding storage requires L2-normalized vectors")
    profile_json = json.dumps(dict(profile), sort_keys=True, separators=(",", ":"), allow_nan=False)
    fingerprint = "sha256:" + hashlib.sha256(profile_json.encode("utf-8")).hexdigest()
    rows = []
    sentinel = object()
    previous_start = -1
    previous_end = 0
    for i, (chunk, vector) in enumerate(zip_longest(chunks, vectors, fillvalue=sentinel)):
        if chunk is sentinel or vector is sentinel:
            raise ValueError("There must be exactly one vector per chunk")
        if not isinstance(chunk, TextChunk):
            raise TypeError("Chunks must be TextChunk objects")
        if any(isinstance(value, bool) or not isinstance(value, int) for value in (
            chunk.index, chunk.start_char, chunk.end_char, chunk.token_count
        )):
            raise TypeError("Chunk coordinates/counts must be integers")
        if (chunk.index != i or not 0 <= chunk.start_char < chunk.end_char <= len(text)
                or chunk.start_char <= previous_start or chunk.end_char <= previous_end
                or chunk.start_char > previous_end or chunk.text != text[chunk.start_char:chunk.end_char]
                or not 1 <= chunk.token_count <= profile["artifacts"]["max_tokens"]):
            raise ValueError("Chunk sequence must cover exact source spans in order")
        rows.append((i, chunk.start_char, chunk.end_char, chunk.token_count,
                     pack_vector(vector, dimension)))
        previous_start, previous_end = chunk.start_char, chunk.end_char
    if rows and previous_end != len(text):
        raise ValueError("Chunks must cover the end of the source text")
    return PreparedEmbeddings(fingerprint, dimension, profile_json, tuple(rows))


def write_embeddings(connection: sqlite3.Connection, page_id: str, text_hash: str,
                     prepared: PreparedEmbeddings) -> str:
    """Caller owns the write transaction; check the source again after encoding."""
    page = connection.execute("SELECT id, text_hash FROM pages WHERE page_id = ?", (page_id,)).fetchone()
    if page is None:
        raise KeyError(page_id)
    if page["text_hash"] != text_hash:
        raise ValueError("Page text changed while embeddings were being computed")
    connection.execute("""
        INSERT INTO embedding_profiles (fingerprint, dimension, profile_json) VALUES (?, ?, ?)
        ON CONFLICT(fingerprint) DO NOTHING
    """, (prepared.fingerprint, prepared.dimension, prepared.profile_json))
    stored = connection.execute("SELECT dimension, profile_json FROM embedding_profiles WHERE fingerprint = ?",
                                (prepared.fingerprint,)).fetchone()
    if (stored["dimension"], stored["profile_json"]) != (prepared.dimension, prepared.profile_json):
        raise ValueError("Stored profile differs from its fingerprint")
    connection.execute("DELETE FROM semantic_pages WHERE page_id = ? AND fingerprint = ?",
                       (page["id"], prepared.fingerprint))
    connection.execute("INSERT INTO semantic_pages (page_id, fingerprint, text_hash) VALUES (?, ?, ?)",
                       (page["id"], prepared.fingerprint, text_hash))
    connection.executemany("""
        INSERT INTO semantic_chunks
            (page_id, fingerprint, chunk_index, start_char, end_char, token_count, vector)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, ((page["id"], prepared.fingerprint, *row) for row in prepared.rows))
    return prepared.fingerprint

"""Exact cosine retrieval over persisted chunks, aggregated to distinct pages."""

from dataclasses import dataclass
import math
import sqlite3

from .vectors import pack_vector, unpack_vector


@dataclass(frozen=True, slots=True)
class SemanticPage:
    page_id: str
    url: str
    title: str
    excerpt: str
    score: float
    chunk_index: int
    start_char: int
    end_char: int


def search_semantic(connection: sqlite3.Connection, query_vector, fingerprint: str,
                    top_k: int) -> list[SemanticPage]:
    """Caller holds a read snapshot through ranking and result hydration."""
    profile = connection.execute("SELECT dimension FROM embedding_profiles WHERE fingerprint = ?",
                                 (fingerprint,)).fetchone()
    if profile is None:
        raise ValueError("Unknown embedding profile; build its embeddings before searching")
    dimension = profile["dimension"]
    query = unpack_vector(pack_vector(query_vector, dimension), dimension)
    if top_k == 0:
        return []
    query_norm = math.sqrt(math.fsum(value * value for value in query))
    rows = connection.execute("""
        SELECT p.page_id, c.chunk_index, c.start_char, c.end_char, c.vector
        FROM semantic_chunks AS c
        JOIN semantic_pages AS s ON s.page_id = c.page_id AND s.fingerprint = c.fingerprint
        JOIN pages AS p ON p.id = s.page_id AND p.text_hash = s.text_hash
        WHERE c.fingerprint = ?
    """, (fingerprint,))
    best: dict[str, tuple[float, int, int, int]] = {}
    for row in rows:
        vector = unpack_vector(row["vector"], dimension)
        norm = math.sqrt(math.fsum(value * value for value in vector))
        score = math.fsum(a * b for a, b in zip(query, vector)) / (query_norm * norm)
        score = max(-1.0, min(1.0, score))
        candidate = (score, row["chunk_index"], row["start_char"], row["end_char"])
        previous = best.get(row["page_id"])
        if previous is None or (score, -candidate[1]) > (previous[0], -previous[1]):
            best[row["page_id"]] = candidate
    results = []
    for page_id, (score, index, start, end) in sorted(
        best.items(), key=lambda item: (-item[1][0], item[0])
    )[:top_k]:
        page = connection.execute("SELECT url, title, text FROM pages WHERE page_id = ?",
                                  (page_id,)).fetchone()
        content = page["text"][start:end]
        excerpt = content[:400] + (" ... " if len(content) > 400 else "")
        results.append(SemanticPage(page_id, page["url"], page["title"], excerpt,
                                    score, index, start, end))
    return results

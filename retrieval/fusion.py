"""Combine page rankings without comparing incompatible raw search scores."""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FusedPage:
    """A ranking signal and its provenance, not a relevance probability."""

    page_id: str
    score: float
    keyword_rank: int | None
    semantic_rank: int | None


def _unique_ranks(ranking: Iterable[str]) -> dict[str, int]:
    if isinstance(ranking, (str, bytes)):
        raise TypeError("A ranking must contain page IDs, not be a string")
    ranks: dict[str, int] = {}
    for page_id in ranking:
        if not isinstance(page_id, str):
            raise TypeError("Page IDs must be strings")
        if not page_id.strip():
            raise ValueError("Page IDs must not be blank")
        # A page gets one vote per source. Repeated IDs do not consume ranks.
        if page_id not in ranks:
            ranks[page_id] = len(ranks) + 1
    return ranks


def reciprocal_rank_fusion(
    keyword_ranking: Iterable[str],
    semantic_ranking: Iterable[str],
    *,
    top_k: int = 10,
    rank_constant: int = 60,
) -> list[FusedPage]:
    """Fuse best-first page ID sequences using equal-weight RRF.

    Ranks start at one after removing repeated IDs within each source.
    Each source contributes 1 / (rank_constant + rank) for a present page.
    Ties use the best source rank, then the exact page ID in ascending order.
    Inputs must be finite ordered iterables; they are never modified.
    top_k=0 returns immediately without reading or validating either ranking.
    """
    for name, value in (("top_k", top_k), ("rank_constant", rank_constant)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{name} must be an integer")
    if top_k < 0:
        raise ValueError("top_k must be nonnegative")
    if rank_constant < 1:
        raise ValueError("rank_constant must be positive")
    if top_k == 0:
        return []

    keyword_ranks = _unique_ranks(keyword_ranking)
    semantic_ranks = _unique_ranks(semantic_ranking)
    results: list[FusedPage] = []
    for page_id in keyword_ranks.keys() | semantic_ranks.keys():
        keyword_rank = keyword_ranks.get(page_id)
        semantic_rank = semantic_ranks.get(page_id)
        score = sum(
            1.0 / (rank_constant + rank)
            for rank in (keyword_rank, semantic_rank)
            if rank is not None
        )
        results.append(FusedPage(page_id, score, keyword_rank, semantic_rank))

    def sort_key(page: FusedPage) -> tuple[float, int, str]:
        best_rank = min(
            rank for rank in (page.keyword_rank, page.semantic_rank)
            if rank is not None
        )
        return -page.score, best_rank, page.page_id

    return sorted(results, key=sort_key)[:top_k]

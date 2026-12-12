"""Search primitives shared by the future indexer and API adapter."""

from .fusion import FusedPage, reciprocal_rank_fusion
from .store import PageStore

__all__ = ["FusedPage", "PageStore", "reciprocal_rank_fusion"]

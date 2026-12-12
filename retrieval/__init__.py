"""Search primitives shared by the future indexer and API adapter."""

from .fusion import FusedPage, reciprocal_rank_fusion

__all__ = ["FusedPage", "reciprocal_rank_fusion"]

"""Ring 1 pure vector similarity helpers for related-note ranking (FR-4002)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

_Vec = Sequence[float]


def cosine(a: _Vec, b: _Vec) -> float:
    """Cosine similarity of two vectors; 0.0 when either has zero length."""
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    if not na or not nb:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=False)) / (na * nb)


def top_related(
    key: str, vectors: Mapping[str, _Vec], *, k: int = 5, min_score: float = 0.0
) -> list[tuple[str, float]]:
    """Rank the other entries by cosine similarity to ``key``, best first, never ``key`` itself."""
    if key not in vectors:
        return []
    base = vectors[key]
    scored = [(name, cosine(base, vec)) for name, vec in vectors.items() if name != key]
    ranked = sorted((s for s in scored if s[1] >= min_score), key=lambda s: (-s[1], s[0]))
    return [(name, round(score, 4)) for name, score in ranked[:k]]

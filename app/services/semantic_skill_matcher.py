"""Compatibility boundary for disabled semantic skill inference.

Phase 01 prohibits local model inference and automatic model downloads.
Callers retain deterministic exact/alias matching and treat every remaining
target as missing without importing an ML runtime.
"""

from __future__ import annotations

_SIMILARITY_THRESHOLD = 0.82  # retained for call compatibility


class SemanticSkillMatcher:
    def __init__(self) -> None:
        self._model = None
        self._available = False

    def _load(self) -> bool:
        """Remain unavailable without importing or initializing any model."""
        return False

    def similarity(self, a: str, b: str) -> float:
        """Return deterministic equality only; no embeddings are evaluated."""
        return 1.0 if a.strip().casefold() == b.strip().casefold() else 0.0

    def is_match(self, a: str, b: str, threshold: float = _SIMILARITY_THRESHOLD) -> bool:
        """Return true only for normalized string equality."""
        return a.strip().casefold() == b.strip().casefold()

    def find_semantic_matches(
        self,
        resume_skills: list[str],
        target_skills: list[str],
        threshold: float = _SIMILARITY_THRESHOLD,
    ) -> tuple[list[str], list[str]]:
        """
        Return no inferred matches and preserve the missing subset.
        """
        return [], list(target_skills)

    @property
    def available(self) -> bool:
        return False


semantic_skill_matcher = SemanticSkillMatcher()

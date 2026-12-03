"""Deterministic detectors. Each one maps text to a list of :class:`Span`."""

from __future__ import annotations

from typing import Protocol

from pseudonymizer.spans import Span

__all__ = ["Detector"]


class Detector(Protocol):
    """Anything with a ``detect`` method returning spans over the input text."""

    name: str

    def detect(self, text: str) -> list[Span]:
        """Return every span this detector flags in ``text`` (overlaps allowed)."""
        ...

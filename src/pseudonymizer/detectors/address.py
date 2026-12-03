"""Simple Spanish street addresses.

Covers ``<street prefix> <Name tokens> <number> [floor/door] [postcode]``, for
example ``C/ Velmora 14, 3º B, 31012``. Addresses without a street prefix are
a documented miss (see ``docs/golden-set.md``, challenge split).
"""

from __future__ import annotations

import re

from pseudonymizer.spans import EntityType, Span, Tier

__all__ = ["AddressDetector"]

_PREFIX = r"(?i:C/|C\.|Calle|Avda\.?|Avenida|Av\.|Plaza|Pza\.?|Paseo|Pº|Camino|Ronda|Travesía|Trav\.)"
_NAME_WORD = r"(?:[A-ZÁÉÍÓÚÑÜ][\w'\N{RIGHT SINGLE QUOTATION MARK}\-]*|de|del|la|las|los|el|y|San|Santa)"
_NUMBER = r"(?i:n[º°o]\.?\s*)?\d{1,4}(?:\s?[A-Za-z](?![\w]))?"
_FLOOR = (
    r"(?i:,?\s*(?:\d{1,2}\s?[º°ª](?:\s?[A-Z](?![\w]))?"
    r"|piso\s+\d{1,2}(?:\s*[º°ª])?|puerta\s+\w{1,3}|(?:bajo|entlo\.?|ático)(?:\s+[A-Z](?![\w]))?"
    r"|(?:izda|dcha|izq)\.?))"
)
_POSTCODE = r"(?i:,?\s*(?:CP\s*)?(?:0[1-9]|[1-4]\d|5[0-2])\d{3}(?!\d))"

ADDRESS_RE = re.compile(
    r"(?<![\w])"
    + _PREFIX
    + r"[ \t]*"
    + _NAME_WORD
    + r"(?:[ \t]+"
    + _NAME_WORD
    + r"){0,6}"
    + r",?[ \t]*"
    + _NUMBER
    + r"(?:"
    + _FLOOR
    + r"){0,3}"
    + _POSTCODE
    + r"?"
)


class AddressDetector:
    """Prefix-anchored street address detector."""

    name = "address"

    def detect(self, text: str) -> list[Span]:
        """Return address spans."""
        spans: list[Span] = []
        for match in ADDRESS_RE.finditer(text):
            # The prefix is case-insensitive ("calle", "plaza"); street-name words are not,
            # which keeps "la calle de enfrente" out while "calle Velmora 14" matches.
            spans.append(Span(match.start(), match.end(), EntityType.ADDRESS, Tier.ADDRESS, source=self.name))
        return spans

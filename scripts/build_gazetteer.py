"""Build ``src/pseudonymizer/data/gazetteer.sha256`` from plaintext name lists.

The repository never stores a plaintext list of real names. Provide your own lists (one name per
line, UTF-8) outside the repo and run::

    python scripts/build_gazetteer.py given_names.txt --common common_word_names.txt

``--common`` lists names that are also everyday words (they only match in context).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from pseudonymizer.detectors.names import name_hash
from pseudonymizer.normalize import fold

OUT = Path(__file__).resolve().parent.parent / "src" / "pseudonymizer" / "data" / "gazetteer.sha256"
HEADER = [
    "# Given-name gazetteer, stored as salted SHA-256 prefixes (16 hex chars), one per line.",
    "# A trailing ' c' marks names that are also everyday Spanish words (common-word guard).",
    "# Built with scripts/build_gazetteer.py from a list of common given names in Spain.",
    "# Hashing keeps a plaintext list of real names out of the repository; matching is unchanged.",
]


def read(path: Path) -> set[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return {fold(x.strip()) for x in lines if x.strip() and not x.startswith("#")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", type=Path)
    parser.add_argument("--common", type=Path)
    args = parser.parse_args()
    common = read(args.common) if args.common else set()
    names = read(args.names) | common
    rows = sorted(f"{name_hash(n)} c" if n in common else name_hash(n) for n in names)
    OUT.write_text("\n".join(HEADER + rows) + "\n", encoding="utf-8")
    print(f"wrote {len(rows)} hashed names ({len(common)} common-word)")


if __name__ == "__main__":
    main()

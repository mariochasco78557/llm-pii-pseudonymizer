"""Regenerate README visuals from the real CLI. Run locally: ``make assets``.

* ``docs/assets/demo-terminal.svg``: the actual output of ``pseudo demo``,
  captured with ANSI colours and rendered by ``rich`` (dev dependency).
* ``docs/assets/social-preview.png``: 1280x640 card for the GitHub social preview
  (Pillow; uses Pillow's bundled default font, no system font paths).
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "docs" / "assets"
_FONT_FACE = re.compile(r"\s*@font-face \{.*?\}", re.DOTALL)
_MONO_FAMILY = re.compile(r"font-family: [^;]*, monospace;")
_MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"


def demo_svg() -> None:
    from rich.console import Console
    from rich.text import Text

    env = {**os.environ, "FORCE_COLOR": "1"}
    env.pop("NO_COLOR", None)
    out = subprocess.run(
        [sys.executable, "-m", "pseudonymizer.cli", "demo"],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    ).stdout
    console = Console(
        record=True, width=96, force_terminal=True, color_system="truecolor", file=io.StringIO()
    )
    console.print("$ pseudo demo", style="bold green")
    console.print(Text.from_ansi(out.rstrip("\n")))
    svg = console.export_svg(title="pseudo demo (offline, fictional data)", unique_id="pseudo-demo")
    # Use the viewer's local monospace font: no web-font download from a CDN.
    svg = _MONO_FAMILY.sub(f"font-family: {_MONO};", _FONT_FACE.sub("", svg), count=1)
    (ASSETS / "demo-terminal.svg").write_text(svg, encoding="utf-8")


def social_png() -> None:
    from PIL import Image, ImageDraw, ImageFont

    w, h = 1280, 640
    img = Image.new("RGB", (w, h), "#0d1117")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 10], fill="#d97757")
    title = ImageFont.load_default(size=64)
    body = ImageFont.load_default(size=34)
    mono = ImageFont.load_default(size=40)
    d.text((80, 90), "llm-pii-pseudonymizer", font=title, fill="#f0f6fc")
    d.text(
        (80, 185),
        "Personal data out before the LLM call. Names back only on your machine.",
        font=body,
        fill="#8b949e",
    )
    rows = [
        ("Tavren Quillo", "[STUDENT_A01]"),
        ("600 00 00 01", "[PHONE_01]"),
        ("familia.quillo@example.org", "[EMAIL_01]"),
    ]
    y = 290
    for before, after in rows:
        d.rounded_rectangle([80, y - 8, 1200, y + 62], radius=12, fill="#161b22", outline="#30363d")
        d.text((110, y + 4), before, font=mono, fill="#e3b341")
        d.text((640, y + 4), "->", font=mono, fill="#8b949e")
        d.text((730, y + 4), after, font=mono, fill="#56d4dd")
        y += 90
    d.text(
        (80, 580),
        "local  |  deterministic  |  age-encrypted vault  |  evals gated in CI",
        font=body,
        fill="#8b949e",
    )
    img.save(ASSETS / "social-preview.png", optimize=True)


if __name__ == "__main__":
    ASSETS.mkdir(parents=True, exist_ok=True)
    demo_svg()
    social_png()
    print("wrote docs/assets/demo-terminal.svg and docs/assets/social-preview.png")

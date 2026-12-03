"""``pseudo`` command-line interface (stdlib ``argparse``, ADR 0006).

Exit codes: 0 success, 1 ``scan`` found personal data, 2 usage or config error.
Status messages go to stderr and never contain surfaces; only ``redact``,
``restore`` and ``demo`` print document text, on purpose, to stdout.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from collections.abc import Callable
from dataclasses import replace
from importlib import resources
from pathlib import Path
from typing import Any, TextIO

from pseudonymizer import __version__
from pseudonymizer.adapters import MockAdapter, make_adapter, safe_llm_call
from pseudonymizer.codes import CODE_RE
from pseudonymizer.config import Config, ConfigError, load_config
from pseudonymizer.engine import Pseudonymizer, PseudonymizerError
from pseudonymizer.roster import RosterError, load_roster, roster_from_text
from pseudonymizer.spans import Span
from pseudonymizer.vault.age_vault import AgeVault
from pseudonymizer.vault.base import VaultError
from pseudonymizer.vault.keys import (
    IdentitySource,
    KeyMaterialError,
    generate_identity,
    load_identity,
    load_recipients,
    parse_recipient,
    store_identity,
)
from pseudonymizer.vault.memory_vault import MemoryVault

__all__ = ["main"]

_CODE_STYLE = "\033[1;36m"
_HIT_STYLE = "\033[1;33m"
_DIM = "\033[2m"
_BOLD = "\033[1m"
_GREEN = "\033[1;32m"
_RESET = "\033[0m"


def _color_enabled(stream: TextIO) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return bool(os.environ.get("FORCE_COLOR")) or stream.isatty()


def _style(text: str, style: str, enabled: bool) -> str:
    return f"{style}{text}{_RESET}" if enabled else text


def _read_input(source: str) -> str:
    if source == "-":
        return sys.stdin.read()
    return Path(source).read_text(encoding="utf-8")


def _info(message: str) -> None:
    print(message, file=sys.stderr)


# -- vault-backed commands ---------------------------------------------------------------------


def _open_vault(cfg: Config) -> AgeVault:
    key = load_identity(
        cfg.vault.identity_source,
        vault_id=cfg.vault.vault_id,
        identity_file=cfg.vault.identity_file,
        credential_name=cfg.vault.credential_name,
    )
    return AgeVault(cfg.vault.path, key, load_recipients(cfg.vault.recipients_file))


def cmd_init(args: argparse.Namespace, cfg: Config) -> int:
    """Create the age identity and an empty vault."""
    source = IdentitySource(args.identity) if args.identity else cfg.vault.identity_source
    if cfg.vault.path.exists():
        raise VaultError("vault already exists; nothing to do")
    secret, recipient = generate_identity()
    store_identity(secret, source, vault_id=cfg.vault.vault_id, identity_file=cfg.vault.identity_file)
    del secret
    vault = _open_vault(replace(cfg, vault=replace(cfg.vault, identity_source=source)))
    vault.create()
    _info(f"Created {cfg.vault.path.name} (age, mode 0600). Identity stored in: {source.value}.")
    _info("Public recipient (safe to share, e.g. for a backup copy):")
    print(recipient)
    return 0


def cmd_roster_import(args: argparse.Namespace, cfg: Config) -> int:
    """Validate a roster CSV and store it inside the encrypted vault."""
    roster = load_roster(args.file)
    vault = _open_vault(cfg)
    with vault.transaction() as state:
        state.roster = roster.to_rows()
    counts = ", ".join(f"{n} {role}" for role, n in roster.counts().items())
    _info(f"Imported {len(roster)} people ({counts}) into the encrypted vault.")
    _info("You can now delete the plaintext CSV.")
    return 0


def cmd_redact(args: argparse.Namespace, cfg: Config) -> int:
    """Print the redacted text; the request id goes to stderr or into the JSON."""
    p = Pseudonymizer.from_config(cfg)
    res = p.redact(_read_input(args.file))
    if args.json:
        print(
            json.dumps(
                {"request_id": res.request_id, "text": res.text, "counts": res.counts_by_type()},
                ensure_ascii=False,
            )
        )
    else:
        sys.stdout.write(res.text)
        _info(f"request_id: {res.request_id}")
    return 0


def cmd_restore(args: argparse.Namespace, cfg: Config) -> int:
    """Re-identify text locally, scoped to one request."""
    p = Pseudonymizer.from_config(cfg)
    out = p.restore(_read_input(args.file), args.request, strict=not args.lenient)
    sys.stdout.write(out.text)
    if out.unresolved:
        _info(f"left as-is (outside the request scope): {', '.join(out.unresolved)}")
    return 0


def cmd_scan(args: argparse.Namespace, cfg: Config) -> int:
    """Count entities per type; exit 1 if any (pre-commit friendly)."""
    if args.roster:
        p = Pseudonymizer(MemoryVault(), load_roster(args.roster))
    elif cfg.vault.path.exists():
        p = Pseudonymizer.from_config(cfg)
    else:
        roster = load_roster(cfg.roster_path) if cfg.roster_path else None
        p = Pseudonymizer(MemoryVault(), roster)
    found = 0
    for source in args.files:
        counts = p.scan(_read_input(source))
        if counts:
            found += sum(counts.values())
            detail = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
            print(f"{source}: {detail}")
    return 1 if found else 0


def cmd_ask(args: argparse.Namespace, cfg: Config) -> int:
    """Full safe round trip through an adapter (mock unless --live)."""
    llm = replace(cfg.llm, adapter=args.adapter or cfg.llm.adapter)
    p = Pseudonymizer.from_config(cfg)
    schema = json.loads(Path(args.schema).read_text(encoding="utf-8")) if args.schema else None
    answer = safe_llm_call(
        p, make_adapter(llm, live=args.live), args.instruction, _read_input(args.file),
        schema=schema, restore=not args.no_restore, max_tokens=llm.max_tokens,
    )  # fmt: skip
    print(answer.text)
    status = "restored locally" if answer.restored else "NOT restored"
    _info(f"[{llm.adapter}] validation: {'pass' if answer.validation.ok else 'fail'}; {status}")
    for problem in answer.validation.problems:
        _info(f"  - {problem}")
    return 0 if answer.validation.ok else 1


def cmd_rekey(args: argparse.Namespace, cfg: Config) -> int:
    """Add or remove backup recipients and re-encrypt the vault."""
    if cfg.vault.recipients_file is None:
        raise ConfigError("set [vault] recipients_file to manage backup recipients")
    current = load_recipients(cfg.vault.recipients_file)
    for r in args.add_recipient or []:
        parse_recipient(r)
        if r not in current:
            current.append(r)
    current = [r for r in current if r not in (args.remove_recipient or [])]
    vault = _open_vault(cfg)
    vault.rekey(current)
    cfg.vault.recipients_file.write_text("".join(f"{r}\n" for r in current), encoding="utf-8")
    _info(f"Vault re-encrypted to {len(vault.recipients)} recipient(s).")
    return 0


def cmd_serve(args: argparse.Namespace, cfg: Config) -> int:
    """JSON-lines protocol on stdin/stdout for non-Python callers."""
    p = (
        Pseudonymizer(MemoryVault(), load_roster(args.roster))
        if args.roster
        else Pseudonymizer.from_config(cfg)
    )
    serve_stdio(p, sys.stdin, sys.stdout)
    return 0


def serve_stdio(p: Pseudonymizer, stdin: TextIO, stdout: TextIO) -> None:
    """Handle ``{"op": "redact"|"restore"|"scan", ...}`` requests, one per line."""
    for line in stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
            op = req.get("op")
            if op == "redact":
                res = p.redact(str(req["text"]))
                reply: dict[str, Any] = {
                    "ok": True,
                    "text": res.text,
                    "request_id": res.request_id,
                    "counts": res.counts_by_type(),
                }
            elif op == "restore":
                out = p.restore(
                    str(req["text"]), str(req["request_id"]), strict=bool(req.get("strict", True))
                )
                reply = {"ok": True, "text": out.text, "unresolved": list(out.unresolved)}
            elif op == "scan":
                reply = {"ok": True, "counts": p.scan(str(req["text"]))}
            else:
                reply = {"ok": False, "error": "unknown op"}
        except (KeyError, ValueError, TypeError):
            reply = {"ok": False, "error": "malformed request"}
        except (PseudonymizerError, VaultError) as exc:
            reply = {"ok": False, "error": type(exc).__name__, "detail": str(exc)}
        stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
        stdout.flush()


# -- demo ----------------------------------------------------------------------------------------


def _highlight_spans(text: str, spans: list[Span], color: bool) -> str:
    out, pos = [], 0
    for span in spans:
        if span.type is None:
            continue
        out.append(text[pos : span.start])
        out.append(_style(text[span.start : span.end], _HIT_STYLE, color))
        pos = span.end
    out.append(text[pos:])
    return "".join(out)


def _highlight_codes(text: str, color: bool) -> str:
    return CODE_RE.sub(lambda m: _style(m.group(0), _CODE_STYLE, color), text) if color else text


def cmd_demo(args: argparse.Namespace, cfg: Config) -> int:
    """Offline walkthrough with fictional data and a throwaway age vault."""
    color = _color_enabled(sys.stdout)
    data = resources.files("pseudonymizer").joinpath("data")
    roster = roster_from_text(data.joinpath("demo_roster.csv").read_text(encoding="utf-8"))
    text = data.joinpath("demo_email.txt").read_text(encoding="utf-8")
    head: Callable[[str], str] = lambda title: _style(title, _BOLD, color)  # noqa: E731
    with tempfile.TemporaryDirectory(prefix="pseudo-demo-") as tmp:
        identity_file = Path(tmp) / "identity.txt"
        secret, _ = generate_identity()
        store_identity(secret, IdentitySource.FILE, vault_id="demo", identity_file=identity_file)
        key = load_identity(IdentitySource.FILE, vault_id="demo", identity_file=identity_file)
        vault = AgeVault(Path(tmp) / "vault.age", key)
        vault.create()
        p = Pseudonymizer(vault, roster)
        print(head("1. Input (stays on this machine; detections highlighted)"))
        print(_highlight_spans(text, p.detect(text), color))
        adapter = MockAdapter()
        answer = safe_llm_call(p, adapter, "Resume el correo y propone el siguiente paso.", text)
        print(head("2. What the model sees"))
        print(_highlight_codes(answer.redacted_input, color))
        print(head("3. Model answer (mock adapter, still pseudonymized)"))
        print(_highlight_codes(answer.model_output, color) + "\n")
        print(head("4. Restored locally, scoped to this request"))
        print(answer.text + "\n")
        raw = vault.path.read_bytes()
        names = [person.display_name for person in roster]
        found = sum(1 for n in names if n.encode("utf-8") in raw)
        mode = oct(vault.path.stat().st_mode & 0o777)
        header = raw.split(b"\n", 1)[0].decode("ascii", "replace")
        print(head("5. Vault on disk"))
        print(f"{vault.path.name}: {len(raw)} bytes, mode {mode}, header {header!r}")
        verdict = _style("0 names in clear text", _GREEN, color) if found == 0 else f"{found} NAMES IN CLEAR"
        print(f"roster names found in the file: {verdict}")
        footer = (
            f"request {answer.request_id[:8]}: validation {'pass' if answer.validation.ok else 'fail'}, "
            f"{answer.usage.input_tokens} tokens in, cost $0.00 (mock)"
        )
        print(_style(footer, _DIM, color))
    return 0


# -- parser ------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser."""
    parser = argparse.ArgumentParser(
        prog="pseudo", description="Pseudonymize personal data before any LLM call."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", help="path to pseudo.toml (default: $PSEUDO_CONFIG or ./pseudo.toml)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create the age identity and an empty vault")
    p_init.add_argument("--identity", choices=["keyring", "file"], help="where to store the identity")
    p_init.set_defaults(func=cmd_init)

    p_roster = sub.add_parser("roster", help="roster management")
    roster_sub = p_roster.add_subparsers(dest="roster_command", required=True)
    p_import = roster_sub.add_parser("import", help="validate a CSV and store it in the vault")
    p_import.add_argument("file")
    p_import.set_defaults(func=cmd_roster_import)

    p_redact = sub.add_parser("redact", help="replace personal data with codes")
    p_redact.add_argument("file", help="input file or - for stdin")
    p_redact.add_argument("--json", action="store_true", help="print JSON with text, request_id and counts")
    p_redact.set_defaults(func=cmd_redact)

    p_restore = sub.add_parser("restore", help="put names back, locally, for one request")
    p_restore.add_argument("file", help="input file or - for stdin")
    p_restore.add_argument("--request", required=True, help="request id printed by redact")
    p_restore.add_argument(
        "--lenient", action="store_true", help="leave out-of-scope codes instead of failing"
    )
    p_restore.set_defaults(func=cmd_restore)

    p_scan = sub.add_parser("scan", help="count personal data per type; exit 1 if any")
    p_scan.add_argument("files", nargs="+", help="files to scan (- for stdin)")
    p_scan.add_argument("--roster", help="roster CSV to use instead of the vault")
    p_scan.set_defaults(func=cmd_scan)

    p_ask = sub.add_parser("ask", help="safe LLM round trip: redact, call, validate, restore")
    p_ask.add_argument("file")
    p_ask.add_argument("--instruction", required=True)
    p_ask.add_argument("--adapter", choices=["mock", "anthropic", "claude-cli"])
    p_ask.add_argument("--live", action="store_true", help="really call the model (default: offline mock)")
    p_ask.add_argument("--schema", help="JSON Schema file for structured output")
    p_ask.add_argument("--no-restore", action="store_true", help="print the pseudonymized answer")
    p_ask.set_defaults(func=cmd_ask)

    p_vault = sub.add_parser("vault", help="vault maintenance")
    vault_sub = p_vault.add_subparsers(dest="vault_command", required=True)
    p_rekey = vault_sub.add_parser("rekey", help="add/remove backup recipients and re-encrypt")
    p_rekey.add_argument("--add-recipient", action="append", metavar="AGE1...")
    p_rekey.add_argument("--remove-recipient", action="append", metavar="AGE1...")
    p_rekey.set_defaults(func=cmd_rekey)

    p_serve = sub.add_parser("serve", help="JSON-lines server for other processes")
    p_serve.add_argument("--stdio", action="store_true", required=True)
    p_serve.add_argument("--roster", help="in-memory mode with this roster (no vault, nothing persisted)")
    p_serve.set_defaults(func=cmd_serve)

    p_demo = sub.add_parser("demo", help="offline walkthrough with fictional data")
    p_demo.set_defaults(func=cmd_demo)
    return parser


_SAFE_ERRORS = (ConfigError, KeyMaterialError, RosterError, VaultError, PseudonymizerError, FileNotFoundError)


def main(argv: list[str] | None = None) -> int:
    """Entry point for the ``pseudo`` script."""
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config)
        return int(args.func(args, cfg))
    except _SAFE_ERRORS as exc:
        message = (
            str(exc)
            if not isinstance(exc, FileNotFoundError)
            else f"file not found: {Path(str(exc.filename)).name}"
        )
        _info("pseudo: error: " + re.sub(r"\s+", " ", message))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""Configuration: a TOML file with strict keys, plus a few environment overrides.

Example ``pseudo.toml``::

    [vault]
    path = "~/.local/share/pseudo/vault.age"
    identity_source = "keyring"          # keyring | file | credential
    identity_file = "~/.config/pseudo/identity.txt"
    recipients_file = "~/.config/pseudo/backup_recipients.txt"
    request_ttl_hours = 24

    [roster]
    path = "roster.csv"                  # optional once imported into the vault

    [llm]
    adapter = "mock"                     # mock | anthropic | claude-cli
    model = "claude-haiku-5-5"
    max_tokens = 1024

Unknown keys are an error: a typo such as ``identiy_source`` must not silently
fall back to a default. Secrets are never read from this file.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from pseudonymizer.vault.keys import IdentitySource

__all__ = ["Config", "ConfigError", "LLMConfig", "VaultConfig", "load_config"]

DEFAULT_CONFIG_PATH = "pseudo.toml"


class ConfigError(ValueError):
    """Invalid configuration file or environment override."""


def _path(value: str | Path | None) -> Path | None:
    return None if value in (None, "") else Path(str(value)).expanduser()


@dataclass(frozen=True, slots=True)
class VaultConfig:
    """Where the vault lives and how its identity is loaded."""

    path: Path = field(default_factory=lambda: Path("~/.local/share/pseudo/vault.age").expanduser())
    identity_source: IdentitySource = IdentitySource.KEYRING
    identity_file: Path | None = field(
        default_factory=lambda: Path("~/.config/pseudo/identity.txt").expanduser()
    )
    credential_name: str = "pseudo-identity"
    recipients_file: Path | None = None
    request_ttl_hours: float = 24.0

    @property
    def vault_id(self) -> str:
        """Keyring account name; one identity per vault path."""
        return str(self.path.resolve())


@dataclass(frozen=True, slots=True)
class LLMConfig:
    """Adapter settings. The model id lives here, never hard-coded in adapters."""

    adapter: str = "mock"
    model: str = "claude-haiku-5-5"
    max_tokens: int = 1024
    timeout_s: float = 60.0
    max_budget_usd: float = 0.05
    claude_binary: str = "claude"
    input_usd_per_mtok: float | None = None
    output_usd_per_mtok: float | None = None
    max_output_chars: int = 20_000


@dataclass(frozen=True, slots=True)
class Config:
    """Top-level configuration."""

    vault: VaultConfig = field(default_factory=VaultConfig)
    roster_path: Path | None = None
    llm: LLMConfig = field(default_factory=LLMConfig)


_ADAPTERS = {"mock", "anthropic", "claude-cli"}


def _build(cls: type[Any], section: str, raw: dict[str, Any]) -> Any:
    allowed = {f.name for f in fields(cls)}
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise ConfigError(f"[{section}] unknown keys: {', '.join(unknown)}")
    return cls(**raw)


def _parse(raw: dict[str, Any]) -> Config:
    unknown = sorted(set(raw) - {"vault", "roster", "llm"})
    if unknown:
        raise ConfigError(f"unknown sections: {', '.join(unknown)}")
    vault_raw = dict(raw.get("vault", {}))
    for key in ("path", "identity_file", "recipients_file"):
        if key in vault_raw:
            vault_raw[key] = _path(vault_raw[key])
    if "identity_source" in vault_raw:
        try:
            vault_raw["identity_source"] = IdentitySource(vault_raw["identity_source"])
        except ValueError:
            raise ConfigError("[vault] identity_source must be keyring, file or credential") from None
    roster_raw = dict(raw.get("roster", {}))
    if set(roster_raw) - {"path"}:
        raise ConfigError("[roster] only accepts 'path'")
    llm = _build(LLMConfig, "llm", dict(raw.get("llm", {})))
    if llm.adapter not in _ADAPTERS:
        raise ConfigError(f"[llm] adapter must be one of: {', '.join(sorted(_ADAPTERS))}")
    if llm.max_tokens <= 0 or llm.max_tokens > 8192:
        raise ConfigError("[llm] max_tokens must be between 1 and 8192")
    return Config(
        vault=_build(VaultConfig, "vault", vault_raw),
        roster_path=_path(roster_raw.get("path")),
        llm=llm,
    )


def apply_env(config: Config, env: dict[str, str] | None = None) -> Config:
    """Apply ``PSEUDO_VAULT``, ``PSEUDO_IDENTITY_SOURCE`` and ``PSEUDO_ADAPTER``."""
    env = dict(os.environ) if env is None else env
    vault = config.vault
    if env.get("PSEUDO_VAULT"):
        vault = replace(vault, path=Path(env["PSEUDO_VAULT"]).expanduser())
    if env.get("PSEUDO_IDENTITY_SOURCE"):
        try:
            vault = replace(vault, identity_source=IdentitySource(env["PSEUDO_IDENTITY_SOURCE"]))
        except ValueError:
            raise ConfigError("PSEUDO_IDENTITY_SOURCE must be keyring, file or credential") from None
    if env.get("PSEUDO_IDENTITY_FILE"):
        vault = replace(vault, identity_file=Path(env["PSEUDO_IDENTITY_FILE"]).expanduser())
    llm = config.llm
    if env.get("PSEUDO_ADAPTER"):
        if env["PSEUDO_ADAPTER"] not in _ADAPTERS:
            raise ConfigError("PSEUDO_ADAPTER must be mock, anthropic or claude-cli")
        llm = replace(llm, adapter=env["PSEUDO_ADAPTER"])
    return replace(config, vault=vault, llm=llm)


def load_config(path: Path | str | None = None, env: dict[str, str] | None = None) -> Config:
    """Load ``path`` (or ``$PSEUDO_CONFIG``, or ``./pseudo.toml`` if present)."""
    env_map = dict(os.environ) if env is None else env
    candidate = path or env_map.get("PSEUDO_CONFIG")
    if candidate is None and Path(DEFAULT_CONFIG_PATH).exists():
        candidate = DEFAULT_CONFIG_PATH
    if candidate is None:
        return apply_env(Config(), env_map)
    try:
        raw = tomllib.loads(Path(candidate).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {Path(candidate).name}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML: {exc}") from None
    return apply_env(_parse(raw), env_map)

from __future__ import annotations

from pathlib import Path

import pytest

from pseudonymizer.config import ConfigError, apply_env, load_config
from pseudonymizer.vault.keys import IdentitySource


def write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "pseudo.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    cfg = load_config(env={})
    assert cfg.llm.adapter == "mock"
    assert cfg.llm.model == "claude-haiku-5-5"
    assert cfg.vault.identity_source is IdentitySource.KEYRING


def test_full_file(tmp_path: Path) -> None:
    cfg = load_config(
        write(
            tmp_path,
            '[vault]\npath = "~/v.age"\nidentity_source = "credential"\nrequest_ttl_hours = 2\n'
            '[roster]\npath = "r.csv"\n[llm]\nadapter = "claude-cli"\nmodel = "claude-opus-5-5"\n',
        ),
        env={},
    )
    assert cfg.vault.identity_source is IdentitySource.CREDENTIAL
    assert cfg.vault.path.name == "v.age"
    assert cfg.roster_path == Path("r.csv")
    assert cfg.llm.model == "claude-opus-5-5"


@pytest.mark.parametrize(
    ("body", "match"),
    [
        ('[vault]\nidentiy_source = "file"\n', "unknown keys"),
        ('[vualt]\npath = "x"\n', "unknown sections"),
        ('[vault]\nidentity_source = "env"\n', "identity_source"),
        ('[llm]\nadapter = "openai"\n', "adapter"),
        ("[llm]\nmax_tokens = 100000\n", "max_tokens"),
        ('[roster]\nfile = "x"\n', "only accepts"),
        ("not toml [", "invalid TOML"),
    ],
)
def test_strict_errors(tmp_path: Path, body: str, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        load_config(write(tmp_path, body), env={})


def test_env_overrides(tmp_path: Path) -> None:
    cfg = load_config(
        write(tmp_path, ""),
        env={"PSEUDO_VAULT": "/tmp/x.age", "PSEUDO_ADAPTER": "anthropic", "PSEUDO_IDENTITY_SOURCE": "file"},
    )
    assert cfg.vault.path == Path("/tmp/x.age")
    assert cfg.llm.adapter == "anthropic"
    with pytest.raises(ConfigError):
        apply_env(cfg, {"PSEUDO_ADAPTER": "x"})
    with pytest.raises(ConfigError):
        apply_env(cfg, {"PSEUDO_IDENTITY_SOURCE": "x"})
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.toml", env={})

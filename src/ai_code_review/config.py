"""Settings read from environment variables. Every value except the API key has a default."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_IGNORE = (
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "*.min.js",
    "*.map",
)


class ConfigError(Exception):
    """A required setting is missing or invalid."""


def text(env: Mapping[str, str], key: str, default: str = "") -> str:
    """Return the stripped value of `key`, treating an empty value as unset."""
    value = (env.get(key) or "").strip()
    return value or default


def _positive_int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = text(env, key)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{key} must be an integer, got {raw!r}") from None
    if value < 1:
        raise ConfigError(f"{key} must be at least 1, got {value}")
    return value


def _extra_rules(env: Mapping[str, str]) -> str:
    parts = [text(env, "AI_REVIEW_EXTRA_RULES")]
    rules_file = text(env, "AI_REVIEW_RULES_FILE")
    if rules_file:
        path = Path(rules_file)
        if not path.is_file():
            raise ConfigError(f"AI_REVIEW_RULES_FILE does not exist: {rules_file}")
        parts.append(path.read_text(encoding="utf-8").strip())
    return "\n\n".join(p for p in parts if p)


@dataclass(frozen=True)
class Config:
    api_key: str
    model: str
    per_file_cap: int
    batch_budget: int
    max_batches: int
    max_tokens: int
    ignore: tuple[str, ...]
    extra_rules: str

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Config":
        api_key = text(env, "ANTHROPIC_API_KEY")
        if not api_key:
            raise ConfigError("ANTHROPIC_API_KEY is not set")
        extra_ignore = tuple(
            p.strip() for p in text(env, "AI_REVIEW_IGNORE").split(",") if p.strip()
        )
        return cls(
            api_key=api_key,
            model=text(env, "AI_REVIEW_MODEL", DEFAULT_MODEL),
            per_file_cap=_positive_int(env, "AI_REVIEW_PER_FILE_CHAR_CAP", 6000),
            batch_budget=_positive_int(env, "AI_REVIEW_BATCH_CHAR_BUDGET", 12000),
            max_batches=_positive_int(env, "AI_REVIEW_MAX_BATCHES", 6),
            max_tokens=_positive_int(env, "AI_REVIEW_MAX_TOKENS", 1200),
            ignore=DEFAULT_IGNORE + extra_ignore,
            extra_rules=_extra_rules(env),
        )

"""Turn a list of file diffs into size-capped batches, one Claude request each."""

from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Sequence

TRUNCATION_NOTE = "\n... [file truncated]\n```"


@dataclass(frozen=True)
class FileDiff:
    """One changed file. `diff` is the unified diff body, starting at the first `@@` hunk."""

    path: str
    diff: str


def is_ignored(path: str, patterns: Sequence[str]) -> bool:
    """Match each pattern against the full path and against the file name."""
    name = path.rsplit("/", 1)[-1]
    return any(fnmatchcase(path, p) or fnmatchcase(name, p) for p in patterns)


def build_block(entry: FileDiff, patterns: Sequence[str], per_file_cap: int) -> str | None:
    """Return the review block for one file, or None when the file should not be sent."""
    if is_ignored(entry.path, patterns):
        return None

    lines = entry.diff.splitlines()
    if not any(line.startswith(("+", "-")) for line in lines):
        return None

    block = f"\n### {entry.path}\n```diff\n" + "\n".join(lines) + "\n```"
    if len(block) <= per_file_cap:
        return block

    cut = block.rfind("\n", 0, per_file_cap)
    if cut == -1:
        cut = per_file_cap
    return block[:cut] + TRUNCATION_NOTE


def make_batches(
    blocks: Sequence[tuple[str, str]], budget: int, max_batches: int
) -> tuple[list[str], list[str]]:
    """Pack (path, block) pairs in order into batches of at most `budget` characters.

    Returns the batches and the paths dropped once `max_batches` is reached.
    A block larger than `budget` still gets a batch of its own.
    """
    batches: list[str] = []
    current: list[str] = []
    current_len = 0

    for index, (_, block) in enumerate(blocks):
        if current and current_len + len(block) > budget:
            batches.append("\n".join(current))
            current, current_len = [], 0
            if len(batches) >= max_batches:
                return batches, [path for path, _ in blocks[index:]]
        current.append(block)
        current_len += len(block)

    if current:
        batches.append("\n".join(current))
    return batches, []

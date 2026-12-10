"""Prompt construction, the Claude call with retries, and the final comment text."""

from __future__ import annotations

import time
from typing import Callable, Sequence

import anthropic

from .config import Config

MARKER = "<!-- ai-code-review -->"
ATTEMPTS = 3
RETRY_DELAY_SECONDS = 3

BASE_SYSTEM_PROMPT = """You are a senior engineer doing a focused, high-precision code review. Catch REAL bugs
introduced by this change. Do not critique style or flag pre-existing patterns.

Rules:
1. Only flag issues you are HIGHLY CONFIDENT are genuine bugs or security risks. Prefer false
   negatives over false positives.
2. You see a diff, not the full file. Never assume something is missing just because it is absent
   from the diff; it may exist elsewhere. If context is insufficient to be certain, do not flag it.
3. Only comment on new issues introduced by added (+) lines, not unchanged context.
4. Trust intentional-looking patterns (mixins, inheritance, a comment explaining a decision) unless
   there is a clear concrete bug.

Only flag:
- Definite bugs (logic errors, off-by-one, wrong conditions, missing null checks on nullable values)
- Security vulnerabilities (injection, XSS, broken auth, secrets in code, missing permission checks)
- Data integrity issues (unvalidated input reaching storage, silent truncation, missing required fields)
- Concrete, demonstrable framework misuse that is visible in the diff

Do NOT flag:
- Things that might be missing but are not visible in the diff
- Style or naming issues
- "Consider adding X" unless X is critical for correctness or security
- Anything under 90% confidence
"""

USER_PROMPT = """Title: {title}

Description:
{description}

Diff (unified format; context lines show surrounding code that was NOT changed):

{diff}

Review the changes above. Identify only real issues introduced by this change.

Respond in this exact format:

### Summary
One or two sentences describing what this change does.

### Issues
List only confirmed issues. Use:
- 🔴 **Critical**: must fix before merge (bug or security vulnerability)
- 🟡 **Warning**: should fix, notable risk
- 🔵 **Suggestion**: optional improvement (use sparingly, only for concrete correctness gains)

If there are no issues, write: _No issues found._

### Verdict
One of: **Approve** / **Approve with suggestions** / **Request changes**
"""


class ReviewError(Exception):
    """The Claude request failed after all retries."""


def build_system_prompt(extra_rules: str) -> str:
    if not extra_rules:
        return BASE_SYSTEM_PROMPT
    return f"{BASE_SYSTEM_PROMPT}\nProject-specific rules:\n{extra_rules}\n"


def build_user_prompt(title: str, description: str, diff: str) -> str:
    return USER_PROMPT.format(
        title=title,
        description=description.strip() or "(no description provided)",
        diff=diff,
    )


def review_batch(
    client: anthropic.Anthropic,
    config: Config,
    system: str,
    prompt: str,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Send one batch. Retry rate limits, server errors, and connection errors only."""
    last_error: Exception | None = None
    for attempt in range(ATTEMPTS):
        try:
            response = client.messages.create(
                model=config.model,
                max_tokens=config.max_tokens,
                thinking={"type": "disabled"},
                system=system,
                messages=[{"role": "user", "content": prompt}],
            )
            return "".join(getattr(block, "text", "") for block in response.content)
        except anthropic.APIStatusError as error:
            last_error = error
            print(f"Claude error (attempt {attempt + 1}): {error}")
            if not (error.status_code == 429 or error.status_code >= 500):
                break
        except anthropic.APIConnectionError as error:
            last_error = error
            print(f"Claude error (attempt {attempt + 1}): {error}")
        if attempt < ATTEMPTS - 1:
            sleep(RETRY_DELAY_SECONDS)
    raise ReviewError(f"Claude request failed: {last_error}")


def format_comment(parts: Sequence[str], model: str, omitted: Sequence[str]) -> str:
    """One comment holding every part, tagged with MARKER so reruns skip it."""
    lines = [MARKER, "## 🤖 AI Code Review", ""]
    for number, part in enumerate(parts, start=1):
        if len(parts) > 1:
            lines += [f"**Part {number}/{len(parts)}**", ""]
        lines += [part.strip(), ""]
    if omitted:
        names = ", ".join(f"`{path}`" for path in omitted)
        lines += [f"_Not reviewed (diff too large): {names}_", ""]
    lines += ["---", f"_AI generated review ({model})_"]
    return "\n".join(lines)

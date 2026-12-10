"""Entry point: detect the platform, review the diff in batches, post one comment."""

from __future__ import annotations

import os
import time
from typing import Callable, Mapping

import anthropic
import requests

from .config import Config, ConfigError
from .diffs import build_block, make_batches
from .providers import NotApplicable, Provider, create_provider
from .review import (
    MARKER,
    ReviewError,
    build_system_prompt,
    build_user_prompt,
    format_comment,
    review_batch,
)


def main(
    env: Mapping[str, str] | None = None,
    provider: Provider | None = None,
    client: anthropic.Anthropic | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Return 0 on success or when there is nothing to do, 1 on a failed review, 2 on bad config."""
    env = os.environ if env is None else env
    try:
        provider = provider or create_provider(env)
        if provider.has_review(MARKER):
            print("AI review already exists.")
            return 0

        config = Config.from_env(env)
        pull = provider.pull_info()

        blocks = []
        for entry in provider.diffs():
            block = build_block(entry, config.ignore, config.per_file_cap)
            if block is not None:
                blocks.append((entry.path, block))

        batches, omitted = make_batches(blocks, config.batch_budget, config.max_batches)
        if not batches:
            print("No relevant code changes.")
            return 0

        client = client or anthropic.Anthropic(api_key=config.api_key)
        system = build_system_prompt(config.extra_rules)
        parts = []
        for number, batch in enumerate(batches, start=1):
            print(f"Sending batch {number}/{len(batches)} to {config.model}...")
            prompt = build_user_prompt(pull.title, pull.description, batch)
            parts.append(review_batch(client, config, system, prompt, sleep))

        provider.post(format_comment(parts, config.model, omitted))
        print("Review posted.")
        return 0
    except NotApplicable as note:
        print(note)
        return 0
    except ConfigError as error:
        print(f"Configuration error: {error}")
        return 2
    except (ReviewError, requests.RequestException) as error:
        print(f"AI review failed: {error}")
        return 1

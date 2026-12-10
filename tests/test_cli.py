import anthropic
import httpx
import pytest

from ai_code_review.cli import main
from ai_code_review.config import Config, ConfigError
from ai_code_review.diffs import FileDiff
from ai_code_review.providers import PullInfo
from ai_code_review.review import MARKER, build_system_prompt

ENV = {"ANTHROPIC_API_KEY": "sk-test"}
PATCH = "@@ -1 +1 @@\n-old\n+new"


class FakeProvider:
    def __init__(self, diffs, reviewed=False):
        self._diffs = diffs
        self._reviewed = reviewed
        self.posted = []

    def pull_info(self):
        return PullInfo("Add feature", "")

    def diffs(self):
        return self._diffs

    def has_review(self, marker):
        return self._reviewed

    def post(self, body):
        self.posted.append(body)


class Block:
    type = "text"

    def __init__(self, text):
        self.text = text


class FakeClient:
    """Plays back one outcome per call: a string is a reply, an exception is raised."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return type("Response", (), {"content": [Block(outcome)]})()


def api_error(cls, status):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("boom", response=httpx.Response(status, request=request), body=None)


def run(provider, client, env=ENV):
    sleeps = []
    code = main(env=env, provider=provider, client=client, sleep=sleeps.append)
    return code, sleeps


def test_a_small_pr_posts_one_marked_comment_with_the_model_and_the_review():
    provider = FakeProvider([FileDiff("a.py", PATCH)])
    client = FakeClient(["### Summary\nAdds a thing.\n\n### Verdict\n**Approve**"])
    code, _ = run(provider, client)
    assert code == 0
    assert len(provider.posted) == 1
    body = provider.posted[0]
    assert body.startswith(MARKER)
    assert "Adds a thing." in body
    assert "Part 1" not in body
    assert Config.from_env(ENV).model in body
    call = client.calls[0]
    assert call["thinking"] == {"type": "disabled"}
    assert "### a.py" in call["messages"][0]["content"]
    assert "Add feature" in call["messages"][0]["content"]


def test_a_large_pr_is_sent_in_batches_but_posted_as_one_comment():
    env = dict(ENV, AI_REVIEW_BATCH_CHAR_BUDGET="60", AI_REVIEW_PER_FILE_CHAR_CAP="100")
    provider = FakeProvider([FileDiff(f"f{i}.py", PATCH) for i in range(3)])
    client = FakeClient(["review one", "review two", "review three"])
    code, _ = run(provider, client, env)
    assert code == 0
    assert len(client.calls) == 3
    assert len(provider.posted) == 1
    for label in ("Part 1/3", "Part 2/3", "Part 3/3"):
        assert label in provider.posted[0]


def test_files_over_the_batch_cap_are_listed_in_the_comment():
    env = dict(
        ENV,
        AI_REVIEW_BATCH_CHAR_BUDGET="60",
        AI_REVIEW_PER_FILE_CHAR_CAP="100",
        AI_REVIEW_MAX_BATCHES="1",
    )
    provider = FakeProvider([FileDiff("a.py", PATCH), FileDiff("b.py", PATCH)])
    client = FakeClient(["ok"])
    run(provider, client, env)
    assert "`b.py`" in provider.posted[0]
    assert "`a.py`" not in provider.posted[0].split("Not reviewed")[-1]


def test_an_existing_review_skips_everything():
    provider = FakeProvider([FileDiff("a.py", PATCH)], reviewed=True)
    client = FakeClient([])
    assert run(provider, client) == (0, [])
    assert client.calls == []
    assert provider.posted == []


def test_only_ignored_files_means_no_claude_call_and_no_comment():
    provider = FakeProvider([FileDiff("package-lock.json", PATCH)])
    client = FakeClient([])
    assert run(provider, client)[0] == 0
    assert client.calls == [] and provider.posted == []


def test_rate_limit_is_retried_then_succeeds():
    provider = FakeProvider([FileDiff("a.py", PATCH)])
    client = FakeClient([api_error(anthropic.RateLimitError, 429), "fine"])
    code, sleeps = run(provider, client)
    assert code == 0
    assert sleeps == [3]
    assert len(client.calls) == 2
    assert "fine" in provider.posted[0]


def test_a_bad_request_is_not_retried_and_nothing_is_posted():
    provider = FakeProvider([FileDiff("a.py", PATCH)])
    client = FakeClient([api_error(anthropic.BadRequestError, 400)])
    code, sleeps = run(provider, client)
    assert code == 1
    assert len(client.calls) == 1 and sleeps == []
    assert provider.posted == []


def test_after_three_failures_nothing_is_posted_so_a_rerun_can_try_again():
    provider = FakeProvider([FileDiff("a.py", PATCH)])
    client = FakeClient([api_error(anthropic.InternalServerError, 500)] * 3)
    code, sleeps = run(provider, client)
    assert code == 1
    assert len(client.calls) == 3 and sleeps == [3, 3]
    assert provider.posted == []


def test_missing_api_key_is_exit_code_two():
    provider = FakeProvider([FileDiff("a.py", PATCH)])
    assert run(provider, FakeClient([]), env={})[0] == 2


def test_extra_rules_reach_the_system_prompt(tmp_path):
    rules = tmp_path / "rules.md"
    rules.write_text("Never allow raw SQL.")
    config = Config.from_env(dict(ENV, AI_REVIEW_EXTRA_RULES="Check tenant scoping.", AI_REVIEW_RULES_FILE=str(rules)))
    prompt = build_system_prompt(config.extra_rules)
    assert "Check tenant scoping." in prompt and "Never allow raw SQL." in prompt


def test_missing_rules_file_is_a_config_error():
    with pytest.raises(ConfigError):
        Config.from_env(dict(ENV, AI_REVIEW_RULES_FILE="/nope/rules.md"))


def test_non_integer_limit_is_a_config_error():
    with pytest.raises(ConfigError, match="AI_REVIEW_MAX_BATCHES"):
        Config.from_env(dict(ENV, AI_REVIEW_MAX_BATCHES="many"))


def test_empty_env_values_fall_back_to_defaults():
    config = Config.from_env(dict(ENV, AI_REVIEW_MODEL="", AI_REVIEW_MAX_BATCHES=""))
    assert config.model and config.max_batches == 6

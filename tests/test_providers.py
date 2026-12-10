import json

import pytest

from ai_code_review.config import ConfigError
from ai_code_review.providers import GitHub, GitLab, NotApplicable, create_provider, detect_platform


class FakeResponse:
    def __init__(self, payload, headers=None):
        self._payload = payload
        self.headers = headers or {}

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.headers = {}
        self.responses = list(responses)
        self.gets = []
        self.posts = []

    def get(self, url, params=None, timeout=None):
        self.gets.append((url, params))
        return self.responses.pop(0)

    def post(self, url, json=None, timeout=None):
        self.posts.append((url, json))
        return FakeResponse({})


GITLAB_ENV = {
    "CI_API_V4_URL": "https://git.example.com/api/v4",
    "CI_PROJECT_ID": "7",
    "CI_MERGE_REQUEST_IID": "42",
    "GITLAB_REVIEW_TOKEN": "glpat-secret",
}


def test_gitlab_follows_every_page_of_diffs():
    session = FakeSession(
        [
            FakeResponse([{"new_path": "a.py", "diff": "@@\n+1"}], {"X-Next-Page": "2"}),
            FakeResponse([{"new_path": "b.py", "diff": "@@\n+2"}], {"X-Next-Page": ""}),
        ]
    )
    diffs = GitLab.from_env(GITLAB_ENV, session).diffs()
    assert [d.path for d in diffs] == ["a.py", "b.py"]
    assert [params["page"] for _, params in session.gets] == ["1", "2"]
    assert session.gets[0][0] == "https://git.example.com/api/v4/projects/7/merge_requests/42/diffs"


def test_gitlab_sends_the_token_and_posts_to_the_notes_endpoint():
    session = FakeSession([])
    provider = GitLab.from_env(GITLAB_ENV, session)
    provider.post("hello")
    assert session.headers["PRIVATE-TOKEN"] == "glpat-secret"
    assert session.posts == [
        ("https://git.example.com/api/v4/projects/7/merge_requests/42/notes", {"body": "hello"})
    ]


def test_gitlab_finds_the_marker_on_a_later_page_of_notes():
    session = FakeSession(
        [
            FakeResponse([{"body": "lgtm"}], {"X-Next-Page": "2"}),
            FakeResponse([{"body": "<!-- ai-code-review -->\nreview"}], {}),
        ]
    )
    assert GitLab.from_env(GITLAB_ENV, session).has_review("<!-- ai-code-review -->")


def test_gitlab_outside_a_merge_request_is_not_applicable():
    env = {k: v for k, v in GITLAB_ENV.items() if k != "CI_MERGE_REQUEST_IID"}
    with pytest.raises(NotApplicable):
        GitLab.from_env(env)


def test_gitlab_missing_token_is_a_config_error():
    env = {k: v for k, v in GITLAB_ENV.items() if k != "GITLAB_REVIEW_TOKEN"}
    with pytest.raises(ConfigError, match="GITLAB_REVIEW_TOKEN"):
        GitLab.from_env(env)


def github_env(tmp_path, event):
    path = tmp_path / "event.json"
    path.write_text(json.dumps(event))
    return {
        "GITHUB_EVENT_PATH": str(path),
        "GITHUB_REPOSITORY": "acme/shop",
        "GITHUB_TOKEN": "ghs_secret",
    }


def test_github_reads_the_pr_number_and_pages_through_files(tmp_path):
    env = github_env(tmp_path, {"pull_request": {"number": 9}})
    full_page = [{"filename": f"f{i}.py", "patch": "@@\n+x"} for i in range(100)]
    session = FakeSession([FakeResponse(full_page), FakeResponse([{"filename": "last.py"}])])
    diffs = GitHub.from_env(env, session).diffs()
    assert len(diffs) == 101
    assert diffs[-1].path == "last.py"
    assert diffs[-1].diff == ""
    assert session.gets[0][0] == "https://api.github.com/repos/acme/shop/pulls/9/files"
    assert session.headers["Authorization"] == "Bearer ghs_secret"


def test_github_posts_an_issue_comment(tmp_path):
    env = github_env(tmp_path, {"pull_request": {"number": 9}})
    session = FakeSession([])
    GitHub.from_env(env, session).post("hello")
    assert session.posts == [("https://api.github.com/repos/acme/shop/issues/9/comments", {"body": "hello"})]


def test_github_event_without_a_pull_request_is_not_applicable(tmp_path):
    with pytest.raises(NotApplicable):
        GitHub.from_env(github_env(tmp_path, {"ref": "refs/heads/main"}))


def test_github_enterprise_api_url_is_honoured(tmp_path):
    env = github_env(tmp_path, {"pull_request": {"number": 1}})
    env["GITHUB_API_URL"] = "https://ghe.example.com/api/v3"
    session = FakeSession([FakeResponse({"title": "t", "body": None})])
    info = GitHub.from_env(env, session).pull_info()
    assert info.description == ""
    assert session.gets[0][0] == "https://ghe.example.com/api/v3/repos/acme/shop/pulls/1"


def test_platform_detection():
    assert detect_platform({"GITHUB_ACTIONS": "true"}) == "github"
    assert detect_platform({"GITLAB_CI": "true"}) == "gitlab"
    assert detect_platform({"GITLAB_CI": "true", "AI_REVIEW_PLATFORM": "github"}) == "github"
    with pytest.raises(ConfigError):
        detect_platform({})
    with pytest.raises(ConfigError):
        detect_platform({"AI_REVIEW_PLATFORM": "bitbucket"})


def test_create_provider_picks_the_matching_class():
    env = dict(GITLAB_ENV, GITLAB_CI="true")
    assert isinstance(create_provider(env), GitLab)

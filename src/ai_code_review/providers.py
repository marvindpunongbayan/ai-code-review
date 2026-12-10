"""GitLab and GitHub adapters. Each exposes the same four calls."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Mapping, Protocol

import requests

from .config import ConfigError, text
from .diffs import FileDiff

TIMEOUT_SECONDS = 30
PAGE_SIZE = 100


class NotApplicable(Exception):
    """The job ran outside a merge request or pull request. Nothing to review."""


@dataclass(frozen=True)
class PullInfo:
    title: str
    description: str


class Provider(Protocol):
    def pull_info(self) -> PullInfo: ...

    def diffs(self) -> list[FileDiff]: ...

    def has_review(self, marker: str) -> bool: ...

    def post(self, body: str) -> None: ...


def _required(env: Mapping[str, str], key: str) -> str:
    value = text(env, key)
    if not value:
        raise ConfigError(f"{key} is not set")
    return value


class GitLab:
    def __init__(self, api_url: str, project_id: str, mr_iid: str, token: str, session=None):
        self._base = f"{api_url.rstrip('/')}/projects/{project_id}/merge_requests/{mr_iid}"
        self._session = session or requests.Session()
        self._session.headers.update({"PRIVATE-TOKEN": token})

    @classmethod
    def from_env(cls, env: Mapping[str, str], session=None) -> "GitLab":
        mr_iid = text(env, "CI_MERGE_REQUEST_IID")
        if not mr_iid:
            raise NotApplicable("Not a merge request pipeline.")
        return cls(
            api_url=_required(env, "CI_API_V4_URL"),
            project_id=_required(env, "CI_PROJECT_ID"),
            mr_iid=mr_iid,
            token=_required(env, "GITLAB_REVIEW_TOKEN"),
            session=session,
        )

    def _get(self, suffix: str = "", params: dict | None = None):
        response = self._session.get(
            f"{self._base}{suffix}", params=params, timeout=TIMEOUT_SECONDS
        )
        response.raise_for_status()
        return response

    def _get_all(self, suffix: str) -> list[dict]:
        items: list[dict] = []
        page = "1"
        while page:
            response = self._get(suffix, {"per_page": PAGE_SIZE, "page": page})
            items.extend(response.json())
            page = response.headers.get("X-Next-Page", "")
        return items

    def pull_info(self) -> PullInfo:
        data = self._get().json()
        return PullInfo(data.get("title") or "", data.get("description") or "")

    def diffs(self) -> list[FileDiff]:
        return [
            FileDiff(item["new_path"], item.get("diff") or "")
            for item in self._get_all("/diffs")
        ]

    def has_review(self, marker: str) -> bool:
        return any(marker in (note.get("body") or "") for note in self._get_all("/notes"))

    def post(self, body: str) -> None:
        response = self._session.post(
            f"{self._base}/notes", json={"body": body}, timeout=TIMEOUT_SECONDS
        )
        response.raise_for_status()


class GitHub:
    def __init__(self, api_url: str, repository: str, number: int, token: str, session=None):
        self._pull = f"{api_url.rstrip('/')}/repos/{repository}/pulls/{number}"
        self._issue = f"{api_url.rstrip('/')}/repos/{repository}/issues/{number}"
        self._session = session or requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )

    @classmethod
    def from_env(cls, env: Mapping[str, str], session=None) -> "GitHub":
        with open(_required(env, "GITHUB_EVENT_PATH"), encoding="utf-8") as handle:
            event = json.load(handle)
        pull_request = event.get("pull_request")
        if not pull_request:
            raise NotApplicable("Not a pull request event.")
        return cls(
            api_url=text(env, "GITHUB_API_URL", "https://api.github.com"),
            repository=_required(env, "GITHUB_REPOSITORY"),
            number=pull_request["number"],
            token=_required(env, "GITHUB_TOKEN"),
            session=session,
        )

    def _get(self, url: str, params: dict | None = None):
        response = self._session.get(url, params=params, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()

    def _get_all(self, url: str) -> list[dict]:
        items: list[dict] = []
        page = 1
        while True:
            batch = self._get(url, {"per_page": PAGE_SIZE, "page": page})
            items.extend(batch)
            if len(batch) < PAGE_SIZE:
                return items
            page += 1

    def pull_info(self) -> PullInfo:
        data = self._get(self._pull)
        return PullInfo(data.get("title") or "", data.get("body") or "")

    def diffs(self) -> list[FileDiff]:
        return [
            FileDiff(item["filename"], item.get("patch") or "")
            for item in self._get_all(f"{self._pull}/files")
        ]

    def has_review(self, marker: str) -> bool:
        comments = self._get_all(f"{self._issue}/comments")
        return any(marker in (comment.get("body") or "") for comment in comments)

    def post(self, body: str) -> None:
        response = self._session.post(
            f"{self._issue}/comments", json={"body": body}, timeout=TIMEOUT_SECONDS
        )
        response.raise_for_status()


def detect_platform(env: Mapping[str, str]) -> str:
    forced = text(env, "AI_REVIEW_PLATFORM").lower()
    if forced in ("gitlab", "github"):
        return forced
    if forced:
        raise ConfigError(f"AI_REVIEW_PLATFORM must be 'gitlab' or 'github', got {forced!r}")
    if env.get("GITHUB_ACTIONS") == "true":
        return "github"
    if env.get("GITLAB_CI") == "true":
        return "gitlab"
    raise ConfigError("Could not detect GitLab CI or GitHub Actions. Set AI_REVIEW_PLATFORM.")


def create_provider(env: Mapping[str, str]) -> Provider:
    if detect_platform(env) == "github":
        return GitHub.from_env(env)
    return GitLab.from_env(env)

# AI Code Review

Claude reviews every merge request (GitLab) or pull request (GitHub) and posts **one comment** with a summary, any confirmed issues, and a verdict.

It is tuned for precision. It only flags bugs, security problems, and data-integrity issues it is highly confident about, and it never comments on style.

- **Advisory only.** It never blocks a merge.
- **Reviews once** per merge request or pull request. Reruns skip it.
- **Cost is capped.** The diff is filtered, split into batches, and limited. See [Cost controls](#cost-controls).
- **Two platforms.** GitLab CI and GitHub Actions, from the same code.

| You use | Start here |
|---|---|
| GitLab CI | [Set up on GitLab CI](#set-up-on-gitlab-ci) |
| GitHub Actions | [Set up on GitHub Actions](#set-up-on-github-actions) |

## Before you start

You need an **Anthropic API key**. Create one in the [Anthropic Console](https://console.anthropic.com/) and keep it handy. Both setups below store it as a secret. Never commit it to your repository.

Both setups install a released version of this tool. The examples use `v0.1.0`. Replace it with the latest tag listed under this repository's tags. Pinning a tag means a new release never changes your pipeline by surprise.

---

## Set up on GitLab CI

Three steps: create a token, add two CI variables, add the job.

### 1. Create a GitLab access token

The review is posted by a token, so the comment appears under that token's name.

1. In your project, open **Settings > Access tokens**.
2. Create a token with the **`api`** scope. Give it a role that is allowed to comment on merge requests.
3. Copy the token. GitLab shows it only once.

### 2. Add two CI variables

In your project, open **Settings > CI/CD > Variables** and add both. Turn on **Mask variable** for each.

| Variable | Value |
|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic API key |
| `GITLAB_REVIEW_TOKEN` | The access token from step 1 |

### 3. Add the job to `.gitlab-ci.yml`

```yaml
include:
  - remote: https://raw.githubusercontent.com/marvindpunongbayan/ai-code-review/v0.1.0/gitlab/ai-code-review.gitlab-ci.yml

variables:
  AI_REVIEW_REF: v0.1.0
```

Keep both `v0.1.0` values the same.

Open a merge request. The `ai-code-review` job runs and posts its comment.

> **Your pipelines must run for merge requests.** The job only runs on `merge_request_event` pipelines. If your project only runs branch pipelines, add merge request pipelines to your workflow rules first.

#### Alternative: no `include`

If your GitLab server cannot fetch files from the internet, copy the job into your own `.gitlab-ci.yml` instead. It does the same thing:

```yaml
ai-code-review:
  stage: test
  image: python:3.12-alpine
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
  allow_failure: true
  script:
    - pip install --no-cache-dir "ai-code-review @ https://github.com/marvindpunongbayan/ai-code-review/archive/v0.1.0.tar.gz"
    - ai-code-review
```

#### Optional: run it after your other jobs

The job runs in the `test` stage by default. To run it later, and only after other jobs pass, override it in your own file:

```yaml
ai-code-review:
  stage: review          # a stage you have defined
  needs: [test, lint]    # your own job names
```

---

## Set up on GitHub Actions

Two steps: add a secret, add a workflow.

### 1. Add the secret

In your repository, open **Settings > Secrets and variables > Actions > New repository secret**.

| Secret | Value |
|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic API key |

No other token is needed. The workflow uses the built-in `GITHUB_TOKEN`.

### 2. Add `.github/workflows/ai-code-review.yml`

```yaml
name: AI Code Review

on:
  pull_request:
    types: [opened, ready_for_review]

permissions:
  contents: read
  pull-requests: write

jobs:
  review:
    runs-on: ubuntu-latest
    continue-on-error: true
    steps:
      - uses: marvindpunongbayan/ai-code-review@v0.1.0
        with:
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

Open a pull request. The review appears as a comment.

> **Pull requests from forks.** GitHub does not give secrets to workflows triggered by forked pull requests, so no review runs for them.

---

## Check that it works

Open a merge request or pull request with a real code change, then open the job log. The log tells you what happened:

| Log line | Meaning |
|---|---|
| `Sending batch 1/1 to <model>...` then `Review posted.` | It worked. The comment is on the MR or PR. |
| `Not a merge request pipeline.` | The pipeline was not triggered by a merge request. Nothing to review. |
| `Not a pull request event.` | The workflow ran on something other than a pull request. |
| `AI review already exists.` | This MR or PR already has a review. See [Run the review again](#run-the-review-again). |
| `No relevant code changes.` | Every changed file was skipped (lockfiles, minified files, and so on). |
| `Configuration error: ANTHROPIC_API_KEY is not set` | The secret is missing, misspelled, or not available to this pipeline. |
| `Configuration error: GITLAB_REVIEW_TOKEN is not set` | Add the GitLab variable. |
| `AI review failed: 401 ...` or `403 ...` | The GitLab or GitHub token is wrong or lacks permission to comment. |
| `AI review failed: Claude request failed: ...` | The Anthropic request failed after 3 tries. Check the key and your Anthropic account. |

### Run the review again

A change is reviewed once. To get a fresh review, delete the AI Code Review comment, then re-run the job.

---

## Customize

All settings are optional. On GitLab, set them as CI variables or under `variables:`. On GitHub, use the `with:` inputs shown, or add `env:` to the step.

| What | GitLab variable | GitHub input | Default |
|---|---|---|---|
| Claude model | `AI_REVIEW_MODEL` | `model` | `claude-sonnet-5-5` |
| Extra rules for the reviewer | `AI_REVIEW_EXTRA_RULES` | `extra-rules` | none |
| Rules from a file in the repo | `AI_REVIEW_RULES_FILE` | | none |
| More files to skip (comma-separated patterns) | `AI_REVIEW_IGNORE` | `ignore` | none |
| Max characters kept per file | `AI_REVIEW_PER_FILE_CHAR_CAP` | `per-file-char-cap` | `6000` |
| Max characters per Claude request | `AI_REVIEW_BATCH_CHAR_BUDGET` | `batch-char-budget` | `12000` |
| Max Claude requests per MR or PR | `AI_REVIEW_MAX_BATCHES` | `max-batches` | `6` |
| Max output tokens per request | `AI_REVIEW_MAX_TOKENS` | | `1200` |
| Force the platform | `AI_REVIEW_PLATFORM` | | detected (`gitlab` or `github`) |
| GitHub Enterprise API URL | `GITHUB_API_URL` | | set by GitHub Actions |

Lockfiles (`package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `poetry.lock`), `*.min.js`, and `*.map` are always skipped. `AI_REVIEW_IGNORE` adds to that list. Patterns match the full path and the file name, for example `*/migrations/*` or `*.snap`.

### Teach it your project's rules

The default prompt is framework-neutral. Add the rules that matter to your project. For example, for a Django and React project on GitLab:

```yaml
variables:
  AI_REVIEW_IGNORE: "*/migrations/*"
  AI_REVIEW_EXTRA_RULES: |
    - Flag a missing select_related or prefetch_related that causes an N+1 on an iterated queryset.
    - Flag a DRF viewset that returns objects without scoping them to the requesting user's organization.
    - Flag React code that renders user-supplied HTML without escaping.
```

The same thing on GitHub:

```yaml
      - uses: marvindpunongbayan/ai-code-review@v0.1.0
        with:
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
          ignore: "*/migrations/*"
          extra-rules: |
            - Flag a missing select_related or prefetch_related that causes an N+1 on an iterated queryset.
            - Flag React code that renders user-supplied HTML without escaping.
```

For a longer list, keep the rules in a file in your repository and set `AI_REVIEW_RULES_FILE` to its path.

---

## What a review looks like

One comment, marked with a hidden tag so reruns skip it:

```
## 🤖 AI Code Review

### Summary
Adds invoice export for organizations.

### Issues
- 🔴 **Critical**: `export_view` does not check that the invoice belongs to the caller's organization.

### Verdict
**Request changes**

---
_AI generated review (claude-sonnet-5-5)_
```

Large changes are reviewed in several parts, shown as **Part 1/3**, **Part 2/3**, and so on, inside the same comment. Files that did not fit are listed at the bottom.

## Cost controls

- Lockfiles, minified files, source maps, and files with no changed lines are never sent.
- Each file is cut at 6,000 characters. Each request carries at most 12,000. At most 6 requests are made per MR or PR. All three limits are adjustable.
- Extended thinking is turned off, and each answer is capped at 1,200 tokens.
- A change is reviewed once. Pushing more commits does not trigger another review.

## Good to know

- **If Claude fails, nothing is posted.** The job fails (and stays advisory), and a later pipeline can try again. Rate limits, server errors, and connection errors are retried up to 3 times, 3 seconds apart. Other errors are not retried.
- **Only the diff is sent.** The reviewer sees changed lines and their surrounding context, not the whole repository. The prompt tells it not to flag things that may exist outside the diff.
- **Your code goes to Anthropic.** The diff text is sent to the Anthropic API. Check that this fits your data policy before enabling it on a project.
- **One review per MR or PR.** Commits pushed after the first review are not reviewed.

---

## Use it as a Python package

You do not need CI to use it. Install it anywhere with Python 3.10 or newer:

```bash
pip install "ai-code-review @ git+https://github.com/marvindpunongbayan/ai-code-review.git@v0.1.0"
```

Or, without `git` installed:

```bash
pip install "ai-code-review @ https://github.com/marvindpunongbayan/ai-code-review/archive/v0.1.0.tar.gz"
```

In a `requirements.txt`, use the same text on one line:

```
ai-code-review @ git+https://github.com/marvindpunongbayan/ai-code-review.git@v0.1.0
```

This installs the `ai-code-review` command, which reads the same environment variables as the CI setups above, and the `ai_code_review` library.

### Use it as a library

The most useful entry point is `main`. Give it a provider (where the diff comes from and where the comment goes) and it does the rest: filter, batch, review with Claude, and post.

```python
from ai_code_review import FileDiff, PullInfo, main


class MyProvider:
    def pull_info(self):
        return PullInfo(title="Add invoice export", description="Adds a CSV export.")

    def diffs(self):
        return [FileDiff(path="app/export.py", diff="@@ -1 +1 @@\n-old\n+new")]

    def has_review(self, marker):
        return False  # return True if a comment containing `marker` already exists

    def post(self, body):
        print(body)  # send the comment wherever you like


exit_code = main(env={"ANTHROPIC_API_KEY": "sk-ant-..."}, provider=MyProvider())
```

`main` returns `0` on success or when there is nothing to review, `1` when the review failed, and `2` when a setting is missing or invalid. Settings are the same names as in [Customize](#customize), passed in `env`.

This is how you add a platform that is not built in, such as Bitbucket or Gitea.

What the package exports:

| Name | What it is |
|---|---|
| `main(env, provider, client, sleep)` | Runs a full review and returns an exit code |
| `Config` | Settings parsed from environment variables. `Config.from_env(env)` |
| `FileDiff(path, diff)` | One changed file. `diff` starts at the first `@@` hunk |
| `PullInfo(title, description)` | The title and description sent to Claude |
| `Provider` | The four-method interface a platform adapter implements |
| `GitLab`, `GitHub` | The built-in adapters |
| `build_block`, `make_batches` | The filtering, truncation, and batching steps, usable on their own |
| `ConfigError`, `NotApplicable` | Errors for bad settings and for runs outside a merge or pull request |

---

## Develop

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

| File | Job |
|---|---|
| `src/ai_code_review/config.py` | Settings from environment variables |
| `src/ai_code_review/diffs.py` | Filtering, truncation, batching |
| `src/ai_code_review/review.py` | Prompt, Claude call, retries, comment text |
| `src/ai_code_review/providers.py` | GitLab and GitHub adapters |
| `src/ai_code_review/cli.py` | The flow that ties them together |
| `gitlab/ai-code-review.gitlab-ci.yml` | GitLab CI template |
| `action.yml` | GitHub Action |

To add another platform (Bitbucket, Gitea), write a class with the four methods in `providers.py` (`pull_info`, `diffs`, `has_review`, `post`) and register it in `create_provider`. To use one without changing this repository, see [Use it as a library](#use-it-as-a-library).

## Release

1. Bump `version` in `pyproject.toml` and `__version__` in `src/ai_code_review/__init__.py` to the same number.
2. Run the tests.
3. Tag the commit and push the tag. Users pin that tag in their setup.

```bash
git tag v0.1.1
git push origin v0.1.1
```

## License

[MIT](LICENSE)

import ai_code_review
from ai_code_review import FileDiff, PullInfo, main

from test_cli import FakeClient

PATCH = "@@ -1 +1 @@\n-old\n+new"


class MyProvider:
    """The shape the README shows for plugging in another platform."""

    def __init__(self):
        self.posted = []

    def pull_info(self):
        return PullInfo("Title", "Description")

    def diffs(self):
        return [FileDiff("app.py", PATCH)]

    def has_review(self, marker):
        return False

    def post(self, body):
        self.posted.append(body)


def test_every_name_in_all_is_importable():
    for name in ai_code_review.__all__:
        assert hasattr(ai_code_review, name), name


def test_a_custom_provider_from_the_readme_gets_a_review_posted():
    provider = MyProvider()
    code = main(env={"ANTHROPIC_API_KEY": "sk-test"}, provider=provider, client=FakeClient(["looks fine"]))
    assert code == 0
    assert "looks fine" in provider.posted[0]

from ai_code_review.config import DEFAULT_IGNORE
from ai_code_review.diffs import FileDiff, build_block, is_ignored, make_batches

PATCH = "@@ -1,2 +1,2 @@\n context\n-old\n+new"


def block(path="app/models.py", diff=PATCH, patterns=DEFAULT_IGNORE, cap=6000):
    return build_block(FileDiff(path, diff), patterns, cap)


def test_ignores_lockfiles_minified_and_maps_by_name_in_any_folder():
    for path in ("package-lock.json", "web/yarn.lock", "static/app.min.js", "dist/app.js.map"):
        assert is_ignored(path, DEFAULT_IGNORE), path
    assert not is_ignored("src/app.js", DEFAULT_IGNORE)


def test_extra_pattern_skips_migrations():
    assert block("api/migrations/0001_initial.py", patterns=("*/migrations/*",)) is None


def test_diff_without_changed_lines_is_dropped():
    assert block(diff="@@ -1 +1 @@\n context only") is None
    assert block(diff="") is None


def test_block_keeps_context_removed_lines_and_a_line_that_starts_with_triple_dash():
    out = block(diff="@@ -1,2 +1,1 @@\n context\n--- removed sql comment")
    assert " context" in out
    assert "--- removed sql comment" in out
    assert out.startswith("\n### app/models.py\n```diff\n")
    assert out.endswith("\n```")


def test_large_file_is_cut_on_a_line_boundary_and_the_fence_is_closed():
    diff = "@@ -1 +1 @@\n" + "\n".join(f"+line {i}" for i in range(2000))
    out = block(diff=diff, cap=500)
    assert out.endswith("\n... [file truncated]\n```")
    assert out.count("```") == 2
    kept = out.split("```diff\n")[1].split("\n... [file truncated]")[0].splitlines()
    assert all(line == "@@ -1 +1 @@" or line.startswith("+line ") for line in kept)


def test_batches_fill_in_order_and_start_a_new_batch_before_the_budget_is_passed():
    blocks = [("a", "x" * 5), ("b", "x" * 4), ("c", "x" * 6), ("d", "x" * 2)]
    batches, omitted = make_batches(blocks, budget=12, max_batches=6)
    assert [len(b) for b in batches] == [5 + 1 + 4, 6 + 1 + 2]
    assert omitted == []


def test_files_past_the_batch_cap_are_named_not_silently_dropped():
    blocks = [(f"f{i}", "x" * 10) for i in range(5)]
    batches, omitted = make_batches(blocks, budget=10, max_batches=2)
    assert len(batches) == 2
    assert omitted == ["f2", "f3", "f4"]


def test_a_block_bigger_than_the_budget_gets_its_own_batch():
    batches, omitted = make_batches([("big", "x" * 50), ("small", "y")], budget=10, max_batches=6)
    assert batches == ["x" * 50, "y"]
    assert omitted == []


def test_no_blocks_means_no_batches():
    assert make_batches([], 100, 6) == ([], [])

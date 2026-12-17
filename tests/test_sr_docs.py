"""#24 AC-8 and #26: what the skills, workers and README tell agents and Human."""
from pathlib import Path

import pytest

from test_worktree_rules import read, skill

SR = "python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO>"
RULE = "Bash(python3 /Users/<you>/.software-refinery/scripts/sr:*)"


@pytest.mark.parametrize("name", ["tracker", "implement-task", "review-task"])
def test_ac8_skills_run_sr_by_full_path(name):
    text = skill(name)
    assert f"{SR} task" in text
    assert f"{SR} worktree" in text
    assert "scripts/sr worktree" not in text.replace("sr -C <REPO> worktree", "")
    assert "cd REPO &&" not in text
    assert "`git -C <path> ...`, one command per call" in text
    assert "`tracker: local`" in text


def test_ac8_checks_and_merging_use_sr_with_long_timeout():
    text = skill("implement-task")
    for phrase in (f"{SR} check <id>", f"{SR} land <id>", "maximum tool timeout", "REPO/.refinery/<key>/"):
        assert phrase in text, phrase


def test_ac8_tracker_comment_edited_only_through_sr():
    assert "Never hand-edit an existing block" in skill("tracker")


def test_ac8_design_plan_states_done_when_grammar_and_sr_checks():
    text = skill("design-plan")
    for phrase in ("`done_when` grammar", "bullets of exactly one", ".sr-checks", "first task adds it"):
        assert phrase in text, phrase


def test_ac8_readme_states_the_allow_rule_and_its_limits():
    text = read("README.md")
    for phrase in (RULE, "never a task worktree", "Edit(//Users/<you>/.software-refinery/scripts/sr)",
                   "link target", "does not stop shell writes", "`done_when`", "`.sr-checks`",
                   "branch tests", "any `-C` repo"):
        assert phrase in text, phrase


def test_close_milestone_merges_with_a_method_the_repo_allows():
    assert "allow_merge_commit" in skill("close-milestone")


WORKERS = ("sr-coder", "sr-reviewer")


def has(path, *phrases):
    text = read(path)
    for phrase in phrases:
        assert phrase in text, (path, phrase)


def test_26_ac1_coder_merges_on_green_checks_without_review():
    has("skills/implement-task/SKILL.md", "All PASS → merge", "No review per task",
        "rebase sr/<key>", "merge --squash sr/<id>")
    has("workers/sr-coder/worker.md", "merge it into the milestone branch")
    text = skill("implement-task")
    assert "Request review" not in text
    assert "state <id> review" not in text


def test_26_ac1_one_review_after_every_task_is_merged():
    has("skills/review-task/SKILL.md", "only when every task and bug task is `done`")
    has("skills/refinery/SKILL.md", "all tasks done → sr-reviewer")
    assert "a task in `review`" not in skill("refinery")


def test_26_ac5_rereview_covers_only_new_changes():
    has("skills/review-task/SKILL.md",
        "git -C <REPO> log --first-parent --remerge-diff -p <reviewed>..sr/<key>",
        "reviewed: <sha>", ".refinery/<key>/review.md")


def test_26_ac7_review_covers_milestone_and_files_bugs():
    has("skills/review-task/SKILL.md", "git -C <REPO> diff main...sr/<key>", "the whole spec",
        "Each blocker or major finding becomes a `B<n>` task", "Minor findings do not block",
        "never merge")
    has("skills/tracker/SKILL.md", "(architect, reviewer, QA)")
    has("workers/sr-reviewer/worker.md", "whole milestone", "never merge")
    assert f"{SR} land" not in skill("review-task")


ROOT = Path(__file__).resolve().parents[1]
TEXTS = sorted(str(p.relative_to(ROOT)) for pattern in
               ("skills/**/*.md", "workers/*/worker.md", "context/*.md", "*.md")
               for p in ROOT.glob(pattern))


@pytest.mark.parametrize("path", TEXTS)
def test_26_ac10_no_per_task_review_or_early_main(path):
    text = read(path).lower()
    for phrase in ("squash commit on main", "lands it on main", "lands work on `main`", "landed on main",
                   "onto main", "fast-forwards main", "landed only by `sr-reviewer`", "sr-reviewer only",
                   "coder ⇄ sr-reviewer", "requests review", "independently reviewable",
                   "reviews a task branch", "review landing", "never land the", "build ⇄ review",
                   "verifies main", "check `main` against", "main at its current sha",
                   "pass at main's current sha", "task commit on local main"):
        assert phrase not in text, (path, phrase)


def test_26_ac8_qa_verifies_the_reviewed_milestone_branch():
    has("skills/qa-verify/SKILL.md", 'git clone -b sr/<key> REPO', "review not current",
        "re-reviewed before the retest")
    has("workers/sr-qa/worker.md", "milestone branch `sr/<key>`")


def test_26_ac9_close_syncs_moved_main_then_reviews_and_tests_again():
    text = skill("close-milestone")
    has("skills/close-milestone/SKILL.md", "merge-base --is-ancestor main sr/<key>",
        "merge --no-ff main", ".sr-checks", "`done_when`", "re-review", "rerun QA",
        "worktree create close-<milestone> sr/<key>", "never `--rebase`")
    assert text.index("## Sync with main") < text.index("Open the PR")
    has("skills/refinery/SKILL.md", "sr-release synced `main`")
    has("workers/sr-release/worker.md", "from `sr/<key>`", "merge it into `sr/<key>`")


def test_26_readme_delays_the_install_update():
    has("README.md", "only after in-flight milestones finish")


def test_26_in_flight_milestone_is_never_landed_by_the_coder():
    text = skill("implement-task")
    stop, merge = text.index("No `sr/<key>` → never `land`"), text.index("All PASS → merge")
    assert merge < stop < text.index(f"{SR} land <id>")
    assert "Awaiting Human: <key> began on main" in text


def test_26_ac2_local_merge_commits_only_when_green():
    text = skill("implement-task")
    assert "restore --source=HEAD --staged --worktree :/" in text
    assert "revert --no-edit" not in text


def test_26_review_bug_tasks_and_worktree_fit_sr_land():
    has("skills/review-task/SKILL.md", "`commit:` message", "`covers:` at least one AC id",
        "leave the milestone worktree clean")
    assert "skip `state: doing`" not in skill("refinery")


def test_26_ac9_close_approval_is_tied_to_the_pr_head():
    text = skill("close-milestone")
    has("skills/close-milestone/SKILL.md",
        "merge-base --is-ancestor sr/<key> origin/sr/close-<milestone>",
        "merge-base --is-ancestor main origin/sr/close-<milestone>",
        "newer than the last \"Awaiting Human\" note")
    assert "`APPROVED` → go to step 5" not in text


def test_26_ac8_close_changes_to_code_are_reviewed_and_tested_again():
    has("skills/close-milestone/SKILL.md", "`B<n>` task merged into `sr/<key>`",
        "never on the close branch")
    has("skills/refinery/SKILL.md", "or added `B<n>` tasks")


def test_26_close_rerun_after_merge_skips_sync_and_closed_keys_take_no_tasks():
    text = skill("close-milestone")
    assert text.index("PR is MERGED") < text.index("## Sync with main")
    has("skills/close-milestone/SKILL.md", "Never add tasks under a closed <key>")


def test_26_qa_checks_the_milestone_branch_exists_first():
    text = skill("qa-verify")
    assert text.index("No `sr/<key>`") < text.index("rev-parse sr/<key>")


PIPED = ("set -o pipefail; python3 -m pytest -q 2>&1 | "
         "grep -E '^(FAILED|ERROR|E )|[0-9]+ (passed|failed|errors?)'")


def test_25_ac1_one_task_runs_read_only_their_task():
    has("skills/tracker/SKILL.md", "`sr task show <id>` (full path below)",
        "Never read the whole Tasks comment or all issue comments", "`.refinery/<key>/spec.md`",
        "architect, reviewer, QA")
    text = skill("tracker")
    assert "Read the task, its notes, the spec" not in text
    assert "Before adding a task, read the Tasks\ncomment" not in text


def test_25_ac3_test_output_is_pass_fail_plus_failing_lines():
    has("skills/tracker/SKILL.md", "pass/fail plus failing lines only", PIPED,
        "failures-only flags", "tail -30", "sr check")


@pytest.mark.parametrize("name", ["implement-task", "review-task", "qa-verify", "close-milestone"])
def test_25_ac3_skills_that_run_tests_point_at_the_rule(name):
    assert "`tracker`'s test-output rule" in skill(name)


QA = ("skills/qa-verify/SKILL.md", "workers/sr-qa/worker.md")


def test_39_ac1_qa_evidence_comes_from_running_the_product():
    has(QA[0], "For **each** AC id", "running the real product from that clone", "the way its user would",
        "CLI, browser, disposable database", "reading what ships")
    has(QA[1], "running the real product")


def test_39_ac2_a_passing_test_run_is_not_evidence():
    has(QA[0], "A passing test or check run alone is not evidence",
        "only where the AC is about that run itself")
    has(QA[1], "passing tests alone are not evidence")


def test_39_ac3_unverifiable_acs_have_one_label_and_are_listed_in_the_pass_note():
    has(QA[0], 'marked "not verifiable locally" with the reason', "That is not a pass",
        '"QA pass @ <sha>" that lists the ⏸ AC ids')
    for path in QA:
        text = read(path)
        for other in ("until pushed", "not-verifiable-locally", "has failed"):
            assert other not in text, (path, other)


def test_39_ac4_qa_never_deploys_or_touches_production():
    has(QA[0], "Never deploy, and never touch production systems, services or data",
        'An AC that needs production is "not verifiable locally"')
    has(QA[1], "never deploy or touch production")


def test_39_ac5_reviewer_judges_code_and_leaves_live_testing_to_qa():
    for path in ("skills/review-task/SKILL.md", "workers/sr-reviewer/worker.md"):
        has(path, "from the code, tests and checks", "leave live testing of the product to QA")
    assert "Try one edge case" not in skill("review-task")
    assert "case you tried" not in skill("review-task")

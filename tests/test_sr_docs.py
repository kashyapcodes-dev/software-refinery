"""#24 AC-8 and #26: what the skills, workers and README tell agents and Human."""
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


@pytest.mark.parametrize("path", [f"skills/{n}/SKILL.md" for n in
                                  ("refinery", "tracker", "implement-task", "review-task", "design-plan")]
                         + [f"workers/{n}/worker.md" for n in WORKERS])
def test_26_ac10_no_per_task_review_or_early_main(path):
    text = read(path).lower()
    for phrase in ("squash commit on main", "lands it on main", "lands work on `main`", "landed on main",
                   "onto main", "fast-forwards main", "landed only by `sr-reviewer`", "sr-reviewer only",
                   "coder ⇄ sr-reviewer", "requests review", "independently reviewable",
                   "reviews a task branch", "review landing", "never land"):
        assert phrase not in text, (path, phrase)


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

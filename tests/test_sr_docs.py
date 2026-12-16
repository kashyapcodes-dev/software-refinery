"""#24 AC-8: the skills and README tell workers and Human how to use `sr`."""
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


def test_ac8_checks_and_landing_use_sr_with_long_timeout():
    for name in ("implement-task", "review-task"):
        assert f"{SR} check <id>" in skill(name), name
        assert "maximum tool timeout" in skill(name), name
        assert "REPO/.refinery/<key>/" in skill(name), name
    assert f"{SR} land <id>" in skill("review-task")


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

"""#18 (leftovers of #26): review-task blocks main-era milestones; tracker states the true start."""
from test_worktree_rules import skill


def test_ac11_review_task_blocks_a_main_era_milestone_before_creating_its_worktree():
    text = " ".join(skill("review-task").split())
    check = "git -C <REPO> rev-parse --verify -q sr/<key>"
    block = 'block "Awaiting Human: <key> began on main; finish it the old way"'
    create = "worktree create <key>"
    assert text.index(check) < text.index(block) < text.index(create)


def test_ac12_tracker_states_the_default_start_of_worktree_create():
    text = " ".join(skill("tracker").split())
    assert "[start=main]" not in text
    assert "worktree create <id> [start] " in text
    for phrase in ("a task id (`<key>-T<n>`/`<key>-B<n>`) starts from `sr/<key>`",
                   "made from `main` if missing",
                   "`main` for a milestone already in flight on `main`",
                   "any other id starts from `main`"):
        assert phrase in text, phrase

"""#53: close-milestone cleans up milestone worktrees after a merged PR."""
from test_worktree_rules import skill


def step5():
    text = skill("close-milestone")
    return text.split("5. A stack merges by", 1)[1].split("## Approval", 1)[0]


def finish():
    return skill("close-milestone").split("### Rerun and finish", 1)[1].split("## Experiment PRs", 1)[0]


def has(*phrases, text):
    for phrase in phrases:
        assert phrase in text, phrase


def test_ac1_fast_forward_main_after_merge():
    has("git fetch origin", "git merge --ff-only origin/main", text=step5())


def test_ac2_failed_fast_forward_removes_nothing():
    for text in (step5(), finish()):
        has("remove nothing", "Awaiting Human: main not fast-forwardable: <reason>",
            "not cleaned", text=text)


def test_ac3_removes_close_and_every_milestone_worktree_never_forced():
    for text in (step5(), finish()):
        has("worktree remove close-<milestone>", "worktree cleanup <key>", text=text)


def test_ac4_release_note_names_kept_worktrees_and_reason():
    for text in (step5(), finish()):
        has("Worktrees kept", ".refinery/<key>/release.md", "sr reason", "or none", text=text)


def test_ac5_nothing_runs_unless_merged():
    has("nothing runs unless MERGED", text=step5())


def test_tracker_lists_worktree_cleanup():
    has("worktree cleanup <key>", text=skill("tracker"))

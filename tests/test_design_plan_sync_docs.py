"""#55: design-plan syncs local main before designing and branching."""
import re

from test_worktree_rules import skill

DP = skill("design-plan")
STEP = DP.split("3. **Sync local main.**", 1)[1].split("4. **Design it twice.**", 1)[0]


def test_ac1_step_before_drafts_runs_sync():
    assert DP.index("3. **Sync local main.**") < DP.index("**Design it twice.**")
    assert "scripts/sr -C <REPO> sync" in STEP
    assert "fast-forward-only" in STEP and "fetches `origin`" in STEP
    assert "skip step 3" in DP


def test_ac2_ac3_ac7_block_awaiting_human_and_write_nothing():
    for phrase in ("Awaiting Human: ", "divergence", "dirty files", "fetch failed",
                   "Write no design or tasks", "stale"):
        assert phrase in STEP, phrase


def test_ac5_ac6_branch_start_and_never_moved():
    for phrase in ("stack base", "`main=SHA`", "sr worktree create <key> <start>",
                   "never moved", "or reset"):
        assert phrase in STEP.replace("An existing `sr/<key>` is never moved\n   or reset",
                                      "never moved or reset").replace("\n   ", " "), phrase


def test_ac8_no_destructive_instruction():
    assert "Never run `--force`, `reset` or `rebase`" in STEP.replace("\n   ", " ")
    assert not re.search(r"git (reset|rebase)|git [^`\n]*--force", STEP)


def test_version_bumped():
    assert "version: 0.7.0" in DP

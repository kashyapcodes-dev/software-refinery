"""#24 AC-8 and #26: what the skills, workers and README tell agents and Human."""
import re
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


TRACKER, PM, DESK, CLOSE = (f"skills/{n}/SKILL.md"
                            for n in ("tracker", "write-spec", "refinery", "close-milestone"))


def test_36_ac2_experiments_live_in_one_file_and_are_opt_in():
    has(TRACKER, "## Experiments", "`experiments/<id>.md`", "links its issue (or `none`)",
        "Opt-in: none for a bug fix or feature that claims no improvement",
        "`write-spec/templates/experiment.md`")


def test_36_ac3_claimed_improvement_is_drafted_and_approved_with_the_spec():
    has(PM, "claims an improvement", "`.refinery/<key>/experiment.md`",
        "approve spec and experiment", "No claim → no draft")


def test_36_ac4_experiment_is_frozen_before_the_build_and_never_squashed():
    has(PM, "`experiments/<key>.md`", "docs(experiments): freeze <key>", "before any build commit")
    has(DESK, "before sr-architect is dispatched")
    has(TRACKER, "A PR holding an experiment commit is never squash-merged", "`--merge` or `--rebase`, else block")
    text = skill("close-milestone")
    assert text.count("holding an experiment commit") >= 2
    assert "never `--squash`" in text


def test_36_ac5_frozen_fields_checked_by_git_history():
    has(TRACKER, "Frozen fields never change once committed", "a new experiment (`<id>-2`)",
        "git log -p -- experiments/<id>.md")


def test_36_ac6_one_evidence_type_bounds_the_claim():
    has(TRACKER, "one of the template's three evidence types", "no stronger than it supports")


def test_36_ac7_no_code_experiment_needs_approval_not_a_milestone():
    has(PM, "no spec, no milestone", "`close-exp-<id>`", "block for approval")
    has(DESK, "No-code experiment")
    has(CLOSE, "## Experiment PRs", "push sr/close-exp-<id>", "gh pr create --base main",
        "Awaiting Human: approve experiment <id>", "--match-head-commit <sha>",
        "anything but `experiments/<id>.md` → block")


def test_36_ac8_close_leaves_the_experiment_running():
    has(CLOSE, "stays `running`", "never waits for a verdict")


def test_36_ac9_verdict_only_when_human_asks():
    has(DESK, "record the result", "no worker records a verdict unasked",
        "`pass`, `fail` or `inconclusive`", "`status: concluded`")


def test_36_ac10_keep_or_revert_is_humans_call():
    has(DESK, "ask Human: keep or revert", "`decision`", "on the verdict alone")


def test_36_ac11_status_lists_running_experiments():
    has(TRACKER, "`status: running` = open")
    has(DESK, "git -C <REPO> grep -E '^status:' <ref> -- experiments", "`sr/*`",
        "omit any concluded on some ref")


def test_36_ac7_experiment_pr_path_agrees_with_push_and_main_rules():
    has(TRACKER, "`close-exp-<id>`, `close-<milestone>`",
        "An Experiment PR is Gate 3 too: only after Human's `APPROVED`",
        "pushes `sr/close-exp-<id>` (and deletes it) and merges its PR, which changes only `experiments/<id>.md`")
    has(DESK, "release branch (or an Experiment PR, `tracker`)")
    has(CLOSE, "Experiment PRs are exempt", "`sr/close-exp-<id>` (Experiment PRs)")


def test_36_ac7_experiment_approval_is_recorded_and_fresh():
    has(PM, "approves the draft only; the PR needs its own", "`exp-<id> · <worker> · `", "linked issue",
        "never a new issue", "`## Log`", "`issue: none`")
    has(CLOSE, "newer than that note", "`<sha>` is still the PR head", "`CHANGES:`",
        "`issue: none` → no note: Human merges it himself")


def test_36_ac10_keep_or_revert_edit_ships_by_experiment_pr():
    has(DESK, "`decision` the same way: worktree `close-exp-<id>`, then sr-release")


def test_36_ac4_experiment_pr_branch_stays_linear():
    has(CLOSE, "Not yet pushed → `git rebase origin/main`", "never merge `main` in", "Pushed → leave it")


def test_36_ac4_no_method_fits_asks_for_merge_commits():
    has(CLOSE, "allow merge commits (PR <url>)", "holding an experiment commit, squash does not help",
        "None fits → block as in step 5")


@pytest.mark.parametrize("path", TEXTS)
def test_37_ac1_never_push_is_always_limited_to_main(path):
    text = " ".join(read(path).lower().split())
    for after in text.split("never push")[1:]:
        limits = (" straight to `main`", " to `main`", " to main")
        assert after.removeprefix("es").startswith(limits), (path, after[:40])
    for phrase in ("never touches main or pushes", "it never pushes", "no other agent pushes",
                   "(no push)", "only sr-release publishes"):
        assert phrase not in text, (path, phrase)


@pytest.mark.parametrize("path", TEXTS)
def test_37_ac1_no_instruction_git_pushes_a_work_branch(path):
    """Only the release tag and deletions of merged branches bypass the scan-gated `sr push`."""
    for command in re.findall(r"`git (?:-C \S+ )?push\b([^`]*)`", read(path)):
        allowed = (" origin --delete ", " origin <milestone>")  # empty: "never `git push`"
        assert not command or command.startswith(allowed), (path, command)


def test_37_ac1_the_publishing_rule_is_stated():
    has(TRACKER, "Never push straight to `main`; every change reaches `main` through a PR",
        "after a clean secret scan", "`sr push`, `sr land` and `sr sweep --publish`",
        "Only `sr-release` or a human merges", "`close-milestone`, \"Approval\"")
    has("README.md", "Never push straight to `main`", "after a clean secret scan",
        "`close-milestone`, \"Approval\"", "also pushes work branches")
    has(DESK, "publish with `sr push`")
    assert "rebase on `origin/main` if the push is rejected" not in skill("refinery")
    has("skills/implement-task/SKILL.md", "not published: <reason>")
    has("workers/sr-coder/worker.md", "draft PR")
    has("workers/sr-release/worker.md", "`sr push`")


def test_37_ac4_close_reuses_the_milestone_draft_pr():
    has(CLOSE, "push sr/close-<milestone> sr/<key>", "Create one only if none is open",
        "gh pr ready <pr>", "A draft PR is not at the gate",
        "merge-base --is-ancestor sr/<key> origin/sr/<key>",
        "merge-base --is-ancestor main origin/sr/<key>", "(PR <url> @ <head sha>)",
        "`origin/sr/<key>` is still the noted sha", "--match-head-commit <sha>",
        "merge --ff-only sr/close-<milestone>", "Never merge a draft PR")


def test_37_ac4_experiment_close_reuses_a_draft_opened_by_sweep():
    has(CLOSE, "push sr/close-exp-<id>", "a draft already opened by a sweep",
        "gh pr ready <pr>")


def test_37_ac5_a_stack_closes_the_draft_pr():
    has(CLOSE, "gh pr close <pr> --comment", "push HEAD <branch>")


def test_37_ac10_status_sweeps_and_shows_stale_and_dirty():
    has(DESK, f"{SR} sweep --publish", "`STALE`", "uncommitted files",
        "config branch.<name>.srpublish false", "hold the milestone branch `sr/<key>`")


def test_37_ac14_uncommitted_files_are_never_done():
    has(TRACKER, "status --porcelain --untracked-files=all", "`BLOCKED: uncommitted files: <names>`")


def test_every_gh_pr_create_has_a_title_and_body():
    """Without them `gh pr create` fails when not interactive."""
    calls = re.findall(r"`(gh pr create [^`]*)`", (ROOT / "skills/close-milestone/SKILL.md").read_text())
    assert calls
    assert all("--fill" in c or "--title" in c and "--body" in c for c in calls), calls

"""#18: what close-milestone tells the release worker about stacked PRs."""
from test_worktree_rules import read, skill


def section():
    """The Stacked PRs section of close-milestone."""
    return skill("close-milestone").split("## Stacked PRs", 1)[1]


def has(*phrases, text=None):
    text = section() if text is None else text
    for phrase in phrases:
        assert phrase in text, phrase


def ordered(*phrases):
    text = section()
    found = [text.index(p) for p in phrases]
    assert found == sorted(found), phrases


def test_ac1_one_pr_per_group_stacked_in_commit_order():
    has("more than 400 lines", "Group", "consecutive", "sr/close-<milestone>-<n>-<slug>",
        "first is based on `main`", "branch below")


def test_ac2_bodies_say_door_coverage_dependency_and_issue_has_table():
    has("`Door: one-way`", "`Door: two-way`", "Unsure = one-way", "one line why",
        "`Depends on: #<pr>|none`", "`PR | group | door | depends on`")


def test_ac3_top_of_stack_equals_close_branch():
    has("`git diff --quiet <top head> origin/sr/close-<milestone>`", "git merge origin/main",
        "merge the head below", "never force")


def test_ac4_small_or_single_group_stays_one_pr():
    has("Otherwise: one PR, as in step 4")


def test_ac5_one_gate_lists_every_pr_and_changes_void_it():
    has("one \"Awaiting Human\" note", "every PR", "head sha", "`main` sha",
        "approved tree", "approval is void")


def test_ac6_merges_bottom_up_with_base_main_and_allowed_method():
    has("lowest unmerged first", "gh pr edit <pr> --base main", "--match-head-commit",
        "`--rebase`, else `--squash`", "allow_merge_commit",
        text=skill("close-milestone"))
    ordered("git merge -s ours origin/main", "gh pr edit <pr> --base main", "gh pr merge <pr>")


def test_ac7_guard_sits_before_every_ours_merge():
    ordered("`git diff --quiet origin/main <expected main>`", "`git merge -s ours origin/main`")
    ordered("`git diff --quiet <mergeCommit> <its approved head>`", "`git merge -s ours <mergeCommit>`")
    assert section().count("merge -s ours") == 2


def test_ac8_non_main_base_is_never_merged():
    has("base is not `main` → do not merge; block")
    ordered("base is not `main`", "gh pr merge <pr>")


def test_ac9_rerun_continues_and_holds_cleanup_until_all_merged():
    has("gh pr list --state all", "Any stack PR MERGED", "skip the sync and steps 1-4",
        "No tag, issue close or worktree removal until every stack PR is MERGED")


def test_ac10_finish_matches_approved_top_and_removes_branches():
    has("`git diff --quiet origin/main <approved top head>`", "git push origin --delete",
        "already gone is fine", "worktree remove")


def test_ac13_no_new_word_stays_blocked():
    text = skill("close-milestone")
    step2 = text[text.index("2. Is a PR already open?"):text.index("3. `python3")]
    has("neither → stay blocked, change nothing", text=step2)


def test_ac1_refinery_and_worker_text_match():
    refinery = skill("refinery")
    assert "don't edit `close-milestone`" not in refinery
    assert "`gh pr merge --merge`" not in refinery
    has("`gh pr edit`", text=refinery)
    has("stack", text=read("workers/sr-release/worker.md"))


def test_ac3_top_restack_merges_the_close_branch_before_pushing():
    ordered("merge the head below", "`git merge origin/sr/close-<milestone>`",
            "`git push origin HEAD:refs/heads/<branch>`")


def test_ac7_expected_main_is_the_last_merge_under_this_approval_else_the_noted_sha():
    has("**Expected main**", "merged since that note", "noted `main` sha")


def test_ac9_partial_merge_rerun_restacks_and_checks_instead_of_syncing():
    has("after a partial merge", "run all checks at the top head",
        "the Gate alone decides")


def test_ac6_no_stack_without_squash_or_merge_commits():
    has("allows squash or merge commits", "Otherwise: one PR, as in step 4")
    has("else `--merge`", text=skill("close-milestone"))


def test_ac6_no_usable_method_blocks_for_human():
    has("no allowed method fits", "Awaiting Human", text=skill("close-milestone"))


def test_ac8_single_pr_path_also_requires_base_main():
    step5 = skill("close-milestone").split("A stack merges by", 1)[1].split("## Stacked PRs")[0]
    has("base is not `main`", text=step5)


def test_ac9_rerun_matches_only_this_milestones_numbered_branches():
    has("`sr/close-<milestone>-<n>-`", "--limit 200")

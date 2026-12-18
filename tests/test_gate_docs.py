"""#38: when a milestone merges without approval, stated once in close-milestone."""
import pytest

from test_worktree_rules import ROOT, read, skill

CLOSE = skill("close-milestone")
POINTERS = ("skills/tracker/SKILL.md", "skills/refinery/SKILL.md", "workers/sr-release/worker.md",
            "README.md", "PLANNING.md", "GLOSSARY.md")


def between(start, end):
    """close-milestone text from `start` up to `end`."""
    return CLOSE.split(start, 1)[1].split(end, 1)[0]


RULE = between("## Approval Whether", "## Stacked PRs")
STEPS = between("## Steps", "## Approval Whether")
STACK = between("## Stacked PRs", "## Experiment PRs")


def has(text, *phrases):
    for phrase in phrases:
        assert phrase in text, phrase


@pytest.mark.parametrize("item", (
    "data deletion or migration", "public API, output or CLI schema", "config or file format",
    "persisted state", "auth, security, permissions", "spending money", "publishing externally",
    "new dependency", "process rules others follow", "even if a revert looks easy"))
def test_ac2_one_way_doors_require_approval(item):
    has(RULE, item)


def test_ac1_ac3_ac4_both_outcomes_and_size_never_decides():
    has(RULE, "`required` if ANY", "else `not required`", "Size never decides",
        "Not easily reverted", "reverting the merge alone")
    has(STEPS, "`not required` → step 5")


def test_ac5_unverified_or_unsure_requires_approval():
    has(RULE, "\"not verifiable locally\"", "Unsure about any")


def test_ac6_guard_changes_and_rules_from_main():
    has(RULE, "these approval rules", "`.gitleaks*`", "permissions", "`.sr-checks`",
        "removed or skipped tests", "never a copy from the branch being closed")


def test_ac7_requested_changes():
    has(RULE, "`CHANGES:`", "since plan approval", "nothing merges")


def test_38_ac7_reads_inline_comments_and_every_pr():
    has(RULE, "every page of each list with `gh api --paginate repos/{owner}/{repo}/`",
        "`pulls/<n>/reviews`", "`issues/<n>/comments`", "`pulls/<n>/comments` (inline)", "`issues/<n>/timeline`",
        "ConvertToDraftEvent by the owner", "every stack PR", "replaced", "\"hold\" comment", "unreadable or cut off")


def test_38_pushed_md_latest_entry_per_branch():
    has(RULE, "latest `pushed.md` entry for that branch")


def test_ac8_body_line_and_count():
    has(RULE, "`Approval: required|not required: door <one-way|two-way>; <n> lines counted; "
        "easily reverted <yes|no>; unverified <none|list>; reason <why>; at <head sha>`",
        "diff --numstat origin/main...<head>", "without tests, lockfiles and docs")


def test_ac9_note_gives_revert_and_never_claims_approval():
    has(RULE, "merged without approval", "git revert -m 1 <sha>", "`git revert <sha>`",
        "<noted main>..<sha>", "Neither note contains the word APPROVED")


def test_ac10_request_names_the_reason():
    has(STEPS, "(PR <url> @ <head sha>): <reason>")


def test_ac11_decisions_do_not_carry_over_and_an_asked_head_stays_required():
    has(RULE, "Decide again on every run", "names a head, that head is `required`")
    has(STEPS, "decision and any approval are void", "--match-head-commit <sha>",
        "unreviewed commits")


def test_ac12_refusal_blocks_without_bypass():
    has(STEPS, "Never `--admin` or `--auto`", "never change branch protection",
        "try no other route")


def test_ac13_stack_stops_at_the_first_required_pr():
    has(STACK, "every PR `required`", "judged per PR", "whole milestone",
        "first `required` PR and all above it", "After a partial merge")


def test_38_ac1_ac11_only_the_reviewed_head_merges_unasked():
    has(RULE, "Unreviewed head", "both `qa.md` and `review.md`'s `reviewed:`",
        "exactly the sha this skill pushed there", "git diff --name-only R <head>",
        "`docs/devlog/`, CHANGELOG, the repo's spec file",
        "only if the repo owner authored it")
    has(CLOSE, "`.refinery/<key>/pushed.md`", "never read back from origin",
        "has commits release did not push")
    has(STACK, "Items 1, 3, 6 and 7 are judged per PR")


@pytest.mark.parametrize("path", POINTERS)
def test_ac14_other_files_point_to_the_rule(path):
    has(read(path), "\"Approval\"")
    assert "lines counted" not in read(path)


@pytest.mark.parametrize("path", sorted(
    str(p.relative_to(ROOT)) for p in (*ROOT.glob("skills/**/*.md"), *ROOT.glob("workers/**/*.md"),
                                       ROOT / "README.md", ROOT / "PLANNING.md", ROOT / "GLOSSARY.md")))
def test_ac14_nothing_says_every_merge_needs_approval(path):
    text = read(path)
    for phrase in ("changes only at Gate 3", "today it does", "set by the gate policy",
                   "wait for Human's APPROVED", "merges it after approval"):
        assert phrase not in text, phrase


def test_ac15_glossary_terms():
    text = read("GLOSSARY.md")
    has(text, "**One-way door**", "**Two-way door**", "**Milestone branch**")

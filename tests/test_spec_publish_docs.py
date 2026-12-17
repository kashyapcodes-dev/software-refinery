"""#35: what write-spec publishes to the spec issue."""
from test_worktree_rules import skill


def test_ac6_issue_copy_drops_frontmatter_local_spec_keeps_it():
    text = " ".join(skill("write-spec").split())
    for phrase in ("posted to a GitHub issue (comment or body) has no frontmatter block",
                   "the local `spec.md` keeps it", "`tracker`, `spec_issue`"):
        assert phrase in text, phrase

"""#27 AC-1/2/6/7: the worktree rule and per-spec folders are stated where agents read them."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ("refinery", "write-spec", "design-plan", "implement-task", "review-task",
          "qa-verify", "close-milestone")
FLAT = [f".refinery/{n}" for n in ("idea.md", "design.md", "<milestone>-qa.md", "<milestone>-release.md")]


def read(path):
    """File text with line wrapping collapsed."""
    return " ".join((ROOT / path).read_text().split())


def skill(name):
    """Text of one skill."""
    return read(f"skills/{name}/SKILL.md")


class TestRule:
    def test_ac6_rule_stated_in_tracker_and_context(self):
        for path in ("skills/tracker/SKILL.md", "context/CLAUDE.md"):
            text = read(path).lower()
            for phrase in ("before writing anything", "spec, issue or feature", "outside the refinery loop",
                           "skill edits", "sr worktree create", "sr worktree remove", "never force-delete"):
                assert phrase in text, (path, phrase)

    def test_ac7_each_writing_skill_names_worktree_or_spec_folder(self):
        for name in SKILLS:
            assert "worktree" in skill(name), name
            assert ".refinery/<key>/" in skill(name), name

    def test_ac2_no_shared_spec_file_paths(self):
        for name in SKILLS + ("tracker",):
            for flat in FLAT:
                assert flat not in skill(name), (name, flat)

    def test_ac2_legacy_spec_is_fallback_only(self):
        assert "never overwrite" in skill("tracker")
        for name in SKILLS:
            assert ".refinery/spec.md" not in skill(name), name

    def test_ac1_task_skills_use_helper_not_inline_snippets(self):
        for name in ("implement-task", "review-task", "close-milestone"):
            assert "sr worktree" in skill(name), name
            assert "git -C REPO worktree add" not in skill(name), name
            assert "(`git worktree remove`)" not in skill(name), name

"""#27 AC-1/2/6/7: the worktree rule and per-spec folders are stated where agents read them."""
import unittest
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


class TestRule(unittest.TestCase):
    def test_ac6_rule_stated_in_tracker_and_context(self):
        for path in ("skills/tracker/SKILL.md", "context/CLAUDE.md"):
            text = read(path).lower()
            for phrase in ("before writing anything", "spec, issue or feature", "outside the refinery loop",
                           "skill edits", "sr worktree create", "sr worktree remove", "never force-delete"):
                with self.subTest(path=path, phrase=phrase):
                    self.assertIn(phrase, text)

    def test_ac7_each_writing_skill_names_worktree_or_spec_folder(self):
        for name in SKILLS:
            with self.subTest(name):
                self.assertIn("worktree", skill(name))
                self.assertIn(".refinery/<key>/", skill(name))

    def test_ac2_no_shared_spec_file_paths(self):
        for name in SKILLS + ("tracker",):
            for flat in FLAT:
                with self.subTest(name=name, path=flat):
                    self.assertNotIn(flat, skill(name))

    def test_ac2_legacy_spec_is_fallback_only(self):
        self.assertIn("never overwrite", skill("tracker"))
        for name in SKILLS:
            with self.subTest(name):
                self.assertNotIn(".refinery/spec.md", skill(name))

    def test_ac1_task_skills_use_helper_not_inline_snippets(self):
        for name in ("implement-task", "review-task", "close-milestone"):
            with self.subTest(name):
                self.assertIn("sr worktree", skill(name))
                self.assertNotIn("git -C REPO worktree add", skill(name))
                self.assertNotIn("(`git worktree remove`)", skill(name))


if __name__ == "__main__":
    unittest.main()

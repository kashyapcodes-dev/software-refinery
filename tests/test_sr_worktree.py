"""AC-3 to AC-5 (#27): `scripts/sr worktree create|remove` against temp repos."""
import os, subprocess, sys, tempfile, unittest
from pathlib import Path

SR = Path(__file__).resolve().parent.parent / "scripts" / "sr"
# No user or system git config: hooks, signing and templates must not leak in.
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


class WorktreeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = Path(tmp.name).resolve() / "repo"
        self.main.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit(self.main, "a.txt", "a\n")
        (self.main / ".git/info/exclude").write_text(".refinery/\n")
        self.wt = Path(f"{self.main}-wt") / "7"

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.main, env=ENV, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, cwd, name, text):
        (cwd / name).write_text(text)
        self.git("add", name, cwd=cwd)
        self.git("commit", "-qm", name, cwd=cwd)

    def sr(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(SR), "worktree", *args], env=ENV,
                              cwd=cwd or self.main, capture_output=True, text=True)

    def create(self, *args, cwd=None):
        r = self.sr("create", "7", *args, cwd=cwd)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, f"{self.wt}\n")

    def branches(self):
        return self.git("branch", "--format=%(refname:short)").split()

    def squash(self):
        self.git("merge", "-q", "--squash", "sr/7")
        self.git("commit", "-qm", "squash")

    def assert_removed(self, cwd=None):
        r = self.sr("remove", "7", cwd=cwd)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.wt.exists())
        self.assertEqual(self.branches(), ["main"])

    def assert_kept(self, file="a.txt"):
        r = self.sr("remove", "7")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("kept", r.stderr)
        self.assertTrue((self.wt / file).exists())
        self.assertIn("sr/7", self.branches())

    def test_ac3_create_twice_same_path(self):
        self.create()
        self.create(cwd=self.wt)  # also from inside a worktree: never nests
        self.assertEqual(self.branches(), ["main", "sr/7"])
        self.assertEqual(self.git("worktree", "list").count("\n"), 1)

    def test_ac3_custom_start_then_ignored(self):
        self.git("switch", "-qc", "other")
        self.commit(self.main, "o.txt", "o\n")
        self.git("switch", "-q", "main")
        self.create("other")
        self.assertTrue((self.wt / "o.txt").exists())
        self.create("main")
        self.assertTrue((self.wt / "o.txt").exists())

    def test_ac3_attaches_branch_and_prunes_stale_registration(self):
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.wt.rename(self.wt.parent / "gone")
        self.create()
        self.assertTrue((self.wt / "b.txt").exists())

    def test_ac3_occupied_path_changes_nothing(self):
        self.wt.mkdir(parents=True)
        (self.wt / "x").write_text("x")
        r = self.sr("create", "7")
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertEqual(self.branches(), ["main"])

    def test_ac3_branch_checked_out_in_main_is_refused(self):
        self.git("switch", "-qc", "sr/7")
        self.assertEqual(self.sr("create", "7").returncode, 1)
        self.assertEqual(self.sr("remove", "7").returncode, 1)
        self.assertIn("sr/7", self.branches())

    def test_usage_errors(self):
        for args in (["create"], ["create", "../x"], ["create", "-x"], ["remove", "a/b"]):
            self.assertEqual(self.sr(*args).returncode, 2, args)

    def test_ac4_remove_unused_then_nothing_to_remove(self):
        self.create()
        self.assert_removed(cwd=self.wt)
        self.assert_removed()

    def test_ac4_remove_after_squash_and_later_commits(self):
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.squash()
        self.commit(self.main, "later.txt", "later\n")
        self.assert_removed()

    def test_ac4_remove_landed_branch_without_worktree(self):
        self.create()
        self.git("worktree", "remove", str(self.wt))
        self.assert_removed()

    def test_ac5_keeps_modified(self):
        self.create()
        (self.wt / "a.txt").write_text("changed\n")
        self.assert_kept()

    def test_ac5_keeps_untracked_despite_config(self):
        self.create()
        self.git("config", "status.showUntrackedFiles", "no")
        (self.wt / "new.txt").write_text("n")
        self.assert_kept("new.txt")

    def test_ac5_keeps_refinery_folder(self):
        self.create()
        (self.wt / ".refinery").mkdir()
        (self.wt / ".refinery/spec.md").write_text("s")
        self.assert_kept(".refinery/spec.md")

    def test_ac5_keeps_unmerged(self):
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.assert_kept("b.txt")

    def test_ac5_keeps_reverted(self):
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.squash()
        self.git("revert", "--no-edit", "HEAD")
        self.assert_kept("b.txt")

    def test_ac5_keeps_conflicting(self):
        self.create()
        self.commit(self.wt, "a.txt", "branch\n")
        self.commit(self.main, "a.txt", "main\n")
        self.assert_kept()

    def test_ac5_keeps_other_head(self):
        self.create()
        self.git("switch", "-q", "--detach", cwd=self.wt)
        self.assert_kept()


if __name__ == "__main__":
    unittest.main()

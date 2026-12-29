"""AC-3 to AC-5 (#27): `scripts/sr worktree create|remove` against temp repos."""
import os, subprocess, sys
from pathlib import Path

import pytest

SR = Path(__file__).resolve().parent.parent / "scripts" / "sr"
# No user or system git config: hooks, signing and templates must not leak in.
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


class TestWorktree:
    @pytest.fixture(autouse=True)
    def repo(self, tmp_path):
        self.main = tmp_path.resolve() / "repo"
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
        assert r.returncode == 0, r.stderr
        assert r.stdout == f"{self.wt}\n"

    def branches(self):
        return self.git("branch", "--format=%(refname:short)").split()

    def squash(self):
        self.git("merge", "-q", "--squash", "sr/7")
        self.git("commit", "-qm", "squash")

    def expect_removed(self, cwd=None):
        r = self.sr("remove", "7", cwd=cwd)
        assert r.returncode == 0, r.stderr
        assert not self.wt.exists()
        assert self.branches() == ["main"]

    def expect_kept(self, file="a.txt"):
        r = self.sr("remove", "7")
        assert r.returncode == 1, r.stderr
        assert "kept" in r.stderr
        assert (self.wt / file).exists()
        assert "sr/7" in self.branches()

    def test_ac3_create_twice_same_path(self):
        self.create()
        self.create(cwd=self.wt)  # also from inside a worktree: never nests
        assert self.branches() == ["main", "sr/7"]
        assert self.git("worktree", "list").count("\n") == 1

    def test_ac3_custom_start_then_ignored(self):
        self.git("switch", "-qc", "other")
        self.commit(self.main, "o.txt", "o\n")
        self.git("switch", "-q", "main")
        self.create("other")
        assert (self.wt / "o.txt").exists()
        self.create("main")
        assert (self.wt / "o.txt").exists()

    def test_ac3_attaches_branch_and_prunes_stale_registration(self):
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.wt.rename(self.wt.parent / "gone")
        self.create()
        assert (self.wt / "b.txt").exists()

    def test_ac3_occupied_path_changes_nothing(self):
        self.wt.mkdir(parents=True)
        (self.wt / "x").write_text("x")
        r = self.sr("create", "7")
        assert (r.returncode, r.stdout) == (1, "")
        assert self.branches() == ["main"]

    def test_ac3_branch_checked_out_in_main_is_refused(self):
        self.git("switch", "-qc", "sr/7")
        assert self.sr("create", "7").returncode == 1
        assert self.sr("remove", "7").returncode == 1
        assert "sr/7" in self.branches()

    def test_usage_errors(self):
        for args in (["create"], ["create", "../x"], ["create", "-x"], ["remove", "a/b"]):
            assert self.sr(*args).returncode == 2, args

    def test_ac4_remove_unused_then_nothing_to_remove(self):
        self.create()
        self.expect_removed(cwd=self.wt)
        self.expect_removed()

    def test_ac4_remove_after_squash_and_later_commits(self):
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.squash()
        self.commit(self.main, "later.txt", "later\n")
        self.expect_removed()

    def test_ac4_remove_landed_branch_without_worktree(self):
        self.create()
        self.git("worktree", "remove", str(self.wt))
        self.expect_removed()

    def test_ac5_keeps_modified(self):
        self.create()
        (self.wt / "a.txt").write_text("changed\n")
        self.expect_kept()

    def test_ac5_keeps_untracked_despite_config(self):
        self.create()
        self.git("config", "status.showUntrackedFiles", "no")
        (self.wt / "new.txt").write_text("n")
        self.expect_kept("new.txt")

    def test_ac5_keeps_refinery_folder(self):
        self.create()
        (self.wt / ".refinery").mkdir()
        (self.wt / ".refinery/spec.md").write_text("s")
        self.expect_kept(".refinery/spec.md")

    def test_ac5_keeps_unmerged(self):
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.expect_kept("b.txt")

    def test_ac5_keeps_reverted(self):
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.squash()
        self.git("revert", "--no-edit", "HEAD")
        self.expect_kept("b.txt")

    def test_ac5_keeps_conflicting(self):
        self.create()
        self.commit(self.wt, "a.txt", "branch\n")
        self.commit(self.main, "a.txt", "main\n")
        self.expect_kept()

    def test_ac5_keeps_other_head(self):
        self.create()
        self.git("switch", "-q", "--detach", cwd=self.wt)
        self.expect_kept()

    # --- remove compares against origin's main (#54) ---

    def add_origin(self, url=None):
        """A bare origin holding main; `url` overrides where the remote points."""
        origin = self.main.parent / "origin.git"
        self.git("init", "-q", "--bare", "-b", "main", str(origin), cwd=self.main.parent)
        self.git("remote", "add", "origin", url or str(origin))
        self.git("push", "-q", str(origin), "main")
        return origin

    def state(self):
        """Everything AC-5 says remove must not change."""
        return (self.git("rev-parse", "main"), self.git("status", "--porcelain"),
                self.git("for-each-ref", "refs/remotes"))

    def remove_and_check_main(self):
        before = self.state()
        r = self.sr("remove", "7")
        assert self.state() == before
        return r

    def test_ac1_removes_work_that_origin_main_has(self):
        origin = self.add_origin()
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.git("push", "-q", str(origin), "sr/7:main")  # merged elsewhere; local main stale
        r = self.remove_and_check_main()
        assert r.returncode == 0, r.stderr
        assert not self.wt.exists() and self.branches() == ["main"]

    def test_ac2_keeps_unmerged_and_names_commits(self):
        self.add_origin()
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        r = self.remove_and_check_main()
        assert r.returncode == 1 and "kept" in r.stderr
        assert "origin/main" in r.stderr and " b.txt" in r.stderr
        assert (self.wt / "b.txt").exists() and "sr/7" in self.branches()

    def test_ac2_lists_at_most_five_commits(self):
        self.add_origin()
        self.create()
        for i in range(7):
            self.commit(self.wt, f"f{i}.txt", "x\n")
        r = self.remove_and_check_main()
        assert r.returncode == 1
        assert r.stderr.count(".txt") == 5 and "+2 more" in r.stderr

    def test_ac3_no_origin_notices_and_keeps_unmerged(self):
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        r = self.remove_and_check_main()
        assert r.returncode == 1 and "origin/main unavailable" in r.stderr
        assert "compared against local main" in r.stderr and "kept" in r.stderr

    def test_ac3_bad_origin_notices_and_keeps_unmerged(self):
        self.add_origin(url=str(self.main.parent / "missing.git"))
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        r = self.remove_and_check_main()
        assert r.returncode == 1 and "origin/main unavailable" in r.stderr
        assert (self.wt / "b.txt").exists()

    def test_ac3_bad_origin_still_removes_locally_merged(self):
        self.add_origin(url=str(self.main.parent / "missing.git"))
        self.create()
        self.commit(self.wt, "b.txt", "b\n")
        self.squash()
        r = self.remove_and_check_main()
        assert r.returncode == 0, r.stderr
        assert self.branches() == ["main"]  # merged locally: no fetch, no notice

    def test_ac4_dirty_kept_even_if_origin_has_it(self):
        origin = self.add_origin()
        self.create()
        self.git("push", "-q", str(origin), "sr/7:main")
        (self.wt / "new.txt").write_text("n")
        r = self.remove_and_check_main()
        assert r.returncode == 1 and "uncommitted" in r.stderr
        (self.wt / "new.txt").unlink()
        (self.wt / ".refinery").mkdir()
        r = self.remove_and_check_main()
        assert r.returncode == 1 and ".refinery" in r.stderr

    def test_milestone_task_does_not_fetch(self):
        self.add_origin(url=str(self.main.parent / "missing.git"))
        self.git("branch", "sr/9", "main")
        r = self.sr("create", "9-T1")
        assert r.returncode == 0, r.stderr
        wt = Path(f"{self.main}-wt") / "9-T1"
        self.commit(wt, "b.txt", "b\n")
        r = self.sr("remove", "9-T1")
        assert r.returncode == 1 and "sr/9" in r.stderr
        assert "origin/main" not in r.stderr and "unavailable" not in r.stderr

class TestCleanup:
    """`sr worktree cleanup <key>`: AC-3, AC-4, AC-6 of #53."""

    @pytest.fixture(autouse=True)
    def repo(self, tmp_path):
        self.main = tmp_path.resolve() / "repo"
        self.main.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit(self.main, "a.txt", "a\n")
        (self.main / ".git/info/exclude").write_text(".refinery/\n")

    git = TestWorktree.git
    commit = TestWorktree.commit
    branches = TestWorktree.branches

    def sr(self, *args):
        return subprocess.run([sys.executable, str(SR), "worktree", *args], env=ENV,
                              cwd=self.main, capture_output=True, text=True)

    def wt(self, id):
        r = self.sr("create", id)
        assert r.returncode == 0, r.stderr
        return Path(r.stdout.strip())

    def land(self, id, key):
        """Squash sr/<id> into sr/<key>, as `sr land` does."""
        tree = self.wt(key)
        self.git("merge", "-q", "--squash", f"sr/{id}", cwd=tree)
        self.git("commit", "-qm", f"land {id}", cwd=tree)

    def test_ac3_removes_every_merged_worktree_tasks_first(self):
        for id in ("53-T1", "53-B1", "53-T2", "53-spec"):
            self.wt(id)
        self.commit(self.wt("53-T1"), "t.txt", "t\n")
        self.land("53-T1", "53")
        self.git("merge", "-q", "--squash", "sr/53")
        self.git("commit", "-qm", "release")
        r = self.sr("cleanup", "53")
        assert r.returncode == 0, r.stderr
        removed = [l.split()[1] for l in r.stdout.splitlines()]
        assert removed == ["53-T1", "53-T2", "53-B1", "53-spec", "53"]
        assert self.branches() == ["main"]
        assert self.git("worktree", "list").count("\n") == 0

    def test_ac3_squash_merged_milestone_still_removes_tasks(self):
        self.commit(self.wt("53-T1"), "t.txt", "t\n")
        self.land("53-T1", "53")
        self.git("merge", "-q", "--squash", "sr/53")
        self.git("commit", "-qm", "release")
        r = self.sr("cleanup", "53")
        assert r.returncode == 0, r.stderr
        assert self.branches() == ["main"]

    def test_ac4_keeps_dirty_refinery_and_unmerged_with_reason(self):
        dirty, ref, unmerged = self.wt("53-T1"), self.wt("53-T2"), self.wt("53-T3")
        (dirty / "a.txt").write_text("changed\n")
        (ref / ".refinery").mkdir()
        self.commit(unmerged, "b.txt", "b\n")
        r = self.sr("cleanup", "53")
        assert r.returncode == 1
        assert "uncommitted files" in r.stderr + r.stdout
        assert ".refinery" in r.stderr + r.stdout
        assert "not on" in r.stderr + r.stdout
        assert set(self.branches()) == {"main", "sr/53-T1", "sr/53-T2", "sr/53-T3"}
        for p in (dirty, ref, unmerged):
            assert p.exists()

    def test_ac6_other_milestones_untouched(self):
        for id in ("5-T1", "53-T1", "530-T1", "54-T1", "53-note"):
            self.wt(id)
        r = self.sr("cleanup", "5")
        assert r.returncode == 0, r.stderr
        assert r.stdout.split() == ["removed", "5-T1", "removed", "5"]
        assert set(self.branches()) == {"main", "sr/53", "sr/53-T1", "sr/530", "sr/530-T1", "sr/54", "sr/54-T1",
                                        "sr/53-note"}

    def test_cleanup_nothing_to_do_and_usage(self):
        assert self.sr("cleanup", "53").returncode == 0
        assert self.sr("cleanup").returncode == 2
        assert self.sr("cleanup", "../x").returncode == 2

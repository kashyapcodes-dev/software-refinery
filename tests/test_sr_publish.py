"""#37 AC-11..13: `scripts/sr push` against a local bare `origin` with the real gitleaks."""
import os, shutil, subprocess, sys

import pytest

from test_sr_land import GIT_ENV
from test_sr_task import SR

# Built at run time: a literal would trip the pre-commit hook and the scan itself.
SECRET = "gh" + "p_" + "".join(a + b for a, b in zip("aB3dE5fG7hJ9kL2mN4", "Qr6sT8uV1wX0yZ5cP7"))


class TestPush:
    @pytest.fixture(autouse=True)
    def env(self, tmp_path):
        tmp = self.tmp = tmp_path.resolve()
        self.repo, self.origin = tmp / "repo", tmp / "origin.git"
        self.env = {**GIT_ENV, "HOME": str(tmp / "home")}
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin), at=tmp)
        self.git("init", "-q", "-b", "main", str(self.repo), at=tmp)
        self.commit({"base": "1\n"})
        self.git("remote", "add", "origin", str(self.origin))
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "-b", "work")

    def git(self, *args, at=None):
        return subprocess.run(["git", "-C", str(at or self.repo), *args], env=GIT_ENV,
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files, message="c"):
        for name, data in files.items():
            (self.repo / name).write_bytes(data.encode() if isinstance(data, str) else data)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def sr(self, *args, env=None):
        return subprocess.run([sys.executable, str(SR), "-C", str(self.repo), "push", *args],
                              env={**self.env, **(env or {})}, capture_output=True, text=True,
                              timeout=60)

    def remote(self):
        """Every ref on origin."""
        return self.git("for-each-ref", "--format=%(refname) %(objectname)", at=self.origin)

    def refused(self, *args, env=None):
        """Run `sr push`, assert that origin did not change, and return the output."""
        before = self.remote()
        r = self.sr(*args, env=env)
        out = r.stdout + r.stderr
        assert r.returncode == 1 and r.stderr.startswith("sr: "), out
        assert self.remote() == before
        assert SECRET not in out
        return out

    def assert_finding(self, out, where):
        assert "github-pat" in out and where in out, out

    def test_clean_branch_is_published(self):
        self.commit({"a": "a\n"})
        r = self.sr("work")
        assert r.returncode == 0, r.stderr
        head = self.git("rev-parse", "work")
        assert f"refs/heads/work {head}" in self.remote() and head in r.stdout

    def test_commit_published_under_another_name(self):
        self.commit({"a": "a\n"})
        sha = self.git("rev-parse", "HEAD")
        assert self.sr(sha, "sr/x").returncode == 0
        assert f"refs/heads/sr/x {sha}" in self.remote()

    def test_commit_without_branch_name_refused(self):
        self.commit({"a": "a\n"})
        self.refused(self.git("rev-parse", "HEAD"))

    def test_ac11_secret(self):
        self.commit({"conf": f"token = {SECRET}\n"})
        self.assert_finding(self.refused("work"), "conf")

    def test_ac11_secret_removed_by_a_later_commit(self):
        self.commit({"conf": f"token = {SECRET}\n"})
        added = self.git("rev-parse", "HEAD")
        self.commit({"conf": "token = x\n"})
        self.assert_finding(self.refused("work"), added[:12])

    def test_ac11_secret_added_in_a_merge_commit(self):
        self.git("branch", "side")
        self.commit({"a": "a\n"})
        self.git("checkout", "-q", "side")
        self.commit({"b": "b\n"})
        self.git("checkout", "-q", "work")
        self.git("merge", "-q", "--no-commit", "--no-ff", "side")
        self.commit({"evil": f"{SECRET}\n"}, "merge")
        self.commit({"evil": "gone\n"})
        self.assert_finding(self.refused("work"), "evil")

    @pytest.mark.parametrize("files", [
        {".gitattributes": "conf -diff\n", "conf": f"token = {SECRET}\n"},
        {"conf": b"\0\1\2\n" + f"token = {SECRET}\n".encode()},
    ], ids=["no-diff-attribute", "binary"])
    def test_ac11_secret_in_a_file_git_would_not_diff(self, files):
        self.commit(files)
        self.assert_finding(self.refused("work"), "conf")

    def test_ac11_secret_in_a_commit_message(self):
        self.commit({"a": "a\n"}, f"use {SECRET}")
        named = self.git("rev-parse", "HEAD")
        self.commit({"b": "b\n"})
        out = self.refused("work")
        self.assert_finding(out, named[:12])
        assert "commit message" in out

    @pytest.mark.parametrize("files, message", [
        ({"conf": f"token = {SECRET} # gitleaks:allow\n"}, "c"),
        ({"a": "a\n"}, f"{SECRET} gitleaks:allow"),
    ], ids=["file", "message"])
    def test_ac11_allow_comment_is_ignored(self, files, message):
        self.commit(files, message)
        self.assert_finding(self.refused("work"), "")

    def test_ac11_replace_ref_does_not_hide_a_commit(self):
        self.commit({"conf": f"{SECRET}\n"})
        secret = self.git("rev-parse", "HEAD")
        self.commit({"conf": "x\n"})
        self.git("replace", "--graft", "HEAD", "main")
        assert secret[:12] in self.refused("work")

    def only_git(self):
        """A PATH directory holding git and nothing else."""
        bin = self.tmp / "bin"
        bin.mkdir()
        (bin / "git").symlink_to(shutil.which("git"))
        return bin

    def test_ac12_no_scanner_installed(self):
        self.commit({"a": "a\n"})
        out = self.refused("work", env={"PATH": str(self.only_git())})
        assert "brew install gitleaks" in out

    @pytest.mark.parametrize("script", [
        "echo boom >&2; exit 2",
        "echo '[]'; echo '1:00PM ERR bad range' >&2",
        "echo nonsense",
        "echo '[]'; exit 1",
    ], ids=["exit-status", "error-log", "unparsable", "exit-without-findings"])
    def test_ac12_scanner_error_fails_closed(self, script):
        self.commit({"a": "a\n"})
        bin = self.only_git()
        (bin / "gitleaks").write_text(f"#!/bin/sh\necho {SECRET} >&2\n{script}\n")
        (bin / "gitleaks").chmod(0o755)
        self.refused("work", env={"PATH": str(bin)})

    @pytest.mark.parametrize("branch", ["main", "trunk", "a..b", "HEAD", "refs/heads/main"])
    def test_ac13_protected_or_invalid_names_refused(self, branch):
        self.git("symbolic-ref", "HEAD", "refs/heads/trunk", at=self.origin)
        self.git("push", "-q", "origin", "main:trunk")
        self.commit({"a": "a\n"})
        self.refused("work", branch)

    def test_ac13_non_fast_forward_rejected(self):
        self.commit({"a": "a\n"})
        assert self.sr("work").returncode == 0
        self.git("commit", "-q", "--amend", "-m", "rewritten")
        assert "rejected" in self.refused("work")

    @pytest.mark.parametrize("push", [["held"], ["held", "other"], ["work"]],
                             ids=["held", "held-renamed", "contains-held"])
    def test_ac13_held_branch_refused(self, push):
        self.git("checkout", "-q", "-b", "held")
        self.commit({"a": "a\n"})
        self.git("config", "branch.held.srpublish", "false")
        self.git("checkout", "-q", "work")
        self.git("merge", "-q", "--ff-only", "held")
        self.commit({"b": "b\n"})
        assert "held" in self.refused(*push)

    def test_ac13_nothing_local_is_removed(self):
        self.commit({"a": "a\n"})
        tree = self.tmp / "tree"
        self.git("worktree", "add", "-q", "-b", "other", str(tree))
        gone = self.tmp / "gone"
        self.git("worktree", "add", "-q", "--detach", str(gone))
        shutil.rmtree(gone)  # a registration that a prune would drop

        def local():
            return (self.git("for-each-ref", "refs/heads"), self.git("worktree", "list"))

        before = local()
        assert self.sr("work").returncode == 0
        assert local() == before and tree.is_dir()

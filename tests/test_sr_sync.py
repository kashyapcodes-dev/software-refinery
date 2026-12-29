"""AC-1 to AC-8 (#55): `scripts/sr sync` against a bare origin and two clones."""
import os, stat, subprocess, sys
from pathlib import Path

import pytest

SR = Path(__file__).resolve().parent.parent / "scripts" / "sr"
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


class TestSync:
    @pytest.fixture(autouse=True)
    def repos(self, tmp_path):
        root = tmp_path.resolve()
        self.origin, self.main, self.other = root / "origin.git", root / "repo", root / "other"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)],
                       check=True, env=ENV)
        self.git("clone", "-q", str(self.origin), str(self.main), cwd=root)
        self.commit(self.main, "a.txt", "a\n")
        self.git("push", "-q", "origin", "main", cwd=self.main)
        self.git("clone", "-q", str(self.origin), str(self.other), cwd=root)
        (self.main / ".git/info/exclude").write_text(".refinery/\n")
        self.root = root

    def git(self, *args, cwd=None, env=None):
        return subprocess.run(["git", *args], cwd=cwd or self.main, env=env or ENV, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, cwd, name, text):
        (cwd / name).write_text(text)
        self.git("add", name, cwd=cwd)
        self.git("commit", "-qm", name, cwd=cwd)

    def advance_origin(self, name="o.txt"):
        self.commit(self.other, name, "o\n")
        self.git("push", "-q", "origin", "main", cwd=self.other)
        return self.git("rev-parse", "HEAD", cwd=self.other)

    def sr(self, *args, env=None):
        return subprocess.run([sys.executable, str(SR), *args], env=env or ENV, cwd=self.main,
                              capture_output=True, text=True)

    def sha(self, ref="main"):
        return self.git("rev-parse", ref)

    def test_ac1_behind_fast_forwards(self):
        new = self.advance_origin()
        r = self.sr("sync")
        assert r.returncode == 0, r.stderr
        assert f"main={new}" in r.stdout and "behind by 1" in r.stdout
        assert self.sha() == new
        assert (self.main / "o.txt").exists()

    def test_ac4_equal_changes_nothing(self):
        before = self.git("reflog", "show", "main")
        r = self.sr("sync")
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == f"main={self.sha()}"
        assert self.git("reflog", "show", "main") == before

    def test_ac2_diverged_refused(self):
        self.advance_origin()
        self.commit(self.main, "l.txt", "l\n")
        local = self.sha()
        r = self.sr("sync")
        assert r.returncode == 1
        assert "1 ahead, 1 behind" in r.stderr
        assert self.sha() == local

    def test_ahead_only_refused(self):
        self.commit(self.main, "l.txt", "l\n")
        local = self.sha()
        r = self.sr("sync")
        assert r.returncode == 1 and "1 ahead" in r.stderr
        assert self.sha() == local

    def test_ac3_dirty_refused_naming_files(self):
        self.advance_origin()
        before = self.sha()
        (self.main / "a.txt").write_text("changed\n")
        r = self.sr("sync")
        assert r.returncode == 1 and "a.txt" in r.stderr
        assert self.sha() == before

    def test_untracked_only_ok(self):
        new = self.advance_origin()
        (self.main / "scratch.txt").write_text("x\n")
        r = self.sr("sync")
        assert r.returncode == 0, r.stderr
        assert self.sha() == new

    def test_main_checkout_on_other_branch(self):
        self.git("switch", "-qc", "topic")
        new = self.advance_origin()
        r = self.sr("sync")
        assert r.returncode == 0, r.stderr
        assert self.sha() == new
        assert self.git("branch", "--show-current") == "topic"

    def test_ac7_origin_gone_fetch_failed(self):
        before = self.sha()
        (self.origin / "HEAD").rename(self.root / "moved-head")
        os.rename(self.origin, self.root / "gone.git")
        r = self.sr("sync")
        assert r.returncode == 1 and "fetch failed" in r.stderr
        assert self.sha() == before

    def test_ac5_create_after_sync_at_origin_sha(self):
        new = self.advance_origin()
        assert self.sr("sync").returncode == 0
        r = subprocess.run([sys.executable, str(SR), "worktree", "create", "55"], env=ENV,
                           cwd=self.main, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert self.sha("sr/55") == new

    def test_ac5_explicit_start_honoured(self):
        base = self.sha()
        self.git("branch", "stack", base)
        self.commit(self.main, "m.txt", "m\n")
        r = subprocess.run([sys.executable, str(SR), "worktree", "create", "56", "stack"],
                           env=ENV, cwd=self.main, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        assert self.sha("sr/56") == base

    def test_ac6_existing_branch_unmoved(self):
        self.git("branch", "sr/55")
        pinned = self.sha("sr/55")
        self.advance_origin()
        assert self.sr("sync").returncode == 0
        assert self.sha("sr/55") == pinned

    def test_ac8_no_force_reset_rebase(self):
        log = self.root / "git.log"
        shim = self.root / "bin"
        shim.mkdir()
        real = subprocess.run(["which", "git"], capture_output=True, text=True).stdout.strip()
        g = shim / "git"
        g.write_text(f'#!/bin/sh\necho "$@" >> {log}\nexec {real} "$@"\n')
        g.chmod(g.stat().st_mode | stat.S_IEXEC)
        env = {**ENV, "PATH": f"{shim}:{ENV['PATH']}"}
        self.advance_origin()
        assert self.sr("sync", env=env).returncode == 0
        self.git("switch", "-qc", "topic")
        self.advance_origin("p.txt")
        assert self.sr("sync", env=env).returncode == 0
        calls = [line.split() for line in log.read_text().splitlines()]
        assert any("fetch" in c for c in calls)
        for c in calls:
            assert not {"--force", "-f", "reset", "rebase"} & set(c), c
            assert not any(a.startswith("+") for a in c), c

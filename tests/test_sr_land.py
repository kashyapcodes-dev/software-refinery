"""#24 AC-3..7/9, #26 AC-2/3/4/6: `scripts/sr check|land` against temp repos and a fake `gh`."""
import fcntl, importlib.machinery, importlib.util, json, os, subprocess, sys, time

import pytest

from test_sr_task import ENV, FAKE_GH, SR, comment

GIT_ENV = {**ENV, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def block(number, done_when="done_when: `true`", state="review"):
    return (f"### T{number} task\ncommit: `feat: t{number}`\ncovers: AC-1, AC-2\n"
            f"{done_when}\nstate: {state}\n")


class LandCase:
    """A repo with a bare `origin`, a fake `gh` and task `24-T1`; no tests of its own."""

    @pytest.fixture(autouse=True)
    def env(self, tmp_path):
        tmp = self.tmp = tmp_path.resolve()
        self.repo, self.db, origin = tmp / "repo", tmp / "gh.json", tmp / "origin.git"
        bin = tmp / "bin"
        bin.mkdir()
        (bin / "gh").write_text(f"#!{sys.executable}\n{FAKE_GH}")
        (bin / "gh").chmod(0o755)
        self.env = {**GIT_ENV, "PATH": f"{bin}{os.pathsep}{ENV['PATH']}", "HOME": str(tmp / "home"),
                    "FAKE_GH": str(self.db), "MARK": str(tmp / "mark")}
        self.git(tmp, "init", "-q", "--bare", "-b", "main", str(origin))
        self.git(tmp, "init", "-q", "-b", "main", str(self.repo))
        (self.repo / ".git" / "info" / "exclude").write_text(".refinery/\n")
        (self.repo / ".refinery" / "24").mkdir(parents=True)
        (self.repo / ".refinery" / "24" / "spec.md").write_text("---\nspec_issue: 24\n---\n")
        self.commit(self.repo, {".sr-checks": "# main\ntest ! -e broken\n", "base": "1\n"})
        self.git(self.repo, "remote", "add", "origin", str(origin))
        self.git(self.repo, "push", "-q", "origin", "main")
        self.origin = origin
        self.tasks(block(1))

    def git(self, repo, *args):
        return subprocess.run(["git", "-C", str(repo), *args], env=GIT_ENV, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, repo, files, message="c"):
        for name, text in files.items():
            (repo / name).write_text(text)
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", message)

    def tasks(self, *blocks, extra=()):
        body = "<!-- sr:tasks -->\n## Tasks\n\n" + "\n".join(blocks)
        self.db.write_text(json.dumps({"author": "boss", "body": "spec",
                                       "comments": [comment(1, body), *extra]}))

    def worktree(self, id="24-T1", files=None, start="main"):
        tree = self.tmp / "repo-wt" / id
        self.git(self.repo, "worktree", "add", "-q", "-b", f"sr/{id}", str(tree), start)
        self.commit(tree, files or {f"work-{id}": "w\n"})
        return tree

    def popen(self, *args):
        return subprocess.Popen([sys.executable, str(SR), "-C", str(self.repo), *args], env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def sr(self, *args):
        p = self.popen(*args)
        out, err = p.communicate(timeout=60)
        return subprocess.CompletedProcess(args, p.returncode, out, err)

    def main(self):
        return self.git(self.repo, "rev-parse", "main")

    def target(self):
        """Tip of the milestone branch."""
        return self.git(self.repo, "rev-parse", "refs/heads/sr/24")

    def assert_untouched(self, before, tree, result):
        assert result.returncode == 1 and result.stderr, result
        assert self.main() == before
        assert self.git(self.repo, "for-each-ref", "--format=%(objectname)",
                        "refs/heads/sr/24") in ("", before)
        assert self.git(self.repo, "status", "--porcelain") in ("", "?? dirty")
        assert self.git(tree, "symbolic-ref", "--short", "HEAD") == "sr/24-T1"


class TestLand(LandCase):
    def test_ac6_land_one_squash_commit_on_milestone_cleanup_main_not_pushed(self):
        tree = self.worktree()
        self.commit(tree, {"more": "m\n"})
        (self.repo / "dirty").write_text("d")  # the main checkout is not the target
        before, remote = self.main(), self.git(self.origin, "rev-parse", "main")
        r = self.sr("land", "24-T1")
        assert r.returncode == 0, r.stderr
        assert self.git(self.repo, "rev-parse", "sr/24^") == before
        assert self.git(self.repo, "log", "-1", "--format=%B", "sr/24") == \
            "feat: t1\n\nTask: 24-T1\nCovers: AC-1, AC-2"
        assert self.git(self.repo, "show", "sr/24:more") == "m" and not tree.exists()
        assert self.git(self.repo, "branch", "--list", "--format=%(refname:short)", "sr/*") == "sr/24"
        assert self.main() == before and self.git(self.origin, "rev-parse", "main") == remote
        assert self.git(self.repo, "status", "--porcelain") == "?? dirty"
        assert not (self.repo / "more").exists()
        data = json.loads(self.db.read_text())
        assert "state: done" in data["comments"][0]["body"]
        assert data["comments"][-1]["body"] == f"24-T1 · sr · landed {self.target()}"

    def test_ac3_dependent_task_starts_with_its_dependency(self):
        self.tasks(block(1), block(2))
        self.worktree()
        assert self.sr("land", "24-T1").returncode == 0
        r = self.sr("worktree", "create", "24-T2")
        assert r.returncode == 0, r.stderr
        assert (self.tmp / "repo-wt" / "24-T2" / "work-24-T1").exists()

    def test_ac4_milestone_worktree_is_fast_forwarded_only_when_clean(self):
        tree = self.worktree()
        milestone = self.tmp / "repo-wt" / "24"
        self.git(self.repo, "worktree", "add", "-q", "-b", "sr/24", str(milestone), "main")
        (milestone / "dirty").write_text("d")
        before = self.main()
        self.assert_untouched(before, tree, self.sr("land", "24-T1"))
        (milestone / "dirty").unlink()
        r = self.sr("land", "24-T1")
        assert r.returncode == 0, r.stderr
        assert (milestone / "work-24-T1").exists() and self.main() == before
        assert self.git(milestone, "status", "--porcelain") == ""

    def test_ac4_main_checkout_on_milestone_branch_refuses(self):
        tree = self.worktree()
        self.git(self.repo, "switch", "-qc", "sr/24")
        before = self.main()
        r = self.sr("land", "24-T1")
        self.assert_untouched(before, tree, r)
        assert "sr/24 checked out" in r.stderr

    @pytest.mark.parametrize("command", ["check", "land"])
    def test_ac2_sr_checks_union_of_main_and_milestone(self, command):
        self.git(self.repo, "switch", "-qc", "sr/24")
        self.commit(self.repo, {".sr-checks": "test ! -e broken\necho milestone\n"})
        self.git(self.repo, "switch", "-q", "main")
        tree = self.worktree(start="sr/24")
        (tree / ".sr-checks").write_text("echo branch\n")
        self.git(tree, "commit", "-qam", "drop")
        self.commit(self.repo, {".sr-checks": "test ! -e broken\necho main\n"})
        r = self.sr(command, "24-T1")
        for line in ("PASS echo main", "PASS echo milestone", "PASS test ! -e broken"):
            assert line in r.stdout, r

    def test_in_flight_milestone_still_lands_on_main(self):
        self.commit(self.repo, {"old": "o\n"}, "feat: old\n\nTask: 24-T9\n")
        self.tasks(block(1))
        self.worktree()
        (self.repo / "dirty").write_text("d")
        r = self.sr("land", "24-T1")
        assert r.returncode == 1 and "uncommitted" in r.stderr, r
        (self.repo / "dirty").unlink()
        before = self.main()
        r = self.sr("land", "24-T1")
        assert r.returncode == 0, r.stderr
        assert self.git(self.repo, "rev-parse", "main^") == before
        assert not self.git(self.repo, "branch", "--list", "sr/*")

    def test_ac3_commit_hooks_run(self):
        tree = self.worktree()
        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\necho hooked >&2\nexit 1\n")
        hook.chmod(0o755)
        before = self.main()
        r = self.sr("land", "24-T1")
        self.assert_untouched(before, tree, r)
        assert "hooked" in r.stderr

    def test_ac3_rerun_finishes_cleanup_and_tracker(self):
        tree = self.worktree()
        (tree / ".gitignore").write_text(".refinery/\n")
        self.commit(tree, {})
        (tree / ".refinery").mkdir()  # makes remove() refuse after the merge
        (tree / ".refinery" / "x").write_text("x")
        r = self.sr("land", "24-T1")
        assert r.returncode == 1 and f"landed {self.target()}" in r.stderr, r.stderr
        landed = self.target()
        (tree / ".refinery" / "x").unlink()
        (tree / ".refinery").rmdir()
        r = self.sr("land", "24-T1")
        assert r.returncode == 0, r.stderr
        assert self.target() == landed and not tree.exists()
        assert "state: done" in json.loads(self.db.read_text())["comments"][0]["body"]

    def test_ac4_green_on_branch_red_on_main(self):
        tree = self.worktree()
        self.tasks(block(1, "done_when: `test ! -e moved`"))
        self.commit(self.repo, {"moved": "1\n"})
        before = self.main()
        r = self.sr("land", "24-T1")
        self.assert_untouched(before, tree, r)
        assert "FAIL test ! -e moved" in r.stdout

    def test_ac5_imposter_text_never_executed(self):
        self.worktree()
        sentinel = self.tmp / "pwned"
        evil = block(1, f"done_when: `touch {sentinel}`")
        self.tasks(block(1), extra=[comment(2, "<!-- sr:tasks -->\n" + evil, "evil"),
                                    comment(3, evil, "evil")])
        for command in ("check", "land"):
            r = self.sr(command, "24-T1")
            assert r.returncode == 0, r.stderr
        assert not sentinel.exists()

    def test_ac6_pass_fail_lines_and_tail(self):
        tree = self.worktree()
        self.tasks(block(1, "done_when:\n- `seq 1 100; false`\n- `echo quiet`\n- `! read x`"))
        (tree / ".sr-checks").write_text("echo added\n")  # cannot drop main's line
        r = self.sr("check", "24-T1")
        assert r.returncode == 1
        lines = r.stdout.splitlines()
        assert lines[0] == "FAIL seq 1 100; false"
        assert lines[1:31] == [str(n) for n in range(71, 101)]
        assert lines[31:] == ["PASS echo quiet", "PASS ! read x",
                              "PASS test ! -e broken", "PASS echo added"]
        self.tasks(block(1))
        assert self.sr("check", "24-T1").returncode == 0

    @pytest.mark.parametrize("done_when", ["done_when: run the tests", "done_when:",
                                           "done_when: `a` and `b`", "done_when:\n- `true`\nprose"])
    def test_ac6_done_when_grammar_refuses(self, done_when):
        self.worktree()
        self.tasks(block(1, done_when))
        r = self.sr("check", "24-T1")
        assert r.returncode == 1 and "done_when" in r.stderr and "PASS" not in r.stdout

    def test_ac6_no_sr_checks_anywhere_refuses(self):
        self.git(self.repo, "rm", "-q", ".sr-checks")
        self.git(self.repo, "commit", "-qm", "rm")
        self.worktree()
        r = self.sr("check", "24-T1")
        assert r.returncode == 1 and ".sr-checks" in r.stderr

    @pytest.mark.parametrize("case", ["dirty-tree", "conflict", "red",
                                      "tracked-changed", "no-commit"])
    def test_ac7_refusals_leave_main(self, case):
        tree = self.worktree(files={"base": "branch\n"})
        if case == "dirty-tree":
            (tree / "dirty").write_text("d")
        elif case == "conflict":
            self.commit(self.repo, {"base": "main\n"})
        elif case == "red":
            self.tasks(block(1, "done_when: `false`"))
        elif case == "tracked-changed":
            self.tasks(block(1, "done_when: `echo x >> base`"))
        else:
            self.tasks(block(1).replace("commit: `feat: t1`\n", ""))
        before = self.main()
        self.assert_untouched(before, tree, self.sr("land", "24-T1"))

    def test_ac7_ignored_local_file_is_not_overwritten(self):
        with open(self.repo / ".git" / "info" / "exclude", "a") as f:
            f.write("local.cfg\n")
        tree = self.worktree()
        (tree / "local.cfg").write_text("branch\n")
        self.git(tree, "add", "-f", "local.cfg")
        self.git(tree, "commit", "-qm", "force")
        milestone = self.tmp / "repo-wt" / "24"
        self.git(self.repo, "worktree", "add", "-q", "-b", "sr/24", str(milestone), "main")
        (milestone / "local.cfg").write_text("mine\n")
        before = self.main()
        r = self.sr("land", "24-T1")
        self.assert_untouched(before, tree, r)
        assert "local.cfg" in r.stderr
        assert (milestone / "local.cfg").read_text() == "mine\n"

    @pytest.mark.parametrize("branch", ["absent", "empty"])
    def test_ac3_reverted_landing_is_not_done(self, branch):
        self.worktree()
        assert self.sr("land", "24-T1").returncode == 0
        self.git(self.repo, "switch", "-q", "sr/24")
        self.git(self.repo, "revert", "--no-edit", "HEAD")
        self.git(self.repo, "switch", "-q", "main")
        self.tasks(block(1))
        if branch == "empty":
            self.git(self.repo, "worktree", "add", "-q", "-b", "sr/24-T1",
                     str(self.tmp / "repo-wt" / "24-T1"), "sr/24")
        reverted = self.target()
        r = self.sr("land", "24-T1")
        assert r.returncode == 1 and "no longer on sr/24" in r.stderr, r
        assert self.target() == reverted
        assert "state: review" in json.loads(self.db.read_text())["comments"][0]["body"]

    @pytest.mark.parametrize("command", ["check", "land"])
    def test_ac7_check_leftovers_are_moved_aside(self, command):
        tree = self.worktree()
        self.tasks(block(1, "done_when: `mkdir -p out && echo log > out/run.log; test -e ok`"))
        if command == "check":
            (tree / "draft").write_text("wip")  # the coder's own file stays put
        before = self.main()
        r = self.sr(command, "24-T1")
        assert r.returncode == 1 and self.main() == before
        kept = list((self.repo / ".git" / "sr-leftovers").glob("*/out/run.log"))
        assert [p.read_text() for p in kept] == ["log\n"] and not (tree / "out" / "run.log").exists()
        assert str(kept[0].parents[1]) in r.stderr
        assert (tree / "draft").exists() == (command == "check")
        self.tasks(block(1, "done_when: `echo log > run.log`"))
        if command == "check":
            (tree / "draft").unlink()
        r = self.sr("land", "24-T1")
        assert r.returncode == 0 and not tree.exists(), r.stderr

    def test_ac7_held_lock_times_out(self):
        tree = self.worktree()
        before = self.main()
        with open(self.repo / ".git" / "sr-land.lock", "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            r = self.sr("land", "24-T1", "--wait", "0")
        self.assert_untouched(before, tree, r)
        assert "landing" in r.stderr

    def test_ac7_two_lands_never_interleave(self):
        slow = 'done_when: `mkdir "$MARK" && sleep 0.5 && rmdir "$MARK"`'
        self.tasks(block(1, slow), block(2, slow))
        self.worktree("24-T1")
        self.worktree("24-T2")
        before = self.main()
        running = [self.popen("land", f"24-T{n}") for n in (1, 2)]
        for p in running:
            out, err = p.communicate(timeout=60)
            assert p.returncode == 0, out + err
        assert self.git(self.repo, "rev-list", "--count", f"{before}..sr/24") == "2"

    def test_ac7_sigterm_restores_branch(self):
        tree = self.worktree()
        self.tasks(block(1, 'done_when: `touch "$MARK"; exec sleep 30`'))
        before = self.main()
        p = self.popen("land", "24-T1")
        for _ in range(200):
            if (self.tmp / "mark").exists():
                break
            time.sleep(0.05)
        p.terminate()
        _, err = p.communicate(timeout=30)
        assert p.returncode and self.main() == before
        assert self.git(tree, "symbolic-ref", "--short", "HEAD") == "sr/24-T1"

    @pytest.mark.parametrize("command", ["check", "land"])
    def test_ac7_detached_worktree_refuses_with_fix(self, command):
        tree = self.worktree()
        self.git(tree, "checkout", "-q", "--detach")
        r = self.sr(command, "24-T1")
        assert r.returncode == 1
        assert f"git -C {tree} checkout -f sr/24-T1" in r.stderr


def test_hung_gh_is_refused(tmp_path, monkeypatch):
    loader = importlib.machinery.SourceFileLoader("sr_module", str(SR))
    sr = importlib.util.module_from_spec(importlib.util.spec_from_loader("sr_module", loader))
    loader.exec_module(sr)
    (tmp_path / "gh").write_text("#!/bin/sh\nexec sleep 30\n")
    (tmp_path / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(sr, "GH_TIMEOUT", 0.2)
    with pytest.raises(sr.Refused, match="gh repo"):
        sr.gh("repo", "view")

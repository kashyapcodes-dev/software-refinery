"""#37 AC-6..9/11/13: `scripts/sr sweep` against a local bare `origin` and a fake `gh`."""
import json, os, shutil, subprocess, sys

import pytest

from test_sr_land import LandCase
from test_sr_publish import SECRET, latin1_commit


class TestSweep(LandCase):
    @pytest.fixture(autouse=True)
    def sweeping(self, env):
        self.env["FAKE_ORIGIN"] = str(self.origin)

    def branch(self, name, files=None, start="main", message=None, date=None):
        """A local branch with one commit, leaving the main checkout on main."""
        self.git(self.repo, "switch", "-qc", name, start)
        for path, text in (files or {name.replace("/", "-"): "w\n"}).items():
            (self.repo / path).write_text(text)
        self.git(self.repo, "add", "-A")
        env = {**self.env, **({"GIT_COMMITTER_DATE": date} if date else {})}
        subprocess.run(["git", "-C", str(self.repo), "commit", "-qm", message or f"feat: {name}"],
                       env=env, check=True, capture_output=True)
        self.git(self.repo, "switch", "-q", "main")
        return self.sha(name)

    def sha(self, ref):
        return self.git(self.repo, "rev-parse", ref)

    def sweep(self, *args):
        """Run `sr sweep`; it must succeed, leave origin/main alone and delete nothing."""
        def local():
            return (self.git(self.repo, "for-each-ref", "refs/heads"),
                    self.git(self.repo, "worktree", "list", "--porcelain"))

        before, main = local(), self.git(self.origin, "rev-parse", "main")
        r = self.sr("sweep", *args)
        assert r.returncode == 0, r.stderr
        assert local() == before and self.git(self.origin, "rev-parse", "main") == main
        assert SECRET not in r.stdout + r.stderr
        return r.stdout

    def publish(self):
        return self.sweep("--publish")

    def remote(self, name):
        return self.git(self.origin, "for-each-ref", "--format=%(objectname)", f"refs/heads/{name}")

    def prs(self):
        return json.loads(self.db.read_text()).get("prs", [])

    def heads(self):
        return [p["head"] for p in self.prs()]

    def seed(self, **more):
        self.db.write_text(json.dumps({**json.loads(self.db.read_text()), **more}))

    def pr(self, head, state="open", number=500, **more):
        return {"number": number, "head": head, "state": state, **more}

    def line(self, out, name):
        """The one line about branch `name`."""
        found = [x for x in out.splitlines() if x.startswith((f"{name}:", f"{name} ["))]
        assert len(found) == 1, out
        return found[0]

    def silent(self, out, name):
        assert not any(x.startswith((f"{name}:", f"{name} [")) for x in out.splitlines()), out

    def test_ac7_publishes_with_a_draft_pr_once(self):
        tip = self.branch("topic")
        out = self.publish()
        assert self.remote("topic") == tip and "draft PR" in self.line(out, "topic"), out
        (pr,) = self.prs()
        assert (pr["head"], pr["base"], pr["draft"], pr["title"]) == ("topic", "main", True,
                                                                     "feat: topic")
        hook = self.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho pushed > ../pushed\n")
        hook.chmod(0o755)
        self.silent(self.publish(), "topic")
        assert self.prs() == [pr] and not (self.tmp / "pushed").exists()

    def test_ac7_milestone_branch_body_refs_the_issue(self):
        self.branch("sr/24")
        self.publish()
        assert [p["body"] for p in self.prs()] == ["Refs #24\n\nApproval: required (draft, not reviewed or QA'd yet)"]

    def test_ac6_report_mode_pushes_nothing(self):
        self.branch("topic")
        out = self.sweep()
        assert "not published yet" in self.line(out, "topic"), out
        assert not self.remote("topic") and not self.prs()

    def test_ac11_a_secret_as_the_branch_name_is_reported_without_it(self):
        tip = self.branch(f"sr/{SECRET}", {"a": "a\n"}, message="feat: a")
        out = self.publish()  # `sweep` asserts that SECRET is not printed
        assert f"a branch at {tip[:12]}" in out and "in the branch name" in out, out
        assert not self.git(self.origin, "for-each-ref", "refs/heads/sr") and not self.prs()

    def test_ac6_squash_merged_branch_not_listed(self):
        self.branch("done", {"a": "a\n"})
        self.git(self.repo, "switch", "-qc", "elsewhere", "main")
        self.commit(self.repo, {"a": "a\n"}, "squashed")
        self.git(self.repo, "push", "-q", "origin", "elsewhere:main")
        self.git(self.repo, "switch", "-q", "main")  # local main stays stale
        self.git(self.repo, "branch", "-f", "elsewhere", "main")
        out = self.publish()
        self.silent(out, "done")
        assert not self.remote("done") and not self.prs()

    @pytest.mark.parametrize("state", ["open", "merged"])
    def test_ac6_branch_inside_a_pr_head_is_skipped(self, state):
        inner = self.branch("inner")
        outer = self.branch("outer", start="inner")
        self.git(self.repo, "push", "-q", "origin", "outer")
        self.seed(prs=[self.pr("outer", state, oid=outer)])
        out = self.publish()
        self.silent(out, "inner")
        self.silent(out, "outer")
        assert inner and not self.remote("inner") and len(self.prs()) == 1

    def test_ac6_pr_head_only_on_the_remote(self):
        self.branch("topic")
        theirs = self.tmp / "theirs"
        self.git(self.tmp, "clone", "-q", str(self.origin), str(theirs))
        self.git(theirs, "fetch", "-q", str(self.repo), "topic")
        self.git(theirs, "switch", "-qc", "topic", "FETCH_HEAD")
        self.commit(theirs, {"more": "m\n"})
        self.git(theirs, "push", "-q", "origin", "topic")
        self.seed(prs=[self.pr("topic")])
        self.silent(self.publish(), "topic")

    def test_ac6_cross_repo_pr_is_ignored(self):
        tip = self.branch("topic")
        self.seed(prs=[self.pr("topic", oid=tip, fork=True)])
        self.publish()
        assert self.remote("topic") == tip and self.heads() == ["topic", "topic"]

    def test_ac13_held_branch_is_reported_not_pushed(self):
        self.branch("sr/release-gate")
        self.git(self.repo, "config", "branch.sr/release-gate.srpublish", "false")
        self.branch("on-top", start="sr/release-gate")
        out = self.publish()
        assert "held" in self.line(out, "sr/release-gate"), out
        assert "held" in self.line(out, "on-top"), out
        assert not self.remote("sr/release-gate") and not self.remote("on-top") and not self.prs()

    def test_ac7_task_branch_forked_from_a_held_milestone_is_not_published(self):
        self.branch("sr/24")
        self.branch("sr/24-T1", start="sr/24")
        self.branch("topic")
        self.git(self.repo, "switch", "-q", "sr/24")
        self.commit(self.repo, {"later": "l\n"})
        self.git(self.repo, "switch", "-q", "main")
        self.git(self.repo, "config", "branch.sr/24.srpublish", "false")
        out = self.publish()
        assert "held" in self.line(out, "sr/24-T1"), out
        assert not self.remote("sr/24-T1") and not self.remote("sr/24")
        assert self.remote("topic") == self.sha("topic") and self.heads() == ["topic"]

    @pytest.mark.parametrize("declared", [True, False], ids=["encoding-header", "raw-bytes"])
    def test_ac9_non_utf8_commit_message_does_not_abort_the_sweep(self, declared):
        self.git(self.repo, "switch", "-qc", "a-latin", "main")
        latin1_commit(self, self.repo)
        if not declared:
            raw = subprocess.run(["git", "-C", str(self.repo), "cat-file", "commit", "HEAD"],
                                 capture_output=True, check=True).stdout
            raw = raw.replace(b"encoding ISO-8859-1\n", b"")
            sha = subprocess.run(["git", "-C", str(self.repo), "hash-object", "-t", "commit",
                                  "-w", "--stdin"], input=raw, capture_output=True,
                                 check=True).stdout.decode().strip()
            self.git(self.repo, "reset", "-q", "--soft", sha)
            self.git(self.repo, "config", "--unset", "i18n.commitEncoding")
        self.git(self.repo, "switch", "-q", "main")
        self.branch("b-next")
        out = self.publish()
        assert self.remote("a-latin") == self.sha("a-latin"), out
        assert self.remote("b-next") == self.sha("b-next"), out
        assert [p["title"] for p in self.prs()] == ["feat: caf\u00e9" if declared else
                                                    "feat: caf\ufffd", "feat: b-next"]

    def test_ac9_unexpected_error_on_one_branch_does_not_stop_the_others(self):
        self.branch("a-broken")
        self.branch("b-next")
        self.seed(prs=[self.pr("a-broken", "closed", oid=5)])  # a PR record no code expects
        out = self.publish()
        assert "not published" in self.line(out, "a-broken"), out
        assert self.remote("b-next") == self.sha("b-next"), out

    def test_ac8_closed_pr_is_not_recreated(self):
        tip = self.branch("topic")
        self.seed(prs=[self.pr("topic", "closed", oid=tip)])
        out = self.publish()
        assert "closed" in self.line(out, "topic"), out
        assert not self.remote("topic") and len(self.prs()) == 1

    def test_ac8_closed_pr_with_unreadable_head_is_not_recreated(self):
        self.branch("topic")
        self.seed(prs=[self.pr("topic", "closed", oid="1" * 40)])
        assert "closed" in self.line(self.publish(), "topic")
        assert not self.remote("topic") and len(self.prs()) == 1

    @pytest.mark.parametrize("state", ["closed", "merged"])
    def test_ac7_newer_commits_after_a_finished_pr_get_a_new_draft(self, state):
        old = self.branch("topic")
        tip = self.branch("next", start="topic")
        self.git(self.repo, "branch", "-f", "topic", tip)
        self.git(self.repo, "branch", "-f", "next", "main")
        self.seed(prs=[self.pr("topic", state, oid=old)])
        self.publish()
        assert self.remote("topic") == tip and self.heads() == ["topic", "topic"]

    def test_ac7_open_pr_with_newer_local_commits_is_pushed_only(self):
        old = self.branch("topic")
        self.git(self.repo, "push", "-q", "origin", "topic")
        self.seed(prs=[self.pr("topic", oid=old)])
        self.git(self.repo, "switch", "-q", "topic")
        self.commit(self.repo, {"base": "2\n"})
        self.git(self.repo, "switch", "-q", "main")
        self.commit(self.repo, {"base": "3\n"})  # conflicts, but the PR already shows that
        self.git(self.repo, "push", "-q", "origin", "main")
        out = self.publish()
        assert "open PR" in self.line(out, "topic"), out
        assert self.remote("topic") == self.sha("topic") and len(self.prs()) == 1

    def test_ac9_one_failure_does_not_stop_the_others(self):
        self.branch("a-conflict", {"base": "theirs\n"})
        self.branch("b-rejected")
        self.git(self.repo, "push", "-q", "origin", "a-conflict:b-rejected")
        self.branch("c-secret", {"conf": f"token = {SECRET}\n"})
        self.branch("d-clean")
        self.commit(self.repo, {"base": "ours\n"})
        self.git(self.repo, "push", "-q", "origin", "main")
        before = self.remote("b-rejected")
        out = self.publish()
        assert "conflicts with main" in self.line(out, "a-conflict"), out
        assert "rejected" in out and "github-pat" in out, out
        assert "failed" in self.line(out, "b-rejected")
        assert "secrets found" in self.line(out, "c-secret")
        assert not self.remote("a-conflict") and not self.remote("c-secret")
        assert self.remote("b-rejected") == before
        assert self.remote("d-clean") == self.sha("d-clean") and self.heads() == ["d-clean"]

    @pytest.mark.parametrize("close, key", [("sr/close-24", "24"),
                                            ("sr/close-24-m1-core", "24")])
    def test_ac7_close_branch_waits_for_the_milestone_pr(self, close, key):
        self.branch(close)
        self.seed(prs=[self.pr(f"sr/{key}", oid="1" * 40)])
        out = self.publish()
        assert "close pushes into that PR" in self.line(out, close), out
        assert not self.remote(close) and len(self.prs()) == 1

    def test_ac7_experiment_close_branch_is_published(self):
        tip = self.branch("sr/close-exp-24")
        self.seed(prs=[self.pr("sr/exp", oid="1" * 40)])
        self.publish()
        assert self.remote("sr/close-exp-24") == tip and len(self.prs()) == 2

    @pytest.mark.parametrize("name", ["sr/24", "sr/24-T1"])
    def test_ac7_open_stack_means_push_but_no_new_pr(self, name):
        tip = self.branch(name)
        self.seed(prs=[self.pr("sr/close-24-m1-1-core", oid="1" * 40)])
        out = self.publish()
        assert "stacked release" in self.line(out, name), out
        assert self.remote(name) == tip and len(self.prs()) == 1

    def test_ac9_gh_failure_opens_no_pr_and_is_reported(self):
        tip = self.branch("topic")
        self.branch("other")
        self.seed(pr_error=True)
        out = self.publish()
        assert "gh pr failed" in self.line(out, "topic") and "gh pr failed" in self.line(out, "other")
        assert self.remote("topic") == tip and not self.prs()

    def test_ac10_gh_down_still_lists_unpublished_branches(self):
        self.branch("topic", date="2000-01-01T00:00:00Z")
        self.branch("done", {"a": "a\n"})
        self.git(self.repo, "push", "-q", "origin", "done:main")
        shim = self.tmp / "down" / "gh"
        shim.parent.mkdir()
        shim.write_text("#!/bin/sh\necho 'HTTP 401: Bad credentials' >&2\nexit 1\n")
        shim.chmod(0o755)
        self.env["PATH"] = f"{shim.parent}:{self.env['PATH']}"
        out = self.publish()
        assert "cannot use GitHub, nothing published" in out and "401" in out, out
        assert "STALE" in self.line(out, "topic") and "not published yet" in out, out
        self.silent(out, "done")
        assert not self.remote("topic") and not self.prs()

    def test_ac6_no_github_project_publishes_nothing(self):
        self.branch("topic")
        self.git(self.repo, "remote", "remove", "origin")
        r = self.sr("sweep", "--publish")
        assert r.returncode == 0 and "nothing published" in r.stdout and "topic" not in r.stdout, r

    def test_ac6_ac7_dirty_worktrees_listed_and_untouched(self):
        tree = self.worktree()
        (tree / "work-24-T1").write_text("edited")
        (tree / "new file").write_text("n")
        (self.repo / "stray").write_text("s")
        out = self.publish()
        assert self.remote("sr/24-T1") == self.sha("sr/24-T1")
        lines = [x for x in out.splitlines() if x.startswith("worktree ")]
        assert any(str(tree) in x and "work-24-T1" in x and "new file" in x for x in lines), out
        assert any(x.startswith(f"worktree {self.repo} ") and "stray" in x for x in lines), out
        assert (tree / "work-24-T1").read_text() == "edited" and (tree / "new file").exists()
        assert self.git(tree, "diff", "--cached", "--name-only") == ""

    def test_ac6_detached_worktree_with_loose_commits(self):
        clean, loose, gone = self.tmp / "clean", self.tmp / "loose", self.tmp / "gone"
        for tree in (clean, loose, gone):
            self.git(self.repo, "worktree", "add", "-q", "--detach", str(tree))
        self.commit(loose, {"x": "x\n"})
        shutil.rmtree(gone)  # a registration that a prune would drop
        out = self.sweep()
        assert f"worktree {loose} " in out and "1 commit on no branch or remote" in out, out
        assert f"worktree {clean} " not in out

    def test_ac6_stale_after_a_day(self):
        self.branch("old", date="2020-01-01T00:00:00Z")
        self.branch("new")
        out = self.sweep()
        assert "STALE" in self.line(out, "old") and "last commit" in self.line(out, "new")
        assert "STALE" not in self.line(out, "new")

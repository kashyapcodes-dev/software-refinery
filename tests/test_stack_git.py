"""#18: the stacked-PR git steps of close-milestone, rehearsed on a local bare remote."""
import os
import subprocess

import pytest

B1, B2, TOP = "sr/close-m-1-a", "sr/close-m-2-b", "sr/close-m"


class Repo:
    """A clone of a bare remote whose `main` only allows squash merges."""

    def __init__(self, path):
        self.path = path
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

    def git(self, *args, ok=True):
        """Run git; return stripped output, or the exit code when `ok` is False."""
        done = subprocess.run(["git", "-C", str(self.path), *args], env=self.env,
                              capture_output=True, text=True)
        if not ok:
            return done.returncode
        assert done.returncode == 0, (args, done.stderr, done.stdout)
        return done.stdout.strip()

    def commit(self, name, text):
        """Write one file and commit it; return the sha."""
        (self.path / name).write_text(text)
        self.git("add", name)
        self.git("commit", "-qm", name)
        return self.git("rev-parse", "HEAD")

    def push_main(self, name=None, text=None, squash=None):
        """Move remote `main` by a squash merge of `squash`, or an outside commit."""
        self.git("fetch", "-q", "origin")
        self.git("checkout", "-q", "--detach", "origin/main")
        if squash:
            self.git("merge", "--squash", "origin/" + squash)
            self.git("commit", "-qm", squash)
            sha = self.git("rev-parse", "HEAD")
        else:
            sha = self.commit(name, text)
        self.git("push", "-q", "origin", "HEAD:main")
        return sha

    def restack(self, cut, below, *targets, merged=None, close=False):
        """At `cut`: (ours-merge of a stack squash,) merge main, the head below (and close), push."""
        self.git("fetch", "-q", "origin")
        self.git("checkout", "-q", "--detach", cut)
        if merged:
            self.git("merge", "-q", "-s", "ours", "--no-edit", merged)
        self.git("merge", "-q", "--no-edit", "origin/main")
        if below:
            self.git("merge", "-q", "--no-edit", "origin/" + below)
        if close:
            self.git("merge", "-q", "--no-edit", "origin/" + TOP)
        for target in targets:
            self.git("push", "-q", "origin", "HEAD:refs/heads/" + target)

    def changed(self, branch):
        """Files a PR from `branch` to main would show."""
        self.git("fetch", "-q", "origin")
        return self.git("diff", "--name-only", f"origin/main...origin/{branch}").split()

    def same(self, a, b):
        return self.git("diff", "--quiet", a, b, ok=False) == 0


@pytest.fixture
def repo(tmp_path):
    """Two groups; `main` moved and was synced in after the first group's cut."""
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(tmp_path / "remote")], check=True)
    r = Repo(tmp_path / "work")
    subprocess.run(["git", "clone", "-q", str(tmp_path / "remote"), str(r.path)], check=True,
                   env=r.env, capture_output=True)
    r.git("checkout", "-qb", "main")
    r.commit("base", "base\n")
    r.git("push", "-q", "origin", "main")
    r.git("checkout", "-qb", "sr/key")
    r.cut = r.commit("a", "1\n2\n3\n")
    r.push_main("moved", "outside\n")
    r.git("checkout", "-q", "sr/key")
    r.git("merge", "-q", "--no-edit", "origin/main")
    r.commit("a", "1\n2\nthree\n")
    r.commit("b", "b\n")
    r.git("push", "-q", "origin", "HEAD:refs/heads/" + TOP)
    r.restack(r.cut, None, B1)
    r.restack("origin/" + TOP, B1, B2, TOP)
    return r


def test_ac3_top_equals_close_branch_and_each_head_holds_main(repo):
    repo.git("fetch", "-q", "origin")
    assert repo.same(f"origin/{B2}", f"origin/{TOP}")
    for head in (B1, B2):
        repo.git("merge-base", "--is-ancestor", "origin/main", f"origin/{head}")
    repo.git("merge-base", "--is-ancestor", f"origin/{B1}", f"origin/{B2}")
    assert repo.changed(B1) == ["a"]


def test_ac6_ac7_ac10_squash_guard_ours_then_final_tree(repo):
    approved = repo.git("rev-parse", f"origin/{B2}")
    repo.push_main(squash=B1)
    repo.git("fetch", "-q", "origin")
    assert repo.same("origin/main", f"origin/{B1}")
    repo.git("checkout", "-q", "--detach", f"origin/{B2}")
    repo.git("merge", "-q", "-s", "ours", "--no-edit", "origin/main")
    repo.git("push", "-q", "origin", f"HEAD:{B2}")
    assert repo.same(f"origin/{B2}", approved)
    assert repo.changed(B2) == ["a", "b"]
    diff = repo.git("diff", f"origin/main...origin/{B2}")
    assert "+three" in diff and "+1\n" not in diff
    repo.push_main(squash=B2)
    repo.git("fetch", "-q", "origin")
    assert repo.same("origin/main", approved)


def test_ac7_guard_fails_when_main_holds_outside_work(repo):
    repo.push_main(squash=B1)
    repo.push_main("foreign", "x\n")
    repo.git("fetch", "-q", "origin")
    assert not repo.same("origin/main", f"origin/{B1}")


def test_ac9_refresh_after_partial_merge_keeps_outside_change_out_of_the_diff(repo):
    lower = repo.git("rev-parse", f"origin/{B1}")
    squashed = repo.push_main(squash=B1)
    repo.push_main("foreign", "x\n")
    repo.git("fetch", "-q", "origin")
    assert repo.same(squashed, lower)
    repo.restack(f"origin/{B2}", None, B2, merged=squashed)
    assert repo.changed(B2) == ["a", "b"]
    assert repo.git("show", f"origin/{B2}:foreign") == "x"


def test_ac3_close_branch_edit_reaches_top_and_pushes_fast_forward(repo):
    repo.git("checkout", "-q", "--detach", "origin/" + TOP)
    repo.commit("devlog", "changes\n")
    repo.git("push", "-q", "origin", "HEAD:refs/heads/" + TOP)
    repo.restack(f"origin/{B2}", B1, B2, TOP, close=True)
    repo.git("fetch", "-q", "origin")
    assert repo.same(f"origin/{B2}", f"origin/{TOP}")
    assert "devlog" in repo.changed(B2)


def test_ac9_reapproval_after_outside_work_lets_the_next_pr_merge(repo):
    squashed = repo.push_main(squash=B1)
    repo.push_main("foreign", "x\n")
    repo.restack(f"origin/{B2}", None, B2, merged=squashed)
    noted = repo.git("rev-parse", "origin/main")
    assert not repo.same("origin/main", f"origin/{B1}")
    repo.git("fetch", "-q", "origin")
    assert repo.same("origin/main", noted)
    repo.git("checkout", "-q", "--detach", f"origin/{B2}")
    head = repo.git("rev-parse", "HEAD")
    repo.git("merge", "-q", "-s", "ours", "--no-edit", "origin/main")
    assert repo.git("rev-parse", "HEAD") == head
    repo.push_main(squash=B2)
    repo.git("fetch", "-q", "origin")
    assert repo.same("origin/main", head)

"""#37 AC-2/3/11..13: `scripts/sr push|land` publishing to a local bare `origin` with the real
gitleaks and a fake `gh`."""
import base64, hashlib, json, os, shutil, subprocess, sys

import pytest

from test_sr_land import GIT_ENV, LandCase, block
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

    @pytest.mark.parametrize("name, data", [
        (SECRET, "x\n"), (f"{SECRET}/conf", "x\n"), (f"d/{SECRET}", ""),
        (f"caf\u00e9\t{SECRET}", "x\n"), (SECRET, f"token = {SECRET}\n")],
        ids=["file", "directory", "empty-file", "quoted", "name-and-content"])
    @pytest.mark.parametrize("removed", [False, True], ids=["kept", "removed-later"])
    def test_ac11_a_secret_as_a_file_name_is_refused(self, name, data, removed):
        (self.repo / name).parent.mkdir(exist_ok=True)
        self.commit({name: data})
        if removed:
            (self.repo / name).unlink()
            self.commit({})
        self.assert_finding(self.refused("work"), "a file")

    def test_ac11_a_secret_as_a_renamed_to_name_is_refused(self):
        (self.repo / "base").rename(self.repo / SECRET)
        self.git("config", "diff.renames", "true")
        self.commit({})
        self.assert_finding(self.refused("work"), "a file name")

    def test_ac11_allowed_paths_cover_file_names(self):
        self.on_main({".gitleaksignore": "allow:github-pat:ghp_.*\n"})
        self.commit({SECRET: "x\n"})
        r = self.sr("work")
        assert r.returncode == 0, r.stderr

    @pytest.mark.parametrize("args", [(f"sr/{SECRET}",), ("work", f"sr/{SECRET}"),
                                      ("main", SECRET)],
                             ids=["own-name", "pushed-as", "no-new-commits"])
    def test_ac11_a_secret_as_the_branch_name_is_refused(self, args):
        self.git("branch", f"sr/{SECRET}")
        self.assert_finding(self.refused(*args), "the branch name")

    ALLOW_ALL = '[[rules]]\nid = "none"\nregex = "zzzzzzzz"\n'

    @pytest.mark.parametrize("var", ["GITLEAKS_CONFIG", "GITLEAKS_CONFIG_TOML"])
    def test_ac11_config_from_the_environment_is_ignored(self, var):
        (self.tmp / "allow.toml").write_text(self.ALLOW_ALL)
        self.commit({"conf": f"token = {SECRET}\n"})
        value = str(self.tmp / "allow.toml") if var == "GITLEAKS_CONFIG" else self.ALLOW_ALL
        self.assert_finding(self.refused("work", env={var: value}), "conf")

    @pytest.mark.parametrize("tracked", [False, True], ids=["untracked", "on-the-branch"])
    def test_ac11_config_in_the_checkout_is_ignored(self, tracked):
        self.commit({"conf": f"token = {SECRET}\n"})
        (self.repo / ".gitleaks.toml").write_text(self.ALLOW_ALL)
        if tracked:
            self.commit({})
        self.assert_finding(self.refused("work"), "conf")

    @pytest.mark.parametrize("tracked", [False, True], ids=["untracked", "on-the-branch"])
    def test_ac11_ignore_file_in_the_checkout_is_ignored(self, tracked):
        self.commit({"conf": f"token = {SECRET}\n"})
        sha = self.git("rev-parse", "HEAD")
        (self.repo / ".gitleaksignore").write_text(
            f"conf:github-pat:1\n{sha}:conf:github-pat:1\n")
        if tracked:
            self.commit({})
        self.assert_finding(self.refused("work"), "conf")

    @pytest.mark.parametrize("entry", ["conf:github-pat:2", "{sha}:conf:github-pat:2"],
                             ids=["any-commit", "one-commit"])
    def test_ac11_ignore_file_on_origin_main_accepts_a_false_positive(self, entry):
        self.commit({"conf": f"a\ntoken = {SECRET}\n"})
        sha = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        self.commit({".gitleaksignore": f"# known\n{entry.format(sha=sha)}\n"})
        self.git("push", "-q", "origin", "main")
        r = self.sr("work")
        assert r.returncode == 0, r.stderr

    # Built at run time, as SECRET is: what a recorded cassette and a go.sum hold.
    KEY = hashlib.sha256(b"request").hexdigest()
    FIXTURES = {
        f"tests/cassettes/{KEY}.json": f'{{\n  "key": "{KEY}"\n}}\n',
        "go.sum": "github.com/go-chi/jwtauth v1.2.0 h1:"
                  + base64.b64encode(hashlib.sha256(b"module").digest()).decode() + "\n"}
    ALLOW = ("# recorded fixtures\nallow:generic-api-key:tests/cassettes/[0-9a-f]{64}\\.json\n"
             "allow:generic-api-key:(.*/)?go\\.sum\n")

    def commit_fixtures(self, files):
        for name in files:
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        self.commit(files)

    def on_main(self, files):
        self.git("checkout", "-q", "main")
        self.commit(files)
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "work")

    def test_ac7_allowed_paths_on_origin_main_let_fixtures_through(self):
        self.on_main({".gitleaksignore": self.ALLOW})
        self.git("merge", "-q", "main")
        self.commit_fixtures(self.FIXTURES)
        r = self.sr("work")
        assert r.returncode == 0, r.stderr

    @pytest.mark.parametrize("where", ["branch", "untracked", "local-main"])
    def test_ac11_allowed_paths_elsewhere_are_ignored(self, where):
        self.commit_fixtures(self.FIXTURES)
        if where == "local-main":
            self.git("checkout", "-q", "main")
        (self.repo / ".gitleaksignore").write_text(self.ALLOW)
        if where != "untracked":
            self.commit({})
        out = self.refused("work")
        assert "go.sum" in out and f"{self.KEY}.json" in out, out
        assert "allow:<rule>:<path regex>" in out and "origin's main" in out, out

    @pytest.mark.parametrize("path, content", [
        ("conf", f"token = {SECRET}\n"),                          # another path
        ("tests/cassettes/x.json", f"token = {SECRET}\n"),        # not the whole pattern
        (f"tests/cassettes/{KEY}.json", f"token = {SECRET}\n")])  # another rule
    def test_ac11_an_allowed_path_accepts_only_its_rule_and_path(self, path, content):
        self.on_main({".gitleaksignore": self.ALLOW})
        self.commit_fixtures({path: content})
        self.assert_finding(self.refused("work"), path)

    def test_ac11_a_commit_message_cannot_be_allowed(self):
        self.on_main({".gitleaksignore": "allow:github-pat:.*\n"})
        self.commit({}, f"token = {SECRET}")
        self.assert_finding(self.refused("work"), "commit message")

    def test_ac11_an_unreadable_pattern_on_origin_main_is_refused(self):
        self.on_main({".gitleaksignore": "allow:github-pat:(\n"})
        self.commit({"conf": f"token = {SECRET}\n"})
        assert "allow:github-pat:(" in self.refused("work")

    @pytest.mark.parametrize("status, log", [(1, "ERR partial scan"), (2, "")],
                             ids=["logged", "exit-code"])
    def test_ac11_a_partial_scan_is_refused_despite_accepted_findings(self, status, log):
        self.on_main({".gitleaksignore": "conf:github-pat:1\n"})
        self.commit({"conf": "x\n"})
        shim = self.tmp / "bin" / "gitleaks"
        shim.parent.mkdir()
        shim.write_text(f"""#!/bin/sh
echo '[{{"RuleID": "github-pat", "File": "1/_", "StartLine": 1}}]'
echo '{log}' >&2
exit {status}
""")
        shim.chmod(0o755)
        out = self.refused("work", env={"PATH": f"{shim.parent}:{os.environ['PATH']}"})
        assert "secret scan failed" in out, out

    @pytest.mark.parametrize("key, value", [
        ("diff.noprefix", "true"), ("diff.mnemonicPrefix", "true"), ("color.diff", "always"),
        ("log.showSignature", "true"),
        ("i18n.logOutputEncoding", "UTF-16"), ("core.attributesFile", "{tmp}/attributes")])
    def test_ac11_git_config_does_not_hide_a_secret(self, key, value):
        (self.tmp / "attributes").write_text("* -diff\n")
        self.git("config", key, value.format(tmp=self.tmp))
        self.commit({"conf": f"token = {SECRET}\n"})
        self.assert_finding(self.refused("work"), "conf")

    @pytest.mark.parametrize("key, value, extra", [
        ("diff.interHunkContext", "10", None), (None, None, {"GIT_DIFF_OPTS": "--unified=3"}),
        (None, None, {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "diff.interHunkContext",
                      "GIT_CONFIG_VALUE_0": "10"}),
        ("diff.suppressBlankEmpty", "true", {"GIT_DIFF_OPTS": "--unified=3"}),
        ("core.bigFileThreshold", "1", None),
        ("diff.ignoreSubmodules", "all", None)],
        ids=["interhunk", "diff-opts", "env-config", "blank-context", "big-file",
             "submodules"])
    def test_ac11_context_lines_do_not_end_the_scan(self, key, value, extra):
        self.git("checkout", "-q", "main")
        self.commit({"conf": "a\nb\n\nc\nd\n"})
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "-B", "work")
        if key:
            self.git("config", key, value)
        self.commit({"conf": f"new\na\nb\n\nc\ntoken = {SECRET}\nd\n"})
        self.assert_finding(self.refused("work", env=extra), "conf")

    @pytest.mark.parametrize("damage", [
        "s/^+token.*/?/", "/^+token/d", "s/^@@ .*/@@@ -1 -1 +1 @@@/",
        "s/^diff --git.*/Binary files differ/"],
        ids=["unknown-line", "short-hunk", "combined-hunk", "unknown-header"])
    def test_ac11_output_the_scanner_cannot_read_is_refused(self, damage):
        self.commit({"conf": f"token = {SECRET}\n"})
        shim = self.tmp / "bin" / "git"
        shim.parent.mkdir()
        shim.write_text(f"""#!/bin/sh
case " $* " in
*" diff-tree "*) '{shutil.which("git")}' "$@" | sed '{damage}' ;;
*) exec '{shutil.which("git")}' "$@" ;;
esac
""")
        shim.chmod(0o755)
        out = self.refused("work", env={"PATH": f"{shim.parent}:{os.environ['PATH']}"})
        assert "could not read" in out, out

    def test_ac11_graft_file_does_not_hide_a_commit(self):
        self.commit({"conf": f"{SECRET}\n"})
        secret = self.git("rev-parse", "HEAD")
        self.commit({"conf": "x\n"})
        grafts = self.tmp / "grafts"
        grafts.write_text(f"{self.git('rev-parse', 'HEAD')} {self.git('rev-parse', 'main')}\n")
        assert secret[:12] in self.refused("work", env={"GIT_GRAFT_FILE": str(grafts)})

    @pytest.mark.parametrize("path", [
        "vendor/github.com/x/conf", "node_modules/x/conf", "package-lock.json", "poetry.lock",
        "yarn.lock", "gradlew", "logo.png", "paper.pdf", "data.bin", "app.min.js", "go.sum",
        "gitleaks.toml", "a dir/q\"uote.svg"])
    def test_ac11_secret_under_a_default_allowlisted_path(self, path):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        self.commit({path: f"token = {SECRET}\n"})
        self.assert_finding(self.refused("work"), os.path.basename(path).split('"')[-1])

    def test_ac11_path_specific_rule_under_an_allowlisted_directory(self):
        (self.repo / "node_modules").mkdir()
        self.commit({"node_modules/nuget.config":
                     '<add key="Password" value="hT7$kq2LmZ9x" />\n'})
        out = self.refused("work")
        assert "nuget-config-password" in out, out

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

    def test_ac7_branch_forked_from_earlier_held_work_is_refused(self):
        self.git("checkout", "-q", "-b", "held")
        self.commit({"a": "a\n"})
        self.git("branch", "fork")
        self.commit({"b": "b\n"})
        self.git("config", "branch.held.srpublish", "false")
        self.git("checkout", "-q", "fork")
        self.commit({"c": "c\n"})
        for push in (["fork"], ["fork", "other"]):
            assert "held" in self.refused(*push)

    def test_ac7_branch_sharing_only_main_history_with_a_held_one_is_published(self):
        self.commit({"old": "o\n"})
        self.git("push", "-q", "origin", "work:main")
        self.git("checkout", "-q", "-b", "held")
        self.commit({"a": "a\n"})
        self.git("config", "branch.held.srpublish", "false")
        self.git("checkout", "-q", "work")
        self.commit({"b": "b\n"})
        r = self.sr("work")
        assert r.returncode == 0, r.stderr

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


def latin1_commit(case, repo):
    """A commit in `repo` whose message is ISO-8859-1, as is git's output from then on."""
    case.git(repo, "config", "i18n.commitEncoding", "ISO-8859-1")
    (case.tmp / "message").write_bytes("feat: caf\u00e9".encode("latin-1"))
    (repo / "latin").write_text("l\n")
    case.git(repo, "add", "latin")
    case.git(repo, "commit", "-q", "-F", str(case.tmp / "message"))


class TestLandPublishes(LandCase):
    def land(self, id="24-T1", files=None):
        start = "sr/24" if self.git(self.repo, "branch", "--list", "sr/24") else "main"
        self.worktree(id, files, start)
        return self.again(id)

    def again(self, id="24-T1"):
        before = self.git(self.origin, "rev-parse", "main")
        r = self.sr("land", id)
        assert r.returncode == 0 and f"landed " in r.stdout, r
        assert self.git(self.origin, "rev-parse", "main") == before
        return r

    def published(self):
        """Tip of the milestone branch on origin, or "" if it is not there."""
        return self.git(self.origin, "for-each-ref", "--format=%(objectname)", "refs/heads/sr/24")

    def data(self):
        return json.loads(self.db.read_text())

    def prs(self):
        return self.data().get("prs", [])

    def seed(self, **more):
        self.db.write_text(json.dumps({**self.data(), **more}))

    def pr(self, head, state="open", **more):
        return {"number": 500, "head": head, "state": state, **more}

    def test_ac2_ac3_two_landings_one_draft_pr_with_two_commits(self):
        self.tasks(block(1), block(2))
        r = self.land("24-T1")
        assert self.published() == self.target() and "not published" not in r.stdout, r
        (first,) = self.prs()
        assert first == {"number": 500, "state": "open", "head": "sr/24", "base": "main",
                         "draft": True, "title": "feat: t1", "body": "Refs #24\n\nApproval: required (draft, not reviewed or QA'd yet)"}
        self.land("24-T2")
        assert self.published() == self.target() and self.prs() == [first]
        assert self.git(self.origin, "log", "--format=%s", "main..sr/24") == "feat: t2\nfeat: t1"

    def test_ac11_secret_lands_but_is_not_published(self):
        r = self.land(files={"conf": f"token = {SECRET}\n"})
        assert "not published: secrets found" in r.stdout, r
        assert SECRET not in r.stdout + r.stderr
        assert self.git(self.repo, "show", "sr/24:conf") and not self.published()
        assert not self.prs()

    def test_ac2_gh_failure_is_reported_and_a_rerun_retries(self):
        self.seed(pr_error=True)
        r = self.land()
        assert "not published: gh pr failed" in r.stdout, r
        assert "state: done" in self.data()["comments"][0]["body"] and not self.prs()
        self.seed(pr_error=False)
        self.again()
        assert [p["head"] for p in self.prs()] == ["sr/24"]

    def test_ac2_rejected_push_still_lands(self):
        self.git(self.repo, "switch", "-qc", "other")
        self.commit(self.repo, {"theirs": "t\n"})
        self.git(self.repo, "push", "-q", "origin", "other:sr/24")
        self.git(self.repo, "switch", "-q", "main")
        theirs = self.published()
        r = self.land()
        assert "not published:" in r.stdout and "rejected" in r.stdout, r
        assert self.published() == theirs and not self.prs()

    @pytest.mark.parametrize("seeded", [("sr/24", "closed"), ("sr/24", "open"),
                                        ("sr/close-24-m1-1-core", "open")],
                             ids=["closed-pr", "open-pr", "open-stack"])
    def test_ac3_no_second_pr(self, seeded):
        self.seed(prs=[self.pr(*seeded)])
        self.land()
        assert self.published() == self.target() and self.prs() == [self.pr(*seeded)]

    @pytest.mark.parametrize("other", [{"head": "sr/24", "fork": True},
                                       {"head": "sr/close-240-m1-1-core"},
                                       {"head": "sr/close-24-m1-1-core", "state": "closed"}],
                             ids=["fork", "other-key", "closed-stack"])
    def test_ac2_unrelated_pr_does_not_stop_the_draft(self, other):
        self.seed(prs=[{**self.pr("x"), **other}])
        self.land()
        assert [p["head"] for p in self.prs()][1:] == ["sr/24"]

    @pytest.mark.parametrize("secret", [False, True], ids=["published", "not-published"])
    def test_ac3_task_branch_pr_closes_only_once_the_milestone_is_published(self, secret):
        tree = self.worktree(files={"conf": f"token = {SECRET}\n"} if secret else None)
        self.git(tree, "push", "-q", "origin", "sr/24-T1")
        self.seed(prs=[self.pr("sr/24-T1")])
        self.again()
        task = self.prs()[0]
        assert task["state"] == ("open" if secret else "closed")
        assert [self.target() in c for c in task.get("comments", [])] == ([] if secret else [True])
        assert self.git(self.origin, "for-each-ref", "refs/heads/sr/24-T1")

    def test_ac2_non_utf8_commit_message_is_published(self):
        self.worktree()
        tree = self.tmp / "repo-wt" / "24-T1"
        latin1_commit(self, tree)
        self.again()
        assert self.published() == self.target() and [p["head"] for p in self.prs()] == ["sr/24"]

    def test_ac2_milestone_on_main_publishes_nothing(self):
        self.commit(self.repo, {"old": "o\n"}, "feat: old\n\nTask: 24-T9\n")
        self.worktree()
        refs = self.git(self.origin, "for-each-ref")
        r = self.again()
        assert "published" not in r.stdout
        assert self.git(self.origin, "for-each-ref") == refs and not self.prs()

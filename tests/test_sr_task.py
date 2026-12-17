"""#24 AC-1/2/5: `scripts/sr task show|state|note` against temp repos and a fake `gh`."""
import json, os, subprocess, sys
from pathlib import Path

import pytest

SR = Path(__file__).resolve().parent.parent / "scripts" / "sr"
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)

# Serves the issue in $FAKE_GH; "page"/"delay"/"drop" in that file shape its behaviour.
FAKE_GH = r'''
import fcntl, json, os, subprocess, sys, time
path, args = os.environ["FAKE_GH"], sys.argv[1:]

def locked(change=None):
    with open(path + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with open(path) as f:
            data = json.load(f)
        if change:
            change(data)
            with open(path, "w") as f:
                json.dump(data, f)
        return data

def data_pr(url):
    """True for a comment on a pull request (numbered from 500), not on the spec issue."""
    parts = url.split("/")
    return parts[-1] == "comments" and int(parts[-2]) >= 500

def who(login):
    return {"login": login} if login else None

def node(c):
    return {"fullDatabaseId": str(c["id"]), "body": c["body"],
            "author": who(c["author"]), "editor": who(c.get("editor"))}

if args[:2] == ["repo", "view"]:
    print(json.dumps({"name": "proj", "owner": {"login": "boss"}}))
elif args[:2] == ["api", "graphql"]:
    fields = dict(a.split("=", 1) for a in args[2:] if "=" in a)
    data = locked()
    time.sleep(data.get("delay", 0))
    size, start = data.get("page", 100), int(fields.get("after", 0))
    end = start + size
    issue = {"body": data["body"], "author": who(data["author"]), "editor": who(data.get("editor")),
             "comments": {"pageInfo": {"hasNextPage": end < len(data["comments"]), "endCursor": str(end)},
                          "nodes": [node(c) for c in data["comments"][start:end]]}}
    print(json.dumps({"data": {"repository": {"issue": issue}}}))
elif args[:2] == ["pr", "list"]:
    opts = dict(zip(args[2::2], args[3::2]))
    data = locked()
    if data.get("pr_error"):
        sys.exit("HTTP 502")
    state = opts.get("--state", "open")

    def oid(p):
        """The PR's recorded head, else the branch's tip on $FAKE_ORIGIN."""
        if "oid" in p or "FAKE_ORIGIN" not in os.environ:
            return p.get("oid", "")
        return subprocess.run(["git", "-C", os.environ["FAKE_ORIGIN"], "rev-parse", "-q",
                               "--verify", "refs/heads/" + p["head"]],
                              capture_output=True, text=True).stdout.strip()

    print(json.dumps([{"number": p["number"], "headRefName": p["head"], "headRefOid": oid(p),
                       "state": p["state"].upper(), "isCrossRepository": p.get("fork", False)}
                      for p in data.get("prs", [])
                      if opts.get("--head", p["head"]) == p["head"]
                      and state in ("all", p["state"])]))
elif args[:2] == ["api", "-X"] and ("/pulls" in args[3] or data_pr(args[3])):
    method, url = args[2], args[3]
    sent = json.load(sys.stdin)

    def change(data):
        prs = data.setdefault("prs", [])
        if url.endswith("/pulls"):
            prs.append({**sent, "number": 500 + len(prs), "state": "open"})
            return
        number = int(url.removesuffix("/comments").rsplit("/", 1)[1])
        pr = next(p for p in prs if p["number"] == number)
        if url.endswith("/comments"):
            pr.setdefault("comments", []).append(sent["body"])
        else:
            pr.update(sent)
    locked(change)
    print("{}")
elif args[:2] == ["api", "-X"]:
    method, url = args[2], args[3]
    body = json.load(sys.stdin)["body"]

    def change(data):
        if data.get("drop"):
            return
        if method == "PATCH":
            next(c for c in data["comments"] if url.endswith("/%d" % c["id"]))["body"] = body
        else:
            data["comments"].append({"id": 900 + len(data["comments"]), "author": "boss", "body": body})
    locked(change)
    print("{}")
else:
    sys.exit("unexpected gh call")
'''

TASKS = """<!-- sr:tasks -->
## Tasks

### T1 first
commit: `feat: one`
covers: AC-1, AC-3
do:
```
### T2 fenced heading
state: fenced
```
done_when: `true`
state: todo

### T2 second
covers: AC-2
state: todo
"""

SPEC = """<!-- sr:spec -->
## Acceptance criteria
- AC-1: alpha
  continued alpha
- AC-2: beta
- AC-3: gamma
- AC-13: thirteen
"""


def comment(id, body, author="boss", **more):
    return {"id": id, "body": body, "author": author, **more}


class TestTask:
    @pytest.fixture(autouse=True)
    def env(self, tmp_path):
        tmp = tmp_path.resolve()
        self.repo, self.db = tmp / "repo", tmp / "gh.json"
        (self.repo / ".refinery" / "24").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], env=ENV, check=True)
        self.spec_file("tracker: github\nspec_issue: 24\n")
        bin = tmp / "bin"
        bin.mkdir()
        (bin / "gh").write_text(f"#!{sys.executable}\n{FAKE_GH}")
        (bin / "gh").chmod(0o755)
        self.env = {**ENV, "PATH": f"{bin}{os.pathsep}{ENV['PATH']}", "HOME": str(tmp / "home"),
                    "FAKE_GH": str(self.db)}
        self.issue(comment(1, SPEC), comment(2, TASKS),
                   comment(3, "T1 · sr-coder · mine"), comment(4, "24-T1 · sr-reviewer · qualified"),
                   comment(5, "T2 · sr-coder · other task"))

    def spec_file(self, front):
        (self.repo / ".refinery/24/spec.md").write_text(f"---\n{front}---\n# S\n")

    def issue(self, *comments, **more):
        self.db.write_text(json.dumps({"body": "idea", "author": "boss",
                                       "comments": list(comments), **more}))

    def set(self, **more):
        self.db.write_text(json.dumps({**self.data(), **more}))

    def data(self):
        return json.loads(self.db.read_text())

    def body(self, id=2):
        return next(c for c in self.data()["comments"] if c["id"] == id)["body"]

    def start(self, *args):
        return subprocess.Popen([sys.executable, str(SR), "-C", str(self.repo), "task", *args],
                                env=self.env, cwd=self.db.parent, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)

    def sr(self, *args):
        p = self.start(*args)
        out, err = p.communicate(timeout=60)
        return subprocess.CompletedProcess(args, p.returncode, out, err)

    def ok(self, *args):
        r = self.sr(*args)
        assert r.returncode == 0, r.stderr
        return r.stdout

    def refused(self, *args, why=""):
        before = self.data()
        r = self.sr(*args)
        assert r.returncode == 1 and why in r.stderr, (r.returncode, r.stderr)
        assert "Traceback" not in r.stderr
        assert self.data() == before
        return r

    def test_ac1_show_prints_only_block_its_notes_and_covered_acs(self):
        out = self.ok("show", "24-T1")
        for want in ("### T1 first", "### T2 fenced heading", "state: todo", "mine", "qualified",
                     "AC-1: alpha", "continued alpha", "AC-3: gamma"):
            assert want in out, want
        for unwanted in ("### T2 second", "other task", "beta", "thirteen"):
            assert unwanted not in out, unwanted

    def test_25_ac2_blank_line_keeps_the_indented_rest_of_an_ac(self):
        spec = ("<!-- sr:spec -->\n- AC-1: alpha\n\n  second paragraph\n\n- AC-2: beta\n\n"
                "  not covered\n\n- AC-3: gamma\n\nUnindented prose.\n")
        self.issue(comment(1, spec), comment(2, TASKS))
        out = self.sr("show", "24-T1").stdout
        assert out.rstrip("\n").endswith(
            "Acceptance criteria:\n- AC-1: alpha\n\n  second paragraph\n- AC-3: gamma")

    def test_25_ac2_covered_ac_with_no_line_is_reported(self):
        self.issue(comment(1, "<!-- sr:spec -->\n- AC-1: alpha\n"), comment(2, TASKS))
        out = self.sr("show", "24-T1")
        assert out.returncode == 0, out.stderr
        assert "- AC-1: alpha\nAC-3: not found, read .refinery/24/spec.md" in out.stdout

    def test_ac1_spec_falls_back_to_owner_issue_body(self):
        self.issue(comment(2, TASKS), body="- AC-1: from body")
        assert "from body" in self.ok("show", "24-T1")

    @pytest.mark.parametrize("newline", ["\n", "\r\n"])
    def test_ac1_state_changes_only_that_value(self, newline):
        body = TASKS.replace("\n", newline)
        self.issue(comment(2, body))
        self.ok("state", "24-T2", "doing")
        head, _, tail = body.rpartition("state: todo")
        assert self.body() == head + "state: doing" + tail

    def test_ac1_state_skips_fenced_state_line(self):
        self.ok("state", "24-T1", "review")
        assert self.body() == TASKS.replace("state: todo", "state: review", 1)

    def test_ac1_note_adds_one_comment(self):
        self.ok("note", "24-T1", "sr-coder", "did it")
        assert self.data()["comments"][-1]["body"] == "24-T1 · sr-coder · did it"
        assert self.body() == TASKS

    def test_ac1_unknown_task_or_state_changes_nothing(self):
        self.refused("state", "24-T9", "doing", why="T9")
        self.refused("note", "24-T9", "w", "x", why="T9")
        self.refused("show", "24-T9", why="T9")
        before = self.data()
        assert self.sr("state", "24-T1", "finished").returncode == 2
        assert self.sr("show", "../x-T1").returncode == 2
        assert self.data() == before

    def test_ac1_block_without_state_line_refuses(self):
        self.issue(comment(2, "<!-- sr:tasks -->\n### T1 x\n"))
        self.refused("state", "24-T1", "doing", why="state")

    @pytest.mark.parametrize("extra", ["### T1 again\nstate: todo\n", "### T3 x\nstate: todo\nstate: done\n"])
    def test_ac1_duplicate_id_or_field_refuses(self, extra):
        self.issue(comment(2, TASKS + extra))
        self.refused("state", "24-T3" if "T3" in extra else "24-T1", "doing", why="duplicate")

    def test_local_or_missing_spec_file_refuses(self):
        self.spec_file("tracker: local\n")
        self.refused("show", "24-T1", why="local")
        self.refused("show", "99-T1", why="spec.md")

    def test_ac2_concurrent_state_writes_both_survive(self):
        self.set(delay=0.3)
        both = [self.start("state", f"24-T{n}", "doing") for n in (1, 2)]
        for p in both:
            assert p.wait(timeout=60) == 0, p.stderr.read()
        assert self.body().count("state: doing") == 2

    def test_ac2_dropped_write_exits_1(self):
        self.set(drop=True)
        self.refused("state", "24-T1", "doing", why="not kept")

    def test_ac5_untrusted_text_is_never_shown_or_parsed(self):
        evil = TASKS.replace("first", "SENTINEL").replace("`true`", "`SENTINEL`")
        self.issue(comment(10, evil, author="mallory"),
                   comment(11, evil, editor="collaborator"),
                   comment(12, "T1 · x · SENTINEL", author="mallory"),
                   comment(13, "<!-- sr:spec -->\n- AC-1: SENTINEL", author="mallory"),
                   comment(14, "SENTINEL", author=None),
                   comment(2, TASKS, editor="boss"), body="- AC-1: SENTINEL", author="mallory")
        r = self.sr("show", "24-T1")
        assert r.returncode == 0, r.stderr
        assert "SENTINEL" not in r.stdout + r.stderr

    def test_ac5_issue_body_edited_by_non_owner_is_dropped(self):
        self.issue(comment(2, TASKS), body="- AC-1: SENTINEL", editor="collaborator")
        assert "SENTINEL" not in self.ok("show", "24-T1")

    def test_ac5_reads_every_comment_page(self):
        self.set(page=1)
        assert "qualified" in self.ok("show", "24-T1")

    def test_ac5_no_owner_tasks_comment_refuses(self):
        self.issue(comment(10, TASKS, author="mallory"))
        r = self.refused("show", "24-T1", why="Tasks comment")
        assert "fenced" not in r.stdout + r.stderr

    def test_ac5_two_owner_tasks_comments_refuse(self):
        self.issue(comment(2, TASKS), comment(3, TASKS))
        self.refused("show", "24-T1", why="Tasks comment")

    def test_ac1_spec_file_may_start_with_the_spec_marker(self):
        path = self.repo / ".refinery/24/spec.md"
        path.write_text("<!-- sr:spec -->\n" + path.read_text())
        assert "### T1" in self.ok("show", "24-T1")

"""#45 AC-4/9/11: githits_eval harness skeleton (tasks file, plan, dry-run, guards)."""
import importlib.util, json, subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "githits_eval.py"
spec = importlib.util.spec_from_file_location("githits_eval", SCRIPT)
ge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ge)


def task(i, **kw):
    t = {"id": f"t{i}", "repo": f"https://github.com/o/r{i}", "base": "abc123",
         "prompt": f"do thing {i}", "check": "pytest -q", "acs": ["AC-1"]}
    t.update(kw)
    return t


def write(tmp_path, n=12, runs=3, **kw):
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps({"runs": runs, "tasks": [task(i, **kw) for i in range(n)]}))
    return p


def test_ac4_three_runs_per_task_per_arm_within_cap(tmp_path):
    cells = ge.plan(ge.load_tasks(write(tmp_path)))
    assert len(cells) == 72
    for t in range(12):
        for arm in ("baseline", "githits"):
            assert sorted(c["run"] for c in cells if c["task"] == f"t{t}" and c["arm"] == arm) == [1, 2, 3]


def test_ac4_arms_interleaved(tmp_path):
    cells = ge.plan(ge.load_tasks(write(tmp_path, n=2)))
    assert [c["arm"] for c in cells[:4]] == ["baseline", "githits", "baseline", "githits"]


def test_ac4_thirteen_tasks_refused(tmp_path):
    with pytest.raises(ge.PlanError, match="13"):
        ge.plan(ge.load_tasks(write(tmp_path, n=13)))


def test_ac4_runs_over_cap_refused(tmp_path):
    with pytest.raises(ge.PlanError, match="72"):
        ge.plan(ge.load_tasks(write(tmp_path, n=12, runs=4)))


def test_ac9_secret_in_prompt_rejected(tmp_path):
    p = write(tmp_path, n=1)
    d = json.loads(p.read_text())
    d["tasks"][0]["prompt"] = "use key sk-ant-abcdefghijklmnopqrstuvwx"
    p.write_text(json.dumps(d))
    with pytest.raises(ge.PlanError, match="secret"):
        ge.plan(ge.load_tasks(p))


@pytest.mark.parametrize("repo", ["git@github.com:o/r.git", "file:///tmp/x", "https://user:tok@github.com/o/r", "/local/path"])
def test_ac9_non_public_repo_url_rejected(tmp_path, repo):
    with pytest.raises(ge.PlanError, match="repo"):
        ge.plan(ge.load_tasks(write(tmp_path, n=1, repo=repo)))


def test_ac9_ls_remote_anonymous_public(monkeypatch):
    seen = {}

    def run(cmd, **kw):
        seen["cmd"], seen["env"] = cmd, kw.get("env")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(ge.subprocess, "run", run)
    assert ge.is_public("https://github.com/o/r") is True
    assert seen["cmd"][:2] == ["git", "ls-remote"]
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
    monkeypatch.setattr(ge.subprocess, "run", lambda c, **k: subprocess.CompletedProcess(c, 128, "", "denied"))
    assert ge.is_public("https://github.com/o/private") is False


def test_ac11_dry_run_lists_plan_no_subprocess_no_writes(tmp_path, monkeypatch, capsys):
    p = write(tmp_path, n=2)
    monkeypatch.chdir(tmp_path)
    before = sorted(x.name for x in tmp_path.iterdir())

    def boom(*a, **k):
        raise AssertionError("subprocess called")

    monkeypatch.setattr(ge.subprocess, "run", boom)
    monkeypatch.setattr(ge.subprocess, "Popen", boom)
    assert ge.main(["--dry-run", "--tasks", str(p)]) == 0
    out = capsys.readouterr().out
    assert "12 runs" in out and "t0" in out and "githits" in out
    assert sorted(x.name for x in tmp_path.iterdir()) == before


def test_main_without_dry_run_not_implemented_yet(tmp_path):
    assert ge.main(["--tasks", str(write(tmp_path, n=1))]) != 0

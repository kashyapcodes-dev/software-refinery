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


# ---- T2: verdict, stats, report (AC-7, AC-8, AC-9) ----

def row(task_id, arm, run, tokens=100, cost=1.0, ok=True):
    """Ledger row whose token total is exactly `tokens` (in+out+cache read+cache write)."""
    return {"task": task_id, "arm": arm, "run": run, "input_tokens": tokens - 6,
            "output_tokens": 3, "cache_read_tokens": 2, "cache_write_tokens": 1,
            "cost_usd": cost, "ac_pass": ok}


def arm_rows(arm, tokens, passes=(True,), cost=1.0, task_id="t0"):
    return [row(task_id, arm, i + 1, tokens, cost, ok) for i, ok in enumerate(passes)]


def test_ac7_tokens_sum_all_four_kinds():
    assert ge.total_tokens(row("t", "baseline", 1, tokens=100)) == 100


def test_ac7_stats_median_cost_pass_rate():
    rows = [row("t", "baseline", i, tokens=t, cost=c, ok=ok)
            for i, (t, c, ok) in enumerate([(10, 1.0, True), (30, 3.0, False), (20, 2.0, True)])]
    s = ge.arm_stats(rows, "baseline")
    assert (s["n"], s["median_tokens"], s["median_cost"]) == (3, 20, 2.0)
    assert s["pass_rate"] == pytest.approx(2 / 3)


def test_ac7_median_even_count():
    rows = [row("t", "githits", i, tokens=t) for i, t in enumerate([10, 20, 30, 40])]
    assert ge.arm_stats(rows, "githits")["median_tokens"] == 25


def test_ac7_stats_empty_arm_is_defined():
    s = ge.arm_stats([], "githits")
    assert s["n"] == 0 and s["median_tokens"] is None and s["pass_rate"] is None


def test_ac7_pct_change():
    assert ge.pct_change(100, 85) == pytest.approx(-15.0)
    assert ge.pct_change(100, 110) == pytest.approx(10.0)
    assert ge.pct_change(0, 5) is None


# Boundary table for AC-8: (baseline tokens, githits tokens, base passes, gh passes, result)
VERDICTS = [
    (100, 85, (True,) * 3, (True,) * 3, "adopt"),            # exactly 15% down
    (100, 84, (True,) * 3, (True,) * 3, "adopt"),
    (100, 86, (True,) * 3, (True,) * 3, "inconclusive"),     # just under 15%
    (100, 95, (True,) * 3, (True,) * 3, "inconclusive"),     # exactly 5% down
    (100, 96, (True,) * 3, (True,) * 3, "reject"),           # just under 5%
    (100, 120, (True,) * 3, (True,) * 3, "reject"),          # tokens up
    (100, 50, (True,) * 3, (True, True, False), "reject"),   # big saving but pass drop
    (100, 90, (True,) * 3, (True, True, False), "reject"),   # inconclusive band but drop
    (100, 80, (True, True, False), (True,) * 3, "adopt"),    # better pass rate
    (100, 80, (True, False), (True, False), "adopt"),        # equal pass rate
]


@pytest.mark.parametrize("b,g,bp,gp,expected", VERDICTS)
def test_ac8_verdict_boundaries(b, g, bp, gp, expected):
    rows = arm_rows("baseline", b, bp) + arm_rows("githits", g, gp)
    result, rule = ge.verdict(ge.arm_stats(rows, "baseline"), ge.arm_stats(rows, "githits"))
    assert result == expected
    assert rule  # every verdict names the rule it applied


def test_ac8_verdict_inconclusive_suggests_rerun():
    rows = arm_rows("baseline", 100) + arm_rows("githits", 90)
    _, rule = ge.verdict(ge.arm_stats(rows, "baseline"), ge.arm_stats(rows, "githits"))
    assert "rerun" in rule.lower()


def test_ac8_verdict_without_data_is_inconclusive():
    result, _ = ge.verdict(ge.arm_stats([], "baseline"), ge.arm_stats([], "githits"))
    assert result == "inconclusive"


def test_ac8_thresholds_match_frozen_experiment_file():
    frozen = (Path(__file__).resolve().parent.parent / "experiments" / "45.md").read_text()
    assert "at least 15%" in frozen and "5-15%" in frozen and "under 5%" in frozen
    assert (ge.ADOPT_PCT, ge.INCONCLUSIVE_PCT) == (15, 5)


def sample_tasks():
    return {"runs": 3, "tasks": [
        {**task(0), "acs": ["AC-1", "AC-2"], "base": "deadbeef"},
        {**task(1), "sanity": True, "base": "cafe1234"},
    ]}


META = dict(version="1.2.3", model="claude-sonnet-5-5", date="2026-12-18")


def sample_rows():
    return (arm_rows("baseline", 100, (True, True, True)) + arm_rows("githits", 80, (True, True, True), cost=0.5)
            + arm_rows("baseline", 1000, task_id="t1") + arm_rows("githits", 1, task_id="t1"))


def test_ac7_report_contents():
    md = ge.build_report(sample_rows(), sample_tasks(), **META)
    for needle in ("1.2.3", "claude-sonnet-5-5", "2026-12-18", "baseline", "githits",
                   "-20.0%", "100", "80", "100%", "deadbeef", "AC-1, AC-2", "t0"):
        assert needle in md, needle
    assert "tokens = input + output + cache read + cache write" in md


def test_ac7_report_sanity_tasks_separate_from_main_stats():
    md = ge.build_report(sample_rows(), sample_tasks(), **META)
    main, _, sanity = md.partition("## Sanity")
    assert "t1" in sanity and "cafe1234" in sanity
    assert "cafe1234" not in main
    assert "-20.0%" in main  # sanity rows (1000 -> 1) did not leak into the headline


def test_ac8_report_names_rule_and_version_scope():
    md = ge.build_report(sample_rows(), sample_tasks(), **META)
    assert "adopt" in md.lower()
    assert "15%" in md
    assert "valid only for GitHits 1.2.3" in md


def test_ac9_report_privacy_note():
    md = ge.build_report(sample_rows(), sample_tasks(), **META)
    assert "queries leave the machine" in md.lower()


def test_report_partial_banner_only_when_partial():
    full = ge.build_report(sample_rows(), sample_tasks(), **META)
    part = ge.build_report(sample_rows(), sample_tasks(), partial_reason="rate limited", **META)
    assert "PARTIAL" not in full
    assert "PARTIAL" in part and "rate limited" in part


def test_report_with_no_rows_is_valid_and_inconclusive():
    md = ge.build_report([], sample_tasks(), partial_reason="no runs", **META)
    assert "inconclusive" in md.lower() and "PARTIAL" in md


def test_report_path_constant():
    assert ge.REPORT_PATH == Path("docs/experiments/githits.md")
# --- #45-T6: the curated tasks file (AC-1, AC-9) ---
TASKS_FILE = Path(__file__).resolve().parent.parent / "experiments" / "githits-tasks.json"


def curated():
    return json.loads(TASKS_FILE.read_text())["tasks"]


def test_ac1_main_set_is_10_to_15_with_base_and_acs():
    main = [t for t in curated() if not t.get("sanity")]
    assert 10 <= len(main) <= 15
    for t in main:
        assert len(t["base"]) == 40 and t["acs"], t["id"]


def test_ac1_sanity_tasks_at_most_3_and_separate():
    sanity = [t for t in curated() if t.get("sanity")]
    assert len(sanity) <= 3


def test_ac1_ids_unique_and_fields_present():
    ts = curated()
    assert len({t["id"] for t in ts}) == len(ts)
    ge.load_tasks(TASKS_FILE)  # required fields


def test_ac9_curated_file_passes_guards_and_plans_within_cap():
    cells = ge.plan(ge.load_tasks(TASKS_FILE))
    assert len(cells) <= 72
    for t in curated():
        assert ge.PUBLIC_REPO_RE.match(t["repo"]) and not ge.SECRET_RE.search(json.dumps(t))

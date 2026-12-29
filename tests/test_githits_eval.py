"""#45 AC-3/4/5/9/11: githits_eval harness (tasks file, plan, dry-run, guards, execute).

Verified against `claude --help` (2026-12-18), no model call: `-p`, `--model`,
`--output-format json`, `--max-budget-usd`, `--mcp-config <files>` + `--strict-mcp-config`
(ignore all other MCP sources), `--agents <json-or-file>` (a file path is allowed with `--print`),
`--agent`, `--session-id <uuid>`, `--permission-mode`. Not verifiable without spend: that the
`--agents` JSON honours `mcpServers` for the agent (documented for subagent definitions).
"""
import importlib.util, json, os, stat, subprocess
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


def test_main_real_run_calls_run_experiment(tmp_path, monkeypatch):
    seen = {}

    def fake(tasks, cells, **kw):
        seen["n"] = len(cells)
        return [], "cap"

    monkeypatch.setattr(ge, "run_experiment", fake)
    monkeypatch.setattr(ge, "probe_transport", lambda: {"transport": "hosted", "server": {}, "summary": "ok"})
    monkeypatch.chdir(tmp_path)
    assert ge.main(["--tasks", str(write(tmp_path, n=1))]) == 1  # partial run exits nonzero
    assert seen["n"] == 6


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


# ---- execute (AC-3, AC-5): fake `claude` on PATH, temp git repo ----

FAKE = """#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
mcp = json.load(open(a[a.index("--mcp-config") + 1]))
ag = json.load(open(a[a.index("--agents") + 1]))
open(os.environ["FAKE_LOG"], "a").write(json.dumps({"argv": a, "cwd": os.getcwd(), "mcp": mcp, "agents": ag}) + "\\n")
open("made.txt", "w").write("edit")
print(json.dumps({"is_error": False, "total_cost_usd": 0.25, "duration_ms": 5,
  "usage": {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": 300,
            "cache_creation_input_tokens": 40}}))
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    g("init", "-q"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
    (repo / "f.txt").write_text("one")
    g("add", "."); g("commit", "-qm", "base")
    base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    (repo / "f.txt").write_text("two")
    g("commit", "-qam", "later")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "claude"
    fake.write_text(FAKE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "log.jsonl"
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setattr(ge, "ENV_ALLOW", (*ge.ENV_ALLOW, "FAKE_LOG"))  # test-only: the fake claude logs here
    t = task(0, repo=str(repo), base=base, check="test \"$(cat f.txt)\" = one")
    return t, repo, log, tmp_path


def calls(log):
    return [json.loads(x) for x in log.read_text().splitlines()]


def run_cell(env, arm, n=1, **kw):
    t, repo, log, tmp = env
    return ge.execute(t, arm, n, ledger=tmp / "runs.jsonl", workdir=tmp / "work",
                      langfuse=tmp / "none.py", **kw)


def test_ac3_fresh_worktree_at_base_same_prompt_pinned_model(env):
    for arm in ge.ARMS:
        run_cell(env, arm)
    c = calls(env[2])
    assert len(c) == 2
    assert c[0]["argv"][1] == c[1]["argv"][1] == "do thing 0"
    for x in c:
        assert x["argv"][x["argv"].index("--model") + 1] == "claude-sonnet-5-5"
        assert "--strict-mcp-config" in x["argv"]
        assert "--max-budget-usd" in x["argv"] and "--output-format" in x["argv"]
    assert c[0]["cwd"] != c[1]["cwd"]
    assert not os.path.exists(c[0]["cwd"])  # worktree removed
    out = subprocess.run(["git", "-C", str(env[1]), "worktree", "list"], capture_output=True, text=True).stdout
    assert out.count("\n") == 1


def test_ac3_baseline_no_githits_treatment_only_on_sr_coder(env):
    run_cell(env, "baseline")
    run_cell(env, "githits")
    base, treat = calls(env[2])
    assert base["mcp"] == {"mcpServers": {}} == treat["mcp"]  # global config never has it
    assert "githits" not in json.dumps([base["mcp"], base["agents"]])
    assert list(treat["agents"]) == ["sr-coder"]
    assert "githits" in treat["agents"]["sr-coder"]["mcpServers"][0]  # array form; CLI rejects an object
    assert "mcpServers" not in base["agents"]["sr-coder"]
    assert treat["agents"]["sr-coder"]["prompt"] == base["agents"]["sr-coder"]["prompt"] + "\n\n" + ge.GITHITS_NUDGE


def test_ac5_row_has_all_fields_cli_source(env):
    row = run_cell(env, "githits", n=2)
    assert row["source"] == "cli"
    assert (row["task"], row["arm"], row["run"]) == ("t0", "githits", 2)
    assert (row["input_tokens"], row["output_tokens"], row["cache_read_tokens"], row["cache_write_tokens"]) == (10, 20, 300, 40)
    assert row["cost_usd"] == 0.25 and row["wall_s"] >= 0 and row["ac_pass"] is True
    rows = [json.loads(x) for x in (env[3] / "runs.jsonl").read_text().splitlines()]
    assert rows == [row]


def test_ac5_failing_check_recorded_false(env):
    env[0]["check"] = "false"
    assert run_cell(env, "baseline")["ac_pass"] is False


def test_ac5_langfuse_preferred_when_available(env):
    t, repo, log, tmp = env
    lf = tmp / "lf.py"
    lf.write_text("import json; print(json.dumps({'totals': {'input_tokens': 1, 'output_tokens': 2,"
                  " 'cache_read_tokens': 3, 'cache_write_tokens': 4, 'cost_usd': 0.5}}))")
    row = ge.execute(t, "baseline", 1, ledger=tmp / "r.jsonl", workdir=tmp / "work", langfuse=lf)
    assert row["source"] == "langfuse" and row["cost_usd"] == 0.5 and row["cache_write_tokens"] == 4


@pytest.mark.parametrize("body", ["raise SystemExit(1)", "print('not json')", "print('{}')"])
def test_ac5_langfuse_failure_falls_back_to_cli(env, body):
    t, repo, log, tmp = env
    lf = tmp / "lf.py"
    lf.write_text(body)
    row = ge.execute(t, "baseline", 1, ledger=tmp / "r.jsonl", workdir=tmp / "work", langfuse=lf)
    assert row["source"] == "cli" and row["cost_usd"] == 0.25


# --- AC-2: transport probe (fakes only; no network, no token read from a file) ---

def probe(hosted=None, stdio=None, env=None, **kw):
    boom = lambda *a: (_ for _ in ()).throw(AssertionError("must not be called"))
    return ge.probe_transport(hosted_check=hosted or boom, stdio_check=stdio or boom,
                              env={} if env is None else env, **kw)


def test_ac2_hosted_ok_uses_hosted_and_skips_stdio():
    r = probe(hosted=lambda url: (True, "initialize 200"))
    assert r["transport"] == "hosted" and r["server"] == ge.HOSTED_GITHITS
    assert "hosted" in r["summary"] and "works" in r["summary"]


def test_ac2_hosted_failure_falls_back_to_stdio_with_env_reference_only():
    r = probe(hosted=lambda url: (False, "401 needs OAuth"),
              stdio=lambda server, env: (True, "ok"), env={"GITHITS_API_TOKEN": "s3cret-value-123"})
    assert r["transport"] == "stdio" and r["server"]["type"] == "stdio"
    assert "401 needs OAuth" in r["summary"] and "stdio" in r["summary"]
    assert "s3cret-value-123" not in json.dumps(r)  # token is referenced by env var name, never copied
    assert r["server"]["env"] == {"GITHITS_API_TOKEN": "${GITHITS_API_TOKEN}"}


def test_ac2_custom_token_env_name():
    r = probe(hosted=lambda u: (False, "x"), stdio=lambda s, e: (True, "ok"),
              env={"MY_TOK": "v"}, token_env="MY_TOK")
    assert r["server"]["env"] == {"MY_TOK": "${MY_TOK}"}


def test_ac2_token_env_missing_skips_stdio_and_reports_partial():
    r = probe(hosted=lambda u: (False, "no auth"))  # stdio_check would raise if called
    assert r["transport"] is None and r["server"] is None
    assert "GITHITS_API_TOKEN" in r["summary"] and "no auth" in r["summary"]


def test_ac2_both_fail_stops_with_partial():
    r = probe(hosted=lambda u: (False, "h"), stdio=lambda s, e: (False, "spawn failed"),
              env={"GITHITS_API_TOKEN": "v"})
    assert r["transport"] is None and "spawn failed" in r["summary"]


def test_ac2_check_exception_counts_as_failure():
    def bad(url):
        raise OSError("dns")
    r = probe(hosted=bad)
    assert r["transport"] is None and "dns" in r["summary"]


def test_ac2_default_hosted_check_never_prompts_and_reports_unauthorised(monkeypatch):
    import urllib.error
    def fake_open(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)
    monkeypatch.setattr(ge.urllib.request, "urlopen", fake_open)
    ok, detail = ge.check_hosted("https://mcp.githits.com")
    assert ok is False and "401" in detail


def test_ac2_default_hosted_check_2xx(monkeypatch):
    class R:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): pass
    monkeypatch.setattr(ge.urllib.request, "urlopen", lambda req, timeout=None: R())
    assert ge.check_hosted("https://mcp.githits.com")[0] is True


def test_ac2_transport_flows_into_ledger_and_report(env):
    r = probe(hosted=lambda u: (False, "x"), stdio=lambda s, e: (True, "ok"), env={"GITHITS_API_TOKEN": "v"})
    row = run_cell(env, "githits", githits_server=r["server"], transport=r["transport"])
    assert row["transport"] == "stdio"
    rep = ge.build_report([row], {"tasks": [env[0]]}, version="1", model="m", date="d",
                          transport=r["transport"])
    assert "Transport: stdio" in rep


# ---- T4: stop rules, ledger, resume (AC-4, AC-6) ----
def make_env(env, body):
    """Replace the fake claude with `body` (python source printing/exiting)."""
    t, repo, log, tmp = env
    f = tmp / "bin" / "claude"
    f.write_text("#!/usr/bin/env python3\nimport json, os, sys\n"
                 "open(os.environ['FAKE_LOG'], 'a').write('x\\n')\n" + body)
    return t


def ok_body(cost):
    return ("print(json.dumps({'is_error': False, 'total_cost_usd': %s, 'usage': {'input_tokens': 1,"
            " 'output_tokens': 1, 'cache_read_input_tokens': 1, 'cache_creation_input_tokens': 1}}))\n" % cost)


def go(env, n_runs=3, **kw):
    t, repo, log, tmp = env
    tasks = {"runs": n_runs, "tasks": [t]}
    cells = [{"task": t["id"], "arm": a, "run": r} for r in range(1, n_runs + 1) for a in ge.ARMS]
    rep = tmp / "report.md"
    rows, reason = ge.run_experiment(tasks, cells, ledger=tmp / "runs.jsonl", workdir=tmp / "work",
                                     report=rep, langfuse=tmp / "none.py", **kw)
    return rows, reason, rep


def ledger(env):
    p = env[3] / "runs.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def test_ac4_ac6_full_run_ok_not_partial(env):
    make_env(env, ok_body(0.25))
    rows, reason, rep = go(env)
    assert reason is None and len(rows) == 6 and len(calls_n(env)) == 6
    assert "PARTIAL" not in rep.read_text()


def calls_n(env):
    return env[2].read_text().splitlines() if env[2].exists() else []


@pytest.mark.parametrize("text", ["HTTP 429 Too Many Requests", "error: RATE_LIMITED",
                                  "Please upgrade your plan to continue", "This requires a paid plan"])
def test_ac6_rate_limit_or_upgrade_stops_all_keeps_rows_no_retry(env, text):
    make_env(env, "n = len(open(os.environ['FAKE_LOG']).read().splitlines())\n"
                  "if n >= 3:\n    print(%r, file=sys.stderr); sys.exit(1)\n" % text + ok_body(0.25))
    rows, reason, rep = go(env)
    assert reason and "limit" in reason.lower()
    assert len(calls_n(env)) == 3  # stopped on the third call, no retry, no 4th
    assert len(ledger(env)) == 3  # rows so far (incl. the stopped run) kept
    assert "PARTIAL" in rep.read_text() and reason in rep.read_text()


def test_ac6_per_run_limit_aborts_only_that_run(env):
    make_env(env, "n = len(open(os.environ['FAKE_LOG']).read().splitlines())\n"
                  "cost = 2.0 if n == 2 else 0.25\n"
                  "print(json.dumps({'is_error': False, 'total_cost_usd': cost, 'usage': {'input_tokens': 1,"
                  " 'output_tokens': 1, 'cache_read_input_tokens': 1, 'cache_creation_input_tokens': 1}}))\n")
    rows, reason, rep = go(env)
    assert reason is None and len(rows) == 6  # others continue
    assert rows[1]["aborted_reason"] and "2.00" in rows[1]["aborted_reason"]
    assert all(r["aborted_reason"] is None for i, r in enumerate(rows) if i != 1)


def test_ac6_cumulative_ceiling_stops_all(env):
    make_env(env, ok_body(1.9))
    rows, reason, rep = go(env, total_ceiling=5.0)
    assert reason and "5" in reason  # 3 runs = 5.7 >= 5.0
    assert len(ledger(env)) == 3 and len(calls_n(env)) == 3
    assert "PARTIAL" in rep.read_text()


def test_ac6_default_ceiling_is_75(env):
    assert ge.TOTAL_CEILING_USD == 75 and ge.RUN_LIMIT_USD == 2.0


def test_ac6_missing_cost_stops_not_zero(env):
    make_env(env, "print(json.dumps({'is_error': False, 'usage': {'input_tokens': 1}}))\n")
    rows, reason, rep = go(env)
    assert reason and "cost" in reason.lower()
    assert len(calls_n(env)) == 1 and len(ledger(env)) == 1
    assert ledger(env)[0]["cost_usd"] is None


def test_ac4_resume_skips_finished_cells_no_duplicates(env):
    make_env(env, ok_body(0.25))
    t, repo, log, tmp = env
    first = go(env, total_ceiling=0.6)  # stops after 3 runs (0.75 >= 0.6)
    assert first[1] and len(ledger(env)) == 3
    rows, reason, rep = go(env)
    assert reason is None and len(rows) == 6
    keys = [(r["task"], r["arm"], r["run"]) for r in ledger(env)]
    assert len(keys) == len(set(keys)) == 6
    assert len(calls_n(env)) == 6  # only 3 new calls
    rows2, _, _ = go(env)
    assert len(calls_n(env)) == 6 and len(ledger(env)) == 6  # complete: nothing reruns


def test_ac6_resume_counts_prior_spend_toward_ceiling(env):
    make_env(env, ok_body(1.0))
    go(env, total_ceiling=100)
    assert len(ledger(env)) == 6
    ge.append_row(env[3] / "runs.jsonl", {**ledger(env)[0], "run": 9, "cost_usd": 80.0})
    rows, reason, rep = go(env)
    assert reason and "75" in reason and len(calls_n(env)) == 6


def test_ac4_never_exceeds_72_runs(env):
    t, repo, log, tmp = env
    tasks = {"runs": 3, "tasks": [t]}
    cells = [{"task": t["id"], "arm": "baseline", "run": r} for r in range(1, 80)]
    with pytest.raises(ge.PlanError):
        ge.run_experiment(tasks, cells, ledger=tmp / "runs.jsonl", workdir=tmp / "w", report=tmp / "r.md")


# --- AC-10 scope guard ---------------------------------------------------------------------
REPO = Path(__file__).resolve().parent.parent
ALLOWED = {"scripts/githits_eval.py", "tests/test_githits_eval.py", "experiments/githits-tasks.json",
           "docs/experiments/githits.md", "experiments/45.md"}
PROTECTED = ("workers/", "skills/", "pyproject.toml", "pytest.ini", ".sr-checks", "uv.lock")


def _diff_vs_main():
    def git(*a):
        return subprocess.run(["git", "-C", str(REPO), *a], capture_output=True, text=True)
    base = next((r for r in ("origin/main", "main") if git("rev-parse", "--verify", "-q", r).returncode == 0), None)
    if base is None:
        pytest.skip("no main ref to diff against")
    mb = git("merge-base", base, "HEAD")
    if mb.returncode:
        pytest.skip("no merge-base with main")
    return [p for p in git("diff", "--name-only", mb.stdout.strip(), "HEAD").stdout.splitlines() if p]


def test_ac10_diff_vs_main_only_allowed_files():
    diff = _diff_vs_main()
    if not any(p in ALLOWED for p in diff):
        pytest.skip("branch does not touch the GitHits experiment; guard does not apply")
    extra = [p for p in diff if p not in ALLOWED]
    assert not extra, f"files outside the AC-10 allowlist: {extra}"


def test_ac10_harness_never_writes_protected_paths():
    for p in (ge.REPORT_PATH, ge.LEDGER_PATH, ge.WORKDIR):
        assert not str(p).startswith(PROTECTED), p
    # the one reference to workers/ is a read of the coder definition
    src = SCRIPT.read_text()
    assert "workers/sr-coder/worker.md" in src
    assert "WORKER.write" not in src and "WORKER.open" not in src


def test_ac10_dry_run_real_tasks_file(capsys, monkeypatch):
    monkeypatch.chdir(REPO)
    assert ge.main(["--dry-run"]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    n = int(last.split()[0])
    assert 0 < n <= 72


# ---- B1: limit text matched only in error output (AC-6) ----
def usage_json(tokens, result, is_error=False, **extra):
    return json.dumps({"is_error": is_error, "total_cost_usd": 0.25, "result": result,
                       "usage": {"input_tokens": tokens, "output_tokens": 1,
                                 "cache_read_input_tokens": 1, "cache_creation_input_tokens": 1}, **extra})


@pytest.mark.parametrize("tokens,result", [(429, "done"), (1, "added a rate limiter and a usage limit"),
                                           (1, "upgrade to v2 of the paid plan docs")])
def test_ac6_success_output_never_stops(env, tokens, result):
    make_env(env, "print(%r)\n" % usage_json(tokens, result))
    rows, reason, rep = go(env)
    assert reason is None and len(rows) == 6 and "PARTIAL" not in rep.read_text()


def test_ac6_error_json_result_text_stops(env):
    make_env(env, "print(%r)\n" % usage_json(1, "API Error: 429 RATE_LIMITED", is_error=True))
    rows, reason, rep = go(env)
    assert reason and "limit" in reason.lower() and len(calls_n(env)) == 1


def test_ac6_error_json_api_status_429_stops(env):
    make_env(env, "print(%r)\n" % usage_json(1, "boom", is_error=True, api_error_status=429))
    rows, reason, rep = go(env)
    assert reason and len(calls_n(env)) == 1


def test_ac6_success_stderr_limit_text_still_stops(env):
    make_env(env, "print('429 Too Many Requests', file=sys.stderr)\n" + ok_body(0.25))
    rows, reason, rep = go(env)
    assert reason and len(calls_n(env)) == 1


# ---- B2: minimal env and bounded subprocesses (AC-3, AC-6, AC-9) ----
VARS_DUMP = ("open(os.environ['FAKE_LOG'] + '.vars', 'a').write(json.dumps(sorted(os.environ)) + '\\n')\n")


def vars_seen(env):
    p = env[2].with_name(env[2].name + ".vars")
    return [set(json.loads(x)) for x in p.read_text().splitlines()]


def test_ac9_claude_env_is_minimal_and_token_only_for_githits_arm(env, monkeypatch):
    for k in ("OPENAI_API_KEY", "AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN", "GITHITS_API_TOKEN"):
        monkeypatch.setenv(k, "secret-value")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "needed")
    make_env(env, VARS_DUMP + ok_body(0.25))
    run_cell(env, "baseline")
    run_cell(env, "githits", 2)
    base, git = vars_seen(env)
    for seen in (base, git):
        assert {"PATH", "HOME", "ANTHROPIC_API_KEY", "FAKE_LOG"} <= seen
        assert not seen & {"OPENAI_API_KEY", "AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN"}
    assert "GITHITS_API_TOKEN" not in base and "GITHITS_API_TOKEN" in git


def test_ac9_githits_arm_without_token_in_host_has_none(env, monkeypatch):
    monkeypatch.delenv("GITHITS_API_TOKEN", raising=False)
    make_env(env, VARS_DUMP + ok_body(0.25))
    run_cell(env, "githits")
    assert "GITHITS_API_TOKEN" not in vars_seen(env)[0]


def test_ac9_check_command_gets_no_secrets(env, monkeypatch):
    monkeypatch.setenv("GITHITS_API_TOKEN", "secret-value")
    monkeypatch.setenv("OPENAI_API_KEY", "secret-value")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-value")
    t = dict(env[0], check='test -z "$GITHITS_API_TOKEN$OPENAI_API_KEY$ANTHROPIC_API_KEY" && test "$(cat f.txt)" = one')
    make_env(env, ok_body(0.25))
    row = ge.execute(t, "githits", 1, ledger=env[3] / "runs.jsonl", workdir=env[3] / "work",
                     langfuse=env[3] / "none.py")
    assert row["ac_pass"] is True


def test_ac6_claude_hang_times_out_records_aborted_reason(env):
    make_env(env, "import time\ntime.sleep(30)\n")
    row = run_cell(env, "baseline", claude_timeout=1)
    assert "timed out" in row["aborted_reason"] and row["ac_pass"] is False
    assert row["wall_s"] < 15


def test_ac6_check_hang_times_out_records_aborted_reason(env):
    make_env(env, ok_body(0.25))
    t = dict(env[0], check="sleep 30")
    row = ge.execute(t, "baseline", 1, ledger=env[3] / "runs.jsonl", workdir=env[3] / "work",
                     langfuse=env[3] / "none.py", check_timeout=1)
    assert "check timed out" in row["aborted_reason"] and row["ac_pass"] is False


def test_ac6_default_timeouts_generous():
    assert ge.CLAUDE_TIMEOUT_S == 1800 and ge.CHECK_TIMEOUT_S == 600


def test_claude_env_disables_tool_search_for_both_arms_but_not_checks():
    host = {"PATH": "/bin", "HOME": "/h"}
    for arm in ("baseline", "githits"):
        assert ge.minimal_env(arm, host=host)["ENABLE_TOOL_SEARCH"] == "false"
    assert "ENABLE_TOOL_SEARCH" not in ge.minimal_env("baseline", ge.CHECK_ENV_ALLOW, host=host)


def test_limit_runs_only_n_new_cells_and_reports_partial(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(ge, "execute", lambda t, a, r, **k: ran.append((t["id"], a, r)) or
                        {"task": t["id"], "arm": a, "run": r, "cost_usd": 0.1, "ac_pass": True,
                         "input_tokens": 1, "output_tokens": 1, "cache_read_tokens": 0, "cache_write_tokens": 0})
    tasks = {"tasks": [{"id": "t1", "base": "abc", "acs": ["AC-1"]}]}
    cells = [{"task": "t1", "arm": a, "run": r} for r in (1, 2) for a in ("baseline", "githits")]
    rows, reason = ge.run_experiment(tasks, cells, ledger=tmp_path / "l.jsonl", workdir=tmp_path,
                                     report=tmp_path / "r.md", limit=3)
    assert len(ran) == 3 and len(rows) == 3
    assert reason.startswith(ge.LIMIT_PREFIX)
    assert "PARTIAL" in (tmp_path / "r.md").read_text()

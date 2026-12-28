#!/usr/bin/env python3
"""A/B replay harness for the GitHits MCP experiment (#45).

Usage: githits_eval.py [--dry-run] [--tasks PATH]

Real run (spends tokens; needs claude and GitHits auth): drop --dry-run. It resumes from the
ledger, stops at the spend ceiling (checked after each run, so spend can overshoot the $75 ceiling
by up to one run, $2) and writes docs/experiments/githits.md. Dry-run is the free check.

Reads a tasks file, plans every (task, arm, run) cell and, with --dry-run, prints
the plan and run count. Dry-run never spawns a process and never writes a file.
"""
import argparse, json, os, re, statistics, subprocess, sys, threading, time, urllib.error, urllib.request, uuid
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

ARMS = ("baseline", "githits")
MAX_RUNS = 72  # hard cap on total runs (12 tasks x 2 arms x 3)
DEFAULT_TASKS = Path("experiments/githits-tasks.json")
REPORT_PATH = Path("docs/experiments/githits.md")
# Verdict thresholds in percent of median tokens saved; frozen in experiments/45.md (a test cross-checks).
ADOPT_PCT = 15
INCONCLUSIVE_PCT = 5
TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
# Prompts leave the machine (to the model and to GitHits), so reject anything key-shaped.
SECRET_RE = re.compile(
    r"sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|(?i:(api[_-]?key|secret|token|password)\s*[=:]\s*\S{8,})"
)
PUBLIC_REPO_RE = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+?(\.git)?/?$")
REQUIRED = ("id", "repo", "base", "prompt", "check", "acs")


class PlanError(ValueError):
    """The tasks file cannot be planned; the message says why."""


def load_tasks(path):
    """Parse the tasks file into {"runs": int, "tasks": [dict]}; PlanError if malformed."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as e:
        raise PlanError(f"cannot read tasks file {path}: {e}")
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(tasks, list) or not tasks:
        raise PlanError("tasks file needs a non-empty 'tasks' list")
    for t in tasks:
        missing = [k for k in REQUIRED if not t.get(k)]
        if missing:
            raise PlanError(f"task {t.get('id', '?')} missing {', '.join(missing)}")
    return {"runs": int(data.get("runs", 3)), "tasks": tasks}


def is_public(repo):
    """True when `repo` is readable with no credentials (anonymous ls-remote)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"}
    r = subprocess.run(["git", "ls-remote", "--exit-code", repo, "HEAD"],
                       capture_output=True, text=True, env=env, timeout=30)
    return r.returncode == 0


def _guard(task):
    """Offline checks that keep non-public repos and secrets out of the experiment."""
    if not PUBLIC_REPO_RE.match(task["repo"]):
        raise PlanError(f"task {task['id']}: repo must be a plain https://github.com/<owner>/<name> URL")
    if SECRET_RE.search(task["prompt"]) or SECRET_RE.search(task["check"]):
        raise PlanError(f"task {task['id']}: prompt or check looks like it holds a secret")


def plan(tasks):
    """Return the ordered cells [{task, arm, run}], arms interleaved per task and run.

    Raises PlanError for more than 12 tasks, more than MAX_RUNS cells, or a failed guard.
    """
    n, runs = len(tasks["tasks"]), tasks["runs"]
    if n > MAX_RUNS // (len(ARMS) * 3):
        raise PlanError(f"{n} tasks exceeds the 12-task limit")
    if n * len(ARMS) * runs > MAX_RUNS:
        raise PlanError(f"{n * len(ARMS) * runs} runs exceeds the cap of {MAX_RUNS}")
    for t in tasks["tasks"]:
        _guard(t)
    return [{"task": t["id"], "arm": arm, "run": r}
            for t in tasks["tasks"] for r in range(1, runs + 1) for arm in ARMS]

MODEL = "claude-sonnet-5-5"  # pinned for both arms (AC-3)
RUN_BUDGET_USD = "2.00"
RUN_LIMIT_USD = 2.0  # one run reaching this is aborted/flagged; the rest continue (AC-6)
TOTAL_CEILING_USD = 75  # cumulative spend reaching this stops the whole experiment (AC-6)
LIMIT_PREFIX = "--limit"  # reason text for a deliberate stop after N runs
LEDGER_PATH = Path(".refinery/45/replay/runs.jsonl")
WORKDIR = Path(".refinery/45/replay/work")
LIMIT_RE = re.compile(r"\b429\b|RATE_LIMITED|rate[ _-]?limit|upgrade (your |to )|paid plan|usage limit", re.I)
CLAUDE_TIMEOUT_S = 1800  # --max-budget-usd bounds cost, not time: a hang must not block an overnight run
CHECK_TIMEOUT_S = 600
# Host vars the claude subprocess and the AC check may see: nothing else (no other API keys).
ENV_ALLOW = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "LC_ALL", "TERM",
             "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
             "CLAUDE_CONFIG_DIR")
CHECK_ENV_ALLOW = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "LC_ALL", "TERM")
LANGFUSE = Path.home() / ".claude/skills/langfuse/langfuse.py"
HOSTED_GITHITS = {"type": "http", "url": "https://mcp.githits.com"}
WORKER = Path(__file__).resolve().parent.parent / "workers/sr-coder/worker.md"


def _git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def ensure_clone(task, cache):
    """Clone the task repo once into `cache`; return its path (a local path repo is used as is)."""
    src = task["repo"]
    if Path(src).is_dir():
        return Path(src)
    dest = Path(cache) / re.sub(r"\W+", "_", src)
    if not dest.exists():
        r = _git("clone", "--quiet", src, str(dest))
        if r.returncode:
            raise RuntimeError(f"clone {src} failed: {r.stderr.strip()}")
    return dest


GITHITS_NUDGE = (  # githits arm only: without it the agent never called GitHits (0 calls in 3 runs)
    "GitHits MCP tools (mcp__githits__*) are available. Before writing code that uses a third-party "
    "library, framework or unfamiliar API, or when unsure of the idiomatic way to do something, look up "
    "real examples and docs with GitHits instead of guessing. Skip it for purely local code.")


def coder_overlay(arm, githits_server=None):
    """Per-run agent overlay (`--agents`): sr-coder with the real worker prompt, pinned model.

    Only the githits arm carries the MCP server, and only on this agent, so no other agent,
    the global config or the repo's agents are touched (AC-3, AC-10). Both arms use the same
    agent and prompt; the githits arm differs by `mcpServers` and the GITHITS_NUDGE line.
    """
    body = WORKER.read_text().split("---", 2)[-1].strip() if WORKER.exists() else "You are sr-coder."
    if arm == "githits":
        body += "\n\n" + GITHITS_NUDGE
    agent = {"description": "sr-coder replay overlay", "prompt": body, "model": MODEL}
    if arm == "githits":
        agent["mcpServers"] = [{"githits": githits_server or HOSTED_GITHITS}]  # CLI schema: array of {name: config}
    return {"sr-coder": agent}


def minimal_env(arm, allow=None, host=None):
    """Explicit env for a subprocess: only allowlisted host vars; the GitHits token only for the
    githits arm, so the baseline arm and the AC check never see it."""
    host = os.environ if host is None else host
    out = {k: host[k] for k in (ENV_ALLOW if allow is None else allow) if k in host}
    if allow is None:  # claude run: MCP tools must be callable, not hidden behind ToolSearch (both arms)
        out["ENABLE_TOOL_SEARCH"] = "false"
    if arm == "githits" and TOKEN_ENV in host:
        out[TOKEN_ENV] = host[TOKEN_ENV]
    return out


def run_bounded(cmd, *, timeout, **kw):
    """subprocess.run in its own process group; on timeout kill the whole group (so a
    `shell=True` child dies too) and re-raise TimeoutExpired."""
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          start_new_session=True, **kw) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, 9)
            except OSError:
                pass
            proc.communicate()
            raise
        return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)


def claude_cmd(prompt, mcp_file, agents_file, session_id, claude="claude"):
    """Headless `claude -p` argv. Flags verified against `claude --help` (2026-12): -p,
    --model, --output-format json, --max-budget-usd, --mcp-config + --strict-mcp-config
    (ignore every other MCP source), --agents <file> (path allowed with --print), --agent,
    --session-id <uuid>, --permission-mode. Unverifiable without spend: that `--agents` JSON
    honours `mcpServers` (documented for subagent definitions)."""
    return [claude, "-p", prompt, "--model", MODEL, "--output-format", "json",
            "--max-budget-usd", RUN_BUDGET_USD, "--strict-mcp-config", "--mcp-config", str(mcp_file),
            "--agents", str(agents_file), "--agent", "sr-coder", "--session-id", session_id,
            "--permission-mode", "bypassPermissions"]


def error_text(stdout, stderr, returncode):
    """Text that may carry a limit/upgrade message: stderr always; from the CLI JSON only the
    error fields (result text when is_error, api_error_status), never usage or success text.
    Unparseable stdout counts only when claude exited nonzero."""
    parts = [stderr or ""]
    try:
        d = json.loads(stdout)
    except ValueError:
        d = None
    if isinstance(d, dict):
        if d.get("api_error_status") is not None:
            parts.append(f"HTTP {d['api_error_status']}")
        if d.get("is_error"):
            parts.append(str(d.get("result") or ""))
    elif returncode:
        parts.append(stdout or "")
    return "\n".join(parts)


def parse_cli(stdout):
    """Own capture from the CLI JSON result: token fields, cost and an error flag."""
    d = json.loads(stdout)
    u = d.get("usage") or {}
    return {"input_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
            "cache_read_tokens": u.get("cache_read_input_tokens", 0),
            "cache_write_tokens": u.get("cache_creation_input_tokens", 0),
            "cost_usd": d.get("total_cost_usd"), "is_error": bool(d.get("is_error"))}


def langfuse_usage(session_id, script=None):
    """Usage of one session from the Langfuse skill script, or None when unavailable/incomplete."""
    script = Path(script or LANGFUSE)
    if not script.exists():
        return None
    try:
        r = subprocess.run([sys.executable, str(script), "session", session_id],
                           capture_output=True, text=True, timeout=60)
        tot = (json.loads(r.stdout) or {}).get("totals") if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    need = (*TOKEN_FIELDS, "cost_usd")
    if not isinstance(tot, dict) or not all(isinstance(tot.get(k), (int, float)) for k in need):
        return None
    return {k: tot[k] for k in need}


_LEDGER_LOCK = threading.Lock()
_GIT_LOCK = threading.Lock()  # clone / worktree add / remove touch shared git metadata


def append_row(path, row):
    """Append one run to the JSONL ledger (created with its parent dirs); thread-safe."""
    path = Path(path)
    with _LEDGER_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")


def execute(task, arm, run, *, ledger, workdir, claude="claude", githits_server=None,
            langfuse=None, transport="hosted", claude_timeout=None, check_timeout=None):
    """Run one cell and append its ledger row; returns the row.

    Fresh detached worktree at task["base"], the task prompt verbatim, Sonnet 5.5 pinned, arm
    MCP config via `claude_cmd`. Then the task's AC `check` runs in the worktree. Tokens/cost
    come from Langfuse when it has the session, else the CLI JSON. The worktree is committed
    over (so removal needs no force) and removed.
    """
    cell = Path(workdir).resolve() / f"{task['id']}-{arm}-{run}"  # absolute: git runs with cwd=clone
    cell.mkdir(parents=True, exist_ok=True)
    wt = cell / "wt"
    with _GIT_LOCK:
        clone = ensure_clone(task, Path(workdir) / "clones")
        r = _git("worktree", "add", "--detach", str(wt), task["base"], cwd=clone)
    if r.returncode:
        raise RuntimeError(f"worktree at {task['base']} failed: {r.stderr.strip()}")
    mcp, agents = cell / "mcp.json", cell / "agents.json"
    mcp.write_text(json.dumps({"mcpServers": {}}))  # strict + empty: nothing global, ever
    agents.write_text(json.dumps(coder_overlay(arm, githits_server)))
    sid = str(uuid.uuid4())
    row = {"task": task["id"], "arm": arm, "run": run, "transport": transport if arm == "githits" else None,
           "aborted_reason": None}
    t0 = time.monotonic()
    claude_timeout = CLAUDE_TIMEOUT_S if claude_timeout is None else claude_timeout
    check_timeout = CHECK_TIMEOUT_S if check_timeout is None else check_timeout
    try:
        try:
            p = run_bounded(claude_cmd(task["prompt"], mcp, agents, sid, claude), cwd=wt,
                            timeout=claude_timeout, env=minimal_env(arm))
        except subprocess.TimeoutExpired:
            p = subprocess.CompletedProcess([], 124, "", "")
            row["aborted_reason"] = f"claude timed out after {claude_timeout}s"
        row["wall_s"] = round(time.monotonic() - t0, 2)
        try:
            usage = parse_cli(p.stdout)
        except ValueError:
            usage = {k: 0 for k in TOKEN_FIELDS} | {"cost_usd": None, "is_error": True}
        if usage.pop("is_error") or p.returncode:
            row["aborted_reason"] = row["aborted_reason"] or f"claude exit {p.returncode}"
        hit = LIMIT_RE.search(error_text(p.stdout, p.stderr, p.returncode))
        if hit:
            row["stop_reason"] = f"rate limit or upgrade prompt from claude ({hit.group(0).strip()!r})"
            row["aborted_reason"] = row["stop_reason"]
        lf = langfuse_usage(sid, langfuse)
        row |= lf or usage
        if (row["cost_usd"] or 0) >= RUN_LIMIT_USD:
            row["aborted_reason"] = f"per-run limit ${RUN_LIMIT_USD:.2f} reached"
        row["source"] = "langfuse" if lf else "cli"
        row["ac_pass"] = False  # unscored unless the check runs and passes
        if "timed out" not in (row["aborted_reason"] or ""):  # a run killed mid-task is not scored
            try:
                chk = run_bounded(task["check"], shell=True, cwd=wt, timeout=check_timeout,
                                  env=minimal_env("baseline", CHECK_ENV_ALLOW))
                row["ac_pass"] = chk.returncode == 0
            except subprocess.TimeoutExpired:
                row["aborted_reason"] = row["aborted_reason"] or f"check timed out after {check_timeout}s"
    finally:
        _git("add", "-A", cwd=wt)
        _git("-c", "user.name=replay", "-c", "user.email=replay@localhost", "commit", "-q",
             "--allow-empty", "-m", "replay run", cwd=wt)
        with _GIT_LOCK:
            _git("worktree", "remove", str(wt), cwd=clone)
    append_row(ledger, row)
    return row


TOKEN_ENV = "GITHITS_API_TOKEN"  # NAME of the env var holding the stdio API token; the value is never read here
STDIO_COMMAND = ["npx", "-y", "githits", "mcp"]  # unverified against GitHits docs; override via stdio_server


def check_hosted(url, timeout=15):
    """Non-interactive hosted check: one MCP `initialize` POST with no browser or prompt.

    A harness run cannot do an OAuth dance, so only an unauthenticated 2xx counts as working;
    401/403 (needs OAuth) and network errors are failures whose detail goes in the report.
    """
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "githits-eval", "version": "0"}}})
    req = urllib.request.Request(url, data=body.encode(), method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return 200 <= r.status < 300, f"initialize HTTP {r.status}"
    except urllib.error.HTTPError as e:
        return False, f"initialize HTTP {e.code}"
    except (OSError, ValueError) as e:
        return False, f"initialize failed: {e}"


def check_stdio(server, env):
    """True when the stdio server process starts and stays up briefly (no model or GitHits call)."""
    try:
        p = subprocess.Popen([server["command"], *server["args"]], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, env={**env, TOKEN_ENV: env.get(TOKEN_ENV, "")})
    except OSError as e:
        return False, f"spawn failed: {e}"
    try:
        p.wait(timeout=3)
        return False, f"exited early with {p.returncode}"
    except subprocess.TimeoutExpired:
        return True, "process started"
    finally:
        p.kill()


def probe_transport(*, hosted_check=check_hosted, stdio_check=check_stdio, env=None, token_env=TOKEN_ENV):
    """Pick the GitHits transport for the githits arm (AC-2) and say why.

    Tries hosted first; on failure the local stdio server, whose token the config references by
    env var name only (`${NAME}`), so no secret is ever written to a file or the report. Returns
    {transport: "hosted"|"stdio"|None, server: mcp config|None, summary: report text}. None means
    neither worked: callers stop and publish a partial report. Checks are injected for tests;
    an exception from a check counts as that transport failing.
    """
    env = os.environ if env is None else env
    notes = []

    def attempt(check, *args):
        try:
            return check(*args)
        except Exception as e:  # a crashing probe is a failed probe, never a crash of the harness
            return False, f"{type(e).__name__}: {e}"

    ok, detail = attempt(hosted_check, HOSTED_GITHITS["url"])
    if ok:
        return {"transport": "hosted", "server": dict(HOSTED_GITHITS),
                "summary": f"hosted transport works non-interactively ({detail})"}
    notes.append(f"hosted failed ({detail})")
    if not env.get(token_env):
        notes.append(f"stdio unavailable: env var {token_env} is not set")
        return {"transport": None, "server": None, "summary": "; ".join(notes) + "; no transport usable"}
    server = {"type": "stdio", "command": STDIO_COMMAND[0], "args": STDIO_COMMAND[1:],
              "env": {token_env: "${" + token_env + "}"}}
    ok, detail = attempt(stdio_check, server, env)
    if ok:
        return {"transport": "stdio", "server": server,
                "summary": "; ".join(notes) + f"; stdio transport used ({detail})"}
    notes.append(f"stdio failed ({detail})")
    return {"transport": None, "server": None, "summary": "; ".join(notes) + "; no transport usable"}


def read_ledger(path):
    """Rows of the JSONL ledger (empty when absent); unreadable lines are skipped."""
    path = Path(path)
    rows = []
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def stop_reason(row, spent, ceiling):
    """Why the whole experiment must stop after `row` (None to continue).

    A missing cost stops rather than counting as zero, so spend can never be under-counted.
    """
    if row.get("stop_reason"):
        return row["stop_reason"]
    if row.get("cost_usd") is None:
        return f"cost missing for {row['task']} {row['arm']} run {row['run']}; cannot enforce the spend ceiling"
    if spent >= ceiling:
        return f"cumulative spend ${spent:.2f} reached the ${ceiling:g} ceiling"
    return None


def run_experiment(tasks, cells, *, ledger=LEDGER_PATH, workdir=WORKDIR, report=REPORT_PATH,
                   total_ceiling=TOTAL_CEILING_USD, claude="claude", githits_server=None,
                   langfuse=None, transport="hosted", version="unknown", date=None, jobs=1, limit=None):
    """Run the planned cells, resuming from the ledger. Returns (rows, partial_reason).

    Finished cells (already in the ledger) are skipped, so a rerun never duplicates. Stops all
    runs on a rate-limit/upgrade response, missing cost or cumulative spend >= ceiling; never
    retries; keeps every row; always rewrites the report (PARTIAL when stopped). With `jobs` > 1
    cells run in parallel; `limit` caps how many new cells run (report is then PARTIAL); after a stop, no new cell starts but in-flight ones finish and are kept.
    """
    if len(cells) > MAX_RUNS:
        raise PlanError(f"{len(cells)} runs exceeds the cap of {MAX_RUNS}")
    by_id = {t["id"]: t for t in tasks["tasks"]}
    rows = read_ledger(ledger)
    spent = sum(r.get("cost_usd") or 0 for r in rows)
    done = {(r["task"], r["arm"], r["run"]) for r in rows}
    reason = (f"cumulative spend ${spent:.2f} reached the ${total_ceiling:g} ceiling"
              if spent >= total_ceiling else None)
    lock = threading.Lock()
    state = {"spent": spent, "reason": reason}

    def work(c):
        if state["reason"]:
            return
        try:
            row = execute(by_id[c["task"]], c["arm"], c["run"], ledger=ledger, workdir=workdir, claude=claude,
                          githits_server=githits_server, langfuse=langfuse, transport=transport)
        except RuntimeError as e:
            with lock:
                state["reason"] = state["reason"] or f"harness error: {e}"
            return
        with lock:
            rows.append(row)
            state["spent"] += row.get("cost_usd") or 0
            state["reason"] = state["reason"] or stop_reason(row, state["spent"], total_ceiling)

    todo = [c for c in cells if (c["task"], c["arm"], c["run"]) not in done]
    planned_stop = None
    if limit is not None and len(todo) > limit:
        todo = todo[:limit]
        planned_stop = f"{LIMIT_PREFIX} {limit} runs reached; rerun to continue"
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        list(pool.map(work, todo))
    reason = state["reason"] or planned_stop
    text = build_report(rows, tasks, version=version, model=MODEL, date=date or time.strftime("%Y-%m-%d"),
                        transport=transport, partial_reason=reason)
    Path(report).parent.mkdir(parents=True, exist_ok=True)
    Path(report).write_text(text)
    return rows, reason


def total_tokens(row):
    """Tokens for one ledger row: input + output + cache read + cache write."""
    return sum(row[f] for f in TOKEN_FIELDS)


def arm_stats(rows, arm):
    """Median tokens, median cost and pass rate over `arm`'s rows; None fields when it has none."""
    mine = [r for r in rows if r["arm"] == arm]
    if not mine:
        return {"arm": arm, "n": 0, "median_tokens": None, "median_cost": None, "pass_rate": None}
    return {"arm": arm, "n": len(mine),
            "median_tokens": statistics.median(total_tokens(r) for r in mine),
            "median_cost": statistics.median([r["cost_usd"] for r in mine if r["cost_usd"] is not None] or [0.0]),
            "pass_rate": sum(bool(r["ac_pass"]) for r in mine) / len(mine)}


def pct_change(baseline, treatment):
    """Percent change from baseline to treatment (negative = fewer); None if baseline is 0."""
    return None if not baseline or treatment is None else float((Fraction(treatment) - Fraction(baseline)) / Fraction(baseline) * 100)


def verdict(baseline, treatment):
    """Apply the frozen rule to two arm_stats dicts; returns (result, rule text).

    Exact fractions keep the 15% and 5% boundaries free of float error. Any pass-rate drop
    rejects, whatever the token saving. No data on either arm is inconclusive.
    """
    if not baseline["n"] or not treatment["n"] or not baseline["median_tokens"]:
        return "inconclusive", "No complete data for both arms; no rule could be applied. Rerun."
    saved = (1 - Fraction(treatment["median_tokens"]) / Fraction(baseline["median_tokens"])) * 100
    drop = Fraction(treatment["pass_rate"]).limit_denominator(10**6) < Fraction(baseline["pass_rate"]).limit_denominator(10**6)
    if drop:
        return "reject", "Pass rate dropped (any drop rejects)."
    if saved >= ADOPT_PCT:
        return "adopt", f"Median tokens down at least {ADOPT_PCT}% with pass rate equal or better."
    if saved >= INCONCLUSIVE_PCT:
        return "inconclusive", (f"Median tokens down {INCONCLUSIVE_PCT}-{ADOPT_PCT}% with no pass-rate drop; "
                                "rerun suggested.")
    return "reject", f"Median tokens down under {INCONCLUSIVE_PCT}% (or up)."


def _fmt(x, spec):
    return "n/a" if x is None else format(x, spec)


def _stats_table(rows):
    lines = ["| arm | runs | median tokens | median cost (USD) | pass rate |", "|---|---|---|---|---|"]
    stats = [arm_stats(rows, a) for a in ARMS]
    for s in stats:
        rate = None if s["pass_rate"] is None else s["pass_rate"] * 100
        lines.append(f"| {s['arm']} | {s['n']} | {_fmt(s['median_tokens'], 'g')} | "
                     f"{_fmt(s['median_cost'], '.4f')} | {_fmt(rate, '.0f')}{'' if rate is None else '%'} |")
    return stats, lines


def _task_list(tasks):
    return [f"- `{t['id']}`: base `{t['base']}`, ACs {', '.join(t['acs'])}" for t in tasks]


def build_report(rows, tasks, *, version, model, date, transport=None, partial_reason=None):
    """Render docs/experiments/githits.md as text from ledger rows and the tasks file.

    Sanity tasks get their own section and never enter the headline stats or verdict.
    `partial_reason` (why the run stopped early) adds a PARTIAL banner.
    """
    sanity_ids = {t["id"] for t in tasks["tasks"] if t.get("sanity")}
    main_rows = [r for r in rows if r["task"] not in sanity_ids]
    sanity_rows = [r for r in rows if r["task"] in sanity_ids]
    (base, treat), table = _stats_table(main_rows)
    result, rule = verdict(base, treat)
    change = pct_change(base["median_tokens"], treat["median_tokens"])
    out = ["# GitHits MCP for sr-coder: replay results", ""]
    if partial_reason:
        out += [f"> **PARTIAL**: the run stopped early ({partial_reason}). Figures cover completed runs only.", ""]
    out += [f"- GitHits version: {version}", f"- Model: {model}", f"- Date: {date}"]
    if transport:
        out.append(f"- Transport: {transport}")
    out += ["- Note: tokens = input + output + cache read + cache write; cost shown beside it.",
            "- Deviation from freeze 45: `ENABLE_TOOL_SEARCH=false` in both arms, so GitHits tools are directly "
            "callable (with tool search on they were deferred and never used).",
            "- Deviation from freeze 45: the githits arm's agent prompt carries one added line telling it to "
            "use GitHits for third-party libraries and unfamiliar APIs (without it: 0 calls).", "",
            "## Results", ""] + table
    out += ["", f"Change in median tokens (githits vs baseline): {_fmt(change, '+.1f')}%", "",
            f"## Verdict: {result}", "", f"Rule applied: {rule}", "",
            f"This result is valid only for GitHits {version}, the replayed tasks and {model}.", "",
            "## Privacy", "",
            "Prompts and queries leave the machine (to the model provider and, in the githits arm, to "
            "GitHits). Only public repositories are replayed; no secrets are included in prompts.", "",
            "## Tasks", ""] + _task_list([t for t in tasks["tasks"] if t["id"] not in sanity_ids])
    out += ["", "## Sanity (UpstreamBench; not part of the verdict)", ""]
    out += _task_list([t for t in tasks["tasks"] if t["id"] in sanity_ids]) or ["- none"]
    if sanity_rows:
        out += [""] + _stats_table(sanity_rows)[1]
    return "\n".join(out) + "\n"


def main(argv=None):
    """CLI entry point; returns the process exit code."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="list planned runs; no model or GitHits calls")
    ap.add_argument("--tasks", default=str(DEFAULT_TASKS), help="tasks file (default %(default)s)")
    ap.add_argument("--limit", type=int, default=None, help="stop after this many new runs (resume later)")
    ap.add_argument("--jobs", type=int, default=1, help="parallel runs (default %(default)s)")
    args = ap.parse_args(argv)
    try:
        tasks = load_tasks(args.tasks)
        cells = plan(tasks)
    except PlanError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.dry_run:
        for c in cells:
            print(f"{c['task']} {c['arm']} run {c['run']}")
        print(f"{len(cells)} runs")
        return 0
    probed = probe_transport()
    if not probed["transport"]:
        reason = f"no GitHits transport usable: {probed['summary']}"
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(build_report(read_ledger(LEDGER_PATH), tasks, version="unknown", model=MODEL,
                                            date=time.strftime("%Y-%m-%d"), partial_reason=reason))
        print(f"stopped early: {reason}", file=sys.stderr)
        return 1
    rows, reason = run_experiment(tasks, cells, githits_server=probed["server"], transport=probed["transport"],
                                jobs=args.jobs, limit=args.limit)
    print(f"{len(rows)} runs recorded; report {REPORT_PATH}")
    if reason:
        print(f"stopped early: {reason}", file=sys.stderr)
        return 0 if reason.startswith(LIMIT_PREFIX) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

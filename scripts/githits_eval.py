#!/usr/bin/env python3
"""A/B replay harness for the GitHits MCP experiment (#45).

Usage: githits_eval.py [--dry-run] [--tasks PATH]

Reads a tasks file, plans every (task, arm, run) cell and, with --dry-run, prints
the plan and run count. Dry-run never spawns a process and never writes a file.
"""
import argparse, json, os, re, statistics, subprocess, sys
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
            "median_cost": statistics.median(r["cost_usd"] for r in mine),
            "pass_rate": sum(bool(r["ac_pass"]) for r in mine) / len(mine)}


def pct_change(baseline, treatment):
    """Percent change from baseline to treatment (negative = fewer); None if baseline is 0."""
    return None if not baseline else float((Fraction(treatment) - Fraction(baseline)) / Fraction(baseline) * 100)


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
    out += ["- Note: tokens = input + output + cache read + cache write; cost shown beside it.", "",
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
    args = ap.parse_args(argv)
    try:
        cells = plan(load_tasks(args.tasks))
    except PlanError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.dry_run:
        for c in cells:
            print(f"{c['task']} {c['arm']} run {c['run']}")
        print(f"{len(cells)} runs")
        return 0
    print("error: real runs not implemented yet", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

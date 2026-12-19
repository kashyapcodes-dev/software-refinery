#!/usr/bin/env python3
"""A/B replay harness for the GitHits MCP experiment (#45).

Usage: githits_eval.py [--dry-run] [--tasks PATH]

Reads a tasks file, plans every (task, arm, run) cell and, with --dry-run, prints
the plan and run count. Dry-run never spawns a process and never writes a file.
"""
import argparse, json, os, re, subprocess, sys
from pathlib import Path

ARMS = ("baseline", "githits")
MAX_RUNS = 72  # hard cap on total runs (12 tasks x 2 arms x 3)
DEFAULT_TASKS = Path("experiments/githits-tasks.json")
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

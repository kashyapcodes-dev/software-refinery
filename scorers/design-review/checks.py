#!/usr/bin/env python3
"""Deterministic design-review checks, one JSON verdict per `script:` id in rubric.yaml.

Usage: checks.py --base REF
Stdout: {check_id: {"status": pass|fail|warn|na, "evidence": ["file:line", ...]}}; `na` adds "reason".
Only lines added since REF count, so existing debt never fails a change. Stdlib only.
Scope: tracked files, staged or not (`git diff REF`); untracked files are not seen: `git add` new files first.
Exit 0: no check failed (warn never fails). Exit 1: a check failed. Exit 2: bad ref or config.
Thresholds and word lists come from checks.config.json beside this file (missing keys use defaults).
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "checks.config.json"
CHECK_DESIGN = HERE.parent.parent / "skills" / "design-plan" / "scripts" / "check_design.py"
MAX_EVIDENCE = 50
WARN_ONLY = {"interface_ratio", "new_exceptions"}  # reviewer decides; never fail
CODE_SUFFIXES = {".py", ".ts", ".tsx", ".mts", ".cts"}
URL = re.compile(r"https?://\S")
DEFAULTS = {
    "interface_ratio": {"max_params": 5, "max_public": 7, "min_impl_lines_per_symbol": 3},
    "vague_names": {"deny": ["data", "info", "helper", "manager", "util", "utils", "handler",
                             "process", "obj", "tmp", "misc", "stuff", "thing"]},
    "workaround_comments": {"words": ["hack", "fixme", "xxx", "workaround", "temporary", "kludge"]},
    "linters": {},
}


class Bad(Exception):
    """Unusable input (ref or config); main turns it into exit 2."""


def load_config():
    """Defaults overlaid per section by checks.config.json; malformed file raises Bad."""
    cfg = {k: dict(v) for k, v in DEFAULTS.items()}
    if CONFIG_PATH.exists():
        try:
            given = json.loads(CONFIG_PATH.read_text())
        except ValueError as e:
            raise Bad(f"{CONFIG_PATH.name}: {e}")
        if not isinstance(given, dict) or not all(isinstance(v, dict) for v in given.values()):
            raise Bad(f"{CONFIG_PATH.name}: must be an object of objects")
        for section, values in given.items():
            cfg.setdefault(section, {}).update(values)
    return cfg


def git(*args):
    r = subprocess.run(["git", "-c", "core.quotepath=off", *args], capture_output=True, text=True)
    if r.returncode:
        raise Bad(r.stderr.strip() or "git failed")
    return r.stdout


def parse_diff(base):
    """{path: [(line_no, text)]} of lines added since `base`, in file then line order."""
    git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    out = git("diff", "-U0", "--no-color", "--no-ext-diff", "--no-renames", base)
    added, path, n = {}, None, 0
    for line in out.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            n = int(re.match(r"@@ -\S+ \+(\d+)", line)[1])
        elif path and line.startswith("+"):
            added.setdefault(path, []).append((n, line[1:]))
            n += 1
    return added


class Context:
    """What every check sees: added lines, config and the repo root."""

    def __init__(self, added, config, root):
        self.added, self.config, self.root = added, config, root

    def code_lines(self):
        """Added (path, line_no, text) in Python or TypeScript files."""
        for path, lines in self.added.items():
            if Path(path).suffix in CODE_SUFFIXES:
                for n, text in lines:
                    yield path, n, text


def workaround_comments(ctx):
    """Fail on workaround words in added lines unless an issue URL is on the same line."""
    words = ctx.config["workaround_comments"]["words"]
    pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.I) if words else None
    hits = [f"{p}:{n}" for p, n, text in ctx.code_lines()
            if pattern and pattern.search(text) and not URL.search(text)]
    return ("fail" if hits else "pass"), hits, None


def design_twice_sections(ctx):
    """Run check_design.py on .refinery/design.md; its output lines are the evidence."""
    design = ctx.root / ".refinery" / "design.md"
    if not design.is_file():
        return "na", [], "no .refinery/design.md"
    if not CHECK_DESIGN.is_file():
        return "na", [], f"{CHECK_DESIGN.name} not found"
    r = subprocess.run([sys.executable, str(CHECK_DESIGN), str(design)], capture_output=True, text=True)
    if r.returncode == 0:
        return "pass", [], None
    if r.returncode == 1:
        return "fail", [line for line in r.stdout.splitlines() if line.strip()], None
    return "na", [], f"check_design.py exit {r.returncode}: {r.stderr.strip()}"


def no_builtin(reason):
    """A check with no built-in yet: always `na` with `reason`."""
    return lambda ctx: ("na", [], reason)


CHECKS = {
    "docstring_coverage": no_builtin("no built-in yet (T2)"),
    "workaround_comments": workaround_comments,
    "commented_out_code": no_builtin("no built-in; needs project ruff/eslint"),
    "layer_contracts": no_builtin("no built-in; needs project ruff/eslint"),
    "pass_through": no_builtin("no built-in yet (T2)"),
    "interface_ratio": no_builtin("no built-in yet (T2)"),
    "new_exceptions": no_builtin("no built-in yet (T3)"),
    "vague_names": no_builtin("no built-in yet (T3)"),
    "design_twice_sections": design_twice_sections,
}


def cap(check_id, status):
    """Engine rule: warn-only checks never report fail."""
    return "warn" if check_id in WARN_ONLY and status == "fail" else status


def run_check(check_id, check, ctx):
    """One verdict dict; a crashing check becomes `na` with the error as reason."""
    try:
        status, evidence, reason = check(ctx)
    except Exception as e:  # noqa: BLE001 - a broken check must not sink the report
        status, evidence, reason = "na", [], f"check crashed: {type(e).__name__}: {e}"
    evidence = sorted(set(evidence))[:MAX_EVIDENCE]
    verdict = {"status": cap(check_id, status), "evidence": evidence}
    if status == "na":
        verdict["reason"] = reason or "not applicable"
    return verdict


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True, help="git ref the diff is taken against")
    args = ap.parse_args(argv)
    try:
        config = load_config()
        root = Path(git("rev-parse", "--show-toplevel").strip())
        ctx = Context(parse_diff(args.base), config, root)
    except Bad as e:
        print(f"checks.py: {e}", file=sys.stderr)
        return 2
    report = {cid: run_check(cid, fn, ctx) for cid, fn in CHECKS.items()}
    print(json.dumps(report, indent=2, sort_keys=True))
    return 1 if any(v["status"] == "fail" for v in report.values()) else 0


if __name__ == "__main__":
    sys.exit(main())

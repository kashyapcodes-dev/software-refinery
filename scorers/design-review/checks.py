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
import ast
import json
import re
import shutil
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
# Raising or defining exceptions on added lines; the reviewer decides if each is justified.
NEW_EXCEPTION_PY = re.compile(r"^\s*raise\b|^\s*class\s+\w+\([^)]*(?:Exception|Error)\b")
NEW_EXCEPTION_TS = re.compile(r"\bthrow\b|\bclass\s+\w+\s+extends\s+\w*(?:Error|Exception)\b")
TS_DECL = re.compile(r"\b(?:const|let|var|function|class|interface|enum|type)\s+([A-Za-z_$][\w$]*)")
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
        self.linter_runs = {}  # tool -> findings or None; each linter runs at most once

    def code_lines(self):
        """Added (path, line_no, text) in Python or TypeScript files."""
        for path, lines in self.added.items():
            if Path(path).suffix in CODE_SUFFIXES:
                for n, text in lines:
                    yield path, n, text


TS_SUFFIXES = CODE_SUFFIXES - {".py"}
FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


def python_files(ctx):
    """Yield (path, parsed tree, set of added line numbers) per changed, parseable .py file.

    Reads the working tree (what `git diff REF` compares); deleted or unparseable files are skipped.
    """
    for path, lines in ctx.added.items():
        if Path(path).suffix != ".py":
            continue
        try:
            tree = ast.parse((ctx.root / path).read_text())
        except (OSError, SyntaxError, ValueError):
            continue
        yield path, tree, {n for n, _ in lines}


def python_check(find):
    """Lift `find(path, tree, added) -> [line_no]` to a check over every changed Python file.

    Pass when nothing is found; `na` when only TypeScript changed (no built-in for it).
    """
    def check(ctx):
        hits = [f"{path}:{n}" for path, tree, added in python_files(ctx) for n in find(path, tree, added, ctx)]
        if hits:
            return "fail", hits, None
        if not any(Path(p).suffix == ".py" for p in ctx.added) and any(Path(p).suffix in TS_SUFFIXES for p in ctx.added):
            return "na", [], "no built-in for TypeScript; needs project eslint"
        return "pass", [], None
    return check


def is_public(name):
    """Leading-underscore names are private."""
    return not name.startswith("_")


def public_defs(tree):
    """(node, qualified-public) for defs/classes reachable only through public names."""
    stack = [(tree, True)]
    while stack:
        parent, ok = stack.pop()
        for node in ast.iter_child_nodes(parent):
            if isinstance(node, FUNCS + (ast.ClassDef,)):
                pub = ok and is_public(node.name)
                if pub:
                    yield node
                # defs nested in functions are not interface
                if isinstance(node, ast.ClassDef):
                    stack.append((node, pub))


def header_lines(node):
    """Line range of a def/class signature, decorators included, excluding its body."""
    first = min([node.lineno] + [d.lineno for d in node.decorator_list])
    return range(first, max(node.lineno, node.body[0].lineno - 1) + 1)


def docstring_findings(path, tree, added, ctx):
    """Public module (when its first line is added), class and def (header added) lacking a docstring."""
    if 1 in added and ast.get_docstring(tree) is None and tree.body and not Path(path).name.startswith("_"):
        yield 1
    for node in public_defs(tree):
        if node.name.startswith("__") or ast.get_docstring(node) is not None:
            continue
        if added.intersection(header_lines(node)):
            yield node.lineno


def forwarded_call(node):
    """The call a def merely forwards to (same params, same order), else None."""
    body = [s for s in node.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    if len(body) != 1 or not isinstance(body[0], (ast.Return, ast.Expr)):
        return None
    call = body[0].value
    if isinstance(call, ast.Await):
        call = call.value
    if not isinstance(call, ast.Call):
        return None
    a = node.args
    params = [x.arg for x in a.posonlyargs + a.args if x.arg not in ("self", "cls")]
    params += [x.arg for x in a.kwonlyargs]
    passed = [x.value.id if isinstance(x, ast.Starred) and isinstance(x.value, ast.Name) else
              x.id if isinstance(x, ast.Name) else None for x in call.args]
    passed += [k.value.id if isinstance(k.value, ast.Name) else None for k in call.keywords]
    if a.vararg:
        params.append(a.vararg.arg)
    if a.kwarg:
        params.append(a.kwarg.arg)
    return call if params and sorted(map(str, passed)) == sorted(params) else None


def pass_through_findings(path, tree, added, ctx):
    """Added defs whose whole body is one call forwarding their own parameters."""
    for node in ast.walk(tree):
        if isinstance(node, FUNCS) and added.intersection(range(node.lineno, node.end_lineno + 1)):
            if not any(isinstance(d, ast.Name) and d.id in ("overload", "abstractmethod") for d in node.decorator_list) \
                    and forwarded_call(node):
                yield node.lineno


def interface_ratio_findings(path, tree, added, ctx):
    """Too many params on a public def; too wide or too thin a public module/class interface."""
    cfg = ctx.config["interface_ratio"]
    for node in public_defs(tree):
        if isinstance(node, FUNCS) and added.intersection(header_lines(node)):
            a = node.args
            n = len([x for x in a.posonlyargs + a.args + a.kwonlyargs if x.arg not in ("self", "cls")])
            if n > cfg["max_params"]:
                yield node.lineno
    for scope in [tree] + [n for n in public_defs(tree) if isinstance(n, ast.ClassDef)]:
        subs = [n for n in ast.iter_child_nodes(scope)
                if isinstance(n, FUNCS + (ast.ClassDef,)) and is_public(n.name)]
        if not subs:
            continue
        lines = sum(n.end_lineno - n.lineno + 1 for n in subs)
        wide = len(subs) > cfg["max_public"]
        thin = len(subs) >= 2 and lines / len(subs) < cfg["min_impl_lines_per_symbol"]
        if (wide or thin) and any(added.intersection(range(n.lineno, n.end_lineno + 1)) for n in subs):
            yield getattr(scope, "lineno", 1)


def workaround_comments(ctx):
    """Fail on workaround words in added lines unless an issue URL is on the same line."""
    words = ctx.config["workaround_comments"]["words"]
    pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.I) if words else None
    hits = [f"{p}:{n}" for p, n, text in ctx.code_lines()
            if pattern and pattern.search(text) and not URL.search(text)]
    return ("fail" if hits else "pass"), hits, None


def design_twice_sections(ctx):
    """Run check_design.py on every design.md (flat or per spec) under .refinery/.

    Evidence is its output lines, prefixed with the design's path.
    """
    state = ctx.root / ".refinery"
    designs = [p for p in (state / "design.md", *state.glob("*/design.md")) if p.is_file()]
    if not designs:
        return "na", [], "no design.md under .refinery/"
    if not CHECK_DESIGN.is_file():
        return "na", [], f"{CHECK_DESIGN.name} not found"
    failures, errors = [], []
    for design in designs:
        name = design.relative_to(ctx.root).as_posix()
        r = subprocess.run([sys.executable, str(CHECK_DESIGN), str(design)], capture_output=True, text=True)
        if r.returncode == 1:
            failures += [f"{name}: {line}" for line in r.stdout.splitlines() if line.strip()]
        elif r.returncode:
            errors.append(f"{name}: check_design.py exit {r.returncode}: {r.stderr.strip()}")
    if failures:
        return "fail", failures, None
    return ("na", [], "; ".join(errors)) if errors else ("pass", [], None)


def new_exceptions(ctx):
    """Flag added `raise`/`throw` statements and exception classes (py + ts); engine caps fail to warn."""
    hits = [f"{p}:{n}" for p, n, text in ctx.code_lines()
            if (NEW_EXCEPTION_PY if p.endswith(".py") else NEW_EXCEPTION_TS).search(text)]
    return ("fail" if hits else "pass"), hits, None


def _py_bound_names(source):
    """(line, name) for each name Python source binds: assignments, defs, classes, params, import aliases."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.lineno, node.name
        elif isinstance(node, ast.arg):
            yield node.lineno, node.arg
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            yield node.lineno, node.id
        elif isinstance(node, ast.alias) and node.asname:
            yield node.lineno, node.asname


def vague_names(ctx):
    """Fail when an added line binds a name from the configured deny-list (case-insensitive)."""
    deny = {w.lower() for w in ctx.config["vague_names"]["deny"]}
    hits = []
    for path, lines in ctx.added.items():
        suffix = Path(path).suffix
        if suffix == ".py":
            added = {n for n, _ in lines}
            try:
                names = list(_py_bound_names((ctx.root / path).read_text()))
            except (OSError, SyntaxError, ValueError):
                continue  # unreadable or unparsable: nothing reliable to report
            hits += [f"{path}:{n}" for n, name in names if n in added and name.lower() in deny]
        elif suffix in CODE_SUFFIXES:
            hits += [f"{path}:{n}" for n, text in lines
                     for m in TS_DECL.finditer(text) if m[1].lower() in deny]
    return ("fail" if hits else "pass"), hits, None


def no_builtin(reason):
    """A check with no built-in yet: always `na` with `reason`."""
    return lambda ctx: ("na", [], reason)


CHECKS = {
    "docstring_coverage": python_check(docstring_findings),
    "workaround_comments": workaround_comments,
    "commented_out_code": no_builtin("no built-in; needs project ruff/eslint"),
    "layer_contracts": no_builtin("no built-in; needs project ruff/eslint"),
    "pass_through": python_check(pass_through_findings),
    "interface_ratio": python_check(interface_ratio_findings),
    "new_exceptions": new_exceptions,
    "vague_names": vague_names,
    "design_twice_sections": design_twice_sections,
}


# --- Delegation to the project's own linters -------------------------------------------------
LINTER_TIMEOUT = 60  # seconds per tool run
LINTER_SUFFIXES = {"ruff": {".py"}, "eslint": {".ts", ".tsx", ".mts", ".cts"}}
RUFF_CONFIGS = ("ruff.toml", ".ruff.toml")
ESLINT_CONFIGS = ("eslint.config.js", "eslint.config.mjs", "eslint.config.cjs", "eslint.config.ts",
                  ".eslintrc", ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.json",
                  ".eslintrc.yaml", ".eslintrc.yml")


def linter_configured(tool, root):
    """True when the project itself configures `tool` (we never impose a config)."""
    def mentions(name, marker):
        f = root / name
        return f.is_file() and marker in f.read_text(errors="replace")
    if tool == "ruff":
        return any((root / n).is_file() for n in RUFF_CONFIGS) or mentions("pyproject.toml", "[tool.ruff")
    return any((root / n).is_file() for n in ESLINT_CONFIGS) or mentions("package.json", '"eslintConfig"')


def find_binary(tool, root):
    """Project-local node_modules/.bin first, then PATH; None when absent."""
    return shutil.which(tool, path=f"{root / 'node_modules' / '.bin'}") or shutil.which(tool)


def parse_findings(tool, stdout, root):
    """[(rule, relative_path, line)] from ruff/eslint JSON; ValueError/KeyError/TypeError on garbage."""
    def rel(p):
        p = Path(p)
        if not p.is_absolute():
            return p.as_posix()
        p = p.resolve()  # symlinked checkouts (macOS /var -> /private/var) must still match `root`
        return p.relative_to(root.resolve()).as_posix() if root.resolve() in p.parents else p.as_posix()
    data = json.loads(stdout)
    if not isinstance(data, list):
        raise ValueError("expected a JSON list")
    if tool == "ruff":
        return [(f["code"], rel(f["filename"]), f["location"]["row"]) for f in data]
    return [(m["ruleId"], rel(f["filePath"]), m["line"])
            for f in data for m in f["messages"] if m.get("ruleId")]


def run_linter(tool, files, ctx):
    """Findings [(rule, path, line)] from the project's `tool` over `files`, or None.

    None means "unusable" (not configured, no binary, timeout, crash, garbage output), so callers
    fall back to the built-in. Runs with the project's own config; exit 1 just means findings.
    """
    if tool in ctx.linter_runs:
        return ctx.linter_runs[tool]
    result = None
    if files and linter_configured(tool, ctx.root) and (binary := find_binary(tool, ctx.root)):
        flags = ["check", "--output-format", "json", "--no-cache"] if tool == "ruff" else ["-f", "json"]
        try:
            r = subprocess.run([binary, *flags, *files], cwd=ctx.root, capture_output=True,
                               text=True, timeout=LINTER_TIMEOUT)
            if r.returncode in (0, 1):
                result = parse_findings(tool, r.stdout, ctx.root)
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            result = None
    ctx.linter_runs[tool] = result
    return result


def rule_matches(rule, wanted):
    """A wanted entry matches the exact rule or, for ruff families like TRY, its prefix."""
    return any(rule == w or (w.isalpha() and rule.startswith(w)) for w in wanted)


def delegating(check_id, builtin):
    """Wrap `builtin` so a configured ruff/eslint decides `check_id`, else the built-in runs.

    Only findings on added lines count. Findings of all usable tools are merged; `via` names them.
    """
    def check(ctx):
        table = ctx.config["linters"].get(check_id, {})
        hits, used = [], []
        for tool, wanted in sorted(table.items()):
            if tool not in LINTER_SUFFIXES:
                continue
            files = sorted(p for p in ctx.added if Path(p).suffix in LINTER_SUFFIXES[tool])
            findings = run_linter(tool, files, ctx)
            if findings is None:
                continue
            used.append(tool)
            added = {(p, n): text for p, lines in ctx.added.items() for n, text in lines}
            for rule, path, line in findings:
                text = added.get((path, line))
                if text is None or not rule_matches(rule, wanted):
                    continue
                if check_id == "workaround_comments" and URL.search(text):
                    continue  # the URL rule applies to linter findings too
                hits.append(f"{path}:{line}")
        if not used:
            return builtin(ctx)
        return ("fail" if hits else "pass"), hits, None, "+".join(used)
    return check


def cap(check_id, status):
    """Engine rule: warn-only checks never report fail."""
    return "warn" if check_id in WARN_ONLY and status == "fail" else status


def run_check(check_id, check, ctx):
    """One verdict dict; a crashing check becomes `na` with the error as reason."""
    try:
        status, evidence, reason, via = (*check(ctx), None)[:4]  # via: linter that decided, if any
    except Exception as e:  # noqa: BLE001 - a broken check must not sink the report
        status, evidence, reason, via = "na", [], f"check crashed: {type(e).__name__}: {e}", None
    evidence = sorted(set(evidence))[:MAX_EVIDENCE]
    verdict = {"status": cap(check_id, status), "evidence": evidence}
    if via:
        verdict["via"] = via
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
    report = {cid: run_check(cid, delegating(cid, fn), ctx) for cid, fn in CHECKS.items()}
    print(json.dumps(report, indent=2, sort_keys=True))
    return 1 if any(v["status"] == "fail" for v in report.values()) else 0


if __name__ == "__main__":
    sys.exit(main())

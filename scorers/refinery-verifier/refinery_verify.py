#!/usr/bin/env python3
"""Refinery verification rubric: prompt, context, and scoring + Langfuse export.

Only third-party dependency: PyYAML, to read the rubric (every subcommand but
context). Runs the same under Claude Code, Hermes, or CI.

Subcommands
  rubric       Print the rubric as a judge prompt (with the verdict JSON schema).
  context      Print spec + git diff for the judge to read.
  score        Read a judge verdict (JSON), compute scores, push to Langfuse.
  sync-rubric  Publish rubric.yaml as a Langfuse prompt version (idempotent; score does it too).
  doctor       Check Langfuse config and connectivity.

--scorer picks the rubric (before the subcommand; default refinery-verifier):
  refinery-verifier  rubric.yaml here; prompt REFINERY_VERIFIER_PROMPT
                     (default refinery-verifier-rubric)
  design-review      ../design-review/rubric.yaml; prompt refinery-design-rubric

--results FILE (rubric, score): script check results,
{<script id>: {"status": "pass|fail|warn|na", "evidence": str or [str]}}.
pass/fail/na decides a `checked_by: script` check; the judge decides the rest,
and on warn must give evidence.

score prints result JSON; its `failed` lists each failed check with evidence.
Exit codes of score: 0 PASS, 1 FAIL, 2 error.

Rubric versioning: the scorer's rubric.yaml is published as its Langfuse prompt.
Each distinct parsed content (not comments or layout) is one prompt version, found
again via its label sha-<hash>. Score runs link to that version, so Langfuse shows
scores per rubric version.

Config file override: REFINERY_VERIFIER_ENV=/path/to/file. Real env vars always win.

Langfuse config (env or <repo root>/.env):
  LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_HOST (default https://cloud.langfuse.com)
"""
import argparse, base64, datetime, hashlib, json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCORERS = {
    "refinery-verifier": {
        "rubric": HERE / "rubric.yaml", "prompt": "refinery-verifier-rubric",
        "prompt_env": "REFINERY_VERIFIER_PROMPT", "score_name": "refinery_verification_rubric",
        "tag": "refinery-verifier", "dataset_description": "Refinery verifier cases"},
    "design-review": {
        "rubric": HERE.parent / "design-review" / "rubric.yaml", "prompt": "refinery-design-rubric",
        "prompt_env": None, "score_name": "refinery_design_review_rubric",
        "tag": "refinery-design-review", "dataset_description": "Refinery design review cases"},
}
SCORER = SCORERS["refinery-verifier"]  # set by --scorer
RUBRIC = RUBRIC_SHA = None  # set by load_rubric()
MAX_TEXT = 200_000  # cap on spec/diff text stored in Langfuse


def fail(message):
    """Print a one-line error and exit 2 (1 means a FAIL verdict)."""
    print(f"error: {' '.join(str(message).split())}", file=sys.stderr)
    sys.exit(2)


def load_rubric():
    """Read the scorer's rubric. Exits 2 if PyYAML is missing or the file is malformed."""
    global RUBRIC, RUBRIC_SHA
    path = SCORER["rubric"]
    try:
        import yaml
    except ImportError:
        fail(f"PyYAML is required to read {path.name} and is not installed for {sys.executable}")
    try:
        RUBRIC = yaml.safe_load(path.read_text(encoding="utf-8"))
        canonical = json.dumps(RUBRIC, sort_keys=True, separators=(",", ":"))
        RUBRIC_SHA = hashlib.sha256(canonical.encode()).hexdigest()[:12]
        render_rubric()  # touches every text field, so a missing one fails here
        for n in [RUBRIC["pass_threshold"], *(a["weight"] for a in RUBRIC["axes"])]:
            if not isinstance(n, (int, float)):
                raise ValueError(f"pass_threshold and weight must be numbers, got {n!r}")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError) as ex:
        fail(f"malformed {path}: {type(ex).__name__}: {ex}")


def env_file():
    override = os.environ.get("REFINERY_VERIFIER_ENV")
    if override:
        return Path(override).expanduser()
    f = HERE.parent.parent / ".env"
    return f


def load_env():
    f = env_file()
    if f.is_file():
        for line in f.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.removeprefix("export ").strip(), v.strip().strip("'\""))


def prompt_name():
    return (SCORER["prompt_env"] and os.environ.get(SCORER["prompt_env"])) or SCORER["prompt"]


def all_check_ids():
    return {f"{a['dimension']}.{c['id']}": a for a in RUBRIC["axes"] for c in a["checks"]}


# ---------------------------------------------------------------- script results
def load_results(path):
    """{script id: (status, [evidence])} from a --results file; {} without one."""
    if path is None:
        return {}
    if not path:
        raise ValueError("results file: empty path")
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        out = {}
        for sid, r in data.items():
            status = r.get("status") if isinstance(r, dict) else None
            if status not in ("pass", "fail", "warn", "na"):
                raise ValueError(f"{sid}: status must be pass|fail|warn|na")
            evidence = r.get("evidence", [])
            evidence = [evidence] if isinstance(evidence, str) else evidence
            if not (isinstance(evidence, list) and all(isinstance(e, str) for e in evidence)):
                raise ValueError(f"{sid}: evidence must be a string or a list of strings")
            out[sid] = (status, [e for e in evidence if e.strip()])
    except (OSError, ValueError) as ex:
        raise ValueError(f"results file {path}: {ex}") from None
    return out


def has_text(evidence):
    """True for a non-blank string."""
    return isinstance(evidence, str) and bool(evidence.strip())


def decided_by_script(check, results):
    """True if the script's result is final, so the judge does not grade the check."""
    return check.get("checked_by") == "script" and results.get(check.get("script"), ("warn",))[0] != "warn"


def apply_results(verdict, results):
    """The verdict with script-decided checks filled in. Raises if a warn lacks judge evidence."""
    checks = verdict.get("checks", {})
    if not isinstance(checks, dict):
        raise ValueError("verdict checks must be an object")
    checks = dict(checks)
    for ax in RUBRIC["axes"]:
        for c in ax["checks"]:
            cid, sid = f"{ax['dimension']}.{c['id']}", c.get("script")
            if sid not in results:
                continue
            status, evidence = results[sid]
            if decided_by_script(c, results):
                checks[cid] = {"status": status, "evidence": "; ".join(evidence)}
            elif status == "warn":
                entry = checks.get(cid)
                evidence = entry.get("evidence") if isinstance(entry, dict) else None
                if not has_text(evidence):
                    raise ValueError(f"{cid}: script `{sid}` warns; the judge must decide it and give evidence")
    return {**verdict, "checks": checks}


# ---------------------------------------------------------------- rubric
def render_rubric(results=None):
    """The judge prompt. `results` (from load_results) pre-fills and annotates checks."""
    results, asked = results or {}, []
    out = [f"# Rubric: {RUBRIC['rubric_name']} (sha {RUBRIC_SHA})", ""]
    for a in RUBRIC["axes"]:
        crit = " [CRITICAL: any fail = hard fail]" if a.get("critical") else ""
        out.append(f"## {a['title']} (weight {a['weight']}){crit}")
        if a.get("question"):
            out.append(a["question"])
        for c in a["checks"]:
            cid, sid = f"{a['dimension']}.{c['id']}", c.get("script")
            note, evidence = "", []
            if sid in results:
                status, evidence = results[sid]
                todo = ("already decided, do not grade" if decided_by_script(c, results) else
                        "you decide; evidence required" if status == "warn" else "you decide")
                note = f" [script `{sid}`: {status}; {todo}]"
            if not decided_by_script(c, results):
                asked.append(cid)
            out.append(f"- `{cid}`: {c['text']}{note}")
            out += [f"  - {e}" for e in evidence]
        out.append("")
    example = {"rubric_sha": RUBRIC_SHA,
               "checks": {k: {"status": "pass|fail|na", "evidence": "file:line or quote; required for fail"}
                          for k in asked},
               "summary": "2-4 sentences: overall assessment and the most important issues"}
    out += ["## Output format",
            f"Respond with ONLY one JSON object, every {'listed ' if results else ''}check id present:",
            "```json", json.dumps(example, indent=2), "```",
            "Use `na` only when a check genuinely cannot apply (e.g. spec has no stated edge cases). "
            "Do not give benefit of the doubt: if you cannot find evidence a check holds, mark it fail."]
    return "\n".join(out)


def cmd_rubric(a):
    try:
        results = load_results(a.results)
    except ValueError as ex:
        fail(ex)
    print(render_rubric(results))


# ---------------------------------------------------------------- context
def git(*args, cwd=None):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False, cwd=cwd)


def rubric_git_commit():
    """Last commit touching the rubric file in the scorer's own repo (not the repo under review)."""
    f = SCORER["rubric"]
    c = git("log", "-1", "--format=%h", "--", f.name, cwd=f.parent).stdout.strip()
    dirty = git("status", "--porcelain", "--", f.name, cwd=f.parent).stdout.strip()
    return (c + ("-dirty" if dirty else "")) if c else None


def cmd_context(a):
    spec = Path(a.spec).read_text() if a.spec else "(no spec file given)"
    base = a.base
    if a.diff_file:
        diff, stat = Path(a.diff_file).read_text(), ""
    else:
        if not base:
            for cand in ("origin/main", "origin/master", "main", "master"):
                if git("rev-parse", "--verify", "-q", cand).returncode == 0:
                    base = cand
                    break
        rng = f"{base}...HEAD" if base else "HEAD"
        stat = git("diff", "--stat", rng).stdout
        diff = git("diff", rng).stdout
        wt = git("diff", "HEAD").stdout  # uncommitted work too
        if wt and not a.committed_only:
            diff += "\n# --- uncommitted changes ---\n" + wt
    print(f"# SPEC\n{spec}\n\n# DIFF STAT\n{stat}\n# DIFF\n{diff}")


# ---------------------------------------------------------------- scoring
def compute(verdict):
    checks, valid = verdict.get("checks", {}), all_check_ids()
    unknown = sorted(set(checks) - set(valid))
    missing = sorted(set(valid) - set(checks))
    if unknown or missing:
        raise ValueError(f"verdict check ids mismatch; missing={missing} unknown={unknown}")
    axes, hard_fails, warnings, failed = {}, [], [], []
    vsha = verdict.get("rubric_sha")
    if vsha and vsha != RUBRIC_SHA:
        warnings.append(f"verdict written against rubric sha {vsha}, scored with {RUBRIC_SHA}")
    for ax in RUBRIC["axes"]:
        p = f = 0
        for c in ax["checks"]:
            cid = f"{ax['dimension']}.{c['id']}"
            if not isinstance(checks[cid], dict):
                raise ValueError(f"{cid}: check must be an object with status and evidence")
            st = str(checks[cid].get("status", "")).lower()
            if st not in ("pass", "fail", "na"):
                raise ValueError(f"{cid}: status must be pass|fail|na, got {st!r}")
            p += st == "pass"
            f += st == "fail"
            if st == "fail":
                evidence = checks[cid].get("evidence")
                failed.append({"check": cid, "evidence": evidence})
                if not any(map(has_text, evidence if isinstance(evidence, list) else [evidence])):
                    warnings.append(f"{cid}: fail without evidence")
                if ax.get("critical"):
                    hard_fails.append(cid)
        axes[ax["dimension"]] = {"score": (p / (p + f)) if (p + f) else None, "pass": p, "fail": f,
                                 "weight": ax["weight"]}
    live = {k: v for k, v in axes.items() if v["score"] is not None}
    wsum = sum(v["weight"] for v in live.values())
    raw = sum(v["score"] * v["weight"] for v in live.values()) / wsum if wsum else 0.0
    overall = 0.0 if hard_fails else raw
    verdict_label = "PASS" if (not hard_fails and overall >= RUBRIC["pass_threshold"]) else "FAIL"
    return {"overall": round(overall, 4), "raw": round(raw, 4), "verdict": verdict_label,
            "hard_fail": bool(hard_fails), "hard_fail_checks": hard_fails, "axes": axes,
            "failed": failed, "warnings": warnings}


# ---------------------------------------------------------------- langfuse
class Langfuse:
    def __init__(self):
        pk, sk = os.environ.get("LANGFUSE_PUBLIC_KEY"), os.environ.get("LANGFUSE_SECRET_KEY")
        if not (pk and sk):
            raise RuntimeError(f"LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY not set (env or {env_file()})")
        self.host = (os.environ.get("LANGFUSE_HOST") or os.environ.get("LANGFUSE_BASE_URL")
                     or "https://cloud.langfuse.com").rstrip("/")
        self.auth = "Basic " + base64.b64encode(f"{pk}:{sk}".encode()).decode()

    def req(self, method, path, body=None, extra=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.host + path, data=data, method=method,
                                   headers={"Authorization": self.auth, "Content-Type": "application/json",
                                            **(extra or {})})
        try:
            with urllib.request.urlopen(r, timeout=20) as resp:
                raw = resp.read().decode()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            if method == "GET" and e.code == 404:
                return None
            raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {e.read().decode()[:300]}") from None

    def post(self, path, body, extra=None):
        return self.req("POST", path, body, extra)

    def get(self, path):
        return self.req("GET", path)

    def ensure_rubric_version(self, labels=()):
        """Return {name, version, created}; publish the rubric as a new prompt version if its sha is new."""
        name, sha_label = prompt_name(), f"sha-{RUBRIC_SHA}"
        q = urllib.parse.quote(name, safe="")
        found = self.get(f"/api/public/v2/prompts/{q}?label={sha_label}")
        if found:
            new = [l for l in labels if l not in found.get("labels", [])]
            if new:
                self.req("PATCH", f"/api/public/v2/prompts/{q}/versions/{found['version']}", {"newLabels": new})
            return {"name": name, "version": found["version"], "created": False}
        g = rubric_git_commit()
        p = self.post("/api/public/v2/prompts", {
            "type": "text", "name": name, "prompt": render_rubric(),
            "config": {"rubric": RUBRIC, "rubric_sha": RUBRIC_SHA, "git_commit": g},
            "labels": [sha_label, *labels], "tags": [SCORER["tag"]],
            "commitMessage": f"{RUBRIC['rubric_name']} sha {RUBRIC_SHA} (git {g})"})
        return {"name": name, "version": p["version"], "created": True}

    def emit_span(self, trace_id, name, tin, tout, meta, tags, own_trace, prompt=None, model=None):
        """One generation observation via OTLP/HTTP JSON (legacy ingestion trace-create removed 2026-11-16).
        Trace-level attributes are set only when we own the trace."""
        def kv(k, v):
            return {"key": k, "value": v}
        s_ = lambda x: {"stringValue": x}
        j = lambda x: {"stringValue": json.dumps(x)}
        attrs = [kv("langfuse.observation.type", s_("generation")),
                 kv("langfuse.observation.output", j(tout))]
        if tin is not None:
            attrs.append(kv("langfuse.observation.input", j(tin)))
        attrs += [kv(f"langfuse.observation.metadata.{k}", s_(str(v))) for k, v in meta.items()]
        if prompt:
            attrs += [kv("langfuse.observation.prompt.name", s_(prompt["name"])),
                      kv("langfuse.observation.prompt.version", {"intValue": str(prompt["version"])})]
        if model:
            attrs.append(kv("langfuse.observation.model.name", s_(model)))
        if own_trace:
            attrs += [kv("langfuse.trace.name", s_(name)),
                      kv("langfuse.trace.tags", {"arrayValue": {"values": [s_(t) for t in tags]}}),
                      kv("langfuse.trace.output", j(tout))]
            if tin is not None:
                attrs.append(kv("langfuse.trace.input", j(tin)))
            attrs += [kv(f"langfuse.trace.metadata.{k}", s_(str(v))) for k, v in meta.items()]
        t = str(time.time_ns())
        span = {"traceId": trace_id, "spanId": uuid.uuid4().hex[:16], "name": name, "kind": 1,
                "startTimeUnixNano": t, "endTimeUnixNano": t, "attributes": attrs}
        body = {"resourceSpans": [{"resource": {"attributes": [kv("service.name", s_(SCORER["tag"]))]},
                                   "scopeSpans": [{"scope": {"name": SCORER["tag"]}, "spans": [span]}]}]}
        self.post("/api/public/otel/v1/traces", body, {"x-langfuse-ingestion-version": "4"})


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def push(res, verdict, a, meta):
    lf = Langfuse()
    info = {"host": lf.host}
    try:
        prompt = lf.ensure_rubric_version()
        meta["rubric_version"] = prompt["version"]
        info["rubric_prompt"] = prompt
    except Exception as ex:  # still score, just unlinked from a prompt version
        prompt = None
        info["rubric_prompt_error"] = str(ex)
        print(f"warning: rubric version sync failed: {ex}", file=sys.stderr)
    trace_id = a.trace_id or uuid.uuid4().hex
    ti = {}
    if a.spec: ti["spec"] = Path(a.spec).read_text()[:MAX_TEXT]
    if a.diff_file: ti["diff"] = Path(a.diff_file).read_text()[:MAX_TEXT]
    out = {"verdict": res["verdict"], "overall": res["overall"], "summary": verdict.get("summary", ""),
           "checks": verdict["checks"]}
    tags = [SCORER["tag"], RUBRIC["rubric_name"], f"rubric-sha:{RUBRIC_SHA}"]
    if prompt:
        tags.append(f"rubric-v{prompt['version']}")
    lf.emit_span(trace_id, a.name, ti or None, out, meta, tags, own_trace=not a.trace_id,
                 prompt=prompt, model=a.verifier_model)
    scores = [(a.name, res["overall"], "NUMERIC", verdict.get("summary", "")[:1000]),
              (f"{a.name}.raw", res["raw"], "NUMERIC", "weighted score before hard-fail cap"),
              (f"{a.name}.verdict", res["verdict"], "CATEGORICAL", ""),
              (f"{a.name}.hard_fail", 1 if res["hard_fail"] else 0, "BOOLEAN",
               ", ".join(res["hard_fail_checks"]))]
    for dim, ax in res["axes"].items():
        if ax["score"] is not None:
            fails = [k.split(".", 1)[1] + ": " + str(v.get("evidence", ""))[:200]
                     for k, v in verdict["checks"].items()
                     if k.startswith(dim + ".") and v["status"] == "fail"]
            scores.append((f"{a.name}.{dim}", round(ax["score"], 4), "NUMERIC", "; ".join(fails)))
    for cid, v in verdict["checks"].items():  # one categorical score per check: pass|fail|na
        scores.append((f"{a.name}.{cid}", str(v["status"]).lower(), "CATEGORICAL",
                       str(v.get("evidence", ""))[:500]))
    ids = []
    for name, val, dt, cmt in scores:
        body = {"id": f"{trace_id}-{name}", "traceId": trace_id, "name": name, "value": val,
                "dataType": dt, "comment": cmt or None, "metadata": meta}
        ids.append(lf.post("/api/public/scores", body).get("id", body["id"]))
    info.update(trace_id=trace_id, scores_pushed=len(ids))
    item_id = a.dataset_item_id
    if a.dataset and not item_id:
        lf.post("/api/public/v2/datasets", {"name": a.dataset, "description": SCORER["dataset_description"]})
        item = lf.post("/api/public/dataset-items", {
            "datasetName": a.dataset, "input": ti or {"note": "no spec/diff supplied"},
            "expectedOutput": {"verdict": res["verdict"], "axes": {k: v["score"] for k, v in res["axes"].items()}},
            "metadata": meta, "sourceTraceId": trace_id})
        item_id = item.get("id")
        info["dataset_item"] = item_id
    if item_id:  # one dataset run per rubric version -> compare versions side by side
        run = a.run_name or f"{prompt_name()}-" + (f"v{prompt['version']}" if prompt else f"sha-{RUBRIC_SHA}")
        lf.post("/api/public/dataset-run-items", {"runName": run, "datasetItemId": item_id,
                                                  "traceId": trace_id, "metadata": meta})
        info["dataset_run"] = run
    return info


def autometa(a):
    m = {"rubric": RUBRIC["rubric_name"], "rubric_sha": RUBRIC_SHA, "rubric_git": rubric_git_commit(),
         "agent_model": a.agent_model, "verifier_model": a.verifier_model,
         "task_id": a.task_id, "repo": a.repo, "commit": a.commit, "harness": a.harness}
    if not m["repo"]:
        r = git("config", "--get", "remote.origin.url").stdout.strip()
        m["repo"] = r or None
    if not m["commit"]:
        c = git("rev-parse", "--short", "HEAD").stdout.strip()
        m["commit"] = c or None
    for kv in a.meta or []:
        k, _, v = kv.partition("=")
        m[k] = v
    return {k: v for k, v in m.items() if v}


def cmd_score(a):
    load_env()
    try:
        raw = sys.stdin.read() if a.verdict == "-" else Path(a.verdict).read_text()
        s, e = raw.find("{"), raw.rfind("}")  # tolerate prose / code fences around the JSON
        verdict = apply_results(json.loads(raw[s:e + 1]), load_results(a.results))
        res = compute(verdict)
    except (ValueError, OSError) as ex:
        print(f"error: {ex}", file=sys.stderr)
        return 2
    meta = autometa(a)
    out = {**res, "rubric_sha": RUBRIC_SHA, "langfuse": "skipped"}
    if not a.dry_run:
        try:
            out["langfuse"] = push(res, verdict, a, meta)
        except Exception as ex:  # never let telemetry change the verdict
            out["langfuse"] = {"error": str(ex)}
            print(f"warning: langfuse export failed: {ex}", file=sys.stderr)
    print(json.dumps(out, indent=2))
    return 0 if res["verdict"] == "PASS" else 1


def cmd_sync_rubric(a):
    load_env()
    try:
        p = Langfuse().ensure_rubric_version(labels=a.label or ())
    except Exception as ex:
        print(f"error: {ex}", file=sys.stderr)
        return 2
    print(json.dumps({**p, "rubric_sha": RUBRIC_SHA, "labels_added": a.label or []}, indent=2))


def cmd_doctor(_):
    load_env()
    f = env_file()
    print(f"config:  {f} ({'found' if f.is_file() else 'missing'})")
    print(f"rubric:  {RUBRIC['rubric_name']} sha {RUBRIC_SHA}, prompt {prompt_name()}")
    try:
        lf = Langfuse()
    except RuntimeError as ex:
        print(f"FAIL {ex}")
        return 2
    print(f"host:    {lf.host}")
    for label, path in (("health", "/api/public/health"), ("auth", "/api/public/projects")):
        try:
            r = lf.get(path)
        except Exception as ex:
            print(f"FAIL {label}: {ex}")
            return 2
        if r is None:
            print(f"FAIL {label}: 404 (wrong LANGFUSE_HOST?)")
            return 2
        extra = f" (project {r['data'][0].get('name')})" if label == "auth" and r.get("data") else ""
        print(f"ok      {label}{extra}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--scorer", choices=SCORERS, default="refinery-verifier", help="which rubric")
    sp = p.add_subparsers(dest="cmd", required=True)
    rb = sp.add_parser("rubric")
    rb.set_defaults(fn=cmd_rubric)
    c = sp.add_parser("context")
    c.add_argument("--spec"); c.add_argument("--base"); c.add_argument("--diff-file")
    c.add_argument("--committed-only", action="store_true")
    c.set_defaults(fn=cmd_context)
    s = sp.add_parser("score")
    s.add_argument("--verdict", default="-", help="verdict JSON file, or - for stdin")
    s.add_argument("--name", help="Langfuse score/trace name (default per --scorer)")
    s.add_argument("--trace-id", help="attach scores to an existing trace (else a new one is created)")
    s.add_argument("--spec"); s.add_argument("--diff-file", help="stored on the trace for later dataset use")
    s.add_argument("--dataset", help="also add this case to a Langfuse dataset")
    s.add_argument("--dataset-item-id", help="re-score an existing dataset item (links it to this run)")
    s.add_argument("--run-name", help="dataset run name (default <prompt>-v<rubric version>)")
    s.add_argument("--task-id"); s.add_argument("--repo"); s.add_argument("--commit")
    s.add_argument("--agent-model", help="model that WROTE the code")
    s.add_argument("--verifier-model", help="model that judged it")
    s.add_argument("--harness", help="claude-code | hermes | ci")
    s.add_argument("--meta", action="append", metavar="K=V")
    s.add_argument("--dry-run", action="store_true", help="compute only, no Langfuse call")
    s.set_defaults(fn=cmd_score)
    for parser in (rb, s):
        parser.add_argument("--results", metavar="FILE", help="script check results JSON")
    r = sp.add_parser("sync-rubric", help="publish rubric.yaml as a Langfuse prompt version")
    r.add_argument("--label", action="append", help="extra label for this version, e.g. production")
    r.set_defaults(fn=cmd_sync_rubric)
    sp.add_parser("doctor", help="check Langfuse config and connectivity").set_defaults(fn=cmd_doctor)
    a = p.parse_args()
    global SCORER
    SCORER = SCORERS[a.scorer]
    if a.fn is cmd_score:
        a.name = a.name or SCORER["score_name"]
    if a.fn is not cmd_context:
        load_rubric()
    sys.exit(a.fn(a) or 0)


if __name__ == "__main__":
    main()

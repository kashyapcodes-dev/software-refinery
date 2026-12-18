# software-refinery

Versioned definition of my software refinery: workers, skills, scorers, context for Claude Code and Hermes. See [PLANNING.md](PLANNING.md) and [GLOSSARY.md](GLOSSARY.md).

```
scripts/install.sh          # link everything into ~/.claude and ~/.hermes (safe to re-run)
scripts/install.sh --check  # verify, change nothing
scripts/install.sh --help   # usage; other arguments are rejected
```

Clone anywhere; `install.sh` links the repo at `~/.software-refinery`, so re-run it if you move the clone. It also enables the gitleaks pre-commit hook (needs `brew install gitleaks`).

The checkout is live: keep it on `main`; do branch work in a git worktree. Updating it changes the skills for every repo at once, so update the install only after in-flight milestones finish.

Flow: each task merges into the milestone branch `sr/<key>` once its checks pass; one review, then QA, cover that branch; `main` changes only at release (Gate 3).

Publishing: Never push straight to `main`; every change reaches `main` through a PR. Work branches may be pushed after a clean secret scan (`sr push`, `sr land`, `sr sweep --publish`), so each milestone shows as a draft PR from its first task. Only `sr-release` or a human merges, and whether a merge needs human approval is decided by `close-milestone`, "Approval". "refinery status" sweeps every unpublished branch to a draft PR; to hold one back, see the refinery skill's Status section first.

Publishing: Never push straight to `main`; every change reaches `main` through a PR. Work branches may be pushed after a clean secret scan (`sr push`, `sr land`, `sr sweep --publish`), so each milestone shows as a draft PR from its first task. Only `sr-release` or a human merges, and whether a merge needs human approval is set by the gate policy (#38). "refinery status" sweeps every unpublished branch to a draft PR; to hold one back, see the refinery skill's Status section first.

| Worker | Runtime | Skill |
|---|---|---|
| sr-pm | Hermes, Claude Code | write-spec |
| sr-architect | Hermes, Claude Code | design-plan |
| sr-coder | Hermes, Claude Code | implement-task |
| sr-reviewer | Hermes, Claude Code | review-task |
| sr-qa | Hermes, Claude Code | qa-verify |
| sr-release | Hermes, Claude Code | close-milestone |
| foreman (default profile) | Hermes | refinery |
| verifier | Claude Code | scorer `refinery-verifier` |

Scorers: `refinery-verifier`, `design-review` (advisory), both run by `scorers/refinery-verifier/refinery_verify.py`.

Work is tracked in GitHub issues, or in `.refinery/spec.md` when unavailable (`tracker` skill).

### Allow rule for `sr`

`sr` reads tasks, sets state, adds notes, runs checks and merges tasks into the milestone branch (GitHub trackers only). It also pushes work branches and opens or closes their PRs. For unattended workers, Human adds this single rule to their own settings (`<you>` = your user name):

```
Bash(python3 /Users/<you>/.software-refinery/scripts/sr:*)
```

- Covers only the main-install copy at that path, never a task worktree's `scripts/sr`.
- Stop workers editing that copy with Edit deny rules on the path and on its link target (this clone): `Edit(//Users/<you>/.software-refinery/scripts/sr)` and `Edit(//<clone>/scripts/sr)`. This does not stop shell writes; review is the guard. Releasing a change to `sr` changes the allowed script.
- Risk: the rule lets workers publish to `origin` (never `main`), and allows whatever the owner's `done_when`, `.sr-checks` and branch tests execute, in any `-C` repo.
- `.sr-checks`: tracked file on main, one check command per line (`#` comments). A task branch can add lines, not remove them. Without it (and none added by the branch), `check` and `land` refuse.

Gates: 1 approve spec · 2 approve plan · 3 approve milestone close (only when `close-milestone`, "Approval" requires it). Projects live in `~/refinery/<slug>`.
Scorer secrets (Langfuse) live in the gitignored dotenv file at the repo root, shared by all skills.

### refinery-verifier + Langfuse

Langfuse is optional: without keys, scoring still prints the verdict and only warns that the export failed. With `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` set (even for another project), `score` uploads verdicts, check evidence, repo URL and any spec/diff passed to it, to `LANGFUSE_HOST` (default `https://cloud.langfuse.com`).

Config is read from real env vars first, then the repo-root dotenv file (override the path with `REFINERY_VERIFIER_ENV`). Any harness that can run `python3` with PyYAML works:

```
LANGFUSE_HOST=https://langfuse.example.internal   # self-hosted base URL, no trailing /api
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
```

`refinery_verify.py doctor` checks config, reachability and keys.

Requirement: PyYAML for the workers' `python3` (the rubric is YAML). `install.sh` checks for it but never installs it. Homebrew Python is externally managed; one option: `python3 -m pip install --user --break-system-packages pyyaml`.

Tests (local Langfuse stand-in; also need git and bash): `uv run --frozen pytest -q`. [uv](https://docs.astral.sh/uv/) is needed for development (tests) only, not to use the refinery.

Rubric versioning: each distinct parsed content of `scorers/refinery-verifier/rubric.yaml` (comments and layout don't count) is a version of the Langfuse prompt `refinery-verifier-rubric` (label `sha-<hash>`), created on first `score` after an edit. Every score run links to it, so Prompts → `refinery-verifier-rubric` → Metrics shows scores per rubric version. Each check is also its own categorical score (`refinery_verification_rubric.<axis>.<check>` = pass/fail/na) for fail-rate charts.

- `sync-rubric [--label production]`: publish/label the current rubric without scoring.
- `score --dataset refinery-verifier-cases`: saves the case; runs are grouped as `refinery-verifier-rubric-v<N>`.
- `score --dataset-item-id <id>`: re-score a saved case under the current rubric, then compare runs in Datasets.

### design-review

Same script, `--scorer design-review` before the subcommand (default: `refinery-verifier`). Rubric `scorers/design-review/rubric.yaml`, prompt `refinery-design-rubric`, scores `refinery_design_review_rubric.<axis>.<check>`. `REFINERY_VERIFIER_PROMPT` does not apply.

```
refinery_verify.py --scorer design-review rubric [--results r.json]
refinery_verify.py --scorer design-review score --verdict v.json [--results r.json] [--dataset refinery-design-cases]
refinery_verify.py --scorer design-review sync-rubric
```

`--results`: script check results, `{<script id>: {"status": "pass|fail|warn|na", "evidence": str or [str]}}`, keyed by a check's `script:` value. `pass`/`fail`/`na` decides a `checked_by: script` check; the judge decides the rest, and on `warn` must give evidence.

`score` exit codes: 0 PASS, 1 FAIL, 2 error.

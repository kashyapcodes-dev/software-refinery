# software-refinery

Versioned definition of my software refinery: workers, skills, scorers, context for Claude Code and Hermes. See [PLANNING.md](PLANNING.md) and [GLOSSARY.md](GLOSSARY.md).

```
scripts/install.sh          # link everything into ~/.claude and ~/.hermes (safe to re-run)
scripts/install.sh --check  # verify, change nothing
```

Clone anywhere; `install.sh` links the repo at `~/.software-refinery`, so re-run it if you move the clone. It also enables the gitleaks pre-commit hook (needs `brew install gitleaks`).

The checkout is live: keep it on `main`; do branch work in a git worktree.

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

Work is tracked in GitHub issues, or in `.refinery/spec.md` when unavailable (`tracker` skill).

Gates: 1 approve spec · 2 approve plan · 3 approve milestone close. Projects live in `~/refinery/<slug>`.
Scorer secrets (Langfuse) live in the gitignored dotenv file at the repo root, shared by all skills.

### refinery-verifier + Langfuse

Config is read from real env vars first, then the repo-root dotenv file (override the path with `REFINERY_VERIFIER_ENV`). Any harness that can run `python3` with PyYAML works:

```
LANGFUSE_HOST=https://langfuse.example.internal   # self-hosted base URL, no trailing /api
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
```

`refinery_verify.py doctor` checks config, reachability and keys.

Requirement: PyYAML for the workers' `python3` (the rubric is YAML). `install.sh` checks for it but never installs it. Homebrew Python is externally managed; one option: `python3 -m pip install --user --break-system-packages pyyaml`.

Tests (local Langfuse stand-in, needs PyYAML): `python -m unittest discover -s tests`.

Rubric versioning: each distinct parsed content of `scorers/refinery-verifier/rubric.yaml` (comments and layout don't count) is a version of the Langfuse prompt `refinery-verifier-rubric` (label `sha-<hash>`), created on first `score` after an edit. Every score run links to it, so Prompts → `refinery-verifier-rubric` → Metrics shows scores per rubric version. Each check is also its own categorical score (`refinery_verification_rubric.<axis>.<check>` = pass/fail/na) for fail-rate charts.

- `sync-rubric [--label production]`: publish/label the current rubric without scoring.
- `score --dataset refinery-verifier-cases`: saves the case; runs are grouped as `refinery-verifier-rubric-v<N>`.
- `score --dataset-item-id <id>`: re-score a saved case under the current rubric, then compare runs in Datasets.

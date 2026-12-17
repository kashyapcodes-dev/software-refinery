# software-refinery — Planning

Versioned definition of my software refinery: workers, skills, scorers, context. Inspired by [mattpocock/skills](https://github.com/mattpocock/skills); vocabulary and layout borrowed from the [Open Factory Spec](https://github.com/warpdotdev/open-factory-spec). Terms: see [GLOSSARY.md](GLOSSARY.md).

**Status:** v0 migrated and installed.

---

## Goals

1. **Single source of truth** for every worker, skill, scorer and context file the refinery uses. No hand-edited copies elsewhere.
2. **Available in both runtimes:** Claude Code and Hermes.
3. **Cheap to add:** new skill = one folder + `SKILL.md`.
4. **Portable format:** Agent Skills (`SKILL.md` + frontmatter).
5. **Earned, not speculative:** add only after wanting it twice; delete what doesn't help.
6. **Trunk-based:** short branches, small merges, conventional commits.

## Non-goals

- Not general personal skills. Code / software engineering only (trading, writing, etc. stay elsewhere).
- Not Claude.ai. Its uploaded skills stay there; nothing here is uploaded.
- Not third-party skills. mattpocock/vercel skills keep coming via `npx skills` / plugins into `~/.agents/skills`. To change one, fork it in under my own name and uninstall the original.
- Not project-specific config. Per-repo `CLAUDE.md`/`AGENTS.md`/skills stay in their repos.
- Not full OFS conformance. No `factory.yaml` or schema validation until something would read it.
- Not a runtime or orchestration engine.
- No secrets, tokens, env files or personal data.
- Not public (for now).

---

## Decisions

| # | Decision |
|---|---|
| D1 | Repo can be cloned anywhere (keep it out of cloud-synced folders; `~/refinery/` is for projects); `install.sh` links it at `~/.software-refinery`. Private GitHub remote, gitleaks pre-commit. |
| D2 | Absorb the earlier `software-factory` folder (skills, souls, templates, setup script) as v0. Expect heavy pruning later. |
| D3 | OFS vocabulary + layout (`workers/`, `skills/`, `scorers/`, `stages/` when needed). No `factory.yaml` yet. |
| D4 | A **worker** is one runtime-agnostic file, `workers/<name>/worker.md` (frontmatter for Claude Code; Hermes reads it as `SOUL.md`). |
| D5 | `sr-*` workers → Hermes and Claude Code. `verifier` → Claude Code only. Skills → both. |
| D6 | Verifier rubric + `refinery_verify.py` move to `scorers/refinery-verifier/`; `workers/verifier/worker.md` calls them there. |
| D7 | Vault souls (`software-factory/souls`) are the source: they match the trunk-based README; running profile copies were an older design (`integration` branch). |
| D8 | Templates move into their owning skill (`skills/write-spec/templates/spec.md`, …). |
| D9 | Rename colliding skills: `code-review` → `review-task`, `ship` → `close-milestone`. No prefixes otherwise. |
| D10 | Context: `context/CLAUDE.md` → `~/.claude/CLAUDE.md`. Hermes `~/.hermes/SOUL.md` is left to each user. |
| D11 | Distribution: one idempotent `scripts/install.sh` (replaces `setup_factory.sh`): create missing profiles, symlink workers into profiles, set every profile's `skills.external_dirs` to repo `skills/`, symlink Claude Code skills/agents/context, disable Hermes `agent-importers`, disable skill-creation nudge on `sr-*` profiles. |
| D12 | The checkout is live. The checkout stays on `main`; branch work happens in a separate git worktree. |
| D13 | v0 testing = `install.sh --check` (symlinks resolve, profiles list skills, Claude Code sees `verifier`). Scorer/benchmark evals later. |
| D15 | No Kanban. Tracker = GitHub issues, else a local spec file; protocol lives once in `skills/tracker`. |
| D17 | Rubrics are YAML; the scorer depends on PyYAML (`yaml.safe_load` only). Rubric sha = sha256 of the canonical JSON of the parsed content, so comments and layout don't make a new version. |
| D18 | One scorer script; `--scorer` picks the rubric, prompt and score names from a table in the script. |
| D19 | `sr-architect` designs twice: two fresh-context drafts under different constraints, then comparison and synthesis. A stdlib structure check gates plan approval. |
| D20 | One review per milestone. Tasks merge into `sr/<key>` on green checks; review and QA cover that branch; `main` changes only at release, Gate 3 (see D22). |
| D21 | uv for development only: `pyproject.toml` + `uv.lock` run the tests. Using the refinery needs no uv. |
| D22 | Conditional Gate 3: a reviewed and QA'd milestone that is safe to undo merges without Human. The rule is stated once, in `close-milestone`, "Approval"; `sr-release` judges it. |

---

## v0 layout

```
software-refinery/
├── README.md
├── PLANNING.md
├── GLOSSARY.md
├── context/
│   ├── CLAUDE.md
│   └── design-principles.md
├── workers/
│   ├── sr-pm/worker.md
│   ├── sr-architect/worker.md
│   ├── sr-coder/worker.md
│   ├── sr-reviewer/worker.md
│   ├── sr-qa/worker.md
│   ├── sr-release/worker.md
│   └── verifier/worker.md
├── skills/
│   ├── tracker/             # shared protocol
│   ├── refinery/            # foreman
│   ├── write-spec/
│   ├── design-plan/
│   ├── implement-task/
│   ├── review-task/
│   ├── qa-verify/
│   └── close-milestone/
├── scorers/
│   ├── refinery-verifier/   # rubric.yaml, refinery_verify.py
│   └── design-review/       # rubric.yaml
├── scripts/
│   └── install.sh
└── tests/                   # pytest, local Langfuse stand-in
```

## Migration steps

1. Create the repo, `git init`, move PLANNING/GLOSSARY in.
2. Copy refinery skills (renaming D9), templates (D8), live souls (D7), verifier + scorer (D6), context files (D10).
3. Fix internal references (skill names in souls, verifier script path).
4. Write `install.sh` + `--check`; run; verify in Hermes and Claude Code.
5. Private GitHub remote, gitleaks hook, first commit.
6. Delete old locations (D14).

## Open later

- When to add `factory.yaml` + blueprint (stages, gates) per OFS.
- Scorer-driven evals / benchmarks.
- How a learning gets promoted into a skill.
- Deprecating a skill safely.

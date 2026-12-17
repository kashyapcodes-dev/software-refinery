# Glossary

Terms borrowed from the [Open Factory Spec](https://github.com/warpdotdev/open-factory-spec) where they fit.

**Software refinery** (short: **refinery**) — the system that turns an idea into shipped code using workers, skills and gates. This repo is its versioned definition (workers, skills, scorers, context), not the running system.

**Project** — a codebase the refinery works on. Not part of the refinery.

**Runtime** — a program that loads refinery parts and runs them: Claude Code or Hermes.
_Avoid:_ harness, platform, client.

**Worker** — one role: its purpose, what it may touch, and which skills it runs. Defined once, in a runtime-agnostic file.
_Avoid:_ agent, profile, subagent, persona (those are runtime-specific renderings of a worker).

**Foreman** — the single worker that routes work to other workers and owns the gates.
_Avoid:_ front desk, orchestrator.

**Skill** — a repeatable procedure a worker or human session loads on demand (`SKILL.md`).

**Scorer** — a rubric plus tooling that grades a worker's output against a spec.
_Avoid:_ verifier (that's a worker that runs a scorer).

**Tracker** — where a project's spec, tasks and approvals live: GitHub issues, else a local spec file.

**Milestone** — the tasks of one spec, released together.

**Milestone branch** — `sr/<key>`: collects a milestone's tasks; reviewed and tested as a whole, then merged to `main` at Gate 3 through a PR.

**Experiment** — a claimed improvement to the refinery, written as a hypothesis before its result is known and later given a verdict. One file, `experiments/<id>.md`.

**Gate** — a point where work pauses for human approval before moving on. Gate 3 (merge to `main`) pauses only when `close-milestone`, "Approval" says so.

**One-way door** — a change that is costly or impossible to undo. The list is in `close-milestone`, "Approval".

**Two-way door** — any other change.

**Context** — always-on rules loaded into every session of a runtime, regardless of task.
_Avoid:_ memory (memory is facts a runtime learned, not rules the refinery defines).

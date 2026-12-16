---
name: design-plan
description: sr-architect skill. From an approved spec, writes a design and commit-sized tasks, blocks for approval (Gate 2), then records the tasks under the spec (Tasks comment on the spec issue, or the local spec file).
version: 0.5.0
metadata:
  hermes:
    tags: [sdlc, architecture, planning]
---

# Design and plan

Write only in this spec's `.refinery/<key>/` folder; anything tracked in the repo goes in a
worktree (see `tracker`).

1. Read the spec and the repo's CLAUDE.md/ADRs. If the spec isn't approved, block and stop.
2. Is this a re-run? `APPROVED` → go to step 5. `CHANGES:` → revise the final design in
   `.refinery/<key>/design.md` (no new drafts unless Human asks), then go to step 4.
3. **Design it twice.** Get two drafts, A and B, from the same spec, each under its own constraint.
   - **Constraints.** Default: A = smallest interface (fewest public entry points and
     parameters; complexity pushed down into the module), B = most general-purpose (the general
     case the spec implies, not only the literal ACs). Pick a better-fitting pair if you see one
     (e.g. boring vs best-fit stack, data-first vs behaviour-first). The two must differ.
   - **Fresh contexts, never `fork`;** you don't write either draft yourself. Launch both in one
     turn, before you read or write either. Claude Code: two `general-purpose` Agent calls; no
     Agent tool → two `claude -p "<prompt>"`. Hermes: two
     `hermes -p sr-architect chat -Q -q "<prompt>"`.
   - **Each prompt** holds only: REPO, where the spec is, that run's constraint, and "Draft a
     design: approach, stack, interfaces, data model, tests, risks. Draft only: don't run
     design-plan, write no files, don't read any `design.md` under `.refinery/`, issue comments or other
     drafts. Reply with prose (sketches may be added); headings `###` or deeper."
   - A run that fails or returns nothing → block with the reason. Never more than two runs.
   - **Synthesize** into `.refinery/<key>/design.md` from `templates/design.md` (in this skill's
     folder): both drafts with their constraints, the comparison table, then Synthesis. The
     sections above them describe the synthesized design. Bias: the most boring design that
     meets the spec.
   - **ADR repos** (decisions recorded as ADRs): same file, same check; it stays uncommitted.
     Each new decision becomes an ADR *task* in the plan. Paste the whole file verbatim into
     that task's block (`context:`), inside a `~~~~` fence so its headings don't split the task
     list. No ADR task → paste it into the plan summary note instead (local: the spec log).
4. **Draft tasks** as task blocks (see `tracker`): github → the single Tasks comment on the spec issue (`<!-- sr:tasks -->`);
   local → under `## Tasks` in `.refinery/<key>/spec.md`. Rules:
   - **One task = one squash commit** on main, with a conventional commit message that
     follows the repo's convention.
   - Each task is independently reviewable, and `main` stays green after it lands.
   - Each task names the AC ids it covers and runnable `done_when` commands. `done_when` grammar
     (`sr` refuses anything else, prose included): one `command` in backticks on the field line, or
     `- ` bullets of exactly one backticked command each.
   - Main needs a tracked `.sr-checks` (the repo's checks, one shell command per line, `#`
     comments). If absent, the first task adds it and the others depend on that task.
   - Make the dependencies real (needs X's files or tools), not "do in order". Maximize
     what can run in parallel.
   - Every AC in the spec is covered by at least one task. List any it can't cover.
   **Gate.** After your last design edit, run in REPO:
   `python3 <this skill's folder>/scripts/check_design.py .refinery/<key>/design.md`. It fails → fix
   and re-run; if you can't, block with its output as the reason, never "approve plan". Never suggest Human waive a failing check.
   It passes → ADR repo: make sure the pasted copy matches the file. Note a summary (task count,
   critical path, first parallel wave), then block "Awaiting Human: approve plan". Stop.
5. After APPROVED: set each block's `state: todo` in the Tasks comment (github) or the spec
   file (local). Do **not** create issues. End `DONE`.

---
name: design-plan
description: sr-architect skill. From an approved spec, writes a design and commit-sized tasks, blocks for approval (Gate 2), then records the tasks under the spec (Tasks comment on the spec issue, or the local spec file).
version: 0.2.0
metadata:
  hermes:
    tags: [sdlc, architecture, planning]
---

# Design and plan

1. Read the spec and the repo's CLAUDE.md/ADRs. If the spec isn't approved, block and stop.
2. Is this a re-run? `APPROVED` → go to step 5. `CHANGES:` → revise, then go to step 4.
3. **Design:** if the repo records decisions as ADRs, any new decision becomes an ADR
   *task* in the plan, not a file you write now. Otherwise write `.refinery/design.md` from
   `templates/design.md` (in this skill's folder). Use the most boring stack that fits.
4. **Draft tasks** as task blocks (see `tracker`): github → the single Tasks comment on the spec issue (`<!-- sr:tasks -->`);
   local → under `## Tasks` in `.refinery/spec.md`. Rules:
   - **One task = one squash commit** on main, with a conventional commit message that
     follows the repo's convention.
   - Each task is independently reviewable, and `main` stays green after it lands.
   - Each task names the AC ids it covers and runnable `done_when` commands.
   - Make the dependencies real (needs X's files or tools), not "do in order". Maximize
     what can run in parallel.
   - Every AC in the spec is covered by at least one task. List any it can't cover.
   Note a summary (task count, critical path, first parallel wave), then block
   "Awaiting Human: approve plan". Stop.
5. After APPROVED: set each block's `state: todo` in the Tasks comment (github) or the spec
   file (local). Do **not** create issues. End `DONE`.

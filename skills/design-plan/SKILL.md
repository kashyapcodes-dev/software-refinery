---
name: design-plan
description: sr-architect skill. From an approved spec, writes a design and a commit-sized task file (YAML, same shape as m0-tasks.yaml), blocks for approval (Gate 2), then builds the Kanban graph.
version: 0.2.0
metadata:
  hermes:
    tags: [sdlc, architecture, planning, kanban]
---

# Design and plan

1. Read the spec and the repo's CLAUDE.md/ADRs. If the spec isn't approved, block and stop.
2. Is this a re-run? `APPROVED` → go to step 5. `CHANGES:` → revise, then go to step 4.
3. **Design:** if the repo records decisions as ADRs, any new decision becomes an ADR
   *task* in the plan, not a file you write now. Otherwise write `.refinery/design.md` from
   `templates/design.md` (in this skill's folder). Use the most boring stack that fits.
4. **Task file** `.refinery/<milestone>-tasks.yaml`, in the same shape as the example in
   `templates/tasks.example.yaml` (in this skill's folder) (project, repo, spec, milestone, status, read_first,
   rules, tasks[id, title, commit, depends_on, covers, do, done_when], qa, close). Rules:
   - **One task = one squash commit** on main, with a conventional commit message that
     follows the repo's convention.
   - Each task is independently reviewable, and `main` stays green after it lands.
   - Each task names the AC ids it covers and runnable `done_when` commands.
   - Make the dependencies real (needs X's files or tools), not "do in order". Maximize
     what can run in parallel.
   - Every AC in the spec is covered by at least one task. List any it can't cover.
   Comment a summary (task count, critical path, first parallel wave), then
   `kanban_block` "Awaiting Human: approve plan (.refinery/<milestone>-tasks.yaml)". Stop.
5. After APPROVED: set `status: approved` in the file, then build the graph exactly as the
   `refinery` skill's "Load a task file" step 3 describes (you can call `kanban_create`).
   Write the id map, comment it, and `kanban_complete`.

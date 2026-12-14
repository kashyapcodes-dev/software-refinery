---
name: qa-verify
description: sr-qa skill. Verifies main against every acceptance criterion in the spec with recorded evidence, including the spec's demo end state from a fresh clone; failures become bug tasks plus a retest task.
version: 0.2.0
metadata:
  hermes:
    tags: [sdlc, qa, testing]
---

# QA verify

1. Fresh clone of the local repo: `git clone REPO "$(mktemp -d)/qa"` (main at its current sha).
   Follow the README or CLAUDE.md commands exactly as written. Docs that don't work are a bug.
2. For **each** AC id in the task's `verify` list (or every AC in the spec), run the check
   that proves it and record the command plus the key output. Add one nasty case per
   behaviour AC. Things that can't be checked locally (like CI running on GitHub) are
   marked "not verifiable until pushed". That is not a pass.
3. Run the spec's **Demo end state** as written.
4. Write `.refinery/<milestone>-qa.md` (uncommitted), with a table of
   `AC · ✅/❌/⏸ · evidence`, other issues, and the sha you tested.
5. **All ✅ (⏸ allowed only for not-verifiable-locally)** → `kanban_complete` "QA pass @ <sha>".
6. **Any ❌** → for each one, `kanban_create` "Bug: <short>" (sr-coder, `implement-task`, same
   tenant and workspace) with the repro, expected vs actual, and the AC id. Then create
   "QA retest: <milestone>" (sr-qa, `qa-verify`) with the bugs as parents, and comment its
   id on the Close task. Then `kanban_complete` "QA fail: N bugs → retest <id>".
7. If the same AC fails a 3rd time, `kanban_block` "Awaiting Human: <AC> keeps failing".

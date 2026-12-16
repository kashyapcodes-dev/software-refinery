---
name: qa-verify
description: sr-qa skill. Verifies main against every acceptance criterion in the spec with recorded evidence, including the spec's demo end state from a fresh clone; failures become bug tasks plus a retest task.
version: 0.3.0
metadata:
  hermes:
    tags: [sdlc, qa, testing]
---

# QA verify

Write only in this spec's `.refinery/<key>/` folder and the throwaway clone; a tracked file change
needs a worktree (see `tracker`). Never edit the main checkout.

1. Fresh clone of the local repo: `git clone REPO "$(mktemp -d)/qa"` (main at its current sha).
   Follow the README or CLAUDE.md commands exactly as written. Docs that don't work are a bug.
2. For **each** AC id in the spec, run the check
   that proves it and record the command plus the key output. Add one nasty case per
   behaviour AC. Things that can't be checked locally (like CI running on GitHub) are
   marked "not verifiable until pushed". That is not a pass.
3. Run the spec's **Demo end state** as written.
4. Write `.refinery/<key>/qa.md` (uncommitted), with a table of
   `AC · ✅/❌/⏸ · evidence`, other issues, and the sha you tested.
5. **All ✅** (⏸ allowed only for not-verifiable-locally) → note "QA pass @ <sha>", end `DONE`.
6. **Any ❌** → for each, add a bug task (`B<n>` block in the Tasks comment, see `tracker`; no new issue) with the repro, expected vs
   actual, and the AC id. Note "QA fail: N bugs", end `DONE`. The foreman reruns QA after them.
7. If the same AC fails a 3rd time, block "Awaiting Human: <AC> keeps failing".

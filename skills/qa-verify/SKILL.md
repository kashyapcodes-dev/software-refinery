---
name: qa-verify
description: sr-qa skill. Once the milestone review passes, verifies the milestone branch against every acceptance criterion in the spec with recorded evidence, including the spec's end-to-end verification from a fresh clone; failures become bug tasks plus a retest task.
version: 0.4.3
metadata:
  hermes:
    tags: [sdlc, qa, testing]
---

# QA verify

Write only in this spec's `.refinery/<key>/` folder and the throwaway clone; a tracked file change
needs a worktree (see `tracker`). Never edit the main checkout.

No `sr/<key>` → the milestone
began on main: block "Awaiting Human: <key> began on main; finish it the old way".

Else start only when `.refinery/<key>/review.md` says `pass` and its `reviewed:` sha equals
`git -C <REPO> rev-parse sr/<key>`; else block "review not current".

1. Fresh clone of the milestone branch: `git clone -b sr/<key> REPO "$(mktemp -d)/qa"`.
   Follow the README or CLAUDE.md commands as written (test output per `tracker`'s test-output rule). Docs that don't work are a bug.
2. For **each** AC id in the spec, get evidence by running the real product from that clone,
   the way its user would (for example CLI, browser, disposable database); where the product is
   instructions or documents, reading what ships counts. Record the command or action plus the
   key output. A passing test or check run alone is not evidence: it counts only where the AC is
   about that run itself. Add one nasty case per behaviour AC. An AC that can't be checked
   locally (like CI running on GitHub) is marked "not verifiable locally" with the reason. That
   is not a pass.
   Never deploy, and never touch production systems, services or data. An AC that needs
   production is "not verifiable locally".
3. Run the spec's **End-to-end verification** as written.
4. Write `.refinery/<key>/qa.md` (uncommitted), with a table of
   `AC · ✅/❌/⏸ · evidence`, other issues, and the sha you tested.
5. **No ❌** (⏸ only for "not verifiable locally") → note "QA pass @ <sha>" that lists the ⏸ AC ids,
   end `DONE`.
6. **Any ❌** → for each, add a bug task (`B<n>` block in the Tasks comment, see `tracker`; no new issue) with the repro, expected vs
   actual, and the AC id. Note "QA fail: N bugs", end `DONE`. Each fix is merged into `sr/<key>` and re-reviewed before the retest.
7. If the same AC fails a 3rd time, block "Awaiting Human: <AC> keeps failing".

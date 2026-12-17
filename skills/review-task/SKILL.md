---
name: review-task
description: sr-reviewer skill. Once every task of a milestone is merged, reviews the whole milestone branch cold against the spec, tests, security, scope and clarity; blocker and major findings become bug tasks, minor ones are recorded. Re-reviews cover only new changes. Never merges.
version: 0.5.3
metadata:
  hermes:
    tags: [sdlc, code-review, git, trunk-based]
---

# Milestone review

One review per milestone, only when every task and bug task is `done` (else block). You review
and never merge.

First, `git -C <REPO> rev-parse --verify -q sr/<key>`. No `sr/<key>` → the milestone began on
main: block "Awaiting Human: <key> began on main; finish it the old way".

Then run in the milestone worktree:
`python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree create <key>` (`sr worktree create`; see
`tracker`) checks out `sr/<key>`. Verdict and diff files go in `REPO/.refinery/<key>/`. State read-only git as
`git -C <path> ...`, one command per call.

1. Read the whole spec, the repo's CLAUDE.md, every task block and note
   (`python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task show <id>`; `tracker: local`: the spec
   file) and `.refinery/<key>/review.md` if present. Judge the diff, not the coders' reasoning.
2. **What to read.** No `review.md`: `git -C <REPO> diff main...sr/<key>`. Re-review (`review.md`
   has `reviewed: <sha>`): only the changes since,
   `git -C <REPO> log --first-parent --remerge-diff -p <reviewed>..sr/<key>` (a merge from main
   shows just its conflict resolutions), and check that earlier findings are fixed. Either way run
   every check yourself in the milestone worktree: each `.sr-checks` line and each task's
   `done_when` (output per `tracker`'s test-output rule). A red check is a blocker. Afterwards leave the milestone worktree clean
   (`git -C <path> status --porcelain` empty; move stray files to `.refinery/<key>/`), else
   `sr land` refuses bug-task merges.
3. **Check, in this order:**
   1. Correctness: does each AC of the spec actually hold? Judge it from the code, tests and
      checks, and leave live testing of the product to QA. Trace one edge case per AC.
   2. Tests: do they check behaviour, would they fail if the code were wrong, and are they
      named with AC ids?
   3. Repo rules: CLAUDE.md non-negotiables, TypeScript strictness, no stray .js, the
      dependency direction, no secrets.
   4. Scope: nothing outside the spec, and no unrelated reformatting.
   5. Clarity: names, dead code, comments that lie, config that the docs don't support.
   6. Design (advisory). Read `~/.software-refinery/context/design-principles.md`. In the milestone
      worktree, with `S=~/.software-refinery/scorers/refinery-verifier/refinery_verify.py`:
      - `python3 $S --scorer design-review rubric`; grade the diff; write the verdict JSON to a file in `.refinery/<key>/`.
      - the diff from step 2 to a file there too, then `python3 $S --scorer design-review score
        --verdict <file> --diff-file <diff> --dataset refinery-design-cases --task-id <key>
        --harness <claude-code|hermes> --verifier-model <your model>`.
      - If a check script wrote a results file, add `--results <file>` to both `rubric` and `score`.
      - `score` prints result JSON: `verdict` and `failed` (each failed check with evidence,
        script-decided ones included). Exit 1 with that JSON is a design FAIL, expected. No JSON
        (traceback or `error:`) = not scored: note the error; it doesn't block.
      - List **every** entry of `failed` in the findings note as `minor` at most (outside the
        ten-finding cap). The design grade and score never create a bug task. A defect you
        find under 3.1-3.5 keeps its severity even if a design check also flags it.
4. **Findings:** `S<n> · blocker|major|minor · file:line · issue · why`. Ten at most. Point a
   direction; don't rewrite. A covered AC that fails in any case you checked is at least major,
   however small its impact.
5. **Bugs.** Each blocker or major finding becomes a `B<n>` task (block format and hand-edit
   rule in `tracker`: title, `commit:` message, `depends_on:`, `covers:` at least one AC id, `do:` with
   the finding, `done_when:`, `state: todo`; `sr land` refuses without `commit:` and `covers:`). It is
   built and merged into `sr/<key>` like any task. Minor findings do not block: record them only.
   A finding still open after 3 rounds → block "Awaiting Human: review loop stuck on <issue>".
6. **Record** in `.refinery/<key>/review.md`: verdict (`pass`, or `changes` with the bug ids),
   the findings (keep earlier minors), and `reviewed: <sha>`, the output of
   `git -C <REPO> rev-parse sr/<key>`. Note the same on the last task:
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task note <id> sr-reviewer "<note>"`
   (`tracker: local`: a line under `## Log`). End `DONE` if it passes, `CHANGES` if you added
   bug tasks.

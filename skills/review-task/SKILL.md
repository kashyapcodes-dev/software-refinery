---
name: review-task
description: sr-reviewer skill. Reviews a task branch cold against its ACs, tests, security, scope and clarity; on approval rebases, re-runs all checks and lands it on main as one squash commit with the task's commit message (no push); otherwise requests changes with file:line findings.
version: 0.4.0
metadata:
  hermes:
    tags: [sdlc, code-review, git, trunk-based]
---

# Code review and landing

Review in the coder's worktree (if gone, `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree create <id>`
reattaches the branch; see `tracker`). Verdict and diff files go in `REPO/.refinery/<key>/`. In the
main checkout, only land. State read-only git as `git -C <path> ...`, one command per call.

1. `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task show <id>` (`tracker: local`: the spec file). Read the
   block (covers, do, done_when, commit), the repo's CLAUDE.md, and the coder's
   last note (branch, worktree, sha). Judge the diff, not their reasoning.
2. `git -C <REPO> diff main...<branch>`. Run the checks yourself:
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> check <id>` (maximum tool timeout; `tracker: local`: run
   every `done_when` command and every check on main in the coder's worktree). A red check means
   changes requested.
3. **Check, in this order:**
   1. Correctness: does each covered AC actually hold? Try one edge case per AC.
   2. Tests: do they check behaviour, would they fail if the code were wrong, and are they
      named with AC ids?
   3. Repo rules: CLAUDE.md non-negotiables, TypeScript strictness, no stray .js, the
      dependency direction, no secrets.
   4. Scope: no work belonging to other tasks, and no unrelated reformatting.
   5. Clarity: names, dead code, comments that lie, config that the docs don't support.
   6. Design (advisory). Read `~/.software-refinery/context/design-principles.md`. In the coder's
      worktree, with `S=~/.software-refinery/scorers/refinery-verifier/refinery_verify.py`:
      - `python3 $S --scorer design-review rubric`; grade the diff; write the verdict JSON to a file in `.refinery/<key>/`.
      - `git -C <worktree> diff main...<branch>` to a file there too, then `python3 $S --scorer design-review score
        --verdict <file> --diff-file <diff> --dataset refinery-design-cases --task-id <id>
        --harness <claude-code|hermes> --verifier-model <your model>`.
      - If a check script wrote a results file, add `--results <file>` to both `rubric` and `score`.
      - `score` prints result JSON: `verdict` and `failed` (each failed check with evidence,
        script-decided ones included). Exit 1 with that JSON is a design FAIL, expected. No JSON
        (traceback or `error:`) = not scored: note the error; it doesn't block landing.
      - List **every** entry of `failed` in the findings note as `minor` at most (outside the
        ten-finding cap). The design grade and score never cause changes requested. A defect you
        find under 3.1-3.5 keeps its severity even if a design check also flags it.
4. **Findings** go in a note as `S<n> · blocker|major|minor · file:line · issue · why`.
   Ten at most. Point a direction; don't rewrite.
5. **Decision.** A covered AC that fails in any case you tried is at least major, however
   small its impact. Any blocker or major → request changes. Otherwise **land it**:
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> land <id>` (maximum tool timeout). One command locks,
   squashes onto main with the task's commit message, `Task:` and `Covers:` lines, checks that
   commit, fast-forwards main, removes the worktree and branch, sets `done` and notes the sha.
   It never pushes. On refusal:
   - Conflict or red check → request changes ("rebase on main" for a conflict); main is unchanged.
   - Main checkout dirty (Human's; don't touch) → block "Awaiting Human: main checkout is dirty".
   - "landed <sha>, ... not done", main moved, another landing, or killed by timeout → rerun it.
   - Worktree detached → run the `checkout -f` it prints, then rerun.

   `tracker: local` only, by hand: take the lock `mkdir REPO/.refinery/sr-land.lock` (exists →
   wait 60 s and retry, up to 30 min, then block; `rmdir` it on success **or** failure). Dirty main
   checkout → block as above. Then, one command per call:
   ```
   git -C <worktree> rebase main               # conflict → request changes "rebase on main"
   <re-run all checks on the rebased branch>   # red → request changes
   git -C <REPO> checkout main
   git -C <REPO> merge --squash <branch>
   git -C <REPO> commit -m "<task commit message>" -m "Task: <task id>" -m "Covers: <AC ids>"
   ```
   Run the full checks on main. Red → `git -C <REPO> revert --no-edit HEAD`, note why, request
   changes. **Never push.** Green → `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree remove <id>`
   (`sr worktree remove`). If it refuses, keep both and put its reason in the note.
6. Put minor findings as follow-ups in a note:
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task note <id> sr-reviewer "<note>"`. Landed: end `DONE`
   (`tracker: local`: also note "landed <short sha> on main" and set `state: done`).
   Requesting changes: `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task state <id> changes`, end `CHANGES`.

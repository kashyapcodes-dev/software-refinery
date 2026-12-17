---
name: implement-task
description: sr-coder skill. Implements one commit-sized task test-first on a short-lived branch in its own worktree, runs the task's done-when checks and, when green, merges it into the milestone branch. Handles bug tasks. Never touches main; publishes only through sr land.
version: 0.6.0
metadata:
  hermes:
    tags: [sdlc, tdd, git, trunk-based]
---

# Implement task

1. Read the task block, the repo's CLAUDE.md, the spec sections the task `covers`, and its
   notes:
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task show <id>`, then `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task state <id> doing`
   (`tracker: local`: read and edit `.refinery/<key>/spec.md`). State read-only git as
   `git -C <path> ...`, one command per call.
2. **Worktree (idempotent).** `<id>` is the spec-qualified task id (`<key>-T<n>`):
   ```
   python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree create <id>   # sr worktree create: prints the path; see `tracker`
   ```
   Then `cd <printed path>` and confirm with `git -C <printed path> rev-parse --show-toplevel`.
   Edit and commit only there; notes and scratch files go in `REPO/.refinery/<key>/`. If it exits
   non-zero, block with its reason; do not delete or force anything. Re-check `pwd` after any `cd`
   failure. Install dependencies in the worktree (`pnpm install` or the repo's equivalent).
3. **Test first.** Write the failing test for each AC the task covers (named with the AC id
   when the spec has ids). Run it and confirm it fails for the right reason. Then write the
   smallest change that passes. Run tests per `tracker`'s test-output rule. Config-only tasks still need a check that proves the config works.
4. **Current docs, not memory,** for any tool or library config. Note the versions you used.
5. **Before merging:** commit, then `git -C <worktree> rebase sr/<key>`, the milestone branch
   (`rebase main` only if there is no `sr/<key>`: a milestone begun on main). A conflict in a
   lockfile means taking that branch's version and re-running install. Then
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> check <id>` (maximum tool timeout): it runs `done_when`
   and `.sr-checks`, and all must PASS. No `.sr-checks` and the task doesn't add it → block.
   `tracker: local`: run every `done_when` command **and** every check that already exists on
   that branch (lint, typecheck, test, check:repo, build, e2e, whichever exist) by hand.
6. **Scope.** Anything outside the task goes in a note ("follow-up: …"), not in the diff.
   Don't do the work of a later task, even when it's easy.
7. **Note.** Before merging, note the branch, head sha, a 3-line summary, the tail of each
   check's output, and devlog notes:
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task note <id> sr-coder "<note>"`.
8. **Merge.** All PASS → merge it yourself. No review per task: one reviewer reads the whole
   milestone after every task is merged.
   No `sr/<key>` → never `land`: the milestone began on main and finishes the old way, so this
   would put unreviewed work there. Keep the branch, note it, set `blocked` and end
   `BLOCKED: Awaiting Human: <key> began on main; finish <id> the old way`.
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> land <id>` (maximum tool timeout). One command locks,
   squashes onto `sr/<key>` with the task's commit message, `Task:` and `Covers:` lines, checks
   that commit, advances the branch, removes the worktree and branch, sets `done` and notes the
   sha. It then publishes `sr/<key>` and opens its draft PR if one is due; `not published: <reason>`
   does not undo the landing: note the reason. Then end `DONE`. On refusal:
   - Conflict or red check → rebase, fix, re-check, rerun. The milestone branch is unchanged,
     your branch and worktree stay.
   - A checkout that must be clean is dirty (Human's; don't touch) → block "Awaiting Human:
     <its reason>".
   - "landed <sha>, ... not done", the branch moved, another landing, or killed by timeout → rerun it.
   - Worktree detached → run the `checkout -f` it prints, then rerun.

   `tracker: local` only, by hand: take the lock `mkdir REPO/.refinery/sr-land.lock` (exists →
   wait 60 s and retry, up to 30 min, then block; `rmdir` it on success **or** failure).
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree create <key>` prints the milestone worktree (`sr/<key>`); dirty → block as
   above. After step 5 on the latest `sr/<key>`, one command per call:
   ```
   git -C <milestone worktree> merge --squash sr/<id>
   ```
   Run the full checks there, before committing. Red →
   `git -C <milestone worktree> restore --source=HEAD --staged --worktree :/`, fix on your branch
   and repeat. Green →
   `git -C <milestone worktree> commit -m "<task commit message>" -m "Task: <task id>" -m "Covers: <AC ids>"`,
   then `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree remove <id>`
   (`sr worktree remove`; if it refuses, keep both and note its reason), note
   "merged <short sha>" and set `state: done`.
9. **Bug tasks** (from review or QA) work the same way, starting with a failing test that
   reproduces the bug.
10. Never `git push`, and never commit on or merge into main: publishing is `sr land`'s job (`tracker`,
    "Publishing").

## Guardrails (learned from traces)
- **Paths.** Run from the repo/worktree root. Packages live at `apps/<x>` and `packages/<x>` only;
  never create `apps/*/apps`, `apps/*/packages` or other nested copies. Before every commit run
  `git diff --cached --name-only | grep -E '(^|/)apps/[^/]+/(apps|packages)/'`; any hit is a bug.
- **No deleting.** `rm -rf`, `git reset --hard`, `git clean -f`, `find -delete`, `git branch -D`,
  and `execute_code` are blocked in unattended mode and retrying or rewording them fails. Undo
  with `git restore <file>` / `git stash`, or just overwrite the file. If you cannot proceed
  without a destructive step, block with the exact command you need.
- **Edits.** `read_file` the whole file before `patch`/`write_file`. If a `patch` fails, re-read
  the file and rebuild `old_string` from it; never resend the same patch.
- **No repeats.** Do not run the same command twice without a change in between. After 2 identical
  failures, block with the error. Do not re-run typecheck/build/lint more than 3 times total.
- **Budget.** About 60 tool calls per task. At ~50, stop, note the state, and block
  "needs split" if unfinished.
- **No phantom tools.** There is no `refinery` CLI or MCP server; do not search for one.

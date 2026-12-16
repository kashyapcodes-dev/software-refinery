---
name: implement-task
description: sr-coder skill. Implements one commit-sized task test-first on a short-lived branch from main in its own worktree, runs the task's done-when checks, and requests review from sr-reviewer. Handles review rounds and bug tasks. Never lands or pushes.
version: 0.4.0
metadata:
  hermes:
    tags: [sdlc, tdd, git, trunk-based]
---

# Implement task

1. Read the task block, the repo's CLAUDE.md, the spec sections the task `covers`, and any
   review notes on this task:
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
   smallest change that passes. Config-only tasks still need a check that proves the config works.
4. **Current docs, not memory,** for any tool or library config. Note the versions you used.
5. **Before review:** commit, then `git -C <worktree> rebase main`. A conflict in a
   lockfile means taking main's version and re-running install. Then
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> check <id>` (maximum tool timeout): it runs `done_when`
   and `.sr-checks`, and all must PASS. No `.sr-checks` and the task doesn't add it → block.
   `tracker: local`: run every `done_when` command **and** every check that already exists on
   main (lint, typecheck, test, check:repo, build, e2e, whichever exist) by hand.
6. **Scope.** Anything outside the task goes in a note ("follow-up: …"), not in the diff.
   Don't do the work of a later task, even when it's easy.
7. **Request review.** Note the branch, worktree, head sha, a 3-line summary, the tail of each
   check's output, and devlog notes:
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task note <id> sr-coder "<note>"`, then
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> task state <id> review`. End `REVIEW`.
8. **Changes requested.** Fix them on the same branch, note "S<n> fixed in <sha>" per item,
   rebase, re-run the checks, and request review again. After 3 rounds, block
   "Awaiting Human: review loop stuck on <issue>".
9. **Bug tasks** from QA work the same way, starting with a failing test that reproduces the bug.
10. Never merge, push, or commit on main.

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

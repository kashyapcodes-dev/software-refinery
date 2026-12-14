---
name: implement-task
description: sr-coder skill. Implements one commit-sized task test-first on a short-lived branch from main in its own worktree, runs the task's done-when checks, and requests review from sr-reviewer. Handles review rounds and bug tasks. Never lands or pushes.
version: 0.2.0
metadata:
  hermes:
    tags: [sdlc, tdd, git, trunk-based]
---

# Implement task

1. Read the task body, the repo's CLAUDE.md, the spec sections the task `covers`, and any
   review comments on this task.
2. **Worktree (idempotent).** The Kanban "Workspace: scratch" dir is NOT a git repo and may be
   deleted mid-run; never work there. Work in `<REPO>-wt/<task-id>`:
   ```
   W=<REPO>-wt/<task-id>; B=sr/<task-id>-<short>
   [ -d "$W/.git" ] || [ -f "$W/.git" ] || { git -C REPO worktree prune
     git -C REPO worktree add "$W" "$B" 2>/dev/null || git -C REPO worktree add "$W" -b "$B" main; }
   cd "$W" && pwd && git rev-parse --show-toplevel
   ```
   If the branch exists and is checked out in REPO itself, stop and `kanban_block` ("branch
   checked out in main repo"); do not delete or force anything. Re-check `pwd` after any `cd`
   failure. Install dependencies in the worktree (`pnpm install` or the repo's equivalent).
3. **Test first.** Write the failing test for each AC the task covers (named with the AC id
   when the spec has ids). Run it and confirm it fails for the right reason. Then write the
   smallest change that passes. Config-only tasks still need a check that proves the config works.
4. **Current docs, not memory,** for any tool or library config. Note the versions you used.
5. **Before review:** rebase on the latest main (`git rebase main`). A conflict in a
   lockfile means taking main's version and re-running install. Then run every `done_when`
   command **and** every check that already exists on main (lint, typecheck, test,
   check:repo, build, e2e, whichever exist). All of them must be green.
6. **Scope.** Anything outside the task goes in a comment ("follow-up: …"), not in the diff.
   Don't do the work of a later task, even when it's easy.
7. **Request review.** `kanban_comment` with the branch, worktree, head sha, a 3-line summary,
   the tail of each check's output, and devlog notes. Then call `kanban_request_review`
   (reviewer `sr-reviewer` if the tool takes one).
8. **Changes requested.** Fix them on the same branch, reply "S<n> fixed in <sha>" per item,
   rebase, re-run the checks, and request review again. After 3 rounds,
   `kanban_block` "Awaiting Human: review loop stuck on <issue>".
9. **Bug tasks** from QA work the same way, starting with a failing test that reproduces the bug.
10. Never merge, push, or commit on main.

## Guardrails (learned from traces)
- **Paths.** Run from the repo/worktree root. Packages live at `apps/<x>` and `packages/<x>` only;
  never create `apps/*/apps`, `apps/*/packages` or other nested copies. Before every commit run
  `git diff --cached --name-only | grep -E '(^|/)apps/[^/]+/(apps|packages)/'`; any hit is a bug.
- **No deleting.** `rm -rf`, `git reset --hard`, `git clean -f`, `find -delete`, `git branch -D`,
  and `execute_code` are blocked in unattended mode and retrying or rewording them fails. Undo
  with `git restore <file>` / `git stash`, or just overwrite the file. If you cannot proceed
  without a destructive step, `kanban_block` with the exact command you need.
- **Edits.** `read_file` the whole file before `patch`/`write_file`. If a `patch` fails, re-read
  the file and rebuild `old_string` from it; never resend the same patch.
- **No repeats.** Do not run the same command twice without a change in between. After 2 identical
  failures, `kanban_block` with the error. Do not re-run typecheck/build/lint more than 3 times total.
- **Budget.** About 60 tool calls per task. At ~50, stop, comment the state, and `kanban_block`
  "needs split" if unfinished.
- **No phantom tools.** There is no `refinery` CLI or MCP server; do not search for one.

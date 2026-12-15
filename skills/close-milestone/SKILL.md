---
name: close-milestone
description: sr-release skill. Closes a milestone after QA passes - writes the devlog from task notes (mistakes included), updates the spec status, blocks for Human's approval (Gate 3), then lands the close commit on main and tags locally. Never pushes or deploys.
version: 0.2.0
metadata:
  hermes:
    tags: [sdlc, release, devlog, trunk-based]
---

# Close the milestone

1. Read the latest QA file. It must be a pass at main's current sha (a newer main needs a
   retest). If it isn't, block "QA not current" and stop.
2. Is this a re-run? `APPROVED` → go to step 5. `CHANGES:` → apply on the branch, go to step 4.
3. Branch `sr/close-<milestone>` from main. Then:
   - **Devlog.** If the repo has `docs/devlog/`, write the next numbered entry from its
     template, built from every task's devlog notes: prompts, decisions, and **what agents
     got wrong and how it was caught** (keep it all; mistakes are content). Cover the spec's
     "Devlog prompt".
   - **Spec.** Set Status to Done and list any spec corrections made along the way.
   - Add a CHANGELOG entry if the repo keeps one. Write release notes to
     `.refinery/<milestone>-release.md` (uncommitted): what landed (commit list), ACs, and
     what wasn't verifiable locally.
   - Run all checks.
4. Note a summary, then block "Awaiting Human: approve closing <milestone> (branch
   sr/close-<milestone>)". Stop.
5. After APPROVED: rebase, squash-merge to main with `docs(<milestone>): close <milestone>`,
   run the checks on main, `git tag -a <milestone> -m "<milestone> complete"`. **No push.**
   Github tracker: close every issue the milestone covers, spec issue and any `sr:task` /
   `sr:bug` issue still open, with `gh issue close <n> --comment "Closed in <milestone>
   (<main sha>); tagged locally, push pending Human."`. Verify each with
   `gh issue view <n> --json state`; list any that failed to close. This is the one
   remote write release does besides comments. End `DONE` with the exact commands Human runs to publish:
   `git push origin main && git push origin <milestone>`.

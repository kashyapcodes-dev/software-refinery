---
name: close-milestone
description: Use when QA passed. Closes a milestone via PR, Gate 3, tag.
version: 0.3.1
metadata:
  hermes:
    tags: [sdlc, release, devlog, trunk-based]
---

# Close the milestone

Build the close branch in a worktree; the main checkout only fast-forwards (except the squash
recovery in step 5). QA and release files live in the spec's `.refinery/<key>/`.

1. Read the latest QA file (`.refinery/<key>/qa.md`). It must be a pass at main's current sha (a newer main needs a
   retest). If it isn't, block "QA not current" and stop.
2. Is this a re-run? `APPROVED` → go to step 5. `CHANGES:` → apply on the branch, go to step 4.
3. `cd REPO && python3 ~/.software-refinery/scripts/sr worktree create close-<milestone>` (`sr worktree`,
   branch `sr/close-<milestone>` from main; milestone name starts with the spec key). In that worktree:
   - **Devlog.** If the repo has `docs/devlog/`, write the next numbered entry from its
     template, built from every task's devlog notes: prompts, decisions, and **what agents
     got wrong and how it was caught** (keep it all; mistakes are content). Cover the spec's
     "Devlog prompt".
   - **Spec.** Set Status to Done and list any spec corrections made along the way.
   - Add a CHANGELOG entry if the repo keeps one. Write release notes to
     REPO's `.refinery/<key>/release.md` (uncommitted): what landed (commit list), ACs, and
     what wasn't verifiable locally.
   - Run all checks.
4. **Open the PR.** Branch `sr/close-<milestone>` must contain every task commit on local main plus the
   close commit. `git push -u origin sr/close-<milestone>` (the only branch release pushes), then
   `gh pr create --base main --head sr/close-<milestone> --title "docs(<milestone>): close <milestone>"` with
   release notes as body. Never push to `main`. Note a summary and the PR URL, then block
   "Awaiting Human: approve closing <milestone> (PR <url>)". Stop.
5. After APPROVED, pick a merge method the repo allows: `gh api repos/{owner}/{repo} --jq
   '[.allow_merge_commit,.allow_rebase_merge,.allow_squash_merge]'`; `gh pr merge <pr>` with the first
   allowed of `--merge`, `--rebase` (both keep task commits), `--squash`. `git fetch origin && git checkout main && git merge --ff-only origin/main`; run the checks on
   main. Tag the merged `origin/main` `git tag -a <milestone> -m "<milestone> complete"` and `git push origin <milestone>`.
   If the PR was rebase- or squash-merged, local main diverges from origin/main with identical
   content: confirm `git diff main origin/main` is empty, tag a backup, then `git reset --mixed origin/main`
   (keeps uncommitted edits in the checkout) instead of `--ff-only`. Tag `origin/main`, not stale local main.
   Stacked PRs must be merged bottom-up (retarget each next PR to main first); merging top-down folds the
   upper PRs into the lower branches.
   Done only when `git rev-parse main origin/main` match and the PR state is MERGED; else block with the
   cause. Github tracker: close the spec issue with `gh issue close <n> --comment "Closed in <milestone>
   (<main sha>), merged via PR #<pr>."`, verify with `gh issue view <n> --json state`. Then
   `cd REPO && python3 ~/.software-refinery/scripts/sr worktree remove close-<milestone>`; if it refuses, report why. Remote writes release
   may do: its release branch, the PR and its merge, the tag, spec-issue comments/close. End `DONE`.

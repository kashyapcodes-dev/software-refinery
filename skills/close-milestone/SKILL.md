---
name: close-milestone
description: Use when QA passed. Closes a milestone via PR, Gate 3, tag.
version: 0.4.0
metadata:
  hermes:
    tags: [sdlc, release, devlog, trunk-based]
---

# Close the milestone

Build the close branch in a worktree; the main checkout only fast-forwards (except the recovery in
step 5). QA and release files live in the spec's `.refinery/<key>/`. No `sr/<key>` → the milestone
began on main: block "Awaiting Human: <key> began on main; finish it the old way".

A rerun whose close PR is MERGED (`gh pr view sr/close-<milestone> --json state`) skips the sync and
steps 1-4: go to step 5 and do only what follows the merge.

## Sync with main
The branch going to Gate 3 must include the current `main`, with checks, review and QA passed on
that result. Run `git -C <REPO> fetch origin`, then
`git -C <REPO> merge-base --is-ancestor main sr/<key>` (and the same for `origin/main`). Both exit 0
→ nothing to do. Otherwise:
1. `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree create <key>` (`sr worktree create`)
   prints the milestone worktree. There, `git -C <path> merge --no-ff main` (then `origin/main` if it
   is still missing). Resolve any conflict and commit the merge.
2. Run all checks there: every `.sr-checks` line and each task's `done_when`. Red → add a `B<n>`
   task (see `tracker`).
3. Note "synced main into sr/<key> @ <sha>; conflicts: <files or none>" and end `DONE`. The foreman
   has `sr-reviewer` re-review (conflict fixes show in the merge's remerge diff), `sr-qa` rerun QA,
   then dispatches you again.

## Steps
1. Sync with main (above). Then read the latest QA file (`.refinery/<key>/qa.md`). It must be a pass
   at `sr/<key>`'s current sha (anything newer needs a retest). If it isn't, block "QA not current" and stop.
2. Is a PR already open? `git fetch origin`. Human's word counts only if it is newer than the last "Awaiting Human" note
   and the PR head is current: `git -C <REPO> merge-base --is-ancestor sr/<key> origin/sr/close-<milestone>`
   and `git -C <REPO> merge-base --is-ancestor main origin/sr/close-<milestone>` both exit 0.
   Current and `APPROVED` → step 5. Current and `CHANGES:` → devlog, spec status, CHANGELOG and release
   notes are edited on the close branch, go to step 4. Any code or behaviour change is never on the close
   branch: make it a `B<n>` task merged into `sr/<key>` (see `tracker`), note it and end `DONE`; review, QA
   and release run again. No PR, or a stale head (approval void) → step 3, then step 4 blocks again.
3. `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree create close-<milestone> sr/<key>`
   (branch `sr/close-<milestone>` from `sr/<key>`; milestone name starts with the spec key). If the
   branch already existed (a sync since the PR), `git -C <path> merge sr/<key>` there. In that worktree:
   - **Devlog.** If the repo has `docs/devlog/`, write the next numbered entry (or update this milestone's) from its
     template, built from every task's devlog notes: prompts, decisions, and **what agents
     got wrong and how it was caught** (keep it all; mistakes are content). Cover the spec's
     "Devlog prompt".
   - **Spec.** Set Status to Done and list any spec corrections made along the way.
   - Add a CHANGELOG entry if the repo keeps one. Write release notes to
     REPO's `.refinery/<key>/release.md` (uncommitted): what landed (commit list), ACs, and
     what wasn't verifiable locally.
   - Run all checks.
4. **Open the PR.** Branch `sr/close-<milestone>` must contain `sr/<key>` and `main` plus the
   close commit (a PR already open: just push). `git push -u origin sr/close-<milestone>` (the only branch release pushes), then
   `gh pr create --base main --head sr/close-<milestone> --title "docs(<milestone>): close <milestone>"` with
   release notes as body. Never push to `main`. Note a summary and the PR URL, then block
   "Awaiting Human: approve closing <milestone> (PR <url>)". Stop.
5. After APPROVED, sync with main again; if it moved, the approval is void: sync and end
   `DONE` (step 2 sees the stale head on the next run). Else pick a merge method the repo allows: `gh api repos/{owner}/{repo} --jq
   '[.allow_merge_commit,.allow_rebase_merge,.allow_squash_merge]'`; `gh pr merge <pr>` with the first
   allowed of `--merge`, `--rebase` (both keep task commits), `--squash`; with a sync merge on the branch
   (`git -C <REPO> log --merges --oneline origin/main..sr/close-<milestone>` prints any) never `--rebase`. `git fetch origin && git checkout main && git merge --ff-only origin/main`; run the checks on
   main. Tag the merged `origin/main` `git tag -a <milestone> -m "<milestone> complete"` and `git push origin <milestone>`.
   If `--ff-only` refuses (local main had commits of its own and the PR was rebase- or squash-merged):
   confirm `git diff main origin/main` is empty, tag a backup, then `git reset --mixed origin/main`
   (keeps uncommitted edits in the checkout) instead of `--ff-only`. Tag `origin/main`, not stale local main.
   Stacked PRs must be merged bottom-up (retarget each next PR to main first); merging top-down folds the
   upper PRs into the lower branches.
   Done only when `git rev-parse main origin/main` match and the PR state is MERGED; else block with the
   cause. Github tracker: close the spec issue with `gh issue close <n> --comment "Closed in <milestone>
   (<main sha>), merged via PR #<pr>."`, verify with `gh issue view <n> --json state`. Then
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree remove close-<milestone>`, then the same
   for `<key>`; if it refuses, report why. Remote writes release
   may do: its release branch, the PR and its merge, the tag, spec-issue comments/close. End `DONE`.
   Never add tasks under a closed <key> (they would target `main` unreviewed): later bugs get a new spec.

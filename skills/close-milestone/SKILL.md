---
name: close-milestone
description: Use when QA passed. Closes a milestone via PR, Gate 3 (when required), tag.
version: 0.8.0
metadata:
  hermes:
    tags: [sdlc, release, devlog, trunk-based]
---

# Close the milestone

Build the close branch in a worktree; the main checkout only fast-forwards (except the recovery in
step 5). QA and release files live in the spec's `.refinery/<key>/`. No `sr/<key>` → the milestone
began on main: block "Awaiting Human: <key> began on main; finish it the old way". Experiment PRs are exempt: do only that section.
Wherever this skill runs checks by hand, report them per `tracker`'s test-output rule.

Every branch push here is `sr push` (`sr -C <dir> push <src> [<branch>]`, full path as in `tracker`);
refused → block "Awaiting Human: <reason>". The milestone's PR has head `sr/<key>`: `sr land` opened it
as a draft. After each push, write `<branch> <sha>` (the local commit pushed, never read back from origin) to
`.refinery/<key>/pushed.md`. Before building on a remote branch pushed here (a stack cut,
`origin/sr/close-<milestone>`), require that sha, else block "Awaiting Human: <branch> has commits release
did not push". A draft PR is not at the gate. Never merge a draft PR. Before ending `DONE` for a sync or a
`B<n>` task, if `sr/close-<milestone>` exists: `git -C <milestone worktree> merge --ff-only sr/close-<milestone>`,
so the next landing pushes on top of what the PR holds.

A rerun whose close PR is MERGED (`gh pr view sr/<key> --json state`) skips the sync and
steps 1-4: go to step 5 and do only what follows the merge. A stack reruns per Stacked PRs.

A milestone's experiment stays `running`: close never waits for a verdict. A PR is holding an
experiment commit when `git -C <REPO> diff --name-only origin/main...<head> -- experiments` prints
any: then never `--squash` (`tracker`, "Experiments").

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
2. Is a PR already open? `git fetch origin`. (A stack: judge it by Stacked PRs' Gate.) It is current when
   it is not a draft and `git -C <REPO> merge-base --is-ancestor sr/<key> origin/sr/<key>` and
   `git -C <REPO> merge-base --is-ancestor main origin/sr/<key>` both exit 0. No PR, a draft, or not current
   (any approval void) → step 3, then step 4 decides again. Current → decide (Approval, on
   `origin/sr/<key>`). Human's word counts only if it is newer than the last "Awaiting Human" note and
   `origin/sr/<key>` is still the noted sha.
   - `CHANGES:` → devlog, spec status, CHANGELOG and release notes are edited on the close branch, go to
     step 4. Any code or behaviour change is never on the close branch: make it a `B<n>` task merged into
     `sr/<key>` (see `tracker`), note it and end `DONE`; review, QA and release run again.
   - `not required` → step 5.
   - `required` and `APPROVED` → step 5.
   - `required` and neither → stay blocked, change nothing (no "Awaiting Human" note for this head yet →
     step 4's body line and block).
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
   - Run all checks. Red → add a `B<n>` task (see `tracker`); no ready PR, no merge.
4. **Open the PR.** Branch `sr/close-<milestone>` must contain `sr/<key>` and `main` plus the
   close commit. Large with two or more groups: `sr push sr/close-<milestone>`, then Stacked PRs
   instead of the rest of this step. Else `sr push sr/close-<milestone> sr/<key>` (local `sr/<key>` stays
   put). Create one only if none is open (`gh pr list --head sr/<key> --state open`):
   `gh pr create --base main --head sr/<key> --fill`. Set `gh pr edit <pr> --title "docs(<milestone>): close <milestone>"
   --body <Approval line, then release notes>`; a draft → `gh pr ready <pr>`. Note a summary and the PR URL.
   Decide (Approval): `not required` → step 5 in this run. `required` → block
   "Awaiting Human: approve closing <milestone> (PR <url> @ <head sha>): <reason>". Stop.
5. A stack merges by Stacked PRs' Merge, then does what follows the merge here. Merge only when `not required`,
   or `required` with a current `APPROVED`. First sync with main again; if it moved,
   or `sr/<key>` has commits the judged sha lacks, the decision and any approval are void: sync and end
   `DONE` (step 2 sees the stale head on the next run). `origin/sr/<key>` not the judged sha → block: never
   merge unreviewed commits. Else, if `gh pr view <pr> --json baseRefName` shows the base is not `main` → block. Pick a merge method the repo allows: `gh api repos/{owner}/{repo} --jq
   '[.allow_merge_commit,.allow_rebase_merge,.allow_squash_merge]'`; `gh pr merge <pr> --match-head-commit <sha>` (the judged head sha) with the first
   allowed of `--merge`, `--rebase` (both keep task commits), `--squash`; with a sync merge on the branch
   (`git -C <REPO> log --merges --oneline origin/main..origin/sr/<key>` prints any) never `--rebase`; holding an experiment commit never `--squash`; no allowed method fits → block "Awaiting Human: allow squash or merge commits
   (PR <url>)", but when holding an experiment commit, squash does not help: block "Awaiting Human: allow merge commits (PR <url>)".
   Never `--admin` or `--auto`, never change branch protection or rulesets. Merge refused (repo rule, required
   review, permission denial) → block "Awaiting Human: <refusal> (PR <url> @ <sha>)" and try no other route.
   Without approval: note before and after the merge (Approval). `git fetch origin && git checkout main && git merge --ff-only origin/main`; run the checks on
   main. Tag the merged `origin/main` `git tag -a <milestone> -m "<milestone> complete"` and `git push origin <milestone>`.
   If `--ff-only` refuses (local main had commits of its own and the PR was rebase- or squash-merged):
   confirm `git diff main origin/main` is empty, tag a backup, then `git reset --mixed origin/main`
   (keeps uncommitted edits in the checkout) instead of `--ff-only`. Tag `origin/main`, not stale local main.
   A rerun after a merge writes a missing "merged without approval" note if the "merging" one exists.
   Done only when `git rev-parse main origin/main` match and the PR state is MERGED; else block with the
   cause. Github tracker: close the spec issue with `gh issue close <n> --comment "Closed in <milestone>
   (<main sha>), merged via PR #<pr>."`, verify with `gh issue view <n> --json state`. Then
   Cleanup (nothing runs unless MERGED): `git fetch origin` and `git merge --ff-only origin/main` in
   `<REPO>` must succeed first; on failure (diverged or dirty) remove nothing, block "Awaiting Human: main not
   fast-forwardable: <reason>" and the milestone is not cleaned. On success run
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree remove close-<milestone>`, then
   `python3 /Users/<you>/.software-refinery/scripts/sr -C <REPO> worktree cleanup <key>` (never forced), and append
   "Worktrees kept: <id and sr reason each, or none>" to `.refinery/<key>/release.md`. Remote writes release
   may do: `sr push` of `sr/<key>`, its release and stack branches and `sr/close-exp-<id>` (Experiment PRs);
   deleting the last three; the PRs (create, ready, edit, base, close, merge); the tag;
   spec-issue comments/table/close. End `DONE`.
   Never add tasks under a closed <key> (they would target `main` unreviewed): later bugs get a new spec.

## Approval
Whether Human must approve a milestone's merge to `main`. Judge with the installed skill (on `main`),
never a copy from the branch being closed, on `git -C <REPO> diff origin/main...<head>`. Only milestone
PRs can be `not required`; Experiment, sweep and hand-made PRs always need Human.

`required` if ANY of these, else `not required`:
1. One-way door (costly or impossible to undo), even if a revert looks easy: data deletion or migration;
   public API, output or CLI schema, config or file format, persisted state; auth, security, permissions;
   spending money; publishing externally; new dependency; process rules others follow; anything else of
   that kind.
2. Guard change: these approval rules, the secret scan (`.gitleaks*`, hooks, `sr` publish code),
   permissions, or merge checks (`.sr-checks`, CI, hooks, removed or skipped tests).
3. Not easily reverted: reverting the merge alone would not restore the earlier behaviour (it needs data
   repair, outside action or a follow-up change).
4. QA lists anything "not verifiable locally".
5. Changes requested since plan approval, resolved or not: a `CHANGES:` spec-issue note or spec-log line, or
   Human's PR review or comment asking for changes. Read, by the repo owner, every page of each list with `gh api --paginate repos/{owner}/{repo}/` plus
   `pulls/<n>/reviews`, `issues/<n>/comments`, `pulls/<n>/comments` (inline) and `issues/<n>/timeline`,
   of every stack PR and the replaced
   milestone draft PR, open or closed. A ConvertToDraftEvent by the owner, or a "hold" comment, counts as
   a request. While one is newer than the last `APPROVED by Human`, nothing merges. Any page or list
   unreadable or cut off → `required`.
6. Unsure about any of the above.
7. Unreviewed head. R = the sha in both `qa.md` and `review.md`'s `reviewed:`. A head (the single PR's, or
   any stack branch's) is `not required` only if it is exactly the sha this skill pushed there (its latest `pushed.md` entry for that branch)
   and, for the single PR or the top head, `git diff --name-only R <head>` lists only the close docs:
   `docs/devlog/`, CHANGELOG, the repo's spec file.

Anyone can comment on a public repo: a note counts as `APPROVED`, `CHANGES:` or `decided heads:` only if the
repo owner authored it.

Size never decides; it is reported. Count added plus deleted from
`git -C <REPO> diff --numstat origin/main...<head>`, without tests, lockfiles and docs (README, CHANGELOG,
`docs/`, other prose). Files agents run from (skills, workers, context, `CLAUDE.md`, `AGENTS.md`) count.
Name binary or doubtful files beside the total.

Decide again on every run. But once an "Awaiting Human" note names a head, that head is `required`.

Each decision puts this line in the PR body, replacing any `Approval:` line:
`Approval: required|not required: door <one-way|two-way>; <n> lines counted; easily reverted <yes|no>; unverified <none|list>; reason <why>; at <head sha>`

A merge without approval gets two spec-issue notes (local: spec log), neither starting "Awaiting Human":
- before: `<key> · sr-release · merging without approval: PR <url>, head <sha>, main <sha>`
- after: `<key> · sr-release · merged without approval: PR <url>; <reason>; merge <sha>; revert via a new PR: <command>`.
  Command by merge method: merge commit `git revert -m 1 <sha>`; squash `git revert <sha>`; rebase
  `git revert <noted main>..<sha>`.

Neither note contains the word APPROVED.

## Stacked PRs
- **Large:** more than 400 lines added plus deleted against `main`
  (`git -C <path> diff --shortstat origin/main...sr/close-<milestone>`).
- **Group:** consecutive milestone commits (`log --first-parent`) that depend on each other, ship together
  or touch the same system. The close commit goes in the last group. Never split a commit or reorder.
- **Door:** one-way = Approval's item 1; two-way = anything else. Unsure = one-way.

Stack only when large, there are at least two groups and the repo allows squash or merge commits (step 5's
query; upper branches carry merge commits, so rebase alone cannot merge them). Otherwise: one PR, as in step 4.

### Split and restack
One PR per group, in commit order, branch `sr/close-<milestone>-<n>-<slug>`; the first is based on `main`,
each other on the branch below. A group's cut is its last commit; the last cut is the close branch tip.
Restack bottom-up in one detached worktree (`git -C <REPO> worktree add --detach <REPO>-wt/stack-<milestone>
<cut>`, then `git checkout --detach <cut>` for the next). The cut is the branch's remote head once it
exists. At each: `git merge origin/main`, then merge the head below (top only: then
`git merge origin/sr/close-<milestone>`, so close-branch doc edits and synced `sr/<key>` commits are in it),
then `sr -C <REPO>-wt/stack-<milestone> push HEAD <branch>` (fast-forward; never force). Push the top also to
`sr/close-<milestone>` and `git merge --ff-only` that in the close worktree. So every head holds `main` and
the head below. Require `git diff --quiet <top head> origin/sr/close-<milestone>`. Conflict while creating:
move the cut (join the groups). Conflict later: block.

`gh pr create --base <branch below or main> --head <branch> --title <title> --body <body>` each. Body starts with `Door: one-way` or
`Door: two-way` plus one line why, then the `Approval:` line (Approval), then what it covers, then `Depends on: #<pr>|none`. Put a table
`PR | group | door | depends on` plus `approval` on the spec issue. Then close the milestone's draft PR, if open:
`gh pr close <pr> --comment "Replaced by stacked PRs: <urls>"`.

### Gate
Decide (Approval) before any merge and on every run. Items 2, 4 and 5 are milestone-wide and make every PR
`required`. Items 1, 3, 6 and 7 are judged per PR; lines are counted on the whole milestone. The first
`required` PR and all above it wait for Human; those below merge without approval.

Before the first merge without approval, note `<key> · sr-release · decided heads:` every PR with its head
sha, plus the `main` sha. At the first `required` PR, ask once: one "Awaiting Human" note listing every PR with its head
sha (merged ones marked), plus the `main` sha and the reason. Below, "that note" is the latest of these two
kinds, and "approved" head or tree also means one in a `decided heads:` note.

**Expected main** = the approved head of the last PR merged since that note (open in it, MERGED now);
none → the noted `main` sha. The approval is current only if each unmerged head has the approved tree,
`sr/<key>` is in the top head, and `git diff --quiet origin/main <expected main>`. Anything else (a changed
branch, outside work on `main`): approval is void, and so is the decision. Nothing merged yet: Sync with main
first, then restack and decide again. After a partial merge the restack brings `main` in: run all checks at
the top head, red → block "Awaiting Human"; every remaining PR is `required` from then on, ask again.
Waiting on an ask with no new word since it: stay blocked, change nothing.

Restack after a partial merge: at each unmerged branch, first require
`git diff --quiet <mergeCommit> <its approved head>` for the last merged PR (else block), then immediately
`git merge -s ours <mergeCommit>`, then restack as above.

### Merge
`not required` or `APPROVED` PRs only, lowest unmerged first; stop at the first other. Before a run's first merge,
the Gate's currency check must pass, with or without approval. For each PR:
1. Not the bottom one: `git fetch origin`, require `git diff --quiet origin/main <expected main>`
   (else block). Then immediately, at this head in the stack worktree, `git merge -s ours origin/main` and
   `sr push HEAD <branch>` as above (tree unchanged; the PR shows only its group).
2. `gh pr edit <pr> --base main`, re-read with `gh pr view <pr> --json baseRefName`; base is not `main` →
   do not merge; block.
3. `gh pr merge <pr> --match-head-commit <sha>` with an allowed method (the `allow_merge_commit` query in
   step 5): `--rebase`, else `--squash`, else `--merge`; a branch with a merge commit is never rebased, one
   holding an experiment commit never squashed.
   None fits → block as in step 5. Step 5's bans, refusal block and notes apply to each PR.

### Rerun and finish
A rerun first runs `gh pr list --state all --json number,headRefName,state,headRefOid,mergeCommit --limit 200`
and keeps heads starting `sr/close-<milestone>-<n>-` (`<n>` a number). Any stack PR MERGED: skip the sync and steps 1-4 (the Gate alone decides),
continue from the lowest unmerged; a code change request then blocks.

No tag, issue close or worktree removal until every stack PR is MERGED. Then: `main` == `origin/main` and
`git diff --quiet origin/main <approved top head>` (else block); tag, close the issue (name every PR);
`git push origin --delete <branch>` for each stack branch and `sr/close-<milestone>` (already gone is fine);
cleanup as in step 5 (`main` fast-forwarded first, else remove nothing and block "Awaiting Human: main not
fast-forwardable: <reason>", milestone not cleaned): `sr worktree remove close-<milestone>`, `sr worktree cleanup <key>`,
"Worktrees kept" (id and sr reason, or none) in `.refinery/<key>/release.md`, and
`git -C <REPO> worktree remove <REPO>-wt/stack-<milestone>`.

## Experiment PRs
For worktree `close-exp-<id>` (`tracker`, "Experiments"): no sync, QA, devlog, tag or issue close.
1. `git fetch origin`. Not yet pushed → `git rebase origin/main` in the worktree (never merge `main` in: a
   merge commit rules out `--rebase`). Pushed → leave it (no force push; the PR merge applies it to `main`). If
   `git -C <path> diff --name-only origin/main...HEAD` lists anything but `experiments/<id>.md` → block.
2. `sr push sr/close-exp-<id>`. Reuse an open PR with that head (a draft already opened by a sweep:
   `gh pr ready <pr>`); none → `gh pr create --base main --head sr/close-exp-<id> --fill`.
   Then block "Awaiting Human: approve experiment <id> (PR <url> @ <sha>)", noted where `write-spec`,
   "Experiments", says. github with `issue: none` → no note: Human merges it himself (`--merge` or
   `--rebase`); reply with the PR URL; a rerun finding it MERGED does step 4.
3. A rerun starts here. Merge only on an `APPROVED` for `exp-<id>` newer than that note, while its
   `<sha>` is still the PR head: `gh pr merge <pr> --match-head-commit <sha>` with `--merge` or
   `--rebase` as step 5 allows them; never `--squash`, neither fits → block. A moved head voids the
   approval: ask again. `CHANGES:` → edit in the worktree, commit, `sr push`, block again with the new head
   (a frozen-field change is a new experiment, `tracker`: block and say so).
4. `git fetch origin && git checkout main && git merge --ff-only origin/main`, then
   `git push origin --delete sr/close-exp-<id>` and `sr worktree remove close-exp-<id>`.

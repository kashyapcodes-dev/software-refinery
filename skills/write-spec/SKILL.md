---
name: write-spec
description: sr-pm skill. Turns a spec's idea.md into a short, testable spec with numbered Given/When/Then acceptance criteria, records it in the tracker, then blocks for Human's approval (Gate 1).
version: 0.5.1
metadata:
  hermes:
    tags: [sdlc, spec, product]
---

# Write spec

Write only in this spec's `.refinery/<key>/` folder, or for repo files in the worktree
`sr worktree create <key>-spec` (see `tracker`).

1. Read `.refinery/<key>/idea.md`, any existing spec, and every note on the spec. If the repo
   has its own spec convention (for example `docs/specs/M*/SPEC.md` with a format README),
   write the spec there, in the worktree, in that format. Otherwise use `.refinery/<key>/spec.md` from `templates/spec.md` (in this skill's folder).
2. Is this a re-run? An `APPROVED` note: mark the spec approved (status line or
   frontmatter), then end `DONE`. A `CHANGES:` note: apply exactly what he asked,
   then go to step 5.
3. Ask at most 5 questions, and only ones whose answer changes **what** gets built. If any is
   critical, write them under "Open questions" and
   block "Awaiting Human: questions in <spec>". Stop.
4. Write the spec. The problem goes in his words. ACs are observable from outside the code,
   numbered, and never use "should" or "fast". Include at least 2 non-goals. Keep
   it to 2 pages, with no design and no stack.
5. Publish per `tracker`: github → if the idea came from an existing issue, post the spec as a
   comment on that issue and label it; never open a new one. Only with no source issue, create or
   update the single `sr:spec` issue (the only issue; all approvals, changes and tasks go on it) with the spec and
   record `spec_issue` in `.refinery/<key>/spec.md`. The spec posted to a GitHub issue (comment or body) has no frontmatter block; the local `spec.md` keeps it (`sr` reads `tracker`, `spec_issue`). A spec file in the repo (docs/) is committed on
   the milestone branch (`sr worktree create <key>`), so the milestone review covers it. `.refinery/` stays uncommitted. Note a 5-line summary, then
   block "Awaiting Human: approve spec (<issue or path>)".

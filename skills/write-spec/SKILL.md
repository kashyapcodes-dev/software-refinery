---
name: write-spec
description: sr-pm skill. Turns .refinery/idea.md into a short, testable spec with numbered Given/When/Then acceptance criteria, then blocks for Human's approval (Gate 1).
version: 0.2.0
metadata:
  hermes:
    tags: [sdlc, spec, product]
---

# Write spec

1. Read `.refinery/idea.md`, any existing spec, and every comment on the task. If the repo
   has its own spec convention (for example `docs/specs/M*/SPEC.md` with a format README),
   write the spec there in that format. Otherwise use `.refinery/spec.md` from `templates/spec.md` (in this skill's folder).
2. Is this a re-run? An `APPROVED` comment: mark the spec approved (status line or
   frontmatter), then `kanban_complete`. A `CHANGES:` comment: apply exactly what he asked,
   then go to step 5.
3. Ask at most 5 questions, and only ones whose answer changes **what** gets built. If any is
   critical, write them under "Open questions" and
   `kanban_block` "Awaiting Human: questions in <spec path>". Stop.
4. Write the spec. The problem goes in his words. ACs are observable from outside the code,
   numbered, and never use "should" or "fast". Include at least 2 out-of-scope items. Keep
   it to 2 pages, with no design and no stack.
5. If the spec lives in the repo (docs/), it goes through review like any task: put it on a
   branch and hand it to sr-reviewer with `kanban_request_review`. If it's in `.refinery/`,
   leave it uncommitted. Comment a 5-line summary, then
   `kanban_block` "Awaiting Human: approve spec (<path>)".

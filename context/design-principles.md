# Design principles

From *A Philosophy of Software Design*. Goal: less complexity.

- **Deep modules.** Small interface, lots of functionality behind it.
- **Information hiding.** Each module owns its design decisions; callers need not know them.
- **Pull complexity downward.** Module handles its hard cases; don't push them to callers or config.
- **Each layer adds its own abstraction.** Forwarding only (pass-through methods or variables) = bad split.
- **Define errors out of existence.** Prefer semantics where the error can't happen (delete-if-present,
  clamp, empty result) over raising to every caller. Mask or aggregate the rest.
- **Strategic over tactical.** Every change spends a little on design, not just "make it work".
- **Comments** say what code can't: why, units, invariants, non-obvious contracts. Never restate code.
  **Docstrings required on every public interface.**
- **No workaround comments.** Investigate the cause and fix it. Workaround allowed only when the cause
  is outside the repo (dependency, platform); its comment must link an upstream issue.

## Red flags
- Shallow module: interface about as complex as implementation.
- Information leakage between modules.
- Temporal decomposition: modules split by execution order, not by knowledge.
- Pass-through method.
- Overexposure: common case forced to learn rare features.
- Repetition.
- Special-general mixture.
- Vague name.
- Hard-to-describe code: docstring hard to write = suspect design.
- Comment repeats code.
- Non-obvious code.

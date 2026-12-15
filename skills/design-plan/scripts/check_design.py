#!/usr/bin/env python3
"""Check that a design file records two drafts, their comparison and the synthesis.

Usage: check_design.py DESIGN.md
Exit 0: complete. Exit 1: one line per defect on stdout. Exit 2: bad usage or unreadable file.
Structure only; it does not judge the design.
"""
import re
import sys

HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+|$)(.*)")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
# Inline code is matched first so that a "<!--" quoted in it does not open a comment.
CODE_OR_COMMENT = re.compile(r"(?P<code>(`+).+?\2)|<!--")
PLACEHOLDER = re.compile(r"<[^<>]*>")
LIST_MARKER = re.compile(r"^(?:[-*+]|\d+\.)(?:\s+|$)")
THEMATIC_BREAK = re.compile(r"([-*_])(?:[ \t]*\1){2,}")
CONSTRAINT = "Constraint:"


def prose(text):
    """Lines of `text` with fenced code and HTML comments removed."""
    fence, in_comment = "", False
    for line in text.splitlines():
        if fence:
            end = FENCE.match(line)
            if end and end[1].startswith(fence) and not end[2].strip():
                fence = ""
            continue
        kept = ""
        while line:
            if in_comment:
                _, closed, line = line.partition("-->")
                in_comment = not closed
                continue
            found = CODE_OR_COMMENT.search(line)
            if not found:
                kept, line = kept + line, ""
            elif found["code"]:
                kept, line = kept + line[:found.end()], line[found.end():]
            else:
                kept, line, in_comment = kept + line[:found.start()], line[found.end():], True
        start = FENCE.match(kept)
        if start:
            fence = start[1]
        else:
            yield kept


def section(lines, level, name):
    """Lines under the level-`level` headings whose title starts with `name`; None if there is none."""
    body, inside = None, False
    for line in lines:
        heading = HEADING.match(line)
        if heading and len(heading[1]) <= level:
            inside = len(heading[1]) == level and bool(re.match(rf"{name}\b", heading[2]))
            if inside and body is None:
                body = []
        elif inside:
            body.append(line)
    return body


def value(text):
    """`text` without list marker and padding.

    Empty for a thematic break, or if template `<…>` placeholders and punctuation are all there is.
    """
    text = text.strip()
    if THEMATIC_BREAK.fullmatch(text):
        return ""
    text = LIST_MARKER.sub("", text)
    rest, placeholders = PLACEHOLDER.subn("", text)
    return "" if placeholders and not re.search(r"\w", rest) else text


def has_content(lines):
    """Whether any line says something beyond headings and placeholders."""
    return any(value(line) and not HEADING.match(line) for line in lines)


def has_filled_row(lines):
    """Whether a `| criterion | A | B |` table has a row with all three cells filled."""
    in_table = False
    for line in lines:
        line = line.strip()
        if not line.startswith("|"):
            in_table = False
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip("|"))]
        if [c.lower() for c in cells] == ["criterion", "a", "b"]:
            in_table = True
        elif in_table and len(cells) == 3 and all(map(value, cells)):
            if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                return True
    return False


def defects(text):
    """One message per missing or invalid piece, each starting with the piece's name."""
    lines = list(prose(text))
    found, constraints = [], []
    for name in ("Design A", "Design B"):
        body = section(lines, 2, name)
        if body is None:
            found.append(f"{name}: section missing")
            continue
        rest, constraint = [], ""
        for line in body:
            if line.strip().startswith(CONSTRAINT):
                constraint = value(line.strip()[len(CONSTRAINT):])
            else:
                rest.append(line)
        if not has_content(rest):
            found.append(f"{name}: section is empty")
        if constraint:
            constraints.append("".join(constraint.split()).lower())
        else:
            found.append(f"{name}: '{CONSTRAINT} …' line missing, empty or placeholder")
    if len(constraints) == 2 and constraints[0] == constraints[1]:
        found.append("Constraints: Design A and Design B are identical")

    table = section(lines, 2, "Comparison")
    if table is None or not has_filled_row(table):
        found.append("Comparison: no '| criterion | A | B |' table with a filled row")

    synthesis = section(lines, 2, "Synthesis")
    if synthesis is None:
        found.append("Synthesis: section missing")
    else:
        for name in ("Taken from A", "Taken from B", "Rejected"):
            if not has_content(section(synthesis, 3, name) or []):
                found.append(f"{name}: '###' part of Synthesis missing or empty")
    return found


def main(args):
    """Run the check on the file named by `args`; return the exit code."""
    if len(args) != 1:
        print("usage: check_design.py DESIGN.md", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8-sig") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"check_design.py: cannot read {args[0]}: {e}", file=sys.stderr)
        return 2
    found = defects(text)
    for defect in found:
        print(defect)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

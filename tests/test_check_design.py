"""check_design.py, run as design-plan runs it: a subprocess on a design file."""
import re, subprocess, sys, tempfile, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "skills" / "design-plan" / "scripts" / "check_design.py"
OK = (REPO / "tests" / "fixtures" / "design-ok.md").read_text()

A_BODY = "One function, `shorten(url)`; storage and collisions are hidden inside.\n"
B_BODY = "A store interface with `put`, `get` and pluggable code generators.\n"
TAKEN_A = "The single entry point.\n"
TAKEN_B = "`get` for lookups.\n"
REJECTED = "Pluggable generators: no AC needs them.\n"


def cut(start, end=None, text=OK):
    """`text` without everything from `start` up to `end` (or the end of the file)."""
    i = text.index(start)
    return text[:i] + (text[text.index(end, i):] if end else "")


def swap(old, new, text=OK):
    assert old in text, old
    return text.replace(old, new, 1)


class CheckCase(unittest.TestCase):
    def run_script(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=30)

    def check(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "design.md"
            f.write_text(text, encoding="utf-8")
            return self.run_script(str(f))

    def assertPasses(self, text):
        r = self.check(text)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def assertDefects(self, text, *pieces):
        """Exit 1 with exactly one line per piece, in document order, each starting with its name."""
        r = self.check(text)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), len(pieces), r.stdout)
        for line, piece in zip(lines, pieces):
            self.assertTrue(line.startswith(piece + ":"), f"{line!r} does not name {piece!r}")


class Complete(CheckCase):
    def test_ac6_complete_design_exits_0(self):
        self.assertPasses(OK)

    def test_ac6_heading_suffixes_and_nothing_because(self):
        text = swap("## Design A\n", "## Design A: smallest interface\n")
        text = swap(TAKEN_A, "nothing, because B covers it.\n", text)
        self.assertPasses(text)


class Drafts(CheckCase):
    def test_ac7_no_design_a(self):
        self.assertDefects(cut("## Design A", "## Design B"), "Design A")

    def test_ac7_no_design_b(self):
        self.assertDefects(cut("## Design B", "## Comparison"), "Design B")

    def test_ac7_design_a_empty(self):
        self.assertDefects(swap(A_BODY, "\n"), "Design A")

    def test_ac7_design_b_empty(self):
        self.assertDefects(swap(B_BODY, "### Interface\n<sketch>\n- <detail>\n"), "Design B")

    def test_ac7_constraint_a_missing_empty_or_placeholder(self):
        for new in ("", "Constraint:\n", "Constraint: <…>\n"):
            with self.subTest(new=new):
                self.assertDefects(swap("Constraint: smallest interface\n", new), "Design A")

    def test_ac7_constraint_b_missing_empty_or_placeholder(self):
        for new in ("", "Constraint:\n", "Constraint: <constraint>\n"):
            with self.subTest(new=new):
                self.assertDefects(swap("Constraint: most general-purpose\n", new), "Design B")

    def test_ac7_identical_constraints_ignoring_case_and_spacing(self):
        self.assertDefects(swap("Constraint: most general-purpose", "Constraint:  Smallest   INTER face"),
                           "Constraints")


class Comparison(CheckCase):
    def test_ac7_no_comparison_section(self):
        self.assertDefects(cut("## Comparison", "## Synthesis"), "Comparison")

    def test_ac7_no_table(self):
        self.assertDefects(cut("| criterion", "## Synthesis"), "Comparison")

    def test_ac7_table_with_no_rows(self):
        self.assertDefects(cut("| interface size", "## Synthesis"), "Comparison")

    def test_ac7_table_with_only_unfilled_rows(self):
        rows = "| interface size | | |\n| layering | <…> | <…> |\n| cost/risk | low | |\n\n"
        text = swap("## Synthesis", rows + "## Synthesis", cut("| interface size", "## Synthesis"))
        self.assertDefects(text, "Comparison")

    def test_ac6_escaped_pipe_stays_inside_its_cell(self):
        self.assertPasses(swap("| 1 function |", r"| `a \| b` |"))


class Synthesis(CheckCase):
    def test_ac7_no_synthesis(self):
        self.assertDefects(cut("## Synthesis"), "Synthesis")

    def test_ac7_taken_from_a_missing(self):
        self.assertDefects(cut("### Taken from A", "### Taken from B"), "Taken from A")

    def test_ac7_taken_from_a_empty(self):
        self.assertDefects(swap(TAKEN_A, "<…>\n"), "Taken from A")

    def test_ac7_taken_from_b_missing(self):
        self.assertDefects(cut("### Taken from B", "### Rejected"), "Taken from B")

    def test_ac7_taken_from_b_empty(self):
        self.assertDefects(swap(TAKEN_B, ""), "Taken from B")

    def test_ac7_rejected_missing(self):
        self.assertDefects(cut("### Rejected"), "Rejected")

    def test_ac7_rejected_empty(self):
        self.assertDefects(swap(REJECTED, ""), "Rejected")

    def test_ac7_parts_outside_synthesis_do_not_count(self):
        self.assertDefects(swap("### Rejected", "## Notes\n### Rejected"), "Rejected")

    def test_ac7_reports_every_defect(self):
        text = swap(A_BODY, "", swap(TAKEN_B, "", swap(REJECTED, "")))
        self.assertDefects(text, "Design A", "Taken from B", "Rejected")


class Ignored(CheckCase):
    def test_ac6_headings_inside_fenced_code_do_not_end_a_section(self):
        for fence, other in (("```", "~~~"), ("~~~~", "```")):
            with self.subTest(fence=fence):
                code = f"{fence}sh\n# comment\n## Synthesis\n{other}\n## Design B\n{fence}\n"
                self.assertPasses(swap(A_BODY, code + A_BODY))

    def test_ac7_fenced_and_commented_pieces_do_not_count(self):
        part = re.search(r"### Taken from B\n.*?\n\n", OK, re.S)[0]
        for hidden in (f"```\n{part}```\n", f"<!--\n{part}-->\n"):
            with self.subTest(hidden=hidden):
                self.assertDefects(swap(part, hidden), "Taken from B")

    def test_ac7_commented_body_is_empty(self):
        self.assertDefects(swap(TAKEN_B, "<!-- todo --> <!--\nmore\n-->\n"), "Taken from B")

    def test_ac6_comment_marker_in_inline_code_is_text(self):
        self.assertPasses(swap(A_BODY, "Finds the `<!--` marker.\n"))


class Unfilled(CheckCase):
    def test_ac7_placeholders_joined_or_punctuated_are_empty(self):
        for new in ("<what> <why>", "<constraint>.", "- <a>, <b>"):
            with self.subTest(new=new):
                self.assertDefects(swap("smallest interface", new), "Design A")
                self.assertDefects(swap(TAKEN_A, new + "\n"), "Taken from A")

    def test_ac7_thematic_break_is_not_content(self):
        for rule in ("---", "* * *", "___"):
            with self.subTest(rule=rule):
                self.assertDefects(swap(A_BODY, f"\n{rule}\n"), "Design A")
                self.assertDefects(swap(REJECTED, f"\n{rule}\n"), "Rejected")

    def test_ac6_text_around_placeholders_is_content(self):
        self.assertPasses(swap(TAKEN_A, "<T> or <U>\n"))


class Template(CheckCase):
    TEXT = (REPO / "skills" / "design-plan" / "templates" / "design.md").read_text(encoding="utf-8")

    def test_ac5_template_has_every_heading(self):
        headings = [line for line in self.TEXT.splitlines() if line.startswith("#")]
        for wanted in ("## Approach", "## Components & interfaces", "## Design A", "## Design B",
                       "## Comparison", "## Synthesis", "### Taken from A", "### Taken from B",
                       "### Rejected (and why)"):
            with self.subTest(wanted=wanted):
                self.assertTrue(any(h.startswith(wanted) for h in headings))

    def test_ac3_template_lists_the_comparison_criteria(self):
        for criterion in ("interface size", "what each hides", "complexity pushed to callers",
                          "layering", "error cases", "cost/risk"):
            with self.subTest(criterion=criterion):
                self.assertIn(f"| {criterion} |", self.TEXT)

    def test_ac7_unfilled_template_fails_on_every_piece(self):
        self.assertDefects(self.TEXT, "Design A", "Design A", "Design B", "Design B", "Comparison",
                           "Taken from A", "Taken from B", "Rejected")


class Usage(CheckCase):
    def test_ac6_exit_2_on_bad_usage_or_unreadable_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "binary.md"
            binary.write_bytes(b"\xff\xfe\x00")
            for args in ((), ("a", "b"), (str(Path(tmp) / "missing.md"),), (tmp,), (str(binary),)):
                with self.subTest(args=args):
                    r = self.run_script(*args)
                    self.assertEqual((r.returncode, r.stdout), (2, ""))
                    self.assertTrue(r.stderr)
                    self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()

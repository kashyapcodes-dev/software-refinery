"""AC-5: checks.py output is accepted by the design-review scorer's --results and pre-fills it."""
import json
import re
import subprocess
import sys
import unittest

import yaml

from support import SCORERS, SCRIPT, clean_env
from test_design_checks import DIR, IDS, Case

RUBRIC = yaml.safe_load((DIR / "rubric.yaml").read_text())
CONFIG = json.loads((DIR / "checks.config.json").read_text())
CHECKS = [(f"{a['dimension']}.{c['id']}", c) for a in RUBRIC["axes"] for c in a["checks"]]


class Integration(Case):
    def checks_output(self):
        """Run checks.py on a diff with one failing workaround line; return (results dict, results file)."""
        self.write("a.py", "# hack: bypass\nx = 1\n")
        r = self.run_checks()
        self.assertEqual(r.returncode, 1, r.stderr)
        f = self.root.parent / "results.json"
        f.write_text(r.stdout)
        return json.loads(r.stdout), f

    def rendered(self, results_file):
        r = subprocess.run([sys.executable, str(SCORERS / SCRIPT), "--scorer", "design-review",
                            "rubric", "--results", str(results_file)],
                           capture_output=True, text=True, env=clean_env(), cwd=self.root, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def line(self, text, cid):
        m = re.search(rf"^- `{re.escape(cid)}`:.*$", text, re.M)
        self.assertIsNotNone(m, cid)
        return m.group(0)

    def test_ac5_every_rubric_script_id_is_a_key_in_output(self):
        out, _ = self.checks_output()
        wanted = {c["script"] for _, c in CHECKS if "script" in c}
        self.assertLessEqual(wanted, set(out))

    def test_ac5_script_criteria_rendered_as_decided(self):
        out, f = self.checks_output()
        text = self.rendered(f)
        for cid, c in CHECKS:
            if c["checked_by"] != "script":
                continue
            status = out[c["script"]]["status"]
            self.assertIn(f"[script `{c['script']}`: {status}; already decided, do not grade]",
                          self.line(text, cid))
        self.assertEqual(out["workaround_comments"]["status"], "fail")

    def test_ac5_reviewer_criteria_left_to_judge(self):
        _, f = self.checks_output()
        text = self.rendered(f)
        for cid, c in CHECKS:
            if c["checked_by"] == "reviewer":
                self.assertNotIn("already decided", self.line(text, cid))
                self.assertIn(f'"{cid}"', text.split("## Output format")[1])
            else:
                self.assertNotIn(f'"{cid}"', text.split("## Output format")[1])

    def test_ac5_warn_is_left_to_judge(self):
        out, _ = self.checks_output()
        out["pass_through"] = {"status": "warn", "evidence": ["a.py:1"]}
        f = self.root.parent / "warn.json"
        f.write_text(json.dumps(out))
        line = self.line(self.rendered(f), "layering.no_pass_through")
        self.assertIn("you decide; evidence required", line)
        self.assertNotIn("already decided", line)

    def test_config_rule_table_ids_are_known_checks(self):
        self.assertLessEqual(set(CONFIG["linters"]), IDS)


if __name__ == "__main__":
    unittest.main()

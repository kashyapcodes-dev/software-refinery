import json, os, re, shlex, subprocess, sys, unittest

import yaml

from support import REPO, SCORERS, ScorerCase, clean_env

VERIFIER = SCORERS / "refinery-verifier"
OLD = json.loads((REPO / "tests" / "fixtures" / "rubric-v1.json").read_text())


class Content(unittest.TestCase):
    def test_ac1_yaml_equals_old_json_and_json_is_gone(self):
        new = yaml.safe_load((VERIFIER / "rubric.yaml").read_text())
        self.assertEqual(json.dumps(new), json.dumps(OLD))  # values and key order
        self.assertFalse((VERIFIER / "rubric.json").exists())


class Sha(ScorerCase):
    def sha(self):
        r = self.run_scorer("rubric")
        self.assertEqual(r.returncode, 0, r.stderr)
        return re.search(r"\(sha (\w{12})\)", r.stdout).group(1)

    def edit(self, old, new):
        f = self.tmp / "scorers" / "refinery-verifier" / "rubric.yaml"
        text = f.read_text()
        self.assertIn(old, text)
        f.write_text(text.replace(old, new, 1))

    def test_ac3_comments_and_whitespace_keep_sha(self):
        self.assertEqual(self.sha(), "f3f0b151ab80")
        self.edit("pass_threshold: 0.8", "# why 0.8\n\npass_threshold:    0.8   # inline")
        self.assertEqual(self.sha(), "f3f0b151ab80")

    def test_ac3_value_change_changes_sha(self):
        before = self.sha()
        self.edit("pass_threshold: 0.8", "pass_threshold: 0.9")
        self.assertNotEqual(self.sha(), before)


class SyncRubric(ScorerCase):
    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.tmp), "-c", "user.name=t", "-c", "user.email=t@t",
                               "-c", "commit.gpgsign=false", "-c", "core.hooksPath=" + os.devnull, *args],
                              capture_output=True, text=True, check=True).stdout.strip()

    def test_ac4_one_version_then_score_links_it(self):
        self.git("init", "-q")
        self.git("add", "scorers")
        self.git("commit", "-qm", "rubric")
        for _ in range(2):
            r = self.run_scorer("sync-rubric")
            self.assertEqual(r.returncode, 0, r.stderr)

        created = [b for p, b in self.langfuse.posts if p == "/api/public/v2/prompts"]
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0]["name"], "refinery-verifier-rubric")
        self.assertEqual(json.dumps(created[0]["config"]["rubric"]), json.dumps(OLD))
        self.assertIn("sha-f3f0b151ab80", created[0]["labels"])
        self.assertEqual(created[0]["config"]["git_commit"], self.git("rev-parse", "--short", "HEAD"))

        checks = {f"{a['dimension']}.{c['id']}": {"status": "pass"} for a in OLD["axes"] for c in a["checks"]}
        r = self.run_scorer("score", stdin=json.dumps({"checks": checks}))
        self.assertEqual(r.returncode, 0, r.stderr)
        linked = json.loads(r.stdout)["langfuse"]["rubric_prompt"]
        self.assertEqual(linked, {"name": "refinery-verifier-rubric", "version": 1, "created": False})
        self.assertEqual(len(self.langfuse.prompts), 1)
        span = next(b for p, b in self.langfuse.posts if p.endswith("/traces"))
        attrs = {a["key"]: a["value"] for a in span["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["attributes"]}
        self.assertEqual(attrs["langfuse.observation.prompt.version"], {"intValue": "1"})


class Malformed(ScorerCase):
    def test_malformed_rubric_is_one_line_and_exits_2(self):
        f = self.tmp / "scorers" / "refinery-verifier" / "rubric.yaml"
        good = f.read_text()
        bad = {"syntax": "axes: [unclosed\n", "empty": "", "not a mapping": "- a\n",
               "missing key": good.replace("    weight: 0.35\n", ""),
               "string weight": good.replace("weight: 0.35", "weight: high"),
               "string threshold": good.replace("pass_threshold: 0.8", "pass_threshold: high")}
        for what, text in bad.items():
            for args in (["rubric"], ["doctor"], ["sync-rubric"], ["score", "--dry-run"]):
                with self.subTest(what=what, args=args):
                    f.write_text(text)
                    r = self.run_scorer(*args, stdin="{}")
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                    self.assertEqual(r.stdout, "")
                    self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                    self.assertIn("rubric.yaml", r.stderr)
        self.assertEqual(self.langfuse.posts, [])


class NoPyYAML(ScorerCase):
    """`python -S` skips site-packages, so yaml cannot be imported."""

    def assert_names_pyyaml(self, r):
        out = r.stdout + r.stderr
        self.assertNotEqual(r.returncode, 0, out)
        self.assertIn("PyYAML", out)
        self.assertNotIn("Traceback", out)

    def test_ac5_rubric_reading_subcommands_name_pyyaml(self):
        for args in (["rubric"], ["doctor"], ["sync-rubric"], ["score", "--dry-run"]):
            with self.subTest(args=args):
                r = self.run_scorer(*args, python_flags=["-S"], stdin="{}")
                self.assert_names_pyyaml(r)
                self.assertEqual(r.returncode, 2)  # 1 is a FAIL verdict
                self.assertEqual(len((r.stdout + r.stderr).strip().splitlines()), 1)
        self.assertEqual(self.langfuse.posts, [])

    def test_ac5_context_and_help_work_without_pyyaml(self):
        diff = self.tmp / "d.diff"
        diff.write_text("x\n")
        for args in (["context", "--diff-file", str(diff)], ["--help"]):
            r = self.run_scorer(*args, python_flags=["-S"])
            self.assertEqual(r.returncode, 0, r.stderr)

    def install_check(self, *python_flags):
        """install.sh --check with a `python3` shim first on PATH and an empty HOME."""
        shim = self.tmp / "python3"
        shim.write_text(f'#!/bin/sh\nexec {shlex.join([sys.executable, *python_flags])} "$@"\n')
        shim.chmod(0o755)
        env = clean_env(PATH=f"{self.tmp}:/usr/bin:/bin", HOME=str(self.tmp))  # no hermes: stops early
        return subprocess.run(["bash", str(REPO / "scripts" / "install.sh"), "--check"],
                              capture_output=True, text=True, env=env, timeout=60)

    def test_ac5_install_check_names_pyyaml(self):
        self.assert_names_pyyaml(self.install_check("-S"))
        self.assertIn("✅ PyYAML", self.install_check().stdout)


if __name__ == "__main__":
    unittest.main()

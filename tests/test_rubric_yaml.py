import json, os, re, shlex, subprocess, sys

import yaml

from support import REPO, SCORERS, ScorerCase, clean_env

VERIFIER = SCORERS / "refinery-verifier"
OLD = json.loads((REPO / "tests" / "fixtures" / "rubric-v1.json").read_text())


class TestContent:
    def test_ac1_yaml_equals_old_json_and_json_is_gone(self):
        new = yaml.safe_load((VERIFIER / "rubric.yaml").read_text())
        assert json.dumps(new) == json.dumps(OLD)  # values and key order
        assert not (VERIFIER / "rubric.json").exists()


class TestSha(ScorerCase):
    def sha(self):
        r = self.run_scorer("rubric")
        assert r.returncode == 0, r.stderr
        return re.search(r"\(sha (\w{12})\)", r.stdout).group(1)

    def edit(self, old, new):
        f = self.tmp / "scorers" / "refinery-verifier" / "rubric.yaml"
        text = f.read_text()
        assert old in text
        f.write_text(text.replace(old, new, 1))

    def test_ac3_comments_and_whitespace_keep_sha(self):
        assert self.sha() == "f3f0b151ab80"
        self.edit("pass_threshold: 0.8", "# why 0.8\n\npass_threshold:    0.8   # inline")
        assert self.sha() == "f3f0b151ab80"

    def test_ac3_value_change_changes_sha(self):
        before = self.sha()
        self.edit("pass_threshold: 0.8", "pass_threshold: 0.9")
        assert self.sha() != before


class TestSyncRubric(ScorerCase):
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
            assert r.returncode == 0, r.stderr

        created = [b for p, b in self.langfuse.posts if p == "/api/public/v2/prompts"]
        assert len(created) == 1
        assert created[0]["name"] == "refinery-verifier-rubric"
        assert json.dumps(created[0]["config"]["rubric"]) == json.dumps(OLD)
        assert "sha-f3f0b151ab80" in created[0]["labels"]
        assert created[0]["config"]["git_commit"] == self.git("rev-parse", "--short", "HEAD")

        checks = {f"{a['dimension']}.{c['id']}": {"status": "pass"} for a in OLD["axes"] for c in a["checks"]}
        r = self.run_scorer("score", stdin=json.dumps({"checks": checks}))
        assert r.returncode == 0, r.stderr
        linked = json.loads(r.stdout)["langfuse"]["rubric_prompt"]
        assert linked == {"name": "refinery-verifier-rubric", "version": 1, "created": False}
        assert len(self.langfuse.prompts) == 1
        span = next(b for p, b in self.langfuse.posts if p.endswith("/traces"))
        attrs = {a["key"]: a["value"] for a in span["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["attributes"]}
        assert attrs["langfuse.observation.prompt.version"] == {"intValue": "1"}


class TestMalformed(ScorerCase):
    def test_malformed_rubric_is_one_line_and_exits_2(self):
        f = self.tmp / "scorers" / "refinery-verifier" / "rubric.yaml"
        good = f.read_text()
        bad = {"syntax": "axes: [unclosed\n", "empty": "", "not a mapping": "- a\n",
               "missing key": good.replace("    weight: 0.35\n", ""),
               "string weight": good.replace("weight: 0.35", "weight: high"),
               "string threshold": good.replace("pass_threshold: 0.8", "pass_threshold: high")}
        for what, text in bad.items():
            for args in (["rubric"], ["doctor"], ["sync-rubric"], ["score", "--dry-run"]):
                f.write_text(text)
                r = self.run_scorer(*args, stdin="{}")
                assert r.returncode == 2, (what, args, r.stdout + r.stderr)
                assert r.stdout == "", (what, args)
                assert len(r.stderr.strip().splitlines()) == 1, (what, args, r.stderr)
                assert "rubric.yaml" in r.stderr, (what, args)
        assert self.langfuse.posts == []


class TestNoPyYAML(ScorerCase):
    """`python -S` skips site-packages, so yaml cannot be imported."""

    def expect_pyyaml_named(self, r, case=None):
        out = r.stdout + r.stderr
        assert r.returncode != 0, (case, out)
        assert "PyYAML" in out, case
        assert "Traceback" not in out, case

    def test_ac5_rubric_reading_subcommands_name_pyyaml(self):
        for args in (["rubric"], ["doctor"], ["sync-rubric"], ["score", "--dry-run"]):
            r = self.run_scorer(*args, python_flags=["-S"], stdin="{}")
            self.expect_pyyaml_named(r, case=args)
            assert r.returncode == 2, args  # 1 is a FAIL verdict
            assert len((r.stdout + r.stderr).strip().splitlines()) == 1, args
        assert self.langfuse.posts == []

    def test_ac5_context_and_help_work_without_pyyaml(self):
        diff = self.tmp / "d.diff"
        diff.write_text("x\n")
        for args in (["context", "--diff-file", str(diff)], ["--help"]):
            r = self.run_scorer(*args, python_flags=["-S"])
            assert r.returncode == 0, r.stderr

    def install_check(self, *python_flags):
        """install.sh --check with a `python3` shim first on PATH and an empty HOME."""
        shim = self.tmp / "python3"
        shim.write_text(f'#!/bin/sh\nexec {shlex.join([sys.executable, *python_flags])} "$@"\n')
        shim.chmod(0o755)
        env = clean_env(PATH=f"{self.tmp}:/usr/bin:/bin", HOME=str(self.tmp))  # no hermes: stops early
        return subprocess.run(["bash", str(REPO / "scripts" / "install.sh"), "--check"],
                              capture_output=True, text=True, env=env, timeout=60)

    def test_ac5_install_check_names_pyyaml(self):
        self.expect_pyyaml_named(self.install_check("-S"))
        assert "✅ PyYAML" in self.install_check().stdout

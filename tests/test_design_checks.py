"""checks.py engine tests (T1): output shape, exit codes, workaround + design-twice checks."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DIR = REPO / "scorers" / "design-review"
IDS = {"docstring_coverage", "workaround_comments", "commented_out_code", "layer_contracts",
       "pass_through", "interface_ratio", "new_exceptions", "vague_names", "design_twice_sections"}
GOOD_DESIGN = REPO / "tests" / "fixtures" / "design-ok.md"


def git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=env)


class Case(unittest.TestCase):
    """A throwaway git repo with one base commit; tests add uncommitted changes on top."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "proj"
        self.root.mkdir()
        self.script = DIR / "checks.py"
        git(self.root, "init", "-q", "-b", "main")
        self.write("README.md", "hi\n")
        self.commit("base")

    def write(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def commit(self, msg="c"):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", msg)

    def run_checks(self, base="HEAD", script=None):
        git(self.root, "add", "-A")  # git diff only sees tracked/staged files
        return subprocess.run([sys.executable, str(script or self.script), "--base", base],
                              cwd=self.root, capture_output=True, text=True, timeout=60)

    def result(self, base="HEAD", script=None):
        r = self.run_checks(base, script)
        return r.returncode, json.loads(r.stdout)

    def copy_with_config(self, cfg):
        """Copy script + config to a tmp dir (no code edit needed to change behaviour)."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copy(self.script, tmp / "checks.py")
        if isinstance(cfg, str):
            (tmp / "checks.config.json").write_text(cfg)
        else:
            (tmp / "checks.config.json").write_text(json.dumps(cfg))
        return tmp / "checks.py"


class TestEngine(Case):
    def test_ac1_all_ids_shape_exit0(self):
        code, out = self.result()
        self.assertEqual(code, 0)
        self.assertEqual(set(out), IDS)
        for v in out.values():
            self.assertIn(v["status"], {"pass", "fail", "warn", "na"})
            self.assertIsInstance(v["evidence"], list)
            if v["status"] == "na":
                self.assertTrue(v["reason"])

    def test_ac1_fail_exits_1(self):
        self.write("a.py", "# FIXME later\n")
        code, out = self.result()
        self.assertEqual(code, 1)
        self.assertEqual(out["workaround_comments"]["status"], "fail")

    def test_ac1_bad_ref_exit2(self):
        self.assertEqual(self.run_checks("nope-ref").returncode, 2)

    def test_ac1_deterministic(self):
        self.write("a.py", "# hack\n# kludge\n")
        self.write("b.ts", "// xxx\n")
        self.assertEqual(self.run_checks().stdout, self.run_checks().stdout)

    def test_ac1_legacy_debt_ignored(self):
        self.write("old.py", "# FIXME old debt\n")
        self.commit("legacy")
        self.write("new.py", '"""New."""\n')
        code, out = self.result()
        self.assertEqual(code, 0)
        self.assertEqual(out["workaround_comments"]["status"], "pass")

    def test_ac1_evidence_sorted_deduped_capped(self):
        self.write("b.py", "# hack\n")
        self.write("a.py", "# hack\n# hack\n")
        _, out = self.result()
        self.assertEqual(out["workaround_comments"]["evidence"], ["a.py:1", "a.py:2", "b.py:1"])
        self.write("big.py", "# hack\n" * 200)
        _, out = self.result()
        self.assertLessEqual(len(out["workaround_comments"]["evidence"]), 50)

    def test_malformed_config_exit2(self):
        self.assertEqual(self.run_checks(script=self.copy_with_config("{not json")).returncode, 2)

    def test_missing_config_keys_use_defaults(self):
        self.write("a.py", "# hack\n")
        code, out = self.result(script=self.copy_with_config({}))
        self.assertEqual(code, 1)
        self.assertEqual(out["workaround_comments"]["status"], "fail")

    def test_ac7_warn_cap(self):
        """Engine caps interface_ratio / new_exceptions at warn even if a check says fail."""
        sys.path.insert(0, str(DIR))
        self.addCleanup(sys.path.remove, str(DIR))
        import checks
        for cid in ("interface_ratio", "new_exceptions"):
            self.assertEqual(checks.cap(cid, "fail"), "warn")
            self.assertEqual(checks.cap(cid, "pass"), "pass")
        self.assertEqual(checks.cap("vague_names", "fail"), "fail")

    def test_crashing_check_becomes_na(self):
        sys.path.insert(0, str(DIR))
        self.addCleanup(sys.path.remove, str(DIR))
        import checks

        def boom(ctx):
            raise RuntimeError("boom")
        out = checks.run_check("x", boom, None)
        self.assertEqual(out["status"], "na")
        self.assertIn("boom", out["reason"])


class TestWorkaround(Case):
    def test_ac4_fail_without_url(self):
        self.write("a.py", "x = 1  # temporary workaround\n")
        _, out = self.result()
        self.assertEqual(out["workaround_comments"], {"status": "fail", "evidence": ["a.py:1"]})

    def test_ac4_fail_ts(self):
        self.write("a.ts", "// kludge\n")
        _, out = self.result()
        self.assertEqual(out["workaround_comments"]["status"], "fail")

    def test_ac4_pass_with_url(self):
        self.write("a.py", "# workaround for https://github.com/o/r/issues/1\n")
        self.write("b.ts", "// HACK see http://example.com/issue/2\n")
        code, out = self.result()
        self.assertEqual((code, out["workaround_comments"]["status"]), (0, "pass"))

    def test_ac4_url_must_be_same_line(self):
        self.write("a.py", "# hack\n# https://github.com/o/r/issues/1\n")
        _, out = self.result()
        self.assertEqual(out["workaround_comments"]["evidence"], ["a.py:1"])

    def test_ac6_words_from_config(self):
        cfg = json.loads((DIR / "checks.config.json").read_text())
        self.write("a.py", "# banana\n")
        script = self.copy_with_config(cfg)
        self.assertEqual(self.result(script=script)[1]["workaround_comments"]["status"], "pass")
        cfg["workaround_comments"]["words"].append("banana")
        script = self.copy_with_config(cfg)
        self.assertEqual(self.result(script=script)[1]["workaround_comments"]["status"], "fail")

    def test_other_language_ignored(self):
        self.write("a.rb", "# hack\n")
        _, out = self.result()
        self.assertEqual(out["workaround_comments"]["status"], "pass")


class TestDesignTwice(Case):
    def design(self, text):
        self.write(".refinery/design.md", text)

    def test_ac8_missing_na(self):
        _, out = self.result()
        self.assertEqual(out["design_twice_sections"]["status"], "na")
        self.assertTrue(out["design_twice_sections"]["reason"])

    def test_ac8_invalid_fails_with_lines(self):
        self.design("# Design\n\nnothing here\n")
        code, out = self.result()
        self.assertEqual(code, 1)
        d = out["design_twice_sections"]
        self.assertEqual(d["status"], "fail")
        self.assertTrue(d["evidence"])

    def test_ac8_valid_passes(self):
        self.design(GOOD_DESIGN.read_text())
        _, out = self.result()
        self.assertEqual(out["design_twice_sections"]["status"], "pass")


    def test_ac2_per_spec_design_checked(self):
        self.write(".refinery/27/design.md", GOOD_DESIGN.read_text())
        _, out = self.result()
        self.assertEqual(out["design_twice_sections"]["status"], "pass")
        self.write(".refinery/28/design.md", "# Design\n\nnothing here\n")
        _, out = self.result()
        d = out["design_twice_sections"]
        self.assertEqual(d["status"], "fail")
        self.assertTrue(all(e.startswith(".refinery/28/design.md: ") for e in d["evidence"]), d)


class TestPythonAst(Case):
    def status(self, cid):
        code, out = self.result()
        return out[cid]

    def test_docstring_pass_and_fail(self):
        self.write("a.py", '"""m."""\n\n\ndef f():\n    """d."""\n\n\nclass C:\n    """c."""\n\n    def m(self):\n        """m."""\n')
        self.assertEqual(self.status("docstring_coverage")["status"], "pass")
        self.write("b.py", "def g():\n    return 1\n")
        v = self.status("docstring_coverage")
        self.assertEqual(v["status"], "fail")
        self.assertEqual(v["evidence"], ["b.py:1"])

    def test_docstring_private_and_dunder_exempt(self):
        self.write("_p.py", "def _x():\n    return 1\n\n\nclass _K:\n    def m(self):\n        return 1\n")
        self.write("c.py", '"""m."""\n\n\nclass C:\n    """c."""\n\n    def __repr__(self):\n        return "c"\n')
        self.assertEqual(self.status("docstring_coverage")["status"], "pass")

    def test_docstring_only_added_headers(self):
        self.write("a.py", '"""m."""\n\n\ndef f():\n    return 1\n')
        self.commit("legacy")
        self.write("a.py", '"""m."""\n\n\ndef f():\n    return 2\n')
        self.assertEqual(self.status("docstring_coverage")["status"], "pass")

    def test_delete_only_and_rename(self):
        self.write("a.py", "def f():\n    return 1\n")
        self.commit("legacy")
        (self.root / "a.py").unlink()
        self.assertEqual(self.status("docstring_coverage")["status"], "pass")
        self.write("a.py", '"""m."""\n\n\ndef f():\n    """d."""\n    return 1\n')
        self.commit("restore")
        git(self.root, "mv", "a.py", "b.py")
        out = self.result()[1]
        for cid in ("docstring_coverage", "pass_through", "interface_ratio"):
            self.assertEqual(out[cid]["status"], "pass", cid)

    def test_pass_through(self):
        self.write("a.py", '"""m."""\n\n\ndef f(a, b):\n    """d."""\n    return g(a, b)\n')
        v = self.status("pass_through")
        self.assertEqual((v["status"], v["evidence"]), ("fail", ["a.py:4"]))

    def test_pass_through_method_and_pass(self):
        self.write("a.py", "class C:\n    def f(self, a):\n        return self.x.f(a)\n")
        self.assertEqual(self.status("pass_through")["status"], "fail")
        self.write("a.py", "class C:\n    def f(self, a):\n        return self.x.f(a + 1)\n\n"
                   "    def g(self, a):\n        y = a\n        return h(y)\n\n    def k(self):\n        return h()\n")
        self.assertEqual(self.status("pass_through")["status"], "pass")

    def test_interface_ratio_warns_never_fails(self):
        self.write("a.py", '"""m."""\n\n\ndef f(a, b, c, d, e, f):\n    """d."""\n    return 1\n')
        code, out = self.result()
        self.assertEqual(out["interface_ratio"]["status"], "warn")
        self.assertEqual(out["interface_ratio"]["evidence"], ["a.py:4"])
        self.assertEqual(code, 0)

    def test_interface_ratio_pass_and_config(self):
        src = '"""m."""\n\n\ndef f(a, b):\n    """d."""\n    return 1\n'
        self.write("a.py", src)
        self.assertEqual(self.status("interface_ratio")["status"], "pass")
        cfg = json.loads((DIR / "checks.config.json").read_text())
        cfg["interface_ratio"]["max_params"] = 1
        self.assertEqual(self.result(script=self.copy_with_config(cfg))[1]["interface_ratio"]["status"], "warn")

    def test_interface_ratio_too_wide(self):
        body = "".join(f"def f{i}():\n    \"\"\"d.\"\"\"\n    a = 1\n    b = 2\n    return a + b\n\n\n" for i in range(8))
        self.write("a.py", '"""m."""\n\n\n' + body)
        self.assertEqual(self.status("interface_ratio")["status"], "warn")

    def test_typescript_is_na(self):
        self.write("a.ts", "export function f(a: number) { return a }\n")
        out = self.result()[1]
        for cid in ("docstring_coverage", "pass_through", "interface_ratio"):
            self.assertEqual(out[cid]["status"], "na", cid)
            self.assertTrue(out[cid]["reason"])

    def test_syntax_error_skipped(self):
        self.write("a.py", "def (:\n")
        self.assertEqual(self.status("docstring_coverage")["status"], "pass")


class TestNewExceptions(Case):
    def status(self, name, text):
        self.write(name, text)
        # Exit code is not asserted: other checks (docstring_coverage) may fail
        # on these minimal fixtures. "Never fails" is covered by status == warn.
        return self.result()[1]["new_exceptions"]

    def test_ac7_py_raise_warns(self):
        v = self.status("a.py", "def f():\n    raise ValueError('x')\n")
        self.assertEqual(v["status"], "warn")
        self.assertEqual(v["evidence"], ["a.py:2"])

    def test_py_exception_class_warns(self):
        self.assertEqual(self.status("a.py", "class Boom(Exception):\n    pass\n")["status"], "warn")

    def test_py_pass(self):
        self.assertEqual(self.status("a.py", "def f():\n    return 1\n")["status"], "pass")

    def test_ac7_ts_throw_warns(self):
        v = self.status("a.ts", "export function f() {\n  throw new Error('x');\n}\n")
        self.assertEqual((v["status"], v["evidence"]), ("warn", ["a.ts:2"]))

    def test_ts_error_class_warns(self):
        self.assertEqual(self.status("a.ts", "class Boom extends Error {}\n")["status"], "warn")

    def test_ts_pass(self):
        self.assertEqual(self.status("a.ts", "export const f = () => 1;\n")["status"], "pass")

    def test_legacy_raise_ignored(self):
        self.write("a.py", "def f():\n    raise ValueError('x')\n")
        self.commit()
        self.write("a.py", "def f():\n    raise ValueError('x')\n\n\ndef g():\n    return 1\n")
        self.assertEqual(self.result()[1]["new_exceptions"]["status"], "pass")


class TestVagueNames(Case):
    def status(self, name, text, script=None):
        self.write(name, text)
        return self.result(script=script)[1]["vague_names"]

    def test_py_fail_variants(self):
        v = self.status("a.py", "def helper(x):\n    return x\n\n\ndef g(data):\n    tmp = 1\n    return tmp\n")
        self.assertEqual(v["status"], "fail")
        self.assertEqual(v["evidence"], ["a.py:1", "a.py:5", "a.py:6"])

    def test_py_pass(self):
        v = self.status("a.py", "def total(prices):\n    return sum(prices)\n")
        self.assertEqual(v["status"], "pass")

    def test_py_use_not_binding_passes(self):
        v = self.status("a.py", "def total(prices):\n    return prices.data\n")
        self.assertEqual(v["status"], "pass")

    def test_py_legacy_name_ignored(self):
        self.write("a.py", "tmp = 1\n")
        self.commit()
        self.write("a.py", "tmp = 1\nprice = 2\n")
        self.assertEqual(self.result()[1]["vague_names"]["status"], "pass")

    def test_py_syntax_error_does_not_crash(self):
        self.assertEqual(self.status("a.py", "def (:\n")["status"], "pass")

    def test_ts_fail(self):
        v = self.status("a.ts", "const data = 1;\nexport function helper() {}\nlet ok = 2;\n")
        self.assertEqual((v["status"], v["evidence"]), ("fail", ["a.ts:1", "a.ts:2"]))

    def test_ts_pass(self):
        self.assertEqual(self.status("a.ts", "const price = 1;\n")["status"], "pass")

    def test_ac6_deny_list_edit_flips_result(self):
        src = "def total(prices):\n    return sum(prices)\n"
        self.assertEqual(self.status("a.py", src)["status"], "pass")
        script = self.copy_with_config({"vague_names": {"deny": ["total"]}})
        self.assertEqual(self.result(script=script)[1]["vague_names"]["status"], "fail")
        script = self.copy_with_config({"vague_names": {"deny": []}})
        self.write("b.py", "tmp = 1\n")
        self.assertEqual(self.result(script=script)[1]["vague_names"]["status"], "pass")


class TestLinters(Case):
    """T4: ruff/eslint delegation, driven by fake binaries on PATH."""

    def shim(self, name, stdout, code=0, log=None):
        d = self.root.parent / "bin"
        d.mkdir(exist_ok=True)
        f = d / name
        count = f"open({str(log)!r}, 'a').write('x')\n" if log else ""
        f.write_text(f"#!{sys.executable}\nimport sys\n{count}sys.stdout.write({stdout!r})\nsys.exit({code})\n")
        f.chmod(0o755)

    def run_checks(self, base="HEAD", script=None):
        git(self.root, "add", "-A")
        env = dict(os.environ, PATH=str(self.root.parent / "bin") + os.pathsep + os.environ["PATH"])
        return subprocess.run([sys.executable, str(script or self.script), "--base", base],
                              cwd=self.root, capture_output=True, text=True, timeout=60, env=env)

    def ruff_out(self, *findings):
        return json.dumps([{"code": c, "filename": str(self.root / f), "location": {"row": r, "column": 1},
                            "message": "m"} for c, f, r in findings])

    def eslint_out(self, *findings):
        return json.dumps([{"filePath": str(self.root / f), "messages": [{"ruleId": rule, "line": r}]}
                           for rule, f, r in findings])

    def test_ac3_ruff_configured_maps_findings(self):
        self.write("pyproject.toml", "[tool.ruff]\nline-length = 100\n")
        self.write("a.py", "x = 1\ny = 2\n")
        self.shim("ruff", self.ruff_out(("ERA001", "a.py", 2)))
        code, out = self.result()
        self.assertEqual(out["commented_out_code"], {"status": "fail", "evidence": ["a.py:2"], "via": "ruff"})
        self.assertEqual(code, 1)

    def test_ac3_ruff_prefix_rule_and_clean_pass(self):
        self.write("ruff.toml", "")
        self.write("a.py", "x = 1\n")
        self.shim("ruff", self.ruff_out(("TRY003", "a.py", 1)))
        _, out = self.result()
        self.assertEqual(out["new_exceptions"]["status"], "warn")  # AC-7 cap still applies
        self.assertEqual(out["new_exceptions"]["via"], "ruff")
        self.assertEqual(out["layer_contracts"], {"status": "pass", "evidence": [], "via": "ruff"})

    def test_ac3_eslint_configured_maps_findings(self):
        self.write("eslint.config.js", "export default [];\n")
        self.write("a.ts", "const a = 1;\nconst b = 2;\n")
        self.shim("eslint", self.eslint_out(("id-denylist", "a.ts", 2)))
        _, out = self.result()
        self.assertEqual(out["vague_names"], {"status": "fail", "evidence": ["a.ts:2"], "via": "eslint"})

    def test_ac3_unconfigured_uses_builtin_or_na(self):
        self.write("a.py", "x = 1  # hack\n")
        self.shim("ruff", self.ruff_out(("ERA001", "a.py", 1)))  # on PATH, project has no ruff config
        _, out = self.result()
        self.assertEqual(out["workaround_comments"], {"status": "fail", "evidence": ["a.py:1"]})
        self.assertEqual(out["commented_out_code"]["status"], "na")
        self.assertTrue(out["commented_out_code"]["reason"])

    def test_ac3_crash_and_garbage_fall_back(self):
        self.write("ruff.toml", "")
        self.write("a.py", "x = 1  # hack\n")
        for stdout, code in (("", 2), ("not json", 0), ('{"a": 1}', 0)):
            self.shim("ruff", stdout, code)
            c, out = self.result()
            self.assertEqual(out["commented_out_code"]["status"], "na", stdout)
            self.assertEqual(out["workaround_comments"], {"status": "fail", "evidence": ["a.py:1"]})
            self.assertEqual(c, 1)

    def test_ac3_missing_binary_falls_back(self):
        self.write("ruff.toml", "")
        self.write("a.py", "x = 1\n")
        _, out = self.result()
        self.assertEqual(out["commented_out_code"]["status"], "na")

    def test_ac3_findings_off_added_lines_dropped(self):
        self.write("a.py", "old = 1\n")
        self.commit("legacy")
        self.write("a.py", "old = 1\nnew = 2\n")
        self.write("ruff.toml", "")
        self.shim("ruff", self.ruff_out(("ERA001", "a.py", 1), ("ERA001", "other.py", 1)))
        _, out = self.result()
        self.assertEqual(out["commented_out_code"]["status"], "pass")

    def test_ac4_linter_findings_still_need_no_url(self):
        self.write("ruff.toml", "")
        self.write("a.py", "# TODO https://github.com/o/r/issues/1\n# TODO later\n")
        self.shim("ruff", self.ruff_out(("TD003", "a.py", 1), ("FIX002", "a.py", 2)))
        _, out = self.result()
        self.assertEqual(out["workaround_comments"], {"status": "fail", "evidence": ["a.py:2"], "via": "ruff"})

    def test_ac3_linter_runs_once_per_tool(self):
        self.write("ruff.toml", "")
        self.write("a.py", "x = 1\n")
        log = self.root.parent / "calls"
        self.shim("ruff", "[]", log=log)
        self.result()
        self.assertEqual(log.read_text(), "x")


if __name__ == "__main__":
    unittest.main()

import json, re, unittest

import yaml

from support import SCORERS, ScorerCase

DESIGN = SCORERS / "design-review" / "rubric.yaml"
ON_DESIGN = ["--scorer", "design-review"]
PROMPT, SCORE = "refinery-design-rubric", "refinery_design_review_rubric"
CHECK_IDS = {  # id -> (checked_by, script)
    "module_depth.deep_modules": ("reviewer", "interface_ratio"),
    "module_depth.no_info_leakage": ("reviewer", "layer_contracts"),
    "module_depth.complexity_pulled_down": ("reviewer", None),
    "module_depth.no_overexposure": ("reviewer", None),
    "layering.no_pass_through": ("script", "pass_through"),
    "layering.no_private_reach": ("script", "layer_contracts"),
    "errors.errors_minimized": ("reviewer", "new_exceptions"),
    "naming_comments.public_docstrings": ("script", "docstring_coverage"),
    "naming_comments.no_vague_names": ("script", "vague_names"),
    "naming_comments.comments_add_info": ("reviewer", None),
    "naming_comments.no_workaround_comments": ("script", "workaround_comments"),
    "naming_comments.no_commented_out_code": ("script", "commented_out_code"),
    "naming_comments.easy_to_describe": ("reviewer", None),
    "strategic.strategic_change": ("reviewer", None),
}
SCRIPTED = [k for k, (by, _) in CHECK_IDS.items() if by == "script"]


def verdict(status="pass", omit=(), **overrides):
    checks = {k: {"status": status, "evidence": "judge"} for k in CHECK_IDS if k not in omit}
    for k, v in overrides.items():
        checks[k.replace("__", ".")] = v
    return json.dumps({"checks": checks})


class Content(unittest.TestCase):
    def test_ac9_axes_weights_checks_and_script_ids(self):
        r = yaml.safe_load(DESIGN.read_text())
        self.assertEqual(r["rubric_name"], "refinery_design_review_v1")
        self.assertEqual(r["pass_threshold"], 0.8)
        self.assertEqual([a["weight"] for a in r["axes"]], [0.30, 0.20, 0.15, 0.20, 0.15])
        got = {f"{a['dimension']}.{c['id']}": (c["checked_by"], c.get("script"))
               for a in r["axes"] for c in a["checks"]}
        self.assertEqual(got, CHECK_IDS)


class DesignCase(ScorerCase):
    def results(self, body):
        f = self.tmp / "results.json"
        f.write_text(body if isinstance(body, str) else json.dumps(body))
        return ["--results", str(f)]

    def design(self, *args, stdin=None):
        return self.run_scorer(*ON_DESIGN, *args, stdin=stdin)

    def score(self, stdin, results=None, *args):
        extra = [] if results is None else self.results(results)
        return self.design("score", *extra, *args, stdin=stdin)

    def recorded(self):
        """check id -> (value, comment) of the per-check scores sent to the stand-in."""
        return {b["name"].removeprefix(SCORE + "."): (b["value"], b["comment"])
                for p, b in self.langfuse.posts
                if p == "/api/public/scores" and b["name"].removeprefix(SCORE + ".") in CHECK_IDS}


class Scorer(DesignCase):
    def test_ac10_design_names_only(self):
        for cmd in ("rubric", "sync-rubric"):
            r = self.design(cmd)
            self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_scorer(*ON_DESIGN, "score", "--dataset", "refinery-design-cases", stdin=verdict())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["langfuse"]["dataset_run"], f"{PROMPT}-v1")

        [prompt] = self.langfuse.prompts
        self.assertEqual(prompt["name"], PROMPT)
        sha = prompt["config"]["rubric_sha"]
        self.assertIn(f"sha-{sha}", prompt["labels"])
        self.assertEqual(prompt["config"]["rubric"], yaml.safe_load(DESIGN.read_text()))
        self.assertEqual({k: v[0] for k, v in self.recorded().items()}, dict.fromkeys(CHECK_IDS, "pass"))
        names = [b["name"] for p, b in self.langfuse.posts if p == "/api/public/scores"]
        self.assertTrue(all(n == SCORE or n.startswith(SCORE + ".") for n in names), names)
        sent = json.dumps(self.langfuse.posts)
        for name in ("refinery-verifier", "refinery_verification", "Refinery verifier"):
            self.assertNotIn(name, sent)

    def test_ac10_verifier_prompt_env_is_ignored(self):
        r = self.run_scorer(*ON_DESIGN, "sync-rubric", env={"REFINERY_VERIFIER_PROMPT": "other"})
        self.assertEqual(json.loads(r.stdout)["name"], PROMPT, r.stderr)

    def test_ac10_default_scorer_is_the_verifier(self):
        r = self.run_scorer("sync-rubric")
        self.assertEqual(json.loads(r.stdout)["name"], "refinery-verifier-rubric", r.stderr)

    def test_ac10_design_fail_exits_1(self):
        r = self.score(verdict("fail"), None, "--dry-run")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(json.loads(r.stdout)["verdict"], "FAIL")


class Output(DesignCase):
    def test_score_lists_failed_checks_with_evidence(self):
        results = {"pass_through": {"status": "fail", "evidence": ["a.py:1"]}}
        v = verdict(omit=["layering.no_pass_through"],
                    strategic__strategic_change={"status": "fail", "evidence": "b.py:2 hack"})
        r = self.score(v, results, "--dry-run")
        self.assertEqual(json.loads(r.stdout)["failed"],
                         [{"check": "layering.no_pass_through", "evidence": "a.py:1"},
                          {"check": "strategic.strategic_change", "evidence": "b.py:2 hack"}], r.stderr)

    def test_non_object_check_entry_is_an_error_not_a_fail(self):
        for entry in ("pass", None, ["pass"]):
            with self.subTest(entry=entry):
                r = self.score(verdict(strategic__strategic_change=entry))
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn("strategic.strategic_change", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(self.langfuse.posts, [])

    def test_blank_evidence_on_a_fail_is_warned(self):
        for evidence, warned in (([""], True), ("  ", True), (None, True),
                                 ("a.py:1", False), (["a.py:1"], False)):
            with self.subTest(evidence=evidence):
                entry = {"status": "fail", "evidence": evidence}
                r = self.score(verdict(strategic__strategic_change=entry), None, "--dry-run")
                self.assertEqual(bool(json.loads(r.stdout)["warnings"]), warned, r.stdout)


class Results(DesignCase):
    def test_ac11_script_verdict_overrides_judge(self):
        results = {"pass_through": {"status": "fail", "evidence": ["a.py:1", "b.py:2"]},
                   "vague_names": {"status": "pass", "evidence": []},
                   "docstring_coverage": {"status": "na", "evidence": "no code"},
                   "workaround_comments": {"status": "fail", "evidence": "c.py:3"}}
        r = self.score(verdict(omit=["naming_comments.no_workaround_comments"],
                               layering__no_pass_through={"status": "pass", "evidence": "fine"},
                               naming_comments__no_vague_names={"status": "fail", "evidence": "x"}), results)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.recorded()
        self.assertEqual(got["layering.no_pass_through"], ("fail", "a.py:1; b.py:2"))
        self.assertEqual(got["naming_comments.no_vague_names"], ("pass", None))
        self.assertEqual(got["naming_comments.public_docstrings"], ("na", "no code"))
        self.assertEqual(got["naming_comments.no_workaround_comments"], ("fail", "c.py:3"))

    def test_ac12_warn_needs_judge_evidence(self):
        warn = {"pass_through": {"status": "warn", "evidence": ["a.py:1"]},
                "interface_ratio": {"status": "warn", "evidence": ["b.py:2"]}}
        for cid in ("layering.no_pass_through", "module_depth.deep_modules"):
            for entry in ({"status": "pass"}, {"status": "pass", "evidence": " "}, None):
                with self.subTest(cid=cid, entry=entry):
                    v = json.loads(verdict())
                    if entry:
                        v["checks"][cid] = entry
                    else:
                        del v["checks"][cid]
                    r = self.score(json.dumps(v), warn)
                    self.assertEqual(r.returncode, 2, r.stderr)
                    self.assertIn(cid, r.stderr)
        self.assertEqual(self.langfuse.posts, [])
        r = self.score(verdict(layering__no_pass_through={"status": "fail", "evidence": "a.py:1 forwards"}), warn)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.recorded()["layering.no_pass_through"], ("fail", "a.py:1 forwards"))

    def test_ac12_warn_evidence_must_be_a_non_blank_string(self):
        warn = {"pass_through": {"status": "warn", "evidence": ["a.py:1"]},
                "interface_ratio": {"status": "warn", "evidence": ["b.py:2"]}}
        for cid in ("layering.no_pass_through", "module_depth.deep_modules"):
            for evidence in ([""], ["  "], [None], {"file": ""}, True, ["a.py:1"]):
                with self.subTest(cid=cid, evidence=evidence):
                    v = json.loads(verdict())
                    v["checks"][cid] = {"status": "pass", "evidence": evidence}
                    r = self.score(json.dumps(v), warn)
                    self.assertEqual(r.returncode, 2, r.stdout)
                    self.assertIn(cid, r.stderr)
        self.assertEqual(self.langfuse.posts, [])

    def test_ac14_empty_results_path_is_an_error(self):
        for cmd in ("score", "rubric"):
            with self.subTest(cmd=cmd):
                r = self.design(cmd, "--results", "", stdin=verdict())
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn("results file: empty path", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(self.langfuse.posts, [])

    def test_ac13_reviewer_check_is_judged_and_shown_script_result(self):
        results = {"new_exceptions": {"status": "fail", "evidence": ["e.py:9 raise X"]}}
        r = self.design("rubric", *self.results(results))
        self.assertEqual(r.returncode, 0, r.stderr)
        line = next(l for l in r.stdout.splitlines() if l.startswith("- `errors.errors_minimized`"))
        self.assertIn("`new_exceptions`: fail", line)
        self.assertIn("e.py:9 raise X", r.stdout)
        self.assertIn('"errors.errors_minimized"', r.stdout)  # still in the example verdict
        r = self.score(verdict(), results)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.recorded()["errors.errors_minimized"], ("pass", "judge"))

    def test_ac11_rubric_does_not_ask_for_decided_checks(self):
        r = self.design("rubric", *self.results({"pass_through": {"status": "fail", "evidence": ["a.py:1"]},
                                                 "vague_names": {"status": "warn", "evidence": ["n.py:4"]}}))
        example = json.loads(r.stdout.split("```json")[1].split("```")[0])
        self.assertNotIn("layering.no_pass_through", example["checks"])
        self.assertIn("naming_comments.no_vague_names", example["checks"])
        self.assertIn("a.py:1", r.stdout)
        self.assertIn("n.py:4", r.stdout)

    def test_ac10_published_prompt_never_includes_results(self):
        results = {"pass_through": {"status": "fail", "evidence": ["secret.py:1"]}}
        r = self.score(verdict(), results)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("secret.py", self.langfuse.prompts[0]["prompt"])

    def test_ac14_without_entry_the_judge_grades(self):
        for results in (None, {}, {"unused_id": {"status": "fail", "evidence": []}}):
            with self.subTest(results=results):
                r = self.score(verdict(), results, "--dry-run")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(r.stdout)["overall"], 1.0)
                r = self.score(verdict(omit=SCRIPTED), results, "--dry-run")
                self.assertEqual(r.returncode, 2, r.stdout)

    def test_ac14_malformed_results_record_nothing(self):
        bad = ["not json", "[]", '"x"', {"pass_through": "fail"}, {"pass_through": {}},
               {"pass_through": {"status": "maybe"}}, {"pass_through": {"status": ["fail"]}},
               {"unused_id": {"status": "pass", "evidence": 3}},
               {"pass_through": {"status": "fail", "evidence": [1]}}]
        for body in bad:
            for cmd in (["score"], ["rubric"]):
                with self.subTest(body=body, cmd=cmd):
                    r = self.design(*cmd, *self.results(body), stdin=verdict())
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                    self.assertIn("results", r.stderr)
                    self.assertNotIn("Traceback", r.stderr)
        r = self.design("score", "--results", str(self.tmp / "missing.json"), stdin=verdict())
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(self.langfuse.posts, [])


if __name__ == "__main__":
    unittest.main()

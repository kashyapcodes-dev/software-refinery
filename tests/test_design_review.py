import json, re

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


class TestContent:
    def test_ac9_axes_weights_checks_and_script_ids(self):
        r = yaml.safe_load(DESIGN.read_text())
        assert r["rubric_name"] == "refinery_design_review_v1"
        assert r["pass_threshold"] == 0.8
        assert [a["weight"] for a in r["axes"]] == [0.30, 0.20, 0.15, 0.20, 0.15]
        got = {f"{a['dimension']}.{c['id']}": (c["checked_by"], c.get("script"))
               for a in r["axes"] for c in a["checks"]}
        assert got == CHECK_IDS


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


class TestScorer(DesignCase):
    def test_ac10_design_names_only(self):
        for cmd in ("rubric", "sync-rubric"):
            r = self.design(cmd)
            assert r.returncode == 0, r.stderr
        r = self.run_scorer(*ON_DESIGN, "score", "--dataset", "refinery-design-cases", stdin=verdict())
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout)["langfuse"]["dataset_run"] == f"{PROMPT}-v1"

        [prompt] = self.langfuse.prompts
        assert prompt["name"] == PROMPT
        sha = prompt["config"]["rubric_sha"]
        assert f"sha-{sha}" in prompt["labels"]
        assert prompt["config"]["rubric"] == yaml.safe_load(DESIGN.read_text())
        assert {k: v[0] for k, v in self.recorded().items()} == dict.fromkeys(CHECK_IDS, "pass")
        names = [b["name"] for p, b in self.langfuse.posts if p == "/api/public/scores"]
        assert all(n == SCORE or n.startswith(SCORE + ".") for n in names), names
        sent = json.dumps(self.langfuse.posts)
        for name in ("refinery-verifier", "refinery_verification", "Refinery verifier"):
            assert name not in sent

    def test_ac10_verifier_prompt_env_is_ignored(self):
        r = self.run_scorer(*ON_DESIGN, "sync-rubric", env={"REFINERY_VERIFIER_PROMPT": "other"})
        assert json.loads(r.stdout)["name"] == PROMPT, r.stderr

    def test_ac10_default_scorer_is_the_verifier(self):
        r = self.run_scorer("sync-rubric")
        assert json.loads(r.stdout)["name"] == "refinery-verifier-rubric", r.stderr

    def test_ac10_design_fail_exits_1(self):
        r = self.score(verdict("fail"), None, "--dry-run")
        assert r.returncode == 1, r.stderr
        assert json.loads(r.stdout)["verdict"] == "FAIL"


class TestOutput(DesignCase):
    def test_score_lists_failed_checks_with_evidence(self):
        results = {"pass_through": {"status": "fail", "evidence": ["a.py:1"]}}
        v = verdict(omit=["layering.no_pass_through"],
                    strategic__strategic_change={"status": "fail", "evidence": "b.py:2 hack"})
        r = self.score(v, results, "--dry-run")
        assert json.loads(r.stdout)["failed"] == [{"check": "layering.no_pass_through", "evidence": "a.py:1"},
                          {"check": "strategic.strategic_change", "evidence": "b.py:2 hack"}], r.stderr

    def test_non_object_check_entry_is_an_error_not_a_fail(self):
        for entry in ("pass", None, ["pass"]):
            r = self.score(verdict(strategic__strategic_change=entry))
            assert r.returncode == 2, (entry, r.stdout)
            assert "strategic.strategic_change" in r.stderr, entry
            assert "Traceback" not in r.stderr, entry
        assert self.langfuse.posts == []

    def test_blank_evidence_on_a_fail_is_warned(self):
        for evidence, warned in (([""], True), ("  ", True), (None, True),
                                 ("a.py:1", False), (["a.py:1"], False)):
            entry = {"status": "fail", "evidence": evidence}
            r = self.score(verdict(strategic__strategic_change=entry), None, "--dry-run")
            assert bool(json.loads(r.stdout)["warnings"]) == warned, (evidence, r.stdout)


class TestResults(DesignCase):
    def test_ac11_script_verdict_overrides_judge(self):
        results = {"pass_through": {"status": "fail", "evidence": ["a.py:1", "b.py:2"]},
                   "vague_names": {"status": "pass", "evidence": []},
                   "docstring_coverage": {"status": "na", "evidence": "no code"},
                   "workaround_comments": {"status": "fail", "evidence": "c.py:3"}}
        r = self.score(verdict(omit=["naming_comments.no_workaround_comments"],
                               layering__no_pass_through={"status": "pass", "evidence": "fine"},
                               naming_comments__no_vague_names={"status": "fail", "evidence": "x"}), results)
        assert r.returncode == 0, r.stderr
        got = self.recorded()
        assert got["layering.no_pass_through"] == ("fail", "a.py:1; b.py:2")
        assert got["naming_comments.no_vague_names"] == ("pass", None)
        assert got["naming_comments.public_docstrings"] == ("na", "no code")
        assert got["naming_comments.no_workaround_comments"] == ("fail", "c.py:3")

    def test_ac12_warn_needs_judge_evidence(self):
        warn = {"pass_through": {"status": "warn", "evidence": ["a.py:1"]},
                "interface_ratio": {"status": "warn", "evidence": ["b.py:2"]}}
        for cid in ("layering.no_pass_through", "module_depth.deep_modules"):
            for entry in ({"status": "pass"}, {"status": "pass", "evidence": " "}, None):
                v = json.loads(verdict())
                if entry:
                    v["checks"][cid] = entry
                else:
                    del v["checks"][cid]
                r = self.score(json.dumps(v), warn)
                assert r.returncode == 2, (cid, entry, r.stderr)
                assert cid in r.stderr, (cid, entry)
        assert self.langfuse.posts == []
        r = self.score(verdict(layering__no_pass_through={"status": "fail", "evidence": "a.py:1 forwards"}), warn)
        assert r.returncode == 0, r.stderr
        assert self.recorded()["layering.no_pass_through"] == ("fail", "a.py:1 forwards")

    def test_ac12_warn_evidence_must_be_a_non_blank_string(self):
        warn = {"pass_through": {"status": "warn", "evidence": ["a.py:1"]},
                "interface_ratio": {"status": "warn", "evidence": ["b.py:2"]}}
        for cid in ("layering.no_pass_through", "module_depth.deep_modules"):
            for evidence in ([""], ["  "], [None], {"file": ""}, True, ["a.py:1"]):
                v = json.loads(verdict())
                v["checks"][cid] = {"status": "pass", "evidence": evidence}
                r = self.score(json.dumps(v), warn)
                assert r.returncode == 2, (cid, evidence, r.stdout)
                assert cid in r.stderr, (cid, evidence)
        assert self.langfuse.posts == []

    def test_ac14_empty_results_path_is_an_error(self):
        for cmd in ("score", "rubric"):
            r = self.design(cmd, "--results", "", stdin=verdict())
            assert r.returncode == 2, (cmd, r.stdout)
            assert "results file: empty path" in r.stderr, cmd
            assert "Traceback" not in r.stderr, cmd
        assert self.langfuse.posts == []

    def test_ac13_reviewer_check_is_judged_and_shown_script_result(self):
        results = {"new_exceptions": {"status": "fail", "evidence": ["e.py:9 raise X"]}}
        r = self.design("rubric", *self.results(results))
        assert r.returncode == 0, r.stderr
        line = next(l for l in r.stdout.splitlines() if l.startswith("- `errors.errors_minimized`"))
        assert "`new_exceptions`: fail" in line
        assert "e.py:9 raise X" in r.stdout
        assert '"errors.errors_minimized"' in r.stdout  # still in the example verdict
        r = self.score(verdict(), results)
        assert r.returncode == 0, r.stderr
        assert self.recorded()["errors.errors_minimized"] == ("pass", "judge")

    def test_ac11_rubric_does_not_ask_for_decided_checks(self):
        r = self.design("rubric", *self.results({"pass_through": {"status": "fail", "evidence": ["a.py:1"]},
                                                 "vague_names": {"status": "warn", "evidence": ["n.py:4"]}}))
        example = json.loads(r.stdout.split("```json")[1].split("```")[0])
        assert "layering.no_pass_through" not in example["checks"]
        assert "naming_comments.no_vague_names" in example["checks"]
        assert "a.py:1" in r.stdout
        assert "n.py:4" in r.stdout

    def test_ac10_published_prompt_never_includes_results(self):
        results = {"pass_through": {"status": "fail", "evidence": ["secret.py:1"]}}
        r = self.score(verdict(), results)
        assert r.returncode == 0, r.stderr
        assert "secret.py" not in self.langfuse.prompts[0]["prompt"]

    def test_ac14_without_entry_the_judge_grades(self):
        for results in (None, {}, {"unused_id": {"status": "fail", "evidence": []}}):
            r = self.score(verdict(), results, "--dry-run")
            assert r.returncode == 0, (results, r.stderr)
            assert json.loads(r.stdout)["overall"] == 1.0, results
            r = self.score(verdict(omit=SCRIPTED), results, "--dry-run")
            assert r.returncode == 2, (results, r.stdout)

    def test_ac14_malformed_results_record_nothing(self):
        bad = ["not json", "[]", '"x"', {"pass_through": "fail"}, {"pass_through": {}},
               {"pass_through": {"status": "maybe"}}, {"pass_through": {"status": ["fail"]}},
               {"unused_id": {"status": "pass", "evidence": 3}},
               {"pass_through": {"status": "fail", "evidence": [1]}}]
        for body in bad:
            for cmd in (["score"], ["rubric"]):
                r = self.design(*cmd, *self.results(body), stdin=verdict())
                assert r.returncode == 2, (body, cmd, r.stdout + r.stderr)
                assert "results" in r.stderr, (body, cmd)
                assert "Traceback" not in r.stderr, (body, cmd)
        r = self.design("score", "--results", str(self.tmp / "missing.json"), stdin=verdict())
        assert r.returncode == 2, r.stderr
        assert self.langfuse.posts == []

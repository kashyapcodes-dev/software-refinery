"""Experiment files (`experiments/*.md`): required fields, status and verdict."""
import pytest
import yaml

from support import REPO

REQUIRED = ("hypothesis", "metric", "pass_threshold", "sample_size", "method",
            "evidence_type", "claim", "issue", "status")
KEYS = REQUIRED + ("verdict", "result", "evidence", "decision")
VERDICTS = ("pass", "fail", "inconclusive")
TEMPLATE = REPO / "skills" / "write-spec" / "templates" / "experiment.md"
FILES = sorted((REPO / "experiments").glob("*.md"))


def frontmatter(path):
    """Return the YAML mapping between the file's leading `---` lines, else raise ValueError."""
    parts = path.read_text().split("---\n", 2)
    if len(parts) < 3 or parts[0]:
        raise ValueError("no frontmatter")
    try:
        data = yaml.safe_load(parts[1])
    except yaml.YAMLError as e:
        raise ValueError(f"bad YAML: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("frontmatter is not a mapping")
    return data


def blank(value):
    return value is None or not str(value).strip()


def problems(path):
    """Return what is wrong with an experiment file, one message each, naming the file."""
    try:
        data = frontmatter(path)
    except ValueError as e:
        return [f"{path.name}: {e}"]
    found = [f"missing field {k}" for k in KEYS if k not in data]
    found += [f"empty field {k}" for k in REQUIRED if k in data and blank(data[k])]
    status = data.get("status")
    if status == "running":
        if not blank(data.get("verdict")):
            found.append("running experiment has a verdict")
    elif status == "concluded":
        if data.get("verdict") not in VERDICTS:
            found.append(f"verdict not one of {', '.join(VERDICTS)}")
        found += [f"concluded experiment has empty {k}" for k in ("result", "evidence")
                  if blank(data.get(k))]
    elif not blank(status):
        found.append("status not running or concluded")
    return [f"{path.name}: {p}" for p in found]


def test_ac12_there_is_an_experiment():
    assert FILES


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_ac12_experiment_file_is_complete(path):
    assert problems(path) == []


GOOD = dict.fromkeys(REQUIRED, "x") | {"status": "running", "verdict": None, "result": None,
                                       "evidence": None, "decision": None}
CONCLUDED = {"status": "concluded", "verdict": "fail", "result": "r", "evidence": "e"}


def write(tmp_path, text):
    path = tmp_path / "7.md"
    path.write_text(text)
    return path


def experiment(tmp_path, drop=None, **changes):
    data = {k: v for k, v in (GOOD | changes).items() if k != drop}
    return write(tmp_path, f"---\n{yaml.safe_dump(data)}---\nbody\n")


@pytest.mark.parametrize("changes", [{}, CONCLUDED])
def test_ac12_good_files_pass(tmp_path, changes):
    assert problems(experiment(tmp_path, **changes)) == []


@pytest.mark.parametrize("changes, message", [
    ({"drop": "metric"}, "missing field metric"),
    ({"claim": " "}, "empty field claim"),
    ({"status": "done"}, "status not running or concluded"),
    ({"verdict": "pass"}, "running experiment has a verdict"),
    (CONCLUDED | {"verdict": "maybe"}, "verdict not one of"),
    (CONCLUDED | {"verdict": None}, "verdict not one of"),
    (CONCLUDED | {"evidence": None}, "empty evidence"),
])
def test_ac12_bad_files_are_named(tmp_path, changes, message):
    [found] = problems(experiment(tmp_path, **changes))
    assert found.startswith("7.md: ") and message in found


@pytest.mark.parametrize("text", ["no frontmatter\n", "---\na: b: c\n---\n", "---\n- a\n---\n"])
def test_ac12_unreadable_frontmatter_is_a_problem(tmp_path, text):
    [found] = problems(write(tmp_path, text))
    assert found.startswith("7.md: ")


def test_ac1_template_has_exactly_the_fields_empty():
    assert frontmatter(TEMPLATE) == dict.fromkeys(KEYS)


def test_ac13_retrospective_25_record():
    path = REPO / "experiments" / "25.md"
    data, text = frontmatter(path), path.read_text()
    assert data["hypothesis"] == ("the two trims (tracker reads, test output) "
                                  "lower context per call in live runs")
    assert (data["status"], data["verdict"], data["decision"]) == ("concluded", "inconclusive", "keep")
    assert data["pass_threshold"] == data["sample_size"] == "not set"
    repo = "https://github.com/kashyapcodes-dev/software-refinery"
    assert data["issue"] == f"{repo}/issues/25"
    assert f"{repo}/pull/34" in text
    assert "retrospective" in text.lower() and "no pre-registration" in text.lower()


def test_ac14_25_evidence_is_labelled_proxy():
    data = frontmatter(REPO / "experiments" / "25.md")
    assert data["evidence_type"] == "offline proxy"
    for part in ("characters of one tool output", "not tokens", "task note", "5957 -> 4979",
                 "351 -> 31", "1158 -> 289", "pre-#24", "not a saving from the #25 diff"):
        assert part in data["evidence"]


def test_ac15_glossary_defines_experiment():
    assert "\n**Experiment** — " in (REPO / "GLOSSARY.md").read_text()

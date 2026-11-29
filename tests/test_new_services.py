from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.ai import choose_tool, explain
from app.configuration import validate_deployment
from app.imports import inspect_columns, read_rows
from app.performance import summarize, validate_policy, weighted_results
from app.reports import safe_cell


def test_status_and_custom_mapping():
    rows = read_rows("synthetic.csv", b"student,score,state,extra\nSYN,,absent,value\n",
                     {"register_number": "student", "mark": "score", "status": "state"})
    assert rows[0]["status"] == "absent"
    with pytest.raises(ValueError, match="formula"):
        read_rows("synthetic.csv", b"register_number,mark\nSYN,=1+1\n")
    detected = inspect_columns("synthetic.csv", b"Reg. No,Marks Obtained,Status\nSYN,,absent\n")
    assert detected["suggested"] == {"register_number": "reg. no", "mark": "marks obtained", "status": "status"}
    assert "mark" not in inspect_columns("synthetic.csv", b"register_number,mark,score\nSYN,1,2\n")["suggested"]


def test_coverage_and_policy_version_measures():
    rows = [SimpleNamespace(status="present", mark=Decimal(16)), SimpleNamespace(status="absent", mark=None)]
    neutral = summarize(rows, Decimal(20), 3, {})
    assert neutral["average_percentage"] == 80
    assert neutral["included_count"] == 1 and neutral["unrecorded_count"] == 1
    policy = validate_policy({"learner_minimums": [40, 75],
                              "status_treatment": {"absent": "zero", "missing": "exclude", "withheld": "exclude", "exempt": "exclude"}})
    agreed = summarize(rows, Decimal(20), 3, policy)
    assert agreed["average_percentage"] == 40
    assert agreed["learners"]["Fast Learner"] == agreed["learners"]["Slow Learner"] == 1
    with pytest.raises(ValueError, match="ascending"):
        validate_policy({"learner_minimums": [75, 40]})


def test_external_ai_payload_is_predefined(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER_ENABLED", "true")
    monkeypatch.setenv("AI_PROVIDER_URL", "https://example.test/chat")
    monkeypatch.setenv("AI_PROVIDER_MODEL", "test-model")
    monkeypatch.setenv("AI_PROVIDER_API_KEY", "test-placeholder")
    captured = {}

    def provider(_url, **kwargs):
        captured.update(kwargs["json"])
        return SimpleNamespace(status_code=200, json=lambda: {"choices": [{"message": {"content": "A synthetic explanation."}}]})

    monkeypatch.setattr("app.ai.requests.post", provider)
    question = "Compare private-input-marker"
    assert explain(choose_tool(question))["mode"] == "provider"
    assert "private-input-marker" not in str(captured)
    assert set(captured) == {"model", "messages"}


def test_weighted_outcome_requires_full_coverage_and_explicit_rounding():
    settings = validate_policy({
        "assessment_weights": {"A": 50, "B": 50}, "rounding_places": 0, "rounding_mode": "half_even",
        "pass_percentage": 76, "pass_basis": "rounded",
        "status_treatment": {"absent": "exclude", "missing": "exclude", "withheld": "exclude", "exempt": "exclude"},
    })
    datasets = {
        "A": ({"maximum": 100}, [SimpleNamespace(student_id=1, status="present", mark=Decimal(75)),
                                SimpleNamespace(student_id=2, status="present", mark=Decimal(100))]),
        "B": ({"maximum": 100}, [SimpleNamespace(student_id=1, status="present", mark=Decimal(76)),
                                SimpleNamespace(student_id=2, status="absent", mark=None)]),
    }
    assert weighted_results(datasets, settings) == [dict(student_id=1, weighted_percentage=Decimal(76), passed=True)]
    del settings["rounding_mode"]
    with pytest.raises(ValueError, match="rounding"):
        weighted_results(datasets, settings)


def test_deployment_fails_closed_and_spreadsheets_escape_formulas(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "")
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        validate_deployment()
    assert safe_cell("  =2+2") == "'  =2+2"
    assert safe_cell(30) == 30

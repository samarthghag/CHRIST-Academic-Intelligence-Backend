from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from app import create_app


class Result:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def one(self):
        return self.rows[0]

    def one_or_none(self):
        return self.rows[0] if self.rows else None


class DashboardConnection:
    def __init__(self):
        self.offering_ids = []
        self.mentor_ids = []
        self.department_ids = []
        self.audit_filters = []

    def execute(self, query, params=None):
        params = params or {}
        statement = str(query)
        if "SELECT a.id AS assessment_id" in statement:
            self.offering_ids.append(params["ids"])
            return Result([
                dict(assessment_id=1, offering_id=10, name="Synthetic CIA", version_id=21,
                     maximum=40, version_number=1, enrolled_count=20, recorded_count=12),
                dict(assessment_id=2, offering_id=10, name="Synthetic ESE", version_id=None,
                     maximum=60, version_number=None, enrolled_count=None, recorded_count=0),
            ])
        if "FROM marks_version_rows" in statement and "ANY(:versions)" in statement:
            marks = [30] * 6 + [20] * 4 + [10] * 2
            return Result([SimpleNamespace(version_id=21, status="present", mark=mark) for mark in marks])
        if "FROM academic_policy_versions" in statement:
            return Result([dict(id=12, settings={"learner_minimums": ["40", "75"]})])
        if "FROM departments" in statement:
            return Result([dict(id=3, name="Synthetic department")])
        if "FROM course_enrolments" in statement:
            self.offering_ids.append(params["ids"])
            return Result([dict(students=18, enrolments=20)])
        if "FROM marks_import_batches" in statement and "GROUP BY state" in statement:
            self.offering_ids.append(params["ids"])
            return Result([dict(state="validated", count=2), dict(state="rejected", count=1),
                           dict(state="published", count=3)])
        if "FROM marks_import_batches b" in statement:
            self.offering_ids.append(params["ids"])
            return Result([dict(action="marks_import.validated", entity_type="Synthetic CIA",
                                created_at="2026-01-01T00:00:00+00:00")])
        if "FROM mentoring_assignments" in statement:
            self.mentor_ids.append(params.get("mentor"))
            self.department_ids.append(params["departments"])
            return Result([dict(active_mentees=4, followups_due=1)])
        if "FROM audit_logs" in statement:
            self.audit_filters.append(params.get("department"))
            return Result([dict(action="marks.publish", entity_type="assessment",
                                created_at="2026-01-01T00:00:00+00:00")])
        if "SELECT (SELECT COUNT(*) FROM students" in statement:
            return Result([dict(students=25, faculty=3, programmes=1, subjects=2, validated_imports=2)])
        raise AssertionError(f"Unexpected dashboard query: {statement}")


class DashboardEngine:
    def __init__(self, connection):
        self.connection = connection

    def begin(self):
        return nullcontext(self.connection)


@pytest.mark.parametrize(("role", "user_id", "department_id"), [
    ("faculty", 7, 3),
    ("hod", 8, 3),
    ("admin", 1, None),
])
def test_dashboard_metrics_use_authorized_offerings_and_mentoring_scope(monkeypatch, role, user_id, department_id):
    connection = DashboardConnection()
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", "synthetic")
    monkeypatch.setattr("app.auth.authenticate", lambda _token: dict(
        id=user_id, role=role, department_id=department_id,
    ))
    monkeypatch.setattr("app.api.database", lambda _url: DashboardEngine(connection))
    monkeypatch.setattr("app.performance.list_offerings", lambda _db, _user: [
        {"id": 10, "department_id": 3, "academic_year": "Synthetic year", "subject": "Synthetic subject",
         "code": "SYN", "programme": "Synthetic programme", "semester": "Synthetic semester", "section": "Synthetic section"},
    ])
    app = create_app()
    app.testing = True

    response = app.test_client().get("/api/dashboard", headers={"Authorization": "Bearer synthetic"})

    assert response.status_code == 200
    data = response.get_json()
    assert data["totals"]["rostered_students"] == 18
    assert data["totals"]["course_enrolments"] == 20
    assert data["totals"]["active_mentees"] == 4
    assert data["totals"]["followups_due"] == 1
    assert data["coverage"] == {
        "published_records": 12,
        "published_roster": 20,
        "unpublished_assessments": 1,
    }
    assert data["imports"] == {"validated": 2, "rejected": 1, "published": 3}
    assert data["academic_years"] == [{
        "academic_year": "Synthetic year", "offerings": 1, "assessments": 2, "published": 1,
    }]
    performance = data["assessment_performance"]
    assert len(performance) == 2
    assert performance[0]["version_id"] == 21
    assert performance[0]["policy_version_id"] == 12
    assert performance[0]["learners"] == {
        "Slow Learner": 2, "Average Learner": 4, "Fast Learner": 6,
    }
    assert performance[1]["version_id"] is None
    assert performance[1]["learners"] is None
    aggregates = data["aggregate_performance"]
    if role == "admin":
        assert len(aggregates) == 1
        assert aggregates[0]["level"] == "department"
        assert aggregates[0]["group"] == "Synthetic department"
        assert aggregates[0]["assessment_count"] == 1
        assert float(aggregates[0]["average_percentage"]) == pytest.approx(58.3333333333)
    elif role == "hod":
        assert {item["level"] for item in aggregates} == {"programme", "semester", "section", "subject"}
        assert next(item for item in aggregates if item["level"] == "semester")["group"] == \
            "Synthetic programme / Synthetic semester"
    else:
        assert aggregates == []
    assert connection.offering_ids == [[10]] * (4 if role == "faculty" else 3)
    assert connection.department_ids == [[3]]
    assert connection.mentor_ids == ([user_id] if role == "faculty" else [None])
    assert data["recent_activity"][0]["created_at"] == "2026-01-01T00:00:00+00:00"
    if role == "faculty":
        assert data["recent_activity"][0]["entity_type"] == "Synthetic CIA"
        assert connection.audit_filters == []
    else:
        assert data["recent_activity"][0]["action"] == "marks.publish"
        assert connection.audit_filters == ([None] if role == "admin" else [3])
    if role == "admin":
        assert data["totals"]["students"] == 25

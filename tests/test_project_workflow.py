import csv
import io
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import psycopg
from openpyxl import load_workbook
from psycopg import sql
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app import create_app


@pytest.fixture
def database(monkeypatch):
    url = os.environ.get("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Set TEST_POSTGRES_URL to a disposable synthetic database")
    schema = f"christ_test_{uuid4().hex}"
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            migrations = Path(__file__).resolve().parents[1] / "database" / "migrations"
            for migration in sorted(migrations.glob("*.sql")):
                conn.execute(migration.read_text(encoding="utf-8"), prepare=False)
            engine = create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1),
                                   connect_args={"options": f"-c search_path={schema}"}, hide_parameters=True)
            monkeypatch.setenv("DATABASE_URL", "fixture")
            monkeypatch.setenv("MARKS_PUBLICATION_MODE", "faculty")
            monkeypatch.setenv("AI_PROVIDER_ENABLED", "false")
            monkeypatch.setenv("APP_ENV", "development")
            monkeypatch.setattr("app.database", lambda _: engine)
            monkeypatch.setattr("app.api.database", lambda _: engine)
            try:
                yield engine
            finally:
                engine.dispose()
        finally:
            conn.execute("ROLLBACK")
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture
def project(database, monkeypatch):
    with database.begin() as client:
        client.execute(text("""INSERT INTO departments (name) VALUES ('Synthetic'), ('Other');
          INSERT INTO user_profiles (email) VALUES ('admin@example.test'), ('faculty@example.test'),
              ('hod@example.test'), ('other@example.test'), ('unallocated@example.test');
          INSERT INTO user_role_assignments (user_id,role,department_id) VALUES
              (1,'admin',NULL),(2,'faculty',1),(3,'hod',1),(4,'hod',2),(5,'faculty',1);"""))
    identities = {"admin": (1, "admin", None), "faculty": (2, "faculty", 1), "hod": (3, "hod", 1),
                  "other": (4, "hod", 2), "unallocated": (5, "faculty", 1)}

    def authenticate(token):
        from app.auth import AccessDenied
        if token not in identities:
            raise AccessDenied()
        actor, role, department = identities[token]
        return dict(id=actor, role=role, department_id=department)

    monkeypatch.setattr("app.auth.authenticate", authenticate)
    app = create_app()
    app.testing = True

    def call(method, path, identity="admin", **kwargs):
        with app.test_client() as client:
            return client.open(f"/api{path}", method=method, headers={"Authorization": f"Bearer {identity}"}, **kwargs)

    for entity, values in [
        ("programmes", dict(department_id=1, name="Synthetic programme")),
        ("academic_years", dict(name="Synthetic year", starts_on="2025-01-01", ends_on="2025-12-31")),
        ("semesters", dict(programme_id=1, name="Synthetic semester")),
        ("sections", dict(semester_id=1, name="Synthetic section")),
        ("subjects", dict(department_id=1, code="SYN", name="Synthetic subject")),
        ("students", dict(department_id=1, register_number="SYN-01", name="Synthetic learner")),
        ("course_offerings", dict(subject_id=1, section_id=1, academic_year_id=1)),
        ("assessments", dict(offering_id=1, name="Synthetic assessment A", maximum="40")),
        ("assessments", dict(offering_id=1, name="Synthetic assessment B", maximum="20")),
    ]:
        assert call("POST", f"/academic/{entity}", json=values).status_code == 201, entity
    assert call("PUT", "/offerings/1/enrolments", json={"student_id": 1}).status_code == 200
    assert call("PUT", "/offerings/1/allocations", "hod", json={"user_id": 2}).status_code == 200
    return call


def upload(call, mark, assessment=1, identity="faculty"):
    return call("POST", f"/offerings/1/assessments/{assessment}/imports", identity,
                data={"file": (io.BytesIO(f"register_number,mark\nSYN-01,{mark}\n".encode()), "synthetic.csv")})


def test_publication_and_correction_are_atomic(database, project):
    base = "/offerings/1/assessments/1"
    assert project("GET", "/dashboard", "unauthorized").status_code == 401
    assert project("GET", "/dashboard", "faculty").json["totals"]["offerings"] == 1
    assert project("GET", "/dashboard", "other").json["totals"]["offerings"] == 0
    assert project("GET", "/offerings/1/eligible-faculty", "hod").status_code == 200
    assert project("GET", "/offerings/1/eligible-faculty", "faculty").status_code == 403
    assert project("GET", "/users", "hod").status_code == 403
    assert len(project("GET", "/academic/programmes", "hod").json["items"]) == 1
    assert project("GET", "/academic/programmes", "other").json["items"] == []
    assert project("GET", "/academic/students", "hod").status_code == 403
    assert project("PATCH", "/users/1", json={"active": False, "role": "faculty", "department_id": 1}).status_code == 400
    assert upload(project, 10, identity="hod").status_code == 403
    assert upload(project, 10, identity="unallocated").status_code == 403
    bad = upload(project, 41).json
    assert not bad["valid"] and project("GET", f"{base}/imports/{bad['id']}/errors", "faculty").json["items"]
    wrong = project("POST", f"{base}/imports/{bad['id']}/publish", "faculty", json={})
    assert wrong.status_code == 400
    batches = [upload(project, mark).json["id"] for mark in (20, 22)]
    barrier = Barrier(2)

    def publish(batch):
        barrier.wait(timeout=20)
        return project("POST", f"{base}/imports/{batch}/publish", "faculty", json={})

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(publish, batches))
    assert sorted(result.status_code for result in results) == [201, 409]
    first_index = next(i for i, result in enumerate(results) if result.status_code == 201)
    first = results[first_index].json["id"]
    assert project("POST", f"{base}/imports/{batches[first_index]}/publish", "faculty", json={}).json["id"] == first
    correction = upload(project, 30).json["id"]
    assert project("POST", f"{base}/imports/{correction}/publish", "hod", json={"reason": "Synthetic correction"}).status_code == 403
    assert project("POST", f"{base}/imports/{correction}/publish", "faculty", json={}).status_code == 400
    assert project("POST", f"{base}/imports/{correction}/publish", "faculty", json={"reason": "Synthetic correction"}).status_code == 201
    versions = project("GET", f"{base}/versions", "hod").json["items"]
    assert versions[0]["previous_version_id"] == versions[1]["id"] == first
    assert versions[0]["changed_count"] == 1
    changes = project("GET", f"{base}/versions/{versions[0]['id']}/changes", "hod")
    assert changes.status_code == 200 and len(changes.json["items"]) == 1
    assert project("GET", f"{base}/analytics", "unallocated").status_code == 403
    with pytest.raises(DBAPIError), database.begin() as client:
        client.execute(text("UPDATE marks_version_rows SET mark=0"))
    with pytest.raises(DBAPIError), database.begin() as client:
        client.execute(text("INSERT INTO marks_version_rows VALUES (:version,1,1,1,'present',0)"), {"version": first})
    assert project("GET", f"{base}/analytics?version_id={first}", "faculty").json["source"]["id"] == first


def test_staff_journey_reports_mentoring_and_ai(database, project):
    batch = upload(project, 30).json["id"]
    assert project("POST", f"/offerings/1/assessments/1/imports/{batch}/publish", "faculty", json={}).status_code == 201
    available_assessments = project("GET", "/offerings/1/assessments", "faculty").json["items"]
    assert next(item for item in available_assessments if item["id"] == 1)["latest_version_id"] is not None
    assert next(item for item in available_assessments if item["id"] == 2)["latest_version_id"] is None
    unconfigured = project("POST", "/reports/learner-classification", "faculty", json={
        "format": "csv", "offering_id": 1, "assessment_id": 1,
        "version_id": next(item for item in available_assessments if item["id"] == 1)["latest_version_id"],
    })
    assert unconfigured.status_code == 200
    assert "Not configured" in unconfigured.data.decode("utf-8-sig")
    policy = project("POST", "/departments/1/policies", json={"learner_minimums": [40, 75]}).json["id"]
    analytics = project("GET", "/offerings/1/assessments/1/analytics", "faculty").json
    assert analytics["policy_version_id"] == policy
    assert analytics["measures"]["learners"]["Fast Learner"] == 1
    dashboard = project("GET", "/dashboard", "faculty").json
    assessment = next(item for item in dashboard["assessment_performance"]
                      if item["assessment"] == "Synthetic assessment A")
    assert assessment["version_id"] == analytics["source"]["id"]
    assert assessment["policy_version_id"] == policy
    assert assessment["learners"]["Fast Learner"] == 1
    assert assessment["recorded_count"] == assessment["roster_count"] == 1
    source = analytics["source"]["id"]
    classification = project("POST", "/reports/learner-classification", "faculty", json={
        "format": "xlsx", "offering_id": 1, "assessment_id": 1,
        "version_id": source, "policy_id": policy,
    })
    assert classification.status_code == 200
    classification_sheet = load_workbook(io.BytesIO(classification.data))["Results"]
    assert classification_sheet.max_row == 2
    assert [classification_sheet.cell(1, column).value for column in range(1, 8)] == [
        "Register number", "Student", "Status", "Mark", "Maximum", "Percentage (%)", "Classification",
    ]
    assert [classification_sheet.cell(2, column).value for column in range(2, 8)] == [
        "Synthetic learner", "present", 30, 40, 75, "Fast Learner",
    ]
    assert project("POST", "/reports/learner-classification", "other", json={
        "format": "pdf", "offering_id": 1, "assessment_id": 1, "version_id": source, "policy_id": policy,
    }).status_code == 403
    assert len(project("GET", "/analytics/overview", "hod").json["items"]) == 1
    assert project("GET", "/analytics/overview", "other").json["items"] == []
    results = project("GET", "/offerings/1/assessments/1/results", "faculty")
    assert results.status_code == 200 and results.json["items"][0]["rank"] == 1
    selection = dict(offering_id=1, assessments=[{"assessment_id": 1}])
    for format, marker in [("pdf", b"%PDF-"), ("xlsx", b"PK"), ("csv", b"\xef\xbb\xbf")]:
        report = project("POST", "/reports/performance", "faculty", json=dict(selection, format=format))
        assert report.status_code == 200 and report.data.startswith(marker)
        if format == "csv":
            report_rows = list(csv.reader(io.StringIO(report.data.decode("utf-8-sig"))))
            assert report_rows[-2][-4:] == [
                "Learner thresholds configured", "Slow learners", "Average learners", "Fast learners",
            ]
            assert report_rows[-1][-4:] == ["True", "0", "0", "1"]
        if format == "xlsx":
            workbook = load_workbook(io.BytesIO(report.data))
            assert len(workbook["Results"]._charts) == 1
            assert list(workbook["Performance chart"].values) == [
                ("Assessment", "Average (%)"), ("Synthetic assessment A", 75),
            ]
    assert project("POST", "/reports/performance", "other", json=dict(selection, format="pdf")).status_code == 403
    scoped = dict(format="xlsx", datasets=[dict(offering_id=1, assessment_id=1, version_id=source, policy_id=policy)])
    scoped_report = project("POST", "/reports/scoped-performance", "hod", json=scoped)
    assert scoped_report.status_code == 200
    assert len(load_workbook(io.BytesIO(scoped_report.data))["Results"]._charts) == 1
    assert project("POST", "/reports/scoped-performance", "other", json=scoped).status_code == 403
    grouped = project("POST", "/reports/grouped-performance", "hod", json={
        "format": "xlsx", "group_by": "subject", "datasets": scoped["datasets"],
    })
    assert grouped.status_code == 200
    grouped_workbook = load_workbook(io.BytesIO(grouped.data))
    assert grouped_workbook["Results"]["A2"].value == "SYN / Synthetic subject"
    assert len(grouped_workbook["Results"]._charts) == 1
    assert project("POST", "/reports/grouped-performance", "faculty", json={
        "format": "pdf", "group_by": "department", "datasets": scoped["datasets"],
    }).status_code == 403
    assert project("POST", "/reports/grouped-performance", "other", json={
        "format": "pdf", "group_by": "subject", "datasets": scoped["datasets"],
    }).status_code == 403
    third_assessment = project("POST", "/academic/assessments", json={
        "offering_id": 1, "name": "Synthetic assessment C", "maximum": "20",
    })
    assert third_assessment.status_code == 201
    individual = dict(format="pdf", offering_id=1, student_id=1, assessments=[dict(assessment_id=1, version_id=source)])
    assert project("POST", "/reports/student", "faculty", json=individual).status_code == 200
    individual_xlsx = project("POST", "/reports/student", "faculty", json=dict(individual, format="xlsx"))
    assert individual_xlsx.status_code == 200
    assert len(load_workbook(io.BytesIO(individual_xlsx.data))["Results"]._charts) == 1
    assert project("POST", "/reports/student", "unallocated", json=individual).status_code == 403
    assignment = project("POST", "/mentoring/assignments", json={"student_id": 1, "mentor_id": 2}).json["id"]
    history = f"/mentoring/assignments/{assignment}/records"
    plans = f"/mentoring/assignments/{assignment}/plans"
    assert project("GET", history, "unallocated").status_code == 403
    plan_fields = dict(goal="Synthetic goal", steps="Synthetic steps", target_date="2025-01-31")
    assert project("POST", plans, "hod", json=plan_fields).status_code == 403
    plan = project("POST", plans, "faculty", json=plan_fields).json["id"]
    note = dict(meeting_date="2025-01-01", review_date="2025-01-15", status="monitoring",
                concern="Synthetic", notes="Synthetic", recommendation="Synthetic", plan_id=plan)
    assert project("POST", history, "faculty", json=note).status_code == 201
    assert project("POST", history, "hod", json=note).status_code == 403
    assert project("GET", history, "hod").status_code == 200
    assert project("GET", plans, "hod").json["items"][0]["status"] == "monitoring"
    remedial = project("POST", "/reports/remedial-monitoring", "faculty", json={"format": "xlsx"})
    assert remedial.status_code == 200
    remedial_sheet = load_workbook(io.BytesIO(remedial.data))["Results"]
    assert remedial_sheet.max_row == 2
    assert remedial_sheet["B2"].value == "Synthetic learner"
    assert remedial_sheet["E2"].value == "monitoring"
    assert remedial_sheet["H2"].value == "Overdue"
    assert remedial_sheet["I2"].value == "Synthetic goal"
    assert remedial_sheet["K2"].value == "monitoring"
    unallocated_remedial = project("POST", "/reports/remedial-monitoring", "unallocated", json={"format": "csv"})
    assert unallocated_remedial.status_code == 200
    assert "Synthetic learner" not in unallocated_remedial.data.decode("utf-8-sig")
    other_department_remedial = project("POST", "/reports/remedial-monitoring", "other", json={"format": "pdf"})
    assert other_department_remedial.status_code == 200
    assert b"Synthetic learner" not in other_department_remedial.data
    thread = project("POST", "/ai/threads", "faculty", json={"offering_id": 1, "title": "Synthetic thread"}).json["id"]
    path = f"/ai/threads/{thread}"
    assert project("GET", path, "hod").status_code == 404
    first = project("POST", f"{path}/runs", "faculty", json={"question": "Show the summary", "assessment_ids": [1]}).json
    follow = project("POST", f"{path}/runs", "faculty", json={"question": "Explain more", "parent_id": first["id"]})
    assert follow.status_code == 201 and first["explanation"]["mode"] == "local"
    assert project("GET", path, "faculty").json["items"][0]["parent_id"] == first["id"]
    second_batch = upload(project, 10, assessment=2).json["id"]
    assert project("POST", f"/offerings/1/assessments/2/imports/{second_batch}/publish", "faculty", json={}).status_code == 201
    movement = project("POST", f"{path}/runs", "faculty", json={"question": "Which students declined?", "assessment_ids": [1, 2]})
    assert movement.status_code == 201 and len(movement.json["movement"]) == 1
    third_batch = upload(project, 12, assessment=third_assessment.json["id"]).json["id"]
    assert project("POST", f"/offerings/1/assessments/{third_assessment.json['id']}/imports/{third_batch}/publish",
                   "faculty", json={}).status_code == 201
    trend_datasets = [
        {"assessment_id": 1, "version_id": source},
        {"assessment_id": 2},
        {"assessment_id": third_assessment.json["id"]},
    ]
    trend = project("POST", "/offerings/1/longitudinal", "faculty", json={"datasets": trend_datasets})
    assert trend.status_code == 200
    assert trend.json["included_count"] == 1
    assert trend.json["items"][0]["percentages"] == ["75", "50", "60"]
    assert trend.json["items"][0]["changes"] == [None, "-25", "10"]
    assert len(trend.json["sources"]) == 3
    assert all(item["policy_version_id"] == policy for item in trend.json["sources"])
    assert trend.json["sources"][0]["coverage_percentage"] == "100"
    assert project("POST", "/offerings/1/longitudinal", "faculty",
                   json={"datasets": trend_datasets[:2]}).status_code == 400
    assert project("POST", "/offerings/1/longitudinal", "faculty",
                   json={"datasets": [trend_datasets[0], trend_datasets[1], trend_datasets[1]]}).status_code == 400
    assert project("POST", "/offerings/1/longitudinal", "unallocated",
                   json={"datasets": trend_datasets}).status_code == 403
    assert {item["action"] for item in project("GET", "/audit", "hod").json["items"]} >= {
        "report.performance.export", "report.grouped-performance.export",
        "mentoring.followup", "marks.publish", "ai.analysis.run",
    }


def test_reviewed_publication_keeps_hod_and_publisher_separate(project, monkeypatch):
    monkeypatch.setenv("MARKS_PUBLICATION_MODE", "reviewed")
    batch = upload(project, 32).json["id"]
    review = f"/marks-review/offerings/1/assessments/1/batches/{batch}"
    publish = f"/offerings/1/assessments/1/imports/{batch}/publish"
    assert project("POST", publish, "admin", json={}).status_code == 400
    assert project("GET", "/marks-review", "hod").json["items"][0]["id"] == batch
    assert project("GET", "/marks-review", "other").json["items"] == []
    assert project("GET", review, "hod").status_code == 200
    decision = {"decision": "approve", "reason": "Synthetic review"}
    assert project("POST", review, "admin", json=decision).status_code == 403
    assert project("POST", review, "other", json=decision).status_code == 403
    assert project("POST", review, "hod", json=decision).status_code == 201
    assert project("POST", publish, "hod", json={}).status_code == 403
    assert project("POST", publish, "faculty", json={}).status_code == 403
    assert project("POST", publish, "admin", json={}).status_code == 201


def test_saved_draft_is_revalidated_before_publication(project):
    base = "/offerings/1/assessments/1"
    response = project("POST", f"{base}/imports", "faculty",
                       data={"stage": "draft", "file": (io.BytesIO(b"register_number,mark\nSYN-01,20\n"), "synthetic.csv")})
    assert response.status_code == 201 and response.json["state"] == "draft"
    batch_id = response.json["id"]
    assert project("GET", f"{base}/imports", "faculty").json["items"][0]["can_validate"]
    assert project("POST", f"{base}/imports/{batch_id}/publish", "faculty", json={}).status_code == 400
    assert project("POST", f"{base}/imports/{batch_id}/validate", "faculty").json["state"] == "validated"
    assert project("POST", f"{base}/imports/{batch_id}/publish", "faculty", json={}).status_code == 201


def test_clerk_invitation_is_explicit_and_idempotent(project, monkeypatch):
    monkeypatch.setenv("CLERK_INVITATIONS_ENABLED", "true")
    monkeypatch.setenv("CLERK_SECRET_KEY", "test-placeholder")
    sent = []

    def invite(_url, **kwargs):
        sent.append(kwargs["json"]["notify"])
        return SimpleNamespace(status_code=201)

    monkeypatch.setattr("app.administration.requests.post", invite)
    assert project("POST", "/users/2/invite", "hod").status_code == 403
    assert project("POST", "/users/2/invite", "admin").status_code == 201
    assert project("POST", "/users/2/invite", "admin").status_code == 200
    assert sent == [True]
    assert any(item["action"] == "account.invite" for item in project("GET", "/audit", "admin").json["items"])


def test_saved_analysis_is_hidden_when_any_source_leaves_scope(project):
    thread = project("POST", "/ai/threads", "faculty", json={"offering_id": 1, "title": "Scope check"}).json["id"]
    first_batch = upload(project, 20).json["id"]
    assert project("POST", f"/offerings/1/assessments/1/imports/{first_batch}/publish", "faculty", json={}).status_code == 201
    assert project("POST", "/academic/sections", json={"semester_id": 1, "name": "Synthetic section B"}).status_code == 201
    assert project("POST", "/academic/course_offerings", json={"section_id": 2, "subject_id": 1, "academic_year_id": 1}).status_code == 201
    assert project("POST", "/academic/assessments", json={"offering_id": 2, "name": "Synthetic assessment A", "maximum": "40"}).status_code == 201
    assert project("PUT", "/offerings/2/enrolments", json={"student_id": 1}).status_code == 200
    assert project("PUT", "/offerings/2/allocations", json={"user_id": 2}).status_code == 200
    response = project("POST", "/offerings/2/assessments/3/imports", "faculty",
                       data={"file": (io.BytesIO(b"register_number,mark\nSYN-01,19\n"), "synthetic.csv")})
    second_batch = response.json["id"]
    assert project("POST", f"/offerings/2/assessments/3/imports/{second_batch}/publish", "faculty", json={}).status_code == 201
    path = f"/ai/threads/{thread}"
    run = project("POST", f"{path}/runs", "faculty", json={"question": "Show the average", "all_offerings": True, "assessment_ids": [1]})
    assert run.status_code == 201 and len(run.json["datasets"]) == 2
    assert project("DELETE", "/offerings/2/allocations", json={"user_id": 2}).status_code == 200
    assert project("GET", path, "faculty").json["items"] == []
    assert project("POST", f"{path}/runs", "faculty", json={"question": "Explain more", "parent_id": run.json["id"]}).status_code == 404


def test_archival_enforces_private_bucket_and_scoped_download(project, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    batch = upload(project, 20).json["id"]
    base = f"/offerings/1/assessments/1/imports/{batch}"
    assert project("POST", f"{base}/publish", "faculty", json={}).status_code == 400
    stored = {}
    is_public = True

    class RemoteObject:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def json(self):
            return {"public": is_public}

    def remote(method, path, *, bucket_info=False, **kwargs):
        response = RemoteObject()
        if not bucket_info and method == "POST":
            stored[path] = bytes(kwargs["data"])
        elif not bucket_info:
            response.raw = SimpleNamespace(read=lambda size, **_kwargs: stored[path][:size])
        return response

    monkeypatch.setattr("app.marks.storage_request", remote)
    assert project("POST", f"{base}/archive", "faculty").status_code == 400
    assert stored == {}
    is_public = False
    assert project("POST", f"{base}/archive", "faculty").json["archived"]
    assert project("GET", f"{base}/source", "unallocated").status_code == 403
    download = project("GET", f"{base}/source", "faculty")
    assert download.status_code == 200 and download.data == next(iter(stored.values()))
    assert project("POST", f"{base}/publish", "faculty", json={}).status_code == 201


def test_admin_manages_named_staff_accounts(project):
    account = dict(email="new-account@example.test", name="  Synthetic Staff  ", role="admin")
    assert project("POST", "/users", "faculty", json=account).status_code == 403
    assert project("POST", "/users", "hod", json=account).status_code == 403
    assert project("POST", "/users", json=dict(account, name=" ")).status_code == 400
    created = project("POST", "/users", json=account)
    assert created.status_code == 201
    user_id = created.json["id"]
    listing = project("GET", "/users?search=synthetic%20staff").json["items"]
    assert [(row["id"], row["name"], row["role"]) for row in listing] == [(user_id, "Synthetic Staff", "admin")]
    assert project("PATCH", f"/users/{user_id}", json=dict(role="faculty", department_id=1, active=True)).status_code == 200
    assert project("GET", "/users?search=synthetic%20staff").json["items"][0]["role"] == "faculty"

import hashlib
import io
import json
import os
from pathlib import Path
from urllib.parse import quote, urlparse

import requests
from flask import Blueprint, jsonify, request, send_file
from sqlalchemy import text
from urllib3.exceptions import HTTPError

from .academic import offering_department
from .api import academic_endpoint, body, nonempty
from .audit import record
from .imports import MAX_BYTES, assessment_context, check_file, enrolments, inspect_columns, preview

marks = Blueprint("marks", __name__, url_prefix="/api/offerings/<int:offering_id>/assessments/<int:assessment_id>")
reviews = Blueprint("marks_reviews", __name__, url_prefix="/api/marks-review")


def upload_fields():
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        raise ValueError("Select a CSV or XLSX file")
    try:
        mapping = json.loads(request.form["mapping"]) if request.form.get("mapping") else None
    except ValueError:
        raise ValueError("Provide a valid column mapping") from None
    return upload.filename, upload.stream.read(MAX_BYTES + 1), mapping


@marks.post("/import-preview")
@academic_endpoint
def preview_file(db, user, offering_id, assessment_id):
    return jsonify(preview(db, user, offering_id, assessment_id, *upload_fields()))


@marks.post("/import-columns")
@academic_endpoint
def inspect_file(db, user, offering_id, assessment_id):
    assessment_context(db, user, offering_id, assessment_id)
    filename, content, _mapping = upload_fields()
    return jsonify(inspect_columns(filename, content))


def latest(db, offering, assessment):
    return db.execute(text("""SELECT id, version_number FROM marks_versions WHERE offering_id=:offering
        AND assessment_id=:assessment ORDER BY version_number DESC LIMIT 1"""),
        dict(offering=offering, assessment=assessment)).mappings().one_or_none()


@marks.post("/imports")
@academic_endpoint
def save_import(db, user, offering_id, assessment_id):
    context = assessment_context(db, user, offering_id, assessment_id, lock=True)
    name, content, mapping = upload_fields()
    result, rows = check_file(db, context, offering_id, name, content, mapping)
    previous = latest(db, offering_id, assessment_id)
    state = "draft" if request.form.get("stage") == "draft" else "validated" if result["valid"] else "rejected"
    batch = db.execute(text("""INSERT INTO marks_import_batches (offering_id, assessment_id, actor_id, state,
        source_digest, source_extension, source_content, row_count, base_version_id, column_mapping)
        VALUES (:offering, :assessment, :actor, :state, :digest, :extension, :content, :count, :base,
        CAST(:mapping AS jsonb)) RETURNING id"""),
        dict(offering=offering_id, assessment=assessment_id, actor=user["id"], state=state, content=content,
             extension=Path(name).suffix.lower()[1:], digest=hashlib.sha256(content).hexdigest(),
             count=result["row_count"], base=previous["id"] if previous else None,
             mapping=json.dumps(mapping) if mapping is not None else None)).scalar_one()
    if state != "draft":
        persist_validation(db, batch, result, rows)
    record(db, user["id"], f"marks.import.{state}", "import", batch, context["department_id"])
    return jsonify(id=batch, state=state, **result), 201


def persist_validation(db, batch, result, rows):
    if rows:
        db.execute(text("""INSERT INTO marks_import_rows (batch_id, student_id, mark, status)
            VALUES (:batch, :student, :mark, :status)"""), [dict(row, batch=batch) for row in rows])
    if result["errors"]:
        db.execute(text("INSERT INTO marks_import_errors VALUES (:batch, :row, :message)"),
                   [dict(error, batch=batch) for error in result["errors"]])


@marks.get("/imports")
@academic_endpoint
def imports_history(db, user, offering_id, assessment_id):
    assessment_context(db, user, offering_id, assessment_id)
    rows = db.execute(text("""SELECT b.id,b.state,b.row_count,b.base_version_id,b.created_at,b.source_extension,
        b.storage_path IS NOT NULL AS archived,v.id AS version_id,r.decision AS review_decision,
        (:admin OR b.actor_id=:actor) AND b.state='draft' AS can_validate FROM marks_import_batches b
        LEFT JOIN marks_versions v ON v.batch_id=b.id
        LEFT JOIN marks_import_reviews r ON r.batch_id=b.id
        WHERE b.offering_id=:offering AND b.assessment_id=:assessment ORDER BY b.id DESC LIMIT 100"""),
        dict(offering=offering_id, assessment=assessment_id, actor=user["id"], admin=user["role"] == "admin")).mappings()
    return jsonify(items=[dict(row) for row in rows], can_publish=publication_enabled(user), review_required=review_enabled())


def batch_record(db, offering, assessment, batch, *, lock=False):
    query = "SELECT * FROM marks_import_batches WHERE id=:batch AND offering_id=:offering AND assessment_id=:assessment"
    if lock:
        query += " FOR UPDATE"
    row = db.execute(text(query), dict(offering=offering, assessment=assessment, batch=batch)).mappings().one_or_none()
    if row is None:
        raise LookupError()
    return row


@marks.post("/imports/<int:batch_id>/validate")
@academic_endpoint
def validate_draft(db, user, offering_id, assessment_id, batch_id):
    context = assessment_context(db, user, offering_id, assessment_id, lock=True)
    batch = batch_record(db, offering_id, assessment_id, batch_id, lock=True)
    if batch["state"] != "draft":
        raise ValueError("Select a draft batch")
    if user["role"] == "faculty" and batch["actor_id"] != user["id"]:
        raise PermissionError()
    result, rows = check_file(db, context, offering_id, f"draft.{batch['source_extension']}",
                              batch["source_content"], batch["column_mapping"])
    previous = latest(db, offering_id, assessment_id)
    state = "validated" if result["valid"] else "rejected"
    db.execute(text("""UPDATE marks_import_batches SET state=:state, base_version_id=:base, row_count=:count
        WHERE id=:id"""), dict(state=state, id=batch_id, base=previous["id"] if previous else None, count=result["row_count"]))
    persist_validation(db, batch_id, result, rows)
    record(db, user["id"], f"marks.import.{state}", "import", batch_id, context["department_id"])
    return jsonify(id=batch_id, state=state, **result)


@marks.get("/imports/<int:batch_id>/errors")
@academic_endpoint
def import_errors(db, user, offering_id, assessment_id, batch_id):
    assessment_context(db, user, offering_id, assessment_id)
    batch_record(db, offering_id, assessment_id, batch_id)
    rows = db.execute(text("SELECT line AS row, message FROM marks_import_errors WHERE batch_id=:id ORDER BY line, message"), {"id": batch_id}).mappings()
    return jsonify(items=[dict(row) for row in rows])


def publication_enabled(user):
    mode = os.getenv("MARKS_PUBLICATION_MODE", "disabled")
    return ((user["role"] == "admin" and mode in {"admin", "faculty", "reviewed"}) or
            (user["role"] == "faculty" and mode == "faculty"))


def review_enabled():
    return os.getenv("MARKS_PUBLICATION_MODE") == "reviewed"


def review_department(user):
    if user["role"] != "hod" or not user.get("department_id"):
        raise PermissionError()
    return user["department_id"]


@reviews.get("")
@academic_endpoint
def review_queue(db, user):
    department = review_department(user)
    if not review_enabled():
        return jsonify(enabled=False, items=[])
    rows = db.execute(text("""SELECT b.id,b.offering_id,b.assessment_id,b.row_count,b.base_version_id,s.name AS subject,
        a.name AS assessment,x.name AS section, y.name AS academic_year,b.created_at
        FROM marks_import_batches b JOIN assessments a ON a.id=b.assessment_id
        JOIN course_offerings o ON o.id=b.offering_id JOIN subjects s ON s.id=o.subject_id
        JOIN academic_years y ON y.id=o.academic_year_id JOIN sections x ON x.id=o.section_id
        JOIN semesters m ON m.id=x.semester_id JOIN programmes p ON p.id=m.programme_id
        WHERE p.department_id=:department AND s.department_id=p.department_id AND b.state='validated'
        AND NOT EXISTS (SELECT 1 FROM marks_import_reviews r WHERE r.batch_id=b.id)
        ORDER BY b.id DESC LIMIT 100"""), {"department": department}).mappings()
    return jsonify(enabled=True, items=[dict(row) for row in rows])


@reviews.route("/offerings/<int:offering_id>/assessments/<int:assessment_id>/batches/<int:batch_id>", methods=["GET", "POST"])
@academic_endpoint
def review_batch(db, user, offering_id, assessment_id, batch_id):
    department = review_department(user)
    if not review_enabled() or offering_department(db, user, offering_id) != department:
        raise PermissionError()
    writing = request.method == "POST"
    batch = batch_record(db, offering_id, assessment_id, batch_id, lock=writing)
    if batch["state"] != "validated":
        raise ValueError("Only validated imports are eligible for review")
    if not writing:
        rows = db.execute(text("SELECT student_id,status,mark FROM marks_import_rows WHERE batch_id=:id ORDER BY student_id"),
                          {"id": batch_id}).mappings()
        return jsonify(source=dict(batch_id=batch_id, offering_id=offering_id, assessment_id=assessment_id),
                       items=[dict(row) for row in rows])
    data = body()
    decision = data.get("decision")
    if decision not in ("approve", "reject"):
        raise ValueError("Choose approve or reject")
    reason = nonempty(data.get("reason"), 500)
    db.execute(text("""INSERT INTO marks_import_reviews (batch_id,reviewer_id,decision,reason)
        VALUES (:id,:reviewer,:decision,:reason)"""), dict(id=batch_id, reviewer=user["id"], decision=decision, reason=reason))
    if decision == "reject":
        db.execute(text("UPDATE marks_import_batches SET state='rejected' WHERE id=:id"), {"id": batch_id})
    record(db, user["id"], f"marks.review.{decision}", "import", batch_id, department)
    return jsonify(id=batch_id, decision=decision), 201


@marks.post("/imports/<int:batch_id>/publish")
@academic_endpoint
def publish(db, user, offering_id, assessment_id, batch_id):
    if not publication_enabled(user):
        raise PermissionError()
    data = body()
    context = assessment_context(db, user, offering_id, assessment_id, lock=True)
    batch = batch_record(db, offering_id, assessment_id, batch_id, lock=True)
    params = dict(offering=offering_id, assessment=assessment_id, batch=batch_id, actor=user["id"])
    if batch["state"] == "published":
        existing = db.execute(text("SELECT id FROM marks_versions WHERE batch_id=:batch"), params).scalar_one()
        return jsonify(id=existing)
    if batch["state"] != "validated":
        raise ValueError("Select a validated batch")
    if review_enabled() and not db.execute(text("""SELECT 1 FROM marks_import_reviews
        WHERE batch_id=:batch AND decision='approve'"""), params).scalar():
        raise ValueError("A department HOD must approve this batch before publication")
    if os.getenv("APP_ENV") == "production" and not batch["storage_path"]:
        raise ValueError("Archive the original in private storage before publishing")
    previous = latest(db, offering_id, assessment_id)
    base = previous["id"] if previous else None
    if base != batch["base_version_id"]:
        return jsonify(error="A newer marks version exists. Validate and save the file again."), 409
    reason = nonempty(data.get("reason"), 500) if previous else None
    # Serialize with enrolment changes and recheck the saved rows against the current roster.
    db.execute(text("SELECT id FROM course_offerings WHERE id=:offering FOR UPDATE"), params)
    roster = set(enrolments(db, offering_id, context["department_id"]).values())
    imported = {row.student_id: (row.status, row.mark) for row in db.execute(text("""SELECT student_id,status,mark
        FROM marks_import_rows WHERE batch_id=:batch"""), params)}
    if not imported or not imported.keys() <= roster:
        raise ValueError("Enrollment changed. Validate and save the file again.")
    before = {row.student_id: (row.status, row.mark) for row in db.execute(text("""SELECT student_id,status,mark
        FROM marks_version_rows WHERE version_id=:base"""), {"base": base})} if previous else {}
    added = len(imported.keys() - before.keys())
    changed = sum(before[key] != imported[key] for key in imported.keys() & before.keys())
    if added + changed == 0:
        raise ValueError("The batch has no changes to publish")
    snapshot = before | imported
    version = db.execute(text("SELECT nextval('marks_version_id_seq')")).scalar_one()
    db.execute(text("""INSERT INTO marks_version_rows (version_id, offering_id, assessment_id, student_id, status, mark)
        VALUES (:version, :offering, :assessment, :student, :status, :mark)"""),
        [dict(params, version=version, student=student, status=status, mark=mark)
         for student, (status, mark) in snapshot.items()])
    db.execute(text("""INSERT INTO marks_versions (id, offering_id, assessment_id, batch_id, version_number,
        previous_version_id, correction_reason, actor_id, maximum, enrolled_count, added_count, changed_count)
        VALUES (:version,:offering,:assessment,:batch,:number,:base,:reason,:actor,:maximum,:enrolled,:added,:changed)"""),
        dict(params, version=version, number=previous["version_number"] + 1 if previous else 1, base=base, reason=reason,
             maximum=context["maximum"], enrolled=len(roster | snapshot.keys()), added=added, changed=changed))
    db.execute(text("UPDATE marks_import_batches SET state='published' WHERE id=:batch"), params)
    record(db, user["id"], "marks.correct" if previous else "marks.publish", "version", version, context["department_id"])
    return jsonify(id=version), 201


@marks.get("/versions")
@academic_endpoint
def versions(db, user, offering_id, assessment_id):
    offering_department(db, user, offering_id)
    rows = db.execute(text("""SELECT id,version_number,previous_version_id,correction_reason,actor_id,published_at,
        enrolled_count,added_count,changed_count,batch_id FROM marks_versions WHERE offering_id=:offering
        AND assessment_id=:assessment ORDER BY version_number DESC LIMIT 100"""),
        dict(offering=offering_id, assessment=assessment_id)).mappings()
    return jsonify(items=[dict(row) for row in rows])


def version_changes(db, offering, assessment, version_id):
    version = db.execute(text("""SELECT id,previous_version_id,version_number FROM marks_versions
        WHERE id=:id AND offering_id=:offering AND assessment_id=:assessment"""),
        dict(id=version_id, offering=offering, assessment=assessment)).mappings().one_or_none()
    if version is None:
        raise LookupError()
    changes = db.execute(text("""SELECT new.student_id, old.status AS previous_status, old.mark AS previous_mark,
        new.status AS current_status,new.mark AS current_mark FROM marks_version_rows new
        LEFT JOIN marks_version_rows old ON old.version_id=:previous AND old.student_id=new.student_id
        WHERE new.version_id=:id AND (old.status,old.mark) IS DISTINCT FROM (new.status,new.mark)
        ORDER BY new.student_id"""), dict(id=version_id, previous=version["previous_version_id"])).mappings().all()
    return dict(version), [dict(row) for row in changes]


@marks.get("/versions/<int:version_id>/changes")
@academic_endpoint
def changes(db, user, offering_id, assessment_id, version_id):
    department = offering_department(db, user, offering_id)
    version, items = version_changes(db, offering_id, assessment_id, version_id)
    return jsonify(scope=dict(department_id=department, offering_id=offering_id, assessment_id=assessment_id),
                   source=version, items=items)


def storage_request(method, path, *, bucket_info=False, **kwargs):
    endpoint = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    bucket = os.getenv("SUPABASE_MARKS_BUCKET", "")
    if urlparse(endpoint).scheme != "https" or not key or not bucket:
        raise ValueError("Private storage is not configured")
    secret_headers = {"apikey": key}
    if not key.startswith("sb_secret_"):
        secret_headers["Authorization"] = f"Bearer {key}"
    try:
        access = "/authenticated" if method == "GET" else ""
        bucket_segment = quote(bucket, safe="")
        route = f"bucket/{bucket_segment}" if bucket_info else f"object{access}/{bucket_segment}/{quote(path)}"
        response = requests.request(method, f"{endpoint}/storage/v1/{route}",
                                    headers={**secret_headers, "Content-Type": "application/octet-stream"},
                                    timeout=10, allow_redirects=False, **kwargs)
        if response.status_code not in {200, 201, 400, 409}:
            response.close()
            raise ValueError("Private storage is unavailable")
        return response
    except requests.RequestException:
        raise ValueError("Private storage is unavailable") from None


def read_original(path, digest):
    try:
        with storage_request("GET", path, stream=True) as response:
            if response.status_code != 200:
                raise ValueError("Private storage is unavailable")
            content = response.raw.read(MAX_BYTES + 1, decode_content=True)
            if len(content) > MAX_BYTES or hashlib.sha256(content).hexdigest() != digest:
                raise ValueError("Stored original could not be verified")
            return content
    except HTTPError:
        raise ValueError("Private storage is unavailable") from None


@marks.post("/imports/<int:batch_id>/archive")
@academic_endpoint
def archive(db, user, offering_id, assessment_id, batch_id):
    context = assessment_context(db, user, offering_id, assessment_id)
    batch = batch_record(db, offering_id, assessment_id, batch_id, lock=True)
    if batch["state"] == "draft":
        raise ValueError("Validate the draft before archiving")
    if not batch["storage_path"]:
        with storage_request("GET", "", bucket_info=True) as response:
            if response.status_code != 200 or response.json().get("public") is not False:
                raise ValueError("Configure a private marks bucket before archiving")
        path = f"marks/{batch_id}/{batch['source_digest']}.{batch['source_extension']}"
        with storage_request("POST", path, data=batch["source_content"]) as response:
            if response.status_code in {400, 409}:
                read_original(path, batch["source_digest"])
        db.execute(text("UPDATE marks_import_batches SET source_content=NULL,storage_path=:path WHERE id=:id"),
                   dict(id=batch_id, path=path))
        record(db, user["id"], "marks.source.archive", "import", batch_id, context["department_id"])
    return jsonify(id=batch_id, archived=True)


@marks.get("/imports/<int:batch_id>/source")
@academic_endpoint
def source(db, user, offering_id, assessment_id, batch_id):
    context = assessment_context(db, user, offering_id, assessment_id)
    batch = batch_record(db, offering_id, assessment_id, batch_id)
    content = batch["source_content"] if batch["storage_path"] is None else read_original(batch["storage_path"], batch["source_digest"])
    record(db, user["id"], "marks.source.download", "import", batch_id, context["department_id"])
    return send_file(io.BytesIO(content), mimetype="application/octet-stream", as_attachment=True,
                     download_name=f"marks-import-{batch_id}.{batch['source_extension']}")

from datetime import date

from flask import Blueprint, jsonify, request
from sqlalchemy import text

from .administration import require
from .api import academic_endpoint, body, nonempty, positive_id
from .audit import record

mentoring = Blueprint("mentoring", __name__, url_prefix="/api/mentoring")
STATES = ("not_started", "in_progress", "monitoring", "improved", "further_support", "closed")


def list_assignments(db, user, assignment_id=None, *, lock=False):
    query = """SELECT a.id,a.student_id,a.mentor_id,a.department_id,a.assigned_at,a.ended_at,s.name AS student,
        p.email AS mentor,COALESCE((SELECT status FROM mentoring_records r WHERE r.assignment_id=a.id
        ORDER BY r.id DESC LIMIT 1),'not_started') AS status
        FROM mentoring_assignments a JOIN students s ON s.id=a.student_id AND s.department_id=a.department_id
        JOIN user_profiles p ON p.id=a.mentor_id WHERE true"""
    params = {"department": user.get("department_id"), "user": user["id"], "id": assignment_id}
    if user["role"] == "faculty":
        query += " AND a.department_id=:department AND a.mentor_id=:user AND a.ended_at IS NULL"
    elif user["role"] == "hod":
        query += " AND a.department_id=:department"
    elif user["role"] != "admin":
        raise PermissionError()
    if assignment_id is not None:
        query += " AND a.id=:id"
    query += " ORDER BY a.id DESC LIMIT 100"
    if lock:
        query += " FOR UPDATE OF a"
    return [dict(row) for row in db.execute(text(query), params).mappings()]


@mentoring.route("/assignments", methods=["GET", "POST"])
@academic_endpoint
def assignments(db, user):
    if request.method == "GET":
        return jsonify(items=list_assignments(db, user))
    require(user, "academic.manage")
    data = body()
    params = dict(student=positive_id(data.get("student_id")), mentor=positive_id(data.get("mentor_id")), actor=user["id"])
    department = db.execute(text("""SELECT s.department_id FROM students s JOIN user_role_assignments r
        ON r.department_id=s.department_id JOIN user_profiles p ON p.id=r.user_id
        WHERE s.id=:student AND s.active AND r.user_id=:mentor AND r.role='faculty' AND p.active FOR UPDATE OF s"""),
        params).scalar_one_or_none()
    if department is None:
        raise ValueError("Select an active student and faculty member in the same department")
    item_id = db.execute(text("""INSERT INTO mentoring_assignments (student_id,mentor_id,department_id,assigned_by)
        VALUES (:student,:mentor,:department,:actor) RETURNING id"""), dict(params, department=department)).scalar_one()
    record(db, user["id"], "mentoring.assign", "assignment", item_id, department)
    return jsonify(id=item_id), 201


@mentoring.post("/assignments/<int:assignment_id>/end")
@academic_endpoint
def end_assignment(db, user, assignment_id):
    require(user, "academic.manage")
    items = list_assignments(db, user, assignment_id, lock=True)
    if not items:
        raise LookupError()
    if db.execute(text("UPDATE mentoring_assignments SET ended_at=now() WHERE id=:id AND ended_at IS NULL"), {"id": assignment_id}).rowcount:
        record(db, user["id"], "mentoring.end", "assignment", assignment_id, items[0]["department_id"])
    return jsonify(id=assignment_id)


def assignment_history(db, assignment_id):
    return [dict(row) for row in db.execute(text("""SELECT id,meeting_date,review_date,concern,notes,recommendation,status,plan_id
        FROM mentoring_records WHERE assignment_id=:id ORDER BY id DESC LIMIT 100"""), {"id": assignment_id}).mappings()]


@mentoring.route("/assignments/<int:assignment_id>/records", methods=["GET", "POST"])
@academic_endpoint
def records(db, user, assignment_id):
    writing = request.method == "POST"
    items = list_assignments(db, user, assignment_id, lock=writing)
    if not items:
        raise PermissionError()
    if not writing:
        return jsonify(items=assignment_history(db, assignment_id))
    if user["role"] == "hod" or items[0]["ended_at"] is not None:
        raise PermissionError()
    data = body()
    if data.get("status") not in STATES:
        raise ValueError("Select a progress status")
    try:
        meeting = date.fromisoformat(data.get("meeting_date"))
        review = date.fromisoformat(data["review_date"]) if data.get("review_date") else None
    except (ValueError, TypeError):
        raise ValueError("Provide dates in YYYY-MM-DD format") from None
    if review and review < meeting:
        raise ValueError("Review date must be on or after the meeting")
    values = {field: nonempty(data.get(field), 4000) for field in ("concern", "notes", "recommendation")}
    plan_id = positive_id(data["plan_id"]) if data.get("plan_id") is not None else None
    if plan_id is not None and not db.execute(text("SELECT 1 FROM intervention_plans WHERE id=:plan AND assignment_id=:id"),
                                              {"plan": plan_id, "id": assignment_id}).scalar():
        raise ValueError("Select a plan for this assignment")
    item_id = db.execute(text("""INSERT INTO mentoring_records (assignment_id,actor_id,meeting_date,review_date,
        concern,notes,recommendation,status,plan_id) VALUES (:assignment,:actor,:meeting,:review,:concern,:notes,:recommendation,:status,:plan)
        RETURNING id"""), dict(values, assignment=assignment_id, actor=user["id"], meeting=meeting, review=review,
                                status=data["status"], plan=plan_id)).scalar_one()
    record(db, user["id"], "mentoring.followup", "assignment", assignment_id, items[0]["department_id"])
    return jsonify(id=item_id), 201


@mentoring.route("/assignments/<int:assignment_id>/plans", methods=["GET", "POST"])
@academic_endpoint
def plans(db, user, assignment_id):
    writing = request.method == "POST"
    assignment = list_assignments(db, user, assignment_id, lock=writing)
    if not assignment:
        raise PermissionError()
    if not writing:
        rows = db.execute(text("""SELECT p.id,p.goal,p.steps,p.target_date,p.created_at,
            COALESCE((SELECT r.status FROM mentoring_records r WHERE r.plan_id=p.id
                ORDER BY r.id DESC LIMIT 1),'not_started') AS status
            FROM intervention_plans p WHERE p.assignment_id=:id ORDER BY p.id DESC LIMIT 100"""),
            {"id": assignment_id}).mappings()
        return jsonify(items=[dict(row) for row in rows])
    if user["role"] == "hod" or assignment[0]["ended_at"] is not None:
        raise PermissionError()
    data = body()
    try:
        target = date.fromisoformat(data.get("target_date"))
    except (TypeError, ValueError):
        raise ValueError("Provide a target date in YYYY-MM-DD format") from None
    item_id = db.execute(text("""INSERT INTO intervention_plans (assignment_id,actor_id,goal,steps,target_date)
        VALUES (:assignment,:actor,:goal,:steps,:target) RETURNING id"""), dict(assignment=assignment_id, actor=user["id"],
        goal=nonempty(data.get("goal"), 4000), steps=nonempty(data.get("steps"), 4000), target=target)).scalar_one()
    record(db, user["id"], "mentoring.plan.create", "assignment", assignment_id, assignment[0]["department_id"])
    return jsonify(id=item_id), 201

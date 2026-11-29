import os
from datetime import date
from decimal import Decimal, InvalidOperation

import click
import requests
from flask import Blueprint, jsonify, request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .api import academic_endpoint, body, nonempty, positive_id
from .audit import record
from .auth import database
from .authorization import Principal, allowed
from .academic import offering_department

admin = Blueprint("administration", __name__, url_prefix="/api")

# Only these static identifiers can enter SQL. Academic relationships are set at creation.
ENTITIES = {
    "departments": (("name",), ("name", "active")),
    "programmes": (("department_id", "name"), ("name", "active")),
    "academic_years": (("name", "starts_on", "ends_on"), ("name",)),
    "semesters": (("programme_id", "name"), ("name",)),
    "sections": (("semester_id", "name"), ("name",)),
    "subjects": (("department_id", "code", "name"), ("name", "active")),
    "students": (("department_id", "register_number", "name"), ("name", "active")),
    "course_offerings": (("subject_id", "section_id", "academic_year_id"), ()),
    "assessments": (("offering_id", "name", "maximum"), ("name",)),
}
DEPARTMENT_OFFERINGS = """SELECT o.id FROM course_offerings o JOIN subjects s ON s.id=o.subject_id
    JOIN sections x ON x.id=o.section_id JOIN semesters m ON m.id=x.semester_id
    JOIN programmes p ON p.id=m.programme_id WHERE p.department_id=:department AND s.department_id=:department"""
HOD_VISIBILITY = {
    "departments": "id=:department",
    "programmes": "department_id=:department",
    "academic_years": f"id IN (SELECT academic_year_id FROM course_offerings WHERE id IN ({DEPARTMENT_OFFERINGS}))",
    "semesters": "programme_id IN (SELECT id FROM programmes WHERE department_id=:department)",
    "sections": """semester_id IN (SELECT m.id FROM semesters m JOIN programmes p ON p.id=m.programme_id
        WHERE p.department_id=:department)""",
    "subjects": "department_id=:department",
    "course_offerings": f"id IN ({DEPARTMENT_OFFERINGS})",
    "assessments": f"offering_id IN ({DEPARTMENT_OFFERINGS})",
}


def require(user, action, department=None):
    if not allowed(Principal(user["role"], True, user.get("department_id")), action, department_id=department):
        raise PermissionError()


def academic_fields(data, fields):
    if not data or data.keys() - set(fields):
        raise ValueError("Provide only the required or editable fields")
    values = {}
    for key, value in data.items():
        if key.endswith("_id"):
            values[key] = positive_id(value)
        elif key == "active":
            if type(value) is not bool:
                raise ValueError("Active must be true or false")
            values[key] = value
        elif key in {"starts_on", "ends_on"}:
            try:
                values[key] = date.fromisoformat(value)
            except (TypeError, ValueError):
                raise ValueError("Provide dates in YYYY-MM-DD format") from None
        elif key == "maximum":
            try:
                maximum = Decimal(str(value))
                if not maximum.is_finite() or not 0 < maximum <= 1_000_000 or maximum.as_tuple().exponent < -6:
                    raise ValueError()
                values[key] = maximum
            except (ValueError, InvalidOperation):
                raise ValueError("Provide a positive maximum with up to six decimal places") from None
        else:
            values[key] = nonempty(value)
    return values


@admin.route("/academic/<entity>", methods=["GET", "POST"])
@academic_endpoint
def entities(db, user, entity):
    scoped_read = user["role"] == "hod" and request.method == "GET" and user.get("department_id") is not None
    if not scoped_read:
        require(user, "academic.manage")
    elif entity not in HOD_VISIBILITY:
        raise PermissionError()
    if entity not in ENTITIES:
        raise LookupError()
    if request.method == "GET":
        after = positive_id(request.args.get("after", type=int)) if "after" in request.args else 0
        search = request.args.get("search", "").strip()[:200].casefold()
        fields = ENTITIES[entity][0]
        search_columns = [field for field in ("name", "code", "register_number") if field in fields]
        predicate = " OR ".join(f"lower({field}) LIKE :search" for field in search_columns)
        filter_sql = f" AND ({predicate})" if search and predicate else ""
        department_sql = f" AND ({HOD_VISIBILITY[entity]})" if scoped_read else ""
        rows = db.execute(text(f"SELECT * FROM {entity} WHERE id > :after{department_sql}{filter_sql} ORDER BY id LIMIT 101"),
                          {"after": after, "search": f"%{search}%", "department": user.get("department_id")}).mappings().all()
        return jsonify(items=[dict(row) for row in rows[:100]], next_after=rows[99]["id"] if len(rows) > 100 else None)
    data = body()
    required = ENTITIES[entity][0]
    if set(data) != set(required):
        raise ValueError("Complete all required fields")
    values = academic_fields(data, required)
    if entity == "course_offerings" and not db.execute(text("""SELECT 1 FROM subjects s
        JOIN programmes p ON p.department_id = s.department_id JOIN semesters m ON m.programme_id = p.id
        JOIN sections x ON x.semester_id = m.id WHERE s.id = :subject_id AND x.id = :section_id"""), values).scalar():
        raise ValueError("Subject and section must belong to the same department")
    columns = ", ".join(required)
    placeholders = ", ".join(f":{key}" for key in required)
    item_id = db.execute(text(f"INSERT INTO {entity} ({columns}) VALUES ({placeholders}) RETURNING id"), values).scalar_one()
    record(db, user["id"], "academic.create", entity, item_id, values.get("department_id"))
    return jsonify(id=item_id), 201


@admin.patch("/academic/<entity>/<int:item_id>")
@academic_endpoint
def update_entity(db, user, entity, item_id):
    require(user, "academic.manage")
    if entity not in ENTITIES:
        raise LookupError()
    values = academic_fields(body(), ENTITIES[entity][1])
    columns = ", ".join(f"{key} = :{key}" for key in values)
    if db.execute(text(f"UPDATE {entity} SET {columns} WHERE id = :id"), dict(values, id=item_id)).rowcount != 1:
        raise LookupError()
    record(db, user["id"], "academic.update", entity, item_id)
    return jsonify(id=item_id)


@admin.route("/offerings/<int:offering_id>/<relation>", methods=["GET", "PUT", "DELETE"])
@academic_endpoint
def relationships(db, user, offering_id, relation):
    if relation not in {"allocations", "enrolments"}:
        raise LookupError()
    department = offering_department(db, user, offering_id)
    if relation == "allocations":
        require(user, "allocation.manage", department)
        table, key = "faculty_allocations", "user_id"
        select = "SELECT p.id, p.email FROM faculty_allocations e JOIN user_profiles p ON p.id=e.user_id"
    else:
        table, key = "course_enrolments", "student_id"
        select = "SELECT p.id, p.name, p.register_number FROM course_enrolments e JOIN students p ON p.id=e.student_id AND p.department_id=:department"
        if request.method != "GET":
            require(user, "academic.manage")
    if request.method == "GET":
        return jsonify(items=[dict(row) for row in db.execute(text(select + " WHERE e.offering_id=:offering ORDER BY p.id"), {"offering": offering_id, "department": department}).mappings()])
    db.execute(text("SELECT id FROM course_offerings WHERE id=:id FOR UPDATE"), {"id": offering_id})
    target = positive_id(body().get(key))
    params = dict(offering=offering_id, target=target, department=department)
    if request.method == "PUT":
        eligibility = ("SELECT 1 FROM user_profiles p JOIN user_role_assignments r ON r.user_id=p.id "
                       "WHERE p.id=:target AND p.active AND r.role='faculty' AND r.department_id=:department"
                       if relation == "allocations" else
                       "SELECT 1 FROM students WHERE id=:target AND active AND department_id=:department")
        if not db.execute(text(eligibility), params).scalar():
            raise ValueError("Select an active record in this department")
        changed = db.execute(text(f"INSERT INTO {table} (offering_id, {key}) VALUES (:offering, :target) ON CONFLICT DO NOTHING"), params).rowcount
    else:
        changed = db.execute(text(f"DELETE FROM {table} WHERE offering_id=:offering AND {key}=:target"), params).rowcount
    if changed:
        record(db, user["id"], f"{relation}.{request.method.lower()}", "offering", offering_id, department)
    return jsonify(id=target)


@admin.get("/offerings/<int:offering_id>/eligible-faculty")
@academic_endpoint
def eligible_faculty(db, user, offering_id):
    department = offering_department(db, user, offering_id)
    require(user, "allocation.manage", department)
    rows = db.execute(text("""SELECT p.id,p.email FROM user_profiles p JOIN user_role_assignments r ON r.user_id=p.id
        WHERE r.department_id=:department AND r.role='faculty' AND p.active ORDER BY p.email LIMIT 100"""),
        {"department": department}).mappings()
    return jsonify(items=[dict(row) for row in rows])


def account_fields(data):
    role = data.get("role")
    if role not in ("admin", "hod", "faculty"):
        raise ValueError("Select an application role")
    department = None if role == "admin" else positive_id(data.get("department_id"))
    return dict(role=role, department=department)


def create_account(db, email, assignment, actor=None, name=None):
    user_id = db.execute(text("INSERT INTO user_profiles (email, name) VALUES (:email, :name) RETURNING id"), {"email": email, "name": name}).scalar_one()
    db.execute(text("INSERT INTO user_role_assignments (user_id, role, department_id) VALUES (:id, :role, :department)"),
               dict(assignment, id=user_id))
    record(db, actor, "account.approve", "user", user_id, assignment["department"])
    return user_id


def normalized_email(value):
    email = nonempty(value, 254).lower()
    if email.count("@") != 1 or any(char.isspace() for char in email) or not all(email.split("@")):
        raise ValueError("Provide a valid email address")
    return email


@admin.route("/users", methods=["GET", "POST"])
@academic_endpoint
def users(db, user):
    require(user, "users.manage")
    if request.method == "GET":
        role = request.args.get("role", "")
        search = request.args.get("search", "").strip().lower()[:254]
        after = request.args.get("after", 0, type=int)
        rows = db.execute(text("""SELECT p.id, p.name, p.email, p.active, p.created_at, p.linked_at, p.invited_at, r.role, r.department_id
            FROM user_profiles p JOIN user_role_assignments r ON r.user_id=p.id WHERE p.id > :after
            AND (:role = '' OR r.role=:role) AND (p.email LIKE :search OR lower(p.name) LIKE :search) ORDER BY p.id LIMIT 101"""),
            dict(role=role, search=f"%{search}%", after=after)).mappings().all()
        return jsonify(items=[dict(row) for row in rows[:100]], next_after=rows[99]["id"] if len(rows) > 100 else None,
                       invitations_enabled=os.getenv("CLERK_INVITATIONS_ENABLED") == "true")
    data = body()
    name = nonempty(data["name"]) if "name" in data else None
    return jsonify(id=create_account(db, normalized_email(data.get("email")), account_fields(data), user["id"], name)), 201


@admin.post("/users/<int:user_id>/invite")
@academic_endpoint
def invite_user(db, user, user_id):
    require(user, "users.manage")
    secret = os.getenv("CLERK_SECRET_KEY")
    if os.getenv("CLERK_INVITATIONS_ENABLED") != "true" or not secret:
        return jsonify(error="Account invitations are not configured"), 503
    db.execute(text("SELECT pg_advisory_xact_lock(685901)"))
    actor = db.execute(text("""SELECT 1 FROM user_profiles p JOIN user_role_assignments r ON r.user_id=p.id
        WHERE p.id=:id AND p.active AND r.role='admin'"""), {"id": user["id"]}).scalar()
    if not actor:
        raise PermissionError()
    target = db.execute(text("""SELECT p.email,p.clerk_subject,p.invited_at,r.department_id
        FROM user_profiles p JOIN user_role_assignments r ON r.user_id=p.id WHERE p.id=:id AND p.active
        FOR UPDATE OF p"""), {"id": user_id}).mappings().one_or_none()
    if target is None:
        raise LookupError()
    if target["clerk_subject"] is not None:
        raise ValueError("This account has already signed in")
    if target["invited_at"] is not None:
        return jsonify(id=user_id, invited=True)
    try:
        response = requests.post("https://api.clerk.com/v1/invitations", headers={"Authorization": f"Bearer {secret}"},
                                 json={"email_address": target["email"], "ignore_existing": False, "notify": True},
                                 timeout=8, allow_redirects=False)
    except requests.RequestException:
        return jsonify(error="Clerk invitation delivery is unavailable"), 503
    if response.status_code == 429:
        return jsonify(error="Clerk is limiting invitations. Try again later."), 429
    if response.status_code not in (200, 201):
        return jsonify(error="Clerk did not create the invitation. Check the account in Clerk."), 502
    db.execute(text("UPDATE user_profiles SET invited_at=now() WHERE id=:id"), {"id": user_id})
    record(db, user["id"], "account.invite", "user", user_id, target["department_id"])
    return jsonify(id=user_id, invited=True), 201


@admin.patch("/users/<int:user_id>")
@academic_endpoint
def update_user(db, user, user_id):
    require(user, "users.manage")
    data = body()
    assignment = account_fields(data)
    if type(data.get("active")) is not bool:
        raise ValueError("Active must be true or false")
    db.execute(text("SELECT pg_advisory_xact_lock(685901)"))
    current = db.execute(text("""SELECT p.active, r.role FROM user_profiles p
        JOIN user_role_assignments r ON r.user_id=p.id WHERE p.id=:id"""), {"id": user["id"]}).mappings().one_or_none()
    if current is None or not current["active"] or current["role"] != "admin":
        raise PermissionError()
    if assignment["role"] != "admin" or not data["active"]:
        other = db.execute(text("""SELECT 1 FROM user_profiles p JOIN user_role_assignments r ON r.user_id=p.id
            WHERE p.active AND r.role='admin' AND p.id<>:id LIMIT 1"""), {"id": user_id}).scalar()
        if not other:
            raise ValueError("At least one active administrator is required")
    name = nonempty(data["name"]) if data.get("name") not in (None, "") else None
    if db.execute(text("UPDATE user_profiles SET active=:active, name=coalesce(:name, name) WHERE id=:id"),
                  dict(id=user_id, active=data["active"], name=name)).rowcount != 1:
        raise LookupError()
    db.execute(text("UPDATE user_role_assignments SET role=:role, department_id=:department WHERE user_id=:id"),
               dict(assignment, id=user_id))
    db.execute(text("""DELETE FROM faculty_allocations f USING course_offerings o, subjects s
        WHERE f.user_id=:id AND f.offering_id=o.id AND o.subject_id=s.id
        AND (:role <> 'faculty' OR s.department_id IS DISTINCT FROM :department)"""), dict(assignment, id=user_id))
    record(db, user["id"], "account.access.update", "user", user_id, assignment["department"])
    return jsonify(id=user_id)


@admin.get("/audit")
@academic_endpoint
def audit_events(db, user):
    department = user.get("department_id")
    require(user, "audit.read", department)
    where = "WHERE department_id=:department" if user["role"] == "hod" else ""
    rows = db.execute(text(f"SELECT * FROM audit_logs {where} ORDER BY id DESC LIMIT 100"), {"department": department}).mappings()
    return jsonify(items=[dict(row) for row in rows])


@click.command("bootstrap-accounts")
@click.option("--department-id", type=int)
def bootstrap_accounts(department_id):
    """Approve initial accounts listed in local environment configuration."""
    try:
        with database(os.environ["DATABASE_URL"]).begin() as db:
            for role in ("admin", "faculty"):
                for raw in os.getenv(f"BOOTSTRAP_{role.upper()}_EMAILS", "").split(","):
                    if not raw.strip():
                        continue
                    email = normalized_email(raw)
                    if not db.execute(text("SELECT 1 FROM user_profiles WHERE email=:email"), {"email": email}).scalar():
                        create_account(db, email, account_fields(dict(role=role, department_id=department_id)))
    except (ValueError, SQLAlchemyError, KeyError):
        raise click.ClickException("Account bootstrap failed. Check the database and bootstrap settings.") from None
    click.echo("Bootstrap configuration processed.")

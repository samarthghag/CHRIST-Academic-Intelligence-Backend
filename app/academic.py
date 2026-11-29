"""Read academic offerings within the authenticated user's trusted scope."""
from sqlalchemy import text


def list_offerings(connection, user, offering_id=None):
    sql = """SELECT o.id, s.code, s.name AS subject, p.name AS programme,
                    sem.name AS semester, sec.name AS section, y.name AS academic_year,
                    p.department_id
             FROM course_offerings o
             JOIN subjects s ON s.id = o.subject_id
             JOIN sections sec ON sec.id = o.section_id
             JOIN semesters sem ON sem.id = sec.semester_id
             JOIN programmes p ON p.id = sem.programme_id
             JOIN academic_years y ON y.id = o.academic_year_id
             WHERE s.department_id = p.department_id"""
    params = {}
    if user["role"] == "faculty":
        sql += " AND p.department_id = :department_id AND EXISTS (SELECT 1 FROM faculty_allocations f WHERE f.offering_id = o.id AND f.user_id = :user_id)"
        params["department_id"] = user.get("department_id")
        params["user_id"] = user["id"]
    elif user["role"] == "hod":
        if user["department_id"] is None:
            return []
        sql += " AND p.department_id = :department_id"
        params["department_id"] = user["department_id"]
    elif user["role"] != "admin":
        return []
    if offering_id is not None:
        sql += " AND o.id = :offering_id"
        params["offering_id"] = offering_id
    sql += " ORDER BY y.name, p.name, sem.name, sec.name, s.name"
    return [dict(row) for row in connection.execute(text(sql), params).mappings()]


def offering_department(connection, user, offering_id):
    items = list_offerings(connection, user, offering_id)
    if not items:
        raise PermissionError()
    return items[0]["department_id"]

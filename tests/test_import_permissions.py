from sqlalchemy import create_engine, text
import pytest
from app.imports import preview


def test_preview_checks_faculty_allocation_and_enrollment():
    engine = create_engine("sqlite://")
    with engine.begin() as db:
        for sql in [
            "CREATE TABLE assessments (id INTEGER, offering_id INTEGER, maximum NUMERIC)",
            "CREATE TABLE course_offerings (id INTEGER, subject_id INTEGER, section_id INTEGER)",
            "CREATE TABLE subjects (id INTEGER, department_id INTEGER)",
            "CREATE TABLE sections (id INTEGER, semester_id INTEGER)",
            "CREATE TABLE semesters (id INTEGER, programme_id INTEGER)",
            "CREATE TABLE programmes (id INTEGER, department_id INTEGER)",
            "CREATE TABLE faculty_allocations (offering_id INTEGER, user_id INTEGER)",
            "CREATE TABLE course_enrolments (offering_id INTEGER, student_id INTEGER)",
            "CREATE TABLE students (id INTEGER, register_number TEXT, active BOOLEAN, department_id INTEGER)",
            "INSERT INTO programmes VALUES (1,1)", "INSERT INTO semesters VALUES (1,1)",
            "INSERT INTO sections VALUES (1,1)", "INSERT INTO subjects VALUES (1,1)",
            "INSERT INTO course_offerings VALUES (1,1,1)", "INSERT INTO assessments VALUES (1,1,40)",
            "INSERT INTO faculty_allocations VALUES (1,7)", "INSERT INTO students VALUES (1,'S1',true,1)",
            "INSERT INTO course_enrolments VALUES (1,1)",
        ]:
            db.execute(text(sql))
        data = b"register_number,mark\nS1,20\n"
        assert preview(db, {"role": "faculty", "id": 7, "department_id": 1}, 1, 1, "marks.csv", data)["valid"]
        with pytest.raises(PermissionError):
            preview(db, {"role": "faculty", "id": 8, "department_id": 1}, 1, 1, "marks.csv", data)
        with pytest.raises(PermissionError):
            preview(db, {"role": "hod", "id": 7}, 1, 1, "marks.csv", data)
        result = preview(db, {"role": "admin", "id": 1}, 1, 1, "marks.csv", b"register_number,mark\nS2,20\n")
        assert not result["valid"] and result["valid_count"] == 0

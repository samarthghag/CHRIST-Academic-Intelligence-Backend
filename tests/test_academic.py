from sqlalchemy import create_engine, text
from app.academic import list_offerings


def test_offerings_are_scoped_to_department_and_allocation():
    engine = create_engine("sqlite://")
    with engine.begin() as db:
        for statement in [
            "CREATE TABLE course_offerings (id INTEGER, subject_id INTEGER, section_id INTEGER, academic_year_id INTEGER)",
            "CREATE TABLE subjects (id INTEGER, code TEXT, name TEXT, department_id INTEGER)",
            "CREATE TABLE sections (id INTEGER, name TEXT, semester_id INTEGER)",
            "CREATE TABLE semesters (id INTEGER, name TEXT, programme_id INTEGER)",
            "CREATE TABLE programmes (id INTEGER, name TEXT, department_id INTEGER)",
            "CREATE TABLE academic_years (id INTEGER, name TEXT)",
            "CREATE TABLE faculty_allocations (offering_id INTEGER, user_id INTEGER)",
            "INSERT INTO programmes VALUES (1, 'P1', 1), (2, 'P2', 2)",
            "INSERT INTO semesters VALUES (1, 'S1', 1), (2, 'S2', 2)",
            "INSERT INTO sections VALUES (1, 'A', 1), (2, 'B', 2)",
            "INSERT INTO subjects VALUES (1, 'X', 'One', 1), (2, 'Y', 'Two', 2)",
            "INSERT INTO academic_years VALUES (1, 'Year')",
            "INSERT INTO course_offerings VALUES (1, 1, 1, 1), (2, 2, 2, 1)",
            "INSERT INTO faculty_allocations VALUES (1, 7)",
        ]:
            db.execute(text(statement))
        assert len(list_offerings(db, {"role": "admin"})) == 2
        assert [x["id"] for x in list_offerings(db, {"role": "hod", "department_id": 2})] == [2]
        assert [x["id"] for x in list_offerings(db, {"role": "faculty", "id": 7, "department_id": 1})] == [1]
        assert list_offerings(db, {"role": "faculty", "id": 8, "department_id": 1}) == []
        assert list_offerings(db, {"role": "faculty", "id": 7, "department_id": 2}) == []
        assert list_offerings(db, {"role": "unknown"}) == []

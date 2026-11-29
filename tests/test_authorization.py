from app.authorization import Principal, allowed


def test_admin_and_inactive_denial():
    assert allowed(Principal("admin", True), "users.manage")
    assert not allowed(Principal("admin", False), "users.manage")
    assert not allowed(Principal("admin", True), "unknown")


def test_hod_scope_and_prohibited_actions():
    hod = Principal("hod", True, department_id=3)
    assert allowed(hod, "offering.read", department_id=3)
    assert not allowed(hod, "offering.read", department_id=4)
    assert not allowed(hod, "offering.read")
    assert not allowed(hod, "marks.upload", department_id=3)
    assert not allowed(hod, "users.manage", department_id=3)


def test_faculty_scope_is_allocated_or_assigned():
    faculty = Principal("faculty", True, offering_ids=frozenset({7}), mentee_ids=frozenset({9}))
    assert allowed(faculty, "marks.upload", offering_id=7)
    assert not allowed(faculty, "marks.upload", offering_id=8)
    assert not allowed(faculty, "marks.publish", offering_id=7)
    assert allowed(faculty, "mentoring.write", student_id=9)
    assert not allowed(faculty, "mentoring.read", student_id=10)
    assert not allowed(faculty, "allocation.manage", department_id=3)

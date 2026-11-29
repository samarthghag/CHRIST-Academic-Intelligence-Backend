"""Central authorization decisions for trusted, server-loaded identities.

Callers must load the identity, department and allocations from the database.
This module is not authentication and does not grant API access by itself.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    role: str
    active: bool
    department_id: int | None = None
    offering_ids: frozenset[int] = frozenset()
    mentee_ids: frozenset[int] = frozenset()


def allowed(principal, action, *, department_id=None, offering_id=None, student_id=None):
    if not principal.active or principal.role not in {"admin", "hod", "faculty"}:
        return False
    if principal.role == "admin":
        return action in {"users.manage", "academic.manage", "allocation.manage", "offering.read", "marks.upload", "marks.publish", "mentoring.read", "mentoring.write", "reports.export", "audit.read"}
    if principal.role == "hod":
        return (department_id is not None and department_id == principal.department_id and
                action in {"allocation.manage", "offering.read", "mentoring.read", "reports.export", "audit.read"})
    if action in {"offering.read", "marks.upload", "reports.export"}:
        return offering_id is not None and offering_id in principal.offering_ids
    if action in {"mentoring.read", "mentoring.write"}:
        return student_id is not None and student_id in principal.mentee_ids
    # Faculty publishing must additionally be enabled by an approved workflow.
    return False

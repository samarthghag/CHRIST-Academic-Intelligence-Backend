# Database design

| Migration | Records and invariants |
|---|---|
| 001 | Profiles, role assignments, academic masters, offerings, allocations, enrolments and assessments. |
| 002 | One application role per user, linking timestamp and audit events. Review existing multi-role records before applying. |
| 003 | Import batches, errors and normalized rows. A published snapshot links to its batch and previous version. A trigger seals the version against row additions, updates or deletes. |
| 004 | Append-only departmental policy versions. |
| 005 | Mentoring assignments and follow-up history. One active assignment per student. |
| 006 | Owned AI threads, parent-linked analysis runs and references to exact marks versions. |
| 007 | Immutable HOD approval and rejection records for the optional reviewed-publication workflow. |
| 008 | The account invitation timestamp. |
| 009 | Draft import state and saved column mapping. |
| 010 | Structured intervention plans and referential links to their progress records. |

The application locks an assessment during publication, rejects stale batches and checks current enrolment. Corrections preserve omitted prior rows and require a reason. Version headers retain the maximum and coverage denominator. The historical schema draft is superseded by numbered migrations.

RLS is enabled on application tables. Academic access runs through Flask. Use separate migration and runtime credentials in staging, with explicitly scoped privileges and an approved backend-only RLS access strategy.

Migration 011 adds an optional staff name to user profiles. Existing email-only approvals remain valid.

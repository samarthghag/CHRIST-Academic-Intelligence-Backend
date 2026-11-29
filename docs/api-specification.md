# API specification

Paths are relative to `/api`. Academic APIs require a Clerk bearer session. List responses contain `items`. Administrative lists can return `next_after`. Errors contain `error` and a relevant HTTP status.

| Methods and resource | Purpose |
|---|---|
| GET /health, /ready | Process and database readiness |
| GET /me, /dashboard, /offerings | Verified profile, scoped overview and course offerings. Dashboard metrics include distinct rostered students, published-record coverage, unpublished assessment count, import state counts, mentoring follow-ups, academic-year summaries, role-scoped recent activity and per-assessment averages/coverage. Admins receive department aggregates; HODs receive programme, semester, section and subject aggregates. Learner counts appear only when configured thresholds exist. All metrics are restricted to the authenticated user's authorized offerings or department. |
| GET /analytics/overview | Scoped comparisons filtered by academic context |
| GET, POST /users and PATCH /users/{id} | Admin preapproval and access management |
| POST /users/{id}/invite | Explicit Admin request for a Clerk invitation to an active preapproved account |
| GET, POST /academic/{entity} and PATCH /academic/{entity}/{id} | Admin master data, offerings and assessments. HOD can read authorized structure. |
| GET, PUT, DELETE /offerings/{id}/allocations | Admin and department HOD faculty allocation |
| GET /offerings/{id}/eligible-faculty | Active faculty whose department matches the offering |
| GET, PUT, DELETE /offerings/{id}/enrolments | Scoped read and admin updates |
| GET /offerings/{id}/assessments | Scoped assessment list, with each latest published marks-version ID when available |
| GET, POST /departments/{id}/policies | Admin policy versions |
| GET /audit | Admin or scoped HOD events |
| POST /offerings/{id}/comparison | Common present students, normalized percentage-point change |
| POST /offerings/{id}/longitudinal | Three to twenty distinct published assessments in one authorized offering; returns exact marks and policy versions, roster coverage, normalized scores, common-present cohort, averages and point changes. Normalization alone does not establish academic comparability. |
| GET /offerings/{id}/weighted-results | Deterministic results using explicitly configured weight, status and rounding rules |
| GET, POST /mentoring/assignments | Scoped list and admin assignment |
| GET, POST /mentoring/assignments/{id}/records | Scoped follow-up history and authorized writes |
| GET, POST /mentoring/assignments/{id}/plans | Scoped intervention plans and latest recorded status |
| POST /mentoring/assignments/{id}/end | Close assignment while retaining history |
| GET, POST /ai/threads and GET, PATCH /ai/threads/{id} | Owned, scoped threads |
| POST /ai/threads/{id}/runs | Allowlisted analysis and exact dataset references |
| POST /reports/performance and /reports/mentoring | Authorized PDF, XLSX and CSV exports; performance PDFs and workbooks include normalized-average charts when data supports them |
| POST /reports/learner-classification | Version-specific, policy-aware learner classification export for an authorized offering; explicitly labels classifications as not configured until thresholds exist |
| POST /reports/remedial-monitoring | Export active authorized mentoring assignments, latest progress, review status and current intervention plan; records an audit event per exported assignment |
| POST /reports/marks-history | Import validation or version change exports |
| POST /reports/scoped-performance and /reports/student | Filtered cross-offering and individual performance exports; individual PDF and Excel reports chart normalized Present scores when available |
| POST /reports/grouped-performance | Authorized grouped department, programme, semester, section or subject performance exports |
| GET /marks-review and GET, POST /marks-review/offerings/{id}/assessments/{id}/batches/{id} | Department HOD queue and decisions in reviewed mode |

For assessment-scoped endpoints, prefix the suffix with `/offerings/{offering_id}/assessments/{assessment_id}`.

| Suffix | Purpose |
|---|---|
| POST /import-preview, GET or POST /imports | Validate or save a CSV or XLSX batch. POST uses multipart `file` and optional JSON `mapping`. |
| POST /import-columns | Inspect bounded headers and suggest unambiguous mappings. |
| POST /imports/{id}/validate | Validate a saved draft against current enrolments. |
| GET /imports/{id}/errors, GET /imports/{id}/source, POST /imports/{id}/archive | Row errors, original access and private archival. |
| POST /imports/{id}/publish | Publish a transactionally sealed version. Corrections require a reason. |
| GET /versions, /analytics, /results | Version history, statistics and student results. Analytics and results accept `version_id` and `policy_id`. |
| GET /versions/{id}/changes | Exact row differences from the preceding immutable snapshot |

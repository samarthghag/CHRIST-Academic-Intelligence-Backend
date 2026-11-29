# Historical starter acceptance report

This report records the starter workspace before the repositories were split. For the current layout and connection settings, see the [backend README](../README.md) and [deployment guide](deployment-guide.md).

# CHRIST Academic Intelligence final project status

The application is usable locally with synthetic records. Staging and faculty-pilot acceptance remain blocked by missing private service configuration, an approved deployment target and institutional decisions. No staging URL has been issued.

## Configuration check on 27 November 2026

The Flask health check returned HTTP 200. Its database readiness check returned HTTP 503. The local backend has a Clerk secret, issuer, signing-key URL, Supabase project URL and the approved Admin and Faculty bootstrap mappings. `DATABASE_URL`, private Storage bucket configuration and AI provider credentials are missing. Live account provisioning, linking and dashboard sign-in remain open.

The first live setup step is to configure the Supabase PostgreSQL connection string in the protected backend environment. Verify the target database, apply migrations 001–010 to approved synthetic staging, then verify readiness and provision the approved staff accounts before the Clerk browser check. Supabase Storage also needs its private bucket and backend key.

The prior full baseline recorded 33 backend tests passing with disposable PostgreSQL. The current checkout run below passes 36 tests against a fresh disposable PostgreSQL cluster. Earlier frontend production-build, Ruff and desktop/mobile smoke checks also passed. Chromium rendered the Admin, Faculty and HOD workspaces using locally signed test sessions, simulated Clerk identity responses and synthetic PostgreSQL. Admin saw both seeded offerings, and Faculty saw the one allocated offering. The API returned HTTP 403 for Faculty access to user management and HTTP 401 for unauthenticated dashboard access. The Admin and Faculty screenshots are in the ignored local artifacts directory. These checks leave live acceptance open.

## Current-checkout verification on 27 November 2026

The current backend settings file is present, but its variable-name check found no `DATABASE_URL`; secret values were not read or displayed. The frontend local settings and both environment templates are present. No Git metadata exists in this project folder.

The current dashboard overview now returns scoped distinct roster counts, course enrolments, academic-year assessment summaries, per-assessment normalized averages and coverage, configured learner distributions, the count of assessments with no published version, import counts by state, active mentees, due reviews and recent role-scoped activity. Learner distributions are omitted when applicable thresholds are not configured. Faculty mentoring and import activity are limited to the faculty member's assigned scope; HOD mentoring and audit activity are limited to the assigned department. The frontend labels unpublished assessments separately instead of implying they have zero marks.

Admin dashboard aggregates now report department performance, while HOD aggregates report performance by programme, semester, section and subject within the authorized department. These averages are weighted by included normalized marks, keep policy versions separate, and disclose that they are not CIA/ESE-weighted or proof of assessment equivalence. Published but incomplete assessments remain in coverage counts even if they have no included results.

Performance exports now include maximum marks, whether classification thresholds were configured, and the resulting learner-category counts. The assessment workspace also supports longitudinal comparisons across three to twenty distinct published assessments in one authorized offering. Each result names its exact marks and policy versions, reports roster coverage, normalizes by each assessment's maximum, and compares only learners marked Present in every selected snapshot. It warns that normalization alone does not establish academic comparability.

Individual, single-offering, scoped and grouped performance PDFs and Excel workbooks now include normalized-score or normalized-average bar charts when the relevant values are available. The charts are derived from the same authorized, version-specific results as their tables. They do not appear in CSV, and PDF/XLSX exports remain usable when no chartable values can be calculated.

The analytics workspace can export selected authorized snapshots grouped by department, programme, semester, section or subject. The grouped template preserves policy-version splits, includes coverage and included-result counts, adds PDF/Excel charts when data supports them, and audits each selected offering. Faculty cannot request department-wide exports.

Dedicated learner-classification exports now include roster identity, exact marks version, maximum marks, policy version and configured classification thresholds; when thresholds are absent, the export explicitly labels classifications as not configured. Remedial-monitoring exports include only active assignments within the caller's existing mentoring scope, latest progress and review status, and the current intervention plan. Both export paths audit their sensitive output.

| Command | Result |
|---|---|
| `python -m pytest -q -p no:cacheprovider -rs` from `backend`, with `PYTHONPATH=..\\.local-deps` and `TEST_POSTGRES_URL` set to a fresh local PostgreSQL 17.12 cluster | 36 passed, 0 failed, 0 skipped. The seven PostgreSQL workflow tests ran; migrations 001–010 were applied in isolated test schemas. Trend tests cover three assessments, version and policy references, coverage, common-present cohort, percentage-point changes, invalid selection counts and unauthorized access. Report tests verify PDF generation, CSV classification columns, and embedded performance charts in offering, scoped, grouped and individual Excel workbooks. |
| `npm run build` from `frontend` | Passed; TypeScript project build and Vite production bundle completed. |
| `python -m ruff check app tests --select F` from `backend` | Passed. Ruff was installed in the local Python environment after the existing wrapper was found without its native executable. |
| `node tests/browser-smoke.cjs` with a temporary Playwright Core install, isolated frontend copy without local env files, and local Chrome | Passed desktop (1440px) and mobile (375px) navigation, keyboard skip link, fail-closed workspace route and synthetic assessment-chart checks. The temporary test dependency and copy were removed. |
| Flask test client: `GET /api/health`, `GET /api/ready` | HTTP 200 and HTTP 503 respectively; readiness correctly fails closed without `DATABASE_URL`. |

These are local checks only. The temporary PostgreSQL cluster was stopped and removed after testing. No local backend process remained available on `127.0.0.1:5000`; the health/readiness results above are from Flask's test client. Authenticated browser workflows and staging services remain unverified.

### Remaining implementation against the Master Project Instruction

| Requirement | Work remaining |
|---|---|
| Part 10: Dashboards | Admin department and HOD programme/semester/section/subject aggregates are implemented locally. Remaining work includes authenticated staging journeys, richer longitudinal department comparisons, and Faculty upcoming tasks only if supported task data is added. |
| Parts 8 and 9: Marks and analytics | Complete assessment templates and lifecycle controls. Longitudinal normalized trends across three or more distinct published assessments are implemented within one offering and use the exact selected marks versions and common-present cohort. Agree on institutional policies and the publication workflow before applying either to official data. |
| Part 11: AI workspace | Expand the dataset explorer, natural-language tool selection and available visualizations beyond the current approved-tool workflow. Verify the optional external provider after institutional approval. |
| Part 13: Reports | Local synthetic exports now cover individual students, performance by offering and selected assessment, grouped department/programme/semester/section/subject performance, learner classification, remedial monitoring, mentoring, import validation and marks-version changes. Authenticated staging acceptance and broader accessibility checks remain open. |
| Parts 3, 14, 17 and 18: Launch | Publish approved privacy, terms and support details. Finish accessibility and load testing, edge rate limits, staging database grants, private Storage verification, and the authenticated pilot for all three staff roles. |

## Master acceptance assessment

The following counts are based on the 55 checks in Part 20 of the Master Project Instruction. Each check counts once. A locally verified implementation can satisfy a software check, while checks that require live services remain open.

| Section | Checks met | Open checks |
|---|---:|---|
| Public website | 5/7 | Final landing-page acceptance and approved privacy and terms content |
| Authentication | 3/6 | Live Clerk sign-in, supplied account mappings and sign-out |
| Roles | 2/5 | Authenticated browser acceptance of the three role dashboards |
| Academic management | 4/4 | |
| Marks | 8/8 | |
| Analytics | 6/6 | |
| AI workspace | 5/6 | Configured provider acceptance |
| Mentoring | 4/4 | |
| Reports | 4/4 | |
| Quality and deployment | 4/5 | Staging security acceptance |

**45 of 55 checks met (82%, rounded).** The quality score counts documented staging blockers, as Part 20 permits. Live staging remains unverified.

## Feature status

| Module | Status | Completion | Implementation details | Remaining work |
|---|---|---|---|---|
| Landing page | Partially Complete | Responsive page verified | Public navigation, features, illustrative analytics, workflow and login | Approved support details, privacy policy and terms |
| Frontend | Needs Verification | Build and public smoke verified | React, TypeScript, role-aware workspace, charts, forms and feedback | Authenticated browser and full accessibility testing |
| Backend | Partially Complete | Local workflows verified | Flask, signed identity, scoped academic operations, marks, analytics, mentoring, reports and AI | Further operational rate limits and load testing |
| Database | Needs Verification | Ten migrations verified locally | PostgreSQL identity, academic data, marks, policies, mentoring, AI and audit | Supabase migration and runtime-role verification |
| Authentication | Needs Verification | Signed JWTs and mock-provider flows verified | Primary-email verification, preapproved first-login linking, role resolution and Clerk invitations | Verify configured Clerk instance, initial addresses, invitation delivery and sign-out |
| Role-based access | Needs Verification | Synthetic allow and deny cases passed | Department bounds, course allocations, mentor assignments and saved-analysis scope | Staging role and private Storage verification |
| Admin dashboard | Needs Verification | Implemented locally | Account and academic administration, department performance aggregates, scoped overview, academic-year, roster/coverage, policy-configured learner distribution, import/mentoring metrics, recent audit activity, policies, reports and audit log | Authenticated staging journey and richer longitudinal department comparisons |
| HOD dashboard | Needs Verification | Implemented locally | Department-scoped overview, programme/semester/section/subject aggregates, per-assessment coverage and performance, configured learner distribution, recent department audit activity, allocations, publication review, analytics and exports | Authenticated staging journey and longitudinal aggregate trends |
| Faculty dashboard | Needs Verification | Implemented locally | Allocated-course overview, distinct roster count, per-assessment coverage/performance, configured learner distribution, scoped import activity, assigned mentees and due reviews | Authenticated staging journey and upcoming task list |
| Academic management | Partially Complete | Core V1 operations verified | Master entities, offering creation, enrolment, departmental allocation, assessment maximum and policy versions | Assessment structure templates and fuller lifecycle controls |
| Marks imports | Needs Verification | CSV and XLSX workflow verified locally | Manual CSV entry, detected mapping, previews, drafts, line errors, batch history and archival | Live private Supabase Storage and source retention approval |
| Marks versioning | Needs Verification | Concurrent local publication verified | Immutable versions, stale-batch rejection, row differences, reasons, and optional HOD approval | Confirm authorized publication workflow and test on staging |
| Academic analytics | Partially Complete | Core calculations and synthetic three-assessment trends verified | Normalization by assessment maximum, coverage, ranking, two-assessment movement, longitudinal common-present cohort, classification, and explicitly configured weights, rounding and pass criteria | Official policy selection and further comparable cohort/department trend views |
| AI workspace | Partially Complete | Local analysis and access checks verified | Scoped single- or multi-offering summaries, distribution and comparison bars, an accessible learner-comparison scatter plot, saved branches and version-linked exports | Live provider approval and verification, broader analysis intent, and additional chart types where data supports them |
| Mentoring | Needs Verification | Synthetic workflow verified | Assignment, intervention plans, follow-ups, review dates, progress statuses and exports | Authenticated pilot acceptance |
| Reports | Partially Complete | Synthetic PDF, XLSX and CSV workflows verified | Individual, scoped and grouped performance, learner classification, remedial monitoring, mentoring, import validation and marks-version changes; authorized scope, policy/source versions and sensitive export auditing | Authenticated staging acceptance, report accessibility and end-to-end staff pilot |
| Security | Needs Verification | Application boundary checks verified | Exact origins, scoped requests, immutable history, audit, private bucket guard and AI data minimization | Traffic limits, staging grants and storage policies, retention and independent review |
| Testing | Needs Verification | Current checkout: 36 tests passed with disposable PostgreSQL; Ruff, frontend build and desktop/mobile smoke passed | Synthetic dashboard role/scope checks, migrations, publication concurrency, correction history, mentoring, reports, AI scope and import archival mock | Run authenticated browser workflows, workload and accessibility checks on approved staging |
| Deployment | Blocked | Configuration and guide prepared | Vercel SPA routing, Render startup and health, secure environment templates and faculty instructions | Approved Git remote, credentials, deployed smoke checks and pilot acceptance |

## Verification

| Check | Result |
|---|---|
| Backend suite | 36 passed, 0 failed, 0 skipped with disposable PostgreSQL 17.12, including policy-configured and unconfigured learner-classification exports, denied cross-department access, scoped remedial monitoring and overdue-review reporting |
| Database migrations | 001–010 applied in isolated schemas. The publication tests verified simultaneous submissions, rejection of stale batches, preserved row history, and enforced HOD review. |
| Frontend production build | `npm run build` passed. Strict unused TypeScript checks passed. |
| Browser | The prior desktop and mobile smoke checks passed for responsive navigation, keyboard skip link, fail-closed workspace access and assessment analytics. The updated synthetic fixture was then opened in the integrated browser; the three-assessment trend line and learner-comparison scatter charts rendered with accessible descriptions and no horizontal document overflow. The updated Node smoke runner itself was not rerun. |
| Static checks | Ruff F-family checks, Python compilation, Node syntax validation and Vercel JSON parsing passed. |
| Service integration | Signed synthetic Clerk tokens and simulated Clerk invitation, Supabase Storage and AI services passed application tests. Live integrations remain pending. |

The first PostgreSQL run exposed a byte-order mark in the original foundation migration. It was removed and the migrations passed on retry. Storage tests exposed a Python import alias that interfered with patching the mock. The alias was corrected and the full suite passed.

## Technical implementation and deployment

React and TypeScript provide the public site and authenticated staff workspace. Flask registers administration, marks, performance, mentoring, AI and report blueprints. PostgreSQL keeps scope and source-version records. Original uploads remain in a server-side database blob until archival to a configured private Supabase bucket. The API verifies the bucket's private status before upload and checks source integrity on private downloads. ReportLab was added for PDF output. Excel uses the existing OpenPyXL dependency.

The optional external explanation adapter receives predefined methodology prompts. Student records, submitted questions and calculated results stay within the application. Saved analyses retain exact marks version references. Users who lose access to a source offering can no longer reopen those runs.

The workspace has no Git metadata. Database verification uses disposable PostgreSQL with synthetic records. Live migrations, account invitations and deployment remain pending.

## Outstanding decisions and actions

| Area | Type | Action that resolves it |
|---|---|---|
| Repository and hosting | Configuration | Provide the approved Git checkout or remote and identify the existing Vercel and Render staging projects. |
| Live services | External configuration | Configure staging issuer, JWKS, Clerk backend secret, allowed origins, PostgreSQL connection and private Supabase bucket in protected environment settings. Apply migrations to synthetic staging and verify the runtime role, health checks and private downloads. |
| Initial accounts | Approval and configuration | Provision the configured Admin and Faculty accounts and verify Clerk sign-in for each role. Approve a real HOD account when supplied. |
| Assessment policy | Institutional decision | Supply approved CIA/ESE maxima and weights, pass criteria, rounding, absent/missing/withheld/exempt treatment and learner thresholds. Save them as academic policy versions. |
| Publication | Institutional decision | Select the approved administrator, faculty or HOD-reviewed mode. Publication defaults to disabled. |
| AI external processing | Institutional decision | Approve the provider and processing terms before enabling the external explanation adapter. |
| Retention and public content | Institutional decision | Approve retention for originals, marks, mentoring and analysis history. Supply institutional support, privacy and terms text. |
| Security and faculty pilot | Verification | Configure edge limits and dedicated database grants, verify external service boundaries and run the authenticated pilot journey with synthetic records. |
| Feature depth | Code | Complete assessment lifecycle/templates, richer role-specific aggregate scorecards, broader longitudinal comparisons across comparable department-wide datasets, and expand AI analysis/chart coverage before broad adoption. |

See the [faculty pilot guide](faculty-pilot.md), [deployment guide](deployment-guide.md), [API specification](api-specification.md), [testing strategy](testing-strategy.md), and [security architecture](security-architecture.md).

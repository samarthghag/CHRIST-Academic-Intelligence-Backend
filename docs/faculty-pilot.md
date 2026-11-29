# Faculty pilot guide

Use the approved staging link after the project owner verifies the environment. Sign in through Clerk with the approved faculty account. Your workspace should list only your assigned synthetic course offerings.

1. Open **Marks imports**, select one of your courses and choose an assessment.
2. Upload a synthetic XLSX workbook with one sheet or a CSV with `register_number,mark,status`. Use the synthetic identifiers supplied for the pilot. A present result needs a numeric mark. An explicitly non-present status uses a blank mark. Validate a duplicate and an out-of-bounds mark and check that both appear in the errors.
3. Save a draft or a validated batch. Validate the draft before choosing **Archive original**. Publish if your role has permission under the approved workflow. In reviewed mode, ask the department HOD to review the batch and the staging administrator to publish it.
4. In **Analytics and reports**, check coverage and the source version. Compare two compatible published assessments and download a PDF, XLSX and CSV.
5. In **Mentoring**, create an intervention plan for a synthetic mentee and record a follow-up linked to the plan. Confirm that the plan's progress status updates.
6. In **AI workspace**, create a thread and ask for a summary or distribution. Confirm the displayed source version and explanation mode. Reopen the conversation and branch from an earlier result.
7. Sign out and confirm the protected workspace asks you to sign in again.

Report bugs through the project owner's approved channel. Include the role, page, expected behavior and synthetic reproduction steps. Omit credentials, academic identifiers and marks from bug reports.

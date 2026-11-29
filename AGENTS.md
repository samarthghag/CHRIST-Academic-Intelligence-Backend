# Instructions for Codex

You are working on CHRIST Academic Intelligence, a confidential academic records application.

## Non-negotiable rules

1. Read `README.md` and the relevant files in `docs/` before changing code.
2. Do not invent academic policies, assessment weightages, pass marks, or learner thresholds. Keep them configurable and request clarification when needed.
3. Never expose student marks, names, register numbers, Clerk secrets, Supabase secrets, database credentials, or AI API keys in logs, prompts, frontend bundles, tests, or commits.
4. Never send direct identifiers to an external AI provider. Use pseudonymous row references and the minimum data required.
5. All academic data access must be authorized server-side. Never trust role, subject, offering, or student IDs supplied by the browser.
6. Verify Clerk session JWTs on the Flask backend. Map Clerk subject IDs to internal users and roles.
7. Do not assume Clerk tokens automatically work with Supabase `auth.uid()`. Any direct Supabase/RLS integration must be explicitly configured and tested.
8. Do not put Supabase secret keys or AI provider keys in frontend code.
9. Marks imports must be validated and committed atomically. Failed imports must not partially update official marks.
10. Never overwrite a published marks version. Corrections create a new version and retain the previous version, reason, actor, timestamp, and changed-record summary.
11. Every analysis result must record the academic scope and source dataset/marks version.
12. Use deterministic Python functions for calculations. The LLM may select approved tools and explain results, but must not invent or calculate official marks itself.
13. Do not execute arbitrary LLM-generated Python or SQL against production data.
14. Add or update tests for every behavior change, especially permissions, imports, versioning, and calculations.
15. Make focused changes. Do not rewrite unrelated files or introduce dependencies without explaining why.

## Workflow

- First inspect the repository and report the plan.
- Implement one milestone at a time.
- Run relevant tests and lint/build checks.
- Summarize changed files, commands run, test results, known gaps, and next step.
- Stop and ask when a requirement is ambiguous or conflicts with these rules.

## Roles

- Admin: system and academic configuration, user management, broad access.
- HOD: department-wide monitoring, faculty allocation, review.
- Faculty: own allocated course offerings, marks, analytics, and assigned mentees.
- No student or mentor login in Version 1.

## Architecture

- Frontend: React + TypeScript + Vite.
- Backend: Flask REST API.
- Authentication: Clerk.
- Database and private file storage: Supabase.
- AI: provider-neutral external API adapter.
- Hosting target: Vercel frontend, Render backend.

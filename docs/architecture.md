# Architecture

## System boundaries

1. React frontend: presentation and user interaction only.
2. Clerk: identity authentication and session issuance.
3. Flask API: JWT verification, internal user mapping, authorization, business rules, imports, analytics, AI orchestration.
4. Supabase PostgreSQL: canonical academic records, versioned marks, analysis metadata.
5. Supabase private Storage: original uploaded files and generated exports.
6. External AI provider: intent interpretation and explanation through approved tools only.

## Authentication and authorization

The backend verifies every Clerk session JWT, resolves its subject to an internal user profile, and loads the internal role and allocations. Never trust a role or scope sent by the browser.

Clerk JWTs do not automatically populate Supabase `auth.uid()`. Any direct Supabase/RLS integration must be explicitly configured and tested. The initial architecture routes sensitive access through Flask.

## Academic scope

Version 1 supports one department. Include a department identifier in academic entities where useful so future multi-department expansion does not require destructive redesign.

Faculty access is restricted to allocated course offerings and assigned mentees. HOD access is department-wide. Admin access follows configured administrative permissions.

## Marks versioning

A published marks version is immutable. A correction creates a new version linked to the prior version. Store import batch, actor, reason, timestamp, row-level changes, validation summary, and publication status. Use a database transaction to publish the new version atomically.

Every analysis run stores references to the exact marks/dataset versions it used.

Drafts retain the original source and the chosen column mapping. The optional reviewed workflow separates department HOD approval from administrator publication. Publication locks the assessment and checks the draft's validated base version. Original files move from temporary server-side storage to the configured private Supabase bucket before publication in production mode.

## AI safety

Only allowlisted application tools calculate and retrieve academic results. Python computes official statistics within the trusted offering scope.

The current adapter sends only predefined methodology prompts to an optional provider. Questions, records, internal identifiers and calculated results stay in the application. Saved runs are visible only while the user retains access to every source offering.

## Environments

Maintain local, staging, and production Supabase projects and separate Clerk instances/configurations where feasible. Never use production student records in local development.

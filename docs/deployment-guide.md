# Connect staging

1. In the protected Render environment or local ignored `.env`, set `DATABASE_URL` to the staging Supabase PostgreSQL direct or session-pooler connection URI for the backend runtime role. Use the project's connection details and a URL-encoded password. Scope the role's grants to the application's operations and configure its server-side RLS access.
2. Using a separate migration credential, apply the numbered SQL files in `database/migrations` once, in order, with `psql -v ON_ERROR_STOP=1 -f <file>`. Check the target environment and migration history before applying each file. Each migration manages its own transaction. Keep RLS enabled and restrict anonymous and authenticated browser roles.
3. Create a private Storage bucket for import originals. Set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` and `SUPABASE_MARKS_BUCKET` on the backend. Use the same staging project for PostgreSQL and Storage.
4. Configure `CLERK_ISSUER`, `CLERK_JWKS_URL` and `CLERK_SECRET_KEY`. Set `CLERK_AUTHORIZED_PARTIES` and `CORS_ORIGINS` to the exact Vercel frontend origin. Provision approved accounts in the staging department before sign-in. The `flask --app app bootstrap-accounts --department-id <id>` command reads the protected bootstrap mappings.
5. Deploy the Render blueprint from the repository root. In Vercel, set `VITE_API_BASE_URL` to the deployed Render origin and `VITE_CLERK_PUBLISHABLE_KEY` to the matching public key, then rebuild the frontend.
6. Check `/api/health` for process health and `/api/ready` for database connectivity and schema availability. Verify staff sign-in, scoped offerings, and a private upload and download with synthetic records. Verify anonymous access to that object is denied. Publication and external AI default to disabled.

For local development use a synthetic database, a development Clerk instance, and the exact origin `http://localhost:5173`. See the [faculty pilot](faculty-pilot.md) for the staff journey.

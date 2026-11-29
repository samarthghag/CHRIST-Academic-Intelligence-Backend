# Testing strategy

Use synthetic fixtures throughout. Run `python -m pytest -q` from the backend repository root. Set `TEST_POSTGRES_URL` only for a disposable PostgreSQL environment. Workflow tests create a uniquely named schema, apply migrations and remove their schema. They cover simultaneous publication, correction history, scoped analytics, mentoring permissions, reports, saved AI analyses and auditing. Unit checks cover signed synthetic Clerk tokens, parsing, normalization, privacy and startup configuration.

Run `npm ci` and `npm run build` from the frontend repository root to check TypeScript and the production bundle. Run browser checks for desktop and mobile public navigation, authentication redirects and role-specific workflows. On staging, verify private Storage and blocked direct browser access, origin restrictions, denied cross-role operations and the complete pilot journey with synthetic records.

For the desktop and mobile smoke test, run `node tests/browser-smoke.cjs` with Playwright Core available to Node. Set `PLAYWRIGHT_BROWSER_PATH` to a local Chromium executable and `SMOKE_FRONTEND_URL` to a Vite instance running with an empty `VITE_CLERK_PUBLISHABLE_KEY`. This exercises the public page, fail-closed workspace and a synthetic fixture for the shared assessment charts while all external browser requests are blocked.

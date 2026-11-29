# CHRIST Academic Intelligence API

The Flask service verifies Clerk sessions and resolves staff permissions before reading or writing academic records in Supabase PostgreSQL. Original uploads are archived in private Supabase Storage. The [React frontend](https://github.com/samarthghag/CHRIST-Academic-Intelligence) uses this API.

## Run locally

From this repository root, create a Python 3.12 virtual environment and install `requirements.txt`. Copy `.env.example` to the ignored `.env`. Configure Clerk and a synthetic PostgreSQL database, then run `flask --app app run`. The frontend uses the API origin without the `/api` suffix.

See the [deployment guide](docs/deployment-guide.md) for Supabase, Render and frontend configuration. Run `python -m pytest -q` for backend checks. Integration tests require `TEST_POSTGRES_URL` for a disposable synthetic database.

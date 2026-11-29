# Database migrations

Apply the numbered SQL migrations from 001 through 011 in filename order on PostgreSQL 15 or newer. Apply each file once per environment and stop on the first error. The application does not apply migrations at runtime.

Do not apply migrations to production until they have been reviewed and tested against a staging database. Add RLS/grants tests for every exposed table.

See the [database design](../../docs/database-design.md) for the migration contents and the [deployment guide](../../docs/deployment-guide.md) for staging setup.

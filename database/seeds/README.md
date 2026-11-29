# Seed data

Use synthetic data only in development. Never commit real student records, register numbers, marks, or identifiable sample spreadsheets.

The PostgreSQL workflow tests build a synthetic offering, accounts, assessment data and enrolment in an isolated schema. For a persistent synthetic environment, follow the [deployment guide](../../docs/deployment-guide.md) and create sample records through the administrator workspace.

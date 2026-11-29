# Security architecture

The API verifies Clerk bearer signatures, issuer, times and exact authorized party, then checks the verified primary email. A preapproved active account maps to a database role. First sign-in can link the Clerk subject to that account. Public registration confers no application access. Account access changes are audited, and a transaction lock protects the final active administrator.

Academic routes check the relevant role, offering, department, allocation, mentor or thread owner. HOD cannot upload or publish marks. Published marks versions are immutable. Sensitive responses have `Cache-Control: no-store`. Errors omit database parameters. Original-file downloads and reports use backend permission checks and are audited.

Storage uses a private Supabase bucket. The backend verifies the original's digest on retry and download. AI intent selection runs locally. An enabled external adapter receives a predefined methodology question with zero academic records or user-authored input.

Before accepting staging, verify exact origins, Clerk verified-email configuration, private bucket access, deny-by-default browser database access, backend-only credentials, approved policies and retention. Configure traffic rate limits for authentication, file uploads and AI requests at the hosting edge and verify them with synthetic requests.

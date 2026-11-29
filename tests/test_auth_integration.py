from datetime import datetime, timedelta, timezone
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from app.auth import AccessDenied, authenticate


@pytest.mark.parametrize("account", ("linked", "preapproved", "unapproved"))
def test_verified_token_and_approved_profile(monkeypatch, account):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    db = create_engine("sqlite://", poolclass=StaticPool)
    with db.begin() as c:
        c.execute(text("CREATE TABLE user_profiles (id INTEGER, clerk_subject TEXT, email TEXT, active BOOLEAN, linked_at DATETIME)"))
        c.execute(text("CREATE TABLE user_role_assignments (user_id INTEGER, role TEXT, department_id INTEGER)"))
        c.execute(text("""CREATE TABLE audit_logs (actor_id INTEGER, department_id INTEGER, action TEXT, entity_type TEXT, entity_id INTEGER)"""))
        if account != "unapproved":
            c.execute(text("INSERT INTO user_profiles VALUES (1, :subject, 'synthetic@example.test', true, NULL)"),
                      {"subject": "user_test" if account == "linked" else None})
            c.execute(text("INSERT INTO user_role_assignments VALUES (1, 'faculty', 2)"))
    class Keys:
        def get_signing_key_from_jwt(self, token):
            return type("Key", (), {"key": private.public_key()})()
    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"primary_email_address_id": "email_1", "email_addresses": [{"id": "email_1", "email_address": "synthetic@example.test", "verification": {"status": "verified"}}]}
    for key, value in {"CLERK_ISSUER": "https://id.example.test", "CLERK_JWKS_URL": "https://id.example.test/jwks", "CLERK_SECRET_KEY": "test", "DATABASE_URL": "sqlite://", "CLERK_AUTHORIZED_PARTIES": "http://localhost:5173"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr("app.auth.jwks_client", lambda _: Keys())
    monkeypatch.setattr("app.auth.database", lambda _: db)
    monkeypatch.setattr("app.auth.requests.get", lambda *a, **kw: Response())
    now = datetime.now(timezone.utc)
    claims = {"sub": "user_test", "iss": "https://id.example.test", "iat": now, "nbf": now, "exp": now + timedelta(minutes=2), "azp": "http://localhost:5173"}
    token = jwt.encode(claims, private, algorithm="RS256")
    if account == "unapproved":
        with pytest.raises(AccessDenied):
            authenticate(token)
    else:
        assert authenticate(token)["role"] == "faculty"
        assert authenticate(token)["role"] == "faculty"
    with db.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM audit_logs WHERE action='account.link'")).scalar_one() == int(account == "preapproved")
    claims["azp"] = "https://untrusted.example.test"
    with pytest.raises(AccessDenied):
        authenticate(jwt.encode(claims, private, algorithm="RS256"))
    claims["azp"] = "http://localhost:5173"
    claims["exp"] = now - timedelta(seconds=1)
    with pytest.raises(jwt.ExpiredSignatureError):
        authenticate(jwt.encode(claims, private, algorithm="RS256"))

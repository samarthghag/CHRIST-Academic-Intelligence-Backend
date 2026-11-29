from app import create_app
from app.auth import AccessDenied


def test_me_rejects_anonymous():
    response = create_app().test_client().get("/api/me")
    assert response.status_code == 401


def test_me_fails_closed_without_configuration(monkeypatch):
    monkeypatch.setenv("CLERK_ISSUER", "")
    response = create_app().test_client().get("/api/me", headers={"Authorization": "Bearer test"})
    assert response.status_code == 503


def test_me_requires_approved_identity(monkeypatch):
    def deny(_):
        raise AccessDenied()
    monkeypatch.setattr("app.auth.authenticate", deny)
    response = create_app().test_client().get("/api/me", headers={"Authorization": "Bearer test"})
    assert response.status_code == 401


def test_me_returns_server_identity(monkeypatch):
    monkeypatch.setattr("app.auth.authenticate", lambda _: {"id": 1, "role": "faculty", "department_id": 2, "email": "synthetic@example.test"})
    response = create_app().test_client().get("/api/me", headers={"Authorization": "Bearer test"})
    assert response.status_code == 200 and response.json["role"] == "faculty"

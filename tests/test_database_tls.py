import pytest
from app.auth import ConfigurationError, database


@pytest.mark.parametrize("query,mode", [("", "require"), ("?sslmode=verify-full", "verify-full")])
def test_production_database_requires_tls(monkeypatch, query, mode):
    monkeypatch.setenv("APP_ENV", "production")
    database.cache_clear()
    engine = database("postgresql://localhost/synthetic" + query)
    try:
        # The engine merges connect_args immediately before the driver call.
        def inspect_connection(*args, **kwargs):
            assert kwargs["sslmode"] == mode
            raise StopIteration
        monkeypatch.setattr(engine.dialect, "connect", inspect_connection)
        with pytest.raises(StopIteration):
            engine.connect()
    finally:
        engine.dispose()
        database.cache_clear()


def test_production_database_rejects_insecure_ssl(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ConfigurationError):
        database("postgresql://localhost/synthetic?sslmode=disable")

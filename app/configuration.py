import os
from urllib.parse import urlsplit


def valid_https(value, *, origin=False):
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and bool(url.hostname) and url.username is None and url.password is None
                and not url.query and not url.fragment and (not origin or not url.path))
    except ValueError:
        return False


def validate_deployment():
    if os.getenv("APP_ENV") != "production":
        return
    required = ("DATABASE_URL", "CLERK_ISSUER", "CLERK_JWKS_URL", "CLERK_SECRET_KEY", "CORS_ORIGINS",
                "CLERK_AUTHORIZED_PARTIES", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_MARKS_BUCKET")
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        raise RuntimeError("Missing production setting names: " + ", ".join(missing))
    for name in ("CLERK_ISSUER", "CLERK_JWKS_URL", "SUPABASE_URL"):
        if not valid_https(os.environ[name]):
            raise RuntimeError(f"Invalid production URL setting {name}")
    for name in ("CORS_ORIGINS", "CLERK_AUTHORIZED_PARTIES"):
        if any(not valid_https(origin.strip(), origin=True) for origin in os.environ[name].split(",")):
            raise RuntimeError(f"Configure exact HTTPS origins in {name}")
    if not os.environ["DATABASE_URL"].startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
        raise RuntimeError("Production DATABASE_URL must target PostgreSQL")
    if os.getenv("MARKS_PUBLICATION_MODE", "disabled") not in {"disabled", "admin", "faculty", "reviewed"}:
        raise RuntimeError("Invalid MARKS_PUBLICATION_MODE")
    if os.getenv("AI_PROVIDER_ENABLED") == "true" and (
            not valid_https(os.getenv("AI_PROVIDER_URL", "")) or not os.getenv("AI_PROVIDER_API_KEY") or not os.getenv("AI_PROVIDER_MODEL")):
        raise RuntimeError("AI provider settings are incomplete")

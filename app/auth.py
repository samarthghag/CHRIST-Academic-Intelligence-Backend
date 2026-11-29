"""Verify Clerk sessions and resolve approved identities server-side."""
import os
from functools import lru_cache, wraps
from urllib.parse import quote

import jwt
import requests
from flask import g, jsonify, request
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from .audit import record


class ConfigurationError(Exception):
    pass


class AccessDenied(Exception):
    pass


@lru_cache(maxsize=1)
def jwks_client(url):
    return jwt.PyJWKClient(url, cache_jwk_set=True, lifespan=300, timeout=5)


@lru_cache(maxsize=1)
def database(url):
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    connect_args = {}
    if os.getenv("APP_ENV") == "production":
        sslmode = make_url(url).query.get("sslmode", "require")
        if sslmode not in {"require", "verify-ca", "verify-full"}:
            raise ConfigurationError("Production database connections require TLS")
        connect_args["sslmode"] = sslmode
    return create_engine(url, pool_pre_ping=True, hide_parameters=True, connect_args=connect_args)


def authenticate(token):
    issuer = os.getenv("CLERK_ISSUER", "").rstrip("/")
    jwks = os.getenv("CLERK_JWKS_URL", "")
    secret = os.getenv("CLERK_SECRET_KEY", "")
    db_url = os.getenv("DATABASE_URL", "")
    origins = {x.strip() for x in os.getenv("CLERK_AUTHORIZED_PARTIES", "").split(",") if x.strip()}
    if not all((issuer, jwks, secret, db_url, origins)):
        raise ConfigurationError()
    # The JWKS location is trusted configuration, never taken from the token.
    key = jwks_client(jwks).get_signing_key_from_jwt(token).key
    claims = jwt.decode(token, key, algorithms=["RS256"], issuer=issuer,
                        options={"require": ["exp", "iat", "nbf", "sub", "iss"], "verify_aud": False})
    if claims.get("azp") not in origins or claims.get("sts") == "pending":
        raise AccessDenied()
    subject = claims["sub"]
    if not isinstance(subject, str) or not subject:
        raise AccessDenied()
    response = requests.get("https://api.clerk.com/v1/users/" + quote(subject, safe=""),
                            headers={"Authorization": "Bearer " + secret}, timeout=5)
    response.raise_for_status()
    user = response.json()
    primary = user.get("primary_email_address_id")
    email = next((entry.get("email_address", "").strip().lower() for entry in user.get("email_addresses", [])
                  if entry.get("id") == primary and entry.get("verification", {}).get("status") == "verified"), "")
    if not email or user.get("banned") or user.get("locked"):
        raise AccessDenied()
    query = text("""SELECT p.id, p.email, r.role, r.department_id FROM user_profiles p
                    JOIN user_role_assignments r ON r.user_id = p.id
                    WHERE p.clerk_subject = :subject AND p.email = :email AND p.active = true
                    ORDER BY CASE r.role WHEN 'admin' THEN 1 WHEN 'hod' THEN 2 ELSE 3 END""")
    with database(db_url).begin() as connection:
        row = connection.execute(query, {"subject": subject, "email": email}).mappings().first()
        if row is None:
            linked = connection.execute(text("""UPDATE user_profiles SET clerk_subject = :subject,
                linked_at = CURRENT_TIMESTAMP WHERE email = :email AND active = true
                AND clerk_subject IS NULL AND EXISTS (SELECT 1 FROM user_role_assignments r
                WHERE r.user_id = user_profiles.id) AND NOT EXISTS
                (SELECT 1 FROM user_profiles previous WHERE previous.clerk_subject=:subject) RETURNING id"""),
                {"subject": subject, "email": email}).scalar_one_or_none()
            row = connection.execute(query, {"subject": subject, "email": email}).mappings().first()
            if linked is not None:
                record(connection, linked, "account.link", "user", linked)
    if not row:
        raise AccessDenied()
    return dict(row)


def require_auth(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or not auth[7:].strip():
            return jsonify(error="Authentication required"), 401
        try:
            g.user = authenticate(auth[7:].strip())
        except ConfigurationError:
            return jsonify(error="Authentication is not configured"), 503
        except (jwt.PyJWTError, AccessDenied, ValueError):
            return jsonify(error="Access denied"), 401
        except (requests.RequestException, SQLAlchemyError):
            return jsonify(error="Authentication service unavailable"), 503
        return fn(*args, **kwargs)
    return wrapped

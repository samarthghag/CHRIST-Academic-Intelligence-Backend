import os
from functools import wraps

from flask import g, jsonify, request
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .auth import database, require_auth


def academic_endpoint(fn):
    @require_auth
    @wraps(fn)
    def wrapped(**kwargs):
        try:
            with database(os.environ["DATABASE_URL"]).begin() as connection:
                return fn(connection, g.user, **kwargs)
        except PermissionError:
            return jsonify(error="Access denied"), 403
        except LookupError:
            return jsonify(error="Record unavailable"), 404
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except IntegrityError:
            return jsonify(error="Record conflicts with existing academic data"), 409
        except (SQLAlchemyError, KeyError):
            return jsonify(error="Academic data is unavailable"), 503
    return wrapped


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Provide a JSON object")
    return data


def positive_id(value):
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise ValueError("Select a valid record")
    return value


def nonempty(value, maximum=200):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or "\x00" in value:
        raise ValueError(f"Text is required and must be at most {maximum} characters")
    return value.strip()

"""Policy-neutral deterministic calculations for future authorized services."""
from decimal import Decimal, InvalidOperation


def percentage(mark, maximum):
    if mark is None:
        return None
    try:
        value, limit = Decimal(str(mark)), Decimal(str(maximum))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Marks and maximum must be numbers") from exc
    if not value.is_finite() or not limit.is_finite() or limit <= 0 or value < 0 or value > limit:
        raise ValueError("Marks must be between zero and a positive maximum")
    return value * 100 / limit


def mean_present(values):
    present = [Decimal(str(value)) for value in values if value is not None]
    if any(not value.is_finite() for value in present):
        raise ValueError("Values must be finite")
    return sum(present, Decimal(0)) / len(present) if present else None


def classify(value, thresholds):
    if value is None:
        return None
    if not thresholds:
        raise ValueError("Classification thresholds are not configured")
    parsed = [(Decimal(str(bound)), label) for bound, label in thresholds]
    if any(not bound.is_finite() or not isinstance(label, str) or not label.strip() for bound, label in parsed):
        raise ValueError("Invalid classification thresholds")
    if any(parsed[i][0] >= parsed[i + 1][0] for i in range(len(parsed) - 1)):
        raise ValueError("Thresholds must be strictly ascending")
    score = Decimal(str(value))
    if not score.is_finite():
        raise ValueError("Value must be finite")
    return next((label for bound, label in reversed(parsed) if score >= bound), None)

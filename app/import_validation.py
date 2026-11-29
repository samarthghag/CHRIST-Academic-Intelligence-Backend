"""Validate mapped mark rows without writing official records."""
from decimal import Decimal, InvalidOperation


def validate_rows(rows, eligible_registers, maximum):
    """Return normalized rows and row-numbered errors; all rows must pass."""
    try:
        maximum = Decimal(str(maximum))
        if not maximum.is_finite() or maximum <= 0:
            raise ValueError("Maximum must be positive")
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("Maximum must be positive") from exc
    seen, valid, errors = set(), [], []
    for line, row in enumerate(rows, start=2):
        register = str(row.get("register_number") or "").strip()
        if not register:
            errors.append((line, "Missing register number"))
            continue
        if register in seen:
            errors.append((line, "Duplicate register number"))
            continue
        seen.add(register)
        if register not in eligible_registers:
            errors.append((line, "Student is not enrolled in this offering"))
            continue
        raw = row.get("mark")
        status = str(row.get("status") or "present").strip().lower()
        if status not in {"present", "absent", "missing", "withheld", "exempt"}:
            errors.append((line, "Unsupported mark status"))
            continue
        if status != "present":
            if raw is not None and str(raw).strip():
                errors.append((line, "A non-present status must have a blank mark"))
                continue
            valid.append({"register_number": register, "mark": None, "status": status})
            continue
        if raw is None or str(raw).strip() == "":
            errors.append((line, "Missing mark requires an explicit policy"))
            continue
        try:
            mark = Decimal(str(raw).strip())
            if not mark.is_finite() or mark < 0 or mark > maximum or mark.as_tuple().exponent < -6:
                raise ValueError()
        except (InvalidOperation, ValueError):
            errors.append((line, "Mark must be numeric and within the assessment maximum"))
            continue
        item = {"register_number": register, "mark": mark}
        if "status" in row:
            item["status"] = status
        valid.append(item)
    if not seen:
        errors.append((1, "No student rows found"))
    return (valid if not errors else []), errors

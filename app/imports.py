"""Read limited CSV/XLSX marks files and validate against authorized enrolments."""
import csv
import io
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import text
from .import_validation import validate_rows

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000


def read_sheet(filename, content):
    if not content or len(content) > MAX_BYTES:
        raise ValueError("File must be non-empty and no larger than 2 MB")
    suffix = Path(filename).suffix.lower()
    try:
        if suffix == ".csv":
            source = []
            for row in csv.reader(io.StringIO(content.decode("utf-8-sig")), strict=True):
                source.append(row)
                if len(source) > MAX_ROWS + 1:
                    raise ValueError("File exceeds the row limit")
        elif suffix == ".xlsx":
            with ZipFile(io.BytesIO(content)) as archive:
                entries = archive.infolist()
                if len(entries) > 1000 or sum(entry.file_size for entry in entries) > 20 * 1024 * 1024:
                    raise ValueError("Workbook expands beyond the allowed size")
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
            try:
                if len(workbook.sheetnames) != 1:
                    raise ValueError("Upload a workbook containing exactly one worksheet")
                source = []
                sheet = workbook.active
                sheet.reset_dimensions()
                for row in sheet.iter_rows(values_only=True):
                    if len(row) > 50:
                        raise ValueError("Workbook exceeds the column limit")
                    source.append(list(row))
                    if len(source) > MAX_ROWS + 1:
                        raise ValueError("File exceeds the row limit")
            finally:
                workbook.close()
        else:
            raise ValueError("Only CSV and XLSX files are supported")
    except (UnicodeDecodeError, BadZipFile, InvalidFileException, csv.Error, OSError, KeyError, ParseError, RuntimeError) as exc:
        raise ValueError("Could not read the uploaded file") from exc
    if not source or len(source) > MAX_ROWS + 1:
        raise ValueError("File is empty or exceeds the row limit")
    return source


def file_headers(row):
    headers = [str(value or "").strip().lower() for value in row]
    if not headers or len(headers) > 50 or not all(headers) or len(headers) != len(set(headers)) or any(len(header) > 120 for header in headers):
        raise ValueError("Provide unique, nonempty headings up to 120 characters, with a 50-column limit")
    return headers


def inspect_columns(filename, content):
    source = read_sheet(filename, content)
    headers = file_headers(source[0])
    aliases = {"register_number": {"register_number", "registration_number", "register_no", "reg_no"},
               "mark": {"mark", "marks", "score", "marks_obtained"}, "status": {"status", "mark_status"}}
    suggested = {}
    for field, options in aliases.items():
        matches = [header for header in headers if re.sub(r"[^a-z0-9]+", "_", header).strip("_") in options]
        if len(matches) == 1:
            suggested[field] = matches[0]
    return dict(columns=headers, suggested=suggested, row_count=len(source) - 1)


def read_rows(filename, content, mapping=None):
    source = read_sheet(filename, content)
    headers = file_headers(source[0])
    if mapping is None:
        if set(headers) not in ({"register_number", "mark"}, {"register_number", "mark", "status"}):
            raise ValueError("Provide register_number and mark columns, with optional status, or map your columns")
        mapping = dict(zip(headers, headers))
    if (not isinstance(mapping, dict) or set(mapping) not in ({"register_number", "mark"}, {"register_number", "mark", "status"})
            or any(not isinstance(value, str) or value not in headers for value in mapping.values())
            or len(set(mapping.values())) != len(mapping)):
        raise ValueError("Map each required field to a distinct file column")
    positions = {field: headers.index(source_name) for field, source_name in mapping.items()}
    workbook = Path(filename).suffix.lower() == ".xlsx"
    rows = []
    for line, row in enumerate(source[1:], 2):
        if workbook and len(row) < len(headers):
            row += [None] * (len(headers) - len(row))
        if len(row) != len(headers):
            raise ValueError(f"Row {line} does not match the header columns")
        if any(isinstance(value, str) and value.startswith("=") for value in row):
            raise ValueError(f"Row {line} contains a formula")
        rows.append({field: row[index] for field, index in positions.items()})
    return rows


def assessment_context(connection, user, offering_id, assessment_id, *, lock=False):
    if user["role"] not in {"admin", "faculty"}:
        raise PermissionError()
    query = """SELECT a.maximum, p.department_id FROM assessments a JOIN course_offerings o ON o.id = a.offering_id
               JOIN subjects s ON s.id = o.subject_id JOIN sections sec ON sec.id = o.section_id
               JOIN semesters sem ON sem.id = sec.semester_id JOIN programmes p ON p.id = sem.programme_id
               WHERE a.id = :assessment AND o.id = :offering AND s.department_id = p.department_id"""
    params = {"assessment": assessment_id, "offering": offering_id}
    if user["role"] == "faculty":
        query += " AND p.department_id=:department AND EXISTS (SELECT 1 FROM faculty_allocations f WHERE f.offering_id = o.id AND f.user_id = :user_id)"
        params["user_id"] = user["id"]
        params["department"] = user.get("department_id")
    if lock:
        query += " FOR UPDATE OF a"
    context = connection.execute(text(query), params).mappings().one_or_none()
    if context is None:
        raise PermissionError()
    return context


def enrolments(connection, offering_id, department):
    return {register: student for register, student in connection.execute(text("""SELECT s.register_number, s.id FROM students s
        JOIN course_enrolments e ON e.student_id = s.id WHERE e.offering_id = :offering
        AND s.active = true AND s.department_id=:department"""), dict(offering=offering_id, department=department))}


def check_file(connection, context, offering_id, filename, content, mapping=None):
    eligible = enrolments(connection, offering_id, context["department_id"])
    records = read_rows(filename, content, mapping)
    validated, errors = validate_rows(records, eligible, context["maximum"])
    result = {"valid": not errors, "row_count": len(records), "valid_count": len(validated),
              "errors": [{"row": number, "message": message} for number, message in errors]}
    rows = [dict(student=eligible[row["register_number"]], mark=row["mark"], status=row.get("status", "present")) for row in validated]
    return result, rows


def preview(connection, user, offering_id, assessment_id, filename, content, mapping=None):
    context = assessment_context(connection, user, offering_id, assessment_id)
    return check_file(connection, context, offering_id, filename, content, mapping)[0]


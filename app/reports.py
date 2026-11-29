import csv
import io
from datetime import date, datetime, timezone
from decimal import Decimal
from xml.sax.saxutils import escape

from flask import Blueprint, send_file
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle
from sqlalchemy import text

from .academic import list_offerings, offering_department
from .api import academic_endpoint, body, positive_id
from .analytics import classify, percentage
from .audit import record
from .imports import assessment_context
from .marks import batch_record, version_changes
from .mentoring import assignment_history, list_assignments
from .performance import LEARNERS, assessment_analysis, snapshot

reports = Blueprint("reports", __name__, url_prefix="/api/reports")
NAME = "CHRIST Academic Intelligence"


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export_file(file_format, title, metadata, headings, rows, chart_data=None, chart_title="Normalized average by assessment"):
    stream = io.BytesIO()
    metadata = [("Application", NAME), ("Report", title), ("Generated (UTC)", datetime.now(timezone.utc).isoformat()), *metadata]
    if file_format == "csv":
        csv_text = io.StringIO(newline="")
        writer = csv.writer(csv_text)
        writer.writerows([[safe_cell(value) for value in row] for row in [*metadata, [], headings, *rows]])
        stream.write(csv_text.getvalue().encode("utf-8-sig"))
        mimetype = "text/csv"
    elif file_format == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Results"
        sheet.append(headings)
        sheet.freeze_panes = "A2"
        for row in rows:
            sheet.append([safe_cell(value) for value in row])
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 25
        if chart_data:
            chart_sheet = workbook.create_sheet("Performance chart")
            chart_sheet.append(["Assessment", "Average (%)"])
            for label, value in chart_data:
                if value is not None:
                    chart_sheet.append([safe_cell(label), value])
            if chart_sheet.max_row > 1:
                chart = BarChart()
                chart.type = "bar"
                chart.title = chart_title
                chart.x_axis.title = "Average (%)"
                chart.y_axis.title = "Assessment"
                chart.x_axis.scaling.min = 0
                chart.x_axis.scaling.max = 100
                chart.x_axis.majorUnit = 20
                chart.add_data(Reference(chart_sheet, min_col=2, min_row=1, max_row=chart_sheet.max_row), titles_from_data=True)
                chart.set_categories(Reference(chart_sheet, min_col=1, min_row=2, max_row=chart_sheet.max_row))
                chart.height = 8
                chart.width = 16
                sheet.add_chart(chart, "A" + str(sheet.max_row + 3))
        context = workbook.create_sheet("Report details")
        for row in metadata:
            context.append([safe_cell(value) for value in row])
        workbook.save(stream)
        mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif file_format == "pdf":
        styles = getSampleStyleSheet()
        doc = SimpleDocTemplate(stream, pagesize=landscape(A4), title=title, author=NAME)
        elements = [Paragraph(NAME, styles["Heading2"]), Paragraph(escape(title), styles["Title"])]
        elements += [Paragraph(escape(f"{label}: {value}"), styles["BodyText"]) for label, value in metadata[2:]]
        if chart_data:
            values = [(label, value) for label, value in chart_data if value is not None]
            if values:
                chart = VerticalBarChart()
                chart.x = 48
                chart.y = 42
                chart.width = doc.width - 64
                chart.height = 110
                chart.data = [[value for _label, value in values]]
                chart.categoryAxis.categoryNames = [label for label, _value in values]
                chart.categoryAxis.labels.angle = 35
                chart.categoryAxis.labels.boxAnchor = "ne"
                chart.categoryAxis.labels.fontSize = 7
                chart.valueAxis.valueMin = 0
                chart.valueAxis.valueMax = 100
                chart.valueAxis.valueStep = 20
                chart.bars[0].fillColor = colors.HexColor("#17143A")
                chart.bars[0].strokeColor = colors.HexColor("#D4B65E")
                elements.extend([Paragraph(escape(chart_title), styles["Heading2"]),
                                 Drawing(doc.width, 185, chart), Spacer(1, 8)])
        table = LongTable([[Paragraph(escape(str(value if value is not None else "")), styles["BodyText"])
                            for value in row] for row in [headings, *rows]], colWidths=[(doc.width - 12) / len(headings)] * len(headings), repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E9D89A")),
                                   ("LINEBELOW", (0, 0), (-1, 0), 1, colors.HexColor("#17143A")),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F7FB")])]))
        doc.build([*elements, Spacer(1, 14), table])
        mimetype = "application/pdf"
    else:
        raise ValueError("Choose CSV, Excel, or PDF")
    stream.seek(0)
    return send_file(stream, as_attachment=True, download_name=f"academic-report.{file_format}", mimetype=mimetype)


@reports.post("/performance")
@academic_endpoint
def performance_report(db, user):
    data = body()
    offering_id = positive_id(data.get("offering_id"))
    offering = list_offerings(db, user, offering_id)
    if not offering:
        raise PermissionError()
    scope = offering[0]
    selections = data.get("assessments")
    if not isinstance(selections, list) or not 1 <= len(selections) <= 20 or any(not isinstance(item, dict) for item in selections):
        raise ValueError("Select one to twenty assessments")
    rows = []
    chart_data = []
    for item in selections:
        policy_id = (positive_id(item["policy_id"]) if item["policy_id"] is not None else 0) if "policy_id" in item else None
        result = assessment_analysis(db, user, offering_id, positive_id(item.get("assessment_id")),
                                     positive_id(item["version_id"]) if "version_id" in item else None,
                                     policy_id)
        source, measures = result["source"], result["measures"]
        average = measures["average_percentage"]
        learners = measures["learners"] or {}
        chart_data.append((source["name"], float(average) if average is not None else None))
        rows.append((source["name"], source["id"], source["maximum"], result["policy_version_id"],
                     measures["recorded_count"], measures["enrolled_count"], measures["included_count"],
                     float(average) if average is not None else None, measures["learners"] is not None,
                     learners.get("Slow Learner"), learners.get("Average Learner"), learners.get("Fast Learner")))
    response = export_file(data.get("format"), "Assessment performance",
                           [(key.replace("_", " ").title(), scope[key]) for key in ("code", "subject", "programme", "semester", "section", "academic_year")],
                           ("Assessment", "Marks version ID", "Maximum marks", "Policy version ID", "Recorded", "Roster",
                            "Included", "Average (%)", "Learner thresholds configured", "Slow learners",
                            "Average learners", "Fast learners"), rows, chart_data)
    record(db, user["id"], "report.performance.export", "offering", offering_id, scope["department_id"])
    return response


@reports.post("/learner-classification")
@academic_endpoint
def learner_classification_report(db, user):
    data = body()
    offering_id = positive_id(data.get("offering_id"))
    assessment_id = positive_id(data.get("assessment_id"))
    version_id = positive_id(data["version_id"]) if "version_id" in data else None
    policy_id = (0 if data["policy_id"] is None else positive_id(data["policy_id"])) if "policy_id" in data else None
    result = assessment_analysis(db, user, offering_id, assessment_id, version_id, policy_id)
    source, policy = result["source"], result["policy"]
    department_id = result["scope"]["department_id"]
    _version, marks = snapshot(db, offering_id, assessment_id, source["id"])
    student_ids = [row.student_id for row in marks]
    students = {}
    if student_ids:
        students = {row["id"]: row for row in db.execute(text("""SELECT id,register_number,name FROM students
            WHERE id=ANY(:students) AND department_id=:department"""),
            {"students": student_ids, "department": department_id}).mappings().all()}
    thresholds = policy.get("learner_minimums")
    bounds = list(zip([0, *thresholds], LEARNERS)) if thresholds else None
    rows = []
    for mark in marks:
        student = students.get(mark.student_id)
        if student is None:
            continue
        score = percentage(mark.mark, source["maximum"]) if mark.status == "present" else None
        if score is None and policy.get("status_treatment", {}).get(mark.status) == "zero":
            score = Decimal(0)
        category = classify(score, bounds) if bounds and score is not None else (
            "Not configured" if not bounds else "Not classified"
        )
        rows.append((student["register_number"], student["name"], mark.status, mark.mark,
                     source["maximum"], float(score) if score is not None else None, category))
    response = export_file(
        data.get("format"), "Learner classification",
        [("Offering ID", offering_id), ("Assessment ID", assessment_id),
         ("Marks version ID", source["id"]), ("Version number", source["version_number"]),
         ("Maximum marks", source["maximum"]), ("Policy version ID", result["policy_version_id"]),
         ("Learner thresholds configured", thresholds is not None)],
        ("Register number", "Student", "Status", "Mark", "Maximum", "Percentage (%)", "Classification"),
        rows,
    )
    record(db, user["id"], "report.learner-classification.export", "offering", offering_id, department_id)
    return response


@reports.post("/mentoring")
@academic_endpoint
def mentoring_report(db, user):
    data = body()
    assignment_id = positive_id(data.get("assignment_id"))
    items = list_assignments(db, user, assignment_id)
    if not items:
        raise PermissionError()
    assignment = items[0]
    rows = [(item["id"], item["meeting_date"], item["review_date"], item["status"], item["plan_id"])
            for item in assignment_history(db, assignment_id)]
    response = export_file(data.get("format"), "Mentoring progress", [("Assignment ID", assignment_id)],
                           ("Follow-up ID", "Meeting date", "Review date", "Status", "Intervention plan ID"), rows)
    record(db, user["id"], "report.mentoring.export", "assignment", assignment_id, assignment["department_id"])
    return response


@reports.post("/remedial-monitoring")
@academic_endpoint
def remedial_monitoring_report(db, user):
    data = body()
    assignments = [item for item in list_assignments(db, user) if item["ended_at"] is None]
    assignment_ids = [item["id"] for item in assignments]
    latest_records = {}
    latest_plans = {}
    if assignment_ids:
        latest_records = {row["assignment_id"]: row for row in db.execute(text("""SELECT DISTINCT ON (assignment_id)
            assignment_id,meeting_date,review_date,status FROM mentoring_records
            WHERE assignment_id=ANY(:ids) ORDER BY assignment_id,id DESC"""), {"ids": assignment_ids}).mappings().all()}
        latest_plans = {row["assignment_id"]: row for row in db.execute(text("""SELECT DISTINCT ON (p.assignment_id)
            p.assignment_id,p.id,p.goal,p.target_date,COALESCE((SELECT r.status FROM mentoring_records r
            WHERE r.plan_id=p.id ORDER BY r.id DESC LIMIT 1),'not_started') AS status
            FROM intervention_plans p WHERE p.assignment_id=ANY(:ids) ORDER BY p.assignment_id,p.id DESC"""),
            {"ids": assignment_ids}).mappings().all()}

    today = date.today()
    rows = []
    for assignment in assignments:
        latest = latest_records.get(assignment["id"], {})
        plan = latest_plans.get(assignment["id"], {})
        review_date = latest.get("review_date")
        review_state = ("Not scheduled" if review_date is None else
                        "Overdue" if review_date < today else
                        "Due" if review_date == today else "Scheduled")
        rows.append((assignment["id"], assignment["student"], assignment["mentor"], assignment["assigned_at"].isoformat(),
                     assignment["status"], latest.get("meeting_date"), review_date, review_state,
                     plan.get("goal"), plan.get("target_date"), plan.get("status")))

    response = export_file(
        data.get("format"), "Remedial monitoring",
        [("Scope", user["role"].title()), ("Active assignments", len(assignments))],
        ("Assignment ID", "Student", "Mentor", "Assigned at", "Progress", "Last meeting",
         "Review date", "Review status", "Plan goal", "Plan target", "Plan status"),
        rows,
    )
    for assignment in assignments:
        record(db, user["id"], "report.remedial-monitoring.export", "assignment",
               assignment["id"], assignment["department_id"])
    return response


@reports.post("/marks-history")
@academic_endpoint
def marks_history_report(db, user):
    data = body()
    offering = positive_id(data.get("offering_id"))
    assessment = positive_id(data.get("assessment_id"))
    source = positive_id(data.get("source_id"))
    kind = data.get("kind")
    metadata = [("Offering ID", offering), ("Assessment ID", assessment)]
    if kind == "validation":
        context = assessment_context(db, user, offering, assessment)
        batch = batch_record(db, offering, assessment, source)
        department = context["department_id"]
        title = "Import validation"
        metadata += [("Import batch", source), ("Batch state", batch["state"]), ("Rows checked", batch["row_count"])]
        headings = ("Row", "Issue")
        rows = db.execute(text("SELECT line,message FROM marks_import_errors WHERE batch_id=:id ORDER BY line"), {"id": source}).all()
    elif kind == "version":
        department = offering_department(db, user, offering)
        version, changes = version_changes(db, offering, assessment, source)
        title = "Marks version changes"
        metadata += [("Marks version", source), ("Previous version", version["previous_version_id"])]
        headings = ("Student ID", "Previous status", "Previous mark", "Current status", "Current mark")
        rows = [tuple(item[key] for key in ("student_id", "previous_status", "previous_mark", "current_status", "current_mark")) for item in changes]
    else:
        raise ValueError("Select a validation or marks-version report")
    response = export_file(data.get("format"), title, metadata, headings, rows)
    record(db, user["id"], f"report.{kind}.export", "import" if kind == "validation" else "version", source, department)
    return response


@reports.post("/scoped-performance")
@academic_endpoint
def scoped_report(db, user):
    data = body()
    selections = data.get("datasets")
    if not isinstance(selections, list) or not 1 <= len(selections) <= 100 or any(not isinstance(item, dict) for item in selections):
        raise ValueError("Select one to one hundred published assessments")
    scopes = {item["id"]: item for item in list_offerings(db, user)}
    rows = []
    chart_data = []
    audit_scopes = set()
    for item in selections:
        offering_id = positive_id(item.get("offering_id"))
        if offering_id not in scopes:
            raise PermissionError()
        scope = scopes[offering_id]
        policy_id = item.get("policy_id")
        result = assessment_analysis(db, user, offering_id, positive_id(item.get("assessment_id")),
                                     positive_id(item.get("version_id")), 0 if policy_id is None else positive_id(policy_id))
        measures = result["measures"]
        score = measures["average_percentage"]
        academic_scope = f"{scope['programme']} / {scope['semester']} / {scope['section']} / {scope['academic_year']}"
        learners = measures["learners"] or {}
        chart_data.append((f"{scope['code']} / {result['source']['name']}", float(score) if score is not None else None))
        rows.append((scope["subject"], academic_scope, result["source"]["name"], result["source"]["id"],
                     result["source"]["maximum"], result["policy_version_id"], measures["included_count"],
                     measures["enrolled_count"], float(score) if score is not None else None,
                     measures["learners"] is not None, learners.get("Slow Learner"),
                     learners.get("Average Learner"), learners.get("Fast Learner")))
        audit_scopes.add((offering_id, scope["department_id"]))
    response = export_file(data.get("format"), "Scoped academic performance", [("Selected sources", len(rows))],
                           ("Subject", "Academic context", "Assessment", "Marks version ID", "Maximum marks",
                            "Policy version ID", "Included", "Roster", "Average (%)", "Learner thresholds configured",
                            "Slow learners", "Average learners", "Fast learners"), rows, chart_data)
    for offering_id, department in sorted(audit_scopes):
        record(db, user["id"], "report.scoped.export", "offering", offering_id, department)
    return response


@reports.post("/grouped-performance")
@academic_endpoint
def grouped_performance_report(db, user):
    data = body()
    selections = data.get("datasets")
    group_by = data.get("group_by")
    valid_groups = ("department", "programme", "semester", "section", "subject")
    if group_by not in valid_groups:
        raise ValueError("Choose department, programme, semester, section, or subject")
    if group_by == "department" and user["role"] == "faculty":
        raise PermissionError()
    if not isinstance(selections, list) or not 1 <= len(selections) <= 100 or any(not isinstance(item, dict) for item in selections):
        raise ValueError("Select one to one hundred published assessments")

    scopes = {item["id"]: item for item in list_offerings(db, user)}
    department_names = {}
    if group_by == "department":
        department_ids = sorted({item["department_id"] for item in scopes.values()})
        if department_ids:
            department_names = {item["id"]: item["name"] for item in db.execute(
                text("SELECT id,name FROM departments WHERE id=ANY(:ids)"), {"ids": department_ids},
            ).mappings().all()}

    aggregates = {}
    audit_scopes = set()
    selected_sources = set()
    for item in selections:
        offering_id = positive_id(item.get("offering_id"))
        if offering_id not in scopes:
            raise PermissionError()
        assessment_id = positive_id(item.get("assessment_id"))
        version_id = positive_id(item.get("version_id"))
        policy_id = 0 if item.get("policy_id") is None else positive_id(item["policy_id"])
        source_key = (offering_id, assessment_id, version_id, policy_id)
        if source_key in selected_sources:
            raise ValueError("Select each assessment snapshot only once")
        selected_sources.add(source_key)

        scope = scopes[offering_id]
        result = assessment_analysis(db, user, offering_id, assessment_id, version_id, policy_id)
        measures = result["measures"]
        if group_by == "department":
            group = department_names.get(scope["department_id"], f"Department {scope['department_id']}")
        elif group_by == "semester":
            group = f"{scope['programme']} / {scope['semester']}"
        elif group_by == "section":
            group = f"{scope['programme']} / {scope['semester']} / {scope['section']}"
        elif group_by == "subject":
            group = f"{scope['code']} / {scope['subject']}"
        else:
            group = scope[group_by]

        key = (group, result["policy_version_id"])
        aggregate = aggregates.setdefault(key, dict(
            weighted_total=Decimal(0), included_count=0, recorded_count=0, roster_count=0, assessment_count=0,
        ))
        aggregate["assessment_count"] += 1
        aggregate["recorded_count"] += measures["recorded_count"]
        aggregate["roster_count"] += measures["enrolled_count"]
        if measures["average_percentage"] is not None and measures["included_count"]:
            aggregate["weighted_total"] += measures["average_percentage"] * measures["included_count"]
            aggregate["included_count"] += measures["included_count"]
        audit_scopes.add((offering_id, scope["department_id"]))

    rows = []
    chart_data = []
    for (group, policy_id), aggregate in sorted(aggregates.items()):
        included = aggregate["included_count"]
        roster = aggregate["roster_count"]
        average = aggregate["weighted_total"] / included if included else None
        chart_label = f"{group} / policy {policy_id if policy_id is not None else 'unconfigured'}"
        chart_data.append((chart_label, float(average) if average is not None else None))
        rows.append((group, policy_id, aggregate["assessment_count"], included,
                     f"{aggregate['recorded_count']} / {roster}",
                     float(average) if average is not None else None))

    title = f"{group_by.title()} performance summary"
    response = export_file(
        data.get("format"), title, [("Grouping", group_by.title()), ("Selected sources", len(selected_sources))],
        ("Group", "Policy version ID", "Published assessments", "Included results", "Recorded / roster", "Average (%)"),
        rows, chart_data,
    )
    for offering_id, department in sorted(audit_scopes):
        record(db, user["id"], "report.grouped-performance.export", "offering", offering_id, department)
    return response


@reports.post("/student")
@academic_endpoint
def student_report(db, user):
    data = body()
    offering_id = positive_id(data.get("offering_id"))
    student_id = positive_id(data.get("student_id"))
    department = offering_department(db, user, offering_id)
    selections = data.get("assessments")
    if not isinstance(selections, list) or not 1 <= len(selections) <= 20 or any(not isinstance(item, dict) for item in selections):
        raise ValueError("Select one to twenty assessments")
    rows = []
    for item in selections:
        source, values = snapshot(db, offering_id, positive_id(item.get("assessment_id")), positive_id(item.get("version_id")))
        target = next((row for row in values if row.student_id == student_id), None)
        if target is None:
            continue
        normalized = percentage(target.mark, source["maximum"])
        rows.append((source["name"], source["id"], target.status, target.mark, source["maximum"],
                     float(normalized) if normalized is not None else None))
    if not rows:
        raise LookupError()
    chart_data = [(row[0], row[5]) for row in rows]
    response = export_file(data.get("format"), "Individual assessment performance",
                           [("Offering ID", offering_id), ("Student ID", student_id)],
                           ("Assessment", "Marks version ID", "Status", "Raw mark", "Maximum", "Present percentage"),
                           rows, chart_data, "Normalized percentage by assessment")
    record(db, user["id"], "report.student.export", "offering", offering_id, department)
    return response

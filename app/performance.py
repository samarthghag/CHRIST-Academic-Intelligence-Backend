import json
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_HALF_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP
from statistics import median, pstdev

from flask import Blueprint, jsonify, request
from sqlalchemy import text

from .academic import list_offerings, offering_department
from .administration import require
from .analytics import classify, mean_present, percentage
from .api import academic_endpoint, body, positive_id
from .audit import record

performance = Blueprint("performance", __name__, url_prefix="/api")
NON_PRESENT = ("absent", "missing", "withheld", "exempt")
LEARNERS = ("Slow Learner", "Average Learner", "Fast Learner")
ROUNDING = {"half_up": ROUND_HALF_UP, "half_even": ROUND_HALF_EVEN, "half_down": ROUND_HALF_DOWN}


def percent_setting(raw):
    try:
        value = Decimal(str(raw))
        if value.is_finite() and 0 <= value <= 100 and value.as_tuple().exponent >= -6:
            return value
    except InvalidOperation:
        pass
    raise ValueError("Percentages must be between 0 and 100 with up to six decimal places")


def validate_policy(data):
    if set(data) - {"learner_minimums", "status_treatment", "assessment_weights", "pass_percentage", "rounding_places", "rounding_mode", "pass_basis"}:
        raise ValueError("Unsupported academic policy field")
    values = {}
    if "learner_minimums" in data:
        thresholds = data["learner_minimums"]
        if not isinstance(thresholds, list) or len(thresholds) != 2:
            raise ValueError("Provide the minimum percentages for average and fast learners")
        average, fast = map(percent_setting, thresholds)
        if not 0 < average < fast:
            raise ValueError("Learner minimums must be strictly ascending and above zero")
        values["learner_minimums"] = [str(average), str(fast)]
    if "status_treatment" in data:
        treatment = data["status_treatment"]
        if not isinstance(treatment, dict) or set(treatment) != set(NON_PRESENT) or any(x not in ("exclude", "zero") for x in treatment.values()):
            raise ValueError("Choose exclude or zero for each non-present status")
        values["status_treatment"] = treatment
    if "assessment_weights" in data:
        weights = data["assessment_weights"]
        if not isinstance(weights, dict) or not weights or any(not name.strip() or len(name) > 200 for name in weights):
            raise ValueError("Provide weights by assessment name")
        parsed = {key: percent_setting(value) for key, value in weights.items()}
        if sum(parsed.values()) != 100:
            raise ValueError("Assessment weights must sum to 100")
        values["assessment_weights"] = {key: str(value) for key, value in parsed.items()}
    if "pass_percentage" in data:
        values["pass_percentage"] = str(percent_setting(data["pass_percentage"]))
    if "rounding_places" in data:
        places = data["rounding_places"]
        if type(places) is not int or not 0 <= places <= 6:
            raise ValueError("Rounding places must be an integer from 0 to 6")
        values["rounding_places"] = places
    if "rounding_mode" in data:
        if data["rounding_mode"] not in tuple(ROUNDING):
            raise ValueError("Select a supported rounding mode")
        values["rounding_mode"] = data["rounding_mode"]
    if "pass_basis" in data:
        if data["pass_basis"] not in ("rounded", "unrounded"):
            raise ValueError("Choose whether passing uses unrounded or rounded results")
        values["pass_basis"] = data["pass_basis"]
    return values


def load_policy(db, department, policy_id=None):
    if policy_id == 0:
        return None, {}
    query = "SELECT id,settings FROM academic_policy_versions WHERE department_id=:department"
    if policy_id is not None:
        query += " AND id=:policy"
    row = db.execute(text(query + " ORDER BY id DESC LIMIT 1"), dict(department=department, policy=policy_id)).mappings().one_or_none()
    if policy_id is not None and row is None:
        raise LookupError()
    return (row["id"], row["settings"]) if row else (None, {})


@performance.route("/departments/<int:department_id>/policies", methods=["GET", "POST"])
@academic_endpoint
def policies(db, user, department_id):
    require(user, "academic.manage")
    if request.method == "GET":
        rows = db.execute(text("""SELECT id,settings,created_at FROM academic_policy_versions
            WHERE department_id=:department ORDER BY id DESC LIMIT 100"""), {"department": department_id}).mappings()
        return jsonify(items=[dict(row) for row in rows])
    settings = validate_policy(body())
    item_id = db.execute(text("""INSERT INTO academic_policy_versions (department_id,actor_id,settings)
        VALUES (:department,:actor,CAST(:settings AS jsonb)) RETURNING id"""),
        dict(department=department_id, actor=user["id"], settings=json.dumps(settings))).scalar_one()
    record(db, user["id"], "policy.create", "policy", item_id, department_id)
    return jsonify(id=item_id), 201


def summarize(rows, maximum, enrolled_count, policy):
    raw = [row.mark for row in rows if row.status == "present"]
    counts = Counter(row.status for row in rows)
    treatment = policy.get("status_treatment", {})
    percentages = [percentage(value, maximum) for value in raw]
    percentages.extend(Decimal(0) for row in rows if treatment.get(row.status) == "zero")
    bands = [0] * 5
    for value in percentages:
        bands[min(4, int(value // 20))] += 1
    learners = None
    if "learner_minimums" in policy:
        bounds = list(zip([0, *policy["learner_minimums"]], LEARNERS))
        learners = dict.fromkeys(LEARNERS, 0)
        for value in percentages:
            learners[classify(value, bounds)] += 1
    return dict(enrolled_count=enrolled_count, recorded_count=len(rows), included_count=len(percentages),
                statuses={status: counts[status] for status in ("present", *NON_PRESENT)},
                unrecorded_count=max(0, enrolled_count - len(rows)), raw_average=mean_present(raw),
                average_percentage=mean_present(percentages), highest=max(raw, default=None), lowest=min(raw, default=None),
                median=median(raw) if raw else None, standard_deviation=pstdev(raw) if raw else None,
                distribution=bands, learners=learners)


def snapshot(db, offering_id, assessment_id, version_id=None):
    params = dict(offering=offering_id, assessment=assessment_id, version=version_id)
    query = """SELECT v.id,v.version_number,v.maximum,v.enrolled_count,v.published_at,a.name
        FROM marks_versions v JOIN assessments a ON a.id=v.assessment_id
        WHERE v.offering_id=:offering AND v.assessment_id=:assessment"""
    if version_id is not None:
        query += " AND v.id=:version"
    version = db.execute(text(query + " ORDER BY v.version_number DESC LIMIT 1"), params).mappings().one_or_none()
    if version is None:
        raise LookupError()
    rows = db.execute(text("SELECT student_id,status,mark FROM marks_version_rows WHERE version_id=:id ORDER BY student_id"),
                      {"id": version["id"]}).all()
    return version, rows


def assessment_analysis(db, user, offering_id, assessment_id, version_id=None, policy_id=None):
    department = offering_department(db, user, offering_id)
    version, rows = snapshot(db, offering_id, assessment_id, version_id)
    policy_id, settings = load_policy(db, department, policy_id)
    return dict(scope=dict(department_id=department, offering_id=offering_id, assessment_id=assessment_id),
                source=dict(version), policy_version_id=policy_id, policy=settings,
                measures=summarize(rows, version["maximum"], version["enrolled_count"], settings))


def weighted_results(datasets, settings):
    """Return weighted results only for students covered by every configured component."""
    required = ("assessment_weights", "status_treatment", "rounding_places", "rounding_mode")
    if any(key not in settings for key in required):
        raise ValueError("Configure weights, status treatment and rounding before calculating weighted outcomes")
    if "pass_percentage" in settings and "pass_basis" not in settings:
        raise ValueError("Configure how the pass threshold is applied")
    treatment = settings["status_treatment"]
    scores = {}
    included = None
    for name, (version, rows) in datasets.items():
        weight = Decimal(settings["assessment_weights"][name]) / 100
        component = {}
        for row in rows:
            if row.status == "present":
                component[row.student_id] = percentage(row.mark, version["maximum"]) * weight
            elif treatment.get(row.status) == "zero":
                component[row.student_id] = Decimal(0)
        included = set(component) if included is None else included & component.keys()
        for student, score in component.items():
            scores[student] = scores.get(student, Decimal(0)) + score
    precision = Decimal(1).scaleb(-settings["rounding_places"])
    items = []
    for student in sorted(included or ()):
        total = scores[student]
        rounded = total.quantize(precision, rounding=ROUNDING[settings["rounding_mode"]])
        passed = None
        if "pass_percentage" in settings:
            basis = rounded if settings["pass_basis"] == "rounded" else total
            passed = basis >= Decimal(settings["pass_percentage"])
        items.append(dict(student_id=student, weighted_percentage=rounded, passed=passed))
    return items


@performance.get("/offerings/<int:offering_id>/weighted-results")
@academic_endpoint
def weighted(db, user, offering_id):
    department = offering_department(db, user, offering_id)
    policy_id, settings = load_policy(db, department, query_id("policy_id"))
    names = settings.get("assessment_weights")
    if not names:
        raise ValueError("No assessment weights are configured")
    configured = dict((row.name, row.id) for row in db.execute(text("SELECT id,name FROM assessments WHERE offering_id=:id"), {"id": offering_id}))
    if not names.keys() <= configured.keys():
        raise ValueError("The assessment configuration does not match the selected policy weights")
    datasets = {name: snapshot(db, offering_id, configured[name]) for name in names}
    return jsonify(scope=dict(department_id=department, offering_id=offering_id), policy_version_id=policy_id,
                   sources=[dict(version) for version, _rows in datasets.values()], items=weighted_results(datasets, settings))


def query_id(name):
    if name == "policy_id" and request.args.get(name) == "none":
        return 0
    return positive_id(request.args.get(name, type=int)) if name in request.args else None


@performance.get("/offerings/<int:offering_id>/assessments/<int:assessment_id>/analytics")
@academic_endpoint
def analytics(db, user, offering_id, assessment_id):
    return jsonify(assessment_analysis(db, user, offering_id, assessment_id, query_id("version_id"), query_id("policy_id")))


@performance.get("/offerings/<int:offering_id>/assessments/<int:assessment_id>/results")
@academic_endpoint
def student_results(db, user, offering_id, assessment_id):
    department = offering_department(db, user, offering_id)
    version, rows = snapshot(db, offering_id, assessment_id, query_id("version_id"))
    policy_id, policy = load_policy(db, department, query_id("policy_id"))
    bounds = list(zip([0, *policy["learner_minimums"]], LEARNERS)) if "learner_minimums" in policy else None
    ranked = sorted((row for row in rows if row.status == "present"), key=lambda row: (-row.mark, row.student_id))
    ranking = {}
    last_mark = None
    for position, row in enumerate(ranked, 1):
        if row.mark != last_mark:
            rank, last_mark = position, row.mark
        ranking[row.student_id] = rank
    items = []
    for row in rows:
        score = percentage(row.mark, version["maximum"])
        if score is None and policy.get("status_treatment", {}).get(row.status) == "zero":
            score = Decimal(0)
        items.append(dict(student_id=row.student_id, status=row.status, raw_mark=row.mark,
                          percentage=score, rank=ranking.get(row.student_id), learner=classify(score, bounds) if bounds else None))
    return jsonify(scope=dict(department_id=department, offering_id=offering_id, assessment_id=assessment_id),
                   source=dict(version), policy_version_id=policy_id, items=items)


@performance.post("/offerings/<int:offering_id>/comparison")
@academic_endpoint
def comparison(db, user, offering_id):
    department = offering_department(db, user, offering_id)
    data = body()
    first_id, second_id = [positive_id(data.get(key)) for key in ("first_assessment_id", "second_assessment_id")]
    if first_id == second_id and not (data.get("first_version_id") and data.get("second_version_id") and
                                      data["first_version_id"] != data["second_version_id"]):
        raise ValueError("Select two assessments or two different versions")
    first, second = [snapshot(db, offering_id, key, positive_id(data[field]) if field in data else None)
                     for key, field in ((first_id, "first_version_id"), (second_id, "second_version_id"))]
    return jsonify(scope=dict(department_id=department, offering_id=offering_id, assessment_ids=[first_id, second_id]),
                   sources=[dict(first[0]), dict(second[0])], items=movement(first, second),
                   method="Difference in normalized percentage points for students present in both snapshots")


@performance.post("/offerings/<int:offering_id>/longitudinal")
@academic_endpoint
def longitudinal(db, user, offering_id):
    department = offering_department(db, user, offering_id)
    data = body()
    selections = data.get("datasets")
    if not isinstance(selections, list) or not 3 <= len(selections) <= 20 or any(not isinstance(item, dict) for item in selections):
        raise ValueError("Select three to twenty published assessments")
    assessment_ids = [positive_id(item.get("assessment_id")) for item in selections]
    if len(set(assessment_ids)) != len(assessment_ids):
        raise ValueError("Select each assessment only once")

    sources = []
    scores = []
    for item, assessment_id in zip(selections, assessment_ids):
        version_id = positive_id(item["version_id"]) if "version_id" in item else None
        source, rows = snapshot(db, offering_id, assessment_id, version_id)
        requested_policy = item.get("policy_id")
        if requested_policy is None:
            policy_id = None
        elif type(requested_policy) is int and requested_policy == 0:
            policy_id = 0
        else:
            policy_id = positive_id(requested_policy)
        policy_version_id, _settings = load_policy(db, department, policy_id)
        present_scores = {row.student_id: percentage(row.mark, source["maximum"])
                          for row in rows if row.status == "present"}
        roster_count = source["enrolled_count"] or 0
        sources.append(dict(assessment_id=assessment_id, id=source["id"], name=source["name"],
                            version_number=source["version_number"], maximum=source["maximum"],
                            policy_version_id=policy_version_id, enrolled_count=roster_count,
                            recorded_count=len(rows), present_count=len(present_scores),
                            coverage_percentage=Decimal(len(rows) * 100) / roster_count if roster_count else None))
        scores.append(present_scores)

    common_students = set(scores[0]).intersection(*(set(item) for item in scores[1:]))
    items = []
    for student_id in sorted(common_students):
        values = [item[student_id] for item in scores]
        items.append(dict(student_id=student_id, percentages=values,
                          changes=[None, *(values[index] - values[index - 1] for index in range(1, len(values)))]))
    averages = [mean_present(item[student_id] for student_id in common_students) for item in scores]
    return jsonify(scope=dict(department_id=department, offering_id=offering_id),
                   method="Normalized percentage trends for students present in every selected snapshot",
                   comparability_note="Normalization adjusts for different maximum marks but does not establish equivalent assessment content or policy.",
                   sources=sources, included_count=len(common_students), averages=averages, items=items)


def movement(first, second):
    before, after = [{row.student_id: percentage(row.mark, version["maximum"]) for row in rows if row.status == "present"}
                     for version, rows in (first, second)]
    return [dict(student_id=key, first=before[key], second=after[key], change=after[key] - before[key])
            for key in sorted(before.keys() & after.keys())]


@performance.get("/dashboard")
@academic_endpoint
def dashboard(db, user):
    offerings = list_offerings(db, user)
    ids = [item["id"] for item in offerings]
    rows = db.execute(text("""SELECT a.id AS assessment_id,a.offering_id,a.name,a.maximum,v.id AS version_id,
        v.version_number,v.enrolled_count,COUNT(r.student_id) AS recorded_count
        FROM assessments a LEFT JOIN LATERAL (SELECT id,version_number,enrolled_count FROM marks_versions
            WHERE assessment_id=a.id ORDER BY version_number DESC LIMIT 1) v ON true
        LEFT JOIN marks_version_rows r ON r.version_id=v.id
        WHERE a.offering_id=ANY(:ids) GROUP BY a.id,v.id,v.version_number,v.enrolled_count ORDER BY a.offering_id,a.name"""),
        {"ids": ids}).mappings().all() if ids else []
    totals = dict(offerings=len(offerings), assessments=len(rows), published=sum(row["version_id"] is not None for row in rows))
    coverage = dict(
        published_records=sum(row["recorded_count"] for row in rows if row["version_id"] is not None),
        published_roster=sum(row["enrolled_count"] or 0 for row in rows if row["version_id"] is not None),
        unpublished_assessments=sum(row["version_id"] is None for row in rows),
    )
    enrolments = db.execute(text("""SELECT COUNT(DISTINCT student_id) AS students, COUNT(*) AS enrolments
        FROM course_enrolments WHERE offering_id=ANY(:ids)"""), {"ids": ids}).mappings().one() if ids else {
            "students": 0, "enrolments": 0,
        }
    published_ids = [row["version_id"] for row in rows if row["version_id"] is not None]
    version_rows = {}
    if published_ids:
        for item in db.execute(text("""SELECT version_id,status,mark FROM marks_version_rows
            WHERE version_id=ANY(:versions) ORDER BY version_id,student_id"""), {"versions": published_ids}).all():
            version_rows.setdefault(item.version_id, []).append(item)

    offering_by_id = {item["id"]: item for item in offerings}
    policies = {}
    assessment_performance = []
    for item in rows:
        scope = offering_by_id[item["offering_id"]]
        policy_id, settings = (None, {})
        measures = None
        if item["version_id"] is not None:
            department = scope["department_id"]
            if department not in policies:
                policies[department] = load_policy(db, department)
            policy_id, settings = policies[department]
            measures = summarize(version_rows.get(item["version_id"], []), item["maximum"],
                                 item["enrolled_count"], settings)
        assessment_performance.append(dict(
            scope=scope, assessment=item["name"], assessment_id=item["assessment_id"],
            version_id=item["version_id"], policy_version_id=policy_id,
            average_percentage=measures["average_percentage"] if measures else None,
            recorded_count=item["recorded_count"] if measures else 0,
            included_count=measures["included_count"] if measures else 0,
            roster_count=item["enrolled_count"] if measures else None,
            learners=measures["learners"] if measures else None,
        ))
    aggregate_levels = (("department",) if user["role"] == "admin" else
                        ("programme", "semester", "section", "subject") if user["role"] == "hod" else ())
    department_names = {}
    department_ids = sorted({item["department_id"] for item in offerings})
    if user["role"] == "admin" and department_ids:
        department_names = {item["id"]: item["name"] for item in db.execute(
            text("SELECT id,name FROM departments WHERE id=ANY(:ids)"), {"ids": department_ids},
        ).mappings().all()}
    aggregates = {}
    for item in assessment_performance:
        if item["version_id"] is None:
            continue
        scope = item["scope"]
        for level in aggregate_levels:
            if level == "department":
                name = department_names.get(scope["department_id"], f"Department {scope['department_id']}")
            elif level == "semester":
                name = f"{scope['programme']} / {scope['semester']}"
            elif level == "section":
                name = f"{scope['programme']} / {scope['semester']} / {scope['section']}"
            elif level == "subject":
                name = f"{scope['code']} / {scope['subject']}"
            else:
                name = scope[level]
            key = (level, name, item["policy_version_id"])
            aggregate = aggregates.setdefault(key, dict(
                weighted_total=Decimal(0), included_count=0, recorded_count=0, roster_count=0,
                assessment_count=0, offering_ids=set(),
            ))
            aggregate["recorded_count"] += item["recorded_count"]
            aggregate["roster_count"] += item["roster_count"] or 0
            aggregate["assessment_count"] += 1
            aggregate["offering_ids"].add(scope["id"])
            if item["average_percentage"] is not None and item["included_count"]:
                aggregate["weighted_total"] += item["average_percentage"] * item["included_count"]
                aggregate["included_count"] += item["included_count"]
    aggregate_performance = []
    for (level, name, policy_id), aggregate in sorted(aggregates.items()):
        roster_count = aggregate["roster_count"]
        aggregate_performance.append(dict(
            level=level, group=name, policy_version_id=policy_id,
            offering_count=len(aggregate["offering_ids"]), assessment_count=aggregate["assessment_count"],
            included_count=aggregate["included_count"], recorded_count=aggregate["recorded_count"],
            roster_count=roster_count,
            average_percentage=aggregate["weighted_total"] / aggregate["included_count"] if aggregate["included_count"] else None,
            coverage_percentage=Decimal(aggregate["recorded_count"] * 100) / roster_count if roster_count else None,
        ))
    import_counts = dict.fromkeys(("validated", "rejected", "published"), 0)
    if ids:
        for item in db.execute(text("""SELECT state,COUNT(*) AS count FROM marks_import_batches
            WHERE offering_id=ANY(:ids) GROUP BY state"""), {"ids": ids}).mappings().all():
            import_counts[item["state"]] = item["count"]

    departments = sorted({item["department_id"] for item in offerings})
    if user["role"] != "admin" and user.get("department_id") is not None:
        departments = [user["department_id"]]
    mentoring = dict(active_mentees=0, followups_due=0)
    if departments:
        mentor_filter = " AND a.mentor_id=:mentor" if user["role"] == "faculty" else ""
        parameters = {"departments": departments}
        if user["role"] == "faculty":
            parameters["mentor"] = user["id"]
        row = db.execute(text(f"""SELECT
            COUNT(*) FILTER (WHERE a.ended_at IS NULL AND COALESCE(r.status,'') <> 'closed') AS active_mentees,
            COUNT(*) FILTER (WHERE a.ended_at IS NULL AND COALESCE(r.status,'') <> 'closed'
                AND r.review_date <= CURRENT_DATE) AS followups_due
            FROM mentoring_assignments a
            LEFT JOIN LATERAL (SELECT status,review_date FROM mentoring_records
                WHERE assignment_id=a.id ORDER BY id DESC LIMIT 1) r ON true
            WHERE a.department_id=ANY(:departments){mentor_filter}"""), parameters).mappings().one()
        mentoring = dict(row)

    if user["role"] == "faculty":
        activity = db.execute(text("""SELECT 'marks_import.'||b.state AS action,a.name AS entity_type,b.created_at
            FROM marks_import_batches b JOIN assessments a ON a.id=b.assessment_id
            WHERE b.offering_id=ANY(:ids) ORDER BY b.id DESC LIMIT 10"""), {"ids": ids}).mappings().all() if ids else []
    elif user["role"] in ("admin", "hod"):
        where = "WHERE department_id=:department" if user["role"] == "hod" else ""
        parameters = {"department": user.get("department_id")} if user["role"] == "hod" else {}
        activity = db.execute(text(f"""SELECT action,entity_type,created_at FROM audit_logs {where}
            ORDER BY id DESC LIMIT 10"""), parameters).mappings().all()
    else:
        activity = []

    totals.update(rostered_students=enrolments["students"], course_enrolments=enrolments["enrolments"], **mentoring)
    year_overview = {}
    offering_years = {}
    for offering in offerings:
        year = offering["academic_year"]
        offering_years[offering["id"]] = year
        year_overview.setdefault(year, dict(academic_year=year, offerings=0, assessments=0, published=0))
        year_overview[year]["offerings"] += 1
    for item in rows:
        year = year_overview[offering_years[item["offering_id"]]]
        year["assessments"] += 1
        year["published"] += item["version_id"] is not None
    if user["role"] == "admin":
        counts = db.execute(text("""SELECT (SELECT COUNT(*) FROM students WHERE active) AS students,
            (SELECT COUNT(*) FROM user_profiles p JOIN user_role_assignments r ON r.user_id=p.id
                WHERE p.active AND r.role='faculty') AS faculty,
            (SELECT COUNT(*) FROM programmes WHERE active) AS programmes,
            (SELECT COUNT(*) FROM subjects WHERE active) AS subjects,
            (SELECT COUNT(*) FROM marks_import_batches WHERE state='validated') AS validated_imports""")).mappings().one()
        totals.update(counts)
    return jsonify(offerings=offerings, assessments=[dict(row) for row in rows], totals=totals,
                   coverage=coverage, imports=import_counts,
                   academic_years=sorted(year_overview.values(), key=lambda item: item["academic_year"]),
                   recent_activity=[dict(item) for item in activity],
                   assessment_performance=assessment_performance, aggregate_performance=aggregate_performance)


@performance.get("/analytics/overview")
@academic_endpoint
def scoped_overview(db, user):
    filters = {key: request.args.get(key) for key in ("programme", "semester", "section", "subject", "academic_year")}
    offerings = [item for item in list_offerings(db, user) if all(not value or item[key] == value for key, value in filters.items())]
    if not offerings:
        return jsonify(items=[], filters=filters)
    if len(offerings) > 100:
        raise ValueError("Narrow the filter to one hundred or fewer course offerings")
    ids = [item["id"] for item in offerings]
    contexts = {item["id"]: item for item in offerings}
    versions = db.execute(text("""SELECT DISTINCT ON (assessment_id) id,offering_id,assessment_id,maximum,enrolled_count
        FROM marks_versions WHERE offering_id=ANY(:ids) ORDER BY assessment_id,version_number DESC LIMIT 101"""), {"ids": ids}).mappings().all()
    if len(versions) > 100:
        raise ValueError("Narrow the filter to one hundred or fewer published assessments")
    title = {row.id: row.name for row in db.execute(text("SELECT id,name FROM assessments WHERE offering_id=ANY(:ids)"), {"ids": ids})}
    items = []
    policies = {}
    for version in versions:
        scope = contexts[version["offering_id"]]
        department = scope["department_id"]
        if department not in policies:
            policies[department] = load_policy(db, department)
        policy_id, settings = policies[department]
        rows = db.execute(text("SELECT status,mark FROM marks_version_rows WHERE version_id=:id"), {"id": version["id"]}).all()
        measures = summarize(rows, version["maximum"], version["enrolled_count"], settings)
        items.append(dict(scope=scope, assessment=title[version["assessment_id"]], assessment_id=version["assessment_id"],
                          version_id=version["id"], policy_version_id=policy_id, average=measures["average_percentage"],
                          included=measures["included_count"], roster=measures["enrolled_count"]))
    return jsonify(items=items, filters=filters)

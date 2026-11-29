import os
from urllib.parse import urlparse

import requests
from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import text

from .academic import list_offerings, offering_department
from .api import academic_endpoint, body, nonempty, positive_id
from .audit import record
from .performance import assessment_analysis, movement, snapshot

studio = Blueprint("studio", __name__, url_prefix="/api/ai")
TOOLS = {
    "summary": "Explain a normalized assessment average, coverage, and the difference between raw marks and percentages.",
    "distribution": "Explain how to read equal-width percentage bins and why coverage matters.",
    "classification": "Explain how to read a frequency table grouped by separately configured learner thresholds.",
    "comparison": "Explain how to interpret differences between normalized assessment averages with potentially different coverage.",
    "movement": "Explain how to read normalized percentage-point changes for students present in both assessments.",
}


def choose_tool(question, prior="summary"):
    question = question.casefold()
    for tool, words in (("movement", ("declin", "improv", "movement")),
                        ("comparison", ("compare", "difference", "versus", "trend")),
                        ("classification", ("threshold", "learner", "remedial")),
                        ("distribution", ("distribution", "histogram", "spread")),
                        ("summary", ("average", "summary", "overview", "coverage"))):
        if any(word in question for word in words):
            return tool
    if any(word in question for word in ("explain", "again", "more", "why", "what does")):
        return prior
    raise ValueError("Ask about summary, distribution, learner classification, or comparison")


def explain(tool):
    """Send only a predefined methodological question, with zero application records."""
    if os.getenv("AI_PROVIDER_ENABLED") != "true":
        return {"mode": "local", "text": TOOLS[tool]}
    endpoint = os.getenv("AI_PROVIDER_URL", "")
    key, model = os.getenv("AI_PROVIDER_API_KEY"), os.getenv("AI_PROVIDER_MODEL")
    if urlparse(endpoint).scheme != "https" or not key or not model:
        raise ValueError("AI explanation provider is not configured")
    try:
        response = requests.post(endpoint, headers={"Authorization": f"Bearer {key}"}, allow_redirects=False,
                                 json={"model": model, "messages": [{"role": "system", "content":
                                     "Explain the requested statistics method in two short sentences. Avoid numbers and examples."},
                                     {"role": "user", "content": TOOLS[tool]}]}, timeout=15)
        if response.status_code != 200:
            raise ValueError()
        content = response.json()["choices"][0]["message"]["content"]
        return {"mode": "provider", "text": nonempty(content, 2000)}
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
        raise ValueError("AI explanation provider is unavailable") from None


def owned_thread(db, user, thread_id, *, lock=False):
    query = "SELECT id,title,offering_id FROM ai_threads WHERE id=:id AND owner_id=:owner"
    if lock:
        query += " FOR UPDATE"
    row = db.execute(text(query), dict(id=thread_id, owner=user["id"])).mappings().one_or_none()
    if row is None:
        raise LookupError()
    department = offering_department(db, user, row["offering_id"])
    return row, department


def authorized_offering_ids(db, user):
    return [item["id"] for item in list_offerings(db, user)]


RUN_SCOPE = """AND NOT EXISTS (SELECT 1 FROM analysis_dataset_references d JOIN marks_versions v ON v.id=d.version_id
    WHERE d.run_id=analysis_runs.id AND NOT (v.offering_id=ANY(:offerings)))"""


@studio.route("/threads", methods=["GET", "POST"])
@academic_endpoint
def threads(db, user):
    if request.method == "GET":
        offerings = authorized_offering_ids(db, user)
        rows = db.execute(text("""SELECT id,title,offering_id,created_at FROM ai_threads WHERE owner_id=:owner
            AND offering_id=ANY(:offerings) ORDER BY id DESC LIMIT 100"""), dict(owner=user["id"], offerings=offerings)).mappings()
        return jsonify(items=[dict(row) for row in rows])
    data = body()
    offering = positive_id(data.get("offering_id"))
    department = offering_department(db, user, offering)
    thread_id = db.execute(text("INSERT INTO ai_threads (owner_id,offering_id,title) VALUES (:owner,:offering,:title) RETURNING id"),
                           dict(owner=user["id"], offering=offering, title=nonempty(data.get("title"), 100))).scalar_one()
    record(db, user["id"], "ai.thread.create", "thread", thread_id, department)
    return jsonify(id=thread_id), 201


@studio.route("/threads/<int:thread_id>", methods=["GET", "PATCH"])
@academic_endpoint
def thread(db, user, thread_id):
    thread, _department = owned_thread(db, user, thread_id)
    if request.method == "PATCH":
        db.execute(text("UPDATE ai_threads SET title=:title WHERE id=:id"),
                   dict(id=thread_id, title=nonempty(body().get("title"), 100)))
        return jsonify(id=thread_id)
    rows = db.execute(text(f"""SELECT id,parent_id,user_question,tool,result,created_at FROM analysis_runs
        WHERE thread_id=:thread {RUN_SCOPE} ORDER BY id DESC LIMIT 100"""),
        {"thread": thread_id, "offerings": authorized_offering_ids(db, user)}).mappings()
    return jsonify(**thread, items=[dict(row) for row in rows])


@studio.post("/threads/<int:thread_id>/runs")
@academic_endpoint
def run(db, user, thread_id):
    thread, department = owned_thread(db, user, thread_id, lock=True)
    data = body()
    question = nonempty(data.get("question"), 1000)
    parent = positive_id(data["parent_id"]) if data.get("parent_id") is not None else None
    prior = None
    if parent is not None:
        prior = db.execute(text(f"SELECT tool,result FROM analysis_runs WHERE id=:id AND thread_id=:thread {RUN_SCOPE}"),
                           dict(id=parent, thread=thread_id, offerings=authorized_offering_ids(db, user))).mappings().one_or_none()
        if prior is None:
            raise LookupError()
    tool = choose_tool(question, prior["tool"] if prior else "summary")
    assessment_ids = data.get("assessment_ids")
    if assessment_ids is None and prior:
        assessment_ids = prior["result"].get("selected_assessment_ids") or [item["scope"]["assessment_id"] for item in prior["result"]["datasets"]]
    if not isinstance(assessment_ids, list) or len(assessment_ids) != (2 if tool in {"comparison", "movement"} else 1):
        raise ValueError("Choose two assessments for comparison or one for another analysis")
    assessment_ids = [positive_id(value) for value in assessment_ids]
    if len(set(assessment_ids)) != len(assessment_ids):
        raise ValueError("Select different assessments")
    multi = data.get("all_offerings", prior["result"].get("all_offerings", False) if prior else False)
    if type(multi) is not bool:
        raise ValueError("Choose one offering or all authorized offerings")
    if tool == "movement" and multi:
        raise ValueError("Student movement requires two assessments in one offering")
    datasets = [assessment_analysis(db, user, thread["offering_id"], assessment) for assessment in assessment_ids]
    if multi:
        names = [dataset["source"]["name"] for dataset in datasets]
        offering_ids = [item for item in authorized_offering_ids(db, user) if item != thread["offering_id"]]
        published = db.execute(text("""SELECT a.offering_id,a.id FROM assessments a
            WHERE a.offering_id=ANY(:offerings) AND a.name=ANY(:names)
            AND EXISTS(SELECT 1 FROM marks_versions v WHERE v.assessment_id=a.id)
            ORDER BY a.offering_id,a.id LIMIT 30"""), dict(offerings=offering_ids, names=names)).all()
        if len(published) + len(datasets) > 30:
            raise ValueError("Choose one offering when more than 30 published datasets match")
        datasets.extend(assessment_analysis(db, user, row.offering_id, row.id) for row in published)
    if tool == "classification" and datasets[0]["measures"]["learners"] is None:
        raise ValueError("Learner classification thresholds are not configured")
    result = dict(datasets=datasets, selected_assessment_ids=assessment_ids, all_offerings=multi,
                  explanation=explain(tool), chart="distribution" if tool == "distribution" else "average")
    if tool == "movement":
        first, second = [snapshot(db, dataset["scope"]["offering_id"], dataset["scope"]["assessment_id"], dataset["source"]["id"])
                         for dataset in datasets]
        items = movement(first, second)
        query = question.casefold()
        if "declin" in query and "improv" not in query:
            items = [item for item in items if item["change"] < 0]
        elif "improv" in query and "declin" not in query:
            items = [item for item in items if item["change"] > 0]
        result["movement"] = items
    run_id = db.execute(text("""INSERT INTO analysis_runs (thread_id,parent_id,user_question,tool,policy_version_id,result)
        VALUES (:thread,:parent,:question,:tool,:policy,CAST(:result AS jsonb)) RETURNING id"""),
        dict(thread=thread_id, parent=parent, question=question, tool=tool, policy=datasets[0]["policy_version_id"],
             result=current_app.json.dumps(result))).scalar_one()
    db.execute(text("INSERT INTO analysis_dataset_references (run_id,version_id) VALUES (:run,:version)"),
               [dict(run=run_id, version=dataset["source"]["id"]) for dataset in datasets])
    record(db, user["id"], "ai.analysis.run", "analysis", run_id, department)
    return jsonify(id=run_id, **result), 201

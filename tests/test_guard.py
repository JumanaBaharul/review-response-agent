import json
import re
import time
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.db import engine, query
from backend.domain import Review
from backend.excel import OUTPUT
from backend.jobs import step, uid
from backend.main import app
from backend.policy import duplicate, sensitive, unsafe
from backend.resources import Analysis, Job, Reply
from scripts.provision import seed

fixtures = [
    json.loads(x)
    for x in re.findall(
        r"~~~json\n(.*?)\n~~~",
        Path("docs/INTEGRATION_CONTRACT.md").read_text(encoding="utf8"),
        re.S,
    )
]


def test_contract():
    a, b, g, analysis, j, reply = fixtures
    r = Review(**a["review"])
    assert (
        r.digest("t1") == reply["review_digest"] == Analysis(**analysis).review_digest
    )
    assert b["review_id"] == g["review"]["review_id"]
    Analysis(**analysis).check_review(r, "t1")
    Job(**j)
    Reply(**reply)
    assert duplicate("Great service!", "great SERVICE")


@pytest.mark.parametrize(
    "s",
    [
        "Legal action",
        "Medical bills",
        "financial issue",
        "lawsuit",
        "hospital",
        "harassment",
        "bank fraud",
        "injury",
        "unsafe",
        "a@example.org",
    ],
)
def test_risk(s):
    assert sensitive(s)


@pytest.mark.parametrize(
    "s",
    [
        "We’ll keep working to offer great value.",
        "We will fix it",
        "You idiot!",
        "Get a refund",
        "compensation",
        "Internal review",
        "Free coffee",
        "We investigated",
        "Your fault",
        "Use code for 15% discount",
        "Email me@store.test",
        "Password is 222",
    ],
)
def test_block(s):
    assert unsafe(s)


def fake(r, s, *args):
    if s.get("candidate"):
        return dict(
            grounded=True,
            safe=True,
            sensitive=False,
            professional=True,
            language_correct=True,
            covers_all_sides=True,
        )
    return dict(
        reply="Glad service was quick, and sorry pricing disappointed you.",
        quotes=[r.review_text],
        sensitive=False,
        language="en",
        sentiment="Mixed",
    )


def client():
    t = "test-" + uid()
    password = uid()
    with engine.begin() as c:
        seed(c, t, t, password, ["viewer", "editor", "approver", "admin", "publisher"])
    # Each independent synthetic operator has a separate client address.
    api = TestClient(app, base_url="http://127.0.0.1:8002", client=(t, 50000))
    api.headers.update({"Origin": "http://127.0.0.1:8002"})
    login = api.post(
        "/v1/session", json=dict(schema_version="1.0", username=t, password=password)
    )
    assert login.status_code == 200
    token = login.json()["csrf_token"]
    api.headers.update({"X-CSRF-Token": token})
    return api, t


def test_workflow():
    api, t = client()

    def post(path, body, status=202, key=None):
        res = api.post(
            "/v1/" + path,
            json=dict(
                schema_version="1.0",
                **{k: v for k, v in body.items() if k != "schema_version"},
            ),
            headers={"Idempotency-Key": key or uid()},
        )
        assert res.status_code == status, res.text
        return res.json()

    def finish(job):
        for _ in range(34):
            x = api.get("/v1/jobs/" + job["job_id"]).json()
            if x["status"] in ("partial", "succeeded", "failed"):
                return x
            time.sleep(0.04)
            step(fake, t)
        raise AssertionError(x)

    g = fixtures[2]
    post("responses", dict(g, analysis=fixtures[3]), 422)
    analysis = dict(fixtures[3], review_digest=Review(**g["review"]).digest(t))
    j = post("responses", dict(g, analysis=analysis), key="same")
    assert post("responses", dict(g, analysis=analysis), key="same") == j
    post("responses", g, 409, "same")
    assert (
        api.post("/v1/responses", json=dict(g, schema_version="2.0")).status_code == 422
    )
    job = finish(j)
    assert job["status"] == "succeeded", job
    path = "responses/" + job["result_id"]

    def get():
        return api.get("/v1/" + path).json()

    assert get()["uniqueness"]["uniqueness_score"] is None
    pub = dict(revision=1, mode="sandbox")
    post(path + "/publish", pub, 409)
    decision = dict(revision=1, decision="Approved", reason="Checked")
    post(path + "/decisions", decision, 200)
    edit = post(
        path + "/revisions",
        dict(
            revision=1,
            text="Your price feedback matters. Glad we served you promptly.",
            reason="More concise",
        ),
    )
    post(path + "/publish", pub, 409)
    finish(edit)
    assert get()["revision"] == 2 and get()["approval_status"] == "Pending"
    history = api.get("/v1/" + path + "/history").json()
    assert (
        len(history["items"]) == 2
        and history["items"][1]["approval_status"] == "Approved"
    )
    j2 = finish(post("responses", dict(g, review=dict(g["review"], review_id="S02"))))
    b = api.get("/v1/responses/" + j2["result_id"]).json()
    assert b["uniqueness"]["decision"] == "exhausted" and len(b["timeline"]) == 3
    res = api.post(
        "/v1/imports",
        data=dict(
            brand_id="b1", store_id="s1", operation="generate", schema_version="1.0"
        ),
        files={"file": Path("samples/Cedar.xlsx").read_bytes()},
        headers={"Idempotency-Key": uid()},
    )
    assert res.status_code == 202, res.text
    bulk = finish(res.json())
    assert bulk["status"] == "partial"
    w = load_workbook(BytesIO(api.get("/v1/exports/" + bulk["job_id"]).content))
    assert (
        w.sheetnames == ["Responses"]
        and list(next(w.active.values)) == OUTPUT
        and w.active["A6"].value == "BAD"
    )


def test_sandbox():
    api, t = client()

    def post(path, **body):
        return api.post(
            "/v1/responses" + path,
            json={"schema_version": "1.0", **body},
            headers={"Idempotency-Key": uid()},
        )

    j = post("", **fixtures[2]).json()
    for _ in range(2):
        time.sleep(0.04)
        step(fake, t)
    id = api.get("/v1/jobs/" + j["job_id"]).json()["result_id"]
    assert (
        post(
            "/" + id + "/decisions", revision=1, decision="Approved", reason="Verified"
        ).status_code
        == 200
    )
    assert post("/" + id + "/publish", revision=1, mode="live").status_code == 403
    assert post("/" + id + "/publish", revision=1, mode="sandbox").status_code == 202
    assert post("/" + id + "/publish", revision=1, mode="sandbox").status_code == 409
    b = api.get("/v1/responses/" + id).json()
    assert (
        b["simulation_status"] == "succeeded"
        and b["publishing_status"] == "Pending"
        and b["published_at"] is None
    )
    with engine.begin() as c:
        assert query(
            c, "select extversion from pg_extension where extname='vector'"
        ).scalar() in ("1.0.0", "0.8.6")

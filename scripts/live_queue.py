"""Submit one synthetic manual review through the local API and run its durable tasks. Stop the API worker first."""

import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.db import engine, one
from backend.jobs import step, uid
from backend.main import app
from scripts.sample import case

if __name__ == "__main__":
    api = TestClient(app, base_url="http://127.0.0.1:8002")
    api.headers.update({"Origin": "http://127.0.0.1:8002"})
    a = api.post(
        "/v1/session",
        json=dict(
            schema_version="1.0", **json.loads(Path("private/login.json").read_text())
        ),
    ).json()
    api.headers.update({"X-CSRF-Token": a["csrf_token"], "Idempotency-Key": uid()})
    with engine.begin() as c:
        assert not one(
            c,
            "select 1 from tasks where t='t1' and status not in ('failed','succeeded')",
        )
    r, _ = case(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    r.review_id = "Live-" + uid()[:6]
    j = api.post(
        "/v1/responses",
        json=dict(schema_version="1.0", review=r.model_dump(), policy_version="1"),
    ).json()
    for _ in range(500):
        x = api.get("/v1/jobs/" + j["job_id"]).json()
        if x["status"] == "failed":
            print(x["rows"][0]["error"]["code"])
            break
        if x["status"] == "succeeded":
            v = api.get("/v1/responses/" + x["result_id"]).json()
            print(
                {
                    k: v[k]
                    for k in (
                        "review_id",
                        "review_sentiment",
                        "generated_response",
                        "timeline",
                        "guardrail_status",
                        "approval_status",
                    )
                }
            )
            break
        step(tenant="t1")
        time.sleep(1)

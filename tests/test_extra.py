import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import httpx
import pytest

from backend.db import engine, one, query
from backend.domain import hash_json
from backend.gbp import Grant, update_reply
from backend.jobs import step, uid
from backend.policy import compare, unsafe
from backend.provider import Failure, cooldown, validate
from backend.semantic import embed
from scripts.sample import business
from tests.test_guard import client, fake, fixtures


@pytest.mark.parametrize(
    "status,expected",
    [(200, "confirmed"), (403, "failed"), (503, "unknown"), (0, "unknown")],
)
def test_transport(status, expected):
    def send(req):
        assert (
            req.method == "PUT"
            and req.url.path == "/v4/accounts/a/locations/001/reviews/r/reply"
        )
        if not status:
            raise httpx.ReadTimeout("test")
        return httpx.Response(
            status, json=dict(comment="text", updateTime="2026-01-01T00:00:00Z")
        )

    grant = Grant(
        "a",
        "001",
        "r",
        hash_json("text"),
        True,
        "https://www.googleapis.com/auth/business.manage",
        "reserved",
    )
    with httpx.Client(transport=httpx.MockTransport(send)) as c:
        assert update_reply(c, grant, "fixture", "text")[0] == expected
        for g in (
            replace(grant, verified=False),
            replace(grant, state="unknown"),
            replace(grant, location="../"),
        ):
            with pytest.raises(PermissionError):
                update_reply(c, g, "fixture", "text")


def post(api, path="responses", **kw):
    return api.post(
        "/v1/" + path,
        headers={"Idempotency-Key": uid()},
        json={"schema_version": "1.0", **kw},
    )


def test_concurrent_siblings():
    api, t = client()
    jobs = []
    for s in ("s1", "s2"):
        g = fixtures[2]
        jobs.append(
            post(
                api,
                **dict(
                    g, review=dict(g["review"], business=business(0, s).model_dump())
                ),
            ).json()["job_id"]
        )
    with ThreadPoolExecutor(2) as pool:
        for _ in range(8):
            time.sleep(0.04)
            if not any(list(pool.map(lambda _: step(fake, t), range(2)))):
                break
    ids = [api.get("/v1/jobs/" + j).json()["result_id"] for j in jobs]
    bodies = [api.get("/v1/responses/" + i).json() for i in ids]
    assert sorted(v["generation_status"] for v in bodies) == ["blocked", "ready"]
    losing = next(x for x in bodies if not x["generated_response"])
    assert losing["uniqueness"]["other_store_max"] > 0.99
    winning = next(x for x in bodies if x["generated_response"])
    assert (
        post(
            api,
            "responses/" + winning["response_id"] + "/decisions",
            revision=1,
            reason="checked",
            decision="Approved",
        ).status_code
        == 200
    )
    with engine.begin() as c:
        p = dict(t=t, b="b1", s="s2")
        phrase = "Different example"
        vec = embed(phrase)
        x = compare(c, p, phrase, vec, 1.0, 1)
        limit = max(x["store_max"], x["other_store_max"])
        assert compare(c, p, phrase, vec, limit, 1)["decision"] == "pass"
        assert compare(c, p, phrase, vec, limit - 0.001, 1)["decision"] == "retry"
        assert compare(c, dict(p, b="b2"), phrase, vec, 1.0, 1)["compared_count"] == 0


def test_risk_permissions_and_isolation():
    api, t = client()
    g = fixtures[2]
    j = post(
        api,
        **dict(
            g, review=dict(g["review"], review_text="I will sue for medical expenses.")
        ),
    ).json()
    for _ in range(2):
        time.sleep(0.04)
        step(fake, t)
    id = api.get("/v1/jobs/" + j["job_id"]).json()["result_id"]
    path = "responses/" + id
    assert api.get("/v1/" + path).json()["guardrail_status"] == "Flagged"
    d = dict(revision=1, decision="Approved", reason="reviewed")
    assert post(api, path + "/decisions", **d).status_code == 403
    with engine.begin() as c:
        query(
            c,
            "update actors set roles=:r where t=:t",
            t=t,
            r=["viewer", "approver", "specialist"],
        )
    assert post(api, path + "/decisions", **d).status_code == 200
    assert post(api, path + "/publish", revision=1, mode="sandbox").status_code == 403
    other, _ = client()
    assert other.get("/v1/jobs/" + j["job_id"]).status_code == 404
    assert other.get("/v1/" + path).status_code == 404
    assert (
        api.post("/v1/responses", json=g, headers={"X-CSRF-Token": "no"}).status_code
        == 403
    )


def test_provider_errors():
    assert cooldown({"retry-after": "75"}) == 75
    with pytest.raises(ValueError):
        validate('{"approved":true}', None, {})
    assert unsafe("हम तुरंत सुधार करेंगे।")
    assert unsafe("உங்கள் அனுபவத்தை நாம் பெருமையாகக் காப்போம்")


def test_lease_and_retry():
    api, t = client()
    j = post(api, **fixtures[2]).json()

    def outage(*args):
        raise Failure("PROVIDER_429", True, 62)

    with engine.begin() as c:
        query(
            c,
            "update tasks set status='running',due=now()-interval '5 seconds' where t=:t",
            t=t,
        )
    assert step(outage, t)
    x = api.get("/v1/jobs/" + j["job_id"]).json()
    assert (
        x["status"] == "retry_wait" and x["rows"][0]["error"]["code"] == "PROVIDER_429"
    )
    with engine.begin() as c:
        assert one(
            c, "select 1 from tasks where t=:t and due>now()+interval '55 seconds'", t=t
        )


def test_live_regressions():
    from backend.policy import echo

    assert echo("Good Staff", "Good staff!")
    assert echo("Excellent", "Your positive feedback fuels our passion.")
    assert not echo("Nice service", "It means a lot that you noticed our service.")

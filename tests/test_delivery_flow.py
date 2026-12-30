import time
from types import SimpleNamespace

import httpx
import pytest

from backend import gbp
from backend.policy import unsafe
from tests.test_guard import client, fixtures, fake, step, uid


def test_commitment():
    assert unsafe("ഞങ്ങൾ ഇത് പരിഹരിക്കാൻ ശ്രമിക്കും.")
    assert not unsafe("ഭക്ഷണം ഇഷ്ടപ്പെട്ടതിൽ സന്തോഷം.")


@pytest.mark.parametrize("outcome", ["confirmed", "timeout", "changed", "answered", "denied"])
def test_live_transport(monkeypatch, outcome):
    api, tenant = client()
    for key, value in dict(LIVE="1", TENANT_ID=tenant, BRAND_ID="b1", STORE_ID="s1",
                           ACCOUNT_ID="123", LOCATION_ID="001", ACCESS_TOKEN="mock").items():
        monkeypatch.setenv("GBP_" + key, value)
    calls = []
    review = dict(fixtures[2]["review"], source="gbp")

    def remote(request):
        calls.append(request.method)
        assert request.headers["Authorization"] == "Bearer mock"
        if request.method == "GET":
            data = dict(reviewId="S01", comment=review["review_text"], starRating="THREE")
            if outcome == "changed":
                data["comment"] = "Changed"
            if outcome == "answered":
                data["reviewReply"] = {}
            return httpx.Response(200, json=data)
        if outcome == "timeout":
            raise httpx.ReadTimeout("timeout")
        if outcome == "denied":
            return httpx.Response(403)
        return httpx.Response(200, json=dict(comment=reply, updateTime="2026-12-30T10:00:00Z"))

    monkeypatch.setattr(gbp, "httpx", SimpleNamespace(HTTPError=httpx.HTTPError,
        Client=lambda **kw: httpx.Client(transport=httpx.MockTransport(remote), **kw)))

    def post(path, key=None, **body):
        return api.post("/v1/responses" + path, json={"schema_version":"1.0", **body},
                        headers={"Idempotency-Key": key or uid()})

    job = post("", **dict(fixtures[2], review=review)).json()
    for _ in range(2):
        time.sleep(.05)
        step(fake, tenant)
    path = "/" + api.get("/v1/jobs/" + job["job_id"]).json()["result_id"]
    assert post(path+"/decisions", revision=1, decision="Approved", reason="Verified").status_code == 200
    reply = api.get("/v1/responses"+path).json()["generated_response"]
    key = uid()
    result = post(path+"/publish", key, revision=1, mode="live")
    if outcome in ("changed", "answered"):
        assert result.status_code == 409 and calls == ["GET"]
        return
    assert result.status_code == 202
    assert post(path+"/publish", key, revision=1, mode="live").status_code == 202
    assert calls == ["GET", "PUT"]
    assert api.get("/v1/responses"+path).json()["publishing_status"] == dict(
        timeout="Pending", confirmed="Published", denied="Failed")[outcome]


@pytest.mark.parametrize("text,expected", [
    ("The ATM is beside the entrance.", "Neutral"),
    ("Quick service, high prices.", "Mixed"),
])
def test_audit_disagreement_triggers_correction(text, expected):
    api, tenant = client()
    review = dict(fixtures[2]["review"], review_text=text)
    job = api.post("/v1/responses", json=dict(fixtures[2], review=review),
                   headers={"Idempotency-Key": uid()}).json()
    retries = []

    def provider(r, snap, *args):
        if snap.get("candidate"):
            return dict(fake(r, snap), review_sentiment=expected)
        retries.append(snap.get("retry"))
        return dict(fake(r, snap), sentiment="Positive")

    for _ in range(6):
        time.sleep(.05)
        step(provider, tenant)
    assert expected in retries[1]
    result = api.get("/v1/jobs/" + job["job_id"]).json()
    reply = api.get("/v1/responses/" + result["result_id"]).json()
    assert not reply["generated_response"] and "SENTIMENT" in reply["reason_codes"]

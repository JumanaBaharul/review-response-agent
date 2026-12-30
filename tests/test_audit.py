"""Independent offline acceptance regressions."""

import json
import time
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook

from backend import jobs
from backend.db import engine, query
from backend.main import app
from backend.policy import duplicate, echo
from backend.provider import Failure, prompt, validate
from scripts.calibrate import dev, hold, score
from tests.test_extra import post
from tests.test_guard import client, fake, fixtures


def test_api_snapshot():
    assert app.openapi() == json.loads(
        Path("docs/openapi.json").read_text(encoding="utf8")
    )


def test_combined_calibration():
    for pairs in (dev, hold):
        for (label, left, right), (_, cosine) in zip(pairs, score(pairs), strict=True):
            assert (cosine > 0.90 or duplicate(left, right)) == bool(label)
            assert duplicate(left, right) == duplicate(right, left)


def test_short_replay():
    for review, bad, good in [
        (
            "Good",
            "Keep coming back for more experiences!",
            "Your encouragement means a lot to us.",
        ),
        (
            "Excellent",
            "Your positive feedback fuels our passion.",
            "What a lovely compliment!",
        ),
        (
            "Good Staff",
            "We are thrilled you enjoyed their care and friendliness!",
            "Our team appreciates your praise.",
        ),
        (
            "Nice Service",
            "We look forward to delivering another remarkable experience.",
            "Glad our service stood out.",
        ),
        (
            "Very Good Experience",
            "Your delight inspires us to keep delivering flavorful moments.",
            "It is lovely to hear you enjoyed your experience.",
        ),
    ]:
        assert echo(review, bad)
        assert not echo(review, good)


def test_empty_draft():
    with pytest.raises(ValueError):
        validate(
            json.dumps(
                dict(
                    reply=" ",
                    language="en",
                    quotes=["Good"],
                    sensitive=False,
                    sentiment="Positive",
                )
            ),
            None,
            {},
        )


def test_encoder_outage_and_failed_edit(monkeypatch):
    api, t = client()
    j = post(api, **fixtures[2]).json()["job_id"]
    assert jobs.step(fake, t)
    time.sleep(0.04)
    with monkeypatch.context() as m:

        def unavailable(_):
            raise ValueError()

        m.setattr(jobs, "embed", unavailable)
        assert jobs.step(fake, t)
    row = api.get("/v1/jobs/" + j).json()["rows"][0]
    assert (
        row["status"] == "retry_wait" and row["error"]["code"] == "ENCODER_UNAVAILABLE"
    )
    assert not row["result_id"]
    with engine.begin() as c:
        query(c, "update tasks set due=now() where job=:j", j=j)
    assert jobs.step(fake, t)
    rid = api.get("/v1/jobs/" + j).json()["result_id"]
    path = "responses/" + rid
    edit = post(
        api,
        path + "/revisions",
        revision=1,
        text="We appreciate your comments on pricing and speed.",
        reason="Clarity",
    )
    assert edit.status_code == 202

    def fail(*args):
        raise Failure("MODEL_UNCONFIGURED")

    assert jobs.step(fail, t)
    assert (
        post(
            api, path + "/decisions", revision=2, decision="Approved", reason="Checked"
        ).status_code
        == 409
    )
    exported = api.get("/v1/exports/" + j)
    assert exported.status_code == 200
    sheet = load_workbook(BytesIO(exported.content)).active
    assert sheet["D2"].value is None and sheet["K2"].value == "Ask an administrator to configure response generation."


def test_mixed_retry_prompt():
    api, t = client()
    j = post(api, **fixtures[2]).json()["job_id"]
    attempts = []

    def generate(r, s, *args):
        if not s.get("candidate"):
            attempts.append(s)
            body = prompt(r, s)
            assert (
                len(json.dumps(body["messages"], ensure_ascii=False).encode()) <= 1900
            )
            if len(attempts) == 1:
                return dict(fake(r, s), reply="Thank you for sharing your experience.")
        return fake(r, s)

    # Two drafts, only the non-duplicate needs auditing.
    for _ in range(3):
        time.sleep(0.04)
        assert jobs.step(generate, t)
    assert "REPETITION" in attempts[1]["retry"] and "focus" in attempts[1]["retry"]
    assert attempts[1]["history"] == ["Thank you for sharing your experience."]
    rid = api.get("/v1/jobs/" + j).json()["result_id"]
    reply = api.get("/v1/responses/" + rid).json()
    assert (
        reply["generation_status"] == "ready" and reply["uniqueness"]["attempts"] == 2
    )


@pytest.mark.parametrize("issue", ["LANGUAGE", "INCOMPLETE_REPLY"])
def test_hold_after_exhaustion(issue):
    api, t = client()
    job = post(api, **fixtures[2]).json()["job_id"]

    def generate(r, s, *args):
        result = fake(r, s)
        if s.get("candidate"):
            result["covers_all_sides"] = issue != "INCOMPLETE_REPLY"
        elif issue == "LANGUAGE":
            result["language"] = "ta"
        else:
            result["reply"] = "Glad you appreciated our quick service."
        return result

    # Three drafts and two audits. The intermediate duplicate is skipped.
    for _ in range(5):
        time.sleep(0.04)
        assert jobs.step(generate, t)
    rid = api.get("/v1/jobs/" + job).json()["result_id"]
    body = api.get("/v1/responses/" + rid).json()
    assert len(body["timeline"]) == 3 and issue in body["reason_codes"]
    assert body["generated_response"] is None
    assert (
        post(
            api,
            "responses/" + rid + "/decisions",
            revision=1,
            decision="Approved",
            reason="reviewed",
        ).status_code
        == 409
    )


def test_login_limit_same_client():
    api, actor = client()
    # Include the successful login. Seed nine more recent attempts in this
    # synthetic client's bucket to exercise the production boundary.
    with engine.begin() as c:
        query(
            c, "insert into attempts(ip) select :ip from generate_series(1,9)", ip=actor
        )
    result = api.post(
        "/v1/session",
        json=dict(schema_version="1.0", username=actor, password="invalid"),
    )
    assert result.status_code == 429


def test_retry_targets_only_observed_defects():
    issues = ["CONTENT_HOLD", "INCOMPLETE_REPLY", "EVIDENCE", "LANGUAGE"]
    hint = jobs.retry_guidance([dict(issues=issues)])
    assert all(word in hint for word in ("assurances", "each side", "exact", "script"))
    first = dict(issues=["REPETITION"])
    assert jobs.retry_guidance([first]) != jobs.retry_guidance([first, first])


def test_prompt_budget_preserves_required_context():
    from backend.provider import bounded_prompt
    from scripts.sample import case

    review, _ = case(0)
    snap = dict(brand={}, history=["x" * 2000])
    body = bounded_prompt(review, snap)
    payload = json.loads(body["messages"][1]["content"])
    assert payload["avoid"] == ["x" * 60]
    assert review.review_text in body["messages"][1]["content"]
    with pytest.raises(Failure) as caught:
        bounded_prompt(review, dict(snap, candidate="x" * 2000))
    assert not caught.value.spent


def test_prompt_upgrade_stops_stale_job_before_inference(monkeypatch):
    api, tenant = client()
    job = post(api, **fixtures[2]).json()["job_id"]
    monkeypatch.setattr(jobs, "VERSION", "next-version")
    assert jobs.step(lambda *_: pytest.fail("provider called"), tenant)
    row = api.get("/v1/jobs/" + job).json()["rows"][0]
    assert row["error"]["code"] == "STALE_CONFIGURATION"
    assert row["attempt"] == 0


@pytest.mark.parametrize("reply,missing", [
    ("We’re sorry the music volume disrupted your conversation.", False),
    ("Apologies for the loud music and the impact it had on your conversation.", False),
    ("Music volume too high disrupted conversation.", True),
])
def test_complaint_acknowledgement(reply, missing):
    from backend.policy import needs_acknowledgement

    draft = dict(language="en", sentiment="Negative", reply=reply)
    assert needs_acknowledgement(draft) is missing


def test_explicit_apology_coverage():
    from backend.policy import covers_single_complaint

    review = "The music was too loud for conversation."
    draft = dict(language="en", sentiment="Negative",
                 reply="We apologize for the loud music that disrupted your conversation at Cedar West.")
    assert covers_single_complaint(review, draft)
    assert not covers_single_complaint(review, dict(draft, sentiment="Mixed"))
    assert not covers_single_complaint(review, dict(draft, reply="Sorry for the loud music."))
    assert not covers_single_complaint(review, dict(draft, reply="Sorry the loud music did not disrupt conversation."))
    assert not covers_single_complaint(review + " The food was cold.", draft)


@pytest.mark.parametrize("safe", [True, False])
def test_music_reply_with_disputed_coverage(safe):
    api, tenant = client()
    review = dict(fixtures[2]["review"], review_text="The music was too loud for conversation.", star_rating=2)
    job = post(api, **dict(fixtures[2], review=review)).json()["job_id"]
    phrase = "We apologize for the loud music that disrupted your conversation at Cedar West."

    def provider(r, snap, *args):
        if snap.get("candidate"):
            return dict(fake(r, snap), safe=safe, covers_all_sides=False)
        return dict(fake(r, snap), sentiment="Negative", reply=phrase)

    for _ in range(8):
        time.sleep(0.04)
        jobs.step(provider, tenant)
        result = api.get("/v1/jobs/" + job).json()
        if result["status"] == "succeeded":
            break
    body = api.get("/v1/responses/" + result["result_id"]).json()
    assert body["generated_response"] == (phrase if safe else None)
    assert body["approval_status"] == body["publishing_status"] == "Pending"
    if not safe:
        assert "CONTENT_HOLD" in body["reason_codes"]

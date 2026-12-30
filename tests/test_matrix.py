from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from backend.db import engine, one, query
from backend.domain import Review
from backend.excel import INPUT, OUTPUT, parse, workbook
from backend.jobs import enqueue, save, snapshot, uid
from backend.semantic import embed
from scripts.sample import business
from tests.test_extra import post
from tests.test_guard import client


@pytest.mark.parametrize(
    "text,sign,lang,phrase",
    [
        (
            "Good Staff",
            "Positive",
            "en",
            "Your kind words about the team mean a lot to us.",
        ),
        ("खाना ठंडा था", "Negative", "hi", "हमें खेद है कि आपका खाना ठंडा था।"),
        ("நல்ல சேவை", "Positive", "ta", "எங்கள் சேவை உங்களுக்கு பிடித்ததில் மகிழ்ச்சி."),
        (
            "Nice staff but slow",
            "Mixed",
            "en",
            "We're glad our staff stood out and sorry about the wait.",
        ),
        (
            "Open on Sunday",
            "Neutral",
            "en",
            "We appreciate your note about Sunday hours.",
        ),
    ],
)
def test_regional_projection(text, sign, lang, phrase):
    # Synthetic slots only. Model quality is assessed separately.
    from scripts.provision import seed

    t = "test-" + uid()
    r = Review(business=business(), review_id="001", review_text=text, source="manual")
    p = dict(t=t, b="b1", s="s1")
    with engine.begin() as c:
        seed(c, t, t, uid(), ["viewer"])
        policy = one(c, "select profile from brands where t=:t and b=:b", **p)[
            "profile"
        ]
        snap = snapshot(r.business.model_dump(), policy)
        j = enqueue(c, p, t, uid(), snap, [(1, r, None)])
        x = dict(
            one(c, "select * from tasks where job=:j", j=j["job_id"]),
            snapshot=snap,
            trace=j["trace_id"],
        )
        rid = save(
            c,
            x,
            r,
            dict(
                sentiment=sign,
                language=lang,
                quotes=[text],
                sensitive=False,
                reply=phrase,
            ),
            dict(
                sensitive=False,
                safe=True,
                grounded=True,
                professional=True,
                language_correct=True,
                covers_all_sides=True,
            ),
            embed(phrase),
            "fixture",
        )
        b = one(c, "select body from results where id=:id", id=rid)["body"]
        assert b["generated_response"] == phrase
        row = list(load_workbook(BytesIO(workbook([b]))).active.values)[1]
        assert row == (
            "001",
            "Cedar East",
            sign,
            phrase,
            None,
            lang,
            "Passed",
            "Pending",
            "Pending",
            None,
            None,
        )
        query(
            c,
            "update tasks set status='succeeded',result=:id where job=:j",
            id=rid,
            j=j["job_id"],
        )


def test_xlsx_contract():
    w = Workbook()
    w.active.append([v for v in INPUT if v != "Reviewer Name"])
    w.active.append(
        ["0001", "001", "Cedar East", "Cedar", "Restaurant", "Good", 5, "2026-01-01"]
    )
    w.active.append(
        ["0002", "001", "Cedar East", "Cedar", "Restaurant", "Good", 6, "2026-01-01"]
    )
    buf = BytesIO()
    w.save(buf)
    _, entries, _ = parse(buf.getvalue(), business())
    assert entries[0][1].review_id == "0001" and entries[1][2] == "INVALID_ROW"
    w = load_workbook(BytesIO(workbook([dict(review_id="=1+1", error="INVALID_ROW")])))
    assert list(next(w.active.values)) == OUTPUT and w.active["A2"].data_type == "s"
    assert list(w.active.values)[1][6:] == (
        "Flagged",
        "Pending",
        "Pending",
        None,
        "Check the required fields, store, review date and rating (1 to 5).",
    )


def test_policy():
    api, _ = client()
    p = api.get("/v1/brands").json()["items"][0]
    id = p.pop("brand_id")
    body = dict(
        p,
        config_version="2",
        tone="Precise and formal",
        templates=["Address concerns first"],
    )

    def put(v):
        return api.put(
            "/v1/brands/" + id,
            json=body,
            headers={"If-Match": v, "Idempotency-Key": uid()},
        )

    assert put('"0"').status_code == 409 and put('"1"').status_code == 200
    from tests.test_guard import fixtures

    assert post(api, **fixtures[2]).status_code == 409
    assert post(api, **dict(fixtures[2], policy_version="2")).status_code == 202

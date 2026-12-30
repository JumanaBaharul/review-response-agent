import hashlib
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Thread
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, Form, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.exceptions import HTTPException

import httpx

from backend import gbp
from backend.access import fail, mutate, router, scope, session
from backend.db import engine, lock, one, query, rows
from backend.domain import (
    ID,
    Brand,
    Business,
    Lang,
    Review,
    Revision,
    Root,
    Store,
    Submit,
    Text,
    hash_json,
)
from backend.excel import parse, workbook
from backend.jobs import Conflict, enqueue, error, refresh, report, snapshot, step, uid
from backend.policy import compare, sensitive, unsafe
from backend.resources import Analysis, Job, Replies, Reply
from backend.semantic import cache_ready, embed, relevant


@asynccontextmanager
async def lifespan(app):
    stop = Event()

    def poll():
        while not stop.is_set():
            try:
                if not step():
                    stop.wait(1)
            except Exception:
                logging.warning(
                    "ReplyGuard queue unavailable, retrying in four seconds"
                )
                stop.wait(4)

    worker = Thread(target=poll, daemon=True)
    worker.start()
    yield
    stop.set()
    worker.join(35)


app = FastAPI(title="ReplyGuard AI", version="1.0", lifespan=lifespan)
api = APIRouter(prefix="/v1")
api.include_router(router)


def problem(req, status, message):
    code = {
        401: "UNAUTHENTICATED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        422: "INVALID_INPUT",
        429: "THROTTLED",
        503: "UNAVAILABLE",
    }.get(status, "REQUEST_ERROR")
    if message == "ANALYSIS_MISMATCH":
        code = message
    return JSONResponse(
        dict(
            schema_version="1.0",
            error=dict(
                error(code, req.state.trace, status in (429, 503)), message=message
            ),
        ),
        status,
        headers={"Retry-After": "60"} if status == 429 else {},
    )


@app.middleware("http")
async def boundary(req: Request, call_next):
    token = req.headers.get("x-request-id", "")
    req.state.trace = token if re.fullmatch("[a-zA-Z0-9_.-]{1,100}", token) else uid()
    try:
        if int(req.headers.get("content-length", "0")) > 2200000:
            return problem(req, 413, "File too large")
        res = await call_next(req)
    except Exception:
        res = problem(req, 503, "Service unavailable")
    res.headers["X-Request-ID"] = req.state.trace
    res.headers["Cache-Control"] = "no-store"
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["X-Frame-Options"] = "DENY"
    res.headers["Referrer-Policy"] = "no-referrer"
    return res


@app.exception_handler(RequestValidationError)
async def invalid(req, e):
    return problem(
        req,
        400 if any(x["type"] == "json_invalid" for x in e.errors()) else 422,
        "Check fields, types and schema version",
    )


@app.exception_handler(HTTPException)
async def http(req, e):
    return problem(req, e.status_code, e.detail)


@app.exception_handler(Conflict)
async def conflict(req, e):
    return problem(req, 409, "Review changed. Submit an explicit revision.")


@app.exception_handler(ValueError)
async def bad(req, e):
    return problem(
        req,
        422,
        "ANALYSIS_MISMATCH"
        if str(e) == "ANALYSIS_MISMATCH"
        else "Invalid data or evidence",
    )


@api.get("/health")
def health():
    with engine.begin() as c:
        pgvector = one(c, "select extversion from pg_extension where extname='vector'")
        ready = bool(
            one(c, "select 1 from alembic_version where version_num='guard_001'")
        )
    return dict(
        schema_version="1.0",
        database=ready,
        pgvector=pgvector["extversion"] if pgvector else None,
        encoder_cached=cache_ready(),
        model_configured=bool(os.getenv("GROQ_API_KEY")),
        environment="Sandbox",
    )


Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[int, Query(ge=0)]


def page(values, cursor, limit):
    return dict(
        schema_version="1.0",
        items=values[cursor : cursor + limit],
        next_cursor=cursor + limit if len(values) > cursor + limit else None,
    )


def profiles(c, p):
    return one(
        c,
        "select stores.profile store,brands.profile brand from stores join brands using(t,b) where t=:t and b=:b and s=:s",
        **p,
    )


@api.get("/brands")
def brands(req: Request, cursor: Cursor = 0, limit: Limit = 100):
    with session(req) as (c, a):
        return page(
            [
                dict(x["profile"], brand_id=x["b"])
                for x in rows(
                    c,
                    "select distinct b,profile from brands join grants using(t,b) where actor=:u order by b",
                    u=a["actor"],
                )
            ],
            cursor,
            limit,
        )


@api.get("/stores")
def stores(req: Request, brand_id: str, cursor: Cursor = 0, limit: Limit = 100):
    with session(req) as (c, a):
        values = []
        for x in rows(
            c,
            "select stores.profile store, brands.profile brand from stores join grants using(t,b,s) join brands using(t,b) where actor=:u and b=:b order by s",
            u=a["actor"],
            b=brand_id,
        ):
            snap = snapshot(**x)
            values.append(
                dict(
                    x["store"],
                    schema_version="1.0",
                    policy_version=snap["policy_version"],
                )
            )
        return page(values, cursor, limit)


def check_version(req, prior, body):
    if not prior:
        if req.headers.get("if-none-match") != "*":
            fail(409)
    elif prior != body and (
        req.headers.get("if-match") != '"' + prior["config_version"] + '"'
        or int(body["config_version"]) <= int(prior["config_version"])
    ):
        fail(409, "Reload the latest configuration")


@api.put("/brands/{b}")
def update_brand(req: Request, b: ID, x: Brand):
    with session(req, "admin") as (c, a):
        if not one(
            c,
            """select 1 from stores s left join grants g
               on (g.t,g.b,g.s)=(s.t,s.b,s.s) and g.actor=:u
               where s.t=:t and s.b=:b
               having count(*)>0 and count(g.actor)=count(*)""",
            u=a["actor"],
            t=a["t"],
            b=b,
        ):
            fail(403)

        def action():
            lock(c, a["t"] + b)
            old = one(
                c, "select profile from brands where t=:t and b=:b", t=a["t"], b=b
            )["profile"]
            body = x.model_dump()
            check_version(req, old, body)
            if x.brand_name != old["brand_name"]:
                fail(422, "Brand name is fixed during provisioning")
            query(
                c,
                "update brands set profile=:p where t=:t and b=:b",
                p=body,
                t=a["t"],
                b=b,
            )
            return body

        return mutate(c, a, req, x.model_dump(), action)


@api.put("/brands/{b}/stores/{s}")
def update_store(req: Request, b: ID, s: ID, x: Store):
    with session(req, "admin") as (c, a):
        p = scope(c, a, b, s)
        if os.getenv("INTEGRATED") == "1" and "authorization" not in req.headers:
            fail(403)
        if (b, s) != (x.brand_id, x.store_id):
            fail(422)

        def action():
            lock(c, a["t"] + b)
            old = profiles(c, p)
            body = x.model_dump(exclude={"schema_version"})
            check_version(req, old["store"], body)
            if x.brand_name != old["brand"]["brand_name"]:
                fail(422)
            snapshot(body, old["brand"])
            query(
                c,
                "update stores set profile=:p where t=:t and b=:b and s=:s",
                **p,
                p=body,
            )
            return x.model_dump()

        return mutate(c, a, req, x.model_dump(), action)


class Generate(Submit):
    analysis: Analysis | None = None
    preferred_language: Lang | None = None
    policy_version: ID


class Regenerate(Root):
    revision: int = Field(ge=1)
    preferred_language: Lang | None = None


class Edit(Root):
    revision: int = Field(ge=1)
    text: Text
    reason: Text


class Decision(Root):
    revision: int = Field(ge=1)
    decision: Literal["Approved", "Rejected"]
    reason: Text


class Publish(Root):
    revision: int = Field(ge=1)
    mode: Literal["sandbox", "live"]


# Resolve old and new drafts against the original review, including manual
# reviews with no supplied date. A regeneration creates a new job.
REVIEW_DATES = """
    select r.*, v.body->>'language_hint' review_language, coalesce(v.body->>'review_date', first_seen.submitted) review_date
    from results r join reviews v using(t,b,s,ref,rev)
    left join lateral (
        select to_char(min(j.created) at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') submitted from tasks q join jobs j on q.job=j.id
        where q.t=r.t and q.b=r.b and q.s=r.s and q.ref=r.ref and q.rev=r.rev
    ) first_seen on true
"""


def response(c, a, id):
    row = one(c, "select * from results where t=:t and id=:id", t=a["t"], id=id)
    if not row:
        fail(404)
    p = scope(c, a, row["b"], row["s"])
    return p, row


@api.get("/responses", response_model=Replies)
def responses(
    req: Request,
    brand_id: ID,
    store_id: ID,
    approval_status: str | None = None,
    cursor: Cursor = 0,
    limit: Limit = 100,
):
    with session(req) as (c, a):
        p = scope(c, a, brand_id, store_id)
        profile = profiles(c, p)
        current = snapshot(**profile)["version"]
        live = gbp.configured(p, profile["store"].get("gbp_location_id"))
        return page(
            [
                dict(x["body"], review_language=x["review_language"], review_date=x["review_date"], needs_refresh=x["version"] != current,
                     google_available=live and x["body"].get("source") == "gbp")
                for x in rows(
                    c,
                    REVIEW_DATES + " where r.t=:t and r.b=:b and r.s=:s order by r.created desc,r.id",
                    **p,
                )
                if not approval_status
                or x["body"]["approval_status"] == approval_status
            ],
            cursor,
            limit,
        )


@api.get("/responses/{id}")
def detail(req: Request, id: ID) -> Reply:
    with session(req) as (c, a):
        p, row = response(c, a, id)
        dated = one(c, REVIEW_DATES + " where r.id=:id and r.t=:t", id=id, t=p["t"])
        return dict(row["body"], review_language=dated["review_language"], review_date=dated["review_date"])


@api.get("/responses/{id}/history")
def history(req: Request, id: ID, cursor: Cursor = 0, limit: Limit = 100):
    with session(req) as (c, a):
        p, current = response(c, a, id)
        items = rows(
            c, "select body from lineage where id=:id order by revision desc", id=id
        )
        match = one(
            c,
            """select m.s store_id,m.phrase,1-(m.embedding <=> own.embedding) score
          from memory own join memory m on m.t=own.t and m.b=own.b and m.model=own.model and m.seq<own.seq
          join grants g on (m.t,m.b,m.s)=(g.t,g.b,g.s) and g.actor=:actor
          where own.seq=:seq and own.t=:t and own.b=:b and own.s=:s and m.eligible
          order by score desc limit 1""",
            **p,
            actor=a["actor"],
            seq=current["body"]["memory_id"],
        )
        return dict(
            page([x["body"] for x in items], cursor, limit),
            nearest=dict(match) if match else None,
        )


def transition(req, id, x, role):
    dispatch = None
    with session(req, role) as (c, a):
        p, _ = response(c, a, id)

        def action():
            nonlocal dispatch
            lock(c, p["t"] + p["b"])
            _, row = response(c, a, id)
            b = row["body"]
            snap = snapshot(**profiles(c, p))
            review = one(
                c,
                "select * from reviews where t=:t and b=:b and s=:s and ref=:ref order by rev desc limit 1",
                **p,
                ref=row["ref"],
            )
            if (
                x.revision != b["revision"]
                or row["rev"] != review["rev"]
                or (
                    row["version"] != snap["version"]
                    and not isinstance(x, (Edit, Regenerate))
                )
                or b["generation_status"] == "running"
            ):
                fail(409, "Stale revision or configuration")
            if one(
                c,
                "select 1 from receipts where t=:t and b=:b and s=:s and ref=:ref",
                **p,
                ref=row["ref"],
            ):
                fail(409, "Delivery already recorded")
            r = Review(**dict(review["body"], business=snap["business"]))
            if isinstance(x, (Edit, Regenerate)):
                manual = isinstance(x, Edit)
                language = b["response_language"] if manual else x.preferred_language
                if language and language not in snap["brand"]["supported_languages"]:
                    fail(422, "Unsupported response language")
                snap.update(
                    edit=id,
                    regenerate=not manual,
                    specialist=sensitive(r.review_text) or (manual and "SPECIALIST" in b["reason_codes"]),
                    edit_reason=x.reason if manual else "New draft requested",
                    revision=x.revision + 1,
                    language=language,
                )
                job = enqueue(c, p, a["actor"], req.state.trace, snap, [(1, r, None)])
                if manual:
                    ctx = dict(
                        draft=dict(
                            reply=x.text,
                            sentiment=b["review_sentiment"],
                            language=b["response_language"],
                            quotes=b["supporting_quotes"] or [r.review_text],
                            sensitive="SPECIALIST" in b["reason_codes"],
                        )
                    )
                    query(
                        c,
                        "update tasks set context=:ctx where job=:j",
                        ctx=ctx,
                        j=job["job_id"],
                    )
                for key in ("approved_hash", "decision_reason", "decided_by"):
                    b.pop(key, None)
                b.update(
                    revision=x.revision + 1,
                    generation_status="running",
                    error=None,
                    timeline=[],
                    manual_review_reason=None,
                    reason_codes=["SPECIALIST"] if snap["specialist"] else [],
                    simulation_status=None,
                    approval_status="Pending",
                    generated_response=None,
                    guardrail_status="Flagged",
                    job_id=job["job_id"],
                )
            else:
                publishing = isinstance(x, Publish)
                live = publishing and x.mode == "live"
                if live and (r.source != "gbp" or not gbp.configured(p, r.business.gbp_location_id)):
                    fail(403, "Live GBP authorization unavailable")
                if publishing and (
                    b["approval_status"] != "Approved"
                    or b.get("approved_hash") != hash_json(b["generated_response"])
                ):
                    fail(409, "Approval required")
                if not publishing and b["approval_status"] != "Pending":
                    fail(409)
                if publishing or x.decision == "Approved":
                    if (
                        b["generation_status"] != "ready"
                        or not b["generated_response"]
                        or unsafe(b["generated_response"])
                    ):
                        fail(409, "Content held")
                    if (
                        "SPECIALIST" in b["reason_codes"]
                        and not publishing
                        and "specialist" not in a["roles"]
                    ):
                        fail(403)
                    vector = embed(b["generated_response"])
                    if not relevant(r.review_text, vector):
                        fail(409, "Rewrite this reply to address the customer’s feedback.")
                    u = compare(
                        c,
                        p,
                        b["generated_response"],
                        vector,
                        snap["brand"]["max_similarity"],
                        b["uniqueness"]["attempts"],
                        b["memory_id"],
                        response_id=id,
                    )
                    if u["decision"] != "pass":
                        fail(409, "Conflicting reply")
                if publishing:
                    query(
                        c,
                        "insert into receipts(t,b,s,ref,id,revision,actor,digest) values(:t,:b,:s,:ref,:id,:rev,:actor,:d)",
                        **p,
                        ref=row["ref"],
                        id=id,
                        rev=x.revision,
                        actor=a["actor"],
                        d=b["approved_hash"],
                    )
                    if live:
                        try:
                            grant, token = gbp.preflight(p, r, b["approved_hash"])
                        except PermissionError:
                            fail(403, "Google authorization unavailable")
                        except (ValueError, httpx.HTTPError):
                            fail(409, "Check the original Google review before publishing")
                        dispatch = (grant, token, b["generated_response"])
                        b.update(publish_mode="live", publishing_status="Pending")
                    else:
                        b["simulation_status"] = "succeeded"
                    job = enqueue(
                        c, p, a["actor"], req.state.trace, snap, [(1, r, None)]
                    )
                    query(
                        c,
                        "update tasks set status=:state,error=:err,result=:id where job=:j",
                        state="failed" if live else "succeeded",
                        err=error("GOOGLE_UNCONFIRMED", req.state.trace) if live else None,
                        id=id,
                        j=job["job_id"],
                    )
                    refresh(c, job["job_id"])
                    job = report(c, job["job_id"])
                else:
                    b.update(
                        approval_status=x.decision,
                        decision_reason=x.reason,
                        decided_by=a["actor"],
                    )
                    if x.decision == "Approved":
                        b.update(
                            approved_hash=hash_json(b["generated_response"]),
                            guardrail_status="Passed",
                        )
                    job = b
                query(
                    c,
                    "update lineage set body=:body where id=:id and revision=:rev",
                    body=b,
                    id=id,
                    rev=x.revision,
                )
            query(c, "update results set body=:body where id=:id", body=b, id=id)
            return job

        result = mutate(c, a, req, x.model_dump(), action)
    if not dispatch:
        if isinstance(x, Publish) and x.mode == "live":
            with engine.connect() as c:
                return report(c, result["job_id"])
        return result

    # Commit the receipt before external I/O. Never replay ambiguous writes.
    state, published_at = gbp.send(*dispatch)
    if state == "unknown":
        return result
    confirmed = state == "confirmed"
    patch = dict(publishing_status="Published" if confirmed else "Failed",
                 published_at=published_at if confirmed else None)
    with engine.begin() as c:
        lock(c, p["t"] + p["b"])
        query(c, "update results set body=body||cast(:patch as jsonb) where id=:id",
              patch=patch, id=id)
        query(c, "update lineage set body=body||cast(:patch as jsonb) where id=:id and revision=:rev",
              patch=patch, id=id, rev=x.revision)
        query(c, "update tasks set status=:state,error=:err where job=:j",
              state="succeeded" if confirmed else "failed",
              err=None if confirmed else error("GOOGLE_FAILED", req.state.trace),
              j=result["job_id"])
        refresh(c, result["job_id"])
        return report(c, result["job_id"])


@api.post("/responses/{id}/regenerate", status_code=202)
def regenerate(req: Request, id: ID, x: Regenerate) -> Job:
    return transition(req, id, x, "editor")


@api.post("/responses/{id}/revisions", status_code=202)
def edit(req: Request, id: ID, x: Edit) -> Job:
    return transition(req, id, x, "editor")


@api.post("/responses/{id}/decisions")
def decide(req: Request, id: ID, x: Decision) -> Reply:
    return transition(req, id, x, "approver")


@api.post("/responses/{id}/publish", status_code=202)
def publish(req: Request, id: ID, x: Publish) -> Job:
    return transition(req, id, x, "publisher")


def submit(req, x, ref=None):
    with session(req, "editor") as (c, a):
        r = x.review
        p = scope(c, a, r.business.brand_id, r.business.store_id)

        def action():
            lock(c, p["t"] + p["b"])
            snap = snapshot(**profiles(c, p))
            if isinstance(x, Generate):
                if snap["policy_version"] != x.policy_version:
                    fail(409)
                if x.analysis:
                    x.analysis.check_review(r, a["t"])
                    snap["advice"] = x.analysis.overall_sentiment
                snap["language"] = x.preferred_language or r.language_hint
                if (
                    snap["language"]
                    and snap["language"] not in snap["brand"]["supported_languages"]
                ):
                    fail(422, "Unsupported response language")
            if snap["business"] != r.business.model_dump():
                fail(409, "Profile mismatch")
            return enqueue(
                c,
                p,
                a["actor"],
                req.state.trace,
                snap,
                [(1, r, None)],
                getattr(x, "expected_revision", None),
                ref,
            )

        return mutate(c, a, req, x.model_dump(), action)


@api.post("/responses", status_code=202)
def generate(req: Request, x: Generate) -> Job:
    return submit(req, x)


@api.post("/reviews/{ref}/revisions", status_code=202)
def revise(req: Request, ref: str, x: Revision) -> Job:
    return submit(req, x, ref)


@api.post("/imports", status_code=202, response_model=Job)
@api.post("/preview")
def upload(
    req: Request,
    file: UploadFile,
    brand_id: str = Form(),
    store_id: str = Form(),
    schema_version: Literal["1.0"] = Form(),
    operation: Literal["generate"] = Form(),
):
    with session(req, "editor") as (c, a):
        p = scope(c, a, brand_id, store_id)
        data = file.file.read(2000001)
        if len(data) > 2000000:
            fail(413)

        def process():
            lock(c, p["t"] + p["b"])
            snap = snapshot(**profiles(c, p))
            try:
                headers, entries, known = parse(data, Business(**snap["business"]))
            except Exception:
                fail(422, "Use the sample XLSX headers and 1–100 rows")
            if req.url.path.endswith("imports"):
                snap["known"] = known
                return enqueue(c, p, a["actor"], req.state.trace, snap, entries)
            return dict(
                schema_version=schema_version,
                headers=headers,
                valid=sum(not e for _, _, e in entries),
                duplicates=sum(e == "DUPLICATE" for _, _, e in entries),
                invalid=sum(e == "INVALID_ROW" for _, _, e in entries),
                rows=[dict(row=n, error=e) for n, r, e in entries if e],
            )

        if req.url.path.endswith("preview"):
            return process()
        return mutate(
            c,
            a,
            req,
            [p, operation, schema_version, hashlib.sha256(data).hexdigest()],
            process,
        )


def owned(c, a, j):
    x = one(c, "select * from jobs where t=:t and id=:j", t=a["t"], j=j)
    if not x:
        fail(404)
    scope(c, a, x["b"], x["s"])
    return x


@api.get("/jobs")
def jobs(
    req: Request, brand_id: str, store_id: str, cursor: Cursor = 0, limit: Limit = 20
):
    with session(req) as (c, a):
        p = scope(c, a, brand_id, store_id)
        ids = rows(
            c,
            "select id from jobs where t=:t and b=:b and s=:s order by created desc,id",
            **p,
        )
        result = page(ids, cursor, limit)
        result["items"] = [report(c, x["id"]) for x in result["items"]]
        return result


@api.get("/jobs/{j}")
def job(req: Request, j: str, cursor: Cursor = 0, limit: Limit = 100) -> Job:
    with session(req) as (c, a):
        owned(c, a, j)
        return report(c, j, cursor, limit)


@api.post("/jobs/{j}/retry", status_code=202)
def retry(req: Request, j: str, x: Root) -> Job:
    with session(req, "editor") as (c, a):
        owned(c, a, j)

        def action():
            job = owned(c, a, j)
            lock(c, a["t"] + job["b"])
            if job["snapshot"].get("edit"):
                current = response(c, a, job["snapshot"]["edit"])[1]["body"]
                if (
                    current["revision"] != job["snapshot"]["revision"]
                    or current["generation_status"] != "failed"
                ):
                    fail(409)
                current.update(generation_status="running", error=None)
                query(
                    c,
                    "update results set body=:v where id=:id",
                    v=current,
                    id=current["response_id"],
                )
            if not query(
                c,
                "update tasks set status='queued',attempt=0,due=now(),error=null where job=:j and status='failed' and error->>'retryable'='true'",
                j=j,
            ).rowcount:
                fail(409, "No eligible rows")
            refresh(c, j)
            return report(c, j)

        return mutate(c, a, req, x.model_dump(), action)


class Export(Root):
    job_ids: list[ID] = Field(min_length=1, max_length=100)


def download(req, ids):
    with session(req) as (c, a):
        jobs = [owned(c, a, j) for j in ids]
        if len({(j["b"], j["s"]) for j in jobs}) != 1:
            fail(403)

        def select():
            if any(j["status"] not in ("succeeded", "partial", "failed") for j in jobs):
                fail(409)
            if len(set(ids)) != len(ids):
                fail(422)
            return dict(ids=ids)

        mutate(c, a, req, ids, select) if req.method == "POST" else select()
        items = []
        for job in jobs:
            for row in rows(
                c,
                "select q.n,q.error,r.rid,a.body from tasks q left join reviews r using(t,b,s,ref,rev) left join results a on a.id=q.result where q.job=:j order by q.n",
                j=job["id"],
            ):
                known = job["snapshot"].get("known", {}).get(str(row["n"]), {})
                items.append(
                    row["body"]
                    or dict(
                        review_id=row["rid"] or known.get("rid"),
                        business_name=known.get("name")
                        or job["snapshot"]["business"]["business_name"],
                        error=(row["error"] or {}).get("code"),
                    )
                )
        if len(ids) > 1 and len({v["review_id"] for v in items}) != len(items):
            fail(422)
        return Response(
            workbook(items),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": "attachment; filename=ReplyGuard-Sandbox.xlsx"
            },
        )


@api.get("/responses/{id}/export")
def export_response(req: Request, id: ID):
    with session(req) as (c, a):
        _, row = response(c, a, id)
        body = row["body"]
        if body["generation_status"] == "running":
            fail(409, "Wait for the draft to finish.")
        return Response(
            workbook([body]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=ReplyGuard-Response.xlsx"},
        )


@api.get("/exports/{j}")
def export(req: Request, j: str):
    return download(req, [j])


@api.post("/exports")
def combined(req: Request, x: Export):
    return download(req, x.job_ids)


app.include_router(api)
if Path("dist").exists():
    app.mount("/", StaticFiles(directory="dist", html=True))
if __name__ == "__main__":
    Path("docs/openapi.json").write_text(
        json.dumps(app.openapi(), indent=2), encoding="utf8"
    )

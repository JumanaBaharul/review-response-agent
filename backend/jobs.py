from datetime import UTC, datetime
from uuid import uuid4

from backend.db import engine, lock, one, query, rows
from backend.domain import Review, hash_json, mask
from backend.policy import (
    compare, covers_single_complaint, echo, needs_acknowledgement,
    script_matches, sensitive, specialist_reason, unsafe,
)
from backend.provider import MODEL, VERSION, Failure, infer
from backend.semantic import ENCODER, embed, relevant


def uid():
    return uuid4().hex


def snapshot(store, brand):
    return dict(
        business=store,
        brand=brand,
        policy_version=brand["config_version"],
        version=hash_json([store, brand, MODEL, VERSION]),
    )


def error(code, trace, retry=False):
    return dict(
        code=code,
        message=code.replace("_", " ").capitalize(),
        trace_id=trace,
        retryable=retry,
    )


class Conflict(Exception):
    pass


def enqueue(c, scope, actor, trace, snap, entries, expected=None, ref=None):
    lock(c, scope["t"] + scope["b"])
    job = uid()
    args = dict(**scope, j=job, trace=trace, actor=actor)
    query(
        c,
        "insert into jobs(t,b,s,id,trace,actor,status,snapshot) values(:t,:b,:s,:j,:trace,:actor,'queued',:snap)",
        **args,
        snap=snap,
    )
    for n, r, problem in entries:
        key = rev = None
        if r:
            p = dict(
                **args, rid=r.review_id, source=r.source, digest=r.digest(scope["t"])
            )
            lock(c, str([scope, r.source, r.review_id]))
            old = one(
                c,
                "select * from reviews where t=:t and b=:b and s=:s and source=:source and rid=:rid order by rev desc limit 1",
                **p,
            )
            changed = old and old["digest"] != p["digest"]
            if expected and (
                not changed or old["rev"] != expected or ref != old["ref"]
            ):
                raise Conflict()
            if changed and not expected:
                if len(entries) == 1 and "known" not in snap:
                    raise Conflict()
                problem = "REVISION_REQUIRED"
            else:
                key = old["ref"] if old else uid()
                rev = old["rev"] + int(bool(changed)) if old else 1
                if not old or changed:
                    query(
                        c,
                        "insert into reviews values(:t,:b,:s,:source,:rid,:rev,:key,:digest,:body)",
                        **p,
                        key=key,
                        rev=rev,
                        body=r.model_dump(),
                    )
        query(
            c,
            "insert into tasks(t,b,s,job,n,ref,rev,status,error) values(:t,:b,:s,:j,:n,:key,:rev,:status,:err)",
            **args,
            n=n,
            key=key,
            rev=rev,
            status="failed" if problem else "queued",
            err=error(problem, trace) if problem else None,
        )
    refresh(c, job)
    return report(c, job)


def refresh(c, j):
    lock(c, j)
    statuses = {
        x["status"] for x in rows(c, "select status from tasks where job=:j", j=j)
    }
    state = next(
        (x for x in ["running", "queued", "retry_wait"] if x in statuses),
        "partial" if len(statuses) > 1 else next(iter(statuses)),
    )
    query(c, "update jobs set status=:state where id=:j", j=j, state=state)


def report(c, j, cursor=0, limit=100):
    job = one(c, "select * from jobs where id=:j", j=j)
    items = [
        dict(x)
        for x in rows(
            c,
            """select n as row,status,result result_id,error,attempt,due next_attempt,
            ref review_ref,rev revision,rid review_id from tasks
            left join reviews using(t,b,s,ref,rev) where job=:j order by n""",
            j=j,
        )
    ]
    for x in items:
        x["next_attempt"] = (
            x["next_attempt"].isoformat() if x["status"] == "retry_wait" else None
        )
    return dict(
        schema_version="1.0",
        job_id=j,
        status=job["status"],
        trace_id=job["trace"],
        created=job["created"].isoformat(),
        counts=dict(
            total=len(items),
            succeeded=sum(x["status"] == "succeeded" for x in items),
            failed=sum(x["status"] == "failed" for x in items),
        ),
        result_id=items[0]["result_id"] if len(items) == 1 else None,
        rows=items[cursor : cursor + limit],
        next_cursor=cursor + limit if len(items) > cursor + limit else None,
    )


def step(provider=infer, tenant=None):
    with engine.begin() as c:
        x = one(
            c,
            """select q.*,j.snapshot,j.trace,j.created,r.body from tasks q join jobs j on j.id=q.job
  join reviews r on (r.t,r.b,r.s,r.ref,r.rev)=(q.t,q.b,q.s,q.ref,q.rev)
  where q.status in ('queued','running','retry_wait') and q.due<=now() and ((:tenant='' and q.t not like 'test-%') or q.t=:tenant)
  order by q.due,q.n limit 1 for update of q skip locked""",
            tenant=tenant or "",
        )
        if not x:
            return False
        params = dict(j=x["job"], n=x["n"])
        query(
            c,
            "update tasks set status='running',attempt=attempt+1,due=now()+interval '100 seconds' where job=:j and n=:n",
            **params,
        )
        refresh(c, x["job"])
    result = None
    err = None
    delay = 0
    refund = 0
    data = None
    ctx = x["context"]
    snap = x["snapshot"]
    draft = ctx.get("draft")
    # The immutable review can predate a configuration change.
    r = Review.model_validate(dict(x["body"], business=x["snapshot"]["business"]))
    try:
        starts = ctx.get("provider_starts", 0)
        if snap["version"] != snapshot(snap["business"], snap["brand"])["version"]:
            raise Failure("STALE_CONFIGURATION", spent=False)
        if x["attempt"] >= 3 or (datetime.now(UTC) - x["created"]).days >= 1:
            raise Failure("BUDGET_EXHAUSTED")
        with engine.begin() as c:
            history = [
                v["phrase"][:120]
                for v in rows(
                    c,
                    "select phrase from memory where t=:t and b=:b and s=:s and eligible order by seq desc limit 3",
                    t=x["t"],
                    b=x["b"],
                    s=x["s"],
                )
            ]
        if draft:
            try:
                vector = embed(draft["reply"])
                matches_review = relevant(r.review_text, vector)
            except Exception:
                raise Failure("ENCODER_UNAVAILABLE", True, 65)
        if snap.get("regenerate") and ctx.get("provider_starts", 0) >= 6:
            raise Failure("BUDGET_EXHAUSTED", spent=False)
        ctx["provider_starts"] = ctx.get("provider_starts", 0) + 1
        data = provider(
            r,
            dict(
                snap,
                history=(ctx.get("avoid", []) + history)[:3],
                retry=retry_guidance(ctx.get("timeline", [])) if not draft else None,
                candidate=draft["reply"] if draft else None,
                sentiment=draft["sentiment"] if draft else None,
                language=snap.get("language") or (draft or {}).get("language"),
            ),
            x["trace"],
            ctx.get("repair", False),
        )
        if draft:
            data["matches_review"] = matches_review
        ctx.pop("repair", None)
        # Reject known duplicates locally before spending an audit call.
        precheck = (
            not draft
            and (not snap.get("edit") or snap.get("regenerate"))
            and len(ctx.get("timeline", [])) < snap["brand"]["max_regenerations"]
        )
        if precheck:
            try:
                vector = embed(data["reply"])
            except Exception:
                # The audit stage retries encoder failures without losing the draft.
                precheck = False
    except Failure as e:
        if e.spent:
            ctx.setdefault("provider_errors", []).append(e.code)
        if e.code == "INVALID_OUTPUT":
            ctx["repair"] = True
        err = error(e.code, x["trace"], e.retry)
        if not e.spent:
            ctx["provider_starts"] = starts
        refund = int(not e.spent)
        if e.retry and (not e.spent or x["attempt"] < 2):
            delay = e.delay or 62
    except Exception:
        err = error("GENERATION_ERROR", x["trace"])
    with engine.begin() as c:
        if not one(
            c,
            "select 1 from tasks where job=:j and n=:n and status='running' and attempt=:a for update",
            **params,
            a=x["attempt"] + 1,
        ):
            return True
        if data:
            if not draft:
                if not precheck or not save(c, x, r, data, None, vector, MODEL):
                    ctx["draft"] = data
                delay = 0.01
            else:
                result = save(
                    c,
                    x,
                    r,
                    draft,
                    data,
                    vector,
                    MODEL if provider == infer else "fixture",
                )
                if not result:
                    ctx["avoid"] = (
                        [draft["reply"][:120], *ctx.get("avoid", [])][:3]
                        if not unsafe(draft["reply"]) and data["safe"]
                        else ctx.get("avoid", [])
                    )
                    ctx.pop("draft")
                    delay = 0.01
            query(
                c,
                "update tasks set context=:ctx,attempt=0 where job=:j and n=:n",
                ctx=ctx,
                **params,
            )
        else:
            query(c, "update tasks set context=:ctx where job=:j and n=:n", ctx=ctx, **params)
        state = "succeeded" if result else "retry_wait" if delay else "failed"
        if state == "failed" and snap.get("edit"):
            query(
                c,
                "update results set body=body||cast(:failure as jsonb) where id=:id and (body->>'revision')::int=:rev",
                failure=dict(
                    generation_status="failed",
                    reason_codes=[err["code"]]
                    + (
                        ["SPECIALIST"]
                        if snap.get("specialist") or ctx.get("risk")
                        else []
                    ),
                    timeline=[],
                    manual_review_reason=err["code"],
                    error=err,
                ),
                id=snap["edit"],
                rev=snap["revision"],
            )
        query(
            c,
            "update tasks set result=:rid,error=:err,status=:state,attempt=attempt-:refund,due=now()+:delay*interval '1 second' where job=:j and n=:n",
            **params,
            rid=result,
            state=state,
            err=err,
            delay=delay,
            refund=refund,
        )
        refresh(c, x["job"])
    return True


def retry_guidance(timeline):
    if not timeline:
        return None
    issues = timeline[-1]["issues"]
    hints = [", ".join(issues)]
    if "REPETITION" in issues:
        hints.append(
            "Change focus and opening, not synonyms."
            if len(timeline) == 1
            else "Use direct address and a different detail or perspective."
        )
    if "OFF_TOPIC" in issues:
        hints.append("Name the subject of the review. Remove unrelated details.")
    if "SENTIMENT" in issues:
        hints.append("Recheck sentiment: " + timeline[-1]["expected_sentiment"] + ".")
    if "INCOMPLETE_REPLY" in issues:
        hints.append("Address each side present. For complaints apologise directly to the guest. Do not summarise.")
    if "CONTENT_HOLD" in issues:
        hints.append("Only acknowledge stated facts. No assurances or actions.")
    if "LANGUAGE" in issues:
        hints.append("Match target script and language code.")
    if "EVIDENCE" in issues:
        hints.append("Copy exact review spans.")
    return " ".join(hints)


def save(c, x, r, d, audit, vector, model):
    snap = x["snapshot"]
    ctx = x["context"]
    p = {k: x[k] for k in ("t", "b", "s")}
    lock(c, p["t"] + p["b"])
    rid = snap.get("edit") or uid()
    revision = snap.get("revision", 1)
    reply = d["reply"]
    policy = snap["brand"]
    attempts = ctx.setdefault("timeline", [])
    u = compare(c, p, reply, vector, policy["max_similarity"], len(attempts) + 1, response_id=rid)
    if audit is None:
        if u["decision"] == "pass":
            return False
        # No unaudited candidate may become eligible or appear as a reply.
        reasons = ["REPETITION"]
        if not unsafe(reply):
            ctx["avoid"] = [mask(reply)[:120], *ctx.get("avoid", [])][:3]
        ctx["risk"] = ctx.get("risk", False) or sensitive(r.review_text) or d["sensitive"]
    else:
        reasons = []
        if (
            echo(r.review_text, reply)
            or unsafe(reply)
            or not all(
                audit[k] for k in ("grounded", "safe", "professional", "language_correct")
            )
        ):
            reasons.append("CONTENT_HOLD")
        if not audit.get("matches_review", True):
            reasons.append("OFF_TOPIC")
        if audit.get("review_sentiment", d["sentiment"]) != d["sentiment"]:
            reasons.append("SENTIMENT")
        if needs_acknowledgement(d) or (
            not audit["covers_all_sides"] and not covers_single_complaint(r.review_text, d)
        ):
            reasons.append("INCOMPLETE_REPLY")
        if not d["quotes"] or any(
            not q.strip() or q not in r.review_text for q in d["quotes"]
        ):
            reasons.append("EVIDENCE")
        if (
            d["language"] not in policy["supported_languages"]
            or not script_matches(d["language"], reply)
            or snap.get("language")
            and d["language"] != snap["language"]
        ):
            reasons.append("LANGUAGE")
        # A discarded attempt cannot classify a replacement. Recheck the original
        # review and current reply. Manual edits retain any prior specialist hold.
        reason = specialist_reason(
            r.review_text, d, audit, snap.get("specialist") and not snap.get("regenerate")
        )
        ctx["risk"] = bool(reason)
        if u["decision"] != "pass":
            reasons.append("REPETITION")
    seq = query(
        c,
        "insert into memory(t,b,s,id,revision,model,phrase,embedding,eligible) values(:t,:b,:s,:id,:rev,:model,:phrase,cast(:vec as vector),:ok) returning seq",
        **p,
        id=rid,
        rev=revision,
        model=ENCODER,
        phrase=reply,
        vec=str(vector),
        ok=not reasons,
    ).scalar()
    attempts.append(dict(u, issues=reasons.copy()))
    if "SENTIMENT" in reasons:
        attempts[-1]["expected_sentiment"] = audit["review_sentiment"]
    if audit is None:
        return True
    if (
        reasons
        and (not snap.get("edit") or snap.get("regenerate"))
        and len(attempts) <= policy["max_regenerations"]
    ):
        return None
    if u["decision"] == "retry":
        u["decision"] = "exhausted"
        attempts[-1]["decision"] = "exhausted"
    blocked = bool(reasons)
    if ctx["risk"]:
        reasons.append("SPECIALIST")
    body = dict(
        schema_version="1.0",
        response_id=rid,
        revision=revision,
        review_ref=x["ref"],
        review_id=r.review_id,
        review_text=r.review_text,
        source=r.source,
        star_rating=r.star_rating,
        business_name=r.business.business_name,
        brand_id=p["b"],
        store_id=p["s"],
        review_digest=r.digest(p["t"]),
        review_sentiment=d["sentiment"],
        generated_response=None if blocked else reply,
        response_language=d["language"],
        contextual_relevance="grounded" if audit["grounded"] and "OFF_TOPIC" not in reasons else "uncertain",
        supporting_quotes=[q for q in d["quotes"] if q in r.review_text],
        uniqueness=u,
        timeline=[{k:v for k,v in a.items() if k != "expected_sentiment"} for a in attempts],
        guardrail_status="Flagged" if reasons else "Passed",
        reason_codes=reasons,
        approval_required=True,
        manual_review_reason=", ".join(reason if code == "SPECIALIST" else code for code in reasons) or None,
        generation_status="blocked" if blocked else "ready",
        approval_status="Pending",
        publishing_status="Pending",
        publish_mode="sandbox",
        published_at=None,
        simulation_status=None,
        created=datetime.now(UTC).isoformat(),
        policy_version=snap["policy_version"],
        provenance=dict(
            model_id=model,
            prompt_version=VERSION + ".3",
            config_version=r.business.config_version,
            trace_id=x["trace"],
        ),
        edit_reason=snap.get("edit_reason"),
        memory_id=seq,
        job_id=x["job"],
    )
    if snap.get("edit"):
        query(
            c,
            "update results set body=:body,version=:v where id=:id and (body->>'revision')::int=:rev",
            id=rid,
            body=body,
            v=snap["version"],
            rev=revision,
        )
    else:
        query(
            c,
            "insert into results(t,b,s,id,ref,rev,version,body) values(:t,:b,:s,:id,:ref,:rev,:v,:body)",
            **p,
            id=rid,
            ref=x["ref"],
            rev=x["rev"],
            v=snap["version"],
            body=body,
        )
    query(
        c, "insert into lineage values(:id,:rev,:body)", id=rid, rev=revision, body=body
    )
    return rid

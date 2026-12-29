import hmac
import os
import re
import secrets
from contextlib import contextmanager

from argon2 import PasswordHasher
from fastapi import APIRouter, HTTPException, Request, Response

from backend.db import engine, lock, one, query
from backend.domain import ID, Root, Text, hash_json
from backend.jobs import uid

router = APIRouter()


def fail(status, message="Unavailable"):
    raise HTTPException(status, message)


def origin(req):
    if req.headers.get("origin") not in {
        f"http://{h}:{p}" for h in ["localhost", "127.0.0.1"] for p in [5174, 8002]
    } | {os.getenv("PUBLIC_ORIGIN", "disabled")}:
        fail(403)


class Login(Root):
    username: ID
    password: Text


@router.post("/session")
def login(req: Request, res: Response, x: Login):
    origin(req)
    ip = req.client.host
    with engine.begin() as c:
        lock(c, ip)
        query(c, "delete from attempts where at<now()-interval '1 minute'")
        if query(c, "select count(*) from attempts where ip=:ip", ip=ip).scalar() >= 10:
            fail(429)
        query(c, "insert into attempts(ip) values(:ip)", ip=ip)
    with engine.begin() as c:
        a = one(c, "select * from actors where actor=:u", u=x.username)
        try:
            PasswordHasher().verify(
                a["password"] if a else PasswordHasher().hash(uid()), x.password
            )
        except Exception:
            fail(401, "Check sign-in details")
        if not a:
            fail(401)
        token = secrets.token_urlsafe(36)
        csrf = secrets.token_urlsafe(24)
        query(
            c,
            "delete from sessions where token=:old or expires<now()",
            old=hash_json(req.cookies.get("replyguard", "")),
        )
        query(
            c,
            "insert into sessions values(:token,:actor,:csrf,now()+interval '8 hours')",
            token=hash_json(token),
            actor=x.username,
            csrf=csrf,
        )
        res.set_cookie(
            "replyguard",
            token,
            max_age=28800,
            httponly=True,
            samesite="strict",
            secure=req.url.scheme == "https"
            or req.url.hostname not in ("127.0.0.1", "localhost"),
        )
        return identity(c, a, csrf)


def identity(c, a, csrf):
    return dict(
        schema_version="1.0",
        actor=a["actor"],
        roles=a["roles"],
        csrf_token=csrf,
        scopes=[
            dict(x)
            for x in query(
                c,
                "select b brand_id,s store_id from grants where actor=:a",
                a=a["actor"],
            ).mappings()
        ],
    )


def auth(c, req, role):
    h = req.headers
    if "authorization" in h:
        token = os.getenv("REPLYGUARD_SERVICE_TOKEN")
        if not token or not hmac.compare_digest(
            h["authorization"].encode(), ("Bearer " + token).encode()
        ):
            fail(401)
        a = one(
            c,
            "select * from actors where t=:t and actor=:u",
            t=h.get("x-tenant-id"),
            u=h.get("x-actor-id"),
        )
        if not a or a["actor"] not in os.getenv("SERVICE_ACTORS", "").split(","):
            fail(403)
    else:
        a = one(
            c,
            "select * from sessions join actors using(actor) where token=:k and expires>now()",
            k=hash_json(req.cookies.get("replyguard", "")),
        )
        if not a:
            fail(401)
        if req.method != "GET":
            origin(req)
            if a["csrf"] != h.get("x-csrf-token"):
                fail(403)
    if role and role not in a["roles"]:
        fail(403)
    return a


@router.get("/session")
def me(req: Request):
    with engine.begin() as c:
        a = auth(c, req, None)
        return identity(c, a, a.get("csrf"))


@router.delete("/session")
def logout(req: Request, res: Response):
    with engine.begin() as c:
        a = auth(c, req, None)
        query(c, "delete from sessions where token=:token", token=a.get("token"))
    res.delete_cookie("replyguard")
    return {"schema_version": "1.0"}


def scope(c, a, b, s):
    p = dict(t=a["t"], b=b, s=s)
    if not one(
        c,
        "select 1 from grants where actor=:actor and t=:t and b=:b and s=:s",
        actor=a["actor"],
        **p,
    ):
        fail(403)
    return p


@contextmanager
def session(req, role="viewer"):
    with engine.begin() as c:
        yield c, auth(c, req, role)


def mutate(c, a, req, body, action):
    k = req.headers.get("idempotency-key", "")
    if not re.fullmatch(r"[\x21-\x7e]{1,150}", k):
        fail(400, "Idempotency-Key required")
    p = dict(t=a["t"], actor=a["actor"], path=req.method + " " + req.url.path, k=k)
    digest = hash_json(
        [p, req.headers.get("if-match"), req.headers.get("if-none-match"), body]
    )
    lock(c, str(p))
    old = one(
        c,
        "select * from mutations where t=:t and actor=:actor and path=:path and k=:k",
        **p,
    )
    if old:
        if digest != old["digest"]:
            fail(409, "Key already used")
        return old["result"]
    result = action()
    query(
        c,
        "insert into mutations(t,actor,path,k,digest,result) values(:t,:actor,:path,:k,:d,:r)",
        **p,
        d=digest,
        r=result,
    )
    query(
        c,
        "insert into events(t,actor,path,trace,detail) values(:t,:actor,:path,:trace,:detail)",
        **p,
        trace=req.state.trace,
        detail=dict(
            job=result.get("job_id"),
            version=result.get("config_version"),
            digest=digest,
        ),
    )
    return result

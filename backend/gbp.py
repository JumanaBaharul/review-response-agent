"""Unwired GBP transport boundary. Caller must reserve delivery and supply verified grants."""

import re
from dataclasses import dataclass
from datetime import datetime

import httpx

from backend.domain import hash_json


@dataclass(frozen=True)
class Grant:
    account: str
    location: str
    review: str
    approved_hash: str
    verified: bool
    scope: str
    state: str


def update_reply(
    client: httpx.Client, grant: Grant, token: str, comment: str
) -> tuple[str, str | None]:
    if not (
        token
        and grant.verified
        and grant.state == "reserved"
        and grant.scope == "https://www.googleapis.com/auth/business.manage"
        and grant.approved_hash == hash_json(comment)
        and all(
            re.fullmatch("[a-zA-Z0-9_-]+", v)
            for v in (grant.account, grant.location, grant.review)
        )
    ):
        raise PermissionError()
    url = f"https://mybusiness.googleapis.com/v4/accounts/{grant.account}/locations/{grant.location}/reviews/{grant.review}/reply"
    try:
        res = client.put(
            url,
            json={"comment": comment},
            headers={"Authorization": "Bearer " + token},
            timeout=30,
            follow_redirects=False,
        )
        if res.status_code in (400, 401, 403, 404):
            return "failed", None
        if res.status_code == 200:
            value = res.json()
            if (
                value["comment"] == comment
                and datetime.fromisoformat(value["updateTime"]).tzinfo
            ):
                return "confirmed", value["updateTime"]
    except (httpx.HTTPError, TypeError, ValueError, KeyError):
        pass
    return "unknown", None

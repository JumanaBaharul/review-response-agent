"""Opt-in Google delivery for one explicitly bound tenant and store."""

import os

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

SCOPE = "https://www.googleapis.com/auth/business.manage"


def configured(scope, location):
    """A server operator binds the credential to a single verified store."""
    return bool(
        os.getenv("GBP_LIVE") == "1"
        and os.getenv("GBP_ACCESS_TOKEN")
        and os.getenv("GBP_ACCOUNT_ID")
        and location and os.getenv("GBP_LOCATION_ID") == location
        and all(os.getenv("GBP_" + name) == scope[key] for key, name in
                (("t", "TENANT_ID"), ("b", "BRAND_ID"), ("s", "STORE_ID")))
    )


def preflight(scope, review, digest):
    location = review.business.gbp_location_id
    if review.source != "gbp" or not configured(scope, location):
        raise PermissionError()
    account = os.environ["GBP_ACCOUNT_ID"]
    token = os.environ["GBP_ACCESS_TOKEN"]
    if not all(re.fullmatch(r"[a-zA-Z0-9_-]+", part)
               for part in (account, location, review.review_id)):
        raise PermissionError()
    path = f"accounts/{account}/locations/{location}/reviews/{review.review_id}"
    with httpx.Client(timeout=10, follow_redirects=False) as client:
        response = client.get("https://mybusiness.googleapis.com/v4/" + path,
                              headers={"Authorization": "Bearer " + token})
        if response.status_code != 200:
            raise PermissionError()
        remote = response.json()
    stars = ("", "ONE", "TWO", "THREE", "FOUR", "FIVE")
    if (not isinstance(remote, dict) or remote.get("reviewId") != review.review_id
            or remote.get("name", path) != path or "reviewReply" in remote
            or remote.get("comment") != review.review_text
            or (review.star_rating and remote.get("starRating") != stars[review.star_rating])):
        raise ValueError("Review changed or already answered")
    return Grant(account, location, review.review_id, digest, True, SCOPE, "reserved"), token


def send(grant, token, comment):
    with httpx.Client() as client:
        return update_reply(client, grant, token, comment)

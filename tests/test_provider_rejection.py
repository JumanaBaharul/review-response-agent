import httpx

from backend.provider import rejected_request


def test_repair_only_for_bad_json_once():
    response = httpx.Response(400, json={"error": {"code": "json_validate_failed"}})
    failure = rejected_request(response, False)
    assert failure.code == "INVALID_OUTPUT" and failure.retry
    assert not rejected_request(response, True).retry
    for response in [httpx.Response(400, text="private"), httpx.Response(400, json={"error": {"code": "invalid_request"}})]:
        failure = rejected_request(response, False)
        assert failure.code == "PROVIDER_400" and not failure.retry


def test_provider_reset_windows():
    from backend.provider import cooldown

    assert cooldown({}) == 0
    assert cooldown({"x-ratelimit-remaining-requests": "20"}) == 0
    assert cooldown({
        "retry-after": "2",
        "x-ratelimit-remaining-requests": "0",
        "x-ratelimit-reset-requests": "1m2.5s",
        "x-ratelimit-remaining-tokens": "100",
        "x-ratelimit-reset-tokens": "500ms",
    }) == 62.5
    assert cooldown({"retry-after": "bad", "x-ratelimit-remaining-tokens": "bad"}) == 0

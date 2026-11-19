import json
import time

import httpx
import jwt
import pytest

from flight_mcp.models import DomainError
from flight_mcp.partner import PartnerAdapter, connect
from flight_mcp.security import DemoAuthorizationCodes, RateLimiter, issue_token, pkce_challenge, signature, verify_token
from conftest import FUTURE, KEY, PARTNER_KEY, approved


@pytest.mark.parametrize("change", ["expired", "issuer", "audience", "algorithm", "signature"])
def test_token_validation(env, change):
    claims = jwt.decode(issue_token(KEY), KEY, algorithms=["HS256"], options={"verify_aud": False})
    if change == "expired":
        claims["exp"] = int(time.time()) - 1
    if change == "issuer":
        claims["iss"] = "wrong"
    if change == "audience":
        claims["aud"] = "other-api"
    token = jwt.encode(claims, KEY if change != "signature" else "wrong" * 10, algorithm="HS384" if change == "algorithm" else "HS256")
    with pytest.raises(DomainError) as error:
        verify_token(token, KEY, "flights:read")
    assert error.value.code == "UNAUTHORIZED"


def test_missing_scope_cannot_book(env):
    env.service.token = issue_token(KEY, scopes=["flights:read"])
    response = env.service.invoke("book", quote_id="anything", idempotency_key="booking-001")
    assert response["code"] == "FORBIDDEN"


def test_rate_limit_is_per_caller_and_recovers():
    now = [0.0]
    limiter = RateLimiter(limit=2, window=60, clock=lambda: now[0])
    limiter.check("a"); limiter.check("a"); limiter.check("b")
    with pytest.raises(DomainError):
        limiter.check("a")
    now[0] = 61
    limiter.check("a")


def test_hmac_tamper_and_replay_rejected(env):
    stamp, nonce, caller = str(int(time.time())), "fixed-nonce", "demo-traveler"
    body = json.dumps({"origin": "GOT", "destination": "LHR", "departure_date": FUTURE, "passengers": 1}).encode()
    headers = {"x-timestamp": stamp, "x-nonce": nonce, "x-caller": caller,
               "x-signature": signature(PARTNER_KEY, "POST", "/search", body, stamp, nonce, caller)}
    request = httpx.Request("POST", "http://partner/search", content=body, headers=headers)
    assert env.partner.handle(request).status_code == 200
    assert env.partner.handle(request).status_code == 401
    headers["x-nonce"] = "new-nonce"
    request = httpx.Request("POST", "http://partner/search", content=body+b" ", headers=headers)
    assert env.partner.handle(request).status_code == 401


def test_read_retry_is_bounded_and_has_fresh_signatures(env):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(503) if len(requests) == 1 else env.partner.handle(request)
    client = httpx.Client(base_url="http://partner", transport=httpx.MockTransport(handler))
    env.service.adapter = PartnerAdapter(client, PARTNER_KEY)
    assert len(env.service.search("GOT", "LHR", FUTURE, 1)["offers"]) == 2
    assert len(requests) == 2 and requests[0].headers["x-nonce"] != requests[1].headers["x-nonce"]


def test_timeout_after_commit_reuses_partner_idempotency(env):
    result = approved(env)
    calls = []
    def handler(request):
        response = env.partner.handle(request)
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ReadTimeout("lost response after partner committed")
        return response
    client = httpx.Client(base_url="http://partner", transport=httpx.MockTransport(handler))
    env.service.adapter = PartnerAdapter(client, PARTNER_KEY)
    with pytest.raises(DomainError) as error:
        env.service.book(result["quote_id"], "booking-001")
    assert error.value.retryable and len(calls) == 1  # writes are not automatically retried
    booked = env.service.book(result["quote_id"], "booking-001")
    assert booked["booking_id"].startswith("SIM-")
    with connect(env.partner.db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1


@pytest.mark.parametrize("payload", [{"offers": [{"garbage": True}]}, {"offers": "not-a-list"}, {"unknown": []}])
def test_bad_partner_contract_is_normalized(env, payload):
    client = httpx.Client(base_url="http://partner", transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload)))
    env.service.adapter = PartnerAdapter(client, PARTNER_KEY)
    result = env.service.invoke("search", origin="GOT", destination="LHR", departure_date=FUTURE, passengers=1)
    assert result["code"] == "PARTNER_SCHEMA" and not result["retryable"]


def test_partner_may_not_substitute_a_different_itinerary(env):
    offer = env.service.search("GOT", "LHR", FUTURE, 1)["offers"][0]
    wrong = offer | {"destination": "CDG"}
    client = httpx.Client(base_url="http://partner", transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"offer": wrong})))
    env.service.adapter = PartnerAdapter(client, PARTNER_KEY)
    result = env.service.invoke("prepare", offer_id=offer["offer_id"], max_total_minor=50000)
    assert result["code"] == "PARTNER_SCHEMA"


def test_pkce_success_single_use_and_wrong_verifier():
    codes = DemoAuthorizationCodes(KEY)
    verifier = "A" * 43
    args = {"client_id": "local-host", "redirect_uri": "http://127.0.0.1/callback"}
    code = codes.authorize("demo-traveler", pkce_challenge(verifier), approved=True, **args)
    token = codes.exchange(code, verifier, **args)
    assert verify_token(token, KEY, "booking:write").subject == "demo-traveler"
    with pytest.raises(DomainError):
        codes.exchange(code, verifier, **args)
    code = codes.authorize("demo-traveler", pkce_challenge(verifier), approved=True, **args)
    with pytest.raises(DomainError):
        codes.exchange(code, "B" * 43, **args)


@pytest.mark.parametrize("approved,client,redirect", [(False,"local-host","http://127.0.0.1/callback"),
    (True,"unknown","http://127.0.0.1/callback"), (True,"local-host","https://attacker.invalid")])
def test_pkce_model_needs_host_consent_and_registered_client(approved, client, redirect):
    with pytest.raises(DomainError):
        DemoAuthorizationCodes(KEY).authorize("demo-traveler", pkce_challenge("A"*43), approved=approved, client_id=client, redirect_uri=redirect)


def test_logs_do_not_contain_access_token_or_offer(caplog, env):
    import logging
    with caplog.at_level(logging.INFO, logger="flight_workbench"):
        env.service.invoke("search", origin="GOT", destination="LHR", departure_date=FUTURE, passengers=1)
    assert "duration_ms" in caplog.text
    assert env.service.token not in caplog.text and "GOT" not in caplog.text


import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from flight_mcp.models import DomainError
from flight_mcp.partner import connect
from flight_mcp.security import issue_token
from flight_mcp.service import approve_quote
from conftest import FUTURE, KEY, approved, quote


@pytest.mark.parametrize("args", [
    ("got", "LHR", FUTURE, 1), ("GOT", "GOT", FUTURE, 1),
    ("GOT", "LHR", "not-a-date", 1), ("GOT", "LHR", "2020-01-01", 1),
    ("GOT", "LHR", FUTURE, 0), ("GOT", "LHR", FUTURE, 7),
    ("GOT", "LHR", FUTURE, True), ("GOT", "LHR", FUTURE, "1"),
])
def test_search_rejects_invalid_inputs(env, args):
    with pytest.raises(DomainError, match="IATA"):
        env.service.search(*args)


def test_fare_comparison_keeps_self_transfer_and_baggage_explicit(env):
    data = env.service.search("GOT", "LHR", FUTURE, 2)
    cheap, direct = data["offers"][1], data["offers"][0]
    assert cheap["total_minor"] == 36000 and cheap["checked_bag_kg"] == 0
    assert cheap["self_transfer"] and len(cheap["warnings"]) == 2
    assert direct["checked_bag_kg"] == 23 and not direct["self_transfer"]


def test_reprices_before_preparing_and_enforces_budget(env):
    offer = env.service.search("GOT", "LHR", FUTURE, 1)["offers"][0]
    env.partner.price_delta = 2000
    with pytest.raises(DomainError) as error:
        env.service.prepare(offer["offer_id"], 26000)
    assert error.value.code == "PRICE_LIMIT"
    prepared = env.service.prepare(offer["offer_id"], 28000)
    assert prepared["offer"]["total_minor"] == 28000


@pytest.mark.parametrize("budget", [0, -5, True, "30000"])
def test_budget_requires_positive_integer(env, budget):
    with pytest.raises(DomainError) as error:
        env.service.prepare("anything", budget)
    assert error.value.code == "INVALID_INPUT"


def test_agent_cannot_book_without_host_approval(env):
    result = quote(env)
    with pytest.raises(DomainError) as error:
        env.service.book(result["quote_id"], "booking-001")
    assert error.value.code == "APPROVAL_REQUIRED"
    with connect(env.partner.db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 0


def test_expired_quote_needs_new_approval(env):
    result = approved(env)
    env.service.clock = lambda: result["expires_at"] + 1
    with pytest.raises(DomainError) as error:
        env.service.book(result["quote_id"], "booking-001")
    assert error.value.code == "QUOTE_EXPIRED"


def test_mutated_quote_invalidates_approval(env):
    result = approved(env)
    changed = result["offer"] | {"total_minor": 1}
    with connect(env.db) as db:
        db.execute("UPDATE quotes SET offer=? WHERE id=?", (json.dumps(changed), result["quote_id"]))
    with pytest.raises(DomainError) as error:
        env.service.book(result["quote_id"], "booking-001")
    assert error.value.code == "APPROVAL_REQUIRED"


def test_wrong_approval_fingerprint_is_rejected(env):
    result = quote(env)
    with pytest.raises(DomainError):
        approve_quote(env.db, result["quote_id"], "wrong-fingerprint")


@pytest.mark.parametrize("change,code", [("price", "OFFER_CHANGED"), ("sold", "SOLD_OUT")])
def test_partner_change_after_approval_does_not_silently_book(env, change, code):
    result = approved(env)
    if change == "price":
        env.partner.price_delta = 500
    else:
        env.partner.available = False
    with pytest.raises(DomainError) as error:
        env.service.book(result["quote_id"], "booking-001")
    assert error.value.code == code


def test_repeated_booking_is_idempotent(env):
    result = approved(env)
    first = env.service.book(result["quote_id"], "booking-001")
    second = env.service.book(result["quote_id"], "booking-001")
    third = env.service.book(result["quote_id"], "booking-002")
    assert first == second == third and first["simulated"]
    with connect(env.partner.db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1


def test_same_key_cannot_change_quote(env):
    first = approved(env)
    env.service.book(first["quote_id"], "booking-001")
    second = approved(env)
    with pytest.raises(DomainError) as error:
        env.service.book(second["quote_id"], "booking-001")
    assert error.value.code == "IDEMPOTENCY_CONFLICT"


def test_concurrent_different_client_keys_create_one_partner_booking(env):
    result = approved(env)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(lambda n: env.service.book(result["quote_id"], f"concurrent-{n}"), range(4)))
    assert len({r["booking_id"] for r in rows}) == 1


def test_quotes_and_offer_ids_are_caller_bound(env):
    result = approved(env)
    env.service.token = issue_token(KEY, "different-caller")
    with pytest.raises(DomainError) as error:
        env.service.book(result["quote_id"], "booking-001")
    assert error.value.code == "QUOTE_NOT_FOUND"
    with pytest.raises(DomainError) as error:
        env.service.prepare(result["offer"]["offer_id"], 30000)
    assert error.value.code == "OFFER_NOT_FOUND"


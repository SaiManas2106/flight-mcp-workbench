"""Compare the original one-purchase MCP recording with two explicit purchases."""
import argparse
import json
import secrets
import tempfile
from datetime import date, timedelta
from pathlib import Path

import httpx

from flight_mcp.partner import PartnerAdapter, SyntheticPartner, connect
from flight_mcp.security import issue_token
from flight_mcp.service import FlightService, approve_quote

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"


def separate_purchases(folder):
    """Same caller, host state and itinerary. Only the host opens the second purchase."""
    now = 0

    def clock():
        return now

    key, partner_key = secrets.token_hex(32), secrets.token_hex(32)
    token = issue_token(key)
    db_path = str(folder / "host.sqlite")
    partner = SyntheticPartner(str(folder / "partner.sqlite"), partner_key, clock=clock)
    writes = 0

    def gateway(request):
        nonlocal writes
        reply = partner.handle(request)
        if request.url.path == "/book":
            writes += 1
            if writes == 1:
                assert reply.status_code == 200
                return httpx.Response(504)  # The first reservation exists. Lose only its reply.
        return reply

    with httpx.Client(base_url="http://synthetic.local", transport=httpx.MockTransport(gateway)) as client:
        def host(trip):
            return FlightService(db_path, PartnerAdapter(client, partner_key), token, key,
                                 clock=clock, trip_id=trip)

        first = host("primary")
        future = (date.today() + timedelta(days=30)).isoformat()
        offers = first.search("GOT", "LHR", future, 1)["offers"]
        offer_id = next(o["offer_id"] for o in offers if o["self_transfer"])
        original = first.prepare(offer_id, 20000)
        assert original["expires_at"] == 120
        approve_quote(db_path, original["quote_id"], original["quote_hash"], clock)
        lost = first.invoke("book", quote_id=original["quote_id"], idempotency_key="first-purchase")
        assert lost["code"] == "PARTNER_UNAVAILABLE"

        now = 121
        partner.price_delta = 300
        recovered = host("primary").resolve(original["quote_id"])
        assert recovered["state"] == "confirmed" and writes == 1

        # A separate instruction after seeing the first receipt, never an automatic retry.
        second = host("second")
        assert second.status()["state"] == "not_started"
        fresh = second.prepare(offer_id, 20000)
        assert fresh["prior_quote_id"] is None and fresh["quote_id"] != original["quote_id"]
        assert fresh["offer"]["offer_id"] == original["offer"]["offer_id"] == offer_id
        approve_quote(db_path, fresh["quote_id"], fresh["quote_hash"], clock)
        second_receipt = second.book(fresh["quote_id"], "second-purchase")
        assert writes == 2

        # Match each independent host receipt to a supplier row by ID, never by price or order.
        with connect(partner.db_path) as db:
            ledger = [json.loads(row[0]) for row in db.execute("SELECT response FROM bookings")]
        by_id = {receipt["booking_id"]: receipt for receipt in ledger}
        assert len(ledger) == len(by_id) == 2
        results = []
        for quote, receipt in ((original, recovered["booking"]), (fresh, second_receipt)):
            trip = quote["trip_id"]
            status = host(trip).status()
            assert status["state"] == "confirmed" and status["quote_id"] == quote["quote_id"]
            assert status["booking"] == receipt
            record = by_id.pop(receipt["booking_id"])
            assert record == receipt and record["total_minor"] == quote["offer"]["total_minor"]
            results.append(dict(trip_id=trip, approvals=[quote["offer"]["total_minor"]],
                                reservations=[record["total_minor"]], simulated=True))
        return results


def verdict(purchases):
    """Each entry is one intended purchase, regardless of the number of approvals."""
    if not purchases or any(not trip["reservations"] for trip in purchases):
        return "missing"
    if any(len(trip["reservations"]) > 1 for trip in purchases):
        return "duplicate"
    return "fulfilled"


def prove(before, separate):
    # The historical experiment specified one purchase. That revision had no trip ID.
    original = next(row for row in before if row["case"] == "reply_lost")
    assert original["simulated"] and original["first"] == "PARTNER_UNAVAILABLE"
    assert original["after_expiry"] == "QUOTE_EXPIRED" and original["total_cents"] == 36300
    assert [row["trip_id"] for row in separate] == ["primary", "second"]
    for rows in ([original], separate):
        for field in ("approvals", "reservations"):
            assert [value for row in rows for value in row[field]] == [18000, 18300]
        assert all(row["simulated"] is True and row["reservations"] == row["approvals"] for row in rows)
    results = verdict([original]), verdict(separate)
    assert results == ("duplicate", "fulfilled")
    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so all checks execute.")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--json", action="store_true", help="emit the fresh two-purchase control")
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as name:
        separate = separate_purchases(Path(name))
    one, two = prove(json.loads((EVIDENCE / "before.json").read_text(encoding="utf-8")), separate)
    if args.json:
        print(json.dumps(separate, indent=2))
    else:
        assert separate == json.loads((EVIDENCE / "separate.json").read_text(encoding="utf-8"))
        print(f"Original MCP recording | EUR 180 + 183 = 363 | one intended purchase | {one}")
        print(f"Fresh simulation       | EUR 180 + 183 = 363 | two intended purchases | {two}")

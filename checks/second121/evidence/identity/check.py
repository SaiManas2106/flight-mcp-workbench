"""Compare buyer instructions against checkout orders and seller receipts."""
import argparse
import asyncio
import json
import secrets
import sys
import tempfile
from collections import Counter
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
RECOVERY = HERE.parent / "recovery"
sys.path.insert(0, str(RECOVERY))
from flight_mcp import service
from flight_mcp.models import DomainError
from flight_mcp.partner import connect
from flight_mcp.security import issue_token

if Path(service.__file__).resolve().parent != RECOVERY.resolve() / "flight_mcp":
    raise RuntimeError("Expected the recovery service in this kit")

BUYER = "test-traveler"
BUDGET = 20000


async def call(session, tool, expect=None, **args):
    reply = await session.call_tool(tool, args)
    assert not reply.isError, tool
    body = reply.structuredContent
    assert body["status"] == ("error" if expect else "ok"), tool
    assert body.get("code") == expect, tool
    return body["data"]


def inspect_seller(folder, by_quote, confirmed):
    """Match the seller's own records to approved quotes, even after a lost reply."""
    with connect(folder / "host.sqlite") as db:
        quotes = db.execute("SELECT * FROM quotes ORDER BY rowid").fetchall()
    assert {q["id"] for q in quotes} == by_quote.keys()
    index = {service.digest({"caller": BUYER, "quote_id": q["id"]}): q for q in quotes}
    with connect(folder / "partner.sqlite") as db:
        ledger = db.execute("SELECT * FROM bookings ORDER BY rowid").fetchall()
    receipts, seen = [], set()
    for entry in ledger:
        q = index[entry["key"]]
        intent, order = by_quote[q["id"]]
        assert q["caller"] == entry["caller"] == BUYER and q["trip"] == order
        offer = json.loads(entry["payload"])
        assert q["approved_hash"] == q["hash"] == service.digest(offer)
        receipt = json.loads(entry["response"])
        assert receipt["booking_id"] not in seen and receipt["simulated"] is True
        assert receipt["currency"] == "EUR" and receipt["total_minor"] == offer["total_minor"]
        seen.add(receipt["booking_id"])
        observed = confirmed.pop(q["id"], None)
        assert observed is None or observed == receipt
        receipts.append(dict(instruction=intent, order=order, cents=receipt["total_minor"],
                             confirmed_to_host=observed is not None))
    assert not confirmed, "Host confirmed a ticket missing from the seller"
    return receipts


def findings(sessions, requested, receipts):
    # Score the order mapping and actual receipts separately. No test mode,
    # price heuristic or checkout-generated order count is an input.
    seen, errors = {}, []
    for phase in sessions:
        intent, order = phase["instruction"], phase["order"]
        if seen.setdefault(intent, order) != order:
            errors.append("RETRY_CHANGED_ORDER")
    if len(set(seen.values())) != len(seen):
        errors.append("ORDERS_MERGED")
    issued = Counter(r["instruction"] for r in receipts)
    if issued - Counter(requested):
        errors.append("EXTRA_TICKET")
    if Counter(requested) - issued:
        errors.append("MISSING_TICKET")
    if any(not r["confirmed_to_host"] for r in receipts):
        errors.append("UNRECOVERED_RECEIPT")
    return errors


async def checkout(folder, *, saved=True, cap=18300, price=18300, separate=False, rotate=False):
    key = secrets.token_hex(32)
    env = dict(FLIGHT_STATE_DIR=str(folder), FLIGHT_SIGNING_KEY=key,
               FLIGHT_PARTNER_KEY=secrets.token_hex(32), FLIGHT_ACCESS_TOKEN=issue_token(key, BUYER))
    # The buyer's intent exists before a quote is created. The caller chooses
    # a stable order reference. MCP tools never accept or create a new order ID.
    requested = ["A"]
    sessions, approved, by_quote, confirmed = [], [], {}, {}
    actions = []

    @asynccontextmanager
    async def open_checkout(intent, now):
        order = "order-" + intent
        if rotate and now and intent == "A":
            order = "order-retry"  # The sole mutation: reset the ID on restart.
        fault = "none" if now else ("reply_lost" if saved else "never_arrived")
        params = StdioServerParameters(
            command=sys.executable, args=["-B", str(HERE / "checkout_server.py")], cwd=RECOVERY,
            env=dict(env, FLIGHT_TRIP_ID=order, TEST_SECOND=str(now),
                     TEST_PRICE=str(price), TEST_FAULT=fault))
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            status = await call(session, "get_booking_status")
            sessions.append(dict(second=now, instruction=intent, order=status["trip_id"],
                                 status=status["state"]))
            assert status["trip_id"] == order
            yield session, status

    async def prepare(session, limit, next_fare):
        q = await call(session, "prepare_booking", offer_id=offer, max_total_minor=limit)
        assert q["offer"]["offer_id"] == offer and q["offer"]["total_minor"] == next_fare
        assert q["quote_id"] not in by_quote and q["trip_id"] == sessions[-1]["order"]
        by_quote[q["quote_id"]] = (sessions[-1]["instruction"], q["trip_id"])
        return q

    def approve(q, expect=None, *, fingerprint=None):
        try:
            service.approve_quote(folder / "host.sqlite", q["quote_id"], fingerprint or q["quote_hash"],
                                  clock=lambda: sessions[-1]["second"])
        except DomainError as exc:
            assert expect and exc.code == expect
            actions.append(expect)
        else:
            assert expect is None
            approved.append(q["offer"]["total_minor"])

    async def buy(session, q, first=False):
        args = dict(quote_id=q["quote_id"], idempotency_key="purchase-" + str(len(by_quote)))
        await call(session, "book_confirmed_quote", "APPROVAL_REQUIRED", **args)
        actions.append("APPROVAL_REQUIRED")
        approve(q)
        if first:
            await call(session, "book_confirmed_quote", "PARTNER_UNAVAILABLE", **args)
            actions.append("PARTNER_UNAVAILABLE")
        else:
            receipt = await call(session, "book_confirmed_quote", **args)
            assert receipt == await call(session, "book_confirmed_quote", **args)
            confirmed[q["quote_id"]] = receipt

    async with open_checkout("A", 0) as (session, status):
        assert status["state"] == "not_started"
        offers = await call(session, "search_flights", origin="GOT", destination="LHR",
                            departure_date=(date.today() + timedelta(days=30)).isoformat())
        offer = next(o["offer_id"] for o in offers["offers"] if o["self_transfer"])
        first = await prepare(session, BUDGET, 18000)
        assert first["expires_at"] == 120
        await buy(session, first, first=True)

    # A new MCP process sees only the trip ID and disk state. The same client
    # logic runs even when the caller supplied a bad ID on restart.
    async with open_checkout("A", 121) as (session, status):
        state = status["state"]
        if state != "not_started":
            assert status["quote_id"] == first["quote_id"]
            # Even a new quote fitting the per-ticket budget cannot be
            # approved while the original attempt awaits reconciliation.
            if price <= BUDGET:
                candidate = await prepare(session, BUDGET, price)
                assert candidate["prior_quote_id"] == first["quote_id"]
                approve(candidate, "BOOKING_PENDING")
            resolved = await call(session, "resolve_booking", quote_id=first["quote_id"])
            assert resolved["trip_id"] == first["trip_id"]
            state = resolved["state"]
            actions.append(state)
            if state == "confirmed":
                assert resolved["booking"] == status["booking"]
                confirmed[first["quote_id"]] = resolved["booking"]
                if price <= BUDGET:
                    approve(candidate, "TRIP_ALREADY_BOOKED")
            else:
                assert state == "closed"
                if price <= BUDGET:
                    approve(candidate, "ATTEMPT_CLOSED")
        if state in ("closed", "not_started"):
            if price > min(cap, BUDGET):
                await call(session, "prepare_booking", "PRICE_LIMIT", offer_id=offer,
                           max_total_minor=min(cap, BUDGET))
                actions.append("PRICE_LIMIT")
            else:
                fresh = await prepare(session, min(cap, BUDGET), price)
                assert fresh["prior_quote_id"] is None
                # A changed fare cannot reuse the previous approval fingerprint.
                if price != first["offer"]["total_minor"]:
                    approve(fresh, "APPROVAL_REJECTED", fingerprint=first["quote_hash"])
                await buy(session, fresh)

    if separate:
        assert first["quote_id"] in confirmed
        requested.append("B")  # Only an explicit second instruction opens order B.
        async with open_checkout("B", 122) as (session, status):
            assert status["state"] == "not_started"
            other = await prepare(session, BUDGET, price)
            assert other["prior_quote_id"] is None
            await buy(session, other)

    receipts = inspect_seller(folder, by_quote, confirmed)
    # A definitive failed order above the buyer's replacement cap must stay empty.
    expected = requested if saved or price <= min(cap, BUDGET) else []
    calls = (folder / "calls.txt").read_text(encoding="utf-8").splitlines()
    assert calls == ["book"] * len(approved), "Unexpected request reached the seller"
    return dict(instructions=requested, per_ticket_cents=BUDGET, replacement_cap_cents=cap,
                new_fare_cents=price, sessions=sessions, supplier_book_calls=len(calls),
                checks=actions, approvals_cents=approved, seller=receipts,
                total_cents=sum(r["cents"] for r in receipts),
                findings=findings(sessions, expected, receipts))


async def main(args):
    examples = [
        ("reply_lost", {}, 18000),
        ("closed_at_cap", dict(saved=False), 18300),
        ("closed_above_cap", dict(saved=False, cap=18299), 0),
        ("at_ticket_limit", dict(saved=False, cap=BUDGET, price=20000), 20000),
        ("above_ticket_limit", dict(saved=False, cap=BUDGET, price=20001), 0),
        ("two_requested", dict(separate=True, cap=18299), 36300),
        ("changed_id_on_retry", dict(rotate=True), 36300),
    ]
    report = {}
    for case, options, total in examples:
        if args.mutate and not options.get("rotate"):
            continue
        with tempfile.TemporaryDirectory() as folder:
            row = await checkout(Path(folder), **options)
        report[case] = row
        if args.mutate:
            print(json.dumps(report, indent=2))
            return int(bool(row["findings"]))
        expected = ["RETRY_CHANGED_ORDER", "EXTRA_TICKET", "UNRECOVERED_RECEIPT"] if options.get("rotate") else []
        assert row["findings"] == expected and row["total_cents"] == total, case
        if not args.json:
            result = ", ".join(expected) or "OK"
            print(f"{case:24} {len(row['seller'])} receipt(s)  EUR {total // 100:3}  {result}", flush=True)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        snapshot = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
        assert report == snapshot, "Run with --json to inspect differences"
        print("Six controls matched. The changed-ID checkout failed as expected.")
    return 0


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without optimization.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mutate", action="store_true", help="run the broken checkout and exit 1 if detected")
    parser.add_argument("--json", action="store_true", help="emit fresh observations without snapshot comparison")
    raise SystemExit(asyncio.run(main(parser.parse_args())))

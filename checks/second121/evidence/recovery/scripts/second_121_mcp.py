"""Reproduce the two timelines with the installed Flight MCP Workbench.

Run with the repo's virtual environment. This is a scripted MCP client, using
only a temporary synthetic partner on loopback. Each run has its own state.
A simulated gateway returns HTTP 504 once. The test can observe the partner
database to check the outcome. The MCP client does not get that information.
"""
import asyncio
import json
import secrets
import sys
import tempfile
import threading
import time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from flight_mcp.partner import SyntheticPartner, connect
from flight_mcp.security import issue_token
from flight_mcp.service import approve_quote


async def call(session, name, **args):
    result = await session.call_tool(name, args)
    assert not result.isError, name
    return result.structuredContent


async def timeline(saved):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        key, partner_key = secrets.token_hex(32), secrets.token_hex(32)
        partner = SyntheticPartner(str(root / "partner.sqlite"), partner_key)
        attempts = []

        def ledger():
            with connect(partner.db_path) as db:
                return [json.loads(row[0]) for row in db.execute("SELECT response FROM bookings")]

        class Gateway(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                req = httpx.Request("POST", "http://partner" + self.path,
                                    content=body, headers=dict(self.headers))
                if self.path == "/book":
                    attempts.append(json.loads(body)["key"])
                if self.path == "/book" and len(attempts) == 1:
                    if saved:
                        saved_reply = partner.handle(req)
                        assert saved_reply.status_code == 200
                    reply = httpx.Response(504, json={"code": "SIMULATED_GATEWAY_TIMEOUT"})
                else:
                    reply = partner.handle(req)
                self.send_response(reply.status_code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply.content)))
                self.end_headers()
                self.wfile.write(reply.content)

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            params = StdioServerParameters(
                command=sys.executable, args=["-m", "flight_mcp.server"],
                env={"FLIGHT_SIGNING_KEY": key, "FLIGHT_PARTNER_KEY": partner_key,
                     "FLIGHT_ACCESS_TOKEN": issue_token(key), "FLIGHT_STATE_DIR": directory,
                     "FLIGHT_PARTNER_URL": f"http://127.0.0.1:{server.server_port}"})
            try:
                async with stdio_client(params) as streams, ClientSession(*streams) as session:
                    await session.initialize()

                    search = await call(session, "search_flights", origin="GOT", destination="LHR",
                                        departure_date=(date.today() + timedelta(days=30)).isoformat())
                    basic = next(o for o in search["data"]["offers"] if o["self_transfer"])
                    prepared = await call(session, "prepare_booking", offer_id=basic["offer_id"],
                                          max_total_minor=20000)
                    quote = prepared["data"]
                    assert quote["offer"]["total_minor"] == 18000
                    action = dict(quote_id=quote["quote_id"], idempotency_key="demo-second-121")
                    denied = await call(session, "book_confirmed_quote", **action)
                    assert denied["code"] == "APPROVAL_REQUIRED" and not attempts
                    # The local test host supplies a synthetic approval, as in the
                    # protocol test. No approval operation is exposed to MCP.
                    approve_quote(str(root / "host.sqlite"), quote["quote_id"], quote["quote_hash"])
                    first = await call(session, "book_confirmed_quote", **action)
                    before = ledger()
                    assert first["code"] == "PARTNER_UNAVAILABLE" and len(attempts) == 1
                    assert len(before) == int(saved)
                    partner.price_delta = 300
                # The original MCP process has exited. The next one must find
                # the pending attempt on disk, even without the old client key.
                await asyncio.sleep(max(0, quote["expires_at"] + 1 - time.time()))
                async with stdio_client(params) as streams, ClientSession(*streams) as session:
                    await session.initialize()
                    observed = (await call(session, "get_booking_status"))["data"]
                    assert observed["quote_id"] == quote["quote_id"]
                    retry = await call(session, "book_confirmed_quote", **action)
                    assert retry["code"] == "BOOKING_PENDING" and len(attempts) == 1
                    status = (await call(session, "resolve_booking", quote_id=quote["quote_id"]))["data"]
                    assert len(attempts) == 1
                    approvals = [18000]
                    if status["state"] == "confirmed":
                        assert status["booking"] == before[0]
                    elif status["state"] == "closed":
                        extra = await call(session, "prepare_booking", offer_id=basic["offer_id"],
                                           max_total_minor=20000)
                        second = extra["data"]
                        assert second["offer"]["total_minor"] == 18300
                        assert second["trip_id"] == quote["trip_id"]
                        assert second["quote_id"] != quote["quote_id"]
                        args = dict(quote_id=second["quote_id"], idempotency_key="demo-new-quote")
                        denied_again = await call(session, "book_confirmed_quote", **args)
                        assert denied_again["code"] == "APPROVAL_REQUIRED" and len(attempts) == 1
                        approve_quote(str(root / "host.sqlite"), second["quote_id"], second["quote_hash"])
                        approvals.append(18300)
                        done = await call(session, "book_confirmed_quote", **args)
                        assert done["status"] == "ok" and done["data"]["total_minor"] == 18300
                    else:
                        raise AssertionError("This scenario should have reached a final answer")
                    after = ledger()
                    assert len(attempts) == (1 if saved else 2)
                    assert [row["total_minor"] for row in after] == [18000 if saved else 18300]
                    assert (await call(session, "get_booking_status"))["data"]["booking"] == after[0]
                    return dict(case="reply_lost" if saved else "never_arrived", process_restarted=True,
                                first=first["code"], after_expiry=retry["code"], read=observed["state"],
                                resolution=status["state"], approvals=approvals, booking_calls=len(attempts),
                                reservations=[after[0]["total_minor"]], simulated=True)
            finally:
                server.shutdown()
                worker.join()


async def main():
    if not __debug__:
        raise SystemExit("Run without -O")
    pair = await asyncio.gather(timeline(False), timeline(True))
    print(json.dumps(pair, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
